"""The action-items config key and route: the current name, and the earlier one still honoured.

A portal config names the action-items list file with `action_items_file`. A config written with the
earlier key name still loads; a config that spells the setting both ways refuses, naming both; every other
refusal names the current key. The list's screen answers `#/action-items`, and the earlier route redirects
there through the router's redirect table.
"""
import json
import re

import pytest

from ambitgraph.portal import PortalError, load_portal
from ambitgraph.action_items import read_action_items
from ambitgraph.shell import build_shell

from test_shell import run_fixture

FEED_BLOCK = {"kind": "feed", "id": "queue", "path": "queue.json", "label": "Team queue",
              "tiles": [{"label": "waiting on you", "field": "open"}]}

EARLIER_KEYS = ("secretary_file",)


def _load(tmp_path, config: dict):
    """Write a portal config into tmp_path and load it through the real loader.

    @param tmp_path: the test's own folder (pathlib.Path)
    @param config: the portal.json body (dict)
    @return: the loaded portal (ambitgraph.portal.PortalConfig)
    @raises PortalError: when the config is refused
    """
    path = tmp_path / "portal.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    return load_portal(path)


def _list_page(tmp_path):
    """Build the page over a config that declares the list file under its current key, one item NEEDED.

    @param tmp_path: the test's own folder (pathlib.Path)
    @return: the built page (str)
    """
    (tmp_path / "LIST.md").write_text("## 1. NEEDED — Rotate the deploy key\n\nIt expires on Friday.\n",
                                      encoding="utf-8")
    portal = _load(tmp_path, {"v": 1, "action_items_file": "LIST.md"})
    return build_shell([run_fixture()], None, [], [], portal=portal, action_items=read_action_items(portal))


@pytest.mark.parametrize("key", ["action_items_file", "secretary_file"])
def test_the_list_file_loads_under_either_key(tmp_path, key):
    assert _load(tmp_path, {"v": 1, key: "LIST.md"}).action_items_file == "LIST.md"


@pytest.mark.parametrize("current, earlier, value", [
    ("action_items_file", "secretary_file", "LIST.md"),
])
def test_one_setting_spelled_both_ways_refuses_naming_both(tmp_path, current, earlier, value):
    with pytest.raises(PortalError) as refused:
        _load(tmp_path, {"v": 1, "blocks": [FEED_BLOCK], current: value, earlier: value})
    message = str(refused.value)
    assert current in message and earlier in message, message
    assert "same setting" in message, message


@pytest.mark.parametrize("config, current, refusal", [
    ({"v": 1, "action_items_file": ""}, "action_items_file", "must be a non-empty string"),
    ({"v": 1, "secretary_file": ""}, "action_items_file", "must be a non-empty string"),
])
def test_a_refused_value_names_the_current_key_under_either_spelling(tmp_path, config, current, refusal):
    with pytest.raises(PortalError) as refused:
        _load(tmp_path, config)
    message = str(refused.value)
    assert refusal in message and current in message, message
    # the earlier names appear in a refusal only when a file spells one setting both ways
    assert not any(earlier in message for earlier in EARLIER_KEYS), message


def test_the_list_screen_answers_its_route(tmp_path):
    html = _list_page(tmp_path)
    assert '<a href="#/action-items" data-nav="action-items"' in html
    assert '<section data-screen="action-items"' in html
    assert "CP_OPEN_FIRST = '#/action-items'" in html


def test_the_earlier_route_redirects_to_the_list_screen(tmp_path):
    html = _list_page(tmp_path)
    # the router's redirect table as the page ships it
    table = re.search(r"var LEGACY_ROUTES = \{(.*?)\};", html, re.S).group(1)
    assert "'secretary': 'action-items'" in table, table
    # the earlier name is that one redirect's key and nothing else in the table
    assert table.count("secretary") == 1, table
