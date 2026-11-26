"""The action-items list, read for the shell's Action items tab: what needs
attention is ALWAYS the first thing shown, numbered, with long guides written
for a reader with zero context.

The action-items list's file (authored separately; its path is declared by
the portal, never spelled here): a
"Last updated:" line; any unnumbered "## …" sections before the items (an
intro); then "## N. NEEDED — title" / "## N. OPTIONAL — title" sections each
carrying its guide; "## Done" at the bottom, with finished items
beneath it as "## N. …" or "### N. …" headings (the list's writer files them
as "### N. ✔ DONE <date> — title"); any prose directly under "## Done" is the
section's own note. NOTHING under Done is dropped — the writer's words never
vanish because of where they sit. The reader and the renderer read the file
with ONE grammar: inside a ``` fence no line is a heading, for either of
them (a guide may tell its reader to paste a "## …" section into a file). This
module reads that FILE and imports
nothing from the code that produces it. NEVER RAISES. A missing file is "no
list yet", never an alarm; a file with no recognisable heading is the one
alarm (a writer that ran and produced a broken file).

`render_guide` turns a guide into HTML SAFELY: every character is escaped
first, then only a whitelist of shapes is drawn — paragraphs, `**bold**`,
`*italic*`, `` `code` ``, "- " bullet lists, "1. " numbered lists, "### "
sub-headings, "---" rules, and ``` fenced copy blocks (verbatim, lines kept,
no inline shapes read inside). No link is followed, no tag survives from the
text. The file wraps its lines at ~72 columns, so a paragraph (or a list
item with its indented continuation) is joined into ONE text before the
inline shapes are read — a bold or an italic may cross a wrap.
"""
import re
from pathlib import Path

from .html_safe import esc

_ITEM = re.compile(r"^## (\d+)\. (NEEDED|OPTIONAL)\s*[—–-]\s*(.+?)\s*$")
_DONE = re.compile(r"^## Done\b", re.I)
_HEAD = re.compile(r"^## (.+?)\s*$")
_UPDATED = re.compile(r"^Last updated:\s*(.+?)\s*$", re.M)
_DONE_ITEM = re.compile(r"^(\d+)\.\s+(.+?)\s*$")
_BOLD = re.compile(r"\*\*(.+?)\*\*")
# a single star pair hugging its text; "2 * 3 * 4" is arithmetic, not italics
_ITAL = re.compile(r"(?<![\w*])\*(?=\S)(.+?)(?<=\S)\*(?![\w*])")
_CODE = re.compile(r"`([^`]+)`")
_OL = re.compile(r"^\d+\.\s+")
_UL = re.compile(r"^[-*]\s+")


def _empty(declared=False, path=""):
    return {"declared": declared, "path": path, "exists": False,
            "malformed": "", "updated": "", "intro": [], "needed": [],
            "optional": [], "done": [], "done_note": "", "opens_first": False}


def _parse(text: str) -> dict:
    out = _empty(declared=True)
    out["exists"] = True
    m = _UPDATED.search(text)
    out["updated"] = m.group(1) if m else ""
    sections = []                       # (kind, n, title, body_lines)
    current = None
    in_done = False
    fenced = False                      # inside ``` … ```: no line is a heading
    for ln in text.splitlines():
        if ln.strip().startswith("```"):
            fenced = not fenced
            if current is not None:
                current[3].append(ln)
            continue
        if fenced:
            if current is not None:
                current[3].append(ln)
            continue
        if ln.startswith("## ") and _DONE.match(ln) and not in_done:
            # the FIRST "## Done" opens the section; a later one is just
            # another heading under Done and is kept like any other
            in_done = True
            current = ("donenote", None, "Done", [])
            sections.append(current)
            continue
        if in_done and (ln.startswith("## ") or ln.startswith("### ")):
            # under Done every heading is a finished item; numbered or not,
            # it is kept — nothing under Done is dropped
            text_ = ln.lstrip("#").strip()
            dm = _DONE_ITEM.match(text_)
            n = int(dm.group(1)) if dm else None
            title = dm.group(2) if dm else text_
            current = ("done", n, title, [])
            sections.append(current)
            continue
        if ln.startswith("## "):
            im = _ITEM.match(ln)
            if im:
                n, kind, title = int(im.group(1)), im.group(2), im.group(3)
                current = (kind.lower(), n, title, [])
            else:
                # a bare "## " marker has no title; it is still a section —
                # its text is kept, the items after it are still items
                current = ("intro", None, ln[3:].strip() or "(untitled)", [])
            sections.append(current)
            continue
        if current is not None:
            current[3].append(ln)
    if not sections:
        out["malformed"] = ("the file carries no '## ' heading at all — it "
                           "could not be read as the list")
        return out
    for kind, n, title, lines in sections:
        body = "\n".join(lines).strip()
        row = {"n": n, "title": title, "body": body}
        if kind == "needed":
            out["needed"].append(row)
        elif kind == "optional":
            out["optional"].append(row)
        elif kind == "done":
            out["done"].append(row)
        elif kind == "intro":
            out["intro"].append(row)
        elif kind == "donenote":
            out["done_note"] = body        # the prose directly under "## Done"
    if not (out["needed"] or out["optional"] or out["done"] or out["intro"]):
        out["malformed"] = ("the file has headings but no numbered NEEDED or "
                           "OPTIONAL item and no Done section — it could not "
                           "be read as the list")
    out["opens_first"] = bool(out["needed"])
    return out


