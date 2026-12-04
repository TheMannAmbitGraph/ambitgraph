"""The standalone page's theme switch, driven in a headless browser.

The switch is two sides, light and dark. The page script reads the theme from the root element's data-theme,
marks the matching side pressed (aria-pressed and the cp-th-on class) when the page loads, and on a click on a side
sets the root's theme, stores the choice under the key the boot script reads, and marks the sides again. A click
on the switch outside both sides changes nothing.
"""
import pytest

from ambitgraph.omniscient_next import standalone

playwright_api = pytest.importorskip("playwright.sync_api", reason="playwright is not installed")

STORE_KEY = "ambit-cp-theme"


@pytest.fixture(scope="module")
def browser():
    """Launch one headless Chromium for the file.

    @return: the browser (playwright Browser)
    """
    with playwright_api.sync_playwright() as driver:
        launched = driver.chromium.launch(headless=True)
        yield launched
        launched.close()


@pytest.fixture
def page(browser, tmp_path):
    """Open the dataless standalone page from a file, with an empty store.

    @param browser: the headless browser (playwright Browser)
    @param tmp_path: a fresh folder for the page file (pathlib.Path)
    @return: the opened page (playwright Page)
    """
    path = tmp_path / "page.html"
    path.write_text(standalone.standalone_page(str(tmp_path / "nowhere"), title="x"), encoding="utf-8")
    context = browser.new_context()
    opened = context.new_page()
    opened.goto(path.as_uri())
    opened.evaluate("() => localStorage.clear()")
    opened.reload()
    yield opened
    context.close()


def state(page):
    """Read the root theme, each side's pressed state and look, and the stored choice.

    @param page: the opened page (playwright Page)
    @return: the theme, {side: (aria-pressed, has cp-th-on)}, the stored text (tuple)
    """
    return page.evaluate("""() => {
        var sides = {};
        document.querySelectorAll('.cp-th-switch .cp-th').forEach(function (side) {
            sides[side.dataset.t] = [side.getAttribute('aria-pressed'), side.classList.contains('cp-th-on')];
        });
        return [document.documentElement.dataset.theme || null, sides,
                localStorage.getItem('%s')];
    }""" % STORE_KEY)


def test_the_page_opens_dark_with_the_dark_side_pressed(page):
    assert state(page) == ["dark", {"light": ["false", False], "dark": ["true", True]}, None]


def test_a_click_on_the_light_side_turns_the_page_light_and_stores_the_choice(page):
    page.click('.cp-th[data-t="light"]')
    assert state(page) == ["light", {"light": ["true", True], "dark": ["false", False]}, '"light"']


def test_a_click_on_the_dark_side_turns_the_page_back_dark(page):
    page.click('.cp-th[data-t="light"]')
    page.click('.cp-th[data-t="dark"]')
    assert state(page) == ["dark", {"light": ["false", False], "dark": ["true", True]}, '"dark"']


def test_a_stored_light_choice_opens_the_page_light_with_the_light_side_pressed(page):
    page.click('.cp-th[data-t="light"]')
    page.reload()
    assert state(page) == ["light", {"light": ["true", True], "dark": ["false", False]}, '"light"']


def test_a_click_on_the_switch_outside_both_sides_changes_nothing(page):
    page.evaluate("() => document.querySelector('.cp-th-switch').click()")
    assert state(page) == ["dark", {"light": ["false", False], "dark": ["true", True]}, None]


def test_a_side_whose_value_is_not_light_turns_the_page_dark(page):
    page.click('.cp-th[data-t="light"]')
    page.evaluate("""() => {
        var side = document.querySelector('.cp-th[data-t="dark"]');
        side.dataset.t = 'sepia';
        side.click();
    }""")
    theme, _sides, stored = state(page)
    assert (theme, stored) == ("dark", '"dark"')
