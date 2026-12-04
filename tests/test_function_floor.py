"""The UrCode Library's function floor, pinned at the screen's own payload
builder: every file's node lists its functions in source order with name,
kind, signature, line and doc, and for each function the files that call
it with their site counts, in the inversion contract's order.

Five states stay distinct in the payload itself: a real zero (callers is
an empty list), a language with no call lane (callers absent, and one
file-level sentence), a name more than one file in its language's pool
defines (ambiguous_definers, added beside whatever callers were
recorded), a name defined twice in one file (both rows carry the name's
callers and the group's lines), and a name shorter than the engine traces
(callers absent, the run's bound recorded, no other caller state).

Which list a row lands in is decided by its KIND: a definition -- a function,
a method, a class, a type -- is listed in node.fns, and a row that defines
nothing a reader opens (a table, an index) sits in node.others. Every row the
scan extracted appears in exactly one of the two lists.

⚠ MEMBERSHIP IS NOT DECIDED BY CALL EVIDENCE. A class nobody constructs is
listed exactly like one something does, so a base class that is only
inherited from is never filed beneath the subclasses that inherit from it.

Driven through the real pipeline, so what is pinned is what the Library
pane receives.
"""
import json
from pathlib import Path

import pytest

from ambitgraph.config import ScanConfig
from ambitgraph.omniscient_next import build_data
from ambitgraph.omniscient_next import _ROW_RENAMES
from ambitgraph.pipeline import advance
from ambitgraph.symbols import SYMBOL_ROW_FIELDS

import _samples  # tests/_samples.py

#: Keys the function FLOOR adds to a row beyond the symbol's own declared
#: fields. Named here rather than derived, because deriving them would mean
#: re-implementing the floor's routing inside its own test — and then the test
#: could not disagree with it. Each is a fact about a NAME's relationship to
#: the file, which is why the floor computes it and the extractor cannot:
#:
#:   short_name_min  the lane's trace bound, printed when a name is too short
#:                   for the lane to have traced its callers at all
#:
#: A floor key missing from this set reds the assertion below with the key
#: named, which is the signal to add it here WITH ITS REASON or to ask why the
#: floor is adding it.
FLOOR_ADDED_KEYS = frozenset({"short_name_min"})


@pytest.fixture
def floor_out(tmp_path, no_git):
    """Scan a repo where app.py calls util.helper twice and util.shared
    once, calls twin (defined by both one.py and two.py), rerun (defined
    twice in redef.py) and draw.render (a name two JavaScript files also
    define) and tiny.add (a name shorter than the engine traces); cli.py
    calls util.shared and redef.rerun; util.unused is never called;
    model.py holds a class; tool/main.sh is a language with no call lane.
    Return the run directory."""
    repo = tmp_path / "repo"
    files = {
        "pkg/__init__.py": "",
        "pkg/util.py": ('def helper(x):\n    """Add one."""\n'
                        "    return x + 1\n\n\n"
                        "def unused():\n    return 0\n\n\n"
                        "def shared():\n    return 2\n"),
        "pkg/app.py": ("from pkg.util import helper, shared\n"
                       "from pkg.one import twin\n"
                       "from pkg.redef import rerun\n"
                       "from pkg.draw import render\n"
                       "from pkg.tiny import add\n\n\n"
                       "def main():\n    helper(1)\n    shared()\n"
                       "    twin()\n    rerun()\n    render()\n    add()\n"
                       "    return helper(2)\n"),
        "pkg/draw.py": "def render():\n    return 1\n",
        "pkg/tiny.py": "def add():\n    return 1\n",
        "pkg/model.py": ("class Widget:\n    def paint(self):\n"
                         "        return 1\n"),
        "web/x.js": "function render() {\n  return 1;\n}\n",
        "web/y.js": "function render() {\n  return 2;\n}\n",
        "pkg/cli.py": ("from pkg.util import shared\n"
                       "from pkg.redef import rerun\n\n\n"
                       "def entry():\n    rerun()\n    return shared()\n"),
        "pkg/one.py": "def twin():\n    return 1\n",
        "pkg/two.py": "def twin():\n    return 2\n",
        "pkg/redef.py": ("def rerun():\n    return 1\n\n\n"
                         "def rerun():\n    return 2\n"),
        "tool/main.sh": ("#!/bin/sh\n\nHello() {\n  echo hi\n}\n"),
    }
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8")
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out)
    return out


@pytest.fixture
def floor_run(floor_out):
    """The UrCode page data built from the fixture scan."""
    return build_data(str(floor_out))


def _index(data: dict) -> dict:
    """Node index by file uid."""
    return {node["id"]: position for position, node in enumerate(data["nodes"])}


def _node(data: dict, uid: str) -> dict:
    """The page-data node for one file."""
    return data["nodes"][_index(data)[uid]]


def _function(data: dict, uid: str, name: str) -> dict:
    """The first function row named `name` in the file `uid`."""
    return next(fn for fn in _node(data, uid)["fns"] if fn["name"] == name)


def test_a_file_lists_its_functions_in_source_order(floor_run):
    """util.py's node carries each function's name, kind, signature, line
    and doc, ordered by line."""
    rows = [(fn["name"], fn["kind"], fn["sig"], fn["line"], fn["doc"])
            for fn in _node(floor_run, "pkg/util.py")["fns"]]
    assert rows == [
        ("helper", "function", "def helper(x)", 1, "Add one."),
        ("unused", "function", "def unused()", 6, ""),
        ("shared", "function", "def shared()", 10, ""),
    ]


def test_each_function_names_its_callers_with_site_counts(floor_run):
    """helper's callers are app.py with two sites; shared's are app.py and
    cli.py with one each, ordered by sites then caller; sites is their sum."""
    index = _index(floor_run)
    helper = _function(floor_run, "pkg/util.py", "helper")
    assert helper["callers"] == [[index["pkg/app.py"], 2]]
    assert helper["sites"] == 2
    shared = _function(floor_run, "pkg/util.py", "shared")
    assert shared["callers"] == sorted(
        [[index["pkg/app.py"], 1], [index["pkg/cli.py"], 1]],
        key=lambda pair: (-pair[1], floor_run["nodes"][pair[0]]["id"]))
    assert shared["sites"] == 2


