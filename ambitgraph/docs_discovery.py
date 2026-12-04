"""Markdown documentation fabric. A separate, deterministic, NO-LLM pass
that runs at cockpit build time, reads only what `portal.json`'s
`docs_roots` declares, and emits Library assets in the EXACT
`_library_assets` shape (`cli.py:_library_assets`) plus one marker key,
`"discovered": True`. The marker is the sole signal shell.py's
`_binding_assets` uses to exclude discovered docs from "Changes that bind
you" and the binding island — discovered docs are read-only and must never
appear as bindable. With the marker in place, discovered docs flow into
`lib.assets` / `lib.mds` and both MDs pivot axes with zero new rendering
code.

Explicitly NOT done here: no LLM pass, no change to
`ScanConfig.include_ext`, no write path, no Markdown->HTML rendering, no
full-text search index, no `.md` feeding units/families/clustering.
"""
import hashlib
import re
from pathlib import Path

from .config import ScanConfig
from .explain import count_word
from .report import count_phrase

_DEFAULT_EXCLUDE_DIRS = tuple(ScanConfig().exclude_dirs)   # verbatim reuse
_DEFAULT_MAX_FILES = 200
_DEFAULT_MAX_FILE_BYTES = ScanConfig().max_file_bytes      # 400_000

_NOT_EDITABLE_NOTE = (
    "read-only in v1 — edit this file where it lives; the Cockpit editor "
    "covers engine canon only for now")

_FRONT_MATTER_KEY_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*):[ \t]?(.*)$")   # one "key: value" line
_HEADING_RE = re.compile(r"^#\s+(.+?)\s*$", re.M)   # a markdown heading's text, per line


