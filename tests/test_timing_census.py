"""The timing-census guard: the ``timing`` marker's own census, both
directions, held statically (no clocks run here).

RED when a detected in-scope timing assertion sits in a test function not
marked ``@pytest.mark.timing``; RED when a function marked ``timing``
carries no detected row; RED on a bare ``time.sleep`` that is neither
marked nor classified in an allow list -- a timing_census_allow.txt beside the
tests it covers, keyed from the repository root (each entry carries its
reason inline on the line).

The detector lives in tests/timing_detector.py.  Every verdict here first
requires its positive control (a planted dirty module carrying one of every
category) to be fully detected -- a blind instrument refuses to judge.

The full instrument report (in-scope rows, the out-of-scope hang-guard and
clock-fixture lists, bare sleeps, allow entries, and the closing TOTAL
line) prints on every scan, so a failure names its rows itself.
"""
import os
import sys

import timing_detector as td

# the repo root is the directory holding this tests/ directory
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# one scan per process: the report is cached after its first evaluation
_CACHE = {}


def _report():
    """Evaluate the repo once, print the instrument report, cache it.

    The positive control runs inside td.evaluate before any repo verdict;
    a control failure surfaces here as a hard failure in every guard test."""
    if "report" not in _CACHE:
        # the report must survive a cp1252 console when run uncaptured
        if hasattr(sys.stdout, "reconfigure"):
            try:
                sys.stdout.reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass
        report = td.evaluate(REPO_ROOT)
        for line in td.render(report):
            print(line)
        _CACHE["report"] = report
    report = _CACHE["report"]
    assert report["control_ok"], (
        "POSITIVE CONTROL FAILED -- the detector is blind to: "
        + "; ".join(report["control_missing"]))
    return report


def _lines(rows):
    """Format violation rows one per line for an assertion message."""
    return "\n".join("  " + (repr(r) if isinstance(r, td.Row) else str(r))
                     for r in rows)


def test_the_planted_control_is_fully_detected_before_any_verdict():
    """The instrument proves it can see every category before judging."""
    report = _report()
    assert report["control_ok"]
    # a parse failure anywhere leaves the census PARTIAL -- refuse that too
    assert report["passed"] == report["scanned"], (
        "PARTIAL scan: {0} of {1} test files parsed".format(
            report["passed"], report["scanned"]))


def test_the_planted_control_counts_are_exact_not_a_floor():
    """The control expectations equal the planted counts exactly, and the
    comparison notices a count ABOVE its expectation: a rule firing twice
    for one planted row reads as a defective instrument, never as surplus
    coverage."""
    rows, marked, ok = td.scan_source(td.CONTROL_SOURCE, "control_fixture.py")
    assert ok
    got = {}
    for r in rows:
        got[r.category] = got.get(r.category, 0) + 1
    assert got == td.CONTROL_EXPECTED, (
        "the planted counts drifted from the expectations: {0}".format(got))
    # lower one expectation so the true count sits ABOVE it; the control
    # must refuse, which only an equality comparison can do
    lowered = dict(td.CONTROL_EXPECTED)
    lowered["duration_vs_literal"] -= 1
    original = td.CONTROL_EXPECTED
    td.CONTROL_EXPECTED = lowered
    try:
        ctrl_ok, missing = td.run_control()
    finally:
        td.CONTROL_EXPECTED = original
    assert not ctrl_ok, (
        "a category counted above its expectation passed the control -- "
        "the comparison is a floor, not an equality")
    assert any("duration_vs_literal" in m for m in missing)


def test_every_in_scope_timing_assertion_sits_in_a_marked_function():
    """Direction one: a detected duration assertion, deadline wait, or
    timing-constant sleep forces @pytest.mark.timing on its test function,
    or an allow-list entry when the unit is not a collectible test."""
    report = _report()
    assert not report["unmarked"], (
        "in-scope timing assertions in functions not marked timing:\n"
        + _lines(report["unmarked"]))
    assert not report["unclassified"], (
        "in-scope timing rows in unmarkable units lacking an allow-list "
        "entry:\n" + _lines(report["unclassified"]))


def test_every_timing_mark_carries_a_detected_row():
    """Direction two: a marker needs its own census -- a timing mark on a
    function where nothing timing-shaped is detected is vacuous and RED."""
    report = _report()
    assert not report["vacuous"], (
        "timing marks with no detected timing row:\n"
        + _lines(["{0}::{1}".format(f, u) for f, u in report["vacuous"]]))


