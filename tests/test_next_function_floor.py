"""The whole map's deepest level: past FILES, a file opens into its functions.

These pins drive the REAL wholemap.js (read fresh off disk, with the modules
it draws through) in a headless browser over a small invented dataset whose
nodes carry the same keys the composed page's payload carries for a file:
`fns` rows with their in-file callers (`inside.by`), `shapes` keyed by
definition line, and the file-level `fn_note` sentence. What the floor drew
is read back through the map's own probe, `_state().floor`, one entry per
file the floor opened: its function nodes with the mark a node carries when
its calls are not drawn on it, the calls drawn between them, the stubs of
the calls that leave the file, and the sentences it shows where there is
nothing to draw.

The scanned pins hold the floor to a payload the real producer made: they
write a small Python package to disk, scan it through the real pipeline,
build the page payload with build_data, and read the floor the map draws over
it, so a floor that only agrees with the invented dataset above fails there.

One pin runs in node over the Inside view's own scanned fixture: the floor
reuses the Inside view's model through one method added to that class, and
the pin holds that the Inside view's markup is unchanged by it.

The drawn-frame pins read what the canvas painted rather than the probe: a
spy records every fill, stroke and text of one frame, and the open panel is
read back from it, its boxes, its lines and its words, so the layout is held
by geometry: everything inside the stage and clear of its furniture, no line
through a box, names and marks on lines of their own, the head's count on
its own, and the head's contrast in both themes.
"""
import collections
import json
import pathlib
import re

import pytest

import ambitgraph.inventory as inventory
import jsexec
from ambitgraph.config import ScanConfig
from ambitgraph.omniscient_next import _DIR, build_data, css_text
from ambitgraph.pipeline import advance
from ambitgraph.symbols import blank_code
# the Inside view's own scanned fixture and node harness, reused for the
# pin that its markup does not change when the floor model is added
from test_next_inside_view import (_inside_script, floor_out,  # noqa: F401
                                   floor_repo, payload)
# the Library's node harness, which runs library.js over a payload and reads
# one function's entry, reused for the pins on its caller sentence
from test_next_library_functions import _fn_entry as _library_fn_entry
from test_next_library_functions import _render as _library_render
from test_next_library_functions import _strip_tags as _strip_library_tags

# the first line of the floor model's own header in insideview.js; the
# method sits last in the class, so it runs from here to the class's close
FLOOR_MODEL_HEAD = "  /* The whole map's floor model for one file"

# every InsideView method the floor runs, from floorModel down through each
# method it calls, and every field those methods read. A change that removes,
# renames or lifts one of them out of the class, or makes the floor reach a
# new one, fails the pin that reads this list, so it is made with the floor
# in view: the floor's grades come from _grade by way of _edges and
# _inboundPairs, and its stubs from _outboundPairs
FLOOR_INSIDEVIEW_METHODS = {
    "floorModel", "_buildModel", "_fnBadge", "_edges", "_baseId", "_heldId",
    "_inboundPairs", "_outboundPairs", "_grade", "_wallEdges",
    "_visiblePortFiles", "_portGroups"}
FLOOR_INSIDEVIEW_FIELDS = {"data", "_callable"}

pytest.importorskip("playwright.sync_api",
                     reason="playwright is optional (see ambit doctor) — "
                            "the browser pins skip without it")
from playwright.sync_api import sync_playwright  # noqa: E402

# the kinds the composed page names callable, enough for these fixtures
CALLABLE_KINDS = ["function", "method"]

# the floor's one sentence for a file it opens onto no function node, true
# both of a file that defines nothing and of a file of data classes alone
NO_FUNCTIONS = "The scan read no functions in this file."

# the sentence for a file whose language the run did not count calls inside
NOT_COUNTED = "The scan does not trace calls between the functions of this file."

# the sentence for a file whose in-file calls were counted, every function of
# which was traced, and between whose functions the scan recorded no call
NO_CALL_RECORDED = "The scan recorded no call between these functions."

# the same measured zero over a file of one function, where there is no
# "between" to speak of
NO_CALL_RECORDED_ONE = "The scan recorded no call to this function from inside this file."

# a scanned file's name as the page paints it inside its own words: inside a
# first-strong isolate, so a direction control in the name cannot reorder
# the words around it
ISOLATE = "\u2068{}\u2069"

# the note under a floor holding a function the scan did not trace calls to
# for its kind; the note names each mark the floor shows, in the words of the
# Inside view's badge for the same row
NOT_TRACED_NOTE = "The scan did not trace the calls to a function marked “not traced”."

# the same note under a floor holding a row held back for its name and a row
# whose name is too short to trace, in the order the boxes show them
AMBIGUOUS_AND_SHORT_NOTE = ("The scan did not trace the calls to a function marked "
                            "“ambiguous” or “too short”.")

# the note for in-file calls the scan recorded that the floor has no one box
# to draw from, counted by where they come from
SINK_UNDRAWN_NOTE = ("No solid line is drawn for 4 calls the scan recorded "
                     "inside this file: 2 from module-level code, 1 from a name this "
                     "file defines more than once and 1 from a caller that has no "
                     "box here.")

# the same note over the scanned kitchen: one call from module-level code,
# and three from the two `serve_dish` methods and the second `mix_batter`
KITCHEN_UNDRAWN_NOTE = ("No solid line is drawn for 4 calls the scan "
                        "recorded inside this file: 1 from module-level code and 3 "
                        "from a name this file defines more than once.")

# the note for calls the scan recorded in a file to a name that file defines
# more than once: no line can be drawn to one of the definitions. One such
# call in the scanned compat.py and twice.py, two in twins.py and in untied.py
ONE_SAME_NAME_NOTE = ("No line is drawn for 1 call the scan recorded in this file "
                         "to a name the file defines more than once, since the scan "
                         "cannot tell which definition it reaches.")
TWO_SAME_NAME_NOTE = ("No line is drawn for 2 calls the scan recorded in this file "
                      "to a name the file defines more than once, since the scan "
                      "cannot tell which definition each one reaches.")

# the map's own word for its deepest level, which the hint beside the stage
# already spends on the far end of the zoom; no sentence of this view says it
INTERNAL_WORD = re.compile(r"\bfloor\b", re.IGNORECASE)

# the note for function bodies whose calls the scan read but could not tie to
# one definition, so no dashed line or stub line can start from them: one on
# the invented oven, two (both `mix_batter` bodies) on the scanned kitchen
OVEN_REFUSED_NOTE = ("The scan could not match 1 function body in this file to "
                     "exactly one definition, so the calls written in it add no "
                     "dashed line and no stub line here.")
KITCHEN_REFUSED_NOTE = ("The scan could not match 2 function bodies in this file "
                        "to exactly one definition, so the calls written in them "
                        "add no dashed line and no stub line here.")

# a file-level note of the kind the payload attaches when the scan does not
# trace calls between functions in that file's language
UNTRACED_NOTE = ("The scan does not trace calls between functions in .rb "
                 "files, so no callers are listed here.")


def _file(file_id, folder, **keys):
    """One file node with the keys the map lays out by, plus the given extras.

    @param file_id: the file's repository path (str)
    @param folder: the folder the map groups it under (str)
    @param keys: payload keys this fixture adds, such as fns or shapes (dict)
    @return: the node (dict)
    """
    node = {"id": file_id, "f": folder, "d": 1, "in": 0, "sy": 0, "ln": 30,
            "syms": [], "lang": "python", "fns": [], "others": []}
    node.update(keys)
    return node


def _sample_data():
    """Eight invented files around one hub.

    Logic: `kitchen/oven.py` defines three callables and one function body
      the scan could not match to a definition; `bake` calls `preheat`,
      which the scan resolved in-file (`inside.by`), calls the method `timer`
      through an attribute, which only its shape names (a name match), and
      calls `stack` in `kitchen/shelf.py` by its bare name, the one call into
      that file; `kitchen/menu.rb` defines one function in a language whose
      calls are not traced, so it carries the file note; `kitchen/notes.txt`
      defines nothing; `kitchen/shelf.py` links the others so the layout
      settles; `kitchen/pantry.py` defines one data class and no function;
      `kitchen/stove.js` has a call lane whose rows carry callers but no
      in-file count, and calls into the shelf twice from no shape the scan
      read; `kitchen/grill.py` is traced in-file, holds a row the scan held
      back for its name, one too short to trace and a second definition of
      `sear`, and reaches `stack` only through an attribute call;
      `kitchen/sink.py` holds in-file calls the floor has no box to draw
      from.
    @return: the map's payload (dict)
    """
    oven = _file(
        "kitchen/oven.py", "kitchen", sy=3, syms=["preheat", "timer", "bake"],
        fns=[
            {"name": "preheat", "kind": "function", "line": 4,
             "inside": {"sites": 1, "by": [["bake", 1]]}},
            {"name": "timer", "kind": "method", "line": 11},
            {"name": "bake", "kind": "function", "line": 18},
        ],
        shapes={"18": {"calls": [
            {"name": "preheat", "line": 19, "kind": "name"},
            {"name": "timer", "line": 20, "kind": "attribute"},
            {"name": "stack", "line": 21, "kind": "name"}]}},
        shapes_refused={"same_name": 0, "disagreement": 1, "orphan": 0,
                        "one_line": 0})
    menu = _file("kitchen/menu.rb", "kitchen", sy=1, syms=["dishes"],
                 lang="ruby", fn_note=UNTRACED_NOTE,
                 fns=[{"name": "dishes", "kind": "function", "line": 2}])
    notes = _file("kitchen/notes.txt", "kitchen", lang="text")
    shelf = _file("kitchen/shelf.py", "kitchen", d=3,
                  fns=[{"name": "stack", "kind": "function", "line": 1}])
    pantry = _file("kitchen/pantry.py", "kitchen", sy=1, syms=["Jar"],
                   fns=[{"name": "Jar", "kind": "class", "line": 1}], shapes={})
    stove = _file("kitchen/stove.js", "kitchen", sy=1, syms=["light"],
                  lang="javascript",
                  fns=[{"name": "light", "kind": "function", "line": 3,
                        "callers": [], "sites": 0}])
    grill = _file(
        "kitchen/grill.py", "kitchen", sy=4, syms=["sear", "go", "tick"],
        fns=[
            {"name": "sear", "kind": "function", "line": 2, "callers": [],
             "sites": 0, "inside": {"sites": 0}, "same_name_lines": [2, 20]},
            {"name": "go", "kind": "function", "line": 9, "untraced": "name"},
            {"name": "tick", "kind": "function", "line": 14,
             "short_name_min": 5},
            {"name": "sear", "kind": "function", "line": 20,
             "same_name_of": 2},
        ],
        shapes={"2": {"calls": [
            {"name": "stack", "line": 3, "kind": "attribute"}]}})
    # rinse's in-file calls come from module-level code, from a name the file
    # defines twice and from a caller the file lists no definition for: the
    # floor has no one box to start any of them from
    sink = _file(
        "kitchen/sink.py", "kitchen", sy=3, syms=["rinse", "scrub"],
        fns=[
            {"name": "rinse", "kind": "function", "line": 1, "callers": [],
             "sites": 0, "inside": {"sites": 4, "by": [
                 ["<module>", 2], ["scrub", 1], ["drain", 1]]}},
            {"name": "scrub", "kind": "function", "line": 5, "callers": [],
             "sites": 0, "inside": {"sites": 0}, "same_name_lines": [5, 9]},
            {"name": "scrub", "kind": "function", "line": 9,
             "same_name_of": 5},
        ],
        shapes={})
    nodes = [oven, menu, notes, shelf, pantry, stove, grill, sink]
    edges = [{"s": 3, "t": k, "k": "inc", "w": 1} for k in (0, 1, 2, 4, 7)]
    edges += [{"s": 0, "t": 3, "k": "call", "w": 1},
              {"s": 5, "t": 3, "k": "call", "w": 2},
              {"s": 6, "t": 3, "k": "call", "w": 1}]
    return {"repo": "sample", "run": "run-test", "engine": "test",
            "nodes": nodes, "edges": edges, "folders": [["kitchen", 8]],
            "kinds": {"callable": CALLABLE_KINDS}}


