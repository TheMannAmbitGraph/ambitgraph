"""Pins for the unvalidated `--cluster` id on `ambit merge` and
`ambit record-landed`. Both options hand the operator's raw string
straight to sinks that never validate it first:
  - `_cmd_merge` (cli.py ~line 255) looks the id up in
    `<scan>/results/duplication.json` (cli.py ~lines 271-273) and, once a
    matching cluster is found, folds the SAME string into a JSP include
    directive it writes into the target app's own pages
    (merge_jsp.py ~lines 452-455), into a filename under the scan's own
    output tree (cli.py ~line 336, the `merge-<id>` artifact directory) and
    under the repo's own `tests_ambit/` tree
    (cli.py ~line 441; merge.py ~line 2675, `make_test_file`), and into a
    triple-quoted docstring of a generated test module that pytest then
    runs (merge.py ~line 2556, `_TEST_TEMPLATE`, filled with `.format()`).
  - `_cmd_record_landed` (cli.py ~line 1663) hands the same raw string to
    `merge.record_landed` (cli.py ~line 1688) with no validation either.

The guard these pins are written against: both `--cluster` options take
`type=_cluster_id_type`, an argparse type check shaped like the existing
`_port_type` (cli.py ~line 1008). A value matching `[A-Za-z0-9_-]+`
(`re.fullmatch`) passes through unchanged; anything else makes argparse
exit with status 2, its error naming the rejected id, BEFORE any file
under the scan directory or the repo directory is read or written.

Three hostile ids below, one aimed at each sink class:
  - `JSP_DIRECTIVE_BREAKOUT_ID` closes the generated
    `<%@ include file="..." %>` directive and opens a new one,
  - `PATH_TRAVERSAL_ID` carries a path separator into a filename built by
    string-prefixing the id (the `merge-<id>` artifact directory, the
    `test_characterize_<id>.py` file),
  - `DOCSTRING_BREAKOUT_ID` closes the generated characterization test's
    own leading triple-quoted docstring and hands the rest of the id to
    the Python interpreter that runs it.

The red without the guard: argparse then accepts any string for
`--cluster`, so no SystemExit ever happens for a hostile id. Every hostile
pin below therefore fails at its own first assertion, `outcome == ("exit", 2)`:
`_cli_outcome` records whatever the tree does instead -- ("returned", ...)
when the merge runs to a refusal of its own, or ("raised", "OSError") where
the id also holds characters a Windows file name cannot (`"`, `<`, `>`) --
so the failure names what happened, before the stderr-content and
nothing-written assertions that follow it ever run. The positive
companion (the minted id `dup001`) passes without the guard: it only proves
the id reaches `_cmd_merge`'s own existing "cluster ... not found"
refusal, a plain return value and never a `SystemExit`, which the guard
does not change for a legal id. In the parametrized parser pin, every
illegal candidate fails without the guard and every legal one passes.
"""
import json

import pytest

from ambitgraph import cli


# ── the three hostile ids, one per sink ─────────────────────────────────────

# closes the `file="..."` attribute, then the directive itself, then opens
# a script tag -- aimed at merge_jsp.py's own include-directive line
JSP_DIRECTIVE_BREAKOUT_ID = 'dup1" %><script>alert(1)</script><%@ page x="'

# a bare path separator plus climb -- aimed at every sink that builds a
# filename by STRING-PREFIXING the id rather than treating it as one
# opaque path component
PATH_TRAVERSAL_ID = "../../escaped"

# closes the generated test module's own leading triple-quoted docstring,
# then appends a statement for the interpreter that later runs that module
DOCSTRING_BREAKOUT_ID = 'dup1"""; import os  #'


# ── literal (non-JSP) merge fixture, reused from tests/test_merge.py's own
# HELPER_A / HELPER_B / CLUSTER / _cli_merge_fixture shape ──────────────────

HELPER_A = '''"""Module a."""

def round2(value):
    """Round to cents."""
    return round(value, 2)


def other(x):
    return x
'''

HELPER_B = '''"""Module b."""
import math


def r2(value):
    """Round to cents."""
    return round(value, 2)
'''


