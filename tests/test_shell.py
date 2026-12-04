"""The Cockpit SHELL:
ONE static page, persistent navigation + screen area. No loose report
pages — ratification renders as a screen inside the shell. Map is an
AUDIT (findings, severity = size × spread, burn-down).
Finances is BUDGET vs SPEND. Library shows the instruction assets in play.
All held to these rules: fear pillars, self-explaining, honest empty
states, escaped, zero network.
"""
import ast
import hashlib
import json
import pathlib
import re

from ambitgraph.shell import (GLYPHS, audit_findings, build_shell, severity_of,
                              what_changed)


def u(anchor, role="filler", conf="high", fam="tiles", **kw):
    return {"anchor": anchor, "file": anchor.split("::")[0],
            "hook": anchor.split("::")[-1], "granularity": "component",
            "role": role, "parent": "", "confidence": conf,
            "family_structural": fam,
            "hint": kw.pop("hint", "h"), "evidence": kw.pop("evidence", "e"),
            **kw}


UNITS = [
    u("a/x.py::one"), u("a/x.py::two"), u("b/y.py::three"),
    u("c/z.py::q1", role="unclear"),                       # queue item
]

DUP = {"clusters": [
    {"id": "dupA", "size": 3, "medoid": "a/x.py::one",
     "mean_similarity": 0.92, "mean_drift": 0.03,
     "members": [
         {"anchor": "a/x.py::one", "file": "a/x.py", "line": 3, "drift": 0.0},
         {"anchor": "b/y.py::three", "file": "b/y.py", "line": 9, "drift": 0.05},
         {"anchor": "c/z.py::q1", "file": "c/z.py", "line": 2, "drift": 0.04}]},
    {"id": "dupB", "size": 2, "medoid": "a/x.py::two",
     "mean_similarity": 0.99, "mean_drift": 0.0,
     "members": [
         {"anchor": "a/x.py::one", "file": "a/x.py", "line": 3, "drift": 0.0},
         {"anchor": "a/x.py::two", "file": "a/x.py", "line": 12, "drift": 0.0}]},
], "unanchored": [], "too_short": [],
    "stats": {"units_total": 4, "units_with_snippets": 4,
              "units_in_clusters": 3, "clusters": 2,
              "duplication_rate": 0.75, "capped_shingles": 0}}


def run_fixture(name="run-x", **kw):
    return {
        "name": name,
        "draft": {"repo": "C:/repos/acme", "engine": "ambitgraph 0.1.0",
                  "units": UNITS,
                  "families": [{"name": "tiles",
                                "members": [x["anchor"] for x in UNITS]}],
                  "stats": {"units": 4, "families": 1,
                            "roles": {"filler": 3, "unclear": 1},
                            "duplication_rate": 0.75,
                            "duplication_clusters": 2}},
        "duplication": DUP,
        "suggest": {"suggestions": {"c/z.py::q1": {
            "ruling": "keep", "rationale": "solid helper at c/z.py:2."}},
            "missing": [], "invalid": []},
        "ratified": None,
        "meter": {"stages": {"extract": {"output_tokens": 100_000,
                                         "total_tokens": 400_000}}},
        "models": {},
        "delta": None,
        "baseline_name": None,
        "merged_clusters": [],
        **kw,
    }


def shell_html(runs=None, budget=None, events=None, library=None):
    return build_shell(runs or [run_fixture()], budget, events or [],
                       library or [])


# --- the shell: one surface, persistent nav, screens ------------------------

def test_shell_has_nav_and_all_v0_screens():
    # the rail is Overview | Audits | Finances | Library; Map and Ratify are
    # destinations INSIDE Audits (screens audits-scans / audits-ratify).
    html = shell_html()
    for screen in ("overview", "audits", "finances", "library"):
        assert f'data-nav="{screen}"' in html, screen
    for screen in ("overview", "audits-scans", "audits-ratify",
                   "finances", "library"):
        assert f'data-screen="{screen}"' in html, screen
    # the top bar is the persistent navigation surface, not a left rail.
    assert 'class="cp-topbar"' in html
    assert 'class="cp-tb-rail"' in html
    # "cockpit" never appears; the brand is what the wordmark carries when no
    # portal names the page
    assert "AmbitGraph" in html
    assert "cockpit" not in html.lower()


def test_designed_later_screens_are_honest_placeholders():
    html = shell_html()
    for screen in ("permissions", "manager", "tasks"):
        assert f'data-nav="{screen}"' in html, screen
    assert "backend era" in html


