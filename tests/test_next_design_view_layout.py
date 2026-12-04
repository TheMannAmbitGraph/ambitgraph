"""The Design view's records as a browser lays them out: the page written for a
real scan of a small invented codebase, opened in a headless browser at a
desktop width, and reached through its own controls -- the rail's Design item
and a folder's head -- before anything is measured.

These pins read what the browser drew, not the markup: how many lines a cell's
text takes, and whether it runs past its cell.
"""
import pytest

from ambitgraph.omniscient_next import standalone
from test_next_design_view_records import _RECORD_FILES, _scan

pytest.importorskip("playwright.sync_api",
                    reason="playwright is optional (see ambit doctor) -- "
                           "the browser pins skip without it")
from playwright.sync_api import sync_playwright  # noqa: E402

# the desktop width the Design view is read at
DESKTOP = {"width": 1280, "height": 900}

# the records table's count cell as drawn: its text, how many lines that text
# takes (one per distinct top of its line boxes), and its own and its text's widths
_COUNT_CELL = """() => {
  const row = document.querySelector('#pane-design tr.cd-row[data-lb^="cdrecord|"]');
  if (!row) return null;
  const cell = row.cells[row.cells.length - 1];
  const range = document.createRange();
  range.selectNodeContents(cell);
  const tops = new Set(Array.from(range.getClientRects()).map(rect => Math.round(rect.top)));
  return { text: cell.textContent, lines: tops.size, width: cell.clientWidth, scroll: cell.scrollWidth };
}"""


@pytest.fixture(scope="module")
def page_file(tmp_path_factory):
    """The written page of the codebase holding one admitted record.

    @param tmp_path_factory: pytest's factory of per-session folders (object)
    @return: the page file (Path)
    """
    data = _scan(tmp_path_factory, "design_layout_records", _RECORD_FILES)
    page = tmp_path_factory.mktemp("design_layout_page") / "design_layout.html"
    page.write_text(standalone.standalone_page(data["_run"], title="design layout"), encoding="utf-8")
    return page


@pytest.fixture(scope="module")
def browser():
    """One headless Chromium for the whole file."""
    with sync_playwright() as driver:
        chromium = driver.chromium.launch()
        yield chromium
        chromium.close()


def _design_index(browser, page_file, folder):
    """The page at the desktop width, its Design pane shown by the rail's own
    item and one folder opened by a click on its head.

    @param browser: the headless browser (Browser)
    @param page_file: the written page (Path)
    @param folder: the full path of the folder to open (str)
    @return: (the page, the errors it raised) (tuple)
    """
    context = browser.new_context(viewport=DESKTOP)
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(page_file.resolve().as_uri(), wait_until="load")
    page.wait_for_function("() => !!window.CP_NEXT")
    # the rail's item whose label reads Design
    page.locator(".sr-item", has=page.locator(".sr-label", has_text="Design")).first.click()
    page.wait_for_selector("#pane-design .cd-wrap")
    page.click("#pane-design .cd-fold[data-cd-dir='%s']" % folder)
    page.wait_for_selector("#pane-design tr.cd-row")
    return page, errors


def test_the_records_tables_count_cell_reads_on_one_line_at_a_desktop_width(browser, page_file):
    """At 1280 pixels the order shape's count phrase, "built ×2 · read ×2 at
    most", is drawn on one line inside its cell, never squeezed into a column
    of fragments.

    @param browser: the headless browser (Browser)
    @param page_file: the written page (Path)
    """
    page, errors = _design_index(browser, page_file, "shop")
    try:
        cell = page.evaluate(_COUNT_CELL)
    finally:
        page.context.close()
    assert not errors, "the page raised: {!r}".format(errors)
    assert cell is not None, "premise: the shop folder lists a record row"
    assert cell["text"] == "built ×2 · read ×2 at most", "premise: {!r}".format(cell)
    assert cell["lines"] == 1, "the count phrase reads on one line: {!r}".format(cell)
    assert cell["scroll"] <= cell["width"], "the count phrase stays inside its cell: {!r}".format(cell)
