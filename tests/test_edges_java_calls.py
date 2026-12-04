"""The Java exact-evidence call tiers, pinned from the engine side:
per-caller namespace construction, the dedicated constructor-site scan,
the three proven tiers (constructor / static-receiver / static-import),
the records-vs-refuses ladder law, the refusal counters with their
attribution trio, and the disclosure sentences -- every fixture driven
through the REAL pipeline (build_inventory ->
symbols.build_symbols_artifact -> edges.build_edges_artifact, which runs
build_call_graph), never a hand-built row.

Every test's docstring states its revert law (revert X -> what goes red)
and the engine-without-the-tiers behaviour the expectation differs from,
so a green here is a pin, not a tautology: for each new-edge pin the
engine without the tiers draws NOTHING on the same tree (the name is
globally ambiguous, or the site is invisible to the shared call-site
grammar), and for each counter pin the coverage key does not exist
without the tiers. Regression pins (rows the engine already draws) say
so explicitly and carry the revert that deletes or redirects them.

Real-world state, stated once for the whole file: on the reference
corpus every counter here is zero and the calls plane is byte-identical
before and after the tiers -- the corpus's constructor and
static-receiver sites are all agreeing sites. Every disagreeing shape
below (ambiguous names resolved per caller, stale imports, refused
windows) is fixture-only, which is exactly why it is pinned here.

The engine half lives in ambitgraph/edges.py (_java_exact_call_tiers
and its helpers); the sibling trap-tree harness
(test_edges_java_calls_traps.py) drives the same laws over its own
fixture directories -- two instruments, one law, no shared fixture.
"""
import json
import shutil
from pathlib import Path

import pytest

from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory
from ambitgraph import edges, symbols


def _scan(tmp_path, tree: dict) -> dict:
    """One real-pipeline artifact from an inline fixture tree -- LF
    bytes, utf-8, the production loaders end to end."""
    root = tmp_path / "repo"
    for rel, text in tree.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    sym_art = symbols.build_symbols_artifact(root, inv["manifest"], cfg)
    return edges.build_edges_artifact(root, sym_art, cfg)


def _row(art, caller, callee):
    for r in art["calls"]:
        if r["caller_unit"] == caller and r["callee_unit"] == callee:
            return r
    return None


def _rows_from(art, caller):
    return [r for r in art["calls"] if r["caller_unit"] == caller]


# ===========================================================================
# The constructor tier (the tests named test_t1_*)
# ===========================================================================

def test_t1_records_proven_where_the_unique_tier_refuses(tmp_path):
    """An unqualified `new Widget(1)` whose type name two files declare:
    the unique tier refuses the ambiguous name (the engine without the
    tiers draws NOTHING on this tree), the caller's single-type import
    resolves it to exactly one file whose symbols declare the type ->
    one PROVEN row, via the type name. Revert the constructor tier (or
    the namespace build) -> this row vanishes, red."""
    art = _scan(tmp_path, {
        "src/com/a/Caller.java": (
            "package com.a;\n"
            "import com.b.Widget;\n"
            "public class Caller {\n"
            "    public void go() {\n"
            "        Widget w = new Widget(1);\n"
            "    }\n"
            "}\n"),
        "src/com/b/Widget.java": (
            "package com.b;\n"
            "public class Widget {\n"
            "    public Widget(int n) {}\n"
            "}\n"),
        "src/com/e/Widget.java": (
            "package com.e;\n"
            "public class Widget {\n"
            "    public Widget(int n) {}\n"
            "}\n"),
    })
    assert _rows_from(art, "src/com/a/Caller.java") == [
        {"caller_unit": "src/com/a/Caller.java",
         "callee_unit": "src/com/b/Widget.java",
         "n_sites": 1, "first_site": 5, "via_symbols": ["Widget"],
         "sites_by_symbol": {"Widget": 1}}]


def test_t1_diamond_and_type_argument_sites_are_read(tmp_path):
    """`new Widget<>(2)` puts the type-argument list between the name
    and the parenthesis, so the shared call-site grammar has NO match at
    all -- the engine without the dedicated constructor scan draws
    NOTHING here whatever the imports say. The dedicated scan reads the
    site and the tier binds it through the import (Widget is globally
    ambiguous, so the unique tier could never draw it either way).
    Revert the dedicated finditer -> no site exists, red."""
    art = _scan(tmp_path, {
        "src/com/a/Caller.java": (
            "package com.a;\n"
            "import com.b.Widget;\n"
            "public class Caller {\n"
            "    public void go() {\n"
            "        Widget w = new Widget<>(2);\n"
            "    }\n"
            "}\n"),
        "src/com/b/Widget.java": (
            "package com.b;\n"
            "public class Widget {\n"
            "    public Widget(int n) {}\n"
            "}\n"),
        "src/com/e/Widget.java": (
            "package com.e;\n"
            "public class Widget {\n"
            "    public Widget(int n) {}\n"
            "}\n"),
    })
    assert _row(art, "src/com/a/Caller.java",
                "src/com/b/Widget.java") == {
        "caller_unit": "src/com/a/Caller.java",
        "callee_unit": "src/com/b/Widget.java",
        "n_sites": 1, "first_site": 5, "via_symbols": ["Widget"],
        "sites_by_symbol": {"Widget": 1}}


def test_t1_anonymous_class_on_an_interface_is_a_type_reference(tmp_path):
    """`new Face() { ... }` over an interface: the constructor tier
    records a type reference to the interface's own file (the symbol
    join accepts interface/enum/record kinds, not only class). Face is
    globally ambiguous, so the engine without the tiers draws NOTHING.
    Revert the interface kind from the join -> the row vanishes, red.
    The meaning sentence for this shape is pinned with the blind list
    below."""
    art = _scan(tmp_path, {
        "src/com/a/Caller.java": (
            "package com.a;\n"
            "import com.b.Face;\n"
            "public class Caller {\n"
            "    public void go() {\n"
            "        Face f = new Face() { public void run() {} };\n"
            "    }\n"
            "}\n"),
        "src/com/b/Face.java": (
            "package com.b;\n"
            "public interface Face {\n"
            "    void run();\n"
            "}\n"),
        "src/com/e/Face.java": (
            "package com.e;\n"
            "public class Face {\n"
            "    public void run() {}\n"
            "}\n"),
    })
    assert _row(art, "src/com/a/Caller.java", "src/com/b/Face.java") == {
        "caller_unit": "src/com/a/Caller.java",
        "callee_unit": "src/com/b/Face.java",
        "n_sites": 1, "first_site": 5, "via_symbols": ["Face"],
        "sites_by_symbol": {"Face": 1}}


def test_t1_stale_import_counts_and_falls_through(tmp_path):
    """The ladder law's load-bearing regression, both halves on one
    tree. The caller imports com.b.Widget, whose file declares only
    WidgetLegacy: the constructor tier fires, the symbol join fails,
    java_ctor_target_missing counts, and the site FALLS THROUGH -- the
    unique tier keeps drawing `new Widget(5)` to the repo-unique
    declarer com/z/Widget.java exactly as the engine without the tiers
    already does. The receiver site `Widget.describe(w)` resolves its
    receiver to the same stale file, which declares no describe:
    java_static_receiver_undeclared counts and the unique tier keeps
    the edge to the true declarer BaseThing.java. Both edges are drawn
    by the engine without the tiers (regression rows); both counters do
    not exist there (red-first). Revert law: a ladder that consumes a
    refused site DELETES both live edges -- red twice over."""
    art = _scan(tmp_path, {
        "src/com/a/Caller.java": (
            "package com.a;\n"
            "import com.b.Widget;\n"
            "public class Caller {\n"
            "    public void go() {\n"
            "        Widget w = new Widget(5);\n"
            "        Widget.describe(w);\n"
            "    }\n"
            "}\n"),
        "src/com/b/Widget.java": (
            "package com.b;\n"
            "public class WidgetLegacy {\n"
            "    public WidgetLegacy() {}\n"
            "}\n"),
        "src/com/z/Widget.java": (
            "package com.z;\n"
            "public class Widget {\n"
            "    public Widget(int n) {}\n"
            "}\n"),
        "src/com/b/BaseThing.java": (
            "package com.b;\n"
            "public class BaseThing {\n"
            "    public static void describe(Object o) {}\n"
            "}\n"),
    })
    assert _row(art, "src/com/a/Caller.java", "src/com/z/Widget.java") == {
        "caller_unit": "src/com/a/Caller.java",
        "callee_unit": "src/com/z/Widget.java",
        "n_sites": 1, "first_site": 5, "via_symbols": ["Widget"],
        "sites_by_symbol": {"Widget": 1}}
    assert _row(art, "src/com/a/Caller.java",
                "src/com/b/BaseThing.java") == {
        "caller_unit": "src/com/a/Caller.java",
        "callee_unit": "src/com/b/BaseThing.java",
        "n_sites": 1, "first_site": 6, "via_symbols": ["describe"],
        "sites_by_symbol": {"describe": 1}}
    assert _row(art, "src/com/a/Caller.java",
                "src/com/b/Widget.java") is None
    assert art["coverage"]["java_ctor_target_missing"] == 1
    assert art["coverage"]["java_static_receiver_undeclared"] == 1


