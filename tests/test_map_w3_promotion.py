"""Tests: the client-API table plane promotion and resolved route/mount
unit->unit edges.

The table-plane tests use their own real-engine session fixture
(tests/fixtures/w3_supabase_repo) -- never a hand-built MapModel for the
LOADED model, since a hand-built model bypasses load.py's own parsing.
The fixture repo carries:
  - `orders` -- a table BOTH a real migration defines AND a client-API
    `.from('orders')` call (src/orders.js) AND a realtime subscription
    (src/realtime.js) touch -- the two-instrument case.
  - `notifications` -- a table NO migration in this repo defines at all,
    reached ONLY through a realtime subscription (the bound-variable
    `.channel().on(...)` style) -- the dashboard-only case: a node can be
    an artifact that exists outside the code.

The mount tests' `_resolve_mount_target`/`_resolved_mounts*` are pure
functions over an already-loaded model plus a hand-built DialectReport --
hand-building a DialectReport/DialectFacts/Mount is the SAME established pattern
test_map_dialects.py and test_map_family_board.py already use (dialects
objects are plain value objects, not something load.py parses); the model
underneath is real (loaded via load.load_run), following
test_map_family_board.py's own "synthetic units layered onto a real model"
precedent so the mount resolver's own use of model.includes/model.units is
exercised against a genuinely loaded model, never a hand-rolled one.
"""
import re
import shutil
import sys
from pathlib import Path

import pytest

from ambit_map import load, model
from ambit_map import orchestrate as orch
from ambit_map import registry as reg
from ambit_map.dialects import contract as dcontract

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parents[1]
W3_SUPABASE_REPO = ROOT / "tests" / "fixtures" / "w3_supabase_repo"
FIXED_NOW = "2026-01-01T00:00:00Z"


# ===========================================================================
# real-engine session fixture
# ===========================================================================


@pytest.fixture(scope="session")
def _w3_supabase_engine(tmp_path_factory):
    base = tmp_path_factory.mktemp("w3_supabase")
    copy = base / "repo"
    shutil.copytree(W3_SUPABASE_REPO, copy)
    out = base / "out"
    p = orch.plan(str(copy), out=str(out))
    result = orch.run_scan(p)
    return p, result


@pytest.fixture(scope="session")
def w3_plan(_w3_supabase_engine):
    return _w3_supabase_engine[0]


@pytest.fixture(scope="session")
def w3_result(_w3_supabase_engine):
    return _w3_supabase_engine[1]


@pytest.fixture(scope="session")
def w3_model(w3_result):
    m = load.load_run(w3_result.run_dir)
    assert isinstance(m, model.MapModel), m
    return m


@pytest.fixture(scope="session")
def w3_dialects(w3_plan, w3_result, w3_model):
    return orch.run_dialects(w3_plan, w3_result, w3_model)


# ===========================================================================
# ground truth the fixture repo carries (asserted once, so every
# other test below can rely on it without re-deriving it)
# ===========================================================================


# ===========================================================================
# the unified table set (engine UNION pack)
# ===========================================================================


# ===========================================================================
# resolve_seed: a dashboard-only table resolves ONLY with dialects
# ===========================================================================


# ===========================================================================
# merge_edges: the promoted table plane, both directions, both
# instruments (engine SQL never blurs with the client-API row)
# ===========================================================================


# ===========================================================================
# degree_map / default_seed rank the dashboard-only table too
# ===========================================================================


# ===========================================================================
# the table PAGE: a dashboard-only table gets a real door
# ===========================================================================


# ===========================================================================
# the tbl-client-api section's OWN CAPPED-LIST
# convention (widen link + reachable uncap key + lead-noun/cut-noun
# agreement), on a table with more refs than SUPABASE_ROWS_CAP.
# ===========================================================================


def _table_refs_report(refs, pack="supabase_pack", version="2"):
    facts = dcontract.DialectFacts(pack=pack, version=version, table_refs=tuple(refs))
    return dcontract.DialectReport(
        packs=(dcontract.PackRun(name=pack, version=version, detected=True),),
        facts=(facts,))


def _thirty_ref_table_fixture():
    refs = [dcontract.TableRef(table="widgets", op="read", uid="u{0}.js".format(i),
                                line=1, api="supabase.from") for i in range(30)]
    dialects = _table_refs_report(refs)
    base = model.MapModel(
        run_dir="", units={}, tables={}, includes={}, included_by={}, references={},
        referenced_by={}, calls={}, called_by={},
        coverage=model.CoverageReport(), derived_grouping=False,
        edges_damaged=False, edges_reason=None, phantom_edges=(), id_collisions=())
    units = [model.Unit(id="u{0}.js".format(i), uid="u{0}.js".format(i), lang="js")
             for i in range(30)]
    m2 = _model_with_synthetic_units(base, units, {})
    return m2, dialects


# ===========================================================================
# render rule: served pages never dangle a link to the table door
# ===========================================================================


# ===========================================================================
# rpc/bucket stay DATA-PLANE only: never a canvas node, never a
# painted registry row (structural guard, static over the source -- fast,
# and catches a future accidental wiring immediately).
# ===========================================================================


def test_no_registry_edge_kind_names_rpc_or_bucket():
    for key in reg.EDGE_KINDS:
        assert "rpc" not in key
        assert "bucket" not in key


