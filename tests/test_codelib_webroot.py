"""The codelib export speaks the codebase's own webroot-relative id space.

Ids inside the declared webroot are webroot-relative ("about.jsp", not
"webapp/about.jsp"); a path outside it (a "sidecar/..." tool) keeps its full
repo-relative id, because it has no webroot-relative form at all.

Fixture: tests/fixtures/codelib/g1-webroot/ -- a JSP codebase-root shape, a
`webapp/` webroot beside a sibling `sidecar/`. Routes through the REAL
loader end to end: pipeline.advance() -> a real scan directory ->
codelib.build_codelib_export(), never a hand-built symbols.json/
edges.json. Exercises every unit-id-bearing field in one pass: `id`
(webapp/about.jsp -> about.jsp), `inc[]` (a real `<%@ include %>` of a
WEB-INF helper), `js[]` (a real `<script src=...>` asset reference),
`calls[].u` (a real cross-file JSP method call), and the table index's
`ddl` owner list (a real `.sql` DDL file) -- plus route_denied_by
wired through to the export for a unit web.xml denies.
"""
import json

import pytest

from ambitgraph.config import ScanConfig
from ambitgraph.pipeline import advance
from ambitgraph import codelib

import _samples  # tests/_samples.py

#: the webroot repository of the codelib family, its page samples under their page names
FIXTURE = _samples.family("codelib") / "g1-webroot"


def _scan(tmp_path):
    import shutil
    root = tmp_path / "repo"
    shutil.copytree(FIXTURE, root)
    out = tmp_path / "scan"
    cfg = ScanConfig()
    cfg.webroot = "webapp"
    cfg.routes = [{"match": "webapp/**/*.jsp", "url": "/{path}"}]
    cfg.asset_roots = ["js/"]
    advance(root, cfg, out)
    return out


def test_ids_are_webroot_relative_inside_the_webroot(tmp_path):
    scan_dir = _scan(tmp_path)
    payload = codelib.build_codelib_export(scan_dir)
    ids = {u["id"] for u in payload["units"]}
    assert "about.jsp" in ids
    assert "admin.jsp" in ids
    assert "WEB-INF/shared/helper.jsp" in ids
    assert "js/app.js" in ids
    assert "db/schema.sql" in ids
    # never the engine's own webroot-prefixed internal path
    assert "webapp/about.jsp" not in ids
    assert "webapp/WEB-INF/shared/helper.jsp" not in ids


def test_path_outside_webroot_keeps_its_full_repo_relative_id(tmp_path):
    scan_dir = _scan(tmp_path)
    payload = codelib.build_codelib_export(scan_dir)
    ids = {u["id"] for u in payload["units"]}
    assert "sidecar/tool.py" in ids


def test_include_edge_target_is_stripped_consistently_with_id(tmp_path):
    scan_dir = _scan(tmp_path)
    payload = codelib.build_codelib_export(scan_dir)
    by_id = {u["id"]: u for u in payload["units"]}
    assert by_id["about.jsp"]["inc"] == ["WEB-INF/shared/helper.jsp"]


def test_reference_edge_target_is_stripped_consistently_with_id(tmp_path):
    scan_dir = _scan(tmp_path)
    payload = codelib.build_codelib_export(scan_dir)
    by_id = {u["id"]: u for u in payload["units"]}
    assert by_id["about.jsp"]["js"] == ["js/app.js"]


def test_calls_target_is_stripped_consistently_with_id(tmp_path):
    scan_dir = _scan(tmp_path)
    payload = codelib.build_codelib_export(scan_dir)
    by_id = {u["id"]: u for u in payload["units"]}
    calls = by_id["about.jsp"]["calls"]
    assert calls == [{"u": "WEB-INF/shared/helper.jsp", "n": 1}]


def test_table_ddl_owner_is_stripped_consistently_with_id(tmp_path):
    scan_dir = _scan(tmp_path)
    payload = codelib.build_codelib_export(scan_dir)
    assert payload["tables"]["t"]["ddl"] == ["db/schema.sql"]
    by_id = {u["id"]: u for u in payload["units"]}
    assert {r["t"]: r["v"] for r in by_id["db/schema.sql"]["tables"]}["t"] == "ddl"
    assert {r["t"]: r["v"] for r in by_id["about.jsp"]["tables"]}["t"] == "r"


