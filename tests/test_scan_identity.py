"""A run directory belongs to one (repository content, engine identity) pair.

`advance()` verifies that pair on entry and says what it did, under a
`free_plane` key in its result and as the first line the CLI prints. These
pins fix the four outcomes, the stamp that makes the engine half of the pair
readable, and the two things that must NOT move: a refused scan writes
nothing at all, and a reused run is reused byte-for-byte.

Nothing here keys on a git HEAD. A dirty tree shares its HEAD with a clean
one, so the inventory's per-file content sha1 is the honest key.
"""
import hashlib
import json
import sys
import types

import pytest

from ambitgraph import engine_identity, symbols
from ambitgraph import __version__ as ENGINE_VERSION
from ambitgraph.config import ScanConfig
from ambitgraph.shell_word import shell_word
from ambitgraph.pipeline import (FREE_PLANE_ARTIFACTS, STAMPED_ARTIFACTS,
                                 ScanError, advance)

from conftest import write_json
from _shell_quoting import quoted_spaced_path  # tests/_shell_quoting.py

FAMILY = "free plane "
REUSED = FAMILY + "reused: "
REGENERATED = FAMILY + "regenerated: "
BUILT = FAMILY + "built: "


def free_plane_line(result):
    """The one line the outcome is reported on, from `advance()`'s result."""
    assert "free_plane" in result, (
        "advance() reported no free_plane outcome — the run directory's "
        "(repository, engine) pair was never verified")
    return result["free_plane"]


def artifact(out, name):
    """One free-plane artifact read back from a run directory."""
    return json.loads((out / "results" / name).read_text(encoding="utf-8"))


def every_file_under(out):
    """{relative path: bytes} for every file in a run directory.

    Used by the refusal pin, which asserts that NOTHING was written -- so it
    has to read everything, scan.json included, rather than the artifacts a
    reader happens to think of.
    """
    return {p.relative_to(out).as_posix(): p.read_bytes()
            for p in sorted(out.rglob("*")) if p.is_file()}


def scan_free_plane(repo, out, cfg=None):
    """Run the deterministic free plane over a repository into a directory."""
    return advance(repo, cfg or ScanConfig(), out, deterministic=True)


def assert_run_is_coherent(out):
    """The run directory's files agree with each other.

    Existence is not agreement. EVERY stamped artifact must carry the RUNNING
    engine's fingerprint, and each must carry the digest of the inventory.json
    that is on disk right now -- a run whose artifacts were stamped by one
    engine over another scan's inventory has every file present and is
    exactly the state a coherent run forbids.

    THE POPULATION IS READ FROM THE DECLARATION, never retyped here: a pair
    typed at this use site is how an artifact joins the plane and silently
    escapes the coherence check, which is the defect the declaration's own
    comment already names.
    """
    running = engine_identity.compute_fingerprint()
    inventory_digest = hashlib.sha256(
        (out / "inventory.json").read_bytes()).hexdigest()
    for name in STAMPED_ARTIFACTS:
        recorded = artifact(out, name)
        assert recorded["engine_fingerprint"] == running, \
            f"{name} was left stamped by an engine that is not the one running"
        assert recorded["coverage"]["inventory_sha256"] == inventory_digest, \
            f"{name} describes an inventory other than the one on disk"


def empty_the_repository(repo):
    """Remove every scannable file, leaving the path itself in place.

    What is left -- a text note and an excluded dependency tree -- is not
    source, so the inventory finds nothing to scan.
    """
    for child in ("src", "sql"):
        for path in sorted((repo / child).rglob("*"), reverse=True):
            path.unlink() if path.is_file() else path.rmdir()
        (repo / child).rmdir()


def change_one_file(repo):
    """Edit a tracked source file so the repository's content key moves."""
    target = repo / "src" / "app.py"
    target.write_text(target.read_text(encoding="utf-8") +
                      "\n\nclass AddedWidget(BaseWidget):\n"
                      "    def render(self):\n        return \"\"\n",
                      encoding="utf-8")


