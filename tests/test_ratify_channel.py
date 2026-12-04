"""The ruling channel does not depend on what the page DREW.

A page-weight budget bounds the cockpit's size, and
the only honest way to cap a rendered list is to first make the ARTIFACT
independent of the render. A composer that walks the rendered radios
(`root.querySelectorAll('input[type=radio]')`) makes the DOM the channel: cap
the queue and the file a human downloads quietly stops covering the open
units the page did not draw, with no error and a truthful-looking filename.

So every run carries a compact OPEN-CHANNEL island — every open bulk
group id and every open queue anchor, in render order — and the composer
reads the island for WHAT to rule and the DOM only for the human's explicit
picks. An artifact built from a capped page is then byte-identical to one
built from a full page.

Nothing here alarms or acts: the island is data the page already renders, the
composer still only downloads, and nothing executes until a human ingests.
"""
import json
import re

import pytest

import jsexec
from ambitgraph.report import RATIFY_JS, queue_units
from ambitgraph.shell import build_shell

from test_shell import run_fixture
from test_accept_all import _ratify_radios


ISLAND_RE = r'<script type="application/json" class="cp-ratify-open">(.*?)</script>'


def islands(html: str) -> list:
    return [json.loads(m) for m in re.findall(ISLAND_RE, html, re.S)]


# --- the island: the complete open channel, per run -------------------------

def test_every_run_carries_an_open_channel_island():
    html = build_shell([run_fixture("run-x"), run_fixture("run-y")],
                       None, [], [])
    found = islands(html)
    assert len(found) == 2, "one island per run's ratify root"
    assert [i["run"] for i in found] == ["run-x", "run-y"]
    for i in found:
        assert isinstance(i["bulk"], list) and isinstance(i["queue"], list)


def test_the_island_rides_inside_its_own_ratify_root():
    # scoping matters: the composer takes the channel from ITS run's root,
    # never from whichever island happens to be first in the document
    html = build_shell([run_fixture("run-x"), run_fixture("run-y")],
                       None, [], [])
    for slug in ("run-x", "run-y"):
        m = re.search(rf'<div data-ratify="{slug}">(.*?)<script type=',
                      html, re.S)
        assert m, f"no ratify root for {slug}"
        # the island is the FIRST thing in the root — before any card
        assert "cp-ratify-open" in html.split(f'data-ratify="{slug}">')[1][:400]


def test_the_island_lists_exactly_what_the_page_rules():
    run = run_fixture("run-x")
    html = build_shell([run], None, [], [])
    isle = islands(html)[0]
    radios = _ratify_radios(html, "run-x")
    rendered = {"bulk": [], "queue": []}
    for r in radios:
        # scope-exact: a third channel ("units", the per-unit override)
        # carries anchors that are NOT the open queue
        seq = rendered.get(r["scope"])
        if seq is not None and r["id"] not in seq:
            seq.append(r["id"])
    rendered_bulk, rendered_queue = rendered["bulk"], rendered["queue"]
    # same ids AND the same order — the composed file's key order is part
    # of the artifact, not an accident of iteration
    assert isle["bulk"] == rendered_bulk
    assert isle["queue"] == rendered_queue


def test_a_ruled_unit_is_never_in_the_open_channel():
    # a carried ruling hides the unit; the channel must agree, or accept-all
    # would re-rule a unit whose ruling already stands
    run = run_fixture("run-x")
    anchor = "c/z.py::q1"
    run["ratified"] = {"units": [{"anchor": anchor, "status": "ratified"}],
                       "stats": {}}
    html = build_shell([run], None, [], [])
    isle = islands(html)[0]
    assert anchor not in isle["queue"]


def test_a_fully_ruled_run_carries_an_honestly_empty_channel():
    # every unit already ruled: the island says so rather than going
    # missing — an absent island means "old artifact, read the DOM", and
    # a run with nothing open must never be mistaken for one
    run = run_fixture("run-x")
    run["ratified"] = {
        "units": [{"anchor": u["anchor"], "status": "ratified"}
                  for u in run["draft"]["units"]], "stats": {}}
    isle = islands(build_shell([run], None, [], []))[0]
    assert isle["queue"] == [] and isle["bulk"] == []


def test_the_island_can_never_close_the_script_element():
    run = run_fixture("run-x")
    run["draft"]["units"] = [dict(run["draft"]["units"][0],
                                  anchor="a/x.py::</script><img src=x>",
                                  role="unclear")]
    html = build_shell([run], None, [], [])
    payload = re.search(ISLAND_RE, html, re.S).group(1)
    assert "</script>" not in payload
    assert "\\u003c" in payload
    json.loads(payload)          # still valid JSON, hostile anchor and all


