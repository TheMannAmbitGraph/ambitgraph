"""load.py tests: the three additive raw SITE FACTS arrays --
request_sites/event_sites/component_use_sites -- fail-closed on
absence/malformation, the same posture and the same minimal
hand-written-artifact pattern test_map_w1_reexport_member_resolved.py
already uses (`_write_run`, no real engine needed -- these are load.py's
own parsing rules, pure over the artifact JSON).
"""
import json

from ambit_map import load, model

_UIDS = ("a.ts", "b.ts", "web/page.js")


def _write_run(tmp_path, edges_extra=None, name="run"):
    run_dir = tmp_path / name
    (run_dir / "results").mkdir(parents=True)
    symbols = {"files": [{"uid": u, "lang": "ts"} for u in _UIDS]}
    edges = {"includes": [], "references": [], "calls": [], "tables": [],
             "inbound": {u: 0 for u in _UIDS}, "table_index": {}}
    if edges_extra:
        edges.update(edges_extra)
    (run_dir / "results" / "symbols.json").write_text(json.dumps(symbols), encoding="utf-8")
    (run_dir / "results" / "edges.json").write_text(json.dumps(edges), encoding="utf-8")
    return run_dir


def test_an_old_artifact_with_no_sitefacts_keys_loads_exactly_as_before(tmp_path):
    run_dir = _write_run(tmp_path)
    m = load.load_run(run_dir)
    assert isinstance(m, model.MapModel)
    assert m.edges_damaged is False
    assert m.request_sites == {u: () for u in _UIDS}
    assert m.event_sites == {u: () for u in _UIDS}
    assert m.component_use_sites == {u: () for u in _UIDS}


def test_request_sites_row_loads_every_field(tmp_path):
    row = {"src_file": "web/page.js", "path": "/api/users", "line": 5,
           "method_hint": "GET", "is_external": False}
    run_dir = _write_run(tmp_path, {"request_sites": [row]})
    m = load.load_run(run_dir)
    assert m.edges_damaged is False
    sites = m.request_sites["web/page.js"]
    assert len(sites) == 1
    s = sites[0]
    assert (s.src, s.path, s.line, s.method_hint, s.is_external) == (
        "web/page.js", "/api/users", 5, "GET", False)
    # ADD-not-REDIRECT: request_sites is data-plane only, never folded into
    # includes/inbound.
    assert m.includes["web/page.js"] == ()
    assert m.units["web/page.js"].inbound == 0


def test_request_sites_defaults_absent_optional_fields(tmp_path):
    row = {"src_file": "web/page.js", "path": "/x", "line": 1}
    run_dir = _write_run(tmp_path, {"request_sites": [row]})
    m = load.load_run(run_dir)
    s = m.request_sites["web/page.js"][0]
    assert s.method_hint == ""
    assert s.is_external is False


def test_a_malformed_request_site_row_is_skipped_never_raises(tmp_path):
    rows = [
        "not-a-dict",
        {"src_file": 5, "path": "/x", "line": 1},
        {"src_file": "web/page.js", "line": 1},          # no path
        {"src_file": "no-such-unit", "path": "/x", "line": 1},
        {"src_file": "web/page.js", "path": "/x", "line": 1},
    ]
    run_dir = _write_run(tmp_path, {"request_sites": rows})
    m = load.load_run(run_dir)
    assert m.edges_damaged is False
    assert len(m.request_sites["web/page.js"]) == 1
    assert "no-such-unit" not in m.request_sites


def test_request_sites_present_but_not_a_list_is_treated_as_absent(tmp_path):
    run_dir = _write_run(tmp_path, {"request_sites": {"oops": "not-a-list"}})
    m = load.load_run(run_dir)
    assert m.edges_damaged is False
    assert m.request_sites == {u: () for u in _UIDS}


def test_event_sites_row_loads_every_field(tmp_path):
    row = {"src_file": "a.ts", "role": "emit", "system": "eventemitter",
           "channel": "chat:message", "line": 7}
    run_dir = _write_run(tmp_path, {"event_sites": [row]})
    m = load.load_run(run_dir)
    assert m.edges_damaged is False
    s = m.event_sites["a.ts"][0]
    assert (s.src, s.role, s.system, s.channel, s.line) == (
        "a.ts", "emit", "eventemitter", "chat:message", 7)


def test_event_site_row_with_a_bad_role_is_skipped(tmp_path):
    rows = [
        {"src_file": "a.ts", "role": "broadcast", "system": "eventemitter",
         "channel": "x", "line": 1},
        {"src_file": "a.ts", "role": "emit", "system": "eventemitter",
         "channel": "x", "line": 2},
    ]
    run_dir = _write_run(tmp_path, {"event_sites": rows})
    m = load.load_run(run_dir)
    assert len(m.event_sites["a.ts"]) == 1
    assert m.event_sites["a.ts"][0].line == 2


def test_component_use_sites_row_loads_every_field(tmp_path):
    row = {"src_file": "a.ts", "tag": "Button", "line": 12}
    run_dir = _write_run(tmp_path, {"component_use_sites": [row]})
    m = load.load_run(run_dir)
    assert m.edges_damaged is False
    s = m.component_use_sites["a.ts"][0]
    assert (s.src, s.tag, s.line) == ("a.ts", "Button", 12)


def test_component_use_site_row_missing_tag_is_skipped(tmp_path):
    rows = [{"src_file": "a.ts", "line": 1}, {"src_file": "a.ts", "tag": "X", "line": 2}]
    run_dir = _write_run(tmp_path, {"component_use_sites": rows})
    m = load.load_run(run_dir)
    assert len(m.component_use_sites["a.ts"]) == 1
    assert m.component_use_sites["a.ts"][0].tag == "X"
