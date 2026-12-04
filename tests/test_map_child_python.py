"""tests/test_map_child_python.py -- ambit_map/orchestrate.py's
python_child()/_is_site_dir()/run_scan() and ambit_map/daemon.py's
child_argv(), the one place both the scan child (`ambitgraph scan`) and
the detached serve child (`ambitgraph map --foreground`) get their argv/
env/cwd from.

THE HAZARD these tests guard: `python -m <module>` prepends the CHILD'S
OWN cwd to sys.path before the standard library. A directory that happens
to carry a same-named .py file -- `pathlib.py`, `token.py`, anything the
standard library or one of its own transitive imports (dataclasses ->
inspect -> linecache -> tokenize -> token) is named -- shadows the real
module for that entire child process. A site-packages directory holding a
Python-2-era pathlib backport crashes `python -m ambitgraph` outright
whenever the scan child's own cwd is the install root (for an installed
package that root IS site-packages), which is why run_scan never runs
the scan child from there. The caller's OWN
working directory is exactly as capable of carrying a same-named file --
a `token.py` at the root of whatever directory someone runs `ambit map`
from would shadow the standard library's `token` module for the detached
serve child the same way, since that child inherits the caller's cwd.

The guard is "-P" (the interpreter's safe-path flag: never prepend cwd or
script directory to sys.path -- available on every interpreter this
package supports, requires-python >= 3.11) plus one explicit PYTHONPATH
entry so the child still finds the package tree this process is itself
running from. Neither half alone is enough -- "-P" without the PYTHONPATH
entry breaks an unpacked worktree/checkout (nothing on sys.path would
resolve `ambitgraph` at all); the PYTHONPATH entry without "-P" leaves the
hazard in place (a directory of unknown content still lands ahead of the
standard library).

Every real-subprocess pin below clears PYTHONSAFEPATH/PYTHONPATH off the
AMBIENT environment first (monkeypatch.delenv, raising=False) -- a machine
that already exports PYTHONSAFEPATH=1, or a PYTHONPATH already carrying
this worktree, would make the child behave safely/resolve ambitgraph even
with the guard reverted, hiding the revert. Every probe built against a
real child is built from PRODUCTION's own argv (`argv[:2]`), never a
hard-coded "-P" -- a probe that adds its own "-P" independently of what
production actually returned is inert against a regression in
production's own argv.

Every pin below states, in its own docstring, what reverting the
corresponding half of the guard does to it.
"""
import argparse
import os
import shutil
import site
import subprocess
import sys
from pathlib import Path

import pytest

from ambit_map import daemon
from ambit_map import orchestrate as orch

import _samples  # tests/_samples.py

#: the map_repo family, its page samples under their page names
FIXTURE_REPO = _samples.family("map_repo")


class _FakeProc:
    """The minimal `popen=`/`spawner=` return shape daemon.py ever reads:
    `.pid` and `.poll()`. Not imported from tests/test_map_daemon.py -- per
    this tree's own convention (see tests/test_map_serve.py's docstring),
    each test file carries its own tiny fakes rather than importing
    another test module."""

    def __init__(self, pid=999):
        self.pid = pid

    def poll(self):
        return None


class _FakeClock:
    """A duck-typed clock: .now() -> float, .sleep(seconds) -- driven by
    hand, so a poll loop inside daemon.launch() never sleeps for real."""

    def __init__(self, start=0.0):
        self.t = start

    def now(self):
        return self.t

    def sleep(self, seconds):
        self.t += seconds


def _reader_appears_after_spawn(info):
    """A reader fake mirroring the real sequence daemon.launch() drives:
    reattach()'s own pre-spawn check finds nothing (call 1 -> None), and
    only the wait-for-server poll after the spawn sees the child's own
    serve record (call 2+ -> info)."""
    calls = {"n": 0}

    def reader(out_dir):
        calls["n"] += 1
        if calls["n"] == 1:
            return None
        return info
    return reader


