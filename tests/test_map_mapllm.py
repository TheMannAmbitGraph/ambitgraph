"""ambit_map/mapllm.py + its CLI/serve-flavor wiring: the conductor.

Every state-machine test below drives
ambit_map.mapllm.bootstrap_mapllm through REAL files on disk (a fake
`run_scan`/`spawn_harvest` writes pending/<stage>.workflow.js,
results/<stage>.json, map/draft_map.json exactly where the real pipeline
would), so the conductor's OWN control flow (_pending_stage, the
results/incoming existence checks, the resumed run_dir) is exercised
through its real, production seams -- only the `ambitgraph` subprocess
itself is faked, the SAME "fakes at the process boundary" posture
tests/test_map_daemon.py already takes toward spawn_detached.
"""
import argparse
import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest

from ambit_map import daemon
from ambit_map import load
from ambit_map import mapllm
from ambit_map import orchestrate as orch
from ambit_map import registry as reg
from ambit_map import serve as srv

import _samples  # tests/_samples.py
from _shell_quoting import quoted_spaced_path  # tests/_shell_quoting.py

#: the map_repo family, its page samples under their page names
MAP_REPO = _samples.family("map_repo")


# ===========================================================================
# 0. THE BOUNDED SLEEP: this tree carries no pytest-timeout dependency, so
# a wedged conductor loop (a livelock guard that regressed, a revert of
# the serve-first, conduct-beside split, a broken fake) must still fail
# DETERMINISTICALLY rather than hang the whole suite. Every
# `sleep=`/`clock=` fake in this file is one of these -- never a bare
# `lambda s: None` or an unbounded callback.
# ===========================================================================


class _BoundedSleep:
    """A fake `sleep` callable bounding a conductor test to `max_calls`
    invocations. Wraps an optional `action(seconds)` callable (a test's
    own per-poll side effect, e.g. placing a journal) and calls it every
    invocation; raises RuntimeError once `max_calls` is exceeded. A test
    asserting the conductor's OWN guards (livelock, no-pending-stage,
    harvest failure) never reaches this ceiling on a correct
    implementation -- the guard fires first, deterministically. A broken
    implementation that spins hits the ceiling and fails LOUDLY, with a
    named cause, never silently hanging the test process."""

    def __init__(self, action=None, max_calls=200):
        self.action = action
        self.max_calls = max_calls
        self.calls = 0

    def __call__(self, seconds):
        self.calls += 1
        if self.calls > self.max_calls:
            raise RuntimeError(
                "sleep() called more than {0} times -- the conductor loop "
                "is wedged (this tree carries no pytest-timeout dependency; "
                "this bound exists to fail such a wedge deterministically "
                "rather than hang the suite)".format(self.max_calls))
        if self.action is not None:
            self.action(seconds)


# ===========================================================================
# 1. small path helpers -- read the SAME artifact shapes the real pipeline
#    writes, never a parsed stdout string
# ===========================================================================


def test_pending_stage_reads_the_real_pending_script_name(tmp_path):
    run_dir = tmp_path / "run"
    (run_dir / "pending").mkdir(parents=True)
    (run_dir / "pending" / "cluster.workflow.js").write_text("// stub\n",
                                                              encoding="utf-8")
    assert mapllm._pending_stage(run_dir) == "cluster"


def test_pending_stage_is_none_when_pending_dir_is_absent(tmp_path):
    """The scan is never supposed to report 'awaiting' with nothing
    pending -- this is the refusal seam, not a guess."""
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    assert mapllm._pending_stage(run_dir) is None


def test_pending_stage_is_none_when_pending_dir_is_empty(tmp_path):
    run_dir = tmp_path / "run"
    (run_dir / "pending").mkdir(parents=True)
    assert mapllm._pending_stage(run_dir) is None


def test_pending_stage_skips_already_harvested_stages_when_pending_accumulates(tmp_path):
    """The real engine NEVER deletes a pending/<stage>.workflow.js once
    written (pipeline.py writes, nothing unlinks), so pending/ holds one
    script per stage a run has EVER paused at, not just the current one.
    _pending_stage must filter by results/<stage>.json existing and
    return the one remaining, unharvested stage.
    THE FIXTURE LAW: the expected answer must NOT be the
    alphabetically-first pending script, or an unfiltered
    `sorted(scripts)[0]` returns the same value and the pin is
    vacuous. So the HARVESTED stage here is "cluster" -- the one that
    sorts first -- and the expected remainder is "extract".
    REVERT-RED: drop the results-file filter (to `sorted(scripts)[0]`)
    and this assertion fails with "cluster" != "extract"."""
    run_dir = tmp_path / "run"
    (run_dir / "pending").mkdir(parents=True)
    (run_dir / "pending" / "extract.workflow.js").write_text("// stub\n", encoding="utf-8")
    (run_dir / "pending" / "cluster.workflow.js").write_text("// stub\n", encoding="utf-8")
    (run_dir / "results").mkdir()
    (run_dir / "results" / "cluster.json").write_text("{}", encoding="utf-8")
    assert mapllm._pending_stage(run_dir) == "extract"


def test_pending_stage_refuses_when_more_than_one_stage_remains_unharvested(tmp_path):
    """The ambiguous shape: two pending scripts, NEITHER yet harvested,
    is a shape a healthy linear pipeline can never produce (after the
    results filter at most one may remain) -- refuse rather than guess
    which one to harvest first."""
    run_dir = tmp_path / "run"
    (run_dir / "pending").mkdir(parents=True)
    (run_dir / "pending" / "extract.workflow.js").write_text("// stub\n", encoding="utf-8")
    (run_dir / "pending" / "cluster.workflow.js").write_text("// stub\n", encoding="utf-8")
    (run_dir / "results").mkdir()
    assert mapllm._pending_stage(run_dir) is None


def test_incoming_and_results_paths_are_scoped_under_the_run_dir(tmp_path):
    run_dir = tmp_path / "run"
    assert mapllm._incoming_journal_path(run_dir, "extract") == (
        run_dir / "incoming" / "extract.journal.jsonl")
    assert mapllm._results_path(run_dir, "extract") == (
        run_dir / "results" / "extract.json")


# ===========================================================================
# 2. _spawn_harvest -- the harvest CHILD, never an import of ambitgraph
# ===========================================================================


def test_spawn_harvest_argv_is_ambitgraph_harvest_stage_scan_journal(tmp_path):
    """Pin: the exact harvest argv --
    ["harvest", stage, "--scan", run_dir, "--journal", journal] -- through
    orch.python_child, never a hand-built argv. Fails as a wrong flag name
    or a missing "-P"."""
    run_dir = tmp_path / "run"
    journal = tmp_path / "run" / "incoming" / "extract.journal.jsonl"
    captured = {}

    class FakeCompleted:
        returncode = 0
        stdout = "harvested extract\n"
        stderr = ""

    def fake_runner(argv, **kwargs):
        captured["argv"] = argv
        captured["kwargs"] = kwargs
        return FakeCompleted()

    # `plan` is unused inside _spawn_harvest (kept only for call-shape
    # symmetry with run_scan(plan, ...), see its own docstring) -- None
    # proves that, and avoids an unnecessary orch.plan() disk write here.
    hv = mapllm._spawn_harvest(None, run_dir, "extract", journal, runner=fake_runner)
    assert hv.returncode == 0
    assert hv.stdout == "harvested extract\n"
    argv = captured["argv"]
    assert argv[3] == "ambitgraph"
    assert argv[4:] == ["harvest", "extract", "--scan", str(run_dir),
                        "--journal", str(journal)]
    assert captured["kwargs"]["capture_output"] is True


def test_spawn_harvest_never_imports_ambitgraph():
    """The wall, checked STRUCTURALLY: a plain `"import ambitgraph" not
    in src` check would also fail on an innocent comment or docstring
    merely mentioning those words, and would silently pass a REAL import
    spelled around it (`import ambitgraph as ag`, a multi-line
    `from ambitgraph import (...)`). ast.parse + a walk over every
    Import/ImportFrom node is exact regardless of wording. The mechanical
    guard proper is tests/test_import_boundaries.py's real-tree walk;
    this is a cheap, file-local companion pin."""
    src = Path(mapllm.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name.split(".")[0] != "ambitgraph", alias.name
        elif isinstance(node, ast.ImportFrom):
            assert (node.module or "").split(".")[0] != "ambitgraph", node.module


# ===========================================================================
# 3. _stranger_extension_groups -- the stranger-language signal (real files
#    on a real tmp_path, never a fake filesystem), carrying COUNTS rather
#    than a bare boolean.
# ===========================================================================


def test_stranger_extension_groups_counts_a_dot_kt_file(tmp_path):
    """".kt" is the stranger example: it is grammarless, while .c and .rs
    have their own LangSpecs and are read by the map."""
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "main.kt").write_text("fun main() {}\n", encoding="utf-8")
    plan = orch.plan(str(repo), out=str(tmp_path / "out"))
    assert mapllm._stranger_extension_groups(plan) == ((".kt", 1),)


