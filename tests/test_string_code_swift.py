'''Standing pins for how the engine reads Swift's strings: every form, through Swift's own entry.

THE FORMS. Swift writes a string in four ways, each with N >= 0 `#` around its quotes:
  `"…"` and `#"…"#`              one line; its code, in an interpolation, stays on that line too;
  three quotes and `#` + three quotes   many lines; the opener ends its line, and the first
                                 closer met closes it. With `#`s, three quotes open many lines
                                 only when their line holds no later quote followed by the
                                 opener's own `#`s: `#"""#` is a one-line raw string.
An interpolation opens at a backslash, the form's own N `#` and `(`, and holds Swift code up to
the parenthesis that pairs with it. An escape is a backslash and the same N `#`, before one
character; in a form with `#`, a bare backslash is text. Swift has no character literal.

WHAT A FIRST-QUOTE READER GETS WRONG. A quote inside an interpolation ends the outer string, so
the inner string's text is read as code and the code after it as text: a comment opener there
hides a statement, and a comment in the interpolation's code is kept as string text.

THE VIEWS. The code view blanks every string, quotes and all. The comments-only view, which the
table plane reads, keeps every string's text and blanks the comments in its interpolations. The
gate-matching view reads Swift the same way. An expected view below is built by a helper written
in this file from spans it names, never by calling the blanker.

DELIMITED WITH TRIPLED SINGLE QUOTES ON PURPOSE: the fixtures spell Swift's three-quote marker.
'''
from ambitgraph import langs
from ambitgraph import symbols as sym
from ambitgraph import tables


def blanked(text, *spans):
    """Return `text` with every character inside the given spans replaced by a space, newlines kept.

    @param text: the source text (str)
    @param spans: (first index, index past the last) pairs to blank (tuple of tuple of int)
    @return: the text, same length and same newlines (str)
    """
    characters = list(text)
    for start, end in spans:
        for index in range(start, end):
            if characters[index] != "\n":
                characters[index] = " "
    return "".join(characters)


def span_of(text, piece):
    """Return the (start, end) pair of the one place `piece` occurs in `text`.

    @param text: the source text (str)
    @param piece: a substring that occurs in it exactly once (str)
    @return: (its first index, the index past it) (tuple of int)
    """
    assert text.count(piece) == 1, piece
    start = text.index(piece)
    return start, start + len(piece)


def comments_only_report(text):
    """Return the report the comments-only view writes for one Swift text.

    @param text: Swift source (str)
    @return: the report (dict)
    """
    report = {}
    sym.blank_comments_only(".swift", text, report=report)
    return report


# The four forms, each holding an interpolation whose code holds a string; the one-line string
# also holds a comment in its interpolation. A line comment closes the file.
STRING_A = r'"one \(f("x") /* c */) two"'
STRING_B = r'#"raw \#(g("y")) text"#'
STRING_M = '"""\n    multi \\(h("z")) line\n    """'
STRING_R = '#"""\n    raw multi \\#(k("w")) line\n    """#'
FORMS = ("let a = " + STRING_A + "\n"
         "let b = " + STRING_B + "\n"
         "let m = " + STRING_M + "\n"
         "let r = " + STRING_R + "\n"
         "let after = 1 // tail\n")


def test_the_code_view_blanks_each_form_whole():
    """Each of the four strings is blank from its opener to its closer, interpolations and all;
    the line comment is blank; every other character is kept. A first-quote reader ends the
    one-line string at the quote inside its interpolation and keeps `x` as code."""
    expected = blanked(FORMS, span_of(FORMS, STRING_A), span_of(FORMS, STRING_B),
                       span_of(FORMS, STRING_M), span_of(FORMS, STRING_R),
                       span_of(FORMS, "// tail"))
    assert sym.blank_for_ext(".swift", FORMS) == expected
    assert "let after = 1" in expected


