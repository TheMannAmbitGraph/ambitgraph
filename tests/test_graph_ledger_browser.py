"""The Graph's Ledger on the real standalone page, driven in a headless browser the way a reader drives it.

A sample package is written here and scanned through the real pipeline, and
the standalone page is built from that run, so every pin reads the page a
reader gets: the served modules, the wiring between them and the scan's own
page data. In the sample the seed pkg/core.py and pkg/helper.py include and
call each other, so the Table lists helper.py once per direction while the
Ledger lists it once; heavy.py and plain.py only point at the seed. A second
sample links its seed to one file in each of seven families, one of them with
a file name longer than a column is wide, and the layout pins read that
Ledger's boxes at a desktop width of 1280 px.
"""
import pytest

import ambitgraph.inventory as inventory
from ambitgraph.config import ScanConfig
from ambitgraph.omniscient_next import standalone
from ambitgraph.pipeline import advance
from test_graph_ledger import MIXED_SAMPLE

pytest.importorskip("playwright.sync_api",
                    reason="playwright is optional (see ambit doctor) -- "
                           "the browser pins skip without it")
from playwright.sync_api import sync_playwright  # noqa: E402

SEED = "pkg/core.py"


@pytest.fixture(scope="module")
def _page_file(tmp_path_factory):
    """Scan the sample once and write the standalone page built from its run.

    The scan walks the folder rather than asking git, so it never depends on
    the host's git state.
    @param tmp_path_factory: pytest's folder maker for module-wide fixtures
    @return: the written page (Path)
    """
    folder = tmp_path_factory.mktemp("ledger-page")
    repo = folder / "repo"
    for rel, text in MIXED_SAMPLE.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8", newline="\n")
    run = folder / "run"
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(inventory, "_git_files", lambda repo: None)
        advance(repo, ScanConfig(), run)
    page = folder / "ledger.html"
    page.write_text(standalone.standalone_page(str(run), title="ledger"),
                    encoding="utf-8", newline="\n")
    return page


@pytest.fixture(scope="module")
def _browser():
    """One headless Chromium for the whole file."""
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        yield browser
        browser.close()


@pytest.fixture
def pg(_browser, _page_file):
    """A fresh page, booted, showing the Graph seeded on pkg/core.py; the test fails if the page raised."""
    context = _browser.new_context(viewport={"width": 1280, "height": 900})
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(_page_file.resolve().as_uri(), wait_until="load")
    page.wait_for_function("() => !!window.CP_NEXT")
    page.evaluate("id => { CP_NEXT.switchView('graph'); CP_NEXT.sg.seedByQuery(id); }", SEED)
    yield page
    context.close()
    assert not errors, "the page raised: %r" % (errors,)


def _count(page):
    """The open Filter panel's match count, as the reader sees it: "N of M".

    Cut at " neighbour", which both "1 of 1 neighbour matches" and "4 of 4
    neighbours match" carry.
    """
    return page.locator(".fp-panel.fp-open .fp-count").inner_text().split(" neighbour")[0]


def test_the_open_filter_count_follows_a_switch_to_the_ledger_and_back(pg):
    """The Filter's "N of M neighbours match" counts what the mode lists, also when the mode changes under it.

    Logic: in the Table the seed has four rows, helper.py once per direction;
    the Ledger lists three files. With the panel open the reader clicks Ledger
    and then Table again, and each time the count equals the rows drawn.
    """
    pg.click('#pane-graph .sg-mode[data-m="table"]')
    pg.locator("#sh-filter").click()
    table_rows = pg.locator("#pane-graph .sg-canvas tbody tr").count()
    assert table_rows == 4, table_rows
    assert _count(pg) == "4 of 4", _count(pg)
    pg.click('#pane-graph .sg-mode[data-m="ledger"]')
    ledger_rows = pg.locator("#pane-graph .sg-l-row").count()
    assert ledger_rows == 3, ledger_rows
    assert _count(pg) == "3 of 3", "the open panel kept the Table's count over the Ledger"
    pg.click('#pane-graph .sg-mode[data-m="table"]')
    assert _count(pg) == "4 of 4", "the open panel kept the Ledger's count over the Table"


