"""The Manager screen's standing prompts — the copy-ready texts a user
pastes into a new assistant chat, each DECLARED as one portal entry:
{"path": <file>, "about": <optional lead-in>}.

DATA-DRIVEN BY DESIGN, files, not folders: the canonical texts
live where their owners keep them, so the portal names each FILE explicitly
— never a folder to sweep, never a render-side copy (two copies of one
fact is how a page shows a stale truth with a straight face).

Body extraction by suffix: a .txt file's whole content IS the copyable
body; a .md file is a document (ownership prose, versioning) whose
copyable body is its FIRST fenced code block — the reader must never
hand a user versioning notes to paste. Titles come from the
filename stem: dashes/underscores become spaces, first letter up.

Mirrors the reports/urcode reading contract: NEVER RAISES; no declared
prompts is simply no block; a declared file that is missing, unreadable,
or empty of copyable text arrives as words for the screen to say — a
silent skip is the quietest failure a page can have.
"""
import re
from pathlib import Path

_FENCE_RE = re.compile(r"^```[^\n]*\n(.*?)^```\s*$",  # matches a fenced code block, capturing its body
                       re.S | re.M)


def _title(name: str) -> str:
    """Return name as a display title: dashes and underscores become spaces, first letter up.

    @param name: a prompt file's stem (str)
    @return: the stem with "-"/"_" turned to spaces, whitespace collapsed, its first
             character upper-cased and the rest lower-cased; name itself when that leaves nothing (str)
    """
    words = name.replace("-", " ").replace("_", " ").strip()  # dashes/underscores become spaces, trimmed
    words = " ".join(words.split())   # collapses any run of whitespace left behind to single spaces
    # capitalizes only the first character; the rest is lowered
    return (words[:1].upper() + words[1:].lower()) if words else name


def _body(path: Path, text: str) -> tuple:
    """Return the copyable body extracted from a prompt file, or why it has none.
    Logic: a .md file's body is its first fenced code block; any other
    suffix's whole text is the body; either way an empty result is an error.

    @param path: the prompt file's path, read only for its suffix (Path)
    @param text: the file's full text (str)
    @return: (body, error) — exactly one is None (tuple)
    """
    if path.suffix.lower() == ".md":
        m = _FENCE_RE.search(text)   # m: the match against the first fenced code block, if any
        if not m:
            return None, ("no fenced code block to copy — a .md prompt "
                          "document must fence the block the user "
                          "pastes")
        body = m.group(1)
    else:
        body = text
    if not body.strip():
        return None, ("the copyable text is empty — an empty prompt "
                      "cannot be pasted anywhere")
    return body, None


def read_prompts(portal) -> dict:
    """Return every declared prompt's copy-ready text, or why it could not be read, never raising.
    Logic: resolves each declared path against the portal's own directory,
    reads it, extracts its copyable body, and turns a failure into that prompt's
    error entry (or one "prompts" entry for the whole declaration) instead of raising.

    @param portal: the loaded portal config (object)
    @return: {"declared": bool, "prompts": a list in declared order, each
             {"name", "title", "about", "text"} or {"name", "error"}} (dict)
    """
    out = {"declared": False, "prompts": []}
    try:
        entries = getattr(portal, "prompts", None)
        if not entries:
            return out
        out["declared"] = True  # records that prompts were declared at all
        base = (portal.path.parent if getattr(portal, "path", None) is not None
                else Path("."))  # portal.json's own directory, or "." when portal carries no path
        for entry in entries:
            raw = entry.get("path") or ""
            # p: an absolute declared path used as-is, else resolved against base
            p = Path(raw) if Path(raw).is_absolute() else base / raw
            name = p.stem
            if not p.is_file():
                out["prompts"].append({  # this entry's not-found error row
                    "name": name,
                    "error": f"the declared prompt file {p} was not found"})
                continue
            try:
                text = p.read_text(encoding="utf-8")
            except OSError as e:
                out["prompts"].append({"name": name, "error": str(e)})  # this entry's read-error row
                continue
            body, err = _body(p, text)  # body: the copyable text; err: why there is none
            if err:
                out["prompts"].append({"name": name, "error": err})  # this entry's extraction-error row
                continue
            out["prompts"].append({"name": name, "title": _title(name),  # this entry's full success row
                                   "about": entry.get("about"),
                                   "text": body})
    except Exception as e:  # noqa: BLE001 — the never-raises contract
        out["prompts"].append({"name": "prompts",  # one row for a failure in the declaration itself
                               "error": f"the prompts declaration could "
                                        f"not be read: {e}"})
    return out
