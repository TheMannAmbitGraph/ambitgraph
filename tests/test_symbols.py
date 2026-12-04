"""The file plane, the blanking mechanism, and the five symbol grammars. No
LLM, no network — every extractor here is static analysis over text already
on disk.

Fixtures are invented (tests/fixtures/symbols/), authored to exercise the
constructs each grammar reads, never copied from a real codebase.
"""
import ast
import json

import pytest

from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory
from ambitgraph import symbols as sym

import _samples  # tests/_samples.py

#: the symbols family, its page samples under their page names
FIX = _samples.family("symbols")


def _read(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


# ===========================================================================
# The file plane (tests 1-6)
# ===========================================================================

def test_01_every_manifest_entry_gets_one_row_including_zero_symbols(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.py").write_text("def f(x):\n    return x\n", encoding="utf-8")
    (root / "b.css").write_text("body { margin: 0; }\n", encoding="utf-8")
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    plane = sym.build_file_plane(root, inv["manifest"], cfg)
    assert len(plane["files"]) == len(inv["manifest"]) == 2
    by_uid = {f["uid"]: f for f in plane["files"]}
    assert by_uid["b.css"]["symbols"] == []


def test_02_secret_skipped_file_has_no_row(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.py").write_text("def f():\n    pass\n", encoding="utf-8")
    (root / ".env").write_text("SECRET=1\n", encoding="utf-8")
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    plane = sym.build_file_plane(root, inv["manifest"], cfg)
    uids = {f["uid"] for f in plane["files"]}
    assert ".env" not in uids
    assert "a.py" in uids


def test_03_binary_js_has_no_row(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "good.js").write_text("function f() {}\n", encoding="utf-8")
    # a handful of NUL bytes in mostly-ASCII content is not sufficient
    # proof of binary content on its own (a real source file can
    # legitimately carry one intentional literal NUL -- see
    # test_review_fixpass.py's binary-detection section), so this fixture
    # is densely NUL-padded, matching the actual
    # UTF-16-without-BOM/compiled-blob pattern the check exists to catch.
    (root / "bad.js").write_bytes(b"\x00" * 20 + b"binary junk" + b"\x00" * 20)
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    plane = sym.build_file_plane(root, inv["manifest"], cfg)
    uids = {f["uid"] for f in plane["files"]}
    assert "bad.js" not in uids
    assert "good.js" in uids


def test_04_lines_equals_newline_count_plus_one_no_trailing_newline(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    p = root / "a.py"
    p.write_bytes(b"def f():\n    return 1")   # no trailing newline
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    plane = sym.build_file_plane(root, inv["manifest"], cfg)
    row = plane["files"][0]
    text = p.read_text(encoding="utf-8")
    assert row["lines"] == text.count("\n") + 1


def test_05_sha1_and_bytes_copied_from_manifest_not_recomputed(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    cfg = ScanConfig()
    # a manifest with a DELIBERATELY fake sha1/bytes -- if build_file_plane
    # ever recomputed these from disk, the fake values would be overwritten
    fake_manifest = [{"path": "a.py", "bytes": 999999, "sha1": "deadbeef0000"}]
    plane = sym.build_file_plane(root, fake_manifest, cfg)
    row = plane["files"][0]
    assert row["sha1"] == "deadbeef0000"
    assert row["bytes"] == 999999


def test_06_sorted_by_uid_and_two_runs_are_byte_identical(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "z.py").write_text("def z():\n    pass\n", encoding="utf-8")
    (root / "a.py").write_text("def a():\n    pass\n", encoding="utf-8")
    (root / "m.js").write_text("function m() {}\n", encoding="utf-8")
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    plane = sym.build_file_plane(root, inv["manifest"], cfg)
    uids = [f["uid"] for f in plane["files"]]
    assert uids == sorted(uids)

    art1 = sym.build_symbols_artifact(root, inv["manifest"], cfg,
                                      generated_at="2026-08-22T00:00:00Z")
    art2 = sym.build_symbols_artifact(root, inv["manifest"], cfg,
                                      generated_at="2026-08-22T00:00:00Z")
    b1 = json.dumps(art1, indent=1, sort_keys=False).encode("utf-8")
    b2 = json.dumps(art2, indent=1, sort_keys=False).encode("utf-8")
    assert b1 == b2


# ===========================================================================
# JAVA_SPAN_WALK_FALLBACKS surfaced in the artifact: the counter is a
# process-global Counter, so left alone it would be incremented forever
# across every scan a process ever ran and surfaced in no artifact.
# build_symbols_artifact resets it AT ENTRY (PER-SCAN, never a prior scan's carried-over total)
# and, when nonzero after the scan that populates it, emits it as an
# ADDITIVE "java_span_fallbacks" key in the coverage dict -- absent (never
# present-and-zero) on a clean scan, the same "absent is not false"
# posture every other optional coverage key here already takes.
# ===========================================================================

def test_java_span_fallback_key_present_with_the_right_counter_on_a_stray_brace_file(tmp_path):
    """A .java file with an extra unmatched `}` trips the walker's own
    unmatched_close_brace fallback -- the ARTIFACT's coverage dict must
    surface it, not just the process-global counter a caller would have
    to know to read separately.
    REVERT-RED: drop the reset-at-entry/emit-after-scan pair in
    build_symbols_artifact (read JAVA_SPAN_WALK_FALLBACKS directly,
    unreset, never committed into `coverage`) and this key is simply
    absent from the artifact -- this assertion fails."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "Stray.java").write_text(
        "public class Stray {\n"
        "    void m() {}\n"
        "    }\n"          # one extra, unmatched close brace
        "}\n",
        encoding="utf-8")
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    art = sym.build_symbols_artifact(root, inv["manifest"], cfg,
                                     generated_at="2026-09-02T00:00:00Z")
    assert art["coverage"]["java_span_fallbacks"] == {"unmatched_close_brace": 1}


def test_java_span_fallback_samples_name_the_tripping_file(tmp_path):
    """The counter says HOW OFTEN the walker fell back; the capped
    uid-sample list says WHERE -- without it a nonzero counter on a real
    repo names no file to open. The samples ride the same additive
    posture: present only when nonempty, cleared per scan beside the
    counter, capped at JAVA_SPAN_WALK_FALLBACK_SAMPLE_CAP -- and beside
    them "java_span_fallback_files" carries the TRUE count of attributed
    files, with no omitted key below the cap (the cap did not cut).
    REVERT: drop the per-file delta capture in build_file_plane (or the
    emit in build_symbols_artifact) and the samples key is absent while
    the counter still reads 1 -- the first assertion fails; drop the
    file tally and the files assertion fails."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "Stray.java").write_text(
        "public class Stray {\n"
        "    void m() {}\n"
        "    }\n"
        "}\n",
        encoding="utf-8")
    (root / "Clean.java").write_text(
        "public class Clean {\n"
        "    void m() {}\n"
        "}\n",
        encoding="utf-8")
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    art = sym.build_symbols_artifact(root, inv["manifest"], cfg,
                                     generated_at="2026-09-02T00:00:00Z")
    assert art["coverage"]["java_span_fallback_samples"] == ["Stray.java"]
    assert art["coverage"]["java_span_fallbacks"] == {"unmatched_close_brace": 1}
    assert art["coverage"]["java_span_fallback_files"] == 1
    assert "java_span_fallback_samples_omitted" not in art["coverage"]


def test_java_span_fallback_files_states_the_remainder_past_the_cap(tmp_path):
    """Seven tripping files against a cap of five: the samples list is
    the capped, SORTED head; "java_span_fallback_files" carries the true
    count of attributed files -- the event counter cannot stand in for
    it (events and files are different units: one file can trip twice)
    -- and "java_span_fallback_samples_omitted" states exactly how many
    files the cap cut, so five names can never read as the whole story
    over a seven-file reality.
    REVERT: drop the file tally (or its emission) and the files/omitted
    assertions fail -- the artifact goes back to a capped list with no
    stated remainder."""
    root = tmp_path / "repo"
    root.mkdir()
    for i in range(7):
        (root / f"Stray{i}.java").write_text(
            "public class Stray {\n"
            "    void m() {}\n"
            "    }\n"
            "}\n",
            encoding="utf-8")
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    art = sym.build_symbols_artifact(root, inv["manifest"], cfg,
                                     generated_at="2026-09-02T00:00:00Z")
    cov = art["coverage"]
    assert cov["java_span_fallbacks"] == {"unmatched_close_brace": 7}
    assert cov["java_span_fallback_samples"] == [
        "Stray0.java", "Stray1.java", "Stray2.java", "Stray3.java",
        "Stray4.java"]
    assert cov["java_span_fallback_samples"] == sorted(
        cov["java_span_fallback_samples"])
    assert cov["java_span_fallback_files"] == 7
    assert cov["java_span_fallback_samples_omitted"] == 2


def test_java_span_fallback_key_absent_on_a_clean_scan(tmp_path):
    """A balanced .java file never trips the walker -- the key must be
    OMITTED entirely, never present-and-zero. This is also the golden-
    untouched claim's own mechanism: tests/fixtures/codelib/golden's two
    .jsp fixtures (its own <%! %> bodies all balance, traced by hand)
    produce this same absence, so expected-export.json's
    _ambit.coverage.symbols dict is unaffected by this addition.

    The counter, the uid-sample list AND the file tally are all SEEDED
    here before the scan -- run in isolation, unseeded process-globals
    would be empty anyway and the assertions would prove nothing. The
    artifact's key-absence alone can only ever prove the COUNTER half
    of the reset (the samples emit is nested under the counter's own
    gate, so a surviving sample hides behind a cleared counter) -- the
    sample-list and tally halves are therefore asserted at the SOURCE,
    on the module globals after the scan.
    REVERT, per half: drop JAVA_SPAN_WALK_FALLBACKS.clear() at
    build_symbols_artifact's entry and the two key-absence assertions
    go red (the seeded count leaks into coverage); drop the sample-list
    clear (or the tally reset) and the corresponding globals assertion
    goes red -- and the seeded name survives to poison a LATER tripping
    scan, the leak the next test pins at the artifact level."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "Clean.java").write_text(
        "public class Clean {\n"
        "    void m() {}\n"
        "}\n",
        encoding="utf-8")
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    sym.JAVA_SPAN_WALK_FALLBACKS["unmatched_close_brace"] += 1
    sym.JAVA_SPAN_WALK_FALLBACK_SAMPLES.append("Seeded.java")
    sym.JAVA_SPAN_WALK_FALLBACK_FILES += 1
    art = sym.build_symbols_artifact(root, inv["manifest"], cfg,
                                     generated_at="2026-09-02T00:00:00Z")
    assert "java_span_fallbacks" not in art["coverage"]
    assert "java_span_fallback_samples" not in art["coverage"]
    assert sym.JAVA_SPAN_WALK_FALLBACK_SAMPLES == []
    assert sym.JAVA_SPAN_WALK_FALLBACK_FILES == 0


def test_a_seeded_stale_sample_never_reaches_a_later_scans_coverage(tmp_path):
    """The leak the reset-at-entry exists to stop, pinned where it would
    surface: a sample left over from an earlier scan (or a direct
    build_file_plane caller) must never be published as a LATER scan's
    own coverage. A stale name is seeded, a clean scan runs (its
    artifact stays key-free), then a scan over a genuinely tripping
    file runs -- its samples must name that file ALONE, with a file
    tally of exactly one.
    REVERT: drop the sample-list clear (and the tally reset) at
    build_symbols_artifact's entry and the tripping scan's coverage
    reads ['LeakedFromEarlierScan.java', 'Stray.java'] with files == 2
    -- a file name from another scan published as this scan's finding."""
    clean_root = tmp_path / "clean"
    clean_root.mkdir()
    (clean_root / "Clean.java").write_text(
        "public class Clean {\n"
        "    void m() {}\n"
        "}\n",
        encoding="utf-8")
    trip_root = tmp_path / "trip"
    trip_root.mkdir()
    (trip_root / "Stray.java").write_text(
        "public class Stray {\n"
        "    void m() {}\n"
        "    }\n"
        "}\n",
        encoding="utf-8")
    cfg = ScanConfig()
    sym.JAVA_SPAN_WALK_FALLBACK_SAMPLES.append("LeakedFromEarlierScan.java")
    sym.JAVA_SPAN_WALK_FALLBACK_FILES += 1
    inv_clean = build_inventory(clean_root, cfg)
    art_clean = sym.build_symbols_artifact(clean_root, inv_clean["manifest"],
                                           cfg,
                                           generated_at="2026-09-02T00:00:00Z")
    assert "java_span_fallback_samples" not in art_clean["coverage"]
    inv_trip = build_inventory(trip_root, cfg)
    art_trip = sym.build_symbols_artifact(trip_root, inv_trip["manifest"],
                                          cfg,
                                          generated_at="2026-09-02T00:00:00Z")
    assert art_trip["coverage"]["java_span_fallback_samples"] == ["Stray.java"]
    assert art_trip["coverage"]["java_span_fallback_files"] == 1


# ===========================================================================
# Blanking (tests 7-10)
# ===========================================================================

def test_07_method_shaped_line_inside_jsp_comment_yields_no_symbol():
    text = _read("jsp_comment_hides_method.jsp")
    syms = sym.extract_jsp_symbols(text)
    names = {s["name"] for s in syms}
    assert "hidden" not in names
    assert "real" in names


def test_08_slashes_inside_string_literal_do_not_start_a_comment():
    text = _read("jsp_string_with_slashes.jsp")
    syms = sym.extract_jsp_symbols(text)
    names = {s["name"] for s in syms}
    # the method survives intact -- a naive comment-blanker that treated the
    # "//" inside "http://example.com" as a line comment would have eaten
    # the rest of the method body and lost the closing brace/paren balance
    assert "urlOf" in names


def test_09_line_number_after_40_line_block_comment_is_correct():
    text = _read("jsp_long_block_comment.jsp")
    syms = sym.extract_jsp_symbols(text)
    by_name = {s["name"]: s for s in syms}
    assert by_name["afterComment"]["line"] == 42


def test_10_escaped_newline_inside_js_string_does_not_shift_line_numbers():
    text = _read("js_escaped_newline_string.js")
    syms = sym.extract_js_symbols(text)
    by_name = {s["name"]: s for s in syms}
    assert by_name["afterString"]["line"] == 3


# ===========================================================================
# Java / JSP (tests 11-19)
# ===========================================================================

@pytest.fixture(scope="module")
def jsp_syms():
    return sym.extract_jsp_symbols(_read("jsp_declarations.jsp"))


def test_11_public_static_method_in_scriptlet_decl(jsp_syms):
    by_name = {s["name"]: s for s in jsp_syms}
    f = by_name["f"]
    assert f["visibility"] == "public"
    assert "int a" in f["signature"]
    assert f["line"] == 4
    assert f["kind"] == "method"


def test_12_bare_call_site_yields_nothing(jsp_syms):
    names = {s["name"] for s in jsp_syms}
    assert "foo" not in names


def test_13_keyword_return_type_reject(jsp_syms):
    names = {s["name"] for s in jsp_syms}
    assert "callback" not in names


def test_14_three_line_wrapped_signature_captured_whole(jsp_syms):
    by_name = {s["name"]: s for s in jsp_syms}
    w = by_name["wrapped"]
    assert "String a" in w["signature"]
    assert "String b" in w["signature"]
    assert "String c" in w["signature"]
    assert not w.get("truncated")


def test_15_twelve_line_wrapped_signature_capped_and_marked(jsp_syms):
    by_name = {s["name"]: s for s in jsp_syms}
    n = by_name["neverBalances"]
    assert n.get("truncated") is True   # marked, never silently truncated


def test_16_javadoc_first_sentence_stripped_of_star_prefixes(jsp_syms):
    by_name = {s["name"]: s for s in jsp_syms}
    assert by_name["f"]["doc"] == "Adds two numbers together."


def test_17_blank_line_between_javadoc_and_declaration_still_binds(jsp_syms):
    by_name = {s["name"]: s for s in jsp_syms}
    assert by_name["greet"]["doc"] == "Builds a greeting."


def test_18_class_inside_scriptlet_decl_yields_class_kind(jsp_syms):
    by_name = {s["name"]: s for s in jsp_syms}
    assert by_name["Foo"]["kind"] == "class"


def test_19_scriptlet_method_yields_nothing_and_blind_sentence_present(jsp_syms):
    names = {s["name"] for s in jsp_syms}
    assert "scriptletMethod" not in names
    assert (
        "Java declarations inside JSP scriptlet blocks (<% %>) are not "
        "read — only <%! %> declaration blocks, which are the only place "
        "a JSP may declare a method."
    ) in sym.BLIND_SENTENCES


def test_java_file_scope_tier1b_bonus():
    """Tier 1b: '.java at file scope' reuses the SAME grammar with no
    <%! %> gate."""
    text = _read("java_file_scope.java")
    syms = sym.extract_java_symbols(text)
    by_name = {s["name"]: s for s in syms}
    assert by_name["WidgetUtil"]["kind"] == "class"
    assert by_name["label"]["kind"] == "method"
    assert "Widget helpers" not in by_name  # sanity: no phantom symbol
    assert by_name["WidgetUtil"]["doc"] == "Utility helpers for widgets."


# ===========================================================================
# JS / Python / shell / SQL (tests 20-28)
# ===========================================================================

def test_20_all_three_js_forms_found_deduped_ordered_by_line():
    syms = sym.extract_js_symbols(_read("js_three_forms.js"))
    names = [s["name"] for s in syms]
    assert names == sorted(names, key=lambda n: next(
        s["line"] for s in syms if s["name"] == n))
    assert set(names) == {"fmt", "render", "helper"}
    assert len([n for n in names if n == "fmt"]) == 1   # duplicates collapse
    by_name = {s["name"]: s for s in syms}
    assert by_name["fmt"]["line"] < by_name["helper"]["line"]


def test_21_js_signature_carries_real_parameter_list():
    syms = sym.extract_js_symbols(_read("js_three_forms.js"))
    by_name = {s["name"]: s for s in syms}
    assert "value" in by_name["fmt"]["signature"]
    assert by_name["fmt"]["signature"] != "fmt()"


def test_22_jsdoc_block_above_js_function_becomes_doc():
    syms = sym.extract_js_symbols(_read("js_three_forms.js"))
    by_name = {s["name"]: s for s in syms}
    assert by_name["fmt"]["doc"] == "Formats a value as a string."


def test_23_python_def_gets_param_list_and_docstring_first_sentence():
    syms = sym.extract_python_symbols(_read("py_module_scope.py"))
    by_name = {s["name"]: s for s in syms}
    assert "a, b" in by_name["add"]["signature"] or (
        "a" in by_name["add"]["signature"] and "b" in by_name["add"]["signature"])
    assert by_name["add"]["doc"] == "Adds two numbers and returns the sum."


def test_24_unparseable_python_still_yields_symbols_via_regex():
    text = _read("py_unparseable.py")
    with pytest.raises(SyntaxError):
        ast.parse(text)          # confirms the fixture really is unparseable
    syms = sym.extract_python_symbols(text)
    by_name = {s["name"]: s for s in syms}
    assert by_name["foo"]["doc"] == "Returns the sum of x and y."


def test_25_shell_function_gets_hash_block_above_as_doc():
    syms = sym.extract_shell_symbols(_read("shell_function.sh"))
    by_name = {s["name"]: s for s in syms}
    assert by_name["greet"]["kind"] == "function"
    assert by_name["greet"]["doc"].startswith("Prints a friendly greeting.")


def test_26_sql_file_yields_one_symbol_per_ddl_object_with_right_kind():
    syms = sym.extract_sql_symbols(_read("sql_ddl.sql"))
    by_name = {s["name"]: s for s in syms}
    assert by_name["garage_items"]["kind"] == "table"
    assert by_name["active_items"]["kind"] == "view"
    assert by_name["idx_items_name"]["kind"] == "index"
    assert by_name["garage_items"]["doc"] == "Stores registered garage items."


def test_27_ts_file_uses_js_grammar_and_blind_sentence_present():
    """A blanket 'arrows/class methods/TS type-only are not read' sentence
    would be false -- this test pins the narrower blind sentences that
    describe what actually stays unread, since arrows/classes/
    interface/type/enum are in the grammar (tests 29-42 below prove each one
    is read)."""
    syms = sym.extract_js_symbols(_read("ts_file.ts"))
    by_name = {s["name"]: s for s in syms}
    assert "id: number" in by_name["formatId"]["signature"] or \
        "id" in by_name["formatId"]["signature"]
    # sentence 2 also names the window./this./obj.-arrow-assignment misses
    # and the `const Foo = class Bar {}` class-expression miss, so
    # membership is checked by substring (the sentence's own text opens
    # with the bare-arrow clause).
    assert any(
        "A single-parameter arrow function written without parentheses "
        "(`const f = x => x`) is not read — only the parenthesized-"
        "parameter form (`const f = (x) => x`) is." in s
        for s in sym.BLIND_SENTENCES)
    assert (
        "The properties and method signatures listed inside a TypeScript "
        "`interface` or `type` body are not read as symbols — only the "
        "interface/type declaration itself (its name, kind, and line) is."
    ) in sym.BLIND_SENTENCES


def test_28_css_file_yields_row_with_no_symbols_and_skipped_entry(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "style.css").write_text(_read("style.css"), encoding="utf-8")
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    plane = sym.build_file_plane(root, inv["manifest"], cfg)
    row = plane["files"][0]
    assert row["symbols"] == []
    globs = {e["glob"] for e in plane["coverage"]["skipped"]}
    assert "*.css" in globs
    reasons = {e["reason"] for e in plane["coverage"]["skipped"]}
    assert "no symbol grammar in v1" in reasons


# ===========================================================================
# The JS/TS grammar reads arrow-function assignments, ES class declarations +
# methods, and a first TS surface (interface/type/enum by name). Fixtures:
# js_arrow_and_class.js (plain JS) and ts_surface.ts (the TS-only surface). Line numbers below are pinned against the fixture
# files as authored; a fixture edit must update them together.
# ===========================================================================

@pytest.fixture(scope="module")
def arrow_class_syms():
    return sym.extract_js_symbols(_read("js_arrow_and_class.js"))


@pytest.fixture(scope="module")
def ts_surface_syms():
    return sym.extract_js_symbols(_read("ts_surface.ts"))


def test_29_top_level_const_arrow_assignment_is_a_function_symbol(arrow_class_syms):
    by_name = {s["name"]: s for s in arrow_class_syms}
    f = by_name["formatTotal"]
    assert f["kind"] == "function"
    assert "amount" in f["signature"]
    assert f["line"] == 2
    assert f["doc"] == "Formats a total as currency."
    assert f["visibility"] == "module"


def test_30_let_async_arrow_captures_async_in_signature(arrow_class_syms):
    by_name = {s["name"]: s for s in arrow_class_syms}
    c = by_name["counter"]
    assert c["kind"] == "function"
    assert "async" in c["signature"]
    assert "start" in c["signature"]
    assert c["line"] == 6


def test_31_object_property_arrow_is_a_method_symbol_with_doc(arrow_class_syms):
    by_name = {s["name"]: s for s in arrow_class_syms}
    a = by_name["area"]
    assert a["kind"] == "method"
    assert "w" in a["signature"] and "h" in a["signature"]
    assert a["doc"] == "Computes the area."
    # the pre-existing `name: function(...)` tier still works unchanged
    assert by_name["perimeter"]["kind"] == "method"


def test_32_bare_single_identifier_arrow_is_not_read(arrow_class_syms):
    names = {s["name"] for s in arrow_class_syms}
    assert "single" not in names


def test_33_class_declaration_yields_class_kind_with_doc(arrow_class_syms):
    by_name = {s["name"]: s for s in arrow_class_syms}
    c = by_name["Counter"]
    assert c["kind"] == "class"
    assert c["doc"] == "A simple counter widget."
    assert c["line"] == 21


def test_34_class_constructor_and_static_method_are_method_kind(arrow_class_syms):
    by_name_line = {(s["name"], s["line"]): s for s in arrow_class_syms}
    ctor = by_name_line[("constructor", 22)]
    assert ctor["kind"] == "method"
    assert "start" in ctor["signature"]
    create = by_name_line[("create", 26)]
    assert create["kind"] == "method"
    assert "static" in create["signature"]
    incr = by_name_line[("increment", 30)]
    assert incr["kind"] == "method"
    assert "async" in incr["signature"]


def test_35_class_getter_and_setter_get_distinct_kinds(arrow_class_syms):
    by_name_line = {(s["name"], s["line"]): s for s in arrow_class_syms}
    getter = by_name_line[("value", 35)]
    setter = by_name_line[("value", 39)]
    assert getter["kind"] == "getter"
    assert setter["kind"] == "setter"


def test_36_class_field_arrow_is_a_method_symbol(arrow_class_syms):
    by_name = {s["name"]: s for s in arrow_class_syms}
    h = by_name["handleClick"]
    assert h["kind"] == "method"
    assert "event" in h["signature"]
    assert h["line"] == 43


def test_37_same_name_methods_on_different_classes_both_survive():
    text = (
        "class A {\n"
        "    render() {\n"
        "        return 1;\n"
        "    }\n"
        "}\n"
        "\n"
        "class B {\n"
        "    render() {\n"
        "        return 2;\n"
        "    }\n"
        "}\n"
    )
    syms = sym.extract_js_symbols(text)
    renders = [s for s in syms if s["name"] == "render"]
    assert len(renders) == 2
    assert {s["line"] for s in renders} == {2, 8}


def test_38_arrow_and_class_symbols_sorted_by_line(arrow_class_syms):
    lines = [s["line"] for s in arrow_class_syms]
    assert lines == sorted(lines)


def test_39_interface_and_type_are_extracted_by_name_only(ts_surface_syms):
    by_name = {s["name"]: s for s in ts_surface_syms}
    named = by_name["Named"]
    assert named["kind"] == "interface"
    assert named["doc"] == "A named thing with an id."
    assert named["line"] == 2
    point = by_name["Point"]
    assert point["kind"] == "type"
    assert point["line"] == 8
    names = {s["name"] for s in ts_surface_syms}
    # the interface/type MEMBERS are not extracted as their own symbols
    assert "id" not in names
    assert "label" not in names
    assert "x" not in names
    assert "y" not in names


def test_40_interface_function_typed_property_does_not_leak_as_a_method(
        ts_surface_syms):
    names = {s["name"] for s in ts_surface_syms}
    # `onClick: (event: Event) => void;` inside interface Named is a TYPE
    # signature, not a real value -- must never be read as a method symbol
    assert "onClick" not in names


def test_41_enum_is_extracted_as_its_own_kind(ts_surface_syms):
    by_name = {s["name"]: s for s in ts_surface_syms}
    color = by_name["Color"]
    assert color["kind"] == "enum"
    assert color["doc"] == "The three traffic-light colors."
    names = {s["name"] for s in ts_surface_syms}
    assert "Red" not in names   # enum members are not individually extracted


def test_42_class_method_literally_named_get_is_method_not_getter(
        ts_surface_syms):
    by_name = {s["name"]: s for s in ts_surface_syms}
    g = by_name["get"]
    assert g["kind"] == "method"          # "public get(): T" -- a real
    assert g["visibility"] == "public"    # method named "get", not an
                                          # accessor (no bare "get x()")


def test_43_ts_typed_arrow_with_return_type_captures_signature(ts_surface_syms):
    by_name = {s["name"]: s for s in ts_surface_syms}
    w = by_name["wrap"]
    assert w["kind"] == "function"
    assert "value" in w["signature"]
    assert "string" in w["signature"]


# ===========================================================================
# THE COMMENT-BLANKING RULE: any text-matching pass blanks the comment
# syntax of the language it reads. blank_comments(text, syntax) is the syntax-NAMED entry point over
# the SAME length-and-newline-preserving blank() primitive above (one
# blanking law, never two) -- xml, c-style, hash in v1, so any pass
# anywhere in the engine that greps/counts raw text can close this class
# without re-deriving its own ad hoc comment stripper.
# ===========================================================================

def test_29_xml_comment_blanked_length_and_newlines_preserved():
    text = '<a>\n<!-- a\ncomment -->\n<b/>\n'
    out = sym.blank_comments(text, "xml")
    assert len(out) == len(text)
    assert out.count("\n") == text.count("\n")
    assert "<!--" not in out and "comment" not in out
    assert "<a>" in out and "<b/>" in out


def test_30_xml_unterminated_comment_blanks_to_eof():
    text = '<a/>\n<!-- never closes\n<b>still hidden</b>\n'
    out = sym.blank_comments(text, "xml")
    assert "<a/>" in out
    assert "<b>" not in out and "still hidden" not in out
    assert len(out) == len(text)


def test_31_c_style_line_and_block_comments_blanked():
    text = 'x = 1; // a comment\n/* block\nspans lines */\ny = 2;\n'
    out = sym.blank_comments(text, "c-style")
    assert "a comment" not in out
    assert "block" not in out and "spans lines" not in out
    assert "x = 1;" in out and "y = 2;" in out
    assert out.count("\n") == text.count("\n")


def test_32_c_style_comment_marker_inside_string_not_blanked():
    text = 'const url = "https://example.com/x"; // real comment\n'
    out = sym.blank_comments(text, "c-style")
    assert 'const url = "https://example.com/x";' in out    # string survives
    assert "real comment" not in out                        # comment gone


def test_33_c_style_unterminated_block_comment_blanks_to_eof():
    text = 'agent(); /* never closes\nmodel: "x", effort: "y"\n'
    out = sym.blank_comments(text, "c-style")
    assert "agent();" in out
    assert "model:" not in out and "effort:" not in out


def test_34_hash_comment_blanked_marker_inside_string_not_blanked():
    text = 'x = "a # b"  # a real comment\n'
    out = sym.blank_comments(text, "hash")
    assert 'x = "a # b"' in out         # the '#' inside the string survives
    assert "a real comment" not in out


def test_35_hash_comment_on_final_line_with_no_trailing_newline_blanks_to_eof():
    text = 'ok = 1\n# trailing comment, no newline after'
    out = sym.blank_comments(text, "hash")
    assert "ok = 1" in out
    assert "trailing comment" not in out
    assert len(out) == len(text)


def test_36_unknown_syntax_name_raises_never_silently_passes_through():
    with pytest.raises(ValueError):
        sym.blank_comments("// x\n", "javascript")   # not a real syntax name


def test_37_empty_text_returns_empty_for_every_syntax():
    for syntax in ("xml", "c-style", "hash"):
        assert sym.blank_comments("", syntax) == ""


# ===========================================================================
# A marker inside a Python TRIPLE-quoted string is never blanked under hash
# syntax. With only preserve_strings=('"', "'") (single chars), `"""` would
# scan as two back-to-back ordinary quoted spans rather than one continuous
# string -- the first quote pair closes immediately, the third quote opens a
# NEW span that fails to close on the very next raw newline (a non-backtick
# string cannot legally span one), so a `#` on the FOLLOWING line would be
# seen as a real top-level line comment and blanked. `blank()` takes
# `preserve_triple_quotes=`, the triple-delimited sibling of the
# preserve_strings= verbatim mode (parallel to how `strings=`/`triple_quotes=`
# are siblings in the full-blank direction), and "hash" declares it for
# '\"\"\"'/"'''", so Python, the most common hash-comment language, is handled
# by its own syntax family. Shell, this syntax family's other user, has no
# triple-quote construct, so it is unaffected.
# ===========================================================================

def test_38_hash_marker_inside_a_triple_quoted_string_is_never_blanked():
    text = ('x = """\n'
           '# not a real comment, inside a triple-quoted string\n'
           '"""\n'
           'y = 2  # this IS a real comment\n')
    out = sym.blank_comments(text, "hash")
    assert len(out) == len(text)
    assert out.count("\n") == text.count("\n")
    # the triple-quoted CONTENT survives verbatim -- same guarantee
    # test_34 already proves for a single/double-quoted string
    assert "# not a real comment, inside a triple-quoted string" in out
    assert "x = \"\"\"" in out
    # the real, top-level comment is still blanked
    assert "this IS a real comment" not in out
    assert "y = 2" in out


def test_39_hash_single_quote_triple_marker_inside_string_not_blanked():
    text = "x = '''\n# also not a comment\n'''\n"
    out = sym.blank_comments(text, "hash")
    assert "# also not a comment" in out
    assert len(out) == len(text)


def test_40_hash_unterminated_triple_quote_blanks_to_eof_like_a_real_container():
    text = 'x = """\nunterminated forever\n'
    out = sym.blank_comments(text, "hash")
    assert 'x = """' in out
    assert len(out) == len(text)
    assert out.count("\n") == text.count("\n")


# ===========================================================================
# blank_code(text, syntax) -- the
# sibling of blank_comments() for a caller doing STRUCTURAL/token scanning
# (a raw substring count of a required pin, a call-site name) rather than
# reading a string's own payload. Same syntax registry (xml/c-style/hash),
# same length-and-newline-preserving blank() primitive -- comments AND
# string-literal CONTENT are both blanked (the strings= mode), so a string
# that happens to CONTAIN the scanned substring can never be mistaken for
# real code. emit.py's check_script is one caller.
# ===========================================================================

def test_41_blank_code_blanks_string_content_not_just_comments():
    text = 'const url = "https://example.com/x"; // real comment\n'
    out = sym.blank_code(text, "c-style")
    assert "example.com" not in out             # string content IS blanked
    assert "real comment" not in out
    assert "const url" in out and "// real comment" not in out
    assert len(out) == len(text)


def test_42_blank_code_still_blanks_comments_same_as_blank_comments():
    text = 'x = 1; // a comment\n/* block\nspans lines */\ny = 2;\n'
    out = sym.blank_code(text, "c-style")
    assert "a comment" not in out
    assert "block" not in out and "spans lines" not in out
    assert "x = 1;" in out and "y = 2;" in out
    assert out.count("\n") == text.count("\n")


def test_43_blank_code_unknown_syntax_raises():
    with pytest.raises(ValueError):
        sym.blank_code("// x\n", "javascript")


# ===========================================================================
# CDATA passthrough on the shared xml config: a "<!--" living inside
# <![CDATA[ ... ]]> is opaque XML DATA, not a real comment -- it must never
# trigger comment-blanking, and the CDATA's own content must survive
# unchanged. It lives in _SYNTAX_BLANK_CONFIG["xml"], so every caller of
# the shared xml family (not just routedness's web.xml reader) gets it;
# pinned HERE, on the shared config directly, so a future edit to
# _SYNTAX_BLANK_CONFIG can never silently reopen the gap routedness's own
# tests/test_symbols_routedness.py CDATA tests also pin end-to-end.
# ===========================================================================

def test_44_xml_cdata_span_is_opaque_passthrough_not_comment_scanned():
    text = (
        "before\n"
        "<![CDATA[ a fake <!-- marker inside CDATA ]]>\n"
        "<!-- a real comment -->\n"
        "after\n"
    )
    out = sym.blank_comments(text, "xml")
    assert len(out) == len(text)
    assert out.count("\n") == text.count("\n")
    # the CDATA content, including its embedded "<!--", survives verbatim
    assert "a fake <!-- marker inside CDATA" in out
    # the real comment after it is still recognized and blanked normally
    # (proves the CDATA span was correctly exited, not left "open" forever)
    assert "a real comment" not in out
    assert "before" in out and "after" in out


# ===========================================================================
# The Python arm read from the syntax tree: methods, nested definitions,
# async definitions, overloads, and the two docstring shapes the raw-text
# reader misses. Every test here names one fact a Library drawing needs and
# the raw-text reader's two regular expressions cannot supply. The fallback
# arm keeps its own pin at test_24 -- a file the tree refuses must still
# yield rows.
# ===========================================================================

def _py_population():
    """The symbol rows of the fixture holding one of every Python shape."""
    return sym.extract_python_symbols(_read("py_ast_population.py"))


def _by_name_and_line(rows):
    """Index rows by (name, line), the identity a unit's rows are unique on.

    A name alone is not unique inside one file: three overloads of one
    function are three definitions sharing a name, told apart only by the
    line each one starts on.
    """
    return {(row["name"], row["line"]): row for row in rows}


def test_a_method_is_a_symbol_of_its_own_kind():
    rows = _py_population()
    methods = {row["name"] for row in rows if row["kind"] == "method"}
    assert methods == {"__init__", "_private", "slowly"}


def test_a_class_body_definition_is_found_in_the_module_scope_fixture():
    rows = sym.extract_python_symbols(_read("py_module_scope.py"))
    by_name = {row["name"]: row for row in rows}
    assert by_name["method"]["kind"] == "method"
    assert by_name["Inner"]["kind"] == "class"


def test_a_nested_function_is_a_symbol_and_is_not_called_a_method():
    rows = _py_population()
    by_name = {row["name"]: row for row in rows}
    assert by_name["inner"]["kind"] == "function"
    assert by_name["inner"]["visibility"] == "nested"


def test_a_function_whose_parameters_hold_a_closing_paren_is_still_found():
    rows = _py_population()
    by_name = {row["name"]: row for row in rows}
    # both are invisible to a pattern whose parameter span cannot cross a ")"
    assert by_name["with_tuple_default"]["kind"] == "function"
    assert by_name["spanning"]["kind"] == "function"


def test_an_async_definition_is_a_symbol_at_module_scope_and_in_a_class():
    rows = _py_population()
    by_name = {row["name"]: row for row in rows}
    assert by_name["fetch"]["kind"] == "function"
    assert by_name["slowly"]["kind"] == "method"


def test_three_overloads_of_one_name_are_three_rows_told_apart_by_line():
    rows = _py_population()
    widened_lines = sorted(row["line"] for row in rows
                           if row["name"] == "widened")
    assert len(widened_lines) == 3
    assert len(set(widened_lines)) == 3


def test_a_decorated_definition_is_recorded_at_its_def_line():
    rows = _py_population()
    lines = _read("py_ast_population.py").splitlines()
    decorated = [row for row in rows if row["name"] == "widened"]
    assert decorated, "the fixture's decorated definitions must be emitted"
    for row in decorated:
        # the row's line carries the def itself, never the decorator above it
        assert lines[row["line"] - 1].lstrip().startswith("def ")


def test_a_raw_prefixed_docstring_is_read():
    rows = _py_population()
    by_name = {row["name"]: row for row in rows}
    assert by_name["outer"]["doc"].startswith("Has a raw-prefixed docstring")


def test_a_class_header_with_a_trailing_comment_still_finds_its_docstring():
    rows = _py_population()
    by_name = {row["name"]: row for row in rows}
    assert by_name["Holder"]["doc"] == "Holds one value."


def test_a_method_states_whether_its_name_is_public_or_private():
    rows = _py_population()
    visibilities = {row["name"]: row["visibility"] for row in rows
                    if row["kind"] == "method"}
    assert visibilities["__init__"] == "public"
    assert visibilities["_private"] == "private"


def test_a_module_level_row_keeps_the_fields_the_shipped_artifact_has():
    """The equivalence fields. A module function and a class must come back
    exactly as the artifact has always carried them, because every current
    consumer reads those keys: a class signature stays the bare `class Name`
    and bases travel in the object schema instead.
    """
    rows = sym.extract_python_symbols(_read("py_module_scope.py"))
    by_name = {row["name"]: row for row in rows}
    assert by_name["add"]["visibility"] == "module"
    assert by_name["Config"]["visibility"] == "module"
    assert by_name["Config"]["signature"] == "class Config"
    assert by_name["add"]["signature"] == "def add(a, b)"


def test_rows_stay_sorted_by_the_line_they_start_on():
    rows = _py_population()
    assert rows == sorted(rows, key=lambda row: (row["line"], row["name"]))


# ===========================================================================
# A docstring's escapes. A row's `doc` is text a person reads on the page, so
# it must carry what the author WROTE -- the em dash, the middot, the name of
# the newline -- and never the escape sequence the source used to spell it. The
# fixture holds one definition per escape shape; the assertions name no shipped
# file's docstring text, because a test that did would go red the day that
# docstring is rewritten for its own good reasons.
# ===========================================================================

def _py_escapes():
    """The symbol rows of the fixture whose docstrings spell characters as escapes."""
    return sym.extract_python_symbols(_read("py_docstring_escapes.py"))


def test_a_docstrings_escapes_reach_the_row_as_the_characters_they_name():
    by_name = {row["name"]: row for row in _py_escapes()}
    # the source spells these with a backslash; the reader must see the value
    assert by_name["escaped_backslash"]["doc"] == (
        "Splits on \\n only, never on \\r\\n.")
    assert by_name["octal_escape"]["doc"] == (
        "Unquotes a path like caf\\303\\251.py.")


def test_a_docstrings_unicode_escape_reaches_the_row_as_the_real_character():
    by_name = {row["name"]: row for row in _py_escapes()}
    # the fixture's source spells these two characters — and ·
    assert by_name["unicode_escape"]["doc"] == "Joined by — and separated by ·."


def test_a_raw_prefixed_docstring_keeps_the_backslashes_it_declared():
    """The control on the escape rule: a raw-prefixed docstring means its
    backslashes verbatim, so its row must NOT decode them -- a decoder that
    also altered this one would be reaching past the escape rule.
    """
    by_name = {row["name"]: row for row in _py_escapes()}
    assert by_name["raw_prefix_keeps_its_backslashes"]["doc"] == (
        "Matches \\bword\\b by pattern.")


def test_a_docstring_with_no_escape_is_carried_through_unchanged():
    by_name = {row["name"]: row for row in _py_escapes()}
    assert by_name["no_escape_at_all"]["doc"] == "Returns nothing at all."


# ===========================================================================
# The fallback arm is COUNTED. The Tier 3 header promises that a refused parse
# is a degraded read and never a silent one, and a promise with no counter is a
# sentence. The java span-fallback keys are the precedent: emitted only when the
# tally is nonzero, because a scan whose every Python file parsed has nothing to
# disclose and absent is not false.
# ===========================================================================

def _artifact_over(tmp_path, files: dict):
    """Build the symbol artifact over a small repository of given files."""
    root = tmp_path / "repo"
    root.mkdir()
    for name, text in files.items():
        (root / name).write_text(text, encoding="utf-8")
    cfg = ScanConfig()
    inventory = build_inventory(root, cfg)
    return sym.build_symbols_artifact(root, inventory["manifest"], cfg)


def test_a_python_file_the_parser_refuses_is_counted_in_the_coverage(tmp_path):
    # the tree refuses this file for its print statement, while the pattern
    # reader can still see the def above it -- which is the whole case the
    # fallback arm exists for. A file so malformed that neither arm can read it
    # would count here too, but would prove nothing about the DEGRADED read.
    artifact = _artifact_over(tmp_path, {
        "fine.py": "def ok():\n    return 1\n",
        "older.py": 'def still_readable(x):\n    return x\n\nprint "py2"\n'})
    assert artifact["coverage"]["python_pattern_fallback_files"] == 1
    # and the degraded read still produced its rows, which is why it is a
    # fallback rather than a failure
    rows = [row for f in artifact["files"] if f["uid"] == "older.py"
            for row in f["symbols"]]
    assert [row["name"] for row in rows] == ["still_readable"]


def test_a_scan_whose_python_all_parsed_discloses_no_fallback_at_all(tmp_path):
    """Absent is not false: a key reading zero would claim a disclosure nobody
    needed, and the java tallies set the precedent of emitting only on nonzero.
    """
    artifact = _artifact_over(tmp_path, {"fine.py": "def ok():\n    return 1\n"})
    assert "python_pattern_fallback_files" not in artifact["coverage"]
