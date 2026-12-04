"""tests/test_docs_quickstart.py -- QUICKSTART.md on which files a scan admits and how a command ends.

The page tells the reader which files' whole text reaches an assistant's
model, and what each exit code means. These tests hold those two passages to
the code: a scan admits by file extension and size as well as by git's
listing, and an error the tool does not handle ends with exit 1.
"""
from pathlib import Path

from ambitgraph import langs
from ambitgraph.config import ScanConfig

ROOT = Path(__file__).resolve().parents[1]
DOC = (ROOT / "QUICKSTART.md").read_text(encoding="utf-8")


def _paragraph_with(words):
    """The one paragraph of the page that holds the words, on one line.

    @param words: text the paragraph carries (str)
    @return: the paragraph, white space folded (str)
    """
    found = [" ".join(p.split()) for p in DOC.split("\n\n") if words in " ".join(p.split())]
    assert len(found) == 1, f"{len(found)} paragraphs of QUICKSTART.md hold {words!r}"
    return found[0]


def test_the_page_says_a_scan_admits_by_extension_and_size_too():
    # the default settings admit code extensions only and skip a large file,
    # so a tracked README.md or a 1 MB bundle is not sent
    assert ".py" in langs.ENGINE_DEFAULT_INCLUDE_EXT
    assert ".md" not in langs.ENGINE_DEFAULT_INCLUDE_EXT
    assert ".txt" not in langs.ENGINE_DEFAULT_INCLUDE_EXT
    limit = ScanConfig().max_file_bytes
    paragraph = _paragraph_with("The scan admits")
    assert "extension" in paragraph
    assert f"{limit:,} bytes" in paragraph, (
        f"the default size limit is {limit} bytes and the page does not say so")


def test_the_exit_code_section_says_how_an_error_the_tool_does_not_handle_ends():
    section = " ".join(DOC[DOC.index("## Exit codes"):].split())
    assert "`2` refused" in section
    assert "Python's own error" in section and "exit `1`" in section
