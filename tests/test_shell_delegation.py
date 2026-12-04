"""The delegation surface.

The ONLY relationship edge Ambit carries is `parent` — an LLM's judgement
about shape, recorded by the roles stage "when the code makes it visible"
(stages.py). This surface renders it under three laws:

1. HONESTY OF KIND — every edge is JUDGED (a fourth method word beside
   MEASURED / MODELED / ASSUMED): an assistant's judgement, never a
   measured include / call site / use. The tag rides every claim, its
   explanation on hover and in the glossary, and the forbidden vocabulary
   (used by / unused / wired / unlinked) never renders — those words claim
   an inbound edge set this scan does not have.
2. THREE POPULATIONS THAT RE-SUM — edges naming a mapped unit + edges
   naming an unmapped target = units with an edge; + units with none =
   all units. Absence means "the code did not make a delegate visible",
   never "nothing uses this".
3. EXACT-MATCH JOIN — a parent resolves by exact anchor text or lands in
   "named but not mapped"; the page never guesses.
"""
import re

from test_shell import run_fixture, shell_html, u


def du(anchor, role="filler", parent="", **kw):
    unit = u(anchor, role=role, **kw)
    unit["parent"] = parent
    return unit


# owner1 <- f1,f2,f3,owner2 ; owner2 (VARIANT of owner1) <- f5 ;
# f4 -> ghost (dangling) ; plain has no edge.
# edges 6 = resolved 5 + dangling 1 ; units 8 = 6 with + 2 without.
OWN1 = "o/own.py::alpha"
OWN2 = "o/own2.py::beta"
GHOST = "ghost/x.py::gone"
DELEG_UNITS = [
    du(OWN1, role="structure_owner"),
    du(OWN2, role="structure_owner", parent=OWN1),
    du("a/f1.py::one", parent=OWN1),
    du("a/f2.py::two", parent=OWN1),
    du("a/f3.py::three", parent=OWN1),
    du("b/f5.py::five", parent=OWN2),
    du("c/f4.py::four", parent=GHOST),
    du("d/plain.py::solo"),
]


def deleg_run(name="run-x", units=None, **kw):
    r = run_fixture(name=name, **kw)
    r["draft"] = dict(r["draft"])
    r["draft"]["units"] = units if units is not None else DELEG_UNITS
    return r


def deleg_html(units=None, **kw):
    return shell_html(runs=[deleg_run(units=units, **kw)])


def block_of(html, run="run-x"):
    """The delegation block's own HTML (between its block key and the
    next block/section), so negative assertions scope to THIS surface."""
    key = f"audits.scans.delegation.{run}"
    assert key in html, "delegation block missing"
    tail = html.split(key, 1)[1]
    return tail.split('<section class="cp-panel', 1)[0]


# --- population honesty -----------------------------------------------------

def test_three_populations_render_and_resum():
    html = deleg_html()
    b = block_of(html)
    assert "recorded a delegate for <b>6</b> of <b>8</b> units" in b
    assert "<b>5</b> edges name another mapped unit" in b
    assert "<b>1</b> name" in b            # dangling population
    assert "<b>2</b> units carry no record" in b
    # the absence law, verbatim class: absence is never "nothing uses it"
    assert "code did not make a delegate visible" in b
    assert "never that nothing uses the unit" in b


def test_no_edges_grows_no_block():
    # the disclosure precedent: a run with nothing to say grows no block
    html = deleg_html(units=[u("a/x.py::one"), u("b/y.py::two")])
    assert "audits.scans.delegation." not in html


# --- the reverse index ------------------------------------------------------

