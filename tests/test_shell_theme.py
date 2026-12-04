"""The menu and colour scheme of the cockpit shell (the local
dashboard). Pins:

  * ambitgraph.design_tokens is the ONE token source — this shell
    consumes it here, the map surfaces consume it on their side (one
    design across both). The CSS token blocks are
    GENERATED from the module, so a hand-edit of either half goes red
    instead of drifting a shade at a time.
  * the ROOT is dark and light is the override (:root carries the dark
    world, html[data-theme="light"] carries the light one).
  * the page boots from the stored choice with dark as the default, and
    the top bar carries the two-sided switch — one side says light, one
    side says dark — inside the constant navy frame.
  * the contrast floors that guard the light theme are the LAW, not a
    property of one palette: the same pairs hold in both themes.
  * no swept tint literal survives outside the generated token blocks —
    completeness of the sweep is definitional, never a memory.
"""
import re

import pytest

from ambitgraph.shell import _SHELL_CSS, _topbar, build_shell


# ── the instrument: WCAG 2.x relative-luminance contrast ────────────────
def _lum(hexv: str) -> float:
    hexv = hexv.lstrip("#")
    def lin(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(int(hexv[i:i + 2], 16) / 255) for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(fg: str, bg: str) -> float:
    a, b = _lum(fg), _lum(bg)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def _flat(css: str) -> str:
    return re.sub(r"\s", "", css)


def _panel(css_flat: str, selector_re: str) -> str:
    m = re.search(selector_re + r"\{(.*?)\}", css_flat)
    assert m, f"token block {selector_re!r} is missing from the CSS"
    return m.group(1)


def _rules(css: str) -> list:
    """Every innermost rule of a stylesheet as its selectors and its flattened body, comments removed.

    @param css: stylesheet text (str)
    @return: one (selectors, body) pair per rule; selectors whitespace-normalised (list[tuple[list[str], str]])
    """
    # comments dropped first, so a brace or a selector written inside one is never read as a rule
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    # each "selectors { body }" holding no inner brace — the rules inside an at-rule included
    return [([" ".join(selector.split()) for selector in selectors.split(",")], _flat(body))
            for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css)]


# ── the single source ───────────────────────────────────────────────────
def test_design_tokens_is_the_single_source():
    from ambitgraph import design_tokens as dt
    assert dt.DARK and dt.LIGHT and dt.FRAME
    # the two palettes answer for the SAME token census — a token added
    # to one theme and forgotten in the other is a build error, not a
    # runtime surprise
    assert set(dt.DARK) == set(dt.LIGHT)
    # ORDER answers for exactly that
    # census, no dupes — _decls consumes the themes THROUGH ORDER, so an
    # ORDER that drifted from the dicts (say, hand-frozen to a literal
    # list before a token was added) would drop tokens SILENTLY: a missing
    # key raises, an unlisted one just never emits.
    assert set(dt.ORDER) == set(dt.DARK)
    assert len(dt.ORDER) == len(set(dt.ORDER))
    css = _flat(_SHELL_CSS)
    root = _panel(css, r":root")
    light = _panel(css, r'html\[data-theme="light"\]')
    for name, value in dt.DARK.items():
        want = re.sub(r"\s", "", f"--{name}:{value}")
        assert want in root, f"--{name} missing from :root"
    for name, value in dt.LIGHT.items():
        want = re.sub(r"\s", "", f"--{name}:{value}")
        assert want in light, f"--{name} missing from the light override"


def test_the_root_is_dark():
    """The dive's architecture verbatim: dark IS the root world."""
    from ambitgraph import design_tokens as dt
    css = _flat(_SHELL_CSS)
    root = _panel(css, r":root")
    assert f"--bg:{dt.DARK['bg']}" in root
    assert dt.DARK["bg"] != dt.LIGHT["bg"]  # a real dark, not an alias


# ── the boot and the switch ─────────────────────────────────────────────
def test_the_page_boots_from_the_stored_choice_dark_default():
    html = build_shell([], None, [], [])
    boot = re.search(r"<script>[^<]*ambit-cp-theme[^<]*</script>", html)
    assert boot, "no theme boot script on the built page"
    assert "'dark'" in boot.group(0) or '"dark"' in boot.group(0)
    # the boot runs before the chrome paints — ahead of the top bar's
    # MARKUP (the bare substring would match the CSS rule in <style>,
    # which sits before <body> by construction)
    assert html.index(boot.group(0)) < html.index('<header class="cp-topbar"')


