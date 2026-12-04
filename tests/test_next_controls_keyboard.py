"""The map page's controls, driven the way a reader drives them: keys, clicks, typing.

The pins open the REAL standalone page (every served module, the wiring, the
payload) in a headless browser and press the controls a keyboard reaches: the
side rail's items, carets and children, the Graph's drawing switch, the search
box, the whole map's focus-card doors, the filter panel and the Library's
section headings. Each pin states what the press DOES -- which pane shows,
which control is lit, whether the default action was cancelled -- and, where
a press adds elements to the page, the exact HTML it adds: each element's
name, classes, attributes in order, and text. One more pin runs the copy routine under node, where the
clipboard can be replaced, so each of its three routes is driven on its own.
"""
import json

import pytest

import jsexec
from ambitgraph.omniscient_next import _DIR
from ambitgraph.omniscient_next import standalone as st
from test_shell_urcode_next import _root

pytest.importorskip("playwright.sync_api",
                    reason="playwright is optional (see ambit doctor) -- "
                           "the browser pins skip without it")
from playwright.sync_api import sync_playwright  # noqa: E402

PANES = ("whole", "graph", "design", "library")

# a probe every page carries: whether the last key press reaching the
# document had its default action cancelled by the control it landed on
_PREVENTED_PROBE = (
    "window.__prevented = null;"
    "document.addEventListener('keydown', pressed => {"
    "  window.__prevented = pressed.defaultPrevented; });")

# each element under a root as tag, class, attributes in order, and own text,
# so a pin reads the drawn structure rather than a serialisation of it
_STRUCTURE = """root => {
  const walk = el => ({
    tag: el.tagName.toLowerCase(),
    attrs: Array.from(el.attributes).map(a => [a.name, a.value]),
    text: Array.from(el.childNodes).filter(n => n.nodeType === 3)
      .map(n => n.nodeValue).join(""),
    kids: Array.from(el.children).map(walk)
  });
  return walk(root);
}"""


def _page_file(tmp_path):
    """Write the standalone page over the shared three-file fixture scan.

    @param tmp_path: the test's own folder (Path)
    @return: the written page (Path)
    """
    root = _root(tmp_path)
    run = next(root.glob("run-*"))
    page = tmp_path / "next_controls.html"
    page.write_text(st.standalone_page(str(run), title="controls"), encoding="utf-8")
    return page


@pytest.fixture(scope="module")
def _browser():
    """One headless Chromium for the whole file."""
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        yield browser
        browser.close()


def _open(browser, tmp_path, **context_options):
    """Open the page in a fresh context and wait until the map has booted.

    @return: (context, page, errors) -- errors collects every page error (tuple)
    """
    context = browser.new_context(viewport={"width": 1200, "height": 800},
                                  **context_options)
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(_page_file(tmp_path).resolve().as_uri(), wait_until="load")
    page.wait_for_function("() => !!window.CP_NEXT")
    page.evaluate(_PREVENTED_PROBE)
    return context, page, errors


@pytest.fixture
def pg(_browser, tmp_path):
    """A fresh page per test; the test fails if the page raised at any point."""
    context, page, errors = _open(_browser, tmp_path)
    yield page
    context.close()
    assert not errors, "the page raised: %r" % (errors,)


def _shown(page):
    """The one pane on screen, by its key."""
    shown = [key for key in PANES
             if not page.evaluate("k => document.getElementById('pane-' + k).hidden", key)]
    assert len(shown) == 1, "exactly one pane shows; these do: %r" % (shown,)
    return shown[0]


def _press(page, selector, key, index=0):
    """Focus the index-th element matching selector and press one key on it."""
    target = page.locator(selector).nth(index)
    target.focus()
    page.keyboard.press(key)


# -- the side rail ---------------------------------------------------------

def test_a_rail_item_switches_its_view_on_enter_and_ignores_space(pg):
    """Enter on a rail item shows that item's pane; Space leaves the page as it is."""
    assert _shown(pg) == "whole"
    _press(pg, ".sr-item", "Enter", index=1)
    assert _shown(pg) == "graph"
    _press(pg, ".sr-item", " ", index=3)
    assert _shown(pg) == "graph"
    _press(pg, ".sr-item", "Enter", index=0)
    assert _shown(pg) == "whole"


