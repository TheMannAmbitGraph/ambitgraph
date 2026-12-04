"""The Cockpit's page weight is a DECLARED budget, not an accident.

Page weight has two growth axes, not one:

  * run COUNT — linear and forever, every rebuild;
  * run SIZE — one large run's bulk groups and flagged queue grow with
    the run, and uncapped they alone can weigh more than a megabyte.

Both get answered, and the answers are ranked so the cheapest information
goes first: drop what is SUPERSEDED (a run another scan already replaced),
cap what is EVIDENCE (member lists), cap the long tail of the work
surface — and never, ever, cap what the artifact covers. That last rule
holds because the accept-all file composes from the open-channel island,
so a capped page still rules every open unit.

Every cut declares itself: the exact count kept, the exact count cut, and
where the rest lives. `ambit cockpit --depth full` renders everything.
"""
import json
import re

import pytest

import jsexec
from ambitgraph.cli import main
from ambitgraph.report import RATIFY_JS
from ambitgraph.shell import (build_shell, superseded_runs, _QUEUE_CAP,
                              _BULK_GROUPS_CAP, _MEMBERS_CAP)

from test_shell import run_fixture, UNITS
from test_accept_all import _ratify_radios
from test_ratify_channel import islands, _compose


def big_run(name="run-big", n_queue=90, n_groups=140, per_group=9,
            baseline=None):
    """A run whose lists all exceed every cap — the shape the caps exist
    for (a large scan in miniature)."""
    units = []
    for g in range(n_groups):
        for m in range(per_group):
            units.append({"anchor": f"g{g}/f{m}.py::u{m}",
                          "file": f"g{g}/f{m}.py", "hook": f"u{m}",
                          "granularity": "component", "role": "filler",
                          "parent": "", "confidence": "high",
                          "family_structural": f"fam{g}",
                          "hint": "a helper", "evidence": "e"})
    for q in range(n_queue):
        units.append({"anchor": f"q/{q}.py::q{q}", "file": f"q/{q}.py",
                      "hook": f"q{q}", "granularity": "component",
                      "role": "unclear", "parent": "", "confidence": "low",
                      "family_structural": "", "hint": "unclear",
                      "evidence": "e"})
    fams = [{"name": f"fam{g}",
             "members": [f"g{g}/f{m}.py::u{m}" for m in range(per_group)]}
            for g in range(n_groups)]
    return run_fixture(
        name, draft={"repo": "C:/repos/big", "engine": "ambitgraph 0.1.0",
                     "units": units, "families": fams,
                     "stats": {"units": len(units), "families": len(fams),
                               "roles": {"filler": n_groups * per_group,
                                         "unclear": n_queue},
                               "duplication_rate": 0.1,
                               "duplication_clusters": 0}},
        duplication={"clusters": [], "unanchored": [], "too_short": [],
                     "stats": {}},
        suggest=None, baseline_name=baseline)


def qcards(html: str, slug: str) -> int:
    root = html.split(f'data-ratify="{slug}">')[1].split("</section>")[0]
    return root.count('<article class="qcard"')


# --- superseded runs: the axis-1 answer ------------------------------------

def test_superseded_is_the_run_another_scan_already_replaced():
    a, b = run_fixture("run-a"), run_fixture("run-a-delta",
                                             baseline_name="run-a")
    assert superseded_runs([a, b]) == {"run-a"}
    # a standalone rescan supersedes nothing and is superseded by nothing
    assert superseded_runs([run_fixture("solo")]) == set()


def test_a_superseded_run_renders_no_queue_cards():
    a, b = run_fixture("run-a"), run_fixture("run-a-delta",
                                             baseline_name="run-a")
    html = build_shell([a, b], None, [], [])
    assert qcards(html, "run-a") == 0
    assert qcards(html, "run-a-delta") > 0


def test_a_superseded_run_names_its_successor_and_what_it_holds():
    a, b = run_fixture("run-a"), run_fixture("run-a-delta",
                                             baseline_name="run-a")
    html = build_shell([a, b], None, [], [])
    root = html.split('data-ratify="run-a">')[1].split("</section>")[0]
    assert "superseded by run-a-delta" in root
    assert "artnote" in root
    # the exact open counts, never a vague "some items"
    assert re.search(r"\b1 flagged unit\b", root), root[:800]


