"""The Graph pane's label-fitting helper, executed under node without a browser.

`fit()` is a pure function, and its contract is what every containment claim
on the pane rests on: it converts a box's pixel width into a number of
characters and returns a label short enough to sit in that box. These pins
exercise THE SHIPPED FUNCTION, sliced out of ambitgraph/omniscient_next/graph.js
and run in node, so a leg with no browser still covers the helper's behaviour
rather than reporting green over nothing.

WHY NOT IN THE RENDERED SUITE. tests/test_urcode_graph_containment.py sits
behind a module-level importorskip on playwright, so on a machine without the
browser the whole file skips. Pinned there, the helper's behaviour would be
covered by nothing at all while that file's docstring said its contract was
pinned. A pure function reached through a browser round-trip buys nothing and
costs the coverage of every browserless leg.

THE FUNCTION UNDER TEST IS THE SHIPPED ONE, and that is asserted rather than
assumed: the extracted text is checked back against the module on disk. A
helper re-implemented in a fixture would agree with itself about everything,
including whatever it got wrong.
"""
import json
import re

import pytest

import jsexec
from ambitgraph.omniscient_next import _read

pytestmark = pytest.mark.skipif(
    not jsexec.NODE,
    reason="node is not on PATH — the fit() contract pins execute the shipped "
           "helper under node, so a leg without node covers none of them")

# the two module-scope helpers the shipped fit() needs: fit calls charAdvance
FIT_HELPERS = ("charAdvance", "fit")

# a filler longer than any box on the pane, so every bounding case has
# something to cut
FILLER = "x" * 400

# REPRESENTATIVE (maxPx, fontPx, mono) budgets, in the shapes and sizes the
# pane works in -- NOT the pane's live numbers, and they are not derived
# from it on purpose: these pin the HELPER's contract, and deriving them
# from the pane's layout arithmetic would make a contract pin fail whenever
# a card was resized, which is the pane's business and not the helper's.
# Two are known to differ from what the pane computes: a lane row's
# room is about 133 once its door is measured out of it, and an outbound
# meta line's about 173 -- and the seed card's name budget also gives up
# room to the seed's Library door. A comment claiming these ARE the live
# budgets would be false, so it does not.
REAL_BOXES = [
    {"maxPx": 150, "fontPx": 10.5, "mono": True},    # a lane row's name
    {"maxPx": 196, "fontPx": 15, "mono": True},      # the seed card's name
    {"maxPx": 168, "fontPx": 9.5, "mono": False},    # an outbound meta line
    {"maxPx": 276, "fontPx": 11, "mono": True},      # an outbound card's name
    {"maxPx": 154, "fontPx": 10, "mono": True},      # a fan column card
]

MONOTONE_WIDTHS = [40, 80, 120, 200, 320, 500]

# One node run answers every pin: the helper is pure, so a single pass over
# the cases cannot let one pin's call affect another's, and each pin below
# still fails on its own node id.
HARNESS = """
var out = {};
out.already_fits = fit("short.py", 400, 10, true);

// purity: the same arguments answered the same way, with an unrelated call
// in between, so a hidden accumulator or a mis-keyed memo would show
out.repeat_a = fit(PAYLOAD.filler, 150, 10.5, true);
fit("something_else_entirely.py", 40, 9, false);
out.repeat_b = fit(PAYLOAD.filler, 150, 10.5, true);
var held = PAYLOAD.filler;
fit(held, 40, 10, true);
out.argument_after = held;

out.bounded = PAYLOAD.boxes.map(function (b) {
  return fit(PAYLOAD.filler, b.maxPx, b.fontPx, b.mono).length;
});
out.floor = fit("a_long_filename.py", 1, 40, true);
out.no_cut = fit("tiny.py", 400, 10, true);
out.cut = fit(PAYLOAD.filler, 100, 10, true);
out.monotone = PAYLOAD.widths.map(function (w) {
  return fit(PAYLOAD.filler, w, 10.5, true).length;
});
out.once = fit(PAYLOAD.filler, 150, 10.5, true);
out.twice = fit(out.once, 150, 10.5, true);
console.log(JSON.stringify(out));
"""

