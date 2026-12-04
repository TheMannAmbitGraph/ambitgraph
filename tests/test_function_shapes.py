"""What the scan records about the shape of one function.

The Library draws a function's flowchart, and it can only draw what the
scan wrote down. These pins own the PRODUCER's half of that contract:
`results/function_shapes.json`, one row per function, the eight node kinds,
the six counts, and the three absence states. The drawings themselves are
pinned elsewhere against a derived sample, so the two halves are proven
separately and joined where the page reads the file.

FUNCTIONS ONLY. Class and record rows belong to `results/object_schema.json`
and its own lane: one writer per file. A row here never carries a class.

TWO RULES BELOW WERE MEASURED, NOT READ OFF THE CONTRACT, and the pins that
carry them say so at their own assertion:

  * a function's own docstring is not a step and is not counted as a
    statement -- the sample the drawings are pinned to records twenty
    statements for a body that holds twenty-one counting its words;
  * a node's `text` is the SOURCE as written, cut at forty-five characters
    (on a word when that keeps at least half of them), never a reprint of
    the parse tree, because a reprint changes the quotes and the brackets
    the reader wrote.
"""
import ast
import hashlib
import io
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from ambitgraph import engine_identity
from ambitgraph import pyshapes
from ambitgraph.config import ScanConfig
from ambitgraph.pipeline import advance


# ===========================================================================
# the fixture repository: one file per fact, every expectation hand-checkable
# ===========================================================================

# Every one of the eight node kinds, in one function, so a single row
# exercises the whole kind set. The docstring is here on purpose: it is the
# statement the flow must NOT carry.
_EVERY_KIND = '''\
def gather(rows):
    """What this function does, in its own words."""
    seen = []
    for row in rows:
        if row:
            seen.append(row)
        else:
            continue
    while seen:
        seen.pop()
        break
    try:
        value = int(rows[0])
    except ValueError:
        raise RuntimeError("bad")
    return seen
'''

# The text rules, each on its own line of one function: a condition written
# with double quotes (a reprint would make them single), a loop over a tuple
# target (a reprint would parenthesise it), and a statement long enough to
# be cut on a word.
_TEXT_RULES = '''\
def label(pairs, shown):
    marks = {}
    for tail, owners in pairs.items():
        if len(tail.split("/")) <= shown:
            marks[tail] = owners
    counted = alpha + beta + gamma + delta + epsilon + zeta
    return marks
'''

# A function with no branch, no loop, no raise: the zeros here are MEASURED
# zeros and must be present in its counts, not missing from them.
_NO_BRANCHES = '''\
def plain(value):
    doubled = value + value
    return doubled
'''

# A bare string that is NOT the first statement stays a step -- the
# docstring rule is narrow, and this pins the narrowness.
_LATE_STRING = '''\
def annotated(value):
    """The function's own words."""
    "a bare string that is not this function's words"
    return value
'''

# A function that calls itself, and a nested definition: the nested function
# is a step in its parent's flow and a row of its own.
_RECURSION_AND_NESTING = '''\
def countdown(n):
    def helper(m):
        return trim(m - 1)
    if n <= 0:
        return 0
    return countdown(helper(n))
'''

# A match statement: the switch kind, and cases that must each carry their
# own line so a reader can follow one to its source.
_SWITCH = '''\
def classify(value):
    match value:
        case 0:
            return "zero"
        case _:
            return "other"
'''

# A language the shapes lane does not read. It must appear among the
# languages PRESENT and not among the languages SHAPED -- absent from
# `languages_shaped` is how the page knows to say so.
_OTHER_LANGUAGE = '''\
function draw(rows) {
  return rows.length;
}
'''

# Not parseable Python. It is counted blind, never dropped in silence: a
# file nobody counted cannot be told from a file with nothing in it.
_UNPARSEABLE = '''\
def broken(:
'''


# The arms a counter counts and a drawing must draw: a try's else and
# finally, and a loop's else. Each holds exactly one statement so the pins
# can name it.
_GUARDED_ARMS = '''\
def guarded(rows):
    for row in rows:
        touched = row
    else:
        ran_clean = True
    try:
        opened = True
    except OSError:
        failed = True
    else:
        checked = True
    finally:
        closed = True
    return rows
'''

# A function whose own name is called on a RECEIVER: not recursion, because
# what the receiver holds is not resolved here.
_LOOKALIKE = '''\
def lookalike(n):
    return other.lookalike(n)
'''


def _fixture_files():
    """The fixture repository, one file per fact the pins read."""
    return {
        "pkg/guarded.py": _GUARDED_ARMS,
        "pkg/lookalike.py": _LOOKALIKE,
        "pkg/every_kind.py": _EVERY_KIND,
        "pkg/text_rules.py": _TEXT_RULES,
        "pkg/no_branches.py": _NO_BRANCHES,
        "pkg/late_string.py": _LATE_STRING,
        "pkg/recursion.py": _RECURSION_AND_NESTING,
        "pkg/switch.py": _SWITCH,
        "pkg/drawn.js": _OTHER_LANGUAGE,
        "pkg/broken.py": _UNPARSEABLE,
    }


@pytest.fixture
def shapes_repo(tmp_path):
    """Writes the fixture repository to disk, ready for a real scan."""
    repo = tmp_path / "repo"
    for relative_path, text in _fixture_files().items():
        target = repo / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return repo


@pytest.fixture
def shapes_out(tmp_path, shapes_repo, no_git):
    """Scans the fixture repository through the real pipeline entry point."""
    out = tmp_path / "out"
    advance(shapes_repo, ScanConfig(), out)
    return out


def _artifact(out):
    """The written artifact, or a failure naming the premise.

    Every pin in this file goes through here, so a run whose engine writes
    no such artifact fails on one stated premise rather than on a traceback that
    looks like a defect in the pin.
    """
    path = Path(out) / "results" / "function_shapes.json"
    assert path.exists(), (
        "premise: the engine lane that writes results/function_shapes.json "
        "has not landed yet")
    return json.load(io.open(path, encoding="utf-8"))


@pytest.fixture
def artifact(shapes_out):
    return _artifact(shapes_out)


def _row(artifact, name):
    """The one row for a function name, or a failure naming what was found."""
    found = [row for row in artifact["shapes"] if row["name"] == name]
    assert len(found) == 1, (
        "expected exactly one row named %s, found %d: %s"
        % (name, len(found), sorted(r["name"] for r in artifact["shapes"])))
    return found[0]


def _nodes(flow, found=None):
    """Every node in a flow tree, however deeply nested.

    The places a node holds nodes are READ FROM THE ENGINE'S DECLARATION, not
    retyped here: a walker with its own copy of that list is how an arm joins
    the tree and escapes the pin that was supposed to see it -- which is the
    defect this file was already pinning one layer down.
    """
    found = [] if found is None else found
    for node in flow or ():
        found.append(node)
        for key in pyshapes.BRANCH_KEYS:
            _nodes(node.get(key), found)
        for key in pyshapes.ARM_KEYS:
            for arm in node.get(key) or ():
                _nodes(arm.get("body"), found)
    return found


