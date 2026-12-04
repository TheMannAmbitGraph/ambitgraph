"""The Library file page's function floor, pinned against library.js run for
real in node over the real payload build_data writes for this file's own
fixture scan.

Every test drives the shipped LibraryView through its public surface
(openFile / openCategory / home / a real click on the markup it rendered)
and reads what it actually wrote to the DOM, scoped to one function's own
markup element wherever the assertion is about one function's sentences,
never a hand-built payload and never a string search over library.js's
source. The one payload not read straight from a fresh scan is the
older-engine copy: a real run's own output directory, copied, with
edges.json's calls rows missing the per-symbol site tally that a newer
engine always records.
"""
import html as _html
import json
import re
import shutil
from html.parser import HTMLParser
from pathlib import Path

import pytest

import jsexec
from ambitgraph import omniscient_next
from ambitgraph.config import ScanConfig
from ambitgraph.pipeline import advance


# ===========================================================================
# the fixture repository: every state the tests below require, in
# one small scan so a single real build_data run carries them all
# ===========================================================================

_FIXTURE_FILES = {
    # empty: a file with no definitions at all
    "pkg/__init__.py": "",
    # helper: documented, called from two files, one of them twice.
    # solo: undocumented, called from nowhere -- a real zero.
    # singly_called: called from exactly one file, exactly once.
    "pkg/util.py": (
        'def helper(x):\n'
        '    """Add one."""\n'
        '    return x + 1\n\n\n'
        'def solo():\n'
        '    return 0\n\n\n'
        'def singly_called():\n'
        '    return 5\n'
    ),
    # calls helper twice and runner once, so helper's two callers carry
    # different site counts (app.py x2, cli.py x1)
    "pkg/app.py": (
        "from pkg.util import helper\n"
        "from pkg.redef import runner\n\n\n"
        "def main():\n"
        "    helper(1)\n"
        "    helper(2)\n"
        "    runner()\n"
    ),
    "pkg/cli.py": (
        "from pkg.util import helper\n"
        "from pkg.redef import runner\n\n\n"
        "def entry():\n"
        "    helper(3)\n"
        "    runner()\n"
    ),
    # the one and only caller of singly_called
    "pkg/single_caller.py": (
        "from pkg.util import singly_called\n\n\n"
        "def use():\n"
        "    singly_called()\n"
    ),
    # twin: the same name defined in two Python files, called by a third
    "pkg/one.py": "def twin():\n    return 1\n",
    "pkg/two.py": "def twin():\n    return 2\n",
    "pkg/three.py": (
        "from pkg.one import twin\n\n\n"
        "def entry():\n"
        "    twin()\n"
    ),
    # runner: the same name defined twice in one file, called from elsewhere
    "pkg/redef.py": (
        "def runner():\n"
        "    return 1\n\n\n"
        "def runner():\n"
        "    return 2\n"
    ),
    # add: a name shorter than the engine's shortest traced call name, so
    # its call from short_user.py is never traced in any lane
    "pkg/short.py": "def add(a, b):\n    return a + b\n",
    "pkg/short_user.py": (
        "from pkg.short import add\n\n\n"
        "def compute():\n"
        "    return add(1, 2)\n"
    ),
    # an async def beside a plain one, both LISTED: every def at any depth is a symbol row, so the
    # call from aio_user.py matches fetch_data and is attributed to it. The pair is kept as ordinary
    # corpus for the nodes around it: removing these files would shift every node index this
    # fixture's other tests rely on.
    "pkg/aio.py": (
        "async def fetch_data():\n"
        "    return 1\n\n\n"
        "def ready_flag():\n"
        "    return True\n"
    ),
    "pkg/aio_user.py": (
        "from pkg.aio import fetch_data\n\n\n"
        "def start_fetch():\n"
        "    return fetch_data()\n"
    ),
    # quietly: defined twice in one file and called from nowhere, so the
    # same-name group has no callers to split
    "pkg/redef_quiet.py": (
        "def quietly():\n"
        "    return 1\n\n\n"
        "def quietly():\n"
        "    return 2\n"
    ),
    # THE FILE'S NAME DOES NOT DESCRIBE IT AND IS KEPT ONLY TO HOLD NODE INDICES STEADY: the file
    # HAS one definition (an async def, listed like any other def), and renaming it would move
    # every index derived from this corpus.
    "pkg/aio_only.py": "async def gather_all():\n    return 1\n",
    "pkg/aio_only_user.py": (
        "from pkg.aio_only import gather_all\n\n\n"
        "def begin():\n"
        "    return gather_all()\n"
    ),
    # worker is used twice inside its own file and never from outside, so
    # its entry carries the inside-use line beside a real cross-file zero
    "pkg/internal.py": (
        "def worker(x):\n"
        "    return x + 1\n\n\n"
        "def drive():\n"
        "    return worker(1) + worker(2)\n"
    ),
    # a file the engine's own taxonomy calls a test, so its node carries
    # test_note and its rows drop the per-row zero sentence
    "tests/test_thing.py": (
        "def test_one():\n"
        "    assert True\n\n\n"
        "def test_two():\n"
        "    assert True\n"
    ),
    # a JavaScript class whose method the engine never traces as a call
    # target: the row comes back untraced by KIND
    "web/widget.js": (
        "class Widget {\n"
        "  repaint() {\n"
        "    return 1;\n"
        "  }\n"
        "}\n"
    ),
    # a class, so this node's others list is non-empty; its stem ("model")
    # also lands it in its own family, alone, which the FUNCTIONS stat test relies on
    "pkg/model.py": (
        "class Widget:\n"
        "    def paint(self):\n"
        "        return 1\n"
    ),
    # popular: called from ten separate files, so its caller list is
    # longer than the page's eight-caller fold. nine: called from nine of
    # those same ten, one short of the fold -- the singular "and 1 more
    # file" case beside popular's plural "and 2 more files"
    "pkg/core.py": (
        "def popular():\n    return 1\n\n\n"
        "def nine():\n    return 1\n"
    ),
    # backtick_fn's docstring and BacktickThing's carry both a single- and
    # a double-backtick span, so one fixture covers a function row and an
    # "also defined here" row for the inline-code-span render
    "pkg/inline_code.py": (
        'def backtick_fn(x):\n'
        '    """Wraps `single` and ``double`` spans as code."""\n'
        '    return x\n\n\n'
        'class BacktickThing:\n'
        '    """Holds `single` and ``double`` spans too."""\n'
        '    pass\n'
    ),
    # a shell file: a language with no call lane in this scan
    "tool/main.sh": (
        "#!/bin/sh\n\n"
        "Hello() {\n"
        "  echo hi\n"
        "}\n"
    ),
    # called_from_twins: called from two files that share one basename
    # (worker.py) in different folders, so their labels must distinguish
    # them by their folder rather than by the bare filename
    "pkg/labeled/target.py": "def called_from_twins():\n    return 1\n",
    "pkg/east/worker.py": (
        "from pkg.labeled.target import called_from_twins\n\n\n"
        "def use():\n"
        "    called_from_twins()\n"
    ),
    "pkg/west/worker.py": (
        "from pkg.labeled.target import called_from_twins\n\n\n"
        "def use():\n"
        "    called_from_twins()\n"
    ),
    # Gadget: defined once per package (an ambiguous name in its pool), but
    # Main.java imports a.Gadget by its exact package path, so the scan's
    # exact tier can still bind that one call despite the ambiguity
    "java/a/Gadget.java": "package a;\n\npublic class Gadget {\n}\n",
    "java/b/Gadget.java": "package b;\n\npublic class Gadget {\n}\n",
    "java/c/Main.java": (
        "package c;\n\n"
        "import a.Gadget;\n\n"
        "class Main {\n"
        "    void m() {\n"
        "        new Gadget();\n"
        "    }\n"
        "}\n"
    ),
}
# ten distinct callers of popular(), zero-padded so their alphabetical
# order already matches their numeric order (caller01 .. caller10); the
# first nine of them also call nine(), so nine() is called from exactly
# nine files while popular() is called from all ten
for _i in range(1, 11):
    _also_calls_nine = _i <= 9
    _import_line = "from pkg.core import popular"
    if _also_calls_nine:
        _import_line += ", nine"
    _body = "def use():\n    popular()\n"
    if _also_calls_nine:
        _body += "    nine()\n"
    _FIXTURE_FILES["pkg/caller{:02d}.py".format(_i)] = (
        _import_line + "\n\n\n" + _body)


@pytest.fixture
def floor_repo(tmp_path):
    """Writes the fixture repository above to disk under tmp_path and
    returns its root, ready for a real scan."""
    repo = tmp_path / "repo"
    for relative_path, text in _FIXTURE_FILES.items():
        target = repo / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return repo


@pytest.fixture
def floor_out(tmp_path, floor_repo, no_git):
    """Scans the fixture repository through the real pipeline entry point
    and returns the run directory build_data reads."""
    out = tmp_path / "out"
    advance(floor_repo, ScanConfig(), out)
    return out


@pytest.fixture
def payload(floor_out):
    """The real page payload, built by the real payload builder over the
    real scan output -- never a hand-built dict."""
    return omniscient_next.build_data(str(floor_out))


# ===========================================================================
# payload lookup helpers
# ===========================================================================

def _index(data):
    """Maps every node's file id to its position in data['nodes']."""
    # one pass over the node list, id -> position
    return {node["id"]: position for position, node in enumerate(data["nodes"])}


def _node(data, uid):
    """The payload node for one file id."""
    return data["nodes"][_index(data)[uid]]


def _fn(data, uid, name):
    """The first row named `name` in file `uid`'s function list."""
    return next(row for row in _node(data, uid)["fns"] if row["name"] == name)


# ===========================================================================
# the node harness: runs the REAL library.js source in node, driven only
# through LibraryView's public surface
# ===========================================================================

