"""PY import-clause parsing at the edges.py layer.

The `_PY_FROM_IMPORT` regex (edges.py) captures dots+module only -- its call
site (extract_includes_for_file's py branch) reads groups 1-2 and lands one
row on the module's own resolution (usually `pkg/__init__.py`). A CLAUSE
parser then reads the NAMES after `import`: for each ORIGINAL name (never
the alias) that resolves to a real submodule of a package the module row
already resolved to, a SECOND row is ADDED -- never a redirect, the
`__init__` row is always kept. Unresolvable names emit nothing.

Every scan below goes through the REAL loader -- build_inventory +
symbols.build_symbols_artifact + edges.build_edges_artifact on a real
tmp_path repo -- never a hand-built facts dict or files list, the same
discipline test_includes_js_grammar.py's own `_scan` helper uses (a
hand-built fixture never exercises production's reader)."""
from pathlib import Path

from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory
from ambitgraph import edges, symbols


def _write(root: Path, files: dict) -> None:
    for relpath, content in files.items():
        p = root / relpath
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8", newline="\n")


def _scan(tmp_path, files: dict, cfg=None):
    root = tmp_path / "repo"
    root.mkdir()
    _write(root, files)
    cfg = cfg or ScanConfig()
    inv = build_inventory(root, cfg)
    sym_artifact = symbols.build_symbols_artifact(root, inv["manifest"], cfg)
    return edges.build_edges_artifact(root, sym_artifact, cfg)


def _rows(art, src_file):
    return [r for r in art["includes"] if r["src_file"] == src_file]


# ===========================================================================
# The base cases: the module row always stays, and a clause name either
# ADDS a submodule row or adds nothing.
# ===========================================================================

def test_case1_constant_with_no_such_submodule_yields_init_row_only(tmp_path):
    """`from .pkg import CONSTANT` (no such submodule) -> __init__ row
    only. `CONSTANT` never resolves to a file, so nothing is ever added
    for it -- never guessed, never minted."""
    art = _scan(tmp_path, {
        "pkg/__init__.py": "CONSTANT = 1\n",
        "importer.py": "from pkg import CONSTANT\n",
    })
    rows = _rows(art, "importer.py")
    assert len(rows) == 1
    assert rows[0]["target_file"] == "pkg/__init__.py"
    assert rows[0]["resolved"] is True


def test_case2_submodule_and_reexport_adds_the_submodule_keeps_init(tmp_path):
    """`sub` is BOTH a real submodule file (pkg/sub.py) AND importable
    straight off the package (`from pkg import sub`) -- the submodule row
    is ADDED, the __init__ row STAYS (ADD-not-REDIRECT, never a swap)."""
    art = _scan(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/sub.py": "",
        "importer.py": "from pkg import sub\n",
    })
    rows = _rows(art, "importer.py")
    targets = sorted((r["target_file"], r["resolved"], r["kind"]) for r in rows)
    assert targets == [
        ("pkg/__init__.py", True, "import"),
        ("pkg/sub.py", True, "import"),
    ]
    assert all(r["line"] == 1 for r in rows)


def test_case2b_submodule_as_a_package_init_also_adds(tmp_path):
    """The submodule probe's second candidate: `{pkg}/{name}/__init__.py`
    -- a name that is itself a sub-PACKAGE, not a bare .py file."""
    art = _scan(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/sub/__init__.py": "",
        "importer.py": "from pkg import sub\n",
    })
    rows = _rows(art, "importer.py")
    targets = sorted(r["target_file"] for r in rows)
    assert targets == ["pkg/__init__.py", "pkg/sub/__init__.py"]


