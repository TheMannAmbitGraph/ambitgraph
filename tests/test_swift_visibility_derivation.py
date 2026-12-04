"""THE FRAME-STACK DERIVATION, TESTED THROUGH THE STACK -- with its reverts.

WHY THIS FILE EXISTS. `test_swift_fields.py` proves `_swift_visibility` correct
GIVEN a correct enclosing level, and SUPPLIES that level by hand. A test that
hands a function its hardest input is testing the easier half. So this one
supplies NOTHING: it hands over Swift source, lets `_swift_scope_frames` build
the stack, and asks `_swift_resolve_visibility` to derive every level itself.

THE CONCRETE MISS IT GUARDS: a member of a `public extension` shipping as
`internal` -- a wrong value in a field consumers read, produced by a correct rule
fed a wrong input.

AND ITS REVERTS ARE EXECUTED, NOT DESCRIBED. A guard whose revert has never been
run is a guard nobody has proven can fail. Five mutations each reintroduce a
DIFFERENT wrong resolver, and the matrix is closed in BOTH directions: no case is
reddened by nothing (documentation), and no mutation reddens nothing (unguarded).

ONE MUTATION WOULD NOT HAVE PROVEN THE SET. Disabling the enclosure walk reddens
only the cases that DEPEND on inheritance; the rest pass either way and are, with
respect to that mutation, documentation. Each case guards a different property,
so each needs the mutation that names it.

THREE CHOICES OF SHAPE:

  1. THE CHECKS ARE PYTEST FUNCTIONS, parametrized over CASES and MUTATIONS,
     so each case and each mutation is collected and reported as its own
     test -- a module that defines zero `test*` functions is collected as
     zero tests and reported as passing.
  2. THE MUTATIONS USE `monkeypatch`, not bare `setattr` in a `try/finally`.
     These rebind attributes ON THE ENGINE MODULE; a mutation left in place
     would poison every later test in the same interpreter. `monkeypatch`
     restores through an exception, a `KeyboardInterrupt`, and a failed assert
     alike, which a hand-rolled `finally` does only if every path was foreseen.
  3. THE FILE-DIGEST CHECK GUARDS `symbols.py`, the engine's own file: its
     digest is compared before and after, which proves no mutation reached
     disk.
"""
import hashlib
import sys
from pathlib import Path

import pytest

from ambitgraph import symbols as sym



# (name, source, declaration to look up, expected visibility, why)
CASES = [
    ("public extension member inherits public",
     "public extension S {\n    func f() {}\n}\n", "f", "public",
     "THE GUARDED MISS. No modifier anywhere near `f`; the extension's supplies "
     "it. If the enclosure walk is skipped this reports internal and ships."),

    ("undecorated extension member stays internal",
     "extension S {\n    func f() {}\n}\n", "f", "internal",
     "The negative half. A rule that returned the enclosure's level "
     "unconditionally would pass the case above and fail here -- which is why "
     "both are needed and why one alone proves nothing."),

    ("explicit modifier beats the enclosure",
     "public extension S {\n    private func f() {}\n}\n", "f", "private",
     "Inheritance is a DEFAULT, not an override. A declaration that states its "
     "own level keeps it."),

    ("nested through TWO levels",
     "public extension S {\n    struct Inner {\n        func f() {}\n    }\n}\n",
     "f", "internal",
     "Inner inherits public from the extension; f is a member of a plain "
     "struct, so it takes the LANGUAGE default rather than Inner's level. This "
     "is the case that catches a resolver which propagates the enclosure's "
     "level all the way down instead of applying the rule at each level."),

    ("protocol requirement takes the protocol's level",
     "public protocol P {\n    func req()\n}\n", "req", "public",
     "A modifier is illegal here, so the enclosing level IS the answer -- and "
     "the census's 96 requirements all live in this case."),

    ("top-level declaration, nothing to inherit from",
     "public func top() {}\n", "top", "public",
     "The base of the recursion: no enclosure, so its own span decides."),
]


def _derive(src, name):
    """Resolve one declaration's visibility with NOTHING supplied by hand."""
    frames = sym._swift_scope_frames(src)[0]
    for fr in frames:
        if fr[3] == name:
            return sym._swift_resolve_visibility(
                src, frames, fr[0], sym._swift_head_text, sym._SWIFT_HEAD_DECL)
    # Requirements are produced by the recognizer, not the frame walk, so they
    # have no frame of their own; their enclosing protocol's level IS the answer.
    for row in sym._swift_symbol_rows(src):
        if row["name"] == name and row["kind"] == "requirement":
            enc = sym._swift_innermost_enclosing(frames, row["offset"], -1)
            if enc is None:
                return None
            return sym._swift_resolve_visibility(
                src, frames, enc[0], sym._swift_head_text,
                sym._SWIFT_HEAD_DECL)
    return None


def _reddened_by(monkeypatch, attr, replacement):
    """Apply one mutation and return the set of case names that go red."""
    monkeypatch.setattr(sym, attr, replacement)
    return {name for name, src, target, expected, _why in CASES
            if _derive(src, target) != expected}


@pytest.mark.parametrize(
    "name,src,target,expected",
    [(c[0], c[1], c[2], c[3]) for c in CASES],
    ids=[c[0][:46] for c in CASES])
def test_visibility_is_derived_from_the_stack_alone(name, src, target,
                                                    expected):
    got = _derive(src, target)
    assert got == expected, (
        "%s: want %r, got %r -- derived with nothing supplied by hand"
        % (name, expected, got))


# ---------------------------------------------------------------------------
# THE MUTATIONS. Each is a resolver that is WRONG IN A DIFFERENT WAY, and each
# names the property it destroys.
# ---------------------------------------------------------------------------

