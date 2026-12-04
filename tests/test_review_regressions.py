"""Regression tests for the engine's guards on hostile and incomplete input.
Every test here pins one confirmed defect class; none may ever go red again.
"""
import json

import pytest

from ambitgraph.config import ScanConfig
from ambitgraph.emit import (
    EmitCheckError, check_schema, emit_cluster, emit_extract, emit_vocab,
)
from ambitgraph.harvest import harvest_cluster, harvest_extract
from ambitgraph.inventory import _git_files, _parse_ls_files_z, build_inventory
from ambitgraph.pipeline import ScanError, advance
from ambitgraph.cli import main


HOSTILE_UNITS = [
    {"anchor": "src/a.js::mkDate", "role0": "filler",
     "hint": "model: User wrapper",
     "ev": "wraps new Date() via agent( and parallel( .filter(Boolean) maxLength"},
    {"anchor": "src/b.js::x", "role0": "unclear",
     "hint": "effort: tracker", "ev": "Math.random Date.now maxItems pattern"},
]


# --- customer/LLM text embedded in scripts must never trip invariants

def test_hostile_unit_text_does_not_break_emission(tmp_path):
    cfg = ScanConfig()
    data = tmp_path / "d"
    emit_cluster(cfg, HOSTILE_UNITS, data)     # must not raise
    payload = json.loads(next(data.glob("cluster-S*.json")).read_text(
        encoding="utf-8"))
    assert payload[0]["anchor"] == "src/a.js::mkDate"   # data survived verbatim
    cfg.vocabulary = {"widget": "a control"}
    emit_vocab(cfg, "C:/fake", HOSTILE_UNITS, data)     # must not raise


def test_hostile_domain_notes_do_not_break_emission():
    cfg = ScanConfig()
    cfg.domain_notes = "Our data model: tenants; we run agents in parallel( batches )"
    emit_extract(cfg, "C:/fake", [["a.py"]])   # must not raise


def test_check_schema_walks_objects():
    with pytest.raises(EmitCheckError):
        check_schema({"type": "object", "properties": {
            "x": {"type": "string", "maxLength": 4}}})
    with pytest.raises(EmitCheckError):
        check_schema({"type": "array", "maxItems": 3})
    check_schema({"type": "string", "enum": ["a"]})            # clean passes


def test_checks_raise_real_exceptions_not_asserts():
    # EmitCheckError must survive python -O (assert-free enforcement)
    assert issubclass(EmitCheckError, ValueError)


# --- --out inside the scanned repository must hard-fail

def test_out_inside_repo_refused(mini_repo, no_git):
    with pytest.raises(ScanError):
        advance(mini_repo, ScanConfig(), mini_repo / "scans" / "latest")
    with pytest.raises(ScanError):
        advance(mini_repo, ScanConfig(), mini_repo)


