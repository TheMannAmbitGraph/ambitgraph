"""The scan emits the responsibility overlay as a run artifact.

The contract these tests pin: every deterministic scan writes
results/responsibility.json beside edges.json, ALWAYS -- the screen's
responsibilities toggle reads that artifact and never the record, so the
artifact must exist even when there is nothing to say. Its shape:

    {"now": "<ISO-8601, timezone-aware>", "units": {...}}

`units` is ambitgraph.responsibility.load_ownership's answer for the scanned
repository (owner rows keyed by unit path), `{}` when the repository has
no record, and only the damaged marker when the record is torn. `now` is
the scan's own clock at emission -- expiries in the overlay were resolved
against exactly this moment, so the artifact records which moment that was.

The artifact key is `responsibility`, never `ownership`: an unrelated LLM
stage already owns the word "ownership" in this tree (emit.emit_ownership,
stages.ownership_prompt), and one word meaning two things is how a grep
lies.
"""
import datetime
import json

import pytest

from ambitgraph.pipeline import advance


def read_artifact(out):
    """Parse results/responsibility.json from a scan's --out directory."""
    path = out / "results" / "responsibility.json"
    assert path.exists(), "the responsibility artifact was not written"
    return json.loads(path.read_text(encoding="utf-8"))


def write_record(repo, lines):
    """Write the repository's responsibility record, one JSON object per
    line, in the record format's own layout."""
    folder = repo / ".ambit"
    folder.mkdir(exist_ok=True)
    text = "\n".join(json.dumps(line) for line in lines) + "\n"
    (folder / "responsibility.jsonl").write_text(text, encoding="utf-8")


def test_a_scan_with_no_record_still_writes_an_empty_responsibility_artifact(
        mini_repo, no_git, tmp_path, cfg_plain):
    out = tmp_path / "scan"
    r = advance(mini_repo, cfg_plain, out, deterministic=True)
    assert r["status"] == "deterministic"
    artifact = read_artifact(out)
    assert artifact["units"] == {}
    # a reader must never guess whether absence means "no owners" or
    # "nothing ran" -- the artifact says "no owners" explicitly
    assert set(artifact) == {"now", "units"}


def test_an_owned_unit_carries_its_owner_rows_in_the_artifact(
        mini_repo, no_git, tmp_path, cfg_plain):
    write_record(mini_repo, [
        {"node": "src/", "chain": ["keeper", "steward"], "state": "on",
         "why": "the engine area"},
    ])
    out = tmp_path / "scan"
    advance(mini_repo, cfg_plain, out, deterministic=True)
    rows = read_artifact(out)["units"]["src/app.py"]
    assert len(rows) == 1
    row = rows[0]
    assert row["holder"] == "steward"
    assert row["chain"] == ["keeper", "steward"]
    assert row["via"] == "src/"
    assert row["guest"] is False


def test_the_artifact_emits_both_owners_for_a_file_claim_added_to_a_folder_claim(
        mini_repo, no_git, tmp_path, cfg_plain):
    """A file claim inside a claimed folder ADDS an owner rather than
    replacing it -- the emitted artifact carries both rows for the file,
    file-level holder first, folder holder second."""
    write_record(mini_repo, [
        {"node": "src/", "chain": ["keeper", "steward"], "state": "on",
         "why": "the engine area"},
        {"node": "src/app.py", "chain": ["keeper", "auditor"], "state": "on",
         "why": "audits this file specifically"},
    ])
    out = tmp_path / "scan"
    advance(mini_repo, cfg_plain, out, deterministic=True)
    rows = read_artifact(out)["units"]["src/app.py"]
    assert len(rows) == 2
    assert rows[0]["holder"] == "auditor"
    assert rows[0]["via"] == "src/app.py"
    assert rows[1]["holder"] == "steward"
    assert rows[1]["via"] == "src/"


def test_a_torn_record_emits_only_the_damaged_marker(
        mini_repo, no_git, tmp_path, cfg_plain):
    folder = mini_repo / ".ambit"
    folder.mkdir(exist_ok=True)
    (folder / "responsibility.jsonl").write_text(
        "this line is not JSON\n", encoding="utf-8")
    out = tmp_path / "scan"
    advance(mini_repo, cfg_plain, out, deterministic=True)
    units = read_artifact(out)["units"]
    # a half-read record could mis-assign, so a damaged one assigns
    # nothing: the marker is the ONLY key
    assert set(units) == {"__damaged__"}
    assert "line 1" in units["__damaged__"]


@pytest.mark.timing
def test_the_artifact_now_is_the_scans_own_timestamp(
        mini_repo, no_git, tmp_path, cfg_plain):
    before = datetime.datetime.now(datetime.timezone.utc)
    out = tmp_path / "scan"
    advance(mini_repo, cfg_plain, out, deterministic=True)
    after = datetime.datetime.now(datetime.timezone.utc)
    # the Z suffix is valid ISO-8601 that fromisoformat only accepts
    # rewritten as an explicit offset
    stamp = read_artifact(out)["now"].replace("Z", "+00:00")
    now = datetime.datetime.fromisoformat(stamp)
    assert now.tzinfo is not None, "a naive timestamp cannot be compared"
    # the stamp is whole seconds, so the lower bound sheds its own
    # sub-second part before comparing
    assert before.replace(microsecond=0) <= now <= after


def test_the_artifact_now_matches_the_sibling_stamps_of_the_same_run(
        mini_repo, no_git, tmp_path, cfg_plain):
    out = tmp_path / "scan"
    advance(mini_repo, cfg_plain, out, deterministic=True)
    # one clock per scan: a reader joins one run's files on their stamp,
    # so the three deterministic artifacts must agree to the second
    now = read_artifact(out)["now"]
    symbols = json.loads((out / "results" / "symbols.json")
                         .read_text(encoding="utf-8"))
    edges = json.loads((out / "results" / "edges.json")
                       .read_text(encoding="utf-8"))
    assert now == symbols["generated_at"] == edges["generated_at"]