def _node_script(js_source, actions):
    """Builds the node program: the real library.js source, a stub
    container recording its one click handler, the given actions replayed
    in order against a freshly constructed LibraryView, then one JSON
    line printing the container's final innerHTML."""
    lines = [js_source, ""]
    # the stub DOM container LibraryView's constructor wires its one click
    # listener onto -- addEventListener only ever stores that handler
    lines.append(
        'var container = { innerHTML: "", _handler: null, '
        "addEventListener: function(kind, fn) { this._handler = fn; } };"
    )
    lines.append("var view = new LibraryView(container, PAYLOAD);")
    for action in actions:
        kind = action[0]
        if kind == "openFile":
            # openFile takes the file's id string, not its node index
            lines.append("view.openFile({});".format(json.dumps(action[1])))
        elif kind == "openCategory":
            lines.append("view.openCategory({});".format(json.dumps(action[1])))
        elif kind == "home":
            lines.append("view.home();")
        elif kind == "click":
            # a fake DOM click: target.closest(selector) answers with an
            # object whose getAttribute("data-lb") returns the exact
            # attribute value found on the page's own rendered markup --
            # this is how a real click reaches _click's data-lb parsing
            lines.append(
                "container._handler({{ target: {{ closest: function(sel) "
                "{{ return {{ getAttribute: function(name) {{ return {}; "
                "}} }}; }} }} }});".format(json.dumps(action[1]))
            )
        else:
            raise AssertionError("unknown harness action: {!r}".format(kind))
    lines.append('console.log(JSON.stringify({ html: container.innerHTML }));')
    return "\n".join(lines)


def _render(payload_data, actions):
    """Runs the real library.js in node against `payload_data`, replays
    `actions` on a fresh LibraryView, and returns the raw rendered
    innerHTML after the last action. Skips when this machine has no node
    binary, rather than failing the suite over an environment gap."""
    if not jsexec.NODE:
        pytest.skip("node not available")
    # ⛔ THE SERVED PREFIX, REQUESTED FROM THE PRODUCER. library.js asks
    # paths.js where a file lives and calls the shared escaper that escape.js
    # declares; a hand-named pair builds a script with a name used before it
    # exists, and every render here then dies on `escMarkup is not defined` --
    # a red carrying the harness's reason under the subject's name.
    #
    # Asking for the subject plus its dependencies also keeps the harness
    # correct on a tree that does not serve one of them yet: the helper skips
    # a dep the producer does not list, so the render happens without it and
    # the PIN fails on what it drew rather than on a missing file.
    # ⚠ charts.js IS A DEPENDENCY: library.js draws charts whose legend lives in
    # charts.js, so a harness without it fails with `CodeCharts is not defined`.
    # A deps tuple written by hand cannot keep up with that — see the note on
    # served_source about who declares WHICH dependencies.
    # objectcard.js draws the object card and the made-of line under a
    # definition, and measures their text with graph.js's textW/fit.
    js_source = jsexec.served_source(
        omniscient_next._DIR, "library.js",
        deps=("escape.js", "paths.js", "charts.js", "graph.js", "objectcard.js"))
    script = _node_script(js_source, actions)
    # jsexec.node_eval defines the PAYLOAD global itself and runs the
    # script from a temp file, the same way the rest of the harness's
    # node-backed tests already do
    result = jsexec.node_eval(script, payload_data)
    return result["html"]


def _strip_tags(raw_html):
    """The page's rendered TEXT: every tag becomes a single space (so two
    adjacent elements' text never fuses into one word), then HTML
    entities are unescaped -- what a reader actually sees."""
    # each tag, however it is spelled, collapses to one separating space
    no_tags = re.sub(r"<[^>]+>", " ", raw_html)
    return _html.unescape(no_tags)


# ===========================================================================
# entry scoping: every markup hook the page contract promises (data-fn on
# a function entry, data-def on an "also defined here" entry) narrowed to
# that one element's own markup, never a window of surrounding page text
# ===========================================================================

# self-closing HTML elements: a depth tracker must never wait for a
# closing tag that this kind of element will never emit
_VOID_ELEMENTS = frozenset({
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
})


class _EntryScopeParser(HTMLParser):
    """Captures the exact markup of the one element whose start tag
    carries `marker_attr="target_value"`, from that start tag down to its
    own matching end tag, by tracking nesting depth and ignoring every
    other element on the page."""

    def __init__(self, marker_attr, target_value):
        super().__init__(convert_charrefs=True)
        self.marker_attr = marker_attr
        self.target_value = target_value
        self._depth = 0     # nesting depth once inside the target element
        self._done = False  # the target element's own end tag was reached
        self.chunks = []    # raw markup collected while inside the element

    def _rebuild_start_tag(self, tag, attrs):
        """Reassembles one start tag's markup from the parser's own parsed
        attribute pairs, so the captured fragment stays valid html a
        caller can re-scan, for example for a nested data-lb attribute."""
        pieces = ["<", tag]
        for name, value in attrs:
            if value is None:
                pieces.append(" " + name)
            else:
                # only the quote that would close the attribute early
                # needs re-escaping; the parser already unescaped the rest
                pieces.append(' {}="{}"'.format(name, value.replace('"', "&quot;")))
        pieces.append(">")
        return "".join(pieces)

    def _handle_open(self, tag, attrs, self_closing):
        """One entry point for a normal start tag and a self-closing one:
        while outside the target element it only ever looks for the
        marker attribute; once inside, every nested tag is captured and,
        unless it is void or self-closing, deepens the nesting."""
        if self._done:
            return
        if self._depth == 0:
            # not yet inside the target: only ITS OWN start tag, carrying
            # the marker attribute, may begin capture
            attrs_by_name = dict(attrs)
            if attrs_by_name.get(self.marker_attr) == self.target_value:
                self.chunks.append(self._rebuild_start_tag(tag, attrs))
                if self_closing or tag in _VOID_ELEMENTS:
                    self._done = True
                else:
                    self._depth = 1
            return
        self.chunks.append(self._rebuild_start_tag(tag, attrs))
        if not self_closing and tag not in _VOID_ELEMENTS:
            self._depth += 1

    def handle_starttag(self, tag, attrs):
        self._handle_open(tag, attrs, False)

    def handle_startendtag(self, tag, attrs):
        self._handle_open(tag, attrs, True)

    def handle_endtag(self, tag):
        if self._depth == 0 or self._done:
            return
        self._depth -= 1
        self.chunks.append("</{}>".format(tag))
        if self._depth == 0:
            self._done = True

    def handle_data(self, data):
        if self._depth > 0 and not self._done:
            self.chunks.append(data)


def _entry_html(raw_html, marker_attr, value):
    """Returns the exact rendered markup of the one element in `raw_html`
    whose start tag carries `marker_attr="value"` (for example
    data-fn="82"), scoped from that tag to its own closing tag. Every test
    that reads one function's or one definition's own sentences reads
    them through this -- and through `_strip_tags` on top of it when only
    the visible words matter -- never through a window of page text."""
    parser = _EntryScopeParser(marker_attr, str(value))
    parser.feed(raw_html)
    parser.close()
    assert parser.chunks, "no element found with {}={!r}".format(
        marker_attr, str(value))
    return "".join(parser.chunks)


def _fn_entry(raw_html, line):
    """The exact markup of the function entry at source `line`, found by
    its data-fn hook."""
    return _entry_html(raw_html, "data-fn", line)


def _last_data_lb_before(raw_html, marker):
    """The nearest data-lb="..." attribute value appearing before `marker`
    in the RAW rendered html -- the exact click token the page produced
    for whatever control sits next to that text."""
    position = raw_html.index(marker)
    preceding = raw_html[:position]
    # every data-lb attribute seen before the marker, closest one last
    attributes = re.findall(r'data-lb="([^"]*)"', preceding)
    assert attributes, "no data-lb attribute found before {!r}".format(marker)
    return attributes[-1]


def _strip_js_comments(source):
    """Drops '//' line comments and '/* */' block comments from JS source
    while leaving quoted string and template-literal contents untouched,
    so a phrase that only appears inside a comment reads as absent while
    the same phrase inside a real string still counts as present."""
    out = []
    i, length = 0, len(source)
    open_quote = None  # the quote character currently open, or None
    while i < length:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < length else ""
        if open_quote:
            out.append(ch)
            if ch == "\\" and i + 1 < length:
                # an escaped character can never close the string early
                out.append(nxt)
                i += 2
                continue
            if ch == open_quote:
                open_quote = None
            i += 1
            continue
        if ch in ("'", '"', "`"):
            open_quote = ch
            out.append(ch)
            i += 1
            continue
        if ch == "/" and nxt == "/":
            # a line comment: skip to (not past) the newline
            newline_at = source.find("\n", i)
            i = newline_at if newline_at != -1 else length
            continue
        if ch == "/" and nxt == "*":
            # a block comment: skip past its closing */
            end_at = source.find("*/", i + 2)
            i = end_at + 2 if end_at != -1 else length
            continue
        out.append(ch)
        i += 1
    return "".join(out)


# ===========================================================================
# harness controls
# ===========================================================================

def test_control_the_harness_sees_the_real_module(payload):
    """Sanity check for the harness itself: opening a file through the
    real LibraryView prints that file's own label somewhere on its page,
    proving the node harness actually executed library.js rather than
    silently no-opping."""
    uid = "pkg/util.py"
    rendered = _render(payload, [("openFile", uid)])
    text = _strip_tags(rendered)
    assert _node(payload, uid)["label"] in text


def test_which_copy_ambitgraph_omniscient_next_is_this_worktrees_own():
    """Proves this suite imported the ambitgraph.omniscient_next package
    that lives in THIS checkout, not a stray copy found earlier on
    sys.path."""
    worktree_root = Path(__file__).resolve().parents[1]
    module_path = Path(omniscient_next.__file__).resolve()
    assert worktree_root in module_path.parents


# ===========================================================================
# function rows in source order
# ===========================================================================

