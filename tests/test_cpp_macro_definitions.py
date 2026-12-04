"""A MACRO INVOCATION AT DEFINITION POSITION IS NOT A DEFINITION.

`TEST_F(LoggerTest, Basic) { ... }` has the shape of a function definition
and is not one: it is a preprocessor macro whose expansion declares a class
and a method neither of whose names appear on the line. A grammar without this
rule reads the identifier before the `(` and mints a function called `TEST_F`.

In a C++ library with a gtest or Catch2 suite, nearly every test then
arrives as a function called `TEST_F`, `TEST` or `TEST_CASE`, with a stray
annotation macro or `MATCHER` among them; a pure-C tree carries none.

TWO NEARBY PREDICATES COUNT THE WRONG SET, which is why the rule asks for
definition position rather than a name pattern: counting only ALL-CAPS names
CONTAINING AN UNDERSCORE cannot see gtest's plain `TEST` or `MATCHER`, and
counting any all-caps leaf picks up rows that are not at definition position
at all.

THE RULE -- three conjuncts, and the last two are not caution, they are the
only thing standing between this refusal and real code:
  1. the leaf is ALL-CAPS -- with NO underscore requirement, because `TEST`
     and `MATCHER` carry none;
  2. the leaf is the FIRST token of its statement -- a real function
     definition carries a return type before its name;
  3. the leaf is not the enclosing type's own name -- a constructor or
     destructor is the one construct that legitimately has no return type.

Conjunct 2 is what spares a static all-caps factory method such as
`static Result OK() { return Result(); }`. Conjunct 3 is what spares a
defaulted constructor of an all-caps class such as `KV() = default;`. Both
are real definitions and a caps-only rule deletes them; both have a test
below.

WHAT THE RULE DOES NOT DO, pinned so the claim cannot inflate: it removes a
FALSE row, it does not recover a true one. A method written
`void DropEntryLocked(const std::string& key)` /
`    HOLDS_LOCK(lock_) {` is unread with the rule and without
it -- its head ends in `)`, so the tail verdict calls it a declaration. The
only thing the rule changes is that the annotation macro stops posing as the
method.
"""
from ambitgraph import symbols as sym


def _names(src):
    return [r["name"] for r in sym.extract_cpp_symbols(src)]


def _refused_delta(src):
    """The counter's movement across ONE extraction.

    A snapshot-and-subtract rather than a `.clear()`: CPP_HELD_COUNTS is a
    module global, and a test that resets it is a test whose own
    housekeeping changes what another reader sees -- a guard whose own
    bookkeeping changes the state it is there to check."""
    token = "cpp_macro_definitions_refused"
    before = sym.CPP_HELD_COUNTS[token]
    sym.extract_cpp_symbols(src)
    return sym.CPP_HELD_COUNTS[token] - before


# Each fixture is a shape C++ test suites and libraries commonly write.
GTEST_F = ("namespace kvstore {\n"
           "TEST_F(CacheTest, FillsUp) {\n"
           "  Fill(kSize);\n"
           "}\n"
           "}\n")
GTEST_BARE = ("namespace kvstore {\n"
              "TEST(ParseTest, SplitsOnComma) {\n"
              "  int x = 1;\n"
              "}\n"
              "}\n")
CATCH2 = ("namespace logkit {\n"
          'TEST_CASE("queued writes drain ", "[queue]") {\n'
          "  int x = 1;\n"
          "}\n"
          "}\n")


def test_a_test_macro_invocation_is_not_read_as_a_function_definition():
    """The defect itself, in the three spellings test suites commonly use:
    gtest's `TEST_F`, gtest's underscore-less `TEST`, and Catch2's
    `TEST_CASE`, which between them make most of the refused rows.

    REVERT-RED: delete the refusal in `extract_cpp_symbols` and all three
    reappear as functions named after the macro."""
    for label, src, macro in (("gtest TEST_F", GTEST_F, "TEST_F"),
                              ("gtest TEST", GTEST_BARE, "TEST"),
                              ("Catch2 TEST_CASE", CATCH2, "TEST_CASE")):
        got = _names(src)
        for name in got:
            assert macro not in name.split("::"), "%s: %r" % (label, got)


def test_a_caps_named_method_with_a_return_type_is_still_read():
    """CONJUNCT 2 EARNS ITS PLACE HERE. A library can really declare
    `static Result OK() { return Result(); }` -- an all-caps name
    that is a genuine method. A rule that asked only "does the leaf look
    like a macro" would delete it.

    REVERT-RED: drop the first-token conjunct and this method vanishes."""
    src = ("namespace kvstore {\n"
           "class Result {\n"
           " public:\n"
           "  static Result OK() { return Result(); }\n"
           "};\n"
           "}\n")
    assert "kvstore::Result::OK" in _names(src)


