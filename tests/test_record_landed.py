"""`ambit record-landed` — stamp a landed receipt onto a BUILT merge record.

Hand-editing map/merged_map.json to record a deploy is how a false success
record gets made. This is the deterministic replacement: resolve an operator-named
cluster id to exactly one BUILT record — identity is its MEMBER-ANCHOR SET,
never the cluster id alone (ids renumber across legacy artifacts, merge.py's
own law) — and stamp landed_receipt = {client_commit, deployed_tip,
verified_by, [note]} in the receipt shape, deterministically, touching nothing
else in the file.

Two layers, matching this codebase's split: pure resolve/stamp logic lives in
merge.py (test directly, like test_merge_carry.py does for carry_merges);
the CLI is a thin file-read/refuse/write/print wrapper (test through
ambitgraph.cli.main, like test_merge.py's test_cli_merge_* tests do).
"""
import json

import pytest

from ambitgraph.merge import record_landed, stamp_landed_receipt


A = "webapp/pages/roster-sync.jsp::flow"
B = "webapp/roster-sync.jsp::flow"

BUILT = {"cluster_id": "dup134", "member_anchors": sorted([A, B]),
         "status": "built", "from": "run-a-delta3"}

C = "webapp/WEB-INF/entity-cache.jsp::cache"
D = "webapp/WEB-INF/cache/entity-cache.jsp::cache"

CONTROL_WITH_RECEIPT = {
    "cluster_id": "dup019", "member_anchors": sorted([C, D]),
    "from": "run-a",
    "landed_receipt": {"client_commit": "1a2b3c4d",
                        "deployed_tip": "5e6f7a8b",
                        "verified_by": "release desk (commit match)"},
    "status": "out-of-view"}

RECEIPT = {"client_commit": "aa11bb22", "deployed_tip": "cc33dd44",
          "verified_by": "release desk, commit match + smoke"}


def _map(*records):
    return {"clusters": [dict(r) for r in records]}


# ── pure stamping shape (merge.stamp_landed_receipt) ───────────────────────

def test_stamp_landed_receipt_matches_the_dup019_key_order():
    stamped = stamp_landed_receipt(BUILT, RECEIPT)
    assert list(stamped.keys()) == \
        ["cluster_id", "member_anchors", "from", "landed_receipt", "status"]
    assert stamped["status"] == "built"        # stamping never changes status
    assert stamped["landed_receipt"] == RECEIPT


def test_stamp_landed_receipt_inserts_note_before_status():
    stamped = stamp_landed_receipt(BUILT, RECEIPT, note="deployed with the evening build")
    assert list(stamped.keys()) == [
        "cluster_id", "member_anchors", "from", "landed_receipt", "note",
        "status"]
    assert stamped["note"] == "deployed with the evening build"


def test_stamp_landed_receipt_does_not_mutate_the_input():
    original = dict(BUILT)
    stamp_landed_receipt(BUILT, RECEIPT)
    assert BUILT == original


def test_stamp_landed_receipt_carries_forward_existing_note_when_omitted():
    # a re-stamp (e.g. a --force correction) that passes no new --note must
    # not silently drop audit context a prior stamp already recorded
    built_with_note = {**BUILT, "note": "important audit note from before"}
    stamped = stamp_landed_receipt(built_with_note, RECEIPT)
    assert stamped["note"] == "important audit note from before"


def test_stamp_landed_receipt_replaces_existing_note_with_a_new_one():
    built_with_note = {**BUILT, "note": "old note"}
    stamped = stamp_landed_receipt(built_with_note, RECEIPT, note="new note")
    assert stamped["note"] == "new note"


# ── pure resolve+validate (merge.record_landed) ────────────────────────────

def test_record_landed_happy_path_stamps_only_the_named_record():
    m = _map(BUILT, CONTROL_WITH_RECEIPT)
    r = record_landed(m, "dup134", client_commit=RECEIPT["client_commit"],
                      deployed_tip=RECEIPT["deployed_tip"],
                      verified_by=RECEIPT["verified_by"])
    assert r["ok"], r
    assert r["record"]["landed_receipt"] == RECEIPT
    assert r["anchor_count"] == 2
    out_clusters = r["map"]["clusters"]
    assert out_clusters[0]["landed_receipt"] == RECEIPT
    # the control record is untouched — same object, no reflow
    assert out_clusters[1] == CONTROL_WITH_RECEIPT


