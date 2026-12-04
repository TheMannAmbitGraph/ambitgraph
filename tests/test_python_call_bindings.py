"""A Python call resolves through a binding only where that binding is the
one in force: a name the enclosing scope rebinds (a parameter, an
assignment, a loop variable, any other binding form) is not the import,
and a call on it draws no row. Two bindings of one name in one scope
refuse too, never last-wins.

Each binding form gets its own file: one function rebinds the imported
name and calls it (refused), a sibling function calls it unshadowed
(resolved), so the scope, not the file, decides.

Driven through the real pipeline; expectations are about edges.json.
"""
import json
import sys

import pytest

from ambitgraph.config import ScanConfig
from ambitgraph.pipeline import advance

# Each form rebinds `compute` inside shadowed(); `{call}` is where the
# shadowed call sits. Forms Python 3.11 cannot parse (the 3.12 `type`
# statement) are left out so the pin reads the same on every interpreter.
_SHADOW_FORMS = {
    "assignment": "    compute = len\n    return {call}\n",
    "augmented": "    compute = 0\n    compute += 1\n    return {call}\n",
    "annotated": "    compute: object = len\n    return {call}\n",
    "bare_annotation": "    compute: object\n    return {call}\n",
    "tuple_unpack": "    compute, other = len, 1\n    return {call}\n",
    "list_unpack": "    [compute, other] = [len, 1]\n    return {call}\n",
    "starred": "    first, *compute = [1, 2]\n    return {call}\n",
    "for_loop": "    for compute in [len]:\n        return {call}\n",
    "with_as": "    with open(__file__) as compute:\n        return {call}\n",
    "except_as": ("    try:\n        pass\n    except Exception as compute:\n"
                  "        return {call}\n"),
    "nested_def": "    def compute():\n        return 0\n    return {call}\n",
    "nested_async_def": ("    async def compute():\n        return 0\n"
                         "    return {call}\n"),
    "nested_class": "    class compute:\n        pass\n    return {call}\n",
    "walrus": "    if (compute := len):\n        return {call}\n",
    "match_capture": ("    match 1:\n        case compute:\n"
                      "            return {call}\n"),
    "match_star": ("    match [1]:\n        case [*compute]:\n"
                   "            return {call}\n"),
    "match_mapping_rest": ("    match {{}}:\n        case {{**compute}}:\n"
                           "            return {call}\n"),
    "delete": "    compute = len\n    del compute\n    return {call}\n",
    "local_import": ("    from pkg.other import compute\n"
                     "    return {call}\n"),
}

# Forms that rebind through the function's own signature.
_PARAMETER_FORMS = {
    "parameter": "def shadowed(compute):\n    return {call}\n",
    "positional_only": "def shadowed(compute, /):\n    return {call}\n",
    "keyword_only": "def shadowed(*, compute):\n    return {call}\n",
    "var_positional": "def shadowed(*compute):\n    return {call}\n",
    "var_keyword": "def shadowed(**compute):\n    return {call}\n",
}

# Forms whose shadowed call sits inside a nested scope of its own.
_NESTED_SCOPE_FORMS = {
    "lambda_parameter": "def shadowed():\n    return (lambda compute: {call})(len)\n",
    "comprehension": "def shadowed():\n    return [{call} for compute in [len]]\n",
    "generator": "def shadowed():\n    return list({call} for compute in [len])\n",
    "set_comprehension": "def shadowed():\n    return {{{call} for compute in [len]}}\n",
}

_ALL_FORMS = sorted(set(_SHADOW_FORMS) | set(_PARAMETER_FORMS)
                    | set(_NESTED_SCOPE_FORMS))


def _shadowed_function(form: str, call: str) -> str:
    """The source of shadowed(), rebinding `compute` by `form` and calling
    it with `call`."""
    if form in _PARAMETER_FORMS:
        return _PARAMETER_FORMS[form].format(call=call)
    if form in _NESTED_SCOPE_FORMS:
        return _NESTED_SCOPE_FORMS[form].format(call=call)
    return "def shadowed():\n" + _SHADOW_FORMS[form].format(call=call)


def _repo_files(lane: str) -> dict:
    """One caller file per form for `lane`. The bare lane imports the
    function (from pkg.lib import compute) and calls compute(); the
    attribute lane imports the module under the same name (import pkg.lib
    as compute) and calls compute.measure(). Either way each form rebinds
    `compute` inside shadowed()."""
    files = {
        "pkg/__init__.py": "",
        "pkg/lib.py": ("def compute():\n    return 1\n\n\n"
                       "def measure():\n    return 2\n"),
        "pkg/other.py": ("def compute():\n    return 3\n\n\n"
                         "def measure():\n    return 4\n"),
    }
    if lane == "bare":
        header, call = "from pkg.lib import compute\n\n\n", "compute()"
    else:
        header, call = "import pkg.lib as compute\n\n\n", "compute.measure()"
    for form in _ALL_FORMS:
        files[f"callers/{form}.py"] = (
            header + _shadowed_function(form, call)
            + "\n\ndef unshadowed():\n    return " + call + "\n")
    return files


