"""Tests for how the delimited-span walk reads a hole, and what it does with a
span it cannot close.

WHAT A HOLE IS. A delimited span is a string form declared by its opener and
closer. A form may declare a hole: a place inside the string where code is
written (`${...}` in a JavaScript template literal, `{...}` in a C#
interpolated string). The walk reads the hole as code, so the string ends at
its own closer and not at a quote that belongs to the code.

WHAT IS PINNED HERE, with specs built in this file so each rule is isolated
from any language's entry:

  BRACKET DEPTH   the hole ends at the closing bracket that pairs with the
                  one that opened it; a bracket pair inside the hole's code
                  ends nothing, whatever characters the hole's opener is
                  spelled with.
  COMMENTS        a comment inside a hole is a comment, read with the comment
                  forms the caller passed: what it holds ends nothing, and the
                  view that keeps strings blanks it.
  TWO READINGS    a hole is read twice, with the caller's comment forms and with
                  none, and the two must end it at the same place. Where they do
                  not -- a comment holding the hole's closer, or a comment marker
                  that is not one, such as `//` inside a regular-expression
                  literal -- the span is declined.
  THE DECLINE     a span of a form that declares a hole, which the walk cannot
                  close, is read as the same form with no hole -- ending at
                  the first closer, as a reader that knows no holes ends it --
                  and its line is recorded in the caller's report. A form
                  that declares no hole is never recorded.
  QUOTED STRING   a form declared a quoted string has its delimiters blanked
                  with its body where strings are blanked; any other form
                  keeps them there.
  HOLE CODE KEPT  one more view, asked for with `keep_hole_code`: the view that
                  blanks strings, except that the code in a hole is kept as the
                  walk read it as code -- with the same comment and string
                  forms -- and a span the walk declines is kept as it is. With
                  no hole in the text it is the view that blanks strings, byte
                  for byte. It asks the walk for no reading the view that blanks
                  strings does not.
"""
import pytest

from ambitgraph.symbols import Delimited, blank

COMMENTS =dict(line_comments=("//",), block_comments=(("/*", "*/"),))

# JavaScript's template literal, as a form: spans lines, honours backslash
# escapes, holds code in `${...}`.
TEMPLATE = Delimited(r"`", "%s`", escapes=True, hole_open="${", hole_close="}",
                     hole_quotes=('"', "'"))

# C#'s one-line interpolated string, as a form: ends at its line's end when
# nothing closes it, holds code in `{...}`.
INTERPOLATED = Delimited(r'\$()"', '"%s', escapes=True, single_line=True,
                         hole_open="{", hole_close="}", hole_quotes=('"', "'"))


# ===========================================================================
# Quoted string: which forms lose their delimiters where strings are blanked.
# ===========================================================================

def test_a_form_is_a_quoted_string_only_when_declared_one():
    """The field is off unless written, and two specs that differ only in it
    are different specs -- the compiled-spec cache keys on the whole spec."""
    plain = Delimited(r"`", "%s`")
    quoted = Delimited(r"`", "%s`", quoted_string=True)
    assert plain.quoted_string is False
    assert quoted.quoted_string is True
    assert plain != quoted


def test_the_destroying_view_blanks_the_delimiters_of_a_quoted_string_form_only():
    """Where strings are blanked, a quoted-string form is blanked from its
    opener through its closer; a form not declared one keeps both delimiters
    and loses its body. Where strings are kept, the two read alike."""
    text = "a = `x y` + b\n"
    plain = (Delimited(r"`", "%s`"),)
    quoted = (Delimited(r"`", "%s`", quoted_string=True),)
    assert blank(text, delimited=quoted) == "a = " + " " * len("`x y`") + " + b\n"
    assert blank(text, delimited=plain) == "a = `" + " " * len("x y") + "` + b\n"
    assert blank(text, preserve_delimited=quoted) == text
    assert blank(text, preserve_delimited=plain) == text


# ===========================================================================
# Bracket depth.
# ===========================================================================

def test_a_hole_closed_by_anything_but_a_closing_bracket_is_refused_at_construction():
    """The walk counts the bracket pairs inside a hole by the bracket that
    closes it. A hole declared with any other closer could only be walked
    without that count, so the spec is refused when it is built."""
    with pytest.raises(ValueError):
        Delimited(r"x", "%s", hole_open="<%", hole_close="%>")
    with pytest.raises(ValueError):
        Delimited(r"x", "%s", hole_open="{", hole_close="}}")
    for closer, opener in (("}", "${"), (")", "$("), ("]", "$[")):
        Delimited(r"x", "%s", hole_open=opener, hole_close=closer)


