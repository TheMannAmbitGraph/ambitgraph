"""Pins for four edges of the explain stage.

  1. A cached answer whose own `uid` disagrees with the cache key it is filed
     under is refused once, as one `shape` row naming the cache key, and none
     of its lines is accepted or checked as the other unit's.

  2. The cost band carries the explain stage's UNMEASURED row only when the
     run's explain capture is on: `estimate_scan(..., explain=True)` adds it,
     `ambit estimate` passes the config's `explain_capture`, and the scan's
     cost-band line for the first paid stage still names the explain stage.

  3. A capture artifact that contradicts itself is refused with an error
     the command line reports: `CaptureRefused` is a `ValueError`, and both
     `ambit scan` and `ambit harvest explain` print a line starting
     "error: " and return the error exit code instead of raising.

  4. A durable-cache write that fails is recorded in the carried file under
     `cache_not_written` with only the system's reason, never a path; the
     scan still completes, and with no failure the field is absent.

Nothing here skips. Each refusal carries a witness that the same thing is
accepted when it is well-formed, so a refusal cannot pass merely because
nothing is ever accepted.
"""
import json

import pytest

from ambitgraph import cli, estimate, explain_stage
from test_explain_definitions import (
    FIXTURE_REPO, _carried_of, _def_key, _explained_keys, _explained_line,
    _file_answer, _scan, _sha1_of, _write_repo)

A_UID = "app/cases.py"
B_UID = "app/overloads.py"
GOOD_LINE = "returns the stored value for the caller"
SHAPE_DETAIL = "uid disagrees with its key"


# ---------------------------------------------------------------------------
# a cached entry whose uid disagrees with its key
# ---------------------------------------------------------------------------

def _cache_entry(uid, sha1, key, line=GOOD_LINE):
    """One cached answer carrying definition lines only, no file fields.

    @param uid: the unit the entry says it belongs to (str)
    @param sha1: the sha1 the entry records (str)
    @param key: the definition key of its one line (str)
    @param line: the line's text (str)
    @return: the cache entry (dict)
    """
    return {"uid": uid, "sha1": sha1, "definitions": [{"key": key, "line": line}]}


def _harvest_cache(out, cache):
    """Harvest nothing fresh over the run's graph with a hand-built cache.

    @param out: the scanned run directory (pathlib.Path)
    @param cache: unit -> cached answer (dict)
    @return: the results file's content (dict)
    """
    graph = explain_stage.graph_from_run(str(out))
    return explain_stage.harvest([], graph, cache=cache)


def _shape_rows_for(result, uid):
    """Every refused-definition row of one unit.

    @param result: a harvest result (dict)
    @param uid: the unit (str)
    @return: the rows (list of dict)
    """
    # keeps the invalid rows whose unit is the one asked about
    return [row for row in result["definitions"]["invalid"] if row.get("uid") == uid]


def test_a_cached_entry_filed_under_its_own_key_is_accepted_for_both_units(tmp_path, no_git):
    """The witness for the refusals below: an entry whose uid matches the key
    it is filed under has its line accepted, for either unit."""
    out = _scan(FIXTURE_REPO, tmp_path / "run")
    key_a = _def_key(out, A_UID, "undocumented_case")
    key_b = _def_key(out, B_UID, "handle", scope="Second")
    cache = {
        A_UID: _cache_entry(A_UID, _sha1_of(out, A_UID), key_a),
        B_UID: _cache_entry(B_UID, _sha1_of(out, B_UID), key_b),
    }
    result = _harvest_cache(out, cache)
    assert _explained_line(result, A_UID, key_a) == GOOD_LINE, (
        "a well-formed cached line for the first unit was not accepted: "
        + repr(result["definitions"]["invalid"]))
    assert _explained_line(result, B_UID, key_b) == GOOD_LINE, (
        "a well-formed cached line for the second unit was not accepted: "
        + repr(result["definitions"]["invalid"]))


