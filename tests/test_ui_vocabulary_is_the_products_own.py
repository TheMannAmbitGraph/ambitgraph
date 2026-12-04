"""The shipped UI names its objects in AmbitGraph's own words: panels, jumps and chips.

Two generic English kind words are retired as UI names. This guard reads every shipped
file and sorts each occurrence of either word by where it stands:

- a NAME: a markup class or id, a data attribute's name or value, a CSS selector, a
  Python or JavaScript identifier, or a string that is one bare name (a lookup key) --
  and each token of a class list or attribute value that script hands to the page;
- PROSE: a comment, a docstring, natural-language text inside a string, a shipped doc;
- a PLATFORM KEYWORD: a CSS display value or the scrollIntoView option, which are the
  browser's words, not the product's.

Script is read as script wherever the shipped UI keeps it: a script element, a script
constant, any other Python string whose content is script and holds no markup, and an
inline event handler's value.

The first word fails as a name anywhere. The second word is also the scanner's own
subject-matter word (comment regions, code regions, blocking calls), so as an identifier
or a bare-name string it fails only in the UI LAYER: the shipped files that emit HTML
class attributes, plus the Cockpit's configuration module, less the modules whose
second-word names are that code-analysis sense. As a markup name it fails anywhere. A
kept name is an exact exemption below with its exact number of sites and its reason: a
site more or a site fewer fails every site of it, and an exemption that nothing uses any
more fails too.
"""
import ast
import functools
import io
import re
import tokenize
from collections import Counter
from dataclasses import dataclass

import pytest

from _shipped import REPO, _shipped_paths

FIRST_WORD = "tile"
SECOND_WORD = "block"
# each retired word -> the label every report prints in its place
WORD_LABELS = {FIRST_WORD: "W1", SECOND_WORD: "W2"}

# English words that hold the first word's letters without being it
ENGLISH_HOLDERS = frozenset({"hostile"})

# shipped modules that emit a page, but whose second-word names are the code regions
# they analyse and rewrite -- the scanner's sense, not a UI object
CODE_ANALYSIS_MODULES = {
    "ambitgraph/merge.py": "its second-word names are the source regions it hoists and merges",
    "ambitgraph/parameterize.py": "its second-word names are the source regions it lifts into templates",
}

# shipped modules that emit no markup yet name the UI's objects, so they join the UI layer
UI_CONFIG_MODULES = {
    "ambitgraph/portal.py": "it loads the Cockpit's portal config, whose names are the panels and "
                            "jumps that config lays out",
}

# (shipped path, exact bare-name string) -> (its exact number of sites, why the name stays)
EXEMPTIONS = {
    ("ambitgraph/shell.py", "hidden-blocks"): (
        3, "the browser-storage key that holds each viewer's hidden panels; a new key "
           "would re-show every panel a returning viewer hid"),
    ("ambitgraph/shell.py", "tiles"): (
        3, "the shell reads this key of the published portal.json format from each group and feed"),
    ("ambitgraph/portal.py", "tiles"): (
        5, "a key of the published portal.json format; renaming it refuses every existing config"),
    ("ambitgraph/portal.py", "blocks"): (
        2, "a key of the published portal.json format; renaming it refuses every existing config"),
}

# the contexts that make an occurrence a markup name, guarded in every file
MARKUP_CONTEXTS = frozenset({"markup-class", "markup-id", "data-attribute", "data-value",
                             "selector", "css-name"})
# the contexts that make an occurrence a code name, guarded everywhere for the first
# word and in the UI layer for the second
CODE_CONTEXTS = frozenset({"identifier", "string-key", "string-name"})

# either retired word, any case
_OCCURRENCE = re.compile("|".join(WORD_LABELS), re.IGNORECASE)
# one character of a name: letters, digits, underscore, hyphen, and JavaScript's dollar
_NAME_CHAR = re.compile(r"[A-Za-z0-9_$-]")
# the separators between a name's segments
_SEPARATOR = re.compile(r"[^A-Za-z0-9]+")
# a camel-case segment: an acronym run, a capitalised or lower-case word, or a digit run
_CAMEL_PART = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")
# the text just before a CSS display value, in a stylesheet, a style attribute or a script
_DISPLAY_BEFORE = re.compile(r"display\s*[:=]\s*[\"']?\s*$")
# the browser's display keywords that carry the second word
_DISPLAY_KEYWORDS = frozenset({"block", "inline-block"})
# an open scrollIntoView option object reaching up to the end of the text before a name
_SCROLL_OPTION_BEFORE = re.compile(r"scrollIntoView\(\s*\{[^{}]*$")
# an open, still unquoted-closed markup attribute value reaching up to the text's end
_ATTRIBUTE_BEFORE = re.compile(r"""\b(class|id|data-[\w-]+)\s*=\s*["']([^"'<>]*)$""")
# an open inline event-handler attribute value reaching up to the end of the text before a name; the
# value may go on past a line break, so any character but its own closing quote belongs to it
_HANDLER_BEFORE = re.compile(r"""\bon[a-z]+\s*=\s*(["'])((?:(?!\1).)*)$""", re.DOTALL)
# one line of script ending where it hands the next string to the page as a class list: a
# className assignment, or inside the argument list of a classList call
_CLASS_LIST_BEFORE = re.compile(
    r"\bclassName\s*\+?=[^;]*$|\bclassList\s*\.\s*(?:add|remove|toggle|replace)\s*\([^()]*$")
# one line of script ending where it hands the next string to the page as a class, id or data
# attribute value through setAttribute
_SET_ATTRIBUTE_BEFORE = re.compile(
    r"""\bsetAttribute\s*\(\s*(["'])(class|id|data-[\w-]+)\1\s*,[^()]*$""")
# a markup element: an opening tag in attribute syntax, or a closing tag
_MARKUP_TAG = re.compile(
    r"""<[A-Za-z][\w-]*(?:\s+[\w:-]+(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s"'<>]+))?)*\s*/?>"""
    r"""|</[A-Za-z][\w-]*\s*>""")
