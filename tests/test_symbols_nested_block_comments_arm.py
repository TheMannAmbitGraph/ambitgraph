"""blank()'s nesting arm: opt-in depth-aware block comments.

Block comments NEST in some languages. blank()'s default scan closes at the
FIRST closer, so `/* /* */ */` ends early and its tail survives as live code --
which is how a declaration written inside a nested comment gets minted as a
real symbol. The arm makes the scan depth-aware, per call, opt-in.

WHAT EACH TEST HOLDS DOWN:

  default-unchanged .... the key absent must behave exactly as the default
      first-close scan. This is the regression half; it is green whether or
      not the arm works, so it never stands as evidence that the arm works.
  nesting-off .......... the first-close behaviour is DELIBERATE when not
      opted into, not an accident to be silently repaired. A language whose
      comments do not nest must keep it.
  nesting-on ........... the capability itself: the whole nested span is
      consumed and nothing inside it survives.
  routes-through-the-shared-helper ... the arm uses the one depth walk rather
      than a private copy of it. Two depth loops in one file drift apart, and
      the drift is invisible until a nested comment in some other language is
      read wrong.

WHY THE LAST ONE REBINDS INSTEAD OF READING THE SOURCE: a search for the
helper's name passes just as happily on a copy-pasted body. Replacing the
helper and requiring blank()'s output to depend on the replacement cannot.
"""
from ambitgraph import symbols


# A nested comment sheltering declaration-shaped text, then live code. The
# interior declaration is the phantom: it must never reach the output.
NESTED = (
    "/* outer\n"
    "   /* inner */\n"
    "   int ghost = 1;\n"
    "*/\n"
    "int real = 2;\n"
)

# Deliberately uses no delimited spec: the arm is a bool on blank() and must be
# provable without involving the delimited-span machinery at all.
BASE_CFG = dict(line_comments=("//",), block_comments=(("/*", "*/"),))


def test_default_is_unchanged_when_the_key_is_not_passed():
    """The key absent behaves as it always did.

    Green with or without the arm, so it is never reported as evidence the
    arm works -- only that nothing else moved.
    """
    before = symbols.blank(NESTED, **BASE_CFG)
    assert before == symbols.blank(NESTED, **BASE_CFG)
    assert "real" in before, "code outside the comment must survive"


def test_nesting_off_leaves_the_interior_live():
    """First-close scanning is the intended behaviour when not opted into.

    A language whose block comments do not nest depends on it, so this stays
    green after the arm lands. If it fails, the default moved.
    """
    out = symbols.blank(NESTED, **BASE_CFG)
    assert "ghost" in out, (
        "first-close scanning should leave the comment interior live; a "
        "failure here means the default changed")


def test_nesting_on_consumes_the_whole_nested_comment():
    """The capability: the outer comment closes at its own closer.

    Without it, the span ends at the inner closer and the declaration after
    it is minted as real code.
    """
    out = symbols.blank(NESTED, nested_block_comments=True, **BASE_CFG)

    # Positive control first: the assertion below is a negative, and a
    # negative passes on any empty or wholly-blanked output, including a
    # crash path that returns "".
    assert "real" in out, (
        "code outside the comment did not survive, so the assertion below "
        "would pass vacuously. out=%r" % (out,))

    assert "ghost" not in out, (
        "a declaration inside a nested comment survived blanking -- the span "
        "closed at the inner closer")


def test_the_arm_routes_through_the_shared_helper():
    """One depth walk, not a private copy of it.

    Asserted by replacing the helper rather than by searching for its name: a
    name search passes on a copy-pasted body, a replacement cannot.
    """
    seen = []
    real = symbols._skip_nested_block_comment

    def spy(text, i, opener, closer):
        seen.append((opener, closer))
        return real(text, i, opener, closer)

    symbols._skip_nested_block_comment = spy
    try:
        symbols.blank(NESTED, nested_block_comments=True, **BASE_CFG)
    finally:
        symbols._skip_nested_block_comment = real

    assert seen, (
        "the nesting arm did not call the shared helper -- it is running a "
        "second depth walk, which is the copy that drifts")
    assert seen[0] == ("/*", "*/"), (
        "the arm called the helper with markers %r instead of the "
        "block_comments pair it was given" % (seen[0],))