def test_t1_qualified_new_takes_the_position_ladder_never_the_namespace(
        tmp_path):
    """`new com.b.Widget(1)` names its type by position: the dotted spec
    resolves through the import ladder to com/b/Widget.java and records
    PROVEN -- the per-caller namespace is never consulted, so no import
    of a same-named type can redirect it. Widget is globally ambiguous,
    so the engine without the tiers draws NOTHING (red-first). Revert
    the position route (capture only the simple name and consult the
    namespace) -> on this tree the namespace holds no Widget at all and
    the row vanishes, red."""
    art = _scan(tmp_path, {
        "src/com/a/Caller.java": (
            "package com.a;\n"
            "public class Caller {\n"
            "    public void go() {\n"
            "        Object w = new com.b.Widget(1);\n"
            "    }\n"
            "}\n"),
        "src/com/b/Widget.java": (
            "package com.b;\n"
            "public class Widget {\n"
            "    public Widget(int n) {}\n"
            "}\n"),
        "src/com/e/Widget.java": (
            "package com.e;\n"
            "public class Widget {\n"
            "    public Widget(int n) {}\n"
            "}\n"),
    })
    assert _row(art, "src/com/a/Caller.java",
                "src/com/b/Widget.java") == {
        "caller_unit": "src/com/a/Caller.java",
        "callee_unit": "src/com/b/Widget.java",
        "n_sites": 1, "first_site": 4, "via_symbols": ["Widget"],
        "sites_by_symbol": {"Widget": 1}}


def test_t1_qualified_new_with_no_file_counts_a_refusal(tmp_path):
    """`new com.other.Widget(4)` resolves to no file on any derived
    root: the qualified sub-shape refuses, java_ctor_qualified_
    unresolved counts, and nothing new is drawn (Widget stays
    ambiguous, so the unique tier refuses the site too). The counter
    key does not exist without the tiers (red-first). Revert the
    counted refusal (fall back to the simple name and the namespace) ->
    the counter vanishes, red."""
    art = _scan(tmp_path, {
        "src/com/a/Caller.java": (
            "package com.a;\n"
            "public class Caller {\n"
            "    public void go() {\n"
            "        Object w = new com.other.Widget(4);\n"
            "    }\n"
            "}\n"),
        "src/com/b/Widget.java": (
            "package com.b;\n"
            "public class Widget {\n"
            "    public Widget(int n) {}\n"
            "}\n"),
        "src/com/e/Widget.java": (
            "package com.e;\n"
            "public class Widget {\n"
            "    public Widget(int n) {}\n"
            "}\n"),
    })
    assert _rows_from(art, "src/com/a/Caller.java") == []
    assert art["coverage"]["java_ctor_qualified_unresolved"] == 1


def test_qualified_new_refusal_leaves_a_repo_unique_site_alive(tmp_path):
    """The consume-on-refuse law on the qualified sub-shape, pinned
    with a repo-UNIQUE name so the pin is the live edge itself: `new
    com.other.Widget(4)` resolves to no file, the refusal counts, and
    the site falls through to the unique tier, which keeps drawing the
    repo-unique com/b/Widget.java exactly as the engine without the
    tiers does (regression row). Revert law: a ladder that claims the
    refused site DELETES this live row while the counter stays put --
    the row assertion reds."""
    art = _scan(tmp_path, {
        "src/com/a/Caller.java": (
            "package com.a;\n"
            "public class Caller {\n"
            "    public void go() {\n"
            "        Object w = new com.other.Widget(4);\n"
            "    }\n"
            "}\n"),
        "src/com/b/Widget.java": (
            "package com.b;\n"
            "public class Widget {\n"
            "    public Widget(int n) {}\n"
            "}\n"),
    })
    assert _rows_from(art, "src/com/a/Caller.java") == [
        {"caller_unit": "src/com/a/Caller.java",
         "callee_unit": "src/com/b/Widget.java",
         "n_sites": 1, "first_site": 4, "via_symbols": ["Widget"],
         "sites_by_symbol": {"Widget": 1}}]
    assert art["coverage"]["java_ctor_qualified_unresolved"] == 1


def test_dollar_typed_ctor_site_is_claimed_across_its_whole_span(tmp_path):
    """`new Gen$Type(1)`: the "$" sits outside the shared call-site
    grammar's word class, so that scan re-anchors INSIDE the name (at
    `Type(`) at a different offset than the constructor scan's claim.
    The claim covers the name's whole span, so the re-anchored
    sub-name cannot escape to the name-match tier: exactly ONE row, to
    the imported Gen$Type file. Revert the span claim to a single
    offset -> a second row to the decoy com/other/Type.java appears
    from the same one site, red (the first-tier-wins ladder law
    broken). The engine without the tiers draws only the decoy row
    here (Type is its repo-unique definer), so the single-row
    expectation is red-first on both sides."""
    art = _scan(tmp_path, {
        "src/com/a/Caller.java": (
            "package com.a;\n"
            "import com.gen.Gen$Type;\n"
            "public class Caller {\n"
            "    public void go() {\n"
            "        Object o = new Gen$Type(1);\n"
            "    }\n"
            "}\n"),
        "src/com/gen/Gen$Type.java": (
            "package com.gen;\n"
            "public class Gen$Type {\n"
            "    public Gen$Type(int n) {}\n"
            "}\n"),
        "src/com/other/Type.java": (
            "package com.other;\n"
            "public class Type {\n"
            "    public static void Type() {}\n"
            "}\n"),
    })
    assert _rows_from(art, "src/com/a/Caller.java") == [
        {"caller_unit": "src/com/a/Caller.java",
         "callee_unit": "src/com/gen/Gen$Type.java",
         "n_sites": 1, "first_site": 5, "via_symbols": ["Gen$Type"],
         "sites_by_symbol": {"Gen$Type": 1}}]


def test_short_type_name_ctor_is_invisible_to_every_tier(tmp_path):
    """The four-character floor as BEHAVIOUR, not only a sentence: `new
    Box(1)` carries a three-character type name, so the constructor
    scan skips the site entirely -- never recorded, never refused,
    never counted -- and the name-match tier refuses the ambiguous
    name, so NOTHING is drawn and NO java counter key exists. Same
    emptiness without the tiers (regression). Revert the floor -> the
    import binds Box and a proven row to com/b/Box.java appears,
    red."""
    art = _scan(tmp_path, {
        "src/com/a/Caller.java": (
            "package com.a;\n"
            "import com.b.Box;\n"
            "public class Caller {\n"
            "    public void go() {\n"
            "        Box b = new Box(1);\n"
            "    }\n"
            "}\n"),
        "src/com/b/Box.java": (
            "package com.b;\n"
            "public class Box {\n"
            "    public Box(int n) {}\n"
            "}\n"),
        "src/com/e/Box.java": (
            "package com.e;\n"
            "public class Box {\n"
            "    public Box(int n) {}\n"
            "}\n"),
    })
    assert _rows_from(art, "src/com/a/Caller.java") == []
    assert not [k for k in art["coverage"]
                if k.startswith("java_") and
                k != "java_import_cross_root_held"]


def test_expr_new_is_its_own_refused_shape(tmp_path):
    """`holder.new Widget(7)` creates a member type of the receiver's
    own runtime type -- invisible to this scan, so the shape is refused
    and java_expr_new_refused counts; the namespace is never consulted
    (an import of some other Widget must not become a proven target).
    Widget is ambiguous here (a nested declaration and a decoy file),
    so no tier and no name match draws anything. The counter key does
    not exist without the tiers (red-first). Revert the dot-before-new
    check -> the site routes as an unqualified constructor and the
    counter vanishes, red."""
    art = _scan(tmp_path, {
        "src/com/a/Caller.java": (
            "package com.a;\n"
            "import com.b.Outer;\n"
            "public class Caller {\n"
            "    public void go(Outer holder) {\n"
            "        Object in = holder.new Widget(7);\n"
            "    }\n"
            "}\n"),
        "src/com/b/Outer.java": (
            "package com.b;\n"
            "public class Outer {\n"
            "    public class Widget {\n"
            "        public Widget(int n) {}\n"
            "    }\n"
            "}\n"),
        "src/com/e/Widget.java": (
            "package com.e;\n"
            "public class Widget {\n"
            "    public Widget(int n) {}\n"
            "}\n"),
    })
    assert _rows_from(art, "src/com/a/Caller.java") == []
    assert art["coverage"]["java_expr_new_refused"] == 1


