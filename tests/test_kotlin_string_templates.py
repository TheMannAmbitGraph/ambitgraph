'''Tests for how the blanker reads a Kotlin string that holds a template.

DELIMITED WITH TRIPLED SINGLE QUOTES: this docstring and several below name
Kotlin's raw-string marker in prose, which would end a docstring delimited by
that marker.

WHAT IS READ. In Kotlin a string may hold code: `${ ... }` is a template, and
the code inside it may hold further strings, braces, comments and character
literals. A quote inside a template belongs to the inner string and does not
end the outer one. The blanker's general string branch ends a string at the
first unescaped quote, so the two Kotlin entries of ambitgraph/langs.py's
`_GRAMMARLESS_BLANK_CONFIG` declare Kotlin's raw and one-line strings as
delimited forms with a hole, and the one delimited-span walk reads them by
the language's rule.

WHY THE MIS-READ MATTERS. Text the general branch wrongly takes for code can
hold a block-comment opener (`"/*.kt"`). Kotlin block comments nest, so that
false opener raises the depth, the file's next real comment never brings it
back to zero, and everything to the end of the file is blanked: every table
statement after it is lost.

THE SHAPE OF EVERY FIXTURE BUILT BY `_file`: one line of Kotlin, a line comment
on that same line holding a table statement, a real block comment on the next
line, and a real table statement on the last. The line comment shows where the
blanker believes the string ended (a string read too long swallows the comment
and its table statement is read); the last line shows whether the rest of the
file survived. Each test compares the WHOLE comments-only view against the
view written out by hand, then the table names read from the same text.

THE LEXER RULES THESE FIXTURES LEAN ON are Kotlin's own: a template may span
lines inside a one-line string; a raw string's closer is the last three quotes
of a run; `$name` is a reference with no code of its own. They are taken from
the language's published grammar and are not checked here against a compiler.
'''
import pytest

from ambitgraph import langs
from ambitgraph import symbols as sym
from ambitgraph import tables

LINE_COMMENT = "// CREATE TABLE ghost_on_the_line (id INT)"
BLOCK_COMMENT = "/* helpers */"
LAST_LINE = 'fun load() { db.execute("CREATE TABLE real_after (id INT)") }'


def _file(code: str) -> str:
    """Return a Kotlin file whose first line is `code` followed by a line comment.

    @param code: one line of Kotlin, no newline (str)
    @return: the four-part fixture text described in the module docstring (str)
    """
    return f"{code}  {LINE_COMMENT}\n{BLOCK_COMMENT}\n{LAST_LINE}\n"


def _expected_view(kept: str) -> str:
    """Return the comments-only view of `_file(code)` when the code line is read rightly.

    @param kept: the code line as the view keeps it -- the code itself, or the code
           with a comment inside a template replaced by spaces (str)
    @return: the kept line, both comments as spaces, the last line verbatim (str)
    """
    return (f"{kept}  {' ' * len(LINE_COMMENT)}\n"
            f"{' ' * len(BLOCK_COMMENT)}\n"
            f"{LAST_LINE}\n")


def _view(extension: str, text: str) -> str:
    """Return the comments-only view through the extension-keyed seam the scan uses."""
    return sym.blank_comments_only(extension, text, allow_unknown=True)


def _table_names(tmp_path, file_name: str, text: str) -> list:
    """Write `text` with its newlines untranslated and return the table names read from it."""
    (tmp_path / file_name).write_text(text, encoding="utf-8", newline="\n")
    result = tables.build_tables(tmp_path, [file_name])
    return sorted(str(row.get("table")) for row in result["tables"])


def _kotlin_entry_without_the_reader() -> dict:
    """Return Kotlin's blanking entry as the general string branch reads it.
    Logic: from the real entry, every form that holds code is removed -- the
    delimited forms and any reader's name -- and both quote characters and the
    raw string's marker are read by the general branch's kept-string sets.

    @return: blank()'s keyword arguments for that reading (dict)
    """
    entry = dict(langs._GRAMMARLESS_BLANK_CONFIG[".kt"])
    entry.pop("string_reader", None)
    entry.pop("preserve_delimited", None)
    entry["preserve_strings"] = tuple(dict.fromkeys(entry.get("preserve_strings", ()) + ('"', "'")))
    entry["preserve_triple_quotes"] = tuple(dict.fromkeys(entry.get("preserve_triple_quotes", ()) + ('"""',)))
    return entry