def test_owners_rank_by_fanout_and_fold_names_dependents():
    b = block_of(deleg_html())
    # "delegate TO IT", never "here" — readers first read
    # "here" as the row's own outbound count; direction must be explicit
    assert "4 units delegate to it" in b
    assert "1 unit delegates to it" in b
    assert "delegate here" not in b
    assert b.index("o/own.py::alpha") < b.index("o/own2.py::beta")
    # owner1's fold names all four dependents, owner2 among them
    fold = b.split("4 units delegate to it", 1)[1]
    for dep in ("a/f1.py::one", "a/f2.py::two", "a/f3.py::three", OWN2):
        assert dep in fold, dep


def test_variant_owner_says_itself_specializes():
    b = block_of(deleg_html())
    assert "itself specializes" in b
    # the clause names the base it specializes, right where it is said
    assert OWN1 in b.split("itself specializes", 1)[1][:300]


def test_member_fold_caps_with_exact_remainder_and_full_uncaps():
    units = [du(OWN1, role="structure_owner")] + [
        du(f"m/f{i:02d}.py::fn{i:02d}", parent=OWN1) for i in range(10)]
    auto = block_of(deleg_html(units=units))
    assert "10 units delegate to it" in auto
    assert "… and 2 more" in auto
    full = block_of(shell_html_full(deleg_run(units=units)))
    assert "… and 2 more" not in full
    assert "m/f09.py::fn09" in full


def test_owner_cap_declares_exact_remainder_and_full_uncaps():
    units = []
    for i in range(45):
        units.append(du(f"own/o{i:02d}.py::own{i:02d}",
                        role="structure_owner"))
        units.append(du(f"fill/f{i:02d}.py::use{i:02d}",
                        parent=f"own/o{i:02d}.py::own{i:02d}"))
    auto = block_of(deleg_html(units=units))
    assert "the 40 most-leaned-on of 45 owners" in auto
    # rows only (the explainer legitimately QUOTES the row phrase once)
    row = r'class="count">\d+ units? delegates? to it'
    assert len(re.findall(row, auto)) == 40
    full = block_of(shell_html_full(deleg_run(units=units)))
    assert len(re.findall(row, full)) == 45


# --- the dangling population ------------------------------------------------

def test_dangling_target_grouped_never_an_owner_row():
    b = block_of(deleg_html())
    assert "Named as a delegate, but not a unit this scan mapped" in b
    dang = b.split("Named as a delegate", 1)[1]
    assert GHOST in dang
    assert "named by 1 unit" in dang
    # never in the reverse index above, never claimed as an owner
    assert GHOST not in b.split("Named as a delegate", 1)[0]
    # the exact-join honesty clause renders
    assert "exact anchor text" in dang


# --- absence is silent ------------------------------------------------------

def test_unit_without_parent_prints_nothing():
    b = block_of(deleg_html())
    assert "d/plain.py::solo" not in b


# --- the JUDGED word, its tag and hover explanation -------------------------

def test_judged_tag_rides_claims_with_hover_explanation():
    b = block_of(deleg_html())
    assert 'class="method judged"' in b
    # the hover explanation:
    # every tag carries its meaning in its own title
    tag = b.split('class="method judged"', 1)[1][:400]
    assert 'title="' in tag
    assert "judgement" in tag or "judgment" in tag
    # keyboard/touch path too — hover alone is not enough:
    assert "data-goto-glossary" in b


def test_judged_defined_in_scans_glossary():
    html = deleg_html()
    gloss = html.split("audits-scans.glossary", 1)[1][:4000]
    assert "JUDGED" in gloss
    assert "not a measurement" in gloss


def test_forbidden_vocabulary_never_renders():
    # the WHOLE Audits-Scans screen, glossary included — a version of
    # this law scoped only to the block body leaks through the
    # glossary ("not “unused”" still renders the token), so this
    # test reads the whole screen
    html = deleg_html()
    screen = html.split('data-screen="audits-scans"', 1)[1] \
                 .split("data-screen=", 1)[0].lower()
    for word in ("unused", "unlinked", "wired", "used by", "depends on"):
        assert word not in screen, word