def test_the_open_filter_says_one_neighbour_matches_in_the_singular(pg):
    """With one neighbour listed the Filter reads "1 of 1 neighbour matches".

    Logic: seeded on pkg/helper.py, the Table lists core.py once per direction,
    two rows, and the Ledger lists it once. The Ledger's count is the case of
    one; the Table's, the control, reads exactly "2 of 2 neighbours match", as
    the panel always has.
    """
    pg.evaluate("id => CP_NEXT.sg.seedByQuery(id)", "pkg/helper.py")
    pg.click('#pane-graph .sg-mode[data-m="table"]')
    pg.locator("#sh-filter").click()
    line = pg.locator(".fp-panel.fp-open .fp-count")
    assert pg.locator(ROWS["table"]).count() == 2  # premise
    assert line.inner_text() == "2 of 2 neighbours match", line.inner_text()
    pg.click('#pane-graph .sg-mode[data-m="ledger"]')
    assert pg.locator(ROWS["ledger"]).count() == 1  # premise
    assert line.inner_text() == "1 of 1 neighbour matches", line.inner_text()


# where each mode's rows live, so one pin reaches the Ledger's doors and the Table's
ROWS = {"ledger": "#pane-graph .sg-l-row", "table": "#pane-graph .sg-canvas tbody tr"}

# whether the last key press reaching the document had its default action
# cancelled by the control it landed on (Space would otherwise scroll the page)
_PREVENTED_PROBE = (
    "window.__prevented = null;"
    "document.addEventListener('keydown', pressed => {"
    "  window.__prevented = pressed.defaultPrevented; });")


def _press_door(page, mode, door):
    """Draw a mode, focus its first row's door of one kind, and answer which file that door names.

    @param page: the booted page (Page)
    @param mode: "ledger" or "table" (str)
    @param door: "seed" for the re-seed door, "lib" for the Library door (str)
    @return: the door's file, as its node index (int)
    """
    page.click('#pane-graph .sg-mode[data-m="%s"]' % mode)
    page.evaluate(_PREVENTED_PROBE)
    target = page.locator("%s [data-%s]" % (ROWS[mode], door)).first
    target.focus()
    return int(target.get_attribute("data-" + door))


@pytest.mark.parametrize("key", ["Enter", " "])
@pytest.mark.parametrize("mode", ["ledger", "table"])
def test_a_focused_reseed_door_reseeds_on_enter_and_on_space(pg, mode, key):
    """A re-seed door takes keyboard focus, so Enter and Space on it re-aim the Graph, as a click does."""
    target = _press_door(pg, mode, "seed")
    assert pg.evaluate("() => CP_NEXT.sg.seed") != target, "the first row's door named the seed itself"
    pg.keyboard.press(key)
    assert pg.evaluate("() => CP_NEXT.sg.seed") == target, (mode, key)
    assert pg.evaluate("() => window.__prevented") is True, "the key went on to scroll or submit"
    assert pg.evaluate("() => document.getElementById('pane-graph').hidden") is False


@pytest.mark.parametrize("key", ["Enter", " "])
@pytest.mark.parametrize("mode", ["ledger", "table"])
def test_a_focused_library_door_opens_the_file_on_enter_and_on_space(pg, mode, key):
    """A Library door takes keyboard focus, so Enter and Space on it open that file's Library page, as a click does."""
    target = _press_door(pg, mode, "lib")
    pg.keyboard.press(key)
    assert pg.evaluate("() => document.getElementById('pane-library').hidden") is False, (mode, key)
    opened = pg.evaluate("() => [CP_NEXT.lb._state.level, CP_NEXT.lb._state.file]")
    assert opened == ["file", target], (mode, key, opened)
    assert pg.evaluate("() => window.__prevented") is True, "the key went on to scroll or submit"


