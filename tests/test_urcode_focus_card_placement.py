"""The whole map's focus card must never sit on the very thing it
describes. A fixed p.x+18/p.y-14 offset from the focused node would, at
deep zoom, land the card right on that node's own orbiting connections,
the narrowed edges, and sometimes the arriving folder.

The map is the one place that knows layout and camera, so these pins
drive the REAL module (read fresh off disk on every run, never a copy)
in a headless browser through a minimal harness page: a live WholeMap
instance over a small one-folder dataset, clicked and keyed the way the
composed page's own UI would — the same harness shape
tests/test_urcode_gather.py uses for its own screen additions.
"""
import math

import pytest

import jsexec
from ambitgraph.omniscient_next import _DIR, _read, css_text

pytest.importorskip("playwright.sync_api",
                     reason="playwright is not installed — "
                            "the browser pins skip without it")
from playwright.sync_api import sync_playwright  # noqa: E402


# ── the headless harness (the same shape as test_urcode_gather.py's) ────
def _sample_data():
    """One five-file folder — a hub wired to four leaves — is all these
    placement pins need: a real focus target with real connections, so
    a card sitting on the orbit is the exact shape under test."""
    nodes = [{"id": "core/hub.py", "f": "core", "d": 4, "in": 0,
              "sy": 3, "ln": 40, "syms": ["a", "b", "c"], "lang": "python"}]
    for leaf in ("alpha", "beta", "gamma", "delta"):
        nodes.append({"id": f"core/{leaf}.py", "f": "core", "d": 1,
                      "in": 0, "sy": 1, "ln": 10, "syms": [leaf],
                      "lang": "python"})
    edges = [{"s": 0, "t": k, "k": "inc", "w": 1} for k in (1, 2, 3, 4)]
    return {"repo": "sample", "run": "run-test", "engine": "test",
            "nodes": nodes, "edges": edges, "folders": [["core", 5]]}


HUB_ID = "core/hub.py"


def _build_page(tmp_path, data=None):
    """Write a page that boots the ACTUAL wholemap.js source (read fresh
    off disk) around the sample dataset, or around `data` when one is
    given, and exposes two test-only
    handles: __screenOf (a file id's current on-screen point, viewport-
    absolute) and __stageSize (the canvas's own client size) — algebra
    mirroring the module's own toScreen, used only to target clicks and
    read positions, never to duplicate the logic under test."""
    import json
    payload = json.dumps(data or _sample_data(), separators=(",", ":")).replace("</", "<\\/")
    # the served prefix: wholemap.js calls the shared escaper that escape.js
    # declares, and a page built from the view alone dies on the first render
    # with `escMarkup is not defined`
    source = jsexec.served_source(_DIR, "wholemap.js", deps=("escape.js",))
    html = (
        '<!doctype html><html><head><meta charset="utf-8"><style>'
        + css_text() +
        'html,body{margin:0;background:#111}'
        '#app{position:relative;width:1200px;height:800px}'
        '</style></head><body><div id="app"></div>'
        '<script>window.__DATA__ = ' + payload + ';</script>'
        '<script>' + source + '</script>'
        '<script>'
        'window.__wm__ = new WholeMap(document.getElementById("app"), window.__DATA__);'
        'window.__screenOf = function(id) {'
        '  var N = window.__wm__._internals.N, cam = window.__wm__._internals.cam;'
        '  var i = N.findIndex(function(n) { return n.id === id; });'
        '  var n = N[i], cv = document.querySelector("canvas");'
        '  var r = cv.getBoundingClientRect();'
        '  var vw = cv.clientWidth, vh = cv.clientHeight;'
        '  return {x: (n.x - cam.x) * cam.s + vw / 2 + r.left,'
        '          y: (n.y - cam.y) * cam.s + vh / 2 + r.top};'
        '};'
        'window.__stageSize = function() {'
        '  var cv = document.querySelector("canvas");'
        '  return {w: cv.clientWidth, h: cv.clientHeight};'
        '};'
        '</script></body></html>')
    p = tmp_path / "wholemap_placement_harness.html"
    p.write_text(html, encoding="utf-8")
    return p


@pytest.fixture(scope="module")
def _browser():
    """One headless Chromium for the whole file: pages are cheap to open
    and close per test, the browser process itself is not."""
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        yield b
        b.close()


@pytest.fixture
def wm_page(_browser, tmp_path):
    """A fresh page over a fresh harness instance for every test, so no
    test's focus state can leak into the next one; fails the test if the
    page itself ever raised, since a broken construct would otherwise
    show up only as silently wrong positions downstream."""
    errors = []
    pg = _browser.new_page(viewport={"width": 1200, "height": 800})
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(_build_page(tmp_path).resolve().as_uri(), wait_until="load")
    pg.wait_for_timeout(300)
    yield pg
    pg.close()
    assert not errors, f"the page raised: {errors}"


