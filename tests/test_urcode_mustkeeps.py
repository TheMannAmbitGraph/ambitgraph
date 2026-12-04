"""What the NEXT screen must keep from the product pages it replaces —
every pin here must be green before those pages can retire.

  * THE SEARCH finds symbols with all four required properties: substring
    (never prefix), case-insensitive both sides, every symbol kind the
    scan named, and the hit is the PAIR (symbol, defining file) — plus
    a NAMED row cap with an explicit show-all path. The payload ships
    FULL symbol lists: a 60-per-file cap hides 1,719 of 10,915 symbols
    on a measured scan of this repository, and a search over a capped
    list is a silent lie.
  * THE THREE LIBRARY SENTENCES carried verbatim (the trust claim, the
    containment mental model, the navigation line).
  * THE NOTATION KEY leads with the proven/matched distinction, and
    the whole map DRAWS unproven edges (dashed, headless) — a key that
    says "dashed = matched, not proven" over a map that hides unproven
    edges entirely would be a sentence about nothing.
"""
import json
import re

from ambitgraph import omniscient_next as _next

from test_shell_urcode_next import (EDGES_FIXTURE, SYMBOLS_FIXTURE,
                                    _root, _screen)


def test_the_payload_ships_every_symbol(tmp_path):
    big = dict(SYMBOLS_FIXTURE)
    big["files"] = list(SYMBOLS_FIXTURE["files"]) + [
        {"uid": "z/big.py", "lines": 900, "lang": "python",
         "symbols": [{"name": f"sym_{i}", "kind": "function"}
                     for i in range(70)]}]
    root = tmp_path / "full-syms"
    run = root / "run-20260914T000000Z"
    res = run / "results"
    res.mkdir(parents=True)
    (run / "scan.json").write_text('{"repo": "C:/x"}', encoding="utf-8")
    (res / "edges.json").write_text(json.dumps(EDGES_FIXTURE),
                                    encoding="utf-8")
    (res / "symbols.json").write_text(json.dumps(big), encoding="utf-8")
    data = _next.build_data(str(run))
    node = next(n for n in data["nodes"] if n["id"] == "z/big.py")
    assert len(node["syms"]) == 70, \
        f"the payload capped syms at {len(node['syms'])} — a search " \
        "over a capped list silently misses everything past the cap"


def test_the_search_module_carries_the_four_properties(tmp_path):
    _, screen = _screen(tmp_path)
    assert "class SearchDrop" in screen, "the search is its own module"
    assert screen.count(".toLowerCase()") >= 2, \
        "case-insensitive means BOTH sides lowered"
    assert ".includes(" in screen, "substring match, never prefix"
    assert "SEARCH_ROW_CAP" in screen, "the row cap is NAMED"
    assert "show all" in screen, "the explicit uncap path"
    assert "sd-file" in screen and "sd-sym" in screen, \
        "file rows and symbol-pair rows are distinct surfaces"


def test_the_three_library_sentences_verbatim(tmp_path):
    _, screen = _screen(tmp_path)
    # the trust claim names what is measured, and in the next sentence the one
    # kind of line on these pages that a model wrote
    assert ("Files, definitions and connections are measured from the code "
            "alone: no model, no network.") in screen
    assert ("A line marked EXPLAINED was written by an assistant's model, "
            "which was given your code to read.") in screen
    assert ("A repository's slots hold packages and directories; a "
            "directory's slots hold modules and directories (mixed, as "
            "siblings); a module's slots hold classes and functions."
            ) in screen
    assert "A family tile opens its board; every name opens its page." \
        in screen


def test_the_notation_key_leads_with_the_proven_distinction(tmp_path):
    html, screen = _screen(tmp_path)
    assert "wm-key" in screen, "the key panel exists"
    key = screen.split("wm-key", 1)[1]
    first = key.find("dashed = matched, not proven")
    assert first != -1, "the key carries the lead sentence"
    second = key.find("arrowhead = direction")
    assert second != -1 and first < second, \
        "the proven/matched distinction comes FIRST in the key"
    assert "calls (\u00d7N call sites)" in screen or \
        "calls (×N call sites)" in screen
    assert "include (compile-time merge)" in screen
    # a display:flex rule beats the hidden attribute's UA default — the
    # guard keeps the key genuinely closable (the rule lives in the
    # page's stylesheet, not the section markup)
    assert ".wm-key[hidden]{display:none}" in html


def test_the_whole_map_draws_unproven_edges_dashed(tmp_path):
    _, screen = _screen(tmp_path)
    assert 'k==="unp"' in screen
    assert "setLineDash" in screen, \
        "unproven edges DRAW (dashed) — the key's lead sentence must " \
        "be about something visible"
    # scoped to the DRAW pass: the LAYOUT pass legitimately skips
    # unproven edges (a matched-not-proven claim must not shape the
    # geometry), but the renderer must show them
    draw = screen.split("two-tone", 1)[1][:2500]
    assert re.search(r'unp"\)\s*return', draw) is None, \
        "the skip-unproven return is gone from the DRAW pass"