# a strong sign of script text: a document or window member, a function's parameter list, a
# declaration, an arrow, a DOM call, or a className assignment
_SCRIPT_MARKER = re.compile(
    r"\b(?:document|window)\.[A-Za-z]|\bfunction\s*[\w$]*\s*\(|\b(?:var|let|const)\s+[\w$]+\s*="
    r"|=>|\.(?:addEventListener|querySelector(?:All)?|getElementById|setAttribute|classList)\b"
    r"|\bclassName\s*\+?=")
# the HTML elements whose bodies are script or style text
_ISLAND = re.compile(r"<(script|style)\b[^>]*>(.*?)</\1>", re.IGNORECASE | re.DOTALL)
# a Python string token's prefix letters and opening quotes
_PY_STRING_OPEN = re.compile(r"""([rRbBuUfF]*)('''|\"\"\"|'|")""")
# a quoted string inside an f-string's {...}: its quote, then its content up to the same quote
_INNER_STRING = re.compile(r"""(['"])((?:(?!\1).)*)\1""")
# markup emitted with a class attribute, the UI layer's mark
_EMITS_CLASS = re.compile(r"""class\s*=\s*["'\\{]""")
# the characters after which a slash in JavaScript starts a regular expression
_REGEX_AFTER = set("(,=:[!&|?{};+-*%<>~^") | {""}


@dataclass(frozen=True)
class Occurrence:
    """One occurrence of a retired word in a shipped file, with the context it stands in."""
    path: str
    line: int
    column: int
    word: str
    context: str
    name: str

    def masked_name(self) -> str:
        """Return the name with each retired word replaced by its label.

        @return: the name as a report prints it, e.g. "cp-nav-W1__lbl" (str)
        """
        # every case of either word becomes its label, so no report spells the words
        return _OCCURRENCE.sub(lambda match: WORD_LABELS[match.group(0).lower()], self.name)


def _segments(name: str) -> list:
    """Return the lower-cased segments of a name, split at separators and camel-case.

    @param name: a markup or code name (str)
    @return: its segments, e.g. "renderPanelBar" -> ["render", "panel", "bar"] (list of str)
    """
    parts = [part for part in _SEPARATOR.split(name) if part]
    # each separated part splits again at its camel-case boundaries
    return [piece.lower() for part in parts for piece in _CAMEL_PART.findall(part)]


def _english_holder(name: str, word: str) -> bool:
    """Return whether a name holds the word only inside an English word that is not it.

    @param name: the name around the occurrence (str)
    @param word: the retired word found in it (str)
    @return: True when every segment holding the word is a listed English word (bool)
    """
    holding = [segment for segment in _segments(name) if word in segment]
    return bool(holding) and all(segment in ENGLISH_HOLDERS for segment in holding)


def _name_around(text: str, start: int, end: int) -> tuple:
    """Return the whole name an occurrence sits in, and where that name starts.

    @param text: the text holding the occurrence (str)
    @param start: the occurrence's first offset (int)
    @param end: the offset just past the occurrence (int)
    @return: (name, name_start) (tuple of str and int)
    """
    while start > 0 and _NAME_CHAR.match(text[start - 1]):
        start -= 1
    while end < len(text) and _NAME_CHAR.match(text[end]):
        end += 1
    return text[start:end], start


def _is_compound(name: str) -> bool:
    """Return whether a name is joined from parts by a hyphen, an underscore or camel case.

    @param name: the name (str)
    @return: True for "cp-panel", "panel_cfg" or "renderPanelBar"; False for "panel" (bool)
    """
    return "-" in name or "_" in name or re.search(r"[a-z][A-Z]", name) is not None


def _platform_keyword(text: str, name: str, name_start: int) -> bool:
    """Return whether a name is the browser's own word: a display value or a scroll option.

    @param text: the text holding the name (str)
    @param name: the name (str)
    @param name_start: where the name starts in the text (int)
    @return: True for a CSS display keyword after `display:` or `display =`, or the
        option key inside scrollIntoView's options object (bool)
    """
    before = text[max(0, name_start - 80):name_start]
    if name.lower() in _DISPLAY_KEYWORDS and _DISPLAY_BEFORE.search(before):
        return True
    # an option key: inside an open scrollIntoView({...}) and followed by a colon
    after = text[name_start + len(name):name_start + len(name) + 3]
    return bool(_SCROLL_OPTION_BEFORE.search(before)) and after.lstrip().startswith(":")


def _text_context(text: str, name: str, name_start: int, whole: bool) -> str:
    """Return the context of a name inside markup or plain string text.
    Logic: a platform keyword first, then a data attribute's name, an inline event handler's
    value read as script, a value of a class, id or data attribute, a selector, a
    whole-string bare name, a compound name; else prose.

    @param text: the string's content or the markup document (str)
    @param name: the name holding the occurrence (str)
    @param name_start: where the name starts in the text (int)
    @param whole: True when the name is the string's entire content (bool)
    @return: one context label (str)
    """
    if _platform_keyword(text, name, name_start):
        return "platform-keyword"
    if name.lower().startswith("data-"):
        return "data-attribute"
    handler = _HANDLER_BEFORE.search(text[max(0, name_start - 400):name_start])
    if handler:
        # the handler's value runs from just after its opening quote to the matching closing one
        value_start = name_start - len(handler.group(2))
        value_end = text.find(handler.group(1), name_start)
        value = text[value_start:value_end if value_end >= 0 else len(text)]
        return _javascript_context(value, _javascript_regions(value), name, name_start - value_start)
    attribute = _ATTRIBUTE_BEFORE.search(text[max(0, name_start - 400):name_start])
    if attribute:
        kind = attribute.group(1)
        return {"class": "markup-class", "id": "markup-id"}.get(kind, "data-value")
    if name_start > 0 and text[name_start - 1] in ".#[":
        return "selector"
    if whole:
        return "string-key"
    return "string-name" if _is_compound(name) else "text"