def test_a_cached_entry_filed_under_another_units_key_has_its_lines_refused_once_as_shape(
        tmp_path, no_git):
    """An entry filed under unit A that says it belongs to unit B, holding a
    key that is asked in A, is refused once as shape under A and its line is
    accepted under neither unit."""
    out = _scan(FIXTURE_REPO, tmp_path / "run")
    key_a = _def_key(out, A_UID, "undocumented_case")
    sha1_a, sha1_b = _sha1_of(out, A_UID), _sha1_of(out, B_UID)

    witness = _harvest_cache(out, {A_UID: _cache_entry(A_UID, sha1_a, key_a)})
    assert _explained_line(witness, A_UID, key_a) == GOOD_LINE, (
        "the same line filed correctly was not accepted, so a refusal below "
        "would prove nothing")

    result = _harvest_cache(out, {A_UID: _cache_entry(B_UID, sha1_b, key_a)})
    assert _explained_line(result, A_UID, key_a) is None, (
        "a line from an entry whose uid disagrees with its key was accepted "
        "under the key it was filed under")
    assert _explained_keys(result) == set(), (
        "a mismatched entry's line was accepted under some unit: "
        + repr(result["definitions"]["explained"]))
    expected = {"uid": A_UID, "reason": "shape", "detail": SHAPE_DETAIL}
    assert _shape_rows_for(result, A_UID) == [expected], (
        "the mismatched entry was not refused exactly once as shape under "
        "its cache key: " + repr(_shape_rows_for(result, A_UID)))
    assert _shape_rows_for(result, B_UID) == [], (
        "a row names the unit the entry claimed to be: "
        + repr(_shape_rows_for(result, B_UID)))


def test_a_cached_entry_claiming_another_unit_with_that_units_key_is_refused_under_its_cache_key_only(
        tmp_path, no_git):
    """An entry filed under unit A that says it belongs to unit B, holding a
    key asked in B, is refused once as shape under A, and no refused row
    names B."""
    out = _scan(FIXTURE_REPO, tmp_path / "run")
    key_b = _def_key(out, B_UID, "handle", scope="Second")
    sha1_b = _sha1_of(out, B_UID)

    witness = _harvest_cache(out, {B_UID: _cache_entry(B_UID, sha1_b, key_b)})
    assert _explained_line(witness, B_UID, key_b) == GOOD_LINE, (
        "the same line filed under its own unit was not accepted, so a "
        "refusal below would prove nothing")

    result = _harvest_cache(out, {A_UID: _cache_entry(B_UID, sha1_b, key_b)})
    assert _explained_keys(result) == set(), (
        "a mismatched entry's line was accepted under some unit: "
        + repr(result["definitions"]["explained"]))
    expected = {"uid": A_UID, "reason": "shape", "detail": SHAPE_DETAIL}
    assert _shape_rows_for(result, A_UID) == [expected], (
        "the mismatched entry was not refused exactly once as shape under "
        "its cache key: " + repr(result["definitions"]["invalid"]))
    assert _shape_rows_for(result, B_UID) == [], (
        "a refused row names the unit the entry claimed to be: "
        + repr(_shape_rows_for(result, B_UID)))


# ---------------------------------------------------------------------------
# the explain row of the cost band follows the capture switch
# ---------------------------------------------------------------------------

CENSUS = {"files": 10, "bytes": 10_000}


def _explain_rows(band):
    """The band's rows that name the explain stage.

    @param band: an estimate_scan result (dict)
    @return: the rows (list of dict)
    """
    # keeps the rows whose stage is the explain stage
    return [row for row in band["rows"] if row.get("stage") == "explain"]


