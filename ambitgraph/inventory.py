"""Stage 1 — inventory. Enumerate what the scan will read, batch it for the
extraction fan-out. Read-only: this module never writes into the scanned repo.

The scan reads files in place, nothing copied or stripped first: comments and
docs are legitimate signal about what the code does.
"""
import codecs
import copy
import hashlib
import subprocess
from collections import defaultdict
from fnmatch import fnmatch
from pathlib import Path

from .config import ScanConfig
from .explain import DOC_EXTENSIONS, count_word

# Secret-shaped FILES are kept out of the manifest entirely: the extraction
# agent only ever reads the paths the manifest lists, so a repo's .env,
# private keys, or credential files must never earn a manifest row — this
# redaction is the only thing that keeps such a file out of what leaves the
# machine. A holder who knows a match is safe sets
# ScanConfig.redact_secret_files = False.
SECRET_GLOBS = (
    ".env", ".env.*", "*.env",
    "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", "*.pem", "*.key", "*.pfx",
    "*.p12", "*.keystore", "*.jks",
    "credentials", "credentials.*", "*credentials*.json", "*secret*.json",
    "*secrets*.json", "secrets.y*ml", "*.secrets.y*ml",
    ".npmrc", ".pypirc", ".netrc", ".pgpass", ".htpasswd",
    "*.p8", "service-account*.json", "gcp-key*.json",
)


def _is_secret_file(rel: str) -> bool:
    name = Path(rel).name.lower()
    return any(fnmatch(name, g) for g in SECRET_GLOBS)


_TEXT_BYTES = set(range(0x20, 0x7F)) | {0x09, 0x0A, 0x0B, 0x0C, 0x0D}
_BOMS = (b"\xef\xbb\xbf", b"\xff\xfe", b"\xfe\xff",
         b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")


def _is_binary(data: bytes, prefix: int = 8192) -> bool:
    """Binary content whatever the extension — a `.js` full of image bytes is
    not code and must not reach the LLM. A file that starts with a known
    Unicode BOM is ENCODED TEXT (utf-16 carries NULs but is still source), so
    it is exempt; otherwise a HIGH-DENSITY run of NUL bytes is the classic
    binary tell (a UTF-16-without-BOM file interleaves a NUL after every
    ASCII byte, ~50% density -- and would otherwise byte-decode as
    "successful" garbage UTF-8, which is exactly why this check runs before
    the UTF-8 attempt below), and — for content that is not valid UTF-8 — a
    high non-text-byte ratio catches the rest. Valid UTF-8 (incl. accents/
    CJK) and an empty file are never binary, including when the prefix cut
    falls inside a multi-byte character.

    A valid-UTF-8 source file can legitimately
    contain a RARE, intentional literal NUL byte (e.g. a sentinel value
    inside a string literal such as `nulPad = '\\x00'`). Treating ANY NUL
    as proof of binary content would silently drop that file from every
    scan. The tell is DENSITY, using the same 0.30 threshold the non-UTF-8
    fallback path below uses for consistency -- a UTF-16/binary file
    clears it easily; one stray NUL in an 8KB prefix does not."""
    chunk = data[:prefix]
    if not chunk or any(chunk.startswith(b) for b in _BOMS):
        return False
    if chunk.count(b"\x00") / len(chunk) > 0.30:
        return True
    try:
        # the prefix may cut a character in two: final=False holds an
        # incomplete trailing character back instead of failing on it, and an
        # invalid byte anywhere still raises; when the prefix is the whole
        # file, a character cut short at its real end is invalid as before
        codecs.getincrementaldecoder("utf-8")().decode(
            chunk, final=len(chunk) == len(data))
        return False
    except UnicodeDecodeError:
        nontext = sum(b not in _TEXT_BYTES for b in chunk)
        return nontext / len(chunk) > 0.30


def _parse_ls_files_z(out: bytes) -> list[str]:
    """Decodes -z output into one path per FILE, in first-seen order.

    Splits the NUL-separated bytes, drops the empty tail the separator leaves,
    decodes each path, and then collapses repeats.

    WHY REPEATS EXIST AT ALL: while a merge is unresolved the index holds
    THREE entries for a conflicted path -- stage 1 the merge base, stage 2
    ours, stage 3 theirs -- and ls-files prints the path once per stage. The
    caller appends one manifest row per path it is handed, so a repository
    sitting in a conflict would otherwise report one file as three, and every
    count derived from the manifest would inherit the inflation. Nothing in
    this module refuses to scan mid-merge, so that is a real state to read,
    not an exotic one.

    DO NOT "SIMPLIFY" THIS INTO `git ls-files --deduplicate`. That flag does
    the same job at the source and is deliberately not used: it arrived in git
    2.31, and this function's caller treats a failing ls-files as "not a git
    repository" and falls back to walking the directory -- a walk that applies
    no .gitignore at all, so on older git the flag would silently trade git
    enumeration for one that pulls untracked and ignored files into the scan.
    A version floor whose failure path is a quiet downgrade is worse than no
    flag. Collapsing here also cures the whole class rather than one cause:
    any duplicate is collapsed, whatever produced it.
    """
    paths = [p.decode("utf-8", "surrogateescape")
             for p in out.split(b"\0") if p]
    # dict.fromkeys collapses repeats while KEEPING first-seen order, which a
    # set would discard -- the manifest's order is part of what it reports
    return list(dict.fromkeys(paths))


def _git_files(repo: Path) -> list[str] | None:
    """-z output: NUL-separated raw paths — immune to core.quotePath octal
    mangling of non-ASCII filenames. An EMPTY enumeration (untracked tree,
    fresh git init, everything ignored) returns None so the walk fallback
    runs; zero rows is not proof of zero files.

    The command is asked for FILES, not index entries, and mid-merge those
    differ: see _parse_ls_files_z, which collapses the repeats git prints for
    a conflicted path."""
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo), "ls-files", "-z"],
            capture_output=True, check=True,
        )
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None                        # not a git repo -> fall back to walk
    return _parse_ls_files_z(proc.stdout) or None


