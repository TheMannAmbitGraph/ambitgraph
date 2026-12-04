"""Incremental clustering. With a baseline,
only CHANGED units go through LLM stages; unchanged units ride the baseline's
cluster/roles/vocab/suggest results. The full-shape results files still land
on disk, so assemble/report/ratify never know the scan was incremental.
"""
import json
import re

from ambitgraph.config import ScanConfig
from ambitgraph.harvest import (harvest_cluster_delta, merge_assign_delta,
                                merge_roles_delta, merge_suggest_delta)
from ambitgraph.pipeline import advance

from conftest import write_json
from test_pipeline import cluster_result, put_result, roles_result, suggest_result


def complete_baseline(repo, cfg, out, units):
    advance(repo, cfg, out)
    put_result(out, "extract", {"units": units, "uncovered": []})
    advance(repo, cfg, out)
    put_result(out, "cluster", cluster_result(units))
    advance(repo, cfg, out)
    put_result(out, "roles", roles_result(units))
    advance(repo, cfg, out)
    put_result(out, "suggest", suggest_result(units))
    r = advance(repo, cfg, out)
    assert r["status"] == "complete"
    return r


def mutate_util(mini_repo):
    (mini_repo / "src" / "util.js").write_text(
        "export function fmt(x) {\n  return String(x) + '!';\n}\n"
        "export function fmt2(x) {\n  return fmt(x) + '?';\n}\n",
        encoding="utf-8")


def changed_units(units_fixture):
    """Post-mutation extract result: util.js re-extracted (fmt changed,
    fmt2 new), everything else served from the content-hash cache."""
    changed = [dict(u) for u in units_fixture if u["file"] == "src/util.js"]
    changed[0]["ev"] = "small helper, now with suffix"        # content changed
    new = {"anchor": "src/util.js::fmt2", "role0": "filler",
           "hint": "formatter wrapper", "ev": "delegates to fmt",
           "file": "src/util.js", "granularity": "fragment"}
    return [u for u in units_fixture if u["file"] != "src/util.js"] \
        + changed + [new]


def drive_to_cluster(mini_repo, tmp_path, cfg, units_fixture):
    first = tmp_path / "scan1"
    complete_baseline(mini_repo, cfg, first, units_fixture)
    mutate_util(mini_repo)
    second = tmp_path / "scan2"
    r = advance(mini_repo, cfg, second, baseline=first)
    assert r["status"] == "awaiting" and r["stage"] == "extract"
    put_result(second, "extract",
               {"units": changed_units(units_fixture), "uncovered": []})
    r = advance(mini_repo, cfg, second, baseline=first)
    return first, second, r


def test_partial_change_emits_cluster_delta(
        mini_repo, no_git, tmp_path, cfg_plain, units_fixture):
    first, second, r = drive_to_cluster(mini_repo, tmp_path, cfg_plain,
                                        units_fixture)
    assert r["status"] == "awaiting" and r["stage"] == "cluster"
    # the delta manifest records what rides over and what re-runs
    delta = json.loads((second / "results" / "delta.json").read_text(
        encoding="utf-8"))
    assert sorted(delta["delta"]) == ["src/util.js::fmt", "src/util.js::fmt2"]
    assert "src/app.py::BaseWidget" in delta["unchanged"]
    assert delta["removed"] == []
    # the delta workflow's sidecars carry ONLY the changed units
    sidecars = sorted((second / "pending" / "data").glob("cluster-delta-*.json"))
    payload = [u for p in sidecars
               for u in json.loads(p.read_text(encoding="utf-8"))]
    assert sorted(u["anchor"] for u in payload) == \
        ["src/util.js::fmt", "src/util.js::fmt2"]
    # and the script embeds the existing family catalog to assign into
    script = (second / "pending" / "cluster.workflow.js").read_text(
        encoding="utf-8")
    assert "widgets" in script


def test_removed_units_are_dropped_from_families(
        mini_repo, no_git, tmp_path, cfg_plain, units_fixture):
    first = tmp_path / "scan1"
    complete_baseline(mini_repo, cfg_plain, first, units_fixture)
    (mini_repo / "sql" / "001-init.sql").write_text(
        "-- gone\n", encoding="utf-8")
    second = tmp_path / "scan2"
    advance(mini_repo, cfg_plain, second, baseline=first)
    remaining = [u for u in units_fixture if u["file"] != "sql/001-init.sql"]
    put_result(second, "extract", {"units": remaining, "uncovered": []})
    advance(mini_repo, cfg_plain, second, baseline=first)
    delta = json.loads((second / "results" / "delta.json").read_text(
        encoding="utf-8"))
    assert delta["removed"] == ["sql/001-init.sql::things"]


def test_harvest_cluster_delta_merges_and_degrades():
    base_families = [
        {"name": "widgets", "members": ["a", "b", "gone"]},
        {"name": "helpers", "members": ["gone2"]},
    ]
    records = [{"label": "D0", "value": {"assignments": [
        {"anchor": "b2", "family": "widgets"},         # joins existing
        {"anchor": "n1", "family": "brand-new kind"},  # founds a new family
        {"anchor": "zz", "family": "widgets"},         # not a delta anchor
    ]}}]
    out = harvest_cluster_delta(
        records, base_families,
        unchanged=["a", "b"], delta=["b2", "n1", "lost"])
    by_name = {f["name"]: sorted(f["members"]) for f in out["families"]}
    assert by_name["widgets"] == ["a", "b", "b2"]      # survivors + joiner
    assert "helpers" not in by_name                    # emptied by removals
    assert by_name["brand-new kind"] == ["n1"]
    assert by_name["unassigned"] == ["lost"]           # degrade, never discard
    assert "zz" not in json.dumps(out["families"])     # never invents members


