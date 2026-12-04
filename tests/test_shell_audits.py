"""The AUDITS tab: the rail reads Overview | Audits | Finances | Library
(the designed-era group stays); Map and Ratify are not on the rail but are
destinations INSIDE Audits, reached through navigation entries in the
Header's descent row. Old hash routes (#/map, #/ratify, #/audits) redirect —
never 404. The Ratify Header explains itself in plain words: the machine's
recommendations, derived from the audit — nothing happens until a human
rules and the export is ingested.
"""
from test_shell import run_fixture, shell_html
from test_shell_objects import _find_all, parse_tree

from ambitgraph.shell import _SHELL_JS, GLYPHS, build_shell


def _rail_tabs(html):
    tree = parse_tree(html)
    rail = [n for n in _find_all(tree, "nav")
            if "cp-tb-rail" in n.attrs.get("class", "")]
    assert rail, "top-bar rail missing"
    return [a.attrs.get("data-nav") for a in _find_all(rail[0], "a")]


def _screen(html, name):
    tree = parse_tree(html)
    hits = [s for s in _find_all(tree, "section", attr="data-screen")
            if s.attrs["data-screen"] == name]
    assert hits, f"no screen {name!r}"
    return hits[0]


def _texts(node, out=None):
    if out is None:
        out = []
    for c in node.children:
        if isinstance(c, tuple):
            out.append(c[1])
        else:
            _texts(c, out)
    return out


# --- the rail -------------------------------------------------------

def test_rail_is_overview_audits_finances_library_then_later_group():
    tabs = _rail_tabs(shell_html())
    assert tabs == ["overview", "audits", "finances", "library",
                    "permissions", "manager", "tasks"]


def test_map_and_ratify_left_the_rail():
    tabs = _rail_tabs(shell_html())
    assert "map" not in tabs and "ratify" not in tabs


def test_audits_tab_has_its_own_line_glyph():
    assert "ic-audit" in GLYPHS
    html = shell_html()
    assert html.count('id="ic-audit"') == 1        # in the sprite, once
    tab_start = html.index('data-nav="audits"')
    tab = html[tab_start:html.index("</a>", tab_start)]
    assert 'href="#ic-audit"' in tab


# --- destinations inside Audits --------------------------------------

def test_audits_destinations_replace_map_and_ratify_screens():
    html = shell_html()
    assert 'data-screen="audits-scans"' in html
    assert 'data-screen="audits-ratify"' in html
    assert 'data-screen="map"' not in html
    assert 'data-screen="ratify"' not in html


def test_both_destinations_carry_the_descent_tile_row():
    html = shell_html(runs=[run_fixture("run-x")])
    for name, active_href in (("audits-scans", "#/audits/scans"),
                              ("audits-ratify", "#/audits/ratify")):
        hero = _screen(html, name).children[0]
        navs = _find_all(hero, "nav")
        assert navs, f"{name}: no descent tile row in the hero"
        anchors = _find_all(navs[0], "a")
        assert [a.attrs.get("href") for a in anchors] == \
            ["#/audits/scans", "#/audits/ratify"], name
        for a in anchors:
            assert a.attrs.get("data-ui-kind") == "nav", name
        actives = [a for a in anchors
                   if "active" in a.attrs.get("class", "")]
        assert len(actives) == 1, name
        assert actives[0].attrs.get("href") == active_href, name
        assert actives[0].attrs.get("aria-current") == "page", name


def test_descent_tiles_carry_glyph_and_honest_counts():
    # Scans carries the map glyph and Ratify the scale. Counts are honest:
    # runs on Scans, open (unruled) queue items on Ratify — each fixture
    # run has exactly one.
    html = shell_html(runs=[run_fixture("run-x"), run_fixture("run-y")])
    hero = _screen(html, "audits-scans").children[0]
    scans, ratify = _find_all(_find_all(hero, "nav")[0], "a")
    assert _find_all(scans, "use")[0].attrs.get("href") == "#ic-map"
    assert _find_all(ratify, "use")[0].attrs.get("href") == "#ic-scale"
    scans_text = " ".join(_texts(scans))
    ratify_text = " ".join(_texts(ratify))
    assert "Scans" in scans_text and "2 runs" in scans_text
    assert "Ratify" in ratify_text and "2 open" in ratify_text


