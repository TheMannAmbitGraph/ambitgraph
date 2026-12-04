"""Wording, glossary and burn-down:
* the Accept-all control is a compose verb, so the action's story stays and
  it never reads as acting immediately;
* each dense screen carries a folded "What these words mean" section,
  closed by default; hover tooltips are a bonus, never the only path;
* a landed consolidation gets its success line in the burn-down instead of
  disappearing silently, and no "findings merged" headline is shown;
* the harvest-rejection note is a designed warn line.
"""
import re

from test_shell import run_fixture, shell_html


# --- the compose verb -----------------------------------------------------

def test_accept_all_is_a_compose_verb():
    html = shell_html()
    m = re.search(r'<button[^>]*data-accept-all="run-x"[^>]*>([^<]+)</button>',
                  html)
    assert m, "accept-all button missing"
    assert m.group(1) == "Compose the accept-all rulings file", m.group(1)
    assert "Accept all open —" not in html, \
        "the old immediate-action verb still renders"


# --- the folded glossary -------------------------------------------------

_LIB = [{"name": "AGENTS.md", "kind": "md", "owner": "founder",
         "may_edit": "founder", "mtype": "practices canon",
         "binds": "organizational", "control": "founder",
         "path": "AGENTS.md", "sha1": "x", "editable": True,
         "text": "hello"}]


def test_glossary_block_on_dense_screens_closed_by_default():
    html = shell_html(library=_LIB)
    for screen in ("overview", "audits-scans", "library"):
        m = re.search(
            r'<section class="cp-panel closed" '
            r'data-panel="%s\.glossary">(.*?)</section>' % screen, html)
        assert m, f"no closed glossary block on {screen}"
        hd = m.group(1)
        assert 'aria-expanded="false"' in hd and 'aria-label="expand"' in hd, \
            f"{screen} glossary collapse state lies"
        assert hd.count("<dt>") >= 4, f"{screen} glossary too thin"


def test_glossary_is_the_last_block_of_its_screen():
    html = shell_html(library=_LIB)
    for screen in ("overview", "audits-scans", "library"):
        section = re.search(
            r'<section data-screen="%s".*?</section>\n?<section data-screen'
            % screen, html, re.S)
        blocks = re.findall(r'data-panel="([^"]+)"',
                            section.group(0) if section else "")
        assert blocks and blocks[-1] == f"{screen}.glossary", \
            f"{screen}: glossary not last ({blocks[-1] if blocks else 'none'})"


def test_glossary_defines_the_panel_flagged_terms():
    html = shell_html(library=_LIB)
    over = html[html.index('data-panel="overview.glossary"'):]
    over = over[:over.index("</section>")]
    for term in ("Unit", "Structural family", "Duplicate cluster",
                 "MODELED", "Needs your ruling"):
        assert f"<dt>{term}</dt>" in over, term


# --- the landed success line ---------------------------------------------

def _landed_fixture():
    run = run_fixture("run-l")
    run["merge_carry"] = [
        {"current_cluster_id": "dupGone", "status": "landed"},
        {"current_cluster_id": "dupA", "status": "built"},
    ]
    return run


def test_landed_consolidations_get_their_success_line():
    html = shell_html(runs=[_landed_fixture()])
    burn = re.search(r'<div class="burnline">(.*?)</div>', html).group(1)
    assert '<span class="burn-landed">1 consolidation landed — no longer ' \
        'duplicated</span>' in burn, burn
    # the lead is the findings total; its parts still sum (landed is a
    # consolidation, not a finding — it has no row to count)
    assert "<b>2 findings</b>" in burn, burn
    assert "findings merged" not in burn, \
        "the dead unreachable 'merged' headline still renders"


def test_no_landed_no_success_line():
    html = shell_html()
    burn = re.search(r'<div class="burnline">(.*?)</div>', html).group(1)
    assert "landed" not in burn
    assert "findings merged" not in burn


# --- the harvest-rejection note becomes a designed warn line --------------

def test_harvest_rejections_render_as_a_designed_warn_line():
    run = run_fixture("run-h")
    run["harvest_rejected"] = [
        {"unit": "x", "reason": "probe namespace"},
        {"unit": "y", "reason": "repo escape"},
    ]
    html = shell_html(runs=[run])
    card = re.search(r'data-run-card="run-h".*?</div></div>', html, re.S)
    m = re.search(r'<div class="artnote artnote--warn">([^<]+)</div>', html)
    assert m, "harvest rejections still ride an inline footnote span"
    assert "2 units rejected at harvest" in m.group(1)
    assert "probe namespace, repo escape" in m.group(1)
    assert "rejected at harvest" not in (card.group(0).split(
        'class="chips"')[0].split("artnote")[0]), \
        "the old inline span still renders in the card header"


# --- definitions travel WITH the confusing term --------------------
# a folded glossary below the fold is findable only by exhaustive
# scrolling, so every tooltip'd chip uses the product's own idiom — the
# dotted term that jumps to its definition (Ratify's .term pattern) — to
# reach the screen's glossary.

def test_confusing_terms_jump_to_the_glossary():
    html = shell_html()
    jumps = re.findall(r'<span class="term"[^>]*data-goto-glossary[^>]*>',
                       html)
    assert jumps, "no glossary-jump terms"
    for j in jumps:
        assert 'tabindex="0"' in j and 'role="link"' in j, j
    # the two chip labels and the run-card MODELED tag all jump; the
    # fixture's run holds one family and one unit awaiting a ruling, so both
    # labels read in the singular
    assert re.search(r'<span class="term"[^>]*data-goto-glossary[^>]*>'
                     r'structural family</span>', html)
    assert re.search(r'<span class="term"[^>]*data-goto-glossary[^>]*>'
                     r'unit needs your ruling</span>', html)
    assert re.search(r'<span class="method modeled"[^>]*'
                     r'data-goto-glossary[^>]*>MODELED</span>', html)


def test_goto_glossary_handler_opens_the_folded_block():
    from ambitgraph.shell import _SHELL_JS
    assert "data-goto-glossary" in _SHELL_JS
    assert "classList.remove('closed')" in _SHELL_JS, \
        "jumping to a folded glossary must unfold it"


def test_built_segment_reconciles_with_the_trust_banner():
    # "built — awaiting deploy" beside "changes nothing" would read as a
    # contradiction, so the segment says who wrote it
    run = run_fixture("run-m")
    run["merge_carry"] = [{"current_cluster_id": "dupA", "status": "built"}]
    html = shell_html(runs=[run])
    m = re.search(r'<span class="burn-built" title="([^"]+)">', html)
    assert m, "built segment carries no reconciling title"
    assert "never by this page" in m.group(1)


def test_scans_glossary_defines_modeled_and_ratify_defines_leverage():
    html = shell_html()
    scans = html[html.index('data-panel="audits-scans.glossary"'):]
    scans = scans[:scans.index("</section>")]
    assert "<dt>MODELED</dt>" in scans
    # ratify's own explainer owns "leverage" (its default sort key)
    assert re.search(r"<dt[^>]*>Leverage</dt>", html), \
        "the ratify explainer never defines its default sort key"