def _walk_files(repo: Path, cfg: ScanConfig) -> list[str]:
    """Every FILE under `repo`, unfiltered -- exclude_dirs is deliberately
    NOT applied here, so bounds counting stays correct. Dropping an
    excluded-dir file from this return value would hide it from
    build_inventory's skip-recording loop (`skipped["excluded_dir"].append(rel)`,
    below), and coverage_bounds' exclude_dirs bound would report
    excluded_count=0 / excluded_files=[] on this path, however much a
    directory exclusion actually cost. `rglob("*")` visits every
    file inside an excluded directory regardless (Path.rglob has no
    directory-pruning callback), so returning them here costs nothing extra
    -- build_inventory's own exclude_dirs check is the ONE place, for both
    the git and no-git candidate sources, that decides AND records the
    exclusion. `cfg` stays in the signature so the call site keeps one
    shape, though this function does not read it."""
    found = []
    for p in repo.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(repo)
        found.append(str(rel).replace("\\", "/"))
    return found


def _is_minified(text: str) -> bool:
    lines = [l for l in text.splitlines() if l.strip()]
    if not lines:
        return False
    return sum(len(l) for l in lines) / len(lines) > 400


# ===========================================================================
# coverage_bounds — states every skip category the walk applies as a
# DECLARED bound. `skipped`/`skipped_detail` COLLECT every casualty during the
# walk above; a silent max_file_bytes/skip_minified drop would otherwise read
# as full coverage in the deliverable, so every bound is stated, never left
# out.
#
# Each entry's `value` and `active` are read live off the SAME `cfg` the walk
# above just ran with (never hand-typed here), and its `excluded_files` are
# the exact relpaths already sitting in `skipped[category]` — this registry
# only maps a bound's NAME to where its value and its casualties already
# live; it hand-lists neither.
#
# honest_empty/total_excluded are computed over all 9 of the walk's skip
# categories, including `binary` and `unreadable`, so a file the walk drops
# for being unreadable content is counted in the census.
# Both get their own spec below, `kind` "content-filter" — they have no ScanConfig knob at
# all (a file's bytes are either readable text or they are not; there is
# no toggle to turn that check off), so `value` is None and `active` is
# always True, but they are declared, counted, and named exactly like
# every config-bound. `kind` "config-bound" marks the other 7, each of
# which DOES have a real ScanConfig field gating it.
#
# A describe_fn takes
# (cfg, active) — an INACTIVE bound must describe itself in the same
# inactive voice ("not in force — <what it WOULD do>"), never the active
# claim ("...are excluded"), so a consumer that renders `description`
# alone (never seeing `active` beside it) cannot print a falsehood.
# ===========================================================================
_BOUND_SPECS = (
    ("max_file_bytes", "too_large", "config-bound",
     lambda cfg: cfg.max_file_bytes, lambda cfg: True,
     lambda cfg, active:
         f"files larger than {cfg.max_file_bytes} "
         f"{count_word(cfg.max_file_bytes, 'byte', 'bytes')} are excluded"),
    ("skip_minified", "minified", "config-bound",
     lambda cfg: cfg.skip_minified, lambda cfg: cfg.skip_minified,
     lambda cfg, active:
         "files whose average line length looks generated/minified are "
         "excluded" if active else
         "not in force — when on, files whose average line length looks "
         "generated/minified would be excluded"),
    ("redact_secret_files", "secret", "config-bound",
     lambda cfg: cfg.redact_secret_files, lambda cfg: cfg.redact_secret_files,
     lambda cfg, active:
         "secret-shaped files (.env, keys, credentials, ...) are excluded "
         "by name; their contents never leave the machine" if active else
         "not in force — when on, secret-shaped files (.env, keys, "
         "credentials, ...) would be excluded by name; their contents "
         "would never leave the machine"),
    ("exclude_dirs", "excluded_dir", "config-bound",
     lambda cfg: list(cfg.exclude_dirs), lambda cfg: bool(cfg.exclude_dirs),
     lambda cfg, active:
         f"paths under a directory in {cfg.exclude_dirs!r} are excluded"
         if active else
         "not in force — no exclude_dirs declared, so no directory is "
         "excluded by this bound"),
    ("exclude_globs", "excluded_glob", "config-bound",
     lambda cfg: list(cfg.exclude_globs), lambda cfg: bool(cfg.exclude_globs),
     lambda cfg, active:
         f"paths matching a glob in {cfg.exclude_globs!r} are excluded"
         if active else
         "not in force — no exclude_globs declared, so no path is "
         "excluded by this bound"),
    ("include_ext", "extension", "config-bound",
     lambda cfg: list(cfg.include_ext), lambda cfg: True,
     lambda cfg, active:
         f"only these extensions are read: {cfg.include_ext!r} — "
         f"every other extension is excluded"),
    ("include_globs", "not_included", "config-bound",
     lambda cfg: list(cfg.include_globs), lambda cfg: bool(cfg.include_globs),
     lambda cfg, active:
         f"the scan is scoped ONLY to {cfg.include_globs!r} — everything "
         f"else is excluded" if active else
         "not in force — no include_globs declared, so the scan is not "
         "scoped to a subset by this bound"),
    (None, "binary", "content-filter",
     lambda cfg: None, lambda cfg: True,
     lambda cfg, active:
         "content whose bytes are not readable text (whatever the "
         "extension) is excluded — a content-correctness check, not a "
         "ScanConfig knob; always in force"),
    (None, "unreadable", "content-filter",
     lambda cfg: None, lambda cfg: True,
     lambda cfg, active:
         "a file the OS refused to stat or read (permissions, a broken "
         "symlink, a race with a deletion) is excluded — a content-"
         "correctness check, not a ScanConfig knob; always in force"),
)


