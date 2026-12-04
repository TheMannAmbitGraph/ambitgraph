"""Regression pins for scanner edge cases. Each
behavior change is pinned by a test, organized by construct
in the sections below, so each test traces directly back to
its section.

Fixtures are authored to exercise the exact constructs each section
names, never copied from a scanned tree.
"""
import json
import shutil
import time
from pathlib import Path

import pytest

from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory
from ambitgraph.pipeline import advance
from ambitgraph import codelib, edges, symbols as sym, tables

FIX = Path(__file__).parent / "fixtures" / "review_fixpass"


# ===========================================================================
# ** glob matching (families[].match, routes[].match, asset_exclude).
# fnmatch has no ** semantics and is case-INSENSITIVE on Windows. The
# engine's own translator, case-sensitive by construction, no
# PurePosixPath.full_match (3.13-only; CI runs 3.11).
# ===========================================================================

def test_b1_repo_root_file_matches_double_star_prefixed_pattern():
    assert sym.glob_match("index.jsp", "**/*.jsp") is True
    assert sym.glob_match("report-x.jsp", "**/report-*.jsp") is True


def test_b1_nested_file_still_matches_double_star_prefixed_pattern():
    assert sym.glob_match("sub/index.jsp", "**/*.jsp") is True
    assert sym.glob_match("sub/deep/report-x.jsp", "**/report-*.jsp") is True


def test_b1_double_star_suffix_matches_any_depth_under_a_dir():
    assert sym.glob_match("shared/util.jsp", "shared/**") is True
    assert sym.glob_match("shared/deep/util.jsp", "shared/**") is True
    assert sym.glob_match("other/util.jsp", "shared/**") is False


def test_b1_case_sensitive_by_construction():
    assert sym.glob_match("Index.JSP", "*.jsp") is False
    assert sym.glob_match("index.jsp", "*.jsp") is True


def test_b1_simple_star_never_crosses_a_slash_unless_double_starred():
    assert sym.glob_match("sub/index.jsp", "*.jsp") is False
    assert sym.glob_match("index.jsp", "*.jsp") is True


def test_b1_classify_family_uses_double_star_correctly(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "index.jsp").write_text("<%! %>\n", encoding="utf-8")
    cfg = ScanConfig()
    cfg.families = [{"name": "page", "label": "Pages", "match": ["**/*.jsp"]}]
    inv = build_inventory(root, cfg)
    plane = sym.build_file_plane(root, inv["manifest"], cfg)
    assert plane["files"][0]["family"] == "page"


def test_b1_derive_route_uses_double_star_correctly():
    routes_cfg = [{"match": "**/*.jsp", "url": "/{path}"}]
    assert sym.derive_route("index.jsp", routes_cfg) == "/index.jsp"
    assert sym.derive_route("sub/index.jsp", routes_cfg) == "/sub/index.jsp"


def test_b1_asset_exclude_uses_double_star_correctly(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<script src="js/vendor/lib.js"></script>\n'
        '<script src="js/app.js"></script>\n', encoding="utf-8")
    (root / "js").mkdir()
    (root / "js" / "app.js").write_text("function f(){}\n", encoding="utf-8")
    (root / "js" / "vendor").mkdir()
    (root / "js" / "vendor" / "lib.js").write_text("function g(){}\n", encoding="utf-8")
    cfg = ScanConfig()
    cfg.asset_roots = ["js/"]
    cfg.asset_exclude = ["js/vendor/**"]
    inv = build_inventory(root, cfg)
    sym_artifact = sym.build_symbols_artifact(root, inv["manifest"], cfg)
    art = edges.build_edges_artifact(root, sym_artifact, cfg)
    targets = {r["target_file"] for r in art["references"]}
    assert "js/app.js" in targets
    assert "js/vendor/lib.js" not in targets


# ===========================================================================
# byte-stability across PROCESSES: compute_inbound (and any other
# dict seeded from a set) must be built in an order that does not depend
# on PYTHONHASHSEED.
# ===========================================================================

def test_b2_compute_inbound_dict_iteration_is_sorted():
    inbound = edges.compute_inbound([], [], [], {"z.py", "a.py", "m.py"})
    assert list(inbound.keys()) == ["a.py", "m.py", "z.py"]


def test_b2_two_different_pythonhashseed_subprocess_builds_are_byte_identical(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.jsp").write_text(
        '<%@ include file="/b.jsp" %>\n<%! public String x() { return ""; } %>\n',
        encoding="utf-8")
    (root / "b.jsp").write_text(
        "<%! public String y() { return \"\"; } %>\nSELECT * FROM widgets;\n"
        "CREATE TABLE widgets (id INT);\n", encoding="utf-8")
    import subprocess
    import sys
    script = (
        "import sys; sys.path.insert(0, r'%s')\n"
        "from ambitgraph.config import ScanConfig\n"
        "from ambitgraph.inventory import build_inventory\n"
        "from ambitgraph import symbols as sym, edges\n"
        "cfg = ScanConfig()\n"
        "inv = build_inventory(r'%s', cfg)\n"
        "sa = sym.build_symbols_artifact(r'%s', inv['manifest'], cfg, generated_at='PINNED')\n"
        "ea = edges.build_edges_artifact(r'%s', sa, cfg, generated_at='PINNED')\n"
        "import json\n"
        "sys.stdout.write(json.dumps(ea, indent=1))\n"
    ) % (Path(__file__).parent.parent, root, root, root)
    outs = []
    for seed in ("1", "12345"):
        env = {"PYTHONHASHSEED": seed, "PATH": __import__("os").environ.get("PATH", "")}
        proc = subprocess.run([sys.executable, "-c", script],
                              capture_output=True, text=True, env=env)
        assert proc.returncode == 0, proc.stderr
        outs.append(proc.stdout)
    assert outs[0] == outs[1]


# ===========================================================================
# THE BLANKING MODEL. JSP top level is HTML, not Java: an apostrophe
# in prose (a fake string-open with no closing quote anywhere else in the
# file) or "https://" in an href (a fake line-comment) must never corrupt
# anything outside a <%! %>/<% %> span. Full Java string+comment blanking
# applies ONLY inside span bodies.
# ===========================================================================