def test_topbar_precedes_trust_which_precedes_main():
    # body order is sprite -> top bar -> trust banner -> main screens; the
    # trust banner sits below the top bar, sticky at top:0 of its own
    # layer.
    html = shell_html()
    # the banner says what the page does: it shows what was read when it was
    # built and loads nothing from elsewhere; served by the console, or with
    # portal links and a refresh, it is still reached over a network
    # address, so it never says "no network"
    banner = html.split('class="trust"', 1)[1].split("</div>", 1)[0]
    assert "shows scan artifacts read from this disk when it was built" in banner
    assert "loads nothing from elsewhere" in banner
    assert "no network" not in banner
    assert "changes nothing" in banner
    assert (html.index('class="cp-topbar"') < html.index('class="trust"')
            < html.index('class="screens"'))


def test_self_contained_and_escaped():
    hostile = run_fixture()
    hostile["draft"]["repo"] = "<script>alert(1)</script>"
    html = build_shell([hostile], None, [], [])
    assert "<script>alert" not in html
    assert "&lt;script&gt;alert" in html
    for banned in ("http://", "https://", "@import"):
        assert banned not in html, banned


# --- Overview: runs + what changed since last scan --------------------------

def test_overview_lists_runs():
    html = shell_html()
    assert 'data-run-card="run-x"' in html
    assert "C:/repos/acme" in html


def test_overview_queue_chip_reconciles_with_ratify():
    # the Overview chip must reconcile
    # with the Ratify tile's open count — so it counts the queue after
    # carried-over decisions: it shows the same OPEN count the Ratify
    # tile shows, and says what it is.
    run = run_fixture()
    run["ratified"] = {"units": [{"anchor": "c/z.py::q1",
                                  "status": "ratified"}], "stats": {}}
    html = build_shell([run], None, [], [])
    over = html[html.index('data-screen="overview"'):
                html.index('data-screen="audits-scans"')]
    # the label reads "units need your ruling" (a decision on a unit) — the burnline's
    # "findings open" is a different metric and must never read alike
    # (the label sits in a self-defining title span; the value+label
    # contract holds)
    # attr-order tolerant: the label is a glossary-jump term
    assert re.search(r"<b>0</b><span><span[^>]*title=\"[^\"]*\"[^>]*>"
                     r"units need your ruling</span></span>", over)
    assert "queue items" not in over


def test_what_changed_computes_the_delta_story():
    # rates derive HONESTLY from the duplication artifact (same-site
    # excluded), and "changed" says it includes in-place edits.
    base = run_fixture("base")
    delta_run = run_fixture("delta", delta={
        "unchanged": ["a"], "delta": ["b", "c"], "removed": ["d"]},
        baseline_name="base")
    # delta run lost cluster dupB -> 3 of 4 fingerprinted units remain
    # clustered (75%); the base's artifact says 4 of 4 (100%)
    delta_run["duplication"] = {**DUP, "clusters": [DUP["clusters"][0]]}
    got = what_changed(delta_run, {"base": base})
    # "b"/"c" are not in the base's units → both are NEW (the story
    # splits new from changed-in-place so it sums)
    assert "2 new, 0 changed in place" in got
    assert "1 removed" in got
    assert "100.0%" in got and "75.0%" in got    # dup rate move, both sides
    html = build_shell([base, delta_run], None, [], [])
    assert "2 new, 0 changed in place" in html


def test_events_plug_renders_and_empty_state():
    ev = [{"ts": "2026-08-12T10:00:00", "type": "task_finished",
           "title": "delta scan measured", "tokens": 975265,
           "source": "build-session"}]
    html = shell_html(events=ev)
    assert "delta scan measured" in html
    empty = shell_html(events=[])
    assert "no ide events yet" in empty.lower()


def test_events_panel_names_the_file_it_reads_and_no_writer_the_package_lacks():
    # the package carries no hook or plug that writes events.jsonl, so the
    # panel says only which file it shows; served by the console, the page
    # comes from a server, so it never says "no server"
    empty = shell_html(events=[])
    assert ("the latest events your own tools append to events.jsonl next to "
            "the runs, one JSON line each; this page shows them.</p>") in empty
    assert "no server" not in empty
    assert ("no IDE events yet — this panel shows the events in events.jsonl "
            "next to the runs.") in empty
    for phrase in ("the plug writes", "assistant hooks append"):
        assert phrase not in empty, phrase


# --- Map as an AUDIT --------------------------------------------------------

def test_severity_is_size_times_spread():
    # dupA: 3 copies across 3 directories -> 9; dupB: 2 copies, 1 dir -> 2
    assert severity_of(DUP["clusters"][0]) == 9
    assert severity_of(DUP["clusters"][1]) == 2


def test_audit_findings_sorted_by_severity_with_evidence():
    findings = audit_findings(run_fixture())
    assert [f["id"] for f in findings] == ["dupA", "dupB"]
    top = findings[0]
    assert top["severity"] == 9
    assert top["status"] == "open"
    assert "a/x.py:3" in top["evidence"]


