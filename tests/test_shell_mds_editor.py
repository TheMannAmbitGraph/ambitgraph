"""The MDs reader/editor surface. Its data side is the #cp-mds-data island +
cpMdsData/cpMdsSaveEdit/cpMdsRevert/cpMdsExportBundle — this surface
calls that API and NEVER invents parallel state.

What this suite pins: cards expand IN PLACE (no navigation away, no back
links); the reader fills client-side from the
island via textContent (never innerHTML — hostile file text stays text);
editor copy is honest about WHERE an edit lives ("this browser only");
the control edge refuses at the surface too — locked and structured
assets render no editor at all.
"""
import subprocess

import jsexec
import pytest
from test_shell import shell_html
from test_shell_mds import _mds_block, mds_lib

from ambitgraph.shell import _SHELL_JS


EDITABLE = ("AGENTS.md", "README.md")
NOT_EDITABLE = ("run-a vocabulary", "budget.json")


def _card(block: str, name: str) -> str:
    """First rendering of the card (the person view; the type view repeats
    it — same emitter, so asserting on one is asserting on both)."""
    start = block.index(f'data-mds-card="{name}"')
    try:
        end = block.index("data-mds-card=", start + 1)
    except ValueError:
        end = len(block)
    return block[start:end]


# --- the reader: every card opens in place --------------------------------

def test_every_md_card_carries_reader_affordance_and_hidden_panel():
    block = _mds_block(shell_html(library=mds_lib()))
    for name in EDITABLE + NOT_EDITABLE:
        card = _card(block, name)
        assert f'data-mds-open="{name}"' in card, name
        assert "data-mds-panel" in card, name
        assert "data-mds-text" in card, name
        panel_idx = card.index("data-mds-panel")
        panel_tag = card[card.rindex("<", 0, panel_idx):
                         card.index(">", panel_idx)]
        assert "hidden" in panel_tag, name       # closed until opened


def test_reader_open_affordance_says_read_not_view_jargon():
    block = _mds_block(shell_html(library=mds_lib()))
    assert ">Read<" in block


# --- the control edge holds at the surface --------------------------------

def test_edit_affordance_follows_the_control_edge():
    block = _mds_block(shell_html(library=mds_lib()))
    for name in EDITABLE:
        assert f'data-mds-edit="{name}"' in block, name
    for name in NOT_EDITABLE:
        assert f'data-mds-edit="{name}"' not in block, name
        assert "data-mds-editor" not in _card(block, name), name


def test_structured_config_says_why_it_cannot_be_text_edited():
    # "may edit: customer" up top beside "not text-editable here" below
    # reads as a contradiction, so the note says WHERE the file is edited
    # instead of only where it is not.
    block = _mds_block(shell_html(library=mds_lib()))
    vocab = _card(block, "run-a vocabulary")
    assert "structured config" in vocab
    assert "edited in the scan config, not here" in vocab
    # budget keeps the lock line as its refusal
    budget = _card(block, "budget.json")
    assert "manager-set — immutable to the holder" in budget
    assert "structured config" not in budget     # the lock IS its reason


# --- the editor shell -----------------------------------------------------

def test_editor_shell_anatomy_and_honest_copy():
    block = _mds_block(shell_html(library=mds_lib()))
    card = _card(block, "AGENTS.md")
    assert "data-mds-ta" in card
    assert 'data-mds-save="AGENTS.md"' in card
    assert 'data-mds-undo="AGENTS.md"' in card
    # honest about WHERE the edit lives and what makes it real
    assert "Save to this browser" in block
    assert "Undo edit" in block
    assert "ambit mds apply" in block


def test_changed_badge_shell_hidden_server_side():
    block = _mds_block(shell_html(library=mds_lib()))
    for name in EDITABLE:
        card = _card(block, name)
        idx = card.index("data-mds-changed")
        tag = card[card.rindex("<", 0, idx):card.index(">", idx)]
        assert "hidden" in tag, name
    assert "edited in this browser" in block


# --- the export bar -------------------------------------------------------

def test_export_bar_sits_inside_the_block_above_the_pivots():
    block = _mds_block(shell_html(library=mds_lib()))
    assert "data-mds-export" in block
    idx = block.index("data-mds-export")
    tag = block[block.rindex("<", 0, idx):block.index(">", idx)]
    assert "disabled" in tag                      # nothing to export yet
    assert block.index("data-mds-export") < block.index("mds-pivotbar")
    assert "mds-edits.json" in block
    # no export bar at all when the library has no classified MDs
    empty = _mds_block(shell_html(library=[]))
    assert "data-mds-export" not in empty