def test_m2_apostrophe_in_html_prose_does_not_swallow_a_declaration_block():
    text = (
        "<p>Don't forget to check this page.</p>\n"
        "<%!\n"
        "    public String f() { return \"ok\"; }\n"
        "%>\n"
    )
    syms = sym.extract_jsp_symbols(text)
    assert [s["name"] for s in syms] == ["f"]


def test_m2_https_in_href_does_not_erase_an_include_on_the_same_line():
    text = ('<a href="https://example.com">link</a> '
           '<%@ include file="footer.jsp" %>\n')
    root_files = {"page.jsp": text, "footer.jsp": "<%! %>\n"}
    known_uids = set(root_files)
    rows = edges.extract_includes_for_file("page.jsp", ".jsp", text, ".", known_uids)
    assert any(r["target_file"] == "footer.jsp" for r in rows)


def test_m2_js_regex_containing_double_slash_does_not_break_the_next_line():
    text = (
        "var urlPattern = /^https?:\\/\\//;\n"
        "function afterRegex() {\n"
        "    return true;\n"
        "}\n"
    )
    syms = sym.extract_js_symbols(text)
    by_name = {s["name"]: s for s in syms}
    assert "afterRegex" in by_name
    assert by_name["afterRegex"]["line"] == 2


def test_m2_unterminated_quote_resets_at_newline_never_swallows_rest_of_file():
    """A general defense: a stray, unmatched quote character anywhere in
    code must not turn the REST OF THE FILE into a blanked string --
    single/double-quoted strings cannot legally span a raw newline (JS/
    Java); the scan fails closed at the newline instead of hunting for a
    closing quote arbitrarily far away."""
    text = (
        'String bad = "unterminated\n'
        'public String real() { return "ok"; }\n'
    )
    blanked = sym._blank_lang(text, "java")
    # the second line survives -- it was never "inside a string"
    assert "public String real()" in blanked


def test_m2_jsp_bare_scriptlet_never_yields_symbols_even_with_top_level_fix():
    text = (
        "<p>It's fine to have an apostrophe here too.</p>\n"
        "<%\n"
        "    public String scriptletMethod(int z) { return \"nope\"; }\n"
        "%>\n"
        "<%!\n"
        "    public String real() { return \"ok\"; }\n"
        "%>\n"
    )
    syms = sym.extract_jsp_symbols(text)
    assert [s["name"] for s in syms] == ["real"]


# ===========================================================================
# _first_sentence quadratic (measured 41s on one comment): a
# long text with no sentence-ending punctuation at all is the worst case
# for a lazy-prefix regex. Timing-budget pin.
# ===========================================================================

@pytest.mark.timing
def test_m6_first_sentence_is_fast_on_a_long_unpunctuated_comment():
    long_text = "word " * 20000       # 100k chars, zero . ! or ?
    start = time.perf_counter()
    result = sym._first_sentence(long_text)
    elapsed = time.perf_counter() - start
    assert elapsed < 1.0, f"took {elapsed:.2f}s -- the quadratic regression is back"
    assert len(result) <= 200


# ===========================================================================
# Java grammar: dotted return types, balanced NESTED
# generics, repeated [], final/synchronized/abstract/native modifiers
# (>=1 of visibility/static still required), generic methods (<T> T).
# Keyword-return rejects still hold.
# ===========================================================================

def _one_method_jsp(java_snippet: str) -> list:
    text = f"<%!\n{java_snippet}\n%>\n"
    return sym.extract_jsp_symbols(text)


def test_m1_dotted_return_type():
    syms = _one_method_jsp("public java.util.List getItems() { return null; }")
    assert syms and syms[0]["name"] == "getItems"
    assert "java.util.List" in syms[0]["signature"]


def test_m1_nested_generics_balanced():
    syms = _one_method_jsp(
        "public Map<String, List<Integer>> getMap() { return null; }")
    assert syms and syms[0]["name"] == "getMap"
    assert "Map<String, List<Integer>>" in syms[0]["signature"]


def test_m1_repeated_array_brackets():
    syms = _one_method_jsp("public String[][] getGrid() { return null; }")
    assert syms and syms[0]["name"] == "getGrid"


def test_m1_final_synchronized_abstract_native_modifiers_allowed():
    syms = _one_method_jsp(
        "public final synchronized String getX() { return \"\"; }")
    assert syms and syms[0]["name"] == "getX"
    assert syms[0]["visibility"] == "public"


def test_m1_modifier_less_method_now_admitted_at_synthetic_span_depth():
    """This
    fixture -- `final synchronized String getX()`, neither `final` nor
    `synchronized` in the required public/private/protected/static set
    -- is admitted, not rejected:
    a <%! %> body IS class-member context by JSP semantics (a
    synthetic full-body span), so the depth-gate admission (a
    modifier-less match at a named span's own immediate depth)
    covers Tier 1 exactly like Tier 1b -- `getX` is directly at the
    synthetic span's own immediate depth (depth 1), so it is admitted,
    visibility "package" (none of public/private/protected present, and
    a JSP scriptlet body is not an interface, so the context-aware
    carve-out does not apply here). Revert the
    depth-gate admission in ambitgraph.symbols._java_declarations, OR
    the synthetic span construction in _jsp_scriptlet_span_walk, and
    this goes red: `syms` comes back `[]`."""
    syms = _one_method_jsp("final synchronized String getX() { return \"\"; }")
    assert syms and syms[0]["name"] == "getX"
    assert syms[0]["visibility"] == "package"


def test_m1_generic_method():
    syms = _one_method_jsp("public <T> T identity(T x) { return x; }")
    assert syms and syms[0]["name"] == "identity"


def test_m1_keyword_return_still_rejected_with_widened_grammar():
    syms = _one_method_jsp("public return callback() { return null; }")
    assert syms == []


# ===========================================================================
# JS signature capture must be bounded EXACTLY like Java's
# (_MAX_SIG_LINES window + truncated:True), never the rest of the file.
# ===========================================================================

