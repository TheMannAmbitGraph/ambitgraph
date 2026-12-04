"""The scan declares the fields it records on a symbol row, and the declaration
cannot drift from the code.

The page's rows are a projection: the screen names the fields it wants off a
scanned symbol, so a field the scan gains and the projection does not name is
dropped in silence — nothing fails, the page simply never sees it, and the loss
surfaces only when a reader notices something missing from a drawing. The
projection's own guard closes that by asserting every DECLARED field is either
carried to the page or named in a drop-list.

That guard is only as good as the declaration it reads, so two pins check the
declaration from DIFFERENT POPULATIONS, and the difference is the point:

- THE SOURCE pin reads every place the code writes a key onto a row, including
  the CONDITIONAL writes that only some inputs reach. It is the authority.
- THE SPECIMEN pin reads what the arms actually emit for real inputs. It is the
  weaker half and catches the other direction — a field declared that nothing
  emits.

The specimen pin alone is not enough: its population is one specimen per arm,
so a field written on a conditional path no specimen reaches is invisible to
it, and it stays green while that field reaches the artifact undeclared. A
population of specimens is not a population of the source.

The declaration is NOT derived from the source. A declaration derived from the
thing it describes can never disagree with it, which would make both pins
tautological — green by construction, whatever either side did.
"""
import ast
import collections
import pathlib

import pytest

from ambitgraph import symbols

#: A dict literal in the source is treated as a row when it carries both of
#: these as string keys. The marker is deliberately loose, because a walk that
#: missed a row-building site would reintroduce the defect these pins exist for;
#: what it over-collects is named in NOT_A_ROW rather than tuned away.
ROW_MARKERS = ("name", "line")

#: Keys the source-walk finds that are NOT symbol row fields, each with the
#: reason it is not one. A named list with reasons, in the projection
#: drop-list's shape: a heuristic tuned until it stops over-collecting is a
#: heuristic nobody can audit, while this list can be read and argued with.
NOT_A_ROW = {
    "offset": "a _swift_symbol_rows intermediate; the arm's wrapper rebuilds "
              "the emitted rows and never carries it (measured on both the "
              "frame and the protocol-requirement paths)",
    "producer": "the same Swift intermediate, naming which recogniser found "
                "the declaration; never emitted",
    "form": "the same Swift intermediate, written only on the "
            "protocol-requirement path; never emitted",
    "id": "resolve_unit_symbol's RESULT, not a row -- it carries name, line "
          "and kind, which is why the row marker matches it",
    "match": "the same resolution result's verdict field",
}

#: One specimen per LANGUAGE KEY OF THE DISPATCH TABLE, so a new extractor reds
#: the pin instead of being silently unexercised. Each must hold a definition
#: the arm finds, and the ones below the fold exercise CONDITIONAL row fields:
#: a Go method with a receiver, a Java signature past the line bound, and a
#: Rust trait impl, enum and cfg-gated function, which write `trait`,
#: `variants_held` and `gates`. `gates` is added by a helper that receives
#: the row and builds no row literal, a write site the source walk below does
#: not read, so the Rust specimen is that field's only witness in this file.
SPECIMENS = {
    "py": "def handle(a):\n    return a\n",
    "java": ("public class Holder {\n"
             "    public int handle(int a) { return a; }\n"
             # a parameter list past _MAX_SIG_LINES, which sets `truncated`
             "    public int wide(\n%s) { return 1; }\n}\n"
             % ",\n".join("int p%d" % i for i in range(14))),
    "js": "export function handle(a) {\n  return a;\n}\n",
    "jsp": "<%@ page %>\n<%!\n  public int handle(int a) { return a; }\n%>\n",
    "sh": "handle() {\n  echo hi\n}\n",
    "sql": ("CREATE TABLE holder (id INT);\n"
            "CREATE FUNCTION handle() RETURNS INT BEGIN RETURN 1; END;\n"),
    "c": "int handle(int a) {\n    return a;\n}\n",
    "cpp": ("class Holder {\npublic:\n    int handle(int a) { return a; }\n};\n"
            "int free_handle(int a) { return a; }\n"),
    "rb": "class Holder\n  def handle(a)\n    a\n  end\nend\n",
    "swift": "class Holder {\n    func handle(_ a: Int) -> Int { return a }\n}\n",
    # a method with a receiver, which sets `receiver`, beside a plain function
    "go": ("package main\n\ntype Holder struct{}\n\n"
           "func (h *Holder) Handle(a int) int {\n\treturn a\n}\n\n"
           "func Free(a int) int {\n\treturn a\n}\n"),
    # a trait impl's method (`trait`), an enum (`variants_held`) and a
    # cfg-gated function (`gates`)
    "rs": ("pub trait Greet {\n    fn greet(&self) -> u8;\n}\n\n"
           "pub struct Holder;\n\n"
           "impl Greet for Holder {\n    fn greet(&self) -> u8 { 1 }\n}\n\n"
           "pub enum Mode { On, Off }\n\n"
           "#[cfg(test)]\nfn handle(a: u8) -> u8 { a }\n"),
}