def test_a_file_page_lists_every_function_with_its_signature_and_line_in_source_order(
        payload):
    """util.py's page lists each function in source order. Each row's
    signature and line are read from that function's OWN entry, found by
    its data-fn hook; the ordering itself is a page-level fact, read from
    where each hook sits in the raw markup, never from page text."""
    uid = "pkg/util.py"
    node = _node(payload, uid)
    rendered = _render(payload, [("openFile", uid)])
    positions = []
    for row in node["fns"]:
        entry_text = _strip_tags(_fn_entry(rendered, row["line"]))
        assert row["sig"] in entry_text, "{!r} missing from its own entry".format(
            row["sig"])
        assert "line {}".format(row["line"]) in entry_text
        # this row's own hook, wherever it sits in the raw markup
        positions.append(rendered.index('data-fn="{}"'.format(row["line"])))
    # the payload's own order is source order; the page must not reorder it
    assert positions == sorted(positions)


# ===========================================================================
# docstrings and the documented figure
# ===========================================================================

def test_a_function_shows_its_own_words_when_the_code_wrote_some_and_nothing_when_it_wrote_none(
        payload):
    """helper's docstring prints inside helper's own entry; solo wrote no
    docstring, so solo's entry carries none of its own. The heading's own
    summary line -- a page-level fact -- counts both figures straight
    from the rows it renders, worded so no verb has to agree with a
    number."""
    uid = "pkg/util.py"
    node = _node(payload, uid)
    helper = next(row for row in node["fns"] if row["name"] == "helper")
    solo = next(row for row in node["fns"] if row["name"] == "solo")
    rendered = _render(payload, [("openFile", uid)])
    helper_text = _strip_tags(_fn_entry(rendered, helper["line"]))
    assert helper["doc"] and helper["doc"] in helper_text
    assert solo["doc"] == ""
    text = _strip_tags(rendered)
    # Each section states a LABELLED FIGURE carrying its own population,
    # "Documented K of N".
    #
    # The assertion is on the ARITHMETIC rather than on one string, and that is
    # deliberate: the figures are drawn PER FAMILY, so a file-wide sentence
    # exists nowhere on the page, and a test that rebuilt the page's grouping to
    # predict each line would be a second copy of the grouping — green whenever
    # it drifted the same way. Summing what the page drew and reconciling it
    # against the rows the payload holds checks what _familyFigures promises:
    # that a reader can reconcile a section against the source.
    documented = [(int(k), int(n)) for k, n in
                  re.findall(r"Documented (\d+) of (\d+)", text)]
    assert documented, (
        "the page states no documented figure at all: %r" % (text[:300],))
    with_words = sum(1 for row in node["fns"] if row.get("doc"))
    rows_drawn = len(node["fns"]) + len(node.get("others") or [])
    assert sum(k for k, _ in documented) == with_words, (
        "the documented figures the page drew (%r) do not sum to the %d rows "
        "carrying their own words" % (documented, with_words))
    assert sum(n for _, n in documented) == rows_drawn, (
        "the populations the page drew (%r) do not sum to the %d rows it "
        "renders, so a reader cannot reconcile a section against the source"
        % (documented, rows_drawn))


# ===========================================================================
# callers named with their site counts
# ===========================================================================

def test_a_called_function_names_every_calling_file_with_its_site_count_most_sites_first(
        payload):
    """helper is called from two files; its OWN entry states the file and
    site totals, then names each calling file by its distinguishing label
    with its own site count, each appearing after the last in the
    payload's own order."""
    uid = "pkg/util.py"
    helper = _fn(payload, uid, "helper")
    callers = helper["callers"]
    assert len(callers) == 2, callers  # the fixture's own premise
    rendered = _render(payload, [("openFile", uid)])
    entry_text = _strip_tags(_fn_entry(rendered, helper["line"]))
    assert "Called from {} files".format(len(callers)) in entry_text
    assert "{} sites:".format(helper["sites"]) in entry_text
    caller_line_at = entry_text.index("Called from {} files".format(len(callers)))
    # everything from the caller-line opener to the end of this one entry
    caller_region = entry_text[caller_line_at:]
    last_position = -1
    for caller_index, sites in callers:
        label = payload["nodes"][caller_index]["label"]
        # the label followed, within a short stretch, by its own site
        # count -- tolerant of the exact punctuation between them
        found = re.search(
            r"{}\D{{0,6}}{}\b".format(re.escape(label), sites),
            caller_region)
        assert found, "{} with its {} site count missing".format(label, sites)
        assert found.start() > last_position, "callers out of payload order"
        last_position = found.start()


# ===========================================================================
# a real zero: the calls-not-recorded sentence
# ===========================================================================

def test_a_function_no_other_file_calls_says_exactly_that_and_never_says_unused(
        payload):
    """solo has a real empty caller list and no ambiguity: its OWN entry
    prints the calls-not-recorded sentence verbatim, and the word
    'unused' never appears anywhere on the page (a page-level fact)."""
    uid = "pkg/util.py"
    solo = _fn(payload, uid, "solo")
    assert solo["callers"] == []
    assert "ambiguous_definers" not in solo
    rendered = _render(payload, [("openFile", uid)])
    entry_text = _strip_tags(_fn_entry(rendered, solo["line"]))
    # which zero sentence is correct depends on what the run measured: a row
    # counted at zero INSIDE its file too states both halves at once, while
    # the other-files wording stays right for a row never counted inside at
    # all. Either way the entry prints one of them verbatim rather than
    # composing its own
    if solo.get("inside", {}).get("sites") == 0:
        assert ("No call to it was recorded — not from another file, and "
                "not from inside this one.") in entry_text
    else:
        assert "No other file's call to it was recorded." in entry_text
    page_text = _strip_tags(rendered)
    assert "unused" not in page_text.lower()


# ===========================================================================
# a language with no call lane
# ===========================================================================

def test_a_file_in_a_language_with_no_call_reading_says_so_once_and_no_entry_claims_a_caller_count(
        payload):
    """main.sh's node carries fn_note and no callers key on its one
    function row; its page -- a page-level fact -- prints the note once
    and no entry states a caller count. A call-lane file's page carries
    neither the note nor the note's own text."""
    sh_uid = "tool/main.sh"
    sh_node = _node(payload, sh_uid)
    assert "fn_note" in sh_node
    assert "callers" not in sh_node["fns"][0]
    sh_text = _strip_tags(_render(payload, [("openFile", sh_uid)]))
    assert sh_text.count(sh_node["fn_note"]) == 1
    assert "Called from" not in sh_text

    py_uid = "pkg/util.py"
    assert "fn_note" not in _node(payload, py_uid)
    py_text = _strip_tags(_render(payload, [("openFile", py_uid)]))
    assert sh_node["fn_note"] not in py_text


# ===========================================================================
# an ambiguous name
# ===========================================================================

def test_a_name_several_files_define_says_so_and_still_shows_any_caller_the_scan_did_link(
        payload):
    """twin is defined by one.py and two.py: both rows carry the same
    ambiguous_definers count, and each row's OWN entry states the
    ambiguity while still showing any caller the scan actually managed to
    link."""
    for uid in ("pkg/one.py", "pkg/two.py"):
        twin = _fn(payload, uid, "twin")
        assert twin["ambiguous_definers"] == 2
        rendered = _render(payload, [("openFile", uid)])
        entry_text = _strip_tags(_fn_entry(rendered, twin["line"]))
        assert "Its name is defined in {} files".format(
            twin["ambiguous_definers"]) in entry_text
        callers = twin.get("callers") or []
        if callers:
            # the file count's noun agrees with it: "1 file", "2 files"
            files = "{} file{}".format(len(callers), "" if len(callers) == 1 else "s")
            assert "Called from {}".format(files) in entry_text
            # the linked callers print before the ambiguity sentence
            assert (entry_text.index("Called from")
                    < entry_text.index("Its name is defined in"))


def test_a_name_several_files_define_still_shows_a_caller_the_scan_could_link_through_an_exact_import(
        payload):
    """Java's Gadget: defined once in package a and once in package b (an
    ambiguous name in its pool), but Main.java imports a.Gadget by its exact
    package path, so the scan's exact tier can still bind that one call
    despite the ambiguity. The premise is checked first, with its own
    message, so a payload that cannot meet it is never misread as a page
    defect; only once it holds does the entry's own ordering (the
    caller line before the ambiguity sentence) get checked."""
    uid = "java/a/Gadget.java"
    node = _node(payload, uid)
    # never a bare index: a payload with no fns key yet must fail here as
    # a stated premise, not as an unrelated KeyError
    fns = node.get("fns", [])
    foo_rows = [row for row in fns if row["name"] == "Gadget"]
    assert foo_rows, (
        "premise: {}'s payload carries no Gadget row in fns -- sentence 6's "
        "linked-despite-ambiguous Java case cannot be exercised".format(uid))
    foo = foo_rows[0]
    assert foo.get("ambiguous_definers") == 2, (
        "premise: {}'s Gadget row does not carry ambiguous_definers == 2 "
        "(got {!r})".format(uid, foo.get("ambiguous_definers")))
    assert foo.get("callers"), (
        "premise: {}'s Gadget row carries no callers -- the real payload did "
        "not link Main.java's import-qualified call, so this case's "
        "premise does not hold".format(uid))
    rendered = _render(payload, [("openFile", uid)])
    # read through the DEFINITION's anchor: Gadget is a class, and an entry's
    # shape follows its kind, so it is drawn as a definition however it came
    # to be listed. Its caller sentences are the same ones a function's entry
    # carries -- both are built by the shared caller block -- so the ordering
    # claim below is unchanged by which builder drew the entry
    entry_text = _strip_tags(_entry_html(rendered, "data-def", foo["line"]))
    called_at = entry_text.index("Called from")
    ambiguous_at = entry_text.index("Its name is defined in 2 files")
    assert called_at < ambiguous_at, (
        "the Called-from line must appear before the ambiguity sentence")


# ===========================================================================
# a name defined twice in one file
# ===========================================================================

