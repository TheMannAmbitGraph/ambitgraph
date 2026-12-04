"""A deterministic ($0) scan — inventory.json + results/symbols.json +
results/edges.json, no map/draft_map.json because no LLM stage ran — must be
visible to the Cockpit, so the engine's own self-scan renders even though
it carries no map.

Discovery has a second door for it, never a fabricated map: a child with a
loadable symbols plane and no map is a DETERMINISTIC run — loaded
through the same fail-closed seam, rendered on Overview as an honest card
(files and symbols measured, "free plane only", nothing to ratify), fed
to the Code library screen exactly like any run carrying symbols, and
never counted where a count means units or queue. A child with NEITHER
artifact is still skipped as before.

Every run here is produced by the REAL CLI (`ambit scan --deterministic`),
never a hand-built fixture, so the loaders under test read exactly what the
CLI writes.
"""
import json
from pathlib import Path

from ambitgraph.cli import build_cockpit_html, load_cockpit_runs, main
from test_cli import completed_scan_dir


def _deterministic_run(mini_repo, runs_dir, name="run-det"):
    out = runs_dir / name
    rc = main(["scan", str(mini_repo), "--deterministic", "--out", str(out)])
    assert rc == 0
    assert (out / "results" / "symbols.json").exists()
    assert not (out / "map" / "draft_map.json").exists()
    return out


def _mixed_runs_dir(mini_repo, tmp_path, units_fixture):
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    done = completed_scan_dir(mini_repo, tmp_path / "scanbase", units_fixture)
    done.rename(runs_dir / "run-done")
    _deterministic_run(mini_repo, runs_dir)
    return runs_dir


def _canon(tmp_path):
    """The Library's canon root for a build: an empty folder of the test's own,
    so the page never reads the agent-instruction or README files of the
    checkout the suite runs in."""
    return tmp_path / "canon"


def _section(html: str, name: str) -> str:
    marker = f'<section data-screen="{name}"'
    start = html.index(marker)
    rest = html[start + len(marker):]
    nxt = rest.find('<section data-screen="')
    return rest if nxt == -1 else rest[:nxt]


# --- discovery -------------------------------------------------------------

def test_deterministic_run_is_discovered_not_skipped(mini_repo, no_git,
                                                     tmp_path):
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    _deterministic_run(mini_repo, runs_dir)
    runs = load_cockpit_runs(runs_dir)
    assert [r["name"] for r in runs] == ["run-det"]
    r = runs[0]
    assert r.get("deterministic") is True
    assert "error" not in r
    assert r["draft"] is None
    assert r["symbols"] and isinstance(r["symbols"].get("files"), list)
    assert r["queue_size"] == 0


def test_child_with_neither_map_nor_symbols_is_still_skipped(tmp_path):
    runs_dir = tmp_path / "runs"
    (runs_dir / "not-a-run").mkdir(parents=True)
    (runs_dir / "not-a-run" / "README.md").write_text("hi", encoding="utf-8")
    assert load_cockpit_runs(runs_dir) == []


def test_corrupt_symbols_on_a_deterministic_run_is_a_damaged_card_not_an_abort(
        mini_repo, no_git, tmp_path):
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    out = _deterministic_run(mini_repo, runs_dir)
    (out / "results" / "symbols.json").write_text("{not json", encoding="utf-8")
    runs = load_cockpit_runs(runs_dir)
    assert len(runs) == 1
    assert "error" in runs[0]
    assert "symbols.json" in runs[0]["error"]


# --- the cockpit builds and renders it honestly ----------------------------

def test_deterministic_only_runs_dir_builds_a_cockpit(mini_repo, no_git,
                                                      tmp_path):
    # a runs folder holding only a $0 self-scan, nothing else
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    _deterministic_run(mini_repo, runs_dir)
    out = tmp_path / "cockpit.html"
    rc = main(["cockpit", "--runs", str(runs_dir), "--out", str(out)])
    assert rc == 0
    assert out.exists()


def test_overview_card_says_free_plane_only_with_measured_counts(
        mini_repo, no_git, tmp_path, units_fixture):
    runs_dir = _mixed_runs_dir(mini_repo, tmp_path, units_fixture)
    html, runs, _ = build_cockpit_html(runs_dir, repo_root=_canon(tmp_path))
    ov = _section(html, "overview")
    assert 'data-run-card="run-det"' in ov
    card = ov.split('data-run-card="run-det"')[1].split("</div></div>")[0]
    assert "free plane only" in card
    det = next(r for r in runs if r["name"] == "run-det")
    n_files = len(det["symbols"]["files"])
    assert n_files > 0
    assert str(n_files) in card
    assert "in duplicate clusters" not in card
    assert "units need your ruling" not in card