def test_a_rail_caret_folds_its_group_on_enter_without_switching(pg):
    """Enter on a caret opens or closes its group, flips the caret, and stops there.

    The caret sits inside its item, which answers Enter by switching views; the
    pane staying put proves the caret's press does not travel on to the item.
    """
    caret = ".sr-wrap:nth-child(4) .sr-caret"
    kids = ".sr-wrap:nth-child(4) .sr-kids"
    assert pg.locator(caret).text_content() == "▸"
    assert pg.evaluate("s => document.querySelector(s).hidden", kids)
    _press(pg, caret, "Enter")
    assert pg.locator(caret).text_content() == "▾"
    assert not pg.evaluate("s => document.querySelector(s).hidden", kids)
    assert _shown(pg) == "whole"
    _press(pg, caret, "Enter")
    assert pg.locator(caret).text_content() == "▸"
    assert pg.evaluate("s => document.querySelector(s).hidden", kids)
    assert _shown(pg) == "whole"


def test_a_rail_child_runs_its_action_on_enter(pg):
    """Enter on a child of Graph seeds the Graph; on a child of Library opens it."""
    _press(pg, ".sr-wrap:nth-child(2) .sr-kid", "Enter")
    assert _shown(pg) == "graph"
    assert "no seed yet" not in pg.locator(".sg-seed").text_content()
    _press(pg, ".sr-wrap:nth-child(4) .sr-caret", "Enter")
    _press(pg, ".sr-wrap:nth-child(4) .sr-kid", "Enter")
    assert _shown(pg) == "library"


def test_the_rail_draws_its_items_and_children(pg):
    """Each item and child is a focusable button carrying its classes in this order."""
    rail = pg.evaluate(_STRUCTURE, pg.locator(".sr-items").element_handle())
    wraps = rail["kids"]
    assert [w["attrs"] for w in wraps] == [[["class", "sr-wrap"]]] * 4
    items = [w["kids"][0] for w in wraps]
    assert [i["attrs"] for i in items] == (
        [[["class", "sr-item sr-on"], ["tabindex", "0"], ["role", "button"]]]
        + [[["class", "sr-item"], ["tabindex", "0"], ["role", "button"]]] * 3)
    assert [[k["attrs"] for k in i["kids"]] for i in items] == [
        [[["class", "sr-caret sr-blank"]], [["class", "sr-label"]], [["class", "sr-note"]]],
        [[["class", "sr-caret"], ["tabindex", "0"]], [["class", "sr-label"]], [["class", "sr-note"]]],
        [[["class", "sr-caret sr-blank"]], [["class", "sr-label"]], [["class", "sr-note"]]],
        [[["class", "sr-caret"], ["tabindex", "0"]], [["class", "sr-label"]], [["class", "sr-note"]]],
    ]
    groups = [w["kids"][1] for w in wraps if len(w["kids"]) > 1]
    assert [g["attrs"] for g in groups] == [[["class", "sr-kids"]],
                                            [["class", "sr-kids"], ["hidden", ""]]]
    for group in groups:
        assert group["kids"], "a group with no children"
        for kid in group["kids"]:
            assert kid["attrs"] == [["class", "sr-kid"], ["tabindex", "0"], ["role", "button"]]
            assert [k["attrs"][0] for k in kid["kids"]] == [
                ["class", "sr-dot"], ["class", "sr-klabel"], ["class", "sr-note"]]


# -- the Graph's drawing switch --------------------------------------------

def test_a_drawing_switch_button_changes_the_drawing_on_enter_only(pg):
    """Enter on a mode button lights it and draws that mode; Space does nothing."""
    pg.evaluate("() => { CP_NEXT.sg.setSeed(0); CP_NEXT.switchView('graph'); }")
    _press(pg, '.sg-mode[data-m="fan"]', "Enter")
    assert pg.evaluate("() => CP_NEXT.sg.mode") == "fan"
    lit = pg.evaluate("() => Array.from(document.querySelectorAll('.sg-mode.sg-on'))"
                      ".map(e => e.dataset.m)")
    assert lit == ["fan"]
    _press(pg, '.sg-mode[data-m="orbit"]', " ")
    assert pg.evaluate("() => CP_NEXT.sg.mode") == "fan"


