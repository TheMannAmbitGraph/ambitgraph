"""Tests for a string that holds code, read through JavaScript's entry.

WHAT IS READ. A language whose strings hold code declares each such form on
its entry of the lexical table as a delimited span with a hole: the delimiter,
the escape rule, and the hole that code is written in. The engine's one
delimited-span walk reads every declared form. In JavaScript the form is the
template literal: a backtick, `${` opening a hole that the brace at depth
zero closes, and inside the hole plain strings, template literals again, and
comments.

THE SHAPE OF EVERY FIXTURE BUILT BY `_file`: one line of JavaScript, a line
comment on that same line holding a table statement, a real block comment on
the next line, and a real table statement on the last. The line comment shows
where the reader believes the string ended; the last line shows whether the
rest of the file survived. Each test compares the WHOLE comments-only view
with the view written out by hand, then the table names read from the text.

A DECLINE IS NEVER SILENT. A reader offered a string of its own that it cannot
close declines, the text is read as it is with no reader, and the place is
recorded: the blanker marks its report with the line, and the table plane
lists the file and its lines with one sentence. A reader that was offered a
string not of its kind records nothing.

LIMITS, PINNED AS LIMITS. A regular-expression literal inside a hole is not
read as one: a backtick in it is taken for a template literal's, the reader
cannot close, and the place is listed. Code inside a hole is not read as code
by the code view: a call written there draws no call row.
"""
import pytest

from ambitgraph import edges
from ambitgraph import symbols as sym
from ambitgraph import tables
from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory

LINE_COMMENT = "// CREATE TABLE ghost_on_the_line (id INT)"
BLOCK_COMMENT = "/* helpers */"
LAST_LINE = 'function load() { db.query("CREATE TABLE real_after (id INT)"); }'


def _file(code: str) -> str:
    """Return a JavaScript file whose first line is `code` followed by a line comment."""
    return f"{code}  {LINE_COMMENT}\n{BLOCK_COMMENT}\n{LAST_LINE}\n"


def _expected_view(kept: str) -> str:
    """Return the comments-only view of `_file(code)` when the code line is read rightly.

    @param kept: the code line as the view keeps it -- the code itself, or the code
           with a comment inside a hole replaced by spaces (str)
    @return: the kept line, both comments as spaces, the last line verbatim (str)
    """
    return (f"{kept}  {' ' * len(LINE_COMMENT)}\n"
            f"{' ' * len(BLOCK_COMMENT)}\n"
            f"{LAST_LINE}\n")


def _table_names(tmp_path, file_name: str, text: str) -> list:
    """Write `text` with its newlines untranslated and return the table names read from it."""
    (tmp_path / file_name).write_text(text, encoding="utf-8", newline="\n")
    result = tables.build_tables(tmp_path, [file_name])
    return sorted(str(row.get("table")) for row in result["tables"])


# Each line is ONE template literal in JavaScript. Read by a first-quote
# reader, each exposes a comment opener or leaves a quote open to the line's end.
_HOLE_SHAPES = {
    # the inner literal's text spells a block-comment opener
    "template-inside-a-template": "const a = `${flag ? `x /* y` : ``}`;",
    # a closing brace that is text of an inner literal ends nothing
    "closing-brace-inside-an-inner-template": "const b = `${f(`} /* `)}`;",
    # a backtick that is text of a double-quoted string opens nothing
    "backtick-inside-a-plain-string": 'const c = `${f("`")} /* kept */`;',
    # an arrow function's braces inside the hole: the hole ends at its own brace
    "braces-inside-a-hole": "const d = `${[1].map(x => { return x; }).join(`/*`)}`;",
    # a closing brace that is text of a single-quoted string ends nothing
    "closing-brace-inside-a-plain-string": "const e = `${f('}') + `/*`}`;",
}


@pytest.mark.parametrize("extension", [".js", ".ts"])
@pytest.mark.parametrize("shape", sorted(_HOLE_SHAPES))
def test_a_template_literal_holding_code_is_read_as_one_string(tmp_path, shape, extension):
    """Each shape's line is kept whole, the line comment after it is blanked,
    and only the last line's table is read -- for JavaScript and TypeScript,
    which read one entry.

    Fails for a reader that misses the one rule the shape isolates (named in
    the comment beside it)."""
    code = _HOLE_SHAPES[shape]
    text = _file(code)
    assert sym.blank_comments_only(extension, text) == _expected_view(code)
    assert _table_names(tmp_path, "file" + extension, text) == ["real_after"]