def unknown_coverage_bounds() -> dict:
    """The UNKNOWN idiom for a
    scan that predates coverage-bounds declaration entirely (no
    "coverage_bounds" key in its inventory.json at all, however many
    files that scan actually excluded). This is a DIFFERENT shape from the honest-empty
    measured zero ({"bounds": [], "total_excluded": 0, "honest_empty":
    True}) on purpose: honest-empty is a MEASUREMENT this engine took and
    it came back zero; an older scan predating this declaration took no such
    measurement at all,
    so "unknown" is the only truthful claim -- manufacturing a zero here
    is an affirmative lie, not a default. Every consumer (the codelib
    export, the Cockpit library block) renders `note` in plain words
    rather than treating an absent bounds block as "nothing to say"."""
    return {
        "declared": False,
        "note": ("coverage bounds were not recorded by this scan — it "
                 "predates declaration; exclusions unknown"),
    }


# On the NO-GIT walk
# fallback path, `_walk_files` returns EVERY file (see its docstring) with
# none of a git-tracked repo's own
# .gitignore pre-filtering -- a real, untracked node_modules/vendor tree
# can name thousands of files under a single bound, every one of them
# RECORDED (as it must be), but ballooning inventory.json's own
# weight on exactly the scans most likely to hit this path (a fresh
# checkout with no .git yet, or a zip export with no git history). Capped here,
# ONLY on this path, at the SAME 200-file threshold and stated-remainder
# shape codelib.py's own `_capped_bounds`/`_EXPORT_BOUND_FILES_CAP`
# use at the export boundary (mirrored, not imported: inventory.py
# is the LOWER-level module codelib.py depends on, never the reverse).
# `excluded_count` is always the TRUE, uncapped total -- no measurement of
# SCALE is ever understated, only the exhaustive per-file list is
# trimmed. The git-tracked path (the common case) is left uncapped: its
# inventory.json stays the complete machine artifact for any automated
# consumer that needs the complete set.
_NO_GIT_WALK_EXCLUDED_FILES_CAP = 200


