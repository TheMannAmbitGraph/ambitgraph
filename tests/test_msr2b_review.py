"""Three merge-plan guards, each pinned on the shape that would slip past
a weaker form of it:

  * The mutable-class-state wall (the `test_d2_*` tests) is an ALLOWLIST.
    A BLOCKLIST that asks only whether the class-body assignment's
    TOP-LEVEL value node is a `List`/`Dict`/`Set`/comprehension/`Call`
    misses `slots = [1] + [2]` and `grid = [0] * 3`, which are an
    `ast.BinOp`, so two independently-mutable class-level lists would
    hoist into ONE shared object, green through plan/record/apply (a
    false green). Walking the value subtree for a mutable LITERAL still
    misses the Name-composed `slots = BASE + EXTRA` (both module-level
    lists), because that subtree holds no literal to find. A blocklist of
    unsafe shapes always has another hole; the wall is an ALLOWLIST of
    provably-immutable values (`_provably_immutable`), fail-closed on
    everything else.

  * The cross-package inbound-import cycle refusal (the `test_d1_*`
    tests) guards the FUNCTION lane as well as the class lane: a refusal
    kept inside `if kind == "class":` would let the byte-analogous shape
    merge green in the function lane.

  * The consolidated-body re-parse guard (the `test_d8_*` tests) catches
    `ValueError` (null bytes) and `RecursionError` as well as
    `SyntaxError`, since `ast.parse` raises all three — each gets a
    plain-words refusal, never a raw traceback.

The GUARD tests below are the other half of the allowlist's contract: the
fail-closed wall must NOT swallow the immutable class-level data
proved mergeable (constants, a tuple of constants, `-1`, a bare annotation,
methods). An allowlist that refuses everything is not safe, it is useless.
"""
import ast

from ambitgraph import merge
from ambitgraph.merge import plan_merge


# ─────────────────────────────────────────────────────────────────────────
# helpers — one class cluster / one function cluster in a tmp repo
# ─────────────────────────────────────────────────────────────────────────

