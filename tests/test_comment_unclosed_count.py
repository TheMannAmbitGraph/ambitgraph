"""Tests for the list of files whose block comment never closes.

WHAT IS COUNTED. The blanker reads a block comment that has no closer as
running to the end of the text it was given: nothing after the opener is read.
That is the safe reading of text that cannot compile, and it is also what a
mis-read opener looks like from outside -- a file's tail gone with no sign of
it. So the fact is published: `blank()` marks a `report` when a block comment
runs to the end of its text unclosed, the file cache keeps the mark per file,
and the table plane lists the files and says so in one sentence.

EVERY BLOCK-COMMENT FORM IS COVERED: the first-closer form most languages use,
the depth-counting form of a language whose comments nest, and Ruby's
line-anchored form. A JSP file is read in pieces, so for it the unread text
runs to the end of the file (a top-level comment) or of the code span that
holds the comment.

A COMMENT THAT CLOSES AT THE LAST CHARACTER IS CLOSED. Each such case below
sits in one tree with a file that is truly unclosed, so the absence of the
closed file from the list is read beside a presence in the same result.

ONLY WHEN THERE IS ONE. A tree with no such file publishes neither the key nor
the sentence, so a clean scan's artifact is unchanged.
"""
from pathlib import Path

import pytest

from ambitgraph import edges
from ambitgraph import symbols as sym
from ambitgraph import tables
from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory


def _write(root: Path, relative_path: str, text: str) -> None:
    """Write one fixture file with its newlines untranslated."""
    target = root / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")


# One text per block-comment form the blanker has, each in an unclosed and a
# closed spelling. The closed spelling ends at its closer with no newline after
# it: the last character of the text is the last character of the comment.
_FORMS = {
    "first-closer": dict(
        arguments=dict(block_comments=(("/*", "*/"),)),
        unclosed="a /* never closed\nb\n",
        closed="a /* closed */"),
    "nesting": dict(
        arguments=dict(block_comments=(("/*", "*/"),), nested_block_comments=True),
        unclosed="a /* outer /* inner */ never closed\nb\n",
        closed="a /* outer /* inner */ closed */"),
    "line-anchored": dict(
        arguments=dict(line_anchored_block_comments=(("=begin", "=end"),)),
        unclosed="a\n=begin\nnever closed\n",
        closed="a\n=begin\nclosed\n=end"),
}


@pytest.mark.parametrize("form", sorted(_FORMS))
def test_blank_marks_the_report_when_a_block_comment_never_closes(form):
    """`blank()` writes the mark into the caller's report for the unclosed
    text and leaves the report empty for the closed one.

    Fails for a blanker that takes the end of the text for a closer in either
    direction: a comment that ends exactly at the last character is closed, and
    one that never reaches depth zero is not."""
    spec = _FORMS[form]
    unclosed_report, closed_report = {}, {}
    sym.blank(spec["unclosed"], report=unclosed_report, **spec["arguments"])
    sym.blank(spec["closed"], report=closed_report, **spec["arguments"])
    assert unclosed_report == {"block_comment_unclosed": True}
    assert closed_report == {}


def test_two_nested_comments_of_one_length_ending_in_a_closer_are_told_apart():
    """Two texts of the same length, each ending in a closer on its last two
    characters, each walked to the end of the text: one is closed there, the
    other is still one level deep. Only the first leaves the report empty.

    This is the pair an end index cannot tell apart, and neither can the
    text's last characters. Fails for an arm that takes "the walk reached the
    end of the text" for unclosed (the first text is then marked), and for one
    that takes "the text ends in a closer" for closed (the second is then not)."""
    closed_text = "/* a /* b */ */"
    unclosed_text = "/* a /* b    */"
    assert len(closed_text) == len(unclosed_text)
    assert closed_text.endswith("*/") and unclosed_text.endswith("*/")
    arguments = _FORMS["nesting"]["arguments"]
    closed_report, unclosed_report = {}, {}
    closed_view = sym.blank(closed_text, report=closed_report, **arguments)
    unclosed_view = sym.blank(unclosed_text, report=unclosed_report, **arguments)
    assert closed_view == unclosed_view == " " * len(closed_text)
    assert closed_report == {}
    assert unclosed_report == {"block_comment_unclosed": True}


def test_blank_takes_no_report_by_default():
    """With no report passed the unclosed text is blanked as before and
    nothing is raised: the report is an option, not a requirement."""
    text = "a /* never closed\nb\n"
    assert sym.blank(text, block_comments=(("/*", "*/"),)) == "a " + " " * 15 + "\n \n"


# One file per route the comments-only view takes to the blanker.
_UNCLOSED_FILES = {
    "file.kt": "fun a() {}\n/* never closed\nCREATE TABLE ghost (id INT);\n",
    "file.kts": "fun a() {}\n/* never closed\nCREATE TABLE ghost (id INT);\n",
    "file.c": "int a;\n/* never closed\n",
    "File.java": "class A {}\n/* never closed\n",
    "file.rb": "x = 1\n=begin\nnever closed\n",
    "top.jsp": "<p>hi</p>\n<%-- never closed\n",
    "span.jsp": "<% int a = 1; /* never closed %>\n<p>after</p>\n",
    "file.html": "<p>x</p>\n<!-- never closed\n",
    "file.rs": "fn a() {}\n/* never closed\n",
}


