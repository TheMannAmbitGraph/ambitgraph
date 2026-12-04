"""Characterization stubs iterate honestly.

CONTEXT. A parameterized consolidation passes the never-automatic wall
(test_parameterized_wall.py) and then the per-site behavior-proof gate
(record_parameterized_outputs). A `_StubRecorder.__iter__` that raised
`_StubProtocolGap` unconditionally would make NOTHING that iterates a
stubbed free name characterizable, and the gate would refuse with:

    this site's behavior could not be characterized at all
    (<site> — iteration over 'BINARY_SENSORS' — a stub has no defined
    contents) — every site in a parameterized consolidation must be proven
    individually, so a site that cannot be pinned refuses the whole
    proposal; partial proof is no proof

Under those semantics the refusal is correct, but it is a capability gap,
not a design law: the body of the dup075 shape (the fixture below) is exactly

    coordinator = settings.live_state
    async_register_items([EntityCls(coordinator, item) for item in ITEMS])

an iteration over a module-level constant, with no data-dependent branch.

THE FOUR LAWS THIS FILE PINS:

  1. Iterating a stubbed free name yields a FIXED, deterministic
     sequence of `_StubRecorder._ITER_N` sentinel elements. Each is
     itself a recording stub: attribute access, a call, or a subscript on
     it is captured in the trace at that element's own indexed path
     (`NAME[0].attr`, `NAME[1]()`, ...), so content-shaped behavior
     differences between two divergent bodies still show up as trace
     differences — see test_dup075_shape_characterizes_cleanly_*.

  2. The proof standard does NOT weaken. Sentinel semantics are identical
     before and after, per site, still keyed per site, never compared
     cross-site — see test_dup075_shape_passes_the_after_
     proof and the SABOTAGE TABLE below (section (C)), which proves every
     one of a wide range of hand-sabotaged AFTER bodies still turns the
     per-site proof red.

  3. Fail-closed remains the default for a shape sentinels genuinely
     cannot pin — see test_branching_on_*_still_refuses. `async for` is
     untouched and still refuses outright (a materially different
     protocol, not needed by any characterized site yet) — see
     test_async_for_over_a_stub_still_refuses.

  4. Taint (the "this came from an iterated element" marker) propagates
     through attribute access, subscript, call-result and await ON a
     tainted value — never through a value merely PASSED as an argument
     to an untainted stub, which stays untainted — see
     test_taint_does_not_propagate_through_call_arguments.

Two false-green classes the four laws above do not cover on their own are
closed here:

  5. FIXED-N TRUNCATION. At a single `_ITER_N`, `list(X)[:2]`, an
     `enumerate`/`islice` cap, and a manual `break` would all pin IDENTICALLY
     to honest unbounded iteration — and `a, b = X` unpacking would pin clean
     at N==2 while raising `ValueError` on any real list longer than 2.
     Closed by TWO independent, redundant mechanisms in
     `ambitgraph.parameterize`: every site is characterized at BOTH
     `_DUAL_ITER_N` values (2 and 7) and both pins must agree
     (`record_parameterized_outputs`, `_check_site`); and, independently,
     `run_module_stub` refuses ANY run whose trace logged an `iterate`
     event but never touched that event's last manufactured index
     (`_iteration_coverage_gap`) — see test_dup075_shape_characterizes_
     cleanly_before_the_change (both Ns pinned) and the `truncation-*`/
     `s6-unpack-arity-n` rows in the sabotage table.

  6. TAINT ESCAPED __bool__. Nine content-branching rewrites — `!=`
     against a literal (direct and on a tainted attribute), a `str()`
     substring or prefix filter, `len(str(item))`, `sorted(...,
     key=str)`, and a `dict.fromkeys`/`set` dedupe — turn a tainted
     element's content into a real Python value WITHOUT ever calling
     `bool()` on it, and would pin identically under a __bool__-only
     guard. `_StubRecorder._refuse_tainted` is called from
     `__eq__`/`__ne__`/`__lt__`/`__gt__`/
     `__hash__`/`__str__`/`__format__`/`__len__`/`__contains__` too, not
     just `__bool__` — see the `taint-*` rows in the sabotage table.
     `__repr__` is deliberately UNGUARDED (the trace is built from
     `repr()`). `is` / `is not None` remains a PERMANENT, NAMED,
     UNCLOSABLE gap — Python's identity test has no dunder hook — see
     test_is_not_none_filter_is_a_documented_permanent_gap; it is never
     implied-covered by law 6.
"""
import subprocess
import sys
from pathlib import Path

