"""The one Python escaping entry, and the rule that it stays the only one.

ambitgraph/html_safe.py makes a value inert for the place an HTML document
holds it: text and quoted attributes (esc), a link taken from data
(safe_href, link_refusal), data embedded in an inline script
(script_json), and the attribute values of a start tag built from a table
(start_tag). The last test reads every shipped module's syntax tree and
fails while any other module carries an escaper of its own.
"""
import ast
import json
import tomllib
from pathlib import Path

import pytest

from ambitgraph import html_safe

REPO = Path(__file__).resolve().parent.parent
# the top-level packages pyproject distributes: each listed package's first dotted component
SHIPPED_PACKAGES = tuple(sorted({
    name.split(".")[0]
    for name in tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["setuptools"]["packages"]}))
THE_ENTRY = "ambitgraph/html_safe.py"
# a dead escaper that is still present by name and has no caller; the
# population test below still fails the day any other module calls it
DEAD_BUT_PRESENT = ("ambit_map/registry.py", "esc")

HOSTILE_TAG = "<img src=x onerror=alert(1)>"
HOSTILE_QUOTES = "x\" onmouseover='alert(1)"


def test_markup_in_a_value_prints_as_its_own_text():
    assert html_safe.esc(HOSTILE_TAG) == "&lt;img src=x onerror=alert(1)&gt;"


def test_both_quote_characters_are_escaped_so_no_attribute_can_be_closed():
    escaped = html_safe.esc(HOSTILE_QUOTES)
    assert '"' not in escaped and "'" not in escaped
    assert escaped == "x&quot; onmouseover=&#x27;alert(1)"


def test_an_ampersand_is_escaped_exactly_once():
    assert html_safe.esc("a & b") == "a &amp; b"


def test_none_prints_as_nothing():
    assert html_safe.esc(None) == ""


def test_a_number_read_from_a_run_file_prints_as_its_digits():
    assert html_safe.esc(42) == "42"
    assert html_safe.esc(0.5) == "0.5"


@pytest.mark.parametrize("url", [
    "javascript:alert(1)",
    "JaVaScRiPt:alert(1)",
    " javascript:alert(1)",
    "java\tscript:alert(1)",
    "\x01javascript:alert(1)",
    "vbscript:msgbox(1)",
    "data:text/html,<script>alert(1)</script>",
    "file:///etc/passwd",
    "",
    None,
])
def test_a_link_that_could_run_code_or_leave_the_web_is_refused(url):
    assert html_safe.link_refusal(url) is not None
    assert html_safe.safe_href(url) == ""


@pytest.mark.parametrize("url", [
    "https://example.com/a?b=1&c=2",
    "http://example.com/",
    "mailto:someone@example.com",
])
def test_a_web_or_mail_link_passes_and_is_escaped(url):
    assert html_safe.link_refusal(url) is None
    assert html_safe.safe_href(url) == html_safe.esc(url)


def test_a_quote_inside_an_allowed_link_cannot_close_the_attribute():
    href = html_safe.safe_href('https://example.com/?q="><img src=x onerror=alert(1)>')
    assert '"' not in href and "<" not in href


def test_a_backslash_in_a_web_link_authority_is_refused():
    # a browser reads the backslash as a slash and opens evil.example
    assert html_safe.link_refusal("https://good.example\\@evil.example/") is not None
    assert html_safe.safe_href("https://good.example\\@evil.example/") == ""


def test_a_refusal_says_why_in_words():
    assert "javascript" in html_safe.link_refusal("javascript:alert(1)")


def test_script_json_writes_no_raw_less_than_sign():
    data = {"name": "</script><!--<img src=x onerror=alert(1)>"}
    embedded = html_safe.script_json(data)
    assert "<" not in embedded


def test_script_json_leaves_the_data_unchanged_for_the_reader():
    data = {"name": "</script><!--<img src=x onerror=alert(1)>", "n": 3}
    assert json.loads(html_safe.script_json(data)) == data


def test_script_json_passes_its_options_to_the_encoder():
    assert html_safe.script_json({"a": 1, "b": [2]}, separators=(",", ":")) == '{"a":1,"b":[2]}'


def test_a_start_tag_writes_its_attributes_in_their_given_order():
    tag = html_safe.start_tag("button", {"type": "button", "aria-pressed": "false", "data-x": 3})
    assert tag == '<button type="button" aria-pressed="false" data-x="3">'


def test_a_start_tag_with_no_attributes_is_the_bare_name():
    assert html_safe.start_tag("defs", {}) == "<defs>"


def test_a_true_attribute_is_written_bare_and_a_none_or_false_one_is_left_out():
    tag = html_safe.start_tag("span", {"id": "x", "hidden": True, "title": None, "lang": False})
    assert tag == '<span id="x" hidden>'