def test_a_function_nobody_calls_is_a_real_zero(floor_run):
    """unused has an empty caller list and zero sites -- a measured zero,
    not an absence."""
    unused = _function(floor_run, "pkg/util.py", "unused")
    assert unused["callers"] == []
    assert unused["sites"] == 0


def test_a_language_without_a_call_lane_says_so_once_per_file(floor_run):
    """main.sh lists Hello with no callers key at all, and its node carries
    one sentence naming the language; a call-lane file carries none."""
    node = _node(floor_run, "tool/main.sh")
    assert [fn["name"] for fn in node["fns"]] == ["Hello"]
    assert "callers" not in node["fns"][0]
    assert "sites" not in node["fns"][0]
    assert node["fn_note"] == (
        "The scan does not trace calls between functions in .sh files, "
        "so no callers are listed here.")
    assert "fn_note" not in _node(floor_run, "pkg/util.py")


def test_a_run_scanned_before_per_name_counts_says_so(floor_out):
    """Strip sites_by_symbol from edges.json as an older engine wrote it:
    call-lane functions then carry no callers key, and each such node says
    the scan predates per-function callers -- never a count rebuilt from
    via_symbols."""
    edges_path = floor_out / "results" / "edges.json"
    edges = json.loads(edges_path.read_text(encoding="utf-8"))
    for row in edges["calls"]:
        del row["sites_by_symbol"]
    edges_path.write_text(json.dumps(edges), encoding="utf-8")
    data = build_data(str(floor_out))
    node = _node(data, "pkg/util.py")
    assert all("callers" not in fn for fn in node["fns"])
    assert node["fn_note"] == (
        "This scan was made before per-function callers were recorded, so "
        "no callers are listed here; scan again to see them.")


def test_an_ambiguous_name_still_resolves_through_its_import(floor_run):
    """twin is defined by both one.py and two.py, so every twin row reports
    that two files define the name. app.py imports it from one.py, and that
    import names a file which really does define it, so the call resolves
    there rather than binding to neither: one.py's row carries the caller,
    two.py's row stays a measured zero, and the ambiguity is still told on
    both."""
    index = _index(floor_run)
    imported = _function(floor_run, "pkg/one.py", "twin")
    assert imported["ambiguous_definers"] == 2
    assert imported["callers"] == [[index["pkg/app.py"], 1]]
    assert imported["sites"] == 1
    other = _function(floor_run, "pkg/two.py", "twin")
    assert other["ambiguous_definers"] == 2
    assert other["callers"] == []
    assert other["sites"] == 0


def test_ambiguity_in_one_language_leaves_another_linked(floor_run):
    """render is defined twice in JavaScript and once in Python: the Python
    row shows its caller and no ambiguity; each JavaScript row carries the
    js pool's definer count."""
    index = _index(floor_run)
    python_render = _function(floor_run, "pkg/draw.py", "render")
    assert python_render["callers"] == [[index["pkg/app.py"], 1]]
    assert "ambiguous_definers" not in python_render
    for uid in ("web/x.js", "web/y.js"):
        assert _function(floor_run, uid, "render")["ambiguous_definers"] == 2


def test_a_name_too_short_to_trace_is_not_a_zero(floor_out, floor_run):
    """add is called from app.py, but the engine traces no name shorter
    than the bound its run recorded: the row carries that bound and no
    callers key, never an empty list that reads as uncalled."""
    edges = json.loads((floor_out / "results" / "edges.json")
                       .read_text(encoding="utf-8"))
    bound = edges["coverage"]["call_name_min_length"]
    assert len("add") < bound
    add = _function(floor_run, "pkg/tiny.py", "add")
    assert add["short_name_min"] == bound
    assert "callers" not in add
    assert "sites" not in add


def test_a_name_defined_twice_in_one_file_speaks_through_one_row(floor_run):
    """redef.py defines rerun twice; a call names the function, not the
    line, so the group tells its callers once. The first traced row carries
    the name's callers, its site count and the group's lines; the row after
    it carries only a pointer back to that line, so no count is told
    twice and the page never has to add two rows together."""
    index = _index(floor_run)
    rows = [fn for fn in _node(floor_run, "pkg/redef.py")["fns"]
            if fn["name"] == "rerun"]
    assert [fn["line"] for fn in rows] == [1, 5]
    designated, follower = rows
    assert designated["same_name_lines"] == [1, 5]
    assert designated["sites"] == 2
    assert sorted(designated["callers"]) == sorted(
        [[index["pkg/app.py"], 1], [index["pkg/cli.py"], 1]])
    assert follower["same_name_of"] == 1
    assert "callers" not in follower
    assert "sites" not in follower
    assert "same_name_lines" not in follower


def test_rows_of_one_name_the_scan_never_traced_join_no_group(
        tmp_path, no_git):
    """shape.cc defines Widget::repaint twice as an overload pair, and this
    lane traces neither: it cannot tell which one a call reaches. Each row
    keeps its own untraced sentence and neither is made to speak for the
    other -- no row points at another's line, and no row claims a group's
    lines, which would hand the reader one count for two functions."""
    out = _scan_files(tmp_path, {
        "shape.h": ("class Widget {\npublic:\n  int repaint();\n"
                    "  int repaint(int n);\n};\n"),
        "shape.cc": ("#include \"shape.h\"\n"
                     "int Widget::repaint() { return 1; }\n"
                     "int Widget::repaint(int n) { return n; }\n"),
    })
    rows = [fn for fn in _node(build_data(str(out)), "shape.cc")["fns"]
            if fn["name"] == "Widget::repaint"]
    assert [fn["untraced"] for fn in rows] == ["name", "name"]
    for fn in rows:
        assert "same_name_of" not in fn
        assert "same_name_lines" not in fn
        assert "callers" not in fn


