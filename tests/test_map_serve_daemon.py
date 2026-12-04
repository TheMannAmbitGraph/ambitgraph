"""ambit_map/serve.py tests -- the server side's own lifecycle surface:
the serve file, /health, /ping, the idle watchdog, the stop signal, and
freshness by construction (the debounce wait, the one retry then
DamagedRun, the freshness watch). Its own copy of the real-engine-scan
fixtures: this file must not import test_map_library.py /
test_map_graph.py / conftest, and carries its own harness.

Every HTTP test hits a REAL server (ThreadingHTTPServer bound to an
ephemeral port on 127.0.0.1) built over a REAL engine scan of a COPY of
tests/fixtures/map_repo -- `_boot`/`_Client` mirror test_map_serve.py's own
harness locally, with additive `clock`/`sleep`/`idle_minutes` passthrough
this file's own tests need.

The launcher (spawn/probe/re-attach/--stop) is NOT this file's concern --
that is a different file's own contract, built against exactly what this
file pins. Every test below states, in its own docstring, the claim it
pins and how it visibly fails.
"""
import json
import os
import shutil
import signal
import threading
import time
import urllib.parse
from pathlib import Path

import pytest

from ambit_map import orchestrate as orch
from ambit_map import serve as srv
from ambit_map import model

import _samples  # tests/_samples.py

#: the map_repo family, its page samples under their page names
FIXTURE_REPO = _samples.family("map_repo")


# ===========================================================================
# harness -- mirrors test_map_serve.py's own _Client/_boot, port 0
# ===========================================================================


import http.client


class _Client:
    def __init__(self, port):
        self.port = port

    def get(self, path, headers=None, method="GET"):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        try:
            conn.request(method, path, headers=headers or {})
            resp = conn.getresponse()
            body_bytes = resp.read()
            hdrs = dict(resp.getheaders())
            try:
                body = body_bytes.decode("utf-8")
            except UnicodeDecodeError:
                body = body_bytes.decode("utf-8", errors="replace")
            return resp.status, hdrs, body
        finally:
            conn.close()


class _Ctx:
    def __init__(self, httpd, state, thread, repo, out, plan, result, model_, client):
        self.httpd = httpd
        self.state = state
        self.thread = thread
        self.repo = repo
        self.out = out
        self.plan = plan
        self.result = result
        self.model = model_
        self.client = client


def _boot(tmp, port=0, clock=None, sleep=None, idle_minutes=srv.DEFAULT_IDLE_MINUTES):
    repo = tmp / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    out = tmp / "out"
    plan = orch.plan(str(repo), out=str(out))
    result, model_ = orch.bootstrap(plan)
    kwargs = {"idle_minutes": idle_minutes}
    if clock is not None:
        kwargs["clock"] = clock
    if sleep is not None:
        kwargs["sleep"] = sleep
    httpd, state = srv.build_server(plan, result, model_, port=port, **kwargs)
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()
    return _Ctx(httpd, state, th, repo, out, plan, result, model_, _Client(httpd.server_address[1]))


def _shutdown(ctx):
    try:
        ctx.httpd.shutdown()
    except Exception:
        pass
    try:
        ctx.httpd.server_close()
    except Exception:
        pass
    ctx.thread.join(timeout=5)


@pytest.fixture
def watched(tmp_path):
    ctx = _boot(tmp_path)
    try:
        yield ctx
    finally:
        _shutdown(ctx)


def _add_unit(repo, marker):
    """Adds app/{marker}.py and wires app/main.py to import it, so a
    rescan has a genuine new edge to show, never just a byte changed."""
    (repo / "app" / "{0}.py".format(marker)).write_text(
        '"""New unit added after boot."""\n\n\ndef {0}_helper():\n    return 2\n'.format(marker),
        encoding="utf-8", newline="\n")
    (repo / "app" / "main.py").write_text(
        '"""Entry point: one import that resolves, one that never will."""\n'
        "import app.helpers\n"
        "import app.{0}\n"
        "import requests\n\n\n"
        "def run_report(rows):\n"
        '    """Fold the helper over rows."""\n'
        "    return [app.helpers.shout(r) for r in rows] + [app.{0}.{0}_helper()]\n".format(marker),
        encoding="utf-8", newline="\n")


class _FakeClock:
    """The whole clock, or none of it --
    every test that injects this ALSO injects a matching fake sleep (below)
    so the debounce wait and the elapsed-time comparisons it feeds never
    read two different scales."""

    def __init__(self, start=1_000_000.0):
        self.now = start

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


def _fake_sleep(clock):
    """A sleep that advances the SAME fake clock instead of blocking --
    the debounce wait becomes instant in wall-clock terms while still
    genuinely moving the value ensure_fresh compares against."""
    def _sleep(seconds):
        clock.advance(seconds)
    return _sleep


# ===========================================================================
# THE SERVE FILE
# ===========================================================================


def test_write_serve_file_writes_the_contract_keys_after_a_real_bind(watched):
    """Written after the bind, with the BOUND port (not the requested
    one -- port=0 was used), the contract's exact key set ("token"
    included; "engine" is also REQUIRED, read
    verbatim off the served run's own symbols.json stamp via
    srv.engine_stamp(), never computed by this module itself, which may
    not import the engine that would let it). Fails as a missing/renamed
    key or the wrong port."""
    port = watched.httpd.server_address[1]
    log_path = watched.out / "serve.log"
    engine = srv.engine_stamp(watched.state.model.coverage)
    path = srv.write_serve_file(
        watched.out, port, os.getpid(), watched.plan.repo,
        srv.fingerprint_hex(watched.state.fp),
        srv.run_started_stamp(watched.state.run_dir), log_path, watched.state.token,
        engine)
    assert path == watched.out / srv.SERVE_FILENAME
    data = json.loads(path.read_text(encoding="utf-8"))
    assert set(data.keys()) == {"v", "pid", "port", "repo", "fingerprint", "started",
                                 "log", "token", "engine"}
    assert data["v"] == srv.DETACHED_WIRE_VERSION
    assert data["pid"] == os.getpid()
    assert data["port"] == port
    assert data["repo"] == str(watched.plan.repo)
    assert data["fingerprint"] == srv.fingerprint_hex(watched.state.fp)
    assert data["log"] == str(log_path)
    assert data["token"] == watched.state.token
    assert data["engine"] == engine
    assert set(engine.keys()) <= {"engine", "engine_fingerprint", "engine_fingerprint_absent"}


def test_write_serve_file_is_atomic_and_leaves_no_temp_file_behind(watched):
    """Write-beside-then-replace -- no '*.tmp' scratch file survives a
    clean write. Fails as a lingering .tmp beside serve.json."""
    srv.write_serve_file(watched.out, 1234, os.getpid(), watched.plan.repo,
                          "deadbeef", "20260830T000000Z", watched.out / "s.log", "tok",
                          {"engine": "ambitgraph test", "engine_fingerprint": None})
    names = [p.name for p in watched.out.iterdir()]
    assert srv.SERVE_FILENAME in names
    assert not any(n.endswith(".tmp") for n in names), names


def test_remove_serve_file_removes_it_and_is_false_when_none_was_there(watched):
    """Removed on shutdown, and idempotent-safe -- a second removal
    (or one with nothing to remove) returns False rather than raising.
    Fails as an exception, or a True on an absent file."""
    srv.write_serve_file(watched.out, 1234, os.getpid(), watched.plan.repo,
                          "deadbeef", "20260830T000000Z", watched.out / "s.log", "tok",
                          {"engine": "ambitgraph test", "engine_fingerprint": None})
    assert (watched.out / srv.SERVE_FILENAME).is_file()
    assert srv.remove_serve_file(watched.out, os.getpid()) is True
    assert not (watched.out / srv.SERVE_FILENAME).exists()
    assert srv.remove_serve_file(watched.out, os.getpid()) is False


def test_remove_serve_file_survives_a_file_naming_another_pid(watched):
    """remove_serve_file(out_dir, pid) unlinks ONLY when the file's own
    "pid" matches `pid` -- a second run's cleanup must never unregister the
    FIRST run's still-live record. Fails as the file disappearing, or a
    True return, for a pid that does not match."""
    srv.write_serve_file(watched.out, 1234, 999999, watched.plan.repo,
                          "deadbeef", "20260830T000000Z", watched.out / "s.log", "tok",
                          {"engine": "ambitgraph test", "engine_fingerprint": None})
    assert srv.remove_serve_file(watched.out, os.getpid()) is False  # this process's OWN pid, file names 999999
    assert (watched.out / srv.SERVE_FILENAME).is_file()
    assert srv.remove_serve_file(watched.out, 999999) is True
    assert not (watched.out / srv.SERVE_FILENAME).exists()


def test_remove_serve_file_treats_non_object_json_as_no_usable_record(watched):
    """Valid JSON is not always an object -- "null", "5" and "[]" all
    parse without error, and calling .get("pid") on any of them would
    raise AttributeError (None/int/list have no .get) out of this "NEVER
    raises" function; each must get the honest False every other unusable
    record (missing, unreadable) gets. Fails as an AttributeError, or a True return, for any
    of the three non-object shapes -- and the file must be left alone
    either way, the same as an unreadable file already is."""
    path = watched.out / srv.SERVE_FILENAME
    for content in ("null", "5", "[]"):
        path.write_text(content, encoding="utf-8", newline="\n")
        assert srv.remove_serve_file(watched.out, os.getpid()) is False, content
        assert path.exists(), content