def test_the_graph_head_is_drawn_as_title_then_switch_then_canvas(pg):
    """The Graph pane's head markup, white space included, and the canvas after it."""
    head = pg.evaluate("() => document.querySelector('#pane-graph .sg-head').outerHTML")
    assert head == (
        '<div class="sg-head">'
        '  <div class="sg-title">Graph <span class="sg-seed">— no seed yet</span></div>'
        '  <div class="sg-modes">'
        '    <span class="sg-mode sg-on" data-m="lanes" role="button" tabindex="0">Lanes</span>'
        '    <span class="sg-mode" data-m="fan" role="button" tabindex="0">Fan</span>'
        '    <span class="sg-mode" data-m="orbit" role="button" tabindex="0">Orbit</span>'
        '    <span class="sg-mode" data-m="radial" role="button" tabindex="0">Radial</span>'
        '    <span class="sg-mode" data-m="table" role="button" tabindex="0">Table</span>'
        '    <span class="sg-mode" data-m="ledger" role="button" tabindex="0">Ledger</span>'
        '    <span class="sg-mode" data-fit="1" role="button" tabindex="0" title="fit">⊙</span>'
        '  </div>'
        '</div>')
    after = pg.evaluate("() => document.querySelector('#pane-graph .sg-head')"
                        ".nextElementSibling.outerHTML")
    assert after.startswith('<div class="sg-scroll"><div class="sg-canvas">')


@pytest.mark.parametrize("mode,dy", [("orbit", 50), ("radial", 52)])
def test_a_starburst_draws_its_whole_map_door_under_the_seed(pg, mode, dy):
    """The door back to the Whole map: its attributes in order, its words, its place."""
    pg.evaluate("m => { CP_NEXT.switchView('graph'); CP_NEXT.sg.setSeed(1); "
                "CP_NEXT.sg.setMode(m); }", mode)
    door = pg.evaluate("() => { const t = document.querySelector('#pane-graph [data-open-whole]');"
                       " return {attrs: Array.from(t.attributes).map(a => [a.name, a.value]),"
                       " text: t.textContent}; }")
    seed = pg.evaluate("() => { const c = document.querySelector("
                       "'#pane-graph circle[r=\"16\"][fill=\"var(--gold)\"]');"
                       " return [Number(c.getAttribute('cx')), Number(c.getAttribute('cy'))]; }")
    names = [name for name, _ in door["attrs"]]
    assert names == ["x", "y", "text-anchor", "font-size", "fill", "data-open-whole", "style"]
    values = dict(door["attrs"])
    assert values["x"] == str(seed[0])
    assert values["y"] == str(seed[1] + dy)
    assert (values["text-anchor"], values["font-size"], values["fill"],
            values["data-open-whole"], values["style"]) == (
        "middle", "10", "var(--accent)", "1", "cursor:pointer")
    assert door["text"] == "↗ see on the Whole map"


def test_the_fan_draws_each_trunk_with_its_stroke_run(pg):
    """Every fan trunk is an open curve stroked in its column's colour and weight."""
    pg.evaluate("() => { CP_NEXT.switchView('graph'); CP_NEXT.sg.setSeed(1); "
                "CP_NEXT.sg.setMode('fan'); }")
    trunks = pg.evaluate(
        "() => Array.from(document.querySelectorAll('#pane-graph path[marker-end]'))"
        ".filter(p => p.getAttribute('stroke-opacity') === '.55')"
        ".map(p => Array.from(p.attributes).map(a => [a.name, a.value]))")
    assert trunks, "the fan drew no trunk"
    for attrs in trunks:
        names = [name for name, _ in attrs]
        assert names[:6] == ["d", "fill", "stroke", "stroke-width", "stroke-opacity",
                             "stroke-linecap"]
        assert names[-1] == "marker-end"
        values = dict(attrs)
        assert values["fill"] == "none"
        assert values["stroke"].startswith("#")
        assert float(values["stroke-width"]) > 0
        assert values["stroke-linecap"] == "round"
        assert values["marker-end"] == "url(#sg-ah)"


# -- the search box --------------------------------------------------------