def _class_cluster(tmp_path, cid, source):
    """Two byte-identical copies of `source` (which must define `Reg`) in
    ONE package directory, planned as a class cluster."""
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text(source, encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(source, encoding="utf-8")
    line = source.split("\n").index("class Reg:") + 1
    cluster = {"id": cid, "size": 2, "medoid": "pkg/a.py::Reg",
               "members": [
                   {"anchor": "pkg/a.py::Reg", "file": "pkg/a.py",
                    "line": line, "kind": "class"},
                   {"anchor": "pkg/b.py::Reg", "file": "pkg/b.py",
                    "line": line, "kind": "class"}]}
    return plan_merge(cluster, repo)


def _class_with(body_lines, prelude=""):
    return (prelude
            + "class Reg:\n"
            + "".join(f"    {ln}\n" for ln in body_lines)
            + "\n"
            + "    def go(self):\n"
            + "        return 1\n")


# ─────────────────────────────────────────────────────────────────────────
# The mutable-state wall is an immutable-value ALLOWLIST
# ─────────────────────────────────────────────────────────────────────────

def test_d2_binop_concat_composed_class_state_is_refused(tmp_path):
    # `[1] + [2]` is an ast.BinOp, which a blocklist of node types never
    # names, so such a wall waves through a freshly-composed class-level
    # LIST. Hoisting would make the two sites' independent lists one.
    plan = _class_cluster(tmp_path, "dupBinAdd",
                          _class_with(["slots = [1] + [2]"]))
    assert not plan["ok"], (
        "hoisted class-level mutable state composed by a BinOp "
        "(`slots = [1] + [2]`) — two independent lists became one shared "
        "list, the exact leak d2 claims to refuse")
    assert "slots" in plan["reason"] and "immutable" in plan["reason"]


def test_d2_binop_repeat_composed_class_state_is_refused(tmp_path):
    # the same hole through the other classic aliasing footgun, `[0] * 3`.
    plan = _class_cluster(tmp_path, "dupBinMul",
                          _class_with(["grid = [0] * 3"]))
    assert not plan["ok"], (
        "hoisted class-level mutable state composed by a BinOp "
        "(`grid = [0] * 3`) — two independent lists became one shared list")
    assert "grid" in plan["reason"] and "immutable" in plan["reason"]


def test_d2_name_composed_mutable_class_state_is_refused(tmp_path):
    # THE HOLE A BLOCKLIST-WALK LEAVES OPEN: `BASE + EXTRA` names
    # two module-level LISTS. There is no List/Dict/Set/Call node anywhere
    # in that value's subtree, so a walk for a mutable literal finds
    # nothing and greens — while the value it computes is a fresh mutable
    # list all the same. Only an allowlist ("prove it immutable or refuse")
    # closes this; enumerating unsafe shapes cannot.
    plan = _class_cluster(
        tmp_path, "dupNameComposed",
        _class_with(["slots = BASE + EXTRA"],
                    prelude="BASE = [1]\nEXTRA = [2]\n\n\n"))
    assert not plan["ok"], (
        "hoisted class-level mutable state composed from module-level list "
        "NAMES (`slots = BASE + EXTRA`) — no mutable literal exists in the "
        "value's subtree, so any blocklist walk greens it; the shared list "
        "leaks across both sites")
    assert "slots" in plan["reason"] and "immutable" in plan["reason"]


def test_d2_call_class_state_is_still_refused(tmp_path):
    # a blocklist catches a Call; the allowlist must catch it too —
    # including the tempting `frozenset(...)`, which the allowlist does
    # NOT special-case: proving a call returns an immutable object means
    # resolving the callee, and the allowlist cannot.
    plan = _class_cluster(tmp_path, "dupFrozen",
                          _class_with(["tags = frozenset((1, 2))"]))
    assert not plan["ok"], (
        "a Call value at class scope went green — v0 cannot resolve a "
        "callee, so it cannot prove the returned object is immutable")
    assert "tags" in plan["reason"] and "immutable" in plan["reason"]


def test_d2_the_original_d3_fixture_now_refuses_at_plan_time(tmp_path):
    # The record-level test in tests/test_msr2_deferrals.py uses a method
    # default (see the note above `_D3_PLAN_CODE` there); the class-level
    # `LIMIT = THRESHOLD + 1` fixture is covered here instead, refused
    # EARLIER — at plan time by the allowlist, instead of at
    # characterization time by the stub wall. This
    # test pins that strictly-stronger outcome so a future widening of the
    # allowlist cannot quietly restore the weaker one.
    plan = _class_cluster(
        tmp_path, "dupD3",
        _class_with(["LIMIT = THRESHOLD + 1"],
                    prelude="from consts import THRESHOLD\n\n\n"))
    assert not plan["ok"]
    assert "LIMIT" in plan["reason"] and "immutable" in plan["reason"]


# ── the allowlist's own contract, asserted directly on the predicate ──

def _imm(src):
    return merge._provably_immutable(ast.parse(src, mode="eval").body)


def test_provably_immutable_admits_exactly_the_proven_shapes():
    for src in ("1", "1.5", "1j", "'s'", "b'b'", "True", "None", "...",
                "(1, 'a', None)", "((1, 2), (3, (4,)))", "()",
                "-1", "+1", "~1", "not True", "-(-1)", "(-1, ~2)"):
        assert _imm(src) is True, f"{src!r} is provably immutable"


def test_provably_immutable_refuses_everything_it_cannot_prove():
    # every shape here either IS mutable, or the allowlist cannot prove it
    # is not —
    # which under an allowlist is the same answer. Named one by one so a
    # future widening has to delete a line here on purpose.
    for src in ("[1]", "{1: 2}", "{1}", "[x for x in y]", "{x for x in y}",
                "{x: y for x in y}", "(x for x in y)",
                "list()", "frozenset((1,))", "tuple()", "OTHER",
                "mod.ATTR", "[1] + [2]", "[0] * 3", "BASE + EXTRA",
                "1 + 2", "A or B", "A and B", "X if C else Y",
                "f'{x}'", "(1, [2])", "(1, *rest)", "lambda: 1",
                "x[0]", "-[1]", "not [1]", "(1, OTHER)"):
        assert _imm(src) is False, (
            f"{src!r} was admitted as provably immutable — an allowlist "
            f"that admits what it cannot prove is a blocklist with extra "
            f"steps")


# ── GUARD: immutable class-level data must STAY mergeable ──

def test_d2_constant_class_attributes_still_merge(tmp_path):
    plan = _class_cluster(tmp_path, "dupConsts",
                          _class_with(["_kind = \"sensor\"",
                                       "_count = 3",
                                       "_ratio = 1.5",
                                       "_on = True",
                                       "_none = None"]))
    assert plan["ok"], plan.get("reason")


def test_d2_tuple_of_constants_still_merges(tmp_path):
    plan = _class_cluster(tmp_path, "dupTuple",
                          _class_with(["FIELDS = (\"a\", \"b\", 3)"]))
    assert plan["ok"], plan.get("reason")


def test_d2_unary_minus_constant_still_merges(tmp_path):
    plan = _class_cluster(tmp_path, "dupUnary",
                          _class_with(["OFFSET = -1"]))
    assert plan["ok"], plan.get("reason")


def test_d2_bare_classvar_annotation_still_merges(tmp_path):
    # a bare annotation binds NOTHING at class scope — there is no object
    # to share, so the mutable-state wall has no business refusing it.
    plan = _class_cluster(
        tmp_path, "dupAnn",
        _class_with(["registry: ClassVar[dict]"],
                    prelude="from typing import ClassVar\n\n\n"))
    assert plan["ok"], plan.get("reason")


def test_d2_annotated_constant_still_merges(tmp_path):
    plan = _class_cluster(tmp_path, "dupAnnConst",
                          _class_with(["_count: int = 3"]))
    assert plan["ok"], plan.get("reason")


def test_d2_methods_only_class_still_merges(tmp_path):
    plan = _class_cluster(tmp_path, "dupMethods",
                          _class_with(["\"\"\"A docstring, not state.\"\"\""]))
    assert plan["ok"], plan.get("reason")


# ─────────────────────────────────────────────────────────────────────────
# The import-cycle wall must guard BOTH lanes, not just class
# ─────────────────────────────────────────────────────────────────────────

def test_d1_cross_package_function_hoist_with_inbound_import_is_refused(
        tmp_path):
    # `test_d1_cross_package_class_hoist_...` in
    # tests/test_msr2_deferrals.py proves this refusal for CLASSES. A
    # check kept inside `if kind == "class":` would merge green the
    # byte-analogous FUNCTION cluster — cross-package hoist whose shared
    # module must import back into a member package, closing an import
    # cycle. Nothing about the cycle shape is class-specific.
    repo = tmp_path / "repo"
    (repo / "pkg_a").mkdir(parents=True)
    (repo / "pkg_b").mkdir(parents=True)
    (repo / "pkg_b" / "helper.py").write_text(
        "def helper():\n    return 1\n", encoding="utf-8")
    body = ("from pkg_b.helper import helper\n\n\n"
            "def go():\n"
            "    return helper() + 1\n")
    (repo / "pkg_a" / "mod.py").write_text(body, encoding="utf-8")
    (repo / "pkg_b" / "mod.py").write_text(body, encoding="utf-8")
    cluster = {"id": "dupCycFn", "size": 2, "medoid": "pkg_a/mod.py::go",
               "members": [
                   {"anchor": "pkg_a/mod.py::go", "file": "pkg_a/mod.py",
                    "line": 4, "kind": "function"},
                   {"anchor": "pkg_b/mod.py::go", "file": "pkg_b/mod.py",
                    "line": 4, "kind": "function"}]}
    plan = plan_merge(cluster, repo)
    assert not plan["ok"], (
        "hoisted a cross-package FUNCTION whose shared module imports back "
        "into a member package — the cycle-closing hoist the class lane "
        "refuses went green in the function lane")
    assert "cycle" in plan["reason"] or "inbound" in plan["reason"]
    assert "function" in plan["reason"], (
        "the refusal still calls this a class hoist — the wording must "
        "name the lane it actually refused")


def test_d1_same_directory_function_hoist_is_not_falsely_refused(tmp_path):
    # the function-lane refusal must not over-refuse: within ONE package there is no
    # cross-package edge to close, and the cycle gate must stay silent.
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    body = "def go():\n    return 1 + 1\n"
    (repo / "pkg" / "a.py").write_text(body, encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(body, encoding="utf-8")
    cluster = {"id": "dupSameDir", "size": 2, "medoid": "pkg/a.py::go",
               "members": [
                   {"anchor": "pkg/a.py::go", "file": "pkg/a.py", "line": 1},
                   {"anchor": "pkg/b.py::go", "file": "pkg/b.py", "line": 1}]}
    plan = plan_merge(cluster, repo)
    assert plan["ok"], plan.get("reason")


# ─────────────────────────────────────────────────────────────────────────
# The re-parse guard — "fails from ANY cause" must mean any cause
# ─────────────────────────────────────────────────────────────────────────

def _d8_repo(tmp_path):
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    src = ("OTHER = 1\n\n\n"
           "class Widget:\n"
           "    def scaled(self, x):\n"
           "        return x * MISSING_GLOBAL\n")
    (repo / "pkg" / "a.py").write_text(src, encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(src, encoding="utf-8")
    return repo


def _d8_cluster(cid):
    return {"id": cid, "size": 2, "medoid": "pkg/a.py::Widget",
            "members": [
                {"anchor": "pkg/a.py::Widget", "file": "pkg/a.py",
                 "line": 4, "kind": "class"},
                {"anchor": "pkg/b.py::Widget", "file": "pkg/b.py",
                 "line": 4, "kind": "class"}]}


def _patch_block_reparse(monkeypatch, exc):
    # same technique as the SyntaxError re-parse test in
    # test_msr2_deferrals.py: only the BLOCK re-parse (the source starting
    # `class Widget`) fails, so member resolution still succeeds and the
    # plan actually reaches the gate.
    real_parse = ast.parse

    def fake_parse(source, *args, **kwargs):
        if isinstance(source, str) and source.lstrip().startswith(
                "class Widget"):
            raise exc
        return real_parse(source, *args, **kwargs)

    monkeypatch.setattr(merge.ast, "parse", fake_parse)


def test_d8_valueerror_block_reparse_refuses_in_plain_words(
        tmp_path, monkeypatch):
    # `ast.parse` raises ValueError on a source string with embedded null
    # bytes. A guard catching only SyntaxError lets the ValueError escape
    # plan_merge as a RAW TRACEBACK — breaking the degrade-in-plain-words
    # law this gate upholds.
    _patch_block_reparse(monkeypatch,
                         ValueError("source code string cannot contain null "
                                    "bytes"))
    plan = plan_merge(_d8_cluster("dupValueErr"), _d8_repo(tmp_path))
    assert not plan["ok"], (
        "a ValueError from the consolidated-body re-parse escaped as a raw "
        "traceback instead of a plain-words refusal")
    assert "re-parse" in plan["reason"]


def test_d8_recursionerror_block_reparse_refuses_in_plain_words(
        tmp_path, monkeypatch):
    # the other documented ast.parse failure mode: a pathologically deep
    # expression exhausts the parser's recursion budget.
    _patch_block_reparse(monkeypatch,
                         RecursionError("maximum recursion depth exceeded"))
    plan = plan_merge(_d8_cluster("dupRecErr"), _d8_repo(tmp_path))
    assert not plan["ok"], (
        "a RecursionError from the consolidated-body re-parse escaped as a "
        "raw traceback instead of a plain-words refusal")
    assert "re-parse" in plan["reason"]
