"""tests/_shell_quoting.py -- how this machine's shell is handed a folder whose path holds a space, spelled out here
without the product's own quoting rule.

A test that pins the quoting of a printed command compares against this form, so a wrong rule inside shell_word or
typed_word turns that test red instead of agreeing with itself, whatever the temp folder's own path holds. The form:
off Windows, the standard library's shlex.quote; on Windows, the path inside double quotes, or the placeholder
"<folder>" when the path holds a character that double quotes leave live in cmd.exe or PowerShell, since no quoting
passes such a path literally to both.
"""
import shlex
import sys

#: the characters cmd.exe or PowerShell still reads inside double quotes: cmd.exe's %, PowerShell's $ and backtick,
#: either shell's own double quote marks, and a line break, which ends a cmd.exe command
LIVE_IN_DOUBLE_QUOTES = '"%$`“”„\r\n'


def quoted_spaced_path(path):
    """Return `path`, which holds a space and so can never be printed bare, as one word for this machine's shell.

    Steps: refuse a path with no space, which needs no quotes at all; off Windows, quote it with shlex.quote; on
    Windows, return the placeholder when a LIVE_IN_DOUBLE_QUOTES character is in it, and otherwise wrap it in double
    quotes (a folder path here never ends in a backslash, the one case the Windows argument parser reads differently).

    @param path: the folder (str or Path)
    @return: the folder as the shell must be handed it (str)
    """
    text = str(path)
    assert " " in text, "only a path that holds a space has a quoted form to pin: " + text
    if sys.platform != "win32":
        return shlex.quote(text)
    if any(ch in LIVE_IN_DOUBLE_QUOTES for ch in text):
        return "<folder>"
    assert not text.endswith("\\"), text
    return '"' + text + '"'
