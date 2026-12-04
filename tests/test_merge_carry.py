"""Merge status rides a delta re-scan like rulings do.

Rulings carry (ratified_map.json, anchor-keyed), and merge state carries
the same way: map/merged_map.json per run, matched across scans by MEMBER
ANCHOR SET (never rank, never id), so a merged cluster never resurfaces in a
delta scan as merely "ruled". Three honest states — built (change set exists, sites still duplicated: e.g. the JSP
merges awaiting deploy), landed (the sites no longer cluster:
the merge is in the scanned code), regressed (landed once, duplicated again
— never silently 'ruled', never silently still-'merged').
"""
import json

from ambitgraph.cli import _carry_merges_from_baseline, _write_merged_map
from ambitgraph.merge import carry_merges, merge_record
from ambitgraph.shell import audit_findings


def m(anchor):
    return {"anchor": anchor, "file": anchor.split("::")[0], "line": 1,
            "drift": 0.0}


def cluster(cid, anchors):
    return {"id": cid, "size": len(anchors), "medoid": anchors[0],
            "members": [m(a) for a in anchors],
            "mean_similarity": 0.9, "mean_drift": 0.1}


A, B = "inc/cache.jsp::cacheGet", "web/cache.jsp::cacheGet"


def test_merge_record_is_anchor_keyed_and_built():
    rec = merge_record(cluster("dup019", [B, A]), "run-a")
    assert rec["cluster_id"] == "dup019"
    assert rec["member_anchors"] == sorted([A, B])   # sorted, deterministic
    assert rec["status"] == "built"
    assert rec["from"] == "run-a"


def test_carry_landed_when_sites_no_longer_cluster():
    base = {"clusters": [merge_record(cluster("dup001", [A, B]), "run-b")]}
    cur = {"clusters": [cluster("dup002", ["p.py::g", "q.py::g"])]}
    [rec] = carry_merges(base, cur, "run-b")["clusters"]
    assert rec["status"] == "landed"
    assert rec["from"] == "run-b"


def test_carry_built_matches_by_anchor_set_never_by_id():
    # a built merge: dup019's change set is BUILT but not landed, and
    # the delta renamed the cluster dup008 — carry must match on members and
    # say so, not cry regression and not lose the record
    base = {"clusters": [merge_record(cluster("dup019", [A, B]), "run-a")]}
    cur = {"clusters": [cluster("dup008", [A, B])]}
    [rec] = carry_merges(base, cur, "run-a")["clusters"]
    assert rec["status"] == "built"                  # awaiting landing
    assert rec["current_cluster_id"] == "dup008"
    assert rec["cluster_id"] == "dup019"             # provenance kept


def test_carry_regressed_only_after_landed():
    landed = dict(merge_record(cluster("dup001", [A, B]), "run-b"),
                  status="landed")
    cur = {"clusters": [cluster("dup003", [A, B])]}
    [rec] = carry_merges({"clusters": [landed]}, cur, "run-b")["clusters"]
    assert rec["status"] == "regressed"


def test_audit_findings_surface_carry_status_not_ruled():
    # without carry this shape would read "ruled"
    run = {"duplication": {"clusters": [cluster("dup008", [A, B])]},
           "ratified": {"units": [{"anchor": A, "status": "ratified"},
                                  {"anchor": B, "status": "ratified"}]},
           "merged_clusters": [],
           "merge_carry": [{"cluster_id": "dup019",
                            "member_anchors": sorted([A, B]),
                            "status": "built",
                            "current_cluster_id": "dup008",
                            "from": "run-a"}]}
    [f] = audit_findings(run)
    assert f["status"] == "merge-built"

    run["merge_carry"][0]["status"] = "regressed"
    [f] = audit_findings(run)
    assert f["status"] == "merge-regressed"