def test_ratify_tile_count_excludes_already_ruled_units():
    run = run_fixture("run-x")
    run["ratified"] = {"units": [{"anchor": "c/z.py::q1",
                                  "status": "ratified"}], "stats": {}}
    html = shell_html(runs=[run])
    hero = _screen(html, "audits-scans").children[0]
    _scans, ratify = _find_all(_find_all(hero, "nav")[0], "a")
    assert "0 open" in " ".join(_texts(ratify))


def test_scans_destination_has_inventory_then_per_run_audit_blocks():
    html = shell_html(runs=[run_fixture("run-x")])
    for key in ("audits.scans.runs", "audits.scans.findings.run-x",
                "audits.scans.families.run-x", "audits.ratify.queue.run-x"):
        assert f'data-panel="{key}"' in html, key
    # screens that are not on the rail leave no panel namespace behind
    assert 'data-panel="map.findings.run-x"' not in html
    assert 'data-panel="ratify.queue.run-x"' not in html
    # the inventory reuses the SAME run-card object the Overview renders
    assert html.count('data-run-card="run-x"') == 2


def test_audits_crumbs_carry_the_descent_path():
    html = shell_html()
    assert "AmbitGraph ▸ Audits ▸ Scans" in html
    assert "AmbitGraph ▸ Audits ▸ Ratify" in html


# --- legacy routes redirect, never 404 -------------------------------

def test_legacy_routes_redirect_in_place():
    js = _SHELL_JS
    assert "LEGACY_ROUTES" in js
    assert "'map': 'audits/scans'" in js
    assert "'ratify': 'audits/ratify'" in js
    assert "'audits': 'audits/scans'" in js
    # replace, not assign: a redirect must not add a history entry the
    # back button then bounces through forever
    assert "location.replace" in js


def test_rail_highlights_audits_for_both_destinations():
    js = _SHELL_JS
    assert "indexOf('audits-')" in js


# --- terms defined at first use, counts that name their scope ---------

def test_scans_hero_defines_modeled_on_first_use():
    # MODELED rides every finding card, so it is defined where a reader in
    # screen order first meets it, not only on Finances.
    html = shell_html()
    hero = _screen(html, "audits-scans").children[0]
    sub = " ".join(_texts(hero))
    assert "MODELED means computed from a formula, not measured" in sub


def test_findings_burnline_links_to_ratify():
    # the burn-down line links from a Scans finding to the Ratify
    # screen, so run names need not be matched across tabs by hand.
    html = shell_html(runs=[run_fixture("run-x")])
    start = html.index('data-panel="audits.scans.findings.run-x"')
    block = html[start:html.index("</section>", start)]
    assert 'href="#/audits/ratify"' in block
    assert "rule on the open ones" in block


def test_spread_of_one_pluralizes_area_correctly():
    # a single-area finding never reads "2 copies across 1 areas".
    html = shell_html(runs=[run_fixture("run-x")])
    assert "1 areas" not in html
    assert "across 1 area<" in html or "across 1 area " in html


def test_ratify_tile_count_names_its_scope_across_runs():
    # with several runs the count sums all runs and says so, so it never
    # reads as the visible queue's own count.
    html = shell_html(runs=[run_fixture("run-x"), run_fixture("run-y")])
    hero = _screen(html, "audits-scans").children[0]
    _scans, ratify = _find_all(_find_all(hero, "nav")[0], "a")
    assert "2 open · all runs" in " ".join(_texts(ratify))
    solo = shell_html(runs=[run_fixture("run-x")])
    hero1 = _screen(solo, "audits-scans").children[0]
    _s1, r1 = _find_all(_find_all(hero1, "nav")[0], "a")
    assert "all runs" not in " ".join(_texts(r1))    # one run needs no scope


def test_designed_later_screens_tell_distinct_plain_stories():
    # each placeholder hero tells its own story and says the era in plain
    # words, so near-identical copy and a bare "the backend era" never read
    # as unfinished copy-paste.
    html = shell_html()
    subs = []
    for name in ("permissions", "manager", "tasks"):
        hero = _screen(html, name).children[0]
        subs.append(" ".join(_texts(hero)))
    assert len(set(subs)) == 3                        # pairwise distinct
    assert "when this local tool grows a server and accounts" in html


def test_event_token_counts_say_they_are_metered():
    # a bare "(975K tokens)" would read as an unexplained maybe-cost.
    ev = [{"ts": "t", "type": "task_finished", "title": "x",
           "tokens": 975265}]
    html = shell_html(events=ev)
    assert "tokens · metered" in html