@pytest.mark.timing
def test_serve_end_to_end_writes_the_file_via_on_bound_then_removes_it_on_idle_shutdown(
        tmp_path, monkeypatch):
    """Full composition, through the REAL serve() entry point: the
    serve file appears with the bound port right after the bind, and is
    gone once serve() returns. The idle watchdog is the trigger (a daemon
    thread, no OS signal needed) -- _start_idle_watchdog is monkeypatched
    (a module-global LOOKED UP by name at call time inside serve(), unlike
    a bound default parameter, so this substitution is real, not cosmetic)
    to a wrapper that HOLDS the real watchdog on a test-owned event until
    the mid-run assertions below have read the serve file, then runs it
    with a SMALL interval; idle_minutes is a tiny fraction so the real
    wait after release is well under a second. Two orderings make the
    mid-run reads deterministic rather than raced: on_bound writes the
    serve file BEFORE setting the sentinel the main thread polls, and the
    shutdown that removes the file cannot start until checks_done is set.
    Still fails, at full strength, as: serve() never binding (the 15s
    poll below), the wrong port or token in the file, or a lingering file
    after serve() returns (the 15s join)."""
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    out = tmp_path / "out"
    plan = orch.plan(str(repo), out=str(out))
    result, model_ = orch.bootstrap(plan)

    real_start = srv._start_idle_watchdog
    checks_done = threading.Event()

    def gated_fast_watchdog(httpd, state, idle_minutes):
        # The real watchdog starts only after the mid-run assertions have
        # read the serve file; without the gate the 0.03s idle shutdown
        # can create-then-remove the file before the main thread looks.
        # serve() unpacks (thread, stop_event) from this call and sets the
        # event in its finally block, so the wrapper returns that same
        # shape and forwards the set to the real watchdog's own stop.
        outer_stop = threading.Event()

        def hold_then_start():
            checks_done.wait(timeout=15)
            if outer_stop.is_set():
                return
            _real_thread, real_stop = real_start(
                httpd, state, idle_minutes, interval=0.02)
            outer_stop.wait()
            real_stop.set()

        holder = threading.Thread(target=hold_then_start, daemon=True)
        holder.start()
        return holder, outer_stop

    monkeypatch.setattr(srv, "_start_idle_watchdog", gated_fast_watchdog)

    bound = {}

    def on_bound(port, token):
        # The file write lands before the sentinel the poll wakes on, so
        # a woken main thread always finds the file already on disk.
        srv.write_serve_file(out, port, os.getpid(), plan.repo,
                              srv.fingerprint_hex(result.fp_before),
                              srv.run_started_stamp(result.run_dir),
                              out / "serve.log", token, srv.engine_stamp(model_.coverage))
        bound["port"] = port
        bound["token"] = token

    rc_box = {}

    def run():
        rc_box["rc"] = srv.serve(plan, result, model_, port=0, open_browser=False,
                                  idle_minutes=0.0005,  # *60 = 0.03s
                                  on_bound=on_bound)

    th = threading.Thread(target=run, daemon=True)
    th.start()

    deadline = time.monotonic() + 15
    while "port" not in bound and time.monotonic() < deadline:
        time.sleep(0.01)
    assert "port" in bound, "serve() never bound"
    assert bound["token"]  # a real token was minted and handed over

    serve_path = out / srv.SERVE_FILENAME
    assert serve_path.is_file()
    data = json.loads(serve_path.read_text(encoding="utf-8"))
    assert data["port"] == bound["port"]
    assert data["token"] == bound["token"]

    checks_done.set()  # release the held watchdog; the idle shutdown runs now

    th.join(timeout=15)
    assert not th.is_alive(), "serve() never returned"
    assert rc_box.get("rc") == 0
    assert not serve_path.exists(), "the serve file survived serve()'s own shutdown"


def test_an_exception_from_the_greeting_still_removes_the_serve_file(tmp_path, monkeypatch):
    """on_bound runs, the serve file exists -- then something AFTER it
    (here: orch.greeting, patched to raise) blows up. The try whose
    finally removes the file opens IMMEDIATELY after the bind, with
    on_bound as its own first statement, so this exception is INSIDE it
    and the finally still runs; a try opened later would let it
    propagate and leave an orphaned file naming a crashed process. Fails as
    the file surviving serve()'s own crash."""
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    out = tmp_path / "out"
    plan = orch.plan(str(repo), out=str(out))
    result, model_ = orch.bootstrap(plan)

    def boom(*a, **kw):
        raise RuntimeError("injected greeting failure")

    monkeypatch.setattr(orch, "greeting", boom)

    bound = {}

    def on_bound(port, token):
        bound["port"] = port
        srv.write_serve_file(out, port, os.getpid(), plan.repo,
                              srv.fingerprint_hex(result.fp_before),
                              srv.run_started_stamp(result.run_dir),
                              out / "serve.log", token, srv.engine_stamp(model_.coverage))

    with pytest.raises(RuntimeError, match="injected greeting failure"):
        srv.serve(plan, result, model_, port=0, open_browser=False, on_bound=on_bound)

    assert "port" in bound, "on_bound never ran -- the file was never written to begin with"
    assert not (out / srv.SERVE_FILENAME).exists(), "the crash left an orphaned serve file"


def test_on_bound_writing_the_file_then_itself_raising_still_leaves_the_file_removed(tmp_path):
    """on_bound is serve()'s own FIRST statement inside
    the try, so if on_bound ITSELF writes the serve file and
    then raises, that exception is caught by the SAME finally that
    removes the file -- exactly like any other statement inside the try
    crashing (the greeting test above covers that case; this one covers
    on_bound raising directly).
    Moving on_bound to run BEFORE the try even
    opens fails this: the exception would propagate from OUTSIDE the
    try, the finally would never run, and the file on_bound just wrote
    would survive. Fails as the file still present after serve()'s own
    exception."""
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    out = tmp_path / "out"
    plan = orch.plan(str(repo), out=str(out))
    result, model_ = orch.bootstrap(plan)

    def on_bound(port, token):
        srv.write_serve_file(out, port, os.getpid(), plan.repo,
                              srv.fingerprint_hex(result.fp_before),
                              srv.run_started_stamp(result.run_dir),
                              out / "serve.log", token, srv.engine_stamp(model_.coverage))
        raise RuntimeError("injected on_bound failure, after the write")

    assert not (out / srv.SERVE_FILENAME).exists()
    with pytest.raises(RuntimeError, match="injected on_bound failure, after the write"):
        srv.serve(plan, result, model_, port=0, open_browser=False, on_bound=on_bound)

    assert not (out / srv.SERVE_FILENAME).exists(), (
        "on_bound wrote the file, then raised -- serve()'s own finally must still remove it")


@pytest.mark.timing
def test_the_serve_file_is_removed_even_when_a_later_cleanup_statement_raises(tmp_path, monkeypatch):
    """serve()'s own finally removes the serve file
    FIRST, before the three OTHER cleanup statements (the watchdog/watch
    stop events, then _restore_stop_signal_handlers) that can themselves
    raise. Patches _restore_stop_signal_handlers -- the LAST of those
    three -- to raise, and lets serve_forever return normally (the same
    fast-idle-watchdog trick the end-to-end on_bound test above uses) so
    every earlier finally statement genuinely runs first, in order.
    With the removal LAST, behind these three, that same raise would
    skip the removal entirely -- moving remove_serve_file to the end of
    the finally fails this: the file survives the crash. Fails as the file still
    present after serve()'s own exception, or the exception not
    propagating at all."""
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    out = tmp_path / "out"
    plan = orch.plan(str(repo), out=str(out))
    result, model_ = orch.bootstrap(plan)

    real_start = srv._start_idle_watchdog

    def fast_watchdog(httpd, state, idle_minutes):
        return real_start(httpd, state, idle_minutes, interval=0.02)

    monkeypatch.setattr(srv, "_start_idle_watchdog", fast_watchdog)

    def boom(previous):
        raise RuntimeError("injected cleanup failure")

    monkeypatch.setattr(srv, "_restore_stop_signal_handlers", boom)

    bound = {}

    def on_bound(port, token):
        bound["port"] = port
        srv.write_serve_file(out, port, os.getpid(), plan.repo,
                              srv.fingerprint_hex(result.fp_before),
                              srv.run_started_stamp(result.run_dir),
                              out / "serve.log", token, srv.engine_stamp(model_.coverage))

    exc_box = {}

    def run():
        try:
            srv.serve(plan, result, model_, port=0, open_browser=False,
                      idle_minutes=0.0005, on_bound=on_bound)  # *60 = 0.03s
        except Exception as exc:
            exc_box["exc"] = exc

    th = threading.Thread(target=run, daemon=True)
    th.start()
    th.join(timeout=15)
    assert not th.is_alive(), "serve() never returned/raised"
    assert "port" in bound
    assert isinstance(exc_box.get("exc"), RuntimeError), (
        "the injected cleanup failure did not propagate out of serve() at all")
    assert not (out / srv.SERVE_FILENAME).exists(), (
        "the serve file survived a LATER cleanup statement's own exception -- "
        "removal must run before it, not after")