def _estimate_printed(tmp_path, capsys, config=None):
    """Run `ambit estimate` on a small repository and return what it printed.

    @param tmp_path: the test's scratch folder (pathlib.Path)
    @param capsys: pytest's output capture (object)
    @param config: the config file's JSON content, or None for no config (dict or None)
    @return: the exit code and the printed text (tuple of (int, str))
    """
    repo = _write_repo(tmp_path / "repo", {"app/worker.py": "def runs_fine():\n    return 1\n"})
    argv = ["estimate", str(repo)]
    if config is not None:
        config_path = tmp_path / "estimate-config.json"
        config_path.write_text(json.dumps(config), encoding="utf-8")
        argv += ["--config", str(config_path)]
    capsys.readouterr()
    code = cli.main(argv)
    return code, capsys.readouterr().out


def test_the_cost_band_has_no_explain_row_unless_the_explain_stage_is_asked_for():
    """Without `explain=True` the band names no explain stage; with it, exactly
    one row, carrying no figure and the unmeasured basis."""
    band = estimate.estimate_scan(CENSUS)
    assert _explain_rows(band) == [], (
        "a band priced without the explain stage still names it: "
        + repr(_explain_rows(band)))
    asked = estimate.estimate_scan(CENSUS, explain=True)
    rows = _explain_rows(asked)
    assert len(rows) == 1, "asking for the explain stage did not add exactly one row: " + repr(rows)
    assert rows[0]["low"] is None and rows[0]["high"] is None, (
        "the explain row carries a figure: " + repr(rows[0]))
    assert rows[0]["basis"] == estimate.UNMEASURED_BASIS, (
        "the explain row's basis is not the unmeasured basis: " + repr(rows[0]["basis"]))


def test_asking_for_the_explain_row_changes_no_priced_row_and_no_band_figure():
    """The explain row is outside the sum, so the priced rows and the band's
    low, mid and high are the same with and without it."""
    plain = estimate.estimate_scan(CENSUS)
    asked = estimate.estimate_scan(CENSUS, explain=True)
    assert _explain_rows(asked), "the explain row is absent, so the comparison proves nothing"
    # the rows that are not the explain row, in order
    assert [r for r in asked["rows"] if r["stage"] != "explain"] == plain["rows"], (
        "asking for the explain row changed a priced row")
    for field in ("low", "mid", "high"):
        assert asked[field] == plain[field], (
            "the band's {0} moved when the explain row was added".format(field))


def test_ambit_estimate_prints_the_unmeasured_explain_basis_only_when_the_config_turns_the_capture_on(
        tmp_path, capsys, no_git):
    """Through the command line: no explain text with the default config; the
    unmeasured basis with a config holding `explain_capture: true`."""
    code, printed = _estimate_printed(tmp_path / "off", capsys)
    assert code == 0 and "MODELED" in printed, (
        "ambit estimate printed no band at all: " + repr(printed))
    assert estimate.UNMEASURED_BASIS not in printed, (
        "ambit estimate named the explain stage with the capture off: " + repr(printed))

    code, printed = _estimate_printed(tmp_path / "on", capsys, {"explain_capture": True})
    assert code == 0 and "MODELED" in printed, (
        "ambit estimate printed no band with the capture on: " + repr(printed))
    assert estimate.UNMEASURED_BASIS in printed, (
        "ambit estimate left the explain stage unnamed with the capture on: " + repr(printed))


def test_the_scans_cost_band_names_the_unmeasured_explain_stage_at_the_first_paid_stage(
        tmp_path, capsys, no_git):
    """A scan with the capture on pauses at the explain stage and prints the
    band followed by a line naming the explain stage and its unmeasured basis."""
    repo = _write_repo(tmp_path / "repo", {"app/worker.py": "def runs_fine():\n    return 1\n"})
    config_path = tmp_path / "scan-config.json"
    config_path.write_text(json.dumps({"explain_capture": True}), encoding="utf-8")
    capsys.readouterr()
    code = cli.main(["scan", str(repo), "--out", str(tmp_path / "run"),
                     "--config", str(config_path)])
    printed = capsys.readouterr().out
    assert code == cli.EXIT_AWAITING, "the scan did not pause for the explain stage: " + repr(code)
    # the printed lines that name the explain stage's cost
    lines = [ln for ln in printed.splitlines() if "explain stage:" in ln]
    assert lines and estimate.UNMEASURED_BASIS in lines[0], (
        "no line names the explain stage with its unmeasured basis: " + repr(printed))


