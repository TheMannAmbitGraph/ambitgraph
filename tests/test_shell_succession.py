"""Finding succession on the surface: a finding that a refactor
RENUMBERED reads as one story, not as a brand-new finding.

Cluster identity carries by member anchor. When the very code a cluster
describes is refactored, every anchor changes: the baseline id
retires and the successor mints a fresh number. That is correct — a decision
made on the old anchors cannot cover new code — but without a link one
finding wears a new number after every such refactor, and each number
reads as a new finding.

The engine marks the successor `succeeds: "dup130"`, set ONLY on an
exact, unambiguous file-set match, and `merge_record()` copies it. The
surface gives it its words. Four rules:
  * the AUDITS row says, in the row, what this finding was called before
    the code moved — and that the number changing is not the finding being
    new (one finding, one story);
  * the RATIFY queue — where a human meets the unit and thinks "I already
    decided this" — states plainly that the old decision did NOT carry;
  * nothing anywhere implies that a decision, a merge record or a
    ratification carried across the succession (it did not);
  * when `succeeds` is absent the page prints NOTHING about it — no
    "succeeds: none" ghost, no empty chip; a run without the field
    renders exactly as it would with no succession code at all.

The fixtures below carry the two-scan shape: two twin files, and dup130
(ruled in the baseline run) succeeded by dup134 in the next.
"""
import re

from ambitgraph.report import _QUEUE_CAP
from ambitgraph.shell import audit_findings, build_shell

from test_shell import run_fixture

# two twin files of an invented web app, and the hook each scan anchors on
SUB = "webapp/pages/roster-sync.jsp"
WEB = "webapp/roster-sync.jsp"
OLD_HOOK = "loadTeamRosterByName / loadMemberRosterByName call"
NEW_HOOK = "SYNC_RATE_BUCKET/syncRateLimited/resolveRosterSlugReadOnly region"


def twins(cid, hook, succeeds=None, lines=(55, 54)):
    c = {"id": cid, "size": 2, "medoid": f"{SUB}::{hook}",
         "mean_similarity": 1.0, "mean_drift": 0.0,
         "members": [{"anchor": f"{f}::{hook}", "file": f, "line": ln,
                      "drift": 0.0}
                     for f, ln in zip((SUB, WEB), lines)]}
    if succeeds is not None:
        c["succeeds"] = succeeds
    return c


def unit(file, hook):
    """A unit that lands in the FLAGGED queue (no structural family), so it
    draws a qcard — the surface where "I already ruled this" happens."""
    return {"anchor": f"{file}::{hook}", "file": file, "hook": hook,
            "granularity": "component", "role": "unclear", "parent": "",
            "confidence": "low", "family_structural": "",
            "hint": "the roster-sync twins", "evidence": "e"}


def draft_for(hook):
    units = [unit(SUB, hook), unit(WEB, hook)]
    return {"repo": "C:/repos/webapp", "engine": "ambitgraph 0.1.0",
            "units": units, "families": [],
            "stats": {"units": 2, "families": 0,
                      "roles": {"unclear": 2}, "duplication_rate": 1.0,
                      "duplication_clusters": 1}}


def base_run(name="run-base", ruled=True):
    """The BASELINE scan: the finding is dup130 there, and its units carry
    a recorded decision unless `ruled` is False."""
    r = run_fixture(name, draft=draft_for(OLD_HOOK),
                    duplication={"clusters": [twins("dup130", OLD_HOOK,
                                                    lines=(134, 132))],
                                 "unanchored": [], "too_short": [],
                                 "stats": {}},
                    suggest=None)
    if ruled:
        r["ratified"] = {"units": [{"anchor": f"{f}::{OLD_HOOK}",
                                    "status": "ratified"}
                                   for f in (SUB, WEB)], "stats": {}}
    return r


def succ_run(name="run-next", baseline="run-base",
             succeeds="dup130", cid="dup134"):
    """The NEXT scan: same two files, brand-new anchors — the successor."""
    return run_fixture(name, draft=draft_for(NEW_HOOK),
                       duplication={"clusters": [twins(cid, NEW_HOOK,
                                                       succeeds=succeeds)],
                                    "unanchored": [], "too_short": [],
                                    "stats": {}},
                       suggest=None, baseline_name=baseline)


