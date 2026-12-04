"""Pins for the stream guard: a planted offender is caught at its own teardown and a swap that
restores is not, under every capture mode; the offender is still named when one of its fixtures'
finalizers raises too, even one that fails without a traceback; a stream closed before a test begins
is put back at that test's setup; and this suite's own conftest installs the guard, whose two hooks
carry the priorities that make it hold.

The child-run pins run invented test files (the pair, a teardown-error file, a quiet-failure file, a
poisoned-import file) in a child pytest whose rootdir is a temporary folder with its own conftest,
so neither of the engine's conftests loads (nor the suite lock the root one brings); that conftest installs the guard
the way the engine's does, so the children run the installed code.
The last three read the running session's own plugin manager, so removing the guard's registration,
either hook, or its tryfirst/trylast/wrapper form fails at least one of them.
"""
import io
import pathlib
import re
import subprocess
import sys

import pytest

import stream_guard  # tests/stream_guard.py, on the path because pytest prepends this folder

#: the folder that holds stream_guard.py, which the pair's conftest imports by path
TESTS_DIR = pathlib.Path(__file__).resolve().parent

#: the guard's own module, whose registered hooks the in-process pins look up by file
GUARD_FILE = TESTS_DIR / "stream_guard.py"

PAIR = '''"""Two tests: one leaves a closed capture behind, one swaps and restores."""
import io
import sys


def test_leaves_a_closed_capture_behind(monkeypatch, capsys):
    """The offender's shape: capsys requested and never used, sys.stdout monkeypatched while
    capsys is active -- so monkeypatch restores the capture object capsys has already closed."""
    monkeypatch.setattr(sys, "stdout", io.StringIO())


def test_swaps_and_restores():
    """A swap put back before the test ends leaves the stream as it was."""
    before = sys.stdout
    sys.stdout = io.StringIO()
    sys.stdout = before
'''

CONFTEST = '''"""The pair's own conftest: the stream guard installed as its own plugin, exactly as the
engine's conftest installs it, then an autouse fixture that pulls monkeypatch in early, as the
engine's own conftest does."""
import sys

import pytest

sys.path.insert(0, %r)
import stream_guard


@pytest.hookimpl(specname="pytest_configure")
def pytest_configure_the_stream_guard(config):
    """Install the stream guard as its own plugin for this child session.

    @param config: the session's configuration (pytest.Config)
    """
    stream_guard.install(config)


@pytest.fixture(autouse=True)
def _an_earlier_autouse_fixture_that_needs_monkeypatch(monkeypatch):
    yield
'''


TEARDOWN_ERROR = '''import io
import sys

import pytest


@pytest.fixture
def breaks_at_teardown():
    yield
    raise RuntimeError("an invented finalizer failure")


def test_offender_whose_fixture_teardown_also_fails(monkeypatch, capsys, breaks_at_teardown):
    monkeypatch.setattr(sys, "stdout", io.StringIO())


def test_a_later_test_prints():
    print("a later test prints")
'''

POISONED_IMPORT = '''"""Two tests that print, collected from a module whose import leaves sys.stdout closed."""
import io
import sys

_closed = io.StringIO()
_closed.close()
sys.stdout = _closed


def test_first_after_the_poisoned_import():
    print("the first test prints")


def test_second_after_the_poisoned_import():
    print("the second test prints")
'''

PYTRACE_FALSE = '''import io
import sys

import pytest


@pytest.fixture
def fails_quietly_at_teardown():
    yield
    pytest.fail("an invented finalizer failure", pytrace=False)


def test_offender_whose_fixture_fails_quietly_at_teardown(monkeypatch, capsys, fails_quietly_at_teardown):
    monkeypatch.setattr(sys, "stdout", io.StringIO())


def test_a_later_test_prints():
    print("a later test prints")
'''

#: the capture modes a child runs under, by label, and the pytest arguments that select each
CAPTURE_MODES = {
    "default": [],
    "capture off": ["-s"],
    "sys": ["--capture=sys"],
    "tee-sys": ["--capture=tee-sys"],
    "fd": ["--capture=fd"],
}


