"""Does the Swift extractor mint what it should, and hold the rest?

Runs THE DISPATCH ENTRY POINT -- `extract_swift_symbols(text)`, one positional
argument, a list back -- rather than the injected form underneath it. That choice
is the whole reason this file is worth its place: an entry point that demands
keyword-only collaborators or returns a tuple makes `_EXTRACTORS[lang](text)`
raise `TypeError` on the first `.swift` file, while every instrument that calls
the injected form stays green. A test that reaches past the seam production uses
cannot report that the seam is broken.

THE HELD COUNTS ARE READ FROM `SWIFT_HELD_COUNTS`, the module-global Counter, the
way the cpp tier reads CPP_HELD_COUNTS -- not from a returned tuple, which
production never reads.
"""
import pytest

from ambitgraph import symbols as sym
from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory


SRC = """\
//  Licence header, must not become a signature.
import Foundation

public typealias Handler = (Int) -> Void

public protocol Service {
    func fetch()
}

public enum Mode {
    case fast
    case slow
}

private struct Box {
    var stored: Int = 0
    var computed: Int { return stored }
    public func reveal() {}
}

public extension Box {
    func helper() {}
}
"""


@pytest.fixture
def extracted():
    """Rows and counters from ONE dispatch-shaped call.

    The counter is cleared first because it is a module global that every other
    test in the session also writes -- reading it without clearing would make
    this file's assertions depend on what ran before it, which is the kind of
    order-dependence that shows up as a flake months later.
    """
    sym.SWIFT_HELD_COUNTS.clear()
    rows = sym.extract_swift_symbols(SRC)
    held = dict(sym.SWIFT_HELD_COUNTS)
    sym.SWIFT_HELD_COUNTS.clear()
    return rows, held


# name -> (kind, visibility). KEYED BY (name, kind) below, NOT BY NAME: the
# source declares BOTH a "private struct Box" AND a "public extension Box" --
# two distinct declarations sharing a name, and a name-keyed dict silently keeps
# the last.
#
# Keyed by name, the test would see one of the two rows the extractor produces
# and report the EXTRACTOR wrong. An instrument that collapses two subjects into
# one key does not report "I cannot tell them apart" -- it reports whichever it
# kept, as fact.
EXPECTED = {
    ("Box", "struct"): "private",
    ("Box", "extension"): "public",
    ("Handler", "typealias"): "public",
    ("Service", "protocol"): "public",
    ("fetch", "requirement"): "public",     # takes the protocol's level
    ("Mode", "enum"): "public",
    ("computed", "property"): "internal",   # declared-with-default, NOT capped
    ("reveal", "func"): "public",           # its own modifier
    ("helper", "func"): "public",           # inherited from `public extension`
}


@pytest.mark.parametrize("key,want_vis", sorted(EXPECTED.items()),
                         ids=["%s:%s" % k for k in sorted(EXPECTED)])
def test_each_declared_kind_is_minted_with_its_expected_visibility(extracted, key,
                                                                   want_vis):
    rows, _held = extracted
    by_key = {(r["name"], r["kind"]): r for r in rows}
    assert key in by_key, (
        "%s was not minted at all; minted keys were %s"
        % (key, sorted(by_key)))
    assert by_key[key]["visibility"] == want_vis, (
        "%s: visibility %r, want %r"
        % (key, by_key[key]["visibility"], want_vis))


@pytest.mark.parametrize("name", ["stored", "fast", "slow"])
def test_what_the_extractor_holds_is_not_minted(extracted, name):
    """A stored property and an enum case produce NO row.

    Both are counted separately, so the property number a reader sees is never
    silently half of two different facts.
    """
    rows, _held = extracted
    assert name not in {r["name"] for r in rows}, (
        "%s was minted; the design holds and counts it" % name)