def test_a_brace_pair_inside_a_hole_whose_opener_ends_in_another_character_ends_nothing():
    """The hole opens with `{$` and closes with `}`. A function body's braces
    inside it are a pair of their own, so the hole ends at the last `}` and
    the inner string that spells a comment opener stays text.

    Fails for a walk that counts only the hole's whole opener, and for one
    that takes the opener's last character for the bracket: either ends the
    hole at the function body's `}`, the outer string at the inner string's
    quote, and reads `/*` as a comment that runs to the real one's end."""
    spec = Delimited('"', '%s"', escapes=True, hole_open="{$", hole_close="}",
                     hole_quotes=("'",))
    text = '$a = "{$f(function() { return 1; }, "/*")}"; keep(); /* c */ tail();\n'
    view = blank(text, preserve_delimited=(spec,), **COMMENTS)
    assert view == text.replace("/* c */", " " * len("/* c */"))


def test_a_parenthesis_pair_inside_a_hole_closed_by_a_parenthesis_ends_nothing():
    """The hole opens with `$(` and closes with `)`: a call's parentheses
    inside it are a pair of their own."""
    spec = Delimited('"', '%s"', escapes=True, hole_open="$(", hole_close=")")
    text = 'n="$(f (a) "/*")"; keep; /* c */ tail\n'
    view = blank(text, preserve_delimited=(spec,), **COMMENTS)
    assert view == text.replace("/* c */", " " * len("/* c */"))


# ===========================================================================
# Three rules a form may declare: a closer inside a longer run, a hole that
# crosses lines, a quote in a hole that must close on its line. Each spec that
# declares one is built inside its test.
# ===========================================================================

def test_the_three_rules_are_off_unless_declared_and_each_makes_a_different_spec():
    """Each field is False unless written, and a spec that declares one is a
    different spec from one that does not -- the compiled-spec cache keys on
    the whole spec."""
    plain = Delimited(r'"', '%s"', escapes=True, single_line=True, hole_open="${",
                      hole_close="}", hole_quotes=("'",))
    assert (plain.closer_ends_a_run, plain.hole_crosses_lines, plain.strict_hole_quotes) == (
        False, False, False)
    for field in ("closer_ends_a_run", "hole_crosses_lines", "strict_hole_quotes"):
        declared = Delimited(r'"', '%s"', escapes=True, single_line=True, hole_open="${",
                             hole_close="}", hole_quotes=("'",), **{field: True})
        assert getattr(declared, field) is True
        assert declared != plain


@pytest.mark.parametrize("hole_open", ["", "${"], ids=["no-hole", "a-hole"])
def test_a_closer_met_inside_a_longer_run_closes_the_span_at_the_runs_end(hole_open):
    '''Four quotes follow the text: the first is text and the last three close
    the span, so the whole of it is blanked and the code after it is kept --
    for a form with no hole and for one with a hole, which the walk reads by
    its two different paths.

    Fails for a form that closes at the first three quotes: the fourth is then
    left behind as code.'''
    form = Delimited(r'"""', '%s"""', hole_open=hole_open, hole_close="}" if hole_open else "",
                     closer_ends_a_run=True, quoted_string=True)
    text = 'x = """a${b}c"""" + y\n'
    assert blank(text, delimited=(form,)) == "x = " + spaces('"""a${b}c""""') + " + y\n"


def test_without_the_rule_a_closer_closes_the_span_where_it_is_first_met():
    '''The same text, the rule not declared: the span closes at the first
    three quotes and the fourth is code.'''
    form = Delimited(r'"""', '%s"""', quoted_string=True)
    text = 'x = """a${b}c"""" + y\n'
    assert blank(text, delimited=(form,)) == "x = " + spaces('"""a${b}c"""') + '" + y\n'


def test_a_closer_that_is_not_one_character_repeated_cannot_end_a_run():
    """A run is of one character, so the rule is refused for any other closer."""
    with pytest.raises(ValueError):
        Delimited(r"x", "%sab", closer_ends_a_run=True)


def test_a_one_line_forms_hole_crosses_lines_when_the_form_says_it_may():
    """The string's own text cannot cross a line, but the code in its hole can:
    the hole runs over three lines, the string closes after it, and nothing is
    recorded.

    Fails for a form whose hole stops at its line's end as its text does: the
    span is then declined and recorded."""
    form = Delimited(r'"', '%s"', escapes=True, single_line=True, hole_open="${", hole_close="}",
                     hole_quotes=("'",), hole_crosses_lines=True)
    text = 'a = "${\n  f(x)\n}" + b\n'
    report = {}
    assert blank(text, delimited=(form,), report=report) == 'a = "' + spaces("${\n  f(x)\n}") + '" + b\n'
    assert report == {}


