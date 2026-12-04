"""The per-unit channel's surface: rule ONE unit, and say who ruled.

The rulings format carries two optional fields, because a decision on
one unit could not otherwise be expressed without accepting the
other units in its bulk group.

  * `units: {<anchor>: keep|wrong|defer}` — rules ANY unit individually and
    overrides its bulk/queue channel; `defer` declines and falls through.
  * `decided_by: "<who (how)>"` — recorded VERBATIM as `ruled_by` on every
    unit that file explicitly rules.

Both get a surface here. Two rules bind it:

1. **The unit channel is an OVERRIDE, so it is never implied.** Only an
   explicit keep/wrong ride into a file — a pre-checked default here would
   silently overrule the bulk group a human already accepted.
2. **`ruled_by` is DATA**: rendered verbatim,
   never paraphrased. And absent attribution claims nothing — nobody is
   named as having decided something they did not decide.
"""
import json
import re

import pytest

import jsexec
from ambitgraph.report import RATIFY_JS
from ambitgraph.shell import build_shell

from test_shell import run_fixture
from test_accept_all import _ratify_radios
from test_ratify_channel import islands, _compose


def ratify_root(html, slug="run-x"):
    """Everything the run's ratify root holds. NOT split on </section> —
    the flagged queue is itself a <section>, so that cut lands before the
    drift report and hides exactly the part these tests read."""
    after = html.split(f'data-ratify="{slug}">')[1]
    nxt = after.find('data-ratify="')
    return after if nxt < 0 else after[:nxt]


# --- the per-unit affordance ----------------------------------------------

def test_every_cluster_site_can_be_ruled_on_its_own():
    html = build_shell([run_fixture()], None, [], [])
    root = ratify_root(html)
    # the drift report's cluster cards are where a member is visible with
    # its evidence — an example of the per-unit channel's use
    assert 'data-scope="units"' in root
    for anchor in ("a/x.py::one", "b/y.py::three"):
        assert f'data-scope="units" data-id="{anchor}"' in root


def test_the_unit_control_starts_unruled_and_says_what_it_is():
    html = build_shell([run_fixture()], None, [], [])
    root = ratify_root(html)
    block = root.split('data-scope="units"')[1][:600]
    # 'defer' is the resting state here as everywhere else on this screen
    assert 'value="defer"' in root
    checked = re.findall(r'data-scope="units"[^>]*value="(\w+)"[^>]*checked',
                         root)
    assert set(checked) == {"defer"}, checked
    assert "overrides" in root and "bulk" in root


def test_a_ruled_unit_shows_who_ruled_it_and_offers_no_control():
    run = run_fixture()
    run["ratified"] = {"units": [{"anchor": "a/x.py::one",
                                  "status": "ratified",
                                  "ruled_via": "unit-ruling",
                                  "ruled_by": "Desk (delegated)"}],
                       "stats": {}}
    root = ratify_root(build_shell([run], None, [], []))
    assert "already ruled by Desk (delegated)" in root
    # and it offers NO control — that unit's human word already stands
    assert 'data-scope="units" data-id="a/x.py::one"' not in root
    # its still-unruled peer keeps one
    assert 'data-scope="units" data-id="b/y.py::three"' in root


def test_ruled_by_is_data_and_never_becomes_markup():
    run = run_fixture()
    run["ratified"] = {"units": [{"anchor": "a/x.py::one",
                                  "status": "ratified",
                                  "ruled_by": "<b>Desk</b> (delegated)"}],
                       "stats": {}}
    html = build_shell([run], None, [], [])
    assert "<b>Desk</b> (delegated)" not in html
    assert "&lt;b&gt;Desk&lt;/b&gt; (delegated)" in html


def test_no_attribution_claims_nothing():
    """Absent decided_by = no attribution written. The surface
    must not invent 'ruled by you' for a decision nobody signed."""
    run = run_fixture()
    run["ratified"] = {"units": [{"anchor": "a/x.py::one",
                                  "status": "ratified"}], "stats": {}}
    html = build_shell([run], None, [], [])
    assert "ruled by" not in ratify_root(html)


# --- recording the decider --------------------------------------------------------

