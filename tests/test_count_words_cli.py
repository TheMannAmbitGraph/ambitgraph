"""A counted noun in the command line, doctor, estimate, docs-discovery, explain-stage and inventory text agrees with its count.

A count of exactly one reads in the singular ("1 file", "1 job", "1 touches"),
and every other count, zero included, reads in the plural. Each test calls the
product function that returns or prints the finished text and asserts on that
text at the counts 0, 1 and 2, so a sentence built in one function and joined
in another is read as the reader sees it.
"""
import json
import types
from pathlib import Path

import pytest

from ambitgraph import cli, doctor, docs_discovery, estimate as est
from ambitgraph import explain_stage
from ambitgraph.config import ScanConfig
from ambitgraph.inventory import _BOUND_SPECS


def _checks(warn, fail):
    """One OK check, `warn` WARN checks and `fail` FAIL checks, as run_checks returns them."""
    rows = [{"name": "python", "status": "OK", "required": True, "detail": "ok"}]
    rows += [{"name": "w%d" % i, "status": "WARN", "required": False,
              "detail": "d", "fix": "f"} for i in range(warn)]
    rows += [{"name": "f%d" % i, "status": "FAIL", "required": True,
              "detail": "d", "fix": "f"} for i in range(fail)]
    return rows


# -- doctor ---------------------------------------------------------------

@pytest.mark.parametrize("warn,fail,summary", [
    (0, 0, "doctor: 1 OK · 0 warnings · 0 failures"),
    (1, 1, "doctor: 1 OK · 1 warning · 1 failure"),
    (2, 2, "doctor: 1 OK · 2 warnings · 2 failures"),
])
def test_doctor_summary_counts_agree_with_their_nouns(warn, fail, summary):
    assert summary in doctor.format_report(_checks(warn, fail)).split("\n")


@pytest.mark.parametrize("fail,noun", [(1, "line"), (2, "lines")])
def test_doctor_hard_requirement_sentence_names_the_fail_lines_by_count(fail, noun):
    out = doctor.format_report(_checks(0, fail))
    assert "fix the FAIL %s above, then re-run `ambit doctor`." % noun in out


# -- estimate -------------------------------------------------------------

@pytest.mark.parametrize("files,phrase", [
    (0, "cost estimate for 0 files (~"),
    (1, "cost estimate for 1 file (~"),
    (2, "cost estimate for 2 files (~"),
])
def test_format_estimate_names_the_file_count_by_count(files, phrase):
    band = est.estimate_scan({"files": files, "bytes": 0})
    assert est.format_estimate(band).startswith(phrase)


def _baseline(tmp_path):
    base = tmp_path / "baseline"
    (base / "results").mkdir(parents=True)
    (base / "results" / "extract.json").write_text(json.dumps({"units": [
        {"anchor": "a.py::f", "file": "a.py"},
        {"anchor": "b.py::h", "file": "b.py"}]}), encoding="utf-8")
    (base / "results" / "cluster.json").write_text(json.dumps({"families": [
        {"name": "fam1", "members": ["a.py::f"]},
        {"name": "fam2", "members": ["b.py::h"]}]}), encoding="utf-8")
    return base


@pytest.mark.parametrize("changed,measured,assumed", [
    ([],
     "MEASURED: 0 families touched by 0 changed files already in the baseline map",
     "to 0 jobs. ASSUMED: 0 new files (no baseline record) touch families"),
    (["a.py", "c.py"],
     "MEASURED: 1 family touched by 1 changed file already in the baseline map",
     "to 1 job. ASSUMED: 1 new file (no baseline record) touches families"),
    (["a.py", "b.py", "c.py", "d.py"],
     "MEASURED: 2 families touched by 2 changed files already in the baseline map",
     "to 2 jobs. ASSUMED: 2 new files (no baseline record) touch families"),
])
def test_delta_roles_basis_agrees_with_every_count_in_it(tmp_path, changed, measured, assumed):
    basis = est.predict_delta_roles_jobs(changed, _baseline(tmp_path))["basis"]
    assert measured in basis
    assert assumed in basis


def _one_token_calibration(monkeypatch):
    """The delta roles calibration with its high endpoint exactly 1.00 tokens per job."""
    real = est.CALIBRATION_ROLES_DELTA
    monkeypatch.setattr(est, "CALIBRATION_ROLES_DELTA",
                        {"lo": (3.0,) + tuple(real["lo"][1:]),
                         "hi": (1.0,) + tuple(real["hi"][1:])})


