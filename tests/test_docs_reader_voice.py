"""tests/test_docs_reader_voice.py -- the shipped documents speak to the reader as "you".

The documents a reader gets with the package -- the README, the root documents
MANIFEST.in includes in the source archive, and the Markdown files inside the
distributed packages -- address the reader in the second person. A first-person
word, singular or plural, outside quotation marks and outside code is the author
speaking; these tests hold every such document to none.

Quoted text and code are left out on purpose: a prompt the product composes in
the user's voice, a sentence a user might type, a command and a path are not
the document's own voice.

The test tree is published beside the packages, so the comments and docstrings
of every file below tests/ are held to the same words, read the same way: a
word the product itself uses, such as the "ours" of a comparison it draws, is
quoted or set as code, and is then the product's voice, not the author's.
"""
import re
import tomllib

import pytest

from _comment_text import comment_regions, files_below_tests, read_text
from _shipped import REPO, _shipped_paths

# The first person, singular and plural, as whole words. The pronoun "I" is
# upper case only and a slash on either side keeps "I/O" out; "us" is never
# all upper case, which keeps the country's abbreviation out.
FIRST_PERSON = re.compile(
    r"(?<![\w/])(?:I|[Mm]e|[Mm]y|[Mm]ine|[Mm]yself|[Ww]e|[Uu]s|[Oo]urs?|[Oo]urselves)(?![\w/])")
# a fenced block: an opening fence line, anything, and the closing fence line
FENCED_BLOCK = re.compile(r"^(```|~~~).*?^\1[^\n]*$", re.S | re.M)
# an inline code span, one or two backticks, on one line
CODE_SPAN = re.compile(r"(`{1,2})[^`\n]+?\1")
# the destination of a Markdown link: the round brackets after the square ones
LINK_TARGET = re.compile(r"(?<=\])\([^)\n]*\)")
# a quoted stretch inside one paragraph, in straight or curly double quotes
CURLY_OPEN, CURLY_CLOSE = chr(0x201C), chr(0x201D)
QUOTED = re.compile(r"\"[^\"]*\"|" + CURLY_OPEN + "[^" + CURLY_CLOSE + "]*" + CURLY_CLOSE)
PARAGRAPH_BREAK = re.compile(r"\n[ \t]*\n")


def _blank(match):
    """The matched text with every character but a line break made a space.

    @param match: one match of a pattern above (re.Match)
    @return: text of the same length and the same line breaks (str)
    """
    return re.sub(r"[^\n]", " ", match.group(0))


def own_voice(text):
    """A document's text with code, link destinations and quoted stretches blanked.

    Line numbers survive: every blanked character becomes a space and every
    line break stays where it was. Quotes are paired inside one paragraph, so
    a quotation that wraps over lines is blanked whole and an unpaired quote
    mark blanks nothing.

    @param text: the document as written (str)
    @return: the text the document says in its own voice (str)
    """
    text = FENCED_BLOCK.sub(_blank, text)
    text = CODE_SPAN.sub(_blank, text)
    text = LINK_TARGET.sub(_blank, text)
    pieces = []
    position = 0
    for gap in PARAGRAPH_BREAK.finditer(text):
        pieces.append(QUOTED.sub(_blank, text[position:gap.start()]))
        pieces.append(gap.group(0))
        position = gap.end()
    pieces.append(QUOTED.sub(_blank, text[position:]))
    return "".join(pieces)


def first_person_words(text):
    """Every first-person word a document says in its own voice.

    @param text: the document as written (str)
    @return: (line number, word) pairs in reading order (list)
    """
    voice = own_voice(text)
    return [(voice.count("\n", 0, hit.start()) + 1, hit.group(0))
            for hit in FIRST_PERSON.finditer(voice)]


def shipped_documents():
    """The Markdown documents a reader gets: the readme pyproject names, the
    documents MANIFEST.in includes, and the Markdown inside the packages.

    @return: paths relative to the repository root, sorted (list of str)
    """
    project = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    names = {project["project"]["readme"]}
    for line in (REPO / "MANIFEST.in").read_text(encoding="utf-8").splitlines():
        words = line.split()
        if len(words) == 2 and words[0] == "include" and words[1].endswith(".md"):
            names.add(words[1])
    for path in _shipped_paths():
        if path.suffix.lower() == ".md":
            names.add(path.relative_to(REPO).as_posix())
    return sorted(names)


