"""The NEXT screen as its own page — a single self-contained HTML file
rendering one scan (whole map, graph, library) with no cockpit around
it. The preview serve hands this file to a browser as-is.

The page carries: the root token blocks from the one token source, the
shared theme control (markup, boot and look imported from the shell —
never retyped), the screen from render_screen, and a footer stamp
naming the product and version that drew it, plus the source commit when
it was drawn from a checkout that tracks this module — so a reader can
tell WHAT produced the page from the page itself, without the page ever
naming a directory on the machine that made it.
"""
import argparse
import io
import os
import subprocess
import sys
from pathlib import Path

from . import embed_css, has_data, render_screen
from .. import __version__
from .. import design_tokens as _dt
from ..html_safe import esc, page_opening
from ..shell import THEME_BOOT_JS, THEME_SWITCH_CSS, THEME_SWITCH_HTML

_PAGE_CSS = """\
body { margin:0; background:var(--bg); color:var(--ink);
       font:14px/1.45 'DM Sans', system-ui, sans-serif; }
.pv-top { display:flex; align-items:center; gap:14px; padding:10px 18px;
          border-bottom:1px solid var(--line); }
.pv-title { font-weight:700; letter-spacing:.06em; }
.pv-absent { padding:48px 24px; color:var(--dim); font-size:15px; }
.pv-foot { padding:8px 18px; border-top:1px solid var(--line);
           color:var(--dim); font-size:11px;
           font-family:'JetBrains Mono', ui-monospace, Consolas, monospace; }
.cp-next-shell { display:flex; flex-direction:column;
                 height:calc(100vh - 92px); }
"""

# the click half of the shared control: flips the attribute the canvas
# palette observes, stores the choice under the one key the boot reads,
# and keeps both sides' pressed state and look in step. Each side listens
# for its own clicks; marking runs once at load, so the sides show the
# theme the boot already applied, and again after every choice.
_SWITCH_JS = """\
(function () {
  var root = document.documentElement;
  var sides = document.querySelectorAll('.cp-th-switch .cp-th');
  function legal(theme) { return theme === 'light' ? 'light' : 'dark'; }
  function mark() {
    var theme = legal(root.dataset.theme);
    for (var i = 0; i < sides.length; i += 1) {
      var pressed = sides[i].dataset.t === theme;
      sides[i].classList.toggle('cp-th-on', pressed);
      sides[i].setAttribute('aria-pressed', pressed ? 'true' : 'false');
    }
  }
  function choose(side) {
    var theme = legal(side.dataset.t);
    root.dataset.theme = theme;
    try { localStorage.setItem('ambit-cp-theme', JSON.stringify(theme)); } catch (err) {}
    mark();
  }
  for (var i = 0; i < sides.length; i += 1) {
    sides[i].addEventListener('click', choose.bind(null, sides[i]));
  }
  mark();
}());
"""


def _tracked_sha(folder, filename):
    """The short commit of the tree that tracks `filename` in `folder`, or
    None when no tree there tracks it.

    Steps: ask git whether this exact file is tracked by the repository
    around the folder; only if it is, ask that repository for its current
    commit. Asking for the commit alone would be wrong in the most common
    install layout -- a virtual environment inside the person's own project
    -- where the enclosing repository is theirs and its commit has nothing to
    do with what drew the page.

    A machine without git is an ordinary machine to install on, so a missing
    git answers None rather than stopping the page from being drawn."""
    try:
        tracked = subprocess.run(
            ["git", "ls-files", "--error-unmatch", "-z", "--", filename],
            cwd=str(folder), capture_output=True, text=True)
        if tracked.returncode != 0:
            return None
        head = subprocess.run(["git", "rev-parse", "--short", "HEAD"],
                              cwd=str(folder), capture_output=True, text=True)
    except OSError:
        return None
    sha = head.stdout.strip()
    return sha if head.returncode == 0 and sha else None


