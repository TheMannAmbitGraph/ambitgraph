"""CLI, serve, and the budget, plus the staleness check extended to
portal.json and its discovered docs roots.
"""
import json

import pytest

import jsexec
from ambitgraph.shell import _SHELL_JS


def _minimal_run(runs_dir):
    (runs_dir / "run-a" / "map").mkdir(parents=True)
    (runs_dir / "run-a" / "map" / "draft_map.json").write_text(json.dumps(
        {"repo": "x", "units": [], "families": [],
         "stats": {"units": 0, "families": 0, "roles": {},
                  "duplication_rate": 0.0, "duplication_clusters": 0}}),
        encoding="utf-8")


# --- test 74: the flags exist -----------------------------------------

def test_cockpit_takes_the_portal_flag():
    from ambitgraph.cli import build_parser
    ap = build_parser()
    ns = ap.parse_args(["cockpit", "--runs", "X", "--portal", "P.json"])
    assert ns.portal == "P.json"


def test_cockpit_portal_defaults_to_none():
    from ambitgraph.cli import build_parser
    ap = build_parser()
    ns = ap.parse_args(["cockpit", "--runs", "X"])
    assert ns.portal is None


def test_console_serve_takes_the_portal_flag():
    from ambitgraph.cli import build_parser
    ap = build_parser()
    ns = ap.parse_args(["console", "serve", "--runs", "X", "--portal",
                        "P.json"])
    assert ns.portal == "P.json"


# --- test 75: precedence -------------------------------------------------

def test_portal_flag_beats_the_runs_dir_file(tmp_path):
    from ambitgraph.cli import main
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    _minimal_run(runs_dir)
    (runs_dir / "portal.json").write_text(json.dumps(
        {"v": 1, "title": "RunsDirPortal", "groups": []}), encoding="utf-8")
    explicit = tmp_path / "explicit-portal.json"
    explicit.write_text(json.dumps(
        {"v": 1, "title": "ExplicitPortal", "groups": []}), encoding="utf-8")

    out = tmp_path / "cockpit.html"
    rc = main(["cockpit", "--runs", str(runs_dir), "--out", str(out),
              "--portal", str(explicit)])
    assert rc == 0
    html = out.read_text(encoding="utf-8")
    assert "ExplicitPortal" in html
    assert "RunsDirPortal" not in html


# --- the console serve seam ---------------------------------------------

