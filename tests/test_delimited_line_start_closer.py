"""Tests for a string form whose closer counts only where a line begins.

THE FORM. A PHP heredoc (`<<<SQL` … `SQL;`) and nowdoc (`<<<'SQL'` … `SQL;`) end at their
identifier written at the start of a line, after optional spaces or tabs, and not followed
by another identifier character. The identifier elsewhere in the body -- mid-line, or as the
start of a longer word -- is text. A heredoc holds code in `{$...}` and `${...}`; a nowdoc
holds none.

WHAT THE FIELD DOES. `closer_at_line_start` makes the closer count only there. Such a form is
always read by the walk, never by the fast find that knows no lines -- which is why the
nowdoc, with neither escapes nor a hole, still reads its closer rightly.

Specs are built in this file, so each rule is isolated from any language's entry. The views
read are the ones that keep a string's text: the payload a table statement sits in.
"""
from ambitgraph.symbols import Delimited, blank

COMMENT_FORMS = dict(line_comments=("//", "#"), block_comments=(("/*", "*/"),),
                     preserve_strings=('"', "'"))
IDENTIFIER = r"[A-Za-z_][A-Za-z0-9_]*"


def heredoc(**fields):
    """Return a heredoc spec: the identifier echoed as the closer, escapes, and PHP's two hole openers.

    @param fields: further Delimited fields, by name (dict)
    @return: the spec (Delimited)
    """
    return Delimited(r'<<<[ \t]*"?(' + IDENTIFIER + r')"?\r?\n', "%s", escapes=True,
                     hole_open=("{$", "${"), hole_close="}", hole_quotes=("'", '"'),
                     strict_unterminated=True, **fields)


def nowdoc(**fields):
    """Return a nowdoc spec: the identifier echoed as the closer, with neither escapes nor a hole.

    @param fields: further Delimited fields, by name (dict)
    @return: the spec (Delimited)
    """
    return Delimited(r"<<<[ \t]*'(" + IDENTIFIER + r")'\r?\n", "%s",
                     strict_unterminated=True, **fields)


def read(text, spec):
    """Read text with one kept delimited spec and PHP's comment forms; return the view and the report.

    @param text: the source text (str)
    @param spec: the one string form read (Delimited)
    @return: (the view that keeps strings, blank()'s report) (tuple of str and dict)
    """
    report = {}
    return blank(text, preserve_delimited=(spec,), report=report, **COMMENT_FORMS), report


def test_the_field_is_off_unless_a_spec_sets_it():
    assert nowdoc().closer_at_line_start is False
    assert nowdoc(closer_at_line_start=True).closer_at_line_start is True


def test_two_specs_that_differ_only_in_the_field_are_different_specs():
    assert nowdoc() != nowdoc(closer_at_line_start=True)


def test_a_field_value_that_is_not_a_bool_is_refused_when_the_spec_is_built():
    try:
        nowdoc(closer_at_line_start="yes")
    except TypeError as refusal:
        assert "closer_at_line_start must be a bool" in str(refusal)
        return
    raise AssertionError("a non-bool closer_at_line_start was accepted")


def test_a_comment_opener_in_a_heredocs_text_is_text():
    view, report = read('$cmd = <<<SH\nrm -f /var/app/*.tmp\nSH;\nint TAIL = 2;\n/* real */\n',
                        heredoc(closer_at_line_start=True))
    assert "rm -f /var/app/*.tmp" in view
    assert "int TAIL = 2;" in view
    assert "real" not in view
    assert "string_reader_declined" not in report


def test_a_comment_opener_in_a_nowdocs_text_is_text():
    view, _report = read("$cmd = <<<'SH'\nrm -f /var/app/*.tmp\nSH;\nint TAIL = 2;\n/* real */\n",
                         nowdoc(closer_at_line_start=True))
    assert "rm -f /var/app/*.tmp" in view
    assert "int TAIL = 2;" in view
    assert "real" not in view


def test_the_identifier_in_the_middle_of_a_line_does_not_close():
    view, _report = read("$t = <<<'SH'\necho SH /* x */ here\nSH;\nint TAIL = 2;\n/* real */\n",
                         nowdoc(closer_at_line_start=True))
    assert "echo SH /* x */ here" in view
    assert "int TAIL = 2;" in view
    assert "real" not in view


def test_the_identifier_starting_a_longer_word_does_not_close():
    view, _report = read("$t = <<<'SH'\nSHELL /* x */\nSH;\nint TAIL = 2;\n/* real */\n",
                         nowdoc(closer_at_line_start=True))
    assert "SHELL /* x */" in view
    assert "int TAIL = 2;" in view
    assert "real" not in view


def test_an_indented_closer_closes():
    view, _report = read("$t = <<<'SH'\n    a /* x */\n    SH;\nint TAIL = 2;\n/* real */\n",
                         nowdoc(closer_at_line_start=True))
    assert "a /* x */" in view
    assert "int TAIL = 2;" in view
    assert "real" not in view


def test_a_heredocs_hole_reads_its_code():
    """The identifier at a line's start INSIDE a hole is code, not the closer: read as the
    closer, it would end the heredoc early and the `/* y` after it would open a comment
    that runs to the real one, swallowing TAIL."""
    view, report = read("$q = <<<SQL\nx {$f(\nSQL)} /* y\nSQL;\nint TAIL = 2;\n/* real */\n",
                        heredoc(closer_at_line_start=True))
    assert "/* y" in view
    assert "int TAIL = 2;" in view
    assert "real" not in view
    assert "string_reader_declined" not in report


def test_a_heredocs_hole_is_read_twice_and_declined_when_the_two_disagree():
    _view, report = read("$q = <<<T\n{$f(1, // note }\n 2)}\nT;\nint TAIL = 2;\n",
                         heredoc(closer_at_line_start=True))
    assert report.get("string_reader_declined") == [1]


def test_an_unterminated_nowdoc_blanks_the_rest_of_the_file():
    """The identifier stands in the body only mid-line and as the start of a longer word, never
    alone where a line begins: the span never closes, and what follows its opener is blanked
    rather than kept, so neither the code nor a comment after it is read as text, and the report
    says the string never closed. A closer counted anywhere ends the span at the mid-line `SH`
    and keeps the next line as code."""
    view, report = read("$t = <<<'SH'\nrm /x SH\nSHELL off\n/* CREATE TABLE ghost (id INT) */\n",
                        nowdoc(closer_at_line_start=True))
    assert "ghost" not in view
    assert "rm /x" not in view
    assert "SHELL off" not in view
    assert report == {"string_unclosed": True}