def _same_scope_statements(body):
    """Every statement of one scope, nested scopes not entered.

    @param body: the statements of one scope (list)
    @return: each statement in that scope (iterator)
    """
    for node in body:
        yield node
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                             ast.ClassDef)):
            continue
        for suite in ("body", "orelse", "finalbody"):
            held = getattr(node, suite, None)
            if isinstance(held, list):
                yield from _same_scope_statements(held)
        for handler in getattr(node, "handlers", None) or []:
            yield from _same_scope_statements(handler.body)


def _keys_written_onto_rows():
    """Every string key the source writes onto a row, with where it writes it.

    Logic: a function that builds a row-shaped dict literal is a row-building
    function, and inside such a function both the literal's keys and any string
    subscript assignment are keys that reach a row. The subscript case is the
    one that matters most -- a CONDITIONAL field is added that way, and a
    specimen that does not take the branch never sees it.

    @return: key -> "function:line" where it is first written (dict)
    """
    source = pathlib.Path(symbols.__file__).read_bytes().decode("utf-8")
    module = ast.parse(source)
    written = {}
    for function in ast.walk(module):
        if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        literals = {}
        for node in ast.walk(function):
            if not isinstance(node, ast.Dict):
                continue
            keys = [key.value for key in node.keys
                    if isinstance(key, ast.Constant)
                    and isinstance(key.value, str)]
            if all(marker in keys for marker in ROW_MARKERS):
                for key in keys:
                    literals.setdefault(key, node.lineno)
        if not literals:
            continue
        for key, line in literals.items():
            written.setdefault(key, "%s:%d" % (function.name, line))
        for node in ast.walk(function):
            if not isinstance(node, ast.Assign):
                continue
            for target in node.targets:
                if (isinstance(target, ast.Subscript)
                        and isinstance(target.slice, ast.Constant)
                        and isinstance(target.slice.value, str)):
                    written.setdefault(
                        target.slice.value,
                        "%s:%d" % (function.name, target.lineno))
    return written


def test_every_key_the_source_writes_onto_a_row_is_declared_or_named_not_a_row():
    """THE AUTHORITY: the declaration against the SOURCE, conditional writes
    included.

    This is the pin the specimen population could not be. A key written only
    when a branch is taken — a Go receiver, a Java signature past its line
    bound — reaches the artifact whether or not any specimen reaches that
    branch, so the population has to be the code and not the inputs.
    """
    declared = set(symbols.SYMBOL_ROW_FIELDS)
    assert declared, "the scan declares no symbol row fields"

    written = _keys_written_onto_rows()
    assert written, "the source walk found no row-building site at all"

    unaccounted = {key: where for key, where in written.items()
                   if key not in declared and key not in NOT_A_ROW}
    assert not unaccounted, (
        "the source writes %s onto a row without declaring it: %s. Add it to "
        "SYMBOL_ROW_FIELDS, or name it in NOT_A_ROW with the reason it is not "
        "a row field -- the one thing it may not do is reach the artifact "
        "undeclared, because the page then drops it in silence"
        % ("a key" if len(unaccounted) == 1 else "keys",
           sorted(unaccounted.items())))

    stale = sorted(key for key in NOT_A_ROW if key not in written)
    assert not stale, (
        "NOT_A_ROW names %s the source no longer writes anywhere: %s. An "
        "exclusion that excludes nothing hides the next real one" % (
            "a key" if len(stale) == 1 else "keys", stale))