def test_an_unchanged_repository_on_the_same_engine_is_reused_byte_for_byte(
        mini_repo, no_git, tmp_path):
    """Scan twice into one directory, changing nothing in between.

    The second call must reuse: both deterministic artifacts keep their exact
    bytes (a rebuild would move `generated_at` even with identical content),
    and the outcome line names the engine that both runs ran on.
    """
    out = tmp_path / "scan"
    scan_free_plane(mini_repo, out)
    # A MARKER, because bytes alone cannot carry this claim: `generated_at`
    # has second resolution, so an artifact rebuilt within the same second as
    # the first scan is byte-identical to it, and a byte comparison cannot
    # tell "never rewritten" from "rewritten to the same bytes". A key no
    # builder produces can: it survives a reuse and cannot survive a rebuild.
    for name in STAMPED_ARTIFACTS:
        plant_marker(out, name)
    before = {name: (out / "results" / name).read_bytes()
              for name in STAMPED_ARTIFACTS}

    line = free_plane_line(scan_free_plane(mini_repo, out))

    assert line == (f"{REUSED}the repository is unchanged and the engine is "
                    f"the same (ambitgraph {ENGINE_VERSION})")
    for name, was in before.items():
        assert MARKER in artifact(out, name), \
            f"{name} was rebuilt on a run that reported reuse"
        assert (out / "results" / name).read_bytes() == was, \
            f"{name} was rewritten on a run that reported reuse"


def test_a_changed_engine_regenerates_the_free_plane_and_keeps_paid_results(
        mini_repo, no_git, tmp_path, monkeypatch):
    """Scan, then scan again with the running engine's fingerprint moved.

    The repository is untouched, so only the engine half of the pair differs.
    Both artifacts must be rebuilt and restamped with the new digest, the
    paid result beside them must survive (it is keyed by unit content, not by
    engine), and the line must name both engine strings.
    """
    out = tmp_path / "scan"
    scan_free_plane(mini_repo, out)
    write_json(out / "results" / "extract.json", {"units": [], "uncovered": []})
    paid_before = (out / "results" / "extract.json").read_bytes()
    stamped_first = artifact(out, "symbols.json")["engine_fingerprint"]

    moved = "b" * 64
    monkeypatch.setattr(engine_identity, "compute_fingerprint",
                        lambda *a, **k: moved)
    line = free_plane_line(scan_free_plane(mini_repo, out))

    assert line.startswith(REGENERATED) and "the engine changed" in line
    assert f"now ambitgraph {ENGINE_VERSION}" in line
    for name in STAMPED_ARTIFACTS:
        assert artifact(out, name)["engine_fingerprint"] == moved, \
            f"{name} was not restamped with the running engine's digest"
    assert stamped_first != moved
    assert (out / "results" / "extract.json").read_bytes() == paid_before, \
        "a paid result was disturbed by a free-plane regeneration"


PAID_FILES = ("results/extract.json", "results/cluster.json",
              "results/roles.json", "results/suggest.json",
              "results/duplication.json", "map/draft_map.json")


def paid_digests(out):
    """{relative path: sha256} for every paid file this run holds.

    The paid plane is what a scan spent money on. A free-plane regeneration
    has to leave it exactly as it was, and a hash is what says "exactly".
    """
    return {name: hashlib.sha256((out / name).read_bytes()).hexdigest()
            for name in PAID_FILES if (out / name).exists()}


def unstamp(out, name):
    """Strip the engine stamp from one artifact, leaving valid JSON.

    This is the state every run made before the stamp existed is in: the file
    is there and reads perfectly, and it simply does not say which engine
    wrote it.
    """
    stored = artifact(out, name)
    stored.pop("engine_fingerprint", None)
    stored.pop("engine_fingerprint_absent", None)
    write_json(out / "results" / name, stored)


def test_an_artifact_with_no_engine_fingerprint_is_the_older_engine_state(
        mini_repo, no_git, tmp_path):
    """A run made before the stamp existed carries no engine_fingerprint.

    That is the ordinary state of every run a customer already has when they
    upgrade, and the files are present and perfectly readable -- so it is the
    OLDER-ENGINE case, not a broken run. The free plane is regenerated in
    place and the line says the engine changed, naming the old side as
    unstamped. Nothing may call a present, readable file missing or
    unreadable.
    """
    out = tmp_path / "scan"
    scan_free_plane(mini_repo, out)
    for name in STAMPED_ARTIFACTS:
        unstamp(out, name)

    line = free_plane_line(scan_free_plane(mini_repo, out))

    assert line == (f"{REGENERATED}the engine changed (was unstamped, now "
                    f"ambitgraph {ENGINE_VERSION})"), line
    for word in ("incoherent", "missing", "cannot read"):
        assert word not in line, \
            f"a present, readable run was described as {word!r}"
    assert artifact(out, "symbols.json")["engine_fingerprint"] == \
        engine_identity.compute_fingerprint()


