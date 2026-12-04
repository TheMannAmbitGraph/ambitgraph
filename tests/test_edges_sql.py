"""Tests 1-17: SQL/DDL
awareness and the table index -- the product's anti-hallucination
guarantee. No LLM, no network. A table name is claimed ONLY when a
literal CREATE TABLE / ALTER TABLE statement proves it exists somewhere
in the parsed corpus.

Blanking variant: SQL text lives inside
quoted string literals in JSP/Java/Python (`String sql = "SELECT * FROM
x";`). Full blanking (symbols.blank_for_ext) would erase that string's
content, taking the table name with it. The SQL scan uses
symbols.blank_comments_only for every language -- comments blanked,
strings preserved -- exactly as the include and reference scans do,
and for the identical reason.

Fixtures are invented (tests/fixtures/sql/), authored to exercise these
constructs, never copied from a real repository.
"""
import shutil

import pytest

from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory
from ambitgraph.pipeline import advance
from ambitgraph import edges, symbols, tables

import _samples  # tests/_samples.py

#: the sql family, its page samples under their page names
FIX = _samples.family("sql")

_UIDS = [
    "migrations/001-init.sql",
    "reads_writes.jsp",
    "self_healing.jsp",
    "duplicate_key.sql",
    "backtick.sql",
    "unvalidated.jsp",
    "string_built.py",
    "commented.sql",
    "reserved_word.sql",
    "rw_and_ddl.jsp",
    "alters_garage.jsp",
    "english_sentence.js",
]


def _by(rows, **kv):
    for r in rows:
        if all(r.get(k) == v for k, v in kv.items()):
            return r
    return None


def _all(rows, **kv):
    return [r for r in rows if all(r.get(k) == v for k, v in kv.items())]


@pytest.fixture(scope="module")
def sql_result(tmp_path_factory):
    root = tmp_path_factory.mktemp("sql_repo")
    shutil.copytree(FIX, root, dirs_exist_ok=True)
    return tables.build_tables(root, _UIDS), root


@pytest.fixture(scope="module")
def rows(sql_result):
    return sql_result[0]["tables"]


@pytest.fixture(scope="module")
def table_index(sql_result):
    return sql_result[0]["table_index"]


@pytest.fixture(scope="module")
def coverage_bits(sql_result):
    return sql_result[0]


# ===========================================================================
# The validated set (tests 1-3, 16)
# ===========================================================================

def test_01_table_created_only_in_sql_file_is_validated(rows):
    row = _by(rows, unit="reads_writes.jsp", table="garage_items", op="read")
    assert row is not None    # only validated because migrations/001-init.sql created it


def test_02_self_healing_create_inside_jsp_validates(rows):
    row = _by(rows, unit="self_healing.jsp", table="widgets", op="ddl")
    assert row is not None


def test_03_name_only_after_from_is_never_validated(rows, coverage_bits):
    assert _by(rows, table="ghost_table") is None
    assert coverage_bits["unvalidated_names"] >= 1


def test_16_reserved_word_after_from_never_treated_as_table(rows):
    assert _by(rows, table="where") is None
    assert not any(r.get("table") == "where" for r in rows)


# ===========================================================================
# A table named "for" is never admitted from an English sentence
# sitting inside a JS string literal -- CREATE/ALTER TABLE followed by an
# ordinary English word (never a real identifier, never a real SQL
# keyword either, so the FROM-scoped reserved-word guard does not catch
# it) syntactically matches the DDL verb pattern.
# Fixture: tests/fixtures/sql/english_sentence.js.
# ===========================================================================

_ENGLISH_WORDS_NEVER_A_TABLE = (
    "for", "if", "not", "exists", "to", "and", "or", "in", "is")


def test_g1_m9_english_words_after_create_or_alter_table_never_validate(rows):
    for word in _ENGLISH_WORDS_NEVER_A_TABLE:
        assert _by(rows, table=word) is None, \
            f"{word!r} was wrongly captured as a table name"
        assert not any(r.get("table") == word for r in rows)


