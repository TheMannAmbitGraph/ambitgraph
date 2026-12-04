"""Row composition -- ambitgraph/edges.py layer.

A resolution change never changes the SET of import statements read; it
changes the ROW count, because the import-clause rule (edges.py's
_py_submodule_add_rows) emits a SECOND row (the submodule) beside a
package row ONLY when the package resolves. Rows minus distinct
(src_file, line) statements = submodule rows. Reading the row count as
"imports read" confuses the two, so an ADDITIVE coverage counter,
coverage.python_submodule_rows, makes the composition visible: counted AT
THE EMISSION SITE (extract_includes_for_file's py branch, next to the
_py_submodule_add_rows call), never re-derived by subtraction after the
fact -- count the thing, never subtract two units.

build_edges_artifact takes its own `import_roots` override
parameter (the SAME derive-once precedent extract_includes_for_file/
build_call_graph already accept one level down) -- a test-only escape
hatch used below to force the manifest-root-only regime and prove
statement-invariance against the normally-derived regime, without a
second hand-built code path.

Every scan below goes through the REAL loader -- build_inventory +
symbols.build_symbols_artifact + edges.build_edges_artifact on a real
tmp_path repo -- never a hand-built facts dict or files list, the same
discipline tests/test_import_roots.py's own harness uses (a hand-built
fixture never exercises production's reader)."""
from pathlib import Path

from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory
from ambitgraph import edges, symbols


def _write(root: Path, files: dict) -> None:
    for relpath, content in files.items():
        p = root / relpath
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8", newline="\n")


def _scan(tmp_path, files: dict, cfg=None, import_roots=None):
    root = tmp_path / "repo"
    root.mkdir()
    _write(root, files)
    cfg = cfg or ScanConfig()
    inv = build_inventory(root, cfg)
    sym_artifact = symbols.build_symbols_artifact(root, inv["manifest"], cfg)
    return edges.build_edges_artifact(root, sym_artifact, cfg,
                                      import_roots=import_roots)


def _rows(art, src_file):
    return [r for r in art["includes"] if r["src_file"] == src_file]


def statement_resolution(rows: list) -> dict:
    """THE STATEMENT-LEVEL CONVENTION: a
    statement -- identified by its (src_file, line) key, the SAME key the
    invariance pin (section 2 below) groups rows by -- counts as RESOLVED
    iff AT LEAST ONE of its own rows is resolved (ANY-row, never
    ALL-rows). The package row resolving is what makes a from-import
    statement "resolved" even where its own clause name did not (the
    clause rule's never-guess law already means an unresolved clause name adds NO
    row at all -- see section 3 -- so there is nothing here to drag a
    resolved module row down to False on that account alone).

    Test-only: no production consumer reads a "resolved statement"
    (the contract names row-level `resolved`, never a
    statement-level rollup), so this stays a pure test helper rather
    than a new ambitgraph/edges.py coverage key for a metric nothing
    downstream consumes.
    Pure over `rows`, exactly the same "no I/O to exercise" exception
    tests/test_import_roots.py's own derive_import_roots pure-function
    tests already use -- legitimate to drive with hand-built rows lists,
    unlike a scan itself (see section 4 below)."""
    out: dict = {}
    for r in rows:
        key = (r["src_file"], r["line"])
        out[key] = out.get(key, False) or bool(r["resolved"])
    return out


# ===========================================================================
# 1. The counter itself: counted at emission, equals rows-minus-statements
#    on a single build.
# ===========================================================================

def test_coverage_counts_w2_submodule_rows_at_emission(tmp_path):
    """`from app import db` under a derived "backend" root: one module row
    (backend/app/__init__.py) plus one submodule ADD row
    (backend/app/db.py), both on the same line -- coverage.
    python_submodule_rows counts exactly the ADD row, and equals rows
    minus distinct (src_file, line) statements for this build."""
    art = _scan(tmp_path, {
        "backend/app/__init__.py": "",
        "backend/app/db.py": "",
        "backend/tests/conftest.py": "from app import db\n",
    })
    rows = art["includes"]
    statements = {(r["src_file"], r["line"]) for r in rows}
    assert art["coverage"]["python_submodule_rows"] == 1
    assert art["coverage"]["python_submodule_rows"] == len(rows) - len(statements)

    conftest_rows = _rows(art, "backend/tests/conftest.py")
    assert len(conftest_rows) == 2
    targets = {r["target_file"] for r in conftest_rows}
    assert targets == {"backend/app/__init__.py", "backend/app/db.py"}
    assert all(r["line"] == 1 for r in conftest_rows)   # same statement, same line


def test_coverage_defaults_to_zero_with_no_submodule_rows_anywhere(tmp_path):
    """No package-resolving from-import at all (a plain `.jsp` corpus) --
    additive, always present, 0 rather than absent."""
    art = _scan(tmp_path, {"a.jsp": "<html></html>\n"})
    assert art["coverage"]["python_submodule_rows"] == 0


