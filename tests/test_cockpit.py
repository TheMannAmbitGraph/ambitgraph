"""The Finances cost model (the standalone cockpit page is retired under
RULE ZERO — the shell owns the screens now; see test_shell.py). Dollar
figures are MODELED from MEASURED tokens; the math is pinned here."""


from ambitgraph.cockpit import estimate_cost

METER = {"stages": {
    "extract": {"output_tokens": 200_000, "total_tokens": 1_000_000},
    "roles": {"output_tokens": 100_000, "total_tokens": 500_000}}}


def test_estimate_cost_uses_stage_models():
    # extract is sonnet ($3 in / $15 out per MTok): in 800K -> $2.40,
    # out 200K -> $3.00; roles is opus ($5/$25): in 400K -> $2.00,
    # out 100K -> $2.50. Total $9.90.
    total, rows = estimate_cost(METER, {})
    assert total == 9.90
    by_stage = {r["stage"]: r for r in rows}
    assert by_stage["extract"]["cost"] == 5.40
    assert by_stage["roles"]["model"] == "opus"


def test_estimate_cost_honours_model_overrides():
    total, rows = estimate_cost(METER, {"roles": {"model": "sonnet"}})
    by_stage = {r["stage"]: r for r in rows}
    assert by_stage["roles"]["model"] == "sonnet"
    # in 400K*3 + out 100K*15 = 1.2 + 1.5 = 2.70
    assert by_stage["roles"]["cost"] == 2.70


def test_unmetered_returns_none():
    assert estimate_cost(None, {}) == (None, [])
    assert estimate_cost({"stages": {}}, {}) == (None, [])


def test_cli_cockpit_builds_the_shell(mini_repo, no_git, tmp_path,
                                      units_fixture):
    from ambitgraph.cli import main
    from test_cli import completed_scan_dir
    scan = completed_scan_dir(mini_repo, tmp_path, units_fixture)
    runs_dir = tmp_path / "allruns"
    runs_dir.mkdir()
    scan.rename(runs_dir / "myrun")
    rc = main(["cockpit", "--runs", str(runs_dir)])
    assert rc == 0
    html = (runs_dir / "cockpit.html").read_text(encoding="utf-8")
    assert 'data-run-card="myrun"' in html         # Overview
    assert 'data-screen="finances"' in html        # the shell, not a report
    assert 'data-ratify="myrun"' in html           # Rule Zero: v2 = a screen
    assert "AmbitGraph" in html