def test_map_screen_renders_findings_as_audit():
    html = shell_html()
    assert 'class="finding"' in html
    # bare cluster id — one identity across Scans and Ratify
    assert 'data-finding="dupA"' in html and "<b>dupA</b>" in html
    assert "3 copies across 3 areas" in html
    # severity is a MODELED score: its formula rides with it
    assert "copies × areas" in html
    assert 'class="safety"' in html               # four-step plan inline
    # fear language: consolidation payoff, never alarm words
    assert "delete" not in html.lower()


def test_audit_burn_down_reflects_rulings_and_merges():
    # a finding that STILL CLUSTERS is by definition not landed — the bare
    # merge-dir glob is never a status source; the merged_map record
    # (built/landed/regressed) is the ONE vocabulary, on base runs and
    # deltas alike.
    run = run_fixture()
    run["ratified"] = {"units": [
        {"anchor": "a/x.py::one", "status": "ratified"},
        {"anchor": "a/x.py::two", "status": "ratified"},
        {"anchor": "b/y.py::three", "status": "ratified"},
        {"anchor": "c/z.py::q1", "status": "deferred"}],
        "stats": {"ratification": {"ratified": 3, "disputed": 0,
                                   "deferred": 1, "coverage": 0.75}}}
    run["merged_clusters"] = ["dupB"]      # execution record — never status
    run["merge_carry"] = [{"cluster_id": "dupB",
                           "member_anchors": ["a/x.py::one", "a/x.py::two"],
                           "status": "built", "current_cluster_id": "dupB",
                           "from": "run-x"}]
    findings = audit_findings(run)
    by_id = {f["id"]: f for f in findings}
    assert by_id["dupB"]["status"] == "merge-built"   # amber, never green
    assert by_id["dupA"]["status"] == "partially ruled"   # q1 deferred
    html = build_shell([run], None, [], [])
    # lead = the findings total (no "merged" headline)
    assert "<b>2 findings</b>" in html
    assert "1 built — awaiting deploy" in html    # the ONE wording


def test_bare_merge_dir_glob_never_paints_a_finding_merged():
    # the seam: the base run's green
    # "merged" pill (glob-derived) would overstate a still-clustering finding
    run = run_fixture()
    run["merged_clusters"] = ["dupB"]
    assert "merged" not in {f["status"] for f in audit_findings(run)}


def test_audit_burndown_names_carried_merge_states():
    # merge-built findings are kept out of "findings open" so a reader is
    # not sent to Ratify to rule on work that is already built and awaiting
    # landing
    run = run_fixture()
    run["ratified"] = {"units": [
        {"anchor": "a/x.py::one", "status": "ratified"},
        {"anchor": "a/x.py::two", "status": "ratified"},
        {"anchor": "b/y.py::three", "status": "ratified"},
        {"anchor": "c/z.py::q1", "status": "ratified"}]}
    run["merge_carry"] = [{"cluster_id": "dupZ",
                           "member_anchors": ["a/x.py::one", "a/x.py::two"],
                           "status": "built", "current_cluster_id": "dupB",
                           "from": "run-w"}]
    findings = audit_findings(run)
    by_id = {f["id"]: f for f in findings}
    assert by_id["dupB"]["status"] == "merge-built"
    html = build_shell([run], None, [], [])
    # one wording everywhere: the burn-down segment matches the pill's
    # "awaiting deploy"
    assert "1 built — awaiting deploy" in html
    assert "0 findings open" in html          # built is not open work


def test_run_card_reports_harvest_rejections():
    # harvest rejections are shown on the run card, not only in
    # extract.json — so a false positive on a scanned repo's own code
    # leaves a visible trace.
    run = run_fixture()
    run["harvest_rejected"] = [
        {"file": "pkg/x.py", "anchor": "ambit_probe_q",
         "reason": "probe-namespace"}]
    html = build_shell([run], None, [], [])
    assert "rejected at harvest" in html


def test_map_families_browser_present():
    html = shell_html()
    assert "tiles" in html
    assert 'class="fam"' in html


# --- Ratify: the v2 page as a SCREEN ----------------------------------------

def test_ratify_screen_embeds_v2_queue_per_run():
    html = shell_html()
    assert 'data-ratify="run-x"' in html
    assert "Ambit suggests" in html
    assert "solid helper at c/z.py:2." in html
    assert html.count('value="defer" checked') >= 1
    assert "rulings.json" in html                 # export still per run


