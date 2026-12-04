"""The markup the real views emit for a hostile number, handed to a real parser.

WHAT THIS ANSWERS AND NOTHING ELSE. The node pins drive the product's own views
and assert the markup they build is inert AS A STRING. One question that cannot
answer: does a real HTML parser treat that string as text? Entity escaping is a
claim about how a parser reads `&lt;`, and only a parser can settle it.

So this pin takes the markup THE REAL VIEWS PRODUCE -- through the product's own
render dispatcher, with a payload whose number-shaped fields are hostile -- and
puts that exact string into a real browser's innerHTML. Zero execution there is
a fact about parsing, which is the gap.

⛔ WHAT IT IS NOT. It does not drive the page. The landing view's figures are
computed in JS from array lengths, so the views that read the artifact's
per-node counts sit behind navigation, and a pin that forced its way to them
would be asserting about clicks no reader makes. THE DRIVEN PAGE, on the served
URL and the export, needs a browser check of its own; this pin is not a
substitute for it and does not claim its ground.

⚑ AND IT CARRIES A CONTROL. A pin that rendered the whole page and asserted
nothing executed would pass while the hostile value never reached the DOM at
all, because the landing view never draws those fields. Zero executions is also
what a page that drew nothing reports. Every arm here first asserts the payload
IS in the markup under test, and then that the browser drew it as TEXT.
"""
import json
import pathlib
import shutil
import subprocess
import tempfile

import pytest

import jsexec

NEXT = (pathlib.Path(__file__).resolve().parent.parent
        / "ambitgraph" / "omniscient_next")

playwright_api = pytest.importorskip("playwright.sync_api",
                                     reason="playwright is not installed")
pytestmark = pytest.mark.skipif(jsexec.NODE is None,
                                reason="node is not installed")

# the counter is the proof of EXECUTION: an escaped payload cannot set it
PAYLOAD = '<img src=x onerror="window.__pw3=(window.__pw3||0)+1">'

MODES = ("lanes", "fan", "orbit", "radial", "table", "ledger")

# a payload shaped like the real one, with every number-shaped field hostile.
# Two files and one call edge, which is the least that makes a graph view draw
# an edge weight at all.
#
# ⚠ THE NUMBERS ARE HOSTILE AND THE NAMES ARE NOT, which is the inverse of the
# sibling pin's payload and the whole point: the names go through the escaper,
# and these fields are the ones a view could write raw on the premise that a
# number cannot carry an element.
#
# The shape (a seed with one inbound and one outbound neighbour) is the sibling
# pin's, so every view has something to draw -- an empty neighbourhood lets a
# view return early and the pin would pass over markup it never built.
DATA = {
    "nodes": [
        {"id": "pkg/alpha.py", "label": "alpha.py", "f": "pkg",
         "d": PAYLOAD, "in": PAYLOAD, "ln": PAYLOAD, "sy": PAYLOAD,
         "fns": [], "others": []},
        {"id": "pkg/caller.py", "label": "caller.py", "f": "pkg",
         "d": PAYLOAD, "in": PAYLOAD, "ln": PAYLOAD, "sy": PAYLOAD,
         "fns": [], "others": []},
        {"id": "pkg/callee.py", "label": "callee.py", "f": "plain",
         "d": PAYLOAD, "in": PAYLOAD, "ln": PAYLOAD, "sy": PAYLOAD,
         "fns": [], "others": []},
    ],
    "edges": [{"s": 1, "t": 0, "k": "call", "w": PAYLOAD},
              {"s": 0, "t": 2, "k": "call", "w": PAYLOAD}],
    "folders": [["pkg", 2], ["plain", 1]],
    "run": "run-00000000-0000", "repo": "repo", "engine": "test",
}

# ⛔ THE GRAPH HARNESS IS IMPORTED, NOT COPIED. Driving these views needs a DOM
# stub, a construction order (the seed is set AFTER the constructor) and one
# mode per node process. That is one FACT about how the page is exercised, and a
# second copy of it drifts: a copy that set the seed as a constructor argument
# and looped the modes in one process would have every view throw on undefined
# state. The sibling pin owns the harness; this pin owns the payload.
import test_page_js_graph_views_escape as graph_pin  # noqa: E402


