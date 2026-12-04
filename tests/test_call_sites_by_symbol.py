"""edges.json carries what a per-function view of the call graph needs:
each call row's sites split by the name called, the full set of names that
draw no edge because two files define them, and the languages in the scan
the engine draws no call edges for.

Driven through the real pipeline; every expectation is about edges.json as
written to disk.
"""
import json

import pytest

from ambitgraph import langs
from ambitgraph.config import ScanConfig
from ambitgraph.edges import _CALL_LANGS, VIA_SYMBOLS_CAP
from ambitgraph.pipeline import advance


@pytest.fixture
def edges_run(tmp_path, no_git):
    """Scan a repo where app.py calls util.helper twice and util.shared
    once, calls twin (defined by both one.py and two.py) and again (defined
    twice in redef.py), and instantiates model.Widget, and calls
    draw.render, a name two JavaScript
    files also define; cli.py calls util.shared;
    wide.py calls more distinct functions of many.py than via_symbols
    keeps; tool/main.sh is a language with no call lane. Return edges.json
    and the lang of every scanned file."""
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    files = {
        "pkg/__init__.py": "",
        "pkg/util.py": ("def helper(x):\n    return x + 1\n\n\n"
                        "def unused():\n    return 0\n\n\n"
                        "def shared():\n    return 2\n"),
        "pkg/app.py": ("from pkg.util import helper, shared\n"
                       "from pkg.model import Widget\n"
                       "from pkg.one import twin\n"
                       "from pkg.redef import again\n"
                       "from pkg.draw import render\n\n\n"
                       "def main():\n    helper(1)\n    shared()\n"
                       "    Widget()\n    twin()\n    again()\n"
                       "    render()\n    return helper(2)\n"),
        "pkg/draw.py": "def render():\n    return 1\n",
        "web/x.js": "function render() {\n  return 1;\n}\n",
        "web/y.js": "function render() {\n  return 2;\n}\n",
        "pkg/cli.py": ("from pkg.util import shared\n\n\n"
                       "def run():\n    return shared()\n"),
        "pkg/model.py": ("class Widget:\n    def paint(self):\n"
                         "        return 1\n"),
        "pkg/one.py": "def twin():\n    return 1\n",
        "pkg/two.py": "def twin():\n    return 2\n",
        "pkg/redef.py": ("def again():\n    return 1\n\n\n"
                         "def again():\n    return 2\n"),
        "tool/main.sh": ("#!/bin/sh\n\nHello() {\n  echo hi\n}\n"),
    }
    many = [f"target_{index:02d}" for index in range(VIA_SYMBOLS_CAP + 3)]
    files["pkg/many.py"] = "".join(f"def {name}():\n    return 0\n\n\n"
                                   for name in many)
    files["pkg/wide.py"] = (
        "from pkg.many import " + ", ".join(many) + "\n\n\n"
        "def call_all():\n" + "".join(f"    {name}()\n" for name in many))
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8")
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out)
    edges = json.loads((out / "results" / "edges.json")
                       .read_text(encoding="utf-8"))
    symbols = json.loads((out / "results" / "symbols.json")
                         .read_text(encoding="utf-8"))
    return edges, {row["uid"]: row["lang"] for row in symbols["files"]}


def _row(edges: dict, caller: str, callee: str) -> dict:
    """The one call row from `caller` to `callee`."""
    return next(row for row in edges["calls"]
                if row["caller_unit"] == caller
                and row["callee_unit"] == callee)


def test_every_call_row_splits_its_sites_by_the_name_called(edges_run):
    """Every row's sites_by_symbol sums to its n_sites and covers every
    name its via_symbols lists, a qualified key counting for the bare name
    via_symbols records."""
    edges, _ = edges_run
    assert edges["calls"]
    for row in edges["calls"]:
        split = row["sites_by_symbol"]
        assert sum(split.values()) == row["n_sites"], row
        bare_keys = {key.rsplit("::", 1)[-1] for key in split}
        assert set(row["via_symbols"]) <= bare_keys, row


