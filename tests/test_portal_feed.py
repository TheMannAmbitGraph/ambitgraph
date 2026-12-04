"""The portal feed block, with its refresh_seconds setting.

A feed block renders one operator-declared JSON snapshot file — a status
feed a cron or script rewrites — as stat tiles and/or rows, with a
freshness verdict computed from the file's own `generated_at` stamp
(never mtime), and an optional ALARM that is ONE flat
condition ({field, equals} xor {field, not_equals}); never an expression
grammar.

The lock-step laws these tests pin:

- CONFIG problems refuse the whole portal file at LOAD (the strict
  idiom); FEED-FILE problems degrade at BLOCK scope at render and never
  break the build or any other block.
- Fail-closed: on a block that DECLARES an alarm, an absent, oversized,
  unparseable, unstamped, stale, or alarm-unevaluatable feed renders AS
  an alarm (`.cp-alarm` + `data-nohide`) — the absence of evidence never
  reads as good news. Without a declared alarm the same states render as
  honest plain-words notes.
- Every feed block section carries `data-feed-state="fresh|stale|
  unreadable"` so a machine check can read the verdict without parsing
  prose.
- Feed blocks are MANY-per-portal, each with a required unique `id`
  namespaced `portal.<id>` — colliding with the reserved block ids or
  with any group id refuses (one Block Bar key space). The legacy
  one-per-kind law for spend/docs/binding is untouched.

Every config is loaded through the real `ambitgraph.portal.load_portal`,
never a hand-built PortalConfig; every feed file is read through the real
`ambitgraph.feeds.read_feeds` (tests-through-the-real-loaders law).
Render tests import `ambitgraph.feeds` LOCALLY inside their own bodies (the test-1 idiom of
test_portal_config.py): loader tests must collect and fail on the loader,
not on an unrelated missing import.
"""
import json
import re
from datetime import datetime, timedelta, timezone

import pytest

from ambitgraph.portal import PortalError, load_portal
from ambitgraph.shell import build_shell

from test_shell import run_fixture


def _load(tmp_path, cfg_dict, name="portal.json"):
    p = tmp_path / name
    p.write_text(json.dumps(cfg_dict), encoding="utf-8")
    return load_portal(p)


def _stamp(minutes_ago=0):
    dt = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    return dt.isoformat(timespec="seconds")


def _feed_file(tmp_path, data, name="ci.json"):
    p = tmp_path / name
    p.write_text(json.dumps(data), encoding="utf-8")
    return p


def _feed_cfg(**kw):
    b = {"kind": "feed", "id": "ci", "path": "ci.json", "label": "CI",
         "tiles": [{"label": "Result", "field": "result"}]}
    b.update(kw)
    return b


def _portal_with(tmp_path, block, extra_top=None):
    cfg = {"v": 1, "blocks": [block]}
    cfg.update(extra_top or {})
    return _load(tmp_path, cfg)


def _built(tmp_path, block, feed_data=..., extra_top=None):
    """Load the portal, read its feeds through the real reader, build."""
    from ambitgraph.feeds import read_feeds
    if feed_data is not ...:
        _feed_file(tmp_path, feed_data)
    cfg = _portal_with(tmp_path, block, extra_top)
    feeds = read_feeds(cfg)
    return build_shell([run_fixture()], None, [], [], portal=cfg,
                       feeds=feeds)


def _home(html: str) -> str:
    marker = '<section data-screen="home">'
    start = html.index(marker)
    rest = html[start + len(marker):]
    nxt = rest.find('<section data-screen="')
    return rest if nxt == -1 else rest[:nxt]


def _seg(html: str, key: str) -> str:
    return html.split(f'data-panel="{key}"')[1].split("</section>")[0]


# --- the loader: config problems refuse the FILE ---------------------------

def test_feed_block_with_id_path_label_tiles_loads(tmp_path):
    cfg = _portal_with(tmp_path, _feed_cfg())
    assert any(b.get("kind") == "feed" for b in cfg.panels)


