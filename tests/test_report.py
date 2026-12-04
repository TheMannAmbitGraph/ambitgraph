"""The ratification artifact.

The bar: a cold reviewer rules 20 items in 10 minutes without asking what any
word means. Every requirement below is tested on the GENERATED OUTPUT:
explainer with examples from the scan's own units, suggestion + rationale per
queue item, leverage sort verifiable from data attributes, trust banner,
per-cluster safety plan, fear-language rules. Queue logic is the product
decision surface; it is tested, not eyeballed.
"""
import json
import re

from ambitgraph.report import RATIFY_JS, queue_units, ratify_screen


def u(anchor, role="filler", conf="high", fam="tiles", declared="tile",
      declared_conf="high", **kw):
    return {"anchor": anchor, "file": anchor.split("::")[0],
            "hook": anchor.split("::")[-1], "granularity": "component",
            "role": role, "parent": "", "confidence": conf,
            "family_structural": fam, "family_declared": declared,
            "family_declared_confidence": declared_conf,
            "hint": kw.pop("hint", "h"), "evidence": kw.pop("evidence", "e"),
            **kw}


UNITS = [
    u("a.py::one"), u("a.py::two"), u("b.py::three"),
    u("c.py::x", role="unclear"),                          # -> queue: unclear role
    u("d.py::y", conf="low"),                              # -> queue: low role conf
    u("e.py::z", declared_conf="low"),                     # -> queue: low vocab conf
    u("f.py::w", fam="unassigned"),                        # -> queue: unassigned
]

DRAFT = {"repo": "C:/fake/repo", "engine": "ambitgraph 0.1.0",
         "units": UNITS,
         "families": [{"name": "tiles", "members": [x["anchor"] for x in UNITS]}],
         "stats": {"units": len(UNITS), "families": 1,
                   "roles": {"filler": 6, "unclear": 1},
                   "duplication_rate": 0.25, "duplication_clusters": 1}}

DUP = {"clusters": [{"id": "dup001", "size": 2, "medoid": "a.py::one",
                     "mean_similarity": 0.91, "mean_drift": 0.05,
                     "members": [
                         {"anchor": "a.py::one", "file": "a.py", "line": 12,
                          "drift": 0.0},
                         {"anchor": "b.py::three", "file": "b.py", "line": 40,
                          "drift": 0.09}]}],
       "unanchored": ["g.py::ghost"], "too_short": [],
       "stats": {"units_total": 7, "units_with_snippets": 6,
                 "units_in_clusters": 2, "clusters": 1,
                 "duplication_rate": 0.25, "capped_shingles": 0}}


# --- the fixture: every leverage-sort tier distinguishable ---------------
#
# Queue (6 items), expected leverage order:
#   1. m.py::bigdup    (duplicate cluster of 3 -- biggest cluster first)
#   2. n.py::smalldup  (duplicate cluster of 2)
#   3. o.py::owner     (low-confidence structure-owner call)
#   4. a2.py::t2       (family `tiles`, 9 members map-wide; file A-Z)
#   5. b2.py::t1       (family `tiles`)
#   6. z.py::h         (family `helpers`, 2 members map-wide)

V2_UNITS = [
    # queue items
    u("m.py::bigdup", conf="low", fam="tiles"),
    u("n.py::smalldup", declared_conf="low", fam="tiles"),
    u("o.py::owner", role="structure_owner", conf="low", fam="helpers",
      hint="shape definer"),
    u("a2.py::t2", role="unclear", fam="tiles"),
    u("b2.py::t1", role="unclear", fam="tiles"),
    u("z.py::h", role="unclear", fam="helpers"),
    # bulk (high-confidence) items and duplicate-cluster partners
    u("p.py::tile1", role="structure_owner", hint="tile emitter"),
    u("q.py::tile2", parent="p.py::tile1"),
    u("c2.py::dupx"), u("d2.py::dupy"), u("e2.py::dupz"),
    u("y.py::h2", fam="helpers"),
]

V2_QUEUE_ORDER = ["m.py::bigdup", "n.py::smalldup", "o.py::owner",
                  "a2.py::t2", "b2.py::t1", "z.py::h"]

