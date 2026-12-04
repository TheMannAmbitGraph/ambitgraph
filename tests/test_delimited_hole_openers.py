"""Tests for a string form whose hole may be opened by more than one marker.

THE FORM. A PHP double-quoted string holds code in `{$...}` and in `${...}`: two openers,
one closer. A spec gives its openers as a tuple; a single opener is still given as one
string and stays one.

WHAT THE WALK OWES SUCH A FORM. Each opener opens a hole of its own length: the walk
steps past the marker that matched, never past a length taken from the tuple. The pins
that hold this use markers of different lengths, since two markers of the same length
would read alike either way.

Specs are built in this file, so each rule is isolated from any language's entry.
"""
from ambitgraph.symbols import Delimited, blank

COMMENT_FORMS = dict(line_comments=("//", "#"), block_comments=(("/*", "*/"),),
                     strings=("'",))


def double_quoted(openers, **fields):
    """Return a double-quoted string spec whose holes open at the given markers and close at `}`.

    @param openers: the hole's opening markers (tuple of str, or one str)
    @param fields: further Delimited fields, by name (dict)
    @return: the spec (Delimited)
    """
    return Delimited(r'"', '%s"', escapes=True, hole_open=openers, hole_close="}",
                     hole_quotes=("'", '"'), **fields)


def read(text, spec, **options):
    """Blank text with one delimited spec and PHP's comment forms; return the view and the report.

    @param text: the source text (str)
    @param spec: the one string form read (Delimited)
    @param options: further blank() options, by name (dict)
    @return: (the blanked text, blank()'s report) (tuple of str and dict)
    """
    report = {}
    return blank(text, delimited=(spec,), report=report, **COMMENT_FORMS, **options), report


def refusal_of(openers):
    """Return the error building a spec with these openers raises, or None when none is raised.

    @param openers: the hole's opening markers (tuple)
    @return: the raised error (ValueError or TypeError or None)
    """
    try:
        double_quoted(openers)
    except (ValueError, TypeError) as refusal:
        return refusal
    return None


def test_several_markers_are_kept_as_given():
    assert double_quoted(("{$", "${")).hole_open == ("{$", "${")


def test_a_single_marker_stays_a_single_string():
    assert double_quoted("${").hole_open == "${"


def test_an_empty_marker_among_several_is_refused_when_the_spec_is_built():
    refusal = refusal_of(("{$", ""))
    assert isinstance(refusal, ValueError)
    assert "hole_open" in str(refusal)


def test_a_marker_that_is_not_text_is_refused_when_the_spec_is_built():
    refusal = refusal_of(("{$", 3))
    assert isinstance(refusal, (ValueError, TypeError))
    assert "hole_open" in str(refusal)


def test_each_marker_opens_a_hole_of_its_own_length():
    """`{` is one character long and `${` two: the hole that `{` opens starts right after
    it, so the inner `"/*"` is a string in the hole's code and the real comment below is
    the only comment."""
    view, report = read('$x = "{"/*"}"; int TAIL = 2;\n/* real */\n', double_quoted(("${", "{")))
    assert "string_reader_declined" not in report
    assert "int TAIL = 2;" in view
    assert "real" not in view


def test_the_code_kept_from_a_hole_starts_after_the_marker_that_opened_it():
    """The view that keeps a hole's code keeps exactly the code between the marker and the
    closer, whichever marker opened it."""
    view, _report = read('$x = "{ab}";\n', double_quoted(("${", "{")), keep_hole_code=True)
    assert '" ab "' in view


def test_a_hole_opened_by_the_second_marker_reads_its_code():
    view, report = read('$p = "${a["/*"]}/x"; int TAIL = 2;\n/* real */\n',
                        double_quoted(("{$", "${")))
    assert "string_reader_declined" not in report
    assert "int TAIL = 2;" in view
    assert "real" not in view


def test_a_hole_opened_by_the_second_marker_is_read_twice_and_declined_when_the_two_disagree():
    """A comment in the hole that holds the hole's closer ends the hole in one place read with
    comments and in another read without: the span is declined, never closed on a guess."""
    _view, report = read('$p = "${a // }\n b}"; int TAIL = 2;\n', double_quoted(("{$", "${")))
    assert report.get("string_reader_declined") == [1]
