"""Hostile shapes for merge planning, identity classification and the gate.

Each test below pins one shape that can false-green, crash, or corrupt in
ambitgraph/merge.py, ambitgraph/duplication.py or ambitgraph/gate_check.py.
A shape the engine handles correctly has a test asserting that behaviour; a
shape it handles by a FAIL-CLOSED REFUSAL has a test asserting the shape
refuses in plain words rather than false-greening, crashing, or corrupting.
Together they guard each of these holes against reopening.
"""
import ast
import inspect

import pytest

from ambitgraph import merge
from ambitgraph.merge import (AmbiguousAnchor, apply_merge,
                              class_characterization_wall,
                              classify_identity_pair, extract_def,
                              make_async_test_file,
                              plan_merge, record_async_outputs,
                              record_class_outputs, run_class_stub)


# ─────────────────────────────────────────────────────────────────────────
# cross-directory class hoist can close an import cycle (false-green)
# ─────────────────────────────────────────────────────────────────────────

def test_d1_cross_package_class_hoist_with_inbound_import_is_refused(tmp_path):
    # Two identical classes in DIFFERENT packages, each inheriting a base
    # imported from one of the member packages (`pkg_b.base`). Hoisting the
    # shared class into pkg_a and rewriting every site to import it from
    # pkg_a creates a NEW inbound import edge (pkg_a's shared module ->
    # pkg_b) while pkg_b now imports pkg_a — the two directions that close
    # an import cycle and make the merged code ImportError at runtime. v0
    # cannot run a full reachability check here, so it must fail closed on a
    # cross-package class hoist that introduces a new inbound import.
    repo = tmp_path / "repo"
    (repo / "pkg_a").mkdir(parents=True)
    (repo / "pkg_b").mkdir(parents=True)
    (repo / "pkg_b" / "base.py").write_text(
        "class Base:\n    pass\n", encoding="utf-8")
    body = ("from pkg_b.base import Base\n\n\n"
            "class {name}(Base):\n"
            "    def go(self):\n"
            "        return 1\n")
    (repo / "pkg_a" / "mod.py").write_text(body.format(name="Widget"),
                                           encoding="utf-8")
    (repo / "pkg_b" / "mod.py").write_text(body.format(name="Gadget"),
                                           encoding="utf-8")
    cluster = {"id": "dupCyc", "size": 2,
               "medoid": "pkg_a/mod.py::Widget",
               "members": [
                   {"anchor": "pkg_a/mod.py::Widget", "file": "pkg_a/mod.py",
                    "line": 4, "kind": "class"},
                   {"anchor": "pkg_b/mod.py::Gadget", "file": "pkg_b/mod.py",
                    "line": 4, "kind": "class"}]}
    plan = plan_merge(cluster, repo)
    assert not plan["ok"], (
        "hoisted a cross-package class whose shared module imports back into "
        "a member package — a cycle-closing hoist that ImportErrors at "
        "runtime went green")
    assert "cycle" in plan["reason"] or "inbound" in plan["reason"]


# ─────────────────────────────────────────────────────────────────────────
# hoisting unifies class identity and class-level MUTABLE state
# ─────────────────────────────────────────────────────────────────────────