def test_every_bare_sleep_is_classified():
    """A bare time.sleep is either declared timing (marked) or classified
    in the allow-list with its reason inline; the allow-list itself must
    stay well-formed and free of stale entries."""
    report = _report()
    assert not report["allow_errors"], (
        "malformed allow-list lines:\n" + _lines(report["allow_errors"]))
    assert not report["bare"], (
        "unclassified bare sleeps (mark the test timing, or add an entry with "
        "its reason to the timing_census_allow.txt beside the test):\n"
        + _lines(report["bare"]))
    assert not report["stale_allow"], (
        "stale allow-list entries matching no detected row:\n"
        + _lines(["{0}::{1}".format(f, u) for f, u in report["stale_allow"]]))


def _write_tree(root, files):
    """Write a small repository of named text files under one root.

    @param root: the repository's root folder (pathlib.Path)
    @param files: each file's repository-relative path, forward slashes, mapped to its text (dict)
    """
    for relative_path, text in files.items():
        path = root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")   # LF bytes on every platform


# one test function in a nested test folder, whose bare sleep only an allow list can classify
NESTED_TEST_FILE = "tools/tests/test_nested_wait.py"
NESTED_TEST_SOURCE = "import time\n\n\ndef test_waits():\n    time.sleep(0.01)\n"
NESTED_KEY = NESTED_TEST_FILE + "::test_waits"
ROOT_LIST = "tests/" + td.ALLOW_NAME
NESTED_LIST = "tools/tests/" + td.ALLOW_NAME


def test_an_allow_list_beside_the_tests_it_covers_classifies_their_bare_sleep(tmp_path):
    """A nested folder's own allow list classifies the bare sleep of a test in that folder.
    Logic: the repository's only allow list sits in the tests folder under tools and keys its
    entry from the repository root; the guard must read that list, so the sleep is neither bare nor its entry stale.

    @param tmp_path: a fresh folder that becomes the repository root (pathlib.Path)
    """
    _write_tree(tmp_path, {
        NESTED_TEST_FILE: NESTED_TEST_SOURCE,
        NESTED_LIST: NESTED_KEY + " -- waits on a stand-in process by design\n",
    })
    report = td.evaluate(str(tmp_path))
    assert report["control_ok"]
    assert (NESTED_TEST_FILE, "test_waits") in report["allow"], (
        "the guard never read the allow list beside the tests it covers")
    assert not report["bare"], "a bare sleep its folder's list classifies:\n" + _lines(report["bare"])
    assert not report["allow_errors"] and not report["stale_allow"]


def test_a_key_in_two_allow_lists_is_an_allow_error_naming_both(tmp_path):
    """One test classified by two allow lists is refused, by one error that names both lists.

    @param tmp_path: a fresh folder that becomes the repository root (pathlib.Path)
    """
    entry = NESTED_KEY + " -- waits on a stand-in process by design\n"
    _write_tree(tmp_path, {NESTED_TEST_FILE: NESTED_TEST_SOURCE, ROOT_LIST: entry, NESTED_LIST: entry})
    report = td.evaluate(str(tmp_path))
    # the root list's path ends the nested list's path, so the root list is sought with the nested path removed
    named_both = [error for error in report["allow_errors"]
                  if NESTED_KEY in error and NESTED_LIST in error and ROOT_LIST in error.replace(NESTED_LIST, "")]
    assert len(named_both) == 1, (
        "a key in two allow lists was not refused naming both:\n" + _lines(report["allow_errors"]))


def test_each_malformed_allow_line_names_the_list_it_is_in(tmp_path):
    """A malformed line's error opens with the repository-relative path of the list that holds it.

    @param tmp_path: a fresh folder that becomes the repository root (pathlib.Path)
    """
    _write_tree(tmp_path, {
        ROOT_LIST: "a line with no reason on it\n",
        NESTED_LIST: NESTED_KEY + "\n",
    })
    errors = td.evaluate(str(tmp_path))["allow_errors"]
    assert len(errors) == 2, "want one error per malformed line:\n" + _lines(errors)
    assert sum(error.startswith(ROOT_LIST + " ") for error in errors) == 1, _lines(errors)
    assert sum(error.startswith(NESTED_LIST + " ") for error in errors) == 1, _lines(errors)
