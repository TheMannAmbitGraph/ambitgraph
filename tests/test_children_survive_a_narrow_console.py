"""tests/test_children_survive_a_narrow_console.py -- every Python child the
map starts writes its standard streams in UTF-8, the encoding every parent
decodes them with, and the map's own command line never dies printing a
path its console cannot show.

THE HAZARD: a child's standard streams take their encoding from the console
code page, or from PYTHONIOENCODING when the environment sets it. On a
Windows machine whose code page is cp1252, a child that prints an out path
holding Hebrew, Cyrillic or CJK letters raises UnicodeEncodeError and exits
non-zero after doing its work, and the parent, which decodes the pipe as
UTF-8, reports a failure instead of the map. The default out folder sits
under the user's own profile folder, so a user whose name is written in such
letters gets no map at all.

THE NARROW CONSOLE, ON ANY MACHINE: these tests do not depend on the
machine's own code page or temp folder. Each one sets PYTHONIOENCODING to
cp1252 for the process under test, the encoding a stock Western Windows
console hands a Python whose output is not a console, and gives it an out
folder whose name holds letters cp1252 has no byte for.

What each part pins:
  - python_child's environment names UTF-8 for the child's streams, over a
    narrower encoding the caller's own environment carries, and a plain
    Python program started with it prints those letters, and a lone
    surrogate, to its parent intact;
  - each caller that starts a Python child (the scan, the page builder, the
    harvest, the engine identity read, the detached server) hands its child
    that environment;
  - the page builder, a real child, draws a page whose out path holds those
    letters, and does so too when a person runs it directly under a narrow
    console;
  - `python -m ambitgraph map --once` and `python -m ambit_map --once`, run
    under the narrow console, write the map and exit 0;
  - `ambit demo`, whose children are the engine's own command line and so
    write UTF-8, reads them as UTF-8 and finishes in a folder whose name a
    cp1252 decoder cannot read back.
"""
import argparse
import codecs
import os
import shutil
import subprocess
import sys

import pytest

from ambit_map import daemon
from ambit_map import mapllm
from ambit_map import orchestrate as orch

import _samples  # tests/_samples.py

#: the map_repo family, a small repository the map can scan whole
FIXTURE_REPO = _samples.family("map_repo")

#: Hebrew, Cyrillic and CJK letters, none of which cp1252 can encode
FOREIGN_LETTERS = "מפה-карта-地図"

#: the encoding a stock Western Windows console gives a redirected Python stream
NARROW = "cp1252"


def _encoding_name(value):
    """The codec name an environment's PYTHONIOENCODING value selects, with its
    error-handler part dropped and its spelling normalised by the codec
    registry, so "UTF8", "utf_8" and "utf-8:replace" all read "utf-8"."""
    return codecs.lookup(value.split(":", 1)[0]).name


def _foreign_out(tmp_path):
    """An out folder below tmp_path whose own name holds the foreign letters."""
    return tmp_path / FOREIGN_LETTERS / "out"


def test_the_narrow_encoding_cannot_carry_the_foreign_letters():
    """The premise every other test here stands on: cp1252 has no byte for
    these letters, so a stream that encodes strictly in it raises on them."""
    with pytest.raises(UnicodeEncodeError):
        FOREIGN_LETTERS.encode(NARROW)


# ===========================================================================
# THE ONE PLACE A CHILD'S ENVIRONMENT IS BUILT
# ===========================================================================


def test_python_child_names_utf8_for_the_childs_streams_over_a_narrower_one(monkeypatch):
    """The caller's own environment names cp1252; the child's names UTF-8,
    because every parent decodes the child's pipes as UTF-8. Revert-red:
    return the caller's environment without the stream encoding and the
    child keeps cp1252."""
    monkeypatch.setenv("PYTHONIOENCODING", NARROW)
    _argv, env = orch.python_child("ambitgraph", [])
    assert _encoding_name(env["PYTHONIOENCODING"]) == "utf-8"
    assert os.environ["PYTHONIOENCODING"] == NARROW  # the caller's own environment is left as it was


def test_a_plain_python_child_prints_the_foreign_letters_to_its_parent_intact(tmp_path, monkeypatch):
    """A plain Python program started with python_child's interpreter,
    flags and environment prints the foreign letters and a lone surrogate
    (what a POSIX file name with undecodable bytes becomes in Python) to a
    pipe; the parent, decoding as UTF-8 the way every caller does, reads the
    letters exactly and the child exits 0. A program, not an engine command,
    so the stream setting under test is the environment's alone: the
    engine's own command line then sets its error handler to replace, and
    writes a lone surrogate as '?'. Revert-red: drop the stream encoding
    from python_child and the cp1252 child dies of UnicodeEncodeError; name
    UTF-8 with the strict error handler and the surrogate kills it instead."""
    monkeypatch.setenv("PYTHONIOENCODING", NARROW)
    monkeypatch.delenv("PYTHONUTF8", raising=False)
    argv, env = orch.python_child("ambitgraph", [])
    probe = "import sys; print(sys.argv[1]); print('x\\udcffy')"
    proc = subprocess.run([*argv[:2], "-c", probe, FOREIGN_LETTERS],
                          cwd=str(tmp_path), env=env, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=60)
    assert proc.returncode == 0, proc.stderr
    lines = proc.stdout.splitlines()
    assert lines[0] == FOREIGN_LETTERS
    assert lines[1].startswith("x") and lines[1].endswith("y")


