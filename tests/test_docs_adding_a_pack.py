"""tests/test_docs_adding_a_pack.py -- the pinning test for ADDING-A-PACK.md.

Prose does not enforce (see the project's own standing lesson on this): a public
doc that drifts from the code it describes is worse than no doc at all, because it
reads as authoritative and is wrong. This guard makes that drift a failing test
instead of a silent rot:

  * the file exists, is LF-only (no CRLF byte anywhere), and is non-trivially long;
  * every pack-contract symbol it names by name (detect, extract, the dataclasses,
    the fact-plane field names) actually exists on ambit_map.dialects.contract --
    so a future rename of the contract breaks THIS test, not a pack author's build.

No file I/O beyond reading the doc and the module under test; no network.
"""
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DOC = REPO / "ADDING-A-PACK.md"


sys.path.insert(0, str(REPO))
from ambit_map.dialects import contract  # noqa: E402


def _doc_text():
    return DOC.read_text(encoding="utf-8")


def test_doc_exists_and_is_not_trivially_short():
    assert DOC.is_file(), "ADDING-A-PACK.md is missing"
    text = _doc_text()
    assert len(text) > 2000, (
        "ADDING-A-PACK.md is suspiciously short for a pack-authoring guide "
        "({0} chars)".format(len(text)))


def test_doc_is_lf_only():
    data = DOC.read_bytes()
    assert b"\r\n" not in data, (
        "ADDING-A-PACK.md contains CRLF bytes -- expected LF-only")




# ---------------------------------------------------------------------------
# Every pack-contract symbol the doc names, checked against the real module.
# A symbol added to this list without a matching definition in contract.py
# fails here -- the doc's authority rests on this list staying true.
# ---------------------------------------------------------------------------

DOC_NAMED_CALLABLES = ("detect", "extract")

DOC_NAMED_TYPES = (
    "Probe", "Route", "Mount", "TableRef", "UnknownSite", "DialectFacts",
    "DialectPack", "PackRun", "DialectReport",
)

# Fact-plane field names the doc documents as DialectFacts' own contract.
DOC_NAMED_FACT_PLANES = ("routes", "mounts", "table_refs")

# Per-record field names the doc quotes verbatim for Route/Mount/TableRef/
# UnknownSite -- each must be a real field on its dataclass, not prose that
# has drifted from a field that was renamed.
DOC_NAMED_RECORD_FIELDS = {
    "Route": ("method", "path", "uid", "line", "via"),
    "Mount": ("prefix", "router_name", "uid", "line"),
    "TableRef": ("table", "op", "uid", "line", "api"),
    "UnknownSite": ("uid", "line", "why", "path"),
}


def test_doc_named_callables_exist_on_contract():
    # `detect`/`extract` are not module-level functions on contract.py -- they
    # are the two callable FIELDS every DialectPack carries, one per pack.
    # The doc's own code sample (`def detect(probe): ...`) is describing that
    # per-pack shape, so what must stay real is the DialectPack contract
    # itself, plus at least one real pack actually filling both fields in.
    import dataclasses
    field_names = {f.name for f in dataclasses.fields(contract.DialectPack)}
    for name in DOC_NAMED_CALLABLES:
        assert name in field_names, (
            "ADDING-A-PACK.md names `{0}` as a DialectPack contract "
            "field, but DialectPack carries no such field -- fields are: "
            "{1}".format(name, sorted(field_names)))
    from ambit_map.dialects import flask_pack
    assert callable(flask_pack.detect)
    assert callable(flask_pack.extract)
    assert flask_pack.PACK.detect is flask_pack.detect
    assert flask_pack.PACK.extract is flask_pack.extract


def test_doc_named_types_exist_on_contract():
    for name in DOC_NAMED_TYPES:
        assert hasattr(contract, name), (
            "ADDING-A-PACK.md names the type `{0}`, which does not exist "
            "on ambit_map.dialects.contract".format(name))


def test_doc_named_fact_planes_are_real_dialectfacts_fields():
    import dataclasses
    field_names = {f.name for f in dataclasses.fields(contract.DialectFacts)}
    for plane in DOC_NAMED_FACT_PLANES:
        assert plane in field_names, (
            "ADDING-A-PACK.md documents `{0}` as a DialectFacts fact "
            "plane, but DialectFacts carries no such field -- fields are: "
            "{1}".format(plane, sorted(field_names)))


