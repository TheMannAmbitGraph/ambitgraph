"""Both command entry points keep Windows from running a program found in
the current folder in place of one on PATH.

Windows looks for a bare program name such as "git" in the current folder
before PATH unless the NoDefaultCurrentDirectoryInExePath variable is set.
The scan runs git by its bare name, and `ambit scan .` or the map's scan
child stands in the scanned folder, so a `git.exe` at the top of that folder
would run in place of git. Each entry point sets the variable before it does
anything else; every program the process starts inherits it.
"""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from ambit_map import cli as map_cli
from ambitgraph import inventory
from ambitgraph.cli import main

VARIABLE = "NoDefaultCurrentDirectoryInExePath"


def test_the_engine_entry_point_sets_the_variable(monkeypatch):
    monkeypatch.delenv(VARIABLE, raising=False)
    with pytest.raises(SystemExit):
        main(["--version"])
    assert os.environ.get(VARIABLE)


def test_the_map_entry_point_sets_the_variable(monkeypatch, capsys):
    monkeypatch.delenv(VARIABLE, raising=False)
    with pytest.raises(SystemExit):
        map_cli.main(["--help"])
    assert os.environ.get(VARIABLE)


@pytest.mark.skipif(os.name != "nt", reason="the current-folder lookup is Windows behaviour")
def test_a_git_exe_in_the_current_folder_does_not_run_in_place_of_git(tmp_path, monkeypatch):
    real_git = shutil.which("git")
    stand_in = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "hostname.exe"
    if real_git is None or not stand_in.is_file():
        pytest.skip("needs git on PATH and the system's hostname.exe as a stand-in")
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run([real_git, "init", "-q", str(repo)], check=True)
    (repo / "tracked.py").write_text("x = 1\n", encoding="utf-8")
    subprocess.run([real_git, "-C", str(repo), "add", "tracked.py"], check=True)
    (repo / "untracked.py").write_text("y = 2\n", encoding="utf-8")
    start = tmp_path / "start"
    start.mkdir()
    shutil.copy(stand_in, start / "git.exe")
    monkeypatch.chdir(start)
    monkeypatch.delenv(VARIABLE, raising=False)
    with pytest.raises(SystemExit):
        main(["--version"])
    assert inventory._git_files(repo) == ["tracked.py"]