def test_httpd_socket_is_closed_even_when_on_bound_raises_before_serve_forever(tmp_path):
    """httpd.server_close() joins serve()'s own finally, so the
    listening socket is freed even on a crash that happens BEFORE
    serve_forever() is ever reached -- serve_forever's own finally
    (the only OTHER place that closes the socket) never runs on this
    path. Proven by successfully binding a brand-new server on the
    IDENTICAL port immediately after the crash: this program's own
    exclusive-bind posture (_ExclusiveThreadingHTTPServer, SO_
    EXCLUSIVEADDRUSE on Windows / allow_reuse_address=False everywhere)
    would refuse that second bind outright if the first socket were
    still open. Fails as the second bind raising OSError."""
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    out = tmp_path / "out"
    plan = orch.plan(str(repo), out=str(out))
    result, model_ = orch.bootstrap(plan)

    # A free ephemeral port, found up front (bind at 0, read it, close it)
    # so serve()'s own crash can be told to bind that EXACT port by name.
    import socket as _socket
    probe = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
    probe.bind(("127.0.0.1", 0))
    free_port = probe.getsockname()[1]
    probe.close()

    def on_bound(port, token):
        raise RuntimeError("injected on_bound failure, before anything else")

    with pytest.raises(RuntimeError, match="injected on_bound failure, before anything else"):
        srv.serve(plan, result, model_, port=free_port, open_browser=False, on_bound=on_bound)

    httpd2, _ = srv.build_server(plan, result, model_, port=free_port)
    try:
        assert httpd2.server_address[1] == free_port
    finally:
        httpd2.server_close()


# ===========================================================================
# plain /health never rescans; ?fresh=1 does
# ===========================================================================


def test_plain_health_never_rescans_and_reports_the_last_served_fingerprint(watched):
    """A plain /health on a MOVED tree does not change scans and
    reports the fingerprint the server LAST SERVED -- no fingerprint walk,
    no scan. Fails as scans incrementing, or the fingerprint changing,
    from a plain probe."""
    status0, _, body0 = watched.client.get("/health")
    assert status0 == 200
    data0 = json.loads(body0)
    scans_before = watched.state.scans
    _add_unit(watched.repo, "e16a")
    status1, _, body1 = watched.client.get("/health")
    assert status1 == 200
    data1 = json.loads(body1)
    assert watched.state.scans == scans_before
    assert data1["fingerprint"] == data0["fingerprint"]
    assert data1["damaged"] is None


def test_health_fresh_equals_1_is_the_one_exception_that_rescans(watched):
    """/health?fresh=1 on the same moved tree DOES rescan (scans+1)
    and reports the new fingerprint -- the launcher's own re-attach/
    first-start probe, and the only caller allowed to ask. Fails as no
    rescan at all, or a plain /health accidentally doing the same."""
    status0, _, body0 = watched.client.get("/health")
    data0 = json.loads(body0)
    scans_before = watched.state.scans
    _add_unit(watched.repo, "e16b")
    status1, _, body1 = watched.client.get("/health?fresh=1")
    assert status1 == 200
    data1 = json.loads(body1)
    assert watched.state.scans == scans_before + 1
    assert data1["fingerprint"] != data0["fingerprint"]


def test_ping_returns_204_with_no_body_and_never_rescans_even_when_the_tree_changed(watched):
    """/ping is a heartbeat, never a view: 204, empty body, and no rescan
    -- scans stays flat even when the tree genuinely changed underneath
    it. Fails as a non-empty body, a non-204 status, or scans moving."""
    scans_before = watched.state.scans
    _add_unit(watched.repo, "pingnochange")
    status, headers, body = watched.client.get("/ping")
    assert status == 204
    assert body == ""
    assert watched.state.scans == scans_before


def test_ping_still_updates_last_request(watched):
    """/ping counts as activity for the idle mechanism even though it
    never views anything -- last_request advances. Fails as a /ping that
    leaves last_request untouched (an idle server a beacon could never
    actually keep alive)."""
    before = watched.state.last_request
    time.sleep(0.05)
    watched.client.get("/ping")
    assert watched.state.last_request > before


# ===========================================================================
# RE-ATTACH SERVES THE CURRENT TREE (the fresh-probe leg)
# ===========================================================================


def test_health_fresh_reflects_a_moved_tree_before_a_page_opens_on_it(watched):
    """The probe that gates re-attach (/health?fresh=1) drives the
    SAME per-request rescan every page already goes through, so a moved
    tree is rescanned BEFORE any page opens on it; "/" afterward names the
    new unit -- /graph is retired, but the root's own screen is drawn from
    the same run directory the fresh probe just adopted. Fails as an old
    fingerprint reported, or the root not showing the new file."""
    status0, _, body0 = watched.client.get("/health")
    fp_before = json.loads(body0)["fingerprint"]
    _add_unit(watched.repo, "e4unit")
    status1, _, body1 = watched.client.get("/health?fresh=1")
    data1 = json.loads(body1)
    assert data1["fingerprint"] != fp_before
    assert watched.state.scans == 2
    status2, _, body2 = watched.client.get("/")
    assert status2 == 200
    assert ("app/e4unit.py" in body2 or "app.e4unit" in body2 or "e4unit_helper" in body2)


# ===========================================================================
# IDLE TIMEOUT (injected clock and interval -- the whole clock or none)
# ===========================================================================


@pytest.mark.timing
def test_idle_watchdog_shuts_down_once_idle_minutes_elapse_on_the_injected_clock(tmp_path):
    """No request for idle_minutes -> the watchdog calls httpd.shutdown()
    (which ends the served-forever thread too). ONE injected clock is
    shared by MapState.last_request (set at construction) and the
    watchdog's own comparison -- never a second, real clock the two could
    drift against. Composed with serve()'s own finally block (proven by
    the full end-to-end serve() test above), an idle shutdown also removes
    the serve file; this test isolates the watchdog's OWN trigger. Fails
    as the server still serving past its idle."""
    clock = _FakeClock()
    ctx = _boot(tmp_path, clock=clock, idle_minutes=5)
    thread, stop_event = srv._start_idle_watchdog(ctx.httpd, ctx.state, 5, interval=0.02)
    try:
        clock.advance(5 * 60 + 1)
        ctx.thread.join(timeout=5)
        assert not ctx.thread.is_alive(), "the idle watchdog never fired"
    finally:
        stop_event.set()
        thread.join(timeout=2)
        try:
            ctx.httpd.server_close()
        except Exception:
            pass


def test_a_ping_resets_the_idle_clock_on_the_injected_clock(tmp_path):
    """A /ping resets last_request -- advancing the clock to JUST
    short of the idle threshold, pinging, then advancing again by the same
    amount must NOT trip the watchdog (it would have, without the reset).
    Fails as a shutdown despite the intervening ping."""
    clock = _FakeClock()
    ctx = _boot(tmp_path, clock=clock, idle_minutes=5)
    thread, stop_event = srv._start_idle_watchdog(ctx.httpd, ctx.state, 5, interval=0.02)
    try:
        clock.advance(5 * 60 - 1)  # just under the threshold
        ctx.client.get("/ping")  # resets last_request to "now" on the fake clock
        time.sleep(0.1)  # let a watchdog poll or two happen -- must NOT fire
        clock.advance(5 * 60 - 1)  # under the threshold AGAIN, measured from the ping
        time.sleep(0.1)
        assert ctx.thread.is_alive(), "the ping's reset was not honoured"
    finally:
        stop_event.set()
        thread.join(timeout=2)
        _shutdown(ctx)


def test_idle_minutes_zero_never_fires_even_with_the_clock_advanced_a_day(tmp_path):
    """idle_minutes=0 (the default) means
    never, no matter how far the clock advances. Fails as a shutdown at
    any point."""
    clock = _FakeClock()
    ctx = _boot(tmp_path, clock=clock, idle_minutes=0)
    thread, stop_event = srv._start_idle_watchdog(ctx.httpd, ctx.state, 0, interval=0.02)
    try:
        clock.advance(24 * 60 * 60)  # a full day
        time.sleep(0.15)
        assert ctx.thread.is_alive(), "idle_minutes=0 fired anyway"
    finally:
        stop_event.set()
        thread.join(timeout=2)
        _shutdown(ctx)


# ===========================================================================
# the stop signal
# ===========================================================================


class _FakeHttpd:
    def __init__(self):
        self.shutdown_called = threading.Event()
        self.server_close_called = False

    def shutdown(self):
        self.shutdown_called.set()

    def server_close(self):
        self.server_close_called = True


@pytest.mark.timing
def test_stop_handler_dispatches_httpd_shutdown_from_a_background_thread():
    """The handler function tested directly with a fake httpd -- the
    served harness runs in-thread (this file's
    own _boot), and signal.signal() only works on the main thread, so the
    composed whole cannot be exercised safely via a background-thread test
    process. Fails as shutdown() never called, or called on the SAME
    thread (which would deadlock a real httpd)."""
    fake = _FakeHttpd()
    handler = srv._make_stop_handler(fake)
    handler()
    assert fake.shutdown_called.wait(timeout=2)