def _literal_merge_fixture(tmp_path, cluster_id):
    """Builds the literal (non-JSP) merge fixture test_merge.py's own
    _cli_merge_fixture wires: two near-identical helper modules under
    repo/pkg, a two-member duplicate cluster naming them, an --inputs file
    of two literal samples (skips the LLM proposal step), with the
    cluster's own id swapped for the one under test."""
    # the two near-identical modules the literal merge lane consolidates
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text(HELPER_A, encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(HELPER_B, encoding="utf-8")
    # one duplicate cluster naming both sites, under the id this pin tests
    cluster = {"id": cluster_id, "size": 2, "medoid": "pkg/a.py::round2",
               "mean_similarity": 1.0, "mean_drift": 0.0,
               "members": [
                   {"anchor": "pkg/a.py::round2", "file": "pkg/a.py",
                    "line": 3, "drift": 0.0},
                   {"anchor": "pkg/b.py::r2", "file": "pkg/b.py",
                    "line": 5, "drift": 0.0}]}
    scan = tmp_path / "scan"
    (scan / "results").mkdir(parents=True)
    (scan / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [cluster]}), encoding="utf-8")
    # the literal samples that skip the LLM proposal step entirely
    inputs = tmp_path / "inputs.json"
    inputs.write_text(json.dumps([[2.345], [0.1]]), encoding="utf-8")
    return repo, scan, inputs


# ── JSP merge fixture, reused from tests/test_merge_jsp.py's own
# jsp_repo / cluster() / CL() shape ─────────────────────────────────────────

JSP_BLOCK = (b"<%!\n"
             b"private String trimOrEmpty(String s) {\n"
             b"  return s == null ? \"\" : s.trim();\n"
             b"}\n"
             b"%>\n")

JSP_PAGE_A = (b"<%@ page pageEncoding=\"UTF-8\" %>\n"
              b"<%-- page A --%>\n"
              + JSP_BLOCK +
              b"<div>alpha</div>\n")

JSP_PAGE_B = (b"<%@ page pageEncoding=\"UTF-8\" %>\n"
              b"<%-- page B, a different preamble --%>\n"
              b"<%-- second line so anchors differ --%>\n"
              + JSP_BLOCK +
              b"<div>beta</div>\n")


def _jsp_merge_fixture(tmp_path, cluster_id):
    """Builds the end-to-end JSP merge fixture test_merge_jsp.py's own
    jsp_repo/cluster() wire: two pages under webapp/pages/ sharing one
    byte-identical <%! %> block, with the cluster's own id swapped for the
    one under test."""
    repo = tmp_path / "repo"
    pages_dir = repo / "webapp" / "pages"
    pages_dir.mkdir(parents=True)
    (pages_dir / "a.jsp").write_bytes(JSP_PAGE_A)
    (pages_dir / "b.jsp").write_bytes(JSP_PAGE_B)
    # BLOCK starts at line 3 of PAGE_A and line 4 of PAGE_B (1-based),
    # the same anchors test_merge_jsp.py's own CL() cluster uses
    cluster = {"id": cluster_id, "size": 2,
               "medoid": "webapp/pages/a.jsp::trimOrEmpty",
               "mean_similarity": 1.0, "mean_drift": 0.0,
               "members": [
                   {"anchor": "webapp/pages/a.jsp::trimOrEmpty",
                    "file": "webapp/pages/a.jsp", "line": "3", "drift": 0.0},
                   {"anchor": "webapp/pages/b.jsp::trimOrEmpty",
                    "file": "webapp/pages/b.jsp", "line": "4", "drift": 0.0}]}
    scan = tmp_path / "scan"
    (scan / "results").mkdir(parents=True)
    (scan / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [cluster], "unanchored": [],
                    "too_short": [], "stats": {}}), encoding="utf-8")
    return repo, scan


# ── record-landed fixture, reused from tests/test_record_landed.py's own
# BUILT / _write_map shape ──────────────────────────────────────────────────

# a fixed, legal cluster id that never equals any hostile id under test, so
# the only way a hostile id could reach anything here is through the parser
RECORD_LANDED_BUILT = {"cluster_id": "dup134",
                       "member_anchors": sorted([
                           "webapp/pages/roster-sync.jsp::flow",
                           "webapp/roster-sync.jsp::flow"]),
                       "status": "built", "from": "run-a-delta3"}


