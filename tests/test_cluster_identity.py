"""Map honesty across TIME — a cluster keeps its identity across re-scans.

Ids must not be positional (enumerate over the sorted list): then one new
cluster shifts every rank, a delta scan renumbers nearly every cluster, and a
merged cluster's id resurfaces on a different cluster. Humans cite dupNNN as
durable handles in their own records, so the law is: an id, once issued,
follows its finding; a retired id is NEVER
reissued; new clusters mint from a monotonic counter chained through the
baseline. Matching is by member-anchor overlap — never by rank, never by id.
"""
import json
import textwrap

from ambitgraph.config import ScanConfig
from ambitgraph.duplication import assign_cluster_ids, build_duplication


def m(anchor, shingles=None):
    d = {"anchor": anchor, "file": anchor.split("::")[0], "line": 1,
        "drift": 0.0}
    if shingles is not None:
        d["shingles"] = shingles
    return d


def clus(members, medoid=None, shingles=None):
    return {"size": len(members), "medoid": medoid or members[0],
            "members": [m(a, shingles=shingles) for a in members],
            "mean_similarity": 1.0, "mean_drift": 0.0}


# --- the pure matcher -------------------------------------------------------

def test_id_carries_forward_and_new_cluster_mints_fresh():
    base = {"clusters": [dict(clus(["a.py::x", "b.py::x"]), id="dup001")],
            "stats": {"next_cluster_id": 2, "retired_ids": []}}
    # the new scan finds the SAME pair plus a bigger, earlier-sorting cluster
    survivors = clus(["a.py::x", "b.py::x"])
    newcomer = clus(["n1.py::y", "n2.py::y", "n3.py::y"])
    state = assign_cluster_ids([newcomer, survivors], base)
    assert survivors["id"] == "dup001"          # identity follows the finding
    assert newcomer["id"] == "dup002"           # minted, not rank-derived
    assert state["next_cluster_id"] == 3
    assert state["retired_ids"] == []


def test_vanished_cluster_id_is_retired_never_reissued():
    base = {"clusters": [dict(clus(["a.py::x", "b.py::x"]), id="dup001"),
                         dict(clus(["c.py::z", "d.py::z"]), id="dup002")],
            "stats": {"next_cluster_id": 3, "retired_ids": []}}
    survivor = clus(["c.py::z", "d.py::z"])
    fresh = clus(["e.py::q", "f.py::q"])        # zero overlap with dup001
    state = assign_cluster_ids([survivor, fresh], base)
    assert survivor["id"] == "dup002"
    assert fresh["id"] == "dup003"              # NOT the freed dup001
    assert "dup001" in state["retired_ids"]


def test_retired_id_stays_retired_across_a_third_scan():
    base = {"clusters": [dict(clus(["c.py::z", "d.py::z"]), id="dup002")],
            "stats": {"next_cluster_id": 3, "retired_ids": ["dup001"]}}
    survivor = clus(["c.py::z", "d.py::z"])
    fresh = clus(["g.py::r", "h.py::r"])
    state = assign_cluster_ids([survivor, fresh], base)
    assert fresh["id"] == "dup003"
    assert "dup001" in state["retired_ids"]     # the registry chains forward


def test_split_keeps_id_on_larger_overlap_half():
    base = {"clusters": [dict(clus(["a.py::x", "b.py::x", "c.py::x"]),
                              id="dup005")],
            "stats": {"next_cluster_id": 6, "retired_ids": []}}
    big_half = clus(["a.py::x", "b.py::x"])
    small_half = clus(["c.py::x", "d.py::x"])
    state = assign_cluster_ids([big_half, small_half], base)
    assert big_half["id"] == "dup005"
    assert small_half["id"] == "dup006"
    assert small_half["split_from"] == "dup005"
    assert state["retired_ids"] == []           # dup005 lives on


def test_converged_clusters_adopt_one_id_and_retire_the_other():
    base = {"clusters": [dict(clus(["a.py::x", "b.py::x"]), id="dup003"),
                         dict(clus(["c.py::x", "d.py::x"]), id="dup007")],
            "stats": {"next_cluster_id": 8, "retired_ids": []}}
    fused = clus(["a.py::x", "b.py::x", "c.py::x", "d.py::x"])
    state = assign_cluster_ids([fused], base)
    assert fused["id"] == "dup003"              # equal overlap: smaller id wins
    assert sorted(fused["merged_from"]) == ["dup003", "dup007"]
    assert "dup007" in state["retired_ids"]


