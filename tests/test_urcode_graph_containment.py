"""Every card on the Graph pane must contain its own text, and every file
it draws must offer both of its doors — in every mode the pane offers, not
only in the one it opens on.

Two defects are pinned here. A card was a `rect` drawn at one hardcoded x
while its label was a `text` drawn at another, so the box never contained
the label: it sat behind it, and nothing clipped because nothing had been
told to. And a file card offered one unlabelled click that re-seeded the
graph, with no way at all to open that file's own page in the Library.

THE MODE SET IS THE POPULATION, and it is read from the pane's own mode
table rather than typed here: the pane renders one `[data-m]` button per
mode, so a mode added later joins these pins by existing, and a fix that
lands in one mode cannot be mistaken for a fix to the pane.

EVERY PIN IN THIS FILE NEEDS A BROWSER, and nothing else does. Containment is
asserted in PIXELS here, by measuring the rendered label against the rendered
card, which only a real layout engine can answer — so the whole file sits
behind the playwright gate below and skips where the browser is absent.

THE HELPER'S OWN CONTRACT IS PINNED ELSEWHERE, deliberately.
`fit()` bounds a label's LENGTH through a constant per-character estimate,
close to the real advance for the monospaced face and an average for the
proportional one, so a character bound is necessary and cannot be sufficient.
Both halves are pinned, in the two places that can run them:
  · tests/test_urcode_graph_fit_contract.py executes the shipped fit() under
    NODE, with no browser, so a browserless leg still covers its behaviour;
  · tests/test_urcode_graph_mode_coverage.py reads the SOURCE, with neither
    browser nor node, and holds every view to the mechanism;
  · this file measures what a reader actually sees.
Those behavioural assertions do not live here: behind this file's gate they
would contribute nothing on a leg without the browser while this docstring
claimed the contract was pinned. A pure function does not need a page.
"""
import json
import re

import pytest

import jsexec
from ambitgraph.omniscient_next import _DIR, _read, css_text

pytest.importorskip("playwright.sync_api",
                     reason="playwright is not installed — "
                            "the browser pins skip without it")
from playwright.sync_api import sync_playwright  # noqa: E402


# ── the mode set, read from the pane's own mode table ───────────────────
def _modes_from_source():
    """Every mode the pane offers, in the order its own toolbar lists them.

    Read out of the module's markup rather than listed here, so this file
    cannot fall behind the pane. The count is asserted immediately: a bent
    regex that matches nothing would otherwise hand every parameterized
    pin an empty population and report the good news as a pass.
    """
    # the toolbar emits one span per mode, each carrying data-m="<mode>"
    modes = re.findall(r'data-m="([a-z]+)"', _read("graph.js"))
    assert len(modes) >= 5, (
        f"the mode table read {modes!r} from graph.js — the pane is known to "
        f"offer at least five modes, so this is a bent reader, not a pane "
        f"with fewer modes")
    assert len(modes) == len(set(modes)), f"duplicate modes read: {modes!r}"
    return modes


MODES = _modes_from_source()

# the modes that render HTML tables instead of SVG cards; their containment is
# the cell's, pinned separately below
HTML_MODES = ("table", "ledger")
# the modes that draw SVG cards
SVG_MODES = [m for m in MODES if m not in HTML_MODES]

# The views that draw the seeded file's own name, derived in the sibling
# source suite from the render methods themselves — imported rather than
# re-derived so one reader defines this population for both suites.
from test_urcode_graph_mode_coverage import (  # noqa: E402
    MODE_METHODS, SEED_VIEWS, _method_body, _source)


def _card_seed_views():
    """The views that draw a LABELLED affordance row for the seed.

    Those are the views whose seed sits in a card with room beside its name
    for a second door. A starburst view draws the seed as a dot and one
    centred name, whose name is itself the Library door, and has no such
    row — so the folder door is asked only of these.
    """
    source = _source()
    return [mode for mode in SEED_VIEWS
            if "SEED_DOOR" in _method_body(source, MODE_METHODS[mode])]


CARD_SEED_VIEWS = _card_seed_views()