def pair():
    """The two-scan shape: dup130 with its decision in run-base,
    dup134 in run-next succeeding it."""
    return [base_run(), succ_run()]


def findings_block(html, slug="run-next"):
    return html.split(f'data-panel="audits.scans.findings.{slug}"')[1] \
               .split("</section>")[0]


def finding_row(html, cid="dup134", slug="run-next"):
    body = findings_block(html, slug)
    return body.split(f'data-finding="{cid}"')[1].split('data-finding=')[0]


def qcards(html, slug="run-next"):
    root = html.split(f'data-ratify="{slug}">')[1].split("</section>")[0]
    return root.split('<article class="qcard"')[1:]


# --- (a) the Audits row: one finding, one story ----------------------------

def test_the_finding_carries_the_id_it_succeeds():
    """The engine's `succeeds` field reaches the surface's finding record."""
    fs = audit_findings(succ_run())
    assert [f["id"] for f in fs] == ["dup134"]
    assert fs[0]["succeeds"] == "dup130"


def test_the_audits_row_names_the_number_this_finding_used_to_wear():
    row = finding_row(build_shell(pair(), None, [], []))
    assert "dup130" in row, row


def test_the_audits_row_says_the_number_changed_not_the_finding():
    """The whole point: a reader who knows dup130 must not read dup134 as a
    new defect. The row says renumbered, and says why the number moved.

    This assertion does not demand the literal
    "not a new finding". That flat claim is not always TRUE — `succeeds` is
    a FILE-SET match with zero anchor overlap, so the two clusters can
    describe different units of the same files (two functions in one scan,
    two type aliases in the next). The promise it protects — a reader must
    not read a renumbering as a fresh defect — is kept by the careful
    phrasing; what
    is dropped is only the certainty the surface never had. The row must
    still refuse the opposite overclaim too, so both directions are pinned
    here rather than one."""
    row = finding_row(build_shell(pair(), None, [], []))
    assert "renumbered" in row.lower()
    assert re.search(r"not a new finding|not new|not necessarily a new "
                     r"finding", row.lower()), row
    for overclaim in ("this is the same finding", "the same finding as"):
        assert overclaim not in row.lower(), overclaim


def test_the_audits_row_never_implies_the_ruling_carried():
    """HARD constraint: `succeeds` is provenance, never
    identity — no decision, no merge record, no ratification crosses it."""
    row = finding_row(build_shell(pair(), None, [], []))
    assert "carries" in row or "carry" in row
    for lie in ("ruling stands", "carried over", "already ruled",
                "still ratified"):
        assert lie not in row.lower(), lie


def test_the_row_chip_is_scannable_and_the_story_is_not_hover_only():
    """A title= tooltip is unreachable on touch and invisible in a
    screenshot. The chip is the scannable handle; the sentence is what
    actually tells the story, and it renders as text in the row."""
    row = finding_row(build_shell(pair(), None, [], []))
    assert 'class="succ"' in row
    story = re.search(r'<div class="ev succ-note">(.*?)</div>', row, re.S)
    assert story and "dup130" in story.group(1), row


# --- (b) the Ratify queue: the old decision did NOT carry --------------------

def test_the_queue_card_surfaces_the_succession():
    cards = [c for c in qcards(build_shell(pair(), None, [], []))
             if "dup130" in c]
    assert cards, "no queue card named the predecessor"


def test_the_queue_card_states_plainly_that_the_ruling_did_not_carry():
    """A unit whose cluster succeeds a RULED cluster is exactly where a
    human thinks "I already ruled this" — so the screen says it first."""
    card = [c for c in qcards(build_shell(pair(), None, [], []))
            if "dup130" in c][0]
    assert "did not carry" in card
    assert "cannot cover" in card or "does not cover" in card
    # and it names WHERE the old decision was made, so the human can check it
    assert "run-base" in card


def test_the_queue_card_claims_no_prior_ruling_when_there_was_none():
    """An unruled predecessor must not be described as ruled — the same
    honesty rule as the residue link that claims nothing when nothing
    matches. The provenance still renders; the decision sentence does not."""
    html = build_shell([base_run(ruled=False), succ_run()], None, [], [])
    card = [c for c in qcards(html) if "dup130" in c][0]
    assert "did not carry" not in card
    assert "was ruled" not in card
    assert "renumbered" in card.lower()