@pytest.mark.parametrize("folder", ["pending", "results", "map"])
@pytest.mark.parametrize("nested", [False, True])
def test_repo_inside_a_folder_the_scan_writes_into_is_refused(
        tmp_path, no_git, folder, nested):
    # the scan writes into these three folders of --out (and deletes the
    # results it rebuilds), so a repository at or under one of them would be
    # written into; it is refused before anything is written
    out = tmp_path / "scan"
    repo = out / folder / "code" if nested else out / folder
    repo.mkdir(parents=True)
    (repo / "app.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    before = sorted(p.relative_to(repo) for p in repo.rglob("*"))
    with pytest.raises(ScanError) as refused:
        advance(repo, ScanConfig(), out)
    assert "where the scan writes" in str(refused.value)
    assert sorted(p.relative_to(repo) for p in repo.rglob("*")) == before


def test_repo_elsewhere_inside_out_is_still_scanned(tmp_path, no_git):
    out = tmp_path / "scan"
    repo = out / "code"
    repo.mkdir(parents=True)
    (repo / "app.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    r = advance(repo, ScanConfig(), out, deterministic=True)
    assert r["status"] == "deterministic"
    assert sorted(p.name for p in repo.iterdir()) == ["app.py"]


def test_cli_out_inside_repo_exit_code(mini_repo, no_git, capsys):
    rc = main(["scan", str(mini_repo), "--out", str(mini_repo / "scans")])
    assert rc == 2
    assert "inside the scanned repository" in capsys.readouterr().out


# --- empty enumeration must be an error, not an empty 'complete' map

def test_empty_git_enumeration_falls_back_to_walk(monkeypatch, mini_repo):
    import ambitgraph.inventory as inv_mod

    class FakeProc:
        stdout = b""
    monkeypatch.setattr(inv_mod.subprocess, "run",
                        lambda *a, **k: FakeProc())
    assert _git_files(mini_repo) is None       # empty enumeration -> walk


def test_missing_repo_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        build_inventory(tmp_path / "no_such_dir", ScanConfig())


def test_zero_matching_files_is_a_scan_error(tmp_path, no_git):
    empty = tmp_path / "empty_repo"
    empty.mkdir()
    (empty / "notes.txt").write_text("x", encoding="utf-8")
    with pytest.raises(ScanError):
        advance(empty, ScanConfig(), tmp_path / "scan_out")


# --- git ls-files C-quoting would drop non-ASCII paths, so -z output is parsed

def test_parse_ls_files_z_nonascii():
    out = "a.py\x00src/été.py\x00עמוד.jsp\x00".encode("utf-8")
    assert _parse_ls_files_z(out) == ["a.py", "src/été.py", "עמוד.jsp"]


# --- case-insensitive canonicalization must not corrupt case-distinct files

def test_case_distinct_files_survive():
    manifest = ["src/Util.java", "src/util.java"]
    records = [{"label": "E0", "value": {
        "units": [
            {"file": "src/Util.java", "anchor": "render",
             "reuse_role": "structure_owner", "evidence": "a"},
            {"file": "src/util.java", "anchor": "render",
             "reuse_role": "filler", "evidence": "b"},
        ],
        "files_read": ["src/Util.java", "src/util.java"]}}]
    out = harvest_extract(records, manifest)
    anchors = sorted(u["anchor"] for u in out["units"])
    assert anchors == ["src/Util.java::render", "src/util.java::render"]
    assert out["uncovered"] == []


def test_ambiguous_case_report_is_never_guessed():
    # reported case matches NEITHER twin exactly: keep as reported, and
    # neither twin gets falsely marked covered
    records = [{"label": "E0", "value": {
        "units": [{"file": "src/UTIL.JAVA", "anchor": "render",
                   "reuse_role": "filler", "evidence": "x"}],
        "files_read": ["src/UTIL.JAVA"]}}]
    out = harvest_extract(records, ["src/Util.java", "src/util.java"])
    assert out["units"][0]["file"] == "src/UTIL.JAVA"
    assert sorted(out["uncovered"]) == ["src/Util.java", "src/util.java"]


def test_unique_case_variant_still_canonicalized():
    records = [{"label": "E0", "value": {
        "units": [{"file": "SRC/UTIL.JS", "anchor": "fmt",
                   "reuse_role": "filler", "evidence": "helper"}],
        "files_read": ["SRC/UTIL.JS"]}}]
    out = harvest_extract(records, ["src/util.js"])
    assert out["units"][0]["file"] == "src/util.js"
    assert out["uncovered"] == []


def test_prefix_dropped_path_rescued_by_its_records_own_evidence():
    # agents sometimes drop the leading directory, and such a report is
    # still rescued. What rescues it is the record's OWN files_read -- the
    # agent's stated fact about the file read -- never a unique-suffix match
    # against the manifest, which is a depth guess that binds anchors
    # silently. The SOURCE of the rescue is record evidence, not manifest
    # shape; the unit with no such evidence keeps its reported path.
    # The uncorroborated case is pinned separately in
    # tests/test_harvest_anchor_evidence.py.
    records = [{"label": "E0", "value": {
        "units": [
            {"file": "invoice-list.jsp", "anchor": "listGrid",
             "reuse_role": "filler", "evidence": "x"},
            {"file": "shared.js", "anchor": "boot",
             "reuse_role": "filler", "evidence": "y"},
        ],
        # what the extract prompt actually requires every agent to return
        "files_read": ["webapp/invoice-list.jsp"]}}]
    manifest = ["webapp/invoice-list.jsp",
                "a/shared.js", "b/shared.js"]          # shared.js is ambiguous
    out = harvest_extract(records, manifest)
    by_hook = {u["hook"]: u for u in out["units"]}
    assert by_hook["listGrid"]["file"] == "webapp/invoice-list.jsp"
    assert by_hook["listGrid"]["canon_binding"]["kind"] == "suffix-corroborated"
    assert by_hook["boot"]["file"] == "shared.js"      # kept as reported


def test_case_distinct_hooks_in_same_file_both_kept():
    records = [{"label": "E0", "value": {
        "units": [
            {"file": "a.py", "anchor": "Card",
             "reuse_role": "structure_owner", "evidence": "class"},
            {"file": "a.py", "anchor": "card",
             "reuse_role": "filler", "evidence": "factory fn"},
        ],
        "files_read": ["a.py"]}}]
    out = harvest_extract(records, ["a.py"])
    assert len(out["units"]) == 2


# --- missing unify must degrade to unmerged, never discard shards

def test_missing_unify_keeps_shards_unmerged():
    records = [{"label": "F0", "value": {"shard": "S0", "families": [
        {"name": "wrappers", "members": ["a", "b"]}]}}]
    out = harvest_cluster(records, all_anchors=["a", "b", "c"])
    by_name = {f["name"]: sorted(f["members"]) for f in out["families"]}
    assert by_name["wrappers (unmerged)"] == ["a", "b"]
    assert by_name["unassigned"] == ["c"]
    assert any("unify" in w for w in out["warnings"])


def test_unidentifiable_shard_record_skipped_with_warning():
    records = [
        {"label": "nonsense", "value": {"families": [
            {"name": "ghost", "members": ["a"]}]}},
        {"label": "unify", "value": {"groups": []}},
    ]
    out = harvest_cluster(records, all_anchors=["a"])
    by_name = {f["name"]: f["members"] for f in out["families"]}
    assert by_name["unassigned"] == ["a"]
    assert any("shard" in w for w in out["warnings"])


# --- reserved family/area names must be rejected on EVERY load path

def test_config_vocabulary_reserved_name_rejected(tmp_path):
    p = tmp_path / "cfg.json"
    p.write_text(json.dumps({"vocabulary": {"none": "sentinel clash"}}),
                 encoding="utf-8")
    with pytest.raises(ValueError):
        ScanConfig.load(p)


def test_config_areas_reserved_name_rejected(tmp_path):
    p = tmp_path / "cfg.json"
    p.write_text(json.dumps({"areas": {"unknown": "sentinel clash"}}),
                 encoding="utf-8")
    with pytest.raises(ValueError):
        ScanConfig.load(p)


def test_config_vocabulary_must_be_mapping(tmp_path):
    p = tmp_path / "cfg.json"
    p.write_text(json.dumps({"vocabulary": ["menu", "block"]}),
                 encoding="utf-8")
    with pytest.raises(ValueError):
        ScanConfig.load(p)


# --- minified/generated single-line files skipped regardless of ext

def test_minified_guard_case_and_ext_insensitive(tmp_path, no_git):
    root = tmp_path / "r"
    root.mkdir()
    (root / "App.JS").write_text("var a=" + "x" * 900 + ";\n", encoding="utf-8")
    (root / "dump.sql").write_text("INSERT INTO t VALUES " + "(1)," * 300 + "(1);\n",
                                   encoding="utf-8")
    (root / "ok.py").write_text("print('hi')\n", encoding="utf-8")
    inv = build_inventory(root, ScanConfig())
    got = [m["path"] for m in inv["manifest"]]
    assert got == ["ok.py"]
    assert inv["skipped"]["minified"] == 2
