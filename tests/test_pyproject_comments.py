"""tests/test_pyproject_comments.py -- the comments of pyproject.toml name only files that ship.

pyproject.toml is read by people as well as by the build: its comments say why
a package or a data file ships. A comment that names a file names one the
distribution holds -- a file at the path given, or a file of that name inside a
distributed package -- so a stated reason never rests on a module that has left.
"""
import re

from _shipped import REPO, _shipped_paths

# a file name inside a comment: an optional folder path, a stem and one of the
# suffixes the packages and the repository root carry
NAMED_FILE = re.compile(r"(?<![\w.-])[\w./-]*[\w-]+\.(?:py|md|css|js|json|toml|cfg|in)\b")


def comment_text(toml_text):
    """The comments of a TOML file, one string per comment, without the "#".

    A "#" opens a comment only outside a quoted string, so a string value that
    holds the character is not read as one.

    @param toml_text: the file as written (str)
    @return: the comments in reading order (list of str)
    """
    comments = []
    for line in toml_text.splitlines():
        quote = None
        for position, char in enumerate(line):
            if quote:
                if char == quote:
                    quote = None
            elif char in "\"'":
                quote = char
            elif char == "#":
                comments.append(line[position + 1:])
                break
    return comments


def files_named(comments):
    """Every file name the comments carry.

    @param comments: comment strings (list of str)
    @return: the names, each once, in reading order (list of str)
    """
    names = []
    for comment in comments:
        for hit in NAMED_FILE.finditer(comment):
            if hit.group(0) not in names:
                names.append(hit.group(0))
    return names


def test_the_reader_takes_comments_and_leaves_strings():
    text = 'name = "a#b.py"  # see pkg/mod.py and notes.md\n# tail.css only\nplain = 1\n'
    assert comment_text(text) == [" see pkg/mod.py and notes.md", " tail.css only"]
    assert files_named(comment_text(text)) == ["pkg/mod.py", "notes.md", "tail.css"]


def test_every_file_a_pyproject_comment_names_ships():
    named = files_named(comment_text((REPO / "pyproject.toml").read_text(encoding="utf-8")))
    assert named, "no file name was found in any comment: the reader of comments broke"
    shipped_names = {path.name for path in _shipped_paths()}
    absent = [name for name in named
              if not (REPO / name).is_file() and name.rsplit("/", 1)[-1] not in shipped_names]
    assert not absent, (
        "pyproject.toml's comments name files the distribution does not hold: " + ", ".join(absent))