def test_the_comments_only_view_keeps_each_form_and_blanks_a_comment_in_its_code():
    """Every string's text is kept, the raw forms' included; the comment written in the one-line
    string's interpolation is blank, as is the line comment. A raw string kept here is where a
    table statement written in one is read."""
    expected = blanked(FORMS, span_of(FORMS, "/* c */"), span_of(FORMS, "// tail"))
    assert sym.blank_comments_only(".swift", FORMS) == expected


def test_the_gate_matching_view_keeps_each_form_and_blanks_a_comment_in_its_code():
    """The gate-matching view reads the same: string text kept, the interpolation's comment
    blank. A first-quote reader keeps that comment as string text."""
    expected = blanked(FORMS, span_of(FORMS, "/* c */"), span_of(FORMS, "// tail"))
    assert sym.blank_for_gate_matching(".swift", FORMS) == expected


def test_a_comment_opener_in_a_string_inside_an_interpolation_hides_nothing():
    """The pattern string inside the interpolation spells two block-comment openers; they are
    string text, so the real comment on the next line ends where it ends and the code after it
    is read, in every view. With block comments counted by depth and strings read by their
    first quote, the openers would raise the depth and blank the rest of the file."""
    string = r'"\(root)\(recursive ? "/**/*.swift" : "/*.swift")"'
    text = "let p = " + string + "\n/* helpers */\nlet real = 1\n"
    comment = span_of(text, "/* helpers */")
    assert sym.blank_for_ext(".swift", text) == blanked(text, span_of(text, string), comment)
    assert sym.blank_comments_only(".swift", text) == blanked(text, comment)
    assert sym.blank_for_gate_matching(".swift", text) == blanked(text, comment)


def test_a_hole_opens_only_at_the_forms_own_count_of_hashes():
    """In `##"…"##` the text `\\#(` holds one `#` too few and opens no hole: the string closes at
    its own closer and is kept whole; the next line is code."""
    string = r'##"a \#( b"##'
    text = "let s = " + string + "\nlet real = 1\n"
    assert sym.blank_comments_only(".swift", text) == text
    assert sym.blank_for_ext(".swift", text) == blanked(text, span_of(text, string))


def test_a_one_line_string_that_never_closes_ends_at_its_line():
    """A one-line string with no closer on its line ends at that line, and the next line is read
    as code. It holds code, so it is listed as declined, never marked as unclosed."""
    opener = '#"never closed'
    text = "let s = " + opener + "\nlet real = 1\n"
    assert sym.blank_for_ext(".swift", text) == blanked(text, span_of(text, opener))
    assert comments_only_report(text) == {"string_reader_declined": [1]}


def test_a_many_line_string_that_never_closes_is_blank_to_the_end_in_the_comments_only_view():
    """A three-quote string with no closer keeps its opener and blanks everything after it in the
    view that keeps string text, so the comment in its tail is never read as text and the
    statement after it is not read as code. It is listed as declined."""
    text = 'let s = """\nnever closed // note\nlet real = 1\n'
    body_start = text.index('"""') + 3
    assert sym.blank_comments_only(".swift", text) == blanked(text, (body_start, len(text)))
    assert comments_only_report(text) == {"string_reader_declined": [1]}


def test_a_raw_string_holding_one_quote_is_read_on_its_own_line():
    '''`#"""#` is a one-line raw string holding one quote, as Swift reads it: three quotes after a
    `#` open many lines only when no quote followed by the opener's `#` comes later on their
    line. Read as a three-quote opener it never closes, and every line after it is lost.'''
    string = '#"""#'
    text = "let q = " + string + "\nlet one = 1 /* note */\nlet t = \"two\"\n"
    comment = span_of(text, "/* note */")
    assert sym.blank_for_ext(".swift", text) == blanked(
        text, span_of(text, string), comment, span_of(text, '"two"'))
    assert sym.blank_comments_only(".swift", text) == blanked(text, comment)
    assert sym.blank_for_gate_matching(".swift", text) == blanked(text, comment)
    assert comments_only_report(text) == {}