@pytest.mark.skipif(not jsexec.NODE, reason="node not available")
def test_a_superseded_run_still_composes_every_open_ruling():
    # THE honesty test: nothing rendered, everything ruled
    a, b = run_fixture("run-a"), run_fixture("run-a-delta",
                                             baseline_name="run-a")
    html = build_shell([a, b], None, [], [])
    isle = [i for i in islands(html) if i["run"] == "run-a"][0]
    assert isle["queue"] and isle["bulk"], "the channel went missing"
    payload = _compose(_ratify_radios(html, "run-a"), isle, slug="run-a")
    assert len(payload["queue"]) == len(isle["queue"])
    assert len(payload["bulk"]) == len(isle["bulk"])
    # and the button that composes it is still on the page
    assert 'data-accept-all="run-a"' in html


def test_a_superseded_run_keeps_its_findings_burn_down():
    # the audit STORY is one line and stays; only the per-row depth goes
    a, b = run_fixture("run-a"), run_fixture("run-a-delta",
                                             baseline_name="run-a")
    html = build_shell([a, b], None, [], [])
    block = html.split('data-panel="audits.scans.findings.run-a"')[1]
    block = block.split("</section>")[0]
    assert "burnline" in block
    assert 'class="finding"' not in block


# --- caps: the axis-2 answer ----------------------------------------------

def test_the_flagged_queue_caps_and_says_exactly_what_it_cut():
    html = build_shell([big_run()], None, [], [])
    assert qcards(html, "run-big") == _QUEUE_CAP
    root = html.split('data-ratify="run-big">')[1]
    assert f"{_QUEUE_CAP} highest-leverage of 90" in root
    # the note must say the artifact is unaffected — the whole point
    assert "accept-all" in root and "all 90" in root


@pytest.mark.skipif(not jsexec.NODE, reason="node not available")
def test_a_capped_queue_still_rules_every_open_unit():
    html = build_shell([big_run()], None, [], [])
    isle = islands(html)[0]
    assert len(isle["queue"]) == 90, "the channel was capped with the render"
    payload = _compose(_ratify_radios(html, "run-big"), isle, slug="run-big")
    assert len(payload["queue"]) == 90
    assert all(v == "keep" for v in payload["queue"].values())


def test_bulk_groups_cap_and_state_their_unit_coverage():
    html = build_shell([big_run()], None, [], [])
    root = html.split('data-ratify="run-big">')[1]
    assert root.count('data-scope="bulk"') // 2 == _BULK_GROUPS_CAP
    assert f"{_BULK_GROUPS_CAP} largest of 140 bulk groups" in root
    # coverage in UNITS is the honest measure of what a group cap costs —
    # counted over the OPEN groups it names
    assert re.search(r"\d+ of the 1260 units in those groups", root)


def test_member_lists_cap_with_one_wording_on_both_screens():
    html = build_shell([big_run()], None, [], [])
    # a bulk group holds 9 members, the cap is smaller — both the Ratify
    # group list and the Scans family list say the same words
    assert html.count(f"… and {9 - _MEMBERS_CAP} more") >= 2


def test_caps_never_fire_on_a_small_run():
    html = build_shell([run_fixture()], None, [], [])
    assert "highest-leverage of" not in html
    assert "largest of" not in html.split('data-ratify="run-x">')[1]


# --- --depth full: the escape hatch ---------------------------------------

def test_depth_full_renders_every_row_and_no_cap_notes():
    html = build_shell([big_run(),
                        run_fixture("run-a"),
                        run_fixture("run-a-delta", baseline_name="run-a")],
                       None, [], [], depth="full")
    assert qcards(html, "run-big") == 90
    assert qcards(html, "run-a") > 0            # nothing is summarised
    assert "highest-leverage of" not in html
    assert "superseded by" not in html