def test_expr_new_refusal_leaves_a_repo_unique_site_alive(tmp_path):
    """The consume-on-refuse law on the expr-new refusal, pinned with a
    repo-UNIQUE name so the pin is the live edge itself: `holder.new
    Widget(7)` is refused (counted), and the site falls through -- the
    unique tier keeps drawing `Widget` to its repo-unique declarer
    com/b/Outer.java (whose nested member type is the only Widget in
    the repo) exactly as the engine without the tiers does (regression
    row). Revert law: a ladder that claims the refused site DELETES
    this live row while the counter stays put -- the row assertion
    reds."""
    art = _scan(tmp_path, {
        "src/com/a/Caller.java": (
            "package com.a;\n"
            "import com.b.Outer;\n"
            "public class Caller {\n"
            "    public void go(Outer holder) {\n"
            "        Object in = holder.new Widget(7);\n"
            "    }\n"
            "}\n"),
        "src/com/b/Outer.java": (
            "package com.b;\n"
            "public class Outer {\n"
            "    public class Widget {\n"
            "        public Widget(int n) {}\n"
            "    }\n"
            "}\n"),
    })
    assert _rows_from(art, "src/com/a/Caller.java") == [
        {"caller_unit": "src/com/a/Caller.java",
         "callee_unit": "src/com/b/Outer.java",
         "n_sites": 1, "first_site": 5, "via_symbols": ["Widget"],
         "sites_by_symbol": {"Widget": 1}}]
    assert art["coverage"]["java_expr_new_refused"] == 1


# ===========================================================================
# The static-receiver tier (the tests named test_t2_*)
# ===========================================================================

def test_t2_records_proven_where_the_unique_tier_refuses(tmp_path):
    """`Widget.render(1)` where two files declare render: the unique
    tier refuses the ambiguous method name (the engine without the
    tiers draws NOTHING on this tree), the receiver resolves through
    the caller's import and the resolved file itself declares the
    method -> one PROVEN row, via the METHOD name (the same via an
    agreeing site gets from the unique tier, which is what keeps the
    no-new-shapes plane byte-identical). Revert the receiver tier ->
    the row vanishes, red."""
    art = _scan(tmp_path, {
        "src/com/a/Caller.java": (
            "package com.a;\n"
            "import com.b.Widget;\n"
            "public class Caller {\n"
            "    public void go() {\n"
            "        Widget.render(1);\n"
            "    }\n"
            "}\n"),
        "src/com/b/Widget.java": (
            "package com.b;\n"
            "public class Widget {\n"
            "    public static void render(int n) {}\n"
            "}\n"),
        "src/com/e/Other.java": (
            "package com.e;\n"
            "public class Other {\n"
            "    public static void render(int n) {}\n"
            "}\n"),
    })
    assert _rows_from(art, "src/com/a/Caller.java") == [
        {"caller_unit": "src/com/a/Caller.java",
         "callee_unit": "src/com/b/Widget.java",
         "n_sites": 1, "first_site": 5, "via_symbols": ["render"],
         "sites_by_symbol": {"render": 1}}]


def test_t2_undeclared_falls_through_to_the_declarer(tmp_path):
    """`Child.doThing()` where Child.java declares nothing (the static
    is inherited from Parent): the receiver tier fires, the
    declares-check fails, java_static_receiver_undeclared counts, and
    the site falls through -- the unique tier draws to the true
    DECLARER Parent.java, the row the engine without the tiers already
    draws (regression), which is also what keeps the inherited-method
    disclosure sentence true. The counter does not exist without the
    tiers (red-first). Revert law: binding the receiver's own file
    instead of falling through records Child.java and deletes the
    Parent row -- red twice over."""
    art = _scan(tmp_path, {
        "src/com/lib/Parent.java": (
            "package com.lib;\n"
            "public class Parent {\n"
            "    public static void doThing() {}\n"
            "}\n"),
        "src/com/lib/Child.java": (
            "package com.lib;\n"
            "public class Child extends Parent {\n"
            "}\n"),
        "src/com/app/CallerA.java": (
            "package com.app;\n"
            "import com.lib.Child;\n"
            "public class CallerA {\n"
            "    public void go() {\n"
            "        Child.doThing();\n"
            "    }\n"
            "}\n"),
    })
    assert _row(art, "src/com/app/CallerA.java",
                "src/com/lib/Parent.java") == {
        "caller_unit": "src/com/app/CallerA.java",
        "callee_unit": "src/com/lib/Parent.java",
        "n_sites": 1, "first_site": 5, "via_symbols": ["doThing"],
        "sites_by_symbol": {"doThing": 1}}
    assert _row(art, "src/com/app/CallerA.java",
                "src/com/lib/Child.java") is None
    assert art["coverage"]["java_static_receiver_undeclared"] == 1


def test_t2_multisegment_chain_counts_only_when_the_tail_would_bind(
        tmp_path):
    """`Outer.Decoy.thing(1)` is a multi-segment receiver chain: the
    receiver tier refuses it rather than tail-matching `Decoy` to the
    imported com/b/Decoy.java (which even declares a thing method --
    the bait). The refusal counts as java_static_receiver_multisegment
    exactly because the tail WOULD have bound; a chain whose tail
    resolves to nothing (`this.owner.addPet(` on any real tree)
    prevents nothing and counts nothing, which is what keeps every
    counter zero on the reference corpus. thing is globally ambiguous,
    so nothing is drawn. The counter does not exist without the tiers
    (red-first). Revert the full-chain rule (match only the last
    segment) -> a false proven row to Decoy.java appears and the
    empty-rows assertion reds."""
    art = _scan(tmp_path, {
        "src/com/a/Caller.java": (
            "package com.a;\n"
            "import com.b.Decoy;\n"
            "public class Caller {\n"
            "    public void go() {\n"
            "        Outer.Decoy.thing(1);\n"
            "    }\n"
            "}\n"),
        "src/com/b/Decoy.java": (
            "package com.b;\n"
            "public class Decoy {\n"
            "    public static void thing(int n) {}\n"
            "}\n"),
        "src/com/e/Havoc.java": (
            "package com.e;\n"
            "public class Havoc {\n"
            "    public static void thing(int n) {}\n"
            "}\n"),
    })
    assert _rows_from(art, "src/com/a/Caller.java") == []
    assert art["coverage"]["java_static_receiver_multisegment"] == 1


def test_multisegment_refusal_leaves_a_repo_unique_site_alive(tmp_path):
    """The consume-on-refuse law on the multi-segment refusal, pinned
    with a repo-UNIQUE name so the pin is the live edge itself:
    `Outer.Decoy.thing(1)` is refused (the tail Decoy resolves through
    the import, so the refusal counts) and the site falls through --
    the unique tier keeps drawing `thing` to its repo-unique declarer
    com/b/Decoy.java exactly as the engine without the tiers does
    (regression row). Revert law: a ladder that claims the refused
    site DELETES this live row while the counter stays put -- the row
    assertion reds."""
    art = _scan(tmp_path, {
        "src/com/a/Caller.java": (
            "package com.a;\n"
            "import com.b.Decoy;\n"
            "public class Caller {\n"
            "    public void go() {\n"
            "        Outer.Decoy.thing(1);\n"
            "    }\n"
            "}\n"),
        "src/com/b/Decoy.java": (
            "package com.b;\n"
            "public class Decoy {\n"
            "    public static void thing(int n) {}\n"
            "}\n"),
    })
    assert _rows_from(art, "src/com/a/Caller.java") == [
        {"caller_unit": "src/com/a/Caller.java",
         "callee_unit": "src/com/b/Decoy.java",
         "n_sites": 1, "first_site": 5, "via_symbols": ["thing"],
         "sites_by_symbol": {"thing": 1}}]
    assert art["coverage"]["java_static_receiver_multisegment"] == 1


def test_short_receiver_type_name_is_invisible_to_the_receiver_tier(
        tmp_path):
    """The four-character floor on the receiver TYPE name:
    `Log.warning(1)` carries a three-character receiver, so the
    receiver tier never fires -- never recorded, never refused, never
    counted -- and the site falls to the name-match tier unchanged,
    which refuses the ambiguous method name: NOTHING is drawn and NO
    java counter key exists. Same emptiness without the tiers
    (regression). Revert the receiver floor -> the import binds Log, a
    proven row to com/log/Log.java appears, and a sub-floor type name
    becomes a live binding key the floor sentence denies -- red."""
    art = _scan(tmp_path, {
        "src/com/app/Caller.java": (
            "package com.app;\n"
            "import com.log.Log;\n"
            "public class Caller {\n"
            "    public void go() {\n"
            "        Log.warning(1);\n"
            "    }\n"
            "}\n"),
        "src/com/log/Log.java": (
            "package com.log;\n"
            "public class Log {\n"
            "    public static void warning(int n) {}\n"
            "}\n"),
        "src/com/e/Noise.java": (
            "package com.e;\n"
            "public class Noise {\n"
            "    public static void warning(int n) {}\n"
            "}\n"),
    })
    assert _rows_from(art, "src/com/app/Caller.java") == []
    assert not [k for k in art["coverage"]
                if k.startswith("java_") and
                k != "java_import_cross_root_held"]


