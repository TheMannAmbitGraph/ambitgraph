"""Do the three Swift field functions answer the fixed control set?

Runs `_swift_visibility` against all 18 visibility controls of
`swift_visibility_cases`, and `_swift_signature` against the four span shapes a
naive span logic gets wrong.

WHAT THIS PROVES, AND WHAT IT DOES NOT. It proves `_swift_visibility` answers
every control correctly GIVEN a correct enclosing level -- and it SUPPLIES
that level by hand (from the protocol or enum for the protocol and enum controls, from the
extension for the extension controls). A test that hands a function its hardest input is testing the easier
half. The DERIVATION of the enclosing level from the frame stack is tested by
`test_swift_visibility_derivation.py`, and that split is deliberate: this file
would still pass on an extractor that derives the level wrongly, so it must not
be read as covering it.

Two properties of this file's shape are load-bearing:

  1. THE CHECKS ARE PYTEST FUNCTIONS, NOT A `main()` RUNNER. A module that
     defines no function matching pytest's `python_functions` (default
     `test*`) is a file pytest COLLECTS AS ZERO TESTS and reports as passing.
     The suite would stay green while the instrument ran nothing.
  2. THERE IS NO `no engine` POSTCONDITION. An assertion that no `ambitgraph`
     module was imported holds only for code run without the engine. Here the
     engine IS the subject, so such a line would fail by construction: it is a
     property of where code runs, never a property of the code.
"""
import sys
from pathlib import Path

import pytest

from ambitgraph import symbols as sym

sys.path.insert(0, str(Path(__file__).resolve().parent))
import swift_visibility_cases as V  # noqa: E402


ALL_CASES = V.DEFAULT_CASES + V.EXPLICIT_CASES


def _context_for(name):
    """The controls encode their context in the case name.

    The protocol-requirement and enum-case controls are the cases where a
    modifier is ILLEGAL, so the enclosing declaration's level is the answer and
    only the caller has it. The extension-member controls are the cases where
    the extension's own level supplies the default.

    Returning the pair here rather than inlining it keeps the parametrized test
    body about the assertion instead of about the bookkeeping.
    """
    if name.startswith("D8"):
        return "extension", "public"
    if name.startswith("D9"):
        return "extension", "internal"
    if name.startswith("D3"):
        return "protocol", "public"
    if name.startswith("D4"):
        return "protocol", "internal"
    if name.startswith("D5"):
        return "enum", "public"
    return None, None


@pytest.mark.parametrize(
    "name,src,expected",
    [(c[0], c[1], c[2]) for c in ALL_CASES],
    ids=[c[0][:48] for c in ALL_CASES])
def test_every_ruled_visibility_control_is_answered(name, src, expected):
    """Each control, one test, so a failure names the control it broke."""
    enc_kind, enc_vis = _context_for(name)
    # The declaration under test is the LAST one in the source: the controls are
    # written as an enclosing declaration plus the member it governs.
    span = sym._swift_declaration_span(src, sym._SWIFT_HEAD_DECL)
    got = sym._swift_visibility(span, enclosing_kind=enc_kind,
                                enclosing_visibility=enc_vis)
    assert got == expected, (
        "control %s: want %r, got %r" % (name, expected, got))


# The four shapes a naive span logic gets wrong. Each is a
# SEPARATE parameter rather than four asserts in one test, because three of them
# fail for different reasons and a single test would report only the first.
SIGNATURE_SHAPES = [
    ("modifier on the same line",
     "public class AppDelegate: UIResponder ", "public class"),
    ("attribute on its own line",
     "@objc\npublic final class C ", "@objc public final class C"),
    ("doc comment must NOT be absorbed",
     "    /// Returns a thing.\n    public func f() ", "public func f()"),
    ("licence block must NOT be absorbed",
     "//\n//  F.swift\n//\nimport UIKit\n\npublic class A ", "public class A"),
]


@pytest.mark.parametrize("label,head,want_prefix", SIGNATURE_SHAPES,
                         ids=[s[0] for s in SIGNATURE_SHAPES])
def test_signature_span_survives_the_shapes_that_broke_it(label, head,
                                                          want_prefix):
    span = sym._swift_declaration_span(head, sym._SWIFT_HEAD_DECL)
    sig, truncated = sym._swift_signature(span)
    assert sig.startswith(want_prefix), (
        "%s: signature %r does not start with %r" % (label, sig, want_prefix))
    assert truncated is False, (
        "%s: a span this short must not report truncation" % label)


def test_a_licence_header_above_a_declaration_is_not_absorbed():
    """The span anchors at the KEYWORD'S line and walks back over `@`-only lines
    -- never over comments. Twelve lines of preamble must therefore leave a SHORT
    span, not a truncated one.

    This is the negative half of the truncation flag: `_swift_signature` reports
    `truncated` only when the DECLARATION itself is long, and a test that only
    ever saw short spans could not tell a correct anchor from one that swallowed
    the file and then truncated the result back down to something plausible.
    """
    preamble = "\n".join("// line %d" % i for i in range(12))
    span = sym._swift_declaration_span(preamble + "\npublic func f() ",
                                       sym._SWIFT_HEAD_DECL)
    sig, truncated = sym._swift_signature(span)
    assert not truncated
    assert sig.startswith("public func f()")
    assert "line 0" not in sig


def test_the_signature_cap_is_the_engines_own_constant():
    """The cap travels with the code, and is the SHARED one.

    `_MAX_SIG_LINES = 8` is the value every other tier's signature logic already
    uses. A second, Swift-only cap would make Swift signatures
    truncate at a different length from every other language for no stated
    reason -- a divergence nobody would notice until two rows of different
    languages were compared side by side.
    """
    assert sym.SWIFT_MAX_SIG_LINES == sym._MAX_SIG_LINES == 8