# ===========================================================================
# Verb marking (tests 4-6)
# ===========================================================================

def test_04_select_from_marks_read_insert_into_marks_write(rows):
    read_row = _by(rows, unit="reads_writes.jsp", table="garage_items", op="read")
    write_row = _by(rows, unit="reads_writes.jsp", table="garage_items", op="write")
    assert read_row is not None
    assert write_row is not None


def test_05_on_duplicate_key_update_does_not_mark_a_write(rows):
    write_rows = _all(rows, unit="duplicate_key.sql", op="write")
    # exactly one write -- the INSERT INTO. The "UPDATE" half of "ON
    # DUPLICATE KEY UPDATE" must NOT produce a second write row.
    assert len(write_rows) == 1
    assert write_rows[0]["table"] == "garage_items"


def test_06_backticked_and_unbackticked_normalize_to_same_name(rows):
    backtick_rows = _all(rows, unit="backtick.sql", op="read")
    assert len(backtick_rows) == 2
    assert {r["table"] for r in backtick_rows} == {"garage_items"}


# ===========================================================================
# The three outcomes, and only three (tests 7-8, 11)
# ===========================================================================

def test_07_unvalidated_from_emits_no_row_and_increments_coverage(coverage_bits):
    assert coverage_bits["unvalidated_names"] == 1    # ghost_table, only


def test_08_string_built_sql_emits_unknown_with_site_no_table_key(rows):
    row = _by(rows, unit="string_built.py", op="unknown")
    assert row is not None
    assert "table" not in row
    assert isinstance(row["site"], int)


def test_11_sql_inside_a_comment_yields_nothing(rows, coverage_bits):
    assert not any("secret_table" == r.get("table") for r in rows)
    assert _by(rows, unit="commented.sql", table="secret_table") is None
    # the commented FROM never even becomes a candidate -- it must not
    # inflate unvalidated_names either (it is invisible, not "seen and
    # rejected")
    assert coverage_bits["unvalidated_names"] == 1


# ===========================================================================
# The per-unit fold helper (tests 9-10)
# ===========================================================================

def test_09_read_and_write_one_table_folds_to_rw(rows):
    rw_rows = _all(rows, unit="rw_and_ddl.jsp", table="combo_table")
    rw_rows = [r for r in rw_rows if r["op"] in ("read", "write")]
    assert len(rw_rows) == 2
    assert tables.fold_unit_table_ops(rw_rows) == "rw"


def test_10_read_and_create_folds_to_r_plus_ddl(rows):
    rows_for = _all(rows, unit="rw_and_ddl.jsp", table="combo_table")
    rows_for = [r for r in rows_for if r["op"] in ("read", "ddl")]
    assert len(rows_for) == 2
    assert tables.fold_unit_table_ops(rows_for) == "r+ddl"


# ===========================================================================
# The table index (tests 12-14, 17)
# ===========================================================================

def test_12_readers_counts_distinct_units_not_sites(table_index):
    # reads_writes.jsp reads garage_items at TWO sites (load, loadAgain);
    # backtick.sql reads it at two more sites -- readers must be 2
    # (distinct units), never 4 (total sites).
    assert table_index["garage_items"]["readers"] == 2


def test_13_ddl_owners_sorted_and_deduplicated(table_index):
    assert table_index["garage_items"]["ddl_owners"] == sorted([
        "migrations/001-init.sql", "alters_garage.jsp"])


def test_14_unknown_rows_never_enter_table_index(table_index):
    assert all(t not in ("", None) for t in table_index)
    # string_built.py's row names NO table -- it cannot appear as any
    # table's owner/reader/writer, and no table_index key is derived from it
    for entry in table_index.values():
        assert "string_built.py" not in entry["ddl_owners"]


def test_17_tables_indexed_reconciliation_refuses_a_mismatch(table_index):
    tables.reconcile_table_totals(len(table_index), table_index)   # ok, no raise
    with pytest.raises(ValueError):
        tables.reconcile_table_totals(len(table_index) + 1, table_index)


