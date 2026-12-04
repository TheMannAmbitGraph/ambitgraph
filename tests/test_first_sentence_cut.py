"""A doc's first sentence longer than the cap is cut at a word boundary and
marked with a trailing ellipsis inside the cap, so every reader can tell
a cut doc from a short one and never shows a partial word.
"""
from ambitgraph.symbols import _first_sentence, extract_desc

_CAP = 200
_DESC_CAP = 240


def test_a_long_first_sentence_ends_on_a_whole_word_and_is_marked():
    """A 250-character sentence of whole words comes back within the cap,
    ending in the ellipsis, and every word before it is one of the
    sentence's own words."""
    words = [f"word{index:03d}" for index in range(40)]
    sentence = " ".join(words) + "."
    assert len(sentence) > 250
    doc = _first_sentence(sentence)
    assert len(doc) <= _CAP
    assert doc.endswith("…")
    kept = doc[:-1].split(" ")
    assert kept == words[:len(kept)]


def test_a_first_sentence_within_the_cap_is_unchanged():
    """A sentence that fits, including one of exactly the cap's length, is
    returned as it was, with no ellipsis."""
    short = "Add one to the number."
    assert _first_sentence(short) == short
    exact = ("x" * (_CAP - 1)) + "."
    assert _first_sentence(exact) == exact


def test_a_file_description_is_cut_on_a_whole_word_and_marked():
    """A file's own description, the other reader of the same rule, is cut
    the same way: within its cap, ending on a whole word and the ellipsis,
    with every kept word one of the description's own."""
    words = [f"word{index:03d}" for index in range(60)]
    desc = extract_desc('"""' + " ".join(words) + '"""\n', ".py")
    assert len(desc) <= _DESC_CAP
    assert desc.endswith("…")
    kept = desc[:-1].split(" ")
    assert kept == words[:len(kept)]


def test_a_short_file_description_is_unchanged():
    """A description that fits its cap is returned as it was."""
    assert extract_desc('"""Reads the run and draws it."""\n', ".py") == \
        "Reads the run and draws it."


def test_a_long_run_with_no_space_is_cut_and_still_marked():
    """A sentence that is one long token has no word boundary to cut back
    to: it is cut inside the token, and the ellipsis says so."""
    doc = _first_sentence("a" * 300)
    assert len(doc) == _CAP
    assert doc == "a" * (_CAP - 1) + "…"