def _of_kind(flow, kind):
    return [node for node in _nodes(flow) if node["kind"] == kind]


# ===========================================================================
# the artifact itself
# ===========================================================================

def test_a_scan_writes_a_row_for_every_function_the_fixture_defines(shapes_out):
    """The drawing has a source for every function, not only for some: a real
    scan leaves one row per function the repository defines, nested ones
    included, and none for a function that does not exist.

    The expected set is read from the fixture's own source by the standard
    library's parser, never from the engine's walk, so a walk that skips a
    kind of definition cannot agree with itself here. The unparseable file
    contributes nothing, and neither does the file in another language.
    """
    artifact = _artifact(shapes_out)
    defined = set()
    for unit, text in _fixture_files().items():
        if not unit.endswith(".py"):
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        # every function definition at any depth, as (unit, name, line)
        defined.update((unit, node.name, node.lineno) for node in ast.walk(tree)
                       if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)))
    written = {(row["unit"], row["name"], row["def_line"])
               for row in artifact["shapes"]}
    assert defined, "premise: the fixture defines no function"
    assert written == defined, (
        "missing %s; unexpected %s"
        % (sorted(defined - written), sorted(written - defined)))


def test_the_artifact_carries_the_envelope_every_engine_artifact_carries(
        shapes_out):
    """One envelope shape across the engine, and one clock per scan: a
    reader joins this file to symbols.json on the same stamp instead of
    guessing across two write-time clocks."""
    artifact = _artifact(shapes_out)
    for field in ("v", "generated_at", "instrument", "engine",
                  "config_hash", "coverage"):
        assert field in artifact, field
    symbols = json.load(io.open(Path(shapes_out) / "results" / "symbols.json",
                                encoding="utf-8"))
    assert artifact["generated_at"] == symbols["generated_at"]


def test_the_artifact_carries_functions_and_no_classes(artifact):
    """Class rows live in object_schema.json, written by its own lane. One
    writer per file, so a reader is never told the same fact twice."""
    assert "classes" not in artifact
    assert "objects" not in artifact


def test_every_row_carries_the_fields_the_page_joins_and_draws(artifact):
    """The join is (unit, def_line) and the drawings read the other five."""
    for row in artifact["shapes"]:
        for field in ("unit", "name", "def_line", "counts", "values",
                      "calls", "recursive"):
            assert field in row, "%s missing %s" % (row.get("name"), field)


def test_the_rows_are_sorted_by_unit_and_then_by_line(artifact):
    """A sorted file diffs cleanly between two scans of one repository."""
    keys = [(row["unit"], row["def_line"]) for row in artifact["shapes"]]
    assert keys == sorted(keys)


# ===========================================================================
# the eight node kinds
# ===========================================================================

def test_a_plain_statement_is_a_step_that_carries_its_own_line(artifact):
    """Every drawn box is clickable to the line it came from."""
    steps = _of_kind(_row(artifact, "gather")["flow"], "step")
    assert steps, "no step node was recorded"
    for step in steps:
        assert isinstance(step["line"], int) and step["line"] > 0
        assert step["text"]


def test_an_if_is_a_branch_carrying_both_of_its_answers(artifact):
    """A decision whose no side is recorded nowhere leaves the reader
    unable to say what happens when the answer is no."""
    branches = _of_kind(_row(artifact, "gather")["flow"], "branch")
    assert len(branches) == 1, "expected one branch in gather"
    assert branches[0]["yes"], "the yes side is empty"
    assert branches[0]["no"], "the no side is empty"


def test_a_for_and_a_while_each_say_which_kind_of_loop_they_are(artifact):
    """The drawing labels a for and a while differently, so the kind is a
    field and never something the page reads out of the English."""
    loops = _of_kind(_row(artifact, "gather")["flow"], "loop")
    assert sorted(loop["loop"] for loop in loops) == ["for", "while"]
    for loop in loops:
        assert loop["body"], "a loop with no body was recorded"


def test_a_try_carries_its_body_and_every_handler_with_its_own_line(artifact):
    """An error path a reader cannot follow to its own except is the part of
    a flowchart people most want to jump to."""
    tries = _of_kind(_row(artifact, "gather")["flow"], "try")
    assert len(tries) == 1, "expected one try in gather"
    assert tries[0]["body"], "the try body is empty"
    handlers = tries[0]["handlers"]
    assert len(handlers) == 1, "expected one handler"
    assert isinstance(handlers[0]["line"], int) and handlers[0]["line"] > 0
    assert handlers[0]["body"], "the handler body is empty"


def test_a_return_is_an_exit_and_a_raise_is_a_raise(artifact):
    """Two ways out, drawn as two kinds."""
    flow = _row(artifact, "gather")["flow"]
    assert len(_of_kind(flow, "exit")) == 1
    assert len(_of_kind(flow, "raise")) == 1


def test_a_break_and_a_continue_each_name_which_jump_they_are(artifact):
    """A continue and a break are drawn as different arrows. Deciding which
    from the English would break the first time the wording improves or a
    second language phrases it differently.

    EACH JUMP IS CHECKED AGAINST THE STATEMENT ON ITS OWN LINE. Asserting
    only that both kinds appear would pass with the two swapped -- the pair
    is the same set either way -- so the pin reads the fixture's own source
    at the line the node claims and holds the engine to it.
    """
    source_lines = _EVERY_KIND.split("\n")
    expected = {"break": "leave", "continue": "again"}
    jumps = _of_kind(_row(artifact, "gather")["flow"], "jump")
    assert len(jumps) == 2, "expected one break and one continue"
    for jump in jumps:
        written = source_lines[jump["line"] - 1].strip()
        assert written in expected, (
            "line %d holds %r, which is no jump" % (jump["line"], written))
        assert jump["jump"] == expected[written], (
            "line %d is %r but was recorded as %r"
            % (jump["line"], written, jump["jump"]))


def test_every_jump_names_its_kind_from_the_engines_own_enumeration(artifact):
    """The kind set is whatever the walker records, never an assumed two: a
    reader must never depend on prose to recover a fact the writer knew."""
    from ambitgraph import pyshapes
    for row in artifact["shapes"]:
        for jump in _of_kind(row["flow"], "jump"):
            assert "jump" in jump, (
                "a jump node carries no kind: %r" % (jump,))
            assert jump["jump"] in pyshapes.JUMP_KINDS.values(), (
                "%r is not one of the walker's own jump kinds %r"
                % (jump["jump"], sorted(set(pyshapes.JUMP_KINDS.values()))))


def test_a_match_is_a_switch_whose_cases_each_carry_their_own_line(artifact):
    """Same reason as a try's handlers: every drawn arm is followable to
    the line it came from."""
    switches = _of_kind(_row(artifact, "classify")["flow"], "switch")
    assert len(switches) == 1, "expected one switch in classify"
    cases = switches[0]["cases"]
    assert len(cases) == 2, "expected two cases"
    for case in cases:
        assert isinstance(case["line"], int) and case["line"] > 0
        assert case["body"], "a case with no body was recorded"