def _scan(tmp_path, files: dict) -> dict:
    """Write `files`, scan them, and return edges.json."""
    repo = tmp_path / "repo"
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8")
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out)
    return json.loads((out / "results" / "edges.json")
                      .read_text(encoding="utf-8"))


@pytest.fixture(params=["bare", "attribute"])
def shadow_run(request, tmp_path, no_git):
    """The scan of every binding form for one Python call lane."""
    return request.param, _scan(tmp_path, _repo_files(request.param))


def test_the_form_table_is_the_expected_size():
    """The table holds 28 binding forms; a form added or lost changes this
    number, never silently the population below."""
    assert len(_ALL_FORMS) == 28


def test_only_the_unshadowed_call_resolves(shadow_run):
    """In every form's file, the one call site that resolves to pkg/lib.py
    is the unshadowed one: exactly one site per file."""
    lane, edges = shadow_run
    name = "compute" if lane == "bare" else "measure"
    for form in _ALL_FORMS:
        caller = f"callers/{form}.py"
        into_lib = [row for row in edges["calls"]
                    if row["caller_unit"] == caller
                    and row["callee_unit"] == "pkg/lib.py"]
        assert [row["sites_by_symbol"] for row in into_lib] == [{name: 1}], \
            (lane, form)


def test_a_function_local_import_binds_its_own_scope(tmp_path, no_git):
    """shadowed() in local_import.py imports compute from pkg.other inside
    the function: its call resolves to pkg/other.py, the module-level
    import's call to pkg/lib.py."""
    edges = _scan(tmp_path, _repo_files("bare"))
    rows = {row["callee_unit"]: row["sites_by_symbol"]
            for row in edges["calls"]
            if row["caller_unit"] == "callers/local_import.py"}
    assert rows == {"pkg/lib.py": {"compute": 1},
                    "pkg/other.py": {"compute": 1}}


def test_every_shadowed_call_is_counted(shadow_run):
    """Each shadowed call is counted under its lane's shadow counter, one
    per form except the function-local import, which is an import, not a
    shadow: the bare lane resolves it to pkg/other.py, and the attribute
    lane refuses it under its own reason, because it binds a function
    rather than a module."""
    lane, edges = shadow_run
    coverage = edges["coverage"]
    if lane == "bare":
        assert coverage["py_call_shadowed"] == 27
    else:
        assert coverage["py_attr_call_shadowed"] == 27
        assert coverage["py_attr_receiver_not_module"] == 1


def test_two_imports_of_one_name_in_one_scope_refuse(tmp_path, no_git):
    """A try/except ImportError fallback binds compute twice at module
    level: no call to it resolves, and the refusal is counted."""
    edges = _scan(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/lib.py": "def compute():\n    return 1\n",
        "pkg/other.py": "def compute():\n    return 2\n",
        "fallback.py": ("try:\n    from pkg.lib import compute\n"
                        "except ImportError:\n"
                        "    from pkg.other import compute\n\n\n"
                        "def go():\n    return compute()\n"),
    })
    assert [row for row in edges["calls"]
            if row["caller_unit"] == "fallback.py"] == []
    assert edges["coverage"]["py_call_binding_ambiguous"] == 1


_LIBS = {
    "pkg/__init__.py": "",
    "pkg/lib.py": "def compute():\n    return 1\n\n\ndef measure():\n    return 2\n",
    "pkg/other.py": "def compute():\n    return 3\n",
}
_BARE_HEADER = "from pkg.lib import compute\n\n\n"


def _bare_rows(tmp_path, body: str) -> dict:
    """Scan one caller whose source is the bare-lane import plus `body`;
    return callee_unit -> sites_by_symbol for its rows."""
    edges = _scan(tmp_path, {**_LIBS, "use.py": _BARE_HEADER + body})
    return {row["callee_unit"]: row["sites_by_symbol"]
            for row in edges["calls"] if row["caller_unit"] == "use.py"}