import pytest

from ambitgraph import parameterize as pz
from ambitgraph.merge import _StubProtocolGap, _StubRecorder

# ── (A) direct unit tests on _StubRecorder — the primitive itself ─────────

def test_iteration_yields_a_fixed_deterministic_sequence_of_sentinels():
    log = []
    stub = _StubRecorder("ITEMS", log)
    first = list(stub)
    second = list(stub)
    assert len(first) == _StubRecorder._ITER_N == 2
    assert [e._path for e in first] == ["ITEMS[0]", "ITEMS[1]"]
    # deterministic: iterating the SAME stub twice gives the same paths
    assert [e._path for e in first] == [e._path for e in second]
    assert all(e._tainted for e in first)


def test_iteration_is_recorded_in_the_trace_as_such():
    """Law 1: "N fixed ... recorded in the trace as such" —
    the fact of iteration, and the element count, is a logged event, not
    invisible plumbing. A rewrite that stops iterating a name entirely
    loses this log entry, which is itself an observable trace difference."""
    log = []
    stub = _StubRecorder("ITEMS", log)
    list(stub)
    iterate_entries = [c for c in log if c.get("kind") == "iterate"]
    assert len(iterate_entries) == 1
    assert iterate_entries[0]["path"] == "ITEMS"
    assert iterate_entries[0]["args"] == [repr(_StubRecorder._ITER_N)]


def test_attribute_call_and_subscript_on_an_element_are_captured_by_index():
    """A bare `.attr`/`[key]` with nothing done with it logs nothing —
    same as any other stub access, unchanged by iteration: there is
    nothing to observe until the derived value is USED (called, or
    embedded in another call's argument repr). Once used, its path —
    carrying the originating element's index — is exactly what lands in
    the trace, so a body whose behavior depends on which element (or
    which attribute of an element) it touches is distinguishable."""
    log = []
    elems = list(_StubRecorder("ITEMS", log))
    sink = _StubRecorder("sink", log)
    sink(elems[0].name)        # attribute access, observed via a call arg
    sink(elems[1]["key"])      # subscript, observed via a call arg
    elems[1](1, 2)             # the element itself, called directly
    entries = [c for c in log if c.get("kind") != "iterate"]
    assert any(c["args"] == ["<stub:ITEMS[0].name>"] for c in entries)
    assert any(c["args"] == ["<stub:ITEMS[1]['key']>"] for c in entries)
    assert any(c["path"] == "ITEMS[1]" for c in entries)


def test_an_untainted_stub_keeps_the_default_true_truthiness():
    """No regression: a stub that was never itself iterated keeps the
    ordinary truthiness — bool() succeeds and returns True
    (Python's ordinary default for an object with neither __bool__ nor
    __len__), which existing pins may depend on."""
    assert bool(_StubRecorder("core", [])) is True


def test_truthiness_of_an_iterated_element_refuses():
    stub = _StubRecorder("ITEMS", [])
    elem = next(iter(stub))
    with pytest.raises(_StubProtocolGap, match="truthiness"):
        bool(elem)


def test_truthiness_of_a_value_derived_from_an_element_also_refuses():
    """Taint propagates through attribute access and subscript — content
    reached FROM an element is equally unprovable as the element itself."""
    stub = _StubRecorder("ITEMS", [])
    elem = next(iter(stub))
    with pytest.raises(_StubProtocolGap, match="truthiness"):
        bool(elem.enabled)
    with pytest.raises(_StubProtocolGap, match="truthiness"):
        bool(elem["key"])


def test_taint_does_not_propagate_through_call_arguments():
    """An element PASSED to an untainted callable does not make the
    callable's return value tainted — taint tracks "derived from an
    element by attribute/subscript/call/await", not "touched an element
    somewhere in its argument list"."""
    log = []
    elem = next(iter(_StubRecorder("ITEMS", log)))
    instance = _StubRecorder("EntityCls", log)(elem)
    assert bool(instance) is True


# Nine content-branching rewrites turn a tainted element into a real
# Python value WITHOUT ever calling bool() on it, and all nine pin
# identically under a __bool__-only guard. Each dunder that can
# do this refuses the same way, directly pinned here on the primitive
# (the sabotage table in section (C) proves the SAME guards hold through
# the full generated-proof pipeline, end to end).

