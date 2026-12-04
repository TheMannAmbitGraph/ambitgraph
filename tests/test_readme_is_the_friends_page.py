"""The README is the page a friend reads after `pip install`, and one of its
headings is now a contract.

IN PLAIN WORDS: the release note that ships beside the package is COPIED out of
this README at build time, so if somebody renames one heading the note goes out
empty and nobody notices until a friend reads it.

WHY THIS PIN EXISTS AND IS NOT SPECULATIVE: that heading has already been
renamed once — it was "## What this version does" until half its content turned
out to be what the version does NOT do. So the drift is demonstrated, not
imagined, and the failure is silent: an extractor that finds no heading yields an empty note, and
an empty release note looks like a release with nothing to declare.

WHAT IS NOT PINNED HERE, and why, so the gap is known rather than assumed
covered: thirteen source blocks are NOT checked verbatim by this file.
Their only authority lives outside this repository, in the sales folder, and a
test that reaches across to a path outside the tree fails on a fresh clone and
on any machine that lays the folders out differently. Retyping those sentences
into a test to check the README against them would defeat the whole point of
generating the page from that file. So this pin covers the machine-readable
contract; those words are protected by never being keyed in the first place.
"""
import re
from pathlib import Path

import pytest

README = Path(__file__).resolve().parents[1] / "README.md"
RELEASE_NOTE_HEADING = "## In this version"


@pytest.fixture(scope="module")
def readme():
    assert README.exists(), "the package page is missing: %s" % README
    return README.read_text(encoding="utf-8")


def test_the_release_note_heading_the_build_copies_from_still_exists(readme):
    """GIT copies the block under this heading into the release-note file beside the
    wheel. One source, two places, so they cannot disagree — which only holds
    while the heading the copy keys on is still here."""
    assert RELEASE_NOTE_HEADING in readme, (
        "the build copies the release note out of the block under %r; renaming "
        "it silently empties the note" % RELEASE_NOTE_HEADING)


def test_the_release_note_block_is_not_empty(readme):
    """The heading surviving is not the same as the block surviving. An
    extractor keyed on a heading with nothing under it reports success and
    writes nothing — the failure this pin actually exists for."""
    body = readme.split(RELEASE_NOTE_HEADING, 1)[1]
    body = re.split(r"\n## ", body, maxsplit=1)[0].strip()
    assert len(body) > 80, "the release-note block is empty or near-empty: %r" % body[:80]


def test_the_page_names_the_two_commands_a_friend_types(readme):
    """The whole cake is two commands. A page that describes the product and
    never shows them is the defect this rewrite fixed — the previous README
    documented a source checkout and never mentioned `ambit map`."""
    assert "pip install ambitgraph" in readme
    assert "ambit map <folder>" in readme


def test_the_page_carries_no_version_number(readme):
    """A version on the page is a claim that ages the moment the next one
    ships, and this page is the package's permanent front door."""
    assert not re.search(r"\b\d+\.\d+\.\d+\b", readme), \
        re.findall(r"\b\d+\.\d+\.\d+\b", readme)


def test_the_page_carries_no_absolute_paths(readme):
    """Anything shipped to a stranger that names a developer's machine is a
    leak, and a Windows path in a README is the easiest one to write by
    accident."""
    assert not re.search(r"[A-Za-z]:\\\\|[A-Za-z]:/", readme)