@pytest.mark.parametrize("text, expected", [
    ("## Can my code leave this machine?\n", [(1, "my")]),
    ("First line.\n\nSecond, where I decide.\n", [(3, "I")]),
    ("It is mine, said nobody.\n", [(1, "mine")]),
    ("The corpus holds none, and we say so in our notes.\n", [(1, "we"), (1, "our")]),
    ("Teams in the US read the same page.\n", []),
    ("The prompt opens \"I am looking at this screen\" and goes on.\n", []),
    ("The prompt opens \"I am looking\nat my screen\" and goes on.\n", []),
    ("One \" mark alone hides nothing from me.\n", [(1, "me")]),
    ("Run `ambit scan my-repo --out scans/my` first.\n", []),
    ("```\nambit scan my-repo\n```\nThen read on.\n", []),
    ("See [the guide](docs/my-guide.md) and the I/O notes.\n", []),
    ("Your code stays on your machine; you choose what leaves it.\n", []),
])
def test_the_reader_finds_the_author_speaking_and_passes_quotes_and_code(text, expected):
    assert first_person_words(text) == expected


def test_the_documents_read_are_the_ones_that_ship():
    documents = shipped_documents()
    for name in ("README.md", "QUICKSTART.md", "DATA-FLOW.md", "ADDING-A-PACK.md"):
        assert name in documents, f"{name} ships and is not among the documents read"
    inside_packages = [name for name in documents if "/" in name]
    assert inside_packages, "no Markdown file inside a distributed package was found"
    for name in documents:
        assert (REPO / name).is_file(), f"{name} is named as shipped and is not a file"


@pytest.mark.parametrize("name", shipped_documents())
def test_a_shipped_document_never_speaks_in_the_first_person(name):
    found = first_person_words((REPO / name).read_text(encoding="utf-8"))
    assert not found, (
        f"{name} speaks in the first person outside quotes and code at "
        + ", ".join(f"line {line} ({word!r})" for line, word in found))


def comment_first_person(relative, text):
    """Every first-person word one file's comments and docstrings say in their own voice.

    Logic: each comment, docstring or document the shared reader finds is read
    as a document of its own by first_person_words, and its line numbers are
    moved to the file's own.

    @param relative: the file's path from the repository root (str)
    @param text: the file's text (str)
    @return: (line number, word) pairs in reading order (list)
    """
    return [(start + line - 1, word) for start, region in comment_regions(relative, text)
            for line, word in first_person_words(region)]


def first_person_below_tests(root=REPO, only=None):
    """Every first-person word in the comments and docstrings below root/tests.

    @param root: the checkout root (Path)
    @param only: paths from the root to read; None reads every file (collection of str or None)
    @return: (path, line, word) per word, and the count of files read (tuple of list and int)
    """
    found, read = [], 0
    for relative in files_below_tests(root):
        if only is None or relative in only:
            read += 1
            found += [(relative, line, word)
                      for line, word in comment_first_person(relative, read_text(root, relative))]
    return found, read


def test_no_comment_or_docstring_below_tests_speaks_in_the_first_person():
    """Every comment and docstring below tests/ speaks in the file's plain voice."""
    found, read = first_person_below_tests()
    assert read > 400, f"only {read} files read below tests/, so the walk is broken"
    assert not found, (
        "a comment or docstring below tests/ speaks in the first person outside quotes and code:\n  "
        + "\n  ".join(f"{path}:{line}  R-b  {word}" for path, line, word in found))


def _plant(root, relative, text):
    """Write one file below a temporary checkout root, its folders made."""
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")


def test_the_tree_reader_finds_the_author_in_comments_and_docstrings_only(tmp_path):
    """Comments and docstrings of every kind are read, test data is not, and a
    quoted or code-set product word passes."""
    _plant(tmp_path, "tests/test_planted.py", (
        '"""The module docstring, where ' + 'we decide."""\n'
        "# a comment about " + "our tree\n"
        'VALUE = "' + 'we are data"\n'
        '# the daemon\'s "ours" test, and `us` as code\n'
        "def f():\n"
        '    """First line.\n'
        "\n"
        "    Second line, where " + 'I wrote it."""\n'))
    _plant(tmp_path, "tests/fixtures/sample/app.js", "// " + "my note\nvar x = 1;\n")
    _plant(tmp_path, "tests/fixtures/sample/notes.txt", "we" + " keep data here\n")
    found, read = first_person_below_tests(tmp_path)
    assert read == 3
    assert found == [("tests/fixtures/sample/app.js", 1, "my"), ("tests/test_planted.py", 1, "we"),
                     ("tests/test_planted.py", 2, "our"), ("tests/test_planted.py", 8, "I")], found
