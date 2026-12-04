"""Tiles and the countless variant of the portal.

A screen tile descends to a Cockpit screen and carries a LIVE count read
from the exact source that tile kind names. A link tile is
the team's own external link and carries NO count, ever -- in its place a
`.cp-jump__dest` destination span, defaulting to the href's host. Both
kinds share the same nav-tile object `_audits_jumps` already established;
portal-declared tiles extend it rather than reinventing it.

None of these tests build a Home screen -- they only
need `build_shell(..., portal=cfg)` to render SOMETHING containing the
descent row and the group blocks, which is exactly the minimal surface
these tests pin. Every config here is loaded through the real
`ambitgraph.portal.load_portal`, never a hand-built PortalConfig, so a
portal.py validation regression would show up here too.
"""
import json
import re

import pytest

from ambitgraph.portal import PortalError, load_portal
from ambitgraph.shell import GLYPHS, build_shell, open_queue_count

from test_shell import run_fixture


def _load(tmp_path, cfg_dict, name="portal.json"):
    p = tmp_path / name
    p.write_text(json.dumps(cfg_dict), encoding="utf-8")
    return load_portal(p)


def _one_group(tiles, group_kw=None):
    g = {"id": "g1", "label": "G1", "tiles": tiles}
    g.update(group_kw or {})
    return {"v": 1, "groups": [g]}


def _home(html: str) -> str:
    marker = '<section data-screen="home">'
    start = html.index(marker)
    rest = html[start + len(marker):]
    nxt = rest.find('<section data-screen="')
    return rest if nxt == -1 else rest[:nxt]


def _panel(html: str, key: str) -> str:
    return html.split(f'data-panel="{key}"')[1].split("</section>")[0]


# --- tests 18-19: screen tiles carry live counts ---------------------------

def test_screen_tile_carries_the_targets_live_count(tmp_path):
    cfg = _load(tmp_path, _one_group(
        [{"kind": "screen", "target": "library"}]))
    html = build_shell([run_fixture()], None, [], [{"name": "a"},
                       {"name": "b"}], portal=cfg)
    home = _home(html)
    assert '<span class="cp-jump__count">2</span>' in home


def test_ratify_tile_count_equals_open_queue_count(tmp_path):
    r = run_fixture("run-a")
    cfg = _load(tmp_path, _one_group(
        [{"kind": "screen", "target": "audits-ratify"}]))
    html = build_shell([r], None, [], [], portal=cfg)
    home = _home(html)
    expected = open_queue_count(r)
    assert f'<span class="cp-jump__count">{expected}</span>' in home


# --- tests 20-24: the link tile, the countless idiom -----------------------

def _link_cfg(tmp_path, href="https://wiki.example.com/eng", label="Wiki",
             note=None):
    tile = {"kind": "link", "href": href, "label": label}
    if note is not None:
        tile["note"] = note
    return _load(tmp_path, _one_group([tile]))


def test_link_tile_emits_no_count_element_at_all(tmp_path):
    cfg = _link_cfg(tmp_path)
    html = build_shell([run_fixture()], None, [], [], portal=cfg)
    block = _panel(html, "portal.g1")
    assert "cp-jump__count" not in block


def test_link_tile_never_renders_a_zero_anywhere(tmp_path):
    cfg = _link_cfg(tmp_path)
    html = build_shell([run_fixture()], None, [], [], portal=cfg)
    block = _panel(html, "portal.g1")
    assert re.search(r">\s*0\s*<", block) is None


def test_link_tile_shows_its_destination_instead_of_a_count(tmp_path):
    cfg = _link_cfg(tmp_path, href="https://wiki.example.com/eng",
                    label="Wiki")
    html = build_shell([run_fixture()], None, [], [], portal=cfg)
    block = _panel(html, "portal.g1")
    assert 'cp-jump__dest">wiki.example.com<' in block

    cfg2 = _link_cfg(tmp_path, href="https://handbook.example.com/eng",
                     label="Wiki", note="opens the handbook")
    html2 = build_shell([run_fixture()], None, [], [], portal=cfg2)
    block2 = _panel(html2, "portal.g1")
    assert 'cp-jump__dest">opens the handbook<' in block2