def test_estimate_basis_reads_one_token_per_job_in_the_singular(monkeypatch):
    _one_token_calibration(monkeypatch)
    basis = est.estimate_scan({"files": 2, "bytes": 10},
                              roles_jobs={"low": 1, "high": 2})["basis"]
    assert "(3.00 / 1.00 token per job," in basis


def test_estimate_basis_keeps_tokens_plural_otherwise():
    basis = est.estimate_scan({"files": 2, "bytes": 10},
                              roles_jobs={"low": 1, "high": 2})["basis"]
    assert " tokens per job," in basis


# -- inventory ------------------------------------------------------------

@pytest.mark.parametrize("size,text", [
    (0, "files larger than 0 bytes are excluded"),
    (1, "files larger than 1 byte are excluded"),
    (2, "files larger than 2 bytes are excluded"),
])
def test_inventory_size_bound_names_its_bytes_by_count(size, text):
    cfg = ScanConfig(max_file_bytes=size)
    spec = next(s for s in _BOUND_SPECS if s[0] == "max_file_bytes")
    assert spec[5](cfg, True) == text


# -- docs discovery -------------------------------------------------------

@pytest.mark.parametrize("total,kept,text", [
    (1, 0, "0 of 1 discovered doc drawn here — <b>1 more doc</b> not shown;"),
    (3, 2, "2 of 3 discovered docs drawn here — <b>1 more doc</b> not shown;"),
    (4, 2, "2 of 4 discovered docs drawn here — <b>2 more docs</b> not shown;"),
])
def test_discovery_cap_note_names_the_discovered_total_by_count(total, kept, text):
    assert docs_discovery.cut_note(total, kept).startswith(text)


@pytest.mark.parametrize("total,kept,drawn,text", [
    (1, 1, 0, "0 of 1 discovered doc shown — <b>1 more doc</b> discovered but not drawn"),
    (3, 3, 2, "2 of 3 discovered docs shown — <b>1 more doc</b> discovered but not drawn"),
    (4, 4, 2, "2 of 4 discovered docs shown — <b>2 more docs</b> discovered but not drawn"),
])
def test_combined_cap_note_names_the_discovered_total_by_count(total, kept, drawn, text):
    assert docs_discovery.combined_docs_cut_note(total, kept, drawn).startswith(text)


# -- explain stage --------------------------------------------------------

@pytest.mark.parametrize("bounds,text", [
    ({"lines": 1, "chars": 1}, "cut at 1 line or 1 character, whichever ends first."),
    ({"lines": 2, "chars": 2}, "cut at 2 lines or 2 characters, whichever ends first."),
])
def test_explain_instructions_name_the_capture_bounds_by_count(bounds, text):
    assert text in explain_stage._instructions({"bounds": bounds})


@pytest.mark.parametrize("bounds,text", [
    ({"lines": 1, "chars": 1}, "is quoted at most 1 line or 1 character, whichever ends first;"),
    ({"lines": 200, "chars": 8000},
     "is quoted at most 200 lines or 8000 characters, whichever ends first;"),
])
def test_explain_instructions_name_the_quote_bounds_by_count(monkeypatch, bounds, text):
    monkeypatch.setattr(explain_stage, "QUOTE_BOUNDS", bounds)
    assert text in explain_stage._instructions({"bounds": {"lines": 200, "chars": 8000}})


# -- command line: sentences printed by a command -------------------------

def _scan_with_changed_files(tmp_path, changed):
    out = tmp_path / "scan"
    (out / "results").mkdir(parents=True)
    manifest = [{"path": "f%d.py" % i, "bytes": 1000} for i in range(4)]
    (out / "inventory.json").write_text(json.dumps({"manifest": manifest}), encoding="utf-8")
    (out / "results" / "extract.cache.json").write_text(
        json.dumps({"changed": changed, "cached_files": 0, "units": []}), encoding="utf-8")
    return out


@pytest.mark.parametrize("changed,phrase", [
    ([], "for 0 files ("),
    (["f0.py"], "for 1 file ("),
    (["f0.py", "f1.py"], "for 2 files ("),
])
def test_cost_band_line_names_its_files_by_count(tmp_path, capsys, changed, phrase):
    cli._print_cost_band(_scan_with_changed_files(tmp_path, changed), {})
    assert phrase in capsys.readouterr().out