def test_every_node_holds_exactly_the_arms_its_kind_is_declared_to_hold(artifact):
    """The walker's table of arms by kind is the rows' own shape: every node
    of every recorded row carries the arm keys its kind is declared to hold
    and no other, and the table names exactly the walker's arm keys."""
    # every arm key the table declares for any kind, gathered into one set
    declared = {key for keys in pyshapes.ARMS_BY_KIND.values() for key in keys}
    assert declared == set(pyshapes.BRANCH_KEYS) | set(pyshapes.ARM_KEYS)
    seen = set()
    for row in artifact["shapes"]:
        for node in _nodes(row["flow"]):
            # the arm keys this node actually carries, of all those declared
            held = {key for key in declared if key in node}
            assert held == set(pyshapes.ARMS_BY_KIND.get(node["kind"], ())), (
                row["name"], node["line"], node["kind"], sorted(held))
            seen.add(node["kind"])
    # the rows hold every kind that has arms, so no row of the table goes unread
    assert set(pyshapes.ARMS_BY_KIND) <= seen


def test_an_async_for_reads_with_its_async_keyword():
    """An `async for` loop's label keeps the keyword the author wrote, so it
    never reads as a plain `for`."""
    source = ("async def drain(feed):\n"
              "    async for item in feed:\n"
              "        print(item)\n")
    row = pyshapes.shape_module(source)[0]
    assert _of_kind(row["flow"], "loop")[0]["text"] == "async for item in feed"


def test_a_handler_of_an_exception_group_reads_as_except_star():
    """A handler of a `try/except*` reads `except*`, as written, so it never
    reads as a handler of a single exception."""
    source = ("def gather(tasks):\n"
              "    try:\n"
              "        run(tasks)\n"
              "    except* ValueError as group:\n"
              "        report(group)\n")
    row = pyshapes.shape_module(source)[0]
    handlers = _of_kind(row["flow"], "try")[0]["handlers"]
    assert [handler["text"] for handler in handlers] == ["except* ValueError as group"]


def test_a_guarded_case_reads_as_its_pattern_and_its_guard():
    """A case written with a guard runs only when the guard holds, so its
    label carries the guard after the pattern, both as the author wrote
    them; a case with no guard reads as its pattern alone."""
    source = ("def size(count):\n"
              "    match count:\n"
              "        case n if n > 3:\n"
              "            return \"many\"\n"
              "        case _:\n"
              "            return \"few\"\n")
    row = pyshapes.shape_module(source)[0]
    cases = _of_kind(row["flow"], "switch")[0]["cases"]
    assert [case["text"] for case in cases] == ["n if n > 3", "_"]


# ===========================================================================
# what a node's text says
# ===========================================================================

def test_a_branch_reads_as_its_condition_and_nothing_else(artifact):
    """MEASURED against the sample the drawings are pinned to: the label is
    the question, not the keyword and not the colon."""
    branch = _of_kind(_row(artifact, "label")["flow"], "branch")[0]
    assert branch["text"] == 'len(tail.split("/")) <= shown'


def test_a_loop_reads_as_its_header_without_the_colon(artifact):
    """Same source: the sample's loops carry no trailing colon, and a tuple
    target keeps the shape the author wrote."""
    loop = _of_kind(_row(artifact, "label")["flow"], "loop")[0]
    assert loop["text"] == "for tail, owners in pairs.items()"


def test_the_text_is_the_source_as_written_and_not_a_reprint(artifact):
    """A reprint of the parse tree turns the author's double quotes into
    single ones and parenthesises a tuple target, so the page would show a
    line the file does not contain."""
    flow = _row(artifact, "label")["flow"]
    branch = _of_kind(flow, "branch")[0]
    loop = _of_kind(flow, "loop")[0]
    assert '"' in branch["text"], "the source's own quotes did not survive"
    assert "(tail, owners)" not in loop["text"]


def test_a_line_too_long_to_draw_is_cut_on_a_word_and_says_it_was_cut(
        artifact):
    """The engine cuts once, so two screens cannot show one function two
    ways. Forty-five characters, on a word, with an ellipsis."""
    steps = _of_kind(_row(artifact, "label")["flow"], "step")
    cut = [step for step in steps if step["text"].endswith("…")]
    assert len(cut) == 1, "expected exactly one cut label in label()"
    assert cut[0]["text"] == "counted = alpha + beta + gamma + delta +…"


# Names long enough that every label below is cut. The two loops' headers
# differ only after their first word, and the handler's and the raise's only
# after their keyword, so a cut that falls back to the last space inside the
# cap leaves "for", "except" and "raise" alone and the two loops read alike.
_LONG_NAMES = '''\
def reconcile(outstanding_settlement_records, quarterly_ledger_totals):
    for outstanding_settlement_record_awaiting_reconciliation in outstanding_settlement_records:
        try:
            for ledger_total_entry_matching_this_settlement in quarterly_ledger_totals:
                raise SettlementReconciliationMismatchErrorWithAVeryLongName(outstanding_settlement_records)
        except (SettlementReconciliationMismatchError, KeyErrorRaisedWhenTheAccountIsMissing) as failure:
            return failure
    return quarterly_ledger_totals
'''


def test_a_long_label_keeps_the_cap_rather_than_its_first_word(tmp_path, no_git):
    """A label whose last space inside the cap falls early is cut at the cap,
    so it keeps forty-five characters rather than its keyword alone: the two
    loops read apart, and the handler and the raise each show what they name.

    A real scan of a file this pin writes, so the labels are the ones the page
    receives. Each expected label is the first forty-five characters of the
    header as written, then the mark.
    """
    repo = tmp_path / "long"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "long_names.py").write_text(_LONG_NAMES, encoding="utf-8")
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out)
    flow = _row(_artifact(out), "reconcile")["flow"]
    assert [node["text"] for node in _of_kind(flow, "loop")] == [
        "for outstanding_settlement_record_awaiting_re…",
        "for ledger_total_entry_matching_this_settleme…"]
    # every handler of every try in the row, in the order the code holds them
    handlers = [handler["text"] for node in _of_kind(flow, "try")
                for handler in node["handlers"]]
    assert handlers == ["except (SettlementReconciliationMismatchError…"]
    assert [node["text"] for node in _of_kind(flow, "raise")] == [
        "raise SettlementReconciliationMismatchErrorWi…"]


def test_a_cut_keeps_a_whole_word_only_when_that_keeps_half_the_cap():
    """The cut falls on the last space inside the cap when what it keeps is at
    least half of the cap, and at the cap otherwise: a statement whose last
    space inside the cap leaves 23 of the 45 characters is cut on that word,
    and one whose last space leaves 22 is cut at the 45th character."""
    source = ("def assign():\n"
              "    " + "a" * 21 + " = " + "b" * 40 + "\n"
              "    " + "a" * 20 + " = " + "b" * 40 + "\n")
    texts = [node["text"] for node in pyshapes.shape_module(source)[0]["flow"]]
    assert texts == ["a" * 21 + " =…", "a" * 20 + " = " + "b" * 22 + "…"]