def _record_landed_fixture(tmp_path):
    """Writes a BUILT merged_map.json record under the fixed legal id
    above, in the key order and LF-text style test_record_landed.py's own
    _write_map helper uses."""
    scan = tmp_path / "scan"
    map_path = scan / "map" / "merged_map.json"
    map_path.parent.mkdir(parents=True)
    map_path.write_text(
        json.dumps({"clusters": [RECORD_LANDED_BUILT]}, indent=1),
        encoding="utf-8", newline="\n")
    return scan


# ── a before/after disk snapshot, shared by every hostile pin ──────────────

def _snapshot_tree(*roots):
    """Walks every given directory and records each regular file's full
    path and exact bytes, so a later call can prove nothing on disk
    changed under any of them."""
    snapshot = {}
    for root in roots:
        # a directory that was never created contributes no files at all
        if not root.exists():
            continue
        for found in sorted(root.rglob("*")):
            # only regular files carry content worth comparing
            if found.is_file():
                snapshot[found] = found.read_bytes()
    return snapshot


def _cli_outcome(argv):
    """Run the cli on `argv` and say how it ended, letting no exception
    escape: ("exit", code) for a SystemExit, ("returned", code) for a
    normal return, ("raised", the exception's type name) for anything
    else. A pin asserts the outcome, so whatever a tree without the guard
    does -- proceed, crash on a file name it cannot create, return an
    error of its own -- fails the pin's own assertion and names what
    happened, instead of erroring the test."""
    try:
        return ("returned", cli.main(argv))
    except SystemExit as stop:
        return ("exit", stop.code)
    except Exception as crash:  # a tree without the guard may fail anywhere
        return ("raised", type(crash).__name__)


# ── the three merge sink pins ───────────────────────────────────────────────

def test_a_cluster_id_that_breaks_a_jsp_include_directive_is_refused_before_anything_is_written(
        tmp_path, capsys):
    """Aimed at merge_jsp.py's own include-directive line (~455): the
    end-to-end JSP merge fixture, run with the directive-breakout id,
    must be stopped by argparse before duplication.json is even opened."""
    cluster_id = JSP_DIRECTIVE_BREAKOUT_ID
    repo, scan = _jsp_merge_fixture(tmp_path, cluster_id)
    # the whole test folder, so a write that climbs out of scan or repo
    # still shows
    before = _snapshot_tree(tmp_path)
    outcome = _cli_outcome(["merge", "--demo", "--scan", str(scan), "--repo",
                            str(repo), "--cluster", cluster_id, "--webroot",
                            "webapp"])
    # argparse's own exit status for a rejected --cluster value
    assert outcome == ("exit", 2)
    err = capsys.readouterr().err
    # the guard's error names the exact value it refused
    assert cluster_id in err
    after = _snapshot_tree(tmp_path)
    # no .jspf fragment, no edited page, no merge-<id> artifact directory
    assert after == before


def test_a_cluster_id_that_climbs_out_of_a_prefixed_filename_is_refused_before_anything_is_written(
        tmp_path, capsys):
    """Aimed at cli.py's own `out_scan / f"merge-{cluster['id']}"` line
    (~336): the end-to-end literal merge fixture, run with the
    path-traversal id, must be stopped by argparse before that directory
    is ever built."""
    cluster_id = PATH_TRAVERSAL_ID
    repo, scan, inputs = _literal_merge_fixture(tmp_path, cluster_id)
    before = _snapshot_tree(tmp_path)
    outcome = _cli_outcome(["merge", "--scan", str(scan), "--cluster",
                            cluster_id, "--repo", str(repo), "--inputs",
                            str(inputs), "--demo", "--execute"])
    assert outcome == ("exit", 2)
    err = capsys.readouterr().err
    assert cluster_id in err
    after = _snapshot_tree(tmp_path)
    # no merge-<id> artifact directory, no file written outside it either
    assert after == before


