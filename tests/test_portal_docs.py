"""The markdown fabric.

Deterministic, no-LLM discovery over a portal's declared `docs_roots`,
landing as the EXACT `_library_assets` dict shape so discovered docs flow
into `lib.assets`/`lib.mds` and both MDs pivot axes with zero new
rendering code. The first test is a regression pin on `ScanConfig` alone:
markdown extensions stay out of its default scan set.
"""
import json

import pytest

from ambitgraph.config import ScanConfig


# --- markdown stays out of ScanConfig's default scan set ------------------

def test_scanconfig_include_ext_is_unchanged_by_this_slice():
    assert ".md" not in ScanConfig().include_ext
    assert ".markdown" not in ScanConfig().include_ext


def _md(path, text="# Title\n\nSome body text.\n"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


# --- the core ----------------------------------------------------------

def test_declared_root_discovers_md_files_recursively(tmp_path):
    from ambitgraph.docs_discovery import discover_root
    base = tmp_path
    _md(base / "docs" / "a.md")
    _md(base / "docs" / "sub" / "b.md")
    result = discover_root({"path": "docs", "label": "Team docs"}, base)
    names = {a["path"] for a in result["assets"]}
    assert names == {"a.md", "sub/b.md"}
    assert result["discovered_total"] == 2


# --- the vendored-README defence --------------------------------------

def test_discovery_skips_the_scanconfig_exclude_dirs(tmp_path):
    from ambitgraph.docs_discovery import discover_root
    base = tmp_path
    _md(base / "docs" / "node_modules" / "vendored.md")
    _md(base / "docs" / "real.md")
    result = discover_root({"path": "docs", "label": "Team docs"}, base)
    paths = {a["path"] for a in result["assets"]}
    assert paths == {"real.md"}


def test_per_root_exclude_dirs_extend_and_never_shrink_the_default(tmp_path):
    from ambitgraph.docs_discovery import discover_root
    base = tmp_path
    _md(base / "docs" / "archive" / "old.md")
    _md(base / "docs" / "node_modules" / "vendored.md")   # still excluded
    _md(base / "docs" / "keep.md")
    result = discover_root({"path": "docs", "label": "Team docs",
                            "exclude_dirs": ["archive"]}, base)
    paths = {a["path"] for a in result["assets"]}
    assert paths == {"keep.md"}


# --- symlinked directories ----------------------------------------------

def test_symlinked_directories_are_not_followed(tmp_path):
    from ambitgraph.docs_discovery import discover_root
    base = tmp_path
    _md(base / "docs" / "real.md")
    outside = tmp_path / "outside"
    _md(outside / "secret.md")
    try:
        (base / "docs" / "linked").symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation not permitted in this environment")
    result = discover_root({"path": "docs", "label": "Team docs"}, base)
    paths = {a["path"] for a in result["assets"]}
    assert paths == {"real.md"}
    assert result["skipped_symlink_dirs"] == 1


# --- stable order -------------------------------------------------------

def test_discovery_order_is_stable_across_rebuilds(tmp_path):
    from ambitgraph.docs_discovery import discover_root
    base = tmp_path
    for name in ("z.md", "a.md", "m.md"):
        _md(base / "docs" / name)
    cfg = {"path": "docs", "label": "Team docs"}
    r1 = discover_root(cfg, base)
    r2 = discover_root(cfg, base)
    order1 = [a["path"] for a in r1["assets"]]
    order2 = [a["path"] for a in r2["assets"]]
    assert order1 == order2 == sorted(order1)


# --- the front-matter contract ------------------------------------------

def test_front_matter_title_owner_binds_mtype_control_parse(tmp_path):
    from ambitgraph.docs_discovery import discover_root
    base = tmp_path
    _md(base / "docs" / "spec.md", (
        "---\n"
        "title: Deploy runbook\n"
        "owner: Platform team\n"
        "binds: organizational\n"
        "mtype: policy / budget\n"
        "control: manager\n"
        "---\n"
        "# ignored heading\n\nbody text here.\n"))
    result = discover_root({"path": "docs", "label": "Team docs"}, base)
    [a] = result["assets"]
    assert a["name"] == "Deploy runbook"
    assert a["owner"] == "Platform team"
    assert a["binds"] == "organizational"
    assert a["mtype"] == "policy / budget"
    assert a["control"] == "manager"


def test_a_doc_without_front_matter_is_discovered_not_dropped(tmp_path):
    from ambitgraph.docs_discovery import discover_root
    base = tmp_path
    _md(base / "docs" / "plain.md", "# Plain doc\n\nno front matter here.\n")
    result = discover_root({"path": "docs", "label": "Team docs"}, base)
    [a] = result["assets"]
    assert a["name"] == "Plain doc"
    assert a["binds"] == "team"                     # the honest default
    assert a["mtype"] == "orientation / manual"


def test_unknown_front_matter_keys_are_ignored_not_fatal(tmp_path):
    from ambitgraph.docs_discovery import discover_root
    base = tmp_path
    _md(base / "docs" / "site.md", (
        "---\n"
        "title: Site doc\n"
        "layout: post\n"
        "permalink: /site/\n"
        "---\n"
        "body.\n"))
    result = discover_root({"path": "docs", "label": "Team docs"}, base)
    [a] = result["assets"]
    assert a["name"] == "Site doc"


def test_an_unknown_binds_value_renders_verbatim_under_its_own_caption(tmp_path):
    from ambitgraph.docs_discovery import discover_root
    from ambitgraph.shell import build_shell
    base = tmp_path
    _md(base / "docs" / "weird.md", (
        "---\ntitle: Weird doc\nbinds: contractor\n---\nbody.\n"))
    result = discover_root({"path": "docs", "label": "Team docs"}, base)
    html = build_shell([], None, [], result["assets"])
    idx = html.index('class="mds-group__hd">contractor')
    assert "Weird doc" in html[idx:idx + 600]


def test_front_matter_is_not_yaml_and_a_yaml_anchor_is_inert(tmp_path):
    from ambitgraph.docs_discovery import discover_root
    base = tmp_path
    _md(base / "docs" / "anchor.md", (
        "---\ntitle: &myanchor Anchored title\n---\nbody.\n"))
    result = discover_root({"path": "docs", "label": "Team docs"}, base)
    [a] = result["assets"]
    assert a["name"] == "&myanchor Anchored title"   # never resolved


# --- caps ----------------------------------------------------------------

def test_a_doc_over_max_file_bytes_keeps_its_card_and_loses_its_text(tmp_path):
    from ambitgraph.docs_discovery import discover_root
    base = tmp_path
    _md(base / "docs" / "big.md", "x" * 100)
    result = discover_root({"path": "docs", "label": "Team docs",
                            "max_file_bytes": 10}, base)
    [a] = result["assets"]
    assert a["text"] is None
    assert a["sha1"]
    assert a["path"] == "big.md"


def test_max_files_cap_states_its_exact_count_in_the_one_wording(tmp_path):
    from ambitgraph.docs_discovery import discover_root, cut_note
    base = tmp_path
    for i in range(5):
        _md(base / "docs" / f"d{i}.md")
    result = discover_root({"path": "docs", "label": "Team docs",
                            "max_files": 2}, base)
    assert result["kept"] == 2 and result["discovered_total"] == 5
    note = cut_note(result["discovered_total"], result["kept"])
    assert "3 more doc" in note


def test_a_cap_that_did_not_fire_prints_nothing(tmp_path):
    from ambitgraph.docs_discovery import discover_root, cut_note
    base = tmp_path
    _md(base / "docs" / "one.md")
    result = discover_root({"path": "docs", "label": "Team docs",
                            "max_files": 10}, base)
    assert cut_note(result["discovered_total"], result["kept"]) == ""


# --- the Library asset shape ---------------------------------------------

# the frozen _library_assets dict plus exactly one key,
# "discovered" -- the marker shell.py._binding_assets uses to exclude every
# discovered doc from "Changes that bind you" and the binding island.
_LIBRARY_ASSET_KEYS = {"name", "kind", "owner", "may_edit", "detail",
                       "binds", "control", "mtype", "locked", "path",
                       "text", "sha1", "editable", "discovered"}


def test_discovered_docs_land_in_the_library_asset_shape(tmp_path):
    from ambitgraph.docs_discovery import discover_root
    base = tmp_path
    _md(base / "docs" / "a.md")
    result = discover_root({"path": "docs", "label": "Team docs"}, base)
    [a] = result["assets"]
    assert set(a.keys()) == _LIBRARY_ASSET_KEYS


def test_discovered_docs_appear_in_both_mds_pivot_axes(tmp_path):
    from ambitgraph.docs_discovery import discover_root
    from ambitgraph.shell import build_shell
    base = tmp_path
    _md(base / "docs" / "a.md", "---\ntitle: Pivot doc\n---\nbody.\n")
    result = discover_root({"path": "docs", "label": "Team docs"}, base)
    html = build_shell([], None, [], result["assets"])
    person = html.split('data-mds-view="person"')[1].split(
        'data-mds-view="type"')[0]
    typev = html.split('data-mds-view="type"')[1]
    assert "Pivot doc" in person
    assert "Pivot doc" in typev


def test_discovered_docs_are_not_editable_in_v1_and_say_why(tmp_path):
    from ambitgraph.docs_discovery import discover_root
    base = tmp_path
    _md(base / "docs" / "a.md")
    result = discover_root({"path": "docs", "label": "Team docs"}, base)
    [a] = result["assets"]
    assert a["editable"] is False
    assert "read-only" in a["may_edit"]


# --- the island opt-in and its escaping ----------------------------------

def test_doc_text_rides_the_island_only_when_inline_text_is_true(tmp_path):
    from ambitgraph.docs_discovery import discover_root
    from ambitgraph.shell import _mds_island
    base = tmp_path
    _md(base / "docs" / "a.md", "# A\n\nbody text.\n")
    off = discover_root({"path": "docs", "label": "Team docs"}, base)
    island_off = _mds_island(off["assets"])
    assert '"text": null' in island_off or '"text":null' in island_off

    on = discover_root({"path": "docs", "label": "Team docs",
                        "inline_text": True}, base)
    island_on = _mds_island(on["assets"])
    assert "body text." in island_on


def test_island_escaping_holds_for_hostile_doc_content(tmp_path):
    from ambitgraph.docs_discovery import discover_root
    from ambitgraph.shell import _mds_island
    base = tmp_path
    _md(base / "docs" / "hostile.md",
        "# Hostile\n\n</script><script>alert(1)</script>\n")
    result = discover_root({"path": "docs", "label": "Team docs",
                            "inline_text": True}, base)
    island = _mds_island(result["assets"])
    assert "</script><script>" not in island
    assert "\\u003c/script" in island


# --- markdown is never rendered as HTML ----------------------------------

def test_markdown_is_never_rendered_as_html():
    from ambitgraph.shell import _SHELL_JS
    # the reader law already pinned for the engine's own MDs: the body
    # element is populated via textContent, never innerHTML —
    # discovered docs ride the exact same reader with no new code, so
    # pinning the law once here covers them too.
    assert ".textContent =" in _SHELL_JS or ".textContent=" in _SHELL_JS
    assert "mdsBody.innerHTML" not in _SHELL_JS


# --- the docs tile's live count -------------------------------------------

def test_docs_tile_count_matches_the_discovered_total_and_names_the_cut(
        tmp_path):
    from ambitgraph.cli import build_cockpit_html

    # a bare runs dir with one minimal completed run, a docs root of 5
    # files, capped to 2 by the config.
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    for i in range(5):
        _md(runs_dir / "docs" / f"d{i}.md")
    portal_cfg = {
        "v": 1,
        "docs_roots": [{"path": "docs", "label": "Team docs",
                       "max_files": 2}],
        "groups": [{"id": "g1", "label": "G1", "tiles": [
            {"kind": "docs", "root": "docs", "label": "Team docs"}]}],
    }
    (runs_dir / "portal.json").write_text(json.dumps(portal_cfg),
                                          encoding="utf-8")
    (runs_dir / "run-a" / "map").mkdir(parents=True)
    (runs_dir / "run-a" / "map" / "draft_map.json").write_text(
        json.dumps({"repo": "x", "units": [], "families": [],
                   "stats": {"units": 0, "families": 0, "roles": {},
                            "duplication_rate": 0.0,
                            "duplication_clusters": 0}}), encoding="utf-8")

    # an empty canon root of its own: the page never reads the checkout's agent-instructions file or README.md
    result = build_cockpit_html(runs_dir, repo_root=tmp_path / "canon")
    html, runs, events = result
    assert not result.portal_error
    home = html.split('<section data-screen="home">')[1].split(
        '<section data-screen="')[0]
    assert '<span class="cp-jump__count">5</span>' in home
    assert "3 more doc" in html            # the Library block's own cut note
