"""The carried merge
states. A run's merge_carry gives a finding two honest
states beyond 'merged': built (change set exists, sites still
duplicated), regressed (landed once, duplicated again). The surface must
say them in plain words, count them honestly in the burn-down line
(never as 'findings open'), and keep the loud one loud.
"""
import re

from test_shell import run_fixture, shell_html

from ambitgraph.shell import _SHELL_CSS
from test_shell_a11y import _hex, _ratio


def carry_fixture():
    run = run_fixture("run-c")
    run["merge_carry"] = [
        {"current_cluster_id": "dupA", "status": "built"},
        {"current_cluster_id": "dupB", "status": "regressed"},
    ]
    return run


def test_carried_states_render_in_plain_words_with_definitions():
    html = shell_html(runs=[carry_fixture()])
    built = re.search(r'<span class="status merge-built" title="([^"]+)">'
                      r'([^<]+)</span>', html)
    assert built, "no merge-built pill"
    assert "deploy" in built.group(2), built.group(2)
    assert "change set" in built.group(1), built.group(1)
    reg = re.search(r'<span class="status merge-regressed" title="([^"]+)">'
                    r'([^<]+)</span>', html)
    assert reg, "no merge-regressed pill"
    assert "regressed" in reg.group(2), reg.group(2)
    assert "returned" in reg.group(1), reg.group(1)


def test_burnline_counts_carried_states_never_as_open():
    html = shell_html(runs=[carry_fixture()])
    burn = re.search(r'<div class="burnline">(.*?)</div>', html)
    assert burn, "no burnline"
    b = burn.group(1)
    # dupA built + dupB regressed and no other findings: nothing is open,
    # nothing is 'merged', and both states are counted by name
    assert "1 built — awaiting deploy" in b, b
    assert "1 merge regressed" in b, b
    assert "0 findings open" in b, b
    # the lead is the findings total; "merged" is never the headline
    assert "<b>2 findings</b>" in b, b


def test_regressed_is_loud_and_both_pills_meet_contrast():
    flat = _SHELL_CSS.replace(" ", "")
    assert ".finding.status.merge-built{" in flat.replace("\n", ""), \
        "merge-built pill has no designed style"
    assert ".finding.status.merge-regressed{" in flat.replace("\n", ""), \
        "merge-regressed pill has no designed style"
    # amber for built (the waiting state), red for regressed (the loud one)
    # read the pair from the token source PER THEME: a literal copied from a
    # token would stay green after the token changed, while the page showed
    # another colour
    from ambitgraph import design_tokens as dt
    for theme in (dt.LIGHT, dt.DARK):
        assert _ratio(_hex(theme["warn-text"]),
                      _hex(theme["tint-warn"])) >= 4.5
        assert _ratio(_hex(theme["bad"]),
                      _hex(theme["tint-bad"])) >= 4.5


def test_burnline_arithmetic_still_sums_without_carry():
    # a run with no merge_carry renders no carried states
    html = shell_html()
    burn = re.search(r'<div class="burnline">(.*?)</div>', html)
    assert burn and "built" not in burn.group(1), \
        "zero-count carry states must not render"