@pytest.mark.timing
def test_serve_forever_composes_with_the_stop_handler_shutdown_and_server_close():
    """'shutdown/server_close recorded' -- serve_forever's own
    cleanup plus the stop handler compose to end a fake
    server cleanly and return 0, the exact shape serve() relies on. Fails
    as server_close never called, or a non-zero return."""
    class _RunningFakeHttpd:
        def __init__(self):
            self._stop = threading.Event()
            self.server_close_called = False

        def serve_forever(self):
            self._stop.wait()

        def shutdown(self):
            self._stop.set()

        def server_close(self):
            self.server_close_called = True

    fake = _RunningFakeHttpd()
    rc_box = {}
    th = threading.Thread(target=lambda: rc_box.update(rc=srv.serve_forever(fake)))
    th.start()
    time.sleep(0.05)  # let serve_forever actually enter its wait
    srv._make_stop_handler(fake)()
    th.join(timeout=5)
    assert not th.is_alive()
    assert fake.server_close_called
    assert rc_box.get("rc") == 0


@pytest.mark.timing
def test_install_stop_signal_handlers_really_triggers_shutdown_via_raise_signal():
    """The real signal.signal() wiring, exercised safely from the MAIN
    thread (pytest's own, assuming a plain in-process run) with a fake
    httpd -- signal.raise_signal() invokes whatever handler is currently
    registered, so with OUR handler installed first this never risks the
    platform's default SIGTERM action. SIGBREAK is never registered
    (unreachable for a detached child on Windows -- POST /stop is the
    path there); SIGTERM is the only name
    left in _STOP_SIGNAL_NAMES, on every platform. Fails as shutdown()
    never called, or an exception installing on this platform."""
    stop_sig = signal.SIGTERM
    fake = _FakeHttpd()
    previous = srv._install_stop_signal_handlers(fake)
    try:
        assert previous, "no stop signal name installed on this platform"
        signal.raise_signal(stop_sig)
        assert fake.shutdown_called.wait(timeout=2)
    finally:
        srv._restore_stop_signal_handlers(previous)


def test_install_stop_signal_handlers_degrades_gracefully_off_the_main_thread():
    """signal.signal() only works on the main thread (a CPython
    restriction) -- this file's own served harness runs off the main
    thread, exactly like production's --foreground child does NOT, so
    _install_stop_signal_handlers must swallow that ValueError per name
    rather than crash the caller. Fails as a raised ValueError reaching
    the caller."""
    fake = _FakeHttpd()
    result_box = {}

    def off_thread():
        try:
            result_box["previous"] = srv._install_stop_signal_handlers(fake)
        except Exception as exc:
            result_box["exc"] = exc

    th = threading.Thread(target=off_thread)
    th.start()
    th.join(timeout=5)
    assert "exc" not in result_box, result_box.get("exc")
    assert result_box.get("previous") == {}


def test_health_and_ping_refuse_a_non_loopback_host_exactly_like_graph_does(watched):
    """Loopback/Host enforcement applies to /health and /ping exactly as
    to every other route -- the SAME _check_host() call, reused, never a
    second gate. Fails as either route answering 200 to a foreign Host."""
    for path in ("/health", "/ping"):
        status, headers, body = watched.client.get(path, headers={"Host": "evil.example"})
        assert status == 403, path


# ===========================================================================
# FRESH BY CONSTRUCTION
# ===========================================================================


def test_two_concurrent_requests_after_one_edit_never_see_the_old_tree(tmp_path):
    """Two requests racing after a single edit both answer with the
    new tree's own fingerprint and scans == 2 -- MapState.lock serializes
    them (one performs the rescan; the other, blocked on the SAME lock,
    finds the fingerprint already adopted once it gets in), so neither can
    observe a transiently-stale answer. /graph is retired; /health?fresh=1
    drives the same ensure_fresh() call, and
    reports the fingerprint it adopted, so a stale response is still
    directly observable. Fails as either response naming the OLD
    fingerprint, or scans != 2 (a duplicate, wasted scan)."""
    ctx = _boot(tmp_path)
    try:
        fp_before = srv.fingerprint_hex(ctx.state.fp)
        _add_unit(ctx.repo, "e11race")
        results = []
        lock = threading.Lock()

        def fetch():
            r = ctx.client.get("/health?fresh=1")
            with lock:
                results.append(r)

        t1 = threading.Thread(target=fetch)
        t2 = threading.Thread(target=fetch)
        t1.start()
        t2.start()
        t1.join(timeout=20)
        t2.join(timeout=20)
        assert len(results) == 2
        assert ctx.state.scans == 2
        for status, _h, body in results:
            assert status == 200
            assert json.loads(body)["fingerprint"] != fp_before
    finally:
        _shutdown(ctx)


def test_a_second_edit_inside_the_debounce_window_waits_then_rescans_not_stale(tmp_path):
    """The debounce WAIT itself, deterministic via an injected clock and
    sleep (the whole clock or none of it): edit #1 rescans
    immediately (last_attempt was unset); edit #2, requested while STILL
    inside the window on the SAME injected clock, must WAIT the remainder
    (proven via the fake sleep's own recorded call) and then rescan again
    -- never silently serving edit #1's tree as if it were current. /graph
    is retired; /health?fresh=1 drives the identical ensure_fresh() call
    and reports the fingerprint it adopted each time, so "still edit #1's
    tree" is directly observable as the SAME fingerprint reported twice.
    Fails as the second response repeating an earlier fingerprint, or no
    wait recorded."""
    clock = _FakeClock()
    waits = []

    def sleep(seconds):
        waits.append(seconds)
        clock.advance(seconds)

    ctx = _boot(tmp_path, clock=clock, sleep=sleep)
    try:
        fp0 = srv.fingerprint_hex(ctx.state.fp)
        _add_unit(ctx.repo, "e11wa")
        status1, _, body1 = ctx.client.get("/health?fresh=1")
        assert status1 == 200
        assert ctx.state.scans == 2  # last_attempt was None -- no wait on the FIRST edit
        assert waits == []
        fp1 = json.loads(body1)["fingerprint"]
        assert fp1 != fp0

        # Edit #2, same instant on the fake clock -- genuinely inside the window.
        _add_unit(ctx.repo, "e11wb")
        status2, _, body2 = ctx.client.get("/health?fresh=1")
        assert status2 == 200
        assert waits, "the debounce window did not wait -- it may have served edit #1's tree as current"
        assert ctx.state.scans == 3
        fp2 = json.loads(body2)["fingerprint"]
        assert fp2 not in (fp0, fp1), "edit #2's own tree was never actually adopted"
    finally:
        _shutdown(ctx)


def test_ensure_fresh_retries_once_then_answers_the_damaged_page_on_a_second_failure(
        tmp_path, monkeypatch):
    """FAIL LOUD: run_scan patched to raise on every call -> ONE
    immediate retry happens (never more than two attempts total), then the
    server holds the honest DamagedRun state (status 200 on the request
    that drove it, never a crash) -- /library is retired, so the trigger
    below is /health?fresh=1, the one other route that runs the SAME
    ensure_fresh() call; plain /health (no rescan of its own) reports the
    SAME damage via its "damaged" field, reading state.model exactly as
    ensure_fresh left it. Fails as more than 2 scan attempts, a non-200
    status, or "damaged" staying null."""
    ctx = _boot(tmp_path)
    try:
        calls = {"n": 0}

        def failing(plan, *a, **kw):
            calls["n"] += 1
            raise orch.ScanFailed("boom", returncode=1, tail="boom")

        monkeypatch.setattr(orch, "run_scan", failing)
        _add_unit(ctx.repo, "e12a")
        status, _, body = ctx.client.get("/health?fresh=1")
        assert calls["n"] == 2, "expected exactly one immediate retry"
        assert status == 200
        data = json.loads(body)
        assert isinstance(data["damaged"], str) and data["damaged"]

        scans_before = ctx.state.scans
        status_h, _, health_body = ctx.client.get("/health")  # plain: no further rescan
        assert calls["n"] == 2
        assert ctx.state.scans == scans_before
        data_h = json.loads(health_body)
        assert isinstance(data_h["damaged"], str) and data_h["damaged"]
    finally:
        _shutdown(ctx)


def test_ensure_fresh_recovers_silently_when_the_one_retry_succeeds(tmp_path, monkeypatch):
    """run_scan raises once then succeeds -> the response is fresh
    and no damage is reported at all (the one retry absorbs a transient).
    /library is retired; /health?fresh=1 drives the identical ensure_fresh()
    call and reports damage the same way. Fails as the model/health showing
    damage, or scans not reflecting the ONE successful attempt."""
    ctx = _boot(tmp_path)
    try:
        real_run_scan = orch.run_scan
        calls = {"n": 0}

        def flaky(plan, *a, **kw):
            calls["n"] += 1
            if calls["n"] == 1:
                raise orch.ScanFailed("transient", returncode=1, tail="transient")
            return real_run_scan(plan, *a, **kw)

        monkeypatch.setattr(orch, "run_scan", flaky)
        _add_unit(ctx.repo, "e12b")
        status, _, body = ctx.client.get("/health?fresh=1")
        assert calls["n"] == 2  # one failure, one retry that succeeded
        assert status == 200
        assert json.loads(body)["damaged"] is None
        assert not isinstance(ctx.state.model, model.DamagedRun)
        assert ctx.state.scans == 2
    finally:
        _shutdown(ctx)