def test_an_older_engine_run_keeps_the_results_it_paid_for(
        mini_repo, no_git, tmp_path):
    """The upgrading customer's ordinary run: older artifacts, paid results.

    All four files are present and readable, neither artifact carries a stamp,
    and a completed scan's paid results sit beside them. The free plane is
    regenerated in place and EVERY paid file must come through byte-identical
    -- refusing here, or rebuilding around them, is the upgrade path breaking
    on the first re-scan into the default output directory.
    """
    out = tmp_path / "scan"
    scan_free_plane(mini_repo, out)
    write_json(out / "results" / "extract.json",
               {"units": [], "uncovered": []})
    write_json(out / "results" / "cluster.json", {"families": []})
    for name in STAMPED_ARTIFACTS:
        unstamp(out, name)
    paid_before = paid_digests(out)
    assert paid_before, "the fixture must hold paid results to be the case"

    line = free_plane_line(scan_free_plane(mini_repo, out))

    assert line == (f"{REGENERATED}the engine changed (was unstamped, now "
                    f"ambitgraph {ENGINE_VERSION})"), line
    assert paid_digests(out) == paid_before, \
        "a free-plane regeneration disturbed the results the scan paid for"
    assert_run_is_coherent(out)


def test_an_artifact_that_does_not_parse_is_unreadable_not_unstamped(
        mini_repo, no_git, tmp_path):
    """A present file that is not JSON at all -- truncated, half-written.

    It cannot be compared and it cannot be trusted, so it is the unreadable
    arm of an incoherent run, not the older-engine state. Without paid
    results the run is rebuilt whole; with them it refuses, and either way
    the reader gets a sentence about this run rather than a parser's
    complaint about a byte offset.
    """
    out = tmp_path / "scan"
    scan_free_plane(mini_repo, out)
    (out / "results" / "symbols.json").write_text(
        '{"v": 1, "files": [', encoding="utf-8")

    line = free_plane_line(scan_free_plane(mini_repo, out))

    assert line.startswith(f"{REGENERATED}the run was incoherent"), line
    assert "symbols.json" in line
    assert "unstamped" not in line, \
        "a file that does not parse is not an older engine's stamp"
    assert_run_is_coherent(out)
    # What happens when results that cost money sit beside such a file is
    # test_a_lost_free_plane_artifact_is_rebuilt_beside_paid_results, which
    # owns both the missing and the unparseable shape.


def test_a_changed_repository_over_a_free_plane_run_regenerates_and_counts(
        mini_repo, no_git, tmp_path):
    """Change one file, then scan the same directory again.

    With no paid results in the way the run is rebuilt in place: the
    inventory is rewritten first and both artifacts follow, so the
    `inventory_sha256` they carry must be the digest of the inventory now on
    disk -- not of the one they replaced.
    """
    out = tmp_path / "scan"
    scan_free_plane(mini_repo, out)
    change_one_file(mini_repo)

    line = free_plane_line(scan_free_plane(mini_repo, out))

    # the noun is not pinned here: whether it reads "file" or "files" is its
    # own pin's subject, and hard-coding the plural here made THIS pin red
    # when the count learned to agree with its sentence
    assert line.startswith(REGENERATED) and "changed since this run" in line
    assert "changed)" in line, "the line must carry the added/removed/changed split"
    # FRESHNESS FIRST, and it has to be measured against the REPOSITORY.
    # Comparing the artifacts' recorded digest with the inventory file on
    # disk only proves those two agree with each other: leave the inventory
    # unrefreshed and both stay stale together, agreeing perfectly and both
    # wrong about the repository. So the inventory on disk is compared with a
    # manifest built from the repository as it is now.
    from ambitgraph.inventory import build_inventory

    stored_manifest = {entry["path"]: entry["sha1"] for entry in json.loads(
        (out / "inventory.json").read_text(encoding="utf-8"))["manifest"]}
    repository_now = {entry["path"]: entry["sha1"] for entry
                      in build_inventory(mini_repo, ScanConfig())["manifest"]}
    assert stored_manifest == repository_now, \
        "the inventory on disk does not describe the repository as it is now"

    on_disk = hashlib.sha256(
        (out / "inventory.json").read_bytes()).hexdigest()
    for name in STAMPED_ARTIFACTS:
        # the digest rides inside the artifact's coverage record, beside the
        # exclusion bounds it was carried forward with
        assert artifact(out, name)["coverage"]["inventory_sha256"] == on_disk, \
            f"{name} carries the digest of an inventory that no longer exists"


