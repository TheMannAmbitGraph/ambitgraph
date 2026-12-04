"""The UrCode tab: the shell shows the map only when a map scan ran.

`test_the_menu_shows_urcode_only_when_a_scan_ran` — the shell reads what
the map writes, never the map's insides: a portal declares `urcode_root`
(the map's out root); "the map ran" is the newest `run-*Z/` there that
contains `scan.json` (both modes write it); an export additionally leaves
`index.html` (the Library) and `map.html` (the Graph) at the root. A tab
when the map RAN and nothing when it did not: no root, no run, no
scan.json → no tab, no alarm. The one exception: a run that wrote a torn
scan.json IS an alarm.
"""
import json
import re

import pytest

from ambitgraph.portal import PortalError, load_portal
from ambitgraph.shell import build_shell

from test_shell import run_fixture
from _shell_page_helpers import panel_markup as block, text_of


# --- UrCode ----------------------------------------------------------------

def _portal(tmp_path, **top):
    cfg = {"v": 1}
    cfg.update(top)
    p = tmp_path / "portal.json"
    p.write_text(json.dumps(cfg), encoding="utf-8")
    return load_portal(p)


def _map_ran(tmp_path, stamp="20260830T054849Z", scan=True, export=False,
             torn=False):
    out = tmp_path / "map-out"
    run = out / f"run-{stamp}"
    run.mkdir(parents=True, exist_ok=True)
    if scan:
        (run / "scan.json").write_text(
            "{not json" if torn else json.dumps({"repo": "C:/x/repo",
                                                  "config": {"a": 1}}),
            encoding="utf-8")
    if export:
        (out / "index.html").write_text("<html>library</html>", encoding="utf-8")
        (out / "map.html").write_text("<html>graph</html>", encoding="utf-8")
        (out / "overview.html").write_text("<html>whole map</html>",
                                           encoding="utf-8")
        (out / "ambitgraph-map.export.json").write_text(
            json.dumps({"files": ["index.html", "map.html",
                                  "overview.html"]}), encoding="utf-8")
    return out


def _page(cfg):
    from ambitgraph.urcode import read_urcode
    return build_shell([run_fixture()], None, [], [], portal=cfg,
                       urcode=read_urcode(cfg))


def _rail(html):
    return html.split('<nav class="cp-tb-rail"')[1].split("</nav>")[0]


def test_the_menu_shows_urcode_only_when_a_scan_ran(tmp_path):
    _map_ran(tmp_path)
    html = _page(_portal(tmp_path, urcode_root="map-out"))
    rail = _rail(html)
    assert 'data-nav="urcode"' in rail
    assert '<span class="cp-tb-lbl">UrCode</span>' in rail
    assert '<section data-screen="urcode">' in html
    # no root declared → no tab, no screen, no alarm. SECTION-tag form:
    # the shell CSS carries section[data-screen="urcode"] on
    # every page (the full-bleed rule), so the bare substring is vacuous
    quiet = _page(_portal(tmp_path))
    assert 'data-nav="urcode"' not in quiet
    assert '<section data-screen="urcode"' not in quiet
    # a root with no run → no tab
    (tmp_path / "empty").mkdir()
    assert 'data-nav="urcode"' not in _page(_portal(tmp_path, urcode_root="empty"))
    # a run folder without scan.json is a folder, not a scan → no tab
    (tmp_path / "half" / "run-20260830T000000Z").mkdir(parents=True)
    assert 'data-nav="urcode"' not in _page(_portal(tmp_path, urcode_root="half"))


def test_the_menu_shows_one_library_and_it_is_urcodes(tmp_path):
    """The Graph and the Library both live under UrCode, so two tabs named
    Library on one menu would contradict that. When the map ran, the
    shell's own Library tab leaves the top navigation (its screen stays
    reachable by its URL) and UrCode takes its place; when no map ran, the
    rail is unchanged."""
    _map_ran(tmp_path)
    html = _page(_portal(tmp_path, urcode_root="map-out"))
    rail = _rail(html)
    assert 'data-nav="library"' not in rail
    assert rail.index('data-nav="finances"') < rail.index('data-nav="urcode"')
    assert rail.index('data-nav="urcode"') < rail.index('cp-tb-divider')
    assert '<section data-screen="library">' in html      # still reachable
    # and without a map, the four tabs stand untouched
    quiet = _rail(_page(_portal(tmp_path)))
    assert 'data-nav="library"' in quiet and 'data-nav="urcode"' not in quiet