def test_case3_characterization_guard_module_rows_byte_identical_submodule_rows_added(tmp_path):
    """Every module row, one per statement, is present for this fixture,
    byte-identical (same target_file/kind/line/resolved) -- the submodule
    rows the clause parser finds are STRICTLY ADDED alongside them, never
    in place of them."""
    art = _scan(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/mod.py": "",
        "pkg/sub/__init__.py": "",
        # importer lives INSIDE pkg/ so "from . import mod" resolves to
        # the SAME package "from pkg import sub" (line 2) already named --
        # the exact shape test_includes_js_resolver.py's
        # test_python_import_resolution_is_byte_unchanged pins.
        "pkg/app.py": ("import pkg.mod\n"
                       "from pkg import sub\n"
                       "from . import mod\n"
                       "import os\n"),
    })
    rows = _rows(art, "pkg/app.py")
    # the module rows, one per statement, which the clause parser never changes:
    module_rows = [("pkg/mod.py", True, 1), ("pkg/__init__.py", True, 2),
             ("pkg/__init__.py", True, 3), ("os", False, 4)]
    for target, resolved, line in module_rows:
        assert any(r["target_file"] == target and r["resolved"] == resolved
                   and r["line"] == line for r in rows), (target, resolved, line)
    # the rows the clause parser strictly adds -- "sub" (line 2, from pkg
    # import sub) and "mod" (line 3, from . import mod) each resolve to a
    # real submodule of the SAME package the module row already named:
    added = [("pkg/sub/__init__.py", True, 2), ("pkg/mod.py", True, 3)]
    for target, resolved, line in added:
        assert any(r["target_file"] == target and r["resolved"] == resolved
                   and r["line"] == line for r in rows), (target, resolved, line)
    assert len(rows) == len(module_rows) + len(added)


# ===========================================================================
# Grammar: multi-name, parenthesized multi-line, aliases, star,
# trailing commas, comments inside parens.
# ===========================================================================

def test_g01_multi_name_adds_each_resolved_submodule(tmp_path):
    art = _scan(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/a.py": "",
        "pkg/b.py": "",
        "importer.py": "from pkg import a, b\n",
    })
    rows = _rows(art, "importer.py")
    targets = sorted(r["target_file"] for r in rows)
    assert targets == ["pkg/__init__.py", "pkg/a.py", "pkg/b.py"]
    assert all(r["line"] == 1 for r in rows)


def test_g02_parenthesized_multiline_trailing_comma_and_inner_comment(tmp_path):
    art = _scan(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/a.py": "",
        "pkg/b.py": "",
        "importer.py": ("from pkg import (\n"
                        "    a,\n"
                        "    # a comment naming pkg.c, which does not exist\n"
                        "    b,\n"
                        ")\n"),
    })
    rows = _rows(art, "importer.py")
    targets = sorted(r["target_file"] for r in rows)
    assert targets == ["pkg/__init__.py", "pkg/a.py", "pkg/b.py"]
    assert not any(r["target_file"] == "pkg/c.py" for r in rows)
    # ADD rows share the FROM-IMPORT STATEMENT's own line, never each
    # name's own physical line inside the parenthesized block.
    assert all(r["line"] == 1 for r in rows)


def test_g03_alias_resolves_by_the_original_name_never_the_alias(tmp_path):
    art = _scan(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/sub.py": "",
        "importer.py": "from pkg import sub as s\n",
    })
    rows = _rows(art, "importer.py")
    targets = sorted(r["target_file"] for r in rows)
    assert targets == ["pkg/__init__.py", "pkg/sub.py"]
    assert not any("s.py" in r["target_file"] for r in rows)


def test_g04_star_import_emits_module_row_only_exactly_as_today(tmp_path):
    """`from pkg import *` -- no names to read; the star has no clause to
    parse, so the module row is the only row."""
    art = _scan(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/sub.py": "",
        "importer.py": "from pkg import *\n",
    })
    rows = _rows(art, "importer.py")
    assert len(rows) == 1
    assert rows[0]["target_file"] == "pkg/__init__.py"


def test_g05_unresolvable_name_emits_nothing_never_a_phantom_row(tmp_path):
    art = _scan(tmp_path, {
        "pkg/__init__.py": "",
        "importer.py": "from pkg import nope\n",
    })
    rows = _rows(art, "importer.py")
    assert len(rows) == 1
    assert rows[0]["target_file"] == "pkg/__init__.py"


def test_g06_module_row_unresolved_means_no_submodule_probe_at_all(tmp_path):
    """Never-guess: an unresolved package itself gets no submodule probe
    for its names either -- guessing a submodule of a package that was
    never even found would be a phantom row on top of a phantom row."""
    art = _scan(tmp_path, {
        "importer.py": "from nope import thing\n",
    })
    rows = _rows(art, "importer.py")
    assert len(rows) == 1
    assert rows[0]["resolved"] is False