def coverage_bounds(cfg: ScanConfig, skipped_detail: dict, *,
                    no_git_walk: bool = False) -> dict:
    """Every bound `cfg` put in force during THIS walk, paired with the
    exact files it cost (from `skipped_detail`, already collected by the
    walk in build_inventory). `active` distinguishes a bound that is ON
    but happened to exclude nothing (still a real, live bound) from one
    that is configured OFF entirely (e.g. skip_minified=False) -- both are
    declared, never silently absent (the honest-empty idiom: a bound that
    excluded nothing still says so, in its own row, rather than the whole
    block vanishing when the repo is clean). `total_excluded`/
    `honest_empty` are computed over EVERY declared bound, config-bound
    and content-filter alike -- never partial. `no_git_walk`
    caps each bound's `excluded_files` at
    _NO_GIT_WALK_EXCLUDED_FILES_CAP, adding `excluded_files_omitted` when
    the cap actually bites -- ONLY on the no-git fallback path; on the
    git-tracked path (the default) every bound's `excluded_files` stays
    the complete, uncapped list."""
    bounds = []
    total = 0
    for key, category, kind, value_fn, active_fn, describe_fn in _BOUND_SPECS:
        files = sorted(skipped_detail.get(category, []))
        active = bool(active_fn(cfg))
        entry = {
            "bound": key if key is not None else category,
            "kind": kind,
            "value": value_fn(cfg),
            "active": active,
            "description": describe_fn(cfg, active),
            "excluded_count": len(files),
            "excluded_files": files,
        }
        if no_git_walk and len(files) > _NO_GIT_WALK_EXCLUDED_FILES_CAP:
            entry["excluded_files"] = files[:_NO_GIT_WALK_EXCLUDED_FILES_CAP]
            entry["excluded_files_omitted"] = (
                len(files) - _NO_GIT_WALK_EXCLUDED_FILES_CAP)
        bounds.append(entry)
        total += len(files)
    return {"bounds": bounds, "total_excluded": total,
            "honest_empty": total == 0}


def _usable_bounds_block(block) -> bool:
    """Whether a recorded coverage_bounds block carries bound values this
    engine can carry forward.

    A usable block is a mapping whose `bounds` is a list of mappings that each
    name the bound they are about. Everything else carries no usable bound
    values: a list, a string or a number where a mapping belongs; a `bounds`
    that is not a list; an entry with no bound name; and the unknown idiom,
    whose whole content is that nothing was measured.

    A resume reads an inventory.json that may have been edited, truncated or
    written by a different version, so an unusable shape must become a
    statement rather than an exception. The command line catches only
    ScanError, FileNotFoundError and ValueError, so a TypeError or KeyError
    raised from here would end a resume in a traceback.
    """
    if not isinstance(block, dict) or block.get("declared") is False:
        return False
    bounds = block.get("bounds")
    if not isinstance(bounds, list):
        return False
    return all(_usable_bound_row(entry) for entry in bounds)


