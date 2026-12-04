"""ambitgraph 0.1.0 — the install a friend makes, judged from the stranger's chair.

IN PLAIN WORDS: a friend, on their own laptop, types two
commands — `pip install ambitgraph` and `ambit map <their folder>` — and their
code base opens in a browser. These tests are that sentence split into the
things that have to be true for it, and the test names alone state the
whole list.

ASSUMED, NOT CONFIRMED. These are the best guess at what a stranger expects
from those two commands typed on their own terminal. A test that turns out to
expect the wrong thing changes first and the code follows.

WHAT THESE TEST, AND WHY IT IS NOT WHAT THE OTHER SUITES TEST. tests/ also
holds test_map_stranger.py and test_map_w6_stranger.py — those are about a
stranger REPOSITORY (a codebase in a language the product has no pack for).
This file is about a stranger PERSON: a machine with none of this repository's
folders, a clean interpreter, the built artifact, and typed commands.

WHY THEY SKIP WITHOUT A WHEEL. Every one runs against a BUILT ARTIFACT in a
clean virtual environment, because that is the only thing a friend touches. With
no wheel there is nothing to be right or wrong about, so they skip and say what
is missing:

    set AMBIT_CAKE_WHEEL=C:\\...\\ambitgraph-0.1.0-py3-none-any.whl
    python -m pytest tests/test_cake_0_1_0_friends.py -q

The command returning the terminal, and both port cases, all need the
one-command daemon: the map keeps serving in the background and `--stop`
ends it.

`pip install ambitgraph` FROM THE INDEX is deliberately not what these install:
before publication there is nothing on the index, and a test that needs the
artifact published in order to decide whether to publish it is a circle. They
install the exact bytes that would be uploaded. The from-the-index form is one
command typed by a person, and its evidence is a screenshot.

FOUR DEFECTS THESE TESTS ARE SHAPED TO AVOID, because three of them would
produce FALSE GREENS or damage:
  · a busy-port test must not assert the opposite of the command's contract.
    There are two tests, one per contract: the default port falls back quietly,
    a port the friend NAMED is refused loudly.
  · `_ambit` must catch TimeoutExpired, so the carefully worded failure
    message for the most-read test in the file is reachable — otherwise a raw
    traceback shows instead.
  · there is a teardown: once the command returns while the map keeps
    serving, these would otherwise leave one live server per run on the
    machine — the exact thing they exist to prove the product does not do.
  · the "clean" environment is proven clean. `os.environ` must not be inherited
    wholesale and this code base sets PYTHONPATH, so the installed command
    could import the working tree and all of these would judge the SOURCE while
    reporting on the WHEEL.
"""
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

from stranger_helpers import (classify_maps, clean_child_env,
                              list_map_processes, our_folders_on_path)

# The product's own rule for where `--once` writes -- imported, never copied,
# so this file cannot drift from ambit_map/orchestrate.py's actual behaviour.
# Writing outside the scanned repo is CORRECT (a tool
# must never pollute the folder it scans, or its own next scan), so the tests
# that look for the map read this folder rather than the invoked one.
from ambit_map.orchestrate import default_out_dir

WHEEL = os.environ.get("AMBIT_CAKE_WHEEL", "").strip()
REPO_ROOT = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.skipif(
    not WHEEL,
    reason=("no wheel to judge: set AMBIT_CAKE_WHEEL to the built 0.1.0 wheel. "
            "These test the artifact a friend installs, not the source tree."))

DEFAULT_PORT = 8787
COMMAND_RETURNS_WITHIN_SECONDS = 90
SERVE_WAIT_SECONDS = 45


@pytest.fixture(scope="session")
def stranger(tmp_path_factory):
    """A machine that has never seen this repository's folders: a clean
    interpreter, the wheel, and a small code base of the stranger's own.

    IT REFUSES TO JUDGE rather than judging wrongly. If this repository's tree
    is importable in that environment, every result below would be about the
    source and would say it was about the wheel, so the fixture fails loudly
    instead."""
    base = tmp_path_factory.mktemp("stranger")
    venv = base / "venv"
    subprocess.run([sys.executable, "-m", "venv", str(venv)],
                   check=True, capture_output=True, env=clean_child_env())
    py = venv / ("Scripts" if os.name == "nt" else "bin") / \
        ("python.exe" if os.name == "nt" else "python")

    leaks = our_folders_on_path(py, REPO_ROOT)
    assert not leaks, (
        "the 'clean' environment can import our folders, so an install here "
        "would prove nothing about the wheel: %r" % (leaks,))

    subprocess.run([str(py), "-m", "pip", "install", "--quiet",
                    "--disable-pip-version-check", WHEEL],
                   check=True, capture_output=True, text=True,
                   env=clean_child_env())

    their_code = base / "their-project"
    (their_code / "app").mkdir(parents=True)
    (their_code / "app" / "main.py").write_text(
        "import helpers\n\n\ndef start():\n    return helpers.greet()\n",
        encoding="utf-8")
    (their_code / "app" / "helpers.py").write_text(
        "def greet():\n    return 'hello'\n", encoding="utf-8")
    return {"python": py, "bin": py.parent, "repo": their_code, "base": base}


