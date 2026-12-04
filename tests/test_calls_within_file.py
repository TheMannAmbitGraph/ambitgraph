"""A function used only inside its own file is still connected: edges.json
records, per file and per name, the calls a file makes to its own
definitions, and for Python the enclosing function each call sits in.
These never enter the calls rows, so the file graph and the called_by
contract stay free of self-edges.

The page data turns them into a per-function count, absent wherever the
engine could not have seen such a call, never a zero it did not measure.

Driven through the real pipeline and the screen's own payload builder.
"""
import json

import pytest

from ambitgraph.config import ScanConfig
from ambitgraph.omniscient_next import build_data
from ambitgraph.pipeline import advance


@pytest.fixture
def within_out(tmp_path, no_git):
    """Scan files that call their own definitions: Python from inside a
    function, from module level, from a nested function and through a
    short name; C and JavaScript from inside a function; plus a Go file,
    whose language has no call lane. Return the run directory."""
    files = {
        "util.py": ("def helper():\n    return 1\n\n\n"
                    "def main():\n    helper()\n    return helper()\n\n\n"
                    "def outer():\n    def inner():\n        return helper()\n"
                    "    return inner()\n\n\n"
                    "def run():\n    return 0\n\n\n"
                    "def spare():\n    return run()\n\n\n"
                    "def lonely():\n    return 0\n\n\n"
                    "helper()\n"),
        "a.c": ("int stats(void) { return 1; }\n"
                "int go(void) { return stats() + stats(); }\n"),
        "web/app.js": ("function helper() {\n  return 1;\n}\n"
                       "function start() {\n  return helper();\n}\n"),
        "tool/main.go": ("package main\n\nfunc Hello() string {\n"
                         "\treturn \"hi\"\n}\n\nfunc Use() string {\n"
                         "\treturn Hello()\n}\n"),
    }
    repo = tmp_path / "repo"
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8")
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out)
    return out


def _edges(out) -> dict:
    """The run's edges.json."""
    return json.loads((out / "results" / "edges.json")
                      .read_text(encoding="utf-8"))


def test_a_file_records_the_calls_it_makes_to_its_own_functions(within_out):
    """util.py calls helper four times: twice in main, once in the nested
    inner, once at module level. The nested inner is not counted for
    itself -- outer calls the inner def, which is a different function
    from any the module defines. Names shorter than the tracing bound are
    not counted."""
    within = _edges(within_out)["calls_within_file"]
    assert within["util.py"] == {"helper": 4}


def test_python_records_the_enclosing_function_of_each_call(within_out):
    """For Python the AST names the innermost function each call sits in;
    a call at module level is attributed to "<module>". The nested inner
    is no key of its own here: outer's call reaches the def nested inside
    outer, not a function the module defines, so the file records no
    count under that name."""
    by_caller = _edges(within_out)["callers_within_file"]["util.py"]
    assert by_caller["helper"] == {"<module>": 1, "inner": 1, "main": 2}
    assert "inner" not in by_caller


def test_only_python_files_are_counted_at_all(within_out):
    """Within-file calls are counted for Python alone, and the run says so
    in the language list a reader is meant to check. This fixture's C and
    JavaScript files both call their own functions, and neither the counts
    nor the calling-function map holds any file but the Python one."""
    edges = _edges(within_out)
    assert edges["coverage"]["calls_within_file_langs"] == ["py"]
    assert set(edges["calls_within_file"]) == {"util.py"}
    assert set(edges["callers_within_file"]) == {"util.py"}


def test_a_name_its_file_also_rebinds_is_not_counted(tmp_path, no_git):
    """text is a def and then a plain reassignment, so which one a call
    reaches is not decidable: the call is not counted as a use of the
    function, whichever order the two are written in."""
    for source in (
            "def text():\n    return 1\n\n\ntext = str\n\n\n"
            "def go():\n    return text()\n",
            "text = str\n\n\ndef text():\n    return 1\n\n\n"
            "def go():\n    return text()\n"):
        repo = tmp_path / source[:6].strip().replace(" ", "_")
        (repo / "pkg").mkdir(parents=True)
        (repo / "pkg" / "util.py").write_text(source, encoding="utf-8")
        out = repo.parent / (repo.name + "-out")
        advance(repo, ScanConfig(), out)
        assert _edges(out).get("calls_within_file", {}) == {}, source


def test_a_nested_function_does_not_count_under_the_module_one(
        tmp_path, no_git):
    """outer() defines its own helper and calls it; the module-level
    helper is a different function, so the call is not counted under it."""
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "util.py").write_text(
        "def helper():\n    return 1\n\n\n"
        "def outer():\n    def helper():\n        return 2\n"
        "    return helper()\n", encoding="utf-8")
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out)
    assert _edges(out).get("calls_within_file", {}) == {}


def test_calls_within_a_file_never_become_call_rows(within_out):
    """The calls rows and so the called_by contract stay free of
    self-edges."""
    assert all(row["caller_unit"] != row["callee_unit"]
               for row in _edges(within_out)["calls"])


def _function(data: dict, uid: str, name: str) -> dict:
    """The first function row named `name` in the file `uid`."""
    node = next(node for node in data["nodes"] if node["id"] == uid)
    return next(fn for fn in node["fns"] if fn["name"] == name)


def test_each_function_shows_its_use_inside_its_file(within_out):
    """The page data gives helper its four uses inside util.py, naming the
    calling functions most uses first and breaking a tie by name, so main
    leads and the two single uses follow in name order. lonely carries a
    measured zero: its lane looked and found none, which is a different
    fact from a lane that cannot look at all."""
    data = build_data(str(within_out))
    assert _function(data, "util.py", "helper")["inside"] == {
        "sites": 4, "by": [["main", 2], ["<module>", 1], ["inner", 1]]}
    assert _function(data, "util.py", "lonely")["inside"] == {"sites": 0}


def test_use_inside_a_file_is_absent_where_it_was_not_measured(within_out):
    """Only Python counts calls inside a file, so a C, JavaScript or Go row
    carries no inside key at all -- never a zero, which would claim the
    lane looked. a.c and app.js do call their own functions, and their
    rows still say nothing. A Python name too short to trace was never
    counted either, so it carries none.

    This pin is worth nothing until some row DOES carry inside: with the
    key absent everywhere it passes for the wrong reason, so it is proven
    by reverting the field and watching the pin above it go red."""
    data = build_data(str(within_out))
    assert "inside" not in _function(data, "tool/main.go", "Hello")
    assert "inside" not in _function(data, "a.c", "stats")
    assert "inside" not in _function(data, "web/app.js", "helper")
    assert "inside" not in _function(data, "util.py", "run")


def test_a_test_file_says_its_functions_are_run_by_the_runner(
        tmp_path, no_git):
    """A file the engine's taxonomy places in the tests family carries one
    note that its functions are run by the test runner; other files carry
    none."""
    repo = tmp_path / "repo"
    (repo / "tests").mkdir(parents=True)
    (repo / "tests" / "test_util.py").write_text(
        "def test_it():\n    assert True\n", encoding="utf-8")
    (repo / "util.py").write_text("def helper():\n    return 1\n",
                                  encoding="utf-8")
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out)
    nodes = {node["id"]: node for node in build_data(str(out))["nodes"]}
    assert nodes["tests/test_util.py"]["test_note"] == (
        "This is a test file: the test runner calls its functions, so no "
        "other file's call to them is expected.")
    assert "test_note" not in nodes["util.py"]
