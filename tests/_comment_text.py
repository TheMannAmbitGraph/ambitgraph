"""The comments and docstrings of the files below tests/, for the guards that hold the test tree to the rules a
published file meets.

Logic: a Python file is read with tokenize for its comments and with ast for its module, class and function
docstrings; a Markdown file is a document, read whole; every other file is handed to the product's own comment
blanker (ambitgraph.symbols.blank_comments_only), and the characters it blanks are that file's comments. A file
kind the blanker has no comment syntax for (plain text, JSON) holds test data and no comments, so it yields none.
A leading byte-order mark is dropped before reading, so a file that starts with one is read like any other.
"""
import ast
import io
import os
import re
import tokenize
from pathlib import Path

from ambitgraph.symbols import blank_comments_only

#: the repository root: this file sits in tests/, one level below it
REPO = Path(__file__).resolve().parent.parent
#: the byte-order mark some sample files start with on purpose
BYTE_ORDER_MARK = "﻿"
#: the kinds read as documents, whose whole text is the author's prose
DOCUMENT_SUFFIXES = (".md",)
# the prefix letters and the quote run that open a Python string literal
STRING_OPENER = re.compile(r"[rRbBuUfF]*(\"\"\"|'''|\"|')")


def files_below_tests(root=REPO):
    """Return every file below root/tests, outside a __pycache__ folder, as a path from the root.

    @param root: the checkout root (Path)
    @return: the paths with forward slashes, sorted (list of str)
    """
    return sorted(path.relative_to(root).as_posix() for path in (root / "tests").rglob("*")
                  if path.is_file() and "__pycache__" not in path.parts)


def read_text(root, relative):
    """Return a file's text, decoded as UTF-8 with a bad byte replaced and a leading byte-order mark dropped.

    @param root: the checkout root (Path)
    @param relative: the file's path from the root (str)
    @return: the text, whose line numbers are the file's own (str)
    """
    text = (root / relative).read_bytes().decode("utf-8", errors="replace")
    return text[len(BYTE_ORDER_MARK):] if text.startswith(BYTE_ORDER_MARK) else text


def _docstring_nodes(tree):
    """Yield the docstring expression of the module and of every class and function in it.

    @param tree: a parsed module (ast.Module)
    @return: the string constants that are docstrings (iterator of ast.Constant)
    """
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
                    and isinstance(first.value.value, str)):
                yield first.value


def _python_regions(text):
    """Return a Python file's comments and docstrings as (first line, text) pairs.

    Logic: each comment token is one region, from its "#" to the line's end; each docstring is the source lines
    its literal spans, so a docstring's line numbers are the file's own. A file that does not tokenize or parse
    is handed to the blanker instead.

    @param text: the file's text (str)
    @return: the regions in line order, or None when the file does not read as Python (list of tuple or None)
    """
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
        tree = ast.parse(text)
    except (SyntaxError, tokenize.TokenError, ValueError):
        return None
    regions = [(token.start[0], token.string) for token in tokens if token.type == tokenize.COMMENT]
    # each docstring as its literal's own source text from the line it starts on, the prefix and quotes that
    # open and close it turned into spaces, so a reader pairing quote marks sees only the text inside
    for node in _docstring_nodes(tree):
        segment = ast.get_source_segment(text, node) or ""
        opener = STRING_OPENER.match(segment)
        if opener:
            width, quote = opener.end(), len(opener.group(1))
            segment = " " * width + segment[width:len(segment) - quote] + " " * quote
        regions.append((node.lineno, segment))
    return sorted(regions)


def _blanked_regions(relative, text):
    """Return the comments the product's blanker finds in a file, one region per run of commented lines.

    Logic: every character the blanker turns into a space is a comment character; each line keeps those and
    turns the rest into spaces, and lines in a row that hold a comment character form one region.

    @param relative: the file's path, whose extension picks the comment syntax (str)
    @param text: the file's text (str)
    @return: (first line, text) per region (list of tuple)
    """
    try:
        blanked = blank_comments_only(os.path.splitext(relative)[1].lower(), text, allow_unknown=True)
    except ValueError:
        return []
    if len(blanked) != len(text):
        return []
    regions, current, start = [], [], 0
    offset = 0
    for number, line in enumerate(text.split("\n"), 1):
        kept = "".join(char if blanked[offset + index] != char else " " for index, char in enumerate(line))
        offset += len(line) + 1
        if kept.strip():
            if not current:
                start = number
            current.append(kept)
        elif current:
            regions.append((start, "\n".join(current)))
            current = []
    if current:
        regions.append((start, "\n".join(current)))
    return regions


def comment_regions(relative, text):
    """Return the comments and docstrings of one file below tests/.

    @param relative: the file's path from the root, whose extension picks how it is read (str)
    @param text: the file's text, as read_text returns it (str)
    @return: (first line, text) per comment, docstring or document, in line order (list of tuple)
    """
    if relative.lower().endswith(DOCUMENT_SUFFIXES):
        return [(1, text)]
    if relative.lower().endswith(".py"):
        regions = _python_regions(text)
        if regions is not None:
            return regions
    return _blanked_regions(relative, text)


def region_lines(regions):
    """Return each line of each region with its line number in the file.

    @param regions: (first line, text) pairs as comment_regions returns them (list of tuple)
    @return: (line number, line text) pairs (list of tuple)
    """
    return [(start + offset, line) for start, region in regions for offset, line in enumerate(region.split("\n"))]
