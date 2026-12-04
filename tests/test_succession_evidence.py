"""The `succeeds` evidence gate.

An exact file-set match with ZERO anchor overlap is not a statement about
the scanned code, so `assign_cluster_ids` must not mint `succeeds` on it
alone: a pair of type aliases would otherwise be linked to a pair of setup
functions purely because both pairs live in the same two files. Same two
files, unrelated units, linked anyway. The gate requires member-level
content evidence -- overlapping shingle fingerprints, exact-Jaccard, per
file -- before a `succeeds` link is minted. A baseline with no member
signatures (an artifact recorded without them) carries no evidence and
mints nothing: silently correct, never a retro-guess.
"""
import json
from pathlib import Path

from ambitgraph.config import ScanConfig
from ambitgraph.duplication import (
    assign_cluster_ids, build_duplication, jaccard, shingles, tokenize,
)


# ===========================================================================
# the false link of a file-set match, replayed from two duplication records
# ===========================================================================

#: two duplication records of an invented scanned tree, in the artifact's own
#: shape: an unsigned baseline whose pair of setup functions lives in
#: plugins/meter/gauge.py + dial.py, and a later scan whose pair of type
#: aliases lives in the same two files and was recorded with a succeeds link
FALSE_LINK = Path(__file__).resolve().parent / "fixtures" / "succession_false_link"
METER_FILES = {"plugins/meter/gauge.py", "plugins/meter/dial.py"}


def test_a_file_set_match_with_no_shared_unit_never_mints_against_an_unsigned_baseline():
    """The false link: baseline_dup.json (a baseline with no member
    signatures, as every artifact written before the `shingles` field
    was) paired against fresh_dup.json's clustered members. Without the
    evidence gate the fresh alias pair succeeds the baseline's setup pair
    on a file-set match alone -- the record carries exactly that link --
    though the two pairs are unrelated units of the same two files. The
    evidence gate must refuse it.

    Steps: prove the fixture has the shape the gate exists for (an
    unsigned baseline, a signed fresh side, one baseline cluster over the
    two files, no anchor shared with the fresh pair); strip the record's
    own provenance tags; rerun the assignment; the alias pair must mint a
    fresh id and claim no succession."""
    old = json.loads((FALSE_LINK / "baseline_dup.json").read_text(encoding="utf-8"))
    new = json.loads((FALSE_LINK / "fresh_dup.json").read_text(encoding="utf-8"))
    assert not any("shingles" in mm for c in old["clusters"] for mm in c["members"]), \
        "baseline_dup.json predates member signatures -- an unsigned baseline is the point"
    assert all(mm.get("shingles") for c in new["clusters"] for mm in c["members"]), \
        "every fresh member is signed, so only the baseline can refuse"
    same_files = [c for c in old["clusters"]
                  if {mm["file"] for mm in c["members"]} == METER_FILES]
    assert len(same_files) == 1, "exactly one baseline cluster over the two files"
    recorded = [c for c in new["clusters"]
                if {mm["file"] for mm in c["members"]} == METER_FILES]
    assert len(recorded) == 1 and recorded[0].get("succeeds") == same_files[0]["id"], \
        "the record holds the false link this test replays"
    assert not ({mm["anchor"] for mm in recorded[0]["members"]}
                & {mm["anchor"] for mm in same_files[0]["members"]}), \
        "the two pairs share no anchor -- only their files match"

    # re-run the id/succession assignment fresh, as pipeline.py does on
    # every re-scan -- strip the prior run's own provenance tags first so
    # this measures assign_cluster_ids itself, not a hand-edited artifact
    fresh = []
    for c in new["clusters"]:
        c2 = {k: v for k, v in c.items()
             if k not in ("id", "succeeds", "succeeds_evidence",
                          "split_from", "merged_from")}
        c2["members"] = [dict(mm) for mm in c["members"]]
        fresh.append(c2)

    state = assign_cluster_ids(fresh, baseline_dup=old)

    meter = [c for c in fresh
             if {mm["file"] for mm in c["members"]} == METER_FILES]
    assert len(meter) == 1, "the alias pair must still be present"
    assert meter[0]["id"] not in {c["id"] for c in old["clusters"]}, \
        "the alias pair shares no anchor with the baseline, so it mints a fresh id"
    assert same_files[0]["id"] in state["retired_ids"]
    assert "succeeds" not in meter[0], (
        "an unsigned baseline must never mint a succession link -- "
        "silently correct, not a guess")


