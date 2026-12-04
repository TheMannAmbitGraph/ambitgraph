"""THE CALL-ARM GATE -- removing a language from the call lane stops that
language's arm from drawing call edges, from adding its collisions to the
shared ambiguous count, from publishing its call counters, and from appearing
in any coverage map keyed by call-lane language; and turning a language off
the way the import-time assertion requires (its flag and its CALL_TARGET_KINDS
entry together) leaves a scan that completes.

A LangSpec's `call_lane` flag is the one declaration of whether a language
has a call lane: `edges._CALL_LANGS` is derived from it, and the coverage
block reports languages from that set. Each per-language arm of
`build_call_graph` must therefore draw only while its language is in the
set, or a scan reports a language as having no call lane while its call
rows sit in the same artifact.

THE PER-TAG SHAPE. For every tag: build that language's fixture, run the
real three-stage pipeline (build_inventory -> build_symbols_artifact ->
build_edges_artifact), and assert the fixture's one known call row IS
present -- the positive companion, so a fixture that draws nothing fails
here rather than passing below. Then exclude the tag from the set its own
arm reads, rerun the identical fixture, and assert that row is ABSENT.

THE SET EACH ARM READS IS NOT UNIFORM. The per-language arms read
`_CALL_LANGS`; the shared JSP/Java arm reads `_SHARED_POOL_LANGS`, a
separate set derived from the same LangSpec facets (call_lane AND
namespace), so jsp and java are excluded from that set instead. Both
exclusions stand for the same event -- a language dropped from the call
lane -- and only the attribute each arm is wired to differs. The shared
arm is the control: the same exclusion, read through the other derived
set.

FIXTURES. Each is the smallest two- or three-file shape a sibling suite
already proves draws one row for its language: the Python and TypeScript
named-import pairs of test_edges_pycalls.py and test_edges_jscalls.py, the
C prototype/body/caller trio and the Ruby core-name pair of
test_edges_c_calls.py and test_edges_ruby_calls.py, the qualified Go call
of test_edges_go_calls.py, the C++ namespace-tier pair of
test_cpp_call_lane.py, and the Java and JSP unique-name callers of
test_edges_java_calls.py. They are written here with this file's own
`_write`, so the pin depends on no shared fixture tree.
"""
from pathlib import Path

import pytest

from ambitgraph import edges, symbols as sym
from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory


def _write(root: Path, rel: str, text: str) -> Path:
    """Writes `text` to `root/rel`, creating parent directories first."""
    file_path = root / rel
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text(text, encoding="utf-8", newline="\n")
    return file_path


def _artifacts(root: Path):
    """Runs the real three-stage pipeline over `root` -- an inventory
    pass, a symbols pass, then an edges pass -- so a calls row read back
    here is the one the shipped artifact would publish, never a
    hand-built stand-in."""
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    sym_art = sym.build_symbols_artifact(root, inv["manifest"], cfg)
    return sym_art, edges.build_edges_artifact(root, sym_art, cfg)


def _row(calls: list, caller: str, callee: str):
    """Returns the one calls row for this exact (caller, callee) pair, or
    None when the pipeline drew no such row."""
    for row in calls:
        if row["caller_unit"] == caller and row["callee_unit"] == callee:
            return row
    return None


# ===========================================================================
# One fixture builder per call-lane tag. Every builder writes its files
# under `tmp_path` and returns the (caller, callee) pair the pipeline must
# draw when that tag is still part of the call lane.
# ===========================================================================

def _build_py_fixture(tmp_path: Path) -> tuple:
    """Writes the two-file Python pair whose bare-name call site is bound
    by a `from helper_mod import crossFileHelper` that resolves to the
    name's repo-unique definer -- the pair tests/fixtures/pycalls/
    helper_mod.py and caller_import.py, which test_edges_pycalls.py pins."""
    _write(tmp_path, "helper_mod.py", "def crossFileHelper(x):\n    return x\n")
    _write(tmp_path, "caller_import.py",
           "from helper_mod import crossFileHelper\n\n\n"
           "def use():\n    crossFileHelper(1)\n    crossFileHelper(2)\n")
    return ("caller_import.py", "helper_mod.py")


def _build_js_fixture(tmp_path: Path) -> tuple:
    """Writes the two-file TypeScript pair whose bare-name call site is
    bound by a named `import { crossFileHelper } from "./helper_mod"`
    that resolves to the name's repo-unique definer -- the pair
    tests/fixtures/jscalls/helper_mod.ts and caller_import.ts, which
    test_edges_jscalls.py pins."""
    _write(tmp_path, "helper_mod.ts", "export function crossFileHelper(x) {\n  return x;\n}\n")
    _write(tmp_path, "caller_import.ts",
           'import { crossFileHelper } from "./helper_mod";\n\n'
           "function use() {\n  crossFileHelper(1);\n  crossFileHelper(2);\n}\n")
    return ("caller_import.ts", "helper_mod.ts")