def _clear_ambient_path_env(monkeypatch):
    """Every real-subprocess pin calls this FIRST, before building any
    argv/env: a machine that already exports PYTHONSAFEPATH=1 makes a
    child behave safely even with "-P" reverted, and a PYTHONPATH already
    carrying this worktree makes `import ambitgraph` succeed even with the
    PYTHONPATH rule reverted -- either would hide that revert. Clearing
    both off os.environ (monkeypatch.delenv, raising=False -- absent on
    most machines already) makes the pin's revert-red depend only on
    production's own code, never on what happens to be exported around
    it."""
    monkeypatch.delenv("PYTHONSAFEPATH", raising=False)
    monkeypatch.delenv("PYTHONPATH", raising=False)


def _root_for(module_file) -> Path:
    """root exactly the way production computes it (orch.python_child()):
    the module's own grandparent directory, resolved."""
    return Path(module_file).resolve().parent.parent


def _assert_pythonpath_shape(env, root):
    """The one assertion every PYTHONPATH-content check below shares,
    shape-portable across deployment: when `root` is a site directory the
    sibling package already imports normally there, so env carries
    whatever PYTHONPATH the ambient process already had (nothing added);
    otherwise root must be the FIRST entry on PYTHONPATH."""
    if orch._is_site_dir(root):
        assert env.get("PYTHONPATH") == os.environ.get("PYTHONPATH")
    else:
        assert env["PYTHONPATH"].split(os.pathsep)[0] == str(root)


# ===========================================================================
# THE SHADOWED-MODULE CRASH, END TO END, three ways in: the scan child's
# own argv/env (orch.python_child() directly), the detached serve child's
# argv/env (daemon.child_argv()), and a lone planted `token.py` reached
# only transitively (test_p1c_a_lone_planted_token_module_is_inert_via_
# tokenize). Real subprocesses -- the calls of these tests, the same-tree
# test and the run_scan spawn test never reach
# ambit_map.daemon.spawn_detached at all, so the conftest spawn guard
# (which only fires on a None `popen` reaching that one function) never
# applies to them. test_p5b_launch_threads_env_through_to_the_spawner is
# the one test in this file that DOES go through it, via
# daemon.launch()'s own call chain -- its own fake `spawner=` keeps
# `popen` non-None, so the guard's `if popen is None: raise` branch never
# fires there either, but the guard itself is very much in that call's
# path.
# ===========================================================================


def test_p1a_scan_child_survives_a_pathlib_and_token_planted_in_its_cwd(
        tmp_path, monkeypatch):
    """A directory containing `pathlib.py` and `token.py` (each just
    `raise ImportError("planted")`) reproduces a stdlib-shadowing crash and its
    one-import-deeper cousin (dataclasses -> inspect -> linecache ->
    tokenize -> token) in one plant. A plain `python` never sees either
    (the stdlib precedes a cwd it never adds); `python -m` without "-P"
    prepends the cwd first, so both planted modules would shadow the real
    ones for the whole child process. Only a plant in the CHILD'S OWN cwd
    can ever bite this way -- site-packages sits after the stdlib on
    sys.path, so a same-named module planted there is inert; the
    crash bites when the scan child's cwd is the install root, which for
    an installed package IS site-packages. Asserts argv[1] == "-P"
    directly, in addition to the behavioural check. Revert-red: remove
    "-P" from python_child()'s argv -- argv[1] == "-P" fails immediately,
    and (were that assertion not there) the child would import the
    planted pathlib -> non-zero exit with "planted" in stderr."""
    _clear_ambient_path_env(monkeypatch)
    child_cwd = tmp_path / "child_cwd"
    child_cwd.mkdir()
    for name in ("pathlib.py", "token.py"):
        (child_cwd / name).write_text('raise ImportError("planted")\n', encoding="utf-8")
    argv, env = orch.python_child("ambitgraph", ["--help"])
    assert argv[1] == "-P"
    proc = subprocess.run(argv, cwd=str(child_cwd), env=env,
                           capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=120)
    assert proc.returncode == 0, proc.stderr
    assert "planted" not in proc.stderr


