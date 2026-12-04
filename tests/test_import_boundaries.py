"""The mechanical wall guard between the engine and the ambit_map product
package. Two packages, one asymmetric wall:

  THE MAP WALL: ambit_map/ (the customer-facing product) may import ONLY
      itself and the standard library -- no ambitgraph, no other package,
      ever. It reads engine ARTIFACT FILES (results/symbols.json,
      results/edges.json) and drives the engine CLI as a subprocess
      (`ambit scan`), never engine code.
  THE MAP SEAM: ambitgraph/ may import ambit_map only inside the bodies
      of the function names SEAM_FUNCTIONS_BY_TARGET[MAP] itself lists
      (_cmd_map -- "the sanctioned lazy seam that makes `ambit map` the
      customer's literal command" -- and _cmd_mapllm, granted the
      identical seam), all in ambitgraph/cli.py, and nowhere else. The
      precedent is ambitgraph/cli.py's _cmd_gate, which imports
      gate_server inside its own body for the same reason -- an optional
      dependency that must not be reached when the parser is merely
      built. Only this one direction is sanctioned: ambit_map still never
      imports ambitgraph, as the map wall above says.

The rules live in tables (SEAM_FUNCTIONS_BY_TARGET, _FORBIDDEN_PAIRS,
_STDLIB_ONLY, _ABSOLUTE_WALL_PACKAGES and their messages) read when the
checker runs, so a copy of this module loaded with more entries in those
tables guards more packages with the same checker.

THE CHECKER IS A PURE FUNCTION OVER TEXT: violations(source, rel_path)
returns a list of "rel_path:LINE: plain-words message" strings, given
nothing but a file's source text and its repo-relative POSIX path. That is
what makes the self-test below possible -- it feeds the checker planted
string literals, not files on disk -- and it is what makes the guard
non-vacuous: a checker that always returns [] would pass every real-tree
test here too, so the self-test proves the checker actually CATCHES, not
merely that it returns empty.

A file that does not parse is a violation, never a silent skip: a file the
guard cannot read is a file the guard cannot police.

HONEST LIMIT (same posture as ambitgraph/gate_check.py toward disclosures):
this is a static check, and a determined author can dodge any static
check -- getattr on builtins, a byte-assembled name, a C extension. Its job
is to make silent drift and the obvious dodges impossible, and to make the
wall visible to every reader of the tree. Truth stays the reviewer's job.
Also: the sanctioned seam sanctions the import SITE, not what the caller
does with the result -- an import inside `_cmd_map` that binds the module
into a `global` is invisible to this checker from that point on, because
nothing after the import statement is a wall violation by this checker's
own definition. Narrower use of the seam is a review convention, not
something a static import checker can enforce.
"""
from __future__ import annotations

import ast
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

ENGINE = "ambitgraph"
MAP = "ambit_map"
DIALECTS = "ambit_map.dialects"
# the packages the real walk reads, each a top-level package pyproject distributes
PACKAGES = (ENGINE, MAP)

SEAM_FILE = "ambitgraph/cli.py"
# Per-target seam grants: each package the engine is allowed to import gets
# its OWN named set of function bodies, so widening one target's seam can
# never accidentally widen another's.
SEAM_FUNCTIONS_BY_TARGET = {
    # _cmd_mapllm is the SAME shape as _cmd_map's own seam, granted
    # separately so this set states, in the open, every function it holds.
    MAP: frozenset({"_cmd_map", "_cmd_mapllm"}),
}

# Packages that may import only the standard library and themselves, each
# with the refusal the checker prints.
_STDLIB_ONLY = {
    MAP: ("ambit_map imports the standard library only - it reads the "
          "engine's artifact files and drives the engine CLI as a "
          "subprocess, importing no company code (not ambitgraph)"),
}

# Directed pairs (importing package, imported package) refused outright,
# with no seam, each with the refusal the checker prints. Empty for the two
# packages above: the map wall and the map seam already say everything.
_FORBIDDEN_PAIRS: dict = {}

DYN_IMPORT_CALLEES = frozenset({
    "__import__", "import_module", "find_spec", "find_loader",
    "reload", "spec_from_file_location", "module_from_spec",
    "load_module", "exec_module", "run_module", "run_path",
    "resolve_name", "get_loader", "load_source", "load_compiled",
})