def test_every_exclusion_carries_its_counter(extracted):
    """An exclusion without its counter is silent rather than disclosed.

    This reads the MODULE GLOBAL: counts that left through a return value
    `_EXTRACTORS[lang](text)` never reads would leave the counter named in the
    LangSpec's `disclosure_ref` at zero forever while every row was perfect.
    """
    _rows, held = extracted
    assert held.get("swift_enum_cases_held") == 2, (
        "two enum cases are declared; counter says %r"
        % held.get("swift_enum_cases_held"))
    assert held.get("swift_stored_properties_held", 0) >= 1, (
        "`var stored: Int = 0` is a stored property; counter says %r"
        % held.get("swift_stored_properties_held"))


def test_the_dispatch_entry_point_matches_every_other_tier(extracted):
    """One positional argument, a `list` back.

    `_EXTRACTORS[lang](text)` is a bare call; a signature that demands
    collaborators raises TypeError on the first Swift file scanned, and a tuple
    return breaks every caller that treats the result as a list. A suite that
    calls only the injected form underneath sees neither.
    """
    rows, _held = extracted
    assert isinstance(rows, list)
    assert sym._EXTRACTORS["swift"] is sym.extract_swift_symbols
    # Called exactly as the dispatch calls it -- no keywords, nothing injected.
    assert isinstance(sym._EXTRACTORS["swift"](SRC), list)


def test_every_row_carries_exactly_the_six_fields(extracted):
    rows, _held = extracted
    want = {"name", "kind", "signature", "line", "doc", "visibility"}
    for r in rows:
        assert set(r) == want, (
            "%s has fields %s, want %s" % (r["name"], sorted(r), sorted(want)))


def test_a_licence_header_never_becomes_a_signature(extracted):
    """The span anchors at the keyword's line and walks back only over `@`-only
    lines. A header absorbed into a signature is the failure this guards, and it
    is visible in shipped output rather than only in a test."""
    rows, _held = extracted
    service = [r for r in rows if r["name"] == "Service"][0]
    assert "Licence" not in service["signature"]
    assert "import" not in service["signature"]
    assert service["signature"].startswith("public protocol Service")


# ---------------------------------------------------------------------------
# THE COMMENTS-BLANKED VIEW — the census extension
# ---------------------------------------------------------------------------
# EXTENDING A CLASS'S DOMAIN EXTENDS ITS CENSUS. The recognizers run over a view
# with strings blanked and then comments blanked. Over a strings-only view a
# commented-out declaration is indistinguishable from a live one to every
# producer that scans with `finditer`: a commented-out `typealias` mints a
# phantom row, and a commented `case` and `let` each move a disclosed counter by
# one.
#
# Doc comments carry the same shape, because code documents itself in code:
# `///     let cachedPage: PageResult<Data> = ...` counts as a stored property
# when comments are live, and the enclosure gate cannot save it because a doc
# comment above a method sits inside its type's frame.
#
# EACH CASE CARRIES ITS LIVE CONTROL. Without one, a green means either "the
# comment guard works" or "this recognizer is broken for this shape entirely",
# and those are different facts.

COMMENTED_OUT = """\
public struct Live {
    let realStored = 1
    // let ghostStored = 2
}

public enum Mode {
    case realCase
    // case ghostCase
}

// public typealias GhostAlias = Int
public typealias RealAlias = Int
"""


def test_a_commented_out_typealias_mints_no_row():
    sym.SWIFT_HELD_COUNTS.clear()
    try:
        names = {r["name"] for r in sym.extract_swift_symbols(COMMENTED_OUT)}
    finally:
        sym.SWIFT_HELD_COUNTS.clear()
    assert "RealAlias" in names, (
        "the LIVE typealias did not mint -- the control failed, so a clean "
        "result on the commented one would have meant nothing")
    assert "GhostAlias" not in names, (
        "a COMMENTED-OUT typealias minted a row; the recognizer is reading a "
        "view where comments are still live")


def test_a_commented_out_enum_case_is_not_counted():
    """A disclosed counter that over-reports is worse than an absent one: the
    number is published under `disclosure_ref` and reads as a measurement."""
    sym.SWIFT_HELD_COUNTS.clear()
    try:
        sym.extract_swift_symbols(COMMENTED_OUT)
        got = sym.SWIFT_HELD_COUNTS.get("swift_enum_cases_held")
    finally:
        sym.SWIFT_HELD_COUNTS.clear()
    assert got == 1, ("one live `case` and one commented -- counter says %r"
                      % got)