def _build_c_fixture(tmp_path: Path) -> tuple:
    """Writes the header/impl/caller trio where a prototype draws no edge
    and the body draws exactly one -- the shape test_edges_c_calls.py's
    depth-guard pin uses."""
    _write(tmp_path, "proto.h",
           "#ifndef PROTO_H\n#define PROTO_H\n"
           "int helper_a(int x);\n#endif\n")
    _write(tmp_path, "impl.c",
           '#include "proto.h"\n\nint helper_a(int x) {\n'
           '    return x + 1;\n}\n')
    _write(tmp_path, "caller.c",
           '#include "proto.h"\n\nint run(int n) {\n'
           '    return helper_a(n);\n}\n')
    return ("caller.c", "impl.c")


def _build_rb_fixture(tmp_path: Path) -> tuple:
    """Writes the lib/caller pair where the core name `merge` is excluded
    from the pool and the long-named `custom_merge` draws instead -- the
    shape test_edges_ruby_calls.py's core-names pin uses."""
    _write(tmp_path, "lib.rb",
           "def merge(other)\n  other\nend\n\n"
           "def custom_merge(other)\n  other\nend\n")
    _write(tmp_path, "caller.rb",
           "def run(a, b)\n  a.merge(b)\n  a.custom_merge(b)\nend\n")
    return ("caller.rb", "lib.rb")


_GO_MOD = "module example.test/golden\n\ngo 1.21\n"