def test_stranger_extension_groups_counts_multiple_files_of_the_same_extension(tmp_path):
    """The .c and .rs files in this fixture are deliberately kept: both
    are measured languages (each has its own LangSpec), so neither must
    appear in the stranger groups beside the .kt count -- a language the
    map reads is no stranger."""
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "a.kt").write_text("fun a() {}\n", encoding="utf-8")
    (repo / "src" / "b.kt").write_text("fun b() {}\n", encoding="utf-8")
    (repo / "main.c").write_text("int main(){return 0;}\n", encoding="utf-8")
    (repo / "main.rs").write_text("fn main() {}\n", encoding="utf-8")
    plan = orch.plan(str(repo), out=str(tmp_path / "out"))
    assert mapllm._stranger_extension_groups(plan) == ((".kt", 2),)


def test_stranger_extension_groups_empty_for_an_ordinary_python_repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "app.py").write_text("x = 1\n", encoding="utf-8")
    plan = orch.plan(str(repo), out=str(tmp_path / "out"))
    assert mapllm._stranger_extension_groups(plan) == ()


def test_stranger_extension_groups_ignores_excluded_dirs(tmp_path):
    """A .kt file living only inside an excluded directory (e.g. vendored
    inside node_modules) must not be counted -- the SAME pruning the real
    scan itself applies via plan.exclude_dirs. The fixture uses .kt, a
    grammarless extension: a language with its own LangSpec is never a
    stranger regardless of directory exclusion, so it would pass here for
    the wrong reason."""
    repo = tmp_path / "repo"
    (repo / "node_modules").mkdir(parents=True)
    (repo / "node_modules" / "vendored.kt").write_text("// vendored\n",
                                                        encoding="utf-8")
    (repo / "app.py").write_text("x = 1\n", encoding="utf-8")
    plan = orch.plan(str(repo), out=str(tmp_path / "out"))
    assert "node_modules" in plan.exclude_dirs
    assert mapllm._stranger_extension_groups(plan) == ()


def test_stranger_extension_groups_is_the_exact_c2_admission_set_never_a_subset_pin(
        tmp_path):
    """The stranger signal must track the REAL admission list
    (orch.MAPLLM_EXTRA_INCLUDE_EXT) EXACTLY -- a `<=` (subset) check here
    would silently pass even if this module's own detected-extension set
    fell behind a widened orch.MAPLLM_EXTRA_INCLUDE_EXT (a `<=` pin only
    ever catches a set that grew TOO BIG, never one that fell behind).
    REVERT-RED: if this module kept its own hand-duplicated tuple and
    orch.MAPLLM_EXTRA_INCLUDE_EXT were widened, the `==` below goes red
    the moment the two sets diverge in EITHER direction."""
    # .c/.h, .cpp/.hpp and .rs are not in this list: each has a real
    # LangSpec and sits in ENGINE_DEFAULT_INCLUDE_EXT, and a language the
    # measured map reads is no stranger. An extension in BOTH lists is the
    # double-admission defect: orchestrate concatenates them, so it would
    # reach Plan.include_ext twice. .kt/.kts are strangers: Kotlin is
    # routed to the mapllm lane INSTEAD of a deterministic tier.
    assert set(orch.MAPLLM_EXTRA_INCLUDE_EXT) == {".kt", ".kts"}
    for ext in orch.MAPLLM_EXTRA_INCLUDE_EXT:
        repo = tmp_path / f"repo{ext.replace('.', '_')}"
        repo.mkdir()
        (repo / f"thing{ext}").write_text("x\n", encoding="utf-8")
        plan = orch.plan(str(repo), out=str(tmp_path / f"out{ext.replace('.', '_')}"))
        assert mapllm._stranger_extension_groups(plan) == ((ext, 1),), ext


# ===========================================================================
# 4. bootstrap_mapllm -- THE STATE MACHINE, no LLM anywhere. A fake
#    run_scan that writes REAL files exactly where the real pipeline
#    would, so _pending_stage/the results-file checks read them back
#    through the conductor's own real code, never an assigned value.
# ===========================================================================


class _FakeScanResult:
    __slots__ = ("run_dir", "returncode", "stdout")

    def __init__(self, run_dir, returncode, stdout):
        self.run_dir = run_dir
        self.returncode = returncode
        self.stdout = stdout


class FakeScanChild:
    """A stand-in for orch.run_scan that honours the SAME resumable
    contract the real pipeline does over a FIXED run_dir: given no
    run_dir it allocates one (once); given a run_dir it scans back INTO
    it. Whether it advances is decided by READING the real files this
    fake itself writes and the files a harvest/direct-door step writes
    back -- never a counter the test manipulates directly.

    pending/ ACCUMULATES one script per stage a run has ever paused at:
    the real engine (pipeline.py) NEVER deletes a
    pending/<stage>.workflow.js once written. So this fake writes a NEW
    stage's own script and leaves every earlier one exactly where it was,
    matching the real artifact shape _pending_stage must filter
    correctly; a fake that deleted the previous script would hide a
    filtering bug, since _pending_stage would never see more than one
    script at a time."""

    def __init__(self, out_dir, stages):
        self.out_dir = Path(out_dir)
        self.stages = list(stages)
        self.calls = []

    def __call__(self, plan, run_dir=None):
        self.calls.append(run_dir)
        rd = Path(run_dir) if run_dir is not None else (self.out_dir / "run-0")
        rd.mkdir(parents=True, exist_ok=True)
        (rd / "pending").mkdir(exist_ok=True)
        (rd / "results").mkdir(exist_ok=True)
        done = [s for s in self.stages if (rd / "results" / f"{s}.json").exists()]
        remaining = [s for s in self.stages if s not in done]
        if not remaining:
            _write_minimal_complete_run(rd)
            return _FakeScanResult(rd, 0, f"scan complete: {rd / 'map' / 'draft_map.json'}")
        stage = remaining[0]
        script = rd / "pending" / f"{stage}.workflow.js"
        if not script.exists():   # never re-written, never deleted -- write ONCE
            script.write_text("// stub\n", encoding="utf-8")
        return _FakeScanResult(rd, 3, f"stage {stage!r} is awaiting LLM results.")


def _write_minimal_complete_run(run_dir):
    """The smallest artifact set load.load_run() reads back into a real
    (non-damaged) MapModel -- an EMPTY, valid run, never a hand-built
    model object. It creates both run_dir/map/ and run_dir/results/
    itself, so every caller can rely on it alone for what a minimal
    complete run needs on disk."""
    (run_dir / "map").mkdir(exist_ok=True)
    (run_dir / "results").mkdir(exist_ok=True)
    (run_dir / "inventory.json").write_text(
        json.dumps({"manifest": []}), encoding="utf-8", newline="\n")
    (run_dir / "results" / "symbols.json").write_text(
        json.dumps({"files": []}), encoding="utf-8", newline="\n")
    (run_dir / "results" / "edges.json").write_text(
        json.dumps({}), encoding="utf-8", newline="\n")
    (run_dir / "map" / "draft_map.json").write_text(
        json.dumps({"units": []}), encoding="utf-8", newline="\n")


def _plain_repo(tmp_path, name="repo"):
    repo = tmp_path / name
    repo.mkdir()
    (repo / "app.py").write_text("x = 1\n", encoding="utf-8")
    return repo


def test_bootstrap_mapllm_returns_immediately_when_the_first_scan_completes(tmp_path):
    """No pending stages at all -- the boot scan itself reports complete.
    No harvest spawner is ever called."""
    repo = _plain_repo(tmp_path)
    plan = orch.plan(str(repo), out=str(tmp_path / "out"))
    fake_scan = FakeScanChild(plan.out_dir, stages=[])
    harvest_calls = []

    def refuse_harvest(*a, **kw):
        harvest_calls.append((a, kw))
        raise AssertionError("no stage is pending -- harvest must never be called")

    result, model = mapllm.bootstrap_mapllm(
        plan, run_scan=fake_scan, spawn_harvest=refuse_harvest,
        sleep=_BoundedSleep(max_calls=20), print_fn=lambda s: None)
    assert result.returncode == 0
    assert harvest_calls == []
    assert model is not None