def test_merge_roles_delta_keeps_baseline_confidence():
    base_roles = {"a": {"role": "structure_owner", "parent": "",
                        "confidence": "high", "family": "widgets"}}
    harvested = {"roles": {
        "b2": {"role": "filler", "parent": "a", "confidence": "medium",
               "family": "widgets"},
    }}
    fam_of = {"a": "widgets", "b2": "widgets", "n1": "helpers"}
    out = merge_roles_delta(base_roles, harvested["roles"],
                            unchanged=["a"], delta_units=[
                                {"anchor": "b2", "role0": "filler"},
                                {"anchor": "n1", "role0": "unclear"}],
                            fam_of=fam_of)
    assert out["roles"]["a"]["confidence"] == "high"   # never downgraded
    assert out["roles"]["b2"]["parent"] == "a"
    # a delta unit the agents missed falls back at LOW confidence
    assert out["roles"]["n1"] == {"role": "unclear", "parent": "",
                                  "confidence": "low", "family": "helpers"}


def test_merge_assign_delta():
    base = {"assignments": {"a": {"family": "widget", "confidence": "high"}},
            "missing": [], "invalid": []}
    fresh = {"assignments": {"b2": {"family": "table", "confidence": "medium"}},
             "missing": ["n1"], "invalid": []}
    out = merge_assign_delta(base, fresh, unchanged=["a"])
    assert out["assignments"]["a"]["family"] == "widget"
    assert out["assignments"]["b2"]["family"] == "table"
    assert out["missing"] == ["n1"]


def test_merge_suggest_delta():
    base = {"suggestions": {"a": {"ruling": "keep", "rationale": "solid"}},
            "missing": [], "invalid": []}
    fresh = {"suggestions": {"b2": {"ruling": "wrong", "rationale": "moved"}},
             "missing": [], "invalid": []}
    out = merge_suggest_delta(base, fresh,
                              queue_anchors=["a", "b2", "n1"])
    assert out["suggestions"]["a"]["ruling"] == "keep"
    assert out["suggestions"]["b2"]["ruling"] == "wrong"
    assert out["missing"] == ["n1"]


def test_delta_roles_emitted_only_for_delta_members(
        mini_repo, no_git, tmp_path, cfg_plain, units_fixture):
    first, second, r = drive_to_cluster(mini_repo, tmp_path, cfg_plain,
                                        units_fixture)
    # cluster delta results: both delta units join 'widgets'
    full_families = [
        {"name": "widgets", "members": ["src/app.py::BaseWidget",
                                        "src/app.py::ButtonWidget",
                                        "src/util.js::fmt",
                                        "src/util.js::fmt2"]},
        {"name": "singletons", "members": ["sql/001-init.sql::things"]},
    ]
    put_result(second, "cluster", {"families": full_families})
    r = advance(mini_repo, cfg_plain, second, baseline=first)
    assert r["status"] == "awaiting" and r["stage"] == "roles"
    sidecars = sorted((second / "pending" / "data").glob("roles-*.json"))
    payload = [u for p in sidecars
               for u in json.loads(p.read_text(encoding="utf-8"))]
    assert sorted(u["anchor"] for u in payload) == \
        ["src/util.js::fmt", "src/util.js::fmt2"]      # delta only


def test_delta_scan_completes_with_merged_results_and_page(
        mini_repo, no_git, tmp_path, cfg_plain, units_fixture):
    first, second, r = drive_to_cluster(mini_repo, tmp_path, cfg_plain,
                                        units_fixture)
    full_families = [
        {"name": "widgets", "members": ["src/app.py::BaseWidget",
                                        "src/app.py::ButtonWidget",
                                        "src/util.js::fmt",
                                        "src/util.js::fmt2"]},
        {"name": "singletons", "members": ["sql/001-init.sql::things"]},
    ]
    put_result(second, "cluster", {"families": full_families})
    advance(mini_repo, cfg_plain, second, baseline=first)
    put_result(second, "roles", {"roles": {
        "src/util.js::fmt": {"role": "structure_owner", "parent": "",
                             "confidence": "high", "family": "widgets"},
        "src/util.js::fmt2": {"role": "filler", "parent": "src/util.js::fmt",
                              "confidence": "high", "family": "widgets"},
        # unchanged units still carried in the merged file
        **{a: r for a, r in json.loads(
            (first / "results" / "roles.json").read_text(
                encoding="utf-8"))["roles"].items()
           if not a.startswith("src/util.js")},
    }})
    r = advance(mini_repo, cfg_plain, second, baseline=first)
    # queue changed -> suggest gap pass over NEW queue items only; baseline
    # suggestions for still-queued unchanged units ride over via the seed
    if r["status"] == "awaiting":
        assert r["stage"] == "suggest"
        seed = json.loads((second / "results" / "suggest.base.json")
                          .read_text(encoding="utf-8"))
        assert "sql/001-init.sql::things" in seed["suggestions"]
        put_result(second, "suggest", {"suggestions": {
            **seed["suggestions"]}, "missing": [], "invalid": []})
        r = advance(mini_repo, cfg_plain, second, baseline=first)
    assert r["status"] == "complete"
    draft = json.loads((second / "map" / "draft_map.json").read_text(
        encoding="utf-8"))
    by_anchor = {u["anchor"]: u for u in draft["units"]}
    assert by_anchor["src/util.js::fmt2"]["family_structural"] == "widgets"
    assert by_anchor["src/app.py::BaseWidget"]["role"] == "structure_owner"
    # RULE ZERO: the view is the Cockpit shell, never a loose page
    assert not (second / "map" / "ratification.html").exists()
    assert draft["stats"]["incremental"]["changed_files"] == 1