def test_the_queue_card_says_nothing_when_the_predecessor_is_off_the_page():
    """The baseline run may not be loaded in this cockpit at all. Then the
    decision state is UNKNOWN — and an unknown is never rendered as a fact."""
    card = [c for c in qcards(build_shell([succ_run()], None, [], []))
            if "dup130" in c][0]
    assert "did not carry" not in card
    assert "dup130" in card


def test_the_ratify_surfacing_never_implies_carry():
    html = build_shell(pair(), None, [], [])
    card = [c for c in qcards(html) if "dup130" in c][0]
    for lie in ("your ruling stands", "carried over", "already covered"):
        assert lie not in card.lower(), lie


# --- absent field: byte-nothing ---------------------------------------------

def test_a_run_without_succession_prints_nothing_about_it():
    """No "succeeds: none", no empty chip, no line held open for a field
    that is absent. Measured over the DOCUMENT (the shared stylesheet is a
    constant like every other component's, and renders nothing)."""
    html = build_shell([base_run(ruled=False)], None, [], [])
    doc = re.sub(r"<style>.*?</style>", "", html, flags=re.S)
    for ghost in ("succeeds", "succ-note", 'class="succ"', "renumbered",
                  "Renumbered", "before the code moved"):
        assert ghost not in doc, ghost


def test_the_absent_field_changes_not_one_byte_of_the_page():
    """A run without `succeeds` must render exactly as it would with no
    succession code at all. Same runs, field stripped, same page."""
    with_field = build_shell(pair(), None, [], [])
    stripped = build_shell(
        [base_run(), succ_run(succeeds=None)], None, [], [])
    # the ONLY difference is the succession surfacing; strip it and the two
    # pages must be identical byte for byte. THREE elements carry it —
    # the chip, the row/card note, and the superseded
    # run's named exception — and each is its own named element precisely
    # so this proof can name what it strips instead of normalising prose.
    scrubbed = re.sub(r'<span class="succ"[^>]*>.*?</span>', "", with_field)
    scrubbed = re.sub(r'<div class="(?:ev succ-note|succ-note)">.*?</div>',
                      "", scrubbed)
    scrubbed = re.sub(r'<span class="nocarry">.*?</span>', "", scrubbed)
    assert scrubbed == stripped


def test_a_partial_or_ambiguous_match_carries_no_field_and_no_words():
    """The engine leaves `succeeds` absent when the match is partial or
    two candidates compete — a guessed provenance is worse than none, and
    the surface must not invent one either."""
    fs = audit_findings(succ_run(succeeds=None))
    assert "succeeds" not in fs[0]


# --- the hostile-string law ------------------------------------------------

def test_a_hostile_succeeds_value_is_data_not_markup():
    """`succeeds` is scan-derived: it came out of a repository the product
    does not control. Every such string is escaped before it reaches the page."""
    hostile = '<img src=x onerror="alert(1)">'
    html = build_shell([base_run(), succ_run(succeeds=hostile)],
                       None, [], [])
    assert "<img src=x" not in html
    assert "&lt;img src=x" in html
    assert "onerror=&quot;alert(1)&quot;" in html or \
           "onerror=\"alert(1)\"" not in html


# --- the page-weight budget still holds -------------------------------

def heavy_run(name, baseline=None, succession=True, n=None):
    """A run whose every finding AND every drawn queue card carries the
    succession story — the worst shape succession can produce. `n` limits
    the cluster count (n=1 is the common shape: one renumbered finding in a
    run of thousands of units)."""
    from test_shell_weight import big_run
    run = big_run(name, baseline=baseline)
    units = run["draft"]["units"]
    q = [u["anchor"] for u in units if u["role"] == "unclear"]
    if n:
        q = q[:2 * n]
    clusters = []
    for i in range(0, len(q) - 1, 2):
        c = {"id": f"dup{300 + i:03d}", "size": 2, "medoid": q[i],
             "mean_similarity": 0.95, "mean_drift": 0.05,
             "members": [{"anchor": a, "file": a.split("::")[0], "line": 3,
                          "drift": 0.0} for a in (q[i], q[i + 1])]}
        if succession:
            c["succeeds"] = f"dup{200 + i:03d}"
        clusters.append(c)
    run["duplication"] = {"clusters": clusters, "unanchored": [],
                          "too_short": [], "stats": {}}
    return run


