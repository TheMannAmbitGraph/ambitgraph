"""Map-side tests: registry
rows for the engine's "reexport"/"dynamic-import" include kinds and the
data-plane-only "member_resolved" top-level array (emitted as data, never
painted on the canvas).

No subprocess, no real engine scan -- every
model here is hand-built (the same posture test_map_registry.py already
takes toward reg internals), so this file stays fast and targeted.

Imports: registry, model, load, unitpage, graph -- same package tests
already import cross-module throughout tests/test_map_*.py.
"""
import json
import re

from ambit_map import registry as reg
from ambit_map import model
from ambit_map import load


# ---------------------------------------------------------------------------
# registry rows
# ---------------------------------------------------------------------------

def test_new_include_kinds_are_present_and_kind_count_is_twentyfour():
    # 24 kinds: the 14 base kinds, the three include kinds this file tests
    # (include/reexport, include/dynamic-import, include/member-resolved),
    # route/mount, five additive rows (net/fetch-route,
    # ui/component-use[-matched], event/emit, event/listen) and
    # include/import.java -- 14 + 3 + 1 + 5 + 1.
    assert len(reg.EDGE_KINDS) == 24
    assert "include/reexport" in reg.EDGE_KINDS
    assert "include/dynamic-import" in reg.EDGE_KINDS
    assert "include/member-resolved" in reg.EDGE_KINDS
    assert "route/mount" in reg.EDGE_KINDS
    assert "net/fetch-route" in reg.EDGE_KINDS
    assert "include/import.java" in reg.EDGE_KINDS


def test_registry_ranks_are_one_through_twentyfour_and_unique():
    ranks = sorted(e["rank"] for e in reg.EDGE_KINDS.values())
    assert ranks == list(range(1, 25))


def test_new_rows_carry_the_full_required_field_set():
    required = {"key", "plane", "color", "rank", "weight", "outbound_template",
                "inbound_template", "epistemic", "measured"}
    for key in ("include/reexport", "include/dynamic-import", "include/member-resolved"):
        e = reg.EDGE_KINDS[key]
        assert required <= set(e.keys()), key
        assert e["measured"] is True
        assert e["inbound_template"] == e["outbound_template"]


def test_include_reexport_and_dynamic_import_paint_the_existing_include_colour():
    # NO new lane, NO new colour -- the include
    # lane's existing colour constant, the SAME hex include/static uses.
    include_color = reg.EDGE_KINDS["include/static"]["color"]
    assert reg.EDGE_KINDS["include/reexport"]["color"] == include_color
    assert reg.EDGE_KINDS["include/dynamic-import"]["color"] == include_color
    assert reg.EDGE_KINDS["include/reexport"]["plane"] == "include"
    assert reg.EDGE_KINDS["include/dynamic-import"]["plane"] == "include"


def test_include_reexport_weight_sits_between_require_and_the_old_dynamic_row():
    w = reg.EDGE_KINDS["include/reexport"]["weight"]
    assert reg.EDGE_KINDS["include/dynamic"]["weight"] < w < reg.EDGE_KINDS["include/require"]["weight"]


def test_include_member_resolved_is_never_a_paintable_graph_lane():
    # The quarantine precedent: present in EDGE_KINDS (data), but its plane
    # never matches any GRAPH_LANES key, so nothing paints it.
    lane_keys = {l["key"] for l in reg.GRAPH_LANES}
    assert reg.EDGE_KINDS["include/member-resolved"]["plane"] not in lane_keys


def test_sentence_include_reexport_says_reexports_not_imports():
    out = reg.sentence("include/reexport", A="app/index.ts", B="app/types.ts")
    assert "re-export" in out
    assert out.startswith("app/index.ts")


def test_sentence_include_reexport_is_byte_exact():
    # The registry
    # golden test's own "tested" set claims this key is byte-exact
    # covered here -- it must actually be.
    assert reg.sentence("include/reexport", A="a", B="b") == (
        "a re-exports b — a JavaScript/TypeScript re-export declaration "
        "resolved to a file this scan read.")


def test_sentence_include_dynamic_import_never_claims_a_non_literal_path():
    # Reusing "include/dynamic"'s own sentence ("the path itself was not
    # literal") for a dynamic import() call whose specifier IS a literal
    # string would be a FALSE claim, so this kind carries a sentence of its
    # own.
    out = reg.sentence("include/dynamic-import", A="app/a.ts", B="app/b.ts")
    assert "not literal" not in out
    assert "import(" in out


def test_sentence_include_dynamic_import_is_byte_exact():
    # Companion to
    # test_sentence_include_reexport_is_byte_exact above.
    assert reg.sentence("include/dynamic-import", A="a", B="b") == (
        "a imports b via a dynamic import() — a literal specifier, "
        "resolved to a file this scan read, loaded lazily rather than "
        "at module load time.")