def _scan(tmp_path, files: dict) -> tuple:
    """Write `files` into a fresh repo, scan it, and return edges.json and
    symbols.json."""
    repo = tmp_path / "lane-repo"
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8")
    out = tmp_path / "lane-out"
    advance(repo, ScanConfig(), out)
    return tuple(json.loads((out / "results" / name).read_text(encoding="utf-8"))
                 for name in ("edges.json", "symbols.json"))


_LANE_FILES = {
    "py": {"lib.py": "def compute():\n    return 1\n",
           "use.py": "from lib import compute\n\n\ndef go():\n    return compute()\n"},
    "java": {"src/a/Tool.java": ("package a;\npublic class Tool {\n"
                                 "  public static int measure() { return 1; }\n}\n"),
             "src/a/User.java": ("package a;\npublic class User {\n"
                                 "  int go() { Tool t = new Tool(); return Tool.measure(); }\n}\n")},
    "js": {"lib.js": "export function compute() {\n  return 1;\n}\n",
           "use.js": "import { compute } from './lib';\nfunction go() {\n  return compute();\n}\n"},
    "c": {"lib.c": "int compute(void) { return 1; }\n",
          "use.c": "int compute(void);\nint go(void) { return compute(); }\n"},
    "cpp": {"lib.cc": "namespace shapes {\nint clamp_width(int w) { return w; }\n}\n",
            "use.cc": "namespace shapes {\nint scale(int w) { return clamp_width(w); }\n}\n"},
    "rb": {"lib.rb": "def compute\n  1\nend\n",
           "use.rb": "def go\n  compute()\nend\n"},
    "go": {"go.mod": "module example.test/lane\n\ngo 1.21\n",
           "lib.go": "package main\n\nfunc compute() int {\n\treturn 1\n}\n",
           "use.go": "package main\n\nfunc run() int {\n\treturn compute()\n}\n"},
}

# One specimen per call-lane language: two files of that language defining
# the same traceable name, and the name. The table and the call lane are
# held equal below, so a language that joins the call lane without a
# specimen fails before its collisions could go missing from the
# per-language list.
_COLLISIONS = {
    "py": ({"one.py": "def measure_all():\n    return 1\n",
            "two.py": "def measure_all():\n    return 2\n"}, "measure_all"),
    "js": ({"one.js": "function renderAll() {\n  return 1;\n}\n",
            "two.js": "function renderAll() {\n  return 2;\n}\n"}, "renderAll"),
    "c": ({"one.c": "int compute_all(void) { return 1; }\n",
           "two.c": "int compute_all(void) { return 2; }\n"}, "compute_all"),
    "cpp": ({"one.cc": "int compute_all(int w) { return w; }\n",
             "two.cc": "int compute_all(int w) { return w + 1; }\n"}, "compute_all"),
    "rb": ({"one.rb": "def compute_all\n  1\nend\n",
            "two.rb": "def compute_all\n  2\nend\n"}, "compute_all"),
    "java": ({"src/a/One.java": ("package a;\npublic class One {\n"
                                 "  int measure() { return 1; }\n}\n"),
              "src/a/Two.java": ("package a;\npublic class Two {\n"
                                 "  int measure() { return 2; }\n}\n")}, "measure"),
    "jsp": ({"one.jsp": "<%!\n    public String measure() { return \"a\"; }\n%>\n",
             "two.jsp": "<%!\n    public String measure() { return \"b\"; }\n%>\n"},
            "measure"),
    "go": ({"go.mod": "module example.test/lanes\n\ngo 1.21\n",
            "pkg/one.go": "package pkg\n\nfunc Compute() int {\n\treturn 1\n}\n",
            "pkg/two.go": "package pkg\n\nfunc Compute() int {\n\treturn 2\n}\n"},
           "Compute"),
}