def test_m3_js_signature_capture_bounded_like_java():
    # the paren NEVER closes -- without a window cap this swallows the
    # rest of the file, including every later function.
    lines = ["function neverBalances(a,"]
    for i in range(20):
        lines.append(f"    b{i},")
    lines.append("function after() { return 2; }")
    text = "\n".join(lines) + "\n"
    syms = sym.extract_js_symbols(text)
    by_name = {s["name"]: s for s in syms}
    assert by_name["neverBalances"].get("truncated") is True
    # the signature must NOT contain the unrelated later function
    assert "after" not in by_name["neverBalances"]["signature"]
    assert "after" in by_name


# ===========================================================================
# identity-join ambiguity keyed on the DISAMBIGUATED symbol id (not
# (line, name)): two same-name-same-line overloads must resolve to
# match:"none", never an arbitrary resolved[0] pick.
# ===========================================================================

def test_m7_same_name_same_line_overloads_never_resolved_arbitrarily():
    # two DIFFERENT symbols, same bare name "foo", same line -- exactly
    # the shape disambiguated_ids assigns "foo" and "foo~2" to.
    file_row = {
        "uid": "a.jsp",
        "symbols": [
            {"name": "foo", "kind": "method", "line": 5,
             "signature": "foo(int a)", "doc": "", "visibility": "public"},
            {"name": "foo", "kind": "method", "line": 5,
             "signature": "foo(String b)", "doc": "", "visibility": "public"},
        ],
    }
    files_by_uid = {"a.jsp": file_row}
    unit = {"anchor": "a.jsp::calls foo somewhere", "file": "a.jsp",
           "hook": "calls foo somewhere"}
    resolved = sym.resolve_unit_symbol(unit, files_by_uid)
    assert resolved["match"] == "none"


# ===========================================================================
# references: strip query/fragment; route through resolve_target
# (webroot applies); strip leading JSP/EL expression prefixes
# generically; widen _SRC_HREF to single-quoted attributes.
# ===========================================================================

