"""The whole map's screen additions for the team layer: a zoom-out floor
the layer can raise, and a gather/release pair that lets the layer pull a
named set of files onto a spiral around one point and let them go again.

The map is the one place that knows layout and camera, so beyond the
documentation check below, these pins drive the REAL module (read fresh
off disk on every run, never a copy) in a headless browser through a
minimal harness page: a live WholeMap instance over a small two-team
dataset, clicked and keyed the way the composed page's own UI would.
"""
import json
import math
import re

import pytest

import jsexec
from ambitgraph.omniscient_next import _DIR, _read, css_text
from test_shell_urcode_next import _screen

pytest.importorskip("playwright.sync_api",
                     reason="playwright is not installed — "
                            "the browser pins skip without it")
from playwright.sync_api import sync_playwright  # noqa: E402


def test_the_map_documents_and_exposes_setfloormultiplier_gather_release(tmp_path):
    """Render the screen, then check the three additions are both
    DOCUMENTED in the module's own public-surface contract block and
    WIRED as real assignments on the instance, the same pinning shape the
    doors test uses for onFileLibrary/openFile.

    Steps: build the screen over the fixture scan; cut the public surface
    block out of the comment at the top of the module (between its own
    opening line and the behavioural-invariants paragraph that follows
    it) and assert all three names appear there; then assert each name's
    own `this.X =` assignment is present in the screen, proving the
    documented surface is not merely promised in prose."""
    _, screen = _screen(tmp_path)
    # THE SLICE IS ANCHORED ON THE OWNING MODULE, NOT ON POSITION. The screen
    # carries every module's source concatenated, and several of them open
    # with a PUBLIC SURFACE heading of their own, so "the first one" names
    # whichever module the bundle happens to serve first. That is a position,
    # and a position is not an identity: when the bundle's order changes, a
    # position-anchored slice silently becomes a different module's section and
    # reports a documented name as missing while its documentation sits untouched
    # further down the same string. Cutting from the module's own header
    # sentence -- which appears once in the whole bundle, as does the
    # invariants heading that closes it -- makes the slice say which module it
    # means, so a reordering cannot move it.
    module = screen.split("WholeMap — the whole-graph view")[1]
    surface = module.split("PUBLIC SURFACE")[1].split("Behavioural invariants")[0]
    for name in ("setFloorMultiplier", "gather", "release"):
        assert name in surface, f"{name} missing from the public surface block"
    assert "this.setFloorMultiplier =" in screen, \
        "setFloorMultiplier is not assigned on the instance"
    assert "this.gather =" in screen, \
        "gather is not assigned on the instance"
    assert "this.release =" in screen, \
        "release is not assigned on the instance"


# ── the headless harness ────────────────────────────────────────────────
def _sample_data():
    """Two five-file teams, each one hub file wired to four leaf files, so
    a gather names a real cross-file set and a focus click lands on a
    node whose own connections are themselves inside that gathered set —
    the shape both gather/focus interactions below depend on."""
    def team(prefix, base):
        # index `base` is the hub; base+1..base+4 are its four leaves
        nodes = [{"id": f"{prefix}/hub.py", "f": prefix, "d": 4, "in": 0,
                  "sy": 3, "ln": 40, "syms": ["a", "b", "c"], "lang": "python"}]
        for leaf in ("alpha", "beta", "gamma", "delta"):
            nodes.append({"id": f"{prefix}/{leaf}.py", "f": prefix, "d": 1,
                          "in": 0, "sy": 1, "ln": 10, "syms": [leaf],
                          "lang": "python"})
        edges = [{"s": base, "t": base + k, "k": "inc", "w": 1}
                 for k in (1, 2, 3, 4)]
        return nodes, edges

    billing_nodes, billing_edges = team("billing", 0)
    search_nodes, search_edges = team("search", 5)
    return {"repo": "sample", "run": "run-test", "engine": "test",
            "nodes": billing_nodes + search_nodes,
            "edges": billing_edges + search_edges,
            "folders": [["billing", 5], ["search", 5]]}


BILLING_IDS = [f"billing/{n}.py" for n in ("hub", "alpha", "beta", "gamma", "delta")]
SEARCH_IDS = [f"search/{n}.py" for n in ("hub", "alpha", "beta", "gamma", "delta")]


