"""tests/test_map_idle_zero.py -- pins that `--idle-minutes 0` ("0 = never",
ambitgraph/cli.py's own --idle-minutes help) survives ambit_map/daemon.py's
child_argv() into the detached child's own argv, and that the child's own
parser (ambitgraph.cli.build_parser) reads that argv tail back as 0, never
falling back to its parser default of 30.

The defect pinned: a child_argv() that appends "--idle-minutes N" only when
`idle_minutes` is truthy silently drops an explicit 0 (falsy), and the
spawned child falls back to its own parser default (30) -- "0 = never" is
then true in the docstring and false in the running child.
"""
import argparse
import threading

from ambit_map import daemon
from ambit_map import cli as map_cli
from ambit_map import serve as srv
from ambitgraph import cli as ambitgraph_cli


def test_child_argv_passes_idle_minutes_zero_explicitly():
    """child_argv(idle_minutes=0) must still carry "--idle-minutes" "0" in
    the returned argv -- the flag is dropped only when omitting it would
    still be equivalent to passing 0, and 0 is not the child's own parser
    default (30)."""
    ns = argparse.Namespace(repo="r", out=None, config=None)
    argv, env = daemon.child_argv("py", ns, 8787, 0)
    assert "--idle-minutes" in argv
    i = argv.index("--idle-minutes")
    assert argv[i + 1] == "0"


def test_child_argv_passes_idle_minutes_thirty_explicitly():
    """The non-zero case: 30 is truthy and reaches the argv whichever way
    the falsy 0 is handled."""
    ns = argparse.Namespace(repo="r", out=None, config=None)
    argv, env = daemon.child_argv("py", ns, 8787, 30)
    assert "--idle-minutes" in argv
    i = argv.index("--idle-minutes")
    assert argv[i + 1] == "30"


def test_child_argv_idle_minutes_zero_survives_the_childs_own_parser():
    """End to end without spawning a server: build the child's own `map`
    parser (ambitgraph.cli.build_parser(), the parser
    `python -P -m ambitgraph map ...` actually runs under), feed it the
    argv tail child_argv() produced, and assert idle_minutes comes back 0
    -- never the child parser's own default of 30. Fails if child_argv()
    drops the flag for a falsy 0, or if the child's own --idle-minutes
    default ever silently diverges from "0 = never" being reachable at
    all."""
    ns = argparse.Namespace(repo="some/repo", out=None, config=None)
    argv, env = daemon.child_argv("py", ns, 8787, 0)
    # argv is [sys_executable, "-P", "-m", "ambitgraph", "map", <repo>, ...] --
    # the child's own parser only ever sees the tail starting at "map".
    tail = argv[4:]
    assert tail[0] == "map"
    parser = ambitgraph_cli.build_parser()
    parsed = parser.parse_args(tail)
    assert parsed.idle_minutes == 0


# ---------------------------------------------------------------------------
# the watchdog's own reading of the number: "idle_minutes <= 0 means never"
# (_start_idle_watchdog's docstring), so a negative span must keep the
# server up exactly as 0 does, rather than shutting it down at the first
# tick because every elapsed time is greater than a negative threshold.
# ---------------------------------------------------------------------------

class _FakeServer:
    """A stand-in for the HTTP server that records a shutdown instead of
    performing one."""

    def __init__(self):
        self.was_shut_down = threading.Event()

    def shutdown(self):
        """Records that the watchdog decided to stop the server."""
        self.was_shut_down.set()


class _IdleState:
    """A stand-in for the served state whose clock is always far past the
    last request, so a watchdog that can fire fires on its first tick."""

    last_request = 0.0

    def _clock(self):
        """A clock reading a very long time after the last request."""
        return 10.0 ** 9


def _shuts_down(idle_minutes):
    """Runs the REAL watchdog against a server that cannot be idle longer,
    and answers whether it shut that server down.

    Steps: start the watchdog on a short interval, wait for a shutdown up
    to a second, stop the thread whatever happened, and report what it
    did. The waiting is bounded, so a watchdog that never fires costs the
    suite one second and no flakiness."""
    server = _FakeServer()
    thread, stop_event = srv._start_idle_watchdog(
        server, _IdleState(), idle_minutes, interval=0.01)
    fired = server.was_shut_down.wait(timeout=1.0)
    stop_event.set()
    thread.join(timeout=2.0)
    return fired


def test_the_watchdog_can_shut_an_idle_server_down():
    """The control for the two pins below: with a positive span, this
    harness really does catch a shutdown, so a "never shut down" result
    below means the watchdog held its fire rather than that the harness
    cannot see it."""
    assert _shuts_down(5) is True


def test_a_zero_span_never_shuts_the_server_down():
    """0 means never, and the server stays up however idle it is."""
    assert _shuts_down(0) is False


def test_a_negative_span_never_shuts_the_server_down():
    """A negative span means never too: every elapsed time is greater than
    a negative threshold, so a watchdog comparing against it without a
    guard would stop the server at its first tick."""
    assert _shuts_down(-5) is False


# ---------------------------------------------------------------------------
# every reader of the number agrees on what a span of zero or less means:
# the watchdog above, the status line a reader is shown, and the help text
# a reader types against.
# ---------------------------------------------------------------------------

def _status_for(idle_minutes):
    """The status line for a live map whose own health reports that span.

    Steps: stand in for the serve file and the health probe so nothing is
    written to disk, call the real status(), and hand back its message."""
    def reader(out_dir):
        """The serve record a live map would have written."""
        return {"pid": 1, "port": 5, "repo": "r", "token": "t"}

    def prober(port, token, fresh=False):
        """The health a live map would answer with."""
        return {"repo": "r", "pid": 1, "last_request_age_s": 3,
                "idle_minutes": idle_minutes, "fingerprint": "abc123"}

    code, message = daemon.status("out", "r", reader=reader, prober=prober,
                                   pid_checker=lambda pid: True)
    assert code == 0, message
    return message


def test_the_status_line_counts_down_only_for_a_real_span():
    """The control: a positive span really does produce the counting-down
    line through this harness."""
    assert "30" in _status_for(30)


def test_the_status_line_never_counts_down_from_a_negative_span():
    """A map started with a negative span never ends itself, so its status
    line must not offer a countdown that will not happen -- and must never
    print a negative number of minutes."""
    message = _status_for(-5)
    assert "-5" not in message
    assert "no timeout" in message


def test_every_idle_minutes_help_text_says_what_the_code_does():
    """The three parsers a reader types against say that zero OR LESS means
    never, which is what the watchdog does."""
    helps = []
    for parser in (ambitgraph_cli.build_parser(), map_cli.build_parser()):
        for action in parser._actions:
            if getattr(action, "dest", "") == "idle_minutes":
                helps.append(action.help or "")
        # the engine CLI carries the flag once per subcommand, so its
        # subparsers are searched too
        for action in parser._actions:
            # only a subcommand action carries choices; every other one
            # answers None, which is not a mapping
            for sub in (getattr(action, "choices", None) or {}).values():
                for inner in getattr(sub, "_actions", ()):
                    if getattr(inner, "dest", "") == "idle_minutes":
                        helps.append(inner.help or "")
    assert len(helps) >= 3, helps
    for text in helps:
        assert "0 or less = never" in text, text