def test_every_symbol_row_is_in_exactly_one_list(floor_run):
    """model.py's class and its method are both listed, in source order; on
    every node the two lists together hold each extracted symbol once, and
    neither twice.

    The partition is the point, and it holds however many symbols the extractor
    finds: the Python arm reads the file's syntax tree, so a method inside a class
    is a symbol of its own with its own line, not something the class subsumes.

    ⚠ THE PARTITION IS WHAT THIS TEST GUARDS, NOT WHICH LIST A ROW LANDS IN.
    The loop below is the claim: every symbol in exactly one list, never two.
    The two assertions above it are its worked example, and they move when
    membership moves -- a class is listed because it IS a definition, not
    because something calls its name.
    """
    model = _node(floor_run, "pkg/model.py")
    assert [row["name"] for row in model["fns"]] == ["Widget", "paint"]
    assert model["others"] == []
    for node in floor_run["nodes"]:
        assert len(node["fns"]) + len(node["others"]) == node["sy"], node["id"]
        # the totals agreeing is not the whole claim: a name appearing in BOTH lists would still
        # sum correctly if it were counted twice, so the sorting is checked as well as the count
        in_fns = {row["name"] for row in node["fns"]}
        in_others = {row["name"] for row in node["others"]}
        assert not (in_fns & in_others), (node["id"], sorted(in_fns & in_others))


def test_every_kind_the_extractors_emit_is_classified(tmp_path):
    """Scan this repository's test fixtures, which hold sources in every
    language the engine reads: each symbol kind emitted is declared either
    callable or not, never both, so a new kind cannot fall silently into
    others."""
    from ambitgraph.symbols import CALLABLE_KINDS, NON_CALLABLE_KINDS
    # the whole fixtures folder, its page samples under their page names
    fixtures = _samples.every_family()
    out = tmp_path / "out"
    advance(fixtures, ScanConfig(), out)
    symbols = json.loads((out / "results" / "symbols.json")
                         .read_text(encoding="utf-8"))
    emitted = {row["kind"] for f in symbols["files"]
               for row in f.get("symbols") or []}
    assert CALLABLE_KINDS.isdisjoint(NON_CALLABLE_KINDS)
    assert emitted - CALLABLE_KINDS - NON_CALLABLE_KINDS == set()
    assert len(emitted) >= 15


def test_the_entry_object_kinds_derive_from_the_kinds_already_declared():
    """`ENTRY_OBJECT_KINDS` names the non-callable kinds a reader opens as
    their own entry. It is declared beside the two sets it derives from, and
    pinned against both, so it cannot drift from them.

    Three claims, each red on a different mistake: a kind listed as an entry
    object that the engine does not file as non-callable (the subset); a
    CALLABLE kind listed here as well, which would put one row in both
    populations (the disjointness -- every callable is an entry by
    construction, so naming one here is always an error).
    """
    from ambitgraph.symbols import (CALLABLE_KINDS, NON_CALLABLE_KINDS,
                                    ENTRY_OBJECT_KINDS)
    assert ENTRY_OBJECT_KINDS <= NON_CALLABLE_KINDS, (
        "not filed non-callable: %s"
        % sorted(ENTRY_OBJECT_KINDS - NON_CALLABLE_KINDS))
    assert ENTRY_OBJECT_KINDS.isdisjoint(CALLABLE_KINDS), (
        "callable and listed as an entry object: %s"
        % sorted(ENTRY_OBJECT_KINDS & CALLABLE_KINDS))
    assert ENTRY_OBJECT_KINDS, "the set is empty; nothing would be promoted"


def test_no_kind_reaches_the_compact_list_without_a_decision():
    """Every non-callable kind is EITHER an entry object OR named in the
    explicit stays-compact set -- disjoint, and exhaustive over
    `NON_CALLABLE_KINDS`.

    ⚠ WHY BOTH SETS ARE WRITTEN OUT when either could be derived as the other's
    complement. Deriving makes this test unfailable, and an unfailable test is
    the thing it was built to stop. Derive the entries and a kind added to the
    engine later becomes a full entry unasked; derive the compact set and that
    kind drops into "Also defined here" unasked -- which is the silent default
    this pin exists to remove. The apparent duplication IS the mechanism: a new
    kind reds here until someone writes it on one side or the other.

    This is the same guarantee
    `test_every_kind_the_extractors_emit_is_classified` gives one level up,
    where callable-or-not is the question.

    ⚠ IT BINDS THE DECLARATIONS, NOT A STORED ROW. Symbol rows kept from an
    earlier scan can carry a kind this vocabulary no longer names -- renamed,
    or dropped -- and such a row is not a breach of this partition, which
    speaks only about the sets. Its membership degrades conservatively: an
    unrecognised kind matches neither side of the split, so the row lands in
    the compact list rather than crashing or taking a role nobody gave it. A
    quieter page than it should be, never a wrong one.
    """
    from ambitgraph.symbols import (NON_CALLABLE_KINDS, ENTRY_OBJECT_KINDS,
                                    COMPACT_ONLY_KINDS)
    assert ENTRY_OBJECT_KINDS.isdisjoint(COMPACT_ONLY_KINDS), (
        "on both sides: %s"
        % sorted(ENTRY_OBJECT_KINDS & COMPACT_ONLY_KINDS))
    undecided = NON_CALLABLE_KINDS - ENTRY_OBJECT_KINDS - COMPACT_ONLY_KINDS
    assert undecided == set(), (
        "non-callable kinds on neither side -- decide each: %s"
        % sorted(undecided))
    stray = (ENTRY_OBJECT_KINDS | COMPACT_ONLY_KINDS) - NON_CALLABLE_KINDS
    assert stray == set(), (
        "decided here but not filed non-callable: %s" % sorted(stray))


def test_every_symbol_row_is_in_exactly_one_list_on_this_repository(
        tmp_path):
    """Scan the repository this test lives in and hold the same partition
    on every node of a real run."""
    repo = Path(__file__).resolve().parents[1]
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out)
    for node in build_data(str(out))["nodes"]:
        assert len(node["fns"]) + len(node["others"]) == node["sy"], node["id"]


