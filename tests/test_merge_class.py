"""Whole-class support on the safe-merge path.

What it covers: whole-ClassDef extraction, hoist to a shared
module with the free-variable PORTABILITY gate applied to the WHOLE class
body (base classes, decorators and class-level names are free names too),
import rewrite at every member site, and stub-based
instantiate-and-exercise characterization.

Two laws drive every test here:

  * **refuse-by-default in plain words.** A class whose behavior v0 cannot
    prove — a decorator it cannot execute, a metaclass, a constructor no
    duck-typed stub can satisfy, a base class that is a different object at
    each site — is REFUSED with the real reason named, never merged and
    never crashed on.
  * **a false green is the worst defect class.** Every characterization
    proof here is paired with a sabotage: a behavior-divergent sibling must
    turn the SAME generated test RED. A characterization that cannot fail
    is not evidence.

The fixture pair is a whole-class cluster of a common shape (a two-base
entity mixin with a class-level annotation and an `__init__` delegating to
`super()`), GENUINELY identical, so it is where the four-step sequence goes
green; copies that differ line by line are where the refusals live.
"""
import json
import subprocess
import sys

import pytest

from ambitgraph.merge import (AmbiguousAnchor, UnparseableSource, apply_merge,
                              class_characterization_wall, extract_class,
                              extract_def, make_class_test_file, plan_merge,
                              record_async_outputs, record_class_outputs,
                              record_outputs, run_class_stub)


# ── the fixture pair: a real cluster's shape, genuinely identical ──────────

CLASS_HEADER = '''"""Support for Lumen entities."""

from . import LumenApi
from .coordinator import LumenCoordinator
from .entity import LumenBaseEntity, LumenEntity, LumenEntityDescription


'''

CLASS_BODY = '''class {name}(LumenBaseEntity[LumenCoordinator], LumenEntity):
    """Carries the attributes every unit shares."""

    entity_description: LumenEntityDescription

    def __init__(
        self,
        api: LumenApi,
        coordinator: LumenCoordinator,
        description: LumenEntityDescription,
    ) -> None:
        """Initialize the Lumen entity."""
        super().__init__(api, coordinator, description)
        self.api = api

    def native_value(self, key):
        """Return the current value for KEY."""
        return self.coordinator.data[key]

    @property
    def available(self):
        """Whether the entity is available."""
        return self.coordinator.last_update_success
'''

CLASS_SITE_A = CLASS_HEADER + CLASS_BODY.format(name="LumenBoxSensor")
CLASS_SITE_B = CLASS_HEADER + CLASS_BODY.format(name="LumenBoxBinarySensor")

# the real pair's DRIFTED shape, for the drift refusal: same structure, but the
# annotation type and the docstring are substituted per site (6 of 13 lines
# differ on the real pair — every difference an identifier or docstring)
DRIFTED_SITE_B = CLASS_HEADER + '''class LumenBoxBinarySensor(
    LumenBaseEntity[LumenCoordinator], LumenEntity
):
    """Carries the attributes a binary sensor adds."""

    entity_description: LumenBinarySensorEntityDescription

    def __init__(
        self,
        api: LumenApi,
        coordinator: LumenCoordinator,
        description: LumenBinarySensorEntityDescription,
    ) -> None:
        """Initialize the Lumen binary_sensor entity."""
        super().__init__(api, coordinator, description)
        self.api = api
'''

CLASS_CLUSTER = {
    "id": "dupC", "size": 2, "mean_similarity": 1.0, "mean_drift": 0.0,
    "medoid": "pkg/a.py::LumenBoxSensor(LumenBaseEntity[...], LumenEntity)",
    "members": [
        {"anchor": "pkg/a.py::LumenBoxSensor(LumenBaseEntity[...], LumenEntity)",
         "file": "pkg/a.py", "line": 8, "drift": 0.0},
        {"anchor": "pkg/b.py::LumenBoxBinarySensor(LumenBaseEntity[...], "
                   "LumenEntity)",
         "file": "pkg/b.py", "line": 8, "drift": 0.0}]}


