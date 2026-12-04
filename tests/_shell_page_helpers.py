"""Page-slicing helpers the Cockpit's tests share: one screen's markup, one panel's markup, and the visible text."""
import re
from html.parser import HTMLParser


def section(html: str, name: str) -> str:
    """Slice one screen's markup out of the page, from its opening tag to the next screen's.

    @param html: the whole page (str)
    @param name: the screen's data-screen key (str)
    @return: the screen's markup (str)
    @raises ValueError: when the page has no screen of that key
    """
    marker = f'<section data-screen="{name}">'
    start = html.index(marker)
    rest = html[start + len(marker):]
    nxt = rest.find('<section data-screen="')
    return rest if nxt == -1 else rest[:nxt]


def panel_markup(html: str, key: str) -> str:
    """Slice one panel's markup out of the page by its data-panel key, nesting-aware.

    @param html: the whole page (str)
    @param key: the panel's data-panel key (str)
    @return: the panel's markup, from its opening section tag to the one that closes it (str)
    @raises ValueError: when the page has no panel of that key
    @raises AssertionError: when the panel's section never closes
    """
    start = html.rindex("<section", 0, html.index(f'data-panel="{key}"'))
    depth = 0
    # each opening tag deepens the nesting by one and each closing tag returns it, until the panel's own tag closes
    for m in re.finditer(r"<(/?)section\b", html[start:]):
        depth += -1 if m.group(1) else 1
        if depth == 0:
            return html[start:start + m.end() + 1]
    raise AssertionError(f"unterminated panel {key}")


def text_of(fragment: str) -> str:
    """Return the visible text a reader reads, the tags stripped and the whitespace collapsed.

    @param fragment: a piece of page markup (str)
    @return: its text, words joined by single spaces (str)
    """
    out = []

    class P(HTMLParser):
        """Collects every run of text the parser meets."""

        def handle_data(self, d):
            out.append(d)

    p = P()
    p.feed(fragment)
    return " ".join(" ".join(out).split())