def test_urcode_screen_offers_graph_and_library_in_the_rail(tmp_path):
    # the screen draws no view tile and no file:// link: Graph and
    # Library are entries of the embedded next shell's side rail, below
    # the top menu. Absent results files
    # the screen renders the honest absence (its own test, urcode_next).
    _map_ran(tmp_path, export=True)
    html = _page(_portal(tmp_path, urcode_root="map-out"))
    screen = html.split('<section data-screen="urcode">')[1].split(
        '<section data-screen="')[0]
    assert 'data-urcode-jump=' not in screen        # no view tile
    assert "file://" not in screen


def test_urcode_screen_without_an_export_names_the_run_and_the_command(tmp_path):
    _map_ran(tmp_path)
    html = _page(_portal(tmp_path, urcode_root="map-out"))
    screen = html.split('<section data-screen="urcode">')[1].split(
        '<section data-screen="')[0]
    text = text_of(screen)
    assert 'data-urcode-jump="graph"' not in screen      # no link to nothing
    assert 'data-urcode-jump="library"' not in screen
    assert "run-20260830T054849Z" in text
    assert "ambit map" in text
    assert "cp-alarm" not in screen                       # ran = not an alarm


def test_a_run_that_wrote_a_torn_scan_is_an_alarm(tmp_path):
    _map_ran(tmp_path, torn=True)
    html = _page(_portal(tmp_path, urcode_root="map-out"))
    assert 'data-nav="urcode"' in _rail(html)             # it ran
    screen = html.split('<section data-screen="urcode">')[1].split(
        '<section data-screen="')[0]
    assert "cp-alarm" in screen and "scan.json" in text_of(screen)


def test_the_newest_run_wins(tmp_path):
    _map_ran(tmp_path, stamp="20260829T000000Z")
    _map_ran(tmp_path, stamp="20260830T054849Z")
    html = _page(_portal(tmp_path, urcode_root="map-out"))
    text = text_of(html.split('<section data-screen="urcode">')[1].split(
        '<section data-screen="')[0])
    assert "run-20260830T054849Z" in text and "run-20260829T000000Z" not in text


# a serve record present in the root renders nothing — no door, no
# port, and no token; `urcode.py` does not read `serve.json` at all.


def test_a_serve_record_is_ignored_and_its_token_never_rendered(tmp_path):
    # the reader does not open serve.json at all: a root carrying
    # one (a live daemon, or a stale record) produces no tile, no URL, no
    # port — and the stop credential can never leak into the page because
    # the file is never read
    out = _map_ran(tmp_path, export=True)
    (out / "serve.json").write_text(json.dumps({
        "v": 1, "pid": 4242, "port": 8765, "repo": "C:/x/repo",
        "fingerprint": "abc123", "started": "20260830T054849Z",
        "log": "C:/x/map.log", "token": "deadbeefdeadbeefdeadbeefdeadbeef"}),
        encoding="utf-8")
    from ambitgraph.urcode import read_urcode
    u = read_urcode(_portal(tmp_path, urcode_root="map-out"))
    assert "live_url" not in u                 # the reader names no live URL
    html = _page(_portal(tmp_path, urcode_root="map-out"))
    assert 'data-urcode-jump="live"' not in html
    assert "Open the running map" not in html
    assert "127.0.0.1" not in html
    assert "deadbeef" not in html


def test_the_whole_map_leads_the_next_shell_rail_order(tmp_path):
    # no view tile renders; when the embedded next shell does, its rail
    # orders Whole map first, then Graph, then Library.
    _map_ran(tmp_path, export=True)
    html = _page(_portal(tmp_path, urcode_root="map-out"))
    screen = html.split('<section data-screen="urcode">')[1].split(
        '<section data-screen="')[0]
    assert 'data-urcode-jump=' not in screen        # no view tile
    if 'cp-next-shell' in screen:
        # the rail's item order rides the init script's items list
        order = [screen.index(f'"{k}"')
                 for k in ("whole", "graph", "library")]
        assert order == sorted(order), "the view order is broken"


def test_the_map_renders_borderless_outside_any_block(tmp_path):
    # the map is NOT wrapped in a bordered card: the screen carries no
    # `urcode.view` block and no card header. Still an
    # object (its own labelled element), just not boxed.
    _map_ran(tmp_path, export=True)
    html = _page(_portal(tmp_path, urcode_root="map-out"))
    screen = html.split('<section data-screen="urcode">')[1].split(
        '<section data-screen="')[0]
    assert 'data-panel="urcode.view"' not in screen   # no view card
    assert "The map, right here" not in screen        # nor its header
    # the iframe is never rendered, whatever the root holds; a
    # fragmentless root renders no view element at all
    assert "<iframe" not in screen
    # the run-facts block is absent on a healthy run — see
    # test_the_run_facts_block_is_gone_unless_the_scan_is_torn


