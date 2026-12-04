"""The synthetic trap
tree for the exact-evidence call ladder -- one fixture directory per
trap under tests/fixtures/java_calls/, every test driving the REAL
pipeline (build_inventory -> symbols.build_symbols_artifact ->
edges.build_edges_artifact, which runs build_call_graph), never a
hand-built row.

THE LADDER LAW UNDER TEST: "The first tier that
RECORDS wins; a tier that fires and REFUSES falls through to the later
tiers, and every refusal is counted." The tiers: T1 constructor-proven,
T2 static-receiver-proven, TS static-import-proven, TU the unique tier
(the name-uniqueness tier, last). Refusal counters are
asserted at coverage["<token>"], the same flat coverage-key home every
existing refusal class uses (js_shadow_scope_refused,
java_import_cross_root_held). The frozen token vocabulary is TWELVE
keys, byte-exact -- nine refusal/correction counters:

    java_ctor_target_missing
    java_ctor_qualified_unresolved
    java_expr_new_refused
    java_static_receiver_undeclared
    java_static_receiver_multisegment
    java_static_import_overrides
    java_static_import_target_missing
    java_declaration_window_refused
    java_annotation_window_refused

plus the attribution trio java_call_counter_samples /
java_call_counter_files / java_call_counter_samples_omitted. The three
named module constants below are the PROVEN-tier subset these traps
assert by value; the zero-counter harness at the bottom asserts the
whole vocabulary.

The ladder lives in ambitgraph/edges.py. Tests asserting a NEW row or a
counter VALUE go red when the tier that produces it is reverted; tests
asserting an ABSENCE (a guard against a tier claiming what the ladder
refuses) hold with the unique tier alone and must stay green. Each
docstring says which it is, and most name the revert that reds it. Nothing here is
skipped or expected-to-fail.

Fixtures are comment-free, LF, invented names only, and compilable Java
except where a trap's own purpose REQUIRES a malformed shape -- exactly
four fixture directories, each disclosed in its own test docstring too:
same_package_collision (two duplicate public types), decl_annotation_
refusals (a method named as an annotation), t1_anomaly_fall_through (a
public type whose name contradicts its file name, imported anyway --
the stale-import shape IS a non-compilable tree), and
default_package_mixed (a package-less caller reaching a packaged name).
Every EXPECTED artifact is stated as a literal before any assertion.
"""
import shutil

import pytest

from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory
from ambitgraph import edges, symbols

import _samples  # tests/_samples.py

#: the java_calls family, its page sample under its page name
FIX = _samples.family("java_calls")

CTOR_MISSING = "java_ctor_target_missing"
RECEIVER_UNDECLARED = "java_static_receiver_undeclared"
IMPORT_OVERRIDES = "java_static_import_overrides"


@pytest.fixture(scope="module")
def art_for(tmp_path_factory):
    """One real-pipeline artifact per trap directory, built once and
    cached for the module -- each trap dir is its own self-contained
    repo, so definer-map ambiguity never leaks between traps."""
    built = {}

    def _build(trap):
        if trap not in built:
            root = tmp_path_factory.mktemp("java_calls_" + trap)
            shutil.copytree(FIX / trap, root, dirs_exist_ok=True)
            cfg = ScanConfig()
            inv = build_inventory(root, cfg)
            sym_art = symbols.build_symbols_artifact(root, inv["manifest"], cfg)
            built[trap] = edges.build_edges_artifact(root, sym_art, cfg)
        return built[trap]

    return _build


def _rows_from(art, caller):
    return [r for r in art["calls"] if r["caller_unit"] == caller]


def _row(art, caller, callee):
    for r in art["calls"]:
        if r["caller_unit"] == caller and r["callee_unit"] == callee:
            return r
    return None


# ===========================================================================
# T1 -- constructor-proven
# ===========================================================================

