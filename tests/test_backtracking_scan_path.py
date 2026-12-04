"""The scan command finishes a repository whose one admitted script holds a long string after a field label.

The scan's inventory admits a script up to 400,000 bytes whose average non-blank line stays within 400 characters, so a
script of ordinary functions can carry one very long line and still be read. Blanking turns that line's string into a
run of spaces right after the field label, where a pattern with overlapping repeats would retry it many ways. The test
builds such a repository, proves the inventory admits the script, runs the real scan command in a child process under
a time bound, and checks that the script's symbols reach the scan's output.
"""
import json
import os
import pathlib
import subprocess
import sys
import time

import pytest

from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory

ROOT = pathlib.Path(__file__).resolve().parents[1]   # the repository root: this file's folder's parent

# The long string's length and the ordinary functions around it: the string is long enough that a backtracking read
# would run for over an hour, and the functions keep the script's average line well within the inventory's cap.
LONG_STRING_LENGTH = 24000
ORDINARY_FUNCTIONS = 40
# Seconds the scan child may run: a linear scan of this repository takes a few seconds.
SCAN_BOUND_SECONDS = 90


def strings_module(string_length, function_count):
    """Build a script of ordinary functions, one class with an arrow-function field, and one long field string.

    @param string_length: how many characters the long string holds (int)
    @param function_count: how many ordinary three-line functions precede the class (int)
    @return: the script's text (str)
    """
    # one three-line function per index, each returning its argument plus the index
    functions = "".join(f"function step{index}(value) {{\n  return value + {index};\n}}\n"
                        for index in range(function_count))
    # "w " pairs: a body of the given length, rounded down to an even count
    long_string = "w " * (string_length // 2)
    return (functions
            + "class Panel {\n"
              "  render = () => {\n"
              "    return \"drawn\";\n"
              "  };\n"
              "}\n"
              "const strings = {\n"
              f"  greeting:\"{long_string}\",\n"
              "};\n")


def test_the_scan_reads_an_admitted_script_holding_one_long_field_string_within_the_bound(tmp_path):
    """The script is admitted, the scan finishes within the bound, and its functions, class and field all arrive.

    @param tmp_path: a fresh folder for the invented repository and the scan's output, given by pytest (pathlib.Path)
    """
    repository = tmp_path / "repo"
    (repository / "src").mkdir(parents=True)
    (repository / "src" / "strings.js").write_text(strings_module(LONG_STRING_LENGTH, ORDINARY_FUNCTIONS),
                                                   encoding="utf-8", newline="\n")
    # the inventory admits the script under the default caps on size and average line length
    admitted = [row["path"] for row in build_inventory(repository, ScanConfig())["manifest"]]
    assert admitted == ["src/strings.js"]

    output_folder = tmp_path / "scan"
    command = [sys.executable, "-m", "ambitgraph", "scan", str(repository), "--out", str(output_folder),
               "--deterministic"]
    # this process's environment, plus the switch that keeps any browser from opening
    environment = {**os.environ, "AMBIT_NO_BROWSER": "1"}
    began = time.perf_counter()
    try:
        completed = subprocess.run(command, cwd=str(ROOT), env=environment, capture_output=True, text=True,
                                   encoding="utf-8", timeout=SCAN_BOUND_SECONDS)
    except subprocess.TimeoutExpired:
        pytest.fail(f"the scan did not finish within {SCAN_BOUND_SECONDS} s")
    # the scan's wall-clock seconds, printed so a run's output records them
    print(f"LINEAR-READ scan {time.perf_counter() - began:.4f} s", flush=True)
    # on a failed scan, the last 2,000 characters of its error output explain why
    assert completed.returncode == 0, completed.stderr[-2000:]

    # the scan's symbol output, read from its results folder
    plane = json.loads((output_folder / "results" / "symbols.json").read_text(encoding="utf-8"))
    # the script's row in that output, found by its path
    row = next(file_row for file_row in plane["files"] if file_row["uid"] == "src/strings.js")
    # the names of the symbols the row carries
    names = {symbol["name"] for symbol in row["symbols"]}
    # every ordinary function's name, plus the class and its arrow-function field
    assert names == {f"step{index}" for index in range(ORDINARY_FUNCTIONS)} | {"Panel", "render"}
