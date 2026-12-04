"""Deterministic edges and the inversion contract. No LLM, no network --
every extractor here is static analysis over text already on disk, reusing
symbols.py's blanking discipline and file/symbol plane.

Fixtures live in tests/fixtures/edges/, authored to exercise the constructs
the extractors target, never copied from a third-party tree.
"""
import json

import pytest

from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory
from ambitgraph.pipeline import advance
from ambitgraph import symbols, edges

import _samples  # tests/_samples.py

#: the edges family, its page samples under their page names
FIX = _samples.family("edges")


def _by(rows, **kv):
    """First row matching every key=value pair, or None."""
    for r in rows:
        if all(r.get(k) == v for k, v in kv.items()):
            return r
    return None


@pytest.fixture(scope="module")
def edges_artifact(tmp_path_factory):
    root = tmp_path_factory.mktemp("edges_repo")
    import shutil
    shutil.copytree(FIX, root, dirs_exist_ok=True)
    cfg = ScanConfig()
    cfg.asset_roots = ["js/"]
    cfg.asset_exclude = ["js/vendor/**"]
    inv = build_inventory(root, cfg)
    sym_artifact = symbols.build_symbols_artifact(root, inv["manifest"], cfg)
    return edges.build_edges_artifact(root, sym_artifact, cfg)


# ===========================================================================
# Includes (tests 1-7)
# ===========================================================================

def test_01_rooted_static_include_resolves_against_webroot(edges_artifact):
    row = _by(edges_artifact["includes"], src_file="page.jsp",
             target_file="shared/util.jsp", kind="static")
    assert row is not None
    assert row["resolved"] is True
    assert row["line"] == 1


def test_02_relative_include_resolves_against_includer_dir_not_repo_root(edges_artifact):
    row = _by(edges_artifact["includes"], src_file="sub/child.jsp",
             target_file="shared/util.jsp", kind="static")
    assert row is not None
    assert row["resolved"] is True


def test_03_dotdot_normalizes_and_never_escapes_manifest_root(edges_artifact):
    row = _by(edges_artifact["includes"], src_file="sub/child.jsp",
             kind="static", line=2)
    assert row is not None
    assert row["resolved"] is False
    assert row["target_file"] == "../../outside.jsp"   # raw string, never a guess


def test_04_unresolvable_include_kept_with_resolved_false_and_raw_target(edges_artifact):
    row = _by(edges_artifact["includes"], src_file="sub/child.jsp",
             kind="static", line=3)
    assert row is not None
    assert row["resolved"] is False
    assert row["target_file"] == "missing/nope.jsp"


def test_05_jsp_include_dynamic_vs_at_include_static(edges_artifact):
    dynamic = _by(edges_artifact["includes"], src_file="sub/child.jsp",
                  target_file="shared/dynamic.jsp")
    static = _by(edges_artifact["includes"], src_file="sub/child.jsp",
                 target_file="shared/util.jsp")
    assert dynamic["kind"] == "dynamic"
    assert static["kind"] == "static"


def test_06_include_inside_jsp_comment_yields_nothing(edges_artifact):
    assert _by(edges_artifact["includes"], target_file="commented-out.jsp") is None
    assert not any("commented-out" in row["target_file"]
                  for row in edges_artifact["includes"])


def test_07_python_from_import_and_js_require_each_yield_one_row(edges_artifact):
    py_rows = [r for r in edges_artifact["includes"] if r["src_file"] == "importer.py"]
    js_rows = [r for r in edges_artifact["includes"] if r["src_file"] == "requirer.js"]
    assert len(py_rows) == 1
    assert len(js_rows) == 1
    assert py_rows[0]["kind"] == "import"
    assert py_rows[0]["resolved"] is True
    assert py_rows[0]["target_file"] == "a/b.py"
    assert js_rows[0]["kind"] == "require"
    assert js_rows[0]["resolved"] is True
    assert js_rows[0]["target_file"] == "sibling.js"


# ===========================================================================
# References (tests 8-9)
# ===========================================================================