def _css_context(text: str, name: str, name_start: int) -> str:
    """Return the context of a name inside CSS text whose comments are already set aside.

    @param text: the stylesheet text (str)
    @param name: the name holding the occurrence (str)
    @param name_start: where the name starts in the text (int)
    @return: "platform-keyword" for a display value, else "css-name" (str)
    """
    return "platform-keyword" if _platform_keyword(text, name, name_start) else "css-name"


@functools.lru_cache(maxsize=64)
def _comment_spans_css(text: str) -> list:
    """Return the (start, end) offsets of every CSS comment.

    @param text: stylesheet text (str)
    @return: comment spans (list of tuple)
    """
    # a CSS comment runs from slash-star to the next star-slash
    return [match.span() for match in re.finditer(r"/\*.*?\*/", text, re.DOTALL)]


@functools.lru_cache(maxsize=64)
def _javascript_regions(text: str) -> tuple:
    """Return the comment spans and string-content spans of JavaScript text.
    Logic: one left-to-right pass tracking quoted strings, template literals with their
    ${...} expressions, line and block comments, and regular-expression literals.

    @param text: JavaScript source (str)
    @return: (comments, strings): lists of (start, end); a string span covers a literal's
        content without its quotes (tuple of two lists)
    """
    comments, strings = [], []
    index, last_significant = 0, ""
    # the open template literals' ${...} brace depths, innermost last
    template_depths = []
    while index < len(text):
        char = text[index]
        pair = text[index:index + 2]
        if pair == "//":
            end = text.find("\n", index)
            end = len(text) if end < 0 else end
            comments.append((index, end))
            index = end
            continue
        if pair == "/*":
            end = text.find("*/", index + 2)
            end = len(text) if end < 0 else end + 2
            comments.append((index, end))
            index = end
            continue
        if char in "'\"":
            end = index + 1
            while end < len(text) and text[end] not in (char, "\n"):
                end += 2 if text[end] == "\\" else 1
            strings.append((index + 1, min(end, len(text))))
            index, last_significant = end + 1, "a"
            continue
        if char == "`" or (char == "}" and template_depths and template_depths[-1] == 0):
            if char == "}":
                template_depths.pop()
            end = index + 1
            # a template's text runs to its closing backtick or the next ${
            while end < len(text) and text[end] != "`" and text[end:end + 2] != "${":
                end += 2 if text[end] == "\\" else 1
            strings.append((index + 1, min(end, len(text))))
            if text[end:end + 2] == "${":
                template_depths.append(0)
                index = end + 2
            else:
                index = end + 1
            last_significant = "a"
            continue
        if char == "/" and last_significant in _REGEX_AFTER:
            end = index + 1
            in_class = False
            # a regex literal runs to its unescaped closing slash outside a [...] class
            while end < len(text) and text[end] != "\n" and (text[end] != "/" or in_class):
                if text[end] == "\\":
                    end += 1
                elif text[end] in "[]":
                    in_class = text[end] == "["
                end += 1
            index, last_significant = end + 1, "a"
            continue
        if template_depths and char in "{}":
            template_depths[-1] += 1 if char == "{" else -1
        if not char.isspace():
            last_significant = char if not _NAME_CHAR.match(char) else "a"
        index += 1
    return comments, strings


def _inside(spans: list, offset: int):
    """Return the span that holds an offset, or None.

    @param spans: (start, end) pairs (list of tuple)
    @param offset: the offset to place (int)
    @return: the holding (start, end) pair, or None (tuple or None)
    """
    for start, end in spans:
        if start <= offset < end:
            return start, end
    return None


def _statement_start(text: str, quote: int, regions: tuple) -> int:
    """Return where the script statement holding a string literal starts.
    Logic: walks back from the literal's opening quote to the nearest ";", "{" or "}" that is code
    -- outside every string and comment, and not a template literal's own "${" or the brace that
    closes it -- else to the text's start.

    @param text: the script text (str)
    @param quote: the offset of the literal's opening quote, or of the brace before a template
        literal's later part (int)
    @param regions: the text's (comments, strings) from _javascript_regions (tuple)
    @return: the offset just past that delimiter, or 0 (int)
    """
    comments, strings = regions
    # a template literal's later part starts one past the brace that closes its ${...} expression
    later_parts = {start for start, _end in strings}
    for index in range(quote - 1, -1, -1):
        char = text[index]
        if char not in ";{}" or _inside(strings, index) or _inside(comments, index):
            continue
        # the braces of a template literal's ${...} expression belong to the literal, not to a statement
        template_brace = (char == "{" and text[index - 1:index] == "$") or (
            char == "}" and index + 1 in later_parts)
        if not template_brace:
            return index + 1
    return 0


def _dom_name_context(text: str, quote: int, regions: tuple):
    """Return the markup context in which script hands a string literal to the page, or None.
    Logic: reads the script from the start of the literal's statement up to its opening quote, so a
    statement continued on a later line is read whole: a className assignment or a classList call's
    arguments make a class list; setAttribute's value for class, id or a data attribute makes that
    attribute's value.

    @param text: the script text (str)
    @param quote: the offset of the literal's opening quote, or of the brace before a template
        literal's later part (int)
    @param regions: the text's (comments, strings) from _javascript_regions (tuple)
    @return: "markup-class", "markup-id" or "data-value"; None when the literal is not handed
        to the page as a name (str or None)
    """
    before = text[_statement_start(text, quote, regions):quote]
    if _CLASS_LIST_BEFORE.search(before):
        return "markup-class"
    attribute = _SET_ATTRIBUTE_BEFORE.search(before)
    if attribute:
        return {"class": "markup-class", "id": "markup-id"}.get(attribute.group(2), "data-value")
    return None