# The packages with an ABSOLUTE wall (no seam, ever): every dynamic import
# is flagged regardless of target, both sys.modules dodge spellings are
# flagged, and eval/exec are flagged. ambit_map is a product
# package reading artifact files and driving a subprocess, so it has no
# legitimate use for any of these.
_ABSOLUTE_WALL_PACKAGES = frozenset({MAP})

_DYN_IMPORT_MSG = {
    MAP: (
        "ambit_map may make no dynamic import at all - a product "
        "package that reads artifact files and drives the engine CLI as "
        "a subprocess has no legitimate need for one"),
}

_SYS_MODULES_MSG = {
    MAP: (
        "ambit_map may not reach into sys.modules - fishing an "
        "already-loaded module out of sys.modules is reaching across "
        "the wall without an import statement"),
}


def violations(source: str, rel_path: str) -> list:
    """Every wall violation in one file's source, as plain-words strings.

    Pure over its two arguments: no filesystem access, no globals mutated.
    rel_path is repo-relative POSIX, e.g. "ambitgraph/cli.py"; the package
    is its first path segment.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        line = exc.lineno or 1
        return [f"{rel_path}:{line}: this file does not parse, "
                "so the wall cannot be checked in it"]

    package = rel_path.split("/", 1)[0]
    out: list = []

    # Alias pre-pass: a flat, file-wide (not scope-aware -- matching this
    # checker's existing posture of pattern-matching over the whole tree
    # rather than doing real name-binding analysis) map of local name ->
    # canonical name, so a one-hop rename ("import X as Y", "from mod
    # import X as Y", "Y = X") does not defeat the dynamic-import /
    # sys.modules / eval-exec checks below.
    aliases: dict = {}
    for anode in ast.walk(tree):
        if isinstance(anode, ast.Import):
            for alias in anode.names:
                if alias.asname:
                    aliases[alias.asname] = alias.name.split(".", 1)[0]
        elif isinstance(anode, ast.ImportFrom):
            for alias in anode.names:
                if alias.asname:
                    aliases[alias.asname] = alias.name
        elif isinstance(anode, ast.Assign) and isinstance(anode.value, ast.Name):
            for target in anode.targets:
                if isinstance(target, ast.Name):
                    aliases[target.id] = anode.value.id

    def resolve(name: str) -> str:
        seen: set = set()
        while name in aliases and name not in seen:
            seen.add(name)
            name = aliases[name]
        return name

    def is_seam(chain, in_class, target_top) -> bool:
        allowed = SEAM_FUNCTIONS_BY_TARGET.get(target_top)
        return (allowed is not None and rel_path == SEAM_FILE
                and len(chain) == 1 and chain[0] in allowed
                and not in_class)

    def rule_message(target_top, chain, in_class):
        """Return the refusal for one import at this site, or None when the wall allows it.
        Logic: three tables are consulted in order -- the engine's seam
        grants (a granted target is allowed only inside a granted
        function), the refused pairs, then the stdlib-only packages.

        @param target_top: the imported module's top-level package (str)
        @param chain: the names of the functions enclosing the import, outermost first (list of str)
        @param in_class: whether a class body encloses the import (bool)
        @return: the refusal's plain words, or None when the import is allowed (str or None)
        """
        if package == ENGINE and target_top in SEAM_FUNCTIONS_BY_TARGET:
            if is_seam(chain, in_class, target_top):
                return None
            # built from the grant itself, so widening a grant can never
            # leave this message naming a stale, narrower set of names
            names = " or ".join(sorted(SEAM_FUNCTIONS_BY_TARGET[target_top]))
            return (f"ambitgraph may import {target_top} only inside "
                     f"{names} in ambitgraph/cli.py")
        if (package, target_top) in _FORBIDDEN_PAIRS:
            return _FORBIDDEN_PAIRS[(package, target_top)]
        if (package in _STDLIB_ONLY and target_top != package
                and target_top not in sys.stdlib_module_names):
            return _STDLIB_ONLY[package]
        return None

    def check_static(top, node, chain, in_class):
        msg = rule_message(top, chain, in_class)
        if msg:
            out.append(f"{rel_path}:{node.lineno}: {msg}")

    def check_dynamic(node, chain, in_class):
        # An absolute-wall package may make no dynamic import at all,
        # constant target or not -- it has no legitimate need for one, and
        # this closes the string-dodge on the directions where the wall is
        # absolute.
        if package in _ABSOLUTE_WALL_PACKAGES:
            out.append(f"{rel_path}:{node.lineno}: {_DYN_IMPORT_MSG[package]}")
            return
        # Every other package: a readable constant target is checked like a
        # static import, an unreadable target is flagged.
        args = node.args
        if (args and isinstance(args[0], ast.Constant)
                and isinstance(args[0].value, str)):
            top = args[0].value.split(".", 1)[0]
            check_static(top, node, chain, in_class)
        else:
            out.append(f"{rel_path}:{node.lineno}: "
                        "the guard cannot read this import target")

    def visit(node, chain, in_class):
        if isinstance(node, ast.Import):
            for alias in node.names:
                check_static(alias.name.split(".", 1)[0], node, chain, in_class)
        elif isinstance(node, ast.ImportFrom):
            if not node.level:  # absolute import; relative (level>0) can
                                 # never cross a wall, so it is always allowed
                if node.module:
                    check_static(node.module.split(".", 1)[0], node, chain, in_class)
                # the "from sys import modules" spelling
                if package in _ABSOLUTE_WALL_PACKAGES and node.module == "sys":
                    for alias in node.names:
                        if alias.name == "modules":
                            out.append(f"{rel_path}:{node.lineno}: {_SYS_MODULES_MSG[package]}")
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name):
                resolved = resolve(func.id)
                if resolved in DYN_IMPORT_CALLEES:
                    check_dynamic(node, chain, in_class)
                elif resolved in ("eval", "exec") and package in _ABSOLUTE_WALL_PACKAGES:
                    # eval/exec: belt and braces on the absolute wall (covers a
                    # plain-assignment alias like "_e = eval" too, via
                    # resolve() above)
                    out.append(f"{rel_path}:{node.lineno}: "
                                f"{package} may not eval or exec — a string can "
                                f"smuggle an import across the wall")
            elif isinstance(func, ast.Attribute):
                if func.attr in DYN_IMPORT_CALLEES:
                    check_dynamic(node, chain, in_class)
                elif func.attr in ("eval", "exec") and package in _ABSOLUTE_WALL_PACKAGES:
                    # eval/exec, the attribute spelling ("builtins.exec(...)")
                    out.append(f"{rel_path}:{node.lineno}: "
                                f"{package} may not eval or exec — a string can "
                                f"smuggle an import across the wall")
        elif isinstance(node, ast.Attribute):
            # the "sys.modules" attribute spelling (bare, subscripted,
            # assigned -- wherever the attribute expression itself occurs),
            # resolved through any "import sys as X" alias
            if (package in _ABSOLUTE_WALL_PACKAGES and node.attr == "modules"
                    and isinstance(node.value, ast.Name)
                    and resolve(node.value.id) == "sys"):
                out.append(f"{rel_path}:{node.lineno}: {_SYS_MODULES_MSG[package]}")

        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            child_chain = chain + [node.name]
        else:
            child_chain = chain
        child_in_class = True if isinstance(node, ast.ClassDef) else in_class

        for child in ast.iter_child_nodes(node):
            visit(child, child_chain, child_in_class)

    visit(tree, [], False)
    return out


def _walk() -> list:
    """Sorted glob of every .py file in the PACKAGES, POSIX rel paths, in
    PACKAGES order. A missing package directory contributes nothing rather
    than raising -- the non-vacuity test is what catches that emptiness."""
    found = []
    for pkg in PACKAGES:
        pkg_dir = ROOT / pkg
        if not pkg_dir.is_dir():
            continue
        for path in sorted(pkg_dir.rglob("*.py")):
            found.append(path.relative_to(ROOT).as_posix())
    return found


# ---------------------------------------------------------------------------
# The self-test: proves the checker CATCHES, not merely that it returns [].
# Each planted source is a short literal string fed straight to violations().
# ---------------------------------------------------------------------------

def test_self_test_module_level_from_import_in_cli_is_not_the_seam():
    src = "from ambit_map import cli\n"
    assert len(violations(src, "ambitgraph/cli.py")) == 1


def test_self_test_import_inside_wrong_function_name_in_cli_is_caught():
    src = (
        "def _cmd_scan(args):\n"
        "    from ambit_map import cli\n"
        "    return cli\n")
    assert len(violations(src, "ambitgraph/cli.py")) == 1


def test_self_test_import_inside_cmd_map_in_wrong_file_is_caught():
    src = (
        "def _cmd_map(args):\n"
        "    from ambit_map import cli\n"
        "    return cli\n")
    assert len(violations(src, "ambitgraph/doctor.py")) == 1


def test_self_test_import_inside_nested_helper_is_caught_chain_length_two():
    src = (
        "def _cmd_map(args):\n"
        "    def _helper():\n"
        "        from ambit_map import cli\n"
        "        return cli\n"
        "    return _helper()\n")
    assert len(violations(src, "ambitgraph/cli.py")) == 1


def test_self_test_engine_eval_and_exec_are_not_flagged_by_the_absolute_wall_rule():
    # The eval/exec rule applies to absolute-wall packages only; the engine may eval/exec
    # freely as far as this checker is concerned.
    src = 'eval("1 + 1")\n'
    assert violations(src, "ambitgraph/report.py") == []


def test_self_test_engine_dynamic_import_of_a_non_constant_target_is_caught():
    src = (
        "import importlib\n"
        "name = _pick_name()\n"
        "importlib.import_module(name)\n")
    assert len(violations(src, "ambitgraph/report.py")) == 1


def test_self_test_clean_engine_source_is_not_caught():
    src = (
        "import json\n"
        "from .config import ScanConfig\n")
    assert violations(src, "ambitgraph/report.py") == []


def test_self_test_map_importing_the_engine_at_module_level_is_caught():
    src = "import ambitgraph\n"
    assert len(violations(src, "ambit_map/app.py")) == 1


def test_self_test_map_importing_a_third_party_package_is_caught():
    src = "import yaml\n"
    assert len(violations(src, "ambit_map/app.py")) == 1


def test_self_test_map_importing_stdlib_is_not_caught():
    src = "import json\nimport pathlib\n"
    assert violations(src, "ambit_map/app.py") == []


def test_self_test_map_relative_import_is_allowed():
    src = "from .render import draw\n"
    assert violations(src, "ambit_map/app.py") == []


def test_self_test_map_dynamic_import_via_dunder_import_is_caught():
    src = '__import__("ambitgraph")\n'
    assert len(violations(src, "ambit_map/app.py")) >= 1


def test_self_test_map_dynamic_import_via_import_module_is_caught():
    # The dynamic-import rule on ambit_map is absolute -- even a stdlib-looking dynamic import
    # target is flagged.
    src = (
        "import importlib\n"
        'importlib.import_module("json")\n')
    assert len(violations(src, "ambit_map/app.py")) >= 1


def test_self_test_map_from_sys_import_modules_spelling_is_caught():
    src = "from sys import modules\n"
    assert len(violations(src, "ambit_map/app.py")) == 1


def test_self_test_map_sys_modules_attribute_spelling_is_caught():
    src = (
        "import sys\n"
        'engine = sys.modules["ambitgraph"]\n')
    assert len(violations(src, "ambit_map/app.py")) >= 1


def test_self_test_map_eval_is_caught():
    src = 'eval("import ambitgraph")\n'
    assert len(violations(src, "ambit_map/app.py")) == 1


def test_self_test_map_exec_is_caught():
    src = 'exec("import ambitgraph")\n'
    assert len(violations(src, "ambit_map/app.py")) == 1


def test_self_test_map_import_module_alias_dodge_is_caught():
    # An asname on the ImportFrom is a one-letter dodge around the
    # DYN_IMPORT_CALLEES Name check: "from importlib import import_module
    # as _i" then "_i(...)" must still be flagged.
    src = (
        "from importlib import import_module as _i\n"
        '_i("ambitgraph")\n')
    assert len(violations(src, "ambit_map/app.py")) >= 1


def test_self_test_map_sys_as_alias_dodge_is_caught():
    # The sys.modules attribute branch must not hard-code node.value.id == "sys";
    # "import sys as _s" then "_s.modules[...]" must still be flagged.
    src = (
        "import sys as _s\n"
        'engine = _s.modules["ambitgraph"]\n')
    assert len(violations(src, "ambit_map/app.py")) >= 1


def test_self_test_map_pkgutil_resolve_name_is_caught():
    # A real stdlib dynamic-import spelling absent from DYN_IMPORT_CALLEES.
    src = (
        "import pkgutil\n"
        'pkgutil.resolve_name("ambitgraph.gate:go")\n')
    assert len(violations(src, "ambit_map/app.py")) >= 1


def test_self_test_map_eval_assigned_to_a_new_name_is_caught():
    # "_e = eval" then "_e(...)" -- a plain-assignment alias, not an
    # import, so the eval ast.Name check on "eval" literally never fires.
    src = (
        "_e = eval\n"
        '_e("import ambitgraph")\n')
    assert len(violations(src, "ambit_map/app.py")) == 1


def test_self_test_map_builtins_exec_attribute_form_is_caught():
    # The eval/exec rule must match ast.Name callees ("exec(...)") and also the
    # attribute spelling "builtins.exec(...)".
    src = (
        "import builtins\n"
        'builtins.exec("import ambitgraph")\n')
    assert len(violations(src, "ambit_map/app.py")) == 1


def test_self_test_engine_importing_map_at_module_level_is_caught():
    src = "import ambit_map\n"
    assert len(violations(src, "ambitgraph/report.py")) == 1


def test_self_test_engine_importing_map_inside_cmd_map_is_now_the_sanctioned_seam():
    # _cmd_map, at the top level of ambitgraph/cli.py, is a sanctioned
    # import site for ambitgraph -> ambit_map.
    src = (
        "def _cmd_map(args):\n"
        "    from ambit_map import cli\n"
        "    return cli\n")
    assert violations(src, "ambitgraph/cli.py") == []


def test_self_test_map_import_inside_a_class_method_named_cmd_map_is_caught():
    # The seam sanctions a top-level FUNCTION body, never a method.
    src = (
        "class Runner:\n"
        "    def _cmd_map(self, args):\n"
        "        from ambit_map import cli\n"
        "        return cli\n")
    assert len(violations(src, "ambitgraph/cli.py")) == 1


def test_self_test_engine_importing_map_inside_cmd_mapllm_is_the_sanctioned_seam():
    # _cmd_mapllm is granted the SAME seam _cmd_map holds, so `ambit
    # mapllm`'s own lazy `from ambit_map import mapllm` inside its body is
    # sanctioned, not caught.
    src = (
        "def _cmd_mapllm(args):\n"
        "    from ambit_map import mapllm\n"
        "    return mapllm\n")
    assert violations(src, "ambitgraph/cli.py") == []


def test_self_test_unparseable_source_is_a_violation_not_a_skip():
    result = violations("def broken(:\n", "ambitgraph/report.py")
    assert len(result) == 1
    assert "does not parse" in result[0]


# ---------------------------------------------------------------------------
# SEAM PIN: widening a seam has to change a test that says out loud what
# the seam is.
# ---------------------------------------------------------------------------

def test_the_sanctioned_seam_is_exactly_these_names_per_target():
    # This pin exists to force any widening of a grant to be an edit made
    # in the open, here.
    assert SEAM_FUNCTIONS_BY_TARGET == {
        MAP: frozenset({"_cmd_map", "_cmd_mapllm"}),
    }
    assert SEAM_FILE == "ambitgraph/cli.py"


# ---------------------------------------------------------------------------
# The real walk. Scope is the PACKAGES only -- tests/ and tools/ are not
# shipped and may import anything.
# ---------------------------------------------------------------------------

def test_the_wall_holds_in_the_real_tree():
    all_violations = []
    for rel in _walk():
        source = (ROOT / rel).read_text(encoding="utf-8")
        all_violations.extend(violations(source, rel))
    assert all_violations == [], "\n".join(all_violations)


def test_the_walk_actually_reaches_the_files():
    # the changelog-guard lesson: a bad glob that finds nothing must fail
    # HERE rather than pass silently upstairs by walking zero files.
    walked = _walk()
    for expected in (
            "ambitgraph/cli.py", "ambitgraph/gate.py",
            "ambit_map/__init__.py"):
        assert expected in walked, f"the walk never reached {expected}"
    assert len(walked) >= 30, (
        f"only found {len(walked)} files - the walk looks broken")


# ---------------------------------------------------------------------------
# Packaging -- the exact list pyproject distributes.
# ---------------------------------------------------------------------------

def test_pyproject_lists_exactly_the_public_packages():
    # An exact-list compare: a package or subpackage joins or leaves the
    # wheel only by a named edit here. ambit_map.dialects is ambit_map's
    # first subpackage; ambitgraph.omniscient_next holds the UrCode
    # screen's view modules, wiring and stylesheet.
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert data["tool"]["setuptools"]["packages"] == [
        ENGINE, "ambitgraph.omniscient_next", MAP, DIALECTS]


# ---------------------------------------------------------------------------
# Packaging drift guards -- setuptools treats an explicit `packages` list
# as EXACT, not discovered: the day any package grows a subdirectory, the
# wheel silently drops it unless that subpackage is added to the list by
# hand. Same silent-drop shape for non-.py assets and package-data. Both
# guards are pure functions over plain lists/dicts first (so the gap is
# provable without planting real files in the tree), then
# wired to the real tree.
# ---------------------------------------------------------------------------

def _missing_packages(discovered: list, declared: list) -> list:
    """Package dirs that exist on disk but are absent from the declared
    `packages` list -- these silently do not ship."""
    declared_set = set(declared)
    return [p for p in discovered if p not in declared_set]


def test_self_test_missing_packages_helper_catches_an_undeclared_subpackage():
    discovered = ["ambitgraph", "ambit_map", "ambit_map.web"]
    declared = ["ambitgraph", "ambit_map"]
    assert _missing_packages(discovered, declared) == ["ambit_map.web"]


def test_self_test_missing_packages_helper_is_clean_when_everything_is_declared():
    discovered = ["ambitgraph", "ambit_map"]
    declared = ["ambitgraph", "ambit_map"]
    assert _missing_packages(discovered, declared) == []


def _discover_package_dirs() -> list:
    """Every directory under ROOT that holds an __init__.py, as a dotted
    name relative to ROOT, skipping trees that are never shipped (tests,
    tools, evidence, build/dist/venv artifacts, dotfiles)."""
    skip = {"tests", "tools", "build", "dist", ".git", ".venv", "venv",
            "__pycache__", "node_modules"}
    found = []
    for init in sorted(ROOT.rglob("__init__.py")):
        parts = init.relative_to(ROOT).parent.parts
        if not parts or parts[0] in skip or parts[0].endswith(".egg-info"):
            continue
        if any(p.startswith(".") for p in parts):
            continue
        found.append(".".join(parts))
    return found


def test_pyproject_packages_list_covers_every_package_directory():
    # The day ambit_map (or any package) grows a subpackage,
    # THIS fails loudly instead of the wheel silently dropping it.
    # The guard reads the directories beneath the declared top-level
    # packages: a top-level directory pyproject does not list is kept out of
    # the wheel on purpose, and the top-level list itself is pinned exactly
    # by test_pyproject_lists_exactly_the_public_packages.
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    declared = data["tool"]["setuptools"]["packages"]
    tops = {name.split(".")[0] for name in declared}
    beneath = [name for name in _discover_package_dirs() if name.split(".")[0] in tops]
    missing = _missing_packages(beneath, declared)
    assert missing == [], (
        "these package directories exist on disk but are not listed in "
        f"[tool.setuptools] packages, so they will not ship: {missing}")


def _uncovered_assets(discovered_files: list, package_data: dict) -> list:
    """(package, filename) pairs for non-.py files that pyproject's
    package-data does not mention for that package -- these silently do
    not ship either."""
    import fnmatch
    out = []
    for pkg, fname in discovered_files:
        patterns = package_data.get(pkg, [])
        if not any(fnmatch.fnmatch(fname, pat) for pat in patterns):
            out.append((pkg, fname))
    return out


def test_self_test_uncovered_assets_helper_catches_an_unlisted_file():
    discovered = [("ambit_map", "index.html")]
    package_data = {"ambitgraph": ["WALKTHROUGH.md"]}
    assert _uncovered_assets(discovered, package_data) == [("ambit_map", "index.html")]


def test_self_test_uncovered_assets_helper_is_clean_when_covered():
    discovered = [("ambitgraph", "WALKTHROUGH.md")]
    package_data = {"ambitgraph": ["WALKTHROUGH.md"]}
    assert _uncovered_assets(discovered, package_data) == []


def _discover_package_assets() -> list:
    """Every non-.py file inside a package directory (skipping __pycache__
    and dotfiles), as (owning package, filename) pairs. The owner is the
    LONGEST pyproject-declared package whose directory holds the file --
    setuptools' own model: package-data keys are per-package, so an asset
    in a declared subpackage ships under the SUBPACKAGE's key, and an
    owner read off the top-level package alone would red on entries the
    build honours (omniscient_next's assets
    ship via the "ambitgraph.omniscient_next" key). Assets sitting
    DIRECTLY inside their owning package are the entire population of the tree;
    anything deeper fails loudly below instead of this census guessing
    how fnmatch depth differs from setuptools' glob."""
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    declared = set(data["tool"]["setuptools"]["packages"])
    out = []
    for pkg in PACKAGES:
        pkg_dir = ROOT / pkg
        if not pkg_dir.is_dir():
            continue
        for path in sorted(pkg_dir.rglob("*")):
            if path.is_dir() or path.suffix == ".py":
                continue
            if "__pycache__" in path.parts or path.name.startswith("."):
                continue
            parent = ".".join(path.relative_to(ROOT).parent.parts)
            owner = parent
            while owner not in declared and owner != pkg:
                owner = owner.rpartition(".")[0]
            assert parent == owner, (
                f"{path.relative_to(ROOT).as_posix()} sits in a directory "
                f"({parent}) that is not itself the owning package "
                f"({owner}) -- this census models only assets DIRECTLY "
                "inside their owning declared package (the whole "
                "population today); teach it setuptools' real glob depth "
                "semantics before trusting any match at this depth")
            out.append((owner, path.name))
    return out


