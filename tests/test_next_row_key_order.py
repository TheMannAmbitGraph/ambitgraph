"""A symbol row's keys come out in one order, whatever the hash seed is.

WHY THIS EXISTS BESIDE THE PAGE-WIDE DETERMINISM PIN. The page is also
pinned byte-identical across two `PYTHONHASHSEED` values by the dialects suite,
and that pin sees this defect too. But its red names the whole rendered page: a
reader sees two documents that differ and has to find out where and why. This
one names the row.

THE DEFECT IT HOLDS, WHICH EXPLAINS THE SHAPE. A `SYMBOL_ROW_FIELDS` declared
as a frozenset is iterated in HASH ORDER, which differs between processes:
seeds 0, 1 and 2 give three different orders. The projection builds each row's
keys in the declaration's order, so the artifact would stop being
byte-identical across seeds.

Sorting the declaration at the consumer would be stable, but alphabetical and
therefore arbitrary. The declaration carries ITS OWN order, the one its arms
actually emit, so the sequence is meaningful as well as stable and the
consumer does not decide it. This pin holds both: the order is the same under
every seed, and it is the declaration's.

⛔ AND IT IS MEASURED IN SUBPROCESSES, NOT IN THIS ONE. A process has ONE hash
seed for its whole life, so an in-process check cannot see this at all: it would
compare the order against itself. A pin that asserted the order from inside one
process would pass whenever that seed happened to produce the expected sequence
and fail otherwise -- a pin whose verdict is drawn from the seed is not a pin.
That reasoning is why the subprocess harness stays although the declaration is
ordered: it is what makes the stability arm below mean anything.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Builds one row from a symbol carrying EVERY declared field, and prints the
# key order as JSON. Run once per seed, in its own process.
_SNIPPET = r"""
import json, sys
sys.path.insert(0, sys.argv[1])
from ambitgraph.symbols import SYMBOL_ROW_FIELDS
from ambitgraph.omniscient_next import _row_from_symbol

# every declared field present, so the order of the whole declaration shows
sym = {}
for field in SYMBOL_ROW_FIELDS:
    sym[field] = 3 if field == "line" else ("x" if field != "truncated" else True)
print(json.dumps({"keys": list(_row_from_symbol(sym)),
                  "declared": list(SYMBOL_ROW_FIELDS)}))
"""

SEEDS = ("0", "1", "2", "7")


def _row_keys_under(seed):
    env = dict(os.environ)
    env["PYTHONHASHSEED"] = seed
    proc = subprocess.run([sys.executable, "-c", _SNIPPET, str(ROOT)],
                          cwd=str(ROOT), capture_output=True, text=True,
                          encoding="utf-8", env=env, timeout=120)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_the_row_key_order_is_the_same_under_every_seed():
    """The property itself, across four seeds rather than two.

    Two seeds can agree by coincidence on a short set of names; four agreeing is
    not luck. The seeds are fixed values rather than random ones so a red is
    reproducible by the reader who receives it.
    """
    readings = {seed: _row_keys_under(seed) for seed in SEEDS}
    orders = {seed: tuple(r["keys"]) for seed, r in readings.items()}
    distinct = set(orders.values())
    assert len(distinct) == 1, (
        "the row's key order depends on the hash seed, so the page is not "
        "byte-identical between runs: %s"
        % "; ".join("seed %s -> %r" % (s, orders[s]) for s in SEEDS))


def test_the_order_is_the_declarations_own_order_and_not_an_accident():
    """THE POSITIVE COMPANION. Agreement across seeds is necessary and not
    sufficient: a projection that emitted ONE hand-typed key would also agree
    with itself under every seed. This asserts the order IS THE DECLARATION'S
    OWN ORDER, under the projection's rename — so the keys are the
    declaration's and so is their sequence.

    WHY NOT SORTED. A sorted key list is stable too, but the producer declares
    the order itself, in the order its arms actually emit — identity, then
    position, then detail — so the page can show the fields that way instead of
    alphabetically. Sorted is not the claim; the declaration is.

    The two are genuinely different assertions and not a rewording: a
    projection that sorted the keys would satisfy a sorted claim and fail this
    one.
    """
    reading = _row_keys_under(SEEDS[0])
    renames = {"signature": "sig"}
    expected = [renames.get(f, f) for f in reading["declared"]]
    assert reading["keys"] == expected, (
        "the row's keys are not the declaration in its own order:\n"
        "  emitted  %r\n  expected %r" % (reading["keys"], expected))


def test_the_fixture_carried_every_declared_field():
    """⛔ THE CONTROL. Both arms above are satisfied by a row built from a
    symbol that happened to carry one field: a one-key order is stable under
    every seed and trivially equals its own sorted form. If the fixture stops
    provoking the whole declaration, THIS reds — and the arms above keep their
    meaning instead of quietly measuring nothing."""
    reading = _row_keys_under(SEEDS[0])
    assert len(reading["keys"]) == len(reading["declared"]), (
        "the fixture provoked %d of %d declared fields, so the order arms "
        "above are measuring a subset: %r"
        % (len(reading["keys"]), len(reading["declared"]), reading["keys"]))
    assert len(reading["declared"]) >= 5, (
        "only %d fields are declared at all, which is fewer than this page has "
        "always carried -- check the declaration before trusting the arms"
        % len(reading["declared"]))