def _javascript_context(text: str, regions: tuple, name: str, name_start: int) -> str:
    """Return the context of a name inside JavaScript text.

    @param text: the JavaScript source (str)
    @param regions: its (comments, strings) from _javascript_regions (tuple)
    @param name: the name holding the occurrence (str)
    @param name_start: where the name starts in the text (int)
    @return: one context label (str)
    """
    comments, strings = regions
    if _inside(comments, name_start):
        return "comment"
    # read before any string: `style.display = '...'` puts the keyword inside a literal
    if _platform_keyword(text, name, name_start):
        return "platform-keyword"
    holding = _inside(strings, name_start)
    if holding:
        # a class list or attribute value script hands to the page: its tokens are markup names
        handed = _dom_name_context(text, holding[0] - 1, regions)
        if handed:
            return handed
        content = text[holding[0]:holding[1]]
        whole = content.strip() == name
        return _text_context(content, name, name_start - holding[0], whole)
    return "identifier"


def _markup_context(text: str, name: str, name_start: int) -> str:
    """Return the context of a name inside markup text, reading script and style islands as code.

    @param text: an HTML string's content (str)
    @param name: the name holding the occurrence (str)
    @param name_start: where the name starts in the text (int)
    @return: one context label (str)
    """
    for island in _ISLAND.finditer(text):
        body_start, body_end = island.span(2)
        if body_start <= name_start < body_end:
            body = island.group(2)
            if island.group(1).lower() == "style":
                return _css_body_context(body, name, name_start - body_start)
            regions = _javascript_regions(body)
            return _javascript_context(body, regions, name, name_start - body_start)
    whole = text.strip() == name
    return _text_context(text, name, name_start, whole)


def _css_body_context(text: str, name: str, name_start: int) -> str:
    """Return the context of a name inside CSS text, its comments read as prose.

    @param text: stylesheet text (str)
    @param name: the name holding the occurrence (str)
    @param name_start: where the name starts in the text (int)
    @return: one context label (str)
    """
    if _inside(_comment_spans_css(text), name_start):
        return "comment"
    return _css_context(text, name, name_start)


def _python_strings(text: str) -> list:
    """Return every Python string literal as (start, end) offsets, an f-string as one span.

    @param text: Python source (str)
    @return: (start, end) spans of whole string literals, prefix and quotes included (list)
    """
    line_starts = [0]
    for line in io.StringIO(text):
        line_starts.append(line_starts[-1] + len(line))
    # converts tokenize's (row, column) to an offset in the text
    offset = lambda position: line_starts[position[0] - 1] + position[1]  # noqa: E731
    spans, fstring_depth, fstring_start = [], 0, 0
    fstring_open = getattr(tokenize, "FSTRING_START", None)
    fstring_close = getattr(tokenize, "FSTRING_END", None)
    for token in tokenize.generate_tokens(io.StringIO(text).readline):
        if fstring_open is not None and token.type == fstring_open:
            if fstring_depth == 0:
                fstring_start = offset(token.start)
            fstring_depth += 1
        elif fstring_close is not None and token.type == fstring_close:
            fstring_depth -= 1
            if fstring_depth == 0:
                spans.append((fstring_start, offset(token.end)))
        elif token.type == tokenize.STRING and fstring_depth == 0:
            spans.append((offset(token.start), offset(token.end)))
    return spans


def _python_comments(text: str) -> list:
    """Return the (start, end) offsets of every Python comment.

    @param text: Python source (str)
    @return: comment spans (list of tuple)
    """
    line_starts = [0]
    for line in io.StringIO(text):
        line_starts.append(line_starts[-1] + len(line))
    return [(line_starts[token.start[0] - 1] + token.start[1],
             line_starts[token.end[0] - 1] + token.end[1])
            for token in tokenize.generate_tokens(io.StringIO(text).readline)
            if token.type == tokenize.COMMENT]


def _python_string_roles(text: str) -> tuple:
    """Return where the docstrings start, and the script and stylesheet constants' spans.
    Logic: a docstring is the first statement of a module, class or function; a module-level
    assignment to a name ending in _JS is script text, one ending in _CSS stylesheet text.

    @param text: Python source (str)
    @return: (docstring_starts, script_spans, style_spans): a set of (line, column) starts
        and two lists of (first_line, last_line) (tuple)
    """
    tree = ast.parse(text)
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            first = node.body[0] if node.body else None
            if (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
                    and isinstance(first.value.value, str)):
                docstrings.add((first.value.lineno, first.value.col_offset))
    scripts, styles = [], []
    for node in tree.body:
        targets = node.targets if isinstance(node, ast.Assign) else (
            [node.target] if isinstance(node, ast.AnnAssign) else [])
        for target in targets:
            if isinstance(target, ast.Name) and node.value is not None:
                span = (node.value.lineno, node.value.end_lineno)
                if target.id.endswith("_JS"):
                    scripts.append(span)
                elif target.id.endswith("_CSS"):
                    styles.append(span)
    return docstrings, scripts, styles


def _fstring_expressions(literal: str) -> list:
    """Return the (start, end) offsets of the {...} expressions inside one f-string literal.

    @param literal: the f-string's source, prefix and quotes included (str)
    @return: expression spans relative to the literal, braces excluded (list of tuple)
    """
    spans, depth, start, index = [], 0, 0, 0
    while index < len(literal):
        pair = literal[index:index + 2]
        if depth == 0 and pair in ("{{", "}}"):
            index += 2
            continue
        if literal[index] == "{":
            if depth == 0:
                start = index + 1
            depth += 1
        elif literal[index] == "}" and depth:
            depth -= 1
            if depth == 0:
                spans.append((start, index))
        index += 1
    return spans


