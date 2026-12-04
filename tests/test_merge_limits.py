"""The honest-limits surface: ONE list of refusal classes, in the two places
a user actually meets them, each one reproduced against the real engine.

A limit written only in the `merge.py` comments beside the wall that
enforces it is out of a user's sight: a user who runs `ambit merge` and
gets a refusal meets the limit in QUICKSTART.md or in the module's own
docstring, so both of those must name the whole set.

This guard makes the consolidated list mechanical, in three directions:

1. **Every documented class is REAL** — each label carries a live
   reproduction driven through the real `plan_merge` / `record_outputs` /
   `record_class_outputs`, asserting the refusal fires and its plain-words
   reason carries the words the docs promise. A limit the engine does not
   actually have cannot be documented here.
2. **The two surfaces agree** — QUICKSTART.md's list and `merge.py`'s module
   docstring name the SAME set of classes. Adding a wall and documenting it
   in one place only goes red.
3. **The checker is not vacuous** — the parsers are self-tested against a
   deliberately stale copy.

It says nothing about whether the *prose* is good. That stays a reviewer's
job. It says only that the list is complete, agreed, and true.
"""
import re
from pathlib import Path

import pytest

import ambitgraph.merge as merge_mod
from ambitgraph.merge import (plan_merge, record_class_outputs,
                              record_outputs)

ROOT = Path(__file__).resolve().parents[1]
QUICKSTART = ROOT / "QUICKSTART.md"

QUICKSTART_HEADING = "### What the merge refuses — the honest limit list"
DOCSTRING_MARKER = "REFUSAL CLASSES"


# ─────────────────────────────────────────────────────────────────────────
# fixture helpers — a repo on disk and a cluster over it, nothing mocked
# ─────────────────────────────────────────────────────────────────────────

def _repo(tmp_path, files: dict) -> Path:
    repo = tmp_path / "repo"
    for rel, text in files.items():
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return repo


def _cluster(cid, sites, kind="function", line=1):
    """sites: [(rel_path, unit_name), ...]; the first is the medoid."""
    members = [{"anchor": f"{rel}::{name}", "file": rel, "line": line,
                "kind": kind} for rel, name in sites]
    return {"id": cid, "size": len(members), "medoid": members[0]["anchor"],
            "members": members}


def _plan(tmp_path, files, cid, sites, kind="function", line=1):
    repo = _repo(tmp_path, files)
    return plan_merge(_cluster(cid, sites, kind, line), repo), repo


# ─────────────────────────────────────────────────────────────────────────
# one reproduction per documented refusal class
# ─────────────────────────────────────────────────────────────────────────

def _drifted(tmp_path):
    plan, _ = _plan(tmp_path, {"a.py": "def total(x):\n    return x + 1\n",
                               "b.py": "def total(x):\n    return x + 2\n"},
                    "dupDrift", [("a.py", "total"), ("b.py", "total")])
    return plan


def _renamed(tmp_path):
    plan, _ = _plan(tmp_path,
                    {"a.py": "def calc(a, b):\n    return a + b\n",
                     "b.py": "def calc(x, y):\n    return x + y\n"},
                    "dupAlpha", [("a.py", "calc"), ("b.py", "calc")])
    return plan


def _mixed_shapes(tmp_path):
    plan, _ = _plan(tmp_path, {"a.py": "class Thing:\n    pass\n",
                               "b.py": "def Thing():\n    pass\n"},
                    "dupMixed", [("a.py", "Thing"), ("b.py", "Thing")])
    return plan


def _not_top_level(tmp_path):
    src = ("def outer():\n"
           "    def inner(x):\n"
           "        return x\n"
           "    return inner\n")
    plan, _ = _plan(tmp_path, {"a.py": src, "b.py": src},
                    "dupNested", [("a.py", "inner"), ("b.py", "inner")],
                    line=2)
    return plan


def _ambiguous(tmp_path):
    src = ("def f(x):\n    return x\n\n\ndef f(x):\n    return x\n")
    repo = _repo(tmp_path, {"a.py": src, "b.py": src})
    cluster = _cluster("dupAmbig", [("a.py", "f"), ("b.py", "f")])
    for m in cluster["members"]:                 # no usable hint line
        m["line"] = None
    return plan_merge(cluster, repo)


def _unreadable_file(tmp_path):
    plan, _ = _plan(tmp_path, {"a.py": "def f(:\n    pass\n",
                               "b.py": "def f(x):\n    return x\n"},
                    "dupBadSyntax", [("a.py", "f"), ("b.py", "f")])
    return plan


