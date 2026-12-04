"""The Action items tab: what needs the principal is ALWAYS the first thing
the page shows, numbered, with
long guides written for someone with zero context.

The contract: a declared `action_items_file` names the items file — a
"Last updated:" line, optional unnumbered sections before the items, then
"## N. NEEDED — title" / "## N. OPTIONAL — title" sections each carrying the
seven-part guide, and "## Done" at the bottom (finished items move under it).
The shell: a rail tab named Action items rendering that file — items in order,
NEEDED before OPTIONAL, every guide FULLY VISIBLE (never folded: nothing
needs a click to read), Done at the bottom, the stamp shown; when at least
one NEEDED item is open the page OPENS on the Action items tab; with nothing
open the tab still exists and says so plainly and the page opens where it
did; the red "Action items" block on the principal's own page points at the
tab with the COUNT only — the guides live in one place. Absent is not false: a
missing file is "no list yet", never an alarm; a malformed file is the one
alarm. The owner's own page, not a shared package.
"""
import json
import re

import pytest

from ambitgraph.portal import PortalError, load_portal
from ambitgraph.shell import build_shell

from test_shell import run_fixture
from _shell_page_helpers import panel_markup as block, text_of

FILE = """# WAITING FOR THE OWNER — the only list that matters

Owner: the list's writer.

Last updated: 2030-01-15 10:4x (machine clock)

## RIGHT NOW: TWO THINGS NEED YOU. About three minutes in total.

**1 — make a token** · **2 — approve an invoice**. Item 3 is optional.

---

## 1. NEEDED — Create a Crateshelf "API token" so the release can be published (about 3 minutes)

**What this is, from zero.** Crateshelf is the public website where Python programs are published.

**THE STEPS.**
1. Open the **Lantern** browser and go to `https://crates.example.org`.
2. Click **Account settings** → **Add API token**.

**VERIFY.** Exactly one line, starting with `shelf-`.

---

## 2. NEEDED — Approve the supplier's invoice (about 10 seconds)

**What this is, from zero.** The supplier waits for a yes before shipping.

- **Way A:** type `approved` in the billing thread.
- **Way B:** reply to the supplier's email.

---

## 3. OPTIONAL — archive the shared drive's old folders

**What this is, from zero.** Nothing about the release depends on this.

---

## Done

## 0. NEEDED — Raise the build service spending limit (done 2030-01-14)

It was raised; the builds run again.
"""


def _portal(tmp_path, **top):
    cfg = {"v": 1}
    cfg.update(top)
    p = tmp_path / "portal.json"
    p.write_text(json.dumps(cfg), encoding="utf-8")
    return load_portal(p)


def _page(tmp_path, text=FILE, declare=True, missing=False):
    from ambitgraph.action_items import read_action_items
    if text is not None and not missing:
        (tmp_path / "WAITING.md").write_text(text, encoding="utf-8")
    cfg = _portal(tmp_path, **({"action_items_file": "WAITING.md"} if declare else {}))
    return build_shell([run_fixture()], None, [], [], portal=cfg,
                       action_items=read_action_items(cfg))


def _screen(html):
    return html.split('<section data-screen="action-items"')[1].split(
        '<section data-screen="')[0]


def _rail(html):
    return html.split('<nav class="cp-tb-rail"')[1].split("</nav>")[0]


# --- the tab and its content -----------------------------------------------

def test_the_action_items_tab_renders_every_open_item_with_its_guide_fully_visible(
        tmp_path):
    html = _page(tmp_path)
    rail = _rail(html)
    assert 'data-nav="action-items"' in rail
    assert '<span class="cp-tb-lbl">Action items</span>' in rail
    scr = _screen(html)
    text = text_of(scr)
    # in order, NEEDED before OPTIONAL, then Done
    i1 = text.index("1. NEEDED")
    i2 = text.index("2. NEEDED")
    i3 = text.index("3. OPTIONAL")
    idone = text.index("Done")
    assert i1 < i2 < i3 < idone
    # every guide fully visible: its steps are on the page, never folded
    assert "Open the Lantern browser" in text and "Way A" in text
    open_part = scr[:scr.index('data-panel="action-items.done"')]
    assert "<details" not in open_part
    assert "Last updated: 2030-01-15 10:4x" in text
    assert "RIGHT NOW" in text and text.index("RIGHT NOW") < i1