def read_action_items(portal) -> dict:
    """The action-items list as the tab shows it, read from the file the
    portal declares and resolved once at build time. NEVER RAISES."""
    try:
        raw = getattr(portal, "action_items_file", None)
        if not raw:
            return _empty()
        base = (portal.path.parent if getattr(portal, "path", None) is not None
                else Path("."))
        path = Path(raw) if Path(raw).is_absolute() else base / raw
        if not path.is_file():
            return _empty(declared=True, path=str(path))
        text = path.read_bytes().decode("utf-8-sig", "replace")
        out = _parse(text)
        out["path"] = str(path)
        return out
    except Exception as e:  # the never-raises promise, structurally
        out = _empty(declared=True)
        out["exists"] = True
        out["malformed"] = f"the file could not be read ({e.__class__.__name__})"
        return out


def _inline(s: str) -> str:
    """Escape, then draw the inline shapes — with every code span lifted out
    FIRST so a star inside a command (`ls *.py`) is a star, never italics."""
    # the lift's marker is NUL-digits-NUL; a NUL in the SOURCE (the lenient
    # decode keeps one) must never impersonate it — so no NUL survives esc,
    # and the restore is total anyway (an unknown index is left as text)
    s = esc(s).replace("\x00", "�")
    spans = []

    def lift(m):
        spans.append(m.group(1))
        return f"\x00{len(spans) - 1}\x00"

    def restore(m):
        i = int(m.group(1))
        return f"<code>{spans[i]}</code>" if i < len(spans) else m.group(0)

    s = _CODE.sub(lift, s)
    s = _BOLD.sub(lambda m: f"<b>{m.group(1)}</b>", s)
    s = _ITAL.sub(lambda m: f"<i>{m.group(1)}</i>", s)
    return re.sub(r"\x00(\d+)\x00", restore, s)


def render_guide(text: str) -> str:
    """A guide's markdown as safe HTML — escaped first, whitelist second.
    A paragraph and a list item are each joined into one text BEFORE the
    inline shapes are read, so a bold or an italic may cross a wrapped line."""
    out, para, lst = [], [], None        # lst: ("ol"|"ul", [raw items])

    def flush_para():
        if para:
            out.append(f'<p>{_inline(" ".join(para))}</p>')
            para.clear()

    def flush_list():
        nonlocal lst
        if lst:
            tag, items = lst
            out.append(f'<{tag}>' + "".join(f"<li>{_inline(x)}</li>" for x in items)
                       + f'</{tag}>')
            lst = None

    fence = None                          # inside ``` … ```: raw lines, verbatim
    for ln in (text or "").splitlines():
        s = ln.rstrip()
        if fence is not None:
            if s.strip().startswith("```"):
                out.append(f"<pre><code>{esc(chr(10).join(fence))}</code></pre>")
                fence = None
            else:
                fence.append(s)
            continue
        if s.strip().startswith("```"):   # a copy block: no inline shapes inside
            flush_para(); flush_list(); fence = []; continue
        if not s.strip():
            flush_para(); flush_list(); continue
        if s.strip() == "---":
            flush_para(); flush_list(); out.append("<hr>"); continue
        if s.startswith("### "):
            flush_para(); flush_list()
            out.append(f"<h4>{_inline(s[4:])}</h4>"); continue
        stripped = s.lstrip()
        if _OL.match(stripped) or _UL.match(stripped):
            flush_para()
            tag = "ol" if _OL.match(stripped) else "ul"
            item = (_OL.sub("", stripped, 1) if tag == "ol"
                    else _UL.sub("", stripped, 1))
            if lst and lst[0] == tag:
                lst[1].append(item)
            else:
                flush_list(); lst = (tag, [item])
            continue
        if lst and s.startswith("  "):     # a wrapped list line, kept raw
            lst[1][-1] += " " + stripped
            continue
        flush_list()
        para.append(stripped)
    if fence is not None:                 # never closed: its lines still show
        out.append(f"<pre><code>{esc(chr(10).join(fence))}</code></pre>")
    flush_para(); flush_list()
    return "".join(out)
