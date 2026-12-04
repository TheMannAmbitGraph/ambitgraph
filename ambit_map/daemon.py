"""ambit_map/daemon.py -- the detached launcher: spawn the child server,
probe it into being, re-attach to one already running, stop it, report its
status. One command -- `ambit map <repo>` scans, serves, opens
the browser, prints how to stop, and RETURNS; the server keeps running,
detached, until it idles out or `--stop` ends it.

Every side effect (subprocess spawn, HTTP probe/POST, pid liveness check,
the system clock) is threaded through an injectable parameter, so the
launcher's logic is tested without spawning a real process or blocking on
a real sleep. Both HTTP calls go through _open_local, which sends them
straight to 127.0.0.1 whatever proxy is configured. `platform` selects Windows vs POSIX
shapes the same way ambit_map/orchestrate.py's own default_out_dir(repo,
platform=...) does, so both are pinned from one machine.

Imports: stdlib only, plus `from . import orchestrate as orch` (the THREE
symbols this module actually reaches: DEFAULT_PORT, ENGINE_BUDGET_SECONDS,
FAIL_TAIL_CHARS -- open_browser is called from ambit_map/cli.py, never from
here, and PATIENCE_BUDGET_SECONDS never reaches this module at all; the
import list names only what is read), `from . import registry
as reg` (the DAEMON_* strings), and `from . import serve as srv` -- FOR
srv.SERVE_FILENAME, srv.STOP_TOKEN_HEADER, and srv.remove_serve_file ONLY
(to be precise: this module DOES import serve.py, narrowly,
for shared wire constants and the one pid-guarded removal it behaviorally
enforces; it never builds a server, never touches a MapState, never calls
into any of serve.py's actual request-handling logic). It only spawns the
child (a separate `python -m ambitgraph map ... --foreground` process),
reads the serve file that child writes, and speaks HTTP to it. Never
ambitgraph, never any dynamic import, never eval/exec -- the same wall
every ambit_map module states (tests/test_import_boundaries.py).

THE CONTRACT WITH ambit_map/serve.py (owned elsewhere): this module imports
srv.SERVE_FILENAME/srv.STOP_TOKEN_HEADER directly rather than duplicating
them by value, and calls srv.remove_serve_file(out_dir, pid) rather than
unlinking the file itself, since serve.py is the module that behaviorally
enforces all three (write_serve_file names its own SERVE_FILENAME and mints
the token under STOP_TOKEN_HEADER; remove_serve_file is the ONE place that
knows a removal must be pid-guarded -- a second run's own cleanup must
never unregister a DIFFERENT, still-live run's record) and a duplicate here
could drift silently out of step with the real thing. This is safe: serve.py
never imports this module (the parent-side launcher), so there is no cycle
-- only orchestrate.py -> serve.py -> (nothing back here). PRODUCT_IDLE_MINUTES is
NOT imported from srv and does not share its name: the product's own span
before an unwatched map ends is one thing, and the fallback serve.py keeps
for a caller that threads nothing is another. Two meanings under one name
would read as one meaning with a bug, so they are two names. Every call site
in THIS module always threads
args.idle_minutes explicitly and so never reaches srv's own default
regardless of its value. ambitgraph/cli.py, which may NOT import ambit_map
outside its one sanctioned seam, duplicates PRODUCT_IDLE_MINUTES (30) BY
VALUE for its own --idle-minutes default (the --patience precedent already
in that file), and a test compares the two so the copy cannot drift.
The serve file also carries a "token" (minted by the child before its
bind) and, once bound, a "port" that may differ from what was requested --
NEITHER pid nor port nor filename is ever read as ambit_map/cli.py's own
invention; every one of them comes from the file the child itself wrote.

`/health?fresh=1` (probe_health's `fresh=True`) is sent ONLY by reattach()'s
own second probe (after its plain identity check has already passed) and by
wait_for_server's first-start probe (the one that gates the browser on a
freshly spawned child) -- both are moments this module KNOWS the tree must
be re-read before a browser opens on it. `--stop`, `--status`, and the
identity check itself all send PLAIN /health (liveness only, no rescan, no
`?fresh=1`) -- `_confirm_identity()` below is the ONE place that plain check
lives, shared by reattach()/status()/stop()/already_running() so none of
them can drift into a different idea of "is this ours".

THE STOP SIGNAL: `--stop` POSTs `/stop` with the token the serve file
carries (minted by the child before its bind, written by write_serve_file)
-- never a Windows console-event signal. GenerateConsoleCtrlEvent (what a
CTRL_BREAK_EVENT signal uses) delivers only to a process group sharing the
CALLER's own console; a detached child has none, so that call can never
reach it -- it is not attempted anywhere in this module. A process-level
signal (SIGTERM / TerminateProcess) is a FALLBACK ONLY, used after the
server answered plain /health but its port did not close within budget --
wrapped in try/except OSError, so a signal call is never the thing that
crashes this program.

A fresh probe that TIMES OUT after identity has already passed is never
treated as evidence of absence (a live server whose rescan takes longer
than a short fixed timeout is not gone) -- reattach() keeps the serve file
in that case and reports the map as still re-reading its tree, rather than
deleting the only record of a server that is, in fact, still running.
"""
import ctypes
import json
import os
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import orchestrate as orch
from . import serve as srv
from . import registry as reg

# ---------------------------------------------------------------------------
# 0. shared constants
# ---------------------------------------------------------------------------

SERVE_FILENAME = srv.SERVE_FILENAME
LOG_FILENAME = "serve.log"
# A map nobody is looking at stops on its own. An open page says
# periodically that it is still being read, so the timer measures nobody
# there, rather than nobody clicking, and a timed shutdown never closes the
# map under someone in the middle of reading it.
#
# The span is generous on purpose. A browser slows and may suspend the timers
# of a page in a background tab, so a short one would stop a map whose page is
# still open behind another tab -- the reader comes back to a dead map they
# never closed. Thirty minutes leaves room for a tab to be throttled hard and
# still be heard from. `--stop` and re-attach are unchanged.
PRODUCT_IDLE_MINUTES = 30


def ends_by_itself(idle_minutes):
    """Does a map with this span stop on its own?

    ONE decider for every line that speaks about the span. A span of zero or
    less means never, and so does no span at all; anything above zero is a
    real countdown. Both the startup line and the status line read this, so
    neither can carry its own idea of what zero means -- two deciders could
    have the startup line promise a "0 minutes" countdown while the status
    line says "no timeout" for the same span.
    """
    return idle_minutes is not None and idle_minutes > 0


def open_line(url, repo, cmd, minutes, out):
    """The line a starting map prints, chosen by what its span means.

    A countdown sentence for a span that counts down, and the never sentence
    for one that does not -- both carrying the stop command, since that is
    the part a reader acts on either way.
    """
    if ends_by_itself(minutes):
        return reg.DAEMON_OPEN.format(url=url, repo=repo, cmd=cmd,
                                       minutes=minutes, out=out,
                                       minute_word=reg.count_word(minutes, "minute", "minutes"))
    return reg.DAEMON_OPEN_NEVER.format(url=url, repo=repo, cmd=cmd, out=out)


def log_path_for(out_dir) -> Path:
    """The ONE place that decides where a map's detached output lives, so
    the parent (redirecting the child's stdout/stderr when it spawns it)
    and the child (recording its own log path in the serve file, for a
    later --stop/DaemonDied to show its tail) always agree without either
    side passing the other a path across the process boundary."""
    return Path(out_dir) / LOG_FILENAME