def _ambit(stranger, *args, timeout=COMMAND_RETURNS_WITHIN_SECONDS):
    """Run the installed command the way a friend's shell would.

    THE TIMEOUT IS CAUGHT ON PURPOSE. Left uncaught it raises TimeoutExpired
    and the reader of the most important test in this file gets a traceback
    instead of the sentence explaining what went wrong."""
    exe = stranger["bin"] / ("ambit.exe" if os.name == "nt" else "ambit")
    started = time.monotonic()
    try:
        proc = subprocess.run([str(exe), *args], capture_output=True, text=True,
                              encoding="utf-8", errors="replace",
                              timeout=timeout, env=clean_child_env())
    except subprocess.TimeoutExpired:
        pytest.fail("the command never returned the terminal: `ambit %s` was "
                    "still running after %ds" % (" ".join(args), timeout))
    return proc, time.monotonic() - started


@pytest.fixture
def no_map_of_ours_left_running(stranger):
    """THE AUDIT. Census before, census after, `classify_maps` decides — and a
    map this suite started that is still running is a NAMED FAILURE, never
    silence.

    This is the piece that makes a teardown defect visible rather than silent.
    The teardown can be wrong in some way nobody has thought of; this notices,
    because it does not ask whether the stop was issued, it asks whether a map
    this suite started is still alive.

    IT FAILS THE TEST ON PURPOSE, which is the opposite rule from the teardown
    beside it and the difference is worth stating: a teardown that fails hides
    the result it was protecting, but an audit that stays quiet about a leaked
    server is the whole defect. One must never speak up, the other must.

    IT ONLY EVER ACCUSES THE SUITE'S OWN. `classify_maps` separates a map that
    was already running before the test (another long-running map may be on
    this machine) from one that appeared and belongs to this suite. Killing
    or accusing that one is the failure mode this fixture must not have.
    """
    before = list_map_processes()
    yield
    after = list_map_processes()
    verdict = classify_maps(before, after,
                            str(stranger["base"]), str(stranger["repo"]))
    leftover = verdict.get("ours_leftover") or []
    assert not leftover, (
        "a map of OURS is still running after this test: %s" % (leftover,))


@pytest.fixture
def stop_any_served_map(stranger, no_map_of_ours_left_running):
    """No test in this file leaves a map running on anybody's machine.

    IT REQUESTS THE AUDIT SO THE ORDER IS RIGHT, and the order is the whole
    point: pytest finalises in reverse order of setup, so the audit — set up
    first because it is requested here — is torn down LAST, after the stop has
    had its chance. Wired the other way round the audit would census the
    machine before the stop ran and pass every time, which is the silent
    guard this pair exists to prevent.

    Uses the product's own stop, which is also what a friend would type. Runs
    whether the test passed or failed, and never fails the test itself — a
    teardown that can redden a green run hides the result it was protecting.

    ⚠ THREE THINGS HERE ARE THE WAY THEY ARE BECAUSE A GUARD THAT FAILS
    WITHOUT SAYING SO HIDES A LEAK:

    1. IT READS THE RETURN CODE AND SAYS SO. If `--stop` does not exist, this
       hits argparse and exits 2 — and `subprocess.run` without `check=True`
       does not raise. A teardown that ignored the code would do nothing at
       all while its own docstring promised no test leaves a map running.
       The command returns while the map keeps serving, so a stop that fails
       without saying so leaves a live server, and so does a flag spelled
       differently.
    2. IT DOES NOT CALL `_ambit`. `_ambit`'s timeout path calls `pytest.fail`,
       and `Failed` subclasses BaseException, NOT Exception. So `except
       Exception` would miss exactly the failure this fixture's own code could
       raise, and a hung stop would redden the test. A TEARDOWN
       MUST NOT CALL A HELPER WHOSE JOB IS TO FAIL TESTS. Plain subprocess.run,
       returning a code.
    3. IT NEVER RAISES. Every path returns, including the hang.
    """
    yield
    exe = stranger["bin"] / ("ambit.exe" if os.name == "nt" else "ambit")
    try:
        proc = subprocess.run([str(exe), "map", str(stranger["repo"]), "--stop"],
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=60,
                              env=clean_child_env())
    except subprocess.TimeoutExpired:
        print("\nTEARDOWN: the stop command hung. A map of ours may still be "
              "running; stop it by hand.")
        return
    except OSError as exc:
        print("\nTEARDOWN: could not run the stop command (%s). A map of ours "
              "may still be running." % exc)
        return
    if proc.returncode != 0:
        print("\nTEARDOWN: the stop was NOT accepted (exit %d). A map of ours "
              "may still be running.\n%s"
              % (proc.returncode, (proc.stdout + proc.stderr).strip()[:300]))