def test_a_name_defined_twice_in_one_file_shows_its_callers_once_and_points_the_other_line_to_it(
        payload):
    """redef.py defines runner twice; both rows share the group's ascending
    line list. The first line's OWN entry states the caller count once;
    every later line's OWN entry instead points back to the first, and
    carries neither the caller-count sentence nor a second pointer."""
    uid = "pkg/redef.py"
    node = _node(payload, uid)
    rows = [row for row in node["fns"] if row["name"] == "runner"]
    assert len(rows) == 2
    # the group's designated row carries the lines; every later row carries
    # only its pointer back, so one relationship is counted once
    designated = next(row for row in rows if "same_name_lines" in row)
    lines = designated["same_name_lines"]
    assert lines == sorted(row["line"] for row in rows)
    for row in rows:
        if row is not designated:
            assert row["same_name_of"] == lines[0]
            assert "callers" not in row
    rendered = _render(payload, [("openFile", uid)])
    first_entry = _strip_tags(_fn_entry(rendered, lines[0]))
    second_entry = _strip_tags(_fn_entry(rendered, lines[1]))
    assert first_entry.count("the scan cannot tell which.") == 1
    assert second_entry.count("the scan cannot tell which.") == 0
    assert first_entry.count("Same name as line") == 0
    assert second_entry.count("Same name as line") == 1
    assert "Same name as line {}".format(lines[0]) in second_entry


# ===========================================================================
# every row's signature, exactly once
# ===========================================================================

def test_every_symbol_the_header_counts_appears_on_the_page_exactly_once(
        payload):
    """model.py's class sits in others and its method in fns; opening its
    page renders every one of those rows' signatures exactly once, and
    together they account for the header's own symbol count -- a
    page-wide accounting fact, not one function's own sentence."""
    uid = "pkg/model.py"
    node = _node(payload, uid)
    assert len(node["fns"]) + len(node["others"]) == node["sy"]
    text = _strip_tags(_render(payload, [("openFile", uid)]))
    for row in node["fns"] + node["others"]:
        assert text.count(row["sig"]) == 1, "{!r} did not render exactly once".format(
            row["sig"])


# ===========================================================================
# the caller fold
# ===========================================================================

def test_a_long_caller_list_says_how_many_it_is_not_showing_and_shows_them_when_asked(
        payload):
    """popular is called from ten files: its OWN entry names how many it
    is not showing (plural), and clicking that entry's own control --
    found within that same entry's markup -- reveals the rest, all still
    scoped to popular's own entry. nine is called from exactly nine of
    those same ten files, one short of the fold, so its entry reads the
    singular 'and 1 more file'."""
    uid = "pkg/core.py"
    popular = _fn(payload, uid, "popular")
    callers = popular["callers"]
    assert len(callers) == 10, callers  # the fixture's own premise
    hidden = len(callers) - 8
    rendered = _render(payload, [("openFile", uid)])
    popular_entry_raw = _fn_entry(rendered, popular["line"])
    popular_entry_text = _strip_tags(popular_entry_raw)
    more_marker = "and {} more files".format(hidden)
    assert more_marker in popular_entry_text

    # the caller labels the payload placed past the eighth position
    hidden_labels = [payload["nodes"][index]["label"]
                      for index, _sites in callers[8:]]
    assert any(label not in popular_entry_text for label in hidden_labels), (
        "at least one hidden caller must not show before the click")

    click_target = _last_data_lb_before(popular_entry_raw, "more files")
    expanded = _render(payload, [("openFile", uid), ("click", click_target)])
    expanded_entry_text = _strip_tags(_fn_entry(expanded, popular["line"]))
    for label in hidden_labels:
        assert label in expanded_entry_text, "{} still hidden after the click".format(
            label)

    nine = _fn(payload, uid, "nine")
    nine_callers = nine["callers"]
    assert len(nine_callers) == 9, nine_callers  # the fixture's own premise
    nine_entry_text = _strip_tags(_fn_entry(rendered, nine["line"]))
    assert "and 1 more file" in nine_entry_text


# ===========================================================================
# the FUNCTIONS stat
# ===========================================================================

def test_the_kind_board_counts_functions_under_the_word_functions(payload):
    """The category page's FUNCTIONS stat counts the family's CALLABLES.

    Three numbers are in play here and they are all different, which is the
    only reason the word on the stat carries information:

        symbols      everything the scan read in those files
        entries      everything the page draws an entry for -- the callables
                     AND the shapes a reader opens
        callables    how much of the family is a function

    The stat is the third. With definitions in the entry list, the second is
    not an honest proxy for it -- a class counted under the word
    "functions" is the one thing that word is doing the work of saying it is
    not.

    The stat is asserted to differ from BOTH proxies before it is read,
    so a fixture where the callables happened to equal either could not let
    this pass while proving nothing. Whether the other two differ from each
    other is not this test's claim and is not asserted.
    """
    from ambitgraph.symbols import CALLABLE_KINDS
    model_node = _node(payload, "pkg/model.py")
    family_key = model_node["fam"]
    # every node the payload placed in model.py's own family
    family_nodes = [n for n in payload["nodes"] if n["fam"] == family_key]
    callables = sum(len([r for r in n["fns"] if r["kind"] in CALLABLE_KINDS])
                    for n in family_nodes)
    entries = sum(len(n["fns"]) for n in family_nodes)
    symbols = sum(n["sy"] for n in family_nodes)
    assert callables < entries and callables < symbols, (
        "the fixture must keep the callables below both stale proxies or "
        "this test proves nothing: callables %d, entries %d, symbols %d"
        % (callables, entries, symbols))
    rendered = _render(payload, [("openCategory", family_key)])
    match = re.search(r"FUNCTIONS<b>(\d+)</b>", rendered)
    assert match, "FUNCTIONS stat not found on the category page"
    assert int(match.group(1)) == callables, (
        "the stat counts %s, not the family's %d callables"
        % (match.group(1), callables))


# ===========================================================================
# an empty file
# ===========================================================================

def test_a_file_with_no_definitions_says_so_once_and_shows_no_empty_list(
        payload):
    """pkg/__init__.py is empty: its payload node carries no fns and no
    others (the premise, checked with its own message before any page
    assertion). Its page then says so once and renders no data-fn or
    data-def hook at all -- never an empty list dressed up as one."""
    uid = "pkg/__init__.py"
    node = _node(payload, uid)
    assert node.get("fns") == [], (
        "premise: {}'s payload does not carry an empty fns list "
        "(got {!r})".format(uid, node.get("fns")))
    assert node.get("others") == [], (
        "premise: {}'s payload does not carry an empty others list "
        "(got {!r})".format(uid, node.get("others")))
    rendered = _render(payload, [("openFile", uid)])
    text = _strip_tags(rendered)
    assert text.count("The scan read no definitions in this file.") == 1
    assert 'data-fn="' not in rendered
    assert 'data-def="' not in rendered


# ===========================================================================
# fn_note read from the payload
# ===========================================================================

def test_a_sentence_the_payload_decided_is_printed_verbatim_and_never_composed_on_the_page(
        payload, floor_out, tmp_path):
    """main.sh's fn_note is whatever the payload decided; its page prints
    that exact sentence once, and library.js's own source -- comments
    stripped -- never contains it as a literal, proving the page reads it
    from the payload rather than composing its own version. Separately, an
    older-engine run (a real scan's own output, copied, with edges.json's
    per-call site tally removed) makes a call-lane Python file carry its
    own fn_note instead, with no 'Called from' anywhere on that page."""
    sh_uid = "tool/main.sh"
    sh_node = _node(payload, sh_uid)
    fn_note = sh_node["fn_note"]
    rendered = _render(payload, [("openFile", sh_uid)])
    text = _strip_tags(rendered)
    assert text.count(fn_note) == 1

    js_source = omniscient_next._read("library.js")
    stripped_source = _strip_js_comments(js_source)
    assert fn_note not in stripped_source, (
        "the page must read fn_note from the payload, never hard-code it")

    # the older-engine case: a real run's own output directory, copied,
    # then edited to the shape an engine before per-function callers wrote
    older_run = tmp_path / "older_engine_run"
    shutil.copytree(str(floor_out), str(older_run))
    edges_path = older_run / "results" / "edges.json"
    edges = json.loads(edges_path.read_text(encoding="utf-8"))
    for row in edges["calls"]:
        # exactly the older engine's shape: no per-symbol site tally at all
        row.pop("sites_by_symbol", None)
    edges_path.write_text(json.dumps(edges), encoding="utf-8")
    older_payload = omniscient_next.build_data(str(older_run))
    py_uid = "pkg/util.py"
    older_node = _node(older_payload, py_uid)
    assert "fn_note" in older_node, (
        "premise: the older-engine payload carries no fn_note for a "
        "call-lane python file".format(py_uid))
    older_fn_note = older_node["fn_note"]
    older_text = _strip_tags(_render(older_payload, [("openFile", py_uid)]))
    assert older_text.count(older_fn_note) == 1
    assert "Called from" not in older_text


# ===========================================================================
# one caller, one site
# ===========================================================================

def test_a_single_caller_and_a_single_site_read_in_the_singular(payload):
    """singly_called is called from exactly one file, exactly once: its
    OWN entry reads the singular 'Called from 1 file · 1 site:', never
    the plural forms the other functions' entries carry."""
    uid = "pkg/util.py"
    row = _fn(payload, uid, "singly_called")
    assert row["callers"] and len(row["callers"]) == 1, row.get("callers")
    assert row["sites"] == 1, row.get("sites")  # the fixture's own premise
    rendered = _render(payload, [("openFile", uid)])
    entry_text = _strip_tags(_fn_entry(rendered, row["line"]))
    assert "Called from 1 file · 1 site:" in entry_text


# ===========================================================================
# callers that share a basename
# ===========================================================================

