"""ambitgraph/edges.py -- repo-LAYOUT import-edge lanes, the pins and
negative controls for sibling-script import resolution.

Four canonical repo shapes, one parametrized all-lanes harness, mirroring
the LAYOUTS-dict / shared-runner / @pytest.mark.parametrize shape
test_map_render_law.py already uses for its own per-fixture lanes:

  flat-scripts -- a flat folder of scripts with no __init__.py anywhere.
    derive_import_roots yields the manifest root ('') only; a flat folder
    derives no import root of its own. A bare sibling import (`import
    helper` from a neighboring script) resolves through the evidence
    ladder's OWN-DIRECTORY tier (i-b): the importer's own directory carries
    no __init__.py, so it is a script directory on its own sys.path[0], and
    the sibling module is a genuine neighbor there. The lane asserts the
    resolved edge outright.

  src-layout / package -- ordinary intra-package absolute imports, each
    resolving through the derived root exactly as the evidence ladder
    resolves them (test_import_roots.py sections 2 and 3). NEGATIVE
    CONTROLS: these resolve correctly and must stay resolved -- a change
    that teaches the engine to derive a root for a flat folder must not
    perturb a shape that has a working root.

  monorepo -- two independent package trees (backend/, frontend/), each
    deriving its own root; a file in one tree bare-imports a dotted name
    that exists only under the OTHER tree's root. NEGATIVE CONTROL: the
    evidence ladder's own position rule (test_import_roots.py section 3)
    already holds this rather than drawing a fabricated cross-tree
    edge -- a change that widens root derivation must not turn this held
    refusal into a guessed resolution.

Every lane goes through the REAL loader (build_inventory ->
build_symbols_artifact -> build_edges_artifact on a tmp_path repo), the
same discipline test_import_roots.py's own module docstring states and
test_import_resolution_rollup.py's `_scan` follows: a hand-built facts
dict never exercises production's reader.
"""
import pytest

from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory
from ambitgraph import edges, symbols


def _scan(tmp_path, files: dict) -> dict:
    root = tmp_path / "repo"
    root.mkdir()
    for relpath, content in files.items():
        p = root / relpath
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8", newline="\n")
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    sym_artifact = symbols.build_symbols_artifact(root, inv["manifest"], cfg)
    return edges.build_edges_artifact(root, sym_artifact, cfg)


def _rows(art, src_file):
    return [r for r in art["includes"] if r["src_file"] == src_file]


# ===========================================================================
# The four lanes -- each entry names its files, the one import statement's
# src_file, and the FULL row this lane pins (the same exact-dict-equality
# shape test_import_roots.py's own held-companion pins use).
# ===========================================================================

LAYOUTS = {
    # No __init__.py anywhere in the tree: derive_import_roots sees no
    # package at all, so it yields ('',) only. The bare sibling import
    # resolves through the OWN-DIRECTORY tier (i-b) -- scripts/ carries no
    # __init__.py, so it is a script directory on its own sys.path, and
    # scripts/helper.py is a genuine neighbor there: the row below is the
    # resolved edge, asserted outright.
    "flat-scripts": {
        "files": {
            "scripts/main.py": "import helper\n",
            "scripts/helper.py": "def do():\n    pass\n",
        },
        "src_file": "scripts/main.py",
        "expected": {
            "src_file": "scripts/main.py",
            "target_file": "scripts/helper.py",
            "kind": "import",
            "line": 1,
            "resolved": True,
        },
    },
    # NEGATIVE CONTROL. src/pkg/__init__.py makes "src" a derived root
    # (it contains a top-level package but is not one itself); the
    # importer sits under that root, so the evidence ladder's tier (ii)
    # resolves "pkg.mod" straight through it.
    "src-layout": {
        "files": {
            "src/pkg/__init__.py": "",
            "src/pkg/mod.py": "",
            "src/pkg/other.py": "import pkg.mod\n",
        },
        "src_file": "src/pkg/other.py",
        "expected": {
            "src_file": "src/pkg/other.py",
            "target_file": "src/pkg/mod.py",
            "kind": "import",
            "line": 1,
            "resolved": True,
        },
    },
    # NEGATIVE CONTROL. pkg/__init__.py sits at the manifest root, so
    # derive_import_roots yields ('',) alone (a top-level package adds no
    # root of its own); '' already carries "pkg", so tier (i) resolves
    # "pkg.a" directly -- no cross-root machinery involved at all.
    "package": {
        "files": {
            "pkg/__init__.py": "",
            "pkg/a.py": "",
            "pkg/b.py": "import pkg.a\n",
        },
        "src_file": "pkg/b.py",
        "expected": {
            "src_file": "pkg/b.py",
            "target_file": "pkg/a.py",
            "kind": "import",
            "line": 1,
            "resolved": True,
        },
    },
    # NEGATIVE CONTROL. Two independent trees each derive their own root
    # ("backend", "frontend"). backend/pkg/app.py bare-imports "pkg.ui",
    # which exists only under the frontend tree -- neither '' nor the
    # importer's own root ("backend") resolves it, and the ladder HOLDS
    # the single other-root hit rather than drawing a fabricated
    # cross-tree edge (measured: the held row keeps target_file in its
    # original dotted form, "pkg.ui", not the slash-joined path form a
    # resolved row would carry).
    "monorepo": {
        "files": {
            "backend/pkg/__init__.py": "",
            "backend/pkg/app.py": "import pkg.ui\n",
            "frontend/pkg/__init__.py": "",
            "frontend/pkg/ui.py": "",
        },
        "src_file": "backend/pkg/app.py",
        "expected": {
            "src_file": "backend/pkg/app.py",
            "target_file": "pkg.ui",
            "kind": "import",
            "line": 1,
            "resolved": False,
            "unresolved_reason": "cross_root_import_held",
        },
    },
}

