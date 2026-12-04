"""tests/test_map_daemon.py -- ambit_map/daemon.py: the detached launcher's
own unit tests: ONE COMMAND -- `ambit map <repo>` scans, serves, opens the
browser, prints how to stop, and RETURNS.

Every test here is a PURE unit test over injected fakes -- no real process is
ever spawned (`popen=`/`spawner=` is always a fake returning an object with a
`.pid`), and no real OS clock/sleep governs a poll loop (`clock=` is always
a fake). Only the two tests that prove the launcher's own requests skip a
configured HTTP proxy open a real socket: they bind a throwaway server on
127.0.0.1 and send it one request each. The served harness (the real map
server, the idle watchdog on a real clock, `/health`/`/ping`) is
tests/test_map_serve_daemon.py.

Docstring convention: every test names the claim it pins -- an E label,
numbered as the class names number them (TestE1SpawnShape pins E1,
TestE3ServeFileFailClosed E3), a test that also reaches another claim
naming both -- and the visible failure mode if the code regresses.
"""
import argparse
import json
import subprocess
from pathlib import Path

import pytest

from ambit_map import cli as mapcli
from ambit_map import daemon
from ambit_map import orchestrate as orch
from ambit_map import registry as reg

ROOT_DAEMON_SRC = daemon.__file__


# ===========================================================================
# fakes -- no real socket, no real process, no real clock, anywhere below
# ===========================================================================


class FakeClock:
    """A duck-typed clock: .now() -> float, .sleep(seconds) -- driven
    entirely by hand, so a poll loop advances with no real wall-clock delay
    and no test in this file ever sleeps for real."""

    def __init__(self, start=0.0):
        self.t = start
        self.sleeps = []

    def now(self):
        return self.t

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.t += seconds


class FakeProc:
    """What a fake `popen=`/`spawner=` returns: a subprocess.Popen stand-in
    carrying just `.pid` and `.poll()` -- the two attributes daemon.py ever
    reads off a spawned child."""

    def __init__(self, pid=4242):
        self.pid = pid
        self._code = None

    def poll(self):
        return self._code

    def die(self, code=1):
        self._code = code


@pytest.fixture
def out_dir(tmp_path):
    d = tmp_path / "out"
    d.mkdir()
    return d


def _write_serve_json(out_dir, **overrides):
    # "token" defaults present so a test that writes a file by hand and
    # expects it to pass FULL identity (reason is None, not
    # _WHY_NO_TOKEN) never has to repeat it at every call site. A test
    # that specifically wants to pin the tokenless case
    # -- alive, confirmed to be this program's own, but KEPT rather than removed, `reason` ==
    # daemon._WHY_NO_TOKEN -- passes token=None (json.dumps keeps the key
    # with a null value, which `.get("token")` still reads as falsy) or
    # omits it via a raw write.
    data = {"v": 1, "pid": 1, "port": 5, "repo": "r", "token": "tok"}
    data.update(overrides)
    (out_dir / daemon.SERVE_FILENAME).write_text(json.dumps(data), encoding="utf-8")


# ===========================================================================
# E1 -- THE SPAWN SHAPE (unit, patched subprocess.Popen): the argv, the
# platform's creation flags / session flag, the redirections, and that the
# parent never calls serve_forever. Fails as a wrong argv.
# ===========================================================================

class TestE1SpawnShape:

    def test_child_argv_is_the_mechanism_shape(self):
        """E1: the base argv is exactly this shape -- repo,
        --foreground, --no-open, --port, --idle-minutes, nothing else when
        out/config/patience were never set. Fails as a wrong argv."""
        ns = argparse.Namespace(repo="some/repo", out=None, config=None)
        argv, env = daemon.child_argv("C:\\py\\python.exe", ns, 8787, 60)
        assert argv == ["C:\\py\\python.exe", "-P", "-m", "ambitgraph", "map", "some/repo",
                         "--foreground", "--no-open", "--port", "8787",
                         "--idle-minutes", "60"]
        assert isinstance(env, dict)

    def test_child_argv_passes_out_config_patience_through_when_set(self):
        """E1 + the argv pass-through of --out/--config/--patience (E7)."""
        ns = argparse.Namespace(repo="r", out="o", config="c.json", patience=True)
        argv, env = daemon.child_argv("py", ns, 0, 5)
        assert argv == ["py", "-P", "-m", "ambitgraph", "map", "r",
                         "--foreground", "--no-open", "--port", "0",
                         "--idle-minutes", "5",
                         "--out", "o", "--config", "c.json", "--patience"]

    def test_child_argv_omits_out_config_patience_when_falsy(self):
        """A falsy (None/False) out/config/patience never appears in the
        argv -- fails as a stray '--out None' or '--patience' string."""
        ns = argparse.Namespace(repo="r", out=None, config=None, patience=False)
        argv, env = daemon.child_argv("py", ns, 1, 1)
        assert "--out" not in argv
        assert "--config" not in argv
        assert "--patience" not in argv

    def test_child_argv_works_off_a_bare_namespace(self):
        """E7: getattr with a default, never a bare attribute -- a
        Namespace with no .out/.config/.patience at all must not raise
        AttributeError."""
        ns = argparse.Namespace(repo="r")
        argv, env = daemon.child_argv("py", ns, 1, 1)
        assert argv == ["py", "-P", "-m", "ambitgraph", "map", "r", "--foreground",
                         "--no-open", "--port", "1", "--idle-minutes", "1"]

    def test_spawn_detached_windows_shape(self, tmp_path):
        """E1, Windows leg: DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
        stdin DEVNULL, close_fds, no start_new_session. Pinned by `platform=`
        injection (the default_out_dir precedent) so it is provable on any
        machine. Fails as missing/wrong creation flags."""
        calls = {}

        def fake_popen(argv, **kwargs):
            calls["argv"] = argv
            calls["kwargs"] = kwargs
            return FakeProc(pid=111)

        log_path = tmp_path / "log.txt"
        pid = daemon.spawn_detached(["py", "-m", "ambitgraph", "map", "r"], log_path,
                                     platform="win32", popen=fake_popen)
        assert pid == 111
        assert calls["argv"] == ["py", "-m", "ambitgraph", "map", "r"]
        assert calls["kwargs"]["stdin"] == subprocess.DEVNULL
        assert calls["kwargs"]["close_fds"] is True
        assert "start_new_session" not in calls["kwargs"]
        flags = calls["kwargs"]["creationflags"]
        detached = getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
        new_group = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
        assert flags & detached
        assert flags & new_group

    def test_spawn_detached_posix_shape(self, tmp_path):
        """E1, POSIX leg: start_new_session=True, no Windows
        creationflags at all. Fails as a missing session flag."""
        calls = {}

        def fake_popen(argv, **kwargs):
            calls["kwargs"] = kwargs
            return FakeProc(pid=222)

        log_path = tmp_path / "log.txt"
        pid = daemon.spawn_detached(["py"], log_path, platform="linux", popen=fake_popen)
        assert pid == 222
        assert calls["kwargs"]["start_new_session"] is True
        assert "creationflags" not in calls["kwargs"]

    def test_spawn_detached_redirects_stdout_and_stderr_to_the_same_log(self, tmp_path):
        """E1: the child's output goes to ONE log file (append), stdout and
        stderr both -- fails as two different streams, or output silently
        going nowhere (inherited from the parent's own console)."""
        calls = {}

        def fake_popen(argv, **kwargs):
            calls["kwargs"] = kwargs
            return FakeProc()

        log_path = tmp_path / "log.txt"
        daemon.spawn_detached(["py"], log_path, platform="win32", popen=fake_popen)
        assert calls["kwargs"]["stdout"] is calls["kwargs"]["stderr"]
        assert log_path.exists()  # opened for the redirect

    def test_spawn_detached_returns_only_the_pid_never_a_process_handle(self, tmp_path):
        """E1's own documented return shape: `-> pid`. A caller that wants
        the full object uses the optional `on_spawned` hook instead --
        fails as a caller downstream receiving something other than an
        int."""
        def fake_popen(argv, **kwargs):
            return FakeProc(pid=333)

        pid = daemon.spawn_detached(["py"], tmp_path / "log.txt", platform="win32",
                                     popen=fake_popen)
        assert isinstance(pid, int) and pid == 333

    def test_spawn_detached_on_spawned_hook_receives_the_full_object(self, tmp_path):
        """The optional on_spawned hook launch() uses internally to keep a
        `.poll()`-capable handle for an honest DAEMON_DIED exit code,
        without widening spawn_detached's own pinned return type."""
        captured = {}

        def fake_popen(argv, **kwargs):
            return FakeProc(pid=444)

        daemon.spawn_detached(["py"], tmp_path / "log.txt", platform="win32",
                               popen=fake_popen,
                               on_spawned=lambda proc: captured.setdefault("proc", proc))
        assert captured["proc"].pid == 444

    def test_child_argv_cmd_name_defaults_to_map_byte_unchanged(self):
        """THE SERVE FLAVOR: a caller
        that never passes `cmd_name` must still get the byte-identical
        "map" tail -- the same assertion
        test_child_argv_is_the_mechanism_shape above already pins, kept
        here as the explicit 'the parameter changes nothing by default'
        companion."""
        ns = argparse.Namespace(repo="some/repo", out=None, config=None)
        argv, env = daemon.child_argv("C:\\py\\python.exe", ns, 8787, 60)
        assert argv[4] == "map"

    def test_child_argv_cmd_name_mapllm_produces_the_mapllm_tail(self):
        """THE SERVE FLAVOR: cmd_name="mapllm" changes ONLY the subcommand
        word -- every other argv element (repo, --foreground, --no-open,
        --port, --idle-minutes) is unaffected. REVERT-RED: drop the
        `cmd_name` parameter (or stop threading it into `tail`) and this
        argv's index 4 reads "map" instead of "mapllm" -- a cross-wire
        (a mapllm detached child would silently re-enter
        `ambit map` instead of the conductor loop)."""
        ns = argparse.Namespace(repo="some/repo", out=None, config=None)
        argv, env = daemon.child_argv("C:\\py\\python.exe", ns, 8787, 60,
                                      cmd_name="mapllm")
        assert argv == ["C:\\py\\python.exe", "-P", "-m", "ambitgraph", "mapllm",
                         "some/repo", "--foreground", "--no-open", "--port", "8787",
                         "--idle-minutes", "60"]

    def test_daemon_module_never_calls_serve_forever(self):
        """E1: 'the parent never calls serve_forever' -- serve_forever is
        the CHILD's own blocking loop (--foreground's process only). Fails
        as this module ever importing or invoking it."""
        src = daemon.__loader__.get_source(daemon.__name__)
        assert "serve_forever" not in src


# ===========================================================================
# E2 -- THE BROWSER GATE (unit, patched open_browser + a fake probe): the
# browser opens ONLY after /health answered; a child that dies first opens
# nothing and returns 2 with the log tail. Fails as a browser opened on a
# dead port.
# ===========================================================================

class TestE2BrowserGate:

    def test_launch_polls_the_file_until_it_appears_then_probes_exactly_once(self, out_dir):
        """E2: wait_for_server's RETRY loop polls the
        serve FILE (a cheap read, short interval) until it appears -- the
        one /health?fresh=1 probe happens only AFTER that, and is never
        itself retried (its own timeout already IS whatever budget
        remains -- there is nothing left to retry with). Fails as a probe
        attempted before the file exists, or a probe retried more than
        once."""
        reader_calls = {"n": 0}

        def reader_appears_on_the_4th_check(od):
            reader_calls["n"] += 1
            # 1st call: reattach()'s own pre-spawn check -- nothing yet.
            # 2nd/3rd: wait_for_server's own file-polling loop -- still
            # nothing (the child has not bound yet, in this fake).
            # 4th onward: the child's serve.json has appeared.
            if reader_calls["n"] < 4:
                return None
            return {"repo": "myrepo", "port": 1234}

        probe_calls = {"n": 0}

        def prober_once(port, timeout_s, fresh=False):
            probe_calls["n"] += 1
            return {"repo": "myrepo", "port": 1234, "pid": 1}

        ns = argparse.Namespace(repo="myrepo", port=0, out=None, config=None)
        rc, lines, url = daemon.launch(
            ns, out_dir, "myrepo", 60,
            reader=reader_appears_on_the_4th_check, prober=prober_once,
            spawner=lambda argv, **kw: FakeProc(), clock=FakeClock(),
            platform="win32", sys_executable="py")

        assert rc == 0
        assert url == "http://127.0.0.1:1234/"
        assert probe_calls["n"] == 1  # the probe itself is NEVER retried
        assert reader_calls["n"] >= 4  # the FILE check retried until it appeared
        assert any("map open at" in line for line in lines)

    def test_launch_cmd_name_mapllm_spawns_the_mapllm_child_and_names_it_in_the_stop_line(
            self, out_dir):
        """THE SERVE FLAVOR: launch(..., cmd_name="mapllm")
        must (a) spawn a child whose own argv carries "mapllm", never
        "map" -- otherwise a detached mapllm launch would silently
        re-enter `ambit map`, dropping the conductor loop entirely -- and
        (b) print a stop instruction naming "mapllm" (cmd=None is
        resolved from cmd_name here, since this test never passes `cmd`
        explicitly, the same default resolution cmd_map's own explicit
        `cmd=` bypasses). REVERT-RED: revert either child_argv's own
        cmd_name threading or launch()'s `cmd = invocation_form() + " " +
        cmd_name` fallback (back to the literal " map") and one of the
        two assertions below fails."""
        spawned = {}

        def reader_appears_on_the_2nd_check(od):
            reader_appears_on_the_2nd_check.n = getattr(
                reader_appears_on_the_2nd_check, "n", 0) + 1
            if reader_appears_on_the_2nd_check.n < 2:
                return None
            return {"repo": "myrepo", "port": 1234}

        def prober_once(port, timeout_s, fresh=False):
            return {"repo": "myrepo", "port": 1234, "pid": 1}

        def fake_spawner(argv, **kwargs):
            spawned["argv"] = argv
            return FakeProc()

        ns = argparse.Namespace(repo="myrepo", port=0, out=None, config=None)
        rc, lines, url = daemon.launch(
            ns, out_dir, "myrepo", 60,
            reader=reader_appears_on_the_2nd_check, prober=prober_once,
            spawner=fake_spawner, clock=FakeClock(),
            platform="win32", sys_executable="py", cmd_name="mapllm")

        assert rc == 0
        assert spawned["argv"][4] == "mapllm"
        assert any("mapllm myrepo" in line for line in lines)

    def test_the_probe_that_gates_the_browser_is_the_fresh_one(self, out_dir):
        """The first-start probe
        that gates the browser sends `/health?fresh=1`, never plain --
        the child was just spawned, so its very first answer must
        already reflect the tree it was asked to serve. The fake prober
        here records the exact URL wait_for_server called it with (not
        just a `fresh=` flag), pinning the real querystring shape.
        Fails as a browser opened on a plain (unforced) probe."""
        seen_urls = []
        reader_calls = {"n": 0}

        def reader_after_spawn(od):
            # 1st call is reattach()'s own pre-spawn check: nothing
            # recorded yet, so _confirm_identity never even reaches a
            # probe. Every call after that is wait_for_server polling for
            # the child's own serve.json.
            reader_calls["n"] += 1
            if reader_calls["n"] == 1:
                return None
            return {"repo": "myrepo", "port": 4321}

        def recording_prober(port, timeout_s, fresh=False):
            url = "http://127.0.0.1:{0}/health{1}".format(
                port, "?fresh=1" if fresh else "")
            seen_urls.append(url)
            return {"repo": "myrepo", "port": 4321, "pid": 1}

        ns = argparse.Namespace(repo="myrepo", port=0, out=None, config=None)
        rc, lines, url = daemon.launch(
            ns, out_dir, "myrepo", 60,
            reader=reader_after_spawn,
            prober=recording_prober,
            spawner=lambda argv, **kw: FakeProc(), clock=FakeClock(),
            platform="win32", sys_executable="py")

        assert rc == 0
        assert url == "http://127.0.0.1:4321/"
        # the FIRST probe daemon.launch ever makes is reattach()'s own
        # plain identity check (nothing recorded yet in this scenario, so
        # it never actually calls the prober); the probe that gates the
        # browser here -- wait_for_server's -- must be the fresh one.
        assert seen_urls == ["http://127.0.0.1:4321/health?fresh=1"]

    def test_launch_a_child_that_dies_first_opens_nothing(self, out_dir):
        """E2: a child_alive that reports dead -> DaemonDied inside
        wait_for_server, caught by launch() -> exit 2, url is None, the
        log's own tail is in the printed lines. Fails as a url returned
        for a server that was never actually reachable."""
        (out_dir / daemon.LOG_FILENAME).write_text(
            "Traceback (most recent call last):\nboom: the engine exited early\n",
            encoding="utf-8")
        ns = argparse.Namespace(repo="myrepo", port=0, out=None, config=None)
        rc, lines, url = daemon.launch(
            ns, out_dir, "myrepo", 60,
            reader=lambda od: None, prober=lambda p, t, fresh=False: None,
            spawner=lambda argv, **kw: FakeProc(), clock=FakeClock(),
            platform="win32", sys_executable="py",
            child_alive=lambda: False)

        assert rc == 2
        assert url is None
        assert any("could not start" in line for line in lines)
        assert any("boom" in line for line in lines)

    def test_launch_a_child_that_never_answers_times_out(self, out_dir):
        """The DaemonTimeout leg of the same gate: the child stays 'alive'
        (child_alive always True) but /health never answers within the
        budget -> exit 2, no url, never hangs forever."""
        clk = FakeClock()

        class ExpiringClock:
            def now(self):
                clk.t += 1000
                return clk.t

            def sleep(self, s):
                pass

        ns = argparse.Namespace(repo="myrepo", port=0, out=None, config=None)
        rc, lines, url = daemon.launch(
            ns, out_dir, "myrepo", 60, budget_s=1,
            reader=lambda od: None, prober=lambda p, t, fresh=False: None,
            spawner=lambda argv, **kw: FakeProc(), clock=ExpiringClock(),
            platform="win32", sys_executable="py",
            child_alive=lambda: True)

        assert rc == 2
        assert url is None

    def test_launch_never_spawns_when_reattach_finds_a_live_server(self, out_dir):
        """The other half of the gate: re-attach succeeds -> the browser
        gets the EXISTING server's url, and spawn_detached (via `spawner`)
        is never called at all. Fails as a redundant second server."""
        spawned = {"called": False}

        def spawner_should_not_run(argv, **kwargs):
            spawned["called"] = True
            return FakeProc()

        ns = argparse.Namespace(repo="myrepo", port=0, out=None, config=None)
        rc, lines, url = daemon.launch(
            ns, out_dir, "myrepo", 60,
            reader=lambda od: {"pid": 9, "port": 4321, "repo": "myrepo", "token": "tok"},
            prober=lambda p, t, fresh=False: {"repo": "myrepo", "pid": 9},
            pid_checker=lambda pid: True,
            spawner=spawner_should_not_run)

        assert spawned["called"] is False
        assert rc == 0
        assert url == "http://127.0.0.1:4321/"
        assert any("already running at" in line for line in lines)