def _build_page(tmp_path, data):
    """Write a page that boots the served wholemap.js over one payload.

    Logic: the map is concatenated with the modules the composed page serves
      before and after it that a file's drawing reaches (the escaper, the text
      fit, the object card and the Inside view), in the producer's own order,
      and exposes `__focusAt(id, zoom)`, which centres the camera on one file
      at a multiple of the fit scale through the map's own internals.
    @param tmp_path: the test's scratch directory (Path)
    @param data: the map's payload (dict)
    @return: the page's path (Path)
    """
    payload = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    source = jsexec.served_source(
        _DIR, "wholemap.js",
        deps=("escape.js", "graph.js", "objectcard.js", "insideview.js"))
    html = (
        '<!doctype html><html><head><meta charset="utf-8"><style>'
        + css_text() +
        'html,body{margin:0;background:#111}'
        '#app{position:relative;width:1200px;height:800px}'
        '</style></head><body><div id="app"></div>'
        '<script>window.__DATA__ = ' + payload + ';</script>'
        '<script>' + source + '</script>'
        '<script>'
        'window.__wm__ = new WholeMap(document.getElementById("app"), window.__DATA__);'
        'window.__focusAt = function(id, zoom) {'
        '  var wm = window.__wm__, N = wm._internals.N, cam = wm._internals.cam;'
        '  var n = N.find(function(m) { return m.id === id; });'
        '  cam.x = n.x; cam.y = n.y; cam.s = wm._state().fitScale * zoom;'
        '  return wm._state();'
        '};'
        '</script></body></html>')
    page = tmp_path / "function_floor_harness.html"
    page.write_text(html, encoding="utf-8")
    return page


@pytest.fixture(scope="module")
def _browser():
    """One headless Chromium for the whole file."""
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        yield browser
        browser.close()


def _open_page(browser, tmp_path, data):
    """A fresh page over a fresh map of one payload; fails if the page raised.

    @param browser: the shared headless browser (Browser)
    @param tmp_path: the test's scratch directory (Path)
    @param data: the map's payload (dict)
    @return: a generator yielding the open page once (generator of Page)
    """
    errors = []
    page = browser.new_page(viewport={"width": 1200, "height": 800})
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(_build_page(tmp_path, data).resolve().as_uri(), wait_until="load")
    page.wait_for_timeout(300)
    yield page
    page.close()
    assert not errors, f"the page raised: {errors}"


@pytest.fixture
def floor_page(_browser, tmp_path):
    """A fresh page over the invented dataset for each test.

    @param _browser: the shared headless browser (Browser)
    @param tmp_path: the test's scratch directory (Path)
    @return: the open page (Page)
    """
    yield from _open_page(_browser, tmp_path, _sample_data())


# the scanned package: `kitchen.py` defines four functions and two methods.
# `prepare_meal` calls `cook_meal`, the one in-file call a solid line can
# start from; module-level code calls `prepare_meal`; the two classes each
# define a method `serve_dish` that calls `cook_meal`, and `mix_batter` is
# defined twice and its second definition calls `prepare_meal`, so those
# calls come from a name the file defines more than once; the two
# definitions of `mix_batter` share one scope, so the scan refuses both of
# their shapes. `diner.py` calls `prepare_meal` twice from its one function.
# `oven.py` defines a class whose one method is of a kind the lane does not
# trace, and `bakery.py` constructs that class, so the class row carries
# callers while no function row of `oven.py` carries any call count
SCANNED_FILES = {
    "app/oven.py": (
        "class Oven:\n"
        "    def bake_bread(self):\n"
        "        return 1\n"
    ),
    "app/bakery.py": (
        "from app.oven import Oven\n\n\n"
        "def open_shop():\n"
        "    return Oven()\n"
    ),
    "app/kitchen.py": (
        "def cook_meal():\n"
        "    return 1\n\n\n"
        "def prepare_meal():\n"
        "    return cook_meal()\n\n\n"
        "class Alpha:\n"
        "    def serve_dish(self):\n"
        "        return cook_meal()\n\n\n"
        "class Beta:\n"
        "    def serve_dish(self):\n"
        "        return cook_meal()\n\n\n"
        "def mix_batter():\n"
        "    return 1\n\n\n"
        "def mix_batter():\n"
        "    return prepare_meal()\n\n\n"
        "prepare_meal()\n"
    ),
    "app/diner.py": (
        "from app.kitchen import prepare_meal\n\n\n"
        "def order_food():\n"
        "    prepare_meal()\n"
        "    prepare_meal()\n"
    ),
}
KITCHEN, DINER, OVEN = "app/kitchen.py", "app/diner.py", "app/oven.py"

# a second scanned package of files whose calls name a function the file
# defines more than once, or reach a file from another one. Every name is
# defined in one file only, so no row is held back for a name another file
# shares.
# `compat.py` defines `load_text` twice, in a try and in its except, and
# `read_config` calls it: the in-file count records no call, the call is
# written in `read_config`'s body.
# `twins.py`: `make_first` and `make_second` each call their own nested
# `helper_fn`, two functions of one name that the in-file count never looks
# at.
# `twice.py`: `outer` holds a nested `run_task` that comes first by line, a
# module-level `run_task` follows, and `main_entry` calls `run_task()`, which
# resolves at module scope to the second one.
# `untied.py`: a module-level class `TaskRunner` and a function of the same
# name nested in `wrap_runner`; `start_runner` builds the class, so the call
# the in-file count records under that name reaches no function here.
# `counter.py` calls `ring_up` in `till.py`, whose one function is thereby
# called from another file.
REVIEW_SAMPLES = {
    "pkg/compat.py": (
        "try:\n"
        "    import fastjson\n\n"
        "    def load_text(raw):\n"
        "        return fastjson.loads(raw)\n"
        "except ImportError:\n"
        "    def load_text(raw):\n"
        "        return raw\n\n\n"
        "def read_config(raw):\n"
        "    return load_text(raw)\n"
    ),
    "pkg/twins.py": (
        "def make_first():\n"
        "    def helper_fn():\n"
        "        return 1\n"
        "    return helper_fn()\n\n\n"
        "def make_second():\n"
        "    def helper_fn():\n"
        "        return 2\n"
        "    return helper_fn()\n"
    ),
    "pkg/twice.py": (
        "def outer():\n"
        "    def run_task():\n"
        "        return 1\n"
        "    return run_task()\n\n\n"
        "def run_task():\n"
        "    return 2\n\n\n"
        "def main_entry():\n"
        "    return run_task()\n"
    ),
    "pkg/untied.py": (
        "class TaskRunner:\n"
        "    pass\n\n\n"
        "def wrap_runner():\n"
        "    def TaskRunner():\n"
        "        return 1\n"
        "    return TaskRunner()\n\n\n"
        "def start_runner():\n"
        "    return TaskRunner()\n"
    ),
    "shop/counter.py": (
        "from shop.till import ring_up\n\n\n"
        "def serve_customer():\n"
        "    return ring_up()\n\n\n"
        "def greet_customer():\n"
        "    return serve_customer()\n"
    ),
    "shop/till.py": (
        "def ring_up():\n"
        "    return 1\n"
    ),
}
COMPAT, TWINS, TWICE, UNTIED = ("pkg/compat.py", "pkg/twins.py", "pkg/twice.py",
                                "pkg/untied.py")
COUNTER, TILL = "shop/counter.py", "shop/till.py"


def _scan_payload(root, files):
    """The payload build_data makes from a real scan of a package.

    Steps: write the package under `root`, scan it through the real pipeline
      with the host's git listing switched off (the walk fallback, as the
      conftest's no_git does for one test), and build the page payload from
      the run's output.
    @param root: a fresh scratch folder (Path)
    @param files: each file's repository path and text (dict)
    @return: the page payload (dict)
    """
    repo, out = root / "repo", root / "out"
    for relative_path, text in files.items():
        target = repo / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(inventory, "_git_files", lambda repo: None)
        advance(repo, ScanConfig(), out)
    return build_data(str(out))


@pytest.fixture(scope="module")
def scanned_data(tmp_path_factory):
    """The payload build_data makes from a real scan of SCANNED_FILES.

    @param tmp_path_factory: pytest's scratch folder maker (TempPathFactory)
    @return: the page payload (dict)
    """
    return _scan_payload(tmp_path_factory.mktemp("scanned_floor"), SCANNED_FILES)


@pytest.fixture(scope="module")
def review_data(tmp_path_factory):
    """The payload build_data makes from a real scan of REVIEW_SAMPLES.

    @param tmp_path_factory: pytest's scratch folder maker (TempPathFactory)
    @return: the page payload (dict)
    """
    return _scan_payload(tmp_path_factory.mktemp("review_floor"), REVIEW_SAMPLES)


@pytest.fixture
def review_page(_browser, tmp_path, review_data):
    """A fresh page over the payload of REVIEW_SAMPLES for each test.

    @param _browser: the shared headless browser (Browser)
    @param tmp_path: the test's scratch directory (Path)
    @param review_data: the payload of the real scan (dict)
    @return: the open page (Page)
    """
    yield from _open_page(_browser, tmp_path, review_data)


@pytest.fixture
def scanned_page(_browser, tmp_path, scanned_data):
    """A fresh page over the scanned payload for each test.

    @param _browser: the shared headless browser (Browser)
    @param tmp_path: the test's scratch directory (Path)
    @param scanned_data: the payload of the real scan (dict)
    @return: the open page (Page)
    """
    yield from _open_page(_browser, tmp_path, scanned_data)


def _payload_node(data, file_id):
    """One file's node in a payload.

    @param data: the page payload (dict)
    @param file_id: the file's repository path (str)
    @return: the node (dict)
    """
    return next(node for node in data["nodes"] if node["id"] == file_id)


def _callable_rows(data, node):
    """A node's rows whose kind the payload names callable, in payload order.

    @param data: the page payload (dict)
    @param node: one file's node (dict)
    @return: the callable rows (list of dict)
    """
    callable_kinds = set(data["kinds"]["callable"])
    return [row for row in node["fns"] if row["kind"] in callable_kinds]


def _resolved_in_file_calls(data, node):
    """The in-file calls of a node's payload that name one callable caller.

    Logic: each callable row's `inside.by` lists the calling functions by
      name; a call is drawn between two boxes only when its caller's name is
      a callable this file defines exactly once, so `<module>` and a name two
      definitions share are left out here as they are on the floor.
    @param data: the page payload (dict)
    @param node: one file's node (dict)
    @return: (caller name, callee name) pairs, sorted (list of tuple)
    """
    callable_rows = _callable_rows(data, node)
    # how many definitions of any kind answer to each name
    definitions = collections.Counter(row["name"] for row in node["fns"])
    callable_names = {row["name"] for row in callable_rows}
    return sorted((caller, row["name"])
                  for row in callable_rows
                  for caller, _uses in (row.get("inside") or {}).get("by", [])
                  if caller in callable_names and definitions[caller] == 1)


def _state_at(page, file_id, zoom):
    """The map's probe after centring the camera on one file at a zoom.

    @param page: the open page (Page)
    @param file_id: the file to centre on (str)
    @param zoom: the multiple of the fit scale (float)
    @return: the probe's reading (dict)
    """
    return page.evaluate("([id, z]) => window.__focusAt(id, z)", [file_id, zoom])


def _painted_frame(page, file_id, zoom, theme="dark"):
    """Every text the canvas paints in one frame with the camera on one file.

    Steps: install, once per page, a spy on the canvas's fillText that
      records each text and calls through, changing nothing drawn; centre the
      camera on the file; clear the record; switch the theme, which asks the
      map for a frame, and wait two animation frames so that frame has run.
    @param page: the open page (Page)
    @param file_id: the file to centre on (str)
    @param zoom: the multiple of the fit scale (float)
    @param theme: "light" or "dark" (str)
    @return: the painted texts, in paint order (list of str)
    """
    page.evaluate(
        "() => { if (window.__painted) return; window.__painted = [];"
        " const proto = CanvasRenderingContext2D.prototype, paint = proto.fillText;"
        " proto.fillText = function(text, ...rest) {"
        "   window.__painted.push(String(text)); return paint.call(this, text, ...rest); }; }")
    _state_at(page, file_id, zoom)
    page.evaluate("() => { window.__painted.length = 0; }")
    page.evaluate(
        "(t) => new Promise(done => { window.__wm__.setTheme(t);"
        " requestAnimationFrame(() => requestAnimationFrame(done)); })", theme)
    return page.evaluate("() => window.__painted.slice()")


