"""ambit_map join-spine tests.

ONE file: tests/conftest.py is outside the ambit_map package,
so a cross-file session fixture would reach outside it. The session fixture
below runs the REAL engine once against tests/fixtures/map_repo/ and every
mutation test loads that real run's own artifacts and mutates them
minimally (never a hand-built artifact).

ambit_map itself (ambit_map/model.py, ambit_map/load.py) imports only
itself and the standard library -- this file may import the engine freely
to DRIVE it as a subprocess and to build mutation fixtures, since tests/ is
outside the wall (tests/test_import_boundaries.py enforces the wall on the
four packages only).
"""
import copy
import json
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
# The session fixture: run the real engine once.
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def _scan_result(tmp_path_factory):
    base = tmp_path_factory.mktemp("map_run")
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
def map_returncode(_scan_result):
    return _scan_result[1]


@pytest.fixture(scope="session")
def pristine(map_run):
    m = load.load_run(map_run)
    assert isinstance(m, model.MapModel), m
    return m


# ---------------------------------------------------------------------------
# Mutation helpers -- every synthetic case loads the REAL run's own
# artifacts and mutates a deep copy; never a hand-built artifact.
# ---------------------------------------------------------------------------

def _read(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def _write(p, obj):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=1), encoding="utf-8", newline="\n")


def _write_raw(p, text_or_bytes):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text_or_bytes, bytes):
        p.write_bytes(text_or_bytes)
    else:
        p.write_text(text_or_bytes, encoding="utf-8", newline="\n")


def _load_artifacts(map_run):
    symbols = _read(map_run / "results" / "symbols.json")
    edges = _read(map_run / "results" / "edges.json")
    inventory = _read(map_run / "inventory.json")
    return symbols, edges, inventory


def _clone(map_run, dest, *, symbols=None, edges=None, inventory=None,
           drop=(), raw_symbols=None, raw_edges=None, raw_inventory=None):
    """Copy the REAL run into dest/'run', then overwrite/omit the named
    artifacts. `drop` is an iterable of relpaths to omit entirely."""
    run = Path(dest) / "run"
    shutil.copytree(map_run, run)

    sym_path = run / "results" / "symbols.json"
    edg_path = run / "results" / "edges.json"
    inv_path = run / "inventory.json"

    if "results/symbols.json" in drop:
        sym_path.unlink()
    elif raw_symbols is not None:
        _write_raw(sym_path, raw_symbols)
    elif symbols is not None:
        _write(sym_path, symbols)

    if "results/edges.json" in drop:
        edg_path.unlink()
    elif raw_edges is not None:
        _write_raw(edg_path, raw_edges)
    elif edges is not None:
        _write(edg_path, edges)

    if "inventory.json" in drop:
        inv_path.unlink()
    elif raw_inventory is not None:
        _write_raw(inv_path, raw_inventory)
    elif inventory is not None:
        _write(inv_path, inventory)

    return run


def _reinbound(symbols, edges):
    """Recompute edges['inbound'] exactly as compute_inbound does, in
    place. Every mutation that touches an edge row must call this, or the
    conformance check (correctly) refuses the plane."""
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
# the fixture scan itself
# ---------------------------------------------------------------------------

def test_the_fixture_scan_really_ran_the_engine(map_run):
    symbols_path = map_run / "results" / "symbols.json"
    edges_path = map_run / "results" / "edges.json"
    assert symbols_path.exists()
    assert edges_path.exists()
    symbols = _read(symbols_path)
    edges = _read(edges_path)
    assert symbols["instrument"]["name"] == "ambitgraph.symbols"
    assert edges["instrument"]["name"] == "ambitgraph.edges"


def test_the_fixture_scan_exits_zero_or_three(map_returncode):
    assert map_returncode in (0, 3)


# ---------------------------------------------------------------------------
# load_run basics + node()
# ---------------------------------------------------------------------------

def test_load_run_returns_a_map_model_on_the_real_run(pristine):
    assert isinstance(pristine, model.MapModel)
    assert pristine.ok is True
    assert not isinstance(pristine, model.DamagedRun)


def test_the_real_run_has_nine_units_with_uid_ids(pristine):
    expected = ("app/__init__.py", "app/helpers.py", "app/main.py",
                "js/app.js", "js/util.js", "sql/001_init.sql",
                "web/page.jsp", "web/report.jsp", "web/shared.jsp")
    assert sorted(pristine.unit_ids) == sorted(expected)
    assert len(pristine.unit_ids) == 9
    for uid, u in pristine.units.items():
        assert u.id == u.uid == uid


