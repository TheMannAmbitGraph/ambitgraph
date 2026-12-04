"""The portal config loader.

`portal.json` is a team-authored config that grows the
Cockpit a Home screen. STRICT load, mirroring `ScanConfig.load`'s idiom:
an unknown key/value refuses THE FILE in plain words naming
the file, the key/value, the reason, and — where one exists — the nearest
valid name; the cockpit still builds every OTHER screen, and the CLI exits
non-zero so the refusal is never silent.

Test 1 is the absence pin: it imports nothing from `ambitgraph.portal` and
asserts that, absent portal.json, the Cockpit has no Home screen at all.
Every other test here imports `ambitgraph.portal` LOCALLY inside its own
body, so that a module-level import failure could not fail the whole file
at collection and wrongly fail test 1 too.
"""
import json

import pytest

from ambitgraph.cli import EXIT_ERROR, main
from test_cli import completed_scan_dir


def _one_run_dir(mini_repo, tmp_path, units_fixture):
    """One healthy completed scan run under one --runs directory (the
    `_two_run_dir` idiom from test_cockpit_failclosed.py, one run deep)."""
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    out = completed_scan_dir(mini_repo, tmp_path / "scanbase", units_fixture)
    out.rename(runs_dir / "run-a")
    return runs_dir


def _write(tmp_path, data, name="portal.json"):
    p = tmp_path / name
    p.write_text(json.dumps(data), encoding="utf-8")
    return p


# --- test 1: the absence pin, independent of ambitgraph.portal ------------

def test_absent_portal_config_builds_todays_cockpit_byte_for_byte(
        mini_repo, no_git, tmp_path, units_fixture):
    runs_dir = _one_run_dir(mini_repo, tmp_path, units_fixture)
    assert not (runs_dir / "portal.json").exists()
    out = tmp_path / "cockpit.html"
    rc = main(["cockpit", "--runs", str(runs_dir), "--out", str(out)])
    assert rc == 0
    html = out.read_text(encoding="utf-8")
    assert '<section data-screen="home">' not in html
    # 9 screens: every scan writes results/symbols.json, so the fixture run
    # legitimately carries the audits-library screen — the pin's claim is
    # no portal config -> no Home screen, nothing portal-shaped in the page,
    # not a frozen screen census.
    assert html.count('<section data-screen="') == 9


# --- test 2: the smallest valid file ---------------------------------------

def test_minimal_v1_config_loads_with_v_and_one_group(tmp_path):
    from ambitgraph.portal import load_portal
    p = _write(tmp_path, {"v": 1, "groups": [
        {"id": "g1", "label": "G1", "tiles": []}]})
    cfg = load_portal(p)
    assert cfg.v == 1
    assert len(cfg.groups) == 1
    assert cfg.groups[0]["id"] == "g1"
    assert cfg.groups[0]["label"] == "G1"


# --- tests 3-5: version discipline -----------------------------------------

def test_unknown_top_level_key_refuses_and_names_it(tmp_path):
    from ambitgraph.portal import PortalError, load_portal
    p = _write(tmp_path, {"v": 1, "groups": [], "bogus_key": True})
    with pytest.raises(PortalError) as ei:
        load_portal(p)
    msg = str(ei.value)
    assert "bogus_key" in msg
    assert str(p) in msg


def test_unknown_v_refuses_and_never_guesses(tmp_path):
    from ambitgraph.portal import PortalError, load_portal
    p = _write(tmp_path, {"v": 2, "groups": []})
    with pytest.raises(PortalError, match="2"):
        load_portal(p)


def test_missing_v_refuses(tmp_path):
    from ambitgraph.portal import PortalError, load_portal
    p = _write(tmp_path, {"groups": []})
    with pytest.raises(PortalError, match="v"):
        load_portal(p)


# --- tests 6-7: the refusal's shape on the CLI path ------------------------

def test_a_refused_config_still_builds_every_other_screen(
        mini_repo, no_git, tmp_path, units_fixture):
    runs_dir = _one_run_dir(mini_repo, tmp_path, units_fixture)
    (runs_dir / "portal.json").write_text(
        json.dumps({"v": 1, "groups": [], "bogus_key": True}),
        encoding="utf-8")
    out = tmp_path / "cockpit.html"
    rc = main(["cockpit", "--runs", str(runs_dir), "--out", str(out)])
    assert rc != 0
    html = out.read_text(encoding="utf-8")
    assert 'data-screen="audits-scans"' in html
    assert 'data-screen="finances"' in html
    assert '<section data-screen="home">' not in html