def _python_occurrence_context(text, strings, comments, roles, line_of, name, name_start):
    """Return the context of a name in Python source.
    Logic: a comment is prose; outside any string a name is an identifier; inside a
    docstring it is prose; inside an f-string's {...} it is code again, where a quoted
    string is a string of its own (a bare name that fills it is a string key, any other
    word of it is judged as that string's text); inside a script
    constant, or a string holding no markup whose content is script, it is read as
    JavaScript; inside a stylesheet constant as CSS; any other string as markup text.

    @param text: the Python source (str)
    @param strings: every string literal's span from _python_strings (list)
    @param comments: every comment's span from _python_comments (list)
    @param roles: (docstring_starts, script_spans, style_spans) from _python_string_roles (tuple)
    @param line_of: offset -> (line, column) (callable)
    @param name: the name holding the occurrence (str)
    @param name_start: where the name starts in the source (int)
    @return: one context label (str)
    """
    if _inside(comments, name_start):
        return "comment"
    literal_span = _inside(strings, name_start)
    if literal_span is None:
        return "identifier"
    docstrings, scripts, styles = roles
    if line_of(literal_span[0]) in docstrings:
        return "docstring"
    literal = text[literal_span[0]:literal_span[1]]
    opening = _PY_STRING_OPEN.match(literal)
    prefix, quote = opening.group(1), opening.group(2)
    content_start = literal_span[0] + opening.end()
    content = text[content_start:literal_span[1] - len(quote)]
    relative = name_start - content_start
    if "f" in prefix.lower():
        for start, end in _fstring_expressions(literal):
            if start <= name_start - literal_span[0] < end:
                expression = literal[start:end]
                at = name_start - literal_span[0] - start
                # a string literal inside the expression is a string of its own: a name that is
                # its whole content is a string key, and any other word of it is judged as that
                # string's text, so the nouns a sentence hands its word chooser are prose
                for inner in _INNER_STRING.finditer(expression):
                    if inner.start(2) <= at < inner.end(2):
                        if inner.group(2) == name:
                            return "string-key"
                        return _markup_context(inner.group(2), name, at - inner.start(2))
                return "identifier"
    line = line_of(literal_span[0])[0]
    in_style = any(first <= line <= last for first, last in styles)
    # script by its constant's name, or by its content: no markup element and a strong sign
    is_script = any(first <= line <= last for first, last in scripts) or (
        not in_style and _MARKUP_TAG.search(content) is None
        and _SCRIPT_MARKER.search(content) is not None)
    if is_script:
        regions = _javascript_regions(content)
        return _javascript_context(content, regions, name, relative)
    if in_style:
        return _css_body_context(content, name, relative)
    return _markup_context(content, name, relative)


def occurrences(path: str, text: str) -> list:
    """Return every occurrence of a retired word in one shipped file, each with its context.
    Logic: finds each occurrence, widens it to its whole name, then reads its context by the
    file's language — Python, JavaScript or CSS by suffix, markup for HTML and SVG, prose for
    every other shipped text.

    @param path: the file's path relative to the repository, with forward slashes (str)
    @param text: the file's text (str)
    @return: one Occurrence per occurrence, in file order (list of Occurrence)
    """
    line_starts = [0]
    for line in io.StringIO(text):
        line_starts.append(line_starts[-1] + len(line))

    def line_of(offset):
        """Return the 1-based line and 0-based column of an offset.

        @param offset: an offset in the text (int)
        @return: (line, column) (tuple of int)
        """
        low, high = 0, len(line_starts) - 1
        # binary search for the last line start at or before the offset
        while low < high:
            middle = (low + high + 1) // 2
            low, high = (middle, high) if line_starts[middle] <= offset else (low, middle - 1)
        return low + 1, offset - line_starts[low]

    suffix = path.rsplit(".", 1)[-1].lower()
    if suffix == "py":
        strings, comments = _python_strings(text), _python_comments(text)
        roles = _python_string_roles(text)
    elif suffix == "js":
        regions = _javascript_regions(text)
    found = []
    for match in _OCCURRENCE.finditer(text):
        word = match.group(0).lower()
        name, name_start = _name_around(text, match.start(), match.end())
        if _english_holder(name, word):
            context = "english-word"
        elif suffix == "py":
            context = _python_occurrence_context(text, strings, comments, roles, line_of,
                                                 name, name_start)
        elif suffix == "js":
            context = _javascript_context(text, regions, name, name_start)
        elif suffix == "css":
            context = _css_body_context(text, name, name_start)
        elif suffix in ("html", "htm", "svg"):
            context = _markup_context(text, name, name_start)
        else:
            context = "doc"
        line, column = line_of(match.start())
        found.append(Occurrence(path, line, column, word, context, name))
    return found


def in_ui_layer(path: str, text: str) -> bool:
    """Return whether a shipped file belongs to the UI layer.

    @param path: the file's repository-relative path (str)
    @param text: the file's text (str)
    @return: True for every script and stylesheet, every listed UI configuration module, and
        a module that emits an HTML class attribute unless it is a listed code-analysis
        module (bool)
    """
    if path.endswith((".js", ".css")) or path in UI_CONFIG_MODULES:
        return True
    return path not in CODE_ANALYSIS_MODULES and _EMITS_CLASS.search(text) is not None


def verdict(occurrence: Occurrence, ui_layer: bool) -> str:
    """Return whether one occurrence fails the guard, passes, or is exempt.

    @param occurrence: the classified occurrence (Occurrence)
    @param ui_layer: whether its file is in the UI layer (bool)
    @return: "fail", "exempt" or "pass" (str)
    """
    is_name = occurrence.context in MARKUP_CONTEXTS or (
        occurrence.context in CODE_CONTEXTS
        and (occurrence.word == FIRST_WORD or ui_layer))
    if not is_name:
        return "pass"
    if occurrence.context == "string-key" and (occurrence.path, occurrence.name) in EXEMPTIONS:
        return "exempt"
    return "fail"