# ===========================================================================
# The port fallback, seen from the
# LAUNCHER's own side -- `--port` defaults to None ("not given"); the
# child's own serve() (tests/test_map_serve_daemon.py's side) is the one that actually falls
# back to a free port on a bind failure, but ONLY when the caller never
# named a port. This module's own job is to notice the bound port differs
# from what was (or was not) asked for and report it honestly.
# ===========================================================================

class TestE18PortFallback:

    def _reader_appears_after_spawn(self, info):
        """A reader fake that mirrors the real sequence every launch()
        test in this file relies on: reattach()'s own pre-spawn check
        finds nothing (the file has not been written yet), and only calls
        after that see the child's own serve.json."""
        calls = {"n": 0}

        def reader(od):
            calls["n"] += 1
            if calls["n"] == 1:
                return None
            return info
        return reader

    def test_launch_with_port_none_and_a_different_bound_port_prints_port_taken(
            self, out_dir):
        """E18: requested_port is None (not given) and the child's own
        fallback bound something other than orch.DEFAULT_PORT --
        DAEMON_PORT_TAKEN(port=DEFAULT_PORT, bound=<real port>) is
        printed and launch still returns 0 with the REAL url. Revert the
        `requested_port is None` branch to never compare against
        orch.DEFAULT_PORT and this goes red (the line never appears)."""
        ns = argparse.Namespace(repo="myrepo", port=None, out=None, config=None)
        rc, lines, url = daemon.launch(
            ns, out_dir, "myrepo", 60,
            reader=self._reader_appears_after_spawn({"repo": "myrepo", "port": 9999}),
            prober=lambda p, t, fresh=False: {"repo": "myrepo", "port": 9999, "pid": 1},
            spawner=lambda argv, **kw: FakeProc(), clock=FakeClock(),
            platform="win32", sys_executable="py")
        assert rc == 0
        assert url == "http://127.0.0.1:9999/"
        assert reg.DAEMON_PORT_TAKEN.format(port=orch.DEFAULT_PORT, bound=9999) in lines

    def test_launch_with_port_none_and_the_default_bound_prints_nothing(self, out_dir):
        """The negative half: requested None, bound == orch.DEFAULT_PORT
        (the common, no-fallback-needed case) -- DAEMON_PORT_TAKEN never
        appears."""
        ns = argparse.Namespace(repo="myrepo", port=None, out=None, config=None)
        rc, lines, url = daemon.launch(
            ns, out_dir, "myrepo", 60,
            reader=self._reader_appears_after_spawn(
                {"repo": "myrepo", "port": orch.DEFAULT_PORT}),
            prober=lambda p, t, fresh=False: {"repo": "myrepo", "port": orch.DEFAULT_PORT,
                                               "pid": 1},
            spawner=lambda argv, **kw: FakeProc(), clock=FakeClock(),
            platform="win32", sys_executable="py")
        assert rc == 0
        assert not any("busy with something else" in line for line in lines)

    def test_launch_with_port_zero_never_prints_port_taken_even_though_bound_differs(
            self, out_dir):
        """requested_port == 0 ("OS, pick one") is the caller ASKING for a
        free port -- the bound port always differs from the literal 0, and
        that is the normal outcome the caller asked for, never "busy"."""
        ns = argparse.Namespace(repo="myrepo", port=0, out=None, config=None)
        rc, lines, url = daemon.launch(
            ns, out_dir, "myrepo", 60,
            reader=self._reader_appears_after_spawn({"repo": "myrepo", "port": 54321}),
            prober=lambda p, t, fresh=False: {"repo": "myrepo", "port": 54321, "pid": 1},
            spawner=lambda argv, **kw: FakeProc(), clock=FakeClock(),
            platform="win32", sys_executable="py")
        assert rc == 0
        assert not any("busy with something else" in line for line in lines)

    def test_the_terminal_prints_the_port_line_when_it_applies_then_the_url_line_and_nothing_else(
            self, tmp_path):
        """THE DELETED NOTICE'S OWN SHAPE PIN: the two terminal shapes a
        stranger can actually see on a FRESH start of the DEFAULT
        (launcher) path, pinned directly on daemon.launch() itself --
        NEVER faked, so a revert bringing the deleted notice back shows
        up here. cmd_map's own print loop (a plain `for line in lines:
        print(line, flush=True)`, pinned separately at
        test_cmd_map_default_path_prints_daemon_open_to_stdout_flushed
        in TestAcceptanceScriptGate) is a faithful, order-preserving
        pipe over whatever daemon.launch() returns, so pinning `lines`
        here IS pinning the terminal. Each case below reuses this
        class's own `_reader_appears_after_spawn` fake and the FakeProc/
        FakeClock process-boundary fakes every launch() test in this
        file already uses -- no new fixture pattern. THE THIRD shape --
        a start over a stale record -- is its own test right below this
        one: a red in either of THESE two cases can never be confused
        for a red in that one, and vice versa.

        (1) a fresh start on the default port: ONE line, reg.DAEMON_OPEN.
        Revert-red: any change that adds a line here (a status line, a
        receipt, anything) turns this into more than one line -- red.

        (2) a fresh start where the default port was busy: TWO lines,
        reg.DAEMON_PORT_TAKEN then reg.DAEMON_OPEN, in that order.
        Revert-red: revert the port-fallback comparison (or swap the
        two lines' order) and this goes red -- either PORT_TAKEN never
        appears, or it appears in the wrong slot.

        Both cases compute their own expected {cmd} via
        daemon.invocation_form() + " map" -- the SAME function the
        production code under test calls, so this pins launch()'s own
        wiring of {cmd} into reg.DAEMON_OPEN, never invocation_form()'s
        own correctness (that is pinned separately, with a literal
        expected value, by test_map_cli.py's own invocation_form tests)."""
        # ---- (1) fresh start, default port never busy ----
        case1_dir = tmp_path / "case1"
        case1_dir.mkdir()
        ns1 = argparse.Namespace(repo="myrepo", port=None, out=None, config=None)
        rc, lines, url = daemon.launch(
            ns1, case1_dir, "myrepo", 60,
            reader=self._reader_appears_after_spawn(
                {"repo": "myrepo", "port": orch.DEFAULT_PORT}),
            prober=lambda p, t, fresh=False: {"repo": "myrepo", "port": orch.DEFAULT_PORT,
                                               "pid": 1},
            spawner=lambda argv, **kw: FakeProc(), clock=FakeClock(),
            platform="win32", sys_executable="py")
        assert rc == 0
        assert lines == [reg.DAEMON_OPEN.format(
            url="http://127.0.0.1:{0}/".format(orch.DEFAULT_PORT), repo="myrepo",
            cmd=daemon.invocation_form() + " map", minutes=60, minute_word="minutes", out="")]

        # ---- (2) fresh start, default port WAS busy ----
        case2_dir = tmp_path / "case2"
        case2_dir.mkdir()
        ns2 = argparse.Namespace(repo="myrepo", port=None, out=None, config=None)
        rc, lines, url = daemon.launch(
            ns2, case2_dir, "myrepo", 60,
            reader=self._reader_appears_after_spawn({"repo": "myrepo", "port": 9999}),
            prober=lambda p, t, fresh=False: {"repo": "myrepo", "port": 9999, "pid": 1},
            spawner=lambda argv, **kw: FakeProc(), clock=FakeClock(),
            platform="win32", sys_executable="py")
        assert rc == 0
        assert lines == [
            reg.DAEMON_PORT_TAKEN.format(port=orch.DEFAULT_PORT, bound=9999),
            reg.DAEMON_OPEN.format(url="http://127.0.0.1:9999/", repo="myrepo",
                                    cmd=daemon.invocation_form() + " map",
                                    minutes=60, minute_word="minutes", out=""),
        ]

    def test_a_map_started_with_out_gets_a_stop_instruction_carrying_that_out(
            self, tmp_path):
        """The printed stop command must be runnable AS PRINTED: a map
        launched with --out records its state under that directory, so a
        stop command omitting it searches the default directory, finds
        nothing, and claims no map is running while the server holds its
        port. The instruction therefore echoes the --out the caller typed --
        on Windows, double-quoted when it holds a space, so the printed line
        survives a shell -- and a launch without --out prints exactly the
        line it always printed."""
        case_dir = tmp_path / "case-out"
        case_dir.mkdir()
        for typed, echoed in (("mydir", " --out mydir"),
                              ("my dir", ' --out "my dir"')):
            namespace = argparse.Namespace(repo="myrepo", port=None,
                                           out=typed, config=None)
            rc, lines, url = daemon.launch(
                namespace, case_dir, "myrepo", 60,
                reader=self._reader_appears_after_spawn(
                    {"repo": "myrepo", "port": orch.DEFAULT_PORT}),
                prober=lambda p, t, fresh=False: {
                    "repo": "myrepo", "port": orch.DEFAULT_PORT, "pid": 1},
                spawner=lambda argv, **kw: FakeProc(), clock=FakeClock(),
                platform="win32", sys_executable="py")
            assert rc == 0
            assert lines == [reg.DAEMON_OPEN.format(
                url="http://127.0.0.1:{0}/".format(orch.DEFAULT_PORT),
                repo="myrepo", cmd=daemon.invocation_form() + " map",
                minutes=60, minute_word="minutes", out=echoed)]
            # the one line a stranger acts on carries the --out they typed
            assert "--out" in lines[0] and typed in lines[0]

    def test_a_repository_typed_with_a_space_is_quoted_in_the_stop_instruction(
            self, tmp_path):
        """The stop command echoes the repository as typed, and on Windows a
        typed value holding a space is double-quoted, as the --out is, so the
        printed line runs as one argument in a shell."""
        case_dir = tmp_path / "case-repo-space"
        case_dir.mkdir()
        namespace = argparse.Namespace(repo="my repo", port=None, out=None, config=None)
        rc, lines, url = daemon.launch(
            namespace, case_dir, "my repo", 60,
            reader=self._reader_appears_after_spawn(
                {"repo": "my repo", "port": orch.DEFAULT_PORT}),
            prober=lambda p, t, fresh=False: {
                "repo": "my repo", "port": orch.DEFAULT_PORT, "pid": 1},
            spawner=lambda argv, **kw: FakeProc(), clock=FakeClock(),
            platform="win32", sys_executable="py")
        assert rc == 0
        assert lines[-1].endswith(' map "my repo" --stop'), lines[-1]

    def test_the_stop_instruction_quotes_each_typed_value_for_the_platforms_shell(
            self, tmp_path):
        """Each typed value in the printed stop command is one shell word on
        the platform the line is printed for. On Windows a value holding white
        space or a character cmd.exe treats specially is double-quoted, with
        the backslashes that end it doubled; elsewhere shlex.quote writes it."""
        cases = (
            ("win32", ".\\my repo\\", None, ' map ".\\my repo\\\\" --stop'),
            ("win32", "a&calc", None, ' map "a&calc" --stop'),
            ("win32", "myrepo", "o;id", ' map myrepo --out "o;id" --stop'),
            ("linux", "my $(id) repo", None, " map 'my $(id) repo' --stop"),
            ("linux", "myrepo", "/tmp/o;id", " map myrepo --out '/tmp/o;id' --stop"),
        )
        for i, (platform, repo, out, tail) in enumerate(cases):
            case_dir = tmp_path / "case-{0}".format(i)
            case_dir.mkdir()
            namespace = argparse.Namespace(repo=repo, port=None, out=out, config=None)
            rc, lines, url = daemon.launch(
                namespace, case_dir, repo, 60,
                reader=self._reader_appears_after_spawn(
                    {"repo": repo, "port": orch.DEFAULT_PORT}),
                prober=lambda p, t, fresh=False, repo=repo: {
                    "repo": repo, "port": orch.DEFAULT_PORT, "pid": 1},
                spawner=lambda argv, **kw: FakeProc(), clock=FakeClock(),
                platform=platform, sys_executable="py")
            assert rc == 0
            assert lines[-1].endswith(tail), lines[-1]

    def test_a_stale_record_is_replaced_silently_and_the_terminal_prints_only_the_url_line(
            self, tmp_path):
        """THE THIRD SHAPE, split into its own test so a red in the
        port-fallback shapes above can never be confused for a red
        here, and vice versa -- each test's red is attributable to
        exactly one claim. A start over a REAL stale record produces
        the SAME one-line shape as a bare fresh start, because the
        stale record is removed silently: reg.DAEMON_OPEN, nothing
        else. daemon.launch() is called directly and NEVER faked --
        faking it here would make this pin vacuous the same way a
        `--status` call between a kill and a retry would: the code
        under test would never run, so nothing it does or doesn't print
        could ever be observed.

        A fake that discards the value it constrains cannot pin that
        value -- so the fakes below RECORD what they constrain:
        `pid_checker` records the pid it was asked to judge (`asked`);
        `reader` records what its own first (real) read returned
        (`seen_first`) and whether its own later (fake-child) branch
        found the old file already gone (`wrote_after_absence`). This
        proves the count-based dispatch inside `reader` actually
        reached the branches it claims to, rather than merely assuming
        it did because the final assertions happened to pass.

        --status (and any other already_running/reattach/probe call)
        removes a dead record as a side effect; anything between the
        write below and the daemon.launch() call right after it would
        make this pin vacuous -- it would pass with the stale-record
        notice still being printed, because the record would already
        be gone by the time the call under test ran. The write is the
        state; the call is the very next thing that touches case_dir.

        Revert-red: restore the deleted stale-record-notice constant to
        the registry and launch()'s deleted two-line block (`if reason
        is not None: lines.append(<that constant>.format(why=reason))`)
        and this goes red at the `lines ==` assertion below: line 1
        becomes the stale notice, never reg.DAEMON_OPEN.

        The expected {cmd} below is computed via daemon.invocation_form()
        + " map" -- the SAME function the production code calls, so this
        pins launch()'s own wiring, never invocation_form()'s own
        correctness (pinned separately, with a literal expected value,
        by test_map_cli.py's own invocation_form tests)."""
        case_dir = tmp_path / "stale_case"
        case_dir.mkdir()
        dead_pid = 999999999
        _write_serve_json(case_dir, pid=dead_pid, port=5, repo="myrepo")

        new_pid = 4321
        reader_calls = {"n": 0}
        seen_first = {}
        wrote_after_absence = None

        def reader(od):
            nonlocal wrote_after_absence
            reader_calls["n"] += 1
            if reader_calls["n"] == 1:
                # the identity check's OWN read -- the REAL stale
                # record, read for real off disk, judged stale by the
                # pid check below, and removed by the real removal code
                # (srv.remove_serve_file, exercised for real here).
                info = daemon.read_serve_file(od)
                seen_first["pid"] = info.get("pid") if info else None
                return info
            # stands in for the freshly spawned child's own first act
            # (writing its serve file) -- the one process-boundary fake
            # every launch() test in this file needs; everything above
            # this point in reattach()'s own identity check is real,
            # unfaked production code.
            if wrote_after_absence is None:
                wrote_after_absence = not (od / daemon.SERVE_FILENAME).exists()
                if wrote_after_absence:
                    _write_serve_json(od, pid=new_pid, port=orch.DEFAULT_PORT, repo="myrepo")
            return daemon.read_serve_file(od)

        asked = []

        def pid_checker(pid):
            asked.append(pid)
            return False

        ns = argparse.Namespace(repo="myrepo", port=None, out=None, config=None)
        rc, lines, url = daemon.launch(
            ns, case_dir, "myrepo", 60,
            reader=reader,
            # the real /health shape (repo + pid + port) -- a fake
            # whose shape is narrower than the real answer is a future
            # false green.
            prober=lambda p, t, fresh=False: {"repo": "myrepo", "pid": new_pid,
                                               "port": orch.DEFAULT_PORT},
            pid_checker=pid_checker,
            spawner=lambda argv, **kw: FakeProc(pid=new_pid), clock=FakeClock(),
            platform="win32", sys_executable="py")

        assert rc == 0
        assert lines == [reg.DAEMON_OPEN.format(
            url="http://127.0.0.1:{0}/".format(orch.DEFAULT_PORT), repo="myrepo",
            cmd=daemon.invocation_form() + " map", minutes=60, minute_word="minutes", out="")]

        # the fakes' own record of what they saw -- the identity check
        # really did judge THIS record's pid, the real read really did
        # hit the real dead record, and the "child" really did write
        # its own record only after the real removal had already run.
        assert asked == [dead_pid]
        assert seen_first["pid"] == dead_pid
        assert wrote_after_absence is True

        # the record was genuinely REPLACED on disk, never merely
        # re-described in a fake's return value.
        replaced = daemon.read_serve_file(case_dir)
        assert replaced["pid"] == new_pid
        assert replaced["pid"] != dead_pid

    def test_child_argv_omits_port_flag_when_port_is_none(self):
        """child_argv(None) -- the "not given" default -- omits
        --port entirely, letting the child's own parser fall back through
        DEFAULT_PORT then a free port. Revert `if port is not None` to
        unconditional and this goes red (a stray '--port None' string)."""
        ns = argparse.Namespace(repo="r", out=None, config=None)
        argv, env = daemon.child_argv("py", ns, None, 0)
        assert "--port" not in argv

    def test_map_daemon_refuses_a_named_busy_port_loudly(self, out_dir):
        """A port the user asked for EXPLICITLY (args.port = N) is
        never silently moved -- only the DEFAULT port ever falls back.
        The child's own serve() refuses that explicit bind with
        reg.BIND_REFUSED and exits before ever writing a serve file; the
        launcher observes this as the child dying (child_alive() ->
        False) and reports DAEMON_DIED with the log's own tail -- never
        DAEMON_PORT_TAKEN (that line means "the DEFAULT port was busy and
        something else was bound instead"; here NOTHING was ever bound),
        never a URL. A user who typed a port is not moved silently --
        only the default port ever falls back."""
        n = 54329
        (out_dir / daemon.LOG_FILENAME).write_text(
            reg.BIND_REFUSED.format(port=n, err="OSError 10048") + "\n", encoding="utf-8")
        ns = argparse.Namespace(repo="myrepo", port=n, out=None, config=None)
        rc, lines, url = daemon.launch(
            ns, out_dir, "myrepo", 60,
            reader=lambda od: None, prober=lambda p, t, fresh=False: None,
            spawner=lambda argv, **kw: FakeProc(), clock=FakeClock(),
            platform="win32", sys_executable="py",
            child_alive=lambda: False)
        assert rc == 2
        assert url is None
        assert any("could not start" in line for line in lines)  # DAEMON_DIED
        assert any(str(n) in line for line in lines)  # the log tail names the port
        assert not any("busy with something else" in line for line in lines)  # never PORT_TAKEN