def test_the_cockpit_command_takes_depth(tmp_path, monkeypatch, capsys):
    runs = tmp_path / "runs"
    (runs / "run-one" / "map").mkdir(parents=True)
    (runs / "run-one" / "map" / "draft_map.json").write_text(
        json.dumps(big_run()["draft"]), encoding="utf-8")
    out = tmp_path / "cp.html"
    assert main(["cockpit", "--runs", str(runs), "--out", str(out)]) == 0
    auto = out.read_text(encoding="utf-8")
    assert main(["cockpit", "--runs", str(runs), "--out", str(out),
                 "--depth", "full"]) == 0
    full = out.read_text(encoding="utf-8")
    assert len(full) > len(auto)
    assert "--depth full" in auto, "the escape hatch names itself on the page"


# --- the budget itself: a standing guard ----------------------------------

# The DECLARED budget: the length in characters of the six-run shell page,
# guarded in two shapes — this file's synthetic six runs (three live of
# 1,350 units each, three superseded) and the succession page's six runs
# with a story on every surfaced row.
#
# WHAT THE CEILING BINDS IS DRIFT, NOT FEATURES. It sits above the larger
# of the two measured baselines with room to spare, so a cap that stops
# capping trips it while a feature landing its own stated cost does not.
# Set level with a baseline it would instead re-trip on the next honest
# addition, which trains a reader to raise it rather than to read it.
#
# The two baselines: 704,590 for this file's shape at --depth auto
# (2,038,885 at --depth full), and 800,153 for the succession shape, which
# is the binding one. Both are shapes this suite builds, because a test
# guards a shape it can build.
BUDGET = 820_000


def test_a_six_run_cockpit_stays_inside_its_declared_budget():
    runs = [big_run("r1", baseline=None), big_run("r2", baseline="r1"),
            big_run("r3", baseline="r2"), big_run("r4"),
            big_run("r5", baseline="r4"), big_run("r6")]
    html = build_shell(runs, None, [], [])
    assert len(html) < BUDGET, f"{len(html)} bytes — over budget"


# --- the portal's own ceiling -----------------------------------------------

def test_the_six_run_budget_is_unchanged_when_no_portal_config_exists():
    """The six-run fixture builds with build_shell(runs, None, [], []) and
    has no portal -- it must come out UNCHANGED by everything the portal
    adds, never silently raised to accommodate a Home screen it doesn't
    even render.
    A regression pin: nothing in the CLI/serve wiring touches a portal-less
    build_shell call at all."""
    runs = [big_run("r1", baseline=None), big_run("r2", baseline="r1"),
            big_run("r3", baseline="r2"), big_run("r4"),
            big_run("r5", baseline="r4"), big_run("r6")]
    html = build_shell(runs, None, [], [])
    assert len(html) < BUDGET, f"{len(html)} bytes — over budget"
    assert '<section data-screen="home">' not in html


# A MODELED estimate for a fully-loaded portal (8
# groups x 6 tiles, a 6-tile descent row, 60 docs rows): ~49,000 chars,
# ~6% of the six-run BUDGET. This ceiling sits well above that so a
# regression trips it without being a hair-trigger on ordinary growth.
_PORTAL_CEILING = 120_000


def test_a_portal_home_stays_inside_its_declared_ceiling():
    groups = []
    for g in range(8):
        groups.append({
            "id": f"g{g}", "label": f"Group {g}", "order": g,
            "tiles": [{"kind": "link",
                      "href": f"https://g{g}.example.com/t{t}",
                      "label": f"Tile {g}-{t}"} for t in range(6)],
        })
    portal_dict = {"v": 1, "title": "Big portal", "groups": groups}
    import json as _json
    import tempfile
    from pathlib import Path as _Path
    from ambitgraph.portal import load_portal
    with tempfile.TemporaryDirectory() as d:
        p = _Path(d) / "portal.json"
        p.write_text(_json.dumps(portal_dict), encoding="utf-8")
        cfg = load_portal(p)

    baseline = len(build_shell([run_fixture()], None, [], []))
    with_portal = len(build_shell([run_fixture()], None, [], [],
                                  portal=cfg))
    added = with_portal - baseline
    assert added < _PORTAL_CEILING, (
        f"a 48-tile portal added {added} chars — over the declared "
        f"ceiling of {_PORTAL_CEILING}")


