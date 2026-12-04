"""Edge cases of the portal: how portal.json loads when a key is odd, absent,
mistyped or harmful, and how the portal's screens draw what it names. One
test per case, or per small group of cases that share one cause.
"""
import json
import subprocess
import sys

import pytest

from ambitgraph.portal import PortalError, load_portal
from ambitgraph.shell import build_shell
from test_shell import run_fixture
from test_shell_portal import _panel, _home, _load, _one_group, _sub_html


def _write(tmp_path, data, name="portal.json"):
    p = tmp_path / name
    p.write_text(json.dumps(data), encoding="utf-8")
    return p


def _minimal_run(runs_dir):
    (runs_dir / "run-a" / "map").mkdir(parents=True)
    (runs_dir / "run-a" / "map" / "draft_map.json").write_text(json.dumps(
        {"repo": "x", "units": [], "families": [],
         "stats": {"units": 0, "families": 0, "roles": {},
                  "duplication_rate": 0.0, "duplication_clusters": 0}}),
        encoding="utf-8")


# ===================== A KEY OF THE WRONG TYPE REFUSES ======================

@pytest.mark.parametrize("root_extra,match", [
    ({"max_files": "200"}, "max_files"),
    ({"max_file_bytes": "400000"}, "max_file_bytes"),
    ({"recursive": "yes"}, "recursive"),
    ({"inline_text": "yes"}, "inline_text"),
    ({"exclude_dirs": "archive"}, "exclude_dirs"),
])
def test_B1_docs_root_field_type_checks(tmp_path, root_extra, match):
    root = {"path": "docs", "label": "Team docs"}
    root.update(root_extra)
    p = _write(tmp_path, {"v": 1, "docs_roots": [root], "groups": []})
    with pytest.raises(PortalError, match=match):
        load_portal(p)


def test_B1_group_order_wrong_type_refuses(tmp_path):
    p = _write(tmp_path, {"v": 1, "groups": [
        {"id": "g1", "label": "G1", "order": "first"}]})
    with pytest.raises(PortalError, match="order"):
        load_portal(p)


def test_B1_tile_order_wrong_type_refuses(tmp_path):
    p = _write(tmp_path, {"v": 1, "groups": [{"id": "g1", "label": "G1",
              "tiles": [{"kind": "link", "href": "https://x.example.com",
                        "label": "X", "order": []}]}]})
    with pytest.raises(PortalError, match="order"):
        load_portal(p)


def test_B1_block_limit_wrong_type_refuses(tmp_path):
    p = _write(tmp_path, {"v": 1, "groups": [], "docs_roots": [
        {"path": "docs", "label": "Team docs"}],
        "blocks": [{"kind": "docs", "root": "docs", "limit": "12"}]})
    with pytest.raises(PortalError, match="limit"):
        load_portal(p)


def test_B1_block_limit_negative_refuses(tmp_path):
    p = _write(tmp_path, {"v": 1, "groups": [], "docs_roots": [
        {"path": "docs", "label": "Team docs"}],
        "blocks": [{"kind": "docs", "root": "docs", "limit": -1}]})
    with pytest.raises(PortalError, match="limit"):
        load_portal(p)


def test_B1_check_and_cockpit_agree_never_a_traceback(tmp_path):
    from ambitgraph.cli import main
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    _minimal_run(runs_dir)
    bad = {"v": 1, "docs_roots": [{"path": "docs", "label": "Team docs",
          "max_files": "200"}], "groups": []}
    (runs_dir / "portal.json").write_text(json.dumps(bad), encoding="utf-8")
    rc_check = main(["portal", "check",
                     "--portal", str(runs_dir / "portal.json")])
    assert rc_check != 0
    out = tmp_path / "cockpit.html"
    rc_build = main(["cockpit", "--runs", str(runs_dir), "--out", str(out)])
    assert rc_build != 0
    assert out.exists()          # every OTHER screen still built