def _views_with_a_legend_and_a_folder_mark():
    """The views that owe a legend naming the folder mark.

    A view owes it only where it draws BOTH: the lanes view draws a folder
    mark but no legend sentence at all — column headings only — so asking
    its drawn text for the word would fail on a sentence it never had.
    Derived from the source so a view gaining either one comes under the
    pin without anyone remembering to add it.
    """
    source = _source()
    return [mode for mode in CARD_SEED_VIEWS
            if "click a name" in _method_body(source, MODE_METHODS[mode])
            and "seedFolderMark" in _method_body(source, MODE_METHODS[mode])]


LEGEND_MARK_VIEWS = _views_with_a_legend_and_a_folder_mark()


# ── the headless harness (the shape tests/test_urcode_gather.py uses) ───
# Long enough to overflow every budget on the pane: the defect only shows
# on a name a card cannot hold, so a fixture of short names would let every
# containment pin pass while the bug stands.
SEED_ID = "engine/the_orchestrating_pipeline_coordinator.py"
# the scan root the fixture pretends to have been run over, so the pane can
# draw a path at all; forward slashes, as a file: URL wants them
FIXTURE_ROOT = "C:/fixture/repo"
LONG_INBOUND = [
    ("engine", "a_deeply_named_inbound_caller_module.py"),
    ("engine", "another_inbound_caller_with_a_long_name.py"),
    ("engine", "third_inbound_caller_named_at_length.py"),
    ("engine", "fourth_inbound_caller_also_named_long.py"),
    ("adapters", "the_first_adapter_with_a_very_long_name.py"),
    ("adapters", "the_second_adapter_named_just_as_long.py"),
    # The longest name in the fixture, and it carries the heaviest weight so
    # every view draws it. Without a name this long the open-canvas views
    # could not fail their own containment assertion: an unfitted label of
    # ordinary length still lands inside the drawing, so the pin would pass
    # whether the mechanism was there or not.
    ("adapters",
     "an_extravagantly_long_adapter_filename_that_no_reasonable_card_could_"
     "ever_hope_to_contain_in_full.py"),
]
LONG_OUTBOUND = [
    ("engine", "a_downstream_target_with_a_long_name.py"),
    ("engine", "another_downstream_target_named_long.py"),
    ("adapters", "a_downstream_adapter_target_named_long.py"),
    ("adapters", "the_last_downstream_target_named_long.py"),
]


def _sample_data(with_root=True):
    """One seed with seven inbound callers across two folders and four
    outbound targets, every filename long enough to overflow its card.

    Seven inbound files over two folders gives more than one lane and more
    files in a lane than the lane shows, so the lane rows, the "+N more"
    row, the seed card and the target cards are all drawn. The seed's
    symbol count and inbound degree are large because the seed card's stat
    line grows with the rank and the symbol count, which is the line that
    ran past its own card.
    """
    nodes = [{"id": SEED_ID, "f": "engine", "d": 11, "in": 7, "sy": 4821,
              "ln": 900, "syms": ["orchestrate", "advance", "settle"],
              "lang": "python", "label": SEED_ID.split("/")[-1]}]
    for folder, name in LONG_INBOUND + LONG_OUTBOUND:
        nodes.append({"id": f"{folder}/{name}", "f": folder, "d": 3, "in": 2,
                      "sy": 17, "ln": 120, "syms": ["helper"],
                      "lang": "python", "label": name})

    edges = []
    # inbound: every caller points AT the seed (index 0), weights varied so
    # the lanes and the target list both sort non-trivially
    for k in range(1, len(LONG_INBOUND) + 1):
        edges.append({"s": k, "t": 0, "k": "call" if k % 2 else "inc",
                      "w": k + 1})
    # outbound: the seed reaches each target
    first_out = len(LONG_INBOUND) + 1
    for k in range(first_out, first_out + len(LONG_OUTBOUND)):
        edges.append({"s": 0, "t": k, "k": "call" if k % 2 else "inc",
                      "w": 3 * (k - first_out + 1)})

    data = {"repo": "sample", "run": "run-test", "engine": "test",
            "nodes": nodes, "edges": edges,
            "folders": [["engine", 7], ["adapters", 5]]}
    if with_root:
        data["root"] = FIXTURE_ROOT
    return data


