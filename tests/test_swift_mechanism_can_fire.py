"""FOR EVERY KIND THE DESIGN MINTS: PROVE THE MECHANISM CAN FIRE.

WHY THIS IS GENERAL RATHER THAN ONE ACTOR FIXTURE. The ratified corpus contains
ZERO `actor` declarations, so the extractor's actor support is backed by nothing:
"the mechanism exists and found nothing" and "the corpus has none" are two
readings and a census cannot tell them apart. What tells them apart is a
synthetic fixture proving it CAN fire, falsifiable at one.

Writing that as one actor case would leave the NEXT zero-occurrence kind exactly
where actor was. So this asks the question of EVERY kind the design mints: hand
the extractor a minimal declaration and require a row back. A kind the corpus
happens to exercise passes trivially; a kind it does not is the whole point, and
neither is treated specially.

AND EVERY FIXTURE CARRIES ITS REVERT. A fixture that passes on intact code and
would also pass on broken code is documentation. For each kind the mechanism is
removed from the extractor's reach and the row must vanish -- so each fixture is
proven able to fail individually, not as a suite.

THREE PROPERTIES OF THE PYTEST FORM:

  1. EVERY CHECK IS A PYTEST FUNCTION -- a script that runs its checks from
     `main()` defines zero `test*` functions, so pytest would collect it as zero
     tests and report it as passing.
  2. THE REVERTS USE `monkeypatch`. They rebind attributes ON THE ENGINE MODULE;
     one left in place would poison every later test in the interpreter, and a
     hand-written restore check can be a placebo that compares a freshly
     computed value TO ITSELF and cannot fire on any input.
  3. IT DRIVES THE DISPATCH ENTRY POINT, so the kinds are proven to arrive
     through the seam production actually uses.
"""
import re

import pytest

from ambitgraph import symbols as sym


# One minimal declaration per kind the design mints: the SMALLEST legal Swift
# that should produce exactly one row of that kind.
MINIMAL = {
    "actor":     "public actor Worker {\n    func run() {}\n}\n",
    "class":     "public class C {\n}\n",
    "struct":    "public struct S {\n}\n",
    "enum":      "public enum E {\n}\n",
    "protocol":  "public protocol P {\n}\n",
    "extension": "public extension S {\n}\n",
    "func":      "public func f() {\n}\n",
    "init":      "class C {\n    init() {}\n}\n",
    "deinit":    "class C {\n    deinit {}\n}\n",
    "subscript": "struct S {\n    subscript(i: Int) -> Int { return i }\n}\n",
    "typealias": "public typealias Handler = (Int) -> Void\n",
    "property":  "struct S {\n    var computed: Int { return 1 }\n}\n",
}


def _kinds_in(src):
    sym.SWIFT_HELD_COUNTS.clear()
    try:
        return {r["kind"] for r in sym.extract_swift_symbols(src)}
    finally:
        sym.SWIFT_HELD_COUNTS.clear()


@pytest.mark.parametrize("kind", sorted(MINIMAL))
def test_every_minted_kind_fires_on_a_minimal_declaration(kind):
    got = _kinds_in(MINIMAL[kind])
    assert kind in got, (
        "`%s` produced no row of its own kind (got %s). For a kind the corpus "
        "also lacks, this is the difference between 'the corpus has none' and "
        "'the extractor cannot see one' -- and a census can never tell those "
        "apart." % (kind, sorted(got) or "nothing"))


# The kinds reachable by editing `_SWIFT_HEAD_DECL`'s keyword alternation.
# `property` and `typealias` are NOT: one comes from a `var` with a body and the
# other from its own recognizer, so each gets the revert that names its real
# mechanism rather than a fudged one.
ALTERNATION_KINDS = sorted(set(MINIMAL) - {"property", "typealias"})


@pytest.mark.parametrize("kind", ALTERNATION_KINDS)
def test_each_kind_vanishes_when_its_keyword_is_removed(monkeypatch, kind):
    """Removing a keyword from the alternation is the edit that would silently
    drop that kind. A fixture that stays green through it was not testing what
    its name says."""
    original = sym._SWIFT_HEAD_DECL
    pattern = original.pattern.replace("%s|" % kind, "", 1)
    if pattern == original.pattern:
        pattern = original.pattern.replace("|%s" % kind, "", 1)
    assert pattern != original.pattern, (
        "`%s` is not in the alternation, so this revert edits nothing and "
        "proves nothing -- the mechanism moved and this test must be rewritten "
        "rather than left passing" % kind)

    monkeypatch.setattr(sym, "_SWIFT_HEAD_DECL", re.compile(pattern))
    assert kind not in _kinds_in(MINIMAL[kind]), (
        "`%s` survives the removal of its own keyword, so its fixture proves "
        "nothing" % kind)


def test_typealias_vanishes_when_its_recognizer_is_removed(monkeypatch):
    """`typealias` has no brace, so the frame walk cannot see it at all -- it is
    minted by a line recognizer. 39 of them across 18 corpus files produced zero
    rows before that recognizer existed: not a bug in the walk, a shape the walk
    does not cover."""
    monkeypatch.setattr(sym, "_SWIFT_TYPEALIAS", re.compile(r"(?!x)x"))
    assert "typealias" not in _kinds_in(MINIMAL["typealias"])


def test_the_computed_property_kind_is_the_designs_word(monkeypatch):
    """The design says `property`; the spec emitted `var`. A ratified design's
    deliberate vocabulary outranks an implementation's incidental one -- and two
    numbers under one name is what a reader later has to reconcile."""
    assert sym.SWIFT_COMPUTED_PROPERTY_KIND == "property"
    monkeypatch.setattr(sym, "SWIFT_COMPUTED_PROPERTY_KIND", "var")
    assert "property" not in _kinds_in(MINIMAL["property"])


def test_the_reverts_left_nothing_rebound():
    """Measured against live behaviour after the mutation tests have run.

    `monkeypatch` undoes them, but an audit that trusted that without checking
    would be the placebo class -- a restore check that compares a freshly
    computed value TO ITSELF is False on every possible input, even inside a
    file whose entire job is proving fixtures can fail.
    """
    for kind in sorted(MINIMAL):
        assert kind in _kinds_in(MINIMAL[kind]), (
            "`%s` no longer fires after the revert tests -- an attribute was "
            "left rebound and every later test in this interpreter is running "
            "against a mutated engine" % kind)