def test_a_page_opening_runs_from_the_doctype_through_the_body_tag_one_part_a_line():
    assert html_safe.page_opening("Report", "p{margin:0}").split("\n") == [
        "<!doctype html>", '<html lang="en">', "<head>", '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        "<title>Report</title>", "<style>p{margin:0}</style>", "</head>", "<body>"]


def test_a_page_opening_places_further_head_markup_between_the_viewport_and_the_title():
    lines = html_safe.page_opening("x", "", head='<meta http-equiv="refresh" content="5">').split("\n")
    assert lines[4:7] == ['<meta name="viewport" content="width=device-width, initial-scale=1">',
                          '<meta http-equiv="refresh" content="5">', "<title>x</title>"]


def test_a_page_opening_can_name_no_language_and_its_own_viewport():
    lines = html_safe.page_opening("x", "", lang=None, viewport="width=320").split("\n")
    assert lines[1] == "<html>"
    assert lines[4] == '<meta name="viewport" content="width=320">'


def test_a_page_opening_escapes_its_title():
    opening = html_safe.page_opening(HOSTILE_TAG, "")
    assert "<title>&lt;img src=x onerror=alert(1)&gt;</title>" in opening


def test_a_hostile_attribute_value_cannot_close_its_attribute_or_its_tag():
    tag = html_safe.start_tag("a", {"title": HOSTILE_QUOTES, "href": HOSTILE_TAG})
    assert tag == ('<a title="x&quot; onmouseover=&#x27;alert(1)" '
                   'href="&lt;img src=x onerror=alert(1)&gt;">')


def _shipped_modules():
    """Yield (relative path, syntax tree) for every module the wheel ships.

    Walks the shipped package folders, skips bytecode caches, and
    parses each file once so the population test reads code, never text.
    """
    for package in SHIPPED_PACKAGES:
        for path in sorted((REPO / package).rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            relative = path.relative_to(REPO).as_posix()
            yield relative, ast.parse(path.read_text(encoding="utf-8"))


def _escapers_in(tree):
    """Name each place this tree reaches html.escape or builds its own escaper.

    Three shapes count: importing `escape` from `html`, reading the
    attribute `html.escape`, and a function whose body replaces "&" with
    something else (a hand-written escaper, whatever it is called).
    """
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "html":
            if any(alias.name == "escape" for alias in node.names):
                found.append(("imports html.escape", node.lineno, None))
        elif (isinstance(node, ast.Attribute) and node.attr == "escape"
              and isinstance(node.value, ast.Name) and node.value.id == "html"):
            found.append(("reads html.escape", node.lineno, None))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for inner in ast.walk(node):
                # a call shaped `<something>.replace("&", ...)`
                if (isinstance(inner, ast.Call)
                        and isinstance(inner.func, ast.Attribute)
                        and inner.func.attr == "replace"
                        and inner.args
                        and isinstance(inner.args[0], ast.Constant)
                        and inner.args[0].value == "&"):
                    found.append(("a hand-written escaper", inner.lineno, node.name))
                    break
    return found


def _calls_of_registry_esc(tree):
    """Line numbers where this tree reaches ambit_map's registry.esc.

    Covers `from .registry import esc`, `from ambit_map.registry import esc`,
    and an attribute `<registry alias>.esc` whose alias was bound by
    importing the registry module.
    """
    registry_aliases = set()
    lines = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            module = node.module or ""
            for alias in node.names:
                if module.endswith("registry") and alias.name == "esc":
                    lines.append(node.lineno)
                if alias.name == "registry":
                    registry_aliases.add(alias.asname or alias.name)
    for node in ast.walk(tree):
        if (isinstance(node, ast.Attribute) and node.attr == "esc"
                and isinstance(node.value, ast.Name)
                and node.value.id in registry_aliases):
            lines.append(node.lineno)
    return lines


def test_the_population_reader_sees_both_escapers_it_is_told_to_allow():
    # the positive control: a reader that found nothing would pass the
    # population test below for the wrong reason
    trees = dict(_shipped_modules())
    assert _escapers_in(trees[THE_ENTRY])
    dead_file, dead_function = DEAD_BUT_PRESENT
    assert any(function == dead_function
               for _shape, _line, function in _escapers_in(trees[dead_file]))


def test_no_shipped_module_escapes_html_except_the_one_entry():
    offenders = []
    for relative, tree in _shipped_modules():
        for shape, line, function in _escapers_in(tree):
            if relative == THE_ENTRY:
                continue
            if (relative, function) == DEAD_BUT_PRESENT:
                continue
            offenders.append(f"{relative}:{line} {shape}")
    assert offenders == []


def test_nothing_shipped_calls_the_dead_registry_escaper():
    callers = []
    for relative, tree in _shipped_modules():
        if relative == DEAD_BUT_PRESENT[0]:
            continue
        callers += [f"{relative}:{line}" for line in _calls_of_registry_esc(tree)]
    assert callers == []
