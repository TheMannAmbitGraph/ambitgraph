"""A merge plan may only be cut against the tree its MAP describes.

The planner grows its window from the anchor LINE the scan recorded. When the
files have moved since that scan — the ordinary case, because a codebase
keeps changing — those line numbers point at different code, and the JSP
planner refused with:

    "the copies are not byte-identical at their anchor lines — they have
     drifted apart"

which was FALSE and actively misleading: the two pages had just been made
MORE identical (198 byte-identical lines) by later edits. A reader told its copies "drifted apart" goes hunting for a
divergence that does not exist.

Worse than the message: nothing checked at all. Had the shifted anchor
lines happened to match each other, the tool would have grown a window
over code the map never analyzed and cut it — a mis-anchored merge, a
false-green.

The law these tests enforce: before any merge is planned, every member
file is verified against the sha the scan recorded. A file that moved
stops the merge with the TRUE reason and the remedy. When the scan kept
no manifest to check against, the run says the check could not be made
rather than implying it passed.
"""
import hashlib
import json

import pytest

from ambitgraph.merge import stale_members

CLUSTER = {
    "id": "dup900",
    "size": 2,
    "mean_similarity": 1.0,
    "medoid": "w/a.jsp::h",
    "members": [
        {"anchor": "a.jsp::h", "file": "w/a.jsp", "line": 3},
        {"anchor": "b.jsp::h", "file": "w/b.jsp", "line": 3},
    ],
}


def _sha(raw: bytes, n: int = 12) -> str:
    return hashlib.sha1(raw).hexdigest()[:n]


def _fixture(tmp_path, *, record=True, drift_b=False):
    repo = tmp_path / "repo"
    (repo / "w").mkdir(parents=True)
    a = (repo / "w" / "a.jsp")
    b = (repo / "w" / "b.jsp")
    a.write_bytes(b"one\ntwo\nthree\n")
    b.write_bytes(b"one\ntwo\nthree\n")
    scan = tmp_path / "scan"
    scan.mkdir()
    if record:
        recorded = b"one\ntwo\nOLD\n" if drift_b else b"one\ntwo\nthree\n"
        (scan / "inventory.json").write_text(json.dumps({"manifest": [
            {"path": "w/a.jsp", "bytes": 13, "sha1": _sha(a.read_bytes())},
            {"path": "w/b.jsp", "bytes": len(recorded),
             "sha1": _sha(recorded)},
        ]}), encoding="utf-8")
    return repo, scan


def test_unchanged_members_are_not_stale(tmp_path):
    repo, scan = _fixture(tmp_path)
    assert stale_members(CLUSTER, repo, scan) == []


def test_a_member_that_moved_since_the_scan_is_reported(tmp_path):
    repo, scan = _fixture(tmp_path, drift_b=True)
    stale = stale_members(CLUSTER, repo, scan)
    assert [s["file"] for s in stale] == ["w/b.jsp"]
    # both shas are named — a reader can check the claim themselves
    assert stale[0]["recorded_sha"] != stale[0]["now_sha"]
    assert stale[0]["now_sha"] == _sha((repo / "w" / "b.jsp").read_bytes())


def test_no_manifest_means_unverifiable_never_a_silent_pass(tmp_path):
    # a scan with no inventory (a hand-built or legacy run) cannot prove
    # anything either way; the caller must be able to tell that apart from
    # a clean check, so this is None — not an empty list
    repo, scan = _fixture(tmp_path, record=False)
    assert stale_members(CLUSTER, repo, scan) is None


def test_a_member_absent_from_the_manifest_is_reported(tmp_path):
    repo, scan = _fixture(tmp_path)
    inv = json.loads((scan / "inventory.json").read_text(encoding="utf-8"))
    inv["manifest"] = [e for e in inv["manifest"] if e["path"] != "w/b.jsp"]
    (scan / "inventory.json").write_text(json.dumps(inv), encoding="utf-8")
    stale = stale_members(CLUSTER, repo, scan)
    assert [s["file"] for s in stale] == ["w/b.jsp"]
    assert stale[0]["recorded_sha"] is None


def test_short_recorded_prefix_still_compares(tmp_path):
    # the manifest stores a 12-hex PREFIX; the check must compare like
    # with like rather than declaring every file stale
    repo, scan = _fixture(tmp_path)
    inv = json.loads((scan / "inventory.json").read_text(encoding="utf-8"))
    for e in inv["manifest"]:
        e["sha1"] = e["sha1"][:8]
    (scan / "inventory.json").write_text(json.dumps(inv), encoding="utf-8")
    assert stale_members(CLUSTER, repo, scan) == []