def test_record_landed_refuses_unknown_cluster_id():
    m = _map(BUILT)
    r = record_landed(m, "dup999", client_commit="a", deployed_tip="b",
                      verified_by="c")
    assert not r["ok"]
    assert "dup999" in r["reason"]
    assert "not present" in r["reason"]


def test_record_landed_refuses_a_non_built_record():
    m = _map(CONTROL_WITH_RECEIPT)      # status: out-of-view
    r = record_landed(m, "dup019", client_commit="a", deployed_tip="b",
                      verified_by="c")
    assert not r["ok"]
    assert "out-of-view" in r["reason"]
    assert "built" in r["reason"]


def test_record_landed_refuses_overwriting_an_existing_receipt():
    built_with_receipt = dict(BUILT)
    built_with_receipt["landed_receipt"] = {
        "client_commit": "old", "deployed_tip": "old", "verified_by": "old"}
    m = _map(built_with_receipt)
    r = record_landed(m, "dup134", client_commit="a", deployed_tip="b",
                      verified_by="c")
    assert not r["ok"]
    assert "already has a landed_receipt" in r["reason"] \
        or "already has a landed receipt" in r["reason"]
    assert "force" in r["reason"].lower()


def test_record_landed_force_restamp_without_note_carries_forward_existing_note():
    built_with_receipt_and_note = dict(BUILT)
    built_with_receipt_and_note["landed_receipt"] = {
        "client_commit": "old", "deployed_tip": "old", "verified_by": "old"}
    built_with_receipt_and_note["note"] = "important audit note from before"
    m = _map(built_with_receipt_and_note)
    r = record_landed(m, "dup134", client_commit=RECEIPT["client_commit"],
                      deployed_tip=RECEIPT["deployed_tip"],
                      verified_by=RECEIPT["verified_by"], force=True)
    assert r["ok"], r
    assert r["record"]["note"] == "important audit note from before"
    assert r["record"]["landed_receipt"] == RECEIPT


def test_record_landed_force_overwrites_an_existing_receipt():
    built_with_receipt = dict(BUILT)
    built_with_receipt["landed_receipt"] = {
        "client_commit": "old", "deployed_tip": "old", "verified_by": "old"}
    m = _map(built_with_receipt)
    r = record_landed(m, "dup134", client_commit=RECEIPT["client_commit"],
                      deployed_tip=RECEIPT["deployed_tip"],
                      verified_by=RECEIPT["verified_by"], force=True)
    assert r["ok"], r
    assert r["record"]["landed_receipt"] == RECEIPT
    assert r["overwritten"] is True


@pytest.mark.parametrize("field", ["client_commit", "deployed_tip",
                                   "verified_by"])
def test_record_landed_refuses_missing_required_field(field):
    m = _map(BUILT)
    kwargs = {"client_commit": "a", "deployed_tip": "b", "verified_by": "c"}
    kwargs[field] = ""
    r = record_landed(m, "dup134", **kwargs)
    assert not r["ok"]
    assert field in r["reason"]


def test_record_landed_refuses_whitespace_only_required_field():
    m = _map(BUILT)
    r = record_landed(m, "dup134", client_commit="   ", deployed_tip="b",
                      verified_by="c")
    assert not r["ok"]
    assert "client_commit" in r["reason"]


def test_record_landed_refuses_ambiguous_duplicate_cluster_id():
    dup_a = dict(BUILT)
    dup_b = {**BUILT, "member_anchors": ["x::y", "x::z"]}
    m = _map(dup_a, dup_b)
    r = record_landed(m, "dup134", client_commit="a", deployed_tip="b",
                      verified_by="c")
    assert not r["ok"]
    assert "ambiguous" in r["reason"]


def test_record_landed_refuses_not_a_dict_map():
    r = record_landed([], "dup134", client_commit="a", deployed_tip="b",
                      verified_by="c")
    assert not r["ok"]


def test_record_landed_refuses_map_without_clusters_list():
    r = record_landed({"clusters": "nope"}, "dup134", client_commit="a",
                      deployed_tip="b", verified_by="c")
    assert not r["ok"]


# ── CLI layer (ambit record-landed) ─────────────────────────────────────────

def _write_map(scan_dir, *records):
    p = scan_dir / "map" / "merged_map.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(_map(*records), indent=1),
                 encoding="utf-8", newline="\n")
    return p