def test_a_changed_repository_over_paid_results_refuses_and_writes_nothing(
        mini_repo, no_git, tmp_path):
    """Change the repository under a run that already cost money.

    Paid results describe the units of the repository as it WAS, so rebuilding
    the free plane around them would leave one directory describing two
    versions of the repository. The scan refuses, and refusing means writing
    nothing at all -- every file in the directory keeps its bytes, scan.json
    included, because the verdict is reached before anything is written.
    """
    out = tmp_path / "scan"
    scan_free_plane(mini_repo, out)
    write_json(out / "results" / "extract.json", {"units": [], "uncovered": []})
    before = every_file_under(out)
    change_one_file(mini_repo)

    with pytest.raises(ScanError) as raised:
        scan_free_plane(mini_repo, out)

    message = str(raised.value)
    assert "describe a different version of the repository" in message
    assert "--baseline" in message, \
        "the refusal must tell the reader how to reuse this run's work"
    assert every_file_under(out) == before, \
        "a refused scan wrote to the run directory"


def test_the_refusal_quotes_a_baseline_folder_with_a_space_for_this_shell(
        mini_repo, no_git, tmp_path):
    out = tmp_path / "my scans" / "scan"
    scan_free_plane(mini_repo, out)
    write_json(out / "results" / "extract.json", {"units": [], "uncovered": []})
    change_one_file(mini_repo)
    with pytest.raises(ScanError) as raised:
        scan_free_plane(mini_repo, out)
    # the space in "my scans" means the folder can never be printed bare; the
    # quoted form is spelled by the test, never by the product's own rule
    quoted = quoted_spaced_path(out)
    assert f"--baseline {quoted} to reuse" in str(raised.value), str(raised.value)


def test_the_cli_prints_the_free_plane_line_first_in_both_branches(
        mini_repo, no_git, tmp_path, capsys, units_fixture):
    """The preview half consumes this line from stdout, so its POSITION is
    the contract: the first line of the deterministic branch and the first
    line of the complete branch, not a line somewhere in the block.
    """
    from ambitgraph import cli
    from test_pipeline import cluster_result, put_result, roles_result, \
        suggest_result

    out = tmp_path / "scan"
    args = types.SimpleNamespace(repo=mini_repo, out=out, config=None,
                                 vocab=None, baseline=None, deterministic=True)
    # the BUILT arm: a first scan has nothing to reuse and nothing to
    # regenerate, and the line says the verb that is true
    assert cli._cmd_scan(args) == 0
    assert capsys.readouterr().out.splitlines()[0] == \
        f"{BUILT}a new run directory (ambitgraph {ENGINE_VERSION})", \
        "a first scan did not lead with the built line"
    # and the second scan into the same directory reuses
    assert cli._cmd_scan(args) == 0
    assert capsys.readouterr().out.splitlines()[0].startswith(REUSED), \
        "the deterministic branch did not lead with the reuse line"

    full = tmp_path / "full"
    full_args = types.SimpleNamespace(repo=mini_repo, out=full, config=None,
                                      vocab=None, baseline=None,
                                      deterministic=False)
    cfg = ScanConfig()
    advance(mini_repo, cfg, full)
    put_result(full, "extract", {"units": units_fixture, "uncovered": []})
    advance(mini_repo, cfg, full)
    put_result(full, "cluster", cluster_result(units_fixture))
    advance(mini_repo, cfg, full)
    put_result(full, "roles", roles_result(units_fixture))
    advance(mini_repo, cfg, full)
    put_result(full, "suggest", suggest_result(units_fixture))
    capsys.readouterr()
    assert cli._cmd_scan(full_args) == 0
    first = capsys.readouterr().out.splitlines()[0]
    assert first.startswith(FAMILY), \
        "the complete branch did not lead with the free plane line"


