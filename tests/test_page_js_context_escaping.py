"""The rail draws a scanned file name, and it must draw it inertly AND whole.

WHAT THESE PIN AND WHY THE RAIL COMES FIRST. `_init_js.py` builds the SideRail
in Python and gives its Graph branch children `{label: n.label, ...}`, where
`n.label` is set in `__init__.py` from `_distinguishing_labels(...)` -- tail
segments of the scanned file's repository path. `siderail.js` writes those
labels into `innerHTML`. The rail is drawn when the page OPENS, so a file whose
name carries markup decides markup with no click.

BOTH DIRECTIONS, AND THE SECOND IS THE ONE THAT IS EASY TO FORGET:
  * INERT -- the hostile name must not reach the markup as markup.
  * WHOLE -- the hostile name must be drawn as its own literal text. Escaping
    happens ONCE, at the sink, in the sink's own language; the Python side
    hands over RAW data. If someone pre-escapes upstream as well, the two
    fixes stack, the page shows `&amp;lt;img ...`, and an inertness-only pin
    stays green while the product is visibly broken.

The whole-text assertion is a guard against a defect that does not exist yet,
so it carries its own CONTROL: the same render is driven with an
already-escaped input, and the pin must FAIL on it. An absence pin that cannot
fail is not a pin.

The stub records every `innerHTML` written anywhere in the rail's tree. It is
deliberately small and each branch exists for a line of the component: a
recording stub is the browserless half, and the browser render harness remains
the behavioural guard for what a user actually sees.
"""
import html
import pathlib

import pytest

import jsexec

HERE = pathlib.Path(__file__).resolve().parent
NEXT = HERE.parent / "ambitgraph" / "omniscient_next"

pytestmark = pytest.mark.skipif(jsexec.NODE is None,
                                reason="node is not installed")

# a name that is markup if it is not escaped, and is its own text if it is
HOSTILE = '<img src=x onerror=alert(1)>a&b"c\'d'

# The DOM the rail needs, and nothing else. Every branch is here because a
# line of SideRail's constructor reaches for it.
DOM_STUB = r"""
var WRITES = [];          // every innerHTML assigned, in order
function makeEl(tag){
  var el = {
    tagName: String(tag).toUpperCase(),
    attrs: {}, children: [], _listeners: {},
    className: "", textContent: "", tabIndex: 0, hidden: false,
    onclick: null,
    classList: {
      _set: {},
      add: function(c){ this._set[c] = true; },
      remove: function(c){ delete this._set[c]; },
      // two-argument form: setActive() calls toggle(name, on)
      toggle: function(c, on){ if(on){ this._set[c] = true; } else { delete this._set[c]; } },
      contains: function(c){ return !!this._set[c]; }
    },
    setAttribute: function(k, v){ this.attrs[k] = String(v); },
    getAttribute: function(k){ return this.attrs.hasOwnProperty(k) ? this.attrs[k] : null; },
    addEventListener: function(ev, fn){
      (this._listeners[ev] = this._listeners[ev] || []).push(fn); },
    appendChild: function(c){ this.children.push(c); return c; },
    // the component looks up the parts it has just written in order to wire
    // clicks onto them; the pin is about the MARKUP, so any element answers
    querySelector: function(sel){ return makeEl("div"); },
    querySelectorAll: function(sel){ return []; }
  };
  // innerHTML is an accessor so the assignment itself is observable: a plain
  // property would be written and lost, and what is written IS the subject
  Object.defineProperty(el, "innerHTML", {
    get: function(){ return el._html || ""; },
    set: function(v){ el._html = String(v); WRITES.push(String(v)); }
  });
  return el;
}
var document = { createElement: function(tag){ return makeEl(tag); } };
"""

RUN_RAIL = r"""
var rail = new SideRail(makeEl("div"), {
  items: PAYLOAD.items, active: "graph",
  onSwitch: function(){}
});
console.log(JSON.stringify({writes: WRITES}));
"""