def test_pyproject_package_data_covers_every_non_py_file():
    # Second half of the same gap: a customer-facing package's HTML/JS/CSS
    # is exactly as silently droppable as an undeclared subpackage.
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    package_data = data["tool"]["setuptools"].get("package-data", {})
    uncovered = _uncovered_assets(_discover_package_assets(), package_data)
    assert uncovered == [], (
        "these files exist inside a shipped package but are not listed in "
        f"[tool.setuptools.package-data], so they will not ship: {uncovered}")


# ---------------------------------------------------------------------------
# ambit_map's package file: shape only, no logic, no imports.
# ---------------------------------------------------------------------------

def test_the_map_stub_is_still_a_stub_with_no_imports():
    path = ROOT / "ambit_map" / "__init__.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    assert len(tree.body) == 1
    node = tree.body[0]
    assert isinstance(node, ast.Expr)
    assert isinstance(node.value, ast.Constant)
    assert isinstance(node.value.value, str)
    for n in ast.walk(tree):
        assert not isinstance(n, (ast.Import, ast.ImportFrom))


# ---------------------------------------------------------------------------
# Engine-ships-alone, proven in a child process: not merely that the engine
# SURVIVES the Map being refused, but that it never even asks for it while
# merely building the CLI parser.
# ---------------------------------------------------------------------------