# ---------------------------------------------------------------------------
# 1. exceptions
# ---------------------------------------------------------------------------


class DaemonDied(Exception):
    """Raised by wait_for_server when the spawned child exits before it
    ever answers /health. Carries the log's own tail -- never a bare
    traceback, the plain-words-failure posture every ambit_map module
    keeps (orch.ScanFailed's own precedent)."""

    def __init__(self, log_tail):
        self.log_tail = log_tail
        super().__init__(log_tail)


class DaemonTimeout(Exception):
    """Raised by wait_for_server when its budget elapses. `port`, when not
    None, means the child's serve file WAS found (its bind already
    succeeded) before the budget ran out -- only the ONE health probe that
    followed timed out, so a real, honest URL is already known even though
    the tree's freshness never got confirmed in time. `port` is None only
    when the serve file itself never appeared at all within the budget --
    there is no URL to report then. launch() tells the two apart: the
    first prints DAEMON_UNCONFIRMED with the known url and returns 0
    (the map IS running, its page will simply show the tree once done);
    the second prints DAEMON_DIED and returns 2 (nothing is known to be
    running at all)."""

    def __init__(self, port=None):
        self.port = port
        super().__init__("timed out" if port is None else "timed out (port {0})".format(port))


# ---------------------------------------------------------------------------
# 2. reading the serve file -- fail-closed
# ---------------------------------------------------------------------------


def read_serve_file(out_dir):
    """Read <out_dir>/serve.json -> dict. FAIL-CLOSED: absent / unreadable /
    non-JSON / not-a-dict / wrong schema version `v` -> None. Likewise,
    "pid"/"port" that are present but not ints (null, a
    string, missing) are the SAME fail-closed None -- every caller of this
    function (_confirm_identity down through reattach/stop/status) reads
    both off the returned dict with bare `.get()` and does arithmetic /
    string-formats / signals against them; a non-int there is not a
    plausible record, it is a wrong or hand-edited one. Never raises."""
    try:
        data = json.loads((Path(out_dir) / SERVE_FILENAME).read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict) or data.get("v") != 1:
        return None
    if not isinstance(data.get("pid"), int) or not isinstance(data.get("port"), int):
        return None
    return data


# ---------------------------------------------------------------------------
# 3. pid liveness -- platform-injected, the default_out_dir precedent
# ---------------------------------------------------------------------------

