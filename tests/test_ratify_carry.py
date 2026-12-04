"""Ruling carry-over: a ruling stands until the code changes.

Without a carry, a delta scan would ask for a ruling again on every unit
that rode over UNCHANGED from the baseline and had already been ruled.
carry_rulings() moves a baseline's human
rulings onto a delta draft, deterministically, with hard honesty rules:

  - a ruling carries ONLY for a unit that rode over from an UNCHANGED file
    (the extract cache's set) AND whose anchor exists in the baseline map;
  - fresh/changed units NEVER inherit a ruling — they wait for a new one;
  - carried units say so: ruled_via="carried", and the map's stats name the
    baseline and the counts, never presenting carried authority as a fresh
    ruling session.
"""
import json

from test_ratify import DRAFT, UNITS, u

from ambitgraph.ratify import build_ratified, carry_rulings


def baseline_map():
    # the baseline: everything ruled except e.py::z (deferred)
    rulings = {"bulk": {"g0": "accept", "g1": "accept"},
               "queue": {"c.py::x": "keep", "d.py::y": "wrong"}}
    return build_ratified(DRAFT, rulings)


def delta_draft():
    # the delta draft: same units EXCEPT a.py::two is gone (removed),
    # plus one fresh unit from a changed file
    units = [x for x in UNITS if x["anchor"] != "a.py::two"]
    units.append(u("new.py::fresh_helper", role="unclear"))
    return {**DRAFT, "units": units}


UNCHANGED = {"a.py::one", "b.py::three", "h.py::help1",
             "c.py::x", "d.py::y", "e.py::z"}


def test_carry_moves_rulings_for_unchanged_units_only():
    out = carry_rulings(baseline_map(), delta_draft(), UNCHANGED)
    st = {x["anchor"]: x for x in out["units"]}
    assert st["a.py::one"]["status"] == "ratified"       # bulk-accepted
    assert st["a.py::one"]["ruled_via"] == "carried"
    assert st["c.py::x"]["status"] == "ratified"         # queue keep
    assert st["d.py::y"]["status"] == "disputed"         # queue wrong CARRIES
    assert st["d.py::y"]["ruled_via"] == "carried"
    assert st["e.py::z"]["status"] == "deferred"         # was never ruled
    assert st["new.py::fresh_helper"]["status"] == "deferred"
    assert st["new.py::fresh_helper"]["ruled_via"] == "fresh"


def test_fresh_units_never_inherit_even_with_matching_anchor():
    # the anchor exists in the baseline, but the unit did NOT ride over
    # (its file changed): the old ruling must not apply to new code
    out = carry_rulings(baseline_map(), delta_draft(),
                        UNCHANGED - {"a.py::one"})
    st = {x["anchor"]: x for x in out["units"]}
    assert st["a.py::one"]["status"] == "deferred"
    assert st["a.py::one"]["ruled_via"] == "fresh"


def test_carry_stats_name_the_source_and_counts():
    out = carry_rulings(baseline_map(), delta_draft(), UNCHANGED,
                        baseline_name="run-a")
    r = out["stats"]["ratification"]
    assert r["ratified"] == 4            # one + three + help1 + x (two gone)
    assert r["disputed"] == 1            # y
    assert r["deferred"] == 2            # z (never ruled) + fresh unit
    carried = r["carried"]
    assert carried["from"] == "run-a"
    assert carried["ratified"] == 4 and carried["disputed"] == 1
    assert r["coverage"] == round(5 / 7, 3)
    # every draft unit appears exactly once — the ingest invariant holds
    assert len(out["units"]) == len(delta_draft()["units"])


def test_removed_baseline_units_do_not_reappear():
    out = carry_rulings(baseline_map(), delta_draft(), UNCHANGED)
    anchors = {x["anchor"] for x in out["units"]}
    assert "a.py::two" not in anchors


