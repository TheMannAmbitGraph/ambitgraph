"""Pins for the PAGE half of the model-written-line feature ("explained"):
the wiring from a run's own CHECKED explain results into the page's payload
(`row.explained`, a FILE node's `brief.explained`, a FILE node's
`explained_by`) and the two renderers allowed to draw it: library.js's
shared `_explainedLine` and the definition entry and `_briefPanel` that call
it.

THE PAGE READS `results/explain.carried.json` ONLY, NEVER `results/
explain.json`. A results file written straight into a run directory (the
"direct door") is unchecked; the engine folds it, together with a durable
cache that lives beside the run directories, through the current rules and
the current graph, into `explain.carried.json` on every scan -- that
checking pass is what a reader is shown. So every test below that needs a
line on the page writes `results/explain.json` into a run directory, then
runs the pipeline's scan AGAIN on that same repository and run directory --
the checking pass a later scan would always run -- before ever calling
`build_data`. Nothing here hands `build_data` an unchecked file or a
hand-built payload, except where a test is explicitly scoped to the
renderer alone (stated plainly in that test's own docstring), so a line
any other test below finds on the page reached it through the checking
pass.

Every scan in this file turns the explain capture on: without it, nothing
in the repository is ever askable, so a direct-door answer would have
nothing to be checked against.

Each per-definition answer written through the direct door carries the
unit's own sha1, read from that run's own `inventory.json` rather than
invented, so a currency check has a real value to compare against.

Rendering assertions need a `node` binary on PATH, reached through the
borrowed node harness; where it is absent, that harness skips those
assertions rather than failing them. The source-level and payload-level
assertions need no such binary and always run.

THE FIXTURE, `tests/fixtures/explain_page_repo/`, is this file's own:
`pkg/case.py` defines `greet` twice, undocumented, at two different lines
(a same-name-another-line case, and a refused-versus-passing case);
`pkg/noted.py` defines one function with its own docstring (the documented
side of several claims); `pkg/extra.py` defines one further undocumented
function, used where a claim needs a SECOND file distinct from the first;
`pkg/thing.py` defines one undocumented class, used where a claim needs a
definition drawn through the object entry rather than the function entry.
"""
import html as _html
import json
import re
import shutil
from pathlib import Path

import pytest

from ambitgraph import omniscient_next
from ambitgraph.config import ScanConfig
from ambitgraph.pipeline import advance
# the node harness and payload-reading helpers are generic over whatever
# payload and actions they are given, so this file's own fixture runs
# through the same borrowed machinery rather than a second copy of it
from test_next_library_functions import (_entry_html, _fn_entry, _node,
                                         _render, _strip_tags)
# no_git is a conftest.py fixture, reached by name with no import needed,
# the same way every other test file in this directory reaches it

FIX = Path(__file__).parent / "fixtures" / "explain_page_repo"


# ===========================================================================
# the fixture repo, scanned through the real pipeline
# ===========================================================================

@pytest.fixture
def explained_repo(tmp_path, no_git):
    """Copies this file's own fixture repo under tmp_path, ready for a
    real scan. Kept around (never copied FROM, only copied again as a
    run itself is) so every later scan of a run -- the original or a
    copy of it -- always measures the identical, unchanged content."""
    repo = tmp_path / "repo"
    shutil.copytree(FIX, repo)
    return repo


@pytest.fixture
def explained_run(tmp_path, explained_repo):
    """Scans the fixture repo through the real pipeline and returns the
    run directory build_data reads, before any results/explain.json has
    been written into it."""
    out = tmp_path / "out"
    _scan(explained_repo, out)
    return out


# ===========================================================================
# the direct door, and the checking scan that folds it into the one file
# build_data may read
# ===========================================================================

def _scan(repo, out):
    """Scans `repo` into `out` through the real pipeline with the explain
    capture on -- the capture is the one switch that makes a definition
    askable at all; without it, nothing in the repository has anything
    to be checked against."""
    cfg = ScanConfig()
    cfg.explain_capture = True
    advance(repo, cfg, out, deterministic=True)


def _sha1_for(run_dir, uid):
    """One unit's own 12-hex sha1, read from this run's own
    `inventory.json` rather than invented, so a direct-door answer
    carries a real value for a currency check to compare against."""
    inventory = json.loads((run_dir / "inventory.json").read_text(encoding="utf-8"))
    for entry in inventory["manifest"]:
        if entry.get("path") == uid:
            return entry["sha1"]
    raise AssertionError(
        "no inventory.json manifest entry for %r under %s" % (uid, run_dir))


