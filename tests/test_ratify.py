"""Rulings ingest: rulings.json + draft_map.json -> ratified_map.json.
Deterministic, no LLM. The ratified map is the AUTHORITATIVE map; every unit
of the draft appears exactly once with an explicit status, and nothing in a
rulings file is ever silently dropped.
"""
import json

import pytest

from ambitgraph.ratify import build_ratified
from ambitgraph.report import queue_units


def u(anchor, role="filler", conf="high", fam="tiles", declared="tile",
      declared_conf="high", **kw):
    return {"anchor": anchor, "file": anchor.split("::")[0],
            "hook": anchor.split("::")[-1], "granularity": "component",
            "role": role, "parent": "", "confidence": conf,
            "family_structural": fam, "family_declared": declared,
            "family_declared_confidence": declared_conf,
            "hint": kw.pop("hint", "h"), "evidence": kw.pop("evidence", "e"),
            **kw}


UNITS = [
    u("a.py::one"), u("a.py::two"), u("b.py::three"),          # bulk: tiles
    u("h.py::help1", fam="helpers", declared=""),              # bulk: helpers
    u("c.py::x", role="unclear"),                              # queue
    u("d.py::y", conf="low"),                                  # queue
    u("e.py::z", declared_conf="low"),                         # queue
]

DRAFT = {"repo": "C:/fake/repo", "engine": "ambitgraph 0.1.0",
         "units": UNITS,
         "families": [{"name": "tiles", "members": [
             "a.py::one", "a.py::two", "b.py::three"]},
             {"name": "helpers", "members": ["h.py::help1"]}],
         "stats": {"units": len(UNITS), "families": 2}}


def group_id_of(anchor):
    """The page and the ingest MUST agree on bulk group ids: g<index> in
    queue_units' bulk order."""
    bulk, _ = queue_units(UNITS)
    for i, g in enumerate(bulk):
        if anchor in [m["anchor"] for m in g["members"]]:
            return f"g{i}"
    raise AssertionError(f"{anchor} not in any bulk group")


def status_of(out, anchor):
    return next(x for x in out["units"] if x["anchor"] == anchor)


def test_bulk_accept_ratifies_members():
    rulings = {"bulk": {group_id_of("a.py::one"): "accept"}, "queue": {}}
    out = build_ratified(DRAFT, rulings)
    for anchor in ("a.py::one", "a.py::two", "b.py::three"):
        got = status_of(out, anchor)
        assert got["status"] == "ratified"
        assert got["ruled_via"] == "bulk-accept"
        assert got["role"] == "filler"                    # draft values carried


def test_bulk_reject_disputes_members():
    rulings = {"bulk": {group_id_of("h.py::help1"): "reject"}, "queue": {}}
    out = build_ratified(DRAFT, rulings)
    got = status_of(out, "h.py::help1")
    assert got["status"] == "disputed"
    assert got["ruled_via"] == "bulk-reject"


def test_queue_rulings_map_to_statuses():
    rulings = {"bulk": {}, "queue": {
        "c.py::x": "keep", "d.py::y": "wrong", "e.py::z": "defer"}}
    out = build_ratified(DRAFT, rulings)
    assert status_of(out, "c.py::x")["status"] == "ratified"
    assert status_of(out, "c.py::x")["ruled_via"] == "ruling"
    assert status_of(out, "d.py::y")["status"] == "disputed"
    assert status_of(out, "e.py::z")["status"] == "deferred"


def test_partial_rulings_leave_unruled_units_deferred():
    # a partial rulings file is valid: unruled units stay deferred, honestly
    out = build_ratified(DRAFT, {"bulk": {}, "queue": {}})
    assert all(x["status"] == "deferred" for x in out["units"])
    assert out["stats"]["ratification"]["deferred"] == len(UNITS)


def test_every_draft_unit_appears_exactly_once():
    rulings = {"bulk": {group_id_of("a.py::one"): "accept"},
               "queue": {"c.py::x": "keep"}}
    out = build_ratified(DRAFT, rulings)
    assert sorted(x["anchor"] for x in out["units"]) == \
        sorted(x["anchor"] for x in UNITS)


