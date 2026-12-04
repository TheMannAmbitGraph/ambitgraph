"""Incremental re-scan, content-hash keyed. The bar: re-scanning an
unchanged repo costs <5% of the first scan; here it costs ZERO LLM calls."""
import json
import re

from ambitgraph.config import ScanConfig
from ambitgraph.inventory import batch_manifest, build_inventory
from ambitgraph.pipeline import advance

from conftest import write_json
from test_pipeline import (cluster_result, put_result, roles_result,
                           suggest_result)


def complete_scan(repo, cfg, out, units):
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


def test_batch_manifest_extracted_behavior(mini_repo, no_git):
    inv = build_inventory(mini_repo, ScanConfig())
    rebatched = batch_manifest(inv["manifest"], ScanConfig())
    assert rebatched == inv["batches"]           # same algorithm, one home


def test_unchanged_rescan_completes_with_zero_llm(
        mini_repo, no_git, tmp_path, cfg_plain, units_fixture):
    first = tmp_path / "scan1"
    complete_scan(mini_repo, cfg_plain, first, units_fixture)
    second = tmp_path / "scan2"
    r = advance(mini_repo, cfg_plain, second, baseline=first)
    assert r["status"] == "complete"             # ONE call, no awaiting
    assert list((second / "pending").glob("*.workflow.js")) == []
    draft = json.loads((second / "map" / "draft_map.json").read_text(
        encoding="utf-8"))
    assert len(draft["units"]) == len(units_fixture)
    assert draft["stats"]["incremental"]["cached_files"] == 3
    assert draft["stats"]["incremental"]["changed_files"] == 0


def test_changed_file_rescan_only_rebatches_changes(
        mini_repo, no_git, tmp_path, cfg_plain, units_fixture):
    first = tmp_path / "scan1"
    complete_scan(mini_repo, cfg_plain, first, units_fixture)
    (mini_repo / "src" / "util.js").write_text(
        "export function fmt(x) {\n  return String(x) + '!';\n}\n",
        encoding="utf-8")
    second = tmp_path / "scan2"
    r = advance(mini_repo, cfg_plain, second, baseline=first)
    assert r["status"] == "awaiting" and r["stage"] == "extract"
    script = (second / "pending" / "extract.workflow.js").read_text(
        encoding="utf-8")
    batches = json.loads(
        re.search(r"^const BATCHES = (.+)$", script, re.M).group(1))
    assert [p for b in batches for p in b] == ["src/util.js"]   # only the change
    cache = json.loads(
        (second / "results" / "extract.cache.json").read_text(encoding="utf-8"))
    cached_files = {u["file"] for u in cache["units"]}
    assert "src/util.js" not in cached_files
    assert "src/app.py" in cached_files


def test_config_change_disables_baseline_reuse(
        mini_repo, no_git, tmp_path, cfg_plain, units_fixture):
    first = tmp_path / "scan1"
    complete_scan(mini_repo, cfg_plain, first, units_fixture)
    cfg2 = ScanConfig()
    cfg2.domain_notes = "now with customer context"   # prompt-affecting change
    second = tmp_path / "scan2"
    r = advance(mini_repo, cfg2, second, baseline=first)
    assert r["status"] == "awaiting" and r["stage"] == "extract"
    script = (second / "pending" / "extract.workflow.js").read_text(
        encoding="utf-8")
    batches = json.loads(
        re.search(r"^const BATCHES = (.+)$", script, re.M).group(1))
    assert len([p for b in batches for p in b]) == 3   # full re-extract


def test_schema_drift_does_not_void_the_baseline(
        mini_repo, no_git, tmp_path, cfg_plain, units_fixture):
    # A field the schema gained since a baseline ran (redact_secret_files,
    # the probe exclude default) must not void the baseline — strict
    # whole-dict equality would force a full re-extract on every engine
    # upgrade for a schema-only diff. Reuse is keyed per-file by sha; only
    # the fields that change what an LLM stage SEES (vocabulary, areas,
    # domain_notes, models) may refuse it.
    first = tmp_path / "scan1"
    complete_scan(mini_repo, cfg_plain, first, units_fixture)
    # simulate the old-engine baseline: drop a field the schema gained
    # later, and record the era's different manifest-shaping default
    sj = first / "scan.json"
    meta = json.loads(sj.read_text(encoding="utf-8"))
    meta["config"].pop("redact_secret_files", None)
    meta["config"]["exclude_globs"] = []
    sj.write_text(json.dumps(meta), encoding="utf-8")
    second = tmp_path / "scan2"
    r = advance(mini_repo, cfg_plain, second, baseline=first)
    assert r["status"] == "complete", "schema drift must not void reuse"
    draft = json.loads((second / "map" / "draft_map.json").read_text(
        encoding="utf-8"))
    assert draft["stats"]["incremental"]["cached_files"] == 3


def test_meter_recorded_and_summed(mini_repo, no_git, tmp_path, cfg_plain,
                                   units_fixture):
    from ambitgraph.cli import main
    out = tmp_path / "scan"
    complete_scan(mini_repo, cfg_plain, out, units_fixture)
    rc = main(["meter", "--scan", str(out), "extract",
               "--output-tokens", "7763", "--total-tokens", "45004"])
    assert rc == 0
    main(["meter", "--scan", str(out), "cluster",
          "--output-tokens", "1526", "--total-tokens", "77698"])
    r = advance(mini_repo, cfg_plain, out)               # re-assemble
    meter = r["stats"]["meter"]
    assert meter["stages"]["extract"]["total_tokens"] == 45004
    assert meter["total_tokens"] == 45004 + 77698