# --- metric names, folds and method labels --------------------------------

def test_units_and_findings_open_speak_distinct_languages():
    # Overview's count of queue units awaiting a decision and the burnline's
    # "open" (cluster findings) are different metrics, so each names its own
    # noun and neither looks broken when they differ.
    html = shell_html(runs=[run_fixture("run-x")])
    over = html[html.index('data-screen="overview"'):
                html.index('data-screen="audits-scans"')]
    assert "unit needs your ruling" in over           # the fixture holds one queued unit
    scans = html[html.index('data-screen="audits-scans"'):
                 html.index('data-screen="audits-ratify"')]
    assert "findings open" in scans


def test_no_safety_plan_ever_renders_flat():
    # On Ratify's queue and cluster cards as on the Scans findings, the
    # invariant, document-wide: every safety plan sits inside a fold.
    # exact markup string — a bare "safety-fold" count would also match the
    # CSS rules and pass vacuously
    html = shell_html(runs=[run_fixture("run-x")])
    n_plans = html.count('<ol class="safety">')
    assert n_plans > 0
    assert n_plans == html.count('<details class="safety-fold">')


def test_safety_plan_folds_per_finding():
    # the 4-step safety plan renders on every finding card, folded: open
    # and verbatim on each it would read like unrendered template text and
    # multiply the page height. The sequence still renders wherever a change
    # could be implied — per card.
    html = shell_html(runs=[run_fixture("run-x")])
    scans = html[html.index('data-screen="audits-scans"'):
                 html.index('data-screen="audits-ratify"')]
    assert '<details class="safety-fold">' in scans
    assert scans.count('<details class="safety-fold">') == \
        scans.count('class="finding"')
    assert "the 4-step safety plan" in scans


def test_run_cards_jump_into_their_audits_section():
    # a run card carries a data-goto attribute into its own audits section,
    # wired by a delegated listener (a native #anchor would fight the hash
    # router).
    html = shell_html(runs=[run_fixture("run-x")])
    over = html[html.index('data-screen="overview"'):
                html.index('data-screen="audits-scans"')]
    assert 'data-goto="audits.scans.findings.run-x"' in over
    assert "open in Audits" in over
    from ambitgraph.shell import _SHELL_JS
    assert "data-goto" in _SHELL_JS
    assert "scrollIntoView" in _SHELL_JS


def test_finances_output_column_carries_its_method_badge():
    # TOKENS, $ and OUTPUT (also a token count) each carry a method badge —
    # the page's own "method labels everywhere".
    html = shell_html()
    fin = html[html.index('data-screen="finances"'):
               html.index('data-screen="library"')]
    assert "output " in fin and fin.count("MEASURED") >= 2


def test_tasks_placeholder_never_oversells_its_empty_state():
    # the placeholder never says "Accept All already pins tasks here" beside
    # zero rows, which reads as a broken feature; it says the tasks arrive
    # once the export is ingested — live mechanics, said honestly.
    html = shell_html()
    sub = " ".join(_texts(_screen(html, "tasks").children[0]))
    assert "already pins tasks here" not in sub
    assert "once its export is ingested" in sub


# --- queue heading, token totals, unit arithmetic ---------------------------

def test_queue_section_has_its_own_heading():
    # the flagged low-confidence cards carry a heading of their own, so
    # they never sit under the "Bulk accepts" h2 and the two sub-sections
    # are never conflated.
    html = shell_html(runs=[run_fixture("run-x")])
    ratify = html[html.index('data-screen="audits-ratify"'):
                  html.index('data-screen="finances"')]
    assert "Flagged low-confidence units — one by one" in ratify
    assert ratify.index("Bulk accepts") \
        < ratify.index("Flagged low-confidence units")


def test_finances_token_column_says_total_and_shows_the_split_formula():
    # the column is TOTAL tokens; the header says so, and the method line
    # shows the exact split formula, so the arithmetic reproduces for a
    # careful reader.
    html = shell_html()
    fin = html[html.index('data-screen="finances"'):
               html.index('data-screen="library"')]
    assert "total tokens" in fin
    assert "(total − output) × input rate + output × output rate" in fin