def test_receiver_dot_on_the_previous_line_still_marks_a_receiver(
        tmp_path):
    """The formatting bound made honest across a line wrap: the same
    receiver call written on one line and with the dot ending the
    PREVIOUS line binds the SAME callee. The same-line site is the
    receiver tier's (Widget declares doThing); the wrapped site's own
    line is blank up to the name, so the backward scan finds the dot
    and sends it to the name-match tier -- which draws the repo-unique
    doThing to the same file. One row, two sites, no counter: the
    stale static import of com.util.Util.doThing (Util declares no
    doThing -- the bait) is never consulted for a site that has a
    receiver. Revert the backward scan -> the wrapped site reaches the
    static-import tier, java_static_import_target_missing fires, and
    the no-counter assertion reds."""
    art = _scan(tmp_path, {
        "src/com/app/Caller.java": (
            "package com.app;\n"
            "import static com.util.Util.doThing;\n"
            "import com.kit.Widget;\n"
            "public class Caller {\n"
            "    public void go() {\n"
            "        Widget.doThing(8);\n"
            "        Widget.\n"
            "            doThing(9);\n"
            "    }\n"
            "}\n"),
        "src/com/util/Util.java": (
            "package com.util;\n"
            "public class Util {\n"
            "    public static void calc(int n) {}\n"
            "}\n"),
        "src/com/kit/Widget.java": (
            "package com.kit;\n"
            "public class Widget {\n"
            "    public static void doThing(int n) {}\n"
            "}\n"),
    })
    assert _rows_from(art, "src/com/app/Caller.java") == [
        {"caller_unit": "src/com/app/Caller.java",
         "callee_unit": "src/com/kit/Widget.java",
         "n_sites": 2, "first_site": 6, "via_symbols": ["doThing"],
         "sites_by_symbol": {"doThing": 2}}]
    assert not [k for k in art["coverage"]
                if k.startswith("java_") and
                k != "java_import_cross_root_held"]


def test_wrapped_receiver_falls_to_the_name_match_tier(tmp_path):
    """A receiver wrapped onto its own line (`w` then `.render();`)
    leaves a dot-led window with no identifier chain: the site goes
    straight to the name-match tier, and in particular never to the
    static-import tier -- render IS in this caller's static-member map
    (the bait), and binding it would draw a false proven row to
    Helper.java. The name is ambiguous (Widget.java and Helper.java
    both declare render), so the name-match tier refuses it and only
    the constructor row exists. Same rows with or without the tiers
    (regression). Revert the dot guard (classify a dot-led window as a
    bare site) -> the Helper row appears, red."""
    art = _scan(tmp_path, {
        "src/com/a/Caller.java": (
            "package com.a;\n"
            "import static com.c.Helper.render;\n"
            "import com.b.Widget;\n"
            "public class Caller {\n"
            "    public void go() {\n"
            "        Widget w = new Widget(1);\n"
            "        w\n"
            "            .render();\n"
            "    }\n"
            "}\n"),
        "src/com/b/Widget.java": (
            "package com.b;\n"
            "public class Widget {\n"
            "    public Widget(int n) {}\n"
            "    public void render() {}\n"
            "}\n"),
        "src/com/c/Helper.java": (
            "package com.c;\n"
            "public class Helper {\n"
            "    public static void render() {}\n"
            "}\n"),
    })
    assert _rows_from(art, "src/com/a/Caller.java") == [
        {"caller_unit": "src/com/a/Caller.java",
         "callee_unit": "src/com/b/Widget.java",
         "n_sites": 1, "first_site": 6, "via_symbols": ["Widget"],
         "sites_by_symbol": {"Widget": 1}}]
    assert _row(art, "src/com/a/Caller.java",
                "src/com/c/Helper.java") is None


# ===========================================================================
# The static-import tier (TS)
# ===========================================================================

def test_ts_records_proven_and_counts_the_override(tmp_path):
    """A bare `compute(9)` under `import static com.c.Helper.compute;`
    where a second file also declares compute: the unique tier refuses
    the ambiguous name (the engine without the tiers draws NOTHING),
    the static-member map binds it, Helper.java declares the method ->
    one PROVEN row -- and because the unique tier would not have drawn
    this target, the divergence counts as java_static_import_overrides
    (a target that declares the member is always its own definer-map
    entry, so the counted population is exactly the ambiguous names the
    unique tier refuses -- an agreeing repo-unique site counts
    nothing). Neither the row nor the counter exists without the tiers
    (red-first). Revert the tier -> both assertions red; revert only
    the counter -> the row stays green and the counter assertion reds,
    separating the ladder from its bookkeeping."""
    art = _scan(tmp_path, {
        "src/com/a/Caller.java": (
            "package com.a;\n"
            "import static com.c.Helper.compute;\n"
            "public class Caller {\n"
            "    public void go() {\n"
            "        compute(9);\n"
            "    }\n"
            "}\n"),
        "src/com/c/Helper.java": (
            "package com.c;\n"
            "public class Helper {\n"
            "    public static int compute(int n) { return n; }\n"
            "}\n"),
        "src/com/e/Other2.java": (
            "package com.e;\n"
            "public class Other2 {\n"
            "    public static int compute(int n) { return n; }\n"
            "}\n"),
    })
    assert _rows_from(art, "src/com/a/Caller.java") == [
        {"caller_unit": "src/com/a/Caller.java",
         "callee_unit": "src/com/c/Helper.java",
         "n_sites": 1, "first_site": 5, "via_symbols": ["compute"],
         "sites_by_symbol": {"compute": 1}}]
    assert art["coverage"]["java_static_import_overrides"] == 1


def test_ts_self_clause_keeps_an_own_method_site_off_the_import(tmp_path):
    """The self clause: a bare `compute(9)` in a file that DECLARES its
    own compute method resolves to the caller itself (JLS 6.4.1
    shadowing), so the static import of com.c.Helper.compute must not
    bind it -- NOTHING is drawn and java_static_import_overrides stays
    zero. The caller's own declaration header trips the declaration
    window refusal once (the site at the header, a separate site).
    Same emptiness without the tiers (the name is ambiguous between
    the two declarers). Revert the self clause -> a false proven
    cross-file row to Helper.java appears AND the overrides counter
    fires for a correction that never happened -- both assertions
    red."""
    art = _scan(tmp_path, {
        "src/com/a/Caller.java": (
            "package com.a;\n"
            "import static com.c.Helper.compute;\n"
            "public class Caller {\n"
            "    public void go() {\n"
            "        compute(9);\n"
            "    }\n"
            "    public static int compute(int n) { return n; }\n"
            "}\n"),
        "src/com/c/Helper.java": (
            "package com.c;\n"
            "public class Helper {\n"
            "    public static int compute(int n) { return n; }\n"
            "}\n"),
    })
    assert _rows_from(art, "src/com/a/Caller.java") == []
    assert art["coverage"].get("java_static_import_overrides", 0) == 0
    assert art["coverage"]["java_declaration_window_refused"] == 1


def test_ts_stale_static_import_counts_and_the_name_match_row_survives(
        tmp_path):
    """`import static com.c.Helper.compute;` where Helper.java declares
    no compute (a stale static import): the tier fires, the
    declares-check fails, java_static_import_target_missing counts, and
    the site falls through -- the unique tier keeps drawing the bare
    `compute(5)` to the repo-unique declarer Other2.java, the row the
    engine without the tiers already draws (regression). The counter
    does not exist without the tiers (red-first). Revert law: a tier
    that records the stale target redirects the row to Helper.java and
    reds both assertions; a tier that consumes the refusal deletes the
    Other2 row."""
    art = _scan(tmp_path, {
        "src/com/a/Caller.java": (
            "package com.a;\n"
            "import static com.c.Helper.compute;\n"
            "public class Caller {\n"
            "    public void go() {\n"
            "        compute(5);\n"
            "    }\n"
            "}\n"),
        "src/com/c/Helper.java": (
            "package com.c;\n"
            "public class Helper {\n"
            "    public static int calc(int n) { return n; }\n"
            "}\n"),
        "src/com/e/Other2.java": (
            "package com.e;\n"
            "public class Other2 {\n"
            "    public static int compute(int n) { return n; }\n"
            "}\n"),
    })
    assert _rows_from(art, "src/com/a/Caller.java") == [
        {"caller_unit": "src/com/a/Caller.java",
         "callee_unit": "src/com/e/Other2.java",
         "n_sites": 1, "first_site": 5, "via_symbols": ["compute"],
         "sites_by_symbol": {"compute": 1}}]
    assert art["coverage"]["java_static_import_target_missing"] == 1