def test_a_one_line_forms_own_text_still_ends_at_its_line():
    """With the hole allowed to cross lines, the string's text is not: a string
    left open at its line's end is declined and its line recorded."""
    form = Delimited(r'"', '%s"', escapes=True, single_line=True, hole_open="${", hole_close="}",
                     hole_quotes=("'",), hole_crosses_lines=True)
    text = 'a = "open\nb = 1;\n'
    report = {}
    assert blank(text, delimited=(form,), report=report) == 'a = "' + spaces("open") + "\nb = 1;\n"
    assert report == {"string_reader_declined": [1]}


def test_without_the_rule_a_one_line_forms_hole_ends_at_its_line():
    """The same text, the rule not declared: the hole stops at the first line's
    end, the string cannot close and is declined, and its closing quote on the
    third line opens a string left open there."""
    form = Delimited(r'"', '%s"', escapes=True, single_line=True, hole_open="${", hole_close="}",
                     hole_quotes=("'",))
    report = {}
    blank('a = "${\n  f(x)\n}" + b\n', delimited=(form,), report=report)
    assert report == {"string_reader_declined": [1, 3]}


def test_a_hole_that_crosses_lines_is_refused_for_a_form_that_is_not_one_line():
    """Only a one-line form's hole is held to its line, so the rule means
    nothing elsewhere and is refused."""
    with pytest.raises(ValueError):
        Delimited(r"`", "%s`", hole_open="${", hole_close="}", hole_crosses_lines=True)


def test_a_quote_left_open_in_a_hole_fails_the_hole_when_the_form_says_so():
    """The character literal in the hole meets its line's end before its
    closing quote: the hole cannot be closed, so the span is declined and its
    line recorded.

    Fails for a form that lets the quote end at the line and reads on: the
    hole then closes on the next line and nothing is recorded."""
    form = Delimited(r"`", "%s`", escapes=True, hole_open="${", hole_close="}",
                     hole_quotes=("'",), strict_hole_quotes=True)
    report = {}
    blank("a = `${ c == '\n }` + b;\n", preserve_delimited=(form,), report=report)
    assert report == {"string_reader_declined": [1]}


def test_without_the_rule_a_quote_left_open_in_a_hole_ends_at_its_line():
    """The same text, the rule not declared: the quote ends at its line, the
    hole closes on the next one, and nothing is recorded."""
    report = {}
    blank("a = `${ c == '\n }` + b;\n", preserve_delimited=(TEMPLATE,), report=report)
    assert report == {}


def test_a_quote_that_must_close_is_refused_for_a_form_with_no_hole_quotes():
    """The rule governs the quotes a hole declares, so it is refused without them."""
    with pytest.raises(ValueError):
        Delimited(r"`", "%s`", hole_open="${", hole_close="}", strict_hole_quotes=True)


# ===========================================================================
# Comments inside a hole.
# ===========================================================================

LINE_COMMENT_IN_A_HOLE = ("a = `${ x // } ` ghost\n"
                          " + y }`; /* c */ tail\n")


def test_a_line_comment_in_a_hole_holding_the_holes_closer_declines_the_span():
    """The line comment holds a closing brace and a backtick. Read with the
    comment forms the hole ends on the next line; read without them it ends at
    the brace in the comment. The two readings disagree, so the span is
    declined: read with no hole it ends at the backtick in the comment, the
    rest is read as before, and the line is recorded. The literal's own closing
    backtick then opens a literal that never closes: declined too, on line 2.

    Fails for a walk that trusts the reading with comments alone."""
    report = {}
    view = blank(LINE_COMMENT_IN_A_HOLE, preserve_delimited=(TEMPLATE,), report=report, **COMMENTS)
    assert view == LINE_COMMENT_IN_A_HOLE
    assert report == {"string_reader_declined": [1, 2]}


def test_a_comment_in_a_hole_holding_no_closer_is_read_with_the_comment_forms():
    """A comment holding no brace, backtick or quote ends the hole where the
    code does, read with comments or without: the two readings agree, the
    comment is blanked and nothing is recorded."""
    text = "a = `${ x /* plain words */ + y }`; tail\n"
    report = {}
    view = blank(text, preserve_delimited=(TEMPLATE,), report=report, **COMMENTS)
    assert view == text.replace("/* plain words */", " " * len("/* plain words */"))
    assert report == {}


