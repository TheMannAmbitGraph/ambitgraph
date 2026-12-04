"""Symbol identity: uid = canonical path; symbol id = uid#name(~N);
the LLM plane stays untouched; the additive per-unit `symbol` join resolves
exact | unique_token | none, never a guess; duplication._find_line consults
symbol.line first; a rename carries forward only on an exact, unambiguous
sha1 match.
"""
from ambitgraph.config import ScanConfig
from ambitgraph.duplication import _find_line
from ambitgraph.pipeline import _units_key
from ambitgraph import symbols as sym
from ambitgraph.inventory import build_inventory


FILE_ROW = {
    "uid": "src/app.py", "sha1": "abc123def456", "bytes": 100, "lines": 10,
    "lang": "py", "family": None, "group": "src",
    "symbols": [
        {"name": "BaseWidget", "kind": "class", "line": 1,
         "signature": "class BaseWidget", "doc": "", "visibility": "public"},
        {"name": "render", "kind": "method", "line": 2,
         "signature": "def render(self)", "doc": "", "visibility": "module"},
    ],
}
FILES_BY_UID = {"src/app.py": FILE_ROW}


def test_34_uid_byte_identical_across_two_scans(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.py").write_text("def f():\n    pass\n", encoding="utf-8")
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    plane1 = sym.build_file_plane(root, inv["manifest"], cfg)
    plane2 = sym.build_file_plane(root, inv["manifest"], cfg)
    assert [f["uid"] for f in plane1["files"]] == [f["uid"] for f in plane2["files"]]


def test_35_duplicate_symbol_name_gets_tilde2_in_line_order():
    symbols_sorted = [
        {"name": "foo", "line": 5},
        {"name": "bar", "line": 6},
        {"name": "foo", "line": 10},
    ]
    ids = sym.disambiguated_ids(symbols_sorted)
    assert ids == ["foo", "bar", "foo~2"]


def test_36_hook_is_declared_symbol_name_gets_exact_match_with_right_line():
    unit = {"anchor": "src/app.py::render", "file": "src/app.py", "hook": "render"}
    resolved = sym.resolve_unit_symbol(unit, FILES_BY_UID)
    assert resolved["match"] == "exact"
    assert resolved["line"] == 2
    assert resolved["id"] == "src/app.py#render"


def test_37_prose_hook_with_exactly_one_resolvable_token_is_unique_token():
    unit = {"anchor": "src/app.py::x", "file": "src/app.py",
            "hook": "handles the BaseWidget structure"}
    resolved = sym.resolve_unit_symbol(unit, FILES_BY_UID)
    assert resolved["match"] == "unique_token"
    assert resolved["name"] == "BaseWidget"
    assert resolved["line"] == 1


def test_38_prose_hook_resolving_to_two_symbols_is_none_never_a_pick():
    unit = {"anchor": "src/app.py::y", "file": "src/app.py",
            "hook": "uses BaseWidget and render together"}
    resolved = sym.resolve_unit_symbol(unit, FILES_BY_UID)
    assert resolved["match"] == "none"


def test_39_find_line_uses_symbol_line_first_needle_ladder_only_on_none():
    lines = ["alpha", "bravo needle here", "charlie"]
    # symbol.line hint present (exact/unique_token) -> used directly, no search
    assert _find_line(lines, "needle", symbol_line=99) == 99
    # no hint (match: none) -> the needle-ladder search finds the line
    assert _find_line(lines, "needle") == 2
    assert _find_line(lines, "needle", symbol_line=None) == 2


def test_40_units_key_unchanged_before_and_after_symbol_resolution():
    units = [
        {"anchor": "src/app.py::render", "file": "src/app.py", "hook": "render"},
        {"anchor": "src/app.py::x", "file": "src/app.py", "hook": "something else"},
    ]
    key_before = _units_key(units)
    resolved = sym.resolve_unit_symbols(units, FILES_BY_UID)
    key_after = _units_key(units)
    assert key_before == key_after
    # the LLM plane is UNTOUCHED: the join never mutates the unit dicts
    assert "symbol" not in units[0]
    assert "symbol" not in units[1]
    assert resolved["src/app.py::render"]["match"] == "exact"


def test_41_renamed_file_carries_renamed_from_two_candidates_carry_nothing():
    baseline = [{"uid": "old/path.py", "sha1": "same1111aaaa", "bytes": 5,
                "lines": 1, "lang": "py", "family": None, "group": "old",
                "symbols": []}]
    current = [{"uid": "new/path.py", "sha1": "same1111aaaa", "bytes": 5,
               "lines": 1, "lang": "py", "family": None, "group": "new",
               "symbols": []}]
    renamed = sym.compute_renamed_from(baseline, current)
    assert renamed == {"new/path.py": "old/path.py"}

    # two OLD candidates share the sha -> ambiguous -> nothing carried
    baseline2 = [
        {"uid": "old1.py", "sha1": "dupsha11111a", "bytes": 5, "lines": 1,
         "lang": "py", "family": None, "group": ".", "symbols": []},
        {"uid": "old2.py", "sha1": "dupsha11111a", "bytes": 5, "lines": 1,
         "lang": "py", "family": None, "group": ".", "symbols": []},
    ]
    current2 = [{"uid": "new1.py", "sha1": "dupsha11111a", "bytes": 5,
                "lines": 1, "lang": "py", "family": None, "group": ".",
                "symbols": []}]
    renamed2 = sym.compute_renamed_from(baseline2, current2)
    assert renamed2 == {}


def test_42_units_without_symbol_equals_count_of_none_matches():
    units = [
        {"anchor": "src/app.py::render", "file": "src/app.py", "hook": "render"},
        {"anchor": "src/app.py::mystery", "file": "src/app.py", "hook": "mystery"},
        {"anchor": "src/app.py::mystery2", "file": "src/app.py", "hook": "mystery2"},
    ]
    resolved = sym.resolve_unit_symbols(units, FILES_BY_UID)
    expected = sum(1 for v in resolved.values() if v["match"] == "none")
    assert expected == 2
    assert sym.units_without_symbol_count(resolved) == expected