@pytest.mark.parametrize("op", [
    lambda e: e == "x", lambda e: e != "x", lambda e: e < "x",
    lambda e: e > "x", lambda e: hash(e), lambda e: str(e),
    lambda e: format(e), lambda e: len(e), lambda e: "x" in e,
], ids=["eq", "ne", "lt", "gt", "hash", "str", "format", "len", "contains"])
def test_tainted_value_producing_protocols_all_refuse(op):
    stub = _StubRecorder("ITEMS", [])
    elem = next(iter(stub))
    with pytest.raises(_StubProtocolGap):
        op(elem)


def test_untainted_stub_equality_and_hash_are_unchanged():
    """Defining __eq__/__hash__ on the class must reproduce, not alter,
    Python's default identity-based behavior for any stub that
    was never iterated — a regression guard for widening the taint guard
    beyond __bool__ (law 6)."""
    log = []
    a = _StubRecorder("core", log)
    b = _StubRecorder("core", log)      # same path, DIFFERENT object
    assert a == a and not (a != a)
    assert not (a == b) and (a != b)    # identity, not path, decides ==
    assert hash(a) == hash(a)           # stable across calls
    assert isinstance(hash(a), int)


def test_untainted_stub_repr_still_works_and_is_never_guarded():
    """__repr__ is deliberately EXEMPT from the taint guard (the trace
    itself is built from repr()) — for BOTH tainted and untainted stubs,
    since _pin_repr() is called on call arguments regardless of taint."""
    stub = _StubRecorder("ITEMS", [])
    elem = next(iter(stub))
    assert repr(stub) == "<stub:ITEMS>"
    assert repr(elem) == "<stub:ITEMS[0]>"       # tainted, still reprs


def test_async_for_over_a_stub_still_refuses():
    """Law 3's explicit scope boundary: `async for` is a
    materially different protocol (an awaitable per element) from plain
    `for`, and stub iteration does not widen to it — no characterized site needs
    it, and speculative widening is never this codebase's posture."""
    from ambitgraph.merge import run_async_stub
    code = ("async def h(items):\n"
           "    async for item in items:\n"
           "        await item.process()\n"
           "    return True\n")
    out = run_async_stub(code, "h")
    assert out.get("vacuous"), out
    assert "async for" in out["vacuous"].lower()


# ── (B) the dup075 shape, end to end ───────────────────────────────────────
# The refused consolidation's shape, as an invented hermetic fixture: two
# async `async_start_platform` sites, one directory, one substitution point
# (the entity class), an identically-imported module-level constant both
# sites iterate, and a two-statement body.

_CONST = 'BINARY_SENSORS = ("alpha", "beta")\n'

_ENTITY = '''class QueueBinarySensor:
    """A binary sensor entity, platform one."""


class DemoBinarySensor:
    """A binary sensor entity, platform two."""
'''

_ITER_SITE = '''from plantkit.settings_store import SettingsRecord
from plantkit.core import PlantCore

from .const import BINARY_SENSORS
from .entity import {cls}


async def async_start_platform(
    core: PlantCore,
    settings: SettingsRecord,
    async_register_items,
) -> None:
    """{doc}"""
    coordinator = settings.live_state
    async_register_items([{cls}(coordinator, item) for item in BINARY_SENSORS])
'''

# still-refuses fixtures (law 3): the same body, but the
# comprehension branches on an element's truthiness — direct, and via an
# attribute reached from the element.
_ITER_SITE_FILTERED_DIRECT = _ITER_SITE.replace(
    "for item in BINARY_SENSORS]", "for item in BINARY_SENSORS if item]")
_ITER_SITE_FILTERED_ATTR = _ITER_SITE.replace(
    "for item in BINARY_SENSORS]",
    "for item in BINARY_SENSORS if item.enabled]")

_SITES = (("binary_sensor", "QueueBinarySensor"),
         ("sensor", "DemoBinarySensor"))

REAL_REFUSAL_FRAGMENT = "a stub has no defined contents"

# the exact iteration tail every sabotage in section (C) rewrites, in the
# SHARED unit's post-merge source (`_ITER_SITE`'s own body, verbatim)
ITER = "for item in BINARY_SENSORS]"


