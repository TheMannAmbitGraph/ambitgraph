"""The front door — what the product opens on, served and exported.

The map opens on its own screen, one page carrying the whole map, rather than
on whichever file has the most connections: a landing picked by connection
count is a DEGREE RANKING, not a choice. The top of that ranking is easily a
package __init__.py or a type-declaration file, which is not where anyone
starts reading, and a tie at the top means one edge either way changes what
the product opens on.
"""
from pathlib import Path

from ambit_map import registry as reg
from ambit_map import serve as srv


# ------------------------------------------------------------- served

def test_the_root_lands_on_the_library():
    """route() gives the root path its own answer, "redirect", which the
    handler serves as the map's own screen rather than a forward."""
    assert srv.route("/", "") == "redirect"


def test_the_root_sends_the_reader_nowhere_it_answers_itself():
    """The front door must not forward to another page, which would mean
    picking which one a reader lands on. The map has a screen of its own, so
    the root answers with it and forwards nobody."""
    import ambit_map.serve as s
    src = Path(s.__file__).read_text(encoding="utf-8")
    for onward in ('"Location": "/library"', '"Location": "/graph"'):
        assert onward not in src, "the root still forwards to " + onward
    assert "def served_screen" in src, "there is no screen for it to answer with"


def test_both_surfaces_cannot_drift_because_one_thing_draws_them():
    """A product that shows you something different depending on how you ran
    it is two products. Two surfaces kept in step by agreeing on a landing
    rest on a promise renewed every time either one changes.

    These two are the same page from the same producer: what a reader is
    served and what they save are one drawing asked for twice. Agreement is
    not something to maintain; it cannot be otherwise."""
    src = Path(srv.__file__).read_text(encoding="utf-8")
    drawn_by = src.count("orch.build_screen(")
    assert drawn_by >= 2, (
        "the served page and the saved file are not both drawn by the one "
        "producer, so they can disagree")


# --------------------------------------------------------------- voice

def test_the_once_greeting_describes_the_file_it_actually_wrote():
    """The greeting is what a person reads after saving a map, so it names
    what the map writes: one file whose controls work without a running map,
    never a landing on "the default seed" or a Library page among a
    directory of pages.

    A sentence that outlives the behaviour it describes is the defect this
    test exists for, so it asserts what is true rather than merely banning a
    stale wording."""
    for stale in ("default seed", "need the served map", "index.html"):
        assert stale not in reg.ONCE_GRAPH_NOTE, "still says: " + stale
    assert "one file" in reg.ONCE_GRAPH_NOTE
    assert "without a running map" in reg.ONCE_GRAPH_NOTE