def test_the_stamp_is_the_only_top_level_key_the_pipeline_adds(
        mini_repo, no_git, tmp_path):
    """Enumerate both artifacts' top-level keys against the builders' own.

    The stamp is applied where the pipeline dumps each artifact, never inside
    the builders, so the artifact on disk must carry exactly the builder's
    keys plus the stamp. Enumerating rather than spot-checking is what stops a
    golden or a key census elsewhere from disagreeing in silence: a key added
    anywhere reds here first.

    The artifacts also have to EXIST after every outcome -- two existence
    gates in the CLI read them as a premise, and a premise is measured here
    rather than argued in a report.
    """
    out = tmp_path / "scan"
    scan_free_plane(mini_repo, out)

    built = symbols.build_symbols_artifact(
        mini_repo, json.loads((out / "inventory.json").read_text(
            encoding="utf-8"))["manifest"], ScanConfig())
    on_disk = set(artifact(out, "symbols.json"))
    assert on_disk - set(built) == {"engine_fingerprint"}, (
        "symbols.json's top-level keys differ from the builder's by more "
        "than the stamp: %s" % sorted(on_disk - set(built)))
    assert set(built) - on_disk == set(), \
        "the pipeline dropped a key the builder produced"
    assert "engine_fingerprint" in artifact(out, "edges.json")

    # COHERENCE, not mere existence: three files that all exist can still
    # disagree with each other, and a run whose artifacts were stamped by one
    # engine over an inventory written by another scan is exactly the state
    # "one pair" forbids. Checked after each outcome a scan can reach.
    assert_run_is_coherent(out)                        # built, then reused
    scan_free_plane(mini_repo, out)
    assert_run_is_coherent(out)
    change_one_file(mini_repo)
    scan_free_plane(mini_repo, out)                    # regenerated all
    assert_run_is_coherent(out)
    for name in STAMPED_ARTIFACTS:        # engine moved only
        stored = artifact(out, name)
        stored["engine_fingerprint"] = "c" * 64
        write_json(out / "results" / name, stored)
    scan_free_plane(mini_repo, out)
    assert_run_is_coherent(out)


def identity_line(capsys):
    """Run `ambit identity`, and return (exit code, the one parsed line).

    Asserts the stdout shape before parsing: the map half reads this output
    as ONE JSON line, so a second line -- a warning, a banner, a stray print
    -- breaks its reader even when the JSON itself is right.
    """
    from ambitgraph import cli
    code = cli.main(["identity"])
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 1, \
        f"identity must print exactly one line; printed {len(lines)}: {lines}"
    return code, json.loads(lines[0])


def test_a_repository_with_nothing_to_scan_refuses_before_it_writes(
        mini_repo, no_git, tmp_path):
    """Scan a run, then make the repository yield no scannable files at all.

    A filter change or an emptied path can take a repository to zero, and
    the refusal that follows must reach its verdict BEFORE anything is
    written -- otherwise the scan destroys the run it is refusing to touch:
    the inventory rewritten and the artifacts deleted, and only then the
    error. Every byte in the directory must survive, scan.json included.
    """
    out = tmp_path / "scan"
    scan_free_plane(mini_repo, out)
    before = every_file_under(out)
    empty_the_repository(mini_repo)

    with pytest.raises(ScanError) as raised:
        scan_free_plane(mini_repo, out)

    assert "found no scannable files" in str(raised.value)
    assert every_file_under(out) == before, \
        "a scan that refused an empty repository wrote to the run directory"


MARKER = "marker_that_must_not_survive"


def plant_marker(out, name):
    """Write a key into one artifact that a rebuild would wipe.

    Existence cannot tell a kept file from a rebuilt one -- both exist
    afterwards. A marker can: if it is still there, that file was kept.
    """
    stored = artifact(out, name)
    stored[MARKER] = True
    write_json(out / "results" / name, stored)


# ===========================================================================
# TWO PREDICATES, NOT ONE SET. "Must be PRESENT or the run is incoherent" and
# "must be REBUILT when the engine changed" are different questions to ask of an
# artifact, and pipeline.py declares them as two tuples: RUN_FILES and
# REGENERATED_ARTIFACTS. results/object_schema.json is the artifact that proves
# they differ -- it is rebuilt on an engine change, and its absence is NOT an
# incoherence, because every run written before it existed is complete. A single
# tuple answering both questions calls a finished run broken the day
# the engine learns to write one more file.
# ===========================================================================