# A template literal whose hole holds a regular-expression literal, inside a
# class whose closing brace and a later backtick lie further down: a walk that
# takes the comment marker inside the regular expression for a comment ends the
# hole at the method's brace and the literal at the later backtick.
REGEX_HOLDING = (
    "class A {\n"
    "  g() {\n"
    '    return `${ s.replace(%s, "") }`;\n'
    "  }\n"
    "  /* helpers */\n"
    "  lostAfter() { return 1; }\n"
    "}\n"
    "const b = `x`;\n")


@pytest.mark.parametrize("regex", [r"/^https?:\/\//", r"/\/*$/"], ids=["line-marker", "block-marker"])
def test_a_regular_expression_in_a_hole_holding_a_comment_marker_declines_the_span(regex):
    """The regular expression holds `//` or `/*`. Read with comments, the hole
    runs past its own brace; read without, it ends there. The readings
    disagree, so the span is declined and read with no hole: it ends at its own
    backtick, the code after it is code, and the real comment below is blanked.

    Fails for a walk that trusts the reading with comments alone: the literal
    then runs to the backtick on the last line and the methods between are text."""
    text = REGEX_HOLDING % regex
    report = {}
    view = blank(text, preserve_delimited=(TEMPLATE,), report=report, **COMMENTS)
    assert view == text.replace("/* helpers */", " " * len("/* helpers */"))
    assert report == {"string_reader_declined": [3]}


def test_division_in_a_hole_is_code_read_alike_either_way():
    """Two slashes that divide are no comment marker: both readings end the
    hole at its brace, and nothing is recorded."""
    text = "a = `${ a / b / c }`; /* c */ tail\n"
    report = {}
    view = blank(text, preserve_delimited=(TEMPLATE,), report=report, **COMMENTS)
    assert view == text.replace("/* c */", " " * len("/* c */"))
    assert report == {}


def test_a_hole_reads_only_the_comment_forms_the_caller_passed():
    """Read with `#` as the only comment form, the same text holds no comment:
    `//` is code, so the brace after it ends the hole and nothing is blanked.

    Fails for a walk that reads a fixed set of comment forms inside a hole."""
    view = blank(LINE_COMMENT_IN_A_HOLE, preserve_delimited=(TEMPLATE,),
                 line_comments=("#",))
    assert view == LINE_COMMENT_IN_A_HOLE


def test_a_block_comment_inside_a_hole_nests_only_when_the_caller_says_comments_nest():
    """With nesting on, the comment runs to the closer that brings its depth
    back to zero; with nesting off, to the first closer."""
    text = "a = `${ x /* a /* b */ still */ + y }`; tail\n"
    nesting = blank(text, preserve_delimited=(TEMPLATE,), nested_block_comments=True, **COMMENTS)
    first_closer = blank(text, preserve_delimited=(TEMPLATE,), **COMMENTS)
    assert nesting == "a = `${ x " + " " * len("/* a /* b */ still */") + " + y }`; tail\n"
    assert first_closer == "a = `${ x " + " " * len("/* a /* b */") + " still */ + y }`; tail\n"


def test_a_comment_in_the_hole_of_an_inner_span_is_blanked_too():
    """A span inside a hole is read by the same walk, so a comment in its own
    hole reaches the kept view of the outer span."""
    text = "a = `${ f(`in ${ g /* c */ } ner`) }`;\n"
    view = blank(text, preserve_delimited=(TEMPLATE,), **COMMENTS)
    assert view == text.replace("/* c */", " " * len("/* c */"))


# ===========================================================================
# The decline.
# ===========================================================================

OPEN_HOLE = "a\nb = `${ open(\n"


def test_a_span_with_a_hole_that_cannot_be_closed_is_recorded_by_both_views():
    """The hole never closes and no closer follows: the kept view keeps the
    text, the destroying view blanks the body to the text's end, and each
    report carries the line the span opens on."""
    kept_report, destroyed_report = {}, {}
    kept = blank(OPEN_HOLE, preserve_delimited=(TEMPLATE,), report=kept_report)
    destroyed = blank(OPEN_HOLE, delimited=(TEMPLATE,), report=destroyed_report)
    assert kept == OPEN_HOLE
    assert destroyed == "a\nb = `" + " " * len("${ open(") + "\n"
    assert kept_report == {"string_reader_declined": [2]}
    assert destroyed_report == {"string_reader_declined": [2]}


