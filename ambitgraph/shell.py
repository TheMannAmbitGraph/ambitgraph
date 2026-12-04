"""The Cockpit SHELL.

ONE static, self-contained surface: a full-bleed dark TOP BAR + screen
area below it. "The cockpit is to the LLM what the terminal is to the UI."
Every surface is a screen in here — no loose report pages.

Screens, all from disk artifacts, zero network:
  Overview (runs + what changed + IDE events) · Audits (ONE tab whose Header
  carries a descent row of nav JUMPS to two destinations — Scans, the run
  inventory + the Map-as-audit findings per run, and Ratify, the ruling
  queue per run with the plain recommendations explainer; the old #/map and
  #/ratify routes redirect, never 404) · Finances (BUDGET vs SPEND; method
  labels mandatory: MEASURED with the instrument named, MODELED with the
  formula and dated price sheet, ASSUMED for the budget — a modeled dollar
  is never a paid cost) · Library (the instruction assets in play, with
  ownership).
Permissions / Manager / Tasks render as honest designed-later placeholders —
the information architecture is the product's.
"""
import json
import os
import re
import unicodedata
from datetime import datetime, timezone
from .html_safe import esc, page_opening, safe_href, script_json, start_tag
from pathlib import PurePosixPath
from urllib.parse import urlsplit

from .cockpit import RATES, estimate_cost
from .codelib import _dup_for_unit, _judged_for_unit, _ruling_for_unit
from .duplication import distinct_sites as _distinct_sites
from .duplication import is_same_site as _is_same_site
from .duplication import real_cluster_rate as _real_cluster_rate
# ambitgraph/explain.py: the package's one chooser of a word's number from a count
from .explain import count_word
from .tables import fold_unit_table_ops


def honest_dup_rate(run: dict) -> float:
    """Return the duplication rate, preferring the real-cluster measure over the stats-blob fallback.
    Logic: uses the honest cluster-level rate when the artifact can say; falls back to the
    draft's stats blob only as a last resort.

    @param run: one run record, holding "duplication" and optionally "draft" stats (dict)
    @return: the duplication rate as a fraction 0.0–1.0 (float)
    """
    rate = _real_cluster_rate(run.get("duplication") or {})
    if rate is None:
        # last resort only — the stats blob's rate counts same-site phantoms as duplication,
        # which is why the real-cluster rate above is always preferred
        return (run.get("draft") or {}).get("stats", {}).get(
            "duplication_rate", 0.0)
    return rate
from . import design_tokens as _dt
from . import omniscient_next as _next
from .report import (RATIFY_CSS, RATIFY_JS, SAFETY_PLAN, _BULK_GROUPS_CAP,
                     _MEMBERS_CAP, _QUEUE_CAP, count_phrase, judged_tag,
                     queue_units, ratify_screen)

PRICE_SHEET = "Anthropic API list rates, 2026-08"

# ── Top-bar line-glyph sprite ───────────────────────────────────────────────
# Every glyph is an outline drawn on a 24x24 grid. The <symbol> wrapper
# (_symbol below) sets fill none, stroke currentColor, stroke-width 1.7 and
# round caps and joins, and no glyph body overrides any of them, so each icon
# is drawn in one line weight and takes the colour of the text around it.
#
# STRUCTURAL RULE: never split a `d=` path string across adjacent string
# literals — Python glues them with no separator, so a wrap right after a
# digit silently merges two numbers into one (e.g. "...8 1" + "2-1.5..."
# reads as "...8 12-1.5...", desyncing every coordinate after it — the
# browser fails at `<path>` parse, the desync is invisible in the .py diff).
# If a `d=` string must wrap, break BETWEEN attributes or at a command
# letter with an explicit leading space — never mid-number. The sprite test
# `test_every_sprite_symbol_path_d_has_sane_arity` in tests/test_shell.py
# guards this for every symbol.
GLYPHS = {
    # Overview: four dashboard panels of unequal height
    "ic-grid": "<rect x='3.5' y='3.5' width='7.5' height='9.5' rx='1.6'/>"
               "<rect x='13' y='3.5' width='7.5' height='5.5' rx='1.6'/>"
               "<rect x='13' y='11' width='7.5' height='9.5' rx='1.6'/>"
               "<rect x='3.5' y='15' width='7.5' height='5.5' rx='1.6'/>",
    # a map folded into three panels
    "ic-map": "<path d='M3.5 6.2 8.8 4l6.4 2.6 5.3-2.2v13.4l-5.3 2.2-6.4-2.6-5.3 2.2Z'/>"
              "<path d='M8.8 4v13.4M15.2 6.6V20'/>",
    # a balance: post, base, beam, and two hanging pans
    "ic-scale": "<circle cx='12' cy='3.8' r='1.1'/>"
                "<path d='M12 4.9V20M8.5 20h7M5 7.5h14'/>"
                "<path d='M5 7.5 2.8 13.5M5 7.5 7.2 13.5M19 7.5 16.8 13.5M19 7.5 21.2 13.5'/>"
                "<path d='M2.6 13.5h4.8a2.4 2.4 0 0 1-4.8 0Z'/>"
                "<path d='M16.6 13.5h4.8a2.4 2.4 0 0 1-4.8 0Z'/>",
    # a wallet with a card behind it and a clasp on its right edge
    "ic-wallet": "<rect x='3.5' y='7' width='17' height='13' rx='2.2'/>"
                 "<path d='M5.5 7 15.6 4.1a1.2 1.2 0 0 1 1.5 1.15V7'/>"
                 "<path d='M20.5 11.5h-3.8a2 2 0 0 0 0 4h3.8'/>"
                 "<circle cx='17' cy='13.5' r='0.5'/>",
    # Library: a closed book with a bookmark ribbon
    "ic-book": "<path d='M5.5 18.5V5a2 2 0 0 1 2-2h11v17.5h-11a2 2 0 0 1 0-4h11'/>"
               "<path d='M10 3v6.5l1.75-1.4 1.75 1.4V3'/>",
    # Permissions: a padlock with a keyhole
    "ic-lock": "<rect x='4.5' y='10' width='15' height='11' rx='2.5'/>"
               "<path d='M7.8 10V7.2a4.2 4.2 0 0 1 8.4 0V10'/>"
               "<circle cx='12' cy='14.6' r='1.2'/>"
               "<path d='M12 15.8v2'/>",
    # Manager: one person in front, a second partly behind
    "ic-people": "<circle cx='9' cy='8' r='3.3'/>"
                 "<path d='M3 20.5c0-3.6 2.7-6.3 6-6.3s6 2.7 6 6.3'/>"
                 "<path d='M15.2 4.9a3.2 3.2 0 0 1 0 6.2'/>"
                 "<path d='M17.2 14.5c2.3.7 3.8 2.9 3.8 5.6v.4'/>",
    # Tasks: a clipboard holding one ticked item and one open line
    "ic-clipboard": "<path d='M8.5 4.5H7a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h10"
                    "a2 2 0 0 0 2-2v-13a2 2 0 0 0-2-2h-1.5'/>"
                    "<rect x='8.5' y='3' width='7' height='3.5' rx='1.2'/>"
                    "<path d='M8.5 12.2l1.4 1.4 2.4-2.8M14.2 12h1.8M8.5 16.8h7.5'/>",
    # Panel glyphs and the two floating-button glyphs follow.
    # a mast sending waves out from its top
    "ic-signal": "<path d='M12 8.4a1.6 1.6 0 1 1 0 3.2a1.6 1.6 0 1 1 0-3.2z'/>"
                 "<path d='M12 11.7V21M9 21h6'/>"
                 "<path d='M8.6 6.6a4.8 4.8 0 0 0 0 6.8M15.4 6.6a4.8 4.8 0 0 1 0 6.8'/>"
                 "<path d='M5.8 3.8a8.8 8.8 0 0 0 0 12.4M18.2 3.8a8.8 8.8 0 0 1 0 12.4'/>",
    # three sheets stacked at an offset
    "ic-layers": "<rect x='3.5' y='9.5' width='11' height='11' rx='2'/>"
                 "<path d='M7 9.5V8a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-2.5'/>"
                 "<path d='M10.5 6V4.5a2 2 0 0 1 2-2h7a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H19'/>",
    # three bars standing on a corner axis
    "ic-chart": "<path d='M3.5 3.5V18a2.5 2.5 0 0 0 2.5 2.5h14.5'/>"
                "<rect x='7.5' y='13' width='3' height='5' rx='1'/>"
                "<rect x='12' y='8' width='3' height='10' rx='1'/>"
                "<rect x='16.5' y='10.5' width='3' height='7.5' rx='1'/>",
    # a hammer: a head set across the end of a rounded handle
    "ic-hammer": "<path d='M10.2 7.3l3.5-3.5 6.5 6.5-3.5 3.5Z'/>"
                 "<path d='M12.7 9.8 4.5 18a1.1 1.1 0 0 0 1.55 1.55l8.2-8.2'/>",
    # a rounded speech bubble with three dots
    "ic-chat": "<path d='M12 4c5 0 9 3.4 9 7.6s-4 7.6-9 7.6c-1.2 0-2.3-.2-3.4-.5L4.2 20.3"
               "l1.3-3.7C3.9 15.2 3 13.5 3 11.6 3 7.4 7 4 12 4Z'/>"
               "<circle cx='8.5' cy='11.6' r='0.5'/>"
               "<circle cx='12' cy='11.6' r='0.5'/>"
               "<circle cx='15.5' cy='11.6' r='0.5'/>",
    # an eye: an almond outline, the iris, the pupil
    "ic-eye": "<path d='M2.5 12C5 7.8 8.3 5.5 12 5.5s7 2.3 9.5 6.5"
              "C19 16.2 15.7 18.5 12 18.5S5 16.2 2.5 12Z'/>"
              "<circle cx='12' cy='12' r='3.2'/>"
              "<circle cx='12' cy='12' r='0.7'/>",
    # Audits: a magnifier with a check mark in its lens
    "ic-audit": "<path d='M10.5 4.1a6.4 6.4 0 1 1 0 12.8a6.4 6.4 0 1 1 0-12.8z'/>"
                "<path d='M15.3 15.3 20.5 20.5'/>"
                "<path d='M7.6 10.8l2 2 3.7-4.2'/>",
    # the gate: a shield with a check mark
    "ic-shield": "<path d='M4.5 5.5c2.8 0 5.3-.9 7.5-2.7 2.2 1.8 4.7 2.7 7.5 2.7v6.1"
                 "c0 4.6-3 8-7.5 9.7-4.5-1.7-7.5-5.1-7.5-9.7Z'/>"
                 "<path d='M8.8 12.1l2.2 2.2 4.3-4.6'/>",
    # Home, and the default glyph for a team's own external links: a house
    # with an arched door
    "ic-home": "<path d='M3.5 11.2 12 3.8l8.5 7.4'/>"
               "<path d='M5.8 9.3v9.9a1.3 1.3 0 0 0 1.3 1.3h9.8a1.3 1.3 0 0 0 1.3-1.3V9.3'/>"
               "<path d='M10 20.5v-4.2a2 2 0 0 1 4 0v4.2'/>",
    # an external link: an arrow leaving an open box
    "ic-link": "<path d='M13.5 3.5h7v7M20.5 3.5 11.5 12.5'/>"
               "<path d='M19 14v4.5a2 2 0 0 1-2 2H5.5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2H10'/>",
    # Action items: a flag on a pole. It is defined here because a dangling
    # SVG <use> draws NOTHING and fails silently; tests/test_shell_glyph_coverage.py
    # pins the class (any ic-* literal without a symbol goes red, not blank).
    "ic-flag": "<path d='M5.5 21V3.5'/>"
               "<path d='M5.5 4.5c2.3-1.3 4.7-1.3 7 0s4.7 1.3 7 0v8.5"
               "c-2.3 1.3-4.7 1.3-7 0s-4.7-1.3-7 0'/>",
}

# Rail order, front group then the later placeholder group (after the divider).
# Map and Ratify are not rail tabs — they are destinations INSIDE the Audits
# tab, reached by the Header's descent jumps; their glyphs live on there.
_RAIL = [("overview", "Overview", "ic-grid"),
         ("audits", "Audits", "ic-audit"),
         ("finances", "Finances", "ic-wallet"),
         ("library", "Library", "ic-book")]
_RAIL_LATER = [("permissions", "Permissions", "ic-lock"),
               ("manager", "Manager", "ic-people"),
               ("tasks", "Tasks", "ic-clipboard")]


# the grid every glyph is drawn on, named by each symbol and by each icon that shows one
_GLYPH_GRID = "0 0 24 24"
# the paint every symbol sets for the drawing inside it: outlines only, in the colour of the
# surrounding text, one line weight, rounded ends and corners
_GLYPH_PAINT = {"fill": "none", "stroke": "currentColor", "stroke-width": "1.7",
                "stroke-linecap": "round", "stroke-linejoin": "round"}
# the sprite's own box: no size and out of the layout flow, so it only holds definitions,
# and hidden from assistive tech, which has nothing to read in it
_SPRITE_BOX = {"width": "0", "height": "0", "style": "position:absolute;overflow:hidden",
               "aria-hidden": "true"}
# an icon is decoration beside its label: hidden from assistive tech and never a tab stop
_ICON_BOX = {"class": "uic", "viewBox": _GLYPH_GRID, "aria-hidden": "true", "focusable": "false"}


def _symbol(token: str, body: str) -> str:
    """Return one SVG `<symbol>` definition for the icon sprite.
    Logic: the id comes first, then the grid and the shared paint, so every glyph is drawn the same way.

    @param token: the symbol's id, referenced later via `<use href="#token">` (str)
    @param body: the inner SVG path/shape markup for this icon (str)
    @return: the `<symbol>` element as markup (str)
    """
    opening = start_tag("symbol", {"id": token, "viewBox": _GLYPH_GRID, **_GLYPH_PAINT})
    return opening + body + "</symbol>"


def _sprite() -> str:
    """Return the hidden `<svg><defs>` sprite holding every icon symbol, emitted once per document right after `<body>`.

    @return: the sprite markup, one `<symbol>` per icon in GLYPHS (str)
    """
    # one <symbol> per (token, body) pair in GLYPHS, joined into a single <defs> body
    defs = "".join(_symbol(token, body) for token, body in GLYPHS.items())
    return start_tag("svg", _SPRITE_BOX) + "<defs>" + defs + "</defs></svg>"


def _icon(token: str) -> str:
    """Return the `<svg><use>` reference to one icon-sprite symbol.

    @param token: the symbol id to reference, matching a `<symbol id="token">` built by _symbol/_sprite (str)
    @return: the `<svg class="uic">` markup pointing at that symbol (str)
    """
    # the fragment link names the symbol's id; start_tag escapes it with the rest of the value
    use = start_tag("use", {"href": "#" + token})
    return start_tag("svg", _ICON_BOX) + use + "</use></svg>"


# ── Object anatomy: Header / Jump / Panel — the one layout every screen is
# built from. NOTHING textual is ever a direct child of a
# screen section: exactly one leading .cp-hero, then only .cp-panel sections.
# The ontology guard test (test_shell_objects.py) enforces this mechanically.
# every rail tab's key -> its visible label, built from both rail groups so any tab (front or
# later) resolves a label the same way
_SCREEN_LABEL = {name: label for name, label, _icon_tok in _RAIL + _RAIL_LATER}
# The two Audits destinations — screens without rail tabs of their own; the
# Audits tab highlights for both. "home" is the same shape: a screen that
# exists only when a portal config loaded, so it is not one of _RAIL's
# permanent tabs either.
# "Code library" is a THIRD Audits descent jump (screen key audits-library)
# -- deliberately not "library", which the rail's own instruction-fabric
# screen already owns; the hyphenated key matches audits-scans/audits-ratify's
# own convention.
_SCREEN_LABEL.update({"audits-scans": "Scans", "audits-ratify": "Ratify",
                      "audits-library": "Code library", "home": "Home",
                      "action-items": "Action items",
                      "urcode": "UrCode"})
_KICKERS = {
    "overview": "THE ONE SURFACE", "audits-scans": "THE AUDIT",
    "audits-ratify": "YOUR AUTHORITY", "finances": "BUDGET VS SPEND",
    "library": "THE INSTRUCTION FABRIC",
    "audits-library": "THE CODE, MEASURED",
    "permissions": "DESIGNED — BACKEND ERA",
    "manager": "DESIGNED — BACKEND ERA",
    "tasks": "DESIGNED — BACKEND ERA",
    "home": "YOUR TEAM'S PORTAL",
    "action-items": "WAITING FOR YOU",
    # "urcode" carries NO kicker: the UrCode shell renders no hero on the
    # data route, and the absence branch passes kicker="" to its hero, so
    # no kicker line sits above the UrCode page in any state.
}
# A screen jump's default glyph is its target's OWN rail glyph — Map/Ratify's
# icons live on the Audits descent row already (_audits_jumps), so they are
# named here rather than re-derived.
# every rail tab's key -> its own glyph token, the default a descent jump falls back to when it
# names no glyph of its own
_TARGET_GLYPH = {name: icon for name, _label, icon in _RAIL + _RAIL_LATER}
_TARGET_GLYPH.update({"audits-scans": "ic-map", "audits-ratify": "ic-scale",
                      "audits-library": "ic-layers", "home": "ic-home",
                      "action-items": "ic-flag",
                      "urcode": "ic-map"})


# Set once per build from the portal, then read by every crumb. A
# module-level single-element list rather than a parameter threaded
# through forty _hero() call sites: forty edits is how a chrome change
# becomes a sprawling rename touching every call site.
_CRUMB_ROOT = ["AmbitGraph"]


def _hero_kicker(screen: str, kicker) -> str:
    """Return the hero's uppercase kicker line, or nothing when the screen wants none.
    Logic: kicker=None looks up the screen's own canonical kicker; any other value
    (including "") is used as given; a falsy result renders nothing.

    @param screen: the screen key, used to look up its canonical kicker in _KICKERS (str)
    @param kicker: None to use the canonical kicker, "" for no kicker, or an override string (str or None)
    @return: the kicker `<div>` markup, or "" when there is no kicker to show (str)
    """
    # kicker=None means "use the canonical kicker"; kicker="" means "this screen wants none" —
    # collapsing the two would need a per-screen exception instead, which is how chrome accretes
    text = _KICKERS[screen] if kicker is None else kicker
    if not text:
        return ""
    return f'<div class="cp-hero__kicker">{esc(text)}</div>'


def _hero(screen: str, title: str, sub_line: str, crumb: str = "",
          jumps: str = "", kicker=None) -> str:
    """Return the ONE header object every screen opens with: directory crumb, kicker, title, sub line, and an optional descent jump row.

    @param screen: the screen key, used for the crumb's default label and the kicker lookup (str)
    @param title: the screen's visible title (str)
    @param sub_line: pre-built inline HTML for the sub line, already esc()'d by the caller; "" renders no sub line (str)
    @param crumb: an override for the directory crumb; "" uses the default "root ▸ screen label" (str)
    @param jumps: pre-built HTML for the descent jump row, appended after the sub line; "" renders none (str)
    @param kicker: None keeps the screen's canonical kicker, "" suppresses it, any other string overrides it (str or None)
    @return: the `<header class="cp-hero">` markup (str)
    """
    return (f'<header class="cp-hero">'
            f'<div class="cp-hero__dir">'
            # use the caller's crumb override when given, else build "root ▸ screen label" from the
            # constant root and this screen's canonical label
            f'{esc(crumb or _CRUMB_ROOT[0] + " ▸ " + _SCREEN_LABEL[screen])}'
            f'</div>'
            + _hero_kicker(screen, kicker)
            + f'<h1 class="cp-hero__title">{esc(title)}</h1>'
            # not esc()'d again here — sub already carries pre-built inline HTML supplied by the
            # caller
            + (f'<p class="cp-hero__sub">{sub_line}</p>' if sub_line else "")
            # jumps is appended raw, pre-rendered by the caller — navigation is jumps in the Header,
            # never a Panel
            + f'{jumps}'
            + '</header>')


def _panel(key: str, label: str, icon: str, body: str, count=None,
           closed: bool = False, nohide: bool = False) -> str:
    """Return one `.cp-panel` content grouping: a header row (glyph, label, optional count, collapse control) over a body.

    @param key: the panel's identifier, used as `data-panel` for the Panel Bar's hide/show (str)
    @param label: the panel's visible title, rendered as its own `<h2>` (str)
    @param icon: the glyph token to render in the header (str)
    @param body: the panel's inner HTML body (str)
    @param count: an optional count badge shown beside the label; no badge when None — 0 is a real count and still renders (int or None)
    @param closed: True emits the panel already folded (e.g. the glossary), with matching ARIA state from first paint (bool)
    @param nohide: True opts this panel out of the Panel Bar's per-viewer hide/show (bool)
    @return: the `<section class="cp-panel">` markup (str)
    """
    # render the count badge only when a count was actually given — count=0 is a real value, so this
    # checks identity against None, not truthiness
    count_html = (f'<span class="cp-panel__count">{esc(str(count))}</span>'
                  if count is not None else "")
    # The title is a real h2 (so a screen reader's heading map lists every
    # panel, not just the h1) and the collapse control tells assistive tech
    # its state — the JS flips aria-expanded/aria-label with each toggle.
    css_class = "cp-panel closed" if closed else "cp-panel"
    expanded = "false" if closed else "true"
    button_label = "expand" if closed else "collapse"
    # `nohide` opts a panel OUT of the Panel Bar's per-viewer hide/show,
    # which persists in browser storage and is re-applied on every load. A
    # panel that carries an unmissable-state claim (an alarm) must not be
    # buriable by a preference somebody set once and forgot — that is the
    # definition of a footnote. Collapse stays available; it is a live
    # gesture and is never persisted.
    hide_attr = ' data-nohide="1"' if nohide else ""
    return (f'<section class="{css_class}" data-panel="{esc(key)}"{hide_attr}>'
            f'<div class="cp-panel__hd">{_icon(icon)}'
            f'<h2 class="cp-panel__title">{esc(label)}</h2>'
            f'{count_html}'
            f'<button class="cp-panel__collapse" type="button" '
            f'aria-label="{button_label}" aria-expanded="{expanded}">'
            f'<span class="cp-panel__chevron" aria-hidden="true"></span>'
            f'</button></div>'
            # collapse toggles this div's display only, never overflow/height, so a sticky element
            # nested inside — the ratify progressbar — keeps pinning while the panel stays open
            f'<div class="cp-panel__bd">{body}</div>'
            f'</section>')


def _page_name(portal) -> str:
    """Return the name this rendered page goes by, so the masthead, tab and breadcrumbs read from one shared source.
    Logic: uses the portal's own title when a portal is present, else "" — never an invented
    generic product noun — leaving the brand fallback to the caller.

    @param portal: the loaded portal config, or None when the build has no portal (object or None)
    @return: the portal's title, stripped, or "" when there is no portal or no title (str)
    """
    # fall-through chain: no portal -> ""; portal present but title missing/blank -> "" too, via
    # getattr-default-then-strip
    title = (getattr(portal, "title", None) or "").strip() if portal else ""
    return title


# ONE theme control for every page the engine renders: the switch
# markup, its pre-paint boot, and its look live here once — a page
# that retypes any of them forks the control behind one class name.
THEME_SWITCH_HTML = (
    '<span class="cp-th-switch" role="group" '
    'aria-label="light or dark theme">'
    '<span class="cp-th" data-t="light" role="button" tabindex="0" '
    'aria-pressed="false">◐ light</span>'
    '<span class="cp-th" data-t="dark" role="button" tabindex="0" '
    'aria-pressed="true">◑ dark</span>'
    '</span>')

# applied before first paint so a stored light choice never flashes
# dark; reads the store directly (cpStore is not defined this early)
# and sanitizes to the two legal values, failing safe to the dark root
THEME_BOOT_JS = (
    "(function () { var t = 'dark'; "
    "try { var v = localStorage.getItem('ambit-cp-theme'); "
    "if (v) { t = JSON.parse(v); } } catch (e) {} "
    "if (t !== 'light') { t = 'dark'; } "
    "document.documentElement.dataset.theme = t; }());")

# the switch's colours are the FRAME tokens, written in where each %(name)s names one
THEME_SWITCH_CSS = """\
/* Two-sided theme switch: one rounded outline that clips both sides. */
.cp-th-switch{display:inline-flex;align-items:stretch;border:1px solid %(switch-line)s;border-radius:6px;overflow:hidden;font-size:11px;user-select:none}
/* One side: a single line of text, kept shorter than the badge next to it. */
.cp-th{padding:2px 8px;line-height:1;color:%(switch-ink)s;cursor:pointer;transition:color .15s ease,background-color .15s ease}
/* The line between the two sides. */
.cp-th+.cp-th{border-left:1px solid %(switch-line)s}
.cp-th:hover{color:%(switch-ink-hover)s}
/* The side currently chosen. */
.cp-th.cp-th-on{color:%(switch-on-ink)s;background:%(switch-on-bg)s;cursor:default}
""" % _dt.FRAME


def _frame_rgb(key: str) -> str:
    """Return a FRAME token's colour as the "red,green,blue" triple an rgba() takes.

    @param key: a design_tokens.FRAME key whose value is a "#rrggbb" colour (str)
    @return: the three channels in decimal, joined by commas (str)
    """
    value = _dt.FRAME[key]
    # the two hex digits of each channel, after the leading "#"
    return ",".join(str(int(value[start:start + 2], 16)) for start in (1, 3, 5))


# The top bar: an ink band the width of the page, holding the brand and the run
# meta on one line and the screen tabs on the next. It scrolls away with the page
# (the trust banner below it is the sticky element), and its colours are the FRAME
# tokens, so it looks the same under either theme. Colours drawn with an alpha are
# written as "red,green,blue" from their token, so even those carry no literal.
_TOPBAR_TOKENS = dict(_dt.FRAME, **{"gold-rgb": _frame_rgb("gold"),
                                    "overlay-rgb": _frame_rgb("overlay")})
_TOPBAR_CSS = (
    # the band, its row, the brand and the meta group, each colour filled in from the tokens
    """
/* The band: spans the page and scrolls away with it. */
.cp-topbar{position:static;width:100%%;border-bottom:1px solid rgba(%(overlay-rgb)s,.08);background:%(frame)s}
/* Keyboard focus ring in the accent colour, shared with the floating buttons. */
.cp-topbar :focus-visible, .cp-fab:focus-visible{outline:2px solid %(gold)s;outline-offset:2px}
/* The row: brand on the left, meta on the right, centred in the band. */
.cp-topbar-row{display:flex;align-items:center;justify-content:space-between;gap:16px;max-width:1240px;margin:0 auto;padding:10px 20px}
/* Brand name and optional page label share one baseline and never shrink. */
.cp-tb-brand{display:inline-flex;align-items:baseline;flex-shrink:0;gap:10px}
.cp-tb-name{font-size:15px;font-weight:500;color:%(gold)s}
.cp-tb-sub{font-size:10.5px;letter-spacing:.12em;text-transform:uppercase;color:rgba(%(gold-rgb)s,.66)}
/* The right-hand group: pill, badge and theme switch. */
.cp-tb-meta{display:flex;align-items:center;gap:8px}
/* Muted counter pill with even-width digits. */
.cp-tb-pill{padding:2px 9px;border:1px solid rgba(%(overlay-rgb)s,.16);border-radius:999px;font-size:11px;font-variant-numeric:tabular-nums;line-height:1.5;color:rgba(%(overlay-rgb)s,.62)}
/* Accent badge with a faint accent fill. */
.cp-tb-badge{padding:2px 8px;border:1px solid %(gold)s;border-radius:999px;font-size:10px;line-height:1.5;letter-spacing:.1em;text-transform:uppercase;color:%(gold)s;background:rgba(%(gold-rgb)s,.1)}
""" % _TOPBAR_TOKENS
    # the theme switch's own rules, already filled in from FRAME where they are defined
    + THEME_SWITCH_CSS
    # the tab rail, its tabs, the divider and the narrow-window rules, filled in the same way
    + """
/* The tab rail: one row that scrolls sideways on narrow windows, scrollbar hidden. */
.cp-tb-rail{display:flex;align-items:stretch;flex-wrap:nowrap;box-sizing:border-box;width:100%%;padding:0 20px;overflow-x:auto;overflow-y:hidden;scrollbar-width:none}
.cp-tb-rail::-webkit-scrollbar{display:none}
/* A tab: icon above its word; the transparent bottom edge reserves room for the active underline. */
.cp-tb-tab{display:flex;flex-direction:column;align-items:center;justify-content:center;flex-shrink:0;gap:5px;position:relative;padding:9px 14px 8px;border-bottom:2px solid transparent;line-height:1;text-decoration:none;white-space:nowrap;color:rgba(%(gold-rgb)s,.78);transition:color .15s ease,border-color .15s ease}
.cp-tb-tab:hover{color:%(gold-hover)s}
/* The current page's tab: full accent with an accent underline. */
.cp-tb-tab.active{border-bottom-color:%(gold)s;color:%(gold)s}
/* Tab icon: slightly see-through until hovered or active. */
.cp-tb-tab .uic{width:20px;height:20px;opacity:.82;transition:opacity .15s ease}
.cp-tb-tab:hover .uic, .cp-tb-tab.active .uic{opacity:1}
.cp-tb-lbl{font-size:11px;font-weight:500}
/* Quieter tabs after the divider. */
.cp-tb-tab-later{color:rgba(%(gold-rgb)s,.66)}
/* Thin vertical rule separating the main tabs from the quieter ones. */
.cp-tb-divider{align-self:center;flex-shrink:0;width:1px;height:28px;margin:0 10px;background:rgba(%(overlay-rgb)s,.14)}
/* Narrow windows: tighter padding, narrower tabs, smaller words, shorter divider. */
@media (max-width:760px){
.cp-topbar-row{gap:10px;padding:8px 12px}
.cp-tb-rail{padding:0 8px}
.cp-tb-tab{gap:4px;padding:8px 9px 7px}
.cp-tb-lbl{font-size:10px}
.cp-tb-divider{height:22px;margin:0 6px}
}
""" % _TOPBAR_TOKENS)


def _topbar(run_count: int, portal=None, action_items=None,
            urcode=None) -> str:
    """Return the constant top-bar chrome: brand, run-count pill, theme switch, and the screen rail.
    Logic: builds the rail from the front group, splicing in Home (when a portal loaded),
    Action items (when its list is declared — leading the rail), UrCode in place of Library
    (when the map surface ran); the later placeholder group always follows, after a divider.

    @param run_count: how many runs to report in the meta pill (int)
    @param portal: the loaded portal config, or None to omit the Home tab (object or None)
    @param action_items: the action-items list verdict, or None; a declared list adds and leads with the Action items tab (dict or None)
    @param urcode: the UrCode payload, or None; a truthy "ran" swaps the Library tab for UrCode (dict or None)
    @return: the `<header class="cp-topbar">` markup (str)
    """
    parts = []
    parts.append('<header class="cp-topbar"><div class="cp-topbar-row">')
    name = _page_name(portal)
    # the masthead's own sub-label, shown only when the portal named the page
    sub_html = (f'<span class="cp-tb-sub">{esc(name)}</span>' if name else "")
    parts.append('<div class="cp-tb-brand"><span class="cp-tb-name">AmbitGraph'
             f'</span>{sub_html}</div>')
    parts.append('<div class="cp-tb-meta">'
             f'<span class="cp-tb-pill">{run_count} '
             # '·' is the page's joiner everywhere, the pill's included
             f'{count_word(run_count, "run", "runs")} · local disk</span>'
             # the badge explains itself: READ-ONLY beside visible Edit
             # buttons reads as a contradiction without the tooltip
             '<span class="cp-tb-badge" title="this page writes nothing '
             'to disk — rulings and edits live in your browser until you '
             'export them">read-only</span>'
             # the shared two-sided switch; it lives on the constant
             # frame, never in the rail (no data-nav — the rail-order
             # pins census the whole document)
             + THEME_SWITCH_HTML + '</div>')
    parts.append('</div><nav class="cp-tb-rail" aria-label="AmbitGraph screens">')
    # Home is FIRST, ahead of Overview, and exists only when a portal config
    # loaded — Overview keeps its own ic-grid.
    rail = ([("home", "Home", "ic-home")] + _RAIL) if portal is not None \
        else _RAIL
    # What needs the operator is the FIRST thing seen — the Action items tab
    # leads the rail whenever its list is declared (absent list = no tab, no
    # alarm).
    if action_items and action_items.get("declared"):
        rail = [("action-items", _SCREEN_LABEL["action-items"], "ic-flag")] + rail
    # The map's tab is UrCode, with Graph and Library under it — present ONLY
    # when the map surface ran (its contract: the newest run-*Z/scan.json
    # under the declared out root). A surface that did not run shows nothing,
    # never an alarm. It sits after Library so the front four tabs stay put.
    if urcode and urcode.get("ran"):
        # The Graph and the Library both live under UrCode: the menu shows
        # ONE Library and it is UrCode's — the shell's own Library tab leaves
        # the rail (its screen stays reachable at #/library while both
        # surfaces coexist) and UrCode takes its place. With no map, the
        # front four stand.
        # drop the plain Library tab now that UrCode's own Library replaces it
        rail = [t for t in rail if t[0] != "library"]
        rail = rail + [("urcode", "UrCode", "ic-map")]
    for name, label, icon in rail:
        parts.append(f'<a href="#/{name}" data-nav="{name}" class="cp-tb-tab">'
                 f'{_icon(icon)}<span class="cp-tb-lbl">{esc(label)}</span></a>')
    parts.append('<span class="cp-tb-divider" aria-hidden="true"></span>')
    for name, label, icon in _RAIL_LATER:
        parts.append(f'<a href="#/{name}" data-nav="{name}" '
                 f'class="cp-tb-tab cp-tb-tab-later" '
                 f'title="designed — backend era">{_icon(icon)}'
                 f'<span class="cp-tb-lbl">{esc(label)}</span></a>')
    parts.append('</nav></header>')
    return "".join(parts)


def severity_of(cluster: dict) -> int:
    """Return the MODELED severity score: copies times the count of distinct parent directories touched.
    Logic: more copies spread across more places score higher leverage for consolidating.

    @param cluster: one duplication cluster, with "members" (each carrying "file") and "size" (dict)
    @return: size times the number of distinct parent directories among members (int)
    """
    # distinct parent directories among members, deduped as strings so equal paths compare equal
    directories = {str(PurePosixPath(member["file"]).parent)
            for member in cluster.get("members") or []}
    return (cluster.get("size") or 0) * len(directories)


def _spread_of(cluster: dict) -> int:
    """Return how many distinct parent directories a cluster's members touch.

    @param cluster: one duplication cluster, with "members" each carrying "file" (dict)
    @return: the count of distinct parent directories among members (int)
    """
    # distinct parent directories among members, deduped as strings
    return len({str(PurePosixPath(member["file"]).parent)
                for member in cluster.get("members") or []})


def same_site_artifacts(run: dict) -> list:
    """Return the clusters whose members all point at one file:line — scan artifacts rather than real duplication.
    Logic: a cluster whose distinct-site count is under two never held real duplication; it is
    reported as a named, counted scan artifact instead of silently dropped.

    @param run: one run record, holding "duplication" -> "clusters" (dict)
    @return: a list of {id, site, units, why} rows, one per same-site cluster (list)
    """
    out = []
    # walk every cluster the duplication scan produced, defaulting a missing section to empty
    for cluster in (run.get("duplication") or {}).get("clusters") or []:
        sites = _distinct_sites(cluster)
        # use the one real site when there is one, else a placeholder for a cluster with zero sites
        if len(sites) < 2:
            site = sites[0] if sites else {"file": "?", "line": "?"}
            count = len(cluster.get("members") or [])
            # human-readable "file:line" evidence built straight from the placeholder or single real
            # site above
            out.append({"id": cluster["id"],
                        "site": f'{site["file"]}:{site.get("line", "?")}',
                        "units": count,
                        "why": f"{count} {count_word(count, 'unit', 'units')} "
                               "described one code site"})
    return out


def _site_ruled_map(cluster: dict, status_of_unit: dict) -> dict:
    """Return, per (file, line) site, whether any unit describing it carries a human ruling.
    Logic: every member's own site is checked independently of which member the clusterer kept,
    so a ruling recorded on a same-site twin is never lost to dedupe.

    @param cluster: one duplication cluster, with "members" each carrying "file", "line", "anchor" (dict)
    @param status_of_unit: anchor -> ratification status, e.g. "ratified"/"disputed" (dict)
    @return: (file, line) -> True for every site with at least one ratified or disputed member (dict)
    """
    ruled = {}
    # site key: file plus line coerced to string, so an int line and a str line compare equal
    for member in cluster.get("members") or []:
        # checked per member, not per deduped site — a ruling on a same-site twin must never vanish
        # just because that twin lost the dedupe
        key = (member["file"], str(member.get("line")))
        if status_of_unit.get(member["anchor"]) in ("ratified", "disputed"):
            ruled[key] = True
    return ruled


