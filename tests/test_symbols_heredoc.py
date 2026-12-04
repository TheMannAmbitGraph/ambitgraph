"""The Ruby heredoc capability of blank() (ambitgraph/symbols.py): an
OPT-IN, default-OFF extension of the shared length-and-newline-preserving
blank() primitive that recognizes a Ruby heredoc opener and blanks its
body, without disturbing any existing caller (every other language reads
blank() through its own syntax config and never passes heredocs=True).

Fixtures are inline strings, not files -- each case is a short,
self-contained scan (a handful of lines), so the opener/body/terminator
positions are visible in the test itself rather than hidden in a fixture.
"""
from ambitgraph import symbols as sym

# A Ruby-shaped config: '#' line comments, both quote styles destroy-
# blanked as ordinary strings (the CODE-scanning mode -- see blank()'s
# docstring on `strings=` vs `preserve_strings=`). Exercises the
# heredoc-vs-string ordering the whole capability exists for.
_RUBY_STRINGS = dict(line_comments=("#",), strings=('"', "'"))


def test_01_default_off_is_byte_identical_to_no_heredoc_support():
    """Revert story: flip blank()'s `heredocs` default from False to True
    and this goes red -- the SELECT/FROM body below would get blanked
    even though this call never opts in (heredocs= is not even passed
    here, so it is the DEFAULT under test, not an explicit False)."""
    text = (
        "sql = <<~SQL\n"
        "  SELECT * FROM users\n"
        "SQL\n"
        "puts sql\n"
    )
    out = sym.blank(text, **_RUBY_STRINGS)
    assert out == text
    assert len(out) == len(text)
    assert out.count("\n") == text.count("\n")


def test_02_opt_in_blanks_simple_squiggly_body_and_code_after_survives():
    """Revert story: neuter the `if heredocs:` branch (make it a no-op)
    and this goes red -- SELECT/FROM would still be visible in out."""
    text = (
        "sql = <<~SQL\n"
        "  SELECT * FROM users\n"
        "SQL\n"
        "puts sql\n"
    )
    out = sym.blank(text, heredocs=True, **_RUBY_STRINGS)
    assert "SELECT" not in out
    assert "FROM users" not in out
    assert "sql = <<~SQL" in out          # the opener line is real code
    assert "puts sql" in out              # code after the terminator survives
    assert len(out) == len(text)
    assert out.count("\n") == text.count("\n")


def test_03_quoted_squiggly_opener_is_recognized_not_eaten_by_strings():
    """The one the string branch destroys if the opener isn't consumed
    atomically: `<<~'HTML'` contains quote characters. Revert story:
    break the opener matcher's quote handling (treat every opener as
    unquoted) and this goes red -- the embedded quotes get left for the
    string branch to find, which eats just `'HTML'` as an ordinary
    string literal, destroys the opener, and 'template line' (real
    heredoc body) survives as if it were live code."""
    text = (
        "view = <<~'HTML'\n"
        "  <p>template line</p>\n"
        "HTML\n"
        "render(view)\n"
    )
    out = sym.blank(text, heredocs=True, **_RUBY_STRINGS)
    assert "template line" not in out
    assert "view = <<~'HTML'" in out
    assert "render(view)" in out
    assert len(out) == len(text)
    assert out.count("\n") == text.count("\n")


def test_04_heredoc_marker_inside_a_comment_does_not_open_a_heredoc():
    """A '#' comment consumes the rest of its line as one atomic span in
    the SAME left-to-right scan, so a look-alike opener inside it is
    never independently visited as a scan position. Revert story: make
    the heredoc trigger a look-ahead ("does an opener appear anywhere on
    this line") instead of a match anchored at the current position, and
    this goes red -- 'def after_comment' would be swallowed into a
    fabricated heredoc body opened from inside the comment."""
    text = (
        "# Prefer <<~EOF over concatenation\n"
        "def after_comment\n"
        "end\n"
    )
    out = sym.blank(text, heredocs=True, **_RUBY_STRINGS)
    assert "def after_comment" in out
    assert "end" in out
    assert len(out) == len(text)
    assert out.count("\n") == text.count("\n")


def test_05_heredoc_marker_inside_a_string_literal_does_not_open_a_heredoc():
    """The string branch consumes its whole span (quote to quote)
    atomically, so the scan never revisits the position of an embedded
    look-alike opener as a separate top-level position. Revert story:
    same look-ahead mutation as test_04 -- this goes red for the same
    reason, 'next_line_is_code' getting swallowed into a fabricated body
    opened from inside the string."""
    text = (
        'x = "contains <<~EOF literally"\n'
        "next_line_is_code\n"
    )
    out = sym.blank(text, heredocs=True, **_RUBY_STRINGS)
    assert "next_line_is_code" in out
    assert len(out) == len(text)
    assert out.count("\n") == text.count("\n")


