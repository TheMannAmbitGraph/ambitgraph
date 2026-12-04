"""Map honesty: "described twice" is not "exists twice".

Several extraction units can describe the same code site, and a clusterer
pairs them as if they were copies: a cluster whose members all point at ONE
file:line. Two layers close the class:
  - scan side: units resolving to the same (file, line) collapse before
    fingerprinting, recorded under `same_site` (logged, never silent);
  - findings side: clusters with < 2 DISTINCT sites are not findings —
    they move to an honest scan-artifacts bucket the Map shows and counts,
    and mixed clusters count copies by distinct sites.
Existing scan artifacts are never re-clustered (cluster ids must stay
stable for merge-<id> matching) — the findings layer handles old data.
"""
import textwrap

from test_merge_jsp import jsp_repo
from test_shell import run_fixture

from ambitgraph.config import ScanConfig
from ambitgraph.duplication import build_duplication
from ambitgraph.shell import audit_findings, build_shell, same_site_artifacts


def _member(file, line, tag):
    return {"anchor": f"{file}::{tag}", "file": file, "line": line,
            "drift": 0.0}


PSEUDO = {"id": "dupP1", "size": 3, "medoid": "x/page.jsp::desc one",
          "mean_similarity": 1.0, "mean_drift": 0.0,
          "members": [_member("x/page.jsp", 7, "desc one"),
                      _member("x/page.jsp", 7, "desc two"),
                      _member("x/page.jsp", 7, "desc three")]}

MIXED = {"id": "dupM1", "size": 3, "medoid": "x/a.jsp::helper",
         "mean_similarity": 1.0, "mean_drift": 0.0,
         "members": [_member("x/a.jsp", 5, "helper"),
                     _member("x/a.jsp", 5, "helper again"),
                     _member("y/b.jsp", 9, "helper")]}

REAL = {"id": "dupR1", "size": 2, "medoid": "x/a.jsp::top",
        "mean_similarity": 1.0, "mean_drift": 0.0,
        "members": [_member("x/a.jsp", 3, "top"),
                    _member("y/b.jsp", 3, "top")]}


def honesty_run():
    r = run_fixture("run-h")
    r["duplication"] = {"clusters": [PSEUDO, MIXED, REAL],
                        "unanchored": [], "too_short": [], "stats": {}}
    return r


def test_same_site_clusters_are_not_findings():
    r = honesty_run()
    findings = audit_findings(r)
    ids = {f["id"] for f in findings}
    assert "dupP1" not in ids
    assert {"dupM1", "dupR1"} <= ids
    artifacts = same_site_artifacts(r)
    assert [a["id"] for a in artifacts] == ["dupP1"]
    assert "described" in artifacts[0]["why"]


def test_mixed_cluster_counts_distinct_sites_not_units():
    r = honesty_run()
    by_id = {f["id"]: f for f in audit_findings(r)}
    m = by_id["dupM1"]
    assert m["size"] == 2                 # 2 distinct sites, not 3 units
    assert m["spread"] == 2               # x/ and y/
    assert m["severity"] == 4             # copies × areas over DISTINCT sites
    assert m["evidence"].count("x/a.jsp:5") == 1


def test_map_screen_shows_honest_counts_and_suppression_note():
    html = build_shell([honesty_run()], None, [], [])
    # the lead is the findings total, whose parts sum
    assert "<b>2 findings</b>" in html
    # the bare id carries no F- prefix (identity continuity with Ratify's
    # bare ids); the finding-card attribute is what distinguishes a rendered
    # FINDING from a mere mention in the artifacts note
    assert 'data-finding="dupR1"' in html
    assert 'data-finding="dupM1"' in html
    assert 'data-finding="dupP1"' not in html
    # the suppression is VISIBLE, never silent
    assert "1 same-site scan artifact" in html
    assert "not copies" in html
    assert "dupP1" in html                # the id is discoverable on-screen


def test_map_screen_no_artifacts_no_note():
    r = honesty_run()
    r["duplication"]["clusters"] = [REAL]
    html = build_shell([r], None, [], [])
    assert "same-site scan artifact" not in html


# --- the honest-count predicate holds on EVERY surface ---------------------

def test_site_status_aggregates_over_described_twins():
    # a human decision recorded on the DROPPED twin must never vanish: the
    # site's status aggregates over ALL units that described it
    r = honesty_run()
    r["duplication"]["clusters"] = [MIXED]
    r["ratified"] = {"units": [
        {"anchor": "x/a.jsp::helper", "status": "deferred"},      # kept twin
        {"anchor": "x/a.jsp::helper again", "status": "disputed"},  # dropped
        {"anchor": "y/b.jsp::helper", "status": "ratified"}],
        "stats": {}}
    f = audit_findings(r)[0]
    assert f["status"] == "ruled"         # both DISTINCT SITES carry rulings


def test_leverage_sort_does_not_boost_same_site_clusters():
    from ambitgraph.report import leverage_sort
    queue = [{"anchor": m["anchor"], "file": m["file"],
              "family_structural": "t", "role": "filler",
              "confidence": "low"}
             for m in PSEUDO["members"] + REAL["members"]]
    units = queue
    _sorted, cluster_of = leverage_sort(queue, units,
                                        {"clusters": [PSEUDO, REAL]})
    assert "x/page.jsp::desc one" not in cluster_of      # phantom: no boost
    assert cluster_of.get("x/a.jsp::top")["id"] == "dupR1"   # real: boosted