def test_cost_band_roles_line_reads_one_token_per_job_in_the_singular(
        tmp_path, capsys, monkeypatch):
    _one_token_calibration(monkeypatch)
    monkeypatch.setattr(est, "predict_delta_roles_jobs",
                        lambda changed, baseline: {"low": 1, "high": 2, "basis": "b"})
    cli._print_cost_band(_scan_with_changed_files(tmp_path, ["f0.py"]), {},
                         baseline=tmp_path / "none")
    assert "(3.00 / 1.00 token per job)" in capsys.readouterr().out


def _merge_args(tmp_path, cluster):
    return types.SimpleNamespace(scan=str(tmp_path / "scan"), repo=str(tmp_path),
                                 cluster=cluster)


def _write_duplication(tmp_path, clusters):
    results = tmp_path / "scan" / "results"
    results.mkdir(parents=True)
    (results / "duplication.json").write_text(json.dumps({"clusters": clusters}),
                                              encoding="utf-8")


@pytest.mark.parametrize("n,text", [
    (0, "(0 clusters in this scan)"),
    (1, "(1 cluster in this scan)"),
    (2, "(2 clusters in this scan)"),
])
def test_merge_unknown_cluster_refusal_names_the_scan_clusters_by_count(
        tmp_path, capsys, n, text):
    _write_duplication(tmp_path, [{"id": "other%d" % i, "members": []} for i in range(n)])
    assert cli._cmd_merge(_merge_args(tmp_path, "dup001")) == cli.EXIT_ERROR
    assert text in capsys.readouterr().out


@pytest.mark.parametrize("n,text", [
    (1, "(1 unit describing one code site)"),
    (2, "(2 units describing one code site)"),
])
def test_merge_same_site_refusal_names_its_units_by_count(tmp_path, capsys, n, text):
    members = [{"file": "a.py", "line": 3, "anchor": "a.py::f%d" % i} for i in range(n)]
    _write_duplication(tmp_path, [{"id": "dup001", "members": members}])
    assert cli._cmd_merge(_merge_args(tmp_path, "dup001")) == cli.EXIT_ERROR
    assert text in capsys.readouterr().out


@pytest.mark.parametrize("n,noun", [(0, "edited members"), (1, "edited member"),
                                    (2, "edited members")])
def test_member_compile_gate_evidence_names_edited_members_by_count(n, noun):
    assert cli._jsp_gate_evidence("javac", n) == "javac exit 0 over %d %s" % (n, noun)


@pytest.mark.parametrize("n,noun", [(0, "sites"), (1, "site"), (2, "sites")])
def test_jsp_proof_step_names_its_sites_by_count(n, noun):
    assert cli._jsp_sites_evidence(n, 7) == (
        "%d %s · a 7-line block identical across every copy" % (n, noun))


@pytest.mark.parametrize("pages,members,edited", [
    ("two pages", (("webapp/accounts/a.jsp", 3), ("webapp/accounts/b.jsp", 4)), "2 edited members"),
    ("one page", (("webapp/twice.jsp", 2), ("webapp/twice.jsp", 8)), "1 edited member"),
], ids=["two pages", "one page"])
def test_a_jsp_merge_report_counts_its_sites_and_edited_members(tmp_path, capsys, pages,
                                                                members, edited):
    """A JSP merge run through the command line writes its proof steps' evidence with each noun agreeing with its count.

    Two copies on two pages edit two members; two copies on one page edit
    one, where the report reads "1 edited member". Either way the copies
    are two sites.
    """
    import re
    import sys
    import test_merge_jsp as jsp

    repo = tmp_path / "repo"
    if pages == "two pages":
        repo = jsp.jsp_repo(tmp_path)
    else:
        (repo / "webapp").mkdir(parents=True)
        (repo / "webapp" / "twice.jsp").write_bytes(
            b"<%-- top --%>\n" + jsp.BLOCK + b"<div>middle, long enough to separate</div>\n"
            + jsp.BLOCK + b"<div>bottom</div>\n")
    scan = tmp_path / "scan"
    (scan / "results").mkdir(parents=True)
    (scan / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [jsp.cluster(list(members))], "unanchored": [], "too_short": [],
                    "stats": {}}), encoding="utf-8")
    gate = tmp_path / "gate.py"
    gate.write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
    rc = cli.main(["merge", "--demo", "--scan", str(scan), "--repo", str(repo),
                   "--cluster", "dupJ1", "--webroot", "webapp",
                   "--jsp-compile-gate", f'"{sys.executable}" "{gate}"'])
    assert rc == 0, capsys.readouterr().out
    report = (scan / "merge-dupJ1" / "merge-report.html").read_text(encoding="utf-8")
    assert re.search(r"exit 0 over " + edited + r"(?![s(])", report), report
    assert re.search(r"\b2 sites · a \d+-line block identical across every copy", report), report


