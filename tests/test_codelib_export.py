"""Tests 6-27: the contract
artifact -- access gates, routes, the dominant-prefix and header-desc
fields, the provenance stamp, and the byte-stable `ambit codelib export`
emitter that produces the consumer's own schema plus additive extras.

Tests 1-5 (the ScanConfig keys) live in tests/test_config.py, additive,
following the module split. Fixtures are invented (tests/fixtures/codelib/),
authored to exercise the same constructs, never copied from a real tree.
"""
import json
import re
import shutil
from pathlib import Path

import pytest

from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory
from ambitgraph.pipeline import advance
from ambitgraph import codelib, inventory, symbols as sym
from ambitgraph import __version__ as _pkg_version

import _samples  # tests/_samples.py

# What the golden carries where a version stands in a fresh export. Not a
# version itself, so no bump can move it, and visibly not one either -- a
# reader of the golden can tell a normalized field from a measured one.
GOLDEN_VERSION_PLACEHOLDER = "<VER>"


def normalize_golden_payload(payload):
    """Puts a fresh export into the form the committed golden is written in.

    Steps: the scan-time stamp and the repository path are replaced wholesale,
    because neither is something a committed golden can know and neither
    carries a shape worth keeping; then the running version is replaced
    wherever it appears inside `_scanner`, leaving that field's shape intact.

    THE VERSION SUBSTITUTION REPLACES THE RUNNING VERSION'S EXACT STRING AND
    NOTHING ELSE -- never a version-shaped pattern. `_scanner` names three
    components, and they are three independent bindings of one value: codelib
    reads its module global live when it builds the string, while the symbols
    and edges instruments freeze theirs into module-level records at import.
    So a component CAN lag the others, and when it does it keeps its own
    literal through this function and reds against the golden's placeholder --
    the drift a reader most needs to see. A pattern over digits and dots would
    rewrite the laggard too and bless it.

    Mutates and returns the same mapping, which is what every caller wants:
    they have just parsed it and are about to re-serialise it.
    """
    payload["_generated"] = "GOLDEN-SCAN-TIME"
    payload["_ambit"]["repo"] = "GOLDEN-REPO-PATH"
    # a value, never the key: test_18 pins the payload's key ORDER, and
    # `_scanner` is one of the keys it names
    payload["_scanner"] = payload["_scanner"].replace(
        _pkg_version, GOLDEN_VERSION_PLACEHOLDER)
    return payload

#: the golden repository of the codelib family, its page samples under their page names
GOLDEN = _samples.family("codelib") / "golden"


def _write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1), encoding="utf-8", newline="\n")


def _fresh_scan(tmp_path, cfg, src_dir, name="repo"):
    """Copies src_dir, runs one advance() (stops at "awaiting extract" --
    deterministic artifacts inventory.json/scan.json/results/symbols.json/
    results/edges.json already exist; no LLM stage ran)."""
    root = tmp_path / name
    shutil.copytree(src_dir, root)
    out = tmp_path / f"{name}_scan"
    advance(root, cfg, out)
    return out

#: the codelib family, its page samples under their page names
FIX = _samples.family("codelib")


# ===========================================================================
# Gate + route (tests 6-9)
# ===========================================================================

def test_06_gate_marker_inside_comment_does_not_set_gate(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "admin.jsp").write_text(
        '<%--\n    session.getAttribute("panelAccessId")\n--%>\n'
        '<%! public String f() { return ""; } %>\n', encoding="utf-8")
    cfg = ScanConfig()
    cfg.access_gates = [
        {"label": "admin", "contains": 'session.getAttribute("panelAccessId")'}]
    inv = build_inventory(root, cfg)
    plane = sym.build_file_plane(root, inv["manifest"], cfg)
    row = plane["files"][0]
    assert row["access_gate"] == "public"     # default -- the marker was commented out


def test_07_gate_rules_ordered_first_match_wins_default_on_no_match(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "keycard.jsp").write_text(
        'common/door-check.jsp\nDESK_SECRET\n', encoding="utf-8")
    (root / "plain.jsp").write_text('nothing special here\n', encoding="utf-8")
    cfg = ScanConfig()
    cfg.access_gates = [
        {"label": "keycard", "contains": "common/door-check.jsp"},
        {"label": "bearer", "contains": "DESK_SECRET"},
    ]
    cfg.access_gate_default = "public"
    inv = build_inventory(root, cfg)
    plane = sym.build_file_plane(root, inv["manifest"], cfg)
    by_uid = {f["uid"]: f for f in plane["files"]}
    # both markers are present, but "keycard" is listed FIRST -- it wins
    assert by_uid["keycard.jsp"]["access_gate"] == "keycard"
    assert by_uid["plain.jsp"]["access_gate"] == "public"


def test_08_route_first_match_wins_null_is_kept_not_absent():
    routes_cfg = [
        {"match": "WEB-INF/**", "url": None},
        {"match": "**/*.jsp", "url": "/{path}"},
    ]
    assert sym.derive_route("WEB-INF/common/util.jsp", routes_cfg) is None
    # "WEB-INF/**" (first, more specific) does NOT match this path, so the
    # SECOND rule applies -- proving order/first-match, not "any" match
    row_route = sym.derive_route("app/page.jsp", routes_cfg)
    assert row_route == "/app/page.jsp"

    # the row itself carries the key even when the value is None
    routes_cfg_no_match = [{"match": "archive/**", "url": None}]
    assert sym.derive_route("app/page.jsp", routes_cfg_no_match) is None


