"""Alignment + scoring between a scan's units and a hand-labeled ground-truth
registry — the measurement harness for benchmark runs.

Truth format (documented, engine-neutral): {slug: {kind, otype, status,
files: [...], selectors: [...], funcs: [...]}} where otype is
prototype|instance and files are repo-relative paths.

The reason for tiering: a purely mechanical matcher was only 65% precise,
so pairs are TIERED — tier 1 (file link AND hook-token link) is trustworthy;
tier 2 (one link only) exists to be LLM-verified, never auto-counted; weaker
signals are not pairs at all.
"""
import re
from collections import Counter

_TOKEN = re.compile(r"[a-z][a-z0-9_-]{2,}")   # a lowercase identifier-ish token, 3+ chars

ROLE_TO_OTYPE = {"structure_owner": "prototype", "filler": "instance"}


def _tokens(*values) -> set:
    """Return every distinct lowercase token found across the given values.

    @param values: text or text-like values to scan, each converted to a
           lowercased string before matching (object, repeated)
    @return: the union of every _TOKEN match found in those values (set of str)
    """
    out = set()
    for v in values:                                  # v: one value to tokenize
        out |= set(_TOKEN.findall(str(v).lower()))     # every lowercase token this value contains
    return out


def _norm(path, strip_prefixes) -> str:
    """Return a path normalized for cross-engine comparison.
    Logic: swaps backslashes for forward slashes, lowercases, drops any
    leading slashes, then strips every strip_prefixes entry that matches,
    in order.

    @param path: a file path as either engine spells it (str or path-like)
    @param strip_prefixes: prefixes tried in order against the path as it
           stands after each previous strip, so a later entry can strip
           what an earlier one left behind (iterable of str)
    @return: the normalized path (str)
    """
    p = str(path).replace("\\", "/").lower().lstrip("/")   # p: the path, normalized so far
    for pre in strip_prefixes:   # pre: this iteration's prefix text
        pre = pre.lower()
        if p.startswith(pre):
            # strip it; a later prefix may match what remains
            p = p[len(pre):]
    return p


def align(units: list, truth: dict, *, strip_prefixes=(),
          statuses=("live", "partial"), exclude_kinds=()) -> dict:
    """Return the best-matching unit for each truth object, tiered by anchor strength.
    Logic: builds a per-unit token set, marks tokens common to more than
    5% of units as non-distinctive, then for each truth object in scope
    scores every unit by file-link and hook-token-link and keeps the
    strongest.

    @param units: scanned units, each a dict with "hook", "file" and "anchor" (list of dict)
    @param truth: the hand-labeled registry, keyed by slug (dict)
    @param strip_prefixes: prefixes stripped from every path before comparison,
           forwarded to _norm (iterable of str)
    @param statuses: truth statuses considered in scope; others are skipped (tuple of str)
    @param exclude_kinds: truth kinds skipped regardless of status (iterable)
    @return: {"pairs": [{"slug", "anchor", "tier", "overlap"}, ...],
             "unmatched": [slug, ...], "stats": {"truth_considered",
             "matched", "tier1", "tier2", "coverage_pct"}} (dict)
    """
    unit_rows = []
    tok_freq = Counter()
    for u in units:                                 # u: one scanned unit
        # toks: this unit's hook text and filename, tokenized together
        toks = _tokens(u.get("hook", ""),
                       str(u.get("file", "")).rsplit("/", 1)[-1])
        unit_rows.append({"u": u, "file": _norm(u.get("file", ""),
                                                strip_prefixes),
                          "toks": toks})
        for t in toks:              # t: one token
            tok_freq[t] += 1   # count one more occurrence of this token
    common_cut = max(2, len(units) * 0.05)           # a token in more units than this (5%, never under 2) is common
    # t: a token; n: how many units carry it
    distinctive = {t for t, n in tok_freq.items() if n <= common_cut}

    pairs, unmatched = [], []   # two empty result lists, filled below
    considered = 0
    for slug, a in truth.items():                    # a: this slug's truth object
        if a.get("status") not in statuses or a.get("kind") in exclude_kinds:
            continue
        considered += 1
        # f: one declared file path
        t_files = {_norm(f, strip_prefixes) for f in a.get("files", [])}
        # t_toks: this truth object's own distinctive tokens (slug, selectors, funcs)
        t_toks = _tokens(slug, *(a.get("selectors") or []),
                         *(a.get("funcs") or [])) & distinctive
        best = None
        for row in unit_rows:
            file_link = row["file"] in t_files   # this unit's normalized file is a declared truth file
            hook_link = bool(t_toks & row["toks"] & distinctive)   # any distinctive token shared
            if not file_link and not hook_link:
                continue
            tier = 1 if (file_link and hook_link) else 2
            # how many distinctive tokens both sides share
            overlap = len(t_toks & row["toks"])
            key = (-tier, overlap, file_link)          # prefer t1, more overlap
            if best is None or key > best[0]:   # keep this row if nothing is best yet, or it beats it
                best = (key, row, tier, overlap)
        if best is None:
            unmatched.append(slug)
        else:
            # best holds (sort key, winning row, tier, overlap); the row's unit supplies the anchor
            pairs.append({"slug": slug, "anchor": best[1]["u"]["anchor"],
                          "tier": best[2], "overlap": best[3]})
    return {"pairs": pairs, "unmatched": unmatched,
            "stats": {"truth_considered": considered,
                      "matched": len(pairs),
                      "tier1": sum(1 for p in pairs if p["tier"] == 1),   # count of pairs at tier 1
                      "tier2": sum(1 for p in pairs if p["tier"] == 2),   # count of pairs at tier 2
                      # percentage of truth objects in scope that found a match
                      "coverage_pct": round(100 * len(pairs)
                                            / max(1, considered), 1)}}