def test_write_merged_map_appends_and_replaces_by_anchor_set(tmp_path):
    scan = tmp_path / "run-x"
    scan.mkdir()
    _write_merged_map(scan, cluster("dup001", [A, B]))
    _write_merged_map(scan, cluster("dup002", ["p.py::g", "q.py::g"]))
    _write_merged_map(scan, cluster("dup001", [A, B]))    # re-merge: replace
    data = json.loads((scan / "map" / "merged_map.json")
                      .read_text(encoding="utf-8"))
    assert len(data["clusters"]) == 2
    assert {r["cluster_id"] for r in data["clusters"]} == {"dup001", "dup002"}


def test_scan_completion_carries_merges_even_from_a_legacy_baseline(tmp_path):
    # a baseline that predates merged_map.json carries anyway: its merge-*
    # marker dirs + duplication.json derive the records mechanically
    base = tmp_path / "run-a"
    (base / "results").mkdir(parents=True)
    (base / "merge-dup019").mkdir()
    (base / "merge-dup019" / "merge-report.html").write_text(
        "<html>", encoding="utf-8")
    (base / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [cluster("dup019", [A, B])]}),
        encoding="utf-8")

    delta = tmp_path / "run-a-delta"
    (delta / "results").mkdir(parents=True)
    (delta / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [cluster("dup008", [A, B])]}),
        encoding="utf-8")

    _carry_merges_from_baseline(delta, base)
    data = json.loads((delta / "map" / "merged_map.json")
                      .read_text(encoding="utf-8"))
    [rec] = data["clusters"]
    assert rec["cluster_id"] == "dup019"
    assert rec["status"] == "built"
    assert rec["current_cluster_id"] == "dup008"
    assert rec["from"] == "run-a"


def test_carry_out_of_view_when_sites_not_in_the_scan():
    # a narrowed scan scope must never read as "landed": absence of the
    # sites from the scan's UNITS is not evidence the merge is in the code
    base = {"clusters": [merge_record(cluster("dup001", [A, B]), "run-b")]}
    cur = {"clusters": []}
    [rec] = carry_merges(base, cur, "run-b",
                         current_anchors={"other.py::x"})["clusters"]
    assert rec["status"] == "out-of-view"
    # with the sites present as units and no longer clustering: landed
    [rec] = carry_merges(base, cur, "run-b",
                         current_anchors={A, B})["clusters"]
    assert rec["status"] == "landed"


def test_legacy_derivation_skips_phantom_merges(tmp_path):
    # a merge dir can point at a same-site PHANTOM cluster (a merge of one
    # site with itself) — that was never duplication, so it must never
    # carry as a merge record
    from ambitgraph.cli import _legacy_merged_map
    base = tmp_path / "run-a"
    (base / "results").mkdir(parents=True)
    for cid in ("dup016", "dup019"):
        (base / f"merge-{cid}").mkdir()
        (base / f"merge-{cid}" / "merge-report.html").write_text(
            "<html>", encoding="utf-8")
    phantom = {"id": "dup016", "size": 2, "medoid": "p.jsp::f",
               "mean_similarity": 1.0, "mean_drift": 0.0,
               "members": [
                   {"anchor": "p.jsp::f", "file": "p.jsp", "line": 4,
                    "drift": 0.0},
                   {"anchor": "p.jsp::f desc", "file": "p.jsp", "line": 4,
                    "drift": 0.0}]}
    (base / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [phantom, cluster("dup019", [A, B])]}),
        encoding="utf-8")
    recs = _legacy_merged_map(base)["clusters"]
    assert [r["cluster_id"] for r in recs] == ["dup019"]


def test_accept_all_never_reoffers_a_built_merge(tmp_path):
    # _accepted_findings builds its run dict with merge_carry: without it a
    # carried built (or regressed) merge reads "ruled" there and Accept-All
    # re-offers it as fresh safe-merge work
    from ambitgraph.cli import _accepted_findings
    scan = tmp_path / "run-d"
    (scan / "results").mkdir(parents=True)
    (scan / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [cluster("dup008", [A, B])]}),
        encoding="utf-8")
    (scan / "map").mkdir()
    (scan / "map" / "merged_map.json").write_text(
        json.dumps({"clusters": [{"cluster_id": "dup019",
                                  "member_anchors": sorted([A, B]),
                                  "status": "built",
                                  "current_cluster_id": "dup008",
                                  "from": "run-a"}]}), encoding="utf-8")
    ratified = {"units": [{"anchor": A, "status": "ratified"},
                          {"anchor": B, "status": "ratified"}]}
    assert _accepted_findings(scan, ratified) == []