def _rail_source():
    """The shipped component, whole, because it is a class and not a function.

    `jsexec.extract_fn` slices a top-level `function name(`, which a class
    method is not; loading the module entire runs the code that ships rather
    than a copy of part of it.

    ⛔ escape.js IS A DEPENDENCY, NOT A CONVENIENCE, AND IT IS REQUESTED RATHER
    THAN REQUIRED. The rail calls `escMarkup`, which `escape.js` declares, and
    these modules are concatenated into one script where load order is the only
    import mechanism -- loading siderail.js alone gives `ReferenceError:
    escMarkup is not defined`, and the pin then reports "node failed" with the
    reason only in a transcript, which is a red carrying the harness's reason
    under the subject's name.

    Naming it as a DEP rather than reading it unconditionally is what keeps
    this pin meaningful on a tree that does not serve it yet. Against such a
    tree the rail renders with no escaper and this pin fails on the hostile
    MARKUP -- the defect -- where reading the file outright fails on
    `FileNotFoundError` and proves only that a file is missing.
    """
    return jsexec.served_source(NEXT, "siderail.js", deps=("escape.js",))


def _render(label, note="2 links", color="#6ea8ff"):
    """Every innerHTML the rail writes for one hostile child, under node."""
    items = [
        {"key": "whole", "label": "Whole map", "note": "3 files"},
        {"key": "graph", "label": "Graph", "note": "single node", "open": True,
         "children": [{"label": label, "note": note, "color": color}]},
    ]
    script = DOM_STUB + _rail_source() + RUN_RAIL
    return jsexec.node_eval(script, {"items": items})["writes"]


def _drawn_text(writes, marker):
    """The text the rail wrote inside the element carrying `marker`.

    Returned with its HTML entities decoded, which is what a browser shows a
    reader -- so a value escaped once decodes back to itself and a value
    escaped twice decodes to its own escaped form.
    """
    for written in writes:
        if marker in written:
            return written
    raise AssertionError("no write carried %r; writes=%r" % (marker, writes))


def test_the_rail_draws_a_hostile_child_label_inertly():
    """The zero-click sink: a scanned name must not reach markup as markup."""
    writes = _render(HOSTILE)
    joined = "".join(writes)
    assert "sr-klabel" in joined, (
        "the child label was never drawn, so this pin proved nothing: %r"
        % (writes,))
    assert "<img" not in joined, (
        "a scanned file name reached the rail's innerHTML as MARKUP -- the "
        "rail is drawn when the page opens, so this needs no click. Writes: %r"
        % (writes,))
    assert "onerror" not in joined.replace("onerror=alert(1)&gt;", ""), (
        "the hostile attribute survived into the markup: %r" % (joined,))


def test_the_rail_draws_a_hostile_child_label_as_its_own_text():
    """Escaped ONCE: what the reader sees is the name, not the escaping.

    The Python side hands data over RAW and the sink escapes it. If the data
    is pre-escaped upstream as well, the page draws `&amp;lt;img ...` and an
    inertness-only pin stays green over a visible defect.
    """
    written = _drawn_text(_render(HOSTILE), "sr-klabel")
    assert html.unescape(written).count(HOSTILE) == 1, (
        "the drawn label does not decode back to the name exactly once, so it "
        "is either unescaped or escaped twice: %r" % (written,))