def test_g08_from_pkg_import_dunder_init_does_not_self_duplicate(tmp_path):
    """`from pkg import __init__` -- the first submodule candidate
    (`{package_dir}/{name}.py`) reconstructs pkg/__init__.py itself, byte-
    identical to the module row `match` already produced. That is not a
    real ADD (the source declares nothing beyond what the module row
    already says), so it must not double the row -- and must not double
    what compute_inbound counts for pkg/__init__.py either."""
    art = _scan(tmp_path, {
        "pkg/__init__.py": "",
        "importer.py": "from pkg import __init__\n",
    })
    rows = _rows(art, "importer.py")
    assert rows == [{"src_file": "importer.py", "target_file": "pkg/__init__.py",
                     "kind": "import", "line": 1, "resolved": True}]


def test_g07_plain_module_target_gets_no_probe_no_add(tmp_path):
    """A module row resolving to a PLAIN module (not a package -- no
    `/__init__.py`) has no submodules to probe: `from a.b import c` where
    `a/b.py` is an ordinary file, not `a/b/__init__.py`.

    The gate this pins is `if ok and (resolved_uid == "__init__.py" or
    resolved_uid.endswith("/__init__.py"))` at the call site -- without
    it, `_py_submodule_add_rows` would slice a plain-module resolved_uid
    like "a/b.py" down to package_dir="" (a slice past the string's own
    length lands at the repo root) and probe THAT for a same-named file.
    A root-level `c.py` makes the gate's removal observable: this test
    would go RED (a phantom row for the unrelated root module) if the
    gate were ever weakened or removed."""
    art = _scan(tmp_path, {
        "a/__init__.py": "",
        "a/b.py": "def c(): pass\n",
        "c.py": "",
        "importer.py": "from a.b import c\n",
    })
    rows = _rows(art, "importer.py")
    assert len(rows) == 1
    assert rows[0]["target_file"] == "a/b.py"
    assert rows[0]["resolved"] is True


# ===========================================================================
# Known limitation: backslash line-
# continuation on a BARE (non-parenthesized) clause is not part of this
# grammar. `_py_clause_span` truncates a bare clause at the first physical
# newline, so a continued name after `\` is simply never
# read by `_py_clause_names` -- it is not guessed at (no phantom row), but
# it is also not a shape the grammar refuses whole: only the first line is
# read, not none of it. Pinned
# here so a future change to `_py_clause_span` cannot silently
# widen or narrow this without a test noticing.
# ===========================================================================

def test_backslash_continuation_on_a_bare_clause_reads_only_the_first_line(tmp_path):
    """`from pkg import a, \\` / `    b` -- the bare-clause span ends at the
    first physical newline, so `a` is read and added but the continued `b`
    is not. Documented limitation, not a phantom-row bug: nothing is
    guessed, but the read is partial rather than all-or-nothing."""
    art = _scan(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/a.py": "",
        "pkg/b.py": "",
        "importer.py": "from pkg import a, \\\n    b\n",
    })
    rows = _rows(art, "importer.py")
    targets = sorted(r["target_file"] for r in rows)
    assert targets == ["pkg/__init__.py", "pkg/a.py"]
    assert not any(r["target_file"] == "pkg/b.py" for r in rows)


# ===========================================================================
# Relative imports -- the submodule probe is relative to the RESOLVED
# package directory, so the dots need no new handling of their own.
# ===========================================================================

def test_b4_relative_import_composes_with_the_submodule_probe(tmp_path):
    art = _scan(tmp_path, {
        "app/__init__.py": "",
        "app/pkg/__init__.py": "",
        "app/pkg/sub.py": "",
        "app/importer.py": "from .pkg import sub\n",
    })
    rows = _rows(art, "app/importer.py")
    targets = sorted(r["target_file"] for r in rows)
    assert targets == ["app/pkg/__init__.py", "app/pkg/sub.py"]


# ===========================================================================
# A from-import clause sitting inside a real string/docstring must never
# manufacture a submodule ADD row. `_PY_FROM_IMPORT` itself matches only
# against the full (string-and-comment) blanking view, so a statement
# embedded in a docstring never matches there at all. The clause reader
# below (`_py_clause_span`/`_py_clause_names`) reads that SAME full view,
# so a genuine statement whose parenthesized clause overruns past its
# real close can never pick up a stray ')' or a name out of a later
# string's own text either -- pinned separately below.
# ===========================================================================

def test_overrun_pin_from_import_inside_a_docstring_adds_no_submodule_row(tmp_path):
    art = _scan(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/sub.py": "",
        "importer.py": ('"""\n'
                        'Example:\n'
                        '    from pkg import sub\n'
                        '"""\n'),
    })
    rows = _rows(art, "importer.py")
    assert not any(r["target_file"] == "pkg/sub.py" for r in rows)