def run_child(folder, test_file, test_text, mode):
    """Write one invented test file beside the guard's child conftest and run it in a child pytest.

    @param folder: an empty folder for the test file, its conftest and its ini (Path)
    @param test_file: the test file's name, such as "test_pair.py" (str)
    @param test_text: the test file's source (str)
    @param mode: the capture mode the child runs under, a key of CAPTURE_MODES (str)
    @return: the child's stdout and stderr joined (str)
    """
    (folder / "pytest.ini").write_text("[pytest]\n", encoding="utf-8", newline="\n")
    (folder / "conftest.py").write_text(CONFTEST % str(TESTS_DIR), encoding="utf-8", newline="\n")
    (folder / test_file).write_text(test_text, encoding="utf-8", newline="\n")
    # the child's command line, ending with the arguments that select this capture mode
    command = [sys.executable, "-P", "-m", "pytest", "-p", "no:cacheprovider", "-c", str(folder / "pytest.ini"),
               "--rootdir", str(folder), str(folder / test_file), *CAPTURE_MODES[mode]]
    done = subprocess.run(command, cwd=str(folder), capture_output=True, text=True, timeout=120)
    return done.stdout + done.stderr


def run_in_each_mode(tmp_path_factory, test_file, test_text, modes):
    """Run one invented test file once per capture mode, each in a fresh folder.

    @param tmp_path_factory: pytest's factory for fresh temporary folders (TempPathFactory)
    @param test_file: the test file's name (str)
    @param test_text: the test file's source (str)
    @param modes: the capture modes to run it under, keys of CAPTURE_MODES (iterable of str)
    @return: {mode: the child's output} (dict)
    """
    # one fresh folder per mode, its name made path-safe by turning spaces into hyphens
    return {mode: run_child(tmp_path_factory.mktemp("stream-guard-" + mode.replace(" ", "-")), test_file,
                            test_text, mode)
            for mode in modes}


@pytest.fixture(scope="module")
def pair_runs(tmp_path_factory):
    """The pair's output under every capture mode, run once for every pin in this module.

    @param tmp_path_factory: pytest's factory for fresh temporary folders (TempPathFactory)
    @return: {mode: output} (dict)
    """
    return run_in_each_mode(tmp_path_factory, "test_pair.py", PAIR, CAPTURE_MODES)


@pytest.fixture(scope="module")
def teardown_error_runs(tmp_path_factory):
    """TEARDOWN_ERROR's output under the default capture and under -s.

    @param tmp_path_factory: pytest's factory for fresh temporary folders (TempPathFactory)
    @return: {mode: output} (dict)
    """
    return run_in_each_mode(tmp_path_factory, "test_teardown_error.py", TEARDOWN_ERROR,
                            ["default", "capture off"])


@pytest.fixture(scope="module")
def poisoned_import_runs(tmp_path_factory):
    """POISONED_IMPORT's output under the default capture and under -s.

    @param tmp_path_factory: pytest's factory for fresh temporary folders (TempPathFactory)
    @return: {mode: output} (dict)
    """
    return run_in_each_mode(tmp_path_factory, "test_poisoned_import.py", POISONED_IMPORT,
                            ["default", "capture off"])


@pytest.fixture(scope="module")
def pytrace_false_runs(tmp_path_factory):
    """PYTRACE_FALSE's output under the default capture and under -s.

    @param tmp_path_factory: pytest's factory for fresh temporary folders (TempPathFactory)
    @return: {mode: output} (dict)
    """
    return run_in_each_mode(tmp_path_factory, "test_pytrace_false.py", PYTRACE_FALSE,
                            ["default", "capture off"])


@pytest.mark.parametrize("mode", list(CAPTURE_MODES))
def test_a_test_that_leaves_a_closed_capture_behind_fails_at_its_own_teardown(pair_runs, mode):
    """The offender errors once, at teardown, with the guard's message naming the stream."""
    output = pair_runs[mode]
    assert "1 error" in output, output
    assert "ERROR at teardown of test_leaves_a_closed_capture_behind" in output, output
    assert "sys.stdout is not the stream the test started with and it is closed" in output, output


