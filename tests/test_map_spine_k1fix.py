"""Regression tests: ambit_map/load.py on malformed and order-sensitive artifacts.

Covers four behaviours:

  1. load_run() never raises TypeError on six artifact shapes where a
     non-str value sits in an identity slot (src_file/target_file/
     caller_unit/callee_unit/unit/ddl_owner), or where two unresolved rows
     on the same (src, plane, line) carry differently-typed `raw` values.
     "Never raises" is the loader's own contract (load.py docstring).
  2. the six adjacency dicts (includes/included_by/references/
     referenced_by/calls/called_by) keep a key order independent of
     PYTHONHASHSEED across processes; built by iterating a bare `set`,
     that order would be seed-dependent, the class of bug
     ambitgraph/edges.py documents.
  3. unit.inbound (carried verbatim from the artifact once the inbound
     conformance check passes) can diverge from
     len(included_by)+len(included_by)+len(referenced_by) whenever a
     self-edge or a phantom (unknown-endpoint) edge targets that unit --
     the reverse indexes quarantine those; the artifact's own inbound
     count does not know about the quarantine. load.py's HONEST LIMIT
     comment, above the adjacency dicts load_run builds, documents the gap
     and the two tests below pin it; it is not reconciled into a derived
     field.
  4. `bool` is a subclass of `int` in Python, so a JSON `true`/`false`
     would pass every `isinstance(x, int)` gate in load.py as if it were
     the int 1/0 -- e.g. edges.json's inbound {"uid": true} would yield
     Unit(inbound=True). Every such gate (inbound, table_index
     readers/writers, calls n_sites/first_site, tables site, symbols
     bytes/lines) also excludes bool explicitly.

This file duplicates the session-scoped real-engine-run fixture and the artifact
mutation helpers from tests/test_map_spine.py verbatim (both files are
outside the ambit_map wall, so importing the engine here to DRIVE it as a
subprocess and build fixtures is allowed -- see that file's own docstring)
rather than importing fixtures cross-module, which is the same posture
tests/test_map_spine.py's own docstring already explains and adopts for
itself relative to tests/conftest.py.
"""
import copy
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from ambit_map import load, model

import _samples  # tests/_samples.py

ROOT = Path(__file__).resolve().parents[1]
#: the map_repo family, its page samples under their page names
FIXTURE_REPO = _samples.family("map_repo")


# ---------------------------------------------------------------------------
# The session fixture: run the real engine once (duplicated from
# test_map_spine.py -- see module docstring for why this file does not
# import it cross-module).
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def _scan_result(tmp_path_factory):
    base = tmp_path_factory.mktemp("map_run_k1fix")
    cfg = base / "map_cfg.json"
    cfg.write_text('{"asset_roots": ["js/"]}\n', encoding="utf-8", newline="\n")
    out = base / "out"
    proc = subprocess.run(
        [sys.executable, "-m", "ambitgraph", "scan", str(FIXTURE_REPO),
         "--config", str(cfg), "--out", str(out)],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=300)
    assert proc.returncode in (0, 3), proc.stdout + proc.stderr
    return out, proc.returncode


@pytest.fixture(scope="session")
def map_run(_scan_result):
    return _scan_result[0]


@pytest.fixture(scope="session")
def pristine(map_run):
    m = load.load_run(map_run)
    assert isinstance(m, model.MapModel), m
    return m


# ---------------------------------------------------------------------------
# Mutation helpers (duplicated from test_map_spine.py) -- every synthetic
# case loads the REAL run's own artifacts and mutates a deep copy; never a
# hand-built artifact.
# ---------------------------------------------------------------------------

def _read(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def _write(p, obj):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=1), encoding="utf-8", newline="\n")


def _load_artifacts(map_run):
    symbols = _read(map_run / "results" / "symbols.json")
    edges = _read(map_run / "results" / "edges.json")
    inventory = _read(map_run / "inventory.json")
    return symbols, edges, inventory


def _clone(map_run, dest, *, symbols=None, edges=None, inventory=None):
    """Copy the REAL run into dest/'run', then overwrite the named
    artifacts."""
    run = Path(dest) / "run"
    shutil.copytree(map_run, run)
    if symbols is not None:
        _write(run / "results" / "symbols.json", symbols)
    if edges is not None:
        _write(run / "results" / "edges.json", edges)
    if inventory is not None:
        _write(run / "inventory.json", inventory)
    return run