def test_a_functions_own_words_are_not_a_step_in_its_flow(artifact):
    """MEASURED: the sample records twenty statements for a body holding
    twenty-one counting its docstring, and its first node is the statement
    after the words. A docstring is what a function says, not what it does."""
    row = _row(artifact, "gather")
    assert row["flow"][0]["text"] == "seen = []"
    assert not any("in its own words" in node["text"]
                   for node in _nodes(row["flow"]))


def test_a_bare_string_that_is_not_the_docstring_stays_a_step(artifact):
    """The rule above is narrow on purpose: only the first statement, only
    when it is a plain string. Anything else is a statement like any other."""
    row = _row(artifact, "annotated")
    texts = [node["text"] for node in _nodes(row["flow"])]
    assert any("a bare string" in text for text in texts), texts


# ===========================================================================
# the counts, the values, the calls
# ===========================================================================

def test_the_counts_are_the_six_the_page_draws_bars_for(artifact):
    """Six, no more and no fewer: a seventh would be drawn nowhere and a
    missing one leaves a bar the page cannot fill."""
    for row in artifact["shapes"]:
        assert set(row["counts"]) == {"statements", "branches", "loops",
                                      "exits", "raises", "depth"}, row["name"]


def test_a_count_of_zero_is_written_down_rather_than_left_out(artifact):
    """A measured zero is PRESENT. A function with no branches and a
    function nobody measured must never read the same."""
    counts = _row(artifact, "plain")["counts"]
    assert counts["branches"] == 0
    assert counts["loops"] == 0
    assert counts["raises"] == 0


def test_the_counts_of_a_hand_counted_function_are_exactly_right(artifact):
    """gather() counted by hand from the fixture above, all six.

    TWELVE STATEMENTS: seen = [] · the for · the if · seen.append(row) ·
    continue · the while · seen.pop() · break · the try · value = int(...) ·
    raise RuntimeError("bad") · return seen. Its docstring is none of them.
    One branch, two loops, one return, one raise, and a deepest nesting of
    three -- the append sits inside the if inside the for.

    STATEMENTS IS ASSERTED HERE BECAUSE NOTHING ELSE ASSERTS IT: adding seven
    to the number leaves every other pin green, so without this one the
    headline count the page draws first is pinned nowhere. The count written
    above must be exact: it is the one place a reader checks the counter
    against.
    """
    counts = _row(artifact, "gather")["counts"]
    assert counts["statements"] == 12
    assert counts["branches"] == 1
    assert counts["loops"] == 2
    assert counts["exits"] == 1
    assert counts["raises"] == 1
    assert counts["depth"] == 3


def _depth_of(source):
    """The depth count the producer writes for the first function in `source`.

    @param source: a module's text holding at least one function (str)
    @return: that function's recorded depth (int)
    """
    return pyshapes.shape_module(source)[0]["counts"]["depth"]


def test_an_elif_adds_no_level_to_the_depth():
    """An elif is written at the indentation of the if it continues, so it
    adds no level: an if, two elifs and an else over plain bodies read 2, the
    chain's own line and the bodies one indentation in. A loop inside an
    elif's body sits where a loop inside the if's own body would, so it reads
    the same depth as there.

    The parser holds an elif as an if inside the else part, the same tree an
    `else:` holding an if gives, so this pin and the one below tell the two
    apart only by what the source wrote.
    """
    assert _depth_of("def grade(x):\n"
                     "    if x == 1:\n"
                     "        a = 1\n"
                     "    elif x == 2:\n"
                     "        a = 2\n"
                     "    elif x == 3:\n"
                     "        a = 3\n"
                     "    else:\n"
                     "        a = 4\n"
                     "    return a\n") == 2
    assert _depth_of("def pick(x):\n"
                     "    if x == 1:\n"
                     "        a = 1\n"
                     "    elif x == 2:\n"
                     "        for part in x:\n"
                     "            a = part\n"
                     "    return a\n") == 3


def test_an_if_written_inside_an_else_block_adds_a_level():
    """`else:` with an if one indentation in is nesting a reader sees, so it
    adds a level where an elif adds none: the inner if's body reads 3."""
    assert _depth_of("def pick(x):\n"
                     "    if x == 1:\n"
                     "        a = 1\n"
                     "    else:\n"
                     "        if x == 2:\n"
                     "            a = 2\n"
                     "    return a\n") == 3


def test_a_body_that_holds_no_step_reads_depth_zero():
    """A body that is its docstring alone holds no step to nest, so its depth
    is 0; a body of one plain statement reads 1."""
    assert _depth_of('def nothing():\n    """Only words."""\n') == 0
    assert _depth_of("def one():\n    return 1\n") == 1


def test_a_with_block_and_a_nested_definition_add_no_level():
    """A with block's body is drawn in sequence after its header, so it adds
    no level; a function defined inside is one step here and its body is its
    own row's, so the if inside it adds none to this function."""
    assert _depth_of("def keep(path):\n"
                     "    with open(path) as handle:\n"
                     "        data = handle.read()\n"
                     "    return data\n") == 1
    assert _depth_of("def outer(x):\n"
                     "    def inner():\n"
                     "        if x:\n"
                     "            return x\n"
                     "    return inner\n") == 1


def test_a_match_case_line_adds_no_level_to_the_depth():
    """A case body is read one level in from its match statement, though the
    source writes it two indentations in, under its case line: the Shape note
    names the case line of a match among what adds no level, and this holds
    the producer to those words. A match at the body's level whose case
    bodies are plain statements reads 2."""
    assert _depth_of("def choose(x):\n"
                     "    match x:\n"
                     "        case 1:\n"
                     "            a = 1\n"
                     "        case _:\n"
                     "            a = 2\n"
                     "    return a\n") == 2


def test_values_say_where_a_name_is_set_where_it_is_read_and_if_it_leaves(
        artifact):
    """The values chart answers one question: which of these is the answer
    the caller gets."""
    values = {row["name"]: row for row in _row(artifact, "plain")["values"]}
    assert "doubled" in values, sorted(values)
    assert values["doubled"]["set"], "a name set nowhere"
    assert values["doubled"]["leaves"] is True


def test_calls_name_each_site_with_its_line_and_how_it_was_written(artifact):
    """A bare name and a receiver's attribute are different call shapes and
    the page shows them differently."""
    calls = _row(artifact, "gather")["calls"]
    kinds = {call["kind"] for call in calls}
    assert {"name", "attribute"} <= kinds, kinds
    for call in calls:
        assert isinstance(call["line"], int) and call["line"] > 0
        assert call["name"]


def test_a_function_that_calls_itself_is_recorded_as_recursive(artifact):
    """Drawn as a way back, and false everywhere else -- so the field is a
    measurement and not a default nobody set."""
    assert _row(artifact, "countdown")["recursive"] is True
    assert _row(artifact, "plain")["recursive"] is False


def test_a_nested_definition_is_a_step_in_its_parent_and_a_row_of_its_own(
        artifact):
    """The reader sees that the parent defines something, and can open that
    something's own drawing."""
    parent = _row(artifact, "countdown")
    assert any("def helper" in node["text"] for node in _nodes(parent["flow"]))
    child = _row(artifact, "helper")
    assert child["def_line"] > parent["def_line"]