def test_a_caller_is_named_by_its_distinguishing_label_and_opens_that_files_page(
        payload):
    """called_from_twins is called from two files that share one basename
    (worker.py) in different folders. Its OWN entry shows both
    distinguishing labels, each inside its own element carrying
    data-lb="file|<that caller's node index>"; clicking one, through the
    page's own stored click handler, opens that exact file's page, whose
    text shows its label."""
    uid = "pkg/labeled/target.py"
    row = _fn(payload, uid, "called_from_twins")
    callers = row["callers"]
    assert len(callers) == 2, callers  # the fixture's own premise
    caller_labels = [payload["nodes"][index]["label"] for index, _sites in callers]
    assert len(set(caller_labels)) == 2, (
        "premise: the two same-basename callers must carry distinct "
        "labels (got {!r})".format(caller_labels))
    rendered = _render(payload, [("openFile", uid)])
    entry_raw = _fn_entry(rendered, row["line"])
    entry_text = _strip_tags(entry_raw)
    for label in caller_labels:
        assert label in entry_text

    for caller_index, _sites in callers:
        expected_token = 'data-lb="file|{}"'.format(caller_index)
        assert expected_token in entry_raw, (
            "{} missing its own file|<index> click hook".format(expected_token))

    caller_index, _sites = callers[0]
    label = payload["nodes"][caller_index]["label"]
    click_target = "file|{}".format(caller_index)
    opened = _render(payload, [("openFile", uid), ("click", click_target)])
    opened_text = _strip_tags(opened)
    assert label in opened_text


# ===========================================================================
# a name shorter than the shortest traced call name
# ===========================================================================

def test_a_name_too_short_to_trace_says_so_and_claims_nothing_else_about_its_callers(
        payload):
    """add is shorter than the engine's shortest traced call name, so its
    call from short_user.py is never traced. Its row carries the bound and
    no caller keys; its entry prints the short-name sentence with that
    bound and none of the other caller sentences."""
    uid = "pkg/short.py"
    row = _fn(payload, uid, "add")
    assert "short_name_min" in row, (
        "premise: pkg/short.py's add row carries no short_name_min")
    # a short name carries none of the keys the other caller states use
    for key in ("callers", "sites", "ambiguous_definers", "same_name_lines"):
        assert key not in row, "premise: add's row carries {}".format(key)
    rendered = _render(payload, [("openFile", uid)])
    entry_text = _strip_tags(_fn_entry(rendered, row["line"]))
    assert ("Calls to names shorter than {} characters are not traced, so no "
            "callers are listed for this one.".format(row["short_name_min"])
            in entry_text)
    for other_sentence in ("Called from", "No other file's call",
                           "Its name is defined in", "Same name as line",
                           "the scan cannot tell which"):
        assert other_sentence not in entry_text, other_sentence


# ===========================================================================
# the edges of the states above
# ===========================================================================

def test_a_same_name_group_names_the_function_as_code_and_counts_in_words(
        payload):
    """runner's group sentence counts its sites and files with nouns that
    agree with them, and shows the name as code without literal backtick
    characters on the page."""
    uid = "pkg/redef.py"
    row = _fn(payload, uid, "runner")
    first_line = row["same_name_lines"][0]
    entry_text = _strip_tags(_fn_entry(_render(payload, [("openFile", uid)]),
                                       first_line))
    sites, files = row["sites"], len(row["callers"])
    # the count phrase, with each noun in the singular exactly when its
    # number is one, and the verb agreeing with the sites it is said of
    phrase = "{} site{} in {} file{} {}".format(
        sites, "" if sites == 1 else "s", files, "" if files == 1 else "s",
        "calls" if sites == 1 else "call")
    assert phrase in entry_text, entry_text
    assert "`" not in entry_text


def test_a_same_name_group_nobody_calls_reads_as_a_real_zero(payload):
    """quietly is defined twice and never called: its first line says no
    other file's call was recorded, never a zero-count group sentence,
    and the second line points back to the first."""
    uid = "pkg/redef_quiet.py"
    node = _node(payload, uid)
    rows = [row for row in node["fns"] if row["name"] == "quietly"]
    designated = next(row for row in rows if "same_name_lines" in row)
    assert len(rows) == 2 and designated["callers"] == [], (
        "premise: quietly is a two-row group whose designated row has no callers")
    lines = designated["same_name_lines"]
    rendered = _render(payload, [("openFile", uid)])
    first_text = _strip_tags(_fn_entry(rendered, lines[0]))
    assert "No other file's call to it was recorded." in first_text
    assert "cannot tell which" not in first_text
    assert "0 sites" not in first_text
    second_text = _strip_tags(_fn_entry(rendered, lines[1]))
    assert "Same name as line {}".format(lines[0]) in second_text


def test_a_file_of_definitions_alone_shows_no_also_defined_list(payload):
    """Neither util.py, which defines functions, nor model.py, which defines
    a class and its method, carries an "Also defined here" heading: every row
    either file defines IS a definition, so every row is listed.

    ⚠ THE POSITIVE COMPANION IS INSIDE THIS TEST ON PURPOSE. Two absent
    headings would be just as absent from a page that rendered nothing at
    all, so each file's own first entry is asserted present in the same
    breath. An absence is only evidence while the surface that would have
    carried it is there -- and the name checked is read from the payload
    rather than typed here, so it cannot drift from the fixture.

    The heading itself is pinned where it has a subject: see the .sql file
    below, whose tables are rows that define nothing a reader opens.
    """
    for uid in ("pkg/util.py", "pkg/model.py"):
        node = _node(payload, uid)
        assert node["others"] == [], uid
        assert node["fns"], (uid, "premise: the file lists nothing at all")
        text = _strip_tags(_render(payload, [("openFile", uid)]))
        assert "Also defined here" not in text, uid
        first = node["fns"][0]["name"]
        assert first in text, (uid, first, "the page drew none of its own rows")


def test_a_file_whose_rows_define_nothing_openable_shows_the_also_defined_list(
        tmp_path, no_git):
    """A .sql file's tables and indexes are rows that define nothing a reader
    opens, so they stay in the compact list and the heading is drawn for them.

    THIS IS THE POSITIVE SUBJECT FOR THE HEADING, and it needs its own scan.
    The shared fixture above is Python, Go and JavaScript, whose every kind is
    a definition, so nothing in it can carry this list once membership is
    decided by kind. ⚠ Deliberately NOT green-by-fabrication: the rows come
    from a real scan of real SQL rather than from a hand-edited run, because a
    page pinned against data no scanner produced proves nothing about the page.
    """
    repo = tmp_path / "sqlrepo"
    repo.mkdir()
    (repo / "schema.sql").write_text(
        "CREATE TABLE studio (id INT, name TEXT);\n"
        "CREATE INDEX studio_name_idx ON studio (name);\n", encoding="utf-8")
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out)
    data = omniscient_next.build_data(str(out))
    node = _node(data, "schema.sql")
    assert node["others"], (
        "premise: the sql file carried no rows into the compact list")
    assert {row["kind"] for row in node["others"]} <= {"table", "index"}, (
        [row["kind"] for row in node["others"]])
    text = _strip_tags(_render(data, [("openFile", "schema.sql")]))
    assert "Also defined here" in text


def test_a_file_whose_calls_are_not_read_never_claims_how_many_functions_are_called(
        payload):
    """main.sh is in a language whose calls the scan does not read, so its
    summary line never says how many functions are called from another
    file: a zero there would be a claim the scan cannot make."""
    sh_uid = "tool/main.sh"
    assert "fn_note" in _node(payload, sh_uid)
    sh_text = _strip_tags(_render(payload, [("openFile", sh_uid)]))
    assert "called from another file" not in sh_text


# No test here covers an unattributed call, and the reason is a substrate fact:
# A NAME INVISIBLE TO THE SYMBOL TIER IS INVISIBLE TO THE CALL LANE TOO, because both
# read the same parse. So a call cannot reach a file under a name missing from that file's function
# list, and that state has no producer. Measured in both languages -- Python
# via a lambda binding and a refused parse, JS/TS via the three shapes the engine's own blind list
# names (a bare-parameter arrow, an arrow on an object property, a class expression) -- against a
# control that DOES observe an ordinary cross-file call in each language, so the negatives are the
# mechanism's and not the probe's.


# ===========================================================================
# inline code spans, one Connections row per file, own-words count
# ===========================================================================

def test_a_functions_own_words_render_backtick_spans_as_code_with_no_backticks_left(
        payload):
    """backtick_fn's docstring carries a single- and a double-backtick span;
    BacktickThing's docstring carries the same. Both entries render each
    span's code text inside an lb-mono span, with no backtick character left
    anywhere in the entry.

    ⚠ THE CLASS IS LISTED WITH THE DEFINITIONS AND STILL DRAWN AS ONE. It is
    looked up in `fns`, because membership is decided by kind -- but it is
    read through its `data-def` anchor, because the SHAPE a row is drawn in
    is decided by kind too, and a class is not a function. Which list a row
    came from answers neither question.
    """
    uid = "pkg/inline_code.py"
    fn_row = _fn(payload, uid, "backtick_fn")
    node = _node(payload, uid)
    listed = {row["name"]: row for row in node["fns"]}
    assert "BacktickThing" in listed, (
        "the class is not listed with the definitions; fns holds %r"
        % sorted(listed))
    other_row = listed["BacktickThing"]
    rendered = _render(payload, [("openFile", uid)])
    fn_entry = _fn_entry(rendered, fn_row["line"])
    def_entry = _entry_html(rendered, "data-def", other_row["line"])
    for entry in (fn_entry, def_entry):
        assert "`" not in entry, entry
        for word in ("single", "double"):
            assert '<span class="lb-mono">{}</span>'.format(word) in entry, entry


