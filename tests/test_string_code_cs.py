"""Standing pins for how the engine reads C#'s strings: every form, through C#'s own entry.

THE FORMS. C# writes a string in six ways, and the entry declares each:
  `"…"`             an ordinary string: escapes, one line, no code in it;
  `$"…"`            interpolated: escapes, one line, code in `{…}`, `{{` a literal brace;
  `@"…"`            verbatim: no escapes, may span lines, `""` a literal quote;
  `$@"…"`, `@$"…"`  interpolated verbatim: the verbatim rules with `{…}` holes and `{{`;
  `\"\"\"…\"\"\"`         raw: no escapes, may span lines, ends at the same run of quotes;
  `$\"\"\"…\"\"\"`        raw interpolated: the raw rules with `{…}` holes;
and `'…'`, the character literal. Read by first-quote rules, a hole holding a string, a
verbatim string ending in a backslash, or a string spanning lines ends early; its text is then
read as code, so a comment opener in it hides a table statement, and a quote in it hides a
real comment, whose text is then read as a statement.

THE PLANES. C# has no symbol grammar here; its strings are read by the comments-only view,
which keeps string text, and two planes read that view: the table plane (statements in
strings) and the references plane (src= and href= paths).

WHAT STAYS A LIMIT, pinned as one: a newline inside a one-line interpolated string's hole
declines the string; in a `$$\"\"\"` raw string the holes are not read as code, so a comment
written in one stays text.
"""
import pytest

from ambitgraph import edges
from ambitgraph import langs
from ambitgraph import symbols as sym
from ambitgraph import tables
from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory

BLOCK_TAIL = ('void Early() { db.Execute("CREATE TABLE lost_between (id INT)"); }\n'
              "/* helpers */\n"
              'void Load() { db.Execute("CREATE TABLE real_after (id INT)"); }\n')
LINE_TAIL = ("// helpers\n"
             'void Load() { db.Execute("CREATE TABLE real_after (id INT)"); }\n')
LOAD = 'void Load() { db.Execute("CREATE TABLE real_after (id INT)"); }\n'


def table_names(tmp_path, text):
    """Write text as one C# file and return the table plane's names and decline record for it.

    @param tmp_path: the test's own folder (pathlib.Path)
    @param text: the file's text (str)
    @return: (the sorted table names read, the decline record or None) (tuple of list and dict)
    """
    (tmp_path / "file.cs").write_text(text, encoding="utf-8", newline="\n")
    result = tables.build_tables(tmp_path, ["file.cs"])
    names = sorted(str(row["table"]) for row in result["tables"] if "table" in row)
    return names, result.get("string_reader_declined")


def reference_targets(text):
    """Return the reference targets the references plane reads from one C# file.

    @param text: the file's text (str)
    @return: the sorted target paths (list of str)
    """
    known = {"file.cs", "img/ghost.png", "img/real.png"}
    rows, _nested = edges.extract_references_for_file("file.cs", ".cs", text, ".", ["img"], [], known)
    return sorted(row["target_file"] for row in rows)


# the forms that hide a table statement when read by first-quote rules: name, first line(s), tail, the name at risk
LOST_SHAPES = (
    ("interpolated-block", 'var pattern = $"{root}{(deep ? "/**/*.cs" : "/*.cs")}";\n',
     BLOCK_TAIL, "lost_between"),
    ("interpolated-line", 'var url = $"{(secure ? "https://a" : "http://a")}"; '
     'db.Execute("CREATE TABLE lost_on_line (id INT)");\n', LINE_TAIL, "lost_on_line"),
    ("interpolated-verbatim-block", 'var pattern = $@"{root}{(deep ? "/**/*.cs" : "/*.cs")}";\n',
     BLOCK_TAIL, "lost_between"),
    ("verbatim-interpolated-line", 'var url = @$"{(secure ? "https://a" : "http://a")}"; '
     'db.Execute("CREATE TABLE lost_on_line (id INT)");\n', LINE_TAIL, "lost_on_line"),
    ("raw-interpolated-block", 'var pattern = $"""{root}{(deep ? "/**/*.cs" : "/*.cs")}""";\n',
     BLOCK_TAIL, "lost_between"),
    ("raw-interpolated-two-dollars-line",
     'var url = $$"""{{(secure ? "https://a" : "http://a")}}"""; '
     'db.Execute("CREATE TABLE lost_on_line (id INT)");\n', LINE_TAIL, "lost_on_line"),
    ("verbatim-ending-in-a-backslash-line", 'var path = @"C:\\"; var url = "http://a"; '
     'db.Execute("CREATE TABLE lost_on_line (id INT)");\n', LINE_TAIL, "lost_on_line"),
    ("verbatim-across-lines-line", 'var sql = @"select 1\n -- docs: http://example.com"; '
     'db.Execute("CREATE TABLE lost_on_line (id INT)");\n', LINE_TAIL, "lost_on_line"),
)


@pytest.mark.parametrize("first, tail, at_risk",
                         [shape[1:] for shape in LOST_SHAPES],
                         ids=[shape[0] for shape in LOST_SHAPES])