def scan(files) -> list:
    """Return every occurrence in the given files with its verdict.
    Logic: judges each occurrence alone, then fails every site of a kept key whose number of
    sites in the given files differs from its exemption's count. A key with no site in them
    has no row to fail, so test_every_exemption_still_names_a_kept_key owns the zero count.

    @param files: (repository-relative path, text) pairs (iterable)
    @return: (Occurrence, ui_layer, verdict) triples (list of tuple)
    """
    rows = []
    for path, text in files:
        ui_layer = in_ui_layer(path, text)
        for occurrence in occurrences(path, text):
            rows.append((occurrence, ui_layer, verdict(occurrence, ui_layer)))
    # each kept key -> the number of sites the given files use it at
    sites = Counter((row.path, row.name) for row, _layer, outcome in rows if outcome == "exempt")
    # a kept key at any other number of sites than its exemption counts is a changed name
    off_count = {key for key, count in sites.items() if count != EXEMPTIONS[key][0]}
    return [(row, layer, "fail" if outcome == "exempt" and (row.path, row.name) in off_count
             else outcome)
            for row, layer, outcome in rows]


def _shipped_texts():
    """Yield every shipped file as (repository-relative path, text).

    @return: a generator of (str, str) pairs (generator)
    """
    for path in _shipped_paths():
        yield (path.relative_to(REPO).as_posix(),
               path.read_text(encoding="utf-8", errors="replace"))


def _report(rows) -> str:
    """Return the failing occurrences as report lines, the retired words masked.

    @param rows: (Occurrence, ui_layer, verdict) triples (list)
    @return: one "path:line:column context name" line per failure (str)
    """
    return "\n".join(f"{row.path}:{row.line}:{row.column} {row.context} {row.masked_name()}"
                     for row, _layer, outcome in rows if outcome == "fail")


def test_no_shipped_ui_name_carries_a_retired_kind_word():
    """THE GUARD: no shipped markup name, and no UI-layer code name, carries a retired word."""
    files = list(_shipped_texts())
    assert len(files) > 50, f"only {len(files)} shipped files read -- the walk is broken"
    rows = scan(files)
    failures = _report(rows)
    assert not failures, (
        "A shipped UI name carries a retired kind word (W1 / W2 below). Name the object in "
        "the product's own words -- panel, jump, chip -- or, for a published key, add an "
        "exact exemption with its number of sites and its reason. A kept key listed here "
        "has gained or lost a site:\n" + failures)


def test_every_exemption_still_names_a_kept_key():
    """An exemption that no shipped occurrence uses any more is removed, not left to drift."""
    used = {(row.path, row.name) for row, _layer, outcome in scan(_shipped_texts())
            if outcome == "exempt"}
    assert set(EXEMPTIONS) - used == set()


# script lines that use a kept key's literal at a site its exemption does not count
KEPT_KEY_NEW_SITES = [
    "document.body.classList.add('%ss');" % FIRST_WORD,
    "document.getElementById('%ss');" % FIRST_WORD,
]


@pytest.mark.parametrize("script_line", KEPT_KEY_NEW_SITES, ids=["class-list", "element-id"])
def test_a_kept_key_used_at_a_new_site_in_its_own_file_fails(script_line):
    """A kept key's literal at one site more than its exemption counts fails, even in its own file."""
    shell = (REPO / "ambitgraph" / "shell.py").read_text(encoding="utf-8")
    prefix = '\n\nPLANTED_JS = """\n'
    planted = shell + prefix + script_line + '\n"""\n'
    # the planted script line's 1-based number: the newlines before it, plus one
    line = planted.count("\n", 0, len(shell) + len(prefix)) + 1
    rows = scan([("ambitgraph/shell.py", planted)])
    assert any(row.line == line and outcome == "fail" for row, _layer, outcome in rows), (
        [(row.line, row.context, row.masked_name(), outcome) for row, _layer, outcome in rows
         if row.line == line])


def test_a_kept_key_at_fewer_sites_than_its_exemption_counts_fails():
    """A kept key's literal at fewer sites than its exemption counts fails: the count is exact."""
    rows = scan([("ambitgraph/portal.py", "KEYS = {'%ss'}\n" % SECOND_WORD)])
    assert [outcome for _row, _layer, outcome in rows] == ["fail"], _report(rows)


@pytest.mark.parametrize("path", sorted({path for path, _literal in EXEMPTIONS}))
def test_each_file_holding_a_kept_key_passes_as_shipped(path):
    """Control: each file holding a kept key passes as shipped, so a planted site is what fails."""
    rows = scan([(path, (REPO / path).read_text(encoding="utf-8"))])
    assert [row for row in rows if row[2] == "fail"] == [], _report(rows)


def test_a_scan_of_one_file_judges_only_that_files_kept_keys():
    """A scan given one file counts only that file's kept keys, so a subset never fails another's."""
    shell = (REPO / "ambitgraph" / "shell.py").read_text(encoding="utf-8")
    rows = scan([("ambitgraph/shell.py", shell)])
    assert {row.path for row, _layer, _outcome in rows} == {"ambitgraph/shell.py"}
    assert [row for row in rows if row[2] == "fail"] == [], _report(rows)