def test_cli_record_landed_happy_path(tmp_path, capsys):
    from ambitgraph.cli import main
    scan = tmp_path / "scan"
    p = _write_map(scan, BUILT, CONTROL_WITH_RECEIPT)
    rc = main(["record-landed", "--scan", str(scan), "--cluster", "dup134",
               "--client-commit", RECEIPT["client_commit"],
               "--deployed-tip", RECEIPT["deployed_tip"],
               "--verified-by", RECEIPT["verified_by"]])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "dup134" in out
    assert "2" in out                      # anchor-set size echoed
    mm = json.loads(p.read_text(encoding="utf-8"))
    [dup134, dup019] = mm["clusters"]
    assert dup134["landed_receipt"] == RECEIPT
    assert dup019 == CONTROL_WITH_RECEIPT   # untouched record, byte-for-byte
    # deterministic formatting: UTF-8, LF, matching the existing on-disk style
    raw = p.read_bytes()
    assert b"\r\n" not in raw
    assert raw.decode("utf-8").endswith("}")


def test_cli_record_landed_writes_lf_and_stable_key_order(tmp_path):
    from ambitgraph.cli import main
    scan = tmp_path / "scan"
    p = _write_map(scan, BUILT)
    rc = main(["record-landed", "--scan", str(scan), "--cluster", "dup134",
               "--client-commit", "a", "--deployed-tip", "b",
               "--verified-by", "c"])
    assert rc == 0
    text = p.read_text(encoding="utf-8")
    assert "\r" not in text
    mm = json.loads(text)
    rec = mm["clusters"][0]
    assert list(rec.keys()) == \
        ["cluster_id", "member_anchors", "from", "landed_receipt", "status"]


def test_cli_record_landed_refuses_missing_map_file(tmp_path, capsys):
    from ambitgraph.cli import EXIT_ERROR, main
    scan = tmp_path / "scan"
    rc = main(["record-landed", "--scan", str(scan), "--cluster", "dup134",
               "--client-commit", "a", "--deployed-tip", "b",
               "--verified-by", "c"])
    out = capsys.readouterr().out
    assert rc == EXIT_ERROR
    assert "merged_map.json" in out
    assert str(scan / "map" / "merged_map.json") in out


def test_cli_record_landed_refuses_invalid_json(tmp_path, capsys):
    from ambitgraph.cli import EXIT_ERROR, main
    scan = tmp_path / "scan"
    p = scan / "map" / "merged_map.json"
    p.parent.mkdir(parents=True)
    p.write_text("{not json", encoding="utf-8")
    rc = main(["record-landed", "--scan", str(scan), "--cluster", "dup134",
               "--client-commit", "a", "--deployed-tip", "b",
               "--verified-by", "c"])
    out = capsys.readouterr().out
    assert rc == EXIT_ERROR
    assert "not JSON" in out or "not valid JSON" in out


def test_cli_record_landed_refuses_a_non_dict_map(tmp_path, capsys):
    from ambitgraph.cli import EXIT_ERROR, main
    scan = tmp_path / "scan"
    p = scan / "map" / "merged_map.json"
    p.parent.mkdir(parents=True)
    p.write_text("[1, 2, 3]", encoding="utf-8")
    rc = main(["record-landed", "--scan", str(scan), "--cluster", "dup134",
               "--client-commit", "a", "--deployed-tip", "b",
               "--verified-by", "c"])
    out = capsys.readouterr().out
    assert rc == EXIT_ERROR
    assert "not a dict" in out or "not a mapping" in out or \
        "not a recognizable merge map" in out


def test_cli_record_landed_refuses_unknown_cluster(tmp_path, capsys):
    from ambitgraph.cli import EXIT_ERROR, main
    scan = tmp_path / "scan"
    _write_map(scan, BUILT)
    rc = main(["record-landed", "--scan", str(scan), "--cluster", "dup999",
               "--client-commit", "a", "--deployed-tip", "b",
               "--verified-by", "c"])
    out = capsys.readouterr().out
    assert rc == EXIT_ERROR
    assert "dup999" in out