def test_t1_proven_constructor_binds_through_the_import(art_for):
    """T1: an unqualified `new Widget()` whose type name is globally
    AMBIGUOUS (com/model/Widget.java and com/far/Widget.java both
    declare it) but resolves to exactly one file through the caller's
    own single-type import -> RECORD PROVEN, via_symbol the type name.
    The unique tier alone refuses every ambiguous name, so no row would
    exist. Revert the tier and this row vanishes."""
    art = art_for("t1_proven")
    expected = {"caller_unit": "com/app/Page.java",
                "callee_unit": "com/model/Widget.java",
                "n_sites": 1, "first_site": 7, "via_symbols": ["Widget"],
                "sites_by_symbol": {"Widget": 1}}
    assert _row(art, "com/app/Page.java", "com/model/Widget.java") == expected
    assert _row(art, "com/app/Page.java", "com/far/Widget.java") is None


def test_t1_anomaly_counts_and_falls_through_to_the_unique_tier(art_for):
    """T1's refusal branch (the stale-import fixture): the caller
    imports com.gen.Widget, which resolves by position to a file whose
    symbols do NOT hold a Widget type (it declares WidgetLegacy) --
    T1 fires, the join fails, java_ctor_target_missing counts, and the
    site FALLS THROUGH to the unique tier, which draws the edge to the
    repo-unique definer com/pool/Widget.java, as the unique tier alone
    does. This tree is deliberately NOT compilable Java
    -- a public class WidgetLegacy in a file named Widget.java, and an
    import of a type that nowhere exists -- because the stale-import
    shape it traps IS a broken tree; the scanner meets such trees and
    must fall through rather than lean on compiler guarantees. The
    edge holds with the unique tier alone; the counter is T1's. Revert
    law: a consume-on-refuse
    ladder (the tier terminating the site instead of falling through)
    DELETES this live edge -- the edge assertion reds."""
    art = art_for("t1_anomaly_fall_through")
    expected = {"caller_unit": "com/app/User.java",
                "callee_unit": "com/pool/Widget.java",
                "n_sites": 1, "first_site": 7, "via_symbols": ["Widget"],
                "sites_by_symbol": {"Widget": 1}}
    assert _row(art, "com/app/User.java", "com/pool/Widget.java") == expected
    assert _row(art, "com/app/User.java", "com/gen/Widget.java") is None


def test_t1_anomaly_counter_is_one(art_for):
    """The counted half of the trap above (the key exists only when T1
    fires and refuses). Revert the
    counter and this reds while the fall-through edge stays green:
    the two assertions separate the ladder law from its bookkeeping."""
    art = art_for("t1_anomaly_fall_through")
    assert art["coverage"].get(CTOR_MISSING) == 1


def test_t1_qualified_new_resolves_by_position_never_by_the_namespace(art_for):
    """A QUALIFIED `new com.beta.Widget()` takes the position
    ladder, NEVER the namespace -- the caller imports com.alpha.Widget,
    and a namespace-consulting build would draw the alpha file (the
    wrong-file false-proven shape this sub-shape exists to kill). The
    beta-row assertion is T1's; the alpha-row absence holds with the
    unique tier alone and must stay green."""
    art = art_for("t1_qualified_new")
    expected = {"caller_unit": "com/app/Order.java",
                "callee_unit": "com/beta/Widget.java",
                "n_sites": 1, "first_site": 7, "via_symbols": ["Widget"],
                "sites_by_symbol": {"Widget": 1}}
    assert _row(art, "com/app/Order.java", "com/beta/Widget.java") == expected
    assert _row(art, "com/app/Order.java", "com/alpha/Widget.java") is None


def test_t1_diamond_and_parameterized_constructor_sites_are_seen(art_for):
    """The dedicated constructor finditer: `new Widget<>(2)` and
    `new Widget<String>(2)` yield NO _CALL_SITE match at all (the name
    is not adjacent to the parenthesis), so the call-site scan alone is
    blind to both -- the dedicated scan must see them and T1 must bind
    them through the import (Widget is globally ambiguous against
    com/mirror/Widget.java). Revert
    the dedicated finditer and both sites vanish with it."""
    art = art_for("t1_ctor_shapes")
    expected = {"caller_unit": "com/app/View.java",
                "callee_unit": "com/ui/Widget.java",
                "n_sites": 2, "first_site": 8, "via_symbols": ["Widget"],
                "sites_by_symbol": {"Widget": 2}}
    assert _row(art, "com/app/View.java", "com/ui/Widget.java") == expected