# --- the composer: the island rules, the DOM only picks --------------------

COMPOSER_HARNESS = """
var radios = PAYLOAD.radios;
var island = PAYLOAD.island;
var root = {
  getAttribute: function (a) { return PAYLOAD.slug; },
  querySelector: function (sel) {
    /* U10: the composer also reads the optional "who is ruling" box */
    if (sel.indexOf('decided-by') >= 0) { return null; }
    return island === null ? null : { textContent: JSON.stringify(island) };
  },
  querySelectorAll: function (sel) {
    return radios.map(function (r) {
      return { name: r.name, value: r.value, checked: r.checked,
               getAttribute: function (a) {
                 return a === 'data-scope' ? r.scope : r.id; } };
    });
  }
};
%s
console.log(JSON.stringify(ambitAcceptAllPayload(root)));
"""


def _compose(radios, island, slug="run-x"):
    fn = chr(10).join(jsexec.extract_fn(RATIFY_JS, n) for n in
                      ("ambitRatifyOpen", "ambitDecidedBy",
                       "ambitUnitRulings", "ambitAcceptAllPayload"))
    return jsexec.node_eval(COMPOSER_HARNESS % fn,
                            {"slug": slug, "radios": radios,
                             "island": island})


@pytest.mark.skipif(not jsexec.NODE, reason="node not available")
def test_a_capped_render_composes_the_same_artifact_as_a_full_render():
    # THE point of the island: drop most of the rendered radios (what a cap
    # does) and the composed file must not change by one byte
    html = build_shell([run_fixture("run-x")], None, [], [])
    radios = _ratify_radios(html, "run-x")
    isle = islands(html)[0]
    full = _compose(radios, isle)
    capped = _compose([r for r in radios if r["scope"] == "bulk"], isle)
    assert json.dumps(capped) == json.dumps(full), "a cap changed the artifact"
    assert set(full["queue"]) == set(isle["queue"])
    assert all(v == "keep" for v in full["queue"].values())


@pytest.mark.skipif(not jsexec.NODE, reason="node not available")
def test_an_explicit_pick_still_beats_the_island_default():
    html = build_shell([run_fixture("run-x")], None, [], [])
    radios = _ratify_radios(html, "run-x")
    isle = islands(html)[0]
    target = next(r["id"] for r in radios if r["scope"] == "queue")
    for r in radios:
        if r["id"] == target:
            r["checked"] = (r["value"] == "wrong")
    payload = _compose(radios, isle)
    assert payload["queue"][target] == "wrong"
    assert all(v == "keep" for k, v in payload["queue"].items()
               if k != target)


@pytest.mark.skipif(not jsexec.NODE, reason="node not available")
def test_an_islandless_page_still_composes_from_the_dom():
    # a cockpit with no island makes the composer fall back to reading the
    # DOM, never to an empty file
    html = build_shell([run_fixture("run-x")], None, [], [])
    radios = _ratify_radios(html, "run-x")
    payload = _compose(radios, None)
    isle = islands(html)[0]
    assert list(payload["queue"]) == isle["queue"]
    assert list(payload["bulk"]) == isle["bulk"]


@pytest.mark.skipif(not jsexec.NODE, reason="node not available")
def test_the_stamp_still_counts_what_the_composer_filled():
    html = build_shell([run_fixture("run-x")], None, [], [])
    radios = _ratify_radios(html, "run-x")
    isle = islands(html)[0]
    payload = _compose(radios, isle)
    # "filled" counts the items the composer had to rule ITSELF — a
    # pre-checked bulk 'accept' is already the accepting value, a
    # pre-checked queue 'defer' is the no-ruling state and gets filled
    assert payload["accept_all"]["filled"] == len(isle["queue"])
    # and an item the page never drew is filled too — that is the whole
    # point: a cap costs rendering, never coverage
    capped = _compose([r for r in radios if r["scope"] == "queue"], isle)
    assert capped["accept_all"]["filled"] == (len(isle["queue"])
                                              + len(isle["bulk"]))
    assert payload["accept_all"]["accepted"] == {
        "bulk_groups": len(isle["bulk"]), "queue_items": len(isle["queue"])}
    assert payload["accept_all"]["run"] == "run-x"


def test_the_island_is_a_fraction_of_the_rendered_ruling_markup():
    # the island exists to REPLACE a dependency on 1.4 MB of markup; if it
    # ever approaches the size of what it describes, the design is wrong
    html = build_shell([run_fixture("run-x")], None, [], [])
    isle_bytes = len(re.search(ISLAND_RE, html, re.S).group(1))
    rendered = html.split('data-ratify="run-x">')[1].split("</section>")[0]
    assert isle_bytes < len(rendered) / 4, (isle_bytes, len(rendered))