# ===========================================================================
# the route/mount registry row + golden sentence
# ===========================================================================


def test_route_mount_is_the_nineteenth_registry_row():
    # route/mount's rank is 19; its KEY is what is stable, never its rank
    # NUMBER, since a kind added inside an earlier family shifts every
    # later rank (route_sentence's own note: only key strings are stable,
    # never positions).
    e = reg.EDGE_KINDS["route/mount"]
    assert e["rank"] == 19
    assert e["plane"] == "route"
    assert re.match(r"^#[0-9a-f]{6}$", e["color"])
    assert isinstance(e["weight"], float) and e["weight"] > 0


def test_sentence_route_mount_is_byte_exact():
    assert reg.sentence("route/mount", A="app.py", B="routers/users.py", prefix="/users") == (
        "app.py mounts the router declared in routers/users.py under the "
        "prefix /users — a runtime app.use()/include_router()/"
        "register_blueprint() call, not a static include.")


# ===========================================================================
# _resolve_mount_target: never-guess resolution over model.includes +
# model.units[*].symbols, layered onto a REAL loaded model (the w3_supabase
# fixture's own units -- language-agnostic for this pure function, so
# reusing it avoids a second real-engine session fixture).
# ===========================================================================


def _model_with_synthetic_units(base, extra_units, extra_includes):
    """base MapModel + extra synthetic Units + extra include edges (src ->
    [dst,...]) -- mirrors test_map_family_board.py's own
    "synthetic units layered onto a real model" pattern."""
    units = dict(base.units)
    for u in extra_units:
        units[u.uid] = u
    includes = dict(base.includes)
    for src, dsts in extra_includes.items():
        includes[src] = tuple(
            model.IncludeEdge(src=src, dst=dst, kind="import", line=1) for dst in dsts)
    for uid in units:
        includes.setdefault(uid, ())
    return model.MapModel(
        run_dir=base.run_dir, units=units, tables=base.tables,
        includes=includes, included_by={u: () for u in units},
        references={u: () for u in units}, referenced_by={u: () for u in units},
        calls={u: () for u in units}, called_by={u: () for u in units},
        coverage=base.coverage, derived_grouping=base.derived_grouping,
        edges_damaged=base.edges_damaged, edges_reason=base.edges_reason,
        phantom_edges=(), id_collisions=())


# ===========================================================================
# A symbol-table-only resolver draws NOTHING on realistic
# input -- a plain module-level `router = APIRouter()` is never a
# function/class the engine's own symbol table names. _resolve_mount_target
# also resolves via a pack's own router_decls fact (a literal
# constructor-call read, never a guess).
# ===========================================================================


# ===========================================================================
# _resolved_mounts*: self-mounts and unresolved mounts contribute
# NOTHING (no self-edges, never guessed); a genuinely cross-unit
# resolvable mount folds into merge_edges as a "route" lane edge.
# ===========================================================================


def _mount_report(mounts, pack="fastapi_pack", version="2"):
    facts = dcontract.DialectFacts(pack=pack, version=version, mounts=tuple(mounts))
    return dcontract.DialectReport(
        packs=(dcontract.PackRun(name=pack, version=version, detected=True),),
        facts=(facts,))


# ===========================================================================
# ALIAS -> IDENTITY: module_spec/declared_name resolve by EXACT
# IDENTITY, never name-coincidence against router_name (the local alias).
# ===========================================================================


def _bare_model(units, includes):
    base = model.MapModel(
        run_dir="", units={}, tables={}, includes={}, included_by={}, references={},
        referenced_by={}, calls={}, called_by={},
        coverage=model.CoverageReport(), derived_grouping=False,
        edges_damaged=False, edges_reason=None, phantom_edges=(), id_collisions=())
    return _model_with_synthetic_units(base, units, includes)


# ===========================================================================
# ROOT MOUNTS: no prefix keyword at all is a REAL mount at the
# application root, never dropped, never a blank.
# ===========================================================================


def test_sentence_mount_root_is_byte_exact():
    assert reg.mount_root_sentence("app.py", "routers/users.py") == (
        "app.py mounts the router declared in routers/users.py with no prefix given at "
        "the mount call — "
        "a runtime app.use()/include_router()/register_blueprint() call, not a static "
        "include.")


# ===========================================================================
# the disclosure that RENDERS: a mounting unit's own connections
# page shows its resolved mounts as edges AND its unresolved ones as the
# honest note, on a surface every mounting unit actually has -- never
# gated behind a route board that unit may never appear on.
# ===========================================================================


# ===========================================================================
# Lane colour: the route lane shares the
# structural include hue and separates on the MARKER axis -- an outline
# arrowhead -- because a hue of its own that close to include's #0f766e
# would differ in the blue channel only, invisible on thin strokes and to
# a colour-blind reader. The dash-not-a-fifth-colour doctrine, applied to
# markers.
# ===========================================================================

def test_route_lane_shares_the_include_hue_and_is_the_only_hollow_lane():
    lanes = {l["key"]: l for l in reg.GRAPH_LANES}
    assert lanes["route"]["color"] == lanes["include"]["color"]
    assert lanes["route"].get("hollow") is True
    for key in ("include", "call", "reference", "table"):
        assert not lanes[key].get("hollow")