def test_overrun_pin_real_statement_after_the_docstring_still_adds(tmp_path):
    """Companion to the pin above: the guard must not cost the ordinary
    case its own detection -- a REAL from-import after a docstring in the
    same file still adds its submodule row."""
    art = _scan(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/sub.py": "",
        "importer.py": ('"""\n'
                        'Example:\n'
                        '    from pkg import sub\n'
                        '"""\n'
                        'from pkg import sub\n'),
    })
    rows = _rows(art, "importer.py")
    add_rows = [r for r in rows if r["target_file"] == "pkg/sub.py"]
    assert len(add_rows) == 1
    assert add_rows[0]["line"] == 5


# ===========================================================================
# A genuine top-level from-import whose parenthesized clause never closes
# in real code: `_py_clause_span`'s paren hunt runs over the full view,
# where string content is already space-blanked, so a stray ')' living
# inside a later string can never look like the clause's own close --
# the hunt simply runs out of text and reports the clause unterminated,
# and no name is read from it at all (never a name out of the string's
# own text either).
# ===========================================================================

def test_overrun_pin_a_clause_that_overruns_into_a_later_string_adds_no_row_for_a_name_the_string_held(tmp_path):
    art = _scan(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/x.py": "",
        "pkg/sub.py": "",
        "importer.py": ('from pkg import (\n'
                        '    x,\n'
                        'b = "text, sub)"\n'),
    })
    rows = _rows(art, "importer.py")
    assert not any(r["target_file"] == "pkg/sub.py" for r in rows)


def test_overrun_pin_bare_clause_stops_at_a_semicolon_adding_rows_for_every_name(tmp_path):
    """`_py_clause_span`'s bare-clause span stops at a top-level ';', not
    only at the physical newline -- a semicolon can never legally appear
    inside a from-import's own name list, so it always marks a real
    second statement sharing the line, never a name to swallow."""
    art = _scan(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/a.py": "",
        "pkg/b.py": "",
        "importer.py": 'from pkg import a, b; x = "c"\n',
    })
    rows = _rows(art, "importer.py")
    targets = sorted(r["target_file"] for r in rows)
    assert targets == ["pkg/__init__.py", "pkg/a.py", "pkg/b.py"]
    assert all(r["line"] == 1 for r in rows)


# ===========================================================================
# The module-row patterns themselves (_PY_IMPORT / _PY_FROM_IMPORT) read the
# FULL (string-and-comment) blanking view, not the comments-only one -- a
# real import statement's keyword and module name can never legally sit
# inside a string, unlike the JSP/JS include target this function's other
# branches read (there the string content IS the payload). Comments-only
# blanking preserves string and docstring content verbatim, so an import-
# shaped line living inside either one would match there. Every fixture below
# gives its match a REAL, resolvable target file -- a defect here does not
# just add coverage noise, it draws a phantom edge to a file that exists.
# ===========================================================================

def test_pin_a_triple_quoted_docstring_import_and_from_import_produce_no_row(tmp_path):
    art = _scan(tmp_path, {
        "sibling.py": "",
        "importer.py": ('"""\n'
                        'import sibling\n'
                        'from sibling import thing\n'
                        '"""\n'),
    })
    rows = _rows(art, "importer.py")
    assert rows == []
    assert art["coverage"]["imports_total"] == 0


def test_pin_b_backslash_continued_double_quoted_string_produces_no_row(tmp_path):
    """A plain (non-triple) double-quoted string spans physical lines via
    backslash-newline continuation -- comments-only blanking preserves it
    verbatim, so an embedded physical line reading exactly `import
    sibling` would match `_PY_IMPORT` there at that line's own start."""
    art = _scan(tmp_path, {
        "sibling.py": "",
        "importer.py": 'x = "abc\\\nimport sibling\\\nmore"\n',
    })
    rows = _rows(art, "importer.py")
    assert rows == []
    assert art["coverage"]["imports_total"] == 0


def test_pin_b_backslash_continued_single_quoted_string_produces_no_row(tmp_path):
    """Sibling case to the double-quoted pin above, single-quoted."""
    art = _scan(tmp_path, {
        "sibling.py": "",
        "importer.py": "x = 'abc\\\nfrom sibling import thing\\\nmore'\n",
    })
    rows = _rows(art, "importer.py")
    assert rows == []
    assert art["coverage"]["imports_total"] == 0


