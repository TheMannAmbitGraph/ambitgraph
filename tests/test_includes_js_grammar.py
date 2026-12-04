"""JavaScript and TypeScript import grammar at the edges.py layer.

jscalls.py's own grammar unit tests live in tests/test_edges_jscalls.py;
this file covers the edges.py aggregation layer: the includes-lane rows for
re-exports, literal dynamic imports and side-effect imports, the
byte-stability characterization guard proving the require/import rows the
regex loop builds are unchanged by js_facts, the facts-sharing proof (the
facts pass is computed once and shared, which changes WHEN it runs, never
WHAT it computes), and the member_resolved trace -- a named import through
a re-export barrel landing on the module that defines the name
(single-hop, multi-hop, star-through, cycle refusal, ambiguity refusal, the
depth bound).

Every scan below goes through the REAL loader -- build_inventory +
symbols.build_symbols_artifact + edges.build_edges_artifact on a real
tmp_path repo -- never a hand-built facts dict or files list, the same
discipline test_includes_js_resolver.py's own scans use (a hand-built
fixture never exercises production's reader)."""
import re
from pathlib import Path

import pytest

from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory
from ambitgraph import edges, jscalls, symbols


def _write(root: Path, files: dict) -> None:
    for relpath, content in files.items():
        p = root / relpath
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8", newline="\n")


def _scan(tmp_path, files: dict, cfg=None):
    root = tmp_path / "repo"
    root.mkdir()
    _write(root, files)
    cfg = cfg or ScanConfig()
    inv = build_inventory(root, cfg)
    sym_artifact = symbols.build_symbols_artifact(root, inv["manifest"], cfg)
    return edges.build_edges_artifact(root, sym_artifact, cfg)


def _mr(art, src_file, name):
    return next((r for r in art["member_resolved"]
                if r["src_file"] == src_file and r["name"] == name), None)


# ===========================================================================
# Includes-lane rows for the re-export, dynamic-import and side-effect shapes.
# ===========================================================================

def test_g01_named_reexport_row_resolves_through_the_js_resolver(tmp_path):
    art = _scan(tmp_path, {
        "app/barrel.ts": 'export { g01Fn } from "./g01_target";\n',
        "app/g01_target.ts": "export function g01Fn() { return 1; }\n",
    })
    row = next(r for r in art["includes"] if r["kind"] == "reexport")
    assert row["src_file"] == "app/barrel.ts"
    assert row["target_file"] == "app/g01_target.ts"
    assert row["resolved"] is True
    assert row["names"] == (("g01Fn", "g01Fn"),)
    assert row["type_only"] is False


def test_g02_star_reexport_row_carries_the_star_marker(tmp_path):
    art = _scan(tmp_path, {
        "app/barrel.ts": 'export * from "./g02_target";\n',
        "app/g02_target.ts": "export function g02Fn() { return 1; }\n",
    })
    row = next(r for r in art["includes"] if r["kind"] == "reexport")
    assert row["names"] == "*"
    assert row["target_file"] == "app/g02_target.ts"


def test_g02b_export_star_as_ns_produces_a_reexport_row_never_silence(tmp_path):
    # `export * as ns from 'm'` is a real, common ES2020 re-export form; it
    # must produce a declared edge, never vanish. Deliberately NOT the "*"
    # marker -- a namespace re-export creates exactly one binding (`ns`),
    # never a direct per-name binding, so it must never enter the
    # member_resolved star-path trace (test_m03c below).
    art = _scan(tmp_path, {
        "app/barrel.ts": 'export * as g02bNs from "./g02b_target";\n',
        "app/g02b_target.ts": "export function g02bFn() { return 1; }\n",
    })
    row = next((r for r in art["includes"] if r["kind"] == "reexport"), None)
    assert row is not None
    assert row["target_file"] == "app/g02b_target.ts"
    assert row["names"] == "namespace"


def test_g03_unresolved_reexport_keeps_the_raw_specifier(tmp_path):
    art = _scan(tmp_path, {
        "app/barrel.ts": 'export { missingThing } from "external-package";\n',
    })
    row = next(r for r in art["includes"] if r["kind"] == "reexport")
    assert row["resolved"] is False
    assert row["target_file"] == "external-package"