def test_p1b_daemon_child_argv_survives_the_same_plant(tmp_path, monkeypatch):
    """The SAME plant, reached through daemon.child_argv() -- the
    detached serve child's own argv/env. Never spawned as the real `ambit
    map --foreground` here (this file has no business booting a server,
    and the conftest spawn guard exists to catch exactly a real spawn); a
    `-c` probe stands in for "would this child's imports have survived the
    plant" -- the honest, minimal check without ever reaching
    daemon.spawn_detached. The probe's own interpreter prefix is built
    from argv[:2] -- PRODUCTION's own output -- never a hard-coded "-P",
    so the probe cannot stay green independently of what production
    actually returns. Revert-red: remove "-P" from python_child()'s argv
    (child_argv() is built on top of it) -- `argv[1] == "-P"` fails
    directly, and the probe (built from that same now-broken prefix) never
    prints "ok" either."""
    _clear_ambient_path_env(monkeypatch)
    child_cwd = tmp_path / "child_cwd"
    child_cwd.mkdir()
    for name in ("pathlib.py", "token.py"):
        (child_cwd / name).write_text('raise ImportError("planted")\n', encoding="utf-8")
    repo = tmp_path / "tiny_repo"
    repo.mkdir()
    ns = argparse.Namespace(repo=str(repo), out=str(tmp_path / "out"),
                             config=None, patience=False)
    argv, env = daemon.child_argv(sys.executable, ns, 0, 0)
    assert argv[1] == "-P"
    proc = subprocess.run(
        [*argv[:2], "-c", "import token, pathlib, ambitgraph; print('ok')"],
        cwd=str(child_cwd), env=env, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=60)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "ok"


def test_p1c_a_lone_planted_token_module_is_inert_via_tokenize(tmp_path, monkeypatch):
    """A directory holding ONLY a planted `token.py` -- no
    `pathlib.py` this time -- reached through the standard library's own
    `tokenize` module, which imports `token` internally: a plant there
    shadows `token` for ANY transitive importer, not just a direct
    `import token`. Probe built from production's own argv prefix
    (argv[:2]), never a hard-coded flag -- see the note of
    test_p1b_daemon_child_argv_survives_the_same_plant on why.
    Revert-red: remove "-P" from python_child()'s argv -- `argv[1] ==
    "-P"` fails directly, and the probe (built from that same now-broken
    prefix) never prints "ok" either (with "-P" gone, the planted token
    loads via tokenize before "ok" is ever reached)."""
    _clear_ambient_path_env(monkeypatch)
    child_cwd = tmp_path / "token_only_cwd"
    child_cwd.mkdir()
    (child_cwd / "token.py").write_text('raise ImportError("planted")\n', encoding="utf-8")
    argv, env = orch.python_child("ambitgraph", ["--help"])
    assert argv[1] == "-P"
    proc = subprocess.run(
        [*argv[:2], "-c", "import tokenize; print('ok')"],
        cwd=str(child_cwd), env=env, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=60)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "ok"


# ===========================================================================
# SAME TREE: the child imports the SAME ambitgraph this process is
# itself running, never a stray copy reachable from its own cwd or some
# other PYTHONPATH entry.
# ===========================================================================