def test_a_statement_after_each_string_form_is_read(tmp_path, first, tail, at_risk):
    """Each form ends where C# ends it, so the statement a first-quote reading hides is read. The
    file's last statement is asserted first: it shows the file was read at all."""
    names, declined = table_names(tmp_path, first + tail)
    assert "real_after" in names
    assert at_risk in names
    assert declined is None


def test_a_quote_inside_a_hole_hides_no_real_comment(tmp_path):
    """The inner `"'"` is a string in the hole's code; read as a quote, it would run to the end
    of the line over the real comment, and the comment's text would be read as a statement."""
    names, _declined = table_names(
        tmp_path, 'var key = $"{map["\'"]}"; /* CREATE TABLE ghost_minted (id INT) */\n' + LOAD)
    assert "real_after" in names
    assert "ghost_minted" not in names


def test_a_doubled_brace_is_text_and_the_string_closes(tmp_path):
    names, declined = table_names(
        tmp_path, 'var s = $"a {{ b"; db.Execute("CREATE TABLE after_brace (id INT)");\n' + LOAD)
    assert "after_brace" in names
    assert declined is None


def test_a_hole_whose_comment_holds_its_closer_is_declined_and_read_with_no_hole(tmp_path):
    """Read with C#'s comment forms the hole ends on line 2; read without, at the `}` in the
    comment on line 1. The string is declined -- its line listed -- and read as the same form
    with no hole, so the statement after it is still read."""
    names, declined = table_names(
        tmp_path, 'var s = $@"{Fn(a, // note }\n b)}"; db.Execute("CREATE TABLE after_hole (id INT)");\n' + LOAD)
    assert "after_hole" in names
    assert declined == {"file.cs": [1]}


def test_a_declined_string_is_listed_in_the_scans_coverage(tmp_path):
    """Through the scan's own loader: the decline the table plane records is the one coverage
    publishes, with its sentence, for every plane that reads the view."""
    (tmp_path / "file.cs").write_text('var s = $@"{Fn(a, // note }\n b)}";\n', encoding="utf-8", newline="\n")
    config = ScanConfig()
    inventory = build_inventory(tmp_path, config)
    symbols_artifact = sym.build_symbols_artifact(tmp_path, inventory["manifest"], config)
    edges_artifact = edges.build_edges_artifact(tmp_path, symbols_artifact, config)
    assert edges_artifact["coverage"]["string_reader_declined"] == {"file.cs": [1]}
    assert (tables.string_reader_declined_blind_sentence({"file.cs": [1]})
            in edges_artifact["coverage"]["blind"])


def test_a_quote_inside_a_hole_mints_no_reference(tmp_path):
    assert reference_targets('var key = $"{map["\'"]}"; /* <img src="img/ghost.png"> */\n') == []


def test_a_reference_in_a_string_is_read(tmp_path):
    """The control for the plane: a src= written in an ordinary string is read."""
    assert reference_targets("var tag = \"<img src='img/real.png'>\";\n") == ["img/real.png"]


def test_the_raw_interpolated_form_is_tried_before_the_one_line_interpolated_form():
    """THE ORDER DECIDES THE READING. At `$\"\"\"`, both the raw interpolated form and the one-line
    interpolated form match; tried first, the one-line form ends the string at its second quote.
    This pin fails if the two are reordered."""
    entry = langs._GRAMMARLESS_BLANK_CONFIG[".cs"]
    specs = list(entry["preserve_delimited"])
    raw_interpolated = next(s for s in specs if s.pattern == r'\$("{3,})')
    one_line = next(s for s in specs if s.pattern == r'\$()"')
    assert specs.index(raw_interpolated) < specs.index(one_line)
    text = 'var pattern = $"""{root}{(deep ? "/**/*.cs" : "/*.cs")}""";\n' + BLOCK_TAIL
    shipped = sym.blank(text, **entry)
    swapped = list(specs)
    swapped[specs.index(raw_interpolated)], swapped[specs.index(one_line)] = one_line, raw_interpolated
    reordered = sym.blank(text, **dict(entry, preserve_delimited=tuple(swapped)))
    assert "lost_between" in shipped
    assert "lost_between" not in reordered


def test_limit_a_newline_inside_a_one_line_interpolated_strings_hole_declines_it(tmp_path):
    """LIMIT. C# 11 allows a newline inside a hole of a one-line interpolated string; this entry
    reads that form on one line, so such a string is declined, its line listed, and read as
    before."""
    names, declined = table_names(
        tmp_path, 'var s = $"{Fn(a,\n b)}"; db.Execute("CREATE TABLE after_newline (id INT)");\n' + LOAD)
    assert "after_newline" in names
    assert declined == {"file.cs": [1]}


def test_limit_a_comment_inside_a_two_dollar_raw_strings_hole_stays_text(tmp_path):
    """LIMIT. A `$$\"\"\"` string's holes open at `{{`, which a spec cannot declare (a hole closes
    at one bracket); the string is read as raw, so a comment written in a hole is text."""
    names, _declined = table_names(
        tmp_path, 'var s = $$"""{{f(/* CREATE TABLE ghost_in_hole (id INT) */ 1)}}""";\n' + LOAD)
    assert "real_after" in names
    assert "ghost_in_hole" in names