def _floor_entry(state, file_id):
    """The floor's entry for one file, or None when the floor did not open it.

    @param state: the map's probe reading (dict)
    @param file_id: the file asked about (str)
    @return: that file's floor entry (dict or None)
    """
    entries = state.get("floor") or []
    return next((entry for entry in entries if entry["id"] == file_id), None)


def test_past_the_files_zoom_the_level_reads_functions(floor_page):
    """At ten times the fit the level is still FILES; at forty it is FUNCTIONS."""
    assert _state_at(floor_page, "kitchen/oven.py", 10)["level"] == "FILES"
    assert _state_at(floor_page, "kitchen/oven.py", 40)["level"] == "FUNCTIONS"


def test_the_level_turns_to_functions_at_twenty_two_times_the_fit(floor_page):
    """Just below twenty-two times the fit the level is FILES, and at it FUNCTIONS."""
    assert _state_at(floor_page, "kitchen/oven.py", 21.9)["level"] == "FILES"
    assert _state_at(floor_page, "kitchen/oven.py", 22)["level"] == "FUNCTIONS"


def _state_off(page, file_id, zoom, dx, dy):
    """The probe with the camera moved off one file, and how far each file then lies from the centre.

    @param page: the open page (Page)
    @param file_id: the file the camera starts on (str)
    @param zoom: the multiple of the fit scale (float)
    @param dx, dy: how far the file's dot then stands from the stage centre,
      in screen pixels (number)
    @return: {state, reach, distances} -- `reach` 0.42 of the stage's
      shorter side, `distances` each file's id to its dot's distance from
      the centre in screen pixels (dict)
    """
    return page.evaluate(
        "([id, z, dx, dy]) => { const state = window.__focusAt(id, z), wm = window.__wm__;"
        " const cam = wm._internals.cam, stage = document.querySelector('#app canvas')"
        ".getBoundingClientRect();"
        " cam.x -= dx / cam.s; cam.y -= dy / cam.s;"
        " const distances = {}; wm._internals.N.forEach(n => {"
        "   distances[n.id] = Math.hypot((n.x - cam.x) * cam.s, (n.y - cam.y) * cam.s); });"
        " return {state: wm._state(), reach: Math.min(stage.width, stage.height) * 0.42,"
        " distances}; }", [file_id, zoom, dx, dy])


def test_no_file_opens_when_the_nearest_one_lies_beyond_the_reach(floor_page):
    """With the camera moved so the nearest file's dot stands just past 0.42 of the stage's shorter side from the centre, no file opens; just inside it, that file opens."""
    target = "kitchen/oven.py"
    reach = _state_off(floor_page, target, 40, 0, 0)["reach"]
    # a direction in which every other file stays clear of the reach on both sides of it
    for ux, uy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
        far = _state_off(floor_page, target, 40, ux * (reach + 2), uy * (reach + 2))
        if min(d for file_id, d in far["distances"].items() if file_id != target) > reach + 6:
            break
    else:
        pytest.fail("no direction leaves the other files clear of the reach")
    assert abs(far["distances"][target] - (reach + 2)) < 0.5
    assert far["state"]["floor"] == []
    near = _state_off(floor_page, target, 40, ux * (reach - 2), uy * (reach - 2))
    assert [entry["id"] for entry in near["state"]["floor"]] == [target]


def test_no_floor_opens_on_a_file_the_filter_hides(floor_page):
    """A file the filter hides never opens, even with the camera centred on it."""
    assert _floor_entry(_state_at(floor_page, "kitchen/oven.py", 40), "kitchen/oven.py"), (
        "premise: the oven opens while the filter shows it")
    floor_page.evaluate("() => window.__wm__.setFilter({minDeg: 2})")
    assert _floor_entry(_state_at(floor_page, "kitchen/oven.py", 40), "kitchen/oven.py") is None


def _painted_in_turn(painted, first, second):
    """Whether one painted text is followed straight away by another.

    @param painted: the texts of one frame, in paint order (list of str)
    @param first, second: the two texts (str)
    @return: True when `second` is the very next text painted after `first` (bool)
    """
    return any(painted[k] == first and painted[k + 1] == second for k in range(len(painted) - 1))


def test_the_head_is_the_isolated_path_the_separator_and_the_count(floor_page):
    """The painted head of a file of three functions is its isolated path, then "  ·  3 functions" painted on its own, and of a file of one "  ·  1 function"."""
    assert _painted_in_turn(_painted_frame(floor_page, "kitchen/oven.py", 40),
                            ISOLATE.format("kitchen/oven.py"), "  ·  3 functions")
    assert _painted_in_turn(_painted_frame(floor_page, "kitchen/menu.rb", 40),
                            ISOLATE.format("kitchen/menu.rb"), "  ·  1 function")


def test_one_undrawn_in_file_call_is_said_in_the_singular(_browser, tmp_path):
    """A single recorded call from module-level code reads "1 call" in the undrawn-calls note."""
    data = _sample_data()
    _payload_node(data, "kitchen/sink.py")["fns"][0]["inside"] = {"sites": 1, "by": [["<module>", 1]]}
    for page in _open_page(_browser, tmp_path, data):
        entry = _floor_entry(_state_at(page, "kitchen/sink.py", 40), "kitchen/sink.py")
        assert entry is not None, "the floor did not open the centred file"
        assert entry["notes"] == ["No solid line is drawn for 1 call the scan recorded inside "
                                  "this file: 1 from module-level code."]


def test_below_the_function_level_no_file_is_opened(floor_page):
    """At the FILES level the floor reading is present and empty."""
    state = _state_at(floor_page, "kitchen/oven.py", 10)
    assert state.get("floor") == [], f"floor at FILES: {state.get('floor')!r}"


def test_a_file_at_the_floor_shows_one_node_per_function_it_defines(floor_page):
    """The centred file opens into its three callables, named, with their lines."""
    entry = _floor_entry(_state_at(floor_page, "kitchen/oven.py", 40), "kitchen/oven.py")
    assert entry is not None, "the floor did not open the centred file"
    shown = sorted((node["name"], node["line"]) for node in entry["nodes"])
    assert shown == [("bake", 18), ("preheat", 4), ("timer", 11)]


def test_a_resolved_call_is_solid_and_a_name_matched_call_is_dashed(floor_page):
    """bake to preheat is resolved in-file, so solid; bake to timer is only a name match, so dashed."""
    entry = _floor_entry(_state_at(floor_page, "kitchen/oven.py", 40), "kitchen/oven.py")
    assert entry is not None, "the floor did not open the centred file"
    drawn = sorted((edge["from"], edge["to"], edge["dashed"]) for edge in entry["edges"])
    assert drawn == [("bake", "preheat", False), ("bake", "timer", True)]


def test_a_file_whose_calls_are_not_traced_shows_its_own_note(floor_page):
    """The untraced file shows its function, no call lines, and the file's note."""
    entry = _floor_entry(_state_at(floor_page, "kitchen/menu.rb", 40), "kitchen/menu.rb")
    assert entry is not None, "the floor did not open the centred file"
    assert [node["name"] for node in entry["nodes"]] == ["dishes"]
    assert entry["edges"] == []
    assert entry["sentence"] == UNTRACED_NOTE


def test_a_file_with_no_definitions_says_so_instead_of_opening_empty(floor_page):
    """A file that defines nothing shows the floor's no-functions sentence and no node."""
    entry = _floor_entry(_state_at(floor_page, "kitchen/notes.txt", 40), "kitchen/notes.txt")
    assert entry is not None, "the floor did not open the centred file"
    assert entry["nodes"] == []
    assert entry["sentence"] == NO_FUNCTIONS


def test_a_file_of_data_classes_alone_takes_the_same_sentence(floor_page):
    """A file whose only definition is a class opens onto no node and the same one sentence."""
    entry = _floor_entry(_state_at(floor_page, "kitchen/pantry.py", 40), "kitchen/pantry.py")
    assert entry is not None, "the floor did not open the centred file"
    assert entry["nodes"] == []
    assert entry["sentence"] == NO_FUNCTIONS


def test_a_file_whose_in_file_calls_were_not_counted_says_so(floor_page):
    """Rows that carry callers and no `inside` count say the in-file calls were not traced."""
    entry = _floor_entry(_state_at(floor_page, "kitchen/stove.js", 40), "kitchen/stove.js")
    assert entry is not None, "the floor did not open the centred file"
    assert [node["name"] for node in entry["nodes"]] == ["light"]
    assert entry["edges"] == []
    assert entry["sentence"] == NOT_COUNTED


def test_a_function_whose_calls_were_not_traced_is_marked(floor_page):
    """A row held back for its name reads "ambiguous" and one too short to trace "too short", as the Inside view's badge reads them, and the note names both marks."""
    entry = _floor_entry(_state_at(floor_page, "kitchen/grill.py", 40), "kitchen/grill.py")
    assert entry is not None, "the floor did not open the centred file"
    marks = {(node["name"], node["line"]): node.get("mark") for node in entry["nodes"]}
    assert marks[("go", 9)] == "ambiguous"
    assert marks[("tick", 14)] == "too short"
    assert marks[("sear", 2)] is None
    assert entry["sentence"] is None
    assert entry.get("notes") == [AMBIGUOUS_AND_SHORT_NOTE]


def test_a_scanned_method_of_a_kind_not_traced_is_marked_not_traced(scanned_page):
    """Over a real scan, a method whose kind the lane does not trace reads "not traced", the Inside view's word for that row, and the note names that mark."""
    entry = _floor_entry(_state_at(scanned_page, KITCHEN, 40), KITCHEN)
    assert entry is not None, "the floor did not open the centred file"
    marks = {(node["name"], node["line"]): node.get("mark") for node in entry["nodes"]}
    assert marks[("serve_dish", 10)] == "not traced"
    assert marks[("serve_dish", 15)] == "not traced"
    assert NOT_TRACED_NOTE in (entry.get("notes") or [])


def test_a_second_definition_of_a_name_is_marked_with_the_first_ones_line(floor_page):
    """A row of a same-name group that does not speak for the name points at the line its calls are drawn on."""
    entry = _floor_entry(_state_at(floor_page, "kitchen/grill.py", 40), "kitchen/grill.py")
    assert entry is not None, "the floor did not open the centred file"
    marks = {(node["name"], node["line"]): node.get("mark") for node in entry["nodes"]}
    assert marks[("sear", 20)] == "same name as line 2"


def test_a_scanned_file_whose_counted_in_file_calls_are_none_says_so(scanned_page, scanned_data):
    """Over a real scan, a traced Python file of one function whose in-file count is zero shows the measured zero as a sentence about that one function."""
    node = _payload_node(scanned_data, DINER)
    assert [row.get("inside") for row in _callable_rows(scanned_data, node)] == [{"sites": 0}]
    entry = _floor_entry(_state_at(scanned_page, DINER, 40), DINER)
    assert entry is not None, "the floor did not open the centred file"
    assert entry["edges"] == []
    assert entry["sentence"] == NO_CALL_RECORDED_ONE


def test_the_measured_zero_over_several_functions_speaks_of_calls_between_them(_browser, tmp_path):
    """A counted file of three traced functions with no recorded in-file call and no line says the plural measured zero."""
    data = _sample_data()
    sink = _payload_node(data, "kitchen/sink.py")
    sink["fns"][0]["inside"] = {"sites": 0}
    for page in _open_page(_browser, tmp_path, data):
        entry = _floor_entry(_state_at(page, "kitchen/sink.py", 40), "kitchen/sink.py")
        assert entry is not None, "the floor did not open the centred file"
        assert len(entry["nodes"]) == 3 and entry["edges"] == []
        assert entry["sentence"] == NO_CALL_RECORDED


def test_a_scanned_function_other_files_call_is_said_beside_the_measured_zero(review_page, review_data):
    """Over a real scan, a file whose one function another file calls says that call in a counted note naming the calling file, beside the measured zero said of one function."""
    till, counter = _payload_node(review_data, TILL), _payload_node(review_data, COUNTER)
    assert till["fns"][0]["callers"] == [[review_data["nodes"].index(counter), 1]], (
        "premise: counter.py's one call reaches ring_up")
    entry = _floor_entry(_state_at(review_page, TILL, 40), TILL)
    assert entry is not None, "the floor did not open the centred file"
    assert entry["sentence"] == NO_CALL_RECORDED_ONE
    assert entry["notes"] == [
        "The scan recorded 1 call into this function from another file: 1 from "
        + ISOLATE.format(counter["label"]) + "."]


