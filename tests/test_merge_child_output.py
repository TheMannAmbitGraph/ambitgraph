"""`ambit merge` runs pytest over the characterization tests it writes, as a child process, and reads the child's
output back for the evidence line of its report. That output is read in the encoding the child writes, whatever the
caller's environment names and whatever the scanned repository's own pytest setup prints.

THE HAZARD: a child's standard streams take their encoding from the console code page, or from PYTHONIOENCODING when
the environment sets it, while a parent that decodes with text=True alone reads them in its locale's encoding. When
the two differ, a byte the locale's encoding has no character for kills the parent's reader thread: the captured
output comes back None, and the command stops with a TypeError instead of a report.

Each case gives the scanned repository a conftest.py whose closing-summary hook prints a line of Hebrew and Cyrillic
letters, then runs the real command line end to end, once with the caller's PYTHONIOENCODING unset and once set to
UTF-8, for the literal merge and for the parameterized one.
"""
import json

import pytest

from ambitgraph.cli import EXIT_ERROR, main
from test_merge import _cli_merge_fixture  # tests/test_merge.py
from test_parameterized_e2e import _merge, _ratify  # tests/test_parameterized_e2e.py
from test_parameterized_wall import param_cluster, param_repo, param_scan  # tests/test_parameterized_wall.py

#: letters whose UTF-8 bytes include 0x90 and 0x81, two bytes cp1252 leaves undefined, so a parent decoding them in
#: that encoding raises rather than misreads
FOREIGN_LINE = "סיכום-итог"

#: a scanned repository's own pytest hook, printing the foreign line in the closing summary even under -q
REPO_CONFTEST = (
    "def pytest_terminal_summary(terminalreporter):\n"
    "    terminalreporter.write_line(" + repr(FOREIGN_LINE) + ")\n")


def _repo_prints_a_foreign_summary_line(repo):
    """Give the scanned repository a conftest.py beside the generated tests, where the child pytest loads it."""
    tests_dir = repo / "tests_ambit"
    tests_dir.mkdir(exist_ok=True)
    (tests_dir / "conftest.py").write_text(REPO_CONFTEST, encoding="utf-8", newline="\n")


@pytest.fixture(params=["unset", "utf-8"])
def caller_stream_encoding(request, monkeypatch):
    """The caller's PYTHONIOENCODING: absent, or UTF-8, which the child then writes while a locale decoder reads."""
    if request.param == "unset":
        monkeypatch.delenv("PYTHONIOENCODING", raising=False)
    else:
        monkeypatch.setenv("PYTHONIOENCODING", request.param)
    return request.param


def test_the_literal_merge_reads_its_test_childs_foreign_output(tmp_path, capsys, caller_stream_encoding):
    """The literal merge's two pytest runs (before and after the change) each print the foreign line; the command
    still finishes with exit 0 and a report whose evidence names pytest's own count. Revert-red: decode the child with
    text=True alone and, under a cp1252 locale with the caller's PYTHONIOENCODING set to UTF-8, the captured output is
    None and the command raises TypeError."""
    repo, scan, inputs = _cli_merge_fixture(tmp_path)
    _repo_prints_a_foreign_summary_line(repo)
    rc = main(["merge", "--scan", str(scan), "--cluster", "dup007",
               "--repo", str(repo), "--inputs", str(inputs), "--demo", "--execute"])
    out = capsys.readouterr().out
    assert rc == 0, out
    report = (scan / "merge-dup007" / "merge-report.html").read_text(encoding="utf-8")
    assert " passed" in report


def test_the_parameterized_merge_reads_its_test_childs_foreign_output(tmp_path, capsys, caller_stream_encoding):
    """The parameterized merge runs the same kind of child, through its own runner: after ratification it still
    finishes with exit 0 and writes its report. Revert-red: as for the literal merge."""
    repo = param_repo(tmp_path)
    cluster = param_cluster()
    scan = param_scan(tmp_path, cluster)
    assert _merge(scan, repo) == EXIT_ERROR
    sha = json.loads((scan / "parameterize-dup003" / "proposal.json")
                     .read_text(encoding="utf-8"))["proposal_sha256"]
    assert _ratify(scan, cluster, sha) == 0
    _repo_prints_a_foreign_summary_line(repo)
    rc = _merge(scan, repo)
    out = capsys.readouterr().out
    assert rc == 0, out
    report = (scan / "parameterize-dup003" / "merge-report.html").read_text(encoding="utf-8")
    assert " passed" in report