# --- the JS: calls the dev API, no parallel state, no injection sinks -----

def _mds_ui_js() -> str:
    start = _SHELL_JS.index("MDs reader/editor surface")
    end = _SHELL_JS.index("var NAV = document.querySelectorAll")
    return _SHELL_JS[start:end]


def test_export_button_reads_the_same_before_and_after_the_script_starts():
    block = _mds_block(shell_html(library=mds_lib()))
    idx = block.index("data-mds-export")
    # the markup's label: the text between the button's opening and closing tags
    label = block[block.index(">", idx) + 1:block.index("</button>", idx)]
    assert label == "Nothing to export yet"
    # the script sets this same label at its start while no edit is stored
    assert "'" + label + "'" in _mds_ui_js()


def test_js_wires_through_the_dev_api_only():
    js = _mds_ui_js()
    for call in ("cpMdsSaveEdit(", "cpMdsRevert(", "cpMdsExportBundle(",
                 "cpMdsData(", "cpMdsEdits("):
        assert call in js, call
    # the island is the single source — the UI keeps no text of its own
    assert "cpStore('mds-edits'" not in js       # only the dev API touches it


def test_reader_and_diff_render_via_textcontent_never_innerhtml():
    js = _mds_ui_js()
    assert ".textContent" in js
    assert ".innerHTML" not in js
    assert "insertAdjacentHTML" not in js


def test_diff_is_capped_with_an_honest_fallback():
    js = _mds_ui_js()
    assert "MDS_DIFF_CAP" in js
    assert "unified diff" in js                  # points at the apply-side


def test_save_refusal_path_exists_for_the_control_edge():
    # cpMdsSaveEdit returns false at the door for locked/non-editable —
    # the UI must LOOK at that answer, never assume success.
    js = _mds_ui_js()
    assert "cpMdsSaveEdit(" in js
    assert "=== false" in js or "!== true" in js or "if (!" in js


# --- drafts, saves and diffs: the editor's edge cases ---------------------

def test_editor_reopen_never_wipes_an_unsaved_draft():
    # Reopening the editor must never reset ta.value to the saved state
    # and silently destroy an unsaved draft. The fill is guarded by a
    # recorded base (ta.dataset.base): refill ONLY when the draft is not
    # dirty — a dirty draft always survives collapse/reopen.
    js = _mds_ui_js()
    assert "dataset.base" in js
    assert "cpMdsFillTa(" in js


def test_pivot_switch_refreshes_revealed_cards():
    # Each asset renders TWO DOM cards (person/type pivots); a revealed
    # copy that a pivot switch left stale would let the stale twin's Save
    # overwrite a newer edit. mdsApply refreshes every card in the
    # revealed view (readers, diffs, and non-dirty textareas re-sync;
    # dirty drafts stay — newest word wins).
    from ambitgraph.shell import _SHELL_JS as js
    apply_start = js.index("function mdsApply(")
    apply_body = js[apply_start:js.index("\n}", apply_start)]
    assert "cpMdsRefreshView(" in apply_body


def test_saving_text_identical_to_disk_is_not_an_edit():
    # Storing unchanged text as an entry would badge the file "edited",
    # bundle it in the export and version-churn it on apply, so saving
    # text that equals the file on disk clears the entry instead.
    js = _mds_ui_js()
    assert "=== d.text" in js
    assert "Matches the file on disk" in js


def test_save_button_label_never_changes_status_lives_beside_it():
    # A button whose label flashes to "Saved to this browser" reads as a
    # status pill, not a button. The label is constant; a separate status
    # span carries the flash.
    block = _mds_block(shell_html(library=mds_lib()))
    assert "data-mds-savestatus" in block
    js = _mds_ui_js()
    assert "btn.textContent = 'Saved" not in js
    assert "btn.textContent = 'This asset" not in js


def test_editable_without_text_renders_no_editor():
    # A >512KB canon file arrives editable=True with text=None — rendering
    # an editor would let a save store EMPTY text over a real file. The
    # surface refuses: no Edit affordance, an honest note instead.
    lib = mds_lib()
    lib[0]["text"] = None                      # the first entry, still editable
    block = _mds_block(shell_html(library=lib))
    assert 'data-mds-edit="AGENTS.md"' not in block
    assert "too large to edit here" in block
    # README (text present) keeps its editor
    assert 'data-mds-edit="README.md"' in block