# ---------------------------------------------------------------------------
# a refused capture is an error the command line reports
# ---------------------------------------------------------------------------

def _contradictory_run(tmp_path, capsys):
    """Pause a capture-on scan at the explain stage, then make one capture
    record claim its leading words are found while carrying none.

    @param tmp_path: the test's scratch folder (pathlib.Path)
    @param capsys: pytest's output capture (object)
    @return: the repository, the run directory and the config file (tuple of Path)
    """
    repo = _write_repo(tmp_path / "repo", {
        "app/cases.py": (FIXTURE_REPO / "app" / "cases.py").read_text(encoding="utf-8")})
    out = tmp_path / "run"
    config_path = tmp_path / "scan-config.json"
    config_path.write_text(json.dumps({"explain_capture": True}), encoding="utf-8")
    capsys.readouterr()
    code = cli.main(["scan", str(repo), "--out", str(out), "--config", str(config_path)])
    assert code == cli.EXIT_AWAITING, "the first scan did not pause for the explain stage: " + repr(code)
    path = out / "results" / "text_capture.json"
    artifact = json.loads(path.read_text(encoding="utf-8"))
    record = next(iter(artifact["captures"].values()))
    record["leading_words_state"] = "found"
    record.pop("leading_words", None)
    path.write_text(json.dumps(artifact), encoding="utf-8")
    capsys.readouterr()
    return repo, out, config_path


def _error_lines(printed):
    """The printed lines that start with the error prefix.

    @param printed: the captured output (str)
    @return: the lines (list of str)
    """
    # keeps the lines that begin with "error: "
    return [ln for ln in printed.splitlines() if ln.startswith("error: ")]


def test_a_capture_refusal_is_a_value_error():
    """The refusal class derives from ValueError, so every handler of bad
    input catches it."""
    assert issubclass(explain_stage.CaptureRefused, ValueError), (
        "CaptureRefused is not a ValueError")


def test_ambit_scan_reports_a_self_contradicting_capture_as_an_error(tmp_path, capsys, no_git):
    """Scanning again over a capture holding a contradictory record prints an
    error line giving the reason and returns the error exit code."""
    repo, out, config_path = _contradictory_run(tmp_path, capsys)
    code = cli.main(["scan", str(repo), "--out", str(out), "--config", str(config_path)])
    printed = capsys.readouterr().out
    assert code == cli.EXIT_ERROR, "the scan did not return the error exit code: " + repr(code)
    assert _error_lines(printed), "the scan printed no line starting 'error: ': " + repr(printed)
    assert "claims" in printed, "the error line does not give the refusal's reason: " + repr(printed)


def test_ambit_harvest_explain_reports_a_self_contradicting_capture_as_an_error(
        tmp_path, capsys, no_git):
    """Harvesting a journal over a run whose capture holds a contradictory
    record prints an error line and returns the error exit code."""
    _repo, out, _config_path = _contradictory_run(tmp_path, capsys)
    key = _def_key(out, A_UID, "undocumented_case")
    answer = _file_answer(A_UID, _sha1_of(out, A_UID), definitions=[{"key": key, "line": GOOD_LINE}])
    journal = tmp_path / "journal.jsonl"
    record = {"type": "result", "label": "X0", "result": answer}
    journal.write_text(json.dumps(record) + "\n", encoding="utf-8", newline="\n")
    code = cli.main(["harvest", "explain", "--scan", str(out), "--journal", str(journal)])
    printed = capsys.readouterr().out
    assert code == cli.EXIT_ERROR, "the harvest did not return the error exit code: " + repr(code)
    assert _error_lines(printed), "the harvest printed no line starting 'error: ': " + repr(printed)
    assert "claims" in printed, "the error line does not give the refusal's reason: " + repr(printed)