def test_node_resolves_a_unit_by_bare_uid(pristine):
    u = pristine.node("app/main.py")
    assert isinstance(u, model.Unit)
    assert u.uid == "app/main.py"


def test_node_resolves_a_table_by_prefixed_id(pristine):
    t = pristine.node("t:widgets")
    assert isinstance(t, model.TableNode)
    assert t.name == "widgets"


def test_node_returns_none_for_an_unknown_id(pristine):
    assert pristine.node("nope.py") is None
    assert pristine.node("t:nope") is None


# ---------------------------------------------------------------------------
# adjacency
# ---------------------------------------------------------------------------

def test_resolved_python_import_lands_in_include_adjacency(pristine):
    edge = model.IncludeEdge("app/main.py", "app/helpers.py", "import", 2)
    assert pristine.includes["app/main.py"] == (edge,)
    assert edge in pristine.included_by["app/helpers.py"]


def test_resolved_jsp_static_include_lands_in_include_adjacency(pristine):
    edge = model.IncludeEdge("web/page.jsp", "web/shared.jsp", "static", 1)
    assert pristine.includes["web/page.jsp"] == (edge,)
    assert edge in pristine.included_by["web/shared.jsp"]


def test_resolved_js_require_lands_in_include_adjacency(pristine):
    edge = model.IncludeEdge("js/app.js", "js/util.js", "require", 2)
    assert pristine.includes["js/app.js"] == (edge,)


def test_resolved_script_reference_lands_in_reference_adjacency(pristine):
    edge = model.ReferenceEdge("web/page.jsp", "js/app.js", "script", 2)
    assert pristine.references["web/page.jsp"] == (edge,)
    assert edge in pristine.referenced_by["js/app.js"]


def test_the_call_edge_carries_n_sites_first_site_and_via_symbols(pristine):
    edge = model.CallEdge("web/page.jsp", "web/shared.jsp", 1, 8,
                            ("renderHeader",))
    assert pristine.calls["web/page.jsp"] == (edge,)
    assert edge in pristine.called_by["web/shared.jsp"]


def test_every_adjacency_dict_is_keyed_for_every_unit(pristine):
    for d in (pristine.includes, pristine.included_by, pristine.references,
              pristine.referenced_by, pristine.calls, pristine.called_by):
        assert set(d.keys()) == set(pristine.unit_ids)


# ---------------------------------------------------------------------------
# unresolved refs + phantom quarantine
# ---------------------------------------------------------------------------

def test_unresolved_python_import_becomes_an_unresolved_ref(pristine):
    assert pristine.units["app/main.py"].unresolved_refs == (
        model.UnresolvedRef("requests", "import", 3, "include"),)


def test_unresolved_script_reference_becomes_an_unresolved_ref(pristine):
    refs = pristine.units["web/page.jsp"].unresolved_refs
    assert model.UnresolvedRef("js/missing.js", "script", 3, "reference") in refs


def test_phantom_node_quarantine_unresolved_raw_string_is_never_a_node(pristine):
    for bad in ("requests", "js/missing.js"):
        assert bad not in pristine.unit_ids
        assert pristine.node(bad) is None
        for d in (pristine.includes, pristine.included_by, pristine.references,
                  pristine.referenced_by, pristine.calls, pristine.called_by):
            assert bad not in d
            for tup in d.values():
                for edge in tup:
                    endpoints = (
                        getattr(edge, "src", None), getattr(edge, "dst", None),
                        getattr(edge, "caller", None), getattr(edge, "callee", None))
                    assert bad not in endpoints


def test_unresolved_rows_never_enter_adjacency(pristine):
    assert len(pristine.includes["app/main.py"]) == 1
    assert len(pristine.references["web/page.jsp"]) == 1


# ---------------------------------------------------------------------------
# table plane
# ---------------------------------------------------------------------------

def test_the_table_node_comes_from_the_table_index(pristine):
    t = pristine.node("t:widgets")
    assert t.ddl_owners == ("sql/001_init.sql",)
    assert t.readers == 1
    assert t.writers == 1