def test_the_five_states_are_distinct_in_the_payload(floor_run):
    """A real zero, a no-call-lane function, an ambiguous name, a
    same-file group and a name too short to trace each carry a shape no
    other state carries."""
    shapes = [_state_shape(floor_run, "pkg/util.py", "unused"),
              _state_shape(floor_run, "tool/main.sh", "Hello"),
              _state_shape(floor_run, "pkg/one.py", "twin"),
              _state_shape(floor_run, "pkg/redef.py", "rerun"),
              _state_shape(floor_run, "pkg/tiny.py", "add")]
    assert len(set(shapes)) == 5


def _state_shape(data: dict, uid: str, name: str) -> tuple:
    """Which caller-state keys one function row and its node carry."""
    fn = _function(data, uid, name)
    return ("callers" in fn, "ambiguous_definers" in fn,
            "same_name_lines" in fn, "short_name_min" in fn,
            "untraced" in fn, "fn_note" in _node(data, uid))


def test_an_untraced_function_is_distinct_from_every_other_state(
        tmp_path, no_git, floor_run):
    """A never-resolved function's shape matches none of the five other
    states' shapes."""
    untraced = build_data(str(_scan_files(tmp_path, _UNTRACED_FILES)))
    others = {_state_shape(floor_run, uid, name) for uid, name in (
        ("pkg/util.py", "unused"), ("tool/main.sh", "Hello"),
        ("pkg/one.py", "twin"), ("pkg/redef.py", "rerun"),
        ("pkg/tiny.py", "add"))}
    assert _state_shape(untraced, "web/view.js", "repaint") not in others


def test_a_short_name_carries_no_other_caller_state(tmp_path, no_git):
    """A short name defined twice in one file and also in a second file
    carries only its short-name bound: the group and ambiguity states
    describe traced names, and this one is not traced."""
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text(
        "def get():\n    return 1\n\n\ndef get():\n    return 2\n",
        encoding="utf-8")
    (repo / "pkg" / "b.py").write_text("def get():\n    return 3\n",
                                       encoding="utf-8")
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out)
    data = build_data(str(out))
    # ⛔ The permitted keys are DERIVED from the producer's declaration, which
    # the projection enumerates, rather than typed out as an exact set. A
    # hand-typed set would be a second whitelist beside the declaration, and
    # it would red whenever a field is declared rather than on a defect.
    #
    # A longer retyped list has the same flaw: the projection keeps no
    # hand-typed list of its own, and a retyped one would red again the day
    # one more field is declared.
    declared = {_ROW_RENAMES.get(f, f) for f in SYMBOL_ROW_FIELDS}
    for uid in ("pkg/a.py", "pkg/b.py"):
        for fn in _node(data, uid)["fns"]:
            # BOTH DIRECTIONS: nothing unaccounted for, and the
            # unconditional core present. A subset check alone would pass a row
            # that carried only `name`.
            unaccounted = set(fn) - declared - FLOOR_ADDED_KEYS
            assert not unaccounted, (
                "a function row carries keys no declaration accounts for: %r "
                "(uid %s). Either an arm emits a field nobody declared, or the "
                "floor adds a key that belongs in FLOOR_ADDED_KEYS with its "
                "reason." % (sorted(unaccounted), uid))
            assert {"name", "kind", "sig", "line"} <= set(fn), (uid, fn)


def _per_caller_sites(data: dict, node: dict) -> dict:
    """Sum a node's per-function callers, plus the calls it could not match
    to a listed function, back to one count per calling file uid. A
    same-name group carries its callers on its designated row alone, so
    reading every row counts each name exactly once."""
    totals = {}
    pairs = [pair for fn in node["fns"]
             for pair in fn.get("callers", [])]
    pairs += node.get("unattributed", [])
    for caller_index, sites in pairs:
        caller = data["nodes"][caller_index]["id"]
        totals[caller] = totals.get(caller, 0) + sites
    return totals


def _contract(edges: dict, uid: str) -> dict:
    """edges.json's called_by contract for one file: caller_unit -> n_sites
    over every call row whose callee_unit is that file."""
    return {row["caller_unit"]: row["n_sites"] for row in edges["calls"]
            if row["callee_unit"] == uid}


def _scan_files(tmp_path, files: dict) -> Path:
    """Write `files` into a fresh repo, scan it, and return the run
    directory. Its own folders, so a test that also uses the shared
    fixture never reuses that scan's inventory."""
    repo = tmp_path / "scan-repo"
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8")
    out = tmp_path / "scan-out"
    advance(repo, ScanConfig(), out)
    return out


_CPP_FILES = {
    "helper.cc": ("namespace shapes {\nint clamp_width(int w) { return w; }\n"
                  "int run(int w) { return w; }\n}\n"),
    "use.cc": ("namespace shapes {\nint scale(int w) { return clamp_width(w); }"
               "\n}\n"),
}


def test_a_cpp_namespace_call_lands_on_the_qualified_function(
        tmp_path, no_git):
    """use.cc calls clamp_width inside namespace shapes; helper.cc lists it
    as shapes::clamp_width, and that row carries the caller, with nothing
    left unattributed."""
    data = build_data(str(_scan_files(tmp_path, _CPP_FILES)))
    index = _index(data)
    row = _function(data, "helper.cc", "shapes::clamp_width")
    assert row["callers"] == [[index["use.cc"], 1]]
    assert _node(data, "helper.cc").get("unattributed", []) == []


def test_a_qualified_cpp_name_is_short_by_its_last_part(tmp_path, no_git):
    """shapes::run is long as written, but the engine traces the part after
    the last '::', which is shorter than the bound."""
    data = build_data(str(_scan_files(tmp_path, _CPP_FILES)))
    row = _function(data, "helper.cc", "shapes::run")
    assert row["short_name_min"] == 4
    assert "callers" not in row