SIX = [("r1", None), ("r2", "r1"), ("r3", "r2"), ("r4", None),
       ("r5", "r4"), ("r6", None)]


def six_runs(succession=True, n=None):
    return [heavy_run(name, b, succession, n) for name, b in SIX]


def test_the_declared_six_run_budget_still_holds_with_succession():
    """The ceiling is a DECLARED budget, and every succession surfacing is
    measured against it. This is the page-weight suite's six-run shape with
    the common succession shape on top: one renumbered finding per run."""
    from test_shell_weight import BUDGET
    html = build_shell(six_runs(n=1), None, [], [])
    assert len(html) < BUDGET, f"{len(html)} chars — over the declared budget"


def test_succession_costs_a_declared_sliver_of_the_page():
    """Every succession surfacing is MEASURED against the declared budget,
    never assumed cheap. This is the pathological shape — six runs in which
    EVERY drawn finding row and EVERY drawn queue card carries the story
    (420 surfaced rows): 1,161,615 chars without, 1,247,235 with — +85,620,
    7.37%, ~204 chars per surfaced row. The allowance is 8%: it is there so
    a wording that DOUBLES trips it (7.37% × 2 = 14.7%, tripped), and the
    headroom is 0.63pp, so a wording change must re-measure rather than
    assume. The common shape is one renumbered finding in a run of
    thousands, guarded by the budget test above."""
    with_s = len(build_shell(six_runs(True), None, [], []))
    without = len(build_shell(six_runs(False), None, [], []))
    assert (with_s - without) < without * 0.08, (without, with_s)


def test_the_queue_cap_still_rules_the_succession_lines():
    """A succession note must never smuggle rows past the queue cap."""
    html = build_shell([heavy_run("r1")], None, [], [])
    assert len(qcards(html, "r1")) == _QUEUE_CAP


# ── the superseded note, the queue sort, and the chip ──────────────────
#  1. The superseded-run note must not say, flat, that the successor
#     "carried your rulings forward" — on the very screen where the
#     successor's own card says the decision did NOT carry. That wording is
#     what the binding constraint forbids, and it would be computed from
#     nothing.
#  2. A renumbered cluster mints a FRESH — therefore HIGH — id, so on
#     leverage order ("biggest cluster, then id") it would sort LAST among
#     equal sizes and fall off the far side of the 40-card queue cap; on a
#     run big enough to need the note, the note would vanish. It leads its
#     tier instead.
#  3. Read alone, the chip "was dup130" looks like a rename or typo fix, so
#     the chip and the row say the thing that matters — that dup130 was
#     ALREADY DECIDED and that decision is not on this code.


def superseded_note(html):
    m = re.search(r'<div class="artnote">This scan is .*?</div>', html, re.S)
    assert m, "no superseded note on the page"
    return m.group(0)


def test_the_superseded_note_never_claims_an_unqualified_carry():
    """Rulings carry by ANCHOR, so a scan carries them forward for every
    unit whose code did not move — and for no other. The note says exactly
    that much, on every superseded run, with or without an exception."""
    for runs in (pair(), [base_run(), succ_run(succeeds=None)]):
        note = superseded_note(build_shell(runs, None, [], []))
        assert "carried your rulings forward." not in note, note
        assert "whose code did not move" in note, note


def test_the_superseded_note_names_the_rulings_that_did_not_carry():
    """The exception is nameable — succession_of() already knows which
    clusters this run RULED that the successor renumbered — so it is
    named, counted, and pointed at the screen where it asks again."""
    note = superseded_note(build_shell(pair(), None, [], []))
    assert "did not carry" in note.lower(), note
    assert "dup130" in note and "dup134" in note, note


def test_the_superseded_note_invents_no_exception_when_there_is_none():
    """Nothing renumbered → nothing named. An unknown, and an absence, are
    never rendered as facts."""
    note = superseded_note(
        build_shell([base_run(), succ_run(succeeds=None)], None, [], []))
    assert "did not carry" not in note.lower(), note
    assert "dup130" not in note, note