def _url_in(text):
    for token in text.replace("\n", " ").split():
        if token.startswith("http://") or token.startswith("https://"):
            return token.rstrip(".,)")
    return None


def _get(url, tries=SERVE_WAIT_SECONDS):
    last = None
    for _ in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                return r.status, r.read().decode("utf-8", "replace")
        except Exception as exc:            # noqa: BLE001 - any failure retries
            last = exc
            time.sleep(1)
    raise AssertionError("nothing served at %s after %ds (%s)" % (url, tries, last))


def _occupy(port):
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", port))
        s.listen(1)
        return s
    except OSError:
        s.close()
        return None


# ------------------------------------------------------------------ the tests

def test_stranger_pip_installs_and_one_command_opens_the_map(stranger):
    """Two commands and their code base is open. This asserts the command
    SUCCEEDS and the map exists; that a browser window appears is a person's
    job with a screenshot, because a scripted run must never open anything on
    anybody's screen."""
    proc, _ = _ambit(stranger, "map", str(stranger["repo"]), "--once", "--no-open")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out_dir = default_out_dir(stranger["repo"])
    assert list(out_dir.rglob("index.html")), \
        "the command reported success and wrote no front door at " + str(out_dir)


def test_the_command_returns_the_terminal_and_the_map_stays_served(
        stranger, stop_any_served_map):
    """THE ONE-COMMAND DAEMON. A friend types one command, gets their prompt
    back, and the map keeps serving. A command that held the terminal for as
    long as the map is up would fail the first half."""
    proc, elapsed = _ambit(stranger, "map", str(stranger["repo"]), "--no-open")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    url = _url_in(proc.stdout)
    assert url, "the command returned but printed no address to open"
    assert _get(url)[0] == 200, \
        "the terminal came back but nothing is being served"


def test_a_busy_default_port_does_not_kill_the_command(
        stranger, stop_any_served_map):
    """The friend typed no port, so a collision is the PRODUCT'S problem: fall
    back to a free one and print where it went. An error here
    reads as "this product does not work".

    On this machine the default is often already held by another
    long-running map, which is the real-world case rather than an obstacle."""
    held = _occupy(DEFAULT_PORT)
    if held is None:
        print("NOTE: port %d was already busy; testing the real-world case "
              "rather than a simulated one." % DEFAULT_PORT)
    try:
        proc, _ = _ambit(stranger, "map", str(stranger["repo"]), "--no-open")
        assert proc.returncode == 0, \
            "a busy default port ended the command:\n" + proc.stdout + proc.stderr
        url = _url_in(proc.stdout)
        assert url, "it fell back to a free port and did not say where"
        assert ":%d" % DEFAULT_PORT not in url, \
            "it claimed the port that was busy"
        assert _get(url)[0] == 200
    finally:
        if held is not None:
            held.close()


def test_a_busy_port_the_friend_named_is_refused_loudly(stranger,
                                                        stop_any_served_map):
    """THE OPPOSITE CONTRACT, and it is opposite on purpose. A friend who NAMED
    a port asked for that port; moving them somewhere else silently is worse
    than failing, because they will look for their map where they asked for it.
    Refuse, name the port, bind nothing.

    IT TAKES THE TEARDOWN EVEN THOUGH IT ASSERTS NOTHING IS BOUND. A passing
    run leaves nothing to stop, but that is beside the point: this test exists
    BECAUSE the product might wrongly bind,
    so on the one day it earns its keep it is also the day it leaves the server
    it caught. A guard that only cleans up when it was not needed is not a
    guard."""
    held = _occupy(0)
    busy = held.getsockname()[1]
    try:
        proc, _ = _ambit(stranger, "map", str(stranger["repo"]),
                         "--port", str(busy), "--no-open")
        assert proc.returncode != 0, \
            "a port the friend named was busy and the command reported success"
        assert str(busy) in (proc.stdout + proc.stderr), \
            "it refused without naming the port it could not have"
    finally:
        held.close()


def test_no_mapper_sentence_on_any_served_page(stranger):
    """The page is a visual mapping of a code base: no age line, no staleness
    warning, no pruning receipt — nothing about the product's own process on
    a page about their code."""
    proc, _ = _ambit(stranger, "map", str(stranger["repo"]), "--once", "--no-open")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out_dir = default_out_dir(stranger["repo"])
    pages = sorted(out_dir.rglob("*.html"))
    assert pages, "no pages to judge, looked under " + str(out_dir)
    offenders = []
    for page in pages:
        text = page.read_text(encoding="utf-8", errors="replace")
        for sentence in ("Code read", "deleted just now", "lib-freshness",
                         "stale-rebuild"):
            if sentence in text:
                offenders.append((page.name, sentence))
    assert not offenders, offenders