def _build_page(tmp_path, with_root=True):
    """Write a page booting the ACTUAL graph.js source around the sample
    data, and expose the measurement handles the pins read.

    The page loads the real embed stylesheet, instantiates SingleGraph over
    the fixture, and seeds it, so what the pins measure is the composed
    page's own rendering. Three handles are added, each a measurement and
    never a second copy of the logic under test: __labels pairs every drawn
    label with the card that encloses it, __viewBox gives the drawing's own
    coordinate box, and __cellOverflow asks the table's own cells whether
    their content fits.
    """
    payload = json.dumps(_sample_data(with_root),
                         separators=(",", ":")).replace("</", "<\\/")
    # the shared path module loads beside the pane, as the page loads it:
    # graph.js asks it where a file lives and would raise without it
    # ⛔ THE SERVED PREFIX, NOT A HAND-PICKED PAIR. graph.js calls the shared
    # escaper, which escape.js declares, and these modules are concatenated
    # into one script where load order is the only import mechanism — so a
    # harness naming two of them builds a page whose first render dies on
    # `escMarkup is not defined`. Asking the producer for the subject plus the
    # dependencies it serves keeps this harness correct the next time a view
    # gains one, instead of after the next land leg finds it.
    source = jsexec.served_source(_DIR, "graph.js",
                                  deps=("escape.js", "paths.js"))
    html = (
        '<!doctype html><html><head><meta charset="utf-8"><style>'
        + css_text() +
        'html,body{margin:0;background:#111}'
        '#app{position:relative;width:1280px;height:900px}'
        '</style></head><body><div id="app"></div>'
        '<script>window.__DATA__ = ' + payload + ';</script>'
        '<script>' + source + '</script>'
        '<script>'
        # the class binding is script-scoped; the helper is a function
        # declaration, so both are reachable from this sibling script
        'window.__sg__ = new SingleGraph(document.getElementById("app"), window.__DATA__);'
        'window.__sg__.setSeed(0);'
        # EVERY drawn label, with the card that encloses it when there is one
        # and `card: null` when there is not. Both geometries this pane uses
        # are covered by one reader: a card view (a label inside a rect) and
        # an open-canvas view (a label placed beside a dot, whose only
        # boundary is the drawing's own edge). getBBox() on a <text> returns
        # the rendered extent with text-anchor already applied, so an
        # end-anchored label measures where it actually lands.
        'window.__labels = function () {'
        '  var svg = document.querySelector("#app .sg-canvas svg");'
        '  if (!svg) return null;'
        '  var rects = Array.prototype.map.call(svg.querySelectorAll("rect"),'
        '    function (r) { return r.getBBox(); });'
        '  var out = [];'
        '  Array.prototype.forEach.call(svg.querySelectorAll("text"), function (t) {'
        '    var tb = t.getBBox();'
        '    var mid = tb.y + tb.height / 2;'
        '    var host = null;'
        # the card a label belongs to is the SMALLEST rect enclosing the
        # label's own left edge and vertical middle.
        # ⚠ STATED LIMIT OF THIS INSTRUMENT: it finds a label's card by that
        # LEFT EDGE, so a label whose left edge has already slid out of its
        # card is matched to no card at all, or to a larger one behind it,
        # and its spill is invisible here. Leftward spill out of a card is
        # therefore NOT covered by the containment pin; what does catch it
        # is the collision pin, which is geometric and needs no card, and
        # the viewBox arm below, which catches a label leaving the drawing.
        # A pin reading this handle must not be described as proving
        # containment in both directions.
        '    rects.forEach(function (b) {'
        '      if (tb.x >= b.x && tb.x <= b.x + b.width'
        '          && mid >= b.y && mid <= b.y + b.height) {'
        '        if (!host || b.width * b.height < host.width * host.height) host = b;'
        '      }'
        '    });'
        '    out.push({text: t.textContent, x: tb.x, y: tb.y,'
        '              w: tb.width, h: tb.height,'
        '              right: tb.x + tb.width, bottom: tb.y + tb.height,'
        '              baseline: Math.round(tb.y),'
        '              card: host ? {x: host.x, w: host.width,'
        '                            right: host.x + host.width} : null});'
        '  });'
        '  return out;'
        '};'
        # the drawing's own coordinate box, which is the boundary for a label
        # no card holds
        'window.__viewBox = function () {'
        '  var svg = document.querySelector("#app .sg-canvas svg");'
        '  if (!svg) return null;'
        '  var vb = svg.getAttribute("viewBox").split(/\\s+/).map(Number);'
        '  return {x: vb[0], y: vb[1], w: vb[2], h: vb[3]};'
        '};'
        # the table mode's own containment question: a cell whose content is
        # wider than the cell is what overflow looks like in HTML
        'window.__cellOverflow = function () {'
        '  var out = [];'
        '  var tableCells = document.querySelectorAll("#app .sg-canvas td, #app .sg-canvas th");'
        '  for (var at = 0; at < tableCells.length; at++) {'
        '    var c = tableCells[at];'
        '    if (c.scrollWidth - c.clientWidth > 1)'
        '      out.push({text: c.textContent.slice(0, 40),'
        '                over: c.scrollWidth - c.clientWidth});'
        '  }'
        '  return out;'
        '};'
        '</script></body></html>')
    p = tmp_path / "graph_containment_harness.html"
    p.write_text(html, encoding="utf-8")
    return p