def test_the_superseded_note_says_nothing_of_an_unruled_predecessor():
    """A predecessor this run never decided has no decision to fail to carry —
    the renumbering is still true, but the note claims nothing."""
    note = superseded_note(
        build_shell([base_run(ruled=False), succ_run()], None, [], []))
    assert "did not carry" not in note.lower(), note


def test_a_renumbered_finding_is_drawn_even_past_the_queue_cap():
    """The Ratify half is unconditional, so it may not
    depend on where a fresh id happens to sort. A renumbered cluster leads
    its leverage tier — it is also the highest-leverage card there, being
    the one a human is most likely to mis-rule from memory."""
    run = heavy_run("r1", succession=False)
    clusters = run["duplication"]["clusters"]
    assert len(clusters) * 2 > _QUEUE_CAP, len(clusters)
    clusters[-1]["succeeds"] = "dup130"        # the highest id: sorts last
    cards = qcards(build_shell([run], None, [], []), "r1")
    assert len(cards) == _QUEUE_CAP            # the cap still rules
    assert sum("succ-note" in c for c in cards) == 2,         "the renumbering story fell off the drawn queue"


def test_drawing_the_renumbered_card_moves_only_that_card():
    """The new sort term is inert everywhere it does not apply: the
    renumbered pair leads its tier, and every other card keeps the order it
    had — so a run carrying no `succeeds` sorts exactly as it would with
    no succession term at all."""
    from ambitgraph.report import leverage_sort, queue_units
    run = heavy_run("r1", succession=False)
    units, dup = run["draft"]["units"], run["duplication"]
    plain = [u["anchor"]
             for u in leverage_sort(queue_units(units)[1], units, dup)[0]]
    dup["clusters"][-1]["succeeds"] = "dup130"     # the highest id
    tagged = [u["anchor"]
              for u in leverage_sort(queue_units(units)[1], units, dup)[0]]
    lead = {m["anchor"] for m in dup["clusters"][-1]["members"]}
    assert set(tagged[:2]) == lead, tagged[:4]
    assert [a for a in tagged if a not in lead] ==            [a for a in plain if a not in lead]


def test_the_audits_row_names_where_the_predecessor_was_ruled():
    """A reader who skims the findings list and never opens Ratify must
    still learn that an old decision did not carry over to this code."""
    row = finding_row(build_shell(pair(), None, [], []))
    assert "run-base" in row, row
    assert "did not carry" in row, row


def test_the_audits_row_claims_no_ruling_it_cannot_see():
    """Unruled predecessor, or a baseline this cockpit does not hold: the
    provenance still renders and the decision sentence does not."""
    for runs in ([base_run(ruled=False), succ_run()], [succ_run()]):
        row = finding_row(build_shell(runs, None, [], []))
        assert "dup130" in row, row
        assert "was ruled in" not in row, row
        assert "did not carry" not in row, row


def test_the_row_chip_does_not_read_as_a_cosmetic_rename():
    """Alone, "was dup130" reads as a typo fix, so the chip carries the
    consequence in the same breath — four words, still an
    aside, never a verdict."""
    chip = re.search(r'<span class="succ"[^>]*>(.*?)</span>',
                     finding_row(build_shell(pair(), None, [], [])), re.S)
    assert chip, "no chip"
    assert "dup130" in chip.group(1), chip.group(1)
    assert "that ruling did not carry" in chip.group(1), chip.group(1)


def test_the_chip_claims_no_ruling_when_none_is_visible():
    chip = re.search(r'<span class="succ"[^>]*>(.*?)</span>',
                     finding_row(build_shell([succ_run()], None, [], [])),
                     re.S)
    assert chip and "nothing carried across" in chip.group(1), chip


# --- the row claims no CAUSE the artifact cannot support.
#
# The engine sets `succeeds` when a fresh cluster's FILE SET exactly
# matches a single retired baseline cluster. A sentence saying the number
# moved "until the code it describes moved" would be a claim about the
# scanned code, and cluster membership does not depend only on the
# scanned bytes: duplication.py's same-site collapse key and its snippet
# stop-lines both read a RESOLVED line, and how that line is resolved
# changes with the engine. With the checkout byte-identical and only the
# engine changed, clusters retire and mint, and a successor can carry
# `succeeds` over the same two files while describing a DIFFERENT PAIR OF
# UNITS. These tests hold the SURFACE to what it can prove.