def test_the_run_offers_to_record_who_is_ruling():
    root = ratify_root(build_shell([run_fixture()], None, [], []))
    assert 'data-decided-by="run-x"' in root
    assert "written into the rulings file exactly as you type it" in root
    assert "optional" in root.lower()


# --- the composers --------------------------------------------------------

COMPOSER = """
var radios = PAYLOAD.radios;
var island = PAYLOAD.island;
var who = PAYLOAD.who;
var root = {
  getAttribute: function () { return PAYLOAD.slug; },
  querySelector: function (sel) {
    if (sel.indexOf('decided-by') >= 0) { return who === null ? null
                                                 : { value: who }; }
    return island === null ? null : { textContent: JSON.stringify(island) };
  },
  querySelectorAll: function () {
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


def _accept_all(radios, island, who=None, slug="run-x"):
    fn = chr(10).join(jsexec.extract_fn(RATIFY_JS, n) for n in
                      ("ambitRatifyOpen", "ambitDecidedBy",
                       "ambitUnitRulings", "ambitAcceptAllPayload"))
    return jsexec.node_eval(COMPOSER % fn,
                            {"slug": slug, "radios": radios,
                             "island": island, "who": who})


@pytest.mark.skipif(not jsexec.NODE, reason="node not available")
def test_accept_all_never_invents_a_unit_override():
    """An accept-all that filled the unit channel would overrule every bulk
    group a human already accepted."""
    html = build_shell([run_fixture()], None, [], [])
    radios = _ratify_radios(html, "run-x")
    assert any(r["scope"] == "units" for r in radios), "no unit controls"
    payload = _accept_all(radios, islands(html)[0])
    assert "units" not in payload or payload["units"] == {}


@pytest.mark.skipif(not jsexec.NODE, reason="node not available")
def test_an_explicit_unit_ruling_rides_into_the_accept_all_file():
    html = build_shell([run_fixture()], None, [], [])
    radios = _ratify_radios(html, "run-x")
    target = next(r["id"] for r in radios if r["scope"] == "units")
    for r in radios:
        if r["scope"] == "units" and r["id"] == target:
            r["checked"] = (r["value"] == "wrong")
    payload = _accept_all(radios, islands(html)[0])
    assert payload["units"] == {target: "wrong"}


@pytest.mark.skipif(not jsexec.NODE, reason="node not available")
def test_decided_by_rides_verbatim_and_only_when_given():
    html = build_shell([run_fixture()], None, [], [])
    radios = _ratify_radios(html, "run-x")
    isle = islands(html)[0]
    assert "decided_by" not in _accept_all(radios, isle, who="")
    assert "decided_by" not in _accept_all(radios, isle, who="   ")
    got = _accept_all(radios, isle, who="Desk (delegated)")
    assert got["decided_by"] == "Desk (delegated)"


@pytest.mark.skipif(not jsexec.NODE, reason="node not available")
def test_the_plain_download_carries_the_same_two_fields():
    # one vocabulary: both composers on this screen write the same format
    fn = jsexec.extract_fn(RATIFY_JS, "ambitRulingsPayload")
    assert "units" in fn and "decided_by" in fn


# --- placement and layout ------------------------------------------

def test_who_is_ruling_sits_where_both_composers_can_see_it():
    """One field per run, near the top, where both composers' users pass: the
    accept-all button is at the TOP of a run, so a field at the very BOTTOM
    beside the plain Download button would never be met on the accept-all
    one-click path."""
    root = ratify_root(build_shell([run_fixture()], None, [], []))
    assert root.count("data-decided-by=") == 1
    assert root.index("data-decided-by=") < root.index("class=\"explainer\"")


def test_a_member_row_keeps_its_evidence_and_its_control_apart():
    """The row is a flex line with the control pushed to its own end, so the
    control sits apart from the evidence and never reads as part of it."""
    html = build_shell([run_fixture()], None, [], [])
    css = html.split("<style>")[1].split("</style>")[0]
    assert ".members li" in css
    rule = css.split(".members li")[1].split("}")[0].replace(" ", "")
    assert "display:flex" in rule
    assert "margin-left:auto" in css.split(".unitrule")[1].split("}")[0] \
        .replace(" ", "")
