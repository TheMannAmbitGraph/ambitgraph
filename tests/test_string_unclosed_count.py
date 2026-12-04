"""Tests for the list of files where a string that holds no code never closes.

WHAT IS COUNTED. A delimited string whose closer is never found runs to the end of the text it
was given. For a form that holds no code -- a Go raw string, a C++ raw string, a C#
verbatim or raw string, a PHP nowdoc, a Ruby heredoc -- nothing records that today, and the text
after its opener is not read as the file's code: blanked to the end, or kept as the string's
text. `blank()` now marks a `report` with "string_unclosed" when such a string runs to the end
of its text, the file cache keeps the mark per file, and the table plane lists the files in
`string_unclosed_files` with one sentence.

ONE KEY PER FILE, BY WHAT ITS STRING HOLDS. A form that holds code and never closes is declined
and listed in `string_reader_declined`; it is never marked here as well.

THE C# AND PHP FORMS ARE NOT TAKEN WHEN THEY NEVER CLOSE. Their specs set
`unclosed_falls_through`: an opener with no closer before the end of the text is left to the
readings after the delimited ones, so the rest of the file is read as a reader that knows no
such form reads it -- a nowdoc written in the markup outside `<?php` no longer takes every table
statement after it. The file is still listed. A Go raw string keeps blanking to the end.

A STRING THAT CLOSES AT THE LAST CHARACTER IS CLOSED, and ONLY WHEN THERE IS ONE is the key
published: a clean scan's artifact is unchanged.
"""
from pathlib import Path

import pytest

from ambitgraph import edges
from ambitgraph import langs
from ambitgraph import symbols as sym
from ambitgraph import tables
from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory
from ambitgraph.symbols import Delimited


def _write(root: Path, relative_path: str, text: str) -> None:
    """Write one fixture file with its newlines untranslated."""
    target = root / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")


def _report(file_name: str, text: str) -> dict:
    """Read one text through the comments-only seam its extension routes to; return the report."""
    report = {}
    sym.blank_comments_only(Path(file_name).suffix.lower(), text, allow_unknown=True, report=report)
    return report


def _table_names(root: Path, files: dict) -> dict:
    """Write the files under root and return the table plane's result for them."""
    for name, text in files.items():
        _write(root, name, text)
    return tables.build_tables(root, sorted(files))


# One file per form that holds no code and can run to the end of its text, each never closed.
_UNCLOSED = {
    "file.go": "package a\nvar x = `never closed\nvar y = 1\n",
    "raw.cpp": 'auto s = R"x(never closed\nint y;\n',
    "heredoc.rb": "x = <<~SQL\nnever closed\n",
    "verbatim.cs": 'var p = @"never closed\nvar y = 1;\n',
    "raw.cs": 'var r = """\nnever closed\n',
    "nowdoc.php": "<?php\n$x = <<<'EOF'\nnever closed\n",
}


@pytest.mark.parametrize("file_name", sorted(_UNCLOSED))
def test_the_comments_only_view_marks_a_string_that_never_closes(file_name):
    """Each route the comments-only view takes to the blanker hands the mark back, and nothing
    else: a string that holds no code is never listed as declined."""
    assert _report(file_name, _UNCLOSED[file_name]) == {"string_unclosed": True}


# The same forms, each closed by the last characters of its text.
_CLOSED_AT_THE_LAST_CHARACTER = {
    "file.go": "var x = `closed`",
    "raw.cpp": 'auto s = R"x(closed)x"',
    "block.swift": 'let s = #"""\nclosed\n"""#',
    "verbatim.cs": 'var p = @"closed"',
    "raw.cs": 'var r = """closed"""',
    "nowdoc.php": "<?php\n$x = <<<'EOF'\nclosed\nEOF",
}


@pytest.mark.parametrize("file_name", sorted(_CLOSED_AT_THE_LAST_CHARACTER))
def test_a_string_closing_at_the_last_character_is_not_marked(file_name):
    """A closer that is the text's last characters closes the string: the walk reached the end
    of the text, but the string did not run past it."""
    assert _report(file_name, _CLOSED_AT_THE_LAST_CHARACTER[file_name]) == {}


# Forms that hold code, each never closed: declined, and not marked as well.
_DECLINED_NOT_MARKED = {
    "file.js": ("const t = `never closed\nconst y = 1;\n", [1]),
    "heredoc.php": ("<?php\n$x = <<<EOF\nnever closed\n", [2]),
    "verbatim.cs": ('var p = $@"never closed\n', [1]),
    "raw_interpolated.cs": ('var r = $"""\nnever closed\n', [1]),
    "block.swift": ('let s = #"""\nnever closed\n', [1]),
    "line.swift": ('let s = #"never closed\nlet y = 1\n', [1]),
}


@pytest.mark.parametrize("file_name", sorted(_DECLINED_NOT_MARKED))
def test_a_string_that_holds_code_and_never_closes_is_declined_and_not_marked(file_name):
    """Each file is listed under the one key that names what its string holds. In C#, the
    characters after an opener's first are themselves an opener of a form that holds no code
    (`$@"` holds `@"`, `$\"\"\"` holds `\"\"\"`); none is tried inside an opener that never closes."""
    text, lines = _DECLINED_NOT_MARKED[file_name]
    assert _report(file_name, text) == {"string_reader_declined": lines}