def _tree_stamp() -> str:
    """The provenance line: the product and its version, plus the source
    commit when this module was drawn from a checkout that tracks it.

    It never names a directory. The page it ends is a file people send on,
    and a folder here would hand a stranger the username and install layout
    of whoever made it. An installed copy names its version and nothing
    more, which is the complete honest answer for an installed copy."""
    stamp = f"ambitgraph {__version__}"
    sha = _tracked_sha(Path(__file__).resolve().parent, Path(__file__).name)
    return f"{stamp} · rendered from {sha}" if sha else stamp


def _affordance_line(server_notes) -> str:
    """The export's honesty sentence: which controls need a running
    process, and which work from the file. Today every control runs
    from the embedded payload, so an export with no notes says exactly
    that; a future server-only affordance declares itself in
    server_notes. A dead control is worse than an absent one — and a
    false limitation is the same defect mirrored."""
    if server_notes:
        return ("needs a running `ambit map` behind it: "
                + "; ".join(str(n) for n in server_notes)
                + " — everything else works from this file")
    return ("Saved as a file — every control on this page works from "
            "this file; nothing needs a running server")


def standalone_page(run_path: str, *, title: str = "UrCode preview",
                    as_export: bool = False, server_notes=None) -> str:
    css = (_dt.css_root(_dt.DARK) + "\n" + _dt.css_light_override() + "\n"
           + THEME_SWITCH_CSS + _PAGE_CSS + embed_css())
    # the page names no language and keeps its own viewport spelling; the theme boot is the first
    # thing in the body, so a stored choice applies before anything paints
    head = (page_opening(title, css, lang=None, viewport="width=device-width,initial-scale=1")
            + f"<script>{THEME_BOOT_JS}</script>")
    strip = (f'<div class="pv-top"><span class="pv-title">{esc(title)}'
             "</span>" + THEME_SWITCH_HTML + "</div>")
    if has_data(run_path):
        body = render_screen(run_path, as_export=as_export)
    else:
        # A PAGE WITH NO MAP IN IT TRAVELS TOO, so this branch answers the
        # same question the payload's location does: a file that leaves the
        # machine names no place on it. The path is omitted rather than
        # shortened, because a run directory's name is taken from the
        # scanned folder's own -- a basename still says something about the
        # machine that made the file, and it buys its reader nothing they
        # can act on, since they cannot scan a folder they do not have.
        # A SERVED page keeps the whole path: its reader is sitting at that
        # disk, and which run came up empty is the one useful thing an empty
        # page can tell them.
        where = "in this run directory" if as_export else f"at {esc(str(run_path))}"
        body = (f'<div class="pv-absent">No scan results {where}'
                " — the run directory has no "
                "results/edges.json + results/symbols.json; scan first, "
                "then bake again.</div>")
    # the file-sentence belongs ONLY to a page written as a file: on a
    # served page it would describe a state the reader is not in, so
    # the caller that writes the file asks for it explicitly
    aff = f" · {esc(_affordance_line(server_notes))}" if as_export else ""
    foot = f'<div class="pv-foot">{esc(_tree_stamp())}{aff}</div>'
    tail = f"<script>{_SWITCH_JS}</script></body></html>"
    return head + strip + body + foot + tail


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True, help="the run directory")
    ap.add_argument("--out", required=True, help="the page to write")
    ap.add_argument("--title", default="UrCode preview")
    ap.add_argument("--export", action="store_true",
                    help="the page is being written as a shareable "
                         "file: carry the affordance sentence")
    a = ap.parse_args(argv)
    page = standalone_page(a.run, title=a.title, as_export=a.export)
    # the page's folder is made when it is not there yet, every level of it
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    io.open(a.out, "w", encoding="utf-8", newline="\n").write(page)
    # the line names the out path, whose letters the stream's encoding may
    # lack when no parent set the streams (a console's code page): such a
    # letter is written as escape text, never raised after the page is
    # already written; the stream's encoding itself is left as it is
    try:
        sys.stdout.reconfigure(errors="backslashreplace")
    except (AttributeError, ValueError):
        pass
    print(f"preview written: {a.out} ({len(page)} B)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