def test_doc_named_record_fields_exist_on_their_dataclasses():
    import dataclasses
    for type_name, fields in DOC_NAMED_RECORD_FIELDS.items():
        cls = getattr(contract, type_name)
        real_fields = {f.name for f in dataclasses.fields(cls)}
        for field in fields:
            assert field in real_fields, (
                "ADDING-A-PACK.md quotes `{0}.{1}`, but {0}'s real "
                "fields are: {2}".format(type_name, field, sorted(real_fields)))


def test_doc_blind_field_exists_and_flask_populates_it():
    """The doc describes a pack's own `blind` tuple, and quotes two of Flask's
    own disclosure sentences verbatim. Both the field and the quoted sentences
    must stay real."""
    import dataclasses
    field_names = {f.name for f in dataclasses.fields(contract.DialectFacts)}
    assert "blind" in field_names

    from ambit_map.dialects import flask_pack
    from ambit_map import registry as reg
    assert reg.FLASK_BLIND_PREFIX in flask_pack.BLIND
    assert reg.FLASK_BLIND_ADDURL in flask_pack.BLIND
    doc = _doc_text()
    assert "add_url_rule()" in doc
    assert "blueprint's prefix" in doc


def test_doc_cites_a_real_pack_line_count():
    """The doc cites the smallest and largest shipped packs' real line counts
    as the honest cost figure. This is a real comparator, not a substring
    search: the doc's stated numbers are parsed out with a regex and checked
    for EXACT equality against the measured counts, so a digit run that merely
    happens to appear inside a bigger number (e.g. "33" inside "335") cannot
    pass, and the doc going stale -- in either direction -- fails the build
    before a reader sees it.

    The pack set itself is read from contract.all_packs() (never a hardcoded
    module list), so a sixth pack -- the exact action this doc teaches --
    is measured too: if it becomes the new smallest or largest, this test
    fails until the doc's prose is updated to match.
    """
    import importlib

    counts = {}
    for pack in contract.all_packs():
        module = importlib.import_module(pack.detect.__module__)
        text = Path(module.__file__).read_text(encoding="utf-8")
        counts[pack.name] = len(text.splitlines())

    smallest = min(counts.values())
    largest = max(counts.values())

    # Collapse wrapped whitespace/newlines so a regex can match prose that
    # spans a line break in the source markdown.
    doc = re.sub(r"\s+", " ", _doc_text())

    smallest_match = re.search(r"smallest of the \S+, at (\d+) lines", doc)
    assert smallest_match, (
        "ADDING-A-PACK.md no longer states the smallest-pack line "
        "count in the expected wording ('smallest of the <N>, at <count> "
        "lines'); measured counts are {0}".format(counts))
    doc_smallest = int(smallest_match.group(1))
    assert doc_smallest == smallest, (
        "ADDING-A-PACK.md cites a smallest-pack line count of {0}, but "
        "the measured smallest shipped pack is {1} lines; measured counts "
        "are {2}".format(doc_smallest, smallest, counts))

    largest_match = re.search(r"none of the others need, is (\d+)\.", doc)
    assert largest_match, (
        "ADDING-A-PACK.md no longer states the largest-pack line count "
        "in the expected wording ('... none of the others need, is "
        "<count>.'); measured counts are {0}".format(counts))
    doc_largest = int(largest_match.group(1))
    assert doc_largest == largest, (
        "ADDING-A-PACK.md cites a largest-pack line count of {0}, but "
        "the measured largest shipped pack is {1} lines; measured counts "
        "are {2}".format(doc_largest, largest, counts))


def test_doc_states_the_no_new_kinds_law():
    doc = _doc_text().lower()
    assert "no new kinds" in doc
    assert "no network" in doc
    assert "no model" in doc
    assert "no guessing" in doc


def test_doc_says_where_a_packs_mounts_blind_sentences_and_unread_sites_are_kept():
    # a run writes a pack's mounts, its blind sentences and its records of the
    # sites it could not read to product-dialect.json; the map page draws a
    # pack's routes and shows none of those three, so the guide sends the reader
    # to the file
    doc = " ".join(_doc_text().split())
    assert "product-dialect.json" in doc
    for overclaim in ("render on the page", "connection between the two units"):
        assert overclaim not in doc, overclaim