def test_table_ops_attach_to_the_units_that_touch_the_table(pristine):
    page_ops = pristine.units["web/page.jsp"].table_ops
    assert model.TableOp("web/page.jsp", "widgets", "read", 5) in page_ops
    assert model.TableOp("web/page.jsp", "widgets", "write", 6) in page_ops
    sql_ops = pristine.units["sql/001_init.sql"].table_ops
    assert model.TableOp("sql/001_init.sql", "widgets", "ddl", 2) in sql_ops


def test_op_unknown_row_becomes_an_unknown_sql_site_not_a_table_op(pristine):
    u = pristine.units["web/report.jsp"]
    assert u.unknown_sql_sites == (3,)
    assert u.table_ops == ()


def test_reading_an_op_unknown_row_never_raises_keyerror(pristine):
    # the mere existence of `pristine` proves this: the op-unknown row has
    # no 'table' key at all and the real run still loaded without raising.
    assert pristine.ok is True


# ---------------------------------------------------------------------------
# symbol rows + optional unit fields
# ---------------------------------------------------------------------------

def test_the_symbol_rows_are_carried_verbatim(pristine):
    assert pristine.units["web/shared.jsp"].symbols == (
        model.SymbolRow("renderHeader", "method",
                          "public String renderHeader(String title)", 2, "",
                          "public", False),)


def test_a_unit_with_no_symbols_gets_an_empty_tuple(pristine):
    assert pristine.units["web/page.jsp"].symbols == ()


def test_optional_desc_key_absent_yields_empty_string(pristine):
    assert pristine.units["web/page.jsp"].desc == ""
    assert pristine.units["app/main.py"].desc != ""


def test_optional_prefix_key_present_only_where_the_engine_emitted_it(pristine):
    assert pristine.units["js/util.js"].prefix == "fmt"
    assert pristine.units["app/main.py"].prefix == ""


def test_null_family_and_null_route_load_as_none(pristine):
    for u in pristine.units.values():
        assert u.family is None
        assert u.route is None


def test_routedness_is_carried_as_an_opaque_string(pristine):
    for u in pristine.units.values():
        assert isinstance(u.routedness, str)
        assert u.routedness != ""


# ---------------------------------------------------------------------------
# inbound + conformance
# ---------------------------------------------------------------------------

def test_inbound_is_carried_onto_each_unit(pristine):
    # helpers.py is reached TWICE: once by the fixture's include-style
    # reference, and once by app/main.py's `app.helpers.shout(r)`
    # -- a call written through a module attribute. That second edge exists
    # because the Python attribute lane resolves module.attr() calls to the
    # file that defines the name; without that the site is untraceable and
    # this count would be 1.
    assert pristine.units["web/shared.jsp"].inbound == 2
    # two rows reach app/helpers.py: main.py's `import app.helpers` and its
    # module-attribute call `app.helpers.shout(r)`
    assert pristine.units["app/helpers.py"].inbound == 2
    assert pristine.units["app/main.py"].inbound == 0


def test_the_real_run_passes_the_inbound_conformance_check(pristine):
    assert pristine.edges_damaged is False
    assert pristine.edges_reason is None


def test_inbound_conformance_refuses_the_edge_plane_on_a_single_bumped_count(map_run, tmp_path):
    symbols, edges, _ = _load_artifacts(map_run)
    edges["inbound"]["web/shared.jsp"] += 1
    run = _clone(map_run, tmp_path, symbols=symbols, edges=edges)
    m = load.load_run(run)
    assert m.edges_damaged is True
    assert m.edges_reason.startswith("ValueError:")
    assert "web/shared.jsp" in m.edges_reason


def test_inbound_conformance_refusal_keeps_every_unit(map_run, tmp_path):
    symbols, edges, _ = _load_artifacts(map_run)
    edges["inbound"]["web/shared.jsp"] += 1
    run = _clone(map_run, tmp_path, symbols=symbols, edges=edges)
    m = load.load_run(run)
    assert len(m.unit_ids) == 9
    for uid in m.unit_ids:
        assert m.includes[uid] == ()
        assert m.included_by[uid] == ()
        assert m.references[uid] == ()
        assert m.referenced_by[uid] == ()
        assert m.calls[uid] == ()
        assert m.called_by[uid] == ()


def test_config_hash_disagreement_refuses_the_edge_plane(map_run, tmp_path):
    symbols, edges, _ = _load_artifacts(map_run)
    edges["config_hash"] = "sha1:000000000000"
    run = _clone(map_run, tmp_path, symbols=symbols, edges=edges)
    m = load.load_run(run)
    assert m.edges_damaged is True
    assert "config_hash" in m.edges_reason
    assert len(m.unit_ids) == 9


