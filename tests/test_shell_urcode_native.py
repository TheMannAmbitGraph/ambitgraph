"""What holds around the embedded next shell on the UrCode screen.

`test_the_iframe_is_dead_unconditionally` — no <iframe> in the urcode
section, with or without a fragment in the map box's export.

`test_the_reader_still_refuses_a_global_css_fragment` — `read_urcode`
refuses a fragment carrying page-global CSS (`html`/`body`/`:root`
rules) and its note says so.

`test_inlining_does_not_restyle_my_document` — the seam-collision pin:
the shell's own `:root` tokens are byte-identical with and without a
fragment in the export.

`test_the_next_shell_replaces_the_fragment_panes` — whatever fragments
the map box exported, the screen renders no fragment pane, no view tile
and no `target="_blank"` link.

`test_a_hidden_pane_is_hidden_by_the_stylesheet_not_only_the_attribute`
— the stylesheet rule that forces display on the embed pane carries its
own `[hidden]` override, so the attribute is never silently defeated.

`test_the_embed_pane_carries_no_border_in_any_state` — every stylesheet
rule that targets the embed pane is border-free, hover included.
"""
import re

from ambitgraph.shell import _SHELL_CSS, build_shell
from ambitgraph.urcode import read_urcode

from test_shell import run_fixture


class _Portal:
    def __init__(self, root):
        self.urcode_root = root
        self.path = None


FRAGMENT = (
    '<style>.cm-canvas-wrap{position:relative}'
    '.cm-zoom{border:1px solid #ccc}</style>'
    '<div class="cm-canvas-wrap"><svg viewBox="0 0 100 100">'
    '<rect width="10" height="10"></rect></svg>'
    '<a href="library.html">Library view</a></div>'
    '<script>document.getElementById && void 0;</script>')

EMBED_FILES = {"graph": "graph.html", "whole": "overview.html",
               "library": "library.html"}


def _root(tmp_path, fragment=True, export=True, fragments=None):
    """fragments: iterable of view keys to write embed files for; the
    legacy fragment=True writes graph's alone (the pre-ur5 fixtures)."""
    keys = tuple(fragments) if fragments is not None else (
        ("graph",) if fragment else ())
    out = tmp_path / f"map-out-{'-'.join(keys) or 'bare'}-e{int(export)}"
    run = out / "run-20260905T120000Z"
    run.mkdir(parents=True)
    (run / "scan.json").write_text('{"repo": "C:/x"}', encoding="utf-8")
    if export:
        for f in ("index.html", "map.html", "overview.html"):
            (out / f).write_text("<html>x</html>", encoding="utf-8")
    if keys:
        (out / "embed").mkdir()
    for key in keys:
        marker = FRAGMENT.replace('viewBox="0 0 100 100"',
                                  f'viewBox="0 0 100 10{("graph", "whole", "library").index(key)}"')
        (out / "embed" / EMBED_FILES[key]).write_text(marker,
                                                      encoding="utf-8")
    return out


def _screen(tmp_path, **kw):
    root = _root(tmp_path, **kw)
    u = read_urcode(_Portal(str(root)))
    html = build_shell([run_fixture()], None, [], [], urcode=u)
    return html, html.split('<section data-screen="urcode">')[1].split(
        '<section data-screen="')[0]


def test_the_iframe_is_dead_unconditionally(tmp_path):
    _, with_frag = _screen(tmp_path, fragment=True)
    assert "<iframe" not in with_frag
    _, without = _screen(tmp_path, fragment=False)
    assert "<iframe" not in without


# The embedded next shell is the urcode surface; its own tests are in
# tests/test_shell_urcode_next.py. This file pins what holds around it:
# the iframe stays dead, the seam-collision guard (a fragment or embed
# never restyles the host), the `[hidden]` stylesheet override, the
# border ban, and read_urcode's refusal of a page-global-CSS fragment.


def test_the_reader_still_refuses_a_global_css_fragment(tmp_path):
    # the PRODUCER-SIDE refusal logic outlives the panes that showed it:
    # read_urcode must keep refusing a fragment carrying page-global css
    # (the contract stands for any future consumer of the embed files)
    root = _root(tmp_path, fragment=False)
    (root / "embed").mkdir()
    (root / "embed" / "graph.html").write_text(
        '<style>html,body{font:14px Arial} :root{--card:#000} '
        '.cm-canvas-wrap{position:relative}</style>'
        '<div class="cm-canvas-wrap"><svg></svg></div>',
        encoding="utf-8")
    u = read_urcode(_Portal(str(root)))
    assert not u.get("embed_graph"), "a global-css fragment was accepted"
    assert "global" in u.get("embed_note_graph", "").lower()


def test_inlining_does_not_restyle_my_document(tmp_path):
    # the seam-collision pin: the shell's OWN root tokens and body font
    # must be byte-identical with and without the fragment inlined —
    # a fragment shipping global css (html/body/:root/*) breaks this
    html_with, _ = _screen(tmp_path, fragment=True)
    html_without, _ = _screen(tmp_path, fragment=False)

    def my_root(h):
        return re.search(r":root \{ --ink:.*?\}", h, re.S).group(0)

    assert my_root(html_with) == my_root(html_without)


GLOBAL_FRAGMENT = (
    '<style>html,body{font:14px Arial} :root{--card:#000} '
    '.cm-canvas-wrap{position:relative}</style>'
    '<div class="cm-canvas-wrap"><svg></svg></div>')


def test_the_next_shell_replaces_the_fragment_panes(tmp_path):
    # the successor's one cross-file pin here: whatever fragments the map
    # box exported, the screen renders NO fragment panes and NO tiles —
    # the next-shell (or its honest absence) is the whole surface now
    _, screen = _screen(tmp_path,
                        fragments=("graph", "whole", "library"))
    assert "cp-urcode-embed" not in screen
    assert "data-urcode-jump" not in screen
    assert 'target="_blank"' not in screen


def test_a_hidden_pane_is_hidden_by_the_stylesheet_not_only_the_attribute():
    # attribute-level facts cannot show it: a bare
    # `.cp-urcode-embed { display:block }` OVERRIDES the
    # `hidden` attribute's UA-sheet display:none (any author rule beats
    # the UA sheet), and every pane would render AT ONCE — stacked, not
    # switched. A stylesheet that forces display on a class must carry
    # that class's own [hidden] override, or the attribute is a lie the
    # DOM tells the tests while the pixels disagree.
    rules = re.findall(r"([^{}]+)\{([^}]*)\}", _SHELL_CSS)
    forcing = [b for s, b in rules
               if "cp-urcode-embed" in s and "[hidden]" not in s
               and "display" in b]
    assert forcing, "the pane class no longer sets display — re-point me"
    override = [b for s, b in rules
                if "cp-urcode-embed[hidden]" in s.replace(" ", "")]
    assert override and any(
        "display:none" in b.replace(" ", "") for b in override), (
        "no `.cp-urcode-embed[hidden]{display:none}` override — the "
        "hidden attribute is silently defeated and the panes stack")


def test_the_embed_pane_carries_no_border_in_any_state():
    # a :hover rule can draw a border the resting state does not have.
    # Borderless means EVERY state. Every stylesheet rule that targets
    # the embed pane must be border-free, hover included.
    for selectors, body in re.findall(r"([^{}]+)\{([^}]*)\}", _SHELL_CSS):
        if "cp-urcode-embed" in selectors:
            assert "border" not in body, (
                f"the embed pane draws a border via: {selectors.strip()}")