def _click_file(pg, file_id):
    pt = pg.evaluate("id => window.__screenOf(id)", file_id)
    pg.mouse.click(pt["x"], pt["y"])


def _place_node_at(pg, file_id, cx, cy):
    """Moves the CAMERA (never the node) so file_id's own node projects
    to canvas-relative point (cx, cy) at the current scale — lets a test
    put the focus target at a chosen screen location without depending
    on the settled layout's own position."""
    pg.evaluate(
        "(a) => { const wm = window.__wm__;"
        " const N = wm._internals.N, cam = wm._internals.cam;"
        " const i = N.findIndex(n => n.id === a.id), n = N[i];"
        " const cv = document.querySelector('canvas');"
        " const vw = cv.clientWidth, vh = cv.clientHeight;"
        " cam.x = n.x - (a.cx - vw / 2) / cam.s;"
        " cam.y = n.y - (a.cy - vh / 2) / cam.s; }",
        {"id": file_id, "cx": cx, "cy": cy})


def _screen_pt(pg, file_id):
    """The focused node's own screen point, in the same canvas-relative
    frame as _card_rect below — undoes __screenOf's own viewport offset
    so the two can be measured against each other directly."""
    return pg.evaluate(
        "(id) => { const cv = document.querySelector('canvas');"
        " const cr = cv.getBoundingClientRect(); const p = window.__screenOf(id);"
        " return {x: p.x - cr.left, y: p.y - cr.top}; }", file_id)


def _card_rect(pg):
    """The focus card's own rect, canvas-relative — the frame every
    corner/inset/distance check in this file is measured in."""
    return pg.evaluate(
        "() => { const cv = document.querySelector('canvas');"
        " const cr = cv.getBoundingClientRect();"
        " const r = document.querySelector('.wm-card').getBoundingClientRect();"
        " return {left: r.left - cr.left, top: r.top - cr.top,"
        "         right: r.right - cr.left, bottom: r.bottom - cr.top,"
        "         w: r.width, h: r.height}; }")


def _dist_point_to_rect(p, r):
    """Euclidean distance from point p to the nearest point of rect r —
    0 when p sits inside r."""
    dx = max(r["left"] - p["x"], 0, p["x"] - r["right"])
    dy = max(r["top"] - p["y"], 0, p["y"] - r["bottom"])
    return math.hypot(dx, dy)


def _corner_of(rect, stage, inset=12, tol=2.5):
    """Which of the stage's four corners rect sits inset `inset` px from
    on BOTH axes, as a two-letter code ('tl'/'tr'/'bl'/'br'), or None
    when it does not match a fixed-inset corner on at least one axis."""
    left = abs(rect["left"] - inset) <= tol
    right = abs(stage["w"] - rect["right"] - inset) <= tol
    top = abs(rect["top"] - inset) <= tol
    bottom = abs(stage["h"] - rect["bottom"] - inset) <= tol
    h = "l" if left else "r" if right else None
    v = "t" if top else "b" if bottom else None
    return (v + h) if (h and v) else None


def _rect_overlap_area(a, b):
    """The overlap area, in px², between two {left,top,right,bottom}
    rects in the same frame — 0 when they do not intersect on an axis."""
    w = max(0, min(a["right"], b["right"]) - max(a["left"], b["left"]))
    h = max(0, min(a["bottom"], b["bottom"]) - max(a["top"], b["top"]))
    return w * h


def _elem_rect(pg, selector):
    """One DOM element's own rect, canvas-relative — the same frame
    _card_rect reads, so an obstacle element and the card can be
    measured against each other directly."""
    return pg.evaluate(
        "(sel) => { const cv = document.querySelector('canvas');"
        " const cr = cv.getBoundingClientRect();"
        " const el = document.querySelector(sel);"
        " const r = el.getBoundingClientRect();"
        " return {left: r.left - cr.left, top: r.top - cr.top,"
        "         right: r.right - cr.left, bottom: r.bottom - cr.top}; }",
        selector)


def _register_empty_obstacles(pg):
    """Opts the page into corner placement: registering a cardObstacles
    provider — even one returning no rects — is what switches the card
    from its default adjacent placement to the obstacle-scored corner
    rule, so a screen that never registers keeps its shipped look."""
    pg.evaluate("() => { window.__wm__.cardObstacles = () => []; }")