def test_cli_cockpit_exposes_carried_merge_state(mini_repo, no_git,
                                                 tmp_path, units_fixture):
    # coverage pin: the cockpit entry point must thread merged_map into
    # run["merge_carry"] so a carried merge renders as merge-built, never
    # as merely ruled/open
    from ambitgraph.cli import main
    from test_cli import completed_scan_dir
    scan = completed_scan_dir(mini_repo, tmp_path, units_fixture)
    runs_dir = tmp_path / "allruns"
    runs_dir.mkdir()
    scan.rename(runs_dir / "myrun")
    run_dir = runs_dir / "myrun"
    (run_dir / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [cluster("dup008", [A, B])],
                    "unanchored": [], "too_short": [],
                    "stats": {"units_total": 2, "units_with_snippets": 2,
                              "units_in_clusters": 2, "clusters": 1,
                              "duplication_rate": 1.0}}), encoding="utf-8")
    (run_dir / "map" / "merged_map.json").write_text(
        json.dumps({"clusters": [{"cluster_id": "dup019",
                                  "member_anchors": sorted([A, B]),
                                  "status": "built",
                                  "current_cluster_id": "dup008",
                                  "from": "run-a"}]}), encoding="utf-8")
    assert main(["cockpit", "--runs", str(runs_dir)]) == 0
    html = (runs_dir / "cockpit.html").read_text(encoding="utf-8")
    assert "merge-built" in html


def test_carry_never_clobbers_the_delta_runs_own_merges(tmp_path):
    base = tmp_path / "run-b"
    (base / "map").mkdir(parents=True)
    (base / "map" / "merged_map.json").write_text(
        json.dumps({"clusters": [merge_record(cluster("dup001", [A, B]),
                                              "run-b")]}),
        encoding="utf-8")

    delta = tmp_path / "run-b-delta"
    (delta / "results").mkdir(parents=True)
    (delta / "results" / "duplication.json").write_text(
        json.dumps({"clusters": []}), encoding="utf-8")
    own = cluster("dup050", ["s1.py::h", "s2.py::h"])
    _write_merged_map(delta, own)

    _carry_merges_from_baseline(delta, base)
    data = json.loads((delta / "map" / "merged_map.json")
                      .read_text(encoding="utf-8"))
    by_id = {r["cluster_id"]: r for r in data["clusters"]}
    assert by_id["dup001"]["status"] == "landed"     # carried, sites gone
    assert by_id["dup050"]["status"] == "built"      # own record survives


def test_carry_preserves_provenance_fields_like_landed_receipt():
    # dup019 carries landed_receipt (client commit, deployed tip, who
    # verified it) — the AUDIT EVIDENCE for its landed status. A carry
    # that rebuilds records from a fixed key list silently destroys that
    # provenance on the very next delta. The
    # carry recomputes status; everything else rides verbatim.
    base = {"clusters": [{
        "cluster_id": "dup019",
        "member_anchors": ["a.jsp::x", "b.jsp::x"],
        "status": "landed", "from": "run-a",
        "landed_receipt": {"client_commit": "4be1c7d2",
                           "deployed_tip": "9d03a6f5",
                           "verified_by": "deploy check"}}]}
    out = carry_merges(base, {"clusters": []}, "run-a",
                       current_anchors=["a.jsp::x", "b.jsp::x"])
    rec = out["clusters"][0]
    assert rec["status"] == "landed"
    assert rec["landed_receipt"]["client_commit"] == "4be1c7d2"
