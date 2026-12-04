"""Python calls written as module.name() resolve to the module file the
calling file imported, through that file's own import statements; every
other receiver is left untraced, because a call shown under the wrong
function is worse than a call not shown.

Driven through the real pipeline; expectations are about edges.json.
"""
import json

import pytest

from ambitgraph.config import ScanConfig
from ambitgraph.pipeline import advance


@pytest.fixture
def attribute_edges(tmp_path, no_git):
    """Scan a package whose callers reach pkg/mod.py's compute() through
    every import shape, plus receivers that must not resolve; return
    edges.json."""
    files = {
        "pkg/__init__.py": "",
        "pkg/mod.py": ("def compute():\n    return 1\n\n\n"
                       "def run():\n    return 2\n\n\n"
                       "class Widget:\n    pass\n"),
        "pkg/other.py": "def compute():\n    return 3\n",
        "plain.py": "import pkg.mod\n\n\ndef go():\n    return pkg.mod.compute()\n",
        "aliased.py": ("import pkg.mod as m\n\n\n"
                       "def go():\n    m.compute()\n    return m.compute()\n"),
        "fromimport.py": ("from pkg import mod\n\n\n"
                          "def go():\n    return mod.compute()\n"),
        "pkg/sibling.py": ("from . import mod\n\n\n"
                           "def go():\n    return mod.compute()\n"),
        "objects.py": ("import pkg.mod\n\n\n"
                       "def go(obj):\n    obj.compute()\n"
                       "    return self_like.compute()\n"),
        "shadowed.py": ("import pkg.mod as m\n\n\n"
                        "def go(m):\n    return m.compute()\n"),
        "external.py": ("import os\n\n\n"
                        "def go():\n    return os.getcwd()\n"),
        "chained.py": ("import pkg.mod as m\n\n\n"
                       "def go():\n    return m.Widget().compute()\n"),
        "short.py": ("import pkg.mod as m\n\n\n"
                     "def go():\n    return m.run()\n"),
    }
    repo = tmp_path / "repo"
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8")
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out)
    return json.loads((out / "results" / "edges.json")
                      .read_text(encoding="utf-8"))


def _split(edges: dict, caller: str, callee: str):
    """The sites_by_symbol of the one row from caller to callee, or None
    when no such row exists."""
    for row in edges["calls"]:
        if row["caller_unit"] == caller and row["callee_unit"] == callee:
            return row["sites_by_symbol"]
    return None


@pytest.mark.parametrize("caller, sites", [
    ("plain.py", 1),
    ("aliased.py", 2),
    ("fromimport.py", 1),
    ("pkg/sibling.py", 1),
])
def test_a_module_attribute_call_lands_on_the_imported_module(
        attribute_edges, caller, sites):
    """import pkg.mod; pkg.mod.compute() -- import pkg.mod as m;
    m.compute() -- from pkg import mod; mod.compute() -- from . import mod;
    mod.compute(): each resolves to pkg/mod.py under compute, even though
    pkg/other.py also defines compute, because the import names the file."""
    assert _split(attribute_edges, caller, "pkg/mod.py") == {"compute": sites}
    assert _split(attribute_edges, caller, "pkg/other.py") is None


@pytest.mark.parametrize("caller", [
    "objects.py", "shadowed.py", "external.py", "short.py"])
def test_a_receiver_that_is_not_a_repo_module_binding_draws_nothing(
        attribute_edges, caller):
    """A parameter or unbound name as receiver, an import the file's own
    parameter shadows, a module outside the repository, and a name shorter
    than the tracing bound draw no call row."""
    assert [row for row in attribute_edges["calls"]
            if row["caller_unit"] == caller] == []


def test_a_call_on_a_calls_result_is_not_traced(attribute_edges):
    """m.Widget().compute(): the class call m.Widget() lands on the class
    in pkg/mod.py, and .compute() on its result is not traced, so compute
    gets no site from chained.py."""
    assert _split(attribute_edges, "chained.py", "pkg/mod.py") == {"Widget": 1}


def _scan(tmp_path, files: dict) -> dict:
    """Write `files` into a fresh repo, scan it, and return edges.json."""
    repo = tmp_path / "shape-repo"
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8")
    out = tmp_path / "shape-out"
    advance(repo, ScanConfig(), out)
    return json.loads((out / "results" / "edges.json")
                      .read_text(encoding="utf-8"))