def test_the_page_opens_on_the_action_items_tab_when_something_needed_is_open(
        tmp_path):
    html = _page(tmp_path)
    assert '<section data-screen="action-items" class="on">' in html
    assert '<section data-screen="overview" class="on">' not in html
    assert "CP_OPEN_FIRST = '#/action-items'" in html  # the router's default


def test_with_nothing_open_the_page_opens_where_it_did_and_the_tab_says_so(
        tmp_path):
    quiet = FILE.replace("## 1. NEEDED", "## 1. OPTIONAL").replace(
        "## 2. NEEDED", "## 2. OPTIONAL")
    html = _page(tmp_path, text=quiet)
    assert '<section data-screen="overview" class="on">' in html
    assert '<section data-screen="action-items" class="on">' not in html
    assert 'data-nav="action-items"' in _rail(html)
    text = text_of(_screen(html))
    assert "nothing needs you" in text.lower()
    assert "3 optional" in text.lower()
    assert "CP_OPEN_FIRST = '#/action-items'" not in html


def test_done_items_sit_at_the_bottom_folded(tmp_path):
    scr = _screen(_page(tmp_path))
    done = scr.split('data-panel="action-items.done"')[1]
    assert "spending limit" in text_of(done)
    assert "<details" in done                       # done may fold


def test_the_tab_is_first_in_the_rail(tmp_path):
    rail = _rail(_page(tmp_path))
    assert rail.index('data-nav="action-items"') < rail.index('data-nav="overview"')


def test_the_hero_carries_the_counts_and_the_stamp(tmp_path):
    scr = _screen(_page(tmp_path))
    hero = text_of(scr[:scr.index("</header>")])
    assert "2 needed" in hero and "1 optional" in hero and "1 done" in hero
    assert "2030-01-15 10:4x" in hero


# --- rendering the guide safely ---------------------------------------------

def test_the_guide_markdown_is_rendered_safely(tmp_path):
    hostile = FILE.replace("Crateshelf is the public website",
                           "<script>alert(1)</script> & Crateshelf is the public website")
    scr = _screen(_page(tmp_path, text=hostile))
    assert "<script>alert(1)" not in scr
    assert "&lt;script&gt;alert(1)&lt;/script&gt; &amp; Crateshelf" in scr
    assert "<b>Lantern</b>" in scr                      # **bold** -> <b>
    assert "<code>https://crates.example.org</code>" in scr    # `code` -> <code>
    assert "<ol>" in scr and "<ul>" in scr           # 1. / - lists
    assert "<hr" in scr


def test_single_asterisk_italics_render_as_italics(tmp_path):
    # a list may write every step's "why" as *(...)* — it printed raw
    italic = FILE.replace("2. Click **Account settings**",
                          "2. Click **Account settings** *(Tokens live there.)*")
    italic = italic.replace("**THE STEPS.**", "**THE STEPS.** Cost: 2 * 3 * 4.")
    scr = _screen(_page(tmp_path, text=italic))
    assert "<i>(Tokens live there.)</i>" in scr
    assert "*(Tokens live there.)*" not in scr
    assert "2 * 3 * 4" in text_of(scr)                 # a lone star is a star


def test_a_bold_span_wrapped_across_two_lines_renders_as_one_bold(tmp_path):
    # a list may wrap at ~72 columns; a **bold** that crosses the wrap
    # printed its stars — the paragraph is one text, not a list of lines
    wrapped = FILE.replace(
        "**1 — make a token** · **2 — approve an invoice**. Item 3 is optional.",
        "**1 — make a token** · **2 — approve the invoice the\nsupplier sent**. "
        "Item 3 is optional.")
    scr = _screen(_page(tmp_path, text=wrapped))
    assert "<b>2 — approve the invoice the supplier sent</b>" in scr
    assert "**" not in text_of(scr)