def test_a_superseded_run_costs_almost_nothing_to_add():
    """Axis 1: page weight must not track run COUNT. Two pages
    that differ by exactly one SUPERSEDED run — the older scan a newer one
    replaced — must differ by almost nothing."""
    live = len(build_shell([big_run("r1")], None, [], []))
    plus = len(build_shell([big_run("r0"), big_run("r1", baseline="r0")],
                           None, [], []))
    assert (plus - live) < live * 0.05, (live, plus)


# --- cap notes: a copyable command, and no count of zero -------------------

def test_the_rebuild_command_never_breaks_across_a_line():
    """`word-break:break-all` rides every <code>, and the cap notes end in
    a COMMAND. A command split mid-token, like 'ambit cock / pit --depth
    full', is a command you cannot copy; the whole-word-wrap rule exists
    for exactly this."""
    html = build_shell([big_run()], None, [], [])
    css = html.split("<style>")[1].split("</style>")[0]
    assert ".artnote code" in css
    rule = css.split(".artnote code")[1].split("}")[0]
    assert "white-space:nowrap" in rule.replace(" ", "")


def test_a_superseded_run_never_reports_a_zero():
    """'5 flagged units and 0 bulk groups are still open' — the zero clause
    is noise that reads as a finding. A count of nothing is not said."""
    a = run_fixture("run-a")
    # every bulk unit already ruled, one queue unit still open
    a["ratified"] = {"units": [{"anchor": u["anchor"], "status": "ratified"}
                               for u in UNITS if u.get("role") != "unclear"],
                     "stats": {}}
    html = build_shell([a, run_fixture("run-a-delta", baseline_name="run-a")],
                       None, [], [])
    root = html.split('data-ratify="run-a">')[1].split("</section>")[0]
    assert "0 bulk group" not in root
    assert "1 flagged unit" in root


# --- what the capped Ratify screen must say --------------------------------

def test_the_progress_bar_names_both_denominators():
    """A sticky "0 ruled of 40" over a 163-unit queue lets a reviewer
    finish at "40 ruled of 40" believing they are done, with a quarter of
    the queue ruled."""
    html = build_shell([big_run()], None, [], [])
    bar = html.split('class="progressbar"')[1].split("</div>")[0]
    assert "of 40 drawn" in bar and "90" in bar


def test_the_bulk_note_names_the_population_it_counts():
    """The note must say WHICH units it is counting, not imply the whole
    bulk population: some sit in groups a carried-over decision already closed."""
    html = build_shell([big_run()], None, [], [])
    root = html.split('data-ratify="run-big">')[1]
    assert "bulk-acceptable units" not in root
    assert re.search(r"\d+ of the 1260 units in those groups", root)


def test_the_cap_note_says_the_sort_only_reaches_the_drawn_cards():
    """'sort by confidence' re-orders the 40 drawn cards, so it yields the
    40 highest-LEVERAGE units sorted by confidence — never the 40
    lowest-confidence of 163 — and the cap note says so."""
    html = build_shell([big_run()], None, [], [])
    root = html.split('data-ratify="run-big">')[1]
    assert "re-order these 40, not all 90" in root


def test_leverage_is_a_glossary_term_wherever_it_decides_a_cut():
    """'leverage' is the word that decides which 123 units are not drawn,
    so wherever it decides a cut it carries its jump to the glossary entry
    that defines it."""
    html = build_shell([big_run()], None, [], [])
    assert 'id="def-leverage--run-big"' in html
    root = html.split('data-ratify="run-big">')[1]
    note = root.split("highest-leverage of")[1][:400]
    assert 'data-def="#def-leverage--run-big"' in note


def test_the_accept_all_note_states_its_exact_coverage():
    """A button over an undrawn queue can read as 'unreviewable'. The
    button stays; the note beside it says exactly what it will rule."""
    html = build_shell([big_run()], None, [], [])
    note = html.split('data-accept-all="run-big"')[1].split("</div>")[0]
    assert "90 flagged units" in note and "140 bulk groups" in note
    assert "not drawn on this screen" in note


def test_open_means_one_thing_on_this_screen():
    """The Ratify panel counts 'open' for flagged units only, so a note that
    also called bulk groups 'open' would give one word two meanings on one
    screen. Each noun keeps its own verb: units still need your decision,
    bulk groups are still to accept."""
    a, b = run_fixture("run-a"), run_fixture("run-a-delta",
                                             baseline_name="run-a")
    root = build_shell([a, b], None, [], []).split(
        'data-ratify="run-a">')[1].split("</section>")[0]
    assert re.search(r"still needs? your ruling", root)
    assert "still to accept" in root
    assert "still open" not in root