def test_a_run_written_before_the_object_schema_existed_is_still_coherent(
        mini_repo, no_git, tmp_path):
    """The upgrade case, and the reason the two sets are separate.

    A run whose engine never wrote object_schema.json holds every file that
    engine knew how to write, so nothing about it is broken. The next scan must
    NOT call it incoherent, and must simply add the file it now knows how to
    produce.
    """
    out = tmp_path / "scan"
    scan_free_plane(mini_repo, out)
    (out / "results" / "object_schema.json").unlink()

    line = free_plane_line(scan_free_plane(mini_repo, out))

    assert line.startswith(REUSED), line
    for word in ("incoherent", "missing", "cannot read"):
        assert word not in line, \
            f"a complete run from an older engine was described as {word!r}"
    assert (out / "results" / "object_schema.json").exists(), \
        "the scan left an older run without the artifact it now knows to write"


def test_an_engine_change_rebuilds_the_object_schema(
        mini_repo, no_git, tmp_path):
    """The staleness case, and the reason it joins the regenerated set.

    object_schema.json is in REGENERATED_ARTIFACTS, so an engine change wipes
    and rebuilds it. A schema kept from another engine beside freshly stamped
    neighbours would be a stale file with nothing on the page saying so.
    """
    out = tmp_path / "scan"
    scan_free_plane(mini_repo, out)
    plant_marker(out, "object_schema.json")
    for name in STAMPED_ARTIFACTS:
        unstamp(out, name)

    line = free_plane_line(scan_free_plane(mini_repo, out))

    assert line.startswith(REGENERATED), line
    assert MARKER not in artifact(out, "object_schema.json"), \
        "the object schema survived an engine change instead of being rebuilt"


@pytest.mark.parametrize("survivor", FREE_PLANE_ARTIFACTS)
def test_a_run_holding_one_artifact_alone_is_incoherent(
        mini_repo, no_git, tmp_path, survivor):
    """A run reduced to a single artifact, parametrized over EVERY one.

    Enumerated from the declared population rather than from a list typed
    here, because a hand-typed list is how the third artifact was missed:
    a run holding only responsibility.json was judged a fresh build, and the
    stale file survived under its own existence gate.
    """
    out = tmp_path / "scan"
    scan_free_plane(mini_repo, out)
    plant_marker(out, survivor)
    (out / "inventory.json").unlink()
    for name in FREE_PLANE_ARTIFACTS:
        if name != survivor:
            (out / "results" / name).unlink()

    line = free_plane_line(scan_free_plane(mini_repo, out))

    assert line.startswith(f"{REGENERATED}the run was incoherent"), line
    assert (out / "inventory.json").exists()
    assert MARKER not in artifact(out, survivor), \
        f"{survivor} was kept from an incoherent run instead of rebuilt"
    for name in FREE_PLANE_ARTIFACTS:
        assert (out / "results" / name).exists()
    assert_run_is_coherent(out)


@pytest.mark.parametrize("missing", FREE_PLANE_ARTIFACTS)
def test_a_run_missing_one_file_beside_its_inventory_is_incoherent(
        mini_repo, no_git, tmp_path, missing):
    """One file gone from an otherwise current run, over every candidate.

    The inventory is current and the repository unchanged, so nothing here
    is an engine change -- the line must name what could not be read instead
    of claiming a change nobody observed.
    """
    out = tmp_path / "scan"
    scan_free_plane(mini_repo, out)
    kept = [n for n in FREE_PLANE_ARTIFACTS if n != missing]
    plant_marker(out, kept[0])
    (out / "results" / missing).unlink()

    line = free_plane_line(scan_free_plane(mini_repo, out))

    assert line.startswith(f"{REGENERATED}the run was incoherent"), line
    assert missing in line, "the line must name the file that was missing"
    assert "the engine changed" not in line
    assert MARKER not in artifact(out, kept[0]), \
        f"{kept[0]} was kept beside a missing {missing}"
    assert_run_is_coherent(out)