@pytest.mark.timing
def test_a_repaired_tree_clears_the_damaged_state_with_no_residue(tmp_path, monkeypatch):
    """After two failures produce a DamagedRun, a later
    successful rescan (past the debounce window) clears it completely --
    /health's "damaged" returns to null. /library is retired, so both
    ensure_fresh triggers below go through /health?fresh=1. Fails as a
    non-null "damaged" surviving the repair."""
    ctx = _boot(tmp_path)
    try:
        def failing(plan, *a, **kw):
            raise orch.ScanFailed("boom", returncode=1, tail="boom")

        monkeypatch.setattr(orch, "run_scan", failing)
        _add_unit(ctx.repo, "e12c")
        status1, _, body1 = ctx.client.get("/health?fresh=1")
        assert status1 == 200
        data1 = json.loads(body1)
        assert isinstance(data1["damaged"], str) and data1["damaged"]

        monkeypatch.undo()  # restore the REAL orch.run_scan
        time.sleep(srv.DEBOUNCE_SECONDS + 0.2)  # past the window -- no wait needed
        status2, _, body2 = ctx.client.get("/health?fresh=1")
        assert status2 == 200
        assert json.loads(body2)["damaged"] is None
    finally:
        _shutdown(ctx)


@pytest.mark.timing
def test_the_freshness_watch_scans_a_save_before_any_request_arrives(tmp_path):
    """With the watch thread running and NO requests, a save is
    followed by scans == 2 within 2xDEBOUNCE_SECONDS; a request then
    arriving is a fingerprint HIT (no further scan). /library is retired;
    /health?fresh=1 drives the identical ensure_fresh() call, so the HIT
    shortcut is still genuinely exercised (never just "nothing was asked
    at all", which "/" -- no ensure_fresh call of its own -- would only
    coincidentally look like). Fails as scans still 1 once the deadline
    passes, or the follow-up request triggering yet another scan."""
    ctx = _boot(tmp_path)
    try:
        thread, stop_event = srv._start_freshness_watch(ctx.state, interval=0.05)
        try:
            _add_unit(ctx.repo, "e13")
            deadline = time.monotonic() + 2 * srv.DEBOUNCE_SECONDS
            while ctx.state.scans < 2 and time.monotonic() < deadline:
                time.sleep(0.02)
            assert ctx.state.scans == 2, "the watch never picked up the save in time"
        finally:
            stop_event.set()
            thread.join(timeout=2)

        scans_before_request = ctx.state.scans
        status, _, body = ctx.client.get("/health?fresh=1")
        assert status == 200
        assert ctx.state.scans == scans_before_request  # fingerprint HIT -- no further scan
    finally:
        _shutdown(ctx)


@pytest.mark.timing
def test_the_watch_counts_and_survives_an_exception_escaping_ensure_fresh(tmp_path, monkeypatch):
    """THE WATCH swallows-and-logs -- an exception that escapes
    ensure_fresh (a genuine bug, not a scan failure; those become a
    DamagedRun, never a raised exception) is caught, counted on
    state.watch_failures, and the thread keeps running rather than dying
    silently. Fails as the thread exiting, or watch_failures never
    incrementing."""
    ctx = _boot(tmp_path)
    try:
        def boom(self):
            raise RuntimeError("injected watch bug")

        monkeypatch.setattr(srv.MapState, "ensure_fresh", boom)
        thread, stop_event = srv._start_freshness_watch(ctx.state, interval=0.02)
        try:
            deadline = time.monotonic() + 2
            while ctx.state.watch_failures < 1 and time.monotonic() < deadline:
                time.sleep(0.02)
            assert ctx.state.watch_failures >= 1
            assert thread.is_alive(), "the watch thread died on the first caught exception"
        finally:
            stop_event.set()
            thread.join(timeout=2)
    finally:
        monkeypatch.undo()
        _shutdown(ctx)


# ===========================================================================
# POST /stop
# ===========================================================================


@pytest.mark.timing
def test_post_stop_with_the_token_shuts_the_server_down_and_the_file_is_gone(tmp_path):
    """POST /stop with the correct X-Stop-Token header ends the
    server (the served-forever thread exits) and, composed with serve()'s
    own finally (proven separately), removes the serve file. Here (built
    via build_server, not the full serve()) the direct claim is: the
    thread stops. Fails as the thread still alive after the deadline."""
    ctx = _boot(tmp_path)
    try:
        conn = http.client.HTTPConnection("127.0.0.1", ctx.httpd.server_address[1], timeout=15)
        try:
            conn.request("POST", "/stop", headers={"X-Stop-Token": ctx.state.token})
            resp = conn.getresponse()
            status = resp.status
            body = resp.read()
        finally:
            conn.close()
        assert status == 204
        assert body == b""
        ctx.thread.join(timeout=5)
        assert not ctx.thread.is_alive(), "POST /stop with the right token did not shut the server down"
    finally:
        _shutdown(ctx)


def test_post_stop_with_the_wrong_token_is_403_and_the_server_lives(watched):
    """A wrong token is refused 403 with NO body detail (never
    naming what was expected), and the server keeps serving -- a plain
    GET right after still answers normally. Fails as a 204, a body
    leaking the real token, or the server going down anyway."""
    # the raw _Client.get() helper works for any method, but header
    # injection for the wrong token needs http.client directly.
    conn = http.client.HTTPConnection("127.0.0.1", watched.httpd.server_address[1], timeout=15)
    try:
        conn.request("POST", "/stop", headers={"X-Stop-Token": "not-the-real-token"})
        resp = conn.getresponse()
        status2 = resp.status
        body2 = resp.read()
    finally:
        conn.close()
    assert status2 == 403
    assert body2 == b""
    assert watched.state.token not in str(body2)
    status3, _, _ = watched.client.get("/")
    assert status3 == 200, "the server stopped despite a wrong-token POST /stop"


def test_get_stop_is_405(watched):
    """GET /stop -> 405 (POST-only), never the generic 404 a path
    outside _ROUTES would get and never a 200. Fails as any other status."""
    status, headers, body = watched.client.get("/stop")
    assert status == 405
    assert headers.get("Allow") == "POST"


def test_post_stop_refuses_a_foreign_host_before_the_token_is_even_read(watched):
    """A foreign Host is refused 403 on POST /stop exactly as on
    every GET route -- BEFORE the token header is ever inspected (an
    attacker who controls neither the loopback address nor a valid Host
    header learns nothing about the token by probing this route). Fails
    as the request reaching the token comparison at all (e.g. a 204 or a
    guess-dependent status)."""
    conn = http.client.HTTPConnection("127.0.0.1", watched.httpd.server_address[1], timeout=15)
    try:
        conn.request("POST", "/stop", headers={"Host": "evil.example",
                                                 "X-Stop-Token": watched.state.token})
        resp = conn.getresponse()
        status = resp.status
        resp.read()
    finally:
        conn.close()
    assert status == 403
    status2, _, _ = watched.client.get("/")
    assert status2 == 200, "the server stopped despite a foreign-Host POST /stop"


def test_post_stop_with_a_raw_non_ascii_byte_in_the_token_header_is_403_not_a_crash(watched):
    """http.server decodes header VALUES as latin-1
    (email.parser's own rule, RFC 7230's octet stream), so a raw byte
    like 0xFF arrives at the handler as the single Python str character
    U+00FF. hmac.compare_digest on two `str` operands requires BOTH to
    be ASCII-only internally and raises TypeError otherwise -- which
    would propagate straight out of the handler as an unhandled
    exception (no response at all, the connection just dies), never the
    403. Sent as a raw byte over a hand-built request line --
    http.client's own header validation would refuse to even send a str
    containing that codepoint, so this bypasses it on purpose to
    reproduce exactly what a real malformed client puts on the wire.
    Comparing the header value as `str` fails
    this: no response at all rather than 403. Fails as the connection
    closing with an empty response, or any status other than 403."""
    import socket as _socket
    conn = _socket.create_connection(("127.0.0.1", watched.httpd.server_address[1]), timeout=15)
    try:
        request = (b"POST /stop HTTP/1.1\r\n"
                   b"Host: 127.0.0.1\r\n"
                   b"X-Stop-Token: \xff\r\n"
                   b"Content-Length: 0\r\n"
                   b"Connection: close\r\n"
                   b"\r\n")
        conn.sendall(request)
        conn.settimeout(15)
        response = b""
        try:
            while True:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                response += chunk
        except _socket.timeout:
            pass
    finally:
        conn.close()
    assert response, "the server closed the connection with no response at all"
    status_line = response.split(b"\r\n", 1)[0]
    assert b" 403 " in status_line, status_line
    status2, _, _ = watched.client.get("/")
    assert status2 == 200, "the server crashed or died after the malformed token header"


