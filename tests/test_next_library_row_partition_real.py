"""The partition again, through a real scan instead of through one symbol.

WHY A SECOND PIN FOR THE SAME CLAIM. `test_next_library_row_partition.py`
drives the shipped projection with one symbol whose keys come from the
producer's declaration. That is exhaustive and it is not the real road: it
never proves an ARM records these fields, nor that they survive the scan, the
artifact and `build_data` on the way to the payload. This one scans a real
repository and reads the payload the page is built from.

⛔ AND IT CARRIES A POSITIVE CONTROL, BECAUSE WITHOUT ONE ITS RED IS
UNREADABLE. Several declared fields are CONDITIONAL -- `scope` from the Python
arm, `receiver` on a Go method whose receiver resolves to an owner, `truncated`
where a signature outruns the eight-line cap, and `trait`, `variants_held` and
`gates` from the Rust arm (a trait impl's method, an enum, a cfg-gated item). A
fixture without one of those languages would make this pin red for the
FIXTURE's silence and the message would accuse the screen. So the first test
asserts the SCAN ITSELF recorded every declared field, read from
`results/symbols.json`, and only then does the second test ask whether the
screen carried them. A red in the second is then the screen's, which is the
only way a failing pin is worth reading.

THE FIXTURE IS FOUR LANGUAGES ON PURPOSE and each file is here for fields a
single language cannot produce.
"""
import json
import pathlib

import pytest

from ambit_map import orchestrate as orch
from ambitgraph import symbols
from ambitgraph.omniscient_next import build_data

RENAMES = {"signature": "sig"}

# a signature that outruns the eight-line cap the producer documents, which is
# the only way to make an arm record `truncated`
_WIDE_PARAMS = ",\n".join("  a%d" % i for i in range(12))

FIXTURE_FILES = {
    # PYTHON -- a method inside a class, for `scope`; a module-level function
    # beside it, because the two sit at different visibilities
    "holder.py": (
        "class Holder:\n"
        "    def inside(self, a):\n"
        '        """What the method does."""\n'
        "        return a\n"
        "\n"
        "\n"
        "def beside(b):\n"
        '    """What the function does."""\n'
        "    return b\n"
    ),
    # GO -- a method whose receiver resolves to a declared owner, for `receiver`
    "thing.go": (
        "package main\n"
        "\n"
        "type Thing struct{}\n"
        "\n"
        "func (t *Thing) Do(x int) int {\n"
        "\treturn x\n"
        "}\n"
    ),
    # JAVASCRIPT -- a signature spanning more than the cap, for `truncated`
    "wide.js": (
        "function wide(\n" + _WIDE_PARAMS + "\n) {\n  return 0;\n}\n"
    ),
    # RUST -- a cfg-gated method of a trait impl, for `trait` and `gates`; an
    # enum, for `variants_held`
    "shapes.rs": (
        "pub trait Greet {\n"
        "    fn greet(&self) -> u8;\n"
        "}\n"
        "\n"
        "pub struct Holder;\n"
        "\n"
        "impl Greet for Holder {\n"
        "    #[cfg(unix)]\n"
        "    fn greet(&self) -> u8 { 1 }\n"
        "}\n"
        "\n"
        "pub enum Mode { On, Off }\n"
    ),
}


@pytest.fixture(scope="module")
def real_run(tmp_path_factory):
    """A repository crafted to provoke every declared field, scanned for real.

    The product's own plan-then-bootstrap sequence writes the run directory, so
    a change in the shape of what the scanner writes reaches this pin instead
    of being hidden behind a fixture that still writes the old shape.
    """
    base = tmp_path_factory.mktemp("row_partition_real")
    repo = base / "repo"
    for relative, source in FIXTURE_FILES.items():
        path = repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    plan = orch.plan(str(repo), out=str(base / "out"))
    result, _model = orch.bootstrap(plan)
    return result.run_dir