def test_unknown_ids_reported_never_silently_dropped():
    rulings = {"bulk": {"g99": "accept"},
               "queue": {"ghost.py::nope": "keep"}}
    out = build_ratified(DRAFT, rulings)
    assert "g99" in out["ignored"]["bulk"]
    assert "ghost.py::nope" in out["ignored"]["queue"]


def test_invalid_ruling_values_are_a_hard_error():
    with pytest.raises(ValueError):
        build_ratified(DRAFT, {"bulk": {}, "queue": {"c.py::x": "maybe"}})
    with pytest.raises(ValueError):
        build_ratified(DRAFT, {"bulk": {"g0": "yes"}, "queue": {}})


def test_stats_count_statuses_and_coverage():
    rulings = {"bulk": {group_id_of("a.py::one"): "accept"},
               "queue": {"c.py::x": "keep", "d.py::y": "wrong"}}
    out = build_ratified(DRAFT, rulings)
    r = out["stats"]["ratification"]
    assert r["ratified"] == 4                    # 3 bulk + 1 keep
    assert r["disputed"] == 1
    assert r["deferred"] == 2                    # e.py::z + unruled bulk help1
    assert r["coverage"] == round(5 / 7, 3)      # ruled / total


def test_families_and_repo_carried_verbatim():
    out = build_ratified(DRAFT, {"bulk": {}, "queue": {}})
    assert out["repo"] == DRAFT["repo"]
    assert out["families"] == DRAFT["families"]
    assert out["ratified_from"]["engine"] == "ambitgraph 0.1.0"


def test_deterministic_output():
    rulings = {"bulk": {group_id_of("a.py::one"): "accept"}, "queue": {}}
    a = json.dumps(build_ratified(DRAFT, rulings), sort_keys=True)
    b = json.dumps(build_ratified(DRAFT, rulings), sort_keys=True)
    assert a == b


def test_cli_ratify(mini_repo, no_git, tmp_path, units_fixture):
    from ambitgraph.cli import main
    from test_cli import completed_scan_dir
    out = completed_scan_dir(mini_repo, tmp_path, units_fixture)
    rulings = tmp_path / "rulings.json"
    a = [x["anchor"] for x in units_fixture]
    rulings.write_text(json.dumps(
        {"bulk": {"g0": "accept"}, "queue": {a[2]: "keep"}}),
        encoding="utf-8", newline="\n")
    rc = main(["ratify", "--scan", str(out), "--rulings", str(rulings)])
    assert rc == 0
    ratified = json.loads((out / "map" / "ratified_map.json").read_text(
        encoding="utf-8"))
    assert ratified["stats"]["ratification"]["ratified"] >= 1


def test_cli_ratify_missing_rulings_errors(mini_repo, no_git, tmp_path,
                                           units_fixture, capsys):
    from ambitgraph.cli import main
    from test_cli import completed_scan_dir
    out = completed_scan_dir(mini_repo, tmp_path, units_fixture)
    rc = main(["ratify", "--scan", str(out),
               "--rulings", str(tmp_path / "missing.json")])
    assert rc == 2
    assert "rulings" in capsys.readouterr().out


def test_cli_ratify_missing_rulings_names_the_cockpit_screen_and_button(
        mini_repo, no_git, tmp_path, units_fixture, capsys):
    # the refusal sends the reader to the control the page really carries
    from ambitgraph.cli import main
    from ambitgraph.report import ratify_screen
    from test_cli import completed_scan_dir
    out = completed_scan_dir(mini_repo, tmp_path, units_fixture)
    missing = tmp_path / "missing.json"
    rc = main(["ratify", "--scan", str(out), "--rulings", str(missing)])
    assert rc == 2
    assert capsys.readouterr().out.strip() == (
        f"error: rulings file not found: {missing} — download it from the "
        f"Cockpit's Audits → Ratify screen (its Download rulings.json "
        f"button) and pass its path via --rulings")
    assert ">Download rulings.json</button>" in ratify_screen(
        {"units": []}, {"clusters": []})