def _unportable_free_name(tmp_path):
    body = "\n\n\ndef total(x):\n    return x + DATA\n"
    plan, _ = _plan(tmp_path, {"a.py": 'DATA = "alpha"' + body,
                               "b.py": 'DATA = "beta"' + body},
                    "dupFree", [("a.py", "total"), ("b.py", "total")],
                    line=4)
    return plan


def _class_state(tmp_path):
    src = ("class Reg:\n"
           "    _registry = {}\n\n"
           "    def add(self, k, v):\n"
           "        self._registry[k] = v\n")
    plan, _ = _plan(tmp_path, {"pkg/a.py": src, "pkg/b.py": src},
                    "dupMut", [("pkg/a.py", "Reg"), ("pkg/b.py", "Reg")],
                    kind="class")
    return plan


def _outer_object_write(tmp_path):
    src = "import sys\n\n\nclass Reg:\n    sys.registry = []\n"
    plan, _ = _plan(tmp_path, {"pkg/a.py": src, "pkg/b.py": src},
                    "dupOuter", [("pkg/a.py", "Reg"), ("pkg/b.py", "Reg")],
                    kind="class", line=4)
    return plan


def _mutable_default(tmp_path):
    src = ("def collect(v, into=[]):\n"
           "    into.append(v)\n"
           "    return into\n")
    plan, _ = _plan(tmp_path, {"a.py": src, "b.py": src},
                    "dupDefault", [("a.py", "collect"), ("b.py", "collect")])
    return plan


def _import_cycle(tmp_path):
    body = ("from pkg_b.base import Base\n\n\n"
            "class {name}(Base):\n"
            "    def go(self):\n"
            "        return 1\n")
    plan, _ = _plan(tmp_path,
                    {"pkg_b/base.py": "class Base:\n    pass\n",
                     "pkg_a/mod.py": body.format(name="Widget"),
                     "pkg_b/mod.py": body.format(name="Gadget")},
                    "dupCyc",
                    [("pkg_a/mod.py", "Widget"), ("pkg_b/mod.py", "Gadget")],
                    kind="class", line=4)
    return plan


def _unexpressable_import(tmp_path):
    src = "def total(x):\n    return x + 1\n"
    plan, _ = _plan(tmp_path, {"web-inf/a.py": src, "other/b.py": src},
                    "dupPath",
                    [("web-inf/a.py", "total"), ("other/b.py", "total")])
    return plan


def _uncharacterizable_class_body(tmp_path):
    src = "class Reg:\n    class Inner:\n        cache = {}\n"
    plan, repo = _plan(tmp_path, {"pkg/a.py": src, "pkg/b.py": src},
                       "dupInner",
                       [("pkg/a.py", "Reg"), ("pkg/b.py", "Reg")],
                       kind="class")
    assert plan["ok"], plan.get("reason")   # this wall is a LATER gate
    return record_class_outputs(plan, repo)


def _def_time_expression(tmp_path):
    src = ("import functools\n\n\n"
           "@functools.lru_cache(maxsize=None)\n"
           "def collect(v):\n"
           "    return v\n")
    plan, repo = _plan(tmp_path, {"a.py": src, "b.py": src},
                       "dupDecorated",
                       [("a.py", "collect"), ("b.py", "collect")], line=4)
    assert plan["ok"], plan.get("reason")   # this wall is a LATER gate
    return record_outputs(plan, repo, [[1]])


def _behavior_disagrees(tmp_path):
    src = "def total(x):\n    return x + 1\n"
    plan, repo = _plan(tmp_path, {"a.py": src, "b.py": src},
                       "dupDisagree",
                       [("a.py", "total"), ("b.py", "total")])
    assert plan["ok"], plan.get("reason")
    # a site file changes between planning and characterization — the one
    # shape that reaches the agreement check, since plan_merge already
    # required byte-identical bodies (record_outputs' own docstring names
    # this case: it must not trust its caller's plan)
    (repo / "b.py").write_text("def total(x):\n    return x + 99\n",
                               encoding="utf-8")
    return record_outputs(plan, repo, [[1]])


# label → (reproduction, words the plain-words reason must carry)
LIMITS = {
    "drifted copies":
        (_drifted, ["drifted apart beyond their names"]),
    "renamed copies":
        (_renamed, ["alpha-equivalent"]),
    "mixed shapes":
        (_mixed_shapes, ["mixes a class and a function"]),
    "anchors that are not top-level":
        (_not_top_level, ["not a module-level function def or class def"]),
    "ambiguous anchors":
        (_ambiguous, ["ambiguous"]),
    "files this Python cannot read":
        (_unreadable_file, ["does not parse under this Python"]),
    "free names that are not portable":
        (_unportable_free_name, ["bound differently", "DATA"]),
    "class-level state that is not provably immutable":
        (_class_state, ["not provably immutable", "_registry"]),
    "class bodies that write into an object the class does not own":
        (_outer_object_write, ["an object the class does not own",
                               "sys.registry"]),
    "mutable parameter defaults":
        (_mutable_default, ["not provably immutable", "into", "def time"]),
    "cross-package hoists that could close an import cycle":
        (_import_cycle, ["import cycle"]),
    "import paths that are not valid Python":
        (_unexpressable_import, ["valid Python import"]),
    "class bodies the stub run cannot characterize":
        (_uncharacterizable_class_body, ["nested class"]),
    "decorators and annotations evaluated at def time":
        (_def_time_expression, ["decorator or an annotation",
                                "at def time"]),
    "copies that do not behave the same":
        (_behavior_disagrees, ["copies disagree on input"]),
}