def _build_go_fixture(tmp_path: Path) -> tuple:
    """Writes a go.mod plus a package/caller pair where the caller's own
    import block licenses a qualified call into that package's directory
    -- the shape test_edges_go_calls.py's qualified-call pin uses."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "pkgb/lib.go",
           "package pkgb\n\nfunc Helper() int {\n\treturn 1\n}\n")
    _write(tmp_path, "main.go",
           'package main\n\nimport "example.test/golden/pkgb"\n\n'
           "func run() int {\n\treturn pkgb.Helper()\n}\n")
    return ("main.go", "pkgb/lib.go")


def _build_cpp_fixture(tmp_path: Path) -> tuple:
    """Writes a helper/caller pair sharing one namespace, where the
    namespace tier draws a bare call to a free function it does not
    qualify -- the shape test_cpp_call_lane.py's end-to-end namespace-tier
    pin uses."""
    _write(tmp_path, "helper.cc",
           "namespace shapes {\nint clamp_width(int w) { return w; }\n}\n")
    _write(tmp_path, "use.cc",
           "namespace shapes {\nint scale(int w) { return clamp_width(w); }\n}\n")
    return ("use.cc", "helper.cc")


def _build_jsp_fixture(tmp_path: Path) -> tuple:
    """Writes a Java definer plus a JSP scriptlet declaration whose bare
    call falls straight to the plain unique-name match -- trimmed from
    test_edges_java_calls.py's no-new-shapes golden to the one definer and
    the one declaration line this pin needs."""
    _write(tmp_path, "Alpha.java",
           "public class Alpha {\n"
           "    public static void alphaRun() {}\n"
           "}\n")
    _write(tmp_path, "page.jsp",
           "<%! void pageHelper() { alphaRun(); } %>\n")
    return ("page.jsp", "Alpha.java")


def _build_java_fixture(tmp_path: Path) -> tuple:
    """Writes two Java files in different packages where the caller's
    qualified receiver names a type it never imports, so the
    static-receiver tier refuses and the site falls through to the plain
    unique-name match -- trimmed from test_edges_java_calls.py's
    no-new-shapes golden to the one definer and the one caller this pin
    needs."""
    _write(tmp_path, "src/com/g/Alpha.java",
           "package com.g;\n"
           "public class Alpha {\n"
           "    public Alpha() {}\n"
           "    public static void alphaRun() {}\n"
           "}\n")
    _write(tmp_path, "src/com/h/Delta.java",
           "package com.h;\n"
           "public class Delta {\n"
           "    public void deltaGo() {\n"
           "        Alpha.alphaRun();\n"
           "    }\n"
           "}\n")
    return ("src/com/h/Delta.java", "src/com/g/Alpha.java")


# Per tag: its fixture builder, and the module-level set that tag's own arm
# in build_call_graph reads -- "_CALL_LANGS" for every per-language arm and
# "_SHARED_POOL_LANGS" for the two languages of the one shared arm.
_TAGS = {
    "py": (_build_py_fixture, "_CALL_LANGS"),
    "js": (_build_js_fixture, "_CALL_LANGS"),
    "c": (_build_c_fixture, "_CALL_LANGS"),
    "rb": (_build_rb_fixture, "_CALL_LANGS"),
    "go": (_build_go_fixture, "_CALL_LANGS"),
    "cpp": (_build_cpp_fixture, "_CALL_LANGS"),
    "jsp": (_build_jsp_fixture, "_SHARED_POOL_LANGS"),
    "java": (_build_java_fixture, "_SHARED_POOL_LANGS"),
}


@pytest.mark.parametrize("tag", list(_TAGS), ids=list(_TAGS))
def test_removing_a_language_from_the_call_lane_stops_its_arm_drawing(
        tmp_path, tag, monkeypatch):
    """For `tag`, builds its fixture and runs the real pipeline twice: once
    unmodified, to prove the fixture draws its one known call row (the
    positive companion -- a fixture drawing nothing fails here, never
    hides in the second run), and once with `tag` excluded from the
    module-level set its own arm reads, to prove that exclusion alone is
    enough to stop the row being drawn."""
    build_fixture, patched_attr = _TAGS[tag]
    caller, callee = build_fixture(tmp_path)

    # step 1: the positive companion, gate unmodified.
    _, art = _artifacts(tmp_path)
    assert _row(art["calls"], caller, callee) is not None, (
        "{0}'s fixture drew no {1} -> {2} edge before any exclusion -- "
        "the fixture itself is wrong, not the gate under test".format(
            tag, caller, callee))

    # step 2: exclude this tag from the set its own arm reads, then
    # rerun the identical fixture against the same two files on disk.
    current = getattr(edges, patched_attr)
    monkeypatch.setattr(edges, patched_attr, current - {tag})
    _, art = _artifacts(tmp_path)
    assert _row(art["calls"], caller, callee) is None, (
        "{0}'s arm still drew {1} -> {2} after {0} was excluded from "
        "edges.{3}".format(tag, caller, callee, patched_attr))


# ===========================================================================
# The rest of an arm's output. Beside its rows, each per-language arm feeds
# the shared ambiguous count with its pool's collisions and publishes its own
# call counters; a language out of the call lane does neither.
# ===========================================================================

def _two_definers(tmp_path: Path, rels: tuple, text: str) -> None:
    """Writes the same definition into each of `rels`, so its name has two definers."""
    for rel in rels:
        _write(tmp_path, rel, text)


def _py_collision(tmp_path: Path) -> str:
    """Two Python modules each defining sharedName at module level."""
    _two_definers(tmp_path, ("mod_a.py", "mod_b.py"), "def sharedName():\n    return 1\n")
    return "sharedName"


def _js_collision(tmp_path: Path) -> str:
    """Two TypeScript modules each exporting a function sharedName."""
    _two_definers(tmp_path, ("mod_a.ts", "mod_b.ts"),
                  "export function sharedName() {\n  return 1;\n}\n")
    return "sharedName"


def _c_collision(tmp_path: Path) -> str:
    """Two C files each defining shared_name at file scope."""
    _two_definers(tmp_path, ("a.c", "b.c"), "int shared_name(void) {\n    return 1;\n}\n")
    return "shared_name"


def _rb_collision(tmp_path: Path) -> str:
    """Two Ruby files each defining shared_name."""
    _two_definers(tmp_path, ("a.rb", "b.rb"), "def shared_name\n  1\nend\n")
    return "shared_name"


def _go_collision(tmp_path: Path) -> str:
    """Two files of one Go package each defining Shared."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _two_definers(tmp_path, ("pkgb/lib_a.go", "pkgb/lib_b.go"),
                  "package pkgb\n\nfunc Shared() int {\n\treturn 1\n}\n")
    return "Shared"


def _cpp_collision(tmp_path: Path) -> str:
    """Two C++ files each defining the free function shared_name in the global namespace."""
    _two_definers(tmp_path, ("a.cc", "b.cc"), "int shared_name() { return 1; }\n")
    return "shared_name"


# Per gated tag, its collision fixture.
_COLLISIONS = {
    "py": _py_collision,
    "js": _js_collision,
    "c": _c_collision,
    "rb": _rb_collision,
    "go": _go_collision,
    "cpp": _cpp_collision,
}


def _own_counter_prefixes(tag: str) -> tuple:
    """Returns the prefixes a call lane's own coverage counters share.

    Read when a test runs, never at collection, so a renamed engine constant fails one
    test instead of the whole file's collection. C++ names its tokens in
    edges.CPP_CALL_HELD_TOKENS; C's lane publishes no counter of its own.

    @param tag: a gated call-lane tag (str)
    @return: the key prefixes of that lane's counters, empty for none (tuple)
    """
    return {"py": ("py_call_", "py_attr_", "py_files_"), "js": ("js_call_",), "c": (),
            "rb": ("rb_call_",), "go": ("go_call_",),
            "cpp": tuple(edges.CPP_CALL_HELD_TOKENS)}[tag]