V2_DRAFT = {
    "repo": "C:/fake/repo", "engine": "ambitgraph 0.1.0",
    "units": V2_UNITS,
    "families": [
        {"name": "tiles", "members": [x["anchor"] for x in V2_UNITS
                                      if x["family_structural"] == "tiles"]},
        {"name": "helpers", "members": [x["anchor"] for x in V2_UNITS
                                        if x["family_structural"] == "helpers"]},
    ],
    "stats": {"units": len(V2_UNITS), "families": 2,
              "roles": {"filler": 8, "unclear": 3, "structure_owner": 1},
              "duplication_rate": 0.42, "duplication_clusters": 2}}

V2_DUP = {
    "clusters": [
        {"id": "dupA", "size": 3, "medoid": "m.py::bigdup",
         "mean_similarity": 0.88, "mean_drift": 0.07,
         "members": [
             {"anchor": "m.py::bigdup", "file": "m.py", "line": 5, "drift": 0.0},
             {"anchor": "c2.py::dupx", "file": "c2.py", "line": 9, "drift": 0.1},
             {"anchor": "d2.py::dupy", "file": "d2.py", "line": 30, "drift": 0.1}]},
        {"id": "dupB", "size": 2, "medoid": "n.py::smalldup",
         "mean_similarity": 0.95, "mean_drift": 0.02,
         "members": [
             {"anchor": "n.py::smalldup", "file": "n.py", "line": 3, "drift": 0.0},
             {"anchor": "e2.py::dupz", "file": "e2.py", "line": 77, "drift": 0.04}]},
    ],
    "unanchored": ["g.py::ghost"], "too_short": [],
    "stats": {"units_total": 12, "units_with_snippets": 11,
              "units_in_clusters": 5, "clusters": 2,
              "duplication_rate": 0.42, "capped_shingles": 0}}

V2_SUGG = {"suggestions": {
    "m.py::bigdup": {"ruling": "keep",
                     "rationale": "Same body as c2.py::dupx at m.py:5."},
    "n.py::smalldup": {"ruling": "wrong",
                       "rationale": "n.py:3 defines the shape others copy."},
    "o.py::owner": {"ruling": "keep",
                    "rationale": "o.py:1 is subclassed in two files."},
    "a2.py::t2": {"ruling": "keep", "rationale": "a2.py delegates to p.py."},
    "b2.py::t1": {"ruling": "keep", "rationale": "b2.py delegates to p.py."},
    # z.py::h intentionally has NO suggestion (missing-coverage path)
}, "missing": ["z.py::h"], "invalid": []}


def v2_html():
    return ratify_screen(V2_DRAFT, V2_DUP, V2_SUGG)


def qcards(html):
    """Every queue card's (anchor, attributes, body) in DOM order."""
    cards = re.findall(r'<article class="qcard"([^>]*)>(.*?)</article>',
                       html, re.S)
    out = []
    for attrs, body in cards:
        m = re.search(r'data-anchor="([^"]+)"', attrs)
        out.append({"anchor": m.group(1), "attrs": attrs, "body": body})
    return out


# --- standing properties of the page ------------------------------------

def test_queue_selection():
    bulk, queue = queue_units(UNITS)
    queued = {q["anchor"] for q in queue}
    assert queued == {"c.py::x", "d.py::y", "e.py::z", "f.py::w"}
    reasons = {q["anchor"]: q["why"] for q in queue}
    assert "unclear" in reasons["c.py::x"]
    assert "confidence" in reasons["d.py::y"]
    bulk_members = {m["anchor"] for g in bulk for m in g["members"]}
    assert bulk_members == {"a.py::one", "a.py::two", "b.py::three"}
    assert bulk[0]["key"] == ("tiles", "filler", "tile")
    assert bulk[0]["count"] == 3


def test_queue_fraction_reported():
    html = ratify_screen(DRAFT, DUP)
    assert "4 of 7" in html                     # the ratification-queue bar


def test_ratify_screen_is_self_contained():
    # a screen fragment: still zero external references of any kind
    html = v2_html()
    for banned in ("http://", "https://", "src=", "@import"):
        assert banned not in html, banned


