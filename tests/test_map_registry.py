"""ambit_map/registry.py tests. Pure unit tests over the registry module,
plus a session-scoped real-engine-scan fixture (its own copy -- this file
must not import test_map_spine.py or use tests/conftest.py) used only for
the provenance/timestamp-shaped checks.
"""
import ast
import html
import json
import subprocess
import sys
from pathlib import Path

import pytest

from ambit_map import registry as reg

import _samples  # tests/_samples.py

ROOT = Path(__file__).resolve().parents[1]
#: the map_repo family, its page samples under their page names
FIXTURE_REPO = _samples.family("map_repo")


@pytest.fixture(scope="session")
def _scan_result(tmp_path_factory):
    base = tmp_path_factory.mktemp("map_run_reg")
    cfg = base / "map_cfg.json"
    cfg.write_text('{"asset_roots": ["js/"]}\n', encoding="utf-8", newline="\n")
    out = base / "out"
    proc = subprocess.run(
        [sys.executable, "-m", "ambitgraph", "scan", str(FIXTURE_REPO),
         "--config", str(cfg), "--out", str(out)],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=300)
    assert proc.returncode in (0, 3), proc.stdout + proc.stderr
    return out


@pytest.fixture(scope="session")
def map_run(_scan_result):
    return _scan_result