def make_runs(tmp_path):
    base = tmp_path / "base"
    (base / "map").mkdir(parents=True)
    (base / "map" / "draft_map.json").write_text(json.dumps(DRAFT),
                                                 encoding="utf-8")
    (base / "map" / "ratified_map.json").write_text(
        json.dumps(baseline_map()), encoding="utf-8")

    delta = tmp_path / "delta"
    (delta / "map").mkdir(parents=True)
    (delta / "results").mkdir()
    (delta / "map" / "draft_map.json").write_text(json.dumps(delta_draft()),
                                                  encoding="utf-8")
    # the unchanged set comes from the extract cache: cached files' units
    cache_units = [x for x in delta_draft()["units"]
                   if x["anchor"] in UNCHANGED]
    (delta / "results" / "extract.cache.json").write_text(
        json.dumps({"cached_files": 6, "changed": ["new.py"],
                    "units": cache_units}), encoding="utf-8")
    # the scan records WHICH baseline the unchanged set was computed against
    (delta / "results" / "delta.json").write_text(
        json.dumps({"baseline": str(base), "unchanged": [], "delta": [],
                    "removed": []}), encoding="utf-8")
    return base, delta


def test_cli_carry_from_flag(tmp_path, capsys):
    from ambitgraph.cli import main

    base, delta = make_runs(tmp_path)
    rc = main(["ratify", "--scan", str(delta), "--carry-from", str(base)])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "carried" in out
    written = json.loads((delta / "map" / "ratified_map.json")
                         .read_text(encoding="utf-8"))
    st = {x["anchor"]: x["status"] for x in written["units"]}
    assert st["a.py::one"] == "ratified"
    assert st["new.py::fresh_helper"] == "deferred"


# --- the carry must SURVIVE the documented flow ----------------------------

def test_plain_ingest_preserves_carried_rulings(tmp_path, capsys):
    # THE killer interaction: carry, then the human rules
    # only the residual queue on the page and runs the standard
    # `ambit ratify --scan <delta>` — the carried rulings must survive.
    import json as j
    from ambitgraph.cli import main

    base, delta = make_runs(tmp_path)
    assert main(["ratify", "--scan", str(delta),
                 "--carry-from", str(base)]) == 0
    # the export covers ONLY the fresh unit; everything else stays 'defer'
    # (the page's untouched default) — defer means NO NEW RULING, never
    # un-rule
    (delta / "rulings.json").write_text(j.dumps(
        {"bulk": {}, "queue": {"new.py::fresh_helper": "keep",
                               "c.py::x": "defer"}}), encoding="utf-8")
    rc = main(["ratify", "--scan", str(delta)])
    capsys.readouterr()
    assert rc == 0
    written = j.loads((delta / "map" / "ratified_map.json")
                      .read_text(encoding="utf-8"))
    st = {x["anchor"]: x for x in written["units"]}
    assert st["c.py::x"]["status"] == "ratified"          # carried SURVIVES
    assert st["c.py::x"]["ruled_via"] == "carried"
    assert st["a.py::one"]["status"] == "ratified"        # bulk-carried too
    assert st["new.py::fresh_helper"]["status"] == "ratified"
    assert st["new.py::fresh_helper"]["ruled_via"] == "ruling"


def test_explicit_new_ruling_overrides_carried(tmp_path, capsys):
    import json as j
    from ambitgraph.cli import main

    base, delta = make_runs(tmp_path)
    assert main(["ratify", "--scan", str(delta),
                 "--carry-from", str(base)]) == 0
    # the human explicitly re-rules a carried-ratified unit as WRONG
    (delta / "rulings.json").write_text(j.dumps(
        {"bulk": {}, "queue": {"c.py::x": "wrong"}}), encoding="utf-8")
    assert main(["ratify", "--scan", str(delta)]) == 0
    capsys.readouterr()
    written = j.loads((delta / "map" / "ratified_map.json")
                      .read_text(encoding="utf-8"))
    st = {x["anchor"]: x for x in written["units"]}
    assert st["c.py::x"]["status"] == "disputed"          # human wins
    assert st["c.py::x"]["ruled_via"] == "ruling"


