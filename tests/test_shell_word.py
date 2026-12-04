"""A value the product writes into a command it prints is one shell word on
the platform the line is printed for, so a person who pastes the line passes
that value as one argument and runs nothing else. On Windows the line may be
pasted into cmd.exe or into PowerShell, so the word must read the same in
both; a value that no quoting keeps literal in both is printed as <folder>.

ambitgraph/shell_word.py holds the rule; ambit_map/daemon.py's typed_word is
its copy for the map package, which imports nothing from ambitgraph, and the
two must give the same answer for every value on both platforms.
"""
import base64
import json
import ntpath
import shutil
import subprocess
import sys

import pytest

from ambit_map import daemon
from ambitgraph.shell_word import shell_word

POSIX = (
    ("myrepo", "myrepo"),
    ("my repo", "'my repo'"),
    ("/srv/x;id", "'/srv/x;id'"),
    ("/srv/$(id)", "'/srv/$(id)'"),
    ("/srv/my $(id) repo", "'/srv/my $(id) repo'"),
)

WINDOWS = (
    ("C:\\repo", "C:\\repo"),
    (".\\repo\\", ".\\repo\\"),
    ("C:\\my repo", '"C:\\my repo"'),
    (".\\my repo\\", '".\\my repo\\\\"'),
    ("C:\\work\\a&calc", '"C:\\work\\a&calc"'),
    ("x;id", '"x;id"'),
    ("C:\\it's", '"C:\\it\'s"'),
    ("C:\\it\u2019s", '"C:\\it\u2019s"'),
    ("#repo", '"#repo"'),
    ("@repo", '"@repo"'),
    ("{repo}", '"{repo}"'),
)

# cmd.exe expands %NAME% inside double quotes, and PowerShell runs $(...),
# expands $name and reads the backtick and its own quote marks there, so no
# quoting keeps these literal in both.
UNQUOTABLE_ON_WINDOWS = (
    "50%off",
    "C:\\w\\a%OS%b",
    "C:\\w\\a$(Write-Output INJ)b",
    "C:\\w\\a$HOME",
    "C:\\w\\a`$b c",
    "C:\\w\\a\u201d; calc; \u201cb",
    'C:\\w\\a"b',
    "C:\\w\\a\nb",
)

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
ON_WINDOWS = pytest.mark.skipif(sys.platform != "win32",
                                reason="reads a command line the Windows way")
# Values each Windows shell must read back as the one argument printed.
READ_BACK = (".\\my repo\\", "C:\\my repo", "C:\\work\\a&calc", ".\\repo\\",
             "x;id", "C:\\it's", "#repo", "@repo", "{repo}", "C:\\w\\a&b\\")


@pytest.mark.parametrize("value, word", POSIX)
def test_posix_quotes_with_the_standard_library(value, word):
    assert shell_word(value, platform="linux") == word


@pytest.mark.parametrize("value, word", WINDOWS)
def test_windows_double_quotes_white_space_and_shell_characters(value, word):
    assert shell_word(value, platform="win32") == word


@pytest.mark.parametrize("value", UNQUOTABLE_ON_WINDOWS)
def test_windows_prints_a_placeholder_for_a_value_no_quoting_keeps_literal(value):
    assert shell_word(value, platform="win32") == "<folder>"


@pytest.mark.parametrize("value", [v for v, _ in POSIX + WINDOWS]
                         + list(UNQUOTABLE_ON_WINDOWS))
@pytest.mark.parametrize("platform", ["win32", "linux"])
def test_the_map_package_copy_gives_the_same_word(value, platform):
    assert daemon.typed_word(value, platform=platform) == shell_word(
        value, platform=platform)


def _echo_script(tmp_path):
    """Write a script that prints its own arguments as JSON.

    @param tmp_path: the folder to write it in (Path)
    @return: the script's path (Path)
    """
    echo = tmp_path / "echo_argv.py"
    echo.write_text("import json, sys\nprint(json.dumps(sys.argv[1:]))\n",
                    encoding="utf-8")
    return echo


@ON_WINDOWS
@pytest.mark.parametrize("value", READ_BACK)
def test_a_windows_program_reads_the_word_back_as_one_argument(value, tmp_path):
    line = '"{0}" "{1}" {2} --stop'.format(sys.executable, _echo_script(tmp_path),
                                           shell_word(value))
    done = subprocess.run(line, capture_output=True, text=True, timeout=60,
                          creationflags=NO_WINDOW)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == [value, "--stop"]


@ON_WINDOWS
@pytest.mark.parametrize("value", READ_BACK)
def test_cmd_exe_reads_the_printed_line_back_as_one_argument(value, tmp_path):
    line = '"{0}" "{1}" {2} --stop'.format(sys.executable, _echo_script(tmp_path),
                                           shell_word(value))
    done = subprocess.run('cmd.exe /d /s /c "' + line + '"', capture_output=True,
                          text=True, timeout=60, creationflags=NO_WINDOW)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == [value, "--stop"]


@ON_WINDOWS
@pytest.mark.skipif(shutil.which("powershell.exe") is None,
                    reason="needs Windows PowerShell")
@pytest.mark.parametrize("value", READ_BACK)
def test_powershell_reads_the_printed_line_back_as_the_same_path(value, tmp_path):
    # PowerShell passes a word that holds no white space on unquoted, so the
    # doubled backslashes that end it stay doubled -- the same folder still.
    line = '& "{0}" "{1}" {2} --stop'.format(sys.executable, _echo_script(tmp_path),
                                             shell_word(value))
    encoded = base64.b64encode(line.encode("utf-16-le")).decode("ascii")
    done = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive",
                           "-EncodedCommand", encoded], capture_output=True, text=True,
                          timeout=120, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    assert done.returncode == 0, done.stderr
    got = json.loads(done.stdout)
    assert len(got) == 2 and got[1] == "--stop", got
    assert ntpath.normpath(got[0]) == ntpath.normpath(value), got
