"""DOES THE ENGINE MINT WHAT THE SWIFT DESIGN SAYS IT MINTS?

THE GAP THIS EXISTS TO CLOSE: fixtures, mutations and invariants can all check
THAT THE SPEC DOES WHAT THE SPEC DOES without ever pointing at the design the
spec implements. A design and an implementation agreeing with each other is
something only a check against the design's own list can establish.

==============================
THIS IS ONE HALF OF A CHECK THAT WAS DELIBERATELY SPLIT
==============================
The design's mint list has TWO readings, and comparing them is how a reword that
changes the SET gets caught instead of silently adopted:

  A. PARSED from the design document's own sentence -- catches the literal
     drifting from the document.
  B. DECLARED as a literal -- catches the document moving without the checker.

ONLY (B) CAN LIVE HERE. The design document is not in this repository, and
pointing a repo test at a path outside it is a dependency that breaks the first
time the tree moves. So (A) is a separate check run when the design changes;
(B) travels, and runs in every suite.

WHAT THAT COSTS, stated rather than left for a reader to infer: this file cannot
detect the design document being reworded. It detects the ENGINE drifting from
the agreed set. Those are different jobs and only the second one belongs in a
suite that runs on every commit.

THE LITERAL BELOW IS THEREFORE LOAD-BEARING and its sync with the design
document's mint list is verified by the separate half, not here.
"""
import pytest

from ambitgraph import symbols as sym


# (B) THE DECLARED LITERAL, from the design document's mint list. "property" is the design's
# kind for a COMPUTED property.
DECLARED_MINTED = {
    "func", "class", "struct", "enum", "protocol", "extension", "actor",
    "typealias", "init", "deinit", "subscript", "property",
}

DECLARED_HELD_COUNTERS = {
    "swift_enum_cases_held",
    "swift_stored_properties_held",
}


def _kinds_for(src):
    sym.SWIFT_HELD_COUNTS.clear()
    try:
        return {r["kind"] for r in sym.extract_swift_symbols(src)}
    finally:
        sym.SWIFT_HELD_COUNTS.clear()


# One minimal declaration per designed kind, so conformance is asked
# BEHAVIOURALLY. Asking it by reading the keyword alternation out of the compiled
# regex goes wrong in two ways: by matching the first regex that RESEMBLES its
# target (which can report eight missing kinds when the true number is one), and
# by grepping for the words "computed"/"stored" to test a structural property --
# a check that fails a PERFECT implementation. Running the extractor and reading
# the row cannot make either mistake.
MINIMAL = {
    "actor":     "public actor W {\n    func run() {}\n}\n",
    "class":     "public class C {\n}\n",
    "struct":    "public struct S {\n}\n",
    "enum":      "public enum E {\n}\n",
    "protocol":  "public protocol P {\n}\n",
    "extension": "public extension S {\n}\n",
    "func":      "public func f() {\n}\n",
    "init":      "class C {\n    init() {}\n}\n",
    "deinit":    "class C {\n    deinit {}\n}\n",
    "subscript": "struct S {\n    subscript(i: Int) -> Int { return i }\n}\n",
    "typealias": "public typealias H = (Int) -> Void\n",
    "property":  "struct S {\n    var computed: Int { return 1 }\n}\n",
}


def test_the_fixture_set_covers_every_declared_kind():
    """The coverage trap, one level up: a conformance check that silently
    tests eleven of twelve kinds reports conformance for the twelfth.

    This is the guard on the guard -- if a kind is added to DECLARED_MINTED and
    no fixture is written for it, this fails rather than the coverage quietly
    shrinking.
    """
    assert set(MINIMAL) == DECLARED_MINTED, (
        "fixture set and declared set disagree: only-in-fixtures %s, "
        "only-in-declared %s"
        % (sorted(set(MINIMAL) - DECLARED_MINTED),
           sorted(DECLARED_MINTED - set(MINIMAL))))


@pytest.mark.parametrize("kind", sorted(DECLARED_MINTED))
def test_the_engine_mints_every_kind_the_design_mints(kind):
    assert kind in _kinds_for(MINIMAL[kind]), (
        "the ratified design mints `%s` and the engine produced no such row"
        % kind)


def test_a_stored_property_mints_nothing():
    """THE DESIGN'S ONE REAL KIND JUDGEMENT, in the design's own words: stored
    properties are counted separately "so the property number a reader sees is
    never silently half of two different facts."

    Enforced BY CONSTRUCTION rather than by a rule anyone wrote -- a frame
    requires a brace, a computed property has one and a stored property does not.
    So the honest test is the behaviour, never a grep for the words
    "computed"/"stored", which would report the split missing on an
    implementation that enforces it perfectly.
    """
    rows = sym.extract_swift_symbols("struct S {\n    var x: Int = 0\n}\n")
    assert [r for r in rows if r["name"] == "x"] == [], (
        "a stored property produced a row; the property number is now silently "
        "half of two different facts -- the exact outcome the design names")


def test_a_computed_property_uses_the_designs_word():
    rows = sym.extract_swift_symbols("struct S {\n    var x: Int { return 1 }\n}\n")
    kinds = [r["kind"] for r in rows if r["name"] == "x"]
    assert kinds == ["property"], (
        "computed properties emit %r; the ratified design says \"property\". A "
        "ratified design's deliberate vocabulary outranks an implementation's "
        "incidental one." % kinds)


@pytest.mark.parametrize("counter", sorted(DECLARED_HELD_COUNTERS))
def test_every_counter_the_design_names_actually_counts(counter):
    """Named AND non-zero on input that should trip it.

    Existence is not the property that matters. A counter can exist, be named
    in the LangSpec's `disclosure_ref`, and read ZERO on every corpus because the
    counts leave through a return value the dispatch never reads. An exclusion
    whose counter is present and permanently zero is MORE misleading than one
    with no counter at all, because the zero reads as a measurement.
    """
    src = ("public enum E {\n    case a\n    case b\n}\n"
           "struct S {\n    var stored: Int = 0\n}\n")
    sym.SWIFT_HELD_COUNTS.clear()
    try:
        sym.extract_swift_symbols(src)
        assert sym.SWIFT_HELD_COUNTS.get(counter, 0) > 0, (
            "%s is named by the design and reads %r on input that should trip "
            "it" % (counter, sym.SWIFT_HELD_COUNTS.get(counter)))
    finally:
        sym.SWIFT_HELD_COUNTS.clear()


def test_the_dispatch_entry_and_its_declaration_agree():
    """The dict is a bare bracket lookup with no fallback, so a declaration and
    its dispatch out of step is a KeyError on a real file rather than a
    degradation. The repo's own admission invariant asserts this in both
    directions for every language; this asserts it for Swift at the point a
    reader of this file would look for it."""
    assert sym._EXTRACTORS["swift"] is sym.extract_swift_symbols
