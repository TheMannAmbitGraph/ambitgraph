"""Async def joins the safe-merge path. Extends the four-step safety
sequence to coroutines: extraction matches AsyncFunctionDef with the same
AST boundary logic the sync path uses (multi-line signatures,
decorators); anchor resolution verifies every hook a harvested multi-hook
anchor chains through against the file via AST, disambiguating by the
recorded line ONLY when more than one candidate is a real def (never
trusted as extraction truth — a harvest's recorded line can be far from
the def it names); characterization runs the coroutine via asyncio.run
over DUCK-TYPED STUBS the generator builds from the body's own free names —
never an import of the scanned code.

The failure classes, each pinned here by its own tests —
  * free-variable capture: identical FUNCTION TEXT is not identical
    BEHAVIOR when it closes over a module-level global that differs per
    site. plan_merge proves every free name portable (an identical
    import, or a byte-identical local assignment whose OWN free names are
    ALSO portable, recursively) before hoisting, refusing honestly
    otherwise. The dup004 cluster's CAPTURING shape — each site's own
    module-level `UNIT_GROUP`, a different SlotKey per plugin —
    fails this proof and is correctly refused; that refusal is the
    cluster's correct verdict, not a "cut". Anchor resolution never
    depends on a `resolved_name` field the harvest pipeline never
    writes; that is pinned separately, in isolation, below.
  * a dropped `await` must be detectable: `_StubRecorder` marks a call's
    return value UNAWAITED until something actually awaits it, so the
    pinned repr differs (a stub whose `__await__` is a no-op would hide
    the dropped await).
  * the generated test's delegation check is anchored to the EXACT
    module and symbol this plan wired; a check that matched ANY `from X
    import name` line and discarded the captured module would stay green
    on a deleted or misdirected consolidation import.
  * anchor resolution never reads the never-written `resolved_name`
    field; it verifies every hook in the anchor's chain against the file
    via AST and disambiguates by the recorded line only among real
    candidates — and the CLI routes an async cluster to the async
    record/test functions, never silently down the SYNC path.
  * `record_async_outputs` refuses `n_scenarios <= 0`; refusing only
    `== 0` would read a negative count as an empty-but-successful run.
  * `run_async_stub` stubs keyword-only and positional-only parameters
    as well as `fdef.args.args` — stubbing only `fdef.args.args` would
    under-supply the real call, so EVERY variant would crash the same
    arity TypeError before its own logic ever ran, staying green for any
    body sharing that signature.
  * a cross-directory cluster creates a new inter-component import
    edge; it is disclosed on the plan and in the report, never silent.

dup004 is an invented byte-identical async cluster: four plugin packages'
`__init__.py` modules, each with the same hook defs, the same imports and
its own per-plugin UNIT_GROUP, written as fixture literals so the proof
stays hermetic. dup001 is an invented drifted pair: two modules of one
plugin package whose `start_entry` coroutines share a multi-line signature
and differ in their bodies.
"""
import subprocess
import sys

import pytest

from ambitgraph.merge import (AmbiguousAnchor, apply_merge, build_merge_report,
                              extract_def, make_async_test_file, plan_merge,
                              record_async_outputs, run_async_stub)


# ── dup004 module context ───────────────────────────────────────────────────
# start / start_entry / stop_entry all exist as SEPARATE module-level defs —
# the anchor chains every one of them, and which position is the real match
# varies per member (the relay member's anchor even has an EXTRA hook,
# 'is_active', appended AFTER the true match). Hub/Entry are imported
# identically at every site.

DUP004_HEADER = '''from hub.entries import Entry
from hub.core import Hub


async def start(hub: Hub, settings) -> bool:
    """Start the {plugin} plugin."""
    return True


async def start_entry(hub: Hub, entry: Entry) -> bool:
    """Start one entry."""
    return True


'''

# a body that touches NOTHING but its own parameters and the
# identically-imported annotation types — isolates anchor RESOLUTION
# from free-variable CAPTURE: this cluster is genuinely mergeable.
SAFE_STOP_BODY = '''async def stop_entry(hub: Hub, entry: Entry) -> bool:
    """Stop one entry."""
    return await entry.release_handlers()
'''

# the extra hook past the true match: the relay member's anchor carries
# four hooks (start / start_entry / stop_entry / is_active).
RELAY_EXTRA_HOOK = '''

def is_active(hub: Hub, unit_id: str) -> bool:
    """Return whether the relay unit is active."""
    return hub.states.matches(unit_id, "active")
'''

# the capturing body — closes over each site's OWN module-level
# UNIT_GROUP, a DIFFERENT SlotKey (a different generic type parameter
# too) per plugin.
CAPTURING_STOP_BODY = '''async def stop_entry(hub: Hub, entry: Entry) -> bool:
    """Stop one entry."""
    return await hub.slots[UNIT_GROUP].stop_entry(entry)
'''

