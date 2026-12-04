"""The screen carries every field the producer declares on a symbol row.

WHY THIS IS A PARTITION AND NOT A CHECKLIST. A projection that names its
fields by hand drops every declared field it does not name in SILENCE: nothing
fails, the page simply never shows it, and the next field any arm adds drops
exactly the same way. A checklist of names fixes the fields it lists and leaves
the CLASS open. So this pin asserts the two sets are EQUAL, in both directions,
and a field added to the producer reds it until the screen carries it.

⛔ THE POPULATION IS THE PRODUCER'S, WHICH IS WHAT KEEPS THIS HONEST. The
symbol fed in below has its KEYS taken from `SYMBOL_ROW_FIELDS` itself, not
from a list retyped here -- a fixture built from the belief under test agrees
with itself and proves nothing. Only the values are sentinels, and only the key
set is asserted. The code under test is the shipped `_function_rows`.

WHY THE DECLARATION CAN BE TRUSTED AS THE POPULATION: it is already pinned from
both ends by `tests/test_symbol_row_fields.py` -- against the source's own
write sites, and against what the arms emit for real inputs, so a field
declared-but-never-produced and a field produced-but-undeclared both red there.
This pin adds the third edge of the triangle: declared-but-never-CARRIED.

THE ONE RENAME, stated rather than silent: the producer calls it `signature`
and the screen calls it `sig`, and the page's readers use `sig`. Carrying
`signature` through would break every consumer and emitting both would be two
names for one fact, so the rename is explicit here and in the projection.

WHAT THIS PIN DOES NOT CLAIM: that the page DRAWS every field. This asserts the
PAYLOAD partition and nothing about the drawn surface.
"""
import pytest

from ambitgraph import symbols
from ambitgraph import omniscient_next

# the producer's name on the left, the screen's on the right; the only
# difference the partition tolerates, and it is here so a reader sees it
RENAMES = {"signature": "sig"}


def _expected_keys():
    """The declared set under the one rename -- derived, never retyped."""
    return {RENAMES.get(field, field) for field in symbols.SYMBOL_ROW_FIELDS}


def _callable_kind():
    """A kind the projection routes to `fns`, taken from the producer's own set.

    Hard-coding "function" here would pin this test to a spelling the producer
    is free to change; asking the producer which kinds are callable means the
    test follows it.
    """
    kinds = sorted(symbols.CALLABLE_KINDS)
    assert kinds, "the producer declares no callable kinds"
    return kinds[0]


def _project(symbol):
    """One symbol through the SHIPPED projection, with the lanes switched off.

    `lane=False` and `counts_available=False` take the path that needs no call
    lane and no recorded counts, so the row that comes back is the projection's
    own field copying and not a caller-state calculation.
    """
    fns, _others, _note, _unattributed = omniscient_next._function_rows(
        "pkg/mod.py", "python", False, [symbol], {}, {}, False, {}, {})
    assert len(fns) == 1, (
        "the projection returned %d rows for one callable symbol, so this pin "
        "is not reading what it thinks it is: %r" % (len(fns), fns))
    return fns[0]


def test_the_projection_carries_every_declared_field():
    """THE PARTITION, both directions, on a symbol built from the declaration."""
    symbol = {field: "SENTINEL-" + field for field in symbols.SYMBOL_ROW_FIELDS}
    symbol["kind"] = _callable_kind()          # so the row routes to fns
    symbol["line"] = 1                         # the projection sorts on it

    row = _project(symbol)
    expected = _expected_keys()
    got = set(row)

    dropped = expected - got
    invented = got - expected
    assert not dropped and not invented, (
        "THE SCREEN'S ROW AND THE PRODUCER'S DECLARATION DO NOT PARTITION.\n"
        "  declared-and-not-carried (dropped in silence): %r\n"
        "  carried-and-not-declared (invented or stale) : %r\n"
        "A field the producer records and the screen never names is invisible "
        "with nothing failing, which is the class this land closes."
        % (sorted(dropped), sorted(invented)))


def test_the_projection_copies_the_values_rather_than_only_the_keys():
    """THE POSITIVE COMPANION: equal key sets could be empty strings.

    Without this, a projection that named every declared field and wrote "" into
    every one of them would pass the partition. The sentinels prove the values
    travelled -- except for the one field whose name changes, which is checked
    through its new name.
    """
    symbol = {field: "SENTINEL-" + field for field in symbols.SYMBOL_ROW_FIELDS}
    symbol["kind"] = _callable_kind()
    symbol["line"] = 1

    row = _project(symbol)
    lost = []
    for field in symbols.SYMBOL_ROW_FIELDS:
        if field in ("kind", "line"):
            continue                           # overwritten above on purpose
        key = RENAMES.get(field, field)
        if row.get(key) != "SENTINEL-" + field:
            lost.append((field, key, row.get(key)))
    assert not lost, (
        "the projection named these fields and did not carry their values, so "
        "the row is a shape without its contents: %r" % (lost,))


def test_the_one_rename_is_the_only_difference_between_the_two_names():
    """The rename is a deliberate, single exception and stays countable.

    A second rename added quietly would make the partition pass while a reader
    comparing the two vocabularies could no longer tell which name belonged to
    which side.
    """
    assert RENAMES == {"signature": "sig"}, (
        "the projection's rename map has grown; every rename is a place two "
        "names mean one fact, and each one needs its own stated reason: %r"
        % (RENAMES,))
    assert "signature" in symbols.SYMBOL_ROW_FIELDS, (
        "the producer no longer declares `signature`, so the rename is stale "
        "and the screen's `sig` now names nothing the producer records")