def test_the_topbar_carries_the_two_sided_switch():
    bar = _topbar(1)
    assert 'data-t="light"' in bar and 'data-t="dark"' in bar
    assert '◐ light' in bar and '◑ dark' in bar
    # operable: each side is a button in the accessibility tree
    assert bar.count('role="button"') >= 2


# ── the floors are the law, the palette is the variable ─────────────────
# (fg token, bg token, floor) — text floors 4.5:1 (AA), the operated-
# control boundary 3:1 (WCAG 1.4.11), same pairs both themes.
FLOOR_PAIRS = [
    ("ink", "card", 4.5), ("ink", "bg", 4.5),
    ("soft", "card", 4.5), ("dim", "card", 4.5),
    ("dim", "card2", 4.5), ("dim", "bg", 4.5),
    ("accent-text", "card", 4.5), ("accent-dark", "card", 4.5),
    ("ok-text", "tint-ok", 4.5), ("warn-text", "tint-warn", 4.5),
    ("bad", "tint-bad", 4.5), ("accent-text", "tint-bad", 4.5),
    ("violet-text", "tint-violet", 4.5),
    ("indigo-text", "tint-indigo", 4.5),
    ("pick-ink", "pick", 4.5),
    ("line-control", "card", 3.0),
]


@pytest.mark.parametrize("theme_name", ["LIGHT", "DARK"])
def test_the_contrast_floors_hold_in_both_themes(theme_name):
    from ambitgraph import design_tokens as dt
    theme = getattr(dt, theme_name)
    failures = []
    for fg, bg, floor in FLOOR_PAIRS:
        ratio = contrast(theme[fg], theme[bg])
        if ratio < floor:
            failures.append(f"{fg} on {bg}: {ratio:.2f} < {floor}")
    assert not failures, f"{theme_name}: " + " · ".join(failures)


# a link inside an alarm's line or a facts line is drawn in the text accent,
# whose floors above hold on the card and on the alarm's ground in both
# themes — never the browser's default blue, which vanishes on the dark ones
@pytest.mark.parametrize("selector", [".cp-alarm__what a", ".facts a"])
def test_a_link_in_an_alarm_or_facts_line_takes_the_text_accent(selector):
    html = build_shell([], None, [], [])
    # every stylesheet the built page carries
    css = "".join(re.findall(r"<style[^>]*>(.*?)</style>", html, re.S))
    bodies = [body for selectors, body in _rules(css) if selector in selectors]
    assert any("color:var(--accent-text)" in body for body in bodies), (selector, bodies)


# ── the sweep is definitional ───────────────────────────────────────────
# every light-only literal the sweep retires; if one reappears in the CSS
# body (outside the generated token blocks), this goes red.
SWEPT = [
    "#fef3c7", "#f0d98a", "#92400e", "#fff8e6", "#fffbeb", "#fde68a",
    "#fdf8e7", "#d9c894",                                # amber family
    "#f0fdf4", "#bbf7d0", "#dcfce7",                     # green family
    "#fef2f2", "#fecaca", "#fee2e2",                     # red family
    "#e0e7ff", "#c7d2fe", "#3730a3",                     # indigo family
    "#f5f3ff", "#ddd6fe", "#5b21b6",                     # violet family
    "#f3f4f6", "#e5e7eb", "#fafbfe", "#f1f4f9", "#f6f7f9",  # greys
]


def test_no_swept_literal_survives_outside_the_token_blocks():
    css = _flat(_SHELL_CSS)
    body = re.sub(r":root\{.*?\}", "", css, count=1)
    body = re.sub(r'html\[data-theme="light"\]\{.*?\}', "", body, count=1)
    left = [h for h in SWEPT if h in body]
    assert not left, f"swept literals back in the CSS body: {left}"


# ── the constant frame is the dive's ────────────────────────────────────
def test_the_menu_wears_the_dive_frame():
    from ambitgraph import design_tokens as dt
    assert dt.FRAME["frame"] == "#0a0d12"        # the dive menu navy
    assert dt.FRAME["gold"] == "#e8b04b"         # the dive gold
    css = _SHELL_CSS
    # no second frame palette: these two values appear nowhere — one
    # frame, one job
    assert "#0b0f17" not in css and "#f5b301" not in css
    assert dt.FRAME["frame"] in css and dt.FRAME["gold"] in css
    # the switch chrome's constants match the FRAME dict the map
    # consumes — stated once in CSS, mirrored here so a drift goes red
    for key in ("switch-line", "switch-ink", "switch-ink-hover",
                "switch-on-bg", "switch-on-ink"):
        assert dt.FRAME[key] in css, f"FRAME[{key!r}] not in the CSS"