def test_match_is_by_members_never_by_rank():
    # a baseline and its re-scan: identical member sets must keep
    # their ids even when every rank shifts
    base = {"clusters": [dict(clus(["f1.py::s", "f2.py::s", "f3.py::s"]),
                              id="dup001"),
                         dict(clus(["r1.py::b", "r2.py::b"]), id="dup055")],
            "stats": {"next_cluster_id": 72, "retired_ids": []}}
    pair = clus(["r1.py::b", "r2.py::b"])
    trio = clus(["f1.py::s", "f2.py::s", "f3.py::s"])
    newcomer = clus(["w1.py::n", "w2.py::n", "w3.py::n", "w4.py::n"])
    assign_cluster_ids([newcomer, trio, pair], base)
    assert trio["id"] == "dup001"
    assert pair["id"] == "dup055"
    assert newcomer["id"] == "dup072"


# --- through build_duplication on real little repos -------------------------

FN = textwrap.dedent("""\
    def render_invoice(rows, customer):
        total = 0
        html = ['<table class="invoice">']
        for row in rows:
            total += row.amount * row.qty
            html.append(f'<tr><td>{row.name}</td><td>{row.amount}</td></tr>')
        html.append(f'<tr class="total"><td>Total</td><td>{total}</td></tr>')
        html.append('</table>')
        return ''.join(html)
    """)

OTHER = textwrap.dedent("""\
    def send_alert(channel, event):
        payload = {'kind': event.kind, 'level': event.level}
        body = json.dumps(payload, sort_keys=True)
        for target in channel.targets:
            target.deliver(body, retry=3, timeout=10)
        channel.log.append(('sent', event.kind, len(channel.targets)))
        return len(channel.targets)
    """)


def unit(file, hook):
    return {"anchor": f"{file}::{hook}", "file": file, "hook": hook}


def test_build_duplication_keeps_ids_across_a_delta(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "one.py").write_text(FN, encoding="utf-8")
    (repo / "two.py").write_text(FN, encoding="utf-8")
    units = [unit("one.py", "render_invoice"), unit("two.py", "render_invoice")]
    baseline = build_duplication(repo, units, ScanConfig())
    assert [c["id"] for c in baseline["clusters"]] == ["dup001"]

    # the "delta": a NEW 3-copy cluster that sorts ahead of the old pair
    for name in ("a1.py", "a2.py", "a3.py"):
        (repo / name).write_text(OTHER, encoding="utf-8")
    units2 = units + [unit(n, "send_alert") for n in ("a1.py", "a2.py", "a3.py")]
    dup2 = build_duplication(repo, units2, ScanConfig(), baseline_dup=baseline)

    by_medoid_file = {c["members"][0]["file"]: c["id"] for c in dup2["clusters"]}
    assert by_medoid_file["one.py"] == "dup001"       # survived renumbering
    assert by_medoid_file["a1.py"] == "dup002"        # minted
    assert dup2["stats"]["next_cluster_id"] == 3
    assert dup2["stats"]["retired_ids"] == []
    # display order stays size-sorted; ids do not encode rank
    assert dup2["clusters"][0]["id"] == "dup002"


def test_pipeline_carries_ids_even_from_a_mid_flight_baseline(tmp_path,
                                                              no_git):
    # Gating the id carry on delta_info breaks it: delta_info requires the
    # baseline's LLM stages (cluster.json + roles.json), so a baseline
    # paused at 'awaiting cluster' (the ordinary in-flight state of every
    # scan) silently renumbers every id. The carry depends
    # ONLY on the baseline's duplication.json and must fire whenever a
    # baseline is given.
    from ambitgraph.pipeline import advance

    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "one.py").write_text(FN, encoding="utf-8")
    (repo / "two.py").write_text(FN, encoding="utf-8")
    cfg = ScanConfig()
    units = [unit("one.py", "render_invoice"),
             unit("two.py", "render_invoice")]

    base_out = tmp_path / "base"
    r = advance(repo, cfg, base_out)
    assert r["status"] == "awaiting" and r["stage"] == "extract"
    (base_out / "results" / "extract.json").write_text(
        json.dumps({"units": units, "uncovered": []}), encoding="utf-8")
    r = advance(repo, cfg, base_out)
    assert r["status"] == "awaiting" and r["stage"] == "cluster"  # mid-flight
    base_dup = json.loads((base_out / "results" / "duplication.json")
                          .read_text(encoding="utf-8"))
    assert [c["id"] for c in base_dup["clusters"]] == ["dup001"]

    for name in ("a1.py", "a2.py", "a3.py"):
        (repo / name).write_text(OTHER, encoding="utf-8")
    units2 = units + [unit(n, "send_alert")
                      for n in ("a1.py", "a2.py", "a3.py")]
    delta_out = tmp_path / "delta"
    r = advance(repo, cfg, delta_out, baseline=base_out)
    assert r["status"] == "awaiting" and r["stage"] == "extract"
    (delta_out / "results" / "extract.json").write_text(
        json.dumps({"units": units2, "uncovered": []}), encoding="utf-8")
    advance(repo, cfg, delta_out, baseline=base_out)

    dup2 = json.loads((delta_out / "results" / "duplication.json")
                      .read_text(encoding="utf-8"))
    by_file = {c["members"][0]["file"]: c["id"] for c in dup2["clusters"]}
    assert by_file["one.py"] == "dup001"      # carried despite mid-flight base
    assert by_file["a1.py"] == "dup002"       # newcomer minted, no rank theft