def test_g04_dynamic_import_row_resolves_a_literal_specifier(tmp_path):
    art = _scan(tmp_path, {
        "app/loader.ts": 'const p = import("./g04_target");\n',
        "app/g04_target.ts": "export function g04Fn() { return 1; }\n",
    })
    row = next(r for r in art["includes"] if r["kind"] == "dynamic-import")
    assert row["target_file"] == "app/g04_target.ts"
    assert row["resolved"] is True


def test_g05_side_effect_import_row_uses_the_existing_import_kind(tmp_path):
    """A side-effect import is a grammar extension of the EXISTING "import"
    kind, never a kind of its own."""
    art = _scan(tmp_path, {
        "app/entry.ts": 'import "./g05_target";\n',
        "app/g05_target.ts": "export function g05Fn() { return 1; }\n",
    })
    rows = [r for r in art["includes"] if r["src_file"] == "app/entry.ts"]
    assert len(rows) == 1
    assert rows[0]["kind"] == "import"
    assert rows[0]["target_file"] == "app/g05_target.ts"
    assert rows[0]["resolved"] is True


# ===========================================================================
# The byte-stability characterization guard: the require/import rows
# built by the _JS_REQUIRE/_JS_IMPORT regex loop stay byte-identical
# whether or not js_facts is threaded in -- js_facts only ever ADDS rows of
# the re-export and side-effect shapes.
# ===========================================================================

