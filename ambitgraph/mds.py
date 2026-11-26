"""Apply an mds-edits bundle exported from the Cockpit's Library onto the
real files.

Trust shape: the Cockpit page writes NOTHING — edits ride a downloaded
bundle, and THIS module (run by the IDE chat on the human's word) is the
only writer. Every write is validated against the RECOMPUTED asset
allowlist, never the bundle's own claims:

- unknown path            → refused (the bundle can never write outside the
                            Library's asset list);
- locked (manager-set)    → refused (the CONTROL edge: holder-immutable);
- not free-text editable  → refused (structured configs would break tools);
- base fingerprint drift  → refused (the file changed since the edit was
                            made — never silently clobber the newer text);
- identical text          → skipped as unchanged.

Applied edits are versioned BEFORE the write: the base file and a unified
diff land under <runs>/mds-versions/<stamp>/ — reversibility is a copy-back.
Line endings are preserved: the browser edits LF text; a CRLF file gets its
CRLF back on write.
"""
import difflib
import hashlib
import json
from pathlib import Path

BUNDLE_KIND = "ambit-mds-edits"
_REASONS = {
    "unknown": "not a known instruction asset — the bundle can only write "
               "inside the Library's allowlist",
    "locked": "manager-set — immutable to the holder (the control edge is "
              "enforced here, not by the bundle)",
    "not_editable": "not free-text editable — structured config edited via "
                    "its own tooling, never a textarea",
    "drift": "the file changed since this edit was made — re-open it in "
             "the Cockpit and re-edit",
}


def load_bundle(path: Path) -> dict:
    """Return the parsed edits bundle at `path`.

    @param path: the bundle JSON file's path (Path)
    @return: the parsed bundle (dict)
    @raises ValueError: when the file is not a dict, its "kind" is not
             BUNDLE_KIND, or its "edits" is not a list
    """
    p = Path(path)   # p: path, as a Path even when called with a str
    data = json.loads(p.read_text(encoding="utf-8"))
    # the three shape checks the rest of this module relies on: a dict, the
    # right "kind", and an "edits" list to iterate
    if not isinstance(data, dict) or data.get("kind") != BUNDLE_KIND \
            or not isinstance(data.get("edits"), list):
        raise ValueError(f"{p} is not an mds-edits bundle (expected "
                         f'{{"kind": "{BUNDLE_KIND}", "edits": [...]}})')
    return data


def newest_downloads_bundle() -> Path:
    """Return the newest mds-edits*.json file in ~/Downloads.
    Logic: convenience for the documented flow, where the browser drops the
    export into ~/Downloads.

    @return: the most recently modified matching file's path (Path)
    @raises FileNotFoundError: when ~/Downloads has no matching file, or
             does not exist
    """
    downloads = Path.home() / "Downloads"
    # newest-first by modification time; [] when ~/Downloads itself is absent
    candidates = sorted(downloads.glob("mds-edits*.json"),
                        key=lambda p: p.stat().st_mtime, reverse=True) \
        if downloads.is_dir() else []
    if not candidates:
        raise FileNotFoundError(f"no mds-edits*.json in {downloads} — pass "
                                f"the bundle path explicitly")
    return candidates[0]   # the newest match, first after the sort above


def _resolve(path_value, runs_dir: Path) -> Path:
    """Return an edit-bundle path resolved to an absolute location.

    @param path_value: the path as the bundle or asset list wrote it,
             absolute or relative (str or Path)
    @param runs_dir: the directory a relative path is resolved against (Path)
    @return: the absolute, resolved path (Path)
    """
    p = Path(path_value)   # p: path_value as a Path, before resolving it
    return (p if p.is_absolute() else Path(runs_dir) / p).resolve()


def _dominant_crlf(raw: bytes) -> bool:
    """Return whether CRLF line endings outnumber lone LF endings in `raw`.

    @param raw: the file's raw bytes (bytes)
    @return: True when CRLF pairs are strictly more common than bare-LF
             endings (bool)
    """
    crlf = raw.count(b"\r\n")
    # every LF includes CRLF's own LF, so subtracting crlf isolates bare LF
    return crlf > (raw.count(b"\n") - crlf)