def _explain_json(run_dir, definitions, producer_tool=None, cards=None,
                  sha1_overrides=None):
    """One results/explain.json document, in the shape a unit's accepted
    definition lines carry: `definitions.explained[uid]` holds that
    unit's own sha1 plus its accepted lines keyed `<name>@<line>`.

    `definitions` is `{uid: {key: line}}`. `cards` is `{uid: card_text}`;
    a uid in `cards` also gets a minimal per-file answer under
    `explanations` (a card needs a file answer to belong to), carrying
    that same real sha1. A uid named only in `definitions` needs no
    `explanations` entry of its own. `sha1_overrides` replaces a unit's
    real sha1 with a chosen value, for a test whose own claim is about a
    sha1 that does NOT match.
    """
    cards = cards or {}
    sha1_overrides = sha1_overrides or {}

    def _sha1(uid):
        return sha1_overrides.get(uid) or _sha1_for(run_dir, uid)

    explained = {uid: {"sha1": _sha1(uid), "lines": dict(lines)}
                for uid, lines in definitions.items()}
    explanations = {
        uid: {"uid": uid, "sha1": _sha1(uid),
              "purpose": "x", "does": "x", "must_not": "x",
              "card": card, "names": []}
        for uid, card in cards.items()
    }
    doc = {"v": 2, "explanations": explanations,
           "definitions": {"explained": explained, "invalid": [], "missing": []}}
    if producer_tool is not None:
        doc["producer"] = {"tool": producer_tool}
    return doc


def _write_explain_json_and_rescan(repo, run_dir, **kw):
    """Writes a results/explain.json through the direct door, then scans
    the same repository into the same run directory again -- the
    checking pass a later scan of this run would always perform, which
    folds the direct-door write, together with the durable cache,
    against the current rules and graph, into results/
    explain.carried.json. `build_data` reads only that carried file,
    never the raw direct-door write, so every test using this helper
    exercises the full sequence rather than handing `build_data` an
    unchecked answer."""
    (run_dir / "results" / "explain.json").write_text(
        json.dumps(_explain_json(run_dir, **kw)), encoding="utf-8")
    # the same repository, unchanged: this re-measures rather than rebuilds
    _scan(repo, run_dir)


def _rows_named(data, uid, name):
    """Every row named `name` in file `uid`'s function list, in payload
    order -- plural on purpose: one of this file's own fixtures defines
    one name twice, at two different lines."""
    return [row for row in _node(data, uid)["fns"] if row["name"] == name]


def _title_of(entry_raw):
    """The exact, unescaped title attribute carried by the entry's own
    EXPLAINED mark -- the element whose class names it -- never any
    other title attribute an entry might carry (a signature or a caller
    chip can carry one of its own), since only the mark's own hover text
    is any of these tests' claim."""
    mark = re.search(
        r'<[a-zA-Z0-9]+\b[^>]*class="[^"]*\blb-written-by\b[^"]*"[^>]*>',
        entry_raw)
    assert mark, "no lb-written-by element found in this entry: %r" % entry_raw[:200]
    title = re.search(r'title="([^"]*)"', mark.group(0))
    assert title, (
        "the EXPLAINED mark carries no title attribute: %r" % mark.group(0))
    return _html.unescape(title.group(1))


#: The EXPLAINED mark's hover text when the file's results name no producer.
EXPLAINED_TITLE_UNNAMED = "Not written by the code's author."

#: The EXPLAINED mark's hover text when they name one, joined by a middle dot:
#: the name is quoted as the results file's own claim, never stated as the
#: line's writer.
EXPLAINED_TITLE_NAMED = ("Not written by the code's author · its results "
                         "file names %s")


def _explained_title(producer=None):
    """The EXPLAINED mark's hover text as a reader sees it, unescaped. Every
    pin on the mark's title reads its words from here, so the wording lives
    in one place.

    @param producer: the producer the file's results name, or None (str or None)
    @return: the title (str)
    """
    return EXPLAINED_TITLE_NAMED % producer if producer else EXPLAINED_TITLE_UNNAMED


def _method_span(source, method_name):
    """One class method's own character span inside a concatenated
    module source, located by its NAME alone -- never by a hard-coded
    parameter list, so a renamed parameter cannot turn this into a
    crash where a named failure belongs. Returns None when no method of
    that name is declared, rather than raising."""
    opening = re.search(
        r"\n  " + re.escape(method_name) + r"\([^)]*\)\s*\{", source)
    if not opening:
        return None
    start = opening.start() + 1
    closing = re.search(r"\n  \}", source[start:])
    if not closing:
        return None
    return start, start + closing.end()


