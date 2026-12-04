"""Fail-closed cockpit loading.

`_cmd_cockpit` reads each run's map/draft_map.json and its artifacts --
duplication.json, suggest.json, ratified_map.json, merged_map.json,
meter.json, scan.json, delta.json, extract.json and budget.json. ONE
corrupt artifact anywhere under --runs yields one honest damaged run
`{"name": ..., "error": "..."}`, which shell.py renders in its
`overview.damaged` panel, instead of aborting the WHOLE cockpit build —
every healthy run in the same directory still renders, and the damaged run
is left out of the run counts. Reuses the `completed_scan_dir` fixture
helper from test_cli.py (and the mini_repo / no_git / units_fixture
fixtures from conftest.py) rather than inventing a parallel fixture idiom.
"""
from ambitgraph.cli import EXIT_ERROR, main
from test_cli import completed_scan_dir


def _two_run_dir(mini_repo, tmp_path, units_fixture):
    """Two healthy completed scan runs under one --runs directory."""
    runs_dir = tmp_path / "allruns"
    runs_dir.mkdir()
    base_a = tmp_path / "base-a"
    base_a.mkdir()
    base_b = tmp_path / "base-b"
    base_b.mkdir()
    out_a = completed_scan_dir(mini_repo, base_a, units_fixture)
    out_a.rename(runs_dir / "run-ok")
    out_b = completed_scan_dir(mini_repo, base_b, units_fixture)
    out_b.rename(runs_dir / "run-ok-2")
    return runs_dir


# --- the healthy path: every run renders, no damaged block -----------------

def test_two_healthy_runs_build_normally_no_damaged_block(
        mini_repo, no_git, tmp_path, units_fixture):
    runs_dir = _two_run_dir(mini_repo, tmp_path, units_fixture)
    rc = main(["cockpit", "--runs", str(runs_dir),
              "--out", str(tmp_path / "cockpit.html")])
    assert rc == 0
    html = (tmp_path / "cockpit.html").read_text(encoding="utf-8")
    assert 'data-run-card="run-ok"' in html
    assert 'data-run-card="run-ok-2"' in html
    assert "data-run-error" not in html


def test_zero_candidate_runs_still_refuses_cleanly(tmp_path, capsys):
    # a dir with NO map/draft_map.json anywhere is not "all damaged" -- it
    # is the "nothing to build" refusal
    runs_dir = tmp_path / "empty"
    runs_dir.mkdir()
    rc = main(["cockpit", "--runs", str(runs_dir)])
    assert rc == EXIT_ERROR
    out = capsys.readouterr().out
    assert "no scan runs" in out.lower()
    assert not (runs_dir / "cockpit.html").exists()


# --- the fail-closed class itself ------------------------------------------

def test_corrupt_draft_map_among_healthy_runs_still_builds(
        mini_repo, no_git, tmp_path, units_fixture):
    runs_dir = _two_run_dir(mini_repo, tmp_path, units_fixture)
    (runs_dir / "run-ok-2" / "map" / "draft_map.json").write_text(
        "{not valid json", encoding="utf-8")
    rc = main(["cockpit", "--runs", str(runs_dir),
              "--out", str(tmp_path / "cockpit.html")])
    assert rc == 0
    html = (tmp_path / "cockpit.html").read_text(encoding="utf-8")
    assert 'data-run-card="run-ok"' in html             # healthy run renders
    assert 'data-run-error="run-ok-2"' in html           # damaged, honestly
    assert "draft_map.json" in html                      # names the file
    assert "1 run · local disk" in html             # damaged excluded from counts


def test_corrupt_duplication_json_among_healthy_runs_still_builds(
        mini_repo, no_git, tmp_path, units_fixture):
    runs_dir = _two_run_dir(mini_repo, tmp_path, units_fixture)
    (runs_dir / "run-ok-2" / "results" / "duplication.json").write_text(
        "not json at all", encoding="utf-8")
    rc = main(["cockpit", "--runs", str(runs_dir),
              "--out", str(tmp_path / "cockpit.html")])
    assert rc == 0
    html = (tmp_path / "cockpit.html").read_text(encoding="utf-8")
    assert 'data-run-card="run-ok"' in html
    assert 'data-run-error="run-ok-2"' in html
    assert "duplication.json" in html
    assert "1 run · local disk" in html


def test_all_runs_corrupt_still_builds_and_renders_every_damaged_card(
        mini_repo, no_git, tmp_path, units_fixture):
    runs_dir = _two_run_dir(mini_repo, tmp_path, units_fixture)
    (runs_dir / "run-ok" / "map" / "draft_map.json").write_text(
        "{broken one", encoding="utf-8")
    (runs_dir / "run-ok-2" / "map" / "draft_map.json").write_text(
        "{broken two", encoding="utf-8")
    rc = main(["cockpit", "--runs", str(runs_dir),
              "--out", str(tmp_path / "cockpit.html")])
    assert rc == 0                                       # succeeds, not aborted
    html = (tmp_path / "cockpit.html").read_text(encoding="utf-8")
    assert 'data-run-error="run-ok"' in html
    assert 'data-run-error="run-ok-2"' in html
    assert "0 runs · local disk" in html            # every candidate damaged


def test_corrupt_budget_json_warns_and_still_builds(
        mini_repo, no_git, tmp_path, units_fixture, capsys):
    runs_dir = _two_run_dir(mini_repo, tmp_path, units_fixture)
    (runs_dir / "budget.json").write_text("{not json", encoding="utf-8")
    rc = main(["cockpit", "--runs", str(runs_dir),
              "--out", str(tmp_path / "cockpit.html")])
    assert rc == 0
    out = capsys.readouterr().out
    assert "warning" in out.lower() and "budget.json" in out
    html = (tmp_path / "cockpit.html").read_text(encoding="utf-8")
    assert "no budget set" in html.lower()   # corrupt budget == no budget, not a crash


