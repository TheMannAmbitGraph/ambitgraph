"""The graph rail and the graph pane's entry-point list both render each
file's honest name — the shortest path-segment suffix of its id that no
other file in the run shares — instead of truncating every id down to
its bare filename.

Two different files that happen to share a filename (`api/app.py` and
`web/app.py`) must never render the same row label twice: a reader who
cannot tell two rows apart is looking at a bug, on a product whose whole
purpose is telling files apart. A lone file with no collision (`util.py`)
keeps its bare filename — the label must never be longer than a name
that is already unique.

The pins, each proved on its own so a broken class can never hide behind
a passing neighbour:
  * the fixture actually carries a basename collision (proved apart from
    every other claim, so a fixture that quietly loses its collision can
    never let the label pins pass on an empty case).
  * every node's label is unique across the run.
  * every label is a whole-segment suffix of its own id, never a raw
    string match (a folder ending in another folder's letters must not
    count).
  * every label is the SHORTEST such suffix that stays unique.
  * the rail's own shipped source reads the label field and does not
    re-truncate the id.
  * the graph pane's own shipped entry list reads the label field and
    does not re-truncate the id.

The first four read a run directory the product's own scanner WROTE,
over real source files, and read it through `build_data` -- the exact
function the real page build calls (`render_screen` calls it directly,
and `standalone_page` calls `render_screen`). Neither half is written by
hand. A hand-written run directory would keep writing one fixed shape, so
if the scanner's output ever changed, pins built on it would go on
passing over a shape production no longer emits.

The rail and entry-list pins read the shipped JavaScript SOURCE,
comment-stripped, each scoped to the one call site the claim is about --
`graph.js` carries eleven `.split("/").pop()` sites in all, and only the
entry list's reads the label field; the other ten (the lanes, fan, orbit,
radial and table diagrams) render a single seed's own neighbourhood
rather than the entry-point list, so a pin that read the whole class
would forever fail on call sites this label field was never meant to
reach. Each pin has four parts: a reader, a control that fails if the
reader's slice is wrong, an ABSENCE half matched as a regex (never a
literal, so quote style and whitespace cannot slip past), and a PRESENCE
half -- "does not truncate" and "reads the right field" are two
different claims, and only both together prove the label is used.
"""
import collections
import re
from pathlib import Path

import pytest

from ambit_map import orchestrate as orch
from ambitgraph.omniscient_next import _init_js, build_data, modules_js

# The corpus, as real source files: a deliberate filename collision
# (api/app.py, web/app.py) plus a file whose name is already unique
# (util.py), which must keep its bare filename. These are written to disk
# and read by the product's own scanner, so the run directory the pins
# below inspect is the scanner's output, never one written by hand.
COLLISION_FILES = {
    "api/app.py": "def create_app():\n    return 'api'\n",
    "web/app.py": "def create_app():\n    return 'web'\n",
    "util.py": "def helper():\n    return 1\n",
}

# The exact truncation the labelled screens must not perform, as a regex
# rather than a literal:
# whitespace, a single-quoted argument, or a renamed intermediate must
# all still be caught, so a spelling this file did not guess cannot slip
# a truncation past the pin.
_TRUNCATION_RE = re.compile(r"""\.split\(\s*['"]/['"]\s*\)\s*\.pop\(\)""")


def _segments(uid):
    """Splits a posix repo-relative id into its path segments — the unit
    both the label algorithm and every check below compare in, never a
    raw string, so a folder name that happens to end in another folder's
    letters ("p/app.py" against "help/app.py") can never pass by
    accident."""
    return uid.split("/")


def _strip_comments(js):
    """Removes block and line comments from a slice of JavaScript source
    so a pin below can match or refuse to match CODE, never prose ABOUT
    the code sitting next to it."""
    js = re.sub(r"/\*.*?\*/", "", js, flags=re.S)  # strip block comments
    js = re.sub(r"(?m)^\s*//.*$", "", js)  # strip line comments
    return js


def _init_js_source():
    """The rail's own wiring, comment-stripped -- the boot script that
    builds the hub children shown under the rail's Graph item.

    Steps: read the shipped `INIT_JS` string as the embed's own
    `render_screen` embeds it verbatim, then strip its comments so a pin
    cannot pass or fail on prose about the wiring."""
    return _strip_comments(_init_js.INIT_JS)