def test_t1_anonymous_class_on_an_interface_is_a_type_reference(art_for):
    """`new Face() { ... }` where Face is an INTERFACE: T1 records a
    type reference to the interface's own file (the anonymous-class
    meaning: the type is referenced, no method in that file is invoked,
    the body that runs is the caller's -- the disclosure sentence for
    this lives with the engine's blind sentences). Face is globally
    ambiguous against com/mirror/Face.java, so the unique tier alone
    refuses it."""
    art = art_for("t1_ctor_shapes")
    expected = {"caller_unit": "com/app/View.java",
                "callee_unit": "com/ui/Face.java",
                "n_sites": 1, "first_site": 10, "via_symbols": ["Face"],
                "sites_by_symbol": {"Face": 1}}
    assert _row(art, "com/app/View.java", "com/ui/Face.java") == expected


# ===========================================================================
# T2 -- static-receiver-proven
# ===========================================================================

def test_t2_proven_static_receiver_binds_through_the_import(art_for):
    """T2: `Utils.compute()` where compute is globally AMBIGUOUS
    (com/other/Extra.java also declares it) but the receiver Utils
    resolves through the caller's import and Utils.java declares the
    method -> RECORD PROVEN. via_symbols carries the METHOD name --
    the value the unique tier records for an identical
    agreeing site, which the no-new-shapes byte-identity law below
    forces."""
    art = art_for("t2_proven")
    expected = {"caller_unit": "com/app/Caller.java",
                "callee_unit": "com/lib/Utils.java",
                "n_sites": 1, "first_site": 7, "via_symbols": ["compute"],
                "sites_by_symbol": {"compute": 1}}
    assert _row(art, "com/app/Caller.java", "com/lib/Utils.java") == expected


def test_t2_undeclared_falls_through_and_the_declarer_keeps_the_edge(art_for):
    """T2's refusal branch: `Child.doThing()` where Child.java declares
    no doThing (the method is inherited from Parent) -- T2 fires, the
    declares-check fails, java_static_receiver_undeclared counts, and
    the site FALLS THROUGH to the unique tier, which draws the edge to
    the true DECLARER com/lib/Parent.java, as the unique tier alone
    does. Revert law: a
    matched-to-the-receiver fallback records Child.java and consumes
    the site -- both assertions red (the edge moves to the wrong file
    AND the declarer edge disappears)."""
    art = art_for("t2_undeclared_declarer")
    expected = {"caller_unit": "com/app/CallerA.java",
                "callee_unit": "com/lib/Parent.java",
                "n_sites": 1, "first_site": 7, "via_symbols": ["doThing"],
                "sites_by_symbol": {"doThing": 1}}
    assert _row(art, "com/app/CallerA.java", "com/lib/Parent.java") == expected
    assert _row(art, "com/app/CallerA.java", "com/lib/Child.java") is None


def test_t2_undeclared_counter_is_one(art_for):
    """The counted half of the trap above (the key exists only when T2
    fires and refuses)."""
    art = art_for("t2_undeclared_declarer")
    assert art["coverage"].get(RECEIVER_UNDECLARED) == 1


def test_t2_multisegment_receiver_is_never_tail_matched(art_for):
    """The full-chain rule: `Outer.Bar.thing()` is a MULTI-segment
    receiver chain -- refused by T2, never tail-matched on `Bar` to the
    top-level com/out/Bar.java the caller happens to import (which even
    declares a thing method: the exact bait). thing is globally
    ambiguous (Outer's nested Bar, com/out/Bar.java, com/pool7/
    Gadget.java), so the unique tier refuses it too and NOTHING is
    drawn. It must stay green: a
    tail-matching build records the false proven edge and this reds."""
    art = art_for("t2_multiseg_refused")
    assert _rows_from(art, "com/app/CallerB.java") == []


# ===========================================================================
# TS -- static-import-proven
# ===========================================================================