# ===========================================================================
# synthetic fixtures: true-positive mints WITH full evidence,
# near-miss refuses, and the zero-anchor-overlap + whole-file-set
# preconditions gate entry even when content similarity is high.
# ===========================================================================

OLD_TEXT = (
    "def hoisted_helper(x, y, z):\n"
    "    total = x + y + z\n"
    "    subtotal = x * y\n"
    "    result = total + subtotal\n"
    "    return result\n"
)
# a genuine near-duplicate: renamed, same shape -- the true-positive case
NEW_TEXT_MATCH = (
    "def hoisted_helper_v2(x, y, z):\n"
    "    total = x + y + z\n"
    "    subtotal = x * y\n"
    "    result = total + subtotal\n"
    "    return result\n"
)
# same rename, different arithmetic -- the near-miss case
NEW_TEXT_NEAR_MISS = (
    "def hoisted_helper_v2(x, y, z):\n"
    "    total = x + y + z\n"
    "    subtotal = x * y\n"
    "    result = total - subtotal\n"
    "    return result\n"
)


def _sig(text, k=5):
    return sorted(shingles(tokenize(text), k))


def m(anchor, shingles_text=None, file=None):
    d = {"anchor": anchor, "file": file or anchor.split("::")[0], "line": 1,
        "drift": 0.0}
    if shingles_text is not None:
        d["shingles"] = _sig(shingles_text)
    return d


def clus(members, medoid=None):
    return {"size": len(members), "medoid": medoid or members[0]["anchor"],
            "members": members, "mean_similarity": 1.0, "mean_drift": 0.0}


def _base_dup130():
    return {"clusters": [dict(clus([
        m("a.py::old_hook", shingles_text=OLD_TEXT),
        m("b.py::old_hook", shingles_text=OLD_TEXT),
    ]), id="dup130")], "stats": {"next_cluster_id": 131, "retired_ids": []}}


def test_true_positive_mints_succeeds_with_full_evidence_payload():
    expected_sim = jaccard(set(_sig(OLD_TEXT)), set(_sig(NEW_TEXT_MATCH)))
    assert expected_sim >= 0.7, "fixture sanity: this must BE a true positive"

    base = _base_dup130()
    successor = clus([m("a.py::new_hook", shingles_text=NEW_TEXT_MATCH),
                      m("b.py::new_hook", shingles_text=NEW_TEXT_MATCH)])
    state = assign_cluster_ids([successor], base)

    assert successor["id"] == "dup131"
    assert successor["succeeds"] == "dup130"
    ev = successor["succeeds_evidence"]
    assert ev["method"] == "shingle-jaccard"
    assert ev["threshold"] == 0.7
    assert {p["new_anchor"] for p in ev["pairs"]} == {"a.py::new_hook",
                                                       "b.py::new_hook"}
    assert {p["old_anchor"] for p in ev["pairs"]} == {"a.py::old_hook",
                                                       "b.py::old_hook"}
    assert all(p["similarity"] >= 0.7 for p in ev["pairs"])
    assert "dup130" in state["retired_ids"]


def test_near_miss_just_under_threshold_refuses_to_mint():
    sim = jaccard(set(_sig(OLD_TEXT)), set(_sig(NEW_TEXT_NEAR_MISS)))
    assert sim < 0.7, "fixture sanity: this must BE a near-miss"

    base = _base_dup130()
    successor = clus([m("a.py::new_hook", shingles_text=NEW_TEXT_NEAR_MISS),
                      m("b.py::new_hook", shingles_text=NEW_TEXT_NEAR_MISS)])
    state = assign_cluster_ids([successor], base)

    assert successor["id"] == "dup131"        # still mints a fresh id...
    assert "succeeds" not in successor         # ...but claims no provenance
    assert "succeeds_evidence" not in successor
    assert "dup130" in state["retired_ids"]    # retirement is unaffected