# ── corner placement must be OPT-IN — a screen that never registers
#    obstacles keeps the shipped adjacent placement ─────────────────────
def test_without_a_registered_provider_the_card_keeps_its_adjacent_placement(
        wm_page):
    """Pins the gate that keeps the shipped product screen
    placement-identical: with NO cardObstacles provider registered, the
    card sits at its default small offset beside the focused node —
    never at a 12px stage corner.

    Steps: without registering any provider, move the camera so the hub
    projects near the stage centre; click it; assert the card's rect
    sits adjacent to the node (its left edge a small fixed offset right
    of the node's own point, its top a small offset above it) and that
    it does NOT match any fixed-inset stage corner."""
    pg = wm_page
    stage = pg.evaluate("() => window.__stageSize()")
    _place_node_at(pg, HUB_ID, 620, 430)
    _click_file(pg, HUB_ID)
    pg.wait_for_timeout(50)

    rect = _card_rect(pg)
    node = _screen_pt(pg, HUB_ID)

    assert _corner_of(rect, stage) is None, \
        f"card jumped to a stage corner without any registered provider: " \
        f"{rect} vs stage {stage}"
    # the shipped placement: left = node.x + 18, top = node.y - 14, each
    # clamped only at the viewport's own edges (not in play mid-stage)
    assert abs(rect["left"] - (node["x"] + 18)) <= 2.5, (rect, node)
    assert abs(rect["top"] - (node["y"] - 14)) <= 2.5, (rect, node)


# ── the corner rule, exercised WITH a registered provider ───────────────
def test_focus_near_stage_centre_places_the_card_in_a_corner_clear_of_the_node(
        wm_page):
    """Pins the worst case: a file focused
    near the stage's own centre, where a fixed offset would land the
    card right on top of the very node (and its orbiting connections)
    it describes.

    Steps: move the camera so the hub node projects near the stage
    centre (offset from the exact midpoint so the farthest-corner pick
    is unambiguous); click it; read the card's own rect and the node's
    own screen point, both in the same canvas-relative frame; assert
    the card sits inset 12px from one of the stage's four corners,
    fully inside the stage, and its rect does not come within 240px of
    the focused node's own screen point."""
    pg = wm_page
    stage = pg.evaluate("() => window.__stageSize()")
    _register_empty_obstacles(pg)
    _place_node_at(pg, HUB_ID, 620, 430)
    _click_file(pg, HUB_ID)
    pg.wait_for_timeout(50)

    rect = _card_rect(pg)
    node = _screen_pt(pg, HUB_ID)

    assert rect["left"] >= -1 and rect["right"] <= stage["w"] + 1, (rect, stage)
    assert rect["top"] >= -1 and rect["bottom"] <= stage["h"] + 1, (rect, stage)
    assert _corner_of(rect, stage) is not None, \
        f"card is not inset 12px from a stage corner: {rect} vs stage {stage}"
    d = _dist_point_to_rect(node, rect)
    assert d >= 240, \
        f"card rect is within {d:.0f}px of the focused node's own screen " \
        f"point (need >= 240): card {rect}, node {node}"


def test_focus_in_a_corner_quadrant_places_the_card_in_the_opposite_corner(
        wm_page):
    """Pins the corner-following rule itself: the card sits at the
    corner FARTHEST from the focused node, so a node living in one
    corner's own quadrant sends the card to the opposite one.

    Steps: move the camera so the hub node projects into the stage's
    own top-left quadrant; click it; assert the card lands in the
    bottom-right corner, inset 12px from both of its edges."""
    pg = wm_page
    stage = pg.evaluate("() => window.__stageSize()")
    _register_empty_obstacles(pg)
    _place_node_at(pg, HUB_ID, 150, 120)
    _click_file(pg, HUB_ID)
    pg.wait_for_timeout(50)

    rect = _card_rect(pg)
    assert _corner_of(rect, stage) == "br", \
        f"card did not move to the opposite (bottom-right) corner: " \
        f"{rect} vs stage {stage}"


def test_escape_hides_the_focus_card(wm_page):
    """Pins the existing Esc contract, unchanged by the corner
    placement: whichever corner the card is sitting in, Esc still
    releases the focus and hides it.

    Steps: focus the hub; confirm the card is shown; press Escape;
    confirm it is hidden again."""
    pg = wm_page
    _click_file(pg, HUB_ID)
    pg.wait_for_timeout(50)
    assert pg.evaluate(
        "() => document.querySelector('.wm-card').style.display") == "block"

    pg.keyboard.press("Escape")
    pg.wait_for_timeout(50)
    assert pg.evaluate(
        "() => document.querySelector('.wm-card').style.display") == "none"