def audit_findings(run: dict) -> list:
    """Return one finding per duplicate cluster, audit-style, sorted by severity descending.
    Logic: drops clusters with fewer than two distinct sites (not real duplication — see
    same_site_artifacts); resolves each finding's status from ONE source of truth —
    merge_carry's built/regressed states first, else the ratified units' per-site rulings,
    else "open". A finding that still clusters is by definition not landed, so a landed
    consolidation carries no cluster here and this function never reports "merged".

    @param run: one run record, holding "duplication", "ratified", and "merge_carry" (dict)
    @return: findings sorted by severity descending then id, each a dict of
        id, size, spread, severity, status, similarity, evidence and members plus an optional
        "succeeds" or "residue_of" key (list)
    """
    # duplication section, deduplication findings the run actually produced
    duplication = run.get("duplication") or {}
    ratified = run.get("ratified") or {}
    # anchor -> ratification status, read by the per-site ruled-map lookup below
    status_of_unit = {unit["anchor"]: unit.get("status")
                      for unit in ratified.get("units") or []}
    # merge state (map/merged_map.json, legacy-derived for old runs): a
    # cluster whose change set is built must never read as merely "ruled" —
    # built = awaiting landing; regressed = landed once, duplicated again
    # merge_carry is the ONLY status source read here — the bare merge-dir glob
    # (run["merged_clusters"]) is an execution record and is never consulted for status
    carry_status = {}
    for merge_record in run.get("merge_carry") or []:
        # a renumbered cluster reports under its current id; an un-renumbered one keeps its original
        cluster_id = merge_record.get("current_cluster_id") or merge_record.get("cluster_id")
        if cluster_id and merge_record.get("status") in ("built", "regressed"):
            carry_status[cluster_id] = merge_record["status"]
    findings = []
    for cluster in duplication.get("clusters") or []:
        sites = _distinct_sites(cluster)
        if len(sites) < 2:
            continue                      # one site is not duplication
        # a copy of the cluster with site counts substituted for the raw member list, for
        # severity/spread scoring
        scored_cluster = {**cluster, "size": len(sites), "members": sites}
        # The id this finding wore before a refactor moved its code.
        # PROVENANCE ONLY — the field never travels with a ruling, a merge
        # record or a ratification, and it is absent unless the file-set
        # match was exact and unambiguous.
        succeeds_field = ({"succeeds": str(cluster["succeeds"])} if cluster.get("succeeds") else {})
        if cluster.get("residue_of"):
            # a landed consolidation's pure wrappers: honest row, never an
            # OPEN finding
            findings.append({
                "id": cluster["id"], "size": len(sites), "spread": _spread_of(scored_cluster),
                "severity": 0, "status": "residue",
                "residue_of": cluster["residue_of"],
                "similarity": cluster.get("mean_similarity"),
                # human-readable "file:line, file:line" evidence, one per distinct site
                "evidence": ", ".join(f'{site["file"]}:{site["line"]}'
                                      for site in sites),
                "members": sites, **succeeds_field})
            continue
        # merge_carry is the one status source here: built stays open awaiting landing, regressed is
        # loud
        if cluster["id"] in carry_status:
            status = ("merge-built" if carry_status[cluster["id"]] == "built"
                      else "merge-regressed")
        elif status_of_unit:
            site_ruled = _site_ruled_map(cluster, status_of_unit)
            # count of distinct sites with at least one ratified/disputed member
            ruled = sum(1 for site in sites
                        if site_ruled.get((site["file"], str(site.get("line")))))
            # fully ruled when every site is ruled, partially when some are, open when none
            status = ("ruled" if ruled == len(sites)
                      else "partially ruled" if ruled else "open")
        else:
            status = "open"
        findings.append({
            "id": cluster["id"], "size": len(sites), "spread": _spread_of(scored_cluster),
            "severity": severity_of(scored_cluster), "status": status,
            "similarity": cluster.get("mean_similarity"),
            # same "file:line, file:line" evidence pattern as the residue branch above
            "evidence": ", ".join(f'{site["file"]}:{site["line"]}'
                                  for site in sites),
            "members": sites, **succeeds_field})
    # highest severity first, ties broken by cluster id for a stable order
    findings.sort(key=lambda finding: (-finding["severity"], finding["id"]))
    return findings


def what_changed(run: dict, runs_by_name: dict) -> str:
    """Return the plain-words delta story for a run scanned against its baseline.
    Logic: splits the delta into new vs. changed-in-place vs. removed when the baseline's
    own units are known, else reports the lump sum; appends the duplication-rate swing
    when a baseline run is available.

    @param run: the scanned run record, holding "delta" and "baseline_name" (dict)
    @param runs_by_name: every run keyed by name, used to look up the baseline (dict)
    @return: the delta sentence, or "" when the run carries no delta (str)
    """
    delta = run.get("delta")
    if not delta:
        return ""
    # the baseline run record, or none found when this run names no baseline
    base = runs_by_name.get(run.get("baseline_name") or "")
    rate = honest_dup_rate(run)
    delta_list = delta.get("delta") or []
    removed_count = len(delta.get("removed") or [])
    # every anchor the baseline's own draft scan reported; empty when there is no baseline
    base_anchors = {unit["anchor"] for unit in
                    (base.get("draft") or {}).get("units") or []} \
        if base else set()
    if base_anchors:
        # the exact split, so the arithmetic SUMS: a lumped "50 new or
        # changed-in-place, 18 removed" reads as +32 against a real +9 when
        # 23 of the 50 were in-place edits. Report them separately:
        # units_after = units_before + new − removed.
        new_count = sum(1 for anchor in delta_list if anchor not in base_anchors)
        parts = [f'vs {run.get("baseline_name")}: {new_count} new, '
                 f'{len(delta_list) - new_count} changed in place, '
                 f'{removed_count} removed']
    else:
        parts = [f'vs {run.get("baseline_name") or "baseline"}: '
                 f'{len(delta_list)} new or changed-in-place '
                 f'{count_word(len(delta_list), "unit", "units")}, '
                 f'{removed_count} removed']
    if base:
        base_rate = honest_dup_rate(base)
        # duplication-rate swing, baseline to this run, as percentages rounded to one decimal
        parts.append(f'duplication {round(base_rate * 100, 1)}% → '
                     f'{round(rate * 100, 1)}%')
    return " · ".join(parts)


_SHELL_CSS = """
*, *::before, *::after { box-sizing:border-box; }
body { color:var(--ink); line-height:1.5; font-size:15px; font-family:system-ui, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif; background-image:linear-gradient(to bottom, var(--grad-a) 0%, var(--grad-b) 50%, var(--grad-c) 100%); background-color:var(--bg); margin:0; }
b, strong { font-weight:500; }
a { color:var(--accent-text); text-underline-offset:2px; text-decoration:underline 1px; }
h2 { color:var(--ink); font-size:16.5px; font-weight:500; margin:19px 0 9px; }
h3 { color:var(--ink); font-size:16px; font-weight:500; margin:19px 0 8px; }
h4 { color:var(--ink); font-size:13.5px; font-weight:500; margin:12px 0 5px; }
hr { border:0; border-top:1px solid var(--line); margin:11px 0; }
ul, ol { padding:0 0 0 22px; margin:0 0 12px; }
li { margin:3px 0; }
code { color:var(--accent-dark); font-size:.87em; font-family:Consolas, ui-monospace, Menlo, monospace; overflow-wrap:anywhere; background:var(--code-bg); border-radius:5px; padding:1px 5px; }
pre { color:var(--ink); line-height:1.5; font-size:12px; font-family:Consolas, ui-monospace, Menlo, monospace; background:var(--card2); border:1px solid var(--line); border-radius:8px; padding:10px 12px; overflow-x:auto; }
pre code { font-size:inherit; background:transparent; border-radius:0; padding:0; }
kbd { font-family:Consolas, ui-monospace, Menlo, monospace; }
details > summary { cursor:pointer; }
button { cursor:pointer; }
button:focus-visible, a:focus-visible, input:focus-visible, textarea:focus-visible, summary:focus-visible { outline:2px solid var(--info); outline-offset:2px; }
svg.uic { stroke:currentColor; vertical-align:middle; width:16px; height:16px; flex-shrink:0; }
""" + _dt.css_root(_dt.DARK) + "\n" + _dt.css_light_override() + """
.trust { color:var(--soft); line-height:1.4; font-size:13.5px; text-align:center; background:var(--trust); border-bottom:1px solid var(--line); padding:9px 16px; position:sticky; top:0; z-index:20; }
.trust b { color:var(--accent-text); }
main.screens { padding:0 28px; margin:0 auto; max-width:1180px; }
section[data-screen]:not(.on) { display:none; }
section[data-screen]:not([data-screen="urcode"]) { padding-bottom:78px; }
.cp-hero { padding-top:28px; margin-bottom:18px; }
.cp-hero__dir { color:var(--dim); font-size:12.5px; margin-bottom:4px; }
.cp-hero__kicker { color:var(--accent-text); font-size:11px; font-weight:500; letter-spacing:1px; text-transform:uppercase; }
.cp-hero__title { color:var(--ink); line-height:1.25; font-size:21px; font-weight:500; margin:4px 0 6px; }
.cp-hero__sub { color:var(--dim); line-height:1.55; font-size:15px; overflow-wrap:anywhere; margin:0 0 14px; }
.cp-hero__jumps { display:flex; flex-wrap:wrap; gap:10px; }
.cp-panel__bd .cp-hero__jumps { margin-bottom:5px; }
.cp-jump { color:var(--soft); font-size:15px; font-weight:400; text-decoration:none; background:var(--card); box-shadow:0 1px 2px rgba(0,0,0,.2); border:1px solid var(--line); border-radius:12px; padding:9px 15px; display:inline-flex; align-items:center; gap:8px; cursor:pointer; transition:border-color .15s, box-shadow .15s; }
.cp-jump .uic { color:var(--accent-text); width:16px; height:16px; }
.cp-jump__lbl { color:var(--ink); font-size:14px; font-weight:500; }
.cp-jump__count, .cp-jump__dest { color:var(--dim); font-size:12px; font-weight:400; }
.cp-jump--countless .cp-jump__count { display:none; }
.cp-jump:hover { border-color:var(--accent); }
.cp-jump.active { box-shadow:inset 0 -3px 0 var(--accent), 0 0 0 2px var(--soft); border-color:var(--accent-dark); }
.cp-jump[data-urcode-jump].active { color:var(--pick-ink); font-weight:700; background:var(--pick); border:2px solid var(--pick-line); border-left:5px solid var(--pick-line); }
.cp-jump[data-urcode-jump].active .cp-jump__lbl { color:var(--pick-ink); font-weight:700; }
.cp-jump[data-urcode-jump].active .uic { color:var(--pick-ink); }
.cp-panel { background:var(--card); box-shadow:var(--panel-shadow); border:1px solid var(--line); border-radius:13px; margin:0 0 16px; }
.cp-panel.cp-hidden, .cp-panel[hidden] { display:none; }
.cp-panel__hd { border-bottom:1px solid var(--line-soft); padding:12px 18px; display:flex; align-items:center; gap:10px; }
.cp-panel__hd .uic { color:var(--accent-text); width:17px; height:17px; }
.cp-panel__title { color:var(--ink); font-size:15px; font-weight:500; margin:0; }
.cp-panel__count { color:var(--dim); font-size:12.5px; }
.cp-panel__collapse { background:transparent; border:0; padding:4px; margin-left:auto; display:inline-flex; align-items:center; cursor:pointer; }
.cp-panel__chevron { border-top:6px solid var(--dim); border-right:5px solid transparent; border-left:5px solid transparent; width:0; height:0; display:inline-block; transition:transform .18s; }
.cp-panel__bd { padding:16px; }
.cp-panel.closed .cp-panel__hd { border-bottom:0; }
.cp-panel.closed .cp-panel__bd { display:none; }
.cp-panel.closed .cp-panel__chevron { transform:rotate(-90deg); }
""" + _TOPBAR_CSS + """
.facts, .lib-refinement { color:var(--dim); line-height:1.5; font-size:13.5px; overflow-wrap:anywhere; margin:7px 0; }
.facts a { color:var(--accent-text); }
.facts b { color:var(--ink); font-weight:500; }
.facts code, .ev code, .mds-note code, .deleg code, td code, th code, .lib-row code, .lib-group code { font-size:10.5px; }
.empty { color:var(--dim); font-style:italic; }
.mono { font-size:12.5px; font-family:Consolas, ui-monospace, Menlo, monospace; overflow-wrap:anywhere; }
.ts { color:var(--dim); font-size:12px; font-variant-numeric:tabular-nums; }
.later { color:var(--dim); font-size:14.5px; background:var(--card2); border-width:1px; border-style:dashed; border-color:var(--line); border-radius:10px; padding:15px 18px; }
.changed { color:var(--warn-text); font-size:13.5px; background-image:linear-gradient(to right, var(--warn-grad-a), var(--tint-warn)); border:1px solid var(--tint-warn-line); border-radius:8px; padding:5px 12px; margin-top:11px; display:inline-block; }
.sub { color:var(--dim); overflow-wrap:anywhere; }
.cp-panel__bd > .sub:first-child { margin-top:0; }
.ev { color:var(--dim); line-height:1.55; font-size:13px; overflow-wrap:anywhere; }
.finding .ev { overflow-wrap:anywhere; }
.disclosure .ev { overflow-wrap:anywhere; }
.artnote, .artnote--warn { color:var(--dim); line-height:1.5; font-size:13px; margin:7px 0; }
.artnote--warn { color:var(--warn); }
.artnote code { font-size:10.5px; white-space:nowrap; }
.artnote summary { color:var(--accent-dark); font-size:13px; }
.crosslink { color:var(--accent-dark); font-size:13px; text-decoration:none; border-bottom:1px solid var(--accent); padding-bottom:1px; }
.crosslink:hover { color:var(--accent-text); }
.glossary dt { color:var(--ink); font-size:14.5px; font-weight:500; }
.glossary dd { color:var(--soft); font-size:14.5px; margin:0 0 10px; }
.safety-fold > summary { color:var(--accent-dark); font-size:13px; padding-top:8px; }
.method { font-size:10px; font-weight:500; letter-spacing:.05em; text-transform:uppercase; vertical-align:middle; border-width:1px; border-style:solid; border-radius:999px; padding:1px 7px; display:inline-block; }
.method.measured { color:var(--ok-text); background:var(--tint-ok); border-color:var(--tint-ok-line); }
.method.modeled { color:var(--indigo-text); background:var(--tint-indigo); border-color:var(--tint-indigo-line); }
.method.assumed { color:var(--warn-text); background:var(--tint-warn); border-color:var(--tint-warn-line); }
.method.judged { color:var(--violet-text); background:var(--tint-violet); border-color:var(--tint-violet-line); }
.cp-alarm { color:var(--bad); font-size:13px; background:var(--tint-bad); border:1px solid var(--tint-bad-line); border-left:4px solid var(--bad); border-radius:8px; padding:14px 16px; margin:13px 0; }
.cp-alarm__what { color:var(--soft); font-size:13px; margin-top:3px; display:block; }
.cp-alarm__what a { color:var(--accent-text); }
.cp-alarm--unmeasured { color:var(--warn-text); background:var(--tint-warn-soft); border-color:var(--tint-warn-soft-line); border-left-color:var(--warn); }
.cp-feed { display:flex; flex-direction:column; gap:13px; }
.cp-feed > * { margin-top:0; margin-bottom:0; }
.cp-feed > div.chips { margin:6px 0; }
.runcard, .asset, .bindrow, .finding, .disclosure, .fam, .events, .dlg-row { background:var(--card); box-shadow:0 1px 2px rgba(0,0,0,.2); border:1px solid var(--line); border-radius:12px; padding:12px 16px; margin-bottom:9px; }
.runcard:hover, .finding:hover { box-shadow:0 4px 14px rgba(0,0,0,.18); }
.runcard { padding:17px 18px; }
:is(.runcard, .asset, .bindrow, .finding, .disclosure, .fam, .events, .dlg-row) .hd { margin-bottom:9px; display:flex; flex-wrap:wrap; align-items:baseline; gap:10px; }
.runcard .hd { margin-bottom:31px; }
.bindrow .hd { margin-bottom:18px; }
:is(.runcard, .asset, .bindrow, .finding, .disclosure, .fam, .events, .dlg-row) .hd b { color:var(--ink); font-size:15px; }
:is(.runcard, .asset, .bindrow, .finding, .disclosure, .fam, .events, .dlg-row) .hd .sub { color:var(--dim); font-size:inherit; }
:is(.runcard, .asset, .bindrow, .finding, .disclosure, .fam, .events, .dlg-row) .count { color:var(--dim); }
:is(.runcard, .asset, .bindrow, .finding, .disclosure, .fam, .events, .dlg-row) .hd .crosslink, :is(.runcard, .asset, .bindrow, .finding, .disclosure, .fam, .events, .dlg-row) .hd button { margin-left:auto; }
:is(.runcard, .asset, .bindrow, .finding, .disclosure, .fam, .events, .dlg-row) > :first-child { margin-top:0; }
:is(.runcard, .asset, .bindrow, .finding, .disclosure, .fam, .events, .dlg-row) > :last-child { margin-bottom:0; }
.asset > .facts:last-child { margin-bottom:5px; }
.runcard > .chips:last-child { margin-bottom:17px; }
.bindrow, .disclosure { border-left:3px solid var(--accent); }
.bindack { color:var(--navy-ink); font-size:13px; font-weight:400; background:var(--navy); border:0; border-radius:8px; padding:7px 14px; cursor:pointer; transition:background-color .15s; }
.bindack:hover { background:var(--navy-hover); }
.binding__none { color:var(--dim); font-size:13px; font-style:normal; }
.budgetbar { margin:9px 0; }
.budgetbar .track { background:var(--line-soft); border:1px solid var(--line); border-radius:5px; max-width:560px; height:10px; overflow:clip; }
.budgetbar .fill { background:var(--accent); height:100%; }
.events li { color:var(--soft); font-size:13.5px; margin:5px 0; }
.events li b { color:var(--soft); }
.events .ts { margin-right:8px; }
.sev { color:var(--warn); font-size:15px; font-weight:500; margin-left:auto; }
.sev .sub { color:var(--dim); }
.finding .succ { color:var(--dim); line-height:18px; font-size:12px; background:var(--card2); border:1px dashed var(--line); border-radius:999px; padding:2px 10px; margin-left:8px; display:inline-block; }
.status, .status.open, .status.ruled, .status.residue { color:var(--dim); font-size:12px; font-weight:500; text-transform:none; vertical-align:middle; background:transparent; border:1px solid var(--line); border-radius:999px; padding:2px 9px; display:inline-block; }
.status.partially-ruled { color:var(--dim); background:transparent; border-color:var(--line); }
.status.merge-built { color:var(--warn-text); background:var(--tint-warn); border-color:var(--tint-warn-line); }
.finding.status.merge-built { color:var(--warn-text); background:var(--tint-warn); border-color:var(--tint-warn-line); }
.status.merge-regressed { color:var(--bad); background:var(--tint-bad); border-color:var(--bad); }
.finding.status.merge-regressed { color:var(--bad); background:var(--tint-bad); border-color:var(--bad); }
.burnline { color:var(--soft); font-size:14.5px; background:var(--card); box-shadow:0 1px 2px rgba(0,0,0,.2); border:1px solid var(--line); border-left:3px solid var(--accent); border-radius:10px; padding:11px 16px; margin-bottom:11px; }
.burnline b { color:var(--ink); }
.burn-landed { color:var(--ok-text); }
.burn-built { color:var(--warn-text); }
.burn-regressed { color:var(--bad); }
.burnline .crosslink { font-size:inherit; display:inline; }
.dlg-unmapped { color:var(--dim); border-style:dashed; }
.dlg-row > .count { white-space:nowrap; }
.judged-strip { color:var(--ink); font-size:14.5px; margin-top:7px; }
.judged-strip > div + div { margin-top:4px; }
.lib-search { color:var(--ink); font-size:13.5px; background:var(--card); border:1px solid var(--line); border-radius:8px; padding:5px 10px; margin:10px 0; width:370px; display:block; }
.lib-search::placeholder { color:var(--dim); }
.lib-coverage > summary { color:var(--soft); font-size:13px; }
.lib-coverage li { color:var(--soft); font-size:12.5px; }
.lib-famchips { display:flex; flex-wrap:wrap; gap:10px; }
.lib-famchip { background:var(--card); box-shadow:0 1px 2px rgba(0,0,0,.2); border:1px solid var(--line); border-radius:10px; padding:10px 14px; display:inline-flex; align-items:center; gap:10px; }
.lib-famchip b { color:var(--ink); font-size:14.5px; }
.lib-groups { margin-bottom:20px; display:flex; flex-wrap:wrap; gap:7px; }
.lib-group { font-size:12px; display:inline-flex; align-items:center; gap:6px; }
.lib-pill { color:var(--soft); font-size:12px; background:var(--card2); border:1px solid var(--line); border-radius:999px; padding:2px 10px; display:inline-block; }
.lib-pill.lib-wired { color:var(--ok-text); background:var(--tint-ok); border-color:var(--tint-ok-line); }
.lib-doors { display:inline-flex; flex-wrap:wrap; gap:5px; }
.lib-unlinked { color:var(--warn-text); line-height:1.5; font-size:12.5px; background:var(--tint-warn); border:1px solid var(--tint-warn-line); border-radius:999px; padding:2px 11px; flex-basis:100%; }
.lib-rows { display:flex; flex-direction:column; gap:12px; }
.lib-row { margin:0 0 7px; }
.lib-row__hd { display:flex; flex-wrap:wrap; align-items:center; gap:8px; }
.lib-row .lib-row__path { color:var(--accent-dark); font-size:12.5px; font-family:Consolas, ui-monospace, Menlo, monospace; overflow-wrap:anywhere; background:var(--code-bg); border-radius:5px; padding:1px 5px; }
.lib-desc { color:var(--soft); font-size:13.5px; margin:4px 0 0; }
.lib-row__verdict { color:var(--dim); font-size:13.5px; margin:4px 0 0; }
.lib-fold > summary { color:var(--dim); font-size:13px; font-weight:400; }
.lib-fold__cap { color:var(--soft); font-size:12.5px; font-weight:500; letter-spacing:.05em; text-transform:uppercase; margin:13px 0 6px; }
.lib-tables, .lib-tablechips { display:flex; flex-wrap:wrap; gap:6px; }
.lib-rule { margin:10px 0; }
.lib-other-line { color:var(--ink); font-size:13.5px; margin-bottom:5px; }
.mds-exportbar { margin-bottom:10px; display:flex; flex-wrap:wrap; align-items:center; gap:9px; }
.mds-pivotbar { margin-bottom:10px; display:flex; gap:7px; }
.mds-pivot-btn { color:var(--dim); font-size:13px; background:var(--card); border:1px solid var(--line); border-radius:7px; padding:4px 12px; cursor:pointer; }
.mds-pivot-btn.active { color:var(--accent-dark); background:var(--hl); border-color:var(--accent-dark); }
.mds-group { margin-bottom:15px; }
.mds-group__hd { color:var(--dim); font-size:12px; font-weight:500; letter-spacing:.035em; text-transform:uppercase; margin-bottom:8px; }
.mds-group__hd .count { font-weight:500; margin-left:8px; display:inline; }
.mds-view { display:flex; flex-direction:column; }
.mds-tools { margin-top:8px; display:flex; align-items:center; gap:6px; }
.mds-btn { color:var(--soft); font-size:12.5px; background:var(--card2); border:1px solid var(--line); border-radius:6px; padding:3px 12px; cursor:pointer; }
.mds-btn:disabled { cursor:default; }
.mds-btn--primary { color:var(--navy-ink); background:var(--navy); border-color:transparent; }
.mds-btn--primary:disabled { color:var(--dim); font-size:12.5px; background:var(--card2); border:1px solid var(--line); border-radius:6px; padding:4px 12px; cursor:default; }
.mds-btn:hover { color:var(--ink); border-color:var(--accent); }
.mds-btn--primary:not(:disabled):hover { color:var(--navy-ink); background:var(--navy-hover); border-color:var(--accent); }
.mds-btn--primary:disabled:hover { color:var(--dim); border-color:var(--line); }
.mds-badge { color:var(--warn-text); font-size:11.5px; background:var(--tint-warn); border:1px solid var(--tint-warn-line); border-radius:999px; padding:1px 8px; display:inline-block; }
.mds-lock { color:var(--accent-dark); font-size:13px; }
.mds-lock .uic { margin-right:6px; width:14px; height:14px; }
.mds-note { color:var(--dim); font-size:12.5px; }
.mds-panel { border-top:1px solid var(--line-soft); padding-top:9px; margin-top:9px; }
.mds-panel__cap { color:var(--dim); font-size:12px; }
.mds-panel__text { white-space:pre-wrap; overflow-wrap:anywhere; max-height:360px; overflow:auto; }
.mds-panel__diff { background:var(--card2); border:1px solid var(--line); border-radius:8px; padding:9px 12px; margin-top:8px; }
.mds-diff__hd { color:var(--dim); font-size:12px; }
.mds-diff__add { color:var(--ok-text); font-size:12px; font-family:Consolas, ui-monospace, Menlo, monospace; }
.mds-diff__del { color:var(--bad); font-size:12px; font-family:Consolas, ui-monospace, Menlo, monospace; }
.mds-editor { margin-top:8px; }
.mds-editor__ta { font-size:12px; font-family:Consolas, ui-monospace, Menlo, monospace; border:1px solid var(--line); border-radius:7px; padding:9px; width:100%; min-height:180px; }
.mds-editor__row { margin-top:8px; display:flex; flex-wrap:wrap; align-items:center; gap:8px; }
.mds-savestatus { color:var(--accent-dark); font-size:12.5px; }
.cp-prompt-item { margin-bottom:16px; }
.cp-prompt-item:last-child { margin-bottom:0; }
.cp-prompt-hd { display:flex; align-items:center; gap:10px; }
.cp-prompt-hd b { color:var(--ink); font-size:15px; }
.cp-prompt-hd + .sub { margin-top:2px; }
.cp-prompt-copy { color:var(--ink); font-size:12.5px; background:transparent; border:1px solid var(--line-control); border-radius:6px; padding:4px 10px; margin-left:auto; cursor:pointer; }
.cp-prompt { white-space:pre-wrap; overflow-wrap:anywhere; margin-top:8px; }
.cp-panel__bd > pre { padding:8px 12px; margin-bottom:8px; }
.sec-done { border-bottom:1px solid var(--line); }
.sec-done > summary { color:var(--soft); font-size:15px; padding:8px 0; }
.sec-done > p { margin:7px 0 19px; }
.cp-fab { height:44px; color:#e8b04b; background:#0a0d12; box-shadow:0 5px 16px rgba(0,0,0,.25); border:1px solid rgba(232,176,75,.35); border-radius:50%; padding:0; width:44px; display:flex; align-items:center; justify-content:center; position:fixed; right:22px; z-index:40; cursor:pointer; transition:box-shadow .15s; }
.cp-fab-chat { bottom:78px; }
.cp-fab-panels { bottom:22px; }
.cp-fab:hover { box-shadow:0 6px 20px rgba(0,0,0,.32); }
.cp-fab .uic { width:18px; height:18px; }
.cp-fab-badge { color:#0a0d12; line-height:17px; font-size:10px; font-weight:500; text-align:center; background:#e8b04b; border-radius:9px; padding:0 4px; min-width:17px; height:17px; position:absolute; top:-4px; right:-4px; }
.cp-fab-badge[hidden] { display:none; }
.cp-panelbar { bottom:132px; background:var(--card); box-shadow:0 10px 30px rgba(0,0,0,.25); border:1px solid var(--line); border-radius:14px; padding:13px; width:300px; max-height:60vh; position:fixed; right:22px; z-index:41; overflow-y:auto; }
.cp-chatpanel { bottom:132px; background:var(--card); box-shadow:0 10px 30px rgba(0,0,0,.25); border:1px solid var(--line); border-radius:14px; padding:13px; width:336px; max-height:60vh; position:fixed; right:22px; z-index:41; overflow-y:auto; }
.cp-chatpanel__hd { color:var(--ink); font-size:14.5px; font-weight:500; }
.cp-chatpanel__honest { color:var(--dim); font-size:13px; margin:6px 0 10px; }
.cp-chat__q, .cp-chat__preview { font-size:13px; font-family:inherit; border:1px solid var(--line-control); border-radius:7px; padding:7px 10px; width:100%; display:block; }
.cp-chat__q { height:62px; }
.cp-chat__preview { color:var(--soft); background:var(--card2); margin-top:8px; height:106px; }
.cp-chat__q::placeholder, .cp-chat__preview::placeholder { color:var(--dim); }
.cp-chat__copy { color:var(--navy-ink); font-size:14px; font-weight:500; background:var(--navy); border:0; border-radius:8px; padding:9px; margin-top:10px; width:100%; cursor:pointer; }
.cp-chat__copy:hover { background:var(--navy-hover); }
.cp-panelbar__hd { color:var(--ink); font-size:13px; font-weight:500; display:flex; align-items:center; }
.cp-panelbar__showall, .cp-panelbar__toggle { color:var(--soft); font-size:12px; background:var(--card2); border:1px solid var(--line); border-radius:999px; padding:3px 10px; margin-left:auto; cursor:pointer; }
.cp-panelbar__rows { margin-top:8px; }
.cp-panelbar__row { padding:8px 0; display:flex; align-items:center; gap:10px; }
.cp-panelbar__row + .cp-panelbar__row { border-top:1px solid var(--line-soft); }
.cp-panelbar__row > span { color:var(--ink); font-size:14px; }
.cp-chatpanel[hidden], .cp-panelbar[hidden], .bindrow[hidden], .binding__none[hidden], .lib-row[hidden], .mds-panel[hidden], .mds-editor[hidden], .mds-panel__diff[hidden], .mds-badge[hidden], .mds-view[hidden], .mds-savestatus[hidden] { display:none; }
.acceptall { margin-bottom:12px; display:flex; flex-wrap:wrap; align-items:flex-start; gap:12px; }
.acceptall__btn { color:var(--navy-ink); font-size:13px; font-weight:500; background:var(--navy); border:0; border-radius:8px; padding:8px 14px; flex:none; cursor:pointer; }
.acceptall__btn:hover { background:var(--navy-hover); }
.acceptall__note { color:var(--dim); font-size:12.5px; flex:1 1 260px; }
.decidedby { color:var(--soft); font-size:14px; }
.decidedby .sub { color:var(--dim); display:inline; }
.decidedby input { color:var(--ink); font-size:14px; background:var(--card); border:1px solid var(--line-control); border-radius:8px; padding:7px 10px; margin-top:6px; width:340px; max-width:100%; display:block; }
.cp-panel__bd h2 { margin-top:26px; }
.members li { padding:3.5px 0; display:flex; flex-wrap:wrap; align-items:center; gap:8px; }
.unitrule { color:var(--dim); font-size:12px; white-space:nowrap; margin-left:auto; }
.r { color:var(--ink); font-size:15px; margin-right:16px; display:inline; }
.unitrule .r { color:var(--dim); font-size:12.5px; }
.ruledby { color:var(--dim); font-size:12px; font-style:italic; margin-left:auto; white-space:nowrap; }
.deleg { color:var(--soft); line-height:1.5; font-size:13px; background:var(--card2); border:1px solid var(--line-soft); border-left:3px solid var(--tint-violet-line); border-radius:6px; padding:9px 12px; margin-top:7px; }
.safety-fold .safety { padding-top:3px; padding-left:0; margin-left:22px; }
.safety-fold .safety li { margin:0; }
.runcard .chip .method { margin-top:3px; display:table; }
:where(.cp-panel__bd) table { display:block; overflow-x:auto; background:var(--card); border-collapse:separate; border-spacing:0; border:1px solid var(--line); border-radius:8px; margin:8px 0; width:fit-content; max-width:100%; }
th { color:var(--dim); font-size:12px; font-weight:500; letter-spacing:.04em; text-transform:uppercase; text-align:left; background:var(--card2); padding:6px 12px; }
td { color:var(--ink); line-height:1.4; font-size:13px; border-top:1px solid var(--line-soft); padding:6.5px 12px; }
.cp-panel__bd tr:hover > td { background:var(--hover); }
.cp-panel__bd tr:first-child > th:first-child { border-top-left-radius:7px; }
.cp-panel__bd tr:first-child > th:last-child { border-top-right-radius:7px; }
.num { text-align:right; font-variant-numeric:tabular-nums; }
.lib-symtable { border-collapse:separate; border-spacing:0; width:100%; display:table; }
.lib-symtable th, .lib-symtable td { padding:4px 8px; }
.lib-symtable td { border-top-color:var(--line-soft); }
.lib-symtable th:first-child { border-top-left-radius:6px; }
.lib-symtable th:last-child { border-top-right-radius:6px; }
@media (prefers-reduced-motion: reduce) {
*, *::before, *::after, .cp-jump, .cp-panel__chevron, .cp-fab, .bindack { transition:none; }
}
@media (max-width:760px) {
.lib-search { width:100%; }
.cp-fab { right:14px; }
.cp-panelbar, .cp-chatpanel { width:calc(100vw - 28px); right:14px; }
table { display:block; overflow-x:auto; }
}
""" + RATIFY_CSS + """
section[data-screen="urcode"].on { background:var(--bg); padding:0; margin:0 calc(50% - 50vw); width:100vw; height:calc(100vh - 139px); display:flex; flex-direction:column; }
.cp-next-shell { color:var(--ink); font-size:15px; font-family:var(--sans); background:var(--void); min-height:0; height:100%; display:flex; flex-direction:column; flex:1 1 auto; overflow-x:visible; overflow-y:clip; }
.cp-urcode-embed { display:block; }
.cp-urcode-embed[hidden] { display:none; }
.screens .progressbar { top:46px; }
""" + _next.embed_css() + "\n"


def _page_script_function(name: str) -> str:
    """Return one top-level function of the page scripts' escape.js, exactly as its source reads.
    Logic: the Cockpit's script carries the page scripts' own word chooser rather than a copy
    of it, so the Cockpit and the map page choose a word's number by the same code; the
    declaration runs from its column-0 `function name(` line to the first line that is a
    lone closing brace.

    @param name: the function's name, e.g. "countWord" (str)
    @return: the function's declaration, ending in a newline (str)
    @raise ValueError: when escape.js declares no such function at column 0
    """
    path = os.path.join(os.path.dirname(os.path.abspath(_next.__file__)), "escape.js")
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    start = text.index("\nfunction " + name + "(") + 1
    return text[start:text.index("\n}\n", start) + 3]