CAPTURING_DUP004_MODULE = '''from hub.entries import Entry
from hub.core import Hub

DOMAIN = "{plugin}"

UNIT_GROUP: SlotKey[UnitGroup[{unit_cls}]] = SlotKey(DOMAIN)


async def start(hub: Hub, settings) -> bool:
    """Start the {plugin} plugin."""
    return True


async def start_entry(hub: Hub, entry: Entry) -> bool:
    """Start one entry."""
    return True


''' + CAPTURING_STOP_BODY

_DUP004_PLUGINS = ["meter", "panel", "relay", "valve"]
_DUP004_UNIT_CLASS = {"meter": "MeterUnit", "panel": "PanelUnit",
                      "relay": "RelayUnit", "valve": "ValveUnit"}


def _line_of(text: str, needle: str) -> int:
    for i, line in enumerate(text.splitlines(), start=1):
        if needle in line:
            return i
    raise AssertionError(f"{needle!r} not found")


def _write_repo(tmp_path, texts: dict):
    repo = tmp_path / "repo"
    for rel, text in texts.items():
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return repo


def _dup004_repo_safe(tmp_path):
    """The resolution-only variant: no free-variable capture problem, so
    the cluster is genuinely mergeable. Used to prove anchor resolution
    and the characterization sequence in isolation from the
    free-variable-capture gate."""
    texts, members = {}, []
    for plugin in _DUP004_PLUGINS:
        extra = RELAY_EXTRA_HOOK if plugin == "relay" else ""
        text = DUP004_HEADER.format(plugin=plugin) + SAFE_STOP_BODY + extra
        rel = f"plugins/{plugin}/__init__.py"
        texts[rel] = text
        hooks = "start / start_entry / stop_entry"
        if extra:
            hooks += " / is_active"
        members.append({"anchor": f"{rel}::{hooks}", "file": rel,
                        "line": _line_of(text,
                                         "async def stop_entry")})
    repo = _write_repo(tmp_path, texts)
    cluster = {"id": "dup004", "size": 4, "medoid": members[0]["anchor"],
               "mean_similarity": 1.0, "mean_drift": 0.0, "members": members}
    return repo, cluster


def _dup004_repo_capturing(tmp_path):
    """The CAPTURING shape: identical body, each site's own module-level
    UNIT_GROUP. Used to prove the free-variable-capture gate correctly
    refuses it — the correct verdict for this cluster."""
    texts, members = {}, []
    for plugin in _DUP004_PLUGINS:
        text = CAPTURING_DUP004_MODULE.format(
            plugin=plugin, unit_cls=_DUP004_UNIT_CLASS[plugin])
        rel = f"plugins/{plugin}/__init__.py"
        texts[rel] = text
        members.append({
            "anchor": f"{rel}::start / start_entry / "
                      f"stop_entry",
            "file": rel,
            "line": _line_of(text, "async def stop_entry")})
    repo = _write_repo(tmp_path, texts)
    cluster = {"id": "dup004", "size": 4, "medoid": members[0]["anchor"],
               "mean_similarity": 1.0, "mean_drift": 0.0, "members": members}
    return repo, cluster


# ── dup001 pair (drifted) — two invented bodies, placed at lines 88-112 /
# 51-74 of their two files as the cluster record's members say: same
# multi-line-signature shape, genuinely different bodies (different unit
# class, different comprehension guard).
DUP001_SENSOR = '''async def start_entry(
    hub: Hub,
    entry: ThermoEntry,
    add_units: AddUnitsCallback,
) -> None:
    """Start the thermo sensor units for one entry."""
    link = entry.link

    @callback
    def _add_units(serials: set[str] | None = None) -> None:
        """Add the units for the given serials."""
        if serials is None:
            serials = link.fresh_serials
        if not serials:
            return
        add_units(
            ThermoSensor(link, serial, kind)
            for serial in serials
            for kind in SENSOR_KINDS
            if kind.fits(link.state.units[serial])
        )

    entry.on_stop(link.watch(_add_units))

    _add_units(set(link.state.units))
'''

DUP001_DIAL = '''async def start_entry(
    hub: Hub,
    entry: ThermoEntry,
    add_units: AddUnitsCallback,
) -> None:
    """Start the thermo dial units for one entry."""
    link = entry.link

    @callback
    def _add_units(serials: set[str] | None = None) -> None:
        """Add the units for the given serials."""
        if serials is None:
            serials = link.fresh_serials
        if not serials:
            return
        add_units(
            ThermoDial(link, serial)
            for serial in serials
            if link.state.units[serial].has_dial
        )

    entry.on_stop(link.watch(_add_units))

    _add_units(set(link.state.units))
'''