@pytest.mark.skipif(not jsexec.NODE, reason="node not available")
def test_diff_of_empty_base_has_no_phantom_removed_line():
    # "".split('\n') is [''], so a naive diff of an empty base emits a
    # phantom '-' (empty) row before the added lines.
    fn = jsexec.extract_fn(_SHELL_JS, "cpMdsDiffLines")
    out = jsexec.node_eval(
        "var MDS_DIFF_CAP = 800;\n" + fn +
        "\nconsole.log(JSON.stringify("
        "cpMdsDiffLines(PAYLOAD.base, PAYLOAD.edit)));",
        {"base": "", "edit": "a\nb"})
    assert out == [["+", "a"], ["+", "b"]]


def test_reader_carries_a_which_text_caption():
    # Once an edit exists the reader pre shows the EDITED text, so a
    # caption says which text you are looking at.
    block = _mds_block(shell_html(library=mds_lib()))
    assert "data-mds-textlabel" in block


def test_mds_data_reads_are_guarded_against_pre_init():
    # Runtime-order class: mdsApply fires at script
    # START, before `var MDS_DATA = null` has executed — cpMdsData() then
    # returns undefined and any [name] read throws, killing the WHOLE
    # script (router included). Two-sided guard: every consumer reads
    # through `cpMdsData() || {}`, and the pivot refresh runs only on a
    # REAL switch (hidden -> shown), never on the startup apply.
    js = _mds_ui_js()
    assert js.count("cpMdsData() || {}") >= 2
    from ambitgraph.shell import _SHELL_JS as full
    body = full[full.index("function mdsApply("):]
    body = body[:body.index("\n}")]
    assert "!was" in body


# --- the whole emitted script must PARSE (the \n-in-Python-string class) --

@pytest.mark.skipif(not jsexec.NODE, reason="node not available")
def test_whole_emitted_script_parses_under_node(tmp_path):
    # THE CLASS THIS GUARDS: a bare \n inside shell.py's
    # Python-string JS becomes a REAL newline inside a JS string literal —
    # a syntax error that kills the ENTIRE page script (router included)
    # while every substring assertion stays green. Parse the real emitted
    # script; any future syntax break fails HERE, not in a browser.
    html = shell_html(library=mds_lib())
    start = html.rindex("<script>") + len("<script>")
    js = html[start:html.index("</script>", start)]
    p = tmp_path / "shell.js"
    p.write_text(js, encoding="utf-8", newline="\n")
    r = subprocess.run([jsexec.NODE, "--check", str(p)],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[:2000]


# --- a lock label stays word for word, with a clarifier added beside it ----

def test_lock_keeps_the_spec_label_and_adds_plain_words():
    # The label "manager-set — immutable to the holder" is the format's own
    # wording: the label stays, and a plain-words clarifier joins
    # it so a stranger knows who can change the file.
    block = _mds_block(shell_html(library=mds_lib()))
    assert "manager-set — immutable to the holder" in block
    assert "your manager changes it" in block


def test_trust_banner_covers_edits_not_just_rulings():
    # A banner that says "no writes" above an Edit button reads as a
    # contradiction, so the banner's exports clause names edits too and
    # the first glance and the editor agree.
    html = shell_html(library=mds_lib())
    assert "changes nothing" in html
    assert "rulings and edits become actions only when you export" in html


# --- chrome: tooltips on the floating buttons, a filled active pivot -------

def test_fabs_carry_visible_tooltips():
    # aria-labels alone leave sighted mouse users with two unlabeled
    # circular icons, so each floating button carries a title= tooltip.
    html = shell_html(library=mds_lib())
    fab_chat = html.index('id="cp-fab-chat"')
    assert "title=" in html[html.rindex("<", 0, fab_chat):
                            html.index(">", fab_chat)]
    fab_blocks = html.index('id="cp-fab-panels"')
    assert "title=" in html[html.rindex("<", 0, fab_blocks):
                            html.index(">", fab_blocks)]


def test_pivot_active_state_is_filled_not_just_outlined():
    # A thin outline alone does not read as "active", so the active pivot
    # is filled.
    from ambitgraph.shell import _SHELL_CSS
    from test_shell_objects import _css_rule
    rule = _css_rule(_SHELL_CSS, ".mds-pivot-btn.active")
    assert "background" in rule


# --- escaping -------------------------------------------------------------

def test_hostile_asset_name_stays_inert_in_every_new_attribute():
    lib = mds_lib()
    lib[0]["name"] = 'x" onmouseover="alert(1)'
    html = shell_html(library=lib)
    assert 'onmouseover="alert' not in html
    assert "&quot;" in html
