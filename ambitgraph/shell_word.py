"""How a path is written into a command the product prints, so that a person
who pastes the line into this machine's shell passes the path as one argument
and runs nothing else. On Windows the shell may be cmd.exe or PowerShell, and
a path that no quoting keeps literal in both is written as PLACEHOLDER, for
the person to type. Every printed command that carries a path the user typed
writes that path through shell_word. ambit_map/daemon.py's typed_word is the
same rule for the map package, which imports nothing from this one;
tests/test_shell_word.py holds the two to the same answers.
"""
import shlex
import sys

# The characters cmd.exe treats specially in a command line: it runs, pipes,
# redirects, escapes, groups, splits or expands on each of them.
CMD_SPECIAL = frozenset("&|<>^()%!;,")
# The characters PowerShell reads specially in an unquoted word: quote marks,
# a comment, a splat and a script block.
POWERSHELL_SPECIAL = frozenset("'\u2018\u2019\u201a\u201b#@{}")
# The characters still read inside double quotes: cmd.exe expands %NAME%,
# PowerShell expands $ and reads the backtick and its own double quote marks,
# and cmd.exe ends the command at a line break.
LIVE_IN_DOUBLE_QUOTES = frozenset('%$`"\u201c\u201d\u201e\r\n')
# What a printed command shows in place of a path no quoting can carry.
PLACEHOLDER = "<folder>"


def shell_word(value, platform=None) -> str:
    """Return `value` written as one word for the shell of `platform`.
    Logic: off Windows, the standard library's shlex.quote. On Windows,
    PLACEHOLDER when the value holds a LIVE_IN_DOUBLE_QUOTES character; the
    value unchanged when it holds no white space and no CMD_SPECIAL or
    POWERSHELL_SPECIAL character; otherwise wrapped in double quotes, with the
    backslashes that end it doubled, since the Windows argument parser reads
    backslashes just before a quote as escapes.

    @param value: the path to write (str or Path)
    @param platform: a sys.platform value, this machine's when None; "win32"
                     selects the Windows rule (str or None)
    @return: the path as one shell word, or PLACEHOLDER (str)
    """
    value = str(value)
    if (sys.platform if platform is None else platform) != "win32":
        return shlex.quote(value)
    if any(ch in LIVE_IN_DOUBLE_QUOTES for ch in value):
        return PLACEHOLDER
    if value and not any(ch.isspace() or ch in CMD_SPECIAL
                         or ch in POWERSHELL_SPECIAL for ch in value):
        return value
    body = value.rstrip("\\")
    return '"' + body + "\\" * (2 * (len(value) - len(body))) + '"'
