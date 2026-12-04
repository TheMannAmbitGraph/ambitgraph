"""Tests for a delimited form whose hole opener and escape are built from its opener's capture.

A form such as Swift's `#"…"#` takes its closer from its opener: `#"` closes at `"#`, `##"` at
`"##`. Its hole opener and its escape follow the same count of `#`: in `#"…"#` code opens at
`\\#(` and an escape is `\\#` before one character, while a bare `\\(` or `\\` is text. A spec
says so by writing `%s` in `hole_open` and in `escape_marker`; both are filled from the opener's
capture, exactly as the closer is.

THE BINDING. `Delimited.for_capture` returns the spec itself when none of its fields is a
template, so every form that declares none is read exactly as before; otherwise it returns a
frozen copy with the markers filled.

THE ORDER. At one index the walk tries the hole before the escape, because this hole opener
begins with the escape's character: tried the other way round, `\\(` would be read as an
escaped parenthesis and no hole would ever open.

Every spec here is built inside its test, so a refusal or a missing field fails that test alone.
"""
import pytest

from ambitgraph import langs
from ambitgraph import symbols as sym
from ambitgraph.symbols import Delimited


def line_form():
    """Return a one-line form whose closer, hole opener and escape are built from its capture.

    @return: the spec (Delimited)
    """
    return Delimited(r'(#*)"', '"%s', escapes=True, escape_marker="\\%s", single_line=True,
                     hole_open="\\%s(", hole_close=")")


def span_end(text, spec):
    """Return where the span opening at index 0 of `text` ends, and whether its closer was found.

    @param text: the source text, a span's opener at index 0 (str)
    @param spec: the one form tried (Delimited)
    @return: (the index just past the span, whether it closed) (tuple of int and bool)
    """
    span = sym._match_delimited(text, 0, (spec,))
    return span.end, span.closer_start != span.end


def every_table_spec():
    """Yield every delimited spec the lexical tables declare, with the entry that declares it.

    @return: (entry key, spec) pairs (generator of tuple of str and Delimited)
    """
    for table in (langs._LANG_BLANK_CONFIG, langs._GRAMMARLESS_BLANK_CONFIG,
                  langs._LANG_INTERIOR_BLANK_CONFIG):
        for key, entry in table.items():
            for spec in entry.get("delimited", ()) + entry.get("preserve_delimited", ()):
                yield key, spec


def test_a_hole_opens_at_the_marker_with_the_openers_own_count():
    """In `#"…"#` the hole opens at `\\#(`, so the string `"#"` inside the hole's code is read as a
    string there and its `"#` does not close the outer form: the span ends at the last `"#`.
    A hole marker read as fixed text would never match, and the span would close inside the hole."""
    text = '#"a \\#(g("#")) b"# tail'
    assert span_end(text, line_form()) == (text.index('"# tail') + 2, True)


def test_a_hole_marker_with_another_count_of_hashes_is_text():
    """In `##"…"##` the text `\\#(` holds one `#` too few, so it opens no hole: the span closes at
    `"##`. Read as a hole, its code would take the closer's quote for a string's opener, and the
    span would never close."""
    text = '##"a \\#( b"## tail'
    assert span_end(text, line_form()) == (text.index('"## tail') + 3, True)


def test_the_escape_takes_the_forms_own_count_of_hashes():
    """In `#"…"#` the escape is `\\#` before one character, so `\\#"` is an escaped quote and the
    `"#` it begins closes nothing. A bare-backslash escape would step over `\\#` and close there."""
    text = '#"a \\#"# b"# tail'
    assert span_end(text, line_form()) == (text.index('"# tail') + 2, True)


def test_a_bare_backslash_escapes_nothing_in_a_form_with_hashes():
    """In `#"…"#` a backslash with no `#` after it is text, so the `"#` right after it closes the
    span. A bare-backslash escape would step over the quote and find no closer on the line."""
    text = '#"C:\\"# tail'
    assert span_end(text, line_form()) == (text.index('"# tail') + 2, True)


def test_with_no_hashes_the_hole_is_tried_before_the_escape():
    """With no `#` the hole opener `\\(` begins with the escape `\\`. The hole is tried first, so the
    string inside the hole's code holds a quote that does not end the outer form."""
    text = '"a \\(g(")")) b" tail'
    assert span_end(text, line_form()) == (text.index('" tail') + 1, True)


def test_an_escaped_backslash_before_a_parenthesis_opens_no_hole():
    """`\\\\(` is an escaped backslash and then text: the escape is read at the first backslash, and
    the second one, consumed with it, cannot begin a hole. The span closes at the first quote."""
    text = '"a \\\\(b" tail'
    assert span_end(text, line_form()) == (text.index('" tail') + 1, True)


def test_a_spec_with_no_template_is_bound_to_itself():
    """Every form the tables declare whose markers hold no capture place is bound to the spec
    itself, whatever the capture: such a form is read exactly as before by construction."""
    plain = [(key, spec) for key, spec in every_table_spec()
             if "%s" not in "".join((spec.hole_open,) if isinstance(spec.hole_open, str)
                                    else spec.hole_open)]
    assert plain
    for key, spec in plain:
        assert spec.for_capture("") is spec, key
        assert spec.for_capture("##") is spec, key


def test_a_bound_copy_carries_the_filled_markers_and_is_reused():
    """Binding fills the hole opener and the escape with the capture and leaves every other
    field as it was; binding the same spec to the same capture twice gives the same object."""
    spec = line_form()
    bound = spec.for_capture("#")
    assert bound.hole_open == "\\#("
    assert bound.escape_marker == "\\#"
    assert (bound.pattern, bound.closer, bound.single_line, bound.hole_close) == (
        spec.pattern, spec.closer, spec.single_line, spec.hole_close)
    assert line_form().for_capture("#") is bound
    assert spec.for_capture("").hole_open == "\\("
    assert spec.for_capture("").escape_marker == "\\"


def test_two_forms_differing_only_in_their_escape_are_two_forms():
    """The escape marker is part of a spec's identity: equality and hashing read it."""
    first = Delimited(r'(#*)"', '"%s', escapes=True, escape_marker="\\%s")
    second = Delimited(r'(#*)"', '"%s', escapes=True)
    assert first != second
    assert hash(first) != hash(second)


def test_a_hole_template_with_no_capture_is_refused():
    """A capture place in a hole opener whose form's opener captures nothing could never be
    filled: refused at construction."""
    with pytest.raises(ValueError) as refusal:
        Delimited(r'"', '%s"', hole_open="\\%s(", hole_close=")")
    assert "hole_open" in str(refusal.value)


def test_an_escape_template_with_no_capture_is_refused():
    """The same for the escape marker."""
    with pytest.raises(ValueError) as refusal:
        Delimited(r'"', '%s"', escapes=True, escape_marker="\\%s")
    assert "escape_marker" in str(refusal.value)


def test_an_escape_marker_without_escapes_is_refused():
    """An escape marker on a form that honours no escape would be accepted and mean nothing."""
    with pytest.raises(ValueError) as refusal:
        Delimited(r'(#*)"', '"%s', escape_marker="\\%s")
    assert "escape_marker" in str(refusal.value)


def test_an_escape_marker_that_is_not_text_is_refused():
    """The escape marker is text: anything else would fail mid-scan, so it fails here."""
    with pytest.raises(ValueError) as refusal:
        Delimited(r'(#*)"', '"%s', escapes=True, escape_marker=1)
    assert "escape_marker" in str(refusal.value)