# ===========================================================================
# an answer reaches its own row, and only its own row
# ===========================================================================

def test_an_answer_folded_by_the_checking_scan_lands_on_its_own_row_and_a_same_name_row_at_another_line_does_not(
        explained_repo, explained_run):
    """One file defines `greet` twice, undocumented, at two different
    lines -- the fixture's own premise, checked first. A results/
    explain.json answer is written through the direct door naming only
    the first line's key, then the pipeline's checking pass runs before
    build_data ever does. The built payload must then carry that exact
    line on the row at the first line, and must carry neither that line
    nor any other on the SAME-NAME row at the second line: the key is
    `<name>@<line>`, not the name alone, so a same-name neighbour is
    never a match.

    NO HAND-BUILT PAYLOAD: the scan, the checking scan and build_data are
    all the real pipeline; only the answer file is written by hand,
    which is the direct door the contract itself allows, and it is never
    read by build_data directly."""
    uid = "pkg/case.py"
    line = "Builds a greeting for the given name."
    _write_explain_json_and_rescan(explained_repo, explained_run,
                                   definitions={uid: {"greet@1": line}})

    data = omniscient_next.build_data(str(explained_run))
    rows = _rows_named(data, uid, "greet")
    assert len(rows) == 2 and {r["line"] for r in rows} == {1, 5}, (
        "premise: the fixture must define greet twice, at two different "
        "lines, for this test's same-name-another-line claim to mean "
        "anything (got %r)" % rows)

    matched = next(r for r in rows if r["line"] == 1)
    other = next(r for r in rows if r["line"] == 5)
    assert matched.get("explained") == line, (
        "the row at the answered line must carry the accepted line "
        "verbatim; got %r" % matched.get("explained"))
    assert "explained" not in other, (
        "a same-name row at a DIFFERENT, unanswered line must carry no "
        "explained line at all -- the key is name@line, not the name "
        "alone, so a same-name neighbour is never a match")


# ===========================================================================
# a line accepted in one run still shows in a later run with no answer file
# of its own, through the durable cache alone
# ===========================================================================

def test_a_run_with_no_answer_file_of_its_own_still_shows_a_line_accepted_in_an_earlier_run(
        explained_repo, tmp_path):
    """A durable cache lives beside a map's run directories, outside any
    one run's own files, so a line accepted while answering one run must
    still reach a LATER run of the same repository that writes no
    results/explain.json of its own at all -- carried forward through
    that later run's own checking pass reading the cache, never through
    a file this test writes into the second run directly."""
    out_root = tmp_path / "out"
    uid = "pkg/case.py"
    line = "Builds a greeting for the given name."

    first_run = out_root / "run1"
    _scan(explained_repo, first_run)
    _write_explain_json_and_rescan(explained_repo, first_run,
                                   definitions={uid: {"greet@1": line}})

    second_run = out_root / "run2"
    _scan(explained_repo, second_run)
    # no results/explain.json is ever written into second_run

    data = omniscient_next.build_data(str(second_run))
    row = next(r for r in _rows_named(data, uid, "greet") if r["line"] == 1)
    assert row.get("explained") == line, (
        "a line accepted while answering an earlier run must still "
        "reach a later run with no answer file of its own, through the "
        "cache the first run's checking pass updated")


# ===========================================================================
# the rendered List entry names its own producer
# ===========================================================================