def test_p2_child_imports_the_same_ambitgraph_tree_this_process_runs(tmp_path, monkeypatch):
    """Run from an EMPTY cwd (nothing there to resolve `ambitgraph` by
    accident), the child's own `import ambitgraph` must resolve to the
    exact package tree this test process itself imports it from -- AND
    env's own PYTHONPATH content is asserted directly and shape-portably
    (a checkout is not a site directory, so there PYTHONPATH must carry
    root first; the same assertion is still correct, unmodified, if this
    ever runs against a site-installed copy instead, where PYTHONPATH is
    correctly left alone and the child imports via the site mechanism, not
    via PYTHONPATH). The probe's own interpreter prefix is argv[:2] -- production's
    own output -- never a hard-coded "-P". Revert-red: drop the PYTHONPATH
    rule from python_child() (return env unchanged always) and the
    content assertion fails directly; the child then either cannot import
    ambitgraph at all (non-zero exit, red) or -- on a machine that also
    has a real `pip install ambitgraph` -- imports a DIFFERENT copy (red
    on the path comparison)."""
    _clear_ambient_path_env(monkeypatch)
    import ambitgraph
    expected_root = _root_for(ambitgraph.__file__)
    argv, env = orch.python_child("ambitgraph", [])
    _assert_pythonpath_shape(env, _root_for(orch.__file__))
    empty_cwd = tmp_path / "empty"
    empty_cwd.mkdir()
    proc = subprocess.run(
        [*argv[:2], "-c", "import ambitgraph; print(ambitgraph.__file__)"],
        cwd=str(empty_cwd), env=env, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=60)
    assert proc.returncode == 0, proc.stderr
    printed_root = _root_for(proc.stdout.strip())
    assert printed_root == expected_root


@pytest.mark.parametrize("entry", [".", ""], ids=["dot", "empty"])
def test_a_relative_or_empty_pythonpath_entry_is_read_from_this_folder_not_the_childs(
        tmp_path, monkeypatch, entry):
    """Python reads a relative or empty PYTHONPATH entry against the folder
    the interpreter starts in, and the scan child starts in the scanned
    repository. Passed through unchanged, such an entry puts the repository
    ahead of the standard library, so a `json.py` there runs in place of the
    real module. python_child() makes each such entry absolute against this
    process's own folder, so the child reads what this process reads and
    every entry it is handed is absolute. Revert-red: pass the caller's
    PYTHONPATH through unchanged and the child imports the planted json.py,
    which raises."""
    _clear_ambient_path_env(monkeypatch)
    start = tmp_path / "start"
    start.mkdir()
    lib = tmp_path / "lib"
    lib.mkdir()
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "json.py").write_text('raise ImportError("planted")\n', encoding="utf-8")
    monkeypatch.chdir(start)
    monkeypatch.setenv("PYTHONPATH", entry + os.pathsep + str(lib))
    argv, env = orch.python_child("ambitgraph", [])
    assert all(os.path.isabs(part) for part in env["PYTHONPATH"].split(os.pathsep)), \
        env["PYTHONPATH"]
    proc = subprocess.run(
        [*argv[:2], "-c", "import json; print(json.__file__)"],
        cwd=str(repo), env=env, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=60)
    assert proc.returncode == 0, proc.stderr
    assert "planted" not in proc.stderr
    assert Path(proc.stdout.strip()).resolve().parent != repo.resolve()


# ===========================================================================
# THE SITE RULE (unit, no subprocess). NOT a shadowing/plant test:
# the fake site directories below exist only to prove that a site root
# (getsitepackages()'s OR getusersitepackages()'s own answer) is NEVER
# pushed onto PYTHONPATH ahead of the standard library, because a package
# installed there already imports normally without any help. That is the
# opposite claim from the shadowed-module and same-tree tests above (which
# prove a NON-site root DOES need the PYTHONPATH entry) -- read together
# they are the two arms of one rule, not two attempts at the same test.
# ===========================================================================


def test_p3a_a_site_root_gets_no_pythonpath_rewrite(tmp_path, monkeypatch):
    """When python_child()'s own root resolves to a site directory
    (getsitepackages() names it), env's PYTHONPATH is left EXACTLY as a
    deterministic pre-existing absolute value (a "somewhere-else" folder)
    -- not just whatever the ambient machine happens to carry, which could
    trivially be None on both sides of a broken check. Revert-red: make
    python_child() add PYTHONPATH unconditionally (drop the
    `_is_site_dir` check) and env's PYTHONPATH no longer equals
    that value alone."""
    tmp_site = tmp_path / "site-pkgs"
    fake_orch_file = tmp_site / "ambit_map" / "orchestrate.py"
    fake_orch_file.parent.mkdir(parents=True)
    fake_orch_file.write_text("", encoding="utf-8")
    elsewhere = str(tmp_path / "somewhere-else")
    monkeypatch.setattr(site, "getsitepackages", lambda: [str(tmp_site)])
    monkeypatch.setattr(orch, "__file__", str(fake_orch_file))
    monkeypatch.setenv("PYTHONPATH", elsewhere)
    _argv, env = orch.python_child("ambitgraph", [])
    assert env["PYTHONPATH"] == elsewhere