def _recorded_fields(run_dir):
    """Every field name the SCAN wrote onto any symbol row, from its artifact.

    ⛔ THE PATH IS `files[*]["symbols"]` AND IT IS NAMED EXPLICITLY. A reader
    that took any list-of-dicts under the top-level keys would collect the
    FILE entries -- `uid`, `sha1`, `bytes`, `lang` -- and report every
    declared field as missing. The control then says the fixture provoked
    nothing, when the fixture is correct and the READER is wrong. A structural
    guess about an artifact's shape fails in the direction that accuses
    someone else's code; reading the documented path fails loudly instead,
    which is why the asserts below name what they expect.
    """
    path = pathlib.Path(run_dir) / "results" / "symbols.json"
    assert path.is_file(), "the scan wrote no symbols.json at %s" % path
    written = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(written, dict) and "files" in written, (
        "symbols.json is not the documented {..., files: [...]} shape: keys %r"
        % (sorted(written) if isinstance(written, dict) else type(written),))
    rows = []
    for entry in written["files"]:
        rows.extend(r for r in entry.get("symbols") or [] if isinstance(r, dict))
    assert rows, (
        "no symbol rows under files[*]['symbols'] in %s -- the scan ran but "
        "recorded no symbols, so the fixture's files produced nothing" % path)
    return set().union(*(set(r) for r in rows)), rows


def test_the_fixture_provokes_every_declared_field_from_a_real_scan(real_run):
    """THE CONTROL. Without this the next test's red could be the fixture's."""
    recorded, rows = _recorded_fields(real_run)
    declared = set(symbols.SYMBOL_ROW_FIELDS)
    missing = declared - recorded
    assert not missing, (
        "the FIXTURE did not provoke these declared fields, so the partition "
        "pin below cannot speak about the screen -- fix the fixture, do not "
        "relax the pin. Missing: %r (the scan recorded %r across %d rows)"
        % (sorted(missing), sorted(recorded), len(rows)))


def test_the_real_payload_carries_every_field_the_scan_recorded(real_run):
    """The partition on the real road: nothing the scan records is dropped.

    Asserted over the UNION of the payload's rows rather than row by row,
    because a conditional field rides only where its arm recorded it -- a
    Python row has no `receiver` and should not carry an empty one.
    """
    recorded, _rows = _recorded_fields(real_run)
    payload = build_data(str(real_run))
    rows = [row for node in payload["nodes"] for row in (node.get("fns") or [])]
    assert rows, "the payload carried no function rows, so this pin proved nothing"

    carried = set().union(*(set(row) for row in rows))
    expected = {RENAMES.get(field, field) for field in recorded}
    dropped = expected - carried
    assert not dropped, (
        "THE SCAN RECORDED THESE AND THE PAYLOAD NEVER NAMES THEM: %r\n"
        "They are invisible on the page with nothing failing -- the screen "
        "simply never shows them. Carried: %r" % (sorted(dropped), sorted(carried)))


def test_each_conditional_field_arrives_with_its_recorded_value(real_run):
    """THE VALUE COMPANION for every declared field, on a fixture that records them.

    Equal key sets could all be empty: a projection naming `scope` and writing
    "" into it would pass the partition while showing a reader nothing. This
    checks the value that travelled is the value the arm recorded. The fields
    are read from the declaration rather than listed here, so a field added to
    it is checked by value from that change on.
    """
    _recorded, scan_rows = _recorded_fields(real_run)
    payload = build_data(str(real_run))
    rows = [row for node in payload["nodes"] for row in (node.get("fns") or [])]

    wrong = []
    for field in symbols.SYMBOL_ROW_FIELDS:
        values = {repr(r[field]) for r in scan_rows if field in r and r[field] != ""}
        if not values:
            continue                      # the control above governs absence
        key = RENAMES.get(field, field)
        carried = {repr(r[key]) for r in rows if key in r}
        if not (values & carried):
            wrong.append((field, sorted(values)[:3], sorted(carried)[:3]))
    assert not wrong, (
        "these conditional fields reached the payload under their own names "
        "and NOT with any value the scan recorded, so the key travelled and "
        "the fact did not: %r" % (wrong,))
