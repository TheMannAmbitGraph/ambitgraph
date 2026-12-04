"""The screen reads the families instead of deciding them.

The engine owns the one taxonomy. A category table and classifier of the
screen's own, in `library.js`, would be a second classifier over the same
population: it would disagree with the engine about some files and could lack
a category the engine has, such as Scripts.

Pins:
  * the module defines no category table and no classifier of its own -- the
    identifiers are absent from the CODE, not merely unused.
  * it reads `data.families` and each node's `fam`.
  * a board shows its family's definition, so a reader who clicked a tile
    learns why those files are grouped.
  * the home page does not tell the reader that the kinds come from paths.

Read as SOURCE, with a control proving the reader sees the file: these pins
guard what the shipped module contains. The behaviour over a real payload is
pinned by the data tests beside them (test_next_families.py) and by
screenshots of the rendered screen.
"""
import re

from ambitgraph.omniscient_next import modules_js


def _library_js():
    """The shipping library module's source, comments stripped.

    Steps: take the concatenated module text, keep only the library module's
    own class, then remove block and line comments so a pin cannot pass or
    fail on prose ABOUT a classifier."""
    js = modules_js()
    start = js.index("class LibraryView")
    end = js.index("\nclass ", start + 1) if "\nclass " in js[start + 1:] else len(js)
    body = js[start:end]
    body = re.sub(r"/\*.*?\*/", "", body, flags=re.S)
    body = re.sub(r"(?m)^\s*//.*$", "", body)
    return body


def test_the_reader_really_sees_the_module():
    """The control for every pin below: a source check that reads an empty
    string passes everything. This one fails if the slice is wrong."""
    body = _library_js()
    assert "class LibraryView" in body
    assert len(body) > 2000, len(body)


def test_the_module_carries_no_category_table_and_no_classifier():
    body = _library_js()
    assert "_CATS" not in body
    assert "_catOf" not in body


def test_the_module_reads_the_run_s_own_families():
    body = _library_js()
    assert "families" in body, "the taxonomy comes from the data"
    assert re.search(r"\.fam\b", body), "each node's family is read, not derived"


def test_a_board_shows_its_family_s_definition():
    body = _library_js()
    assert "definition" in body


def test_the_home_page_no_longer_says_the_kinds_come_from_paths():
    """The sentence is true only of a screen that classifies by path. This
    screen shows the engine's answer, so on its page the sentence is a false
    claim about the product, and a false sentence on the page is a defect."""
    js = modules_js()
    assert "derived from paths in this demo" not in js
