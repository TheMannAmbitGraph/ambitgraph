"""ambitgraph/html_safe.py -- how a value is made inert for each place an HTML
document can hold it.

Public surface (the tests import only these):
  esc(value)                         text between tags, or a quoted attribute
  link_refusal(url)                  why a URL may not be a link, or None
  safe_href(url)                     a link taken from data, for an href
  script_json(data, **dumps_options) data embedded in an inline <script>
  start_tag(name, attributes)        an element's start tag, values escaped
  page_opening(title, stylesheet)    a page from its doctype to <body>
  LINK_SCHEMES                       the schemes a link may use

A value travels raw until the statement that prints it, and that statement
calls the entry for the place it prints into. Escaping once, at the sink,
is what keeps a value from being escaped twice (and shown as `&amp;lt;`) or
not at all. start_tag is such a sink for attribute values: a tag built from
a table of attributes escapes every value it writes. page_opening is the
one place every self-contained page writes its head, so each page escapes
its title the same way.
"""
import html
import json
from urllib.parse import urlsplit

# file:// is absent on purpose: a page served over http cannot open one, so
# a file link is a dead link that only looks like a destination
LINK_SCHEMES = ("http", "https", "mailto")


def esc(value) -> str:
    """Make a value safe between tags or inside a quoted attribute.

    None prints as nothing. Anything else is turned into text first, so a
    number read from a run file is escaped like any other value, and then
    each of & < > " ' becomes its character reference: the value can close
    neither a tag nor an attribute, whichever quote delimits it.
    """
    if value is None:
        return ""
    return html.escape(str(value), quote=True)


def link_refusal(url):
    """Say in words why `url` may not be a link, or return None when it may.

    A link must be a non-empty string whose scheme is one of LINK_SCHEMES;
    the scheme is read the way a browser reads it, case-blind and after the
    standard library drops leading control characters and inner tabs and
    newlines. A web link whose authority holds a backslash is refused too:
    a browser treats that backslash as a slash and opens a different host
    than the one the page shows.
    """
    if not isinstance(url, str) or not url:
        return "it is empty"
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    if scheme not in LINK_SCHEMES:
        allowed = ", ".join(LINK_SCHEMES)
        return f"its scheme {scheme!r} is not one of {allowed}"
    if scheme in ("http", "https") and "\\" in parts.netloc:
        return ("its authority holds a backslash, so a browser could open a "
                "different host than the one shown")
    return None


def safe_href(url) -> str:
    """Return `url` ready for an href attribute, or "" when it may not be a link.

    The scheme check comes first, because entity-escaping a javascript: URL
    leaves it executable; an allowed URL is then escaped like any attribute
    value so a quote inside it cannot close the attribute.
    """
    if link_refusal(url) is not None:
        return ""
    return esc(url)


def script_json(data, **dumps_options) -> str:
    """Encode `data` as JSON that is safe inside an inline <script> element.

    Every `<` is written as its JSON escape \\u003c, so the text can neither
    close the script element (`</script>`) nor open an HTML comment (`<!--`)
    that would swallow the rest of the page. JSON.parse reads \\u003c as `<`,
    so the reader receives exactly the data that was encoded.
    """
    return json.dumps(data, **dumps_options).replace("<", "\\u003c")


def start_tag(name, attributes) -> str:
    """Write the start tag of element `name` with the attributes given.

    `attributes` maps each attribute name to its value and is written in its
    own order. A value of True writes the name alone, as a boolean attribute
    such as `hidden` is written; None and False leave the attribute out, so a
    table can switch one off; any other value is printed through esc between
    double quotes.
    """
    words = [name]
    for attribute, value in attributes.items():
        if value is True:
            words.append(attribute)
        elif value is not None and value is not False:
            words.append(f'{attribute}="{esc(value)}"')
    return "<" + " ".join(words) + ">"


def page_opening(title, stylesheet, *, lang="en",
                 viewport="width=device-width, initial-scale=1", head="") -> str:
    """Write a self-contained page's opening, from its doctype through its opening body tag.

    The root element names the page's language `lang`, or no language when
    `lang` is None. The head holds, in order: the UTF-8 character set, the
    viewport tag with `viewport` as its content, the caller's further head
    markup `head` (already safe, may be empty), the title, and the page's one
    stylesheet. The title is printed through esc; the stylesheet is the
    page's own code and is written as given. Each part stands on its own
    line.
    """
    parts = ("<!doctype html>", start_tag("html", {"lang": lang}), "<head>",
             start_tag("meta", {"charset": "utf-8"}),
             start_tag("meta", {"name": "viewport", "content": viewport}),
             head, f"<title>{esc(title)}</title>", f"<style>{stylesheet}</style>",
             "</head>", "<body>")
    # an empty part (no further head markup) leaves no blank line behind
    return "\n".join(part for part in parts if part)