@pytest.mark.parametrize("tag", list(_COLLISIONS), ids=list(_COLLISIONS))
def test_a_language_out_of_the_call_lane_adds_no_collision_and_publishes_no_call_counter(
        tmp_path, tag, monkeypatch):
    """For `tag`, two files define one name. With the tag in the call lane the name is a
    published collision and the lane's own counters are published (the positive
    companion); with the tag excluded from edges._CALL_LANGS, the name is in no
    ambiguous count and none of those counters is published."""
    counter_prefixes = _own_counter_prefixes(tag)
    name = _COLLISIONS[tag](tmp_path)

    # step 1: the positive companion, gate unmodified.
    _, art = _artifacts(tmp_path)
    assert name in art["coverage"]["ambiguous_sample"], (
        "{0}'s fixture published no collision for {1} before any exclusion -- the "
        "fixture itself is wrong, not the gate under test".format(tag, name))
    # every counter key this lane published, matched by the prefixes its tokens share
    own_counters = [key for key in art["coverage"] if counter_prefixes
                    and key.startswith(counter_prefixes)]
    assert bool(own_counters) == bool(counter_prefixes), (tag, own_counters)

    # step 2: exclude the tag from the call lane and rerun the same files.
    monkeypatch.setattr(edges, "_CALL_LANGS", edges._CALL_LANGS - {tag})
    _, art = _artifacts(tmp_path)
    assert name not in art["coverage"]["ambiguous_sample"], (
        "{0} was excluded from edges._CALL_LANGS and its collision {1} is still "
        "counted as ambiguous".format(tag, name))
    leaked = [key for key in own_counters if key in art["coverage"]]
    assert leaked == [], (tag, leaked)


# The coverage cells keyed by call-lane language: a language out of the lane is in none of
# them. This is a hand-kept list of every language-keyed cell the coverage block builds,
# never narrowed to the one key a single check happens to exercise -- a list that covers
# only the exercised cell and not its siblings leaves the class alive under another key.
# `languages_absent` is deliberately NOT here: naming a language that is out is its whole
# purpose, so its presence is the correct answer rather than a leak.
_LANE_KEYED_MAPS = ("call_target_kinds", "untraced_names_by_lang",
                    "calls_within_file_langs", "ambiguous_names_by_lang")


@pytest.mark.parametrize("tag", list(_COLLISIONS), ids=list(_COLLISIONS))
def test_a_language_out_of_the_call_lane_is_in_no_lane_keyed_coverage_map(
        tmp_path, tag, monkeypatch):
    """With `tag` in the call lane, call_target_kinds names it (the positive companion);
    with the tag excluded from edges._CALL_LANGS, no lane-keyed map names it:
    call_target_kinds, and whichever of untraced_names_by_lang, calls_within_file_langs
    and ambiguous_names_by_lang the scan builds for that tag."""
    _COLLISIONS[tag](tmp_path)
    _, art = _artifacts(tmp_path)
    assert tag in art["coverage"]["call_target_kinds"], (
        "{0}'s fixture is not listed in call_target_kinds before any exclusion -- "
        "the fixture itself is wrong, not the gate under test".format(tag))

    monkeypatch.setattr(edges, "_CALL_LANGS", edges._CALL_LANGS - {tag})
    _, art = _artifacts(tmp_path)
    listed = [key for key in _LANE_KEYED_MAPS if tag in art["coverage"].get(key, {})]
    assert listed == [], (tag, listed)


@pytest.mark.parametrize("tag", ["py", "js", "c", "rb", "cpp"])
def test_turning_a_language_off_completes_the_scan_with_none_of_its_call_facts(
        tmp_path, tag, monkeypatch):
    """Turning a language's call lane off removes its tag from the call-lane set and its
    entry from CALL_TARGET_KINDS together -- the pair the import-time assertion holds
    equal. The scan then completes, its collision is in no ambiguous count, none of its
    call counters is published, and no lane-keyed map names it. (Go's own case is
    tests/test_edges_go_calls.py's lane-off pin.)"""
    name = _COLLISIONS[tag](tmp_path)
    own_prefixes = _own_counter_prefixes(tag)
    monkeypatch.setattr(edges, "_CALL_LANGS", edges._CALL_LANGS - {tag})
    monkeypatch.setattr(edges, "CALL_TARGET_KINDS",
                        {other: kinds for other, kinds in edges.CALL_TARGET_KINDS.items()
                         if other != tag})
    _, art = _artifacts(tmp_path)
    coverage = art["coverage"]
    assert name not in coverage["ambiguous_sample"], (tag, name)
    # every published key that belongs to this lane's own counters
    counters = [key for key in coverage if own_prefixes and key.startswith(own_prefixes)]
    assert counters == [], (tag, counters)
    listed = [key for key in _LANE_KEYED_MAPS if tag in coverage.get(key, {})]
    assert listed == [], (tag, listed)
