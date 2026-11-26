"""Read the UrCode map's output contract for the shell's UrCode tab.

This module reads only the FILES the map writer emits; it imports nothing
from the map writer's internals, so the two can evolve independently.
It NEVER RAISES: any failure resolves to an empty result the tab renders
as "no map".

The on-disk contract, as the map writer emits it:
  <root>/run-<UTC>Z/scan.json      marks that the map ran — the newest run
                                   dir carrying the file; both the served
                                   and exported modes write it
  <root>/index.html, map.html      an export's Library and Graph pages
  <root>/overview.html             the Whole-map (islands) view
  <root>/embed/graph.html          a view's EMBED FRAGMENT (canvas +
  <root>/embed/overview.html       scoped script, no chrome, per-view
  <root>/embed/library.html        ids, resize-tolerant) — inlined
                                   natively by the shell, never framed
  <root>/ambitgraph-map.export.json  the export manifest (optional)

serve.json is deliberately NOT read here: the tab shows the export's own
files inline and makes no claim about a live server. A root still carrying
a serve record renders nothing from it — which also means any stop
credential inside it can never leak through this reader, because the file
is never opened.
"""
import json
import re
from pathlib import Path

_RUN_DIR = re.compile(r"^run-(\d{8}T\d{6}Z)$")  # matches a run-<stamp>Z folder name, capturing the stamp

# the consumer-side guard: a fragment whose styles carry PAGE-GLOBAL
# selectors (html / body / :root / *) would repaint the embedding page
# if inlined verbatim — refused with words, never trusted hopefully
# (the producer scopes; this guard makes the page safe whatever arrives)
_PAGE_GLOBAL_CSS = re.compile(r"(?:^|[{}]|>)\s*"
                              r"(?:html\b[^{]*|body\b[^{]*|:root|\*)\s*\{")

# one embed fragment per view, beside the export's own pages
_EMBED_FILES = (("graph", "graph.html"), ("whole", "overview.html"),
                ("library", "library.html"))


def _empty(declared=False, root=""):
    """Return the tab's all-blank result shape, before any run is found.

    @param declared: whether the portal declared a urcode_root at all (bool)
    @param root: the resolved urcode_root, or "" when none was declared (str)
    @return: a dict with every field read_urcode can fill, each blank/False/None (dict)
    """
    out = {"declared": declared, "root": root, "ran": False, "run_dir": "",
           "stamp": "", "scan": None, "scan_error": "", "library": "",
           "graph": "", "whole": ""}
    for key, _ in _EMBED_FILES:  # key: each view's name; the filename itself is unused here
        out[f"embed_{key}"] = ""  # blanks this view's embed fragment slot
        out[f"embed_note_{key}"] = ""  # blanks this view's embed-refusal note slot
    return out


def read_urcode(portal) -> dict:
    """Resolve the UrCode tab's whole truth from the map writer's own output files.
    Logic: finds the newest run-<UTC>Z folder carrying scan.json, reads it, resolves the
    Library/Graph/Whole page files to URIs, and reads each view's embed fragment, refusing
    one whose CSS carries page-global selectors. Never raises: an unreadable scan.json is
    recorded in scan_error, and any other failure yields _empty().

    @param portal: the portal object whose `urcode_root` (and `path`, for resolving a
                   relative root) this reads (object)
    @return: a dict of the tab's fields -- declared/root/ran/run_dir/stamp/scan/scan_error/
             library/graph/whole, plus embed_<view>/embed_note_<view> per view (dict)
    """
    try:
        raw = getattr(portal, "urcode_root", None)
        if not raw:
            return _empty()
        # base: the portal's own directory, used to resolve a relative urcode_root
        base = (portal.path.parent if getattr(portal, "path", None) is not None
                else Path("."))
        root = Path(raw) if Path(raw).is_absolute() else base / raw  # root: urcode_root, resolved
        out = _empty(declared=True, root=str(root))
        if not root.is_dir():
            return out            # no folder means no tab, and no error
        runs = []
        for p in root.iterdir():  # p: one entry directly under root
            m = _RUN_DIR.match(p.name)  # m: this entry's run-<UTC>Z match, if any
            if m and p.is_dir() and (p / "scan.json").is_file():
                runs.append((m.group(1), p))
        if not runs:
            return out
        # the fixed-width UTC stamp sorts lexicographically in chronological order,
        # so max(runs) picks the newest run that actually carries scan.json
        stamp, run = max(runs)
        out.update({"ran": True, "run_dir": run.name, "stamp": stamp})
        try:
            scan = json.loads((run / "scan.json").read_text(encoding="utf-8-sig"))
            out["scan"] = scan if isinstance(scan, dict) else {}  # keeps a dict scan, else an empty one
            if not isinstance(scan, dict):
                out["scan_error"] = "scan.json is not a JSON object"  # records why scan is unusable
        except (OSError, ValueError) as e:
            out["scan_error"] = f"scan.json could not be read ({e.__class__.__name__})"  # the read failure
        if (root / "index.html").is_file():
            out["library"] = (root / "index.html").resolve().as_uri()  # the Library page's file:// URI
        if (root / "map.html").is_file():
            out["graph"] = (root / "map.html").resolve().as_uri()  # the Graph page's file:// URI
        if (root / "overview.html").is_file():
            # the Whole-map (islands) view
            out["whole"] = (root / "overview.html").resolve().as_uri()
        for key, fname in _EMBED_FILES:  # key: the view's name; fname: its embed fragment's filename
            # a view's embed fragment: canvas + scoped script only,
            # inlined NATIVELY by the shell — never framed, never linked
            # out. Unreadable or refused = that view's pane shows the
            # note in words.
            emb = root / "embed" / fname
            if not emb.is_file():
                continue
            try:
                text = emb.read_text(encoding="utf-8")
            except OSError:
                text = ""
            if not text:
                continue
            if _PAGE_GLOBAL_CSS.search(text):
                out[f"embed_note_{key}"] = (  # this view's refusal note
                    "the map's embed fragment for this view carries "
                    "page-global styles, so it stays words on this "
                    "page until the fragment is embed-safe")
            else:
                out[f"embed_{key}"] = text  # this view's embed fragment, safe to inline
        return out
    except Exception:  # the never-raises promise, structurally
        return _empty()