_SHELL_JS = _page_script_function("countWord") + """/* Shared helpers: storage, element lookups, ARIA state, screens and panels. */
var PG_SCREENS = 'section[data-screen]';
var PG_OPEN_SCREEN = 'section[data-screen].on';
var PG_PANEL_CLASS = 'cp-panel';
var PG_HIDDEN_CLASS = 'cp-hidden';
var PG_TITLE = '.cp-panel__title';
var PG_COUNT = '.cp-panel__count';
var PG_FOLD_BUTTON = '.cp-panel__collapse';
var PG_CLOSED_CLASS = 'closed';
var PG_ACTIVE_CLASS = 'active';
var PG_KEY_PREFIX = 'ambit-cp-';
var PG_CURRENT = 'aria-current';
var PG_PRESSED = 'aria-pressed';
/* Values whose storage write failed. */
var PG_SPARE = {};

/* One argument reads the stored value; more write value and return it. */
function cpStore(key, value) {
  var full = PG_KEY_PREFIX + key;
  var writing = arguments.length > 1;
  if (writing) {
    try {
      localStorage.setItem(full, JSON.stringify(value));
    } catch (error) {
      PG_SPARE[full] = value;
    }
    return value;
  }
  try {
    var text = localStorage.getItem(full);
    if (text !== null) return JSON.parse(text);
  } catch (error) {}
  return Object.prototype.hasOwnProperty.call(PG_SPARE, full) ? PG_SPARE[full] : undefined;
}

function pgOn(target, type, handler) {
  if (target != null) target.addEventListener(type, handler);
}

function pgOne(selector, root) {
  if (root === null) return null;
  return (root === undefined ? document : root).querySelector(selector);
}

function pgAll(selector, root) {
  if (root === null) return [];
  return Array.prototype.slice.call((root === undefined ? document : root).querySelectorAll(selector));
}

function pgId(id) {
  return document.getElementById(id);
}

/* Nearest match upward from node, node included. */
function pgUp(node, selector) {
  if (node == null || typeof node.closest !== 'function') return null;
  return node.closest(selector);
}

function pgMake(tag, className, text) {
  var element = document.createElement(tag);
  if (typeof className === 'string' && className !== '') element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function pgExpanded(element, on) {
  if (element != null) element.setAttribute('aria-expanded', on ? 'true' : 'false');
}

function pgPressed(element, on) {
  if (element != null) element.setAttribute(PG_PRESSED, on ? 'true' : 'false');
}

function pgCurrent(element, on) {
  if (element == null) return;
  if (on) element.setAttribute(PG_CURRENT, 'page');
  else element.removeAttribute(PG_CURRENT);
}

/* Fold button state and label. */
function pgFoldState(button, open) {
  if (button == null) return;
  pgExpanded(button, open);
  button.setAttribute('aria-label', open ? 'collapse' : 'expand');
}

function pgScreen() {
  return pgOne(PG_OPEN_SCREEN);
}

/* Direct child panels of a screen. */
function pgPanelsOf(screen) {
  if (screen == null) return [];
  return Array.prototype.filter.call(screen.children, function (child) {
    return child.classList.contains(PG_PANEL_CLASS);
  });
}
/* Page chrome: theme switch, panel folding, binding acknowledgment, Panel Bar. */

var PC_LIGHT = 'light';
var PC_DARK = 'dark';
var PC_SIDE = '.cp-th';
var PC_SIDE_ATTR = 'data-t';
var PC_PANEL = '.' + PG_PANEL_CLASS;
var PC_KEY_ATTR = 'data-panel';
var PC_NOHIDE = 'data-nohide';
var PC_BIND_ROW = '.bindrow';
var PC_BINDING = 'data-binding';
var PC_SHA = 'data-sha1';

var PC_FAB = pgId('cp-fab-panels');
var PC_BAR = pgId('cp-panelbar');
var PC_ROWS = pgId('cp-panelbar-rows');
var PC_BADGE = pgId('cp-fab-badge');
var PC_SHOW_ALL = pgId('cp-panelbar-showall');

// Marks on exactly the theme sides whose data-t is the theme.
function pcThemeMark(theme) {
  pgAll(PC_SIDE).forEach(function (side) {
    var on = side.getAttribute(PC_SIDE_ATTR) === theme;
    side.classList.toggle('cp-th-on', on);
    pgPressed(side, on);
  });
}

// Applies, marks and stores the theme a side names.
function pcThemeChoose(side) {
  var chosen = side.getAttribute(PC_SIDE_ATTR) === PC_LIGHT ? PC_LIGHT : PC_DARK;
  document.documentElement.dataset.theme = chosen;
  pcThemeMark(chosen);
  cpStore('theme', chosen);
}

// Flips the fold of a fold button's panel and the button's state.
function pcFold(button) {
  var panel = pgUp(button, PC_PANEL);
  if (!panel) return;
  panel.classList.toggle(PG_CLOSED_CLASS);
  pgFoldState(button, !panel.classList.contains(PG_CLOSED_CLASS));
}

// The acknowledged-versions map; a second argument records asset -> version.
function cpBindingSeen(asset, version) {
  var map = cpStore('binding-seen') || {};
  var writing = arguments.length > 1;
  if (writing) {
    map[asset] = version;
    cpStore('binding-seen', map);
  }
  return map;
}

// Hides acknowledged rows; sets the empty line and Overview's count.
function pcBindingRefresh() {
  var rows = pgAll(PC_BIND_ROW);
  if (!rows.length) return;
  var seen = cpBindingSeen();
  var count = 0;
  rows.forEach(function (row) {
    var acknowledged = seen[row.getAttribute(PC_BINDING)] === row.getAttribute(PC_SHA);
    row.hidden = acknowledged;
    if (!acknowledged) count += 1;
  });
  var none = pgOne('.binding__none');
  if (none) none.hidden = count > 0;
  var chip = pgOne(PG_COUNT, pgOne('[data-panel="overview.binding"]'));
  if (chip) chip.textContent = String(count);
}

// Records the version of the clicked Acknowledge button's row.
function pcAcknowledge(event) {
  var button = pgUp(event.target, '.bindack');
  if (!button) return;
  var row = pgUp(button, PC_BIND_ROW);
  cpBindingSeen(row.getAttribute(PC_BINDING), row.getAttribute(PC_SHA));
  pcBindingRefresh();
}

// The stored map of hidden panels, or a fresh empty object.
function pcHiddenMap() {
  return cpStore('hidden-blocks') || {};
}

// Hides every keyed panel the map names, except data-nohide panels.
function pcApply() {
  var map = pcHiddenMap();
  pgAll(PC_PANEL + '[' + PC_KEY_ATTR + ']').forEach(function (panel) {
    panel.classList.toggle(PG_HIDDEN_CLASS, !panel.hasAttribute(PC_NOHIDE) && !!map[panel.getAttribute(PC_KEY_ATTR)]);
  });
}

// Stores the opposite of a row's drawn state, then reapplies and redraws.
function pcBarToggle(key, wasHidden) {
  var map = pcHiddenMap();
  map[key] = !wasHidden;
  cpStore('hidden-blocks', map);
  pcApply();
  pcBarRedraw();
}

// Draws a row per hideable direct panel of the open screen, then the badge.
function pcBarRedraw() {
  var openScreen = pgScreen();
  if (!PC_ROWS || !openScreen) return;
  var map = pcHiddenMap();
  var count = 0;
  while (PC_ROWS.firstChild) PC_ROWS.removeChild(PC_ROWS.firstChild);
  pgPanelsOf(openScreen).forEach(function (panel) {
    if (panel.hasAttribute(PC_NOHIDE)) return;
    var key = panel.getAttribute(PC_KEY_ATTR);
    var wasHidden = !!map[key];
    if (wasHidden) count += 1;
    var title = pgOne(PG_TITLE, panel);
    var row = pgMake('div', 'cp-panelbar__row');
    var toggle = pgMake('button', 'cp-panelbar__toggle', wasHidden ? 'Show' : 'Hide');
    toggle.type = 'button';
    row.appendChild(pgMake('span', '', title ? title.textContent : key));
    row.appendChild(toggle);
    pgOn(toggle, 'click', function () {
      pcBarToggle(key, wasHidden);
    });
    PC_ROWS.appendChild(row);
  });
  if (PC_BADGE) {
    PC_BADGE.textContent = String(count);
    PC_BADGE.hidden = count === 0;
  }
}

// Shows or hides the bar; a bar that is now shown is redrawn.
function pcBarFlip() {
  if (!PC_BAR) return;
  PC_BAR.hidden = !PC_BAR.hidden;
  pgExpanded(PC_FAB, !PC_BAR.hidden);
  if (!PC_BAR.hidden) pcBarRedraw();
}

// Stores every direct panel of the open screen as shown.
function pcShowAll() {
  var openScreen = pgScreen();
  if (!openScreen) return;
  var map = pcHiddenMap();
  pgPanelsOf(openScreen).forEach(function (panel) {
    map[panel.getAttribute(PC_KEY_ATTR)] = false;
  });
  cpStore('hidden-blocks', map);
  pcApply();
  pcBarRedraw();
}

// Hides a shown bar and focuses its floating button; true when it hid it.
function pcBarClose() {
  if (!PC_BAR || PC_BAR.hidden) return false;
  PC_BAR.hidden = true;
  if (PC_FAB) {
    pgExpanded(PC_FAB, false);
    PC_FAB.focus();
  }
  return true;
}

// Wires the listeners, syncs the theme sides, applies stored state.
function pcStart() {
  pgAll(PC_SIDE).forEach(function (side) {
    pgOn(side, 'click', function () {
      pcThemeChoose(side);
    });
    pgOn(side, 'keydown', function (event) {
      if (event.key === 'Enter') pcThemeChoose(side);
    });
  });
  pcThemeMark(document.documentElement.dataset.theme || PC_DARK);
  pgAll(PG_FOLD_BUTTON).forEach(function (button) {
    pgOn(button, 'click', function () {
      pcFold(button);
    });
  });
  pgOn(document, 'click', pcAcknowledge);
  pcBindingRefresh();
  pgOn(PC_FAB, 'click', pcBarFlip);
  pgOn(PC_SHOW_ALL, 'click', pcShowAll);
  pcApply();
}
/* Assistant and actions: prompt composer, copy buttons, Escape, UrCode views, Accept All, code library filter. */
var PA_FAB = pgId('cp-fab-chat');
var PA_PANEL = pgId('cp-chatpanel');
var PA_QUESTION = pgId('cp-chat-q');
var PA_PREVIEW = pgId('cp-chat-preview');
var PA_COPY = pgId('cp-chat-copy');
var PA_CHIPS = 8;
var PA_PAIR = ': ';
var PA_CONFIRM_MS = 2200;
var PA_COPY_COMMAND = 'copy';
var PA_HIDDEN = 'hidden';
var PA_JUMP = 'data-urcode-jump';
var PA_VIEW = 'data-urcode-view';
var PA_ACCEPT = 'data-accept-all';
var PA_SEARCH = 'data-lib-search';

// Trimmed text of an element; the empty text when there is none.
function paText(element) {
  return element ? element.textContent.trim() : '';
}

// Evidence of the open screen: sub line, visible panels with counts, first data chips.
function paEvidence(open) {
  var evidence = [];
  if (!open) return evidence;
  var sub = paText(pgOne('.cp-hero__sub', open));
  if (sub) evidence.push(sub);
  pgPanelsOf(open).forEach(function (panel) {
    if (panel.classList.contains(PG_HIDDEN_CLASS)) return;
    var entry = paText(pgOne(PG_TITLE, panel));
    var count = pgOne(PG_COUNT, panel);
    if (count) entry += ' (' + paText(count) + ')';
    evidence.push(entry);
  });
  pgAll('[data-ui-kind="data"]', open).slice(0, PA_CHIPS).forEach(function (chip) {
    var entry = paText(pgOne('span', chip)) + PA_PAIR + paText(pgOne('b', chip));
    if (entry !== PA_PAIR) evidence.push(entry);
  });
  return evidence;
}

// The assistant prompt built from the open screen and the question box.
function paCompose() {
  var open = pgScreen();
  var asked = PA_QUESTION ? PA_QUESTION.value.trim() : '';
  return 'You are my engineering assistant. I am looking at AmbitGraph '
    + '(a scan viewer that never writes), screen in view: '
    + paText(pgOne('.cp-hero__title', open)) + '. Evidence shown on it: ' + paEvidence(open).join('; ')
    + '. What I want to know: ' + asked
    + '. Answer only from this evidence; if it does not hold the answer, name the artifact you would need.';
}

// Puts the composed prompt into the preview when it exists.
function paPreview() {
  if (PA_PREVIEW) PA_PREVIEW.value = paCompose();
}

// Flips the composer, marks its button, and refreshes the preview when shown.
function paToggle() {
  if (!PA_PANEL) return;
  PA_PANEL.hidden = !PA_PANEL.hidden;
  pgExpanded(PA_FAB, !PA_PANEL.hidden);
  if (!PA_PANEL.hidden) paPreview();
}

// Shows the word on the button, then restores the text it had.
function paConfirm(button, word) {
  var before = button.textContent;
  button.textContent = word;
  setTimeout(function () {
    button.textContent = before;
  }, PA_CONFIRM_MS);
}

// Copies through a temporary selected textarea, then confirms.
function paCopyByArea(text, button, word) {
  var area = pgMake('textarea');
  area.value = text;
  document.body.appendChild(area);
  area.select();
  document.execCommand(PA_COPY_COMMAND);
  document.body.removeChild(area);
  paConfirm(button, word);
}

// Copies through the clipboard API when present, falling back to a textarea, then confirms.
function paCopy(text, button, word) {
  var clipboard = navigator.clipboard;
  if (!clipboard || !clipboard.writeText) return paCopyByArea(text, button, word);
  var request = clipboard.writeText(text);
  request.then(function () {
    paConfirm(button, word);
  }, function () {
    paCopyByArea(text, button, word);
  });
}

// Escape closes the shown composer and focuses its button; otherwise it closes the bar.
function paOnKey(event) {
  if (event.key !== 'Escape') return;
  if (!PA_PANEL || PA_PANEL.hidden) return pcBarClose();
  PA_PANEL.hidden = true;
  if (!PA_FAB) return;
  pgExpanded(PA_FAB, false);
  PA_FAB.focus();
}

// Copies the standing prompt named by the clicked button's data-prompt.
function paOnPromptCopy(event) {
  var button = pgUp(event.target, '.cp-prompt-copy');
  if (!button) return;
  var source = pgId(button.getAttribute('data-prompt'));
  if (source) paCopy(source.textContent, button, 'Copied');
}

// Shows the named UrCode view in the jump's screen, marks the jumps, and fires resize.
function paWireJump(jump) {
  pgOn(jump, 'click', function (event) {
    var screen = pgUp(jump, PG_SCREENS);
    if (!screen) return;
    event.preventDefault();
    var wanted = jump.getAttribute(PA_JUMP);
    pgAll('[' + PA_VIEW + ']', screen).forEach(function (view) {
      if (view.getAttribute(PA_VIEW) === wanted) view.removeAttribute(PA_HIDDEN);
      else view.setAttribute(PA_HIDDEN, '');
    });
    pgAll('[' + PA_JUMP + ']', screen).forEach(function (other) {
      var equal = other.getAttribute(PA_JUMP) === wanted;
      other.classList.toggle(PG_ACTIVE_CLASS, equal);
      pgCurrent(other, equal);
    });
    var resizeEvent = new Event('resize');
    window.dispatchEvent(resizeEvent);
  });
}

// Hands the clicked Accept All button's run to the Ratify script.
function paOnAcceptAll(event) {
  ambitAcceptAll(event.currentTarget.getAttribute(PA_ACCEPT));
}

// True when the query is empty or the haystack contains it, both lower-cased.
function cpLibRowMatches(haystack, query) {
  var wanted = String(query).toLowerCase();
  return wanted === '' || String(haystack).toLowerCase().indexOf(wanted) !== -1;
}

// Filters the code library rows of the box's run on every input.
function paWireSearch(box) {
  var rows = '.' + PG_PANEL_CLASS + '[data-panel^="audits.library.fam.' + box.getAttribute(PA_SEARCH) + '."] .lib-row';
  pgOn(box, 'input', function () {
    var wanted = box.value.trim();
    pgAll(rows).forEach(function (row) {
      var searched = (row.getAttribute('data-lib-unit') || '') + ' ' + (row.getAttribute('data-lib-family') || '');
      row.style.display = cpLibRowMatches(searched, wanted) ? '' : 'none';
    });
  });
}

// Wires the composer, Escape, copy buttons, UrCode jumps, Accept All and the library filter.
function paStart() {
  pgOn(PA_FAB, 'click', paToggle);
  pgOn(document, 'keydown', paOnKey);
  pgOn(PA_QUESTION, 'input', paPreview);
  pgOn(PA_COPY, 'click', function () {
    paCopy(paCompose(), PA_COPY, 'Copied to clipboard');
  });
  pgOn(document, 'click', paOnPromptCopy);
  pgAll('[' + PA_JUMP + ']').forEach(paWireJump);
  pgAll('[' + PA_ACCEPT + ']', document.body).forEach(function (button) {
    pgOn(button, 'click', paOnAcceptAll);
  });
  pgAll('[' + PA_SEARCH + ']').forEach(paWireSearch);
}
/* MDs data and pivot: the parsed island, the stored edits, the export download and the two pivot views */
var MDS_DATA;
var PM_BUNDLE_NAME = 'mds-edits.json';
var PM_BUNDLE_KIND = 'ambit-mds-edits';
var PM_BLOB_OPTIONS = { type: 'application/json' };
var PM_PIVOT_BUTTON = '.mds-pivot-btn';
var PM_PIVOT_ATTR = 'data-mds-pivot';
var PM_VIEW_ATTR = 'data-mds-view';
var PM_VIEWS = pgAll('[' + PM_VIEW_ATTR + ']');

/* Parses the island once MDS_DATA is null; undefined means the island is not readable yet. */
function cpMdsData() {
  if (MDS_DATA === null) {
    var island = document.getElementById('cp-mds-data');
    if (island) {
      try {
        MDS_DATA = JSON.parse(island.textContent);
      } catch (error) {
        MDS_DATA = {};
      }
    } else {
      MDS_DATA = {};
    }
  }
  return MDS_DATA;
}

/* The stored edits, or a fresh empty object when nothing is stored. */
function cpMdsEdits() {
  return cpStore('mds-edits') || {};
}

/* Stores one edited text for an editable asset; false when the island refuses the asset. */
function cpMdsSaveEdit(asset, newText) {
  var entry = cpMdsData()[asset];
  if (!entry || !entry.editable) {
    return false;
  }
  var stored = cpMdsEdits();
  stored[asset] = { path: entry.path, base_sha1: entry.sha1, text: newText };
  cpStore('mds-edits', stored);
  return true;
}

/* Rewrites the stored edits without one asset, copying every other key in order. */
function cpMdsRevert(asset) {
  var stored = cpMdsEdits();
  var remaining = {};
  Object.keys(stored).forEach(function (key) {
    if (key !== asset) {
      remaining[key] = stored[key];
    }
  });
  cpStore('mds-edits', remaining);
}

/* Downloads every stored edit as one bundle through a detached anchor. */
function cpMdsExportBundle() {
  var stored = cpMdsEdits();
  var bundle = {
    kind: PM_BUNDLE_KIND,
    version: 1,
    edits: Object.keys(stored).map(function (name) {
      var entry = stored[name];
      return { name: name, path: entry.path, base_sha1: entry.base_sha1, text: entry.text };
    })
  };
  var content = new Blob([JSON.stringify(bundle, null, 1)], PM_BLOB_OPTIONS);
  var anchor = pgMake('a');
  var address = URL.createObjectURL(content);
  anchor.href = address;
  anchor.download = PM_BUNDLE_NAME;
  anchor.click();
  URL.revokeObjectURL(address);
}

/* Allowlists a pivot value: only the exact text type selects the type view. */
function mdsAxis(raw) {
  return raw === 'type' ? 'type' : 'person';
}

/* Shows the view of the pivot, refreshes a view the moment it is revealed, then marks the pivot buttons. */
function mdsApply(pivot) {
  PM_VIEWS.forEach(function (view) {
    var matches = view.getAttribute(PM_VIEW_ATTR) === pivot;
    var was = !view.hidden;
    view.hidden = !matches;
    if (matches && !was) {
      cpMdsRefreshView(view);
    }
  });
  pgAll(PM_PIVOT_BUTTON).forEach(function (button) {
    var chosen = button.getAttribute(PM_PIVOT_ATTR) === pivot;
    button.classList.toggle(PG_ACTIVE_CLASS, chosen);
    pgPressed(button, chosen);
  });
}

/* Applies the stored pivot and wires the pivot buttons, then makes the island readable. */
function pmStart() {
  if (PM_VIEWS.length) {
    var storedPivot = cpStore('mds-pivot');
    mdsApply(mdsAxis(storedPivot));
    pgAll(PM_PIVOT_BUTTON).forEach(function (button) {
      pgOn(button, 'click', function () {
        var clicked = button.getAttribute(PM_PIVOT_ATTR);
        mdsApply(mdsAxis(cpStore('mds-pivot', clicked)));
      });
    });
  }
  MDS_DATA = null;
}
/* MDs reader/editor surface: cards, line diff, editor, save, undo, export label, badges. */
var MDS_DIFF_CAP;
var PE_CARD = '[data-mds-card]';
var PE_CARD_ATTR = 'data-mds-card';
var PE_PANEL = '[data-mds-panel]';
var PE_EDITOR = '[data-mds-editor]';
var PE_AREA = '[data-mds-ta]';
var PE_OPEN = '[data-mds-open]';
var PE_EDIT = '[data-mds-edit]';
var PE_EXPORT = '[data-mds-export]';
var PE_HEAD = 'mds-diff__hd';
var PE_SHOWN = 200;
var PE_SAVE_ATTR = 'data-mds-save';
var PE_UNDO_ATTR = 'data-mds-undo';
var PE_MATCHES = 'Matches the file on disk — no edit to keep';

/* The asset's text in the island, else empty. */
function peFileText(asset) {
  var entry = (cpMdsData() || {})[asset];
  return entry && typeof entry.text === 'string' ? entry.text : '';
}

/* The stored edit's text, else the file's text. */
function peCurrentText(asset) {
  var stored = cpMdsEdits();
  return stored[asset] ? stored[asset].text : peFileText(asset);
}

/* Line diff rows [sign, line]; null over the cap. */
function cpMdsDiffLines(fileText, editedText) {
  var base = fileText === '' ? [] : fileText.split('\\n');
  var edit = editedText === '' ? [] : editedText.split('\\n');
  if (base.length > MDS_DIFF_CAP || edit.length > MDS_DIFF_CAP) { return null; }
  var best = [];
  var rows = [];
  var left;
  var right;
  for (left = base.length; left >= 0; left -= 1) {
    best[left] = [];
    for (right = edit.length; right >= 0; right -= 1) {
      best[left][right] = left === base.length || right === edit.length ? 0 :
        base[left] === edit[right] ? best[left + 1][right + 1] + 1 :
        Math.max(best[left + 1][right], best[left][right + 1]);
    }
  }
  left = 0;
  right = 0;
  while (left < base.length && right < edit.length) {
    if (base[left] === edit[right]) {
      left += 1;
      right += 1;
    } else if (best[left + 1][right] >= best[left][right + 1]) {
      rows.push(['-', base[left]]);
      left += 1;
    } else {
      rows.push(['+', edit[right]]);
      right += 1;
    }
  }
  for (; left < base.length; left += 1) { rows.push(['-', base[left]]); }
  for (; right < edit.length; right += 1) { rows.push(['+', edit[right]]); }
  return rows;
}

/* Redraws a card's diff box from the asset's stored edit. */
function peDrawDiff(card, asset) {
  var diffBox = pgOne('[data-mds-diff]', card);
  if (!diffBox) { return; }
  while (diffBox.firstChild) { diffBox.removeChild(diffBox.firstChild); }
  var entry = cpMdsEdits()[asset];
  if (!entry) {
    diffBox.hidden = true;
    return;
  }
  var rows = cpMdsDiffLines(peFileText(asset), entry.text);
  diffBox.hidden = false;
  if (rows === null) {
    diffBox.appendChild(pgMake('div', PE_HEAD, 'edited — too many lines to compare in this page; ' +
      'the full unified diff is written when ambit mds apply lands the edit'));
    return;
  }
  diffBox.appendChild(pgMake('div', PE_HEAD, 'compared with the file on disk: ' + rows.length +
    ' ' + countWord(rows.length, 'changed line', 'changed lines') +
    ' — the full unified diff is also written at apply time'));
  rows.slice(0, PE_SHOWN).forEach(function (row) {
    var added = row[0] === '+';
    diffBox.appendChild(pgMake('div', added ? 'mds-diff__add' : 'mds-diff__del', (added ? '+ ' : '− ') + row[1]));
  });
  if (rows.length > PE_SHOWN) {
    diffBox.appendChild(pgMake('div', PE_HEAD, '… not shown here: ' + (rows.length - PE_SHOWN) +
      ' more (the export bundle carries every changed line)'));
  }
}

/* Fills a card's text, label and diff. */
function peRefreshCard(card, asset) {
  var textBox = pgOne('[data-mds-text]', card);
  var label = pgOne('[data-mds-textlabel]', card);
  if (textBox) { textBox.textContent = peCurrentText(asset); }
  if (label) {
    label.textContent = cpMdsEdits()[asset] ?
      'showing your edited text (this browser) — the file on disk is unchanged' : 'the file as scanned';
  }
  peDrawDiff(card, asset);
}

/* Fills an editor; its read-back value becomes its base. */
function cpMdsFillTa(editor, asset) {
  editor.value = peCurrentText(asset);
  editor.dataset.base = editor.value;
}

/* True when a filled editor differs from its base. */
function peDirty(editor) {
  var base = editor.dataset.base;
  return base !== undefined && editor.value !== base;
}

/* Refreshes a view's cards; refills editors holding no draft. */
function cpMdsRefreshView(pivotView) {
  pgAll(PE_CARD, pivotView).forEach(function (card) {
    var asset = card.getAttribute(PE_CARD_ATTR);
    peRefreshCard(card, asset);
    var editor = pgOne(PE_AREA, card);
    if (editor && !peDirty(editor)) { cpMdsFillTa(editor, asset); }
  });
}

/* Shows a message in the card's save status for 2600 ms. */
function peStatus(card, message) {
  var status = pgOne('[data-mds-savestatus]', card);
  if (!status) { return; }
  status.textContent = message;
  status.hidden = false;
  var hideStatus = function () { status.hidden = true; };
  setTimeout(hideStatus, 2600);
}

/* Sets the edited badges and the export buttons from the stored edits. */
function peBadges() {
  var stored = cpMdsEdits();
  var tally = Object.keys(stored).length;
  pgAll(PE_CARD).forEach(function (card) {
    var badge = pgOne('[data-mds-changed]', card);
    if (badge) { badge.hidden = !stored[card.getAttribute(PE_CARD_ATTR)]; }
  });
  pgAll(PE_EXPORT).forEach(function (exporter) {
    exporter.disabled = tally === 0;
    exporter.textContent = tally > 0 ? 'Export edits to ' + PM_BUNDLE_NAME + ' (' + tally + ')' :
      'Nothing to export yet';
  });
}

/* Read: flips the reader, marks Read and Edit, refreshes the card when shown. */
function peRead(button) {
  var card = pgUp(button, PE_CARD);
  var reader = card ? pgOne(PE_PANEL, card) : null;
  if (!reader) { return; }
  reader.hidden = !reader.hidden;
  var editor = pgOne(PE_EDITOR, card);
  pgExpanded(button, !reader.hidden);
  pgExpanded(pgOne(PE_EDIT, card), !reader.hidden && !!editor && !editor.hidden);
  if (!reader.hidden) { peRefreshCard(card, button.getAttribute('data-mds-open')); }
}

/* Edit: shows the reader, flips the editor, fills it unless dirty. */
function peEdit(button) {
  var card = pgUp(button, PE_CARD);
  if (!card) { return; }
  var asset = button.getAttribute('data-mds-edit');
  var reader = pgOne(PE_PANEL, card);
  var editBox = pgOne(PE_EDITOR, card);
  var editor = pgOne(PE_AREA, card);
  if (reader) {
    reader.hidden = false;
    pgExpanded(pgOne(PE_OPEN, card), true);
  }
  peRefreshCard(card, asset);
  if (editBox) {
    editBox.hidden = !editBox.hidden;
    pgExpanded(button, !editBox.hidden);
    if (!editBox.hidden && editor && !peDirty(editor)) { cpMdsFillTa(editor, asset); }
  }
}

/* Save: drops or stores the edit; then status, card, badges. */
function peSave(button) {
  var card = pgUp(button, PE_CARD);
  var editor = card ? pgOne(PE_AREA, card) : null;
  if (!editor) { return; }
  var asset = button.getAttribute(PE_SAVE_ATTR);
  var d = (cpMdsData() || {})[asset];
  if (d && editor.value === d.text) {
    cpMdsRevert(asset);
    cpMdsFillTa(editor, asset);
    peStatus(card, PE_MATCHES);
  } else if (cpMdsSaveEdit(asset, editor.value) === false) {
    peStatus(card, 'Edits are not accepted for this asset');
    return;
  } else {
    cpMdsFillTa(editor, asset);
    peStatus(card, 'Saved in this browser — kept here until you export it');
  }
  peRefreshCard(card, asset);
  peBadges();
}

/* Undo: drops the edit, refills and refreshes the card, sets the badges. */
function peUndo(button) {
  var card = pgUp(button, PE_CARD);
  var asset = button.getAttribute(PE_UNDO_ATTR);
  cpMdsRevert(asset);
  if (card) {
    var editor = pgOne(PE_AREA, card);
    if (editor) { cpMdsFillTa(editor, asset); }
    peRefreshCard(card, asset);
  }
  peBadges();
}

/* Hands each matching button to the action on its click. */
function peWire(selector, action) {
  pgAll(selector).forEach(function (button) {
    pgOn(button, 'click', function () { action(button); });
  });
}

/* Sets the line cap, wires the buttons, sets the badges and export label. */
function peStart() {
  MDS_DIFF_CAP = 800;
  peWire(PE_OPEN, peRead);
  peWire(PE_EDIT, peEdit);
  peWire('[data-mds-save]', peSave);
  peWire('[data-mds-undo]', peUndo);
  peWire(PE_EXPORT, function () { cpMdsExportBundle(); });
  peBadges();
}
/* Navigation and start: routes the hash to a screen, lights its tab, wires deep and glossary jumps, then starts every part. */
var PN_TABS = '.cp-tb-tab[data-nav]';
var NAV = document.querySelectorAll(PN_TABS);

var PN_SCROLL_DELAY = 60;
var PN_GOTO = 'data-goto';

/* Shows the named screen, lights its tab and redraws the bar rows. */
function show(screenName) {
  pgAll(PG_SCREENS).forEach(function (screen) {
    screen.classList.toggle('on', screen.getAttribute('data-screen') === screenName);
  });
  var tabName = screenName.indexOf('audits-') === 0 ? 'audits' : screenName;
  NAV.forEach(function (tab) {
    var lit = tab.getAttribute('data-nav') === tabName;
    tab.classList.toggle(PG_ACTIVE_CLASS, lit);
    pgCurrent(tab, lit);
  });
  pcBarRedraw();
}

/* Old route names and the routes they now open. */
var LEGACY_ROUTES = {
  'map': 'audits/scans',
  'ratify': 'audits/ratify',
  'audits': 'audits/scans',
  'secretary': 'action-items'
};

/* The opening hash: the page's own first screen, else Home when drawn, else Overview. */
function cpDefaultHash() {
  if (typeof CP_OPEN_FIRST !== 'undefined' && CP_OPEN_FIRST) {
    return CP_OPEN_FIRST;
  }
  var homeSelector = 'section[data-screen="home"]';
  return document.querySelector(homeSelector) ? '#/home' : '#/overview';
}

/* Shows the screen the hash names; an old route name is replaced in the address bar and routed again. */
function route() {
  var prefix = '#/';
  var fallback = 'overview';
  var routeText = (location.hash || cpDefaultHash()).replace(prefix, '') || fallback;
  if (LEGACY_ROUTES.hasOwnProperty(routeText)) {
    location.replace(prefix + LEGACY_ROUTES[routeText]);
    return;
  }
  var screenName = routeText.replace('/', '-');
  var selector = 'section[data-screen="' + screenName + '"]';
  if (!document.querySelector(selector)) {
    screenName = fallback;
  }
  show(screenName);
}

/* Once the link's own route has run, scrolls to the panel it names inside the open screen. */
function pnWireDeepJump(link) {
  pgOn(link, 'click', function () {
    var panelKey = link.getAttribute(PN_GOTO);
    setTimeout(function () {
      var panel = pgOne(PG_OPEN_SCREEN + ' [data-panel="' + panelKey + '"]');
      if (panel) {
        panel.scrollIntoView();
      }
    }, PN_SCROLL_DELAY);
  });
}

/* Unfolds the open screen's glossary panel and scrolls it into view. */
function pnGlossaryJump() {
  var glossary = pgOne(PG_OPEN_SCREEN + ' [data-panel$=".glossary"]');
  if (!glossary) {
    return;
  }
  glossary.classList.remove('closed');
  pgFoldState(pgOne(PG_FOLD_BUTTON, glossary), true);
  glossary.scrollIntoView({ block: 'start', behavior: 'smooth' });
}

/* A glossary term runs the jump on click, and on Enter or the space key with the key's default prevented. */
function pnWireGlossaryTerm(term) {
  pgOn(term, 'click', pnGlossaryJump);
  pgOn(term, 'keydown', function (keyEvent) {
    if (keyEvent.key === 'Enter' || keyEvent.key === ' ') {
      keyEvent.preventDefault();
      pnGlossaryJump();
    }
  });
}

/* Routes now and on every hash change, then wires the deep jumps and the glossary terms. */
function pnStart() {
  pgOn(window, 'hashchange', route);
  route();
  pgAll('[data-goto]').forEach(pnWireDeepJump);
  pgAll('[data-goto-glossary]').forEach(pnWireGlossaryTerm);
}

pcStart();
pmStart();
paStart();
peStart();
pnStart();
""" + RATIFY_JS


def _ruled_by_map(run: dict) -> dict:
    """Return each ratified anchor's verbatim ruler name, ingest-recorded.

    @param run: one run's cockpit record, holding its ratified units (dict)
    @return: mapping of anchor to ruler name; an anchor with no recorded ruler is omitted (dict)
    """
    # tolerate a run with no ratified block or no units list at all
    return {u["anchor"]: u["ruled_by"]
            for u in (run.get("ratified") or {}).get("units") or []
            if u.get("ruled_by")}


def _ruled_anchors(run: dict) -> set:
    """Return the anchors that already carry a human ruling.

    @param run: one run's cockpit record, holding its ratified units (dict)
    @return: anchors whose ratified-unit status is "ratified" or "disputed" (set)
    """
    # only a ratified or disputed status counts as ruled; an open queue item does not
    return {u["anchor"] for u in (run.get("ratified") or {}).get("units") or []
            if u.get("status") in ("ratified", "disputed")}


def open_queue_count(run: dict) -> int:
    """Return a run's open (unruled) queue count — the same count the Ratify jump shows.

    @param run: one run's cockpit record (dict)
    @return: number of queue items whose anchor carries no ruling yet (int)
    """
    # queue_units splits by the same visibility rule the queue panels themselves apply, so this
    # count matches what a human actually sees there; only the queue half feeds it, the bulk half is
    # not this count's business
    _bulk, queue = queue_units((run.get("draft") or {}).get("units", []))
    ruled = _ruled_anchors(run)
    # count queue items whose anchor is absent from the ruled set
    return sum(1 for queued_unit in queue if queued_unit["anchor"] not in ruled)


def _audits_jumps(runs: list, active: str, depth: str = "auto") -> str:
    """Return the Audits Header's descent-jump row: Scans, Ratify, and Code library when it applies.
    Logic: sizes Scans and Ratify from run/queue totals, then adds a Code library jump only
    when a run carries a loadable symbols plane, counted to match what the boards below
    actually draw rather than the raw sum across every run on disk.

    @param runs: every run this cockpit loaded (list of dict)
    @param active: the jump name to mark current (str)
    @param depth: "auto" or "full", threaded to `_library_boards` so this jump's count never
        disagrees with the board it links to (str)
    @return: the descent nav markup, one `<nav>` of jumps (str)
    """
    n_runs = len(runs)
    n_open = sum(open_queue_count(run) for run in runs)
    # "94 open" beside a queue showing 5 — the sum spans every run; with
    # several runs the jump says so.
    scope = " · all runs" if n_runs > 1 else ""
    jumps = [("audits-scans", "#/audits/scans", "ic-map", "Scans",
              f'{n_runs} {count_word(n_runs, "run", "runs")}'),
             ("audits-ratify", "#/audits/ratify", "ic-scale", "Ratify",
              f"{n_open} open{scope}")]
    # only the runs that will actually draw a board feed this jump's count; the rest carry no
    # loadable symbols plane
    board_runs, _other = _library_boards(runs, depth)
    # Code library appears only when a run actually carries a loadable symbols plane, the same
    # conditional-existence law the screen itself follows
    if board_runs:
        # total files actually drawn on the boards below, never the raw per-run sum
        n_units = sum(len((run["symbols"] or {}).get("files") or [])
                     for run in board_runs)
        jumps.append(("audits-library", "#/audits/library", "ic-layers",
                      "Code library",
                      f'{n_units} {count_word(n_units, "unit", "units")}'))
    jump_parts = ['<nav class="cp-hero__jumps" aria-label="Audits destinations">']
    for name, href, icon, label, count in jumps:
        is_active = name == active
        jump_parts.append(f'<a class="cp-jump{" active" if is_active else ""}" '
                 f'data-ui-kind="nav" href="{href}"'
                 + (' aria-current="page"' if is_active else "")
                 + f'>{_icon(icon)}'
                 f'<span class="cp-jump__lbl">{esc(label)}</span>'
                 f'<span class="cp-jump__count">{esc(count)}</span></a>')
    jump_parts.append("</nav>")
    return "".join(jump_parts)


def _method(label: str, tip: str = "", jump: bool = False) -> str:
    """Render one method-badge pill (e.g. "MODELED", "MEASURED", "JUDGED").

    @param label: the badge word (str)
    @param tip: the badge's own explanation, shown as a hover title; omit for none — a bare
        badge with no tip reads as a hedge rather than a defined term (str)
    @param jump: when True, the badge is also a keyboard-operable jump to the screen's
        glossary, so the definition travels with the term (bool)
    @return: the badge's `<span>` markup (str)
    """
    # tip: the number's own explanation at first encounter — a bare
    # MODELED tag reads as a hedge or a dollar flag when its meaning lives
    # only on Finances. jump=True: the tag is also a keyboard-operable link
    # to the screen's glossary — definitions travel WITH the confusing
    # term, never only below the fold.
    title_attr = f' title="{esc(tip)}"' if tip else ""
    jump_attr = (' data-goto-glossary tabindex="0" role="link"' if jump else "")
    # title_attr/jump_attr are empty strings when absent, so this interpolates cleanly whether or
    # not either attribute applies
    return f'<span class="method {label.lower()}"{title_attr}{jump_attr}>{esc(label)}</span>'


def _fmt_tok(token_count) -> str:
    """Format a token count for display, abbreviated to K or M.

    @param token_count: the raw token count; falsy treated as zero (int | None)
    @return: "2.00M" style at or above one million, else whole "12K" style (str)
    """
    token_count = token_count or 0
    # two decimals once counts run in millions, whole thousands below
    return f"{token_count / 1e6:.2f}M" if token_count >= 1e6 else f"{token_count / 1e3:.0f}K"


def _run_repo(run: dict) -> str:
    """Return the repo a run scanned, from whichever artifact actually carries it.
    Logic: reads draft.repo first, falling back to scan_meta.repo for a deterministic run,
    whose draft is None by design — one accessor, so no call site reads the wrong artifact.

    @param run: one run's cockpit record (dict)
    @return: the repo path, or "" when neither artifact carries one (str)
    """
    # a deterministic run's draft is None by design; scan_meta.repo is its only repo record
    return str((run.get("draft") or {}).get("repo")
               or (run.get("scan_meta") or {}).get("repo") or "")


def _deterministic_card(run: dict) -> str:
    """Render the run-card for a free-plane-only run (`ambit scan --deterministic`).
    Logic: every number is MEASURED from results/symbols.json; the map-backed card's chips
    (duplication, ruling queue, gate posture) are omitted rather than shown as zero, since a
    zero would claim work this run never did.

    @param run: one run's cockpit record (dict)
    @return: the run-card markup (str)
    """
    symbols = run.get("symbols") or {}
    # a hostile scan artifact may carry non-dict entries; only real file records count
    files = [file_row for file_row in (symbols.get("files") or []) if isinstance(file_row, dict)]
    totals = symbols.get("totals") or {}
    symbol_count = totals.get("symbols")
    # a corrupted or missing symbol total (bool is an int subtype) falls back to a fresh count from
    # the files
    if isinstance(symbol_count, bool) or not isinstance(symbol_count, int):
        symbol_count = sum(len(file_row.get("symbols") or []) for file_row in files)
    repo = _run_repo(run)
    # normalize path separators before the substring check so a Windows-style path still matches
    tmp_note = ('<span class="mds-note"> (scanned from a temporary '
                'copy)</span>'
                if "/temp/" in repo.lower().replace("\\", "/") else "")
    return (f'<div class="runcard runcard--deterministic" '
            f'data-run-card="{esc(run["name"])}">'
            f'<div class="hd"><b>{esc(run["name"])}</b>'
            f'<span class="sub">{esc(repo)}{tmp_note}</span>'
            # this run's symbols already render in the Code library like any other's; the crosslink
            # is the only pointer this card gives
            f'<a class="crosslink" href="#/audits/library">open in '
            f'Library</a></div>'
            f'<div class="chips">'
            f'<div class="chip" data-ui-kind="data"><b>{esc(str(len(files)))}'
            f'</b><span>{count_word(len(files), "file", "files")} read</span></div>'
            f'<div class="chip" data-ui-kind="data"><b>{esc(str(symbol_count))}</b>'
            f'<span>{count_word(symbol_count, "symbol", "symbols")} measured</span></div>'
            f'<div class="chip" data-ui-kind="data"><b>free plane only</b>'
            f'<span>extract · cluster · roles · suggest not run — nothing '
            f'modeled, nothing to ratify</span></div>'
            f'</div></div>')