def test_feed_without_id_refuses_naming_id(tmp_path):
    b = _feed_cfg()
    del b["id"]
    with pytest.raises(PortalError, match="id"):
        _portal_with(tmp_path, b)


def test_feed_id_colliding_with_reserved_block_id_refuses(tmp_path):
    with pytest.raises(PortalError, match="spend"):
        _portal_with(tmp_path, _feed_cfg(id="spend"))


def test_feed_id_colliding_with_a_group_id_refuses(tmp_path):
    cfg = {"v": 1,
           "groups": [{"id": "ops", "label": "Ops", "tiles": [
               {"kind": "link", "href": "https://x.example", "label": "X"}]}],
           "blocks": [_feed_cfg(id="ops")]}
    with pytest.raises(PortalError, match="ops"):
        _load(tmp_path, cfg)


def test_two_feed_blocks_with_the_same_id_refuse(tmp_path):
    cfg = {"v": 1, "blocks": [_feed_cfg(), _feed_cfg()]}
    with pytest.raises(PortalError, match="ci"):
        _load(tmp_path, cfg)


def test_two_feed_blocks_with_distinct_ids_load(tmp_path):
    cfg = {"v": 1, "blocks": [
        _feed_cfg(),
        _feed_cfg(id="queue", path="queue.json", label="Queue")]}
    loaded = _load(tmp_path, cfg)
    assert sum(b.get("kind") == "feed" for b in loaded.panels) == 2


def test_legacy_one_per_kind_law_still_refuses_two_docs_blocks(tmp_path):
    cfg = {"v": 1,
           "docs_roots": [{"path": str(tmp_path), "label": "D"}],
           "blocks": [{"kind": "docs"}, {"kind": "docs"}]}
    with pytest.raises(PortalError, match="second"):
        _load(tmp_path, cfg)


def test_feed_without_path_refuses(tmp_path):
    b = _feed_cfg()
    del b["path"]
    with pytest.raises(PortalError, match="path"):
        _portal_with(tmp_path, b)


def test_feed_without_label_refuses(tmp_path):
    b = _feed_cfg()
    del b["label"]
    with pytest.raises(PortalError, match="label"):
        _portal_with(tmp_path, b)


def test_feed_with_neither_tiles_nor_rows_refuses_as_drawing_nothing(
        tmp_path):
    b = _feed_cfg()
    del b["tiles"]
    with pytest.raises(PortalError, match="nothing"):
        _portal_with(tmp_path, b)


def test_feed_tile_entry_missing_field_refuses(tmp_path):
    with pytest.raises(PortalError, match="field"):
        _portal_with(tmp_path, _feed_cfg(tiles=[{"label": "Result"}]))


def test_feed_rows_missing_columns_refuses(tmp_path):
    with pytest.raises(PortalError, match="columns"):
        _portal_with(tmp_path, _feed_cfg(rows={"field": "items"}))


def test_feed_rows_limit_must_be_a_positive_int(tmp_path):
    rows = {"field": "items", "columns": [{"label": "T", "field": "t"}],
            "limit": 0}
    with pytest.raises(PortalError, match="limit"):
        _portal_with(tmp_path, _feed_cfg(rows=rows))


def test_alarm_with_both_equals_and_not_equals_refuses(tmp_path):
    alarm = {"field": "result", "equals": "failure",
             "not_equals": "success"}
    with pytest.raises(PortalError, match="one"):
        _portal_with(tmp_path, _feed_cfg(alarm=alarm))


def test_alarm_with_neither_comparison_refuses(tmp_path):
    with pytest.raises(PortalError, match="equals"):
        _portal_with(tmp_path, _feed_cfg(alarm={"field": "result"}))


