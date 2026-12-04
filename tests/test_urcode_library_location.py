"""Where a file IS, on the Library's own page for it.

The heading names the file; the whole location belongs under it, drawn as a
link a reader can click to open the folder. These pins drive the shipped
library.js in node over a real scan of this file's own fixture repository,
and they read what the page actually wrote.

Three things are pinned here, and each is a PAIR rather than a single
green: a presence beside the absence that proves the presence meant
something.

  * the location line exists when the run recorded a root, and does NOT
    exist at all when it did not -- a page that drew half a path would be
    worse than one that drew none;
  * the line is drawn AS A LINK at rest, not as dim text that only becomes
    a link under a cursor nobody has moved there yet;
  * a document beside the file is NAMED and does not repeat the folder the
    heading already carries. The producer returns documents from the unit's
    OWN folder only, so that repetition is not an edge case: it is every
    chip, every time, the same absolute path drawn once more for each
    document the folder holds.

This file builds its own small fixture rather than borrowing the floor
harness's: adding a document to that one would move the symbol and file
counts its own pins assert. It borrows only pure helpers from it.
"""
import io
import json
import re
import shutil

import pytest

import jsexec
from ambitgraph import omniscient_next
from ambitgraph.config import ScanConfig
from ambitgraph.pipeline import advance

# the node-driven page harness, borrowed rather than copied: one reader of
# library.js for every suite that reads the rendered page
from test_next_library_functions import _node, _render, _strip_tags
# one reader slices a render method out of the pane's source; imported
# rather than written again so both suites cut a method the same way
from test_urcode_graph_mode_coverage import _method_body


UNIT = "pkg/thing.py"
DOC = "pkg/READFIRST.md"


@pytest.fixture(scope="module")
def located_out(tmp_path_factory):
    """Scans a repository holding one python file and one document beside
    it, through the real pipeline, and returns the run directory."""
    root = tmp_path_factory.mktemp("located")
    repo = root / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "thing.py").write_text(
        'def carry(rows):\n'
        '    """Carry the rows."""\n'
        '    return list(rows)\n', encoding="utf-8")
    # a document in the unit's OWN folder, which is the only place the
    # producer looks -- so this is the shape every chip has
    (repo / "pkg" / "READFIRST.md").write_text(
        "# Read first\n\nWhat this package is for.\n", encoding="utf-8")
    out = root / "out"
    advance(repo, ScanConfig(), out)
    return out


@pytest.fixture(scope="module")
def located(located_out):
    """The real page payload over that scan."""
    return omniscient_next.build_data(str(located_out))


def _file_page(payload_data):
    """The rendered file page for the fixture's one python unit."""
    return _render(payload_data, [("openFile", UNIT)])


def _without_root(payload_data):
    """The same payload with the run's root removed, and nothing else."""
    # a copy, so the module-scoped payload is not mutated for other pins
    stripped = json.loads(json.dumps(payload_data))
    stripped.pop("root", None)
    return stripped


# ===========================================================================
# the premise: this fixture really does carry a root and a document
# ===========================================================================

def test_a_run_that_recorded_no_scan_still_builds_a_page(located_out, tmp_path):
    """A run directory with no scan.json BUILDS, carrying no root.

    The payload reads the scan record for the repository's location, and
    that read is allowed to fail -- a run directory need not carry one.
    What must not happen is the builder raising: a reader with an older or
    partial run gets a page without a location line, never a crash.

    ⚠ THIS IS THE LAYER THE ABSENCE CONTROL BELOW DOES NOT REACH. That one
    removes `root` from the PAYLOAD and asks what the page draws; this one
    removes scan.json from the RUN DIRECTORY and asks whether the payload
    can be built at all. The first passed throughout while this one's
    subject raised UnboundLocalError -- a control one layer above the
    defect proves nothing about it.
    """
    stripped = tmp_path / "run_without_scan"
    shutil.copytree(str(located_out), str(stripped))
    scan = stripped / "scan.json"
    assert scan.exists(), "premise: the copied run must have carried one"
    scan.unlink()

    built = omniscient_next.build_data(str(stripped))
    assert built["nodes"], "the page was built but carries no files"
    assert not built.get("root"), (
        "a run with no scan record must carry no root: a location the run "
        "never stated would be invented")