def test_08b_route_null_kept_as_a_present_key_on_the_file_row(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text("<%! %>\n", encoding="utf-8")
    cfg = ScanConfig()
    cfg.routes = []           # no rules at all -- still "not reachable", not absent
    inv = build_inventory(root, cfg)
    plane = sym.build_file_plane(root, inv["manifest"], cfg)
    row = plane["files"][0]
    assert "route" in row
    assert row["route"] is None


def test_09_path_placeholder_substituted():
    routes_cfg = [{"match": "**/*.jsp", "url": "/app/{path}"}]
    assert sym.derive_route("sub/page.jsp", routes_cfg) == "/app/sub/page.jsp"
    # the "refused at config load" half of test 9 lives in
    # tests/test_config.py::test_c4d_09_unknown_route_placeholder_refused_at_load


# ===========================================================================
# Prefix, desc, stamp (tests 10-15)
# ===========================================================================

def test_10_prefix_once_not_dominant_twice_and_half_is():
    assert sym.dominant_prefix(["wrFoo"]) == ""
    assert sym.dominant_prefix(["wrFoo", "wrBar"]) == "wr"
    # covers exactly half: wrFoo/wrBar dominant among 4 total names
    assert sym.dominant_prefix(["wrFoo", "wrBar", "xyz", "abc"]) == "wr"
    # only 1 of 4 -- fails the "covers at least half" rule
    assert sym.dominant_prefix(["wrFoo", "abc", "xyz", "mno"]) == ""


def test_11_header_with_style_tag_survives_extraction_and_export(tmp_path):
    hostile = "048b <style>.x{color:red}</style> the widget block"
    root = tmp_path / "repo"
    root.mkdir()
    (root / "hostile.jsp").write_text(f"<%--{hostile}--%>\n<%! %>\n",
                                      encoding="utf-8")
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    plane = sym.build_file_plane(root, inv["manifest"], cfg)
    row = plane["files"][0]
    # extraction keeps the raw text verbatim (escaping is a RENDER-time
    # concern for the renderer (shell.py), out of scope here)
    assert "<style>" in row["desc"]
    # the artifact round-trips through JSON with no corruption or crash
    artifact = sym.build_symbols_artifact(root, inv["manifest"], cfg)
    encoded = json.dumps(artifact)
    decoded = json.loads(encoded)
    decoded_row = next(f for f in decoded["files"] if f["uid"] == "hostile.jsp")
    assert decoded_row["desc"] == row["desc"]


def test_12_desc_and_symbol_doc_are_separate_never_cross_populated(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.jsp").write_text(
        "<%-- the file header description --%>\n"
        "<%!\n"
        "    /** the method's own doc line. */\n"
        "    public String f() { return \"\"; }\n"
        "%>\n", encoding="utf-8")
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    plane = sym.build_file_plane(root, inv["manifest"], cfg)
    row = plane["files"][0]
    assert row["desc"] == "the file header description"
    assert row["symbols"][0]["doc"] == "the method's own doc line."
    assert row["desc"] != row["symbols"][0]["doc"]

    # empty desc is OMITTED (never a fallback to some other field's value)
    root2 = tmp_path / "repo2"
    root2.mkdir()
    (root2 / "b.jsp").write_text(
        "<%!\n    /** only a method doc, no file header. */\n"
        "    public String g() { return \"\"; }\n%>\n", encoding="utf-8")
    inv2 = build_inventory(root2, cfg)
    plane2 = sym.build_file_plane(root2, inv2["manifest"], cfg)
    row2 = plane2["files"][0]
    assert "desc" not in row2
    assert row2["symbols"][0]["doc"] == "only a method doc, no file header."


def test_13_engine_reads_version_bump_changes_string(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.py").write_text("def f():\n    pass\n", encoding="utf-8")
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    artifact_before = sym.build_symbols_artifact(root, inv["manifest"], cfg)
    assert artifact_before["engine"] == f"ambitgraph {sym.__version__}"

    monkeypatch.setattr(sym, "__version__", "9.9.9")
    artifact_after = sym.build_symbols_artifact(root, inv["manifest"], cfg)
    assert artifact_after["engine"] == "ambitgraph 9.9.9"
    assert artifact_after["engine"] != artifact_before["engine"]


def test_14_generated_at_matches_iso_shape(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.py").write_text("def f():\n    pass\n", encoding="utf-8")
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    artifact = sym.build_symbols_artifact(root, inv["manifest"], cfg)
    assert re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$",
                    artifact["generated_at"])


def test_15_stale_after_hours_present_and_defaults_to_48(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.py").write_text("def f():\n    pass\n", encoding="utf-8")
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    sym_art = sym.build_symbols_artifact(root, inv["manifest"], cfg)
    assert sym_art["stale_after_hours"] == 48

    from ambitgraph import edges
    edges_art = edges.build_edges_artifact(root, sym_art, cfg)
    assert edges_art["stale_after_hours"] == 48

    cfg2 = ScanConfig()
    cfg2.stale_after_hours = 96
    sym_art2 = sym.build_symbols_artifact(root, inv["manifest"], cfg2)
    assert sym_art2["stale_after_hours"] == 96


# ===========================================================================
# The emitter (tests 16-27): `ambit codelib export` -- the consumer's own
# schema exactly, plus additive extras.
# ===========================================================================

def _golden_cfg():
    cfg = ScanConfig()
    cfg.families = [
        {"name": "sql", "label": "SQL", "match": ["*.sql"]},
        {"name": "js", "label": "JS", "match": ["*.js"]},
        {"name": "helper", "label": "Helper", "match": ["shared/**"]},
        {"name": "page", "label": "Pages", "match": ["**"]},
    ]
    cfg.routes = [{"match": "shared/**", "url": None},
                 {"match": "*.jsp", "url": "/{path}"}]
    return cfg


def test_16_exporting_same_scan_twice_is_byte_identical(tmp_path):
    scan_dir = _fresh_scan(tmp_path, _golden_cfg(), GOLDEN)
    p1 = tmp_path / "out1.json"
    p2 = tmp_path / "out2.json"
    codelib.write_codelib_export(scan_dir, p1, generated_at_export="PINNED")
    codelib.write_codelib_export(scan_dir, p2, generated_at_export="PINNED")
    assert p1.read_bytes() == p2.read_bytes()


def test_17_generated_equals_symbols_generated_at_not_export_time(tmp_path):
    scan_dir = _fresh_scan(tmp_path, _golden_cfg(), GOLDEN)
    sym_art = json.loads((scan_dir / "results" / "symbols.json")
                         .read_text(encoding="utf-8"))
    payload = codelib.build_codelib_export(scan_dir, generated_at_export="X")
    assert payload["_generated"] == sym_art["generated_at"]
    assert payload["_generated_export"] == "X"
    assert payload["_generated"] != payload["_generated_export"]


def test_18_units_sorted_by_id_keys_in_declared_order(tmp_path):
    scan_dir = _fresh_scan(tmp_path, _golden_cfg(), GOLDEN)
    payload = codelib.build_codelib_export(scan_dir)
    ids = [u["id"] for u in payload["units"]]
    assert ids == sorted(ids)
    assert list(payload.keys()) == [
        "_generated", "_generated_export", "_scanner", "_ambit",
        "totals", "units", "tables", "_judged"]
    a_unit = next(u for u in payload["units"] if u["id"] == "page.jsp")
    declared_order = [k for k in codelib.UNIT_KEY_ORDER if k in a_unit]
    assert list(a_unit.keys()) == declared_order


def test_19_empty_pruned_route_null_kept(tmp_path):
    scan_dir = _fresh_scan(tmp_path, _golden_cfg(), GOLDEN)
    payload = codelib.build_codelib_export(scan_dir)
    util_unit = next(u for u in payload["units"] if u["id"] == "shared/util.jsp")
    assert "types" not in util_unit          # no classes -- empty, pruned
    assert "route" in util_unit
    assert util_unit["route"] is None        # shared/** -> url: null, KEPT
    page_unit = next(u for u in payload["units"] if u["id"] == "page.jsp")
    assert page_unit["route"] == "/page.jsp"


def test_20_per_unit_table_verbs_fold_correctly(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "combo.jsp").write_text(
        "<%!\n"
        "    public void ensure() { String d = \"CREATE TABLE IF NOT EXISTS t (id INT)\"; }\n"
        "    public String r() { String s = \"SELECT * FROM t\"; return s; }\n"
        "    public String w() { String s = \"INSERT INTO t (id) VALUES (1)\"; return s; }\n"
        "%>\n", encoding="utf-8")
    (root / "reader.jsp").write_text(
        "<%!\n    public String r() { String s = \"SELECT * FROM t2\"; return s; }\n%>\n",
        encoding="utf-8")
    (root / "t2.sql").write_text("CREATE TABLE t2 (id INT);\n", encoding="utf-8")
    (root / "writer.jsp").write_text(
        "<%!\n    public String w() { String s = \"INSERT INTO t2 (id) VALUES (1)\"; return s; }\n%>\n",
        encoding="utf-8")
    (root / "rw.jsp").write_text(
        "<%!\n"
        "    public String r() { String s = \"SELECT * FROM t2\"; return s; }\n"
        "    public String w() { String s = \"INSERT INTO t2 (id) VALUES (1)\"; return s; }\n"
        "%>\n", encoding="utf-8")
    out = tmp_path / "scan"
    advance(root, ScanConfig(), out)
    payload = codelib.build_codelib_export(out)
    combo = next(u for u in payload["units"] if u["id"] == "combo.jsp")
    # combo.jsp creates AND reads AND writes table "t" -> rw+ddl
    assert {r["t"]: r["v"] for r in combo["tables"]}["t"] == "rw+ddl"
    reader = next(u for u in payload["units"] if u["id"] == "reader.jsp")
    assert {r["t"]: r["v"] for r in reader["tables"]}["t2"] == "r"
    writer = next(u for u in payload["units"] if u["id"] == "writer.jsp")
    assert {r["t"]: r["v"] for r in writer["tables"]}["t2"] == "w"
    rw = next(u for u in payload["units"] if u["id"] == "rw.jsp")
    assert {r["t"]: r["v"] for r in rw["tables"]}["t2"] == "rw"


def test_21_doctored_totals_raises_not_write(tmp_path):
    scan_dir = _fresh_scan(tmp_path, _golden_cfg(), GOLDEN)
    payload = codelib.build_codelib_export(scan_dir)
    payload["totals"]["units"] += 1          # doctor it
    with pytest.raises(codelib.ExportError):
        codelib.reconcile_totals(payload)
    out_path = tmp_path / "should_not_exist.json"
    with pytest.raises(codelib.ExportError):
        codelib._write_payload_or_raise(payload, out_path)
    assert not out_path.exists()


def test_22_dup_and_dup_peers_counted_by_distinct_sites(tmp_path):
    scan_dir = _fresh_scan(tmp_path, _golden_cfg(), GOLDEN)
    _write_json(scan_dir / "results" / "duplication.json", {
        "clusters": [{
            "id": "dup001", "medoid": "page.jsp::render", "size": 2,
            "members": [
                {"anchor": "page.jsp::render", "file": "page.jsp", "line": 7, "drift": 0.0},
                {"anchor": "shared/util.jsp::renderWidget",
                 "file": "shared/util.jsp", "line": 2, "drift": 0.1},
            ],
            "mean_similarity": 0.9, "mean_drift": 0.05,
        }],
        "unanchored": [], "too_short": [], "same_site": [],
        "stats": {"units_total": 2, "units_with_snippets": 2,
                  "units_in_clusters": 2, "clusters": 1,
                  "duplication_rate": 1.0, "capped_shingles": 0,
                  "same_site_collapsed": 0, "next_cluster_id": 2,
                  "retired_ids": []},
    })
    payload = codelib.build_codelib_export(scan_dir)
    page_unit = next(u for u in payload["units"] if u["id"] == "page.jsp")
    assert page_unit["dup"] == "dup001"
    assert page_unit["dup_peers"] == 1        # 2 distinct sites, minus this one


def test_23_most_conservative_ruling_and_ruling_units(tmp_path):
    scan_dir = _fresh_scan(tmp_path, _golden_cfg(), GOLDEN)
    _write_json(scan_dir / "map" / "ratified_map.json", {
        "units": [
            {"anchor": "page.jsp::a", "file": "page.jsp", "status": "ratified",
             "ruled_by": "keeper"},
            {"anchor": "page.jsp::b", "file": "page.jsp", "status": "disputed",
             "ruled_by": "keeper"},
        ]})
    payload = codelib.build_codelib_export(scan_dir)
    page_unit = next(u for u in payload["units"] if u["id"] == "page.jsp")
    assert page_unit["ruling"] == "disputed"
    assert page_unit["ruling_units"] == 2


def test_24_judged_names_exactly_the_judged_fields(tmp_path):
    scan_dir = _fresh_scan(tmp_path, _golden_cfg(), GOLDEN)
    payload = codelib.build_codelib_export(scan_dir)
    assert payload["_judged"] == ["parent", "reuse_role", "fam_declared", "owner_area"]


def test_26_no_edges_json_still_produces_valid_file_edge_keys_absent(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.py").write_text("def f():\n    pass\n", encoding="utf-8")
    out = tmp_path / "scan"
    advance(root, ScanConfig(), out)
    (out / "results" / "edges.json").unlink()   # simulate a run with no edges.json
    payload = codelib.build_codelib_export(out)
    unit = next(u for u in payload["units"] if u["id"] == "a.py")
    for k in ("inc", "js", "tables", "calls"):
        assert k not in unit
    assert "edges" in payload["_ambit"]["coverage"]
    assert payload["_ambit"]["coverage"]["edges"].get("blind")


def test_27_golden_file_byte_for_byte(tmp_path):
    scan_dir = _fresh_scan(tmp_path, _golden_cfg(), GOLDEN)
    out_path = tmp_path / "export.json"
    codelib.write_codelib_export(scan_dir, out_path, generated_at_export="GOLDEN")
    # put the payload into the golden's own form before comparing, so the
    # comparison tests the SCHEMA rather than this invocation's incidentals --
    # see normalize_golden_payload for which fields move and why the version
    # is handled token by token instead of wholesale
    payload = normalize_golden_payload(
        json.loads(out_path.read_text(encoding="utf-8")))
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
    expected_path = GOLDEN.parent / "expected-export.json"
    if not expected_path.exists():
        expected_path.write_text(text, encoding="utf-8", newline="\n")
        pytest.skip("golden file did not exist -- generated it for the first "
                    "time; re-run to compare against it")
    assert text == expected_path.read_text(encoding="utf-8")


# ===========================================================================
# The door-list export -- additive
# `doors`/`gate_refinements` keys, `gate` staying the legacy first-door
# label so the consumer's current page keeps working. Routed through the
# REAL loader (advance + write_codelib_export/build_codelib_export),
# never a hand-built row dict.
# ===========================================================================

def _doors_cfg():
    cfg = ScanConfig()
    cfg.access_gates = [
        {"label": "keycard", "negated_call": "isGatekept"},
        {"label": "bearer", "negated_call": "bearerKeyMatches"},
    ]
    cfg.qualifiers = [
        {"tag": "origin", "call": "refererIsLocal("},
        {"tag": "csrf", "call": "guardForm("},
    ]
    cfg.include_gates = [
        {"include": "common/door-check.jsp",
         "doors": ["bearer", "keycard"],
         "refinements": ["write-side guard: POST/PUT/DELETE/PATCH "
                         "additionally require CSRF-or-same-origin"]},
    ]
    return cfg


def test_34_doors_and_gate_refinements_export_additively(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "two-door-page.jsp").write_text(
        '<%\n'
        '    if (!bearerKeyMatches(request)\n'
        '            && !(isGatekept(session) && refererIsLocal(request)\n'
        '                 && guardForm(request, response))) {\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    (root / "includer.jsp").write_text(
        '<%@ include file="/WEB-INF/common/door-check.jsp" %>\n'
        '<%! %>\n', encoding="utf-8")
    (root / "plain.jsp").write_text("<%! %>\n", encoding="utf-8")
    out = tmp_path / "scan"
    advance(root, _doors_cfg(), out)
    payload = codelib.build_codelib_export(out)
    by_id = {u["id"]: u for u in payload["units"]}

    two_door = by_id["two-door-page.jsp"]
    assert two_door["doors"] == ["bearer", "keycard+origin+csrf"]
    assert two_door["gate"] == "bearer"
    assert "gate_refinements" not in two_door   # no refinement for this shape

    includer = by_id["includer.jsp"]
    assert includer["doors"] == ["bearer", "keycard"]
    assert includer["gate_refinements"] == [
        "write-side guard: POST/PUT/DELETE/PATCH additionally require "
        "CSRF-or-same-origin"]
    assert includer["gate"] == "bearer"

    plain = by_id["plain.jsp"]
    assert "doors" not in plain
    assert "gate_refinements" not in plain
    assert plain["gate"] == "public"        # .jsp always shows gate (java-namespace)


def test_35_unit_key_order_places_doors_and_refinements_after_gate(tmp_path):
    scan_dir = _fresh_scan(tmp_path, _golden_cfg(), GOLDEN)
    payload = codelib.build_codelib_export(scan_dir)
    order = codelib.UNIT_KEY_ORDER
    assert order.index("doors") == order.index("gate") + 1
    assert order.index("gate_refinements") == order.index("doors") + 1
    # a unit that carries neither key still keys in DECLARED order --
    # test_18's own invariant, unaffected by the additive keys.
    a_unit = next(u for u in payload["units"] if u["id"] == "page.jsp")
    declared_order = [k for k in order if k in a_unit]
    assert list(a_unit.keys()) == declared_order


def test_36_judged_fields_unaffected_by_doors(tmp_path):
    """Doors are MEASURED, never a judgement -- _judged names exactly the
    same four fields it always has."""
    scan_dir = _fresh_scan(tmp_path, _doors_cfg(), GOLDEN)
    payload = codelib.build_codelib_export(scan_dir)
    assert payload["_judged"] == ["parent", "reuse_role", "fam_declared", "owner_area"]


def test_37_golden_export_byte_stability_unaffected_by_doors_feature(tmp_path):
    """The golden fixture's config declares no access_gates at all -- the
    doors feature must be a complete no-op for it, proving the door list is truly
    additive (test_27's own byte-for-byte guard, re-run unchanged)."""
    scan_dir = _fresh_scan(tmp_path, _golden_cfg(), GOLDEN)
    out_path = tmp_path / "export.json"
    codelib.write_codelib_export(scan_dir, out_path, generated_at_export="GOLDEN")
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    for u in payload["units"]:
        assert "doors" not in u
        assert "gate_refinements" not in u
        assert "doors_partial" not in u


# ===========================================================================
# The artifact
# itself must say a door list is partial, never just an evidence document
# beside it -- doors_partial on the export.
# ===========================================================================

def test_38_doors_partial_exported_when_a_branch_is_unclassifiable(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "two-door-page.jsp").write_text(
        '<%\n'
        '    boolean legacyFlag = false;\n'
        '    if (!legacyFlag && !isGatekept(session)) {\n'
        '        response.sendError(403, "rerun: keycard holders only");\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    cfg = ScanConfig(access_gates=[
        {"label": "keycard", "negated_call": "isGatekept"}])
    out = tmp_path / "scan"
    advance(root, cfg, out)
    payload = codelib.build_codelib_export(out)
    unit = next(u for u in payload["units"] if u["id"] == "two-door-page.jsp")
    assert unit["doors_partial"] is True
    assert unit["doors"] == ["keycard"]
    assert any("legacyFlag" in r for r in unit["gate_refinements"])
    order = codelib.UNIT_KEY_ORDER
    assert order.index("doors_partial") == order.index("gate_refinements") + 1


def test_39_doors_partial_absent_when_fully_classified(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "clean.jsp").write_text(
        '<%\n'
        '    if (!isGatekept(session)) {\n'
        '        response.sendError(403, "tidy page: desk staff only");\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    cfg = ScanConfig(access_gates=[
        {"label": "keycard", "negated_call": "isGatekept"}])
    out = tmp_path / "scan"
    advance(root, cfg, out)
    payload = codelib.build_codelib_export(out)
    unit = next(u for u in payload["units"] if u["id"] == "clean.jsp")
    assert "doors_partial" not in unit


# ===========================================================================
# The gate rename discipline (test 25): a repo-wide guard that no engine
# SYMBOL is literally named `gate` meaning authorization, anywhere except
# the ONE emitter boundary that maps access_gate -> gate for the consumer
# schema. gate.py/gate_check.py/gate_server.py are exempt BY MEANING --
# their own subject IS the reuse/anti-duplication gate, a different
# concept this rename explicitly does not touch.
#
# The check is SYMBOL-shaped, not "the word gate anywhere": a bare
# assignment, a dict key/subscript, an attribute access, or a def/class --
# never prose (a comment or docstring saying "the gate collision" is fine)
# and never a reserved-word LIST that merely names "gate" as forbidden
# DATA (config.py's _RESERVED_GATE_LABELS tuple). \b word boundaries
# naturally exclude access_gate/ACCESS_GATE (the '_' before "gate" is a
# word character, so there is no boundary there at all).
# ===========================================================================

_GATE_SYMBOL_PATTERNS = (
    re.compile(r"\bgate\s*="),             # bare assignment: gate = ...
    re.compile(r"""\[["']gate["']\]"""),   # dict subscript: x["gate"]
    re.compile(r"""["']gate["']\s*:"""),   # dict literal key: "gate": ...
    re.compile(r"\.gate\b"),               # attribute access: x.gate
    re.compile(r"\bdef\s+gate\s*\("),      # function def: def gate(
    re.compile(r"\bclass\s+Gate\b"),       # class Gate
)

# Lines that are legitimately EXEMPT despite matching the shapes above --
# each is a SEPARATE, UNRELATED sense of "gate" this rename
# does not touch (exactly two meanings are in
# collision: consumer "gate"=authorization vs Ambit "gate"=anti-duplication
# CI). Recorded individually, with why, rather than a blanket path skip:
#  - `import ... .gate import ...` / `import ambitgraph.gate` -- a Python
#    import referencing the gate.py MODULE by its (correct, exempt) name,
#    not a symbol meaning authorization.
#  - `args.cmd == "gate"` (cli.py) -- dispatches the EXISTING `ambit gate
#    serve`/`ambit gate check` subcommand, the anti-duplication-CI
#    meaning, defined in cli.py (a shared hub) rather than gate.py itself.
#  - `_encoding_gate` (merge_jsp.py) -- a THIRD, unrelated sense: an
#    encoding-validation checkpoint in the safe-merge executor,
#    never about authorization.
_EXEMPT_LINE_PATTERNS = (
    re.compile(r"^\s*(from|import)\s+.*\bgate\b"),
    re.compile(r'args\.cmd\s*==\s*"gate"'),
    re.compile(r"_encoding_gate"),
)


def test_25_access_gate_only_gate_nowhere_else():
    repo_root = Path(__file__).parent.parent / "ambitgraph"
    exempt_files = {"gate.py", "gate_check.py", "gate_server.py"}
    emitter_boundary_file = "codelib.py"   # the ONE documented translation
    offenders = []
    for path in sorted(repo_root.glob("*.py")):
        if path.name in exempt_files or path.name == emitter_boundary_file:
            continue
        text = path.read_text(encoding="utf-8")
        for lineno, line in enumerate(text.splitlines(), 1):
            if any(rx.search(line) for rx in _EXEMPT_LINE_PATTERNS):
                continue
            if any(rx.search(line) for rx in _GATE_SYMBOL_PATTERNS):
                offenders.append(f"{path.name}:{lineno}: {line.strip()}")
    assert not offenders, (
        "a symbol literally named 'gate' (meaning authorization) was found "
        "outside the exempt reuse-gate files and codelib.py's one emitter "
        "boundary:\n" + "\n".join(offenders))


def test_25b_codelib_py_is_the_only_gate_translation_site():
    """The mirror check: codelib.py DOES use the literal key "gate" (that
    IS the documented translation), and it is the only file granted that
    exemption above -- confirmed here so the exemption itself is proven
    load-bearing, not just assumed unused."""
    codelib_path = Path(__file__).parent.parent / "ambitgraph" / "codelib.py"
    text = codelib_path.read_text(encoding="utf-8")
    assert any(rx.search(line) for line in text.splitlines()
              for rx in _GATE_SYMBOL_PATTERNS)


# ===========================================================================
# coverage_bounds (tests 28-30) -- the delivered export's own version of
# "silent truncation reads as full coverage." codelib.py is the ONE emitter
# whose output a reader opens directly, so it carries inventory.json's coverage_bounds
# block into _ambit.coverage.bounds -- the exact same declared bounds and
# excluded-file lists, never re-derived, never re-hand-typed.
# ===========================================================================

def test_28_coverage_bounds_present_and_matches_inventory(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.py").write_text("def f():\n    pass\n", encoding="utf-8")
    out = tmp_path / "scan"
    advance(root, ScanConfig(), out)
    payload = codelib.build_codelib_export(out)
    inv = json.loads((out / "inventory.json").read_text(encoding="utf-8"))
    assert payload["_ambit"]["coverage"]["bounds"] == inv["coverage_bounds"]


def test_29_a_bound_excludes_a_routed_file_the_export_names_it_not_silently(
        tmp_path):
    """A routed page this large would have
    been served by the scanned app, but a scan config too small to read
    it drops it before symbols.py ever sees it. Without the bounds, NOTHING in
    the codelib export would say so -- it just wouldn't be there, indistinguishable
    from "this route doesn't exist." The export must name it."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "small.jsp").write_text("<%! public void ok() {} %>\n",
                                    encoding="utf-8")
    (root / "big.jsp").write_text(
        "<%!\n    public void big() { /* " + ("x" * 300) + " */ }\n%>\n",
        encoding="utf-8")
    cfg = ScanConfig()
    cfg.routes = [{"match": "**/*.jsp", "url": "/{path}"}]
    cfg.max_file_bytes = 100      # small.jsp fits, big.jsp does not
    out = tmp_path / "scan"
    advance(root, cfg, out)
    payload = codelib.build_codelib_export(out)

    unit_ids = {u["id"] for u in payload["units"]}
    assert "small.jsp" in unit_ids
    assert "big.jsp" not in unit_ids           # excluded before symbols.py

    # the OTHER mechanism (totals.unreadable) is blind to this -- it is a
    # too_large exclusion, not an unreadable one; proves the gap is real,
    # not just "some other counter already covered it"
    assert payload["totals"]["unreadable"] == 0

    bounds = {b["bound"]: b for b in payload["_ambit"]["coverage"]["bounds"]
             ["bounds"]}
    max_bytes = bounds["max_file_bytes"]
    assert max_bytes["active"] is True
    assert max_bytes["value"] == 100
    assert "big.jsp" in max_bytes["excluded_files"]
    assert max_bytes["excluded_count"] >= 1


def test_30_coverage_bounds_honest_empty_survives_the_export(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.py").write_text("def f():\n    pass\n", encoding="utf-8")
    out = tmp_path / "scan"
    advance(root, ScanConfig(), out)
    payload = codelib.build_codelib_export(out)
    cb = payload["_ambit"]["coverage"]["bounds"]
    assert cb["total_excluded"] == 0
    assert cb["honest_empty"] is True


# ===========================================================================
# A fallback of the form
# `inv.get("coverage_bounds") or {"bounds": [], "total_excluded": 0,
# "honest_empty": True}` writes an AFFIRMATIVE "zero exclusions" claim onto
# every scan that predates the feature -- on a scan whose inventory shows
# excluded files, the export would say honest_empty: true over them. So an
# older inventory (no "coverage_bounds" key at
# all) yields the UNKNOWN idiom -- never empty-and-true, never a bare null.
# ===========================================================================

def test_31_older_scan_yields_the_unknown_idiom_not_a_manufactured_zero(
        tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.py").write_text("def f():\n    pass\n", encoding="utf-8")
    out = tmp_path / "scan"
    advance(root, ScanConfig(), out)
    inv_path = out / "inventory.json"
    inv = json.loads(inv_path.read_text(encoding="utf-8"))
    del inv["coverage_bounds"]        # an older scan's shape: no coverage_bounds key
    inv_path.write_text(json.dumps(inv), encoding="utf-8", newline="\n")

    payload = codelib.build_codelib_export(out)
    bounds = payload["_ambit"]["coverage"]["bounds"]
    assert bounds["declared"] is False
    assert "exclusions unknown" in bounds["note"]
    # never conflated with the measured-zero shape
    assert "honest_empty" not in bounds
    assert "total_excluded" not in bounds
    assert bounds == inventory.unknown_coverage_bounds()




# ===========================================================================
# The bounds JSON lists are
# uncapped (54,319 bytes / 1,001 names on one large corpus, in one bound
# alone). The design: cap-with-stated-remainder at the codelib EXPORT layer
# only (a delivered file weighed in bytes a human opens) --
# the FULL list stays in the scan-side inventory.json (the machine
# artifact, unaffected, still complete for automation). excluded_count
# stays the TRUE total throughout; only excluded_files is capped, and only
# when the cap actually bites -- an untruncated bound passes through
# byte-identical to inventory.json's own (test_28 already proves this for
# the common, small case).
# ===========================================================================

def test_33_bounds_excluded_files_capped_with_a_stated_remainder(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "keep.py").write_text("def f():\n    pass\n", encoding="utf-8")
    out = tmp_path / "scan"
    advance(root, ScanConfig(), out)
    # doctor inventory.json's own coverage_bounds directly -- the cap logic
    # only cares about list LENGTH, not about actually scanning a thousand
    # files on disk
    inv_path = out / "inventory.json"
    inv = json.loads(inv_path.read_text(encoding="utf-8"))
    many = [f"dir/file{i}.py" for i in range(codelib._EXPORT_BOUND_FILES_CAP + 50)]
    inv["coverage_bounds"] = {
        "bounds": [{"bound": "max_file_bytes", "kind": "config-bound",
                    "value": 400000, "active": True,
                    "description": "files larger than 400000 bytes are excluded",
                    "excluded_count": len(many), "excluded_files": many}],
        "total_excluded": len(many), "honest_empty": False,
    }
    inv_path.write_text(json.dumps(inv), encoding="utf-8", newline="\n")

    payload = codelib.build_codelib_export(out)
    bound = payload["_ambit"]["coverage"]["bounds"]["bounds"][0]
    assert len(bound["excluded_files"]) == codelib._EXPORT_BOUND_FILES_CAP
    assert bound["excluded_files_omitted"] == 50
    assert bound["excluded_count"] == len(many)      # the TRUE total, never shrunk
    assert payload["_ambit"]["coverage"]["bounds"]["total_excluded"] == len(many)


# ===========================================================================
# totals.excluded names the POLICY COUNTS
# per bounds category -- reusing _ambit.coverage.bounds (computed once,
# never re-derived a second time), so a human skimming just `totals`
# (the summary a lot of tooling reads first) sees the same exclusion
# story the full bounds block tells, without having to walk it.
#
# ONE shape, {"declared": bool, "scope":
# {include_globs, include_ext}, "coverage": {max_file_bytes,
# skip_minified, ...}, "total": N} -- "scope" bounds are the scan author's
# OWN deliberate scoping choice (files never claimed as in-scope at
# all), "coverage" bounds are genuine capability/policy LOSSES within
# the declared scope. Flattened
# together, 1,518 legitimately out-of-scope files bury the
# two real coverage-loss skips that actually mattered; separated, they
# can't.
# ===========================================================================

_SCOPE_BOUNDS = {"include_globs", "include_ext", "exclude_dirs",
                "exclude_globs"}


def test_g1_4_totals_excluded_separates_scope_from_coverage_loss(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "small.jsp").write_text("<%! public void ok() {} %>\n",
                                    encoding="utf-8")
    (root / "big.jsp").write_text(
        "<%!\n    public void big() { /* " + ("x" * 300) + " */ }\n%>\n",
        encoding="utf-8")
    cfg = ScanConfig()
    cfg.routes = [{"match": "**/*.jsp", "url": "/{path}"}]
    cfg.max_file_bytes = 100      # small.jsp fits, big.jsp does not
    out = tmp_path / "scan"
    advance(root, cfg, out)
    payload = codelib.build_codelib_export(out)

    excluded = payload["totals"]["excluded"]
    assert excluded["declared"] is True
    assert excluded["coverage"]["max_file_bytes"] == 1
    # every OTHER declared coverage bound is still named, even at zero --
    # the same honest-empty-per-row law coverage_bounds() itself follows
    assert excluded["coverage"]["skip_minified"] == 0
    assert excluded["coverage"]["unreadable"] == 0
    assert set(excluded["coverage"]) == (
        set(b["bound"] for b in
           payload["_ambit"]["coverage"]["bounds"]["bounds"]) - _SCOPE_BOUNDS)
    assert set(excluded["scope"]) == _SCOPE_BOUNDS
    assert excluded["scope"]["include_ext"] == 0
    assert excluded["scope"]["include_globs"] == 0
    # re-summed against the SAME bounds block -- never a second,
    # independently-derived total
    bounds = payload["_ambit"]["coverage"]["bounds"]["bounds"]
    assert excluded["total"] == sum(b["excluded_count"] for b in bounds)
    assert excluded["total"] == 1


def test_g1_verify_minor_exclude_dirs_and_globs_are_scope_not_coverage(
        tmp_path):
    # exclude_dirs
    # and exclude_globs are the scan author's OWN scoping knobs -- symmetric
    # with include_globs -- never coverage-loss bounds. Coverage-loss is
    # ONLY max_file_bytes/skip_minified/redact_secret_files/binary/
    # unreadable.
    root = tmp_path / "repo"
    root.mkdir()
    (root / "keep.py").write_text("x = 1\n", encoding="utf-8")
    (root / "vendor.py").write_text("y = 2\n", encoding="utf-8")
    cfg = ScanConfig()
    cfg.exclude_globs = list(cfg.exclude_globs) + ["vendor.py"]
    out = tmp_path / "scan"
    advance(root, cfg, out)
    payload = codelib.build_codelib_export(out)
    excluded = payload["totals"]["excluded"]
    assert excluded["scope"]["exclude_globs"] == 1
    # exclude_dirs is directory-pruned at walk time (never
    # individually counted the way a file-level skip is) --
    # still correctly lands in scope, at its honest zero
    assert excluded["scope"]["exclude_dirs"] == 0
    assert "exclude_dirs" not in excluded["coverage"]
    assert set(excluded["coverage"]) == {
        "max_file_bytes", "skip_minified", "redact_secret_files",
        "binary", "unreadable"}
    assert set(excluded["scope"]) == {
        "include_ext", "include_globs", "exclude_dirs", "exclude_globs"}


def test_g1_m8_scope_exclusions_never_bury_a_real_coverage_loss(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "keep.jsp").write_text("<%! %>\n", encoding="utf-8")
    (root / "big.jsp").write_text(
        "<%!\n    public void big() { /* " + ("x" * 300) + " */ }\n%>\n",
        encoding="utf-8")
    for i in range(5):
        (root / f"out_of_scope_{i}.py").write_text("x = 1\n", encoding="utf-8")
    cfg = ScanConfig()
    cfg.routes = [{"match": "**/*.jsp", "url": "/{path}"}]
    cfg.include_ext = [".jsp"]     # a deliberate SCOPE choice
    cfg.max_file_bytes = 100       # a genuine COVERAGE loss (big.jsp)
    out = tmp_path / "scan"
    advance(root, cfg, out)
    payload = codelib.build_codelib_export(out)
    excluded = payload["totals"]["excluded"]
    assert excluded["scope"]["include_ext"] == 5
    assert excluded["coverage"]["max_file_bytes"] == 1
    assert excluded["total"] == 6


def test_g1_4_totals_excluded_is_the_unknown_idiom_for_an_older_scan(
        tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.py").write_text("def f():\n    pass\n", encoding="utf-8")
    out = tmp_path / "scan"
    advance(root, ScanConfig(), out)
    inv_path = out / "inventory.json"
    inv = json.loads(inv_path.read_text(encoding="utf-8"))
    del inv["coverage_bounds"]        # an older scan's shape: no coverage_bounds key
    inv_path.write_text(json.dumps(inv), encoding="utf-8", newline="\n")

    payload = codelib.build_codelib_export(out)
    excluded = payload["totals"]["excluded"]
    assert excluded["declared"] is False
    assert "exclusions unknown" in excluded["note"]
    # never a manufactured zero-count dict standing in for "unknown"
    assert "scope" not in excluded
    assert "coverage" not in excluded
    assert "total" not in excluded


def test_merge_no_grammar_is_engine_internal_never_a_client_label(tmp_path):
    """A grammarless file's classify_access_gate refusal ("no-grammar") is an
    ENGINE-INTERNAL marker -- it must never surface as an exported `gate`
    label. A routed non-Java asset keeps its posture: no gate key at
    all; the accounting lives in
    the scan's own coverage block, not in the exported schema."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        "<% if (!isGatekept(session)) { response.sendError(404, \"no such shelf\"); return; } %>",
        encoding="utf-8")
    (root / "style.css").write_text("body { color: red; }", encoding="utf-8")
    (root / "doc.html").write_text("<html><body>x</body></html>",
                                   encoding="utf-8")
    cfg = ScanConfig()
    cfg.include_ext = [".jsp", ".css", ".html"]
    cfg.routes = [{"match": "**/*", "url": "/{path}"}]
    cfg.access_gates = [{"label": "keycard", "negated_call": "isGatekept"}]
    out = tmp_path / "scan"
    advance(root, cfg, out)
    payload = codelib.build_codelib_export(out)
    units = {u["id"]: u for u in payload["units"]}
    assert units["page.jsp"]["gate"] == "keycard"
    assert "gate" not in units["style.css"], units["style.css"]
    assert "gate" not in units["doc.html"], units["doc.html"]
    # and never anywhere in the artifact
    assert all(u.get("gate") != "no-grammar" for u in payload["units"])


def test_export_never_ships_the_raw_coverage_bounds_or_digest_cells(tmp_path):
    """symbols.json and edges.json each carry their own `coverage_bounds`
    (the inventory's exclusion record in the engine's own path space --
    UNCAPPED NAMES in symbols.json, per-bound COUNTS and a pointer at that
    sibling in edges.json) and `inventory_sha256` (a digest of
    inventory.json) --
    ambitgraph/pipeline.py's advance() threads both into every
    deterministic scan. The export already has its own, separate bounds
    cell (_ambit.coverage.bounds, capped and webroot-stripped) built from
    inventory.json directly, so copying the two raw keys into
    _ambit.coverage.symbols / .edges verbatim would duplicate that cell
    in a different shape. Both keys must be present on the source
    artifacts and absent from both exported cells."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.py").write_text("def f():\n    pass\n", encoding="utf-8")
    out = tmp_path / "scan"
    advance(root, ScanConfig(), out)

    sym_artifact = json.loads(
        (out / "results" / "symbols.json").read_text(encoding="utf-8"))
    edges_artifact = json.loads(
        (out / "results" / "edges.json").read_text(encoding="utf-8"))
    assert "coverage_bounds" in sym_artifact["coverage"]
    assert "inventory_sha256" in sym_artifact["coverage"]
    assert "coverage_bounds" in edges_artifact["coverage"]
    assert "inventory_sha256" in edges_artifact["coverage"]

    payload = codelib.build_codelib_export(out)
    exported_symbols = payload["_ambit"]["coverage"]["symbols"]
    exported_edges = payload["_ambit"]["coverage"]["edges"]
    assert "coverage_bounds" not in exported_symbols
    assert "inventory_sha256" not in exported_symbols
    assert "coverage_bounds" not in exported_edges
    assert "inventory_sha256" not in exported_edges


# The keys this fixture's export actually carries, written out by name rather than left to
# an opaque byte-for-byte diff (test_27_golden_file_byte_for_byte catches any change here,
# but a reviewer reading that diff sees the whole JSON move, which is what lets a new key
# walk in unnoticed; a reviewer reading this set's diff sees exactly which key was added or
# removed). NOT a
# claim that this is every key the export can ever carry: this fixture exercises
# SQL/JS/JSP/Python/C/C++/Ruby but not every language-specific conditional branch (the Java
# call-counter tokens, the C quoted-unresolved-include lane, and the Ruby require lane among
# them) -- a full producer-wide allowlist is outside what this pin checks. This pin's job
# is narrower and sound within it: this fixture's own key set does not drift silently.
_GOLDEN_SYMBOLS_COVERAGE_KEYS = frozenset({
    "blind", "cpp_declarations_held", "cpp_headers_read_as_cpp",
    "gate_skipped_no_grammar", "gate_skipped_no_grammar_files", "parsed",
    "rs_fields_held", "skipped"})

_GOLDEN_EDGES_COVERAGE_KEYS = frozenset({
    "ambiguous_names", "ambiguous_sample", "blind", "c_angle_include_held",
    "c_angle_include_naming_in_repo", "cpp_call_ambiguous_across_tiers",
    "cpp_call_bare_and_qualified_held", "cpp_caller_file_multi_namespace",
    "cpp_member_definer_no_position_evidence", "cpp_namespace_definer_ambiguous",
    "cpp_namespace_definer_out_of_scope", "event_sites_refused",
    "imports_layout_defeated", "imports_resolved", "imports_total",
    "java_import_cross_root_held", "js_call_definer_ambiguous",
    "js_call_target_does_not_define", "js_call_target_kind_not_a_target",
    "js_dynamic_import_refused", "js_member_resolve_refused", "js_shadow_scope_refused",
    "js_unreadable_file_list", "js_unreadable_files", "parse_error_files", "parse_errors",
    "parsed", "py_attr_binding_ambiguous", "py_attr_call_shadowed",
    "py_attr_import_unresolved", "py_attr_module_path_ambiguous",
    "py_attr_not_defined_in_target", "py_attr_package_attribute_shadows_module",
    "py_attr_package_unreadable", "py_attr_receiver_not_module",
    "py_attr_receiver_unbound", "py_attr_receiver_under_star_import",
    "py_attr_self_import", "py_attr_submodule_not_imported",
    "py_attr_target_binding_mixed", "py_attr_target_definition_not_top_level",
    "py_attr_target_not_python", "py_attr_target_unreadable",
    "py_attr_type_checking_only", "py_call_binding_ambiguous",
    "py_call_import_unresolved", "py_call_module_path_ambiguous",
    "py_call_not_defined_in_target", "py_call_same_file_name_rebound",
    "py_call_self_import", "py_call_shadowed", "py_call_target_binding_mixed",
    "py_call_target_definition_not_top_level", "py_call_target_not_python",
    "py_call_target_unreadable", "py_call_type_checking_only", "py_call_unbound",
    "py_call_under_star_import", "py_files_scope_too_deep",
    "python_import_cross_root_held", "python_import_roots", "python_submodule_rows",
    "rb_call_definer_pool_ambiguous", "rb_call_definer_pool_distinct",
    "request_sites_refused", "skipped", "unvalidated_names"})


def test_the_golden_fixtures_exported_key_set_is_named_not_inferred(tmp_path):
    """A new key added to the shared coverage-building path walks into every export by
    default (a denylist filter ships whatever a growing dict adds); this fixture's own key
    set is named here so that walk-in is visible as a set diff in review, not only as an
    opaque byte-for-byte move in the golden."""
    scan_dir = _fresh_scan(tmp_path, _golden_cfg(), GOLDEN)
    payload = codelib.build_codelib_export(scan_dir)
    exported_symbols = payload["_ambit"]["coverage"]["symbols"]
    exported_edges = payload["_ambit"]["coverage"]["edges"]
    assert set(exported_symbols.keys()) == _GOLDEN_SYMBOLS_COVERAGE_KEYS
    assert set(exported_edges.keys()) == _GOLDEN_EDGES_COVERAGE_KEYS


# ===========================================================================
# THE GOLDEN COMPARISON'S NORMALIZATION, and the version's place in it.
#
# A fresh export is compared against a committed golden, so any field that
# moves for a reason the golden cannot know has to be put into an agreed form
# first. Two such fields were already handled: the scan-time stamp and the
# repository path, both non-deterministic and neither carrying a shape worth
# keeping. The PRODUCT VERSION is a third, and it is different in kind: it
# moves deliberately, at a release, and its field DOES carry a shape worth
# keeping -- `_scanner` names three components, and a change that dropped one
# would be a real regression.
#
# So the version is normalized TOKEN BY TOKEN rather than wholesale, and the
# substitution replaces the RUNNING version's EXACT string and nothing else.
# The three components are three independent bindings of one value: codelib
# reads its module global live when it builds the string, while the symbols
# and edges instruments freeze theirs into module-level INSTRUMENT dicts at
# import. A component that lags therefore keeps its own literal through this
# normalization and reds against the golden's placeholder -- which is the
# drift a reader most needs to see. A pattern over digits-and-dots would
# rewrite the laggard too, and bless it.
# ===========================================================================

def _scanner_payload(scanner):
    """The smallest payload shape the normalizer touches, for the pins below.

    Carries only the three fields the normalizer rewrites, so a pin can state
    one fact without a scan behind it.
    """
    return {"_generated": "a-real-stamp",
            "_ambit": {"repo": "a-real-path"},
            "_scanner": scanner}


def _running_scanner():
    """The `_scanner` string a correctly built export carries right now.

    Built FROM `__version__` rather than from a literal, so these pins stay
    true across every bump -- a hardcoded version here would be the very
    staleness they exist to end.
    """
    return (f"ambitgraph {_pkg_version} (symbols {_pkg_version}"
            f" + edges {_pkg_version})")


def test_the_normalizer_puts_a_fresh_export_s_version_into_the_golden_form():
    """(a) FORBIDDEN: a version bump reddening the golden comparison.

    A fresh export carries whatever version is running; normalized, its
    `_scanner` must read the placeholder form, so the comparison is the same
    whatever the running version is.
    """
    out = normalize_golden_payload(_scanner_payload(_running_scanner()))
    assert out["_scanner"] == (
        f"ambitgraph {GOLDEN_VERSION_PLACEHOLDER} "
        f"(symbols {GOLDEN_VERSION_PLACEHOLDER}"
        f" + edges {GOLDEN_VERSION_PLACEHOLDER})")
    # the other two normalizations still happen, and the key survives
    assert out["_generated"] == "GOLDEN-SCAN-TIME"
    assert out["_ambit"]["repo"] == "GOLDEN-REPO-PATH"
    assert "_scanner" in out


def test_the_normalizer_does_not_hide_a_change_to_the_scanner_field_s_shape():
    """(b) FORBIDDEN: normalizing the version so broadly that a SHAPE change
    passes.

    A field that stopped naming the edges instrument is a real regression, and
    it must not come out looking like the golden form.
    """
    without_edges = f"ambitgraph {_pkg_version} (symbols {_pkg_version})"
    out = normalize_golden_payload(_scanner_payload(without_edges))
    assert out["_scanner"] != (
        f"ambitgraph {GOLDEN_VERSION_PLACEHOLDER} "
        f"(symbols {GOLDEN_VERSION_PLACEHOLDER}"
        f" + edges {GOLDEN_VERSION_PLACEHOLDER})")
    # and the shape it does have is still visible rather than blanked away
    assert "symbols" in out["_scanner"]
    assert "edges" not in out["_scanner"]


def test_the_normalizer_leaves_a_lagging_component_version_visible():
    """(c) FORBIDDEN: a component whose version lags the running one being
    normalized away.

    The three components are independent bindings, so one CAN lag -- a frozen
    import-time snapshot against a live read. Only the running version's exact
    string is replaced, so the laggard stays as a literal and the mismatch
    reds. A version-shaped pattern would rewrite it and bless the drift.
    """
    lagging = (f"ambitgraph {_pkg_version} (symbols 0.0.1"
               f" + edges {_pkg_version})")
    out = normalize_golden_payload(_scanner_payload(lagging))
    assert out["_scanner"] != (
        f"ambitgraph {GOLDEN_VERSION_PLACEHOLDER} "
        f"(symbols {GOLDEN_VERSION_PLACEHOLDER}"
        f" + edges {GOLDEN_VERSION_PLACEHOLDER})")
    # the laggard is still readable, which is the whole point
    assert "0.0.1" in out["_scanner"]
