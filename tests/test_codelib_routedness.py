"""Wiring: the codelib deliverable's `routedness` column derives from
symbols.py's web.xml-blanked parse, not a second computation.
Routes through the real loader end to end -- pipeline.advance() -> a real
scan directory -> codelib.build_codelib_export -- never a hand-built
symbols.json.
"""
import json
from pathlib import Path

from ambitgraph.config import ScanConfig
from ambitgraph.pipeline import advance
from ambitgraph import codelib


def _scan(tmp_path, root):
    out = tmp_path / "scan"
    advance(root, ScanConfig(), out)
    return out


def test_routedness_present_on_every_unit_when_no_web_xml(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "index.jsp").write_text("<%! %>\n", encoding="utf-8")
    scan_dir = _scan(tmp_path, root)
    payload = codelib.build_codelib_export(scan_dir)
    unit = next(u for u in payload["units"] if u["id"] == "index.jsp")
    assert unit["routedness"] == "unknown — no readable web.xml"


def test_routedness_wired_end_to_end_web_routed_vs_internal(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "index.jsp").write_text("<%! %>\n", encoding="utf-8")
    (root / "admin.jsp").write_text("<%! %>\n", encoding="utf-8")
    web_inf = root / "WEB-INF"
    web_inf.mkdir()
    web_inf.joinpath("web.xml").write_text(
        "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
        "<!-- deployment descriptor of the two-page routedness sample -->\n"
        "<web-app xmlns=\"https://jakarta.ee/xml/ns/jakartaee\"\n"
        "  xmlns:xsi=\"http://www.w3.org/2001/XMLSchema-instance\"\n"
        "  xsi:schemaLocation=\"https://jakarta.ee/xml/ns/jakartaee\n"
        "      https://jakarta.ee/xml/ns/jakartaee/web-app_6_0.xsd\"\n"
        "  version=\"6.0\">\n"
        "    <!-- admin.jsp is denied to every caller; index.jsp is not listed -->\n"
        "    <security-constraint>\n"
        "        <display-name>Back office lock</display-name>\n"
        "        <web-resource-collection>\n"
        "            <web-resource-name>Back office</web-resource-name>\n"
        "            <url-pattern>/admin.jsp</url-pattern>\n"
        "        </web-resource-collection>\n"
        "        <!-- empty: no caller holds a listed role -->\n"
        "        <auth-constraint/>\n"
        "    </security-constraint>\n"
        "</web-app>\n", encoding="utf-8")
    scan_dir = _scan(tmp_path, root)
    payload = codelib.build_codelib_export(scan_dir)
    by_id = {u["id"]: u for u in payload["units"]}
    assert by_id["index.jsp"]["routedness"] == "web-routed"
    assert by_id["admin.jsp"]["routedness"] == "internal"


def test_routedness_key_present_in_declared_order():
    assert "routedness" in codelib.UNIT_KEY_ORDER
    assert codelib.UNIT_KEY_ORDER.index("routedness") == \
        codelib.UNIT_KEY_ORDER.index("route") + 1


def test_a_scan_predating_routedness_reads_in_plain_words(tmp_path):
    # A symbols.json written by code that predates the routedness
    # classification has NO "routedness" key on its file rows at all
    # -- f.get("routedness") reads None, and emitting that null straight
    # into the customer export would be a silent, unexplained gap, so the
    # export names the gap in plain words instead of a bare null.
    # Simulated here by stripping the key from a REAL, freshly-written
    # symbols.json (routing through the real loader for everything except
    # the one thing that cannot be re-run: old code).
    root = tmp_path / "repo"
    root.mkdir()
    (root / "index.jsp").write_text("<%! %>\n", encoding="utf-8")
    scan_dir = _scan(tmp_path, root)
    sym_path = scan_dir / "results" / "symbols.json"
    payload = json.loads(sym_path.read_text(encoding="utf-8"))
    for f in payload["files"]:
        f.pop("routedness", None)
    sym_path.write_text(json.dumps(payload), encoding="utf-8")
    export = codelib.build_codelib_export(scan_dir)
    unit = next(u for u in export["units"] if u["id"] == "index.jsp")
    assert unit["routedness"] == \
        "unknown — scan predates routedness classification"