def test_b3_query_string_stripped_before_matching(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<script src="js/app.js?v=123"></script>\n', encoding="utf-8")
    (root / "js").mkdir()
    (root / "js" / "app.js").write_text("function f(){}\n", encoding="utf-8")
    cfg = ScanConfig()
    cfg.asset_roots = ["js/"]
    inv = build_inventory(root, cfg)
    sa = sym.build_symbols_artifact(root, inv["manifest"], cfg)
    art = edges.build_edges_artifact(root, sa, cfg)
    ref = next(r for r in art["references"] if r["src_file"] == "page.jsp")
    assert ref["target_file"] == "js/app.js"
    assert ref["resolved"] is True


def test_b3_fragment_stripped_before_matching(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<script src="js/app.js#section"></script>\n', encoding="utf-8")
    (root / "js").mkdir()
    (root / "js" / "app.js").write_text("function f(){}\n", encoding="utf-8")
    cfg = ScanConfig()
    cfg.asset_roots = ["js/"]
    inv = build_inventory(root, cfg)
    sa = sym.build_symbols_artifact(root, inv["manifest"], cfg)
    art = edges.build_edges_artifact(root, sa, cfg)
    ref = next(r for r in art["references"] if r["src_file"] == "page.jsp")
    assert ref["target_file"] == "js/app.js"
    assert ref["resolved"] is True


def test_b3_webroot_applies_to_reference_resolution(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "web").mkdir()
    (root / "web" / "page.jsp").write_text(
        '<script src="/js/app.js"></script>\n', encoding="utf-8")
    (root / "web" / "js").mkdir()
    (root / "web" / "js" / "app.js").write_text("function f(){}\n", encoding="utf-8")
    cfg = ScanConfig()
    cfg.webroot = "web"
    cfg.asset_roots = ["js/"]
    inv = build_inventory(root, cfg)
    sa = sym.build_symbols_artifact(root, inv["manifest"], cfg)
    art = edges.build_edges_artifact(root, sa, cfg)
    ref = next(r for r in art["references"] if r["src_file"] == "web/page.jsp")
    assert ref["resolved"] is True
    assert ref["target_file"] == "web/js/app.js"


def test_b3_generic_el_expression_prefix_stripped(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        '<script src="${pageContext.request.contextPath}/js/app.js"></script>\n',
        encoding="utf-8")
    (root / "js").mkdir()
    (root / "js" / "app.js").write_text("function f(){}\n", encoding="utf-8")
    cfg = ScanConfig()
    cfg.asset_roots = ["js/"]
    inv = build_inventory(root, cfg)
    sa = sym.build_symbols_artifact(root, inv["manifest"], cfg)
    art = edges.build_edges_artifact(root, sa, cfg)
    ref = next(r for r in art["references"] if r["src_file"] == "page.jsp")
    assert ref["target_file"] == "js/app.js"
    assert ref["resolved"] is True


def test_b3_single_quoted_src_attribute_found(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        "<script src='js/app.js'></script>\n", encoding="utf-8")
    (root / "js").mkdir()
    (root / "js" / "app.js").write_text("function f(){}\n", encoding="utf-8")
    cfg = ScanConfig()
    cfg.asset_roots = ["js/"]
    inv = build_inventory(root, cfg)
    sa = sym.build_symbols_artifact(root, inv["manifest"], cfg)
    art = edges.build_edges_artifact(root, sa, cfg)
    assert any(r["src_file"] == "page.jsp" and r["target_file"] == "js/app.js"
              for r in art["references"])


# ===========================================================================
# schema-qualified SQL names: `db.users` must validate/read/write as
# "users" (the LAST dotted component), both in CREATE/ALTER TABLE and in
# FROM/JOIN/INSERT INTO/UPDATE/DELETE FROM sites, backticked or not.
# ===========================================================================

def test_m3_create_table_schema_qualified_validates_last_component():
    text = "CREATE TABLE app_db.widgets (id INT);\n"
    blanked = sym.blank_comments_only(".sql", text)
    sites = tables._table_sites(blanked)
    names = [s[2] for s in sites]
    assert names == ["widgets"]


def test_m3_select_from_schema_qualified_reads_last_component(tmp_path):
    root = tmp_path
    (root / "schema.sql").write_text(
        "CREATE TABLE widgets (id INT);\n", encoding="utf-8")
    (root / "page.jsp").write_text(
        "<%! String sql = \"SELECT * FROM app_db.widgets\"; %>\n",
        encoding="utf-8")
    art = tables.build_tables(root, ["schema.sql", "page.jsp"])
    rows = [r for r in art["tables"] if r["unit"] == "page.jsp"]
    assert rows and rows[0]["table"] == "widgets" and rows[0]["op"] == "read"


def test_m3_backticked_schema_qualified_name():
    text = "SELECT * FROM `app_db`.`widgets`;\n"
    blanked = sym.blank_comments_only(".sql", text)
    sites = tables._table_sites(blanked)
    names = [s[2] for s in sites]
    assert names == ["widgets"]


# ===========================================================================
# string-built SQL must never leak a validated table name: the
# +/%.s/%d/{ markers must be scanned over the ENCLOSING STATEMENT even when
# an identifier DID match right after the keyword (a literal prefix before
# string concatenation), not only in the branch where no name matched at
# all.
# ===========================================================================

def test_m5_string_built_sql_with_literal_prefix_never_leaks_a_table_name(tmp_path):
    root = tmp_path
    (root / "schema.sql").write_text(
        "CREATE TABLE kiln_batches (batch_no INT);\n", encoding="utf-8")
    (root / "page.jsp").write_text(
        '<%! String firingQuery = "SELECT * FROM kiln_batches WHERE batch_no=" + batchNo; %>\n',
        encoding="utf-8")
    art = tables.build_tables(root, ["schema.sql", "page.jsp"])
    rows = [r for r in art["tables"] if r["unit"] == "page.jsp"]
    # never a validated "kiln_batches" read claimed from a string-built statement
    assert not any(r.get("table") == "kiln_batches" for r in rows)
    assert any(r["op"] == "unknown" for r in rows)


def test_m5_plain_literal_sql_with_no_concatenation_still_validates():
    text = "CREATE TABLE users (id INT);\n"
    blanked = sym.blank_comments_only(".sql", text)
    sites = tables._table_sites(blanked)
    assert sites and sites[0][2] == "users" and sites[0][3] is False


# ===========================================================================
# ON DUPLICATE KEY UPDATE must never be counted as a bare write-site
# UPDATE, even across a newline / irregular whitespace between the clause
# and the keyword (a fixed-width lookbehind cannot express that).
# ===========================================================================

def test_m1_on_duplicate_key_update_across_newline_not_counted_as_update():
    text = (
        "INSERT INTO users (id) VALUES (1)\n"
        "ON DUPLICATE KEY\n"
        "UPDATE id=id;\n"
    )
    blanked = sym.blank_comments_only(".sql", text)
    sites = tables._table_sites(blanked)
    ops = [s[1] for s in sites]
    assert ops.count("write") == 1  # only the INSERT INTO, not the UPDATE


def test_m1_on_duplicate_key_update_extra_spacing_not_counted_as_update():
    text = (
        "INSERT INTO users (id) VALUES (1)\n"
        "ON  DUPLICATE   KEY  UPDATE id=id;\n"
    )
    blanked = sym.blank_comments_only(".sql", text)
    sites = tables._table_sites(blanked)
    ops = [s[1] for s in sites]
    assert ops.count("write") == 1


# ===========================================================================
# DELETE FROM ... and INSERT INTO ... SELECT must yield ONE row for
# the statement, never a double-counted verb from an overlapping keyword
# match inside the same statement's span.
# ===========================================================================

# ===========================================================================
# CL_FAMS is a FIXED set of seven family values, never config-driven: the
# export's consumer accepts exactly these seven. Deriving the accepted set
# from scan config instead would make the export emit "fam" values the
# consumer does not recognize -- the opposite of matching its schema.
#
# What IS handled here: EVERY boundary rewrite (a family value outside the
# fixed seven -- either a custom name from the scan config, or None because
# config-not-code classified nothing) would otherwise be SILENT. Every
# rewrite is counted in _ambit.coverage.families_rewritten, with
# unclassified (None) kept separate from a genuinely-out-of-contract name.
# ===========================================================================

def test_m8_cl_fams_matches_the_clients_own_fixed_contract():
    assert codelib.CL_FAMS == ("api", "page", "helper", "js", "cron", "sql", "ops")


def test_m8_out_of_contract_family_name_rewritten_and_recorded(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "widget.jsp").write_text("<%! %>\n", encoding="utf-8")
    cfg = ScanConfig()
    cfg.families = [{"name": "widget", "label": "Widgets", "match": ["**/*.jsp"]}]
    out = tmp_path / "repo_scan"
    advance(root, cfg, out)
    payload = codelib.build_codelib_export(out)
    unit = next(u for u in payload["units"] if u["id"] == "widget.jsp")
    assert unit["fam"] == "page"
    assert payload["_ambit"]["coverage"]["families_rewritten"] == {"widget": 1}


def test_m8_unclassified_family_recorded_separately_from_named_rewrites(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "nofam.jsp").write_text("<%! %>\n", encoding="utf-8")
    cfg = ScanConfig()  # no families config -- config-not-code: classifies nothing
    out = tmp_path / "repo_scan"
    advance(root, cfg, out)
    payload = codelib.build_codelib_export(out)
    unit = next(u for u in payload["units"] if u["id"] == "nofam.jsp")
    assert unit["fam"] == "page"
    assert payload["_ambit"]["coverage"]["families_rewritten"] == {"unclassified": 1}


def test_m8_no_rewrite_when_family_is_already_in_contract(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "api.jsp").write_text("<%! %>\n", encoding="utf-8")
    cfg = ScanConfig()
    cfg.families = [{"name": "api", "label": "API", "match": ["**/*.jsp"]}]
    out = tmp_path / "repo_scan"
    advance(root, cfg, out)
    payload = codelib.build_codelib_export(out)
    unit = next(u for u in payload["units"] if u["id"] == "api.jsp")
    assert unit["fam"] == "api"
    assert payload["_ambit"]["coverage"]["families_rewritten"] == {}


# ===========================================================================
# Export-schema key scoping. In the consumer's schema "gate" and "types"
# belong to JSP units only -- a .py/.js/.sql/.sh unit never carries those
# keys, and Python's own classes never feed `types`. The internal engine
# computes access_gate/route universally per-file BY DESIGN
# (config-not-code: a configured access_gates rule can legitimately
# match inside ANY file's content -- intentional at the symbols.py
# file-plane level). The scoping is at the EXPORT boundary only: codelib.py
# must not stamp a FABRICATED default "gate": "public" onto every
# non-JSP/Java unit regardless of whether any rule ever matched, nor fold
# Python's own "class" symbols into `types` alongside Java's.
# ===========================================================================

def test_m5_sql_unit_never_renders_default_gate(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "migration.sql").write_text("CREATE TABLE widgets (id INT);\n",
                                        encoding="utf-8")
    out = tmp_path / "repo_scan"
    advance(root, ScanConfig(), out)   # access_gates=[] -- nothing ever matches
    payload = codelib.build_codelib_export(out)
    unit = next(u for u in payload["units"] if u["id"] == "migration.sql")
    assert "gate" not in unit


def test_m5_jsp_unit_still_renders_gate_even_at_default(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text("<%! %>\n", encoding="utf-8")
    out = tmp_path / "repo_scan"
    advance(root, ScanConfig(), out)
    payload = codelib.build_codelib_export(out)
    unit = next(u for u in payload["units"] if u["id"] == "page.jsp")
    assert unit["gate"] == "public"


def test_m5_non_jsp_unit_with_a_genuinely_matched_gate_rule_still_shows_it(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "cron.py").write_text("DESK_SECRET = 1\n", encoding="utf-8")
    cfg = ScanConfig()
    cfg.access_gates = [{"label": "bearer", "contains": "DESK_SECRET"}]
    out = tmp_path / "repo_scan"
    advance(root, cfg, out)
    payload = codelib.build_codelib_export(out)
    unit = next(u for u in payload["units"] if u["id"] == "cron.py")
    # a REAL match, not a fabricated default -- genuine evidence stays visible
    assert unit["gate"] == "bearer"


def test_m5_types_still_includes_jsp_java_classes(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.jsp").write_text(
        "<%! public class Inner { public String f() { return \"\"; } } %>\n",
        encoding="utf-8")
    out = tmp_path / "repo_scan"
    advance(root, ScanConfig(), out)
    payload = codelib.build_codelib_export(out)
    unit = next(u for u in payload["units"] if u["id"] == "page.jsp")
    assert unit.get("types") == ["Inner"]


# ===========================================================================
# cli.py help text: "ambit codelib export --scan" help must not say
# "map/duplication.json": codelib.py actually loads it from
# results/duplication.json (codelib.py::build_codelib_export) --
# ratified_map.json/draft_map.json genuinely ARE under map/, but that
# prefix is wrong for
# the one artifact that does not live there.
# ===========================================================================

def test_m8_codelib_export_help_text_names_the_real_duplication_json_path():
    import subprocess
    import sys
    proc = subprocess.run(
        [sys.executable, "-m", "ambitgraph", "codelib", "export", "--help"],
        capture_output=True, text=True, cwd=str(Path(__file__).parent.parent))
    assert proc.returncode == 0, proc.stderr
    assert "map/duplication.json" not in proc.stdout
    assert "results/duplication.json" in proc.stdout


# ===========================================================================
# Python import resolution must use GENUINE Python import semantics,
# not the generic includer-relative rule JS/JSP use: a leading-dot import
# (from . import x / from .. import y) hops parent directories from the
# IMPORTER'S OWN PACKAGE directory; a plain absolute import (import a.b.c)
# resolves from the MANIFEST ROOT, never includer-relative.
# ===========================================================================

def test_m4_python_absolute_import_resolves_from_manifest_root_not_includer_relative():
    text = "import utils\n"
    known_uids = {"pkg/sub/mod.py", "utils.py"}
    rows = edges.extract_includes_for_file(
        "pkg/sub/mod.py", ".py", text, ".", known_uids)
    assert rows[0]["target_file"] == "utils.py"
    assert rows[0]["resolved"] is True


def test_m4_python_relative_single_dot_resolves_sibling_in_same_package():
    text = "from .sibling import thing\n"
    known_uids = {"pkg/mod.py", "pkg/sibling.py"}
    rows = edges.extract_includes_for_file(
        "pkg/mod.py", ".py", text, ".", known_uids)
    assert rows[0]["target_file"] == "pkg/sibling.py"
    assert rows[0]["resolved"] is True


def test_m4_python_relative_double_dot_resolves_one_level_up():
    text = "from ..bar import thing\n"
    known_uids = {"pkg/sub/mod.py", "pkg/bar.py"}
    rows = edges.extract_includes_for_file(
        "pkg/sub/mod.py", ".py", text, ".", known_uids)
    assert rows[0]["target_file"] == "pkg/bar.py"
    assert rows[0]["resolved"] is True


def test_m4_python_bare_dot_import_resolves_to_package_init():
    text = "from . import thing\n"
    known_uids = {"pkg/mod.py", "pkg/__init__.py"}
    rows = edges.extract_includes_for_file(
        "pkg/mod.py", ".py", text, ".", known_uids)
    assert rows[0]["target_file"] == "pkg/__init__.py"
    assert rows[0]["resolved"] is True


# ===========================================================================
# performance/memoization: symbols.py, edges.py (includes AND
# references), and tables.py would each independently re-read and
# re-blank (comments-only variant) the exact same file -- up to 4
# reads and 4 redundant comments-only blanks per file per scan. A shared
# sym.FileCache, threaded through build_symbols_artifact/
# build_edges_artifact/build_call_graph/build_tables, collapses this to
# ONE read and ONE comments-only blank per file. Measured without the
# cache: 22.4s for a 400-file synthetic fixture on the deterministic
# (pre-LLM-gate) pass alone -- a genuine, not theoretical, cost.
# ===========================================================================

def test_m6_shared_cache_reads_each_file_exactly_once_across_stages(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.jsp").write_text(
        '<%@ include file="b.jsp" %>\n<%! public String x() { return ""; } %>\n',
        encoding="utf-8")
    (root / "b.jsp").write_text(
        "<%! public String y() { return \"\"; } %>\n"
        "CREATE TABLE widgets (id INT);\nSELECT * FROM widgets;\n",
        encoding="utf-8")
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)

    read_calls = []
    real_read_text = Path.read_text

    def counting_read_text(self, *a, **kw):
        read_calls.append(self)
        return real_read_text(self, *a, **kw)

    real_read_bytes = Path.read_bytes

    def counting_read_bytes(self, *a, **kw):
        read_calls.append(self)
        return real_read_bytes(self, *a, **kw)

    # a read through either door counts: the cache decodes bytes itself,
    # and read_text is the other way a file's text can be taken
    monkeypatch.setattr(Path, "read_text", counting_read_text)
    monkeypatch.setattr(Path, "read_bytes", counting_read_bytes)

    cache = sym.FileCache(root)
    sa = sym.build_symbols_artifact(root, inv["manifest"], cfg, cache=cache)
    ea = edges.build_edges_artifact(root, sa, cfg, cache=cache)
    assert ea  # sanity: the artifact still built correctly

    from collections import Counter as _Counter
    counts = _Counter(str(p) for p in read_calls)
    for uid in ("a.jsp", "b.jsp"):
        assert counts[str(root / uid)] == 1, (uid, dict(counts))


def test_m6_cached_and_uncached_paths_produce_byte_identical_artifacts(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.jsp").write_text(
        '<%@ include file="b.jsp" %>\n<%! public String x() { return ""; } %>\n',
        encoding="utf-8")
    (root / "b.jsp").write_text(
        "<%! public String y() { return \"\"; } %>\nCREATE TABLE widgets (id INT);\n"
        "SELECT * FROM widgets;\n", encoding="utf-8")
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)

    sa1 = sym.build_symbols_artifact(root, inv["manifest"], cfg, generated_at="X")
    ea1 = edges.build_edges_artifact(root, sa1, cfg, generated_at="X")

    cache = sym.FileCache(root)
    sa2 = sym.build_symbols_artifact(root, inv["manifest"], cfg, generated_at="X", cache=cache)
    ea2 = edges.build_edges_artifact(root, sa2, cfg, generated_at="X", cache=cache)

    assert sa1 == sa2
    assert ea1 == ea2


def _m6_sized_fixture(root: Path, n: int = 400) -> None:
    """Builds a fixture sized to matter for a timing/sharing pin: `n` JSP
    pages that each include one shared JSP, reference their own JS asset,
    and carry a one-line HTML comment -- the shape both the sharing pin
    and the CPU-time hang guard below run over."""
    root.mkdir()
    for i in range(n):
        (root / f"page{i}.jsp").write_text(
            f'<%@ include file="shared/util.jsp" %>\n'
            f'<%! public String render{i}(int id) {{ return ""; }} '
            f'public String helper{i}(String s) {{ return s; }} %>\n'
            f'<script src="js/app{i}.js"></script>\n'
            f'<!-- some prose about widget {i}. it has punctuation. -->\n',
            encoding="utf-8")
    shared = root / "shared"
    shared.mkdir()
    (shared / "util.jsp").write_text(
        '<%! public String util() { return ""; } %>\n', encoding="utf-8")
    js_dir = root / "js"
    js_dir.mkdir()
    for i in range(n):
        (js_dir / f"app{i}.js").write_text(f"function f{i}(){{}}\n", encoding="utf-8")


def test_m6_one_shared_cache_reads_each_file_and_blanks_each_view_at_most_once_across_stages(
        tmp_path, monkeypatch):
    """Pins the sharing claim directly, as counts, never as a duration: one
    FileCache threaded through build_symbols_artifact and
    build_edges_artifact (which shares that same cache with tables.py
    internally) must read every file's bytes exactly once and compute
    each blanked view exactly once, however many stages ask for it. Two
    wall-clock durations on a shared machine go red under load with no
    code change; a read/blank count either matches or it does not, on
    any machine, at any load -- the speedup itself is a measurement worth
    recording, never a gate to pass or fail. The count halves prove
    sharing; the equality asserted after run 2 proves sharing changes
    nothing the artifact carries.

    All three module-level blanking functions are spied and gated here --
    blank_comments_only, blank_for_gate_matching, and blank_for_ext --
    since edges.py and jscalls.py call blank_for_ext directly on both
    languages' files, outside the cache; what has no caller on this
    JSP + JS fixture is the cache method FileCache.blanked_for_ext (the
    Python import-clause view), so its memoization is not exercised
    here.

    Path.read_text is wrapped to count physical reads per file, the same
    spy test_m6_shared_cache_reads_each_file_exactly_once_across_stages
    already uses. Only a read that returns text is counted: the wrapper
    records a path after real_read_text succeeds, so a probe for a path
    that does not exist (read_go_module_path's go.mod check, never
    created by this fixture) propagates its exception uncounted and
    never enters the exactly-once gate. FileCache.blanked_comments_only /
    blanked_for_ext / blanked_for_gate_matching each resolve a bare
    module-level name (blank_comments_only / blank_for_ext /
    blank_for_gate_matching) at call time, so wrapping those same names
    on the symbols module reaches every caller regardless of how the
    call arrives -- through the cache's own methods, or, for the one
    caller that reads a single-use view directly, around them. Those
    module functions never receive a path themselves, only `ext` and
    `text`, so path attribution rides on FileCache.raw instead: wrapped
    too, it records which text object came back for which path on every
    call (a hit or a miss returns the same object), and the blanking
    spies look that object up by identity to name the path a count
    belongs to. This identity keying holds only while a text object
    stays alive and distinct: two empty or single-character files could
    share one interned object, which could only misattribute a count --
    a false red -- never hide a duplicate blanking -- a false green --
    and the map is cleared between run 1 and run 2.
    """
    from collections import Counter

    root = tmp_path / "repo"
    _m6_sized_fixture(root)
    cfg = ScanConfig()
    cfg.asset_roots = ["js/"]
    inv = build_inventory(root, cfg)   # untimed, unspied -- a separate concern

    real_read_text = Path.read_text
    real_cache_raw = sym.FileCache.raw
    real_blankers = {name: getattr(sym, name) for name in
                     ("blank_comments_only", "blank_for_ext",
                      "blank_for_gate_matching")}

    read_calls = []
    text_id_to_uid = {}
    blank_calls = []

    def counting_read_text(self, *a, **kw):
        # one physical read per Path.read_text call, keyed on the path;
        # recorded only after real_read_text returns text, so a probe for
        # an absent path propagates its exception uncounted
        text = real_read_text(self, *a, **kw)
        read_calls.append(self)
        return text

    def recording_raw(self, uid, *a, **kw):
        # names the (path, text-object) pair the blanking spies key on
        text = real_cache_raw(self, uid, *a, **kw)
        text_id_to_uid[id(text)] = uid
        return text

    def make_blank_wrapper(name, real_func):
        def wrapper(ext, text, *a, **kw):
            # attributes this call to a path by the identity of the text
            # it received -- the module function itself never sees a path
            uid = text_id_to_uid.get(id(text), "<unattributed>")
            blank_calls.append((uid, name))
            return real_func(ext, text, *a, **kw)
        return wrapper

    real_read_bytes = Path.read_bytes

    def counting_read_bytes(self, *a, **kw):
        # recorded only once the bytes are returned, as counting_read_text does
        data = real_read_bytes(self, *a, **kw)
        read_calls.append(self)
        return data

    # a read through either door counts: the cache decodes bytes itself,
    # and read_text is the other way a file's text can be taken
    monkeypatch.setattr(Path, "read_text", counting_read_text)
    monkeypatch.setattr(Path, "read_bytes", counting_read_bytes)
    monkeypatch.setattr(sym.FileCache, "raw", recording_raw)
    for name, real_func in real_blankers.items():
        monkeypatch.setattr(sym, name, make_blank_wrapper(name, real_func))

    # run 1: ONE shared cache across symbols + edges (+ tables, internally)
    # generated_at="X" on every build call below makes run 1 and run 2
    # byte-comparable -- the only varying input is cache sharing itself
    cache = sym.FileCache(root)
    sa = sym.build_symbols_artifact(root, inv["manifest"], cfg,
                                    generated_at="X", cache=cache)
    ea = edges.build_edges_artifact(root, sa, cfg, generated_at="X", cache=cache)
    assert ea   # sanity: the artifact still built correctly

    read_counts = Counter(str(p) for p in read_calls)   # reads per path
    blank_counts = Counter(blank_calls)   # blankings per (path, function)
    # printed unconditionally (pass or fail) -- the maxima are the record
    print(f"m6 shared-run maxima: reads={max(read_counts.values())} "
         f"blankings={max(blank_counts.values())}")
    assert max(read_counts.values()) == 1, sorted(
        (p, c) for p, c in read_counts.items() if c != 1)
    assert max(blank_counts.values()) == 1, sorted(
        (k, c) for k, c in blank_counts.items() if c != 1)

    # run 2: TWO separate caches -- the unshared shape, created
    # deliberately to show the redundancy the shared cache above removes,
    # as a count
    read_calls.clear()
    text_id_to_uid.clear()
    blank_calls.clear()
    sa2 = sym.build_symbols_artifact(root, inv["manifest"], cfg, generated_at="X",
                                     cache=sym.FileCache(root))
    ea2 = edges.build_edges_artifact(root, sa2, cfg, generated_at="X",
                                     cache=sym.FileCache(root))

    read_counts2 = Counter(str(p) for p in read_calls)
    blank_counts2 = Counter(blank_calls)
    print(f"m6 separate-run maxima: reads={max(read_counts2.values())} "
         f"blankings={max(blank_counts2.values())}")
    assert max(read_counts2.values()) > 1, "two separate caches never re-read a file"
    assert max(blank_counts2.values()) > 1, (
        "two separate caches never recomputed a blanked view")

    # the shared-cache and two-cache artifacts must be byte-equal: the
    # count halves above prove sharing happened, this proves sharing
    # changed nothing the artifact carries
    print(f"m6 sa == sa2 and ea == ea2: {sa == sa2 and ea == ea2}")
    assert sa == sa2
    assert ea == ea2


@pytest.mark.timing
def test_m6_the_shared_cache_run_finishes_within_a_cpu_time_budget(tmp_path):
    """A hang guard, not a speed target: the same shared-cache
    symbols+edges run pinned above, timed on CPU seconds
    (time.process_time()) rather than wall clock, so another process's
    load spike on a shared machine cannot inflate the number the way it
    inflates a wall-clock duration. The budget is deliberately loose: the
    healthy run measured about 1.1 to 1.2 s of CPU on this fixture;
    the 10 s budget leaves roughly eightfold
    headroom -- an order-of-magnitude regression catcher, never a
    performance target."""
    root = tmp_path / "repo"
    _m6_sized_fixture(root)
    cfg = ScanConfig()
    cfg.asset_roots = ["js/"]
    inv = build_inventory(root, cfg)   # untimed -- a separate concern

    cache = sym.FileCache(root)
    cpu_start = time.process_time()   # CPU seconds of this process, not wall clock
    wall_start = time.perf_counter()  # recorded, never asserted on -- see above
    sa = sym.build_symbols_artifact(root, inv["manifest"], cfg, cache=cache)
    edges.build_edges_artifact(root, sa, cfg, cache=cache)
    cpu_elapsed = time.process_time() - cpu_start
    wall_elapsed = time.perf_counter() - wall_start

    # printed unconditionally (pass or fail) -- both numbers are the record;
    # only cpu_elapsed is ever a gate
    print(f"m6 shared-run cpu_elapsed={cpu_elapsed:.3f}s "
         f"wall_elapsed={wall_elapsed:.3f}s")
    assert cpu_elapsed < 10.0, (
        f"shared-cache symbols+edges used {cpu_elapsed:.2f}s of CPU time for "
        f"400 files -- an order-of-magnitude hang regression, budget is "
        f"deliberately loose")


# ===========================================================================
# inventory.py's _is_binary must not treat ANY NUL
# byte anywhere in the checked prefix as proof of binary content, with no
# density check. A valid UTF-8 source file containing a single
# INTENTIONAL literal NUL byte (a sentinel value inside a string literal)
# would be silently classified as binary and dropped from the manifest
# entirely, so build_inventory would never scan it at all. So the NUL
# tell requires the SAME density the function's own fallback path
# already uses for its non-text-byte ratio (0.30) -- a real UTF-16-
# without-BOM file (or dense binary) shows NULs at roughly that density
# or higher; one rare, intentional NUL in an otherwise normal text file
# does not.
# ===========================================================================

def test_binary_detection_tolerates_a_rare_literal_nul_in_valid_utf8_text():
    from ambitgraph.inventory import _is_binary
    text = "var lastWrote = '\x00'; // sentinel to force a retry\n"
    assert _is_binary(text.encode("utf-8")) is False


def test_binary_detection_still_catches_utf16_without_bom():
    from ambitgraph.inventory import _is_binary
    # ASCII-range UTF-16LE: a NUL byte after every ASCII character, ~50%
    # density -- the exact pattern this check exists to catch.
    assert _is_binary("hello world, this is a real sentence".encode("utf-16-le")) is True


def test_binary_detection_still_catches_dense_null_padded_binary():
    from ambitgraph.inventory import _is_binary
    assert _is_binary(b"\x00" * 50 + b"PNGDATA" + b"\x00" * 50) is True


def test_m2_delete_from_not_double_counted_as_a_bare_from_read():
    text = "DELETE FROM widgets WHERE id=1;\n"
    blanked = sym.blank_comments_only(".sql", text)
    sites = tables._table_sites(blanked)
    assert len(sites) == 1
    assert sites[0][1] == "write" and sites[0][2] == "widgets"


def test_m4_java_has_call_grammar_and_is_not_reported_as_skipped(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "X.java").write_text(
        'public class X { public String get() { return ""; } }\n',
        encoding="utf-8")
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    sa = sym.build_symbols_artifact(root, inv["manifest"], cfg)
    art = edges.build_edges_artifact(root, sa, cfg)
    skipped_globs = {d["glob"] for d in art["coverage"]["skipped"]}
    assert "*.java" not in skipped_globs
    assert "*.java" in art["coverage"]["parsed"]


def test_m4_sql_and_sh_still_reported_skipped_with_honest_reason(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "x.sql").write_text("SELECT 1;\n", encoding="utf-8")
    (root / "y.sh").write_text("echo hi\n", encoding="utf-8")
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    sa = sym.build_symbols_artifact(root, inv["manifest"], cfg)
    art = edges.build_edges_artifact(root, sa, cfg)
    by_glob = {d["glob"]: d["reason"] for d in art["coverage"]["skipped"]}
    assert "*.sql" in by_glob and "no include/call grammar" in by_glob["*.sql"]
    assert "*.sh" in by_glob and "no include/call grammar" in by_glob["*.sh"]


# ===========================================================================
# The export's consumer gives every .sql unit an empty methods list -- it
# never treats a DDL object as a method. Exporting DDL as methods would
# therefore BREAK schema parity with it, not fix it, so the export never
# does.
#
# The related hazard IS handled here: SQL's CREATE FUNCTION would get kind
# "function" -- the exact same string JS/Python/shell functions use -- and
# because "function" is missing from codelib.py's _DDL_SYMBOL_KINDS
# exclusion set (unlike "procedure", which IS excluded), a CREATE FUNCTION
# statement would LEAK into a .sql unit's `methods` list. Hence a distinct
# "sql_function" kind at extraction, added to the DDL exclusion set
# alongside table/view/index/trigger/procedure -- so methods for .sql units
# are always [].
# ===========================================================================

def test_m7_sql_create_function_gets_distinct_kind_not_confused_with_code_functions():
    text = (
        "CREATE FUNCTION get_total(x INT) RETURNS INT\n"
        "BEGIN\n"
        "  RETURN x;\n"
        "END;\n"
    )
    syms = sym.extract_sql_symbols(text)
    assert syms and syms[0]["name"] == "get_total"
    assert syms[0]["kind"] == "sql_function"


def test_m7_sql_function_excluded_from_codelib_methods_matching_client_ground_truth(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "routines.sql").write_text(
        "CREATE FUNCTION get_total(x INT) RETURNS INT\nBEGIN\n  RETURN x;\nEND;\n",
        encoding="utf-8")
    out = tmp_path / "repo_scan"
    advance(root, ScanConfig(), out)
    payload = codelib.build_codelib_export(out)
    unit = next(u for u in payload["units"] if u["id"] == "routines.sql")
    # the consumer's contract: every .sql unit's methods list is empty.
    assert unit["methods"] == []


def test_m2_insert_into_select_not_double_counted_as_a_bare_from_read():
    text = "INSERT INTO widgets_copy (id) SELECT id FROM widgets;\n"
    blanked = sym.blank_comments_only(".sql", text)
    sites = tables._table_sites(blanked)
    names = sorted((s[1], s[2]) for s in sites)
    assert names == [("read", "widgets"), ("write", "widgets_copy")]


def test_m2_delete_from_across_newline_not_double_counted_as_a_read():
    # a fixed-width negative lookbehind, "(?<!DELETE )", cannot see past a
    # newline between DELETE and FROM -- exactly the same-shaped bug, on the
    # DELETE/FROM pair instead of ON DUPLICATE KEY UPDATE.
    text = "DELETE\nFROM widgets WHERE id=1;\n"
    blanked = sym.blank_comments_only(".sql", text)
    sites = tables._table_sites(blanked)
    assert len(sites) == 1
    assert sites[0][1] == "write" and sites[0][2] == "widgets"


def test_m2_delete_from_extra_spacing_not_double_counted_as_a_read():
    text = "DELETE  FROM widgets WHERE id=1;\n"
    blanked = sym.blank_comments_only(".sql", text)
    sites = tables._table_sites(blanked)
    assert len(sites) == 1
    assert sites[0][1] == "write" and sites[0][2] == "widgets"