@pytest.mark.parametrize("way", ["click", "Enter", " "])
@pytest.mark.parametrize("mode", ["ledger", "table"])
def test_the_open_filter_count_follows_a_reseed_through_a_row_door(pg, mode, way):
    """The open Filter's "N of M neighbours match" counts the new seed's rows after a re-seed door is used.

    Logic: with the panel open on pkg/core.py the count equals the rows drawn;
    the reader then re-seeds through the first row's re-seed door, by a click,
    by Enter or by Space on the focused door. The new seed lists a different
    number of rows (the control, so a count left from the old seed shows), and
    the panel's count equals the rows the new seed draws.
    """
    pg.click('#pane-graph .sg-mode[data-m="%s"]' % mode)
    pg.locator("#sh-filter").click()
    before = pg.locator(ROWS[mode]).count()
    assert _count(pg) == "%d of %d" % (before, before), _count(pg)
    door = pg.locator("%s [data-seed]" % ROWS[mode]).first
    target = int(door.get_attribute("data-seed"))
    if way == "click":
        door.click()
    else:
        door.focus()
        pg.keyboard.press(way)
    assert pg.evaluate("() => CP_NEXT.sg.seed") == target, (mode, way)
    after = pg.locator(ROWS[mode]).count()
    assert after != before, "the new seed lists as many rows as the old one, so this pin proved nothing"
    assert _count(pg) == "%d of %d" % (after, after), "the open panel kept the old seed's count"


def test_a_key_other_than_enter_or_space_leaves_a_door_alone(pg):
    """Only the two keys a button answers act on a door; another key re-seeds nothing and cancels nothing."""
    seed = pg.evaluate("() => CP_NEXT.sg.seed")
    _press_door(pg, "ledger", "seed")
    pg.keyboard.press("a")
    assert pg.evaluate("() => CP_NEXT.sg.seed") == seed
    assert pg.evaluate("() => window.__prevented") is False


# a file in pkg/ whose base name is longer than a Ledger column is wide
LONG_NAME = ("pkg/alpha_subsystem_with_a_rather_long_descriptive_name_for_"
             "the_request_handlers_of_the_public_api.py")

# a sample package whose seed pkg/core.py is linked to one file in each of seven
# families: Routes, Pages & Components, Logic, Helpers, Models & Tables, Scripts
# and Tests. Logic also holds the file with the long name. Each neighbour
# includes the seed and calls it once.
WIDE_SAMPLE = {"pkg/__init__.py": "",
               "pkg/core.py": "def compute():\n    return 1\n"}
WIDE_SAMPLE.update({
    path: "from pkg.core import compute\n\ndef %s():\n    return compute()\n" % function
    for path, function in (("pkg/routes.py", "route_home"), ("pages/home.py", "page_home"),
                           ("pkg/logic.py", "logic_step"), ("utils/fmt.py", "format_value"),
                           ("models/user.py", "user_model"), ("scripts/job.py", "job_run"),
                           ("tests/test_core.py", "test_compute"), (LONG_NAME, "handle_request"))})


@pytest.fixture(scope="module")
def _wide_page_file(tmp_path_factory):
    """Scan the seven-family sample once and write the standalone page built from its run.

    @param tmp_path_factory: pytest's folder maker for module-wide fixtures
    @return: the written page (Path)
    """
    folder = tmp_path_factory.mktemp("ledger-wide-page")
    repo = folder / "repo"
    for rel, text in WIDE_SAMPLE.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8", newline="\n")
    run = folder / "run"
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(inventory, "_git_files", lambda repo: None)
        advance(repo, ScanConfig(), run)
    page = folder / "ledger-wide.html"
    page.write_text(standalone.standalone_page(str(run), title="ledger"),
                    encoding="utf-8", newline="\n")
    return page


@pytest.fixture
def wide(_browser, _wide_page_file):
    """A fresh 1280 px page showing the seven-family seed's Ledger, chosen by its mode button; the test fails if the page raised."""
    context = _browser.new_context(viewport={"width": 1280, "height": 900})
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(_wide_page_file.resolve().as_uri(), wait_until="load")
    page.wait_for_function("() => !!window.CP_NEXT")
    page.evaluate("id => { CP_NEXT.switchView('graph'); CP_NEXT.sg.seedByQuery(id); }", SEED)
    page.click('#pane-graph .sg-mode[data-m="ledger"]')
    page.wait_for_selector("#pane-graph .sg-l-col")
    yield page
    context.close()
    assert not errors, "the page raised: %r" % (errors,)


def test_the_ledger_draws_the_seven_families_of_the_wide_sample(wide):
    """THE CONTROL: the sample reaches seven columns and the long name, so the layout pins below measure them."""
    assert wide.locator("#pane-graph .sg-l-col").count() == 7
    names = wide.locator("#pane-graph .sg-l-row [data-lib]").all_inner_texts()
    assert LONG_NAME.split("/")[-1] in [name.replace("\n", "") for name in names], names