def test_a_called_decorator_on_a_nested_definition_is_the_parents_call(
        tmp_path, no_git):
    """A decorator written as a call runs where the nested function is
    DEFINED, so the enclosing function makes that call.

    Its own pin, holding ONE case, so that dropping the decorator list and
    dropping the argument defaults kill different pins. A pin covering two
    cases at once reds for either and names neither.

    A BARE-NAME DECORATOR IS A DISCLOSED LIMIT, NOT AN OVERSIGHT: `@wrap` is a
    name in the parse tree and not a call, so there is nothing for the calls
    field to record, and that field states only how a call was WRITTEN -- a
    bare name, or a receiver's attribute. A decorator applied by name is a
    third thing whose kind would move the producer, the page and every
    consumer, so it is a change to the recorded contract rather than to this
    walk. `@wrap(...)` is a call and is what this pin holds.
    """
    repo = tmp_path / "decorator"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "decorator.py").write_text(
        "def wrap_with(flag):\n"
        "    return lambda function: function\n"
        "\n"
        "\n"
        "def outer(argument):\n"
        "    @wrap_with(1)\n"
        "    def inner(value):\n"
        "        return value\n"
        "    return inner\n",
        encoding="utf-8")
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out)
    artifact = _artifact(out)

    called_by_outer = {call["name"] for call in _row(artifact, "outer")["calls"]}
    assert "wrap_with" in called_by_outer, (
        "the decorator is evaluated where the nested function is defined, so "
        "it is the enclosing function's call; it names %s"
        % sorted(called_by_outer))

    called_by_inner = {call["name"] for call in _row(artifact, "inner")["calls"]}
    assert "wrap_with" not in called_by_inner, (
        "it does not run in the nested function's body; it names %s"
        % sorted(called_by_inner))


def test_an_argument_default_on_a_nested_definition_is_the_parents_call(
        tmp_path, no_git):
    """A positional argument's default runs where the nested function is
    DEFINED, so the enclosing function makes that call.

    Its own pin for the same reason as the decorator's: one case each, so a
    walk that loses one of them names which one it lost.

    The walk stops at a nested definition's edge, which is right for its body
    -- those statements have a row of their own, and crossing into them would
    credit a parent with a child's calls. A default is not in the body: it is
    evaluated once, where the definition is written. Stopping at the edge
    dropped it from BOTH rows, so a reader of either drawing could not see
    that defining the nested function calls anything at all.
    """
    repo = tmp_path / "default"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "default.py").write_text(
        "def make_default():\n"
        "    return 1\n"
        "\n"
        "\n"
        "def outer(argument):\n"
        "    def inner(value=make_default()):\n"
        "        return value\n"
        "    return inner\n",
        encoding="utf-8")
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out)
    artifact = _artifact(out)

    called_by_outer = {call["name"] for call in _row(artifact, "outer")["calls"]}
    assert "make_default" in called_by_outer, (
        "the default is evaluated where the nested function is defined, so it "
        "is the enclosing function's call; it names %s"
        % sorted(called_by_outer))

    called_by_inner = {call["name"] for call in _row(artifact, "inner")["calls"]}
    assert "make_default" not in called_by_inner, (
        "it does not run in the nested function's body; it names %s"
        % sorted(called_by_inner))


def test_a_keyword_only_default_on_a_nested_definition_is_the_parents_call(
        tmp_path, no_git):
    """A keyword-only argument's default runs at definition time too, so the
    enclosing function makes that call.

    Pinned apart from the positional case because the parse tree keeps the two
    in different places, and a keyword-only argument with NO default leaves a
    HOLE in that list -- so a walk that forgets the hole raises instead of
    recording, while a walk that forgets the list records nothing. Two
    different failures, which is why this is its own pin.
    """
    repo = tmp_path / "kwdefault"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "kwdefault.py").write_text(
        "def make_default():\n"
        "    return 1\n"
        "\n"
        "\n"
        "def outer(argument):\n"
        "    def inner(*, plain, value=make_default()):\n"
        "        return plain, value\n"
        "    return inner\n",
        encoding="utf-8")
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out)
    artifact = _artifact(out)

    called_by_outer = {call["name"] for call in _row(artifact, "outer")["calls"]}
    assert "make_default" in called_by_outer, (
        "the keyword-only default runs where the nested function is defined, "
        "so it is the enclosing function's call; it names %s"
        % sorted(called_by_outer))

    called_by_inner = {call["name"] for call in _row(artifact, "inner")["calls"]}
    assert "make_default" not in called_by_inner, (
        "it does not run in the nested function's body; it names %s"
        % sorted(called_by_inner))


def test_a_nested_classs_base_is_the_enclosing_functions_call(
        tmp_path, no_git):
    """A base class is evaluated where the class is written, so a function
    that defines a class calls whatever computes its base.

    This file records FUNCTIONS only, so the nested class gets no row of its
    own -- which is exactly why the call has to land on the enclosing
    function: there is nowhere else for a reader to see it at all.
    """
    repo = tmp_path / "classbase"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "classbase.py").write_text(
        "def pick_base():\n"
        "    return object\n"
        "\n"
        "\n"
        "def outer(argument):\n"
        "    class Thing(pick_base()):\n"
        "        pass\n"
        "    return Thing\n",
        encoding="utf-8")
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out)
    artifact = _artifact(out)

    called_by_outer = {call["name"] for call in _row(artifact, "outer")["calls"]}
    assert "pick_base" in called_by_outer, (
        "the base is computed where the class is written, so it is the "
        "enclosing function's call; it names %s" % sorted(called_by_outer))


def test_a_nested_classs_keyword_is_the_enclosing_functions_call(
        tmp_path, no_git):
    """A class keyword -- a metaclass, or any other -- is evaluated where the
    class is written, so it is the enclosing function's call.

    Pinned apart from the base because the parse tree holds a keyword in its
    own list, wrapped in a node whose value is the expression, so a walk that
    reaches the bases can still miss every one of these.
    """
    repo = tmp_path / "classkw"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "classkw.py").write_text(
        "def pick_meta():\n"
        "    return type\n"
        "\n"
        "\n"
        "def outer(argument):\n"
        "    class Thing(metaclass=pick_meta()):\n"
        "        pass\n"
        "    return Thing\n",
        encoding="utf-8")
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out)
    artifact = _artifact(out)

    called_by_outer = {call["name"] for call in _row(artifact, "outer")["calls"]}
    assert "pick_meta" in called_by_outer, (
        "the keyword is evaluated where the class is written, so it is the "
        "enclosing function's call; it names %s" % sorted(called_by_outer))