def test_ts_declaration_window_is_refused_and_counted(tmp_path):
    """A method declaration header `void compute() {` whose name sits in
    the caller's static-member map -- the exact bait for the
    static-import tier -- in a file whose stray closing brace defeats
    the span walk, so the modifier-less declaration is absent from the
    caller's own symbols and the self clause cannot save the site. The
    window (a type token directly before the name) marks the
    declaration and java_declaration_window_refused counts. The
    name-match tier keeps its own reading of the site (it reads no
    window), drawing to the repo-unique Helper.java exactly as the
    engine without the tiers does (regression). The counter does not
    exist without the tiers (red-first). Revert the window refusal ->
    the tier records the declaration header as a proven call and
    n_sites doubles, red."""
    art = _scan(tmp_path, {
        "src/com/a/Weird.java": (
            "package com.a;\n"
            "import static com.c.Helper.compute;\n"
            "public class Weird {\n"
            "    void compute() {\n"
            "    }\n"
            "}\n"
            "}\n"),
        "src/com/c/Helper.java": (
            "package com.c;\n"
            "public class Helper {\n"
            "    public static int compute(int n) { return n; }\n"
            "}\n"),
    })
    assert _rows_from(art, "src/com/a/Weird.java") == [
        {"caller_unit": "src/com/a/Weird.java",
         "callee_unit": "src/com/c/Helper.java",
         "n_sites": 1, "first_site": 4, "via_symbols": ["compute"],
         "sites_by_symbol": {"compute": 1}}]
    assert art["coverage"]["java_declaration_window_refused"] == 1


def test_ts_annotation_window_is_refused_and_counted(tmp_path):
    """An annotation use `@compute(1)` whose name sits in the caller's
    static-member map: the window's trailing `@` marks the shape and
    java_annotation_window_refused counts -- the tier never records an
    annotation as a call. The name-match tier keeps its own reading of
    the site unchanged (regression row to the repo-unique Helper.java).
    The counter does not exist without the tiers (red-first). Revert
    the `@` check -> the tier records the annotation as a proven call
    and n_sites doubles, red."""
    art = _scan(tmp_path, {
        "src/com/a/Caller.java": (
            "package com.a;\n"
            "import static com.c.Helper.compute;\n"
            "public class Caller {\n"
            "    @compute(1)\n"
            "    public void go() {}\n"
            "}\n"),
        "src/com/c/Helper.java": (
            "package com.c;\n"
            "public class Helper {\n"
            "    public static int compute(int n) { return n; }\n"
            "}\n"),
    })
    assert _rows_from(art, "src/com/a/Caller.java") == [
        {"caller_unit": "src/com/a/Caller.java",
         "callee_unit": "src/com/c/Helper.java",
         "n_sites": 1, "first_site": 4, "via_symbols": ["compute"],
         "sites_by_symbol": {"compute": 1}}]
    assert art["coverage"]["java_annotation_window_refused"] == 1


def test_static_wildcard_import_feeds_no_member_map(tmp_path):
    """`import static com.c.Helper.*;` opens a member pool the tiers
    do not model: the bare `compute(9)` reaches only the name-match
    tier, which refuses the ambiguous name, and the bare `Helper(1)`
    site (the bait: the wildcard spec's last segment is the CLASS
    name) is drawn by the name-match tier to its repo-unique declarer
    -- exactly the rows the engine without the tiers draws
    (regression), with NO java counter key at all. Revert the
    wildcard exclusion (admit the spec into the member map) -> the map
    keys the class name Helper, the bare Helper site trips the
    static-import tier, a phantom java_static_import_target_missing
    fires and the counter trio appears on a tree with no anomaly --
    the no-counter assertion reds."""
    art = _scan(tmp_path, {
        "src/com/a/Caller.java": (
            "package com.a;\n"
            "import static com.c.Helper.*;\n"
            "public class Caller {\n"
            "    public void go() {\n"
            "        compute(9);\n"
            "        Helper(1);\n"
            "    }\n"
            "}\n"),
        "src/com/c/Helper.java": (
            "package com.c;\n"
            "public class Helper {\n"
            "    public static int compute(int n) { return n; }\n"
            "}\n"),
        "src/com/e/Other2.java": (
            "package com.e;\n"
            "public class Other2 {\n"
            "    public static int compute(int n) { return n; }\n"
            "}\n"),
    })
    assert _rows_from(art, "src/com/a/Caller.java") == [
        {"caller_unit": "src/com/a/Caller.java",
         "callee_unit": "src/com/c/Helper.java",
         "n_sites": 1, "first_site": 6, "via_symbols": ["Helper"],
         "sites_by_symbol": {"Helper": 1}}]
    assert not [k for k in art["coverage"]
                if k.startswith("java_") and
                k != "java_import_cross_root_held"]


# ===========================================================================
# The namespace: precedence, collisions, scope
# ===========================================================================

def test_same_file_nested_type_suppresses_the_import(tmp_path):
    """The caller declares a member type Widget AND imports com.b.
    Widget: the same-file map takes precedence and only ever
    SUPPRESSES, so the name never binds outward and `new Widget(3)`
    draws NOTHING -- not a proven row to the imported file, not a
    self-edge. The name-match tier refuses the ambiguous name the same
    way with or without the tiers (regression emptiness). Revert the
    precedence (let the import win over the same-file map) -> a false
    proven row to com/b/Widget.java appears, red."""
    art = _scan(tmp_path, {
        "src/com/a/Caller.java": (
            "package com.a;\n"
            "import com.b.Widget;\n"
            "public class Caller {\n"
            "    static class Widget {\n"
            "        Widget() {}\n"
            "    }\n"
            "    public void go() {\n"
            "        Widget w = new Widget(3);\n"
            "    }\n"
            "}\n"),
        "src/com/b/Widget.java": (
            "package com.b;\n"
            "public class Widget {\n"
            "    public Widget(int n) {}\n"
            "}\n"),
    })
    assert _rows_from(art, "src/com/a/Caller.java") == []


def test_method_local_class_suppresses_the_import(tmp_path):
    """Suppression is subtractive-only: a class declared inside a
    method body still claims its name for the FILE's suppression set,
    so `new Widget(2)` -- even in another method, where the compiler
    would bind the import -- draws NOTHING rather than a per-file
    binding the compiler applies only per scope. The engine without
    the tiers draws NOTHING here too (the local class makes Widget
    globally ambiguous), so the emptiness holds on both sides. Revert
    the all-depths suppression set (gate file_scope on span depth) ->
    a proven row to com/b/Widget.java appears, red."""
    art = _scan(tmp_path, {
        "src/com/a/Caller.java": (
            "package com.a;\n"
            "import com.b.Widget;\n"
            "public class Caller {\n"
            "    public void maker() {\n"
            "        class Widget {\n"
            "        }\n"
            "    }\n"
            "    public void go() {\n"
            "        Widget w = new Widget(2);\n"
            "    }\n"
            "}\n"),
        "src/com/b/Widget.java": (
            "package com.b;\n"
            "public class Widget {\n"
            "    public Widget(int n) {}\n"
            "}\n"),
    })
    assert _rows_from(art, "src/com/a/Caller.java") == []


def test_method_local_class_beside_a_sibling_suppresses(tmp_path):
    """A local class in a method body, same simple name as a
    same-package sibling file: the compiler binds `new Helper()` inside
    that method to the LOCAL class, so a proven row to the sibling
    would be wrong -- the all-depths suppression set refuses the name
    and NOTHING is drawn. Red-first against a depth-gated suppression
    set: there the local name never suppresses, the sibling map binds
    it, and a false proven row to Helper.java appears -- this
    assertion reds. The engine without the tiers draws nothing (the
    local class makes Helper globally ambiguous)."""
    art = _scan(tmp_path, {
        "src/com/app/Frame.java": (
            "package com.app;\n"
            "public class Frame {\n"
            "    public void go() {\n"
            "        class Helper {\n"
            "            Helper() {}\n"
            "        }\n"
            "        Helper h = new Helper();\n"
            "    }\n"
            "}\n"),
        "src/com/app/Helper.java": (
            "package com.app;\n"
            "public class Helper {\n"
            "    public Helper() {}\n"
            "    public void ping() {}\n"
            "}\n"),
    })
    assert _rows_from(art, "src/com/app/Frame.java") == []


def test_anonymous_body_member_type_suppresses(tmp_path):
    """A member type declared inside an ANONYMOUS class body sits in an
    unnamed frame: a depth-gated suppression set drops it and the
    sibling map binds `new Helper()` to the same-package Helper.java --
    a file the compiler would never choose for the site inside the
    body. The all-depths suppression set refuses the name: NOTHING is
    drawn. Revert to the depth gate -> the false proven row appears,
    red. The engine without the tiers draws nothing (Helper is
    globally ambiguous)."""
    art = _scan(tmp_path, {
        "src/com/app/Frame2.java": (
            "package com.app;\n"
            "public class Frame2 {\n"
            "    public void go() {\n"
            "        Runnable r = new Runnable() {\n"
            "            class Helper { Helper() {} }\n"
            "            public void run() { Object o = new Helper(); }\n"
            "        };\n"
            "        r.run();\n"
            "    }\n"
            "}\n"),
        "src/com/app/Helper.java": (
            "package com.app;\n"
            "public class Helper {\n"
            "    public Helper() {}\n"
            "    public void ping() {}\n"
            "}\n"),
    })
    assert _rows_from(art, "src/com/app/Frame2.java") == []