def test_a_constructor_of_a_caps_named_class_is_still_read():
    """CONJUNCT 3 EARNS ITS PLACE HERE, and on a library's CENTRAL class:
    `KV() = default;` inside `class KVSTORE_EXPORT KV`.
    A constructor has no return type, so conjunct 2 alone does not save it.

    REVERT-RED: drop the ctor/dtor conjunct and the KV
    constructor is refused as a macro."""
    src = ("namespace kvstore {\n"
           "class KVSTORE_EXPORT KV {\n"
           " public:\n"
           "  KV() = default;\n"
           "};\n"
           "}\n")
    got = _names(src)
    assert "kvstore::KV" in got, got
    assert "kvstore::KV::KV" in got, got


def test_a_refused_macro_still_closes_its_own_body_scope():
    """THE INVARIANT THE REFUSAL MUST NOT BREAK. `TEST_F(...) {` opens a
    non-bearing `function` frame, and that frame is what keeps every
    statement inside a test body unread. The refusal removes the ROW; it
    must not touch the FRAME. If it did, a local class inside a test body
    would be promoted to namespace scope and start minting members.

    NOT A REVERT PIN, AND SAYING SO IS THE POINT: `_CppScope` builds
    `frames_before` in its constructor from the scan alone, with no
    knowledge of which rows the extraction loop later mints, so refusing a
    row provably cannot disturb a frame and no revert of the refusal can red
    this test. It is an invariant guard against a future implementation
    choice -- "fold the refusal into the frame walk" -- and the mutation
    that reds it (a `bears` that no longer lets a function frame hide its
    interior) belongs to the grammar's mutation harness, counted
    separately from the revert pins.

    THE MEMBER MUST BE ON ITS OWN LINE. Written as a one-liner
    (`struct Helper { void go() { } };`) the tag match consumes the whole
    line and `go` is never seen as a definition at all -- the guard then
    passes for a reason that has nothing to do with frames, and that
    mutation cannot red it. Only the mutation shows the difference: the
    one-liner passes either way."""
    src = ("namespace n {\n"
           "TEST_F(SuiteName, CaseName) {\n"
           "  struct Helper {\n"
           "    void go() { }\n"
           "  };\n"
           "  Helper h;\n"
           "}\n"
           "}\n")
    got = _names(src)
    assert "n::Helper::go" not in got, got
    assert "n::go" not in got, got


def test_the_refusal_is_counted_never_silent():
    """A count is the difference between a tier boundary and a silent hole
    -- this grammar's own standing rule. Three refusals, three counts.

    REVERT-RED: refuse without incrementing and the delta is 0."""
    src = ("namespace n {\n"
           "TEST_F(A, B) {\n  int x = 1;\n}\n"
           "TEST(C, D) {\n  int y = 2;\n}\n"
           'TEST_CASE("e", "[f]") {\n  int z = 3;\n}\n'
           "}\n")
    assert _refused_delta(src) == 3


def test_an_annotation_macro_at_definition_position_is_refused_too():
    """NOT A TEST MACRO, AND CAUGHT BY THE SAME RULE -- which is the
    argument that the rule is about DEFINITION POSITION, not about tests.
    A method can carry a thread-safety annotation on its own line, and a
    grammar without the rule reads the annotation as the method.

    AND THE HONEST HALF: `DropEntryLocked` is NOT recovered by the
    refusal. Its own head ends in `)`, so the tail verdict calls it a
    declaration and holds it -- with the refusal and without it. The row
    that disappears is the phantom, not the method. This assertion exists
    so a reader cannot mistake the refusal for a bigger one.

    REVERT-RED: delete the refusal and `HOLDS_LOCK` returns
    as a function of the class."""
    src = ("namespace kvstore {\n"
           "class MemoryDisk {\n"
           " public:\n"
           "  void DropEntryLocked(const std::string& key)\n"
           "      HOLDS_LOCK(lock_) {\n"
           "    return;\n"
           "  }\n"
           "};\n"
           "}\n")
    got = _names(src)
    assert not any("HOLDS_LOCK" in n for n in got), got
    assert not any(n.endswith("DropEntryLocked") for n in got), (
        "this fix does not recover the real method -- if it now does, this "
        "test is the place to say so deliberately: %r" % (got,))


def test_a_lowercase_macro_style_call_is_untouched():
    """THE BOUNDARY, stated as a test rather than left to the regex. The
    rule keys on ALL-CAPS precisely so it cannot wander into ordinary
    code; a lowercase function definition at the same position is read
    as an ordinary definition.

    REVERT-RED: widen the leaf pattern past all-caps and this reds."""
    src = ("namespace n {\n"
           "void plain_function(int a) {\n  return;\n}\n"
           "}\n")
    assert "n::plain_function" in _names(src)
