"""The artifact's numeric fields are ints at the boundary, or the build refuses.

WHAT THIS CLOSES, AND WHY ESCAPING ALONE DID NOT. The escaper round made every
markup sink escape its value, and scoped its claim to REPOSITORY-DERIVED
strings -- file names, folder names, symbol names. Three fields of the run
artifact are declared NUMBERS and were copied through untouched on the premise
that a number cannot carry markup: `files[].lines` in symbols.json, the per-file
counts in edges.json's `inbound`, and `calls[].n_sites`.

⛔ A NUMBER CANNOT CARRY MARKUP. A FIELD DECLARED NUMERIC CAN, because what
arrives is whatever the producer wrote, and JSON will carry a string in a field
a schema calls a count. The browser bar proved it: one payload in those three
fields executed zero-click in four places, served and exported.

THE CURE HERE IS THE BOUNDARY, not the sink. A count is an int by the
artifact's own contract, so a producer handing over a string is lying about that
contract, and the honest answer is to refuse the run and name the field rather
than to render the lie safely. The sinks are being fixed too -- that is the
other half, and these two are deliberately independent: either alone would stop
the known attack, and the pair is what makes the class closed rather than this
instance patched.

⚠ REFUSING IS A BEHAVIOUR CHANGE AND IT IS THE POINT. A corrupt run stops
building a page instead of drawing a wrong number. A count silently coerced to
zero would be a false-safe: nothing fails, the page looks fine, and the figure a
reader trusts is fiction.
"""
import io
import json
import os

import pytest

from ambitgraph.omniscient_next import build_data

PAYLOAD = '<img src=x onerror="window.__pin=1">'

A, B = "pkg/a.py", "pkg/b.py"


def _write(run, symbols, edges):
    res = os.path.join(run, "results")
    os.makedirs(res, exist_ok=True)
    for name, doc in (("symbols.json", symbols), ("edges.json", edges)):
        with io.open(os.path.join(res, name), "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
    return run


def _run_dir(tmp_path, *, lines=10, inbound=2, n_sites=3, drop_lines=False):
    """A two-file run whose three numeric fields are the caller's to choose."""
    a = {"uid": A, "lang": "python", "symbols": []}
    if not drop_lines:
        a["lines"] = lines
    symbols = {"files": [a, {"uid": B, "lang": "python", "lines": 4,
                             "symbols": []}]}
    edges = {"engine": "pin", "inbound": {A: inbound}, "includes": [],
             "calls": [{"caller_unit": B, "callee_unit": A,
                        "n_sites": n_sites}]}
    return _write(str(tmp_path), symbols, edges)


def _node(payload, uid):
    for node in payload["nodes"]:
        if node["id"] == uid:
            return node
    raise AssertionError("no node %r in the payload" % uid)


# ---------------------------------------------------------------- the control

def test_a_well_formed_run_still_builds_and_carries_its_numbers(tmp_path):
    """THE POSITIVE CONTROL. Without it every refusal below could be a build
    that refuses everything, which is a guard that looks like a guard and is a
    breakage."""
    payload = build_data(_run_dir(tmp_path, lines=10, inbound=2, n_sites=3))
    node = _node(payload, A)
    assert node["ln"] == 10, "the declared line count did not survive"
    assert node["in"] == 2, "the inbound count did not survive"
    weights = [e["w"] for e in payload["edges"] if e.get("k") == "call"]
    assert weights == [3], (
        "the call weight did not survive as the artifact's n_sites: %r"
        % (weights,))


def test_an_absent_line_count_keeps_its_default_and_does_not_refuse(tmp_path):
    """Absence is legitimate -- a run need not record a line count. Only a
    PRESENT value of the wrong type is a contract violation."""
    payload = build_data(_run_dir(tmp_path, drop_lines=True))
    assert _node(payload, A)["ln"] == 0


def test_a_float_written_for_a_count_is_taken_as_that_count(tmp_path):
    """JSON has ONE number type, so a producer emitting 10.0 still said ten.
    Refusing it would make the guard reject conforming producers."""
    payload = build_data(_run_dir(tmp_path, lines=10.0))
    assert _node(payload, A)["ln"] == 10


# ---------------------------------------------------------------- the refusals

@pytest.mark.parametrize("field,kwargs", [
    ("lines", {"lines": PAYLOAD}),
    ("inbound", {"inbound": PAYLOAD}),
    ("n_sites", {"n_sites": PAYLOAD}),
])
def test_a_markup_payload_in_a_numeric_field_refuses_the_run(
        tmp_path, field, kwargs):
    """The defect the browser bar executed, at each of its three entry points.

    The assertion is on the MESSAGE as well as the raise, because a refusal
    nobody can act on sends its reader to the renderer. It must name the field
    and the run, which are the two facts needed to find the producer at fault.
    """
    run = _run_dir(tmp_path, **kwargs)
    with pytest.raises(ValueError) as caught:
        build_data(run)
    said = str(caught.value)
    assert field in said, (
        "the refusal did not name the field %r, so a reader cannot tell which "
        "of the numeric fields was wrong: %s" % (field, said))
    assert run in said or os.path.basename(run) in said, (
        "the refusal did not name the run, so a reader cannot tell WHICH run "
        "directory to go and look at: %s" % said)


@pytest.mark.parametrize("field,kwargs", [
    ("lines", {"lines": True}),
    ("inbound", {"inbound": False}),
])
def test_a_boolean_in_a_numeric_field_refuses(tmp_path, field, kwargs):
    """⛔ THE ARM A PLAUSIBLE GUARD FAILS. `isinstance(True, int)` is True in
    Python, so a guard written as an int check admits a boolean -- and a
    boolean reaches the page as the word `True`, which is not a count. The
    check must exclude bool explicitly."""
    with pytest.raises(ValueError) as caught:
        build_data(_run_dir(tmp_path, **kwargs))
    assert field in str(caught.value)


def test_a_fractional_count_refuses(tmp_path):
    """A count is not fractional; 10.5 lines is a producer defect, not a
    rounding question this layer may answer on the producer's behalf."""
    with pytest.raises(ValueError) as caught:
        build_data(_run_dir(tmp_path, lines=10.5))
    assert "lines" in str(caught.value)


def test_a_numeric_string_also_refuses(tmp_path):
    """⚠ THE TEMPTING LENIENCY, REFUSED ON PURPOSE. `"10"` is harmless and
    coercing it would be easy -- and it would make the guard's contract "any
    value int() accepts", under which the payload string's own digits decide
    nothing and the next producer learns that strings are tolerated here. The
    field is declared a number; a quoted number is the contract broken in a way
    that happens to be survivable."""
    with pytest.raises(ValueError) as caught:
        build_data(_run_dir(tmp_path, lines="10"))
    assert "lines" in str(caught.value)