def test_alarm_value_must_be_scalar_not_a_list(tmp_path):
    alarm = {"field": "result", "equals": ["failure"]}
    with pytest.raises(PortalError, match="scalar"):
        _portal_with(tmp_path, _feed_cfg(alarm=alarm))


def test_stale_after_minutes_must_be_a_positive_int(tmp_path):
    with pytest.raises(PortalError, match="stale_after_minutes"):
        _portal_with(tmp_path, _feed_cfg(stale_after_minutes=0))


def test_unknown_key_inside_a_feed_block_refuses(tmp_path):
    with pytest.raises(PortalError, match="alarms"):
        _portal_with(tmp_path, _feed_cfg(alarms={"field": "x"}))


def test_feed_glyph_must_be_a_defined_sprite_token(tmp_path):
    with pytest.raises(PortalError, match="glyph"):
        _portal_with(tmp_path, _feed_cfg(glyph="ic-no-such"))


def test_emoji_in_a_feed_label_refuses(tmp_path):
    with pytest.raises(PortalError, match="emoji"):
        _portal_with(tmp_path, _feed_cfg(label="CI \U0001F6A8"))


# --- the page's auto-refresh: refresh_seconds ------------------------------

def test_refresh_seconds_loads_and_survives_to_the_config(tmp_path):
    cfg = _load(tmp_path, {"v": 1, "refresh_seconds": 300})
    assert cfg.refresh_seconds == 300


def test_refresh_seconds_absent_reads_none(tmp_path):
    cfg = _load(tmp_path, {"v": 1})
    assert cfg.refresh_seconds is None


def test_refresh_seconds_below_thirty_refuses(tmp_path):
    with pytest.raises(PortalError, match="refresh_seconds"):
        _load(tmp_path, {"v": 1, "refresh_seconds": 5})


def test_refresh_seconds_above_a_day_refuses(tmp_path):
    with pytest.raises(PortalError, match="refresh_seconds"):
        _load(tmp_path, {"v": 1, "refresh_seconds": 90000})


def test_refresh_seconds_emits_exactly_one_meta_refresh(tmp_path):
    html = _built(tmp_path, _feed_cfg(),
                  feed_data={"generated_at": _stamp(), "result": "success"},
                  extra_top={"refresh_seconds": 300})
    assert html.count('http-equiv="refresh"') == 1
    assert 'content="300"' in html


def test_no_refresh_seconds_means_no_meta_refresh(tmp_path):
    html = _built(tmp_path, _feed_cfg(),
                  feed_data={"generated_at": _stamp(), "result": "success"})
    assert 'http-equiv="refresh"' not in html


# --- the renderer: fresh feeds ---------------------------------------------

def test_fresh_feed_renders_tiles_with_the_feed_values(tmp_path):
    html = _built(tmp_path, _feed_cfg(),
                  feed_data={"generated_at": _stamp(2),
                             "result": "success"})
    seg = _seg(_home(html), "portal.ci")
    assert 'data-feed-state="fresh"' in seg
    assert "Result" in seg and "success" in seg
    assert "cp-alarm" not in seg


def test_fresh_feed_carries_its_generated_stamp_in_the_fold(tmp_path):
    stamp = _stamp(2)
    html = _built(tmp_path, _feed_cfg(),
                  feed_data={"generated_at": stamp, "result": "success"})
    assert stamp in _seg(_home(html), "portal.ci")


def test_tile_naming_an_absent_field_says_so_honestly(tmp_path):
    html = _built(tmp_path, _feed_cfg(),
                  feed_data={"generated_at": _stamp()})
    assert "absent from the feed" in _seg(_home(html), "portal.ci")


def test_feed_values_render_escaped_never_raw(tmp_path):
    html = _built(tmp_path, _feed_cfg(),
                  feed_data={"generated_at": _stamp(),
                             "result": "<script>alert(1)</script>"})
    seg = _seg(_home(html), "portal.ci")
    assert "<script>alert(1)" not in seg
    assert "&lt;script&gt;" in seg