def test_a_ledger_column_is_never_wider_than_its_stated_maximum(wide):
    """A long file name wraps inside its own cell, so its column keeps the stylesheet's maximum width.

    Logic: the long name is wider than the maximum on one line, so it must
    break into more than one line; every column's drawn width is then at most
    its computed max-width, and every Library door ends inside its cell.
    """
    columns = wide.evaluate("""() => [...document.querySelectorAll('#pane-graph .sg-l-col')].map(col => ({
        width: col.getBoundingClientRect().width,
        maximum: parseFloat(getComputedStyle(col).maxWidth)}))""")
    for column in columns:
        assert column["width"] <= column["maximum"] + 0.5, columns
    doors = wide.evaluate("""() => [...document.querySelectorAll('#pane-graph .sg-l-row [data-lib]')].map(door => ({
        name: door.textContent, lines: door.getClientRects().length,
        right: door.getBoundingClientRect().right,
        cell: door.closest('td').getBoundingClientRect().right}))""")
    long_door = [door for door in doors if door["name"] == LONG_NAME.split("/")[-1]]
    assert long_door and long_door[0]["lines"] > 1, long_door
    for door in doors:
        assert door["right"] <= door["cell"] + 0.5, door


def test_every_reseed_door_of_the_ledger_stays_on_one_line(wide):
    """"re-seed →" is one control, so it is drawn on one line, beside short names and beside the long one."""
    lines = wide.evaluate("""() => [...document.querySelectorAll('#pane-graph .sg-l-row [data-seed]')]
        .map(door => door.getClientRects().length)""")
    assert len(lines) == 8, lines
    assert lines == [1] * len(lines), lines


def test_the_ledger_never_makes_the_page_wider_than_the_window(wide):
    """Seven family columns scroll inside their own strip; the page, the mode strip and the Filter's buttons stay in the window.

    Logic: seven columns of at least their minimum width are wider than the
    Graph pane at 1280 px, so the strip must overflow (the control); the
    document is still no wider than the window, the mode strip's last button
    ends inside it, the open Filter's Apply button ends inside it, and once the
    strip is scrolled to its end the last column's right edge is inside the pane.
    """
    window = wide.evaluate("() => document.documentElement.clientWidth")
    strip = wide.evaluate("""() => { const s = document.querySelector('#pane-graph .sg-l-cols');
        return {scroll: s.scrollWidth, client: s.clientWidth}; }""")
    assert strip["scroll"] > strip["client"], "the seven columns fit, so this pin proved nothing: %r" % strip
    assert wide.evaluate("() => document.documentElement.scrollWidth") <= window
    last_mode = wide.evaluate("""() => [...document.querySelectorAll('#pane-graph .sg-modes > .sg-mode')]
        .pop().getBoundingClientRect().right""")
    assert last_mode <= window, (last_mode, window)
    wide.locator("#sh-filter").click()
    apply_right = wide.evaluate("""() => [...document.querySelectorAll('.fp-panel.fp-open .fp-foot .sh-btn')]
        .map(button => button.getBoundingClientRect().right)""")
    assert apply_right and max(apply_right) <= window, (apply_right, window)
    edges = wide.evaluate("""() => { const s = document.querySelector('#pane-graph .sg-l-cols');
        s.scrollLeft = s.scrollWidth;
        const cols = s.querySelectorAll('.sg-l-col');
        return {column: cols[cols.length - 1].getBoundingClientRect().right,
                pane: document.getElementById('pane-graph').getBoundingClientRect().right,
                strip: s.getBoundingClientRect().right}; }""")
    assert edges["column"] <= edges["pane"] + 0.5, edges
    assert edges["column"] <= edges["strip"] + 0.5, edges