# ---------------------------------------------------------------------------
# self-edges, phantoms, table quarantine
# ---------------------------------------------------------------------------

def test_self_edge_goes_to_self_refs_and_never_to_adjacency(map_run, tmp_path):
    symbols, edges, _ = _load_artifacts(map_run)
    for row in edges["includes"]:
        if row["src_file"] == "web/page.jsp" and row["target_file"] == "web/shared.jsp":
            row["target_file"] = "web/page.jsp"
    _reinbound(symbols, edges)
    run = _clone(map_run, tmp_path, symbols=symbols, edges=edges)
    m = load.load_run(run)
    assert m.edges_damaged is False
    assert m.units["web/page.jsp"].self_refs == (model.SelfRef("static", 1, "include"),)
    assert m.includes["web/page.jsp"] == ()
    assert m.included_by["web/shared.jsp"] == ()


def test_resolved_edge_to_an_unknown_uid_is_quarantined_as_a_phantom(map_run, tmp_path):
    symbols, edges, _ = _load_artifacts(map_run)
    for row in edges["includes"]:
        if row["src_file"] == "web/page.jsp" and row["target_file"] == "web/shared.jsp":
            row["target_file"] = "app/ghost.py"
    _reinbound(symbols, edges)
    run = _clone(map_run, tmp_path, symbols=symbols, edges=edges)
    m = load.load_run(run)
    assert m.edges_damaged is False
    assert model.PhantomEdge("include", "web/page.jsp", "app/ghost.py", 1) in m.phantom_edges
    assert m.node("app/ghost.py") is None
    assert "app/ghost.py" not in m.unit_ids


def test_a_table_row_naming_an_unknown_unit_is_quarantined(map_run, tmp_path):
    symbols, edges, _ = _load_artifacts(map_run)
    for row in edges["tables"]:
        if row["unit"] == "web/report.jsp":
            row["unit"] = "app/ghost.py"
    run = _clone(map_run, tmp_path, symbols=symbols, edges=edges)
    m = load.load_run(run)
    assert m.edges_damaged is False
    assert any(p.plane == "table" and p.src == "app/ghost.py" for p in m.phantom_edges)
    assert m.units["web/report.jsp"].unknown_sql_sites == ()


def test_an_empty_table_index_drops_every_table_row_without_damaging_edges(map_run, tmp_path):
    symbols, edges, _ = _load_artifacts(map_run)
    edges["table_index"] = {}
    run = _clone(map_run, tmp_path, symbols=symbols, edges=edges)
    m = load.load_run(run)
    assert m.edges_damaged is False
    assert m.tables == {}
    assert m.node("t:widgets") is None
    table_phantoms = [p for p in m.phantom_edges if p.plane == "table" and p.dst == "widgets"]
    assert len(table_phantoms) == 3


# ---------------------------------------------------------------------------
# damaged symbols.json / edges.json
# ---------------------------------------------------------------------------

def test_missing_symbols_json_returns_a_damaged_run(map_run, tmp_path):
    run = _clone(map_run, tmp_path, drop=("results/symbols.json",))
    result = load.load_run(run)
    assert isinstance(result, model.DamagedRun)
    assert result.artifact == "results/symbols.json"
    assert result.reason.startswith("FileNotFoundError:")


def test_truncated_symbols_json_returns_a_damaged_run(map_run, tmp_path):
    text = (map_run / "results" / "symbols.json").read_text(encoding="utf-8")
    truncated = text[: int(len(text) * 0.4)]
    run = _clone(map_run, tmp_path, raw_symbols=truncated)
    result = load.load_run(run)
    assert isinstance(result, model.DamagedRun)
    assert result.reason.startswith("JSONDecodeError:")


def test_symbols_json_with_a_wrong_top_level_type_returns_a_damaged_run(map_run, tmp_path):
    run = _clone(map_run, tmp_path, raw_symbols="[]")
    result = load.load_run(run)
    assert isinstance(result, model.DamagedRun)
    assert result.reason.startswith("TypeError:")
    assert "top level" in result.reason


def test_symbols_json_without_a_files_list_returns_a_damaged_run(map_run, tmp_path):
    run = _clone(map_run, tmp_path, raw_symbols='{"v": 1}')
    result = load.load_run(run)
    assert isinstance(result, model.DamagedRun)
    assert result.reason.startswith("TypeError:")
    assert "files" in result.reason