def test_g06_existing_require_and_import_rows_stay_byte_identical_when_js_facts_added(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    _write(root, {"app/mixed.ts": (
        'import { g06Helper } from "./g06_helper";\n'
        'const req = require("./g06_required");\n'
        'export { g06Reexported } from "./g06_reexport_target";\n'
        'import "./g06_sideeffect";\n'
    )})
    known = {"app/mixed.ts", "app/g06_helper.ts", "app/g06_required.ts",
             "app/g06_reexport_target.ts"}
    raw = (root / "app/mixed.ts").read_text(encoding="utf-8")

    rows_without_facts = edges.extract_includes_for_file(
        "app/mixed.ts", ".ts", raw, ".", known)
    facts = jscalls.extract_js_file_facts(raw, ".ts", edges.MIN_CALL_NAME_LEN)
    rows_with_facts = edges.extract_includes_for_file(
        "app/mixed.ts", ".ts", raw, ".", known, js_facts=facts)

    # extract_includes_for_file itself does not sort (build_edges_artifact
    # sorts the accumulated list later) -- the require loop runs before
    # the import loop, so compare order-independently by line.
    assert sorted(rows_without_facts, key=lambda r: r["line"]) == [
        {"src_file": "app/mixed.ts", "target_file": "app/g06_helper.ts",
         "kind": "import", "line": 1, "resolved": True},
        {"src_file": "app/mixed.ts", "target_file": "app/g06_required.ts",
         "kind": "require", "line": 2, "resolved": True},
    ]
    # every row of the call without js_facts is present, byte-identical,
    # in the output of the call with it -- ADD-not-REDIRECT.
    for row in rows_without_facts:
        assert row in rows_with_facts
    new_rows = [r for r in rows_with_facts if r not in rows_without_facts]
    assert {r["kind"] for r in new_rows} == {"reexport", "import"}
    assert len(new_rows) == 2   # +1 reexport (line 3), +1 sideeffect-as-import (line 4)
    sideeffect_row = next(r for r in new_rows if r["line"] == 4)
    assert sideeffect_row["target_file"] == "./g06_sideeffect"
    assert sideeffect_row["resolved"] is False


def test_g07_the_new_keyword_is_optional_so_every_existing_caller_still_works(tmp_path):
    """js_facts is an optional keyword, as tsconfig_cfg is: a call site of
    extract_includes_for_file that passes no js_facts gets the require/
    import rows alone -- js_facts=None never raises and never emits a
    re-export, dynamic-import or side-effect row."""
    known = {"app/a.ts"}
    rows = edges.extract_includes_for_file(
        "app/a.ts", ".ts", 'export * from "./nope";\n', ".", known)
    assert rows == []   # no js_facts -- the re-export grammar emits nothing


# ===========================================================================
# The facts-sharing proof: computing the facts once and sharing them
# changes WHEN the facts pass runs, never WHAT it computes.
# ===========================================================================

def test_g08_hoisted_facts_produce_the_identical_call_graph(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    _write(root, {
        "app/caller.ts": (
            'import { g08Helper } from "./g08_target";\n'
            'function use() { g08Helper(); }\n'
        ),
        "app/g08_target.ts": "export function g08Helper() { return 1; }\n",
    })
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    sym_artifact = symbols.build_symbols_artifact(root, inv["manifest"], cfg)
    files = sym_artifact["files"]

    recomputed = edges.build_call_graph(root, files, 40)
    js_facts, js_unreadable = edges._collect_js_facts(files, root)
    hoisted = edges.build_call_graph(
        root, files, 40, js_facts=js_facts, js_unreadable_uids=js_unreadable)
    assert recomputed == hoisted


def test_g09_build_edges_artifact_computes_js_facts_exactly_once_per_file(tmp_path, monkeypatch):
    """build_edges_artifact must call extract_js_file_facts exactly ONCE per
    JS/TS file for the whole scan, never once for the includes lane and
    again for the calls lane: a second pass per file would add its whole
    cost to every scan."""
    root = tmp_path / "repo"
    root.mkdir()
    _write(root, {
        "app/a.ts": 'import { g09B } from "./b";\nfunction use() { g09B(); }\n',
        "app/b.ts": "export function g09B() { return 1; }\n",
    })
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    sym_artifact = symbols.build_symbols_artifact(root, inv["manifest"], cfg)

    seen = []
    real = jscalls.extract_js_file_facts

    def _counting(raw, ext, min_name_len, **kw):
        # **kw forwards comments_blanked -- edges.py's _collect_js_facts
        # always threads it once a cache exists (build_edges_artifact
        # builds its own default cache when the caller passes none), so
        # this stub must accept it too, unrelated to the count it pins
        seen.append(1)
        return real(raw, ext, min_name_len, **kw)

    monkeypatch.setattr(jscalls, "extract_js_file_facts", _counting)
    edges.build_edges_artifact(root, sym_artifact, cfg)
    assert len(seen) == 2   # exactly one pass each for app/a.ts, app/b.ts


# ===========================================================================
# member_resolved: a named import through a re-export lands on the module
# that defines the name. Its rows are a SEPARATE top-level array, never
# inside `includes`, so the include rows stay exactly what the source
# declares.
# ===========================================================================

def test_m01_single_hop_member_resolved_lands_on_the_defining_module(tmp_path):
    art = _scan(tmp_path, {
        "app/barrel.ts": 'export { mrSingleName } from "./mr_single_def";\n',
        "app/mr_single_def.ts": "export function mrSingleName() { return 1; }\n",
        "app/caller.ts": 'import { mrSingleName } from "./barrel";\n',
    })
    row = _mr(art, "app/caller.ts", "mrSingleName")
    assert row is not None
    assert row["through"] == "app/barrel.ts"
    assert row["target_file"] == "app/mr_single_def.ts"
    assert row["via"] == []
    assert row["resolved"] is True


def test_m02_multi_hop_member_resolved_traces_the_whole_chain(tmp_path):
    art = _scan(tmp_path, {
        "app/barrel.ts": 'export { mrMultiName } from "./mr_mid";\n',
        "app/mr_mid.ts": 'export { mrMultiName } from "./mr_def";\n',
        "app/mr_def.ts": "export function mrMultiName() { return 1; }\n",
        "app/caller.ts": 'import { mrMultiName } from "./barrel";\n',
    })
    row = _mr(art, "app/caller.ts", "mrMultiName")
    assert row is not None
    assert row["through"] == "app/barrel.ts"
    assert row["via"] == ["app/mr_mid.ts"]
    assert row["target_file"] == "app/mr_def.ts"


def test_m03_star_reexport_traces_through_to_the_definer(tmp_path):
    art = _scan(tmp_path, {
        "app/barrel.ts": 'export * from "./mr_star_def";\n',
        "app/mr_star_def.ts": "export function mrStarName() { return 1; }\n",
        "app/caller.ts": 'import { mrStarName } from "./barrel";\n',
    })
    row = _mr(art, "app/caller.ts", "mrStarName")
    assert row is not None
    assert row["through"] == "app/barrel.ts"
    assert row["target_file"] == "app/mr_star_def.ts"
    assert row["via"] == []


def test_m03b_star_reexport_never_traces_through_to_a_private_unexported_helper(tmp_path):
    # `export * from` only ever re-exports what the target module
    # GENUINELY exports -- a top-level symbol the target module merely
    # DEFINES, without ever exporting it, must never resolve: resolving it
    # would draw a false member-resolved edge straight to mr_star_def.ts
    # for a name nothing in the whole tree actually exports.
    art = _scan(tmp_path, {
        "app/barrel.ts": 'export * from "./mr_star_def";\n',
        "app/mr_star_def.ts": (
            "function mrStarPrivateHelper() { return 1; }\n"
            "export function mrStarRealExport() { return 2; }\n"),
        "app/caller.ts": 'import { mrStarPrivateHelper } from "./barrel";\n',
        "app/caller2.ts": 'import { mrStarRealExport } from "./barrel";\n',
    })
    assert _mr(art, "app/caller.ts", "mrStarPrivateHelper") is None
    row = _mr(art, "app/caller2.ts", "mrStarRealExport")
    assert row is not None
    assert row["target_file"] == "app/mr_star_def.ts"


def test_m03c_export_star_as_ns_never_enters_the_member_resolved_star_trace(tmp_path):
    # a namespace re-export (`export * as ns from`) creates ONE binding
    # (`ns`); it must never let the member_resolved trace treat the
    # target's individual exports as directly reachable via
    # `import { X } from barrel`.
    art = _scan(tmp_path, {
        "app/barrel.ts": 'export * as m03cNs from "./m03c_target";\n',
        "app/m03c_target.ts": "export function m03cFn() { return 1; }\n",
        "app/caller.ts": 'import { m03cFn } from "./barrel";\n',
    })
    assert _mr(art, "app/caller.ts", "m03cFn") is None


def test_m04_types_index_ts_shape_the_design_names_keep_plus_trace(tmp_path):
    """A types/index.ts barrel, minimal form: KEEP-plus-TRACE -- the
    barrel's own reexport include row is kept (never redirected away), AND
    the caller's member_resolved row lands on the real definer, never the
    barrel itself."""
    art = _scan(tmp_path, {
        "app/types/index.ts": 'export { mrBarrelType } from "./assistants";\n',
        "app/types/assistants.ts": "export function mrBarrelType() { return 1; }\n",
        "app/caller.ts": 'import { mrBarrelType } from "./types/index";\n',
    })
    row = _mr(art, "app/caller.ts", "mrBarrelType")
    assert row["target_file"] == "app/types/assistants.ts"
    assert row["through"] == "app/types/index.ts"
    reexport_row = next(r for r in art["includes"]
                        if r["kind"] == "reexport"
                        and r["src_file"] == "app/types/index.ts")
    assert reexport_row["target_file"] == "app/types/assistants.ts"


def test_m05_a_cycle_among_reexport_declarations_is_refused_never_guessed(tmp_path):
    art = _scan(tmp_path, {
        "app/a.ts": 'export { mrCycleName } from "./b";\n',
        "app/b.ts": 'export { mrCycleName } from "./a";\n',
        "app/caller.ts": 'import { mrCycleName } from "./a";\n',
    })
    assert _mr(art, "app/caller.ts", "mrCycleName") is None
    assert art["coverage"]["js_member_resolve_refused"] >= 1


def test_m06_a_name_reachable_through_two_distinct_definers_is_refused(tmp_path):
    art = _scan(tmp_path, {
        "app/barrel.ts": ('export * from "./src1";\n'
                         'export * from "./src2";\n'),
        "app/src1.ts": "export function mrAmbigName() { return 1; }\n",
        "app/src2.ts": "export function mrAmbigName() { return 2; }\n",
        "app/caller.ts": 'import { mrAmbigName } from "./barrel";\n',
    })
    assert _mr(art, "app/caller.ts", "mrAmbigName") is None
    assert art["coverage"]["js_member_resolve_refused"] >= 1


def test_m07_default_import_is_never_traced_member_resolved(tmp_path):
    """A default import's original export identifier is not knowable from
    a re-export declaration alone -- out of scope for member_resolved by
    design, the same route build_call_graph's own lazy
    _default_export_name lookup handles separately."""
    art = _scan(tmp_path, {
        "app/barrel.ts": "export default function mrDefaultFn() { return 1; }\n",
        "app/caller.ts": 'import mrDefaultFn from "./barrel";\n',
    })
    assert art["member_resolved"] == []


def test_m08_a_chain_deeper_than_the_bound_is_refused(tmp_path):
    hops = 10
    files = {}
    for i in range(hops):
        if i + 1 < hops:
            files[f"app/mr_depth_{i}.ts"] = (
                f'export {{ mrDepthName }} from "./mr_depth_{i + 1}";\n')
        else:
            files[f"app/mr_depth_{i}.ts"] = \
                "export function mrDepthName() { return 1; }\n"
    files["app/caller.ts"] = 'import { mrDepthName } from "./mr_depth_0";\n'
    art = _scan(tmp_path, files)
    assert _mr(art, "app/caller.ts", "mrDepthName") is None
    assert art["coverage"]["js_member_resolve_refused"] >= 1


def test_m09_a_chain_exactly_at_the_bound_still_resolves(tmp_path):
    """The bound is inclusive -- a real, honest chain right at the edge of
    MEMBER_RESOLVE_MAX_DEPTH must not be a false-positive refusal."""
    hops = edges.MEMBER_RESOLVE_MAX_DEPTH + 1
    files = {}
    for i in range(hops):
        if i + 1 < hops:
            files[f"app/mr_bound_{i}.ts"] = (
                f'export {{ mrBoundName }} from "./mr_bound_{i + 1}";\n')
        else:
            files[f"app/mr_bound_{i}.ts"] = \
                "export function mrBoundName() { return 1; }\n"
    files["app/caller.ts"] = 'import { mrBoundName } from "./mr_bound_0";\n'
    art = _scan(tmp_path, files)
    row = _mr(art, "app/caller.ts", "mrBoundName")
    assert row is not None
    assert row["target_file"] == f"app/mr_bound_{hops - 1}.ts"


def test_m10_require_destructure_binding_is_also_traced(tmp_path):
    art = _scan(tmp_path, {
        "app/barrel.ts": 'export { mrReqDestructName } from "./mr_reqdestruct_def";\n',
        "app/mr_reqdestruct_def.ts": "export function mrReqDestructName() { return 1; }\n",
        "app/caller.ts": 'const { mrReqDestructName } = require("./barrel");\n',
    })
    row = _mr(art, "app/caller.ts", "mrReqDestructName")
    assert row is not None
    assert row["target_file"] == "app/mr_reqdestruct_def.ts"


def test_m11_an_import_landing_directly_on_its_own_definer_gets_no_redundant_row(tmp_path):
    """Not a re-export case at all -- through == target -- so no
    member_resolved row: the normal `include` row already says this."""
    art = _scan(tmp_path, {
        "app/target.ts": "export function mrDirectName() { return 1; }\n",
        "app/caller.ts": 'import { mrDirectName } from "./target";\n',
    })
    assert _mr(art, "app/caller.ts", "mrDirectName") is None


def test_m12_member_resolved_is_capped_per_caller_with_a_stated_remainder(tmp_path):
    # Every multiplying plane declares a cap with a stated remainder
    # (calls_per_unit/units_capped, via_symbols_per_edge), and
    # member_resolved is one of them.
    cap = edges.MEMBER_RESOLVED_PER_UNIT_CAP
    files = {"app/def.ts": "export function mrCapName() { return 1; }\n"}
    import_lines = []
    for i in range(cap + 5):
        files[f"app/barrel{i}.ts"] = 'export { mrCapName } from "./def";\n'
        import_lines.append(
            f'import {{ mrCapName as mrCapName{i} }} from "./barrel{i}";\n')
    files["app/caller.ts"] = "".join(import_lines)
    art = _scan(tmp_path, files)
    rows_for_caller = [r for r in art["member_resolved"]
                       if r["src_file"] == "app/caller.ts"]
    assert len(rows_for_caller) == cap
    assert art["caps"]["member_resolved_per_unit"] == cap
    assert art["caps"]["member_resolved_units_capped"] == 1
    assert art["totals"]["member_resolved"] == len(art["member_resolved"])


# ===========================================================================
# compute_inbound and INVERSION_CONTRACT pinned byte for byte, and
# member_resolved kept out of the inbound count and the include totals.
# ===========================================================================

def test_p01_compute_inbound_signature_and_behaviour_are_unchanged():
    import inspect
    assert list(inspect.signature(edges.compute_inbound).parameters) == [
        "includes", "references", "calls", "known_uids"]
    inbound = edges.compute_inbound(
        includes=[{"target_file": "x", "resolved": True}],
        references=[], calls=[], known_uids={"x", "y"})
    assert inbound == {"x": 1, "y": 0}


def test_p02_inversion_contract_string_is_byte_unchanged():
    assert edges.INVERSION_CONTRACT == (
        "Inversion contract, v1. included_by[t] = [e.src_file for e in "
        "includes if e.target_file == t and e.resolved]. referenced_by[t] "
        "likewise over references. called_by[t] = [(e.caller_unit, "
        "e.n_sites) for e in calls if e.callee_unit == t], conventionally "
        "sorted by n_sites descending then caller. inbound[u] = "
        "len(included_by[u]) + len(called_by[u]) + len(referenced_by[u]), "
        "counting only resolved: true edges. A consumer that computes "
        "anything else is not computing this contract."
    )


def test_p03_member_resolved_never_inflates_inbound_or_includes_totals(tmp_path):
    art = _scan(tmp_path, {
        "app/barrel.ts": 'export { mrInboundName } from "./mr_inbound_def";\n',
        "app/mr_inbound_def.ts": "export function mrInboundName() { return 1; }\n",
        "app/caller.ts": 'import { mrInboundName } from "./barrel";\n',
    })
    assert len(art["member_resolved"]) >= 1
    assert all(r.get("kind") != "member-resolved" for r in art["includes"])
    assert art["totals"]["includes"] == len(art["includes"])   # unaffected shape


# ===========================================================================
# Totals and coverage disclosure.
# ===========================================================================

def test_t01_totals_carries_the_member_resolved_count(tmp_path):
    art = _scan(tmp_path, {
        "app/barrel.ts": 'export { mrTotalsName } from "./mr_totals_def";\n',
        "app/mr_totals_def.ts": "export function mrTotalsName() { return 1; }\n",
        "app/caller.ts": 'import { mrTotalsName } from "./barrel";\n',
    })
    assert art["totals"]["member_resolved"] == len(art["member_resolved"])
    assert art["totals"]["member_resolved"] >= 1


def test_t02_coverage_carries_the_new_refused_counts(tmp_path):
    art = _scan(tmp_path, {
        "app/entry.ts": (
            'const modulePathVar = "./whatever";\n'
            'const p = import(modulePathVar);\n'
        ),
    })
    assert art["coverage"]["js_dynamic_import_refused"] == 1
    assert art["coverage"]["js_member_resolve_refused"] == 0


def test_t03_blind_sentence_names_the_reexport_grammar_and_never_a_corpus_count():
    low = edges.JS_GRAMMAR_BLIND_SENTENCE.lower()
    assert "re-export" in low
    assert "dynamic import" in low
    assert "side-effect" in low
    assert "member_resolved" in edges.JS_GRAMMAR_BLIND_SENTENCE
    assert re.search(r"\d{1,3}(?:,\d{3})+", edges.JS_GRAMMAR_BLIND_SENTENCE) is None


def test_t04_scan_coverage_blind_includes_the_js_grammar_sentence(tmp_path):
    art = _scan(tmp_path, {"app/entry.ts": "export function t04Fn() { return 1; }\n"})
    assert edges.JS_GRAMMAR_BLIND_SENTENCE in art["coverage"]["blind"]


# ---------------------------------------------------------------------------
# The star trace's export-set includes TYPE-space exports: `export
# interface X` is exactly as declared as `export function X`, so a
# type-heavy barrel is visible to the member_resolved trace. Type-space
# exports enter the terminal set, and the row says which space it resolved
# in (type_space) so the page can speak precisely about it.
# ---------------------------------------------------------------------------

def test_m03d_star_reexport_traces_a_type_space_export_and_marks_it(tmp_path):
    art = _scan(tmp_path, {
        "app/barrel.ts": 'export * from "./m03d_types";\n',
        "app/m03d_types.ts": (
            "export interface M03dSettings { model: string }\n"),
        "app/caller.ts": 'import { M03dSettings } from "./barrel";\n',
    })
    row = _mr(art, "app/caller.ts", "M03dSettings")
    assert row is not None
    assert row["target_file"] == "app/m03d_types.ts"
    assert row["type_space"] is True


def test_m03e_type_alias_and_enum_reach_through_a_star_barrel(tmp_path):
    art = _scan(tmp_path, {
        "app/barrel.ts": 'export * from "./m03e_defs";\n',
        "app/m03e_defs.ts": (
            "export type M03eAlias = string;\n"
            "export enum M03eEnum { A, B }\n"
            "export const enum M03eConstEnum { X }\n"),
        "app/c1.ts": 'import { M03eAlias } from "./barrel";\n',
        "app/c2.ts": 'import { M03eEnum } from "./barrel";\n',
        "app/c3.ts": 'import { M03eConstEnum } from "./barrel";\n',
    })
    assert _mr(art, "app/c1.ts", "M03eAlias")["type_space"] is True
    # an enum is a real runtime VALUE (an object exists after erasure);
    # it belongs to the value set and is unmarked:
    assert _mr(art, "app/c2.ts", "M03eEnum")["type_space"] is False
    # a const enum is fully erased at compile time -- type-space:
    assert _mr(art, "app/c3.ts", "M03eConstEnum")["type_space"] is True


# ===========================================================================
# A multi-line import clause. _JS_IMPORT's own clause span `[^;\n"']*?`
# explicitly excludes `\n`, so a prettier-formatted multi-line clause
# import gets its include row from js_facts.import_statements, which
# ADDs an "import" row for each statement whose own `multiline` flag is
# set -- exactly the statements the single-line loop (and the sideeffect
# loop) above cannot have emitted. Without it a member_resolved row's own
# `through` could cite a declaration with no include edge from the same
# source at all.
# ===========================================================================

def test_wb01_multiline_named_clause_gets_exactly_one_new_include_row(tmp_path):
    art = _scan(tmp_path, {
        "app/caller.ts": (
            'import {\n'
            '  wb01Fn,\n'
            '} from "./wb01_target";\n'
        ),
        "app/wb01_target.ts": "export function wb01Fn() { return 1; }\n",
    })
    rows = [r for r in art["includes"] if r["src_file"] == "app/caller.ts"]
    assert len(rows) == 1
    assert rows[0] == {"src_file": "app/caller.ts", "target_file": "app/wb01_target.ts",
                       "kind": "import", "line": 1, "resolved": True}


def test_wb02_multiline_mixed_default_and_named_clause_gets_one_row(tmp_path):
    art = _scan(tmp_path, {
        "app/caller.ts": (
            'import wb02Default, {\n'
            '  wb02Named,\n'
            '} from "./wb02_target";\n'
        ),
        "app/wb02_target.ts": (
            "export default function wb02Default() { return 1; }\n"
            "export function wb02Named() { return 2; }\n"),
    })
    rows = [r for r in art["includes"] if r["src_file"] == "app/caller.ts"]
    assert len(rows) == 1
    assert rows[0]["target_file"] == "app/wb02_target.ts"
    assert rows[0]["line"] == 1


def test_wb03_multiline_type_only_clause_still_gets_an_include_row(tmp_path):
    # A type-only import binds no callable name, but it is still a real
    # DECLARATION -- a SINGLE-LINE `import type {...} from "y"` produces
    # an include row (_JS_IMPORT never special-cases "type"), so the
    # multi-line form must not be the one shape that is dropped.
    art = _scan(tmp_path, {
        "app/caller.ts": (
            'import type {\n'
            '  Wb03Type,\n'
            '} from "./wb03_target";\n'
        ),
        "app/wb03_target.ts": "export interface Wb03Type { n: number }\n",
    })
    rows = [r for r in art["includes"] if r["src_file"] == "app/caller.ts"]
    assert len(rows) == 1
    assert rows[0]["target_file"] == "app/wb03_target.ts"
    assert rows[0]["kind"] == "import"


def test_wb04_a_single_line_import_never_gets_a_duplicate_row(tmp_path):
    art = _scan(tmp_path, {
        "app/caller.ts": 'import { wb04Fn } from "./wb04_target";\n',
        "app/wb04_target.ts": "export function wb04Fn() { return 1; }\n",
    })
    rows = [r for r in art["includes"] if r["src_file"] == "app/caller.ts"]
    assert len(rows) == 1


def test_wb05_sole_multiline_import_gets_its_row_at_the_statement_line(tmp_path):
    # A file whose ONLY import of a module is multi-line gets its include
    # row at the STATEMENT's own line (the "import" line), not the "from"
    # line or the closing brace's line.
    art = _scan(tmp_path, {
        "app/caller.ts": (
            'import {\n'
            '  wb05Fn,\n'
            '} from "./wb05_target";\n'
        ),
        "app/wb05_target.ts": "export function wb05Fn() { return 1; }\n",
    })
    rows = [r for r in art["includes"] if r["src_file"] == "app/caller.ts"]
    assert len(rows) == 1
    assert rows[0]["kind"] == "import"
    assert rows[0]["target_file"] == "app/wb05_target.ts"
    assert rows[0]["resolved"] is True
    assert rows[0]["line"] == 1


def test_wb06_coherence_gate_multiline_import_through_a_barrel_gets_its_own_include_edge(tmp_path):
    # THE COHERENCE GATE: the traced member_resolved row's `through` must
    # have its OWN include edge from the same source. jscalls' own
    # _STATIC_IMPORT traces caller.ts's multi-line import of barrel.ts, so
    # without the multi-line include row the member_resolved row's
    # `through` would cite a (caller.ts -> barrel.ts) declaration with no
    # include edge -- one the page could not otherwise show.
    art = _scan(tmp_path, {
        "app/barrel.ts": 'export { wb06Fn } from "./wb06_def";\n',
        "app/wb06_def.ts": "export function wb06Fn() { return 1; }\n",
        "app/caller.ts": (
            'import {\n'
            '  wb06Fn,\n'
            '} from "./barrel";\n'
        ),
    })
    mr = _mr(art, "app/caller.ts", "wb06Fn")
    assert mr is not None
    assert mr["through"] == "app/barrel.ts"
    assert mr["target_file"] == "app/wb06_def.ts"
    include_row = next((r for r in art["includes"]
                        if r["src_file"] == "app/caller.ts"
                        and r["target_file"] == "app/barrel.ts"), None)
    assert include_row is not None, (
        "the traced row's own `through` (app/barrel.ts) has no include "
        "edge from the same source -- the exact incoherence this fix "
        "closes")
    assert include_row["kind"] == "import"
    assert include_row["resolved"] is True
    assert include_row["line"] == 1


# ---------------------------------------------------------------------------
# Pinned at the real edges_artifact layer, never only at the jscalls unit
# layer (tests/test_edges_jscalls.py).
# ---------------------------------------------------------------------------

def test_wb08_a_barrel_import_past_the_old_2000_char_clause_cap_still_gets_its_include_row(tmp_path):
    # A formatter-wrapped barrel import (a large icon or UI-kit barrel)
    # crosses 2000 clause characters at roughly 95-110 named specifiers; a
    # clause span in _STATIC_IMPORT bounded at `{1,2000}?` would fail
    # OUTRIGHT past that point, and the multi-line lane would emit NO
    # include row at all for this realistic shape.
    names = ",\n  ".join(f"Wb08Name{i}" for i in range(200))
    src = f'import {{\n  {names},\n}} from "./wb08_target";\n'
    assert len(src) > 2000        # genuinely exercises a 2000-character cap
    art = _scan(tmp_path, {
        "app/caller.ts": src,
        "app/wb08_target.ts": "".join(
            f"export function Wb08Name{i}() {{ return {i}; }}\n" for i in range(200)),
    })
    rows = [r for r in art["includes"] if r["src_file"] == "app/caller.ts"]
    assert len(rows) == 1
    assert rows[0]["target_file"] == "app/wb08_target.ts"
    assert rows[0]["kind"] == "import"
    assert rows[0]["resolved"] is True
    assert rows[0]["line"] == 1


def test_wb09_two_distinct_statements_sharing_a_line_and_target_both_get_their_own_row(tmp_path):
    # A dedup by (line, target) conflates two DISTINCT import statements
    # that start on the same physical line and resolve to the same target
    # (a single-line import immediately followed, on the same line, by a
    # second, wrapped import of the same module) and silently drops the
    # second. The byte-equivalent all-single-line form emits two rows; the
    # mixed form must match it, never one.
    art = _scan(tmp_path, {
        "app/caller.ts": (
            'import { wb09A } from "./wb09_target"; import {\n'
            '  wb09B,\n'
            '} from "./wb09_target";\n'
        ),
        "app/wb09_target.ts": (
            "export function wb09A() { return 1; }\n"
            "export function wb09B() { return 2; }\n"),
    })
    rows = [r for r in art["includes"] if r["src_file"] == "app/caller.ts"]
    assert len(rows) == 2
    assert all(r["target_file"] == "app/wb09_target.ts" for r in rows)
    assert all(r["line"] == 1 for r in rows)


def test_m03f_a_value_export_wins_over_a_type_export_of_the_same_name(tmp_path):
    art = _scan(tmp_path, {
        "app/barrel.ts": 'export * from "./m03f_both";\n',
        "app/m03f_both.ts": (
            "export interface M03fThing { n: number }\n"
            "export const M03fThing = { n: 1 };\n"),
        "app/caller.ts": 'import { M03fThing } from "./barrel";\n',
    })
    row = _mr(art, "app/caller.ts", "M03fThing")
    assert row is not None
    assert row["type_space"] is False