def test_rows_render_columns_and_cap_with_an_honest_remainder_line(
        tmp_path):
    rows = {"field": "items", "limit": 2,
            "columns": [{"label": "Title", "field": "t"}]}
    b = _feed_cfg(rows=rows)
    items = [{"t": f"item-{i}"} for i in range(5)]
    html = _built(tmp_path, b,
                  feed_data={"generated_at": _stamp(), "result": "x",
                             "items": items})
    seg = _seg(_home(html), "portal.ci")
    assert "item-0" in seg and "item-1" in seg
    assert "item-2" not in seg
    assert "3 more rows in the feed, not drawn" in seg


# --- the alarm --------------------------------------------------------------

def test_alarm_fires_on_equals_and_the_block_is_unmissable(tmp_path):
    b = _feed_cfg(alarm={"field": "result", "equals": "failure"})
    html = _built(tmp_path, b,
                  feed_data={"generated_at": _stamp(),
                             "result": "failure"})
    seg = _seg(_home(html), "portal.ci")
    assert "cp-alarm" in seg
    assert "data-nohide" in seg


def test_alarm_quiet_when_the_condition_does_not_hold(tmp_path):
    b = _feed_cfg(alarm={"field": "result", "equals": "failure"})
    html = _built(tmp_path, b,
                  feed_data={"generated_at": _stamp(),
                             "result": "success"})
    seg = _seg(_home(html), "portal.ci")
    assert "cp-alarm" not in seg
    assert "data-nohide" not in seg


def test_alarm_fires_on_not_equals(tmp_path):
    b = _feed_cfg(alarm={"field": "result", "not_equals": "success"})
    html = _built(tmp_path, b,
                  feed_data={"generated_at": _stamp(),
                             "result": "failure"})
    assert "cp-alarm" in _seg(_home(html), "portal.ci")


def test_alarm_field_absent_from_the_feed_fails_closed_as_an_alarm(
        tmp_path):
    b = _feed_cfg(alarm={"field": "conclusion", "equals": "failure"})
    html = _built(tmp_path, b,
                  feed_data={"generated_at": _stamp(),
                             "result": "success"})
    seg = _seg(_home(html), "portal.ci")
    assert "cp-alarm" in seg
    assert "cannot be evaluated" in seg


# --- fail-closed feed-file states -------------------------------------------

def test_absent_feed_file_names_the_absence_and_never_breaks_the_build(
        tmp_path):
    html = _built(tmp_path, _feed_cfg())  # no feed file written
    seg = _seg(_home(html), "portal.ci")
    assert 'data-feed-state="unreadable"' in seg
    assert "cp-alarm" not in seg  # no alarm declared -> honest note


def test_absent_feed_file_with_a_declared_alarm_renders_as_an_alarm(
        tmp_path):
    b = _feed_cfg(alarm={"field": "result", "equals": "failure"})
    html = _built(tmp_path, b)
    seg = _seg(_home(html), "portal.ci")
    assert 'data-feed-state="unreadable"' in seg
    assert "cp-alarm" in seg and "data-nohide" in seg


def test_unparseable_feed_json_degrades_at_block_scope_with_the_reason(
        tmp_path):
    (tmp_path / "ci.json").write_text("{not json", encoding="utf-8")
    html = _built(tmp_path, _feed_cfg())
    seg = _seg(_home(html), "portal.ci")
    assert 'data-feed-state="unreadable"' in seg


def test_feed_missing_generated_at_reads_unreadable_naming_the_stamp(
        tmp_path):
    html = _built(tmp_path, _feed_cfg(), feed_data={"result": "success"})
    seg = _seg(_home(html), "portal.ci")
    assert 'data-feed-state="unreadable"' in seg
    assert "generated_at" in seg


