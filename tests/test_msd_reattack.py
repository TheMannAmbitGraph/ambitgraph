"""The merge walls around def-time and class-level state, beyond the wall on
parameter-default mutability. Each group of tests below pins one shape the
walls must refuse:

  * **Decorators and annotations.** Parameter DEFAULTS are not the only
    def-time-evaluated-once expressions: DECORATORS and ANNOTATIONS are the
    two sibling families. Unwalled, they sail past `plan_merge` and then
    crash `record_outputs` with a raw `NameError` out of
    `_load_fn_from_source`, which execs the re-extracted def text alone in
    an EMPTY namespace. `record_outputs` must instead give the plain-words
    refusal its own docstring promises ("never a raw traceback out of the
    CLI's top level").

  * **Class-level state bound by a compound statement.** The class-state
    wall (`_unprovable_class_state`) must look past the class body's
    top-level `Assign`/`AnnAssign`/`FunctionDef` statements to state bound
    by a `for`, `while`, `with`, `try`, or a bare walrus `Expr`. A
    DIFFERENT, later wall -- `class_characterization_wall`, exercised via
    `record_class_outputs` -- refuses every one of these too, so a miss is
    not a false green end to end; but the refusal would then come from the
    wrong wall with the wrong message, and the state wall's own docstring
    says both are examined.

  * **Refusal wording.** The refusal prose must not leak Python AST class
    names verbatim: "its value is a List", "its value is a Call", "its
    value is a Attribute" are ungrammatical (Attribute needs "an") and not
    plain words (the tool's internal node-kind name, not the language's
    `list`).

  * **Writes into an outer object.** A class-body assignment (or
    starred-unpacking element) whose target writes into an OUTER object --
    `sys.registry = []`, `a, *sys.argv = (1, 2, 3)` -- must not slip past
    both walls and merge end to end as a false green. Hoisting turns that
    write from once-per-site into once-shared.

The GUARD tests pin each wall's contract the other way: an innocuous shape
of the same general kind must keep merging — refusing the shapes above must
not turn either wall into a refuse-everything wall.
"""
from ambitgraph.merge import plan_merge, record_outputs


# ─────────────────────────────────────────────────────────────────────────
# helpers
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


def _function_cluster(tmp_path, cid, source, fname):
    """Two byte-identical copies of `source` (which must define top-level
    `fname`) at the repo root, planned as a function cluster."""
    repo = tmp_path / "repo"
    repo.mkdir(parents=True)
    (repo / "a.py").write_text(source, encoding="utf-8")
    (repo / "b.py").write_text(source, encoding="utf-8")
    line = next(i for i, ln in enumerate(source.split("\n"), start=1)
                if ln.startswith(f"def {fname}"))
    cluster = {"id": cid, "size": 2, "medoid": f"a.py::{fname}",
               "members": [
                   {"anchor": f"a.py::{fname}", "file": "a.py",
                    "line": line, "kind": "function"},
                   {"anchor": f"b.py::{fname}", "file": "b.py",
                    "line": line, "kind": "function"}]}
    return plan_merge(cluster, repo)


# ─────────────────────────────────────────────────────────────────────────
# Decorators and annotations: record_outputs refuses in plain words, never
# with a raw NameError
# ─────────────────────────────────────────────────────────────────────────

def test_decorated_function_refuses_in_plain_words_not_a_traceback(tmp_path):
    src = ("import functools\n\n\n"
           "@functools.lru_cache(maxsize=None)\n"
           "def collect(v):\n"
           "    return v\n")
    plan = _function_cluster(tmp_path, "dupDecorated", src, "collect")
    assert plan["ok"], plan.get("reason")     # plan_merge sails past this
    rec = record_outputs(plan, tmp_path / "repo", [[1]])
    # without the decorator wall this line raises a raw NameError instead of returning
    assert rec["ok"] is False, "must refuse honestly, not crash"
    assert "collect" in rec["reason"]


def test_annotated_function_refuses_in_plain_words_not_a_traceback(tmp_path):
    src = ("from typing import Optional\n\n\n"
           "def collect(v: Optional[int]) -> int:\n"
           "    return v or 0\n")
    plan = _function_cluster(tmp_path, "dupAnnotated", src, "collect")
    assert plan["ok"], plan.get("reason")     # plan_merge sails past this
    rec = record_outputs(plan, tmp_path / "repo", [[1]])
    # without the annotation wall this line raises a raw NameError instead of returning
    assert rec["ok"] is False, "must refuse honestly, not crash"
    assert "collect" in rec["reason"]