def test_ratify_radio_groups_are_scoped_per_run():
    # two runs sharing anchors must not join radio groups across screens
    r1, r2 = run_fixture("run-1"), run_fixture("run-2")
    html = build_shell([r1, r2], None, [], [])
    assert 'name="run-1:queue:c/z.py::q1"' in html
    assert 'name="run-2:queue:c/z.py::q1"' in html


# --- Finances: BUDGET vs SPEND, method labels mandatory ---------------------

def test_finances_budget_vs_spend():
    budget = {"developer": "Keeper", "monthly_budget_usd": 500,
              "note": "starter default"}
    html = shell_html(budget=budget)
    assert "budget" in html.lower() and "spend" in html.lower()
    assert "$500" in html
    assert 'data-budget="500"' in html
    assert "Keeper" in html


def test_finances_method_labels_are_mandatory():
    # MEASURED (instrument named) / MODELED (formula visible) / ASSUMED — a
    # modeled dollar is never presented as paid cost
    budget = {"developer": "Keeper", "monthly_budget_usd": 500}
    html = shell_html(budget=budget)
    assert "MEASURED" in html and "engine meter" in html
    assert "MODELED" in html
    assert "list rates" in html and "2026-08" in html    # dated price sheet
    assert "ASSUMED" in html                             # the budget itself
    # the operator runs on a flat plan: say so, never claim a paid cost
    assert "marginal outlay on plan: ~$0" in html
    assert "On a flat-rate plan: <b>marginal outlay on plan: ~$0" in html
    assert "The operator runs" not in html
    assert "modeled API value" in html
    assert "invoice" not in html.lower() or "not an invoice" in html.lower()


def test_finances_no_budget_honest_state():
    html = shell_html(budget=None)
    assert "no budget set" in html.lower()
    assert "budget.json" in html                  # says exactly where to set it


# --- Library: the visible seed of the instruction fabric --------------------

def test_library_lists_assets_with_ownership():
    lib = [{"name": "AGENTS.md", "kind": "practices canon",
            "owner": "AmbitGraph maintainers", "may_edit": "maintainers",
            "detail": "the repo's own instruction fabric"},
           {"name": "sample vocab", "kind": "vocabulary config",
            "owner": "customer (the sample platform)", "may_edit": "customer",
            "detail": "declared family vocabulary"}]
    html = shell_html(library=lib)
    assert "AGENTS.md" in html
    assert "practices canon" in html
    assert "may edit" in html.lower()
    assert "customer (the sample platform)" in html


def test_library_empty_state_is_honest():
    html = shell_html(library=[])
    assert "no instruction assets" in html.lower()


# --- Top-bar menu -----------------------------------------------------------
# The page opens with a full-bleed dark top bar: the line-glyph sprite once
# per document, stacked icon-over-label tabs, and a divider before the
# backend-era group.

# Map and Ratify sit inside Audits, not the rail; their glyphs (ic-map /
# ic-scale) live inside the Audits screen's descent tiles
# (test_shell_audits.py pins that continuity).
_RAIL_TABS = [
    ("overview", "ic-grid", "Overview"), ("audits", "ic-audit", "Audits"),
    ("finances", "ic-wallet", "Finances"),
    ("library", "ic-book", "Library"),
    ("permissions", "ic-lock", "Permissions"),
    ("manager", "ic-people", "Manager"),
    ("tasks", "ic-clipboard", "Tasks"),
]

_EMOJI_RANGES = ((0x1F300, 0x1FAFF), (0x2600, 0x27BF),
                  (0x2B00, 0x2BFF), (0xFE0F, 0xFE0F))
_EMOJI_RE = re.compile(
    "[" + "".join(f"{chr(lo)}-{chr(hi)}" for lo, hi in _EMOJI_RANGES) + "]")


def test_topbar_right_after_body_before_trust_and_main():
    html = shell_html()
    body_idx = html.index("<body>")
    sprite_idx = html.index('<svg width="0" height="0"')
    topbar_idx = html.index('<header class="cp-topbar">')
    trust_idx = html.index('class="trust"')
    main_idx = html.index('<main class="screens">')
    assert body_idx < sprite_idx < topbar_idx < trust_idx < main_idx


def test_sprite_emitted_once_with_rail_symbols():
    html = shell_html()
    assert html.count('<svg width="0" height="0"') == 1
    assert html.count("<defs>") == 1
    for _name, tok, _label in _RAIL_TABS:
        assert html.count(f'id="{tok}"') == 1, tok


def test_rail_tabs_have_glyph_before_label():
    html = shell_html()
    for name, icon, label in _RAIL_TABS:
        anchor_start = html.index(f'data-nav="{name}"')
        tab_html = html[anchor_start:html.index("</a>", anchor_start)]
        assert 'class="uic"' in tab_html, name
        assert f'href="#{icon}"' in tab_html, name
        assert f'<span class="cp-tb-lbl">{label}</span>' in tab_html, name
        assert tab_html.index('class="uic"') < tab_html.index("cp-tb-lbl")


