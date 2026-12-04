"""Config-driven family/group classification. Ordered first-match-wins globs,
the last entry a catch-all, family:null + totals.unclassified for no-match,
reserved names refused, and a wrong-TYPED value refused at load with a
named message."""
import pytest

from ambitgraph.config import ScanConfig
from ambitgraph import symbols as sym

FAMILIES = [
    {"name": "sql", "label": "SQL & migrations", "match": ["sql/*.sql"]},
    {"name": "js", "label": "JS modules", "match": ["js/**"]},
    {"name": "page", "label": "Pages", "match": ["**"]},   # catch-all, last
]


def test_29_families_evaluate_in_order_first_match_wins():
    # "js/x.sql" matches BOTH "js/**" (2nd) and "**" (3rd, catch-all) --
    # but "sql/*.sql" (1st) does not match it, so the first REAL match wins
    assert sym.classify_family("js/x.sql", FAMILIES) == "js"
    assert sym.classify_family("sql/001.sql", FAMILIES) == "sql"
    assert sym.classify_family("random/thing.txt", FAMILIES) == "page"


def test_30_no_match_gets_family_null_and_increments_unclassified(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.py").write_text("def f():\n    pass\n", encoding="utf-8")
    cfg = ScanConfig()          # default families == [] -> nothing matches
    from ambitgraph.inventory import build_inventory
    inv = build_inventory(root, cfg)
    plane = sym.build_file_plane(root, inv["manifest"], cfg)
    row = plane["files"][0]
    assert row["family"] is None
    assert plane["totals"]["unclassified"] == 1


def test_31_collapse_depth_produces_segment_count_and_root_is_root_paren():
    groups_cfg = {"mode": "dirname", "collapse_depth": 2}
    assert sym.classify_group("a/b/c/d/file.py", groups_cfg) == "a/b"
    assert sym.classify_group("top.py", groups_cfg) == "(root)"


@pytest.mark.parametrize("bad_name", ["none", "unknown", "singletons",
                                      "None", "UNKNOWN"])
def test_32_reserved_family_name_refused_at_load(tmp_path, bad_name):
    p = tmp_path / "cfg.json"
    p.write_text(
        '{"families": [{"name": "%s", "label": "x", "match": ["**"]}]}'
        % bad_name, encoding="utf-8")
    with pytest.raises(ValueError):
        ScanConfig.load(p)


def test_33_wrong_typed_families_value_refused_at_load_with_named_message(tmp_path):
    p1 = tmp_path / "cfg1.json"
    p1.write_text('{"families": "not-a-list"}', encoding="utf-8")
    with pytest.raises(ValueError, match="families"):
        ScanConfig.load(p1)

    p2 = tmp_path / "cfg2.json"
    p2.write_text('{"families": {"oops": "a dict, not a list"}}',
                  encoding="utf-8")
    with pytest.raises(ValueError, match="families"):
        ScanConfig.load(p2)

    p3 = tmp_path / "cfg3.json"
    p3.write_text('{"groups": "not-an-object"}', encoding="utf-8")
    with pytest.raises(ValueError, match="groups"):
        ScanConfig.load(p3)