LANE_PARAMS = [
    "flat-scripts",
    "src-layout",
    "package",
    "monorepo",
]


@pytest.mark.parametrize("lane", LANE_PARAMS)
def test_layout_lane_import_edge_pin(tmp_path, lane):
    spec = LAYOUTS[lane]
    art = _scan(tmp_path, spec["files"])
    rows = _rows(art, spec["src_file"])
    assert rows == [spec["expected"]]


# ===========================================================================
# The "not a package" condition -- the crux of the OWN-DIRECTORY tier (i-b).
# The tier fires ONLY when the importer's own directory carries no
# __init__.py of its own; the two controls below pin BOTH sides of that
# exact boundary, so a future widening (own-dir probe without the marker
# check) or narrowing (blocking a genuine script directory nested under a
# package) is caught.
# ===========================================================================

def test_within_package_bare_sibling_does_not_resolve_via_own_dir(tmp_path):
    """NEGATIVE CONTROL for the "not a package" condition. pkg/ IS a
    package (pkg/__init__.py), so pkg/main.py is a MODULE, not a script:
    Python 3 puts pkg's PARENT on sys.path, never pkg itself, so a bare
    `import helper` is an ABSOLUTE import that never finds pkg/helper.py --
    it would need `from . import helper`. The own-directory tier's marker
    check (pkg/__init__.py present) must BLOCK the fallback, and no derived
    root carries a bare top-level "helper" either, so the edge stays
    unresolved even though pkg/helper.py sits right beside the importer.
    Drops the marker check and this over-resolves into a false edge."""
    art = _scan(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/main.py": "import helper\n",
        "pkg/helper.py": "def do():\n    pass\n",
    })
    rows = _rows(art, "pkg/main.py")
    assert rows == [{
        "src_file": "pkg/main.py",
        "target_file": "helper",
        "kind": "import",
        "line": 1,
        "resolved": False,
    }]


def test_script_dir_nested_under_a_package_still_resolves_via_own_dir(tmp_path):
    """POSITIVE CONTROL for the "not a package" condition, the other side
    of the boundary. pkg/ is a package, but pkg/sub/ carries NO __init__.py
    of its own -- so pkg.sub is not an importable submodule and its files
    can only run as scripts, putting pkg/sub on their own sys.path. A bare
    `import helper` from pkg/sub/main.py therefore resolves to its genuine
    neighbor pkg/sub/helper.py. The marker check consults the OWN dir only
    (pkg/sub/__init__.py, absent -> tier fires), never the ancestor chain;
    a full-chain check would wrongly find pkg/__init__.py and block this
    genuine sibling."""
    art = _scan(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/sub/main.py": "import helper\n",
        "pkg/sub/helper.py": "def do():\n    pass\n",
    })
    rows = _rows(art, "pkg/sub/main.py")
    assert rows == [{
        "src_file": "pkg/sub/main.py",
        "target_file": "pkg/sub/helper.py",
        "kind": "import",
        "line": 1,
        "resolved": True,
    }]
