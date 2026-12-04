"""ambitgraph/edges.py -- the import-resolution rollup in the run artifact's
coverage, the engine fact behind the zero-edge alarm.

coverage carries imports_total (distinct import statements), imports_resolved
(those a repo file resolves), and imports_layout_defeated (an unresolved
statement whose target exists elsewhere in the scan by path tail -- the
repository's layout, not the target's absence, defeated resolution), so the
page can say "resolved X of Y imports" instead of drawing an honest-looking
empty map. A statement -- keyed by (src_file, line) -- counts as resolved
when ANY of its rows resolves (the ANY-row convention already used by
test_import_row_composition.statement_resolution).

Every scan goes through the REAL loader (build_inventory +
build_symbols_artifact + build_edges_artifact on a tmp_path repo), never a
hand-built facts dict -- a hand-built fixture never exercises production's
reader.
"""
from pathlib import Path

from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory
from ambitgraph import edges, symbols


def _scan(tmp_path, files: dict) -> dict:
    root = tmp_path / "repo"
    root.mkdir()
    for rel, content in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8", newline="\n")
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    sym = symbols.build_symbols_artifact(root, inv["manifest"], cfg)
    return edges.build_edges_artifact(root, sym, cfg)


def test_coverage_carries_import_resolution_rollup(tmp_path):
    """A package importing a sibling module and a stdlib module: two import
    statements, one of which a repo file resolves."""
    art = _scan(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/a.py": "from pkg import b\nimport os\n",
        "pkg/b.py": "x = 1\n",
    })
    cov = art["coverage"]
    assert cov["imports_total"] == 2
    assert cov["imports_resolved"] == 1


def test_rollup_flags_a_repo_that_resolves_nothing(tmp_path):
    """The alarm case: the only import is external, so none resolves to a repo
    file -- resolved 0 of 1, the signal the page turns into words."""
    art = _scan(tmp_path, {"a.py": "import os\n"})
    cov = art["coverage"]
    assert cov["imports_total"] == 1
    assert cov["imports_resolved"] == 0


def test_rollup_is_present_even_with_no_imports(tmp_path):
    """Always present, never conditional on a hit (the posture the other
    coverage counters carry): a repo with no imports reads 0 of 0, not a
    missing key a consumer must special-case."""
    art = _scan(tmp_path, {"a.py": "x = 1\n"})
    cov = art["coverage"]
    assert cov["imports_total"] == 0
    assert cov["imports_resolved"] == 0


# ===========================================================================
# imports_layout_defeated: a statement whose every row is
# unresolved, yet at least one eligible row's target exists somewhere in the
# scan by path tail -- the repository's layout, not the target's absence,
# defeated resolution. Every case below asserts all three counts together
# so a change to one cannot silently pass while breaking another.
# ===========================================================================

def test_a_namespace_layout_import_counts_as_layout_defeated(tmp_path):
    """A package with no __init__.py anywhere ("ns" is not a real Python
    package): "import ns.b" can never resolve through any tier, yet its
    sibling ns/b.py genuinely sits in the tree -- the layout, not an absent
    target, is what defeats it. "import os" is plain external and adds
    nothing to the layout-defeated count."""
    art = _scan(tmp_path, {
        "src/ns/a.py": "import ns.b\nimport os\n",
        "src/ns/b.py": "x = 1\n",
    })
    cov = art["coverage"]
    assert cov["imports_total"] == 2
    assert cov["imports_resolved"] == 0
    assert cov["imports_layout_defeated"] == 1


def test_an_implicit_relative_import_inside_a_package_counts_as_layout_defeated(tmp_path):
    """Python 3 dropped implicit relative imports: a module inside a real
    package ("pkg" carries __init__.py) writing a bare "import b" for its
    own sibling never resolves, even though pkg/b.py is right there --
    again a layout fact, not a missing file."""
    art = _scan(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/a.py": "import b\n",
        "pkg/b.py": "x = 1\n",
    })
    cov = art["coverage"]
    assert cov["imports_total"] == 1
    assert cov["imports_resolved"] == 0
    assert cov["imports_layout_defeated"] == 1


def test_a_cross_root_held_import_is_not_layout_defeated(tmp_path):
    """A row the resolver already HELD (its unresolved_reason is
    "cross_root_import_held") is excluded from the layout-defeated probe --
    the scanner already made a decision about it -- even though its target
    genuinely exists elsewhere in the scan."""
    art = _scan(tmp_path, {
        "a/pkg/__init__.py": "",
        "a/pkg/m.py": "import other.x\n",
        "b/other/__init__.py": "",
        "b/other/x.py": "y = 1\n",
    })
    cov = art["coverage"]
    assert cov["imports_total"] == 1
    assert cov["imports_resolved"] == 0
    assert cov["imports_layout_defeated"] == 0
    assert cov["python_import_cross_root_held"] == 1


def test_external_imports_are_not_layout_defeated(tmp_path):
    """Two imports of packages that name no repo file at all ("os",
    "requests") never hit the tail index -- their absence is genuine, not
    a layout artifact."""
    art = _scan(tmp_path, {"a.py": "import os\nimport requests\n"})
    cov = art["coverage"]
    assert cov["imports_total"] == 2
    assert cov["imports_resolved"] == 0
    assert cov["imports_layout_defeated"] == 0