def test_a_definition_two_levels_deep_credits_its_own_parent_not_the_outermost(
        tmp_path, no_git):
    """A definition-time call belongs to the scope that WRITES the definition,
    which two levels down is the middle unit and not the outermost one.

    Every other pin on this behaviour is one level deep, where "the enclosing
    scope" and "the function being scanned" are the same thing and a walk
    could be right by accident. Here they come apart: the middle unit is BOTH
    an enclosing scope, for the definition it writes, AND a stopped-at edge,
    for the scan of the unit above it. If the stop at a nested body were ever
    removed, the outermost unit would collect its grandchild's work and this
    pin would be the one to say so.

    It was argued that depth needs no special handling, because each unit's
    row is built from its own walk rather than from a depth-aware branch. That
    is an argument, and this is the measurement.
    """
    repo = tmp_path / "twolevel"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "twolevel.py").write_text(
        "def make_default():\n"
        "    return 1\n"
        "\n"
        "\n"
        "def outer(argument):\n"
        "    def middle(flag):\n"
        "        def inner(value=make_default()):\n"
        "            return value\n"
        "        return inner\n"
        "    return middle\n",
        encoding="utf-8")
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out)
    artifact = _artifact(out)

    middle = {call["name"] for call in _row(artifact, "middle")["calls"]}
    assert "make_default" in middle, (
        "the middle unit writes the definition, so the default is its call; "
        "it names %s" % sorted(middle))

    outermost = {call["name"] for call in _row(artifact, "outer")["calls"]}
    assert "make_default" not in outermost, (
        "the outermost unit writes no default and must not collect its "
        "grandchild's; it names %s" % sorted(outermost))

    innermost = {call["name"] for call in _row(artifact, "inner")["calls"]}
    assert "make_default" not in innermost, (
        "the default does not run in the body it belongs to; it names %s"
        % sorted(innermost))


@pytest.mark.skipif(sys.version_info < (3, 13),
                    reason="a type parameter DEFAULT is 3.13 syntax; on 3.11 "
                           "and 3.12 the fixture would not parse and the file "
                           "would be counted blind, failing for the wrong "
                           "reason")
def test_a_type_parameters_default_is_not_a_definition_time_call(
        tmp_path, no_git):
    """A type parameter's default is NOT evaluated where the definition is
    written, so it is not the enclosing unit's call and must not be recorded
    as one.

    THIS PIN PROTECTS AN ABSENCE, which is the opposite of the pins above it.
    A reader of the definition-time walk will notice that a definition's type
    parameters are the one part it does not cross, and the obvious repair is
    to cross them. That repair would be WRONG, and this pin is what refuses
    it.

    MEASURED RATHER THAN REASONED, because the behaviour is surprising: for a
    unit written `def unit[T = make_default()](value=arg_default())`, after the
    definition and before any call only the ARGUMENT default has run. After
    calling the unit, still only the argument default. The type parameter's
    default runs when the default is first TOUCHED, which may be never. It is
    lazily evaluated, so crediting it to the enclosing unit would claim a call
    that nothing makes.

    ⚠ IT CANNOT RUN EVERYWHERE, and that is stated rather than left to a
    silent skip: the syntax needs 3.13 while this package supports 3.11
    upward, so on a 3.11 or 3.12 leg this guard does not execute at all. The
    protection that works on every version is the note in the walk's own
    docstring; this pin is the mechanical half, and it covers the newest leg
    only.
    """
    repo = tmp_path / "typeparam"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "typeparam.py").write_text(
        "def make_default():\n"
        "    return int\n"
        "\n"
        "\n"
        "def outer(argument):\n"
        "    def inner[T = make_default()](value):\n"
        "        return value\n"
        "    return inner\n",
        encoding="utf-8")
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out)
    artifact = _artifact(out)

    # asking for the row is also what refuses a vacuous pass: if the fixture
    # did not parse, the scan counts the file blind, no row exists, and this
    # demand fails -- so an unparsed fixture reds the pin rather than letting
    # an absent call look like a correct absence
    outermost = _row(artifact, "outer")
    called = {call["name"] for call in outermost["calls"]}
    assert "make_default" not in called, (
        "a type parameter's default is evaluated lazily, not where the "
        "definition is written, so it is nobody's definition-time call; the "
        "enclosing unit names %s" % sorted(called))


# ===========================================================================
# the bound, and the three absence states
# ===========================================================================

def test_a_function_larger_than_the_bound_carries_no_flow_and_says_so(
        tmp_path, no_git):
    """An ordinary function stays far below the bound, so the refusal is
    exercised by a function built to exceed it. The page says the function
    is larger than what this scan records, rather than drawing a lie."""
    repo = tmp_path / "big"
    (repo / "pkg").mkdir(parents=True)
    body = "\n".join("    step_%d = %d" % (i, i) for i in range(500))
    (repo / "pkg" / "huge.py").write_text(
        "def huge():\n" + body + "\n", encoding="utf-8")
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out)
    row = _row(_artifact(out), "huge")
    assert row["over_bound"] is True
    assert "flow" not in row


def test_coverage_names_the_languages_present_and_the_ones_it_shaped(
        artifact):
    """Absent from `languages_shaped` is how a page knows to say the lane
    read no structure for this file's language, rather than drawing nothing
    and leaving the reader to guess why."""
    coverage = artifact["coverage"]
    assert "py" in coverage["languages_present"]
    assert "py" in coverage["languages_shaped"]
    assert "js" in coverage["languages_present"]
    assert "js" not in coverage["languages_shaped"]


def test_a_file_the_parser_cannot_read_is_counted_blind_not_dropped(artifact):
    """A file nobody could read and a file with nothing in it are two
    states, and only a counted one can be told apart from the other."""
    assert artifact["coverage"]["blind"].get("py_parse_error") == 1
    assert not any(row["unit"].endswith("broken.py")
                   for row in artifact["shapes"])


def test_the_text_cap_is_stated_so_the_page_can_say_who_cut_a_label(artifact):
    """The page does its own fitting after this one, so a producer cut is a
    second cut in series. Without the number the page cannot tell a label
    THIS engine shortened from one it shortened itself, and it would imply
    it did the cutting. The page reads the number, so it has a reader."""
    assert artifact["coverage"]["bounds"]["text_cap"] == 45


def test_the_bound_is_stated_even_when_it_refuses_nothing(artifact):
    """The bound is a measurement of this run, so a reader can tell a run
    that refused nothing from a run that never had a bound at all."""
    bounds = artifact["coverage"]["bounds"]
    assert bounds["max_nodes_per_function"] == 400
    assert bounds["functions_over_bound"] == 0


# ===========================================================================
# every statement the counter counts is a statement the drawing draws
# ===========================================================================

def test_a_try_draws_its_else_and_its_finally_not_only_its_handlers(artifact):
    """An arm the counts include and the drawing omits makes one function
    read two ways on one page. `else` runs when the body raised nothing and
    `finally` runs whatever happened; both are drawn, and both are present
    and empty when the source has none, the way a branch's no side is."""
    node = _of_kind(_row(artifact, "guarded")["flow"], "try")[0]
    assert [n["text"] for n in node["otherwise"]] == ["checked = True"]
    assert [n["text"] for n in node["always"]] == ["closed = True"]


def test_a_loop_draws_the_else_that_runs_when_it_was_not_broken(artifact):
    """Same rule one statement over: a for/while `else` is counted, so it is
    drawn."""
    node = _of_kind(_row(artifact, "guarded")["flow"], "loop")[0]
    assert [n["text"] for n in node["otherwise"]] == ["ran_clean = True"]