@pytest.mark.parametrize("label", sorted(LIMITS))
def test_every_documented_limit_class_reproduces_on_the_real_engine(
        label, tmp_path):
    reproduce, words = LIMITS[label]
    result = reproduce(tmp_path)
    assert result["ok"] is False, (
        f"the docs name {label!r} as a refusal class, but the engine "
        f"returned ok on its own reproduction — a documented limit that "
        f"does not exist is a false claim in a customer-facing file")
    reason = result["reason"]
    for w in words:
        assert w in reason, (
            f"{label!r} refuses, but its plain-words reason does not carry "
            f"{w!r} — the docs and the refusal a user reads would not match."
            f"\n  reason: {reason}")


# ─────────────────────────────────────────────────────────────────────────
# the two surfaces name the same set
# ─────────────────────────────────────────────────────────────────────────

def _labels_in_quickstart(text: str) -> set:
    i = text.index(QUICKSTART_HEADING)
    rest = text[i + len(QUICKSTART_HEADING):]
    end = rest.find("\n## ")
    section = rest if end < 0 else rest[:end]
    return set(re.findall(r"^- \*\*([^*]+)\*\* —", section, re.M))


def _labels_in_docstring(doc: str) -> set:
    section = doc.split(DOCSTRING_MARKER, 1)[1]
    return set(re.findall(r"^ {2}\* (.+?) —", section, re.M))


def test_quickstart_names_every_refusal_class():
    found = _labels_in_quickstart(QUICKSTART.read_text(encoding="utf-8"))
    assert found == set(LIMITS), (
        f"QUICKSTART.md's limit list does not match the reproduced set."
        f"\n  documented but not reproduced: {sorted(found - set(LIMITS))}"
        f"\n  reproduced but not documented: {sorted(set(LIMITS) - found)}")


def test_the_module_docstring_names_every_refusal_class():
    found = _labels_in_docstring(merge_mod.__doc__)
    assert found == set(LIMITS), (
        f"ambitgraph/merge.py's module docstring does not match the "
        f"reproduced set."
        f"\n  documented but not reproduced: {sorted(found - set(LIMITS))}"
        f"\n  reproduced but not documented: {sorted(set(LIMITS) - found)}")


def test_the_two_surfaces_carry_the_identical_list():
    # the point of consolidating: ONE list, two places. Either surface
    # growing a class the other lacks is exactly the drift this closes.
    assert (_labels_in_quickstart(QUICKSTART.read_text(encoding="utf-8"))
            == _labels_in_docstring(merge_mod.__doc__))


def test_the_docstring_names_the_compile_gate_as_the_one_step_run_without_execute():
    # a JSP merge runs the --jsp-compile-gate command in the working copy and
    # never reads --execute (ambitgraph/cli.py's _merge_jsp_flow), while every
    # other step that runs the repository's code waits for --execute
    intro = merge_mod.__doc__.split(DOCSTRING_MARKER, 1)[1].split("\n  * ", 1)[0]
    assert ("a step that runs the repository's code without --execute (the one "
            "exception is a --jsp-compile-gate command you name, which runs in "
            "the working copy without --execute)") in " ".join(intro.split())


def test_the_list_parsers_are_not_vacuous():
    # guards the guard: both parsers must actually FIND labels, and must
    # actually MISS one that was dropped — otherwise every check above
    # could pass on an empty section.
    qs = (f"{QUICKSTART_HEADING}\n\n"
          "- **drifted copies** — one\n"
          "- **renamed copies** — two\n\n"
          "## next section\n\n- **mixed shapes** — not in the section\n")
    assert _labels_in_quickstart(qs) == {"drifted copies", "renamed copies"}
    ds = (f"prose\n\n{DOCSTRING_MARKER} — the list:\n\n"
          "  * drifted copies — one\n"
          "  * renamed copies — two\n")
    assert _labels_in_docstring(ds) == {"drifted copies", "renamed copies"}
    assert _labels_in_docstring(ds.replace(
        "  * renamed copies — two\n", "")) == {"drifted copies"}