def test_a_list_entry_with_no_own_words_shows_its_line_under_the_explained_mark_naming_its_producer(
        explained_repo, explained_run, tmp_path):
    """One accepted, undocumented line is folded by the checking pass,
    once with a recorded producer and once without. Its own rendered
    entry must show the accepted line, and the EXPLAINED mark's title
    must name the recorded producer -- or, with none recorded, must be
    EXPLAINED_TITLE_UNNAMED alone, saying only that the code's author did
    not write the line, never a placeholder or the named-producer
    wording."""
    uid = "pkg/case.py"
    line = "Builds a greeting for the given name."

    # each half gets its OWN parent directory, so the durable cache --
    # which lives beside the run directories, never inside one -- can
    # never be shared between the two halves; sharing one parent would
    # let the unnamed half's claim hold only because a fresh answer for a
    # unit replaces its cached entry whole, producer included, which is a
    # different claim than this test states
    named_run = tmp_path / "named_root" / "named"
    named_run.parent.mkdir()
    shutil.copytree(explained_run, named_run)
    _write_explain_json_and_rescan(explained_repo, named_run,
                                   definitions={uid: {"greet@1": line}},
                                   producer_tool="sonnet")
    named_data = omniscient_next.build_data(str(named_run))
    named_row = next(r for r in _rows_named(named_data, uid, "greet")
                     if r["line"] == 1)
    assert named_row.get("explained") == line, (
        "the row at the answered line must carry the accepted line "
        "before its rendering can be checked")
    named_entry = _fn_entry(_render(named_data, [("openFile", uid)]), 1)
    assert line in _strip_tags(named_entry), (
        "the accepted line is not drawn inside its own entry")
    assert _title_of(named_entry) == _explained_title("sonnet"), (
        "the mark must name the recorded producer in its title")

    unnamed_run = tmp_path / "unnamed_root" / "unnamed"
    unnamed_run.parent.mkdir()
    shutil.copytree(explained_run, unnamed_run)
    _write_explain_json_and_rescan(explained_repo, unnamed_run,
                                   definitions={uid: {"greet@1": line}})
    unnamed_data = omniscient_next.build_data(str(unnamed_run))
    unnamed_entry = _fn_entry(_render(unnamed_data, [("openFile", uid)]), 1)
    assert _title_of(unnamed_entry) == _explained_title(), (
        "the companion: with no producer recorded, the mark must say only "
        "that the code's author did not write the line, never the "
        "named-producer wording or a placeholder")


# ===========================================================================
# a definition with its own words never shows an explained line
# ===========================================================================

def test_a_definition_with_its_own_doc_never_shows_an_explained_line(
        explained_repo, explained_run):
    """A definition with its own docstring is never a definition the
    engine would ask about, so an engine-side gate alone would already
    keep its line from being accepted -- that gate is checked here, as
    its own claim, before the real claim of this test: a RENDERER ARM
    hands the built payload's own row an explained line directly (an
    input to the renderer, not a claim the payload makes), renders it,
    and the row's own doc must show while the given explained line must
    not. This isolates the renderer's own choice from the separate
    engine-side gate, so the claim holds even if a payload somehow
    carried both at once."""
    doc_uid = "pkg/noted.py"
    doc_line = "Returns a constant that marks something as finished."
    _write_explain_json_and_rescan(
        explained_repo, explained_run,
        definitions={doc_uid: {"documented_one@1": doc_line}})

    carried_path = explained_run / "results" / "explain.carried.json"
    assert carried_path.exists(), (
        "the checking pass must write results/explain.carried.json on "
        "every scan -- the only file the payload may read -- before "
        "this test's engine-side claim can be checked at all")
    carried = json.loads(carried_path.read_text(encoding="utf-8"))
    explained_lines = (carried.get("definitions", {}).get("explained", {})
                       .get(doc_uid, {}).get("lines", {}))
    assert "documented_one@1" not in explained_lines, (
        "a definition with its own doc must never be accepted into the "
        "checking pass's own explained bucket in the first place")

    data = omniscient_next.build_data(str(explained_run))
    documented_row = _rows_named(data, doc_uid, "documented_one")[0]
    assert documented_row.get("doc"), (
        "premise: the fixture's documented function must carry its own "
        "docstring for this test's claim to mean anything")

    # the renderer arm: a row the engine itself would never produce,
    # built to isolate the renderer's own preference
    documented_row["explained"] = doc_line
    doc_entry_text = _strip_tags(_fn_entry(
        _render(data, [("openFile", doc_uid)]), documented_row["line"]))
    assert documented_row["doc"] in doc_entry_text, (
        "a definition's own words must be drawn when it has them")
    assert doc_line not in doc_entry_text, (
        "a definition with its own words must never show an explained "
        "line, even one directly carried on its own row")


# ===========================================================================
# Documented N of M never counts an explained line
# ===========================================================================

