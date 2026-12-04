"""Tests for a one-line form whose escape may not take its line end.

In a one-line form that honours escapes, an escape is a backslash (or the form's own escape
marker) and the one character after it. Where the language has no line continuation in such a
string, a backslash before the line end escapes nothing: the form ends at its line, as a
one-line form that never closes does. A form says so with `escape_stops_at_line_end`. A form
that does not say so reads as before, its escape taking whatever character follows, the line
feed included.

The flag governs a one-line form that honours escapes, and is refused on any other form.
Every one-line form that honours escapes is named here, with the reading it gives a backslash
before its line end, so a form added later says which reading it takes.

Every spec here is built inside its test, so a refusal or a missing field fails that test alone.
"""
import pytest

from ambitgraph import langs
from ambitgraph import symbols as sym
from ambitgraph.symbols import Delimited

# the one-line forms that honour escapes and keep the escape over the line end, each with its
# table, entry key and opener pattern, the text that opens it and the text that closes it
CARRYING_FORMS = (
    ("_GRAMMARLESS_BLANK_CONFIG", ".php", '"', '"', '"'),
    ("_GRAMMARLESS_BLANK_CONFIG", ".php", "`", "`", "`"),
    ("_GRAMMARLESS_BLANK_CONFIG", ".cs", r'\$()"', '$"', '"'),
    ("_GRAMMARLESS_BLANK_CONFIG", ".kt", '"', '"', '"'),
    ("_GRAMMARLESS_BLANK_CONFIG", ".kts", '"', '"', '"'),
)
# the one-line forms that honour escapes and stop the escape at the line end
STOPPING_FORMS = (("_LANG_BLANK_CONFIG", "swift", r'(#*)"'),
                  ("_LANG_BLANK_CONFIG", "rs", r"""'(?=(?:[^'\\\r\n]|\\(?:x[0-9A-Fa-f]{2}|u\{(?:[0-9A-Fa-f]_*){1,6}\}|[^\r\n]))')"""))


def span_end(text, spec):
    """Return where the span opening at index 0 of `text` ends, and whether its closer was found.

    @param text: the source text, a span's opener at index 0 (str)
    @param spec: the one form tried (Delimited)
    @return: (the index just past the span, whether it closed) (tuple of int and bool)
    """
    span = sym._match_delimited(text, 0, (spec,))
    return span.end, span.closer_start != span.end


def every_table_spec():
    """Yield every delimited spec the lexical tables declare, with its table and entry key.

    @return: (table name, entry key, spec) triples (generator of tuple of str, str and Delimited)
    """
    for name in ("_LANG_BLANK_CONFIG", "_GRAMMARLESS_BLANK_CONFIG", "_LANG_INTERIOR_BLANK_CONFIG"):
        for key, entry in getattr(langs, name).items():
            for spec in entry.get("delimited", ()) + entry.get("preserve_delimited", ()):
                yield name, key, spec


def test_a_form_that_stops_its_escape_at_the_line_end_ends_at_that_line():
    """In `"ab\\` and a line end, the escape does not take the line feed: the span ends at the
    line feed with no closer, and the quote on the next line closes nothing."""
    spec = Delimited('"', '%s"', escapes=True, single_line=True, escape_stops_at_line_end=True)
    text = '"ab\\\ncd"'
    assert span_end(text, spec) == (text.index("\n"), False)


def test_a_form_that_does_not_set_the_flag_carries_its_escape_over_the_line_end():
    """The same form without the flag reads as before: the escape takes the line feed and the
    span closes at the quote on the next line."""
    spec = Delimited('"', '%s"', escapes=True, single_line=True)
    text = '"ab\\\ncd"'
    assert span_end(text, spec) == (len(text), True)


def test_the_flag_is_refused_on_a_form_that_may_cross_its_line():
    """A form that is not one-line already crosses its line ends, so the flag would mean nothing."""
    with pytest.raises(ValueError, match="escape_stops_at_line_end"):
        Delimited('"', '%s"', escapes=True, escape_stops_at_line_end=True)


def test_the_flag_is_refused_on_a_form_that_honours_no_escape():
    """A form that honours no escape has no escape to stop, so the flag would mean nothing."""
    with pytest.raises(ValueError, match="escape_stops_at_line_end"):
        Delimited('"', '%s"', single_line=True, hole_open="{", hole_close="}",
                  escape_stops_at_line_end=True)


def test_the_flag_must_be_a_bool():
    """A value that is not a bool is refused when the form is built, as for every flag."""
    with pytest.raises(TypeError, match="escape_stops_at_line_end must be a bool"):
        Delimited('"', '%s"', escapes=True, single_line=True, escape_stops_at_line_end=1)


def test_two_forms_differing_only_in_the_flag_are_two_forms():
    """The flag is part of a form's identity, so a form that sets it is never taken for one that
    does not, in an equality test or in a cache keyed on forms."""
    stopping = Delimited('"', '%s"', escapes=True, single_line=True, escape_stops_at_line_end=True)
    carrying = Delimited('"', '%s"', escapes=True, single_line=True)
    assert stopping != carrying
    assert len({stopping, carrying}) == 2


def test_the_forms_that_stop_an_escape_at_the_line_end_are_exactly_these():
    """Swift's one-line form and Rust's character literal set the flag: neither has a line
    continuation. A form that gains or loses it without a deliberate edit here turns this red."""
    found = sorted((name, key, spec.pattern) for name, key, spec in every_table_spec()
                   if spec.escape_stops_at_line_end)
    assert found == sorted(STOPPING_FORMS)


@pytest.mark.parametrize("table,key,pattern,opener,closer", CARRYING_FORMS,
                         ids=["php-quote", "php-backtick", "cs-interpolated", "kt-quote",
                              "kts-quote"])
def test_the_other_one_line_escaping_forms_carry_an_escape_over_the_line_end(
        table, key, pattern, opener, closer):
    """Each of these forms keeps the reading it had before the flag existed: the escape takes the
    line feed and the span closes on the next line. Whether that is right is a question of each
    language's own rule; a change to it moves this pin first."""
    spec = next(spec for name, entry_key, spec in every_table_spec()
                if (name, entry_key, spec.pattern) == (table, key, pattern))
    text = opener + "ab\\\ncd" + closer
    assert span_end(text, spec) == (len(text), True)


def test_every_one_line_escaping_form_is_named_here():
    """Every one-line form that honours escapes is in one of the two lists above, so a form added
    later states how it reads a backslash before its line end."""
    found = sorted((name, key, spec.pattern) for name, key, spec in every_table_spec()
                   if spec.single_line and spec.escapes)
    named = sorted(STOPPING_FORMS + tuple(form[:3] for form in CARRYING_FORMS))
    assert found == named