@pytest.mark.parametrize("placement, body", [
    ("before_the_binding",
     "def go():\n    value = compute()\n    compute = len\n    return value\n"),
    ("in_another_branch",
     "def go(flag):\n    if flag:\n        compute = len\n"
     "    return compute()\n"),
])
def test_a_binding_anywhere_in_a_function_makes_the_name_local(
        tmp_path, no_git, placement, body):
    """A function that binds compute anywhere makes it local throughout:
    a call before the binding, or on a path that skips it, never reaches
    the import, so it draws no row."""
    assert _bare_rows(tmp_path, body) == {}


def test_a_method_skips_its_class_body_scope(tmp_path, no_git):
    """A class body binding compute does not shadow the import for the
    class's methods, whose lookup skips the class scope."""
    body = ("class Holder:\n    compute = len\n\n"
            "    def use(self):\n        return compute()\n")
    assert _bare_rows(tmp_path, body) == {"pkg/lib.py": {"compute": 1}}


def test_a_call_in_the_class_body_sees_the_class_binding(tmp_path, no_git):
    """A call in the class body itself after the class rebinds compute
    resolves to the class binding, not the import."""
    body = "class Holder:\n    compute = len\n    size = compute([])\n"
    assert _bare_rows(tmp_path, body) == {}


@pytest.mark.parametrize("scope, body", [
    ("comprehension",
     "def go():\n    kept = [1 for compute in [1]]\n    return compute()\n"),
    ("generator",
     "def go():\n    kept = list(1 for compute in [1])\n    return compute()\n"),
    ("lambda",
     "def go():\n    keep = lambda compute: 1\n    return compute()\n"),
])
def test_a_nested_scope_target_does_not_leak(tmp_path, no_git, scope, body):
    """A comprehension, generator or lambda binds compute only inside
    itself; the function's own call still reaches the import."""
    assert _bare_rows(tmp_path, body) == {"pkg/lib.py": {"compute": 1}}


def test_a_walrus_in_a_comprehension_binds_the_enclosing_function(
        tmp_path, no_git):
    """An assignment expression inside a comprehension binds in the
    enclosing function, so the function's call no longer reaches the
    import."""
    body = ("def go():\n    kept = [(compute := value) for value in [1]]\n"
            "    return compute()\n")
    assert _bare_rows(tmp_path, body) == {}


@pytest.mark.parametrize("rebinding", [
    "compute = len\n",
    "def compute():\n    return 0\n",
    "class compute:\n    pass\n",
    "def cached(fn):\n    return fn\n\n\ncompute = cached(compute)\n",
])
def test_a_module_level_rebinding_refuses_the_import_everywhere(
        tmp_path, no_git, rebinding):
    """Rebinding the imported name at module level gives the module scope
    two bindings: no call through it resolves anywhere in the file."""
    body = rebinding + "\n\ndef go():\n    return compute()\n"
    assert _bare_rows(tmp_path, body) == {}


def test_a_global_rebinding_in_a_function_refuses_the_bare_import(
        tmp_path, no_git):
    """reset() declares compute global and rebinds it, so the module-level
    name has two bindings and no call to it resolves."""
    body = ("def reset():\n    global compute\n    compute = len\n\n\n"
            "def go():\n    return compute()\n")
    assert _bare_rows(tmp_path, body) == {}


def test_a_nonlocal_rebinding_stays_in_its_function(tmp_path, no_git):
    """inner() rebinds outer's own local compute through nonlocal; that
    binding belongs to outer, so outer's call refuses while a sibling
    function's call still reaches the import."""
    body = ("def outer():\n    compute = len\n\n"
            "    def inner():\n        nonlocal compute\n        compute = str\n"
            "    inner()\n    return compute()\n\n\n"
            "def sibling():\n    return compute()\n")
    assert _bare_rows(tmp_path, body) == {"pkg/lib.py": {"compute": 1}}


def test_an_import_only_under_type_checking_binds_nothing_at_runtime(
        tmp_path, no_git):
    """An import that exists only under `if TYPE_CHECKING:` is absent when
    the code runs, so a call through it draws no row and is counted."""
    edges = _scan(tmp_path, {**_LIBS, "use.py": (
        "from typing import TYPE_CHECKING\n"
        "if TYPE_CHECKING:\n    from pkg.lib import compute\n\n\n"
        "def go():\n    return compute()\n")})
    assert [row for row in edges["calls"]
            if row["caller_unit"] == "use.py"] == []
    assert edges["coverage"]["py_call_type_checking_only"] == 1