def test_every_call_lane_language_has_a_collision_specimen():
    """The specimen table names exactly the languages with a call lane."""
    assert set(_COLLISIONS) == set(_CALL_LANGS)


@pytest.mark.parametrize("lang", sorted(_COLLISIONS))
def test_each_call_lane_language_lists_its_own_collision(tmp_path, no_git,
                                                         lang):
    """A name two files of one language define is listed under that
    language's own tag with both definers, so the per-language list never
    leaves out a collision the coverage block counts."""
    files, name = _COLLISIONS[lang]
    edges, _ = _scan(tmp_path, files)
    by_lang = edges["coverage"]["ambiguous_names_by_lang"]
    assert by_lang[lang].get(name) == 2
    pooled = {pooled_name for names in by_lang.values() for pooled_name in names}
    assert len(pooled) == edges["coverage"]["ambiguous_names"]


@pytest.mark.parametrize("lane", sorted(_LANE_FILES))
def test_every_recorded_name_is_a_row_of_the_called_file(tmp_path, no_git,
                                                         lane):
    """Per call lane, each sites_by_symbol key is the name of a symbol row
    in the callee file, so a page reading the split can always place its
    sites on a listed function."""
    edges, symbols = _scan(tmp_path, _LANE_FILES[lane])
    names_by_uid = {f["uid"]: {s["name"] for s in f.get("symbols") or []}
                    for f in symbols["files"]}
    assert edges["calls"], lane
    for row in edges["calls"]:
        assert set(row["sites_by_symbol"]) <= names_by_uid[row["callee_unit"]], row


def test_a_cpp_namespace_call_keeps_the_bare_name_in_via_symbols(
        tmp_path, no_git):
    """The namespace tier records the definer row's qualified name in
    sites_by_symbol and leaves via_symbols as the name the call wrote."""
    edges, _ = _scan(tmp_path, _LANE_FILES["cpp"])
    (row,) = edges["calls"]
    assert row["via_symbols"] == ["clamp_width"]
    assert row["sites_by_symbol"] == {"shapes::clamp_width": 1}


def test_a_callee_defining_the_name_bare_and_qualified_is_held(
        tmp_path, no_git):
    """lib.cc defines both clamp_width and shapes::clamp_width; a call from
    namespace shapes could mean either, so no row is drawn and the hold is
    counted."""
    edges, _ = _scan(tmp_path, {
        "lib.cc": ("int clamp_width(int w) { return w; }\n"
                   "namespace shapes {\nint clamp_width(int w) { return w; }\n}\n"),
        "use.cc": "namespace shapes {\nint scale(int w) { return clamp_width(w); }\n}\n",
    })
    assert edges["calls"] == []
    assert edges["coverage"]["cpp_call_bare_and_qualified_held"] == 1


def test_cpp_held_counts_are_published_per_scan(tmp_path, no_git):
    """Every C++ hold reason appears in coverage, zero included, and a
    second scan in the same process reports its own counts, not the first
    scan's added to them."""
    from ambitgraph.edges import CPP_CALL_HELD_TOKENS
    files = {
        "lib.cc": ("int clamp_width(int w) { return w; }\n"
                   "namespace shapes {\nint clamp_width(int w) { return w; }\n}\n"),
        "use.cc": "namespace shapes {\nint scale(int w) { return clamp_width(w); }\n}\n",
    }
    first, _ = _scan(tmp_path / "first", files)
    second, _ = _scan(tmp_path / "second", files)
    for edges in (first, second):
        assert {token: edges["coverage"][token] for token in CPP_CALL_HELD_TOKENS} \
            == {token: (1 if token == "cpp_call_bare_and_qualified_held" else 0)
                for token in CPP_CALL_HELD_TOKENS}