# Lines a first-quote reader already reads rightly. They hold the markers the
# reader acts on in positions where it must do nothing new.
_PLAIN_SHAPES = {
    "no-hole": "const p = `a /* b */ c`;",
    "escaped-backtick-and-escaped-dollar": r"const q = `one \` /* kept */ \${literal}`;",
    "dollar-without-a-brace": "const r = `cost: $5 /* kept */`;",
    "object-literal-inside-a-hole": "const s = `${JSON.stringify({ a: 1 })} /* kept */`;",
}


@pytest.mark.parametrize("shape", sorted(_PLAIN_SHAPES))
def test_a_plain_template_literal_reads_as_it_always_did(tmp_path, shape):
    """A template literal with no inner one keeps its text, comment markers
    included, and the line comment after it is blanked."""
    code = _PLAIN_SHAPES[shape]
    text = _file(code)
    assert sym.blank_comments_only(".js", text) == _expected_view(code)
    assert _table_names(tmp_path, "file.js", text) == ["real_after"]


def test_a_comment_inside_a_hole_is_blanked(tmp_path):
    """Code inside a hole is code, so a comment there is a comment: it is
    blanked inside the kept literal and the table statement it holds is not read."""
    comment = "/* CREATE TABLE ghost_in_hole (id INT) */"
    code = f"const t = `${{ {comment} name }}`;"
    kept = f"const t = `${{ {' ' * len(comment)} name }}`;"
    text = _file(code)
    assert sym.blank_comments_only(".js", text) == _expected_view(kept)
    assert _table_names(tmp_path, "file.js", text) == ["real_after"]


def test_a_line_comment_in_a_hole_holding_the_holes_closer_declines_the_literal(tmp_path):
    """A line comment in a hole that holds a closing brace and a backtick ends
    the hole one place when read as a comment and another when not, so the
    literal is declined: it is read as before, ending at the backtick in the
    comment, and the file is listed with the line. The literal's own closing
    backtick then opens one that never closes, listed on line 2."""
    text = ("const t = `${ a // CREATE TABLE ghost_in_hole (id INT) } `\n"
            "  + b }`;\n"
            f"{LAST_LINE}\n")
    report = {}
    assert sym.blank_comments_only(".js", text, report=report) == text
    assert report == {"string_reader_declined": [1, 2]}
    (tmp_path / "file.js").write_text(text, encoding="utf-8", newline="\n")
    assert tables.build_tables(tmp_path, ["file.js"])["string_reader_declined"] == {"file.js": [1, 2]}


def test_a_function_after_a_literal_whose_hole_holds_a_regular_expression_is_read(tmp_path):
    """A template literal's hole holds a regular expression with `//` in it.
    The literal is declined -- the hole read with comments and without ends in
    two places -- so it is read as before: the function after it is a function
    and is read, and the file is listed with the line.

    Fails for a reader that takes the `//` for a comment and trusts that
    reading: the literal then runs on to the next backtick and the function
    between is text."""
    text = ("function strip(s) {\n"
            '  return `https://${s.replace(/^https?:\\/\\//, "")}`;\n'
            "}\n"
            "function readAfter() { return 1; }\n"
            "const b = `x`;\n")
    (tmp_path / "file.js").write_text(text, encoding="utf-8", newline="\n")
    config = ScanConfig()
    inventory = build_inventory(tmp_path, config)
    symbols_artifact = sym.build_symbols_artifact(tmp_path, inventory["manifest"], config)
    names = sorted(str(s.get("name")) for f in symbols_artifact["files"] for s in f.get("symbols", []))
    assert names == ["readAfter", "strip"]
    assert tables.build_tables(tmp_path, ["file.js"])["string_reader_declined"] == {"file.js": [2]}