def test_ratify_screen_excludes_same_site_clusters():
    html = build_shell([honesty_run()], None, [], [])
    ratify = html[html.index('data-screen="audits-ratify"'):
                  html.index('data-screen="finances"')]
    assert "dupP1" not in ratify          # no phantom card, no queue badge
    assert "dupR1" in ratify              # real clusters still shown
    assert "same-site scan artifact" in ratify           # honest note


def test_drift_report_header_counts_exclude_same_site():
    # The drift report's header line derives from the cluster list with the
    # same predicate as the chip above it, never from the RAW stats blob: a
    # raw count beside the honest one is a same-screen contradiction, and
    # is_same_site's docstring holds the predicate on EVERY surface.
    r = honesty_run()
    r["duplication"]["stats"] = {"units_total": 6, "units_with_snippets": 6,
                                 "units_in_clusters": 6, "clusters": 3,
                                 "duplication_rate": 1.0,
                                 "capped_shingles": 0}
    html = build_shell([r], None, [], [])
    ratify = html[html.index('data-screen="audits-ratify"'):
                  html.index('data-screen="finances"')]
    assert "2 near-duplicate clusters" in ratify       # honest, not raw 3
    assert "3 near-duplicate clusters" not in ratify
    assert "same-site descriptions excluded" in ratify


def test_overview_clusters_chip_counts_findings_not_raw_stat():
    # Same class, Overview's run card: the "clusters" chip counts what the
    # Audits screen will actually show as findings, never the raw stats
    # number.
    r = honesty_run()
    r["draft"]["stats"]["duplication_clusters"] = 3     # raw, inflated
    html = build_shell([r], None, [], [])
    over = html[html.index('data-screen="overview"'):
                html.index('data-screen="audits-scans"')]
    assert '<b>2</b><span>duplicate clusters</span>' in over
    assert '<b>3</b><span>duplicate clusters</span>' not in over


def test_duplication_rate_badge_agrees_with_its_own_drift_line():
    # the "% units in duplicate clusters" badge reads the same predicate as
    # its drift line, never the raw stats blob: rate = distinct sites in
    # non-same-site clusters / fingerprinted units, everywhere the rate
    # renders (Overview chip, Ratify chip, the delta story).
    r = honesty_run()
    r["draft"]["stats"]["duplication_rate"] = 0.99      # raw, inflated
    r["duplication"]["stats"] = {"units_total": 6, "units_with_snippets": 6,
                                 "units_in_clusters": 6, "clusters": 3,
                                 "duplication_rate": 0.99,
                                 "capped_shingles": 0}
    html = build_shell([r], None, [], [])
    # honest: distinct SITES, not anchors (a same-site twin inside a REAL
    # cluster would otherwise inflate the numerator)
    # MIXED(2 sites) + REAL(2 sites) = 4 of 6 -> 66.7%
    assert "66.7%" in html
    assert "99" not in html.split('data-screen="overview"')[1] \
        .split('data-screen="audits-scans"')[0]


def test_drift_report_lists_each_site_once():
    # The drift card renders DISTINCT SITES — the same predicate as
    # everything else — and its copies label counts them: listing one site
    # TWICE (plain + medoid) would say "3 copies" where the Scans finding
    # for the same cluster honestly says 2.
    html = build_shell([honesty_run()], None, [], [])
    ratify = html[html.index('data-screen="audits-ratify"'):
                  html.index('data-screen="finances"')]
    card_start = ratify.index("<b>dupM1</b>")
    card = ratify[card_start:ratify.index("</ul>", card_start)]
    assert card.count("x/a.jsp:5") == 1          # the twin site, once
    assert "2 copies" in card                     # sites, not describers


def test_pick_examples_never_teaches_with_a_phantom():
    from ambitgraph.report import _pick_examples
    ex = _pick_examples([], [], {"clusters": [PSEUDO]})
    assert "cluster" not in ex
    ex2 = _pick_examples([], [], {"clusters": [PSEUDO, REAL]})
    assert ex2["cluster"]["id"] == "dupR1"


def test_cli_merge_refuses_same_site_cluster(tmp_path, capsys):
    import json
    from ambitgraph.cli import main
    repo = jsp_repo(tmp_path)
    scan = tmp_path / "scan"
    (scan / "results").mkdir(parents=True)
    (scan / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [PSEUDO], "unanchored": [], "too_short": [],
                    "stats": {}}), encoding="utf-8")
    rc = main(["merge", "--scan", str(scan), "--repo", str(repo),
               "--cluster", "dupP1", "--webroot", "webapp"])
    out = capsys.readouterr().out
    assert rc != 0
    assert "same-site" in out
    assert "not duplication" in out


# --- scan side: the clusterer stops producing same-site pairs --------------

SNIPPET = textwrap.dedent("""\
    def render_invoice(rows, customer):
        total = 0
        html = ['<table class="invoice">']
        for row in rows:
            total += row.amount * row.qty
            html.append(f'<tr><td>{row.name}</td></tr>')
        html.append('</table>')
        return ''.join(html)
    """)


def test_build_duplication_collapses_same_site_units(tmp_path):
    root = tmp_path / "repo"
    (root / "a").mkdir(parents=True)
    (root / "a" / "invoice.py").write_text(SNIPPET, encoding="utf-8")
    units = [
        {"anchor": "a/invoice.py::render_invoice", "file": "a/invoice.py",
         "hook": "render_invoice"},
        {"anchor": "a/invoice.py::the invoice renderer loop",
         "file": "a/invoice.py", "hook": "render_invoice"},
    ]
    out = build_duplication(root, units, ScanConfig())
    assert out["clusters"] == []          # one site cannot duplicate itself
    assert out["same_site"] == ["a/invoice.py::the invoice renderer loop"]
    assert out["stats"]["same_site_collapsed"] == 1