# ===========================================================================
# E3 -- THE SERVE FILE (reader fail-closed, and the stale cases). Fails as
# a re-attach to the wrong map.
# ===========================================================================

class TestE3ServeFileFailClosed:

    def test_read_serve_file_absent(self, out_dir):
        """E3: no serve.json at all -> None, never raises."""
        assert daemon.read_serve_file(out_dir) is None

    def test_read_serve_file_unreadable_json(self, out_dir):
        """E3: a corrupt/non-JSON serve.json -> None, never raises."""
        (out_dir / daemon.SERVE_FILENAME).write_text("not json at all",
                                                       encoding="utf-8")
        assert daemon.read_serve_file(out_dir) is None

    def test_read_serve_file_not_a_dict(self, out_dir):
        """E3: valid JSON that is not an object -> None (fail-closed, not
        a crash on .get())."""
        (out_dir / daemon.SERVE_FILENAME).write_text("[1, 2, 3]", encoding="utf-8")
        assert daemon.read_serve_file(out_dir) is None

    def test_read_serve_file_wrong_schema_version(self, out_dir):
        """E3: a `v` that is not the one this module understands -> None,
        the same fail-closed posture as every other malformed-file case."""
        _write_serve_json(out_dir, v=2)
        assert daemon.read_serve_file(out_dir) is None

    def test_read_serve_file_valid(self, out_dir):
        """E3: a well-formed serve.json reads back byte-for-byte as a dict."""
        _write_serve_json(out_dir, pid=42, port=9, repo="r")
        assert daemon.read_serve_file(out_dir) == {"v": 1, "pid": 42, "port": 9, "repo": "r",
                                                     "token": "tok"}

    def test_reattach_absent_is_not_stale(self, out_dir):
        """E3: nothing recorded at all -> (None, None, None) -- absence is
        not staleness, and nothing is printed about it."""
        result = daemon.reattach(out_dir, "r", reader=lambda od: None)
        assert result == (None, None, None)

    def test_reattach_dead_pid_is_stale_and_removes_the_file(self, out_dir):
        """E3: a dead pid -> the file is removed and a reason is returned
        (never a re-attach to a server that is not there). Fails as a
        re-attach to a corpse."""
        _write_serve_json(out_dir, pid=999999999, port=5, repo="r")
        port, health, reason = daemon.reattach(out_dir, "r", pid_checker=lambda pid: False)
        assert (port, health) == (None, None)
        assert reason is not None
        assert not (out_dir / daemon.SERVE_FILENAME).exists()

    def test_reattach_live_pid_wrong_repo_is_stale_and_removes_the_file(self, out_dir):
        """E3: a live pid whose /health names a DIFFERENT repo -> stale,
        removed, reason returned. Fails as a re-attach to the wrong map --
        exactly what E3 exists to prevent."""
        _write_serve_json(out_dir, pid=1, port=5, repo="r")
        port, health, reason = daemon.reattach(
            out_dir, "r", pid_checker=lambda pid: True,
            prober=lambda p, t, fresh=False: {"repo": "SOME_OTHER_REPO"})
        assert (port, health) == (None, None)
        assert reason is not None
        assert not (out_dir / daemon.SERVE_FILENAME).exists()

    def test_reattach_unreachable_health_is_stale_and_removes_the_file(self, out_dir):
        """E3: a live pid whose /health never answers -> treated as stale
        too (never trusted as 'probably fine'). Removed, reason returned."""
        _write_serve_json(out_dir, pid=1, port=5, repo="r")
        port, health, reason = daemon.reattach(
            out_dir, "r", pid_checker=lambda pid: True, prober=lambda p, t, fresh=False: None)
        assert (port, health) == (None, None)
        assert reason is not None
        assert not (out_dir / daemon.SERVE_FILENAME).exists()

    def test_reattach_tokenless_record_survives_and_the_probe_is_made(self, out_dir):
        """A serve file with no "token" key at all is alive and
        confirmed OURS by every other check (pid alive, plain /health
        names this repo, health's own pid matches) -- this IS real
        evidence of a live map, not absence, so it is never removed on
        the token check alone. The file SURVIVES and the FRESH probe
        IS made (re-attach proceeds exactly as the fully-confirmed case
        does), with `reason` carrying daemon._WHY_NO_TOKEN through so a
        caller can still disclose the stop-mechanism gap. Move the
        token check above the identity checks and this goes red: the file
        would be gone and the fresh prober would never even be called."""
        (out_dir / daemon.SERVE_FILENAME).write_text(
            json.dumps({"v": 1, "pid": 1, "port": 5, "repo": "r"}), encoding="utf-8")
        probed = {"plain": False, "fresh": False}

        def prober(port, timeout_s, fresh=False):
            probed["fresh" if fresh else "plain"] = True
            return {"repo": "r", "pid": 1}

        port, health, reason = daemon.reattach(
            out_dir, "r", pid_checker=lambda pid: True, prober=prober)
        assert probed == {"plain": True, "fresh": True}
        assert port == 5
        assert health is not None
        assert reason == daemon._WHY_NO_TOKEN
        assert (out_dir / daemon.SERVE_FILENAME).exists()  # SURVIVES

    def test_reattach_tokenless_record_whose_probe_refuses_is_removed_as_unreachable(
            self, out_dir):
        """The other half: "tokenless" does not mean "never removed"
        -- it means "not removed on the token check alone". A
        tokenless record whose own plain /health refuses is still stale
        by the ordinary _WHY_UNREACHABLE evidence, exactly like a
        token-carrying one."""
        (out_dir / daemon.SERVE_FILENAME).write_text(
            json.dumps({"v": 1, "pid": 1, "port": 5, "repo": "r"}), encoding="utf-8")

        port, health, reason = daemon.reattach(
            out_dir, "r", pid_checker=lambda pid: True,
            prober=lambda p, t, fresh=False: None)
        assert (port, health) == (None, None)
        assert reason == daemon._WHY_UNREACHABLE
        assert not (out_dir / daemon.SERVE_FILENAME).exists()

    def test_reattach_pid_mismatch_is_stale_and_removes_the_file(self, out_dir):
        """The file's own pid is alive, but the
        LIVE SERVER's plain /health answers with a DIFFERENT pid than the
        file recorded (pid reuse -- the file's pid now names some other,
        unrelated live process). Treated as stale, file removed,
        _WHY_PID_MISMATCH returned. Revert the
        `health.get("pid") != pid` check in _confirm_identity and this
        goes red (a re-attach to the wrong process)."""
        _write_serve_json(out_dir, pid=1, port=5, repo="r")
        port, health, reason = daemon.reattach(
            out_dir, "r", pid_checker=lambda pid: True,
            prober=lambda p, t, fresh=False: {"repo": "r", "pid": 999})
        assert (port, health) == (None, None)
        assert reason == daemon._WHY_PID_MISMATCH
        assert not (out_dir / daemon.SERVE_FILENAME).exists()

    def test_reattach_success_leaves_the_file_in_place(self, out_dir):
        """The positive case: alive and this program's own -> (port, health, None), and the
        serve file is untouched (nothing was stale)."""
        _write_serve_json(out_dir, pid=1, port=5, repo="r")
        port, health, reason = daemon.reattach(
            out_dir, "r", pid_checker=lambda pid: True,
            prober=lambda p, t, fresh=False: {"repo": "r", "pid": 1})
        assert port == 5
        assert health == {"repo": "r", "pid": 1}
        assert reason is None
        assert (out_dir / daemon.SERVE_FILENAME).exists()


# ===========================================================================
# E16 (the launcher half): reattach() calls the fresh
# probe EXACTLY ONCE, and only after the plain identity check passed. Fails
# as a rescan triggered by an identity check, or a browser opened on a tree
# the fresh probe never actually confirmed.
# ===========================================================================

class TestE16ReattachFreshOnce:

    def test_reattach_success_makes_exactly_two_probes_plain_then_fresh(self, out_dir):
        """E16: the identity check's own probe is PLAIN (fresh=False); only
        once it has passed does reattach() make its one further probe,
        WITH fresh=True -- and the health it returns is that fresh one,
        not the plain one (so a tree that changed between the two probes
        is reported as it is now, not as it was a moment ago)."""
        _write_serve_json(out_dir, pid=1, port=5, repo="r")
        seen_fresh_flags = []

        def prober(port, timeout_s, fresh=False):
            seen_fresh_flags.append(fresh)
            if not fresh:
                return {"repo": "r", "pid": 1, "fingerprint": "OLD"}
            return {"repo": "r", "pid": 1, "fingerprint": "NEW"}

        port, health, reason = daemon.reattach(out_dir, "r", pid_checker=lambda pid: True,
                                                 prober=prober)
        assert seen_fresh_flags == [False, True]
        assert health["fingerprint"] == "NEW"
        assert reason is None

    def test_reattach_never_probes_fresh_when_the_identity_check_fails(self, out_dir):
        """E16: a plain identity check that already fails (wrong repo,
        here) means reattach() never makes the fresh probe at all -- a
        second HTTP round trip to a server that just proved it is NOT
        this program's own would be pure waste, and the whole point of gating the fresh
        probe behind identity is to never trigger a stranger's rescan."""
        _write_serve_json(out_dir, pid=1, port=5, repo="r")
        seen_fresh_flags = []

        def prober(port, timeout_s, fresh=False):
            seen_fresh_flags.append(fresh)
            return {"repo": "SOME_OTHER_REPO"}

        daemon.reattach(out_dir, "r", pid_checker=lambda pid: True, prober=prober)
        assert seen_fresh_flags == [False]

    def test_reattach_never_probes_at_all_when_the_pid_is_already_dead(self, out_dir):
        """E16 (the cheaper half): a dead pid is caught before any HTTP
        round trip -- neither a plain nor a fresh probe is ever made."""
        _write_serve_json(out_dir, pid=999999999, port=5, repo="r")
        seen_fresh_flags = []

        def prober(port, timeout_s, fresh=False):
            seen_fresh_flags.append(fresh)
            return {"repo": "r"}

        daemon.reattach(out_dir, "r", pid_checker=lambda pid: False, prober=prober)
        assert seen_fresh_flags == []

    def test_reattach_fresh_probe_timeout_after_identity_passed_keeps_the_file(self, out_dir):
        """A live server's record must never be deleted just because its
        rescan is slow: identity confirms alive and this program's own (plain
        answers), but the FRESH probe -- the one that actually proves the
        current tree -- times out (a rescan still running, or bounded only
        by the engine's own budget). This is proof the server is BUSY, not
        proof of absence: the file is KEPT, port and the plain health are
        returned, and `reason` is the daemon._RESCANNING sentinel -- never
        one of the _WHY_* stale fragments, and never printed to a
        terminal either way. Fails as a live map's only record silently
        deleted."""
        _write_serve_json(out_dir, pid=1, port=5, repo="r")

        def prober(port, timeout_s, fresh=False):
            if not fresh:
                return {"repo": "r", "pid": 1, "fingerprint": "OLD"}
            return None  # the rescan never answered in time

        port, health, reason = daemon.reattach(out_dir, "r", pid_checker=lambda pid: True,
                                                 prober=prober)
        assert port == 5
        assert health == {"repo": "r", "pid": 1, "fingerprint": "OLD"}
        assert reason == daemon._RESCANNING
        assert (out_dir / daemon.SERVE_FILENAME).exists()  # KEPT, never removed

    def test_status_never_makes_a_fresh_probe(self, out_dir):
        """The other half of E16: --status is liveness
        only. Even though status() shares reattach()'s own identity-check
        helper, it must NEVER go on to make the fresh probe reattach()
        makes -- status is meant to be cheap and to never trigger a
        rescan on someone's running map."""
        _write_serve_json(out_dir, pid=1, port=5, repo="r")
        seen_fresh_flags = []

        def prober(port, timeout_s, fresh=False):
            seen_fresh_flags.append(fresh)
            return {"repo": "r", "pid": 1, "last_request_age_s": 1,
                    "idle_minutes": 0, "fingerprint": "x"}

        daemon.status(out_dir, "r", pid_checker=lambda pid: True, prober=prober)
        assert seen_fresh_flags == [False]

    def test_already_running_is_a_direct_thin_identity_check_never_a_fresh_probe(
            self, out_dir):
        """already_running(), called DIRECTLY (not
        through launch()'s DaemonDied recovery, the only path that
        reached it before this pin) -- with its own defaults resolved
        (reader/prober/pid_checker all None) -- confirms a live, matching
        record exactly as reattach() does, but WITHOUT ever making
        reattach()'s own further fresh probe (cmd_map's --foreground path
        needs to know "is one already up", never to force a rescan just
        to decide that). Fails as a rescan triggered by a refusal check,
        or a live record reported as absent."""
        _write_serve_json(out_dir, pid=1, port=5, repo="r")
        seen_fresh_flags = []
        # A matching engine stamp on both sides -- this test's own claim is
        # about the FRESH-PROBE question, never about the engine-changed
        # comparison (TestScanIdentityMapHalf owns that); giving both
        # sides the same stamp keeps `reason` at the value it had before
        # that comparison existed (None) so this pin still proves what it
        # always proved.
        engine = {"engine": "ambitgraph 0.9.0", "engine_fingerprint": "FP"}

        def prober(port, timeout_s, fresh=False):
            seen_fresh_flags.append(fresh)
            return {"repo": "r", "pid": 1, "engine": engine}

        info, health, reason, installed = daemon.already_running(
            out_dir, "r", pid_checker=lambda pid: True, prober=prober,
            identity_runner=_fake_identity_runner(engine))
        assert seen_fresh_flags == [False]  # identity only -- never fresh
        assert info == {"v": 1, "pid": 1, "port": 5, "repo": "r", "token": "tok"}
        assert health == {"repo": "r", "pid": 1, "engine": engine}
        assert reason is None

    def test_stop_dead_pid_never_probes_at_all(self, out_dir):
        """--stop's identity check short-circuits before any HTTP round
        trip when the pid is already dead -- no probe, plain or fresh."""
        _write_serve_json(out_dir, pid=1, port=5, repo="r")
        seen_fresh_flags = []

        def prober(port, timeout_s, fresh=False):
            seen_fresh_flags.append(fresh)
            return {"repo": "r", "pid": 1}

        daemon.stop(out_dir, "r", pid_checker=lambda pid: False, prober=prober)
        assert seen_fresh_flags == []

    def test_stop_live_pid_identity_probes_plain_only_never_fresh(self, out_dir):
        """--stop's IDENTITY check on a LIVE pid is plain, never fresh:
        the whole point of --stop is to decide whether to signal a
        process, not to trigger a rescan of it first. The POST /stop that
        follows identity, and the port-closed poll after that, are a
        SEPARATE concern (TestE6Stop below) -- both are faked here
        (poster succeeds immediately, the port reports closed on the very
        first poll) purely so this test never opens a real socket or
        sleeps for real while it isolates the ONE thing it pins: the
        identity probe's own fresh= flag."""
        _write_serve_json(out_dir, pid=1, port=5, repo="r", token="tok")
        seen_fresh_flags = []
        probe_n = {"n": 0}

        def prober(port, timeout_s, fresh=False):
            seen_fresh_flags.append(fresh)
            probe_n["n"] += 1
            if probe_n["n"] == 1:
                return {"repo": "r", "pid": 1}  # the identity check
            return None  # the port-closed poll -- closed on the first try

        rc, msg = daemon.stop(out_dir, "r", pid_checker=lambda pid: True, prober=prober,
                               poster=lambda port, token, timeout_s: 204,
                               clock=FakeClock())
        assert seen_fresh_flags == [False, False]  # identity AND the close-poll -- both plain
        assert rc == 0