def test_partial_file_set_never_reaches_the_evidence_gate():
    """A case failing the file-set preconditions (here: a SUBSET of the
    baseline's file set) must never reach the gate -- not even when the
    two matching files are content-identical, which would otherwise clear
    any similarity threshold trivially."""
    base = {"clusters": [dict(clus([
        m("a.py::x", shingles_text=OLD_TEXT),
        m("b.py::x", shingles_text=OLD_TEXT),
        m("c.py::x", shingles_text=OLD_TEXT),
    ]), id="dup050")], "stats": {"next_cluster_id": 51, "retired_ids": []}}
    two_of_three = clus([m("a.py::y", shingles_text=OLD_TEXT),
                         m("b.py::y", shingles_text=OLD_TEXT)])
    assign_cluster_ids([two_of_three], base)
    assert "succeeds" not in two_of_three, \
        "a different file set is a different finding, not a successor"


def test_zero_threshold_never_mints_against_an_unsigned_baseline():
    """The gate's own stated invariant -- "an unsigned baseline always
    refuses" -- holds even at dup_threshold == 0.0, where jaccard() of
    an unsigned member (no `shingles`) is always 0.0 and a naive
    `0.0 < 0.0` refusal check would be False, letting a zero threshold
    through. ScanConfig.clamp() permits 0.0 directly and maps every
    NEGATIVE threshold onto it too, so this is reachable from ordinary
    config, not just a hand-built call."""
    base = {"clusters": [dict(clus([
        m("a.py::old_hook"),                        # unsigned
        m("b.py::old_hook"),                        # unsigned
    ]), id="dup130")], "stats": {"next_cluster_id": 131, "retired_ids": []}}
    successor = clus([m("a.py::new_hook", shingles_text=NEW_TEXT_MATCH),
                      m("b.py::new_hook", shingles_text=NEW_TEXT_MATCH)])
    assign_cluster_ids([successor], base, dup_threshold=0.0)
    assert "succeeds" not in successor, (
        "threshold 0.0 must not waive the unsigned-baseline refusal")


def test_unsigned_baseline_member_blocks_the_mint_even_with_signed_fresh_side():
    """The honest-absence law, unit-level: ONE baseline member missing its
    `shingles` (a legacy artifact, or a baseline mid-migration) is enough
    to refuse the whole succession -- a partial guess is still a guess."""
    base = {"clusters": [dict(clus([
        m("a.py::old_hook", shingles_text=OLD_TEXT),
        m("b.py::old_hook"),                       # no shingles -- unsigned
    ]), id="dup130")], "stats": {"next_cluster_id": 131, "retired_ids": []}}
    successor = clus([m("a.py::new_hook", shingles_text=NEW_TEXT_MATCH),
                      m("b.py::new_hook", shingles_text=NEW_TEXT_MATCH)])
    assign_cluster_ids([successor], base)
    assert "succeeds" not in successor


# ===========================================================================
# member signatures persisted only on cluster members; reconcile_stats
# arithmetic still holds; artifact size delta measured and stated.
# ===========================================================================

def _dup_unit(file, hook):
    return {"anchor": f"{file}::{hook}", "file": file, "hook": hook}