def test_the_declared_row_fields_are_all_emitted_by_some_arm():
    """THE WEAKER HALF: the other direction, on real output.

    A field declared that no arm emits sends the projection's guard hunting
    something absent, so it reports a gap that is really a stale list. This pin
    reads what the arms actually produce, which static reading cannot tell.

    Its population is the DISPATCH TABLE, so a new extractor reds it rather than
    going silently unexercised — and its specimens reach the conditional fields
    rather than only the plainest definition each arm can find.
    """
    assert set(SPECIMENS) == set(symbols._EXTRACTORS), (
        "the specimens and the dispatch table disagree: specimens only %s, "
        "dispatch only %s -- a new extractor needs a specimen here or its "
        "fields go unmeasured"
        % (sorted(set(SPECIMENS) - set(symbols._EXTRACTORS)),
           sorted(set(symbols._EXTRACTORS) - set(SPECIMENS))))

    declared = set(symbols.SYMBOL_ROW_FIELDS)
    union = set()
    for lang in sorted(SPECIMENS):
        rows = symbols._EXTRACTORS[lang](SPECIMENS[lang])
        assert rows, (
            "the %s arm found no definition in its specimen, so the union "
            "below is missing whatever that arm records" % lang)
        emitted = set()
        for row in rows:
            assert isinstance(row, dict), (
                lang, type(row).__name__,
                "a row is not a dict, so its fields cannot be read -- this "
                "pin asserts rather than skipping it, because a skipped row "
                "is a silently unmeasured one")
            emitted |= set(row)
        union |= emitted

        # THE OTHER DIRECTION: a key an arm EMITS that the declaration does not
        # carry. The source walk above cannot stand in for it, and reasoning that
        # it could would drop this check: that walk covers the write sites it
        # RECOGNISES, never emissions, so
        # a key reaching a row through `row.update(...)`, a `dict(...)` call or a
        # `{**row, ...}` merge is written by a form it does not read and declared
        # by nobody. Asserted PER ARM, so a red names the extractor that emitted it
        # rather than only the fact that someone did.
        undeclared = sorted(emitted - declared)
        assert not undeclared, (
            "the %s arm emits %s the scan does not declare: %s. The page reads "
            "the declaration, so a field the artifact carries and the "
            "declaration omits is dropped in silence"
            % (lang, "a field" if len(undeclared) == 1 else "fields",
               undeclared))

    unemitted = sorted(declared - union)
    assert not unemitted, (
        "the scan declares %s that no arm's specimen emits: %s. Either the "
        "declaration is stale, or a specimen does not reach the path that "
        "writes it -- and the second is why this pin is not the authority"
        % ("a field" if len(unemitted) == 1 else "fields", unemitted))


def test_the_declaration_names_no_field_twice():
    """The declaration is an ordered sequence, so it CAN repeat a name. It must not.

    Reads the declaration as a list rather than as a set -- a set would answer
    this question by erasing it -- and names every field that appears more than
    once, with its count.

    WHY THIS IS WORTH A PIN AT ALL. The declaration is an ordered tuple so
    the page can render its fields in the order the arms emit them, and a
    tuple, unlike a set, can hold the same name twice.
    Building a row from a repeated name is HARMLESS -- a dict key simply
    overwrites -- and that is exactly what makes it dangerous: nothing would
    fail, while every count taken from the declaration's length would be one too
    many, and the page would show one field fewer than the declaration claims.
    WHAT THIS PIN IS AND IS NOT WORTH, measured rather than assumed. The two
    guards in THIS file compare declared fields against the source and against
    what the arms emit; both take `set(...)` of the declaration, so a duplicate
    is genuinely invisible to them. But a duplicate is NOT invisible across the
    suite: a planted duplicate also reds the order file's fixture control, which
    compares the row's key count against the declaration's length.

    SO THE VALUE HERE IS NOT "NOTHING ELSE CATCHES IT" -- IT IS "NOTHING ELSE
    NAMES IT". Measured on a planted duplicate: the fixture control reports
    "the fixture provoked 9 of 10 declared fields, so the order arms above are
    measuring a subset", which blames the FIXTURE for a defect in the
    DECLARATION and sends the reader to the wrong file. This pin names the
    repeated field and its count.

    A set would have made a duplicate impossible by construction and SILENT when
    attempted. A guard that reports beats a container that hides.
    """
    declared = list(symbols.SYMBOL_ROW_FIELDS)
    # counted on the list, never a set: a set is the one reading that cannot
    # see the defect this pin exists for
    repeated = sorted({field for field in declared
                       if declared.count(field) > 1})
    assert not repeated, (
        "the declaration names %s more than once: %s. A repeated name builds a "
        "correct row and a wrong COUNT -- len(SYMBOL_ROW_FIELDS) exceeds the "
        "number of fields the page can show. The other guards in this file take "
        "set() of the declaration and cannot see it; the order file's fixture "
        "control does red, but reports it as the FIXTURE provoking too few "
        "fields, which points at the wrong file"
        % ("a field" if len(repeated) == 1 else "fields",
           [(field, declared.count(field)) for field in repeated]))