def test_delta_story_splits_new_from_changed_so_it_sums():
    # the story gives the exact split of new and changed-in-place units,
    # so units_after = units_before + new − removed holds and a reader's
    # arithmetic reproduces.
    from ambitgraph.shell import what_changed
    base = run_fixture("base")
    delta_run = run_fixture("delta", delta={
        "unchanged": ["a/x.py::one"],
        "delta": ["a/x.py::two", "new1.py::f", "new2.py::g"],
        "removed": ["gone.py::x"]},
        baseline_name="base")
    got = what_changed(delta_run, {"base": base})
    # a/x.py::two exists in base → changed in place; the other two are new
    assert "2 new" in got
    assert "1 changed in place" in got
    assert "1 removed" in got


def test_per_run_blocks_carry_their_repo_identity():
    # each per-run block title carries the repo's short name, so evidence
    # from different repos is not read as one mixed project.
    run = run_fixture("run-h")
    run["draft"]["repo"] = "repos/ha-core"
    html = shell_html(runs=[run])
    assert "Findings — run-h · ha-core" in html
    assert "Queue — run-h · ha-core" in html

def test_temp_path_runs_say_they_are_temporary_copies():
    # a run scanned from a copy under a Temp folder says so on its card, so
    # it never reads as a leaked debug artifact beside real runs.
    run = run_fixture("run-t")
    run["draft"]["repo"] = "scans/Temp/ha-core-delta"
    html = shell_html(runs=[run])
    assert "scanned from a temporary copy" in html
    clean = shell_html(runs=[run_fixture("run-x")])
    assert "scanned from a temporary copy" not in clean


def test_ratify_chips_name_the_role_remainder():
    # owners + fillers need not sum to units, so the unclassified
    # remainder is its own honest chip.
    html = shell_html(runs=[run_fixture("run-x")])
    ratify = html[html.index('data-screen="audits-ratify"'):
                  html.index('data-screen="finances"')]
    # the fixture leaves exactly one unit outside both roles, so the chip
    # reads in the singular
    assert "<span>other role</span>" in ratify
    assert "other roles" not in ratify


# --- prose text wraps whole words ------------------------------------------

def test_prose_sub_lines_wrap_words_whole():
    # word-break:break-all would split PROSE mid-word ("burnin/g",
    # "in/gested"), so the prose carriers (.sub, .cp-hero__sub) use
    # overflow-wrap:anywhere — words stay whole, and a long repo
    # path still wraps instead of overflowing.
    from test_shell_objects import _css_rule

    from ambitgraph.shell import _SHELL_CSS
    for sel in (".sub {", ".cp-hero__sub {"):
        rule = _css_rule(_SHELL_CSS, sel)
        flat = rule.replace(" ", "")
        assert "word-break:break-all" not in flat, sel
        assert "overflow-wrap:anywhere" in flat, sel


# --- Ratify explains itself -----------------------------

def test_ratify_header_explains_recommendations_plainly():
    html = shell_html()
    hero = _screen(html, "audits-ratify").children[0]
    sub = " ".join(_texts(hero))
    assert "recommendations" in sub
    assert "derived from the audit" in sub
    assert "Nothing happens until you rule" in sub
    assert "ingest" in sub


# --- the Accept All affordance ---------------------------
# report.py's ambitAcceptAll composes and downloads the accept-all rulings
# artifact; the affordance below wires the page to that function — without
# it the mechanics are unreachable from the UI.

def test_ratify_carries_accept_all_affordance_per_run():
    html = shell_html(runs=[run_fixture("run-x"), run_fixture("run-y")])
    for name in ("run-x", "run-y"):
        assert f'data-accept-all="{name}"' in html, name
    # the label names what the affordance composes
    assert "Compose the accept-all rulings file" in html


def test_accept_all_wired_by_delegated_listener_never_inline_js():
    # a run name in a JS-string-inside-an-attribute is the known escape
    # trap (`&#39;` decodes before JS parses) — the affordance carries the
    # run in a data attribute and a delegated listener calls report.py's
    # ambitAcceptAll(slug).
    html = shell_html()
    assert "onclick" not in html.lower()
    assert "data-accept-all" in _SHELL_JS
    assert "ambitAcceptAll(" in _SHELL_JS


def test_accept_all_sits_above_the_embedded_queue():
    html = shell_html(runs=[run_fixture("run-x")])
    assert (html.index('data-accept-all="run-x"')
            < html.index('data-ratify="run-x"'))


def test_accept_all_speaks_fear_language():
    # composes a download, never implies execution; the human's explicit
    # picks are never overridden.
    html = shell_html()
    assert "your explicit picks stay yours" in html
    assert "nothing happens until you ingest it" in html
    assert "ambit ratify" in html