def test_pin_c_prose_import_line_inside_docstring_produces_no_row(tmp_path):
    """Prose that happens to start a line with the word "import" (plain
    documentation text, never a statement) -- `_PY_IMPORT`'s own grammar
    (`import\\s+([\\w.]+)`) is happy to capture the very next word as a
    fake, unresolved module name."""
    art = _scan(tmp_path, {
        "importer.py": ('"""\n'
                        'import name of your application here.\n'
                        '"""\n'),
    })
    rows = _rows(art, "importer.py")
    assert rows == []
    assert art["coverage"]["imports_total"] == 0


def test_pin_d_guard_real_top_level_import_still_produces_a_row(tmp_path):
    art = _scan(tmp_path, {
        "sibling.py": "",
        "importer.py": "import sibling\n",
    })
    rows = _rows(art, "importer.py")
    assert rows == [{"src_file": "importer.py", "target_file": "sibling.py",
                     "kind": "import", "line": 1, "resolved": True}]


def test_pin_d_guard_indented_import_inside_a_function_still_produces_a_row(tmp_path):
    art = _scan(tmp_path, {
        "sibling.py": "",
        "importer.py": "def f():\n    import sibling\n",
    })
    rows = _rows(art, "importer.py")
    assert rows == [{"src_file": "importer.py", "target_file": "sibling.py",
                     "kind": "import", "line": 2, "resolved": True}]


def test_pin_d_guard_relative_from_dot_import_still_produces_a_row(tmp_path):
    art = _scan(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/sibling.py": "",
        "pkg/importer.py": "from . import sibling\n",
    })
    rows = _rows(art, "pkg/importer.py")
    targets = sorted(r["target_file"] for r in rows)
    assert targets == ["pkg/__init__.py", "pkg/sibling.py"]
    assert all(r["line"] == 1 for r in rows)


def test_pin_d_guard_real_import_after_a_closed_docstring_still_produces_a_row(tmp_path):
    """Unlike the d-guards above, this fixture also carries a docstring
    import line (the same shape pin_a forbids) -- the assertion below
    checks only that the REAL statement's own row is present and correct,
    since the docstring line's own row is a separate, already-pinned
    concern, not this guard's job."""
    art = _scan(tmp_path, {
        "sibling.py": "",
        "importer.py": ('"""\n'
                        'import sibling\n'
                        '"""\n'
                        'import sibling\n'),
    })
    rows = _rows(art, "importer.py")
    assert any(r["target_file"] == "sibling.py" and r["line"] == 4
              and r["resolved"] for r in rows)


def test_pin_e_docstring_import_of_a_resolvable_sibling_draws_no_edge(tmp_path):
    """A docstring naming a real, resolvable sibling module -- the kind
    of worked code example real documentation carries -- must never draw
    a phantom edge to it. A real from-import of the same sibling,
    elsewhere in the file, still draws its own (module row + submodule
    ADD row) pair."""
    art = _scan(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/sibling.py": "",
        "pkg/importer.py": ('"""\n'
                            'from pkg import sibling\n'
                            '"""\n'
                            'from pkg import sibling\n'),
    })
    rows = _rows(art, "pkg/importer.py")
    assert all(r["line"] == 4 for r in rows)
    targets = sorted(r["target_file"] for r in rows)
    assert targets == ["pkg/__init__.py", "pkg/sibling.py"]


# ===========================================================================
# PEP 701 composition: the full-view import scan above (this file's own pins)
# and the PEP 701 formatted-string grammar
# (tests/test_symbols_python_fstrings.py) must hold TOGETHER --
# switching the import scan to the full view depends on that grammar:
# without it, every import after a formatted string that nests a
# same-quote string would vanish from the full view too. Each fixture
# below carries a real PEP 701 string BEFORE its own real imports.
# ===========================================================================

_PEP701_IMPORT_TAIL = "import mylib\nfrom pkg import mod\n"
_PEP701_IMPORT_SUPPORT = {"mylib.py": "", "pkg/__init__.py": ""}