def test_no_emoji_anywhere_in_document():
    html = shell_html()
    assert not _EMOJI_RE.search(html)


# the colour words CSS defines (CSS Color Module Level 4), lower case; "transparent" and
# "currentcolor" are left out because neither writes a colour of its own
_CSS_NAMED_COLOURS = frozenset("""
aliceblue antiquewhite aqua aquamarine azure beige bisque black blanchedalmond blue blueviolet
brown burlywood cadetblue chartreuse chocolate coral cornflowerblue cornsilk crimson cyan
darkblue darkcyan darkgoldenrod darkgray darkgreen darkgrey darkkhaki darkmagenta darkolivegreen
darkorange darkorchid darkred darksalmon darkseagreen darkslateblue darkslategray darkslategrey
darkturquoise darkviolet deeppink deepskyblue dimgray dimgrey dodgerblue firebrick floralwhite
forestgreen fuchsia gainsboro ghostwhite gold goldenrod gray green greenyellow grey honeydew
hotpink indianred indigo ivory khaki lavender lavenderblush lawngreen lemonchiffon lightblue
lightcoral lightcyan lightgoldenrodyellow lightgray lightgreen lightgrey lightpink lightsalmon
lightseagreen lightskyblue lightslategray lightslategrey lightsteelblue lightyellow lime
limegreen linen magenta maroon mediumaquamarine mediumblue mediumorchid mediumpurple
mediumseagreen mediumslateblue mediumspringgreen mediumturquoise mediumvioletred midnightblue
mintcream mistyrose moccasin navajowhite navy oldlace olive olivedrab orange orangered orchid
palegoldenrod palegreen paleturquoise palevioletred papayawhip peachpuff peru pink plum
powderblue purple rebeccapurple red rosybrown royalblue saddlebrown salmon sandybrown seagreen
seashell sienna silver skyblue slateblue slategray slategrey snow springgreen steelblue tan teal
thistle tomato turquoise violet wheat white whitesmoke yellow yellowgreen
""".split())


def _hex_channels(written):
    """Return a hex colour's red, green and blue channels, or None for a length no hex colour has.

    @param written: a colour as a stylesheet writes it, such as "#e8b04b" or "#fff8" (str)
    @return: the three channels in decimal, or None (tuple or None)
    """
    digits = written[1:]
    if len(digits) in (3, 4):
        # a short hex colour doubles each digit: "#fa0" is "#ffaa00"
        digits = "".join(digit * 2 for digit in digits)
    if len(digits) not in (6, 8):
        return None
    # two hex digits per channel; the alpha pair of an eight-digit colour is left off
    return tuple(int(digits[start:start + 2], 16) for start in (0, 2, 4))


# every CSS function that writes a colour; a longer name is listed before a shorter one it
# begins with, so the longer one is matched whole
_COLOUR_FUNCTIONS = "color-mix|light-dark|rgba?|hsla?|hwb|oklab|oklch|lab|lch|color"


def _colours_written_in(css):
    """List every colour a stylesheet writes, with its red, green and blue channels where it has them.

    Logic: drops the comments, reads only declaration values (the text after each property's
    colon, inside each innermost rule body), and collects hex colours, calls to any colour
    function (_COLOUR_FUNCTIONS, in any letter case) and words that name a CSS colour. Only an
    rgb() or rgba() call with three whole-number channels, or a hex colour, gets channels; every
    other colour gets None, which no token's channels equal.
    @param css: a stylesheet (str)
    @return: (the colour as written, its channels or None) for each colour, in order (list)
    """
    colours = []
    # the stylesheet with its /* ... */ comments removed
    text = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    # each innermost {...} holds one rule's declarations
    for body in re.findall(r"\{([^{}]*)\}", text):
        for declaration in body.split(";"):
            # a declaration's value is everything after its property's colon
            value = declaration.partition(":")[2]
            # a hex colour, a colour function call with its arguments, or a bare word
            for written in re.findall(r"#[0-9a-fA-F]+\b|\b(?:%s)\([^)]*\)|\b[a-zA-Z]+\b"
                                      % _COLOUR_FUNCTIONS, value, flags=re.I):
                if written.startswith("#"):
                    colours.append((written, _hex_channels(written)))
                elif written.endswith(")"):
                    # an rgb() or rgba() call's three whole-number channels, by comma or space
                    channels = re.match(r"rgba?\(\s*(\d+)[\s,]+(\d+)[\s,]+(\d+)\b", written, re.I)
                    colours.append((written, tuple(int(part) for part in channels.groups())
                                    if channels else None))
                elif written.lower() in _CSS_NAMED_COLOURS:
                    colours.append((written, None))
    return colours