def test_link_tile_carries_rel_noopener_noreferrer(tmp_path):
    cfg = _link_cfg(tmp_path)
    html = build_shell([run_fixture()], None, [], [], portal=cfg)
    block = _panel(html, "portal.g1")
    assert 'rel="noopener noreferrer"' in block
    assert 'target="_blank"' in block


def test_link_label_and_note_are_escaped(tmp_path):
    cfg = _link_cfg(tmp_path, label="<b>Wiki</b>", note="<i>note</i>")
    html = build_shell([run_fixture()], None, [], [], portal=cfg)
    block = _panel(html, "portal.g1")
    assert "<b>Wiki</b>" not in block
    assert "<i>note</i>" not in block
    assert "&lt;b&gt;Wiki&lt;/b&gt;" in block
    assert "&lt;i&gt;note&lt;/i&gt;" in block


# --- test 25: placeholder screen tiles are countless -----------------------

def test_placeholder_screen_tiles_are_countless(tmp_path):
    cfg = _load(tmp_path, _one_group(
        [{"kind": "screen", "target": "permissions"}]))
    html = build_shell([run_fixture()], None, [], [], portal=cfg)
    home = _home(html)
    assert "cp-jump__count" not in home
    assert "designed — backend era" in home


# --- test 26: screen tile glyph defaults to the target's rail glyph --------

def test_screen_tile_glyph_defaults_to_its_targets_rail_glyph(tmp_path):
    cfg = _load(tmp_path, _one_group(
        [{"kind": "screen", "target": "finances"}]))
    html = build_shell([run_fixture()], None, [], [], portal=cfg)
    home = _home(html)
    assert 'href="#ic-wallet"' in home


# --- test 27: every portal glyph resolves in the sprite --------------------

def test_every_portal_glyph_resolves_to_a_defined_sprite_symbol(tmp_path):
    # ic-signal/ic-eye are not used by any always-on chrome (rail, fabs,
    # audits tiles) in a portal-less build, so their presence INSIDE this
    # group's own block/tile markup is meaningful, not a coincidence of
    # some unrelated icon sharing the same token.
    cfg = _load(tmp_path, _one_group(
        [{"kind": "link", "href": "https://x.example.com", "label": "X",
          "glyph": "ic-eye"}],
        group_kw={"glyph": "ic-signal"}))
    html = build_shell([run_fixture()], None, [], [], portal=cfg)
    for tok in ("ic-signal", "ic-eye"):
        assert f'id="{tok}"' in html          # the sprite still defines it
    block = _panel(html, "portal.g1")
    assert 'href="#ic-signal"' in block       # the group's own glyph
    assert 'href="#ic-eye"' in block          # the tile's own glyph


# --- test 28: the two new sprite tokens, sprite hygiene --------------------

def test_ic_home_and_ic_link_are_defined_exactly_once():
    html = build_shell([run_fixture()], None, [], [])
    for tok in ("ic-home", "ic-link"):
        assert tok in GLYPHS
        assert html.count(f'id="{tok}"') == 1, tok


# --- test 29: the descent row's cap -----------------------------------------

def test_descent_row_caps_at_six_screen_tiles(tmp_path):
    targets = ["overview", "audits-scans", "audits-ratify", "finances",
              "library", "tasks", "permissions"]           # seven
    tiles = [{"kind": "screen", "target": t} for t in targets]
    p = tmp_path / "portal.json"
    p.write_text(json.dumps(_one_group(tiles)), encoding="utf-8")
    with pytest.raises(PortalError, match="6"):
        load_portal(p)


# ===========================================================================
# Beyond the design's numbered 37 tests: default behavior for the spend
# block and the docs tile, plus a test for refusing a block of
# unknown kind in the config.
# ===========================================================================

def test_home_spend_block_renders_by_default(tmp_path):
    cfg = _load(tmp_path, _one_group([]))
    html = build_shell([run_fixture()], {"monthly_budget_usd": 50,
                       "developer": "dev-a"}, [], [], portal=cfg)
    assert 'data-panel="portal.spend"' in html