@pytest.mark.parametrize("n,noun", [(0, "samples"), (1, "sample"), (2, "samples")])
def test_pinned_samples_evidence_names_its_samples_by_count(n, noun):
    assert cli._pinned_samples_evidence(n, "agreement", "t.py") == (
        "%d pinned %s · agreement · t.py" % (n, noun))


@pytest.mark.parametrize("n,noun", [(0, "calls"), (1, "call"), (2, "calls")])
def test_pinned_calls_line_names_its_calls_by_count(n, noun):
    assert cli._pinned_calls_line("a.py", "f", n) == (
        "  a.py::f behaves as it did — %d pinned %s, green before and after" % (n, noun))


class _Built(tuple):
    """What build_cockpit_html returns: the page, the runs, the events, and a portal verdict."""
    portal_error = None


@pytest.mark.parametrize("runs,events,text", [
    (1, 1, "(1 run, 1 event)"),
    (2, 2, "(2 runs, 2 events)"),
    (0, 0, "no scan runs"),
])
def test_cockpit_written_line_names_runs_and_events_by_count(
        tmp_path, capsys, monkeypatch, runs, events, text):
    built = _Built(("<html></html>", [{"name": "r%d" % i} for i in range(runs)],
                    [{}] * events))
    monkeypatch.setattr(cli, "build_cockpit_html", lambda *a, **k: built)
    args = types.SimpleNamespace(runs=str(tmp_path), out=str(tmp_path / "c.html"))
    cli._cmd_cockpit(args)
    assert text in capsys.readouterr().out


@pytest.mark.parametrize("n,noun", [(1, "family"), (2, "families")])
def test_library_vocabulary_detail_names_its_families_by_count(tmp_path, n, noun):
    run_dir = tmp_path / "r"
    run_dir.mkdir()
    (run_dir / "scan.json").write_text("{}", encoding="utf-8")
    vocab = {"fam%d" % i: [] for i in range(n)}
    runs = [{"name": "r", "scan_meta": {"config": {"vocabulary": vocab}}}]
    [asset] = cli._library_assets(tmp_path, runs, repo_root=tmp_path / "empty")
    assert asset["detail"].startswith("%d hand-declared vocabulary %s the scan" % (n, noun))


@pytest.mark.parametrize("n,text", [
    (1, "warning: journal.jsonl: 1 line could not be read as a record"),
    (2, "warning: journal.jsonl: 2 lines could not be read as a record"),
])
def test_unparsed_warning_names_its_lines_by_count(capsys, n, text):
    cli._warn_unparsed("journal.jsonl", [(i + 1, "not_json") for i in range(n)])
    assert text in capsys.readouterr().out


def test_carry_from_baseline_names_one_waiting_unit_in_the_singular(tmp_path, capsys):
    from test_ratify_carry import UNCHANGED, delta_draft, make_runs
    base, delta = make_runs(tmp_path)
    units = [u for u in delta_draft()["units"] if u["anchor"] != "new.py::fresh_helper"]
    (delta / "map" / "draft_map.json").write_text(
        json.dumps({**delta_draft(), "units": units}), encoding="utf-8")
    assert cli._carry_from_baseline(delta, base, overwrite=True) == 0
    assert "1 unit still awaits a human ruling" in capsys.readouterr().out


def test_carry_from_baseline_names_two_waiting_units_in_the_plural(tmp_path, capsys):
    from test_ratify_carry import make_runs
    base, delta = make_runs(tmp_path)
    assert cli._carry_from_baseline(delta, base, overwrite=True) == 0
    assert "2 units still await a human ruling" in capsys.readouterr().out