def test_the_colour_reader_sees_every_css_colour_form():
    # two rules writing each colour form and each colour function once (one function name in
    # capitals), among words that name no colour, under a comment that names one
    css = ("/* gold */ .x{color:#fa0;background:#ffaa0080;border:1px solid rgb(1, 2, 3);"
           "outline:2px solid rgba(4 5 6 / .5);fill:hsl(40 80% 60%);stroke:White;"
           "border-bottom:2px solid transparent;transition:color .15s ease}"
           ".y{color:hwb(40 10% 20%);background:lab(60 20 40);border-color:lch(60 40 70);"
           "outline-color:oklab(.7 .05 .1);fill:oklch(.7 .1 70);stroke:color(srgb 1 .7 0);"
           "caret-color:color-mix(in srgb, #fff 40%, #000);accent-color:light-dark(#fff, #000);"
           "column-rule-color:RGB(7, 8, 9)}")
    assert _colours_written_in(css) == [
        ("#fa0", (255, 170, 0)), ("#ffaa0080", (255, 170, 0)), ("rgb(1, 2, 3)", (1, 2, 3)),
        ("rgba(4 5 6 / .5)", (4, 5, 6)), ("hsl(40 80% 60%)", None), ("White", None),
        ("hwb(40 10% 20%)", None), ("lab(60 20 40)", None), ("lch(60 40 70)", None),
        ("oklab(.7 .05 .1)", None), ("oklch(.7 .1 70)", None), ("color(srgb 1 .7 0)", None),
        ("color-mix(in srgb, #fff 40%, #000)", None), ("light-dark(#fff, #000)", None),
        ("RGB(7, 8, 9)", (7, 8, 9))]


def test_the_top_bar_draws_every_colour_from_the_frame_tokens():
    # the bar's colours are read from the one token source and written in by the shell, so a
    # literal that duplicates a token, and keeps passing while the page lies, cannot appear
    from ambitgraph import design_tokens as dt
    from ambitgraph.shell import _SHELL_CSS, _TOPBAR_CSS
    html = shell_html()
    red, green, blue = _hex_channels(dt.FRAME["gold"])
    # the band's ground, the gold at an alpha, the hover gold, the tabs' reserved edge and the
    # active underline, each as the page writes it
    for token in ("background:" + dt.FRAME["frame"], "rgba(%d,%d,%d," % (red, green, blue),
                  "color:" + dt.FRAME["gold-hover"],
                  "border-bottom:2px solid transparent",
                  "border-bottom-color:" + dt.FRAME["gold"]):
        assert token in html, token
    # the bar's own stylesheet is part of the page's, and every colour it writes, in any CSS
    # colour form, is the colour of a FRAME token
    assert _TOPBAR_CSS in _SHELL_CSS
    # the red, green and blue of every FRAME token
    frame_colours = {_hex_channels(value) for value in dt.FRAME.values()}
    # each colour the bar's stylesheet writes whose channels are no FRAME token's
    stray = [written for written, channels in _colours_written_in(_TOPBAR_CSS)
             if channels not in frame_colours]
    assert not stray, f"top-bar colours not taken from design_tokens.FRAME: {stray}"
    divider_idx = html.index('<span class="cp-tb-divider"')
    lib_idx = html.index('data-nav="library"')
    perm_idx = html.index('data-nav="permissions"')
    assert lib_idx < divider_idx < perm_idx


def _template_strings(name):
    """Return the string literals ambitgraph/shell.py builds one of its top-level names from.
    Logic: parses shell.py's own source and collects every string constant in the value
    assigned to the name, in source order: a stylesheet's templates before %-formatting fills them.

    @param name: a name assigned once at the top level of ambitgraph/shell.py (str)
    @return: the string literals of that assignment, in source order (list)
    @raises AssertionError: when shell.py assigns no such name at its top level
    """
    from ambitgraph import shell
    tree = ast.parse(pathlib.Path(shell.__file__).read_text(encoding="utf-8"))
    for statement in tree.body:
        # a plain "name = value" statement, whatever the shape of its value
        if (isinstance(statement, ast.Assign)
                and [getattr(target, "id", None) for target in statement.targets] == [name]):
            # every str constant inside the value, ordered by where it starts in the file
            literals = sorted((node for node in ast.walk(statement.value)
                               if isinstance(node, ast.Constant) and isinstance(node.value, str)),
                              key=lambda node: (node.lineno, node.col_offset))
            return [node.value for node in literals]
    raise AssertionError(f"ambitgraph/shell.py assigns no top-level {name}")