def test_denied_unit_route_null_and_route_denied_by_reach_the_export(tmp_path):
    scan_dir = _scan(tmp_path)
    payload = codelib.build_codelib_export(scan_dir)
    by_id = {u["id"]: u for u in payload["units"]}
    admin = by_id["admin.jsp"]
    assert admin["route"] is None
    assert admin["route_denied_by"] == "/admin.jsp"
    assert admin["gate"] == "internal"
    assert admin["routedness"] == "internal"
    assert "route_unrouted" not in admin


def test_web_inf_unit_gets_route_unrouted_in_the_export(tmp_path):
    scan_dir = _scan(tmp_path)
    payload = codelib.build_codelib_export(scan_dir)
    by_id = {u["id"]: u for u in payload["units"]}
    helper = by_id["WEB-INF/shared/helper.jsp"]
    assert helper["route"] is None
    assert helper["route_unrouted"] == \
        "under WEB-INF — never served by any servlet container"
    assert "route_denied_by" not in helper


def test_webroot_relative_route_text_matches_the_served_url_space(tmp_path):
    # route text is webroot-relative too, wired end to end alongside the id
    # stripping: "/about.jsp", never "/webapp/about.jsp".
    scan_dir = _scan(tmp_path)
    payload = codelib.build_codelib_export(scan_dir)
    by_id = {u["id"]: u for u in payload["units"]}
    assert by_id["about.jsp"]["route"] == "/about.jsp"


def test_strip_webroot_is_a_no_op_for_dot_and_empty_webroot():
    from ambitgraph import codelib as cl
    assert cl._strip_webroot("shared/util.jsp", ".") == "shared/util.jsp"
    assert cl._strip_webroot("shared/util.jsp", "") == "shared/util.jsp"


def test_m2_dot_webroot_golden_export_matches_the_committed_golden(
        tmp_path):
    # the golden-parity assertion: runs the SAME golden fixture/config
    # test_codelib_export.py's own test_27 uses through the real loader
    # and diffs against the committed expected-export.json -- proof, not
    # assumption, that webroot "." (this fixture's own config) leaves the
    # byte-stable export untouched by the webroot stripping.
    from test_codelib_export import (GOLDEN, _fresh_scan, _golden_cfg,
                                     normalize_golden_payload)
    scan_dir = _fresh_scan(tmp_path, _golden_cfg(), GOLDEN)
    out_path = tmp_path / "export.json"
    codelib.write_codelib_export(scan_dir, out_path, generated_at_export="GOLDEN")
    # the SAME normalization test_27 uses, called rather than re-typed: the two
    # pins compare against one golden, so a field normalized in one and not the
    # other would redden whichever pin was forgotten
    payload = normalize_golden_payload(
        json.loads(out_path.read_text(encoding="utf-8")))
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
    expected_path = GOLDEN.parent / "expected-export.json"
    assert text == expected_path.read_text(encoding="utf-8")







def test_b1_no_exported_grp_starts_with_the_declared_webroot(tmp_path):
    scan_dir = _scan(tmp_path)
    payload = codelib.build_codelib_export(scan_dir)
    for u in payload["units"]:
        assert not u["grp"].startswith("webapp"), \
            f"{u['id']!r} leaked engine-space group {u['grp']!r}"


def test_b1_export_wide_grp_values_match_expected(tmp_path):
    scan_dir = _scan(tmp_path)
    payload = codelib.build_codelib_export(scan_dir)
    by_id = {u["id"]: u for u in payload["units"]}
    assert by_id["about.jsp"]["grp"] == "(root)"
    assert by_id["db/schema.sql"]["grp"] == "db"
    assert by_id["sidecar/tool.py"]["grp"] == "sidecar"


def test_m3_role_bearing_route_note_reaches_the_export(tmp_path):
    import shutil
    root = tmp_path / "repo"
    shutil.copytree(FIXTURE, root)
    # add a role-bearing constraint on a NEW unit under the existing
    # fixture's webapp/ webroot, alongside the existing deny-all one
    (root / "webapp" / "restricted.jsp").write_text("<%! %>\n", encoding="utf-8")
    web_xml = root / "webapp" / "WEB-INF" / "web.xml"
    web_xml.write_text(
        web_xml.read_text(encoding="utf-8").replace(
            "</web-app>",
            "    <security-constraint>\n"
            "        <web-resource-collection>\n"
            "            <url-pattern>/restricted.jsp</url-pattern>\n"
            "        </web-resource-collection>\n"
            "        <auth-constraint><role-name>keycard</role-name>"
            "</auth-constraint>\n"
            "    </security-constraint>\n"
            "</web-app>"),
        encoding="utf-8")
    out = tmp_path / "scan"
    cfg = ScanConfig()
    cfg.webroot = "webapp"
    cfg.routes = [{"match": "webapp/**/*.jsp", "url": "/{path}"}]
    cfg.asset_roots = ["js/"]
    advance(root, cfg, out)
    payload = codelib.build_codelib_export(out)
    by_id = {u["id"]: u for u in payload["units"]}
    restricted = by_id["restricted.jsp"]
    assert restricted["route"] == "/restricted.jsp"
    assert restricted["route_note"] == "container role-restricted: keycard"
    assert restricted["routedness"] == "web-routed"


