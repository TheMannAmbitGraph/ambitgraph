"""Every language's held counters reach the scan's coverage and are cleared once per scan.

A grammar in ambitgraph/symbols.py keeps the facts it counts but does not list in a
module-level Counter named `<P>_COUNTS`, names the tokens it may publish in a sibling
tuple `<P>_TOKENS`, and depends on three hand-written sites in `build_symbols_artifact`:
the per-scan reset, the condition that opens its publish block, and the loop that copies
each token into `coverage`. A pair missing from any of the three fails silently: the
counts are written and never shown, or a second scan in one process adds the first scan's
counts to its own.

The population is read from the module itself, so a language that declares a new pair is
checked the day it is declared, without an edit here.

What this file cannot see: counts kept outside a `<P>_COUNTS` / `<P>_TOKENS` pair; a token
published under a key other than its own name; a published number that is wrong for a
reason other than the reset.
"""
import json
import re
from collections import Counter
from pathlib import Path

import pytest

from ambitgraph import symbols as sym
from ambitgraph.config import ScanConfig
from ambitgraph.pipeline import advance

PYTHON_SOURCE = "def ping():\n    return 1\n"


def held_counter_pairs(module):
    """Return every held-counter pair a module declares.
    Logic: a module-level Counter named `<P>_COUNTS` whose `<P>_TOKENS` sibling is a
    non-empty tuple of strings.

    @param module: the module to read (module)
    @return: prefix -> (tokens, counter), in prefix order (dict)
    """
    pairs = {}
    for name, value in sorted(vars(module).items()):
        if not name.endswith("_COUNTS") or not isinstance(value, Counter):
            continue
        # the prefix is the name with its "_COUNTS" suffix removed
        prefix = name[: -len("_COUNTS")]
        tokens = getattr(module, prefix + "_TOKENS", None)
        # a tokens tuple qualifies only when it is non-empty and every member is a string
        if isinstance(tokens, tuple) and tokens and all(isinstance(t, str) for t in tokens):
            pairs[prefix] = (tokens, value)
    return pairs


def scan_coverage(folder):
    """Scan a one-file Python repository and return the symbols artifact's coverage.

    @param folder: an empty folder that receives the repository and the scan output (Path)
    @return: the `coverage` mapping of results/symbols.json (dict)
    """
    repo = folder / "repo"
    repo.mkdir(parents=True)
    (repo / "ping.py").write_text(PYTHON_SOURCE, encoding="utf-8", newline="\n")
    out = folder / "scan"
    advance(repo, ScanConfig(), out)
    artifact = json.loads((out / "results" / "symbols.json").read_text(encoding="utf-8"))
    return artifact["coverage"]


def wiring_problems(tmp_path, monkeypatch, prefix, tokens, counts):
    """Plant a distinct count for every token of a pair during two scans and report what went missing.
    Logic: wraps the Python extractor so each extraction adds the token's index plus two to
    it (no two tokens of a pair share a count, and none equals 1), scans twice in one process,
    then checks each token was counted, published at the counter's own value, and not
    carried from the first scan into the second.

    @param tmp_path: a fresh folder for both scans (Path)
    @param monkeypatch: the pytest fixture that restores the extractor table afterwards (MonkeyPatch)
    @param prefix: the pair's prefix, used in the messages (str)
    @param tokens: the tokens the pair may publish (tuple)
    @param counts: the pair's module-level counter (Counter)
    @return: one message per defect, empty when the pair is wired at all three sites (list)
    """
    real_python_extractor = sym._EXTRACTORS["py"]

    def planting_extractor(text):
        """Run the real Python extractor and add each token's own planted count.

        @param text: the file's source text (str)
        @return: the real extractor's rows (list)
        """
        rows = real_python_extractor(text)
        # index + 2: distinct per token and never 1, so a constant or a sibling's count cannot pass
        for index, token in enumerate(tokens):
            counts[token] += index + 2
        return rows

    monkeypatch.setitem(sym._EXTRACTORS, "py", planting_extractor)
    try:
        scan_coverage(tmp_path / "first")
        after_first = {token: counts[token] for token in tokens}
        second_coverage = scan_coverage(tmp_path / "second")
        after_second = {token: counts[token] for token in tokens}
    finally:
        # planted counts never outlive the test that planted them
        counts.clear()
    problems = []
    for token in tokens:
        if after_first[token] < 1:
            problems.append("%s: %s read 0 after the scan (never counted, or reset after publishing instead of before)"
                            % (prefix, token))
        if second_coverage.get(token) != after_second[token]:
            problems.append("%s: %s not published (coverage %r, counter %r)"
                            % (prefix, token, second_coverage.get(token), after_second[token]))
        if after_second[token] != after_first[token]:
            problems.append("%s: %s not cleared between scans (%r then %r)"
                            % (prefix, token, after_first[token], after_second[token]))
    return problems


POPULATION = sorted(held_counter_pairs(sym))


def test_the_population_is_every_held_counter_the_module_declares():
    """The pairs read at import equal every `<P>_COUNTS` name symbols.py's own text declares."""
    source = Path(sym.__file__).read_text(encoding="utf-8")
    # every column-zero binding of a name <P>_COUNTS, annotated or not, whatever it is bound to
    declared = set(re.findall(r"^([A-Z][A-Z_]*)_COUNTS\b\s*[:=]", source, re.M))
    assert "GO_HELD" in POPULATION
    assert set(POPULATION) == declared, (
        "declared in the text but not a complete pair: %s; a pair not declared in the text: %s"
        % (sorted(declared - set(POPULATION)), sorted(set(POPULATION) - declared)))


@pytest.mark.parametrize("prefix", POPULATION)
def test_every_held_counter_is_published_into_coverage(prefix, tmp_path, monkeypatch):
    """A scan that counts every token of the pair carries each token in its coverage."""
    tokens, counts = held_counter_pairs(sym)[prefix]
    problems = wiring_problems(tmp_path, monkeypatch, prefix, tokens, counts)
    assert [p for p in problems if "cleared" not in p] == []


@pytest.mark.parametrize("prefix", POPULATION)
def test_every_held_counter_is_cleared_between_scans(prefix, tmp_path, monkeypatch):
    """Two scans in one process: the second scan's count is its own, never the sum of both."""
    tokens, counts = held_counter_pairs(sym)[prefix]
    problems = wiring_problems(tmp_path, monkeypatch, prefix, tokens, counts)
    # a never-counted token is kept here too, so this arm cannot pass on an empty plant
    assert [p for p in problems if "published" not in p] == []


def test_a_new_languages_pair_that_nobody_wired_is_reported(tmp_path, monkeypatch):
    """A pair declared but wired nowhere is read into the population and reported on both arms."""
    unwired_counts = Counter()
    monkeypatch.setattr(sym, "ZZ_HELD_COUNTS", unwired_counts, raising=False)
    monkeypatch.setattr(sym, "ZZ_HELD_TOKENS", ("zz_things_held",), raising=False)
    pairs = held_counter_pairs(sym)
    assert "ZZ_HELD" in pairs
    problems = wiring_problems(tmp_path, monkeypatch, "ZZ_HELD", *pairs["ZZ_HELD"])
    assert problems == [
        "ZZ_HELD: zz_things_held not published (coverage None, counter 4)",
        "ZZ_HELD: zz_things_held not cleared between scans (2 then 4)",
    ]