def _kotlin_forms() -> tuple:
    """Return the forms Kotlin's entry declares for its strings: the raw string, then the one-line string."""
    return langs._GRAMMARLESS_BLANK_CONFIG[".kt"]["preserve_delimited"]


# The line that loses the rest of a file: the first inner string ends the outer
# one for the general branch, `/**/` is then a whole comment, and `/*.kt` opens
# a comment the next real comment can never close.
TEMPLATE_HOLDING_A_STRING = 'val pattern = "${root}${if (recursive) "/**/*.kt" else "/*.kt"}"'


@pytest.mark.parametrize("extension", [".kt", ".kts"])
def test_a_string_inside_a_template_does_not_end_the_outer_string(tmp_path, extension):
    """The outer string runs to its own closing quote, so the line comment after
    it is blanked, the next real comment closes, and the last line's table is read.

    Fails when the extension's entry declares no string form: the general branch
    ends the string at the inner quote, a comment opens inside what Kotlin reads
    as a string, and the view is blank from there to the end of the file. Run for
    both Kotlin extensions so one cannot be given the forms without the other."""
    text = _file(TEMPLATE_HOLDING_A_STRING)
    assert _view(extension, text) == _expected_view(TEMPLATE_HOLDING_A_STRING)
    assert _table_names(tmp_path, "file" + extension, text) == ["real_after"]


# Each line is ONE string in Kotlin. Read by the general branch, each exposes a
# comment opener or leaves a quote open to the end of the line.
_TEMPLATE_SHAPES = {
    # a lambda's braces inside the template: the template ends at the brace that
    # matches its own opener, not at the lambda's
    "braces-inside-the-template":
        'val mapped = "${items.map { it.name }.joinToString("/*")}"',
    # the inner string holds a template of its own, then a comment opener as text
    "template-inside-a-template":
        'val nested = "${a("${b("x")} /* ")}"',
    # a closing brace that is text of an inner string ends nothing
    "closing-brace-inside-an-inner-string":
        'val braced = "${f("} /* ")}"',
    # a raw string inside the template of a raw string
    "raw-string-inside-a-raw-template":
        'val rawNested = """${f("""/*""")}"""',
    # a run of four quotes ends a raw string: the first is text, the last three close
    "raw-closer-takes-the-last-three-quotes":
        'val quoted = """a""""',
    # a character literal holding a double quote opens no string
    "character-literal-quote-inside-a-template":
        'val charred = "${if (c == \'"\') "/*" else "x"}"',
}


@pytest.mark.parametrize("shape", sorted(_TEMPLATE_SHAPES))
def test_a_template_shape_is_read_as_one_string(tmp_path, shape):
    """Each shape's line is kept whole, the line comment after it is blanked,
    and only the last line's table is read.

    Fails for a reader that misses the one rule the shape isolates (named in the
    comment beside it): the string then ends early or late, and either the line
    comment survives with its table statement or the file's tail is blanked."""
    code = _TEMPLATE_SHAPES[shape]
    text = _file(code)
    assert _view(".kt", text) == _expected_view(code)
    assert _table_names(tmp_path, "file.kt", text) == ["real_after"]


# Lines the general branch already reads rightly. They hold the markers the
# reader acts on in positions where it must do nothing new.
_PLAIN_SHAPES = {
    # comment markers as text of a string with no template
    "plain-string":
        'val plain = "a /* b */ c"',
    # a reference: `$name` opens no code
    "dollar-name":
        'val named = "$root/**/*.kt"',
    # a raw string whose template holds one-line strings
    "raw-string-with-one-line-strings-in-its-template":
        'val raw = """${if (deep) "/**/*.kt" else "/*.kt"}"""',
    # an escaped quote does not end the string and an escaped dollar opens no template
    "escaped-quote-and-escaped-dollar":
        r'val escaped = "one \" /* kept */ \${literal}"',
}