def test_shingles_persist_only_on_clustered_members(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "one.py").write_text(OLD_TEXT, encoding="utf-8")
    (repo / "two.py").write_text(OLD_TEXT, encoding="utf-8")
    (repo / "three.py").write_text(
        "class Distinct:\n    def m(self):\n        return 42\n",
        encoding="utf-8")
    units = [_dup_unit("one.py", "hoisted_helper"),
            _dup_unit("two.py", "hoisted_helper"),
            _dup_unit("three.py", "Distinct")]
    out = build_duplication(repo, units, ScanConfig())
    assert len(out["clusters"]) == 1
    for mm in out["clusters"][0]["members"]:
        assert "shingles" in mm
        assert mm["shingles"] == sorted(set(mm["shingles"]))  # sorted, deduped
        assert all(isinstance(x, int) for x in mm["shingles"])
    # the non-clustering unit never becomes a member dict anywhere, so it
    # can never carry a shingles field either
    assert out["unanchored"] == [] and out["too_short"] == []
    assert out["same_site"] == []


def test_reconcile_stats_arithmetic_is_unaffected_by_new_stat_fields(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "one.py").write_text(OLD_TEXT, encoding="utf-8")
    (repo / "two.py").write_text(OLD_TEXT, encoding="utf-8")
    units = [_dup_unit("one.py", "hoisted_helper"),
            _dup_unit("two.py", "hoisted_helper")]
    out = build_duplication(repo, units, ScanConfig())   # raises if it fails to reconcile
    s = out["stats"]
    parts = (s["units_with_snippets"] + len(out["unanchored"])
            + len(out["too_short"]) + len(out["same_site"]))
    assert s["units_total"] == parts
    assert "engine_fingerprint" in s              # the fingerprint rides ALONGSIDE it


def test_shingle_field_size_delta_is_measured_and_stated(tmp_path):
    """Page-weight precedent: test_shell_succession.py's
    test_succession_costs_a_declared_sliver_of_the_page (7.37% at the
    pathological six-run shape, re-measured in its own docstring rather
    than assumed). shingles are ints (crc32 hashes) on CLUSTERED members
    only -- the minority of units in a real scan -- but the per-member
    list itself is verbose (dozens of ~10-digit ints per snippet), so on a
    SMALL duplication.json the delta is a large fraction of a small
    denominator: measured here at a 20-member cluster (one real function,
    duplicated across 20 files, `dup_window` default) as ~184% (9,409
    bytes with shingles vs 3,309 without).

    The ratio does not shrink as a real scan's member count grows
    relative to it. On a real corpus (the ambitgraph package itself: 32
    files, 672 units, 3 clusters, 7 clustered members, real snippets,
    default ScanConfig) the ratio is ~171% (2,604 bytes without
    shingles -> 7,056 with), and projected onto a real 39-member run it
    comes to ~158%. Shingle
    bytes scale with clustered-member count exactly as the rest of the
    members block does, so the ratio stays in the same ~150-190% band
    regardless of scan size. The
    ABSOLUTE cost is what actually matters and is acceptable (that run's
    duplication.json: 47,625 bytes -> ~125KB with shingles; no surface
    renders them -- report.py/cockpit.py/shell.py read only
    distinct_sites, codelib.py reads only file/line). Stated here so the
    next reader re-measures instead of trusting this comment; the
    assertion below is a sanity ceiling against a real regression (e.g.
    shingles silently duplicated per member), not a budget."""
    repo = tmp_path / "repo"
    repo.mkdir()
    for i in range(20):
        (repo / f"f{i}.py").write_text(OLD_TEXT, encoding="utf-8")
    units = [_dup_unit(f"f{i}.py", "hoisted_helper") for i in range(20)]
    out = build_duplication(repo, units, ScanConfig())
    with_shingles = json.dumps(out)
    stripped = json.loads(with_shingles)
    for c in stripped["clusters"]:
        for mm in c["members"]:
            mm.pop("shingles", None)
    without_shingles = json.dumps(stripped)
    delta = len(with_shingles) - len(without_shingles)
    pct = delta / len(without_shingles) * 100
    assert delta > 0, "shingles must actually add measurable bytes"
    assert pct < 300, (f"shingles add {pct:.1f}% to this artifact -- "
                       "re-measure before shipping, this is well outside "
                       "the ~150-190% band measured at fixture- and "
                       "real-corpus time; a genuine regression (e.g. "
                       "shingles duplicated per member) would blow this")