def test_p3b_a_non_site_root_goes_on_pythonpath_ahead_of_the_existing_value(
        tmp_path, monkeypatch):
    """A worktree/checkout root (NOT a site directory) DOES go on
    PYTHONPATH, first, with whatever PYTHONPATH the caller's own
    environment already carried kept after it, joined by os.pathsep.
    Compared against the RESOLVED tmp root (never the unresolved tmp_path
    string), since production always resolves. Revert-red: drop the
    PYTHONPATH rule entirely and env never carries the root at all."""
    tmp_root = tmp_path / "checkout"
    fake_orch_file = tmp_root / "ambit_map" / "orchestrate.py"
    fake_orch_file.parent.mkdir(parents=True)
    fake_orch_file.write_text("", encoding="utf-8")
    elsewhere = str(tmp_path / "somewhere-else")
    monkeypatch.setattr(site, "getsitepackages", lambda: [])
    monkeypatch.setattr(orch, "__file__", str(fake_orch_file))
    monkeypatch.setenv("PYTHONPATH", elsewhere)
    _argv, env = orch.python_child("ambitgraph", [])
    resolved_root = str(Path(tmp_root).resolve())
    assert env["PYTHONPATH"] == resolved_root + os.pathsep + elsewhere


def test_p3d_a_user_site_root_gets_no_pythonpath_rewrite(tmp_path, monkeypatch):
    """The user-site arm -- getsitepackages() names nothing, but
    getusersitepackages() names root -- reached by NO other test
    (deleting this half of _is_site_dir() would stay green without it).
    Revert-red: drop the getusersitepackages() half of _is_site_dir() and
    env's PYTHONPATH no longer equals the "somewhere-else" folder alone."""
    tmp_site = tmp_path / "user-site"
    fake_orch_file = tmp_site / "ambit_map" / "orchestrate.py"
    fake_orch_file.parent.mkdir(parents=True)
    fake_orch_file.write_text("", encoding="utf-8")
    elsewhere = str(tmp_path / "somewhere-else")
    monkeypatch.setattr(site, "getsitepackages", lambda: [])
    monkeypatch.setattr(site, "getusersitepackages", lambda: str(tmp_site))
    monkeypatch.setattr(orch, "__file__", str(fake_orch_file))
    monkeypatch.setenv("PYTHONPATH", elsewhere)
    _argv, env = orch.python_child("ambitgraph", [])
    assert env["PYTHONPATH"] == elsewhere


@pytest.mark.parametrize("dirname", ["site-packages", "dist-packages", "Site-Packages"])
def test_p3c_is_site_dir_true_by_last_path_component(tmp_path, dirname):
    """_is_site_dir() also recognizes a "site-packages"/
    "dist-packages" directory purely by NAME, matched case-insensitively
    (the Path equality check above it is already case-insensitive on
    Windows, so the name check must not be stricter than the machine it
    runs on -- "Site-Packages" pins that half), even when it is neither
    getsitepackages() nor getusersitepackages()'s own answer -- the
    interpreter-lacks-the-attribute case _is_site_dir()'s own docstring
    names. Revert-red: drop the last-component check entirely (red for
    every variant), or drop just `.lower()` from it (red only for
    "Site-Packages")."""
    d = tmp_path / "lib" / dirname
    d.mkdir(parents=True)
    assert orch._is_site_dir(d) is True


# ===========================================================================
# run_scan's own spawn: "-P" right after the executable, "-m
# ambitgraph" after that, cwd is the repository being scanned (never the
# install/checkout root), and env carries the PYTHONPATH rule. The spy
# below returns a FAKE CompletedProcess -- this test's only job is the
# argv/cwd/env SHAPE, never a real engine scan's own outcome (a real scan
# is exercised separately, just below, by the missing/existing-repo cwd
# regression pin, where the real OS-level cwd behaviour is the actual
# thing under test).
# ===========================================================================