def _entry_list_js():
    """The graph pane's own entry-point list, comment-stripped and
    scoped to the one method that builds it.

    Steps: take the concatenated module text, locate the `SingleGraph`
    class, then narrow further to its `_renderEmpty` method — the ONLY
    method that builds the entry cards; the same file carries ten other
    truncation sites (the lanes, fan, orbit, radial and table diagrams,
    each drawing a single seed's own neighbourhood), so reading the
    whole class would pin call sites the entry-list label field never
    reaches. Strip comments last, same as every other reader here."""
    js = modules_js()
    class_start = js.index("class SingleGraph")
    method_start = js.index("_renderEmpty(", class_start)
    # the next method after _renderEmpty is _render -- searched for only
    # from method_start onward, so _renderEmpty's own name cannot match
    # itself ("_render(){" is not a substring of "_renderEmpty(){")
    method_end = js.index("_render(){", method_start)
    return _strip_comments(js[method_start:method_end])


@pytest.fixture(scope="module")
def collision_run(tmp_path_factory):
    """The one run directory every payload test in this module reads,
    produced by a real scan -- built once, since every claim here reads
    the same corpus.

    Steps: write each file in COLLISION_FILES into a fresh repository
    folder, then run the product's own scan over it with the same
    plan-then-bootstrap sequence the map command uses, and return the run
    directory that scan wrote. Because the scanner writes that directory,
    a change in the shape of what it writes reaches these pins rather than
    being hidden behind a fixture that still writes the old shape."""
    base = tmp_path_factory.mktemp("label_collision")
    repo = base / "repo"
    for relative_path, source in COLLISION_FILES.items():
        path = repo / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)  # create api/ and web/ as needed
        path.write_text(source, encoding="utf-8")
    plan = orch.plan(str(repo), out=str(base / "out"))
    result, _model = orch.bootstrap(plan)
    return result.run_dir


@pytest.fixture(scope="module")
def nodes(collision_run):
    """The real payload: the run's own files, read back through
    `build_data()` -- the same function `render_screen()` calls to build
    the page's payload, and the same function `standalone_page()` reaches
    by calling `render_screen()` in turn. Reading through anything else
    would prove a property of a path the real page build never takes."""
    return build_data(str(collision_run))["nodes"]


# ── the fixture actually collides ───────────────────────────────────────
def test_p0_the_fixture_actually_collides(nodes):
    """Proves the corpus's own precondition, apart from every other
    claim: at least two node ids must share a basename, or every label
    pin below would pass vacuously on a corpus that quietly lost its
    collision."""
    # the final path segment of each id, split from the right so a
    # nested id splits only once
    basenames = [n["id"].rsplit("/", 1)[-1] for n in nodes]
    # how many ids share each basename
    counts = collections.Counter(basenames)
    colliding = [name for name, count in counts.items() if count >= 2]
    assert colliding, "the fixture must carry a shared basename: " \
                      + str(counts)


# ── labels are pairwise unique ──────────────────────────────────────────
def test_p1_node_labels_are_pairwise_unique_across_the_run(nodes):
    """Reds when the producer is reverted: with no `label` field, or with
    a `label` that repeats, two different files would read as the same
    name."""
    labels = [n["label"] for n in nodes]
    assert len(labels) == len(set(labels)), labels


# ── every label is a segment-suffix of its own id ───────────────────────
def test_p2_each_label_is_a_segment_suffix_of_its_own_id(nodes):
    """Reds when the producer invents a name the file does not have.
    Compares whole path segments, never a raw string ending: "p/app.py"
    must not count as a suffix of "help/app.py"."""
    for n in nodes:
        id_segments = _segments(n["id"])
        label_segments = _segments(n["label"])
        # a label can never have MORE segments than the id it names.
        # Checked before the slice below rather than left to it: a
        # longer label would make that slice's index negative, which
        # counts from the right and would compare the wrong segments.
        assert len(label_segments) <= len(id_segments), (n["id"],
                                                         n["label"])
        # the id's own trailing segments, the same count as the label's
        tail = id_segments[len(id_segments) - len(label_segments):]
        assert tail == label_segments, (n["id"], n["label"])


# ── every label is the shortest unique suffix ───────────────────────────
def test_p3_each_label_is_the_shortest_segment_suffix_that_stays_unique(
        nodes):
    """Reds when someone "fixes" the collision by emitting the full path
    for every file: a label longer than it needs to be is exactly as
    wrong as one that is too short, because it breaks the promise that
    the shortest honest name is always shown."""
    all_segments = [_segments(n["id"]) for n in nodes]
    for i, n in enumerate(nodes):
        label_length = len(_segments(n["label"]))
        if label_length <= 1:
            # one segment is already the shortest possible candidate;
            # nothing shorter exists to check
            continue
        shorter = label_length - 1
        # this node's own candidate one segment shorter than its label
        this_candidate = all_segments[i][-shorter:]
        # minimality: that shorter candidate must already collide with
        # some OTHER node's own same-length candidate — that collision
        # is why the label had to grow one segment longer
        collides = any(
            j != i and len(all_segments[j]) >= shorter
            and all_segments[j][-shorter:] == this_candidate
            for j in range(len(nodes)))
        assert collides, (n["id"], n["label"])