def test_documented_n_of_m_never_counts_an_explained_line(
        explained_repo, explained_run):
    """One accepted, undocumented line carries no doc of its own; a
    second, documented function keeps its own docstring. The "Documented
    N of M" figure counts only rows with real words of their own -- the
    explained-but-undocumented row must never add to it (the documented
    row still does, the positive companion)."""
    explained_uid, doc_uid = "pkg/case.py", "pkg/noted.py"
    explained_line = "Builds a greeting for the given name."
    _write_explain_json_and_rescan(
        explained_repo, explained_run,
        definitions={explained_uid: {"greet@1": explained_line}})
    data = omniscient_next.build_data(str(explained_run))

    explained_row = next(r for r in _rows_named(data, explained_uid, "greet")
                         if r["line"] == 1)
    assert explained_row.get("explained") == explained_line, (
        "the answered row must carry its accepted line for this "
        "figure's arithmetic to be checked against it")
    assert not explained_row.get("doc"), (
        "premise: the answered function must carry no docstring of its "
        "own")

    explained_text = _strip_tags(_render(data, [("openFile", explained_uid)]))
    match = re.search(r"Documented (\d+) of (\d+)", explained_text)
    assert match, "the file's page states no Documented figure at all"
    documented, _total = (int(x) for x in match.groups())
    with_real_doc = sum(1 for r in _node(data, explained_uid)["fns"] if r.get("doc"))
    assert documented == with_real_doc, (
        "the figure counted %d, not the %d rows carrying real words of "
        "their own -- an explained-but-undocumented row must never add "
        "to it" % (documented, with_real_doc))

    doc_row = _rows_named(data, doc_uid, "documented_one")[0]
    assert doc_row.get("doc"), (
        "premise: the documented function must carry its own docstring")
    doc_text = _strip_tags(_render(data, [("openFile", doc_uid)]))
    doc_match = re.search(r"Documented (\d+) of (\d+)", doc_text)
    assert doc_match and doc_match.groups() == ("1", "1"), (
        "the positive companion: a row that truly carries its own doc "
        "must still be counted, got %r" % (doc_match.groups() if doc_match else None))


# ===========================================================================
# only the brief block and one definition-entry renderer may read the
# explained field inside library.js; no other page module may read it at all
# ===========================================================================

# a genuine field READ ("brief.explained", "n.explained"), never a CSS class
# name that merely contains the same letters ("lb-explained" has no dot
# before "explained", so it never matches this)
_EXPLAINED_FIELD_RE = re.compile(r"\.explained\b")

# the four methods allowed to read the explained field: the brief block, the
# two definition-entry builders (one per kind a row may be drawn as), and the
# shared renderer a definition entry may route through
_REQUIRED_EXPLAINED_METHODS = ("_briefPanel", "_fnEntry", "_objectEntry")
_OPTIONAL_EXPLAINED_METHODS = ("_explainedLine",)
_DEFINITION_ENTRY_METHODS = ("_fnEntry", "_objectEntry", "_explainedLine")


def test_no_page_module_except_librarys_definition_entry_and_brief_block_reads_the_explained_field():
    """Scans every served module's own source for a genuine read of the
    `explained` field. No module but library.js may carry one at all,
    and inside library.js a read may sit only inside the brief block or
    one of the definition-entry renderers -- never inside any OTHER
    method of that same file, where an unscoped check would otherwise
    let any number of readers through unnoticed.

    THE COMPANION: at least one definition-entry renderer must read the
    field too, alongside the brief block, so a page that draws the line
    in the brief block alone fails here."""
    other_modules = [m for m in omniscient_next._MODULES if m != "library.js"]
    assert other_modules, "premise: library.js must not be the only served module"
    for name in other_modules:
        source = omniscient_next._read(name)
        assert not _EXPLAINED_FIELD_RE.search(source), (
            "%s reads the explained field; only library.js's definition "
            "entry and its brief block may" % name)

    library_source = omniscient_next._read("library.js")
    spans = {}
    for name in _REQUIRED_EXPLAINED_METHODS:
        span = _method_span(library_source, name)
        assert span is not None, (
            "library.js declares no method named %s for this pin to "
            "scope its allowance to" % name)
        spans[name] = span
    for name in _OPTIONAL_EXPLAINED_METHODS:
        span = _method_span(library_source, name)
        if span is not None:
            spans[name] = span

    for match in _EXPLAINED_FIELD_RE.finditer(library_source):
        pos = match.start()
        if not any(start <= pos < end for start, end in spans.values()):
            line_no = library_source.count("\n", 0, pos) + 1
            raise AssertionError(
                "library.js reads the explained field outside every "
                "allowed method, at its own line %d (allowed: %s)"
                % (line_no, ", ".join(sorted(spans))))

    brief_start, brief_end = spans["_briefPanel"]
    assert _EXPLAINED_FIELD_RE.search(library_source[brief_start:brief_end]), (
        "the brief block must read the explained field")

    definition_entry_spans = [spans[name] for name in _DEFINITION_ENTRY_METHODS
                              if name in spans]
    assert any(_EXPLAINED_FIELD_RE.search(library_source[start:end])
              for start, end in definition_entry_spans), (
        "at least one definition-entry renderer must read the explained "
        "field too; none of them does")