def test_06_bare_shift_operator_is_not_an_opener_bare_caps_id_is():
    """Revert story: drop the ALL-CAPS restriction on the bare,
    unprefixed, unquoted form (accept any identifier there) and this
    goes red -- 'offset' in `mask<<offset` (no space, so only the
    ALL-CAPS rule stands between it and matching -- a spaced `a << b`
    fails to match on the space alone, caps rule or not, and so cannot
    tell the two implementations apart) would be misread as a tag, and
    since no later line is ever exactly 'offset', the search for its
    terminator runs to EOF, swallowing the real 'x = <<RAW' opener, its
    real body, and 'end' along with it."""
    text = (
        "def f\n"
        "  a << b\n"
        "  flag = mask<<offset\n"
        "  x = <<RAW\n"
        "raw body\n"
        "RAW\n"
        "end\n"
    )
    out = sym.blank(text, heredocs=True, **_RUBY_STRINGS)
    assert "a << b" in out                  # ordinary shift (spaced), untouched
    assert "flag = mask<<offset" in out     # ordinary shift (unspaced, lowercase)
    assert "x = <<RAW" in out               # the real opener token is real code
    assert "raw body" not in out            # RAW's body is blanked
    assert "end" in out                     # code after RAW's terminator survives
    assert len(out) == len(text)
    assert out.count("\n") == text.count("\n")


def test_07_multiple_openers_on_one_line_blank_in_order_not_overlapping():
    """Proves the sequencing rule with the opener's OWN tag, not any tag
    that happens to be pending: the literal line 'B' sits inside A's
    real body, well before A's real terminator. Revert story: make every
    pending opener's body start on the line after the shared OPENER line
    (instead of chaining from the previous body's own terminator) and
    this goes red -- 'alpha two' (real A-body content that comes AFTER
    the false 'B' line) survives instead of being blanked, because B's
    search starts too early and steals the 'B' line as ITS terminator,
    handing the rest of A's body back to ordinary code scanning."""
    text = (
        "foo(<<~A, <<~B)\n"
        "alpha one\n"
        "B\n"
        "alpha two\n"
        "A\n"
        "beta one\n"
        "B\n"
        "tail code\n"
    )
    out = sym.blank(text, heredocs=True, **_RUBY_STRINGS)
    assert "foo(<<~A, <<~B)" in out    # the opener line is real code
    assert "alpha one" not in out
    assert "alpha two" not in out      # proves A's body did not stop at 'B'
    assert "beta one" not in out
    assert "tail code" in out          # real code after both bodies survives
    assert len(out) == len(text)
    assert out.count("\n") == text.count("\n")


def test_08_unprefixed_quoted_terminator_requires_exact_column_zero():
    """Revert story: allow an indented terminator for the unprefixed form
    too (the `~`/`-` rule) and this goes red -- 'second' (real body
    content between the false indented terminator and the real one)
    survives instead of being blanked, because the scan stops early at
    the indented '    RAW' line."""
    text = (
        "x = <<'RAW'\n"
        "first\n"
        "    RAW\n"
        "second\n"
        "RAW\n"
        "after\n"
    )
    out = sym.blank(text, heredocs=True, **_RUBY_STRINGS)
    assert "first" not in out
    assert "second" not in out     # the indented 'RAW' must NOT terminate it
    assert "after" in out
    assert len(out) == len(text)
    assert out.count("\n") == text.count("\n")


def test_09_unterminated_heredoc_blanks_to_eof_without_raising():
    """Revert story: raise instead of falling off the end of the scan,
    and this goes red with an exception instead of a clean return."""
    text = (
        "x = <<~NEVER\n"
        "line one\n"
        "line two\n"
    )
    out = sym.blank(text, heredocs=True, **_RUBY_STRINGS)
    assert "x = <<~NEVER" in out
    assert "line one" not in out
    assert "line two" not in out
    assert len(out) == len(text)
    assert out.count("\n") == text.count("\n")


def test_10_length_and_newline_count_preserved_across_every_shape_above():
    """A single sweep re-checking the length/newline invariant every
    fixture above already asserts individually -- kept as its own test
    so a future fixture added to this file without that pair of
    assertions still gets caught here."""
    fixtures = [
        "sql = <<~SQL\n  SELECT * FROM users\nSQL\nputs sql\n",
        "view = <<~'HTML'\n  <p>template line</p>\nHTML\nrender(view)\n",
        "# Prefer <<~EOF over concatenation\ndef after_comment\nend\n",
        'x = "contains <<~EOF literally"\nnext_line_is_code\n',
        "def f\n  a << b\n  flag = mask<<offset\n  x = <<RAW\nraw body\nRAW\nend\n",
        "foo(<<~A, <<~B)\nalpha one\nB\nalpha two\nA\nbeta one\nB\ntail code\n",
        "x = <<'RAW'\nfirst\n    RAW\nsecond\nRAW\nafter\n",
        "x = <<~NEVER\nline one\nline two\n",
    ]
    for text in fixtures:
        out = sym.blank(text, heredocs=True, **_RUBY_STRINGS)
        assert len(out) == len(text)
        assert out.count("\n") == text.count("\n")