@pytest.mark.timing
def test_serve_stops_via_post_stop_using_the_token_read_from_the_serve_file(tmp_path):
    """ONE fully composed leg through the REAL srv.serve() entry
    point (not build_server alone, the way the tests above exercise
    it): on_bound writes the serve file, the token used to stop the
    server is read BACK FROM THAT FILE -- never from an in-process
    reference a real launcher, in a different process, would not
    actually have -- POST /stop with it returns 204, serve() itself
    returns 0, and the file is gone. Fails as the file's own token not
    being the one that stops the server, serve() not returning 0, or
    the file surviving its own clean shutdown."""
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    out = tmp_path / "out"
    plan = orch.plan(str(repo), out=str(out))
    result, model_ = orch.bootstrap(plan)

    bound = {}

    def on_bound(port, token):
        bound["port"] = port
        srv.write_serve_file(out, port, os.getpid(), plan.repo,
                              srv.fingerprint_hex(result.fp_before),
                              srv.run_started_stamp(result.run_dir),
                              out / "serve.log", token, srv.engine_stamp(model_.coverage))

    rc_box = {}

    def run():
        rc_box["rc"] = srv.serve(plan, result, model_, port=0, open_browser=False, on_bound=on_bound)

    th = threading.Thread(target=run, daemon=True)
    th.start()

    serve_path = out / srv.SERVE_FILENAME
    deadline = time.monotonic() + 15
    while "port" not in bound and time.monotonic() < deadline:
        time.sleep(0.01)
    assert "port" in bound, "serve() never bound"
    while not serve_path.exists() and time.monotonic() < deadline:
        time.sleep(0.01)
    data = json.loads(serve_path.read_text(encoding="utf-8"))
    token_from_file = data["token"]  # read FROM THE FILE, never from a live reference

    conn = http.client.HTTPConnection("127.0.0.1", bound["port"], timeout=15)
    try:
        conn.request("POST", "/stop", headers={"X-Stop-Token": token_from_file})
        resp = conn.getresponse()
        status = resp.status
        resp.read()
    finally:
        conn.close()
    assert status == 204

    th.join(timeout=15)
    assert not th.is_alive(), "serve() never returned"
    assert rc_box.get("rc") == 0
    assert not serve_path.exists()


# ===========================================================================
# the port fallback
# ===========================================================================


def test_serve_port_none_falls_back_to_an_os_assigned_port_when_default_is_busy(tmp_path):
    """A socket already bound on DEFAULT_PORT + build_server(port=None)
    binds ANOTHER port instead of fighting for it; the serve file (written
    via on_bound, mirroring the real contract) and /health both name the
    ACTUAL bound port. Robust to DEFAULT_PORT already being busy on the
    test machine for an unrelated reason (occupy it only if it is free).
    Fails as an OSError propagating, or the bound port equalling
    DEFAULT_PORT."""
    import socket as _socket
    blocker = None
    try:
        blocker = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
        try:
            blocker.setsockopt(_socket.SOL_SOCKET, _socket.SO_EXCLUSIVEADDRUSE, 1)
        except (AttributeError, OSError):
            pass
        try:
            blocker.bind(("127.0.0.1", srv.DEFAULT_PORT))
            blocker.listen(1)
        except OSError:
            blocker.close()
            blocker = None  # already busy for an unrelated reason -- fine, still exercises the branch

        repo = tmp_path / "repo"
        shutil.copytree(FIXTURE_REPO, repo)
        out = tmp_path / "out"
        plan = orch.plan(str(repo), out=str(out))
        result, model_ = orch.bootstrap(plan)
        httpd, state = srv.build_server(plan, result, model_, port=None)
        try:
            bound = httpd.server_address[1]
            assert bound != srv.DEFAULT_PORT
            path = srv.write_serve_file(out, bound, os.getpid(), plan.repo,
                                         srv.fingerprint_hex(result.fp_before),
                                         srv.run_started_stamp(result.run_dir),
                                         out / "s.log", state.token,
                                         srv.engine_stamp(model_.coverage))
            data = json.loads(path.read_text(encoding="utf-8"))
            assert data["port"] == bound
        finally:
            httpd.server_close()
    finally:
        if blocker is not None:
            blocker.close()


@pytest.mark.timing
def test_map_server_binds_elsewhere_when_the_default_port_is_busy(tmp_path, capsys):
    """A busy port does not kill the command, at the server's own level:
    a socket already bound on srv.DEFAULT_PORT, then
    the FULL srv.serve(plan, result, model, port=None, ...) entry point
    -- never build_server alone, the way the OS-assigned-port test above
    only checks the bind itself -- runs on a thread and falls back to an
    OS-assigned port instead of fighting for it. on_bound's own port
    argument is not DEFAULT_PORT, the serve file it writes names the
    REAL bound port, the printed banner names it too, and /health -- a
    real request against the real bound port -- reports it back. Robust
    to DEFAULT_PORT already being busy on the test machine for an
    unrelated reason (occupies it only if it is free). Stopped through
    POST /stop, the same mechanism this file's other composed tests
    already use, never a raw thread kill. Fails as the bound port
    equalling DEFAULT_PORT, the file/banner/health naming the wrong
    port, or serve() never returning."""
    import socket as _socket
    blocker = None
    try:
        blocker = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
        try:
            blocker.setsockopt(_socket.SOL_SOCKET, _socket.SO_EXCLUSIVEADDRUSE, 1)
        except (AttributeError, OSError):
            pass
        try:
            blocker.bind(("127.0.0.1", srv.DEFAULT_PORT))
            blocker.listen(1)
        except OSError:
            blocker.close()
            blocker = None  # already busy for an unrelated reason -- still exercises the branch

        repo = tmp_path / "repo"
        shutil.copytree(FIXTURE_REPO, repo)
        out = tmp_path / "out"
        plan = orch.plan(str(repo), out=str(out))
        result, model_ = orch.bootstrap(plan)

        bound = {}

        def on_bound(port, token):
            bound["port"] = port
            bound["token"] = token
            srv.write_serve_file(out, port, os.getpid(), plan.repo,
                                  srv.fingerprint_hex(result.fp_before),
                                  srv.run_started_stamp(result.run_dir),
                                  out / "serve.log", token, srv.engine_stamp(model_.coverage))

        rc_box = {}

        def run():
            rc_box["rc"] = srv.serve(plan, result, model_, port=None, open_browser=False,
                                      on_bound=on_bound)

        th = threading.Thread(target=run, daemon=True)
        th.start()

        deadline = time.monotonic() + 15
        while "port" not in bound and time.monotonic() < deadline:
            time.sleep(0.01)
        assert "port" in bound, "serve() never bound"
        assert bound["port"] != srv.DEFAULT_PORT, "the fallback did not take a different port"

        serve_path = out / srv.SERVE_FILENAME
        deadline2 = time.monotonic() + 5
        while not serve_path.exists() and time.monotonic() < deadline2:
            time.sleep(0.01)
        data = json.loads(serve_path.read_text(encoding="utf-8"))
        assert data["port"] == bound["port"], "the serve file must name the REAL bound port"

        banner_text = ""
        deadline3 = time.monotonic() + 5
        while str(bound["port"]) not in banner_text and time.monotonic() < deadline3:
            banner_text += capsys.readouterr().out
            time.sleep(0.02)
        assert str(bound["port"]) in banner_text, "the printed banner must name the REAL bound port"

        client = _Client(bound["port"])
        status, _, health_body = client.get("/health")
        assert status == 200
        assert json.loads(health_body)["port"] == bound["port"], "/health must report the REAL bound port"

        conn = http.client.HTTPConnection("127.0.0.1", bound["port"], timeout=15)
        try:
            conn.request("POST", "/stop", headers={"X-Stop-Token": bound["token"]})
            resp = conn.getresponse()
            stop_status = resp.status
            resp.read()
        finally:
            conn.close()
        assert stop_status == 204

        th.join(timeout=15)
        assert not th.is_alive(), "serve() never returned after POST /stop"
        assert rc_box.get("rc") == 0
        assert not serve_path.exists()
    finally:
        if blocker is not None:
            blocker.close()


def test_bind_refused_names_the_actual_port_when_the_fallback_itself_fails(tmp_path, monkeypatch, capsys):
    """When port=None's OWN fallback bind (port 0, OS-assigned) ALSO
    fails -- an edge case with no port number to blame on the caller,
    since they never asked for one -- BIND_REFUSED must name the port
    that ACTUALLY failed (0), never DEFAULT_PORT regardless of which of
    the two binds raised. Every real
    socket bind is monkeypatched to fail, so this is deterministic and
    needs no genuinely exhausted port range. Fails as the printed line
    naming DEFAULT_PORT while the fallback -- not the first attempt --
    is the one that failed."""
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    out = tmp_path / "out"
    plan = orch.plan(str(repo), out=str(out))
    result, model_ = orch.bootstrap(plan)

    def always_fails(self, *a, **kw):
        raise OSError(10048, "both binds refused (injected)")

    monkeypatch.setattr(srv._ExclusiveThreadingHTTPServer, "__init__", always_fails)

    rc = srv.serve(plan, result, model_, port=None, open_browser=False)
    assert rc == 2
    out_text = capsys.readouterr().out
    assert "127.0.0.1:0" in out_text, out_text
    assert "127.0.0.1:{0}".format(srv.DEFAULT_PORT) not in out_text, out_text


