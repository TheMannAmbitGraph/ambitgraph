"""Standing pins for how the engine reads PHP's heredoc and nowdoc, through PHP's own entry.

THE FORMS. A heredoc opens with `<<<ID` or `<<<"ID"` and a nowdoc with `<<<'ID'`, each followed
by a newline; both end at `ID` written at the start of a line, after optional spaces or tabs,
with no identifier character after it. Their text may hold anything -- a shell glob, a URL, a
`#` -- and none of it is a comment. A heredoc holds code in `{$...}` and `${...}`; a nowdoc
holds none. Read as code, a heredoc's `/*` hides every table statement up to the next real
comment's end.

THE PLANES. PHP has no symbol grammar here; its strings are read by the comments-only view,
which keeps string text, and the table plane reads statements from that view.

WHAT STAYS A LIMIT: PHP before 7.3 closed a heredoc only at its identifier in column one;
read by the newer rule, a line inside such a body that starts with the indented identifier
closes it.
"""
from ambitgraph import tables

BLOCK_TAIL = ('function early() { $db->query("CREATE TABLE lost_between (id INT)"); }\n'
              "/* helpers */\n"
              'function load() { $db->query("CREATE TABLE real_after (id INT)"); }\n')
LOAD = 'function load() { $db->query("CREATE TABLE real_after (id INT)"); }\n'


def table_names(tmp_path, text):
    """Write text as one PHP file and return the table plane's names and decline record for it.

    @param tmp_path: the test's own folder (pathlib.Path)
    @param text: the file's text (str)
    @return: (the sorted table names read, the decline record or None) (tuple of list and dict)
    """
    (tmp_path / "file.php").write_text(text, encoding="utf-8", newline="\n")
    result = tables.build_tables(tmp_path, ["file.php"])
    names = sorted(str(row["table"]) for row in result["tables"] if "table" in row)
    return names, result.get("string_reader_declined")


def test_a_comment_opener_in_a_heredocs_text_hides_no_statement(tmp_path):
    names, declined = table_names(
        tmp_path, "<?php\n$cmd = <<<SH\nrm -f /var/cache/app/*.tmp\nSH;\n" + BLOCK_TAIL)
    assert "real_after" in names
    assert "lost_between" in names
    assert declined is None


def test_a_comment_opener_in_a_nowdocs_text_hides_no_statement(tmp_path):
    names, _declined = table_names(
        tmp_path, "<?php\n$cmd = <<<'SH'\nrm -f /var/cache/app/*.tmp\nSH;\n" + BLOCK_TAIL)
    assert "real_after" in names
    assert "lost_between" in names


def test_a_heredoc_opened_with_a_quoted_identifier_reads_alike(tmp_path):
    names, _declined = table_names(
        tmp_path, '<?php\n$cmd = <<<"SH"\nrm -f /var/cache/app/*.tmp\nSH;\n' + BLOCK_TAIL)
    assert "lost_between" in names


def test_a_statement_written_in_a_heredoc_is_read(tmp_path):
    """The payload a heredoc holds is the payload the table plane reads."""
    names, declined = table_names(
        tmp_path, "<?php\n$sql = <<<SQL\nSELECT {$cols[\"//\"]} FROM t; CREATE TABLE heredoc_stmt (id INT);\nSQL;\n"
        + LOAD)
    assert "real_after" in names
    assert "heredoc_stmt" in names
    assert declined is None


def test_an_indented_closer_ends_the_heredoc(tmp_path):
    names, _declined = table_names(
        tmp_path, "<?php\nfunction f() {\n    $cmd = <<<SH\n    rm /var/app/*.tmp\n    SH;\n}\n" + BLOCK_TAIL)
    assert "lost_between" in names


def test_a_real_comment_after_a_heredoc_is_still_a_comment(tmp_path):
    names, _declined = table_names(
        tmp_path, "<?php\n$t = <<<SH\nx\nSH;\n/* CREATE TABLE ghost_after (id INT) */\n" + LOAD)
    assert "real_after" in names
    assert "ghost_after" not in names


def test_a_heredocs_hole_whose_comment_holds_its_closer_is_declined(tmp_path):
    names, declined = table_names(
        tmp_path, "<?php\n$q = <<<T\n{$f(1, // note }\n 2)}\nT;\n" + LOAD)
    assert "real_after" in names
    assert declined == {"file.php": [2]}