def test_a_struct_sharing_a_functions_name_joins_no_call_group(tmp_path, no_git):
    """a.c defines both `struct stats` and `int stats(void)`; b.c calls the
    function.

    THE STRUCT IS LISTED WITH THE DEFINITIONS, because membership is decided
    by what a symbol IS and not by whether anything calls its name. It still
    joins no same-name group: a group is CALL ATTRIBUTION -- it speaks for
    every line a name was defined on and hands the callers to one designated
    row -- and a struct is not a thing a call reaches. So the caller belongs
    to the function alone.

    ⚠ TWO DEFINITIONS SHARING A NAME IS THE CASE THAT MAKES THIS LOAD-BEARING.
    Listing the struct beside the function puts both in reach of the grouping,
    and a struct lending its line to a group that speaks for a callable would
    attribute a call to a shape. The assertions below cover both the group's
    absence and the caller attribution, which is asserted rather than only
    described.
    """
    data = build_data(str(_scan_files(tmp_path, {
        "a.c": ("struct stats { int x; };\n\n"
                "int stats(void) { return 1; }\n"),
        "b.c": "int stats(void);\nint go(void) { return stats(); }\n",
    })))
    node = _node(data, "a.c")
    rows = [row for row in node["fns"] if row["name"] == "stats"]
    assert sorted(row["kind"] for row in rows) == ["function", "struct"], (
        "both definitions are listed: %r" % [r["kind"] for r in rows])
    assert [row for row in node["others"] if row["name"] == "stats"] == [], (
        "the struct is still filed under the also-defined list")
    function = next(row for row in rows if row["kind"] == "function")
    struct = next(row for row in rows if row["kind"] == "struct")
    # the group never formed: neither row speaks for the other's line, and
    # neither was sent to the other to be read there
    for row in (function, struct):
        assert "same_name_lines" not in row, row["kind"]
        assert "same_name_of" not in row, row["kind"]
    # and the caller is the function's alone, asserted here rather than
    # inferred from the group's absence
    assert function.get("callers"), "the function lost its caller"
    assert "callers" not in struct, "a caller reached the struct"
    assert "sites" not in struct, "a call site was counted against the struct"


def test_two_definitions_of_one_name_are_never_both_credited_with_its_callers(
        tmp_path, no_git):
    """Two classes of one name, with no callable sharing it, and an outside
    caller: NEITHER is handed the name's callers, so the call is counted once
    rather than twice.

    ⚠ IT PINS THE OUTCOME, NOT THE LAYER THAT PRODUCES IT, and that is a
    deliberate, measured choice. TWO layers could deliver this
    absence. The producer refuses to hand a name's callers to a definition
    unless the name is its own -- no callable sharing it and no second
    definition either. Upstream of that, the CALL RESOLVER never links a call
    to a name the target file defines twice: measured on this very fixture,
    the lane records one call row (use.py -> lone.py via Gadget) and none for
    Widget at all.

    So the resolver provides the absence and the producer's condition is
    never reached. Reverting that condition does NOT red this test -- measured,
    not assumed. It is pinned at the outcome anyway, because the page's claim
    is "one call is credited once" however the layers divide the work, and a
    resolver that later links such names would meet a producer that still
    refuses to double-credit. A pin on the condition alone would red the day
    the resolver changed, while the page stayed correct.

    ⚠ THE CONTROL ARM IS A PREMISE, NOT A COURTESY. The twin assertion is an
    ABSENCE, and an absence is satisfied just as well by attribution being off
    entirely -- by a lane that never resolves a construction, by a fixture
    nothing calls, by a scan that read neither file. So a LONE definition of
    its own name, constructed from the same outside file, is asserted to carry
    its callers FIRST. If that fails, this fixture cannot exercise the claim
    and says so, instead of passing while proving nothing.
    """
    data = build_data(str(_scan_files(tmp_path, {
        # two module-level definitions of one name, which a type-checking
        # guard produces in ordinary code
        "twin.py": ("from typing import TYPE_CHECKING\n"
                    "\n"
                    "if TYPE_CHECKING:\n"
                    "    class Widget:\n"
                    "        pass\n"
                    "else:\n"
                    "    class Widget:\n"
                    "        pass\n"),
        "lone.py": "class Gadget:\n    pass\n",
        "use.py": ("from twin import Widget\n"
                   "from lone import Gadget\n"
                   "\n"
                   "\n"
                   "def build():\n"
                   "    return Widget(), Gadget()\n"),
    })))

    lone_rows = [row for row in _node(data, "lone.py")["fns"]
                 if row["name"] == "Gadget"]
    assert len(lone_rows) == 1, [r["kind"] for r in lone_rows]
    assert lone_rows[0].get("callers"), (
        "premise: a LONE definition carries no callers either, so this scan "
        "attributes nothing to any definition and the twin case below would "
        "pass for the wrong reason")

    twins = [row for row in _node(data, "twin.py")["fns"]
             if row["name"] == "Widget"]
    assert len(twins) == 2, (
        "premise: the scan found %d rows named Widget, not two"
        % len(twins))
    # the mirror, asserted both ways: no row carries them, and the total
    # credited across the name is zero rather than merely "not two"
    for row in twins:
        assert "callers" not in row, "a caller was credited to a twin"
        assert "sites" not in row, "a site was counted against a twin"
    credited = sum(len(row.get("callers") or ()) for row in twins)
    assert credited == 0, (
        "the name's callers are credited %d times across its two "
        "definitions" % credited)