@pytest.mark.parametrize("shape", sorted(_PLAIN_SHAPES))
def test_a_plain_shape_reads_as_it_always_did(tmp_path, shape):
    """A string with no inner string keeps its text, comment markers included,
    and the line comment after it is blanked.

    Fails for a reader that treats `$name` or an escaped dollar as a template,
    drops the escape rule (the string then ends at the escaped quote and its
    `/* kept */` is blanked as a comment), or mis-closes a raw string."""
    code = _PLAIN_SHAPES[shape]
    text = _file(code)
    assert _view(".kt", text) == _expected_view(code)
    assert _table_names(tmp_path, "file.kt", text) == ["real_after"]


def test_a_one_line_string_left_open_ends_at_its_line(tmp_path):
    """A one-line string with no closing quote on its line is not read on into
    the next line: the walk declines, the general reading stops the string at
    the end of its line, and the comment line after it is blanked.

    Fails for a reader that lets a one-line string's own text cross a line:
    it would run to the quote inside the comment and keep the comment, table
    statement included."""
    comment = '// CREATE TABLE ghost_on_the_next_line (id INT) "'
    text = ('val open = "left open\n'
            f"{comment}\n"
            f"{LAST_LINE}\n")
    expected = ('val open = "left open\n'
                f"{' ' * len(comment)}\n"
                f"{LAST_LINE}\n")
    assert _view(".kt", text) == expected
    assert _table_names(tmp_path, "file.kt", text) == ["real_after"]


def test_a_raw_string_spanning_lines_keeps_its_text(tmp_path):
    '''A raw string runs across lines to its three-quote closer: comment
    markers and single quotes inside it are its text, and the line comment
    after its closer is blanked.

    Fails for a reader that does not know the raw form: it reads the opener
    as an empty string and a one-quote string that ends at the line break,
    and the next line's `/* not a comment */` is then blanked as a comment.'''
    text = ('val raw = """\n'
            '/* not a comment */ "quoted" ${name}\n'
            f'"""  {LINE_COMMENT}\n'
            f"{BLOCK_COMMENT}\n"
            f"{LAST_LINE}\n")
    expected = ('val raw = """\n'
                '/* not a comment */ "quoted" ${name}\n'
                f'"""  {" " * len(LINE_COMMENT)}\n'
                f"{' ' * len(BLOCK_COMMENT)}\n"
                f"{LAST_LINE}\n")
    assert _view(".kt", text) == expected
    assert _table_names(tmp_path, "file.kt", text) == ["real_after"]


def test_a_block_comment_inside_a_template_is_blanked(tmp_path):
    """Code inside a template is code, so a comment there is a comment: it is
    blanked inside the kept string and the table statement it holds is not read.

    Fails for a reader that keeps the whole string verbatim: the statement
    inside the comment then reaches the table plane as a table."""
    comment = "/* CREATE TABLE ghost_in_template (id INT) */"
    code = f'val commented = "${{ {comment} name }}"'
    kept = f'val commented = "${{ {" " * len(comment)} name }}"'
    text = _file(code)
    assert _view(".kt", text) == _expected_view(kept)
    assert _table_names(tmp_path, "file.kt", text) == ["real_after"]


def test_a_template_spanning_lines_keeps_the_string_open_and_blanks_its_line_comment(tmp_path):
    """A template may span lines inside a one-line string: the string closes
    after the template's closing brace, a line comment inside the template is
    blanked, and so is the line comment after the string.

    Fails for a reader that ends a one-line string at any newline: the quote
    after the closing brace then opens a string that runs to the end of its
    line and keeps the comment written there, table statement included."""
    inner_comment = "// CREATE TABLE ghost_in_template (id INT)"
    text = ('val multi = "${\n'
            f"    {inner_comment}\n"
            "    name\n"
            f'}}"  {LINE_COMMENT}\n'
            f"{BLOCK_COMMENT}\n"
            f"{LAST_LINE}\n")
    expected = ('val multi = "${\n'
                f"    {' ' * len(inner_comment)}\n"
                "    name\n"
                f'}}"  {" " * len(LINE_COMMENT)}\n'
                f"{' ' * len(BLOCK_COMMENT)}\n"
                f"{LAST_LINE}\n")
    assert _view(".kt", text) == expected
    assert _table_names(tmp_path, "file.kt", text) == ["real_after"]