# ===========================================================================
# The map's own engine-identity comparison: the serve file and /health
# carry an `engine` block -- {"engine": <"ambitgraph <version>" string>,
# "engine_fingerprint": <64-hex or None>} -- read VERBATIM off the served
# run's own symbols.json stamp (serve.engine_stamp()), never computed by
# ambit_map itself (it may not import ambitgraph, ever --
# tests/test_import_boundaries.py). already_running() compares that
# served stamp against a FRESH read of the CURRENTLY INSTALLED engine,
# obtained the only way this package may reach engine code: spawning
# `python -m ambitgraph identity` as a child (daemon._installed_engine_
# identity, python_child's own argv/env shape) and parsing its one JSON
# line -- ONLY when a live daemon was actually found, so a fresh start
# pays nothing. daemon.ENGINE_CHANGED is the reason when the two stamps
# differ (or the served one lacks an "engine" key at all -- a daemon
# started before this field existed); daemon.ENGINE_UNREADABLE is the
# reason when the child itself fails or answers nothing parseable, fail
# closed.
# cmd_map's --foreground path reads either reason to stop the old daemon
# and start fresh instead of refusing; --status reads the served stamp to
# name the running daemon's own version, no comparison, no child spawned.
# ===========================================================================

def _fake_identity_runner(engine_dict, returncode=0):
    """Replaces subprocess.run for daemon._installed_engine_identity --
    returns a real subprocess.CompletedProcess (the two attributes that
    function reads, .returncode and .stdout) built from `engine_dict`
    with no child ever spawned. `engine_dict=None` fakes a child that
    printed nothing parseable."""
    stdout = json.dumps(engine_dict) + "\n" if engine_dict is not None else "not json\n"

    def runner(argv, **kwargs):
        return subprocess.CompletedProcess(args=argv, returncode=returncode, stdout=stdout)
    return runner


class TestScanIdentityMapHalf:

    def test_installed_identity_check_carries_its_named_timeout(self):
        """The identity child's subprocess.run call must carry `timeout=`
        equal to daemon._IDENTITY_CHILD_TIMEOUT_S -- the module constant,
        never a bare literal that could drift from it silently. Guards the
        BOUND'S PRESENCE (a wrong or missing timeout kwarg), never a wall
        clock, so this pin cannot be made to red by machine contention the
        way a timing assertion could. Fails as the kwarg absent, or
        present with a different value than the named constant."""
        seen_kwargs = {}

        def capturing_runner(argv, **kwargs):
            seen_kwargs.update(kwargs)
            return subprocess.CompletedProcess(args=argv, returncode=0, stdout="{}\n")

        daemon._installed_engine_identity(runner=capturing_runner)
        assert seen_kwargs.get("timeout") == daemon._IDENTITY_CHILD_TIMEOUT_S

    def test_the_identity_child_opens_no_console_on_windows(self):
        """The identity child must be spawned with CREATE_NO_WINDOW.

        The scheduled ticks run this module under pythonw, which has no
        console of its own -- so a child spawned without that flag is
        given a NEW one, and a black window opens on the user's screen
        for as long as the child lives. Nothing this product does in the
        background may put anything on the user's screen.

        Asserted through the same injection points the pins beside this
        one use: the runner captures the kwargs, and the platform is
        injected so the Windows branch is exercised on any machine.
        """
        seen_kwargs = {}

        def capturing_runner(argv, **kwargs):
            seen_kwargs.update(kwargs)
            return subprocess.CompletedProcess(args=argv, returncode=0, stdout="{}\n")

        daemon._installed_engine_identity(runner=capturing_runner,
                                          platform="win32")
        flags = seen_kwargs.get("creationflags")
        assert flags is not None, (
            "the identity child carries no creationflags: under pythonw it "
            "opens a console window on the owner's screen")
        no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        assert flags & no_window, (
            f"creationflags={flags:#x} does not carry CREATE_NO_WINDOW "
            f"({no_window:#x})")

    def test_the_identity_child_carries_no_windows_flags_off_windows(self):
        """The control, and the reason the pin above measures something.

        `creationflags` is a Windows-only argument; passing it elsewhere
        is at best ignored and at worst an error, and a pin that only
        ever checked for its PRESENCE would be satisfied by a call that
        always passed it everywhere.
        """
        seen_kwargs = {}

        def capturing_runner(argv, **kwargs):
            seen_kwargs.update(kwargs)
            return subprocess.CompletedProcess(args=argv, returncode=0, stdout="{}\n")

        daemon._installed_engine_identity(runner=capturing_runner,
                                          platform="linux")
        assert "creationflags" not in seen_kwargs, (
            "a Windows-only creationflags argument was passed on a platform "
            "that has no such thing")

    def test_stop_post_carries_its_named_timeout(self, out_dir):
        """The /stop POST's own urlopen call must carry `timeout=` equal to
        daemon._STOP_POST_TIMEOUT_S when stop() is called with its default
        post_timeout_s -- the same presence-not-wall-clock guard as the
        identity pin above, over the poster injection point instead of
        the subprocess one."""
        _write_serve_json(out_dir, pid=1, port=5, repo="r")
        seen_kwargs = {}

        def capturing_poster(port, token, timeout_s):
            seen_kwargs["timeout_s"] = timeout_s
            return 204

        daemon.stop(out_dir, "r", pid_checker=lambda pid: True,
                    prober=lambda p, t, fresh=False: {"repo": "r", "pid": 1},
                    poster=capturing_poster)
        assert seen_kwargs.get("timeout_s") == daemon._STOP_POST_TIMEOUT_S

    def test_health_with_no_engine_key_is_engine_changed(self, out_dir):
        """A serve record from before the engine stamp existed: /health
        answers but carries no "engine" key at all. already_running() must report
        daemon.ENGINE_CHANGED -- never a plain confirmed reason and never
        staleness, since the record IS alive and IS this program's own, just built by a
        different engine. Fails as reason staying None (an old daemon kept
        forever) or the record being dropped as though absent."""
        _write_serve_json(out_dir, pid=1, port=5, repo="r")

        def prober(port, timeout_s, fresh=False):
            return {"repo": "r", "pid": 1}  # no "engine" key at all

        runner = _fake_identity_runner(
            {"engine": "ambitgraph 0.9.0", "engine_fingerprint": "CURRENT-FP"})
        info, health, reason, installed = daemon.already_running(
            out_dir, "r", pid_checker=lambda pid: True, prober=prober,
            identity_runner=runner)
        assert health == {"repo": "r", "pid": 1}  # kept, not removed
        assert reason == daemon.ENGINE_CHANGED
        assert installed == {"engine": "ambitgraph 0.9.0", "engine_fingerprint": "CURRENT-FP"}

    def test_health_with_a_differing_engine_fingerprint_is_engine_changed(self, out_dir):
        """A live daemon whose engine fingerprint differs from what
        `ambit identity` reports for the CURRENTLY installed engine -- an
        upgrade landed and the old daemon is still up. Reports
        daemon.ENGINE_CHANGED, health kept."""
        _write_serve_json(out_dir, pid=1, port=5, repo="r")

        def prober(port, timeout_s, fresh=False):
            return {"repo": "r", "pid": 1,
                    "engine": {"engine": "ambitgraph 0.8.0",
                               "engine_fingerprint": "OLD-FP"}}

        runner = _fake_identity_runner(
            {"engine": "ambitgraph 0.9.0", "engine_fingerprint": "NEW-FP"})
        info, health, reason, installed = daemon.already_running(
            out_dir, "r", pid_checker=lambda pid: True, prober=prober,
            identity_runner=runner)
        assert reason == daemon.ENGINE_CHANGED
        assert health["engine"]["engine_fingerprint"] == "OLD-FP"
        assert installed["engine"] == "ambitgraph 0.9.0"

    def test_health_with_the_same_engine_fingerprint_reattaches_as_today(self, out_dir):
        """The matching case: the daemon's own engine fingerprint equals
        the installed one right now. Must NOT report ENGINE_CHANGED --
        already_running() behaves exactly as it did before this
        comparison existed, on fingerprint agreement ALONE (the version strings below
        deliberately differ, and must not matter -- see the four-arm
        predicate test for the rule this asserts)."""
        _write_serve_json(out_dir, pid=1, port=5, repo="r")

        def prober(port, timeout_s, fresh=False):
            return {"repo": "r", "pid": 1,
                    "engine": {"engine": "ambitgraph 0.8.0",
                               "engine_fingerprint": "SAME-FP"}}

        runner = _fake_identity_runner(
            {"engine": "ambitgraph 0.9.0", "engine_fingerprint": "SAME-FP"})
        info, health, reason, installed = daemon.already_running(
            out_dir, "r", pid_checker=lambda pid: True, prober=prober,
            identity_runner=runner)
        assert reason is None

    def test_installed_identity_unreadable_is_engine_unreadable_fail_closed(self, out_dir):
        """The `ambit identity` child fails (non-zero exit, here) or prints
        no parseable line: already_running() must not silently trust the
        running daemon just because it could not check -- reports
        daemon.ENGINE_UNREADABLE, fail closed, the same "stop and start
        fresh" branch ENGINE_CHANGED takes in cmd_map."""
        _write_serve_json(out_dir, pid=1, port=5, repo="r")

        def prober(port, timeout_s, fresh=False):
            return {"repo": "r", "pid": 1,
                    "engine": {"engine": "ambitgraph 0.8.0",
                               "engine_fingerprint": "OLD-FP"}}

        runner = _fake_identity_runner(None, returncode=1)
        info, health, reason, installed = daemon.already_running(
            out_dir, "r", pid_checker=lambda pid: True, prober=prober,
            identity_runner=runner)
        assert reason == daemon.ENGINE_UNREADABLE
        assert installed is None

    @pytest.mark.parametrize("served,installed,expected", [
        pytest.param({"engine": "ambitgraph 0.8.0", "engine_fingerprint": "abc"},
                     {"engine": "ambitgraph 0.9.0", "engine_fingerprint": "abc"},
                     True, id="both-fingerprints-equal-versions-differ-MATCH"),
        pytest.param({"engine": "ambitgraph 0.8.0", "engine_fingerprint": "abc"},
                     {"engine": "ambitgraph 0.9.0", "engine_fingerprint": "xyz"},
                     False, id="both-fingerprints-present-differ-NO-MATCH"),
        pytest.param({"engine": "ambitgraph 0.8.0", "engine_fingerprint": None},
                     {"engine": "ambitgraph 0.8.0", "engine_fingerprint": None},
                     True, id="both-null-versions-equal-MATCH"),
        pytest.param({"engine": "ambitgraph 0.8.0", "engine_fingerprint": None},
                     {"engine": "ambitgraph 0.9.0", "engine_fingerprint": None},
                     False, id="both-null-versions-differ-NO-MATCH"),
    ])
    def test_engines_match_four_arms(self, served, installed, expected):
        """The map's own disclosed copy of the engine's same-build rule --
        a fingerprint match alone decides it regardless of the version
        strings (arm 1); a fingerprint mismatch alone refuses it
        regardless of anything else (arm 2); with both fingerprints null
        (an engine that could not compute one), the version strings
        decide instead, matching (arm 3) or not (arm 4). Fails as any one
        arm flipping, which would mean this disclosed copy has silently
        drifted from the rule it names itself after."""
        assert daemon._engines_match(served, installed) is expected

    def test_cmd_map_foreground_on_engine_changed_stops_the_old_daemon_and_starts_fresh(
            self, tmp_path, monkeypatch, capsys):
        """cmd_map's --foreground path, finding a live daemon whose engine
        differs, must not refuse the way an ordinary already-running record
        does: it stops the old daemon through daemon.stop() (out_dir/repo,
        the same call shape --stop's own branch uses), prints the one
        registry line naming both versions, and CONTINUES to scan and
        serve fresh -- never the refusal exit code. Fails as a refusal
        (nothing stopped, nothing served) or as stop() never reached."""
        repo = tmp_path / "repo"
        repo.mkdir()
        out_dir = orch.default_out_dir(repo.resolve())
        out_dir.mkdir(parents=True)
        (out_dir / daemon.SERVE_FILENAME).write_text(
            json.dumps({"v": 1, "pid": 1, "port": 5, "repo": str(repo.resolve()),
                        "token": "the-real-token",
                        "engine": {"engine": "ambitgraph 0.8.0",
                                   "engine_fingerprint": "OLD-FP"}}),
            encoding="utf-8")

        monkeypatch.setattr(
            daemon, "probe_health",
            lambda port, timeout_s, http_get=None, fresh=False:
                {"repo": str(repo.resolve()), "pid": 1,
                 "engine": {"engine": "ambitgraph 0.8.0", "engine_fingerprint": "OLD-FP"}})
        monkeypatch.setattr(daemon, "pid_alive", lambda pid, platform=None: True)
        monkeypatch.setattr(
            daemon, "_installed_engine_identity",
            lambda runner=None, timeout_s=10.0:
                {"engine": "ambitgraph 0.9.0", "engine_fingerprint": "NEW-FP"})

        stopped = {}

        def fake_stop(out_dir_arg, repo_arg):
            stopped["out_dir"] = out_dir_arg
            stopped["repo"] = repo_arg
            return 0, "stopped"

        monkeypatch.setattr(daemon, "stop", fake_stop)
        monkeypatch.setattr(orch, "bootstrap", lambda plan: (object(), object()))

        served = {}

        def fake_serve(plan, result, model, **kwargs):
            served["called"] = True
            return 0

        monkeypatch.setattr(mapcli.srv, "serve", fake_serve)

        parser = mapcli.build_parser()
        args = parser.parse_args([str(repo), "--foreground"])
        rc = mapcli.cmd_map(args)

        assert stopped == {"out_dir": out_dir, "repo": str(repo.resolve())}
        assert served.get("called") is True
        assert rc == 0
        out = capsys.readouterr().out
        assert "ambitgraph 0.8.0" in out
        assert "ambitgraph 0.9.0" in out

    @pytest.mark.parametrize("stop_return", [
        (1, "the port refused the stop token"),
        (2, "the stop attempt itself failed"),
    ])
    def test_cmd_map_foreground_on_a_refused_or_failed_stop_never_serves_over_it(
            self, tmp_path, monkeypatch, capsys, stop_return):
        """A refused (1) or failed (2) daemon.stop() must not be treated as
        a completed stop: the old daemon's own serve file is still there
        and its server is still bound, so scanning and serving now would
        write a FRESH serve file over the still-live daemon's record --
        two servers on two ports, one of them unreachable through that
        file ever again. cmd_map must read stop()'s return, print the
        message it carries, and return 2 -- never reach bootstrap or
        serve, never touch the serve file. Fails as rc == 0, bootstrap
        reached, or the stop message absent from the printed output."""
        repo = tmp_path / "repo"
        repo.mkdir()
        out_dir = orch.default_out_dir(repo.resolve())
        out_dir.mkdir(parents=True)
        serve_path = out_dir / daemon.SERVE_FILENAME
        original_bytes = json.dumps(
            {"v": 1, "pid": 1, "port": 5, "repo": str(repo.resolve()),
             "token": "the-real-token",
             "engine": {"engine": "ambitgraph 0.8.0", "engine_fingerprint": "OLD-FP"}}
        ).encode("utf-8")
        serve_path.write_bytes(original_bytes)

        monkeypatch.setattr(
            daemon, "probe_health",
            lambda port, timeout_s, http_get=None, fresh=False:
                {"repo": str(repo.resolve()), "pid": 1,
                 "engine": {"engine": "ambitgraph 0.8.0", "engine_fingerprint": "OLD-FP"}})
        monkeypatch.setattr(daemon, "pid_alive", lambda pid, platform=None: True)
        monkeypatch.setattr(
            daemon, "_installed_engine_identity",
            lambda runner=None, timeout_s=10.0:
                {"engine": "ambitgraph 0.9.0", "engine_fingerprint": "NEW-FP"})
        monkeypatch.setattr(daemon, "stop", lambda out_dir_arg, repo_arg: stop_return)

        bootstrap_calls = []

        def spy_bootstrap(plan):
            bootstrap_calls.append(True)
            return object(), object()

        monkeypatch.setattr(orch, "bootstrap", spy_bootstrap)
        monkeypatch.setattr(mapcli.srv, "serve",
                            lambda plan, result, model, **kwargs: 0)

        parser = mapcli.build_parser()
        args = parser.parse_args([str(repo), "--foreground"])
        rc = mapcli.cmd_map(args)

        assert rc == 2
        assert bootstrap_calls == []
        assert serve_path.read_bytes() == original_bytes
        assert stop_return[1] in capsys.readouterr().out

    def test_status_prints_the_running_daemons_engine(self, out_dir):
        """--status reports the engine of the running daemon: the printed
        line must carry the served engine's version and a fingerprint
        prefix, so a reader can tell an old map from a fresh one without
        opening it -- and never the FULL digest, which is longer than a
        status line needs. Fails as the engine block read but never
        reaching the printed message."""
        _write_serve_json(out_dir, pid=1, port=5, repo="r")

        def prober(port, timeout_s, fresh=False):
            return {"repo": "r", "pid": 1, "last_request_age_s": 1,
                    "idle_minutes": 0, "fingerprint": "x",
                    "engine": {"engine": "ambitgraph 0.8.0",
                               "engine_fingerprint": "abcdef0123456789"}}

        rc, message = daemon.status(out_dir, "r", pid_checker=lambda pid: True,
                                     prober=prober)
        assert rc == 0
        assert "ambitgraph 0.8.0" in message
        assert "abcdef012345" in message  # first twelve hex chars
        assert "abcdef0123456789" not in message  # never the full digest

    def test_installed_engine_identity_reads_the_real_ambit_identity_command(self):
        """INTEGRATION PIN, not a unit test -- tests/ may import the engine
        and spawn real children (this module's own no-real-process rule
        guards ITS test doubles, not the wire to the real thing). Spawns
        the REAL `python -m ambitgraph identity` child. Skipped, with its
        reason printed, only when that command does not exist on the
        installed engine -- MUST EXECUTE, never stay skipped, once it
        does."""
        argv, env = orch.python_child("ambitgraph", ["identity"])
        proc = subprocess.run(argv, cwd=None, env=env, capture_output=True,
                              text=True, encoding="utf-8", errors="replace",
                              timeout=30)
        if proc.returncode != 0:
            pytest.skip(
                "`python -m ambitgraph identity` does not exist on the "
                "installed engine (exit {0})".format(proc.returncode))
        last_line = proc.stdout.strip().splitlines()[-1]
        data = json.loads(last_line)
        assert isinstance(data.get("engine"), str)
        assert data["engine"].startswith("ambitgraph ")
        assert "engine_fingerprint" in data