def parse_front_matter(text: str):
    """Return a document's front-matter fields and body, or none at all.
    Logic: requires "---" as the file's first line and a closing "---";
    any line between them that is not "key: value" ends parsing with no
    front matter at all, never a partial result -- a restricted scalar
    block, not YAML (no anchors, no nested structures, no arbitrary
    object construction from untrusted input).

    @param text: the file's full text (str)
    @return: (fields, body) -- fields is {} and body is the whole text
             when there is no front matter; otherwise fields holds each
             key's (possibly quote-stripped) value and body is the text
             after the closing fence (tuple of dict, str)
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":   # no lines, or the first isn't the opening fence
        return {}, text
    fields = {}
    for i in range(1, len(lines)):
        line = lines[i]   # this iteration's own line text
        if line.strip() == "---":
            return fields, "\n".join(lines[i + 1:])   # fields so far, and the body after the fence
        m = _FRONT_MATTER_KEY_RE.match(line)
        if not m:
            return {}, text          # malformed -> no front matter at all
        key, val = m.group(1), m.group(2).strip()   # key, val: this line's "key: value" pieces
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":   # wrapped in one matching quote pair
            val = val[1:-1]          # a quoted scalar, nothing fancier
        fields[key] = val   # store this front-matter field
    return {}, text                  # never closed -> no front matter


def _first_heading_or_stem(body: str, stem: str) -> str:
    """Return a document's first "# " heading text, or its filename stem.

    @param body: the document body, front matter already removed (str)
    @param stem: the file's name without its extension, used when no
           heading is found (str)
    @return: the heading text, or stem unchanged (str)
    """
    m = _HEADING_RE.search(body)
    return m.group(1) if m else stem


def _excerpt(body: str, cap: int = 240) -> str:
    """Return a short, single-line preview of a document's body.
    Logic: drops the first heading if any, collapses all whitespace to
    single spaces, then truncates to cap characters.

    @param body: the document body, front matter already removed (str)
    @param cap: the maximum length of the returned text (int)
    @return: the collapsed, truncated excerpt (str)
    """
    text = _HEADING_RE.sub("", body, count=1).strip()   # drop the first heading line, if any
    text = re.sub(r"\s+", " ", text)   # collapse every run of whitespace to one space
    return text[:cap]   # truncated to the cap, from the start


def _resolves_inside(path: Path, root: Path) -> bool:
    """Return whether a path's resolved (symlink/junction-following) form
    still lives inside root.

    @param path: the path to check, possibly a symlink or junction (Path)
    @param root: the declared root directory (Path)
    @return: True when the resolved path sits under root (bool)
    """
    try:
        path.resolve().relative_to(root.resolve())   # raises when resolved path isn't under root
        return True
    except (OSError, ValueError):
        return False


def _walk_md_files(root: Path, recursive: bool, exclude_dirs: set):
    """Return every .md file under root, with symlinks and junctions that
    escape root skipped rather than followed.
    Logic: walks directories manually (never `Path.rglob`, which follows
    symlinked directories on some platforms), gating every directory and
    file on `_resolves_inside` rather than `is_symlink()` -- a Windows
    NTFS junction is not a symlink and `is_symlink()` misses it entirely,
    but its resolved path still escapes the declared root exactly like a
    symlink loop would, so one predicate covers symlinks, junctions, and
    any other reparse-point escape.

    @param root: the directory to walk (Path)
    @param recursive: when False, only root's own entries are scanned (bool)
    @param exclude_dirs: directory names skipped wherever they occur (set of str)
    @return: (candidate_files, skipped_dirs, skipped_files) -- the kept
             .md paths, and counts of directories/files skipped for
             escaping root (tuple of list, int, int)
    """
    skipped_dirs = 0
    skipped_files = 0
    out = []

    def _md_files(entries):
        """Append each .md file that resolves inside root to out, counting the ones that escape.

        @param entries: one directory's entries, already sorted (list of Path)
        """
        nonlocal skipped_files
        for e in entries:                       # e: one directory entry
            if e.is_file() and e.suffix.lower() == ".md":
                if not _resolves_inside(e, root):
                    skipped_files += 1
                    continue
                out.append(e)

    if not recursive:
        try:
            entries = sorted(root.iterdir())
        except OSError:
            return out, skipped_dirs, skipped_files
        _md_files(entries)
        return out, skipped_dirs, skipped_files

    stack = [root]
    while stack:
        d = stack.pop()                         # d: the directory being walked next
        try:
            entries = sorted(d.iterdir())
        except OSError:
            continue
        dirs = [e for e in entries if e.is_dir()]   # just the directory entries from this listing
        for e in dirs:
            if e.name in exclude_dirs:
                continue
            if not _resolves_inside(e, root):
                skipped_dirs += 1
                continue
            stack.append(e)
        _md_files(entries)
    return out, skipped_dirs, skipped_files


def _asset_from_doc(p: Path, root: Path, label: str, default_binds: str,
                    default_mtype: str, max_file_bytes: int,
                    inline_text: bool) -> dict:
    """Return one discovered doc as a Library asset, in `_library_assets` shape.
    Logic: reads and hashes the file, decodes and parses its front matter
    when it is within the byte cap, then fills title/owner/binds/mtype/
    control from front matter fields, falling back to the given defaults.

    @param p: the markdown file's path (Path)
    @param root: the declared docs root, used to compute the asset's relative path (Path)
    @param label: the docs root's label, used as owner/control fallback (str)
    @param default_binds: the "binds" value used when front matter has none (str)
    @param default_mtype: the "mtype" value used when front matter has none (str)
    @param max_file_bytes: the byte cap above which the file's text is not read at all (int)
    @param inline_text: when False, the asset's "text" field is always None
           even for a file under the cap (bool)
    @return: the asset dict, carrying "discovered": True so shell.py's
             binding-island logic can exclude it (dict)
    """
    raw = p.read_bytes()
    sha1 = hashlib.sha1(raw).hexdigest()   # the raw file bytes' hex digest
    # A file over the byte cap keeps its card and loses its inline text --
    # _asset_text's own behaviour, reused.
    # utf-8-sig: a BOM-prefixed file must not arrive with a stray U+FEFF
    # glued to its first line, or the "---" front-matter fence never
    # matches at all.
    text = raw.decode("utf-8-sig", "replace") if len(raw) <= max_file_bytes \
        else None
    # fields, body: front matter parsed only when the file was read at all
    fields, body = parse_front_matter(text) if text is not None else ({}, "")
    stem = p.stem
    title = fields.get("title") or _first_heading_or_stem(body, stem)
    owner = fields.get("owner") or label
    binds = fields.get("binds") or default_binds
    mtype = fields.get("mtype") or default_mtype
    control = fields.get("control") or label
    detail = _excerpt(body) if text is not None else ""
    return {
        "name": title, "kind": mtype, "owner": owner,
        "may_edit": _NOT_EDITABLE_NOTE, "detail": detail,
        "binds": binds, "control": control, "mtype": mtype,
        "locked": False, "path": p.relative_to(root).as_posix(),   # relative path, forward-slashed
        "text": (text if inline_text else None), "sha1": sha1,
        "editable": False,
        # The ONLY predicate shell.py._binding_assets uses to exclude a
        # discovered doc from "Changes that bind you" and the binding
        # island — never inferred from `control`/`mtype`, which a
        # discovered doc can legitimately share with an engine-canon asset.
        "discovered": True,
    }


def discover_root(root_cfg: dict, base_dir: Path) -> dict:
    """Return one declared docs root's discovered assets and counts.
    Logic: resolves the root path, walks it for .md files when it
    exists, then builds an asset per file kept under max_files.

    @param root_cfg: one docs_roots entry -- "path" plus optional
           "recursive", "max_files", "max_file_bytes", "exclude_dirs",
           "label", "binds", "mtype", "inline_text" (dict)
    @param base_dir: portal.json's own directory; a relative
           root_cfg["path"] resolves against it, an absolute one is kept
           as given (Path)
    @return: {"assets", "discovered_total", "kept", "skipped_symlink_dirs",
             "skipped_symlink_files", "resolved_root", "root_note"} --
             root_note is set, once, in plain words, when the declared
             root does not exist or is not a directory, so that zero is
             distinguishable from a genuinely empty root (dict)
    """
    raw_path = Path(root_cfg["path"])   # this root's declared path, before resolving
    root = raw_path if raw_path.is_absolute() else (base_dir / raw_path)
    if not root.is_dir():
        return {"assets": [], "discovered_total": 0, "kept": 0,
                "skipped_symlink_dirs": 0, "skipped_symlink_files": 0,
                "resolved_root": str(root),
                "root_note": f"the declared docs root {root} was not found"}

    recursive = root_cfg.get("recursive", True)
    max_files = root_cfg.get("max_files", _DEFAULT_MAX_FILES)
    max_file_bytes = root_cfg.get("max_file_bytes", _DEFAULT_MAX_FILE_BYTES)
    exclude_dirs = set(_DEFAULT_EXCLUDE_DIRS) | set(root_cfg.get(
        "exclude_dirs") or [])                    # EXTENDS, never shrinks
    label = root_cfg.get("label", "")
    default_binds = root_cfg.get("binds", "team")
    default_mtype = root_cfg.get("mtype", "orientation / manual")
    inline_text = bool(root_cfg.get("inline_text", False))

    candidates, skipped_dirs, skipped_files = _walk_md_files(   # kept files, plus escape-skip counts
        root, recursive, exclude_dirs)
    # Sorted by relative POSIX path -- keeps a rebuild to a line-wise diff,
    # the same byte-stability discipline write_payload uses.
    candidates.sort(key=lambda p: p.relative_to(root).as_posix())   # p: one candidate file path

    discovered_total = len(candidates)
    # drawn: the subset actually turned into assets, after the discovery cap
    drawn = candidates[:max_files]
    # p: one kept markdown file path, turned into its own asset dict
    assets = [_asset_from_doc(p, root, label, default_binds, default_mtype,
                              max_file_bytes, inline_text) for p in drawn]
    return {"assets": assets, "discovered_total": discovered_total,
            "kept": len(drawn), "skipped_symlink_dirs": skipped_dirs,
            "skipped_symlink_files": skipped_files,
            "resolved_root": str(root.resolve()), "root_note": ""}


def cut_note(discovered_total: int, kept: int) -> str:
    """Return the discovery-cap note, or "" when the cap did not fire.

    @param discovered_total: every matching file found, before any cap (int)
    @param kept: how many of those were kept for building assets (int)
    @return: the one wording (via report.py's count_phrase) for a
             max_files discovery cap that fired, or "" -- never a
             zero-count sentence (str)
    """
    phrase = count_phrase([(discovered_total - kept, "more doc")])
    if not phrase:
        return ""
    docs = count_word(discovered_total, "doc", "docs")
    return (f"{kept} of {discovered_total} discovered {docs} drawn here — "
            f"{phrase} not shown; the discovered total still counts on "
            f"the tile.")


def skip_note(skipped_dirs: int, skipped_files: int) -> str:
    """Return one sentence naming every symlink/junction skip, or "" when none.
    Logic: builds the sentence through the same drop-every-zero phrase
    builder every other cap uses, so a skip is never silent and a clean
    walk prints no noise.

    @param skipped_dirs: directories skipped for resolving outside root (int)
    @param skipped_files: files skipped for resolving outside root (int)
    @return: the combined sentence, or "" when both counts are zero (str)
    """
    # "dir", not "directory": count_phrase's own pluralization is a bare
    # "+s", so the regular noun keeps its grammar correct with no special case
    phrase = count_phrase([(skipped_dirs, "symlinked dir"),
                           (skipped_files, "symlinked file")])
    return f"{phrase} not followed." if phrase else ""


def combined_docs_cut_note(discovered_total: int, kept: int,
                           drawn: int) -> str:
    """Return one sentence naming both the discovery and the render cap, or "".
    Logic: states the max_files discovery cut (discovered_total -> kept)
    and the render limit cut (kept -> drawn) together, each through
    count_phrase, so the docs jump's discovered_total and the rendered
    rows can never silently disagree.

    @param discovered_total: every matching file found, before any cap (int)
    @param kept: how many were kept for building assets, after the discovery cap (int)
    @param drawn: how many of those are actually drawn on this render,
           after the render limit cap ("--depth full" lifts this cap
           only, so drawn == kept then) (int)
    @return: the combined sentence, or "" when neither cap cut anything (str)
    """
    discovery_cut = discovered_total - kept
    render_cut = kept - drawn
    if discovery_cut <= 0 and render_cut <= 0:
        return ""
    bits = []
    if discovery_cut > 0:
        # "more doc" must be the last word before the call closes:
        # count_phrase's own "+s" pluralization glues directly onto it, so
        # the static "(the ... cap)" context is appended outside the call
        bits.append(count_phrase([(discovery_cut, "more doc")])
                   + " not discovered here (the max_files cap)")
    if render_cut > 0:
        bits.append(count_phrase([(render_cut, "more doc")])
                   + " discovered but not drawn here (the limit cap)")
    docs = count_word(discovered_total, "doc", "docs")
    return (f"{drawn} of {discovered_total} discovered {docs} shown — "   # drawn/discovered summary
            + " and ".join(bits) + ".")


def discover_all(portal, portal_path) -> dict:
    """Return every declared docs_roots entry, discovered and combined.
    Logic: resolves portal_path's own directory as the base for relative
    root paths, then discovers each root_cfg in portal.docs_roots in
    turn, concatenating their assets and totals.

    @param portal: the loaded portal config, read for its docs_roots list (object)
    @param portal_path: the loaded portal.json's own path (str or Path)
    @return: {"per_root": {path: result}, "assets": [combined, in root
             order], "discovered_total", "kept"} (dict)
    """
    base_dir = Path(portal_path).resolve().parent   # portal.json's own directory
    per_root = {}
    all_assets = []
    total_discovered = 0
    total_kept = 0
    for root_cfg in portal.docs_roots:
        r = discover_root(root_cfg, base_dir)   # r: this root's discovery result
        per_root[root_cfg["path"]] = r   # index this root's result by its declared path
        all_assets.extend(r["assets"])   # append this root's assets to the combined list
        total_discovered += r["discovered_total"]   # add this root's discovered count to the total
        total_kept += r["kept"]   # add this root's kept count to the running total
    return {"per_root": per_root, "assets": all_assets,
            "discovered_total": total_discovered, "kept": total_kept}