def test_customer_text_is_escaped():
    hostile = [u("a.py::evil", hint="<script>alert(1)</script>",
                 evidence='"><img onerror=x>')]
    draft = dict(DRAFT, units=hostile)
    html = ratify_screen(draft, DUP)
    assert "<script>alert" not in html
    assert "&lt;script&gt;alert" in html
    assert "<img onerror" not in html


def test_suggestion_rationale_is_escaped():
    sugg = {"suggestions": {"c.py::x": {
        "ruling": "keep", "rationale": "<script>alert(2)</script>"}},
        "missing": [], "invalid": []}
    html = ratify_screen(DRAFT, DUP, sugg)
    assert "<script>alert(2)" not in html
    assert "&lt;script&gt;alert(2)" in html


def test_duplication_clusters_with_file_line():
    html = ratify_screen(DRAFT, DUP)
    assert "dup001" in html
    assert "a.py:12" in html and "b.py:40" in html


def test_rulings_export_present():
    html = v2_html()
    assert "rulings.json" in html
    assert "download" in html.lower()


def test_honesty_appendix():
    html = ratify_screen(DRAFT, DUP)
    assert "g.py::ghost" in html                # unanchored is shown, not hidden


def test_honesty_appendix_surfaces_same_site_bucket():
    # every exclusion bucket the producer reports must render in the one
    # place readers are told to look: a missing bucket makes the page's own
    # arithmetic contradict its fingerprinted-unit figure
    dup = dict(DUP, same_site=["s.py::twin"],
               stats=dict(DUP["stats"], units_total=8, same_site_collapsed=1))
    html = ratify_screen(DRAFT, dup)
    assert "s.py::twin" in html
    assert "described an already-fingerprinted site" in html


def test_same_site_unit_bucket_distinct_from_phantom_cluster_line():
    # two different concepts share the words "same site": the PRE-fingerprint
    # per-unit collapse (duplication.same_site) and the POST-cluster phantom
    # (every member at one file:line). When both occur they must render as
    # visibly different phrases, never one label meaning two things.
    phantom = {"id": "dup009", "size": 2, "medoid": "p.py::a",
               "mean_similarity": 1.0, "mean_drift": 0.0,
               "members": [
                   {"anchor": "p.py::a", "file": "p.py", "line": 5,
                    "drift": 0.0},
                   {"anchor": "p.py::b", "file": "p.py", "line": 5,
                    "drift": 0.0}]}
    dup = dict(DUP, clusters=DUP["clusters"] + [phantom],
               same_site=["s.py::twin"],
               stats=dict(DUP["stats"], units_total=8, same_site_collapsed=1))
    html = ratify_screen(DRAFT, dup)
    assert "same-site scan artifact" in html            # the phantom-cluster line
    assert "described an already-fingerprinted site" in html  # the unit bucket


def test_no_floating_ratification_queue_heading():
    # no bare heading sits on the panel between the bulk-accept cards and
    # the queue cards: the Cockpit shell already gives this content (the
    # ratification queue for one run) its header ("Queue — {run}", with the
    # queue count) one level up, and a second, floating heading would be
    # redundant.
    html = v2_html()
    assert "Ratification queue" not in html
    # the information it carried (the count and the human-decision wording) is still present
    # via the queue-fraction bar rendered just above it.
    assert "of" in html and "human ruling" in html


# --- trust banner + fear language -----------------------------------

def test_fear_language_rules():
    html = v2_html()
    # never "delete your code" -- "consolidate, with proof"
    assert "delete" not in html.lower()
    assert "consolidat" in html.lower()
    # present tense of control
    assert "your ruling" in html.lower()
    assert "one revert" in html.lower()


# --- zero-context explainer with examples from THIS scan ------------

def test_explainer_open_by_default():
    html = v2_html()
    m = re.search(r'<details class="explainer" open>', html)
    assert m, "explainer must be open by default on first visit"
    assert "What you are looking at" in html