def test_the_fixture_records_a_document_beside_the_file(located):
    """The chip pins would pass over nothing if the scan found no document.

    Kept apart from the root premise below: asserted together, whichever
    failed first would hide the other, and a missing document hidden behind
    a missing root is a chip pin proving nothing while looking red for an
    unrelated reason.
    """
    node = _node(located, UNIT)
    docs = (node.get("ex") or {}).get("docs") or []
    assert DOC in docs, (
        f"the scan found no document beside the file (docs={docs}), so the "
        f"chip pins below would have nothing to run on")


def test_the_fixture_records_the_scan_root(located):
    """The location pins would prove nothing about drawing a path if the
    run recorded no root to draw."""
    assert located.get("root"), "the payload carries no root"


# ===========================================================================
# the location line, as a pair
# ===========================================================================

def test_the_file_page_carries_the_whole_location_under_its_heading(located):
    """The line under the heading is the file's own folder joined to the
    run's root -- the path on disk, drawn whole, not a fragment of it.

    The path is the deliverable here. The page cannot OPEN a local folder
    where it serves -- a browser refuses a file: navigation from an http
    origin -- so the path is drawn for a reader to take, and the click
    copies it. Nothing on this line promises to open anything.
    """
    page = _file_page(located)
    where = re.search(r'<div class="lb-where">(.*?)</div>\s*<div', page, re.S)
    assert where, "the file page drew no location line at all"
    root = located["root"].replace("\\", "/").rstrip("/")
    expected = root + "/pkg"
    block = where.group(1)
    assert expected in _strip_tags(block), (
        f"the location line does not draw the whole path {expected!r}")
    copy = re.search(r'data-lb="copy\|([^"]+)"', block)
    assert copy, "the path is drawn but a reader cannot take it"
    assert copy.group(1) == expected, (
        f"the copy affordance carries {copy.group(1)!r}, not the path shown")


def test_a_path_carrying_the_action_separator_is_copied_whole(located):
    """A folder whose name contains the page's own action separator is
    still handed over whole.

    Every other action's argument is an index or a short key, so the
    dispatcher could split on every separator and never notice. The copy
    action carries a filesystem PATH, and a path may legally contain that
    character on a POSIX machine -- so a plain split would hand a reader a
    TRUNCATED path while looking exactly like success. A wrong answer that
    presents as a right one is worse than a refusal.
    """
    awkward = json.loads(json.dumps(located))
    awkward["root"] = "/srv/a|b"
    rendered = _render(awkward, [("openFile", UNIT)])
    copy = re.search(r'data-lb="copy\|([^"]+)"', rendered)
    assert copy, "premise: the page drew no copy affordance to read"
    assert copy.group(1) == "/srv/a|b/pkg", (
        f"the affordance carries {copy.group(1)!r}, not the whole path")
    # and the dispatcher must hand that whole path on, not its first piece
    handed = _render(awkward, [("openFile", UNIT),
                               ("click", "copy|/srv/a|b/pkg")])
    assert "lb-where" in handed, (
        "clicking a path carrying the separator broke the page")
    """Nothing on the location line says open, because nothing opens.

    Measured, on a served origin: a file: navigation from http is refused
    outright ("Not allowed to load local resource") and the page does not
    move. A control that says "open" there is a promise the product cannot
    keep wherever it actually serves, which is the only place most readers
    will meet it.
    """
    page = _file_page(located)
    where = re.search(r'<div class="lb-where">(.*?)</div>\s*<div', page, re.S)
    assert where, "premise: the page drew no location line"
    block = where.group(1)
    assert "open" not in block.lower(), (
        f"the location line still promises to open something: {block[:200]!r}")
    assert "file:///" not in block, (
        "the location line still carries a file: link, which a served page "
        "cannot follow")


def test_a_run_with_no_root_draws_no_location_line_at_all(located):
    """The control. Without a root the page draws NOTHING there -- not an
    empty line, not a repo-relative fragment. This is what makes the pin
    above a measurement: remove the root and the element disappears."""
    page = _file_page(_without_root(located))
    assert "lb-where" not in page, (
        "with no root recorded the page still drew a location element, so "
        "it is drawing something it cannot know")


# ===========================================================================
# a link is drawn as a link
# ===========================================================================