#: One specimen per LANGUAGE KEY OF THE DISPATCH TABLE, so a new extractor
#: reds the pin until it states its own nameless case. Each specimen centres
#: on declarations that spell no ordinary identifier -- an initializer, an
#: anonymous body, an unnamed receiver -- the shapes a row's `name` field can
#: go missing, blank, or wrong for.
NAMELESS_SPECIMENS = {
    "swift": ("struct S {\n    init() {}\n    init?(x: Int) { return nil }\n"
             "    init<T>(_ v: T) {}\n"
             "    subscript(i: Int) -> Int { return i }\n}\n"
             "class C {\n    deinit {}\n}\n"
             "protocol P {\n    init(); subscript(i: Int) -> Int { get }\n}\n"
             "struct M {\n    func {}\n}\n"),
    "c": "struct {\n    int x;\n};\nenum { A, B };\n",
    "cpp": ("namespace {\nint hidden(int a) { return a; }\n}\n"
           "struct {\n    int x;\n} anon_value;\n"),
    "java": ("public class Holder {\n    public Holder() {}\n"
            "    Runnable r = new Runnable() {\n"
            "        public void run() {}\n    };\n}\n"),
    "js": "export default class {\n  constructor() {}\n  handle() {}\n}\n",
    "jsp": ("<%@ page %>\n<%!\n  public Holder() {}\n"
           "  public int handle(int a) { return a; }\n%>\n"),
    "py": ("async def _(a):\n    return a\n\n\n"
          "class _Holder:\n    def __init__(self):\n        pass\n"),
    "rb": ("class Holder\n  class << self\n    def handle; end\n  end\n"
          "  def initialize; end\nend\n"),
    "go": ("package main\n\ntype Holder struct{}\n\n"
          "func (Holder) M() {}\n\nvar _ = func() {}\n"),
    "sh": "function handle {\n  echo hi\n}\n",
    "sql": 'CREATE TABLE "holder table" (id INT);\n',
    # an inherent impl (no row of its own), a tuple struct, a raw identifier,
    # an underscore const (a refused name), a macro, a foreign function and a
    # blanket impl's method
    "rs": ("impl Holder {}\n"
           "struct Pair(u8, u8);\n"
           "fn r#match() {}\n"
           "const _: u8 = 0;\n"
           "macro_rules! m { () => {} }\n"
           "extern \"C\" { fn external(); }\n"
           "impl<T> Clone for Wrap<T> { fn clone(&self) -> Self { todo!() } }\n"),
}


@pytest.fixture
def restored_counters():
    """Snapshot every module-level Counter in `ambitgraph.symbols`, restore each after the test.
    Logic: running an arm grows its module-level tallies; the set is read from
    `vars(symbols)`, so a Counter a later arm adds is covered with no list to keep.

    @return: yields once, before the counters are restored (generator)
    """
    live_counters = {name: value for name, value in vars(symbols).items()
                    if isinstance(value, collections.Counter)}
    # one independent copy per counter, taken before this test can grow any of them
    snapshots = {name: dict(counter) for name, counter in live_counters.items()}
    yield
    for name, counter in live_counters.items():
        counter.clear()
        counter.update(snapshots[name])


def test_the_nameless_specimens_cover_exactly_the_dispatch_table():
    """The nameless-specimen population must track the dispatch table
    exactly, the same law SPECIMENS follows above: a new extractor reds
    this pin rather than going silently unexercised for its nameless
    shapes."""
    assert set(NAMELESS_SPECIMENS) == set(symbols._EXTRACTORS), (
        "the nameless specimens and the dispatch table disagree: specimens "
        "only %s, dispatch only %s -- a new extractor needs a nameless "
        "specimen here or its name field goes unmeasured"
        % (sorted(set(NAMELESS_SPECIMENS) - set(symbols._EXTRACTORS)),
           sorted(set(symbols._EXTRACTORS) - set(NAMELESS_SPECIMENS))))


@pytest.mark.parametrize("lang", sorted(symbols._EXTRACTORS))
def test_every_row_an_arm_emits_carries_a_name(lang, restored_counters):
    """Every row a language arm emits must carry a non-empty string name.

    A row's `name` is its identity field, read by every consumer of the
    artifact. A missing or non-string name makes one consumer raise
    (dominant_prefix) and others mislabel the row silently
    (disambiguated_ids, symbol_lookup).
    """
    extractor = symbols._EXTRACTORS[lang]
    rows = []
    for source in (SPECIMENS[lang], NAMELESS_SPECIMENS[lang]):
        rows.extend(extractor(source))
    if lang == "js":
        # symbols_for_text dispatches a declaration file to this separate
        # form, so it needs its own pass over both specimens too
        for source in (SPECIMENS[lang], NAMELESS_SPECIMENS[lang]):
            rows.extend(symbols.extract_js_symbols(source, is_dts=True))

    assert rows, (
        "the %s arm emitted no rows at all for its specimen and its "
        "nameless specimen combined; an arm that emits nothing passes the "
        "name check below vacuously, which proves nothing" % lang)

    # (kind, line, name) for every row whose name is missing, blank, or not a string
    unnamed = [(row.get("kind"), row.get("line"), row.get("name"))
             for row in rows
             if not isinstance(row.get("name"), str) or not row["name"]]
    assert not unnamed, (
        "the %s arm emitted %s whose name is missing, empty, or not a "
        "string: %s. `name` is a row's identity field, read by every "
        "consumer of the artifact"
        % (lang, "a row" if len(unnamed) == 1 else "rows", unnamed))