def test_plain_undecorated_unannotated_function_still_merges(tmp_path):
    # GUARD: the decorator and annotation wall must not over-refuse the
    # mainstream case.
    src = "def collect(v):\n    return v + 1\n"
    plan = _function_cluster(tmp_path, "dupPlainFn", src, "collect")
    assert plan["ok"], plan.get("reason")
    rec = record_outputs(plan, tmp_path / "repo", [[1]])
    assert rec["ok"], rec.get("reason")


def test_builtin_annotated_function_still_merges(tmp_path):
    # GUARD: an annotation resolving purely against builtins (no NameError
    # in isolation) must not be refused just for existing.
    src = "def collect(v: int) -> int:\n    return v + 1\n"
    plan = _function_cluster(tmp_path, "dupBuiltinAnnotated", src, "collect")
    assert plan["ok"], plan.get("reason")
    rec = record_outputs(plan, tmp_path / "repo", [[1]])
    assert rec["ok"], rec.get("reason")


# ─────────────────────────────────────────────────────────────────────────
# Class-level state bound by for/while/with/try/walrus is refused by the
# class STATE wall itself, not only by the later characterization wall
# ─────────────────────────────────────────────────────────────────────────

def test_starred_for_loop_target_is_refused_by_the_state_wall(tmp_path):
    src = ("class Reg:\n"
           "    for a, *r in [(1, 2, 3)]:\n"
           "        pass\n\n"
           "    def add(self, v):\n"
           "        self.r.append(v)\n"
           "        return len(self.r)\n")
    plan = _class_cluster(tmp_path, "dupForStar", src)
    assert not plan["ok"], (
        "a `for a, *r in ...` target binds `r` to a fresh, independently "
        "mutable list at each site exactly like a starred assignment does")
    assert "r" in plan["reason"] and "immutable" in plan["reason"]


def test_plain_for_loop_target_is_refused_by_the_state_wall(tmp_path):
    src = ("class Reg:\n"
           "    for row in ([1], [2]):\n"
           "        pass\n\n"
           "    def add(self, v):\n"
           "        self.row.append(v)\n"
           "        return len(self.row)\n")
    plan = _class_cluster(tmp_path, "dupForPlain", src)
    assert not plan["ok"], (
        "the for-loop target `row` persists after the loop, bound to "
        "whichever item ran last — v0 cannot prove that value immutable")
    assert "row" in plan["reason"] and "immutable" in plan["reason"]


def test_try_except_class_assignment_is_refused_by_the_state_wall(tmp_path):
    src = ("class Reg:\n"
           "    try:\n"
           "        cache = {}\n"
           "    except Exception:\n"
           "        cache = None\n\n"
           "    def add(self, k, v):\n"
           "        self.cache[k] = v\n"
           "        return self.cache\n")
    plan = _class_cluster(tmp_path, "dupTryAssign", src)
    assert not plan["ok"], (
        "`cache = {}` inside a class-body try/except still runs at "
        "class-definition time and binds class-level state")
    assert "cache" in plan["reason"] and "immutable" in plan["reason"]


def test_while_loop_class_assignment_is_refused_by_the_state_wall(tmp_path):
    src = ("class Reg:\n"
           "    n = 0\n"
           "    while n < 1:\n"
           "        cache = {}\n"
           "        n += 1\n\n"
           "    def add(self, k, v):\n"
           "        self.cache[k] = v\n"
           "        return self.cache\n")
    plan = _class_cluster(tmp_path, "dupWhileAssign", src)
    assert not plan["ok"], (
        "`cache = {}` inside a class-body while loop still runs at "
        "class-definition time and binds class-level state")
    assert "cache" in plan["reason"] and "immutable" in plan["reason"]


def test_starred_with_as_target_is_refused_by_the_state_wall(tmp_path):
    src = ("import contextlib\n\n\n"
           "class Reg:\n"
           "    with contextlib.nullcontext((1, 2, 3)) as (a, *r):\n"
           "        pass\n\n"
           "    def add(self, v):\n"
           "        self.r.append(v)\n"
           "        return len(self.r)\n")
    plan = _class_cluster(tmp_path, "dupWithStar", src)
    assert not plan["ok"], (
        "a `with ... as (a, *r)` target binds `r` to a fresh, "
        "independently mutable list at each site")
    assert "r" in plan["reason"] and "immutable" in plan["reason"]