@pytest.fixture(scope="session")
def symbols_artifact(map_run):
    return json.loads((map_run / "results" / "symbols.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# esc
# ---------------------------------------------------------------------------

_ADVERSARIAL = [
    "<script>alert(1)</script>", "\"onmouseover='x'", "a & b < c > d \"e\" 'f'",
    "&amp; already escaped", "plain text", "", "<<<>>>&&&\"\"\"'''",
    "mixed <b>bold</b> & 'quoted'",
]


def test_esc_matches_stdlib_html_escape_over_an_adversarial_corpus():
    for s in _ADVERSARIAL:
        assert reg.esc(s) == html.escape(s, quote=True)


def test_esc_handles_none_and_non_string_values():
    assert reg.esc(None) == ""
    assert reg.esc(7) == "7"
    assert reg.esc(0) == "0"
    assert reg.esc(True) == "True"


def test_esc_escapes_ampersand_first():
    assert reg.esc("&lt;") == "&amp;lt;"


# esc() strips raw C0 control bytes: escaping &<>"' alone would pass a
# literal NUL (say from GET /graph?t=%00) straight into the served
# document. Not an XSS (the HTML5 tokenizer replaces a document NUL with
# U+FFFD), but an invalid document esc() should never produce. \n and \t
# are legitimate content and survive; every other C0 control (0x00-0x08,
# 0x0B-0x1F) is stripped.
def test_esc_strips_c0_controls_except_tab_and_newline():
    assert reg.esc("a\x00b") == "ab"
    assert reg.esc("a\x1fb\x07c") == "abc"
    assert reg.esc("line1\nline2\ttabbed") == "line1\nline2\ttabbed"
    assert "\x00" not in reg.esc("\x00" * 5 + "<script>")


# ---------------------------------------------------------------------------
# EDGE_KINDS registry shape
# ---------------------------------------------------------------------------

# The twenty-four EDGE_KINDS keys. Three of them (include/reexport,
# include/dynamic-import, include/member-resolved) have their own coverage
# in tests/test_map_w1_reexport_member_resolved.py (sentences, kind_key,
# lane exclusion); route/mount's byte-exact golden lives in
# tests/test_map_w3_promotion.py, and the five net/fetch-route,
# ui/component-use, ui/component-use-matched, event/emit and event/listen
# goldens in tests/test_map_matched.py. include/import.java's golden lives
# in this file, beside the fourteen in-file ones (see
# _JAVA_W1_GOLDEN_IN_THIS_FILE below).
_ALL_KEYS = {
    "include/static", "include/import.py", "include/import.js", "include/require",
    "include/dynamic", "include/reexport", "include/dynamic-import",
    "include/member-resolved", "reference/script", "calls", "table/read",
    "table/write", "table/ddl", "table/unknown", "unresolved", "self", "unknown",
    "route/mount",
    "net/fetch-route", "ui/component-use", "ui/component-use-matched",
    "event/emit", "event/listen",
    "include/import.java",
}


def test_every_registry_entry_carries_the_full_field_set():
    required = {"key", "plane", "color", "rank", "weight", "outbound_template",
                "inbound_template", "epistemic", "measured"}
    for key, e in reg.EDGE_KINDS.items():
        assert required <= set(e.keys()), key


def test_registry_ranks_are_one_through_twentyfour_and_unique():
    ranks = sorted(e["rank"] for e in reg.EDGE_KINDS.values())
    assert ranks == list(range(1, 25))


def test_registry_colors_are_hex_and_weights_are_positive():
    import re
    for e in reg.EDGE_KINDS.values():
        assert re.match(r"^#[0-9a-f]{6}$", e["color"])
        assert isinstance(e["weight"], float) and e["weight"] > 0


def test_registry_key_set_is_exactly_the_twenty_four():
    assert set(reg.EDGE_KINDS) == _ALL_KEYS
    assert "unknown" in reg.EDGE_KINDS


def test_no_edge_kind_carries_a_retired_gold_hex():
    # guards the PALETTE directly, not one render seeded with one edge: a
    # palette guard holds even when no seed happens to draw a given plane.
    banned = {"#c8a951", "#f5b301", "#826820", "#9c5f06", "#ffd34d", "#a16207", "#fbbf24"}
    for e in reg.EDGE_KINDS.values():
        assert e["color"].lower() not in banned, e


# ---------------------------------------------------------------------------
# Golden sentences -- byte exact: the fourteen keys of
# _FOURTEEN_GOLDENS_IN_THIS_FILE and include/import.java. The other nine
# keys' goldens live in the files named above _W1_GOLDENS_ELSEWHERE,
# _W3_GOLDENS_ELSEWHERE and _W4_GOLDENS_ELSEWHERE below.
# ---------------------------------------------------------------------------

def test_sentence_include_static_is_byte_exact():
    assert reg.sentence("include/static", A="a", B="b") == (
        "a pulls in b verbatim at include time — a static include, "
        "whose target never varies at runtime.")


def test_sentence_include_import_py_is_byte_exact():
    assert reg.sentence("include/import.py", A="a", B="b") == (
        "a imports b — a Python import resolved to a file this scan read.")


def test_sentence_include_import_js_is_byte_exact():
    assert reg.sentence("include/import.js", A="a", B="b") == (
        "a imports b — a JavaScript/TypeScript import resolved to a file "
        "this scan read.")


# include/import.java's byte-exact golden (its key set is
# _JAVA_W1_GOLDEN_IN_THIS_FILE below).
def test_sentence_include_import_java_is_byte_exact():
    assert reg.sentence("include/import.java", A="a", B="b") == (
        "a imports b — a Java import resolved to a file this scan read.")


def test_sentence_include_require_is_byte_exact():
    assert reg.sentence("include/require", A="a", B="b") == (
        "a requires b — a CommonJS require() resolved to a file this scan read.")


def test_sentence_include_dynamic_is_byte_exact():
    assert reg.sentence("include/dynamic", A="a", B="b") == (
        "a includes b by a path built at runtime — the target was still "
        "recoverable, but the path itself was not literal.")


def test_sentence_reference_script_is_byte_exact():
    assert reg.sentence("reference/script", A="a", B="b") == (
        "a loads b as a script tag — a browser-side reference, not a "
        "server-side include.")


def test_sentence_calls_is_byte_exact():
    """Revert the calls template to "a static name match" and this
    byte-exact golden fails: the Java exact-evidence call tiers bind a
    site through the caller's own imports and package, which a bare
    "match" does not truthfully cover, so the plane's one shared
    sentence says "a static name binding"."""
    assert reg.sentence("calls", A="a", B="b", n=3) == (
        "a calls b at 3 sites — a static name binding, not a traced call.")


def test_call_blind_anchor_couples_the_registry_to_the_engine_sentence():
    """CALL_BLIND_MATCH is a raw substring anchor: graph.py and
    unitpage.py locate the engine's call-graph blind sentence with it
    (lib._find_blind), so the two sides must move together or the
    call-blind note silently vanishes from every page while every
    byte-exact string pin stays green. Asserted through the LIVE
    objects, never a duplicated literal: change the registry anchor
    alone, or reword the sentence's anchored opening alone, and the
    startswith reds. The literal below pins the anchor's own value so
    a coordinated rewording of both sides is a deliberate act with a
    red to answer, never a drive-by."""
    from ambitgraph import edges
    assert edges.CALL_GRAPH_BLIND_SENTENCE.startswith(reg.CALL_BLIND_MATCH)
    assert reg.CALL_BLIND_MATCH == (
        "call sites are read for the JSP/Java namespace")


def test_epistemic_calls_names_the_fallback_and_the_java_exact_evidence_tiers():
    """Byte-exact golden for EDGE_KINDS["calls"]["epistemic"]. Revert it
    to the "unique-name static match over the JSP/Java namespace only"
    wording and this fails: that wording claims a name defined in two
    places is always dropped, which the Java constructor /
    static-receiver / static-import tiers falsify. The phrase
    "unique-name static match" itself must survive any rewording --
    it is the fallback tier's own name, and the comment above this
    string in the registry keeps it by that exact phrase."""
    epi = reg.EDGE_KINDS["calls"]["epistemic"]
    assert epi == (
        "every lane ends in the same unique-name static match — a name "
        "defined in two places is dropped rather than guessed; a Java "
        "site may first bind proven on exact evidence: a constructor "
        "resolved through the caller's own imports and package, a static "
        "receiver resolved there whose method the target file declares, "
        "or a static import whose target declares the member.")
    assert "unique-name static match" in epi


def test_sentence_table_read_is_byte_exact():
    assert reg.sentence("table/read", A="a", t="widgets") == "a reads the widgets table."


def test_sentence_table_write_is_byte_exact():
    assert reg.sentence("table/write", A="a", t="widgets") == "a writes the widgets table."


def test_sentence_table_ddl_is_byte_exact():
    assert reg.sentence("table/ddl", A="a", t="widgets") == (
        "a declares the widgets table's schema — a DDL owner.")


def test_sentence_table_unknown_is_byte_exact():
    assert reg.sentence("table/unknown", A="a", n=3) == (
        "a touches SQL built as a string at line 3 — which table it "
        "reaches is not statically known.")


def test_sentence_unresolved_is_byte_exact():
    assert reg.sentence("unresolved", A="a", raw="requests") == (
        "a names a target this scan never read: 'requests' — held out of "
        "the map, never invented as a node.")


# two machine-token sentences that are not EDGE_KINDS entries (the same
# standalone-template shape as cross_root_import_held_sentence above them
# in registry.py), so each gets its own byte-exact golden here;
# test_the_twenty_four_goldens_cover_every_registry_key below walks
# EDGE_KINDS keys only.
def test_wildcard_import_sentence_is_byte_exact():
    """The verb is "names", as in every other quarantine-side sentence in
    registry.py (a resolved, DRAWN edge is the only place "imports"
    belongs). REVERT-RED: restore the "imports" verb and this byte-exact
    comparison fails."""
    assert reg.wildcard_import_sentence(A="a", raw="com.foo.*") == (
        "a names com.foo.* — a wildcard import names a package, not a "
        "single file: no one target is guessed for it.")


def test_importer_root_underivable_sentence_is_byte_exact():
    assert reg.importer_root_underivable_sentence(A="a", raw="com.foo.Bar") == (
        "a names com.foo.Bar — this file's own package root could not be "
        "derived, so its imports are never tested against another file's "
        "root; held out of the map, never guessed.")


def test_sentence_self_reference_is_byte_exact():
    assert reg.sentence("self", A="a") == (
        "a refers to itself — a self-edge, quarantined rather than drawn as a loop.")


def test_sentence_unknown_kind_fallback_is_byte_exact():
    assert reg.sentence("unknown", A="a", B="b", kind="weird") == (
        "a touches b in a way this scan's registry does not name (weird) "
        "— shown honestly rather than guessed.")


# UNIT_STORY is not one language-naming
# template -- reg.unit_story() composes several clauses, each omitted at
# zero, and never names "JSP"/"Java"/"Python and JS".
# The wording states only what was READ ("the scan read N functions"),
# never what the file HOLDS -- the same posture the zero case already
# takes. The lead (subject: the file) and the first segment (subject:
# the scan) are two independent clauses, joined with "; " the same way
# every later segment is, whether or not the scan found anything to hold.
# REVERT-RED: restore UNIT_STORY_HOLDS = "holds {parts}" in registry.py,
# or a ": " lead separator, and this literal-string pin fails.
def test_unit_story_omits_every_zero_clause():
    got = reg.unit_story("app/main.py", "py", 9, 3, 0, 0, 2)
    assert got == ("app/main.py — py, 9 lines; the scan read 3 functions; "
                    "2 files point at it.")
    got2 = reg.unit_story("empty.py", "py", 1, 0, 0, 0, 0)
    assert got2 == ("empty.py — py, 1 line; the scan could name no "
                     "functions or classes in it.")


def test_unit_story_has_no_language_specific_literal():
    for name in ("JSP", "Java", "Python and JS"):
        assert name not in reg.UNIT_STORY_LEAD
        assert name not in reg.UNIT_STORY_HOLDS
        assert name not in reg.UNIT_STORY_NO_SYMS
        assert name not in reg.UNIT_STORY_DAMAGED


# UNIT_STORY_NO_SYMS fires iff len(u.symbols) == 0, never merely
# f + c == 0: a unit whose only symbols are a table/index/trigger/
# sql_function (or a TS interface/type/const) must not claim "the scan
# could name no functions or classes in it" while its page lists those
# very symbols.
def test_unit_story_other_clause_fires_when_only_non_fn_class_symbols_exist():
    got = reg.unit_story("supabase/migrations/x.sql", "sql", 173, 0, 0, 3, 0, other=9)
    assert reg.UNIT_STORY_NO_SYMS not in got
    assert "the scan read 9 other named symbols" in got
    assert "touches 3 tables" in got


def test_unit_story_no_syms_still_fires_at_true_zero_symbols():
    got = reg.unit_story("empty.py", "py", 1, 0, 0, 0, 0, other=0)
    assert reg.UNIT_STORY_NO_SYMS in got


# The read-scoped verb applies to every clause in the holds list, not
# just the function count.
# REVERT-RED: restore UNIT_STORY_HOLDS = "holds {parts}" and this fails.
def test_unit_story_combines_functions_classes_and_other_in_one_holds_clause():
    got = reg.unit_story("mixed.py", "py", 40, 2, 1, 0, 0, other=3)
    assert "the scan read 2 functions and 1 class and 3 other named symbols" in got


# THE "(es)" MARKER: inflect_counts resolves "(es)" markers as well as
# "(s)" (singular drops the marker, plural appends "es"), and "class" is in
# the resolver's noun vocabulary, so UNIT_STORY_CLASSES's "{n} class(es)"
# never reaches a page unresolved. Pinned through the SAME rendered surface
# unit_story() feeds, not the bare constant, since the constant's own text
# is meant to carry the marker -- only inflect_counts resolving it is the
# claim. REVERT-RED: take "(es)" or "class" back out of inflect_counts in
# registry.py and "class(es)" ships raw in both renders below.
def test_unit_story_class_count_resolves_through_the_es_marker():
    singular = reg.unit_story("one.py", "py", 5, 0, 1, 0, 0)
    assert "the scan read 1 class" in reg.inflect_counts(singular)
    assert "class(es)" not in reg.inflect_counts(singular)
    plural = reg.unit_story("two.py", "py", 5, 0, 2, 0, 0)
    assert "the scan read 2 classes" in reg.inflect_counts(plural)
    assert "class(es)" not in reg.inflect_counts(plural)


def test_gate_sentence_names_the_four_reserved_labels_and_quotes_anything_else():
    for label, sentence in (
            ("internal", reg.GATE_INTERNAL), ("container-role", reg.GATE_CONTAINER_ROLE),
            ("unverified", reg.GATE_UNVERIFIED), ("no-grammar", reg.GATE_NO_GRAMMAR)):
        assert reg.gate_sentence(label) == sentence
    other = reg.gate_sentence("public")
    assert "<code>public</code>" in other
    hostile = reg.gate_sentence("<script>")
    assert "<script>" not in hostile
    assert "&lt;script&gt;" in hostile


def test_staleness_template_is_byte_exact():
    assert reg.STALENESS == "code read {age} ago — the map rebuilds when your files change."


# The fourteen keys below are hard-coded on purpose. A set derived from the
# registry (`tested = _ALL_KEYS; assert tested == set(reg.EDGE_KINDS)`)
# would only repeat the assertion
# test_registry_key_set_is_exactly_the_twenty_four already makes above and
# lose the "every key has a byte-exact golden"
# LINKAGE this test's own name promises: a future row added to both
# registry.py's EDGE_KINDS and that set would pass both tests with zero
# sentence coverage. Hard-coded, the list matches fourteen of the
# test_sentence_..._is_byte_exact functions ABOVE this one in this file
# (the fifteenth, include/import.java's, has its own set below), one
# golden each -- a key present here that gains no
# byte-exact test above would now be silently WRONG only if someone also
# forgot to keep this list honest, which is exactly the property a
# hard-coded list (never a derived one) is for.
_FOURTEEN_GOLDENS_IN_THIS_FILE = {
    "include/static", "include/import.py", "include/import.js", "include/require",
    "include/dynamic", "reference/script", "calls", "table/read", "table/write",
    "table/ddl", "table/unknown", "unresolved", "self", "unknown",
}
# three rows whose byte-exact goldens live in
# tests/test_map_w1_reexport_member_resolved.py:
# test_sentence_include_reexport_is_byte_exact,
# test_sentence_include_dynamic_import_is_byte_exact,
# test_sentence_include_member_resolved_names_its_via_chain_qualifier.
_W1_GOLDENS_ELSEWHERE = {
    "include/reexport", "include/dynamic-import", "include/member-resolved",
}
# route/mount, golden in
# tests/test_map_w3_promotion.py:
# test_sentence_route_mount_is_byte_exact.
_W3_GOLDENS_ELSEWHERE = {"route/mount"}
# five rows, golden in
# tests/test_map_matched.py: test_sentence_net_fetch_route_is_byte_exact,
# test_sentence_ui_component_use_is_byte_exact,
# test_sentence_ui_component_use_matched_is_byte_exact,
# test_sentence_event_emit_is_byte_exact, test_sentence_event_listen_is_byte_exact.
_W4_GOLDENS_ELSEWHERE = {
    "net/fetch-route", "ui/component-use", "ui/component-use-matched",
    "event/emit", "event/listen",
}
# include/import.java, golden in this file:
# test_sentence_include_import_java_is_byte_exact.
_JAVA_W1_GOLDEN_IN_THIS_FILE = {"include/import.java"}


def test_the_twenty_four_goldens_cover_every_registry_key():
    tested = (_FOURTEEN_GOLDENS_IN_THIS_FILE | _W1_GOLDENS_ELSEWHERE
             | _W3_GOLDENS_ELSEWHERE | _W4_GOLDENS_ELSEWHERE
             | _JAVA_W1_GOLDEN_IN_THIS_FILE)
    assert len(_FOURTEEN_GOLDENS_IN_THIS_FILE) == 14
    assert len(_W1_GOLDENS_ELSEWHERE) == 3
    assert len(_W3_GOLDENS_ELSEWHERE) == 1
    assert len(_W4_GOLDENS_ELSEWHERE) == 5
    assert len(_JAVA_W1_GOLDEN_IN_THIS_FILE) == 1
    assert tested == set(reg.EDGE_KINDS)


def test_inbound_and_outbound_templates_are_identical_in_k2():
    for e in reg.EDGE_KINDS.values():
        assert e["inbound_template"] == e["outbound_template"]


# ---------------------------------------------------------------------------
# sentence() robustness
# ---------------------------------------------------------------------------

def test_sentence_escapes_every_slot_value():
    out = reg.sentence("unresolved", A="<b>", raw="'\"><script>")
    for bad in ("<b>", "'\"><script>"):
        assert bad not in out
    assert "<script>" not in out


def test_sentence_leaves_no_unfilled_slot_token():
    out = reg.sentence("calls", A="a")
    assert "{" not in out
    assert "(unknown)" in out


def test_sentence_survives_braces_inside_hostile_data():
    out = reg.sentence("unresolved", A="{A}", raw="{}")
    assert "\x00" not in out
    assert out  # renders something, never raises


def test_sentence_unknown_key_falls_back_and_never_raises():
    out = reg.sentence("no/such/kind", A="a", B="b")
    assert out == reg.EDGE_KINDS["unknown"]["outbound_template"].replace(
        "{A}", "a").replace("{B}", "b").replace("{kind}", "(unknown)")


def test_entry_unknown_key_returns_the_fallback_entry():
    assert reg.entry(None) == reg.EDGE_KINDS["unknown"]
    assert reg.entry("zzz") == reg.EDGE_KINDS["unknown"]


# ---------------------------------------------------------------------------
# kind_key
# ---------------------------------------------------------------------------

def test_kind_key_maps_import_by_source_language_not_by_kind():
    assert reg.kind_key("include", "import", "py") == "include/import.py"
    assert reg.kind_key("include", "import", "js") == "include/import.js"
    assert reg.kind_key("include", "import", "ts") == "include/import.js"
    # the third src_lang bucket (java), the same shape as the py/js
    # assertions above.
    assert reg.kind_key("include", "import", "java") == "include/import.java"


def test_kind_key_import_with_unknown_language_falls_back():
    # "jsp" is an unrecognised import src_lang -- it is not a member of
    # PY_LANGS, JS_LANGS or JAVA_LANGS -- so kind_key falls back to
    # "unknown".
    assert reg.kind_key("include", "import", "jsp") == "unknown"


def test_kind_key_maps_every_plane_and_op():
    assert reg.kind_key("include", "static") == "include/static"
    assert reg.kind_key("include", "require") == "include/require"
    assert reg.kind_key("include", "dynamic") == "include/dynamic"
    assert reg.kind_key("reference", "script") == "reference/script"
    assert reg.kind_key("call") == "calls"
    assert reg.kind_key("table", "read") == "table/read"
    assert reg.kind_key("table", "write") == "table/write"
    assert reg.kind_key("table", "ddl") == "table/ddl"
    assert reg.kind_key("table", "unknown") == "table/unknown"
    assert reg.kind_key("quarantine-unresolved") == "unresolved"
    assert reg.kind_key("quarantine-self") == "self"


def test_kind_key_never_raises_on_garbage():
    assert reg.kind_key(None, 7, object()) == "unknown"
    assert reg.kind_key(object()) == "unknown"


# ---------------------------------------------------------------------------
# count_phrase
# ---------------------------------------------------------------------------

def test_count_phrase_returns_empty_when_nothing_is_cut():
    assert reg.count_phrase(9, 9, "units") == ""
    assert reg.count_phrase(9, 3, "units") == ""


def test_count_phrase_never_prints_a_zero_count():
    for shown in range(0, 31):
        for total in range(0, 31):
            out = reg.count_phrase(shown, total, "units")
            if out:
                hidden = total - shown
                assert hidden > 0
                assert "{0} not shown".format(hidden) in out


def test_count_phrase_wording_is_byte_exact():
    assert reg.count_phrase(24, 31, "units") == "showing 24 of 31 units — 7 not shown here"


def test_count_phrase_rejects_non_integer_input():
    assert reg.count_phrase(None, "x", "units") == ""
    assert reg.count_phrase(1.5, 3, "units") == ""
    assert reg.count_phrase(True, 3, "units") == ""


# ---------------------------------------------------------------------------
# age_phrase
# ---------------------------------------------------------------------------

def test_age_phrase_minutes_hours_days_with_injected_now():
    state, s = reg.age_phrase("2026-08-24T00:00:00Z", "2026-08-24T00:00:30Z")
    assert state == "ok" and "less than a minute" in s
    state, s = reg.age_phrase("2026-08-24T00:00:00Z", "2026-08-24T00:45:00Z")
    assert state == "ok" and "45 minutes" in s
    state, s = reg.age_phrase("2026-08-24T00:00:00Z", "2026-08-24T03:00:00Z")
    assert state == "ok" and "3 hours" in s
    state, s = reg.age_phrase("2026-08-24T00:00:00Z", "2026-09-02T00:00:00Z")
    assert state == "ok" and "9 days" in s


def test_age_phrase_unknown_timestamp_is_honest():
    assert reg.age_phrase("", "2026-08-24T00:00:00Z") == ("unknown", reg.STALENESS_UNKNOWN)
    assert reg.age_phrase("not-a-timestamp", "2026-08-24T00:00:00Z") == ("unknown", reg.STALENESS_UNKNOWN)
    assert reg.age_phrase(None, "2026-08-24T00:00:00Z") == ("unknown", reg.STALENESS_UNKNOWN)


def test_age_phrase_future_timestamp_is_honest():
    state, s = reg.age_phrase("2026-08-24T12:00:00Z", "2026-08-24T00:00:00Z")
    assert (state, s) == ("future", reg.STALENESS_FUTURE)


def test_age_phrase_accepts_the_real_artifact_timestamp(symbols_artifact):
    gen = symbols_artifact["generated_at"]
    state, s = reg.age_phrase(gen, "2099-01-01T00:00:00Z")
    assert state == "ok"


def test_age_phrase_reads_no_clock():
    src = (ROOT / "ambit_map" / "registry.py").read_text(encoding="utf-8")
    for bad in ("now(", "utcnow", "time.time", "date.today"):
        assert bad not in src


test_registry_reads_no_clock = test_age_phrase_reads_no_clock


# ---------------------------------------------------------------------------
# href helpers
# ---------------------------------------------------------------------------

def test_href_unit_percent_encodes_and_escapes():
    href = reg.href_unit("a b/c&d.py")
    assert "&" not in href.replace("&amp;", "")
    for bad in ("<", ">", '"'):
        assert bad not in href
    assert "%20" in href or "+" in href


def test_href_unit_is_the_node_page():
    assert reg.href_unit("x") == "/unit?u=x"
    import inspect
    assert "lens" not in inspect.signature(reg.href_unit).parameters


def test_href_table_is_the_node_page():
    assert reg.href_table("x") == "/table?t=x"
    import inspect
    assert "lens" not in inspect.signature(reg.href_table).parameters


def test_href_seed_unit_and_table_are_absolute_query_first_hash_free():
    assert reg.href_seed_unit("x") == "/graph?u=x"
    assert reg.href_seed_table("x") == "/graph?t=x"
    assert "#" not in reg.href_seed_unit("x")
    assert "#" not in reg.href_seed_table("x")


def test_href_unit_all_and_table_all_carry_all_one():
    assert reg.href_unit_all("x") == "/unit?u=x&amp;all=1"
    got = reg.href_table_all("x")
    assert got.startswith("/table?t=x&amp;all=1")
    assert "tables=x" in got


def test_href_family_all_starts_with_href_family():
    from ambitgraph import families as fam
    got = reg.href_family_all("routes", "src")
    assert got.startswith(fam.href_family("routes"))
    assert "board=src" in got


# href_family_widen -- the board-routes / board-supabase panels' own widen
# link, riding the (uncap_target, key) pair.
def test_href_family_widen_rides_the_routes_or_supabase_uncap_pair():
    from ambitgraph import families as fam
    got_routes = reg.href_family_widen("routes", "routes")
    assert got_routes.startswith(fam.href_family("routes"))
    assert got_routes == "/library?f=routes&amp;all=1&amp;routes=routes"
    got_sb = reg.href_family_widen("tables", "supabase")
    assert got_sb == "/library?f=tables&amp;all=1&amp;supabase=tables"


def test_href_family_widen_round_trips_through_serve_route():
    # "/library" is a retired address: the server's request handler refuses
    # it before parsing (serve.py's _RETIRED_ROUTES). The query-decoding
    # this test pins lives in srv.route() itself and runs the same way for
    # every address in srv._ROUTES -- "/health", an address the server
    # still answers, is used here purely as that live vehicle, never read
    # for its own meaning.
    from ambit_map import serve as srv
    from urllib.parse import urlencode
    r = srv.route("/health", urlencode({"f": "routes", "all": "1", "routes": "routes"}))
    assert reg.uncap_pair("routes", "routes") in r["uncap"]
    r2 = srv.route("/health", urlencode({"f": "tables", "all": "1", "supabase": "tables"}))
    assert reg.uncap_pair("supabase", "tables") in r2["uncap"]


def test_href_editor_is_a_vscode_uri_with_forward_slashes_and_a_line():
    href = reg.href_editor("C:\\repo\\root", "app/main.py", 42)
    assert href.startswith("vscode://file/")
    assert "\\" not in href
    assert href.endswith(":42") or href.endswith("%3A42")
    href2 = reg.href_editor("C:\\repo\\root", "a b.py")  # default line
    assert href2.endswith(":1")
    href3 = reg.href_editor("C:\\repo root", "a&b.py", None)
    assert href3.endswith(":1")
    href4 = reg.href_editor("/repo/root", "a.py", -5)
    assert href4.endswith(":1")


# ===========================================================================
# the "(s)" plural idiom cannot survive title_case (a
# "(" ends a word, so the "s" inside it gets capitalised -- "Unit(S)" on
# every family-board group header). Singular/plural pairs + pickers.
# ===========================================================================


def test_fam_group_label_picks_singular_at_exactly_one():
    assert reg.fam_group_label("src/app", 1) == "src/app — 1 file"
    assert reg.fam_group_label("src/app", 12) == "src/app — 12 files"
    assert "(" not in reg.fam_group_label("x", 1)
    assert "(" not in reg.fam_group_label("x", 2)


def test_fam_dir_tag_units_and_fns_pick_singular_at_exactly_one():
    assert reg.fam_dir_tag_units(1) == "1 file"
    assert reg.fam_dir_tag_units(2) == "2 files"
    assert reg.fam_dir_tag_fns(1) == "1 function"
    assert reg.fam_dir_tag_fns(2) == "2 functions"


def test_tbl_readers_and_writers_label_pick_singular_at_exactly_one():
    assert reg.tbl_readers_label(1) == "Readers — 1 file"
    assert reg.tbl_readers_label(2) == "Readers — 2 files"
    assert reg.tbl_writers_label(1) == "Writers — 1 file"
    assert reg.tbl_writers_label(2) == "Writers — 2 files"


def test_no_rendered_label_helper_can_produce_the_paren_s_idiom():
    # the defect class itself: none of these helpers may ever emit the
    # "(s)" shape that breaks under objects.title_case.
    import re
    for n in (1, 2, 61):
        assert not re.search(r"\(s\)|\(S\)", reg.fam_group_label("d", n))
        assert not re.search(r"\(s\)|\(S\)", reg.fam_dir_tag_units(n))
        assert not re.search(r"\(s\)|\(S\)", reg.fam_dir_tag_fns(n))
        assert not re.search(r"\(s\)|\(S\)", reg.tbl_readers_label(n))
        assert not re.search(r"\(s\)|\(S\)", reg.tbl_writers_label(n))


def test_graph_placeholder_is_gone_and_no_module_emits_a_graph_hash_query():
    ambit_map_dir = ROOT / "ambit_map"
    for path in sorted(ambit_map_dir.rglob("*.py")):
        src = path.read_text(encoding="utf-8")
        assert "GRAPH_PLACEHOLDER" not in src, path
        assert "#/graph?" not in src, path


def test_uncap_pair_is_the_pair_href_widen_produces():
    from urllib.parse import quote
    for target, key in (("board", "py:app"), ("u", "web/page.jsp"), ("tables", ""),
                         ("q", "main"), ("ambiguous", ""), ("bounds", ""), ("phantom", "")):
        href = reg.href_widen(target, key)
        pair = reg.uncap_pair(target, key)
        # the pair is exactly (target, key-or-"1") -- what a browser sends
        # for ?all=1&<target>=<key or 1>
        expected_value = key if key else "1"
        assert pair == (target, expected_value)
        assert "{0}={1}".format(target, quote(str(expected_value), safe="")) in href.replace("&amp;", "&")


def test_href_table_percent_encodes_and_escapes():
    href = reg.href_table('we"ird<t>')
    for bad in ("<", ">", '"'):
        assert bad not in href


def test_href_widen_carries_the_all_param_and_the_hash_route():
    assert reg.href_widen("board", "py:app") == "?all=1&amp;board=py%3Aapp#/library"


def test_href_widen_search_lens_targets_the_search_route():
    assert reg.href_widen("q", "main", lens="search").endswith("#/search")


def test_the_new_serve_strings_carry_no_omission_wording_and_no_clock():
    src = (ROOT / "ambit_map" / "registry.py").read_text(encoding="utf-8")
    new_constants = ("GREETING", "NOT_FOUND_LEAD",
                      "TOO_LONG_LEAD", "HOST_REFUSED", "METHOD_REFUSED",
                      "SERVE_FAULT", "SERVE_BANNER", "BIND_REFUSED", "ONCE_WROTE",
                      "SCAN_FAILED", "OUT_INSIDE_REPO")
    for name in new_constants:
        value = getattr(reg, name)
        assert "not shown" not in value
        for bad in ("now(", "utcnow", "time.time", "date.today"):
            assert bad not in value


def test_measured_helper_names_instrument_or_says_it_is_absent():
    assert reg.measured({"name": "ambitgraph.symbols", "version": "0.1.0"}) == (
        "measured by ambitgraph.symbols v0.1.0")
    assert reg.measured(None) == reg.MEASURED_ABSENT
    assert reg.measured({}) == reg.MEASURED_ABSENT


# ---------------------------------------------------------------------------
# wall
# ---------------------------------------------------------------------------

def test_registry_imports_only_stdlib():
    # registry.py stays stdlib-only, with no I/O and no clock: each module it
    # imports must be in allowed_modules (hashlib, for instance, serves
    # export_slug's sha1 suffix, and collections the StaticCtx namedtuple).
    src = (ROOT / "ambit_map" / "registry.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    allowed_modules = {"urllib.parse", "urllib", "datetime", "contextvars",
                        "hashlib", "re", "collections"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name in allowed_modules, alias.name
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                # a relative (same-package) import is POLICED against a
                # named sibling allowlist, never merely skipped: registry.py
                # itself has one same-package import
                # (`from . import langmirror as langm` -- registry.py's
                # own module docstring explains why: langmirror is pure and
                # dependency-free, so aliasing it here does not reintroduce
                # the cycle risk this stdlib-only posture otherwise polices).
                # Only that one, named sibling is let through; any other
                # relative import still fails this guard the same as an
                # unlisted stdlib one would.
                for alias in node.names:
                    assert alias.name in {"langmirror"}, alias.name
                continue
            assert node.module in allowed_modules, node.module
        assert not isinstance(node, ast.Call) or not (
            isinstance(node.func, ast.Name) and node.func.id in ("__import__", "eval", "exec"))


# ---------------------------------------------------------------------------
# _fill raw slots, supabase sentence html subject, constants
# ---------------------------------------------------------------------------


def test_fill_renders_a_raw_slot_verbatim_and_still_escapes_every_other_slot():
    out = reg._fill("{A} says {B}", ("A", "B"), {"A": "<b>html</b>", "B": "<i>bad</i>"},
                     raw_names=("A",))
    assert "<b>html</b>" in out
    assert "&lt;i&gt;bad&lt;/i&gt;" in out


def test_fill_falls_back_to_escaping_when_a_raw_slot_value_is_not_a_string():
    out = reg._fill("{A}", ("A",), {"A": 7}, raw_names=("A",))
    assert out == "7"


def test_every_existing_fill_caller_is_byte_identical_without_raw_names():
    assert reg.sentence("unresolved", A="a", raw="requests") == (
        "a names a target this scan never read: 'requests' — held out of "
        "the map, never invented as a node.")
    assert reg.route_sentence("decorator", A="a", method="GET", path="/x", via="app.route", n=1) == (
        "a serves GET /x — declared by the app.route decorator at line 1.")


def test_supabase_sentences_accept_an_html_subject_and_are_otherwise_byte_identical():
    plain = reg.supabase_table_sentence("a.js", "widgets", "read", True)
    html_ver = reg.supabase_table_sentence("a.js", "widgets", "read", True,
                                            uid_html='<a href="x">a.js</a>')
    assert plain == html_ver.replace('<a href="x">a.js</a>', "a.js")
    assert '<a href="x">a.js</a>' in html_ver

    plain_rpc = reg.supabase_rpc_sentence("a.js", "fn", True)
    html_rpc = reg.supabase_rpc_sentence("a.js", "fn", True, uid_html='<a href="x">a.js</a>')
    assert plain_rpc == html_rpc.replace('<a href="x">a.js</a>', "a.js")

    plain_bucket = reg.supabase_bucket_sentence("a.js", "bucket1")
    html_bucket = reg.supabase_bucket_sentence("a.js", "bucket1", uid_html='<a href="x">a.js</a>')
    assert plain_bucket == html_bucket.replace('<a href="x">a.js</a>', "a.js")


def test_the_new_k8_constants_carry_no_omission_wording_and_no_clock():
    names = ("CENSUS_MORE", "DIALECT_MANIFEST_CAP_NOTE", "EXPRESS_BLIND_LOCAL")
    for name in names:
        value = getattr(reg, name)
        assert "not shown" not in value
        for bad in ("now(", "utcnow", "time.time", "date.today"):
            assert bad not in value


# ---------------------------------------------------------------------------
# route_sentence(uid_html=) + the size-envelope constants
# ---------------------------------------------------------------------------

def test_route_sentence_accepts_an_html_subject_and_is_otherwise_byte_identical():
    plain = reg.route_sentence("decorator", A="a.py", method="GET", path="/x", via="app.route", n=1)
    html_ver = reg.route_sentence("decorator", uid_html='<a href="x">a.py</a>',
                                   method="GET", path="/x", via="app.route", n=1)
    assert plain == html_ver.replace('<a href="x">a.py</a>', "a.py")
    assert '<a href="x">a.py</a>' in html_ver


def test_route_sentence_without_uid_html_is_byte_identical_to_before():
    assert reg.route_sentence("decorator", A="a", method="GET", path="/x", via="app.route", n=1) == (
        "a serves GET /x — declared by the app.route decorator at line 1.")
    assert reg.route_sentence("file", A="a", method="PAGE", path="/x", via="file", n=1) == (
        "a IS the route /x — this framework routes by file location, so the path is the file's address.")


def test_route_sentence_html_subject_survives_braces_in_hostile_slot_data():
    hostile_html = '<a href="x">{A}{method}</a>'
    out = reg.route_sentence("decorator", uid_html=hostile_html, method="GET", path="/x",
                              via="app.route", n=1)
    assert hostile_html in out
    assert out.count(hostile_html) == 1


def test_the_four_k9_envelope_constants_are_authorized_byte_for_byte():
    assert reg.ENVELOPE_WARNING == (
        "{n} file(s) — above the ~{env} this map is timed for; expect about "
        "{est}s at the measured rate (run with --patience for a larger "
        "budget).")
    assert reg.ENVELOPE_CLAUSE == "{n} file(s) — above the ~{env} this map is timed for"
    assert reg.SIZE_ENVELOPE_BOUND == (
        "size envelope — this repository has {n} file(s); the map is timed "
        "for about {env}: it took {t}s.")
    # SCAN_TIMED_OUT's middle clause is a {clause} slot, filled by one of
    # the two clauses below depending on whether the run's repository is
    # above the envelope.
    assert reg.SCAN_TIMED_OUT == (
        "AmbitGraph stopped after {t}s — {clause} scope the scan with --config "
        "(include_globs / exclude_dirs){tail}")
    assert reg.SCAN_TIMED_OUT_SIZE_CLAUSE == (
        "this repository has {n} file(s) and the map is timed for about "
        "{env} of them;")
    assert reg.SCAN_TIMED_OUT_PLAIN_CLAUSE == "this repository has {n} file(s);"
    assert reg.SCAN_TIMED_OUT_TAIL_RETRY == (
        ", or give it a larger time budget if this entry point offers "
        "one, to let it finish.")
    assert reg.SCAN_TIMED_OUT_TAIL_AT_MAX == (
        " — this run already spent the largest time budget this map "
        "offers; scoping is the only way left to let it finish.")


def test_neither_scan_timed_out_tail_names_a_specific_flag():
    # neither tail names a specific flag: "run again with --patience" is
    # dead advice to a caller who already passed --patience.
    assert "--patience" not in reg.SCAN_TIMED_OUT_TAIL_RETRY
    assert "--patience" not in reg.SCAN_TIMED_OUT_TAIL_AT_MAX


def test_the_k9_constants_carry_no_omission_wording_and_no_clock():
    names = ("ENVELOPE_WARNING", "ENVELOPE_CLAUSE", "SIZE_ENVELOPE_BOUND", "SCAN_TIMED_OUT",
              "SCAN_TIMED_OUT_SIZE_CLAUSE", "SCAN_TIMED_OUT_PLAIN_CLAUSE", "CENSUS_MORE")
    for name in names:
        value = getattr(reg, name)
        assert "not shown" not in value
        for bad in ("now(", "utcnow", "time.time", "date.today"):
            assert bad not in value


def test_the_census_more_marker_names_extensions_and_the_residual_file_count():
    # CENSUS_MORE carries its own leading separator (the call site does not
    # prepend CENSUS_JOIN) and names the residual FILE count `f` alongside
    # the category count `k`, so a reader is never left to subtract the four
    # named counts from the total themselves.
    assert reg.CENSUS_MORE == " · +{f} file(s) in {k} more extension(s)"
    assert reg.CENSUS_MORE.format(f=2, k=2) == " · +2 file(s) in 2 more extension(s)"
    assert "other" not in reg.CENSUS_MORE