def test_a_resolved_call_to_a_twice_defined_name_is_credited_at_most_once(
        tmp_path, no_git):
    """The producer, fed a resolved call to a name its file defines twice,
    credits that call to AT MOST ONE row.

    ⚠ WHY THIS IS PINNED AT THE ARTIFACT BOUNDARY AND NOT END TO END. The
    producer does not consume the resolver; it consumes STORED ARTIFACTS. A
    full scan cannot reach this state, because the resolver declines to link a
    call to a name its target file defines twice -- so an end-to-end fixture
    starves the producer of the input whose handling is in question, and
    passes however the producer behaves.

    The input below is well-formed by the producer's contract: a real scan's
    own artifacts, with ONE call row added naming a symbol the file defines
    twice. Whether the resolver would emit it is not the question -- the
    producer is answerable over its input contract, not over one composition
    of the system, and the two layers are free to change independently.

    The control arm is kept: a lone definition of its own name still carries
    its caller, so this cannot pass by attribution being off entirely.
    """
    run = _scan_files(tmp_path, {
        "twin.py": ("from typing import TYPE_CHECKING\n"
                    "\n"
                    "if TYPE_CHECKING:\n"
                    "    class Widget:\n"
                    "        pass\n"
                    "else:\n"
                    "    class Widget:\n"
                    "        pass\n"),
        "lone.py": "class Gadget:\n    pass\n",
        "use.py": ("from twin import Widget\n"
                   "from lone import Gadget\n"
                   "\n"
                   "\n"
                   "def build():\n"
                   "    return Widget(), Gadget()\n"),
    })

    edges_path = run / "results" / "edges.json"
    edges = json.loads(edges_path.read_text(encoding="utf-8"))
    before = [row for row in edges["calls"]
              if "Widget" in (row.get("via_symbols") or ())]
    assert before == [], (
        "premise: the scan already linked a call to Widget, so this test is "
        "no longer adding the state it means to add: %r" % before)
    # the row a resolver WOULD write if it linked such a name
    edges["calls"].append({"caller_unit": "use.py", "callee_unit": "twin.py",
                           "n_sites": 1, "first_site": 6,
                           "via_symbols": ["Widget"],
                           "sites_by_symbol": {"Widget": 1}})
    edges_path.write_text(json.dumps(edges), encoding="utf-8")

    data = build_data(str(run))
    lone_rows = [row for row in _node(data, "lone.py")["fns"]
                 if row["name"] == "Gadget"]
    assert lone_rows and lone_rows[0].get("callers"), (
        "premise: the control definition carries no callers, so attribution "
        "is off entirely and the assertion below would hold for the wrong "
        "reason")

    twins = [row for row in _node(data, "twin.py")["fns"]
             if row["name"] == "Widget"]
    assert len(twins) == 2, (
        "premise: %d rows named Widget, not two" % len(twins))
    credited = sum(len(row.get("callers") or ()) for row in twins)
    assert credited <= 1, (
        "one resolved call is credited to %d of the name's definitions; "
        "each would print its own caller sentence for the same call"
        % credited)


_UNTRACED_FILES = {
    "web/view.js": "class View {\n  repaint() {\n    return 1;\n  }\n}\n",
    "web/main.js": "function start() {\n  return repaint();\n}\n",
    "shape.cc": ("class Widget {\npublic:\n  int draw();\n};\n"
                 "int Widget::draw() { return 1; }\n"),
    "store.rb": "class Store\n  def update\n    1\n  end\nend\n",
}


@pytest.mark.parametrize("uid, name, reason", [
    ("web/view.js", "repaint", "kind"),
    ("shape.cc", "Widget::draw", "name"),
    ("store.rb", "update", "name"),
])
def test_a_function_the_engine_never_resolves_says_so(
        tmp_path, no_git, uid, name, reason):
    """A JavaScript method (a kind no pool resolves to), a C++ class member
    and a Ruby method named like a core method (names their lanes hold
    back) carry untraced with the reason and no callers key: an empty
    caller list would claim a measurement the scan never made."""
    data = build_data(str(_scan_files(tmp_path, _UNTRACED_FILES)))
    row = _function(data, uid, name)
    assert row["untraced"] == reason
    assert "callers" not in row
    assert "sites" not in row


def test_the_run_names_the_call_limits_of_its_languages(floor_run):
    """The page data carries one list of run-level call-tracing limits for
    the languages the scan read. This run read Python and JavaScript, so it
    names what neither lane follows: a call made on an object, a call
    written through a namespace, and a call reaching a name through a file
    that only passes it along. A call written module.name() IS traced, so
    no sentence claims otherwise."""
    sentences = [row["sentence"] for row in floor_run["call_limits"]]
    assert ("In Python files, calls on objects (object.name()) are not "
            "traced.") in sentences
    assert ("In JavaScript and TypeScript files, calls written as "
            "namespace.name() are not traced.") in sentences
    assert ("A call to a name imported through a file that only re-exports "
            "it is not traced.") in sentences
    assert not [line for line in sentences if "module.name()" in line]


def test_a_limit_two_lanes_share_is_told_once_and_credited_to_both(floor_run):
    """The short-alias sentence is produced identically by Python and
    JavaScript. It appears ONCE in the run's list, and its row names BOTH
    lanes -- crediting it to whichever lane was walked first would state a
    scope narrower than the conditions that produce it, and a reader
    filtering that lane's limits would lose a sentence the lane carries.
    The run-level cap sentence belongs to no lane, so its lanes is empty."""
    rows = floor_run["call_limits"]
    shared = [row for row in rows
              if row["sentence"].startswith("A call made through a local "
                                            "alias shorter than")]
    assert len(shared) == 1, "a sentence two lanes share is told once"
    assert sorted(shared[0]["lanes"]) == ["js", "py"]
    # every row carries the key, and a lane-scoped row names a real lane
    for row in rows:
        assert isinstance(row["lanes"], list)
        assert all(lane in ("py", "js") for lane in row["lanes"])