# ===========================================================================
# EVERY CALLER HANDS ITS CHILD THAT ENVIRONMENT
# ===========================================================================


def _completed(argv, stdout=""):
    """A finished child that exited 0 with `stdout`, for the spies below."""
    return subprocess.CompletedProcess(args=argv, returncode=0, stdout=stdout, stderr="")


def _scan_env(tmp_path, monkeypatch):
    """The environment run_scan hands the scan child."""
    repo = tmp_path / "repo"
    repo.mkdir()
    plan = orch.plan(str(repo), out=str(_foreign_out(tmp_path)))
    seen = {}

    def spy(argv, **kwargs):
        seen["env"] = kwargs["env"]
        return _completed(argv)

    monkeypatch.setattr(orch.subprocess, "run", spy)
    orch.run_scan(plan)
    return seen["env"]


def _screen_env(tmp_path, monkeypatch):
    """The environment build_screen hands the page builder."""
    seen = {}
    page = tmp_path / "page.html"

    def spy(argv, **kwargs):
        seen["env"] = kwargs["env"]
        page.write_text("<html></html>", encoding="utf-8")
        return _completed(argv)

    orch.build_screen(tmp_path / "run", page, title="t", runner=spy)
    return seen["env"]


def _harvest_env(tmp_path, monkeypatch):
    """The environment the mapllm conductor hands a harvest child."""
    seen = {}

    def spy(argv, **kwargs):
        seen["env"] = kwargs["env"]
        return _completed(argv)

    mapllm._spawn_harvest(None, tmp_path / "run", "suggest", tmp_path / "j.jsonl", runner=spy)
    return seen["env"]


def _identity_env(tmp_path, monkeypatch):
    """The environment the engine identity read hands its child."""
    seen = {}

    def spy(argv, **kwargs):
        seen["env"] = kwargs["env"]
        return _completed(argv, stdout='{"engine": "e", "engine_fingerprint": null}\n')

    daemon._installed_engine_identity(runner=spy)
    return seen["env"]


def _server_env(tmp_path, monkeypatch):
    """The environment the detached server child is started with."""
    ns = argparse.Namespace(repo=str(tmp_path), out=str(_foreign_out(tmp_path)),
                            config=None, patience=False)
    _argv, env = daemon.child_argv(sys.executable, ns, None, 0)
    return env


@pytest.mark.parametrize("caller", [_scan_env, _screen_env, _harvest_env, _identity_env,
                                    _server_env],
                         ids=["scan", "page-builder", "harvest", "identity", "server"])
def test_every_caller_hands_its_child_utf8_streams(tmp_path, monkeypatch, caller):
    """Each road by which the map starts a Python child reaches it through
    python_child, so each child is told to write UTF-8 even when the map's
    own environment names cp1252. Revert-red: a caller that builds its
    child's environment some other way, or python_child without the stream
    encoding, leaves the child on cp1252."""
    monkeypatch.setenv("PYTHONIOENCODING", NARROW)
    env = caller(tmp_path, monkeypatch)
    assert _encoding_name(env["PYTHONIOENCODING"]) == "utf-8"


# ===========================================================================
# THE PAGE BUILDER, A REAL CHILD
# ===========================================================================


def test_the_page_builder_draws_a_page_whose_out_path_holds_the_foreign_letters(
        tmp_path, monkeypatch):
    """The page builder prints the path it wrote. Under a cp1252 environment
    and an out folder named in foreign letters, it still exits 0 and the
    page comes back. Revert-red: the child prints its line in cp1252, dies
    of UnicodeEncodeError after writing the page, and build_screen raises
    ScreenFailed."""
    monkeypatch.setenv("PYTHONIOENCODING", NARROW)
    monkeypatch.delenv("PYTHONUTF8", raising=False)
    run_dir = tmp_path / FOREIGN_LETTERS / "run"
    run_dir.mkdir(parents=True)
    page = run_dir.parent / "page.html"
    text = orch.build_screen(run_dir, page, title=FOREIGN_LETTERS)
    assert "<html" in text
    assert FOREIGN_LETTERS in text


