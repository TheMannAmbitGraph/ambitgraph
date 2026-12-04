"""Counts the map page's first screen prints with a noun: the left rail's notes and the whole map's Filter line.

Each pin scans a small sample through the real pipeline, writes the standalone
page from that run and reads the page in a headless browser, so the words are
the ones a reader gets: the rail the page's own wiring builds, and the Filter
panel the whole map counts for. A count of one takes the singular noun and
verb; every other count keeps the plural the page has always printed, which
each pin holds byte for byte at two.

The samples: ONE is a repo of one file; PAIR is two files, one importing the
other, so each carries one link; STAR is a hub importing two leaves, so the
hub carries two links.
"""
import pytest

import ambitgraph.inventory as inventory
from ambitgraph.config import ScanConfig
from ambitgraph.omniscient_next import build_data, standalone
from ambitgraph.pipeline import advance

pytest.importorskip("playwright.sync_api",
                    reason="playwright is optional (see ambit doctor) -- "
                           "the browser pins skip without it")
from playwright.sync_api import sync_playwright  # noqa: E402

SAMPLES = {
    "one": {"solo.py": "VALUE = 1\n"},
    "pair": {"first.py": "import second\n", "second.py": "VALUE = 1\n"},
    "star": {"hub.py": "import leaf_one\nimport leaf_two\n",
             "leaf_one.py": "VALUE = 1\n", "leaf_two.py": "VALUE = 2\n"},
}


@pytest.fixture(scope="module")
def pages(tmp_path_factory):
    """Scan each sample once and write the standalone page built from its run.

    The scan walks the folder rather than asking git, so it never depends on
    the host's git state.
    @param tmp_path_factory: pytest's folder maker for module-wide fixtures
    @return: each sample's name mapped to {"page": the page (Path), "data": its payload (dict)}
    """
    built = {}
    for name, files in SAMPLES.items():
        folder = tmp_path_factory.mktemp("count-words-" + name)
        repo = folder / "repo"
        for rel, text in files.items():
            (repo / rel).parent.mkdir(parents=True, exist_ok=True)
            (repo / rel).write_text(text, encoding="utf-8", newline="\n")
        run = folder / "run"
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(inventory, "_git_files", lambda repo: None)
            advance(repo, ScanConfig(), run)
        page = folder / (name + ".html")
        page.write_text(standalone.standalone_page(str(run), title=name),
                        encoding="utf-8", newline="\n")
        built[name] = {"page": page, "data": build_data(str(run))}
    return built


@pytest.fixture(scope="module")
def _browser():
    """One headless Chromium for the whole file."""
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        yield browser
        browser.close()


@pytest.fixture
def open_page(_browser, pages):
    """Opens one sample's page, booted; every page opened fails the test if it raised.

    @return: a function taking a sample's name and answering its open page (function)
    """
    contexts, errors = [], []

    def _open(name):
        context = _browser.new_context(viewport={"width": 1280, "height": 900})
        contexts.append(context)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(pages[name]["page"].resolve().as_uri(), wait_until="load")
        page.wait_for_function("() => !!window.CP_NEXT")
        return page

    yield _open
    for context in contexts:
        context.close()
    assert not errors, "a page raised: %r" % (errors,)


# the rail's notes, read off the page: the Whole map item's own note, and each
# file listed under Graph by its label with its note
_RAIL = """() => {
  const wraps = [...document.querySelectorAll('.sr-wrap')];
  const named = label => wraps.find(wrap =>
    wrap.querySelector('.sr-item .sr-label').textContent === label);
  const whole = named('Whole map').querySelector('.sr-item .sr-note');
  return {whole: whole ? whole.textContent : null,
          graph: [...named('Graph').querySelectorAll('.sr-kid')].map(kid => [
            kid.querySelector('.sr-klabel').textContent,
            (kid.querySelector('.sr-note') || {}).textContent])};
}"""


def test_the_rail_counts_one_file_and_one_link_in_the_singular(pages, open_page):
    """A one-file repo's rail reads "1 file" beside Whole map, and a file with one link reads "1 link" under Graph.

    Logic: the Whole map note counts every file; each file under Graph is
    noted with its count of links. PAIR's two files and STAR's hub, with two
    links, are the controls: their notes read "2 files" and "2 links", as the
    rail always has.
    """
    assert len(pages["one"]["data"]["nodes"]) == 1  # premise
    assert [node["d"] for node in pages["pair"]["data"]["nodes"]] == [1, 1]  # premise
    hub = next(node for node in pages["star"]["data"]["nodes"] if node["id"] == "hub.py")
    assert hub["d"] == 2  # premise
    one = open_page("one").evaluate(_RAIL)
    pair = open_page("pair").evaluate(_RAIL)
    star = open_page("star").evaluate(_RAIL)
    assert pair["whole"] == "2 files", pair
    assert ["hub.py", "2 links"] in star["graph"], star
    assert one["whole"] == "1 file", one
    assert sorted(pair["graph"]) == [["first.py", "1 link"], ["second.py", "1 link"]], pair
    assert ["leaf_one.py", "1 link"] in star["graph"], star


def test_the_whole_map_filter_says_one_file_matches_in_the_singular(pages, open_page):
    """On a one-file repo the whole map's open Filter reads "1 of 1 file matches".

    Logic: the panel counts the files the whole map's filter lets through
    against every file. PAIR, the control, reads exactly "2 of 2 files match",
    as the panel always has.
    """
    lines = {}
    for name in ("one", "pair"):
        page = open_page(name)
        page.locator("#sh-filter").click()
        lines[name] = page.locator(".fp-panel.fp-open .fp-count").inner_text()
    assert lines["pair"] == "2 of 2 files match", lines
    assert lines["one"] == "1 of 1 file matches", lines