def test_sentence_include_member_resolved_names_its_via_chain_qualifier():
    # The sentence names its via-chain qualifier ("directly" at zero
    # hops): the edge carries its via-chain in the sentence.
    out = reg.sentence("include/member-resolved", A="app/consumer.ts",
                       name="Foo", through="app/types/index.ts",
                       target="app/types/assistants.ts", via="directly")
    assert out == ("app/consumer.ts imports Foo from app/types/index.ts, "
                   "which declares — directly — that it originates in "
                   "app/types/assistants.ts.")


def test_sentence_include_member_resolved_names_a_multi_hop_via_chain():
    # a two-hop chain: barrel.ts declares Foo
    # comes from mid.ts, mid.ts declares it comes from def.ts -- the
    # sentence must name mid.ts, never attribute the declaration to
    # barrel.ts alone.
    out = reg.sentence("include/member-resolved", A="caller.ts", name="Foo",
                       through="barrel.ts", target="def.ts",
                       via="through mid.ts")
    assert out == ("caller.ts imports Foo from barrel.ts, which declares "
                   "— through mid.ts — that it originates in def.ts.")
    assert "mid.ts" in out


def test_sentence_include_member_resolved_escapes_every_slot():
    out = reg.sentence("include/member-resolved", A="<a>", name="<b>",
                       through="<c>", target="<d>", via="<e>")
    for bad in ("<a>", "<b>", "<c>", "<d>", "<e>"):
        assert bad not in out


def test_kind_key_maps_reexport_and_dynamic_import_into_the_include_plane():
    assert reg.kind_key("include", "reexport", "ts") == "include/reexport"
    assert reg.kind_key("include", "dynamic-import", "ts") == "include/dynamic-import"
    # unaffected: the ambiguous-path dynamic kind keeps its own row.
    assert reg.kind_key("include", "dynamic", "ts") == "include/dynamic"


# ---------------------------------------------------------------------------
# load.py: member_resolved array, fail-closed on absence/malformation
# ---------------------------------------------------------------------------

_UIDS = ("a.ts", "b.ts", "c.ts")


def _write_run(tmp_path, edges_extra=None, name="run"):
    run_dir = tmp_path / name
    (run_dir / "results").mkdir(parents=True)
    symbols = {"files": [{"uid": u, "lang": "ts"} for u in _UIDS]}
    edges = {"includes": [], "references": [], "calls": [], "tables": [],
             "inbound": {u: 0 for u in _UIDS}, "table_index": {}}
    if edges_extra:
        edges.update(edges_extra)
    (run_dir / "results" / "symbols.json").write_text(json.dumps(symbols), encoding="utf-8")
    (run_dir / "results" / "edges.json").write_text(json.dumps(edges), encoding="utf-8")
    return run_dir


def test_an_old_artifact_with_no_member_resolved_key_loads_exactly_as_before(tmp_path):
    run_dir = _write_run(tmp_path)
    m = load.load_run(run_dir)
    assert isinstance(m, model.MapModel)
    assert m.edges_damaged is False
    assert m.member_resolved == {u: () for u in _UIDS}


def test_member_resolved_rows_load_keyed_by_src_and_never_touch_includes_or_inbound(tmp_path):
    row = {"src_file": "a.ts", "name": "Foo", "through": "b.ts", "target_file": "c.ts",
           "via": [], "line": 5, "resolved": True}
    run_dir = _write_run(tmp_path, {"member_resolved": [row]})
    m = load.load_run(run_dir)
    assert m.edges_damaged is False
    edges = m.member_resolved["a.ts"]
    assert len(edges) == 1
    e = edges[0]
    assert (e.src, e.name, e.through, e.target, e.via, e.line) == (
        "a.ts", "Foo", "b.ts", "c.ts", (), 5)
    # ADD-not-REDIRECT: a member_resolved row is data-plane only -- it must
    # never fold into includes, and must never move inbound (declared 0
    # for c.ts above, and the row's target must not bump it).
    assert m.includes["a.ts"] == ()
    assert m.units["c.ts"].inbound == 0


def test_type_space_true_loads_and_defaults_false_when_absent_or_malformed(tmp_path):
    # type_space is FAIL-CLOSED -- only a literal JSON `true` counts; an
    # absent key (an artifact written without the field), a non-bool value,
    # or an explicit `false` all load as False, never raise.
    rows = [
        {"src_file": "a.ts", "name": "typeSpaceTrue", "through": "b.ts",
         "target_file": "c.ts", "line": 1, "type_space": True},
        {"src_file": "a.ts", "name": "typeSpaceAbsent", "through": "b.ts",
         "target_file": "c.ts", "line": 2},
        {"src_file": "a.ts", "name": "typeSpaceMalformed", "through": "b.ts",
         "target_file": "c.ts", "line": 3, "type_space": "yes"},
        {"src_file": "a.ts", "name": "typeSpaceFalse", "through": "b.ts",
         "target_file": "c.ts", "line": 4, "type_space": False},
    ]
    run_dir = _write_run(tmp_path, {"member_resolved": rows})
    m = load.load_run(run_dir)
    assert m.edges_damaged is False
    by_name = {e.name: e.type_space for e in m.member_resolved["a.ts"]}
    assert by_name == {"typeSpaceTrue": True, "typeSpaceAbsent": False,
                       "typeSpaceMalformed": False, "typeSpaceFalse": False}