# ---------------------------------------------------------------------------
# a failed cache write is recorded in the carried file
# ---------------------------------------------------------------------------

def _write_carried_with_failing_cache(tmp_path, monkeypatch, error):
    """Write a run's carried file while the durable-cache write raises.

    @param tmp_path: the test's scratch folder (pathlib.Path)
    @param monkeypatch: pytest's patcher (object)
    @param error: the exception the cache write raises (OSError)
    @return: the returned carried results and the carried file read back (tuple of dict)
    """
    repo = _write_repo(tmp_path / "repo", {"app/worker.py": "def runs_fine():\n    return 1\n"})
    out = _scan(repo, tmp_path / "run")
    graph = explain_stage.graph_from_run(str(out))

    def failing_update_cache(*args, **kwargs):
        """Raise the planted error in place of writing the cache."""
        raise error

    monkeypatch.setattr(explain_stage, "update_cache", failing_update_cache)
    returned = explain_stage.write_carried(str(out), graph)
    return returned, _carried_of(out)


def test_a_cache_write_refused_for_permission_is_recorded_with_the_systems_reason(
        tmp_path, monkeypatch, no_git):
    """A permission error on the cache write is recorded, in the returned
    results and the carried file, with the system's reason."""
    returned, on_disk = _write_carried_with_failing_cache(
        tmp_path, monkeypatch, PermissionError(13, "Permission denied"))
    expected = {"detail": "Permission denied"}
    assert returned.get("cache_not_written") == expected, (
        "the returned results do not record the failed cache write: " + repr(returned.get("cache_not_written")))
    assert on_disk.get("cache_not_written") == expected, (
        "the carried file does not record the failed cache write: " + repr(on_disk.get("cache_not_written")))


def test_a_cache_write_error_naming_a_path_is_recorded_without_the_path(
        tmp_path, monkeypatch, no_git):
    """The recorded field carries the system's reason and never the path the
    error named, nor the scratch folder holding it."""
    named = tmp_path / "maps" / "cache.json"
    returned, on_disk = _write_carried_with_failing_cache(
        tmp_path, monkeypatch, OSError(28, "No space left on device", str(named)))
    expected = {"detail": "No space left on device"}
    assert on_disk.get("cache_not_written") == expected, (
        "the carried file does not record the failed cache write: " + repr(on_disk.get("cache_not_written")))
    assert returned.get("cache_not_written") == expected, (
        "the returned results do not record the failed cache write: " + repr(returned.get("cache_not_written")))
    field_text = json.dumps(on_disk.get("cache_not_written"))
    assert str(named) not in field_text and str(tmp_path) not in field_text, (
        "the recorded field names a path: " + field_text)


def test_a_cache_write_error_with_no_reason_is_recorded_by_its_type_name(
        tmp_path, monkeypatch, no_git):
    """An error carrying no system reason is recorded under its type's name."""
    returned, on_disk = _write_carried_with_failing_cache(tmp_path, monkeypatch, OSError())
    expected = {"detail": "OSError"}
    assert returned.get("cache_not_written") == expected, (
        "the returned results do not record the failed cache write: " + repr(returned.get("cache_not_written")))
    assert on_disk.get("cache_not_written") == expected, (
        "the carried file does not record the failed cache write: " + repr(on_disk.get("cache_not_written")))