def test_the_gate_matching_view_keeps_a_template_literal_whole():
    """The view the access-gate matcher reads keeps strings and blanks
    comments: a comment marker inside a template literal is the literal's
    text, and the real comment after it is blanked."""
    text = "const u = `https://a`; // real\n"
    assert sym.blank_for_gate_matching(".js", text) == (
        "const u = `https://a`; " + " " * len("// real") + "\n")


def test_the_gate_matching_view_keeps_a_raw_string_whole():
    """The same view reads Go's raw string as one span too: both languages
    declare their backtick form under the key that keeps a span's text, and
    the view must carry that key.

    Fails for a view that drops the key: the comment marker inside the raw
    string then opens a comment that blanks the rest of the line."""
    text = "x := `a // b`; // real\n"
    assert sym.blank_for_gate_matching(".go", text) == (
        "x := `a // b`; " + " " * len("// real") + "\n")


def test_the_gate_matching_view_keeps_a_raw_string_that_holds_a_block_comment_opener():
    """The block form of the same rule: a `/*` inside a raw string is the
    string's text, so the code after the string stays and only the real
    comment is blanked.

    Fails for a view that drops the key: the opener inside the raw string
    then opens a comment that runs to the real comment's closer, and the
    statement between them is lost."""
    text = "x := `a /* b`; y := 1 /* real */\n"
    assert sym.blank_for_gate_matching(".go", text) == (
        "x := `a /* b`; y := 1 " + " " * len("/* real */") + "\n")


def test_the_code_view_blanks_the_whole_literal():
    """Where strings are blanked, a template literal holding an inner one is
    blanked from its opening backtick to its own closing backtick, and the
    code after it stays."""
    literal = "`${flag ? `function ghost() {}` : ``}`"
    view = sym.blank_for_ext(".js", f"const u = {literal}; real();\n")
    assert view == f"const u = {' ' * len(literal)}; real();\n"


# ===========================================================================
# A decline is recorded, counted and published; "not my string" is not.
# ===========================================================================

UNCLOSED_HOLE = ("const v = `${ never(\n"
                 f"{LAST_LINE}\n")
UNCLOSED_TEMPLATE = ('val broken = "${ unclosed(\n'
                     'fun load() { db.execute("CREATE TABLE real_after (id INT)") }\n')


@pytest.mark.parametrize("extension, text", [(".js", UNCLOSED_HOLE), (".kt", UNCLOSED_TEMPLATE)],
                         ids=["JavaScript", "Kotlin"])
def test_a_string_the_reader_cannot_close_is_read_as_before_and_its_line_recorded(extension, text):
    """A hole that never closes is a string the walk cannot end: nothing of the
    text is blanked (it holds no comment, and the kept view keeps strings), and
    the report carries the line the string opens on."""
    report = {}
    view = sym.blank_comments_only(extension, text, allow_unknown=True, report=report)
    assert view == text
    assert report == {"string_reader_declined": [1]}


def test_kotlin_records_each_line_once_and_in_order():
    """Two strings on one line that the reader cannot close give that line
    once; strings on two lines give both lines, ascending. Nothing of either
    text is blanked: each string is then read as it is with no reader."""
    one_line = 'val a = "${ b" + "${ c"\nfun f() {}\n'
    two_lines = 'val a = "${ x(\nval b = 1\nval c = "${ y(\n'
    for text, lines in ((one_line, [1]), (two_lines, [1, 3])):
        report = {}
        view = sym.blank_comments_only(".kt", text, allow_unknown=True, report=report)
        assert view == text
        assert report == {"string_reader_declined": lines}


@pytest.mark.parametrize("file_name, text", [("file.js", UNCLOSED_HOLE), ("file.kt", UNCLOSED_TEMPLATE)],
                         ids=["JavaScript", "Kotlin"])
def test_the_table_plane_lists_a_file_where_the_reader_declined(tmp_path, file_name, text):
    """The table plane's result lists the file with the lines of its declined
    strings and carries the sentence that counts them and names the first."""
    (tmp_path / file_name).write_text(text, encoding="utf-8", newline="\n")
    result = tables.build_tables(tmp_path, [file_name])
    assert result["string_reader_declined"] == {file_name: [1]}
    assert tables.string_reader_declined_blind_sentence({file_name: [1]}) in result["blind"]