def test_enum_constant_body_member_type_suppresses(tmp_path):
    """A type declared inside an ENUM CONSTANT's body (an anonymous
    frame) claims its name for the file: the all-depths suppression set
    refuses `new Helper()` and NOTHING is drawn, where a depth-gated
    set would hand the name to the sibling map and draw a false proven
    row to Helper.java. Revert to the depth gate -> that row appears,
    red. The engine without the tiers draws nothing (Helper is
    globally ambiguous)."""
    art = _scan(tmp_path, {
        "src/com/app/Mode2.java": (
            "package com.app;\n"
            "public enum Mode2 {\n"
            "    A {\n"
            "        class Helper {\n"
            "            Helper() {}\n"
            "        }\n"
            "        void use() {\n"
            "            Object o = new Helper();\n"
            "        }\n"
            "    };\n"
            "}\n"),
        "src/com/app/Helper.java": (
            "package com.app;\n"
            "public class Helper {\n"
            "    public Helper() {}\n"
            "}\n"),
    })
    assert _rows_from(art, "src/com/app/Mode2.java") == []


def test_annotation_led_outer_header_member_type_suppresses(tmp_path):
    """An annotation on the outer class's own header line hides that
    header from the walk's naming, so the ordinary static member type
    inside it sits in an unnamed frame -- a depth-gated suppression set
    drops the member's name and the sibling map draws a false proven
    row to the same-package Helper.java. The all-depths suppression set
    keeps every named span regardless of its enclosing frame: NOTHING
    is drawn. Revert to the depth gate -> the false row appears, red.
    The engine without the tiers draws nothing (Helper is globally
    ambiguous)."""
    art = _scan(tmp_path, {
        "src/com/app/Frame4.java": (
            "package com.app;\n"
            "@Deco public class Frame4 {\n"
            "    static class Helper { Helper() {} }\n"
            "    public void go() { Object o = new Helper(); }\n"
            "}\n"),
        "src/com/app/Helper.java": (
            "package com.app;\n"
            "public class Helper {\n"
            "    public Helper() {}\n"
            "    public void ping() {}\n"
            "}\n"),
    })
    assert _rows_from(art, "src/com/app/Frame4.java") == []


def test_nested_type_import_keys_the_last_segment(tmp_path):
    """`import com.b.Outer.Inner;` resolves by suffix-stripping to
    Outer.java, and the namespace keys the declared simple name Inner
    -- so `new Inner(1)` binds to Outer.java, whose own symbols hold
    the member type (the join reads the target's symbols). Inner is
    globally ambiguous (a decoy com/e/Inner.java), so the engine
    without the tiers draws NOTHING (red-first). Revert the
    last-segment keying (key the target's basename Outer) -> Inner is
    absent from the namespace and the row vanishes, red."""
    art = _scan(tmp_path, {
        "src/com/a/Caller.java": (
            "package com.a;\n"
            "import com.b.Outer.Inner;\n"
            "public class Caller {\n"
            "    public void go() {\n"
            "        Inner in = new Inner(1);\n"
            "    }\n"
            "}\n"),
        "src/com/b/Outer.java": (
            "package com.b;\n"
            "public class Outer {\n"
            "    public static class Inner {\n"
            "        public Inner(int n) {}\n"
            "    }\n"
            "}\n"),
        "src/com/e/Inner.java": (
            "package com.e;\n"
            "public class Inner {\n"
            "    public Inner(int n) {}\n"
            "}\n"),
    })
    assert _rows_from(art, "src/com/a/Caller.java") == [
        {"caller_unit": "src/com/a/Caller.java",
         "callee_unit": "src/com/b/Outer.java",
         "n_sites": 1, "first_site": 5, "via_symbols": ["Inner"],
         "sites_by_symbol": {"Inner": 1}}]


def test_two_imports_colliding_on_one_simple_name_drop_it(tmp_path):
    """`import com.b.Outer.Widget;` and `import com.e.Widget;` both key
    Widget: the collision DROPS the name (a tombstone that binds
    nothing and consults no weaker map), so `new Widget(1)` draws
    NOTHING -- ambiguity is dropped, never resolved by preference, and
    in particular the tombstone never falls through to the
    SAME-PACKAGE sibling com/a/Widget.java that also declares the name
    (the weaker-map half of the law, pinned by that sibling's
    presence). Same emptiness without the tiers (regression). Revert
    the drop (last-writer-wins) -> a proven row to one of the two
    imported files appears, red; revert only the no-weaker-map half
    (let a tombstoned name consult the sibling map) -> a proven row to
    the same-package sibling appears, red."""
    art = _scan(tmp_path, {
        "src/com/a/Caller.java": (
            "package com.a;\n"
            "import com.b.Outer.Widget;\n"
            "import com.e.Widget;\n"
            "public class Caller {\n"
            "    public void go() {\n"
            "        Widget w = new Widget(1);\n"
            "    }\n"
            "}\n"),
        "src/com/a/Widget.java": (
            "package com.a;\n"
            "public class Widget {\n"
            "    public Widget(int n) {}\n"
            "}\n"),
        "src/com/b/Outer.java": (
            "package com.b;\n"
            "public class Outer {\n"
            "    public static class Widget {\n"
            "        public Widget(int n) {}\n"
            "    }\n"
            "}\n"),
        "src/com/e/Widget.java": (
            "package com.e;\n"
            "public class Widget {\n"
            "    public Widget(int n) {}\n"
            "}\n"),
    })
    assert _rows_from(art, "src/com/a/Caller.java") == []


def test_single_type_import_outranks_a_same_package_sibling(tmp_path):
    """The middle rung of the precedence ladder, pinned in direct
    competition: the caller imports com.b.Widget while its
    same-package sibling com/a/Widget.java declares the same simple
    name -- the import wins and the proven row lands on the IMPORT
    target. The engine without the tiers draws NOTHING here (Widget is
    globally ambiguous), so the row is red-first. Revert the
    precedence (consult the sibling map above the import map) -> the
    row moves to com/a/Widget.java, red."""
    art = _scan(tmp_path, {
        "src/com/a/Caller.java": (
            "package com.a;\n"
            "import com.b.Widget;\n"
            "public class Caller {\n"
            "    public void go() {\n"
            "        Widget w = new Widget(1);\n"
            "    }\n"
            "}\n"),
        "src/com/a/Widget.java": (
            "package com.a;\n"
            "public class Widget {\n"
            "    public Widget(int n) {}\n"
            "}\n"),
        "src/com/b/Widget.java": (
            "package com.b;\n"
            "public class Widget {\n"
            "    public Widget(int n) {}\n"
            "}\n"),
    })
    assert _rows_from(art, "src/com/a/Caller.java") == [
        {"caller_unit": "src/com/a/Caller.java",
         "callee_unit": "src/com/b/Widget.java",
         "n_sites": 1, "first_site": 5, "via_symbols": ["Widget"],
         "sites_by_symbol": {"Widget": 1}}]


def test_sibling_nested_type_is_not_reachable_by_its_simple_name(
        tmp_path):
    """Only a sibling's TOP-LEVEL types enter the sibling map: the
    same-package Holder.java declares Inner only as a nested member
    type, which another file cannot reach by the bare simple name, so
    `new Inner(1)` draws NOTHING (the decoy com/e/Inner.java keeps the
    name globally ambiguous, so the name-match tier refuses it too --
    the same emptiness without the tiers). The positive control is
    test_same_package_sibling_binds_an_ambiguous_type beside this pin:
    a top-level sibling type DOES bind. Revert the top-level-only rule
    (admit a sibling's whole file scope) -> a false proven row to
    Holder.java appears, red."""
    art = _scan(tmp_path, {
        "src/com/a/Caller.java": (
            "package com.a;\n"
            "public class Caller {\n"
            "    public void go() {\n"
            "        Object in = new Inner(1);\n"
            "    }\n"
            "}\n"),
        "src/com/a/Holder.java": (
            "package com.a;\n"
            "public class Holder {\n"
            "    public static class Inner {\n"
            "        public Inner(int n) {}\n"
            "    }\n"
            "}\n"),
        "src/com/e/Inner.java": (
            "package com.e;\n"
            "public class Inner {\n"
            "    public Inner(int n) {}\n"
            "}\n"),
    })
    assert _rows_from(art, "src/com/a/Caller.java") == []