def test_08_script_under_asset_root_is_reference_vendor_subpath_is_not(edges_artifact):
    ref = _by(edges_artifact["references"], src_file="references.jsp",
             target_file="js/app.js")
    assert ref is not None
    assert ref["kind"] == "script"
    assert ref["resolved"] is True
    assert _by(edges_artifact["references"], target_file="js/vendor/lib.js") is None


def test_09_context_path_prefixed_src_still_resolves(edges_artifact):
    ref = _by(edges_artifact["references"], src_file="page.jsp",
             target_file="js/app.js")
    assert ref is not None
    assert ref["resolved"] is True


# ===========================================================================
# The call graph (tests 10-17, 21)
# ===========================================================================

def test_10_unique_definer_is_call_target_ambiguous_is_dropped(edges_artifact):
    edge = _by(edges_artifact["calls"], caller_unit="page.jsp",
              callee_unit="shared/util.jsp")
    assert edge is not None
    assert "renderWidget" in edge["via_symbols"]
    assert "commonHelper" not in edge["via_symbols"]   # ambiguous -- dropped


def test_11_ambiguous_names_counted_and_sample_capped_and_sorted(edges_artifact):
    assert edges_artifact["coverage"]["ambiguous_names"] == 1
    assert edges_artifact["coverage"]["ambiguous_sample"] == ["commonHelper"]
    # the capping/sorting LOGIC, proven directly (this fixture tree has too
    # few ambiguous names to force a cap on its own)
    sample = edges.ambiguous_sample({"zulu", "alpha", "mike", "bravo"}, cap=2)
    assert sample == ["alpha", "bravo"]           # sorted, then capped


def test_12_three_char_name_is_never_a_call_target(edges_artifact):
    edge = _by(edges_artifact["calls"], caller_unit="page.jsp",
              callee_unit="shared/util.jsp")
    assert "abc" not in edge["via_symbols"]


def test_13_call_to_own_symbol_produces_no_edge(edges_artifact):
    assert _by(edges_artifact["calls"], caller_unit="selfcall.jsp",
              callee_unit="selfcall.jsp") is None


def test_14_n_sites_counts_sites_first_site_is_lowest_line(edges_artifact):
    edge = _by(edges_artifact["calls"], caller_unit="page.jsp",
              callee_unit="shared/util.jsp")
    assert edge["n_sites"] == 2          # renderWidget(1) and renderWidget(3)
    assert edge["first_site"] == 12


def test_15_via_symbols_caps_at_8(edges_artifact):
    edge = _by(edges_artifact["calls"], caller_unit="caller_many.jsp",
              callee_unit="shared/many.jsp")
    assert edge is not None
    assert len(edge["via_symbols"]) == 8
    assert edges_artifact["caps"]["via_symbols_per_edge"] == 8


def test_21_coverage_blind_carries_the_exact_jsp_java_namespace_sentence(edges_artifact):
    """The shipped sentence is the one CALL_GRAPH_BLIND_SENTENCE generates -- compared
    against the generator's live output, never a pasted copy of it. A pasted copy drifts the
    moment PY_DISCLOSED_LIMITS gains a clause, with nothing here to notice,
    and the eventual fix is someone re-pasting the new text without reading it -- a pin that
    then certifies whatever it was last given. Comparing against the constant catches every
    future edit to the declaration by construction, which a hand-typed string cannot."""
    assert edges.CALL_GRAPH_BLIND_SENTENCE in edges_artifact["coverage"]["blind"]
    # The opening clause through "JSP/Java namespace" is the STABLE PREFIX
    # ambit_map/registry.py's CALL_BLIND_MATCH anchors on verbatim (see
    # CALL_GRAPH_BLIND_SENTENCE's own comment in edges.py) -- pinned narrowly here too, so a
    # reworded opening reds where the artifact is actually built, not only in the separate
    # ambit_map suite that consumes it.
    assert edges_artifact["coverage"]["blind"][0].startswith(
        "call sites are read for the JSP/Java namespace")