def test_a_tree_with_no_decline_publishes_neither_the_key_nor_the_sentence(tmp_path):
    """Of two trees, the one holding a declined string publishes both and the
    one without publishes neither."""
    (tmp_path / "with").mkdir()
    (tmp_path / "without").mkdir()
    (tmp_path / "with" / "open.js").write_text(UNCLOSED_HOLE, encoding="utf-8", newline="\n")
    clean = _file(_HOLE_SHAPES["template-inside-a-template"])
    (tmp_path / "with" / "clean.js").write_text(clean, encoding="utf-8", newline="\n")
    (tmp_path / "without" / "clean.js").write_text(clean, encoding="utf-8", newline="\n")
    with_one = tables.build_tables(tmp_path / "with", ["clean.js", "open.js"])
    without = tables.build_tables(tmp_path / "without", ["clean.js"])
    assert with_one["string_reader_declined"] == {"open.js": [1]}
    assert "string_reader_declined" not in without
    assert not any(str(sentence).startswith(tables.STRING_READER_DECLINED_SENTENCE_PREFIX)
                   for sentence in without["blind"])


def test_a_string_of_a_form_that_holds_no_code_records_nothing():
    """A double-quoted JavaScript string holds no code and declares no hole:
    left open on its line it is read as it always was -- kept to the line's
    end -- and the report stays empty. Only a form that declares a hole is
    recorded when it cannot be closed."""
    report = {}
    text = 'const x = "never closed\nconst y = 1;\n'
    view = sym.blank_comments_only(".js", text, report=report)
    assert view == text
    assert report == {}


def test_a_form_that_is_not_a_quoted_string_keeps_its_delimiters_in_the_code_view():
    """Go's raw string is a delimited span that is not declared a quoted
    string: the code view blanks its body and keeps both backticks, and the
    comments-only view keeps the whole span. A quoted-string form (the
    template literal, above) is blanked delimiters and all; this is the
    default it must not disturb."""
    text = 'x := `a "b" /* c */`\n'
    assert sym.blank_for_ext(".go", text) == "x := `" + " " * len('a "b" /* c */') + "`\n"
    assert sym.blank_comments_only(".go", text) == text


# ===========================================================================
# Limits, pinned as limits.
# ===========================================================================

def test_limit_a_regular_expression_literal_holding_a_backtick_is_not_read_as_one(tmp_path):
    """LIMIT. Inside a hole, a regular-expression literal holding a backtick
    is not known for what it is: the backtick is taken for a template
    literal's, the reader cannot close the string, and the file is listed
    with the line. The text is then read as it is with no reader."""
    text = "const w = `${name.replace(/`/g, '')}`;\n" + f"{LAST_LINE}\n"
    (tmp_path / "file.js").write_text(text, encoding="utf-8", newline="\n")
    result = tables.build_tables(tmp_path, ["file.js"])
    assert result["string_reader_declined"] == {"file.js": [1]}


def test_limit_a_call_written_inside_a_hole_draws_no_call_row(tmp_path):
    """LIMIT. Code inside a hole is ordinary code in the language, but the
    code view blanks a template literal whole, hole included: a call written
    there draws no call row. The file's import row is asserted first, to show
    the file was read."""
    (tmp_path / "helper.js").write_text(
        "export function helperTarget() { return 1; }\n", encoding="utf-8", newline="\n")
    (tmp_path / "caller.js").write_text(
        'import { helperTarget } from "./helper.js";\n'
        "const label = `${helperTarget()}`;\n", encoding="utf-8", newline="\n")
    config = ScanConfig()
    inventory = build_inventory(tmp_path, config)
    symbols_artifact = sym.build_symbols_artifact(tmp_path, inventory["manifest"], config)
    edges_artifact = edges.build_edges_artifact(tmp_path, symbols_artifact, config)
    includes = [row.get("target_file") for row in edges_artifact["includes"]
                if row.get("src_file") == "caller.js"]
    calls = [row for row in edges_artifact["calls"] if row.get("caller_unit") == "caller.js"]
    assert includes == ["helper.js"]
    assert calls == []