def _usable_bound_row(entry) -> bool:
    """Whether one recorded bound row can be carried forward as it stands.

    A row must name its bound AND carry the two fields every reader of a
    carried row reaches for by bare subscript: a list of path strings, and an
    integer count. Naming the bound alone is not enough -- a row that maps to
    no category, or arrives with no skip detail to refill from, is KEPT as
    recorded, and a kept row missing those fields raises out of the undeclared
    -row builder and the total sum, past the command line's own except clause.
    A bool is refused as a count: it is an int to Python and a mistake here.
    """
    if not isinstance(entry, dict) or "bound" not in entry:
        return False
    files = entry.get("excluded_files")
    if not isinstance(files, list) or not all(
            isinstance(path, str) for path in files):
        return False
    count = entry.get("excluded_count")
    return isinstance(count, int) and not isinstance(count, bool)


def _recorded_skip_detail(skipped_detail):
    """The skip detail an inventory actually recorded, or None if it recorded
    none this engine can read.

    EVERY category must be a list of path strings, or NONE of the detail is
    usable. Dropping only the unreadable part and returning the rest looks
    tidier and is a trap: the refill would then believe skip detail is on
    record, and a mapped row would refill from an absence and report zero --
    the manufactured zero the unknown idiom exists to refuse, arriving one
    layer further in. A category carrying a bare string or a number cannot be
    iterated as paths either (its CHARACTERS would be accounted for as
    files), and a member that is not a string raises when the paths are
    sorted, out of a resume the command line cannot catch.

    So this is all-or-nothing on purpose: unreadable detail is NOT detail,
    and the recorded rows stay the only record of those files.
    """
    if not isinstance(skipped_detail, dict):
        return None
    for paths in skipped_detail.values():
        if not isinstance(paths, list) or not all(
                isinstance(path, str) for path in paths):
            return None
    return dict(skipped_detail)


def _undeclared_bound_rows(skipped_detail: dict, bounds: list) -> list:
    """Rows naming the skipped files that no row in `bounds` already names.

    Membership is decided BY PATH, never by category name: a row whose bound
    this engine cannot map still names its own files, and those files must
    not be reported a second time as files nobody declared a bound for. The
    leftovers keep the walk category that dropped them, so each category
    with leftovers gets one row.
    """
    # every path the rows already carry, whatever bound each row is under
    already_named = {path for entry in bounds
                     for path in entry["excluded_files"]}
    rows = []
    for category in sorted(skipped_detail):
        # this category's paths that no row above accounts for
        leftover = sorted(set(skipped_detail[category]) - already_named)
        if not leftover:
            continue
        rows.append({
            "bound": category, "kind": "undeclared", "value": None,
            "active": True,
            "description": ("files this scan skipped under a category its "
                            "inventory declared no bound for"),
            "excluded_count": len(leftover), "excluded_files": leftover,
        })
    return rows


#: The state value on a coverage block whose files are named but whose bound
#: VALUES were never recorded. It is a state of its own, and deliberately NOT
#: `declared: False`: that flag already means "this block has nothing in it",
#: and every shipped reader branches on it that way -- handing it a second
#: meaning would make a block that HAS contents report its exclusions unknown,
#: which is the same false statement this module exists to refuse, moved one
#: layer out. A block carrying `bounds` therefore never carries `declared`.
BOUND_VALUES_NOT_RECORDED = "bound_values_not_recorded"


def _bounds_from_skipped_detail_alone(skipped_detail: dict) -> dict:
    """The coverage block for an inventory that recorded WHAT it skipped but
    not the bounds that dropped those files.

    Every skipped file is still named, one row per walk category, so nothing
    the walk dropped goes unaccounted. The block carries its own state value
    rather than the `declared` flag: the bound VALUES -- the size cap in
    force, the excluded globs -- were never written down and cannot be
    recovered from the skip lists, but the files themselves are on record, so
    a reader that treats the flag as "nothing to show" must not be handed
    this block. A reader that knows the state value can say which of the two
    it has; a reader that does not sees an ordinary bounds block and reads
    the files correctly.
    """
    rows = _undeclared_bound_rows(skipped_detail, [])
    total = sum(row["excluded_count"] for row in rows)
    return {
        "coverage_state": BOUND_VALUES_NOT_RECORDED,
        "note": ("coverage bound values were not recorded by this scan — "
                 "the files it skipped are named below under the category "
                 "that dropped each one, but the bounds in force were not "
                 "written down"),
        "bounds": rows,
        "total_excluded": total,
        "honest_empty": total == 0,
    }