def _rows_from(edges: dict, caller: str) -> dict:
    """callee_unit -> sites_by_symbol for every row out of `caller`."""
    return {row["callee_unit"]: row["sites_by_symbol"]
            for row in edges["calls"] if row["caller_unit"] == caller}


def test_a_single_segment_module_import_resolves(tmp_path, no_git):
    """import util; util.compute() lands on util.py."""
    edges = _scan(tmp_path, {
        "util.py": "def compute():\n    return 1\n",
        "use.py": "import util\n\n\ndef go():\n    return util.compute()\n",
    })
    assert _rows_from(edges, "use.py") == {"util.py": {"compute": 1}}


def test_a_dotted_chain_resolves_by_the_longest_imported_prefix(
        tmp_path, no_git):
    """With import a and import a.b, a.b.compute() lands on a/b.py and
    a.measure() on a/__init__.py; a.c.compute() names a submodule this
    file never imported, so it is refused and counted."""
    edges = _scan(tmp_path, {
        "a/__init__.py": "def measure():\n    return 0\n",
        "a/b.py": "def compute():\n    return 1\n",
        "a/c.py": "def compute():\n    return 2\n",
        "use.py": ("import a\nimport a.b\n\n\n"
                   "def go():\n    a.b.compute()\n    a.measure()\n"
                   "    return a.c.compute()\n"),
    })
    assert _rows_from(edges, "use.py") == {
        "a/b.py": {"compute": 1}, "a/__init__.py": {"measure": 1}}
    assert edges["coverage"]["py_attr_submodule_not_imported"] == 1


def test_from_package_import_prefers_the_packages_own_attribute(
        tmp_path, no_git):
    """from pkg import mod returns pkg's own attribute when pkg/__init__.py
    binds mod; the call is refused rather than sent to pkg/mod.py, and
    counted."""
    edges = _scan(tmp_path, {
        "pkg/__init__.py": "mod = None\n",
        "pkg/mod.py": "def compute():\n    return 1\n",
        "use.py": "from pkg import mod\n\n\ndef go():\n    return mod.compute()\n",
    })
    assert _rows_from(edges, "use.py") == {}
    assert edges["coverage"]["py_attr_package_attribute_shadows_module"] == 1


def test_a_module_and_a_package_of_one_name_refuse(tmp_path, no_git):
    """pkg/mod.py and pkg/mod/__init__.py both exist, so which file
    `from pkg import mod` names is not decidable from the tree; refused
    and counted."""
    edges = _scan(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/mod.py": "def compute():\n    return 1\n",
        "pkg/mod/__init__.py": "def compute():\n    return 2\n",
        "use.py": "from pkg import mod\n\n\ndef go():\n    return mod.compute()\n",
    })
    assert _rows_from(edges, "use.py") == {}
    assert edges["coverage"]["py_attr_module_path_ambiguous"] == 1


def test_an_aliased_from_import_of_a_module_resolves(tmp_path, no_git):
    """from pkg import mod as m; m.compute() lands on pkg/mod.py."""
    edges = _scan(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/mod.py": "def compute():\n    return 1\n",
        "use.py": "from pkg import mod as m\n\n\ndef go():\n    return m.compute()\n",
    })
    assert _rows_from(edges, "use.py") == {"pkg/mod.py": {"compute": 1}}


def test_a_receiver_bound_only_by_a_star_import_is_counted(tmp_path, no_git):
    """from pkg import * gives mod no explicit binding: mod.compute() draws
    nothing, and it is counted apart from other unbound receivers."""
    edges = _scan(tmp_path, {
        "pkg/__init__.py": "from pkg import mod\n",
        "pkg/mod.py": "def compute():\n    return 1\n",
        "use.py": "from pkg import *\n\n\ndef go():\n    return mod.compute()\n",
    })
    assert _rows_from(edges, "use.py") == {}
    assert edges["coverage"]["py_attr_receiver_under_star_import"] == 1