@pytest.fixture(scope="module")
def _browser():
    """One headless Chromium for the file: pages are cheap, the browser
    process is not."""
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        yield b
        b.close()


@pytest.fixture
def sg_page(_browser, tmp_path):
    """A fresh page over a fresh instance per test, so no test's mode or
    seed can leak into the next, and a page that raised fails the test
    rather than showing up later as a silently empty measurement."""
    errors = []
    pg = _browser.new_page(viewport={"width": 1280, "height": 900})
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(_build_page(tmp_path).resolve().as_uri(), wait_until="load")
    pg.wait_for_timeout(250)
    yield pg
    pg.close()
    assert not errors, f"the page raised: {errors}"


def _switch(pg, mode):
    """Put the pane in one mode through its own toolbar button, the way a
    reader switches modes, and wait for the re-render to land."""
    pg.click(f'#app .sg-mode[data-m="{mode}"]')
    pg.wait_for_timeout(120)


# ── the fixture's own integrity, pinned before anything is measured ─────
@pytest.mark.parametrize("mode", MODES)
def test_the_harness_draws_file_cards_in_this_mode(sg_page, mode):
    """Every containment and door pin below would pass on an empty pane, so
    each mode is first asked to prove it drew files.

    The proof is a COUNT of the mode's own file affordances, not the presence
    of a chosen filename: a mode shows only its strongest few files and fits
    the names it shows, so naming one file here would pin this fixture's
    sort order and its truncation rather than the pane's output.
    """
    _switch(sg_page, mode)
    markup = sg_page.inner_html("#app .sg-canvas")
    assert markup.strip(), f"{mode} rendered nothing at all"
    named = sg_page.evaluate(
        "() => document.querySelectorAll("
        "  '#app .sg-canvas [data-seed], #app .sg-canvas [data-lib]').length")
    assert named >= 2, (
        f"{mode} offers {named} file affordances — too few for any pin on "
        f"this mode to mean anything")
    if mode not in HTML_MODES:
        labels = sg_page.evaluate("() => window.__labels()")
        assert labels, f"{mode} drew no SVG label at all"


# ── SECTION 2 · both doors, over the pane's own mode set ────────────────
@pytest.mark.parametrize("mode", MODES)
def test_every_file_card_in_this_mode_offers_a_library_door(sg_page, mode):
    """A reader looking at a file must be able to open that file's own
    page, in whatever mode they are looking through.

    The pane draws one re-seed affordance per file it names; this pin holds
    the Library door to the same population, so a mode cannot offer a way
    to re-seed a file while offering no way to read it.
    """
    _switch(sg_page, mode)
    counts = sg_page.evaluate(
        "() => ({seed: document.querySelectorAll('#app .sg-canvas [data-seed]').length,"
        "        lib: document.querySelectorAll('#app .sg-canvas [data-lib]').length})")
    assert counts["seed"] > 0, (
        f"{mode} named no file at all, so this pin proved nothing")
    assert counts["lib"] > 0, (
        f"{mode} offers {counts['seed']} re-seed targets and NO Library "
        f"door: a reader can re-aim the graph at a file but cannot open it")