def test_a_commented_out_stored_property_is_not_counted():
    sym.SWIFT_HELD_COUNTS.clear()
    try:
        sym.extract_swift_symbols(COMMENTED_OUT)
        got = sym.SWIFT_HELD_COUNTS.get("swift_stored_properties_held")
    finally:
        sym.SWIFT_HELD_COUNTS.clear()
    assert got == 1, ("one live `let` and one commented -- counter says %r"
                      % got)


def test_a_block_commented_declaration_mints_nothing():
    """`//` and `/* */` are separate scans in `_swift_blank_comments`. A fixture
    set using only line comments would leave the block path guarded by nothing."""
    src = ("public struct Live {\n}\n"
           "/*\npublic struct GhostBlock {\n}\n"
           "public typealias GhostTA = Int\n*/\n")
    sym.SWIFT_HELD_COUNTS.clear()
    try:
        names = {r["name"] for r in sym.extract_swift_symbols(src)}
    finally:
        sym.SWIFT_HELD_COUNTS.clear()
    assert names == {"Live"}, (
        "block-commented declarations leaked into the rows: %s" % sorted(names))


def test_a_declaration_keyword_inside_a_string_is_not_read():
    """THE OTHER HALF OF THE COMPOSED VIEW, and why the order is strings-then-
    comments rather than the reverse.

    Guarded by `_swift_blank_strings`, NOT by `_swift_blank_comments` — which is
    why it needs its own mutation to be proven able to fail. Neutering
    comment-blanking leaves it green, and a prover that ran one mutation over all
    five of these would report it as documentation. It is not: it is the only
    case here that catches a `/*` inside a string literal blanking the rest of
    the file.
    """
    src = ('public struct Live {\n'
           '    let s = "typealias NotReal = Int  /*"\n'
           '}\n'
           'public typealias AfterTheString = Int\n')
    sym.SWIFT_HELD_COUNTS.clear()
    try:
        names = {r["name"] for r in sym.extract_swift_symbols(src)}
    finally:
        sym.SWIFT_HELD_COUNTS.clear()
    assert "NotReal" not in names
    assert "AfterTheString" in names, (
        "the declaration AFTER the string vanished -- the `/*` inside the "
        "string opened a comment and blanked the rest of the file, which is "
        "exactly what the strings-first ordering exists to prevent")


# ---------------------------------------------------------------------------
# THE KEYWORD IS THE NAME -- initializer, deinitializer, subscript rows
# ---------------------------------------------------------------------------
# An initializer, a deinitializer and a subscript each declare with a
# keyword and no ordinary identifier after it. Every row still needs a
# non-empty string `name`: "init", "deinit", or "subscript", read off the
# keyword itself, never left blank, never borrowed from the next token on
# the line, and never dropped from the output entirely. A consumer that reads
# a row's `name` either raises on a missing one (dominant_prefix, the
# extractor's own row sort) or mislabels the row silently (disambiguated_ids,
# symbol_lookup), so this section pins the name directly: through the real
# deterministic scan pipeline where that consequence is visible end to end,
# and through the dispatch entry point for the narrower shapes.


def _rows(source):
    """Rows the dispatch entry point mints for one Swift source string.
    Logic: clears the module's held counts before and after the call, as every
    other direct-call test in this file does.

    @param source: Swift source text to scan (str)
    @return: symbol rows the extractor minted (list)
    """
    sym.SWIFT_HELD_COUNTS.clear()
    try:
        return sym.extract_swift_symbols(source)
    finally:
        sym.SWIFT_HELD_COUNTS.clear()