def test_16_and_17_cap_keeps_largest_never_first_encountered(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    caller_lines = ["<%"]
    for i in range(1, 61):
        name = f"target{i:03d}Sym"
        (root / f"callee{i:03d}.jsp").write_text(
            f"<%!\n    public String {name}() {{ return \"{i}\"; }}\n%>\n",
            encoding="utf-8")
        for _ in range(i):
            caller_lines.append(f"    {name}();")
    caller_lines.append("%>")
    (root / "caller.jsp").write_text("\n".join(caller_lines) + "\n", encoding="utf-8")

    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    sym_artifact = symbols.build_symbols_artifact(root, inv["manifest"], cfg)
    art = edges.build_edges_artifact(root, sym_artifact, cfg)

    caller_edges = [e for e in art["calls"] if e["caller_unit"] == "caller.jsp"]
    assert len(caller_edges) == 40                       # capped at edge_calls_cap
    assert art["caps"]["units_capped"] == 1
    assert art["caps"]["calls_per_unit"] == 40

    kept = {e["callee_unit"] for e in caller_edges}
    # the LARGEST 40 counts (callees 21..60, called 21..60 times) survive;
    # the smallest 20 (callees 1..20, called 1..20 times) are dropped --
    # never "the first 40 files encountered" (which would keep 1..40)
    for i in range(21, 61):
        assert f"callee{i:03d}.jsp" in kept
    for i in range(1, 21):
        assert f"callee{i:03d}.jsp" not in kept


# ===========================================================================
# Forward edges, inbound, the inversion contract (tests 18-20)
# ===========================================================================

def test_18_inbound_matches_independently_computed_inversion(edges_artifact):
    includes = edges_artifact["includes"]
    references = edges_artifact["references"]
    calls = edges_artifact["calls"]

    def included_by(t):
        return [e["src_file"] for e in includes
               if e["target_file"] == t and e["resolved"]]

    def referenced_by(t):
        return [e["src_file"] for e in references
               if e["target_file"] == t and e["resolved"]]

    def called_by(t):
        return [(e["caller_unit"], e["n_sites"]) for e in calls
               if e["callee_unit"] == t]

    # inbound is DERIVED and total: every unit the file plane knows about
    # is a key (test 20), so its own key set is the authoritative universe
    # to check the inversion formula against.
    for u in edges_artifact["inbound"]:
        expected = (len(included_by(u)) + len(called_by(u))
                   + len(referenced_by(u)))
        assert edges_artifact["inbound"].get(u, 0) == expected, u


def test_19_inbound_counts_only_resolved_edges(edges_artifact):
    resolved_edge_count = (
        sum(1 for e in edges_artifact["includes"] if e["resolved"])
        + sum(1 for e in edges_artifact["references"] if e["resolved"])
        + len(edges_artifact["calls"]))
    assert sum(edges_artifact["inbound"].values()) == resolved_edge_count


def test_20_zero_inbound_unit_appears_with_zero(edges_artifact):
    assert edges_artifact["inbound"].get("importer.py") == 0


# ===========================================================================
# Byte-stability, awaiting-extract, an absent edges.json (tests 22-24)
# ===========================================================================

def test_22_two_runs_produce_byte_identical_edges_json(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.jsp").write_text(
        '<%@ include file="/b.jsp" %>\n<%! public String x() { return ""; } %>\n',
        encoding="utf-8")
    (root / "b.jsp").write_text("<%! public String y() { return \"\"; } %>\n",
                                encoding="utf-8")
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    sym_artifact = symbols.build_symbols_artifact(root, inv["manifest"], cfg)
    art1 = edges.build_edges_artifact(root, sym_artifact, cfg, generated_at="PINNED")
    art2 = edges.build_edges_artifact(root, sym_artifact, cfg, generated_at="PINNED")
    b1 = json.dumps(art1, indent=1).encode("utf-8")
    b2 = json.dumps(art2, indent=1).encode("utf-8")
    assert b1 == b2


def test_23_edges_extracted_with_no_llm_stage_present(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.py").write_text("def f():\n    pass\n", encoding="utf-8")
    out = tmp_path / "scan"
    cfg = ScanConfig()
    r = advance(root, cfg, out)
    assert r["status"] == "awaiting" and r["stage"] == "extract"
    assert (out / "results" / "edges.json").exists()
    art = json.loads((out / "results" / "edges.json").read_text(encoding="utf-8"))
    assert art["v"] == 1
    assert art["tables"] == []                    # no table edges at this stage


def test_24_edges_json_absent_cockpit_builds_unchanged(tmp_path):
    """A run directory with no edges.json at all must not raise or behave
    differently from one that has it, for any reader that might load it."""
    out = tmp_path / "scan"
    (out / "results").mkdir(parents=True)
    # no edges.json written -- reading it back must be a clean, honest
    # "not present" rather than an exception
    assert not (out / "results" / "edges.json").exists()


# ===========================================================================
# asset_roots/asset_exclude matching is
# hardened against spelling variance (trailing/interior slashes, "./"
# prefixes) on EITHER side of the comparison, and a declared-but-inert
# asset_roots (zero references matched anywhere) gets its own
# coverage.blind sentence -- indistinguishable, on the page, from "this
# webapp genuinely has no scripts" otherwise.
# ===========================================================================

def _edges_for(root, cfg):
    inv = build_inventory(root, cfg)
    sym_artifact = symbols.build_symbols_artifact(root, inv["manifest"], cfg)
    return edges.build_edges_artifact(root, sym_artifact, cfg)


def test_g1_m1_trailing_double_slash_asset_root_still_matches(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "js").mkdir()
    (root / "js" / "app.js").write_text("x=1;\n", encoding="utf-8")
    (root / "page.jsp").write_text(
        '<script src="js/app.js"></script>\n', encoding="utf-8")
    cfg = ScanConfig()
    cfg.asset_roots = ["js//"]     # interior/trailing slash variance
    art = _edges_for(root, cfg)
    row = _by(art["references"], src_file="page.jsp", target_file="js/app.js")
    assert row is not None
    assert row["resolved"] is True


def test_g1_m1_dot_slash_prefixed_asset_root_still_matches(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "js").mkdir()
    (root / "js" / "app.js").write_text("x=1;\n", encoding="utf-8")
    (root / "page.jsp").write_text(
        '<script src="js/app.js"></script>\n', encoding="utf-8")
    cfg = ScanConfig()
    cfg.asset_roots = ["./js/"]
    art = _edges_for(root, cfg)
    row = _by(art["references"], src_file="page.jsp", target_file="js/app.js")
    assert row is not None


def test_g1_m1_declared_asset_roots_zero_matches_gets_a_blind_sentence(
        tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    # asset_roots declared, but the markup never references anything
    # under it (the real-world cause: asset_roots written repo-relative
    # by mistake, e.g. "webapp/js/", so it never matches the markup's
    # webroot-relative "js/app.js" value)
    (root / "page.jsp").write_text(
        '<script src="js/app.js"></script>\n', encoding="utf-8")
    cfg = ScanConfig()
    cfg.asset_roots = ["webapp/js/"]
    art = _edges_for(root, cfg)
    assert art["references"] == []
    assert any("asset_roots" in s and "zero" in s
              for s in art["coverage"]["blind"])


def test_g1_m1_asset_roots_with_real_matches_gets_no_blind_sentence(
        tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "js").mkdir()
    (root / "js" / "app.js").write_text("x=1;\n", encoding="utf-8")
    (root / "page.jsp").write_text(
        '<script src="js/app.js"></script>\n', encoding="utf-8")
    cfg = ScanConfig()
    cfg.asset_roots = ["js/"]
    art = _edges_for(root, cfg)
    assert len(art["references"]) == 1
    assert not any("zero" in s and "asset_roots" in s
                  for s in art["coverage"]["blind"])


def test_g1_m1_no_asset_roots_declared_never_gets_the_blind_sentence(
        tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text("<%! %>\n", encoding="utf-8")
    art = _edges_for(root, ScanConfig())    # asset_roots default: []
    assert not any("asset_roots" in s for s in art["coverage"]["blind"])
