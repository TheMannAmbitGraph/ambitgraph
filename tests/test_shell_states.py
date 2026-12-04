"""States and envelopes: the first-run empty state, the damaged-run error
state, and the scale caps. The surface half only: these are the contracts
the CLI loader's no-runs branch and damaged-run detection feed.
"""
from test_shell import run_fixture, shell_html

from ambitgraph.shell import build_shell


# --- first-run empty state ------------------------------------------------

def test_zero_runs_renders_a_welcome_that_says_exactly_what_to_do():
    html = build_shell([], None, [], [])
    assert 'data-panel="overview.welcome"' in html
    for needle in ("ambit scan", "ambit cockpit --runs",
                   "no scan runs on this disk yet"):
        assert needle in html, needle
    # the welcome replaces the runs block — never both
    assert 'data-panel="overview.runs"' not in html


def test_the_welcome_scan_command_runs_as_printed():
    # no document or shipped file carries a vocabulary file, so the first
    # step's command names none, and the welcome's first line reads once
    html = build_shell([], None, [], [])
    welcome = html.split('data-panel="overview.welcome"', 1)[1]
    welcome = welcome.split("data-panel=", 1)[0]
    assert "<code>ambit scan &lt;repo&gt; --out scans/myrepo</code>" in welcome
    assert "--vocab" not in welcome
    assert ("no scan runs on this disk yet — this page is waiting for its "
            "first audit.") in welcome


def test_zero_runs_keeps_every_screen_and_tile_honest():
    html = build_shell([], None, [], [])
    assert 'data-screen="audits-scans"' in html      # IA stays whole
    assert "0 runs" in html                          # tiles tell the truth


# --- damaged-run error state (surface contract for the loader) ------------

def test_damaged_run_renders_an_honest_error_card():
    bad = {"name": "run-broken", "error": "draft_map.json is not valid "
                                          "JSON (line 3)"}
    html = build_shell([run_fixture("run-ok"), bad], None, [], [])
    assert 'data-run-error="run-broken"' in html
    assert "could not be read" in html
    assert "draft_map.json is not valid JSON" in html
    # damaged runs never leak into the audit surfaces or the tile counts
    assert 'data-panel="audits.scans.findings.run-broken"' not in html
    hero_zone = html[html.index('data-screen="audits-scans"'):
                     html.index('data-panel="audits.scans.runs"')]
    assert "1 run" in hero_zone and "2 runs" not in hero_zone


# --- scale caps, honest (never a silent truncation) -----------------------

def _big_run(n_findings=45, n_fams=80):
    r = run_fixture("run-big")
    clusters = []
    for i in range(n_findings):
        clusters.append({
            "id": f"dup{i:03d}", "size": 2, "medoid": f"f{i}.py::a",
            "mean_similarity": 0.9, "mean_drift": 0.0,
            "members": [
                {"anchor": f"f{i}.py::a", "file": f"f{i}.py", "line": 1,
                 "drift": 0.0},
                {"anchor": f"g{i}.py::a", "file": f"g{i}.py", "line": 1,
                 "drift": 0.0}]})
    r["duplication"] = {"clusters": clusters, "unanchored": [],
                        "too_short": [],
                        "stats": {"units_total": 200,
                                  "units_with_snippets": 200,
                                  "units_in_clusters": 90,
                                  "clusters": n_findings,
                                  "duplication_rate": 0.45,
                                  "capped_shingles": 0}}
    r["draft"]["families"] = [{"name": f"fam-{i}", "members": [f"m{i}"]}
                              for i in range(n_fams)]
    return r


def test_findings_list_caps_with_an_honest_note():
    html = shell_html(runs=[_big_run()])
    scans = html[html.index('data-screen="audits-scans"'):
                 html.index('data-screen="audits-ratify"')]
    assert scans.count('class="finding"') == 30
    assert "showing the 30 highest-severity of 45 findings" in scans
    assert "the full list rides the run" in scans


def test_families_list_caps_with_an_honest_note():
    html = shell_html(runs=[_big_run()])
    scans = html[html.index('data-screen="audits-scans"'):
                 html.index('data-screen="audits-ratify"')]
    assert scans.count('class="fam"') == 60
    assert "showing the 60 largest of 80 families" in scans


def test_small_runs_never_show_cap_notes():
    html = shell_html(runs=[run_fixture("run-s")])
    assert "highest-severity of" not in html
    assert "largest of" not in html


def test_topbar_pill_pluralizes():
    # a single run reads "1 run", never "1 runs"; the pill joins its parts
    # with the page's '·'
    html = build_shell([run_fixture("only")], None, [], [])
    assert "1 run · local disk" in html
    two = build_shell([run_fixture("a"), run_fixture("b")], None, [], [])
    assert "2 runs · local disk" in two


# --- mobile: wide tables scroll inside themselves -------------------------

def test_tables_scroll_inside_their_container_on_narrow_screens():
    # Wide tables scroll inside their own box, so at a 390px viewport a wide
    # table never drags the whole page sideways — the page never scrolls
    # horizontally. The assert is table-specific: the rail's own
    # overflow-x:auto would let a looser assert pass vacuously.
    from ambitgraph.shell import _SHELL_CSS
    flat = _SHELL_CSS.replace(" ", "")
    assert "table{display:block;overflow-x:auto" in flat