def _scanned_symbols(tmp_path, source):
    """The rows a real deterministic scan mints for one Swift file.

    Logic: writes `source` as the only file of a fresh repository and runs the
    real build_inventory -> build_symbols_artifact pipeline over it, so a
    defect in the pipeline's own wiring cannot hide behind a direct call.

    @param tmp_path: directory to build the throwaway repo root under (Path)
    @param source: Swift source text to write as the repo's one file (str)
    @return: the "symbols" list of the scanned file's row (list)
    """
    root = tmp_path / "repo"
    root.mkdir(parents=True, exist_ok=True)
    (root / "Sample.swift").write_text(source, encoding="utf-8", newline="\n")
    cfg = ScanConfig()
    manifest = build_inventory(root, cfg)["manifest"]
    artifact = sym.build_symbols_artifact(root, manifest, cfg)
    # the one row whose uid matches the file just written
    file_row = next(row for row in artifact["files"]
                    if row["uid"] == "Sample.swift")
    return file_row["symbols"]


def test_a_scan_of_a_swift_file_with_an_initializer_completes_and_names_it_init(
        tmp_path):
    """A stock deterministic scan of a Swift file with an initializer must
    complete.

    The control runs first, over a file with no initializer at all, so a
    failure of the second half is attributable to the initializer rather
    than to the scan pipeline itself.
    """
    control_symbols = _scanned_symbols(
        tmp_path / "control",
        "struct S {\n    func handle() -> Int { return 1 }\n}\n")
    # every name the control scan minted, read off its row dicts
    control_names = {row["name"] for row in control_symbols}
    assert control_names == {"S", "handle"}

    initializer_symbols = _scanned_symbols(
        tmp_path / "initializer", "struct S {\n    init() {}\n}\n")
    # (name, kind) pairs for the rows the scan placed on line 2
    line_two = [(row["name"], row["kind"]) for row in initializer_symbols
               if row["line"] == 2]
    assert line_two == [("init", "init")]


def test_two_keyword_declarations_on_one_line_are_both_minted_under_their_keywords():
    """Two keyword declarations sharing one source line must mint as two
    separate rows, each named for its own keyword -- not collapsed into one
    row, and not left to share a blank or borrowed name."""
    source = "public protocol P {\n    init(); subscript(i: Int) -> Int { get }\n}\n"
    rows = _rows(source)
    # (name, kind) pairs for every row on line 2, sorted for a fixed comparison
    line_two = sorted((row["name"], row["kind"]) for row in rows
                      if row["line"] == 2)
    assert line_two == [("init", "requirement"), ("subscript", "requirement")]
    # the protocol's own declaration must still mint beside its requirements
    assert ("P", "protocol") in {(row["name"], row["kind"]) for row in rows}


def test_a_keyword_declaration_sharing_a_line_with_a_named_one_still_extracts():
    """The extractor orders its rows by (line, name), so a nameless row beside a
    named one on the same line compares a missing name against a string and
    stops the whole file. Two nameless rows on one line compare equal and never
    reach that comparison, which is why this pin pairs a keyword declaration
    with a named one."""
    source = "public protocol P {\n    init(); func f()\n}\n"
    rows = _rows(source)
    # (name, kind) pairs for every row on line 2, sorted for a fixed comparison
    line_two = sorted((row["name"], row["kind"]) for row in rows
                      if row["line"] == 2)
    assert line_two == [("f", "requirement"), ("init", "requirement")]


def test_the_id_and_lookup_consumers_see_each_keyword_declaration_by_its_keyword():
    """An id or lookup key built from a missing name is mislabelled silently
    (an id like `None~2`, a lookup key `None`) rather than raising, so these
    two consumers need their own pin."""
    source = ("class C {\n    init() {}\n    deinit {}\n"
             "    subscript(i: Int) -> Int { return i }\n}\n")
    rows = _rows(source)
    assert sym.disambiguated_ids(rows) == ["C", "init", "deinit", "subscript"]
    # the bare names symbol_lookup indexes its rows under
    lookup_names = set(sym.symbol_lookup({"symbols": rows}))
    assert lookup_names == {"C", "init", "deinit", "subscript"}