def test_same_package_sibling_binds_an_ambiguous_type(tmp_path):
    """No import at all: the caller's same-package sibling declares
    Sibling, a different-package file declares it too (globally
    ambiguous, so the engine without the tiers draws NOTHING), and the
    sibling map resolves it -> one PROVEN row (red-first). Revert the
    same-package map -> the row vanishes, red."""
    art = _scan(tmp_path, {
        "src/com/a/Caller.java": (
            "package com.a;\n"
            "public class Caller {\n"
            "    public void go() {\n"
            "        Sibling s = new Sibling(1);\n"
            "    }\n"
            "}\n"),
        "src/com/a/Sibling.java": (
            "package com.a;\n"
            "public class Sibling {\n"
            "    public Sibling(int n) {}\n"
            "}\n"),
        "src/com/x/Sibling.java": (
            "package com.x;\n"
            "public class Sibling {\n"
            "    public Sibling(int n) {}\n"
            "}\n"),
    })
    assert _rows_from(art, "src/com/a/Caller.java") == [
        {"caller_unit": "src/com/a/Caller.java",
         "callee_unit": "src/com/a/Sibling.java",
         "n_sites": 1, "first_site": 4, "via_symbols": ["Sibling"],
         "sites_by_symbol": {"Sibling": 1}}]


def test_same_package_across_roots_is_not_a_sibling(tmp_path):
    """A main-root caller and a test-root file share package com.p:
    the sibling map is root-scoped, so the cross-root TestSide never
    enters the namespace and `new TestSide(1)` draws NOTHING (the name
    is globally ambiguous, refused by the name-match tier either way --
    regression emptiness). Revert the root clause -> a false proven row
    to the test-root file appears, red."""
    art = _scan(tmp_path, {
        "src/main/java/com/p/Caller.java": (
            "package com.p;\n"
            "public class Caller {\n"
            "    public void go() {\n"
            "        TestSide t = new TestSide(1);\n"
            "    }\n"
            "}\n"),
        "src/test/java/com/p/TestSide.java": (
            "package com.p;\n"
            "public class TestSide {\n"
            "    public TestSide(int n) {}\n"
            "}\n"),
        "src/main/java/com/q/TestSide.java": (
            "package com.q;\n"
            "public class TestSide {\n"
            "    public TestSide(int n) {}\n"
            "}\n"),
    })
    assert _rows_from(art, "src/main/java/com/p/Caller.java") == []


def test_misfiled_same_package_files_are_not_siblings(tmp_path):
    """Two files declaring `package com.app` in directories that
    contradict the package path derive NO root -- no position evidence
    -- so they form no sibling group and `new Widget(1)` draws NOTHING
    (the rooted decoy keeps Widget globally ambiguous, so the
    name-match tier refuses it either way -- the same emptiness the
    engine without the tiers has). Revert the rootless-group refusal
    (let own_root None act as a group key value) -> every misfiled
    file becomes a sibling of every other one and a false proven row
    between the two unrelated trees appears, red."""
    art = _scan(tmp_path, {
        "srcA/weird/Frame.java": (
            "package com.app;\n"
            "public class Frame {\n"
            "    public void go() {\n"
            "        Object o = new Widget(1);\n"
            "    }\n"
            "}\n"),
        "srcB/elsewhere/Widget.java": (
            "package com.app;\n"
            "public class Widget {\n"
            "    public Widget(int n) {}\n"
            "}\n"),
        "src/com/decoy/Widget.java": (
            "package com.decoy;\n"
            "public class Widget {\n"
            "    public Widget(int n) {}\n"
            "}\n"),
    })
    assert _rows_from(art, "srcA/weird/Frame.java") == []


def test_default_package_files_in_different_dirs_are_not_siblings(
        tmp_path):
    """Two default-package files in unrelated directories both derive
    no root: they form no sibling group, so `new Gizmo(3)` draws
    NOTHING (the decoy keeps Gizmo globally ambiguous, so the
    name-match tier refuses it either way -- the same emptiness the
    engine without the tiers has). Revert the rootless-group refusal
    -> every default-package file becomes a sibling of every other one
    and a false proven row appears, red."""
    art = _scan(tmp_path, {
        "a/Loose2.java": (
            "public class Loose2 {\n"
            "    public void go() {\n"
            "        Object o = new Gizmo(3);\n"
            "    }\n"
            "}\n"),
        "b/Gizmo.java": (
            "public class Gizmo {\n"
            "    public Gizmo(int n) {}\n"
            "}\n"),
        "src/com/decoy2/Gizmo.java": (
            "package com.decoy2;\n"
            "public class Gizmo {\n"
            "    public Gizmo(int n) {}\n"
            "}\n"),
    })
    assert _rows_from(art, "a/Loose2.java") == []


def test_default_package_caller_gets_no_cross_language_siblings(tmp_path):
    """A default-package java caller beside a JSP whose scriptlet
    declares the same type name as a genuine TOP-LEVEL class (`public
    class PageThing {` at line start, brace-balanced -- the shape that
    really enters a sibling map's top_level set): the lang gate keeps
    every non-java file out of the sibling groups BEFORE the package
    fact is read, and the rootless-group refusal independently refuses
    the caller's default-package group -- so `new PageThing(1)` draws
    NOTHING (PageThing is ambiguous between the JSP and a java decoy
    -- refused by the name-match tier either way, regression
    emptiness). Revert law, stated as the mutation shows it: widening
    the lang gate ALONE leaves this green (the rootless-group refusal
    still blocks the group); widening the lang gate AND reverting the
    rootless-group refusal together -> a false proven row from a .java
    caller to a .jsp file appears, red."""
    art = _scan(tmp_path, {
        "Loose.java": (
            "public class Loose {\n"
            "    public void go() {\n"
            "        PageThing p = new PageThing(1);\n"
            "    }\n"
            "}\n"),
        "web/page.jsp": (
            "<%@ page language=\"java\" %>\n"
            "<%!\n"
            "public class PageThing {\n"
            "    public PageThing(int n) {}\n"
            "}\n"
            "%>\n"),
        "src/com/e/PageThing.java": (
            "package com.e;\n"
            "public class PageThing {\n"
            "    public PageThing(int n) {}\n"
            "}\n"),
    })
    assert _rows_from(art, "Loose.java") == []
    assert _row(art, "Loose.java", "web/page.jsp") is None


def test_held_import_contributes_no_namespace_entry(tmp_path):
    """A cross-root import is HELD by the include lane; the namespace
    reuses the same resolver, so held is held here too: TestUtil never
    enters the namespace and `new TestUtil(1)` draws NOTHING (the name
    is globally ambiguous -- regression emptiness). The include row's
    own held reason proves the held tier actually fired on this tree.
    Revert (let a held import feed the namespace) -> a proven row to
    the test-root file appears, red."""
    art = _scan(tmp_path, {
        "src/main/java/com/p/Caller.java": (
            "package com.p;\n"
            "import com.q.TestUtil;\n"
            "public class Caller {\n"
            "    public void go() {\n"
            "        TestUtil t = new TestUtil(1);\n"
            "    }\n"
            "}\n"),
        "src/test/java/com/q/TestUtil.java": (
            "package com.q;\n"
            "public class TestUtil {\n"
            "    public TestUtil(int n) {}\n"
            "}\n"),
        "src/main/java/com/r/TestUtil.java": (
            "package com.r;\n"
            "public class TestUtil {\n"
            "    public TestUtil(int n) {}\n"
            "}\n"),
    })
    assert _rows_from(art, "src/main/java/com/p/Caller.java") == []
    held = [r for r in art["includes"]
            if r["src_file"] == "src/main/java/com/p/Caller.java"]
    assert len(held) == 1
    assert held[0]["resolved"] is False
    assert held[0]["unresolved_reason"] == "cross_root_import_held"


# ===========================================================================
# The no-new-shapes byte-identity golden
# ===========================================================================

# The exact calls plane the engine WITHOUT the tiers emits on the
# fixture tree below -- captured from that engine on this tree, then
# frozen here as a literal. The tree holds an agreeing constructor site
# (new Alpha()), an agreeing static-receiver site (Alpha.alphaRun()), a
# self bare call (betaHelp()), an ambiguous bare call (dupThing()), a
# cross-package unique-name call with no import (Delta's
# Alpha.alphaRun()), and a JSP caller -- every shape the tiers either
# record identically, refuse, or never see.
_NO_NEW_SHAPES_GOLDEN = [
    {"caller_unit": "src/com/g/Beta.java",
     "callee_unit": "src/com/g/Alpha.java",
     "n_sites": 2, "first_site": 4, "via_symbols": ["Alpha", "alphaRun"],
     "sites_by_symbol": {"Alpha": 1, "alphaRun": 1}},
    {"caller_unit": "src/com/h/Delta.java",
     "callee_unit": "src/com/g/Alpha.java",
     "n_sites": 1, "first_site": 5, "via_symbols": ["alphaRun"],
     "sites_by_symbol": {"alphaRun": 1}},
    {"caller_unit": "web/page.jsp",
     "callee_unit": "src/com/g/Alpha.java",
     "n_sites": 1, "first_site": 2, "via_symbols": ["alphaRun"],
     "sites_by_symbol": {"alphaRun": 1}},
    {"caller_unit": "web/page.jsp",
     "callee_unit": "src/com/g/Beta.java",
     "n_sites": 1, "first_site": 3, "via_symbols": ["betaHelp"],
     "sites_by_symbol": {"betaHelp": 1}},
]