@pytest.mark.parametrize("n,noun", [(0, "records"), (1, "record"), (2, "records")])
def test_merge_status_carry_names_its_records_by_count(tmp_path, capsys, monkeypatch, n, noun):
    from ambitgraph import merge as mg
    monkeypatch.setattr(mg, "carry_merges", lambda *a, **k: {
        "clusters": [{"member_anchors": ["a%d" % i]} for i in range(n)]})
    out_scan = tmp_path / "scan"
    (out_scan / "map").mkdir(parents=True)
    (out_scan / "results").mkdir()
    (out_scan / "results" / "duplication.json").write_text("{}", encoding="utf-8")
    baseline = tmp_path / "base"
    (baseline / "map").mkdir(parents=True)
    (baseline / "map" / "merged_map.json").write_text(
        json.dumps({"clusters": [{"member_anchors": ["z"]}]}), encoding="utf-8")
    cli._carry_merges_from_baseline(out_scan, baseline)
    assert ": %d %s — matched by member anchors" % (n, noun) in capsys.readouterr().out


@pytest.mark.parametrize("n,noun", [(1, "anchor"), (2, "anchors")])
def test_landed_receipt_line_names_its_member_anchors_by_count(
        tmp_path, capsys, monkeypatch, n, noun):
    from ambitgraph import merge as mg
    anchors = ["a.py::f%d" % i for i in range(n)]
    receipt = {"client_commit": "c", "deployed_tip": "d", "verified_by": "v"}
    monkeypatch.setattr(mg, "record_landed", lambda *a, **k: {
        "ok": True, "overwritten": False, "map": {}, "anchor_count": n,
        "record": {"landed_receipt": receipt, "member_anchors": anchors}})
    scan = tmp_path / "scan"
    (scan / "map").mkdir(parents=True)
    (scan / "map" / "merged_map.json").write_text("{}", encoding="utf-8")
    args = types.SimpleNamespace(scan=str(scan), cluster="dup001", client_commit="c",
                                 deployed_tip="d", verified_by="v", note=None, force=False)
    assert cli._cmd_record_landed(args) == 0
    assert "(%d member %s: " % (n, noun) in capsys.readouterr().out


@pytest.mark.parametrize("n,noun", [(1, "finding"), (2, "findings")])
def test_accept_all_pin_line_names_its_findings_by_count(
        tmp_path, capsys, monkeypatch, n, noun):
    manifest = {}
    monkeypatch.setattr(cli, "_accepted_findings", lambda out, ratified: [{"id": "f"}] * n)
    monkeypatch.setattr(cli.tk, "load_manifest", lambda p: manifest)
    monkeypatch.setattr(cli.tk, "accepted_set_task", lambda *a: {"id": "t1"})
    monkeypatch.setattr(cli.tk, "upsert_accepted_task", lambda m, t: t)
    monkeypatch.setattr(cli.tk, "save_manifest", lambda p, m: None)
    out = tmp_path / "scan"
    out.mkdir()
    assert cli._pin_accepted_task(out, {}, str(tmp_path / "tasks.json")) == 0
    assert "pinned t1 — %d accepted %s for the IDE chat" % (n, noun) in capsys.readouterr().out


@pytest.mark.parametrize("n,noun", [(0, "groups"), (1, "group"), (2, "groups")])
def test_portal_check_names_its_groups_by_count(capsys, monkeypatch, n, noun):
    monkeypatch.setattr(cli.pt, "load_portal", lambda path: types.SimpleNamespace(
        v=1, groups=[object()] * n))
    assert cli.main(["portal", "check", "--portal", "portal.json"]) == 0
    assert capsys.readouterr().out.strip() == "portal.json OK: v1, %d %s" % (n, noun)


@pytest.mark.parametrize("n,units,methods,edges,tables", [
    (1, "unit", "method", "include edge", "table"),
    (2, "units", "methods", "include edges", "tables"),
])
def test_codelib_export_line_names_every_total_by_count(
        tmp_path, capsys, monkeypatch, n, units, methods, edges, tables):
    from ambitgraph import codelib
    totals = {"units": n, "methods": n, "include_edges": n, "tables": n}
    monkeypatch.setattr(codelib, "write_codelib_export", lambda scan, out: {"totals": totals})
    args = types.SimpleNamespace(codelib_cmd="export", scan=str(tmp_path), out="x.json")
    assert cli._cmd_codelib(args) == 0
    assert capsys.readouterr().out.strip() == (
        "codelib export: %d %s, %d %s, %d %s, %d %s -> x.json"
        % (n, units, n, methods, n, edges, n, tables))