def test_library_reads_no_doc_by_field_and_own_words_takes_one_parameter():
    """The generated-line markup is written once and shared by the
    definition entry and the brief block, so the words renderer reads no
    per-row producer field and takes its text alone. Both are source
    facts, checked directly, since a stray field read or a second
    parameter is invisible to any assertion that only checks what gets
    drawn."""
    library_source = omniscient_next._read("library.js")
    # built from parts rather than written as one literal, so a tree-wide
    # grep for the forbidden field's own name does not also flag this check
    # for the name's own absence
    removed_field = "doc" + "_by"
    assert removed_field not in library_source, (
        "library.js must read no %s field anywhere; a definition's own "
        "words and any explained line travel on two separate fields, "
        "never one field plus a second field saying which it is"
        % removed_field)
    match = re.search(r"_ownWords\(([^)]*)\)\s*\{", library_source)
    assert match, "library.js declares no _ownWords method to check its arity"
    params = [p.strip() for p in match.group(1).split(",") if p.strip()]
    assert len(params) == 1, (
        "_ownWords must take exactly one parameter, the doc text alone; "
        "found %r" % params)


# ===========================================================================
# the three payload keys this feature adds are each file-scoped, never a
# single payload-wide fact, and absent together when there is nothing to show
# ===========================================================================

def test_a_run_with_no_explain_results_carries_none_of_explained_brief_explained_or_explained_by(
        explained_repo, explained_run, tmp_path):
    """A run directory with no results/explain.json at all must build a
    payload naming none of this feature's three keys anywhere in it.
    The positive companion: the SAME run, given a results/explain.json
    through the direct door (a line, a card and a producer) and folded
    by the checking pass, must build a payload that does carry all
    three -- `explained_by` read as that FILE's own node key, never a
    single payload-wide fact, since a later run's cache can hold
    different files answered by different producers at once. The
    brief block is rendered too, so the mark drawn there is checked
    exactly as the List entry's is.

    Byte-identity between this payload and an unmodified one is a
    separate instrument's job, not this pin's: this pin only proves the
    three keys' absence and presence, never the rest of the payload's
    bytes."""
    bare = omniscient_next.build_data(str(explained_run))
    bare_text = json.dumps(bare)
    assert '"explained":' not in bare_text, (
        "a run with no explain results must not carry the explained row "
        "key anywhere in its payload")
    assert '"explained_by":' not in bare_text, (
        "a run with no explain results must not carry explained_by "
        "anywhere in its payload")
    for node in bare["nodes"]:
        brief = node.get("brief")
        if brief is not None:
            assert "explained" not in brief, (
                "a run with no explain results must not carry "
                "brief.explained on any node")

    uid = "pkg/case.py"
    line = "Builds a greeting for the given name."
    card = "Builds greetings for callers that pass a name."
    run = tmp_path / "run"
    shutil.copytree(explained_run, run)
    _write_explain_json_and_rescan(explained_repo, run,
                                   definitions={uid: {"greet@1": line}},
                                   producer_tool="sonnet", cards={uid: card})
    full = omniscient_next.build_data(str(run))

    row = next(r for r in _rows_named(full, uid, "greet") if r["line"] == 1)
    assert row.get("explained") == line, (
        "the companion: once a run holds an accepted answer, the "
        "matching row must carry its own explained line")
    assert _node(full, uid).get("explained_by") == "sonnet", (
        "the companion: once a run holds an accepted answer, that "
        "file's own node must carry the producer that answered it")
    assert _node(full, uid).get("brief", {}).get("explained") == card, (
        "the companion: the file's accepted card must reach the page as "
        "brief.explained")

    rendered = _render(full, [("openFile", uid)])
    brief_raw = _entry_html(rendered, "class", "lb-brief")
    assert card in _strip_tags(brief_raw), (
        "the file's accepted card must be drawn inside its own brief "
        "block")
    assert _title_of(brief_raw) == _explained_title("sonnet"), (
        "the brief block's own mark must name the recorded producer in "
        "its title, exactly as the List entry's mark does")