def test_a_run_whose_inventory_is_gone_refuses_over_paid_results(
        mini_repo, no_git, tmp_path):
    """The inventory is the PAID plane's authority, and it is missing.

    Results that cost money describe the units of the repository as the
    inventory recorded it. Without the inventory nothing joins them to any
    repository, so there is no safe rebuild around them and the scan refuses,
    leaving every byte where it was.
    """
    out = tmp_path / "scan"
    scan_free_plane(mini_repo, out)
    write_json(out / "results" / "extract.json",
               {"units": [], "uncovered": []})
    (out / "inventory.json").unlink()
    before = every_file_under(out)

    with pytest.raises(ScanError) as raised:
        scan_free_plane(mini_repo, out)

    assert "inventory" in str(raised.value)
    assert every_file_under(out) == before, \
        "a refused run was written to"


@pytest.mark.parametrize("how", ("missing", "unparseable"))
def test_a_lost_free_plane_artifact_is_rebuilt_beside_paid_results(
        mini_repo, no_git, tmp_path, how):
    """A free-plane artifact gone, the inventory present, nothing changed.

    The paid results are keyed to the inventory and the repository, NEVER to
    the deterministic artifacts beside them -- and the free plane costs
    nothing to rebuild. So this is a rebuild, not a refusal: refusing here
    would strand a customer whose scan directory lost one file, with results
    they paid for intact and an inventory that still describes their
    repository exactly.

    The stored inventory must come through byte-identical as well, because
    the paid stages' batches are read from it.
    """
    out = tmp_path / "scan"
    scan_free_plane(mini_repo, out)
    write_json(out / "results" / "extract.json",
               {"units": [], "uncovered": []})
    write_json(out / "results" / "cluster.json", {"families": []})
    paid_before = paid_digests(out)
    # A MARKER in the inventory, for the same reason the reuse pin needs one:
    # the inventory is built deterministically from an unchanged repository by
    # the same engine, so a REWRITTEN inventory is byte-identical to a KEPT
    # one and comparing bytes cannot tell them apart. A key no builder
    # produces can -- it survives being kept and cannot survive a rewrite.
    stored_inventory = json.loads(
        (out / "inventory.json").read_text(encoding="utf-8"))
    stored_inventory[MARKER] = True
    write_json(out / "inventory.json", stored_inventory)
    inventory_before = (out / "inventory.json").read_bytes()
    if how == "missing":
        (out / "results" / "symbols.json").unlink()
    else:
        (out / "results" / "symbols.json").write_text(
            '{"v": 1, "files": [', encoding="utf-8")

    line = free_plane_line(scan_free_plane(mini_repo, out))

    assert line.startswith(f"{REGENERATED}the run was incoherent"), line
    assert "symbols.json" in line
    assert paid_digests(out) == paid_before, \
        "a free-plane rebuild disturbed the results the scan paid for"
    kept = json.loads((out / "inventory.json").read_text(encoding="utf-8"))
    assert MARKER in kept, \
        "the inventory the paid batches are read from was rebuilt, not kept"
    assert (out / "inventory.json").read_bytes() == inventory_before, \
        "the inventory the paid batches are read from was rewritten"
    assert_run_is_coherent(out)


def test_the_changed_file_count_reads_as_one_file_or_as_many(
        mini_repo, no_git, tmp_path):
    """One changed file is "1 file changed", two are "2 files changed".

    A count printed into a sentence has to agree with the sentence; a line
    that ships reading "1 files changed" is read by a person.
    """
    out = tmp_path / "scan"
    scan_free_plane(mini_repo, out)
    change_one_file(mini_repo)

    line = free_plane_line(scan_free_plane(mini_repo, out))
    assert "1 file changed since" in line, line

    (mini_repo / "src" / "util.js").write_text(
        "export function fmt(x) {\n  return x;\n}\n", encoding="utf-8")
    (mini_repo / "src" / "app.py").write_text(
        "def two():\n    return 2\n", encoding="utf-8")
    second = free_plane_line(scan_free_plane(mini_repo, out))
    assert "2 files changed since" in second, second


