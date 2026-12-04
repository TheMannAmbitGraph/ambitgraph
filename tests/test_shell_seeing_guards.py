"""The shell page's two mechanical guards on how it is seen, plus the
reduced-motion door. Prose does not enforce — these are the checks.

The motion guard: `animation-iteration-count: infinite` (or shorthand
`infinite`) appears NOWHERE outside a named exception list — empty
today, and every future entry must name the reader it serves. The
scanner proves its own teeth on a planted violation, because a ban
that has never fired is indistinguishable from a scanner that cannot.

The control-boundary guard: a DECORATIVE rule and a CONTROL BOUNDARY
are two facts with two floors. One token doing both jobs leaves an
input's edge too faint to find (the shell's decorative --line measures
~1.24:1 on an input edge), so the split token --line-control must
compute >=3:1 on the card ground, and every enumerated
control-boundary rule must use it.
"""
import re

from ambitgraph.shell import build_shell

from test_shell import run_fixture


def _html():
    return build_shell([run_fixture()], None, [], [], demo=True)


# --- the infinite ban, with teeth ------------------------------------------

INFINITE_EXCEPTIONS = ()   # every entry names the reader it serves


def _infinite_hits(css_or_html: str):
    hits = []
    for m in re.finditer(r"[^{}]*\binfinite\b[^;}]*", css_or_html):
        frag = m.group(0).strip()
        if not any(exc in frag for exc in INFINITE_EXCEPTIONS):
            hits.append(frag[:80])
    return hits


def test_no_infinite_animation_outside_named_exceptions():
    assert _infinite_hits(_html()) == []


def test_the_infinite_scanner_has_teeth():
    planted = ".spin { animation: whirl 2.4s linear infinite; }"
    assert _infinite_hits(planted), (
        "the scanner missed a planted infinite animation — the ban is "
        "a scanner that cannot fire")


# --- the reduced-motion door -----------------------------------------------

def test_reduced_motion_is_honoured():
    html = _html()
    assert "prefers-reduced-motion" in html, (
        "the page carries transitions but no reduced-motion door")


# --- the control-boundary token split --------------------------------------

def _hex_of(html: str, token: str) -> str:
    m = re.search(re.escape(token) + r"\s*:\s*(#[0-9a-fA-F]{6})", html)
    assert m, f"{token} is not defined"
    return m.group(1)


def _lum(hexv: str) -> float:
    c = [int(hexv[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
         for v in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _ratio(fg: str, bg: str) -> float:
    a, b = _lum(fg), _lum(bg)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def test_the_control_boundary_token_meets_the_3_to_1_floor():
    html = _html()
    r = _ratio(_hex_of(html, "--line-control"), _hex_of(html, "--card"))
    assert r >= 3.0, (
        f"--line-control on --card is {r:.2f}:1 — a reader cannot find "
        f"the input's edge")


CONTROL_BOUNDARY_RULES = (
    # every rule that draws the EDGE of something a person operates
    ".decidedby input",
    ".cp-chat__q, .cp-chat__preview",
    ".cp-prompt-copy",
)


def test_every_control_boundary_uses_the_control_token():
    html = _html()
    for sel in CONTROL_BOUNDARY_RULES:
        m = re.search(re.escape(sel) + r"\s*\{([^}]*)\}", html)
        assert m, f"rule {sel!r} not found"
        body = m.group(1)
        if "border" in body:
            assert "--line-control" in body, (
                f"{sel!r} draws a control edge with a decorative token")
