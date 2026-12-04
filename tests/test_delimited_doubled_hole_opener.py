"""Tests for the one string form that writes a literal hole opener by doubling it.

THE RULE, AND WHOSE IT IS. In a C# interpolated string `{` opens a hole and `{{` is a
literal brace in the text (`$"a {{ b"` is the text `a { b`). That reading belongs to C#'s
forms, so it is a field of the spec, `doubled_hole_escapes`, off by default: a spec that
does not set it reads a doubled opener as a hole opening, followed by the hole's code.

WHY THE PINS READ THE REPORT. A spec that does not set the field opens a hole at `{{`, the
hole cannot close on the string's own line, and the walk declines the span -- which then
reads as the same form with no hole, the very view a doubled-opener reading gives. So the
view cannot tell the two readings apart; the decline report can, and the pins read it.

Specs are built in this file, so each rule is isolated from any language's entry.
"""
from ambitgraph.symbols import Delimited, blank
from ambitgraph import langs

COMMENT_FORMS = dict(line_comments=("//",), block_comments=(("/*", "*/"),),
                     strings=('"', "'"))


def interpolated(**fields):
    """Return a C#-shaped one-line interpolated string spec, with any extra fields given.

    @param fields: further Delimited fields, by name (dict)
    @return: the spec (Delimited)
    """
    return Delimited(r"\$()\"", '"%s', escapes=True, single_line=True,
                     hole_open="{", hole_close="}", hole_quotes=('"', "'"), **fields)


def interpolated_verbatim(**fields):
    """Return a C#-shaped verbatim interpolated string spec, which may span lines.

    @param fields: further Delimited fields, by name (dict)
    @return: the spec (Delimited)
    """
    return Delimited(r"(?:\$@|@\$)()\"", '"%s', doubled_closer_escapes=True,
                     hole_open="{", hole_close="}", hole_quotes=('"', "'"), **fields)


def read(text, spec):
    """Blank text with one delimited spec and the C-style comment forms; return the view and the report.

    @param text: the source text (str)
    @param spec: the one string form read (Delimited)
    @return: (the blanked text, blank()'s report) (tuple of str and dict)
    """
    report = {}
    return blank(text, delimited=(spec,), report=report, **COMMENT_FORMS), report


def test_the_field_is_off_unless_a_spec_sets_it():
    assert interpolated().doubled_hole_escapes is False
    assert interpolated(doubled_hole_escapes=True).doubled_hole_escapes is True


def test_two_specs_that_differ_only_in_the_field_are_different_specs():
    """Equality and the hash are what the spec compiler's cache is keyed on: a field left
    out of them would hand one spec's compiled reading to the other."""
    assert interpolated() != interpolated(doubled_hole_escapes=True)


def test_a_field_value_that_is_not_a_bool_is_refused_when_the_spec_is_built():
    """The refusal must be the bool check's own, naming the field -- an unknown keyword
    is a TypeError too, and would pass this test for the wrong reason."""
    try:
        interpolated(doubled_hole_escapes=1)
    except TypeError as refusal:
        assert "doubled_hole_escapes must be a bool" in str(refusal)
        return
    raise AssertionError("a non-bool doubled_hole_escapes was accepted")


def test_a_doubled_opener_in_a_one_line_form_that_says_so_is_text():
    view, report = read('var s = $"a {{ b"; int TAIL = 2;\n',
                        interpolated(doubled_hole_escapes=True))
    assert "string_reader_declined" not in report
    assert "int TAIL = 2;" in view


def test_a_doubled_opener_in_a_one_line_form_that_does_not_say_so_opens_a_hole():
    view, report = read('var s = $"a {{ b"; int TAIL = 2;\n', interpolated())
    assert report.get("string_reader_declined") == [1]
    assert "int TAIL = 2;" in view


def test_a_doubled_opener_in_a_form_across_lines_that_says_so_is_text():
    view, report = read('var s = $@"a {{ b"; int TAIL = 2;\n',
                        interpolated_verbatim(doubled_hole_escapes=True))
    assert "string_reader_declined" not in report
    assert "int TAIL = 2;" in view


def test_a_doubled_opener_in_a_form_across_lines_that_does_not_say_so_opens_a_hole():
    view, report = read('var s = $@"a {{ b"; int TAIL = 2;\n', interpolated_verbatim())
    assert report.get("string_reader_declined") == [1]
    assert "int TAIL = 2;" in view


def test_a_template_literal_does_not_read_a_doubled_opener_as_text():
    """JavaScript writes no literal `${` by doubling it, so its form leaves the field off: at
    `${${` a hole opens, the comment inside it is blanked as the hole's code, and the literal
    closes with nothing recorded. Read as text, the doubled opener would keep the comment."""
    (template,) = langs._LANG_BLANK_CONFIG["js"]["preserve_delimited"]
    assert template.doubled_hole_escapes is False
    report = {}
    view = blank("const t = `a ${${ b /* c */ }} d`;\n", preserve_delimited=(template,),
                 report=report, **COMMENT_FORMS)
    assert "/* c */" not in view
    assert "`a ${${ b" in view and "}} d`;" in view
    assert report == {}