def test_escape_closes_the_search_drop_and_enter_flies_to_the_first_hit(pg):
    """Typing opens the drop; Escape closes it; Enter closes it and acts on the best hit."""
    box = pg.locator("#sh-q")
    box.fill("two")
    assert not pg.evaluate("() => document.querySelector('.sd-drop').hidden")
    box.press("Escape")
    assert pg.evaluate("() => document.querySelector('.sd-drop').hidden")
    before = pg.evaluate("() => Object.assign({}, CP_NEXT.wm._internals.cam)")
    box.fill("two")
    box.press("Enter")
    assert pg.evaluate("() => document.querySelector('.sd-drop').hidden")
    assert _shown(pg) == "whole"
    pg.wait_for_timeout(900)
    after = pg.evaluate("() => Object.assign({}, CP_NEXT.wm._internals.cam)")
    assert after != before, "Enter did not move the map's camera"


def test_enter_in_the_search_box_seeds_the_graph_when_the_graph_shows(pg):
    """On the Graph, Enter re-seeds the Graph on the query instead of flying the map."""
    pg.evaluate("() => CP_NEXT.switchView('graph')")
    box = pg.locator("#sh-q")
    box.fill("two")
    box.press("Enter")
    assert _shown(pg) == "graph"
    assert "two.py" in pg.locator(".sg-seed").text_content()


# -- the whole map's focus card --------------------------------------------

def _focus_file(page, file_id):
    """Click a file's node on the whole map so its focus card opens."""
    point = page.evaluate(
        """id => {
          const wm = CP_NEXT.wm, N = wm._internals.N, cam = wm._internals.cam;
          const n = N.find(x => x.id === id);
          const cv = document.querySelector('#pane-whole canvas');
          const r = cv.getBoundingClientRect();
          return {x: (n.x - cam.x) * cam.s + cv.clientWidth / 2 + r.left,
                  y: (n.y - cam.y) * cam.s + cv.clientHeight / 2 + r.top};
        }""", file_id)
    page.mouse.click(point["x"], point["y"])
    page.wait_for_function("id => CP_NEXT.wm._state().focusId === id", arg=file_id)


@pytest.mark.parametrize("key", ["Enter", " "])
def test_the_graph_door_opens_the_focused_file_on_enter_or_space(pg, key):
    """Enter or Space on the Graph door seeds the Graph and cancels the default."""
    _focus_file(pg, "a/one.py")
    _press(pg, '.wm-card-go[data-go="graph"]', key)
    assert pg.evaluate("() => window.__prevented") is True
    assert _shown(pg) == "graph"
    assert "one.py" in pg.locator(".sg-seed").text_content()


@pytest.mark.parametrize("key", ["Enter", " "])
def test_the_library_door_opens_the_focused_file_on_enter_or_space(pg, key):
    """Enter or Space on the Library door opens the file's page and cancels the default."""
    _focus_file(pg, "b/two.py")
    _press(pg, '.wm-card-go[data-go="library"]', key)
    assert pg.evaluate("() => window.__prevented") is True
    assert _shown(pg) == "library"
    assert pg.evaluate("() => CP_NEXT.lb._state.level") == "file"


def test_a_focus_card_door_ignores_other_keys(pg):
    """A key other than Enter or Space leaves the door, the default and the pane alone."""
    _focus_file(pg, "a/one.py")
    _press(pg, '.wm-card-go[data-go="graph"]', "a")
    assert pg.evaluate("() => window.__prevented") is False
    assert _shown(pg) == "whole"


# -- the filter panel ------------------------------------------------------

def _panel(page):
    return page.evaluate(_STRUCTURE, page.locator(".fp-panel").element_handle())


def _summary(node):
    """A drawn element as (tag, attributes, text), its children after it, depth first."""
    rows = [(node["tag"], node["attrs"], node["text"])]
    for kid in node["kids"]:
        rows.extend(_summary(kid))
    return rows