def test_a_javascript_name_defined_only_as_a_method_is_its_own_reason(
        tmp_path, no_git):
    """lib.js defines repaint only as a class method, which no call
    resolves to: the refusal is counted as the kind it is, not as a name
    several files define."""
    edges, _ = _scan(tmp_path, {
        "lib.js": "export class View {\n  repaint() {\n    return 1;\n  }\n}\n",
        "use.js": ("import { repaint } from './lib';\n"
                   "function go() {\n  return repaint();\n}\n"),
    })
    coverage = edges["coverage"]
    assert coverage["js_call_target_kind_not_a_target"] == 1
    assert coverage["js_call_definer_ambiguous"] == 0


def test_a_name_that_is_both_a_module_and_a_package_refuses(
        tmp_path, no_git):
    """lib.py and lib/__init__.py both exist, so which file `from lib
    import compute` names is not decidable from the tree: no row is drawn
    and the refusal is counted."""
    edges, _ = _scan(tmp_path, {
        "lib.py": "def compute():\n    return 1\n",
        "lib/__init__.py": "def compute():\n    return 2\n",
        "use.py": "from lib import compute\n\n\ndef go():\n    return compute()\n",
    })
    assert edges["calls"] == []
    assert edges["coverage"]["py_call_module_path_ambiguous"] == 1


def test_a_dot_only_relative_import_reaches_the_package(tmp_path, no_git):
    """`from . import helper` inside pkg/x.py names pkg's own attribute,
    so it resolves through pkg/__init__.py."""
    edges, _ = _scan(tmp_path, {
        "pkg/__init__.py": "def helper():\n    return 2\n",
        "pkg/x.py": "from . import helper\n\n\ndef go():\n    return helper()\n",
    })
    assert {row["callee_unit"]: row["sites_by_symbol"]
            for row in edges["calls"]} == {"pkg/__init__.py": {"helper": 1}}


def test_a_package_beside_a_module_of_its_name_refuses_the_call(
        tmp_path, no_git):
    """With both pkg.py and pkg/__init__.py present, `from . import
    helper` names no one file: nothing resolves and the refusal is
    counted."""
    edges, _ = _scan(tmp_path, {
        "pkg.py": "def helper():\n    return 1\n",
        "pkg/__init__.py": "def helper():\n    return 2\n",
        "pkg/x.py": "from . import helper\n\n\ndef go():\n    return helper()\n",
    })
    assert edges["calls"] == []
    assert edges["coverage"]["py_call_module_path_ambiguous"] == 1


def test_a_file_using_its_own_class_counts_that_use(tmp_path, no_git):
    """A module-level class is a call target like a function, so a file
    creating its own class counts that use inside the file."""
    edges, _ = _scan(tmp_path, {
        "util.py": ("class Widget:\n    pass\n\n\n"
                    "def build():\n    return Widget()\n"),
    })
    assert edges["calls_within_file"]["util.py"] == {"Widget": 1}


def test_only_python_records_calls_a_file_makes_to_itself(tmp_path, no_git):
    """Only the Python lane counts a file's calls to its own functions.
    The other lanes' call scanners read a definition header as a call, so
    their counts are not recorded at all rather than shipped wrong: a C++
    file defining and calling in one namespace has no entry, and no hold
    is counted for its own definition."""
    edges, _ = _scan(tmp_path, {
        "lib.cc": ("namespace shapes {\nint clamp_width(int w) { return w; }\n"
                   "int scale(int w) { return clamp_width(w); }\n}\n"),
        "util.py": ("def helper():\n    return 1\n\n\n"
                    "def go():\n    return helper()\n"),
    })
    assert "lib.cc" not in edges["calls_within_file"]
    assert edges["calls_within_file"]["util.py"] == {"helper": 1}
    assert edges["coverage"]["calls_within_file_langs"] == ["py"]
    assert edges["coverage"]["cpp_call_bare_and_qualified_held"] == 0


def test_coverage_names_the_languages_whose_own_file_calls_are_complete(
        edges_run):
    """coverage.calls_within_file_langs lists the languages present whose
    same-file calls are counted: Python alone, since only its lane
    resolves a call by scope. A reader never takes another lane's absence
    for a measured zero."""
    edges, lang_by_uid = edges_run
    complete = edges["coverage"]["calls_within_file_langs"]
    assert complete == ["py"]
    assert "py" in set(lang_by_uid.values())