def test_the_location_path_looks_clickable_before_anyone_hovers_it():
    """The path a reader can act on LOOKS actionable at rest.

    It is not an anchor -- a served page cannot follow a file: link, so the
    affordance copies instead -- but it must still look like one: styled as
    dim text with its affordance held
    back until hover, it is invisible to a reader who has not guessed it is
    there, and to every reader on a touch screen, who never hovers.
    """
    css = omniscient_next.css_text()
    rest = re.search(r"\.lb-where \.lb-copy\{([^}]*)\}", css)
    assert rest, ".lb-where has no rule for its copy affordance at rest"
    body = rest.group(1)
    assert "text-decoration:none" not in body.replace(" ", ""), (
        f"the path removes its underline at rest: {body}")
    assert "underline" in body, f"the path carries no underline at rest: {body}"
    assert "var(--dim)" not in body, (
        f"the path is painted in the dim token, the page's colour for text "
        f"nobody can act on: {body}")
    assert "cursor:pointer" in body.replace(" ", ""), (
        f"the path does not say it can be clicked: {body}")


# ===========================================================================
# the folder is drawn once on the page
# ===========================================================================

def test_a_document_beside_the_file_is_named_without_its_folder(located):
    """The chip carries the document's NAME. Its folder is the file's own
    folder -- the producer looks nowhere else -- and the heading above has
    already drawn it, so a chip repeating it would draw the same absolute
    path once more for every document the folder holds."""
    page = _file_page(located)
    chips = re.search(r'<div class="lb-chips">(.*?)</div>', page, re.S)
    assert chips, "the page drew no document chips"
    text = _strip_tags(chips.group(1))
    assert "READFIRST.md" in text, f"the document is not named: {text!r}"
    root = located["root"].replace("\\", "/").rstrip("/")
    assert root not in chips.group(1).replace("\\", "/"), (
        "a document chip repeats the absolute folder the heading already "
        "carries")


# ===========================================================================
# the shared path helper, and the Graph's own door to the folder
# ===========================================================================

def _shipped(name):
    """One shipped module of the screen, as text."""
    return omniscient_next._read(name)


def test_the_path_helper_is_defined_once_in_the_module_both_panes_share():
    """One definition of the folder arithmetic, in a module of its own.

    The Library's location line and the Graph's seed card draw the same
    path from the same two facts. Two copies of that arithmetic is how one
    pane comes to disagree with the other about where a file is -- the same
    reason the pane's fit helper is pinned to a single definition.
    """
    definitions = {}
    for name in ("paths.js", "library.js", "graph.js", "wholemap.js"):
        try:
            text = _shipped(name)
        except IOError:
            definitions[name] = 0
            continue
        definitions[name] = len(re.findall(r"\nfunction fileFolder\s*\(", text))
    assert definitions.get("paths.js") == 1, (
        f"fileFolder is not defined exactly once in paths.js: {definitions}")
    assert sum(definitions.values()) == 1, (
        f"fileFolder is defined in more than one module: {definitions}")


def test_both_panes_call_the_shared_path_helper():
    """Neither pane rebuilds the path itself: each asks the one helper.

    The misses are COLLECTED and reported together rather than asserted
    inside the loop: asserted per pane, the first miss hides the second and
    a reader learns of one problem per run.
    """
    missing = [name for name in ("library.js", "graph.js")
               if "fileFolder(" not in _shipped(name)]
    assert not missing, (
        f"{missing} never call the shared path helper, so each is building "
        f"a path of its own")


def test_the_shared_helper_ships_with_the_page():
    """A module the page does not load is a helper that does not exist at
    run time, however well it is written."""
    assert "paths.js" in omniscient_next._MODULES, (
        "paths.js is not in the page's module list")
    assert "function fileFolder" in omniscient_next.modules_js(), (
        "the assembled page script carries no fileFolder definition")


def test_the_graph_asks_the_shared_helper_for_the_seeds_folder():
    """The Graph's own door to the folder is built from the shared helper.

    Only the existence of the call is read here. What the pane actually
    DREW -- an anchor a browser can follow, carrying the folder glyph,
    colliding with nothing -- is measured in the rendered suite, because
    only a layout engine can answer that.
    """
    graph = _shipped("graph.js")
    assert "fileFolder(" in graph, "the Graph builds no folder path at all"
    assert "SEED_FOLDER" in graph, (
        "the Graph defines no folder glyph for the seed, so the file the "
        "view is about cannot be opened where it lives")