def test_a_nowdoc_in_the_markup_no_longer_takes_the_rest_of_the_file(tmp_path):
    """A nowdoc shown in the markup outside `<?php` is read as code, never closes, and is left to
    the later readings: the statement after it is read, as it is by a reader that knows no
    nowdoc, and the file is listed."""
    result = _table_names(tmp_path, {"page.php": (
        '<?php $db->query("CREATE TABLE before_doc (id INT)"); ?>\n'
        "<pre>\n$x = <<<'EOF'\nexample\n</pre>\n"
        '<?php $db->query("CREATE TABLE after_doc (id INT)"); ?>\n')})
    assert sorted(row["table"] for row in result["tables"]) == ["after_doc", "before_doc"]
    assert result["string_unclosed_files"] == ["page.php"]
    assert "string_reader_declined" not in result


def test_an_unclosed_verbatim_string_no_longer_takes_the_rest_of_the_file(tmp_path):
    """A C# verbatim string that never closes is left to the later readings: its quote opens the
    ordinary one-line string, and the statement on the next line is read. No quote follows the
    opener anywhere, so the verbatim string has nothing to close at."""
    result = _table_names(tmp_path, {"file.cs": (
        'var p = @"never closed\n'
        "CREATE TABLE after_verbatim (id INT);\n")})
    assert [row["table"] for row in result["tables"]] == ["after_verbatim"]
    assert result["string_unclosed_files"] == ["file.cs"]


def test_an_unclosed_raw_string_with_two_dollars_leaves_its_whole_opener_to_the_later_readings(tmp_path):
    """`$$\"\"\"` never closes, so its whole opener goes to the later readings: no string form is
    tried again inside it, where `$\"\"\"` and `\"\"\"` would each match one character on. The
    rest of the file is read as a reader without these forms reads it, and the file is listed
    once, as a string that holds no code."""
    result = _table_names(tmp_path, {"file.cs": (
        'var r = $$"""\nnever closed\n/* CREATE TABLE ghost6 (id INT) */\n'
        'db.Execute("CREATE TABLE after6 (id INT)");\n')})
    assert [row["table"] for row in result["tables"]] == ["after6"]
    assert result["string_unclosed_files"] == ["file.cs"]
    assert "string_reader_declined" not in result


def test_an_opener_left_by_a_form_that_blanks_its_text_is_read_whole_by_the_later_readings():
    """The forms that blank their text leave an unclosed opener whole as well. With `##"` set to
    fall through and `#"` not, an unclosed `##"` is not read again as `#"` one character on --
    which would blank the rest of the text -- so the next line stays code."""
    report = {}
    specs = (Delimited(r'(##)"', '"%s', unclosed_falls_through=True), Delimited(r'(#)"', '"%s'))
    text = 'x = ##"never closed\ny = 1\n'
    view = sym.blank(text, delimited=specs, strings=('"',), report=report)
    assert "y = 1" in view
    assert report == {"string_unclosed": True}


def test_an_unclosed_go_raw_string_still_blanks_the_rest_of_the_file():
    """Go's raw string sets no fallback: its opener stays as code and every character after it is
    blanked, as before -- the code on the next line is gone from the view -- and the report now
    carries the mark."""
    report = {}
    text = "package a\nvar x = `never closed\nvar after = 1\n"
    view = sym.blank_comments_only(".go", text, allow_unknown=True, report=report)
    assert view.startswith("package a\nvar x = `")
    assert "var after = 1" not in view and "never" not in view
    assert len(view) == len(text)
    assert report == {"string_unclosed": True}


@pytest.mark.parametrize("file_name", sorted(_UNCLOSED))
def test_the_table_plane_lists_a_file_whose_string_never_closes(tmp_path, file_name):
    """The table plane's result lists the file and carries the sentence naming the count and the file."""
    result = _table_names(tmp_path, {file_name: _UNCLOSED[file_name]})
    assert result["string_unclosed_files"] == [file_name]
    assert tables.string_unclosed_blind_sentence([file_name]) in result["blind"]


def test_a_clean_tree_publishes_neither_the_key_nor_the_sentence(tmp_path):
    """A tree with one unclosed file publishes both; the same tree without it publishes neither.
    The first half shows the second half's absences are read from a result that can hold them."""
    with_one = _table_names(tmp_path / "with", {"clean.go": "var x = `closed`\n",
                                                "open.go": "var y = `open\n"})
    without = _table_names(tmp_path / "without", {"clean.go": "var x = `closed`\n"})
    assert with_one["string_unclosed_files"] == ["open.go"]
    assert any(s.startswith(tables.STRING_UNCLOSED_SENTENCE_PREFIX) for s in with_one["blind"])
    assert "string_unclosed_files" not in without
    assert not any(s.startswith(tables.STRING_UNCLOSED_SENTENCE_PREFIX) for s in without["blind"])


