"""Pins for how the conductor finds the stage a run is waiting on.

A paused run leaves a marker file per stage under `pending/`. The conductor
reads that directory to learn which stage needs an answer, and refuses rather
than guesses when the directory does not describe exactly one waiting stage.

The tests fall in three groups, and which group a test is in is a claim about
what it can go red for:

  CORE. Five tests describing how the conductor reads workflow markers. They
  hold for a search over workflow markers alone and for the search over every
  marker alike, so they go red only if the core reading changes.

  GUARDS ON A WRONG SEARCH. Three tests that go red only for a search over
  every marker that does not collapse repeated stage names, does not ignore
  directories, or does not keep the check for an empty stage name. They pin
  nothing about task files; they pin the three ways of reading markers that
  turn a healthy run into a refused one. A search over workflow markers alone
  passes them without trying -- one of them only because such a search never
  reaches the file it is about -- and that is not a weakness in them.

  TASK FILES. One test: a stage marked by a task file is found. A search over
  workflow markers alone fails it.

Nothing here skips. A missing behaviour is a failure with a reason, never a
skipped test that reads as a pass on a report.
"""
from ambit_map import mapllm


def _run(tmp_path, pending=(), results=(), make_pending_dir=True):
    """A run directory holding the named marker files and results files."""
    run_dir = tmp_path / "run-0001"
    if make_pending_dir:
        (run_dir / "pending").mkdir(parents=True)
    else:
        run_dir.mkdir(parents=True)
    for name in pending:
        (run_dir / "pending" / name).write_text("marker\n", encoding="utf-8")
    if results:
        (run_dir / "results").mkdir(parents=True)
    for stage in results:
        (run_dir / "results" / (stage + ".json")).write_text(
            "{}\n", encoding="utf-8")
    return str(run_dir)


# --- core: how the conductor reads workflow markers ----------------------

def test_a_run_with_no_pending_directory_names_no_stage(tmp_path):
    run_dir = _run(tmp_path, make_pending_dir=False)
    assert mapllm._pending_stage(run_dir) is None


def test_an_empty_pending_directory_names_no_stage(tmp_path):
    run_dir = _run(tmp_path)
    assert mapllm._pending_stage(run_dir) is None


def test_the_one_unharvested_stage_is_named(tmp_path):
    run_dir = _run(tmp_path, pending=("extract.workflow.js",))
    assert mapllm._pending_stage(run_dir) == "extract"


def test_a_stage_whose_results_are_already_written_is_not_offered_again(tmp_path):
    run_dir = _run(tmp_path, pending=("extract.workflow.js",),
                   results=("extract",))
    assert mapllm._pending_stage(run_dir) is None


def test_two_different_unharvested_stages_name_nothing(tmp_path):
    """A healthy run waits on one stage at a time, so two means the run was
    hand-edited or is damaged: refuse rather than pick one."""
    run_dir = _run(tmp_path, pending=("extract.workflow.js",
                                      "cluster.workflow.js"))
    assert mapllm._pending_stage(run_dir) is None


# --- task files: a stage marked by its task file ------------------------

def test_a_stage_marked_by_a_task_file_is_found(tmp_path):
    """A stage whose work is a task for a person to hand to their assistant
    marks itself with that task file. Emitting a second, unused file purely so
    a search over workflow markers alone could see the stage would be an
    artifact invented for the detector rather than for the reader."""
    run_dir = _run(tmp_path, pending=("explain.task.md",))
    assert mapllm._pending_stage(run_dir) == "explain", (
        "a stage marked by a task file was not found")


# --- guards on the three wrong ways to search every marker ---------------

def test_a_file_that_is_only_an_extension_is_not_a_stage(tmp_path):
    """A placeholder like .gitkeep has nothing before its dot and names no
    stage. The marker beside it is the witness that the reader finds anything
    at all.

    A search over workflow markers alone passes for a reason that does not
    last: it never looks at this file. A search over every marker does look,
    and this reddens for any such search that drops the check for an empty
    stage name."""
    run_dir = _run(tmp_path, pending=(".gitkeep", "extract.workflow.js"))
    assert mapllm._pending_stage(run_dir) == "extract"


def test_one_stage_with_several_artifacts_is_named_once(tmp_path):
    """A stage may leave more than one file behind. Counting files instead of
    stages sees two waiting stages where there is one and refuses a run that
    is perfectly healthy.

    A search over workflow markers alone passes, seeing only one of these two
    files. This reddens for a search over every marker that does not collapse
    repeated stage names -- which is the state this guard exists to catch."""
    run_dir = _run(tmp_path, pending=("explain.task.md", "explain.workflow.js"))
    assert mapllm._pending_stage(run_dir) == "explain", (
        "one stage with two files read as two stages, so a healthy run was "
        "refused as damaged")


def test_a_directory_under_pending_is_not_a_stage(tmp_path):
    """A search over every name under pending/ must still consider only
    files. The marker file beside it is the witness that the reader is
    finding anything at all.

    A search over workflow markers alone passes, never looking at a
    directory. This reddens for a wider search that forgets to ask whether a
    name is a file."""
    run_dir = _run(tmp_path, pending=("extract.workflow.js",))
    (tmp_path / "run-0001" / "pending" / "scratch.d").mkdir()
    assert mapllm._pending_stage(run_dir) == "extract", (
        "a directory under pending/ was counted as a waiting stage")