def test_a_flat_script_folder_resolves_and_is_not_layout_defeated(tmp_path):
    """A flat folder of scripts (no __init__.py) resolves a sibling import
    through the importer's-own-directory tier -- the statement is already
    resolved, so it can never also count as layout-defeated."""
    art = _scan(tmp_path, {
        "scripts/main.py": "import helper\n",
        "scripts/helper.py": "def do():\n    pass\n",
    })
    cov = art["coverage"]
    assert cov["imports_total"] == 1
    assert cov["imports_resolved"] == 1
    assert cov["imports_layout_defeated"] == 0


def test_the_layout_defeated_count_is_present_at_zero_with_no_imports(tmp_path):
    """Always present, never conditional on a hit -- a repo with no imports
    reads 0, the same posture imports_total/imports_resolved carry."""
    art = _scan(tmp_path, {"a.py": "x = 1\n"})
    cov = art["coverage"]
    assert cov["imports_total"] == 0
    assert cov["imports_resolved"] == 0
    assert cov["imports_layout_defeated"] == 0


def test_a_java_file_with_an_underivable_root_counts_when_its_target_exists(tmp_path):
    """Loose.java has no `package` statement, so its own root cannot be
    derived and its import of com.example.app.Helper is unresolved with
    reason importer_root_underivable -- eligible for the probe. Helper.java
    genuinely sits at the dotted path's completed layout, so the statement
    counts as layout-defeated."""
    art = _scan(tmp_path, {
        "Loose.java": (
            "import com.example.app.Helper;\n"
            "public class Loose {}\n"
        ),
        "src/main/java/com/example/app/Helper.java": (
            "package com.example.app;\n"
            "public class Helper {}\n"
        ),
    })
    cov = art["coverage"]
    assert cov["imports_total"] == 1
    assert cov["imports_resolved"] == 0
    assert cov["imports_layout_defeated"] == 1


def test_a_java_file_with_an_underivable_root_does_not_count_when_its_target_is_absent(tmp_path):
    """The same default-package Loose.java, alone: its import names no file
    that exists anywhere in the scan, so the statement is unresolved but
    NOT layout-defeated -- a genuine absence, not a layout artifact."""
    art = _scan(tmp_path, {
        "Loose.java": (
            "import com.example.app.Helper;\n"
            "public class Loose {}\n"
        ),
    })
    cov = art["coverage"]
    assert cov["imports_total"] == 1
    assert cov["imports_resolved"] == 0
    assert cov["imports_layout_defeated"] == 0


def test_count_layout_defeated_statements_counts_a_statement_once_under_the_any_row_rule(tmp_path):
    """A direct unit test of the pure counter (legitimate here -- this
    tests the counter itself, never the loader): two rows sharing the same
    (src_file, line), each naming a target that genuinely exists in
    known_uids ("helper" and "a"), must still count the STATEMENT once,
    not twice -- a row-counting implementation would wrongly answer 2."""
    known_uids = {"pkg/helper.py", "pkg/a.py"}
    rows = [
        {"src_file": "pkg/a.py", "line": 3, "resolved": False,
         "target_file": "helper"},
        {"src_file": "pkg/a.py", "line": 3, "resolved": False,
         "target_file": "a"},
    ]
    assert edges.count_layout_defeated_statements(rows, known_uids) == 1


def test_a_namespace_package_import_completes_to_its_init_file(tmp_path):
    """The parent package ns carries no __init__.py of its own, so
    "import ns.sub" never resolves through any tier, yet ns/sub does --
    as a package, at ns/sub/__init__.py. The candidate that hits is the
    __init__.py completion, never the plain-module one."""
    art = _scan(tmp_path, {
        "src/ns/a.py": "import ns.sub\n",
        "src/ns/sub/__init__.py": "",
    })
    cov = art["coverage"]
    assert cov["imports_total"] == 1
    assert cov["imports_resolved"] == 0
    assert cov["imports_layout_defeated"] == 1


def test_a_javascript_importer_never_counts_even_when_a_same_named_python_file_exists(tmp_path):
    """A JavaScript importer's own extension (.js) picks neither of the
    two positional-resolver branches, so it can never contribute a
    candidate -- not even when a same-named Python file genuinely sits in
    the tree. Measured through the real loader (not guessed):
    imports_total reads 1 for this one-statement fixture."""
    art = _scan(tmp_path, {
        "src/app.js": "import helper from 'helper';\n",
        "lib/helper.py": "x = 1\n",
    })
    cov = art["coverage"]
    assert cov["imports_total"] == 1
    assert cov["imports_layout_defeated"] == 0


def test_an_upper_case_extension_still_counts(tmp_path):
    """Loose.JAVA (uppercase extension, measured admitted into the scan by
    the real loader) has no `package` statement, so its own root cannot be
    derived and its import of com.example.app.Helper is unresolved with
    reason importer_root_underivable -- eligible for the probe. The
    dispatch must lower-case the extension to recognize ".JAVA" as Java at
    all; Helper.java genuinely sits at the dotted path's completed layout,
    so the statement counts as layout-defeated."""
    art = _scan(tmp_path, {
        "Loose.JAVA": (
            "import com.example.app.Helper;\n"
            "public class Loose {}\n"
        ),
        "src/main/java/com/example/app/Helper.java": (
            "package com.example.app;\n"
            "public class Helper {}\n"
        ),
    })
    cov = art["coverage"]
    assert cov["imports_total"] == 1
    assert cov["imports_resolved"] == 0
    assert cov["imports_layout_defeated"] == 1