def test_a_fenced_code_block_renders_as_a_copy_block_with_its_lines_kept(
        tmp_path):
    # the guides put every command in its own copy block (three backticks);
    # joining the lines would leave stray backticks on the page
    fenced = FILE.replace(
        "**VERIFY.** Exactly one line, starting with `shelf-`.",
        "**VERIFY.** Run:\n\n```\ncd \"C:\\x\"\npython -m **y** --by OWNER\n```\n"
        "\nThat is it.")
    scr = _screen(_page(tmp_path, text=fenced))
    assert ('<pre><code>cd &quot;C:\\x&quot;\npython -m **y** --by OWNER'
            '</code></pre>') in scr                  # verbatim, no inline shapes
    assert "``" not in text_of(scr)
    assert "That is it." in text_of(scr)


DONE_AS_SUBHEADINGS = FILE.replace(
    "## 0. NEEDED — Raise the build service spending limit (done 2030-01-14)\n"
    "\nIt was raised; the builds run again.\n",
    "Everything under here is finished; each says how to undo it.\n\n"
    "### 3. ✔ DONE 2030-01-15 — the shared drive's old folders are archived\n\n"
    "They were archived; to reverse it, restore them from the archive.\n")


def test_a_done_item_written_as_a_sub_heading_is_counted_and_shown(tmp_path):
    # the list's writer files finished items as "### N. ✔ DONE <date> — title"
    # under "## Done"; they must still be counted and shown
    html = _page(tmp_path, text=DONE_AS_SUBHEADINGS)
    scr = _screen(html)
    hero = text_of(scr[:scr.index("</header>")])
    assert "1 done" in hero
    done = text_of(scr.split('data-panel="action-items.done"')[1])
    assert "3. ✔ DONE 2030-01-15 — the shared drive's old folders are archived" in done
    assert "They were archived" in done


def test_prose_written_directly_under_done_is_shown_not_dropped(tmp_path):
    # the writer's words never vanish because they sit between headings
    scr = _screen(_page(tmp_path, text=DONE_AS_SUBHEADINGS))
    done = text_of(scr.split('data-panel="action-items.done"')[1])
    assert "Everything under here is finished" in done


# --- absence and damage ----------------------------------------------------

def test_no_file_declared_means_no_tab_and_no_alarm(tmp_path):
    html = _page(tmp_path, declare=False)
    assert 'data-nav="action-items"' not in _rail(html)
    assert 'data-screen="action-items"' not in html


def test_a_missing_file_is_no_list_yet_never_an_alarm(tmp_path):
    html = _page(tmp_path, missing=True)
    assert 'data-nav="action-items"' in _rail(html)
    scr = _screen(html)
    assert "no list yet" in text_of(scr).lower()
    assert "cp-alarm" not in scr
    assert '<section data-screen="overview" class="on">' in html


def test_a_malformed_file_is_the_one_alarm(tmp_path):
    html = _page(tmp_path, text="just some prose without any heading\n")
    scr = _screen(html)
    assert "cp-alarm" in scr
    assert "could not be read as the list" in text_of(scr)


@pytest.mark.parametrize("bad", [5, "", None, ["x"]])
def test_action_items_file_must_be_a_non_empty_string(tmp_path, bad):
    with pytest.raises(PortalError, match="action_items_file must be"):
        _portal(tmp_path, action_items_file=bad)


# --- anatomy, odd markdown and the absent or malformed list ----------------

def _action_items_nodes(html):
    from test_shell_objects import parse_tree, _find_all
    return [s for s in _find_all(parse_tree(html), "section", "data-screen")
            if s.attrs.get("data-screen") == "action-items"]