def test_calls_from_other_files_name_the_three_files_making_most_and_count_the_rest(_browser, tmp_path):
    """Calls into one function from five files are said with their total, the three files making most of them by count (a tie in label order), and the other files counted."""
    data = _sample_data()
    shelf = _payload_node(data, "kitchen/shelf.py")
    shelf["fns"][0].update(callers=[[0, 3], [1, 1], [5, 2], [6, 2], [7, 1]], sites=9)
    for page in _open_page(_browser, tmp_path, data):
        entry = _floor_entry(_state_at(page, "kitchen/shelf.py", 40), "kitchen/shelf.py")
        assert entry is not None, "the floor did not open the centred file"
        assert entry["notes"] == [
            "The scan recorded 9 calls into this function from other files: 3 from "
            + ISOLATE.format("kitchen/oven.py") + ", 2 from "
            + ISOLATE.format("kitchen/grill.py") + ", 2 from "
            + ISOLATE.format("kitchen/stove.js") + " and +2 more files."]


def test_the_measured_zero_is_not_said_over_a_function_the_scan_held_back(floor_page):
    """A counted file with no recorded in-file call but a held-back function keeps no zero sentence: the calls to that function were never looked at."""
    entry = _floor_entry(_state_at(floor_page, "kitchen/grill.py", 40), "kitchen/grill.py")
    assert entry is not None, "the floor did not open the centred file"
    assert entry["edges"] == []
    assert any(node["mark"] not in (None, "same name as line 2") for node in entry["nodes"])
    assert entry["sentence"] is None


def test_in_file_calls_with_no_box_to_start_from_are_counted_in_a_note(floor_page):
    """Calls the scan recorded from module-level code, from a twice-defined name and from a caller with no definition draw no line, and one note counts each."""
    entry = _floor_entry(_state_at(floor_page, "kitchen/sink.py", 40), "kitchen/sink.py")
    assert entry is not None, "the floor did not open the centred file"
    assert entry["edges"] == []
    assert entry["sentence"] is None
    assert entry.get("notes") == [SINK_UNDRAWN_NOTE]


def test_a_scanned_files_undrawn_in_file_calls_are_counted_in_a_note(scanned_page, scanned_data):
    """Over a real scan, the note counts every recorded in-file call the floor draws no solid line for."""
    node = _payload_node(scanned_data, KITCHEN)
    recorded = sum(uses for row in _callable_rows(scanned_data, node)
                   for _caller, uses in (row.get("inside") or {}).get("by", []))
    drawn = len(_resolved_in_file_calls(scanned_data, node))
    assert recorded - drawn == 4
    entry = _floor_entry(_state_at(scanned_page, KITCHEN, 40), KITCHEN)
    assert entry is not None, "the floor did not open the centred file"
    assert KITCHEN_UNDRAWN_NOTE in (entry.get("notes") or [])


def _shape_calls_to_a_shared_name(node):
    """The calls a node's function shapes write to a name the file defines more than once.

    @param node: one file's payload node (dict)
    @return: (calling line, called name) per call site, sorted (list of tuple)
    """
    definitions = collections.Counter(row["name"] for row in node["fns"])
    return sorted((int(line), call["name"])
                  for line, shape in (node.get("shapes") or {}).items()
                  for call in shape.get("calls") or []
                  if definitions[call["name"]] > 1)


@pytest.mark.parametrize("file_id, shared_calls, notes", [
    (COMPAT, [(11, "load_text")], [ONE_SAME_NAME_NOTE, KITCHEN_REFUSED_NOTE]),
    (TWINS, [(1, "helper_fn"), (7, "helper_fn")], [TWO_SAME_NAME_NOTE]),
])
def test_a_scanned_call_to_a_name_defined_twice_is_counted_and_no_zero_is_said(
        review_page, review_data, file_id, shared_calls, notes):
    """Over a real scan, a call a function's body writes to a name the file defines twice (a try/except pair, two nested helpers) draws no line, is counted in a note, and the measured-zero sentence is not said."""
    node = _payload_node(review_data, file_id)
    assert _shape_calls_to_a_shared_name(node) == shared_calls, (
        "premise: the scan's shapes record these calls")
    assert not any((row.get("inside") or {}).get("by")
                   for row in _callable_rows(review_data, node)), (
        "premise: the in-file count records none of them")
    entry = _floor_entry(_state_at(review_page, file_id, 40), file_id)
    assert entry is not None, "the floor did not open the centred file"
    assert entry["edges"] == []
    assert entry["sentence"] != NO_CALL_RECORDED
    assert entry["sentence"] is None
    assert entry["notes"] == notes


def _model_edges(page, file_id):
    """The floor model's own edges for one file, each end as its definition line.

    @param page: the open page (Page)
    @param file_id: the file asked about (str)
    @return: (caller line, callee line, dashed) per edge, sorted (list of tuple)
    """
    edges = page.evaluate(
        "(id) => { const d = window.__DATA__, i = d.nodes.findIndex(n => n.id === id);"
        " return new InsideView(d).floorModel(d.nodes[i], i).edges; }", file_id)
    line = lambda node_id: int(node_id.split(":")[1])
    return sorted((line(edge["s"]), line(edge["t"]), edge["dashed"]) for edge in edges)


def test_a_scanned_module_level_call_is_given_to_the_module_level_definition(review_data):
    """Over a real scan, the in-file count's call to a name defined nested first and at module level after rides the module-level row, and the nested row points at it."""
    rows = {row["line"]: row for row in _payload_node(review_data, TWICE)["fns"]}
    assert (rows[2]["scope"], rows[7]["scope"]) == ("outer", ""), "premise: line 2 nested, line 7 at module level"
    assert rows[7]["inside"] == {"sites": 1, "by": [["main_entry", 1]]}
    assert rows[7]["same_name_lines"] == [2, 7]
    assert rows[2]["same_name_of"] == 7
    assert "inside" not in rows[2] and "callers" not in rows[2]


def test_a_solid_line_ends_on_the_definition_the_scan_resolved_the_call_to(review_page):
    """Over a real scan, main_entry's call resolved at module scope is a solid line into the module-level run_task at line 7, never into the nested one at line 2, which is marked as the same name; outer's call to its nested run_task is counted."""
    assert (11, 7, False) in _model_edges(review_page, TWICE)
    assert (11, 2, False) not in _model_edges(review_page, TWICE)
    entry = _floor_entry(_state_at(review_page, TWICE, 40), TWICE)
    assert entry is not None, "the floor did not open the centred file"
    marks = {node["line"]: node["mark"] for node in entry["nodes"]}
    assert marks[2] == "same name as line 7" and marks[7] is None
    assert entry["notes"] == [ONE_SAME_NAME_NOTE]


def test_a_call_no_one_definition_answers_draws_no_solid_line_and_is_counted(review_page, review_data):
    """Over a real scan, the in-file count's call to a name a module-level class and a nested function share is tied to neither: no solid line, and the note counts it with the nested call."""
    rows = {row["line"]: row for row in _payload_node(review_data, UNTIED)["fns"]}
    assert (rows[1]["kind"], rows[6]["scope"]) == ("class", "wrap_runner"), "premise: a class and a nested function"
    assert rows[6]["inside"] == {"untied": [["start_runner", 1]]}
    assert not [edge for edge in _model_edges(review_page, UNTIED) if not edge[2]]
    entry = _floor_entry(_state_at(review_page, UNTIED, 40), UNTIED)
    assert entry is not None, "the floor did not open the centred file"
    assert entry["edges"] == []
    assert entry["sentence"] is None
    assert entry["notes"] == [TWO_SAME_NAME_NOTE]


def test_no_sentence_of_the_view_prints_its_internal_name(floor_page):
    """Every sentence and note any file of the dataset opens onto is free of the map's internal word for the view, which the level label calls FUNCTIONS."""
    said = []
    for node in _sample_data()["nodes"]:
        entry = _floor_entry(_state_at(floor_page, node["id"], 40), node["id"])
        assert entry is not None, f"the floor did not open {node['id']}"
        said += [entry["sentence"]] + entry["notes"]
    assert any(text and "solid line" in text for text in said), (
        "premise: the counted note of the calls with no solid line is among the sentences")
    leaks = [text for text in said if text and INTERNAL_WORD.search(text)]
    assert leaks == [], f"sentences that print the internal word: {leaks}"


def test_a_function_body_the_scan_could_not_match_is_counted_in_a_note(floor_page):
    """A refused function body is said in a counted note, so a floor missing its dashed and stub lines does not read as complete."""
    entry = _floor_entry(_state_at(floor_page, "kitchen/oven.py", 40), "kitchen/oven.py")
    assert entry is not None, "the floor did not open the centred file"
    assert entry.get("notes") == [OVEN_REFUSED_NOTE]


def test_a_scanned_files_refused_bodies_are_counted_and_a_zero_says_nothing(scanned_page, scanned_data):
    """Over a real scan, two refused bodies give the plural note, and a file whose refusals all count zero shows no such note."""
    assert sum(_payload_node(scanned_data, KITCHEN)["shapes_refused"].values()) == 2
    assert sum(_payload_node(scanned_data, DINER)["shapes_refused"].values()) == 0
    kitchen = _floor_entry(_state_at(scanned_page, KITCHEN, 40), KITCHEN)
    assert kitchen is not None, "the floor did not open the kitchen"
    assert KITCHEN_REFUSED_NOTE in (kitchen.get("notes") or [])
    diner = _floor_entry(_state_at(scanned_page, DINER, 40), DINER)
    assert diner is not None, "the floor did not open the diner"
    assert diner.get("notes") == []


def test_a_call_leaving_the_file_ends_at_a_stub_naming_the_callee_file(floor_page):
    """A call into another file is a stub naming that file and its sites, drawn from the one function credited with it, else from the file."""
    stubs = {}
    for file_id in ("kitchen/oven.py", "kitchen/grill.py", "kitchen/stove.js"):
        entry = _floor_entry(_state_at(floor_page, file_id, 40), file_id)
        assert entry is not None, f"the floor did not open {file_id}"
        stubs[file_id] = entry.get("stubs")
    assert stubs["kitchen/oven.py"] == [
        {"from": "bake", "file": "kitchen/shelf.py", "sites": 1, "dashed": False}]
    assert stubs["kitchen/grill.py"] == [
        {"from": "sear", "file": "kitchen/shelf.py", "sites": 1, "dashed": True}]
    assert stubs["kitchen/stove.js"] == [
        {"from": None, "file": "kitchen/shelf.py", "sites": 2, "dashed": False}]


# a scanned file name carrying a right-to-left override, and the file it
# calls, whose label carries one too
BIDI_FILE, BIDI_CALLEE = "web/\u202eyp.tlave_evil.py", "web/\u202eshelf.py"


def _bidi_data():
    """Two invented files whose names carry a right-to-left override.

    @return: the map's payload (dict)
    """
    fns = [{"name": name, "kind": "function", "line": line, "callers": [], "sites": 0,
            "inside": {"sites": 0}} for name, line in (("alpha_step", 1), ("beta_step", 5),
                                                       ("gamma_step", 9))]
    return {"repo": "sample", "run": "run-test", "engine": "test",
            "folders": [["web", 2]], "kinds": {"callable": CALLABLE_KINDS},
            "nodes": [_file(BIDI_FILE, "web", label="\u202eyp.tlave_evil.py", fns=fns,
                            shapes={}),
                      _file(BIDI_CALLEE, "web", label="\u202eshelf.py",
                            fns=[{"name": "stack_up", "kind": "function", "line": 1}])],
            "edges": [{"s": 0, "t": 1, "k": "call", "w": 1}]}


def test_a_scanned_file_name_is_painted_inside_an_isolate(_browser, tmp_path):
    """A right-to-left override in a file name cannot reorder the view's own words: the head is the path inside a first-strong isolate followed by its count in logical order, and a stub names its callee file inside one."""
    for page in _open_page(_browser, tmp_path, _bidi_data()):
        painted = _painted_frame(page, BIDI_FILE, 40)
        assert _painted_in_turn(painted, ISOLATE.format(BIDI_FILE), "  ·  3 functions")
        assert "→ " + ISOLATE.format("\u202eshelf.py") in painted