# --- the module-level loader, directly -------------------------------------

def test_load_cockpit_runs_reports_a_plain_words_error_naming_the_file(
        mini_repo, no_git, tmp_path, units_fixture):
    from ambitgraph.cli import load_cockpit_runs
    runs_dir = _two_run_dir(mini_repo, tmp_path, units_fixture)
    (runs_dir / "run-ok-2" / "results" / "duplication.json").write_text(
        "not json at all", encoding="utf-8")
    runs = load_cockpit_runs(runs_dir)
    by_name = {r["name"]: r for r in runs}
    assert set(by_name) == {"run-ok", "run-ok-2"}
    assert "error" not in by_name["run-ok"]
    assert by_name["run-ok"]["draft"]["units"]           # healthy run loads fully
    assert "error" in by_name["run-ok-2"]
    assert "duplication.json" in by_name["run-ok-2"]["error"]


# --- wrong shapes, unreadable files, and the printed counts ---------------

def test_corrupt_budget_json_non_dict_warns_and_still_builds(
        mini_repo, no_git, tmp_path, units_fixture, capsys):
    # valid JSON, wrong shape: a list sails through json.loads and must not
    # explode inside _finances's budget.get(...) call and abort the build
    runs_dir = _two_run_dir(mini_repo, tmp_path, units_fixture)
    (runs_dir / "budget.json").write_text("[1, 2, 3]", encoding="utf-8")
    rc = main(["cockpit", "--runs", str(runs_dir),
              "--out", str(tmp_path / "cockpit.html")])
    assert rc == 0
    out = capsys.readouterr().out
    assert "warning" in out.lower() and "budget.json" in out
    html = (tmp_path / "cockpit.html").read_text(encoding="utf-8")
    assert "no budget set" in html.lower()


def test_draft_map_valid_json_wrong_shape_names_the_file_in_plain_words(
        mini_repo, no_git, tmp_path, units_fixture):
    # valid JSON, not a scan map at all: unguarded, this would raise a bare
    # TypeError/KeyError from deep inside queue_units/draft["units"] that
    # names no file -- the damaged card must say WHICH file, in plain words
    runs_dir = _two_run_dir(mini_repo, tmp_path, units_fixture)
    (runs_dir / "run-ok-2" / "map" / "draft_map.json").write_text(
        "[1, 2, 3]", encoding="utf-8")
    from ambitgraph.cli import load_cockpit_runs
    runs = load_cockpit_runs(runs_dir)
    by_name = {r["name"]: r for r in runs}
    assert "error" in by_name["run-ok-2"]
    assert "draft_map.json" in by_name["run-ok-2"]["error"]


def test_tasks_json_oserror_still_builds_with_warning(
        mini_repo, no_git, tmp_path, units_fixture, capsys, monkeypatch):
    # the tasks.json guard catches OSError (a locked/unreadable file) as well
    # as ValueError / json.JSONDecodeError; without it the build aborts
    import ambitgraph.cli as cli_mod
    runs_dir = _two_run_dir(mini_repo, tmp_path, units_fixture)
    (runs_dir / "tasks.json").write_text('{"tasks": []}', encoding="utf-8")

    def _raise_oserror(p):
        raise OSError("simulated: file is locked")
    monkeypatch.setattr(cli_mod.tk, "load_manifest", _raise_oserror)

    rc = main(["cockpit", "--runs", str(runs_dir),
              "--out", str(tmp_path / "cockpit.html")])
    assert rc == 0
    out = capsys.readouterr().out
    assert "warning" in out.lower() and "tasks.json" in out


def test_cmd_cockpit_print_splits_healthy_and_damaged_counts(
        mini_repo, no_git, tmp_path, units_fixture, capsys):
    runs_dir = _two_run_dir(mini_repo, tmp_path, units_fixture)
    (runs_dir / "run-ok-2" / "map" / "draft_map.json").write_text(
        "{broken", encoding="utf-8")
    rc = main(["cockpit", "--runs", str(runs_dir),
              "--out", str(tmp_path / "cockpit.html")])
    assert rc == 0
    out = capsys.readouterr().out
    assert "1 run" in out
    assert "1 could not be read" in out


def test_cmd_cockpit_print_omits_damaged_clause_when_none_damaged(
        mini_repo, no_git, tmp_path, units_fixture, capsys):
    runs_dir = _two_run_dir(mini_repo, tmp_path, units_fixture)
    rc = main(["cockpit", "--runs", str(runs_dir),
              "--out", str(tmp_path / "cockpit.html")])
    assert rc == 0
    out = capsys.readouterr().out
    assert "could not be read" not in out


def test_build_cockpit_html_returns_html_runs_events_tuple_one_load(
        mini_repo, no_git, tmp_path, units_fixture):
    # one call, one filesystem read: everything the
    # caller needs (healthz counts, print counts) comes back with it
    from ambitgraph.cli import build_cockpit_html
    runs_dir = _two_run_dir(mini_repo, tmp_path, units_fixture)
    # an empty canon root of its own: the page never reads the checkout's agent-instructions file or README.md
    result = build_cockpit_html(runs_dir, repo_root=tmp_path / "canon")
    assert len(result) == 3
    html, runs, events = result
    # no portal here, so the title is the brand alone
    assert isinstance(html, str)
    assert "<title>AmbitGraph</title>" in html
    assert {r["name"] for r in runs} == {"run-ok", "run-ok-2"}
    assert isinstance(events, list)