#: Where an artifact that carries only counts points for the full lists: the
#: symbols.json built from the same inventory, named RELATIVE TO THE ARTIFACT
#: CARRYING THE POINTER, which is its sibling. A locator inside a file should
#: resolve from that file, so the pair still resolves when the two are copied
#: somewhere together; the output-root-relative spelling would assert a layout
#: the pair does not carry with it. WHICH symbols.json is settled by the
#: `inventory_sha256` both artifacts carry, not by this string.
EXCLUDED_FILES_LISTED_IN = "symbols.json"


def counted_coverage_bounds(block: dict) -> dict:
    """The same coverage block carrying per-bound COUNTS in place of
    per-bound file lists, plus a reference naming where the lists live.

    symbols.json and edges.json are built from one inventory and would
    otherwise carry the same excluded-file list twice -- the largest thing
    either artifact holds, on exactly the no-git walk where exclusions are
    most numerous. symbols.json owns the unit accounting, so it keeps the one
    full list and this projection is what the other artifact carries. Each
    count is taken FROM the list being removed, so a count can never drift
    from the list it stands for. A block with no bounds list -- the unknown
    idiom -- has nothing to project and comes back unchanged.
    """
    if not isinstance(block, dict) or not isinstance(block.get("bounds"), list):
        return block
    projected = copy.deepcopy(block)
    for entry in projected["bounds"]:
        # The count is derived from the list as it is removed -- but a KEPT
        # capped row's list is TRUNCATED and its remainder mark says how many
        # more it stands for, so the row's true scale is the list PLUS the
        # remainder. Deriving from the list alone understates the count
        # exactly on the no-git path the cap exists for: a derived number is
        # only as honest as the thing it is derived FROM.
        omitted = entry.get("excluded_files_omitted")
        if not isinstance(omitted, int) or isinstance(omitted, bool):
            omitted = 0
        if "excluded_files" in entry:
            entry["excluded_count"] = len(entry.pop("excluded_files")) + omitted
        # the mark TRAVELS: without it a reader of the counted artifact cannot
        # tell a complete row from one whose list was cut
    projected["excluded_files_listed_in"] = EXCLUDED_FILES_LISTED_IN
    return projected


def carried_coverage_bounds(inventory: dict) -> dict:
    """The coverage_bounds block symbols.json and edges.json carry forward
    from `inventory`, naming every file in `skipped_detail`.

    Steps: an inventory that recorded neither bounds nor skip detail yields
    the unknown note, since it measured nothing; one that recorded skip
    detail but no bounds names every skipped file without claiming bound
    values it never wrote down. Otherwise each declared bound's
    excluded_files is refilled, uncapped, from skipped_detail
    (inventory.json caps the list on the no-git walk) -- but only where the
    bound MAPS to a category this engine knows and the skip detail is on
    record; anywhere else the row's own recorded list is the only record of
    those files and is kept as it stands. Skipped paths that no row names
    then get their own "undeclared" rows, and the totals are recomputed over
    all rows.
    """
    # absent and empty are different answers: an empty dict says the walk
    # skipped nothing, a missing key says it never recorded what it skipped
    skipped_detail = _recorded_skip_detail(inventory.get("skipped_detail"))
    detail_recorded = skipped_detail is not None
    if not _usable_bounds_block(inventory.get("coverage_bounds")):
        if not detail_recorded:
            return unknown_coverage_bounds()
        return _bounds_from_skipped_detail_alone(skipped_detail)
    carried = copy.deepcopy(inventory["coverage_bounds"])
    # A recorded block may state `declared` beside its rows. The carried block
    # must not: the flag means "this block has nothing in it", and every
    # shipped reader branches on it that way, so a block carrying rows must
    # never carry the flag whatever the inventory said.
    carried.pop("declared", None)
    category_by_bound = {
        (key if key is not None else category): category
        for key, category, *_rest in _BOUND_SPECS
    }
    bounds = carried.setdefault("bounds", [])
    for entry in bounds:
        category = category_by_bound.get(entry["bound"])
        # a bound this engine has no spec for, or an inventory that recorded
        # no skip detail at all, leaves the recorded list standing: refilling
        # it from nothing would erase the only record of those files
        if category is None or not detail_recorded:
            continue
        entry["excluded_files"] = sorted(skipped_detail.get(category, []))
        entry["excluded_count"] = len(entry["excluded_files"])
        entry.pop("excluded_files_omitted", None)
    if detail_recorded:
        bounds.extend(_undeclared_bound_rows(skipped_detail, bounds))
    carried["total_excluded"] = sum(entry["excluded_count"]
                                    for entry in bounds)
    carried["honest_empty"] = carried["total_excluded"] == 0
    return carried