def test_dynamically_imported_modules_draw_nothing(tmp_path, no_git):
    """importlib.import_module, __import__, getattr and sys.modules give no
    static binding, so none of these calls resolves."""
    edges = _scan(tmp_path, {
        "util.py": "def compute():\n    return 1\n",
        "use.py": ("import importlib\nimport sys\n\n\n"
                   "def go():\n    m = importlib.import_module('util')\n"
                   "    m.compute()\n    __import__('util').compute()\n"
                   "    getattr(m, 'compute')()\n"
                   "    return sys.modules['util'].compute()\n"),
    })
    assert _rows_from(edges, "use.py") == {}


@pytest.mark.parametrize("shadow", [
    "def shadowed(pkg):\n    return pkg.lib.measure()\n",
    "def shadowed():\n    value = pkg.lib.measure()\n    pkg = None\n"
    "    return value\n",
])
def test_a_dotted_receiver_is_looked_up_by_its_first_part(
        tmp_path, no_git, shadow):
    """import pkg.lib binds pkg, not pkg.lib: a function whose own pkg
    shadows it, as a parameter or by an assignment anywhere in it, draws
    no row for pkg.lib.measure(), while a sibling function's call lands
    on pkg/lib.py."""
    edges = _scan(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/lib.py": "def measure():\n    return 1\n",
        "use.py": ("import pkg.lib\n\n\n" + shadow +
                   "\n\ndef sibling():\n    return pkg.lib.measure()\n"),
    })
    assert _rows_from(edges, "use.py") == {"pkg/lib.py": {"measure": 1}}


def test_a_module_outside_the_repository_is_counted_as_unresolved(
        tmp_path, no_git):
    """import json; json.dumps() names a real module the scan does not
    hold: it is counted as an import this scan cannot resolve, never as a
    receiver that is not a module."""
    edges = _scan(tmp_path, {
        "use.py": ("import json\nimport numpy as np\n\n\n"
                   "def go():\n    np.array([])\n    return json.dumps({})\n"),
    })
    coverage = edges["coverage"]
    assert coverage["py_attr_import_unresolved"] == 2
    assert coverage["py_attr_receiver_not_module"] == 0


def test_a_package_re_exporting_a_class_is_not_a_shadowed_module(
        tmp_path, no_git):
    """pkg/__init__.py re-exports the class Widget and pkg holds no module
    named Widget: the call on it is a receiver that is not a module, not a
    package attribute shadowing one."""
    edges = _scan(tmp_path, {
        "pkg/__init__.py": "from pkg.core import Widget\n",
        "pkg/core.py": "class Widget:\n    pass\n",
        "use.py": ("from pkg import Widget\n\n\n"
                   "def go():\n    return Widget.create()\n"),
    })
    coverage = edges["coverage"]
    assert coverage["py_attr_package_attribute_shadows_module"] == 0
    assert coverage["py_attr_receiver_not_module"] == 1


def test_a_package_importing_its_own_submodule_still_resolves(
        tmp_path, no_git):
    """pkg/__init__.py binds mod by importing that very submodule, so a
    call through it reaches pkg/mod.py: the binding is the module, not an
    attribute shadowing it."""
    edges = _scan(tmp_path, {
        "pkg/__init__.py": "from . import mod\n",
        "pkg/mod.py": "def compute():\n    return 1\n",
        "use.py": "from pkg import mod\n\n\ndef go():\n    return mod.compute()\n",
    })
    assert _rows_from(edges, "use.py") == {"pkg/mod.py": {"compute": 1}}
    assert edges["coverage"]["py_attr_package_attribute_shadows_module"] == 0


def test_a_file_reaching_itself_through_its_module_name_is_counted(
        tmp_path, no_git):
    """use.py imports itself and calls through that name: no row is drawn,
    and the site is counted rather than disappearing."""
    edges = _scan(tmp_path, {
        "use.py": ("import use\n\n\ndef helper():\n    return 1\n\n\n"
                   "def go():\n    return use.helper()\n"),
    })
    assert _rows_from(edges, "use.py") == {}
    assert edges["coverage"]["py_attr_self_import"] == 1