def test_a_file_carries_the_limits_of_its_own_lane(floor_run):
    """A file page should not make its reader sift the whole run's limits
    for the ones that bear on the file in front of them, so each file
    carries its own lane's sentences. They are the SAME strings the run
    lists, so no reader meets two wordings of one limit, and a lane with
    nothing to disclose carries no key at all rather than an empty
    string."""
    rows = floor_run["call_limits"]
    python_file = _node(floor_run, "pkg/util.py")
    assert "In Python files, calls on objects (object.name()) are not " \
           "traced." in python_file["lane_note"]
    javascript_file = _node(floor_run, "web/x.js")
    assert "namespace.name() are not traced." in javascript_file["lane_note"]
    # SET EQUALITY, not containment: a file's note holds exactly the
    # sentences of the rows carrying that file's lane -- no more, so it
    # cannot pick up another lane's limit, and no fewer, so it cannot
    # quietly drop one the lane really has. This is a GUARD rather than a
    # restatement: the note is still composed by the lane producer while
    # the rows are built by the run's own walk, so the two CAN disagree,
    # which is what makes the equality evidence instead of a tautology.
    for node in floor_run["nodes"]:
        note = node.get("lane_note")
        if note is None:
            continue
        assert note != ""
        of_this_lane = {row["sentence"] for row in rows
                        if node["lang"] in row["lanes"]}
        assert of_this_lane, node["id"]
        assert set(_lane_note_sentences(note, rows)) == of_this_lane, node["id"]
    # the shell lane traces no calls at all, which its own fn_note already
    # says; a partial-lane note would be a second, softer answer
    assert "lane_note" not in _node(floor_run, "tool/main.sh")


def _lane_note_sentences(note: str, rows: list) -> list:
    """The run-level sentences a joined lane_note is made of.

    lane_note is one string built by joining sentences with a space, so
    recovering them means matching the run's own rows against it rather
    than splitting on punctuation -- a sentence carries full stops of its
    own and a split would cut it into pieces that match nothing."""
    return [row["sentence"] for row in rows if row["sentence"] in note]


def test_the_page_carries_what_the_scan_never_read(tmp_path, no_git):
    """A function the page shows with no callers may simply live in a repo
    whose callers were never read, so the page carries the run's own record
    of what it left out: the total, and one row per bound that actually
    excluded something. A bound that excluded nothing is not listed -- the
    reader wants what was missed, not the whole rulebook -- and the rows
    account for the total between them."""
    out = _scan_files(tmp_path, {
        "pkg/util.py": "def helper():\n    return 1\n",
        "notes.txt": "plain text the scan does not read\n",
        "readme.md": "# not read either\n",
        "vendor/thing.js": "function a() { return 1; }\n",
    })
    read_coverage = build_data(str(out))["read_coverage"]
    assert read_coverage["known"] is True
    assert read_coverage["excluded"] == 3
    assert read_coverage["bounds"]
    for row in read_coverage["bounds"]:
        assert row["excluded"] > 0
        assert row["description"]
    assert sum(row["excluded"] for row in read_coverage["bounds"]) == 3


def test_a_run_that_never_measured_its_bounds_says_unknown(floor_out):
    """A scan predating the exclusion record cannot claim it excluded
    nothing, so the page reports the absence as unknown rather than
    manufacturing a zero a reader would trust."""
    edges_path = floor_out / "results" / "edges.json"
    edges = json.loads(edges_path.read_text(encoding="utf-8"))
    edges["coverage"]["coverage_bounds"] = {
        "declared": False,
        "note": "coverage bounds were not recorded by this scan — it "
                "predates declaration; exclusions unknown"}
    edges_path.write_text(json.dumps(edges), encoding="utf-8")
    read_coverage = build_data(str(floor_out))["read_coverage"]
    assert read_coverage["known"] is False
    assert "unknown" in read_coverage["note"]
    assert "excluded" not in read_coverage


def test_a_limit_counted_by_the_run_is_told_only_when_it_happened(floor_run):
    """The re-export sentence carries a number the engine counted, so it is
    told only by a run that counted one. Nothing in this fixture imports a
    name from a package that merely passes it along, so the page says
    nothing about it rather than printing a zero."""
    assert not [row for row in floor_run["call_limits"]
                if "not followed to the file that defines it" in row["sentence"]]


def test_a_call_a_re_exporting_package_hides_is_counted_and_named(
        tmp_path, no_git):
    """pkg/__init__.py only passes helper along from pkg.util, so app.py's
    import of helper from the package reaches no definition there. The run
    counts such calls, and the page names that count in its limits rather
    than leaving the reader to wonder why helper shows no caller."""
    out = _scan_files(tmp_path, {
        "pkg/__init__.py": "from pkg.util import helper\n",
        "pkg/util.py": "def helper():\n    return 1\n",
        "app.py": ("from pkg import helper\n\n\n"
                   "def main():\n    return helper()\n"),
    })
    edges = json.loads((out / "results" / "edges.json")
                       .read_text(encoding="utf-8"))
    counted = edges["coverage"]["py_call_not_defined_in_target"]
    assert counted == 1
    assert ("1 call in Python files imports a name from a package that "
            "only re-exports it, and is not followed to the file that "
            "defines it.") in [row["sentence"] for row
                               in build_data(str(out))["call_limits"]]


def _broken_python(count: int) -> dict:
    """A repo of one readable Python file and `count` files no parser accepts.

    @param count: how many unparseable Python files the repo holds (int)
    @return: each file's repo-relative path and its text (dict)
    """
    files = {"pkg/__init__.py": "", "pkg/fine.py": "def helper():\n    return 1\n"}
    for number in range(count):
        files["pkg/broken_%d.py" % number] = "def broken(:\n    return\n"
    return files


def test_one_unparsed_python_file_says_the_calls_from_it_are_not_traced(
        tmp_path, no_git):
    """One unparsed Python file reads "1 Python file could not be parsed, so calls from it are not traced."

    Logic: the Python lane counts the files it could not parse and the run's
    limits say so; the verb follows "calls", which is plural whatever the
    count of files. Two unparsed files are the control: they read the plural
    form of the same sentence. Each sentence is read from the run's
    call_limits and from the lane note of the readable Python file.
    """
    sentences = {}
    for count in (1, 2):
        data = build_data(str(_scan_files(tmp_path / str(count), _broken_python(count))))
        found = [row["sentence"] for row in data["call_limits"]
                 if "could not be parsed" in row["sentence"]]
        assert len(found) == 1, (count, data["call_limits"])
        assert found[0] in _node(data, "pkg/fine.py")["lane_note"], count
        sentences[count] = found[0]
    assert sentences[2] == ("2 Python files could not be parsed, so calls from "
                            "them are not traced."), sentences[2]
    assert sentences[1] == ("1 Python file could not be parsed, so calls from "
                            "it are not traced."), sentences[1]