def test_bootstrap_mapllm_harvests_via_the_incoming_journal_door(tmp_path):
    """The manual loop, automated: awaiting extract -> the test places the
    journal at the DOCUMENTED incoming/ path -> the conductor spawns the
    harvest child (a fake here, recording its own call) -> the harvest
    fake writes results/extract.json (as a REAL `ambitgraph harvest`
    child would) -> the next scan reads that file back and advances to
    complete (no more stages configured). REVERT-RED: if
    bootstrap_mapllm's own results/incoming poll were removed, this test
    fails DETERMINISTICALLY via _BoundedSleep's own ceiling (never a real
    hang -- this tree carries no pytest-timeout dependency)."""
    repo = _plain_repo(tmp_path)
    plan = orch.plan(str(repo), out=str(tmp_path / "out"))
    fake_scan = FakeScanChild(plan.out_dir, stages=["extract"])
    harvest_calls = []

    def fake_harvest(plan_, run_dir, stage, journal_path):
        harvest_calls.append((run_dir, stage, journal_path))
        assert journal_path.exists()  # the caller must place it before harvesting
        (Path(run_dir) / "results" / f"{stage}.json").write_text(
            json.dumps({"units": []}), encoding="utf-8", newline="\n")
        return mapllm.HarvestChildResult(0, "harvested\n", "")

    watched = {"n": 0}

    def place_the_journal_once_watching_starts(seconds):
        # sleep() is the poll seam -- the FIRST call means the conductor
        # is now watching; place the journal so the NEXT poll finds it.
        watched["n"] += 1
        if watched["n"] == 1:
            run_dir = fake_scan.calls[-1] or (plan.out_dir / "run-0")
            run_dir = Path(run_dir)
            stage = mapllm._pending_stage(run_dir)
            journal = mapllm._incoming_journal_path(run_dir, stage)
            journal.parent.mkdir(parents=True, exist_ok=True)
            journal.write_text('{"type":"result"}\n', encoding="utf-8")

    result, model = mapllm.bootstrap_mapllm(
        plan, run_scan=fake_scan, spawn_harvest=fake_harvest,
        sleep=_BoundedSleep(place_the_journal_once_watching_starts, max_calls=50),
        print_fn=lambda s: None)

    assert result.returncode == 0
    assert len(harvest_calls) == 1
    assert harvest_calls[0][1] == "extract"
    assert model is not None
    # every scan after the first resumed the SAME run_dir -- never rotated
    resumed_dirs = {d for d in fake_scan.calls if d is not None}
    assert len(resumed_dirs) == 1


def test_bootstrap_mapllm_advances_without_a_harvest_when_results_are_written_directly(
        tmp_path):
    """THE DIRECT DOOR: the user's own assistant (or, here, the test
    standing in for it) writes results/<stage>.json directly -- the
    conductor must advance WITHOUT ever calling spawn_harvest."""
    repo = _plain_repo(tmp_path)
    plan = orch.plan(str(repo), out=str(tmp_path / "out"))
    fake_scan = FakeScanChild(plan.out_dir, stages=["extract"])

    def refuse_harvest(*a, **kw):
        raise AssertionError("the direct door was used -- harvest must never be called")

    watched = {"n": 0}

    def place_results_directly_once_watching_starts(seconds):
        watched["n"] += 1
        if watched["n"] == 1:
            run_dir = Path(fake_scan.calls[-1] or (plan.out_dir / "run-0"))
            stage = mapllm._pending_stage(run_dir)
            (run_dir / "results" / f"{stage}.json").write_text(
                json.dumps({"units": []}), encoding="utf-8", newline="\n")

    result, model = mapllm.bootstrap_mapllm(
        plan, run_scan=fake_scan, spawn_harvest=refuse_harvest,
        sleep=_BoundedSleep(place_results_directly_once_watching_starts, max_calls=50),
        print_fn=lambda s: None)
    assert result.returncode == 0
    assert model is not None


def test_bootstrap_mapllm_advances_through_two_stages_in_order(tmp_path):
    """extract THEN cluster -- the loop must not skip a stage, and must
    resume the SAME run_dir across both."""
    repo = _plain_repo(tmp_path)
    plan = orch.plan(str(repo), out=str(tmp_path / "out"))
    fake_scan = FakeScanChild(plan.out_dir, stages=["extract", "cluster"])
    seen_stages = []

    def fake_harvest(plan_, run_dir, stage, journal_path):
        seen_stages.append(stage)
        (Path(run_dir) / "results" / f"{stage}.json").write_text(
            json.dumps({"units": []}), encoding="utf-8", newline="\n")
        return mapllm.HarvestChildResult(0, "", "")

    def place_the_journal(seconds):
        run_dir = Path(fake_scan.calls[-1] or (plan.out_dir / "run-0"))
        stage = mapllm._pending_stage(run_dir)
        journal = mapllm._incoming_journal_path(run_dir, stage)
        if not journal.exists():
            journal.parent.mkdir(parents=True, exist_ok=True)
            journal.write_text('{"type":"result"}\n', encoding="utf-8")

    result, model = mapllm.bootstrap_mapllm(
        plan, run_scan=fake_scan, spawn_harvest=fake_harvest,
        sleep=_BoundedSleep(place_the_journal, max_calls=50), print_fn=lambda s: None)
    assert result.returncode == 0
    assert seen_stages == ["extract", "cluster"]
    resumed_dirs = {d for d in fake_scan.calls if d is not None}
    assert len(resumed_dirs) == 1


def test_bootstrap_mapllm_refuses_honestly_when_no_stage_is_pending(tmp_path):
    """A returncode-3 scan that names no pending stage is a shape the
    pipeline is never supposed to produce -- the conductor refuses in
    plain words rather than guessing which stage to harvest.
    REVERT-RED: remove the `if stage is None: raise` guard in
    _advance_from and this test's pytest.raises never fires (the loop
    instead crashes later on a None-stage path variable)."""
    repo = _plain_repo(tmp_path)
    plan = orch.plan(str(repo), out=str(tmp_path / "out"))

    def broken_scan(plan_, run_dir=None):
        rd = Path(run_dir) if run_dir is not None else (plan.out_dir / "run-0")
        rd.mkdir(parents=True, exist_ok=True)
        (rd / "results").mkdir(exist_ok=True)
        # NO pending/ dir at all -- the corrupted shape
        return _FakeScanResult(rd, 3, "stage 'extract' is awaiting LLM results.")

    with pytest.raises(mapllm.MapllmProtocolError):
        mapllm.bootstrap_mapllm(plan, run_scan=broken_scan,
                                spawn_harvest=lambda *a, **k: None,
                                sleep=_BoundedSleep(max_calls=20), print_fn=lambda s: None)


def test_bootstrap_mapllm_raises_when_the_harvest_child_fails(tmp_path):
    """A harvest child that exits non-zero must stop the loop with a
    named, plain-words exception -- never silently retried, never
    swallowed. REVERT-RED: stop checking hv.returncode in _advance_from
    and this test's pytest.raises never fires."""
    repo = _plain_repo(tmp_path)
    plan = orch.plan(str(repo), out=str(tmp_path / "out"))
    fake_scan = FakeScanChild(plan.out_dir, stages=["extract"])

    def failing_harvest(plan_, run_dir, stage, journal_path):
        return mapllm.HarvestChildResult(1, "", "refused: bad journal")

    def place_the_journal(seconds):
        run_dir = Path(fake_scan.calls[-1] or (plan.out_dir / "run-0"))
        stage = mapllm._pending_stage(run_dir)
        journal = mapllm._incoming_journal_path(run_dir, stage)
        if not journal.exists():
            journal.parent.mkdir(parents=True, exist_ok=True)
            journal.write_text('{"type":"result"}\n', encoding="utf-8")

    with pytest.raises(mapllm.MapllmHarvestFailed) as exc_info:
        mapllm.bootstrap_mapllm(
            plan, run_scan=fake_scan, spawn_harvest=failing_harvest,
            sleep=_BoundedSleep(place_the_journal, max_calls=50), print_fn=lambda s: None)
    assert exc_info.value.stage == "extract"
    assert "refused: bad journal" in exc_info.value.tail


