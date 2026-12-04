"""GO'S RAW STRING RIDES THE DELIMITED MECHANISM.

THE DEFECT THIS PINS IS NOT A MISSING CAPABILITY. It is Go's backtick form filed under
`preserve_strings`, the ESCAPE-AWARE branch. Go's raw string is escape-FREE: `C:\\` is a
complete, legal raw string ending in a backslash. An escape-aware scan consumes the
closing backtick as an escaped character, runs on to the next backtick, and swallows
everything between -- comments included, whose SQL then mints table facts that no line
of the program ever wrote.

`delimited` is the escape-free branch, and it is where every other raw/verbatim form in
this engine lives (C++ R-literals, Rust r#..#, Swift #..#, C# verbatim), and Go is filed
with them. _match_delimited's own docstring states the reason -- "a raw string ending in
a backslash would never close and would run to EOF under an escape-aware scan" -- and
names the trailing-backslash case as fixtured.

WHAT IS PINNED, AND IN BOTH DIRECTIONS.

  NECESSARY   Under preserve_strings, a raw string ending in a backslash swallows the
              comment after it and mints that comment's SQL as a fact.
  SUFFICIENT  Under preserve_delimited, it closes at its own terminator and the comment
              is examined and blanked like any other.
  NOT BLIND   Raw-string CONTENT is still preserved verbatim, so genuine SQL written
              inside a raw string still reaches the table lane. A "fix" that blanked raw
              strings wholesale would pass the ghost pins and silently destroy the real
              ones -- which is why this file pins the positive case beside the negatives.
  PRECEDENCE  The comment branches are consulted BEFORE both string branches, so moving
              Go between those two branches must not disturb which one wins at a given
              position. Four cases, one per shape the two branches can meet.
"""
from ambitgraph.langs import (_GRAMMARLESS_BLANK_CONFIG,
                             _LANG_BLANK_CONFIG)
from ambitgraph.symbols import (Delimited, blank, blank_comments_only,
                                blank_for_ext)

# The shipped Go config, and the escape-aware spelling that must not return. Written out
# rather than derived from the shipped one so this file states the BEFORE and the AFTER as
# facts a reader can compare, instead of asserting a relationship between two things it
# computed.
GO_BEFORE = dict(line_comments=("//",), block_comments=(("/*", "*/"),),
                 preserve_strings=('"', "'", "`"))
GO_AFTER = dict(line_comments=("//",), block_comments=(("/*", "*/"),),
                preserve_strings=('"', "'"),
                # an unterminated span is reported as strictly
                # unterminated, and a doubled backtick is no escape
                preserve_delimited=(Delimited(r"`", "%s`",
                                              strict_unterminated=True),))

# A raw string ending in a backslash, then a comment, then more code. The comment's
# content is the thing that must not survive blanking.
GHOST_SRC = ("var winPath = `C:\\`\n"
             "// CREATE TABLE ghost_after_raw (id INT);\n"
             "var closer = `x`\n")


# --- the fix is NECESSARY --------------------------------------------------

def test_without_the_fix_a_trailing_backslash_swallows_the_next_comment():
    """This is the defect, reproduced against the escape-aware config.

    Under escape-aware scanning the closing backtick is consumed as an escaped
    character, so the span runs to the NEXT backtick -- three lines down -- and the
    comment in between is never examined as a comment. Its text survives into the
    blanked output, where the table lane reads it as live code."""
    out = blank(GHOST_SRC, **GO_BEFORE)
    assert "CREATE TABLE ghost_after_raw" in out, (
        "the pre-fix config no longer reproduces the defect this file exists to pin; "
        "if the mechanism changed, this pin needs re-deriving, not deleting")


# --- the fix is SUFFICIENT -------------------------------------------------

def test_with_the_fix_the_raw_string_closes_at_its_own_terminator():
    """The escape-free branch uses a plain find, so `C:\\` closes where Go closes it
    and the following comment is blanked like any other comment."""
    out = blank(GHOST_SRC, **GO_AFTER)
    assert "CREATE TABLE ghost_after_raw" not in out
    # and the code on either side is untouched
    assert "var winPath" in out and "var closer" in out


# --- the fix is NOT BLINDING ----------------------------------------------

def test_the_code_view_blanks_a_raw_strings_body_and_the_comments_only_view_keeps_it():
    """A Go file has two public views, and a raw string's body is noise to one and
    content to the other. The code view is read for call sites, so a call-shaped token
    inside a raw string must not survive it; the comments-only view is read for table
    facts and import paths, so the same body survives it verbatim. Both views keep the
    file's length, so a position found in one is valid in the other."""
    src = "package a\n\nconst q = `SELECT validate(x) FROM t`\n"
    code_view = blank_for_ext(".go", src)
    assert "validate(" not in code_view
    assert len(code_view) == len(src)
    assert "SELECT validate(x) FROM t" in blank_comments_only(".go", src)