def test_cli_record_landed_refuses_not_built(tmp_path, capsys):
    from ambitgraph.cli import EXIT_ERROR, main
    scan = tmp_path / "scan"
    _write_map(scan, CONTROL_WITH_RECEIPT)
    rc = main(["record-landed", "--scan", str(scan), "--cluster", "dup019",
               "--client-commit", "a", "--deployed-tip", "b",
               "--verified-by", "c"])
    out = capsys.readouterr().out
    assert rc == EXIT_ERROR
    assert "out-of-view" in out


def test_cli_record_landed_refuses_existing_receipt_without_force(
        tmp_path, capsys):
    from ambitgraph.cli import EXIT_ERROR, main
    scan = tmp_path / "scan"
    built_with_receipt = dict(BUILT)
    built_with_receipt["landed_receipt"] = {
        "client_commit": "old", "deployed_tip": "old", "verified_by": "old"}
    p = _write_map(scan, built_with_receipt)
    rc = main(["record-landed", "--scan", str(scan), "--cluster", "dup134",
               "--client-commit", "a", "--deployed-tip", "b",
               "--verified-by", "c"])
    out = capsys.readouterr().out
    assert rc == EXIT_ERROR
    assert "force" in out.lower()
    mm = json.loads(p.read_text(encoding="utf-8"))
    assert mm["clusters"][0]["landed_receipt"]["client_commit"] == "old"


def test_cli_record_landed_force_prints_explicit_confirm_line(
        tmp_path, capsys):
    from ambitgraph.cli import main
    scan = tmp_path / "scan"
    built_with_receipt = dict(BUILT)
    built_with_receipt["landed_receipt"] = {
        "client_commit": "old", "deployed_tip": "old", "verified_by": "old"}
    p = _write_map(scan, built_with_receipt)
    rc = main(["record-landed", "--scan", str(scan), "--cluster", "dup134",
               "--client-commit", "aa11bb22", "--deployed-tip", "cc33dd44",
               "--verified-by", "release desk smoke", "--force"])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "overwrit" in out.lower()        # explicit plain-words confirm line
    mm = json.loads(p.read_text(encoding="utf-8"))
    assert mm["clusters"][0]["landed_receipt"]["client_commit"] == "aa11bb22"


def test_cli_record_landed_refuses_empty_required_field(tmp_path, capsys):
    from ambitgraph.cli import EXIT_ERROR, main
    scan = tmp_path / "scan"
    _write_map(scan, BUILT)
    rc = main(["record-landed", "--scan", str(scan), "--cluster", "dup134",
               "--client-commit", "", "--deployed-tip", "b",
               "--verified-by", "c"])
    out = capsys.readouterr().out
    assert rc == EXIT_ERROR
    assert "client_commit" in out


def test_cli_record_landed_refuses_ambiguous_id(tmp_path, capsys):
    from ambitgraph.cli import EXIT_ERROR, main
    scan = tmp_path / "scan"
    dup_b = {**BUILT, "member_anchors": ["x::y", "x::z"]}
    _write_map(scan, BUILT, dup_b)
    rc = main(["record-landed", "--scan", str(scan), "--cluster", "dup134",
               "--client-commit", "a", "--deployed-tip", "b",
               "--verified-by", "c"])
    out = capsys.readouterr().out
    assert rc == EXIT_ERROR
    assert "ambiguous" in out


def test_cli_record_landed_optional_note(tmp_path):
    from ambitgraph.cli import main
    scan = tmp_path / "scan"
    p = _write_map(scan, BUILT)
    rc = main(["record-landed", "--scan", str(scan), "--cluster", "dup134",
               "--client-commit", "a", "--deployed-tip", "b",
               "--verified-by", "c", "--note", "deployed via ops ticket 42"])
    assert rc == 0
    mm = json.loads(p.read_text(encoding="utf-8"))
    assert mm["clusters"][0]["note"] == "deployed via ops ticket 42"


def test_cli_record_landed_echoes_member_anchors_not_just_the_count(
        tmp_path, capsys):
    # the operator's "sha match + smoke" attestation is only as good as what
    # it confirms — a count alone can't catch stamping the wrong finding if
    # an id renumbered onto a different anchor set, so print the anchors
    from ambitgraph.cli import main
    scan = tmp_path / "scan"
    _write_map(scan, BUILT)
    rc = main(["record-landed", "--scan", str(scan), "--cluster", "dup134",
               "--client-commit", "a", "--deployed-tip", "b",
               "--verified-by", "c"])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert A in out
    assert B in out