def test_a_statement_after_a_raw_string_holding_one_quote_reaches_the_table_plane(tmp_path):
    '''The line after `#"""#` is read, so its statement is recorded and nothing is declined.'''
    (tmp_path / "file.swift").write_text(
        'let q = #"""#\n'
        'db.execute("CREATE TABLE after_quote (id INT)")\n',
        encoding="utf-8", newline="\n")
    result = tables.build_tables(tmp_path, ["file.swift"])
    names = sorted(str(row.get("table")) for row in result["tables"])
    assert "after_quote" in names
    assert "string_reader_declined" not in result


def test_a_hashed_three_quote_opener_with_its_closer_on_its_line_is_a_one_line_string():
    '''`#"""a"#` is one line too: Swift finds `"#` later on the opener's line and reads a raw
    string holding `""a`. The next line is code, and its comment is a comment.'''
    string = '#"""a"#'
    text = "let s = " + string + "\nlet real = 1 // tail\n"
    assert sym.blank_for_ext(".swift", text) == blanked(
        text, span_of(text, string), span_of(text, "// tail"))
    assert comments_only_report(text) == {}


def test_a_hashed_three_quote_opener_that_ends_its_line_opens_a_many_line_string():
    '''With nothing after it on its line, `#"""` opens a many-line raw string that runs to its own
    `"""#`: a `"#` on a later line of its text closes nothing.'''
    string = '#"""\n    a "# b\n    """#'
    text = "let s = " + string + "\nlet real = 1\n"
    assert sym.blank_for_ext(".swift", text) == blanked(text, span_of(text, string))
    assert sym.blank_comments_only(".swift", text) == text
    assert comments_only_report(text) == {}


def test_three_quotes_with_no_hash_open_a_many_line_string_whatever_follows_them():
    '''With no `#`, three quotes always open a many-line string, as Swift's lexer opens one: a
    quote later on the opener's line closes nothing, and the string runs to its own `"""`. Swift
    reports text after the opener as an error; the reader reads the string Swift reads.'''
    string = '""" a "b"\n    c\n    """'
    text = "let s = " + string + "\nlet real = 1\n"
    assert sym.blank_for_ext(".swift", text) == blanked(text, span_of(text, string))


# a one-line string whose line ends with a backslash, a comment on the next line, then code
BACKSLASH_AT_LINE_END = 'let s = "one \\\n/* note */ let t = "two"\nlet three = 3\n'


def test_a_backslash_before_a_one_line_strings_line_end_does_not_carry_it_on():
    """A backslash before a one-line string's line end escapes nothing in Swift: the string ends
    at its line and is listed as declined, and the next line is code, so the comment written
    there is a comment in every view. Carried onto that line, the string would keep the
    comment as its text."""
    text = BACKSLASH_AT_LINE_END
    comment = span_of(text, "/* note */")
    second_line = text.index("\n") + 1   # where the line after the string begins
    assert sym.blank_for_ext(".swift", text) == blanked(
        text, span_of(text, '"one \\'), comment, span_of(text, '"two"'))
    assert sym.blank_comments_only(".swift", text)[second_line:] == blanked(
        text, comment)[second_line:]
    assert sym.blank_for_gate_matching(".swift", text)[second_line:] == blanked(
        text, comment)[second_line:]
    assert comments_only_report(text) == {"string_reader_declined": [1]}


def test_a_backslash_before_a_crlf_line_end_ends_a_one_line_string_at_its_line_too():
    """With CRLF line ends the backslash takes the carriage return and the line feed still ends
    the string, so the reading is the same: declined at line 1, the next line read as code."""
    text = BACKSLASH_AT_LINE_END.replace("\n", "\r\n")
    comment = span_of(text, "/* note */")
    second_line = text.index("\n") + 1   # where the line after the string begins
    assert sym.blank_comments_only(".swift", text)[second_line:] == blanked(
        text, comment)[second_line:]
    assert comments_only_report(text) == {"string_reader_declined": [1]}