@pytest.mark.parametrize("mode", list(CAPTURE_MODES))
def test_a_test_that_swaps_and_restores_its_stream_passes(pair_runs, mode):
    """The restoring test passes, and it is not the one the guard names -- it runs after the
    offender in the same session, so this also proves the guard put the stream back."""
    output = pair_runs[mode]
    assert "2 passed" in output, output
    assert "1 error" in output, output
    assert "ERROR at teardown of test_swaps_and_restores" not in output, output


@pytest.mark.parametrize("mode", ["default", "capture off"])
def test_a_leftover_stream_is_named_even_when_a_fixture_finalizer_also_raises(teardown_error_runs, mode):
    """The finalizer's own error stays the offender's reported teardown error and carries the guard's
    finding; the stream is put back, so the later test prints and passes."""
    output = teardown_error_runs[mode]
    assert "2 passed, 1 error" in output, output
    assert "ERROR at teardown of test_offender_whose_fixture_teardown_also_fails" in output, output
    assert "RuntimeError: an invented finalizer failure" in output, output
    assert "sys.stdout is not the stream the test started with and it is closed" in output, output
    assert "FAILED test_teardown_error.py::test_a_later_test_prints" not in output, output
    assert "ERROR at teardown of test_a_later_test_prints" not in output, output


@pytest.mark.parametrize("mode", ["default", "capture off"])
def test_a_leftover_stream_is_named_even_when_a_finalizer_fails_without_a_traceback(pytrace_false_runs, mode):
    """A finalizer that fails through pytest.fail(..., pytrace=False) is reported by its message alone,
    notes included, so the guard's finding reaches the report as a section of its own."""
    output = pytrace_false_runs[mode]
    assert "2 passed, 1 error" in output, output
    assert "ERROR at teardown of test_offender_whose_fixture_fails_quietly_at_teardown" in output, output
    assert "an invented finalizer failure" in output, output
    assert "sys.stdout is not the stream the test started with and it is closed" in output, output
    assert "FAILED test_pytrace_false.py::test_a_later_test_prints" not in output, output
    assert "ERROR at teardown of test_a_later_test_prints" not in output, output


def test_a_stream_closed_before_a_test_begins_is_named_at_its_setup_and_put_back(poisoned_import_runs):
    """Under -s nothing heals a stream an import closed, so the first test's setup names it and puts
    the interpreter's own stream back; that test errors, and the next one prints and passes."""
    output = poisoned_import_runs["capture off"]
    assert "1 passed, 1 error" in output, output
    assert "ERROR at setup of test_first_after_the_poisoned_import" in output, output
    assert "sys.stdout was already closed when the test began" in output, output
    assert "FAILED" not in output, output
    assert "ERROR at setup of test_second_after_the_poisoned_import" not in output, output


def test_the_default_capture_heals_a_stream_an_import_closed_before_any_test(poisoned_import_runs):
    """The capture plugin puts its own streams back after collecting a module, so under the default
    capture the import's closed stream never reaches a test and both pass."""
    output = poisoned_import_runs["default"]
    assert "2 passed" in output, output
    assert "ERROR" not in output, output
    assert "already closed when the test began" not in output, output


def guard_hook(config, hook_name):
    """Find the stream guard's implementation of one hook among the running session's registered ones.

    @param config: the running session's configuration (pytest.Config)
    @param hook_name: the hook's name, such as "pytest_runtest_setup" (str)
    @return: the stream_guard plugin's registered implementation, or None (pluggy.HookImpl)
    """
    plugin = config.pluginmanager.get_plugin(stream_guard.PLUGIN_NAME)
    # a plugin of that name that is not tests/stream_guard.py is not the guard
    if plugin is None or pathlib.Path(plugin.__file__).resolve() != GUARD_FILE:
        return None
    # every implementation the session registered for this hook, built-in plugins and conftests alike
    for implementation in getattr(config.hook, hook_name).get_hookimpls():
        if implementation.plugin is plugin:
            return implementation
    return None


def test_the_suite_records_each_tests_streams_before_its_fixtures_run(request):
    """The stream guard's setup hook is registered tryfirst, and it recorded this test's streams
    before the call began."""
    implementation = guard_hook(request.config, "pytest_runtest_setup")
    assert implementation is not None, "no pytest_runtest_setup is registered from the stream_guard plugin"
    assert implementation.tryfirst, "the stream guard's pytest_runtest_setup is not tryfirst"
    recorded = stream_guard._RECORDED.get(request.node.nodeid)
    assert recorded is not None, "no streams were recorded for this test at its setup"
    assert recorded["stdout"] is sys.stdout and recorded["stderr"] is sys.stderr, recorded