def test_bootstrap_mapllm_refuses_when_a_harvest_makes_no_progress(tmp_path):
    """THE LIVELOCK GUARD: a harvest child that reports success (rc=0)
    but writes NO results/<stage>.json (a silent no-op) -- or a
    direct-door write to the wrong path -- must never spin forever
    re-harvesting the SAME stage. The conductor detects the pending stage
    is UNCHANGED after a harvest/direct-door step and refuses honestly;
    an edit that stopped checking a harvest for actual progress is caught
    by THIS test, not by a hang.
    REVERT-RED: drop the `if stage == last_stage: raise` guard in
    _advance_from -- this test's pytest.raises never fires, and instead
    _BoundedSleep's own ceiling fires first (a wedge caught
    deterministically, never a real hang -- see its own docstring)."""
    repo = _plain_repo(tmp_path)
    plan = orch.plan(str(repo), out=str(tmp_path / "out"))
    fake_scan = FakeScanChild(plan.out_dir, stages=["extract"])

    def no_op_harvest(plan_, run_dir, stage, journal_path):
        # reports success but writes NOTHING -- the silent-skip class
        return mapllm.HarvestChildResult(0, "", "")

    def place_the_journal(seconds):
        run_dir = Path(fake_scan.calls[-1] or (plan.out_dir / "run-0"))
        stage = mapllm._pending_stage(run_dir)
        journal = mapllm._incoming_journal_path(run_dir, stage)
        if not journal.exists():
            journal.parent.mkdir(parents=True, exist_ok=True)
            journal.write_text('{"type":"result"}\n', encoding="utf-8")

    with pytest.raises(mapllm.MapllmProtocolError) as exc_info:
        mapllm.bootstrap_mapllm(
            plan, run_scan=fake_scan, spawn_harvest=no_op_harvest,
            sleep=_BoundedSleep(place_the_journal, max_calls=50), print_fn=lambda s: None)
    assert "extract" in str(exc_info.value)


def test_bootstrap_mapllm_sets_mapllm_stranger_groups_on_the_plan(tmp_path):
    """bootstrap_mapllm must set plan.mapllm_stranger_groups BEFORE its
    first scan -- read fail-closed later by serve.MapState. Pinned here at
    the Plan level (not the served page) so this test needs no real
    render. Carries the detected (ext, count) pairs, not a bare bool; the
    fixture's stranger is ".kt", a grammarless extension."""
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "main.kt").write_text("fun main() {}\n", encoding="utf-8")
    plan = orch.plan(str(repo), out=str(tmp_path / "out"))
    assert plan.mapllm_stranger_groups == ()  # the Plan's own honest default
    fake_scan = FakeScanChild(plan.out_dir, stages=[])
    mapllm.bootstrap_mapllm(plan, run_scan=fake_scan,
                            spawn_harvest=lambda *a, **k: None,
                            sleep=_BoundedSleep(max_calls=20), print_fn=lambda s: None)
    assert plan.mapllm_stranger_groups == ((".kt", 1),)


def test_bootstrap_mapllm_prints_the_watching_sentence_and_reuses_scan_stdout(tmp_path):
    """Every sentence this module authors is a registry constant
    (reg.MAPLLM_WATCHING); the scan child's own stdout (the stage name,
    the script path, the cost band) is reused verbatim, never
    re-derived."""
    repo = _plain_repo(tmp_path)
    plan = orch.plan(str(repo), out=str(tmp_path / "out"))
    fake_scan = FakeScanChild(plan.out_dir, stages=["extract"])
    printed = []

    def fake_harvest(plan_, run_dir, stage, journal_path):
        (Path(run_dir) / "results" / f"{stage}.json").write_text(
            json.dumps({"units": []}), encoding="utf-8", newline="\n")
        return mapllm.HarvestChildResult(0, "", "")

    def place_the_journal(seconds):
        run_dir = Path(fake_scan.calls[-1] or (plan.out_dir / "run-0"))
        stage = mapllm._pending_stage(run_dir)
        journal = mapllm._incoming_journal_path(run_dir, stage)
        if not journal.exists():
            journal.parent.mkdir(parents=True, exist_ok=True)
            journal.write_text('{"type":"result"}\n', encoding="utf-8")

    mapllm.bootstrap_mapllm(
        plan, run_scan=fake_scan, spawn_harvest=fake_harvest,
        sleep=_BoundedSleep(place_the_journal, max_calls=50), print_fn=printed.append)
    joined = "\n".join(printed)
    assert "stage 'extract' is awaiting LLM results." in joined  # the reused scan stdout
    assert "watching for stage" in joined
    assert "harvested stage 'extract'" in joined


def test_the_reprinted_scan_output_leaves_out_the_steps_this_command_takes_itself(
        mini_repo, no_git, tmp_path, capsys):
    """The scan closes with three steps for a person: run the script, harvest
    its journal, re-run the scan. ambit mapllm harvests and re-runs the scan
    itself, so its reprint of the scan's output keeps the stage line and the
    script path and leaves the other two steps out. The scan output here is
    the real `ambit scan` output, so the test also fails when those two lines
    change their opening words."""
    from ambitgraph.cli import main
    assert main(["scan", str(mini_repo), "--out", str(tmp_path / "scan")]) == 3
    real_stdout = capsys.readouterr().out
    assert "  3. re-run this same scan command to advance." in real_stdout

    repo = _plain_repo(tmp_path, name="mapped")
    plan = orch.plan(str(repo), out=str(tmp_path / "out"))
    fake_scan = FakeScanChild(plan.out_dir, stages=["extract"])

    def scan_printing_the_real_output(plan_, run_dir=None):
        result = fake_scan(plan_, run_dir=run_dir)
        if result.returncode == 3:
            result.stdout = real_stdout
        return result

    def fake_harvest(plan_, run_dir, stage, journal_path):
        (Path(run_dir) / "results" / f"{stage}.json").write_text(
            json.dumps({"units": []}), encoding="utf-8", newline="\n")
        return mapllm.HarvestChildResult(0, "", "")

    def place_the_journal(seconds):
        run_dir = Path(fake_scan.calls[-1] or (plan.out_dir / "run-0"))
        stage = mapllm._pending_stage(run_dir)
        if stage is None:
            return
        journal = mapllm._incoming_journal_path(run_dir, stage)
        journal.parent.mkdir(parents=True, exist_ok=True)
        journal.write_text('{"type":"result"}\n', encoding="utf-8")

    printed = []
    mapllm.bootstrap_mapllm(
        plan, run_scan=scan_printing_the_real_output, spawn_harvest=fake_harvest,
        sleep=_BoundedSleep(place_the_journal, max_calls=50), print_fn=printed.append)
    joined = "\n".join(printed)
    assert "stage 'extract' is awaiting LLM results." in joined
    assert "  1. run the workflow script:" in joined
    assert "harvest its journal" not in joined
    assert "re-run this same scan command" not in joined


# ===========================================================================
# 5. THE SERVE FLAVOR -- orchestrate.py's default_out_dir/repo_slug and
#    daemon.py's own read of two independent serve.json records
# ===========================================================================


def test_map_and_mapllm_out_dirs_never_collide_for_the_same_repo(tmp_path):
    """THE SERVE FLAVOR: `ambit map` and `ambit
    mapllm` on the SAME repository must resolve to two DIFFERENT out
    dirs, so their two serve.json records -- and therefore
    --stop/--status -- never cross-wire. REVERT-RED: the shared-slug
    collision -- drop repo_slug's own `flavor` parameter (or stop passing
    it through default_out_dir) and this assertion fails, both calls
    landing on the byte-identical path."""
    repo = tmp_path / "repo"
    repo.mkdir()
    map_out = orch.default_out_dir(repo, platform="win32", env={})
    mapllm_out = orch.default_out_dir(repo, platform="win32", env={}, flavor="mapllm")
    assert map_out != mapllm_out
    assert mapllm_out.name == map_out.name + "-mapllm"
    assert mapllm_out.parent == map_out.parent  # same AmbitGraph root, different slug


def test_default_out_dir_flavor_none_matches_the_omitted_flavor(tmp_path):
    """`ambit map`'s own posture: flavor=None (the default) and simply
    omitting the parameter must produce the IDENTICAL path, so the flavor
    parameter leaves `ambit map`'s out-dir as it is."""
    repo = tmp_path / "repo"
    repo.mkdir()
    with_none = orch.default_out_dir(repo, platform="win32", env={}, flavor=None)
    omitted = orch.default_out_dir(repo, platform="win32", env={})
    assert with_none == omitted