def test_the_row_never_claims_the_customers_code_moved():
    """The scan cannot distinguish "they refactored" from "we changed the
    instrument", so the surface must not assert either."""
    row = finding_row(build_shell(pair(), None, [], []))
    for lie in ("until the code it describes moved",
                "the code it describes moved",
                "since the code moved", "because the code moved"):
        assert lie not in row.lower(), lie


def test_the_row_says_why_the_number_could_have_moved_without_guessing():
    """It names BOTH causes it cannot tell apart — that is the honest
    claim, and it is the one the reader needs to act correctly."""
    row = finding_row(build_shell(pair(), None, [], [])).lower()
    assert "cannot tell" in row or "may have moved" in row
    assert "engine" in row, "the instrument is never named as a cause"


def test_the_row_says_the_match_is_on_files_not_on_the_code_inside_them():
    """`succeeds` is a FILE-SET match with zero anchor overlap, so the two
    clusters can describe entirely different units of the same two files."""
    row = finding_row(build_shell(pair(), None, [], [])).lower()
    assert "file" in row
    assert "may not" in row or "not necessarily" in row


def test_the_row_still_says_renumbered_and_that_nothing_carried():
    """The row keeps its renumbering words: it still says renumbered and
    that nothing carried."""
    row = finding_row(build_shell(pair(), None, [], []))
    assert "enumbered" in row
    assert "carry" in row or "carries" in row
    for lie in ("ruling stands", "carried over", "already ruled"):
        assert lie not in row.lower()


# --- the row names the cause: the artifact carries an engine identity
# --- a consumer can compare.
#
# `duplication.json`'s stats hold a runtime CONTENT fingerprint of the
# engine that produced them (`engine_fingerprint`, a sha256 over the
# package's own module bytes) and, on a scan that had a baseline, that
# baseline's own fingerprint (`baseline_engine_fingerprint`, or None with
# `baseline_engine_fingerprint_absent: true` when the baseline predates
# the stamp). The flat "this scan cannot tell" is therefore an
# UNDER-claim wherever both are present.
#
# The two branches are NOT symmetric, and that is the whole design.
# Appending a comment to `doctor.py` — a module that cannot touch
# clustering — changes the digest. So:
#   equal      -> the engine bytes were IDENTICAL. The instrument is ruled
#                 OUT, definitively.
#   different  -> some .py byte differed, which may not touch clustering at
#                 all. The instrument merely cannot be ruled out. It must
#                 never be rendered as the cause.
#   unknown    -> the "this scan cannot tell" sentence.

FP_A = "a" * 64
FP_B = "b" * 64


def with_engine(runs, **stats):
    """Stamp engine identity onto the SUCCESSOR run's duplication stats —
    where the engine writes it (duplication.py, build_duplication)."""
    runs[-1]["duplication"]["stats"] = dict(
        runs[-1]["duplication"].get("stats") or {}, **stats)
    return runs


def same_engine():
    return with_engine(pair(), engine_fingerprint=FP_A,
                       baseline_engine_fingerprint=FP_A)


def different_engine():
    return with_engine(pair(), engine_fingerprint=FP_A,
                       baseline_engine_fingerprint=FP_B)


def baseline_predates():
    return with_engine(pair(), engine_fingerprint=FP_A,
                       baseline_engine_fingerprint=None,
                       baseline_engine_fingerprint_absent=True)


def _note(runs):
    """The row as a READER sees it — tags stripped. Asserting against raw
    markup would make "scan settings differ" unfindable the moment the
    wording puts a <b> inside the phrase; the claim is about the sentence, not
    about where its emphasis falls."""
    return re.sub(r"<[^>]+>", "",
                  finding_row(build_shell(runs, None, [], []))).lower()


def test_equal_fingerprints_rule_the_engine_out_as_a_cause():
    n = _note(same_engine())
    assert "same engine" in n or "identical engine" in n
    # the whole point: with both fingerprints present it answers, never "cannot tell"
    assert "cannot tell" not in n
    assert "may read anchors differently" not in n