def test_a_span_that_cannot_be_closed_is_read_as_a_form_with_no_hole():
    """The hole's code leaves a quote open to the line's end, so the walk
    cannot close the span. Read with no hole, the span ends at the first
    quote: the text after it on the line is code again, and the line is
    recorded.

    Fails for a walk that keeps the failed reading and runs the span to the
    line's end."""
    text = 'q = $"a {b" + c;\n'
    report = {}
    view = blank(text, delimited=(INTERPOLATED,), report=report)
    assert view == 'q = $"' + " " * len("a {b") + '" + c;\n'
    assert report == {"string_reader_declined": [1]}


def test_an_unclosed_comment_inside_a_hole_declines_the_span_and_marks_nothing_else():
    """A block comment that never closes inside a hole means the hole never
    closes. The span is read with no hole -- it ends at its first backtick --
    and only the decline is recorded: the comment was part of a reading that
    was given up, not a comment of the text."""
    text = "a = `${ x /* never }`; tail\n"
    report = {}
    view = blank(text, preserve_delimited=(TEMPLATE,), report=report, **COMMENTS)
    assert view == text
    assert report == {"string_reader_declined": [1]}


def test_an_inner_span_that_cannot_be_closed_declines_the_outer_one():
    """A span inside a hole whose own hole never closes cannot be closed, so
    neither can the hole it stands in: the outer span is the one recorded.

    Fails for a walk that reads the inner span with no hole and carries on:
    the outer span then closes on a guess and nothing is recorded."""
    text = "a = `${ f(`in ${ g( ` + h) }`; tail\n"
    report = {}
    view = blank(text, preserve_delimited=(TEMPLATE,), report=report)
    assert view == text
    assert report == {"string_reader_declined": [1]}


def test_spans_nested_past_the_depth_bound_decline_and_raise_nothing():
    """Spans may stand in one another's holes only so deep. Nested deeper,
    the innermost is handed back unclosed and every span around it declines:
    the text is read with no hole and its line is recorded. No error is
    raised, whatever the depth.

    Fails with RecursionError for a walk with no bound."""
    depth = 400
    text = "a = " + "`${" * depth + "x" + "}`" * depth + ";\n"
    report = {}
    view = blank(text, preserve_delimited=(TEMPLATE,), report=report)
    assert view == text
    assert report == {"string_reader_declined": [1]}


def test_spans_nested_within_the_depth_bound_are_read_as_one():
    """Forty spans, each in the hole of the one before, are one span: the
    comment in the innermost hole is blanked, so is the real comment after
    the whole of it, and nothing is recorded."""
    depth = 40
    text = "a = " + "`${" * depth + "x /* c */" + "}`" * depth + "; /* d */\n"
    report = {}
    view = blank(text, preserve_delimited=(TEMPLATE,), report=report, **COMMENTS)
    assert view == (text.replace("/* c */", " " * len("/* c */"))
                    .replace("/* d */", " " * len("/* d */")))
    assert report == {}


@pytest.mark.parametrize("depth, declined", [(201, []), (202, [1])],
                         ids=["two-hundred-and-one", "two-hundred-and-two"])
def test_two_hundred_and_one_spans_are_read_and_one_more_declines(depth, declined):
    """The bound is two hundred: a span may stand inside two hundred others.
    Two hundred and one spans, each in the hole of the one before, are read as
    one and nothing is recorded; with one more the outermost declines.

    Fails for a walk whose bound is lower (two hundred and one decline) or
    higher (two hundred and two are read)."""
    text = "a = " + "`${" * depth + "x" + "}`" * depth + ";\n"
    report = {}
    blank(text, preserve_delimited=(TEMPLATE,), report=report)
    assert report.get("string_reader_declined", []) == declined


def test_each_line_is_recorded_once_and_the_lines_ascend():
    """Two spans on two lines give both lines in order; two on one line give
    that line once."""
    two_lines = 'a = $"x {open\nb = 1;\nc = $"y {open\n'
    report = {}
    view = blank(two_lines, delimited=(INTERPOLATED,), report=report)
    assert view == ('a = $"' + " " * len("x {open") + "\nb = 1;\n"
                    'c = $"' + " " * len("y {open") + "\n")
    assert report == {"string_reader_declined": [1, 3]}

    one_line = 'a = $"x {"y" + $"z {open\n'
    report = {}
    blank(one_line, delimited=(INTERPOLATED,), report=report)
    assert report == {"string_reader_declined": [1]}


def test_a_span_of_a_form_with_no_hole_is_never_declined_and_is_marked_unclosed():
    """A raw string that never closes is read as it always was, in both
    views. It is never listed as declined -- only a form that declares a hole
    can hold code the walk failed to read -- and it is marked as a string
    that runs to the end of the text unclosed."""
    text = "x := `never\ny := 1\n"
    report = {}
    blank(text, preserve_delimited=(Delimited(r"`", "%s`", strict_unterminated=True),),
          report=report)
    blank(text, delimited=(Delimited(r"`", "%s`"),), report=report)
    assert report == {"string_unclosed": True}