def test_d2_class_level_mutable_state_hoist_is_refused(tmp_path):
    # Two byte-identical classes, each with its OWN class-level mutable
    # `_registry = {}`. Unmerged they are two independent class objects with
    # two independent dicts; hoisting them into ONE shared class makes both sites
    # share a single dict — a mutation at one site silently leaks to the
    # other. v0 must refuse to hoist a class carrying class-level mutable
    # state until a no-cross-site-state-leak pin exists.
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    body = ("class {name}:\n"
            "    _registry = {{}}\n\n"
            "    def add(self, k, v):\n"
            "        self._registry[k] = v\n")
    (repo / "pkg" / "a.py").write_text(body.format(name="Reg"),
                                       encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(body.format(name="Reg"),
                                       encoding="utf-8")
    cluster = {"id": "dupMut", "size": 2, "medoid": "pkg/a.py::Reg",
               "members": [
                   {"anchor": "pkg/a.py::Reg", "file": "pkg/a.py",
                    "line": 1, "kind": "class"},
                   {"anchor": "pkg/b.py::Reg", "file": "pkg/b.py",
                    "line": 1, "kind": "class"}]}
    plan = plan_merge(cluster, repo)
    assert not plan["ok"], (
        "hoisted a class carrying class-level mutable state (_registry = {}) "
        "into one shared object — the two sites' independent dicts became one")
    assert "mutable" in plan["reason"] and "_registry" in plan["reason"]


def test_d2_class_level_constants_still_merge(tmp_path):
    # the fail-closed refusal must NOT swallow immutable class-level data:
    # a constant string/int and a bare annotation are still mergeable.
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    body = ("class {name}:\n"
            "    _kind = \"sensor\"\n"
            "    _count: int = 3\n\n"
            "    def label(self):\n"
            "        return self._kind\n")
    (repo / "pkg" / "a.py").write_text(body.format(name="C"), encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(body.format(name="C"), encoding="utf-8")
    cluster = {"id": "dupConst", "size": 2, "medoid": "pkg/a.py::C",
               "members": [
                   {"anchor": "pkg/a.py::C", "file": "pkg/a.py",
                    "line": 1, "kind": "class"},
                   {"anchor": "pkg/b.py::C", "file": "pkg/b.py",
                    "line": 1, "kind": "class"}]}
    plan = plan_merge(cluster, repo)
    assert plan["ok"], plan.get("reason")


# ─────────────────────────────────────────────────────────────────────────
# class-level expression over a stubbed global crashes run_class_stub
# ─────────────────────────────────────────────────────────────────────────

_D3_CODE = ("class Widget:\n"
            "    LIMIT = THRESHOLD + 1\n"
            "    def go(self):\n"
            "        return self.LIMIT\n")


def test_d3_run_class_stub_does_not_crash_on_a_class_level_binop():
    # THRESHOLD is a free global -> a _StubRecorder; `THRESHOLD + 1` at class
    # scope hits __add__ (which the stub does not define), and that TypeError
    # must not abort exec as a RAW traceback straight out of run_class_stub.
    out = run_class_stub(_D3_CODE, "Widget")          # must NOT raise
    assert isinstance(out, dict)
    assert "raises" in out["construct"], (
        "a class-level binary op over a stubbed global escaped run_class_stub "
        "as a raw traceback instead of a pinned refusal")


# The record-level class-binop test needs a plan_merge that says OK before
# it can reach record_class_outputs at all. The class-level mutable-state
# wall (test_d2_class_level_mutable_state_hoist_is_refused) is an
# immutable-value ALLOWLIST, so `LIMIT = THRESHOLD + 1` (a BinOp) is refused at
# PLAN time — strictly earlier and stronger than the characterization wall
# this test is about, and asserted as such by
# tests/test_msr2b_review.py::test_d2_the_original_d3_fixture_now_refuses_at_plan_time.
# A METHOD DEFAULT (`cap=THRESHOLD + 1`) does not work either: the
# allowlist covers method defaults too (a default is evaluated once, at
# class-body time, and stored on the function object — the same
# class-level-state hazard as an assignment), so that shape is also refused
# at plan time; see
# tests/test_msr2b2_review.py::test_mutable_method_default_is_refused.
# This fixture therefore uses a CONSTANT default (`cap=1`, which the plan-time
# wall proves immutable and lets through unchanged) on `__init__`, whose BODY —
# not a default, not a class-level assignment, so neither wall's business —
# evaluates `THRESHOLD + cap` at INSTANTIATION time. `_stub_call_args`
# substitutes a fresh `_StubRecorder` for `cap` regardless of the literal
# default (defaults only matter to the plan-time wall, never to how the
# stub run supplies arguments), so this still exercises the exact same
# `_StubRecorder.__add__` TypeError run_class_stub's construct step must
# pin rather than crash on — reached a third way, same wall.
_D3_PLAN_CODE = ("class Widget:\n"
                 "    def __init__(self, cap=1):\n"
                 "        self.cap = THRESHOLD + cap\n"
                 "    def scaled(self, x):\n"
                 "        return x * self.cap\n")


def test_d3_record_class_outputs_walls_a_class_level_binop(tmp_path):
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    site = "from consts import THRESHOLD\n\n\n" + _D3_PLAN_CODE
    (repo / "pkg" / "a.py").write_text(site, encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(site, encoding="utf-8")
    cluster = {"id": "dupExpr", "size": 2, "medoid": "pkg/a.py::Widget",
               "members": [
                   {"anchor": "pkg/a.py::Widget", "file": "pkg/a.py",
                    "line": 4, "kind": "class"},
                   {"anchor": "pkg/b.py::Widget", "file": "pkg/b.py",
                    "line": 4, "kind": "class"}]}
    plan = plan_merge(cluster, repo)
    assert plan["ok"], plan.get("reason")
    rec = record_class_outputs(plan, repo)            # must NOT raise
    assert not rec["ok"], (
        "a class whose body evaluates a binary op over a free global "
        "characterized without refusing")
    # the point of this test: no raw traceback, and the refusal says WHY in plain
    # words — the stub instantiation is what failed. The reason must name
    # the stub and the TypeError, which is a stronger check than a bare
    # `"class" in reason.lower()`.
    assert "stub" in rec["reason"].lower()
    assert "TypeError" in rec["reason"]


# ─────────────────────────────────────────────────────────────────────────
# two cluster members resolving to the SAME unit -> double splice
# ─────────────────────────────────────────────────────────────────────────

def test_d4_same_unit_double_member_does_not_corrupt_the_file(tmp_path):
    # A degenerate cluster naming the SAME (file, unit) twice. A plan of TWO
    # edits with identical [start, end) would make apply_merge splice the
    # span twice, and the second splice would eat the lines FOLLOWING the
    # unit.
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    # foo is followed IMMEDIATELY by TRAILER (no blank cushion), so a second
    # splice of foo's span eats TRAILER outright.
    src = ("def foo():\n"
           "    return 1\n"
           "TRAILER = 'keep me'\n")
    (repo / "pkg" / "a.py").write_text(src, encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(src, encoding="utf-8")
    cluster = {"id": "dupDup", "size": 2, "medoid": "pkg/a.py::foo",
               "members": [
                   {"anchor": "pkg/a.py::foo", "file": "pkg/a.py", "line": 1},
                   {"anchor": "pkg/a.py::foo", "file": "pkg/a.py", "line": 1}]}
    plan = plan_merge(cluster, repo)
    if plan["ok"]:
        # the plan may legitimately refuse the degenerate cluster; but if it
        # says ok, applying it must NOT corrupt the file
        apply_merge(plan, repo)
        text = (repo / "pkg" / "a.py").read_text(encoding="utf-8")
        assert "TRAILER = 'keep me'" in text, (
            "the second splice of the same unit deleted the lines following "
            "it — a silent corruption on apply")
        ast.parse(text)                     # still valid Python
    else:
        assert ("same" in plan["reason"] or "twice" in plan["reason"]
                or "duplicate" in plan["reason"] or "overlap" in plan["reason"])


# ─────────────────────────────────────────────────────────────────────────
# annotations compared INSIDE the callee frame -> bogus bound-rename
# ─────────────────────────────────────────────────────────────────────────

def test_d5_return_annotation_free_name_difference_is_a_real_difference():
    # `data`/`info` in the RETURN ANNOTATION are module globals (evaluated in
    # the enclosing scope at def time), NOT the same-spelled locals assigned
    # in the body. Comparing the annotation inside the pushed callee frame
    # (where `data`/`info` are bound locals) treats two different globals as
    # a clean bound rename -> a false alpha_equivalent.
    a = ("def f() -> data:\n"
         "    data = helper()\n"
         "    return data\n")
    b = ("def f() -> info:\n"
         "    info = helper()\n"
         "    return info\n")
    result = classify_identity_pair(a, "f", b, "f")
    assert result["rung"] != "alpha_equivalent", (
        "a return annotation naming two DIFFERENT module globals classified "
        "as alpha-equivalent — the annotation was compared inside the callee "
        "frame where the same spelling is a bound local")


def test_d5_param_annotation_free_name_difference_is_a_real_difference():
    a = ("def f(x):\n"
         "    x = 1\n"
         "    return g(x)\n").replace("def f(x):", "def f(x: Kelvin):")
    b = a.replace("Kelvin", "Celsius")
    result = classify_identity_pair(a, "f", b, "f")
    assert result["rung"] != "alpha_equivalent", (
        "a parameter annotation naming two different module globals "
        "(Kelvin vs Celsius) classified as alpha-equivalent")


# ─────────────────────────────────────────────────────────────────────────
# walrus target in a comprehension modelled as comprehension-local
# ─────────────────────────────────────────────────────────────────────────

def test_d6_walrus_in_comprehension_collides_with_a_param_binding():
    # PEP 572: `(a := t)` inside a comprehension binds `a` in the ENCLOSING
    # function scope. On side A the walrus target IS the parameter `a`
    # (reassigning it), so `return a` yields the last item; on side B the
    # walrus target `c` is a fresh enclosing local and `return a` yields the
    # untouched original parameter. Modelling the walrus as comprehension-
    # local hides the enclosing collision (a bound to two different names) and
    # passes the pair as alpha-noise.
    a = ("def f(a, b):\n"
         "    r = [(a := t) for t in b]\n"
         "    return a\n")
    b = ("def f(a, b):\n"
         "    r = [(c := t) for t in b]\n"
         "    return a\n")
    result = classify_identity_pair(a, "f", b, "f")
    assert result["rung"] != "alpha_equivalent", (
        "a walrus target colliding with a parameter binding classified as "
        "alpha-equivalent — the walrus was scoped to the comprehension, not "
        "the enclosing function (PEP 572)")


def test_d6_plain_walrus_rename_is_still_alpha_noise():
    # the walrus scoping must not over-refuse: a consistent walrus-name
    # rename with no collision is genuine alpha-noise.
    a = ("def f(items):\n"
         "    r = [n for t in items if (n := t)]\n"
         "    return n\n")
    b = ("def f(items):\n"
         "    r = [m for t in items if (m := t)]\n"
         "    return m\n")
    result = classify_identity_pair(a, "f", b, "f")
    assert result["rung"] == "alpha_equivalent", result


# ─────────────────────────────────────────────────────────────────────────
# class-body annotation types not a STRICT zone
# ─────────────────────────────────────────────────────────────────────────

def test_d7_dataclass_field_type_divergence_is_drift_not_a_substitution():
    # the field TYPE is behaviour (a dataclass field's declared type), never
    # a clean substitution point — only its VALUE may vary. `amount: int` vs
    # `amount: str` must never be reported as a parameterizable substitution.
    a = ("class D:\n"
         "    amount: int = 0\n")
    b = ("class D:\n"
         "    amount: str = 0\n")
    result = classify_identity_pair(a, "D", b, "D", kind="class")
    assert result["rung"] == "genuinely_drifted", (
        "a class-body annotation TYPE difference (int vs str) was reported as "
        "a clean substitution point instead of drift; got " + str(result))


def test_d7_class_field_value_difference_is_still_a_substitution():
    # only the VALUE varies -> still a legitimate parameterizable point.
    a = ("class D:\n"
         "    code: str = ALPHA\n")
    b = ("class D:\n"
         "    code: str = BETA\n")
    result = classify_identity_pair(a, "D", b, "D", kind="class")
    assert result["rung"] == "parameterizable", result


# ─────────────────────────────────────────────────────────────────────────
# general body_tree=None silent-skip in plan_merge's portability gate
# ─────────────────────────────────────────────────────────────────────────

def test_d8_unparseable_consolidated_body_refuses_not_skips_the_gate(
        tmp_path, monkeypatch):
    # The portability gate parses the consolidated unit's own source. If that
    # parse fails from ANY cause, the gate must not silently set body_tree=None
    # and SKIP the free-name portability check entirely — that green-lights a
    # hoist of a class that references a global its new module will not have.
    # Simulate "any cause" by making the SECOND parse (the block re-parse)
    # fail while the file parse still succeeds.
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    src = ("OTHER = 1\n\n\n"
           "class Widget:\n"
           "    def scaled(self, x):\n"
           "        return x * MISSING_GLOBAL\n")
    (repo / "pkg" / "a.py").write_text(src, encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(src, encoding="utf-8")
    cluster = {"id": "dupNone", "size": 2, "medoid": "pkg/a.py::Widget",
               "members": [
                   {"anchor": "pkg/a.py::Widget", "file": "pkg/a.py",
                    "line": 4, "kind": "class"},
                   {"anchor": "pkg/b.py::Widget", "file": "pkg/b.py",
                    "line": 4, "kind": "class"}]}
    real_parse = ast.parse

    def fake_parse(source, *args, **kwargs):
        # the block re-parse gets ONLY the class source (starts with `class
        # Widget`); the file/member parses start with `OTHER` and are left
        # alone, so member resolution still works and plan_merge reaches the
        # gate.
        if isinstance(source, str) and source.lstrip().startswith(
                "class Widget"):
            raise SyntaxError("simulated block re-parse failure")
        return real_parse(source, *args, **kwargs)

    monkeypatch.setattr(merge.ast, "parse", fake_parse)
    plan = plan_merge(cluster, repo)
    assert not plan["ok"], (
        "a class whose consolidated body would not re-parse skipped the "
        "portability gate and went green — the general body_tree=None gap")


# ─────────────────────────────────────────────────────────────────────────
# async test template carries a hand-typed divergent stub copy
# ─────────────────────────────────────────────────────────────────────────

def test_d9_async_template_stub_runtime_is_engine_sourced(tmp_path):
    # The generated async characterization test must emit its stub runtime
    # FROM the engine's own source (like the class lane already does), not a
    # second hand-typed copy that silently diverges. Prove it by checking the
    # engine's real _StubRecorder / run_async_stub source appears verbatim in
    # the generated file.
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    body = ('DATA_KEY = "shared"\n\n\n'
            'async def handler(core, entry):\n'
            '    return await core.data[DATA_KEY].unload(entry)\n')
    (repo / "pkg" / "a.py").write_text(body, encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(body, encoding="utf-8")
    cluster = {"id": "dupAsyncSrc", "size": 2, "medoid": "pkg/a.py::handler",
               "members": [
                   {"anchor": "pkg/a.py::handler", "file": "pkg/a.py",
                    "line": 4},
                   {"anchor": "pkg/b.py::handler", "file": "pkg/b.py",
                    "line": 4}]}
    plan = plan_merge(cluster, repo)
    assert plan["ok"], plan.get("reason")
    rec = record_async_outputs(plan, repo)
    assert rec["ok"], rec.get("reason")
    test_code = make_async_test_file(plan, rec)
    for obj in (merge._StubRecorder, merge.run_async_stub):
        assert inspect.getsource(obj).rstrip() in test_code, (
            f"the async template carries a hand-typed copy of "
            f"{obj.__name__} divergent from the engine source — a "
            f"maintenance false-green hazard")


# ─────────────────────────────────────────────────────────────────────────
# gate_check must not discard resolve_line's `verified` flag
# ─────────────────────────────────────────────────────────────────────────

def _git(repo, *args):
    import subprocess
    subprocess.run(["git", "-C", str(repo)] + list(args), check=True,
                   capture_output=True)


def _commit_repo(repo, files: dict):
    for rel, text in files.items():
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t",
         "commit", "-qm", "base")


def _write_map(scan, unit):
    import json
    (scan / "map").mkdir(parents=True, exist_ok=True)
    (scan / "results").mkdir(parents=True, exist_ok=True)
    (scan / "map" / "ratified_map.json").write_text(
        json.dumps({"repo": "", "units": [unit], "families": [],
                    "stats": {"units": 1}}), encoding="utf-8")


def test_d10_substring_only_python_anchor_does_not_silently_pass(
        tmp_path, monkeypatch):
    # a .py mapped unit whose anchor resolves ONLY by substring (there is no
    # real module-level def/class named `ghost_unit`) is AST-UNVERIFIED.
    # Fingerprinted as if located, it would let the gate certify `ok`
    # clean — a blind spot an attacker can regenerate against for free. The
    # gate buckets it low-confidence so it cannot silently pass.
    for var in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        monkeypatch.delenv(var, raising=False)
    from ambitgraph.gate_check import gate_check
    repo = tmp_path / "repo"
    _commit_repo(repo, {"app/a.py":
                        "# ghost_unit: a legacy note kept only for humans\n"
                        "def real_thing(a, b):\n"
                        "    return a + b + a * b\n"})
    scan = tmp_path / "scan"
    _write_map(scan, {"anchor": "app/a.py::ghost_unit", "file": "app/a.py",
                      "hook": "ghost_unit"})
    # a clean, unrelated change — no regeneration of anything
    (repo / "app" / "clean.py").write_text("VALUE = 42\n", encoding="utf-8")
    _git(repo, "add", "-A")
    out = gate_check(scan, repo, base="HEAD")
    assert out["ok"] is False, (
        "a substring-only (AST-unverified) .py mapped anchor was "
        "fingerprinted as located and the gate certified the change clean — "
        "a silent blind spot in the CI regeneration check")


def test_d10_non_py_unit_that_is_always_unverified_still_passes(
        tmp_path, monkeypatch):
    # that bucketing must NOT force ok=False on a non-.py unit, which
    # resolve_line never AST-verifies (verified is always False there by
    # design).
    for var in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        monkeypatch.delenv(var, raising=False)
    from ambitgraph.gate_check import gate_check
    repo = tmp_path / "repo"
    _commit_repo(repo, {"web/page.jsp":
                        "<%-- renderPanel builds the dashboard panel --%>\n"
                        "<div class=\"panel\">\n"
                        "  <span>${title}</span>\n"
                        "</div>\n"})
    scan = tmp_path / "scan"
    _write_map(scan, {"anchor": "web/page.jsp::renderPanel",
                      "file": "web/page.jsp", "hook": "renderPanel"})
    (repo / "web" / "other.txt").write_text("nothing\n", encoding="utf-8")
    _git(repo, "add", "-A")
    out = gate_check(scan, repo, base="HEAD")
    assert out["ok"] is True, (
        "a non-.py unit (always verified=False by design) was wrongly forced "
        "to fail the gate")


# ─────────────────────────────────────────────────────────────────────────
# resolve_line decorator-space vs def-space mismatch (false-REFUSAL)
# ─────────────────────────────────────────────────────────────────────────

def test_d11_decorated_multiply_bound_def_resolves_from_its_decorator_line():
    # a recorded line landing on a DECORATED candidate's own decorator falls
    # in neither candidate's def-line window, and matching on def lines alone
    # would refuse a resolvable anchor as ambiguous (a false REFUSAL — never
    # a mis-merge). One consistent decorator-inclusive span resolves it.
    src = ("def foo():\n"
           "    return 1\n"
           "\n"
           "@deco\n"
           "def foo():\n"
           "    return 2\n")
    block = extract_def(src, "foo", hint_line=4)     # 4 = the @deco line
    assert block is not None
    assert "return 2" in block["code"]


def test_d11_genuinely_ambiguous_name_with_no_containing_hint_still_refuses():
    # the decorator-inclusive span must not over-resolve: a hint inside
    # NEITHER candidate's span is still ambiguous and still refuses (the safe
    # direction preserved).
    src = ("def foo():\n"
           "    return 1\n"
           "\n"
           "def foo():\n"
           "    return 2\n")
    with pytest.raises(AmbiguousAnchor):
        extract_def(src, "foo", hint_line=99)


# ─────────────────────────────────────────────────────────────────────────
# smaller shapes — independent confirmation that each fails safe (no false-green)
# ─────────────────────────────────────────────────────────────────────────

def test_minor_param_default_reading_a_same_named_global_is_not_alpha_noise():
    # a parameter default `k=k` reads the ENCLOSING global `k` (defaults
    # evaluate in the enclosing scope), so two different globals there are a
    # real difference, never a bound rename. Fails safe (a difference, not a
    # false alpha_equivalent).
    a = "def f(x, k=ALPHA):\n    return x + k\n"
    b = "def f(x, k=BETA):\n    return x + k\n"
    result = classify_identity_pair(a, "f", b, "f")
    assert result["rung"] != "alpha_equivalent", result


def test_minor_global_declaration_divergence_is_refused_not_merged():
    # a `global`/`nonlocal` whose spelling differs and is not bound in a
    # tracked frame is refused (drift) — the conservative false-negative is
    # the SAFE direction (never a false-green).
    a = "def f():\n    global ALPHA\n    ALPHA = 1\n    return ALPHA\n"
    b = "def f():\n    global BETA\n    BETA = 1\n    return BETA\n"
    result = classify_identity_pair(a, "f", b, "f")
    assert result["rung"] == "genuinely_drifted", result


def test_minor_nfkc_identifier_comparison_matches_python_own_resolution():
    # NFKC asymmetry is fail-safe: Python's OWN parser NFKC-normalizes every
    # identifier before it reaches the AST, so `ℕame` and `Name` are the SAME
    # name to the interpreter — and `ast.parse` hands the comparison the
    # already-normalized `.id`. Treating them as equal therefore matches
    # exactly what the running code does; there is no hidden divergence to
    # miss (no false-green), which is why this stays a documented non-issue.
    a = "def f(x):\n    return ℕame\n"            # DOUBLE-STRUCK N + ame
    b = "def f(x):\n    return Name\n"
    assert ast.parse(a).body[0].body[0].value.id \
        == ast.parse(b).body[0].body[0].value.id == "Name"
    result = classify_identity_pair(a, "f", b, "f")
    assert result["rung"] == "alpha_equivalent", result