def test_the_engine_is_fingerprinted_once_per_scan(
        mini_repo, no_git, tmp_path, monkeypatch):
    """Count the fingerprint computations one advance() makes, on every row.

    The digest is a read of every module file in the package, so calling it
    per artifact makes the reuse row cost more than the inventory rebuild it
    is supposed to cost -- and two arms of one verdict reading two values
    could disagree about the engine they are running on.
    """
    real = engine_identity.compute_fingerprint
    calls = []

    def counting(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(engine_identity, "compute_fingerprint", counting)

    def calls_for_one_advance(repo, out, expect_raise=False):
        del calls[:]
        if expect_raise:
            with pytest.raises(ScanError):
                scan_free_plane(repo, out)
        else:
            scan_free_plane(repo, out)
        return len(calls)

    out = tmp_path / "scan"
    assert calls_for_one_advance(mini_repo, out) == 1, "the built row"
    assert calls_for_one_advance(mini_repo, out) == 1, "the reused row"

    for name in STAMPED_ARTIFACTS:                # engine moved
        stored = artifact(out, name)
        stored["engine_fingerprint"] = "e" * 64
        write_json(out / "results" / name, stored)
    assert calls_for_one_advance(mini_repo, out) == 1, "the engine-moved row"

    change_one_file(mini_repo)
    assert calls_for_one_advance(mini_repo, out) == 1, "the repo-changed row"

    write_json(out / "results" / "extract.json", {"units": [], "uncovered": []})
    change_one_file(mini_repo)
    assert calls_for_one_advance(mini_repo, out, expect_raise=True) == 1, \
        "the refused row"


def test_the_identity_command_prints_the_stamp_the_artifacts_carry(capsys):
    """`ambit identity` is the map half's only route to the engine's identity.

    ambit_map may not import this package, so it compares this line with the
    `engine` stamp it reads out of a served run's symbols.json. The two must
    therefore be the SAME dict, from the same producer -- equality against
    `engine_stamp()` is what makes a drift in a key name or a value form
    impossible rather than merely unlikely.
    """
    from ambitgraph import pipeline

    code, printed = identity_line(capsys)

    assert code == 0
    assert printed == pipeline.engine_stamp()
    assert printed["engine"] == f"ambitgraph {ENGINE_VERSION}"
    assert len(printed["engine_fingerprint"]) == 64, \
        "the fingerprint is the full digest, never truncated"


def test_the_identity_command_reports_an_unfingerprintable_engine_as_absent(
        capsys, monkeypatch):
    """The arm that a frozen or unreadable install actually takes.

    The digest is None on every call there, and the map half has to be able
    to tell "this engine cannot be fingerprinted" from "this engine has a
    different fingerprint" -- so the absence is explicit in the line, beside
    a null, exactly as the artifacts record it.
    """
    from ambitgraph import pipeline

    monkeypatch.setattr(engine_identity, "compute_fingerprint",
                        lambda *a, **k: None)
    code, printed = identity_line(capsys)

    assert code == 0
    assert printed == pipeline.engine_stamp()
    assert printed["engine_fingerprint"] is None
    assert printed["engine_fingerprint_absent"] is True


def test_an_unfingerprintable_engine_keys_by_version(
        mini_repo, no_git, tmp_path, monkeypatch):
    """Two arms for the engine that cannot be fingerprinted at all.

    A frozen or unreadable install returns None from compute_fingerprint()
    every time, so absence has to be comparable with absence or such an
    install would regenerate for ever. Absence on both sides with the same
    version reuses and SAYS the key is the weaker one; absence on both sides
    with different versions regenerates and names both.
    """
    monkeypatch.setattr(engine_identity, "compute_fingerprint",
                        lambda *a, **k: None)
    out = tmp_path / "scan"
    scan_free_plane(mini_repo, out)
    assert artifact(out, "symbols.json")["engine_fingerprint_absent"] is True

    line = free_plane_line(scan_free_plane(mini_repo, out))
    assert line == (f"{REUSED}the repository is unchanged; the engine could "
                    f"not be fingerprinted and matches by version "
                    f"(ambitgraph {ENGINE_VERSION})")

    for name in STAMPED_ARTIFACTS:
        stored = artifact(out, name)
        stored["engine"] = "ambitgraph 0.0.1"
        write_json(out / "results" / name, stored)
    second = free_plane_line(scan_free_plane(mini_repo, out))
    assert second.startswith(REGENERATED) and "0.0.1" in second
    assert f"now ambitgraph {ENGINE_VERSION}" in second