def score_alignment(pairs: list, units: list, truth: dict) -> dict:
    """Return family and otype agreement rates for a set of aligned pairs.
    Logic: for each pair, compares the unit's declared family against the
    truth's kind, and the unit's role (mapped to an otype) against the
    truth's otype, counting agreements and confusions for each.

    @param pairs: aligned pairs from align, each with "anchor" and "slug" (list of dict)
    @param units: the scanned units, each with "anchor", "family_declared" and "role" (list of dict)
    @param truth: the hand-labeled registry, keyed by slug (dict)
    @return: {"n", "family_n", "family_agreement_pct", "family_confusions",
             "otype_n", "otype_accuracy_pct", "otype_confusions"} (dict)
    """
    by_anchor = {u["anchor"]: u for u in units}   # the scanned unit, keyed by its own anchor
    # fam_n/fam_ok: pairs with a declared family / where it matches truth's kind;
    # oty_n/oty_ok: the same pair, for otype against truth's otype
    fam_n = fam_ok = oty_n = oty_ok = 0
    confusions = Counter()
    oty_confusions = Counter()
    for p in pairs:                        # p: one aligned pair
        u = by_anchor.get(p["anchor"])      # u: that pair's scanned unit
        a = truth.get(p["slug"])            # a: that pair's truth object
        if not u or not a:
            continue
        declared = u.get("family_declared", "")
        if declared:
            fam_n += 1
            # plain equality: in the product flow the declared vocabulary IS
            # the truth's kind set, so no optimal mapping is needed
            if declared == a.get("kind"):
                fam_ok += 1
            else:
                confusions[(a.get("kind"), declared)] += 1   # tally this truth-kind/declared mismatch
        got = ROLE_TO_OTYPE.get(u.get("role", ""))
        if got and a.get("otype") in ("prototype", "instance"):
            oty_n += 1
            if got == a["otype"]:   # the mapped role matches the truth's own otype
                oty_ok += 1
            else:
                oty_confusions[(a["otype"], got)] += 1   # tally this truth-otype/mapped-role mismatch
    return {
        "n": len(pairs),
        "family_n": fam_n,
        "family_agreement_pct": round(100 * fam_ok / fam_n, 1) if fam_n else 0.0,   # pct matched, or 0
        # t, d, n: the truth kind, the declared family it was confused with, and the count
        "family_confusions": [{"truth": t, "declared": d, "n": n}
                              for (t, d), n in confusions.most_common()],
        "otype_n": oty_n,
        "otype_accuracy_pct": round(100 * oty_ok / oty_n, 1) if oty_n else 0.0,   # pct matched, or 0
        # t, g, n: the truth otype, the otype it was confused with (got), and the count
        "otype_confusions": [{"truth": t, "got": g, "n": n}
                             for (t, g), n in oty_confusions.most_common()],
    }