def _capped_calls(callers: int, targets: int) -> dict:
    """A repo where each of `callers` files calls a function in each of `targets` files.

    @param callers: how many calling files (int)
    @param targets: how many called files each caller reaches (int)
    @return: each file's repo-relative path and its text (dict)
    """
    files = {"pkg/__init__.py": ""}
    for target in range(targets):
        files["pkg/target_%d.py" % target] = "def target_task_%d():\n    return %d\n" % (target, target)
    for caller in range(callers):
        imports = "".join("from pkg.target_%d import target_task_%d\n" % (target, target)
                          for target in range(targets))
        calls = "".join("    target_task_%d()\n" % target for target in range(targets))
        files["pkg/caller_%d.py" % caller] = (imports + "\n\ndef caller_task():\n"
                                              + calls + "    return 0\n")
    return files


def test_one_capped_file_and_a_cap_of_one_take_the_singular(tmp_path, no_git):
    """One file over a cap of one target reads "1 file calls more than 1 other file; only its 1 most-called target is recorded."

    Logic: the run records at most `edge_calls_cap` call targets per file and
    counts the files it cut; the verb after the file count follows that count,
    and "other file", "target" and "is recorded" follow the cap. Two files over
    a cap of two are the control: they read the plural form of the same
    sentence.
    """
    sentences = {}
    for count in (1, 2):
        repo = tmp_path / str(count) / "repo"
        for rel, text in _capped_calls(callers=count, targets=count + 1).items():
            (repo / rel).parent.mkdir(parents=True, exist_ok=True)
            (repo / rel).write_text(text, encoding="utf-8")
        out = tmp_path / str(count) / "out"
        advance(repo, ScanConfig(edge_calls_cap=count), out)
        data = build_data(str(out))
        found = [row["sentence"] for row in data["call_limits"]
                 if "most-called" in row["sentence"]]
        assert len(found) == 1, (count, data["call_limits"])
        sentences[count] = found[0]
    assert sentences[2] == ("2 files call more than 2 other files; only their 2 "
                            "most-called targets are recorded."), sentences[2]
    assert sentences[1] == ("1 file calls more than 1 other file; only its 1 "
                            "most-called target is recorded."), sentences[1]


def test_the_call_lane_is_the_runs_own(floor_out):
    """A run that recorded Python among its languages with no call lane is
    read that way whatever the engine running now declares: util.py's
    functions lose their callers key and the node carries the .py note."""
    edges_path = floor_out / "results" / "edges.json"
    edges = json.loads(edges_path.read_text(encoding="utf-8"))
    edges["coverage"]["languages_absent"]["py"] = 1
    edges_path.write_text(json.dumps(edges), encoding="utf-8")
    node = _node(build_data(str(floor_out)), "pkg/util.py")
    assert all("callers" not in fn for fn in node["fns"])
    assert node["fn_note"] == (
        "The scan does not trace calls between functions in .py files, "
        "so no callers are listed here.")


def _assert_every_call_is_accounted(out: Path):
    """For every node of the run at `out`, per-function callers plus the
    unattributed calls equal edges.json's called_by contract."""
    edges = json.loads((out / "results" / "edges.json")
                       .read_text(encoding="utf-8"))
    data = build_data(str(out))
    for node in data["nodes"]:
        assert _per_caller_sites(data, node) == _contract(edges, node["id"]), \
            node["id"]


def test_the_python_fixture_attributes_every_call(floor_run):
    """Every name the Python fixture calls is a listed function, so no node
    carries unattributed calls."""
    assert [node["id"] for node in floor_run["nodes"]
            if node.get("unattributed")] == []


def test_nothing_left_over_is_not_the_same_as_nothing_looked_at(floor_run):
    """A file whose lane was measured and whose every call landed on a
    listed function carries an EMPTY unattributed list; a file whose
    language has no call lane carries no such key at all. Absent means the
    scan could not look, and a measured nothing must never read as one."""
    measured = _node(floor_run, "pkg/util.py")
    assert measured["unattributed"] == []
    unmeasured = _node(floor_run, "tool/main.sh")
    assert "unattributed" not in unmeasured


def test_every_call_into_a_cpp_file_is_accounted(tmp_path, no_git):
    """No recorded call site into any file of the C++ fixture is dropped
    from the page."""
    _assert_every_call_is_accounted(_scan_files(tmp_path, _CPP_FILES))


def test_every_call_into_this_repositorys_files_is_accounted(tmp_path):
    """Scan this repository: no recorded call site into any of its files is
    dropped from the page, including sites whose name matches no symbol
    row, which the page lists as unattributed."""
    out = tmp_path / "out"
    advance(Path(__file__).resolve().parents[1], ScanConfig(), out)
    _assert_every_call_is_accounted(out)


def test_per_function_callers_compute_the_inversion_contract(
        floor_out, floor_run):
    """For every file, per-function callers summed per calling file equal
    edges.json's called_by contract: every (caller_unit, n_sites) row whose
    callee_unit is that file. Calls within one file are skipped by the
    engine, so they appear on neither side."""
    edges = json.loads((floor_out / "results" / "edges.json")
                       .read_text(encoding="utf-8"))
    for node in floor_run["nodes"]:
        contract = {row["caller_unit"]: row["n_sites"]
                    for row in edges["calls"]
                    if row["callee_unit"] == node["id"]}
        assert _per_caller_sites(floor_run, node) == contract, node["id"]


def test_per_function_callers_match_the_graphs_call_weights(floor_run):
    """The page's call edges and its function list are two readings of one
    fact: per target file and caller, the edge weight equals the sum of
    that caller's per-function sites."""
    nodes = floor_run["nodes"]
    for position, node in enumerate(nodes):
        weights = {nodes[edge["s"]]["id"]: edge["w"]
                   for edge in floor_run["edges"]
                   if edge["k"] == "call" and edge["t"] == position}
        assert _per_caller_sites(floor_run, node) == weights, node["id"]