# PROCESS_QUERY_LIMITED_INFORMATION -- the narrowest Win32 access right that
# still lets OpenProcess succeed on a process we do not own, so a liveness
# check never needs elevated rights.
_WIN_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def _win_pid_alive(pid) -> bool:
    """A live OpenProcess/CloseHandle round trip -- no subprocess spawned,
    no `tasklist` shelled out. A module-level function so a test can
    monkeypatch it directly (the no_browser-fixture precedent: monkeypatch
    the callable, not the process table)."""
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(_WIN_PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not handle:
        return False
    kernel32.CloseHandle(handle)
    return True


def _posix_pid_alive(pid) -> bool:
    """os.kill(pid, 0) sends no signal -- it only asks whether delivery
    would be possible, the standard POSIX liveness idiom."""
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # exists, just not ours to signal -- still alive
    except OSError:
        return False
    return True


def pid_alive(pid, platform=None) -> bool:
    """True iff `pid` names a live process on this machine. `platform`
    selects Windows vs POSIX (default_out_dir's own precedent,
    tests/test_map_serve.py:406) so both branches are testable on one
    machine; tests monkeypatch the OS primitive each branch calls
    (daemon._win_pid_alive / daemon.os.kill) rather than the real process
    table."""
    platform = sys.platform if platform is None else platform
    if platform == "win32":
        return _win_pid_alive(pid)
    return _posix_pid_alive(pid)


# ---------------------------------------------------------------------------
# 4. talking to the server -- injectable transport, never a real socket
# ---------------------------------------------------------------------------


def _open_local(request, timeout=None):
    """Open `request` (a URL or a urllib Request) on this machine's own
    server, ignoring every configured proxy.

    Python's default opener follows the HTTP_PROXY variables and the
    system proxy setting, and those do not always exempt 127.0.0.1; an
    opener built with an empty ProxyHandler connects straight to the
    address in the URL. Every request this module sends goes through
    here."""
    import urllib.request
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    return opener.open(request, timeout=timeout)


def _http_get_json(url, timeout_s):
    with _open_local(url, timeout=timeout_s) as resp:
        return json.loads(resp.read().decode("utf-8"))


def probe_health(port, timeout_s, http_get=None, fresh=False) -> dict:
    """GET http://127.0.0.1:<port>/health (or .../health?fresh=1 when
    `fresh=True`) -> the parsed JSON dict, or None on ANY failure
    (connection refused, timeout, non-JSON body, a body that is not a
    dict) -- never raises. `http_get` is injectable: a callable(url,
    timeout_s) -> dict, so no test in this module ever opens a real
    socket.

    Plain /health is a liveness probe ONLY -- it reports the fingerprint
    the server last served, no rescan. `fresh=True` asks the server to run
    its freshness check first (the same shared path every page already
    uses) and answer with whatever that finds -- the ONE way this module
    ever forces a rescan. Sent only from reattach()'s own second probe and
    wait_for_server's first-start probe (both gate a browser opening on a
    specific tree); `--stop`, `--status`, and the identity check itself
    never pass `fresh=True`."""
    getter = http_get if http_get is not None else _http_get_json
    path = "/health?fresh=1" if fresh else "/health"
    url = "http://127.0.0.1:{0}{1}".format(port, path)
    try:
        data = getter(url, timeout_s)
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def _http_post_stop(port, token, timeout_s, opener=None):
    """POST http://127.0.0.1:<port>/stop with header srv.STOP_TOKEN_HEADER:
    <token> -> the response's status code (any int -- 204/200 success, 403
    wrong token, whatever else the server answers), or None on any
    transport failure (connection refused, timeout) -- never raises. The
    header NAME is read from srv.STOP_TOKEN_HEADER --
    the same constant serve.py's own /stop route compares against -- never
    a second hardcoded literal that could drift out of step with it.
    `opener`, when given, replaces _open_local (a callable matching its
    shape: `opener(request, timeout=timeout_s)`), so a unit test can see
    the request without opening a socket; `stop()`'s `poster` parameter
    defaults to THIS function, one layer up."""
    import urllib.error
    import urllib.request
    url = "http://127.0.0.1:{0}/stop".format(port)
    req = urllib.request.Request(url, data=b"", method="POST",
                                  headers={srv.STOP_TOKEN_HEADER: token or ""})
    send = opener if opener is not None else _open_local
    try:
        with send(req, timeout=timeout_s) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return None


# ---------------------------------------------------------------------------
# 5. the child's argv + spawning it detached
# ---------------------------------------------------------------------------


def child_argv(sys_executable, args, port, idle_minutes, cmd_name="map"):
    """The exact argv/env of the detached child: the child is `python
    -P -m ambitgraph map <repo> --foreground --no-open` (the "-P" and the
    env's PYTHONPATH rule are orch.python_child()'s -- see there for what
    they guarantee), with --port appended ONLY when `port` is not None
    (the DEFAULT is 'not given' -- the child's own parser default is
    None too, and serve()/build_server fall back through DEFAULT_PORT then
    a free port when no port was explicitly asked for; an explicit port
    that is busy stays a hard refusal in every mode, because the caller
    asked for it BY NAME), --idle-minutes appended WHENEVER `idle_minutes`
    is not None (0 means never and must reach the child explicitly -- the
    child's own parser default is 30, not 0, so omitting the flag for a
    falsy 0 would silently hand the child a 30-minute idle timeout instead
    of the "never" the caller asked for BY NAME).
    --out/--config/--patience are passed through ONLY when `args` carries a
    truthy value for them -- read with getattr and a default, the
    seam's own rule, so `args` may be a bare six-attribute Namespace built
    by a caller that sets none of these optional flags. Returns
    (argv, env), not argv alone -- see orch.python_child().

    `cmd_name` is the child's own
    subcommand word -- "map" (the default, `ambit
    map`'s own posture) or "mapllm". A caller that omits it gets a `map`
    child; ambit_map.mapllm.cmd_mapllm's own detached-launch path is
    the one caller that passes cmd_name="mapllm", so a mapllm server's
    detached child re-enters the SAME conductor loop that spawned it,
    never a plain `map` child that would silently drop the auto-harvest
    mechanism."""
    tail = [cmd_name, str(args.repo), "--foreground", "--no-open"]
    if port is not None:
        tail += ["--port", str(port)]
    if idle_minutes is not None:
        tail += ["--idle-minutes", str(idle_minutes)]
    out = getattr(args, "out", None)
    if out:
        tail += ["--out", str(out)]
    config = getattr(args, "config", None)
    if config:
        tail += ["--config", str(config)]
    if getattr(args, "patience", False):
        tail.append("--patience")
    return orch.python_child("ambitgraph", tail, executable=sys_executable)


# ---------------------------------------------------------------------------
# 5b. invocation_form -- the words that precede "map" in every stop
# instruction this product prints. Lives here, not in cli.py: this is the
# module that prints reg.DAEMON_OPEN, so launch()'s own default (below)
# resolves it directly, with no import reaching back up to the entry
# point; cli.py's own cmd_map (which already imports this module) calls
# daemon.invocation_form() the same way.
# ---------------------------------------------------------------------------


def _typeable_python(executable):
    """The bare interpreter word for `executable` (e.g. "python") IF
    shutil.which resolves that word, on this machine, to the SAME file
    `executable` names -- i.e. only when the word is actually typeable
    here; otherwise the full `executable` path, quoted when it contains
    a space. Basename taken by hand (`.replace("\\\\", "/").rsplit("/",
    1)`), never os.path.basename -- on POSIX that returns a raw Windows
    string whole, unchanged. Never raises: an embedded NUL or any other
    path this platform's resolve() cannot stat falls back to the full
    path, exactly as a which-miss does."""
    exec_base = executable.replace("\\", "/").rsplit("/", 1)[-1]
    exe_name = os.path.splitext(exec_base)[0]
    which_path = shutil.which(exe_name)
    if which_path is not None:
        try:
            if Path(which_path).resolve() == Path(executable).resolve():
                return exe_name
        except (OSError, ValueError):
            pass
    return ('"' + executable + '"') if " " in executable else executable


def invocation_form(argv0=None, executable=None) -> str:
    """The words the user can type, on THIS machine, to reach this same
    program again -- the prefix a stop instruction's own {cmd} slot fills
    in, ahead of the literal " map" every caller appends itself. `argv0`
    defaults to sys.argv[0], `executable` to sys.executable.

    A `python -m ambitgraph`/`python -m ambit_map` launch is recognized
    from argv0's own path (the interpreter's own __main__.py) and named
    "<py> -m ambitgraph" in both cases, since `python -m ambit_map` takes
    no subcommand word after it; the
    interpreter word itself is `_typeable_python(executable)` (e.g.
    "python") ONLY when that word is actually typeable on this machine,
    otherwise the full `executable` path, quoted when it contains a
    space. A console-script launch (an .exe under a Scripts/ folder, a
    bare POSIX script, or a pip "*-script.py" shim) is named by argv0's
    own basename with that one wrapper suffix stripped -- but ONLY when
    what remains is a plain program name (non-empty, not ending in
    ".py", not starting with "-"). Everything else -- argv0 == "", "-c"
    (a `python -c` run), a bare module file such as .../ambit_map/cli.py
    that is neither recognized -m form -- falls through to the module
    form "<py> -m ambitgraph" instead, with the same which-rule for
    <py>: `sys.executable -m ambitgraph` is always a real, working
    command on the machine that is running this code, so it is the one
    word that can never fail, and is what every otherwise-unrecognized
    argv0 shape resolves to. Never returns a word that would fail for
    the user on this machine."""
    argv0 = sys.argv[0] if argv0 is None else argv0
    executable = sys.executable if executable is None else executable
    norm = argv0.replace("\\", "/")
    tail = norm.rsplit("/", 2)[-2:]
    if tail in (["ambitgraph", "__main__.py"], ["ambit_map", "__main__.py"]):
        # both module forms are named by the ambitgraph one: every caller
        # appends a subcommand word, which `python -m ambit_map` does not take
        return "{0} -m ambitgraph".format(_typeable_python(executable))
    base = norm.rsplit("/", 1)[-1]
    if base.endswith(".exe"):
        base = base[: -len(".exe")]
    elif base.endswith("-script.py"):
        base = base[: -len("-script.py")]
    if base and not base.endswith(".py") and not base.startswith("-"):
        return base
    return "{0} -m ambitgraph".format(_typeable_python(executable))


def spawn_detached(argv, log_path, platform=None, popen=None, on_spawned=None,
                    env=None) -> int:
    """Start `argv` as a detached child: no console attached, its own
    process group/session, stdin DEVNULL, stdout+stderr appended to
    `log_path`, close_fds. Windows: creationflags = DETACHED_PROCESS |
    CREATE_NEW_PROCESS_GROUP (the literal values are used as a fallback so
    this still builds the same flags when `platform` is injected as
    "win32" on a machine whose own subprocess module never defines them).
    POSIX: start_new_session=True. `popen` is injectable -- a callable
    matching subprocess.Popen's call shape, returning an object with a
    `.pid` -- so no test ever spawns a real process. `on_spawned`, if
    given, receives the full object `popen` returned (not just its pid) --
    an internal hook launch() uses to keep a `.poll()`-capable handle for
    an honest exit code on DaemonDied, without widening this function's
    documented return type. `env`, if given, is passed to `popen` as-is
    (omitted entirely, never passed as None, when the caller leaves it
    unset -- so an injected `popen` fake's own kwargs are unchanged for
    every existing caller). Returns the child's pid."""
    platform = sys.platform if platform is None else platform
    spawner = popen if popen is not None else subprocess.Popen
    log_fh = open(log_path, "ab")
    try:
        kwargs = dict(stdin=subprocess.DEVNULL, stdout=log_fh, stderr=log_fh,
                      close_fds=True)
        if env is not None:
            kwargs["env"] = env
        if platform == "win32":
            detached = getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
            new_group = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
            kwargs["creationflags"] = detached | new_group
        else:
            kwargs["start_new_session"] = True
        proc = spawner(argv, **kwargs)
    finally:
        log_fh.close()  # the CHILD holds its own duplicated handle now
    if on_spawned is not None:
        on_spawned(proc)
    return proc.pid


# ---------------------------------------------------------------------------
# 6. waiting for the child to answer, or telling the truth about why not
# ---------------------------------------------------------------------------


class _Clock:
    """The default clock: real monotonic time, real sleep. A test passes a
    duck-typed stand-in exposing the same two methods -- `.now() -> float`
    and `.sleep(seconds)` -- so a poll loop is driven deterministically,
    never a real time.sleep."""

    def now(self):
        return time.monotonic()

    def sleep(self, seconds):
        time.sleep(seconds)


_DEFAULT_CLOCK = _Clock()


def _tail_of_log(log_path, max_chars=None):
    """Last orch.FAIL_TAIL_CHARS characters of the child's log file,
    rstripped -- orchestrate._tail's own precedent, applied to a file on
    disk instead of a captured subprocess.run() stream (this child is
    detached; its output was never captured in memory). An absent or
    unreadable log, or log_path=None -> ''. Never raises."""
    if log_path is None:
        return ""
    max_chars = orch.FAIL_TAIL_CHARS if max_chars is None else max_chars
    try:
        text = Path(log_path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return text[-max_chars:].rstrip()


def wait_for_server(out_dir, expected_repo, budget_s, prober=None, reader=None,
                     clock=None, child_alive=None, log_path=None,
                     file_poll_interval_s=0.2):
    """Poll for serve.json naming `expected_repo` -- a SHORT interval; the
    file appears the instant the child's bind succeeds, no scan required
    for that to happen -- then make EXACTLY ONE `/health?fresh=1` request,
    whose own timeout is whatever remains of `budget_s` at that moment
    (never a fixed literal: the scan MapState.ensure_fresh runs
    synchronously inside that one request, and can legitimately take as
    long as the engine's own budget allows). `child_alive()` is checked on
    every iteration of the file-polling loop; DaemonDied (with the log's
    tail) is raised the instant it reports the child has already exited.

    Raises DaemonTimeout(port=None) if the file itself never appears
    within budget. Raises DaemonTimeout(port=<the bound port>) if the file
    DID appear but the one fresh probe used its own timeout without
    answering -- callers use `.port` to tell the two apart: the second
    case still has a real, honest URL to report; the first does not.
    Returns (port, health_dict) on success."""
    reader = reader if reader is not None else read_serve_file
    prober = prober if prober is not None else probe_health
    clock = clock if clock is not None else _DEFAULT_CLOCK

    deadline = clock.now() + budget_s
    info = None
    while True:
        if child_alive is not None and not child_alive():
            raise DaemonDied(_tail_of_log(log_path))
        info = reader(out_dir)
        if info is not None and info.get("repo") == expected_repo:
            break
        if clock.now() >= deadline:
            raise DaemonTimeout(port=None)
        clock.sleep(file_poll_interval_s)

    port = info.get("port")
    remaining = max(deadline - clock.now(), 0.1)
    health = prober(port, remaining, fresh=True)
    if health is None:
        raise DaemonTimeout(port=port)
    return port, health


# ---------------------------------------------------------------------------
# 7. re-attach -- find an already-running server for THIS repo, or say why not
# ---------------------------------------------------------------------------

# Plain-words fragments naming why a record was judged stale -- kept on
# `reason` for the removal logic itself and this file's own tests, never
# printed to a terminal: a user's terminal says what happened to
# THEM, never the program's bookkeeping about a record they never knew
# existed -- a stale record is removed silently.
_WHY_DEAD_PID = "the process it recorded is no longer running"
_WHY_UNREACHABLE = "its health check did not answer"
_WHY_WRONG_REPO = "it now serves a different repository"
_WHY_PID_MISMATCH = "its own pid no longer matches what was recorded"
_WHY_NO_TOKEN = "its record predates this version's stop mechanism"

# A distinct sentinel reattach() returns as `reason` when identity passed
# but the FRESH probe merely timed out -- deliberately never one of the
# _WHY_* fragments above (those all accompany a REMOVED file; this one
# never does), and never printed either.
_RESCANNING = "rescanning"

# already_running()'s own two reasons, PUBLIC (no leading underscore,
# unlike the _WHY_* staleness fragments above): cli.py reads these by
# name to decide whether to stop the old daemon and start fresh, so they
# are part of this module's contract with its caller, not an internal
# bookkeeping detail. Neither accompanies a removed record -- a record
# whose engine differs, or whose engine could not be checked, is exactly
# as alive and exactly as much OURS as one that matches; only the ENGINE
# differs, never the identity.
ENGINE_CHANGED = "the running daemon was built by a different engine"
ENGINE_UNREADABLE = "could not read the installed engine's identity"


def _engines_match(served_engine, installed_engine) -> bool:
    """The map's own copy of the engine's same-build rule, read off two
    stamps of the identical shape (engine_stamp()'s own: {"engine": str,
    "engine_fingerprint": str | None}) -- never re-derived, because
    ambit_map cannot import the engine's own rule to call it directly.
    SAME iff both fingerprints are real, equal strings, OR both are
    None/absent AND the two "engine" version strings match (two runs of
    a build that could not compute one, but the same build). Every other
    shape -- one fingerprint present and the other not, present but
    differing, or matching-None with differing version strings -- is a
    difference. `None` for either whole stamp (a caller found nothing to
    compare) is always a difference, never a vacuous match."""
    if served_engine is None or installed_engine is None:
        return False
    served_fp = served_engine.get("engine_fingerprint")
    installed_fp = installed_engine.get("engine_fingerprint")
    if served_fp is not None and installed_fp is not None:
        return served_fp == installed_fp
    if served_fp is None and installed_fp is None:
        return served_engine.get("engine") == installed_engine.get("engine")
    return False  # one side real, the other None -- never a match


def served_engine_name(health):
    """The served run's engine version string out of a /health dict, or
    "an older engine" when no "engine" key was ever recorded -- the one
    display fallback shared by every caller that names a running
    daemon's engine (cli.py's ENGINE_CHANGED line, mapllm.py's refusal
    note, this module's own --status line)."""
    return (health.get("engine") or {}).get("engine") or "an older engine"


# The identity child's own bound -- a named module constant, not a bare
# literal, so a pin can assert the actual subprocess.run call carries
# EXACTLY this value rather than trusting the default silently.
_IDENTITY_CHILD_TIMEOUT_S = 10.0


def _installed_engine_identity(runner=None, timeout_s=_IDENTITY_CHILD_TIMEOUT_S,
                               platform=None):
    """Runs `python -m ambitgraph identity` (python_child's own argv/env
    pair -- the same child-spawn shape orchestrate.build_screen's own
    spawn uses) and parses its one JSON line into the same shape
    engine_stamp() produces: {"engine": str, "engine_fingerprint": str |
    None}. Returns None on ANY failure -- non-zero exit, a timeout, a
    body that is not valid JSON or not a dict -- never raises, so a
    caller can fail closed (treat the running daemon as ENGINE_CHANGED)
    with no try/except of its own. `runner` replaces subprocess.run for
    tests, the same injection point build_screen's own spawn is driven
    through, so no test in this module ever starts a real child.
    `platform` is injectable for the same reason spawn_detached's is: on
    win32 the child is spawned with CREATE_NO_WINDOW, because the
    scheduled ticks run under pythonw and a child without that flag is
    given a console of its own -- a window on the user's screen -- and
    injecting the name lets that branch be exercised anywhere."""
    argv, env = orch.python_child("ambitgraph", ["identity"])
    run = runner if runner is not None else subprocess.run
    platform = sys.platform if platform is None else platform
    kwargs = dict(cwd=None, env=env, capture_output=True, text=True,
                  encoding="utf-8", errors="replace", timeout=timeout_s)
    if platform == "win32":
        # NO CONSOLE FOR THIS CHILD. The scheduled ticks run this module
        # under pythonw, which has no console of its own, so a child
        # spawned without this flag is GIVEN a new one and a black window
        # opens on the user's screen for as long as the child lives.
        # The literal is the fallback for the same reason spawn_detached
        # uses one: `platform` is injectable, so this branch is exercised
        # on machines whose own subprocess module never defines the name.
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW",
                                          0x08000000)
    try:
        proc = run(argv, **kwargs)
    except (subprocess.TimeoutExpired, OSError):
        return None
    if proc.returncode != 0:
        return None
    try:
        # The contract is ONE line on stdout; take the last in case a
        # warning or blank line ever precedes it.
        last_line = proc.stdout.strip().splitlines()[-1]
        data = json.loads(last_line)
    except (json.JSONDecodeError, IndexError):
        return None
    return data if isinstance(data, dict) else None


def _confirm_identity(out_dir, repo, reader, prober, is_alive, probe_timeout_s):
    """THE ONE plain-/health identity check: is there a recorded server,
    is its pid alive, does a PLAIN /health (liveness only, no `?fresh=1`,
    no rescan) confirm it names `repo`, and does that same answer's own
    "pid" match the file's pid (a live pid the file names may not be the
    SAME process /health is now answering for -- pid reuse)? Shared by
    reattach()/status()/stop()/already_running() so none of them can
    drift into a different idea of 'is this ours'. Returns
    (info, health, reason):
      - fully confirmed -> (the serve-file dict, health, None)
      - absent -> (None, None, None)
      - stale (removed as a side effect, via srv.remove_serve_file, PID-
        GUARDED so a concurrent writer's own, unrelated record for a
        DIFFERENT pid is never touched by this removal) ->
        (None, None, reason)
      - alive, confirmed OURS, but the record predates
        this version's stop token -- this is REAL EVIDENCE of a live map,
        never absence, so it is NOT stale: (info, health, _WHY_NO_TOKEN),
        with `health` not None (the one case a caller must check `reason`
        for even when `health` is present).
    `info` (never just `port`) is returned so a caller that needs the
    pid/port/token it just confirmed against (stop()) reads them from the
    SAME record this check itself used. The token check runs LAST, after
    every liveness/identity check has already passed: a tokenless
    record is removed only on the SAME evidence any other record would be
    (dead pid, unreachable, wrong repo, pid mismatch), never on its
    contents alone."""
    info = reader(out_dir)
    if info is None:
        return None, None, None

    pid = info.get("pid")
    if not is_alive(pid):
        srv.remove_serve_file(out_dir, pid)
        return None, None, _WHY_DEAD_PID

    health = prober(info.get("port"), probe_timeout_s)  # PLAIN -- no fresh=True here, ever
    if health is None:
        srv.remove_serve_file(out_dir, pid)
        return None, None, _WHY_UNREACHABLE

    if health.get("repo") != repo:
        srv.remove_serve_file(out_dir, pid)
        return None, None, _WHY_WRONG_REPO

    if health.get("pid") != pid:
        srv.remove_serve_file(out_dir, pid)
        return None, None, _WHY_PID_MISMATCH

    if not info.get("token"):
        # alive, confirmed ours, but a pre-token record (written by a
        # build before this release's stop mechanism existed) -- KEPT
        # (never removed: this is real evidence of a live map, not
        # absence), reported distinctly so a caller can disclose that
        # --stop on it will be a hard stop rather than discovering that
        # as a surprise the first time someone tries.
        return info, health, _WHY_NO_TOKEN

    return info, health, None


def already_running(out_dir, repo, reader=None, prober=None, pid_checker=None,
                     probe_timeout_s=5.0, identity_runner=None):
    """A THIN identity check -- _confirm_identity with its defaults
    resolved, exposed publicly for callers that need to know 'is a server
    for this repo already up' WITHOUT the fresh probe reattach() makes.
    Used by cmd_map's --foreground path (which must refuse rather than
    force a rescan just to decide) and by launch()'s own DaemonDied
    recovery (a second, concurrent launcher may have already gotten a
    server up for this repo by the time this one's own child died).
    Returns (info, health, reason, installed) -- the first three the
    exact shape _confirm_identity itself returns, EXCEPT that a fully
    confirmed record (reason None or _WHY_NO_TOKEN) is re-checked one
    step further: the engine-identity comparison, ENGINE_CHANGED
    overriding whatever reason _confirm_identity returned, when the
    running daemon's own engine stamp (health["engine"]) does not match
    what `ambit identity` (this same install, run as a lock-free child,
    ONLY reached when a live record was actually found -- a fresh start
    pays nothing) reports right now. A child that fails or answers with
    no parseable line is ENGINE_UNREADABLE, fail closed: an identity this
    process cannot confirm is never silently trusted. `installed` is that
    same identity dict (or None, when never checked or unreadable) --
    returned so a caller reporting ENGINE_CHANGED can name the NEW
    version without a second, redundant child spawn of its own."""
    reader = reader if reader is not None else read_serve_file
    prober = prober if prober is not None else probe_health
    is_alive = pid_checker if pid_checker is not None else pid_alive
    info, health, reason = _confirm_identity(out_dir, repo, reader, prober,
                                              is_alive, probe_timeout_s)
    installed = None
    if health is not None:
        installed = _installed_engine_identity(runner=identity_runner)
        if installed is None:
            reason = ENGINE_UNREADABLE
        elif not _engines_match(health.get("engine"), installed):
            reason = ENGINE_CHANGED
    return info, health, reason, installed


def reattach(out_dir, repo, reader=None, prober=None, pid_checker=None,
             probe_timeout_s=5.0, fresh_timeout_s=None):
    """Look for an already-running server for `repo` and confirm it is
    alive and ours. Returns (port, health, reason):
      - found, alive, confirmed, tree current -> (port, health_dict, None)
      - found, alive, confirmed, tree current, but a PRE-TOKEN record
        -> (port, health_dict, daemon._WHY_NO_TOKEN) -- re-attaches
        exactly as the fully-confirmed case does; the reason is carried
        through purely so a caller can disclose the stop-mechanism gap.
      - found, alive, confirmed, tree STILL BEING RE-READ (the fresh probe
        timed out after identity already passed) -> (port,
        plain_health_dict, daemon._RESCANNING) -- the file is KEPT, never
        removed; `health` here is the PLAIN identity probe's own answer
        (the last-served fingerprint), since the fresh one never came
        back in time.
      - no serve file at all -> (None, None, None) -- absent, not stale
      - a STALE record (dead pid / plain /health refused or unreachable /
        /health naming another repo / a pid mismatch) -- removed, and
        (None, None, reason) is returned.

    A fresh probe that times out AFTER identity has already passed proves
    only that the server is still mid-rescan -- it is emphatically NOT
    evidence of absence, so the record is never removed for it (the one
    and only class of /health failure this function does not treat as
    staleness).

    `fresh_timeout_s`, when omitted, is never a bare literal: it falls
    back to the SAME budget launch() computes for
    itself (orch.ENGINE_BUDGET_SECONDS + 30) -- the scan MapState.
    ensure_fresh runs synchronously inside that one request and can
    legitimately take as long as the engine's own budget allows, so a
    fixed short timeout here would misreport a live, still-scanning
    server as merely rescanning-forever. launch() always threads its own
    resolved budget explicitly; this default exists for any other caller
    of reattach() (e.g. a future --status-like use) that never computed
    one of its own."""
    reader = reader if reader is not None else read_serve_file
    prober = prober if prober is not None else probe_health
    is_alive = pid_checker if pid_checker is not None else pid_alive
    fresh_timeout_s = (fresh_timeout_s if fresh_timeout_s is not None
                       else orch.ENGINE_BUDGET_SECONDS + 30)

    info, health, reason = _confirm_identity(out_dir, repo, reader, prober, is_alive,
                                              probe_timeout_s)
    if health is None:
        return None, health, reason  # absent, or already removed as stale

    no_token = (reason == _WHY_NO_TOKEN)
    port = info.get("port")
    fresh_health = prober(port, fresh_timeout_s, fresh=True)
    if fresh_health is None:
        return port, health, _RESCANNING  # KEEP the file -- not evidence of absence

    return port, fresh_health, (_WHY_NO_TOKEN if no_token else None)


# ---------------------------------------------------------------------------
# 8. --stop / --status
# ---------------------------------------------------------------------------


def _real_kill(pid):
    """The FALLBACK stop signal ONLY: POSIX SIGTERM; on Windows,
    os.kill(pid, signal.SIGTERM) maps to TerminateProcess, which needs no
    console at all (unlike a CTRL_BREAK_EVENT signal, which this module
    never sends -- GenerateConsoleCtrlEvent only reaches a process group
    sharing the CALLER's own console, and a detached child has none, so
    that call could never reach it). Used only after the server answered
    plain /health but its port did not close within stop()'s own budget --
    never the first thing stop() tries."""
    import signal
    os.kill(int(pid), signal.SIGTERM)


# The /stop POST's own bound -- named for the same reason
# _IDENTITY_CHILD_TIMEOUT_S is: so a pin can assert the actual request
# carries this exact value.
_STOP_POST_TIMEOUT_S = 5.0


def stop(out_dir, repo, poster=None, prober=None, killer=None, clock=None,
         pid_checker=None, reader=None, wait_budget_s=5.0, poll_interval_s=0.1,
         post_timeout_s=_STOP_POST_TIMEOUT_S):
    """`ambit map <repo> --stop`. Identity first (plain /health + pid
    match): no serve file, or it does not describe a live server that is
    ours -> (0, reg.DAEMON_NOT_RUNNING); any stale file found along the
    way is removed (stopping something already gone is not an error --
    "a stop of nothing" stays exit 0, not 1: 1 is --status's own "not
    running" code, never this function's).

    A record that is alive and confirmed ours but
    carries NO token (a pre-token build) skips the POST entirely -- it
    cannot be authenticated -- and goes straight to the same disclosed
    FALLBACK signal the timed-out-close path below uses, with
    reg.DAEMON_UNSTOPPABLE_RECORD prepended so the hard stop is never a
    surprise.

    Otherwise POSTs http://127.0.0.1:<port>/stop with the file's own
    token, ALWAYS before any signal:
      - the token was refused (403) -> (1, reg.DAEMON_STOP_REFUSED) --
        reported, never retried, nothing removed (the record may still be
        valid; this function does not know why the token mismatched).
      - the port closes within `wait_budget_s` (polled with a PLAIN
        probe) -> the file is removed, (0, reg.DAEMON_STOPPED).
      - the server answered the POST but its port never closed in time ->
        FALLBACK: a process signal (`killer`, default _real_kill --
        SIGTERM / TerminateProcess), wrapped in try/except OSError so a
        signal call is never what crashes this program, then the file is
        removed and (0, reg.DAEMON_STOP_FORCED) -- forced, but still a
        completed stop.

    The file is removed ONLY after the port closed or the forced kill --
    never on the 403 path, never before the POST is even attempted. Every
    removal goes through srv.remove_serve_file(out_dir,
    pid) with the PID THIS CHECK JUST CONFIRMED -- never a blind unlink of
    whatever file happens to be present, so a second, unrelated run's own
    still-live record (written after this one's identity check ran) is
    never touched by this function's cleanup.

    Exit 2 is reserved for THIS COMMAND'S OWN failure: any exception
    raised anywhere in the body above (an injected prober that raises
    rather than returning None, or any other unexpected error) is caught
    HERE, once, and reported as reg.DAEMON_STOP_FAILED -- one plain line,
    never a traceback. A corrupt/unreadable serve file is NOT this case
    (read_serve_file is fail-closed and never raises; that reads as
    absent, exit 0, 'nothing to stop')."""
    try:
        return _stop_impl(out_dir, repo, poster, prober, killer, clock, pid_checker,
                           reader, wait_budget_s, poll_interval_s, post_timeout_s)
    except Exception as e:
        return 2, reg.DAEMON_STOP_FAILED.format(reason=str(e))


def _stop_impl(out_dir, repo, poster, prober, killer, clock, pid_checker, reader,
                wait_budget_s, poll_interval_s, post_timeout_s):
    reader = reader if reader is not None else read_serve_file
    prober = prober if prober is not None else probe_health
    is_alive = pid_checker if pid_checker is not None else pid_alive
    clock = clock if clock is not None else _DEFAULT_CLOCK
    poster = poster if poster is not None else _http_post_stop

    info, health, reason = _confirm_identity(out_dir, repo, reader, prober, is_alive, 5.0)
    if health is None:
        return 0, reg.DAEMON_NOT_RUNNING

    port = info.get("port")
    pid = info.get("pid")
    token = info.get("token")
    url = "http://127.0.0.1:{0}/".format(port)

    if reason == _WHY_NO_TOKEN:
        # cannot authenticate a clean POST /stop against a pre-token
        # record -- skip straight to the disclosed forced stop; the
        # poster is never called.
        send = killer if killer is not None else _real_kill
        try:
            send(pid)
        except OSError:
            pass  # never a traceback from a signal call
        srv.remove_serve_file(out_dir, pid)
        return 0, reg.DAEMON_UNSTOPPABLE_RECORD.format(url=url) + "\n" + reg.DAEMON_STOP_FORCED

    status_code = poster(port, token, post_timeout_s)
    if status_code == 403:
        return 1, reg.DAEMON_STOP_REFUSED.format(url=url)

    deadline = clock.now() + wait_budget_s
    closed = False
    while clock.now() < deadline:
        if prober(port, 0.5) is None:  # PLAIN -- a liveness poll, never fresh
            closed = True
            break
        clock.sleep(poll_interval_s)

    if closed:
        srv.remove_serve_file(out_dir, pid)
        return 0, reg.DAEMON_STOPPED.format(url=url)

    send = killer if killer is not None else _real_kill
    try:
        send(pid)
    except OSError:
        pass  # never a traceback from a signal call
    srv.remove_serve_file(out_dir, pid)
    return 0, reg.DAEMON_STOP_FORCED


def status(out_dir, repo, reader=None, prober=None, pid_checker=None):
    """`ambit map <repo> --status`: one line, cheap -- ONE plain /health
    probe (never `fresh=True` -- --status is liveness only, never a
    rescan, so its own fingerprint/age report whatever the server last
    served); spawns nothing. Returns (exit_code, message):
      - a live, matching server (identity confirmed exactly as stop()'s
        own: pid alive AND plain /health names this repo AND health's own
        "pid" matches the file's) -> (0, reg.DAEMON_STATUS /
        reg.DAEMON_STATUS_IDLE), with reg.DAEMON_DAMAGED prepended as its
        own FIRST line when health["damaged"] is truthy, and
        reg.DAEMON_UNSTOPPABLE_RECORD prepended when the
        record is alive but predates this version's stop token -- still
        exit 0 (it IS running), just disclosed as a hard-stop-only record.
      - no record at all, OR a stale one (dead pid, plain probe refused
        or unreachable, another repo, a pid mismatch, a pre-token record)
        -> (1, reg.DAEMON_NOT_RUNNING) -- a stale record is REMOVED here
        exactly as it would be by stop() (the same file is never trusted
        twice by any command in this module).
      - THIS COMMAND'S OWN failure (any exception anywhere above, e.g. an
        injected prober that raises rather than returning None) -> (2,
        reg.DAEMON_STATUS_FAILED), caught once, here -- one plain line,
        never a traceback. A corrupt/unreadable serve file is NOT this
        case (read_serve_file is fail-closed and never raises; that is
        exit 1, not running, not a failure)."""
    try:
        return _status_impl(out_dir, repo, reader, prober, pid_checker)
    except Exception as e:
        return 2, reg.DAEMON_STATUS_FAILED.format(reason=str(e))


def _status_impl(out_dir, repo, reader, prober, pid_checker):
    reader = reader if reader is not None else read_serve_file
    prober = prober if prober is not None else probe_health
    is_alive = pid_checker if pid_checker is not None else pid_alive

    info, health, reason = _confirm_identity(out_dir, repo, reader, prober,
                                              is_alive, 5.0)
    if health is None:
        return 1, reg.DAEMON_NOT_RUNNING
    url = "http://127.0.0.1:{0}/".format(info.get("port"))
    idle_minutes = health.get("idle_minutes")
    # The served run's OWN engine, read verbatim off health["engine"] --
    # --status never compares it against the installed engine (that
    # comparison, and its cost, belongs to already_running() alone); this
    # is pure disclosure of what IS running. A daemon started before the
    # engine stamp existed (no "engine" key in its /health at all) names
    # itself "an older engine", the same fallback text the ENGINE_CHANGED
    # line uses, rather than a blank or a raw None. The fingerprint is
    # shown at twelve hex chars -- enough to eyeball a match, short
    # enough for one line.
    engine_version = served_engine_name(health)
    engine_fp = (health.get("engine") or {}).get("engine_fingerprint")
    engine_fp_short = engine_fp[:12] if engine_fp else "no fingerprint"
    # a span of zero OR LESS means the map never ends itself, so the line
    # that offers a countdown is the wrong one for both -- and a negative
    # number of minutes is never printed at a reader. The same decider the
    # startup line reads, so the two cannot drift apart on what zero means
    if not ends_by_itself(idle_minutes):
        line = reg.DAEMON_STATUS.format(pid=info.get("pid"), url=url,
                                         fingerprint=health.get("fingerprint"),
                                         engine=engine_version,
                                         engine_fingerprint=engine_fp_short)
    else:
        line = reg.DAEMON_STATUS_IDLE.format(pid=info.get("pid"), url=url,
                                              age=health.get("last_request_age_s"),
                                              idle_minutes=idle_minutes,
                                              minute_word=reg.count_word(
                                                  idle_minutes, "minute", "minutes"),
                                              fingerprint=health.get("fingerprint"),
                                              engine=engine_version,
                                              engine_fingerprint=engine_fp_short)
    if reason == _WHY_NO_TOKEN:
        line = reg.DAEMON_UNSTOPPABLE_RECORD.format(url=url) + "\n" + line
    if health.get("damaged"):
        line = reg.DAEMON_DAMAGED.format(reason=health["damaged"]) + "\n" + line
    return 0, line


# ---------------------------------------------------------------------------
# 9. launch -- re-attach, spawn, wait and report, one pure orchestration
# ---------------------------------------------------------------------------


def launch(args, out_dir, repo, idle_minutes, budget_s=None,
           reader=None, prober=None, pid_checker=None, spawner=None,
           child_alive=None, clock=None, platform=None, sys_executable=None,
           poll_interval_s=0.2, cmd=None, cmd_name="map"):
    """Re-attach, spawn, wait and report, a pure orchestration over injectable
    side effects. `out_dir`/`repo` are ALREADY RESOLVED (the same values
    orch.plan() would compute from args.repo/args.out) -- this function
    never re-derives them, so it matches exactly what the spawned child
    will itself record in its own serve file. `args.repo` (as the caller
    TYPED it, not resolved) fills reg.DAEMON_OPEN's {repo} as typed_word
    writes it for the shell of `platform` -- this function never puts a
    path of its own in its place.

    `cmd`, when given, is the exact words reg.DAEMON_OPEN's stop
    instruction names ahead of the caller's own repo argument -- cli.py's
    own cmd_map computes it once PER PATH (its two exclusive branches:
    the default launcher path, which reaches here, and the --foreground
    already-running refusal, which prints reg.DAEMON_ALREADY_RUNNING
    instead and never calls this function at all) from this module's own
    invocation_form() plus the literal " map", and passes it through.
    `cmd=None` (the default) is resolved HERE the same way, from THIS
    process's own argv0/executable -- so a caller that leaves `cmd` out
    still gets a real, typeable stop instruction rather than a KeyError.

    `cmd_name` is threaded to child_argv() unchanged (see its own
    docstring), and used to resolve `cmd` itself when the caller leaves
    it None -- "map" (the default) or "mapllm". A caller that passes
    `cmd` explicitly (cmd_map does) never reaches that resolution.

    Returns (exit_code, lines_to_print, url_to_open_or_None). cmd_map is a
    thin caller: print each line, then orch.open_browser(url, not
    args.no_open) when url is not None."""
    lines = []

    # `budget` is computed HERE, before reattach() is
    # ever called, and threaded into it as `fresh_timeout_s` -- the SAME
    # budget this function later gives wait_for_server's own first-start
    # probe. No bare timeout literal anywhere in this module: a re-attach's
    # fresh probe can legitimately take as long as a fresh scan can.
    budget = budget_s if budget_s is not None else (orch.ENGINE_BUDGET_SECONDS + 30)

    port, health, reason = reattach(out_dir, repo, reader=reader, prober=prober,
                                     pid_checker=pid_checker, fresh_timeout_s=budget)
    if health is not None:
        url = "http://127.0.0.1:{0}/".format(port)
        if health.get("damaged"):
            lines.append(reg.DAEMON_DAMAGED.format(reason=health["damaged"]))
        if reason == _RESCANNING:
            # the re-attach outcome for a map still re-reading its tree
            # carries its URL too -- formatted here from the record's own
            # bound port, exactly like every other outcome line.
            lines.append(reg.DAEMON_RESCANNING.format(url=url))
        else:
            if reason == _WHY_NO_TOKEN:
                lines.append(reg.DAEMON_UNSTOPPABLE_RECORD.format(url=url))
            lines.append(reg.DAEMON_REATTACH.format(url=url))
        return 0, lines, url
    # A stale record (`reason` not None here) was already removed,
    # silently, by reattach()'s own identity check above -- nothing about
    # it is ever printed; the launch below proceeds exactly as a fresh
    # start would.

    # The out dir must exist before the log file can be opened for the
    # spawn below -- self-sufficient rather than trusting a caller to have
    # prepared it (orch.plan() does the same mkdir for the SAME reason,
    # exist_ok=True so a directory another `ambit map` already created is
    # never an error).
    Path(out_dir).mkdir(parents=True, exist_ok=True)

    sys_executable = sys_executable if sys_executable is not None else sys.executable
    # requested_port stays exactly what the caller gave (None when not
    # given -- the default; 0 for "let the OS pick"; or a specific
    # port) -- never coerced to orch.DEFAULT_PORT here, so the
    # DAEMON_PORT_TAKEN comparison below can tell "not given" apart from
    # "given, and it was DEFAULT_PORT".
    requested_port = getattr(args, "port", None)
    argv, env = child_argv(sys_executable, args, requested_port, idle_minutes,
                            cmd_name=cmd_name)
    log_path = log_path_for(out_dir)

    spawned = {}
    pid = spawn_detached(argv, log_path, platform=platform, popen=spawner, env=env,
                          on_spawned=lambda proc: spawned.setdefault("proc", proc))
    proc_handle = spawned.get("proc")

    def _default_child_alive():
        if proc_handle is not None and hasattr(proc_handle, "poll"):
            return proc_handle.poll() is None
        return pid_checker(pid) if pid_checker is not None else pid_alive(pid)

    alive_check = child_alive if child_alive is not None else _default_child_alive

    # `budget` was already computed above, before reattach() ever ran,
    # and is reused here verbatim for the first-start probe's own budget.
    try:
        bound_port, health = wait_for_server(
            out_dir, repo, budget, prober=prober, reader=reader, clock=clock,
            child_alive=alive_check, log_path=log_path,
            file_poll_interval_s=poll_interval_s)
    except DaemonDied as died:
        # Two launchers at once: by the time THIS one's child died, a
        # CONCURRENT launcher may have already gotten a server for this
        # repo up (it may even be the same detached process, if the death
        # this saw was a false read mid-exit) -- re-read and re-probe once
        # before reporting failure.
        info2, health2, _r2, _installed2 = already_running(
            out_dir, repo, reader=reader, prober=prober, pid_checker=pid_checker)
        if health2 is not None:
            url2 = "http://127.0.0.1:{0}/".format(info2.get("port"))
            if health2.get("damaged"):
                lines.append(reg.DAEMON_DAMAGED.format(reason=health2["damaged"]))
            lines.append(reg.DAEMON_REATTACH.format(url=url2))
            return 0, lines, url2
        code = proc_handle.poll() if (proc_handle is not None and hasattr(proc_handle, "poll")) else None
        lines.append(reg.DAEMON_DIED.format(code=code if code is not None else "unknown"))
        lines.append(died.log_tail)
        return 2, lines, None
    except DaemonTimeout as timeout:
        if timeout.port is not None:
            url2 = "http://127.0.0.1:{0}/".format(timeout.port)
            lines.append(reg.DAEMON_UNCONFIRMED.format(url=url2))
            return 0, lines, url2
        # the serve file itself never appeared at all --
        # nothing is known to be running, so this is NOT DAEMON_DIED (that
        # line means "a child existed and we know how it ended"; here
        # there is no exit code, honest or otherwise). DAEMON_NO_START is
        # the distinct, honest line for a genuinely absent server.
        lines.append(reg.DAEMON_NO_START)
        lines.append(_tail_of_log(log_path))
        return 2, lines, None

    # requested_port is None ("not given", the default): the child
    # tried DEFAULT_PORT first and fell back only on a bind failure --
    # DAEMON_PORT_TAKEN(port=DEFAULT_PORT) fires only if it actually had
    # to fall back. requested_port == 0 ("OS, pick one") never fires this
    # -- the bound port always differs from the literal 0, and that is the
    # normal outcome the caller asked for, never "busy". A SPECIFIC
    # requested port that the child could not get fires with that exact
    # port named.
    if requested_port is None:
        if bound_port != orch.DEFAULT_PORT:
            lines.append(reg.DAEMON_PORT_TAKEN.format(port=orch.DEFAULT_PORT, bound=bound_port))
    elif requested_port != 0 and bound_port != requested_port:
        lines.append(reg.DAEMON_PORT_TAKEN.format(port=requested_port, bound=bound_port))

    url = "http://127.0.0.1:{0}/".format(bound_port)
    if health.get("damaged"):
        lines.append(reg.DAEMON_DAMAGED.format(reason=health["damaged"]))
    if cmd is None:
        cmd = invocation_form() + " " + cmd_name
    lines.append(open_line(url=url, repo=typed_word(args.repo, platform), cmd=cmd,
                           minutes=idle_minutes, out=out_segment(args, platform)))
    return 0, lines, url


# The characters each Windows shell reads specially, and the word printed in
# place of a path no quoting can carry. Copied by value from
# ambitgraph/shell_word.py's CMD_SPECIAL, POWERSHELL_SPECIAL,
# LIVE_IN_DOUBLE_QUOTES and PLACEHOLDER, whose comments say what each holds.
_CMD_SPECIAL = frozenset("&|<>^()%!;,")
_POWERSHELL_SPECIAL = frozenset("'\u2018\u2019\u201a\u201b#@{}")
_LIVE_IN_DOUBLE_QUOTES = frozenset('%$`"\u201c\u201d\u201e\r\n')
_PLACEHOLDER = "<folder>"


def typed_word(value, platform=None) -> str:
    """Return a path the caller typed, written as one word for the shell of
    `platform`, so a printed command that carries it passes it as one argument
    and runs nothing else; on Windows, where that shell may be cmd.exe or
    PowerShell, a path no quoting keeps literal in both is written as
    _PLACEHOLDER, for the person to type. The same rule as
    ambitgraph/shell_word.py's shell_word, copied by value because this
    package imports nothing from ambitgraph.
    Logic: off Windows, the standard library's shlex.quote. On Windows,
    _PLACEHOLDER when the path holds a _LIVE_IN_DOUBLE_QUOTES character; the
    path unchanged when it holds no white space and no _CMD_SPECIAL or
    _POWERSHELL_SPECIAL character; otherwise wrapped in double quotes, with
    the backslashes that end it doubled, since the Windows argument parser
    reads backslashes just before a quote as escapes.

    @param value: the path as the caller typed it (str or Path)
    @param platform: a sys.platform value, this machine's when None; "win32"
                     selects the Windows rule (str or None)
    @return: the path as one shell word, or _PLACEHOLDER (str)
    """
    value = str(value)
    if (sys.platform if platform is None else platform) != "win32":
        return shlex.quote(value)
    if any(ch in _LIVE_IN_DOUBLE_QUOTES for ch in value):
        return _PLACEHOLDER
    if value and not any(ch.isspace() or ch in _CMD_SPECIAL
                         or ch in _POWERSHELL_SPECIAL for ch in value):
        return value
    body = value.rstrip("\\")
    return '"' + body + "\\" * (2 * (len(value) - len(body))) + '"'


def out_segment(args, platform=None) -> str:
    """Return the " --out <as typed>" part of a printed stop command, or ""
    when the caller gave no --out. The map's state file lives under that
    folder, so a stop command without it looks in the default folder and
    finds no map. The --out is written by typed_word for `platform`."""
    typed_out = getattr(args, "out", None)
    return " --out " + typed_word(typed_out, platform) if typed_out else ""