def test_an_unterminated_template_is_read_as_the_general_branch_reads_it(tmp_path):
    """A template that never closes is not a string the walk can end, so the
    walk declines and the same quote is read as the general branch reads it: the string
    stops at the end of its line, the comment line after it is blanked, and the
    last line's table is read.

    Fails for a reader that returns a span anyway -- kept to the end of the
    file (the comment's table statement is then read) or blanked to it (the
    real one is then lost)."""
    text = ('val broken = "${ unclosed(\n'
            "// CREATE TABLE ghost_after_unterminated (id INT)\n"
            f"{LAST_LINE}\n")
    expected = ('val broken = "${ unclosed(\n'
                f"{' ' * len('// CREATE TABLE ghost_after_unterminated (id INT)')}\n"
                f"{LAST_LINE}\n")
    assert _view(".kt", text) == expected
    assert _view(".kt", text) == sym.blank(text, **_kotlin_entry_without_the_reader())
    assert _table_names(tmp_path, "file.kt", text) == ["real_after"]


def test_an_unterminated_template_that_ends_inside_a_comment_is_counted(tmp_path):
    """When the walk declines and the general reading then runs into
    a comment that never closes, the table plane lists the file: its tail was
    not read, and the scan says so.

    Fails when the table plane does not publish the list."""
    text = ('val broken = "${f("/*")\n'
            f"{BLOCK_COMMENT}\n"
            f"{LAST_LINE}\n")
    (tmp_path / "file.kt").write_text(text, encoding="utf-8", newline="\n")
    result = tables.build_tables(tmp_path, ["file.kt"])
    assert result["comment_unclosed_files"] == ["file.kt"]
    assert result["tables"] == []


def _nested_string(levels: int, innermost: str) -> str:
    """Return `innermost` wrapped in `levels` strings, each holding the next in a template.

    @param levels: how many `"${ ... }"` wrappers surround the innermost string (int)
    @param innermost: the innermost string, quotes included (str)
    @return: one Kotlin string expression (str)
    """
    text = innermost
    for _ in range(levels):
        text = '"${' + text + '}"'
    return text


def test_a_template_nested_below_the_depth_cap_is_one_string():
    """199 strings inside one another are one string, kept verbatim.

    The level count is odd on purpose: the general branch pairs quotes two by
    two, so with an odd count the innermost opener is taken for a closer and
    the comment opener after it blanks the rest. Fails without the string forms,
    and for a walk whose depth bound is lower than the nesting here."""
    text = _nested_string(199, '" /* "') + "\n"
    assert _view(".kt", text) == text


def test_a_template_nested_past_the_depth_cap_is_read_as_the_general_branch_reads_it():
    """Past the walk's depth bound the whole outer string declines, and the
    text is read exactly as the general branch reads it.

    The outer template holds a short string spelling a comment opener, then a
    string nested deeper than the cap. Declined, the outer string ends for the
    general branch at the short string's first quote and the opener after it
    blanks the rest. The second assertion shows that reading differs from the
    text, so the first cannot hold by accident. Fails for a walk with no
    bound: it would keep the whole line."""
    text = '"${f("/*") + ' + _nested_string(205, '"x"') + '}"\n'
    without_the_reader = sym.blank(text, **_kotlin_entry_without_the_reader())
    assert _view(".kt", text) == without_the_reader
    assert without_the_reader != text


# ===========================================================================
# The forms themselves: declared by both Kotlin entries, read by the one walk,
# and emitted as every delimited form is.
# ===========================================================================

@pytest.mark.parametrize("extension", [".kt", ".kts"])
def test_the_kotlin_entries_declare_their_strings_as_forms_with_a_hole(extension):
    '''Each Kotlin entry declares its two strings as delimited forms the walk
    reads -- the raw string first, so three quotes are never taken for an
    empty string and a third quote -- each with `${` opening a hole; no reader
    is named, and the general branch is left no double quote and no raw marker
    of its own (it would read them before the walk, and wrongly).

    Fails for an entry that names a reader, or keeps a string form the walk
    does not read.'''
    entry = langs._GRAMMARLESS_BLANK_CONFIG[extension]
    raw, one_line = entry["preserve_delimited"]
    assert (raw.pattern, raw.hole_open, raw.closer_ends_a_run) == ('"""', "${", True)
    assert (one_line.pattern, one_line.hole_open, one_line.single_line,
            one_line.hole_crosses_lines, one_line.escapes) == ('"', "${", True, True, True)
    assert raw.strict_hole_quotes and one_line.strict_hole_quotes
    assert "string_reader" not in entry
    assert '"' not in entry.get("preserve_strings", ())
    assert '"""' not in entry.get("preserve_triple_quotes", ())


