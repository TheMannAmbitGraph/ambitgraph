"""THE DEPTH-INCREMENT CHARACTERIZATION TEST.

WHY THIS FILE EXISTS. `ambitgraph.symbols._swift_skip_block_comment` is
lifted into a lane-agnostic helper with its markers as parameters. "The
existing Swift-covering suite stays green" is not enough of a gate: across
the six swift test files, that suite's only two
block-comment fixtures are an UNTERMINATED opener
(test_swift_extractor.py's
test_a_block_commented_declaration_mints_nothing) and a `/*`
sheltered inside a string (its own
test_a_declaration_keyword_inside_a_string_is_not_read).
NOTHING makes depth go 2 -> 1 -> 0, so the `depth += 1` branch — the entire
reason this helper exists instead of a plain `text.find` — HAD NO TEST.
Extract, break the depth walk, leave depth-1 and the EOF path intact, and
nothing would go red: the equivalence gate would pass over a broken
extraction.

(The tree's one nested fixture, test_admission_invariant.py's
"/* a /* b */ c */ live_code_here()", does NOT reach this helper: it routes
through an UNKNOWN extension asserting byte-identical passthrough, so no
comment scanner ever runs on it. It is illustrative, not exercised.)

THE TEST ASSERTS ITS OWN DISCRIMINATION. A characterization test that merely
restates current output cannot be read as distinguishing anything, so this one
names the index a FIRST-CLOSE implementation would return and requires the real
one to differ — with a message that fires if the fixture ever stops
discriminating. A gate can look live over a fixture whose trigger is PRESENT
but NON-DISCRIMINATING.

THE GATE IS BOTH HALVES, NEVER THE FIRST ALONE:
  1. GREEN ON CURRENT CODE, before the extraction touches anything — green
     there proves EQUIVALENCE, not hope (a refactor is pinned by tests that
     pass on the code it replaces).
  2. PROVEN RED-CAPABLE — break the depth walk on the CURRENT helper and watch
     this go RED. A characterization test that has only ever been green is
     indistinguishable from one that asserts nothing.
"""
from ambitgraph import symbols


# An outer comment containing a COMPLETE inner one, then a sentinel that must
# survive as live code.
#          outer open      inner open/close      outer close
NESTED = "/* a /* b */ c */X"
SENTINEL = "X"


def test_the_nesting_helper_returns_past_the_outer_closer_not_the_inner():
    """The depth-increment branch, which no existing fixture reaches.

    A depth-aware scan consumes the inner `*/` as depth 2 -> 1 and returns
    only at the OUTER `*/`. A first-close scan returns at the inner one,
    leaving ` c */X` live — which is how a nested comment mints phantom
    declarations out of its own interior.
    """
    idx = symbols._skip_nested_block_comment(NESTED, 0, "/*", "*/")

    # SEMANTIC, not a magic offset: whatever the index is, the text from it
    # must be exactly the sentinel — the whole nested comment was consumed.
    # Written this way so the assertion does not rest on the author's
    # arithmetic.
    assert NESTED[idx:] == SENTINEL

    # THE DISCRIMINATION, asserted rather than assumed: name what a
    # first-close implementation returns and require the real one to differ.
    # If these ever coincide, the fixture has stopped testing nesting and this
    # fails loudly instead of passing vacuously.
    first_close = NESTED.index("*/") + 2
    assert first_close != idx, (
        "fixture no longer discriminates: a first-close scan and a depth-aware "
        "scan return the same index, so this test cannot tell them apart")
    assert NESTED[first_close:] == " c */X"


def test_the_nesting_helper_runs_to_eof_on_an_unterminated_nest():
    """Pins the unterminated-depth policy: EOF, deliberately.

    It fails CLOSED (mints nothing from the tail of a non-compiling file)
    where any bounded alternative fails OPEN. The swift suite already covers
    the depth-1 unterminated case; this covers depth 2 never returning to 0,
    which is the case the EOF policy actually decides and which no other
    test covers.
    """
    unterminated_nest = "/* a /* b */ c and then nothing"
    assert symbols._skip_nested_block_comment(
        unterminated_nest, 0, "/*", "*/") == len(unterminated_nest)


# ---------------------------------------------------------------------------
# THE CONSUMER SEAM.
#
# The two tests above pin the helper's own CONTRACT, which is what the extraction moves.
# They cannot see a MIS-WIRED CALL SITE: after the extraction, a wrong argument
# order or markers passed into the wrong parameter slots leaves the helper's
# contract satisfied while its three callers feed it garbage. A sameness proof
# cannot see a missing difference.
#
# THE SEAM PRODUCTION USES: a swift entry point that demanded five
# keyword-only collaborators and returned a 2-tuple would make
# `_EXTRACTORS[lang](text)` raise TypeError on the first .swift file — while
# every instrument stayed green, because every instrument called the
# injected form underneath. test_swift_extractor.py's own
# docstring states the law: A TEST THAT REACHES PAST THE SEAM PRODUCTION USES
# CANNOT REPORT THAT THE SEAM IS BROKEN. So this routes through
# `extract_swift_symbols(text)` — one positional argument, a list back, exactly
# as `_EXTRACTORS["swift"]` calls it.
# ---------------------------------------------------------------------------

# A nested comment sheltering a DECLARATION-SHAPED body, then a real one.
# Depth-aware: the whole comment is consumed and only RealStruct is minted.
# First-close: the comment ends at the INNER `*/`, so `public struct
# GhostStruct {}` becomes live code and is minted as a phantom declaration.
NESTED_SOURCE = (
    "/* outer opens here\n"
    "   /* inner is complete */\n"
    "   public struct GhostStruct {}\n"
    "*/\n"
    "public struct RealStruct {}\n"
)


def test_a_nested_comment_mints_no_phantom_through_the_real_extractor():
    """The wiring half of the gate, at the seam production actually uses.

    Catches what the helper-contract tests cannot: a mis-wired call site
    after the extraction.
    """
    rows = symbols.extract_swift_symbols(NESTED_SOURCE)
    names = {r["name"] for r in rows}

    # POSITIVE CONTROL FIRST, and it is not decoration. Without it the phantom
    # assertion below passes vacuously on ANY empty result — a crash, a
    # mis-wire returning [], an extractor that never ran. A negative is only
    # as good as the coverage behind it.
    assert "RealStruct" in names, (
        "positive control failed: the extractor did not mint the declaration "
        "OUTSIDE the comment, so the phantom assertion below would pass "
        "vacuously. rows=%r" % (rows,))

    # THE PHANTOM. Live only if the nested comment closed early.
    assert "GhostStruct" not in names, (
        "a declaration inside a NESTED comment was minted as real -- the "
        "comment closed at the inner `*/`, which is precisely the first-close "
        "failure the depth walk exists to prevent. names=%r" % (sorted(names),))
