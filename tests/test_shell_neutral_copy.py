"""The shell's visible copy names no internal role of the team that builds it.

A stranger who installs the package reads every tab, hero, crumb, block
title, alarm and error the page can show; none of it may address the reader
by an internal role or point at one. Identifiers, routes, data keys and config
keys are outside this test: only the words a reader sees are pinned here.

The list data are neutral and carry no such word, so a hit can only come
from the shell's own copy; each case first proves the surface it pins
rendered.
"""
import json
import re
from html.parser import HTMLParser

import pytest

from ambitgraph.portal import PortalError, load_portal
from ambitgraph.action_items import read_action_items
from ambitgraph.shell import build_shell

from test_shell import run_fixture

# either word at the start of a word, any case — "FileNotFoundError" is no hit
TEAM_WORDS = re.compile(r"(?i)\b(secretary|founder)")

# attributes a browser shows to a reader as a tooltip, a label or alt text
VISIBLE_ATTRIBUTES = {"title", "aria-label", "alt", "placeholder"}

OPEN_LIST = """Last updated: 2026-10-01 09:00 (machine clock)

## 1. NEEDED — Rotate the deploy key

**What this is.** The deploy key expires on Friday.

## 2. OPTIONAL — Tidy the release notes

**What this is.** Nothing depends on it.

## Done

## 0. NEEDED — Renew the certificate

It was renewed.
"""

class _VisibleText(HTMLParser):
    """Collects the text a reader sees: character data outside script and style, plus shown attributes."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self._inside_code_block = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._inside_code_block += 1
        # a tooltip, an accessible label and alt text are read like text
        self.parts.extend(value for name, value in attrs
                          if name in VISIBLE_ATTRIBUTES and value)

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self._inside_code_block:
            self._inside_code_block -= 1

    def handle_data(self, data):
        if not self._inside_code_block:
            self.parts.append(data)


def visible_text(html: str) -> str:
    """The page's reader-visible text, whitespace collapsed.

    @param html: a built page or a fragment of one (str)
    @return: every visible text run and shown attribute value, joined by single spaces (str)
    """
    reader = _VisibleText()
    reader.feed(html)
    reader.close()
    return " ".join(" ".join(reader.parts).split())


def team_words(html: str) -> list:
    """Every visible occurrence of a team word, with a little context for the failure message.

    @param html: a built page (str)
    @return: one "…context…" string per hit, empty when the page is clean (list of str)
    """
    text = visible_text(html)
    # 40 characters either side of each hit, enough to locate it on the page
    return [text[max(0, m.start() - 40):m.end() + 40]
            for m in TEAM_WORDS.finditer(text)]


def _portal(tmp_path, config: dict):
    """Write a portal config into tmp_path and load it through the real loader.

    @param tmp_path: the test's own folder (pathlib.Path)
    @param config: the portal.json body (dict)
    @return: the loaded portal (ambitgraph.portal.Portal)
    @raises PortalError: when the config is refused
    """
    path = tmp_path / "portal.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    return load_portal(path)


def _list_page(tmp_path, list_text):
    """Build the page with the waiting list declared.

    @param tmp_path: the test's own folder (pathlib.Path)
    @param list_text: the list file's text, or None to leave the file unwritten (str | None)
    @return: the built page (str)
    """
    if list_text is not None:
        (tmp_path / "LIST.md").write_text(list_text, encoding="utf-8")
    portal = _portal(tmp_path, {"v": 1, "action_items_file": "LIST.md"})
    return build_shell([run_fixture()], None, [], [], portal=portal,
                       action_items=read_action_items(portal))


def test_the_visible_text_reader_sees_text_and_shown_attributes_never_code():
    page = ('<b>Secretary</b><span title="Founder note"></span>'
            '<script>var founder = 1;</script><style>.secretary{}</style>'
            '<!-- founder -->')
    assert visible_text(page) == "Secretary Founder note"
    assert len(team_words(page)) == 2


@pytest.mark.parametrize("state, list_text, rendered", [
    ("open", OPEN_LIST, "1 needed"),
    ("nothing open", OPEN_LIST.replace("## 1. NEEDED", "## 1. OPTIONAL"),
     "Nothing needs you right now"),
    ("missing", None, "No list yet"),
    ("malformed", "just some prose without any heading\n",
     "could not be read as the list"),
])
def test_the_waiting_list_tab_names_no_team_role(
        tmp_path, state, list_text, rendered):
    html = _list_page(tmp_path, list_text)
    assert '<section data-screen="action-items"' in html, state
    assert rendered in visible_text(html), state
    assert team_words(html) == [], state


def test_the_tab_carries_one_name(tmp_path):
    html = _list_page(tmp_path, OPEN_LIST)
    rail = html.split('<nav class="cp-tb-rail"')[1].split("</nav>")[0]
    # the label span of the rail link whose route is the list's screen
    rail_label = re.search(r'data-nav="action-items"[^>]*>.*?'
                           r'<span class="cp-tb-lbl">(.*?)</span>', rail, re.S).group(1)
    # the list's screen, which opens first (class="on") while an item is NEEDED
    screen = html.split('<section data-screen="action-items"')[1].split(
        '<section data-screen="')[0]
    hero_title = re.search(r'<h1 class="cp-hero__title">(.*?)</h1>', screen).group(1)
    crumb = re.search(r'<div class="cp-hero__dir">(.*?)</div>', screen).group(1)
    # the crumb reads "root ▸ name"; its tail is the name
    crumb_tail = crumb.split("▸")[-1].strip()
    names = {rail_label, hero_title, crumb_tail}
    assert len(names) == 1, names
    assert names != {""}


def test_the_chat_prompt_names_the_product_once():
    html = build_shell([run_fixture()], None, [], [])
    scripts = "".join(re.findall(r"<script[^>]*>(.*?)</script>", html, re.S))
    # adjacent JavaScript string literals joined, as the browser concatenates them
    joined = re.sub(r"'\s*\+\s*'", "", scripts)
    assert "AmbitGraph AmbitGraph" not in joined
    assert ("I am looking at AmbitGraph (a scan viewer that never writes), screen in view: "
            in joined)


def test_a_refused_list_path_names_its_key_and_no_team_role(tmp_path):
    with pytest.raises(PortalError) as refused:
        _portal(tmp_path, {"v": 1, "action_items_file": ""})
    message = str(refused.value)
    assert "action_items_file" in message
    # the config key is what the user types, so only the rest of the message is pinned
    assert not TEAM_WORDS.search(message.replace("action_items_file", "")), message


def test_a_refused_feed_key_names_its_key_and_no_team_role(tmp_path):
    with pytest.raises(PortalError) as refused:
        _portal(tmp_path, {"v": 1, "action_items_feed": "absent"})
    message = str(refused.value)
    assert "action_items_feed" in message
    # the config key is what the user types, so only the rest of the message is pinned
    assert not TEAM_WORDS.search(message.replace("action_items_feed", "")), message