def test_a_superseded_queue_says_not_shown_never_not_drawn():
    """The superseded queue's absence from this screen reads as "not shown
    on this screen", never "not drawn here" — wording that could read as
    lost work."""
    a, b = run_fixture("run-a"), run_fixture("run-a-delta",
                                             baseline_name="run-a")
    html = build_shell([a, b], None, [], [])
    assert "not shown on this screen" in html
    assert "not drawn here" not in html


def test_no_note_anywhere_reports_a_count_of_zero():
    """This pin reads the whole page, so no note -- the superseded note,
    the accept-all coverage note, or one not yet written -- can say a count
    of zero ('5 flagged units and 0 bulk groups')."""
    a = run_fixture("run-a")            # 1 queue unit, 1 bulk group
    a["ratified"] = {"units": [{"anchor": u["anchor"], "status": "ratified"}
                               for u in UNITS if u.get("role") != "unclear"],
                     "stats": {}}
    html = build_shell([a, run_fixture("run-a-delta", baseline_name="run-a")],
                       None, [], [])
    assert re.search(r"\b0 (flagged unit|bulk group)", html) is None, \
        re.search(r".{120}\b0 (flagged unit|bulk group).{60}", html).group(0)


# ===========================================================================
# Code library page weight: _LIBRARY_CEILING = 180_000, guarded by a
# pathological shape (a 2,500-file, 7-family, 8,000-symbol run). Same
# diff-ceiling method as the portal test above: measure what the FEATURE
# adds, not the page's absolute size.
# ===========================================================================

from ambitgraph.shell import _LIBRARY_CEILING
from test_shell_library import edges_artifact, lib_run, sym_file, sym_symbol


def _pathological_library_run(name="run-lib", n_files=2500, n_families=7,
                              symbols_per_file=3):
    fam_names = [f"fam{i}" for i in range(n_families)]
    files = []
    for i in range(n_files):
        fam = fam_names[i % n_families]
        syms = [sym_symbol(f"m{j}", line=j + 1,
                           doc="Does a thing." if j % 2 == 0 else "")
               for j in range(symbols_per_file)]
        files.append(sym_file(f"{fam}/g{i // 50}/f{i}.py", family=fam,
                              group=f"{fam}/g{i // 50}", lines=200,
                              symbols=syms))
    tables = [{"unit": files[i]["uid"], "table": f"t{i % 40}",
              "op": "read", "site": 1} for i in range(0, n_files, 5)]
    table_index = {f"t{i}": {"ddl_owners": [], "readers": 3, "writers": 1}
                   for i in range(40)}
    inbound = {f["uid"]: (1 if idx % 3 else 0)
              for idx, f in enumerate(files)}
    return lib_run(name, files=files,
                  edges_kw={"tables": tables, "table_index": table_index,
                           "inbound": inbound})


def test_a_code_library_stays_inside_its_declared_ceiling():
    baseline = len(build_shell([run_fixture()], None, [], []))
    run = _pathological_library_run()
    with_library = len(build_shell([run_fixture(), run], None, [], []))
    added = with_library - baseline
    assert added < _LIBRARY_CEILING, (
        f"the pathological 2,500-file/7-family/8,000-symbol shape added "
        f"{added} chars — over the declared ceiling of {_LIBRARY_CEILING}")


def test_the_six_run_budget_is_unchanged_by_the_library_feature():
    runs = [big_run("r1", baseline=None), big_run("r2", baseline="r1"),
           big_run("r3", baseline="r2"), big_run("r4"),
           big_run("r5", baseline="r4"), big_run("r6")]
    html = build_shell(runs, None, [], [])
    assert len(html) < BUDGET, f"{len(html)} bytes — over budget"
    # none of these six runs carries a symbols plane -- the new screen's
    # code must add exactly zero bytes, the same invariant the portal
    # precedent (test_the_six_run_budget_is_unchanged_when_no_portal_
    # config_exists, above) already established for its own conditional
    # screen.
    assert 'data-screen="audits-library"' not in html