# ── the CLI half: the refusal a human actually reads ────────────────────

def _cli_fixture(tmp_path, drift_b):
    repo, scan = _fixture(tmp_path, drift_b=drift_b)
    (scan / "results").mkdir()
    (scan / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [CLUSTER]}), encoding="utf-8")
    return repo, scan


@pytest.mark.parametrize("drift_b", [True])
def test_cli_refuses_a_stale_map_with_the_true_reason(tmp_path, capsys,
                                                      drift_b):
    from ambitgraph.cli import main
    repo, scan = _cli_fixture(tmp_path, drift_b)
    rc = main(["merge", "--scan", str(scan), "--cluster", "dup900",
               "--repo", str(repo), "--webroot", "w", "--demo"])
    out = capsys.readouterr().out
    assert rc != 0
    assert "changed since the scan" in out, out
    assert "w/b.jsp" in out, out
    # the WRONG diagnosis must never be printed for this condition again
    assert "drifted apart" not in out, out
    # nothing may be recorded for a merge that never happened
    assert not (scan / "map" / "merged_map.json").exists()
    assert not (scan / "merge-dup900" / "change.patch").exists()


def test_cli_says_so_when_the_check_could_not_be_made(tmp_path, capsys):
    # no inventory.json: the run proceeds (legacy and hand-built scans are
    # real) but must never imply the check passed
    from ambitgraph.cli import main
    repo, scan = _fixture(tmp_path, record=False)
    (scan / "results").mkdir()
    (scan / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [CLUSTER]}), encoding="utf-8")
    main(["merge", "--scan", str(scan), "--cluster", "dup900",
          "--repo", str(repo), "--webroot", "w", "--demo"])
    out = capsys.readouterr().out
    assert "could not verify" in out.lower(), out


# ── edge probes: absent, case-varied and unreadable hashes; the successor id

def test_a_recorded_sha_that_is_empty_or_null_never_passes(tmp_path):
    # a gate defeated by an ABSENT value is a vacuous green: `now.
    # startswith("")` is True for every file on earth. No recorded sha
    # means the file cannot be verified, which is not a pass.
    repo, scan = _fixture(tmp_path)
    for missing in ("", None):
        inv = json.loads((scan / "inventory.json").read_text(encoding="utf-8"))
        for e in inv["manifest"]:
            e["sha1"] = missing
        (scan / "inventory.json").write_text(json.dumps(inv), encoding="utf-8")
        stale = stale_members(CLUSTER, repo, scan)
        assert sorted(s["file"] for s in stale) == ["w/a.jsp", "w/b.jsp"], \
            f"sha1={missing!r} slipped through"


def test_hash_comparison_is_case_insensitive(tmp_path):
    # an upper-case manifest sha is the same sha; calling it stale would
    # block a legitimate merge on a formatting difference
    repo, scan = _fixture(tmp_path)
    inv = json.loads((scan / "inventory.json").read_text(encoding="utf-8"))
    for e in inv["manifest"]:
        e["sha1"] = e["sha1"].upper()
    (scan / "inventory.json").write_text(json.dumps(inv), encoding="utf-8")
    assert stale_members(CLUSTER, repo, scan) == []


def test_an_unreadable_member_is_a_finding_not_a_traceback(tmp_path):
    # the never-crash law: a member that cannot be read (a directory in
    # its place, a permission error) is reported, never raised
    repo, scan = _fixture(tmp_path)
    (repo / "w" / "b.jsp").unlink()
    (repo / "w" / "b.jsp").mkdir()
    stale = stale_members(CLUSTER, repo, scan)
    assert [s["file"] for s in stale] == ["w/b.jsp"]
    assert stale[0]["now_sha"] is None


def test_a_merge_record_carries_the_finding_s_earlier_id():
    """The successor tag has to reach a human surface, or it protects
    nobody. The merge record is the
    map's memory of what was built: when the cut lands on a cluster that
    succeeded an earlier number, the record says so, so dup094 → dup130 →
    dup134 reads as one finding instead of three.
    """
    from ambitgraph.merge import merge_record
    cluster = {"id": "dup134", "succeeds": "dup130",
               "members": [{"anchor": "a.jsp::x"}, {"anchor": "b.jsp::x"}]}
    rec = merge_record(cluster, "run-a-delta3")
    assert rec["succeeds"] == "dup130"
    # ...and an ordinary cluster gains no empty field
    plain = merge_record({"id": "dup001", "members": [{"anchor": "a::x"}]}, "r")
    assert "succeeds" not in plain