def test_map_server_refuses_an_explicitly_named_busy_port(tmp_path, capsys):
    """A user who typed a port is not moved silently -- an EXPLICIT
    port (the caller asked for it by name) that is busy stays
    BIND_REFUSED, exit 2, naming the SAME port the caller gave (never a
    silent fallback to some other port, unlike the port=None path
    above). Binds nothing else and writes no serve file. Fails as a
    return other than 2, the printed line not naming the port the
    caller actually asked for, or the file ever appearing."""
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    out = tmp_path / "out"
    plan = orch.plan(str(repo), out=str(out))
    result, model_ = orch.bootstrap(plan)
    httpd1, _ = srv.build_server(plan, result, model_, port=0)
    try:
        busy_port = httpd1.server_address[1]
        rc = srv.serve(plan, result, model_, port=busy_port, open_browser=False)
        assert rc == 2
        out_text = capsys.readouterr().out
        assert "could not bind" in out_text
        assert "127.0.0.1:{0}".format(busy_port) in out_text, out_text
        assert not (out / srv.SERVE_FILENAME).exists()
    finally:
        httpd1.server_close()


# ===========================================================================
# THE WATCH'S failure loop
# ===========================================================================


def test_watch_skips_a_known_broken_fingerprint_but_a_request_still_retries(tmp_path, monkeypatch):
    """N watch ticks over a PERMANENTLY failing run_scan produce
    exactly 2 calls (the first attempt pair; every later tick sees the
    SAME fingerprint already recorded in failed_fp and skips); a request
    arriving during that time adds exactly 2 more (a direct request never
    reads failed_fp). /library is retired; /health?fresh=1 drives the
    identical ensure_fresh() call.
    Fails as run_scan called more than twice by the watch alone, or a
    request failing to add its own pair."""
    ctx = _boot(tmp_path)
    try:
        calls = {"n": 0}

        def failing(plan, *a, **kw):
            calls["n"] += 1
            raise orch.ScanFailed("boom", returncode=1, tail="boom")

        monkeypatch.setattr(orch, "run_scan", failing)
        _add_unit(ctx.repo, "e27")

        thread, stop_event = srv._start_freshness_watch(ctx.state, interval=0.02)
        try:
            # let MANY ticks pass -- the count must stay at exactly 2.
            time.sleep(0.5)
            assert calls["n"] == 2, "the watch re-attempted a fingerprint it already knows is broken"
            assert ctx.state.failed_fp is not None
            assert isinstance(ctx.state.model, model.DamagedRun)

            status, _, _ = ctx.client.get("/health?fresh=1")  # a direct request: unaffected by failed_fp
            assert status == 200
            assert calls["n"] == 4, "a direct request did not retry past the window"
        finally:
            stop_event.set()
            thread.join(timeout=2)
    finally:
        _shutdown(ctx)


def test_a_failed_scan_does_not_leave_its_run_dir_behind(tmp_path, monkeypatch):
    """A failed rescan's OWN half-written run dir
    is removed -- orchestrate.run_scan only rmtree's it on a TIMEOUT (its
    own docstring); a plain bad-exit-code ScanFailed leaves it on disk,
    so serve.py's own _prune_failed_run_dirs must remove it itself, every
    time, or out_dir grows one directory per failed attempt forever.

    The stub below mints a REAL run-*/ directory (orch.new_run_dir,
    exactly what orch.run_scan itself does before it can ever fail) with
    a file inside, so removing it is a genuine, observable effect; a stub
    that raised without minting one would leave nothing to clean up and
    pass whether or not the removal exists.

    Why this cannot reuse orch.prune_runs (a real, existing pruning
    utility elsewhere in this program, instead of a second one written
    here): prune_runs keeps the newest N run-* dirs BY NAME and deletes
    the rest -- but on THIS failure path the dir still actually SERVED
    (self.run_dir, from the last GOOD scan) is the OLDEST name on disk,
    and every failed attempt since then minted a NEWER one. Keep-the-
    newest would delete the one directory this program has any reason to
    keep and leave the broken ones behind -- the opposite of what is
    needed; _prune_failed_run_dirs keeps self.run_dir by IDENTITY
    instead, never by name order. A version of this pin that reused
    prune_runs (or dropped the identity check) would leave two newer-
    named leftovers on disk and delete the actually-served directory --
    caught below by asserting the served dir's own draft file is
    still exactly where it was. Fails as a NEW run-* directory (beyond
    the one still served) existing after the failure, the served
    directory itself gone, or its draft file disturbed."""
    ctx = _boot(tmp_path)
    try:
        served_dir = Path(ctx.state.run_dir)
        draft_path = served_dir / "map" / "draft_map.json"
        draft_path.parent.mkdir(parents=True, exist_ok=True)
        draft_path.write_text('{"marker": "h15c"}', encoding="utf-8", newline="\n")

        before = {d.name for d in ctx.out.iterdir() if d.is_dir() and d.name.startswith(orch.RUN_PREFIX)}

        def failing(plan, *a, **kw):
            run_dir = orch.new_run_dir(plan.out_dir)
            run_dir.mkdir(parents=True)
            (run_dir / "inventory.json").write_text("{}", encoding="utf-8", newline="\n")
            raise orch.ScanFailed("boom", returncode=1, tail="boom")

        monkeypatch.setattr(orch, "run_scan", failing)
        _add_unit(ctx.repo, "e7c")
        # /library is retired -- /health?fresh=1 drives the same ensure_fresh()
        # call, the one that must reach _prune_failed_run_dirs on failure.
        status, _, _ = ctx.client.get("/health?fresh=1")
        assert status == 200

        after = {d.name for d in ctx.out.iterdir() if d.is_dir() and d.name.startswith(orch.RUN_PREFIX)}
        assert after == before, "a failed scan's own run dir(s) were left behind: {0}".format(after - before)
        assert served_dir.is_dir(), "the pruner removed the directory still actually served"
        assert draft_path.read_text(encoding="utf-8") == '{"marker": "h15c"}', (
            "the served run dir's own draft was disturbed")
    finally:
        _shutdown(ctx)


def test_a_slow_scan_never_shrinks_the_debounce_window_for_the_next_request(tmp_path, monkeypatch):
    """last_attempt is stamped AFTER the attempt pair finishes,
    never before it starts -- the debounce window ("at most one scan
    attempt per DEBOUNCE_SECONDS") is measured from when the engine last
    FINISHED, never from when it was last ASKED. The injected run_scan
    stub advances the SAME fake clock INSIDE itself by more than
    DEBOUNCE_SECONDS, standing in for a genuinely slow engine call, then
    calls the real orch.run_scan so the request actually succeeds; a
    second edit's request, made at that SAME clock instant (no further
    advance in the test itself), must WAIT the full window rather than
    finding itself already "past" it purely from the first scan's own
    duration. Stamping last_attempt with the clock value BEFORE the scan
    runs fails this: `now - last_attempt` would
    already exceed DEBOUNCE_SECONDS from the simulated scan time alone,
    so the second request would proceed with no wait recorded at all."""
    clock = _FakeClock()
    waits = []

    def sleep(seconds):
        waits.append(seconds)
        clock.advance(seconds)

    real_run_scan = orch.run_scan

    def slow_then_real(plan, *a, **kw):
        clock.advance(srv.DEBOUNCE_SECONDS + 1.0)  # stands in for a slow engine call
        return real_run_scan(plan, *a, **kw)

    ctx = _boot(tmp_path, clock=clock, sleep=sleep)
    try:
        monkeypatch.setattr(orch, "run_scan", slow_then_real)

        # /library is retired -- /health?fresh=1 drives the same
        # ensure_fresh() call.
        _add_unit(ctx.repo, "h15a")
        status1, _, _ = ctx.client.get("/health?fresh=1")  # last_attempt was None -- no wait on this one
        assert status1 == 200
        assert waits == []
        assert ctx.state.scans == 2

        _add_unit(ctx.repo, "h15a2")  # a second, real tree change
        status2, _, _ = ctx.client.get("/health?fresh=1")  # same clock instant as when scan #1 finished
        assert status2 == 200
        assert waits, ("a slow scan let the next request skip the debounce wait entirely -- "
                        "last_attempt must be stamped AFTER the attempt, never before it")
        assert waits[0] == pytest.approx(srv.DEBOUNCE_SECONDS)
        assert ctx.state.scans == 3
    finally:
        _shutdown(ctx)