# ===========================================================================
# 2. STATEMENT-INVARIANCE pin: the SAME tree, built TWICE -- once with
#    import_roots forced to ('',) only, once with derived roots -- the
#    SET of (src_file, line) statements read is IDENTICAL; only the row
#    count and the submodule counter move, by the same amount, on both
#    sides of the count.
# ===========================================================================

def test_statement_invariance_same_statements_more_rows_under_derived_roots(tmp_path):
    """backend/-layout package + a clause import (from app import db),
    exactly test_import_roots.py's own acceptance shape. Forced to
    import_roots=('',) only, "app" never resolves (no app/__init__.py at
    the manifest root) -- module row present, unresolved, no submodule
    probe ever runs. With derived roots (', backend'), the importer's own
    "backend" root resolves "app", the module row flips to
    resolved, and the clause name "db" now resolves too -- a SECOND row,
    on the SAME line as the module row it rides beside. The (src_file,
    line) SET therefore never changes; only the row count and the
    counter do, by the identical amount, on both builds."""
    files = {
        "backend/app/__init__.py": "",
        "backend/app/db.py": "",
        "backend/tests/conftest.py": "from app import db\n",
    }
    root = tmp_path / "repo"
    root.mkdir()
    _write(root, files)
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    sym_artifact = symbols.build_symbols_artifact(root, inv["manifest"], cfg)

    art_root_only = edges.build_edges_artifact(root, sym_artifact, cfg,
                                               import_roots=("",))
    art_derived = edges.build_edges_artifact(root, sym_artifact, cfg)

    # sanity: confirm the two builds actually ran under different regimes
    assert art_root_only["coverage"]["python_import_roots"] == [""]
    assert art_derived["coverage"]["python_import_roots"] == ["", "backend"]

    rows_root_only = art_root_only["includes"]
    rows_derived = art_derived["includes"]
    stmts_root_only = {(r["src_file"], r["line"]) for r in rows_root_only}
    stmts_derived = {(r["src_file"], r["line"]) for r in rows_derived}

    # the SET of (src_file, line) statements read never changes -- a
    # resolution change changes what a statement resolves TO, never
    # which statements were read.
    assert stmts_root_only == stmts_derived
    assert stmts_root_only == {("backend/tests/conftest.py", 1)}

    # the row count differs by exactly the number of newly-resolved
    # clause names (one: "db").
    assert len(rows_root_only) == 1     # module row only, unresolved
    assert len(rows_derived) == 2       # module row (resolved) + submodule ADD row
    assert len(rows_derived) - len(rows_root_only) == 1

    # coverage.python_submodule_rows equals rows-minus-statements in BOTH
    # builds -- two routes to one number, both stated.
    assert art_root_only["coverage"]["python_submodule_rows"] == (
        len(rows_root_only) - len(stmts_root_only))
    assert art_derived["coverage"]["python_submodule_rows"] == (
        len(rows_derived) - len(stmts_derived))
    assert art_root_only["coverage"]["python_submodule_rows"] == 0
    assert art_derived["coverage"]["python_submodule_rows"] == 1


# ===========================================================================
# 3. The clause rule's never-guess law, counted: a clause name resolving to
#    nothing emits NO submodule row and does NOT increment the counter.
# ===========================================================================

def test_unresolvable_clause_name_emits_no_row_and_does_not_increment(tmp_path):
    """`from app import CONSTANT` -- CONSTANT is not a submodule file, so
    the clause rule emits nothing for it (test_case1's own law, tests/
    test_includes_py_clauses.py); the module row alone stays, and the new
    counter stays 0 right beside the zero rows -- never incremented for a
    name that was never guessed at."""
    art = _scan(tmp_path, {
        "backend/app/__init__.py": "CONSTANT = 1\n",
        "backend/tests/conftest.py": "from app import CONSTANT\n",
    })
    rows = _rows(art, "backend/tests/conftest.py")
    assert len(rows) == 1                       # module row only
    assert rows[0]["target_file"] == "backend/app/__init__.py"
    assert rows[0]["resolved"] is True
    assert art["coverage"]["python_submodule_rows"] == 0


# ===========================================================================
# 4. THE STATEMENT-LEVEL CONVENTION:
#    RESOLVED iff ANY of a statement's own rows is resolved, never ALL.
#
#    Real-loader cases (4a-4c) confirm what the emitter ACTUALLY produces
#    on a CONSTRUCTED fixture, and pin that -- not a claim about what
#    "should" happen. Both directions checked: a resolved module row can
#    carry an unresolved clause name (4a: the clause emits NO row, so
#    there is nothing to average against -- a single row, resolved); an
#    unresolved module row NEVER gets a submodule probe at all (4c: the
#    "if ok and ..." gate in extract_includes_for_file's py branch
#    requires the module row to have already resolved before
#    _py_submodule_add_rows is ever called), so an unresolved module row
#    is likewise always alone on its line, never accompanied by a
#    resolved sibling.
#
#    The emitter builds no genuinely MIXED same-line statement (one row
#    resolved, another on the identical line not), as 4a-4c show -- 4d-4e
#    below exist precisely BECAUSE such a statement is constructible even
#    though no row source above builds one. They are a FORWARD GUARD, not
#    a repo-shaped regression pin: they drive statement_resolution()
#    directly on a HAND-BUILT rows list (the same "no I/O to exercise,
#    pure-function" exception tests/test_import_roots.py's own
#    derive_import_roots tests use -- see that file's module docstring).
#    They are NOT tied to any scanned repository and MUST NOT be read as
#    one -- if a future reader cannot find a real scan that produces a mixed
#    statement, that is expected and is NOT grounds to delete these two
#    tests; they exist so the ANY convention stays pinned for the day
#    some future row source (a new lane, or a relaxed clause-rule gate) makes a
#    genuine mix reachable.
# ===========================================================================