def test_a_package_binding_a_value_is_not_saved_by_a_local_import(
        tmp_path, no_git):
    """pkg/__init__.py binds mod to a value at module scope and imports
    the submodule only inside a function: at runtime pkg.mod is that
    value, so the call draws nothing, whatever the nested import says."""
    edges = _scan(tmp_path, {
        "pkg/__init__.py": "mod = 1\n\n\ndef late():\n    from . import mod\n",
        "pkg/mod.py": "def compute():\n    return 1\n",
        "use.py": "from pkg import mod\n\n\ndef go():\n    return mod.compute()\n",
    })
    assert _rows_from(edges, "use.py") == {}
    assert edges["coverage"]["py_attr_package_attribute_shadows_module"] == 1


def test_a_package_that_imports_a_submodule_then_rebinds_it_draws_nothing(
        tmp_path, no_git):
    """pkg/__init__.py imports its own submodule AND then binds the same
    name to something else at module scope. At runtime pkg.mod is the
    wrapper, not the submodule, so a call through it must draw no edge to
    pkg/mod.py.

    The guard this exercises asks whether the package binds the name by
    exactly one import. That question alone cannot see a second binding
    made by an assignment, which is what makes this shape reach the
    submodule when it should be refused.
    """
    edges = _scan(tmp_path, {
        "pkg/__init__.py": ("from . import mod\n\n\n"
                            "class _Wrapper:\n"
                            "    def __init__(self, inner):\n"
                            "        self.inner = inner\n\n\n"
                            "mod = _Wrapper(mod)\n"),
        "pkg/mod.py": "def compute():\n    return 1\n",
        "use.py": "from pkg import mod\n\n\ndef go():\n    return mod.compute()\n",
    })
    assert _rows_from(edges, "use.py") == {}
    assert edges["coverage"]["py_attr_package_attribute_shadows_module"] == 1


def test_a_package_whose_init_could_not_be_parsed_draws_nothing(
        tmp_path, no_git):
    """pkg/__init__.py does not parse, so this pass knows nothing about
    what it binds -- including whether it rebinds its own submodule.

    The artifact names that file as one it read no facts from. It must not,
    in the same breath, draw an edge whose only licence is the absence of
    those facts: "we could not read it" is not "it binds nothing". Every
    other Python gate refuses a target it has no facts for; this one must
    too, and the refusal carries its own name so a reader can tell the two
    causes apart in the artifact and not only in the code.
    """
    edges = _scan(tmp_path, {
        "pkg/__init__.py": "def broken(:\n    pass\n",
        "pkg/mod.py": "def compute():\n    return 1\n",
        "use.py": "from pkg import mod\n\n\ndef go():\n    return mod.compute()\n",
    })
    assert _rows_from(edges, "use.py") == {}
    assert edges["coverage"]["py_attr_package_unreadable"] == 1
    assert "pkg/__init__.py" in edges["coverage"]["parse_error_files"]


# py_attr_receiver_not_module has FIVE live producing arms. One fixture
# cannot speak for five distinct conditions, so each arm is named here with
# the guard that reaches it and gets a repository of its own. The population
# is every return of the engine that produces the token, not a reading of the
# lane, and it is stated by GUARD rather than by lane name so that a later
# change which redraws the boundary shows up as a redraw.
_RECEIVER_NOT_MODULE_ARMS = {
    # the from arm walks PAST the bound name, and the next segment names no
    # module this scan holds
    "deeper_segment_names_no_held_module": {
        "pkg/__init__.py": "",
        "pkg/mod.py": "class Thing:\n    pass\n",
        "use.py": ("from pkg import mod\n\n\n"
                   "def go():\n    return mod.Thing.compute()\n"),
    },
    # the from arm, target is a package that binds the name itself and holds
    # no module of that name
    "package_binds_the_name_and_holds_no_module": {
        "pkg/__init__.py": "class Widget:\n    pass\n",
        "use.py": ("from pkg import Widget\n\n\n"
                   "def go():\n    return Widget.compute()\n"),
    },
    # the from arm, the bound name resolves to a plain module rather than a
    # package, so the receiver is an attribute OF a module
    "bound_name_resolves_to_a_plain_module": {
        "mod.py": "def thing():\n    return 1\n",
        "use.py": ("from mod import thing\n\n\n"
                   "def go():\n    return thing.compute()\n"),
    },
    # the module arm, leftover segments remain and the matched module is not
    # a package, so nothing deeper can be a submodule
    "module_arm_leftover_on_a_plain_module": {
        "mod.py": "def thing():\n    return 1\n",
        "use.py": ("import mod\n\n\n"
                   "def go():\n    return mod.thing.compute()\n"),
    },
    # the module arm, matched module IS a package, but the next segment
    # names no child of it
    "module_arm_package_without_that_child": {
        "pkg/__init__.py": "def thing():\n    return 1\n",
        "use.py": ("import pkg\n\n\n"
                   "def go():\n    return pkg.missing.compute()\n"),
    },
}