def test_a_cluster_id_that_breaks_the_generated_tests_docstring_is_refused_before_anything_is_written(
        tmp_path, capsys):
    """Aimed at merge.py's own _TEST_TEMPLATE (~2556), filled by
    make_test_file (~2675) and then written to tests_ambit/ and RUN as
    pytest (cli.py ~441): the same literal merge fixture, run with the
    docstring-breakout id, must be stopped by argparse before any of that
    happens."""
    cluster_id = DOCSTRING_BREAKOUT_ID
    repo, scan, inputs = _literal_merge_fixture(tmp_path, cluster_id)
    before = _snapshot_tree(tmp_path)
    outcome = _cli_outcome(["merge", "--scan", str(scan), "--cluster",
                            cluster_id, "--repo", str(repo), "--inputs",
                            str(inputs), "--demo", "--execute"])
    assert outcome == ("exit", 2)
    err = capsys.readouterr().err
    assert cluster_id in err
    after = _snapshot_tree(tmp_path)
    # no tests_ambit/test_characterize_<id>.py, so nothing was ever handed
    # to a pytest subprocess to run
    assert after == before


# ── the same three hostile ids against record-landed ───────────────────────

@pytest.mark.parametrize("hostile_id", [
    JSP_DIRECTIVE_BREAKOUT_ID, PATH_TRAVERSAL_ID, DOCSTRING_BREAKOUT_ID])
def test_a_hostile_cluster_id_is_refused_by_record_landed_before_the_map_is_touched(
        tmp_path, capsys, hostile_id):
    """record-landed takes the same --cluster value straight to
    merge.record_landed (cli.py ~1688, parser ~2258) with no validation
    either; the guard must stop it before merged_map.json is opened."""
    scan = _record_landed_fixture(tmp_path)
    map_path = scan / "map" / "merged_map.json"
    before = map_path.read_bytes()
    outcome = _cli_outcome(["record-landed", "--scan", str(scan),
                            "--cluster", hostile_id, "--client-commit", "a",
                            "--deployed-tip", "b", "--verified-by", "c"])
    assert outcome == ("exit", 2)
    err = capsys.readouterr().err
    assert hostile_id in err
    after = map_path.read_bytes()
    assert after == before


# ── positive companion: a minted id must still clear the parser ────────────

def test_a_minted_cluster_id_passes_the_guard_and_reaches_clis_own_not_found_refusal(
        tmp_path, capsys):
    """Control for every hostile pin above: a legal, minted id (dup001)
    must still reach _cmd_merge's own "cluster ... not found" refusal
    (a plain return value) rather than being stopped at the parser --
    proving the guard's regex does not also reject real cluster ids."""
    cluster_id = "dup001"
    scan = tmp_path / "scan"
    (scan / "results").mkdir(parents=True)
    # duplication results with no cluster named dup001 in them
    (scan / "results" / "duplication.json").write_text(
        json.dumps({"clusters": []}), encoding="utf-8")
    repo = tmp_path / "repo"
    rc = cli.main(["merge", "--scan", str(scan), "--cluster", cluster_id,
                  "--repo", str(repo)])
    out = capsys.readouterr().out
    # cli's OWN refusal, a return value -- never argparse's SystemExit
    assert rc == cli.EXIT_ERROR
    assert f"cluster {cluster_id!r} not found" in out


# ── the parser pin: legal and illegal ids, through cli.main only ───────────

@pytest.mark.parametrize("candidate_id, is_legal", [
    ("dup001", True),
    ("DUP_9-x", True),
    ("", False),
    ("a b", False),
    ("a/b", False),
    ("a.b", False),
    ("é", False),
])
def test_the_parser_accepts_only_the_minted_id_alphabet(
        tmp_path, capsys, candidate_id, is_legal):
    """Drives the parser directly through cli.main, never the private type
    function: a legal id must still reach cli's own "not found" refusal
    with no SystemExit at all; an illegal one must be stopped by argparse
    with SystemExit(2) before duplication.json is ever opened."""
    scan = tmp_path / "scan"
    (scan / "results").mkdir(parents=True)
    (scan / "results" / "duplication.json").write_text(
        json.dumps({"clusters": []}), encoding="utf-8")
    repo = tmp_path / "repo"
    argv = ["merge", "--scan", str(scan), "--cluster", candidate_id,
            "--repo", str(repo)]
    expected = ("returned", cli.EXIT_ERROR) if is_legal else ("exit", 2)
    assert _cli_outcome(argv) == expected
