"""The Manager screen's PROMPTS block holds
standing, copy-ready prompts the owner pastes into a new chat window,
DATA-DRIVEN — the portal declares each prompt FILE explicitly (the
canonical texts live where their owner keeps them; the owner
edits the file, this box renders it). An entry is {"path": <file>,
"about": <optional lead-in>}: a .txt file's whole content is the
copyable body; a .md file's copyable body is its FIRST fenced code
block (a prompt document may carry prose that explains ownership — the
reader must never paste the versioning notes).

The reader NEVER RAISES; no declared prompts leaves the page without
the block;
a declared file that is missing/unreadable/empty, or a .md with no
fenced block, is said on the screen in words (ship what ran; a silent
skip is the quietest failure). The copyable <pre> carries the body
BYTE-EXACT after HTML escaping.
"""
import json
from pathlib import Path

import pytest

from ambitgraph.prompts import read_prompts
from ambitgraph.shell import build_shell

from test_shell import run_fixture
from _shell_page_helpers import text_of


class _Portal:
    def __init__(self, entries, path):
        self.prompts = entries
        self.path = path


LEAD = "Paste this into any new chat window to wake it."


def _md(tmp_path, name="wake-prompt.md"):
    p = tmp_path / name
    p.write_text(
        "# THE WAKE PROMPT\n\nOwner prose: versioning notes the founder "
        "must never paste.\n\n## The block\n\n```\nstep one: read the "
        "roster.\nhold empty <context> until seated.\n```\n",
        encoding="utf-8")
    return p


def _txt(tmp_path, name="hand-back.txt"):
    p = tmp_path / name
    p.write_text("release the machine by name.\n", encoding="utf-8")
    return p


def test_reader_md_body_is_the_first_fenced_block_only(tmp_path):
    p = _md(tmp_path)
    r = read_prompts(_Portal([{"path": str(p), "about": LEAD}],
                             tmp_path / "portal.json"))
    assert r["declared"] is True
    (item,) = r["prompts"]
    assert item["title"] == "Wake prompt"
    assert item["about"] == LEAD
    assert item["text"] == ("step one: read the roster.\nhold empty "
                            "<context> until seated.\n")
    assert "versioning notes" not in item["text"]


def test_reader_txt_body_is_the_whole_file(tmp_path):
    p = _txt(tmp_path)
    r = read_prompts(_Portal([{"path": str(p)}], tmp_path / "portal.json"))
    (item,) = r["prompts"]
    assert item["text"] == "release the machine by name.\n"
    assert item["about"] is None
    assert item["title"] == "Hand back"


def test_reader_without_the_key_is_undeclared_and_never_raises():
    r = read_prompts(None)
    assert r["declared"] is False and r["prompts"] == []


def test_reader_names_a_missing_file_in_words(tmp_path):
    r = read_prompts(_Portal([{"path": str(tmp_path / "gone.md")}],
                             tmp_path / "portal.json"))
    (item,) = r["prompts"]
    assert item["name"] == "gone"
    assert "not found" in item["error"]


def test_reader_names_a_fenceless_md_in_words(tmp_path):
    p = tmp_path / "bare.md"
    p.write_text("# just prose, nothing to copy\n", encoding="utf-8")
    r = read_prompts(_Portal([{"path": str(p)}], tmp_path / "portal.json"))
    (item,) = r["prompts"]
    assert "fenced" in item["error"]
    assert item["error"].endswith("must fence the block the user pastes")


def test_reader_names_an_empty_body_in_words(tmp_path):
    p = tmp_path / "empty.txt"
    p.write_text("   \n", encoding="utf-8")
    r = read_prompts(_Portal([{"path": str(p)}], tmp_path / "portal.json"))
    (item,) = r["prompts"]
    assert "empty" in item["error"]


@pytest.mark.parametrize("bad", [
    "a-string", 5, {"path": ""}, {"path": 5}, {"about": "x"},
    [{"path": "x", "extra": 1}]])
def test_prompts_entries_must_be_path_dicts(tmp_path, bad):
    # a validation nobody pins can be dropped silently
    from ambitgraph.portal import PortalError, load_portal
    p = tmp_path / "portal.json"
    entries = bad if isinstance(bad, list) else [bad]
    p.write_text(json.dumps({"v": 1, "prompts": entries}),
                 encoding="utf-8")
    with pytest.raises(PortalError, match="prompts"):
        load_portal(p)


def _manager(html):
    return html.split('<section data-screen="manager">')[1].split(
        '<section data-screen="')[0]


def test_the_manager_screen_carries_the_prompts_block(tmp_path):
    p = _md(tmp_path)
    r = read_prompts(_Portal([{"path": str(p), "about": LEAD}],
                             tmp_path / "portal.json"))
    man = _manager(build_shell([run_fixture()], None, [], [], prompts=r))
    assert 'data-panel="manager.prompts"' in man
    assert "Wake prompt" in man
    assert LEAD in man
    pre = man.split('<pre class="cp-prompt"')[1].split("</pre>")[0]
    assert "hold empty &lt;context&gt; until seated." in pre
    assert "versioning notes" not in pre
    assert "cp-prompt-copy" in man
    # the placeholder's own block still stands under the real content
    assert 'data-panel="manager.later"' in man
    assert man.index('manager.prompts') < man.index('manager.later')


def test_no_declared_prompts_leaves_the_manager_screen_without_the_block():
    html = build_shell([run_fixture()], None, [], [],
                       prompts=read_prompts(None))
    # the chrome CSS/JS legitimately ship the class NAMES on every page;
    # the pin is that no block and no prompt BODY renders
    assert 'data-panel="manager.prompts"' not in html
    assert '<pre class="cp-prompt"' not in html


def test_a_broken_prompt_file_is_an_alarm_not_a_skip(tmp_path):
    r = read_prompts(_Portal([{"path": str(tmp_path / "gone.md")}],
                             tmp_path / "portal.json"))
    man = _manager(build_shell([run_fixture()], None, [], [], prompts=r))
    assert 'data-panel="manager.prompts"' in man
    assert "cp-alarm" in man
    assert "not found" in text_of(man)


def test_the_real_caller_threads_the_portal_key(tmp_path):
    # through build_cockpit_html with a real portal.json on disk — the
    # caller is the thing under test (the --summaries lesson)
    from ambitgraph.cli import build_cockpit_html
    runs = tmp_path / "runs"
    runs.mkdir()
    p = _md(tmp_path)
    portal = tmp_path / "portal.json"
    portal.write_text(json.dumps({
        "v": 1, "prompts": [{"path": str(p), "about": LEAD}]}),
        encoding="utf-8")
    # an empty canon root of its own: the page never reads the checkout's agent-instruction
    # or README files
    html, _runs, _events = build_cockpit_html(runs, repo_root=tmp_path / "canon",
                                              portal_path=portal)
    assert 'data-panel="manager.prompts"' in html
    assert "Wake prompt" in html
