"""Module docstring, ignored for symbol purposes.

Every definition below documents itself with a docstring whose SOURCE spells a
character as an escape. A reader of the Library sees the row's doc text, so the
row must carry what the author wrote -- the newline's name, the em dash, the
middot -- and not the escape sequence the source used to spell it.
"""


def escaped_backslash():
    """Splits on \\n only, never on \\r\\n."""
    return None


def unicode_escape():
    """Joined by \u2014 and separated by \u00b7."""
    return None


def octal_escape():
    """Unquotes a path like caf\\303\\251.py."""
    return None


def raw_prefix_keeps_its_backslashes():
    r"""Matches \bword\b by pattern."""
    return None


def no_escape_at_all():
    """Returns nothing at all."""
    return None