def _reinbound(symbols, edges):
    """Recompute edges['inbound'] exactly as compute_inbound does, in
    place. Every mutation that touches a resolved edge's target/callee
    must call this, or the inbound conformance check (correctly) refuses
    the plane before the code under test is ever reached."""
    uids = sorted(f["uid"] for f in symbols["files"])
    inbound = {u: 0 for u in uids}
    for e in edges.get("includes", []):
        if e.get("resolved"):
            t = e["target_file"]
            inbound[t] = inbound.get(t, 0) + 1
    for e in edges.get("references", []):
        if e.get("resolved"):
            t = e["target_file"]
            inbound[t] = inbound.get(t, 0) + 1
    for e in edges.get("calls", []):
        t = e["callee_unit"]
        inbound[t] = inbound.get(t, 0) + 1
    edges["inbound"] = inbound


# ---------------------------------------------------------------------------
# Damaged-identity shapes on which load_run must not raise TypeError.
# Each variant is built from the REAL run's own edges.json, mutated
# minimally. The only required assertion, which the loader's own "never
# raises" contract sets, is that load_run returns a MapModel or a DamagedRun --
# never lets an exception escape.
# ---------------------------------------------------------------------------

def test_a_list_valued_src_file_never_raises(map_run, tmp_path):
    _, edges, _ = _load_artifacts(map_run)
    for row in edges["includes"]:
        if row["src_file"] == "web/page.jsp" and row["target_file"] == "web/shared.jsp":
            row["src_file"] = ["web/page.jsp"]
    # src is not the inbound-recompute's concern (only target_file/
    # callee_unit are), so the artifact's own inbound stays conformant
    # unmodified.
    run = _clone(map_run, tmp_path, edges=edges)
    result = load.load_run(run)
    assert isinstance(result, (model.DamagedRun, model.MapModel))


def test_a_list_valued_caller_unit_never_raises(map_run, tmp_path):
    _, edges, _ = _load_artifacts(map_run)
    edges["calls"][0]["caller_unit"] = ["web/page.jsp"]
    run = _clone(map_run, tmp_path, edges=edges)
    result = load.load_run(run)
    assert isinstance(result, (model.DamagedRun, model.MapModel))


def test_a_list_valued_callee_unit_never_raises(map_run, tmp_path):
    symbols, edges, _ = _load_artifacts(map_run)
    edges["calls"][0]["callee_unit"] = ["x"]
    # callee_unit IS the inbound-recompute's concern: with the row's
    # contribution now unrecomputable (non-str), the real run's own
    # 'web/shared.jsp': 2 no longer conforms, so the conformance check
    # would refuse the plane before the code under test is ever reached --
    # resync inbound the same way the loader's own _recompute_inbound
    # would (skip the non-str row) so this variant actually exercises it.
    edges["inbound"]["web/shared.jsp"] -= 1
    run = _clone(map_run, tmp_path, symbols=symbols, edges=edges)
    result = load.load_run(run)
    assert isinstance(result, (model.DamagedRun, model.MapModel))


def test_a_list_valued_table_unit_never_raises(map_run, tmp_path):
    _, edges, _ = _load_artifacts(map_run)
    edges["tables"][0]["unit"] = ["web/page.jsp"]
    run = _clone(map_run, tmp_path, edges=edges)
    result = load.load_run(run)
    assert isinstance(result, (model.DamagedRun, model.MapModel))


def test_a_nested_list_ddl_owner_never_raises(map_run, tmp_path):
    _, edges, _ = _load_artifacts(map_run)
    edges["table_index"]["widgets"]["ddl_owners"] = [["x"]]
    run = _clone(map_run, tmp_path, edges=edges)
    result = load.load_run(run)
    assert isinstance(result, (model.DamagedRun, model.MapModel))


def test_two_unresolved_rows_with_mixed_type_raw_never_raises(map_run, tmp_path):
    _, edges, _ = _load_artifacts(map_run)
    # A second unresolved include on the exact same (src, plane, line) as
    # the real one (app/main.py -> "requests", line 3), but with an int
    # target_file -- the sort key (plane, line, raw) at Unit-assembly time
    # then compares a str against an int.
    twin = None
    for row in edges["includes"]:
        if row["src_file"] == "app/main.py" and row.get("resolved") is False:
            twin = dict(row)
    assert twin is not None, "fixture's unresolved app/main.py row moved -- update this test"
    twin["target_file"] = 999
    edges["includes"].append(twin)
    run = _clone(map_run, tmp_path, edges=edges)
    result = load.load_run(run)
    assert isinstance(result, (model.DamagedRun, model.MapModel))