DUP001_CLUSTER = {
    "id": "dup001", "size": 2,
    "medoid": "plugins/thermo/sensor.py::"
              "start_entry / _add_units",
    "mean_similarity": 0.8805, "mean_drift": 0.0917,
    "members": [
        {"anchor": "plugins/thermo/sensor.py::"
                   "start_entry / _add_units",
         "file": "plugins/thermo/sensor.py",
         "line": 88, "resolved_name": "start_entry",
         "node_kind": "AsyncFunctionDef"},
        {"anchor": "plugins/thermo/dial.py::"
                   "start_entry / _add_units",
         "file": "plugins/thermo/dial.py",
         "line": 51, "resolved_name": "start_entry",
         "node_kind": "AsyncFunctionDef"},
    ]}


def _dup001_repo(tmp_path):
    repo = tmp_path / "repo"
    sensor = repo / "plugins/thermo/sensor.py"
    dial = repo / "plugins/thermo/dial.py"
    sensor.parent.mkdir(parents=True, exist_ok=True)
    sensor.write_text("\n" * 87 + DUP001_SENSOR, encoding="utf-8")
    dial.write_text("\n" * 50 + DUP001_DIAL, encoding="utf-8")
    return repo


def _run_pytest(repo, test_path):
    r = subprocess.run([sys.executable, "-m", "pytest", "-q",
                        str(test_path)], cwd=str(repo),
                       capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


# ── async def extraction ────────────────────────────────────────────────────

def test_extract_def_matches_async_def():
    got = extract_def(CAPTURING_STOP_BODY, "stop_entry")
    assert got is not None
    assert got["is_async"] is True
    assert got["code"].startswith("async def stop_entry(")
    assert "return await hub.slots" in got["code"]


def test_extract_def_still_refuses_sync_lookup_of_async_name_correctly():
    # sanity: a SYNC def is reported as not async
    got = extract_def("def f(x):\n    return x\n", "f")
    assert got["is_async"] is False


def test_extract_def_handles_multiline_signature_async():
    # parity with the sync multi-line-signature case: dup001's
    # signature wraps across 4 lines with a Black/ruff-style closing paren
    # at column 0 — a shape a line-based boundary would truncate
    got = extract_def(DUP001_SENSOR, "start_entry")
    assert got is not None
    compile(got["code"], "<test>", "exec")             # must be valid Python
    assert got["code"].startswith("async def start_entry(")
    assert ") -> None:" in got["code"]
    assert "_add_units(set(link.state.units))" in got["code"]


def test_extract_def_includes_decorators_async():
    src = ('@some_decorator\nasync def handler(x):\n'
           '    return x\n')
    got = extract_def(src, "handler")
    assert got["code"].startswith("@some_decorator\nasync def handler(")


def test_extract_def_includes_decorators_sync():
    src = ('@some_decorator\ndef handler(x):\n'
           '    return x\n')
    got = extract_def(src, "handler")
    assert got["code"].startswith("@some_decorator\ndef handler(")


# ── anchor resolution by name + AST, line as HINT only ─────────────────────

def test_extract_def_resolves_correctly_despite_wildly_wrong_line():
    # a harvest's recorded line can be hundreds of lines off: a SINGLE
    # match resolves by NAME via AST regardless of the hint
    src = "\n" * 400 + CAPTURING_STOP_BODY
    got = extract_def(src, "stop_entry", hint_line=1)
    assert got is not None
    assert got["code"].startswith("async def stop_entry(")


def test_extract_def_disambiguates_via_correct_line_hint():
    src = ("async def dup(x):\n    return 1\n\n\n"
           "async def dup(x):\n    return 2\n")
    # first def spans lines 1-2, second spans lines 5-6
    got = extract_def(src, "dup", hint_line=6)
    assert got is not None
    assert "return 2" in got["code"]
    assert "return 1" not in got["code"]


def test_extract_def_refuses_genuinely_ambiguous_name():
    src = ("async def dup(x):\n    return 1\n\n\n"
           "async def dup(x):\n    return 2\n")
    with pytest.raises(AmbiguousAnchor) as ei:
        extract_def(src, "dup", hint_line=100)          # hits neither span
    msg = str(ei.value)
    assert "lines 1-2" in msg
    assert "lines 5-6" in msg


def test_extract_def_refuses_ambiguous_name_with_no_hint_at_all():
    src = ("async def dup(x):\n    return 1\n\n\n"
           "async def dup(x):\n    return 2\n")
    with pytest.raises(AmbiguousAnchor):
        extract_def(src, "dup")                          # hint_line=None


def test_plan_merge_refuses_ambiguous_member_in_plain_words(tmp_path):
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    src = ("async def dup(x):\n    return 1\n\n\n"
           "async def dup(x):\n    return 2\n")
    (repo / "pkg" / "a.py").write_text(src, encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(
        "async def dup(x):\n    return 1\n", encoding="utf-8")
    cluster = {"id": "dupA", "size": 2, "medoid": "pkg/a.py::dup",
               "members": [
                   {"anchor": "pkg/a.py::dup", "file": "pkg/a.py",
                    "line": 999},
                   {"anchor": "pkg/b.py::dup", "file": "pkg/b.py",
                    "line": 1}]}
    plan = plan_merge(cluster, repo)
    assert not plan["ok"]
    assert "ambiguous" in plan["reason"]
    assert "human-reviewed" in plan["reason"]


# ── multi-hook anchor resolution ────────────────────────────────────────────

def test_plan_merge_resolves_the_matched_hook_from_a_multi_hook_anchor(
        tmp_path):
    # the harvested anchor shape: EVERY hook the harvest walked chains
    # into one anchor string ("start / start_entry / stop_entry"), and
    # which position is the actual match varies per member — the relay
    # member's anchor even has an EXTRA hook, 'is_active', appended AFTER
    # the true match. Resolution verifies each
    # candidate against the file via AST and disambiguates by the recorded
    # line ONLY among candidates that are all real defs — never by
    # position (first/last), and never via a `resolved_name` field the
    # harvest pipeline never writes (resolution that preferred that
    # field would find nothing on harvested data and refuse every async-def
    # member with a misleading "not a module-level function def").
    repo, cluster = _dup004_repo_safe(tmp_path)
    plan = plan_merge(cluster, repo)
    assert plan["ok"], plan.get("reason")
    assert plan["canonical"] == "stop_entry"
    assert len(plan["members"]) == 4
    assert all(m["is_async"] for m in plan["members"])
    assert all(m["name"] if "name" in m else True for m in plan["members"])
    edits = {e["file"]: e for e in plan["edits"]}
    assert ("from plugins.meter."
            "ambit_shared_dup004 import stop_entry"
            in edits["plugins/meter/__init__.py"]
            ["replacement"])


# ── free-variable capture: the false-green class ────────────────────────────

def test_plan_refuses_the_capturing_dup004_shape_for_free_variable_capture(
        tmp_path):
    # identical FUNCTION TEXT is not identical BEHAVIOR when it closes over
    # a module-level global that differs per site. Each site's own
    # UNIT_GROUP is a different SlotKey (a different generic type
    # parameter too) — hoisting the def ALONE would produce a shared unit
    # with no binding for it at all, dead on arrival. The correct verdict
    # for this cluster is an honest refusal, never a false-green merge.
    repo, cluster = _dup004_repo_capturing(tmp_path)
    plan = plan_merge(cluster, repo)
    assert not plan["ok"]
    assert "UNIT_GROUP" in plan["reason"]
    assert "human-reviewed" in plan["reason"] or "refusing" in plan["reason"]


def test_plan_refuses_free_name_with_no_binding_anywhere(tmp_path):
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    body = ('async def h(x):\n'
           '    return await x.call(UNDEFINED_GLOBAL)\n')
    (repo / "pkg" / "a.py").write_text(body, encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(body, encoding="utf-8")
    cluster = {"id": "dupU", "size": 2, "medoid": "pkg/a.py::h",
               "members": [
                   {"anchor": "pkg/a.py::h", "file": "pkg/a.py", "line": 1},
                   {"anchor": "pkg/b.py::h", "file": "pkg/b.py",
                    "line": 1}]}
    plan = plan_merge(cluster, repo)
    assert not plan["ok"]
    assert "UNDEFINED_GLOBAL" in plan["reason"]
    assert "no module-level binding" in plan["reason"]


def test_plan_hoists_a_free_name_resolved_via_identical_import(tmp_path):
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    body = ('import math\n\n\n'
           'async def h(x):\n'
           '    return math.floor(x)\n')
    (repo / "pkg" / "a.py").write_text(body, encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(body, encoding="utf-8")
    cluster = {"id": "dupI", "size": 2, "medoid": "pkg/a.py::h",
               "members": [
                   {"anchor": "pkg/a.py::h", "file": "pkg/a.py", "line": 4},
                   {"anchor": "pkg/b.py::h", "file": "pkg/b.py",
                    "line": 4}]}
    plan = plan_merge(cluster, repo)
    assert plan["ok"], plan.get("reason")
    assert "import math" in plan["shared_code"]


def test_plan_hoists_a_free_name_resolved_via_byte_identical_assignment(
        tmp_path):
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    body = ('DATA_KEY = "shared"\n\n\n'
           'async def h(x):\n'
           '    return await x.data[DATA_KEY].call()\n')
    (repo / "pkg" / "a.py").write_text(body, encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(body, encoding="utf-8")
    cluster = {"id": "dupB", "size": 2, "medoid": "pkg/a.py::h",
               "members": [
                   {"anchor": "pkg/a.py::h", "file": "pkg/a.py", "line": 4},
                   {"anchor": "pkg/b.py::h", "file": "pkg/b.py",
                    "line": 4}]}
    plan = plan_merge(cluster, repo)
    assert plan["ok"], plan.get("reason")
    # ast.unparse normalizes quote style (single quotes) — the hoisted
    # statement is semantically the same assignment, byte form aside
    assert "DATA_KEY = 'shared'" in plan["shared_code"]


def test_plan_refuses_a_transitively_divergent_free_name(tmp_path):
    # KEY's own assignment TEXT is byte-identical at every site, but KEY
    # depends on DOMAIN, and DOMAIN itself is bound differently per site —
    # a byte-identical local assignment is not safe just because its own
    # text matches; every free name it depends on must resolve the same
    # way too, recursively (this is exactly the UNIT_GROUP -> DOMAIN
    # shape the capturing dup004 cluster holds, isolated here as its own
    # proof).
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    a = ('DOMAIN = "a"\n'
        'KEY = DOMAIN + "_data"\n\n\n'
        'async def h(x):\n'
        '    return await x.data[KEY].call()\n')
    b = a.replace('DOMAIN = "a"', 'DOMAIN = "b"')
    (repo / "pkg" / "a.py").write_text(a, encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(b, encoding="utf-8")
    cluster = {"id": "dupT", "size": 2, "medoid": "pkg/a.py::h",
               "members": [
                   {"anchor": "pkg/a.py::h", "file": "pkg/a.py", "line": 5},
                   {"anchor": "pkg/b.py::h", "file": "pkg/b.py",
                    "line": 5}]}
    plan = plan_merge(cluster, repo)
    assert not plan["ok"]
    assert "DOMAIN" in plan["reason"]


def test_plan_refuses_drifted_async_copies_dup001_in_plain_words(tmp_path):
    repo = _dup001_repo(tmp_path)
    plan = plan_merge(DUP001_CLUSTER, repo)
    assert not plan["ok"]
    assert "not identical" in plan["reason"]
    assert "human-reviewed" in plan["reason"]


def test_merged_call_site_can_still_await_the_shared_coroutine(tmp_path):
    # expansion/restore semantics identical to sync: the site's def is
    # replaced by a straight import, and code elsewhere in that same file
    # that `await`s the (now imported) name behaves exactly as before —
    # no wrapper needed, because Python doesn't care whether an awaited
    # name was defined locally or imported.
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    body = ('async def handler(x):\n'
           '    return x + 1\n')
    caller = ('import asyncio\n'
             'from pkg.a import handler\n\n\n'
             'async def main():\n'
             '    return await handler(41)\n\n\n'
             'if __name__ == "__main__":\n'
             '    print(asyncio.run(main()))\n')
    (repo / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "pkg" / "a.py").write_text(body, encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(body, encoding="utf-8")
    (repo / "pkg" / "caller.py").write_text(caller, encoding="utf-8")
    cluster = {"id": "dupH", "size": 2, "medoid": "pkg/a.py::handler",
               "members": [
                   {"anchor": "pkg/a.py::handler", "file": "pkg/a.py",
                    "line": 1},
                   {"anchor": "pkg/b.py::handler", "file": "pkg/b.py",
                    "line": 1}]}
    plan = plan_merge(cluster, repo)
    assert plan["ok"], plan.get("reason")
    apply_merge(plan, repo)
    r = subprocess.run([sys.executable, "-m", "pkg.caller"], cwd=str(repo),
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "42"


# ── cross-directory import edge — disclosed, never silent ──────────────────

def test_plan_discloses_a_cross_directory_import(tmp_path):
    repo, cluster = _dup004_repo_safe(tmp_path)   # 4 different plugin dirs
    plan = plan_merge(cluster, repo)
    assert plan["ok"], plan.get("reason")
    assert plan["cross_directory_import"] is True


def test_merge_report_discloses_cross_directory_import():
    plan = {"shared_module": "a/ambit_shared_dupX.py",
           "cross_directory_import": True, "members": []}
    cluster = {"id": "dupX", "size": 2, "mean_similarity": 1.0}
    steps = [{"n": 1, "title": "t", "status": "done", "evidence": "e"}]
    html = build_merge_report(cluster, plan,
                              {"pinned": [], "agreement": "x"}, steps,
                              "diff", ratified=True)
    assert "New import edge" in html


# ── async characterization: stub law, divergence detection, empty law ──────

def test_record_async_outputs_pins_calls_and_return(tmp_path):
    repo, cluster = _dup004_repo_safe(tmp_path)
    plan = plan_merge(cluster, repo)
    assert plan["ok"], plan.get("reason")
    rec = record_async_outputs(plan, repo)
    assert rec["ok"], rec.get("reason")
    assert rec["agreement"] == "4 copies agree on 1 stub scenario"
    [scenario] = rec["pinned"]
    [call] = scenario["calls"]
    assert call["path"] == "entry.release_handlers"
    assert call["args"] == []
    assert scenario["return"] == "<stub:entry.release_handlers()>"


def test_record_async_outputs_refuses_zero_scenarios(tmp_path):
    repo, cluster = _dup004_repo_safe(tmp_path)
    plan = plan_merge(cluster, repo)
    assert plan["ok"], plan.get("reason")
    rec = record_async_outputs(plan, repo, n_scenarios=0)
    assert not rec["ok"]
    assert "no stub scenarios" in rec["reason"] or \
        "zero runs" in rec["reason"]


def test_record_async_outputs_refuses_negative_scenarios(tmp_path):
    # a guard of only `n_scenarios == 0` would let a NEGATIVE count through
    # as a false green — an empty pinned list, ok=True, "agree on -1 stub
    # scenario(s)"
    repo, cluster = _dup004_repo_safe(tmp_path)
    plan = plan_merge(cluster, repo)
    assert plan["ok"], plan.get("reason")
    rec = record_async_outputs(plan, repo, n_scenarios=-1)
    assert not rec["ok"]
    assert "no stub scenarios" in rec["reason"] or \
        "zero runs" in rec["reason"]


def test_record_async_outputs_refuses_a_sync_member(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.py").write_text("def f(x):\n    return x\n", encoding="utf-8")
    plan = {"members": [{"file": "a.py", "name": "f", "line": 1}]}
    rec = record_async_outputs(plan, repo)
    assert not rec["ok"]
    assert "not an async def" in rec["reason"]


def test_record_async_outputs_refuses_on_disagreement(tmp_path):
    # bypasses plan_merge's own identical-bodies gate on purpose (defense
    # in depth, same law as record_outputs' own disagreement guard): two
    # site files that genuinely diverge must never pin a false agreement
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text(
        "async def h(x):\n    return await x.one()\n", encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(
        "async def h(x):\n    return await x.two()\n", encoding="utf-8")
    plan = {"members": [
        {"file": "pkg/a.py", "name": "h", "line": 1},
        {"file": "pkg/b.py", "name": "h", "line": 1}]}
    rec = record_async_outputs(plan, repo)
    assert not rec["ok"]
    assert "disagree" in rec["reason"]


def _make_two_site_repo(tmp_path, body):
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text(body, encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(body, encoding="utf-8")
    cluster = {"id": "dupS", "size": 2, "medoid": "pkg/a.py::handler",
               "members": [
                   {"anchor": "pkg/a.py::handler", "file": "pkg/a.py",
                    "line": 4},
                   {"anchor": "pkg/b.py::handler", "file": "pkg/b.py",
                    "line": 4}]}
    return repo, cluster


# DATA_KEY is a byte-identical module-level constant at every site — the
# free-variable-capture gate proves it portable (unlike dup004's capturing
# UNIT_GROUP) and hoists it alongside the def.
HANDLER_BODY = (
    'DATA_KEY = "shared"\n\n\n'
    'async def handler(hub, entry):\n'
    '    return await hub.slots[DATA_KEY].unload(entry)\n')


def test_generated_characterization_catches_a_sibling_that_ignores_its_argument(
        tmp_path):
    repo, cluster = _make_two_site_repo(tmp_path, HANDLER_BODY)
    plan = plan_merge(cluster, repo)
    assert plan["ok"], plan.get("reason")
    rec = record_async_outputs(plan, repo)
    assert rec["ok"], rec.get("reason")
    test_code = make_async_test_file(plan, rec)
    tdir = repo / "tests_ambit"
    tdir.mkdir()
    tfile = tdir / "test_characterize_dupS.py"
    tfile.write_text(test_code, encoding="utf-8", newline="\n")

    rc, out = _run_pytest(repo, tfile)
    assert rc == 0, out                                  # steps 1+2: green

    apply_merge(plan, repo)                               # step 3
    rc, out = _run_pytest(repo, tfile)
    assert rc == 0, out                                   # step 4: green

    # sabotage: a behavior-divergent sibling that IGNORES its argument
    shared = repo / "pkg" / "ambit_shared_dupS.py"
    divergent = shared.read_text(encoding="utf-8").replace(
        "hub.slots[DATA_KEY].unload(entry)",
        "hub.slots[DATA_KEY].unload(None)")
    shared.write_text(divergent, encoding="utf-8")
    rc, out = _run_pytest(repo, tfile)
    assert rc != 0, ("the generated characterization stayed green on a "
                     "sibling that ignores its argument")


def test_generated_characterization_catches_a_sibling_that_returns_a_constant(
        tmp_path):
    repo, cluster = _make_two_site_repo(tmp_path, HANDLER_BODY)
    plan = plan_merge(cluster, repo)
    assert plan["ok"], plan.get("reason")
    rec = record_async_outputs(plan, repo)
    test_code = make_async_test_file(plan, rec)
    tdir = repo / "tests_ambit"
    tdir.mkdir()
    tfile = tdir / "test_characterize_dupS.py"
    tfile.write_text(test_code, encoding="utf-8", newline="\n")
    apply_merge(plan, repo)
    rc, out = _run_pytest(repo, tfile)
    assert rc == 0, out

    # sabotage: a behavior-divergent sibling that returns a hard constant,
    # never touching its stubbed parameters at all
    shared = repo / "pkg" / "ambit_shared_dupS.py"
    divergent = shared.read_text(encoding="utf-8").replace(
        "async def handler(hub, entry):\n"
        "    return await hub.slots[DATA_KEY].unload(entry)",
        "async def handler(hub, entry):\n"
        "    return True")
    shared.write_text(divergent, encoding="utf-8")
    rc, out = _run_pytest(repo, tfile)
    assert rc != 0, ("the generated characterization stayed green on a "
                     "sibling that returns a hard-coded constant")


def test_generated_characterization_catches_a_dropped_await(tmp_path):
    # a stub whose __await__ is a no-op (`return self`) gives `await f(x)`
    # and `f(x)` byte-identical reprs — a dropped await, the one semantic
    # that distinguishes async from sync, would be invisible.
    repo, cluster = _make_two_site_repo(tmp_path, HANDLER_BODY)
    plan = plan_merge(cluster, repo)
    assert plan["ok"], plan.get("reason")
    rec = record_async_outputs(plan, repo)
    assert rec["ok"], rec.get("reason")
    test_code = make_async_test_file(plan, rec)
    tdir = repo / "tests_ambit"
    tdir.mkdir()
    tfile = tdir / "test_characterize_dupS.py"
    tfile.write_text(test_code, encoding="utf-8", newline="\n")
    apply_merge(plan, repo)
    rc, out = _run_pytest(repo, tfile)
    assert rc == 0, out

    # sabotage: drop the await — the sibling returns an un-awaited
    # coroutine instead of the real (awaited) result
    shared = repo / "pkg" / "ambit_shared_dupS.py"
    divergent = shared.read_text(encoding="utf-8").replace(
        "return await hub.slots[DATA_KEY].unload(entry)",
        "return hub.slots[DATA_KEY].unload(entry)")
    shared.write_text(divergent, encoding="utf-8")
    rc, out = _run_pytest(repo, tfile)
    assert rc != 0, ("the generated characterization stayed green on a "
                     "sibling that dropped its own await")


def test_generated_async_test_catches_a_broken_delegation_import(tmp_path):
    # a regex that captured the imported MODULE and then discarded it
    # would let any `from X import handler` line satisfy the assertion, so
    # a deleted or misdirected consolidation import would stay green. The
    # check is anchored to the exact module this plan wired.
    repo, cluster = _make_two_site_repo(tmp_path, HANDLER_BODY)
    plan = plan_merge(cluster, repo)
    assert plan["ok"], plan.get("reason")
    rec = record_async_outputs(plan, repo)
    assert rec["ok"], rec.get("reason")
    test_code = make_async_test_file(plan, rec)
    tdir = repo / "tests_ambit"
    tdir.mkdir()
    tfile = tdir / "test_characterize_dupS.py"
    tfile.write_text(test_code, encoding="utf-8", newline="\n")
    apply_merge(plan, repo)
    rc, out = _run_pytest(repo, tfile)
    assert rc == 0, out

    edits = {e["file"]: e for e in plan["edits"]}
    correct_import = edits["pkg/a.py"]["replacement"]
    a = repo / "pkg" / "a.py"
    a.write_text(a.read_text(encoding="utf-8").replace(
        correct_import, "from pkg.somewhere_else import handler"),
        encoding="utf-8")
    rc, out = _run_pytest(repo, tfile)
    assert rc != 0, ("the generated characterization stayed green when the "
                     "delegation import pointed somewhere else")


# ── run_async_stub covers every parameter kind ──────────────────────────────

def test_run_async_stub_covers_keyword_only_parameters():
    code = ('async def handler(hub, *, entry):\n'
           '    return await hub.slots.unload(entry)\n')
    out = run_async_stub(code, "handler")
    assert not out["return"].startswith("raises TypeError")
    assert out["calls"]


def test_run_async_stub_covers_positional_only_parameters():
    code = ('async def handler(hub, entry, /):\n'
           '    return await hub.slots.unload(entry)\n')
    out = run_async_stub(code, "handler")
    assert not out["return"].startswith("raises TypeError")
    assert out["calls"]


def test_generated_characterization_covers_keyword_only_signature_end_to_end(
        tmp_path):
    # stubbing only fdef.args.args would under-supply a keyword-only
    # parameter in the real call, so EVERY variant (correct or sabotaged)
    # would crash the same arity TypeError before its own logic ever ran,
    # staying green for a hard-coded constant too.
    body = ('async def handler(hub, *, entry):\n'
           '    return await hub.slots.unload(entry)\n')
    repo, cluster = _make_two_site_repo(tmp_path, body)
    plan = plan_merge(cluster, repo)
    assert plan["ok"], plan.get("reason")
    rec = record_async_outputs(plan, repo)
    assert rec["ok"], rec.get("reason")
    test_code = make_async_test_file(plan, rec)
    tdir = repo / "tests_ambit"
    tdir.mkdir()
    tfile = tdir / "test_characterize_dupS.py"
    tfile.write_text(test_code, encoding="utf-8", newline="\n")
    apply_merge(plan, repo)
    rc, out = _run_pytest(repo, tfile)
    assert rc == 0, out

    shared = repo / "pkg" / "ambit_shared_dupS.py"
    divergent = shared.read_text(encoding="utf-8").replace(
        "return await hub.slots.unload(entry)", "return True")
    shared.write_text(divergent, encoding="utf-8")
    rc, out = _run_pytest(repo, tfile)
    assert rc != 0, ("the generated characterization stayed green on a "
                     "keyword-only-signature sibling that returns a "
                     "hard-coded constant")


def test_characterization_green_before_and_after_merge_on_a_safe_async_cluster(
        tmp_path):
    # the full four-step sequence, end to end, on a cluster whose free
    # names are ALL provably portable (identically-imported types, no
    # site-specific globals). dup004's CAPTURING shape fails that proof (see
    # test_plan_refuses_the_capturing_dup004_shape_for_free_variable_capture
    # above) — this proves the sequence itself works when the proof holds.
    repo, cluster = _dup004_repo_safe(tmp_path)
    plan = plan_merge(cluster, repo)
    assert plan["ok"], plan.get("reason")
    rec = record_async_outputs(plan, repo)
    assert rec["ok"], rec.get("reason")
    test_code = make_async_test_file(plan, rec)
    tdir = repo / "tests_ambit"
    tdir.mkdir()
    tfile = tdir / "test_characterize_dup004.py"
    tfile.write_text(test_code, encoding="utf-8", newline="\n")

    rc, out = _run_pytest(repo, tfile)
    assert rc == 0, out                                  # steps 1+2

    apply_merge(plan, repo)                               # step 3
    shared = (repo / "plugins/meter/"
             "ambit_shared_dup004.py")
    assert shared.exists()
    assert "async def stop_entry(" in \
        shared.read_text(encoding="utf-8")
    site = repo / "plugins/meter/__init__.py"
    assert "async def stop_entry" not in \
        site.read_text(encoding="utf-8")

    rc, out = _run_pytest(repo, tfile)
    assert rc == 0, out                                  # step 4


# ── UnparseableSource / basic wiring parity for the async path ─────────────

def test_run_async_stub_pins_a_raised_exception_as_behavior():
    code = 'async def h(x):\n    raise ValueError("nope")\n'
    out = run_async_stub(code, "h")
    assert out["return"] == "raises ValueError: nope"
    assert out["calls"] == []


# ── CLI wiring: the async path must actually be reached from the command
# line, not just from direct API calls ─────────────────────────────────────

def test_cli_merge_routes_an_async_cluster_through_the_async_path(tmp_path):
    # _cmd_merge must not call the SYNC record_outputs/make_test_file for
    # every cluster — an async cluster that got this far would silently
    # run a coroutine through the sync path. This drives the real CLI end
    # to end on a genuinely mergeable async cluster and proves the report
    # actually lands.
    import json as _json
    from ambitgraph.cli import main

    repo, cluster = _dup004_repo_safe(tmp_path)
    scan = tmp_path / "scan"
    (scan / "results").mkdir(parents=True)
    (scan / "results" / "duplication.json").write_text(
        _json.dumps({"clusters": [cluster]}), encoding="utf-8")

    rc = main(["merge", "--scan", str(scan), "--cluster", "dup004",
              "--repo", str(repo), "--demo", "--execute"])
    assert rc == 0
    report = scan / "merge-dup004" / "merge-report.html"
    assert report.exists()
    assert "stop_entry" in report.read_text(encoding="utf-8")