def test_ts_agreeing_static_import_keeps_the_row_byte_identical(art_for):
    """TS on an AGREEING site: `clamp(x)` under `import static
    com.lib.MathUtil.clamp;` where clamp is also the repo-unique
    definer -- the unique tier alone draws this exact row,
    and TS (ordered before it) must record the SAME row: same target,
    same via, n_sites still 1 (one site, one record -- the ladder stops
    at the first tier that records). A
    double-recording or via-changing build reds it. The overrides
    counter stays 0 -- the import and the unique definer agree."""
    art = art_for("ts_proven")
    expected = {"caller_unit": "com/app/Calc.java",
                "callee_unit": "com/lib/MathUtil.java",
                "n_sites": 1, "first_site": 7, "via_symbols": ["clamp"],
                "sites_by_symbol": {"clamp": 1}}
    assert _row(art, "com/app/Calc.java", "com/lib/MathUtil.java") == expected
    assert art["coverage"].get(IMPORT_OVERRIDES, 0) == 0
    row = _row(art, "com/app/Calc.java", "com/lib/MathUtil.java")
    assert row["n_sites"] == 1


def test_ts_overrides_the_unique_tier_and_is_counted(art_for):
    """TS's correction class: `render()` under `import static
    com.lib.Fmt.render;` where render is globally AMBIGUOUS (com/pool2/
    Screen.java also declares it) -- the unique tier refuses the name
    outright, but Java's own semantics closed the binding at the import
    (JLS 15.12.1), so TS records PROVEN to Fmt.java and the deliberate
    divergence from the unique tier's behaviour counts as
    java_static_import_overrides. Both assertions are TS's. The
    Screen.java absence must stay green.

    The realizable divergence shape: both tiers read the same symbols
    plane, so an import target that declares the member can never
    coexist with a repo-unique definer elsewhere -- the counter's
    non-vacuous population is exactly this shape, a TS record for a
    name the unique tier would have refused as ambiguous."""
    art = art_for("ts_overrides_unique")
    expected = {"caller_unit": "com/app/Report.java",
                "callee_unit": "com/lib/Fmt.java",
                "n_sites": 1, "first_site": 7, "via_symbols": ["render"],
                "sites_by_symbol": {"render": 1}}
    assert _row(art, "com/app/Report.java", "com/lib/Fmt.java") == expected
    assert _row(art, "com/app/Report.java", "com/pool2/Screen.java") is None
    assert art["coverage"].get(IMPORT_OVERRIDES) == 1


# ===========================================================================
# The namespace's exclusions -- every one an ABSENCE the ladder mandates
# ===========================================================================

def test_shadowing_nested_type_suppresses_the_imported_name(art_for):
    """The same-file map, HIGHEST precedence: Frame.java declares a
    member type Widget AND imports com.kit.Widget -- the name is
    claimed by the caller's own nested type, so it never binds outward
    (JLS 6.4.1 shadowing) and no tier records a self-edge. NOTHING is
    drawn, not a proven edge to the imported file (Widget is
    ambiguous); a build that lets the import
    win over the same-file map records Frame -> com/kit/Widget.java and
    this reds."""
    art = art_for("shadow_suppression")
    assert _rows_from(art, "com/app/Frame.java") == []


def test_same_package_collision_drops_the_name(art_for):
    """The sibling-map collision rule: two same-package files
    (Alpha.java, Beta.java) each declare a top-level Widget -- two
    uids, one simple name -> the name is DROPPED from the sibling map,
    and the unique tier refuses it as ambiguous, so `new Widget()` in
    Caller2 draws NOTHING. The two duplicate com.dup.Widget
    declarations are not jointly-compilable Java -- the collision is
    this trap's own purpose (the scanner meets such trees; the drop
    rule exists because it cannot lean on the compiler's guarantees).
    A pick-one build reds it."""
    art = art_for("same_package_collision")
    assert _rows_from(art, "com/dup/Caller2.java") == []