def test_the_bar_and_switch_templates_type_no_colour_of_their_own():
    # the bar's and the switch's rules are templates the FRAME tokens fill in; a colour typed
    # into a template, even one equal to a token's value, no longer follows the token, and the
    # formatted stylesheet cannot tell it from a filled-in one
    typed = []
    for name in ("_TOPBAR_CSS", "THEME_SWITCH_CSS"):
        templates = _template_strings(name)
        assert templates, f"{name} is built from no string literal"
        for template in templates:
            # each %(key)s placeholder becomes a word that names no colour, so the reader skips it
            filled = re.sub(r"%\([^)]+\)s", "TOKEN", template)
            for written, _channels in _colours_written_in(filled):
                # a token's colour at an alpha is the one colour form a template may write
                if not re.fullmatch(r"rgba\(TOKEN,\s*\d*\.?\d+\)", written):
                    typed.append(f"{name}: {written}")
    assert not typed, f"colours typed into the top-bar templates: {typed}"


def test_no_bold_weights_outside_the_active_markers():
    # colour is never the only carrier: WEIGHT is a required carrier too,
    # on the chosen tile, read peripherally where colour vanishes. The
    # calm-typography intent survives everywhere else: no 600 anywhere, and
    # every 700 sits inside the .active marker rules, counted exactly.
    # the NEXT-embed stylesheet carries its own typography,
    # weights and all, and is exempt from the shell's no-bold law; the law
    # still binds every byte OUTSIDE it, counted exactly.
    from ambitgraph import omniscient_next as _next
    html = shell_html().replace(_next.css_text(), "")
    assert "font-weight:600" not in html
    n = html.count("font-weight:700")
    assert n == 2, f"bold leaked beyond the two active-marker rules ({n})"
    for i in range(len(html)):
        if html.startswith("font-weight:700", i):
            ctx = html[max(0, i - 400):i]
            assert ".active" in ctx, "a 700 outside an .active rule block"


def test_shell_nav_markup_absent():
    html = shell_html()
    assert 'class="shell-nav"' not in html


def test_progressbar_offset_rule_retained():
    html = shell_html()
    assert ".screens .progressbar" in html
    assert "top:46px" in html


def test_brand_and_meta_pill_in_topbar():
    html = shell_html()
    header = html[html.index('<header class="cp-topbar">'):
                  html.index("</header>")]
    assert "AmbitGraph" in header
    assert "cp-tb-pill" in header
    assert "run" in header and "local disk" in header


# --- sprite path data: guard against hand-copied SVG desync -----------------
# A `d="..."` path string glued together from adjacent Python string
# literals can silently merge two numbers mid-token (e.g. "...8 1" +
# "2-1.5..." -> "...8 12-1.5...") without any Python-level error — the
# desync only shows up as a browser SVG parse failure ("Expected number").
# This tokenizes every path `d` attribute in every emitted <symbol> and
# checks the SVG-spec invariant: each command's argument run is a positive
# multiple of its arity (repeated coordinate groups, e.g. two 6-tuples after
# one "c", are legal SVG and must not be flagged).

_PATH_ARITY = {"m": 2, "l": 2, "t": 2, "h": 1, "v": 1,
               "c": 6, "s": 4, "q": 4, "a": 7, "z": 0}

_PATH_TOKEN_RE = re.compile(
    r"[MmLlHhVvCcSsQqTtAaZz]"
    r"|-?\d*\.\d+(?:[eE][-+]?\d+)?"
    r"|-?\d+(?:[eE][-+]?\d+)?"
)

_SYMBOL_RE = re.compile(r'<symbol\b[^>]*\bid="([^"]+)"[^>]*>(.*?)</symbol>',
                        re.S)
_D_ATTR_RE = re.compile(r'''\bd=(["'])(.*?)\1''', re.S)


def _assert_path_arity_sane(d, where):
    tokens = _PATH_TOKEN_RE.findall(d)
    assert tokens, f"{where}: no tokens parsed from d={d!r}"
    groups = []  # [(command, [args]), ...]
    for tok in tokens:
        if tok.lower() in _PATH_ARITY:
            groups.append([tok, []])
        else:
            assert groups, (
                f"{where}: path data starts with a number, not a "
                f"command letter: d={d!r}")
            groups[-1][1].append(tok)
    for cmd, args in groups:
        arity = _PATH_ARITY[cmd.lower()]
        if arity == 0:
            assert not args, (
                f"{where}: {cmd!r} takes no args, got {args} in d={d!r}")
        else:
            assert args, f"{where}: {cmd!r} has no args in d={d!r}"
            assert len(args) % arity == 0, (
                f"{where}: {cmd!r} run has {len(args)} args, not a "
                f"multiple of arity {arity}, in d={d!r} (args={args})")