# ===========================================================================
# Zero DDL in the corpus (test 15)
# ===========================================================================

def test_15_zero_ddl_yields_empty_tables_honest_blind_sentence(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "only_reads.jsp").write_text(
        '<%!\n    public String f() {\n'
        '        String sql = "SELECT * FROM whatever_table";\n'
        '        return sql;\n    }\n%>\n',
        encoding="utf-8")
    result = tables.build_tables(root, ["only_reads.jsp"])
    assert result["tables"] == []
    assert result["table_index"] == {}
    assert (
        "no CREATE TABLE or ALTER TABLE statement was found in the "
        "parsed files, so no table name could be validated and no table "
        "reach is claimed."
    ) in result["blind"]


# ===========================================================================
# Integration: the artifact, byte-stability, awaiting-extract, add-on
# ===========================================================================

def test_edges_json_carries_real_tables_and_table_index(sql_result):
    _, root = sql_result
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    sym_artifact = symbols.build_symbols_artifact(root, inv["manifest"], cfg)
    art = edges.build_edges_artifact(root, sym_artifact, cfg)
    assert art["totals"]["tables"] == len(art["tables"])
    assert art["totals"]["tables_indexed"] == len(art["table_index"])
    assert art["totals"]["tables"] > 0
    assert art["table_index"]


def test_edges_json_byte_stable_with_real_tables(sql_result):
    _, root = sql_result
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    sym_artifact = symbols.build_symbols_artifact(root, inv["manifest"], cfg)
    import json
    a = edges.build_edges_artifact(root, sym_artifact, cfg, generated_at="PINNED")
    b = edges.build_edges_artifact(root, sym_artifact, cfg, generated_at="PINNED")
    assert json.dumps(a, indent=1) == json.dumps(b, indent=1)


def test_awaiting_extract_has_real_tables_no_llm(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "schema.sql").write_text(
        "CREATE TABLE t (id INT);\nSELECT * FROM t;\n", encoding="utf-8")
    out = tmp_path / "scan"
    cfg = ScanConfig()
    r = advance(root, cfg, out)
    assert r["status"] == "awaiting" and r["stage"] == "extract"
    import json
    art = json.loads((out / "results" / "edges.json").read_text(encoding="utf-8"))
    assert art["totals"]["tables"] >= 1
    assert art["table_index"]


# ===========================================================================
# INSERT IGNORE INTO is a write verb too: a write-verb pattern matching
# only the literal "INSERT INTO" would mint zero table facts from it.
# REPLACE INTO has its own pattern, and INSERT INTO ... ON DUPLICATE KEY
# UPDATE folds to one write (test_05 above).
# ===========================================================================