def test_the_floor_draws_each_file_without_raising(floor_page):
    """Every file of the dataset, opened at the floor and drawn in both themes, is painted and raises nothing.

    Logic: the other pins read the probe, which never paints; this one
      centres each file at the floor, switches the theme (which asks the map
      for a frame) and waits two animation frames, so the floor's own drawing
      runs once per file and theme. A spy on the canvas's fillText records
      every text painted in that frame, and the floor's header, which begins
      with the file's whole path inside its isolate, must be among them: the
      map's own labels paint the file's last segment only, so the whole path
      is the floor's mark that it drew. An error the page raises while
      drawing is collected here, so it fails this pin rather than the
      fixture's teardown.
    """
    errors = []
    floor_page.on("pageerror", lambda e: errors.append(str(e)))
    files = [node["id"] for node in _sample_data()["nodes"]]
    unpainted = []
    for file_id in files:
        for theme in ("light", "dark"):
            painted = _painted_frame(floor_page, file_id, 40, theme)
            # the header opens with the isolate and the whole path
            if not [text for text in painted if text.startswith("\u2068" + file_id)]:
                unpainted.append((file_id, theme))
    assert errors == [], f"the floor raised while drawing: {errors}"
    assert unpainted == [], f"the floor painted no header for: {unpainted}"


def test_a_scanned_file_opens_onto_its_callable_rows_and_its_resolved_calls(scanned_page, scanned_data):
    """Over a real scan's payload, the boxes are the file's callable rows and the solid lines its in-file calls from one named caller."""
    node = _payload_node(scanned_data, KITCHEN)
    entry = _floor_entry(_state_at(scanned_page, KITCHEN, 40), KITCHEN)
    assert entry is not None, "the floor did not open the centred file"
    boxes = [(box["name"], box["line"]) for box in entry["nodes"]]
    assert boxes == [(row["name"], row["line"]) for row in _callable_rows(scanned_data, node)]
    assert boxes == [("cook_meal", 1), ("prepare_meal", 5), ("serve_dish", 10),
                     ("serve_dish", 15), ("mix_batter", 19), ("mix_batter", 23)]
    solid = sorted((edge["from"], edge["to"]) for edge in entry["edges"] if not edge["dashed"])
    assert solid == _resolved_in_file_calls(scanned_data, node)
    assert solid == [("prepare_meal", "cook_meal")]


def test_a_scanned_call_into_another_file_is_a_stub_from_its_one_caller(scanned_page, scanned_data):
    """Over a real scan's payload, the call edge leaving a file is one stub with the edge's sites, drawn from the one function that makes it."""
    diner = scanned_data["nodes"].index(_payload_node(scanned_data, DINER))
    kitchen = scanned_data["nodes"].index(_payload_node(scanned_data, KITCHEN))
    calls = [edge for edge in scanned_data["edges"]
             if edge["k"] == "call" and edge["s"] == diner and edge["t"] == kitchen]
    assert len(calls) == 1, f"the scan recorded {len(calls)} call edges from the diner"
    entry = _floor_entry(_state_at(scanned_page, DINER, 40), DINER)
    assert entry is not None, "the floor did not open the centred file"
    assert entry["stubs"] == [
        {"from": "order_food", "file": KITCHEN, "sites": calls[0]["w"], "dashed": False}]
    assert calls[0]["w"] == 2


def test_a_constructed_class_does_not_make_a_traced_files_calls_read_as_not_counted(scanned_page, scanned_data):
    """Over a real scan, a Python file whose class row carries callers and whose one method is held back does not say its in-file calls are not traced."""
    node = _payload_node(scanned_data, OVEN)
    rows = {row["name"]: row for row in node["fns"]}
    assert "callers" in rows["Oven"], "the class row carries no callers to test against"
    assert not any("callers" in row or "inside" in row
                   for row in _callable_rows(scanned_data, node))
    entry = _floor_entry(_state_at(scanned_page, OVEN, 40), OVEN)
    assert entry is not None, "the floor did not open the centred file"
    assert [box["name"] for box in entry["nodes"]] == ["bake_bread"]
    assert entry["sentence"] != NOT_COUNTED
    assert entry["sentence"] is None


def _without_floor_model(source):
    """The served source with InsideView's floor model cut out.

    Logic: the method opens with FLOOR_MODEL_HEAD and is the class's last
      member, so it runs to the first line holding only the class's closing
      brace; the cut keeps that brace. A source without the method is returned
      unchanged.
    @param source: the concatenated served modules (str)
    @return: the same source without the floor model (str)
    @raises AssertionError: when the header appears more than once
    """
    assert source.count(FLOOR_MODEL_HEAD) <= 1, "the floor model's header appears twice"
    start = source.find(FLOOR_MODEL_HEAD)
    if start < 0:
        return source
    # the class's own closing brace, alone on its line after the method
    close = source.index("\n}\n", start)
    return source[:start] + source[close + 1:]


def test_the_inside_view_renders_the_same_markup_with_or_without_the_floor_model(payload):
    """The Inside view of the scanned fixture's richest file is byte-identical whether or not the floor model is in the class."""
    if not jsexec.NODE:
        pytest.skip("node not available")
    served = jsexec.served_source(
        _DIR, "library.js",
        deps=("escape.js", "paths.js", "charts.js", "graph.js",
              "objectcard.js", "insideview.js"))
    actions = [("openFile", "pkg/core.py"), ("click", "fileview|inside")]
    with_model = jsexec.node_eval(_inside_script(served, actions), payload)["html"]
    without_model = jsexec.node_eval(
        _inside_script(_without_floor_model(served), actions), payload)["html"]
    assert "<svg" in with_model, "the Inside view drew nothing to compare"
    assert with_model == without_model


def _class_method_bodies(code):
    """Each method of the one class in a module, by name, with its body.

    Logic: a method opens on a line at the class's own two-space indent,
      `name(params) {`, and closes at the first later line holding only that
      indent's `}`.
    @param code: the module's text with its comments and strings blanked
      (str)
    @return: {method name: body text} (dict)
    """
    bodies = {}
    for header in re.finditer(r"^  ([A-Za-z_]\w*)\([^)\n]*\) \{$", code, re.M):
        close = code.index("\n  }\n", header.end())
        bodies[header.group(1)] = code[header.end():close]
    return bodies


def _members_reached(bodies, start):
    """The methods a method reaches through `this.` calls, and the fields they read.

    Steps: walk from `start`, adding each `this.<name>` a reached body
      names, as a method when the class defines a body by that name, else as
      a field, until no new method is reached.
    @param bodies: the class's method bodies, from _class_method_bodies (dict)
    @param start: the method the walk begins at (str)
    @return: (methods reached, start included; fields read) (tuple of set)
    """
    methods, fields, waiting = set(), set(), [start]
    while waiting:
        name = waiting.pop()
        if name in methods:
            continue
        methods.add(name)
        for member in re.findall(r"\bthis\.(\w+)", bodies[name]):
            if member in bodies:
                waiting.append(member)
            else:
                fields.add(member)
    return methods, fields


def test_the_floor_names_every_inside_view_member_it_depends_on():
    """The InsideView methods and fields floorModel reaches are exactly the named ones, and the map reaches the Inside view through floorModel alone."""
    folder = pathlib.Path(_DIR)
    inside = blank_code((folder / "insideview.js").read_text(encoding="utf-8"), "c-style")
    methods, fields = _members_reached(_class_method_bodies(inside), "floorModel")
    assert methods == FLOOR_INSIDEVIEW_METHODS
    assert fields == FLOOR_INSIDEVIEW_FIELDS
    whole_map = blank_code((folder / "wholemap.js").read_text(encoding="utf-8"), "c-style")
    assert set(re.findall(r"\binsideView\.(\w+)", whole_map)) == {"floorModel"}


# ---------------------------------------------------------------------------
# The drawn frame. The pins below read what the canvas painted, not the
# probe: a spy installed on the canvas records every fill, stroke, filled
# rectangle and painted text of a frame, each with the path it painted, and
# calls through, so nothing drawn changes.
# ---------------------------------------------------------------------------

# the spy: a path is kept as its subpaths, each the points its moveTo, lineTo
# and arcTo calls named (an arc sampled at nine points), with whether a
# rounded-rectangle corner (arcTo) or a curve built it; every fill and stroke
# records that path with the colour and alpha it was painted in, every
# fillText its text, position, measured width, colour and font
CANVAS_SPY = """() => {
  if (window.__events) return;
  window.__events = [];
  const proto = CanvasRenderingContext2D.prototype;
  let subpaths = [];
  const open = () => {
    if (!subpaths.length) subpaths.push({points: [], arcTo: false, curve: false});
    return subpaths[subpaths.length - 1];
  };
  const spy = (name, record) => {
    const real = proto[name];
    proto[name] = function (...args) { record.apply(this, args); return real.apply(this, args); };
  };
  spy("beginPath", () => { subpaths = []; });
  spy("moveTo", (x, y) => { subpaths.push({points: [[x, y]], arcTo: false, curve: false}); });
  spy("lineTo", (x, y) => { open().points.push([x, y]); });
  spy("arcTo", (x1, y1) => { const sub = open(); sub.points.push([x1, y1]); sub.arcTo = true; });
  spy("quadraticCurveTo", (cx, cy, x, y) => { const sub = open(); sub.points.push([x, y]); sub.curve = true; });
  spy("arc", (x, y, r, from, to) => {
    const sub = {points: [], arcTo: false, curve: true};
    for (let k = 0; k <= 8; k++) {
      const angle = from + (to - from) * k / 8;
      sub.points.push([x + r * Math.cos(angle), y + r * Math.sin(angle)]);
    }
    subpaths.push(sub);
  });
  const shape = () => subpaths.map(sub => ({points: sub.points.slice(), arcTo: sub.arcTo, curve: sub.curve}));
  spy("fill", function () {
    window.__events.push({op: "fill", paths: shape(), style: String(this.fillStyle), alpha: this.globalAlpha});
  });
  spy("stroke", function () {
    window.__events.push({op: "stroke", paths: shape(), style: String(this.strokeStyle), alpha: this.globalAlpha});
  });
  spy("fillRect", function (x, y, w, h) {
    window.__events.push({op: "rect", x: x, y: y, w: w, h: h, style: String(this.fillStyle)});
  });
  spy("fillText", function (text, x, y) {
    window.__events.push({op: "text", text: String(text), x: x, y: y,
      width: this.measureText(text).width, style: String(this.fillStyle),
      alpha: this.globalAlpha, font: this.font});
  });
}"""


def _frame(page, file_id, zoom, theme="dark", offset=(0, 0)):
    """Every canvas operation of one frame painted with the camera on one file.

    Steps: install the spy once per page; centre the camera on the file, then
      move it so the file's dot stands `offset` screen pixels from the stage
      centre; clear the record; switch the theme, which asks the map for a
      frame, and wait two animation frames; keep the operations from the
      frame's last fill of the whole canvas on, so only one frame is read.
    @param page: the open page (Page)
    @param file_id: the file to centre on (str)
    @param zoom: the multiple of the fit scale (float)
    @param theme: "light" or "dark" (str)
    @param offset: where the file's dot then stands from the stage centre,
      (dx, dy) in screen pixels (tuple)
    @return: (operations in paint order, the stage's {width, height}) (tuple)
    """
    page.evaluate(CANVAS_SPY)
    page.evaluate(
        "([id, z, dx, dy]) => { window.__focusAt(id, z); const cam = window.__wm__._internals.cam;"
        " cam.x -= dx / cam.s; cam.y -= dy / cam.s; }", [file_id, zoom, offset[0], offset[1]])
    page.evaluate("() => { window.__events.length = 0; }")
    page.evaluate(
        "(t) => new Promise(done => { window.__wm__.setTheme(t);"
        " requestAnimationFrame(() => requestAnimationFrame(done)); })", theme)
    events = page.evaluate("() => window.__events.slice()")
    stage = page.evaluate(
        "() => { const r = document.querySelector('#app canvas').getBoundingClientRect();"
        " return {width: r.width, height: r.height}; }")
    # each frame opens by filling the whole canvas with the theme's ground
    starts = [k for k, op in enumerate(events) if op["op"] == "rect" and op["x"] == 0
              and op["y"] == 0 and op["w"] >= stage["width"] - 1]
    assert starts, "the map painted no frame"
    return events[starts[-1]:], stage