def test_symbols_json_with_a_duplicate_uid_returns_a_damaged_run(map_run, tmp_path):
    symbols, _, _ = _load_artifacts(map_run)
    symbols["files"].append(dict(symbols["files"][0]))
    run = _clone(map_run, tmp_path, symbols=symbols)
    result = load.load_run(run)
    assert isinstance(result, model.DamagedRun)
    assert result.reason.startswith("ValueError:")
    assert "more than once" in result.reason


def test_a_damaged_run_reason_never_echoes_file_content(map_run, tmp_path):
    run = _clone(map_run, tmp_path, raw_symbols='{"secret": "hunter2-AKIA-TOKEN", }')
    result = load.load_run(run)
    assert isinstance(result, model.DamagedRun)
    assert "hunter2" not in result.reason
    assert "AKIA" not in result.reason
    assert "secret" not in result.reason


def test_missing_edges_json_keeps_the_units_and_empties_the_edges(map_run, tmp_path):
    run = _clone(map_run, tmp_path, drop=("results/edges.json",))
    m = load.load_run(run)
    assert isinstance(m, model.MapModel)
    assert m.edges_damaged is True
    assert m.edges_reason.startswith("FileNotFoundError:")
    assert len(m.unit_ids) == 9
    for uid in m.unit_ids:
        assert m.includes[uid] == ()
        assert m.included_by[uid] == ()
        assert m.references[uid] == ()
        assert m.referenced_by[uid] == ()
        assert m.calls[uid] == ()
        assert m.called_by[uid] == ()
    assert m.tables == {}
    for u in m.units.values():
        assert u.inbound == 0


def test_truncated_edges_json_keeps_the_units_and_empties_the_edges(map_run, tmp_path):
    text = (map_run / "results" / "edges.json").read_text(encoding="utf-8")
    truncated = text[: int(len(text) * 0.4)]
    run = _clone(map_run, tmp_path, raw_edges=truncated)
    m = load.load_run(run)
    assert isinstance(m, model.MapModel)
    assert m.edges_damaged is True
    assert m.edges_reason.startswith("JSONDecodeError:")
    assert len(m.unit_ids) == 9


def test_edges_json_with_a_wrong_top_level_type_keeps_the_units(map_run, tmp_path):
    run = _clone(map_run, tmp_path, raw_edges='"nope"')
    m = load.load_run(run)
    assert m.edges_damaged is True
    assert m.edges_reason.startswith("TypeError:")
    assert len(m.unit_ids) == 9


def test_edges_json_with_a_wrong_typed_plane_key_refuses_the_plane(map_run, tmp_path):
    symbols, edges, _ = _load_artifacts(map_run)
    edges["calls"] = {"not": "a list"}
    run = _clone(map_run, tmp_path, symbols=symbols, edges=edges)
    m = load.load_run(run)
    assert m.edges_damaged is True
    assert m.edges_reason.startswith("TypeError:")
    assert "calls" in m.edges_reason


# ---------------------------------------------------------------------------
# additive/unknown keys everywhere
# ---------------------------------------------------------------------------

def test_additive_unknown_keys_everywhere_are_tolerated(map_run, tmp_path, pristine):
    symbols, edges, inventory = _load_artifacts(map_run)

    symbols["speculative_future_key"] = "x"
    symbols["files"][0]["speculative_future_key"] = "x"
    for f in symbols["files"]:
        if f["symbols"]:
            f["symbols"][0]["speculative_future_key"] = "x"
            break
    symbols["coverage"]["speculative_future_key"] = "x"

    edges["speculative_future_key"] = "x"
    edges["includes"][0]["speculative_future_key"] = "x"
    edges["references"][0]["speculative_future_key"] = "x"
    edges["calls"][0]["speculative_future_key"] = "x"
    edges["tables"][0]["speculative_future_key"] = "x"
    edges["caps"]["speculative_future_key"] = "x"
    next(iter(edges["table_index"].values()))["speculative_future_key"] = "x"

    inventory["speculative_future_key"] = "x"
    inventory["coverage_bounds"]["bounds"][0]["speculative_future_key"] = "x"

    run = _clone(map_run, tmp_path, symbols=symbols, edges=edges, inventory=inventory)
    m = load.load_run(run)

    assert m.edges_damaged is False
    assert m.unit_ids == pristine.unit_ids
    assert m.units == pristine.units
    assert m.tables == pristine.tables
    assert m.includes == pristine.includes
    assert m.included_by == pristine.included_by
    assert m.references == pristine.references
    assert m.referenced_by == pristine.referenced_by
    assert m.calls == pristine.calls
    assert m.called_by == pristine.called_by
    assert m.phantom_edges == pristine.phantom_edges
    assert m.id_collisions == pristine.id_collisions