def test_one_row_per_file_in_connections_when_a_neighbour_both_includes_and_calls(
        payload):
    """app.py both imports util.py and calls one of its functions twice.
    The Connections section gives it ONE row naming both kinds, and the
    header sentence, the "files pointing at it" heading and the side
    panel's count all agree on the same figure -- distinct FILES, never
    edges."""
    uid = "pkg/util.py"
    idx = _index(payload)
    node_i = idx[uid]
    app_index = idx["pkg/app.py"]
    rendered = _render(payload, [("openFile", uid)])
    conn_start = rendered.index("Connections")
    side_start = rendered.index('class="lb-side"')
    conn_raw = rendered[conn_start:side_start]
    conn_text = _strip_tags(conn_raw)
    # one row, not the two edges (one include, two calls) that produced it --
    # counted by app.py's own click hook, never by its label as a substring
    # (which "pkg/app.py" would also match)
    assert conn_raw.count("data-lb='file|{}'".format(app_index)) == 1, conn_raw
    assert "include" in conn_text and "calls ×2 sites" in conn_text

    inbound_files = {e["s"] for e in payload["edges"]
                     if e["k"] != "unp" and e["t"] == node_i}
    page_text = _strip_tags(rendered)
    header_match = re.search(r"(\d+) files point at it", page_text)
    heading_match = re.search(r"FILES POINTING AT IT[^\d]*(\d+)", page_text)
    panel_match = re.search(r"files pointing at it\D*(\d+)", page_text)
    assert header_match and int(header_match.group(1)) == len(inbound_files)
    assert heading_match and int(heading_match.group(1)) == len(inbound_files)
    assert panel_match and int(panel_match.group(1)) == len(inbound_files)


def test_the_own_words_count_is_stated_with_its_population_including_zero(
        payload):
    """The documented figure always carries the set it counted.

    A bare "0 documented" cannot tell a fact about the file from a gap in
    the scan.

    Stating the population answers what the bare number could not:
    "Documented 0 of 3" says three functions were read and none carried
    words, which is a fact about the file. So the figure is always drawn, and
    a page that withheld it would be hiding a measurement rather than
    declining to guess.
    """
    # every file, including ones whose rows carry no words at all
    for uid in ("tool/main.sh", "pkg/app.py", "pkg/util.py"):
        node = _node(payload, uid)
        text = _strip_tags(_render(payload, [("openFile", uid)]))
        figures = [(int(k), int(n)) for k, n in
                   re.findall(r"Documented (\d+) of (\d+)", text)]
        rows_drawn = len(node["fns"]) + len(node.get("others") or [])
        if not rows_drawn:
            continue                   # a file with no rows has no section
        assert figures, (
            "%s draws %d rows and states no documented figure, so the count is "
            "being withheld where the population would have explained it: %r"
            % (uid, rows_drawn, text[:300]))
        with_words = sum(1 for row in node["fns"] if row.get("doc"))
        assert sum(k for k, _ in figures) == with_words
        assert sum(n for _, n in figures) == rows_drawn

    # the zero case must be STATED, with its population, rather than left
    # out
    app_node = _node(payload, "pkg/app.py")
    assert not any(row.get("doc") for row in app_node["fns"]), (
        "premise: app.py's functions must carry no docstring")
    app_text = _strip_tags(_render(payload, [("openFile", "pkg/app.py")]))
    assert re.search(r"Documented 0 of [1-9]", app_text), (
        "app.py's rows carry no words, so the page must say so against its "
        "population rather than omitting the figure: %r" % (app_text[:300],))


def test_a_file_page_counts_one_pointing_file_and_one_call_site_in_the_singular(
        payload):
    """short.py is pointed at by exactly one file, so its header reads "1
    file points at it"; single_caller.py calls util.py exactly once, so
    that neighbour's Connections row on util.py's page reads "calls ×1
    site"."""
    short_text = _strip_tags(_render(payload, [("openFile", "pkg/short.py")]))
    assert "1 file points at it." in short_text, short_text
    assert "1 files" not in short_text
    # short.py defines exactly one symbol, and the header counts it in the
    # singular too
    assert "the scan read 1 symbol;" in short_text, short_text

    index = _index(payload)
    caller_index = index["pkg/single_caller.py"]
    util_raw = _render(payload, [("openFile", "pkg/util.py")])
    # the one Connections row whose file link names single_caller.py
    row_match = re.search(
        r"<div class='lb-conn'>(?:(?!<div class='lb-conn'>).)*?data-lb='file\|"
        + str(caller_index) + r"'.*?</div>", util_raw, re.S)
    assert row_match, "single_caller.py has no Connections row on util.py"
    row_text = _strip_tags(row_match.group(0))
    assert "calls ×1 site" in row_text and "×1 sites" not in row_text, row_text


def _scanned_payload(tmp_path, files):
    """The page payload build_data writes for a small repo scanned here.

    @param tmp_path: a folder of the test's own (Path)
    @param files: each file's repo-relative path and its text (dict)
    @return: the page payload (dict)
    """
    repo = tmp_path / "repo"
    for relative_path, text in files.items():
        target = repo / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out)
    return omniscient_next.build_data(str(out))


def test_the_library_home_counts_one_file_and_one_kind_in_the_singular(
        tmp_path, no_git):
    """A one-file repo's Library home reads "1 file across 1 kind" and "1 file is unlinked: ... spread over 1 kind".

    Logic: the home's heading counts the files and the kinds they fall in, and
    the line under it counts the unlinked files and the kinds those sit in.
    The control is a repo of two unlinked files in two kinds, whose home reads
    the same two sentences in the plural.
    """
    one = _scanned_payload(tmp_path / "one", {"app/main.py": "VALUE = 1\n"})
    two = _scanned_payload(tmp_path / "two", {
        "app/main.py": "VALUE = 1\n",
        "tests/test_main.py": "def test_value():\n    assert True\n"})
    assert len({node["fam"] for node in two["nodes"]}) == 2, two["nodes"]  # premise
    assert all(node["d"] == 0 for node in one["nodes"] + two["nodes"])  # premise
    one_text = _strip_tags(_render(one, [("home",)]))
    two_text = _strip_tags(_render(two, [("home",)]))
    assert "2 files across 2 kinds " in two_text, two_text[:400]
    assert ("2 files are unlinked: no static edge starts or ends at them — "
            "spread over 2 kinds, said per row below.") in two_text, two_text[:400]
    assert "1 file across 1 kind " in one_text, one_text[:400]
    assert ("1 file is unlinked: no static edge starts or ends at it — spread "
            "over 1 kind, said per row below.") in one_text, one_text[:400]


def test_the_library_home_counts_as_unlinked_only_a_file_with_no_edge_at_either_end(
        tmp_path, no_git):
    """The line under the home's heading counts the unlinked files and calls them that.

    Logic: a file is unlinked when no proven include or call starts or ends at
    it, which is the count each kind's row prints. A file that points at
    another while nothing points at it has no inbound edge and is still
    linked, so a line that called this count "files with no static inbound
    edge" would state a number one short of the truth here. The repo holds one
    such file, the file it points at, and one file with no edge.
    """
    payload = _scanned_payload(tmp_path, {
        "top.py": "import mid\n\n\ndef run():\n    return mid.step()\n",
        "mid.py": "def step():\n    return 1\n",
        "alone.py": "def solo():\n    return 2\n"})
    degree = {node["id"]: node["d"] for node in payload["nodes"]}
    assert degree["alone.py"] == 0 and degree["top.py"] > 0 and degree["mid.py"] > 0, degree  # premise
    pointed_at = {edge["t"] for edge in payload["edges"] if edge["k"] != "unp"}
    assert _index(payload)["top.py"] not in pointed_at, payload["edges"]  # premise: nothing points at top.py
    text = _strip_tags(_render(payload, [("home",)]))
    assert ("1 file is unlinked: no static edge starts or ends at it — spread "
            "over 1 kind, said per row below.") in text, text[:400]
    assert "no static inbound edge" not in text, text[:400]


def test_the_library_home_says_no_file_is_unlinked_when_every_file_has_an_edge(
        tmp_path, no_git):
    """A repo in which every file has a proven edge reads "No file is unlinked: a static edge starts or ends at every file."."""
    payload = _scanned_payload(tmp_path, {
        "top.py": "import mid\n\n\ndef run():\n    return mid.step()\n",
        "mid.py": "def step():\n    return 1\n"})
    assert all(node["d"] > 0 for node in payload["nodes"]), payload["nodes"]  # premise
    text = _strip_tags(_render(payload, [("home",)]))
    assert "No file is unlinked: a static edge starts or ends at every file." in text, text[:400]
    assert "0 files are unlinked" not in text and "spread over 0 kinds" not in text, text[:400]


def test_a_file_page_counts_one_line_in_the_singular(tmp_path, no_git):
    """A one-line file's page reads ", 1 line; the scan read" and a two-line file's ", 2 lines; the scan read"."""
    # the scan counts a file's lines as its line breaks plus one, so a file
    # of one line is one with no break at all
    data = _scanned_payload(tmp_path, {"pkg/one.py": "VALUE = 1",
                                       "pkg/two.py": "VALUE = 1\nOTHER = 2"})
    assert _node(data, "pkg/one.py")["ln"] == 1  # premise
    assert _node(data, "pkg/two.py")["ln"] == 2  # premise
    one_text = _strip_tags(_render(data, [("openFile", "pkg/one.py")]))
    two_text = _strip_tags(_render(data, [("openFile", "pkg/two.py")]))
    assert ", 2 lines; the scan read" in two_text, two_text[:400]
    assert ", 1 line; the scan read" in one_text, one_text[:400]