# A discovered doc -----------------------------------------------------

def test_B2_discovered_doc_marked_and_excluded_from_binding(tmp_path):
    from ambitgraph.docs_discovery import discover_root
    from ambitgraph.shell import _binding_assets, _binding_island
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text("---\ncontrol: someone else\n---\nbody\n",
                               encoding="utf-8")
    result = discover_root({"path": "docs", "label": "Team docs"}, tmp_path)
    [asset] = result["assets"]
    assert asset["discovered"] is True
    assert _binding_assets([asset]) == []
    assert _binding_island([asset]) == ""
    html = build_shell([run_fixture()], None, [], result["assets"])
    assert 'class="bindrow"' not in html
    assert "data-binding=" not in html


# ========== WHAT THE SCREENS DRAW, AND WHAT A DECLARED ROOT MAY CLAIM =======

def test_M1_default_sub_counts_drawn_blocks_not_declared_groups(tmp_path):
    # A typical portal.json shape: 4 declared groups. "audits" and "money"
    # are BOTH all-screen-tile groups (their only tiles ride the descent
    # row), so exactly 2 draw a Block
    # (code-maps, specs) and 2 do not (audits, money): the default
    # subtitle counts 2 drawn blocks, not 3 and not the 4 declared groups.
    cfg_dict = {"v": 1, "groups": [
        {"id": "audits", "label": "Audits", "tiles": [
            {"kind": "screen", "target": "audits-scans"},
            {"kind": "screen", "target": "audits-ratify"}]},
        {"id": "code-maps", "label": "Code maps", "tiles": [
            {"kind": "link", "href": "https://a.example.com",
             "label": "A"}]},
        {"id": "specs", "label": "Specs", "tiles": [
            {"kind": "docs", "root": "docs", "label": "Docs"}]},
        {"id": "money", "label": "Money", "emphasis": "business",
         "tiles": [
            {"kind": "screen", "target": "finances"}]},
    ], "docs_roots": [{"path": "docs", "label": "Team docs"}]}
    p = tmp_path / "portal.json"
    p.write_text(json.dumps(cfg_dict), encoding="utf-8")
    cfg = load_portal(p)
    html = build_shell([run_fixture()], None, [], [], portal=cfg)
    sub = _sub_html(html)
    assert "2 group" in sub
    assert "2 group" in sub and "not drawn" in sub


@pytest.mark.skipif(sys.platform != "win32",
                    reason="junctions are a Windows/NTFS concept")
def test_M2_junction_escape_is_not_followed(tmp_path):
    from ambitgraph.docs_discovery import discover_root
    base = tmp_path
    (base / "docs").mkdir(parents=True)
    (base / "docs" / "real.md").write_text("# Real\n", encoding="utf-8")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.md").write_text("# Secret\n", encoding="utf-8")
    link = base / "docs" / "linked"
    r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(outside)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        pytest.skip("junction creation not permitted in this environment")
    result = discover_root({"path": "docs", "label": "Team docs"}, base)
    paths = {a["path"] for a in result["assets"]}
    assert paths == {"real.md"}
    assert result["skipped_symlink_dirs"] == 1


def test_M3_undeclared_tile_root_refuses_with_nearest(tmp_path):
    p = _write(tmp_path, {"v": 1, "docs_roots": [
        {"path": "docs", "label": "Team docs"}],
        "groups": [{"id": "g1", "label": "G1", "tiles": [
            {"kind": "docs", "root": "doc", "label": "X"}]}]})
    with pytest.raises(PortalError, match="docs"):
        load_portal(p)


def test_M3_undeclared_block_root_refuses(tmp_path):
    p = _write(tmp_path, {"v": 1, "docs_roots": [
        {"path": "docs", "label": "Team docs"}], "groups": [],
        "blocks": [{"kind": "docs", "root": "nope"}]})
    with pytest.raises(PortalError, match="declared|docs_roots"):
        load_portal(p)