def closed_stream():
    """A text stream that is already closed, the shape an offender leaves behind.

    @return: a closed in-memory text stream (io.StringIO)
    """
    stream = io.StringIO()
    stream.close()
    return stream


class PlantedItem:
    """A stand-in for a pytest item: a node id, and the report sections added to it, kept in order."""

    def __init__(self, nodeid):
        self.nodeid = nodeid
        self.sections = []

    def add_report_section(self, when, key, content):
        """Keep one report section, as pytest's Item.add_report_section does.

        @param when: the phase it belongs to, such as "teardown" (str)
        @param key: the section's name (str)
        @param content: the section's text (str)
        """
        self.sections.append((when, key, content))


def test_the_suite_checks_each_tests_streams_after_every_finalizer_inside_the_capture(request):
    """The stream guard's teardown hook is a trylast wrapper, the innermost teardown wrapper: it runs
    even after a finalizer raised, and before the capture plugin swaps its own streams out."""
    implementation = guard_hook(request.config, "pytest_runtest_teardown")
    assert implementation is not None, "no pytest_runtest_teardown is registered from the stream_guard plugin"
    assert implementation.wrapper, "the stream guard's pytest_runtest_teardown is not a wrapper"
    assert implementation.trylast, "the stream guard's pytest_runtest_teardown is not trylast"
    capture = request.config.pluginmanager.get_plugin("capturemanager")
    # pluggy keeps wrappers innermost first, so a smaller index wraps inside a larger one
    implementations = request.config.hook.pytest_runtest_teardown.get_hookimpls()
    # where the capture plugin's own teardown wrapper sits in that list
    capture_index = next(index for index, other in enumerate(implementations) if other.plugin is capture)
    assert implementations.index(implementation) < capture_index, (
        "the stream guard wraps outside the capture plugin")


def test_the_suite_names_and_restores_a_closed_stream_whether_or_not_a_finalizer_raised(request):
    """Driven by hand on a planted offender, the teardown hook puts sys.stdout back on both paths:
    when every finalizer passed it raises its own error naming the stream, and when a finalizer's
    error is in flight that error stays the one raised and carries the guard's finding as a note and
    as a teardown report section."""
    implementation = guard_hook(request.config, "pytest_runtest_teardown")
    assert implementation is not None, "no pytest_runtest_teardown is registered from the stream_guard plugin"
    finding = "sys.stdout is not the stream the test started with and it is closed"
    original = sys.stdout
    try:
        offender = PlantedItem(request.node.nodeid + "::finalizers-passed")
        stream_guard.record(offender)
        sys.stdout = closed_stream()
        teardown = implementation.function(item=offender, nextitem=None)
        next(teardown)  # runs to the yield, where pytest's own teardown would run
        # the guard's message as a literal, since match= reads its argument as a regular expression
        with pytest.raises(AssertionError, match=re.escape(finding)):
            teardown.send(None)  # the inner teardown returned: the guard checks
        assert sys.stdout is original, "the guard did not put sys.stdout back before its own error"

        offender = PlantedItem(request.node.nodeid + "::finalizer-raised")
        stream_guard.record(offender)
        sys.stdout = closed_stream()
        teardown = implementation.function(item=offender, nextitem=None)
        next(teardown)  # runs to the yield, where pytest's own teardown would run
        with pytest.raises(RuntimeError, match="an invented finalizer failure") as raised:
            teardown.throw(RuntimeError("an invented finalizer failure"))  # a finalizer's error, in flight
        # the notes attached to the raised error; an error with none carries no __notes__ attribute
        notes = getattr(raised.value, "__notes__", [])
        # the guard's finding is one of them
        assert any(finding in note for note in notes), notes
        # and it is the text of a teardown section named "stream guard"
        assert any(when == "teardown" and key == "stream guard" and finding in content
                   for when, key, content in offender.sections), offender.sections
        assert sys.stdout is original, "the guard did not put sys.stdout back under a finalizer's error"
    finally:
        sys.stdout = original