def test_a_statement_in_a_comment_after_a_backslash_line_end_is_not_recorded(tmp_path):
    """The comment after a one-line string that ends with a backslash is a comment on the table
    plane: the statement written in it is not recorded, the statement after it is, and the
    string's line is declined."""
    (tmp_path / "file.swift").write_text(
        'let s = "x \\\n'
        '/* CREATE TABLE in_comment (id INT) */ let t = "y"\n'
        'db.execute("CREATE TABLE after_line (id INT)")\n',
        encoding="utf-8", newline="\n")
    result = tables.build_tables(tmp_path, ["file.swift"])
    names = sorted(str(row.get("table")) for row in result["tables"])
    assert "in_comment" not in names
    assert "after_line" in names
    assert result["string_reader_declined"] == {"file.swift": [1]}


def test_a_string_whose_interpolation_two_readings_end_apart_is_declined_and_listed():
    """The comment in this interpolation holds a parenthesis: read with comments the hole ends at
    the last parenthesis, read without them at the one inside the comment. The walk cannot tell
    which reading is right, so the string is read with no interpolation and its line is listed."""
    text = 'let s = "\\(f(a) /* ) */ )"\nlet real = 1\n'
    assert comments_only_report(text) == {"string_reader_declined": [1]}
    assert "let real = 1" in sym.blank_for_ext(".swift", text)


def forms_whose_hole_opens_with_their_escape(tables):
    """Return every delimited form whose hole opener begins with that form's own escape text.

    Logic: a form's escape text is its escape marker, or a backslash when it declares none, the
    text the walk tries at an index. A capture-built marker is compared as its template: the
    walk fills the hole opener and the escape from the same capture at the same place, so a
    template that begins with the escape's template does so for every capture.
    @param tables: lexical tables, each mapping a language key to its entry (tuple of dict)
    @return: (language key, opener pattern) for each form found, in table order (list of tuple)
    """
    found = []
    for table in tables:
        for key, entry in table.items():
            for spec in entry.get("delimited", ()) + entry.get("preserve_delimited", ()):
                # markers: the spec's hole openers as a tuple, one marker or several
                markers = (spec.hole_open,) if isinstance(spec.hole_open, str) else spec.hole_open
                escape = spec.escape_marker or "\\"
                if spec.escapes and any(marker.startswith(escape) for marker in markers):
                    found.append((key, spec.pattern))
    return found


def test_only_swifts_forms_open_a_hole_with_their_escape_character():
    """The walk tries a hole before an escape at one index. That order matters only for a form
    whose hole opener begins with its own escape text, and these two are the only such forms:
    a new one is read by the same order and is added here by name."""
    tables = (langs._LANG_BLANK_CONFIG, langs._GRAMMARLESS_BLANK_CONFIG,
              langs._LANG_INTERIOR_BLANK_CONFIG)
    assert forms_whose_hole_opens_with_their_escape(tables) == [
        ("swift", r'(#*)""(?![^\r\n]*"\1(?<=#))"'), ("swift", r'(#*)"')]


def test_the_escape_census_finds_a_form_whose_escape_is_not_a_backslash():
    """A form that declares its own escape text and opens its hole with it is found, so the census
    above keys on each form's escape and would see such a form in any table."""
    planted = sym.Delimited('"', '"', escapes=True, escape_marker="^",
                            hole_open="^(", hole_close=")")
    assert forms_whose_hole_opens_with_their_escape(
        ({"planted": {"delimited": (planted,)}},)) == [("planted", '"')]


def test_a_statement_in_a_raw_string_reaches_the_table_plane(tmp_path):
    """A raw string's text is kept in the view the table plane reads, so a statement written in
    one is read; the statement in the ordinary string beside it is the witness that the file was
    read at all."""
    (tmp_path / "file.swift").write_text(
        'db.execute("CREATE TABLE plain_one (id INT)")\n'
        'db.execute(#"CREATE TABLE raw_one (id INT)"#)\n',
        encoding="utf-8", newline="\n")
    result = tables.build_tables(tmp_path, ["file.swift"])
    names = sorted(str(row.get("table")) for row in result["tables"])
    assert "plain_one" in names
    assert "raw_one" in names