def test_the_seed_folder_mark_says_what_it_does():
    """The folder mark carries its own words, and they say copy.

    On the fan card the mark stands alone at the end of a row with no label
    beside it, so a reader meets a glyph and nothing else. An SVG <title>
    is what a browser shows on hover and what a screen reader announces.
    It must say COPY: a served page cannot open a local folder, so a mark
    saying "open" would promise what the product cannot do where it serves.
    """
    graph = _shipped("graph.js")
    mark = re.search(r"function seedFolderMark\(.*?\n}", graph, re.S)
    assert mark, "the folder mark helper is gone"
    body = mark.group(0)
    assert "<title>" in body, (
        "the folder mark draws a glyph with no words of its own: a reader "
        "meets a mark and cannot learn what it does")
    assert "copy" in body.lower(), "the mark's words do not say copy"
    assert "open the folder" not in body.lower(), (
        "the mark still promises to open a folder")


# ⛔ THERE IS DELIBERATELY NO SOURCE-LEVEL PIN THAT THE LEGEND NAMES THE
# FOLDER MARK. Such a pin reads the legend sentence out of the module and
# goes green while the drawn page says nothing at all, because every label
# on that pane is FITTED and the clause it looks for can be ellipsized
# away: the claim passes without ever being on screen.
#
# A fitted label's CONTENT cannot be pinned from source: fitting is what
# decides whether the content survives. So the question "does the legend
# name the mark" is asked of the RENDER, in
# tests/test_urcode_graph_containment.py, with a premise assert that a
# legend was drawn at all. A source twin here would carry the same false
# green -- a pin that can pass while the page is silent is
# worse than no pin, because it is read as coverage.


def test_the_whole_location_appears_once_on_a_file_page(located):
    """One page, one statement of where this folder is.

    Counted over the rendered page rather than asserted of one element, so
    a second copy added anywhere else fails here too.
    """
    page = _file_page(located)
    root = located["root"].replace("\\", "/").rstrip("/")
    shown = page.replace("\\", "/").count(root + "/pkg")
    assert shown == 2, (
        f"the folder path appears {shown} time(s) in the page markup; the "
        f"two are the location line's own visible text and the copy "
        f"affordance carrying the same path, and any further copy is the "
        f"duplication this pin exists to catch")


# ===========================================================================
# the two arms of the location: what a served page carries, and what a
# shareable file must not
# ===========================================================================

def test_a_page_written_as_a_shareable_file_carries_no_location_at_all(located_out):
    """A file a person can send names no place on the machine that made it.

    A location is a path into one machine's disk. On a served page it is the
    whole point of the feature -- a reader has that disk and can take the
    path. In a file that travels, the same string is two faults at once: it
    names its maker's machine, and it offers a control that cannot work,
    because it hands its reader a path to a disk they do not have.

    So the export omits the root rather than shortening it. Omission is
    right on its own merits and not a privacy concession: a copy-the-path
    control in a shareable file is a broken feature, not merely a leaky one.

    The page needs no new state for this. A run that recorded no location
    already builds and already draws no location element, pinned above, so
    the export reaches for a shape the product has rather than inventing
    one.
    """
    exported = omniscient_next.build_data(str(located_out), as_export=True)
    assert not exported.get("root"), (
        "a shareable file carries the absolute path of the repository it was "
        "made from")
    # the drawn page, not only the payload: the reader meets markup
    page = _file_page(exported)
    assert "lb-where" not in page, (
        "the export drew a location element with no location to put in it")
    assert "lb-copy" not in page, (
        "the export drew a copy-the-path control that cannot work on any "
        "machine but the one that made the file")


def test_a_served_page_still_carries_the_whole_location(located):
    """The other arm, and it is why the two are pinned apart.

    Both facts are one edit away from each other: a change that silences the
    export by dropping the root everywhere would satisfy the pin above and
    take the feature away from the page it was asked for. Pinning only the
    absence lets that pass. This asserts the presence, on the same fixture,
    so the pair can only be satisfied by a page that tells both truths.
    """
    assert located.get("root"), "the served payload carries no location"
    page = _file_page(located)
    assert "lb-where" in page, "the served file page draws no location line"
    assert "lb-copy" in page, "the served file page offers no way to take it"