# ---------------------------------------------------------------------------
# determinism
# ---------------------------------------------------------------------------

def test_loading_the_same_run_twice_yields_equal_models(map_run):
    m1 = load.load_run(map_run)
    m2 = load.load_run(map_run)
    assert m1 == m2


def test_loading_the_same_run_twice_yields_equal_adjacency_ordering(map_run):
    m1 = load.load_run(map_run)
    m2 = load.load_run(map_run)
    for attr in ("includes", "references", "calls",
                 "included_by", "referenced_by", "called_by"):
        d1, d2 = getattr(m1, attr), getattr(m2, attr)
        assert set(d1.keys()) == set(d2.keys())
        for k in d1:
            assert d1[k] == d2[k]


# ---------------------------------------------------------------------------
# family fallback + grouping
# ---------------------------------------------------------------------------

def test_derived_grouping_is_true_on_the_real_run(pristine):
    assert pristine.derived_grouping is True
    groups = pristine.units_by_group()
    assert set(groups.keys()) == {"py:app", "js:js", "jsp:web", "sql:sql"}
    assert len(groups["py:app"]) == 3
    assert len(groups["js:js"]) == 2
    assert len(groups["jsp:web"]) == 3
    assert len(groups["sql:sql"]) == 1


def test_derived_grouping_is_false_when_every_family_is_declared(map_run, tmp_path):
    symbols, _, _ = _load_artifacts(map_run)
    for row in symbols["files"]:
        row["family"] = "core"
    run = _clone(map_run, tmp_path, symbols=symbols)
    m = load.load_run(run)
    assert m.derived_grouping is False
    assert {u.grouping_key for u in m.units.values()} == {"core"}
    assert all(u.grouping_derived is False for u in m.units.values())


def test_a_mixed_family_run_still_reports_derived_grouping(map_run, tmp_path):
    symbols, _, _ = _load_artifacts(map_run)
    for row in symbols["files"]:
        if row["uid"] == "app/main.py":
            row["family"] = "core"
    run = _clone(map_run, tmp_path, symbols=symbols)
    m = load.load_run(run)
    assert m.derived_grouping is True
    assert (m.units["app/main.py"].grouping_key,
            m.units["app/main.py"].grouping_derived) == ("core", False)
    assert (m.units["web/page.jsp"].grouping_key,
            m.units["web/page.jsp"].grouping_derived) == ("jsp:web", True)


def test_the_literal_string_unclassified_triggers_the_family_fallback(map_run, tmp_path):
    symbols, _, _ = _load_artifacts(map_run)
    symbols["files"][0]["family"] = "unclassified"
    uid = symbols["files"][0]["uid"]
    run = _clone(map_run, tmp_path, symbols=symbols)
    m = load.load_run(run)
    assert m.units[uid].grouping_derived is True


def test_a_whitespace_only_family_triggers_the_family_fallback(map_run, tmp_path):
    symbols, _, _ = _load_artifacts(map_run)
    symbols["files"][0]["family"] = "   "
    uid = symbols["files"][0]["uid"]
    run = _clone(map_run, tmp_path, symbols=symbols)
    m = load.load_run(run)
    assert m.units[uid].grouping_derived is True


def test_units_by_group_returns_units_sorted_by_uid(pristine):
    groups = pristine.units_by_group()
    assert list(groups.keys()) == sorted(groups.keys())
    for units in groups.values():
        ids = [u.uid for u in units]
        assert ids == sorted(ids)


# ---------------------------------------------------------------------------
# coverage verbatim
# ---------------------------------------------------------------------------

def test_coverage_carries_both_artifacts_blocks_verbatim(map_run, pristine):
    symbols, edges, _ = _load_artifacts(map_run)
    assert pristine.coverage.symbols_coverage == symbols["coverage"]
    assert pristine.coverage.edges_coverage == edges["coverage"]