def _run_cards(runs: list) -> str:
    """Render the run-card list: name, repo, stat chips, and the delta story.
    Logic: the same object renders on Overview and the Scans inventory; a deterministic run
    delegates to its own honest card instead of this one.

    @param runs: every run this cockpit loaded (list of dict)
    @return: the concatenated run-card markup, one card per run (str)
    """
    runs_by_name = {run["name"]: run for run in runs}
    card_parts = []
    for run in runs:
        if run.get("deterministic"):
            card_parts.append(_deterministic_card(run))
            continue
        stats = (run.get("draft") or {}).get("stats", {})
        # the chip counts what the Audits screen will actually show as
        # findings — never the raw stats blob, which also counts
        # same-site phantoms.
        dup_clusters = (run.get("duplication") or {}).get("clusters")
        honest_clusters = (sum(1 for c in dup_clusters
                               if not _is_same_site(c))
                           if dup_clusters is not None
                           else stats.get("duplication_clusters", 0))
        repo = _run_repo(run)
        # a run scanned from a temp scratch copy would read as leaked debug
        # artifacts beside real runs, so the card says what it is.
        tmp_note = ('<span class="mds-note"> (scanned from a temporary '
                    'copy)</span>'
                    if "/temp/" in repo.lower().replace("\\", "/") else "")
        # harvest rejections (probe-namespace / repo-escape) are LOUD on
        # the surface, not just a key in raw extract.json — a false
        # positive on the scanned code must leave a visible trace
        # (styled as its own designed warn line below the chips rather than
        # an inline footnote)
        rejected = run.get("harvest_rejected") or []
        harvest_note = ""
        if rejected:
            reasons = ", ".join(sorted({x.get("reason") or "?"
                                        for x in rejected}))
            harvest_note = (f'<div class="artnote artnote--warn">'
                            f'{len(rejected)} '
                            f'{count_word(len(rejected), "unit", "units")} rejected at '
                            f'harvest ({esc(reasons)}) — names the engine '
                            f'refused to trust; see results/extract.json'
                            f'</div>')
        card_parts.append(f'<div class="runcard" data-run-card="{esc(run["name"])}">'
                  f'<div class="hd"><b>{esc(run["name"])}</b>'
                  f'<span class="sub">{esc(repo)}{tmp_note}'
                  f'</span>'
                  # router-safe jump (a native #anchor would re-route the
                  # hash router): data-goto carries the target panel key
                  f'<a class="crosslink" href="#/audits/scans" '
                  f'data-goto="audits.scans.findings.{esc(run["name"])}">'
                  f'open in Audits</a></div>')
        card_parts.append('<div class="chips">')
        # labels are literal chrome (never scanned data) and may carry
        # markup: the dup-rate is a FORMULA (distinct duplicate sites over
        # fingerprinted units), so it names its method like severity does
        # too; "structural families" matches Ratify's word for the same
        # count — one concept, one name everywhere.
        # the definition must be reachable FROM the term — the tooltip'd
        # labels and the MODELED tag are keyboard-operable jumps to the
        # screen's glossary (the .term idiom Ratify already taught)
        # each count chip reads its label by its own number: "1 unit", "2 units"
        n_units, n_families = stats.get("units", ""), stats.get("families", "")
        n_queue = open_queue_count(run)
        for value, label in [
                (n_units, count_word(n_units, "unit", "units")),
                (n_families,
                 '<span class="term" role="link" tabindex="0" '
                 'data-goto-glossary title="units sharing the same '
                 'structural shape, grouped by the scan">structural '
                 + count_word(n_families, "family", "families") + '</span>'),
                (f'{round(honest_dup_rate(run) * 100, 1)}%',
                 'in duplicate clusters '
                 + _method("MODELED", "computed from a formula, not "
                           "measured — this one: distinct duplicate "
                           "sites ÷ fingerprinted units", jump=True)),
                (honest_clusters,
                 count_word(honest_clusters, "duplicate cluster", "duplicate clusters")),
                # the OPEN count — the same number the Ratify jump shows,
                # so Overview and Ratify tell one story. "units"
                # spelled out: the burnline's "findings open" is a
                # DIFFERENT metric and the two must never read alike.
                (n_queue,
                 '<span class="term" role="link" tabindex="0" '
                 'data-goto-glossary title="the open advisory queue — '
                 'nothing changes until you export your rulings and '
                 'ingest them with ambit ratify">'
                 + count_word(n_queue, "unit needs", "units need") + ' your ruling'
                 '</span>'),
                # gate POSTURE, derived from data the payload already
                # carries. It describes what the gate can
                # ANSWER — never a verdict on the scanned code: OPEN =
                # there is a ratified map to answer REUSE from; CONTESTED
                # = only a draft, so every answer is still arguable. Fear
                # language holds — no alarm word lands on their repo.
                ("OPEN" if run.get("ratified") else "CONTESTED",
                 '<span class="term" role="link" tabindex="0" '
                 'data-goto-glossary title="'
                 + ('this run has a ratified map, so the gate can answer '
                    'a reuse question with your OFFICIAL map'
                    if run.get("ratified") else
                    'this run has no ratified map yet — only a draft — so '
                    'the gate can only answer from unratified work, and '
                    'every answer stays arguable until you ratify')
                 + '">gate — what it can answer</span>')]:
            card_parts.append(f'<div class="chip" data-ui-kind="data"><b>{esc(str(value))}</b>'
                      f'<span>{label}</span></div>')
        card_parts.append("</div>")
        if harvest_note:
            card_parts.append(harvest_note)
        changed = what_changed(run, runs_by_name)
        if changed:
            # the delta story repeats the modeled rate — same label
            # discipline at every render site
            tag = (" " + _method("MODELED", "computed from a formula, not "
                                 "measured — distinct duplicate sites ÷ "
                                 "fingerprinted units")) \
                if "duplication" in changed else ""
            card_parts.append(f'<div class="changed">changed since last scan — '
                      f'{esc(changed)}{tag}</div>')
        card_parts.append("</div>")
    return "".join(card_parts)


def _binding_assets(library) -> list:
    """Return the library assets that are instructions someone else controls.
    Logic: keeps assets with a type and a control field that were not auto-discovered, and
    excludes anything controlled by "the holder" (self-control is not binding) — one
    predicate shared by the Overview panel and the session-start hook so the two can never
    disagree about what binds.

    @param library: the cockpit's library assets, or falsy for none (list of dict | None)
    @return: the subset that binds this developer to someone else's decision (list of dict)
    """
    # binding requires: a real type, an actual controller, not auto-discovered, and controlled by
    # someone other than the holder; a discovered doc's front matter may claim a controller, but
    # that never counts as authored, binding instruction
    return [asset for asset in library or []
            if asset.get("mtype") and asset.get("control") and not asset.get("discovered")
            and str(asset["control"]).strip().lower() != "the holder"]


def _binding_island(library) -> str:
    """Emit the binding-assets data island the session-start hook reads.
    Logic: builds a name-keyed record of each binding asset, then escapes it as a JSON
    `<script>` island so it never closes the element.

    @param library: the cockpit's library assets, or falsy for none (list of dict | None)
    @return: the `<script>` data-island markup, or "" when nothing binds (str)
    """
    # one record per binding asset, keyed by name, for the hook to read without parsing markup
    data = {str(asset.get("name", "")): {
        "control": str(asset.get("control") or ""),
        "sha1": asset.get("sha1"),
        "locked": bool(asset.get("locked"))} for asset in _binding_assets(library)}
    if not data:
        return ""
    payload = script_json(data)
    return (f'<script type="application/json" id="cp-binding-data">'
            f'{payload}</script>')


def _binding_panel(library, cockpit_event_available: bool = False) -> str:
    """Render the "Changes that bind you" panel.
    Logic: lists each manager-set instruction with who controls it and its version; never
    claims to know what is unseen (that lives in the viewer's own browser); names the
    acknowledgment ledger command only when this build's own engine tree carries
    tools/cockpit_event.py.

    @param library: the cockpit's library assets, or falsy for none (list of dict | None)
    @param cockpit_event_available: whether this build's own engine tree (never --repo-root)
        carries tools/cockpit_event.py, gating whether the ledger command renders (bool)
    @return: the panel's inner markup, or "" when nothing binds (str)
    """
    binding = _binding_assets(library)
    if not binding:
        return ""
    row_parts = ['<p class="sub">Instructions someone else controls. A manager may '
         'always decide for you — and never silently: each row names who '
         'decided it and the version you are looking at.'
         + (' Acknowledging is itself a recorded event, so they know you '
            'know.' if cockpit_event_available else '')
         + '</p>',
         '<div class="binding__none" hidden>Nothing new binds you — you '
         'have acknowledged every instruction here at its current '
         'version.</div>']
    for asset in binding:
        name = str(asset.get("name", ""))
        sha = str(asset.get("sha1") or "")
        row_parts.append(
            f'<div class="bindrow" data-binding="{esc(name)}" '
            f'data-sha1="{esc(sha)}">'
            f'<div class="hd"><b>{esc(name)}</b>'
            f'<span class="sub">set by {esc(str(asset.get("control")))}'
            + (" · locked to you" if asset.get("locked") else "")
            + f'</span><span class="count">version '
              # short (7-char) sha for display; falls back to "unknown" when sha1 is absent
              f'{esc(sha[:7] or "unknown")}</span>'
            f'<button type="button" class="bindack" '
            f'data-ack="{esc(name)}">Acknowledge</button></div>'
            # the page writes NOTHING: acknowledging records it for this
            # browser, and — ONLY when this build's own ENGINE TREE
            # actually has tools/cockpit_event.py (a dev-only script that
            # never ships in the wheel; gated on the engine's own tree,
            # never on --repo-root) — hands over the one line that
            # appends the event to the ledger the manager's feed reads
            # (same export→ingest pattern as rulings and MD edits). Absent
            # that script, the acknowledge sentence stands alone: it is
            # already true by itself, and naming a command a wheel
            # customer does not have would be a false honesty claim. The
            # command is worded cwd-relative ON PURPOSE (rendering an
            # absolute path into shareable HTML would leak a local path) --
            # the cwd-relativity a bare `python tools/cockpit_event.py`
            # command would otherwise leave implicit is instead fixed IN
            # WORDS, "from the repository root".
            + (f'<div class="ev">acknowledging records it in this browser; '
               f'to put it on the record your manager reads, run this '
               f'from the repository root: '
               f'<code>python tools/cockpit_event.py --type acknowledged '
               f'--asset {esc(name)} --sha1 {esc(sha)} --title '
               f'"acknowledged {esc(name)}"</code></div>'
               if cockpit_event_available else
               '<div class="ev">acknowledging records it in this '
               'browser.</div>')
            + f'</div>')
    return "".join(row_parts)


def _overview(runs, events, damaged=None, library=None,
             cockpit_event_available: bool = False) -> str:
    """Render the Overview screen: run cards, damaged runs, bindings, and IDE events.

    @param runs: every run this cockpit loaded (list of dict)
    @param events: IDE session events read from events.jsonl (list of dict)
    @param damaged: runs that could not be read, or None for none (list of dict | None)
    @param library: the cockpit's library assets, or None for none (list of dict | None)
    @param cockpit_event_available: whether this build's engine tree carries
        tools/cockpit_event.py, gating the binding panel's ledger command (bool)
    @return: the Overview screen's full markup (str)
    """
    damaged = damaged or []
    event_parts = ['<p class="sub">the latest events your own tools append to '
          'events.jsonl next to the runs, one JSON line each; this page shows '
          'them.</p>']
    if events:
        event_parts.append('<div class="events"><ul>')
        # newest 20 events, most recent first
        for event in list(events)[-20:][::-1]:
            event_parts.append(f'<li><span class="ts">{esc(str(event.get("ts", "")))}'
                      f'</span><b>{esc(str(event.get("type", "")))}</b> — '
                      f'{esc(str(event.get("title", "")))}'
                      + (f' <span class="sub">({_fmt_tok(event.get("tokens"))} '
                         f'tokens · metered)</span>'
                         if event.get("tokens") else "")
                      + "</li>")
        event_parts.append("</ul></div>")
    else:
        event_parts.append('<p class="empty">no IDE events yet — this panel shows '
                  'the events in events.jsonl next to the runs.</p>')

    if runs:
        runs_panel = _panel("overview.runs", "Scan runs on this disk",
                            "ic-grid", _run_cards(runs), count=len(runs))
    else:
        # first-run state: a newcomer with an empty runs dir gets told
        # exactly what to do, not an empty inventory.
        welcome = (
            '<p class="facts">no scan runs on this disk yet — this '
            'page is waiting for its first audit. Three steps:</p>'
            '<div class="later">1 · Point the scanner at a repository: '
            '<code>ambit scan &lt;repo&gt; --out '
            'scans/myrepo</code> — read-only; it never writes into the '
            'repository.</div>'
            '<div class="later">2 · When a stage awaits LLM results, the '
            'command prints the exact three steps (run the workflow '
            'script, harvest its journal, re-run the scan).</div>'
            '<div class="later">3 · Rebuild this page: <code>ambit '
            'cockpit --runs scans</code> — your runs appear here, read '
            'as audits.</div>')
        runs_panel = _panel("overview.welcome", "Your first scan — "
                            "start here", "ic-map", welcome)
    damaged_panel = ""
    if damaged:
        damaged_parts = []
        for damaged_run in damaged:
            damaged_parts.append(f'<div class="runcard runcard--err" '
                      f'data-run-error="{esc(damaged_run.get("name", ""))}">'
                      f'<div class="hd"><b>{esc(damaged_run.get("name", ""))}</b>'
                      f'<span class="mds-note">could not be read — '
                      f'{esc(str(damaged_run.get("error", "")))}</span></div></div>')
        damaged_panel = _panel("overview.damaged", "Runs that could not be "
                           "read", "ic-eye", "".join(damaged_parts),
                           count=len(damaged))
    binding_html = _binding_panel(library, cockpit_event_available)
    binding_panel = (_panel("overview.binding", "Changes that bind you",
                         "ic-lock", binding_html,
                         count=binding_html.count('class="bindrow"')) if binding_html else "")
    n_det = sum(1 for r in runs if r.get("deterministic"))
    det_note = (f' {n_det} deterministic — the free plane only, nothing '
                f'modeled or ratifiable there.' if n_det else '')
    return (_hero("overview", "Overview",
                  f'{len(runs)} {count_word(len(runs), "scan run", "scan runs")} '
                  f'on this disk — every count read '
                  f'from {count_word(len(runs), "its", "their")} artifacts just now.{det_note} The '
                  f'duplication % is '
                  + _method("MODELED") + ': distinct duplicate sites ÷ '
                  'fingerprinted units — a formula, not a raw read.')
            + runs_panel + damaged_panel + binding_panel
            + _panel("overview.events", "IDE session events", "ic-signal",
                     "".join(event_parts), count=len(events))
            + _glossary_panel("overview"))


# scale caps (honest, noted — never a silent truncation)
_FINDINGS_CAP = 30
_FAMILIES_CAP = 60
# residue is severity 0, so a severity cap always cuts it FIRST — the one
# success story on the page would be named in the burn-down and then
# nowhere to be found. Residue is capped on its own, small, in the same
# idiom.
_RESIDUE_CAP = 10


def superseded_runs(runs: list) -> set:
    """Return the names of runs superseded by a later delta scan of the same repo.
    Logic: a run is superseded when another run names it as its baseline_name — read
    straight from the runs' own data, never from dates or names.

    @param runs: every run this cockpit loaded (list of dict)
    @return: the superseded runs' names — a name in this set had its rulings carried forward
        by its successor for every unit whose code did not move (keyed by anchor), so that
        run's queue is settled history, not open work (set of str)
    """
    # a name is superseded only when it is BOTH cited as someone's baseline and still a loaded run
    return {run.get("baseline_name") for run in runs
            if run.get("baseline_name")} & {run["name"] for run in runs}



# ── GLOSSARY: a folded "What these words mean" Panel per dense screen —
# closed by default so the clean surface survives; hover tooltips stay as
# a bonus, never the only path. Terms are the ones a first-time reader is
# likely to stumble on, defined in the same plain voice the heroes use.
_GLOSSARY = {
    "overview": [
        ("Run", "one scan of one codebase — every card on this screen "
         "is a run, read fresh from its artifacts."),
        ("Unit", "one reusable piece of code the scan fingerprinted — a "
         "function, a template, a query helper."),
        ("Structural family", "units sharing the same structural shape, "
         "grouped automatically by the scan."),
        ("Duplicate cluster", "a group of near-identical copies of one "
         "unit living in different places."),
        ("MODELED", "computed by a formula (shown where the number "
         "renders), not measured directly and never a paid cost."),
        ("Needs your ruling", "the open advisory queue — nothing changes "
         "until you export your rulings and ingest them."),
    ],
    "audits-scans": [
        ("Finding", "one duplicate cluster read as an audit finding: "
         "copies, areas touched, evidence, and a status that burns "
         "down as work lands."),
        ("Severity", "copies × areas — a MODELED score of consolidation "
         "leverage, not a danger grade."),
        ("MODELED", "computed by a formula (shown where the number "
         "renders), not measured directly and never a paid cost."),
        ("Statuses", "open → partially ruled → ruled as humans decide; "
         "merge built — awaiting deploy when a reviewed change set "
         "exists (written by the ambit merge command a human ran — "
         "never by this page); merge regressed if a landed "
         "consolidation ever duplicates again."),
        ("Consolidation landed", "the copies no longer cluster — the "
         "finding leaves this list and the burn-down line counts the "
         "success."),
        ("Same-site scan artifact", "units that described one code site "
         "more than once — counted and named, never silently dropped, "
         "and never a finding."),
        # the delegation vocabulary
        ("JUDGED", "an assistant read the code and recorded its "
         "judgement about shape; not a measurement — no instrument "
         "counted it. Contrast MEASURED (an instrument counted it) and "
         "MODELED (a formula computed it). Every delegation edge on "
         "this screen is JUDGED."),
        ("Delegates to", "the assistant judged that this unit hands its "
         "shape to the named definition instead of defining its own — "
         "a JUDGED edge, never an observed include or call. A unit "
         "with no edge is not one nothing leans on: the code simply "
         "did not make a delegate visible."),
        ("Itself specializes", "said of a definition that other units "
         "delegate to, when the assistant judged that it in turn hands "
         "its own shape to a more basic definition — a variant built "
         "on a base. The same kind of JUDGED edge, one level up."),
        ("Named but not mapped", "the judged delegate matches no unit "
         "anchor in this scan — an external definition, or a spelling "
         "the exact-text join cannot match. The page never guesses a "
         "match."),
    ],
    # the Code library glossary row: "Unit · Symbol · Access gate
    # · MEASURED · Coverage · Inbound edge · Unlinked".
    "audits-library": [
        ("Unit", "one file the scan read — the unit of code; its id, "
         "and the `?u=` value of any link to it, is this same path."),
        ("Symbol", "one function, method, class or DDL object a "
         "deterministic grammar found declared in a unit — no LLM read "
         "this file to find it."),
        ("Access gate", "which check (if any) a matched rule found "
         "guarding this file, from the scan's own config — never the "
         "anti-duplication `gate` command; that word means something "
         "else entirely in this engine. It is always the base credential "
         "of the FIRST door below."),
        ("Door", "one alternative way to pass this unit's entry gate — "
         "a base credential plus any qualifiers it requires together, "
         "shown as one chip (`staff+origin+csrf`). Any ONE door "
         "listed admits the request; more than one chip means more "
         "than one way in, in the order the code checks them."),
        ("Refinement", "a plain-words note for a real access shape a "
         "door LIST cannot express on its own — a check graduated by "
         "request method, a scope chosen at runtime, or a narrower "
         "door further inside the file. Never a second grammar: read "
         "it, it is not chippable or greppable the way a door is."),
        ("MEASURED", "read by a named instrument (the extractor and its "
         "version) — never a formula, never a judgement, never a guess."),
        ("Coverage", "exactly what this instrument read, skipped and "
         "could not see, in its own words — the indicator below does "
         "not exist without it."),
        ("Inbound edge", "a resolved include, script reference or call "
         "site that points AT this unit, counted once per source — "
         "derived, never collected twice."),
        ("Unlinked", "no inbound edge was observed for this unit across "
         "everything the instrument covered — a review queue, never a "
         "proven-dead list: a dynamic loader is invisible to static "
         "reading."),
    ],
    "library": [
        ("MD", "an instruction file that governs how the AI works — "
         "AGENTS.md is one; together they are the instruction fabric."),
        ("Binds", "WHO an instruction applies to: personal, team, or "
         "organizational."),
        ("Controlled by", "who may change it — the control edge; "
         "reading and controlling are different rights."),
        ("Manager-set — immutable to the holder", "you can read it; "
         "your manager changes it. The lock is the product, not a "
         "missing feature."),
        ("Edit lifecycle", "an edit lives in this browser, exports as "
         "one bundle, and reaches the file only when your IDE "
         "assistant applies it — versioned, diffed, reversible."),
    ],
    # the Home screen's glossary rows.
    "home": [
        ("Portal", "this screen — the tiles and groups your team declared "
         "in portal.json; nothing here was hand-built into the page."),
        ("Group", "one box of tiles your team named. Hide or show it from "
         "the Blocks control; the choice is yours alone and lives in this "
         "browser."),
        ("Link tile", "a link your team declared. It carries no count — a "
         "link has nothing to count, and a zero here would be a number "
         "about nothing."),
        ("Docs root", "a folder of markdown files this page read. It "
         "reads them; it never writes into them."),
        ("MEASURED / MODELED", "measured = read from an instrument, named "
         "where it renders. Modeled = computed by a formula, shown where "
         "it renders, and never a paid cost."),
    ],
}


def _glossary_panel(screen: str) -> str:
    """Render a screen's "What these words mean" glossary panel.

    @param screen: the screen key indexing `_GLOSSARY` (str)
    @return: the glossary Panel's markup, closed by default (str)
    """
    # one <dt>/<dd> pair per row of the screen's glossary
    rows = "".join(f"<dt>{esc(term)}</dt><dd>{esc(definition)}</dd>"
                   for term, definition in _GLOSSARY[screen])
    return _panel(f"{screen}.glossary", "What these words mean", "ic-book",
                  f'<dl class="glossary">{rows}</dl>', closed=True)

# the carried merge states in plain words — status value → (pill label,
# pill definition). "built" is the JSP-merge situation: reviewed change
# set exists, sites still duplicated until the deploy discipline lands it.
_CARRY_LABEL = {
    # a landed consolidation leaves N pages that are
    # pure wrappers of one shared fragment, and the scanner honestly
    # re-clusters them at similarity 1.0 forever. That is the SUCCESS,
    # not a defect — it says so, and it never counts as open work.
    "residue": (
        "consolidation residue — intended structure",
        "these pages are now pure wrappers of one shared fragment — the "
        "shape a landed consolidation leaves behind, re-found by every "
        "scan; there is nothing here to merge"),
    "merge-built": (
        "merge built — awaiting deploy",
        "the reviewed change set exists; the sites stay duplicated "
        "until it lands through the deploy discipline"),
    "merge-regressed": (
        "merge regressed — duplicated again",
        "this consolidation landed once and the duplication returned — "
        "it needs eyes"),
}


def _residue_note(finding: dict, run: dict) -> str:
    """Render a residue finding's own line: the fragment its members now wrap.
    Logic: links to the landed merge record whose ambit-shared-<cluster id>.jspf naming
    convention matches this fragment's path; an unmatched residue claims nothing.

    @param finding: one finding row, status "residue" (dict)
    @param run: the run the finding belongs to, holding `merge_carry` (dict)
    @return: the residue's evidence-line markup, the wrapped fragment rendered verbatim, never
        paraphrased (str)
    """
    fragment = str(finding.get("residue_of") or "")
    landed = ""
    for record in run.get("merge_carry") or []:
        cluster_id = str(record.get("cluster_id") or "")
        # a naming-convention match only, never a guarantee — ambit merge writes the fragment as
        # ambit-shared-<cluster id>.jspf, so the cluster id token appearing in the fragment's path
        # is the whole link
        if cluster_id and record.get("status") == "landed" and cluster_id in fragment:
            landed = (f' — the consolidation <b>{esc(cluster_id)}</b> landed'
                      + (f' (from {esc(str(record.get("from")))})'
                         if record.get("from") else "")
                      + ', and these are the wrapper pages it left')
            break
    return (f'<div class="ev">every page here is now a pure wrapper of '
            f'<code>{esc(fragment)}</code>{landed}. Nothing to merge — merging '
            f'them would wrap a wrapper.</div>')


# ── a finding a REFACTOR renumbered ────────────────────────────────────────
# One finding can wear several numbers over time, because identity carries
# by member ANCHOR and a refactor that moves every anchor mints a new number.
# The fresh number is correct (a ruling on the old anchors cannot cover new
# code) and it is also why the SAME finding reads as new on every screen that
# shows only the number.
#
# The presentation is a CHIP for scanning plus a SENTENCE in the row. Hover
# alone would not do: a title= tooltip is unreachable on touch and invisible
# in a screenshot, and this line has to survive both. Nor would a fold: a
# story that explains why the number is not what you expect cannot start
# folded, because a reader who trusts the number never opens it. The chip is
# the handle; the sentence carries the story and the no-carry law in the
# same breath.
def _succession_chip(finding: dict, succession: dict | None = None) -> str:
    """Render the succession chip: "was <old id>", naming whether its ruling carried.
    Logic: an absent `succeeds` field renders nothing, never a ghost chip; the tail names
    whether the predecessor's ruling is known to have carried forward.

    @param finding: one finding row (dict)
    @param succession: this finding's succession record from `succession_of`, or None (dict | None)
    @return: the chip markup, or "" when the finding has no predecessor (str)
    """
    old = str(finding.get("succeeds") or "")
    if not old:
        return ""
    # named ONLY where the ruling is visible on this page — see the note
    # "was <old id>" alone reads as a cosmetic rename; tail states what does NOT inherit so a reader
    # doesn't stop at the chip believing nothing changed
    tail = ("that ruling did not carry" if (succession or {}).get("ruled_in")
            else "nothing carried across")
    return (f'<span class="succ" title="renumbered by a refactor — '
            f'provenance only; nothing carries across">was {esc(old)} — '
            f'{tail}</span>')


def _fp(value) -> str:
    """Return `value` when it is a genuinely usable fingerprint, else "".
    Logic: only a non-empty, non-bool string counts as identity; an int, a bool, a dict or
    an empty string all mean no usable fingerprint.

    @param value: the raw stats value to validate, hostile input assumed (Any)
    @return: `value` unchanged when it is a non-empty, non-bool str, else "" (str)
    """
    # non-empty string only; bool excluded explicitly, matching the same guard used on the int-typed
    # fingerprint fields elsewhere
    return value if isinstance(value, str) and value and not isinstance(value, bool) else ""


# The config values that can renumber a cluster. They are per-run DATA,
# not code, so the engine fingerprint is blind to every one of them — two
# scans can share an identical fingerprint and still renumber because one
# of these moved. Two groups, both load-bearing:
#   * the clustering knobs, read straight into build_duplication and fed
#     to assign_cluster_ids -- the function that decides `succeeds`;
#   * pipeline's OWN _SEMANTIC_CFG_KEYS (imported, never re-listed here --
#     a second copy would drift): when any of these differs the cached-
#     units path is off, every file is re-extracted, and a drifted hook is
#     a drifted anchor. `models` is in that set, which is why a model
#     change renumbers too.
_CLUSTERING_KEYS = ("dup_threshold", "dup_window", "dup_shingle_k",
                    "dup_max_posting")

_SETTINGS_CLAUSE = ("This run's <b>scan settings</b> differ from the "
                    "baseline's, and that alone can renumber a cluster.")


def _clustering_cfg(run: dict) -> dict | None:
    """Return the settings that can renumber a cluster, or None when this run carries no config.
    Logic: combines the clustering knobs with pipeline's own semantic config keys, then reads
    only the ones this run's config actually carries.

    @param run: one run's cockpit record, or falsy for none (dict | None)
    @return: the present clustering/semantic settings, or None when absent or empty (dict | None)
    """
    from .pipeline import _SEMANTIC_CFG_KEYS
    # tolerate a falsy run and a missing scan_meta on the way to config
    config = ((run or {}).get("scan_meta") or {}).get("config")
    if not isinstance(config, dict):
        return None
    keys = _CLUSTERING_KEYS + tuple(_SEMANTIC_CFG_KEYS)
    # only the keys this run's config actually carries; an absent key is never compared
    return {key: config.get(key) for key in keys if key in config} or None


def settings_moved(run: dict, base: dict | None) -> bool:
    """Return whether this run's clustering settings differ from its baseline's.
    Logic: true only when BOTH runs carry settings and they differ — "not comparable" is
    never reported as "equal".

    @param run: the run being checked (dict)
    @param base: its baseline run, or None when not loaded (dict | None)
    @return: True only when both carry settings and they differ (bool)
    """
    mine, theirs = _clustering_cfg(run), _clustering_cfg(base)
    # both sides must be truthy AND unequal; an absent side never trips this true
    return bool(mine and theirs and mine != theirs)


def engine_verdict(run: dict) -> str:
    """Return whether the same engine code read this run and its baseline.
    Logic: compares the engine's own content fingerprint on both artifacts — never the run's
    config, dependencies, interpreter, or LLM — reading only the SUCCESSOR's own record, which
    may cite a baseline this cockpit never loaded.

    @param run: the run being checked, holding `duplication.stats` (dict)
    @return: one of "same" (identical engine .py bytes — rules out an engine-CODE change only,
        never a config or repository change), "differs" (some byte differed, may not touch
        clustering), "baseline-unstamped" (baseline carries no identity to compare), or
        "unknown" (no usable fingerprint on one or both sides) (str)
    """
    # tolerate a run with no duplication stats at all
    stats = ((run.get("duplication") or {}).get("stats") or {})
    mine = _fp(stats.get("engine_fingerprint"))
    # this run's own engine fingerprint is unusable — nothing on this side to compare against
    if not mine:
        return "unknown"
    # true whether the baseline predates the stamp or its stats simply could not be read; the two
    # causes are indistinguishable here, so the rendered wording never claims "predates" as fact
    if stats.get("baseline_engine_fingerprint_absent"):
        return "baseline-unstamped"
    theirs = _fp(stats.get("baseline_engine_fingerprint"))
    # the baseline's fingerprint is unusable — nothing to compare against
    if not theirs:
        return "unknown"
    # a byte-for-byte compare: even a comment-only edit to a module that cannot touch clustering
    # flips this to "differs"
    return "same" if theirs == mine else "differs"


# The cause clause, per verdict. Deliberately not symmetric: equality of a
# content hash is proof the engine's own CODE did not move — never that
# "the instrument" as a whole stood still, which the config half of this
# surface exists to qualify — while inequality is only the absence of that
# proof.
_CAUSE = {
    # A branch that stops after ruling the engine out invites the reader
    # to finish the sentence himself, and the completion he reaches is
    # "so it must be the code" — the one claim this digest cannot make.
    # So each of these forecloses its own worst completion. Neither costs
    # anything against the page-weight ceiling: that budget is measured on
    # the all-UNKNOWN shape, where neither branch renders.
    "same": ('Both scans were read by the <b>same engine code</b> — '
             'identical fingerprint — so an engine change does not explain '
             'this one. That is not proof your code moved: the fingerprint '
             'covers this tool, never your repository.'),
    "differs": ('A <b>different engine</b> read each scan, and an engine '
                'change alone can renumber a cluster, so the instrument '
                'cannot be ruled out here — but a fingerprint moves on any '
                'changed byte, most of which touch nothing, so this scan '
                'cannot tell which side moved.'),
    "baseline-unstamped": ('Why the anchors changed, this scan cannot tell: '
                           'the earlier scan carries no engine identity to '
                           'compare against, so the code may have moved, or '
                           'the two engines may differ.'),
    "unknown": ('Why the anchors changed, this scan cannot tell: the code '
                'may have moved, or this run\'s engine may read anchors '
                'differently from the baseline\'s.'),
}


def _succession_note(finding: dict, succession: dict | None = None) -> str:
    """Render a renumbered finding's own sentence: old id, why it moved, what did not carry.
    Logic: names the predecessor id, cites the engine/settings cause via `_CAUSE`, and states
    that nothing carried across — naming the run a ruling was made in only when this cockpit
    actually holds that baseline and can see the ruling.

    @param finding: one finding row (dict)
    @param succession: this finding's succession record from `succession_of`, or None (dict | None)
    @return: the succession-note markup, or "" when the finding has no predecessor (str)
    """
    old = str(finding.get("succeeds") or "")
    if not old:
        return ""
    # named only when this cockpit actually holds the baseline and can see a ruling on it; an
    # unknown is never rendered as fact
    where = str((succession or {}).get("ruled_in") or "")
    ruled = (f' <b>{esc(old)} was ruled in {esc(where)}, and that ruling '
             f'did not carry here</b> — so this finding is asking you '
             f'again.' if where else "")
    # Cluster membership moves for two different reasons, and an artifact alone
    # cannot tell them apart: the SCANNED code moved, or the ENGINE's own line
    # resolution moved (duplication.py's same-site collapse key and its snippet
    # stop-lines both read a resolved line, and an engine upgrade can change how
    # it resolves). On a byte-identical checkout an engine upgrade alone can
    # retire and mint ids.
    # Telling the two causes apart needs an engine identity, which is why this
    # row reads engine_identity.py: on a stamped pair it states the cause, and
    # on an unstamped one it can only report a file-set match. See
    # engine_verdict() above for why the two branches are not symmetric.
    # an unrecognized or missing cause code falls back to the "unknown" telling
    cause = _CAUSE.get((succession or {}).get("cause") or "unknown",
                       _CAUSE["unknown"])
    if (succession or {}).get("settings_moved"):
        cause += " " + _SETTINGS_CLAUSE
    elif (succession or {}).get("cause") == "same":
        # the specific beats the generic: this only runs when the settings
        # did NOT move, so it names the channels still open rather than
        # leaving the denial with nowhere to go
        cause += (" A tuning setting or a re-read hook can shift a cluster "
                  "too, and neither is in the fingerprint.")
    return (f'<div class="ev succ-note">Renumbered — a new number here is '
            f'not necessarily a new finding. This cluster covers the same '
            f'FILES <b>{esc(old)}</b> did; that file match is the whole '
            f'link, so the two may not describe the same code inside them. '
            f'{cause} Nothing carries across a '
            f'renumbering: a ruling, a merge record or a ratification made '
            f'on {esc(old)} does not cover this code.{ruled}</div>')


def succession_of(run: dict, runs_by_name: dict) -> dict:
    """Map each renumbered cluster id to its predecessor and ruling/cause context.
    Logic: joins this run's clusters to its baseline's by `succeeds`, checks whether any
    member of the predecessor cluster already carries a ruling, and carries the run-level
    engine verdict and settings-moved flag onto every entry.

    @param run: the run whose clusters may cite a predecessor (dict)
    @param runs_by_name: every loaded run keyed by name, used to find the baseline (dict)
    @return: cluster id -> {"was": predecessor id, "ruled_in": baseline run name or "",
        "cause": engine_verdict() result, "settings_moved": bool} (dict)
    """
    out = {}
    # an empty baseline name looks up nothing, same as carrying no baseline at all
    base = runs_by_name.get(run.get("baseline_name") or "")
    base_ruled = _ruled_anchors(base) if base else set()
    # keyed by cluster id as str, matching the str-typed succeeds field that looks it up
    base_clusters = {str(cluster.get("id")): cluster for cluster in
                     ((base or {}).get("duplication") or {}).get("clusters")
                     or []}
    # the engine verdict is a fact about the RUN, not about any one
    # cluster, so it is computed once and carried on every entry — one
    # snapshot, two renderings (this row and report.py's ratify card),
    # never two spellings.
    cause = engine_verdict(run)
    moved = settings_moved(run, base)
    for cluster in (run.get("duplication") or {}).get("clusters") or []:
        old = str(cluster.get("succeeds") or "")
        if not old:
            continue
        predecessor_cluster = base_clusters.get(old)
        # ruled only when the predecessor cluster exists and at least one of its members already
        # carries a ruling
        ruled = bool(predecessor_cluster) and any(member["anchor"] in base_ruled
                                 for member in predecessor_cluster.get("members") or [])
        out[str(cluster["id"])] = {"was": old,
                             "ruled_in": base["name"] if ruled else "",
                             "cause": cause,
                             "settings_moved": moved}
    return out


def _repo_short(run: dict) -> str:
    """Return a run's repo as its short (base) name, for per-run panel titles.

    @param run: one run's cockpit record (dict)
    @return: the repo's final path component, or "" when the run carries no repo (str)
    """
    # normalize to forward slashes first so PurePosixPath reads a Windows-style path's last
    # component correctly
    repo = _run_repo(run).replace("\\", "/")
    return PurePosixPath(repo).name if repo else ""


def _run_title(label: str, run: dict) -> str:
    """Return a per-run panel title: label, the run's name, and its short repo when known.

    @param label: the panel's own label, e.g. "Delegation" or "Findings" (str)
    @param run: one run's cockpit record (dict)
    @return: "<label> — <run name>", with " · <short repo>" appended when the run carries one (str)
    """
    short = _repo_short(run)
    # short-repo suffix only when there is one; no dangling separator otherwise
    return f'{label} — {run["name"]}' + (f' · {short}' if short else "")


# the delegation surface. `parent` is the ONLY relationship edge Ambit
# carries — an LLM's judgement about shape, named by the roles stage "when
# the code makes it visible". Three caps, the standard idiom (largest
# first, every omission states its exact remainder, --depth full draws
# everything):
_OWNERS_CAP = 40
_DANGLING_CAP = 10


def delegation_of(run: dict) -> dict | None:
    """Derive one run's delegation picture from its draft units, pure counting.
    Logic: joins each unit's `parent` to another unit's exact anchor text; an unmatched
    parent is dangling data, never a guessed match.

    @param run: one run's cockpit record, holding draft units (dict)
    @return: None when no unit carries a parent edge, else a dict with units_total, n_edges,
        n_resolved, n_dangling, n_none (int counts), owners (list of (anchor, [dependent
        anchors]), most-leaned-on first), dangling (list of (unmatched parent name, count),
        most-named first), by_anchor (anchor -> unit dict), and anchors (set of every unit
        anchor) (dict | None)
    """
    units = (run.get("draft") or {}).get("units", [])
    # only units that actually declared a parent enter the delegation picture at all
    with_parent = [unit for unit in units if unit.get("parent")]
    if not with_parent:
        return None
    anchors = {unit["anchor"] for unit in units}
    deps_of, dangling = {}, {}
    # the join is EXACT anchor text — a guessed match is worse than none; a parent matching no
    # anchor tallies as dangling: honest data for an external definition or an unmatched spelling,
    # and the two are indistinguishable here
    for unit in with_parent:
        if unit["parent"] in anchors:
            deps_of.setdefault(unit["parent"], []).append(unit["anchor"])
        else:
            dangling[unit["parent"]] = dangling.get(unit["parent"], 0) + 1
    # total dependents across every resolved owner
    n_resolved = sum(len(dependents) for dependents in deps_of.values())
    # most-leaned-on owner first (most dependents), ties broken alphabetically
    owners = sorted(deps_of.items(), key=lambda pair: (-len(pair[1]), pair[0]))
    by_anchor = {unit["anchor"]: unit for unit in units}
    return {"units_total": len(units), "n_edges": len(with_parent),
            "n_resolved": n_resolved, "n_dangling": len(with_parent) - n_resolved,
            "n_none": len(units) - len(with_parent), "owners": owners,
            # most-named dangling target first, ties broken alphabetically
            "dangling": sorted(dangling.items(),
                               key=lambda pair: (-pair[1], pair[0])),
            "by_anchor": by_anchor, "anchors": anchors}