def test_the_run_facts_block_is_gone_unless_the_scan_is_torn(tmp_path):
    # The repo path, the run-folder path and a sentence about what the
    # map writes tell the reader nothing; the hero sub already names the
    # run. The block is absent on a healthy run and survives ONLY as the
    # torn-scan alarm (a map that ran and wrote a broken scan.json IS an
    # alarm).
    _map_ran(tmp_path, export=True)
    html = _page(_portal(tmp_path, urcode_root="map-out"))
    screen = html.split('<section data-screen="urcode">')[1].split(
        '<section data-screen="')[0]
    assert 'data-panel="urcode.run"' not in screen
    assert "repository:" not in screen
    assert "run folder:" not in screen
    assert "reads only what the map box writes" not in screen
    # the torn-scan case still alarms, in the block, unhideable
    _map_ran(tmp_path, torn=True, stamp="20260906T235900Z")
    html2 = _page(_portal(tmp_path, urcode_root="map-out"))
    screen2 = html2.split('<section data-screen="urcode">')[1].split(
        '<section data-screen="')[0]
    assert 'data-panel="urcode.run"' in screen2
    assert "cp-alarm" in screen2 and "scan.json" in text_of(screen2)


# The UrCode screen keeps the reader on the page:


def test_the_screen_never_navigates_away_and_the_iframe_stays_dead(
        tmp_path):
    # nothing on the UrCode screen opens a new tab, frames a page, or
    # navigates away, and the shell script carries no frame handler.
    _map_ran(tmp_path, export=True)
    html = _page(_portal(tmp_path, urcode_root="map-out"))
    screen = html.split('<section data-screen="urcode">')[1].split(
        '<section data-screen="')[0]
    assert 'target="_blank"' not in screen
    assert "<iframe" not in screen
    import ambitgraph.shell as shell_mod
    assert "cp-urcode-frame" not in shell_mod._SHELL_JS  # no frame handler


def test_only_a_run_named_folder_counts_and_the_newest_wins_by_name(tmp_path):
    # a folder NOT named run-<UTC>Z carrying
    # a scan.json is not a run; a badly stamped name is not a run either
    out = _map_ran(tmp_path, stamp="20260830T054849Z")
    for stray in ("notes", "run-2026-bad", "RUN-20260831T000000Z"):
        (out / stray).mkdir()
        (out / stray / "scan.json").write_text("{}", encoding="utf-8")
    html = _page(_portal(tmp_path, urcode_root="map-out"))
    text = text_of(html.split('<section data-screen="urcode">')[1].split(
        '<section data-screen="')[0])
    assert "run-20260830T054849Z" in text
    for stray in ("notes", "run-2026-bad", "RUN-20260831T000000Z"):
        assert stray not in text


@pytest.mark.parametrize("bad", [5, "", None, ["map-out"]])
def test_urcode_root_must_be_a_non_empty_string(tmp_path, bad):
    with pytest.raises(PortalError, match="urcode_root must be"):
        _portal(tmp_path, urcode_root=bad)


def test_a_missing_urcode_root_is_no_tab_and_no_alarm(tmp_path):
    html = _page(_portal(tmp_path, urcode_root="nowhere"))
    # section-tag form: the shell CSS carries the selector text
    # section[data-screen="urcode"] on every page
    assert 'data-nav="urcode"' not in html
    assert '<section data-screen="urcode"' not in html


# the live-link vocabulary renders nowhere on the urcode screen, whether
# or not a serve record sits in the root.


def test_the_live_sentence_is_gone_with_the_door(tmp_path):
    # no word of a live-map link renders, with or without a serve record
    # in the root
    out = _map_ran(tmp_path, export=True)
    (out / "serve.json").write_text(json.dumps({"v": 1, "port": 8765}),
                                    encoding="utf-8")
    html = _page(_portal(tmp_path, urcode_root="map-out"))
    text = text_of(html.split('<section data-screen="urcode">')[1].split(
        '<section data-screen="')[0])
    for dead in ("stopped or moved since", "was serving", "running map",
                 "live map"):
        assert dead not in text