def test_two_files_each_carry_only_their_own_recorded_producer(
        explained_repo, explained_run):
    """A payload's `explained_by` travels on each FILE's own node, never
    once for the whole payload: the durable cache can hold two files
    each answered by a different producer, accepted on two separate
    passes of the same run. Each file's own node must then carry only
    its own producer, and each rendered mark must name only its own
    file's producer -- never the other file's, whatever order the two
    passes happened in."""
    uid_a, uid_b = "pkg/case.py", "pkg/extra.py"
    line_a = "Builds a greeting for the given name."
    line_b = "Returns the value it was given."
    _write_explain_json_and_rescan(explained_repo, explained_run,
                                   definitions={uid_a: {"greet@1": line_a}},
                                   producer_tool="sonnet")
    _write_explain_json_and_rescan(explained_repo, explained_run,
                                   definitions={uid_b: {"wave@1": line_b}},
                                   producer_tool="opus")

    data = omniscient_next.build_data(str(explained_run))
    row_a = next(r for r in _rows_named(data, uid_a, "greet") if r["line"] == 1)
    row_b = _rows_named(data, uid_b, "wave")[0]
    assert row_a.get("explained") == line_a, (
        "the first file's own accepted line must reach its own row")
    assert row_b.get("explained") == line_b, (
        "the second file's own accepted line must reach its own row")

    assert _node(data, uid_a).get("explained_by") == "sonnet", (
        "the first file's own node must name the producer that answered "
        "IT")
    assert _node(data, uid_b).get("explained_by") == "opus", (
        "the second file's own node must name the producer that "
        "answered IT, never the first file's producer")

    entry_a = _fn_entry(_render(data, [("openFile", uid_a)]), 1)
    entry_b = _fn_entry(_render(data, [("openFile", uid_b)]), row_b["line"])
    assert _title_of(entry_a) == _explained_title("sonnet"), (
        "the first file's own mark must name its own producer")
    assert _title_of(entry_b) == _explained_title("opus"), (
        "the second file's own mark must name its own producer, never "
        "the first file's")


# ===========================================================================
# a refused line never reaches the payload anywhere; a passing line does,
# and never falls back to an undocumented-style sentence
# ===========================================================================

def test_a_line_the_rules_refuse_never_reaches_the_payload_but_a_passing_line_does(
        explained_repo, explained_run):
    """One answered line carries a digit, refused under the digit rule;
    a second, at the same file's other definition line, is a plain line
    that passes every rule. Both are written through the direct door in
    one answer and folded by one checking pass. The refused line must
    never reach the payload at all -- not on its own row and not
    anywhere else in the payload's bytes -- and its own rendered entry
    must never fall back to a sentence that claims the code is
    undocumented or unexplained, since a refused line is silence, not a
    different claim. The passing line (the positive companion, without
    which a page that drops everything would pass this test for the
    wrong reason) must reach its own row."""
    uid = "pkg/case.py"
    refused_line = "Builds 2 greetings for every caller."
    passing_line = "Builds a greeting for the given name."
    _write_explain_json_and_rescan(explained_repo, explained_run, definitions={
        uid: {"greet@5": refused_line, "greet@1": passing_line},
    })
    data = omniscient_next.build_data(str(explained_run))

    refused_row = next(r for r in _rows_named(data, uid, "greet") if r["line"] == 5)
    passing_row = next(r for r in _rows_named(data, uid, "greet") if r["line"] == 1)
    assert "explained" not in refused_row, (
        "a line the rules refuse (it carries a digit) must never reach "
        "the payload, whatever the direct door wrote: got %r"
        % refused_row.get("explained"))
    assert refused_line not in json.dumps(data), (
        "a refused line must never reach the payload ANYWHERE, not "
        "merely be absent from its own row")
    assert passing_row.get("explained") == passing_line, (
        "the positive companion: a plain line that passes every rule "
        "must reach the payload once the checking pass has folded it in")

    refused_entry_text = _strip_tags(
        _fn_entry(_render(data, [("openFile", uid)]), 5)).lower()
    assert "undocumented" not in refused_entry_text, (
        "a refused line must never fall through to an undocumented "
        "sentence")
    assert "no explanation" not in refused_entry_text, (
        "a refused line must never fall through to a no-explanation "
        "sentence")