@pytest.mark.parametrize("arm", sorted(_RECEIVER_NOT_MODULE_ARMS))
def test_each_receiver_not_module_arm_has_its_own_repository(
        arm, tmp_path, no_git):
    """One repository per producing arm of py_attr_receiver_not_module.

    The token has five live arms; behind a single fixture, four of them
    would be carried by a control that never reaches them. Each fixture
    here is written for one guard; the token must count exactly one site,
    no edge may be drawn, and no other Python counter may move -- so a
    change that reroutes one arm into a different token reds here rather
    than passing as coverage.
    """
    artifact = _scan(tmp_path, _RECEIVER_NOT_MODULE_ARMS[arm])
    coverage = artifact["coverage"]
    moved = {name: value for name, value in coverage.items()
             if name.startswith("py_") and value}
    assert moved == {"py_attr_receiver_not_module": 1}, (
        f"arm {arm!r} did not land alone in its token; moved: {moved}")
    assert _rows_from(artifact, "use.py") == {}


def test_a_rebinding_package_reached_through_the_module_arm_draws_nothing(
        tmp_path, no_git):
    """The same package rebinding, reached by the OTHER spelling.

    `from pkg import mod` and `import pkg.mod` reach the same file through
    two different arms of the receiver resolver, and each arm must ask
    whether the package rebinds its own submodule. At runtime both are the
    wrapper: pkg/__init__.py runs first and sets pkg.mod, and by the time
    `import pkg.mod` runs the submodule is already in sys.modules, so the
    import system never re-attaches it to the parent.

    This exercises the module arm BY NAME -- the member of the
    target-returning population that a guard placed only on the from arm
    would not reach.
    """
    files = {
        "pkg/__init__.py": ("from . import mod\n\n\n"
                            "class _Wrapper:\n"
                            "    def __init__(self, inner):\n"
                            "        self.inner = inner\n\n\n"
                            "mod = _Wrapper(mod)\n"),
        "pkg/mod.py": "def compute():\n    return 1\n",
        "use.py": ("import pkg.mod\n\n\n"
                   "def go():\n    return pkg.mod.compute()\n"),
    }
    edges = _scan(tmp_path, files)
    assert _rows_from(edges, "use.py") == {}
    assert edges["coverage"]["py_attr_package_attribute_shadows_module"] == 1


def test_a_rebind_at_the_first_hop_of_a_deep_import_draws_nothing(
        tmp_path, no_git):
    """`import pkg.sub.mod` reaches the file through TWO attribute lookups,
    and either package can rebind the name it hands on.

    Here the OUTER package rebinds `sub` -- the single-hop rebinding shape,
    one level up. A guard that asks only the last hop finds
    pkg/sub/__init__.py innocent of rebinding `mod` and draws the edge,
    while at runtime pkg.sub is the wrapper and pkg.sub.mod never resolves
    to this file at all. A single-hop fixture passes under a last-hop-only
    guard and proves nothing about the class, so this one puts the rebind
    at the first hop on purpose.
    """
    edges = _scan(tmp_path, {
        "pkg/__init__.py": ("from . import sub\n\n\n"
                            "class _Wrapper:\n"
                            "    def __init__(self, inner):\n"
                            "        self.inner = inner\n\n\n"
                            "sub = _Wrapper(sub)\n"),
        "pkg/sub/__init__.py": "",
        "pkg/sub/mod.py": "def compute():\n    return 1\n",
        "use.py": ("import pkg.sub.mod\n\n\n"
                   "def go():\n    return pkg.sub.mod.compute()\n"),
    })
    assert _rows_from(edges, "use.py") == {}
    assert edges["coverage"]["py_attr_package_attribute_shadows_module"] == 1