def test_every_java_symbol_kind_is_a_call_target():
    """The Java and JSP pool is kind-blind: classes, interfaces, enums and
    records are call targets as much as methods and constructors."""
    from ambitgraph.edges import CALL_TARGET_KINDS
    assert CALL_TARGET_KINDS["java"] is None
    assert CALL_TARGET_KINDS["jsp"] is None


@pytest.mark.parametrize("kind", ["method", "getter", "setter"])
def test_javascript_member_kinds_are_not_call_targets(kind):
    """JavaScript methods, getters and setters count toward ambiguity but
    are never what a call resolves to."""
    from ambitgraph.edges import CALL_TARGET_KINDS
    assert kind not in CALL_TARGET_KINDS["js"]


def test_two_names_from_one_file_keep_their_own_counts(edges_run):
    """app.py calls helper twice and shared once, both in util.py: one row,
    three sites, split two and one."""
    edges, _ = edges_run
    row = _row(edges, "pkg/app.py", "pkg/util.py")
    assert row["n_sites"] == 3
    assert row["sites_by_symbol"] == {"helper": 2, "shared": 1}


def test_names_past_the_via_symbols_cap_are_all_counted(edges_run):
    """wide.py calls more distinct names in many.py than via_symbols
    keeps; sites_by_symbol names every one."""
    edges, _ = edges_run
    row = _row(edges, "pkg/wide.py", "pkg/many.py")
    assert len(row["via_symbols"]) == VIA_SYMBOLS_CAP
    assert sorted(row["sites_by_symbol"]) == [
        f"target_{index:02d}" for index in range(VIA_SYMBOLS_CAP + 3)]


def test_a_name_its_file_defines_twice_is_counted_once(edges_run):
    """again is defined twice in redef.py; the call is counted once, under
    the name."""
    edges, _ = edges_run
    assert _row(edges, "pkg/app.py", "pkg/redef.py")["sites_by_symbol"] \
        == {"again": 1}


def test_ambiguity_is_listed_per_pool_with_definer_counts(edges_run):
    """twin is defined by two Python files, so the Python pool lists it
    with two definers; render is defined twice in JavaScript but once in
    Python, so only the js pool lists it. Every ambiguous name coverage
    counts appears in some pool."""
    edges, _ = edges_run
    by_lang = edges["coverage"]["ambiguous_names_by_lang"]
    assert by_lang["py"]["twin"] == 2
    assert by_lang["js"]["render"] == 2
    assert "render" not in by_lang["py"]
    assert _row(edges, "pkg/app.py", "pkg/draw.py")["sites_by_symbol"] \
        == {"render": 1}
    pooled = {name for names in by_lang.values() for name in names}
    assert len(pooled) == edges["coverage"]["ambiguous_names"]


def test_a_name_too_short_to_trace_is_never_reported_ambiguous(
        tmp_path, no_git):
    """`run` is three characters, under the call lane's own name-length
    floor, so no lane ever traces a call to it. Reporting it as an
    ambiguous name would publish a collision for a population the same
    coverage block declares out of the lane by construction, and would
    not be comparable with the other pools, which all apply the floor
    before a name enters them: the identical collision in two C files
    produces nothing.
    """
    edges, _ = _scan(tmp_path, {
        "jobs/import_.py": "def run():\n    return 1\n",
        "jobs/export_.py": "def run():\n    return 2\n",
        "a.c": "int run(void) { return 1; }\n",
        "b.c": "int run(void) { return 2; }\n",
    })
    coverage = edges["coverage"]
    bound = coverage["call_name_min_length"]
    assert len("run") < bound
    by_lang = coverage["ambiguous_names_by_lang"]
    assert "run" not in by_lang.get("py", {})
    assert "run" not in by_lang.get("c", {})
    pooled = {name for names in by_lang.values() for name in names}
    assert len(pooled) == coverage["ambiguous_names"]