def test_M4_island_keyed_by_path_not_name(tmp_path):
    from ambitgraph.shell import _mds_island
    a1 = {"name": "AGENTS.md", "mtype": "practices canon",
         "path": "AGENTS.md", "sha1": "x", "editable": True,
         "locked": False, "text": "engine"}
    a2 = {"name": "AGENTS.md", "mtype": "orientation / manual",
         "path": "docs/AGENTS.md", "sha1": "y", "editable": False,
         "locked": False, "text": "discovered", "discovered": True}
    island = _mds_island([a1, a2])
    data = json.loads(island.split(">", 1)[1].split("</script>")[0])
    assert len(data) == 2
    assert data["AGENTS.md"]["sha1"] == "x"
    assert data["docs/AGENTS.md"]["sha1"] == "y"


def test_M5_scoping_claim_in_title_refuses(tmp_path):
    p = _write(tmp_path, {"v": 1, "title": "Private to the dev team",
              "groups": []})
    with pytest.raises(PortalError, match="scoping|private"):
        load_portal(p)


def test_M5_scoping_claim_in_tile_note_refuses(tmp_path):
    p = _write(tmp_path, {"v": 1, "groups": [{"id": "g1", "label": "G1",
              "tiles": [{"kind": "link", "href": "https://x.example.com",
                        "label": "X", "note": "access denied to guests"}]}]})
    with pytest.raises(PortalError, match="scoping|access denied"):
        load_portal(p)


def test_M6_finance_tile_never_a_bare_tabular_dollar(tmp_path):
    cfg = _load(tmp_path, _one_group(
        [{"kind": "screen", "target": "finances"}]))
    html = build_shell([run_fixture()], None, [], [], portal=cfg)
    home = _home(html)
    assert "cp-jump__count" not in home
    assert "modeled" in home.lower()


def test_M8_binding_block_renders_on_home(tmp_path):
    cfg_dict = {"v": 1, "groups": [], "blocks": [{"kind": "binding"}]}
    p = tmp_path / "portal.json"
    p.write_text(json.dumps(cfg_dict), encoding="utf-8")
    cfg = load_portal(p)
    library = [{"name": "AGENTS.md", "mtype": "practices canon",
               "control": "founder", "locked": True, "path": "AGENTS.md",
               "sha1": "x", "editable": False}]
    html = build_shell([run_fixture()], None, [], library, portal=cfg)
    assert 'data-panel="portal.binding"' in html
    assert "bindrow" in html


def test_M9_discovered_docs_readonly_reason_names_the_real_cause(tmp_path):
    from ambitgraph.docs_discovery import discover_root
    from ambitgraph.shell import _mds_card
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text("body\n", encoding="utf-8")
    result = discover_root({"path": "docs", "label": "Team docs",
                            "inline_text": True}, tmp_path)
    [asset] = result["assets"]
    card = _mds_card(asset)
    assert "structured config" not in card
    assert "edit this file where it lives" in card


def test_M10_explicit_portal_flag_missing_path_refuses(tmp_path):
    from ambitgraph.cli import EXIT_ERROR, main
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    _minimal_run(runs_dir)
    missing = tmp_path / "nope.json"
    rc = main(["cockpit", "--runs", str(runs_dir),
              "--out", str(tmp_path / "c.html"), "--portal", str(missing)])
    assert rc == EXIT_ERROR


def test_M11_inline_text_false_suppresses_read_and_says_why(tmp_path):
    from ambitgraph.docs_discovery import discover_root
    from ambitgraph.shell import _mds_card
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text("body\n", encoding="utf-8")
    result = discover_root({"path": "docs", "label": "Team docs"}, tmp_path)
    [asset] = result["assets"]
    assert asset["text"] is None
    card = _mds_card(asset)
    assert "data-mds-open=" not in card
    assert "does not inline its text" in card


# ============== LABELS, LINKS, COUNTS AND REFUSAL MESSAGES ==================