@pytest.mark.parametrize("state", ["open", "quiet", "missing", "malformed"])
def test_the_action_items_screen_is_one_header_then_only_blocks(tmp_path, state):
    # the object law every other screen keeps: nothing textual is ever a
    # direct child of a screen — the stamp line floated after the last block
    from test_shell_objects import _assert_hero_then_blocks
    if state == "open":
        html = _page(tmp_path)
    elif state == "quiet":
        html = _page(tmp_path, text=FILE.replace("## 1. NEEDED", "## 1. OPTIONAL")
                     .replace("## 2. NEEDED", "## 2. OPTIONAL"))
    elif state == "missing":
        html = _page(tmp_path, missing=True)
    else:
        html = _page(tmp_path, text="just some prose without any heading\n")
    nodes = _action_items_nodes(html)
    assert len(nodes) == 1
    _assert_hero_then_blocks(nodes)


ONLY_DONE = "Last updated: 2030-01-16\n\n## Done\n\n## 0. NEEDED — Renew the certificate\n\nIt was renewed.\n"


@pytest.mark.parametrize("state, expected", [
    ("open", None),
    ("only done", ["action-items.list", "action-items.done"]),
    ("missing", ["action-items.list"]),
    ("malformed", ["action-items.list"]),
])
def test_every_panel_key_on_the_screen_starts_with_the_screens_name(tmp_path, state, expected):
    # the Panel Bar hides and restores a panel by its key; every key on this
    # screen starts with the screen's own name, whatever state the list is in
    if state == "open":
        html = _page(tmp_path)
    elif state == "only done":
        html = _page(tmp_path, text=ONLY_DONE)
    elif state == "missing":
        html = _page(tmp_path, missing=True)
    else:
        html = _page(tmp_path, text="just some prose without any heading\n")
    keys = re.findall(r'data-panel="([^"]+)"', _screen(html))
    assert keys, "no panel found on the screen: the probe is broken, not green"
    assert all(key.startswith("action-items.") for key in keys), keys
    # nothing to show, an absent file and a damaged one each render the one list
    # panel; a file that was read adds its Done panel after it
    if expected is not None:
        assert keys == expected, keys


def test_stars_inside_a_code_span_are_kept_verbatim(tmp_path):
    # a copy-paste command with a glob lost its asterisks to the italic pass
    starred = FILE.replace("**VERIFY.** Exactly one line, starting with `shelf-`.",
                           "**VERIFY.** Run `ls *.py **/x.md` and `a * b`.")
    scr = _screen(_page(tmp_path, text=starred))
    assert "<code>ls *.py **/x.md</code>" in scr
    assert "<code>a * b</code>" in scr
    assert "<i>" not in scr.split('data-panel="action-items.item.1"')[1].split(
        'data-panel="action-items.item.2"')[0]


def test_a_second_done_heading_loses_nothing(tmp_path):
    # nothing under Done is dropped — a second "## Done" restarted the note
    twice = DONE_AS_SUBHEADINGS + "\n## Done — older\n\nThe older note stays too.\n"
    scr = _screen(_page(tmp_path, text=twice))
    done = text_of(scr.split('data-panel="action-items.done"')[1])
    assert "Everything under here is finished" in done
    assert "The older note stays too" in done


def test_each_intro_section_gets_its_own_block_key(tmp_path):
    # two intro sections shared data-panel="action-items.intro" — one hide
    # toggle moved both; every repeated block on this page carries its own key
    two = FILE.replace("---\n\n## 1. NEEDED",
                       "## ALSO: a second word before the list\n\nSecond intro.\n\n"
                       "---\n\n## 1. NEEDED", 1)
    scr = _screen(_page(tmp_path, text=two))
    assert 'data-panel="action-items.intro.1"' in scr
    assert 'data-panel="action-items.intro.2"' in scr
    assert scr.count('data-panel="action-items.intro') == 2


def test_a_bare_heading_marker_neither_crashes_nor_hides_the_items(tmp_path):
    # a line that is exactly "## " raised inside the reader; the never-raises
    # net turned it into the one alarm — hiding two perfectly readable items
    bare = FILE.replace("## 1. NEEDED", "## \n\nan untitled note\n\n## 1. NEEDED", 1)
    html = _page(tmp_path, text=bare)
    scr = _screen(html)
    assert "cp-alarm" not in scr
    assert 'data-panel="action-items.item.1"' in scr
    assert 'data-panel="action-items.item.2"' in scr
    assert "an untitled note" in text_of(scr)
    assert "CP_OPEN_FIRST = '#/action-items'" in html


