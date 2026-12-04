"""Merge and duplication false-green classes, each pinned by its own test.

Each test below pins one way ambitgraph/merge.py or ambitgraph/duplication.py
could let a wrong result read as a pass; that defect coming back turns its
own test red.
"""
import ast
import textwrap

from ambitgraph.merge import (classify_identity_pair, extract_def,
                              plan_merge, record_async_outputs,
                              run_async_stub)
from ambitgraph import duplication


# ── splitlines() vs ast.parse() line divergence ──────────────────────────────

def test_extract_def_survives_a_form_feed_above_the_def():
    # str.splitlines() breaks on \x0c (form feed); ast line numbers do not.
    # A form feed above a def must not shift every line index by +1 and
    # truncate the body clean off.
    src = "HEADER = 1\n\x0c\ndef helper(x):\n    return x * 2\n"
    block = extract_def(src, "helper")
    assert block is not None
    assert "return x * 2" in block["code"]
    ast.parse(block["code"])          # must be valid, re-parseable Python


def test_plan_merge_does_not_falsely_agree_across_a_form_feed_truncation():
    a = "HEADER = 1\n\x0c\ndef helper(x):\n    return x * 2\n"
    b = "HEADER = 1\n\x0c\ndef helper(x):\n    return x + 999\n"
    repo_a_text, repo_b_text = a, b

    def _resolved(text):
        blk = extract_def(text, "helper")
        return blk["code"] if blk else None

    ra, rb = _resolved(repo_a_text), _resolved(repo_b_text)
    # with extraction AST-aligned, the two genuinely different bodies
    # must extract as genuinely different code, not collapse to one
    # identical truncated fragment
    assert ra != rb
    ast.parse(ra)
    ast.parse(rb)


# ── the portability gate reads every module-level binding, not the FIRST ─────

def test_plan_refuses_a_free_name_rebound_later_in_the_module(tmp_path):
    # SCALE=1 then SCALE=10 at site A; SCALE=1 then SCALE=1000 at site B.
    # The two sites' FIRST binding is identical text ("SCALE = 1") but the
    # runtime value differs (10 vs 1000) — last-write-wins is how Python
    # modules actually work. A gate that reads only the first binding
    # green-lights a hoist that silently rewrites both sites to a value
    # (1) NEITHER site ever had.
    body = ("SCALE = 1\nSCALE = {n}\n\n\n"
            "class Widget:\n"
            "    def scaled(self, x):\n"
            "        return x * SCALE\n")
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text(body.format(n=10), encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(body.format(n=1000), encoding="utf-8")
    cluster = {"id": "dupSC", "size": 2, "medoid": "pkg/a.py::Widget",
               "members": [
                   {"anchor": "pkg/a.py::Widget", "file": "pkg/a.py",
                    "line": 5, "kind": "class"},
                   {"anchor": "pkg/b.py::Widget", "file": "pkg/b.py",
                    "line": 5, "kind": "class"}]}
    plan = plan_merge(cluster, repo)
    assert not plan["ok"], (
        "merged two sites whose free name SCALE is bound to different "
        "runtime values (10 vs 1000) — a false-green hoist")
    assert "SCALE" in plan["reason"]


# ── a hoisted relative import keeps the sites' relative convention ───────────

def test_shared_units_own_relative_import_matches_the_site_convention(
        tmp_path):
    # Both site files import `Base` relatively, and both sites end up with
    # a RELATIVE sibling import of the shared unit (`from .ambit_shared_X
    # import Foo`). The shared unit lives in that SAME directory, so its
    # own dependency import must resolve the same relative way — not a
    # root-anchored `from src.mycomp.entity import Base`, which only
    # resolves in a universe (`import src.mycomp...`) the sites don't use.
    repo = tmp_path / "repo"
    pkg = repo / "src" / "mycomp"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "entity.py").write_text(
        "class Base:\n    pass\n", encoding="utf-8")
    body = ('from .entity import Base\n\n\n'
            'class {name}(Base):\n'
            '    def value(self):\n'
            '        return 1\n')
    (pkg / "a.py").write_text(body.format(name="FooSensor"),
                              encoding="utf-8")
    (pkg / "b.py").write_text(body.format(name="BarSensor"),
                              encoding="utf-8")
    cluster = {"id": "dupRI", "size": 2, "medoid": "src/mycomp/a.py::FooSensor",
               "members": [
                   {"anchor": "src/mycomp/a.py::FooSensor",
                    "file": "src/mycomp/a.py", "line": 4, "kind": "class"},
                   {"anchor": "src/mycomp/b.py::BarSensor",
                    "file": "src/mycomp/b.py", "line": 4, "kind": "class"}]}
    plan = plan_merge(cluster, repo)
    assert plan["ok"], plan.get("reason")
    shared = repo / plan["shared_module"]
    shared_code = shared.read_text(encoding="utf-8") if shared.exists() \
        else plan.get("shared_code", "")
    # the plan's own report must carry the shared source even before apply
    assert "shared_code" in plan
    assert "from .entity import Base" in plan["shared_code"], (
        "shared unit hoisted a root-anchored import instead of matching "
        "the sites' own relative-import convention")
    assert "from src.mycomp.entity import Base" not in plan["shared_code"]