@pytest.fixture
def class_repo(tmp_path):
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text(CLASS_SITE_A, encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(CLASS_SITE_B, encoding="utf-8")
    return repo


def _run_pytest(repo, test_path):
    r = subprocess.run([sys.executable, "-m", "pytest", "-q",
                        str(test_path)], cwd=str(repo),
                       capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def _generate(repo, cluster=None, cid="dupC"):
    """plan -> record -> write the generated characterization test."""
    plan = plan_merge(cluster or CLASS_CLUSTER, repo)
    assert plan["ok"], plan.get("reason")
    rec = record_class_outputs(plan, repo)
    assert rec["ok"], rec.get("reason")
    test_code = make_class_test_file(plan, rec)
    tdir = repo / "tests_ambit"
    tdir.mkdir(exist_ok=True)
    tfile = tdir / f"test_characterize_{cid}.py"
    tfile.write_text(test_code, encoding="utf-8", newline="\n")
    return plan, rec, tfile


# ── (1) whole-ClassDef extraction ─────────────────────────────────────────

def test_extract_class_block():
    got = extract_class(CLASS_SITE_A, "LumenBoxSensor")
    assert got is not None
    compile(got["code"], "<test>", "exec")
    assert got["code"].startswith("class LumenBoxSensor(")
    # the WHOLE class: base list, class-level annotation, every method
    assert "entity_description: LumenEntityDescription" in got["code"]
    assert "def native_value(self, key):" in got["code"]
    assert "@property" in got["code"]
    # and nothing of the module around it
    assert "from .entity import" not in got["code"]


def test_extract_class_handles_a_multiline_base_list():
    # the wrapped-signature boundary case in class form: a Black/ruff-wrapped
    # base list puts `):` at column 0, exactly the shape an indentation
    # scanner mistakes for the next top-level statement
    got = extract_class(DRIFTED_SITE_B, "LumenBoxBinarySensor")
    assert got is not None
    compile(got["code"], "<test>", "exec")
    assert got["code"].startswith("class LumenBoxBinarySensor(\n")
    assert "):" in got["code"]
    assert "super().__init__(api, coordinator, description)" in got["code"]


def test_extract_class_includes_decorators():
    src = ('from dataclasses import dataclass\n\n\n'
           '@dataclass(frozen=True, kw_only=True)\n'
           'class FooDescription:\n'
           '    """D."""\n')
    got = extract_class(src, "FooDescription")
    assert got["code"].startswith("@dataclass(frozen=True, kw_only=True)\n"
                                  "class FooDescription:")


def test_extract_class_raises_the_distinct_unparseable_signal():
    src = ('class Foo:\n    """F."""\n\n\n'
           'def helper(x):\n'
           '    try:\n'
           '        return int(x)\n'
           '    except ValueError, TypeError:\n'      # PEP 758
           '        return None\n')
    with pytest.raises(UnparseableSource):
        extract_class(src, "Foo")


def test_extract_class_refuses_an_ambiguous_class_name():
    src = ('if TYPE_CHECKING:\n    pass\n\n\n'
           'class Dup:\n    """A."""\n\n\n'
           'class Dup:\n    """B."""\n')
    with pytest.raises(AmbiguousAnchor):
        extract_class(src, "Dup")


def test_extract_class_disambiguates_via_the_line_hint():
    src = ('class Dup:\n    """A."""\n\n\n'
           'class Dup:\n    """B."""\n')
    got = extract_class(src, "Dup", hint_line=5)
    assert '"""B."""' in got["code"]


def test_extract_class_and_extract_def_stay_in_their_own_lanes():
    # extract_def must never silently return a CLASS (its callers — the
    # sync and async characterization paths — would then execute a class
    # body as if it were a function), and extract_class must never return
    # a function def
    assert extract_def(CLASS_SITE_A, "LumenBoxSensor") is None
    assert extract_class("def f(x):\n    return x\n", "f") is None


def test_extract_class_is_independent_of_a_wildly_wrong_recorded_line():
    # a member's recorded `line` can sit hundreds of lines from the class
    # it names; a single unambiguous candidate must resolve regardless
    got = extract_class(CLASS_SITE_A, "LumenBoxSensor", hint_line=9999)
    assert got is not None
    assert got["code"].startswith("class LumenBoxSensor(")


# ── (2) the merge motion for an identical class pair ──────────────────────

def test_plan_merge_resolves_a_dup061_shaped_class_anchor(class_repo):
    # the real class anchor carries the BASE LIST: "pkg/a.py::LumenBoxSensor(
    # LumenBaseEntity[...], LumenEntity)" — neither a bare identifier nor a
    # `def name(` signature, so a hook parser that knows only those two
    # shapes matches nothing at all
    plan = plan_merge(CLASS_CLUSTER, class_repo)
    assert plan["ok"], plan.get("reason")
    assert plan["kind"] == "class"
    assert plan["canonical"] == "LumenBoxSensor"
    assert [mm["name"] for mm in plan["members"]] == ["LumenBoxSensor",
                                                      "LumenBoxBinarySensor"]


def test_plan_merge_hoists_the_whole_class_and_rewrites_both_sites(
        class_repo):
    plan = plan_merge(CLASS_CLUSTER, class_repo)
    assert plan["ok"], plan.get("reason")
    assert plan["shared_module"] == "pkg/ambit_shared_dupC.py"
    shared = plan["shared_code"]
    compile(shared, "<shared>", "exec")
    assert "class LumenBoxSensor(" in shared
    assert "def native_value(self, key):" in shared
    # every free name the class body needs travels WITH it — a hoist that
    # carries the class but none of its bases is dead on arrival. Both
    # sites live in the SAME directory ("pkg"), and the shared unit lands
    # there too, so each site's own RELATIVE import (`from .entity import
    # ...`) is hoisted VERBATIM. A root-anchored rewrite, `from pkg.entity
    # import ...`, would resolve only via `import pkg...` from the repo
    # root — a DIFFERENT universe than the sibling import plan_merge gives
    # the site itself, `from .ambit_shared_dupC import ...`, which resolves
    # via `import pkg.a`. Two edits in two universes is dead on arrival for
    # the repository's own entrypoint; the relative text is what stays
    # correct in the shared unit's new home, because that home IS the
    # sites' own directory.
    assert ("from .entity import LumenBaseEntity, LumenEntity, "
            "LumenEntityDescription") in shared
    assert "from .coordinator import LumenCoordinator" in shared
    assert "from . import LumenApi" in shared

    edits = {e["file"]: e["replacement"] for e in plan["edits"]}
    assert edits["pkg/a.py"] == ("from .ambit_shared_dupC import "
                                 "LumenBoxSensor")
    assert edits["pkg/b.py"] == ("from .ambit_shared_dupC import "
                                 "LumenBoxSensor as LumenBoxBinarySensor")


def test_apply_merge_leaves_both_sites_valid_python(class_repo):
    plan = plan_merge(CLASS_CLUSTER, class_repo)
    apply_merge(plan, class_repo)
    for rel in ("pkg/a.py", "pkg/b.py", "pkg/ambit_shared_dupC.py"):
        text = (class_repo / rel).read_text(encoding="utf-8")
        compile(text, rel, "exec")
    assert "class LumenBoxBinarySensor" not in \
        (class_repo / "pkg" / "b.py").read_text(encoding="utf-8")


def test_plan_refuses_the_real_dup061_drift_in_plain_words(class_repo):
    (class_repo / "pkg" / "b.py").write_text(DRIFTED_SITE_B,
                                             encoding="utf-8")
    plan = plan_merge(CLASS_CLUSTER, class_repo)
    assert not plan["ok"]
    assert "not identical" in plan["reason"]
    assert "human-reviewed" in plan["reason"]


# ── the PORTABILITY gate on a class body: one name, a different object ────

DIFF_BASE_A = '''from .sensor import BaseEntity


class FooSensor(BaseEntity):
    """Shared docstring."""

    def value(self):
        """V."""
        return self.coordinator.data
'''

DIFF_BASE_B = DIFF_BASE_A.replace("from .sensor import",
                                  "from .binary import").replace(
    "class FooSensor(", "class BarSensor(")

BASE_CLUSTER = {"id": "dupB", "size": 2, "mean_similarity": 1.0,
                "medoid": "pkg/a.py::FooSensor(BaseEntity)",
                "members": [
                    {"anchor": "pkg/a.py::FooSensor(BaseEntity)",
                     "file": "pkg/a.py", "line": 4},
                    {"anchor": "pkg/b.py::BarSensor(BaseEntity)",
                     "file": "pkg/b.py", "line": 4}]}


def test_plan_refuses_a_base_class_imported_differently_at_each_site(
        tmp_path):
    # byte-identical class TEXT, but `BaseEntity` is a different object at
    # each site. Merging would silently reparent one
    # of them — the false-green class, in the shape the portability gate
    # exists to catch.
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text(DIFF_BASE_A, encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(DIFF_BASE_B, encoding="utf-8")
    plan = plan_merge(BASE_CLUSTER, repo)
    assert not plan["ok"]
    assert "BaseEntity" in plan["reason"]
    assert "import" in plan["reason"]
    assert "human-reviewed" in plan["reason"]


LOCAL_BASE_A = '''class BaseEntity:
    """Base."""

    def ping(self):
        """P."""
        return 1


class FooSensor(BaseEntity):
    """Shared docstring."""

    def value(self):
        """V."""
        return self.coordinator.data
'''

LOCAL_BASE_B = LOCAL_BASE_A.replace("return 1", "return 2").replace(
    "class FooSensor(", "class BarSensor(")


def test_plan_refuses_a_same_named_but_locally_defined_base_at_each_site(
        tmp_path):
    # the sharpest form: each site defines its OWN `BaseEntity`, and the
    # two are not the same class. The subclass text is byte-identical; the
    # behavior is not.
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text(LOCAL_BASE_A, encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(LOCAL_BASE_B, encoding="utf-8")
    plan = plan_merge(BASE_CLUSTER, repo)
    assert not plan["ok"]
    assert "BaseEntity" in plan["reason"]
    assert "locally defined" in plan["reason"]


def test_plan_refuses_a_class_level_name_bound_differently_at_each_site(
        tmp_path):
    # class-level assignments are free names too: `_attr_key = DOMAIN` is
    # not portable when DOMAIN differs per site
    a = ('DOMAIN = "alpha"\n\n\n'
         'class FooSensor:\n'
         '    """S."""\n\n'
         '    _attr_key = DOMAIN\n')
    b = a.replace('"alpha"', '"beta"').replace("class FooSensor",
                                               "class BarSensor")
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text(a, encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(b, encoding="utf-8")
    cluster = {"id": "dupD", "size": 2, "medoid": "pkg/a.py::FooSensor",
               "members": [
                   {"anchor": "pkg/a.py::FooSensor", "file": "pkg/a.py",
                    "line": 4},
                   {"anchor": "pkg/b.py::BarSensor", "file": "pkg/b.py",
                    "line": 4}]}
    plan = plan_merge(cluster, repo)
    assert not plan["ok"]
    assert "DOMAIN" in plan["reason"]
    assert "different behaviors" in plan["reason"]


# ── the same hole in RELATIVE form: identical import TEXT does not mean
# identical import TARGET ───────────────────────────────────────────────

# This fixture reads `_attr_key = KEY` at CLASS scope.
# The class-level state check is an immutable-value allowlist
# (`_provably_immutable` in ambitgraph/merge.py), and a Name is not
# provably immutable — `KEY` could be bound to a list at each site, and
# hoisting would then share one list where there were two — so a class-level
# Name assignment refuses at plan time. That refusal is not what either test
# below is about: both are about a RELATIVE IMPORT's resolved target. The
# reference to `KEY` therefore sits in a method, where it is the same
# free name, forces the same import hoist, and drives the same runtime
# probe — with no class-level state to confuse the subject.
REL_CONST_A = '''from .const import KEY


class FooSensor:
    """S."""

    def attr_key(self):
        return KEY
'''

REL_CONST_B = REL_CONST_A.replace("class FooSensor", "class BarSensor")


def test_plan_refuses_a_relative_import_bound_differently_across_packages(
        tmp_path):
    # `from .const import KEY` is BYTE-IDENTICAL text at both sites, but
    # each site's `.const` is its OWN package's module — a different KEY
    # entirely. A text-only comparison sees one string and calls it
    # proof; hoisting it would silently reparent one site onto the other's
    # constant (one name, a different object, behind a relative import).
    repo = tmp_path / "repo"
    (repo / "comp1").mkdir(parents=True)
    (repo / "comp2").mkdir(parents=True)
    (repo / "comp1" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "comp2" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "comp1" / "const.py").write_text('KEY = "component-one"\n',
                                              encoding="utf-8")
    (repo / "comp2" / "const.py").write_text('KEY = "component-two"\n',
                                              encoding="utf-8")
    (repo / "comp1" / "sensor.py").write_text(REL_CONST_A, encoding="utf-8")
    (repo / "comp2" / "sensor.py").write_text(REL_CONST_B, encoding="utf-8")
    cluster = {"id": "dupR", "size": 2,
               "medoid": "comp1/sensor.py::FooSensor",
               "members": [
                   {"anchor": "comp1/sensor.py::FooSensor",
                    "file": "comp1/sensor.py", "line": 4},
                   {"anchor": "comp2/sensor.py::BarSensor",
                    "file": "comp2/sensor.py", "line": 4}]}
    plan = plan_merge(cluster, repo)
    assert not plan["ok"], (
        "plan_merge went green on a relative import whose TEXT matches "
        "but whose resolved TARGET does not — the dup004-in-relative-form "
        "hole")
    assert "KEY" in plan["reason"]
    assert "human-reviewed" in plan["reason"]


def test_relative_import_in_the_same_package_hoists_verbatim(
        tmp_path):
    # the positive control: within ONE package the relative import really
    # IS the same object at every site, so the merge proceeds. The shared
    # unit lands in that SAME package (plan_merge only picks a relative
    # sibling import for the site when every copy sits in one directory),
    # so the hoisted line stays relative, verbatim — rewriting it to a
    # root-anchored absolute form would resolve only via `import pkg...`
    # from the repo root, a different universe than the site's own
    # `from .ambit_shared_... import` sibling import, which resolves via
    # `import pkg.a` — dead on arrival for the repository's real entrypoint.
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "pkg" / "const.py").write_text('KEY = "shared"\n',
                                           encoding="utf-8")
    (repo / "pkg" / "a.py").write_text(REL_CONST_A, encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(REL_CONST_B, encoding="utf-8")
    cluster = {"id": "dupR2", "size": 2, "medoid": "pkg/a.py::FooSensor",
               "members": [
                   {"anchor": "pkg/a.py::FooSensor", "file": "pkg/a.py",
                    "line": 4},
                   {"anchor": "pkg/b.py::BarSensor", "file": "pkg/b.py",
                    "line": 4}]}
    plan = plan_merge(cluster, repo)
    assert plan["ok"], plan.get("reason")
    assert "from .const import KEY" in plan["shared_code"]
    apply_merge(plan, repo)
    probe = ('import sys\n'
            'sys.path.insert(0, ".")\n'
            'from pkg.a import FooSensor\n'
            'from pkg.b import BarSensor\n'
            'assert FooSensor().attr_key() == "shared", FooSensor\n'
            'assert BarSensor().attr_key() == "shared", BarSensor\n'
            'print("OK")\n')
    (repo / "probe.py").write_text(probe, encoding="utf-8")
    r = subprocess.run([sys.executable, "probe.py"], cwd=str(repo),
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_apply_merge_edits_two_members_in_the_same_file_without_corruption(
        tmp_path):
    # real whole-class clusters mostly have BOTH members in the SAME
    # FILE. apply_merge must not slice each edit by PLAN-TIME
    # line offsets while re-reading the file fresh every iteration — the
    # moment the first edit changes the file's line count, the second
    # edit's offsets point at the wrong lines, truncating the second class
    # mid-body and silently deleting everything after it.
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    src = (CLASS_HEADER + CLASS_BODY.format(name="LumenBoxSensor") + "\n\n"
           + CLASS_BODY.format(name="LumenBoxBinarySensor")
           + '\n\nKEEP_ME = "this line must survive"\n')
    (repo / "pkg" / "a.py").write_text(src, encoding="utf-8")
    cluster = {"id": "dupSF", "size": 2,
               "medoid": "pkg/a.py::LumenBoxSensor(LumenBaseEntity[...], "
                         "LumenEntity)",
               "members": [
                   {"anchor": "pkg/a.py::LumenBoxSensor(LumenBaseEntity[...], "
                              "LumenEntity)", "file": "pkg/a.py", "line": 8},
                   {"anchor": "pkg/a.py::LumenBoxBinarySensor("
                              "LumenBaseEntity[...], LumenEntity)",
                    "file": "pkg/a.py", "line": 25}]}
    plan = plan_merge(cluster, repo)
    assert plan["ok"], plan.get("reason")
    assert len(plan["edits"]) == 2
    assert plan["edits"][0]["file"] == plan["edits"][1]["file"] == "pkg/a.py"

    apply_merge(plan, repo)
    after = (repo / "pkg" / "a.py").read_text(encoding="utf-8")
    assert 'KEEP_ME = "this line must survive"' in after, (
        "the trailing line after the second edit was silently deleted")
    compile(after, "pkg/a.py", "exec")
    assert "class LumenBoxSensor" not in after
    assert "class LumenBoxBinarySensor" not in after
    assert ("from .ambit_shared_dupSF import LumenBoxSensor" in after)
    assert ("from .ambit_shared_dupSF import LumenBoxSensor as "
            "LumenBoxBinarySensor" in after)


def test_plan_refuses_a_cluster_that_mixes_a_class_and_a_function(tmp_path):
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text(
        'def helper(x):\n    """H."""\n    return x\n', encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(
        'class helper:\n    """H."""\n', encoding="utf-8")
    cluster = {"id": "dupM", "size": 2, "medoid": "pkg/a.py::helper",
               "members": [
                   {"anchor": "pkg/a.py::helper", "file": "pkg/a.py",
                    "line": 1},
                   {"anchor": "pkg/b.py::helper", "file": "pkg/b.py",
                    "line": 1}]}
    plan = plan_merge(cluster, repo)
    assert not plan["ok"]
    assert "class" in plan["reason"] and "function" in plan["reason"]


def test_prose_anchor_refusal_still_names_both_lanes(tmp_path):
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text("x = 1\n", encoding="utf-8")
    cluster = {"id": "dupP", "size": 2,
               "medoid": "pkg/a.py::main batch loop (BATCH-sized slice)",
               "members": [
                   {"anchor": "pkg/a.py::main batch loop (BATCH-sized "
                              "slice)", "file": "pkg/a.py", "line": 1}]}
    plan = plan_merge(cluster, repo)
    assert not plan["ok"]
    assert "not a module-level function def" in plan["reason"]
    assert "class def" in plan["reason"]


# ── (3) stub-based characterization for classes ───────────────────────────

def test_run_class_stub_records_construction_and_exercises_every_member():
    out = run_class_stub(CLASS_BODY.format(name="LumenBoxSensor"),
                         "LumenBoxSensor")
    assert out["construct"] == "ok"
    # the super().__init__ delegation is RECORDED with its real arguments
    init_calls = [c for c in out["calls"] if c["path"].endswith("__init__")]
    assert init_calls, out["calls"]
    assert init_calls[0]["args"] == ["<stub:api>", "<stub:coordinator>",
                                     "<stub:description>"]
    # the instance attribute the constructor set is pinned too
    assert out["attrs"] == {"api": "<stub:api>"}
    exercised = {e["member"]: e["result"] for e in out["exercise"]}
    assert exercised["native_value"] == \
        "<stub:LumenBaseEntity.coordinator.data[<stub:key>]>"
    assert exercised["available"] == \
        "<stub:LumenBaseEntity.coordinator.last_update_success>"


def test_run_class_stub_pins_class_level_data():
    # a class's behavior is not only what its METHODS do: the class-level
    # assignments run once at definition time and are what a subclass, a
    # registry or a framework reads. A characterization that only
    # instantiates and calls methods stays green for a sibling whose
    # `_attr_key` says something else entirely — the class-shaped form of
    # "a stub that satisfies everything pins nothing".
    code = ('class Marker(Base):\n'
            '    """M."""\n\n'
            '    _attr_key = "alpha"\n'
            '    _attr_size: int = 3\n')
    out = run_class_stub(code, "Marker")
    assert out["class_attrs"] == {"_attr_key": "'alpha'", "_attr_size": "3"}


def test_run_class_stub_pins_attrs_after_the_exercise_loop_too():
    # a member whose ENTIRE behavior is mutating self and returning None
    # is pinned by nothing else: `attrs` is
    # snapshotted right after construction, before the exercise loop
    # ever runs, so without `post_attrs` a sibling that changes what a
    # later method writes into self stays invisible to every other pin.
    code = ('class Toucher:\n'
           '    """T."""\n\n'
           '    def __init__(self):\n'
           '        """I."""\n'
           '        self.state = 0\n\n'
           '    def touch(self):\n'
           '        """Touch."""\n'
           '        self.state = 1\n')
    out = run_class_stub(code, "Toucher")
    assert out["attrs"] == {"state": "0"}          # the pre-exercise snapshot
    assert out["post_attrs"] == {"state": "1"}      # the post-exercise pin


def test_generated_class_test_catches_a_state_only_mutation(tmp_path):
    # the sabotage pair for the `post_attrs` pin above
    # (test_run_class_stub_pins_attrs_after_the_exercise_loop_too): two
    # siblings whose only difference is the VALUE a method mutates self
    # with — nothing else (no return value, no extra call, no class-level
    # data) distinguishes them. A generated test that
    # stays green here is exactly the false-green defect.
    src = ('class {name}:\n'
           '    """M."""\n\n'
           '    def __init__(self):\n'
           '        """I."""\n'
           '        self.state = 0\n\n'
           '    def touch(self):\n'
           '        """T."""\n'
           '        self.state = {value}\n')
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text(src.format(name="Foo", value=1),
                                       encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(src.format(name="Bar", value=1),
                                       encoding="utf-8")
    cluster = {"id": "dupMut", "size": 2, "medoid": "pkg/a.py::Foo",
               "members": [
                   {"anchor": "pkg/a.py::Foo", "file": "pkg/a.py", "line": 1},
                   {"anchor": "pkg/b.py::Bar", "file": "pkg/b.py",
                    "line": 1}]}
    plan, rec, tfile = _generate(repo, cluster, cid="dupMut")
    apply_merge(plan, repo)
    assert _run_pytest(repo, tfile)[0] == 0

    shared = repo / "pkg" / "ambit_shared_dupMut.py"
    shared.write_text(shared.read_text(encoding="utf-8").replace(
        "self.state = 1", "self.state = 99"), encoding="utf-8")
    rc, out = _run_pytest(repo, tfile)
    assert rc != 0, ("the generated characterization stayed green on a "
                     "sibling whose only behavior — mutating self — "
                     "changed")


def test_record_class_outputs_refuses_a_class_with_nothing_observable(
        tmp_path):
    # the vacuity guard, the same law as "an empty input list pins zero
    # behavior": a class with no bases, no data and no members produces an
    # empty stub run, and an empty run matches ANY other empty run — it
    # would certify every such class as interchangeable with every other.
    src = 'class {name}:\n    """A marker."""\n'
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text(src.format(name="Foo"),
                                       encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(src.format(name="Bar"),
                                       encoding="utf-8")
    cluster = {"id": "dupV", "size": 2, "medoid": "pkg/a.py::Foo",
               "members": [
                   {"anchor": "pkg/a.py::Foo", "file": "pkg/a.py", "line": 1},
                   {"anchor": "pkg/b.py::Bar", "file": "pkg/b.py",
                    "line": 1}]}
    plan = plan_merge(cluster, repo)
    assert plan["ok"], plan.get("reason")
    rec = record_class_outputs(plan, repo)
    assert not rec["ok"]
    assert "pins zero behavior" in rec["reason"]


def test_generated_class_test_catches_a_changed_class_level_constant(
        tmp_path):
    src = ('from .entity import BaseEntity\n\n\n'
           'class {name}(BaseEntity):\n'
           '    """An entity."""\n\n'
           '    _attr_key = "alpha"\n\n'
           '    def value(self, x):\n'
           '        """V."""\n'
           '        return self.coordinator.data[x]\n')
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text(src.format(name="Foo"),
                                       encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(src.format(name="Bar"),
                                       encoding="utf-8")
    cluster = {"id": "dupK", "size": 2,
               "medoid": "pkg/a.py::Foo(BaseEntity)",
               "members": [
                   {"anchor": "pkg/a.py::Foo(BaseEntity)",
                    "file": "pkg/a.py", "line": 4},
                   {"anchor": "pkg/b.py::Bar(BaseEntity)",
                    "file": "pkg/b.py", "line": 4}]}
    plan, rec, tfile = _generate(repo, cluster, cid="dupK")
    apply_merge(plan, repo)
    assert _run_pytest(repo, tfile)[0] == 0

    shared = repo / "pkg" / "ambit_shared_dupK.py"
    shared.write_text(shared.read_text(encoding="utf-8").replace(
        '_attr_key = "alpha"', '_attr_key = "beta"'), encoding="utf-8")
    rc, out = _run_pytest(repo, tfile)
    assert rc != 0, ("the generated characterization stayed green on a "
                     "sibling whose class-level constant changed")


def test_run_class_stub_pins_a_raised_exception_as_behavior():
    code = ('class Boom:\n'
            '    """B."""\n\n'
            '    def go(self):\n'
            '        """G."""\n'
            '        raise ValueError("nope")\n')
    out = run_class_stub(code, "Boom")
    assert out["construct"] == "ok"
    assert out["exercise"][0]["result"] == "raises ValueError: nope"


def test_run_class_stub_reports_an_unsatisfiable_constructor():
    code = ('class Strict:\n'
            '    """S."""\n\n'
            '    def __init__(self, api):\n'
            '        """I."""\n'
            '        self.api = int(api)\n')
    out = run_class_stub(code, "Strict")
    assert out["construct"].startswith("raises TypeError")
    assert out["exercise"] == []


# the WALLS — each refuses in plain words, naming the real reason

def _wall(code, name):
    import ast
    return class_characterization_wall(ast.parse(code).body[0])


def test_wall_names_a_class_decorator_it_cannot_execute():
    reason = _wall('@dataclass(frozen=True, kw_only=True)\n'
                   'class FooDescription:\n    """D."""\n',
                   "FooDescription")
    assert reason and "dataclass" in reason
    assert "decorator" in reason


def test_wall_names_a_method_decorator_it_cannot_execute():
    reason = _wall('class Foo:\n'
                   '    """F."""\n\n'
                   '    @override\n'
                   '    def value(self):\n'
                   '        """V."""\n'
                   '        return 1\n', "Foo")
    assert reason and "override" in reason
    assert "value" in reason


def test_wall_allows_property_staticmethod_and_classmethod():
    assert _wall('class Foo:\n'
                 '    """F."""\n\n'
                 '    @property\n'
                 '    def a(self):\n'
                 '        """A."""\n'
                 '        return 1\n\n'
                 '    @staticmethod\n'
                 '    def b(x):\n'
                 '        """B."""\n'
                 '        return x\n\n'
                 '    @classmethod\n'
                 '    def c(cls, y):\n'
                 '        """C."""\n'
                 '        return y\n', "Foo") is None


def test_wall_names_a_metaclass_keyword():
    reason = _wall('class Foo(Base, metaclass=ABCMeta):\n    """F."""\n',
                   "Foo")
    assert reason and "metaclass" in reason


def test_wall_names_a_computed_base_expression():
    reason = _wall('class Foo(make_base()):\n    """F."""\n', "Foo")
    assert reason and "make_base()" in reason


def test_wall_names_a_nested_class():
    reason = _wall('class Foo:\n'
                   '    """F."""\n\n'
                   '    class Inner:\n'
                   '        """I."""\n', "Foo")
    assert reason and "Inner" in reason


def test_wall_names_a_class_level_statement_it_cannot_model():
    reason = _wall('class Foo:\n'
                   '    """F."""\n\n'
                   '    if TYPE_CHECKING:\n'
                   '        x = 1\n', "Foo")
    assert reason and "If" in reason


def test_no_wall_on_the_fixture_class():
    assert _wall(CLASS_BODY.format(name="LumenBoxSensor"),
                 "LumenBoxSensor") is None


# ── record_class_outputs: the refusal surface ─────────────────────────────

def test_record_class_outputs_pins_and_cross_checks(class_repo):
    plan = plan_merge(CLASS_CLUSTER, class_repo)
    rec = record_class_outputs(plan, class_repo)
    assert rec["ok"], rec.get("reason")
    assert rec["agreement"] == "2 copies agree on 1 stub scenario"
    assert rec["pinned"][0]["construct"] == "ok"
    assert rec["pinned"][0]["attrs"] == {"api": "<stub:api>"}


def test_record_class_outputs_names_the_repeat_count_honestly(class_repo):
    # The stub scenario is fully deterministic — every one of
    # `n_scenarios` runs is byte-identical to the first by construction, so
    # "N copies agree on n_scenarios stub scenario(s)" would overstate what
    # is proven (n_scenarios DISTINCT scenarios are never checked; one is,
    # n_scenarios times). The agreement names it as one scenario,
    # reconfirmed.
    plan = plan_merge(CLASS_CLUSTER, class_repo)
    rec = record_class_outputs(plan, class_repo, n_scenarios=3)
    assert rec["ok"], rec.get("reason")
    assert rec["agreement"] == "2 copies agree on 1 stub scenario " \
                               "(reconfirmed 3x)"
    assert len(rec["pinned"]) == 3


def test_record_class_outputs_refuses_zero_scenarios(class_repo):
    plan = plan_merge(CLASS_CLUSTER, class_repo)
    rec = record_class_outputs(plan, class_repo, n_scenarios=0)
    assert not rec["ok"]
    assert "pins zero behavior" in rec["reason"]


def test_record_class_outputs_refuses_a_function_member(tmp_path):
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text("def h(x):\n    return x\n",
                                       encoding="utf-8")
    plan = {"members": [{"file": "pkg/a.py", "name": "h", "line": 1,
                         "kind": "function"}]}
    rec = record_class_outputs(plan, repo)
    assert not rec["ok"]
    assert "not a class" in rec["reason"]


def test_record_class_outputs_refuses_a_walled_class(tmp_path):
    # the @dataclass entity-description shape, common among whole-class
    # clusters: plan_merge can plan it, but no duck-typed stub
    # can stand in for the decorator, so characterization refuses
    src = ('from dataclasses import dataclass\n'
           'from .base import BaseDescription\n\n\n'
           '@dataclass(frozen=True, kw_only=True)\n'
           'class {name}(BaseDescription):\n'
           '    """Describes an entity."""\n\n'
           '    key: str = "k"\n')
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text(src.format(name="FooDescription"),
                                       encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(src.format(name="BarDescription"),
                                       encoding="utf-8")
    cluster = {"id": "dupE", "size": 2,
               "medoid": "pkg/a.py::FooDescription(BaseDescription)",
               "members": [
                   {"anchor": "pkg/a.py::FooDescription(BaseDescription)",
                    "file": "pkg/a.py", "line": 5},
                   {"anchor": "pkg/b.py::BarDescription(BaseDescription)",
                    "file": "pkg/b.py", "line": 5}]}
    plan = plan_merge(cluster, repo)
    assert plan["ok"], plan.get("reason")
    rec = record_class_outputs(plan, repo)
    assert not rec["ok"]
    assert "dataclass" in rec["reason"]
    assert "human-reviewed" in rec["reason"]


def test_record_class_outputs_refuses_an_instantiation_wall(tmp_path):
    src = ('class {name}:\n'
           '    """S."""\n\n'
           '    def __init__(self, api):\n'
           '        """I."""\n'
           '        self.api = int(api)\n')
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text(src.format(name="Foo"),
                                       encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(src.format(name="Bar"),
                                       encoding="utf-8")
    cluster = {"id": "dupF", "size": 2, "medoid": "pkg/a.py::Foo",
               "members": [
                   {"anchor": "pkg/a.py::Foo", "file": "pkg/a.py",
                    "line": 1},
                   {"anchor": "pkg/b.py::Bar", "file": "pkg/b.py",
                    "line": 1}]}
    plan = plan_merge(cluster, repo)
    assert plan["ok"], plan.get("reason")
    rec = record_class_outputs(plan, repo)
    assert not rec["ok"]
    assert "cannot be instantiated" in rec["reason"]
    assert "TypeError" in rec["reason"]


def test_record_class_outputs_refuses_on_disagreement(tmp_path):
    # defense in depth: two genuinely divergent bodies must never pin a
    # false agreement, even when plan_merge's own identity gate is bypassed
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text(
        'class H:\n    """H."""\n\n    def go(self, x):\n'
        '        """G."""\n        return x.one()\n', encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(
        'class H:\n    """H."""\n\n    def go(self, x):\n'
        '        """G."""\n        return x.two()\n', encoding="utf-8")
    plan = {"members": [
        {"file": "pkg/a.py", "name": "H", "line": 1, "kind": "class"},
        {"file": "pkg/b.py", "name": "H", "line": 1, "kind": "class"}]}
    rec = record_class_outputs(plan, repo)
    assert not rec["ok"]
    assert "disagree" in rec["reason"]


def test_the_function_paths_refuse_a_class_member(class_repo):
    plan = plan_merge(CLASS_CLUSTER, class_repo)
    sync = record_outputs(plan, class_repo, [[]])
    assert not sync["ok"] and "class" in sync["reason"]
    aio = record_async_outputs(plan, class_repo)
    assert not aio["ok"] and "class" in aio["reason"]


# ── (4) the four-step sequence, green then sabotaged ──────────────────────

def test_characterization_green_before_and_after_a_class_merge(class_repo):
    plan, rec, tfile = _generate(class_repo)
    rc, out = _run_pytest(class_repo, tfile)
    assert rc == 0, out                      # steps 1+2: green on CURRENT

    apply_merge(plan, class_repo)             # step 3: consolidate
    rc, out = _run_pytest(class_repo, tfile)
    assert rc == 0, out                       # step 4: the SAME tests green


def test_generated_class_test_catches_a_sibling_that_ignores_its_argument(
        class_repo):
    plan, rec, tfile = _generate(class_repo)
    apply_merge(plan, class_repo)
    assert _run_pytest(class_repo, tfile)[0] == 0

    shared = class_repo / "pkg" / "ambit_shared_dupC.py"
    shared.write_text(shared.read_text(encoding="utf-8").replace(
        "return self.coordinator.data[key]",
        "return self.coordinator.data[None]"), encoding="utf-8")
    rc, out = _run_pytest(class_repo, tfile)
    assert rc != 0, ("the generated characterization stayed green on a "
                     "sibling method that ignores its argument")


def test_generated_class_test_catches_a_sibling_that_returns_a_constant(
        class_repo):
    plan, rec, tfile = _generate(class_repo)
    apply_merge(plan, class_repo)
    assert _run_pytest(class_repo, tfile)[0] == 0

    shared = class_repo / "pkg" / "ambit_shared_dupC.py"
    shared.write_text(shared.read_text(encoding="utf-8").replace(
        "return self.coordinator.data[key]", "return True"),
        encoding="utf-8")
    rc, out = _run_pytest(class_repo, tfile)
    assert rc != 0, ("the generated characterization stayed green on a "
                     "sibling method that returns a hard-coded constant")


def test_generated_class_test_catches_a_changed_super_init_delegation(
        class_repo):
    # the class-shaped false green: the constructor still runs, still sets
    # the same attribute, and only the arguments it forwards to its base
    # differ. Nothing about the class TEXT's shape reveals it.
    plan, rec, tfile = _generate(class_repo)
    apply_merge(plan, class_repo)
    assert _run_pytest(class_repo, tfile)[0] == 0

    shared = class_repo / "pkg" / "ambit_shared_dupC.py"
    shared.write_text(shared.read_text(encoding="utf-8").replace(
        "super().__init__(api, coordinator, description)",
        "super().__init__(api, coordinator, None)"), encoding="utf-8")
    rc, out = _run_pytest(class_repo, tfile)
    assert rc != 0, ("the generated characterization stayed green on a "
                     "sibling that forwards different arguments to super()")


def test_generated_class_test_catches_a_dropped_attribute_assignment(
        class_repo):
    plan, rec, tfile = _generate(class_repo)
    apply_merge(plan, class_repo)
    assert _run_pytest(class_repo, tfile)[0] == 0

    shared = class_repo / "pkg" / "ambit_shared_dupC.py"
    shared.write_text(shared.read_text(encoding="utf-8").replace(
        "        self.api = api\n", ""), encoding="utf-8")
    rc, out = _run_pytest(class_repo, tfile)
    assert rc != 0, ("the generated characterization stayed green on a "
                     "sibling that stopped setting an instance attribute")


def test_generated_class_test_catches_a_broken_delegation_import(class_repo):
    plan, rec, tfile = _generate(class_repo)
    apply_merge(plan, class_repo)
    assert _run_pytest(class_repo, tfile)[0] == 0

    edits = {e["file"]: e["replacement"] for e in plan["edits"]}
    b = class_repo / "pkg" / "b.py"
    b.write_text(b.read_text(encoding="utf-8").replace(
        edits["pkg/b.py"],
        "from pkg.somewhere_else import LumenBoxSensor as LumenBoxBinarySensor"
    ), encoding="utf-8")
    rc, out = _run_pytest(class_repo, tfile)
    assert rc != 0, ("the generated characterization stayed green when the "
                     "delegation import pointed at a different module")


def test_generated_class_test_catches_an_uncompilable_site(class_repo):
    plan, rec, tfile = _generate(class_repo)
    apply_merge(plan, class_repo)
    assert _run_pytest(class_repo, tfile)[0] == 0

    a = class_repo / "pkg" / "a.py"
    a.write_text(a.read_text(encoding="utf-8").replace(
        "from .ambit_shared_dupC import LumenBoxSensor",
        "from pkg.WEB-INF.ambit_shared_dupC import LumenBoxSensor"),
        encoding="utf-8")
    rc, out = _run_pytest(class_repo, tfile)
    assert rc != 0, ("generated tests stayed green on a file that cannot "
                     "even compile — the false-green hole is open")


def test_generated_class_test_embeds_the_engine_s_own_stub_runtime(
        class_repo):
    # the generated file is self-contained, but its stub machinery is
    # EMITTED FROM the engine's own source rather than re-typed into a
    # template string: with two hand-maintained copies of the same runtime,
    # a fix applied to the async template can miss the SYNC one, so the
    # class path keeps exactly one.
    import inspect

    from ambitgraph import merge as merge_mod

    _plan, _rec, tfile = _generate(class_repo)
    text = tfile.read_text(encoding="utf-8")
    for obj in (merge_mod._StubRecorder, merge_mod.run_class_stub,
                merge_mod._class_free_names):
        assert inspect.getsource(obj) in text
    compile(text, "generated", "exec")


def test_generated_class_test_resolves_every_name_it_uses(class_repo):
    # the guard on emitting-from-source: the runtime is a hand-listed set of
    # engine objects, so a helper added to one of them and NOT added to the
    # list ships a generated file that dies with NameError the moment a
    # site is checked. That is a false RED — the merge looks unsafe when the
    # tool is simply broken — and extending the list is exactly when it
    # happens. Rather than trusting the list, this proves the emitted file
    # is closed under its own names: every global it LOADS is one it also
    # defines, imports, or gets from builtins.
    import ast as _ast
    import builtins as _builtins

    _plan, _rec, tfile = _generate(class_repo)
    tree = _ast.parse(tfile.read_text(encoding="utf-8"))
    defined = set(dir(_builtins))
    for node in tree.body:
        if isinstance(node, (_ast.FunctionDef, _ast.AsyncFunctionDef,
                             _ast.ClassDef)):
            defined.add(node.name)
        elif isinstance(node, (_ast.Import, _ast.ImportFrom)):
            for alias in node.names:
                defined.add(alias.asname or alias.name.split(".")[0])
        else:
            for sub in _ast.walk(node):
                if isinstance(sub, _ast.Name) and isinstance(sub.ctx,
                                                             _ast.Store):
                    defined.add(sub.id)

    from ambitgraph.merge import _scope_free
    missing = set()
    for node in tree.body:
        if isinstance(node, (_ast.FunctionDef, _ast.AsyncFunctionDef)):
            missing |= _scope_free(node) - defined
        elif isinstance(node, _ast.ClassDef):
            for sub in node.body:
                if isinstance(sub, (_ast.FunctionDef, _ast.AsyncFunctionDef)):
                    missing |= _scope_free(sub) - defined
    assert not missing, (f"the generated characterization file references "
                         f"names it never defines: {sorted(missing)} — an "
                         f"engine helper is missing from "
                         f"_CLASS_RUNTIME_OBJECTS")


# ── free-name scope analysis: a name a nested scope binds is not free ────
#
# Three shapes from real whole-class clusters must not be refused for a
# reason that is NOT TRUE: `err` "has no module-level binding" (it is bound
# by `except ClientResponseError as err:`), `device` likewise (it is a
# `lambda self, device:` parameter), and `_T` likewise (it is a PEP 695
# class type parameter). A refusal is the product's main output; one that
# names a reason which is false is a defect even though it fails safe. The
# async path shares the analysis: a walk of the whole subtree FLAT would
# not see anything a nested scope binds. `_free_names` is real
# lexical-scope analysis — which also covers the opposite, dangerous
# direction, tested last.

def test_free_names_excludes_an_except_as_binding():
    import ast

    from ambitgraph.merge import _free_names
    src = ('def h(x):\n'
           '    try:\n'
           '        return x.go()\n'
           '    except ClientError as err:\n'
           '        return err.status\n')
    assert _free_names(ast.parse(src).body[0]) == ["ClientError"]


def test_free_names_excludes_lambda_and_nested_def_parameters():
    import ast

    from ambitgraph.merge import _free_names
    src = ('def h(x):\n'
           '    fn = lambda device: device.id\n'
           '    def inner(value):\n'
           '        return value + OFFSET\n'
           '    return fn, inner\n')
    assert _free_names(ast.parse(src).body[0]) == ["OFFSET"]


def test_free_names_excludes_comprehension_targets():
    import ast

    from ambitgraph.merge import _free_names
    src = 'def h():\n    return sum(v for v in ITEMS) + OFFSET\n'
    assert _free_names(ast.parse(src).body[0]) == ["ITEMS", "OFFSET"]


def test_free_names_still_reports_a_name_a_comprehension_only_looks_like():
    # the DANGEROUS direction, and the reason this is real scope analysis
    # rather than "subtract every Store name anywhere": a comprehension
    # target binds ONLY inside the comprehension, so the trailing `v` here
    # is a module-level lookup that must still be proven portable. Treating
    # it as bound would hoist a body referencing a global its new module
    # does not have — a false green.
    import ast

    from ambitgraph.merge import _free_names
    src = ('def h():\n'
           '    counts = [v for v in ITEMS]\n'
           '    return counts, v\n')
    assert _free_names(ast.parse(src).body[0]) == ["ITEMS", "v"]


def test_class_free_names_excludes_pep695_type_parameters():
    # a generic class shape, `class BlindSensor[_T](...)`, whose `_T`
    # must not be reported as a module-level free name with "no
    # module-level binding" — a refusal for a reason that is not true.
    #
    # Runs on BOTH interpreters rather than skipping under 3.11 (where the
    # syntax is a SyntaxError): the engine reads type parameters through
    # `getattr(node, "type_params", ...)` and each parameter's `.name`, so a
    # stand-in carrying exactly that shape exercises the same code path on
    # every interpreter. On 3.12+ the REAL syntax is parsed and asserted too
    # — keeping one suite shape without giving up the real-syntax proof.
    import ast

    from ambitgraph.merge import _class_free_names

    class _TypeParam:                       # ast.TypeVar's duck shape
        def __init__(self, name):
            self.name = name
            self.bound = None

    node = ast.parse('class Desc(BaseDescription):\n'
                     '    """D."""\n\n'
                     '    value: _T | None = None\n').body[0]
    assert _class_free_names(node) == ["BaseDescription", "_T"]
    node.type_params = [_TypeParam("_T")]
    assert _class_free_names(node) == ["BaseDescription"]

    if sys.version_info >= (3, 12):
        real = ast.parse('class Desc[_T](BaseDescription):\n'
                         '    """D."""\n\n'
                         '    value: _T | None = None\n').body[0]
        assert _class_free_names(real) == ["BaseDescription"]


def test_class_free_names_covers_a_class_level_lambda_default():
    # a class-level lambda default: `unique_id_fn: Callable[...] = lambda
    # self, device: f"{device.api_id}-{self.key}"`
    import ast

    from ambitgraph.merge import _class_free_names
    src = ('class Desc(BaseDescription):\n'
           '    """D."""\n\n'
           '    unique_id_fn: Callable = lambda self, device: (\n'
           '        f"{device.api_id}-{self.key}"\n'
           '    )\n')
    assert _class_free_names(ast.parse(src).body[0]) == ["BaseDescription",
                                                         "Callable"]


# ── CLI wiring ────────────────────────────────────────────────────────────

def test_cli_merge_routes_a_class_cluster_through_the_class_path(class_repo,
                                                                 tmp_path):
    from ambitgraph.cli import main

    scan = tmp_path / "scan"
    (scan / "results").mkdir(parents=True)
    (scan / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [CLASS_CLUSTER]}), encoding="utf-8")

    rc = main(["merge", "--scan", str(scan), "--cluster", "dupC",
               "--repo", str(class_repo), "--demo", "--execute"])
    assert rc == 0
    report = scan / "merge-dupC" / "merge-report.html"
    assert report.exists()
    assert "LumenBoxSensor" in report.read_text(encoding="utf-8")


def test_cli_merge_refuses_a_walled_class_cluster_in_plain_words(tmp_path,
                                                                 capsys):
    src = ('from dataclasses import dataclass\n'
           'from .base import BaseDescription\n\n\n'
           '@dataclass(frozen=True, kw_only=True)\n'
           'class {name}(BaseDescription):\n'
           '    """Describes an entity."""\n\n'
           '    key: str = "k"\n')
    from ambitgraph.cli import main

    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text(src.format(name="FooDescription"),
                                       encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(src.format(name="BarDescription"),
                                       encoding="utf-8")
    cluster = {"id": "dupE", "size": 2, "mean_similarity": 1.0,
               "medoid": "pkg/a.py::FooDescription(BaseDescription)",
               "members": [
                   {"anchor": "pkg/a.py::FooDescription(BaseDescription)",
                    "file": "pkg/a.py", "line": 5},
                   {"anchor": "pkg/b.py::BarDescription(BaseDescription)",
                    "file": "pkg/b.py", "line": 5}]}
    scan = tmp_path / "scan"
    (scan / "results").mkdir(parents=True)
    (scan / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [cluster]}), encoding="utf-8")

    rc = main(["merge", "--scan", str(scan), "--cluster", "dupE",
               "--repo", str(repo), "--demo", "--execute"])
    assert rc != 0
    out = capsys.readouterr().out
    assert out.startswith("refused:") or "\nrefused:" in out
    assert "dataclass" in out
    assert "Traceback" not in out