def test_an_import_naming_the_defining_file_resolves_despite_ambiguity(
        edges_run):
    """from pkg.one import twin names one.py, which defines twin at module
    level: the call lands there even though two.py also defines twin,
    because the import, not the name's uniqueness, decides."""
    edges, _ = edges_run
    assert _row(edges, "pkg/app.py", "pkg/one.py")["sites_by_symbol"] \
        == {"twin": 1}
    assert not any(row["callee_unit"] == "pkg/two.py"
                   for row in edges["calls"])


def test_an_import_of_a_name_the_target_does_not_define_draws_nothing(
        tmp_path, no_git):
    """pkg/__init__.py only re-exports compute from pkg.impl; an import of
    compute from pkg names a file that does not define it, so no row is
    drawn and the refusal is counted."""
    edges, _ = _scan(tmp_path, {
        "pkg/__init__.py": "from pkg.impl import compute\n",
        "pkg/impl.py": "def compute():\n    return 1\n",
        "use.py": "from pkg import compute\n\n\ndef go():\n    return compute()\n",
    })
    assert [row for row in edges["calls"]
            if row["caller_unit"] == "use.py"] == []
    assert edges["coverage"]["py_call_not_defined_in_target"] == 1


def test_every_python_call_the_lane_drops_is_counted_by_reason(
        tmp_path, no_git):
    """use.py makes one call of each shape the Python lane does not
    resolve: to a name with no import binding (print), to an import
    outside the repository (basename), and to its own module imported by
    name (a self-import); the one call through a repo import resolves.
    Each drop has its own counter."""
    edges, _ = _scan(tmp_path, {
        "lib.py": "def compute():\n    return 1\n",
        "use.py": ("from os.path import basename\nfrom lib import compute\n"
                   "from use import later\n\n\n"
                   "def go():\n    print(compute())\n"
                   "    later()\n    return basename('x')\n"),
    })
    coverage = edges["coverage"]
    assert (coverage["py_call_unbound"], coverage["py_call_import_unresolved"],
            coverage["py_call_self_import"]) == (1, 1, 1)
    assert [row["sites_by_symbol"] for row in edges["calls"]] == [{"compute": 1}]


def test_a_javascript_call_through_a_re_exporting_file_is_counted(
        tmp_path, no_git):
    """use.js imports compute from index.js, which only re-exports it from
    lib.js: the lane does not follow the re-export, so no row is drawn,
    and the call is counted as reaching a file that does not define it."""
    edges, _ = _scan(tmp_path, {
        "lib.js": "export function compute() {\n  return 1;\n}\n",
        "index.js": "export { compute } from './lib';\n",
        "use.js": ("import { compute } from './index';\n"
                   "function go() {\n  return compute();\n}\n"),
    })
    assert edges["calls"] == []
    assert edges["coverage"]["js_call_target_does_not_define"] == 1


_CROSS_POOL_FILES = {
    "lib.py": "def measure():\n    return 1\n",
    "use.py": "from lib import measure\n\n\ndef go():\n    return measure()\n",
    "src/a/Caller.java": ("package a;\npublic class Caller {\n"
                          "  int go() { return measure(); }\n}\n"),
    "src/b/Gauge.java": ("package b;\npublic class Gauge {\n"
                         "  public int measure() { return 2; }\n}\n"),
}


def test_a_java_call_never_resolves_onto_a_python_function(tmp_path, no_git):
    """Caller.java calls measure(), and the only file defining measure is
    Python's lib.py. The Python function is not in the Java pool, so the
    call never lands on lib.py."""
    files = {rel: text for rel, text in _CROSS_POOL_FILES.items()
             if rel != "src/b/Gauge.java"}
    edges, _ = _scan(tmp_path, files)
    assert not any(row["caller_unit"] == "src/a/Caller.java"
                   and row["callee_unit"] == "lib.py"
                   for row in edges["calls"])