#: The bytes a UTF-8 byte-order mark is written as.
_UTF8_BOM = b"\xef\xbb\xbf"


def _decode(raw: bytes) -> tuple:
    """Return a file's text and how it decoded; line endings are kept as they are.
    Logic: strict UTF-8 first; bytes that are not UTF-8 decode with replacement
    characters and are "lossy"; a valid file opening with a byte-order mark is
    "utf-8-bom". One leading mark is left out of the text either way, so every
    reader meets the file's first character first.

    @param raw: the file's bytes (bytes)
    @return: the decoded text and "utf-8", "utf-8-bom" or "lossy" (tuple)
    """
    try:
        # "utf-8-sig" is UTF-8 that drops one leading byte-order mark
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("utf-8-sig", errors="replace"), "lossy"
    return text, ("utf-8-bom" if raw.startswith(_UTF8_BOM) else "utf-8")


def _text_sha1(text: str) -> str:
    """Return the sha1 of a decoded text, the hash a manifest row records.

    @param text: the decoded text (str)
    @return: the forty hex digits of its UTF-8 bytes' sha1 (str)
    """
    return hashlib.sha1(text.encode()).hexdigest()


def text_sha1(raw: bytes) -> str:
    """Return the sha1 of a file's bytes as the scan reads them, so a file on disk
    is checked against its manifest row: the row records the first twelve digits.

    @param raw: the file's bytes (bytes)
    @return: the forty hex digits of the decoded text's sha1 (str)
    """
    return _text_sha1(_decode(raw)[0])


def _admit(repo: Path, rel: str, cfg: ScanConfig) -> tuple:
    """Apply every filter that follows the extension filter, reading the file once.
    Logic: excluded glob, then size, then the read, then binary content, then
    the decode, then minified text -- the first that refuses names the skip
    category.

    @param repo: the repository root (Path)
    @param rel: the file's repository-relative path (str)
    @param cfg: the scan configuration (ScanConfig)
    @return: (text, decode, None) when admitted, else (None, None, category) (tuple)
    """
    if any(fnmatch(rel, g) for g in cfg.exclude_globs):
        return None, None, "excluded_glob"
    path = repo / rel
    try:
        size = path.stat().st_size
    except OSError:
        return None, None, "unreadable"
    if size > cfg.max_file_bytes:
        return None, None, "too_large"
    try:
        raw = path.read_bytes()
    except OSError:
        return None, None, "unreadable"
    # a source EXTENSION is not proof of source CONTENT: a .js full of image
    # bytes is binary the analyst can't read and must not be fed to the LLM
    # as code -- cost waste and a privacy/robustness gap
    if _is_binary(raw):
        return None, None, "binary"
    text, decode = _decode(raw)
    # any extension: a single-line 300KB blob is generated content an analyst
    # cannot read, whether it is .js, .MIN.JS, .css or a SQL dump
    if cfg.skip_minified and _is_minified(text):
        return None, None, "minified"
    return text, decode, None


