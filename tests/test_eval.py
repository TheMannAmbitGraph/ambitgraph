"""The at-scale aligner. A plain mechanical matcher is only about 65%
precise, so the aligner tiers its candidates. Only pairs anchored by BOTH a
file link and a hook-token link auto-count (tier 1); single-anchor pairs are
tier 2 and go to LLM verification; anything weaker is not a pair at all."""
from ambitgraph.eval import align, score_alignment


TRUTH = {
    "hero-header": {"id": 10, "kind": "header", "otype": "prototype",
                    "status": "live", "files": ["kit/hero.jsp"],
                    "selectors": [".amg-hero"], "funcs": ["drawHeroBand"]},
    "promo-tile": {"id": 11, "kind": "tile", "otype": "instance",
                   "status": "live", "files": ["shop/promo.jsp"],
                   "selectors": [".promo-tile"], "funcs": []},
    "ghost": {"id": 12, "kind": "menu", "otype": "prototype",
              "status": "live", "files": ["gone.jsp"],
              "selectors": [".ghost-rail"], "funcs": []},
    "dead-thing": {"id": 13, "kind": "block", "otype": "prototype",
                   "status": "deprecated", "files": [], "selectors": [],
                   "funcs": []},
}

UNITS = [
    {"anchor": "webapp/kit/hero.jsp::drawHeroBand",
     "file": "webapp/kit/hero.jsp", "hook": "drawHeroBand",
     "role": "structure_owner", "family_declared": "header"},
    {"anchor": "webapp/shop/promo.jsp::promo-grid",
     "file": "webapp/shop/promo.jsp", "hook": "promo-grid",
     "role": "filler", "family_declared": "tile"},
    {"anchor": "webapp/js/rail.js::ghost-rail",
     "file": "webapp/js/rail.js", "hook": "ghost-rail",
     "role": "structure_owner", "family_declared": "menu"},
]


def test_tier1_needs_file_and_hook():
    out = align(UNITS, TRUTH, strip_prefixes=("webapp/",),
                statuses=("live",))
    by_slug = {p["slug"]: p for p in out["pairs"]}
    assert by_slug["hero-header"]["tier"] == 1          # file + hook token
    assert by_slug["hero-header"]["anchor"].endswith("drawHeroBand")


def test_tier2_single_anchor():
    out = align(UNITS, TRUTH, strip_prefixes=("webapp/",),
                statuses=("live",))
    by_slug = {p["slug"]: p for p in out["pairs"]}
    # promo: file matches, hook token doesn't ('promo-grid' vs '.promo-tile'
    # shares 'promo'? distinctive-token rule: 'promo' appears once -> counts)
    # ghost: hook matches ('ghost-rail'), file doesn't -> tier 2
    assert by_slug["ghost"]["tier"] == 2


def test_status_filter_and_unmatched():
    out = align(UNITS, TRUTH, strip_prefixes=("webapp/",),
                statuses=("live",))
    slugs = {p["slug"] for p in out["pairs"]}
    assert "dead-thing" not in slugs                    # filtered by status
    assert out["stats"]["truth_considered"] == 3


def test_score_alignment_direct_vocabulary():
    pairs = [{"slug": "hero-header", "anchor": UNITS[0]["anchor"], "tier": 1},
             {"slug": "promo-tile", "anchor": UNITS[1]["anchor"], "tier": 1}]
    s = score_alignment(pairs, UNITS, TRUTH)
    assert s["n"] == 2
    assert s["family_agreement_pct"] == 100.0           # header==header, tile==tile
    assert s["otype_accuracy_pct"] == 100.0             # owner->proto, filler->inst
    assert s["family_confusions"] == []


def test_score_alignment_counts_confusions():
    units = [dict(UNITS[0], family_declared="block")]   # wrong family
    pairs = [{"slug": "hero-header", "anchor": units[0]["anchor"], "tier": 1}]
    s = score_alignment(pairs, units, TRUTH)
    assert s["family_agreement_pct"] == 0.0
    assert s["family_confusions"] == [
        {"truth": "header", "declared": "block", "n": 1}]