# ── the per-UNIT channel + attribution ─────────────────────────────────────
# Through bulk groups alone a unit is ruled only by accepting its WHOLE
# group, so ruling two units ratifies every other unit in their groups as a
# side effect. The units channel rules ANY unit individually, and
# decided_by records which party ruled and by what route (authority may be
# delegated, never invisible).

def test_unit_channel_rules_a_bulk_unit_individually():
    out = build_ratified(DRAFT, {"units": {"a.py::one": "keep"}})
    assert status_of(out, "a.py::one")["status"] == "ratified"
    assert status_of(out, "a.py::one")["ruled_via"] == "unit-ruling"
    # its groupmates stay untouched — never a side effect
    assert status_of(out, "a.py::two")["status"] == "deferred"
    assert status_of(out, "b.py::three")["status"] == "deferred"


def test_unit_channel_overrides_bulk_and_queue_words():
    gid = group_id_of("a.py::one")
    out = build_ratified(DRAFT, {"bulk": {gid: "accept"},
                                 "queue": {"c.py::x": "keep"},
                                 "units": {"a.py::one": "wrong",
                                           "c.py::x": "wrong"}})
    # the explicit per-unit word is the human's NEWEST word — it wins
    assert status_of(out, "a.py::one")["status"] == "disputed"
    assert status_of(out, "c.py::x")["status"] == "disputed"
    assert status_of(out, "a.py::two")["status"] == "ratified"  # bulk holds


def test_decided_by_attribution_rides_every_explicit_ruling():
    gid = group_id_of("h.py::help1")
    out = build_ratified(DRAFT, {"bulk": {gid: "accept"},
                                 "queue": {"c.py::x": "keep"},
                                 "units": {"a.py::one": "keep"},
                                 "decided_by": "Desk (delegated)"})
    for a in ("a.py::one", "c.py::x", "h.py::help1"):
        assert status_of(out, a)["ruled_by"] == "Desk (delegated)"
    # an unruled unit carries NO attribution — nobody decided it
    assert "ruled_by" not in status_of(out, "a.py::two")


def test_unit_channel_unknown_anchor_reported_invalid_value_refuses():
    out = build_ratified(DRAFT, {"units": {"ghost.py::nope": "keep"}})
    assert out["ignored"]["units"] == ["ghost.py::nope"]
    with pytest.raises(ValueError):
        build_ratified(DRAFT, {"units": {"a.py::one": "sideways"}})


def test_carry_rulings_preserves_ruled_by_provenance():
    # carry_rulings keeps ruled_by on every carried unit; without it the
    # next delta would destroy the very provenance the channel exists to
    # record
    from ambitgraph.ratify import carry_rulings
    base = {"units": [{**u("a.py::one"), "status": "ratified",
                       "ruled_via": "unit-ruling",
                       "ruled_by": "Desk (delegated)"}]}
    out = carry_rulings(base, DRAFT, {"a.py::one"}, "run-x")
    got = next(x for x in out["units"] if x["anchor"] == "a.py::one")
    assert got["status"] == "ratified" and got["ruled_via"] == "carried"
    assert got["ruled_by"] == "Desk (delegated)"


def test_decided_by_must_be_a_string():
    with pytest.raises(ValueError):
        build_ratified(DRAFT, {"units": {"a.py::one": "keep"},
                               "decided_by": {"who": "not-a-string"}})


def test_cli_ratify_prints_ignored_unit_anchors(tmp_path, capsys):
    # "nothing in a rulings file is silently dropped" applies to the
    # TERMINAL SUMMARY too — the only feedback shown when the rulings are
    # applied, so it names the ignored unit anchors
    from ambitgraph.cli import main
    scan = tmp_path / "scan"
    (scan / "map").mkdir(parents=True)
    (scan / "map" / "draft_map.json").write_text(json.dumps(DRAFT),
                                                 encoding="utf-8")
    rp = tmp_path / "rulings.json"
    rp.write_text(json.dumps({"units": {"ghost.py::typo": "keep"}}),
                  encoding="utf-8")
    assert main(["ratify", "--scan", str(scan), "--rulings", str(rp)]) == 0
    out = capsys.readouterr().out
    assert "ghost.py::typo" in out