def test_every_counted_statement_is_drawn_somewhere(artifact):
    """The general form of the two pins above, so the next arm added to the
    language cannot slip between the counter and the drawing: for every row
    that carries a flow, the number of nodes drawn equals the number of
    statements counted."""
    for row in artifact["shapes"]:
        if "flow" not in row:
            continue
        assert len(_nodes(row["flow"])) == row["counts"]["statements"], (
            "%s draws %d nodes for %d counted statements"
            % (row["name"], len(_nodes(row["flow"])),
               row["counts"]["statements"]))


def test_a_nested_function_keeps_its_own_names_and_calls(artifact):
    """One function means one thing to every field of its row. A walk that
    descends into a nested definition gives the parent the child's names and
    the child's calls -- the same work counted twice, and a parent credited
    with a call it does not make."""
    parent = _row(artifact, "countdown")
    child = _row(artifact, "helper")
    # `trim` is called ONLY inside helper, so a parent that claims it has
    # walked past its own edge
    assert not any(call["name"] == "trim" for call in parent["calls"]), (
        "the parent claims a call only its nested function makes")
    assert any(call["name"] == "trim" for call in child["calls"])
    # and the boundary must not over-exclude: countdown really does call
    # helper, so that call stays on the parent's row
    assert any(call["name"] == "helper" for call in parent["calls"])
    assert child["def_line"] > parent["def_line"]


def test_a_call_through_a_receiver_is_not_read_as_recursion(artifact):
    """`obj.run()` inside a function named `run` reaches whatever obj holds,
    which this lane does not resolve. Counting it would make an ordinary method
    call on an unrelated object read as a function calling itself."""
    assert _row(artifact, "lookalike")["recursive"] is False
    assert _row(artifact, "countdown")["recursive"] is True


def test_a_file_that_cannot_be_read_is_counted_apart_from_an_empty_one(
        tmp_path, no_git, monkeypatch):
    """The scan's cache answers an unreadable file with the empty string,
    which parses perfectly and yields no functions -- so a file nobody could
    read would leave exactly the trace of a file with nothing in it, and the
    page would say "measured, nothing to draw" over a file never read."""
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "fine.py").write_text("def kept():\n    return 1\n",
                                          encoding="utf-8")
    (repo / "pkg" / "sealed.py").write_text("def lost():\n    return 2\n",
                                            encoding="utf-8")
    from ambitgraph import symbols as symbols_module
    real_raw = symbols_module.FileCache.raw

    def _unreadable(self, uid):
        # the cache's own behaviour for a file the disk refuses
        return "" if uid.endswith("sealed.py") else real_raw(self, uid)

    monkeypatch.setattr(symbols_module.FileCache, "raw", _unreadable)
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out, deterministic=True)
    artifact = _artifact(out)
    assert artifact["coverage"]["blind"].get("py_unreadable") == 1
    assert not any(row["unit"].endswith("sealed.py")
                   for row in artifact["shapes"])
    assert any(row["name"] == "kept" for row in artifact["shapes"])


def test_each_blind_file_is_named_by_its_uid_with_the_class_that_blinded_it(
        tmp_path, no_git, monkeypatch):
    """The per-class counts say how many files the scan could not shape and
    never which. A page that has to say "this file was not read" over one
    particular file needs its uid, so every blind file is listed by uid with
    its own class -- and the counts stay exactly what they were, derivable
    from the list rather than replaced by it."""
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "fine.py").write_text("def kept():\n    return 1\n",
                                          encoding="utf-8")
    (repo / "pkg" / "sealed.py").write_text("def lost():\n    return 2\n",
                                            encoding="utf-8")
    (repo / "pkg" / "broken.py").write_text(_UNPARSEABLE, encoding="utf-8")
    from ambitgraph import symbols as symbols_module
    real_raw = symbols_module.FileCache.raw

    def _unreadable(self, uid):
        # the cache's own behaviour for a file the disk refuses
        return "" if uid.endswith("sealed.py") else real_raw(self, uid)

    monkeypatch.setattr(symbols_module.FileCache, "raw", _unreadable)
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out, deterministic=True)
    coverage = _artifact(out)["coverage"]
    assert coverage["blind_by_uid"] == {"pkg/broken.py": "py_parse_error",
                                        "pkg/sealed.py": "py_unreadable"}
    assert coverage["blind"] == {"py_parse_error": 1, "py_unreadable": 1}


def test_a_scan_with_nothing_blind_says_so_with_an_empty_list(tmp_path, no_git):
    """Present and empty means measured with nothing blind. An artifact from
    an engine older than this field carries no such key, and the two must
    never read alike: a page that met no key cannot know nothing was blind."""
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "fine.py").write_text("def kept():\n    return 1\n",
                                          encoding="utf-8")
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out, deterministic=True)
    coverage = _artifact(out)["coverage"]
    assert "blind_by_uid" in coverage
    assert coverage["blind_by_uid"] == {}
    assert coverage["blind"] == {}


def test_a_file_listed_twice_is_counted_once_so_the_counts_equal_the_list(
        tmp_path):
    """A repository caught mid-merge lists an unmerged file once per stage,
    so the same uid can reach this lane more than once. The per-class counts
    are derived from the per-uid list rather than kept beside it, so one
    blind file is counted once whatever the listing did."""
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "broken.py").write_text(_UNPARSEABLE, encoding="utf-8")
    listed_twice = {"files": [{"uid": "pkg/broken.py", "lang": "py"},
                              {"uid": "pkg/broken.py", "lang": "py"}]}
    artifact = pyshapes.build_function_shapes_artifact(
        repo, listed_twice, ScanConfig(), generated_at="generated")
    coverage = artifact["coverage"]
    assert coverage["blind_by_uid"] == {"pkg/broken.py": "py_parse_error"}
    assert coverage["blind"] == {"py_parse_error": 1}


def test_the_fixture_scan_presents_the_per_uid_state_and_names_its_broken_file(
        artifact):
    """The two pins above each build their own repository; this one holds the
    shared fixture to the same contract, so the field cannot pass by being
    present only in the cases written to look for it."""
    coverage = artifact["coverage"]
    assert "blind_by_uid" in coverage
    assert coverage["blind_by_uid"].get("pkg/broken.py") == "py_parse_error"
    counted = {}
    for blind_class in coverage["blind_by_uid"].values():
        counted[blind_class] = counted.get(blind_class, 0) + 1
    assert counted == coverage["blind"]


def test_each_jump_says_in_words_what_its_arrow_does(artifact):
    """The drawing acts on the kind; a person reads the words. Swapping the
    words left every other pin green, so the words are pinned too -- a label
    that says "next round of the loop" over a break is a false sentence on
    the page whatever the arrow does."""
    source_lines = _EVERY_KIND.split("\n")
    said = {"break": "leave the loop", "continue": "next round of the loop"}
    for jump in _of_kind(_row(artifact, "gather")["flow"], "jump"):
        written = source_lines[jump["line"] - 1].strip()
        assert jump["text"] == said[written], (
            "line %d is %r and reads %r" % (jump["line"], written,
                                            jump["text"]))