def test_plan_explicit_out_ignores_flavor(tmp_path):
    """An explicit --out always wins, regardless of flavor -- flavor only
    ever affects the COMPUTED default."""
    out_dir = tmp_path / "my-own-out"
    (tmp_path / "repo").mkdir(exist_ok=True)
    p1 = orch.plan(str(tmp_path / "repo"), out=str(out_dir))
    p2 = orch.plan(str(tmp_path / "repo"), out=str(out_dir), flavor="mapllm")
    assert p1.out_dir == p2.out_dir == out_dir.resolve()


def _write_serve_json(out_dir, pid, port, repo="r", token="tok"):
    out_dir.mkdir(parents=True, exist_ok=True)
    data = {"v": 1, "pid": pid, "port": port, "repo": repo, "token": token}
    (out_dir / daemon.SERVE_FILENAME).write_text(json.dumps(data), encoding="utf-8")


def test_map_and_mapllm_serve_records_never_cross_read(tmp_path):
    """Two real serve.json records, one per flavor's own REAL out dir --
    computed through orch.default_out_dir(repo, flavor=...) itself, never
    a hand-picked literal path: two literal paths like tmp_path/"map-out"
    and tmp_path/"mapllm-out" prove nothing about the flavor mechanism --
    they would stay two different directories even if repo_slug's own
    `flavor` parameter were deleted entirely, so they could never go red
    on that revert.
    daemon.read_serve_file against one directory must never return the
    OTHER directory's own pid/port.
    REVERT-RED: drop repo_slug's own `flavor` parameter (or stop
    threading it through default_out_dir) -- map_out and llm_out then
    compute to the SAME path, the second _write_serve_json call below
    silently overwrites the first record, and this test's assertions on
    map_out's own values fail."""
    repo = tmp_path / "repo"
    repo.mkdir()
    # The Windows branch reads its base folder from LOCALAPPDATA, so a base
    # under tmp_path keeps both records inside this test's own folder on any
    # system and never in the real home.
    env = {"LOCALAPPDATA": str(tmp_path / "local-app-data")}
    map_out = orch.default_out_dir(repo, platform="win32", env=env)
    llm_out = orch.default_out_dir(repo, platform="win32", env=env, flavor="mapllm")
    assert map_out != llm_out  # the structural guarantee this test's real point rests on
    assert tmp_path in map_out.parents and tmp_path in llm_out.parents

    _write_serve_json(map_out, pid=111, port=1111)
    _write_serve_json(llm_out, pid=222, port=2222)

    map_rec = daemon.read_serve_file(map_out)
    llm_rec = daemon.read_serve_file(llm_out)
    assert map_rec["pid"] == 111 and map_rec["port"] == 1111
    assert llm_rec["pid"] == 222 and llm_rec["port"] == 2222


def test_run_scan_resumes_the_given_run_dir_instead_of_rotating(tmp_path):
    """orch.run_scan's `run_dir=` parameter, over a REAL scan
    subprocess (the same posture every other orch.run_scan test in this
    suite takes, e.g. test_map_serve.py's): a
    second call naming the FIRST call's own run_dir must scan INTO that
    same directory again -- the pipeline's own resumable state machine
    advancing in place -- never allocate a fresh run-* dir the way every
    call without it does. REVERT-RED: drop the `run_dir=` parameter
    entirely and this second call raises TypeError (an unexpected keyword
    argument) rather than returning a matching run_dir."""
    import shutil
    repo = tmp_path / "repo"
    shutil.copytree(MAP_REPO, repo)
    p = orch.plan(str(repo), out=str(tmp_path / "out"))
    first = orch.run_scan(p)
    second = orch.run_scan(p, run_dir=first.run_dir)
    assert second.run_dir == first.run_dir
    # a resumed run is not a NEW run entering the out dir's rotation
    assert second.pruned == ()


def test_run_scan_timeout_never_deletes_a_resumed_run_dir(tmp_path, monkeypatch):
    """A TIMEOUT on a RESUMED scan must never delete the run_dir -- it may
    already carry earlier stages' harvested results (the whole point of
    resuming); only a FRESH (non-resumed) run_dir is safe to discard on a
    timeout, since nothing of value was in it yet. REVERT-RED: drop the
    `if not resuming:` guard around the rmtree call in orch.run_scan's
    TimeoutExpired handler -- this resumed dir is then deleted and the
    final assertions fail."""
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "app.py").write_text("x = 1\n", encoding="utf-8")
    p = orch.plan(str(repo), out=str(tmp_path / "out"))
    run_dir = tmp_path / "out" / "run-resumed"
    (run_dir / "results").mkdir(parents=True)
    (run_dir / "results" / "extract.json").write_text("{}", encoding="utf-8")

    def timeout_run(argv, **kwargs):
        raise subprocess.TimeoutExpired(cmd=argv, timeout=kwargs.get("timeout"))

    monkeypatch.setattr(orch.subprocess, "run", timeout_run)
    with pytest.raises(orch.ScanFailed):
        orch.run_scan(p, run_dir=run_dir, timeout=0.01)
    assert run_dir.exists()
    assert (run_dir / "results" / "extract.json").exists()


# ===========================================================================
# 6. CLI wiring -- ambitgraph/cli.py's own `mapllm` parser row
# ===========================================================================


def test_mapllm_parser_row_carries_maps_own_flags_with_the_same_defaults():
    from ambitgraph.cli import build_parser
    args = build_parser().parse_args(["mapllm", "some/repo"])
    assert args.cmd == "mapllm"
    assert args.repo == "some/repo"
    assert args.port is None
    assert args.out is None
    assert args.config is None
    assert args.no_open is False
    assert args.once is False
    assert args.patience is False
    assert args.stop is False
    assert args.status is False
    assert args.foreground is False
    # Compared against the map package's own number rather than a literal
    # repeated here: two literals pin two copies and neither pins that they
    # agree.
    from ambit_map import daemon as dmn
    assert args.idle_minutes == dmn.PRODUCT_IDLE_MINUTES


def test_mapllm_help_text_never_says_customer():
    from ambitgraph.cli import build_parser
    import io
    import contextlib
    parser = build_parser()
    sub = next(a for a in parser._actions
               if hasattr(a, "choices") and "mapllm" in (a.choices or {}))
    llm_parser = sub.choices["mapllm"]
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        with pytest.raises(SystemExit):
            llm_parser.parse_args(["--help"])
    assert "customer" not in buf.getvalue().lower()


def test_mapllm_dispatches_to_cmd_mapllm(monkeypatch):
    """main()'s own dispatch arm -- placed BEFORE the fallthrough refusal
    (a separate pin, tests/test_cli.py)."""
    import ambitgraph.cli as cli_mod
    calls = []
    monkeypatch.setattr(cli_mod, "_cmd_mapllm", lambda args: calls.append(args) or 0)
    rc = cli_mod.main(["mapllm", "some/repo", "--once", "--no-open"])
    assert rc == 0
    assert len(calls) == 1
    assert calls[0].repo == "some/repo"


# ===========================================================================
# 6b. cmd_mapllm END TO END -- these pins drive cmd_mapllm ITSELF (never
# library.render_library or orch.plan in isolation), so deleting
# flavor="mapllm"/cmd_name="mapllm"/extra_include_ext at its call sites
# turns them red.
# ===========================================================================


def _mapllm_ns(repo, out, port=None, config=None, no_open=True, once=False,
               foreground=False, patience=False, idle_minutes=0, stop=False,
               status=False):
    return argparse.Namespace(repo=str(repo), port=port, out=str(out) if out else None,
                              config=config, no_open=no_open, once=once,
                              foreground=foreground, patience=patience,
                              idle_minutes=idle_minutes, stop=stop, status=status)


def _fake_full_scan_result(out_dir):
    """A REAL orch.ScanResult -- all 13 slots, never the 3-slot
    _FakeScanResult stub -- over a minimal complete run.

    cmd_mapllm's --once branch calls srv.render_once(plan, result, model)
    and orch.greeting(result, model) unfaked, and both read fields the
    3-slot stub never carries (files, census, seconds, exclude_dirs,
    fp_before, preflight_files, envelope); building the REAL class with
    sane values lets them run to completion, so the test reaches the one
    thing it pins. `rd` is created before _write_minimal_complete_run(rd)
    writes into it."""
    rd = Path(out_dir) / "run-0"
    rd.mkdir(parents=True, exist_ok=True)
    _write_minimal_complete_run(rd)
    return orch.ScanResult(run_dir=rd, returncode=0, seconds=0.01, pruned=(),
                           kept=orch.KEEP_RUNS, stdout="scan complete\n", stderr="",
                           files=0, census="0 files", exclude_dirs=(),
                           fp_before=frozenset(), preflight_files=0,
                           envelope=orch.ENVELOPE_FILES)