def test_equal_fingerprints_never_promote_that_into_the_code_moved():
    """Excluding the instrument is not the same claim as implicating the
    refactor of the scanned code IN. The engine digest covers the engine, not the
    scan's LLM reading of the code, and not the config."""
    n = _note(same_engine())
    for overclaim in ("the code moved", "your developers refactored",
                      "this is a refactor", "the code has moved"):
        assert overclaim not in n, overclaim


def test_different_fingerprints_never_render_the_engine_as_the_cause():
    """A fingerprint differs if ANY .py byte differs — including a
    docstring in a module that cannot affect clustering. So a
    difference cannot be reported as the explanation."""
    n = _note(different_engine())
    for overclaim in ("the engine changed it", "caused by the engine",
                      "because the engine changed",
                      "this renumbering is our own"):
        assert overclaim not in n, overclaim


def test_different_fingerprints_say_the_engine_cannot_be_ruled_out():
    n = _note(different_engine())
    assert "ruled out" in n or "cannot be ruled out" in n
    assert "different engine" in n or "engine differed" in n


def test_the_two_branches_say_materially_different_things():
    assert _note(same_engine()) != _note(different_engine())


def test_a_baseline_that_predates_the_stamp_keeps_the_honest_unknown():
    n = _note(baseline_predates())
    assert "cannot tell" in n
    # and it may say WHY it cannot, which is new information
    assert "earlier scan" in n or "predates" in n or "no engine identity" in n


def test_an_artifact_with_no_engine_keys_at_all_says_the_scan_cannot_tell():
    """An artifact that predates the stamp must render exactly as it would
    with no fingerprint code at all."""
    n = _note(pair())
    assert "cannot tell" in n
    assert "may read anchors differently" in n


def test_this_runs_own_absent_fingerprint_falls_back_to_unknown():
    runs = with_engine(pair(), engine_fingerprint=None,
                       engine_fingerprint_absent=True,
                       baseline_engine_fingerprint=FP_A)
    assert "cannot tell" in _note(runs)


def test_a_malformed_fingerprint_pair_never_claims_a_verdict():
    """The stats block is scan-derived and hostile by assumption."""
    for bad in ({"engine_fingerprint": 12345,
                 "baseline_engine_fingerprint": 12345},
                {"engine_fingerprint": "", "baseline_engine_fingerprint": ""},
                {"engine_fingerprint": {"a": 1},
                 "baseline_engine_fingerprint": {"a": 1}},
                {"engine_fingerprint": True,
                 "baseline_engine_fingerprint": True}):
        n = _note(with_engine(pair(), **bad))
        assert "cannot tell" in n, bad
        assert "same engine" not in n, bad


def test_every_branch_still_carries_the_three_renumbering_claims():
    """The cause clause is an ADDITION. Nothing it replaces may be lost:
    a new number is not necessarily a new finding, the link is a FILE-set
    match, and nothing carries across a renumbering."""
    for runs in (same_engine(), different_engine(), baseline_predates(),
                 pair()):
        n = _note(runs)
        assert "not necessarily a new finding" in n
        assert "file" in n
        assert "carries" in n or "carry" in n
        for lie in ("ruling stands", "carried over", "already ruled"):
            assert lie not in n


def test_the_verdict_reads_the_artifacts_own_stats_not_the_loaded_baseline():
    """The successor artifact records the fingerprint of the baseline the
    SCAN actually used. The cockpit may not have that run loaded at all —
    the verdict must not depend on it."""
    runs = same_engine()
    only_successor = [runs[-1]]
    html = build_shell(only_successor, None, [], [])
    row = finding_row(html).lower()
    assert "same engine" in row


def test_the_ratify_card_carries_the_same_verdict_as_the_row():
    """One snapshot, two renderings, never two spellings."""
    html = build_shell(same_engine(), None, [], [])
    cards = [c for c in qcards(html) if "dup134" in c or "succ" in c]
    assert cards, "no ratify card drawn for the renumbered cluster"
    assert any("same engine" in c.lower() for c in cards)


# --- the fingerprint covers the engine's CODE, and clustering settings are
# --- not code.
#
# dup_threshold / dup_window / dup_shingle_k / dup_max_posting are per-run
# CONFIG values read fresh on every scan. They drive clustering directly,
# they are outside the engine digest, and pipeline's own reuse check
# compares only four SEMANTIC keys (vocabulary, areas, domain_notes,
# models) — so two scans can share an identical engine fingerprint and
# still renumber because a threshold moved. "The engine did not change"
# would then send someone looking at a developer's code for a
# renumbering the scan's own settings caused.