def test_all_six_damaged_identity_shapes_together_still_never_raise(map_run, tmp_path):
    """Belt-and-suspenders: the same six mutations as above, all applied to
    one run, still resolve to a MapModel or DamagedRun."""
    symbols, edges, _ = _load_artifacts(map_run)
    for row in edges["includes"]:
        if row["src_file"] == "web/page.jsp" and row["target_file"] == "web/shared.jsp":
            row["src_file"] = ["web/page.jsp"]
    edges["calls"][0]["caller_unit"] = ["web/page.jsp"]
    edges["calls"][0]["callee_unit"] = ["x"]
    edges["inbound"]["web/shared.jsp"] -= 1
    edges["tables"][0]["unit"] = ["web/page.jsp"]
    edges["table_index"]["widgets"]["ddl_owners"] = [["x"]]
    twin = None
    for row in edges["includes"]:
        if row["src_file"] == "app/main.py" and row.get("resolved") is False:
            twin = dict(row)
    assert twin is not None
    twin["target_file"] = 999
    edges["includes"].append(twin)
    run = _clone(map_run, tmp_path, symbols=symbols, edges=edges)
    result = load.load_run(run)
    assert isinstance(result, (model.DamagedRun, model.MapModel))


# ---------------------------------------------------------------------------
# The six adjacency dicts must have PYTHONHASHSEED-independent
# key order (sorted(unit_ids)), across separate processes/seeds.
# ---------------------------------------------------------------------------

_ADJACENCY_ATTRS = ("includes", "included_by", "references",
                    "referenced_by", "calls", "called_by")

_KEY_ORDER_SNIPPET = """
import json
from ambit_map import load
m = load.load_run(r{run!r})
out = {{name: list(getattr(m, name).keys()) for name in {attrs!r}}}
print(json.dumps(out))
"""


def _adjacency_key_order(run_dir, seed):
    env = dict(os.environ)
    env["PYTHONHASHSEED"] = seed
    script = _KEY_ORDER_SNIPPET.format(run=str(run_dir), attrs=_ADJACENCY_ATTRS)
    proc = subprocess.run([sys.executable, "-c", script], cwd=ROOT,
                           capture_output=True, text=True, encoding="utf-8",
                           env=env, timeout=60)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_adjacency_dict_key_order_is_sorted_regardless_of_hash_seed(map_run, pristine):
    expected = sorted(pristine.unit_ids)
    for seed in ("0", "1", "12345", "999"):
        keys = _adjacency_key_order(map_run, seed)
        for attr in _ADJACENCY_ATTRS:
            assert keys[attr] == expected, (
                f"{attr} key order under PYTHONHASHSEED={seed} was {keys[attr]!r}, "
                f"expected sorted(unit_ids) {expected!r}")


def test_adjacency_dict_key_order_agrees_across_two_different_seeds(map_run):
    keys_a = _adjacency_key_order(map_run, "1")
    keys_b = _adjacency_key_order(map_run, "99999")
    for attr in _ADJACENCY_ATTRS:
        assert keys_a[attr] == keys_b[attr]


# ---------------------------------------------------------------------------
# unit.inbound vs. the reverse-index sum can legitimately diverge when a
# self-edge or a phantom edge targets that unit. load.py's HONEST LIMIT
# comment, above the adjacency dicts load_run builds, documents the gap and
# these two reproductions pin it; no reconciled derived field exists.
# ---------------------------------------------------------------------------

def test_self_edge_makes_inbound_diverge_from_the_reverse_index_sum(map_run, tmp_path):
    symbols, edges, _ = _load_artifacts(map_run)
    for row in edges["includes"]:
        if row["src_file"] == "web/page.jsp" and row["target_file"] == "web/shared.jsp":
            row["target_file"] = "web/page.jsp"
    _reinbound(symbols, edges)
    run = _clone(map_run, tmp_path, symbols=symbols, edges=edges)
    m = load.load_run(run)
    assert m.edges_damaged is False

    u = "web/page.jsp"
    reverse_sum = len(m.included_by[u]) + len(m.called_by[u]) + len(m.referenced_by[u])
    # The artifact's own inbound (recomputed the way the engine would, with
    # no self-edge filter) says 1; the loader's reverse indexes quarantine
    # the self-edge into self_refs and never adjacency, so their sum is 0.
    # inversion_contract's identity does NOT hold here -- that is the gap.
    assert m.units[u].inbound == 1
    assert reverse_sum == 0
    assert m.units[u].inbound != reverse_sum