def test_carry_refuses_a_baseline_the_scan_never_used(tmp_path, capsys):
    from ambitgraph.cli import main

    base, delta = make_runs(tmp_path)
    other = tmp_path / "other"
    (other / "map").mkdir(parents=True)
    (other / "map" / "ratified_map.json").write_text(
        json.dumps(baseline_map()), encoding="utf-8")
    rc = main(["ratify", "--scan", str(delta), "--carry-from", str(other)])
    out = capsys.readouterr().out
    assert rc != 0
    assert "baseline" in out and "computed against" in out


def test_auto_carry_is_quiet_when_baseline_has_no_rulings(tmp_path, capsys):
    from ambitgraph.cli import _carry_from_baseline
    from pathlib import Path

    base, delta = make_runs(tmp_path)
    (base / "map" / "ratified_map.json").unlink()
    rc = _carry_from_baseline(Path(delta), Path(base), overwrite=False,
                              quiet_missing=True)
    out = capsys.readouterr().out
    assert rc == 0
    assert "error" not in out.lower()     # nothing to carry is NORMAL


def test_ratify_screen_hides_already_ruled_units_without_renumbering():
    from test_shell import run_fixture
    from ambitgraph.ratify import carry_rulings
    from ambitgraph.shell import build_shell

    r = run_fixture("run-d")
    r["draft"] = delta_draft()
    r["ratified"] = carry_rulings(baseline_map(), delta_draft(), UNCHANGED,
                                  baseline_name="run-a")
    html = build_shell([r], None, [], [])
    ratify = html[html.index('data-screen="audits-ratify"'):
                  html.index('data-screen="finances"')]
    # carried queue items are hidden; genuinely-unruled ones remain
    assert 'name="run-d:queue:c.py::x"' not in ratify     # carried: hidden
    assert 'name="run-d:queue:d.py::y"' not in ratify     # carried: hidden
    assert 'name="run-d:queue:e.py::z"' in ratify         # unruled: shown
    assert 'name="run-d:queue:new.py::fresh_helper"' in ratify
    # fully-ruled bulk groups are hidden, ids NOT renumbered: the ingest
    # recomputes g<i> from the same draft, so hiding must never reindex
    assert 'name="run-d:bulk:g0"' not in ratify           # tiles: all ruled
    assert 'name="run-d:bulk:g1"' not in ratify           # helpers: ruled
    assert "rulings carried over from run-a" in ratify


def test_bulk_heading_never_dangles_when_all_groups_are_ruled():
    # with every bulk group carried-ruled and hidden, the "Bulk accepts —
    # high-confidence groups" heading would sit directly above the flagged
    # low-confidence QUEUE cards and read as describing them, so an honest
    # line holds the space.
    from test_shell import run_fixture
    from ambitgraph.ratify import carry_rulings
    from ambitgraph.shell import build_shell

    r = run_fixture("run-d")
    r["draft"] = delta_draft()
    r["ratified"] = carry_rulings(baseline_map(), delta_draft(), UNCHANGED,
                                  baseline_name="run-a")
    html = build_shell([r], None, [], [])
    ratify = html[html.index('data-screen="audits-ratify"'):
                  html.index('data-screen="finances"')]
    assert "all bulk groups here are already ruled" in ratify


def test_cli_carry_refuses_without_baseline_map(tmp_path, capsys):
    from ambitgraph.cli import main
    base = tmp_path / "base"
    (base / "map").mkdir(parents=True)
    delta = tmp_path / "delta"
    (delta / "map").mkdir(parents=True)
    (delta / "map" / "draft_map.json").write_text(json.dumps(delta_draft()),
                                                  encoding="utf-8")
    rc = main(["ratify", "--scan", str(delta), "--carry-from", str(base)])
    out = capsys.readouterr().out
    assert rc != 0
    assert "ratified_map" in out
