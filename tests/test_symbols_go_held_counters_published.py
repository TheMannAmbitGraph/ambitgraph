"""GO'S HELD COUNTERS MUST REACH COVERAGE -- the disclosure, not just the counter.

THE DEFECT THIS PINS IS THE ONE symbols.py ITSELF DESCRIBES. GO_HELD_COUNTS' own
comment:

    "a module-level Counter the scan reads into. A count returned to a caller that reads
     only the list is not merely dropped -- it is SILENTLY ZERO under a disclosure_ref
     that names it."

And Go's LangSpec disclosure_ref DOES name it: "the published coverage counters
symbols.GO_HELD_TOKENS names: const/var emit NO rows and are held as LINES AT MEMBER
POSITION ...".

A `GO_HELD_COUNTS` written by the extractor and read by NOTHING -- absent from the publish
condition, absent from the publish loop, with no `GO_HELD_TOKENS` -- would let a Go scan
hold tens of thousands of const/var member lines and disclose zero of them: the reader
would see a Go unit with no consts and no statement that any were held, under a disclosure
that points at a counter the product never shows.

    A COUNTER THAT IS ONLY EVER INCREMENTED CANNOT FAIL VISIBLY. That is symbols.py's own
    sentence, about the C++ counters; the Go counters carry the identical hazard.

TWO ARMS, because the lifecycle has two halves and they fail differently:

  PUBLISHED  a scan whose Go files produce held counts must carry those tokens in
             coverage. Absent means the disclosure is silently zero.
  CLEARED    the counter must be reset per scan. C++'s comment records exactly this bug --
             "written on every scan and never cleared, so a second scan in one process
             disclosed the first scan's numbers added to its own" -- and the Go counter
             must sit in the same reset block. Two scans in one process is the test,
             because one scan can never show it.
"""
import json

import pytest

from ambitgraph import symbols as sym
from ambitgraph.config import ScanConfig
from ambitgraph.pipeline import advance

# Every key the Go extractor writes. Kept as a literal rather than read from
# sym._HELD_KEYS so that DELETING a key from the engine reds this test instead of
# silently shrinking what it checks -- the guard-on-the-guard shape the Swift
# conformance file uses for its kind set.
DECLARED_HELD_KEYS = {
    "const_var_member_lines",
    "generic_or_array_held",
    "interface_method_specs",
    "interface_non_method_elements",
    "non_column_zero_heads",
}

# Const/var group members and an interface with a method spec and a type-set element:
# between them these produce three of the five counters with non-zero values.
GO_SRC = (
    "package main\n"
    "\n"
    "const (\n"
    "\tAlpha = 1\n"
    "\tBeta  = 2\n"
    ")\n"
    "\n"
    "var (\n"
    "\tGamma = 3\n"
    ")\n"
    "\n"
    "type Reader interface {\n"
    "\tRead(p []byte) (int, error)\n"
    "\t~string | ~int\n"
    "}\n"
    "\n"
    "func Run() int {\n"
    "\treturn Alpha\n"
    "}\n"
)


def _scan(tmp_path, name="a.go"):
    repo = tmp_path / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    (repo / name).write_text(GO_SRC, encoding="utf-8", newline="\n")
    out = tmp_path / "scan"
    advance(repo, ScanConfig(), out)
    return json.loads((out / "results" / "symbols.json").read_text(encoding="utf-8"))


def test_the_declared_key_set_matches_the_engines_own(tmp_path):
    """The guard on the guard: a key added to or removed from the engine without
    being reflected here would let this file check a shrinking population while
    still reporting green."""
    assert set(sym._HELD_KEYS) == DECLARED_HELD_KEYS


def test_a_go_scan_publishes_its_held_counters_into_coverage(tmp_path):
    """THE DISCLOSURE ARM. The counters exist to be READ; a scan that produces them
    and publishes nothing is the silent-zero the disclosure_ref promises against."""
    art = _scan(tmp_path)
    coverage = art["coverage"]
    produced = {k: v for k, v in sym.GO_HELD_COUNTS.items() if v}
    assert produced, (
        "the fixture produced no held counts at all, so this test would pass "
        "vacuously -- fix the fixture, not the assertion")
    missing = [k for k in produced if k not in coverage]
    assert not missing, (
        "Go held counters produced but ABSENT from coverage: %s. They are written "
        "into GO_HELD_COUNTS and never published, so the disclosure_ref that names "
        "GO_HELD_COUNTS points at a number no reader ever sees." % missing)
    for k, v in produced.items():
        assert coverage[k] == v, (k, coverage[k], v)


def test_a_zero_counter_is_absent_rather_than_published_as_zero(tmp_path):
    """The additive posture every other language's held block takes: a counter
    publishes only when non-zero, so a clean scan says nothing rather than
    asserting an uninformative zero."""
    art = _scan(tmp_path)
    coverage = art["coverage"]
    for k in DECLARED_HELD_KEYS:
        if not sym.GO_HELD_COUNTS.get(k):
            assert k not in coverage, (
                "%s is zero for this scan but was published anyway" % k)


def test_the_counter_is_cleared_between_scans_in_one_process(tmp_path):
    """THE LIFECYCLE ARM, and it needs TWO scans -- one can never show it.

    symbols.py's own C++ comment records this exact bug: counters "written on every
    scan and never cleared, so a second scan in one process disclosed the first
    scan's numbers added to its own." A Go counter missing from that same reset
    block would make the second scan below report double.
    """
    first = _scan(tmp_path / "one")
    first_counts = dict(sym.GO_HELD_COUNTS)
    second = _scan(tmp_path / "two")
    second_counts = dict(sym.GO_HELD_COUNTS)
    assert first_counts == second_counts, (
        "the same repo scanned twice in one process produced different held "
        "counts -- the counter is accumulating across scans: %s vs %s"
        % (first_counts, second_counts))
    for k, v in first_counts.items():
        if v:
            assert second["coverage"].get(k) == v, (
                "second scan published %s = %r, first published %r"
                % (k, second["coverage"].get(k), v))