PLANTED_NAMES = [
    # (file name, text, the context the planted occurrence must read as)
    ("page.py", 'HTML = \'<div class="cp-%s">x</div>\'\n' % SECOND_WORD, "markup-class"),
    ("page.py", 'HTML = \'<div id="%s-row">x</div>\'\n' % SECOND_WORD, "markup-id"),
    ("page.py", 'HTML = \'<a class="x" data-%s="nav">x</a>\'\n' % FIRST_WORD,
     "data-attribute"),
    ("page.py", 'HTML = \'<a class="x" data-ui-kind="%s">x</a>\'\n' % SECOND_WORD,
     "data-value"),
    ("look.css", ".cp-%s { color: red; }\n" % SECOND_WORD, "css-name"),
    ("page.py", 'PAGE_CSS = """\n.%s__hd { color: red; }\n"""\nX = \'<p class="x">\'\n'
     % SECOND_WORD, "css-name"),
    ("app.js", "document.querySelector('.cp-%s');\n" % SECOND_WORD, "selector"),
    ("page.py", "def _%s(key):\n    return '<p class=\"x\">'\n" % SECOND_WORD,
     "identifier"),
    ("page.py", "X = '<p class=\"x\">'\nKEYS = {'%ss'}\n" % SECOND_WORD, "string-key"),
    ("app.js", "var %ss = [];\n" % SECOND_WORD, "identifier"),
    ("page.py", 'PAGE_JS = """\nvar %ss = [];\n"""\nX = \'<p class="x">\'\n' % SECOND_WORD,
     "identifier"),
    ("tools_free.py", "%s_count = 3\n" % FIRST_WORD, "identifier"),
    ("tools_free.py", "label = 'lib-fam%s row'\n" % FIRST_WORD, "string-name"),
    ("ambitgraph/portal.py", "KEYS = {'%s_limit'}\n" % SECOND_WORD, "string-key"),
    # inside an f-string's {...}: a bare identifier, a string that is one bare name, and a
    # compound name inside a longer string are each still a name
    ("tools_free.py", "label = f\"{%s_count} shown\"\n" % FIRST_WORD, "identifier"),
    ("tools_free.py", "label = f\"{row['%ss']} shown\"\n" % FIRST_WORD, "string-key"),
    ("tools_free.py", "label = f\"{pick('lib-fam%s row')} shown\"\n" % FIRST_WORD, "string-name"),
]


@pytest.mark.parametrize("file_name, text, context", PLANTED_NAMES)
def test_the_guard_reds_on_a_planted_name_in_each_context(file_name, text, context):
    """A name planted in any guarded context reads as that context, and fails."""
    rows = [row for row in scan([(file_name, text)]) if row[2] == "fail"]
    assert [row[0].context for row in rows] == [context], _report(scan([(file_name, text)]))


INNOCENT_TEXTS = [
    ("page.py", "# a %s of prose in a comment\nX = '<p class=\"x\">'\n" % SECOND_WORD),
    ("page.py", 'def f():\n    """Return the %s list, in prose."""\n    return \'<p class="x">\'\n'
     % SECOND_WORD),
    ("page.py", "X = '<p class=\"x\">Show every %s on this screen</p>'\n" % SECOND_WORD),
    ("page.py", "X = '<p class=\"x\" style=\"display:%s\">'\n" % SECOND_WORD),
    ("look.css", ".x { display: inline-%s; }\n/* a %s */\n" % (SECOND_WORD, SECOND_WORD)),
    ("app.js", "el.scrollIntoView({ behavior: 'smooth', %s: 'center' });\n" % SECOND_WORD),
    ("app.js", "el.style.display = '%s'; // a %s\n" % (SECOND_WORD, SECOND_WORD)),
    ("scanner.py", "def skip_%s_comment(text):\n    return text\n" % SECOND_WORD),
    ("page.py", "hostile = '<p class=\"x\">'\n"),
    ("guide.md", "Every %s and %s on the page.\n" % (FIRST_WORD, SECOND_WORD)),
    # the nouns a sentence hands its word chooser inside an f-string's {...} are prose
    ("tools_free.py", "def said(n):\n    return f\"{n} {count_word(n, 'screen %s', 'screen %ss')} shown\"\n"
     % (FIRST_WORD, FIRST_WORD)),
]


@pytest.mark.parametrize("file_name, text", INNOCENT_TEXTS)
def test_the_guard_passes_prose_platform_keywords_and_the_scanners_own_sense(file_name, text):
    """Prose, the browser's keywords, an English holder and a code-analysis name all pass."""
    rows = scan([(file_name, text)])
    assert [row for row in rows if row[2] == "fail"] == [], _report(rows)


# names handed to the page by script, by script text in any Python string, or by an inline
# handler: (test id, file name, text, the context the planted name must read as)
SCRIPT_PLANTED_NAMES = [
    ("js-class-name", "app.js", "row.className = 'lib-row %s';\n" % FIRST_WORD, "markup-class"),
    ("js-set-class", "app.js", "row.setAttribute('class', 'lib-row %s');\n" % SECOND_WORD,
     "markup-class"),
    ("js-set-data", "app.js", "row.setAttribute('data-kind', 'a %s');\n" % SECOND_WORD,
     "data-value"),
    ("script-constant-class-name", "page.py",
     'PAGE_JS = """\nrow.className = \'lib-row %s\';\n"""\nX = \'<p class="x">\'\n' % FIRST_WORD,
     "markup-class"),
    ("script-by-content", "page.py",
     '_PLANT_SCRIPT = "document.getElementById(\'%s\').hidden = true;"\nX = \'<p class="x">\'\n'
     % FIRST_WORD, "string-key"),
    ("script-by-content-class-list", "page.py",
     '_PLANT_SCRIPT = "document.body.classList.add(\'%s\');"\nX = \'<p class="x">\'\n'
     % FIRST_WORD, "markup-class"),
    ("handler", "page.py",
     'X = """<button class="x" onclick="show(\'%s\')">go</button>"""\n' % FIRST_WORD,
     "string-key"),
    ("handler-class-list", "page.py",
     'X = """<button class="x" onclick="this.classList.toggle(\'%s\')">go</button>"""\n'
     % FIRST_WORD, "markup-class"),
    ("js-class-name-append", "app.js", "row.className += ' lib-row %s';\n" % FIRST_WORD,
     "markup-class"),
    ("js-class-list-remove", "app.js",
     "row.classList.remove(on ? 'is-on %s' : 'lib-row');\n" % FIRST_WORD, "markup-class"),
    ("js-class-list-replace", "app.js",
     "row.classList.replace('lib-row', 'lib-row %s');\n" % FIRST_WORD, "markup-class"),
    ("js-set-id", "app.js", "row.setAttribute('id', 'row %s');\n" % FIRST_WORD, "markup-id"),
    # a statement continued on a later line, a handler value that starts on its next line, and a
    # class list in a template literal whose later part follows a ${...} expression
    ("js-class-name-next-line", "app.js", "row.className =\n    'lib-row %s';\n" % FIRST_WORD,
     "markup-class"),
    ("js-set-class-next-line", "app.js",
     "row.setAttribute('class',\n    'lib-row %s');\n" % SECOND_WORD, "markup-class"),
    ("handler-next-line", "page.py",
     'X = """<button class="x" onclick="\n    this.classList.toggle(\'%s\')">go</button>"""\n'
     % FIRST_WORD, "markup-class"),
    ("js-class-name-template", "app.js", "row.className = `lib-row ${on} %s`;\n" % FIRST_WORD,
     "markup-class"),
]