def _deleg_explainer(delegation: dict) -> str:
    """Render the folded "What is this?" plain-words explainer for the delegation panel.
    Logic: builds its worked example from this run's own biggest owner and a real dependent
    unit, never canned copy; degrades to no example when nothing resolved.

    @param delegation: this run's delegation picture, as returned by `delegation_of` (dict)
    @return: the explainer `<details>` markup (str)
    """
    example = ""
    if delegation["owners"]:
        owner_anchor, deps = delegation["owners"][0]
        count = len(deps)
        # teach with a plain filler where one exists — a VARIANT owner as
        # the example would fold two concepts into the first sentence
        # first non-owner dependent, so the example doesn't conflate "delegates to" with "itself
        # specializes"; falls back to the first dependent when every one is itself an owner
        ex_dep = next((anchor for anchor in deps
                       if (delegation["by_anchor"].get(anchor) or {}).get("role")
                       != "structure_owner"), deps[0])
        # the nouns and verbs of the example, chosen once by the dependent count
        units_point = count_word(count, "unit points", "units point")
        places = count_word(count, "place", "places")
        units_delegate = count_word(count, "unit delegates", "units delegate")
        example = (
            f'<p>A real example from this scan: <code>{esc(ex_dep)}</code> '
            f'does not define its own shape &mdash; the assistant judged '
            f'that it hands that job to <code>{esc(owner_anchor)}</code>. '
            f'{count} {units_point} '
            f'at <code>{esc(owner_anchor)}</code> the same way, so a change to it '
            f'would be felt in {count} {places}. That is '
            f'what &quot;{count} {units_delegate} to it&quot; means below — the '
            f'number counts the units POINTING AT that row&#39;s '
            f'definition, and the list is sorted so the most-leaned-on '
            f'definitions come first.</p>')
    return (
        '<details class="explainer">'
        '<summary>What is this? — plain words, start here</summary>'
        '<p>When this repository was scanned, an assistant read every '
        'unit — every reusable piece of code — and asked one question: '
        'does this piece stand on its own, or does it hand its shape to '
        'some other definition? Where the code made the answer visible, '
        'the assistant wrote down the name of that other definition. '
        'Those written-down names are the only relationship this page '
        'knows.</p>'
        + example +
        '<p>What this is NOT: nobody measured anything here. This scan '
        'has no instrument for includes, function calls, imports, or '
        'database use — so every edge on this screen is the '
        'assistant&#39;s <b>judgement</b>, and wears the '
        + judged_tag(jump=True) + ' pill to say so. Hover the pill '
        'anywhere for this reminder — or press Enter on it to jump to '
        'the definition. Even where a delegate&#39;s name cites exact '
        'lines or call signatures, that citation is part of the '
        'assistant&#39;s own note, not an instrument&#39;s output. And '
        'a unit with no edge is NOT &quot;nothing uses it&quot; — it '
        'only means the code did not make a delegate visible to the '
        'assistant.</p></details>')


def _delegation_panel(run: dict, summary: bool,
                      successor: str = "", depth: str = "auto") -> str:
    """Render one run's Delegation panel for Audits > Scans.
    Logic: every claim wears the JUDGED tag; the three populations always re-sum (resolved +
    dangling = edges, edges + none = units), so a count that fails to re-sum is exactly where
    a judged/observed blend would hide.

    @param run: one run's cockpit record (dict)
    @param summary: True to render the superseded-run summary note instead of full rows (bool)
    @param successor: the run name that superseded this one, named in the summary note (str)
    @param depth: "auto" or "full", capping how many owners/dangling rows are drawn (str)
    @return: the Delegation panel's markup, or "" when the run carries no delegation edges (str)
    """
    delegation = delegation_of(run)
    if delegation is None:
        return ""
    fmt = "{:,}".format
    w = []
    ne, nr, nd, nn = (delegation["n_edges"], delegation["n_resolved"], delegation["n_dangling"],
                      delegation["n_none"])
    if summary:
        # a superseded run keeps its counts, draws no rows.
        # count_phrase-style conjugation: a count of one must not wear a
        # plural sentence.
        # a zero population is not said (the count_phrase law: a zero
        # would read "0 name a target not mapped")
        split_parts = []
        if nr:
            split_parts.append(f'{fmt(nr)} {count_word(nr, "names", "name")} '
                               f'a mapped unit')
        if nd:
            split_parts.append(f'{fmt(nd)} {count_word(nd, "names", "name")} '
                               f'a target not mapped as a unit')
        w.append(
            f'<div class="artnote">The delegation list is not drawn for a '
            f'superseded scan — <b>{esc(successor)}</b> rescanned this '
            f'repository. Its judged edges, counted: {fmt(ne)} of '
            f'{fmt(delegation["units_total"])} '
            f'{count_word(delegation["units_total"], "unit", "units")} '
            f'{count_word(ne, "names", "name")} a delegate '
            f'({" · ".join(split_parts)}). To draw them here, rebuild '
            f'with <code>ambit cockpit --depth full</code>.</div>')
    else:
        w.append(_deleg_explainer(delegation))
        # a population of zero is not said (the count_phrase law), and a
        # pointer like "(listed at the end)" must never point at a
        # section that did not render
        pops = []
        if nr:
            pops.append(f'<b>{fmt(nr)}</b> '
                        f'{count_word(nr, "edge names", "edges name")} another mapped '
                        f'unit (ranked below)')
        if nd:
            pops.append(f'<b>{fmt(nd)}</b> {count_word(nd, "names", "name")} '
                        f'something this scan did not map as a unit '
                        f'(listed at the end)')
        if nn:
            pops.append(f'<b>{fmt(nn)}</b> '
                        f'{count_word(nn, "unit carries", "units carry")} no record — '
                        f'absence means the code did not make a delegate '
                        f'visible to the classifier, never that nothing '
                        f'uses the unit')
        # the explicit arithmetic, spelled out — only where there are two
        # parts to add; with every part at one or more, edges are two or
        # more and units three or more, so both nouns stay plural
        resum = ""
        if nr and nd and nn:
            resum = (f' The parts re-sum: {fmt(nr)} + {fmt(nd)} = {fmt(ne)} '
                     f'edges; {fmt(ne)} + {fmt(nn)} = '
                     f'{fmt(delegation["units_total"])} units.')
        w.append(
            f'<p class="facts">The classify stage — an assistant reading '
            f'this repository — recorded a delegate for '
            f'<b>{fmt(ne)}</b> of <b>{fmt(delegation["units_total"])}</b> '
            f'{count_word(delegation["units_total"], "unit", "units")}. '
            f'Every edge on this screen is ' + judged_tag(jump=True)
            + ' — the assistant&#39;s judgement about shape, not a '
            'measured include or call site; this scan measures no '
            'includes, call sites, or uses. ' + " · ".join(pops) + "."
            + resum + '</p>')
        owners = delegation["owners"]
        owner_cap = len(owners) if depth == "full" else _OWNERS_CAP
        if len(owners) > owner_cap:
            covered = sum(len(v) for _, v in owners[:owner_cap])
            w.append(
                f'<div class="artnote">showing the {owner_cap} most-leaned-on '
                f'of {fmt(len(owners))} owners — covering {fmt(covered)} '
                f'of {fmt(delegation["n_resolved"])} resolved edges; the rest ride '
                f'the draft map (map/draft_map.json). <code>ambit cockpit '
                f'--depth full</code> draws every owner.</div>')
        for own, deps in owners[:owner_cap]:
            count = len(deps)
            unit = delegation["by_anchor"].get(own) or {}
            var = ""
            # names the parent only when this unit itself specializes another, flagging when that
            # parent isn't a mapped unit either
            if unit.get("parent"):
                outside = ("" if unit["parent"] in delegation["anchors"] else
                           " (not mapped as a unit in this scan)")
                var = (' · <span class="sub">itself specializes '
                       f'<code>{esc(unit["parent"])}</code>{outside}'
                       '</span>')
            member_cap = count if depth == "full" else _MEMBERS_CAP
            fold = ['<details><summary>which ones</summary>'
                    '<ul class="members">']
            fold += [f"<li><code>{esc(a)}</code></li>"
                     for a in deps[:member_cap]]
            if count > member_cap:
                fold.append(f'<li class="empty">… and {count - member_cap} more</li>')
            fold.append("</ul></details>")
            # "delegate TO IT", never "here" — readers first read "here" as
            # this row's own outbound count
            w.append(f'<div class="fam dlg-row"><code>{esc(own)}</code> '
                     f'<span class="count">{count} '
                     f'{count_word(count, "unit delegates", "units delegate")} to it</span> '
                     + judged_tag(jump=True) + var + "".join(fold)
                     + "</div>")
        dangling = delegation["dangling"]
        if dangling:
            dangling_cap = len(dangling) if depth == "full" else _DANGLING_CAP
            n_rest = len(dangling) - dangling_cap
            rest = (f' Showing the {dangling_cap} most-named; the other '
                    f'{fmt(n_rest)} {count_word(n_rest, "target rides", "targets ride")} '
                    f'the draft map '
                    f'(map/draft_map.json).'
                    if len(dangling) > dangling_cap else "")
            w.append(
                f'<div class="artnote dlg-dangling"><b>Named as a '
                f'delegate, but not a unit this scan mapped — '
                f'{fmt(delegation["n_dangling"])} '
                f'{count_word(delegation["n_dangling"], "edge", "edges")} onto '
                f'{fmt(len(dangling))} named '
                f'{count_word(len(dangling), "target", "targets")}.</b> '
                f'{count_word(len(dangling), "This is a", "These are")} '
                + judged_tag(jump=True)
                + count_word(len(dangling), ' name that matches', ' names that match')
                + ' no unit anchor in '
                'this scan — an external definition (a framework base, a '
                'file the scan did not cover), or a spelling the join '
                'cannot match; the page cannot tell which and does not '
                'guess. Edges join by exact anchor text.' + rest
                + '</div>')
            # dashed edge: these rows must not skim-blend with the owner
            # rows above — different population, different claim
            for target, count in dangling[:dangling_cap]:
                w.append(f'<div class="fam dlg-row dlg-unmapped">'
                         f'<code>{esc(target)}</code> '
                         f'<span class="count">named by {count} '
                         f'{count_word(count, "unit", "units")} · not mapped'
                         f'</span></div>')
    return _panel(f'audits.scans.delegation.{run["name"]}',
                  _run_title("Delegation", run),
                  "ic-layers", "".join(w), count=delegation["n_edges"])


def _scan_audit_panels(runs, depth: str = "auto") -> list:
    """Build per-run audit panels: findings (Map-as-audit, burn-down), families browser, gate
    disclosures, and the delegation panel, per run under Audits > Scans.

    @param runs: every run this cockpit loaded (list of dict)
    @param depth: "auto" or "full", capping how many findings/families/owners draw (str)
    @return: the concatenated per-run Panel markup, one set of panels per run (list of str)
    """
    panels = []
    older = superseded_runs(runs) if depth != "full" else set()
    # baseline name -> the run that superseded it, so a superseded run's panels can name its
    # successor
    successor_of = {run.get("baseline_name"): run["name"] for run in runs
                    if run.get("baseline_name")}
    runs_by_name = {run["name"]: run for run in runs}
    for run in runs:
        if run.get("deterministic"):
            # a free-plane run never ran clustering or the
            # family classifier, so "no duplicate clusters at the
            # configured threshold" / "no structural families" would be a
            # measured zero it never measured. It is listed nowhere here
            # (its honest inventory card still renders above); the same
            # guard Ratify carries.
            continue
        summary = run["name"] in older
        findings = audit_findings(run)
        # cluster id → {"was", "ruled_in"} — the same map Ratify reads, so
        # the two screens tell ONE story about one finding instead of the
        # row knowing less than the card
        succ_map = succession_of(run, runs_by_name)
        # a LANDED consolidation has no finding row — its copies no longer
        # cluster — so it gets
        # its success line instead of silent disappearance. No finding
        # carries a "merged" status; the burn-down lead is the findings
        # total, whose parts sum.
        n_landed = sum(1 for c in run.get("merge_carry") or []
                       if c.get("status") == "landed")
        landed_seg = (f' · <span class="burn-landed">{n_landed} '
                      f'{count_word(n_landed, "consolidation", "consolidations")} landed '
                      f'— no longer duplicated</span>' if n_landed else "")
        findings_parts = []
        if findings:
            ruled = sum(1 for f in findings
                        if f["status"] in ("ruled", "partially ruled"))
            # (residue is counted below, on its own — a landed
            # consolidation's shape is neither open work nor a ruling)
            # the carried merge states count by NAME — a built change set
            # awaiting deploy is not an open finding (folding them into
            # "open" would send readers to Ratify for nothing), and a regression
            # is never a quiet number. ONE wording everywhere: "awaiting
            # deploy", matching the pill.
            n_built = sum(1 for f in findings
                          if f["status"] == "merge-built")
            n_reg = sum(1 for f in findings
                        if f["status"] == "merge-regressed")
            n_res = sum(1 for f in findings if f["status"] == "residue")
            res_seg = (f' · <span class="burn-landed">{n_res} '
                       f'consolidation residue — intended structure'
                       f'</span>' if n_res else "")
            # open = everything left after ruled, built, regressed and residue are each accounted
            # for once
            n_open = len(findings) - ruled - n_built - n_reg - n_res
            cross = (f' · <a class="crosslink" href="#/audits/ratify">'
                     f'rule on the open ones — Ratify</a>'
                     if n_open else "")
            # the title reconciles the banner: a change set EXISTS on disk,
            # but the page never wrote it
            built_seg = (f' · <span class="burn-built" title="a reviewed '
                         f'change set exists — written by the ambit merge '
                         f'command a human ran, never by this page">'
                         f'{n_built} built — awaiting deploy</span>'
                         if n_built else "")
            reg_seg = (f' · <span class="burn-regressed">{n_reg} merge '
                       f'regressed</span>' if n_reg else "")
            findings_parts.append(f'<div class="burnline"><b>{len(findings)} '
                      f'{count_word(len(findings), "finding", "findings")}'
                      f'</b>{landed_seg}{built_seg}{reg_seg}{res_seg} · '
                      f'{ruled} ruled or partially '
                      f'ruled · {n_open} {count_word(n_open, "finding", "findings")} '
                      f'open{cross}</div>')
            # residue never competes with real findings for cap space:
            # different population, different story, its own small cap
            real = [f for f in findings if f["status"] != "residue"]
            residue = [f for f in findings if f["status"] == "residue"]
            # a superseded run keeps the audit STORY — the burn-down line
            # above — and drops the per-finding rows.
            # A newer scan of the same repository is the one to read.
            if summary:
                findings_parts.append(
                    f'<div class="artnote">Per-finding detail is not drawn '
                    f'for a superseded scan — <b>{esc(successor_of[run["name"]])}'
                    f'</b> rescanned this repository, and its findings block '
                    f'is the current one. The full list rides this run&#39;s '
                    f'artifacts (results/duplication.json); to draw it here, '
                    f'rebuild with <code>ambit cockpit --depth full</code>.'
                    f'</div>')
            # scale cap — honest, never silent: severity order means
            # the cut is the long tail, and the note says where it lives.
            elif len(real) > _FINDINGS_CAP:
                findings_parts.append(f'<div class="artnote">showing the '
                          f'{_FINDINGS_CAP} highest-severity of '
                          f'{len(real)} findings — the full list '
                          f'rides the run&#39;s artifacts '
                          f'(results/duplication.json).</div>')
            if not summary and len(residue) > _RESIDUE_CAP:
                findings_parts.append(f'<div class="artnote">showing {_RESIDUE_CAP} of '
                          f'{len(residue)} consolidation residue rows — '
                          f'they are landed consolidations&#39; wrapper '
                          f'pages, not open work; the rest ride the '
                          f'run&#39;s artifacts '
                          f'(results/duplication.json).</div>')
            # a superseded run draws no rows at all; otherwise each population is capped and drawn
            # separately, then concatenated
            drawn = ([] if summary else
                     real[:_FINDINGS_CAP] + residue[:_RESIDUE_CAP])
            for finding in drawn:
                # the carried states speak plain words and carry
                # their definition on the pill; the class keeps the raw
                # state for styling and tests
                label, tip = _CARRY_LABEL.get(finding["status"],
                                              (finding["status"], ""))
                tattr = f' title="{esc(tip)}"' if tip else ""
                # residue is a landed consolidation's shape, so it carries
                # no severity to rank (severity would rank a SUCCESS) and
                # its evidence is the fragment every member now wraps
                sev = ("" if finding["status"] == "residue" else
                       f'<span class="sev">severity {finding["severity"]} '
                       f'<span class="sub">(= copies × areas, MODELED)'
                       f'</span></span>')
                extra = (_residue_note(finding, run) if finding["status"] == "residue"
                         else "")
                succession = succ_map.get(str(finding["id"]))
                findings_parts.append(
                    # the bare cluster id, the form Ratify shows, so one
                    # finding reads as one name on every screen
                    f'<div class="finding" data-finding="{esc(finding["id"])}">'
                    f'<div class="hd"><b>{esc(finding["id"])}</b>'
                    + _succession_chip(finding, succession)
                    + f'<span>{finding["size"]} '
                    f'{count_word(finding["size"], "copy", "copies")} across '
                    f'{finding["spread"]} '
                    f'{count_word(finding["spread"], "area", "areas")}</span>'
                    f'<span class="status {esc(finding["status"].replace(" ", "-"))}"'
                    f'{tattr}>'
                    f'{esc(label)}</span>'
                    f'{sev}</div>'
                    + _succession_note(finding, succession)
                    + extra
                    + f'<div class="ev">evidence: {esc(finding["evidence"])}</div>'
                    # the 4-step safety plan renders PER CARD, folded:
                    # unfolded, the identical plan on every card would read as
                    # unrendered template text and multiply page height.
                    # NOT on residue: `ambit merge` refuses a residue
                    # cluster in plain words ("merging them would wrap a
                    # wrapper"), and a screen must never walk a human
                    # toward a command that will refuse them
                    + ("" if finding["status"] == "residue" else
                       '<details class="safety-fold"><summary>if you later '
                       'approve consolidating — the 4-step safety plan'
                       '</summary>' + SAFETY_PLAN + "</details>")
                    + "</div>")
        else:
            # a fully-clean run still tells its success story — landed
            # consolidations must never vanish into a bare empty note
            if n_landed:
                findings_parts.append(f'<div class="burnline">'
                          f'<span class="burn-landed">{n_landed} '
                          f'{count_word(n_landed, "consolidation", "consolidations")} '
                          f'landed — no longer duplicated</span></div>')
            findings_parts.append('<p class="empty">no duplicate clusters at the '
                      'configured threshold.</p>')
        artifacts = [] if summary else same_site_artifacts(run)
        if artifacts:
            n = len(artifacts)
            findings_parts.append(
                f'<div class="artnote">{n} same-site scan '
                f'{count_word(n, "artifact", "artifacts")} excluded — units that described '
                f'one code site, not copies; '
                f'{count_word(n, "it is not a duplication finding", "they are not duplication findings")}'
                f'. <details><summary>which ones</summary>'
                f'<ul class="members">'
                + "".join(f'<li><code>{esc(a["id"])}</code> · '
                          f'{esc(a["site"])} · {esc(a["why"])}</li>'
                          for a in artifacts)
                + '</ul></details></div>')
        # ic-audit, not ic-clipboard: findings are audit output; the
        # clipboard is the Tasks concept's glyph (glyph consistency)
        panels.append(_panel(f'audits.scans.findings.{run["name"]}',
                             _run_title("Findings", run), "ic-audit",
                             "".join(findings_parts), count=len(findings)))

        # only families that actually named members are shown; an empty family says nothing
        fams = [f for f in (run.get("draft") or {}).get("families", [])
                if f.get("members")]
        families_parts = []
        if fams and summary:
            families_parts.append(
                f'<div class="artnote">The families browser is not drawn '
                f'for a superseded scan — <b>{esc(successor_of[run["name"]])}'
                f'</b> rescanned this repository. This run&#39;s '
                f'{len(fams)} {count_word(len(fams), "family rides", "families ride")} '
                f'its draft map '
                f'(map/draft_map.json); to draw them here, rebuild with '
                f'<code>ambit cockpit --depth full</code>.</div>')
        elif fams:
            if len(fams) > _FAMILIES_CAP:
                families_parts.append(f'<div class="artnote">showing the '
                          f'{_FAMILIES_CAP} largest of {len(fams)} '
                          f'families — the rest are in the draft map '
                          f'(map/draft_map.json).</div>')
            # largest families first (by member count), then capped
            for family in sorted(fams,
                            key=lambda x: -len(x["members"]))[:_FAMILIES_CAP]:
                families_parts.append(f'<div class="fam"><b>{esc(family["name"])}</b> '
                          f'<span class="count">{len(family["members"])} '
                          f'{count_word(len(family["members"]), "unit", "units")}'
                          f'</span><details><summary>members</summary>'
                          f'<ul class="members">')
                # uncapped, the family member folds can reach ~1.0 MB on a
                # large page — one shared members cap bounds them and the
                # Ratify bulk folds, with one wording
                mcap = len(family["members"]) if depth == "full" else _MEMBERS_CAP
                for a in family["members"][:mcap]:
                    families_parts.append(f"<li><code>{esc(a)}</code></li>")
                if len(family["members"]) > mcap:
                    families_parts.append(f'<li class="empty">… and '
                              f'{len(family["members"]) - mcap} more</li>')
                families_parts.append("</ul></details></div>")
        else:
            families_parts.append('<p class="empty">no structural families with '
                      'members for this run.</p>')
        disclosures_html = _disclosures_panel(run)
        if disclosures_html:
            panels.append(_panel(f'audits.scans.disclosures.{run["name"]}',
                                 _run_title("Gate disclosures", run),
                                 "ic-shield", disclosures_html,
                                 count=run.get("disclosures_total")
                                 or len(run.get("disclosures") or [])))

        panels.append(_panel(f'audits.scans.families.{run["name"]}',
                             _run_title("Families → units", run), "ic-layers",
                             "".join(families_parts), count=len(fams)))
        # the delegation surface — the only relationship edge the
        # scan carries; empty (no edges) grows no panel
        delegation_panel = _delegation_panel(run, summary,
                                   successor_of.get(run["name"], ""), depth)
        if delegation_panel:
            panels.append(delegation_panel)
    return panels


def _disclosures_panel(run: dict) -> str:
    """Render the gate's disclosure list for one run: each new unit an assistant generated
    when nothing in the map covered the ambit it needed.
    Logic: description, planned anchor and reason render verbatim as data, never paraphrased
    into a verdict; a run with no disclosures grows no panel.

    @param run: one run's cockpit record (dict)
    @return: the disclosures Panel's markup, or "" when the run has none (str)
    """
    disclosures = run.get("disclosures") or []
    if not disclosures:
        return ""
    total = run.get("disclosures_total") or len(disclosures)
    w = [f'<div class="artnote">An assistant generated {total} new '
         f'{count_word(total, "unit", "units")} for unmapped ambits in this '
         f'run — each carries its stated reason, below, in the words the '
         f'assistant recorded. Nothing here is a finding about your code: '
         f'these are claims to review.</div>']
    if total > len(disclosures):
        w.append(f'<div class="artnote">showing the newest {len(disclosures)} of '
                 f'{total} — the full record is append-only in this run'
                 f'&#39;s artifacts (map/disclosures.jsonl).</div>')
    for disclosure in reversed(disclosures):          # newest first, like every feed here
        anchor = str(disclosure.get("planned_anchor") or "")
        reason = str(disclosure.get("reason") or "")
        w.append(
            f'<div class="disclosure">'
            f'<div class="hd"><b>{esc(str(disclosure.get("description") or ""))}</b>'
            f'<span class="count">{esc(str(disclosure.get("at") or ""))}</span>'
            f'</div>'
            + (f'<div class="ev">planned as <code>{esc(anchor)}</code>'
               f'</div>' if anchor else "")
            + f'<div class="ev">reason: '
              f'{esc(reason) if reason else "no reason given"}</div>'
            f'</div>')
    return "".join(w)


def _audits_scans(runs, depth: str = "auto") -> str:
    """Render the Audits ▸ Scans screen: the run inventory, then each run's
    scan information rendered as an audit.

    @param runs: the scan runs to draw, newest state per run (list[dict])
    @param depth: "auto" summarizes older runs, "full" draws every run in
        full (str)
    @return: the screen's HTML (str)
    """
    panels = [_panel("audits.scans.runs", "Scan runs — the inventory",
                     "ic-grid", _run_cards(runs), count=len(runs))]
    panels += _scan_audit_panels(runs, depth)
    panels.append(_glossary_panel("audits-scans"))
    return (_hero("audits-scans", "Scans",
                  'every scan run on this disk, read as an audit — the '
                  'inventory, then one findings list per run: one finding '
                  'per duplicate cluster, severity = copies × areas '
                  '(MODELED means computed from a formula, not measured), '
                  'burning down as rulings and merges land.',
                  crumb=_CRUMB_ROOT[0] + " ▸ Audits ▸ Scans",
                  jumps=_audits_jumps(runs, "audits-scans", depth))
            + "".join(panels))


def _audits_ratify(runs, depth: str = "auto") -> str:
    """Render the Audits ▸ Ratify screen: one open-items queue per
    non-deterministic run, an accept-all export per run, and the
    carried-ruling and renumbering notes that keep a successor run's queue
    honest.
    Logic: skips free-plane (deterministic) runs, which have no queue at
    all; computes each run's open flagged-unit/bulk-group coverage for the
    accept-all export; and folds in any carried rulings plus renumbering
    caused by the run's successor.

    @param runs: the scan runs to render, newest state per run (list[dict])
    @param depth: "auto" summarizes superseded runs, "full" draws every run
        in full (str)
    @return: the screen's HTML (str)
    """
    panels = []
    older = superseded_runs(runs) if depth != "full" else set()
    # dict comprehension mapping each run's declared baseline name to the run that superseded it.
    successor_of = {run.get("baseline_name"): run["name"] for run in runs
                    if run.get("baseline_name")}
    runs_by_name = {run["name"]: run for run in runs}
    for run in runs:
        if run.get("deterministic"):
            # a free-plane run has no map, so nothing to ratify — it
            # is listed nowhere on this screen rather than as an empty
            # queue under its name (an empty shell is never good news;
            # its honest card lives on Overview and its symbols in the
            # Code library).
            continue
        # chained fallback — this run's judged units, or none if it never drafted.
        units = (run.get("draft") or {}).get("units", [])
        _bulk, queue = queue_units(units)
        # four-level chained `.get()` fallback reading how many rulings carried over from the
        # baseline.
        carried = ((run.get("ratified") or {}).get("stats", {})
                   .get("ratification", {}).get("carried") or {})
        note = ""
        if carried.get("ratified") or carried.get("disputed"):
            n_carried = carried.get("ratified", 0) + carried.get("disputed", 0)
            note = (f'<div class="artnote">{esc(n_carried)} of your rulings carried over '
                    f'from {esc(str(carried.get("from", "the baseline")))} — '
                    f'your ruling stands until the code changes; only fresh '
                    f'or changed units still need you.</div>')
        ruled = _ruled_anchors(run)
        # what the accept-all artifact will actually cover (the accept-all
        # island is composed from exactly these two populations)
        n_open_q = sum(1 for queue_item in queue if queue_item["anchor"] not in ruled)
        n_open_g = sum(1 for group in _bulk
                       if not all(member["anchor"] in ruled for member in group["members"]))
        # `count_phrase(...)` over a tuple list, with a fallback sentence for the all-ruled case.
        coverage = count_phrase([(n_open_q, "flagged unit"),
                                 (n_open_g, "bulk group")], bold=False)             or "nothing — every item already carries your ruling"
        # ONE act rules every open item accepted. The run rides a data
        # attribute + a delegated listener (never a JS string inside an on*
        # attribute — the &#39;-decodes-before-JS-parses escape trap);
        # ambitAcceptAll(slug) composes and downloads the artifact.
        accept = (
            f'<div class="acceptall">'
            f'<button type="button" class="acceptall__btn" '
            # a compose-verb, so the button never reads as acting
            # immediately; the action story (one act rules every open
            # item) lives in the note beside it
            f'data-accept-all="{esc(run["name"])}">Compose the accept-all '
            f'rulings file</button>'
            # with the queue capped, a one-click bulk accept over rows the
            # page did not draw would read as unreviewable, so the note
            # DISCLOSES exactly how many items it will rule, drawn or not.
            f'<span class="acceptall__note">fills every open item — '
            f'{coverage} in this run, including any not drawn on this '
            f'screen — with the accepting value; your explicit picks stay '
            f'yours. This only '
            f'downloads <code>rulings-{esc(run["name"])}-accept-all.json</code>'
            f'; nothing happens until you ingest it with '
            f'<code>ambit ratify</code>, which pins the accepted list as a '
            f'task for the IDE chat.</span></div>')
        run_depth = "summary" if run["name"] in older else depth
        # a flat "carried your rulings forward" would contradict the
        # successor's own card saying the ruling did NOT carry. The
        # exceptions are exactly the findings THIS run ruled whose cluster
        # the successor renumbered — succession_of() knows them
        # (its `ruled_in` names the run the predecessor was ruled in, which
        # for the successor's own baseline is this run), so the note names
        # them instead of overclaiming.
        succ_name = successor_of.get(run["name"], "")
        renumbered = sorted(
            (succession_info["was"], cluster_id) for cluster_id, succession_info
            in succession_of(runs_by_name.get(succ_name) or {},
                             runs_by_name).items()
            if succession_info.get("ruled_in") == run["name"]) if succ_name else []
        body = (note + accept
                + f'<div data-ratify="{esc(run["name"])}">'
                + ratify_screen(run.get("draft") or {"units": []},
                                run.get("duplication"),
                                run.get("suggest"), slug=run["name"],
                                ruled=ruled, depth=run_depth,
                                successor=succ_name,
                                ruled_by=_ruled_by_map(run),
                                succession=succession_of(run, runs_by_name),
                                renumbered=renumbered)
                + "</div>")
        # list comprehension — the queue items not yet ruled, the population the badge counts.
        visible = [queue_item for queue_item in queue if queue_item["anchor"] not in ruled]
        panels.append(_panel(f'audits.ratify.queue.{run["name"]}',
                             _run_title("Queue", run), "ic-scale",
                             body, count=len(visible)))
    # the Header says PLAINLY what this is — recommendations, not actions.
    return (_hero("audits-ratify", "Ratify",
                  "These are the machine's <b>recommendations</b>, derived "
                  "from the audit — one queue per run; your ruling is the "
                  "authority. Nothing happens until you rule and the export "
                  "is ingested: you export a rulings file and apply it with "
                  "<code>ambit ratify</code>; this page itself changes "
                  "nothing.",
                  crumb=_CRUMB_ROOT[0] + " ▸ Audits ▸ Ratify",
                  jumps=_audits_jumps(runs, "audits-ratify", depth))
            + "".join(panels))


# ===========================================================================
# Audits ▸ Code library. A THIRD Audits descent jump, screen key
# `audits-library`, reading the deterministic, zero-LLM
# `results/symbols.json` / `results/edges.json` planes (never
# `map/draft_map.json`'s LLM units, except for the JUDGED extras in the
# per-unit table: duplicate cluster, ruling, owner area, reuse role,
# delegate — reused verbatim from `codelib.py`'s own per-unit joins, never
# re-derived).
#
# FAMILY NAMES, not labels: the family chips and per-family Panels have no
# human LABEL (e.g. "Ops tooling") to render. `symbols.py`'s
# `build_file_plane` stores only the bare `family` NAME on a file row — the
# `label` half of a `families:` config entry is consumed by
# `classify_family` and discarded, never persisted to the artifact.
# Inventing a name->label map here would mean re-hardcoding a repo's own
# vocabulary, which belongs in its config, never in this code. This
# screen therefore renders the bare family NAME everywhere a label would
# otherwise appear.
#
# "Declared order": the screen has no access to the scan's OWN `families:`
# config list (config-not-code — the artifact never carries it), only to
# which family NAMES actually occurred in the data. Alphabetical-by-name is
# the one order derivable from the artifact alone that is reproducible
# across builds and never shows an undeclared (never-occurring) name — see
# _library_family_order.
# ===========================================================================

_LIB_GROUP_CAP = 20
_LIB_UNIT_ROWS_CAP = 24
_LIB_FOLD_CAP = 6
_LIB_TABLES_CAP = 40
_LIB_UNLINKED_CAP = 25
# measured primitives, a modeled total, declared ceiling above it so a
# regression in any cap trips this, not just a catastrophe — the same
# discipline as `_PORTAL_CEILING` (tests/test_shell_weight.py).
_LIBRARY_CEILING = 180_000

_NOT_PARSED_SENTENCE = ("not parsed for edges — nothing is claimed about "
                        "what reaches it.")
_LIB_INVLIST_CAP = 8


def _num(value, default=0):
    """Coerce an artifact-supplied scalar into a safe int, since a hostile
    or corrupt artifact value must never reach an f-string as anything but
    a number or a safe default (esc() alone would still print a false
    non-numeric value as itself).

    @param value: the raw value read from the artifact, of unknown
        trustworthiness (Any)
    @param default: the value to use when `value` is not cleanly numeric (int)
    @return: `value` as a plain int, or `default` when it is a bool, a
        non-integral float, or anything else not a count (int)
    """
    # `bool` is a subtype of `int` in Python, so it must be excluded before the `int` check below,
    # or `True`/`False` would silently coerce to `1`/`0`.
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    # only a whole-number float counts as a count; a fractional value falls through to the default.
    if isinstance(value, float) and value == int(value):
        return int(value)
    return default


def _instr_str(artifact) -> str:
    """Return the reading instrument's name and version as one display
    string.

    @param artifact: an artifact dict, which may declare an "instrument"
        object (dict | None)
    @return: "<name> <version>", or "" when the artifact is falsy or names
        no instrument (str)
    """
    if not artifact:
        return ""
    instrument = artifact.get("instrument") or {}
    # joins name and version with a space, then trims the leftover space when either is missing.
    return f'{instrument.get("name", "")} {instrument.get("version", "")}'.strip()


def _has_library_plane(runs: list) -> bool:
    """Return whether the Code library screen has anything to draw.
    Logic: derives existence from the boards actually drawn
    (`_library_boards`' own fallback), never from the raw "does any run
    carry a plane" question, so this agrees by construction with what the
    screen renders.

    @param runs: the scan runs to check (list[dict])
    @return: True when at least one run's board would be drawn (bool)
    """
    # `_library_boards` already folds in its own superseded-plane fallback, so calling it once here
    # keeps this check and the descent jump in agreement by construction.
    board_runs, _other = _library_boards(runs)
    return bool(board_runs)


def _library_family_order(files: list) -> list:
    """Return every declared family name that occurs in this run's files,
    once each, alphabetical — the one order derivable from the artifact
    alone.

    @param files: the run's file-plane rows (list[dict])
    @return: distinct family names in alphabetical order (list[str])
    """
    # dedupes via a set comprehension, dropping files with no declared family, before sorting for a
    # reproducible display order.
    return sorted({file_row["family"] for file_row in files if file_row.get("family")})


def _library_boards(runs: list, depth: str = "auto"):
    """Return the run boards to draw and the runs to summarize instead.
    Logic: with a loadable plane, keeps the newest live run per distinct
    repo as a board and demotes every other plane-carrying run to a summary
    line; superseded status comes from `baseline_name`, never a date.
    `depth="full"` draws a board for every plane-carrying run and
    summarizes none — the same escape hatch the run-count axis already
    uses, applied to the repo axis. When every plane on disk has been
    superseded and its successor carries no plane of its own, the newest
    superseded plane still gets its own board rather than an
    honest-but-empty screen.

    @param runs: the scan runs to consider (list[dict])
    @param depth: "auto" collapses to one board per repo, "full" boards
        every plane-carrying run (str)
    @return: (board_runs, other_runs) — the runs to draw as full boards, and
        the remaining plane-carrying runs to list as one-line summaries
        (tuple[list[dict], list[dict]])
    """
    # list comprehension — runs that actually carry a loadable symbols plane; everything below only
    # ever looks at this subset.
    planes = [run for run in runs if run.get("symbols")]
    if not planes:
        return [], []
    # `depth == "full"` is the same escape hatch the run-count axis established, applied here to the
    # repo axis — every plane-carrying run gets its own board and nothing is summarized.
    if depth == "full":
        # lambda sort key — sorts by run name for a stable, reproducible order.
        return sorted(planes, key=lambda run: run["name"]), []
    # superseded status comes from each run's declared `baseline_name`, never from a timestamp.
    older = superseded_runs(runs)
    # list comprehension — planes whose run has not been superseded.
    live = [run for run in planes if run["name"] not in older]
    if not live:
        # every plane-carrying run on disk has been superseded, and its
        # successor (the live run that replaced it) never itself carried a
        # plane -- draw the most recently generated superseded plane's OWN
        # board rather than an honest-but-empty screen (the "other scans"
        # line and the glossary with nothing above them). The existence law
        # is about SHOWING something real, not about which run happens to
        # be live.
        # lambda + tuple key — picks the plane with the newest `generated_at` stamp, tie-broken by
        # run name for reproducibility.
        newest = max(planes,
                    key=lambda run: ((run["symbols"].get("generated_at") or ""),
                                  run["name"]))
        # generator + lambda key — every other plane-carrying run, listed as a summary instead of a
        # board.
        others = sorted((run for run in planes if run["name"] != newest["name"]),
                        key=lambda run: run["name"])
        return [newest], others
    # `setdefault(...).append(...)` — groups live runs by repo, in first-seen order, one bucket per
    # repo.
    by_repo = {}
    for run in live:
        repo = _run_repo(run)
        by_repo.setdefault(repo, []).append(run)
    board_runs = []
    for _repo, candidates in by_repo.items():
        # same tuple-key idiom as above — the freshest plane for this repo, tie-broken by run name.
        newest = max(candidates,
                    key=lambda run: ((run["symbols"].get("generated_at") or ""),
                                  run["name"]))
        board_runs.append(newest)
    board_runs.sort(key=lambda run: run["name"])
    board_names = {run["name"] for run in board_runs}
    # generator + lambda key — every plane-carrying run that didn't make a board, listed as a
    # summary.
    other_runs = sorted((run for run in planes if run["name"] not in board_names),
                        key=lambda run: run["name"])
    return board_runs, other_runs


def _age_words(age_hours: float) -> str:
    """Turn an age in hours into a short, pluralized, human phrase.

    @param age_hours: the age to describe; negative values are treated as
        zero (float)
    @return: "N minutes old" under 1 hour, "N hours old" under 48 hours,
        else "N days old", each noun in the singular at a count of one (str)
    """
    age_hours = max(age_hours, 0.0)
    if age_hours < 1:
        minutes = max(1, round(age_hours * 60))
        return f'{minutes} {count_word(minutes, "minute", "minutes")} old'
    if age_hours < 48:
        hour_count = round(age_hours)
        return f'{hour_count} {count_word(hour_count, "hour", "hours")} old'
    days = round(age_hours / 24)
    return f'{days} {count_word(days, "day", "days")} old'


def _validated_stale_hours(sym_artifact: dict):
    """Validate this artifact's own stale-after-hours threshold once, so
    every reader of it agrees.
    Logic: a missing, non-positive, or non-numeric value is not a real
    customer threshold — it reads as UNDECLARED rather than being silently
    coerced to the 48-hour default and attributed to the artifact.

    @param sym_artifact: the symbols-plane artifact, which may declare
        "stale_after_hours" (dict)
    @return: (hours, declared) — the threshold to use, and whether the
        artifact actually declared it (tuple[int, bool])
    """
    hours = _num(sym_artifact.get("stale_after_hours"), None)
    # a missing, non-positive, or non-numeric threshold reads as UNDECLARED — never silently coerced
    # to 48 and attributed to the artifact as if it had said so.
    if hours is None or hours <= 0:
        return 48, False
    return hours, True