def test_the_focus_card_counts_one_link_and_one_symbol_in_the_singular(_browser, tmp_path):
    """A file with one link and one symbol reads "0 inbound · 1 link · 1 symbol · core/" on its card.

    Logic: a hub wired to two leaves, so a leaf carries one link and one
    symbol and the hub two of each. The leaf's card is the case of one; the
    hub's card, the control, reads exactly the plural line it always has.
    Steps: focus a leaf and read the card, release it with Esc, then focus
    the hub and read the card again.
    """
    nodes = [{"id": HUB_ID, "f": "core", "d": 2, "in": 0, "sy": 2, "ln": 20,
              "syms": ["a", "b"], "lang": "python"}]
    for leaf in ("alpha", "beta"):
        nodes.append({"id": f"core/{leaf}.py", "f": "core", "d": 1, "in": 0,
                      "sy": 1, "ln": 10, "syms": [leaf], "lang": "python"})
    data = {"repo": "sample", "run": "run-test", "engine": "test", "nodes": nodes,
            "edges": [{"s": 0, "t": k, "k": "inc", "w": 1} for k in (1, 2)],
            "folders": [["core", 3]]}
    errors = []
    pg = _browser.new_page(viewport={"width": 1200, "height": 800})
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(_build_page(tmp_path, data).resolve().as_uri(), wait_until="load")
    pg.wait_for_timeout(300)
    read = "() => document.querySelector('.wm-card-m').textContent"
    _click_file(pg, "core/alpha.py")
    pg.wait_for_timeout(50)
    leaf_line = pg.evaluate(read)
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(600)
    _click_file(pg, HUB_ID)
    pg.wait_for_timeout(50)
    hub_line = pg.evaluate(read)
    pg.close()
    assert not errors, f"the page raised: {errors}"
    assert hub_line == "0 inbound · 2 links · 2 symbols · core/", hub_line
    assert leaf_line == "0 inbound · 1 link · 1 symbol · core/", leaf_line


# ── a corner pick that reads only the node lands ON the stage's own
#    furniture and on a caller's own overlays, so it reads obstacles too ─
def test_a_registered_obstacle_pushes_the_card_off_the_corner_it_covers(
        wm_page):
    """Pins the obstacle rule at its root: the corner choice must read
    obstacles, not just the node. test_focus_in_a_corner_quadrant_
    ...  above shows a node placed in the stage's own top-left quadrant
    sends the bare farthest-from-node rule's card to the bottom-right
    corner; this test covers that exact corner with a synthetic obstacle
    a caller registers through the cardObstacles surface, before the
    focus that first positions the card, so the very first pick already
    sees it.

    Steps: register a cardObstacles provider returning one rect that
    fully covers the stage's bottom-right quadrant (so it fully covers
    whatever the card's own rect turns out to be there); place the hub
    node in the top-left quadrant and click it; assert the card lands
    somewhere OTHER than bottom-right, with zero overlap against the
    registered rect. A corner pick that reads only the node fails
    this: the card still lands at bottom-right, on the obstacle."""
    pg = wm_page
    stage = pg.evaluate("() => window.__stageSize()")
    obstacle = {"left": stage["w"] / 2, "top": stage["h"] / 2,
                "right": stage["w"], "bottom": stage["h"]}
    pg.evaluate(
        "(o) => { window.__wm__.cardObstacles = function() { return [o]; }; }",
        obstacle)
    _place_node_at(pg, HUB_ID, 150, 120)
    _click_file(pg, HUB_ID)
    pg.wait_for_timeout(50)

    rect = _card_rect(pg)
    corner = _corner_of(rect, stage)
    assert corner != "br", \
        f"card still landed on the obstacle-covered bottom-right corner: {rect}"
    overlap = _rect_overlap_area(rect, obstacle)
    assert overlap == 0, \
        f"card rect {rect} overlaps the registered obstacle {obstacle} " \
        f"by {overlap:.0f}px²"


def test_card_avoids_the_hint_box_when_the_farthest_corner_is_occupied(
        wm_page):
    """Pins the obstacle rule's other half: once a page has opted into corner
    placement, the stage's OWN furniture must be read too — a provider
    returning no rects still turns furniture scoring on. The hint box
    (.wm-hint) sits at the bottom-left corner; a node placed in the
    stage's own top-right quadrant sends the bare farthest-from-node
    rule to that exact corner. The bottom-right corner carries no
    furniture at this stage size, so a zero-overlap corner exists.

    Steps: register an empty cardObstacles provider (the corner-mode
    opt-in), place the hub node in the top-right quadrant and click it;
    read the hint box's own live rect; assert the card's rect has zero
    overlap with it."""
    pg = wm_page
    _register_empty_obstacles(pg)
    _place_node_at(pg, HUB_ID, 1050, 120)
    _click_file(pg, HUB_ID)
    pg.wait_for_timeout(50)

    rect = _card_rect(pg)
    hint = _elem_rect(pg, ".wm-hint")
    overlap = _rect_overlap_area(rect, hint)
    assert overlap == 0, \
        f"card rect {rect} overlaps the live hint box {hint} by " \
        f"{overlap:.0f}px²"