# ── lambda default values are compared ───────────────────────────────────────

def test_lambda_default_divergence_is_not_alpha_noise():
    a = 'sorted(rows, key=lambda x, k=1: x[k])\n'
    b = 'sorted(rows, key=lambda x, k=2: x[k])\n'
    a_code = f"def f(rows):\n    return {a}"
    b_code = f"def f(rows):\n    return {b}"
    result = classify_identity_pair(a_code, "f", b_code, "f")
    assert result["rung"] != "alpha_equivalent", (
        "a literal default-value divergence inside a lambda was classified "
        "as alpha-equivalent noise")


def test_lambda_free_name_default_divergence_is_not_alpha_noise():
    a_code = "def f(v):\n    return (lambda x, conv=DECODE_A: conv(x))(v)\n"
    b_code = a_code.replace("conv=DECODE_A", "conv=DECODE_B")
    result = classify_identity_pair(a_code, "f", b_code, "f")
    assert result["rung"] != "alpha_equivalent", (
        "a FREE-NAME divergence in a lambda default was swallowed as "
        "bound-rename noise — free names must never be alpha-noise")


# ── async stub blind-spots: an unsupported protocol must not pin a generic,
#    path-free string and unpin the rest of the coroutine ────────────────────

def test_item_assignment_on_a_stub_refuses_rather_than_pinning_a_generic_string(
        tmp_path):
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    a = ('async def async_start_platform(core, entry):\n'
        '    core.data["DOMAIN"][entry.entry_id] = entry.live_state\n'
        '    return True\n')
    b = ('async def async_start_platform(core, entry):\n'
        '    core.data["DOMAIN"][entry.entry_id] = entry.live_state\n'
        '    return False\n')          # genuinely divergent return
    (repo / "pkg" / "a.py").write_text(a, encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(b, encoding="utf-8")
    plan = {"members": [
        {"file": "pkg/a.py", "name": "async_start_platform", "line": 1},
        {"file": "pkg/b.py", "name": "async_start_platform", "line": 1}]}
    rec = record_async_outputs(plan, repo)
    # divergent bodies (True vs False) must NEVER agree — whether that
    # surfaces as an honest "cannot characterize" refusal or a genuine
    # disagreement, ok must be False
    assert not rec["ok"], (
        "two behavior-divergent siblings (return True vs return False) "
        "characterized as agreeing under stub item-assignment")


def test_async_with_on_a_stub_refuses_rather_than_pinning_a_generic_string(
        tmp_path):
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    a = ('async def handler(session):\n'
        '    async with session.get("URL") as resp:\n'
        '        payload = await resp.json()\n'
        '        return payload["value"]\n')
    b = ('async def handler(session):\n'
        '    async with session.get("URL") as resp:\n'
        '        resp.raise_for_status()\n'
        '        return None\n')
    (repo / "pkg" / "a.py").write_text(a, encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(b, encoding="utf-8")
    plan = {"members": [
        {"file": "pkg/a.py", "name": "handler", "line": 1},
        {"file": "pkg/b.py", "name": "handler", "line": 1}]}
    rec = record_async_outputs(plan, repo)
    assert not rec["ok"], (
        "two behavior-divergent siblings under `async with` characterized "
        "as agreeing")


def test_run_async_stub_iterates_a_stub_finitely_and_pins_the_result():
    # A plain `for` over a stub must end: through the legacy __getitem__
    # sequence protocol (no __iter__, no IndexError) it would iterate
    # FOREVER, and an __iter__ that always raises stops the hang but leaves
    # NOTHING that iterates a stub characterizable. The stub therefore has
    # real, finite, deterministic iteration semantics —
    # test_parameterized_iteration.py is the dedicated suite for them.
    # This test pins that defined behavior directly — a regression here
    # means real characterization output changed, not merely "did it hang"
    # (a placeholder assertion such as `... or True` could never fail; a
    # defined value is a stronger guard than a value that can never be
    # wrong).
    code = ('async def h(core, entry):\n'
           '    for platform in PLATFORMS:\n'
           '        await core.forward(entry, platform)\n'
           '    return True\n')
    out = run_async_stub(code, "h")
    assert not out.get("vacuous"), out
    assert out["return"] == "True"
    assert sum(1 for c in out["calls"] if c["path"] == "core.forward") == 2


# ── a __setattr__ on a stub is pinned in the async lane ──────────────────────

def test_attribute_mutation_on_a_stub_is_observable_in_the_call_log():
    code = ('async def f(entry, core):\n'
           '    entry.live_state = core.data\n'
           '    return True\n')
    out1 = run_async_stub(code, "f")
    code2 = code.replace("entry.live_state", "entry.some_other_attribute")
    out2 = run_async_stub(code2, "f")
    assert out1 != out2, (
        "mutating entry.live_state vs entry.some_other_attribute pinned "
        "byte-identical characterizations — the mutation is invisible")
    assert out1["calls"], "attribute mutation logged nothing at all"


# ── PEP 695 type-parameter bound/default/kind are compared ───────────────────

def test_type_parameter_bound_divergence_is_not_alpha_equivalent():
    a = "def f[T: int](x: T) -> T:\n    return x\n"
    b = "def f[T: str](x: T) -> T:\n    return x\n"
    result = classify_identity_pair(a, "f", b, "f")
    assert result["rung"] != "alpha_equivalent", (
        "def f[T: int] vs def f[T: str] classified as alpha-equivalent — "
        "the type-parameter bound is dropped from the comparison")


def test_type_parameter_kind_divergence_is_not_alpha_equivalent():
    a = "def f[T](x):\n    return x\n"
    b = "def f[*T](x):\n    return x\n"
    result = classify_identity_pair(a, "f", b, "f")
    assert result["rung"] != "alpha_equivalent", (
        "TypeVar vs TypeVarTuple classified as alpha-equivalent")


# ── a nested class's own name is not a renameable local ──────────────────────

def test_nested_class_name_divergence_is_not_alpha_noise():
    a = ("class Model:\n"
        "    name = 1\n\n"
        "    class Meta:\n"
        "        ordering = 1\n")
    b = a.replace("class Meta", "class Config")
    result = classify_identity_pair(a, "Model", b, "Model", kind="class")
    assert result["rung"] != "alpha_equivalent", (
        "class Meta vs class Config (a Django/pydantic-style nested "
        "config class) classified as alpha-equivalent")


# ── a BaseException is contained by run_async_stub, not a raw traceback ──────

def test_run_async_stub_contains_a_cancelled_error_instead_of_propagating():
    code = ('async def f():\n'
           '    import asyncio\n'
           '    raise asyncio.CancelledError()\n')
    out = run_async_stub(code, "f")          # must not raise out of here
    assert "return" in out


def test_run_async_stub_contains_system_exit_instead_of_silent_exit(tmp_path):
    code = ('async def f():\n'
           '    import sys\n'
           '    sys.exit(0)\n')
    out = run_async_stub(code, "f")          # must not actually exit
    assert "return" in out
    assert "SystemExit" in out["return"] or "raises" in out["return"]


# ── module dunders are not subtracted as builtins ────────────────────────────

def test_module_dunder_name_is_not_silently_dropped_from_free_names(tmp_path):
    from ambitgraph.merge import _class_free_names
    src = ("class Sensor(Base):\n"
          "    _logger_name = __name__\n"
          "    def __init__(self, x):\n"
          "        self._log = logging.getLogger(__name__)\n")
    tree = ast.parse(src)
    names = _class_free_names(tree.body[0])
    assert "__name__" in names, (
        "__name__ was subtracted as a builtin — it is a module-identity "
        "dunder that changes value once the class is hoisted, and the "
        "portability gate never sees it as a free name to vet")


# ── plan_merge's strict UTF-8 read is refused in plain words ─────────────────

def test_plan_merge_refuses_a_non_utf8_member_in_plain_words(tmp_path):
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    src = ('# -*- coding: cp1252 -*-\n'
          '"""caf\xe9 helper."""\n\n\n'
          'def widget():\n    return 1\n')
    (repo / "pkg" / "a.py").write_bytes(src.encode("cp1252"))
    (repo / "pkg" / "b.py").write_text(
        'def widget():\n    return 1\n', encoding="utf-8")
    cluster = {"id": "dupU8", "size": 2, "medoid": "pkg/a.py::widget",
               "members": [
                   {"anchor": "pkg/a.py::widget", "file": "pkg/a.py",
                    "line": 5},
                   {"anchor": "pkg/b.py::widget", "file": "pkg/b.py",
                    "line": 1}]}
    plan = plan_merge(cluster, repo)          # must not raise
    assert not plan["ok"]
    assert "utf-8" in plan["reason"].lower() or "UTF-8" in plan["reason"]