def test_no_string_reader_is_registered_by_name():
    """A string that holds code is read through its form's hole, by the one
    walk, and by nothing registered under a name: the blanker keeps no table
    of readers, refuses a reader's name -- Kotlin's included -- and no entry of
    the three lexical tables writes one; the key `string_reader` says only
    that a language's strings hold no code (None) or that their reading is
    owed (langs.READER_OWED).

    Fails for a second reading mechanism beside the walk."""
    assert not hasattr(sym, "_STRING_READERS")
    with pytest.raises(ValueError):
        sym.blank('val a = "x"\n', string_reader="kotlin", preserve_strings=('"',))
    written = {}
    for table in (langs._LANG_BLANK_CONFIG, langs._GRAMMARLESS_BLANK_CONFIG,
                  langs._LANG_INTERIOR_BLANK_CONFIG):
        for key, entry in table.items():
            if "string_reader" in entry and entry["string_reader"] not in (None, langs.READER_OWED):
                written[key] = entry["string_reader"]
    assert written == {}


def test_without_its_forms_the_general_branch_loses_the_files_tail():
    """Read by the general branch alone, the template line ends at the inner
    string's quote and a comment opens inside what Kotlin reads as a string:
    the file's last line is blanked."""
    text = _file(TEMPLATE_HOLDING_A_STRING)
    view = sym.blank(text, **_kotlin_entry_without_the_reader())
    assert view.rstrip("\n").split("\n")[-1].strip() == ""


def test_the_entrys_forms_read_the_template():
    """The same call with the entry's forms keeps the string whole."""
    text = _file(TEMPLATE_HOLDING_A_STRING)
    view = sym.blank(text, preserve_delimited=_kotlin_forms(), **_kotlin_entry_without_the_reader())
    assert view == _expected_view(TEMPLATE_HOLDING_A_STRING)


def test_an_unknown_reader_name_is_refused():
    """A name no reader is registered under raises rather than reading the
    text with no reader, which would be the mis-read with no sign of it."""
    with pytest.raises(ValueError):
        sym.blank('val a = "x"\n', string_reader="no-such-language", preserve_strings=('"',))


def test_a_destroyed_string_is_blanked_whole():
    """Where the caller blanks strings, a string holding a template is blanked
    from its opening quote to its own closing quote, and the code after it stays."""
    string = '"${a("b")}"'
    view = sym.blank(f"x = {string} + y\n", delimited=_kotlin_forms())
    assert view == f"x = {' ' * len(string)} + y\n"


def test_a_destroyed_raw_string_is_blanked_whole():
    '''Where the caller blanks raw strings, a raw string holding a raw string
    in its template is blanked to its own closer.'''
    string = '"""${a("""b""")}"""'
    view = sym.blank(f"x = {string} + y\n", delimited=_kotlin_forms())
    assert view == f"x = {' ' * len(string)} + y\n"


def test_a_delimiter_the_caller_does_not_name_is_left_to_the_general_branch():
    '''This caller declares only the one-line form, so the raw string is not
    known at the first quote: the form reads an empty string, a one-quote
    string, and the general branch a comment between two strings.

    The text is chosen so the three possible outcomes differ: kept whole, the
    comment survives; blanked whole, nothing survives; read as one-line
    strings, the comment alone is blanked.'''
    text = 'x = """a " /* b */ " c""" + y\n'
    one_quote_only = dict(preserve_strings=('"',), block_comments=(("/*", "*/"),))
    view = sym.blank(text, preserve_delimited=_kotlin_forms()[1:], **one_quote_only)
    assert view == sym.blank(text, **one_quote_only)
    assert view == 'x = """a " ' + " " * len("/* b */") + ' " c""" + y\n'