def _bounds(points):
    """The smallest rectangle holding every point.

    @param points: [x, y] pairs (list)
    @return: {left, top, right, bottom} (dict)
    """
    xs, ys = [x for x, _y in points], [y for _x, y in points]
    return {"left": min(xs), "top": min(ys), "right": max(xs), "bottom": max(ys)}


def _area(rect):
    """A rectangle's area in square pixels."""
    return (rect["right"] - rect["left"]) * (rect["bottom"] - rect["top"])


def _inside(rect, x, y, slack=1.0):
    """Whether a point lies in a rectangle grown by `slack` pixels on every side."""
    return (rect["left"] - slack <= x <= rect["right"] + slack
            and rect["top"] - slack <= y <= rect["bottom"] + slack)


def _floor_drawing(events):
    """The open file's panel as one frame painted it.

    Logic: the panel is the largest rounded rectangle the frame fills (the
      map's own dots, labels and edges are circles, plain rectangles and
      curves); every rounded rectangle filled after it is a box, a function's
      or a stub's; every stroke after the panel and before the first box
      that is not a rounded rectangle's border is a line the panel draws (the
      line that hangs the panel from its dot, the calls, the stub lines);
      every text after the panel is the panel's. A box's texts are the texts
      painted inside its rectangle, in paint order; a stub's first text opens
      with an arrow.
    @param events: one frame's operations, from _frame (list of dict)
    @return: {panel: {rect, style, alpha}, boxes: [{rect, style, alpha,
      texts, stub}], lines: [[x, y] points per polyline], texts, rects}
      (dict)
    """
    rounded = [k for k, op in enumerate(events)
               if op["op"] == "fill" and any(path["arcTo"] for path in op["paths"])]
    assert rounded, "the frame filled no rounded rectangle, so no panel"
    filled = lambda k: _bounds([point for path in events[k]["paths"] for point in path["points"]])
    panel_at = max(rounded, key=lambda k: _area(filled(k)))
    box_at = [k for k in rounded if k > panel_at]
    first_box = box_at[0] if box_at else len(events)
    lines = [path["points"] for op in events[panel_at + 1:first_box] if op["op"] == "stroke"
             and not any(path["arcTo"] for path in op["paths"])
             for path in op["paths"] if len(path["points"]) > 1]
    texts = [op for op in events[panel_at + 1:] if op["op"] == "text"]
    boxes = []
    for k in box_at:
        rect = filled(k)
        inner = [text for text in texts if _inside(rect, text["x"], text["y"])]
        boxes.append({"rect": rect, "style": events[k]["style"], "alpha": events[k]["alpha"],
                      "texts": inner, "stub": bool(inner) and inner[0]["text"].startswith("→ ")})
    return {"panel": {"rect": filled(panel_at), "style": events[panel_at]["style"],
                      "alpha": events[panel_at]["alpha"]},
            "boxes": boxes, "lines": lines, "texts": texts,
            "rects": [op for op in events[panel_at + 1:] if op["op"] == "rect"]}


def _function_boxes(drawing):
    """The function boxes of a drawn panel, in paint order (the stubs left out)."""
    return [box for box in drawing["boxes"] if not box["stub"]]


# a sample package scanned by the pins below: a file of more functions than a
# stage has room for, calling thirty other files, more than its stub column
# has room for; a file of steps each calling the next and the one five on, so
# calls run between boxes that do not stand side by side; and a file whose
# path is far wider than the panel, holding two functions whose long names
# share their first forty-five characters
CROWD_FUNCTIONS, CROWD_CALLEES, STEPS = 150, 30, 24
LONG_PATH = ("src/very_long_package_name_for_testing/subpackage_with_long_name/"
             "deeper_layer/module_with_a_long_name.py")
NORTH = "compute_the_quarterly_revenue_projection_for_the_northern_region"
SOUTH = "compute_the_quarterly_revenue_projection_for_the_southern_region"
CROWD, STEPS_FILE = "crowd/many.py", "crowd/steps.py"


def _crowd_samples():
    """The files of the crowd sample, by repository path.

    @return: each file's path and text (dict)
    """
    files = {f"crowd/dep_{k:02d}.py": f"def d_{k:02d}():\n    return {k}\n"
             for k in range(CROWD_CALLEES)}
    imports = "".join(f"from crowd.dep_{k:02d} import d_{k:02d}\n" for k in range(CROWD_CALLEES))
    files[CROWD] = imports + "".join(
        f"\n\ndef f_{k:03d}():\n    return {f'd_{k:02d}()' if k < CROWD_CALLEES else k}\n"
        for k in range(CROWD_FUNCTIONS))
    steps = "from crowd.dep_00 import d_00\nfrom crowd.dep_01 import d_01\n"
    for k in range(STEPS):
        # each step calls the next and the one five on, and two of them another file
        calls = [f"step_{j:02d}()" for j in (k + 1, k + 5) if j < STEPS]
        calls += {3: ["d_00()"], 14: ["d_01()"]}.get(k, [])
        steps += f"\n\ndef step_{k:02d}():\n    return {' + '.join(calls) or '0'}\n"
    files[STEPS_FILE] = steps
    files[LONG_PATH] = (f"def {NORTH}():\n    return 1\n\n\n"
                        f"def {SOUTH}():\n    return {NORTH}()\n")
    return files


@pytest.fixture(scope="module")
def crowd_data(tmp_path_factory):
    """The payload build_data makes from a real scan of the crowd sample.

    @param tmp_path_factory: pytest's scratch folder maker (TempPathFactory)
    @return: the page payload (dict)
    """
    return _scan_payload(tmp_path_factory.mktemp("crowd_floor"), _crowd_samples())


@pytest.fixture
def crowd_page(_browser, tmp_path, crowd_data):
    """A fresh page over the payload of the crowd sample for each test.

    @param _browser: the shared headless browser (Browser)
    @param tmp_path: the test's scratch directory (Path)
    @param crowd_data: the payload of the real scan (dict)
    @return: the open page (Page)
    """
    yield from _open_page(_browser, tmp_path, crowd_data)


def test_a_mark_stands_on_its_own_line_and_leaves_the_name_whole(scanned_page):
    """Over a real scan, the second mix_batter box paints its whole name, and its mark "same name as line 19" on a line of its own below the name."""
    boxes = _function_boxes(_floor_drawing(_frame(scanned_page, KITCHEN, 40)[0]))
    assert [box["texts"][0]["text"] for box in boxes].count("mix_batter") == 2
    marked = [box for box in boxes
              if any("same name as line 19" in text["text"] for text in box["texts"])]
    assert len(marked) == 1, "premise: one box carries the same-name mark"
    name = marked[0]["texts"][0]
    mark = next(text for text in marked[0]["texts"] if "same name as line 19" in text["text"])
    assert name["text"] == "mix_batter"
    assert "same name as line 19" not in name["text"]
    assert mark["y"] > name["y"], "the mark shares the name's line"


def test_a_name_too_long_for_its_box_keeps_its_start_and_its_end(crowd_page):
    """Over a real scan, two names that share their first forty-five characters are each cut in the middle: both paint their own start and end, and they paint differently."""
    boxes = _function_boxes(_floor_drawing(_frame(crowd_page, LONG_PATH, 40)[0]))
    assert len(boxes) == 2, "premise: the file's two functions are drawn"
    for box in boxes:
        name = box["texts"][0]
        assert name["x"] + name["width"] <= box["rect"]["right"], (
            f"the name {name['text']!r} runs past its box")
    # the boxes stand in line order, the northern function first
    painted = {NORTH: boxes[0]["texts"][0]["text"], SOUTH: boxes[1]["texts"][0]["text"]}
    for full, text in painted.items():
        assert "…" in text, f"premise: {full} is longer than its box"
        start, end = text.split("…")
        assert full.startswith(start) and full.endswith(end) and len(end) >= 8, text
    assert painted[NORTH] != painted[SOUTH]


def _head(drawing):
    """The panel head's two painted texts: the file's path, then its count.

    @param drawing: one panel as a frame drew it, from _floor_drawing (dict)
    @return: (path text, count text), each a painted text record (tuple)
    """
    texts = drawing["texts"]
    first = next(k for k, text in enumerate(texts) if text["text"].startswith("⁨"))
    return texts[first], texts[first + 1]


def test_a_path_too_long_for_the_panel_keeps_the_count_and_the_files_own_name(crowd_page):
    """Over a real scan of a file at a path far wider than the panel, the head paints "  ·  2 functions" on its own and the path cut from its start, so the file's own name shows, both inside the panel."""
    drawing = _floor_drawing(_frame(crowd_page, LONG_PATH, 40)[0])
    path, count = _head(drawing)
    assert count["text"] == "  ·  2 functions"
    assert path["text"].startswith("⁨…") and path["text"].endswith("⁩")
    kept = path["text"][2:-1]
    assert LONG_PATH.endswith(kept) and kept.endswith("/module_with_a_long_name.py"), path["text"]
    panel = drawing["panel"]["rect"]
    assert path["x"] + path["width"] <= count["x"] + 0.5, "the count is painted over the path"
    assert count["x"] + count["width"] <= panel["right"], "the count runs past the panel"


def _channel(value):
    """A colour channel from 0-255 as the linear light WCAG's luminance sums."""
    value /= 255
    return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4