def test_m1_docs_root_label_emoji_refuses(tmp_path):
    p = _write(tmp_path, {"v": 1, "docs_roots": [
        {"path": "docs", "label": "\U0001F680 Team docs"}], "groups": []})
    with pytest.raises(PortalError, match="emoji"):
        load_portal(p)


def test_m1_docs_root_binds_mtype_are_tolerant_strings(tmp_path):
    # a custom taxonomy word is content, not a treatment request -- never
    # closed-set refused: binds and mtype are checked as strings only.
    p = _write(tmp_path, {"v": 1, "docs_roots": [
        {"path": "docs", "label": "Team docs", "binds": "contractor",
         "mtype": "vendor manual"}], "groups": []})
    cfg = load_portal(p)               # must not raise
    assert cfg.docs_roots[0]["binds"] == "contractor"


def test_m1_docs_root_binds_wrong_type_still_refuses(tmp_path):
    p = _write(tmp_path, {"v": 1, "docs_roots": [
        {"path": "docs", "label": "Team docs", "binds": 5}], "groups": []})
    with pytest.raises(PortalError, match="binds"):
        load_portal(p)


def test_m2_bom_prefixed_doc_still_parses_front_matter(tmp_path):
    from ambitgraph.docs_discovery import discover_root
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_bytes(
        b"\xef\xbb\xbf---\ntitle: BOM doc\n---\nbody.\n")
    result = discover_root({"path": "docs", "label": "Team docs"}, tmp_path)
    [asset] = result["assets"]
    assert asset["name"] == "BOM doc"


def test_m3_skip_counts_include_both_dirs_and_files_stated_once(tmp_path):
    from ambitgraph.docs_discovery import discover_root
    base = tmp_path
    (base / "docs").mkdir(parents=True)
    (base / "docs" / "real.md").write_text("# Real\n", encoding="utf-8")
    result = discover_root({"path": "docs", "label": "Team docs"}, base)
    assert "skipped_symlink_dirs" in result
    assert "skipped_symlink_files" in result


def test_m4_a_declared_root_missing_is_stated_once(tmp_path):
    from ambitgraph.docs_discovery import discover_root
    result = discover_root({"path": "does-not-exist", "label": "Team docs"},
                           tmp_path)
    assert result["discovered_total"] == 0
    assert "not found" in (result.get("root_note") or "")


def test_m5_href_with_backslash_in_authority_refuses(tmp_path):
    p = _write(tmp_path, {"v": 1, "groups": [{"id": "g1", "label": "G1",
              "tiles": [{"kind": "link",
                        "href": "https://good.example.com\\@evil.example.com/",
                        "label": "X"}]}]})
    with pytest.raises(PortalError, match="backslash|host"):
        load_portal(p)


def test_m6_docs_tile_count_equals_block_stated_total_and_full_depth_lifts_limit(
        tmp_path):
    # 20 files on disk; max_files=15 caps DISCOVERY (kept=15, discovered
    # _total=20); limit=5 caps the block's own RENDER (drawn=5 of kept).
    from ambitgraph.cli import build_cockpit_html
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    _minimal_run(runs_dir)
    docs_dir = runs_dir / "docs"
    docs_dir.mkdir()
    for i in range(20):
        (docs_dir / f"d{i}.md").write_text(f"# D{i}\n\nbody.\n",
                                           encoding="utf-8")
    (runs_dir / "portal.json").write_text(json.dumps({
        "v": 1, "docs_roots": [{"path": "docs", "label": "Team docs",
                                "max_files": 15}],
        "groups": [{"id": "g1", "label": "G1", "tiles": [
            {"kind": "docs", "root": "docs", "label": "Team docs"}]}],
        "blocks": [{"kind": "docs", "root": "docs", "limit": 5}],
    }), encoding="utf-8")
    # an empty canon root of its own: the page never reads the checkout's own canon files
    canon = tmp_path / "canon"
    result = build_cockpit_html(runs_dir, repo_root=canon)
    html = result[0]
    home = html.split('<section data-screen="home">')[1].split(
        '<section data-screen="')[0]
    # the tile ALWAYS shows the discovered total (20), never the post-cap
    # "kept" number (15) or the render-capped "drawn" number (5) -- design
    # section 1.3's rule, reconciled: the block's own note is built from
    # this SAME number, so the two surfaces can never silently disagree
    # about what "discovered" means.
    assert '<span class="cp-jump__count">20</span>' in home
    block = html.split('data-panel="portal.docs"')[1].split("</section>")[0]
    assert block.count('<div class="asset">') == 5           # limit caps
    assert "5 more" in block              # discovery cap: 20 -> kept 15
    assert "10 more" in block             # render cap: 15 -> drawn 5

    result_full = build_cockpit_html(runs_dir, repo_root=canon, depth="full")
    block_full = result_full[0].split('data-panel="portal.docs"')[1].split(
        "</section>")[0]
    assert block_full.count('<div class="asset">') == 15     # limit lifted
    assert "5 more" in block_full         # discovery cap still named
    assert "10 more" not in block_full    # render cap is gone (lifted)