def test_walrus_class_expr_is_refused_by_the_state_wall(tmp_path):
    src = ("class Reg:\n"
           "    (cache := [])\n\n"
           "    def add(self, v):\n"
           "        self.cache.append(v)\n"
           "        return len(self.cache)\n")
    plan = _class_cluster(tmp_path, "dupWalrus", src)
    assert not plan["ok"], (
        "a bare `(cache := [])` expression statement binds `cache` to a "
        "mutable list at class-definition time exactly like an assignment")
    assert "cache" in plan["reason"] and "immutable" in plan["reason"]


def test_class_scoped_import_in_if_still_merges(tmp_path):
    # GUARD: the class-state wall must not start refusing the extremely common
    # `if TYPE_CHECKING: import ...` shape, which binds no class attribute.
    src = ("class Reg:\n"
           "    if False:\n"
           "        import os\n\n"
           "    def go(self):\n"
           "        return 1\n")
    plan = _class_cluster(tmp_path, "dupIfImport", src)
    assert plan["ok"], plan.get("reason")


# ─────────────────────────────────────────────────────────────────────────
# Refusal prose uses the language's words, never raw AST class names
# ─────────────────────────────────────────────────────────────────────────

def test_list_default_wording_uses_the_language_word_not_the_ast_name(tmp_path):
    src = "def collect(v, into=[]):\n    into.append(v)\n    return into\n"
    plan = _function_cluster(tmp_path, "dupWordList", src, "collect")
    assert not plan["ok"]
    assert "a list" in plan["reason"]
    assert "a List" not in plan["reason"]


def test_call_default_wording_uses_the_language_word_not_the_ast_name(tmp_path):
    src = "def collect(v, into=list()):\n    into.append(v)\n    return into\n"
    plan = _function_cluster(tmp_path, "dupWordCall", src, "collect")
    assert not plan["ok"]
    assert "a call" in plan["reason"]
    assert "a Call" not in plan["reason"]


def test_attribute_default_wording_is_grammatical(tmp_path):
    src = ("import decimal\n\n\n"
           "def collect(v, scale=decimal.Decimal):\n"
           "    return v\n")
    plan = _function_cluster(tmp_path, "dupWordAttr", src, "collect")
    assert not plan["ok"]
    assert "an attribute reference" in plan["reason"]
    assert "a Attribute" not in plan["reason"]


# ─────────────────────────────────────────────────────────────────────────
# A class-body write into an OUTER object is refused, never merged as a
# false green through plan_merge
# ─────────────────────────────────────────────────────────────────────────

def test_class_assignment_into_outer_object_is_refused(tmp_path):
    src = ("import sys\n\n\n"
           "class Reg:\n"
           "    sys.registry = []\n\n"
           "    def add(self, v):\n"
           "        return v\n")
    plan = _class_cluster(tmp_path, "dupOuterWrite", src)
    assert not plan["ok"], (
        "`sys.registry = []` writes into an object the class does not "
        "own — hoisting turns a per-site write into one shared write")
    assert "sys.registry" in plan["reason"]


def test_class_starred_attribute_target_is_refused(tmp_path):
    src = ("import sys\n\n\n"
           "class Reg:\n"
           "    a, *sys.argv = (1, 2, 3)\n\n"
           "    def add(self, v):\n"
           "        return v\n")
    plan = _class_cluster(tmp_path, "dupOuterWriteStar", src)
    assert not plan["ok"], (
        "the starred element `*sys.argv` still writes into an object the "
        "class does not own, not a fresh class-level list")
    assert "sys.argv" in plan["reason"]


def test_class_attribute_binding_still_merges(tmp_path):
    # GUARD: an ordinary class attribute binding (not a write into some
    # OTHER object) must keep merging.
    src = ("class Reg:\n"
           "    label = \"x\"\n\n"
           "    def go(self):\n"
           "        return self.label\n")
    plan = _class_cluster(tmp_path, "dupOwnAttr", src)
    assert plan["ok"], plan.get("reason")