def test_the_engine_never_reaches_for_the_map():
    snippet = (
        "import sys\n"
        "attempts = []\n"
        "class Refuser:\n"
        "    def find_spec(self, fullname, path=None, target=None):\n"
        "        if fullname == \"ambit_map\" or fullname.startswith(\"ambit_map.\"):\n"
        "            attempts.append(fullname)\n"
        "            raise ImportError(\"refused by the engine-ships-alone proof\")\n"
        "        return None\n"
        "sys.meta_path.insert(0, Refuser())\n"
        "import ambitgraph.cli as c\n"
        "p = c.build_parser()\n"
        "assert attempts == [], attempts\n"
        "assert \"ambit_map\" not in sys.modules\n"
        "assert p is not None\n"
        "print(\"ENGINE-ALONE-OK\")\n")
    result = subprocess.run(
        [sys.executable, "-c", snippet],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=120)
    combined = result.stdout + result.stderr
    assert result.returncode == 0, combined
    assert "ENGINE-ALONE-OK" in result.stdout, combined


def test_the_wall_guards_exactly_the_packages_the_project_distributes():
    """The wall's package table names the same top-level packages pyproject distributes, no more and no fewer."""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    # each distributed package's first dotted component, so a subpackage counts as its top-level package
    distributed = {name.split(".")[0] for name in project["tool"]["setuptools"]["packages"]}
    assert set(PACKAGES) == distributed