def test_the_kotlin_entry_asks_the_walk_only_at_a_double_quote(monkeypatch):
    """Over two thousand lines and one string, the blanker asks the walk once,
    at the string's opening quote. Its work grows with the strings in a file,
    not with the file's length.

    Fails for an entry whose strings the walk does not read, and for a
    blanker that asks the walk at every character."""
    asked_at = []   # the positions the blanker asked the walk at
    walk = sym._read_delimited

    def counting_walk(text, i, *args):
        asked_at.append(i)
        return walk(text, i, *args)

    monkeypatch.setattr(sym, "_read_delimited", counting_walk)
    lead = "val a = 1\n" * 2000
    text = lead + 'val b = "x ${ y } z"\n'
    assert _view(".kt", text) == text
    assert asked_at == [len(lead) + len("val b = ")]


# ===========================================================================
# A template whose comment the walk's two readings end in different places:
# the string is declined and listed, never guessed.
# ===========================================================================

# Each comment, read as code when the template is read with no comments, moves
# where the template ends: a double quote opens a string, a single quote opens a
# character literal its line ends first, a brace counts a pair or ends the hole.
_COMMENTS_THE_READINGS_DISAGREE_ON = {
    "a-double-quote": '/* say "hi */',
    "a-single-quote": "/* it's */",
    "a-closing-brace": "/* } */",
    "an-opening-brace": "/* { */",
}


@pytest.mark.parametrize("held", sorted(_COMMENTS_THE_READINGS_DISAGREE_ON))
def test_a_template_comment_the_two_readings_disagree_on_declines_the_string(tmp_path, held):
    """The template is read with its comments and without them. When the
    comment's content moves where the template ends, nothing tells which reading
    is right, so the string is declined: its line is listed by the view and by
    the table plane, the view is the one the general branch gives, and the rest
    of the file is read. The same template with a comment holding none of these
    is read whole and nothing is listed.

    Fails for a reader that reads the template one way only: it keeps the
    string whole and lists nothing."""
    comment = _COMMENTS_THE_READINGS_DISAGREE_ON[held]
    text = _file(f'val s = "a ${{ f(x) {comment} }} b"')
    report = {}
    view = sym.blank_comments_only(".kt", text, allow_unknown=True, report=report)
    assert report.get("string_reader_declined") == [1]
    assert view == sym.blank(text, **_kotlin_entry_without_the_reader())
    (tmp_path / "file.kt").write_text(text, encoding="utf-8", newline="\n")
    result = tables.build_tables(tmp_path, ["file.kt"])
    assert result.get("string_reader_declined") == {"file.kt": [1]}
    assert "real_after" in [str(row.get("table")) for row in result["tables"]]
    plain_comment = "/* plain */"
    plain_report = {}
    plain_view = sym.blank_comments_only(".kt", _file(f'val s = "a ${{ f(x) {plain_comment} }} b"'),
                                         allow_unknown=True, report=plain_report)
    assert plain_report == {}
    assert plain_view == _expected_view(f'val s = "a ${{ f(x) {" " * len(plain_comment)} }} b"')


def test_a_character_literal_its_line_ends_first_declines_the_string(tmp_path):
    """A character literal in a template that its line ends before it closes:
    nothing closes the template, so the string is declined and listed, the view
    is the one the general branch gives, and the rest of the file is read. The
    general reading stops the string at the first line's end, so the quote that
    would have closed it on the second line opens a string there, and that line
    is listed too.

    Fails for a form that lets the literal end at its line and reads on: the
    template then closes on the second line, the string after it, and nothing
    is listed."""
    text = ("val s = \"a ${ c == 'x\n"
            f' }} b"  {LINE_COMMENT}\n'
            f"{BLOCK_COMMENT}\n"
            f"{LAST_LINE}\n")
    report = {}
    view = sym.blank_comments_only(".kt", text, allow_unknown=True, report=report)
    assert report.get("string_reader_declined") == [1, 2]
    assert view == sym.blank(text, **_kotlin_entry_without_the_reader())
    (tmp_path / "file.kt").write_text(text, encoding="utf-8", newline="\n")
    result = tables.build_tables(tmp_path, ["file.kt"])
    assert result.get("string_reader_declined") == {"file.kt": [1, 2]}
    assert "real_after" in [str(row.get("table")) for row in result["tables"]]