@pytest.mark.parametrize("key", ["delimited", "preserve_delimited"])
def test_the_walk_is_asked_only_where_a_spans_opener_stands(monkeypatch, key):
    """Over two thousand lines and one template literal, the blanker asks the
    delimited-span walk once -- at the literal's opening backtick -- and at no
    position where no opener stands. Its work then grows with the openers in
    the text, not with the text's length.

    Fails for a blanker that asks the walk at every character."""
    import ambitgraph.symbols as symbols_module
    asked_at = []   # the positions the blanker asked the walk at
    walk = symbols_module._read_delimited

    def counting_walk(text, i, *args):
        asked_at.append(i)
        return walk(text, i, *args)

    monkeypatch.setattr(symbols_module, "_read_delimited", counting_walk)
    lead = "a = 1;\n" * 2000
    text = lead + "b = `x ${ y } z`;\n"
    view = blank(text, **{key: (TEMPLATE,)}, **COMMENTS)
    if key == "delimited":
        assert view == lead + "b = `" + " " * len("x ${ y } z") + "`;\n"
    else:
        assert view == text
    assert asked_at == [len(lead) + len("b = ")]


def test_a_span_that_cannot_be_closed_is_read_the_same_with_no_report():
    """The report is an option: without one the same text is read the same
    way and nothing is raised."""
    assert blank(OPEN_HOLE, preserve_delimited=(TEMPLATE,)) == OPEN_HOLE


# ===========================================================================
# The view that keeps a hole's code.
# ===========================================================================

# JavaScript's template literal as its entry declares it: a quoted string.
QUOTED_TEMPLATE = Delimited(r"`", "%s`", escapes=True, hole_open="${", hole_close="}",
                            hole_quotes=('"', "'"), quoted_string=True)


def spaces(text):
    """Return `text` as the blanker blanks it: every character a space but a newline."""
    return "".join(c if c == "\n" else " " for c in text)


def test_the_code_in_a_hole_is_kept_and_the_strings_text_is_blanked():
    """The hole's code is kept as code: the call stays, the string
    argument inside it is blanked as every string is, and so are the
    literal's text and its hole's two markers. A quoted-string form loses its
    delimiters as it does where strings are blanked; any other form keeps them."""
    text = 'a = `x ${ f("y") } z`;\n'
    kept = blank(text, delimited=(TEMPLATE,), strings=('"',), keep_hole_code=True)
    assert kept == "a = `" + spaces("x ${") + " f(" + spaces('"y"') + ") " + spaces("} z") + "`;\n"
    kept = blank(text, delimited=(QUOTED_TEMPLATE,), strings=('"',), keep_hole_code=True)
    assert kept == "a = " + spaces("`x ${") + " f(" + spaces('"y"') + ") " + spaces("} z`") + ";\n"


def test_a_hole_that_spans_lines_keeps_its_lines():
    """The view keeps the text's length and every newline, inside a hole and out."""
    text = "a = `${\n  require('x')\n}`;\n"
    kept = blank(text, delimited=(TEMPLATE,), strings=("'",), keep_hole_code=True)
    assert kept == "a = `" + spaces("${") + "\n  require(" + spaces("'x'") + ")\n" + spaces("}") + "`;\n"


def test_a_literal_in_a_hole_has_its_text_blanked_and_its_own_holes_code_kept():
    """A literal nested in a hole is a string of the code there: its text is
    blanked, and the code in its own hole is kept in turn."""
    text = "a = `${ f(`in ${ g(1) } ner`) }`;\n"
    kept = blank(text, delimited=(TEMPLATE,), keep_hole_code=True)
    assert kept == ("a = `" + spaces("${") + " f(`" + spaces("in ${") + " g(1) "
                    + spaces("} ner") + "`) " + spaces("}") + "`;\n")


def test_a_comment_in_a_hole_is_blanked_in_the_view_that_keeps_the_holes_code():
    """The hole's code is read with the caller's comment forms, so a comment
    there is blanked like the comment after the literal."""
    text = "a = `${ x /* c */ }`; // d\n"
    kept = blank(text, delimited=(TEMPLATE,), keep_hole_code=True, **COMMENTS)
    assert kept == ("a = `" + spaces("${") + " x " + spaces("/* c */") + " " + spaces("}")
                    + "`; " + spaces("// d") + "\n")