# ===========================================================================
# the artifact is a member of the free plane, with everything that follows
# ===========================================================================

def _plane_line(result):
    """The one sentence a scan prints about its own run directory."""
    return result["free_plane"]


def test_the_shapes_carry_the_digest_of_the_inventory_on_disk(shapes_out):
    """A stamped artifact says which inventory it describes, or a run whose
    files were written over two different scans reads as agreeing when it
    does not. Its two siblings both carry this; so must this one, or the
    coherence check cannot speak about it at all."""
    artifact = _artifact(shapes_out)
    inventory_digest = hashlib.sha256(
        (Path(shapes_out) / "inventory.json").read_bytes()).hexdigest()
    assert artifact["coverage"]["inventory_sha256"] == inventory_digest


def test_a_changed_engine_restamps_the_shapes_rather_than_leaving_them(
        tmp_path, shapes_repo, no_git, monkeypatch):
    """The free plane is regenerated when the engine moves, and this artifact
    is part of that plane. An artifact left behind by the deletion carries an
    older engine's fingerprint over newer code -- present, readable, and
    wrong, which is the state a stamp exists to make impossible."""
    out = tmp_path / "out"
    advance(shapes_repo, ScanConfig(), out, deterministic=True)
    first = _artifact(out)["engine_fingerprint"]
    moved = "d" * 64
    monkeypatch.setattr(engine_identity, "compute_fingerprint",
                        lambda: moved)
    advance(shapes_repo, ScanConfig(), out, deterministic=True)
    assert _artifact(out)["engine_fingerprint"] == moved, (
        "the shapes were left stamped by an engine that is not running")
    assert first != moved


def test_a_run_written_before_this_artifact_existed_is_coherent(
        tmp_path, shapes_repo, no_git):
    """THE STATE EVERY EXISTING RUN ARRIVES IN AT AN UPGRADE: the engine
    learns to write another file, so a run made by the older engine holds
    every file that engine knew how to write -- and is COMPLETE.

    Being present or the run is incoherent, and being rebuilt when the engine
    moves, are two different questions about an artifact. This one answers no
    to the first: a run without it is whole, says nothing about damage, and
    silently gains the file on the next scan. Answering yes would call every
    run anyone already has incoherent the moment they upgrade -- a false word
    over their own finished work.
    """
    out = tmp_path / "out"
    advance(shapes_repo, ScanConfig(), out, deterministic=True)
    (Path(out) / "results" / "function_shapes.json").unlink()
    line = _plane_line(advance(shapes_repo, ScanConfig(), out,
                               deterministic=True))
    assert "incoherent" not in line, (
        "a run whole but for this artifact was called damaged: %s" % line)
    assert "function_shapes.json" not in line, line
    assert _artifact(out)["shapes"], "the next scan did not write the file"


def test_the_gained_artifact_joins_the_run_it_landed_in_not_the_scan_that_wrote_it(
        tmp_path, shapes_repo, no_git):
    """THE PATH THE TWO-PREDICATE SHAPE BLESSES, and the one where a single
    clock per run is easiest to lose.

    A run written before this artifact existed is coherent and silently GAINS
    the file on the next scan. On that path its siblings are write-once and
    keep the clock of the run they belong to, so an artifact stamped with the
    clock of the scan that merely materialised it would carry a moment no
    other file in the directory shares -- and the join a reader is promised,
    one run's files on one stamp, would be false exactly here.

    The rows are derived from a repository the verdict has already found
    unchanged, so they describe what the run describes: the run's clock is
    the true one, not the visit's.

    THE SECOND SCAN'S CLOCK IS MOVED ON PURPOSE. The shared stamp has
    one-second resolution, so two scans in the same second produce the same
    string and this pin would pass over the defect by luck of the clock --
    a pin whose discriminating power depends on a tick is vacuous most of
    the time it runs.
    """
    import ambitgraph.pipeline as pipeline_module

    out = tmp_path / "out"
    advance(shapes_repo, ScanConfig(), out, deterministic=True)
    symbols_path = Path(out) / "results" / "symbols.json"
    run_clock = json.load(io.open(symbols_path, encoding="utf-8"))["generated_at"]
    (Path(out) / "results" / "function_shapes.json").unlink()

    later = datetime(2031, 4, 5, 6, 7, 8, tzinfo=timezone.utc)

    class _MovedClock:
        """Stands in for `datetime` so the visiting scan cannot share the
        first scan's second."""

        @staticmethod
        def now(tz=None):
            return later

    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(pipeline_module, "datetime", _MovedClock)
        advance(shapes_repo, ScanConfig(), out, deterministic=True)

    # the premise, twofold: the sibling really did keep the older run's clock,
    # and the visiting scan really did carry a different one -- without both,
    # this pin would pass over a directory where nothing could have diverged
    assert json.load(io.open(symbols_path, encoding="utf-8"))[
        "generated_at"] == run_clock, "premise: symbols.json was rewritten"
    assert run_clock != later.strftime("%Y-%m-%dT%H:%M:%SZ"), (
        "premise: the visiting scan's clock was not moved")
    assert _artifact(out)["generated_at"] == run_clock, (
        "the gained artifact carries the visiting scan's clock, not the "
        "clock of the run it now belongs to")


def test_an_engine_change_rebuilds_this_artifact_with_the_plane(
        tmp_path, shapes_repo, no_git, monkeypatch):
    """The other predicate, and the reason absence is not simply ignored: when
    the engine moves, this file is removed and rebuilt with the plane, or it
    would sit stale beside freshly stamped neighbours -- present, readable and
    wrong, which is worse than absent."""
    out = tmp_path / "out"
    advance(shapes_repo, ScanConfig(), out, deterministic=True)
    before = _artifact(out)["engine_fingerprint"]
    moved = "f" * 64
    monkeypatch.setattr(engine_identity, "compute_fingerprint",
                        lambda: moved)
    line = _plane_line(advance(shapes_repo, ScanConfig(), out,
                               deterministic=True))
    assert "the engine changed" in line, line
    assert _artifact(out)["engine_fingerprint"] == moved
    assert before != moved


def test_two_scans_of_one_repository_write_the_same_shapes(
        tmp_path, shapes_repo, no_git):
    """Determinism as everywhere: the same repository scanned twice leaves
    the same rows, so a diff between two runs is a change in the code.

    WHAT THIS PIN REACHES, stated because its name promises more than it
    holds: both scans run in ONE process, so it catches state leaking from
    one scan into the next and content that varies with the clock, and it
    does NOT reach anything that varies only between processes, such as a
    hash seed deciding an iteration order. That arm belongs to the scan's
    own cross-process identity pins, which run the engine twice for real.
    """
    first, second = tmp_path / "one", tmp_path / "two"
    advance(shapes_repo, ScanConfig(), first)
    advance(shapes_repo, ScanConfig(), second)
    one, two = _artifact(first), _artifact(second)
    assert json.dumps(one["shapes"], sort_keys=True) == \
        json.dumps(two["shapes"], sort_keys=True)
    assert one["coverage"] == two["coverage"]
