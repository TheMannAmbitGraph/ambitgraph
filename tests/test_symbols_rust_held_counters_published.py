"""Rust's held counters reach coverage, once per scan.

Two arms, because the counter's lifecycle has two halves that fail differently:
  PUBLISHED  a scan whose Rust files produce held counts carries those tokens in
             coverage; a counter written and never read is a silent zero under the
             disclosure that names it.
  CLEARED    the counter is reset per scan; one that is never cleared adds the
             previous scan's numbers to its own, which only a second scan in the
             same process can show.
"""
import json

from ambitgraph import symbols as sym
from ambitgraph.config import ScanConfig
from ambitgraph.pipeline import advance

# Fields, enum variants and an item inside a function body: three of the six
# counters with non-zero values.
RUST_SRC = (
    "pub struct Point {\n"
    "    x: i32,\n"
    "    y: i32,\n"
    "}\n"
    "\n"
    "pub enum Shade {\n"
    "    Light,\n"
    "    Dark,\n"
    "}\n"
    "\n"
    "pub fn origin() -> Point {\n"
    "    fn zero() -> i32 { 0 }\n"
    "    Point { x: zero(), y: zero() }\n"
    "}\n"
)


def _scan(tmp_path):
    """Scan a one-file Rust repo and return its symbols artifact.
    @param tmp_path: a fresh folder for the repo and the scan (Path)
    @return: the parsed symbols.json (dict)
    """
    repo = tmp_path / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    (repo / "lib.rs").write_text(RUST_SRC, encoding="utf-8", newline="\n")
    out = tmp_path / "scan"
    advance(repo, ScanConfig(), out)
    return json.loads((out / "results" / "symbols.json").read_text(encoding="utf-8"))


def test_a_rust_scan_publishes_its_held_counters_into_coverage(tmp_path):
    coverage = _scan(tmp_path)["coverage"]
    produced = {token: count for token, count in sym.RS_HELD_COUNTS.items() if count}
    assert produced, "the fixture produced no held counts, so this test would pass vacuously"
    assert {token: coverage.get(token) for token in produced} == produced


def test_the_rust_counter_is_cleared_between_scans_in_one_process(tmp_path):
    first = _scan(tmp_path / "one")
    first_counts = dict(sym.RS_HELD_COUNTS)
    second = _scan(tmp_path / "two")
    second_counts = dict(sym.RS_HELD_COUNTS)
    assert first_counts == second_counts, (
        "the same repo scanned twice in one process gave different held counts: "
        "%s then %s" % (first_counts, second_counts))
    published = {token: second["coverage"].get(token) for token in first_counts if first_counts[token]}
    assert published == {token: count for token, count in first_counts.items() if count}