def test_cmd_mapllm_once_wires_extra_include_ext_into_the_generated_config(
        tmp_path, monkeypatch):
    """THE --once BRANCH's orch.plan() CALL SITE must pass
    extra_include_ext, or the generated config admits none of the
    stranger extensions the help text promises to read. Driven through
    cmd_mapllm itself (the --once branch) with the REAL orch.plan -- only orch.run_scan is
    faked (via a REAL, fully-populated orch.ScanResult, see
    _fake_full_scan_result's own docstring for why that matters), so the
    GENERATED product config this call writes to disk is the real
    artifact a real `ambit mapllm` run would produce.

    cmd_mapllm has three orch.plan() call sites; the default and
    --foreground branches' own sites are pinned separately, by
    test_cmd_mapllm_default_branch_wires_flavor_cmd_name_and_extra_include_ext
    and test_cmd_mapllm_foreground_wires_flavor_and_extra_include_ext.
    REVERT-RED: drop extra_include_ext=orch.MAPLLM_EXTRA_INCLUDE_EXT from
    THIS branch's own orch.plan() call (the --once branch specifically)
    and this assertion fails -- the generated config's include_ext stays
    the engine's bare default, missing every stranger extension."""
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "main.c").write_text("int main(){return 0;}\n", encoding="utf-8")

    def fake_run_scan(plan, run_dir=None):
        return _fake_full_scan_result(plan.out_dir)

    monkeypatch.setattr(orch, "run_scan", fake_run_scan)

    ns = _mapllm_ns(repo, tmp_path / "out", once=True)
    rc = mapllm.cmd_mapllm(ns)
    assert rc == 0
    cfg = json.loads((tmp_path / "out" / orch.CONFIG_FILENAME).read_text(encoding="utf-8"))
    assert ".c" in cfg["include_ext"]
    assert ".kt" in cfg["include_ext"]


def test_cmd_mapllm_once_prints_the_assistant_line_right_after_the_greeting(
        tmp_path, monkeypatch, capsys):
    """`ambit mapllm --once` prints its greeting after every stage has run,
    so the line right after it says the assistant read the files and sent
    them to its model provider. The greeting itself is the map's, word for
    word."""
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "main.c").write_text("int main(){return 0;}\n", encoding="utf-8")

    def fake_run_scan(plan, run_dir=None):
        return _fake_full_scan_result(plan.out_dir)

    monkeypatch.setattr(orch, "run_scan", fake_run_scan)
    rc = mapllm.cmd_mapllm(_mapllm_ns(repo, tmp_path / "out", once=True))
    assert rc == 0
    lines = capsys.readouterr().out.splitlines()
    greeting = [i for i, line in enumerate(lines) if line.startswith("AmbitGraph — mapped")]
    assert len(greeting) == 1, lines
    assert "this command sent nothing off your machine" in lines[greeting[0]]
    assert lines[greeting[0] + 1] == (
        "your assistant read the files each stage listed and sent them to its "
        "own model provider (DATA-FLOW.md says which)")
    assert lines[greeting[0] + 1] == reg.MAPLLM_ASSISTANT_READ


def test_cmd_mapllm_default_branch_wires_flavor_cmd_name_and_extra_include_ext(
        tmp_path, monkeypatch):
    """THE WIRING PIN: drives cmd_mapllm's own DEFAULT (detached-launch)
    branch with a spy fake that FORWARDS to the real orch.plan (so the
    generated config on disk is real too) and a recording fake for
    daemon.launch (never the real one -- that would spawn a real detached
    child), proving all the kwargs the plan/launch layer needs actually
    arrive at their real call sites -- including the LIVE "... mapllm"
    stop-instruction string.
    REVERT-RED: drop any one of flavor="mapllm"/cmd_name="mapllm"/
    extra_include_ext=orch.MAPLLM_EXTRA_INCLUDE_EXT, or change the literal
    " mapllm" suffix cmd_mapllm builds its own `cmd=` from, and the
    matching assertion below fails."""
    repo = tmp_path / "repo"
    repo.mkdir()

    real_plan = orch.plan
    captured_plan_kwargs = {}

    def spy_plan(*a, **kw):
        captured_plan_kwargs.update(kw)
        return real_plan(*a, **kw)

    captured_launch_kwargs = {}

    def fake_launch(args, out_dir, repo_, idle_minutes, **kw):
        captured_launch_kwargs.update(kw)
        return 0, [], None

    monkeypatch.setattr(orch, "plan", spy_plan)
    monkeypatch.setattr(daemon, "launch", fake_launch)

    ns = _mapllm_ns(repo, tmp_path / "out", once=False, foreground=False)
    rc = mapllm.cmd_mapllm(ns)
    assert rc == 0
    assert captured_plan_kwargs.get("flavor") == "mapllm"
    assert captured_plan_kwargs.get("extra_include_ext") == orch.MAPLLM_EXTRA_INCLUDE_EXT
    assert captured_launch_kwargs.get("cmd_name") == "mapllm"
    assert captured_launch_kwargs.get("cmd", "").endswith(" mapllm")
    assert "mapllm" in captured_launch_kwargs.get("cmd", "")


class _FakeThread:
    """A stand-in for threading.Thread -- records target/args/kwargs,
    NEVER spawns a real OS thread (start() is a recorded no-op). As a
    conductor thread stub it proves cmd_mapllm launches
    the conductor as a background thread and binds/serves WITHOUT ever
    waiting for that thread to finish, deterministically -- no real
    concurrency, no flakiness, nothing to join()."""

    instances = []

    def __init__(self, target=None, args=(), kwargs=None, daemon=None, name=None):
        self.target = target
        self.args = args
        self.kwargs = kwargs or {}
        self.daemon = daemon
        self.name = name
        self.started = False
        _FakeThread.instances.append(self)

    def start(self):
        self.started = True


def test_cmd_mapllm_foreground_binds_before_the_first_stage_completes(
        tmp_path, monkeypatch, capsys):
    """SERVE FIRST, CONDUCT BESIDE: the --foreground path must bind/serve
    on the FIRST scan's own result (awaiting is fine) WITHOUT ever
    waiting for the conductor loop to reach completion. A fake
    threading.Thread (never a real OS thread) proves the conductor is
    launched as a background thread and started, while srv.serve is
    called with the AWAITING result, never a completed one.

    Also pins: MAPLLM_WATCHING reaches the printed terminal lines (the
    user must see it in their terminal, never only in a log).

    REVERT-RED: run bootstrap_mapllm to completion and THEN serve --
    srv.serve is never called with a returncode-3 result at all (this
    fake scan never advances, so that shape would wait inside
    bootstrap_mapllm's own poll loop; _BoundedSleep patched
    onto mapllm's own `_sleep` seam below turns that hang into a
    deterministic RuntimeError instead of a real one)."""
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "app.py").write_text("x = 1\n", encoding="utf-8")

    # Defensive net (see this test's own REVERT-RED note): the CORRECT
    # implementation never calls _sleep anywhere in this test at all (the
    # conductor thread is stubbed out and never actually runs), so this
    # patch changes nothing for the passing case -- it only turns a
    # revert-induced hang into a fast, deterministic failure. Patches
    # mapllm's own `_sleep` NAME, never stdlib time.sleep process-wide -- that would also
    # freeze pytest's own internals and any other code running during
    # this same test.
    monkeypatch.setattr(mapllm, "_sleep", _BoundedSleep(max_calls=20))

    _FakeThread.instances.clear()
    monkeypatch.setattr(mapllm.threading, "Thread", _FakeThread)
    monkeypatch.setattr(daemon, "already_running", lambda out_dir, repo_: (None, None, None, None))

    run_dir = tmp_path / "out" / "run-0"
    (run_dir / "pending").mkdir(parents=True)
    (run_dir / "pending" / "extract.workflow.js").write_text("// stub\n", encoding="utf-8")
    (run_dir / "results").mkdir()
    (run_dir / "inventory.json").write_text(json.dumps({"manifest": []}), encoding="utf-8")
    (run_dir / "results" / "symbols.json").write_text(json.dumps({"files": []}),
                                                        encoding="utf-8")
    awaiting_result = _FakeScanResult(run_dir, 3, "stage 'extract' is awaiting LLM results.")

    monkeypatch.setattr(orch, "run_scan", lambda plan, run_dir=None: awaiting_result)

    served = {}

    def fake_serve(plan, result, model, port=None, open_browser=True,
                   idle_minutes=0, on_bound=None):
        served["returncode_at_bind"] = result.returncode
        served["model"] = model
        return 0

    monkeypatch.setattr(srv, "serve", fake_serve)
    monkeypatch.setattr(srv, "write_serve_file", lambda *a, **k: None)
    monkeypatch.setattr(srv, "fingerprint_hex", lambda x: "hex")
    monkeypatch.setattr(srv, "run_started_stamp", lambda x: "stamp")

    ns = _mapllm_ns(repo, tmp_path / "out", foreground=True)
    rc = mapllm.cmd_mapllm(ns)

    assert rc == 0
    assert served["returncode_at_bind"] == 3   # bound on AWAITING, never waited for complete
    assert len(_FakeThread.instances) == 1
    th = _FakeThread.instances[0]
    assert th.started is True
    assert th.target is mapllm._conduct_in_background

    printed = capsys.readouterr().out
    assert "watching for stage" in printed   # reg.MAPLLM_WATCHING's own lead-in
    assert "'extract'" in printed