def test_a_file_is_listed_under_the_key_of_what_its_string_holds(tmp_path):
    """Of two PHP files in one tree, the unclosed nowdoc's is listed as unclosed and the unclosed
    heredoc's as declined, each under one key only."""
    result = _table_names(tmp_path, {"nowdoc.php": "<?php\n$x = <<<'EOF'\nnever closed\n",
                                     "heredoc.php": "<?php\n$x = <<<EOF\nnever closed\n"})
    assert result["string_unclosed_files"] == ["nowdoc.php"]
    assert result["string_reader_declined"] == {"heredoc.php": [2]}


def test_the_sentence_names_the_count_and_the_first_file():
    """The sentence starts with its prefix, counts the files, names the first in sorted order
    whatever order it was given, and says where the full list is published."""
    two = tables.string_unclosed_blind_sentence(["b/second.go", "a/first.cs"])
    one = tables.string_unclosed_blind_sentence(["only.php"])
    assert two.startswith(tables.STRING_UNCLOSED_SENTENCE_PREFIX)
    assert "2 files" in two and "a/first.cs" in two and "b/second.go" not in two
    assert "1 file," in one and "only.php" in one
    assert "string_unclosed_files" in two


def test_the_declined_sentence_says_how_a_declined_string_was_read():
    """A declined string is read as the same form with no hole, ending at its own closer -- a
    heredoc's identifier, a verbatim string's quote -- so the declined list's sentence says so,
    and does not say it ends at its first closing quote."""
    sentence = tables.string_reader_declined_blind_sentence({"a.php": [2]})
    assert "the same form with no hole, to its own closer" in sentence
    assert "first closing quote" not in sentence


def _edges_artifact(root: Path) -> dict:
    """Run the scan's own three passes over `root` and return the edges artifact."""
    config = ScanConfig()
    inventory = build_inventory(root, config)
    symbols_artifact = sym.build_symbols_artifact(root, inventory["manifest"], config)
    return edges.build_edges_artifact(root, symbols_artifact, config)


def test_the_edges_artifact_publishes_the_list_only_when_a_file_has_one(tmp_path):
    """A scan of a tree with one unclosed Go raw string publishes the list and the sentence in the
    edges artifact's coverage; a scan of the same tree without that file publishes neither."""
    _write(tmp_path / "with", "clean.go", "package a\nvar x = `closed`\n")
    _write(tmp_path / "with", "open.go", "package a\nvar y = `open\n")
    _write(tmp_path / "without", "clean.go", "package a\nvar x = `closed`\n")
    with_one = _edges_artifact(tmp_path / "with")["coverage"]
    without = _edges_artifact(tmp_path / "without")["coverage"]
    assert with_one["string_unclosed_files"] == ["open.go"]
    assert tables.string_unclosed_blind_sentence(["open.go"]) in with_one["blind"]
    assert "string_unclosed_files" not in without
    assert not any(str(s).startswith(tables.STRING_UNCLOSED_SENTENCE_PREFIX) for s in without["blind"])


def test_the_field_is_off_unless_a_spec_sets_it_and_is_part_of_the_spec():
    """The field defaults off, must be a bool, and two specs differing only in it are different
    specs -- the compiled-spec cache is keyed on every field."""
    plain = Delimited(r"`", "%s`")
    falling = Delimited(r"`", "%s`", unclosed_falls_through=True)
    assert plain.unclosed_falls_through is False
    assert falling.unclosed_falls_through is True
    assert plain != falling and hash(plain) != hash(falling)
    with pytest.raises(TypeError):
        Delimited(r"`", "%s`", unclosed_falls_through=1)


def test_the_specs_that_leave_an_unclosed_span_to_the_later_readings_are_exactly_these():
    """Every C# and PHP form sets the field and no other language's does, so a form gains or
    loses the fallback only where this list is changed with it."""
    carriers = sorted(
        f"{table}[{key!r}] {spec.pattern}"
        for table in ("_LANG_BLANK_CONFIG", "_GRAMMARLESS_BLANK_CONFIG", "_LANG_INTERIOR_BLANK_CONFIG")
        for key, entry in getattr(langs, table).items()
        for spec in entry.get("delimited", ()) + entry.get("preserve_delimited", ())
        if spec.unclosed_falls_through)
    expected = sorted(
        f"_GRAMMARLESS_BLANK_CONFIG[{ext!r}] {spec.pattern}"
        for ext in (".cs", ".php")
        for spec in langs._GRAMMARLESS_BLANK_CONFIG[ext]["preserve_delimited"])
    assert carriers == expected
    assert len(carriers) == 10


def test_a_one_line_spec_whose_closer_counts_only_at_a_line_start_is_accepted():
    """The refusal of a one-line spec reads the same rule as the walk's routing: a spec with a
    line-start closer is read by the character walk, which stops at a newline, so the one-line
    axis is enforced and the spec is accepted. With neither escapes, a hole nor a line-start
    closer it would take the fast find and is refused."""
    spec = Delimited(r"<<<'(\w+)'\n", "%s", single_line=True, closer_at_line_start=True)
    assert spec.single_line is True
    with pytest.raises(ValueError):
        Delimited(r"`", "%s`", single_line=True)