def with_cfg(runs, base_cfg, succ_cfg):
    runs[0]["scan_meta"] = {"config": base_cfg}
    runs[-1]["scan_meta"] = {"config": succ_cfg}
    return runs


CFG = {"dup_threshold": 0.7, "dup_window": 40, "dup_shingle_k": 5,
       "dup_max_posting": 400}


def test_same_engine_but_moved_settings_says_the_settings_moved():
    runs = with_cfg(same_engine(), CFG, dict(CFG, dup_threshold=0.85))
    n = _note(runs)
    assert SETTINGS_CLAIM in n
    # and it must NOT leave the reader thinking neither the engine nor its settings moved
    assert "does not explain" not in n or "setting" in n


SETTINGS_CLAIM = "scan settings differ"


def test_same_engine_and_same_settings_makes_no_settings_claim():
    n = _note(with_cfg(same_engine(), CFG, dict(CFG)))
    assert SETTINGS_CLAIM not in n


def test_settings_are_never_compared_when_the_baseline_is_not_loaded():
    """An unknown is never rendered as a fact — the residue link's rule."""
    runs = same_engine()
    runs[-1]["scan_meta"] = {"config": dict(CFG, dup_threshold=0.85)}
    n = finding_row(build_shell([runs[-1]], None, [], [])).lower()
    assert SETTINGS_CLAIM not in n


def test_a_model_change_counts_as_a_settings_change_too():
    """A model change can renumber as well as a clustering knob, and pipeline
    itself says so: `models` is one of its four _SEMANTIC_CFG_KEYS, so a
    model change turns OFF the cached-units path, every file is
    re-extracted by a different model, and a drifted hook is a drifted
    anchor. The clause covers exactly the keys that can renumber."""
    runs = with_cfg(same_engine(), dict(CFG, models={"x": "1"}),
                    dict(CFG, models={"x": "2"}))
    assert SETTINGS_CLAIM in _note(runs)


def test_an_unrelated_config_key_is_not_a_settings_change():
    """The clause must not fire on a config difference that cannot
    renumber anything — that would be the same overclaim in a new coat."""
    runs = with_cfg(same_engine(), dict(CFG, webroot="/a"),
                    dict(CFG, webroot="/b"))
    assert SETTINGS_CLAIM not in _note(runs)


def test_the_engine_clause_scopes_itself_to_the_engines_code():
    """The digest hashes *.py under the package — not the config, not the
    interpreter, not the LLM that produced the hooks. The words must not
    claim more territory than the hash covers."""
    n = _note(same_engine())
    assert "engine code" in n or "engine's code" in n


# --- a branch that stops after excluding the engine invites the reader to
# --- finish the sentence, and the completion a reader reaches is "so it
# --- must be the code" — which is the exact claim the digest cannot make.
#
# The page-weight guard measures the all-UNKNOWN pathological shape, so
# these two branches cost nothing against the ceiling. Precision here is
# free; leaving the reader to guess is not.

def test_branch_a_forecloses_the_so_it_must_be_the_code_completion():
    n = _note(same_engine())
    assert "not proof" in n or "does not prove" in n
    assert "your code" in n or "the code moved" in n


def test_branch_a_names_what_is_still_open_when_settings_match():
    """It must not merely deny — it must say which channels remain, or the
    reader has nowhere to go with the denial."""
    n = _note(with_cfg(same_engine(), CFG, dict(CFG)))
    assert "setting" in n or "re-read" in n or "reread" in n


def test_branch_a_does_not_repeat_itself_when_the_settings_clause_fires():
    """The specific beats the generic: when the settings really did move,
    the concrete clause says so and the hand-waving version stands down."""
    n = _note(with_cfg(same_engine(), CFG, dict(CFG, dup_threshold=0.85)))
    assert n.count("setting") <= 2


def test_branch_b_clears_nobody():
    """A different engine does not exonerate the scanned code either —
    the honest state is that the scan cannot tell which side moved."""
    n = _note(different_engine())
    assert "cannot tell" in n or "which" in n
