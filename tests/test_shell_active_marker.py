"""The rule for
the jump column: COLOUR IS NEVER THE ONLY CARRIER. The active jump entry
is read PERIPHERALLY (the reader's eyes are on the content column), and
the periphery is nearly colourless — so the chosen entry must be marked
by SHAPE and WEIGHT, not the green fill alone, and by a machine-readable
word for readers who never see colour at all.

The carriers pinned here: a thick left inset bar (a luminance mass that
survives blur — the squint test's exact currency), a bold label (weight
is shape), and aria-current set by the same JS that toggles .active.
"""
import re

import ambitgraph.shell as shell_mod


def _active_rule_block() -> str:
    # the body of the CSS rule that styles the chosen jump entry
    css = shell_mod._SHELL_CSS if hasattr(shell_mod, "_SHELL_CSS") else ""
    if not css:
        from ambitgraph.shell import build_shell
        from test_shell import run_fixture
        css = build_shell([run_fixture()], None, [], [])
    m = re.search(
        r"\.cp-jump\[data-urcode-jump\]\.active[^{]*\{([^}]*)\}", css)
    assert m, "the active jump entry's CSS rule is missing"
    return m.group(1)


def test_the_active_tile_carries_shape_not_colour_alone():
    block = _active_rule_block()
    assert "border-left" in block or "inset" in block, (
        "no shape carrier — the green fill is the only marker")
    assert "font-weight" in block, (
        "no weight carrier — the label reads like every other tile")


def test_the_router_speaks_aria_current():
    js = shell_mod._SHELL_JS
    assert "aria-current" in js, (
        "the router toggles .active with no machine-readable word")
    # setting AND clearing — a marker that only accumulates is a lie
    assert js.count("aria-current") >= 2 or "removeAttribute" in js