# ===========================================================================
# E6 -- --stop is a POST /stop with the serve file's own token (real
# harness in tests/test_map_serve_daemon.py; here, the pure logic over fakes): a
# clean close within budget -> DAEMON_STOPPED; a wrong token (403) ->
# reported, not retried, nothing removed; the server answered but its
# port never closed -> a fallback SIGNAL (never CTRL_BREAK -- that
# call can never reach a detached child on Windows at all), then
# DAEMON_STOP_FORCED. Exit codes stated. Fails as a survivor, or a
# traceback from any signal call.
# ===========================================================================

class TestE6Stop:

    def test_stop_posts_before_any_signal_and_the_port_closing_stops_it(self, out_dir):
        """Identity confirmed -> POST /stop with the file's own token
        -> the port closes within budget (polled, PLAIN) -> file removed,
        exit 0, DAEMON_STOPPED. No signal is ever sent on this path --
        the clean shutdown alone is what closed the port."""
        _write_serve_json(out_dir, pid=55, port=6, repo="r", token="secrettok")
        posted = []
        killed = {"called": False}
        probe_n = {"n": 0}

        def poster(port, token, timeout_s):
            posted.append((port, token))
            return 204

        def prober(port, timeout_s, fresh=False):
            probe_n["n"] += 1
            if probe_n["n"] == 1:
                return {"repo": "r", "pid": 55}  # identity
            return None  # port closed on the very next poll

        def killer_should_not_run(pid):
            killed["called"] = True

        rc, msg = daemon.stop(out_dir, "r", pid_checker=lambda pid: True, prober=prober,
                               poster=poster, killer=killer_should_not_run, clock=FakeClock())
        assert posted == [(6, "secrettok")]  # the file's own token, verbatim
        assert killed["called"] is False
        assert rc == 0
        assert msg == reg.DAEMON_STOPPED.format(url="http://127.0.0.1:6/")
        assert not (out_dir / daemon.SERVE_FILENAME).exists()

    def test_stop_wrong_token_403_is_reported_not_retried_nothing_removed(self, out_dir):
        """A 403 from /stop (the token did not match) is reported
        immediately -- never retried, no fallback signal attempted, and
        the serve file is left exactly as it was (this function does not
        know WHY the token mismatched, so it changes nothing on its own
        guess)."""
        _write_serve_json(out_dir, pid=55, port=6, repo="r", token="wrongtok")
        posted = []
        killed = {"called": False}

        def poster_403(port, token, timeout_s):
            posted.append((port, token))
            return 403

        rc, msg = daemon.stop(out_dir, "r", pid_checker=lambda pid: True,
                               prober=lambda p, t, fresh=False: {"repo": "r", "pid": 55},
                               poster=poster_403,
                               killer=lambda pid: killed.__setitem__("called", True),
                               clock=FakeClock())
        assert len(posted) == 1  # exactly once -- never retried
        assert killed["called"] is False  # no fallback signal on a 403
        assert rc == 1
        assert msg == reg.DAEMON_STOP_REFUSED.format(url="http://127.0.0.1:6/")
        assert (out_dir / daemon.SERVE_FILENAME).exists()  # untouched

    def test_stop_falls_back_to_a_signal_only_after_a_timed_out_close(self, out_dir):
        """The server answered the POST, but its port never closed
        within budget -- ONLY THEN is the fallback signal sent (never
        CTRL_BREAK_EVENT, which cannot reach a detached child: this
        module's own killer default is SIGTERM/TerminateProcess). The
        file is removed and DAEMON_STOP_FORCED reported, exit 0 -- forced,
        but still a completed stop. Pins the ORDER: POST happens, then
        the close-poll runs out its budget, THEN the signal -- never
        before."""
        _write_serve_json(out_dir, pid=66, port=7, repo="r", token="tok")
        order = []

        def poster(port, token, timeout_s):
            order.append("post")
            return 204

        def prober_never_closes(port, timeout_s, fresh=False):
            if "post" not in order:
                return {"repo": "r", "pid": 66}  # (unreachable in this test's flow)
            return {"repo": "r", "pid": 66}  # ALWAYS answers -- the port never closes

        def killer(pid):
            order.append("signal")
            assert order == ["post", "signal"]  # signal strictly after the POST

        class ExpiringClock:
            def __init__(self):
                self.t = 0.0

            def now(self):
                self.t += 10  # every check is already past any budget
                return self.t

            def sleep(self, s):
                pass

        rc, msg = daemon.stop(out_dir, "r", pid_checker=lambda pid: True,
                               prober=prober_never_closes, poster=poster, killer=killer,
                               clock=ExpiringClock(), wait_budget_s=1.0)
        assert order == ["post", "signal"]
        assert rc == 0
        assert msg == reg.DAEMON_STOP_FORCED
        assert not (out_dir / daemon.SERVE_FILENAME).exists()

    def test_stop_swallows_an_oserror_from_the_fallback_signal(self, out_dir):
        """'Every signal call inside try/except OSError -> never a
        traceback' -- a killer that raises OSError (e.g. the process
        vanished the instant before the signal) must not propagate out of
        stop() at all; the forced-stop outcome is still reported."""
        _write_serve_json(out_dir, pid=66, port=7, repo="r", token="tok")

        class ExpiringClock:
            def __init__(self):
                self.t = 0.0

            def now(self):
                self.t += 10
                return self.t

            def sleep(self, s):
                pass

        def killer_raises(pid):
            raise OSError("no such process")

        rc, msg = daemon.stop(out_dir, "r", pid_checker=lambda pid: True,
                               prober=lambda p, t, fresh=False: {"repo": "r", "pid": 66},
                               poster=lambda p, tok, ts: 204, killer=killer_raises,
                               clock=ExpiringClock(), wait_budget_s=1.0)
        assert rc == 0  # no traceback escaped; the outcome is still reported
        assert msg == reg.DAEMON_STOP_FORCED

    def test_stop_on_a_dead_pid_says_so_and_removes_the_file(self, out_dir):
        """E6: a dead pid -> identity fails before any POST is even
        attempted, file removed, exit 0, reg.DAEMON_NOT_RUNNING (stopping
        something already gone is not an error)."""
        _write_serve_json(out_dir, pid=999999999, port=6, repo="r")
        posted = {"called": False}

        def poster_should_not_run(port, token, timeout_s):
            posted["called"] = True

        rc, msg = daemon.stop(out_dir, "r", pid_checker=lambda pid: False,
                               poster=poster_should_not_run)
        assert posted["called"] is False
        assert rc == 0
        assert msg == reg.DAEMON_NOT_RUNNING
        assert not (out_dir / daemon.SERVE_FILENAME).exists()

    def test_stop_with_no_serve_file_at_all(self, out_dir):
        """E6: nothing was ever recorded -> exit 0, NOT_RUNNING -- never an
        error to ask to stop something that was never there."""
        rc, msg = daemon.stop(out_dir, "r")
        assert rc == 0
        assert msg == reg.DAEMON_NOT_RUNNING

    def test_stop_a_live_pid_that_names_another_repo_is_not_ours_to_kill(self, out_dir):
        """A live process the serve file points at, but whose /health
        names a DIFFERENT repo, is never posted to or signalled -- it is
        not this program's own."""
        _write_serve_json(out_dir, pid=1, port=6, repo="r")
        posted = {"called": False}

        def poster_should_not_run(port, token, timeout_s):
            posted["called"] = True

        rc, msg = daemon.stop(out_dir, "r", pid_checker=lambda pid: True,
                               prober=lambda p, t, fresh=False: {"repo": "OTHER"},
                               poster=poster_should_not_run)
        assert posted["called"] is False
        assert rc == 0
        assert msg == reg.DAEMON_NOT_RUNNING

    def test_status_reports_the_running_server_with_no_timeout(self, out_dir):
        """--status: cheap, one line. idle_minutes == 0 (the
        default) -> reg.DAEMON_STATUS, the 'no timeout' text -- never the
        idle-minutes clause for a server that has none. exit 0 (a live,
        matching server was found)."""
        _write_serve_json(out_dir, pid=1, port=5, repo="r")
        rc, msg = daemon.status(out_dir, "r", pid_checker=lambda pid: True,
                                 prober=lambda p, t, fresh=False: {"repo": "r", "pid": 1,
                                                       "last_request_age_s": 3,
                                                       "idle_minutes": 0,
                                                       "fingerprint": "abc123"})
        assert rc == 0
        # This record's fake /health carries no "engine" key (a serve
        # record from before that field existed) -- status() must still
        # print a line, falling back to
        # "an older engine" / "no fingerprint" rather than crashing on a
        # missing key.
        assert msg == reg.DAEMON_STATUS.format(pid=1, url="http://127.0.0.1:5/",
                                                fingerprint="abc123",
                                                engine="an older engine",
                                                engine_fingerprint="no fingerprint")
        assert "no timeout" in msg

    def test_status_reports_the_running_server_with_an_idle_timeout(self, out_dir):
        """--status when the server WAS started with an explicit non-zero
        --idle-minutes -> reg.DAEMON_STATUS_IDLE, carrying the age/minutes
        clause, exit 0."""
        _write_serve_json(out_dir, pid=1, port=5, repo="r")
        rc, msg = daemon.status(out_dir, "r", pid_checker=lambda pid: True,
                                 prober=lambda p, t, fresh=False: {"repo": "r", "pid": 1,
                                                       "last_request_age_s": 3,
                                                       "idle_minutes": 30,
                                                       "fingerprint": "abc123"})
        assert rc == 0
        assert msg == reg.DAEMON_STATUS_IDLE.format(pid=1, url="http://127.0.0.1:5/",
                                                      age=3, idle_minutes=30,
                                                      minute_word="minutes",
                                                      fingerprint="abc123",
                                                      engine="an older engine",
                                                      engine_fingerprint="no fingerprint")

    def test_status_reports_not_running_when_nothing_is_there(self, out_dir):
        """--status on a repo that was never mapped -> exit 1,
        DAEMON_NOT_RUNNING, never a crash on a missing serve file."""
        rc, msg = daemon.status(out_dir, "r")
        assert rc == 1
        assert msg == reg.DAEMON_NOT_RUNNING

    def test_status_on_a_dead_pid_is_not_running_and_removes_the_file(self, out_dir):
        """--status finds a record naming a dead pid -> exit 1,
        DAEMON_NOT_RUNNING, and the stale record is removed exactly as
        --stop would: a stale record is never trusted twice by any
        command."""
        _write_serve_json(out_dir, pid=999999999, port=5, repo="r")
        rc, msg = daemon.status(out_dir, "r", pid_checker=lambda pid: False)
        assert rc == 1
        assert msg == reg.DAEMON_NOT_RUNNING
        assert not (out_dir / daemon.SERVE_FILENAME).exists()

    def test_status_damaged_line_is_present_and_first(self, out_dir):
        """health["damaged"] truthy -> reg.DAEMON_DAMAGED is status()'s
        own FIRST line, the running line follows it -- exit 0 (the map
        IS running; it is simply reporting it could not build from this
        tree)."""
        _write_serve_json(out_dir, pid=1, port=5, repo="r")
        rc, msg = daemon.status(out_dir, "r", pid_checker=lambda pid: True,
                                 prober=lambda p, t, fresh=False:
                                 {"repo": "r", "pid": 1, "last_request_age_s": 1,
                                  "idle_minutes": 0, "fingerprint": "x",
                                  "damaged": "a syntax error in scan.json"})
        assert rc == 0
        lines = msg.splitlines()
        assert lines[0] == reg.DAEMON_DAMAGED.format(reason="a syntax error in scan.json")
        assert lines[1].startswith("running:")

    def test_status_own_failure_is_exit_2_never_a_traceback(self, out_dir):
        """The command's OWN failure gets its own exit code: an
        injected reader that RAISES rather than returning None/a dict --
        never something a real read_serve_file call does (it is
        fail-closed), but exactly the shape a genuinely unexpected bug
        would take -- is caught ONCE, here, and reported as
        reg.DAEMON_STATUS_FAILED, exit 2. Distinct from exit 1
        (not-running, no exception at all)."""
        def raising_reader(od):
            raise RuntimeError("disk exploded")

        rc, msg = daemon.status(out_dir, "r", reader=raising_reader)
        assert rc == 2
        assert msg == reg.DAEMON_STATUS_FAILED.format(reason="disk exploded")

    def test_status_corrupt_serve_file_stays_exit_1_not_a_failure(self, out_dir):
        """The other half of the same pin: a CORRUPT serve file never
        raises (read_serve_file is fail-closed by construction) -- it
        reads as absent, exit 1 DAEMON_NOT_RUNNING, never exit 2. A
        stale/unreadable record is not this command's own failure."""
        (out_dir / daemon.SERVE_FILENAME).write_text("not json at all", encoding="utf-8")
        rc, msg = daemon.status(out_dir, "r")
        assert rc == 1
        assert msg == reg.DAEMON_NOT_RUNNING

    def test_stop_own_failure_is_exit_2_never_a_traceback(self, out_dir):
        """The stop() twin of the same pin: an injected reader that
        raises -> (2, reg.DAEMON_STOP_FAILED), never a traceback out of
        cmd_map."""
        def raising_reader(od):
            raise RuntimeError("disk exploded again")

        rc, msg = daemon.stop(out_dir, "r", reader=raising_reader)
        assert rc == 2
        assert msg == reg.DAEMON_STOP_FAILED.format(reason="disk exploded again")

    def test_stop_a_raising_prober_is_exit_2_not_a_403_or_a_survivor(self, out_dir):
        """A prober that raises mid-flow (after identity has already
        passed, during the POST or the port-closed poll) is this
        command's own failure too, not confused with a 403 (exit 1) or a
        forced stop (exit 0) -- it never even reaches those branches."""
        _write_serve_json(out_dir, pid=1, port=5, repo="r")

        def prober_then_raises(port, timeout_s, fresh=False):
            raise RuntimeError("the socket layer broke")

        rc, msg = daemon.stop(out_dir, "r", pid_checker=lambda pid: True,
                               prober=prober_then_raises)
        assert rc == 2
        assert msg == reg.DAEMON_STOP_FAILED.format(reason="the socket layer broke")


