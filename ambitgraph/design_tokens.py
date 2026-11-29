"""The single design-token source for the Omniscient shell and the map
surfaces. The dashboard shell builds its CSS token blocks FROM this
module, the map surfaces consume the same values on their side, and each
consumer pins a drift test to it, so the two shells can never drift a
shade apart in silence.

The palette is a DARK root world, a LIGHT override a viewer chooses, and
a CONSTANT navy frame whose ink never follows the theme: because token
ink flips dark in light mode while the frame stays dark (a navy-on-navy
low-contrast trap), frame surfaces must use the FRAME constants rather
than the themed tokens.

This module is intentionally dependency-free: tokens and the tiny CSS
emitters only, with no imports from ambit_map or shell code, so the two
consumers stay decoupled from each other.

The design laws that ride the palette: one job per colour; the contrast
floors are enforced and hold in every theme (guarded by
tests/test_shell_theme.py); [hidden] keeps an explicit display guard
wherever an author display rule exists; the theme switch stays visually
muted so the centre of the featured view remains the dominant element.
"""

# ── the constant frame (the menu's navy — NEVER themed) ─────────────────
FRAME = {
    "frame": "#0a0d12",        # the menu bar / FAB ground
    "gold": "#e8b04b",         # brand + active tab + focus on the frame
    "gold-hover": "#f0c46c",
    "overlay": "#ffffff",      # laid over the frame at low alpha: its rules, pill and divider
    "switch-line": "#4b535c",  # the two-sided switch's own chrome
    "switch-ink": "#6b7484",
    "switch-ink-hover": "#c8cdd3",
    "switch-on-bg": "#232c3d",
    "switch-on-ink": "#e9edf4",
}

# ── the DARK world (the root default) ───────────────────────────────────
DARK = {
    "ink": "#e9edf4", "soft": "#c6cfdb", "dim": "#9aa6b7",
    "line": "#232c3d", "line-soft": "#1c2433", "line-control": "#66748c",
    "bg": "#0b0e14", "card": "#121722", "card2": "#171e2b",
    "well": "#0e1219", "code-bg": "#1a2130", "hover": "#1a2230",
    "accent": "#e8b04b", "accent-text": "#e6b45c", "accent-dark": "#f0c46c",
    "navy": "#2c3a52", "navy-ink": "#eef2f8", "navy-hover": "#374763",
    "info": "#7aa9ff",
    "ok": "#2f9e5f", "ok-text": "#67d695",
    "warn": "#d09440", "warn-text": "#e7b563", "bad": "#ef7d7d",
    "trust": "#131a28", "hl": "#3a2f14",
    "pick": "#4ade80", "pick-ink": "#052e16", "pick-line": "#22c55e",
    "tint-ok": "#122a1c", "tint-ok-line": "#1e4530", "ok-strong": "#143726",
    "ok-strong-text": "#79dfa9",
    "tint-warn": "#2a2113", "tint-warn-line": "#4a3a1a",
    "tint-warn-soft": "#241e10", "tint-warn-soft-line": "#4a3a1a",
    "warn-grad-a": "#2a2113",
    "tint-accent": "#2a2312", "tint-accent-line": "#4a3d1c",
    "tint-bad": "#2b1616", "tint-bad-line": "#4d2323",
    "tint-bad-strong": "#3a1c1c",
    "tint-indigo": "#1c2138", "tint-indigo-line": "#303c66",
    "indigo-text": "#a9b8fd",
    "tint-violet": "#251f38", "tint-violet-line": "#40356a",
    "violet-text": "#c7b8fd",
    "grey-tint": "#1f2735", "grey-text": "#c3ccda",
    "grey-tint2": "#27303f", "grey-text2": "#aab5c5",
    "grad-a": "#0b0e14", "grad-b": "#0b0e14", "grad-c": "#0b0e14",
    "panel-shadow": "0 1px 2px rgba(0,0,0,.35), 0 6px 18px rgba(0,0,0,.4)",
}