def test_c1c_nested_triple_same_kind_gives_the_real_import_rows(tmp_path):
    files = dict(_PEP701_IMPORT_SUPPORT)
    files["importer.py"] = 'x = f"{"""a"""}"\n' + _PEP701_IMPORT_TAIL
    art = _scan(tmp_path, files)
    rows = _rows(art, "importer.py")
    assert sorted((r["line"], r["target_file"], r["resolved"]) for r in rows) == [
        (2, "mylib.py", True), (3, "pkg/__init__.py", True)]


def test_c1d_inner_string_holding_other_triple_gives_the_real_import_rows(tmp_path):
    files = dict(_PEP701_IMPORT_SUPPORT)
    files["importer.py"] = 'x = f"{"\'\'\'"}"\n' + _PEP701_IMPORT_TAIL
    art = _scan(tmp_path, files)
    rows = _rows(art, "importer.py")
    assert sorted((r["line"], r["target_file"], r["resolved"]) for r in rows) == [
        (2, "mylib.py", True), (3, "pkg/__init__.py", True)]


def test_c1g_same_kind_triple_then_later_docstring_gives_only_the_real_import_rows(tmp_path):
    """The docstring's own `import docpkg.leak` line must never draw a
    row -- reading import-shaped text out of a docstring is a separate
    concern from keeping this file's later lines visible past the PEP
    701 string at all, composed together in this one fixture."""
    files = dict(_PEP701_IMPORT_SUPPORT)
    files["importer.py"] = (
        'x = f"{"""a"""}"\n' + _PEP701_IMPORT_TAIL +
        'def g():\n    """doc\n    import docpkg.leak\n    """\n' +
        _PEP701_IMPORT_TAIL)
    art = _scan(tmp_path, files)
    rows = _rows(art, "importer.py")
    assert sorted((r["line"], r["target_file"], r["resolved"]) for r in rows) == [
        (2, "mylib.py", True), (3, "pkg/__init__.py", True),
        (8, "mylib.py", True), (9, "pkg/__init__.py", True)]


def test_c1h_single_quote_fstring_same_kind_triple_gives_the_real_import_rows(tmp_path):
    files = dict(_PEP701_IMPORT_SUPPORT)
    files["importer.py"] = "x = f'{'''a'''}'\n" + _PEP701_IMPORT_TAIL
    art = _scan(tmp_path, files)
    rows = _rows(art, "importer.py")
    assert sorted((r["line"], r["target_file"], r["resolved"]) for r in rows) == [
        (2, "mylib.py", True), (3, "pkg/__init__.py", True)]


def test_dedent_reproducer_gives_the_real_import_rows(tmp_path):
    files = dict(_PEP701_IMPORT_SUPPORT)
    files["importer.py"] = (
        'import textwrap\nmsg = f"{textwrap.dedent("""\n    hello\n""")}"\n' +
        _PEP701_IMPORT_TAIL)
    art = _scan(tmp_path, files)
    rows = _rows(art, "importer.py")
    got = sorted((r["line"], r["target_file"], r["resolved"]) for r in rows)
    assert got == [(1, "textwrap", False), (5, "mylib.py", True),
                   (6, "pkg/__init__.py", True)]


# ===========================================================================
# c9a-c9d: docstring and string shapes that
# give no rows -- a real import statement's keyword and module name can
# never sit inside a string, so none of these produce anything.
# ===========================================================================

def test_c9a_import_shaped_in_docstring_gives_no_rows(tmp_path):
    art = _scan(tmp_path, {
        "sibling.py": "",
        "importer.py": ('x = 1\ny = 2\n"""\n'
                        'import sibling\n'
                        'from sibling import thing\n'
                        '"""\n'),
    })
    assert _rows(art, "importer.py") == []


def test_c9b_backslash_continued_string_gives_no_rows(tmp_path):
    art = _scan(tmp_path, {
        "sibling.py": "",
        "importer.py": 'x = 1\ny = "abc\\\nimport sibling\\\nmore"\n',
    })
    assert _rows(art, "importer.py") == []


def test_c9c_prose_starting_with_import_gives_no_rows(tmp_path):
    art = _scan(tmp_path, {
        "importer.py": ('x = 1\n"""\n'
                        'import name of your application here.\n'
                        '"""\n'),
    })
    assert _rows(art, "importer.py") == []


def test_c9d_single_quoted_triple_docstring_prose_gives_no_rows(tmp_path):
    art = _scan(tmp_path, {
        "sibling.py": "",
        "importer.py": ("x = 1\n'''\n"
                        "import sibling\n"
                        "'''\n"),
    })
    assert _rows(art, "importer.py") == []
