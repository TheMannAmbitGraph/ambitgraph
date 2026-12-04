"""Consistency + accessibility: WCAG AA text
contrast as a mechanical palette guard, designed keyboard focus, state
exposed to assistive tech (aria-expanded / aria-pressed / aria-current),
block titles as real headings, and the page's own consistency laws
(no bold anywhere, the '·' joiner, capitalized buttons).

The contrast guard recomputes ratios from the LIVE _SHELL_CSS values —
a palette edit that dips below AA fails here, not in a user's eyes.
"""
import re

import pytest
from test_shell import run_fixture, shell_html

from ambitgraph.shell import _SHELL_CSS, _SHELL_JS, build_shell


# --- WCAG AA contrast, recomputed from the live palette -------------------

def _hex(css_hex):
    s = css_hex.lstrip("#")
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


def _comp(fg, alpha, bg):
    return tuple(round(c * alpha + b * (1 - alpha)) for c, b in zip(fg, bg))


def _lum(rgb):
    def ch(c):
        c = c / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _ratio(fg, bg):
    hi, lo = sorted((_lum(fg), _lum(bg)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _token(name, theme="DARK"):
    # tokens come from the ONE source module; the CSS is GENERATED from it
    # and test_shell_theme pins the two byte-equal, so reading the module
    # here reads the page. Grounds are tokens too — a hardcoded ground hex
    # cannot follow a theme.
    from ambitgraph import design_tokens as dt
    table = getattr(dt, theme)
    assert name in table, f"palette token --{name} not in design_tokens.{theme}"
    return _hex(table[name])


def _gold_alpha(selector):
    """Return the alpha of a top-bar rule's gold text, checking the gold is the frame token's.

    @param selector: the rule's selector exactly, e.g. ".cp-tb-tab" (str)
    @return: the alpha the rule paints the frame gold with (float)
    """
    from ambitgraph import design_tokens as dt
    # the rule's first colour declaration, as rgba(red,green,blue,alpha)
    match = re.search(re.escape(selector) + r"\s*{[^}]*?\bcolor:rgba\((\d+),(\d+),(\d+),(\.\d+)\)",
                      _SHELL_CSS)
    assert match, f"{selector} gold alpha not found"
    # the rule's red, green and blue are the frame gold's
    assert tuple(int(part) for part in match.groups()[:3]) == _hex(dt.FRAME["gold"]), selector
    return float(match.group(4))


@pytest.mark.parametrize("theme", ["LIGHT", "DARK"])
def test_text_contrast_meets_aa_on_every_ground(theme):
    """Check each text pair the shell draws meets WCAG AA in one theme (4.5:1, or 3:1 for a ring).

    @param theme: the design_tokens table the page's grounds and inks come from, "LIGHT" or "DARK" (str)
    """
    # the floors are the LAW; the palette is the variable — the same pairs
    # hold in the dark root and the light override; the DIVE scheme does
    # not lower any floor.
    from ambitgraph import design_tokens as dt
    # the frame's ground and its gold, each as (red, green, blue)
    bar, gold = _hex(dt.FRAME["frame"]), _hex(dt.FRAME["gold"])
    def t(name):
        return _token(name, theme)
    pairs = [
        ("idle rail tab on bar", _comp(gold, _gold_alpha(".cp-tb-tab"), bar), bar),
        ("backend-era rail tab on bar", _comp(gold, _gold_alpha(".cp-tb-tab-later"), bar), bar),
        ("page label beside the brand on bar", _comp(gold, _gold_alpha(".cp-tb-sub"), bar), bar),
        ("--soft on trust banner", t("soft"), t("trust")),
        ("--dim on cards", t("dim"), t("card")),
        ("--dim on card2", t("dim"), t("card2")),
        ("--dim on the page ground (hero sub/crumb)", t("dim"), t("bg")),
        ("kicker --accent-text on the page ground", t("accent-text"), t("bg")),
        ("--accent-dark links on cards", t("accent-dark"), t("card")),
        ("--accent-dark code text on its chip", t("accent-dark"),
         t("code-bg")),
        ("--ok-text on the merged pill / MEASURED chip", t("ok-text"),
         t("tint-ok")),
        ("--warn severity on cards", t("warn"), t("card")),
        # the alarm ground (.cp-alarm), the page's unmissable-state class
        ("--bad on the alarm ground", t("bad"), t("tint-bad")),
        # the principal-role chip's own ground
        ("--accent-text on the principal-role chip",
         t("accent-text"), t("tint-accent")),
        ("--info focus ring on the page ground (3:1 UI floor)",
         t("info"), t("bg")),
    ]
    # each pair under its floor, with its ratio: 3:1 where the label names it, else 4.5:1
    failures = [
        f"{label}: {_ratio(fg, bg):.2f}:1"
        for label, fg, bg in pairs
        if _ratio(fg, bg) < (3.0 if "3:1" in label else 4.5)
    ]
    assert not failures, f"AA failures ({theme}): " + "; ".join(failures)


# --- the no-bold law holds for EVERY emitted byte, demo banner included ---

def test_no_bold_weight_outside_the_active_markers():
    # colour is never the only carrier of the chosen-tile signal: WEIGHT is
    # a required carrier too. Everywhere else the no-bold intent stands;
    # each 700 must sit inside an .active rule — the same fact test_shell.py
    # pins in its own twin. The NEXT-embed stylesheet carries its own
    # design-2 typography, exempt from this law; the law binds every byte
    # outside it.
    from ambitgraph import omniscient_next as _next
    html = build_shell([run_fixture()], None, [], [],
                       demo=True).replace(_next.css_text(), "")
    hits = [m.start() for m in
            re.finditer(r"font(?:-weight)?\s*:\s*(?:bold|[6-9]\d\d)", html)]
    for i in hits:
        ctx = html[max(0, i - 400):i]
        assert ".active" in ctx, (
            f"a bold weight outside an .active rule at {i}")
    assert len(hits) == 2, f"expected exactly the two marker bolds: {hits}"


# --- designed keyboard focus (not the UA default) -------------------------

def test_focus_visible_is_designed_for_both_grounds():
    flat = _SHELL_CSS.replace(" ", "").replace("\n", "")
    assert ":focus-visible" in flat, "no designed :focus-visible style"
    # the light ground ring rides --info; the dark chrome (top bar + fabs)
    # needs its own gold ring — blue vanishes into #0b0f17
    assert re.search(r"\.cp-topbar[^{}]*:focus-visible", _SHELL_CSS), \
        "dark top-bar chrome has no focus-visible override"
    assert re.search(r"\.cp-fab:focus-visible", _SHELL_CSS), \
        "fabs have no focus-visible override"


# --- stateful controls tell assistive tech their state --------------------

def test_collapse_buttons_expose_expanded_state():
    # a panel may EMIT closed (the glossary) — the law is truth, not
    # uniformity: the button's claimed state must match its panel's class
    html = shell_html()
    blocks = re.findall(r'<section class="(cp-panel[^"]*)" data-panel='
                        r'"([^"]+)">.*?(<button class="cp-panel__collapse"'
                        r'[^>]*>)', html)
    assert blocks, "no blocks with collapse buttons emitted"
    for cls, key, btn in blocks:
        closed = "closed" in cls
        want = "false" if closed else "true"
        assert f'aria-expanded="{want}"' in btn, (key, btn)
        assert f'aria-label="{"expand" if closed else "collapse"}"' in btn, \
            (key, btn)
    assert "setAttribute('aria-expanded'" in _SHELL_JS, \
        "collapse JS never updates aria-expanded"
    # the accessible name flips with the state
    assert "'expand'" in _SHELL_JS and "'collapse'" in _SHELL_JS, \
        "collapse JS never flips its aria-label"


def test_fabs_expose_expanded_state_and_controls():
    html = shell_html()
    for fab_id, panel_id in (("cp-fab-chat", "cp-chatpanel"),
                             ("cp-fab-panels", "cp-panelbar")):
        m = re.search(r'<button[^>]*id="%s"[^>]*>' % fab_id, html)
        assert m, fab_id
        assert 'aria-expanded="false"' in m.group(0), m.group(0)
        assert f'aria-controls="{panel_id}"' in m.group(0), m.group(0)


def test_mds_pivot_buttons_expose_pressed_state():
    html = shell_html(library=[{
        "name": "AGENTS.md", "kind": "md", "owner": "founder",
        "may_edit": "founder", "mtype": "practices canon",
        "binds": "organizational", "control": "founder", "path": "AGENTS.md",
        "sha1": "x", "editable": True, "text": "hello"}])
    btns = re.findall(r'<button[^>]*data-mds-pivot[^>]*>', html)
    assert len(btns) == 2
    assert any('aria-pressed="true"' in b for b in btns)
    assert any('aria-pressed="false"' in b for b in btns)
    assert "aria-pressed" in _SHELL_JS, \
        "pivot JS never updates aria-pressed"


def test_rail_active_tab_sets_aria_current():
    assert "aria-current" in _SHELL_JS, \
        "the rail's active tab exposes only a CSS class"


# --- structure: block titles are headings; tables declare their axes ------

def test_block_titles_are_h2_headings():
    html = shell_html()
    spans = re.findall(r'<span class="cp-panel__title"', html)
    assert not spans, "block titles are spans — invisible to a heading map"
    h2s = re.findall(r'<h2 class="cp-panel__title"', html)
    assert h2s, "no h2 block titles found"
    # flex-row headings must not carry the global h2 margins
    flat = _SHELL_CSS.replace(" ", "")
    assert re.search(r"\.cp-panel__title{[^}]*margin:0", flat), \
        "h2 block titles need margin:0 to sit in the header row"


def test_every_table_header_declares_scope():
    html = shell_html()
    ths = re.findall(r"<th[^>]*>", html)
    assert ths, "no table headers emitted"
    for th in ths:
        assert 'scope="col"' in th, th


# --- fab panels close from the keyboard -----------------------------------

def test_escape_closes_fab_panels_and_returns_focus():
    assert "Escape" in _SHELL_JS, "no Escape handling for the fab panels"
    assert ".focus()" in _SHELL_JS, \
        "closing a panel never returns focus to its trigger"


# --- the page's own consistency laws --------------------------------------

def test_topbar_pill_joins_with_the_middot():
    html = shell_html()
    assert re.search(r"run(?:s)? · local disk", html), \
        "the top-bar pill joins with a bare hyphen; the page joiner is ·"


def test_blockbar_buttons_follow_button_casing():
    html = shell_html()
    m = re.search(r'id="cp-panelbar-showall"[^>]*>([^<]+)<', html)
    assert m and m.group(1) == "Show all", m.group(0) if m else "missing"
    assert "'Hide'" in _SHELL_JS and "'Show'" in _SHELL_JS, \
        "block-bar row toggles are lowercase; buttons are capitalized"


# === control states, keyboard reach and consistent wording ============

def _delta_fixture():
    base = run_fixture("run-base")
    delta = run_fixture("run-next")
    delta["delta"] = {"delta": [u["anchor"] for u in base["draft"]["units"]],
                      "removed": []}
    delta["baseline_name"] = "run-base"
    return [base, delta]


def test_dup_rate_carries_method_label_everywhere_it_renders():
    # the % is a formula (distinct duplicate sites / fingerprinted units),
    # not a raw read — same class as severity's inline "(…, MODELED)"
    html = shell_html(runs=_delta_fixture())
    chips = re.findall(r'<div class="chip"[^>]*>.*?in duplicate '
                       r'clusters.*?</div>', html)
    assert chips, "no dup-rate chips found"
    for chip in chips:
        assert 'class="method modeled"' in chip, chip
    # the delta banner repeats the rate — same label discipline
    banner = re.search(r'<div class="changed">.*?</div>', html)
    assert banner and 'class="method modeled"' in banner.group(0), \
        (banner.group(0) if banner else "no delta banner")


def test_mds_read_edit_buttons_expose_expanded_state():
    html = shell_html(library=[{
        "name": "AGENTS.md", "kind": "md", "owner": "founder",
        "may_edit": "founder", "mtype": "practices canon",
        "binds": "organizational", "control": "founder", "path": "AGENTS.md",
        "sha1": "x", "editable": True, "text": "hello"}])
    for attr in ("data-mds-open", "data-mds-edit"):
        btns = re.findall(r"<button[^>]*%s[^>]*>" % attr, html)
        assert btns, attr
        for b in btns:
            assert 'aria-expanded="false"' in b, b


def test_ratify_sort_buttons_expose_pressed_state():
    from ambitgraph.report import RATIFY_JS
    html = shell_html()
    sort_btns = re.findall(r"<button data-sort=[^>]*>", html)
    assert sort_btns, "no sort buttons"
    assert any('aria-pressed="true"' in b for b in sort_btns)
    assert all("aria-pressed=" in b for b in sort_btns)
    assert "aria-pressed" in RATIFY_JS, "sort JS never updates aria-pressed"


def test_glossary_terms_are_keyboard_operable():
    from ambitgraph.report import RATIFY_JS
    html = shell_html()
    terms = re.findall(r'<span class="term"[^>]*>', html)
    assert terms, "no glossary terms"
    for t in terms:
        assert 'tabindex="0"' in t and 'role="link"' in t, t
    assert "keydown" in RATIFY_JS and "Enter" in RATIFY_JS, \
        "glossary terms have no keyboard activation path"


def test_no_raw_arrow_in_next_unruled_control():
    html = shell_html()
    assert "next unruled ↓" not in html
    assert re.search(r">next unruled</button>", html)


def test_no_bare_hyphen_joiners_in_chrome_copy():
    from ambitgraph.report import RATIFY_JS
    html = shell_html()
    assert "designed - backend era" not in html
    assert 'title="designed — backend era"' in html
    assert " - tap for" not in html, "def tooltips join with a bare hyphen"
    assert "copied - paste" not in RATIFY_JS
    assert "copied — paste" in RATIFY_JS


def test_families_chip_matches_ratify_wording():
    # one concept, one name: Overview names the families count with the
    # words Ratify's tile uses for the same count; the fixture's run holds
    # one family, so both read it in the singular
    html = shell_html()
    chips = re.findall(r'<div class="chip" data-ui-kind="data">.*?</div>', html)
    fam = [c for c in chips if "famil" in c]
    assert fam and all("structural family</span>" in c for c in fam), fam
    ratify = re.findall(r'<div class="chip"><b>[^<]*</b><span><span title="units sharing '
                        r'the same structural shape, grouped by the scan">'
                        r'(structural famil\w+)</span>', html)
    assert ratify and set(ratify) == {"structural family"}, ratify


def test_findings_use_the_bare_cluster_id():
    # the finding card carries the bare cluster id "dupA"; the page never
    # renders "F-dupA"
    html = shell_html()
    assert re.search(r'<div class="finding" data-finding="dupA">'
                     r'<div class="hd"><b>dupA</b>', html)
    assert ">F-dupA<" not in html


def test_findings_blocks_carry_the_audit_glyph():
    # ic-clipboard is the Tasks concept's glyph; findings are audit output
    html = shell_html()
    m = re.search(r'data-panel="audits\.scans\.findings\.[^"]*">'
                  r'<div class="cp-panel__hd"><svg[^>]*><use href="#([^"]+)"',
                  html)
    assert m, "findings block header not found"
    assert m.group(1) == "ic-audit", m.group(1)


def test_tasks_placeholder_casing_matches_siblings():
    html = shell_html()
    assert "Tasks / deliverables" in html, \
        "Tasks H1 is Title Case while siblings are sentence case"
    assert "an Accept all pins a task" in html, \
        "prose names the control differently from its button casing"


# === self-explaining chips and badges =================================

def test_modeled_states_its_formula_at_first_encounter():
    # the MODELED chip on the run cards would read as a hedge/dollar-flag
    # if its meaning lived only on Finances, so the Overview hero defines it
    # where it first appears and the chip itself explains on hover.
    html = shell_html()
    hero = re.search(r'<section data-screen="overview".*?</header>', html,
                     re.S).group(0)
    assert "MODELED" in hero and "distinct duplicate sites" in hero, \
        "Overview hero never explains the MODELED rate"
    m = re.search(r'<span class="method modeled" title="([^"]+)">MODELED',
                  html)
    assert m and "formula" in m.group(1), \
        "the MODELED chip carries no self-explanation"


def test_readonly_badge_explains_itself():
    # READ-ONLY beside visible Edit buttons would read as a contradiction,
    # so the badge says what it means on hover
    html = shell_html()
    m = re.search(r'<span class="cp-tb-badge"[^>]*>', html)
    assert m and 'title="' in m.group(0), m.group(0)
    assert "writes nothing" in m.group(0)


def test_confusing_chips_carry_first_line_definitions():
    # the run card's structural-families chip and the chip for units
    # awaiting a decision each define themselves on hover at first
    # encounter, so neither reads as jargon or as an alarm
    html = shell_html()
    # the spans also carry glossary-jump attrs — the law here
    # is the DEFINITION's presence, attr-order agnostic; the run card's
    # span is the one that jumps (role="link"), which tells it from
    # Ratify's tile, and the fixture's one family reads in the singular
    fam = re.search(r'<span(?=[^>]*role="link")(?=[^>]*title="[^"]*structural shape)'
                    r'[^>]*>structural family</span>', html)
    assert fam, "structural-families chip has no definition"
    # the fixture's run holds one unit awaiting a ruling, read in the singular
    rul = re.search(r'<span[^>]*title="[^"]*nothing changes[^"]*"[^>]*>'
                    r'unit needs your ruling</span>', html)
    assert rul, "ruling chip has no stakes-softening definition"
