"""results/architecture.json as a real scan writes it.

test_architecture.py pins the rules on hand-built inputs. These pins run the
real pipeline over a small project on disk, so the import rows the producer
reads are the ones the edges pass actually writes, and the file takes its
place in a run directory: written on the run's own clock, rebuilt when the
engine changes, and gained by an older run without calling that run damaged.
"""
import hashlib
import io
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from ambitgraph import engine_identity
from ambitgraph.config import ScanConfig
from ambitgraph.pipeline import advance


# The project: two files in the garden import each other, a file in the shed
# imports one of them, and a file at the top imports nothing. Each import is
# on its file's first line.
_PROJECT = {
    "garden/soil.py": "from garden.water import pour\n\n\ndef dig():\n    return pour()\n",
    "garden/water.py": "from garden.soil import dig\n\n\ndef pour():\n    return 1\n",
    "shed/tools.py": "from garden.soil import dig\n\n\ndef work():\n    return dig()\n",
    "notes.py": "def hello():\n    return 'hi'\n",
}


@pytest.fixture
def project(tmp_path):
    """Writes the project to disk, ready for a real scan."""
    repo = tmp_path / "repo"
    for relative_path, text in _PROJECT.items():
        target = repo / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return repo


def _scan(repo, out):
    """One free scan of the project; the scan's own return."""
    return advance(repo, ScanConfig(), out, deterministic=True)


def _scan_out(tmp_path, project):
    """The run directory of one free scan of the project."""
    out = tmp_path / "out"
    _scan(project, out)
    return out


def _artifact(out):
    """The written artifact, or a failure naming the premise.

    Every pin goes through here, so a run before the producer exists fails on
    one stated premise rather than on a traceback that looks like a defect.
    """
    path = Path(out) / "results" / "architecture.json"
    assert path.exists(), (
        "premise: the engine lane that writes results/architecture.json "
        "has not landed yet")
    return json.load(io.open(path, encoding="utf-8"))


def _layer(artifact, name):
    """The one layer row with this name, or a failure naming what was found."""
    found = [layer for layer in artifact["layers"] if layer["name"] == name]
    assert len(found) == 1, "layer %r: found %r" % (
        name, [layer["name"] for layer in artifact["layers"]])
    return found[0]


def test_a_real_scan_draws_the_ring_the_layers_and_the_boundary_its_imports_make(
        tmp_path, project, no_git):
    artifact = _artifact(_scan_out(tmp_path, project))
    assert artifact["cycles"] == [{
        "size": 2,
        "units": ["garden/soil.py", "garden/water.py"],
        "ring": [{"from": "garden/soil.py", "to": "garden/water.py", "line": 1},
                 {"from": "garden/water.py", "to": "garden/soil.py", "line": 1}]}]
    shed, garden, top = (_layer(artifact, name)
                         for name in ("shed", "garden", "(root)"))
    assert (shed["depends_on"], shed["depth"]) == (["garden"], 0)
    assert (garden["depended_on_by"], garden["depth"]) == (["shed"], 1)
    assert (top["units"], top["depth"], top["depends_on"]) == (1, 0, [])
    assert artifact["boundaries"] == [{
        "from": "shed", "to": "garden", "crossings": 1,
        "through": ["shed/tools.py"], "through_omitted": 0}]
    assert artifact["hubs"][0] == {"unit": "garden/soil.py", "used_by": 2,
                                   "uses": 1}


def test_a_scan_writes_the_architecture_on_the_clock_and_inventory_of_its_run(
        tmp_path, project, no_git):
    """A reader joins one run's files on one stamp and one inventory digest,
    so this file carries the same two values its siblings do."""
    out = _scan_out(tmp_path, project)
    artifact = _artifact(out)
    symbols_clock = json.load(io.open(out / "results" / "symbols.json",
                                      encoding="utf-8"))["generated_at"]
    assert artifact["generated_at"] == symbols_clock
    inventory_digest = hashlib.sha256(
        (out / "inventory.json").read_bytes()).hexdigest()
    assert artifact["coverage"]["inventory_sha256"] == inventory_digest


def test_the_free_scan_names_the_architecture_file_in_what_it_returns(
        tmp_path, project, no_git):
    out = tmp_path / "out"
    result = _scan(project, out)
    assert "architecture" in result, sorted(result)
    assert result["architecture"] == str(out / "results" / "architecture.json")


def test_a_run_written_before_this_artifact_existed_is_coherent_and_gains_it(
        tmp_path, project, no_git):
    """A run made by an engine that never wrote this file is complete, so the
    next scan says nothing about damage and quietly adds the file."""
    out = _scan_out(tmp_path, project)
    _artifact(out)
    (out / "results" / "architecture.json").unlink()
    line = _scan(project, out)["free_plane"]
    assert "incoherent" not in line, line
    assert "architecture.json" not in line, line
    assert _artifact(out)["layers"], "the next scan did not write the file"


def test_the_gained_artifact_joins_the_run_it_landed_in_not_the_scan_that_wrote_it(
        tmp_path, project, no_git):
    """The visiting scan's clock is moved on purpose: the stamp has one-second
    resolution, and two scans inside one second would make this pin pass by
    luck of the clock."""
    import ambitgraph.pipeline as pipeline_module

    out = _scan_out(tmp_path, project)
    symbols_path = out / "results" / "symbols.json"
    run_clock = json.load(io.open(symbols_path, encoding="utf-8"))["generated_at"]
    _artifact(out)
    (out / "results" / "architecture.json").unlink()

    later = datetime(2031, 4, 5, 6, 7, 8, tzinfo=timezone.utc)

    class _MovedClock:
        """Stands in for `datetime` so the visiting scan has its own second."""

        @staticmethod
        def now(tz=None):
            return later

    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(pipeline_module, "datetime", _MovedClock)
        _scan(project, out)

    assert json.load(io.open(symbols_path, encoding="utf-8"))[
        "generated_at"] == run_clock, "premise: symbols.json was rewritten"
    assert run_clock != later.strftime("%Y-%m-%dT%H:%M:%SZ"), (
        "premise: the visiting scan's clock was not moved")
    assert _artifact(out)["generated_at"] == run_clock


def test_an_engine_change_rebuilds_the_architecture_with_the_plane(
        tmp_path, project, no_git, monkeypatch):
    """Left behind when the engine moves, this file would sit stamped by an
    engine that is not running, beside freshly stamped neighbours."""
    out = _scan_out(tmp_path, project)
    before = _artifact(out)["engine_fingerprint"]
    moved = "e" * 64
    monkeypatch.setattr(engine_identity, "compute_fingerprint", lambda: moved)
    line = _scan(project, out)["free_plane"]
    assert "the engine changed" in line, line
    assert _artifact(out)["engine_fingerprint"] == moved
    assert before != moved


def test_two_scans_of_one_project_write_the_same_architecture(
        tmp_path, project, no_git):
    """Only the run's clock may differ between two scans of the same bytes."""
    first = _artifact(_scan_out(tmp_path / "first", project))
    second = _artifact(_scan_out(tmp_path / "second", project))
    first.pop("generated_at")
    second.pop("generated_at")
    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)