def test_cross_root_same_package_files_are_not_siblings(art_for):
    """The root-scope clause: a test-root caller (src/test/java) and
    a main-root file (src/main/java) share the package com.app -- the
    sibling map must exclude the cross-root file, or the import lane's
    cross-root HELD rule is silently overturned through the package
    fact. Widget is globally ambiguous, so nothing else can draw it
    either: expected NOTHING from CallerT. A root-blind
    sibling map resolves Widget to the main-root file and reds this."""
    art = art_for("cross_root_same_package")
    assert _rows_from(art, "src/test/java/com/app/CallerT.java") == []


def test_default_package_caller_acquires_no_cross_language_siblings(art_for):
    """The lang-before-absence rule: package-fact ABSENCE means the
    default package ONLY after the lang test -- Loose.java (default
    package) sits beside web/helper.jsp, whose scriptlet declares a
    genuine TOP-LEVEL `public class Helper {` at line start (the shape
    that really enters a sibling map's top_level set), and a lang-blind
    sibling map with a rootless group would hand the caller that .jsp
    sibling and bind `new Helper()` to it. Helper is ambiguous (the
    jsp scriptlet class and com/far6/Helper.java), so expected NOTHING
    from Loose.java, and above all never a row to the .jsp file.
    Loose.java itself is deliberately not compilable Java -- a
    package-less caller cannot reach the packaged com.far6.Helper
    unqualified -- because the package-less-caller shape is this
    trap's own purpose. Revert law,
    stated as the mutation shows it: widening the lang gate ALONE
    leaves this green (the rootless-group refusal still blocks the
    group); widening the lang gate AND reverting the rootless-group
    refusal together -> a false proven row to web/helper.jsp appears,
    red."""
    art = art_for("default_package_mixed")
    assert _rows_from(art, "Loose.java") == []
    assert _row(art, "Loose.java", "web/helper.jsp") is None


def test_held_import_licenses_nothing_for_calls(art_for):
    """Held is held: CallerH's import of com.lib.Widget is
    cross_root_import_held (the fixture-shape assertions below prove
    the held tier actually fired), so the name never enters the
    namespace and no tier may draw through it -- Widget is ambiguous,
    so expected NOTHING from CallerH. A
    build that lets a held import feed the namespace reds this."""
    art = art_for("held_import_caller")
    assert _rows_from(art, "src/test/java/com/app/CallerH.java") == []
    held = [r for r in art["includes"]
            if r["src_file"] == "src/test/java/com/app/CallerH.java"]
    assert len(held) == 1
    assert held[0]["resolved"] is False
    assert held[0]["unresolved_reason"] == "cross_root_import_held"
    assert art["coverage"]["java_import_cross_root_held"] == 1


def test_declaration_header_and_annotation_windows_are_refused(art_for):
    """The declaration/annotation exclusion: MakerImpl's own method
    HEADER `public String makeWidget(int size) {` and NoteUser's
    annotation window `@verifyThing(2)` are both bare-site shapes whose
    names sit in each caller's static-member map (the exact bait for
    TS) -- the new tiers must refuse both, and the unique
    tier refuses the ambiguous names, so NOTHING is drawn from either
    file. The @verifyThing shape names a method as an annotation --
    not compilable Java; the malformed shape is this trap's purpose
    (the window exclusion is textual, not semantic). A build whose TS
    consumes either window records a
    false proven edge and reds this."""
    art = art_for("decl_annotation_refusals")
    assert _rows_from(art, "com/app/MakerImpl.java") == []
    assert _rows_from(art, "com/app/NoteUser.java") == []


def test_wrapped_receiver_falls_to_the_unique_tier(art_for):
    """The formatting bound, both halves. Chain wraps a receiver
    onto its own line (`Render` / `.renderAll();`) over a repo-UNIQUE
    method: the site falls to the unique tier and its row survives
    byte-identically -- the bound is grade-inert. Chain2
    wraps the same shape over an AMBIGUOUS method (paintAll): the
    unique tier refuses it, and a build that widens the receiver
    window across lines would resolve Vista through the import and
    record a proven edge -- expected NOTHING from Chain2."""
    art = art_for("wrapped_receiver")
    expected = {"caller_unit": "com/app/Chain.java",
                "callee_unit": "com/rnd/Render.java",
                "n_sites": 1, "first_site": 8, "via_symbols": ["renderAll"],
                "sites_by_symbol": {"renderAll": 1}}
    assert _row(art, "com/app/Chain.java", "com/rnd/Render.java") == expected
    assert _rows_from(art, "com/app/Chain2.java") == []