# ===========================================================================
# The stop path's two remaining claims --
# the real fallback signal (never CTRL_BREAK) and the real POST /stop
# transport (the header name shared with serve.py, never a duplicate
# literal). Every TestE6Stop test above injects `killer=`/`poster=` fakes;
# these are the ONLY tests in this file that exercise the REAL default
# implementations those fakes stand in for.
# ===========================================================================

class TestE19RealSignalAndPost:

    def test_real_kill_sends_sigterm_never_ctrl_break(self, monkeypatch):
        """The FALLBACK stop signal is SIGTERM (-> TerminateProcess on
        Windows, no console needed at all) -- never a CTRL_BREAK_EVENT,
        which cannot reach a detached child (GenerateConsoleCtrlEvent only
        reaches a process group sharing the CALLER's own console, and a
        detached child has none). Revert _real_kill to
        signal.CTRL_BREAK_EVENT and this goes red (the recorded signal
        number changes)."""
        import signal
        calls = []
        monkeypatch.setattr(daemon.os, "kill", lambda pid, sig: calls.append((pid, sig)))
        daemon._real_kill(4242)
        assert calls == [(4242, signal.SIGTERM)]

    def test_http_post_stop_sends_post_to_slash_stop_with_the_shared_header_and_token(self):
        """_http_post_stop's injectable `opener` records exactly what
        this function built -- method POST, path /stop, and the header
        NAME read from srv.STOP_TOKEN_HEADER (never a second hardcoded
        "X-Stop-Token" literal that could drift out of step with
        serve.py's own route). Revert the header to a literal that still
        spells the same string would not catch future drift; this
        pin exists so STOP_TOKEN_HEADER is the single source of truth for
        both sides."""
        from ambit_map import serve as srv
        captured = {}

        class FakeResp:
            status = 204

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def fake_opener(req, timeout=None):
            captured["method"] = req.get_method()
            captured["url"] = req.full_url
            # Request.add_header() (what the headers= constructor kwarg
            # calls internally) stores the key as key.capitalize() -- a
            # real HTTP header name is case-INSENSITIVE on the wire (RFC
            # 7230; serve.py's own server-side `self.headers.get(...)` is
            # too, via email.message.Message), so this reads it back
            # case-insensitively rather than assuming any one spelling.
            captured["header"] = next(
                (v for k, v in req.header_items()
                 if k.lower() == srv.STOP_TOKEN_HEADER.lower()), None)
            captured["timeout"] = timeout
            return FakeResp()

        status = daemon._http_post_stop(9999, "the-token", 3.0, opener=fake_opener)
        assert status == 204
        assert captured["method"] == "POST"
        assert captured["url"] == "http://127.0.0.1:9999/stop"
        assert captured["header"] == "the-token"
        assert captured["timeout"] == 3.0

    def test_http_post_stop_returns_the_code_on_an_http_error(self):
        """A 403 (or any other) HTTPError from the real transport is
        returned as its plain status code, never raised out of this
        function."""
        from urllib.error import HTTPError

        def fake_opener(req, timeout=None):
            raise HTTPError(req.full_url, 403, "Forbidden", None, None)

        status = daemon._http_post_stop(9999, "tok", 3.0, opener=fake_opener)
        assert status == 403

    def test_http_post_stop_returns_none_on_a_transport_failure(self):
        """A connection refused / timeout / any other transport failure
        is None, never a traceback -- stop()'s own retry-vs-fallback logic
        depends on this."""
        def fake_opener(req, timeout=None):
            raise OSError("connection refused")

        status = daemon._http_post_stop(9999, "tok", 3.0, opener=fake_opener)
        assert status is None

    def test_the_status_request_reaches_the_local_server_past_a_configured_proxy(
            self, local_server_behind_a_dead_proxy):
        """probe_health asks the map's own server on 127.0.0.1 and gets its
        answer even when the environment names an HTTP proxy that nothing
        listens on: a request to this machine's own server never goes to a
        proxy. Routed through the proxy, the probe fails and returns None."""
        port = local_server_behind_a_dead_proxy
        assert daemon.probe_health(port, 5.0) == {"pid": 4242}

    def test_the_stop_request_reaches_the_local_server_past_a_configured_proxy(
            self, local_server_behind_a_dead_proxy):
        """_http_post_stop's POST /stop reaches the map's own server on
        127.0.0.1 and returns its status code even when the environment
        names an HTTP proxy that nothing listens on. Routed through the
        proxy, the request fails and returns None."""
        port = local_server_behind_a_dead_proxy
        assert daemon._http_post_stop(port, "tok", 5.0) == 204


@pytest.fixture
def local_server_behind_a_dead_proxy(monkeypatch):
    """A real HTTP server on 127.0.0.1 that answers GET with a small JSON
    body and POST with 204, while the environment names an HTTP proxy on a
    127.0.0.1 port nothing listens on. Yields the server's port and shuts
    the server down when the test ends."""
    import http.server
    import socket
    import threading
    import urllib.request

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = b'{"pid": 4242}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            self.send_response(204)
            self.end_headers()

        def log_message(self, *args):
            pass

    # a port that was free a moment ago and has no listener now
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    dead_port = probe.getsockname()[1]
    probe.close()
    for name in ("NO_PROXY", "no_proxy", "REQUEST_METHOD"):
        monkeypatch.delenv(name, raising=False)
    for name in ("HTTP_PROXY", "http_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:{0}".format(dead_port))
    # the standard library itself sees the proxy, so a request that reaches
    # the server below did so by skipping it
    assert urllib.request.getproxies().get("http") == "http://127.0.0.1:{0}".format(dead_port)

    httpd = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield httpd.server_address[1]
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(5)


# ===========================================================================
# The stop()/status() twins of the pid-mismatch case, and the tokenless
# legs through both -- every case
# TestE6Stop's own dead-pid/wrong-repo pins already cover for the OTHER
# _WHY_* reasons; these cover pid-mismatch and no-token.
# ===========================================================================

class TestE20PidMismatchAndTokenlessStopStatus:

    def test_stop_on_a_pid_mismatch_never_posts_or_kills(self, out_dir):
        """The stop() twin: a pid mismatch means this is NOT the process
        the file claims -- neither the POST nor the fallback signal may
        ever run against it. Exit 0, DAEMON_NOT_RUNNING, file removed."""
        _write_serve_json(out_dir, pid=1, port=5, repo="r")
        posted = {"called": False}
        killed = {"called": False}
        rc, msg = daemon.stop(
            out_dir, "r", pid_checker=lambda pid: True,
            prober=lambda p, t, fresh=False: {"repo": "r", "pid": 999},
            poster=lambda p, tok, ts: posted.__setitem__("called", True),
            killer=lambda pid: killed.__setitem__("called", True))
        assert posted["called"] is False
        assert killed["called"] is False
        assert rc == 0
        assert msg == reg.DAEMON_NOT_RUNNING
        assert not (out_dir / daemon.SERVE_FILENAME).exists()

    def test_status_on_a_pid_mismatch_is_not_running_and_removes_the_file(self, out_dir):
        """The status() twin: exit 1, never a crash, file removed."""
        _write_serve_json(out_dir, pid=1, port=5, repo="r")
        rc, msg = daemon.status(
            out_dir, "r", pid_checker=lambda pid: True,
            prober=lambda p, t, fresh=False: {"repo": "r", "pid": 999})
        assert rc == 1
        assert msg == reg.DAEMON_NOT_RUNNING
        assert not (out_dir / daemon.SERVE_FILENAME).exists()

    def test_stop_on_a_tokenless_record_skips_the_post_and_forces_the_stop(self, out_dir):
        """stop() on a tokenless-but-live record cannot authenticate a
        clean POST /stop, so it skips straight to the disclosed forced
        stop -- the poster must never be called, only the killer."""
        (out_dir / daemon.SERVE_FILENAME).write_text(
            json.dumps({"v": 1, "pid": 1, "port": 5, "repo": "r"}), encoding="utf-8")
        posted = {"called": False}
        killed = []

        rc, msg = daemon.stop(
            out_dir, "r", pid_checker=lambda pid: True,
            prober=lambda p, t, fresh=False: {"repo": "r", "pid": 1},
            poster=lambda p, tok, ts: posted.__setitem__("called", True),
            killer=lambda pid: killed.append(pid))
        assert posted["called"] is False
        assert killed == [1]
        assert rc == 0
        assert reg.DAEMON_UNSTOPPABLE_RECORD.format(url="http://127.0.0.1:5/") in msg
        assert reg.DAEMON_STOP_FORCED in msg
        assert not (out_dir / daemon.SERVE_FILENAME).exists()

    def test_status_on_a_tokenless_record_reports_running_plus_the_disclosure(self, out_dir):
        """status()'s tokenless twin: exit 0 (it IS running), the disclosure
        line present alongside the normal running line."""
        (out_dir / daemon.SERVE_FILENAME).write_text(
            json.dumps({"v": 1, "pid": 1, "port": 5, "repo": "r"}), encoding="utf-8")
        rc, msg = daemon.status(
            out_dir, "r", pid_checker=lambda pid: True,
            prober=lambda p, t, fresh=False: {"repo": "r", "pid": 1,
                                                "last_request_age_s": 1,
                                                "idle_minutes": 0,
                                                "fingerprint": "x"})
        assert rc == 0
        assert reg.DAEMON_UNSTOPPABLE_RECORD.format(url="http://127.0.0.1:5/") in msg
        assert "running:" in msg


# ===========================================================================
# The damaged-line disclosure on the TWO
# launch() branches TestE6Stop's status()-only pin never reached -- the
# re-attach success path and the DaemonDied re-probe path.
# ===========================================================================

class TestE23DamagedLineOnLaunch:

    def test_launch_reattach_success_prints_the_damaged_line_first(self, out_dir):
        """A re-attach that succeeds onto a server whose last scan
        failed prints reg.DAEMON_DAMAGED BEFORE reg.DAEMON_REATTACH --
        still exit 0 (the map IS running), still the real url."""
        ns = argparse.Namespace(repo="myrepo", port=0, out=None, config=None)
        rc, lines, url = daemon.launch(
            ns, out_dir, "myrepo", 60,
            reader=lambda od: {"pid": 9, "port": 4321, "repo": "myrepo", "token": "tok"},
            prober=lambda p, t, fresh=False: {"repo": "myrepo", "pid": 9,
                                               "damaged": "a syntax error in scan.json"},
            pid_checker=lambda pid: True,
            spawner=lambda argv, **kw: FakeProc())
        assert rc == 0
        assert url == "http://127.0.0.1:4321/"
        damaged_i = next(i for i, l in enumerate(lines) if l.startswith("the map is running"))
        reattach_i = next(i for i, l in enumerate(lines) if "already running at" in l)
        assert damaged_i < reattach_i

    def test_launch_daemon_died_reprobe_prints_the_damaged_line_first(self, out_dir):
        """The damaged variant: the DaemonDied re-probe finds a
        CONCURRENT launcher's server already up, and it too is damaged --
        the disclosure still prints first, exit 0, the concurrent
        server's own real url."""
        (out_dir / daemon.LOG_FILENAME).write_text("a fake death\n", encoding="utf-8")
        calls = {"n": 0}

        def reader(od):
            # call 1: reattach()'s own pre-spawn check -- nothing yet.
            # child_alive() is checked BEFORE wait_for_server's own reader
            # call and is already False, so it raises DaemonDied before
            # ever reading again -- call 2 is already_running()'s own
            # read, inside the DaemonDied handler, which is where the
            # concurrent launcher's record is found.
            calls["n"] += 1
            if calls["n"] <= 1:
                return None
            return {"pid": 9, "port": 4321, "repo": "myrepo", "token": "tok"}

        ns = argparse.Namespace(repo="myrepo", port=0, out=None, config=None)
        rc, lines, url = daemon.launch(
            ns, out_dir, "myrepo", 60,
            reader=reader,
            prober=lambda p, t, fresh=False: {"repo": "myrepo", "pid": 9,
                                               "damaged": "a syntax error"},
            pid_checker=lambda pid: True,
            spawner=lambda argv, **kw: FakeProc(), clock=FakeClock(),
            platform="win32", sys_executable="py", child_alive=lambda: False)
        assert rc == 0
        assert url == "http://127.0.0.1:4321/"
        damaged_i = next(i for i, l in enumerate(lines) if l.startswith("the map is running"))
        reattach_i = next(i for i, l in enumerate(lines) if "already running at" in l)
        assert damaged_i < reattach_i


# ===========================================================================
# E7 -- THE SEAM: both parsers accept the daemon flags; a Namespace without
# them still works (getattr defaults). Fails as an AttributeError.
# ===========================================================================