def test_a_type_checking_import_beside_a_runtime_import_refuses(
        tmp_path, no_git):
    """A TYPE_CHECKING import and a runtime import of one name bind it
    twice in the module scope, so the call refuses like any double
    binding."""
    edges = _scan(tmp_path, {**_LIBS, "use.py": (
        "from typing import TYPE_CHECKING\nfrom pkg.lib import compute\n"
        "if TYPE_CHECKING:\n    from pkg.other import compute\n\n\n"
        "def go():\n    return compute()\n")})
    assert [row for row in edges["calls"]
            if row["caller_unit"] == "use.py"] == []


@pytest.mark.skipif(sys.version_info < (3, 12),
                    reason="the type statement and PEP 695 parameters are 3.12+ syntax")
@pytest.mark.parametrize("form", [
    "type compute = int\n\n\ndef go():\n    return compute()\n",
    "def go[compute]():\n    return compute()\n",
])
def test_a_312_type_binding_shadows_the_import(tmp_path, no_git, form):
    """A type alias statement or a PEP 695 type parameter binds compute,
    so the call does not reach the import."""
    assert _bare_rows(tmp_path, form) == {}


@pytest.mark.skipif(sys.version_info >= (3, 12),
                    reason="asserts a parse error only an interpreter older than 3.12 raises")
def test_a_312_form_before_312_is_a_counted_parse_error(tmp_path, no_git):
    """On an interpreter older than 3.12 a file using the type statement
    does not parse, and the scan counts it as a parse error."""
    edges = _scan(tmp_path, {**_LIBS, "use.py": (
        _BARE_HEADER + "type compute = int\n")})
    assert "use.py" in edges["coverage"]["parse_error_files"]


def test_a_global_declaration_looks_the_name_up_at_module_scope(
        tmp_path, no_git):
    """inner() declares compute global, so its call reads the module's
    import even though outer() holds a local import of the same name."""
    edges = _scan(tmp_path, {**_LIBS, "use.py": (
        "from pkg.lib import compute\n\n\n"
        "def outer():\n    from pkg.other import compute\n\n"
        "    def inner():\n        global compute\n        return compute()\n"
        "    return inner\n")})
    rows = {row["callee_unit"]: row["sites_by_symbol"]
            for row in edges["calls"] if row["caller_unit"] == "use.py"}
    assert rows == {"pkg/lib.py": {"compute": 1}}


def test_a_nonlocal_rebinding_belongs_to_the_function_that_binds_the_name(
        tmp_path, no_git):
    """inner() declares compute nonlocal and rebinds it; the binding lands
    in outer(), the nearest enclosing function that binds the name, so
    outer's own call is refused as doubly bound, not mid()'s."""
    edges = _scan(tmp_path, {**_LIBS, "use.py": (
        "def outer():\n    from pkg.lib import compute\n    compute()\n\n"
        "    def mid():\n        def inner():\n"
        "            nonlocal compute\n            compute = 1\n"
        "        return inner\n    return mid\n")})
    assert [row for row in edges["calls"]
            if row["caller_unit"] == "use.py"] == []
    assert edges["coverage"]["py_call_binding_ambiguous"] == 1


def test_a_walrus_in_a_class_body_binds_the_class(tmp_path, no_git):
    """An assignment expression in a class body binds in that class, so a
    method's call still reaches the module import."""
    edges = _scan(tmp_path, {**_LIBS, "use.py": (
        "from pkg.lib import compute\n\n\n"
        "class Holder:\n    size = (compute := len)\n\n"
        "    def use(self):\n        return compute()\n")})
    rows = {row["callee_unit"]: row["sites_by_symbol"]
            for row in edges["calls"] if row["caller_unit"] == "use.py"}
    assert rows == {"pkg/lib.py": {"compute": 1}}


@pytest.mark.parametrize("header, guard", [
    ("from typing import TYPE_CHECKING as TC\n", "if TC:"),
    ("import typing\n", "if typing.TYPE_CHECKING:"),
    ("import typing as t\n", "if t.TYPE_CHECKING:"),
])
def test_type_checking_is_recognised_however_it_is_spelled(
        tmp_path, no_git, header, guard):
    """A type-checking guard written through an alias or the typing module
    is the same guard: the import under it binds nothing at runtime."""
    edges = _scan(tmp_path, {**_LIBS, "use.py": (
        header + guard + "\n    from pkg.lib import compute\n\n\n"
        "def go():\n    return compute()\n")})
    assert [row for row in edges["calls"]
            if row["caller_unit"] == "use.py"] == []
    assert edges["coverage"]["py_call_type_checking_only"] == 1