def test_static_wildcard_import_enters_no_map(art_for):
    """static_wildcard rows enter NO map -- `import
    static com.cn.Consts.*;` resolves (to the class, the include lane's
    own rule, asserted below as the fixture-shape proof) but feeds no
    member pool, so the bare `formatAll()` site reaches only the
    unique tier, which refuses the ambiguous name: expected NOTHING
    from Board.java. A build that pools a
    static wildcard's members records Board -> Consts.java and reds
    this."""
    art = art_for("static_wildcard_no_map")
    assert _rows_from(art, "com/app/Board.java") == []
    rows = [r for r in art["includes"] if r["src_file"] == "com/app/Board.java"]
    assert len(rows) == 1
    assert rows[0]["resolved"] is True
    assert rows[0]["target_file"] == "com/cn/Consts.java"


def test_jdk_receivers_draw_nothing_from_the_new_tiers(art_for):
    """The Object-methods shape: every toString() site in Diary.java
    sits on a JDK receiver (a LocalDate local, a chained call, an
    Article parameter) -- no new tier may match one to the in-repo
    toString declarers (receiver typing is outside the ladder's
    evidence), and the unique tier refuses the ambiguous name:
    expected NOTHING from Diary.java. The Article-parameter site IS a
    real call into Article.java semantically -- refusing it is the
    ladder's honest bound, not an oversight. A build that matches a
    bare/instance toString through the
    namespace reds this."""
    art = art_for("jdk_object_methods")
    assert _rows_from(art, "com/app/Diary.java") == []
    assert _row(art, "com/app/Diary.java", "com/art/Article.java") is None


# ===========================================================================
# The expectation harness -- the corpus-independent invariant: on a tree
# with NO new-tier shapes beyond agreeing sites, the calls plane is
# byte-identical to what the unique tier alone draws and every counter
# is zero. The engine pins the same invariant from
# inside build_call_graph; this one asserts it through the FULL artifact
# path over the trap tree's own fixture -- two instruments, one law,
# neither replaces the other.
# ===========================================================================

def test_no_new_shapes_calls_plane_is_byte_identical_and_counters_zero(art_for):
    """The no-new-shapes fixture holds one caller with an agreeing
    constructor site (`new Engine()` -- T1 and the unique tier name the
    same target and the same via), an agreeing static-receiver site
    (`Engine.ignite()`), and an instance site (`core.spin()`) that only
    the unique tier can draw. Expected: EXACTLY the one row below --
    the same row the unique tier alone emits -- and every ladder counter
    zero. The ladder's success is measured in wrong edges NOT drawn, and
    on a tree with no new cases the calls plane must not move by a byte.
    A build whose T1/T2 record a different via (the
    receiver type instead of the method name), double-record a site, or
    mis-count a refusal moves the row or a counter and reds this."""
    art = art_for("no_new_shapes")
    expected_calls = [{"caller_unit": "com/plain/Starter.java",
                      "callee_unit": "com/plain/Engine.java",
                      "n_sites": 3, "first_site": 5,
                      "via_symbols": ["Engine", "ignite", "spin"],
                      "sites_by_symbol": {"Engine": 1, "ignite": 1, "spin": 1}}]
    assert art["calls"] == expected_calls
    assert art["totals"]["calls"] == 1
    for token in (CTOR_MISSING,
                  "java_ctor_qualified_unresolved",
                  "java_expr_new_refused",
                  RECEIVER_UNDECLARED,
                  "java_static_receiver_multisegment",
                  IMPORT_OVERRIDES,
                  "java_static_import_target_missing",
                  "java_declaration_window_refused",
                  "java_annotation_window_refused"):
        assert art["coverage"].get(token, 0) == 0
    for key in ("java_call_counter_samples",
                "java_call_counter_files",
                "java_call_counter_samples_omitted"):
        assert key not in art["coverage"]