def test_edges_never_sum_into_one_dependency_number():
    # 6 never renders as a lone "dependencies" figure; the word itself is
    # banned — it is Ombra-Velde's measured vocabulary, not this scan's
    assert "dependenc" not in block_of(deleg_html()).lower()


def test_counts_of_one_conjugate():
    # "1 edges name", "1 units carry" — a count
    # of one must not wear a plural sentence, in the facts line and in
    # the superseded note alike
    units = [du(OWN1, role="structure_owner"),
             du("a/f1.py::one", parent=OWN1)]
    b = block_of(deleg_html(units=units))
    assert "<b>1</b> edge names another mapped unit" in b
    assert "<b>1</b> unit carries no record" in b
    assert "1 edges" not in b and "1 units" not in b
    old = deleg_run(name="run-old", units=units)
    new = deleg_run(name="run-new", units=units,
                    baseline_name="run-old")
    s = block_of(shell_html(runs=[old, new]), run="run-old")
    assert "1 of 2 units names a delegate" in s
    assert "(1 names a mapped unit)" in s


# --- hostile data -----------------------------------------------------------

def test_hostile_parent_string_renders_inert():
    evil = '<img src=x onerror=alert(1)>'
    units = [du("a/f.py::one", parent=evil)]
    html = deleg_html(units=units)
    assert "&lt;img src=x onerror=alert(1)&gt;" in html
    assert evil not in html


# --- the idiot explainer, derived from the graph ----------------------------

def test_explainer_folds_closed_and_uses_the_runs_own_example():
    b = block_of(deleg_html())
    assert '<details class="explainer">' in b       # closed: no ` open`
    exp = b.split('<details class="explainer">', 1)[1] \
           .split("</details>", 1)[0]
    # the worked example is THIS run's top owner and a real dependent —
    # derived from the graph, never canned copy
    assert OWN1 in exp
    assert "a/f1.py::one" in exp
    assert "4" in exp                                # its real fan-out


# --- the Ratify card line ---------------------------------------------------

def test_ratify_card_says_delegates_to_when_parent_present():
    units = DELEG_UNITS + [
        du("q/q1.py::flag", role="unclear", parent=OWN1),
        du("q/q2.py::flag2", role="unclear", parent=GHOST),
        du("q/q3.py::flag3", role="unclear"),
    ]
    html = deleg_html(units=units)
    card1 = html.split('data-anchor="q/q1.py::flag"', 1)[1] \
                .split("</article>", 1)[0]
    assert 'class="deleg"' in card1
    assert "delegates to" in card1
    # the pill on a Ratify card is keyboard-reachable and jumps to the
    # run's own explainer definition — never hover-only
    assert 'class="method judged term"' in card1
    pill = card1.split('class="method judged term"', 1)[1][:300]
    assert 'data-def="#def-judged--' in pill
    assert 'tabindex="0"' in pill
    assert 'id="def-judged--' in html          # the jump target exists
    card2 = html.split('data-anchor="q/q2.py::flag2"', 1)[1] \
                .split("</article>", 1)[0]
    assert "not mapped as a unit in this scan" in card2
    card3 = html.split('data-anchor="q/q3.py::flag3"', 1)[1] \
                .split("</article>", 1)[0]
    assert 'class="deleg"' not in card3               # absent = silent


# --- superseded runs --------------------------------------------------------

def test_superseded_run_draws_counts_not_rows():
    old = deleg_run(name="run-old")
    new = deleg_run(name="run-new", baseline_name="run-old")
    html = shell_html(runs=[old, new])
    b = block_of(html, run="run-old")
    assert "run-new" in b
    assert "delegate to it" not in b                  # no rows drawn
    assert "6" in b                                   # the counts survive
    full = shell_html_full(old, new)
    assert "delegate to it" in block_of(full, run="run-old")


# --- helpers ----------------------------------------------------------------

def shell_html_full(*runs):
    from ambitgraph.shell import build_shell
    return build_shell(list(runs), None, [], [], depth="full")