def _dense_sample():
    """A sample whose seed core/hub.py has 46 neighbours in seven families, so one column runs far taller than a window.

    The seed calls eight files of its own folder, the k-th at k + 1 sites;
    thirty-eight more files in seven folders call the seed at 0 to 4 sites.
    @return: each sample file's repo-relative path and its text (dict)
    """
    files = {"core/__init__.py": "",
             "core/hub.py": ("".join("from core.reach_%02d import reach_fn_%02d\n" % (k, k) for k in range(8))
                             + "\n\ndef hub_entry():\n"
                             + "".join(("    reach_fn_%02d()\n" % k) * (k + 1) for k in range(8))
                             + "    return 0\n")}
    for k in range(8):
        files["core/reach_%02d.py" % k] = "def reach_fn_%02d():\n    return %d\n" % (k, k)
    number = 0
    for folder in ("routes", "tests", "scripts", "utils", "models", "views", "core"):
        for k in range(6 if folder != "core" else 2):
            name = ("tests/test_caller_%02d.py" % k if folder == "tests"
                    else "%s/caller_%s_%02d.py" % (folder, folder, k))
            files[name] = ("from core.hub import hub_entry\n\n\ndef caller():\n"
                           + "    hub_entry()\n" * (number % 5) + "    return 0\n")
            number += 1
    return files


@pytest.fixture(scope="module")
def _dense_page_file(tmp_path_factory):
    """Scan the dense sample once and write the standalone page built from its run.

    @param tmp_path_factory: pytest's folder maker for module-wide fixtures
    @return: the written page (Path)
    """
    folder = tmp_path_factory.mktemp("ledger-dense-page")
    repo = folder / "repo"
    for rel, text in _dense_sample().items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8", newline="\n")
    run = folder / "run"
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(inventory, "_git_files", lambda repo: None)
        advance(repo, ScanConfig(), run)
    page = folder / "ledger-dense.html"
    page.write_text(standalone.standalone_page(str(run), title="ledger"),
                    encoding="utf-8", newline="\n")
    return page


def test_the_ledger_strip_ends_inside_the_window_so_its_sideways_scrollbar_is_in_reach(_browser, _dense_page_file):
    """With many rows the column strip takes no more height than the Graph pane shows, and a long column scrolls inside it.

    Logic: at 1280 by 900 the dense seed's tallest column, set at the strip's
    top, runs past the bottom of the pane's visible scroll area, and its seven
    columns are wider than the pane (the controls, so the pin measures a strip
    that overflows both ways). The strip's bottom edge, where its sideways
    scrollbar is drawn, must lie inside the window and inside the pane's
    visible scroll area, which ends above the window's bottom and clips what
    runs past it, so a reader with no wheel can reach the columns to the right;
    the long column then scrolls inside the strip, and the foot line below the
    strip stays in the window too.
    """
    context = _browser.new_context(viewport={"width": 1280, "height": 900})
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(_dense_page_file.resolve().as_uri(), wait_until="load")
    page.wait_for_function("() => !!window.CP_NEXT")
    page.evaluate("id => { CP_NEXT.switchView('graph'); CP_NEXT.sg.seedByQuery(id); }", "core/hub.py")
    page.click('#pane-graph .sg-mode[data-m="ledger"]')
    page.wait_for_selector("#pane-graph .sg-l-col")
    measured = page.evaluate("""() => {
        const strip = document.querySelector('#pane-graph .sg-l-cols');
        const columns = [...strip.querySelectorAll('.sg-l-col')];
        return {window: innerHeight,
                rows: strip.querySelectorAll('.sg-l-row').length,
                tallest: Math.max(...columns.map(column => column.getBoundingClientRect().height)),
                wide: strip.scrollWidth, shown: strip.clientWidth,
                tall: strip.scrollHeight, high: strip.clientHeight,
                top: strip.getBoundingClientRect().top,
                bottom: strip.getBoundingClientRect().bottom,
                view: document.querySelector('#pane-graph .sg-scroll').getBoundingClientRect().bottom,
                foot: document.querySelector('#pane-graph .sg-l-wrap .sg-tfoot').getBoundingClientRect().bottom};
    }""")
    context.close()
    assert not errors, "the page raised: %r" % (errors,)
    assert measured["rows"] == 46, measured
    assert measured["top"] + measured["tallest"] > measured["view"], \
        "no column outgrows the pane's visible height, so this pin proved nothing: %r" % measured
    assert measured["wide"] > measured["shown"], "the columns fit sideways, so this pin proved nothing: %r" % measured
    assert measured["bottom"] <= measured["window"], measured
    assert measured["bottom"] <= measured["view"] + 0.5, measured
    assert measured["tall"] > measured["high"], "the long column does not scroll inside the strip: %r" % measured
    assert measured["foot"] <= measured["window"], measured