def test_raw_string_content_is_still_preserved_verbatim():
    """THE PIN THAT CATCHES AN OVER-BROAD FIX. Blanking raw strings wholesale would
    make every ghost test above pass while destroying the real facts Go programs write
    inside raw strings -- the exact reason `preserve_delimited` exists rather than
    `delimited`."""
    src = "var sql = `\nCREATE TABLE real_in_go_raw (id INT);\n`\nfunc main() {}\n"
    out = blank(src, **GO_AFTER)
    assert "CREATE TABLE real_in_go_raw" in out


# --- PRECEDENCE, whichever string branch holds Go -------------------------

PRECEDENCE_CASES = [
    # (source, text that must SURVIVE, text that must NOT)
    # a backtick opens first: its contents are payload, `//` inside is not a comment
    ("var a = `CREATE TABLE real_in_backticks (id INT); // not a comment`\n",
     "real_in_backticks", None),
    # a comment opens first: the backtick inside it is not an opener
    ("// see the `foo` helper: CREATE TABLE ghost_in_comment (id INT);\n",
     None, "ghost_in_comment"),
    # a rune literal holding a backtick must not open a raw string
    ("var tick = '`'\n// CREATE TABLE ghost_after_rune (id INT);\n",
     None, "ghost_after_rune"),
    # a rune literal holding a brace, the same shape without a backtick
    ("var b = '{'\n// CREATE TABLE ghost_after_brace (id INT);\n",
     None, "ghost_after_brace"),
]


def test_positional_precedence_survives_the_move_between_branches():
    """`delimited` and `preserve_delimited` are consulted at a DIFFERENT point in the
    scan chain than `preserve_strings`, so these four are not automatically preserved by
    moving Go between the two -- they are re-pinned here because the move is exactly the
    kind of change that would break them silently.

    (Both branches sit AFTER the comment branches, which is why the answer is that
    nothing moves; that is a fact about the chain order, and this test is what would
    notice if the chain were reordered.)"""
    for src, must_survive, must_not in PRECEDENCE_CASES:
        out = blank(src, **GO_AFTER)
        if must_survive:
            assert must_survive in out, src
        if must_not:
            assert must_not not in out, src


# --- NEUTRALITY: nothing else moved ---------------------------------------

def test_the_backtick_left_preserve_strings_so_it_is_not_double_handled():
    """A form recognised by two branches is a form whose behaviour depends on which one
    is consulted first -- a positional accident rather than a decision. The backtick
    belongs to exactly one branch, and this pin says which."""
    # Go's config lives in the lang table, so it is read there: a direct
    # subscript of _GRAMMARLESS_BLANK_CONFIG[".go"] would raise KeyError. In
    # the lang table the destroy-view key is `strings` (blank_comments_only
    # pops it back to preserve_strings).
    go = _LANG_BLANK_CONFIG["go"]
    assert "`" not in go.get("strings", ())
    assert "`" not in go.get("preserve_strings", ())
    assert "`" in go["preserve_delimited"][0].pattern


def test_the_grammarless_entries_that_carry_a_delimited_form_are_exactly_these():
    """The grammarless entries that declare a delimited form are written out here, so a
    form cannot reach one more entry unnoticed: this reds the day any entry gains or loses
    one. C# declares its string forms as `preserve_delimited` (each one a first-quote reader
    ends in the wrong place), and PHP its heredoc, nowdoc, double-quoted and backtick
    strings; Kotlin declares its one-line and raw strings, each of which may hold code in
    `${...}` that the delimited-span walk reads. No grammarless entry carries
    the destroying `delimited` key, because this map feeds only the view that keeps string
    text."""
    carriers = sorted(ext for ext, cfg in _GRAMMARLESS_BLANK_CONFIG.items()
                      if "preserve_delimited" in cfg)
    assert carriers == [".cs", ".kt", ".kts", ".php"]
    for ext, cfg in _GRAMMARLESS_BLANK_CONFIG.items():
        assert "delimited" not in cfg, ext
    assert ".go" not in _GRAMMARLESS_BLANK_CONFIG, (
        "Go has a LangSpec, so it must not also sit in this map -- "
        "test_every_grammarless_key_really_has_no_grammar enforces the "
        "same invariant from the other side")


def test_gos_raw_form_is_declared_in_the_LANG_table():
    """THE OTHER HALF. The test above proves the property is absent from the
    grammarless map; this proves it IS in the lang table, so the pair cannot drift.
    Guarding only the absence would leave a state where Go has a grammar and no raw-form
    declaration anywhere, and every raw string would silently become escape-aware again --
    the exact defect this file pins."""
    go = _LANG_BLANK_CONFIG["go"]
    assert "`" in go["preserve_delimited"][0].pattern
    assert "`" not in go.get("strings", ())
    assert "`" not in go.get("preserve_strings", ())