def test_no_new_shapes_calls_plane_is_byte_identical(tmp_path):
    """The tiers' central guarantee in miniature: on a tree with
    no shape only the new tiers can bind, the calls plane is
    byte-identical to the engine without the tiers -- the golden above
    IS that engine's own output on this tree, frozen as a literal, and
    the comparison runs over the serialized bytes. The agreeing
    constructor and receiver sites are claimed by the tiers and
    recorded with the same target, via and line the name-match tier
    recorded; the ambiguous, self and JSP sites are untouched. Every
    tier counter is zero or absent. Revert law: a tier recording a
    different via (the receiver type for a method site), a
    double-recorded site (n_sites moves), or a mis-counted refusal
    moves a byte and reds this."""
    art = _scan(tmp_path, {
        "src/com/g/Alpha.java": (
            "package com.g;\n"
            "public class Alpha {\n"
            "    public Alpha() {}\n"
            "    public static void alphaRun() {}\n"
            "}\n"),
        "src/com/g/Beta.java": (
            "package com.g;\n"
            "public class Beta {\n"
            "    public void betaGo() {\n"
            "        Alpha a = new Alpha();\n"
            "        Alpha.alphaRun();\n"
            "        betaHelp();\n"
            "        dupThing();\n"
            "    }\n"
            "    public void betaHelp() {}\n"
            "}\n"),
        "src/com/g/Gamma.java": (
            "package com.g;\n"
            "public class Gamma {\n"
            "    public static void dupThing() {}\n"
            "}\n"),
        "src/com/h/Delta.java": (
            "package com.h;\n"
            "public class Delta {\n"
            "    public static void dupThing() {}\n"
            "    public void deltaGo() {\n"
            "        Alpha.alphaRun();\n"
            "    }\n"
            "}\n"),
        "web/page.jsp": (
            "<%@ page language=\"java\" %>\n"
            "<%! void pageHelper() { alphaRun(); } %>\n"
            "<% betaHelp(); %>\n"),
    })
    got = json.dumps(art["calls"], sort_keys=True)
    want = json.dumps(_NO_NEW_SHAPES_GOLDEN, sort_keys=True)
    assert got == want
    for token in ("java_ctor_target_missing",
                  "java_ctor_qualified_unresolved",
                  "java_expr_new_refused",
                  "java_static_receiver_undeclared",
                  "java_static_receiver_multisegment",
                  "java_static_import_overrides",
                  "java_static_import_target_missing",
                  "java_declaration_window_refused",
                  "java_annotation_window_refused"):
        assert art["coverage"].get(token, 0) == 0
    assert "java_call_counter_samples" not in art["coverage"]
    assert "java_call_counter_files" not in art["coverage"]
    assert "java_call_counter_samples_omitted" not in art["coverage"]


# ===========================================================================
# The counter attribution trio
# ===========================================================================

def test_counter_samples_trio_caps_and_states_the_remainder(tmp_path):
    """Six callers each trip one qualified-new refusal: the flat token
    key carries the true event total (6), java_call_counter_samples is
    the SORTED head capped at five, java_call_counter_files the true
    attributed-file tally, and the _omitted key states exactly what the
    cap cut. None of the four keys exists without the tiers
    (red-first). Revert the cap-states-its-remainder idiom (emit the
    whole list, or drop the tally) -> the corresponding assertion
    reds."""
    tree = {}
    for i in range(1, 7):
        tree["src/com/a/Caller%d.java" % i] = (
            "package com.a;\n"
            "public class Caller%d {\n"
            "    public void go() {\n"
            "        Object w = new com.nowhere.Thing%d(1);\n"
            "    }\n"
            "}\n" % (i, i))
    art = _scan(tmp_path, tree)
    cov = art["coverage"]
    assert cov["java_ctor_qualified_unresolved"] == 6
    assert cov["java_call_counter_files"] == 6
    assert cov["java_call_counter_samples"] == [
        "src/com/a/Caller1.java", "src/com/a/Caller2.java",
        "src/com/a/Caller3.java", "src/com/a/Caller4.java",
        "src/com/a/Caller5.java"]
    assert cov["java_call_counter_samples"] == sorted(
        cov["java_call_counter_samples"])
    assert cov["java_call_counter_samples_omitted"] == 1


def test_build_call_graph_mutates_the_coverage_out_dict_in_place(tmp_path):
    """The threading contract: build_call_graph fills the caller-owned
    java_coverage_out dict with "counters" (token -> count) and "files"
    (attributed caller uids) -- the same in-place idiom the includes
    lane's coverage_out uses -- and a caller passing nothing is
    unaffected. Reached through the real artifact builders for the
    inputs (the fixture law), then one direct call to the real
    build_call_graph. Revert the out-param (return-only, or a renamed
    key) -> the dict stays empty, red."""
    root = tmp_path / "repo"
    (root / "src/com/a").mkdir(parents=True)
    (root / "src/com/c").mkdir(parents=True)
    (root / "src/com/a/Caller.java").write_text(
        "package com.a;\n"
        "import static com.c.Helper.compute;\n"
        "public class Caller {\n"
        "    public void go() {\n"
        "        compute(5);\n"
        "    }\n"
        "}\n", encoding="utf-8", newline="\n")
    (root / "src/com/c/Helper.java").write_text(
        "package com.c;\n"
        "public class Helper {\n"
        "    public static int calc(int n) { return n; }\n"
        "}\n", encoding="utf-8", newline="\n")
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    sym_art = symbols.build_symbols_artifact(root, inv["manifest"], cfg)
    out: dict = {}
    edges.build_call_graph(root, sym_art["files"], 40,
                           java_coverage_out=out)
    assert out["counters"] == {"java_static_import_target_missing": 1}
    assert out["files"] == {"src/com/a/Caller.java"}


# ===========================================================================
# The sentence blocks
# ===========================================================================

def test_call_blind_anchor_is_preserved_and_the_remainder_is_lang_clean(
        tmp_path):
    """The registry's substring anchor must survive byte-for-byte at
    the sentence's opening, and everything AFTER the anchor must carry
    no standalone JSP or Java word: the graph page's no-edges note
    renders this sentence raw on runs of any language mix, and the
    render law strips only the anchor before checking those words --
    the tier detail lives in JAVA_CALL_TIER_SENTENCES instead. Reword
    the anchored opening -> the startswith reds and the registry's
    note would silently vanish from every page; move a standalone
    Java/JSP word back after the anchor -> the word-boundary
    assertions red (the render-law pin over a real java-free graph
    page reds with them, product-side)."""
    import re
    s = edges.CALL_GRAPH_BLIND_SENTENCE
    assert s.startswith("call sites are read for the JSP/Java namespace")
    assert "(name-match only)" not in s
    remainder = s[len("call sites are read for the JSP/Java namespace"):]
    assert not re.search(r"\bJSP\b", remainder)
    assert not re.search(r"\bJava\b", remainder)
    assert not re.search(r"\bweb\.xml\b", remainder)


def test_six_java_tier_sentences_enter_the_blind_list(tmp_path):
    """The six disclosure sentences ride coverage.blind on every scan,
    each carrying the standalone word Java so the library page's
    language filter can drop them on a run with no java unit: the
    cross-lane asymmetry, the inherited-method declarer, the
    anonymous-class meaning, the wrapped-receiver formatting bound,
    the four-character floor, and the tier-naming sentence (kept here,
    not in CALL_GRAPH_BLIND_SENTENCE's parenthetical, which must stay
    language-word-free after its anchor). Revert any sentence (or its
    Java word) -> the membership or word-boundary assertion reds."""
    import re
    art = _scan(tmp_path, {"src/com/g/Alpha.java": (
        "package com.g;\n"
        "public class Alpha {\n"
        "    public Alpha() {}\n"
        "}\n")})
    blind = art["coverage"]["blind"]
    assert len(edges.JAVA_CALL_TIER_SENTENCES) == 6
    for sentence in edges.JAVA_CALL_TIER_SENTENCES:
        assert sentence in blind
        assert re.search(r"\bJava\b", sentence)
        for banned in ("'", '"', "&", "<", ">"):
            assert banned not in sentence
    joined = " ".join(edges.JAVA_CALL_TIER_SENTENCES)
    assert "refused outright, never narrowed per caller" in joined
    assert "binds to the file that declares it" in joined
    assert "no method in that file is invoked" in joined
    assert "line break" in joined
    assert "under four characters are invisible" in joined
    assert "three exact-evidence tiers" in joined
    assert "for JSP, name-match only" in joined
    assert "single-static import" in joined
    assert "every refusal is counted" in joined
