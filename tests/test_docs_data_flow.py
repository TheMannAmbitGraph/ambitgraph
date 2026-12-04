"""tests/test_docs_data_flow.py -- DATA-FLOW.md's check of a handed-over
repository's own git settings.

Git applies the settings in a repository's .git folder, and some of them name a
program git runs. DATA-FLOW.md gives one command that lists them and says which
of its lines to read. These tests hold the page to that command, then run the
command the page gives against a repository whose settings sit in every place
git reads them from inside the .git folder or point outside it, and check that
the lines the page says to read are every line that carries them.
"""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "DATA-FLOW.md"

# --no-pager is part of the check: listing configuration in a terminal starts
# git's pager, and the folder's own settings can name the program git starts
# as that pager.
GIT_CHECK = "`git --no-pager -C <folder> config --list --show-scope --show-origin`"
LINES_TO_READ = "read the lines that start with `local` or `worktree`"
# Forms that miss settings git still applies, or that start the pager the
# folder's settings name: --local lists the .git/config file alone, an origin
# prefix misses an included file named by an absolute path or by a name git
# prints in quotes, and the listing without --no-pager runs that pager.
MISSING_FORMS = ("config --local --list", "origin starts with `file:.git/`",
                 "`git -C <folder> config")

PROBE_KEY = "probe.value"


def _folded():
    """DATA-FLOW.md on one line, every run of white space made one space.

    @return: the page's text (str)
    """
    return " ".join(DOC.read_text(encoding="utf-8").split())


def test_the_page_gives_the_scope_listing_and_says_which_lines_to_read():
    text = _folded()
    assert GIT_CHECK in text
    assert LINES_TO_READ in text
    for form in MISSING_FORMS:
        assert form not in text, form


def _git(*args):
    """Run git with `args` and hand back what it printed.

    @param args: git's arguments (str)
    @return: standard output (str)
    """
    done = subprocess.run(["git", *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", check=True)
    return done.stdout


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
def test_the_lines_the_page_says_to_read_carry_every_setting_git_applies(tmp_path):
    """One repository sets the probe key in .git/config, in an included file
    whose name holds a non-ASCII letter, in an included file named by an
    absolute path outside the folder, and in .git/config.worktree. The
    command the page gives is run as printed, with <folder> filled in, and
    every line carrying the key must start with `local` or `worktree`."""
    command = re.search(r"`git --no-pager -C <folder> (config [^`]+)`", _folded())
    assert command, "DATA-FLOW.md no longer gives a git config command"
    repo = tmp_path / "repo"
    _git("init", "-q", str(repo))
    dot_git = repo / ".git"
    outside = tmp_path / "outside.cfg"
    (dot_git / "é.cfg").write_text("[probe]\n\tvalue = included\n", encoding="utf-8")
    outside.write_text("[probe]\n\tvalue = absolute\n", encoding="utf-8")
    (dot_git / "config.worktree").write_text("[probe]\n\tvalue = worktree\n",
                                             encoding="utf-8")
    _git("-C", str(repo), "config", PROBE_KEY, "plain")
    _git("-C", str(repo), "config", "--add", "include.path", "é.cfg")
    _git("-C", str(repo), "config", "--add", "include.path", outside.as_posix())
    _git("-C", str(repo), "config", "extensions.worktreeConfig", "true")
    listed = _git("-C", str(repo), *command.group(1).split())
    carrying = [line for line in listed.splitlines()
                if line.endswith((PROBE_KEY + "=plain", PROBE_KEY + "=included",
                                  PROBE_KEY + "=absolute", PROBE_KEY + "=worktree"))]
    assert len(carrying) == 4, listed
    for line in carrying:
        assert line.startswith(("local\t", "worktree\t")), line