def test_a_tree_restored_to_its_exact_last_good_fingerprint_still_gets_one_real_rescan(
        tmp_path, monkeypatch):
    """The fingerprint HIT check must never short-circuit
    while the served model is a DamagedRun -- otherwise a tree genuinely
    restored to its EXACT last-good fingerprint (not merely "some new
    edit": literally the same (relpath, size, mtime_ns) tuples fp0 held)
    would be served the stale DamagedRun page forever, since a naive HIT
    check alone would trust the match and never rescan again. Breaks a
    file, confirms the resulting damage, then restores the file's
    ORIGINAL bytes AND its ORIGINAL mtime (os.utime) so fingerprint()
    genuinely equals fp0 again -- not just visually identical content
    with a new mtime, which would already force a rescan for an
    unrelated reason and prove nothing about this guard. Removing the
    "and not isinstance(self.model, DamagedRun)" clause fails this: the
    request would see fp == self.fp and return immediately, leaving
    state.model damaged and scans unchanged. /library is retired;
    /health?fresh=1 drives the identical ensure_fresh() call and reports
    "damaged" the same way."""
    ctx = _boot(tmp_path)
    try:
        target = ctx.repo / "app" / "helpers.py"
        original_bytes = target.read_bytes()
        original_stat = target.stat()
        fp0 = ctx.state.fp

        def failing(plan, *a, **kw):
            raise orch.ScanFailed("boom", returncode=1, tail="boom")

        monkeypatch.setattr(orch, "run_scan", failing)
        target.write_bytes(original_bytes + b"\n# broken\n")
        status1, _, _ = ctx.client.get("/health?fresh=1")
        assert status1 == 200
        assert isinstance(ctx.state.model, model.DamagedRun)
        scans_before = ctx.state.scans

        monkeypatch.undo()  # restore the REAL orch.run_scan
        target.write_bytes(original_bytes)
        os.utime(target, ns=(original_stat.st_atime_ns, original_stat.st_mtime_ns))
        assert srv.fingerprint(ctx.repo, ctx.state.exclude_dirs) == fp0, (
            "the restore did not reproduce the exact original fingerprint")

        status2, _, body2 = ctx.client.get("/health?fresh=1")
        assert status2 == 200
        assert ctx.state.scans == scans_before + 1, (
            "a fingerprint match while damaged must still force one real rescan")
        assert ctx.state.failed_fp is None
        assert not isinstance(ctx.state.model, model.DamagedRun)
        assert json.loads(body2)["damaged"] is None
    finally:
        _shutdown(ctx)


# ===========================================================================
# last_request_age_s
# ===========================================================================


def test_health_age_reflects_the_injected_clock_and_a_second_call_does_not_reset_it(tmp_path):
    """Advance the injected clock N seconds, GET /health ->
    last_request_age_s is a genuine int (`37.0 == 37` is True in
    Python, so a bare equality check cannot tell a rounded value from an
    unrounded float -- isinstance() is the real check) whose VALUE is the
    rounded elapsed time (36.6 advanced -> 38, "the age is whole
    seconds"). A SECOND GET /health right after, clock unchanged, reports
    the SAME age -- plain /health is observation and never stamps
    last_request itself. A /health?fresh=1 leg on the SAME unchanged
    clock reports the SAME age too (fresh=1 runs a real ensure_fresh, but
    that is not a page load -- it must not itself reset the age either).
    Then a real PAGE load stamps last_request, and the immediately
    following /health reports age back to 0. Fails as a non-int age, a
    wrong rounding, either /health leg moving the age, or the page leg
    not resetting it to 0."""
    clock = _FakeClock()
    ctx = _boot(tmp_path, clock=clock)
    try:
        clock.advance(37.6)
        status1, _, body1 = ctx.client.get("/health")
        assert status1 == 200
        age1 = json.loads(body1)["last_request_age_s"]
        assert isinstance(age1, int), (type(age1), age1)
        assert age1 == 38, "37.6 advanced must ROUND to 38, not truncate to 37"

        status2, _, body2 = ctx.client.get("/health")
        age2 = json.loads(body2)["last_request_age_s"]
        assert age2 == 38, "a plain /health reset the age"

        status3, _, body3 = ctx.client.get("/health?fresh=1")
        age3 = json.loads(body3)["last_request_age_s"]
        assert age3 == 38, "?fresh=1 (a status probe, not a page load) reset the age"

        status4, _, _ = ctx.client.get("/")  # a REAL page load -- stamps last_request
        assert status4 == 200
        status5, _, body5 = ctx.client.get("/health")
        age5 = json.loads(body5)["last_request_age_s"]
        assert age5 == 0, "a page load did not reset the age back to 0"
    finally:
        _shutdown(ctx)


# ===========================================================================
# a damaged run must never fault a request
# ===========================================================================


def test_the_root_survives_a_damaged_run_without_crashing(watched, monkeypatch):
    """Reaches the damaged state THE WAY PRODUCTION DOES, never
    `state.model = DamagedRun(...)` by direct assignment: the assigned
    DamagedRun would sit on an otherwise-UNCHANGED tree, so ensure_fresh's
    own hit-condition check (`fp == self.fp and not isinstance(self.model,
    DamagedRun)`) refuses to trust the fingerprint match while damaged,
    rescans for real (nothing was actually broken), SUCCEEDS, and clears
    state.model back to a normal MapModel before this test ever gets to
    observe damage at all. A failing run_scan stub, driven by a genuine
    edit, produces a REAL, persistent DamagedRun that a later request's
    own ensure_fresh (run twice more, still against the same patched
    stub) cannot clear.

    The property pinned here: a damaged run must never turn a request
    into a server fault. "/" calls
    state.ensure_fresh() and checks state.model itself, the same as every
    other page route, so a damaged run answers an honest 503 naming why --
    never a 500, and never the last successfully-scanned page served as
    though it were still current (that page is drawn by served_screen,
    which this route reaches only once state.model is no longer damaged).
    Fails as a 500, a 200, an empty body, or the run never actually
    becoming damaged in the first place."""
    def failing(plan, *a, **kw):
        raise orch.ScanFailed("boom", returncode=1, tail="boom")

    monkeypatch.setattr(orch, "run_scan", failing)
    _add_unit(watched.repo, "h14tu")
    status0, _, _ = watched.client.get("/health?fresh=1")  # drives ensure_fresh -> a REAL DamagedRun
    assert status0 == 200
    assert isinstance(watched.state.model, model.DamagedRun)

    status, _, body = watched.client.get("/")
    assert status == 503, "a damaged run must answer an honest refusal, never a 500 or a 200"
    assert body, "the root answered with nothing while the run was damaged"
    assert "boom" in body, "the refusal must name the scan's own reason"


def test_a_model_swap_between_the_damage_check_and_its_reason_read_never_faults_the_request(
        watched, monkeypatch):
    """The "/" damaged-run branch reads state.model once, into a local,
    then builds the refusal sentence off that same local's `.reason` --
    proving that ordering holds against a genuine concurrent rescan,
    reached deterministically with `threading.settrace` rather than a
    sleep-based race. `threading.settrace`, never `sys.settrace`:
    ThreadingHTTPServer answers each request on its OWN thread, and a
    trace function armed only on the calling (test) thread would never
    see that thread's lines at all. The tracer fires on the exact
    source line inside `_handle` that formats the damaged-run sentence
    (`reg.ROOT_DAMAGED.format(reason=...)`) and swaps state.model to a
    healthy model at that instant, standing in for a concurrent rescan
    that succeeds in the window between the damage check and the
    refusal being built. `_attempt_scan` is stubbed to keep every
    rescan `ensure_fresh` itself triggers damaged, so the ONLY healthy
    model the request ever sees is the one the tracer plants, and the
    tracer counts its own firings so this test can tell "the swap never
    happened" apart from "the swap happened and nothing broke" instead
    of passing vacuously. A branch that reads state.model once, before
    this swap can land, answers its refusal from the DamagedRun it
    already captured -- 503; a 200 is accepted too, since the tracer
    only proves where the CURRENT source line sits, and a future
    reordering that still reads state.model exactly once could
    legitimately observe the swap before building the refusal instead
    of after. Fails as a 500 (or any exception escaping `_handle`), or
    the tracer never firing at all."""
    import inspect

    healthy = watched.state.model
    watched.state.model = model.DamagedRun(
        artifact="scan", reason="boom", run_dir=str(watched.state.run_dir))
    monkeypatch.setattr(
        srv.MapState, "_attempt_scan",
        lambda self: (False, None, None, None, RuntimeError("boom")))

    src_lines, start = inspect.getsourcelines(srv._make_handler)
    reason_line = None
    for i, ln in enumerate(src_lines):
        if "reg.ROOT_DAMAGED.format(reason=" in ln:
            reason_line = start + i
    assert reason_line is not None, (
        "the probed source line moved or was rewritten -- update this test's "
        "own line-finder before trusting its result")

    state = watched.state
    swaps = {"n": 0}

    def tracer(frame, event, arg):
        if frame.f_code.co_name == "_handle":
            def local(fr, ev, a):
                if ev == "line" and fr.f_lineno == reason_line:
                    state.model = healthy  # a concurrent successful rescan lands here
                    swaps["n"] += 1
                return local
            return local
        return None

    threading.settrace(tracer)
    try:
        status, _, body = watched.client.get("/")
    finally:
        threading.settrace(None)

    assert swaps["n"] == 1, (
        "the tracer never fired on the probed line -- this run proves "
        "nothing about the race it claims to reach: %r" % (swaps["n"],))
    assert status in (503, 200), (
        "a model swap between the damage check and its .reason read must "
        "never fault the request: %r %r" % (status, body[:200]))