def _iter_repo(tmp_path, *, body=_ITER_SITE, sites=_SITES):
    repo = tmp_path / "repo"
    pkg = repo / "pkg"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8", newline="\n")
    (pkg / "const.py").write_text(_CONST, encoding="utf-8", newline="\n")
    (pkg / "entity.py").write_text(_ENTITY, encoding="utf-8", newline="\n")
    for stem, cls in sites:
        text = body.format(cls=cls, doc=f"Set up the demo {stem} platform.")
        (pkg / f"{stem}.py").write_text(text, encoding="utf-8", newline="\n")
    return repo


def _iter_cluster(sites=_SITES, cid="dup075"):
    members = [{"file": f"pkg/{stem}.py",
                "anchor": f"pkg/{stem}.py::async_start_platform", "line": 8}
               for stem, _cls in sites]
    return {"id": cid, "size": len(members), "mean_similarity": 0.97,
            "medoid": members[0]["anchor"], "members": members}


def _write_tests(repo, plan, rec):
    tdir = Path(repo) / "tests_ambit"
    tdir.mkdir(exist_ok=True)
    tfile = tdir / f"test_parameterized_{plan['cluster_id']}.py"
    tfile.write_text(pz.make_parameterized_test_file(plan, rec),
                     encoding="utf-8", newline="\n")
    return tfile


def _pytest(repo, tfile):
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", str(tfile)],
                       cwd=str(repo), capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def test_dup075_shape_characterizes_cleanly_before_the_change(tmp_path):
    """A stub that cannot iterate refuses this exact fixture with the
    real, verbatim message REAL_REFUSAL_FRAGMENT is taken from. This is
    the GREEN half: that refusal is gone, and both sites pin cleanly and
    per-site (neither site's pin is compared to the other's — only
    that each is non-empty and internally distinct) AT BOTH `_DUAL_ITER_N`
    element counts (`rec["pins"][key]` is
    `{n: pin_at_n, ...}`, one pin per count, not a single flat pin)."""
    repo = _iter_repo(tmp_path)
    plan = pz.plan_parameterized_merge(_iter_cluster(), repo)
    assert plan["ok"], plan.get("reason")
    rec = pz.record_parameterized_outputs(plan, repo)
    # the disappearance of the real refusal, asserted directly
    assert REAL_REFUSAL_FRAGMENT not in repr(rec)
    assert rec["ok"], rec.get("reason")
    assert set(rec["pins"]) == {"pkg/binary_sensor.py::async_start_platform",
                                "pkg/sensor.py::async_start_platform"}
    a_by_n = rec["pins"]["pkg/binary_sensor.py::async_start_platform"]
    b_by_n = rec["pins"]["pkg/sensor.py::async_start_platform"]
    assert set(a_by_n) == set(b_by_n) == set(pz._DUAL_ITER_N)
    for n in pz._DUAL_ITER_N:
        a, b = a_by_n[n], b_by_n[n]
        assert a != b, f"two genuinely different sites pinned identically at N={n}"
        assert any("QueueBinarySensor" in c["path"] for c in a["calls"])
        assert any("DemoBinarySensor" in c["path"] for c in b["calls"])
        assert any(c.get("kind") == "iterate" and c["args"] == [repr(n)]
                   for c in a["calls"])
        # full coverage: the trace reaches every sentinel index at this N
        assert any(f"[{n - 1}]" in str(c) for c in a["calls"]), (
            f"N={n} pin never touches the last sentinel index")
    assert all(v > 0 for v in rec["proof_counts"].values())


@pytest.fixture
def dup075_merged(tmp_path):
    """The full Feathers loop on the dup075 shape: pin (before), generate
    the per-site proof file, apply the merge, and confirm the generated
    proof is green on the consolidated code — before any sabotage."""
    repo = _iter_repo(tmp_path)
    plan = pz.plan_parameterized_merge(_iter_cluster(), repo)
    assert plan["ok"], plan.get("reason")
    rec = pz.record_parameterized_outputs(plan, repo)
    assert rec["ok"], rec.get("reason")
    tfile = _write_tests(repo, plan, rec)
    pz.apply_parameterized_merge(plan, repo)
    rc, out = _pytest(repo, tfile)
    assert rc == 0, out
    return repo, plan, rec, tfile