def test_deterministic_run_never_enters_the_ratify_queue(
        mini_repo, no_git, tmp_path, units_fixture):
    runs_dir = _mixed_runs_dir(mini_repo, tmp_path, units_fixture)
    html, runs, _ = build_cockpit_html(runs_dir, repo_root=_canon(tmp_path))
    det = next(r for r in runs if r["name"] == "run-det")
    assert det["queue_size"] == 0
    ratify = _section(html, "audits-ratify")
    assert "run-det" not in ratify


def test_deterministic_run_feeds_the_code_library_screen(
        mini_repo, no_git, tmp_path):
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    _deterministic_run(mini_repo, runs_dir)
    html, runs, _ = build_cockpit_html(runs_dir, repo_root=_canon(tmp_path))
    assert 'data-screen="audits-library"' in html
    lib = _section(html, "audits-library")
    assert "run-det" in lib


def test_runs_pill_counts_it_and_the_honesty_line_names_the_plane(
        mini_repo, no_git, tmp_path, units_fixture):
    runs_dir = _mixed_runs_dir(mini_repo, tmp_path, units_fixture)
    html, runs, _ = build_cockpit_html(runs_dir, repo_root=_canon(tmp_path))
    assert len(runs) == 2
    assert "2 runs" in html
    ov = _section(html, "overview")
    assert "1 deterministic" in ov


def test_completed_only_runs_dir_carries_no_deterministic_marker(
        mini_repo, no_git, tmp_path, units_fixture):
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    done = completed_scan_dir(mini_repo, tmp_path / "scanbase", units_fixture)
    done.rename(runs_dir / "run-done")
    html, runs, _ = build_cockpit_html(runs_dir, repo_root=_canon(tmp_path))
    assert not any(r.get("deterministic") for r in runs)
    assert "free plane only" not in html
    assert "deterministic" not in _section(html, "overview")


# --- deterministic runs: no fabricated findings, no collapsed repos ------
# (a) the Scans screen must never print measured zeros ("no duplicate
#     clusters at the configured threshold", "no structural families for
#     this run") for a run that never ran clustering — the same guard the
#     Ratify screen applies;
# (b) draft.repo is None by design for a deterministic run, so a site that
#     read the run's repo from it would collapse distinct-repo self-scans
#     into one Code-library board and lose their names. Every site asks one
#     accessor for a run's repo instead.

def test_scans_screen_never_fabricates_findings_for_a_deterministic_run(
        mini_repo, no_git, tmp_path, units_fixture):
    runs_dir = _mixed_runs_dir(mini_repo, tmp_path, units_fixture)
    html, runs, _ = build_cockpit_html(runs_dir, repo_root=_canon(tmp_path))
    scans = _section(html, "audits-scans")
    assert 'data-panel="audits.scans.findings.run-det"' not in scans
    assert 'data-panel="audits.scans.families.run-det"' not in scans
    # the honest inventory card still lists it there
    assert 'data-run-card="run-det"' in scans


def test_two_deterministic_runs_over_different_repos_keep_their_repos(
        mini_repo, no_git, tmp_path):
    import shutil
    other = tmp_path / "other-repo"
    shutil.copytree(mini_repo, other)
    (other / "extra_module.py").write_text("def only_here():\n    return 1\n",
                                           encoding="utf-8")
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    _deterministic_run(mini_repo, runs_dir, name="run-det-a")
    out_b = runs_dir / "run-det-b"
    assert main(["scan", str(other), "--deterministic", "--out",
                 str(out_b)]) == 0
    html, runs, _ = build_cockpit_html(runs_dir, repo_root=_canon(tmp_path))
    lib = _section(html, "audits-library")
    # two distinct repos -> both names present in the library, never one
    # collapsed board under an empty repo key
    assert Path(mini_repo).name in lib
    assert "other-repo" in lib
    from ambitgraph.shell import _run_repo
    by = {r["name"]: r for r in runs}
    assert _run_repo(by["run-det-a"]).replace("\\", "/").endswith(
        Path(mini_repo).name)
    assert _run_repo(by["run-det-b"]).replace("\\", "/").endswith("other-repo")