def test_phantom_src_makes_inbound_diverge_from_the_reverse_index_sum(map_run, tmp_path):
    symbols, edges, _ = _load_artifacts(map_run)
    for row in edges["includes"]:
        if row["src_file"] == "web/page.jsp" and row["target_file"] == "web/shared.jsp":
            row["src_file"] = "web/ghost.jsp"
    # src is not part of the inbound recompute (only target_file/
    # callee_unit are), so the artifact's own inbound for web/shared.jsp
    # (2: one include, one call) stays conformant without a resync.
    run = _clone(map_run, tmp_path, symbols=symbols, edges=edges)
    m = load.load_run(run)
    assert m.edges_damaged is False

    u = "web/shared.jsp"
    assert m.included_by[u] == ()
    assert any(p.plane == "include" and p.dst == "web/ghost.jsp" for p in m.phantom_edges)
    reverse_sum = len(m.included_by[u]) + len(m.called_by[u]) + len(m.referenced_by[u])
    # Only the call edge survives (the include was quarantined as a
    # phantom because its src is now unknown); the artifact's inbound
    # count of 2 never learns about the quarantine.
    assert m.units[u].inbound == 2
    assert reverse_sum == 1
    assert m.units[u].inbound != reverse_sum


# ---------------------------------------------------------------------------
# bool is a subclass of int in Python, so a JSON `true` passes
# every `isinstance(x, int)` gate in load.py as if it were the int 1 (or a
# JSON `false` as if it were 0). Every one of those gates must additionally
# reject bool. Two pinned reproductions below: the inbound gate and the
# table_index readers/writers gate.
# ---------------------------------------------------------------------------

def test_inbound_gate_rejects_a_json_true_as_non_int(map_run, tmp_path):
    """One unit whose real inbound is exactly 1 has that count mutated to
    the JSON literal true. In Python `1 == True`, so the inbound
    conformance check does not flag this as a mismatch -- the mutation
    reaches the inbound gate under test unobstructed. A `true` in an int-typed artifact field is malformed
    data, not a spelling of 1: it must be treated as non-int and default to
    0, and the resulting field must carry an actual int, never a bool.

    Steps: read the real run's artifacts, pick the first unit (by name)
    whose artifact inbound is exactly 1 -- chosen by that rule rather than
    by name, so a change in which files point at which never silently
    removes the premise -- mutate it, reload, and check the gate.

    WHY THE CHOICE IS DERIVED AND NOT NAMED, which is the whole of this
    test's fragility. The setup depends on `1 == True` carrying the
    mutation past conformance, so it needs a unit whose real inbound is
    exactly 1. `app/helpers.py` does NOT qualify: the
    Python attribute lane resolves `app/main.py`'s `app.helpers.shout(r)`
    to it and draws a second edge, making its real inbound 2. At 2 the
    mutation no longer compares equal, conformance flags it, and the test
    dies before reaching the gate it exists to exercise -- passing or
    failing for a reason with nothing to do with bools. A named unit turns
    that into a silent change of what is being tested; deriving it means
    the premise either holds or says so.

    `type(count) is int` rather than isinstance, deliberately: a bool IS an
    int to isinstance, so an already-mutated field would select itself and
    the test would mutate true to true and prove nothing."""
    symbols, edges, _ = _load_artifacts(map_run)
    # the first unit, by name, that exactly one edge row points at
    uid = next((name for name, count in sorted(edges["inbound"].items())
                if count == 1 and type(count) is int), None)
    assert uid is not None, (
        "premise: the fixture run has no unit with an inbound of exactly 1")
    edges["inbound"][uid] = True
    run = _clone(map_run, tmp_path, symbols=symbols, edges=edges)
    m = load.load_run(run)
    assert m.edges_damaged is False
    u = m.units[uid]
    assert u.inbound == 0
    assert type(u.inbound) is int
    assert not isinstance(u.inbound, bool)


def test_table_index_readers_writers_gate_rejects_json_true_as_non_int(map_run, tmp_path):
    """table_index.widgets.readers/writers mutated to JSON true. Neither
    field participates in the inbound recompute, so this reaches the
    table_index gate under test unobstructed regardless of conformance."""
    _, edges, _ = _load_artifacts(map_run)
    edges["table_index"]["widgets"]["readers"] = True
    edges["table_index"]["widgets"]["writers"] = True
    run = _clone(map_run, tmp_path, edges=edges)
    m = load.load_run(run)
    assert m.edges_damaged is False
    t = m.node("t:widgets")
    assert t.readers == 0
    assert t.writers == 0
    assert type(t.readers) is int and not isinstance(t.readers, bool)
    assert type(t.writers) is int and not isinstance(t.writers, bool)