@pytest.mark.parametrize("mode", SEED_VIEWS)
def test_the_seeded_file_offers_a_library_door_in_this_view(sg_page, mode):
    """The file the view is about must carry a door a reader can click.

    Asked of the rendered pane, and keyed to the seed's OWN index read off
    the live instance rather than assumed: the doors for neighbours are
    keyed to neighbour indices, so counting doors can never answer this.
    """
    _switch(sg_page, mode)
    seed_index = sg_page.evaluate("() => window.__sg__.seed")
    assert seed_index is not None and seed_index >= 0, (
        "the harness is not seeded, so this pin would prove nothing")
    doors = sg_page.evaluate(
        "() => Array.prototype.map.call("
        "  document.querySelectorAll('#app .sg-canvas [data-lib]'),"
        "  e => Number(e.getAttribute('data-lib')))")
    assert doors, f"{mode} drew no Library door at all"
    assert seed_index in doors, (
        f"{mode} offers doors for {sorted(set(doors))} but none for the "
        f"seeded file itself (index {seed_index}) — the file this view is "
        f"about is the one file a reader cannot open")


@pytest.mark.parametrize("mode", CARD_SEED_VIEWS)
def test_the_seed_card_offers_a_door_to_the_folder_the_file_lives_in(
        sg_page, mode):
    """The seed card carries a link to the file's own folder on disk.

    The Library's heading carries this path; the Graph's card is where a
    reader stands when looking at the graph, and a file they can see but
    cannot reach is the same gap in a different pane. Measured on the
    rendered pane: an element inside the canvas offering that folder's own
    path. It offers rather than opens — a served page cannot follow a file:
    link at all — so what is read here is the path handed over, never a URL.
    """
    _switch(sg_page, mode)
    paths = sg_page.evaluate(
        "() => Array.prototype.map.call("
        "  document.querySelectorAll('#app .sg-canvas [data-copy]'),"
        "  e => e.getAttribute('data-copy'))")
    assert paths, f"{mode} drew no folder affordance at all"
    folder = FIXTURE_ROOT + "/" + SEED_ID.rsplit("/", 1)[0]
    assert folder in paths, (
        f"{mode} offers {paths} but not the seeded file's own folder "
        f"({folder}) — a reader can see the file and not reach it")


@pytest.mark.parametrize("mode", CARD_SEED_VIEWS)
def test_the_seed_cards_folder_door_carries_the_folder_glyph(sg_page, mode):
    """The door is recognisable as one: the folder mark sits in the link.

    A link with no mark on a card of monospaced names is a thing a reader
    only finds by accident.
    """
    _switch(sg_page, mode)
    marks = sg_page.evaluate(
        "() => Array.prototype.map.call("
        "  document.querySelectorAll('#app .sg-canvas [data-copy]'),"
        "  e => e.textContent)")
    assert marks, f"{mode} drew no folder affordance, so this proves nothing"
    # only the folder mark the pane actually draws is accepted; an arm
    # matching a glyph this pane never uses would pass on nothing
    assert any("\U0001F4C1" in mark for mark in marks), (
        f"{mode}: the folder affordance carries no folder glyph "
        f"(marks={marks})")


@pytest.mark.parametrize("mode", CARD_SEED_VIEWS)
def test_the_folder_mark_says_it_copies_and_never_says_it_opens(sg_page, mode):
    """The mark's own words match what it does.

    A served page cannot open a local folder — a browser refuses a file:
    navigation from an http origin — so a mark that said "open" would be
    promising what the product cannot do wherever it actually serves.
    """
    _switch(sg_page, mode)
    titles = sg_page.evaluate(
        "() => Array.prototype.map.call("
        "  document.querySelectorAll('#app .sg-canvas [data-copy] title'),"
        "  t => t.textContent)")
    assert titles, f"{mode}: the folder mark carries no words of its own"
    assert all("copy" in t.lower() for t in titles), titles
    assert not any("open" in t.lower() for t in titles), (
        f"{mode}: a folder mark still promises to open something: {titles}")