def test_the_filter_panel_draws_the_whole_maps_controls(pg):
    """The Filter button opens the panel over the whole map with these controls, in order."""
    pg.locator("#sh-filter").click()
    rows = _summary(_panel(pg))
    assert rows[0] == ("div", [["class", "fp-panel fp-open"]], "")
    assert rows[1:] == [
        ("div", [["class", "fp-sec"]], ""),
        ("div", [["class", "fp-h"]], "Minimum links"),
        ("div", [["class", "fp-seg"]], ""),
        ("span", [["class", "fp-on"]], "×1"), ("span", [], "×3"), ("span", [], "×8"),
        ("div", [["class", "fp-sec"]], ""),
        ("div", [["class", "fp-h"]], "Orphans"),
        ("div", [["class", "fp-seg"]], ""),
        ("span", [["class", "fp-on"]], "Show"), ("span", [], "Dim"), ("span", [], "Hide"),
        ("div", [["class", "fp-sec"]], ""),
        ("div", [["class", "fp-h"]], "Edge kind"),
        ("label", [["class", "fp-check"]], "include · compile-time"),
        ("input", [["type", "checkbox"]], ""),
        ("label", [["class", "fp-check"]], "calls · ×N sites"),
        ("input", [["type", "checkbox"]], ""),
        ("div", [["class", "fp-foot"]], ""),
        ("span", [["class", "fp-count"]], " of 3 files match"),
        ("b", [], "3"),
        ("span", [["class", "sh-btn"]], "Reset"),
        ("span", [["class", "sh-btn primary"]], "Apply"),
    ]
    assert pg.evaluate("() => Array.from(document.querySelectorAll('.fp-check input'))"
                       ".map(c => c.checked)") == [True, True]


def test_the_filter_panel_controls_filter_and_apply_closes_it(pg):
    """A segment narrows the count; a checkbox reaches the view; Apply closes the panel."""
    pg.locator("#sh-filter").click()
    pg.locator(".fp-seg span", has_text="×3").first.click()
    assert pg.evaluate("() => CP_NEXT.wm.getFilter().minDeg") == 3
    assert pg.locator(".fp-count b").text_content() != "3"
    pg.locator(".fp-check input").nth(1).click()
    assert pg.evaluate("() => CP_NEXT.wm.getFilter().call") is False
    pg.locator(".fp-foot .sh-btn.primary").click()
    assert not pg.evaluate("() => document.querySelector('.fp-panel')"
                           ".classList.contains('fp-open')")


def test_the_filter_panel_draws_the_graphs_controls_with_folder_chips(pg):
    """Over the Graph the panel offers direction, call sites, edge kinds and folder chips."""
    pg.evaluate("() => { CP_NEXT.sg.setSeed(1); CP_NEXT.switchView('graph'); }")
    pg.locator("#sh-filter").click()
    rows = _summary(_panel(pg))
    heads = [text for tag, attrs, text in rows if attrs == [["class", "fp-h"]]]
    assert heads == ["Direction", "Minimum call sites", "Edge kind", "File kind · folder"]
    chips = [(attrs, text) for tag, attrs, text in rows if tag == "span"
             and attrs and attrs[0][1].startswith("fp-chip")]
    assert chips == [([["class", "fp-chip fp-on"]], "a"), ([["class", "fp-chip fp-on"]], "b"),
                     ([["class", "fp-chip fp-on"]], "c")]
    assert ("div", [["class", "fp-chips"]], "") in rows
    pg.locator(".fp-chip").first.click()
    assert pg.locator(".fp-chip").first.get_attribute("class") == "fp-chip"


# -- the Library's section headings and file-view switch --------------------

def test_a_library_section_heading_is_a_folding_button(pg):
    """Each section heading is a focusable button reporting whether it is open."""
    pg.evaluate("() => { CP_NEXT.lb.openFile('a/one.py'); CP_NEXT.switchView('library'); }")
    heads = pg.evaluate("() => Array.from(document.querySelectorAll('#pane-library .lb-fold'))"
                        ".map(h => Array.from(h.attributes).map(a => [a.name, a.value]))")
    assert heads, "the file page drew no section heading"
    for attrs in heads:
        assert [name for name, _ in attrs] == ["class", "data-lb", "role", "tabindex",
                                               "aria-expanded"]
        values = dict(attrs)
        assert values["class"] == "lb-sec lb-fold"
        assert values["data-lb"].startswith("sec|")
        assert (values["role"], values["tabindex"], values["aria-expanded"]) == (
            "button", "0", "true")
    pg.locator('#pane-library [data-lb="sec|summary"]').click()
    assert pg.locator('#pane-library [data-lb="sec|summary"]').get_attribute(
        "aria-expanded") == "false"