@pytest.mark.parametrize("file_name", sorted(_UNCLOSED_FILES))
def test_the_comments_only_view_passes_the_report_through(file_name):
    """The extension-keyed seam hands the caller's report to every blanker call
    it makes for the file -- a grammarless extension, a language with a
    grammar, and both pieces of a JSP file.

    Fails when one route drops the report: that route's files would never be
    listed."""
    report = {}
    sym.blank_comments_only(Path(file_name).suffix.lower(), _UNCLOSED_FILES[file_name],
                            allow_unknown=True, report=report)
    assert report == {"block_comment_unclosed": True}


@pytest.mark.parametrize("file_name", sorted(_UNCLOSED_FILES))
def test_the_table_plane_lists_a_file_whose_comment_never_closes(tmp_path, file_name):
    """The table plane's result lists the file and carries the sentence that
    names the count and the file."""
    _write(tmp_path, file_name, _UNCLOSED_FILES[file_name])
    result = tables.build_tables(tmp_path, [file_name])
    assert result["comment_unclosed_files"] == [file_name]
    assert tables.comment_unclosed_blind_sentence([file_name]) in result["blind"]


_CLOSED_AT_THE_LAST_CHARACTER = {
    "first-closer": ("closed.c", "int a;\n/* closed */", "open.c", "int a;\n/* open\n"),
    "nesting": ("closed.kt", "/* outer /* inner */ closed */",
                "open.kt", "/* outer /* inner */ open\n"),
    "line-anchored": ("closed.rb", "x = 1\n=begin\nclosed\n=end",
                      "open.rb", "x = 1\n=begin\nopen\n"),
}


@pytest.mark.parametrize("form", sorted(_CLOSED_AT_THE_LAST_CHARACTER))
def test_a_comment_closing_at_the_last_character_is_not_listed(tmp_path, form):
    """Of two files in one tree, only the one whose comment has no closer is
    listed; the one whose closer is the file's last characters is not."""
    closed_name, closed_text, open_name, open_text = _CLOSED_AT_THE_LAST_CHARACTER[form]
    _write(tmp_path, closed_name, closed_text)
    _write(tmp_path, open_name, open_text)
    result = tables.build_tables(tmp_path, [closed_name, open_name])
    assert result["comment_unclosed_files"] == [open_name]


def test_a_clean_tree_publishes_neither_the_key_nor_the_sentence(tmp_path):
    """A tree with one unclosed file publishes both; the same tree without
    that file publishes neither. The first half is what shows the second half's
    absences are read from a result that can hold them."""
    _write(tmp_path / "with", "clean.kt", "/* closed */\nfun a() {}\n")
    _write(tmp_path / "with", "open.kt", "fun a() {}\n/* open\n")
    _write(tmp_path / "without", "clean.kt", "/* closed */\nfun a() {}\n")
    with_one = tables.build_tables(tmp_path / "with", ["clean.kt", "open.kt"])
    without = tables.build_tables(tmp_path / "without", ["clean.kt"])
    assert with_one["comment_unclosed_files"] == ["open.kt"]
    assert any(sentence.startswith(tables.COMMENT_UNCLOSED_SENTENCE_PREFIX)
               for sentence in with_one["blind"])
    assert "comment_unclosed_files" not in without
    assert not any(sentence.startswith(tables.COMMENT_UNCLOSED_SENTENCE_PREFIX)
                   for sentence in without["blind"])


def test_the_sentence_names_the_count_and_the_first_file():
    """The sentence starts with its prefix, counts the files, names the first
    in sorted order whatever order it was given, and says where the full list
    is published."""
    two = tables.comment_unclosed_blind_sentence(["b/second.kt", "a/first.kt"])
    one = tables.comment_unclosed_blind_sentence(["only.c"])
    assert two.startswith(tables.COMMENT_UNCLOSED_SENTENCE_PREFIX)
    assert one.startswith(tables.COMMENT_UNCLOSED_SENTENCE_PREFIX)
    assert "2 files" in two and "a/first.kt" in two and "b/second.kt" not in two
    assert "1 file," in one and "only.c" in one
    assert "comment_unclosed_files" in two


def _edges_artifact(root: Path) -> dict:
    """Run the scan's own three passes over `root` and return the edges artifact."""
    config = ScanConfig()
    inventory = build_inventory(root, config)
    symbols_artifact = sym.build_symbols_artifact(root, inventory["manifest"], config)
    return edges.build_edges_artifact(root, symbols_artifact, config)


def test_the_edges_artifact_publishes_the_list_only_when_a_file_has_one(tmp_path):
    """A scan of a tree with one unclosed file publishes the list and the
    sentence in the edges artifact's coverage; a scan of the same tree without
    it publishes neither."""
    _write(tmp_path / "with", "Clean.java", "/* closed */\nclass Clean {}\n")
    _write(tmp_path / "with", "Open.java", "class Open {}\n/* open\n")
    _write(tmp_path / "without", "Clean.java", "/* closed */\nclass Clean {}\n")
    with_one = _edges_artifact(tmp_path / "with")["coverage"]
    without = _edges_artifact(tmp_path / "without")["coverage"]
    assert with_one["comment_unclosed_files"] == ["Open.java"]
    assert tables.comment_unclosed_blind_sentence(["Open.java"]) in with_one["blind"]
    assert "comment_unclosed_files" not in without
    assert not any(str(sentence).startswith(tables.COMMENT_UNCLOSED_SENTENCE_PREFIX)
                   for sentence in without["blind"])