# ===========================================================================
# _ambit.coverage.bounds[].excluded_files and the web.xml path in the
# web.xml blind sentence speak the webroot-relative id space too --
# stripped at the export boundary, same as id/inc/js/calls/tables' ddl
# owners.
# ===========================================================================

def test_m4_bounds_excluded_files_under_webroot_are_stripped(tmp_path):
    root = tmp_path / "repo"
    (root / "webapp").mkdir(parents=True)
    (root / "webapp" / "keep.jsp").write_text("<%! %>\n", encoding="utf-8")
    # "aboutpage.jsp" is deliberately padded past the 20-byte bound so it
    # is excluded while "keep.jsp" (8 bytes) survives -- a scan with zero
    # scannable files refuses outright (unrelated to this test)
    (root / "webapp" / "aboutpage.jsp").write_text(
        "<%! %>" + " " * 20 + "\n", encoding="utf-8")
    (root / "sidecar").mkdir()
    (root / "sidecar" / "toolpadded.py").write_text(
        "#" + " " * 20 + "\n", encoding="utf-8")
    out = tmp_path / "scan"
    cfg = ScanConfig()
    cfg.webroot = "webapp"
    cfg.max_file_bytes = 20
    advance(root, cfg, out)
    payload = codelib.build_codelib_export(out)
    bounds = {b["bound"]: b for b in
             payload["_ambit"]["coverage"]["bounds"]["bounds"]}
    excluded = bounds["max_file_bytes"]["excluded_files"]
    assert "aboutpage.jsp" in excluded          # webroot-stripped
    assert "webapp/aboutpage.jsp" not in excluded
    assert "sidecar/toolpadded.py" in excluded     # outside webroot, unchanged
    assert excluded == sorted(excluded)         # re-sorted after stripping


def test_m4_web_xml_path_in_blind_sentence_is_stripped_at_export(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "webapp").mkdir()
    (root / "webapp" / "index.jsp").write_text("<%! %>\n", encoding="utf-8")
    out = tmp_path / "scan"
    cfg = ScanConfig()
    cfg.webroot = "webapp"
    cfg.routes = [{"match": "webapp/**/*.jsp", "url": "/{path}"}]
    advance(root, cfg, out)
    payload = codelib.build_codelib_export(out)
    blind = payload["_ambit"]["coverage"]["symbols"]["blind"]
    assert any("no web.xml at WEB-INF/web.xml" in s for s in blind)
    assert not any("webapp/WEB-INF/web.xml" in s for s in blind)


def test_m4_dot_webroot_bounds_and_blind_sentence_unaffected(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "keep.jsp").write_text("<%! %>\n", encoding="utf-8")
    (root / "bigpage.jsp").write_text(
        "<%! %>" + " " * 20 + "\n", encoding="utf-8")
    out = tmp_path / "scan"
    cfg = ScanConfig(routes=[{"match": "*.jsp", "url": "/{path}"}],
                     max_file_bytes=20)
    advance(root, cfg, out)
    payload = codelib.build_codelib_export(out)
    bounds = {b["bound"]: b for b in
             payload["_ambit"]["coverage"]["bounds"]["bounds"]}
    assert "bigpage.jsp" in bounds["max_file_bytes"]["excluded_files"]
    blind = payload["_ambit"]["coverage"]["symbols"]["blind"]
    assert any("no web.xml at WEB-INF/web.xml" in s for s in blind)


# ===========================================================================
# Webroot stripping can make two
# DIFFERENT source files collide on the SAME exported id -- a file
# under the webroot ("webapp/js/app.js" -> stripped "js/app.js") and an
# unrelated sibling OUTSIDE it that happens to already be named "js/
# app.js" (kept unstripped, since it has no webroot-relative form).
# reconcile_totals must refuse the whole export rather than silently
# aliasing two real files onto one id.
# ===========================================================================

