"""Every graph view bound to the shared escaper draws a hostile folder name
inertly and whole.

WHY THIS EXISTS SEPARATELY FROM THE RAIL PINS. Sixteen alias sites bind to the
one shared escaper, and a count of declarations finds only eleven: five are
MULTI-DECLARATOR -- `const N=…, FC=…, esc=this._esc;` -- with no declaration
keyword before `esc`. One of them left pointing at a method that does not exist
would break its view, and the rail pins would stay green through all of it,
because the rail pins draw the rail. These six views are the ones no other pin
draws:

    _renderEmpty   _lanesSVG   _orbitSVG   _radialSVG   _tableHTML   _fanSVG

⛔ AND IT DRIVES THEM THROUGH THE PRODUCT'S OWN DISPATCHER, NOT ONE BY ONE.
`_render()` builds the neighbourhood with `this._neigh()` and then picks a view
from `this.mode`. Calling `_render()` per mode therefore exercises the real
`_neigh()` as well, so the structure each view receives is the PRODUCT'S
derivation of the hostile input rather than a `g` shaped by hand to match what
the test expects -- a fixture built from the belief under test agrees with
itself.

BOTH DIRECTIONS, as for the rail: INERT (the name must not reach markup as
markup) and WHOLE (it must decode back to itself exactly once, so an upstream
pre-escape stacking with the sink's escape is caught rather than shipping as
`&amp;lt;`).

THE STUB IS NOT SHARED WITH THE RAIL PIN'S ON PURPOSE. SideRail needs
`createElement` and `appendChild`; SingleGraph needs `querySelectorAll(...)`,
a non-null `[data-fit]`, and an `svg` whose `getAttribute("viewBox")` parses --
`_render()` does `querySelector("svg").getAttribute("viewBox").split(" ")`, so
a stub returning a truthy element with no viewBox throws before any assertion
runs. A merged stub would be larger than either component needs, and a copy is
the thing to avoid only when it is the SAME fact in two places; these are two
different surfaces.
"""
import html
import pathlib

import pytest

import jsexec

HERE = pathlib.Path(__file__).resolve().parent
NEXT = HERE.parent / "ambitgraph" / "omniscient_next"

pytestmark = pytest.mark.skipif(jsexec.NODE is None,
                                reason="node is not installed")

# markup if unescaped, its own text if escaped once
HOSTILE = '<img src=x onerror=alert(1)>a&b"c\'d'

# every mode the dispatcher can route to, so no view is left undrawn
MODES = ("lanes", "fan", "orbit", "radial", "table", "ledger")

DOM_STUB = r"""
var WRITES = [];
function makeEl(tag){
  var el = {
    tagName: String(tag || "div").toUpperCase(),
    attrs: {}, children: [], _listeners: {},
    className: "", textContent: "", tabIndex: 0, hidden: false, onclick: null,
    scrollLeft: 0, scrollTop: 0, clientWidth: 1200, clientHeight: 800,
    classList: { _set: {},
      add: function(c){ this._set[c] = true; },
      remove: function(c){ delete this._set[c]; },
      toggle: function(c, on){ if(on){ this._set[c]=true; } else { delete this._set[c]; } },
      contains: function(c){ return !!this._set[c]; } },
    setAttribute: function(k, v){ this.attrs[k] = String(v); },
    getAttribute: function(k){ return this.attrs.hasOwnProperty(k) ? this.attrs[k] : null; },
    addEventListener: function(ev, fn){ (this._listeners[ev] = this._listeners[ev] || []).push(fn); },
    appendChild: function(c){ this.children.push(c); return c; },
    querySelectorAll: function(sel){ return []; },
    querySelector: function(sel){
      // the view re-reads the svg it has just written and parses its viewBox;
      // a truthy element without one throws before any assertion is reached
      if (String(sel).indexOf("svg") >= 0) {
        var s = makeEl("svg"); s.setAttribute("viewBox", "0 0 1200 800"); return s;
      }
      return makeEl("div");
    }
  };
  Object.defineProperty(el, "innerHTML", {
    get: function(){ return el._html || ""; },
    set: function(v){ el._html = String(v); WRITES.push(String(v)); }
  });
  return el;
}
var document = { createElement: function(tag){ return makeEl(tag); } };
// The constructor registers WINDOW-level listeners with a BARE
// addEventListener -- not an element method -- and node has no global for it,
// so the constructor threw ReferenceError before any assertion ran and the
// pin reported "node failed" with the reason only in the retained file. A
// no-op is the right stub: these pins assert what the views DRAW, never what
// a pointer event does, and recording listeners nobody fires would be stub
// surface with no subject.
if (typeof addEventListener === "undefined") { globalThis.addEventListener = function(){}; }
if (typeof navigator === "undefined") { globalThis.navigator = {userAgent: "node"}; }
"""