@pytest.mark.parametrize("mode", SEED_VIEWS)
def test_clicking_the_seeds_door_actually_opens_that_file(sg_page, mode):
    """A reader CLICKS the seed's Library door and the pane acts on it.

    Every other door pin here reads an attribute, and an attribute is not a
    behaviour: with the click handler's whole data-lib branch deleted, the
    suite stayed green — the doors were drawn, described, counted and
    positioned, and not one pin pressed one. This presses it and reads what
    the pane called back with, so the branch cannot be deleted silently.
    """
    _switch(sg_page, mode)
    # the pane reports through onOpenLibrary; the harness records the call
    sg_page.evaluate(
        "() => { window.__opened = [];"
        "  window.__sg__.onOpenLibrary = function (id) "
        "    { window.__opened.push(id); }; }")
    seed_index = sg_page.evaluate("() => window.__sg__.seed")
    clicked = sg_page.evaluate(
        "(seedAt) => {const door = document.querySelector("
        "   '#app .sg-canvas [data-lib=\"' + seedAt + '\"]');"
        " if (!door) return false;"
        " const bubbling = {bubbles: true};"
        " door.dispatchEvent(new MouseEvent('click', bubbling)); return true;}",
        seed_index)
    assert clicked, f"{mode} drew no door keyed to the seed to press"
    opened = sg_page.evaluate("() => window.__opened")
    expected = sg_page.evaluate("() => window.__sg__.data.nodes[window.__sg__.seed].id")
    assert opened == [expected], (
        f"{mode}: pressing the seed's door reported {opened}, not "
        f"[{expected!r}] — the door is drawn but does nothing")


def test_a_view_owing_a_legend_about_the_folder_mark_was_found():
    """The population control: empty would make the pin below run on
    nothing at all, which is how a legend pin comes to prove nothing."""
    assert LEGEND_MARK_VIEWS, (
        "no view draws both a legend sentence and a folder mark — either "
        "the reader is bent or the pin below has no subject")


@pytest.mark.parametrize("mode", LEGEND_MARK_VIEWS)
def test_the_legend_a_reader_SEES_names_the_folder_door(sg_page, mode):
    """The legend NAMES the folder door in the text the pane actually drew.

    Its source-level sibling reads the sentence out of the module, and that
    is not the same question: every label here is fitted to its room, so a
    sentence can carry a clause in the source and lose it to an ellipsis on
    screen. That happened — the clause was appended to a line whose room
    was already full, the rendering cut it, and the source pin stayed green
    over a legend that named nothing. Only a reader can answer this, so the
    reader is asked.
    """
    _switch(sg_page, mode)
    drawn = sg_page.evaluate(
        "() => Array.prototype.map.call("
        "  document.querySelectorAll('#app .sg-canvas text'),"
        "  t => t.textContent).join(' ')")
    assert "re-aim" in drawn, f"{mode} drew no legend at all, so this proves nothing"
    assert "folder" in drawn, (
        f"{mode}: no drawn text names the folder door — the legend either "
        f"never said it or lost it to an ellipsis")


def test_a_pane_with_no_recorded_root_draws_no_folder_door(_browser, tmp_path):
    """The control, and the reason the pin above is a measurement.

    A run whose payload carries no root cannot know where anything lives, so
    the card draws NO folder door rather than a link to a path it invented.
    Without this, the pin above would be satisfied by a card that always
    draws a door, whatever the run knows.
    """
    page_path = _build_page(tmp_path, with_root=False)
    pg = _browser.new_page(viewport={"width": 1280, "height": 900})
    try:
        pg.goto(page_path.resolve().as_uri(), wait_until="load")
        pg.wait_for_timeout(250)
        _switch(pg, CARD_SEED_VIEWS[0])
        paths = pg.evaluate(
            "() => Array.prototype.map.call("
            "  document.querySelectorAll('#app .sg-canvas [data-copy]'),"
            "  e => e.getAttribute('data-copy'))")
        assert not paths, (
            f"with no root recorded the pane still offered folder paths: "
            f"{paths}")
    finally:
        pg.close()


def test_every_lane_row_offers_a_library_door(sg_page):
    """The inbound lane rows each name a file, so each carries the Library
    door beside its count."""
    _switch(sg_page, "lanes")
    rows = sg_page.evaluate(
        "() => Array.prototype.map.call("
        "  document.querySelectorAll('#app .sg-canvas [data-seed]'),"
        "  e => e.getAttribute('data-seed'))")
    doors = sg_page.evaluate(
        "() => Array.prototype.map.call("
        "  document.querySelectorAll('#app .sg-canvas [data-lib]'),"
        "  e => e.getAttribute('data-lib'))")
    assert rows, "the lanes mode named no file"
    # every file the lanes mode names must be openable in the Library
    missing = sorted(set(rows) - set(doors))
    assert not missing, (
        f"these files are named in the lanes mode with no Library door: "
        f"{missing}")