def test_cmd_mapllm_foreground_already_running_names_mapllm_in_the_refusal(
        tmp_path, monkeypatch, capsys):
    """Pins the LIVE string this module emits at cmd_mapllm's own
    --foreground branch: the already-running refusal must name
    'mapllm' as the way to reach this repo's own running server again."""
    repo = tmp_path / "repo"
    repo.mkdir()

    monkeypatch.setattr(daemon, "already_running",
                        lambda out_dir, repo_: ({"port": 9999}, {"pid": 1}, None, None))

    ns = _mapllm_ns(repo, tmp_path / "out", foreground=True)
    rc = mapllm.cmd_mapllm(ns)
    assert rc == 2
    assert "mapllm" in capsys.readouterr().out


def test_cmd_mapllm_foreground_already_running_prints_the_served_engine(
        tmp_path, monkeypatch, capsys):
    """cmd_mapllm's own disclosed limit: mapllm re-attach never restarts on
    an engine change (that is cmd_map's --foreground path alone), but its
    refusal still tells a reader which engine built the map that is
    already running -- one line, reg.MAPLLM_ENGINE_NOTE, printed before
    the ordinary refusal, whenever already_running() reports the served
    engine differs (reason ENGINE_CHANGED). Fails as the served engine
    string missing from the printed output."""
    repo = tmp_path / "repo"
    repo.mkdir()

    monkeypatch.setattr(
        daemon, "already_running",
        lambda out_dir, repo_: (
            {"port": 9999},
            {"pid": 1, "engine": {"engine": "ambitgraph 0.8.0", "engine_fingerprint": "FP"}},
            daemon.ENGINE_CHANGED, None))

    ns = _mapllm_ns(repo, tmp_path / "out", foreground=True)
    rc = mapllm.cmd_mapllm(ns)
    assert rc == 2
    assert "ambitgraph 0.8.0" in capsys.readouterr().out


def test_cmd_mapllm_foreground_already_running_names_an_older_engine_when_unstamped(
        tmp_path, monkeypatch, capsys):
    """The companion case: a served record from before the engine stamp
    existed carries no "engine" key at all, and already_running() reports
    ENGINE_CHANGED for it (a missing stamp is never a match) -- the
    printed note falls back to "an older engine" rather than crashing on
    a missing key or printing a raw None."""
    repo = tmp_path / "repo"
    repo.mkdir()

    monkeypatch.setattr(daemon, "already_running",
                        lambda out_dir, repo_: ({"port": 9999}, {"pid": 1},
                                                daemon.ENGINE_CHANGED, None))

    ns = _mapllm_ns(repo, tmp_path / "out", foreground=True)
    rc = mapllm.cmd_mapllm(ns)
    assert rc == 2
    assert "an older engine" in capsys.readouterr().out


def test_cmd_mapllm_foreground_already_running_on_a_matching_engine_prints_no_note(
        tmp_path, monkeypatch, capsys):
    """The negative arm: when already_running() reports the served engine
    still matches what is installed (reason None, or the pre-existing
    _WHY_NO_TOKEN reason -- neither is ENGINE_CHANGED or
    ENGINE_UNREADABLE), there is nothing to disclose, so
    MAPLLM_ENGINE_NOTE must not print at all. Fails as the note printed
    when nothing about the engine changed."""
    repo = tmp_path / "repo"
    repo.mkdir()

    monkeypatch.setattr(
        daemon, "already_running",
        lambda out_dir, repo_: (
            {"port": 9999},
            {"pid": 1, "engine": {"engine": "ambitgraph 0.8.0", "engine_fingerprint": "FP"}},
            None, None))

    ns = _mapllm_ns(repo, tmp_path / "out", foreground=True)
    rc = mapllm.cmd_mapllm(ns)
    assert rc == 2
    printed = capsys.readouterr().out
    assert "ambitgraph 0.8.0" not in printed
    assert "built by" not in printed


def test_cmd_mapllm_already_running_names_the_repository_and_out_it_was_given(
        tmp_path, monkeypatch, capsys):
    """The refusal's stop command must find the running map: its state file
    lives under the --out the caller gave, so the command carries that
    --out, and a repository typed with a space is quoted for this machine's
    shell (double quotes on Windows, single quotes elsewhere) so the line
    runs as printed."""
    repo = tmp_path / "my repo"
    repo.mkdir()
    out = tmp_path / "out"

    monkeypatch.setattr(
        daemon, "already_running",
        lambda out_dir, repo_: (
            {"port": 9999},
            {"pid": 1, "engine": {"engine": "ambitgraph 0.8.0", "engine_fingerprint": "FP"}},
            None, None))

    ns = _mapllm_ns(repo, out, foreground=True)
    rc = mapllm.cmd_mapllm(ns)
    assert rc == 2
    printed = capsys.readouterr().out.rstrip("\n")
    # the space in "my repo" means the folder can never be printed bare; the
    # quoted form is spelled by the test, never by the product's own rule
    quoted = quoted_spaced_path(repo)
    assert printed.endswith(' mapllm {0} --out {1} --stop'.format(
        quoted, daemon.typed_word(out))), printed


def test_cmd_mapllm_foreground_wires_flavor_and_extra_include_ext(tmp_path, monkeypatch):
    """The THIRD orch.plan() call site, the same shape as
    test_cmd_mapllm_default_branch_wires_flavor_cmd_name_and_extra_include_ext
    applied to --foreground: a spy_plan that FORWARDS to the real
    orch.plan proves flavor="mapllm" and
    extra_include_ext=orch.MAPLLM_EXTRA_INCLUDE_EXT both arrive at the
    --foreground branch's own orch.plan() call.
    REVERT-RED: drop either kwarg from that call site and the matching
    assertion fails."""
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "app.py").write_text("x = 1\n", encoding="utf-8")

    real_plan = orch.plan
    captured_plan_kwargs = {}

    def spy_plan(*a, **kw):
        captured_plan_kwargs.update(kw)
        return real_plan(*a, **kw)

    monkeypatch.setattr(orch, "plan", spy_plan)
    monkeypatch.setattr(daemon, "already_running", lambda out_dir, repo_: (None, None, None, None))
    monkeypatch.setattr(mapllm.threading, "Thread", _FakeThread)
    _FakeThread.instances.clear()

    def fake_run_scan(plan, run_dir=None):
        return _fake_full_scan_result(plan.out_dir)

    monkeypatch.setattr(orch, "run_scan", fake_run_scan)

    served = {}

    def fake_serve(plan, result, model, port=None, open_browser=True,
                   idle_minutes=0, on_bound=None):
        served["called"] = True
        return 0

    monkeypatch.setattr(srv, "serve", fake_serve)
    monkeypatch.setattr(srv, "write_serve_file", lambda *a, **k: None)
    monkeypatch.setattr(srv, "fingerprint_hex", lambda x: "hex")
    monkeypatch.setattr(srv, "run_started_stamp", lambda x: "stamp")

    ns = _mapllm_ns(repo, tmp_path / "out", foreground=True)
    rc = mapllm.cmd_mapllm(ns)
    assert rc == 0
    assert served.get("called") is True
    assert captured_plan_kwargs.get("flavor") == "mapllm"
    assert captured_plan_kwargs.get("extra_include_ext") == orch.MAPLLM_EXTRA_INCLUDE_EXT


