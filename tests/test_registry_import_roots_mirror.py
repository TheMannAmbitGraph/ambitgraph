"""ambit_map/registry.py's derive_py_import_roots / resolve_py_module_spec are
a declared BY-VALUE mirror of ambitgraph/edges.py's own derive_import_roots
/ _resolve_python_import -- `ambit_map` imports no `ambitgraph` (its own
import wall), so the two copies are maintained independently and CAN drift.
This file imports BOTH sides and asserts behavioral equality on a shared
fixture set, so a future edit to one side that forgets the other fails the
build here rather than silently bringing back the class of bug the mirror
guards against (the map lane resolving absolute Python specs from the manifest
root alone while edges.json's own coverage.python_import_roots already
names the real roots the SAME scan tried).

The demotion ladder (only '' and the importer's own root DRAW;
any other resolution is HELD) applies to BOTH sides identically -- the
fixtures below include its cases (a single other root, and two-or-more)
so a future edit that re-adds the demoted tier to only one side fails
here too."""
from ambitgraph import edges
from ambit_map import registry as reg

# Each fixture: (known_uids, importer_uid, [absolute specs to try]).
_FIXTURES = [
    ({"backend/app/__init__.py", "backend/app/db.py", "backend/app/main.py",
      "backend/tests/conftest.py"},
     "backend/tests/conftest.py", ["app", "app.db", "app.main", "nope"]),
    ({"src/app/__init__.py", "src/app/main.py"},
     "src/tests/conftest.py", ["app", "app.main"]),
    ({"app.py", "lib/util.py"},
     "app.py", ["lib", "lib.util", "os"]),
    # '' wins when it resolves -- nothing is refused.
    ({"pkg/__init__.py", "pkg/mod.py", "backend/pkg/__init__.py",
      "importer.py"},
     "importer.py", ["pkg", "pkg.mod"]),
    # The importer's own root wins over another resolving root.
    ({"backend/pkg/__init__.py", "other/pkg/__init__.py",
      "backend/tests/conftest.py"},
     "backend/tests/conftest.py", ["pkg"]),
    # Two OTHER roots, neither the importer's own -- HELD on both sides.
    ({"backend/pkg/__init__.py", "other/pkg/__init__.py", "importer.py"},
     "importer.py", ["pkg"]),
    # A SINGLE other root, unique but position-free -- HELD on both sides
    # (the demotion makes it held rather than drawn).
    ({"backend/pkg/__init__.py", "other/unrelated/__init__.py", "importer.py"},
     "importer.py", ["pkg"]),
    # A directory nested two levels inside a real package is not a
    # root -- the stdlib-colliding "six" stays unresolved on both sides.
    ({"mypkg/__init__.py", "mypkg/internal/six/__init__.py", "mypkg/core.py"},
     "mypkg/core.py", ["six", "six.py"]),
]


def test_derive_roots_mirror_matches_engine_on_shared_fixtures():
    for known, _importer, _specs in _FIXTURES:
        assert edges.derive_import_roots(known) == reg.derive_py_import_roots(known), known


def test_resolve_absolute_spec_mirror_matches_engine_on_shared_fixtures():
    for known, importer, specs in _FIXTURES:
        for spec in specs:
            engine = edges._resolve_python_import("", spec, importer, known)
            mirror = reg.resolve_py_module_spec(spec, importer, frozenset(known))
            assert engine == mirror, (known, importer, spec)


# ===========================================================================
# The three-way check -- cross-root held, own-root drawn, '' drawn --
# asserted directly on BOTH sides, not just via the equality sweep above.
# ===========================================================================

def test_r9_cross_root_held_on_both_sides():
    """Neither '' nor the importer's own root resolves; exactly one OTHER
    root does -- both sides HOLD it rather than draw it."""
    known = {"backend/pkg/__init__.py", "other/unrelated/__init__.py",
             "importer.py"}
    assert edges._resolve_python_import("", "pkg", "importer.py", known) \
        == ("pkg", False)
    assert reg.resolve_py_module_spec("pkg", "importer.py", frozenset(known)) \
        == ("pkg", False)


def test_r9_own_root_still_drawn_on_both_sides():
    """The importer's own derived root resolving still draws, even with
    another root also resolving -- only tiers with NO position evidence
    are demoted, never this one."""
    known = {"backend/pkg/__init__.py", "other/pkg/__init__.py",
             "backend/tests/conftest.py"}
    assert edges._resolve_python_import(
        "", "pkg", "backend/tests/conftest.py", known) \
        == ("backend/pkg/__init__.py", True)
    assert reg.resolve_py_module_spec(
        "pkg", "backend/tests/conftest.py", frozenset(known)) \
        == ("backend/pkg/__init__.py", True)


def test_r9_empty_string_root_still_drawn_on_both_sides():
    """'' resolving still wins outright, unaffected by the demotion -- the
    byte-identity guarantee is untouched by the cross-root tier's
    demotion."""
    known = {"pkg/__init__.py", "backend/pkg/__init__.py", "importer.py"}
    assert edges._resolve_python_import("", "pkg", "importer.py", known) \
        == ("pkg/__init__.py", True)
    assert reg.resolve_py_module_spec("pkg", "importer.py", frozenset(known)) \
        == ("pkg/__init__.py", True)