def test_a_stale_unit_sha1_in_the_direct_door_never_reaches_the_payload(
        explained_repo, explained_run):
    """A direct-door answer naming a sha1 that no longer matches a
    unit's own contents must never reach the built payload, and the
    checking pass's own carried file must record it as stale, under
    its definitions.invalid bucket, rather than silently dropping it
    with no trace at all."""
    uid = "pkg/case.py"
    line = "Builds a greeting for the given name."
    stale_sha1 = "0" * 12
    real_sha1 = _sha1_for(explained_run, uid)
    assert stale_sha1 != real_sha1, (
        "premise: the chosen stale sha1 must differ from the unit's "
        "real one")

    _write_explain_json_and_rescan(
        explained_repo, explained_run,
        definitions={uid: {"greet@1": line}},
        sha1_overrides={uid: stale_sha1})

    data = omniscient_next.build_data(str(explained_run))
    row = next(r for r in _rows_named(data, uid, "greet") if r["line"] == 1)
    assert row.get("explained") != line, (
        "a stale-sha1 answer must never reach the built payload")

    carried_path = explained_run / "results" / "explain.carried.json"
    assert carried_path.exists(), (
        "the checking pass must write results/explain.carried.json on "
        "every scan -- the only file the payload may read -- before a "
        "stale-sha1 refusal can be recorded anywhere")
    carried = json.loads(carried_path.read_text(encoding="utf-8"))
    invalid = carried.get("definitions", {}).get("invalid", [])
    matching = [entry for entry in invalid
               if entry.get("uid") == uid and entry.get("key") == "greet@1"]
    assert matching and matching[0].get("reason") == "stale-sha1", (
        "a stale unit sha1 must be recorded as stale-sha1 in the "
        "carried file's definitions.invalid, got %r" % invalid)


# ===========================================================================
# an object entry (a class, drawn through a renderer OTHER than the
# function entry) shows its own explained line too
# ===========================================================================

def test_an_object_entrys_own_row_shows_its_line_under_the_explained_mark(
        explained_repo, explained_run):
    """A class carries no words of its own exactly as a function can, and
    is drawn through a DIFFERENT renderer than a function, keyed by a
    different hook (the object entry's `data-def`, never the function
    entry's `data-fn`). A build that wires the explained line into the
    function entry alone would pass every claim above this one while
    never showing a line on a class at all."""
    uid = "pkg/thing.py"
    pre_data = omniscient_next.build_data(str(explained_run))
    class_row = next(r for r in _node(pre_data, uid)["fns"]
                     if r["name"] == "Thing")
    assert not class_row.get("doc"), (
        "premise: the fixture's Thing class must carry no doc of its own "
        "for this test's claim to mean anything")
    key = "Thing@{0}".format(class_row["line"])
    line = "Represents a small thing the fixture needs."

    _write_explain_json_and_rescan(explained_repo, explained_run,
                                   definitions={uid: {key: line}},
                                   producer_tool="sonnet")
    data = omniscient_next.build_data(str(explained_run))
    row = next(r for r in _node(data, uid)["fns"] if r["name"] == "Thing")
    assert row.get("explained") == line, (
        "the class's own row must carry the accepted line before its "
        "rendering can be checked")

    rendered = _render(data, [("openFile", uid)])
    entry = _entry_html(rendered, "data-def", row["line"])
    assert line in _strip_tags(entry), (
        "the class's own entry never drew its accepted line")
    assert _title_of(entry) == _explained_title("sonnet"), (
        "the class's own mark must name its recorded producer, exactly "
        "as a function entry's mark does")


# ===========================================================================
# the exported payload carries the explained field; the run's own captured
# file text, which the task was built from, never does
# ===========================================================================

def test_the_data_export_carries_the_explained_field_but_never_the_capture_excerpt_text(
        explained_repo, explained_run):
    """`build_data`'s export form draws the SAME payload a page that
    travels off this machine would carry. The explained line travels
    inside it exactly as it does for a run that stays put; the run's own
    captured file text -- read to build the task, never read by this
    page -- is a different artifact entirely and must never ride along
    inside either payload."""
    uid = "pkg/case.py"
    line = "Builds a greeting for the given name."
    _write_explain_json_and_rescan(explained_repo, explained_run,
                                   definitions={uid: {"greet@1": line}})

    capture = json.loads(
        (explained_run / "results" / "text_capture.json")
        .read_text(encoding="utf-8"))
    excerpt = capture["captures"][uid]["excerpt"]
    assert excerpt, (
        "premise: this run's own capture of pkg/case.py must carry a "
        "real excerpt for the containment check below to mean anything")

    exported = omniscient_next.build_data(str(explained_run), as_export=True)
    row = next(r for r in _rows_named(exported, uid, "greet") if r["line"] == 1)
    assert row.get("explained") == line, (
        "the exported payload must carry the accepted line exactly as "
        "the local payload does")
    assert excerpt not in json.dumps(exported), (
        "the run's own captured excerpt text rode inside the exported "
        "payload")