# each strong sign of script, held ALONE in a string with no script name and no markup:
# (the sign's id, the script with its quoted name, the context that name must read as)
SCRIPT_SIGN_ALONE = [
    ("document", "document.title = '%s';", "string-key"),
    ("window", "window.name = '%s';", "string-key"),
    ("function", "function (pick) { return '%s'; }", "string-key"),
    ("function-no-brace", "pick(function(row) '%s');", "string-key"),
    ("var", "var pick = '%s';", "string-key"),
    ("let", "let pick = '%s';", "string-key"),
    ("const", "const pick = '%s';", "string-key"),
    ("arrow", "pick(row => '%s');", "string-key"),
    ("add-event-listener", "row.addEventListener('%s', go);", "string-key"),
    ("query-selector", "row.querySelector('%s');", "string-key"),
    ("query-selector-all", "row.querySelectorAll('%s');", "string-key"),
    ("get-element-by-id", "row.getElementById('%s');", "string-key"),
    ("set-attribute", "row.setAttribute('title', '%s');", "string-key"),
    ("class-list", "row.classList.add('%s');", "markup-class"),
    ("class-name", "row.className = 'lib-row %s';", "markup-class"),
]
# each sign's script planted as a Python constant whose name says nothing about script
SCRIPT_PLANTED_NAMES += [
    ("script-sign-" + sign, "page.py",
     '_PLANT_SCRIPT = "%s"\nX = \'<p class="x">\'\n' % (script % FIRST_WORD), context)
    for sign, script, context in SCRIPT_SIGN_ALONE]


@pytest.mark.parametrize("file_name, text, context",
                         [plant[1:] for plant in SCRIPT_PLANTED_NAMES],
                         ids=[plant[0] for plant in SCRIPT_PLANTED_NAMES])
def test_the_guard_reds_on_a_name_handed_to_the_page_by_script(file_name, text, context):
    """A name in a class list or attribute set by script, in script text, or in a handler fails."""
    rows = [row for row in scan([(file_name, text)]) if row[2] == "fail"]
    assert [row[0].context for row in rows] == [context], _report(scan([(file_name, text)]))


# copy that script sets or that sits beside script, holding no retired name: (test id, file name, text)
SCRIPT_INNOCENT_TEXTS = [
    ("js-aria-label", "app.js", "row.setAttribute('aria-label', 'Open every %s');\n" % SECOND_WORD),
    ("js-text", "app.js", "row.textContent = 'Show every %s';\n" % SECOND_WORD),
    ("prose-with-a-period", "page.py",
     'TIP = "Open the document. Every %s is listed."\nX = \'<p class="x">\'\n' % SECOND_WORD),
    ("title-attribute", "page.py", 'X = \'<p class="x" title="every %s">\'\n' % SECOND_WORD),
    ("js-statement-ended", "app.js", "row.className = cls;\nrow.title = 'every %s';\n" % SECOND_WORD),
]


@pytest.mark.parametrize("file_name, text", [text[1:] for text in SCRIPT_INNOCENT_TEXTS],
                         ids=[text[0] for text in SCRIPT_INNOCENT_TEXTS])
def test_the_guard_passes_copy_set_by_or_beside_script(file_name, text):
    """Copy that script sets, prose with a period after a word, and a title attribute all pass."""
    rows = scan([(file_name, text)])
    assert [row for row in rows if row[2] == "fail"] == [], _report(rows)


def test_markup_holding_a_handler_is_read_as_markup_with_only_its_handler_as_script():
    """Markup holding a tag, a script marker and a handler reads its copy as copy, not as script."""
    text = ('X = """<p class="x">Every %s on the page</p>'
            '<button onclick="document.body.focus()">go</button>"""\n' % SECOND_WORD)
    rows = scan([("page.py", text)])
    assert [(row.context, outcome) for row, _layer, outcome in rows] == [("text", "pass")]


def test_the_guard_reds_on_a_name_planted_inside_a_copy_of_the_shell():
    """A planted helper name inside a copy of the real shell module is found at its own line."""
    shell = (REPO / "ambitgraph" / "shell.py").read_text(encoding="utf-8")
    planted = shell + "\n\ndef _planted_%s_html():\n    return ''\n" % SECOND_WORD
    line = planted.count("\n", 0, planted.index("def _planted_")) + 1
    rows = scan([("ambitgraph/shell.py", planted)])
    assert any(row.line == line and outcome == "fail" for row, _layer, outcome in rows)


def test_the_ui_layer_is_read_from_what_a_file_emits():
    """The shell is in the UI layer, a scanner module is not, and a code-analysis page is out."""
    shell = (REPO / "ambitgraph" / "shell.py").read_text(encoding="utf-8")
    symbols = (REPO / "ambitgraph" / "symbols.py").read_text(encoding="utf-8")
    merge = (REPO / "ambitgraph" / "merge.py").read_text(encoding="utf-8")
    assert in_ui_layer("ambitgraph/shell.py", shell)
    assert not in_ui_layer("ambitgraph/symbols.py", symbols)
    assert not in_ui_layer("ambitgraph/merge.py", merge)
    assert in_ui_layer("ambitgraph/portal.py", "")
    assert in_ui_layer("ambitgraph/omniscient_next/library.js", "")