def test_naive_generated_at_is_an_unreadable_stamp_not_a_guess(tmp_path):
    html = _built(tmp_path, _feed_cfg(),
                  feed_data={"generated_at": "2026-08-28T09:00:00",
                             "result": "success"})
    assert 'data-feed-state="unreadable"' in _seg(_home(html), "portal.ci")


def test_stale_feed_names_its_age_and_escalates_a_declared_alarm(tmp_path):
    b = _feed_cfg(stale_after_minutes=30,
                  alarm={"field": "result", "equals": "failure"})
    html = _built(tmp_path, b,
                  feed_data={"generated_at": _stamp(minutes_ago=180),
                             "result": "success"})
    seg = _seg(_home(html), "portal.ci")
    assert 'data-feed-state="stale"' in seg
    assert "cp-alarm" in seg  # a stale green is not a green


def test_fresh_within_the_declared_window_is_fresh(tmp_path):
    b = _feed_cfg(stale_after_minutes=30)
    html = _built(tmp_path, b,
                  feed_data={"generated_at": _stamp(minutes_ago=5),
                             "result": "success"})
    assert 'data-feed-state="fresh"' in _seg(_home(html), "portal.ci")


def test_oversized_feed_file_is_refused_at_block_scope_naming_bytes(
        tmp_path):
    p = tmp_path / "ci.json"
    filler = "x" * 1_100_000
    p.write_text(json.dumps({"generated_at": _stamp(), "pad": filler}),
                 encoding="utf-8")
    html = _built(tmp_path, _feed_cfg())
    seg = _seg(_home(html), "portal.ci")
    assert 'data-feed-state="unreadable"' in seg
    assert "bytes" in seg


def test_a_broken_feed_never_hides_the_other_blocks(tmp_path):
    (tmp_path / "note.md").write_text("# a doc\n", encoding="utf-8")
    cfg = {"v": 1,
           "docs_roots": [{"path": str(tmp_path), "label": "D"}],
           "blocks": [_feed_cfg(),
                      {"kind": "docs", "root": str(tmp_path)}]}
    from ambitgraph.docs_discovery import discover_all
    from ambitgraph.feeds import read_feeds
    loaded = _load(tmp_path, cfg)  # no ci.json on disk
    html = build_shell([run_fixture()], None, [], [], portal=loaded,
                       docs=discover_all(loaded, loaded.path),
                       feeds=read_feeds(loaded))
    home = _home(html)
    assert 'data-panel="portal.ci"' in home
    assert 'data-panel="portal.docs"' in home
    assert 'data-panel="portal.spend"' in home


# --- shared block keys ------------------------------------------------------

def test_enabled_false_draws_no_feed_block(tmp_path):
    html = _built(tmp_path, _feed_cfg(enabled=False),
                  feed_data={"generated_at": _stamp(),
                             "result": "success"})
    assert 'data-panel="portal.ci"' not in html


def test_business_emphasis_floats_the_feed_above_a_plain_group(tmp_path):
    cfg = {"v": 1,
           "groups": [{"id": "g1", "label": "G1", "tiles": [
               {"kind": "link", "href": "https://x.example",
                "label": "X"}]}],
           "blocks": [_feed_cfg(emphasis="business")]}
    _feed_file(tmp_path, {"generated_at": _stamp(), "result": "ok"})
    from ambitgraph.feeds import read_feeds
    loaded = _load(tmp_path, cfg)
    html = build_shell([run_fixture()], None, [], [], portal=loaded,
                       feeds=read_feeds(loaded))
    home = _home(html)
    assert home.index('data-panel="portal.ci"') < \
        home.index('data-panel="portal.g1"')


# --- the serve fingerprint learns feed files --------------------------------

def test_cockpit_input_paths_include_declared_feed_files(tmp_path):
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    cfg = {"v": 1, "blocks": [_feed_cfg(path=str(tmp_path / "ci.json"))]}
    p = tmp_path / "portal.json"
    p.write_text(json.dumps(cfg), encoding="utf-8")
    from ambitgraph.cli import cockpit_input_paths
    paths = cockpit_input_paths(runs_dir, portal_path=p)
    assert any(str(x).endswith("ci.json") for x in paths)