def test_one_call_site_to_a_name_defined_twice_calls_it_in_the_singular(
        tmp_path, no_git):
    """One call from one file to a name its file defines twice reads "1 site in 1 file calls runner".

    Logic: the group sentence's subject is its count of call sites, so the
    verb follows that count. walker, called once from each of two files, is
    the control: it reads "2 sites in 2 files call walker", as it always has.
    """
    data = _scanned_payload(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/twice.py": ("def runner():\n    return 1\n\n\n"
                         "def runner():\n    return 2\n\n\n"
                         "def walker():\n    return 1\n\n\n"
                         "def walker():\n    return 2\n"),
        "pkg/first.py": ("from pkg.twice import runner, walker\n\n\n"
                         "def use_first():\n    runner()\n    walker()\n"),
        "pkg/second.py": ("from pkg.twice import walker\n\n\n"
                          "def use_second():\n    walker()\n"),
    })
    runner, walker = (_fn(data, "pkg/twice.py", name) for name in ("runner", "walker"))
    assert (runner["sites"], len(runner["callers"])) == (1, 1), runner  # premise
    assert (walker["sites"], len(walker["callers"])) == (2, 2), walker  # premise
    rendered = _render(data, [("openFile", "pkg/twice.py")])
    runner_text = _strip_tags(_fn_entry(rendered, runner["same_name_lines"][0]))
    walker_text = _strip_tags(_fn_entry(rendered, walker["same_name_lines"][0]))
    assert re.search(r"2 sites in 2 files call\s+walker\s*, which this file defines",
                     walker_text), walker_text
    assert re.search(r"1 site in 1 file calls\s+runner\s*, which this file defines",
                     runner_text), runner_text


# ===========================================================================
# a file's own calls, its lane's limits and the run's reach, as the page
# states them
# ===========================================================================

def test_a_function_used_inside_its_own_file_says_so_with_the_names(payload):
    """worker is called twice by drive in the same file. Its entry carries
    that use in its own line, naming who uses it and how often, beside the
    sentence about other files."""
    uid = "pkg/internal.py"
    row = _fn(payload, uid, "worker")
    inside = row.get("inside")
    assert inside and inside.get("sites"), (
        "premise: pkg/internal.py's worker carries no measured inside use")
    entry = _strip_tags(_fn_entry(_render(payload, [("openFile", uid)]),
                                  row["line"]))
    assert "Used {} times inside this file".format(inside["sites"]) in entry
    for name, times in inside.get("by", []):
        assert name in entry and "×{}".format(times) in entry


def test_a_function_nothing_calls_at_all_says_both_halves_once(payload):
    """A row whose callers are an empty list AND whose inside use was
    measured at zero reads as one sentence covering both, rather than the
    other-files sentence alone, which would leave the reader wondering
    about the file itself."""
    uid = "pkg/util.py"
    row = _fn(payload, uid, "solo")
    assert row["callers"] == [] and row.get("inside", {}).get("sites") == 0, (
        "premise: solo must be a measured zero on both sides")
    entry = _strip_tags(_fn_entry(_render(payload, [("openFile", uid)]),
                                  row["line"]))
    assert ("No call to it was recorded — not from another file, and not "
            "from inside this one.") in entry
    assert "No other file's call to it was recorded." not in entry


def test_a_test_file_says_so_once_and_drops_the_per_row_zero(payload):
    """A file the engine's taxonomy calls a test prints its note once, and
    its rows stop repeating the empty-caller sentence under every test."""
    uid = "tests/test_thing.py"
    node = _node(payload, uid)
    note = node.get("test_note")
    assert note, "premise: tests/test_thing.py carries no test_note"
    text = _strip_tags(_render(payload, [("openFile", uid)]))
    assert text.count(note) == 1
    assert "No other file's call to it was recorded." not in text


def test_a_lane_note_prints_once_under_the_heading_verbatim(payload):
    """A file whose language is only partly traced carries its lane's own
    limits, printed exactly as the payload wrote them, once."""
    uid = "pkg/util.py"
    note = _node(payload, uid).get("lane_note")
    assert note, "premise: pkg/util.py carries no lane_note"
    text = _strip_tags(_render(payload, [("openFile", uid)]))
    assert text.count(note) == 1
    # the page reads the sentence rather than composing its own
    source = _strip_js_comments(omniscient_next._read("library.js"))
    assert note not in source


def test_a_later_row_of_a_group_points_at_the_designated_one(payload):
    """The group's first traced row carries the callers; every later row
    carries only the pointer, so one relationship is never counted twice."""
    uid = "pkg/redef.py"
    rows = [row for row in _node(payload, uid)["fns"] if row["name"] == "runner"]
    designated = [row for row in rows if "callers" in row]
    pointers = [row for row in rows if "same_name_of" in row]
    assert len(designated) == 1 and pointers, (
        "premise: the payload must designate exactly one row of the group")
    rendered = _render(payload, [("openFile", uid)])
    for row in pointers:
        entry = _strip_tags(_fn_entry(rendered, row["line"]))
        assert "Same name as line {}".format(row["same_name_of"]) in entry
        assert "Called from" not in entry


def test_a_row_the_engine_never_traces_says_which_kind_it_is(payload):
    """A JavaScript method is never a call target, so its row says that in
    its own words and claims nothing else about callers."""
    uid = "web/widget.js"
    node = _node(payload, uid)
    rows = [row for row in node["fns"] if row.get("untraced") == "kind"]
    assert rows, "premise: web/widget.js carries no untraced-by-kind row"
    entry = _strip_tags(_fn_entry(_render(payload, [("openFile", uid)]),
                                  rows[0]["line"]))
    assert "does not trace calls to a {}".format(rows[0]["kind"]) in entry
    for other in ("Called from", "No other file's call", "Its name is defined in"):
        assert other not in entry


def test_the_library_home_says_what_the_run_did_not_read(payload):
    """The run-level limits and the run's own reach belong on the home,
    once each, never repeated on a file page."""
    limits = payload.get("call_limits") or []
    reach = payload.get("read_coverage") or {}
    assert limits or reach, (
        "premise: the payload carries neither call_limits nor read_coverage")
    home = _strip_tags(_render(payload, [("home",)]))
    for row in limits:
        assert home.count(row["sentence"]) == 1
    if reach.get("known"):
        assert "did not read" in home
    file_page = _strip_tags(_render(payload, [("openFile", "pkg/util.py")]))
    # a lane's own limits belong on that lane's file pages as well, by the
    # payload's design; only a row scoped to NO lane is the run's alone and
    # must never be repeated on a file page
    for row in limits:
        if not row["lanes"]:
            assert row["sentence"] not in file_page

# ===========================================================================
# the redraw-in-place contract
# ===========================================================================

def test_a_section_folds_away_by_its_heading_on_a_leg_with_no_browser(payload):
    """Pressing a section's heading folds that section and leaves the rest of
    the page standing, on a leg that has no browser at all.

    This is the contract behind every other click pin in this file. A redraw
    that keeps the reader's place has to read a scroll position, and reading one
    needs a document -- so the page's redraw path can only be pinned browserless
    if the scroll half is separable from the redraw half. When the two are one
    body, every click in this file dies on a bare `document` and reports as
    `node failed`, which says an environment is missing rather than a behaviour
    is wrong.

    The pin asserts the behaviour a reader would see, not the mechanism: the
    heading survives the press, its marker turns, the section states it is
    closed, and a section nobody pressed is untouched. Reverting the split puts
    the document read back on the redraw path and this goes red as `node failed`
    for that stated reason.
    """
    uid = "pkg/model.py"
    opened = _render(payload, [("openFile", uid)])
    assert 'data-lb="sec|summary"' in opened, (
        "the fixture must draw a Summary section or this pin measures nothing")
    assert 'aria-expanded="true"' in opened

    folded = _render(payload, [("openFile", uid), ("click", "sec|summary")])

    # the heading is still drawn -- folding hides a body, never its own control
    assert 'data-lb="sec|summary"' in folded
    # and it says, in the page's own markup, that it is closed
    summary_head = re.search(
        r'<div class="lb-sec lb-fold" data-lb="sec\|summary"[^>]*>', folded)
    assert summary_head, folded[:400]
    assert 'aria-expanded="false"' in summary_head.group(0), summary_head.group(0)
    assert "▸" in folded, "a folded section's marker must turn"

    # a section the reader never pressed is untouched, so the fold is not a
    # page-wide collapse wearing one section's name
    connections = re.search(
        r'<div class="lb-sec lb-fold" data-lb="sec\|connections"[^>]*>', folded)
    if connections:
        assert 'aria-expanded="true"' in connections.group(0), (
            "folding Summary must not fold Connections")


def test_the_entry_shape_is_chosen_by_kind_not_by_which_list_a_row_came_from(
        tmp_path, no_git):
    """Three rows, three cases, one rule: the SHAPE a row is drawn in follows
    its KIND.

    A class is drawn as a declaration even though it sits in the MAIN ENTRY
    list (`fns`) beside the callables; a function is drawn as a function; and
    a callable kind the page's own family vocabulary does not name --
    `sql_function` -- is drawn as a function too.

    ⚠ WHY NOT THE TWO OTHER SIGNALS. PROVENANCE ("which list did it come from") stops distinguishing
    callable from not, the moment the main entry list holds classes: every
    promoted row would be drawn as a function and lose its own anchor.
    FAMILY mis-sorts a callable whose kind the family vocabulary omits, which
    is the third case below -- it lands outside the functions family and a
    family-keyed builder draws it as a declaration.

    CASE 1 CHECKS TWO LINES: the class must sit in the main entry list
    (`fns`), and it must keep the `data-def` anchor its own section link
    needs — a builder keyed on which list a row arrived in would draw every
    `fns` row as a function. Only a builder keyed on KIND satisfies both
    lines, so a green here is not proof of the membership alone.

    Cases 2 and 3 hold beside it, so drawing by kind never trades one shape
    for another.
    """
    repo = tmp_path / "shapes"
    repo.mkdir()
    (repo / "pkg").mkdir()
    (repo / "pkg" / "shapes.py").write_text(
        "class Shape:\n"
        "    pass\n"
        "\n"
        "\n"
        "def draw():\n"
        "    return 1\n", encoding="utf-8")
    (repo / "schema.sql").write_text(
        "CREATE FUNCTION busy(studio_id INT) RETURNS INT AS $$\n"
        "  SELECT 1;\n"
        "$$ LANGUAGE SQL;\n", encoding="utf-8")
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out)
    data = omniscient_next.build_data(str(out))

    # --- cases 1 and 2: a class and a function in one file ----------------
    node = _node(data, "pkg/shapes.py")
    listed = {row["name"]: row for row in node["fns"]}
    # the red names BOTH lists: "absent from fns" alone cannot tell a row
    # that sits in `others` from one the scan never produced at all
    assert "Shape" in listed, (
        "case 1: the class is not in the main entry list; fns holds %r, "
        "others holds %r" % (sorted(listed),
                             sorted(r["name"] for r in node["others"])))
    assert "draw" in listed, sorted(listed)
    rendered = _render(data, [("openFile", "pkg/shapes.py")])
    # the class keeps a definition's anchor though it sits in the fns list
    _entry_html(rendered, "data-def", listed["Shape"]["line"])
    # and the function keeps a function's
    _fn_entry(rendered, listed["draw"]["line"])

    # --- case 3: a callable the family vocabulary does not name -----------
    sql = _node(data, "schema.sql")
    sql_rows = {row["name"]: row for row in sql["fns"]}
    assert "busy" in sql_rows, (
        "premise: the sql function is not listed at all; fns holds %r"
        % sorted(sql_rows))
    assert sql_rows["busy"]["kind"] == "sql_function", sql_rows["busy"]["kind"]
    sql_rendered = _render(data, [("openFile", "schema.sql")])
    # drawn as a function, though its kind sits outside the page's own
    # functions family, which a family-keyed builder would get wrong
    _fn_entry(sql_rendered, sql_rows["busy"]["line"])