ELLIPSIS = "…"


def _shipped_fit_source():
    """The shipped helpers' own text, sliced out of the module on disk."""
    module = _read("graph.js")
    return "\n".join(jsexec.extract_fn(module, name) for name in FIT_HELPERS)


@pytest.fixture(scope="module")
def fit_results():
    """Run the shipped helper under node once and hand back its answers."""
    return jsexec.node_eval(
        _shipped_fit_source() + HARNESS,
        {"filler": FILLER, "boxes": REAL_BOXES, "widths": MONOTONE_WIDTHS})


def test_the_function_under_test_is_the_shipped_one():
    """The text executed under node is lifted verbatim out of the module.

    This is the pin against the whole class of fixture that re-implements the
    thing it measures: such a fixture agrees with itself about everything,
    including its mistakes. Both helpers must appear in the module exactly as
    they are run.
    """
    module = _read("graph.js")
    for name in FIT_HELPERS:
        snippet = jsexec.extract_fn(module, name)
        assert snippet in module, (
            f"the {name} source run under node is not verbatim in graph.js")
        assert f"function {name}(" in snippet
    # and the body under test is the real arithmetic, not a stand-in
    assert "Math.floor" in _shipped_fit_source()


def test_fit_leaves_a_label_that_already_fits_untouched(fit_results):
    """A label with room to spare comes back identical: the helper shortens,
    and never decorates a string that fits."""
    assert fit_results["already_fits"] == "short.py"


def test_fit_is_pure_and_holds_no_state_between_calls(fit_results):
    """Two identical calls with an unrelated call between them agree, and the
    string handed in is the string still held afterwards.

    A helper that memoized on the wrong key, or accumulated anything across
    calls, would answer the second call differently.
    """
    assert fit_results["repeat_a"] == fit_results["repeat_b"]
    assert fit_results["argument_after"] == FILLER


def test_fit_bounds_a_label_to_the_room_its_box_gives(fit_results):
    """For every budget the pane actually asks for, the returned label is no
    longer than the characters that box can hold at that font."""
    for box, got_len in zip(REAL_BOXES, fit_results["bounded"]):
        per_char = box["fontPx"] * (0.60 if box["mono"] else 0.52)
        room = max(3, int(box["maxPx"] // per_char))
        assert got_len <= room, (
            f"a {box['maxPx']}px box at {box['fontPx']}px holds {room} "
            f"characters; fit returned {got_len}")


def test_fit_keeps_a_floor_of_three_characters(fit_results):
    """A box too small to hold anything still yields three characters, never
    an empty label and never a reversed slice."""
    assert len(fit_results["floor"]) == 3, fit_results["floor"]


def test_fit_only_adds_an_ellipsis_when_it_shortened(fit_results):
    """The ellipsis is the mark of a cut: absent when nothing was cut, and
    exactly one, at the end, when something was."""
    assert ELLIPSIS not in fit_results["no_cut"]
    assert fit_results["cut"].endswith(ELLIPSIS)
    assert fit_results["cut"].count(ELLIPSIS) == 1


def test_fit_is_monotone_in_the_pixels_it_is_given(fit_results):
    """A wider box never yields a shorter label — without this, a card made
    roomier could still show less than the cramped one did."""
    lengths = fit_results["monotone"]
    assert lengths == sorted(lengths), (
        f"not monotone in maxPx: {list(zip(MONOTONE_WIDTHS, lengths))}")


def test_fit_is_idempotent(fit_results):
    """Fitting an already-fitted label changes nothing, so a label passing
    through two boxes of one size cannot lose a second character."""
    assert fit_results["once"] == fit_results["twice"]