# The three rules of the spec type that Kotlin's forms declare.
_KOTLIN_RULES = ("closer_ends_a_run", "hole_crosses_lines", "strict_hole_quotes")


@pytest.mark.parametrize("rule", _KOTLIN_RULES)
def test_a_rule_given_a_value_that_is_not_a_bool_is_refused_by_name(rule):
    """Each rule is a flag: a value that is not a bool is refused when the spec
    is built, by the spec type's bool check naming the rule. An unknown keyword
    is a TypeError too, so the message is what shows the check ran.

    Fails for a rule left out of the bool check."""
    with pytest.raises(TypeError) as refusal:
        sym.Delimited(r'"', '%s"', escapes=True, single_line=True, hole_open="${", hole_close="}",
                      hole_quotes=("'",), **{rule: 1})
    assert f"{rule} must be a bool" in str(refusal.value)


def test_the_forms_that_declare_the_three_rules_are_exactly_these():
    '''Kotlin's two forms carry the three rules and no other language's form
    does, so a form gains or loses one only where this list changes with it:
    the raw string closes at its run's end, the one-line string's hole crosses
    lines, and both fail a hole whose quote its line ends first.'''
    carriers = sorted(
        f"{table}[{key!r}] {spec.pattern} {rule}"
        for table in ("_LANG_BLANK_CONFIG", "_GRAMMARLESS_BLANK_CONFIG", "_LANG_INTERIOR_BLANK_CONFIG")
        for key, entry in getattr(langs, table).items()
        for spec in entry.get("delimited", ()) + entry.get("preserve_delimited", ())
        for rule in _KOTLIN_RULES
        if getattr(spec, rule))
    expected = sorted(
        f"_GRAMMARLESS_BLANK_CONFIG[{extension!r}] {pattern} {rule}"
        for extension in (".kt", ".kts")
        for pattern, rule in (('"""', "closer_ends_a_run"), ('"""', "strict_hole_quotes"),
                              ('"', "hole_crosses_lines"), ('"', "strict_hole_quotes")))
    assert carriers == expected


# Each text holds a template whose two readings end apart, then a REAL line
# comment naming a table: on the string's own line, or on a later line the
# template crossed. Per shape: the text, the lines listed, the tables read.
_GHOST_SHAPES = {
    "a-block-comment-holding-a-quote": (
        f'val s = "a ${{ f(x) /* say "hi */ }} b"  {LINE_COMMENT}\n{BLOCK_COMMENT}\n{LAST_LINE}\n',
        [1], ["ghost_on_the_line", "real_after"]),
    "a-line-comment-holding-the-closer-in-a-template-that-crosses-lines": (
        f'val s = "${{ x // }}"\n  + y }}" // CREATE TABLE ghost_on_a_later_line (id INT)\n'
        f"{BLOCK_COMMENT}\n{LAST_LINE}\n",
        [1, 2], ["ghost_on_a_later_line", "real_after"]),
}


@pytest.mark.parametrize("shape", sorted(_GHOST_SHAPES))
def test_a_declined_template_reads_a_real_line_comment_after_it_as_a_string(tmp_path, shape):
    """A KNOWN LIMIT, held to its exact shapes. The two readings of the
    template end apart, so the string is declined and read with no template; it
    then ends at an inner quote, and a quote left after it opens a string that
    runs to the end of a line -- the string's own line, or a later line the
    template crossed. A real line comment there is kept as that string's text,
    the table statement written in it is recorded beside the real one, and
    every line the declined reading opened a string on is listed.

    Changes when the declined reading changes; a cure of the limit moves it."""
    text, declined, tables_read = _GHOST_SHAPES[shape]
    report = {}
    view = sym.blank_comments_only(".kt", text, allow_unknown=True, report=report)
    assert view == text.replace(BLOCK_COMMENT, " " * len(BLOCK_COMMENT))
    assert report.get("string_reader_declined") == declined
    assert _table_names(tmp_path, "file.kt", text) == tables_read