def test_needed_renders_before_optional_whatever_the_numbering(tmp_path):
    swapped = FILE.replace("## 1. NEEDED", "## 1. OPTIONAL").replace(
        "## 3. OPTIONAL", "## 3. NEEDED")
    text = text_of(_screen(_page(tmp_path, text=swapped)))
    assert text.index("3. NEEDED") < text.index("1. OPTIONAL")


def test_the_tab_is_the_first_entry_of_the_rail(tmp_path):
    rail = _rail(_page(tmp_path))
    assert re.search(r'data-nav="([^"]+)"', rail).group(1) == "action-items"


# --- hostile input to the guide renderer and to the reader that feeds it ----

def test_a_nul_byte_in_the_file_can_neither_crash_the_build_nor_forge_a_code_span(
        tmp_path):
    # the code-span lift marks spans with NUL-digit-NUL; a NUL in the source
    # (which the lenient decode keeps) must not index past the lifted spans
    # and kill the whole cockpit build — or, with a real span before it,
    # duplicate that span
    from ambitgraph.action_items import render_guide
    out = render_guide("before \x000\x00 after")
    assert isinstance(out, str) and "after" in out and "<code>" not in out
    out2 = render_guide("`a` then \x000\x00")
    assert out2.count("<code>") == 1
    hostile = FILE.replace("Crateshelf is the public website",
                           "Crateshelf \x000\x00 is the public website")
    html = _page(tmp_path, text=hostile)             # the page still builds
    assert 'data-panel="action-items.item.1"' in _screen(html)


def test_a_fence_never_closed_still_shows_every_line_it_collected(tmp_path):
    # a box crashing mid-write, a truncated paste: the lines inside an open
    # fence must not vanish without a trace — nothing under a guide is dropped
    from ambitgraph.action_items import render_guide
    out = render_guide("Run this:\n\n```\ncd C:\\x\npython -m y --by OWNER\n")
    assert "<p>Run this:</p>" in out
    assert "<pre><code>cd C:\\x\npython -m y --by OWNER</code></pre>" in out
    assert render_guide("```\nsecret line\n") == "<pre><code>secret line</code></pre>"


def test_a_heading_inside_a_copy_block_is_part_of_the_guide_not_a_new_section(
        tmp_path):
    # the renderer reads a fence as verbatim; the reader that feeds it must
    # read the file with the SAME grammar — a "## " line inside a copy block
    # (paste this at the top of README.md) must not split the item and file
    # its tail under Done
    fenced = FILE.replace(
        "**VERIFY.** Exactly one line, starting with `shelf-`.",
        "Paste this at the top of README.md:\n\n```\n## Done\n## 9. NEEDED — not an item\n"
        "text\n```\n\n**VERIFY.** Exactly one line, starting with `shelf-`.")
    from ambitgraph.action_items import _parse
    p = _parse(fenced)
    assert [r["n"] for r in p["needed"]] == [1, 2]
    assert [r["n"] for r in p["optional"]] == [3]
    assert [r["n"] for r in p["done"]] == [0]
    assert "## 9. NEEDED" in p["needed"][0]["body"]
    scr = _screen(_page(tmp_path, text=fenced))
    item1 = scr.split('data-panel="action-items.item.1"')[1].split(
        'data-panel="action-items.item.2"')[0]
    assert "<pre><code>## Done\n## 9. NEEDED — not an item\ntext</code></pre>" in item1
    assert "Exactly one line" in text_of(item1)


# --- the router's default route --------------------------------------------

def test_the_default_route_names_home_with_a_slash(tmp_path):
    # the router's cpDefaultHash() must return '#/home'; '#\\home' is not a
    # route at all
    html = _page(tmp_path, declare=False)
    assert "'#/home'" in html and "'#\\home'" not in html