def test_4a_resolved_module_row_with_an_unresolvable_clause_name_is_a_resolved_statement(tmp_path):
    """The package row resolves; the clause name resolves to nothing --
    the clause rule emits NO row for it (section 3's own law), so the statement has
    exactly ONE row, itself resolved. statement_resolution agrees:
    resolved, trivially (ANY of one true row)."""
    art = _scan(tmp_path, {
        "backend/app/__init__.py": "CONSTANT = 1\n",
        "backend/tests/conftest.py": "from app import CONSTANT\n",
    })
    rows = _rows(art, "backend/tests/conftest.py")
    assert len(rows) == 1
    assert rows[0]["resolved"] is True
    resolved = statement_resolution(rows)
    assert resolved == {("backend/tests/conftest.py", 1): True}


def test_4b_a_real_and_a_bogus_clause_name_together(tmp_path):
    """The mixed-clause case: `from pkg import real_module,
    bogus_name`, pkg/real_module.py exists, bogus_name resolves to
    nothing. Pin what the emitter ACTUALLY produces: the module row
    (pkg/__init__.py, resolved) PLUS one submodule ADD row for
    real_module (also resolved, per _py_submodule_add_rows' own
    unconditional `"resolved": True`) -- bogus_name contributes NO row at
    all (never guessed). Two rows, same line, BOTH resolved -- not a
    mixed statement; ANY and ALL agree here, same as every other reachable
    multi-row case."""
    art = _scan(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/real_module.py": "",
        "importer.py": "from pkg import real_module, bogus_name\n",
    })
    rows = _rows(art, "importer.py")
    assert len(rows) == 2
    targets = {r["target_file"] for r in rows}
    assert targets == {"pkg/__init__.py", "pkg/real_module.py"}
    assert all(r["resolved"] for r in rows)
    assert all(r["line"] == 1 for r in rows)
    resolved = statement_resolution(rows)
    assert resolved == {("importer.py", 1): True}


def test_4c_an_unresolved_module_row_never_gets_a_submodule_probe_so_never_gains_a_resolved_sibling(tmp_path):
    """The OTHER direction of the same impossibility: when the module row
    itself does not resolve, extract_includes_for_file's `if ok and
    (resolved_uid == ...)` gate is False, so _py_submodule_add_rows is
    never even called -- no second row of ANY kind lands on this line.
    One row, unresolved; statement_resolution agrees: unresolved (ANY of
    zero true rows is False)."""
    art = _scan(tmp_path, {
        "importer.py": "from missingpkg import x\n",
    })
    rows = _rows(art, "importer.py")
    assert len(rows) == 1
    assert rows[0]["resolved"] is False
    resolved = statement_resolution(rows)
    assert resolved == {("importer.py", 1): False}


def test_4d_forward_guard_a_hand_built_mixed_statement_resolves_under_any():
    """FORWARD GUARD (see the section banner above) -- NOT a corpus
    repro. Two hand-built rows share one (src_file, line) key; one is
    resolved, the other is not. statement_resolution must say RESOLVED:
    this is the convention itself, pinned independently of whether
    the emitter can reach this shape (4a-4c above show it does not)."""
    rows = [
        {"src_file": "x.py", "target_file": "pkg/__init__.py",
         "kind": "import", "line": 3, "resolved": True},
        {"src_file": "x.py", "target_file": "pkg/missing_sub.py",
         "kind": "import", "line": 3, "resolved": False},
    ]
    resolved = statement_resolution(rows)
    assert resolved == {("x.py", 3): True}


def test_4e_forward_guard_a_hand_built_all_unresolved_statement_stays_unresolved():
    """Companion to 4d, completing the ANY definition from the other
    side: every row on the line unresolved -> the statement stays
    unresolved (ANY of zero true rows is False, not vacuously True)."""
    rows = [
        {"src_file": "x.py", "target_file": "a", "kind": "import",
         "line": 5, "resolved": False},
        {"src_file": "x.py", "target_file": "b", "kind": "import",
         "line": 5, "resolved": False},
    ]
    resolved = statement_resolution(rows)
    assert resolved == {("x.py", 5): False}