def test_p4_insert_ignore_into_mints_a_write_row(tmp_path):
    """Revert: the write-verb regex goes back to `INSERT\\s+INTO\\s+`
    with no optional IGNORE. "INSERT IGNORE INTO ghosts" then matches NO
    verb pattern at all -- not even as an unvalidated candidate, since
    _table_sites only records a site when some _VERB_PATTERNS regex
    matches first. The CREATE TABLE line does not depend on the write
    verb and still mints its own ddl row regardless (`result["tables"]` is never
    empty) -- only the ghosts WRITE row vanishes, and this assertion,
    which asks for exactly that row (`op="write"`), fails."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "seed.sql").write_text(
        "CREATE TABLE ghosts (id INT, name VARCHAR(40));\n"
        "INSERT IGNORE INTO ghosts VALUES (1, 'boo');\n",
        encoding="utf-8", newline="\n")
    result = tables.build_tables(root, ["seed.sql"])
    write_row = _by(result["tables"], unit="seed.sql", table="ghosts", op="write")
    assert write_row is not None


def test_p4_insert_forms_disclosure_present_in_blind_array(coverage_bits):
    """Revert: dropping the INSERT_FORMS_BLIND_SENTENCE.append call in
    build_tables() removes it from the returned blind list and this
    membership check fails; dropping the constant itself instead raises
    AttributeError on `tables.INSERT_FORMS_BLIND_SENTENCE` -- either
    revert shape fails this test."""
    assert tables.INSERT_FORMS_BLIND_SENTENCE in coverage_bits["blind"]


# ===========================================================================
# Distinguishes "no include grammar for this run's languages" from "the
# include grammar ran and genuinely read zero" -- a bare includes/
# references COUNT cannot tell those two apart on its own.
# ambitgraph/edges.py's totals carry include_lane_ran (bool), computed
# from the real per-file language gate (_INCLUDE_LANGS) and the asset-
# reference lane's own configured-to-run gate (asset_roots non-empty).
# ===========================================================================

def test_include_lane_ran_is_true_on_a_java_only_scan(tmp_path):
    """Java carries its own import grammar (langs.py's java LangSpec sets
    include_lane=True -- ambitgraph/edges.py's java arm of
    extract_includes_for_file), so a java-only repo's language-only
    check (`lang in _INCLUDE_LANGS`) is True on its own (see
    tests/test_edges_java_imports.py for the java import lane's own
    ladder/token pins). Revert (two independent shapes, both red):
    include_lane_ran absent from totals altogether makes
    `["include_lane_ran"]` raise KeyError; reverting ONLY the langs.py
    include_lane flip (this test's assertion left at True) makes THIS
    test fail on its own, since a java-only scan's language-only check
    goes back to False."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "Widget.java").write_text(
        "package com.example;\n\npublic class Widget {\n"
        "    public void run() {}\n}\n",
        encoding="utf-8", newline="\n")
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    sym_artifact = symbols.build_symbols_artifact(root, inv["manifest"], cfg)
    art = edges.build_edges_artifact(root, sym_artifact, cfg)
    assert art["totals"]["include_lane_ran"] is True


def test_include_lane_ran_is_true_on_a_scan_with_a_py_file(tmp_path):
    """A repo with a .py file has a real include grammar ("py" is in
    _INCLUDE_LANGS) -- the lane genuinely ran, even though it finds zero
    imports here. Revert: same missing-key KeyError as above."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "app.py").write_text("x = 1\n", encoding="utf-8", newline="\n")
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    sym_artifact = symbols.build_symbols_artifact(root, inv["manifest"], cfg)
    art = edges.build_edges_artifact(root, sym_artifact, cfg)
    assert art["totals"]["include_lane_ran"] is True


def test_include_lane_ran_is_true_via_asset_roots_on_a_grammarless_only_scan(tmp_path):
    """The OR half of include_lane_ran: a shell-only tree has NO include
    grammar for its language at ALL (langs.py's sh LangSpec carries
    include_lane=False AND call_lane=False -- "sh" cannot appear in
    _INCLUDE_LANGS by construction, unlike java), but configuring
    asset_roots turns the asset-reference lane on -- the SAME gate
    extract_references_for_file itself checks (`if not asset_roots:
    return [], False`) -- so the lane genuinely ran even though no
    language-based include grammar applies here.

    The fixture is a shell tree, not a java-only one: java has its own
    import grammar, so a java-only tree's language-only check is True on
    its OWN, and the OR-half's revert (deleting `or bool(asset_roots)`)
    would leave this assertion green for the wrong reason. "sh" has no
    include OR call grammar, so the revert-check stays alive: Revert
    (delete the `or bool(asset_roots)` half): include_lane_ran falls back to the
    language-only check alone, which is False on this grammarless tree
    -- `is True` fails, genuinely red."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "deploy.sh").write_text(
        "#!/bin/sh\necho hello\n",
        encoding="utf-8", newline="\n")
    cfg = ScanConfig()
    cfg.asset_roots = ["assets/"]
    inv = build_inventory(root, cfg)
    sym_artifact = symbols.build_symbols_artifact(root, inv["manifest"], cfg)
    art = edges.build_edges_artifact(root, sym_artifact, cfg)
    assert art["totals"]["include_lane_ran"] is True