def test_build_duplication_cold_scan_unchanged(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "one.py").write_text(FN, encoding="utf-8")
    (repo / "two.py").write_text(FN, encoding="utf-8")
    units = [unit("one.py", "render_invoice"), unit("two.py", "render_invoice")]
    out = build_duplication(repo, units, ScanConfig())
    assert [c["id"] for c in out["clusters"]] == ["dup001"]
    assert out["stats"]["next_cluster_id"] == 2
    assert out["stats"]["retired_ids"] == []


# --- a finding survives a REFACTOR -------------------------------------
#
# Identity carries by member ANCHOR. When the customer refactors the very
# code a cluster describes — hoisting helpers, renaming the unit — every
# anchor changes, so the baseline cluster retires and its successor mints a
# brand-new number with nothing linking them.
#
# A finding can be renumbered more than once this way: a hoist of its
# helpers, then a relocation of a marker, gives it three numbers in turn,
# and records citing different numbers lose the thread.
# The id must NOT be reused (a decision recorded against the old anchors does
# not cover new code), but the thread must be recoverable — so the successor
# records it.

def test_a_refactored_cluster_names_the_id_it_succeeds():
    # A file-set match alone is not evidence: it would link two unrelated
    # units of the same two files as one succeeding the other -- so the
    # members here also carry matching `shingles`,
    # keeping this a genuine positive: same content,
    # hoisted anchors. The evidence gate itself is pinned in
    # test_succession_evidence.py.
    base = {"clusters": [dict(clus(["a.jsp::old-anchor", "b.jsp::old-anchor"],
                                   shingles=[1, 2, 3, 4, 5]),
                              id="dup130")],
            "stats": {"next_cluster_id": 131, "retired_ids": []}}
    # same two FILES, entirely new anchors: the client hoisted the block
    successor = clus(["a.jsp::new-anchor", "b.jsp::new-anchor"],
                     shingles=[1, 2, 3, 4, 5])
    state = assign_cluster_ids([successor], base)
    assert successor["id"] == "dup131", "a changed unit must NOT reuse the id"
    assert successor.get("succeeds") == "dup130"
    assert successor["succeeds_evidence"]["method"] == "shingle-jaccard"
    assert "dup130" in state["retired_ids"]


def test_succession_needs_the_whole_file_set_not_a_subset():
    base = {"clusters": [dict(clus(["a.jsp::x", "b.jsp::x", "c.jsp::x"]),
                              id="dup050")],
            "stats": {"next_cluster_id": 51, "retired_ids": []}}
    two_of_three = clus(["a.jsp::y", "b.jsp::y"])
    assign_cluster_ids([two_of_three], base)
    assert "succeeds" not in two_of_three, \
        "a different file set is a different finding, not a successor"


def test_ambiguous_succession_is_left_unclaimed(tmp_path=None):
    # two retired clusters over the SAME files: naming either would be a
    # guess, and a guessed provenance is worse than none. Every side here
    # carries MATCHING `shingles`: with an unsigned baseline this test
    # would pass for the wrong reason -- _succession_evidence's
    # honest-absence refusal fires before the uniqueness check at
    # len(same) == 1 ever runs, so a mutated `>= 1` would still leave the
    # whole suite green. Signed members on
    # both baseline clusters AND the successor mean the evidence gate
    # would happily mint if reached -- so this test exercises
    # the ambiguity guard itself.
    base = {"clusters": [
        dict(clus(["a.jsp::x1", "b.jsp::x1"], shingles=[1, 2, 3, 4, 5]),
             id="dup010"),
        dict(clus(["a.jsp::x2", "b.jsp::x2"], shingles=[1, 2, 3, 4, 5]),
             id="dup011"),
    ], "stats": {"next_cluster_id": 12, "retired_ids": []}}
    successor = clus(["a.jsp::z", "b.jsp::z"], shingles=[1, 2, 3, 4, 5])
    assign_cluster_ids([successor], base)
    assert "succeeds" not in successor


def test_an_anchor_overlap_still_wins_and_carries_the_id():
    # the ordinary case must be untouched: partial anchor overlap is a
    # MATCH (id carries), never a succession
    base = {"clusters": [dict(clus(["a.jsp::x", "b.jsp::x"]), id="dup020")],
            "stats": {"next_cluster_id": 21, "retired_ids": []}}
    same = clus(["a.jsp::x", "b.jsp::x"])
    assign_cluster_ids([same], base)
    assert same["id"] == "dup020"
    assert "succeeds" not in same