def read_inventory(repo: str | Path, cfg: ScanConfig, documents: bool = False) -> tuple:
    """Walk the repository once: the inventory, the text every unit was read as,
    and, when asked, the documents beside them.
    Logic: each candidate passes the folder, secret, include and extension
    filters, then the filters that need its bytes; an admitted file becomes a
    manifest row hashed over its decoded text, and that same text is kept. A
    file refused only for its extension, whose extension is a document's, is
    a document candidate and must pass every later filter to be kept.

    @param repo: the repository to scan (str or Path)
    @param cfg: the scan configuration (ScanConfig)
    @param documents: whether to keep the eligible documents' texts (bool)
    @return: the inventory (dict), unit path -> (text, decode) (dict) and document path -> (text, decode) (dict), as a tuple
    @raises FileNotFoundError: when the scan target is not a directory
    """
    repo = Path(repo)
    if not repo.is_dir():
        raise FileNotFoundError(f"scan target is not a directory: {repo}")
    candidates = _git_files(repo)
    no_git_walk = candidates is None
    if candidates is None:
        candidates = _walk_files(repo, cfg)

    # include_globs scoping: literals get set-lookup speed, wildcards fnmatch
    inc_literal = {g for g in cfg.include_globs
                   if not any(ch in g for ch in "*?[")}
    inc_pattern = [g for g in cfg.include_globs if g not in inc_literal]

    manifest, skipped, texts, document_candidates = [], defaultdict(list), {}, []
    for rel in candidates:
        if any(part in cfg.exclude_dirs for part in Path(rel).parts):
            skipped["excluded_dir"].append(rel)
            continue
        if cfg.redact_secret_files and _is_secret_file(rel):
            skipped["secret"].append(rel)      # never leaves the machine —
            continue                           # BEFORE the extension filter,
            # so a secret file is caught by NAME whatever its extension
        if cfg.include_globs and rel not in inc_literal \
                and not any(fnmatch(rel, g) for g in inc_pattern):
            skipped["not_included"].append(rel)
            continue
        if Path(rel).suffix.lower() not in cfg.include_ext:
            skipped["extension"].append(rel)
            if documents and rel.lower().endswith(DOC_EXTENSIONS):
                document_candidates.append(rel)
            continue
        text, decode, refused = _admit(repo, rel, cfg)
        if refused:
            skipped[refused].append(rel)
            continue
        texts[rel] = (text, decode)
        manifest.append({
            "path": rel,
            "bytes": len(text),
            "sha1": _text_sha1(text)[:12],   # the hash's first twelve hex digits
        })

    inventory = {"manifest": manifest, "batches": batch_manifest(manifest, cfg),
                 "skipped": {k: len(v) for k, v in skipped.items()},
                 "skipped_detail": dict(skipped),
                 "coverage_bounds": coverage_bounds(cfg, skipped,
                                                    no_git_walk=no_git_walk)}
    # a document already counts under "extension"; a later refusal only keeps
    # it from being a document, so it is never recorded a second time
    kept_documents = {}
    for rel in document_candidates:
        text, decode, refused = _admit(repo, rel, cfg)
        if not refused:
            kept_documents[rel] = (text, decode)
    return inventory, texts, kept_documents


def build_inventory(repo: str | Path, cfg: ScanConfig) -> dict:
    """Return one repository's inventory: its manifest, batches and skip record.

    @param repo: the repository to scan (str or Path)
    @param cfg: the scan configuration (ScanConfig)
    @return: "manifest", "batches", "skipped", "skipped_detail" and "coverage_bounds" (dict)
    @raises FileNotFoundError: when the scan target is not a directory
    """
    return read_inventory(repo, cfg)[0]


def batch_manifest(manifest: list, cfg: ScanConfig) -> list:
    """Directory-affine batches, capped by count and bytes. Factored out so
    incremental re-scans can re-batch just the changed subset."""
    by_dir = defaultdict(list)
    for m in manifest:
        by_dir[str(Path(m["path"]).parent)].append(m)
    batches, cur, cur_bytes = [], [], 0
    for d in sorted(by_dir):
        for m in sorted(by_dir[d], key=lambda x: x["path"]):
            if cur and (len(cur) >= cfg.batch_max_files
                        or cur_bytes + m["bytes"] > cfg.batch_max_bytes):
                batches.append(cur)
                cur, cur_bytes = [], 0
            cur.append(m["path"])
            cur_bytes += m["bytes"]
        if len(cur) >= cfg.batch_max_files // 2:
            batches.append(cur)
            cur, cur_bytes = [], 0
    if cur:
        batches.append(cur)
    return batches