def test_dup075_shape_passes_the_after_proof(dup075_merged):
    repo, plan, rec, tfile = dup075_merged
    rc, out = _pytest(repo, tfile)
    assert rc == 0, out
    assert "2 passed" in out or "3 passed" in out, out
    shared = repo / plan["shared_module"]
    assert shared.exists()
    assert "for item in BINARY_SENSORS" in shared.read_text(
        encoding="utf-8")
    # every site delegates — nothing left owning the iteration directly
    for stem, _cls in _SITES:
        site_text = (repo / "pkg" / f"{stem}.py").read_text(
            encoding="utf-8")
        assert "ambit_shared_dup075" in site_text
        assert "for item in BINARY_SENSORS" not in site_text


# ── (C) the false-green guard — SABOTAGE TABLE. One row per: the
# truncation family (all four forms
# law 5 closes), every content-branching protocol that escapes a
# __bool__-only taint guard (law 6), the
# unpacking case (the worst truncation shape — silent at N==2, a crash
# at any larger N), and the two basic rows
# (swapped constructor args; a direct truthiness filter). EVERY row must
# turn the generated per-site proof red — a row that stays green is a
# false-green hole, full stop. The ONE deliberate exception is verified
# separately, below this table, as a documented permanent limit, never
# silently folded into "every row reds." ───────────────────────────────

def _replace_sabotage(old: str, new: str):
    def sabotage(shared_path, param):
        text = shared_path.read_text(encoding="utf-8")
        assert old in text, f"sabotage target {old!r} not in shared unit:\n{text}"
        shared_path.write_text(text.replace(old, new),
                               encoding="utf-8", newline="\n")
    return sabotage


def _swap_args_sabotage(shared_path, param):
    text = shared_path.read_text(encoding="utf-8")
    old = f"{param}(coordinator, item)"
    new = f"{param}(item, coordinator)"
    assert old in text, text
    shared_path.write_text(text.replace(old, new),
                           encoding="utf-8", newline="\n")


def _unpack_sabotage(shared_path, param):
    text = shared_path.read_text(encoding="utf-8")
    old = f"async_register_items([{param}(coordinator, item) {ITER})"
    new = (f"a, b = BINARY_SENSORS\n"
           f"    async_register_items([{param}(coordinator, a), "
           f"{param}(coordinator, b)])")
    assert old in text, text
    shared_path.write_text(text.replace(old, new),
                           encoding="utf-8", newline="\n")


_ORIG_BODY_TPL = ("    coordinator = settings.live_state\n"
                  "    async_register_items([{param}(coordinator, item) "
                  + ITER + ")")


def _break_sabotage(shared_path, param):
    text = shared_path.read_text(encoding="utf-8")
    old = _ORIG_BODY_TPL.format(param=param)
    new = ("    coordinator = settings.live_state\n"
          "    out = []\n"
          "    for n, item in enumerate(BINARY_SENSORS):\n"
          "        if n >= 2:\n"
          "            break\n"
          f"        out.append({param}(coordinator, item))\n"
          "    async_register_items(out)")
    assert old in text, text
    shared_path.write_text(text.replace(old, new),
                           encoding="utf-8", newline="\n")


def _islice_sabotage(shared_path, param):
    text = shared_path.read_text(encoding="utf-8")
    old = _ORIG_BODY_TPL.format(param=param)
    new = ("    import itertools\n"
          "    coordinator = settings.live_state\n"
          f"    async_register_items([{param}(coordinator, item) for item "
          "in itertools.islice(BINARY_SENSORS, 2)])")
    assert old in text, text
    shared_path.write_text(text.replace(old, new),
                           encoding="utf-8", newline="\n")