class TestE7TheSeam:

    def test_ambit_map_parser_carries_the_four_new_flags(self):
        """E7: ambit_map/cli.py's own parser -- defaults off/0, and every
        flag actually parses. --port ALSO defaults to None ('not
        given' -- never fights an already-running map for 8787; the
        fallback lives in the child's serve())."""
        parser = mapcli.build_parser()
        args = parser.parse_args(["some/repo"])
        assert args.port is None
        assert args.stop is False
        assert args.status is False
        assert args.foreground is False
        # A map left running is a map that stops itself, so the flag's
        # default is the product's own span rather than never. An open page
        # says it is being read, so the span measures nobody there.
        assert args.idle_minutes == daemon.PRODUCT_IDLE_MINUTES > 0

        args2 = parser.parse_args(["some/repo", "--port", "9000", "--stop", "--status",
                                    "--foreground", "--idle-minutes", "5"])
        assert args2.port == 9000
        assert args2.stop is True
        assert args2.status is True
        assert args2.foreground is True
        assert args2.idle_minutes == 5

    def test_ambitgraph_parser_carries_the_same_four_flags(self):
        """The engine's own parser mirrors the map package's flags in shape
        and defaults, copied by value because it is built before that
        package may be imported.

        The span before an unwatched map ends is compared against the map
        package's own number rather than against a literal repeated here.
        A repeated literal lets each side pin its own copy and neither pin
        that they AGREE -- so when one moves, this stays green and the two
        front doors quietly wait different spans. A default of
        zero on this side is worse than a mismatch: the flag then always
        carries a value, the fallback in the map's own command never fires,
        and a map started by the command a person types never ends itself
        while the terminal says it will.

        Both subcommands carry the flag, so both are checked."""
        import ambitgraph.cli as enginecli
        from ambit_map import daemon as dmn
        parser = enginecli.build_parser()
        args = parser.parse_args(["map", "some/repo"])
        assert args.port is None
        assert args.stop is False
        assert args.status is False
        assert args.foreground is False
        assert args.idle_minutes == dmn.PRODUCT_IDLE_MINUTES
        assert parser.parse_args(["mapllm", "some/repo"]).idle_minutes == \
            dmn.PRODUCT_IDLE_MINUTES
        assert dmn.PRODUCT_IDLE_MINUTES > 0, (
            "the span is never, so no map started either way ends itself")

        args2 = parser.parse_args(["map", "some/repo", "--port", "9000", "--stop",
                                    "--status", "--foreground", "--idle-minutes", "5"])
        assert args2.port == 9000
        assert args2.stop and args2.status and args2.foreground
        assert args2.idle_minutes == 5

    def test_cmd_map_never_raises_on_a_bare_namespace_missing_every_new_attr(
            self, tmp_path, monkeypatch):
        """E7: the ORIGINAL six-attribute Namespace (repo/port/out/config/
        no_open/once), carrying NONE of --stop/--status/--foreground/
        --idle-minutes/--patience, still works verbatim through cmd_map's
        getattr defaults. Fails as an AttributeError traceback on every
        `python -m ambitgraph map ...` built by an engine parser that
        predates these flags -- the exact regression this seam exists to
        prevent. daemon.launch is monkeypatched so this never attempts a
        real spawn; the point of THIS test is the attribute reads, not
        the launch mechanism (covered by TestE2/TestE1)."""
        calls = {}

        def fake_launch(args, out_dir, repo, idle_minutes, **kw):
            calls["idle_minutes"] = idle_minutes
            return 0, ["fake"], None

        monkeypatch.setattr(daemon, "launch", fake_launch)

        repo = tmp_path / "repo"
        repo.mkdir()
        bare_ns = argparse.Namespace(repo=str(repo), port=0, out=str(tmp_path / "out"),
                                      config=None, no_open=True, once=False)
        rc = mapcli.cmd_map(bare_ns)
        assert rc == 0
        assert calls["idle_minutes"] == daemon.PRODUCT_IDLE_MINUTES

    def test_cmd_map_stop_never_raises_on_a_bare_namespace(self, tmp_path):
        """E7: the same bare Namespace, but with .stop=True added by hand
        -- .status/.foreground/.idle_minutes/.patience are STILL absent,
        and this must not raise either. Nothing was ever running, so this
        never spawns or signals anything real."""
        repo = tmp_path / "repo"
        repo.mkdir()
        ns = argparse.Namespace(repo=str(repo), port=0, out=str(tmp_path / "out"),
                                 config=None, no_open=True, once=False, stop=True)
        rc = mapcli.cmd_map(ns)
        assert rc == 0

    def test_no_daemon_string_leaks_an_absolute_path(self):
        """E7: a printed DAEMON_* line carries an absolute filesystem path
        of THIS machine only through what fills one of its placeholders,
        never through a template's own text. {repo} and {out} in
        DAEMON_OPEN, DAEMON_OPEN_NEVER and DAEMON_ALREADY_RUNNING hold what
        the caller typed for the repository and for --out, as
        daemon.typed_word writes it for this machine's shell; {cmd} in the
        same three is daemon.invocation_form() plus the subcommand word
        (" map" or " mapllm"), and its "-m ambitgraph" form names the full
        interpreter path when the bare interpreter word does not reach the
        same file here. So the samples below fill {repo} with a relative
        argument, {out} with none and {cmd} with a command typed by name,
        and a sample line holding an absolute path means a template spliced
        in a path of its own."""
        samples = [
            reg.DAEMON_OPEN.format(url="http://127.0.0.1:8787/", repo="myrepo",
                                    cmd="ambit map",
                                    minutes=daemon.PRODUCT_IDLE_MINUTES,
                                    minute_word="minutes", out=""),
            reg.DAEMON_REATTACH.format(url="http://127.0.0.1:8787/"),
            reg.DAEMON_DIED.format(code=1),
            reg.DAEMON_STOPPED.format(url="http://127.0.0.1:8787/"),
            reg.DAEMON_NOT_RUNNING,
            reg.DAEMON_PORT_TAKEN.format(port=8787, bound=54321),
            reg.DAEMON_STATUS.format(pid=123, url="http://127.0.0.1:8787/",
                                      fingerprint="a1b2c3d4", engine="ambitgraph 0.9.0",
                                      engine_fingerprint="e1e2e3e4e5e6"),
            reg.DAEMON_STATUS_IDLE.format(pid=123, url="http://127.0.0.1:8787/", age=5,
                                           idle_minutes=30, minute_word="minutes",
                                           fingerprint="a1b2c3d4",
                                           engine="ambitgraph 0.9.0",
                                           engine_fingerprint="e1e2e3e4e5e6"),
            reg.DAEMON_ENGINE_CHANGED.format(old="ambitgraph 0.8.0", new="ambitgraph 0.9.0"),
            reg.DAEMON_ENGINE_UNREADABLE,
            reg.DAEMON_RESCANNING,
            reg.DAEMON_UNCONFIRMED.format(url="http://127.0.0.1:8787/"),
            reg.DAEMON_ALREADY_RUNNING.format(url="http://127.0.0.1:8787/", repo="myrepo",
                                               cmd="ambit map", out=""),
            reg.DAEMON_NO_START,
            reg.DAEMON_UNSTOPPABLE_RECORD.format(url="http://127.0.0.1:8787/"),
            reg.DAEMON_DAMAGED.format(reason="a syntax error in scan.json"),
            reg.DAEMON_STOP_FORCED,
            reg.DAEMON_STOP_REFUSED.format(url="http://127.0.0.1:8787/"),
        ]
        for line in samples:
            assert "C:" not in line, line
            assert "/home/" not in line, line

    def test_no_daemon_template_at_all_leaks_an_absolute_path(self):
        """The same guarantee as the sweep above, over a population the
        REGISTRY names rather than one written out here.

        The list above is a hand list, so it covers only what was added to
        it by hand -- a template such as DAEMON_OPEN_NEVER, added to the
        registry alone, never reaches it. This asks `vars(reg)` for every
        DAEMON_ string instead, so a template added later is covered by
        existing rather than by being remembered.

        Both sweeps are kept and they do different jobs: the hand list
        fills its own samples with realistic values and pins those, while this
        one fills ANY placeholder generically and pins the population. A
        template can only escape both by not being a DAEMON_ string at all.
        """
        class _AnyPlaceholder(dict):
            """Every placeholder a template asks for, rendered as its own
            name -- so a template this sweep has never seen still
            formats, whatever fields it happens to carry."""

            def __missing__(self, key):
                return "<" + key + ">"

        names = sorted(name for name, value in vars(reg).items()
                       if name.startswith("DAEMON_") and isinstance(value, str))
        # a sweep over an empty population passes while proving nothing
        assert len(names) >= 17, (
            "expected the registry to carry at least the 17 DAEMON_ templates "
            "known when this was written, found %d: %s" % (len(names), names))
        assert "DAEMON_OPEN_NEVER" in names, (
            "the template whose absence from the hand list prompted this sweep "
            "is itself missing from the derived population")
        for name in names:
            line = getattr(reg, name).format_map(_AnyPlaceholder())
            assert "C:" not in line, (name, line)
            assert "/home/" not in line, (name, line)

    def test_launch_prints_no_absolute_path_with_a_tmp_path_repo(self, out_dir):
        """The same guarantee, exercised through daemon.launch() itself
        with a REAL tmp_path out_dir (an absolute path on this machine)
        and args.repo given as a short, non-absolute string -- every
        TEMPLATE line launch() prints must stay free of this machine's
        absolute paths; only the raw log tail (the dead child's own real
        output, not a template) is exempt."""
        ns = argparse.Namespace(repo="myrepo", port=0, out=None, config=None)
        (out_dir / daemon.LOG_FILENAME).write_text("a fake death for a fake child\n",
                                                     encoding="utf-8")
        rc, lines, url = daemon.launch(
            ns, out_dir, "myrepo", 60,
            reader=lambda od: None, prober=lambda p, t, fresh=False: None,
            spawner=lambda argv, **kw: FakeProc(), clock=FakeClock(),
            platform="win32", sys_executable="py", child_alive=lambda: False)
        assert rc == 2
        template_lines = [l for l in lines if "a fake death" not in l]
        for line in template_lines:
            assert "C:" not in line, line
            assert "/home/" not in line, line


# ===========================================================================
# THE GATE: pins matching an acceptance script exactly. That script runs
# `python -m ambitgraph map <repo>` itself with stdout=PIPE, stderr=STDOUT;
# polls /library until 200; 3s later
# asserts the PARENT (this launcher) has exited (proc.poll() is not None);
# parses reg.DAEMON_OPEN's own url out of stdout; and in its `finally` calls
# `python -m ambitgraph map <repo> --stop` from a SEPARATE process. Three
# mechanical requirements fall out of that, each pinned below:
#   (a) the detached grandchild must never inherit the LAUNCHER's own
#       stdout/stderr (which, from the acceptance script's side, is a pipe)
#       -- a pipe with a second live writer never reaches EOF for a reader
#       even after the launcher itself has exited;
#   (b) DAEMON_OPEN goes to STDOUT (never stderr), flushed immediately, not
#       gated behind whatever open_browser's own call takes;
#   (c) --stop works from a FRESH process/Namespace carrying only the repo
#       path -- the out dir is re-derived, never remembered from launch.
# ===========================================================================

class TestAcceptanceScriptGate:

    def test_spawn_detached_never_hands_the_grandchild_the_launchers_own_pipe(
            self, tmp_path):
        """(a) A fake stand-in for "the launcher's own stdout, when the
        launcher itself was started with stdout=PIPE" (exactly
        the acceptance script's own Popen call) -- spawn_detached must
        NEVER pass this object, and must never pass None (which means
        "inherit the parent's own handle" to subprocess.Popen), as the
        grandchild's stdout/stderr. Fails as a detached server that keeps
        the acceptance script's pipe open after the launcher process
        itself has already exited -- a reader blocked on that pipe would
        hang forever waiting for an EOF that a second, still-live writer
        (the grandchild) never produces."""
        class FakeLauncherOwnPipeHandle:
            """Stands in for sys.stdout when IT is a pipe -- nothing in
            spawn_detached may ever reference this object or hand it to
            the grandchild."""

        launchers_own_stdout = FakeLauncherOwnPipeHandle()
        calls = {}

        def fake_popen(argv, **kwargs):
            calls["kwargs"] = kwargs
            return FakeProc()

        log_path = tmp_path / "log.txt"
        daemon.spawn_detached(["py"], log_path, platform="win32", popen=fake_popen)

        stdout_kw = calls["kwargs"]["stdout"]
        stderr_kw = calls["kwargs"]["stderr"]
        assert stdout_kw is not launchers_own_stdout
        assert stderr_kw is not launchers_own_stdout
        assert stdout_kw is not None, "None inherits the CALLING process's own stdout"
        assert stderr_kw is not None, "None inherits the CALLING process's own stderr"
        assert stdout_kw != subprocess.PIPE
        assert stderr_kw != subprocess.PIPE
        # it IS the log file -- an open, writable handle to log_path, not
        # some other stream the parent happened to be holding.
        assert stdout_kw is stderr_kw
        assert getattr(stdout_kw, "name", None) == str(log_path)

    def test_spawn_detached_stdin_is_devnull_never_inherited_either(self, tmp_path):
        """(a), the stdin half: DEVNULL, never None -- a grandchild that
        inherited the launcher's own stdin (itself possibly a pipe or a
        console handle the launcher does not own past its own exit) is
        exactly the same class of leak as the stdout/stderr case."""
        calls = {}

        def fake_popen(argv, **kwargs):
            calls["kwargs"] = kwargs
            return FakeProc()

        daemon.spawn_detached(["py"], tmp_path / "log.txt", platform="win32",
                               popen=fake_popen)
        assert calls["kwargs"]["stdin"] == subprocess.DEVNULL

    def test_cmd_map_default_path_prints_daemon_open_to_stdout_flushed(
            self, tmp_path, monkeypatch, capsys):
        """(b) reg.DAEMON_OPEN's line reaches STDOUT (capsys.readouterr()
        .out, never .err), and is printed with flush=True -- pinned by
        spying on the module-global `print` name cmd_map's own frame
        resolves to (monkeypatching a name into ambit_map.cli's module
        namespace shadows the builtin for code in that module, the same
        technique this file already uses for real fixtures elsewhere).
        Fails as a url sitting in Python's block-buffered stdout, unread
        by a caller that piped it (the acceptance script's own
        Popen(..., stdout=PIPE)) until random buffering happens to flush,
        or as the url on stderr instead."""
        calls = []
        real_print = print

        def spy_print(*args, **kwargs):
            calls.append((args, kwargs))
            real_print(*args, **kwargs)

        monkeypatch.setattr(mapcli, "print", spy_print, raising=False)

        def fake_launch(args, out_dir, repo, idle_minutes, **kw):
            return 0, [reg.DAEMON_OPEN.format(url="http://127.0.0.1:4321/", repo="myrepo",
                                               cmd="ambit map",
                                               minutes=idle_minutes,
                                               minute_word=reg.count_word(
                                                   idle_minutes, "minute", "minutes"),
                                               out="")], \
                   "http://127.0.0.1:4321/"

        monkeypatch.setattr(daemon, "launch", fake_launch)
        monkeypatch.setattr(orch, "open_browser", lambda url, enabled: None)

        repo = tmp_path / "repo"
        repo.mkdir()
        ns = argparse.Namespace(repo=str(repo), port=0, out=str(tmp_path / "out"),
                                 config=None, no_open=True, once=False)
        rc = mapcli.cmd_map(ns)
        assert rc == 0

        out = capsys.readouterr()
        assert "map open at" in out.out
        assert "map open at" not in out.err

        daemon_open_calls = [c for c in calls if c[0] and "map open at" in str(c[0][0])]
        assert len(daemon_open_calls) == 1
        _args, kwargs = daemon_open_calls[0]
        assert kwargs.get("flush") is True

    def test_stop_via_cmd_map_from_a_freshly_parsed_namespace_with_only_repo(
            self, tmp_path, monkeypatch):
        """(c) The acceptance script's `finally` step: a BRAND NEW process
        parses `["<repo>", "--stop"]` through the REAL parser (never
        touching whatever in-memory state the original launch had -- there
        is none to touch; this is the whole point) and calls cmd_map. Pins
        that the out dir --stop resolves is EXACTLY orch.default_out_dir
        (repo) -- the SAME default a plain launch (no --out) would have
        used -- so --stop finds the real serve file with nothing but the
        repo path, exactly as the gate script calls it."""
        repo = tmp_path / "repo"
        repo.mkdir()

        parser = mapcli.build_parser()
        args = parser.parse_args([str(repo), "--stop"])
        assert args.out is None  # only the repo path was given, as the gate does

        seen = {}

        def fake_stop(out_dir, repo_arg, **kw):
            seen["out_dir"] = out_dir
            seen["repo"] = repo_arg
            return 0, reg.DAEMON_STOPPED.format(url="http://127.0.0.1:4321/")

        monkeypatch.setattr(daemon, "stop", fake_stop)
        rc = mapcli.cmd_map(args)

        assert rc == 0
        expected_out_dir = orch.default_out_dir(Path(repo).resolve())
        assert Path(seen["out_dir"]) == expected_out_dir
        assert seen["repo"] == str(Path(repo).resolve())

    def test_stop_via_cmd_map_on_a_repo_with_no_serve_file_is_not_an_error(
            self, tmp_path):
        """(c) again, end to end with the REAL daemon.stop (no mock): a
        repo that was never mapped at all -- `--stop` on it is
        reg.DAEMON_NOT_RUNNING, exit 0. A stop of nothing is not an error
        for a script -- the gate's `finally` must never itself fail the
        run just because there was nothing left to stop."""
        repo = tmp_path / "repo"
        repo.mkdir()
        parser = mapcli.build_parser()
        args = parser.parse_args([str(repo), "--stop"])
        rc = mapcli.cmd_map(args)
        assert rc == 0

    def test_stop_finds_the_same_out_dir_a_plain_launch_would_have_used(
            self, tmp_path, monkeypatch):
        """(c), the cross-process property made explicit: write a
        serve.json BY HAND (with its own token) into exactly the
        directory a plain `ambit map <repo>` (no --out) would compute --
        simulating "some earlier, now-unrelated process launched this" --
        then --stop it from a FRESH Namespace that never saw that launch.
        No shared state anywhere in this module makes this work: only the
        filesystem does. `daemon._http_post_stop` (the real POST
        implementation) and `daemon.probe_health` (the real GET) are both
        monkeypatched at the MODULE level -- exactly how `cmd_map`'s own
        bare `daemon.stop(out_p, str(repo_p))` call resolves them (no
        `poster=`/`prober=` kwarg reaches it from cli.py) -- so this test
        proves the DEFAULT wiring, not an injected stand-in.

        THE OUT DIR IS PINNED UNDER tmp_path. `default_out_dir` answers a
        MACHINE-GLOBAL location -- %LOCALAPPDATA%\\AmbitGraph\\<slug> -- keyed by
        a hash of the repo's absolute path, and it is that location the test
        must reach for its own claim to mean anything. Left unpinned the test
        creates a directory outside tmp_path that nothing ever removes, so the
        `mkdir` below (exist_ok is False, deliberately: the test owns this
        directory or its premise is gone) raises FileExistsError the moment any
        temporary path recurs. Such directories accumulate across runs of this
        suite, and two runs under one --basetemp reproduce
        the failure exactly. Pinning the environment is what `default_out_dir`
        documents its `env` parameter for; it keeps the real location untouched
        and makes the run repeatable rather than dependent on what earlier runs
        happened to leave."""
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
        repo = tmp_path / "repo"
        repo.mkdir()
        out_dir = orch.default_out_dir(repo.resolve())
        out_dir.mkdir(parents=True)
        (out_dir / daemon.SERVE_FILENAME).write_text(
            json.dumps({"v": 1, "pid": 1, "port": 5, "repo": str(repo.resolve()),
                        "token": "the-real-token"}),
            encoding="utf-8")

        posted = {}

        def fake_post_stop(port, token, timeout_s):
            posted["port"] = port
            posted["token"] = token
            return 204

        probe_n = {"n": 0}

        def fake_probe_health(port, timeout_s, http_get=None, fresh=False):
            probe_n["n"] += 1
            if probe_n["n"] == 1:
                return {"repo": str(repo.resolve()), "pid": 1}  # the identity check
            return None  # the port-closed poll -- closed on the very next check

        monkeypatch.setattr(daemon, "_http_post_stop", fake_post_stop)
        monkeypatch.setattr(daemon, "probe_health", fake_probe_health)
        monkeypatch.setattr(daemon, "pid_alive", lambda pid, platform=None: True)

        parser = mapcli.build_parser()
        args = parser.parse_args([str(repo), "--stop"])
        rc = mapcli.cmd_map(args)
        assert rc == 0
        assert posted == {"port": 5, "token": "the-real-token"}
        assert not (out_dir / daemon.SERVE_FILENAME).exists()