def _library_freshness(sym_artifact: dict):
    """Return this artifact's freshness verdict, derived only from its own
    `generated_at` stamp and its own `stale_after_hours` threshold — never
    mtime, never a constant in this module.

    @param sym_artifact: the symbols-plane artifact to judge (dict)
    @return: (age_words, is_stale, reason, stale_hours, hours_declared) —
        the age as words, whether it reads stale, why (or None when the age
        alone explains it), and the validated threshold carried so the
        caller never re-derives it (tuple[str, bool, str | None, int, bool])
    """
    # the validated threshold, computed once here and carried through every return so the caller
    # never re-derives it.
    stale_hours, declared = _validated_stale_hours(sym_artifact)
    generated_at = sym_artifact.get("generated_at")
    if not generated_at:
        return ("no timestamp", True,
               "this artifact carries no generated_at stamp",
               stale_hours, declared)
    try:
        # parses the artifact's stamp as UTC; a malformed or wrong-typed stamp falls through to the
        # `except` branch below instead of raising past this function.
        parsed_stamp = datetime.strptime(generated_at, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return (generated_at, True, f"generated_at {generated_at!r} could not be parsed",
               stale_hours, declared)
    # hours elapsed since the stamp, from a timedelta converted out of seconds.
    age_hours = (datetime.now(timezone.utc) - parsed_stamp).total_seconds() / 3600.0
    if age_hours < 0:
        # a future stamp is its OWN case — never silently abs()'d
        # into a normal age, and never read as merely "fresh" because the
        # arithmetic came out negative.
        future_words = _age_words(-age_hours)
        if future_words.endswith(" old"):
            # strips the trailing `" old"` suffix `_age_words` always appends, since this phrase
            # describes a future stamp, not an elapsed age.
            future_words = future_words[:-len(" old")]
        return (f"stamped {future_words} in the future", True,
               "this artifact's clock disagrees with this machine's",
               stale_hours, declared)
    return (_age_words(age_hours), age_hours > stale_hours, None,
           stale_hours, declared)


def _unlinked_verdict(file_row: dict, edges_artifact):
    """Return this file's unlinked verdict, or None when none applies.
    Logic: no edges artifact claims nothing; an inbound edge wins
    unconditionally ("wired"); short of that, a routed unit is never
    flagged, since reachability is itself an inbound edge; otherwise the
    parsed set decides "review" versus the flat "not_parsed" refusal.

    @param file_row: one file-plane row, carrying its uid and route facts
        (dict)
    @param edges_artifact: the edges-plane artifact, or None when this run
        never carried one (dict | None)
    @return: None (nothing measured, or the unit is routed with no inbound
        edge), or (kind, payload) where kind is "wired" (payload = inbound
        count), "review" (payload = the coverage-bounded sentence), or
        "not_parsed" (payload = the exact refusal sentence)
        (tuple[str, int | str] | None)
    """
    if edges_artifact is None:
        return None
    uid = file_row["uid"]
    # chained `.get()` fallback — inbound count for this uid, or None when the artifact names no
    # inbound edges at all.
    inbound_count = (edges_artifact.get("inbound") or {}).get(uid)
    if inbound_count:
        return ("wired", inbound_count)
    # checked only after the inbound count, and only suppresses the review/not_parsed branches below
    # — never a unit already known wired above; a routed unit with zero inbound is not flagged,
    # because being HTTP-reachable is itself an inbound edge from outside the tree.
    if file_row.get("route"):
        return None
    # `rsplit`/indexing — the file's own basename, split off its directory path.
    base = uid.rsplit("/", 1)[-1]
    # slicing with `rfind` — the extension including its dot, lowercased; empty when the basename
    # has none.
    extension = base[base.rfind("."):].lower() if "." in base else ""
    parsed_globs = (edges_artifact.get("coverage") or {}).get("parsed") or []
    # true when a lowercase `'*.ext'` glob for this file's extension is among the parsed globs —
    # both sides are lowercased before comparing, since `coverage.parsed` globs are always written
    # lowercase and a uid's own case must never make a parsed file read as unparsed.
    is_parsed = f"*{extension}" in (glob.lower() for glob in parsed_globs)
    if is_parsed:
        # name the actual globs, not the abstract "across the parsed set"
        # alone, so a
        # reader can verify the claim against the extension in front of
        # them, instead of trusting the word "parsed" on faith.
        parsed_txt = ", ".join(sorted(parsed_globs)) or "nothing"
        sentence = (
            f"nothing points at this file, as far as {_instr_str(edges_artifact)} "
            f"can tell across the parsed set ({parsed_txt}); loaders that resolve late ("
            f"runtime-built paths, injected script tags) escape "
            f"static reading: a file to look into, "
            f"never proof.")
        return ("review", sentence)
    return ("not_parsed", _NOT_PARSED_SENTENCE)


def _fold_tables_for_display(table_rows: list) -> list:
    """Group a unit's table-touch rows by table name and fold each group's
    ops.

    @param table_rows: this unit's table-touch rows, each carrying a
        "table" name (list[dict])
    @return: (table_name, folded_ops) pairs, sorted by table name
        (list[tuple[str, Any]])
    """
    by_table = {}
    for row in table_rows:
        # `setdefault(...).append(...)` — buckets this row under its table name, creating the bucket
        # on first sight.
        by_table.setdefault(row["table"], []).append(row)
    # list comprehension over a helper call, sorted by key — one (name, folded ops) pair per table,
    # alphabetical.
    return [(table_name, fold_unit_table_ops(by_table[table_name])) for table_name in sorted(by_table)]


def _library_search_note(drawn: int, undrawn: int, depth: str) -> str:
    """Return the search box's scope sentence plus the honest statement
    that cross-library function-name search lives elsewhere.

    @param drawn: how many unit rows this screen actually drew (int)
    @param undrawn: how many more exist but were not drawn (int)
    @param depth: "full" means nothing was capped, so the scope covers
        every row (str)
    @return: two <p class="facts"> paragraphs of HTML (str)
    """
    if depth == "full" or undrawn <= 0:
        scope = (f'the search box filters all {drawn} '
                f'{count_word(drawn, "unit row", "unit rows")} drawn on this screen.')
    else:
        more = count_phrase([(undrawn, "more")])
        scope = (f'the search box filters the {drawn} '
                f'{count_word(drawn, "unit row", "unit rows")} drawn on this screen; '
                f'{more} {count_word(undrawn, "is", "are")} not drawn — '
                f'rebuild with <code>ambit cockpit --depth full</code> '
                f'to draw every row.')
    cross = ('Cross-library function-name search is not in this static '
            'file — search inside one unit&#39;s own functions in its '
            'fold below, rebuild with <code>ambit cockpit --depth '
            'full</code>, or search the file <code>ambit codelib '
            'export</code> writes from this same scan.')
    return f'<p class="facts">{scope}</p><p class="facts">{cross}</p>'


def _library_judged_strip(uid: str, dup_artifact, ratified, draft) -> str:
    """Return the JUDGED strip for one unit — duplicate cluster, ruling,
    and draft-derived facts — reusing codelib.py's own per-unit joins
    verbatim rather than re-deriving cluster/ruling/draft membership a
    second way.

    @param uid: the unit's id (str)
    @param dup_artifact: the duplication-plane artifact, or None
        (dict | None)
    @param ratified: the run's ratified-rulings artifact, or None
        (dict | None)
    @param draft: the run's draft-units artifact, or None (dict | None)
    @return: the strip's HTML, or "" when nothing judged applies to this
        unit (str)
    """
    items = []
    dup_id, dup_peers = _dup_for_unit(uid, dup_artifact)
    if dup_id is not None:
        items.append(f'<div>{judged_tag()} duplicate cluster '
                    f'<code>{esc(str(dup_id))}</code> — {dup_peers} other '
                    f'{count_word(dup_peers, "site", "sites")}.</div>')
    ruling, _ruling_units, ruled_by = _ruling_for_unit(uid, ratified)
    if ruling is not None:
        by = f' — ruled by {esc(str(ruled_by))}' if ruled_by else ""
        items.append(f'<div>{judged_tag()} ruling: <b>{esc(str(ruling))}'
                    f'</b>{by}.</div>')
    judged_unit = _judged_for_unit(uid, draft)
    if judged_unit is not None:
        if judged_unit.get("owner_area"):
            items.append(f'<div>{judged_tag()} owner area: '
                        f'{esc(str(judged_unit["owner_area"]))}.</div>')
        if judged_unit.get("role"):
            items.append(f'<div>{judged_tag()} reuse role: '
                        f'{esc(str(judged_unit["role"]))}.</div>')
        if judged_unit.get("parent"):
            items.append(f'<div>{judged_tag()} delegates to '
                        f'<code>{esc(str(judged_unit["parent"]))}</code>.'
                        f'</div>')
    return f'<div class="judged-strip">{"".join(items)}</div>' if items \
        else ""


def _library_inverted_lists(uid: str, edges_artifact: dict) -> list:
    """Return this unit's inverted reference lists — who includes it, who
    references it, who calls it — each capped and cut-noted.
    Logic: included_by and referenced_by are each every resolved edge whose
    target is this unit; called_by is every (caller, site count) pair
    calling it, ranked by site count then caller name.

    @param uid: the target unit's id (str)
    @param edges_artifact: the edges-plane artifact (dict)
    @return: (heading, item_html_list, cut_note) triples, one per non-empty
        list, each capped at `_LIB_INVLIST_CAP`
        (list[tuple[str, list[str], str]])
    """
    # set comprehension, multi-line filter — every distinct source file whose resolved include
    # targets this unit.
    included_by = sorted({edge["src_file"] for edge in
                          edges_artifact.get("includes") or []
                          if edge.get("target_file") == uid
                          and edge.get("resolved")})
    # same shape as included_by, over resolved reference edges instead.
    referenced_by = sorted({edge["src_file"] for edge in
                            edges_artifact.get("references") or []
                            if edge.get("target_file") == uid
                            and edge.get("resolved")})
    # generator + lambda tuple key with negation — ranks callers by call-site count descending, tied
    # callers ordered by name.
    called_by = sorted(
        ((edge["caller_unit"], edge["n_sites"]) for edge in
         edges_artifact.get("calls") or [] if edge.get("callee_unit") == uid),
        key=lambda pair: (-pair[1], pair[0]))

    def _cap(items):
        """Cap one inverted list at `_LIB_INVLIST_CAP` and note how many were cut.

        @param items: the full list to cap, before display (list)
        @return: (shown, cut_note) — the first `_LIB_INVLIST_CAP` items, and a
            cut-note span naming how many more exist, or "" when nothing was
            cut (tuple[list, str])
        """
        # the first `_LIB_INVLIST_CAP` items only; the rest are summarized below rather than emitted
        # uncapped, since a busy shared helper could carry hundreds of callers.
        shown = items[:_LIB_INVLIST_CAP]
        cut = ""
        if len(items) > _LIB_INVLIST_CAP:
            more = count_phrase([(len(items) - _LIB_INVLIST_CAP, "more")])
            cut = f' <span class="artnote">({more} not shown)</span>'
        return shown, cut

    out = []
    if included_by:
        shown, cut = _cap(included_by)
        out.append(("included by", [f'<code>{esc(x)}</code>'
                                    for x in shown], cut))
    if referenced_by:
        shown, cut = _cap(referenced_by)
        out.append(("referenced by", [f'<code>{esc(x)}</code>'
                                      for x in shown], cut))
    if called_by:
        shown, cut = _cap(called_by)
        out.append(("called by", [f'<code>{esc(c)}</code> ({esc(n)})'
                                  for c, n in shown], cut))
    return out


def _library_unit_fold(file_row: dict, folded_tables: list, unknown_rows: list,
                       edges_artifact, dup_artifact, ratified, draft,
                       access_gate_default: str = "public") -> str:
    """Render the unit fold's four captions — Functions, Data reach, Links,
    Where it lives — inside one Panel.

    @param file_row: the file-plane row for this unit (dict)
    @param folded_tables: this unit's (table_name, folded_ops) pairs
        (list[tuple])
    @param unknown_rows: this unit's string-built (unnamed-table) SQL
        touches (list[dict])
    @param edges_artifact: the edges-plane artifact, or None (dict | None)
    @param dup_artifact: the duplication-plane artifact, or None
        (dict | None)
    @param ratified: the run's ratified-rulings artifact, or None
        (dict | None)
    @param draft: the run's draft-units artifact, or None (dict | None)
    @param access_gate_default: this run's declared default access gate,
        never hardcoded here (str)
    @return: the fold's inner HTML (str)
    """
    uid = file_row["uid"]
    parts = ['<div class="lib-fold__cap"><b>Functions</b></div>']
    syms = file_row.get("symbols") or []
    if syms:
        rows = []
        # lambda sort key — orders this unit's functions by source line.
        for symbol in sorted(syms, key=lambda symbol: symbol.get("line", 0)):
            doc = symbol.get("doc") or ""
            doc_html = (esc(doc) if doc
                       else '<span class="empty">no doc</span>')
            rows.append(f'<tr><td>{esc(symbol["name"])}</td>'
                       f'<td><code>{esc(symbol.get("signature", ""))}</code>'
                       f'</td><td>{esc(str(symbol.get("line", "")))}</td>'
                       f'<td>{esc(symbol.get("visibility", ""))}</td>'
                       f'<td>{doc_html}</td></tr>')
        parts.append('<table class="lib-symtable"><thead><tr><th>name'
                    '</th><th>signature</th><th>line</th><th>visibility'
                    '</th><th>what it does</th></tr></thead><tbody>'
                    + "".join(rows) + '</tbody></table>')
    else:
        parts.append('<p class="empty">this unit yielded no function '
                    'definitions.</p>')

    parts.append('<div class="lib-fold__cap"><b>Data reach</b></div>')
    if folded_tables:
        chips = "".join(f'<span class="lib-pill">{esc(t)} <b>{esc(v)}</b>'
                        f'</span>' for t, v in folded_tables)
        parts.append(
            f'<div class="lib-tables">{chips}</div>'
            f'<p class="facts">table names are ' + _method("MEASURED")
            + ' against literal CREATE/ALTER TABLE statements found '
              'anywhere in the parsed corpus; SQL built by string '
              'concatenation is recorded separately as <code>unknown'
              '</code>, with its site, never a parsed guess.</p>')
    else:
        parts.append('<p class="empty">no table reach recorded for this '
                    'unit.</p>')
    if unknown_rows:
        # SQL built by string concatenation is a FACT, not
        # nothing — it must render, and the disclosure fires on exactly
        # the units that have it, never as a blanket caveat.
        n_unknown = len(unknown_rows)
        parts.append(
            f'<p class="facts"><span class="lib-pill">unknown SQL · '
            f'{n_unknown} {count_word(n_unknown, "site", "sites")}</span> '
            f'— this SQL is built by string concatenation; no table '
            f'name is claimed for {count_word(n_unknown, "it", "these")}, '
            f'never a parsed guess.</p>')

    parts.append('<div class="lib-fold__cap"><b>Links</b></div>')
    if edges_artifact is not None:
        # list comprehension — outbound include targets from this unit.
        inc_out = [edge["target_file"] for edge in edges_artifact.get("includes",
                                                                [])
                  if edge["src_file"] == uid]
        # list comprehension — outbound reference targets from this unit.
        ref_out = [edge["target_file"] for edge in edges_artifact.get(
            "references", []) if edge["src_file"] == uid]
        # list comprehension — outbound call edges whose caller is this unit.
        calls_out = [edge for edge in edges_artifact.get("calls", [])
                    if edge["caller_unit"] == uid]
        phrase = count_phrase([(len(inc_out), "include out"),
                               (len(ref_out), "reference out"),
                               (len(calls_out), "call out")], bold=False)
        parts.append(f'<p class="facts">' + _method("MEASURED") + ' by '
                    f'<code>{esc(_instr_str(edges_artifact))}</code>: '
                    + (phrase if phrase else "nothing observed") + '.</p>')
        # the three inverted lists, per the artifact's own documented
        # inversion contract — computed here, never stored twice.
        instr = esc(_instr_str(edges_artifact))
        for heading, items, cut in _library_inverted_lists(
                uid, edges_artifact):
            parts.append(f'<p class="facts">{heading} '
                        f'(<code>{instr}</code>): '
                        + ", ".join(items) + cut + '.</p>')
    else:
        parts.append('<p class="empty">no edges.json for this run — no '
                    'link reach is claimed.</p>')

    parts.append('<div class="lib-fold__cap"><b>Where it lives</b></div>')
    route = file_row.get("route")
    # a unit web.xml denies, or that has no URL in the webapp's own space
    # at all (route_denied_by/route_unrouted -- symbols.py's own
    # classify_routedness verdict), names the SPECIFIC reason instead of
    # the generic "no rule matched" fallback -- and, since `route` is
    # already None whenever either is set, no live link is rendered for
    # it (this caption renders route as plain text, never as a link).
    # Neither key is ever set alongside a truthy
    # `route` (build_file_plane's own invariant), so this is never reached
    # when a real route value exists.
    # The reserved "unverified" gate (symbols.py's classify_access_gate,
    # for UNKNOWN_UNPARSEABLE_PATTERN) gets its OWN plain-words caption
    # instead of the generic route_unrouted rendering below -- "not
    # HTTP-reachable" would be a claim this reader cannot make; all the
    # scan knows is that it could not check. Checked first: an unverified unit's
    # route_unrouted is always set too (symbols.py's own invariant), so
    # this must win before it.
    if file_row.get("access_gate") == "unverified":
        route_txt = "could not be verified — web.xml unparseable"
    elif file_row.get("route_denied_by"):
        route_txt = (f"container-denied by web.xml "
                    f"{esc(file_row['route_denied_by'])} — not HTTP-reachable")
    elif file_row.get("route_unrouted"):
        route_txt = f"not HTTP-reachable: {esc(file_row['route_unrouted'])}"
    else:
        route_txt = (esc(route) if route
                    else "not HTTP-reachable under the declared rules")
    # a role-bearing (non-empty) web.xml auth-constraint never denies the
    # route -- it coexists WITH a live
    # route_txt above, so it rides as a separate plain-words clause
    # rather than replacing anything.
    note_txt = (f' · {esc(file_row["route_note"])}' if file_row.get("route_note") else "")
    prefix_txt = (f' · prefix <code>{esc(file_row["prefix"])}</code>'
                 if file_row.get("prefix") else "")
    parts.append(
        f'<p class="facts">group <code>{esc(file_row.get("group") or "(root)")}'
        f'</code> · family <b>{esc(file_row.get("family") or "unclassified")}'
        f'</b> · route {route_txt}{note_txt} · access gate <b>'
        f'{esc(file_row.get("access_gate") or access_gate_default)}</b>'
        f'{prefix_txt}</p>')
    # one `lib-pill` chip per DOOR string, in source-evaluation order: a
    # door renders as ONE flat string, so one chip is one grep target.
    # Rendered only when the unit actually carries a door list (internal/
    # unverified/container-role/public units carry none, per symbols.py's
    # resolve_access_doors contract).
    doors = file_row.get("access_doors") or []
    if doors:
        door_chips = "".join(f'<span class="lib-pill">{esc(d)}</span>'
                             for d in doors)
        parts.append(f'<p class="facts">doors: <span class="lib-doors">'
                    f'{door_chips}</span></p>')
    # Refinements ride as plain PROSE lines, never a second grammar:
    # anything beyond an OR-of-conjunctive-doors expression goes into the
    # out-of-band refinements field -- one line per string, esc()'d like
    # every other measured string on this screen.
    for refinement in (file_row.get("access_refinements") or []):
        parts.append(f'<p class="facts lib-refinement">{esc(refinement)}</p>')
    judged_html = _library_judged_strip(uid, dup_artifact, ratified, draft)
    if judged_html:
        parts.append('<hr class="lib-rule">')
        parts.append(judged_html)
    return "".join(parts)


def _library_unit_row(file_row: dict, edges_artifact, table_rows: list,
                      unknown_rows: list, dup_artifact, ratified, draft,
                      with_fold: bool,
                      access_gate_default: str = "public") -> str:
    """Render one Code library row — its badge chips, verdict prose, and
    optional fold.

    @param file_row: the file-plane row for this unit (dict)
    @param edges_artifact: the edges-plane artifact, or None (dict | None)
    @param table_rows: this unit's named-table touch rows (list[dict])
    @param unknown_rows: this unit's string-built (unnamed-table) SQL
        touches (list[dict])
    @param dup_artifact: the duplication-plane artifact, or None
        (dict | None)
    @param ratified: the run's ratified-rulings artifact, or None
        (dict | None)
    @param draft: the run's draft-units artifact, or None (dict | None)
    @param with_fold: whether this row also draws its functions/reach/links
        fold (bool)
    @param access_gate_default: this run's declared default access gate
        (str)
    @return: the row's HTML (str)
    """
    uid = file_row["uid"]
    function_count = len(file_row.get("symbols") or [])
    # an artifact-supplied scalar is coerced, never trusted -- a hostile
    # or corrupt "lines" value must never reach the page as anything but a
    # number or a safe default.
    line_count = _num(file_row.get("lines"), 0)
    folded_tables = _fold_tables_for_display(table_rows)
    chips = [f'<span class="lib-pill">{function_count} fn</span>',
            f'<span class="lib-pill">{line_count} ln</span>',
            f'<span class="lib-pill">{len(folded_tables)} tbl</span>']
    if unknown_rows:
        n_unknown = len(unknown_rows)
        chips.append(f'<span class="lib-pill">unknown SQL · {n_unknown} '
                    f'{count_word(n_unknown, "site", "sites")}</span>')
    access_gate = file_row.get("access_gate")
    # config-not-code law: the default a unit's access gate is
    # compared against is THIS RUN's own declared default, never a
    # hardcoded "public" — a customer whose declared default is "admin"
    # must not see every single unit flagged as a deviation from a
    # default that was never theirs.
    if access_gate and access_gate != access_gate_default:
        chips.append(f'<span class="lib-pill">{esc(access_gate)}</span>')
    verdict = _unlinked_verdict(file_row, edges_artifact)
    verdict_prose = ""
    if verdict is not None:
        kind, payload = verdict
        if kind == "wired":
            chips.append(f'<span class="lib-pill lib-wired">wired · '
                        f'{esc(payload)} inbound</span>')
        elif kind == "review":
            chips.append(f'<span class="lib-pill lib-unlinked">'
                        f'{esc(payload)}</span>')
        else:
            # "not parsed for edges" is row PROSE, never a chip in the
            # verdict slot — the "no dot at all" refusal case. A dashed
            # grey pill still reads as a
            # verdict to a skimming eye; this renders no pill of any kind.
            verdict_prose = (f'<p class="lib-row__verdict">{esc(payload)}'
                            f'</p>')
    header = (f'<div class="lib-row__hd"><code class="lib-row__path">'
             f'{esc(uid)}</code>{"".join(chips)}</div>')
    desc = file_row.get("desc")
    # the escaping contract: a real file header can contain literal
    # `<style>`/`<head>` text; this is the hostile-string render site —
    # esc() unconditionally, never trust a MEASURED string read out of
    # someone else's source.
    desc_html = (f'<p class="lib-desc">{esc(desc)}</p>' if desc else "")
    header = header + desc_html + verdict_prose
    # `data-lib-family` rides every row so the search box can filter on
    # family as well as path/name, at zero extra bytes beyond the
    # attribute itself.
    fam_attr = esc(file_row.get("family") or "")
    if not with_fold:
        return (f'<div class="lib-row" data-lib-unit="{esc(uid)}" '
               f'data-lib-family="{fam_attr}">{header}</div>')
    fold = _library_unit_fold(file_row, folded_tables, unknown_rows, edges_artifact,
                              dup_artifact, ratified, draft,
                              access_gate_default)
    return (f'<div class="lib-row" data-lib-unit="{esc(uid)}" '
           f'data-lib-family="{fam_attr}">{header}'
           f'<details class="lib-fold"><summary>functions, reach, '
           f'links, where it lives</summary>{fold}</details></div>')


def _library_family_panel(run: dict, family_name, files: list,
                          edges_artifact, dup_artifact, ratified, draft,
                          depth: str, access_gate_default: str = "public",
                          all_unclassified_note: bool = False) -> str:
    """Render one family's board of unit rows, grouped by directory, inside
    its own Panel.
    Logic: `family_name=None` draws the Unclassified board instead — the
    one the Families panel's own jump always promises, so it must never
    render as empty while that jump advertises full counts.

    @param run: the run this board belongs to (dict)
    @param family_name: the family to draw, or None for Unclassified
        (str | None)
    @param files: this family's file-plane rows (list[dict])
    @param edges_artifact: the edges-plane artifact, or None (dict | None)
    @param dup_artifact: the duplication-plane artifact, or None
        (dict | None)
    @param ratified: the run's ratified-rulings artifact, or None
        (dict | None)
    @param draft: the run's draft-units artifact, or None (dict | None)
    @param depth: "auto" caps groups/rows/folds, "full" draws everything
        (str)
    @param access_gate_default: this run's declared default access gate
        (str)
    @param all_unclassified_note: whether to state that this scan declares
        no families at all, so every unit landed here (bool)
    @return: the family's Panel HTML (str)
    """
    total = len(files)
    cap = total if depth == "full" else _LIB_UNIT_ROWS_CAP
    fold_cap = total if depth == "full" else _LIB_FOLD_CAP
    drawn_files = files[:cap]

    groups = {}
    for file_row in files:
        # `setdefault(...).append(...)` — buckets each file under its directory group, defaulting
        # ungrouped files to `"(root)"`.
        groups.setdefault(file_row.get("group") or "(root)", []).append(file_row)
    # lambda tuple key with negation — ranks groups by member count descending, tied groups ordered
    # by name.
    group_items = sorted(groups.items(), key=lambda group_entry: (-len(group_entry[1]),
                                                         group_entry[0]))
    group_cap = len(group_items) if depth == "full" else _LIB_GROUP_CAP
    # list comprehension with tuple unpacking + slicing — one group chip per group actually drawn,
    # capped at `group_cap`.
    group_chips = [f'<div class="lib-group"><code>{esc(gname)}</code> '
         f'<span class="lib-pill">{len(gfiles)} '
         f'{count_word(len(gfiles), "unit", "units")}</span></div>'
         for gname, gfiles in group_items[:group_cap]]
    if len(group_items) > group_cap:
        more = count_phrase([(len(group_items) - group_cap, "more group")])
        group_chips.append(f'<p class="artnote">{more} not shown.</p>')

    # a table row with op:"unknown" carries no "table" key by
    # design (string-built SQL, no name claimed) — dropping it here
    # would render a unit whose only SQL is string-built as
    # "no table reach recorded", indistinguishable from a unit that
    # touches no SQL at all.
    tables_by_unit, unknown_by_unit = {}, {}
    if edges_artifact is not None:
        for table_row in edges_artifact.get("tables") or []:
            if table_row.get("op") == "unknown":
                unknown_by_unit.setdefault(table_row["unit"], []).append(table_row)
            elif "table" in table_row:
                tables_by_unit.setdefault(table_row["unit"], []).append(table_row)
    # list comprehension with `enumerate` and chained gets — one row per drawn file, folded only for
    # the first `fold_cap` of them.
    unit_rows = [_library_unit_row(file_row, edges_artifact, tables_by_unit.get(
             file_row["uid"], []), unknown_by_unit.get(file_row["uid"], []),
             dup_artifact, ratified, draft, with_fold=(i < fold_cap),
             access_gate_default=access_gate_default)
         for i, file_row in enumerate(drawn_files)]
    if total > cap:
        more = count_phrase([(total - cap, "more unit")])
        unit_rows.append(f'<p class="artnote">{more} not drawn — rebuild with '
                 f'<code>ambit cockpit --depth full</code> to draw every '
                 f'row.</p>')
    # the fold cap (6) would be a SILENT cap on this screen —
    # every drawn row past the first `fold_cap` carries no <details> fold
    # at all (no Functions/Data reach/Links/Where it lives), so a note
    # on the page says so.
    n_drawn = len(drawn_files)
    if n_drawn > fold_cap:
        no_fold = count_phrase([(n_drawn - fold_cap, "more drawn unit")])
        unit_rows.append(f'<p class="artnote">{no_fold} '
                 f'{count_word(n_drawn - fold_cap, "carries", "carry")} no fold — '
                 f'rebuild with <code>ambit cockpit --depth full</code> to '
                 f'fold every row.</p>')

    body = (f'<div class="lib-groups">{"".join(group_chips)}</div>'
           f'<div class="lib-rows">{"".join(unit_rows)}</div>')
    if all_unclassified_note:
        # when the scan's config declares no families at
        # all (the engine's own DEFAULT, `families: []`), EVERY unit is
        # unclassified — the screen says so in plain words rather than
        # letting a reader guess whether this is a config gap or a data
        # gap.
        body = ('<p class="facts">no families are declared in this '
                'scan&#39;s config — every unit is unclassified.</p>'
                + body)
    # `_panel` owns escaping — esc(label) applied here as well would
    # double-escape an "&" in a family name ("R&D" -> "R&amp;D" ->
    # "R&amp;amp;D" rendered) — and a family NAME renders VERBATIM, never
    # invented title-casing, matching the chips and the name-not-label
    # rule in the Code library header comment above (FAMILY NAMES).
    display_name = family_name if family_name is not None else "Unclassified"
    base_label = f"{display_name} — {total} {count_word(total, 'unit', 'units')}"
    fam_key = family_name if family_name is not None else "unclassified"
    # per-run Panels carry run/repo identity — two repos with a
    # same-named family would render two IDENTICAL title sets, legible
    # only by inspecting `data-panel`, never by reading the screen.
    return _panel(f"audits.library.fam.{run['name']}.{fam_key}",
                 _run_title(base_label, run), "ic-layers", body,
                 count=total)


def _library_families_panel(run: dict, files: list) -> str:
    """Render the Families summary Panel: one chip per family with its unit
    and symbol counts, plus an Unclassified chip when any file carries
    none.

    @param run: the run this board belongs to (dict)
    @param files: this run's file-plane rows (list[dict])
    @return: the Families Panel's HTML (str)
    """
    by_family, by_family_symbols, unclassified = {}, {}, 0
    for f in files:
        family = f.get("family")
        if family is None:
            unclassified += 1
            continue
        by_family[family] = by_family.get(family, 0) + 1
        by_family_symbols[family] = (by_family_symbols.get(family, 0)
                                  + len(f.get("symbols") or []))
    # pluralize honestly ("1 unit", never "1 units").
    # list comprehension — one family chip per declared family, alphabetical, carrying its unit and
    # symbol totals.
    chips = [f'<div class="lib-famchip"><b>{esc(family)}</b> '
            f'<span class="lib-pill">{by_family[family]} '
            f'{count_word(by_family[family], "unit", "units")}</span> '
            f'<span class="lib-pill">{by_family_symbols[family]} '
            f'{count_word(by_family_symbols[family], "symbol", "symbols")}</span></div>'
            for family in sorted(by_family)]
    if unclassified:
        chips.append(f'<div class="lib-famchip"><b>Unclassified</b> '
                    f'<span class="lib-pill">{unclassified} '
                    f'{count_word(unclassified, "unit", "units")}</span></div>')
    body = f'<div class="lib-famchips">{"".join(chips)}</div>'
    return _panel(f"audits.library.families.{run['name']}",
                 _run_title("Families", run), "ic-layers", body,
                 count=len(by_family) + (1 if unclassified else 0))


def _library_totals_panel(run: dict, sym_artifact: dict, edges_artifact,
                          drawn: int, undrawn: int, depth: str) -> str:
    """Render the "What was read" Panel: measured totals, coverage
    exclusions, and the row search box for this run.

    @param run: the run this board belongs to (dict)
    @param sym_artifact: the symbols-plane artifact (dict)
    @param edges_artifact: the edges-plane artifact, or None (dict | None)
    @param drawn: how many unit rows this run's boards actually drew (int)
    @param undrawn: how many more exist but were not drawn (int)
    @param depth: "auto" or "full", passed through to the search-scope note
        (str)
    @return: the Panel's HTML (str)
    """
    totals = sym_artifact.get("totals") or {}
    # totals are artifact-supplied scalars too — coerce, never
    # trust their type.
    n_files = _num(totals.get("files"), 0)
    n_symbols = _num(totals.get("symbols"), 0)
    parts = [f'<p class="facts">' + _method("MEASURED") + f' by '
            f'<code>{esc(_instr_str(sym_artifact))}</code>: '
            f'{n_files} {count_word(n_files, "file", "files")} · '
            f'{n_symbols} {count_word(n_symbols, "symbol", "symbols")}']
    if edges_artifact is not None:
        et = edges_artifact.get("totals") or {}
        n_includes = _num(et.get("includes"), 0)
        n_references = _num(et.get("references"), 0)
        n_calls = _num(et.get("calls"), 0)
        n_tables = _num(et.get("tables"), 0)
        parts.append(f' · {n_includes} {count_word(n_includes, "include edge", "include edges")} · '
                    f'{n_references} {count_word(n_references, "reference", "references")} · '
                    f'{n_calls} {count_word(n_calls, "call edge", "call edges")} · '
                    f'{n_tables} {count_word(n_tables, "table touch", "table touches")} (by '
                    f'<code>{esc(_instr_str(edges_artifact))}</code>)')
    parts.append('.</p>')

    # chained `.get()` fallback wrapped in `list()` — this run's own skipped/blind coverage notes,
    # copied so the edges-plane ones can be appended without mutating the artifact.
    skipped = list((sym_artifact.get("coverage") or {}).get("skipped") or [])
    blind = list((sym_artifact.get("coverage") or {}).get("blind") or [])
    if edges_artifact is not None:
        e_cov = edges_artifact.get("coverage") or {}
        skipped += list(e_cov.get("skipped") or [])
        blind += list(e_cov.get("blind") or [])
    cov = ['<details class="lib-coverage"><summary>what was read, '
          'skipped, and could not be seen</summary>']
    if skipped:
        cov.append("<ul>" + "".join(
            f'<li><code>{esc(s.get("glob", ""))}</code> — '
            f'{esc(s.get("reason", ""))}</li>' for s in skipped) + "</ul>")
    if blind:
        cov.append("<ul>" + "".join(f"<li>{esc(bound)}</li>" for bound in blind)
                  + "</ul>")
    # coverage_bounds: the scan's OWN inventory.json bounds
    # (max_file_bytes, skip_minified, exclude_dirs, ...) each excluded some
    # files before symbols.py ever read them -- a file dropped THERE never
    # reaches `skipped`/`blind` above at all, so without this note the
    # screen would read as full coverage over exactly those files.
    # Only bounds that actually cost a file are shown -- an inactive or
    # zero-cost bound says nothing here, matching this screen's own
    # drop-every-zero convention (count_phrase); the artifact itself still
    # declares every bound, honest-empty included (inventory.py/codelib.py).
    #
    # `run["coverage_bounds"]`
    # is EITHER the measured shape (bounds/total_excluded/honest_empty)
    # OR the UNKNOWN idiom (declared: False, a scan predating this field)
    # OR simply absent (`None`, a record with no coverage bounds; that case
    # renders nothing, test_cb3). The
    # UNKNOWN
    # idiom renders its own plain-words note instead of staying silent --
    # "unknown" must never look the same as "nothing to report."
    cov_bounds_artifact = run.get("coverage_bounds")
    if cov_bounds_artifact is not None and cov_bounds_artifact.get(
            "declared") is False:
        cov.append(
            f'<p class="artnote">{esc(cov_bounds_artifact.get("note") or "coverage bounds unknown for this scan")}</p>')
    elif cov_bounds_artifact:
        cov_bounds = list(cov_bounds_artifact.get("bounds") or [])
        # list comprehension filter — only the bounds that actually excluded a file; a zero-cost or
        # inactive bound says nothing here.
        excluded_bounds = [bound for bound in cov_bounds if bound.get("excluded_count")]
        if excluded_bounds:
            rows = []
            for bound in excluded_bounds:
                files = list(bound.get("excluded_files") or [])
                # generator + join + slicing — the first `_LIB_INVLIST_CAP` excluded file names,
                # escaped and comma-joined.
                shown = ", ".join(esc(f) for f in files[:_LIB_INVLIST_CAP])
                cut = ""
                if len(files) > _LIB_INVLIST_CAP:
                    more = count_phrase(
                        [(len(files) - _LIB_INVLIST_CAP, "more file")])
                    cut = f' <span class="artnote">({more} not shown)</span>'
                # excluded_count is coerced via _num() so a tampered
                # inventory.json
                # with a hostile string there cannot inject. This matches the
                # sibling includes/references/tables counts a few lines up
                # in this same panel.
                excluded_count = _num(bound.get("excluded_count"), 0)
                rows.append(
                    f'<li><code>{esc(bound.get("bound", ""))}</code> excluded '
                    f'{excluded_count} {count_word(excluded_count, "file", "files")} — '
                    f'{esc(bound.get("description", ""))}: {shown}{cut}</li>')
            cov.append("<ul>" + "".join(rows) + "</ul>")
    cov.append("</details>")
    parts.extend(cov)
    # the search box the scope sentence names: one
    # <input type="search"> here,
    # scoped to THIS run's own drawn rows via `data-lib-search`; the tiny
    # filter script lives once in the page's shared JS (cpLibRowMatches).
    parts.append(
        f'<input type="search" class="lib-search" '
        f'data-lib-search="{esc(run["name"])}" '
        f'placeholder="filter this run\'s units by name, path, or '
        f'family…" aria-label="filter the code library rows drawn for '
        f'{esc(run["name"])}">')
    parts.append(_library_search_note(drawn, undrawn, depth))
    return _panel(f"audits.library.totals.{run['name']}",
                 _run_title("What was read", run), "ic-grid",
                 "".join(parts), count=n_files)


def _library_tables_panel(run: dict, edges_artifact, depth: str) -> str:
    """Render the Busiest tables Panel, ranked by reader+writer count.

    @param run: the run this board belongs to (dict)
    @param edges_artifact: the edges-plane artifact, or None (dict | None)
    @param depth: "auto" caps the ranked list, "full" draws every table
        (str)
    @return: the Panel's HTML (str)
    """
    key = f"audits.library.tables.{run['name']}"
    label = _run_title("Busiest tables", run)
    # an empty-state Panel passes count=None, never a printed
    # "0" badge — a zero-badged panel reads as a finding about zero.
    if edges_artifact is None:
        return _panel(key, label, "ic-chart",
                     '<p class="empty">no edges.json for this run — '
                     'table reach is not claimed.</p>', count=None)
    table_index = edges_artifact.get("table_index") or {}
    if not table_index:
        blind = (edges_artifact.get("coverage") or {}).get("blind") or []
        # generator + `next()` with default — the specific blind-spot note about missing CREATE
        # TABLE statements, if this run recorded one.
        zero = next((blind_note for blind_note in blind if "no CREATE TABLE" in blind_note), None)
        empty = esc(zero) if zero else "no tables indexed for this run."
        return _panel(key, label, "ic-chart",
                     f'<p class="empty">{empty}</p>', count=None)
    # lambda + arithmetic negation — ranks tables by total reader+writer count, busiest first.
    ranked = sorted(table_index.items(),
                    key=lambda table_entry: -(table_entry[1]["readers"] + table_entry[1]["writers"]))
    total = len(ranked)
    cap = total if depth == "full" else _LIB_TABLES_CAP
    chips = []
    for name, info in ranked[:cap]:
        ddl = (f', {len(info["ddl_owners"])} ddl'
              if info.get("ddl_owners") else "")
        chips.append(f'<span class="lib-pill">{esc(name)} — '
                    f'{esc(info["readers"])} '
                    f'{count_word(info["readers"], "reader", "readers")}, '
                    f'{esc(info["writers"])} '
                    f'{count_word(info["writers"], "writer", "writers")}{ddl}</span>')
    note = ""
    if total > cap:
        more = count_phrase([(total - cap, "more table")])
        note = f'<p class="artnote">{more} not shown.</p>'
    body = f'<div class="lib-tablechips">{"".join(chips)}</div>{note}'
    return _panel(key, label, "ic-chart", body, count=total)


def _library_unlinked_panel(run: dict, files: list, edges_artifact,
                            depth: str) -> str:
    """Render the "No inbound edge observed" review-queue Panel.

    @param run: the run this board belongs to (dict)
    @param files: this run's file-plane rows (list[dict])
    @param edges_artifact: the edges-plane artifact, or None (dict | None)
    @param depth: "auto" caps the queue, "full" draws every candidate (str)
    @return: the Panel's HTML (str)
    """
    key = f"audits.library.unlinked.{run['name']}"
    label = _run_title("No inbound edge observed", run)
    if edges_artifact is None:
        # absence of edges.json is NOT an all-clear -- the
        # ALL-CLEAR sentence below claims "every parsed unit ... has an
        # inbound edge", which is a MEASURED claim this run never made.
        return _panel(key, label, "ic-link",
                     '<p class="empty">no edges.json for this run — no '
                     'inbound presence is claimed for any unit.</p>',
                     count=None)
    candidates = []
    for file_row in files:
        # tuple indexing on an unnamed verdict — keeps only the files whose verdict is a review
        # candidate, pairing each with its sentence.
        verdict = _unlinked_verdict(file_row, edges_artifact)
        if verdict and verdict[0] == "review":
            candidates.append((file_row, verdict[1]))
    total = len(candidates)
    if not candidates:
        # an empty state is never a "0" badge (count=None, not
        # count=0) — count_phrase's own drop-every-zero doctrine, applied
        # to the Panel object's own count chip.
        return _panel(key, label, "ic-link",
                     '<p class="empty">nothing is queued for review: '
                     'every parsed unit this instrument covered has an '
                     'inbound edge, a route, or falls outside the parsed '
                     'set.</p>', count=None)
    cap = total if depth == "full" else _LIB_UNLINKED_CAP
    # list comprehension with slicing and tuple unpacking — one row per candidate actually drawn,
    # capped at `cap`.
    rows = [f'<div class="lib-row" data-lib-unit="{esc(file_row["uid"])}">'
           f'<code class="lib-row__path">{esc(file_row["uid"])}</code>'
           f'<p class="facts">{esc(sentence)}</p></div>'
           for file_row, sentence in candidates[:cap]]
    note = ""
    if total > cap:
        more = count_phrase([(total - cap, "more unit")])
        note = f'<p class="artnote">{more} not shown.</p>'
    return _panel(key, label, "ic-link", "".join(rows) + note, count=total)


def _library_other_panel(other_runs: list, successor_of: dict) -> str:
    """Render the "Other scans on this disk" summary Panel, one line per
    plane-carrying run that did not make a board.

    @param other_runs: the plane-carrying runs left out of this build's
        boards (list[dict])
    @param successor_of: maps a superseded run's name to the run that
        replaced it (dict)
    @return: the Panel's HTML, or "" when there is nothing to summarize
        (str)
    """
    if not other_runs:
        return ""
    lines = []
    for run in other_runs:
        sym = run.get("symbols") or {}
        totals = sym.get("totals") or {}
        succ = successor_of.get(run["name"])
        note = (f' — superseded by <b>{esc(succ)}</b>, which rescanned '
               f'this repository' if succ else "")
        n_files = totals.get("files", 0)
        n_symbols = totals.get("symbols", 0)
        lines.append(
            f'<div class="lib-other-line"><code>{esc(run["name"])}</code>'
            f'{note}: {esc(n_files)} {count_word(n_files, "file", "files")} · '
            f'{esc(n_symbols)} {count_word(n_symbols, "symbol", "symbols")} · stamp '
            f'<code>{esc(sym.get("generated_at", ""))}</code></div>')
    return _panel("audits.library.other", "Other scans on this disk",
                 "ic-map", "".join(lines), count=len(other_runs))


def _library_run_board(run: dict, depth: str) -> list:
    """Assemble every Panel for one run's Code library board — freshness,
    totals, families, per-family rows, tables, and unlinked review.

    @param run: the run to render (dict)
    @param depth: "auto" caps per-family rows, "full" draws everything
        (str)
    @return: the run's Panels, in draw order (list[str])
    """
    sym = run["symbols"]
    edges = run.get("edges")
    files = sym.get("files") or []
    fam_names = _library_family_order(files)
    # dict comprehension with a nested list comprehension — buckets files by family name, one list
    # per declared family.
    by_fam = {family: [f for f in files if f.get("family") == family]
             for family in fam_names}
    # unclassified files (family is None) are counted in the drawn and
    # total sums below and get a board of their own, so a scan under the
    # engine's DEFAULT config (`families: []`, the field's default in
    # config.py) does not render a census of 0/0 in every family board
    # while the hero/jump above it advertises the real file count.
    unclassified_files = [f for f in files if f.get("family") is None]

    def _cap_of(count):
        """Return the row cap for one family board, honoring `depth="full"`.

        @param count: this family's own row count, used verbatim at full depth (int)
        @return: `count` unchanged at full depth, else `_LIB_UNIT_ROWS_CAP` (int)
        """
        return count if depth == "full" else _LIB_UNIT_ROWS_CAP

    # generator + `sum` with nested `min`/cap calls — total drawn rows across every family board,
    # each capped independently.
    drawn = sum(min(len(by_fam[family]), _cap_of(len(by_fam[family])))
               for family in fam_names)
    drawn += min(len(unclassified_files), _cap_of(len(unclassified_files)))
    # generator + `sum` — total rows that exist across every family, capped or not.
    total = sum(len(by_fam[family]) for family in fam_names)
    total += len(unclassified_files)

    panels = [_library_freshness_panel(run, sym),
             _library_totals_panel(run, sym, edges, drawn, total - drawn,
                                   depth),
             _library_families_panel(run, files)]
    dup_artifact, ratified, draft = (run.get("duplication"),
                                     run.get("ratified"), run.get("draft"))
    # config-not-code law: the run's OWN declared default,
    # carried by load_cockpit_runs — never a hardcoded "public" here.
    access_gate_default = run.get("access_gate_default") or "public"
    for family in fam_names:
        panels.append(_library_family_panel(
            run, family, by_fam[family], edges, dup_artifact, ratified, draft,
            depth, access_gate_default))
    if unclassified_files:
        panels.append(_library_family_panel(
            run, None, unclassified_files, edges, dup_artifact, ratified,
            draft, depth, access_gate_default,
            all_unclassified_note=(len(unclassified_files) == len(files))))
    panels.append(_library_tables_panel(run, edges, depth))
    panels.append(_library_unlinked_panel(run, files, edges, depth))
    return panels


def _library_freshness_panel(run: dict, sym_artifact: dict) -> str:
    """Render the Freshness and provenance Panel for one run: age, verdict,
    and the instrument/engine/config stamp that produced it.

    @param run: the run this board belongs to (dict)
    @param sym_artifact: the symbols-plane artifact to judge (dict)
    @return: the Panel's HTML (str)
    """
    age_words, stale, reason, threshold, declared = _library_freshness(
        sym_artifact)
    verdict = "stale" if stale else "fresh"
    reason_html = f' — {esc(reason)}' if reason else ""
    # never attribute the renderer's OWN 48-hour fallback to the
    # artifact as if it had declared it.
    threshold_html = (f"the artifact&#39;s own {threshold}-hour threshold"
                      if declared else
                      "this artifact declares no threshold; the "
                      "Cockpit&#39;s own 48-hour default applies")
    generated_at = sym_artifact.get("generated_at")
    # the freshness line renders `generated_at` ITSELF, not
    # only the age computed from it — a reader checking the claim against
    # the artifact on disk needs the literal stamp, not just "3 days old".
    stamp_html = f' (stamp <code>{esc(str(generated_at))}</code>)' if generated_at else ""
    body = (
        f'<p class="facts">{esc(age_words)}{stamp_html} — <b>{verdict}</b>'
        f'{reason_html} ({threshold_html}). Read by '
        + _method("MEASURED") + f' instrument '
        f'<code>{esc(_instr_str(sym_artifact))}</code>, engine '
        f'<code>{esc(sym_artifact.get("engine", ""))}</code>, config '
        f'hash <code>{esc(sym_artifact.get("config_hash", ""))}</code>, '
        f'run <code>{esc(run["name"])}</code>.</p>')
    return _panel(f"audits.library.freshness.{run['name']}",
                 _run_title("Freshness and provenance", run),
                 "ic-signal", body)


def _audits_library(runs: list, depth: str = "auto") -> str:
    """Render the Audits ▸ Code library screen: one board per run whose
    plane was drawn, an "other scans" summary, and the glossary.

    @param runs: the scan runs to consider (list[dict])
    @param depth: "auto" collapses to one board per repo, "full" boards
        every plane-carrying run (str)
    @return: the screen's HTML (str)
    """
    board_runs, other_runs = _library_boards(runs, depth)
    successor_of = {scan_run.get("baseline_name"): scan_run["name"] for scan_run in runs
                   if scan_run.get("baseline_name")}
    panels = []
    for run in board_runs:
        panels.extend(_library_run_board(run, depth))
    other_panel = _library_other_panel(other_runs, successor_of)
    if other_panel:
        panels.append(other_panel)
    panels.append(_glossary_panel("audits-library"))
    # generator + `sum` with chained fallback — total files across every drawn board's own symbols
    # plane.
    total_files = sum(len((scan_run["symbols"] or {}).get("files") or [])
                      for scan_run in board_runs)
    # the hero sub names the INSTRUMENT and the RUN, rather
    # than describing the census in the abstract — a reader should be
    # able to tell, from the header alone, which instrument produced
    # these numbers and which run(s) they came from.
    # set comprehension with set difference — distinct instrument names across every board that
    # carries a plane, dropping the empty string.
    instr_names = sorted({_instr_str(scan_run["symbols"]) for scan_run in board_runs
                          if scan_run.get("symbols")} - {""})
    instr_txt = f' by {", ".join(instr_names)}' if instr_names else ""
    run_names = ", ".join(scan_run["name"] for scan_run in board_runs)
    sub = (f'the deterministic, zero-LLM code census{instr_txt} — '
          f'{len(board_runs)} {count_word(len(board_runs), "run", "runs")} '
          f'drawn ({run_names}), {total_files} '
          f'{count_word(total_files, "file", "files")} read; no agent spent a '
          f'token to produce any of it.')
    return (_hero("audits-library", "Code library", esc(sub),
                  crumb=_CRUMB_ROOT[0] + " ▸ Audits ▸ Code library",
                  jumps=_audits_jumps(runs, "audits-library", depth))
           + "".join(panels))


def _modeled_total_spend(runs: list) -> float:
    """Return the modeled total spend across every run, factored out once
    so the Home spend panel and the Finances screen can never disagree
    about "the same" modeled figure.

    @param runs: the scan runs to total (list[dict])
    @return: the modeled spend in dollars, rounded to cents (float)
    """
    total_spend = 0.0
    for run in runs:
        # tuple unpacking with a throwaway `_rows` — only the total is needed here; the per-model
        # breakdown is Finances' own concern.
        total, _rows = estimate_cost(run.get("meter"), run.get("models"))
        if total is not None:
            total_spend = round(total_spend + total, 2)
    return total_spend


def _budget_vs_spend_body(total_spend: float, budget) -> str:
    """Render the budget-vs-spend HTML, labelled MEASURED/MODELED/ASSUMED
    throughout — factored out so the Home spend panel and Finances always
    show the exact same math and wording.

    @param total_spend: the modeled total spend in dollars (float)
    @param budget: the declared budget.json contents, or None when absent
        (dict | None)
    @return: the budget bar plus its MEASURED/MODELED/ASSUMED prose (str)
    """
    bw = []
    if budget:
        monthly_budget = budget.get("monthly_budget_usd", 0)
        # arithmetic + conditional — spend as a percent of budget, capped at 100 so overspend never
        # blows out the bar; zero when no budget figure was given.
        pct = min(100.0, round(100 * total_spend / monthly_budget, 1)) if monthly_budget else 0.0
        bw.append(f'<h3>Budget vs spend — '
                  f'{esc(str(budget.get("developer", "")))}</h3>')
        bw.append(f'<div class="budgetbar" data-budget="{esc(monthly_budget)}" '
                  f'data-spend="{total_spend}">'
                  f'<div class="track"><div class="fill" '
                  f'style="width:{pct}%"></div></div></div>')
        bw.append(f'<p class="facts"><b>${total_spend:.2f}</b> modeled spend '
                  f'of <b>${esc(monthly_budget)}</b> budget ({pct}%) · budget is '
                  + _method("ASSUMED") + ' (set in budget.json'
                  + (f' — {esc(budget["note"])}' if budget.get("note") else "")
                  + ')</p>')
    else:
        bw.append('<p class="empty">no budget set — create budget.json next '
                  'to the runs ({"developer": ..., "monthly_budget_usd": N}) '
                  'and rebuild.</p>')

    bw.append('<p class="facts">token counts are ' + _method("MEASURED")
              + ' by the engine meter (workflow budget counters, harvested '
              'per stage). Dollar figures are ' + _method("MODELED")
              + ': tokens × ' + esc(PRICE_SHEET) + ' ('
              + ", ".join(f"{model} ${input_rate}/${output_rate} per MTok in/out"
                          # generator + nested tuple unpacking + join — lists every model's declared
                          # input/output price per million tokens, alphabetical by model.
                          for model, (input_rate, output_rate) in sorted(RATES.items())) + '), '
              'not an invoice. The tokens column is TOTAL tokens; '
              '$ = (total − output) × input rate + output × output rate. '
              'On a flat-rate plan: '
              '<b>marginal outlay on plan: ~$0 · modeled API value: '
              f'${total_spend:.2f}</b>.</p>')
    return "".join(bw)


# ── jumps for a team's own Home screen. A SCREEN jump descends inside the
# Cockpit and carries a LIVE
# count read from the same source the existing screen already shows
# (never re-derived); it renders in the Header's descent row, the same
# object and the same law as the Audits tab (_audits_jumps). A LINK or
# DOCS jump is not Cockpit navigation, so it renders inside its own
# group's Panel body instead — see _portal_group_panel.
_COUNTLESS_SCREEN_TARGETS = {"permissions", "manager", "home"}
_PLACEHOLDER_DEST = "designed — backend era"


def _portal_default_glyph(item: dict, fallback: str) -> str:
    """Return this item's glyph, defaulting business-emphasis items to the
    wallet badge without ever overriding a glyph the config actually named.

    @param item: the jump or group config, which may declare "glyph" and
        "emphasis" (dict)
    @param fallback: the glyph to use when neither applies (str)
    @return: the glyph token to render (str)
    """
    if item.get("glyph"):
        return item["glyph"]
    return "ic-wallet" if item.get("emphasis") == "business" else fallback


def _portal_screen_jump_count(target, runs, library, tasks, budget):
    """Return the live count a screen jump should show, or None for a
    countless jump — a jump with nothing real to count shows a destination
    phrase instead of a number that would be a false claim.

    @param target: the screen key this jump links to (str)
    @param runs: the scan runs, for run-shaped counts (list[dict])
    @param library: the discovered library assets, for the library count
        (list | None)
    @param tasks: the open tasks list, for the tasks count (list | None)
    @param budget: the declared budget, for the finances figure
        (dict | None)
    @return: the count/figure to display, or None when this target is
        countless (str | None)
    """
    if target in _COUNTLESS_SCREEN_TARGETS:
        return None
    if target in ("audits-scans", "overview"):
        return str(len(runs))
    if target == "audits-ratify":
        # generator + `sum` — total open queue items across every run.
        return str(sum(open_queue_count(run) for run in runs))
    if target == "library":
        return str(len(library or []))
    if target == "tasks":
        return str(len([t for t in tasks or [] if t.get("status") == "open"]))
    if target == "finances":
        return f"${_modeled_total_spend(runs):.2f}"
    return None


def _portal_screen_jump_html(jump: dict, runs, library, tasks, budget) -> str:
    """Render one screen jump in the Header's descent row.

    @param jump: the screen jump's config (dict)
    @param runs: the scan runs, passed through for its live count
        (list[dict])
    @param library: the discovered library assets, passed through
        (list | None)
    @param tasks: the open tasks list, passed through (list | None)
    @param budget: the declared budget, passed through (dict | None)
    @return: the jump's HTML anchor (str)
    """
    target = jump["target"]
    label = jump.get("label") or _SCREEN_LABEL[target]
    glyph = _portal_default_glyph(jump, _TARGET_GLYPH.get(target, "ic-grid"))
    count = _portal_screen_jump_count(target, runs, library, tasks, budget)
    countless = count is None
    # Finances' figure is MODELED (a formula, not an instrument), so it
    # never rides the tabular-nums count slot --
    # that styling IS the page's claim "this is a measurement". It draws
    # exactly like a countless jump (same slot, same non-tabular styling),
    # with the word "modeled" carried in the text itself rather than a
    # separate method tag this cramped a space has no room for.
    modeled = target == "finances"
    cls = ("cp-jump cp-jump--countless"
          if (countless or modeled) else "cp-jump")
    if countless:
        dest = f'<span class="cp-jump__dest">{esc(_PLACEHOLDER_DEST)}</span>'
    elif modeled:
        dest = f'<span class="cp-jump__dest">{esc(count)} modeled</span>'
    else:
        dest = f'<span class="cp-jump__count">{esc(count)}</span>'
    return (f'<a class="{cls}" data-ui-kind="nav" href="#/{esc(target)}">'
            f'{_icon(glyph)}<span class="cp-jump__lbl">{esc(label)}'
            f'</span>{dest}</a>')


def _link_destination_default(href: str) -> str:
    """Return the default destination note for a link jump: the href's
    host, or the address itself for a mailto link, which has no host.

    @param href: the link jump's target URL (str)
    @return: the bare host, or the mailto address, or the href itself when
        neither can be parsed (str)
    """
    parts = urlsplit(href)
    # mailto has no host in the URL sense; the honest default there is the address itself.
    if parts.scheme.lower() == "mailto":
        return parts.path or href
    # the bare host, deliberately not an "opens `<host>`" phrasing — the normative rule is simply
    # the href's host.
    return parts.hostname or href


def _portal_link_jump_html(jump: dict) -> str:
    """Render one link jump — never a count element, only its destination
    note filling that visual slot instead.

    @param jump: the link jump's config, carrying "href" (dict)
    @return: the jump's HTML anchor (str)
    """
    href = jump["href"]
    label = jump.get("label", "")
    glyph = _portal_default_glyph(jump, "ic-link")
    # no count element exists on this jump at all; the destination note fills that visual slot
    # instead.
    note = jump.get("note") or _link_destination_default(href)
    return (f'<a class="cp-jump cp-jump--countless" data-ui-kind="link" '
            f'href="{safe_href(href)}" rel="noopener noreferrer" target="_blank">'
            f'{_icon(glyph)}<span class="cp-jump__lbl">{esc(label)}'
            f'</span><span class="cp-jump__dest">{esc(note)}</span></a>')


def _portal_docs_jump_html(jump: dict, docs_result) -> str:
    """Render the docs jump, its count always the discovered total for its
    declared root, never the post-cap kept number.

    @param jump: the docs jump's config, carrying "root" (dict)
    @param docs_result: the docs-discovery result, or None (dict | None)
    @return: the jump's HTML anchor (str)
    """
    label = jump.get("label") or "Docs"
    glyph = _portal_default_glyph(jump, "ic-book")
    root = jump.get("root")
    per_root = (docs_result or {}).get("per_root", {})
    # always the discovered total for this root, never the post-cap "kept" number — a cap changes
    # what's drawn, never what this count claims was found.
    discovered_total = per_root.get(root, {}).get("discovered_total", 0)
    # `data-goto="lib.mds"` is a real router-safe deep jump into the Library screen, the same
    # mechanism run_cards already use.
    return (f'<a class="cp-jump" data-ui-kind="docs" data-goto="lib.mds" '
            f'href="#/library">{_icon(glyph)}'
            f'<span class="cp-jump__lbl">{esc(label)}</span>'
            f'<span class="cp-jump__count">{discovered_total}</span></a>')


def _portal_descent_row(groups: list, runs, library, tasks, budget) -> str:
    """Render the Header's descent row: every screen jump declared anywhere
    in the config, business-emphasis first, then by declared order, ties
    broken by declaration order.
    Logic: the 6-jump cap is enforced by the loader, never re-checked here.

    @param groups: every group config, in declaration order (list[dict])
    @param runs: the scan runs, passed through for jump counts (list[dict])
    @param library: the discovered library assets, passed through
        (list | None)
    @param tasks: the open tasks list, passed through (list | None)
    @param budget: the declared budget, passed through (dict | None)
    @return: the descent <nav>, or "" when no screen jump is declared (str)
    """
    items = []
    for group_idx, group in enumerate(groups):
        for jump in group.get("tiles") or []:
            if jump.get("kind") != "screen":
                continue
            # tuple sort-key construction with flag-to-int arithmetic — sorts business-emphasis
            # jumps first (0 before 1), then by declared order, then by group position as the final
            # tiebreak.
            business_first = 0 if jump.get("emphasis") == "business" else 1
            key = (business_first, jump.get("order", 0), group_idx)
            items.append((key, _portal_screen_jump_html(
                jump, runs, library, tasks, budget)))
    if not items:
        return ""
    # lambda + tuple indexing — sorts by the (business_first, order, group_idx) key computed above.
    items.sort(key=lambda pair: pair[0])
    return ('<nav class="cp-hero__jumps" aria-label="Your portal">'
            + "".join(html for _key, html in items) + '</nav>')


def _portal_group_panel(group: dict, runs, library, tasks, budget,
                        docs_result=None) -> str:
    """Render one group's Panel: its own link/docs jumps only, since its
    screen jumps already rode into the descent row. Draws nothing when the
    group has no link or docs jumps.

    @param group: the group's config (dict)
    @param runs: the scan runs, passed through for jump counts (list[dict])
    @param library: the discovered library assets, passed through
        (list | None)
    @param tasks: the open tasks list, passed through (list | None)
    @param budget: the declared budget, passed through (dict | None)
    @param docs_result: the docs-discovery result, or None (dict | None)
    @return: the group's Panel HTML, or "" when nothing draws (str)
    """
    # list comprehension with an inline conditional expression — renders each non-screen
    # jump as a link or docs jump depending on its declared kind.
    rows = [_portal_link_jump_html(jump) if jump.get("kind") == "link" else
           _portal_docs_jump_html(jump, docs_result)
           for jump in (group.get("tiles") or [])
           if jump.get("kind") != "screen"]
    if not rows:
        return ""
    body = '<div class="cp-hero__jumps">' + "".join(rows) + '</div>'
    glyph = _portal_default_glyph(group, "ic-grid")
    return _panel(f'portal.{group["id"]}', group["label"], glyph, body)


def _portal_spend_enabled(portal) -> bool:
    """Return whether the spend panel should render on Home — true by
    default, since a team disables it only via one explicit panels[] entry.

    @param portal: the resolved portal config (Portal)
    @return: False only when panels[] declares a spend entry with
        enabled=False; True otherwise (bool)
    """
    for panel_cfg in portal.panels:
        if panel_cfg.get("kind") == "spend" and panel_cfg.get("enabled") is False:
            return False
    return True


def _portal_spend_config(portal) -> dict:
    """Return this portal's own spend panel config, if it declares one.

    @param portal: the resolved portal config (Portal)
    @return: the spend panel's config dict, or {} when none is declared
        (dict)
    """
    for panel_cfg in portal.panels:
        if panel_cfg.get("kind") == "spend":
            return panel_cfg
    return {}


def _portal_spend_panel(runs, budget) -> str:
    """Render the Home Spend Panel, composing the modeled total and the
    budget-vs-spend body exactly as Finances shows them.

    @param runs: the scan runs, for the modeled total spend (list[dict])
    @param budget: the declared budget, or None (dict | None)
    @return: the Panel's HTML (str)
    """
    total_spend = _modeled_total_spend(runs)
    return _panel("portal.spend", "Spend", "ic-wallet",
                  _budget_vs_spend_body(total_spend, budget))


_DOCS_PANEL_DEFAULT_LIMIT = 12


def _portal_docs_home_panel(panel_cfg: dict, docs_result, depth: str) -> str:
    """Render the optional Docs Panel — title, owner, one-line excerpt per
    discovered doc — capped at `limit` per root.
    Logic: `--depth full` lifts the display cap only, never the discovery
    cap; absent `root` combines every declared root's docs; the cut note is
    built from the same discovered_total the docs jump shows, so the two
    surfaces can never disagree.

    @param panel_cfg: the docs panel's config, which may declare "root" and
        "limit" (dict)
    @param docs_result: the docs-discovery result, or None (dict | None)
    @param depth: "auto" applies the limit cap, "full" lifts it (str)
    @return: the Panel's HTML, or "" when no doc was discovered (str)
    """
    root = panel_cfg.get("root")
    per_root = (docs_result or {}).get("per_root", {})
    # an absent root combines every declared root's docs into one list instead of one root's own.
    if root:
        root_result = per_root.get(root, {})
        assets = list(root_result.get("assets", []))
        discovered_total = root_result.get("discovered_total", 0)
        kept = root_result.get("kept", 0)
        resolved_root = root_result.get("resolved_root", "")
    else:
        combined = docs_result or {}
        assets = list(combined.get("assets", []))
        discovered_total = combined.get("discovered_total", 0)
        kept = combined.get("kept", 0)
        resolved_root = ""
    if not assets:
        return ""
    limit = panel_cfg.get("limit", _DOCS_PANEL_DEFAULT_LIMIT)
    # `--depth full` lifts this LIMIT (display) cap only — the max_files DISCOVERY cap, if it fired,
    # is already baked into `assets` before this line runs.
    drawn_assets = assets if depth == "full" else assets[:limit]
    from .docs_discovery import combined_docs_cut_note
    # built from the same discovered_total the docs jump shows, so the two surfaces can never
    # disagree about what "the total" means.
    note = combined_docs_cut_note(discovered_total, kept, len(drawn_assets))
    cut = f'<p class="artnote">{note}</p>' if note else ""
    # names the resolved source directory once, so a reader can tell which tree these docs came
    # from.
    source = (f'<p class="facts">source: <span class="mono">{esc(resolved_root)}'
             f'</span></p>' if resolved_root else "")
    rows = []
    for asset in drawn_assets:
        rows.append(f'<div class="asset"><div class="hd">'
                    f'<b>{esc(asset.get("name", ""))}</b>'
                    f'<span class="count">{esc(asset.get("owner", ""))}</span>'
                    f'</div>'
                    + (f'<p class="facts">{esc(asset["detail"])}</p>'
                       if asset.get("detail") else "")
                    + '</div>')
    return _panel("portal.docs", "Docs", "ic-book",
                  source + cut + "".join(rows), count=discovered_total)


def _default_home_sub(n_drawn: int) -> str:
    """Return the default Home sub-line, naming how many group Panels
    actually drew — never how many the config declared, since a declared
    group can still draw nothing.

    @param n_drawn: how many group Panels actually drew (int)
    @return: the sub-line sentence (str)
    """
    return f"{n_drawn} {count_word(n_drawn, 'group', 'groups')} in this portal."


def _omitted_groups_note(n_omitted: int) -> str:
    """Return the omitted-groups sentence, covering why a declared group can
    draw nothing — every jump being a screen jump that rode into the
    descent row instead.

    @param n_omitted: how many declared groups drew nothing (int)
    @return: the sentence, or "" when nothing was omitted (str)
    """
    if not n_omitted:
        return ""
    return (f'{n_omitted} {count_word(n_omitted, "group holds", "groups hold")} '
            f'no tile to draw here '
            f'and {count_word(n_omitted, "is", "are")} not drawn.')


def _portal_feed_panel(panel_cfg: dict, feeds) -> str:
    """Render one feed Panel: stat chips and/or rows from an
    operator-declared JSON snapshot, its freshness verdict, and an optional
    one-condition alarm.
    Logic: fails closed — on a panel that declares an alarm, an unreadable,
    stale, or unevaluatable feed renders AS an alarm rather than as good
    news; without a declared alarm the same states render as plain-words
    notes.

    @param panel_cfg: the feed panel's config, carrying "id", "label", and
        optionally "alarm"/"jumps"/"rows" (dict)
    @param feeds: every feed's read result, keyed by feed id, or None
        (dict | None)
    @return: the Panel's HTML (str)
    """
    fid = panel_cfg["id"]
    label = panel_cfg["label"]
    # feed-FILE problems degrade here, at panel scope (`feeds.read_feeds` already turned them into
    # verdicts); a CONFIG problem never reaches this function at all — portal.py refuses the file at
    # load, before this ever runs.
    fr = (feeds or {}).get(fid) or {
        "state": "unreadable",
        "reason": "the feed was never read — the build did not receive it",
        "generated_at": None, "age_minutes": None, "data": None,
        "path": panel_cfg.get("path", "")}
    state = fr["state"]
    data = fr["data"]

    alarm = panel_cfg.get("alarm")
    alarm_divs = []

    def _alarm(head_html, what_html, unmeasured=False):
        """Append one alarm div to this panel's alarm list, closed over
        `alarm_divs`.

        @param head_html: the alarm's bold headline, already HTML-safe (str)
        @param what_html: the alarm's explanatory line, already HTML-safe (str)
        @param unmeasured: whether this alarm reads as "not measured" (amber)
            rather than a hard failure (bool)
        @return: None — appends to the enclosing `alarm_divs` list (None)
        """
        cls = "cp-alarm cp-alarm--unmeasured" if unmeasured else "cp-alarm"
        alarm_divs.append(
            f'<div class="{cls}"><b>{head_html}</b>'
            f'<span class="cp-alarm__what">{what_html}</span></div>')

    if alarm is not None:
        field = alarm["field"]
        # tuple unpacking with a conditional expression — reads whichever comparison the config
        # declared, equals or not_equals, as one (op, value) pair.
        op, want = (("equals", alarm["equals"]) if "equals" in alarm
                    else ("not_equals", alarm["not_equals"]))
        if state == "unreadable":
            _alarm(f'{esc(label)}: the feed cannot be read',
                   f'{esc(fr["reason"] or "")} — an alarm that cannot see '
                   f'its feed fails closed, never quiet.')
        else:
            if field not in data:
                _alarm(f'{esc(label)}: the alarm cannot be evaluated',
                       f'the feed carries no field {esc(field)} — missing '
                       f'evidence is never good news, so this reads as an '
                       f'alarm until the feed carries the field again.')
            else:
                got = data[field]
                # conditional expression choosing the comparison operator — applies whichever
                # comparison op was declared against the feed's actual value.
                fired = ((got == want) if op == "equals"
                         else (got != want))
                if fired:
                    # alarm.unmeasured: a listed value still alarms, but
                    # as "not measured", amber — a run that never happened
                    # is not a failing build. alarm.detail: the named
                    # feed field's value leads the what-line (a sentence
                    # lives here, never in a stat chip); its absence is
                    # said out loud, never silent.
                    # membership test with fallback — true when the feed's value is one the config
                    # explicitly listed as merely unmeasured, not a real alarm.
                    soft = str(got) in (alarm.get("unmeasured") or [])
                    cond = (f'the declared condition ({esc(field)} '
                            f'{"is" if op == "equals" else "is not"} '
                            f'{esc(str(want))}) holds.')
                    detail = alarm.get("detail")
                    if detail:
                        dv = data.get(detail)
                        what = (f'{esc(str(dv))} — {cond}'
                                if dv not in (None, "")
                                else f'the feed carries no {esc(detail)} '
                                     f'— {cond}')
                    else:
                        what = cond
                    _alarm(f'{esc(label)}: '
                           f'{"not measured" if soft else "alarm"} — '
                           f'{esc(field)} is {esc(str(got))}',
                           what, unmeasured=soft)
            if state == "stale":
                _alarm(f'{esc(label)}: the feed is stale',
                       f'{esc(fr["reason"] or "")}. A stale reading '
                       f'cannot clear an alarm — fail-closed.')

    parts = list(alarm_divs)

    chip_cfgs = panel_cfg.get("tiles")
    if chip_cfgs and data is not None:
        chips = []
        for chip_cfg in chip_cfgs:
            field = chip_cfg["field"]
            if field in data:
                val = esc(str(data[field]))
            else:
                val = '<span title="absent from the feed">—</span>'
            chips.append(f'<div class="chip" data-ui-kind="data"><b>{val}</b>'
                         f'<span>{esc(chip_cfg["label"])}</span></div>')
        parts.append(f'<div class="chips">{"".join(chips)}</div>')

    rows_cfg = panel_cfg.get("rows")
    n_rows = None
    if rows_cfg and data is not None:
        raw = data.get(rows_cfg["field"])
        if isinstance(raw, list):
            n_rows = len(raw)
            limit = rows_cfg.get("limit", 20)
            cols = rows_cfg["columns"]
            head = "".join(f'<th>{esc(column["label"])}</th>' for column in cols)
            trs = []
            for row in raw[:limit]:
                tds = []
                for column in cols:
                    # conditional expression with a type check — reads this column's field only when
                    # the row is actually a dict; anything else yields no value rather than an
                    # error.
                    v = (row.get(column["field"])
                         if isinstance(row, dict) else None)
                    tds.append(f'<td>{esc(str(v)) if v is not None else "—"}'
                               f'</td>')
                trs.append(f'<tr>{"".join(tds)}</tr>')
            parts.append(f'<table class="lib-symtable"><thead><tr>{head}'
                         f'</tr></thead><tbody>{"".join(trs)}</tbody>'
                         f'</table>')
            if n_rows > limit:
                n_more = n_rows - limit
                parts.append(f'<div class="artnote">{n_more} more '
                             f'{count_word(n_more, "row", "rows")} in the feed, '
                             f'not drawn here (the '
                             f'limit cap).</div>')
        else:
            parts.append(f'<div class="artnote artnote--warn">the feed '
                         f'field {esc(rows_cfg["field"])} is not a list — '
                         f'rows cannot be drawn.</div>')

    if state == "unreadable":
        fresh = (f'the feed could not be read: {esc(fr["reason"] or "")} '
                 f'(path: {esc(str(fr.get("path", "")))})')
    else:
        n = fr["age_minutes"]
        fresh = (f'generated {esc(fr["generated_at"])} — {n} '
                 f'{count_word(n, "minute", "minutes")} ago · verdict: {state}')
        if state == "stale":
            fresh += f' — {esc(fr["reason"] or "")}'
    parts.append(f'<div class="artnote">{fresh}</div>')

    body = (f'<div class="cp-feed" data-feed-state="{state}">'
            f'{"".join(parts)}</div>')
    return _panel(f"portal.{fid}", label, panel_cfg.get("glyph") or "ic-signal",
                  body, count=n_rows, nohide=bool(alarm_divs))


def _home_screen(portal, runs, library, tasks, budget, docs_result=None,
                 depth: str = "auto",
                 feeds=None, cockpit_event_available: bool = False) -> str:
    """Render the Home screen: the descent row, the spend/group/docs/
    binding/feed Panels in one emphasis-then-order sequence, and the
    sub-line's omission note.

    @param portal: the resolved portal config (Portal)
    @param runs: the scan runs (list[dict])
    @param library: the discovered library assets, or None (list | None)
    @param tasks: the open tasks list, or None (list | None)
    @param budget: the declared budget, or None (dict | None)
    @param docs_result: the docs-discovery result, or None (dict | None)
    @param depth: "auto" caps per-panel detail, "full" draws everything
        (str)
    @param feeds: every feed's read result, keyed by feed id, or None
        (dict | None)
    @param cockpit_event_available: whether a live cockpit event feed
        exists, for the binding Panel (bool)
    @return: the screen's HTML (str)
    """
    descent = _portal_descent_row(portal.groups, runs, library, tasks,
                                  budget)

    # emphasis sorts an item first within the panel
    # order, ahead of `order` — spend, every group, the docs panel, and
    # the binding panel all share ONE sequence so "business" content can
    # float above a team's own groups regardless of which kind of panel
    # it is.
    items = []       # (sort_key, html)
    spend_cfg = _portal_spend_config(portal)
    if _portal_spend_enabled(portal):
        # tuple sort-key with flag-to-int arithmetic — sorts business-emphasis first (0 before 1),
        # then declared order, with -1 as the tiebreak so spend outranks same-order groups.
        key = (0 if spend_cfg.get("emphasis") == "business" else 1,
              spend_cfg.get("order", 0), -1)
        items.append((key, _portal_spend_panel(runs, budget)))

    n_drawn_groups = 0
    for idx, group in enumerate(portal.groups):
        panel_html = _portal_group_panel(group, runs, library, tasks, budget,
                                  docs_result)
        if panel_html:
            n_drawn_groups += 1
            # same flag-to-int idiom — business-emphasis sorts first in the tuple key built just
            # below.
            business_first = 0 if group.get("emphasis") == "business" else 1
            items.append(((business_first, group.get("order", 0), idx), panel_html))
    n_omitted_groups = len(portal.groups) - n_drawn_groups

    for idx, panel_cfg in enumerate(portal.panels):
        if panel_cfg.get("kind") == "docs":
            panel_html = _portal_docs_home_panel(panel_cfg, docs_result, depth)
        elif panel_cfg.get("kind") == "binding":
            # reuse the existing "Changes that bind you" panel verbatim
            # (_binding_assets already excludes discovered docs from it).
            # No binding assets -> no empty Panel shell, same "no empty
            # panel" law every other Home panel already keeps.
            panel_html = (_panel("portal.binding", "Changes that bind you",
                         "ic-signal",
                         _binding_panel(library, cockpit_event_available))
                  if _binding_assets(library) else "")
        elif panel_cfg.get("kind") == "feed":
            if panel_cfg.get("enabled") is False:
                panel_html = ""
            else:
                panel_html = _portal_feed_panel(panel_cfg, feeds)
        else:
            panel_html = ""
        if panel_html:
            # same flag-to-int idiom, third occurrence in this function.
            business_first = 0 if panel_cfg.get("emphasis") == "business" else 1
            items.append(((business_first, panel_cfg.get("order", 0), idx), panel_html))
    # lambda + tuple indexing — final draw order: business-first, then declared order, then original
    # position.
    items.sort(key=lambda pair: pair[0])
    panels_html = "".join(html for _key, html in items) + _glossary_panel("home")

    sub_text = portal.sub if portal.sub is not None else \
        _default_home_sub(n_drawn_groups)
    sub_parts = [esc(sub_text)]
    omission_note = _omitted_groups_note(n_omitted_groups)
    if omission_note:
        sub_parts.append(esc(omission_note))
    sub_html = " ".join(sub_parts)

    return (_hero("home", portal.title, sub_html, crumb=_CRUMB_ROOT[0] + " ▸ Home",
                  jumps=descent)
            + panels_html)


_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
           "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _local_stamp(timestamp) -> tuple:
    """Return (the reader's local-time rendering, the exact ISO record) for one ledger timestamp.
    Logic: parses the ISO stamp, converts to the machine's own zone when the
    stamp carries one, and formats the day from a fixed month-name table rather
    than the locale's strftime, so the page renders identical bytes everywhere.

    @param timestamp: the ledger's timestamp field, any shape (str | None | Any)
    @return: (display string, exact ISO string) — both "" / verbatim when unparsable (tuple[str, str])
    """
    raw = str(timestamp or "")
    if not raw:
        return ("no timestamp recorded", "")
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        # a stamp this cannot parse is shown VERBATIM: guessing at a
        # malformed record is how a page starts inventing history
        return (raw, raw)
    # converts to the machine's own zone only when the stamp carries one — a naive datetime has no
    # zone to convert from
    local = parsed.astimezone() if parsed.tzinfo else parsed
    # month name from a fixed table, not strftime("%b"), so the page renders the same bytes
    # regardless of the building machine's locale
    day = f"{local.day} {_MONTHS[local.month - 1]}"
    if local.year != datetime.now().year:
        day = f"{day} {local.year}"
    # keeps the untouched ISO string alongside the display string so the exact record stays
    # comparable and readable
    return (f"{day} {local.strftime('%H:%M')}", raw)


def _action_items_screen(action_items_verdict: dict) -> str:
    """Render the Action items tab: NEEDED items fully open, then OPTIONAL, then Done folded at the bottom.
    Logic: a missing list file reads as "no list yet"; a malformed one is the one
    alarm; otherwise every intro section and NEEDED item stays unfolded so a
    reader never has to click to see what's needed.

    @param action_items_verdict: the action-items list verdict (dict)
    @return: the tab's screen HTML (str)
    """
    from .action_items import render_guide
    # unpacks all three lists at once, each defaulting to empty when absent
    needed, optional, done = (action_items_verdict.get("needed") or [],
                              action_items_verdict.get("optional") or [],
                              action_items_verdict.get("done") or [])
    # one length per list, computed together for the header counts
    n_need, n_opt, n_done = len(needed), len(optional), len(done)
    # the tab's name, written once in _SCREEN_LABEL; the hero's default crumb reads the same entry
    tab_name = _SCREEN_LABEL["action-items"]
    if not action_items_verdict.get("exists"):
        sub = ("No list yet: nothing has been written "
               "at the declared path. That is a fact "
               "about the file, not about you — nothing is claimed either way.")
        body = (f'<p class="facts">Expected at <span class="mono">'
                f'{esc(action_items_verdict.get("path") or "")}</span>. This page only reads '
                f'that file; it never writes it.</p>')
        return (_hero("action-items", tab_name, sub)
                + _panel("action-items.list", "Waiting for you", "ic-flag", body))
    if action_items_verdict.get("malformed"):
        sub = "The list is there but could not be read as the list."
        body = (f'<div class="cp-alarm"><b>The list file could not be '
                f'read as the list</b><span class="cp-alarm__what">'
                f'{esc(action_items_verdict["malformed"])}. Nothing is claimed about what waits '
                f'on you until the file is fixed.</span></div>')
        return (_hero("action-items", tab_name, sub)
                + _panel("action-items.list", "Waiting for you", "ic-flag", body,
                         nohide=True))
    stamp = action_items_verdict.get("updated") or "no stamp"
    owner = ("The list lives in its file; this page only shows it. "
             f"Last updated: {esc(stamp)}.")
    if n_need:
        sub = (f'<b>{n_need} needed</b> · {n_opt} optional · '
               f'{n_done} done. Each guide is written for someone with zero '
               f'context and is shown whole. {owner}')
    else:
        sub = (f'Nothing needs you right now — {n_opt} optional · '
               f'{n_done} done. {owner}')
    parts = []
    # every repeated panel carries its own key (the Panel Bar hides by key)
    for i, item in enumerate(action_items_verdict.get("intro") or [], 1):
        parts.append(_panel(f"action-items.intro.{i}", item["title"], "ic-flag",
                            # intro sections stay unfolded whenever something NEEDED is waiting — a
                            # reader should never have to click to see it
                            render_guide(item["body"]), nohide=bool(n_need)))
    # NEEDED items render before OPTIONAL, in that fixed order
    for kind, rows in (("NEEDED", needed), ("OPTIONAL", optional)):
        for item in rows:
            label = f'{item["n"]}. {kind} — {item["title"]}'
            parts.append(_panel(f'action-items.item.{item["n"]}', label, "ic-flag",
                                render_guide(item["body"]),
                                # NEEDED items render fully open; OPTIONAL ones may fold — only
                                # NEEDED must never require a click
                                nohide=(kind == "NEEDED")))
    if not parts:
        parts.append(_panel("action-items.list", "Waiting for you", "ic-flag",
                            '<p class="facts">Nothing needs you right now.</p>'))
    done_note = render_guide(action_items_verdict.get("done_note") or "")
    done_html = done_note + "".join(
        # item number prefix shown only when the list recorded one; falls back to a placeholder
        # when there are no done items at all
        f'<details class="sec-done"><summary>'
        f'{"" if item.get("n") is None else str(item["n"]) + ". "}{esc(item["title"])}'
        f'</summary>{render_guide(item["body"])}</details>' for item in done) \
        or '<p class="facts">Nothing here yet — items move here when they are finished.</p>'
    parts.append(_panel("action-items.done", "Done", "ic-clipboard", done_html,
                        count=n_done or None))
    # nothing textual after the last Panel: the stamp and the owner line
    # live in the Header's sub (one Header, then only Panels)
    return _hero("action-items", tab_name, sub) + "".join(parts)
def _urcode_stamp_iso(stamp: str) -> str:
    """Convert a run directory's stamp (e.g. run-20260830T054849Z) to an ISO-8601 string, in UTC.

    @param stamp: the run directory's own name, expected 16 characters (str)
    @return: the ISO string, or `stamp` unchanged when it isn't exactly 16 characters (str)
    """
    stamp_text = str(stamp or "")
    if len(stamp_text) != 16:
        return stamp_text
    # slices the fixed run-<date>T<time>Z shape at its known character offsets
    return (f"{stamp_text[0:4]}-{stamp_text[4:6]}-{stamp_text[6:8]}T{stamp_text[9:11]}:{stamp_text[11:13]}:{stamp_text[13:15]}"
            f"+00:00")


def _urcode_screen(verdict: dict) -> str:
    """Render the UrCode tab: the OmniscientNext embed when this run's results files exist, else the absence state.
    Logic: on data, hands off entirely to _next.render_screen; on absence,
    renders the hero plus an alarm only when scan.json itself is torn — the same
    exception the normal-run surface makes.

    @param verdict: the UrCode verdict for this portal (dict)
    @return: the tab's screen HTML (str)
    """
    # builds the run's own folder path from the portal root and this run's directory name
    run_path = os.path.join(verdict.get("root") or "", verdict.get("run_dir") or "")
    # hands off to the embedded viewer only when a run is named AND its results files are actually
    # present
    if verdict.get("run_dir") and _next.has_data(run_path):
        # delegates entirely to the OmniscientNext shell — this screen's own hero/jumps/legend no
        # longer render once results exist
        return _next.render_screen(run_path)
    stamp = verdict.get("stamp") or ""
    shown, _exact = _local_stamp(_urcode_stamp_iso(stamp))
    alarm = ""
    # a torn scan.json is an alarm even in the absence branch — the same exception the normal-run
    # surface makes
    if verdict.get("scan_error"):
        alarm = _panel(
            "urcode.run", "The run", "ic-map",
            '<div class="cp-alarm"><b>The map ran, but its scan.json '
            'could not be read</b><span class="cp-alarm__what">'
            + esc(verdict["scan_error"]) + ' — the run is real, its '
            'facts are not readable; rerun the map.</span></div>',
            nohide=True)
    sub = (f'The map ran on {esc(shown)} ({esc(verdict.get("run_dir") or "")}), but its '
           'results files (results/edges.json and results/symbols.json — '
           'the scan artifacts this screen draws from) are not beside it, '
           'so the map cannot be drawn here. Rerun '
           '<code>ambit map &lt;folder&gt;</code> to write them.')
    return (_hero("urcode", "UrCode", sub,
                  crumb=f"{_CRUMB_ROOT[0]} ▸ UrCode", kicker="")
            + alarm)


def _finances(runs, budget) -> str:
    """Render the Finances screen: budget vs modeled spend, then cost by stage per run.

    @param runs: the loaded runs, undamaged (list[dict])
    @param budget: the declared budget config (Any)
    @return: the screen's HTML (str)
    """
    total_spend = _modeled_total_spend(runs)
    tables = []
    for run in runs:
        # splits estimate_cost's result into this run's total dollars and its per-stage rows
        total, rows = estimate_cost(run.get("meter"), run.get("models"))
        tables.append((run["name"], total, rows))

    budget_body = _budget_vs_spend_body(total_spend, budget)

    stage_rows_html = []
    for name, total, rows in tables:
        stage_rows_html.append(f"<h3>{esc(name)}</h3>")
        if total is None:
            stage_rows_html.append('<p class="empty">not metered — token costs were not '
                      'recorded for this run.</p>')
            continue
        stage_rows_html.append('<table><tr><th scope="col">stage</th>'
                  '<th scope="col">model</th>'
                  '<th scope="col" class="num">total tokens '
                  + _method("MEASURED")
                  + '</th><th scope="col" class="num">output '
                  + _method("MEASURED") + '</th>'
                  '<th scope="col" class="num">$ ' + _method("MODELED")
                  + '</th></tr>')
        for row in rows:
            stage_rows_html.append(f'<tr><td>{esc(row["stage"])}</td>'
                      f'<td>{esc(row["model"])}</td>'
                      f'<td class="num">{_fmt_tok(row["total_tokens"])}</td>'
                      f'<td class="num">{_fmt_tok(row["output_tokens"])}</td>'
                      f'<td class="num">${row["cost"]:.2f}</td></tr>')
        stage_rows_html.append(f'<tr><td><b>total</b></td><td></td><td></td><td></td>'
                  f'<td class="num"><b>${total:.2f}</b></td></tr></table>')

    return (_hero("finances", "Finances",
                  'token spend against a budget. Method labels everywhere: '
                  + _method("MEASURED") + ' numbers name their instrument, '
                  + _method("MODELED") + ' numbers show their formula, '
                  + _method("ASSUMED") + ' numbers are set by a human. A '
                  'modeled dollar is never a paid cost.')
            + _panel("fin.budget", "Budget vs spend", "ic-wallet", budget_body)
            + _panel("fin.stages", "Cost by stage, per run", "ic-chart",
                     "".join(stage_rows_html), count=len(tables)))


# ── Library "MDs" — the two-axis taxonomy. Axis A = WHO the instruction
# binds, with the CONTROL edge shown separately (binding and control are
# different edges; authority edges are boolean). Axis B = TYPE of
# instruction. Same cards, regrouped client-side — the pivot is the
# product's hierarchy made visible, not a listing hack.
_MDS_WHO = [("personal", "Personal"), ("team", "Team"),
            ("organizational", "Organizational")]
_MDS_TYPES = ["practices canon", "orientation / manual", "scan vocabulary",
              "policy / budget"]
# the panel's two pivots as (axis, button label), in bar order; the page opens on the first
_MDS_PIVOTS = (("person", "by person"), ("type", "by type"))
# a card editor's two actions as (button class, attribute naming the card, label), in row order
_MDS_EDIT_ACTIONS = (("mds-btn mds-btn--primary", "data-mds-save", "Save to this browser"),
                     ("mds-btn", "data-mds-undo", "Undo edit"))


def _mds_key(asset) -> str:
    """Return the unique key every `data-mds-*` control and the data island key off.
    Logic: a non-discovered asset keys by its display name — unchanged, so the
    MDs surface as already built, and the tests over it, read the same keys; a
    discovered doc keys by its own path instead, since that population can
    otherwise collide with an engine-canon file sharing the same display name.

    @param asset: one Library MDs asset (dict)
    @return: `a["path"]` for a discovered doc, else `a["name"]` (str)
    """
    # discovered docs key by path, not name — the population that can otherwise collide with an
    # engine-canon file of the same display name
    if asset.get("discovered"):
        # falls back to the display name only if the discovered doc's own path is itself empty
        return str(asset.get("path", "")) or str(asset.get("name", ""))
    return str(asset.get("name", ""))


def _mds_card(asset) -> str:
    """Render one Library MDs asset card: lock state, why-not-editable reason, and its read/edit panel.
    Logic: every `data-mds-*` control keys off `_mds_key(a)`; an oversized canon
    file arrives editable but textless, so no editor is drawn even though the
    flag says editable.

    @param asset: one Library MDs asset (dict)
    @return: the card's HTML (str)
    """
    name = asset.get("name", "")
    # every data-mds-* control below keys off this value, never the display name directly
    key = _mds_key(asset)
    discovered = bool(asset.get("discovered"))
    # a >512KB canon file arrives editable=True with text=None — rendering
    # an editor there would let a save store EMPTY text over a real file.
    # No text ⇒ no editor, an honest note instead.
    has_text = asset.get("text") is not None
    editable = bool(asset.get("editable")) and has_text
    lock = (f'<span class="mds-lock">{_icon("ic-lock")}manager-set — '
            f'immutable to the holder <span class="mds-note">(you can '
            f'read it; your manager changes it)</span></span>'
            if asset.get("locked") else "")
    # a discovered doc is never "structured config, edited in the scan
    # config" -- that line would be false about it. Its real reason
    # differs by whether its text actually rides the island (inline_text)
    # or not.
    if editable or asset.get("locked"):
        why_not = ""
    elif asset.get("editable") and not has_text:
        why_not = ('<span class="mds-note">readable — too large to edit '
                   'here; edit the file itself</span>')
    elif discovered:
        why_not = ('<span class="mds-note">read-only in v1 — edit this '
                   'file where it lives; the editor here covers engine '
                   'canon only for now</span>' if has_text else
                   '<span class="mds-note">this root does not inline its '
                   'text — read the file itself</span>')
    else:
        why_not = ('<span class="mds-note">readable — structured config, '
                   'edited in the scan config, not here</span>')
    # Read/Edit are disclosure controls — aria-expanded rides them,
    # flipped by the JS with each toggle. No text at all means NO Read
    # control either -- a togglable panel that opens on an always-empty
    # <pre> mislabeled "the file as scanned" is worse than naming the real
    # reason once, above, and leaving the panel out entirely.
    tools = ""
    panel = ""
    if has_text:
        tools = (f'<div class="mds-tools">'
                 f'<button type="button" class="mds-btn" '
                 f'aria-expanded="false" data-mds-open="{esc(key)}">Read'
                 f'</button>'
                 + (f'<button type="button" class="mds-btn" '
                    f'aria-expanded="false" '
                    f'data-mds-edit="{esc(key)}">Edit</button>'
                    f'<span class="mds-badge" data-mds-changed hidden>'
                    f'edited in this browser</span>' if editable else "")
                 + '</div>')
        editor = ""
        if editable:
            # each action button carries the card's key in the attribute its handler reads
            actions = "".join(
                start_tag("button", {"type": "button", "class": css_class, attribute: key}) + label + "</button>"
                for css_class, attribute, label in _MDS_EDIT_ACTIONS)
            editor = (
                f'<div class="mds-editor" data-mds-editor hidden>'
                f'<textarea class="mds-editor__ta" data-mds-ta '
                f'spellcheck="false"></textarea>'
                f'<div class="mds-editor__row">{actions}'
                f'<span class="mds-note mds-savestatus" data-mds-savestatus '
                f'hidden></span>'
                f'<span class="mds-note">an edit lives in this browser only '
                f'— it reaches the file when you export the bundle and '
                f'your IDE assistant runs <code>ambit mds apply</code>'
                f'</span></div></div>')
        panel = (f'<div class="mds-panel" data-mds-panel hidden>'
                 f'<div class="mds-panel__cap" data-mds-textlabel>'
                 f'the file as scanned</div>'
                 f'<pre class="mds-panel__text" data-mds-text></pre>'
                 f'<div class="mds-panel__diff" data-mds-diff hidden></div>'
                 f'{editor}</div>')
    return (f'<div class="asset" data-mds-card="{esc(key)}">'
            f'<div class="hd"><b>{esc(name)}</b>'
            f'<span class="count">{esc(asset.get("mtype", ""))}</span></div>'
            f'<p class="facts">binds: <b>{esc(asset.get("binds", ""))}</b>'
            f' · controlled by: <b>{esc(asset.get("control", ""))}</b>'
            f' · source: {esc(asset.get("path", ""))}</p>'
            f'{lock}{why_not}{tools}{panel}</div>')


def _mds_grouped(assets, key_of, order) -> str:
    """Group assets by a caller-supplied key, in a fixed order first, then any other keys found, alphabetized.

    @param assets: the assets to group (list[dict])
    @param key_of: extracts the grouping key from one asset (Callable[[dict], str])
    @param order: the fixed label order to try first (list[str])
    @return: the groups' HTML, one heading + its cards per group (str)
    """
    groups = []
    for label in order:
        # every asset whose computed key matches this fixed-order label
        members = [asset for asset in assets if key_of(asset) == label]
        if members:
            groups.append((label, members))
    # every key not already covered by the fixed order, deduplicated by set difference and
    # alphabetized
    extras = sorted({key_of(asset) for asset in assets} - {group_label for group_label, _ in groups})
    for label in extras:
        # same per-label filter as above, now for a key the fixed order didn't name
        groups.append((label, [asset for asset in assets if key_of(asset) == label]))
    w = []
    for label, members in groups:
        w.append(f'<div class="mds-group"><div class="mds-group__hd">'
                 f'{esc(label)}<span class="count">{len(members)}</span>'
                 f'</div>'
                 + "".join(_mds_card(asset) for asset in members)
                 + '</div>')
    return "".join(w)


def _mds_body(library) -> str:
    """Render the MDs panel body: the same cards pivoted by person or by instruction type.

    @param library: the Library's instruction assets, mixed with non-MDs entries (list[dict])
    @return: the pivot bar plus both grouped views' HTML (str)
    """
    # keeps only assets classified onto the MDs axes (mtype set)
    mds = [a for a in library or [] if a.get("mtype")]
    if not mds:
        return ('<p class="empty">no md instruction files classified onto '
                'the axes yet — they appear here as the scan collects '
                'them.</p>')
    who_label = dict(_MDS_WHO)
    # maps a raw "binds" value to its display label, falling back to the raw value itself when
    # unrecognized
    person = _mds_grouped(mds,
                          lambda a: who_label.get(a.get("binds"),
                                                  a.get("binds", "")),
                          [label for _k, label in _MDS_WHO])
    # groups the same assets by their raw instruction type instead of by who they bind
    typev = _mds_grouped(mds, lambda a: a.get("mtype", ""), _MDS_TYPES)
    # ONE export action for the whole panel — the bundle is the only
    # way an edit leaves this browser. Server-rendered disabled; the JS
    # enables it when edits exist.
    exportbar = (
        '<div class="mds-exportbar">'
        '<button type="button" class="mds-btn mds-btn--primary" '
        'data-mds-export disabled>Nothing to export yet</button>'
        '<span class="mds-note">edits live in this browser; the export '
        'downloads <code>mds-edits.json</code> and your IDE assistant '
        'applies it with <code>ambit mds apply</code> (it picks up the '
        'newest bundle in your Downloads) — allowlisted and versioned; '
        'this page itself changes nothing.</span></div>')
    views = {"person": person, "type": typev}
    pivots, panes = [], []
    # one pivot button and one view per axis; the first axis is the one the page opens on, so its
    # button is drawn pressed and only its view is drawn unhidden
    for axis, label in _MDS_PIVOTS:
        shown = axis == _MDS_PIVOTS[0][0]
        pivots.append(start_tag("button", {
            "type": "button", "class": "mds-pivot-btn active" if shown else "mds-pivot-btn",
            "aria-pressed": "true" if shown else "false", "data-mds-pivot": axis}) + label + "</button>")
        panes.append(start_tag("div", {"class": "mds-view", "data-mds-view": axis, "hidden": not shown})
                     + views[axis] + "</div>")
    pivot_bar = start_tag("div", {"class": "mds-pivotbar"}) + "".join(pivots) + "</div>"
    return exportbar + pivot_bar + "".join(panes)


def _library(library, docs_cut_note: str = "") -> str:
    """Render the Library screen: instruction assets, then the MDs pivot panel.

    @param library: the discovered instruction assets (list[dict])
    @param docs_cut_note: a note when a discovery cap trimmed the docs count, else "" (str)
    @return: the screen's HTML (str)
    """
    w = []
    if docs_cut_note:
        w.append(f'<p class="artnote">{docs_cut_note}</p>')
    if not library:
        w.append('<p class="empty">no instruction assets found next to the '
                 'runs or the engine.</p>')
    else:
        for asset in library:
            w.append(f'<div class="asset"><div class="hd">'
                     f'<b>{esc(asset.get("name", ""))}</b>'
                     f'<span class="count">{esc(asset.get("kind", ""))}</span>'
                     f'</div>'
                     f'<p class="facts">owner: <b>{esc(asset.get("owner", ""))}</b>'
                     f' · may edit: {esc(asset.get("may_edit", ""))}'
                     + (f' · {esc(asset["detail"])}' if asset.get("detail") else "")
                     + "</p></div>")
    # counts the same MDs-classified subset _mds_body draws, for this panel's own header count
    n_mds = len([asset for asset in library or [] if asset.get("mtype")])
    return (_hero("library", "Library",
                  'the instruction assets in play — md files, configs, '
                  'harnesses — each with its owner and who may edit it. '
                  'This is the visible seed of the instruction fabric: '
                  'today read-only, later permissioned like the org chart.')
            + _panel("lib.assets", "Instruction assets", "ic-book",
                     "".join(w), count=len(library))
            + _panel("lib.mds", "MDs — the instruction fabric", "ic-layers",
                     _mds_body(library), count=n_mds)
            + _glossary_panel("library"))


def _mds_island(library) -> str:
    """Build the MDs data island: one JSON script tag carrying each asset's full text, fingerprint and editability.
    Logic: keys by `_mds_key(a)` — path for a discovered doc, name otherwise,
    never the raw display name — so a discovered doc sharing a name with engine
    canon can never overwrite that entry; every `<` is JSON-escaped so hostile
    file content can't close the script element.

    @param library: the discovered instruction assets (list[dict])
    @return: the `<script type="application/json">` element (str)
    """
    data = {}
    for asset in library or []:
        if not asset.get("mtype"):
            continue
        # keys by _mds_key(a) — path for a discovered doc, name otherwise — never the raw display
        # name
        data[_mds_key(asset)] = {
            "path": str(asset.get("path", "")),
            "sha1": asset.get("sha1"),
            "editable": bool(asset.get("editable")),
            "locked": bool(asset.get("locked")),
            "text": asset.get("text"),
        }
    # NO raw '<' survives in the island: every one becomes the JSON escape
    # \\u003c, so hostile file content can neither close the script element
    # nor smuggle a tag past the page's fear-language/escaping guards.
    payload = script_json(data)
    return (f'<script type="application/json" id="cp-mds-data">'
            f'{payload}</script>')


def _tasks_panel(tasks) -> str:
    """Render the Pinned tasks panel from the manifest's open tasks, pinned first.
    Logic: one plain asset card per open task — title, id, pinned mark,
    summary, items and instruction.

    @param tasks: the manifest's tasks, any status (list[dict] | None)
    @return: the panel's HTML, "" when there are no open tasks (str)
    """
    # keeps only tasks not yet closed
    open_t = [task for task in tasks or [] if task.get("status") == "open"]
    # pinned tasks sort first (False < True), then oldest-created, then id as a final tiebreak
    open_t.sort(key=lambda task: (not task.get("pinned"), task.get("created") or "",
                               str(task.get("id") or "")))
    if not open_t:
        return ""
    w = []
    for task in open_t:
        w.append(f'<div class="asset" data-task="{esc(str(task.get("id", "")))}">'
                 f'<div class="hd"><b>{esc(str(task.get("title", "")))}</b>'
                 f'<span class="count">{esc(str(task.get("id", "")))}'
                 f'{" · pinned" if task.get("pinned") else ""}</span></div>'
                 f'<p class="facts">{esc(str(task.get("summary", "")))}</p>'
                 '<ul class="members">'
                 + "".join(f'<li><code>{esc(str(i.get("cluster", "")))}'
                           f'</code> {esc(str(i.get("action", "")))} · '
                           f'evidence: {esc(str(i.get("evidence", "")))}</li>'
                           for i in task.get("items") or [])
                 + '</ul>'
                 f'<p class="facts">{esc(str(task.get("instruction", "")))}</p>'
                 '</div>')
    return _panel("tasks.pinned", "Pinned from AmbitGraph", "ic-clipboard",
                  "".join(w), count=len(open_t))


def _prompts_panel(prompts) -> str:
    """Render the Manager screen's Prompts panel from the portal's declared prompts folder.
    Logic: the texts are data kept current outside this page; an emitter that
    fails closed on a broken file is the quietest failure, so every absence is
    said in words.

    @param prompts: the prompts folder's read verdict (dict | None)
    @return: the panel's HTML, "" when no root is declared (str)
    """
    # undeclared root renders nothing at all — never an alarm; a DECLARED root that's broken (below)
    # does alarm
    if not prompts or not prompts.get("declared"):
        return ""
    if prompts.get("note"):
        body = ('<div class="cp-alarm"><b>The prompts folder could not be '
                'read</b><span class="cp-alarm__what">'
                + esc(prompts["note"]) + '</span></div>')
        return _panel("manager.prompts", "Prompts", "ic-chat", body)
    items, usable = [], 0
    for i, prompt in enumerate(prompts.get("prompts") or []):
        if prompt.get("error"):
            items.append(
                '<div class="cp-alarm"><b>the prompt file '
                + esc(prompt["name"]) + ' could not be used</b>'
                '<span class="cp-alarm__what">' + esc(prompt["error"])
                + '</span></div>')
            continue
        usable += 1
        pid = f"cp-prompt-{i}"
        about = (f'<p class="sub">{esc(prompt["about"])}</p>'
                 if prompt.get("about") else "")
        items.append(
            f'<div class="cp-prompt-item"><div class="cp-prompt-hd">'
            f'<b>{esc(prompt["title"])}</b>'
            f'<button class="cp-prompt-copy" type="button" '
            f'data-prompt="{pid}">Copy</button></div>'
            + about
            + f'<pre class="cp-prompt" id="{pid}">{esc(prompt["text"])}</pre>'
            f'</div>')
    if not items:
        items.append('<p class="facts">the declared prompts folder holds '
                     'no prompt yet.</p>')
    return _panel("manager.prompts", "Prompts", "ic-chat",
                  "".join(items), count=usable or None)


# each placeholder screen tells its own story (sub + blurb), so the three
# never read as copy-paste, and the era is said in plain words where a
# reader first meets it.
_LATER = [
    ("permissions", "Permissions", "ic-lock",
     "Who may read or change each Library asset, per person. Not enforced "
     "yet — that arrives in the backend era, when this local tool grows a "
     "server and accounts.",
     "read/write per asset per person — designed now, enforced later; "
     "today every asset already shows its intended owner in Library."),
    ("manager", "Manager dashboard", "ic-people",
     "Your team's views in one place — each person's instructions, "
     "authorizations, and budgets, with manager-set assets locked to "
     "their holders. Arrives with accounts.",
     "a manager sees and edits what binds each subordinate: instructions, "
     "authorizations, budgets, immutability — the org chart made "
     "operational."),
    ("tasks", "Tasks / deliverables", "ic-clipboard",
     "Work handed from AmbitGraph to the IDE, pinned accepted-lists "
     "first. Its seeds are live today: the IDE session events feed on "
     "Overview, and an Accept all pins a task here once its export is "
     "ingested.",
     "auto-updated from IDE sessions — every deliverable will carry its "
     "provenance receipt: which existing units the AI drew on, what was "
     "newly written."),
]


# the floating buttons in page order, as (name, purpose, id of the panel it opens, glyph,
# markup after the glyph); the name gives the id and the modifier class, and the panels button
# carries the count badge the page script fills in and shows
_FABS = (
    ("chat", "Ask your assistant", "cp-chatpanel", "ic-chat", ""),
    ("panels", "Blocks on this screen", "cp-panelbar", "ic-hammer",
     start_tag("span", {"class": "cp-fab-badge", "id": "cp-fab-badge", "hidden": True}) + "0</span>"),
)


def _fabs() -> str:
    """Render the two floating chrome controls (Panel Bar, chat) and their panels, outside every screen section.

    @return: the fixed chrome HTML (str)
    """
    buttons = []
    for name, purpose, panel, glyph, extra in _FABS:
        # each fab tells assistive tech what it opens and whether it is open (aria-controls /
        # aria-expanded, flipped by the JS toggles); its purpose is both its tooltip and its name
        buttons.append(start_tag("button", {
            "class": f"cp-fab cp-fab-{name}", "id": f"cp-fab-{name}", "type": "button", "title": purpose,
            "aria-expanded": "false", "aria-controls": panel, "aria-label": purpose})
            + _icon(glyph) + extra + "</button>")
    return (
        "".join(buttons) +
        f'<div class="cp-panelbar" id="cp-panelbar" hidden>'
        f'<div class="cp-panelbar__hd"><span>Blocks on this screen</span>'
        f'<button class="cp-panelbar__showall" id="cp-panelbar-showall" '
        f'type="button">Show all</button></div>'
        f'<div class="cp-panelbar__rows" id="cp-panelbar-rows"></div>'
        f'</div>'
        f'<div class="cp-chatpanel" id="cp-chatpanel" hidden>'
        f'<div class="cp-chatpanel__hd">Ask your assistant</div>'
        f'<p class="cp-chatpanel__honest">This page has no model inside '
        f'— nothing leaves this file. It writes a prompt carrying what is '
        f'on screen; paste it to your assistant.</p>'
        f'<textarea class="cp-chat__q" id="cp-chat-q" '
        f'placeholder="Your question…"></textarea>'
        f'<textarea class="cp-chat__preview" id="cp-chat-preview" '
        f'readonly></textarea>'
        f'<button class="cp-chat__copy" id="cp-chat-copy" type="button">'
        f'Copy prompt for your assistant</button>'
        f'</div>'
    )


def _portal_docs_overall_cut_note(docs_result) -> str:
    """Return the Library's one-line statement of what a docs-discovery cap trimmed, combined across every declared root.
    Logic: one wording serves both surfaces — the jump count says the discovered
    total, this note says what was actually drawn.

    @param docs_result: the docs-discovery result, or None when nothing was declared (dict | None)
    @return: the combined cut note, "" when no root's cap fired (str)
    """
    if not docs_result:
        return ""
    from .docs_discovery import cut_note
    # one cut-note candidate per declared root, computed from each root's own discovered/kept counts
    notes = [cut_note(root_result["discovered_total"], root_result["kept"])
            for root_result in docs_result.get("per_root", {}).values()]
    # combines only the roots whose cap actually fired; a root with nothing cut contributes nothing
    return " ".join(note for note in notes if note)


def build_shell(runs: list, budget, events: list, library: list,
                tasks: list = None, demo: bool = False,
                depth: str = "auto", portal=None, docs=None,
                feeds=None, cockpit_event_available: bool = False,
                action_items=None,
                urcode=None, prompts=None) -> str:
    """Assemble the whole cockpit page: chrome, every screen section in DOM order, and the data islands.
    Logic: a screen exists only when its data was declared (portal,
    action items, UrCode) — an undeclared input leaves no trace of that
    screen in the page; a damaged run renders as an honest card
    and never reaches the audit surfaces.

    @param runs: every loaded run, some possibly carrying {"name", "error"} (list[dict])
    @param budget: the declared budget config (Any)
    @param events: IDE session events for the Overview screen (list[dict])
    @param library: the discovered instruction assets (list[dict])
    @param tasks: the manifest's tasks, any status (list[dict] | None)
    @param demo: True when this page is filled by synthetic no-LLM data (bool)
    @param depth: the audit depth setting used across screens (str)
    @param portal: the portal.json config, or None when absent (Any)
    @param docs: the docs-discovery result, or None (dict | None)
    @param feeds: named feed verdicts, keyed by feed id (dict | None)
    @param cockpit_event_available: whether IDE session events are wired up (bool)
    @param action_items: the action-items list verdict, when declared (dict | None)
    @param urcode: the UrCode verdict for this portal, or None (dict | None)
    @param prompts: the prompts folder's read verdict (dict | None)
    @return: the complete HTML page (str)
    """
    # error state: a run the loader could not read arrives as
    # {"name", "error"} — it renders as an honest card on Overview and
    # NEVER leaks into the audit surfaces or the jump counts.
    # runs the loader could not read, split off before anything else sees them
    damaged = [run for run in runs if run.get("error")]
    # the working set from here on: only runs that loaded cleanly
    runs = [run for run in runs if not run.get("error")]
    # set before a single screen renders: a crumb resolved mid-build
    # would make the first screens disagree with the last
    _CRUMB_ROOT[0] = _page_name(portal) or "AmbitGraph"
    out = []
    w = out.append
    refresh = ""
    if portal is not None and portal.refresh_seconds is not None:
        # a page meant to sit open in a tab reloads itself — declared in
        # portal.json (bounded there), emitted here, never
        # post-process-injected. No portal, or no declaration -> no meta
        # tag at all.
        refresh = start_tag("meta", {"http-equiv": "refresh", "content": portal.refresh_seconds})
    _name = _page_name(portal)
    w(page_opening("AmbitGraph " + _name if _name else "AmbitGraph", _SHELL_CSS, head=refresh))
    # theme boot — BEFORE first paint, so a stored light choice never
    # flashes dark. It shares cpStore's one key ('theme'); it reads the
    # store directly only because cpStore is not defined this early, and
    # it sanitizes to the two legal values (fail-safe to the dark root).
    w("<script>" + THEME_BOOT_JS + "</script>")
    w(_sprite())
    w(_topbar(len(runs), portal=portal, action_items=action_items,
              urcode=urcode))
    # something NEEDED waits on the operator -> the page opens on the
    # Action items tab (the router reads CP_OPEN_FIRST once)
    _opens_first = bool(action_items and action_items.get("opens_first"))
    if _opens_first:
        w("<script>var CP_OPEN_FIRST = '#/action-items';</script>")
    if demo:
        # a demo cockpit is filled by SYNTHETIC no-LLM journals; label it
        # loudly so a viewer never mistakes it for a real scan (never hide
        # demo data).
        # weight 500 — the no-bold law binds the demo banner too;
        # the red ground and uppercase carry the loudness
        w('<div style="background:#8a1f1f;color:#fff;text-align:center;'
          'padding:8px 12px;font:500 14px system-ui,sans-serif">'
          'SYNTHETIC DEMO DATA — filled offline (no LLM), not a real scan'
          '</div>')
    w('<div class="trust"><b>This page changes nothing.</b> It shows scan '
      'artifacts read from this disk when it was built and loads nothing '
      'from elsewhere; links your team added open only when clicked, and '
      'rulings and edits become actions only when you export and ingest '
      'them.</div>')

    w('<main class="screens">')
    if portal is not None:
        # the Home screen exists ONLY when a portal config loaded — absent,
        # this line never runs and the page carries no Home section.
        home_html = _home_screen(portal, runs, library, tasks, budget, docs,
                                 depth, feeds, cockpit_event_available)
        w(f'<section data-screen="home">{home_html}</section>')
    # the class attribute is built OUTSIDE the f-strings: a backslash inside
    # an f-string expression is a SyntaxError on 3.11 (legal only from 3.12)
    _on_attr = ' class="on"'
    if action_items and action_items.get("declared"):
        w(f'<section data-screen="action-items"{_on_attr if _opens_first else ""}>'
          f'{_action_items_screen(action_items)}</section>')
    w(f'<section data-screen="overview"{"" if _opens_first else _on_attr}>'
      f'{_overview(runs, events, damaged, library, cockpit_event_available)}'
      f'</section>')
    w(f'<section data-screen="audits-scans">{_audits_scans(runs, depth)}'
      f'</section>')
    w(f'<section data-screen="audits-ratify">{_audits_ratify(runs, depth)}'
      f'</section>')
    if _has_library_plane(runs):
        # the same rule as the Home screen — absent, this line never runs
        # and the page carries no Code library section.
        w(f'<section data-screen="audits-library">'
          f'{_audits_library(runs, depth)}</section>')
    w(f'<section data-screen="finances">{_finances(runs, budget)}</section>')
    if urcode and urcode.get("ran"):
        # a tab only for a surface that RAN, and nothing for what did not
        w(f'<section data-screen="urcode">{_urcode_screen(urcode)}</section>')
    w(f'<section data-screen="library">'
      f'{_library(library, _portal_docs_overall_cut_note(docs))}</section>')
    # five-tuple per not-yet-built screen: its key, label, icon, teaser sub, and body blurb
    for name, label, icon, sub, blurb in _LATER:
        body = (f'<div class="later">{esc(blurb)} This screen exists now so '
                f'the information architecture — the product — is already '
                f'whole; the backend era fills it in.</div>')
        seeded = _tasks_panel(tasks) if name == "tasks" else (
            _prompts_panel(prompts) if name == "manager" else "")
        w(f'<section data-screen="{name}">'
          + _hero(name, label, esc(sub))
          + seeded
          + _panel(f"{name}.later", "What arrives here", icon, body)
          + "</section>")
    w("</main>")
    w(_fabs())
    w(_mds_island(library))
    w(_binding_island(library))
    w(f"<script>{_SHELL_JS}</script>")
    w("</body>\n</html>")
    return "\n".join(out)