SABOTAGE_TABLE = [
    # -- the truncation family (law 5): all four real-world shapes --
    ("truncation-slice",
     _replace_sabotage(ITER, "for item in list(BINARY_SENSORS)[:2]]")),
    ("truncation-enumerate-guard",
     _replace_sabotage(
         ITER, "for i, item in enumerate(BINARY_SENSORS) if i < 2]")),
    ("truncation-manual-break", _break_sabotage),
    ("truncation-islice", _islice_sabotage),
    # -- the unpacking case: silent at N==2, crashes for real at N>2 --
    ("s6-unpack-arity-n", _unpack_sabotage),
    # -- taint escapes (law 6): every protocol that turns tainted
    # content into a real value without __bool__ --
    ("taint-ne-literal",
     _replace_sabotage(ITER, 'for item in BINARY_SENSORS if item != "a"]')),
    ("taint-attr-ne-literal",
     _replace_sabotage(
         ITER, 'for item in BINARY_SENSORS if item.key != "a"]')),
    ("taint-str-in-filter",
     _replace_sabotage(
         ITER, 'for item in BINARY_SENSORS if "a" in str(item)]')),
    ("taint-str-prefix-filter",
     _replace_sabotage(
         ITER,
         'for item in BINARY_SENSORS if not str(item).startswith("_")]')),
    ("taint-len-str",
     _replace_sabotage(
         ITER, "for item in BINARY_SENSORS if len(str(item)) > 3]")),
    ("taint-sorted-key-str",
     _replace_sabotage(ITER, "for item in sorted(BINARY_SENSORS, key=str)]")),
    ("taint-dedupe",
     _replace_sabotage(ITER, "for item in dict.fromkeys(BINARY_SENSORS)]")),
    # -- the two basic rows: a truthiness filter and swapped arguments --
    ("original-filter-truthiness",
     _replace_sabotage(ITER, "for item in BINARY_SENSORS if item]")),
    ("original-swapped-args", _swap_args_sabotage),
]


@pytest.mark.parametrize("sabotage", [row[1] for row in SABOTAGE_TABLE],
                         ids=[row[0] for row in SABOTAGE_TABLE])
def test_sabotage_table_reds_the_generated_proof(dup075_merged, sabotage):
    """Every row: a behavior-changing hand-edit to the shared unit, made
    AFTER a normal green merge, must turn the (unmodified) generated proof
    file red. A green here is a false-green hole in coverage, not a
    passing test; this test's own per-row output is the full
    transcript."""
    repo, plan, rec, tfile = dup075_merged
    shared = repo / plan["shared_module"]
    param = plan["parameters"][0]["parameter"]
    sabotage(shared, param)
    rc, out = _pytest(repo, tfile)
    assert rc != 0, "false green -- sabotage went undetected:\n" + out


def test_is_not_none_filter_is_a_documented_permanent_gap(dup075_merged):
    """The ONE sabotage this program cannot catch, by design, forever:
    Python's `is` / `is not` identity test has no dunder hook, so no
    tainted-value guard can intercept it. `if item is not None:` pins
    identically before and after a rewrite that adds, removes, or changes
    that check. This test PINS THE GAP ITSELF — it asserts the sabotage
    stays green, so a future change that accidentally starts catching it
    (or, worse, one that widens refusal in a way that makes this an
    inconsistent surprise) is noticed here first, and so nobody mistakes
    silence on this row for coverage. See `_StubRecorder`'s docstring
    ("PERMANENT, NAMED LIMIT")."""
    repo, plan, rec, tfile = dup075_merged
    shared = repo / plan["shared_module"]
    text = shared.read_text(encoding="utf-8")
    assert ITER in text
    shared.write_text(
        text.replace(ITER, "for item in BINARY_SENSORS if item is not None]"),
        encoding="utf-8", newline="\n")
    rc, out = _pytest(repo, tfile)
    assert rc == 0, (
        "the `is not None` gap is no longer a gap -- if this now reds, "
        "update the docstrings and evidence README that name it as a "
        "permanent limit rather than leaving this assertion stale: " + out)


# ── (D) fail-closed still holds for a shape sentinels cannot pin ──────────

def test_branching_on_iterated_element_truthiness_still_refuses(tmp_path):
    repo = _iter_repo(tmp_path, body=_ITER_SITE_FILTERED_DIRECT)
    plan = pz.plan_parameterized_merge(_iter_cluster(), repo)
    assert plan["ok"], plan.get("reason")
    out = pz.record_parameterized_outputs(plan, repo)
    assert not out["ok"]
    assert "Traceback" not in out["reason"]
    reason = out["reason"].lower()
    assert "truthiness" in reason
    assert "iterat" in reason


def test_branching_on_an_elements_attribute_truthiness_still_refuses(
        tmp_path):
    """Taint propagates through attribute access (law 4): `if
    item.enabled:` refuses exactly as `if item:` does, even though
    `.enabled` is a brand-new _StubRecorder the element never directly
    is."""
    repo = _iter_repo(tmp_path, body=_ITER_SITE_FILTERED_ATTR)
    plan = pz.plan_parameterized_merge(_iter_cluster(), repo)
    assert plan["ok"], plan.get("reason")
    out = pz.record_parameterized_outputs(plan, repo)
    assert not out["ok"]
    assert "truthiness" in out["reason"].lower()