def test_the_whole_text_pin_fails_on_a_double_escaped_label():
    """THE CONTROL for the pin above, and it reds for TWO different reasons.

    The whole-text assertion guards a defect that needs the sink to escape:
    double escaping is an upstream pre-escape PLUS a sink escape. So this
    control is read in two states, and its message says which one it is in
    rather than blaming the pin in both:

      * WHILE THE SINK ESCAPES NOTHING, a pre-escaped label is written
        through once and displays correctly. The defect is NOT REACHABLE,
        the control cannot be demonstrated, and that is what the red means
        -- not that the pin is broken.
      * WHEN THE SINK ESCAPES, a pre-escaped label must come out
        doubly escaped and the whole-text assertion must FAIL on it. Only
        then is this a control.

    A control whose failure message describes the wrong cause costs more than
    no message: it sends a reader to the pin when the answer is in the sink.
    """
    plain = _drawn_text(_render(HOSTILE), "sr-klabel")
    sink_escapes = "<img" not in plain

    pre_escaped = html.escape(HOSTILE, quote=True)
    written = _drawn_text(_render(pre_escaped), "sr-klabel")
    doubled = html.unescape(written).count(HOSTILE) != 1

    if not sink_escapes:
        raise AssertionError(
            "THE SINK DOES NOT ESCAPE YET, so double escaping is not "
            "reachable and this control cannot be demonstrated. This red "
            "means the fix is absent, NOT that the whole-text pin is broken. "
            "It turns into a real control the moment the sink escapes. "
            "Rendered: %r" % (plain[:160],))
    assert doubled, (
        "the sink escapes, yet a PRE-ESCAPED label still decoded back to the "
        "name exactly once -- so the whole-text pin cannot catch double "
        "escaping and an upstream pre-escape would ship as mojibake with "
        "every security pin green: %r" % (written,))


def test_the_rail_draws_a_hostile_child_note_inertly():
    """The note is the second value on the same element and escapes separately."""
    writes = _render("harmless", note=HOSTILE)
    joined = "".join(writes)
    assert "sr-note" in joined, (
        "the child note was never drawn: %r" % (writes,))
    assert "<img" not in joined, (
        "a child note reached the rail's innerHTML as markup: %r" % (joined,))


def test_the_rail_draws_a_hostile_top_level_label_inertly():
    """The top-level labels are literals at every caller -- the fragile shape.

    "Whole map", "Graph" and "Library" are written in `_init_js.py`, so this
    sink is safe only because every present caller passes a constant. It is
    escaped anyway, and pinned anyway, because a sink that is safe only by
    its callers' choice is the shape that escaping at the sink removes.
    """
    items = [{"key": "whole", "label": HOSTILE, "note": "3 files"}]
    script = DOM_STUB + _rail_source() + RUN_RAIL
    writes = jsexec.node_eval(script, {"items": items})["writes"]
    joined = "".join(writes)
    assert "sr-label" in joined, "the top-level label was never drawn"
    assert "<img" not in joined, (
        "a top-level rail label reached innerHTML as markup: %r" % (joined,))


def test_no_page_module_builds_a_url_attribute_from_an_interpolated_value():
    """There is no URL sink in the JS half, and this reds the day one appears.

    The shared escaper module deliberately exposes no URL entry: no page
    module feeds an `href`/`src` sink from an interpolation, and an entry
    with no caller is an abstraction nobody exercises. The RULE still stands
    across both languages -- a URL value passes a scheme allowlist that
    refuses `javascript:`, `data:`, `vbscript:` and protocol-relative
    `//host` before it is escaped -- and the Python half owns its own entry
    where `objects._safe_href` lives. So this pin is the JS half's promise
    that the rule has no JS subject yet: when one appears, this reds, and the
    entry gets built in the same change as its first caller.
    """
    offenders = []
    for path in sorted(NEXT.glob("*.js")):
        for number, line in enumerate(
                path.read_text(encoding="utf-8").splitlines(), 1):
            for attr in ("href", "src"):
                needle = attr + '="'
                at = line.find(needle)
                if at < 0:
                    needle = attr + "='"
                    at = line.find(needle)
                if at < 0:
                    continue
                # an interpolation inside the quoted value: the value closes
                # its own literal and a `+` follows before the quote returns
                rest = line[at + len(needle):]
                if "+" in rest.split(needle[-1])[0]:
                    offenders.append("%s:%d  %s" % (path.name, number,
                                                    line.strip()[:90]))
    assert not offenders, (
        "a URL attribute is now built from an interpolated value, so the JS "
        "half needs the scheme-allowlist entry and this pin's premise is "
        "spent:\n  " + "\n  ".join(offenders))
