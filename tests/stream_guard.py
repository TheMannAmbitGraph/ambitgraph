"""Hold every test to the streams it started with: sys.stdout and sys.stderr are the same open
objects after its teardown as before its setup.

A test that replaces a stream and restores it is fine. One that leaves a swapped-in object behind,
or a closed one, is failed at its own teardown with the stream named, in any capture mode, so the
defect shows in its author's run and never as a later test's print dying on a closed stream. The
two hooks at the bottom of this module do the work -- `record` from a tryfirst pytest_runtest_setup,
so it runs before any fixture, and `check` from a trylast pytest_runtest_teardown wrapper, so it
runs after every finalizer, even one that raised -- which no fixture ordering can defeat; a
fixture's place depends on the order a conftest defines it in and on which earlier autouse fixture
pulls monkeypatch ahead of it. A conftest installs them through `install`, which registers this
module as its own plugin, so they sit beside any other module's hooks of the same names and every
session that holds tests to this rule runs this one copy.
"""
import sys

import pytest

#: the rule a failure names, so a reader knows what to fix without opening this file
RULE = "a test leaves sys.stdout and sys.stderr as the open objects it started with"

#: the streams each test started with, by node id, from record() until check() takes them
_RECORDED = {}

#: the name this module is registered under, which the pins look it up by
PLUGIN_NAME = "stream_guard"


def install(config):
    """Register this module as its own pytest plugin, once per session.

    @param config: the session's configuration (pytest.Config)
    """
    # this module's own object, looked up by name, so the module itself is what gets registered
    module = sys.modules[__name__]
    if not config.pluginmanager.is_registered(module):
        config.pluginmanager.register(module, PLUGIN_NAME)


def record(item):
    """Remember the stream objects a test starts with, before any of its fixtures run, never a
    closed one.

    Logic: a stream already closed when the test begins was left so by an earlier test, fixture or
      import; it is put back to the interpreter's own stream before the record is taken, so a poisoned
      stream never becomes what a later check restores, and the test's setup then fails naming it.
    @param item: the test about to be set up (pytest.Item)
    @raises AssertionError: naming each stream that was already closed when the test began
    """
    problems = []
    for name in ("stdout", "stderr"):
        # sys.stdout or sys.stderr, taken as open when it has no `closed` attribute at all
        if getattr(getattr(sys, name), "closed", False):
            # sys.__stdout__ / sys.__stderr__: the streams the interpreter started with
            setattr(sys, name, getattr(sys, "__%s__" % name))
            problems.append("sys.%s was already closed when the test began; the interpreter's own "
                            "stream is put back" % name)
    _RECORDED[item.nodeid] = {"stdout": sys.stdout, "stderr": sys.stderr}
    if problems:
        raise AssertionError("; ".join(problems) + " (%s)" % RULE)


def check(item):
    """Compare the streams with the recorded ones, put the recorded ones back, then fail the test
    when either stream was left changed or closed.

    Logic: the streams go back BEFORE the failure is raised, so one offender is exactly one
      teardown error and never a cascade of later tests printing into a closed stream.
    @param item: the test whose finalizers have all run (pytest.Item)
    @raises AssertionError: naming each stream that was not the recorded object or was closed
    """
    recorded = _RECORDED.pop(item.nodeid, None)
    if recorded is None:
        return
    problems = []
    for name, before in recorded.items():
        after = getattr(sys, name)
        # a closed stream is reported whether or not it is also a different object
        closed = " and it is closed" if getattr(after, "closed", False) else ""
        if after is not before:
            problems.append("sys.%s is not the stream the test started with%s" % (name, closed))
        elif closed:
            problems.append("sys.%s was left closed" % name)
        setattr(sys, name, before)
    if problems:
        raise AssertionError("; ".join(problems) + " (%s)" % RULE)


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item):
    """Record the streams a test starts with, before any of its fixtures run.

    @param item: the test about to be set up (pytest.Item)
    @raises AssertionError: naming each stream that was already closed when the test began
    """
    record(item)


@pytest.hookimpl(wrapper=True, trylast=True)
def pytest_runtest_teardown(item, nextitem):
    """After every finalizer has run, fail the test that left a stream changed or closed, with the
    streams put back first so the next test starts clean.

    Logic: a wrapper, so the check runs even after a finalizer raised; trylast, so it is the
      innermost wrapper and reads the streams before the capture plugin swaps its own out; an error
      in flight stays the test's reported one, carrying the finding as a note and a report section.
    @param item: the test being torn down (pytest.Item)
    @param nextitem: the test that runs next, or None at the end of the session (pytest.Item)
    @return: the inner teardown's result (None)
    @raises AssertionError: naming each stream left changed or closed, when no error is in flight
    """
    try:
        result = yield  # pytest's own teardown, every finalizer included, runs here
    except BaseException as in_flight:  # the error a finalizer raised, on its way to the report
        try:
            check(item)
        except AssertionError as finding:
            in_flight.add_note(str(finding))  # the guard's finding rides on that error
            # also its own report section, which pytest prints even for an error shown without its
            # traceback or notes, such as pytest.fail(..., pytrace=False)
            item.add_report_section("teardown", "stream guard", str(finding))
        raise
    check(item)
    return result