def _build_page(tmp_path, data=None):
    """Write a page that boots the ACTUAL wholemap.js source (read fresh
    off disk) around the sample dataset, and exposes three test-only
    handles: __wm__ (the live instance), __screenOf (a file id's current
    on-screen point) and __posOf (its current world position) — algebra
    mirroring the module's own toScreen, used only to target clicks and
    read positions, never to duplicate the logic under test."""
    data = data or _sample_data()
    # the same end-of-script-tag guard the real module's own payload uses
    payload = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    # the served prefix, because this source is RUN: wholemap.js calls the
    # shared escaper that escape.js declares, and a page built from the view
    # alone dies on the first render with `escMarkup is not defined`
    source = jsexec.served_source(_DIR, "wholemap.js", deps=("escape.js",))
    # the REAL embed stylesheet (display:none on the card, the zoom
    # controls' own corner, etc.) — never a hand-rolled subset that could
    # drift from what the composed page actually applies. `.wm-stage`'s
    # own `flex:1` is inert with no flex parent here, so the harness only
    # needs to give the standalone container its own fixed box.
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
        'window.__posOf = function(id) {'
        '  var N = window.__wm__._internals.N;'
        '  var i = N.findIndex(function(n) { return n.id === id; });'
        '  return {x: N[i].x, y: N[i].y};'
        '};'
        'window.__stageSize = function() {'
        '  var cv = document.querySelector("canvas");'
        '  return {w: cv.clientWidth, h: cv.clientHeight};'
        '};'
        '</script></body></html>')
    p = tmp_path / "wholemap_harness.html"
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
    test's gather/focus state can leak into the next one; fails the test
    if the page itself ever raised, since a broken construct would
    otherwise show up only as silently wrong positions downstream."""
    errors = []
    pg = _browser.new_page(viewport={"width": 1200, "height": 800})
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(_build_page(tmp_path).resolve().as_uri(), wait_until="load")
    pg.wait_for_timeout(300)
    yield pg
    pg.close()
    assert not errors, f"the page raised: {errors}"


def _pos(pg, file_id):
    return pg.evaluate("id => window.__posOf(id)", file_id)


def _all_pos(pg, ids):
    return {i: _pos(pg, i) for i in ids}


def _close(a, b, tol=1e-3):
    """Same point within `tol` world units — named per-call so a failing
    assertion states exactly how tight the check was."""
    return abs(a["x"] - b["x"]) <= tol and abs(a["y"] - b["y"]) <= tol


def _click_file(pg, file_id):
    pt = pg.evaluate("id => window.__screenOf(id)", file_id)
    pg.mouse.click(pt["x"], pt["y"])


# ── a second gather, and a focus inside a gather ────────────────────────
def test_gather_team_a_then_team_b_then_release_restores_team_a_exactly_1e3(
        wm_page):
    """A second gather while the first stands must not strand it
    permanently. Steps: capture team A's settled positions;
    gather A and let its spiral animation fully finish; gather B — with
    no wait in between, so the interruption lands inside the same
    synchronous call the bug lives in; let B settle; release (the Esc
    action) to send B home; then assert every one of A's five nodes is
    back at its own pre-gather position, within 1e-3 world units."""
    pg = wm_page
    before_a = _all_pos(pg, BILLING_IDS)

    pg.evaluate("ids => window.__wm__.gather(ids, {x: 400, y: 400})", BILLING_IDS)
    pg.wait_for_timeout(650)          # A's 450ms spiral fully settles
    pg.evaluate("ids => window.__wm__.gather(ids, {x: 900, y: 900})",
                SEARCH_IDS)            # interrupts A's standing gather
    pg.wait_for_timeout(650)          # B's 450ms spiral fully settles
    pg.evaluate("() => window.__wm__.release()")   # the Esc action, on B
    pg.wait_for_timeout(650)

    after_a = _all_pos(pg, BILLING_IDS)
    stranded = [i for i in BILLING_IDS if not _close(before_a[i], after_a[i])]
    assert not stranded, \
        f"team A nodes never eased home after being pre-empted: {stranded}"


def test_gather_then_focus_then_escape_escape_restores_all_nodes_1e3(
        wm_page):
    """setFocus takes its savedPos snapshot from whatever position a node
    currently holds, so focusing a gathered node while its own gather still
    stands must not freeze the SPIRAL position into that snapshot — or Esc
    would restore to it instead of home.

    Steps: wire onFileSelect to release the standing gather the instant a
    file is selected, the way the composed page's own layer does; gather
    a team and let it settle at the spiral; click the team's hub (whose
    four leaves are its own gathered connections); let both the focus
    orbit and the triggered release fully settle; Esc; Esc; then assert
    every one of the team's five nodes is back at its own pre-gather
    position, within 1e-3 world units."""
    pg = wm_page
    before = _all_pos(pg, BILLING_IDS)

    pg.evaluate("() => { window.__wm__.onFileSelect = "
                "function() { window.__wm__.release(); }; }")
    # the camera's own centre projects to the middle of the stage, so the
    # gathered set — and the click that follows — both land on-screen
    point = pg.evaluate("() => { const c = window.__wm__._internals.cam;"
                         " return {x: c.x, y: c.y}; }")
    pg.evaluate("(a) => window.__wm__.gather(a.ids, a.point)",
                {"ids": BILLING_IDS, "point": point})
    pg.wait_for_timeout(650)          # the gather's own 450ms spiral settles
    _click_file(pg, "billing/hub.py")     # setFocus, then the release it triggers
    pg.wait_for_timeout(650)          # the focus orbit + triggered release settle
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(650)          # releaseFocus's own 380ms settles
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(150)

    after = _all_pos(pg, BILLING_IDS)
    misplaced = [i for i in BILLING_IDS if not _close(before[i], after[i])]
    assert not misplaced, \
        f"nodes misplaced after gather + focus + Esc + Esc: {misplaced}"


def test_focus_then_gather_then_escape_escape_restores_all_nodes_1e3(
        wm_page):
    """Pins the MIRROR of the focus/gather interplay: a gather started
    while a focus already stands must absorb that focus — snapping its
    orbit home and closing its card — before taking its own position
    snapshot. Otherwise the gather saves the ORBIT positions as home,
    and on Esc the gather's longer return animation overwrites the focus
    release's shorter one frame by frame, leaving the orbited nodes
    stranded at the orbit.

    Steps: capture the team's settled positions; click the team's hub so
    its four leaves ease into orbit, and let that settle; gather the
    whole team while the focus still stands; after the spiral settles,
    assert the focus card is gone (the gather absorbed the focus); then
    release (the layer's Esc action) and press Escape (the map's own),
    in the composed page's own order; assert every one of the team's
    five nodes is back at its own pre-focus position, within 1e-3 world
    units."""
    pg = wm_page
    before = _all_pos(pg, BILLING_IDS)

    _click_file(pg, "billing/hub.py")     # focus first: leaves ease into orbit
    pg.wait_for_timeout(650)          # the 450ms orbit fully settles
    point = pg.evaluate("() => { const c = window.__wm__._internals.cam;"
                         " return {x: c.x, y: c.y}; }")
    pg.evaluate("(a) => window.__wm__.gather(a.ids, a.point)",
                {"ids": BILLING_IDS, "point": point})   # gather over a live focus
    pg.wait_for_timeout(650)          # the gather's own spiral settles

    card_shown = pg.evaluate(
        "() => { const card = document.querySelector('.wm-card');"
        " return !!card && card.style.display === 'block'; }")
    assert not card_shown, \
        "the focus card is still open after a gather absorbed the focus"

    pg.evaluate("() => window.__wm__.release()")   # the layer's Esc half
    pg.keyboard.press("Escape")                    # the map's own Esc half
    pg.wait_for_timeout(650)

    after = _all_pos(pg, BILLING_IDS)
    stranded = [i for i in BILLING_IDS if not _close(before[i], after[i])]
    assert not stranded, \
        f"nodes stranded after focus + gather + Esc + Esc: {stranded}"


# ── the zoom floor, the on-stage spiral, and the documented constant ────
def test_floor_multiplier_clamps_zoom_out_floor_and_fit_all_lands_on_fit_scale(
        wm_page):
    """The zoom-out floor and its coercion. Steps: read fitScale; drive
    the zoom-out button hard under floorMultiplier 0.72 and confirm the
    floor holds at 0.72*fitScale; set it back to 1 and confirm the floor
    returns to fitScale; call fitAll() under each setting and confirm it
    lands exactly on fitScale both times (the fit target sits above
    either floor, so neither clamp ever touches it); then feed
    setFloorMultiplier a non-numeric value and confirm the camera stays
    finite at the 1x fallback floor rather than blanking on NaN."""
    pg = wm_page
    fit_scale = pg.evaluate("() => window.__wm__._state().fitScale")

    def zoom_out_floor(mult):
        pg.evaluate("(m) => window.__wm__.setFloorMultiplier(m)", mult)
        for _ in range(30):
            pg.click("[data-z='out']")
        return pg.evaluate("() => window.__wm__._state().scale")

    scale_072 = zoom_out_floor(0.72)
    assert abs(scale_072 - fit_scale * 0.72) < 1e-6, (scale_072, fit_scale)

    scale_1 = zoom_out_floor(1)
    assert abs(scale_1 - fit_scale) < 1e-6, (scale_1, fit_scale)

    for mult in (0.72, 1):
        pg.evaluate("(m) => window.__wm__.setFloorMultiplier(m)", mult)
        pg.evaluate("() => window.__wm__.fitAll()")
        pg.wait_for_timeout(600)
        landed = pg.evaluate("() => window.__wm__._state().scale")
        assert abs(landed - fit_scale) < 1e-6, (mult, landed, fit_scale)

    # a non-numeric multiplier must fall back to 1, never NaN
    pg.evaluate("() => window.__wm__.setFloorMultiplier('not-a-number')")
    for _ in range(30):
        pg.click("[data-z='out']")
    scale_after_bad = pg.evaluate("() => window.__wm__._state().scale")
    assert math.isfinite(scale_after_bad), scale_after_bad
    assert abs(scale_after_bad - fit_scale) < 1e-6, scale_after_bad


def test_gather_bounds_every_node_onto_the_stage_and_release_restores_1e3(
        wm_page):
    """The on-stage spiral and the release contract together. Steps: zoom the
    live camera in hard (writing cam.s directly, bypassing the UI's own
    auto-focus debounce) so the spiral's raw, uncapped radius would
    project far past the stage; gather every node of one team around a
    world point near the top of the stage — mirroring the real page's
    own anchor sitting close to an edge; after the spiral settles, assert
    every gathered node's own on-screen projection is inside the stage
    rect; release, and assert every node is back at its own pre-gather
    position within 1e-3 world units."""
    pg = wm_page
    before = _all_pos(pg, BILLING_IDS)
    stage = pg.evaluate("() => window.__stageSize()")

    # zoom in hard enough that 14*sqrt(k) world units would, uncapped,
    # project to many hundreds of screen pixels
    pg.evaluate("() => { const st = window.__wm__._state();"
                " window.__wm__._internals.cam.s = st.fitScale * 40; }")
    # a world point whose CURRENT screen projection sits near the top of
    # the stage, the same edge-hugging anchor the real page uses
    anchor = pg.evaluate(
        "() => { const cam = window.__wm__._internals.cam;"
        " const s = window.__stageSize();"
        " return {x: (s.w / 2 - s.w / 2) / cam.s + cam.x,"
        "         y: (80 - s.h / 2) / cam.s + cam.y}; }")

    pg.evaluate("(a) => window.__wm__.gather(a.ids, a.point)",
                {"ids": BILLING_IDS, "point": anchor})
    pg.wait_for_timeout(650)

    slack = 2   # px, floating-point/edge-rounding slack around the margin
    for file_id in BILLING_IDS:
        pt = pg.evaluate("id => window.__screenOf(id)", file_id)
        assert -slack <= pt["x"] <= stage["w"] + slack, (file_id, pt, stage)
        assert -slack <= pt["y"] <= stage["h"] + slack, (file_id, pt, stage)

    pg.evaluate("() => window.__wm__.release()")
    pg.wait_for_timeout(650)
    after = _all_pos(pg, BILLING_IDS)
    bad = [i for i in BILLING_IDS if not _close(before[i], after[i])]
    assert not bad, f"nodes not restored exactly after release: {bad}"


def test_the_golden_angle_comment_is_honest_about_the_constant():
    """The spiral's 2.4 rad step is a close
    approximation of the golden angle, not the golden angle itself — the
    comment must either compute the exact constant or say plainly that
    2.4 approximates it, rather than state the rounded literal as an
    identity."""
    # ⚠ THE MODULE AS TEXT, NOT AS A PAGE -- deliberately `_read` and not the
    # served prefix. This asserts about the module's own SOURCE and never runs
    # it, so it needs no dependency and adding one would say it did. The other
    # loader in this file (the gather harness above) does run its source and
    # asks the producer for the prefix; one file holding both is why a loader
    # check has to classify per SITE and not per file.
    source = _read("wholemap.js")
    exact = re.search(r"Math\.PI\s*\*\s*\(\s*3\s*-\s*Math\.sqrt\(5\)\s*\)",
                       source)
    reworded = ("approxima" in source and "golden angle" in source
                and "2.39996" in source)
    assert exact or reworded, \
        "the '2.4 is the golden angle' comment still states a rounded " \
        "constant as an identity"