# ── the rail's shipped source ───────────────────────────────────────────
def test_p4_control_the_reader_really_sees_the_rails_wiring():
    """The control for both rail-source pins below: a reader that returns an
    empty or wrong slice would pass every absence assertion for free.
    This one fails if the slice is wrong."""
    body = _init_js_source()
    assert "function boot()" in body
    assert len(body) > 2000, len(body)


def test_p4_the_rails_source_does_not_re_truncate_the_id():
    """Reds when `_init_js.py` slices the bare filename back out of the
    id instead of reading the field the producer already computed."""
    body = _init_js_source()
    assert not _TRUNCATION_RE.search(body), body


def test_p4_the_rails_source_reads_the_label_field():
    """The absence check above only proves the truncation is absent;
    this proves the right replacement is there -- a rail hub row must be
    built from the node's own label field, not merely from something
    that is not a truncation."""
    body = _init_js_source()
    assert re.search(r"label:\s*n\.label\b", body), body


# ── the entry list's shipped source ─────────────────────────────────────
def test_p5_control_the_reader_really_sees_the_entry_list():
    """The control for both entry-list pins below: a reader that returns an
    empty or wrong slice would pass every absence assertion for free.
    This one fails if the slice is wrong."""
    body = _entry_list_js()
    assert "_renderEmpty(" in body
    assert "Entry points" in body
    assert len(body) > 300, len(body)


def test_p5_the_entry_lists_source_does_not_re_truncate_the_id():
    """Reds when `graph.js`'s entry-card builder re-truncates the id
    instead of reading the field the producer already computed. Scoped
    to `_renderEmpty` alone, never the whole `SingleGraph` class: the
    class's other diagrams draw a single seed's own neighbourhood and
    truncate independently of the entry list's own label field."""
    body = _entry_list_js()
    assert not _TRUNCATION_RE.search(body), body


def test_p5_the_entry_lists_source_reads_the_label_field():
    """The absence check above only proves the truncation is absent;
    this proves the right replacement is there -- an entry card's name
    cell must be built from the node's own label field, not merely from
    something that is not a truncation."""
    body = _entry_list_js()
    assert re.search(r"esc\(\s*n\.label\s*\)", body), body


# ── the places still shortening a path are counted, not described ───────
# The two screens above are the only ones that read the label field: the
# rest of the shell cuts a path down to its filename, and those sites
# draw into fixed character budgets, so a change to them has to be looked
# at on the drawn screen. For those sites the only honest guard is a COUNT.
# The pins above are scoped to one method each so they do not fail on the
# sites left alone, and that
# scoping stays truthful only while those sites are counted -- written
# prose about them cannot fail, so a sixteenth could appear with nothing
# going red. An exact count makes adding one deliberate.
REMAINING_TRUNCATIONS = 15      # graph.js 10, library.js 4, wholemap.js 1


def _shell_sources():
    """Every shipped module of the screen, as text, comment-stripped.

    Steps: take the package's own directory, read each JavaScript module
    and Python module in it, and strip comments so prose mentioning a
    truncation is never counted as one. Returns the file's name mapped to
    its text."""
    package_dir = Path(_init_js.__file__).parent
    sources = {}
    # sorted so a failure lists the modules in the same order every run
    for path in sorted(package_dir.glob("*.js")) + \
            sorted(package_dir.glob("*.py")):
        sources[path.name] = _strip_comments(
            path.read_text(encoding="utf-8"))
    return sources


def test_p6_the_sites_still_shortening_a_path_are_exactly_counted():
    """Reds when a sixteenth place starts cutting a path down to its
    filename, and equally when one is fixed without the count being
    updated -- either way the change becomes deliberate.

    This pin needs no separate control: a reader that saw no files at all
    would count zero, which is not fifteen, so it cannot pass on an empty
    read the way an absence check can."""
    per_module = {}
    for name, text in _shell_sources().items():
        # the same truncation the two labelled screens do not perform
        hits = len(_TRUNCATION_RE.findall(text))
        if hits:
            per_module[name] = hits
    total = sum(per_module.values())
    assert total == REMAINING_TRUNCATIONS, (
        "places still shortening a path to its filename: expected %d, "
        "found %d -- %s. A new one is a product decision: fix it to read "
        "the computed name, or raise this count on purpose."
        % (REMAINING_TRUNCATIONS, total, per_module))


def test_p6_control_the_reader_really_sees_the_shell_modules():
    """Proves the census reads the real shipped modules: the screen's own
    graph, library and whole-map modules must all be among the files
    read, or the count above is measuring the wrong directory."""
    names = set(_shell_sources())
    for expected in ("graph.js", "library.js", "wholemap.js",
                     "_init_js.py"):
        assert expected in names, (expected, sorted(names))