def test_a_malformed_member_resolved_row_is_skipped_never_raises(tmp_path):
    rows = [
        "not-a-dict",
        {"src_file": 5, "name": "x", "through": "b.ts", "target_file": "c.ts", "line": 1},
        {"src_file": "a.ts", "name": "x", "through": "b.ts", "target_file": "c.ts", "line": 1},
        {"src_file": "no-such-unit", "name": "x", "through": "b.ts", "target_file": "c.ts", "line": 1},
    ]
    run_dir = _write_run(tmp_path, {"member_resolved": rows})
    m = load.load_run(run_dir)
    assert m.edges_damaged is False
    assert len(m.member_resolved["a.ts"]) == 1
    assert "no-such-unit" not in m.member_resolved


def test_a_member_resolved_row_with_an_unknown_through_or_target_is_quarantined(tmp_path):
    # Every plane routes an edge with an unknown endpoint to phantom_edges,
    # and this one checks `through` and `target_file` as well as
    # `src_file`: a stale/hand-made artifact's `through`/`target_file`
    # pointing at a uid this scan never read is quarantined, never drawn
    # as a dead link on the unit page.
    rows = [
        {"src_file": "a.ts", "name": "x", "through": "no-such-through",
         "target_file": "c.ts", "line": 1},
        {"src_file": "a.ts", "name": "y", "through": "b.ts",
         "target_file": "no-such-target", "line": 2},
        {"src_file": "a.ts", "name": "z", "through": "b.ts",
         "target_file": "c.ts", "line": 3},
    ]
    run_dir = _write_run(tmp_path, {"member_resolved": rows})
    m = load.load_run(run_dir)
    assert m.edges_damaged is False
    names = {e.name for e in m.member_resolved["a.ts"]}
    assert names == {"z"}          # the two bad-endpoint rows never land
    planes = {p.plane for p in m.phantom_edges}
    assert "member_resolved" in planes


def test_member_resolved_present_but_not_a_list_is_treated_as_absent(tmp_path):
    run_dir = _write_run(tmp_path, {"member_resolved": {"oops": "not-a-list"}})
    m = load.load_run(run_dir)
    assert m.edges_damaged is False
    assert m.member_resolved == {u: () for u in _UIDS}


# ---------------------------------------------------------------------------
# unitpage.py: the member-resolved prose renders in the connections
# block, following the file's existing object/note patterns.
# ---------------------------------------------------------------------------

def _mk_model(member_resolved_rows=(), includes_rows=()):
    units = {u: model.Unit(id=u, uid=u, lang="ts") for u in _UIDS}
    includes_acc = {u: [] for u in _UIDS}
    included_by_acc = {u: [] for u in _UIDS}
    for e in includes_rows:
        includes_acc[e.src].append(e)
        included_by_acc[e.dst].append(e)
    mr_acc = {u: [] for u in _UIDS}
    for e in member_resolved_rows:
        mr_acc.setdefault(e.src, []).append(e)
    empty = {u: () for u in _UIDS}
    return model.MapModel(
        run_dir="x", units=units, tables={},
        includes={u: tuple(v) for u, v in includes_acc.items()},
        included_by={u: tuple(v) for u, v in included_by_acc.items()},
        references=empty, referenced_by=empty, calls=empty, called_by=empty,
        coverage=model.CoverageReport(), derived_grouping=False,
        edges_damaged=False, edges_reason=None, phantom_edges=(), id_collisions=(),
        member_resolved={u: tuple(v) for u, v in mr_acc.items()},
    )


# ---------------------------------------------------------------------------
# the section header
# wording, the composition-once lead ("{n} traced origins · {m} type-only,
# erased at compile time", the {m} clause only when m > 0), and the
# per-row type-only tag (a type-space row carries one, a value-space row
# carries nothing).
# ---------------------------------------------------------------------------

def test_conn_member_resolved_header_is_byte_exact():
    assert reg.CONN_MEMBER_RESOLVED == (
        "TRACED THROUGH RE-EXPORTS — WHERE A NAME ORIGINATES")


# ---------------------------------------------------------------------------
# graph.py: reexport/dynamic-import paint the include lane;
# member_resolved NEVER reaches the canvas.
# ---------------------------------------------------------------------------

def _svg_of(html):
    m = re.search(r"<svg[\s\S]*?</svg>", html)
    return m.group(0) if m else ""