# ── the LIGHT override ──────────────────────────────────────────────────
# Rationale for the non-obvious values (kept with the tokens so the next
# reader has the constraints that shaped them):
#  * line-control: a decorative rule and a control's boundary are two
#    distinct facts with two contrast floors — --line stays decoration-only,
#    while --line-control is the edge of anything a person operates and
#    holds the WCAG 1.4.11 3:1 floor against --card in BOTH themes
#    (verified by test_shell_theme).
#  * pick / pick-ink: a vivid green ground carries near-black green ink,
#    never white on solid green — white on #16a34a is only 3.1:1 and fails
#    the 4.5:1 body-text floor.
#  * --dim, --accent-text and --accent-dark sit a step darker (light) /
#    brighter (dark) than the base palette so the muted-text floor holds
#    4.5:1 on the TINTED grounds, not only on --card.
LIGHT = {
    "ink": "#1e293b", "soft": "#475569", "dim": "#5f6e86",
    "line": "#e6eaf1", "line-soft": "#eef1f6", "line-control": "#8c8f93",
    "bg": "#f1f4fa", "card": "#ffffff", "card2": "#f8fafc",
    "well": "#f6f7f9", "code-bg": "#f1f4f9", "hover": "#fafbfe",
    "accent": "#c8a951", "accent-text": "#9c5f06", "accent-dark": "#826820",
    "navy": "#1e293b", "navy-ink": "#f4f6fb", "navy-hover": "#2c3a52",
    "info": "#2563eb",
    "ok": "#16a34a", "ok-text": "#15803d",
    "warn": "#b45309", "warn-text": "#92400e", "bad": "#b91c1c",
    "trust": "#eef2fb", "hl": "#fef3c7",
    "pick": "#4ade80", "pick-ink": "#052e16", "pick-line": "#15803d",
    "tint-ok": "#f0fdf4", "tint-ok-line": "#bbf7d0", "ok-strong": "#dcfce7",
    "ok-strong-text": "#15803d",
    "tint-warn": "#fef3c7", "tint-warn-line": "#f0d98a",
    "tint-warn-soft": "#fffbeb", "tint-warn-soft-line": "#fde68a",
    "warn-grad-a": "#fff8e6",
    "tint-accent": "#fdf8e7", "tint-accent-line": "#d9c894",
    "tint-bad": "#fef2f2", "tint-bad-line": "#fecaca",
    "tint-bad-strong": "#fee2e2",
    "tint-indigo": "#e0e7ff", "tint-indigo-line": "#c7d2fe",
    "indigo-text": "#3730a3",
    "tint-violet": "#f5f3ff", "tint-violet-line": "#ddd6fe",
    "violet-text": "#5b21b6",
    "grey-tint": "#f3f4f6", "grey-text": "#374151",
    "grey-tint2": "#e5e7eb", "grey-text2": "#4b5563",
    "grad-a": "#eef2fb", "grad-b": "#f6f8fc", "grad-c": "#f1f4fa",
    "panel-shadow": "0 1px 2px rgba(16,24,40,.04), "
                    "0 6px 18px rgba(16,24,40,.05)",
}

# ── the NEXT EMBED ──────────────────────────────────────────────────────
# The next-generation modules embedded in the UrCode screen keep their own
# self-contained palette. It is held here as the single source and emitted
# as a SCOPED block (.cp-next-shell), never :root — an embedded fragment
# must not restyle the host document. This set belongs to the embed alone
# and is removed with it (tests/test_shell_urcode_next.py pins that).
#
# --dim is the ink of the small secondary text (column heads, paths under a
# name, line numbers, notes). In each theme it is the palette's blue-grey at
# the lightness that holds the 4.5:1 text floor against every ground it sits
# on (--void, --panel, --panel2, --inset), with --panel2 the least favourable
# in the dark and --inset in the light, and it stays below --muted and --ink
# on each of them (tests/test_next_dim_ink_contrast.py).
NEXT_EMBED = {
    "void": "#0b0e14", "panel": "#121722", "panel2": "#171e2b",
    "inset": "#0e1219",
    "ink": "#e9edf4", "muted": "#a4afbf", "dim": "#7c889c",
    "line": "#232c3d", "line2": "#313c52",
    "accent": "#8ec33f", "gold": "#e8b04b",
    # one colour per kind of thing a function's drawing shows, so a reader
    # learns the key once and every chart keeps it
    "c-step": "#58a6ff", "c-decision": "#e3b341", "c-loop": "#bc8cff",
    "c-call": "#39c5cf", "c-exit": "#7ee787", "c-raise": "#ff7b72",
    "c-data": "#ff9e64",
    "sans": '"DM Sans","Helvetica Neue",Arial,sans-serif',
    "mono": '"JetBrains Mono",ui-monospace,Consolas,monospace',
}
NEXT_EMBED_LIGHT = {
    "void": "#eef0f3", "panel": "#ffffff", "panel2": "#e6e9ee",
    "inset": "#dfe3e9",
    "ink": "#161a20", "muted": "#454e5b", "dim": "#5c6470",
    "line": "#d2d7de", "line2": "#a7b0bc",
    "accent": "#4f7d13", "gold": "#a34e07",
    # the same seven kinds, darkened for a white background so each one
    # stays readable rather than glowing
    "c-step": "#0969da", "c-decision": "#9a6700", "c-loop": "#8250df",
    "c-call": "#1b7c83", "c-exit": "#1a7f37", "c-raise": "#cf222e",
    "c-data": "#bc4c00",
    "sans": '"DM Sans","Helvetica Neue",Arial,sans-serif',
    "mono": '"JetBrains Mono",ui-monospace,Consolas,monospace',
}


def css_next_embed() -> str:
    """The embed's scoped token blocks — the dark world on the scope
    itself, the light override riding the PAGE's own theme switch."""
    dark = " ".join(f"--{k}:{v};" for k, v in NEXT_EMBED.items())
    light = " ".join(f"--{k}:{v};" for k, v in NEXT_EMBED_LIGHT.items())
    return (".cp-next-shell { " + dark + " }\n"
            'html[data-theme="light"] .cp-next-shell { ' + light + " }")


# --ink stays FIRST: the urcode-native seam pin anchors on ':root { --ink:'
# (its byte-identity check is how an inlined fragment proves it did not
# restyle this document). The rest follow in one stable order.
ORDER = ["ink"] + sorted(k for k in DARK if k != "ink")


def _decls(theme: dict) -> str:
    return " ".join(f"--{name}:{theme[name]};" for name in ORDER)


def css_root(theme: dict) -> str:
    """One flat :root rule (column-0, no comments — the shell's own test
    tokenizers slice flat rules only)."""
    return ":root { " + _decls(theme) + " }"


def css_light_override() -> str:
    return 'html[data-theme="light"] { ' + _decls(LIGHT) + " }"