def test_the_payload_carries_the_kind_vocabulary_the_engine_declares(payload):
    """The payload states the two kind sets, and states them as the engine
    declares them -- not a third list that happens to agree today.

    The page needs the vocabulary to choose each entry's shape. It can read it
    from the payload or carry its own copy, and a copy drifts: a copy in
    library.js can list kinds no extractor emits and omit kinds the engine
    does, filing a Swift `init` under "Also defined here" while the engine
    calls it callable. Equality with the
    declaration is therefore the claim, not mere presence.
    """
    from ambitgraph.symbols import CALLABLE_KINDS, ENTRY_OBJECT_KINDS
    kinds = payload.get("kinds")
    assert kinds, "the payload carries no kind vocabulary"
    assert set(kinds["callable"]) == set(CALLABLE_KINDS), (
        "callable set differs from the declaration: %s"
        % sorted(set(kinds["callable"]) ^ set(CALLABLE_KINDS)))
    assert set(kinds["entry_object"]) == set(ENTRY_OBJECT_KINDS), (
        "entry-object set differs from the declaration: %s"
        % sorted(set(kinds["entry_object"]) ^ set(ENTRY_OBJECT_KINDS)))


def test_the_page_declares_no_kind_vocabulary_of_its_own(payload):
    """library.js holds no kind set of its own, so the one in the payload is
    the only one a page can be rendered against.

    ⚠ A SOURCE SEARCH, which this module otherwise avoids -- every other test
    here drives the real view and reads what it wrote. The exception is
    deliberate and the same one the fn_note pin makes: "the page reads this
    from the payload rather than composing its own" is a claim about what the
    source does NOT contain, and no amount of correct rendering today can
    witness the absence of a second copy tomorrow. A behavioural pin would go
    green with a local copy that happens to agree.

    Both checks are shapes, not spellings: a `*KINDS = new Set` declaration,
    and a kind name the engine declares in neither kind set -- its presence
    anywhere in this view means a local vocabulary is back, whatever it is
    called. `trait` is not such a sentinel: the Rust arm emits it and the engine
    declares it, so the view may name it for its own reasons. The premise is
    asserted first, so a sentinel the engine comes to declare reds here
    instead of silently guarding nothing.
    """
    from ambitgraph.symbols import CALLABLE_KINDS, NON_CALLABLE_KINDS
    source = _strip_js_comments(omniscient_next._read("library.js"))
    assert "KINDS = new Set" not in source, (
        "a kind set is declared in the view again; the payload is its home")
    for dead in ("typealias",):
        assert dead not in CALLABLE_KINDS | NON_CALLABLE_KINDS, (
            "%r is now a declared kind, so its presence in the view no longer "
            "shows a local vocabulary; choose a sentinel the engine does not "
            "declare" % dead)
        assert dead not in source, (
            "%r is in the view's source; the engine emits no such kind, so "
            "only a local vocabulary would name it" % dead)


def test_a_callable_kind_outside_the_old_family_words_is_grouped_as_a_function(
        tmp_path, no_git):
    """A `sql_function` is listed under Functions, not under a heading named
    after its own kind.

    This is the grouping half of the same rule. A view-local callable set
    without `sql_function` would let the family lookup fall through to the
    branch that names a kind after itself and pluralises it -- giving the
    section the heading "Sql_functions" and splitting the file's callables
    across two sections by nothing a reader cares about. Reading the engine's
    set instead puts every callable kind in one family, which is why no
    separate fix for the heading is needed.
    """
    repo = tmp_path / "sqlfns"
    repo.mkdir()
    (repo / "schema.sql").write_text(
        "CREATE FUNCTION busy(studio_id INT) RETURNS INT AS $$\n"
        "  SELECT 1;\n"
        "$$ LANGUAGE SQL;\n", encoding="utf-8")
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out)
    data = omniscient_next.build_data(str(out))
    node = _node(data, "schema.sql")
    assert [row["kind"] for row in node["fns"]] == ["sql_function"], (
        "premise: %r" % [row["kind"] for row in node["fns"]])
    text = _strip_tags(_render(data, [("openFile", "schema.sql")]))
    assert "Functions" in text, text[:400]
    assert "Sql_function" not in text, (
        "the callables are split under a heading named after their kind")


def test_definitions_are_never_reported_as_not_called(tmp_path, no_git):
    """A section of definitions states how many carry their own words, and
    says nothing about how many are called.

    The withheld figure is the COMPLEMENT. A definition does carry the callers
    the engine resolved for its name, but only where that name belongs to it
    alone in the file -- where a name is shared, the engine's answer cannot be
    attributed to one row and the row is given nothing. So "Not called 2",
    which a reader takes as the remainder, would count an unattributable row
    as a measured zero. A family of callables has no such gap.
    """
    repo = tmp_path / "shapesonly"
    repo.mkdir()
    (repo / "shapes.py").write_text(
        "class Alpha:\n"
        "    \"\"\"What Alpha is for, in its own words.\"\"\"\n"
        "    pass\n"
        "\n"
        "\n"
        "class Beta:\n"
        "    pass\n", encoding="utf-8")
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out)
    data = omniscient_next.build_data(str(out))
    node = _node(data, "shapes.py")
    assert sorted(row["name"] for row in node["fns"]) == ["Alpha", "Beta"], (
        "premise: %r" % [row["name"] for row in node["fns"]])
    text = _strip_tags(_render(data, [("openFile", "shapes.py")]))
    assert "Documented 1 of 2" in text, text[:400]
    assert "Not called" not in text, (
        "a definitions section claims a caller measurement nobody took")
    assert "Called from other files" not in text, text[:400]


def test_the_counts_panel_counts_functions_and_not_the_whole_entry_list(
        tmp_path, no_git):
    """A file of two classes and two functions has its functions counted as
    two.

    ⚠ THE ENTRY ASSERTIONS CANNOT SEE THIS FIGURE: it is not an entry but a
    figure about them, so a panel could say "functions 4" beside "symbols 4"
    on a page whose own sections say Objects 2 and Functions 2, with every
    entry test passing.

    Its sibling figures are pinned with it: a count whose neighbours are
    unstated can be read as agreeing with them.
    """
    repo = tmp_path / "counted"
    repo.mkdir()
    (repo / "shapes.py").write_text(
        "class Studio:\n"
        "    pass\n"
        "\n"
        "\n"
        "class Booking:\n"
        "    pass\n"
        "\n"
        "\n"
        "def draw(studio):\n"
        "    return studio\n"
        "\n"
        "\n"
        "def paint(booking):\n"
        "    return booking\n", encoding="utf-8")
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out)
    data = omniscient_next.build_data(str(out))
    node = _node(data, "shapes.py")
    assert len(node["fns"]) == 4, (
        "premise: %r" % [(r["name"], r["kind"]) for r in node["fns"]])

    text = _strip_tags(_render(data, [("openFile", "shapes.py")]))
    normalised = " ".join(text.split())
    assert "symbols 4" in normalised, normalised[:400]
    assert "functions 2" in normalised, (
        "the panel counts the whole entry list under the word functions: %s"
        % normalised[:400])


def test_the_entry_that_carries_the_structure_control_is_the_definition_one():
    """The structure control is wired into the builder that draws definitions,
    so a class is the entry shape that can offer it.

    ⚠ A SOURCE PIN, AND IT IS A SOURCE PIN FOR A MEASURED REASON. The
    behavioural version is refused by its own premise: no scan records the key
    the control reads. `_schemaOf` looks up
    `node.schemas`, and nothing in the engine writes a `schemas` key under any
    path -- the structure lane writes `node.objects` (a list) and
    `node.objects_relations` (counts). Its sibling `_shapeOf` reads
    `node.shapes`, which the same function DOES write, so the mismatch is in
    one helper of a parallel pair.

    So the control cannot render for any kind while no `schemas` key is
    written, and a behavioural pin here could only ever assert its absence --
    which an empty page satisfies just as well. What is checkable is the
    WIRING: the control is called from the definition builder, so it appears
    in the right place the moment the payload mismatch is cured. Curing it is
    a separate claim, and one green must not speak for two claims.
    """
    source = _strip_js_comments(omniscient_next._read("library.js"))
    body = source.split("_objectEntry(row, node) {", 1)
    assert len(body) > 1, "the definition entry builder is not in the source"
    assert "this._schema(row)" in body[1][:600], (
        "the definition builder does not carry the structure control: %s"
        % body[1][:300])