# ===========================================================================
# THE ACCEPTANCE SENTENCES: the two claims the launcher's whole
# mechanism is built to satisfy, as top-level, sentence-named tests.
# Package-level wheel-install acceptance tests exist under
# these SAME two English sentences elsewhere (one mechanism, two facts: an
# installed wheel behaves this way, AND the source that builds it does);
# these two carry the SOURCE-level names so the two never collide.
# ===========================================================================


def test_map_daemon_returns_the_prompt_and_keeps_serving(out_dir):
    """THE ACCEPTANCE SENTENCE: 'the command returns the terminal and the
    map stays served.' daemon.launch() -- the exact mechanism cmd_map's
    default (non---foreground) branch calls unchanged -- with a fake
    spawner/prober returns 0 with a URL while the fake child is still
    'serving': the parent returned; nothing here ever joined or waited on
    the child (spawn_detached hands back a bare pid, never a handle
    anything blocks on). Pins TWO things at once: the spawner was called
    with THIS platform's own detached creation flags (spawn_detached's
    real kwarg-building logic runs; only the final subprocess.Popen call
    is faked), and launch() returned successfully while the fake child's
    own FakeProc.poll() is still None (alive) -- child_alive() was
    consulted and answered True throughout, never False before the URL
    was already decided. Revert launch() to block on the child (e.g. call
    proc.wait()) and this goes red (poll() would show it dead, or the
    test itself would hang)."""
    calls = {"n": 0}
    spawn_seen = {}

    def reader(od):
        calls["n"] += 1
        if calls["n"] == 1:
            return None  # reattach()'s own pre-spawn check: nothing yet
        return {"repo": "myrepo", "port": 4321}

    def spawner(argv, **kwargs):
        # This IS spawn_detached's own `popen=` seam -- everything ABOVE
        # this call (the creationflags/stdio kwargs it builds) is real;
        # only the actual subprocess.Popen invocation is faked.
        spawn_seen["kwargs"] = kwargs
        proc = FakeProc(pid=777)
        spawn_seen["proc"] = proc
        return proc

    ns = argparse.Namespace(repo="myrepo", port=0, out=None, config=None)
    rc, lines, url = daemon.launch(
        ns, out_dir, "myrepo", 60,
        reader=reader,
        prober=lambda p, t, fresh=False: {"repo": "myrepo", "port": 4321, "pid": 777},
        spawner=spawner, clock=FakeClock(),
        platform="win32", sys_executable="py")

    assert rc == 0
    assert url == "http://127.0.0.1:4321/"

    flags = spawn_seen["kwargs"]["creationflags"]
    detached = getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
    new_group = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
    assert flags & detached
    assert flags & new_group

    # nothing joined or waited on the child: the fake process was never
    # told to "die" and launch() still returned -- the only way that
    # happens is child_alive() being consulted and answering True, never
    # observed False before the URL was already known.
    assert spawn_seen["proc"].poll() is None  # still "alive" -- still serving


def test_map_daemon_survives_a_busy_port(out_dir):
    """THE ACCEPTANCE SENTENCE: 'a busy port does not kill the command.'
    The launcher with port NOT GIVEN (None) and a prober answering on a
    port other than orch.DEFAULT_PORT (the child's own bind-failure
    fallback fired) -> exit 0, the REAL bound url printed,
    reg.DAEMON_PORT_TAKEN present -- never reg.DAEMON_DIED and never
    reg.BIND_REFUSED's own opening words anywhere in the printed lines. A
    thin wrapper over the SAME fakes
    TestE18PortFallback.test_launch_with_port_none_and_a_different_bound_port_prints_port_taken
    already exercises -- the NAME is the point (the
    acceptance sentence IS the test name). Revert the port-fallback
    rule (e.g. make ANY busy port fatal) and this goes red."""
    calls = {"n": 0}

    def reader(od):
        calls["n"] += 1
        if calls["n"] == 1:
            return None
        return {"repo": "myrepo", "port": 9999}

    ns = argparse.Namespace(repo="myrepo", port=None, out=None, config=None)
    rc, lines, url = daemon.launch(
        ns, out_dir, "myrepo", 60,
        reader=reader,
        prober=lambda p, t, fresh=False: {"repo": "myrepo", "port": 9999, "pid": 1},
        spawner=lambda argv, **kw: FakeProc(), clock=FakeClock(),
        platform="win32", sys_executable="py")

    assert rc == 0
    assert url == "http://127.0.0.1:9999/"
    assert reg.DAEMON_PORT_TAKEN.format(port=orch.DEFAULT_PORT, bound=9999) in lines
    joined = "\n".join(lines)
    assert "could not start" not in joined  # never DAEMON_DIED's own text
    assert "could not bind" not in joined   # never BIND_REFUSED's own text


# ===========================================================================
# AMBIT_NO_BROWSER: no unattended runner (an acceptance script, CI) may pop
# a browser window on the operator's desktop. orch.open_browser is the ONE
# seam every browser-opening path in ambit_map goes through -- this checks
# the environment there, once, rather than threading a new flag through
# every caller.
# ===========================================================================

class TestAmbitNoBrowserEnv:

    def test_env_set_suppresses_the_open_even_when_enabled_is_true(self, monkeypatch):
        """AMBIT_NO_BROWSER=1 wins over enabled=True: webbrowser.open is
        never called. Revert the `and os.environ.get(...) != "1"` clause
        back to a bare `if enabled:` and this goes red (the recorder would
        see a call)."""
        calls = []
        monkeypatch.setattr(orch.webbrowser, "open", lambda url: calls.append(url))
        monkeypatch.setenv("AMBIT_NO_BROWSER", "1")
        orch.open_browser("http://127.0.0.1:8787/", True)
        assert calls == []

    def test_env_unset_still_opens_when_enabled_is_true(self, monkeypatch):
        """The other half of the same pin: with the variable absent,
        enabled=True still calls webbrowser.open as it would with no check --
        proves the variable check is additive, never a silent no-op regression
        on the ordinary path. Revert open_browser to never open at all and
        this goes red (calls would stay empty)."""
        calls = []
        monkeypatch.setattr(orch.webbrowser, "open", lambda url: calls.append(url))
        monkeypatch.delenv("AMBIT_NO_BROWSER", raising=False)
        orch.open_browser("http://127.0.0.1:8787/", True)
        assert calls == ["http://127.0.0.1:8787/"]

    def test_env_set_but_enabled_false_still_never_opens(self, monkeypatch):
        """The pre-existing gate (enabled=False, e.g. --no-open) still
        works with the env var set too -- two independent gates, either
        one suffices to suppress."""
        calls = []
        monkeypatch.setattr(orch.webbrowser, "open", lambda url: calls.append(url))
        monkeypatch.setenv("AMBIT_NO_BROWSER", "1")
        orch.open_browser("http://127.0.0.1:8787/", False)
        assert calls == []

    def test_cmd_map_default_path_opens_nothing_when_ambit_no_browser_is_set(
            self, tmp_path, monkeypatch):
        """THE CHOKEPOINT, confirmed at the cmd_map level rather than
        orch.open_browser in isolation: --no-open is UNSET (args.no_open
        is False, so cmd_map computes `enabled=True`) and AMBIT_NO_BROWSER
        =1 is set in the environment -- cmd_map's DEFAULT path (never
        --foreground) still calls orch.open_browser(url, True) exactly as
        it always does (the flag path is untouched), but the recorder
        standing in for webbrowser.open is never reached: `--no-open` and
        AMBIT_NO_BROWSER=1 reach the SAME one seam --
        orch.open_browser(url, enabled) with `enabled = not args.no_open`,
        and the environment check lives inside open_browser itself -- so
        there is exactly one mechanism, never two that could drift apart.
        daemon.launch is faked here (this test is not about the launcher
        mechanism, already covered elsewhere) purely so cmd_map reaches
        its own `orch.open_browser(url, not args.no_open)` call for real."""
        calls = []
        monkeypatch.setattr(orch.webbrowser, "open", lambda url: calls.append(url))
        monkeypatch.setenv("AMBIT_NO_BROWSER", "1")

        def fake_launch(args, out_dir, repo, idle_minutes, **kw):
            return 0, ["fake"], "http://127.0.0.1:4321/"

        monkeypatch.setattr(daemon, "launch", fake_launch)

        repo = tmp_path / "repo"
        repo.mkdir()
        ns = argparse.Namespace(repo=str(repo), port=0, out=str(tmp_path / "out"),
                                 config=None, no_open=False, once=False)
        rc = mapcli.cmd_map(ns)
        assert rc == 0
        assert calls == []

    def test_no_other_webbrowser_call_site_exists_in_ambit_map_or_ambitgraph(self):
        """A grep made mechanical: a
        REAL CALL to webbrowser.open( -- not a comment/docstring mention
        of it -- exists exactly ONCE anywhere under ambit_map/ or
        ambitgraph/, inside orch.open_browser itself. If a second caller
        opened webbrowser directly, AMBIT_NO_BROWSER would never reach
        it -- exactly the gap this pin exists to catch. A crude '#'-
        prefix check is enough here: this repo's own convention keeps
        prose out of statement position, and orch.open_browser's own
        source (read directly below) proves the ONE real call site by
        construction, so this test needs only confirm nothing else near
        it calls webbrowser.open with the parens (a docstring mention
        never has an open paren right after the dot-open)."""
        import ambit_map
        import ambitgraph
        pattern = "webbrowser.open("
        call_sites = []
        for root in (Path(ambit_map.__file__).parent, Path(ambitgraph.__file__).parent):
            for py_file in root.rglob("*.py"):
                text = py_file.read_text(encoding="utf-8", errors="replace")
                for i, line in enumerate(text.splitlines(), start=1):
                    stripped = line.strip()
                    if pattern in line and not stripped.startswith(("#", '"', "'")):
                        call_sites.append("{0}:{1}: {2}".format(py_file.name, i, stripped))
        assert call_sites == ["orchestrate.py:{0}: webbrowser.open(url)".format(
            next(i for i, l in enumerate(
                Path(orch.__file__).read_text(encoding="utf-8").splitlines(), start=1)
                if l.strip() == "webbrowser.open(url)"))]

    def test_no_open_help_text_documents_the_env_var_in_both_parsers(self):
        """The one-line documentation -- both
        parsers' --no-open flag names the environment variable, so a
        reader of --help finds it without reading source."""
        p1 = mapcli.build_parser()
        help1 = p1._option_string_actions["--no-open"].help
        assert "AMBIT_NO_BROWSER" in help1

        import ambitgraph.cli as enginecli
        p2 = enginecli.build_parser()
        subparsers_action = next(a for a in p2._actions
                                  if isinstance(a, argparse._SubParsersAction))
        map_sub = subparsers_action.choices["map"]
        help2 = map_sub._option_string_actions["--no-open"].help
        assert "AMBIT_NO_BROWSER" in help2


# ===========================================================================
# THE REAL HOME IS OUT OF REACH: default_out_dir answers a machine-wide
# folder (%LOCALAPPDATA%\AmbitGraph\<slug> on Windows,
# ~/.local/share/ambitgraph/<slug> elsewhere), so a test that lets it
# answer the real one writes into the person's own folders and leaves the
# entry behind. Every home and application-data folder a test or its child
# can resolve must therefore sit below the session's temp folder.
# ===========================================================================

#: the environment variables the product, Path.home() and the platforms'
#: own conventions read for the home and application-data folders
HOME_VARIABLES = ("HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA",
                  "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME")


def _below(path, base):
    """Whether path lies at or below base, both resolved."""
    path, base = Path(path).resolve(), Path(base).resolve()
    return path == base or base in path.parents


def test_no_test_can_reach_the_real_home_or_application_data_folders(tmp_path, tmp_path_factory):
    """Each home variable is set and names a folder below the session's
    temp folder; Path.home() and default_out_dir resolve there too, in
    this process and in a child it starts. Fails as any variable unset or
    naming a folder outside the temp folder -- the state in which a call
    such as default_out_dir(repo) with no env writes into the real home."""
    import os
    import sys

    session = tmp_path_factory.getbasetemp()
    outside = {name: os.environ.get(name) for name in HOME_VARIABLES
               if not os.environ.get(name) or not _below(os.environ[name], session)}
    assert not outside, f"home variables outside {session}: {outside}"
    assert _below(Path.home(), session), Path.home()
    assert _below(orch.default_out_dir(tmp_path / "repo"), session)

    # a child the test starts inherits the same folders
    probe = tmp_path / "probe.py"
    probe.write_text(
        "import json, os, sys\n"
        "from pathlib import Path\n"
        "print(json.dumps({'home': str(Path.home()),"
        " 'vars': {n: os.environ.get(n) for n in sys.argv[1:]}}))\n",
        encoding="utf-8")
    seen = json.loads(subprocess.run(
        [sys.executable, str(probe), *HOME_VARIABLES], capture_output=True,
        text=True, check=True, timeout=60).stdout)
    assert _below(seen["home"], session), seen
    assert all(value and _below(value, session) for value in seen["vars"].values()), seen