@pytest.mark.parametrize("key", ["Enter", " "])
def test_the_file_view_switch_answers_enter_and_space(pg, key):
    """Enter or Space on the Inside switch opens the Inside view and keeps focus on it."""
    pg.evaluate("() => { CP_NEXT.lb.openFile('a/one.py'); CP_NEXT.switchView('library'); }")
    _press(pg, '#pane-library [data-lb="fileview|inside"]', key)
    assert pg.evaluate("() => window.__prevented") is True
    assert pg.evaluate("() => document.activeElement.getAttribute('data-lb')") == "fileview|inside"
    assert pg.evaluate("() => CP_NEXT.lb._state.fileView") == "inside"


# -- motion ----------------------------------------------------------------

@pytest.mark.parametrize("motion,moves_at_once", [("reduce", True), ("no-preference", False)])
def test_a_reader_who_asks_for_less_motion_gets_a_jump_not_a_flight(
        _browser, tmp_path, motion, moves_at_once):
    """With reduced motion asked for, a fly lands in the same turn; otherwise it eases."""
    context, page, errors = _open(_browser, tmp_path, reduced_motion=motion)
    try:
        moved = page.evaluate(
            "() => { const cam = CP_NEXT.wm._internals.cam;"
            " const before = [cam.x, cam.y, cam.s];"
            " CP_NEXT.wm.flyToFile('two');"
            " return [cam.x, cam.y, cam.s].some((v, i) => v !== before[i]); }")
        assert moved is moves_at_once
    finally:
        context.close()
    assert not errors, "the page raised: %r" % (errors,)


# -- the copy routine, under node ------------------------------------------

_COPY_HARNESS = r"""
var told = [];
var timers = [];
function setTimeout(fn) { timers.push(fn); }
var el = { textContent: "copy", parentNode: null };
Object.defineProperty(el, "textContent", {
  get: function () { return this._t; },
  set: function (v) { this._t = v; told.push(v); }
});
el.textContent = "copy"; told.length = 0;
var calls = [];
var navigator = PAYLOAD.clipboard === "none" ? {} : { clipboard: {
  writeText: function (text) {
    calls.push({text: text, bound: this === navigator.clipboard});
    return PAYLOAD.clipboard === "accepts" ? Promise.resolve() : Promise.reject(new Error("no"));
  } } };
var document = PAYLOAD.document ? {
  body: { appendChild: function () {}, removeChild: function () {} },
  createElement: function () { return { style: {}, setAttribute: function () {},
                                        select: function () {} }; },
  execCommand: function () { return PAYLOAD.document === "copies"; }
} : undefined;
"""

_COPY_RUN = r"""
copyPath("C:/repo/a", el);
// every promise callback has run by the time an immediate fires
setImmediate(function () {
  timers.forEach(function (fn) { fn(); });
  console.log(JSON.stringify({told: told, calls: calls}));
});
"""


def _copy(clipboard, document):
    """Run copyPath once under node with the clipboard and document given."""
    if not jsexec.NODE:
        pytest.skip("node not available")
    source = jsexec.served_source(_DIR, "paths.js", deps=("escape.js",))
    payload = {"clipboard": clipboard, "document": document}
    script = _COPY_HARNESS + source + _COPY_RUN
    return jsexec.node_eval(script, payload)


def test_copy_writes_through_the_clipboard_when_it_accepts():
    """The clipboard is asked once, as a method of itself, and the element says so."""
    result = _copy("accepts", "copies")
    assert result["calls"] == [{"text": "C:/repo/a", "bound": True}]
    assert result["told"] == ["copied", "copy"]


def test_copy_falls_back_when_the_clipboard_refuses():
    """A refused clipboard write falls back to the selection copy."""
    result = _copy("refuses", "copies")
    assert result["calls"] == [{"text": "C:/repo/a", "bound": True}]
    assert result["told"] == ["copied", "copy"]


def test_copy_without_a_clipboard_uses_the_selection_copy_and_reports_a_failure():
    """No clipboard means the selection copy; when that fails, the element says how."""
    assert _copy("none", "copies")["told"] == ["copied", "copy"]
    assert _copy("none", "fails")["told"] == ["copy failed — select the path", "copy"]
    assert _copy("none", None)["told"] == ["copy unavailable", "copy"]
    assert json.dumps(_copy("none", None)["calls"]) == "[]"