def test_cmd_mapllm_stop_resolves_the_mapllm_flavored_out_dir(tmp_path, monkeypatch):
    """--stop must resolve the
    MAPLLM-FLAVORED out dir (orch.default_out_dir(repo, flavor="mapllm")),
    never the plain `map` one. A recording fake for daemon.stop proves
    which directory cmd_mapllm actually handed it.
    REVERT-RED: drop flavor="mapllm" from the --stop/--status branch's own
    orch.default_out_dir() call and this test's captured out_dir would
    equal the PLAIN map dir instead -- the assertion fails."""
    repo = tmp_path / "repo"
    repo.mkdir()

    captured = {}

    def fake_stop(out_dir, repo_):
        captured["out_dir"] = out_dir
        return 0, "stopped"

    monkeypatch.setattr(daemon, "stop", fake_stop)

    ns = _mapllm_ns(repo, None, stop=True)
    rc = mapllm.cmd_mapllm(ns)
    assert rc == 0

    repo_p = Path(repo).resolve()
    expected_mapllm_dir = orch.default_out_dir(repo_p, flavor="mapllm")
    expected_map_dir = orch.default_out_dir(repo_p)
    assert captured["out_dir"] == expected_mapllm_dir
    assert captured["out_dir"] != expected_map_dir


def test_cmd_mapllm_once_starts_no_conductor_thread(tmp_path, monkeypatch):
    """--once is the ATTENDED loop (bootstrap_mapllm, run in the caller's
    own thread) -- it must never start the background conductor. The test replaces
    mapllm._conduct_in_background with a recorder and asserts nothing
    was started.
    REVERT-RED: make --once's own branch start the background conductor
    too (collapsing the serve-first, conduct-beside split, which belongs
    to --foreground alone) and the recorder sees the call, so the
    assertion fails."""
    repo = tmp_path / "repo"
    repo.mkdir()

    # Watched at the conductor's own door rather than by replacing the
    # thread class. That replacement reaches the SHARED threading module,
    # so every thread anyone starts in this process during the test becomes
    # the stand-in -- including the ones the standard library starts of its
    # own accord, which is not this test's business and is not a conductor.
    started = []
    monkeypatch.setattr(mapllm, "_conduct_in_background",
                        lambda *a, **kw: started.append(a))

    def fake_run_scan(plan, run_dir=None):
        return _fake_full_scan_result(plan.out_dir)

    monkeypatch.setattr(orch, "run_scan", fake_run_scan)

    ns = _mapllm_ns(repo, tmp_path / "out", once=True)
    rc = mapllm.cmd_mapllm(ns)
    assert rc == 0
    assert started == [], "--once started the conductor"


def test_cmd_mapllm_foreground_conductor_does_not_repeat_the_first_watching_line(
        tmp_path, monkeypatch):
    """NO DOUBLE MAPLLM_WATCHING: the main thread already prints the FIRST stage's watching line
    (test_cmd_mapllm_foreground_binds_before_the_first_stage_completes
    pins that); the conductor thread's own _advance_from call must pass
    announce_first=False so it does NOT repeat that exact line for the
    SAME first stage, while still announcing normally on any SUBSEQUENT
    stage change. Driven directly at _conduct_in_background's own level
    (never through a real background thread -- deterministic, no
    concurrency) with a fake run_scan that advances extract -> cluster.
    REVERT-RED: drop announce_first=False from _conduct_in_background's
    own _advance_from call and the FIRST stage's watching line would be
    printed TWICE by this function alone (once for "extract" here, plus
    whatever the caller already printed) -- this test counts occurrences
    of the fixed lead-in text and fails if the first stage's own line
    appears from THIS function's own print_fn."""
    repo = _plain_repo(tmp_path)
    plan = orch.plan(str(repo), out=str(tmp_path / "out"))
    fake_scan = FakeScanChild(plan.out_dir, stages=["extract", "cluster"])
    printed = []

    def fake_harvest(plan_, run_dir, stage, journal_path):
        (Path(run_dir) / "results" / f"{stage}.json").write_text(
            json.dumps({"units": []}), encoding="utf-8", newline="\n")
        return mapllm.HarvestChildResult(0, "", "")

    def place_the_journal(seconds):
        run_dir = Path(fake_scan.calls[-1] or (plan.out_dir / "run-0"))
        stage = mapllm._pending_stage(run_dir)
        journal = mapllm._incoming_journal_path(run_dir, stage)
        if not journal.exists():
            journal.parent.mkdir(parents=True, exist_ok=True)
            journal.write_text('{"type":"result"}\n', encoding="utf-8")

    # The FIRST scan (the boot scan cmd_mapllm's own --foreground branch
    # would already have run, and already have printed ITS OWN watching
    # line for "extract" separately) -- this function only ever sees the
    # SECOND stage onward as genuinely new.
    first_result = fake_scan(plan, run_dir=None)
    mapllm._conduct_in_background(
        plan, first_result.run_dir, first_result, run_scan=fake_scan,
        spawn_harvest=fake_harvest,
        sleep=_BoundedSleep(place_the_journal, max_calls=50), print_fn=printed.append)

    joined = "\n".join(printed)
    assert joined.count("watching for stage 'extract'") == 0   # suppressed -- the caller's job
    assert joined.count("watching for stage 'cluster'") == 1   # a real, new fact -- announced


def test_the_conductor_writes_each_line_to_a_file_backed_stdout_as_it_prints(
        tmp_path, monkeypatch):
    """A detached map's stdout is serve.log, a block-buffered file, and the
    map tells its user to read there which stage it waits for. So each line
    the conductor prints is on disk while it waits for the next stage, not
    only once the process ends. Driven through _conduct_in_background with
    its own default print function and sys.stdout set to an open file."""
    repo = _plain_repo(tmp_path)
    plan = orch.plan(str(repo), out=str(tmp_path / "out"))
    fake_scan = FakeScanChild(plan.out_dir, stages=["extract", "cluster"])
    log = tmp_path / "serve.log"
    on_disk_while_waiting = []

    def fake_harvest(plan_, run_dir, stage, journal_path):
        (Path(run_dir) / "results" / f"{stage}.json").write_text(
            json.dumps({"units": []}), encoding="utf-8", newline="\n")
        return mapllm.HarvestChildResult(0, "", "")

    def read_the_log_then_answer(seconds):
        run_dir = Path(fake_scan.calls[-1] or (plan.out_dir / "run-0"))
        stage = mapllm._pending_stage(run_dir)
        if stage is None:
            return
        if stage == "cluster":
            on_disk_while_waiting.append(log.read_text(encoding="utf-8"))
        journal = mapllm._incoming_journal_path(run_dir, stage)
        journal.parent.mkdir(parents=True, exist_ok=True)
        journal.write_text('{"type":"result"}\n', encoding="utf-8")

    first_result = fake_scan(plan, run_dir=None)
    with open(log, "w", encoding="utf-8") as stream:
        monkeypatch.setattr(sys, "stdout", stream)
        mapllm._conduct_in_background(
            plan, first_result.run_dir, first_result, run_scan=fake_scan,
            spawn_harvest=fake_harvest,
            sleep=_BoundedSleep(read_the_log_then_answer, max_calls=50))
        monkeypatch.undo()
    assert on_disk_while_waiting, "the conductor never waited for the second stage"
    assert "harvested stage 'extract'" in on_disk_while_waiting[0]
    assert "watching for stage 'cluster'" in on_disk_while_waiting[0]


# ===========================================================================
# 7. THE STRANGER-LANGUAGE PAGE SENTENCE
# ===========================================================================


@pytest.fixture(scope="session")
def map_repo_model(tmp_path_factory):
    """A real model over the existing map_repo fixture, through the real
    engine + real loader -- the SAME session-fixture pattern
    tests/test_map_w6_stranger.py's own map_repo_run already establishes.
    No dialects/gap needed: the stranger sentence is independent of both."""
    import shutil
    base = tmp_path_factory.mktemp("mapllm_rider1")
    repo = base / "repo"
    shutil.copytree(MAP_REPO, repo)
    out = base / "out"
    p = orch.plan(str(repo), out=str(out))
    result = orch.run_scan(p)
    return load.load_run(result.run_dir)


def test_the_stranger_language_sentence_never_claims_the_files_are_unread():
    """THE WORDING RULE (the same constraint tests/test_map_w6_stranger.py's
    test_d2_sentence_never_claims_the_files_are_unread pins for its own
    sentence): the sentence must
    never say the files themselves are unread -- only that their
    connections are not yet drawn."""
    rendered = reg.mapllm_stranger_connections_sentence(((".kt", 1),))
    assert "unread" not in rendered.lower()
    assert "connections" in rendered.lower()