def test_a_java_definition_never_makes_a_python_name_ambiguous(
        tmp_path, no_git):
    """measure is defined once in Python and once in Java: each pool sees
    one definer, so neither lists it as ambiguous, and the Python call
    resolves."""
    edges, _ = _scan(tmp_path, _CROSS_POOL_FILES)
    by_lang = edges["coverage"]["ambiguous_names_by_lang"]
    assert "measure" not in by_lang.get("py", {})
    assert "measure" not in by_lang.get("java", {})
    assert _row(edges, "use.py", "lib.py")["sites_by_symbol"] == {"measure": 1}


def test_coverage_records_the_shortest_name_it_traces(edges_run):
    """coverage.call_name_min_length is the bound this run traced under,
    so a reader never assumes a shorter name was checked and not called."""
    from ambitgraph.edges import MIN_CALL_NAME_LEN
    edges, _ = edges_run
    assert edges["coverage"]["call_name_min_length"] == MIN_CALL_NAME_LEN


def test_coverage_names_the_kinds_each_lane_resolves_calls_to(edges_run):
    """coverage.call_target_kinds maps each call-lane language present to
    the symbol kinds its pool resolves a call to (None when every kind is
    a target), read from the same declaration the pools filter by."""
    from ambitgraph.edges import CALL_TARGET_KINDS
    edges, lang_by_uid = edges_run
    present = {lang for lang in lang_by_uid.values() if lang in CALL_TARGET_KINDS}
    assert edges["coverage"]["call_target_kinds"] == {
        lang: (sorted(CALL_TARGET_KINDS[lang])
               if CALL_TARGET_KINDS[lang] is not None else None)
        for lang in sorted(present)}
    assert edges["coverage"]["call_target_kinds"]["js"] == ["function"]
    assert edges["coverage"]["call_target_kinds"]["py"] == ["class", "function"]


def test_a_non_target_kind_draws_no_edge(tmp_path, no_git):
    """A JavaScript method is not a call target: a bare call to its unique
    name from another file draws no edge, which is why the page may not
    call its empty caller list a measured zero."""
    repo = tmp_path / "repo"
    (repo / "web").mkdir(parents=True)
    (repo / "web" / "view.js").write_text(
        "class View {\n  repaint() {\n    return 1;\n  }\n}\n",
        encoding="utf-8")
    (repo / "web" / "main.js").write_text(
        "function start() {\n  return repaint();\n}\n", encoding="utf-8")
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out)
    edges = json.loads((out / "results" / "edges.json")
                       .read_text(encoding="utf-8"))
    assert edges["calls"] == []


def test_names_a_lane_holds_back_are_listed(tmp_path, no_git):
    """A C++ class member and a Ruby method named like a core method are
    never resolved by name; coverage.untraced_names_by_lang lists both."""
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "shape.cc").write_text(
        "class Widget {\npublic:\n  int draw();\n};\n"
        "int Widget::draw() { return 1; }\n", encoding="utf-8")
    (repo / "store.rb").write_text(
        "class Store\n  def update\n    1\n  end\nend\n", encoding="utf-8")
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out)
    untraced = json.loads((out / "results" / "edges.json")
                          .read_text(encoding="utf-8")
                          )["coverage"]["untraced_names_by_lang"]
    assert "Widget::draw" in untraced["cpp"]
    assert "update" in untraced["rb"]


def test_languages_without_a_call_lane_are_counted(edges_run):
    """coverage.languages_absent maps each language present in the scan
    whose LangSpec declares no call lane to its file count, and names no
    other language."""
    edges, lang_by_uid = edges_run
    no_call_lane = {spec.tag for spec in langs.LANGS if not spec.call_lane}
    expected = {}
    for lang in lang_by_uid.values():
        if lang in no_call_lane:
            expected[lang] = expected.get(lang, 0) + 1
    assert expected == {"sh": 1}
    assert edges["coverage"]["languages_absent"] == expected