RUN_GRAPH = r"""
var g = new SingleGraph(makeEl("div"), PAYLOAD.data);
g.seed = PAYLOAD.seed;
g.mode = PAYLOAD.mode;
if (PAYLOAD.empty) { g._renderEmpty(); } else { g._render(); }
console.log(JSON.stringify({writes: WRITES, mode: PAYLOAD.mode}));
"""


def _sources():
    """graph.js with the dependencies the page serves, in the page's order.

    graph.js calls into paths.js, and escape.js declares the shared escaper
    every view reaches; loading them in the producer's order is what makes this
    the shipped arrangement rather than a convenient one.

    Both are named as DEPS so that a tree that does not serve the escaper
    renders the views without one and this pin fails on the hostile MARKUP,
    rather than failing to open a file and naming the harness as the defect.
    """
    return jsexec.served_source(NEXT, "graph.js",
                                deps=("escape.js", "paths.js"))


def _hostile_data():
    """A payload whose FOLDER and file names are markup.

    Shaped to make the seed have both an inbound and an outbound neighbour, so
    the lane, fan, orbit, radial and table views all have something to draw;
    an empty neighbourhood would let a view return early and the pin would
    pass over markup it never built.
    """
    nodes = [
        {"id": "pkg/" + HOSTILE + ".py", "label": HOSTILE, "f": HOSTILE,
         "d": 2, "in": 1, "ln": 10, "sy": 1, "fns": [], "others": []},
        {"id": "pkg/caller.py", "label": "caller.py", "f": HOSTILE,
         "d": 1, "in": 0, "ln": 4, "sy": 1, "fns": [], "others": []},
        {"id": "pkg/callee.py", "label": "callee.py", "f": "plain",
         "d": 1, "in": 1, "ln": 6, "sy": 1, "fns": [], "others": []},
    ]
    edges = [{"s": 1, "t": 0, "k": "call", "w": 2},
             {"s": 0, "t": 2, "k": "call", "w": 1}]
    folders = [[HOSTILE, 2], ["plain", 1]]
    return {"nodes": nodes, "edges": edges, "folders": folders,
            "run": "run-00000000-0000", "repo": "repo", "engine": "test"}


def _draw(mode, empty=False):
    """Every innerHTML the graph writes for one mode, under node."""
    script = DOM_STUB + _sources() + RUN_GRAPH
    payload = {"data": _hostile_data(), "seed": 0, "mode": mode,
               "empty": empty}
    return jsexec.node_eval(script, payload)["writes"]


def _assert_inert_and_whole(writes, where):
    joined = "".join(writes)
    assert joined.strip(), "%s drew nothing, so this pin proved nothing" % where
    assert "<img" not in joined, (
        "%s let a scanned FOLDER name reach markup as markup -- the graph is "
        "drawn when a seed is opened, so this needs one click at most: %r"
        % (where, joined[:300]))
    assert html.unescape(joined).count(HOSTILE) >= 1, (
        "%s escaped the name but it no longer decodes back to itself, so it "
        "is doubly escaped and a reader sees the escaping rather than the "
        "name: %r" % (where, joined[:300]))


@pytest.mark.parametrize("mode", MODES)
def test_each_graph_view_draws_a_hostile_folder_name_inertly(mode):
    """One assertion per view, so a red names WHICH view is open.

    Parametrised rather than looped: a loop would stop at the first failure
    and a reader would not learn whether the other four share the defect.
    """
    _assert_inert_and_whole(_draw(mode), "the %s view" % mode)


def test_the_empty_graph_view_draws_a_hostile_name_inertly():
    """`_renderEmpty` is the sixth view bound to the escaper; no other pin
    reaches it.

    It assigns innerHTML directly instead of returning a string, which is why
    the recording stub exists rather than a return-value check.
    """
    _assert_inert_and_whole(_draw("lanes", empty=True), "_renderEmpty")


def test_the_fixture_actually_reaches_every_rewired_view():
    """THE CONTROL: the five modes must draw five DIFFERENT markups.

    If the dispatcher fell through to one view for every mode -- a typo in a
    mode name, a default branch swallowing the rest -- the parametrised pins
    above would all pass while four views went untested. Distinct output is
    the cheapest evidence that five different builders ran.
    """
    drawn = {mode: "".join(_draw(mode)) for mode in MODES}
    for mode, markup in drawn.items():
        assert markup.strip(), "the %s view drew nothing" % mode
    assert len(set(drawn.values())) == len(MODES), (
        "two or more modes drew IDENTICAL markup, so the dispatcher is not "
        "reaching five separate views and those pins are vacuous: %r"
        % {mode: len(markup) for mode, markup in drawn.items()})