def apply_bundle(bundle: dict, assets: list, runs_dir: Path,
                 stamp: str) -> dict:
    """Apply an edits bundle's edits, writing only what the allowlist and the
    base fingerprint still permit.
    Logic: resolves every asset and edit path against `runs_dir`, refuses an
    edit whose path, lock, editability or base sha1 fails the asset's
    record, skips an edit whose text is unchanged, and otherwise versions
    the file before writing the new text back with its own line endings.

    @param bundle: the parsed edits bundle, as `load_bundle` returns it (dict)
    @param assets: the Library's recomputed asset records, each carrying
             path, locked, editable (list of dict)
    @param runs_dir: the directory every relative path resolves against, and
             under which this apply's version directory is written (Path)
    @param stamp: this apply's version-directory name (str)
    @return: {"applied", "refused", "unchanged", "version_dir"} — the first
             three each a list of per-edit records; version_dir is the
             versioning directory's path, or None when nothing was applied
             (dict)
    """
    runs_dir = Path(runs_dir)
    by_path = {}
    for a in assets:              # a: one asset record from the Library's allowlist
        if a.get("path"):
            by_path[_resolve(a["path"], runs_dir)] = a   # index the asset by its resolved absolute path

    vdir = runs_dir / "mds-versions" / stamp   # this apply's own version directory, under runs_dir
    applied, refused, unchanged = [], [], []   # three empty result lists, filled as edits are processed

    def refuse(edit, why_key):
        """Record one refused edit with its reason.

        @param edit: the edit record, as the bundle wrote it (dict)
        @param why_key: a key into _REASONS naming why this edit is refused (str)
        """
        refused.append({"edit": edit, "why": _REASONS[why_key]})   # pair the edit with its refusal reason

    for e in bundle.get("edits", []):   # e: one edit record from the bundle
        target = _resolve(e.get("path", ""), runs_dir)
        asset = by_path.get(target)
        if asset is None:
            refuse(e, "unknown")
            continue
        if asset.get("locked"):
            refuse(e, "locked")
            continue
        if not asset.get("editable"):
            refuse(e, "not_editable")
            continue
        raw = target.read_bytes()
        if hashlib.sha1(raw).hexdigest() != e.get("base_sha1"):   # file's hash vs the edit's base hash
            refuse(e, "drift")
            continue
        old_text = raw.decode("utf-8", "replace")
        new_text = str(e.get("text", ""))
        # CRLF-normalized so a line-ending-only change counts as unchanged
        if old_text.replace("\r\n", "\n") == new_text.replace("\r\n", "\n"):
            unchanged.append({"edit": e})
            continue

        # version BEFORE the write: base bytes + a unified diff
        vdir.mkdir(parents=True, exist_ok=True)
        name = target.name
        backup = vdir / name
        n = 2                              # n: the disambiguating suffix tried next
        while backup.exists():            # two assets sharing a basename
            backup = vdir / f"{target.stem}-{n}{target.suffix}"
            n += 1
        backup.write_bytes(raw)
        # unified diff of the CRLF-normalized old vs new text, keepends so
        # difflib's own line boundaries match the text being compared
        diff = "".join(difflib.unified_diff(
            old_text.replace("\r\n", "\n").splitlines(keepends=True),
            new_text.replace("\r\n", "\n").splitlines(keepends=True),
            fromfile=f"a/{name}", tofile=f"b/{name}"))
        # saves the unified diff beside the backup, named with a ".diff" suffix
        (Path(str(backup) + ".diff")).write_text(diff, encoding="utf-8",
                                                 newline="\n")

        out = new_text.replace("\r\n", "\n").encode("utf-8")   # CRLF-normalized text, encoded to bytes
        if _dominant_crlf(raw):
            out = out.replace(b"\n", b"\r\n")   # raw's own file favored CRLF
        target.write_bytes(out)
        applied.append({"edit": e, "target": str(target),
                        "backup": str(backup),
                        "sha1_after": hashlib.sha1(out).hexdigest()})   # hash of the bytes written

    if applied:
        # one manifest row per applied edit (a: its record) and per refused
        # edit (r: its record), for a human inspecting mds-versions/<stamp>/
        (vdir / "manifest.json").write_text(
            json.dumps({"stamp": stamp,
                        "applied": [{"path": a["target"],   # this edit's target file path
                                     "backup": a["backup"],   # this edit's backup copy's path
                                     "sha1_after": a["sha1_after"]}   # hash of the bytes written
                                    for a in applied],
                        "refused": [{"path": r["edit"].get("path", ""),   # the refused edit's path, if any
                                     "why": r["why"]} for r in refused]},   # why this edit was refused
                       indent=1),
            encoding="utf-8", newline="\n")
    return {"applied": applied, "refused": refused, "unchanged": unchanged,
            "version_dir": str(vdir) if applied else None}
