"""Both ways of mapping a repository produce the same families.

The cascade's first rule reads route facts a dialect pack measured, and those
facts reach the screen through the run's dialect report. Were the packs run in
the SERVER only, `ambit map --once` -- the command that writes the file someone
sends on -- would produce a run with no report at all, and the same file could
land in a different family depending on how the map was made.

The pins:
  * the scan step writes the dialect report, so every run has one.
  * the server reads the report the scan wrote instead of running the packs a
    second time -- one producer per run, never two.
  * the same repository, mapped both ways, gives every file the same family.
"""
import shutil
from pathlib import Path

import pytest

from ambit_map import cli as map_cli
from ambit_map import load
from ambit_map import orchestrate as orch
from ambit_map import serve as srv
from ambitgraph import families as fam
from ambitgraph.omniscient_next import build_data

# The flask fixture, DELIBERATELY: its packs find real routes, and the two
# files that carry them (app.py, blueprints/admin.py) are "modules" by their
# names alone. A fixture with no route facts makes the parity pin below pass
# whatever the code does, because both modes would agree by having nothing to
# disagree about.
MAP_REPO = Path(__file__).resolve().parent / "fixtures" / "flask_repo"


class _Args:
    """The six attributes cmd_map reads, plus the flags it reads with
    getattr -- the shape ambitgraph's own parser hands it."""

    def __init__(self, repo, out):
        self.repo, self.out = repo, out
        self.port = None
        self.config = None
        self.no_open = True
        self.once = True


@pytest.fixture
def repo_copy(tmp_path):
    """A private copy of the fixture repository, so a scan never reads the
    suite's own tree."""
    copy = tmp_path / "repo"
    shutil.copytree(MAP_REPO, copy)
    return copy


def test_the_scan_step_writes_the_dialect_report(repo_copy, tmp_path):
    """Every run carries the packs' facts, whoever asked for the scan."""
    plan = orch.plan(str(repo_copy), out=str(tmp_path / "out"))
    result, _model = orch.bootstrap(plan)
    assert (Path(result.run_dir) / orch.DIALECT_FILENAME).is_file()


def test_the_server_reads_the_report_the_scan_wrote(repo_copy, tmp_path,
                                                     monkeypatch):
    """One producer per run. The server reads what the scan wrote rather than
    running the packs itself: a second producer is how the two modes drift
    apart, and this pin keeps one from appearing unnoticed."""
    plan = orch.plan(str(repo_copy), out=str(tmp_path / "out"))
    result, model = orch.bootstrap(plan)

    calls = {"n": 0}
    real = orch.run_dialects

    def counting(*a, **kw):
        calls["n"] += 1
        return real(*a, **kw)

    monkeypatch.setattr(orch, "run_dialects", counting)
    state = srv.MapState(plan, result, model)
    assert calls["n"] == 0, "the server ran the packs again"
    assert state.dialects == orch.read_dialects(result.run_dir)


def test_the_two_modes_give_every_file_the_same_family(repo_copy, tmp_path):
    """The saved file and the served map are the same map. A file's family
    must not depend on which command drew it."""
    once_out = tmp_path / "out-once"
    rc = map_cli.cmd_map(_Args(str(repo_copy), str(once_out)))
    assert rc == 0
    once_run = sorted((once_out).glob("run-*"))[-1]

    served_plan = orch.plan(str(repo_copy), out=str(tmp_path / "out-served"))
    served_result, served_model = orch.bootstrap(served_plan)
    srv.MapState(served_plan, served_result, served_model)

    once = {n["id"]: n["fam"] for n in build_data(str(once_run))["nodes"]}
    served = {n["id"]: n["fam"]
              for n in build_data(str(served_result.run_dir))["nodes"]}

    # THE ANTI-VACUITY CONTROL, first: this pin is only a pin where the route
    # facts CHANGE someone's family. Without it a repository the packs find
    # nothing in would agree in both modes no matter what the code did.
    report = orch.read_dialects(served_result.run_dir)
    routes = {r.uid for f in report.facts for r in f.routes}
    assert routes, "the fixture produced no route facts, so this pin cannot fail"
    moved = [uid for uid in routes
             if fam.family_of(uid, {}) != fam.family_of(uid, {uid: True})]
    assert moved, ("no file's family depends on a route fact here, so the two "
                   "modes would agree trivially")

    assert once, "the fixture repository produced no files at all"
    assert once == served
    # the files whose family the packs decide are the ones that prove it
    for uid in moved:
        assert once[uid] == "routes", uid
    # and the run the command wrote is a run the loader can read
    assert load.load_run(str(once_run)).ok