def test_the_page_builder_run_on_its_own_survives_a_narrow_console(tmp_path):
    """The page builder is also a module a person can run directly, and then
    no parent sets its streams: they keep the console's cp1252. It still
    writes the page and exits 0 with an out path named in foreign letters,
    and the line naming the path carries those letters as escape text in the
    console's own encoding. Revert-red: the line raises UnicodeEncodeError
    after the page is written and the module exits 1."""
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    page = _foreign_out(tmp_path) / "page.html"
    page.parent.mkdir(parents=True)
    argv, env = orch.python_child("ambitgraph.omniscient_next.standalone",
                                  ["--run", str(run_dir), "--out", str(page)])
    env["PYTHONIOENCODING"] = NARROW  # the person's console, not a child of the map
    env.pop("PYTHONUTF8", None)
    proc = subprocess.run(argv, cwd=str(tmp_path), env=env, capture_output=True, timeout=120)
    assert proc.returncode == 0, proc.stderr.decode("utf-8", errors="replace")
    assert page.is_file()
    assert FOREIGN_LETTERS.encode(NARROW, "backslashreplace") in proc.stdout


# ===========================================================================
# THE COMMAND LINE ITSELF, UNDER A NARROW CONSOLE
# ===========================================================================


def _narrow_console_run(module, tmp_path):
    """Run `python -m <module> [map] <repo> --once --no-open --out <foreign>`
    as the user's own process, its streams on cp1252, and return the
    finished process (stdout as bytes) and the out folder."""
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    out = _foreign_out(tmp_path)
    tail = (["map"] if module == "ambitgraph" else []) + [
        str(repo), "--once", "--no-open", "--out", str(out)]
    argv, env = orch.python_child(module, tail)
    env["PYTHONIOENCODING"] = NARROW  # the user's console, not a child of the map
    env.pop("PYTHONUTF8", None)
    env["AMBIT_NO_BROWSER"] = "1"
    proc = subprocess.run(argv, cwd=str(tmp_path), env=env, capture_output=True,
                          timeout=300)
    return proc, out


# ===========================================================================
# THE DEMO'S CHILDREN: the engine's command line writes UTF-8, so the demo
# reads them as UTF-8 too
# ===========================================================================

#: letters whose UTF-8 bytes include 0x90 and 0x81, two bytes cp1252 leaves
#: undefined, so a parent decoding them as cp1252 raises rather than misreads
UNDECODABLE_AS_CP1252 = "אс"


def test_the_demo_decodes_its_childrens_output_as_utf8(monkeypatch):
    """Every ambitgraph command sets its own streams to UTF-8, so the demo's
    scan, harvest and cockpit children write UTF-8 whatever the machine's
    code page is; the demo must read them in that encoding, never the
    locale's. Revert-red: run the child with text=True alone and the
    output is decoded in the locale's encoding."""
    seen = {}

    def spy(argv, **kwargs):
        seen.update(kwargs)
        return subprocess.CompletedProcess(args=argv, returncode=0, stdout="", stderr="")

    from ambitgraph import demo
    monkeypatch.setattr(demo.subprocess, "run", spy)
    demo._run(["--version"])
    assert seen.get("encoding") is not None, seen
    assert codecs.lookup(seen["encoding"]).name == "utf-8"


def test_the_demo_runs_in_a_folder_named_in_foreign_letters(tmp_path):
    """The demo under a folder whose name holds letters a cp1252 decoder
    cannot read back: its scan child prints that folder's path, and the demo
    still finishes and hands back the cockpit page. On a machine whose
    locale encoding is cp1252 this is red with the decode reverted; on a
    UTF-8 locale it pins the same outcome."""
    from ambitgraph import demo
    work = tmp_path / (FOREIGN_LETTERS + "-" + UNDECODABLE_AS_CP1252)
    result = demo.run_demo(work, emit=lambda line: None)
    assert os.path.isfile(result["cockpit"])


@pytest.mark.parametrize("module", ["ambitgraph", "ambit_map"])
def test_map_once_under_a_narrow_console_writes_the_map_and_names_its_path(tmp_path, module):
    """`ambit map --once` (through `python -m ambitgraph map`) and `python -m
    ambit_map --once`, run with their own streams on cp1252 and an out folder
    named in foreign letters: the scan and the page builder survive, the map
    file is written, the command exits 0, and the line that names the file
    carries the folder's letters whole, written in UTF-8 rather than raising.
    Revert-red: the page builder dies under the inherited cp1252 and the
    command exits 2 with no map; for `python -m ambit_map`, its own print of
    the path raises as well."""
    proc, out = _narrow_console_run(module, tmp_path)
    stdout = proc.stdout.decode("utf-8", errors="replace")
    stderr = proc.stderr.decode("utf-8", errors="replace")
    assert proc.returncode == 0, stdout + stderr
    assert (out / orch.PAGE_FILENAME).is_file()
    assert str(out / orch.PAGE_FILENAME) in stdout