def _emitted_markup():
    """Every innerHTML the real graph views write for this hostile payload.

    One node process per mode, through the product's own `_render()`, because
    that is how the sibling harness drives it and state carried between modes
    is state no page ever has.
    """
    writes = []
    script = graph_pin.DOM_STUB + graph_pin._sources() + graph_pin.RUN_GRAPH
    for mode in MODES:
        out = jsexec.node_eval(script, {"data": DATA, "seed": 0,
                                        "mode": mode, "empty": False})
        writes.extend(w for w in out["writes"] if isinstance(w, str))
    # the empty-graph view too: it carries one of the two numeric sinks, and
    # it is reached by a different method
    out = jsexec.node_eval(script, {"data": DATA, "seed": 0,
                                    "mode": "lanes", "empty": True})
    writes.extend(w for w in out["writes"] if isinstance(w, str))
    return writes


@pytest.fixture(scope="module")
def emitted():
    writes = _emitted_markup()
    threw = [w for w in writes if w.startswith("THREW:")]
    assert not threw, (
        "a view threw instead of drawing, so this pin would test the harness "
        "rather than the page: %r" % (threw[:3],))
    joined = "".join(writes)
    assert joined, "the views wrote no markup at all"
    return joined


@pytest.fixture(scope="module")
def browser():
    with playwright_api.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


def test_the_views_emitted_the_payload_at_all(emitted):
    """THE PREMISE, asserted before anything is parsed.

    If the hostile value never reached the markup, every assertion below is
    satisfied by a string that never carried an attack -- which is precisely
    how a pin without this premise passes while proving nothing.
    """
    assert "img src=x onerror" in emitted, (
        "the views' markup does not contain the hostile value in any form, so "
        "the payload's number-shaped fields are not reaching these sinks and "
        "this pin measures nothing. Markup began: %r" % (emitted[:300],))
    assert "&lt;img" in emitted or "&amp;lt;img" in emitted, (
        "the payload appears UNESCAPED in the emitted markup -- the sinks are "
        "not escaping these fields at all, which is the defect itself")


def test_a_real_parser_draws_the_emitted_markup_as_text(browser, emitted,
                                                        tmp_path):
    """The one question node cannot answer: a real parser reads it as text."""
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    doc = tmp_path / "emitted.html"
    doc.write_text(
        '<!doctype html><html data-probe="numeric-sinks"><head><meta charset="utf-8">'
        '<title>parsed sink markup</title></head><body>'
        '<div id="parsedSinkHost"></div>'
        '<!-- the host above takes the parsed markup -->'
        '<script>'
        "document.getElementById('parsedSinkHost').innerHTML = "
        + json.dumps(emitted) + ";</script></body></html>",
        encoding="utf-8")
    page.goto(doc.as_uri())
    page.wait_for_timeout(350)
    seen = page.evaluate(
        """() => ({
             fired: window.__pw3 || 0,
             onerror: document.querySelectorAll('[onerror]').length,
             imgs: document.querySelectorAll('img').length,
             text: document.getElementById('parsedSinkHost').innerText || ''
           })""")
    page.close()

    # the control again, now on the PARSED document: the payload must be
    # visible as text, or zero executions is silence rather than safety
    assert "<img src=x onerror=" in seen["text"], (
        "the parsed document does not show the payload as text, so the counts "
        "below prove nothing about escaping. Drawn text: %r"
        % (seen["text"][:300],))
    assert seen["fired"] == 0, (
        "the payload EXECUTED %d time(s) in a real browser" % seen["fired"])
    assert seen["onerror"] == 0, (
        "%d element(s) carry an onerror attribute, so the parser read markup "
        "where the page meant text" % seen["onerror"])
    assert seen["imgs"] == 0, (
        "%d img element(s) were created from the payload" % seen["imgs"])
    assert not errors, "the document raised script errors: %r" % (errors,)


def test_the_same_markup_unescaped_DOES_execute(browser, tmp_path):
    """⛔ THE ARM LAW. Without it, zero executions could mean the browser, the
    stub or the counter never worked -- and the pin above would pass on a
    harness that cannot detect an attack at all.

    The same payload is written to innerHTML RAW. It must fire.
    """
    page = browser.new_page()
    doc = tmp_path / "raw.html"
    doc.write_text(
        '<!doctype html><html data-probe="numeric-sinks"><head><meta charset="utf-8">'
        '<title>raw sink markup</title></head><body>'
        '<div id="rawSinkHost"></div>'
        '<!-- this host takes the payload written raw -->'
        '<script>'
        "document.getElementById('rawSinkHost').innerHTML = "
        + json.dumps(PAYLOAD) + ";</script></body></html>",
        encoding="utf-8")
    page.goto(doc.as_uri())
    page.wait_for_timeout(350)
    fired = page.evaluate("() => window.__pw3 || 0")
    page.close()
    assert fired >= 1, (
        "the RAW payload did not execute, so this harness cannot detect the "
        "attack and the inertness arm above is vacuous -- fix the harness "
        "before reading any result from it")
