"""The immutable-value ALLOWLIST of the merge planner (the check that a
hoisted unit carries no mutable shared state): three holes in it that must
stay closed. Every test here is a regression pin, red against an allowlist
that lacks the matching check:

  * **False green: a starred target** — a STARRED unpacking target
    (`a, *rest = (1, 2, 3)`) binds a fresh `list` by language definition no
    matter how immutable the assigned value is. `_assign_target_names`
    walks INTO `ast.Starred` to collect the bound name; an allowlist that
    then asks only whether the RIGHT-HAND VALUE is provably immutable says
    yes for a tuple of constants, and two independently-mutable
    class-level lists (`rest` at each site) unify into one shared list.

  * **False green, same class: a mutable method default** — a MUTABLE
    METHOD DEFAULT (`def add(self, v, into=[])`) is class-level state
    exactly the way a class-body assignment is: Python evaluates a default
    expression once, at class-body execution time, and stores the result
    on the method's own function object. `_unprovable_class_state` must
    inspect a `FunctionDef`'s defaults, not only `ast.Assign`/
    `ast.AnnAssign` statements.

  * **The byte-analogous twin: a top-level function default** — a plain
    TOP-LEVEL function with a mutable default (`def collect(v, into=[])`)
    hoists into one shared function object the same way; a check that
    lives only inside `if kind == "class":` examines no function's own
    defaults.

The GUARD tests pin the allowlist's contract the other way: a starred
target over the SAME value shape without a star, an ordinary tuple-unpack
of constants, and a constant method/function default must all keep
merging — refusing the three shapes above must not turn the allowlist into
a refuse-everything wall.
"""
from ambitgraph.merge import plan_merge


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
# A starred unpacking target binds a fresh list no matter how immutable
# the assigned value is
# ─────────────────────────────────────────────────────────────────────────

def test_starred_simple_unpack_target_is_refused(tmp_path):
    src = ("class Reg:\n"
           "    first, *rest = (1, 2, 3)\n\n"
           "    def add(self, v):\n"
           "        self.rest.append(v)\n"
           "        return len(self.rest)\n")
    plan = _class_cluster(tmp_path, "dupStar1", src)
    assert not plan["ok"], (
        "`first, *rest = (1, 2, 3)` binds `rest` to a fresh, independently "
        "mutable list at each site — a tuple-of-constants value does not "
        "make the STARRED target immutable, and hoisting unifies the two "
        "sites' lists into one")
    assert "rest" in plan["reason"] and "immutable" in plan["reason"]


def test_starred_nested_unpack_target_is_refused(tmp_path):
    src = ("class Reg:\n"
           "    a, (b, *c) = (1, (2, 3))\n\n"
           "    def add(self, v):\n"
           "        self.c.append(v)\n"
           "        return len(self.c)\n")
    plan = _class_cluster(tmp_path, "dupStar2", src)
    assert not plan["ok"], "a nested starred target still binds a fresh list"
    assert "c" in plan["reason"] and "immutable" in plan["reason"]


def test_starred_list_display_target_is_refused(tmp_path):
    src = ("class Reg:\n"
           "    [a, *r] = (1, 2)\n\n"
           "    def add(self, v):\n"
           "        self.r.append(v)\n"
           "        return len(self.r)\n")
    plan = _class_cluster(tmp_path, "dupStar3", src)
    assert not plan["ok"], "a list-display starred target still binds a list"
    assert "r" in plan["reason"] and "immutable" in plan["reason"]


def test_bare_starred_target_is_refused(tmp_path):
    src = ("class Reg:\n"
           "    *r, = (1, 2)\n\n"
           "    def add(self, v):\n"
           "        self.r.append(v)\n"
           "        return len(self.r)\n")
    plan = _class_cluster(tmp_path, "dupStar4", src)
    assert not plan["ok"], "a bare trailing-comma starred target still binds a list"
    assert "r" in plan["reason"] and "immutable" in plan["reason"]


def test_non_starred_tuple_unpack_of_constants_still_merges(tmp_path):
    # GUARD: the starred-target refusal must not over-refuse — a plain
    # tuple unpack with no
    # star binds each name to its own element, none of them a fresh list.
    src = ("class Reg:\n"
           "    a, b = (1, 2)\n\n"
           "    def go(self):\n"
           "        return self.a + self.b\n")
    plan = _class_cluster(tmp_path, "dupNoStar", src)
    assert plan["ok"], plan.get("reason")


# ─────────────────────────────────────────────────────────────────────────
# A mutable METHOD DEFAULT is class-level state the allowlist must
# inspect
# ─────────────────────────────────────────────────────────────────────────

def test_mutable_method_default_is_refused(tmp_path):
    src = ("class Reg:\n"
           "    def add(self, v, into=[]):\n"
           "        into.append(v)\n"
           "        return into\n")
    plan = _class_cluster(tmp_path, "dupMD", src)
    assert not plan["ok"], (
        "`def add(self, v, into=[])` evaluates the default `[]` ONCE, at "
        "class-body execution time, and stores it on the method's own "
        "function object — every site's calls share and mutate the SAME "
        "list, exactly the class-level-state leak d2 already refuses for a "
        "plain assignment")
    assert "add" in plan["reason"] and "into" in plan["reason"]
    assert "immutable" in plan["reason"]


def test_mutable_method_default_dict_is_refused(tmp_path):
    src = ("class Reg:\n"
           "    def note(self, k, v, cache={}):\n"
           "        cache[k] = v\n"
           "        return cache\n")
    plan = _class_cluster(tmp_path, "dupMD2", src)
    assert not plan["ok"]
    assert "note" in plan["reason"] and "cache" in plan["reason"]


def test_constant_method_default_still_merges(tmp_path):
    # GUARD: an ordinary constant default is mergeable and must stay
    # mergeable.
    src = ("class Reg:\n"
           "    def scaled(self, x, factor=2):\n"
           "        return x * factor\n")
    plan = _class_cluster(tmp_path, "dupConstDefault", src)
    assert plan["ok"], plan.get("reason")


def test_no_default_method_still_merges(tmp_path):
    # GUARD: a required parameter with no default at all must not be
    # mistaken for one.
    src = ("class Reg:\n"
           "    def go(self, x):\n"
           "        return x + 1\n")
    plan = _class_cluster(tmp_path, "dupNoDefault", src)
    assert plan["ok"], plan.get("reason")


# ─────────────────────────────────────────────────────────────────────────
# The byte-analogous twin in the FUNCTION lane
# ─────────────────────────────────────────────────────────────────────────

def test_top_level_function_mutable_default_is_refused(tmp_path):
    src = "def collect(v, into=[]):\n    into.append(v)\n    return list(into)\n"
    plan = _function_cluster(tmp_path, "dupFD", src, "collect")
    assert not plan["ok"], (
        "a top-level function's mutable default hoists into ONE shared "
        "function object across every site — d2's whole wall lived inside "
        "`if kind == \"class\":` and never examined a function's own "
        "defaults")
    assert "collect" in plan["reason"] and "into" in plan["reason"]
    assert "immutable" in plan["reason"]


def test_top_level_function_constant_default_still_merges(tmp_path):
    # GUARD: the function lane must not become a refuse-everything wall.
    src = "def scaled(x, factor=2):\n    return x * factor\n"
    plan = _function_cluster(tmp_path, "dupFDConst", src, "scaled")
    assert plan["ok"], plan.get("reason")