def test_console_serve_renders_the_home_screen(tmp_path):
    import threading
    import urllib.request
    from ambitgraph import console
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    _minimal_run(runs_dir)
    (runs_dir / "portal.json").write_text(json.dumps(
        {"v": 1, "groups": []}), encoding="utf-8")
    httpd = console.build_server(str(runs_dir), port=0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    port = httpd.server_address[1]
    try:
        body = urllib.request.urlopen(f"http://127.0.0.1:{port}/",
                                      timeout=5).read().decode("utf-8")
        assert 'data-screen="home"' in body
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


def test_live_rebuild_reflects_an_edited_discovered_doc_outside_runs_dir(
        tmp_path):
    """Staleness check extended past the runs directory (a
    team keeps portal.json in their own repo, and docs_roots routinely
    point OUTSIDE the scan-output --runs directory). A docs root or a
    portal.json living INSIDE --runs is already covered by the
    whole-runs_dir rglob; the gap is
    everything a portal can point at OUTSIDE it -- cockpit_input_paths
    must name those paths too, or a live-served Home screen goes stale
    the moment someone edits a doc mid-session."""
    import os
    import threading
    import time
    import urllib.request
    from ambitgraph import console
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    _minimal_run(runs_dir)
    outside_docs = tmp_path / "outside-docs"     # NOT under runs_dir
    outside_docs.mkdir()
    doc_p = outside_docs / "a.md"
    doc_p.write_text("# A\n\noriginal text.\n", encoding="utf-8")
    (runs_dir / "portal.json").write_text(json.dumps({
        "v": 1,
        "docs_roots": [{"path": str(outside_docs), "label": "Team docs"}],
        "groups": [{"id": "g1", "label": "G1", "tiles": [
            {"kind": "docs", "root": str(outside_docs),
             "label": "Team docs"}]}],
    }), encoding="utf-8")
    httpd = console.build_server(str(runs_dir), port=0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    port = httpd.server_address[1]
    try:
        body1 = urllib.request.urlopen(f"http://127.0.0.1:{port}/",
                                       timeout=5).read().decode("utf-8")
        assert "MUTATED-DOC-MARKER" not in body1

        doc_p.write_text("# A\n\nMUTATED-DOC-MARKER.\n", encoding="utf-8")
        future = time.time() + 5
        os.utime(doc_p, (future, future))

        body2 = urllib.request.urlopen(f"http://127.0.0.1:{port}/",
                                       timeout=5).read().decode("utf-8")
        assert "MUTATED-DOC-MARKER" in body2
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


def test_live_rebuild_reflects_an_edited_explicit_portal_json_path(
        tmp_path):
    """Same staleness gap, for --portal itself: a team's own portal.json
    living in their own repo, named explicitly, outside --runs."""
    import os
    import threading
    import time
    import urllib.request
    from ambitgraph import console
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    _minimal_run(runs_dir)
    portal_p = tmp_path / "team-repo" / "portal.json"    # NOT under runs_dir
    portal_p.parent.mkdir(parents=True)
    portal_p.write_text(json.dumps({"v": 1, "title": "Before",
                                    "groups": []}), encoding="utf-8")
    httpd = console.build_server(str(runs_dir), port=0,
                                 portal_path=str(portal_p))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    port = httpd.server_address[1]
    try:
        body1 = urllib.request.urlopen(f"http://127.0.0.1:{port}/",
                                       timeout=5).read().decode("utf-8")
        assert "Before" in body1 and "After" not in body1

        portal_p.write_text(json.dumps({"v": 1, "title": "After",
                                        "groups": []}), encoding="utf-8")
        future = time.time() + 5
        os.utime(portal_p, (future, future))

        body2 = urllib.request.urlopen(f"http://127.0.0.1:{port}/",
                                       timeout=5).read().decode("utf-8")
        assert "After" in body2
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


# --- tests 77-78: default route, real JS under node ------------------------

@pytest.mark.skipif(not jsexec.NODE, reason="node not available")
def test_default_route_is_home_only_when_home_exists():
    fn = jsexec.extract_fn(_SHELL_JS, "cpDefaultHash")
    script = fn + """
var document = { querySelector: function (sel) {
  return (PAYLOAD.hasHome && sel.indexOf('data-screen="home"') !== -1)
    ? {} : null;
} };
console.log(JSON.stringify({ hash: cpDefaultHash() }));
"""
    with_home = jsexec.node_eval(script, {"hasHome": True})
    without_home = jsexec.node_eval(script, {"hasHome": False})
    assert with_home["hash"] == "#/home"
    assert without_home["hash"] == "#/overview"


@pytest.mark.skipif(not jsexec.NODE, reason="node not available")
def test_a_stale_home_bookmark_falls_back_to_overview():
    default_hash_fn = jsexec.extract_fn(_SHELL_JS, "cpDefaultHash")
    route_fn = jsexec.extract_fn(_SHELL_JS, "route")
    script = default_hash_fn + "\n" + route_fn + """
var LEGACY_ROUTES = { 'map': 'audits/scans', 'ratify': 'audits/ratify',
                      'audits': 'audits/scans' };
var shown = null;
function show(name) { shown = name; }
var location = { hash: PAYLOAD.hash,
                 replace: function (h) { location.hash = h; } };
var document = { querySelector: function (sel) {
  if (sel.indexOf('data-screen="overview"') !== -1) { return {}; }
  if (PAYLOAD.hasHome && sel.indexOf('data-screen="home"') !== -1) {
    return {};
  }
  return null;
} };
route();
console.log(JSON.stringify({ shown: shown }));
"""
    # a #/home bookmark, but the portal was removed since -- no home
    # section exists any more -> the existing unknown-screen fallback
    # (never a new tombstone) sends it to Overview.
    result = jsexec.node_eval(script, {"hash": "#/home", "hasHome": False})
    assert result["shown"] == "overview"

    # the same bookmark, portal still configured -> resolves normally.
    result2 = jsexec.node_eval(script, {"hash": "#/home", "hasHome": True})
    assert result2["shown"] == "home"


# --- test 79: the escape hatch reaches the docs block -----------------------

def test_depth_full_draws_every_docs_row(tmp_path):
    from ambitgraph.cli import main
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    _minimal_run(runs_dir)
    docs_dir = runs_dir / "docs"
    docs_dir.mkdir()
    for i in range(20):
        (docs_dir / f"d{i}.md").write_text(f"# Doc {i}\n\nbody.\n",
                                           encoding="utf-8")
    (runs_dir / "portal.json").write_text(json.dumps({
        "v": 1, "docs_roots": [{"path": "docs", "label": "Team docs"}],
        "blocks": [{"kind": "docs", "root": "docs"}],
    }), encoding="utf-8")

    def _docs_block(html):
        return html.split('data-panel="portal.docs"')[1].split(
            "</section>")[0]

    out_auto = tmp_path / "auto.html"
    assert main(["cockpit", "--runs", str(runs_dir),
                "--out", str(out_auto)]) == 0
    auto_html = out_auto.read_text(encoding="utf-8")

    out_full = tmp_path / "full.html"
    assert main(["cockpit", "--runs", str(runs_dir), "--out", str(out_full),
                "--depth", "full"]) == 0
    full_html = out_full.read_text(encoding="utf-8")

    assert _docs_block(auto_html).count('<div class="asset">') == 12
    assert _docs_block(full_html).count('<div class="asset">') == 20