def test_p4_run_scan_spawns_with_dash_p_and_cwd_is_the_repo(tmp_path, monkeypatch):
    """Revert-red three ways -- drop "-P" from python_child()'s argv
    (argv[1] fails); put run_scan's cwd back to the install/checkout root
    instead of plan.repo (the cwd assertion fails); or drop/break the
    PYTHONPATH rule (the shape-portable env-content assertion fails)."""
    repo = tmp_path / "repo"
    repo.mkdir()
    plan = orch.plan(str(repo), out=str(tmp_path / "out"))
    captured = {}

    def spy(argv, **kwargs):
        captured["argv"] = argv
        captured["kwargs"] = kwargs
        return subprocess.CompletedProcess(args=argv, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(orch.subprocess, "run", spy)
    orch.run_scan(plan)
    assert captured["kwargs"]["cwd"] == str(plan.repo)
    assert captured["argv"][1] == "-P"
    assert captured["argv"][2:4] == ["-m", "ambitgraph"]
    _assert_pythonpath_shape(captured["kwargs"]["env"], _root_for(orch.__file__))


def test_a_relative_config_path_resolves_against_the_parents_cwd(tmp_path, monkeypatch):
    """PIN: a plan whose config_path is RELATIVE -- built the way
    test_p4_run_scan_spawns_with_dash_p_and_cwd_is_the_repo builds its
    plan, then given a config that only resolves against the
    PARENT's own cwd (monkeypatch.chdir(tmp_path); "cfg.json" written
    there; plan() keeps a customer-supplied config VERBATIM, so it never
    refuses a relative one -- no direct Plan() construction needed) --
    must reach the child's argv as an ABSOLUTE path resolved in the
    PARENT, never left relative for the child (whose own cwd is about to
    become plan.repo, a DIFFERENT directory, per run_scan's own
    `scan_cwd`) to misresolve. Same fake-CompletedProcess-spy shape as
    the run_scan spawn test above -- no real engine scan needed; only the
    argv's own "--config" value is under test. Revert-red:
    `str(plan.config_path)` passes the relative string "cfg.json"
    straight through instead of resolving it -- the
    equality assertion below fails, since "cfg.json" != the resolved
    absolute path."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "cfg.json").write_text('{"exclude_dirs": [".git"]}\n', encoding="utf-8")
    repo = tmp_path / "repo"
    repo.mkdir()
    plan = orch.plan(str(repo), out=str(tmp_path / "out"), config="cfg.json")
    assert not Path(plan.config_path).is_absolute()  # confirms the setup is genuinely relative
    captured = {}

    def spy(argv, **kwargs):
        captured["argv"] = argv
        return subprocess.CompletedProcess(args=argv, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(orch.subprocess, "run", spy)
    orch.run_scan(plan)
    idx = captured["argv"].index("--config")
    resolved_cfg = str(Path("cfg.json").resolve())
    assert captured["argv"][idx + 1] == resolved_cfg
    assert Path(resolved_cfg).is_absolute()
    assert captured["argv"][idx + 1] != str(repo / "cfg.json")  # never under plan.repo


# ===========================================================================
# A MISSING REPO: cwd=str(plan.repo) set unconditionally would make
# subprocess.run itself raise FileNotFoundError/NotADirectoryError for a
# typo'd repo path, BEFORE the
# child ever runs -- bypassing the honest ScanFailed path entirely and
# handing the customer a raw traceback. Real subprocess (like
# tests/test_map_serve.py's own
# test_exit_two_is_an_honest_failure_quoting_the_engines_own_output) --
# this is an OS-level cwd-validation guarantee a faked subprocess.run
# could never actually exercise (a fake spy never validates `cwd` at all).
# ===========================================================================


def test_a_missing_repo_never_raises_before_scanfailed_gets_the_chance(tmp_path, monkeypatch):
    """PIN: a plan whose repo does not exist raises ScanFailed
    (never a raw OSError/FileNotFoundError), and the spy sees cwd=None --
    the child ran in the PARENT's own cwd rather than a directory that
    does not exist. A plan whose repo DOES exist still gets cwd ==
    str(plan.repo) -- the positive control, in the same test so a reader
    sees both halves of the one is_dir() branch together. Revert-red:
    `cwd = str(plan.repo)` unconditionally, with no is_dir() guard --
    subprocess.run's own OS-level cwd check raises FileNotFoundError (or,
    on some Windows configurations, NotADirectoryError) before the child
    ever starts, so the missing-repo half goes red on an uncaught OSError
    instead of the expected ScanFailed."""
    _clear_ambient_path_env(monkeypatch)
    real_run = orch.subprocess.run
    captured = {}

    def spy(argv, **kwargs):
        captured["kwargs"] = kwargs
        return real_run(argv, **kwargs)

    monkeypatch.setattr(orch.subprocess, "run", spy)

    missing = tmp_path / "does-not-exist"
    p_missing = orch.plan(str(missing), out=str(tmp_path / "out-missing"))
    with pytest.raises(orch.ScanFailed):
        orch.run_scan(p_missing)
    assert captured["kwargs"]["cwd"] is None

    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    p_exists = orch.plan(str(repo), out=str(tmp_path / "out-exists"))
    orch.run_scan(p_exists)
    assert captured["kwargs"]["cwd"] == str(p_exists.repo)


# ===========================================================================
# The detached serve child gets the same guarantee: child_argv()
# itself returns (argv, env), and daemon.launch() -- the real
# orchestration, not child_argv() standalone -- threads env all the way
# through to the spawner.
# ===========================================================================


def test_p5a_child_argv_returns_a_pair_with_dash_p(tmp_path):
    """Revert-red: revert child_argv() to returning argv alone (a
    tuple-unpack error here), or drop the "-P" python_child() inserts
    (argv[1] fails)."""
    ns = argparse.Namespace(repo="r", out=None, config=None)
    argv, env = daemon.child_argv("py", ns, 1, 1)
    assert argv[1] == "-P"
    assert isinstance(env, dict)


def test_p5b_launch_threads_env_through_to_the_spawner(tmp_path):
    """Exercised through daemon.launch() itself, not child_argv()
    standalone -- the env carrying THIS worktree's PYTHONPATH rule reaches
    the spawner's own kwargs, checked shape-portably (see
    _assert_pythonpath_shape). Revert-red: stop unpacking child_argv()'s
    pair in launch() (`argv, env = child_argv(...)` reverted to `argv =
    child_argv(...)`), or drop `env=env` from launch()'s own
    spawn_detached() call, and seen["kwargs"] below never carries "env" --
    a KeyError.

    NOTE: this exercises daemon.spawn_detached() through the SAME name
    tests/conftest.py's autouse `_no_real_detached_spawn` fixture wraps
    for the whole suite (a real `popen=` is never reachable; a fake
    `popen=` -- this test's `spawner` -- passes through). That wrapper's
    own signature must accept and forward `env` for this call to reach
    the fake at all."""
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    seen = {}

    def spawner(argv, **kwargs):
        seen["kwargs"] = kwargs
        return _FakeProc(pid=555)

    ns = argparse.Namespace(repo="myrepo", port=0, out=None, config=None)
    daemon.launch(
        ns, out_dir, "myrepo", 60,
        reader=_reader_appears_after_spawn({"repo": "myrepo", "port": 54321, "pid": 555}),
        prober=lambda p, t, fresh=False: {"repo": "myrepo", "port": 54321, "pid": 555},
        spawner=spawner, clock=_FakeClock(),
        platform="win32", sys_executable="py")
    env_seen = seen["kwargs"]["env"]
    assert isinstance(env_seen, dict)
    _assert_pythonpath_shape(env_seen, _root_for(orch.__file__))