def test_explainer_defines_every_term():
    html = v2_html()
    for def_id in ("def-unit", "def-family", "def-owner", "def-cluster",
                   "def-why-merge", "def-ruling"):
        assert f'id="{def_id}"' in html, def_id
    # the "why merging matters" answers cost, drift, and consistency
    assert "fix a bug once" in html
    assert "drift" in html
    # what a decision does: keep / wrong / defer in plain words
    assert "decide later" in html


def test_explainer_examples_come_from_this_scan():
    html = v2_html()
    ex = re.search(r'<details class="explainer" open>(.*?)</details>',
                   html, re.S).group(1)
    # family example: the biggest family, by name and true count
    assert "tiles" in ex
    assert "9 units" in ex
    # cluster example: the tightest 2-copy cluster, both real file:line sides
    assert "n.py:3" in ex and "e2.py:77" in ex
    # unit example: a real unit of this scan, not canned text
    assert "smalldup" in ex or "dupz" in ex
    # owner example names a real structure owner
    assert "p.py::tile1" in ex


def test_explainer_examples_from_run_without_clusters():
    dup = {"clusters": [], "unanchored": [], "too_short": [],
           "stats": {"units_total": 12, "units_with_snippets": 11,
                     "units_in_clusters": 0, "clusters": 0,
                     "duplication_rate": 0.0, "capped_shingles": 0}}
    html = ratify_screen(V2_DRAFT, dup, V2_SUGG)
    ex = re.search(r'<details class="explainer" open>(.*?)</details>',
                   html, re.S).group(1)
    assert "tiles" in ex                        # family example still real
    assert 'id="def-unit"' in html              # unit definition still present


def test_jargon_terms_expand_to_definitions():
    html = v2_html()
    # attr-order tolerant: tabindex/role may come before data-def
    terms = re.findall(r'<span class="term"[^>]*data-def="#(def-[a-z-]+)"',
                       html)
    assert "def-unit" in terms
    assert "def-family" in terms
    assert "def-cluster" in terms


# --- suggestion + rationale per queue item, default stays defer -----

def test_every_queue_item_with_suggestion_renders_it():
    html = v2_html()
    for card in qcards(html):
        s = V2_SUGG["suggestions"].get(card["anchor"])
        if s is None:
            continue
        assert "Ambit suggests" in card["body"], card["anchor"]
        assert s["ruling"] in card["body"], card["anchor"]
        assert s["rationale"][:20] in card["body"], card["anchor"]


def test_missing_suggestion_is_honest_not_hidden():
    html = v2_html()
    card = next(c for c in qcards(html) if c["anchor"] == "z.py::h")
    assert "no suggestion" in card["body"].lower()
    assert "Ambit suggests" not in card["body"]


def test_no_suggestions_at_all_still_renders():
    html = ratify_screen(V2_DRAFT, V2_DUP)
    assert len(qcards(html)) == 6
    assert "Ambit suggests" not in html


def test_default_ruling_stays_defer():
    html = v2_html()
    # the suggestion informs, never pre-decides: every queue item starts
    # defer. Scoped to the QUEUE channel: the per-unit override control on
    # cluster cards also rests at defer, and counting both would make this
    # assertion about two different things at once.
    assert len(re.findall(r'data-scope="queue"[^>]*value="defer"[^>]*checked',
                          html)) == len(V2_QUEUE_ORDER)
    assert 'value="keep" checked' not in html
    assert 'value="wrong" checked' not in html


# --- Discuss = copy a SELF-CONTAINED prompt -------------------------

def test_discuss_button_carries_self_contained_prompt():
    html = v2_html()
    for card in qcards(html):
        m = re.search(r'<button class="discuss"[^>]*data-discuss="([^"]*)"',
                      card["body"])
        assert m, f"discuss button missing on {card['anchor']}"
        prompt = m.group(1)
        assert card["anchor"].split("::")[-1] in prompt
        assert "argue both sides" in prompt
        assert "recommend" in prompt


def test_discuss_prompt_includes_suggestion_when_present():
    html = v2_html()
    card = next(c for c in qcards(html) if c["anchor"] == "m.py::bigdup")
    prompt = re.search(r'data-discuss="([^"]*)"', card["body"]).group(1)
    assert "Same body as c2.py::dupx" in prompt