@pytest.mark.parametrize("source,expected", [
    pytest.param("struct S {\n    init() {}\n}\n", ("init", "init"),
                id="init"),
    pytest.param("class C {\n    deinit {}\n}\n", ("deinit", "deinit"),
                id="deinit"),
    pytest.param(
        "struct S {\n    subscript(i: Int) -> Int { return i }\n}\n",
        ("subscript", "subscript"), id="subscript"),
    pytest.param("struct S {\n    init?(x: Int) { return nil }\n}\n",
                ("init", "init"), id="failable-init-question"),
    pytest.param("struct S {\n    init!(x: Int) { return nil }\n}\n",
                ("init", "init"), id="failable-init-bang"),
    pytest.param("struct S {\n    init<T>(_ v: T) {}\n}\n",
                ("init", "init"), id="generic-init"),
    pytest.param("struct S {\n    subscript<T>(i: T) -> Int { return 0 }\n}\n",
                ("subscript", "subscript"), id="generic-subscript"),
    pytest.param("protocol P {\n    init(x: Int)\n}\n",
                ("init", "requirement"), id="requirement-init"),
    pytest.param(
        "protocol P {\n    subscript(i: Int) -> Int { get }\n}\n",
        ("subscript", "requirement"), id="requirement-subscript"),
    # the two cases below hold names that must stay exactly what they are --
    # an operator token, a plain identifier -- so this pin cannot pass by
    # renaming every row to its keyword
    pytest.param(
        "struct S {\n    static func == (a: S, b: S) -> Bool { return true }\n}\n",
        ("==", "func"), id="companion-operator-func"),
    pytest.param("struct S {\n    func handle() -> Int { return 1 }\n}\n",
                ("handle", "func"), id="companion-plain-func"),
])
def test_a_keyword_declaration_is_named_by_its_keyword(source, expected):
    """A declaration whose own syntax has no ordinary identifier -- an
    initializer, a deinitializer, a subscript -- must still carry a
    non-empty name, taken from its keyword."""
    rows = _rows(source)
    # (name, kind) for every row on line 2, the line each fixture declares on
    line_two = [(row["name"], row["kind"]) for row in rows if row["line"] == 2]
    assert line_two == [expected]


def test_a_declaration_keyword_with_nothing_nameable_after_it_mints_no_row():
    """A bare `func` with no identifier following it must mint no row at
    all -- never a row with a blank or placeholder name. The companion
    `handle` declared in the same source proves the file's real
    declarations still mint."""
    source = "struct S {\n    func {}\n    func handle() -> Int { return 1 }\n}\n"
    rows = _rows(source)
    # names of every row the extractor minted
    names = {row["name"] for row in rows}
    assert names == {"S", "handle"}


@pytest.mark.parametrize("source,expected,kind", [
    pytest.param(
        "public struct A {\n    public init(a: Int) {}\n}\n"
        "struct B {\n    init(b: String) {}\n}\n",
        [(2, "a: Int", "public"), (5, "b: String", "internal")],
        "init", id="initializers-in-two-types"),
    pytest.param(
        "struct A {\n    func handle(a: Int) {}\n}\n"
        "struct B {\n    func handle(b: String) {}\n}\n",
        [(2, "a: Int", "internal"), (5, "b: String", "internal")],
        "func", id="methods-in-two-types"),
])
def test_two_same_named_declarations_each_report_their_own_line_signature_and_visibility(
        source, expected, kind):
    """Two declarations sharing a kind and a name are two declarations; each
    row must describe its own line, signature and visibility rather than
    repeating the first one's."""
    rows = _rows(source)
    # rows of the kind under test, ordered by the line they were declared on
    matching = sorted((row for row in rows if row["kind"] == kind),
                      key=lambda row: row["line"])
    assert len(matching) == len(expected), (
        "found %d row(s) of kind %r, want %d: %s"
        % (len(matching), kind, len(expected), matching))
    for row, (line, parameter_text, visibility) in zip(matching, expected):
        assert row["line"] == line
        assert parameter_text in row["signature"]
        assert row["visibility"] == visibility