# --- the never-raises promise is structural,
# --- future stamps are their own case, feed keys stay feed-only ------------

def test_deeply_nested_json_degrades_at_block_scope_never_raises(tmp_path):
    depth = 100000
    (tmp_path / "ci.json").write_text("[" * depth + "]" * depth,
                                      encoding="utf-8")
    html = _built(tmp_path, _feed_cfg())
    seg = _seg(_home(html), "portal.ci")
    assert 'data-feed-state="unreadable"' in seg


def test_deeply_nested_json_with_an_alarm_renders_as_an_alarm(tmp_path):
    depth = 100000
    (tmp_path / "ci.json").write_text("[" * depth + "]" * depth,
                                      encoding="utf-8")
    b = _feed_cfg(alarm={"field": "result", "equals": "failure"})
    html = _built(tmp_path, b)
    seg = _seg(_home(html), "portal.ci")
    assert "cp-alarm" in seg and "data-nohide" in seg


def test_nul_byte_in_a_declared_feed_path_degrades_never_raises(tmp_path):
    html = _built(tmp_path, _feed_cfg(path="bad\x00name.json"))
    seg = _seg(_home(html), "portal.ci")
    assert 'data-feed-state="unreadable"' in seg


def test_boundary_year_stamp_is_an_unreadable_stamp_never_a_crash(tmp_path):
    html = _built(tmp_path, _feed_cfg(),
                  feed_data={"generated_at": "0001-01-01T00:00:30+01:00",
                             "result": "failure"})
    seg = _seg(_home(html), "portal.ci")
    assert 'data-feed-state="unreadable"' in seg


def test_far_future_stamp_is_a_clock_disagreement_not_fresh(tmp_path):
    b = _feed_cfg(stale_after_minutes=30,
                  alarm={"field": "result", "equals": "failure"})
    html = _built(tmp_path, b,
                  feed_data={"generated_at": _stamp(minutes_ago=-5256000),
                             "result": "success"})
    seg = _seg(_home(html), "portal.ci")
    assert 'data-feed-state="stale"' in seg
    assert "clock" in seg
    assert "cp-alarm" in seg  # a lying clock cannot clear an alarm


def test_future_stamp_within_the_skew_tolerance_reads_fresh(tmp_path):
    html = _built(tmp_path, _feed_cfg(stale_after_minutes=30),
                  feed_data={"generated_at": _stamp(minutes_ago=-0.5),
                             "result": "success"})
    assert 'data-feed-state="fresh"' in _seg(_home(html), "portal.ci")


def test_feed_only_keys_on_a_docs_block_refuse_as_before_the_wave(tmp_path):
    cfg = {"v": 1,
           "docs_roots": [{"path": str(tmp_path), "label": "D"}],
           "blocks": [{"kind": "docs", "root": str(tmp_path),
                       "alarm": {"field": "a", "equals": 1}}]}
    with pytest.raises(PortalError, match="feed"):
        _load(tmp_path, cfg)


def test_feed_only_keys_on_a_spend_block_refuse_as_before_the_wave(
        tmp_path):
    cfg = {"v": 1, "blocks": [{"kind": "spend",
                               "tiles": [{"label": "x", "field": "y"}]}]}
    with pytest.raises(PortalError, match="feed"):
        _load(tmp_path, cfg)


def test_legacy_root_and_limit_tolerance_on_spend_is_unchanged(tmp_path):
    cfg = {"v": 1, "blocks": [{"kind": "spend", "root": "/nowhere",
                               "limit": 3}]}
    loaded = _load(tmp_path, cfg)  # root and limit on a spend block still load
    assert any(b.get("kind") == "spend" for b in loaded.panels)