def test_m6_colliding_ids_after_stripping_refuse_the_export(tmp_path):
    root = tmp_path / "repo"
    (root / "webapp" / "js").mkdir(parents=True)
    (root / "webapp" / "js" / "app.js").write_text(
        "console.log('inside webroot');\n", encoding="utf-8")
    (root / "js").mkdir()
    (root / "js" / "app.js").write_text(
        "console.log('sibling, outside webroot');\n", encoding="utf-8")
    out = tmp_path / "scan"
    cfg = ScanConfig()
    cfg.webroot = "webapp"
    advance(root, cfg, out)
    with pytest.raises(codelib.ExportError) as exc_info:
        codelib.build_codelib_export(out)
    assert "js/app.js" in str(exc_info.value)


def test_m6_no_collision_when_ids_are_genuinely_distinct(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "webapp").mkdir()
    (root / "webapp" / "about.jsp").write_text("<%! %>\n", encoding="utf-8")
    (root / "sidecar").mkdir()
    (root / "sidecar" / "tool.py").write_text("print(1)\n", encoding="utf-8")
    out = tmp_path / "scan"
    cfg = ScanConfig()
    cfg.webroot = "webapp"
    advance(root, cfg, out)
    payload = codelib.build_codelib_export(out)      # must not raise
    ids = [u["id"] for u in payload["units"]]
    assert len(ids) == len(set(ids))


# ===========================================================================
# A unit's "parent" field is a FULL
# "file::hook" anchor (draft_map.json's own format, harvest.py's
# parent_anchor) -- the file half is a real repo-relative unit id and
# must be webroot-stripped at the export boundary exactly like every
# other unit-id-bearing field; the hook half (after "::") is not a path
# and must never be touched.
# ===========================================================================

def test_n1_parent_anchor_file_half_is_stripped_hook_half_untouched(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "webapp").mkdir()
    (root / "webapp" / "parent.jsp").write_text("<%! %>\n", encoding="utf-8")
    (root / "webapp" / "child.jsp").write_text("<%! %>\n", encoding="utf-8")
    out = tmp_path / "scan"
    cfg = ScanConfig()
    cfg.webroot = "webapp"
    advance(root, cfg, out)

    draft_map = {
        "units": [
            {"file": "webapp/child.jsp", "anchor": "webapp/child.jsp::root",
             "parent": "webapp/parent.jsp::someHook"},
        ],
    }
    (out / "map" / "draft_map.json").write_text(
        json.dumps(draft_map), encoding="utf-8", newline="\n")

    payload = codelib.build_codelib_export(out)
    by_id = {u["id"]: u for u in payload["units"]}
    assert by_id["child.jsp"]["parent"] == "parent.jsp::someHook"


def test_n1_parent_anchor_outside_webroot_keeps_its_full_file_id(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "webapp").mkdir()
    (root / "webapp" / "child.jsp").write_text("<%! %>\n", encoding="utf-8")
    (root / "sidecar").mkdir()
    (root / "sidecar" / "helper.py").write_text("def f(): pass\n", encoding="utf-8")
    out = tmp_path / "scan"
    cfg = ScanConfig()
    cfg.webroot = "webapp"
    advance(root, cfg, out)

    draft_map = {
        "units": [
            {"file": "webapp/child.jsp", "anchor": "webapp/child.jsp::root",
             "parent": "sidecar/helper.py::main"},
        ],
    }
    (out / "map" / "draft_map.json").write_text(
        json.dumps(draft_map), encoding="utf-8", newline="\n")

    payload = codelib.build_codelib_export(out)
    by_id = {u["id"]: u for u in payload["units"]}
    assert by_id["child.jsp"]["parent"] == "sidecar/helper.py::main"


def test_note_m6_collision_message_names_the_colliding_source_files(
        tmp_path):
    # The collision error must
    # name the colliding SOURCE files (the pre-stripping uids), not just
    # the shared exported id -- a human debugging a real collision needs
    # to know WHICH two files to rename/move, not just that "js/app.js"
    # happened twice.
    root = tmp_path / "repo"
    (root / "webapp" / "js").mkdir(parents=True)
    (root / "webapp" / "js" / "app.js").write_text(
        "console.log('inside webroot');\n", encoding="utf-8")
    (root / "js").mkdir()
    (root / "js" / "app.js").write_text(
        "console.log('sibling, outside webroot');\n", encoding="utf-8")
    out = tmp_path / "scan"
    cfg = ScanConfig()
    cfg.webroot = "webapp"
    advance(root, cfg, out)
    with pytest.raises(codelib.ExportError) as exc_info:
        codelib.build_codelib_export(out)
    msg = str(exc_info.value)
    assert "webapp/js/app.js" in msg
    assert "js/app.js" in msg