def test_an_unreadable_target_is_never_called_a_re_export(
        tmp_path, no_git):
    """broken.py does not parse, so this pass knows nothing about what it
    defines. Saying it "only re-exports" the name is a claim about contents
    the artifact has just declared unreadable, two keys earlier. Both lanes
    are exercised, because both gates read a target's facts and each must
    ask whether those facts exist."""
    edges = _scan(tmp_path, {
        "broken.py": "def compute(:\n    pass\n",
        "use.py": ("from broken import compute\n\n\n"
                   "def go():\n    return compute()\n"),
        "useattr.py": ("import broken\n\n\n"
                       "def go():\n    return broken.compute()\n"),
    })
    coverage = edges["coverage"]
    assert coverage["py_call_target_unreadable"] == 1
    assert coverage["py_attr_target_unreadable"] == 1
    assert coverage["py_call_not_defined_in_target"] == 0
    assert coverage["py_attr_not_defined_in_target"] == 0
    assert "broken.py" in coverage["parse_error_files"]


def test_a_submodule_never_imported_says_so_through_the_from_arm(
        tmp_path, no_git):
    """`from pkg import mod` then mod.sub.compute(): the receiver mod.sub
    resolves to a file this scan HOLDS, so refusing it as "not a module" is
    false about it. Nothing imported pkg.mod.sub, which is the true reason
    and already has its own name -- the other arm uses it for the identical
    shape."""
    edges = _scan(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/mod/__init__.py": "",
        "pkg/mod/sub.py": "def compute():\n    return 1\n",
        "use.py": ("from pkg import mod\n\n\n"
                   "def go():\n    return mod.sub.compute()\n"),
    })
    coverage = edges["coverage"]
    assert coverage["py_attr_submodule_not_imported"] == 1
    assert coverage["py_attr_receiver_not_module"] == 0


def test_a_type_checking_submodule_import_leaves_the_runtime_import_alone(
        tmp_path, no_git):
    """`import mypkg` beside `if TYPE_CHECKING: import mypkg.models` binds
    mypkg exactly once at runtime -- both statements name the same object.

    Reading them as two competing bindings refuses every mypkg.*() call in
    the file and publishes a token saying the file binds the name twice,
    which is false. The idiom is common enough (a runtime import beside a
    typing-only submodule import) that refusing it deletes real edges.
    """
    edges = _scan(tmp_path, {
        "mypkg/__init__.py": "def launch():\n    return 1\n",
        "mypkg/models.py": "def thing():\n    return 1\n",
        "use.py": ("from typing import TYPE_CHECKING\n"
                   "import mypkg\n"
                   "if TYPE_CHECKING:\n    import mypkg.models\n\n\n"
                   "def go():\n    return mypkg.launch()\n"),
    })
    assert _rows_from(edges, "use.py") == {"mypkg/__init__.py": {"launch": 1}}
    assert edges["coverage"]["py_attr_binding_ambiguous"] == 0


def test_an_attribute_the_module_does_not_define_draws_nothing(
        tmp_path, no_git):
    """pkg/mod.py only imports compute from pkg.impl; m.compute() names a
    module that does not itself define compute, so no row is drawn and it
    is counted."""
    edges = _scan(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/impl.py": "def compute():\n    return 1\n",
        "pkg/mod.py": "from pkg.impl import compute\n",
        "use.py": "import pkg.mod as m\n\n\ndef go():\n    return m.compute()\n",
    })
    assert _rows_from(edges, "use.py") == {}
    assert edges["coverage"]["py_attr_not_defined_in_target"] == 1


def test_a_global_rebinding_refuses_the_import_everywhere(tmp_path, no_git):
    """reset() declares util global and rebinds it, so the module-level
    name has two bindings; no call through util resolves anywhere in the
    file."""
    edges = _scan(tmp_path, {
        "util.py": "def compute():\n    return 1\n",
        "use.py": ("import util\n\n\n"
                   "def reset():\n    global util\n    util = None\n\n\n"
                   "def go():\n    return util.compute()\n"),
    })
    assert _rows_from(edges, "use.py") == {}


def test_an_attribute_call_row_keeps_the_site_split_invariant(
        attribute_edges):
    """Rows the attribute lane draws still split their sites by name and
    sum to n_sites."""
    for row in attribute_edges["calls"]:
        assert sum(row["sites_by_symbol"].values()) == row["n_sites"], row