def test_coverage_carries_caps_and_the_inversion_contract_verbatim(map_run, pristine):
    _, edges, _ = _load_artifacts(map_run)
    assert pristine.coverage.caps == edges["caps"]
    # member_resolved_per_unit/member_resolved_units_capped are two purely
    # additive keys -- edges.py's caps dict gains a cap for
    # member_resolved (see MEMBER_RESOLVED_PER_UNIT_CAP's own comment),
    # the same cap-states-its-remainder idiom calls_per_unit/units_capped
    # already carry. This fixture repo's own barrel depth never reaches
    # the cap, so units_capped stays 0.
    assert pristine.coverage.caps == {
        "calls_per_unit": 40, "units_capped": 0, "via_symbols_per_edge": 8,
        "member_resolved_per_unit": 40, "member_resolved_units_capped": 0}
    assert pristine.coverage.inversion_contract == edges["inversion_contract"]


def test_coverage_carries_generated_at_and_stale_after_hours_per_artifact(map_run, pristine):
    symbols, edges, _ = _load_artifacts(map_run)
    assert pristine.coverage.symbols_generated_at == symbols["generated_at"]
    assert pristine.coverage.edges_generated_at == edges["generated_at"]
    assert pristine.coverage.symbols_stale_after_hours == 48
    assert pristine.coverage.edges_stale_after_hours == 48


def test_coverage_carries_ambiguous_and_unvalidated_counts_and_samples(pristine):
    assert pristine.coverage.ambiguous_names == 0
    assert pristine.coverage.ambiguous_sample == ()
    assert pristine.coverage.unvalidated_names == 0


def test_coverage_carries_the_instruments_engines_and_config_hashes(pristine):
    assert pristine.coverage.symbols_instrument["name"] == "ambitgraph.symbols"
    assert pristine.coverage.edges_instrument["name"] == "ambitgraph.edges"
    assert pristine.coverage.symbols_config_hash != ""
    assert pristine.coverage.symbols_config_hash == pristine.coverage.edges_config_hash


def test_coverage_carries_the_artifact_totals_verbatim(pristine):
    assert pristine.coverage.symbols_totals["files"] == 9
    assert pristine.coverage.edges_totals == {
        # calls is 2 because the Python attribute lane resolves a call
        # written as module.attr() to the file that defines the name:
        # app/main.py's `app.helpers.shout(r)` draws an edge of its own
        # beside the fixture's other call row.
        "includes": 4, "references": 2, "calls": 2, "tables": 4,
        "unresolved_includes": 1, "tables_indexed": 1,
        # The artifact carries the member_resolved data-plane array; zero
        # on this fixture.
        "member_resolved": 0,
        # The artifact carries the three additive SITE FACTS arrays -- request_sites/
        # event_sites/component_use_sites -- all zero on this fixture:
        # its two .js files (js/app.js, js/util.js) contain a require()
        # and a couple of plain string-formatting functions, no fetch
        # call, event emit/listen, or JSX component-use pattern for these
        # extractors to find; see ambitgraph/edges.py's own
        # build_request_sites/build_event_sites/build_component_use_sites.
        "request_sites": 0, "event_sites": 0, "component_use_sites": 0,
        # A fourth additive SITE FACTS array, zero for the identical
        # reason the three above are -- see ambitgraph/edges.py's own
        # build_import_binding_targets.
        "import_binding_targets": 0,
        # Named delta: whether the include lane genuinely ran over at
        # least one unit (True iff a scanned unit's language is in
        # _INCLUDE_LANGS -- "jsp"/"py"/"js" -- or asset_roots is
        # non-empty, the reference lane's own gate). True here: this
        # fixture holds jsp, py and js files, and all three are in
        # _INCLUDE_LANGS. load.py passes this key through the totals
        # dict verbatim, the same way it does every other key above.
        "include_lane_ran": True}


# ---------------------------------------------------------------------------
# bounds three-state + inventory
# ---------------------------------------------------------------------------

def test_bounds_state_is_declared_on_the_real_run(pristine):
    assert pristine.coverage.bounds_state == "declared"
    assert pristine.coverage.bounds_reason is None
    assert pristine.coverage.bounds["total_excluded"] == 1
    assert pristine.coverage.bounds["honest_empty"] is False
    inc_ext = next(b for b in pristine.coverage.bounds["bounds"]
                   if b["bound"] == "include_ext")
    assert inc_ext["excluded_files"] == ["notes.txt"]