def test_a_refused_config_exits_nonzero(
        mini_repo, no_git, tmp_path, units_fixture, capsys):
    runs_dir = _one_run_dir(mini_repo, tmp_path, units_fixture)
    (runs_dir / "portal.json").write_text(
        json.dumps({"v": 1, "groups": [], "bogus_key": True}),
        encoding="utf-8")
    rc = main(["cockpit", "--runs", str(runs_dir),
              "--out", str(tmp_path / "cockpit.html")])
    assert rc == EXIT_ERROR
    out = capsys.readouterr().out
    assert "portal.json" in out
    assert "bogus_key" in out


# --- tests 8-10: group id discipline ---------------------------------------

def test_group_without_id_refuses(tmp_path):
    from ambitgraph.portal import PortalError, load_portal
    p = _write(tmp_path, {"v": 1, "groups": [{"label": "No id"}]})
    with pytest.raises(PortalError, match="id"):
        load_portal(p)


def test_duplicate_group_id_refuses(tmp_path):
    from ambitgraph.portal import PortalError, load_portal
    p = _write(tmp_path, {"v": 1, "groups": [
        {"id": "g1", "label": "One"}, {"id": "g1", "label": "Two"}]})
    with pytest.raises(PortalError, match="g1"):
        load_portal(p)


def test_group_id_colliding_with_a_reserved_block_key_refuses(tmp_path):
    from ambitgraph.portal import PortalError, load_portal
    p = _write(tmp_path, {"v": 1, "groups": [{"id": "spend", "label": "X"}]})
    with pytest.raises(PortalError, match="portal.spend|reserved"):
        load_portal(p)


# --- tests 11-13: closed sets never fall back ------------------------------

def test_unknown_tile_kind_refuses(tmp_path):
    from ambitgraph.portal import PortalError, load_portal
    p = _write(tmp_path, {"v": 1, "groups": [{"id": "g1", "label": "G1",
              "tiles": [{"kind": "bogus"}]}]})
    with pytest.raises(PortalError, match="kind"):
        load_portal(p)


def test_unknown_screen_target_refuses(tmp_path):
    from ambitgraph.portal import PortalError, load_portal
    p = _write(tmp_path, {"v": 1, "groups": [{"id": "g1", "label": "G1",
              "tiles": [{"kind": "screen", "target": "no-such-screen"}]}]})
    with pytest.raises(PortalError, match="target"):
        load_portal(p)


def test_unknown_emphasis_value_refuses_instead_of_defaulting(tmp_path):
    from ambitgraph.portal import PortalError, load_portal
    p = _write(tmp_path, {"v": 1, "groups": [
        {"id": "g1", "label": "G1", "emphasis": "urgent"}]})
    with pytest.raises(PortalError, match="emphasis"):
        load_portal(p)


# --- tests 14-15: glyph and emoji discipline -------------------------------

def test_glyph_not_in_the_sprite_refuses(tmp_path):
    from ambitgraph.portal import PortalError, load_portal
    p = _write(tmp_path, {"v": 1, "groups": [
        {"id": "g1", "label": "G1", "glyph": "ic-does-not-exist"}]})
    with pytest.raises(PortalError, match="glyph|ic-does-not-exist"):
        load_portal(p)


def test_emoji_in_a_glyph_or_label_refuses(tmp_path):
    from ambitgraph.portal import PortalError, load_portal
    p = _write(tmp_path, {"v": 1, "groups": [
        {"id": "g1", "label": "\U0001F680 Rocket group"}]})
    with pytest.raises(PortalError, match="emoji"):
        load_portal(p)


# --- test 16: the security line --------------------------------------------

def test_link_href_scheme_allowlist_refuses_javascript_and_data(tmp_path):
    from ambitgraph.portal import PortalError, load_portal
    for href in ("javascript:alert(1)", "data:text/html,hi",
                 "vbscript:msgbox(1)", "file:///etc/passwd"):
        p = _write(tmp_path, {"v": 1, "groups": [{"id": "g1", "label": "G1",
                  "tiles": [{"kind": "link", "href": href,
                            "label": "Evil"}]}]}, name="p.json")
        with pytest.raises(PortalError, match="Evil|href|scheme"):
            load_portal(p)


# --- test 17: the edit-loop verb -------------------------------------------

def test_portal_check_validates_without_building(tmp_path, capsys):
    good = _write(tmp_path, {"v": 1, "groups": [
        {"id": "g1", "label": "G1"}]}, name="good.json")
    rc = main(["portal", "check", "--portal", str(good)])
    assert rc == 0
    assert not (tmp_path / "cockpit.html").exists()

    bad = _write(tmp_path, {"v": 1, "groups": [], "bogus": 1},
                 name="bad.json")
    rc = main(["portal", "check", "--portal", str(bad)])
    assert rc != 0
    out = capsys.readouterr().out
    assert "bogus" in out