def test_a_declined_span_is_kept_as_it_is_in_the_view_that_keeps_the_holes_code():
    """The walk cannot close the literal, so it is read with no hole, ending at
    its next backtick. That span is kept as it is -- its text is not known to
    be text -- and its line is recorded; the code after it is read as code.
    Where strings are blanked, the same span is blanked."""
    text = "b = `${ open(\n` + c(); // d\n"
    report = {}
    kept = blank(text, delimited=(TEMPLATE,), keep_hole_code=True, report=report, **COMMENTS)
    assert kept == "b = `${ open(\n` + c(); " + spaces("// d") + "\n"
    assert report == {"string_reader_declined": [1]}
    blanked = blank(text, delimited=(TEMPLATE,), **COMMENTS)
    assert blanked == "b = `" + spaces("${ open(\n") + "` + c(); " + spaces("// d") + "\n"


@pytest.mark.parametrize("spec", [TEMPLATE, QUOTED_TEMPLATE, Delimited(r"`", "%s`")],
                         ids=["template", "quoted-template", "no-hole"])
def test_with_no_hole_in_the_text_the_view_is_the_one_that_blanks_strings(spec):
    """Nothing in the text is a hole, so the view keeps nothing the view that
    blanks strings does not: the two are equal, byte for byte."""
    text = "a = `x y` + 'z' // c\n/* d */ e = `\nf`;\n"
    options = dict(delimited=(spec,), strings=("'",), **COMMENTS)
    assert blank(text, keep_hole_code=True, **options) == blank(text, **options)


def test_spans_nested_past_the_depth_bound_are_kept_as_they_are_and_raise_nothing():
    """Nested past the bound, the outermost literal declines: read with no
    hole it ends at the next backtick, and that span is kept as it is. No
    error is raised, the text keeps its length, and the line is recorded.

    Fails with RecursionError for a view that reads holes past the bound."""
    depth = 400
    text = "a = " + "`${" * depth + "x" + "}`" * depth + ";\n"
    report = {}
    kept = blank(text, delimited=(TEMPLATE,), keep_hole_code=True, report=report)
    assert kept.startswith("a = `${`")
    assert len(kept) == len(text)
    assert report == {"string_reader_declined": [1]}


def test_spans_nested_within_the_depth_bound_are_read_hole_by_hole():
    """Forty literals, each in the hole of the one before: every backtick is
    kept, every hole's markers are blanked, and the code in the innermost hole
    is kept. Nothing is recorded."""
    depth = 40
    text = "a = " + "`${" * depth + "x" + "}`" * depth + ";\n"
    report = {}
    kept = blank(text, delimited=(TEMPLATE,), keep_hole_code=True, report=report)
    assert kept == "a = " + "`  " * depth + "x" + " `" * depth + ";\n"
    assert report == {}


# A form with no hole and no quoted-string mark, C++'s raw string: where strings
# are blanked it keeps its opener and closer and loses its body.
RAW_FORM = Delimited(r'R"([a-z]*)\(', ')%s"')

# What the view keeps of a hole's code: each text, the options it is read with
# beside JavaScript's form and `keep_hole_code`, and the view. The code stays;
# a comment is blanked; a string is emitted as the caller's choice for its quote
# emits it -- blanked, its body alone blanked, or kept.
HOLE_CODE_VIEWS = {
    "a-string-holding-comment-markers-a-backtick-and-a-closer": (
        'a = `${ f("a // b ` }") }`;\n', dict(strings=('"',), **COMMENTS),
        "a = " + spaces("`${") + " f(" + spaces('"a // b ` }"') + ") " + spaces("}`") + ";\n"),
    "a-string-open-at-its-lines-end": (
        'a = `${ f("abc\n) }`;\n', dict(strings=('"',)),
        "a = " + spaces("`${") + " f(" + spaces('"abc') + "\n) " + spaces("}`") + ";\n"),
    "a-string-whose-body-alone-is-blanked": (
        'a = `${ f("ab") }`;\n', dict(interior_blank_strings=('"',)),
        "a = " + spaces("`${") + ' f("  ") ' + spaces("}`") + ";\n"),
    "a-string-whose-body-alone-is-blanked-open-at-its-lines-end": (
        'a = `${ f("ab\n) }`;\n', dict(interior_blank_strings=('"',)),
        "a = " + spaces("`${") + ' f("  ' + "\n) " + spaces("}`") + ";\n"),
    "a-string-kept": (
        'a = `${ f("ab") }`;\n', dict(preserve_strings=('"',)),
        "a = " + spaces("`${") + ' f("ab") ' + spaces("}`") + ";\n"),
    "a-comment-in-an-inner-literals-hole": (
        "a = `${ f(`${ x /* c */ }`) }`;\n", dict(**COMMENTS),
        "a = " + spaces("`${") + " f(" + spaces("`${") + " x " + spaces("/* c */") + " "
        + spaces("}`") + ") " + spaces("}`") + ";\n"),
    "a-form-with-no-hole-in-a-hole": (
        'a = `${ f(R"(x)") }`;\n', dict(extra_forms=(RAW_FORM,)),
        "a = " + spaces("`${") + ' f(R"(' + spaces("x") + ')") ' + spaces("}`") + ";\n"),
    "a-bracket-pair-and-a-quoted-closer": (
        'a = `${ {k: "}"} }`;\n', dict(strings=('"',)),
        "a = " + spaces("`${") + " {k: " + spaces('"}"') + "} " + spaces("}`") + ";\n"),
    "a-line-comment-ending-a-holes-line": (
        "a = `${ x // c\n}`;\n", dict(**COMMENTS),
        "a = " + spaces("`${") + " x " + spaces("// c") + "\n" + spaces("}`") + ";\n"),
}