def test_the_else_of_a_negated_type_checking_guard_is_type_checking_only(
        tmp_path, no_git):
    """Under `if not TYPE_CHECKING:` the else branch runs only for a type
    checker, so an import there binds nothing at runtime; the if branch
    does run, and its import binds."""
    edges = _scan(tmp_path, {**_LIBS, "use.py": (
        "from typing import TYPE_CHECKING\n"
        "if not TYPE_CHECKING:\n    pass\nelse:\n"
        "    from pkg.lib import compute\n\n\n"
        "def go():\n    return compute()\n")})
    assert [row for row in edges["calls"]
            if row["caller_unit"] == "use.py"] == []
    assert edges["coverage"]["py_call_type_checking_only"] == 1


def test_a_file_nested_far_deeper_than_python_recurses_is_read(
        tmp_path, no_git):
    """A legal file with hundreds of branches and a long operator chain is
    analysed like any other: its call resolves, and the scan raises
    nothing."""
    branches = "".join(
        f"    {'if' if index == 0 else 'elif'} value == {index}:\n"
        f"        return compute()\n" for index in range(600))
    chain = "    total = " + " + ".join(["1"] * 1200) + "\n"
    edges = _scan(tmp_path, {**_LIBS, "use.py": (
        "from pkg.lib import compute\n\n\n"
        "def go(value):\n" + chain + branches + "    return compute()\n")})
    row = next(row for row in edges["calls"]
               if row["caller_unit"] == "use.py")
    assert row["callee_unit"] == "pkg/lib.py"
    assert row["sites_by_symbol"] == {"compute": 601}


@pytest.mark.parametrize("shape", ["nested_blocks", "nested_calls"])
def test_a_file_nested_as_deeply_as_python_allows_is_read(
        tmp_path, no_git, shape):
    """Python's own parser stops at about a hundred nested blocks and a
    few hundred nested calls; a file at that depth is read like any
    other, so the walk never ends a scan on input Python accepts."""
    if shape == "nested_blocks":
        deep = "".join("    " * (index + 1) + f"if value == {index}:\n"
                       for index in range(95))
        deep += "    " * 96 + "return compute()\n"
        source = "from pkg.lib import compute\n\n\ndef go(value):\n" + deep
        expected = 1
    else:
        # kept on one line and inside the scan's own line-length rule: a
        # longer line reads as generated text and is skipped before any
        # parse, which would prove nothing about the walk
        source = ("from pkg.lib import compute\n\n\n"
                  "def go():\n    return " + "compute(" * 40 + "0"
                  + ")" * 40 + "\n")
        expected = 40
    edges = _scan(tmp_path, {**_LIBS, "deep.py": source})
    assert _rows_from(edges, "deep.py") == {"pkg/lib.py": {"compute": expected}}
    assert edges["coverage"]["py_files_scope_too_deep"] == 0


def test_a_file_the_parser_cannot_walk_is_reported_not_fatal(monkeypatch):
    """When even the parser gives up on a file's nesting, the file is
    reported as too deep and contributes nothing, instead of ending the
    scan for every file after it."""
    from ambitgraph import pycalls

    def refuse(_source):
        raise RecursionError("too deep")

    monkeypatch.setattr(pycalls.ast, "parse", refuse)
    facts = pycalls.extract_py_file_facts("x = 1\n", 4)
    assert facts.scope_too_deep is True
    assert facts.parse_error is True
    assert facts.resolved_call_sites == []


def _rows_from(edges: dict, caller: str) -> dict:
    """callee_unit -> sites_by_symbol for every row out of `caller`."""
    return {row["callee_unit"]: row["sites_by_symbol"]
            for row in edges["calls"] if row["caller_unit"] == caller}


def test_a_local_callable_is_not_counted_as_a_shadowed_import(
        tmp_path, no_git):
    """Calling a parameter, a local, or a method on self hides no import,
    so neither shadow counter counts it."""
    edges = _scan(tmp_path, {**_LIBS, "use.py": (
        "class Runner:\n    def start(self, callback):\n"
        "        callback()\n        handler = print\n        handler()\n"
        "        return self.finish()\n\n"
        "    def finish(self):\n        return 0\n")})
    assert edges["coverage"]["py_call_shadowed"] == 0
    assert edges["coverage"]["py_attr_call_shadowed"] == 0


def test_an_attribute_store_is_not_a_rebinding(tmp_path, no_git):
    """compute.cache = 1 stores an attribute on the module and leaves the
    name bound to it, so the call still resolves."""
    edges = _scan(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/lib.py": "def measure():\n    return 1\n",
        "store.py": ("import pkg.lib as compute\n\n\n"
                     "def go():\n    compute.cache = 1\n"
                     "    return compute.measure()\n"),
    })
    assert [row["sites_by_symbol"] for row in edges["calls"]
            if row["caller_unit"] == "store.py"] == [{"measure": 1}]