def test_home_spend_block_can_be_disabled_via_blocks_entry(tmp_path):
    cfg_dict = _one_group([])
    cfg_dict["blocks"] = [{"kind": "spend", "enabled": False}]
    cfg = _load(tmp_path, cfg_dict)
    html = build_shell([run_fixture()], None, [], [], portal=cfg)
    assert 'data-panel="portal.spend"' not in html


def test_docs_tile_kind_parses_and_renders_with_a_live_count(tmp_path):
    # a docs tile carries the SAME live-count object every other counted
    # tile does; its root must be DECLARED in docs_roots (or the config
    # refuses at load), and a declared root with nothing on disk honestly
    # discovers zero.
    cfg_dict = _one_group(
        [{"kind": "docs", "root": "docs", "label": "Team docs"}])
    cfg_dict["docs_roots"] = [{"path": "docs", "label": "Team docs"}]
    p = tmp_path / "portal.json"
    p.write_text(json.dumps(cfg_dict), encoding="utf-8")
    cfg = load_portal(p)
    html = build_shell([run_fixture()], None, [], [], portal=cfg)
    block = _panel(html, "portal.g1")
    assert '<span class="cp-jump__count">0</span>' in block
    assert "cp-jump--countless" not in block


def test_unknown_block_kind_refuses(tmp_path):
    cfg_dict = _one_group([])
    cfg_dict["blocks"] = [{"kind": "bogus"}]
    p = tmp_path / "portal.json"
    p.write_text(json.dumps(cfg_dict), encoding="utf-8")
    with pytest.raises(PortalError, match="kind"):
        load_portal(p)


def _sub_html(html: str) -> str:
    home = _home(html)
    return home.split('<p class="cp-hero__sub">')[1].split("</p>")[0]


# --- tests 67-68: business emphasis -----------------------------------------

def test_business_emphasis_sorts_first_and_is_marked(tmp_path):
    cfg_dict = {"v": 1, "groups": [
        {"id": "low", "label": "Low", "order": 1, "tiles": [
            {"kind": "link", "href": "https://a.example.com", "label": "A"}]},
        {"id": "biz", "label": "Biz", "order": 99, "emphasis": "business",
         "tiles": [{"kind": "link", "href": "https://b.example.com",
                   "label": "B"}]},
    ]}
    p = tmp_path / "portal.json"
    p.write_text(json.dumps(cfg_dict), encoding="utf-8")
    cfg = load_portal(p)
    html = build_shell([run_fixture()], None, [], [], portal=cfg)
    assert html.index('data-panel="portal.biz"') < html.index(
        'data-panel="portal.low"')
    biz_block = _panel(html, "portal.biz")
    header = biz_block.split('cp-panel__bd')[0]
    assert 'href="#ic-wallet"' in header      # marked, no explicit glyph


def test_emphasis_never_relaxes_a_method_label(tmp_path):
    cfg_dict = {"v": 1, "groups": [{"id": "g1", "label": "G1", "tiles": []}],
               "blocks": [{"kind": "spend", "emphasis": "business"}]}
    p = tmp_path / "portal.json"
    p.write_text(json.dumps(cfg_dict), encoding="utf-8")
    cfg = load_portal(p)
    html = build_shell([run_fixture()], {"monthly_budget_usd": 50,
                       "developer": "dev-a"}, [], [], portal=cfg)
    block = _panel(html, "portal.spend")
    assert "MEASURED" in block and "MODELED" in block and "ASSUMED" in block


# --- the document never claims scoping -------------------------------------

def test_the_document_never_claims_scoping(tmp_path):
    cfg = _load(tmp_path, _one_group(
        [{"kind": "link", "href": "https://x.example.com", "label": "X"}]))
    html = build_shell([run_fixture()], None, [], [], portal=cfg)
    lowered = html.lower()
    for phrase in ("only you can see", "restricted to", "private to",
                  "permitted to view", "access denied"):
        assert phrase not in lowered, phrase