def test_a_cache_write_that_succeeds_leaves_no_cache_not_written_field(tmp_path, no_git):
    """The witness for the recordings above: with the cache write untouched
    the carried file exists and has no `cache_not_written` field."""
    repo = _write_repo(tmp_path / "repo", {"app/worker.py": "def runs_fine():\n    return 1\n"})
    out = _scan(repo, tmp_path / "run")
    graph = explain_stage.graph_from_run(str(out))
    returned = explain_stage.write_carried(str(out), graph)
    assert (out / explain_stage.CARRIED_FILE).exists(), "no carried file was written"
    assert "cache_not_written" not in returned, "the returned results carry the field with no failure"
    assert "cache_not_written" not in _carried_of(out), "the carried file carries the field with no failure"


def _explained_fixture_run(root):
    """Scan the fixture into a run under `root` whose own results file explains one definition.

    @param root: the out root holding the run directory and its durable cache (pathlib.Path)
    @return: the run directory, its graph facts and the explained key (tuple)
    """
    out = _scan(FIXTURE_REPO, root / "run")
    graph = explain_stage.graph_from_run(str(out))
    key = _def_key(out, A_UID, "undocumented_case")
    answer = _file_answer(A_UID, _sha1_of(out, A_UID), definitions=[{"key": key, "line": GOOD_LINE}])
    (out / explain_stage.RESULTS_FILE).write_text(
        json.dumps(explain_stage.harvest([answer], graph)), encoding="utf-8")
    return out, graph, key


def test_a_cache_write_failing_with_an_unexpected_error_still_writes_the_carried_file_and_raises(
        tmp_path, monkeypatch, no_git):
    """An error from the cache write that is not an OSError still propagates,
    and the carried file it leaves is the one an unbroken write leaves for the
    same run, explained lines included, with the failure recorded under the
    error's type name. The two runs sit under separate out roots, so the
    unbroken write's cache never reaches the failing one."""
    reference_run, reference_graph, key = _explained_fixture_run(tmp_path / "unbroken")
    explain_stage.write_carried(str(reference_run), reference_graph)
    unbroken = _carried_of(reference_run)
    assert _explained_line(unbroken, A_UID, key) == GOOD_LINE, (
        "the unbroken carried file explains nothing, so the equality below would prove nothing: "
        + repr(unbroken))

    out, graph, _key = _explained_fixture_run(tmp_path / "failing")
    # every scan writes a carried file; removing it leaves the call below as its only writer
    (out / explain_stage.CARRIED_FILE).unlink()

    def failing_update_cache(*args, **kwargs):
        """Raise the planted error in place of writing the cache."""
        raise ValueError("planted")

    monkeypatch.setattr(explain_stage, "update_cache", failing_update_cache)
    with pytest.raises(ValueError):
        explain_stage.write_carried(str(out), graph)
    assert (out / explain_stage.CARRIED_FILE).exists(), "no carried file was written"
    assert _carried_of(out) == {**unbroken, "cache_not_written": {"detail": "ValueError"}}, (
        "the carried file is not the unbroken one plus the field: " + repr(_carried_of(out)))


def test_an_interrupt_during_the_cache_write_leaves_no_carried_file(tmp_path, monkeypatch, no_git):
    """A carried file without the field would claim the cache write succeeded,
    so an interrupt during the cache write leaves no carried file at all."""
    repo = _write_repo(tmp_path / "repo", {"app/worker.py": "def runs_fine():\n    return 1\n"})
    out = _scan(repo, tmp_path / "run")
    graph = explain_stage.graph_from_run(str(out))
    # every scan writes a carried file; removing it leaves the call below as its only writer
    (out / explain_stage.CARRIED_FILE).unlink()

    def interrupted_update_cache(*args, **kwargs):
        """Raise a keyboard interrupt in place of writing the cache."""
        raise KeyboardInterrupt()

    monkeypatch.setattr(explain_stage, "update_cache", interrupted_update_cache)
    with pytest.raises(KeyboardInterrupt):
        explain_stage.write_carried(str(out), graph)
    assert not (out / explain_stage.CARRIED_FILE).exists(), (
        "a carried file was written although the cache write was interrupted")