@pytest.mark.parametrize("name", sorted(HOLE_CODE_VIEWS))
def test_the_view_keeps_a_holes_code_as_the_code_view_reads_it(name):
    """Each hole's code is kept as the view that blanks strings reads code:
    a comment blanked, a string emitted by the caller's own choice for its
    quote -- a comment marker, a backtick or a closer inside the string is the
    string's -- a bracket pair kept, a literal or a raw string inside the hole
    emitted as that view emits it, and every newline kept."""
    text, options, expected = HOLE_CODE_VIEWS[name]
    options = dict(options)
    forms = (QUOTED_TEMPLATE,) + options.pop("extra_forms", ())
    assert blank(text, delimited=forms, keep_hole_code=True, **options) == expected


# ===========================================================================
# What the view that keeps a hole's code costs.
# ===========================================================================

def nested_literals(depth):
    """Return a statement holding `depth` template literals, each in the hole of the one before."""
    return "a = " + "`${" * depth + "x" + "}`" * depth + ";\n"


def counting_hole_readings(monkeypatch):
    """Count each reading of a hole by the walk; return the list one entry is appended to per reading."""
    import ambitgraph.symbols as symbols_module
    readings = []   # one entry per reading of a hole, in call order
    read_hole = symbols_module._skip_hole

    def counting_read(*args, **kwargs):
        readings.append(args[1])
        return read_hole(*args, **kwargs)

    monkeypatch.setattr(symbols_module, "_skip_hole", counting_read)
    return readings


def test_the_view_that_keeps_a_holes_code_reads_each_hole_once(monkeypatch):
    """Literals nested twenty and forty deep, read with no comment forms: the
    walk reads each hole once -- twenty readings, then forty -- and the view
    keeps every hole's code from what that one walk found. Its work grows
    with the nesting, not with the nesting's square.

    Fails for a view that reads each hole's code again by blanking it: every
    literal below a hole is then walked once more for each hole above it,
    N(N+1)/2 readings (210, then 820)."""
    readings = counting_hole_readings(monkeypatch)
    counts = []
    for depth in (20, 40):
        readings.clear()
        kept = blank(nested_literals(depth), delimited=(QUOTED_TEMPLATE,), keep_hole_code=True)
        assert kept == "a = " + "   " * depth + "x" + "  " * depth + ";\n"
        counts.append(len(readings))
    assert counts == [20, 40]


def test_the_view_that_keeps_a_holes_code_asks_the_walk_for_the_readings_of_the_view_that_blanks_it(
        monkeypatch):
    """With comment forms each hole is read twice, with them and with none,
    and the second reading of a hole walks every literal below it again: N
    nested literals take N + N(N+1)/2 readings, 230 at twenty and 860 at
    forty. The view that keeps a hole's code asks for exactly the readings of
    the view that blanks the literal whole.

    Fails for a view that reads each hole's code again by blanking it, which
    walks every literal below a hole once more for each hole above it."""
    readings = counting_hole_readings(monkeypatch)
    counts = {"blank": [], "keep": []}
    for depth in (20, 40):
        for view, options in (("blank", {}), ("keep", {"keep_hole_code": True})):
            readings.clear()
            blank(nested_literals(depth), delimited=(QUOTED_TEMPLATE,), **COMMENTS, **options)
            counts[view].append(len(readings))
    assert counts == {"blank": [230, 860], "keep": [230, 860]}