# ── SECTION 3 · containment, measured in pixels ─────────────────────────
@pytest.mark.parametrize("mode", SVG_MODES)
def test_every_label_in_this_mode_stays_inside_what_bounds_it(sg_page, mode):
    """A label must end before its boundary does, whatever bounds it.

    This is the pin of record for the containment defect, and it covers both
    geometries the pane draws with, because the pane uses both: a label
    inside a card is bounded by that card, and a label placed on open canvas
    beside a dot is bounded by the drawing's own edge. Neither case is
    exempt, and a mode that draws no cards is not thereby unmeasured — which
    is how a containment claim could otherwise be true of one view and
    unexamined in three.
    """
    _switch(sg_page, mode)
    labels = sg_page.evaluate("() => window.__labels()")
    view = sg_page.evaluate("() => window.__viewBox()")
    assert labels, f"{mode} drew no label, so this pin proved nothing"
    assert view, f"{mode} drew no SVG, so there is no boundary to measure"

    # half a user unit of slack absorbs sub-pixel rounding, nothing more
    boxed = [l for l in labels if l["card"]]
    spills = [l for l in boxed if l["right"] - l["card"]["right"] > 0.5]
    assert not spills, (
        f"{mode}: {len(spills)} of {len(boxed)} boxed labels run past their "
        f"own card — " + "; ".join(
            f"{s['text']!r} ends at {s['right']:.1f} in a card ending at "
            f"{s['card']['right']:.1f}" for s in spills[:6]))

    # and every label, boxed or not, stays within the drawing
    off = [l for l in labels
           if l["x"] < view["x"] - 0.5
           or l["right"] > view["x"] + view["w"] + 0.5]
    assert not off, (
        f"{mode}: {len(off)} of {len(labels)} labels run off the drawing "
        f"(0..{view['w']}) — " + "; ".join(
            f"{o['text']!r} spans {o['x']:.1f}..{o['right']:.1f}"
            for o in off[:6]))


@pytest.mark.parametrize("mode", SVG_MODES)
def test_no_two_labels_in_this_mode_run_into_each_other(sg_page, mode):
    """No two drawn labels may overlap on screen.

    Containment is not enough on its own: a name budgeted against a constant
    rather than against the label beside it can sit well inside its card and
    still collide with the door drawn next to it. The test is geometric —
    two label boxes that intersect are two labels a reader sees on top of
    each other — so it needs no knowledge of which view drew them.
    """
    _switch(sg_page, mode)
    labels = sg_page.evaluate("() => window.__labels()")
    assert labels, f"{mode} drew no label, so this pin proved nothing"

    collisions = []
    for i, a in enumerate(labels):
        for b in labels[i + 1:]:
            # two boxes intersect when they overlap on both axes at once
            if (a["right"] - b["x"] > 0.5 and b["right"] - a["x"] > 0.5
                    and a["bottom"] - b["y"] > 0.5 and b["bottom"] - a["y"] > 0.5):
                collisions.append((a, b))

    assert not collisions, (
        f"{mode}: {len(collisions)} pair(s) of labels overlap on screen — "
        + "; ".join(
            f"{a['text']!r} ({a['x']:.0f}..{a['right']:.0f}) over "
            f"{b['text']!r} ({b['x']:.0f}..{b['right']:.0f})"
            for a, b in collisions[:6]))


@pytest.mark.parametrize("mode", [m for m in MODES if m in HTML_MODES])
def test_each_html_mode_contains_its_own_cells(sg_page, mode):
    """An HTML mode's containment is the cell's: no cell may hold content
    wider than the cell itself."""
    _switch(sg_page, mode)
    cells = sg_page.evaluate(
        "() => document.querySelectorAll('#app .sg-canvas td').length")
    assert cells > 0, f"the {mode} mode drew no cells, so this pin proved nothing"
    overflows = sg_page.evaluate("() => window.__cellOverflow()")
    assert not overflows, (
        f"{len(overflows)} {mode} cells overflow their own width: "
        + "; ".join(f"{o['text']!r} by {o['over']}px" for o in overflows[:6]))