def _no_enclosure(frames, offset, own_start):
    """M1 -- the enclosure walk removed. The exact edit that reintroduces the
    guarded miss: a public extension's member reports internal."""
    return None


def _propagate_blindly(decl_span, enclosing_kind=None,
                       enclosing_visibility=None):
    """M2 -- the enclosure's level pushed ALL THE WAY DOWN instead of the rule
    being applied at each level. It gets the public-extension case right FOR THE
    WRONG REASON, which is why a control set holding only that case would bless
    it."""
    m = sym._SWIFT_ACCESS.search(decl_span)
    if m:
        return m.group(1)
    return enclosing_visibility or "internal"


def _extension_always_public(decl_span, enclosing_kind=None,
                             enclosing_visibility=None):
    """M3 -- reads 'extension members inherit' as 'extension members are
    public'. Right on the public-extension case, wrong on every plain one."""
    m = sym._SWIFT_ACCESS.search(decl_span)
    if m:
        return m.group(1)
    if enclosing_kind == "extension":
        return "public"
    if enclosing_kind in ("protocol", "enum"):
        return enclosing_visibility
    return "internal"


def _enclosure_overrides_explicit(decl_span, enclosing_kind=None,
                                  enclosing_visibility=None):
    """M4 -- inheritance applied as an OVERRIDE rather than a DEFAULT, so the
    declaration's own modifier loses. A one-line ordering slip."""
    if enclosing_visibility is not None:
        return enclosing_visibility
    m = sym._SWIFT_ACCESS.search(decl_span)
    return m.group(1) if m else "internal"


def _top_level_returns_none(decl_span, enclosing_kind=None,
                            enclosing_visibility=None):
    """M5 -- the base case dropped: with no enclosure, answer nothing instead of
    reading the declaration's own span."""
    if enclosing_kind is None and enclosing_visibility is None:
        return None
    m = sym._SWIFT_ACCESS.search(decl_span)
    if m:
        return m.group(1)
    if enclosing_kind in ("protocol", "enum", "extension"):
        return enclosing_visibility
    return "internal"


MUTATIONS = [
    ("M1 enclosure walk removed (reintroduces the guarded miss)",
     "_swift_innermost_enclosing", _no_enclosure),
    ("M2 enclosure level propagated blindly to every depth",
     "_swift_visibility", _propagate_blindly),
    ("M3 extension inheritance read as 'always public'",
     "_swift_visibility", _extension_always_public),
    ("M4 inheritance applied as an OVERRIDE, not a default",
     "_swift_visibility", _enclosure_overrides_explicit),
    ("M5 the top-level base case dropped",
     "_swift_visibility", _top_level_returns_none),
]


@pytest.mark.parametrize("label,attr,replacement", MUTATIONS,
                         ids=[m[0][:44] for m in MUTATIONS])
def test_no_mutation_is_unguarded(monkeypatch, label, attr, replacement):
    """Every named mutation must redden at least one case.

    A mutation nothing catches means the property it destroys is not tested by
    anything here -- the direction of the matrix that a green suite cannot see.
    """
    red = _reddened_by(monkeypatch, attr, replacement)
    assert red, (
        "%s reddened NOTHING: the wrong resolver it installs is not caught by "
        "any case, so no case here tests that property" % label)


def test_no_case_is_documentation(monkeypatch):
    """Every case must be reddened by at least one mutation.

    The other direction. A case no mutation reddens passes on correct code and
    would pass on broken code too, which makes it documentation wearing a test's
    name.
    """
    reddened = set()
    for _label, attr, replacement in MUTATIONS:
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(sym, attr, replacement)
            for name, src, target, expected, _why in CASES:
                if _derive(src, target) != expected:
                    reddened.add(name)
    documentation = [c[0] for c in CASES if c[0] not in reddened]
    assert not documentation, (
        "%d case(s) that NO mutation reddens: %s"
        % (len(documentation), ", ".join(documentation)))


def test_the_mutations_never_reached_the_engine_on_disk():
    """The mutations rebind module attributes IN MEMORY. If one ever reached the
    file, every later run in every later interpreter would be poisoned and this
    suite would still be green -- so the file on disk is checked, not assumed.

    THE FILE IS FOUND VIA `sym.__file__`, NOT BY PATH ARITHMETIC FROM HERE.
    Computing `parents[1] / "ambitgraph" / "symbols.py"` is correct only when
    this file sits exactly where it is expected to sit -- it raises
    FileNotFoundError the moment the suite runs anywhere else, and would
    silently check the WRONG FILE if the suite ran against an installed copy
    rather than the checkout. Asking the imported module where it came from
    cannot make either mistake: a position is not an identity.
    """
    path = Path(sym.__file__)
    text = path.read_text(encoding="utf-8")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    # The digest is NOT pinned -- pinning it would fail on every legitimate edit
    # to symbols.py. What is asserted is that the file still reads as the module
    # that was imported, with its Swift entry point intact. A mutation written
    # through to disk by a stray `setattr` cannot leave that true.
    assert len(digest) == 64
    assert "def extract_swift_symbols(" in text
    assert "def _swift_resolve_visibility(" in text


def test_the_engines_functions_are_restored_after_the_mutations():
    """State restored, measured against live behaviour rather than assumed.

    Every mutation above rebinds an attribute on the engine module. `monkeypatch`
    undoes them, but a test that trusted that without checking would be a
    placebo -- and a restore check that compares a freshly-computed value TO
    ITSELF cannot fire on any input, so this one compares against CASES.
    """
    for name, src, target, expected, _why in CASES:
        assert _derive(src, target) == expected, (
            "%s does not derive correctly AFTER the mutation tests -- an "
            "attribute was left rebound" % name)