def test_every_sprite_symbol_path_d_has_sane_arity():
    html = shell_html()
    sprite_start = html.index('<svg width="0" height="0"')
    sprite_end = html.index("</svg>", sprite_start) + len("</svg>")
    sprite = html[sprite_start:sprite_end]
    symbols = _SYMBOL_RE.findall(sprite)
    assert symbols, "no <symbol> elements found in sprite"
    checked = 0
    for token, body in symbols:
        for _quote, d in _D_ATTR_RE.findall(body):
            _assert_path_arity_sane(d, where=token)
            checked += 1
    # rects/circles/ellipses have no d= and are correctly skipped above —
    # but most glyphs carry at least one <path>, so this must be > 0 or the
    # extraction itself is broken.
    assert checked > 0, "no d= path attributes were found to validate"


# --- sprite drawings: the key set, the one line convention, the frozen digest --
_GLYPH_KEYS = {
    "ic-grid", "ic-map", "ic-scale", "ic-wallet", "ic-book", "ic-lock",
    "ic-people", "ic-clipboard", "ic-signal", "ic-layers", "ic-chart",
    "ic-hammer", "ic-chat", "ic-eye", "ic-audit", "ic-shield", "ic-home",
    "ic-link", "ic-flag",
}

# the six attributes every <symbol> wrapper carries, exactly as _symbol writes them
_CONVENTION_ATTRS = ('viewBox="0 0 24 24"', 'fill="none"', 'stroke="currentColor"',
                     'stroke-width="1.7"', 'stroke-linecap="round"',
                     'stroke-linejoin="round"')

# a paint attribute written inside a glyph body, which would override the wrapper: a fill or
# stroke setting, a colour, an opacity (fill-opacity and stroke-opacity included), or an inline style
_BODY_PAINT_RE = re.compile(
    r"\b(fill|stroke|stroke-width|stroke-linecap|stroke-linejoin|style|color|opacity)=")

# sha256 of every glyph body, keys sorted, one "key<TAB>body" line each
_SPRITE_DIGEST = "261f64e1c8f53f7c57d4ba0559efcee8aa69f507363a24f4fa7474fc7d6e9ccc"


def test_the_sprite_holds_exactly_the_nineteen_top_bar_glyph_keys():
    assert set(GLYPHS) == _GLYPH_KEYS
    assert len(GLYPHS) == 19


def test_every_glyph_is_drawn_in_the_one_line_convention():
    html = shell_html()
    sprite_start = html.index('<svg width="0" height="0"')
    # the hidden sprite, from its opening <svg> to the first </svg> after it
    sprite = html[sprite_start:html.index("</svg>", sprite_start)]
    # each <symbol ...> opening tag, paired with its id, from the rendered sprite
    wrappers = re.findall(r'<symbol\b[^>]*\bid="([^"]+)"([^>]*)>', sprite)
    # the wrappers' ids are exactly the nineteen glyph keys
    assert {token for token, _attrs in wrappers} == _GLYPH_KEYS
    for token, attrs in wrappers:
        for attr in _CONVENTION_ATTRS:
            assert attr in attrs, (token, attr)
    # the keys whose drawing sets a paint of its own, in key order
    overriding = sorted(key for key, body in GLYPHS.items() if _BODY_PAINT_RE.search(body))
    assert overriding == [], f"glyph bodies that override the wrapper's paint: {overriding}"


def test_the_sprite_drawings_match_their_frozen_digest():
    # one "key<TAB>body" line per glyph, keys sorted, the form _SPRITE_DIGEST was taken over
    text = "\n".join(f"{key}\t{GLYPHS[key]}" for key in sorted(GLYPHS))
    # the sha256 of those lines as UTF-8, in hex
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert digest == _SPRITE_DIGEST, (
        "a glyph drawing changed; if the change is deliberate, set _SPRITE_DIGEST "
        f"to {digest} in the same commit as the drawing")


def test_audit_findings_mark_residue_clusters_residue():
    # a residue cluster is never an OPEN finding — audit_findings supplies
    # the status; the label polish is the renderer's
    from ambitgraph.shell import audit_findings
    run = {"duplication": {"clusters": [{
        "id": "dup109", "size": 2, "mean_similarity": 1.0,
        "residue_of": "/WEB-INF/merged/ambit-shared-dupR4.jspf",
        "members": [
            {"anchor": "a.jsp::w", "file": "a.jsp", "line": 1},
            {"anchor": "b.jsp::w", "file": "b.jsp", "line": 1}]}]}}
    [f] = audit_findings(run)
    assert f["status"] == "residue"
    assert f["residue_of"].endswith("ambit-shared-dupR4.jspf")