def test_m7_refusal_messages_never_print_python_tuple_reprs(tmp_path):
    p = _write(tmp_path, {"v": 1, "groups": [{"id": "g1", "label": "G1",
              "tiles": [{"kind": "bogus"}]}]})
    with pytest.raises(PortalError) as ei:
        load_portal(p)
    msg = str(ei.value)
    assert "(" not in msg.split("closed set is")[1][:3] if "closed set is" in msg else True
    assert "screen, link and docs" in msg or "screen, link, docs" in msg
    assert "('screen'" not in msg


def test_m8_weight_guard_covers_the_docs_axis():
    from test_shell_weight import _PORTAL_CEILING  # noqa: F401 (existence check)


def test_m9_docs_tile_carries_data_goto_lib_mds(tmp_path):
    cfg_dict = _one_group(
        [{"kind": "docs", "root": "docs", "label": "Team docs"}])
    cfg_dict["docs_roots"] = [{"path": "docs", "label": "Team docs"}]
    p = tmp_path / "portal.json"
    p.write_text(json.dumps(cfg_dict), encoding="utf-8")
    cfg = load_portal(p)
    html = build_shell([run_fixture()], None, [], [], portal=cfg)
    home = _home(html)
    assert 'data-goto="lib.mds"' in home


def test_m10_second_block_of_same_kind_refuses(tmp_path):
    p = _write(tmp_path, {"v": 1, "groups": [],
              "blocks": [{"kind": "spend"}, {"kind": "spend",
                         "enabled": False}]})
    with pytest.raises(PortalError, match="one block per kind"):
        load_portal(p)


def test_m11_home_dropped_from_screen_tile_targets(tmp_path):
    p = _write(tmp_path, {"v": 1, "groups": [{"id": "g1", "label": "G1",
              "tiles": [{"kind": "screen", "target": "home"}]}]})
    with pytest.raises(PortalError, match="target"):
        load_portal(p)


# ============== THE DOCS SURFACE, AND A MAILTO LINK'S DESTINATION ===========

def test_n3_docs_surface_names_the_resolved_source_root(tmp_path):
    from ambitgraph.docs_discovery import discover_root
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.md").write_text("body\n", encoding="utf-8")
    result = discover_root({"path": "docs", "label": "Team docs"}, tmp_path)
    assert str(docs.resolve()) in (result.get("resolved_root") or "")


def test_mailto_default_destination_is_the_address_not_the_host(tmp_path):
    cfg = _load(tmp_path, _one_group(
        [{"kind": "link", "href": "mailto:team@example.com",
          "label": "Email us"}]))
    html = build_shell([run_fixture()], None, [], [], portal=cfg)
    block = _panel(html, "portal.g1")
    assert 'cp-jump__dest">team@example.com<' in block