def _contrast(fore, back):
    """The WCAG contrast ratio of two canvas colours, "#rrggbb" or "rgba(r, g, b, a)".

    @param fore, back: the two colours as the canvas reports them (str)
    @return: the ratio, from 1 to 21 (float)
    """
    def luminance(colour):
        if colour.startswith("#"):
            red, green, blue = (int(colour[k:k + 2], 16) for k in (1, 3, 5))
        else:
            red, green, blue = (float(part) for part in colour[colour.index("(") + 1:].split(",")[:3])
        return 0.2126 * _channel(red) + 0.7152 * _channel(green) + 0.0722 * _channel(blue)
    lighter, darker = sorted((luminance(fore), luminance(back)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_head_is_painted_in_the_themes_ink_with_the_folder_colour_as_a_marker(floor_page, theme):
    """In both themes the head's path and count read at 4.5:1 or better against the panel, and the folder's colour stands only in a small marker in the head."""
    drawing = _floor_drawing(_frame(floor_page, "kitchen/oven.py", 40, theme)[0])
    panel = drawing["panel"]
    folder = floor_page.evaluate("() => window.__wm__.folderColors['kitchen']")
    for text in _head(drawing):
        assert _contrast(text["style"], panel["style"]) >= 4.5, (
            f"{text['text']!r} in {text['style']} on {panel['style']}: "
            f"{_contrast(text['style'], panel['style']):.2f}:1")
        assert text["style"] != folder
    head_top = panel["rect"]["top"]
    markers = [rect for rect in drawing["rects"] if rect["style"] == folder
               and head_top <= rect["y"] and rect["y"] + rect["h"] <= head_top + 24
               and rect["w"] <= 12 and rect["h"] <= 12]
    assert markers, "the head carries no marker in the folder's colour"


def _crosses(segment, rect):
    """Whether a straight segment passes through a rectangle's inside.

    Logic: the rectangle is shrunk by one pixel on every side, so a line that
      starts or ends on a box's border, or runs along it, does not cross it;
      the segment is clipped to what is left (Liang-Barsky) and crosses when
      any length of it remains.
    @param segment: its two ends, ([x, y], [x, y]) (tuple)
    @param rect: {left, top, right, bottom} in screen pixels (dict)
    @return: True when part of the segment lies inside (bool)
    """
    (x0, y0), (x1, y1) = segment
    dx, dy = x1 - x0, y1 - y0
    low, high = 0.0, 1.0
    for step, room in ((-dx, x0 - rect["left"] - 1), (dx, rect["right"] - 1 - x0),
                       (-dy, y0 - rect["top"] - 1), (dy, rect["bottom"] - 1 - y0)):
        if step == 0:
            if room < 0:
                return False
            continue
        bound = room / step
        if step < 0:
            low = max(low, bound)
        else:
            high = min(high, bound)
        if low > high:
            return False
    return high - low > 1e-6


@pytest.mark.parametrize("sample, file_id", [
    ("review_page", COUNTER), ("crowd_page", STEPS_FILE), ("floor_page", "kitchen/oven.py")])
def test_no_line_passes_through_a_box(request, sample, file_id):
    """Over the drawn frame, no segment of a call line or a stub line passes through any box: in a real scan's counter.py the stub of the first of two side-by-side functions, in its chain of steps the calls between boxes that do not stand side by side."""
    page = request.getfixturevalue(sample)
    entry = _floor_entry(_state_at(page, file_id, 40), file_id)
    assert entry is not None, "the floor did not open the centred file"
    drawing = _floor_drawing(_frame(page, file_id, 40)[0])
    drawn = len(entry["edges"]) + sum(1 for stub in entry["stubs"] if stub["from"])
    # the line that hangs the panel from its dot runs outside it; every line
    # inside the panel is a call or a stub's
    inside = [line for line in drawing["lines"]
              if all(_inside(drawing["panel"]["rect"], x, y) for x, y in line)]
    assert len(inside) == drawn, "premise: every call and stub line is painted"
    crossings = [(segment, box["texts"][0]["text"])
                 for line in drawing["lines"] for segment in zip(line, line[1:])
                 for box in drawing["boxes"] if _crosses(segment, box["rect"])]
    assert crossings == [], f"segments through a box: {crossings}"


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_panel_and_its_boxes_are_opaque(floor_page, theme):
    """The panel and every box are filled at full strength in an opaque colour, so nothing of the map or of a line under a box shows through them."""
    drawing = _floor_drawing(_frame(floor_page, "kitchen/oven.py", 40, theme)[0])
    for filled in [drawing["panel"]] + drawing["boxes"]:
        assert filled["alpha"] == 1 and filled["style"].startswith("#"), filled


def _hidden_functions_note(shown, total):
    """The note under a panel that has room for only the first `shown` of a file's `total` functions.

    @param shown, total: the functions drawn, and the file's functions (int)
    @return: the note (str)
    """
    hidden = total - shown
    return (f"The boxes are this file's first {shown} functions by line; {hidden} more "
            f"{'is' if hidden == 1 else 'are'} not shown here for lack of room, and the "
            f"file's Library page lists all {total}.")


def _hidden_stubs_note(shown, total):
    """The note under a panel whose stub column has room for only `shown` of the `total` files a file calls.

    @param shown, total: the stubs drawn, and the files the file calls (int)
    @return: the note (str)
    """
    hidden = total - shown
    return (f"The stubs show {shown} of the {total} files this file calls; {hidden} more "
            f"{'is' if hidden == 1 else 'are'} not shown here for lack of room, and the "
            f"file's Library page lists them all.")


def _plain_rows(drawing):
    """The sentence's and the notes' painted rows: the panel's texts in its plain, not bold, sans font."""
    return [text["text"] for text in drawing["texts"] if "DM Sans" in text["font"]
            and "bold" not in text["font"] and "700" not in text["font"]]


@pytest.mark.parametrize("place", ["centred", "above", "below"])
def test_everything_the_panel_says_fits_inside_the_stage(crowd_page, place):
    """Over a real scan of a file of 150 functions calling 30 files, the panel, every box and every text it paints lie inside the stage wherever the file's dot stands within the reach; its boxes are the file's first functions by line, and counted notes say how many functions and called files are not shown and that the Library page lists them all."""
    reach = _state_off(crowd_page, CROWD, 40, 0, 0)["reach"]
    dy = {"centred": 0, "above": -0.8 * reach, "below": 0.8 * reach}[place]
    entry = _floor_entry(_state_off(crowd_page, CROWD, 40, 0, dy)["state"], CROWD)
    assert entry is not None, "premise: the crowded file opens with its dot there"
    assert (len(entry["nodes"]), len(entry["stubs"])) == (CROWD_FUNCTIONS, CROWD_CALLEES), (
        "premise: the scan gave the crowded file its functions and one stub per called file")
    events, stage = _frame(crowd_page, CROWD, 40, offset=(0, dy))
    drawing = _floor_drawing(events)
    panel = drawing["panel"]["rect"]
    assert (panel["left"] >= 0 and panel["top"] >= 0 and panel["right"] <= stage["width"]
            and panel["bottom"] <= stage["height"]), f"the panel {panel} leaves the stage {stage}"
    for box in drawing["boxes"]:
        rect = box["rect"]
        assert (panel["left"] <= rect["left"] and rect["right"] <= panel["right"]
                and panel["top"] <= rect["top"] and rect["bottom"] <= panel["bottom"]), rect
    for text in drawing["texts"]:
        assert panel["left"] <= text["x"] and text["x"] + text["width"] <= panel["right"] + 0.5, text
        assert panel["top"] + 8 <= text["y"] <= panel["bottom"] - 2, text
    functions = [box["texts"][0]["text"] for box in _function_boxes(drawing)]
    stubs = [box for box in drawing["boxes"] if box["stub"]]
    assert 0 < len(functions) < CROWD_FUNCTIONS and 0 < len(stubs) < CROWD_CALLEES
    assert functions == [f"f_{k:03d}" for k in range(len(functions))]
    assert entry["notes"][:2] == [_hidden_functions_note(len(functions), CROWD_FUNCTIONS),
                                  _hidden_stubs_note(len(stubs), CROWD_CALLEES)]
    assert " ".join(_plain_rows(drawing)) == " ".join(
        text for text in [entry["sentence"]] + entry["notes"] if text)


def _overlay(page, selector):
    """One of the stage's elements laid over the canvas: whether it shows, and its rectangle in stage pixels.

    @param page: the open page (Page)
    @param selector: the element's class selector, such as ".wm-hint" (str)
    @return: {shown, rect: {left, top, right, bottom}} (dict)
    """
    return page.evaluate(
        "(selector) => { const stage = document.querySelector('#app canvas').getBoundingClientRect();"
        " const element = document.querySelector('#app ' + selector), style = getComputedStyle(element);"
        " const r = element.getBoundingClientRect();"
        " return {shown: style.visibility !== 'hidden' && style.display !== 'none' && !element.hidden,"
        " rect: {left: r.left - stage.left, top: r.top - stage.top,"
        " right: r.right - stage.left, bottom: r.bottom - stage.top}}; }", selector)


def _hint(page):
    """The stage's hint box, from _overlay."""
    return _overlay(page, ".wm-hint")


def _overlap(a, b):
    """The area two rectangles {left, top, right, bottom} share, in square pixels."""
    width = min(a["right"], b["right"]) - max(a["left"], b["left"])
    height = min(a["bottom"], b["bottom"]) - max(a["top"], b["top"])
    return max(0, width) * max(0, height)


def test_the_stage_hint_never_covers_an_open_panel(crowd_page):
    """While a file is open at the FUNCTIONS level the stage's hint box is not drawn over its panel; at FILES, where no file is open, the hint shows."""
    drawing = _floor_drawing(_frame(crowd_page, CROWD, 40)[0])
    hint = _hint(crowd_page)
    assert not hint["shown"] or _overlap(hint["rect"], drawing["panel"]["rect"]) == 0, (
        f"the hint {hint['rect']} covers the panel {drawing['panel']['rect']}")
    _frame(crowd_page, CROWD, 10)
    assert _hint(crowd_page)["shown"], "the hint stays hidden with no file open"


@pytest.mark.parametrize("side", [-1, 1])
def test_the_level_label_and_the_stage_controls_never_cover_an_open_panel(crowd_page, side):
    """With the file's dot near the left or the right of the reach, where a panel centred under it would reach the stage's top corners, a panel as tall as the stage allows keeps clear of the level label, the zoom buttons and the key button, and of the key while it is open."""
    reach = _state_off(crowd_page, CROWD, 40, 0, 0)["reach"]
    dx = side * 0.9 * reach
    assert _floor_entry(_state_off(crowd_page, CROWD, 40, dx, 0)["state"], CROWD), (
        "premise: the crowded file opens with its dot there")
    drawing = _floor_drawing(_frame(crowd_page, CROWD, 40, offset=(dx, 0))[0])
    panel = drawing["panel"]["rect"]
    # premise: the panel spans past the dot by more than the room to the stage's side
    assert (panel["left"] < 240) if side < 0 else (panel["right"] > 900), panel
    covering = {selector: _overlay(crowd_page, selector)["rect"]
                for selector in (".wm-level", ".wm-zoomctl", ".wm-keybtn")
                if _overlap(_overlay(crowd_page, selector)["rect"], panel)}
    assert covering == {}, f"over the panel {panel}: {covering}"
    crowd_page.click("#app .wm-keybtn")
    drawing = _floor_drawing(_frame(crowd_page, CROWD, 40, offset=(dx, 0))[0])
    key = _overlay(crowd_page, ".wm-key")
    assert key["shown"], "premise: the key opened"
    assert _overlap(key["rect"], drawing["panel"]["rect"]) == 0, (
        f"the key {key['rect']} covers the panel {drawing['panel']['rect']}")


@pytest.mark.parametrize("sample, file_id", [("scanned_page", KITCHEN), ("review_page", COUNTER)])
def test_the_focus_card_never_covers_an_open_panel(request, sample, file_id):
    """Over a real scan, with a file open at the FUNCTIONS level and focused by a click on its dot, the focus card is not drawn over the file's panel."""
    page = request.getfixturevalue(sample)
    _frame(page, file_id, 40)
    stage = page.locator("#app canvas").bounding_box()
    # the camera stands on the file, so its dot is the stage's centre
    page.mouse.click(stage["x"] + stage["width"] / 2, stage["y"] + stage["height"] / 2)
    page.wait_for_timeout(600)
    assert page.evaluate("() => window.__wm__._state().focusId") == file_id, (
        "premise: the click focused the file")
    drawing = _floor_drawing(_frame(page, file_id, 40)[0])
    card = _overlay(page, ".wm-card")
    assert not card["shown"] or _overlap(card["rect"], drawing["panel"]["rect"]) == 0, (
        f"the card {card['rect']} covers the panel {drawing['panel']['rect']}")


# a fourth scanned package of files whose calls reach a name the file binds in
# more than one place, or reach no definition of the file at all.
# `runner.py`: a module-level class `TaskRunner` and a function of the same
# name nested in `start_job`; `other.py` imports the name and calls it, which
# builds the class, the only binding an import can reach.
# `store2.py`: a module-level `save_all` and a method `Store.save_all`;
# `flush_all` calls the function by its bare name and the method through the
# object it is given.
# `cache.py`: two classes each define a method `get`, a name too short to
# trace, and `lookup_value` calls a `get` on the settings it is given, which
# the scan never ties to this file.
# `nest.py`: `builder` nests `alpha_step`, which calls its sibling `beta_step`,
# a call the in-file count never sees, since it counts only calls to a name
# bound at module scope; a method calls `gamma_step` on its own object, which
# never reaches the module-level `gamma_step`.
REACH_SAMPLES = {
    "pkg/runner.py": (
        "class TaskRunner:\n"
        "    pass\n\n\n"
        "def start_job():\n"
        "    def TaskRunner():\n"
        "        return 1\n"
        "    return TaskRunner()\n\n\n"
        "def start_runner():\n"
        "    return TaskRunner()\n"
    ),
    "pkg/other.py": (
        "from pkg.runner import TaskRunner\n\n\n"
        "def go_run():\n"
        "    return TaskRunner()\n"
    ),
    "pkg/store2.py": (
        "def save_all(data):\n"
        "    return data\n\n\n"
        "class Store:\n"
        "    def save_all(self):\n"
        "        return 1\n\n\n"
        "def flush_all(store):\n"
        "    save_all(1)\n"
        "    return store.save_all()\n"
    ),
    "pkg/cache.py": (
        "class MemoryCache:\n"
        "    def get(self, key):\n"
        "        return key\n\n\n"
        "class DiskCache:\n"
        "    def get(self, key):\n"
        "        return key\n\n\n"
        "def lookup_value(settings):\n"
        "    return settings.get('name')\n"
    ),
    "pkg/nest.py": (
        "def builder():\n"
        "    def alpha_step():\n"
        "        return beta_step()\n"
        "    def beta_step():\n"
        "        return 1\n"
        "    return alpha_step\n\n\n"
        "def gamma_step():\n"
        "    return 2\n\n\n"
        "class Holder:\n"
        "    def run_all(self):\n"
        "        return self.gamma_step()\n"
    ),
}
RUNNER, OTHER, STORE2, CACHE = "pkg/runner.py", "pkg/other.py", "pkg/store2.py", "pkg/cache.py"
NEST = "pkg/nest.py"


@pytest.fixture(scope="module")
def reach_data(tmp_path_factory):
    """The payload build_data makes from a real scan of REACH_SAMPLES.

    @param tmp_path_factory: pytest's scratch folder maker (TempPathFactory)
    @return: the page payload (dict)
    """
    return _scan_payload(tmp_path_factory.mktemp("reach_floor"), REACH_SAMPLES)


@pytest.fixture
def reach_page(_browser, tmp_path, reach_data):
    """A fresh page over the payload of REACH_SAMPLES for each test.

    @param _browser: the shared headless browser (Browser)
    @param tmp_path: the test's scratch directory (Path)
    @param reach_data: the payload of the real scan (dict)
    @return: the open page (Page)
    """
    yield from _open_page(_browser, tmp_path, reach_data)


def test_another_files_call_to_a_class_is_credited_to_no_nested_function(reach_page, reach_data):
    """Over a real scan, another file's call to a name the file binds at module level as a class, and nests as a function, is credited to no function row: the call stays a call into the file, and no note says it is a call into these functions."""
    runner, other = _payload_node(reach_data, RUNNER), _payload_node(reach_data, OTHER)
    rows = {row["line"]: row for row in runner["fns"]}
    assert (rows[1]["kind"], rows[1]["scope"], rows[6]["scope"]) == ("class", "", "start_job"), (
        "premise: a module-level class and a nested function share the name")
    other_index = reach_data["nodes"].index(other)
    assert any(edge["s"] == other_index and edge["t"] == reach_data["nodes"].index(runner)
               and edge["k"] == "call" for edge in reach_data["edges"]), (
        "premise: the scan recorded other.py's call into runner.py")
    credited = {row["line"]: row["callers"] for row in runner["fns"] if row.get("callers")}
    assert credited == {}, f"rows credited with another file's call: {credited}"
    assert runner["unattributed"] == [[other_index, 1]]
    entry = _floor_entry(_state_at(reach_page, RUNNER, 40), RUNNER)
    assert entry is not None, "the floor did not open the centred file"
    assert entry["notes"] == [TWO_SAME_NAME_NOTE]


# the note for a call written on an object (`value.name()`) to a name the file
# defines more than once: the scan never ties such a call to this file, so it
# is matched by name only and is never said to reach one of the definitions
ONE_ON_OBJECT_NOTE = ("No line is drawn for 1 call the scan recorded in this file "
                      "to a name the file defines more than once, since a call "
                      "written on an object is matched by name only.")

# the same note over one call of each kind: a bare call, which reaches one of
# the definitions the scan cannot tell apart, and a call written on an object
ONE_OF_EACH_NOTE = ("No line is drawn for 2 calls the scan recorded in this file "
                    "to a name the file defines more than once: for 1 the scan "
                    "cannot tell which definition it reaches, and 1, written on an "
                    "object, is matched by name only.")


def _undrawn(page, file_id):
    """The floor model's counts of the calls it draws no line for, for one file.

    @param page: the open page (Page)
    @param file_id: the file asked about (str)
    @return: the model's `undrawn` counts (dict)
    """
    return page.evaluate(
        "(id) => { const d = window.__DATA__, i = d.nodes.findIndex(n => n.id === id);"
        " return new InsideView(d).floorModel(d.nodes[i], i).undrawn; }", file_id)


def test_a_call_on_an_object_to_a_shared_name_is_said_to_be_matched_by_name_only(reach_page, reach_data):
    """Over a real scan, a call written on a value the scan never resolved (a dictionary's get) to a name two classes of the file each define is counted as matched by name only, never as reaching one of the definitions."""
    cache = _payload_node(reach_data, CACHE)
    assert _shape_calls_to_a_shared_name(cache) == [(11, "get")], (
        "premise: lookup_value's body calls get, which two methods define")
    assert [call["kind"] for call in cache["shapes"]["11"]["calls"]] == ["attribute"], (
        "premise: the call is written on the settings it is given")
    undrawn = _undrawn(reach_page, CACHE)
    assert (undrawn["toSameName"], undrawn["toSameNameOnObject"]) == (0, 1)
    entry = _floor_entry(_state_at(reach_page, CACHE, 40), CACHE)
    assert entry is not None, "the floor did not open the centred file"
    assert ONE_ON_OBJECT_NOTE in entry["notes"]
    assert not [note for note in entry["notes"] if "which definition" in note], entry["notes"]


def test_a_bare_call_and_a_call_on_an_object_to_a_shared_name_are_told_apart(_browser, tmp_path):
    """One note counts a bare call to a name the file defines twice, which reaches one of the two, apart from a call written on an object, which is matched by name only."""
    data = _sample_data()
    sink = _payload_node(data, "kitchen/sink.py")
    sink["fns"][2]["kind"] = "method"
    sink["shapes"] = {"1": {"calls": [{"name": "scrub", "line": 2, "kind": "name"},
                                      {"name": "scrub", "line": 3, "kind": "attribute"}]}}
    for page in _open_page(_browser, tmp_path, data):
        entry = _floor_entry(_state_at(page, "kitchen/sink.py", 40), "kitchen/sink.py")
        assert entry is not None, "the floor did not open the centred file"
        assert ONE_OF_EACH_NOTE in entry["notes"]


def test_a_call_on_an_object_beside_a_recorded_bare_call_to_a_shared_name_is_counted(reach_page, reach_data):
    """Over a real scan, a function that calls a module-level function by its bare name, which the in-file count records, and a same-named method on the object it is given has the second call counted as matched by name only, not hidden behind the first."""
    store = _payload_node(reach_data, STORE2)
    rows = {row["line"]: row for row in store["fns"]}
    assert rows[1]["inside"] == {"sites": 1, "by": [["flush_all", 1]]}, (
        "premise: the in-file count records flush_all's bare call to save_all")
    assert [(call["name"], call["kind"]) for call in store["shapes"]["10"]["calls"]] == [
        ("save_all", "name"), ("save_all", "attribute")], (
        "premise: flush_all's body calls save_all bare and on the store")
    assert (10, 1, False) in _model_edges(reach_page, STORE2)
    undrawn = _undrawn(reach_page, STORE2)
    assert (undrawn["toSameName"], undrawn["toSameNameOnObject"]) == (0, 1)
    entry = _floor_entry(_state_at(reach_page, STORE2, 40), STORE2)
    assert entry is not None, "the floor did not open the centred file"
    assert ONE_ON_OBJECT_NOTE in entry["notes"]


def test_the_measured_zero_is_not_said_over_a_call_on_an_object_to_a_shared_name(_browser, tmp_path):
    """A counted file of traced functions whose only call is written on an object to a name the file defines twice keeps no measured-zero sentence and counts the call as matched by name only."""
    data = _sample_data()
    sink = _payload_node(data, "kitchen/sink.py")
    sink["fns"][0]["inside"] = {"sites": 0}
    sink["fns"][2]["kind"] = "method"
    sink["shapes"] = {"1": {"calls": [{"name": "scrub", "line": 3, "kind": "attribute"}]}}
    for page in _open_page(_browser, tmp_path, data):
        entry = _floor_entry(_state_at(page, "kitchen/sink.py", 40), "kitchen/sink.py")
        assert entry is not None, "the floor did not open the centred file"
        assert entry["edges"] == [] and all(node["mark"] in (None, "same name as line 5")
                                            for node in entry["nodes"])
        assert entry["sentence"] is None
        assert entry["notes"] == [ONE_ON_OBJECT_NOTE]


# the Library's caller sentence for a function no file's call was recorded
# into, whose in-file count was taken at zero: both halves at once
LIBRARY_NO_CALL_AT_ALL = ("No call to it was recorded — not from another file, and "
                          "not from inside this one.")

# the same sentence's other-files half alone, for a row whose in-file calls
# the count could not see
LIBRARY_NO_OTHER_FILE = "No other file's call to it was recorded."

# the Library's caller sentence for a function whose name the file defines more
# than once, which the in-file count cannot tie a call to
LIBRARY_SHARED_NAME_NOT_COUNTED = (
    "No other file's call to it was recorded, and calls inside this file to a "
    "name it defines more than once are not counted.")


def _library_entry(data, file_id, line):
    """The words the Library's file page shows for one function.

    @param data: the page payload (dict)
    @param file_id: the file the page opens (str)
    @param line: the function's definition line (int)
    @return: the entry's visible text (str)
    """
    rendered = _library_render(data, [("openFile", file_id)])
    return _strip_library_tags(_library_fn_entry(rendered, line))


def _bare_calls_to(node, name):
    """The call sites a node's function shapes write to one name by the bare name.

    @param node: one file's payload node (dict)
    @param name: the called name (str)
    @return: (calling line, call line) per call site, sorted (list of tuple)
    """
    return sorted((int(line), call["line"])
                  for line, shape in (node.get("shapes") or {}).items()
                  for call in shape.get("calls") or []
                  if call["name"] == name and call["kind"] == "name")


@pytest.mark.parametrize("file_id, line", [(COMPAT, 4), (TWINS, 2)])
def test_the_library_says_calls_to_a_shared_name_are_not_counted_where_the_file_writes_them(
        review_data, file_id, line):
    """Over a real scan, a function whose name the file defines twice (a try/except pair, two nested helpers), with its in-file count at zero while the file's bodies call that name, is never said on the Library page to have no call from inside its file: the page says the calls to a name defined more than once are not counted."""
    node = _payload_node(review_data, file_id)
    row = next(row for row in node["fns"] if row["line"] == line)
    assert (row["inside"], len(row["same_name_lines"]), row["callers"]) == ({"sites": 0}, 2, []), (
        "premise: a two-definition name counted at zero, called from no other file")
    assert _bare_calls_to(node, row["name"]), "premise: the file's bodies call the name"
    entry = _library_entry(review_data, file_id, line)
    assert "not from inside this one" not in entry
    assert LIBRARY_SHARED_NAME_NOT_COUNTED in entry


def test_the_library_never_says_no_call_from_inside_over_a_nested_function_the_file_calls(reach_data):
    """Over a real scan, a function nested in another and called by its sibling, which the in-file count never sees, is never said on the Library page to have no call from inside its file; a function nothing calls still is."""
    node = _payload_node(reach_data, NEST)
    rows = {row["name"]: row for row in node["fns"]}
    assert (rows["beta_step"]["scope"], rows["beta_step"]["inside"]) == ("builder", {"sites": 0}), (
        "premise: a nested function counted at zero")
    assert _bare_calls_to(node, "beta_step") == [(2, 3)], "premise: alpha_step's body calls it"
    entry = _library_entry(reach_data, NEST, rows["beta_step"]["line"])
    assert "not from inside this one" not in entry
    assert LIBRARY_NO_OTHER_FILE in entry
    assert LIBRARY_NO_CALL_AT_ALL in _library_entry(reach_data, NEST, rows["builder"]["line"])


def test_a_call_on_an_object_does_not_withdraw_the_librarys_zero_from_inside(reach_data):
    """Over a real scan, a module-level function the in-file count holds at zero, whose name a method calls only on its own object, keeps the Library's sentence that no call was recorded from another file or from inside this one: a call on an object never reaches it."""
    node = _payload_node(reach_data, NEST)
    rows = {row["name"]: row for row in node["fns"]}
    assert (rows["gamma_step"]["scope"], rows["gamma_step"]["inside"]) == ("", {"sites": 0}), (
        "premise: a module-level function counted at zero")
    assert [call["kind"] for shape in node["shapes"].values() for call in shape.get("calls") or []
            if call["name"] == "gamma_step"] == ["attribute"], (
        "premise: the one call to the name is written on an object")
    assert LIBRARY_NO_CALL_AT_ALL in _library_entry(reach_data, NEST, rows["gamma_step"]["line"])