# --- leverage sort, toggles, progress affordances -------------------

def test_default_order_is_decision_leverage():
    html = v2_html()
    assert [c["anchor"] for c in qcards(html)] == V2_QUEUE_ORDER


def test_sort_keys_ride_data_attributes():
    html = v2_html()
    by_anchor = {c["anchor"]: c["attrs"] for c in qcards(html)}
    big = by_anchor["m.py::bigdup"]
    assert 'data-cluster-size="3"' in big
    assert 'data-family="tiles"' in big
    assert 'data-conf="low"' in big
    assert 'data-file="m.py"' in big
    assert 'data-kind="component"' in big
    assert 'data-rank="0"' in big
    lone = by_anchor["z.py::h"]
    assert 'data-cluster-size="0"' in lone
    assert 'data-rank="5"' in lone


def test_sort_toggle_controls_present():
    html = v2_html()
    for key in ("leverage", "family", "confidence", "file", "kind"):
        assert f'data-sort="{key}"' in html, key


def test_client_sort_is_locale_independent():
    # localeCompare orders differently per customer machine and disagrees
    # with the generator's own ordinal ordering ('_build/...' against
    # Python's sorted) — client sorts must be ordinal, byte-predictable
    assert "localeCompare" not in RATIFY_JS
    assert "localeCompare" not in v2_html()


def test_sticky_progress_counter_and_jump():
    html = v2_html()
    assert 'id="progressbar"' in html
    assert 'id="ruled-count"' in html
    assert f"of {len(V2_QUEUE_ORDER)}" in html
    assert 'id="next-unruled"' in html


def test_bulk_groups_sorted_biggest_first():
    html = v2_html()
    counts = [int(n) for n in
              re.findall(r'<span class="count">(\d+) units</span>', html)]
    assert counts == sorted(counts, reverse=True)


# --- the four-step safety plan --------------------------------------

SAFETY_STEPS = ("pin", "current code", "one shared unit", "same tests",
                "reviewable change")


def test_cluster_queue_items_render_safety_plan_inline():
    html = v2_html()
    by_anchor = {c["anchor"]: c["body"] for c in qcards(html)}
    for anchor in ("m.py::bigdup", "n.py::smalldup"):
        body = by_anchor[anchor].lower()
        assert 'class="safety"' in by_anchor[anchor], anchor
        for step in SAFETY_STEPS:
            assert step in body, f"{anchor}: {step}"


def test_non_cluster_queue_items_carry_no_safety_plan():
    html = v2_html()
    by_anchor = {c["anchor"]: c["body"] for c in qcards(html)}
    assert 'class="safety"' not in by_anchor["o.py::owner"]


def test_every_duplicate_cluster_card_renders_safety_plan():
    html = v2_html()
    section = html.split("Duplication clusters")[1]
    assert section.count('class="safety"') >= 2      # dupA and dupB
    for step in SAFETY_STEPS:
        assert step in section.lower(), step


def test_leverage_sort_never_ranks_residue_clusters_first():
    # residue wrappers must not sit at rank 0 in the human
    # ratify queue — the exact pollution the annotation exists to stop
    from ambitgraph.report import leverage_sort
    residue = {"id": "dupR", "size": 2, "mean_similarity": 1.0,
               "residue_of": "x/ambit-shared-dupR4.jspf",
               "members": [{"anchor": "a.jsp::w", "file": "a.jsp",
                            "line": 1},
                           {"anchor": "b.jsp::w", "file": "b.jsp",
                            "line": 1}]}
    real = {"id": "dupX", "size": 2, "mean_similarity": 0.9,
            "members": [{"anchor": "c.py::f", "file": "c.py", "line": 1},
                        {"anchor": "d.py::f", "file": "d.py", "line": 1}]}
    queue = [{"anchor": "a.jsp::w", "file": "a.jsp"},
             {"anchor": "c.py::f", "file": "c.py"}]
    units = queue
    out, _ = leverage_sort(queue, units, {"clusters": [residue, real]})
    assert out[0]["anchor"] == "c.py::f", \
        "the REAL duplication must outrank wrapper residue"