def test_bounds_state_is_predates_declaration_for_the_declared_false_shape(map_run, tmp_path):
    symbols, edges, inventory = _load_artifacts(map_run)
    note = ("coverage bounds were not recorded by this scan -- it predates "
            "declaration; exclusions unknown")
    inventory["coverage_bounds"] = {"declared": False, "note": note}
    run = _clone(map_run, tmp_path, inventory=inventory)
    m = load.load_run(run)
    assert m.coverage.bounds_state == "predates-declaration"
    assert m.coverage.bounds is None
    assert m.coverage.bounds_reason == note


def test_bounds_state_is_predates_declaration_when_the_key_is_absent(map_run, tmp_path):
    symbols, edges, inventory = _load_artifacts(map_run)
    del inventory["coverage_bounds"]
    run = _clone(map_run, tmp_path, inventory=inventory)
    m = load.load_run(run)
    assert m.coverage.bounds_state == "predates-declaration"
    assert m.coverage.bounds_reason is not None


def test_bounds_state_is_absent_when_inventory_json_is_missing(map_run, tmp_path):
    run = _clone(map_run, tmp_path, drop=("inventory.json",))
    m = load.load_run(run)
    assert m.coverage.bounds_state == "absent"
    assert m.coverage.bounds_reason.startswith("FileNotFoundError:")


def test_a_damaged_inventory_never_damages_units_or_edges(map_run, tmp_path, pristine):
    run = _clone(map_run, tmp_path, raw_inventory="{{{ not json")
    m = load.load_run(run)
    assert m.coverage.bounds_state == "absent"
    assert m.units == pristine.units
    assert m.includes == pristine.includes
    assert m.edges_damaged is False


def test_coverage_carries_the_inventory_skipped_census(pristine):
    assert pristine.coverage.inventory_skipped == {"extension": 1}


# ---------------------------------------------------------------------------
# string paths, never raises, isolation
# ---------------------------------------------------------------------------

def test_load_run_accepts_a_string_path(map_run, pristine):
    m2 = load.load_run(str(map_run))
    assert m2 == pristine


def test_load_run_never_raises_on_any_damaged_input(map_run, tmp_path):
    symbols, edges, inventory = _load_artifacts(map_run)

    variants = [
        dict(drop=("results/symbols.json",)),
        dict(raw_symbols="not json"),
        dict(raw_symbols="[]"),
        dict(raw_symbols='{"v":1}'),
        dict(drop=("results/edges.json",)),
        dict(raw_edges="not json"),
        dict(raw_edges='"nope"'),
        dict(drop=("inventory.json",)),
        dict(raw_inventory="not json"),
    ]

    dup_symbols = copy.deepcopy(symbols)
    dup_symbols["files"].append(dict(dup_symbols["files"][0]))
    variants.append(dict(symbols=dup_symbols))

    bad_calls = copy.deepcopy(edges)
    bad_calls["calls"] = {"nope": True}
    variants.append(dict(edges=bad_calls))

    bad_hash = copy.deepcopy(edges)
    bad_hash["config_hash"] = "sha1:000000000000"
    variants.append(dict(edges=bad_hash))

    bumped = copy.deepcopy(edges)
    bumped["inbound"]["web/shared.jsp"] += 1
    variants.append(dict(edges=bumped))

    for i, kwargs in enumerate(variants):
        run = _clone(map_run, tmp_path / f"v{i}", **kwargs)
        result = load.load_run(run)
        assert isinstance(result, (model.DamagedRun, model.MapModel))


def test_ambit_map_imports_no_engine_code():
    snippet = (
        "import sys\n"
        "attempts = []\n"
        "class Refuser:\n"
        "    def find_spec(self, fullname, path=None, target=None):\n"
        "        if fullname == 'ambitgraph' or fullname.startswith('ambitgraph.'):\n"
        "            attempts.append(fullname)\n"
        "            raise ImportError('refused by the ambit_map isolation proof')\n"
        "        return None\n"
        "sys.meta_path.insert(0, Refuser())\n"
        "import ambit_map.load as load\n"
        "import ambit_map.model as model\n"
        "assert attempts == [], attempts\n"
        "assert 'ambitgraph' not in sys.modules\n"
        "print('MAP-ALONE-OK')\n")
    result = subprocess.run(
        [sys.executable, "-c", snippet],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=120)
    combined = result.stdout + result.stderr
    assert result.returncode == 0, combined
    assert "MAP-ALONE-OK" in result.stdout, combined
