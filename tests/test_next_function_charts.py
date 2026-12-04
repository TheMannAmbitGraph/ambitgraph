"""The Library's per-function charts, read against the engine's own rows.

The rows here are never typed: each one is cut by `pyshapes.shape_module`
from the invented source in tests/fixtures/function_charts_source.txt, whose
functions put at least one node in every arm the producer records -- an
if's two answers, a loop's body and its else, a try's body, handler, else
and finally, and a match's cases -- with loops, both jump kinds and ways out
of the function among those nodes, and a loop whose body holds a jump or a
way out under each of those arms. The expectations are computed from
those rows through the producer's own arm lists (`pyshapes.BRANCH_KEYS` and
`pyshapes.ARM_KEYS`), so a chart that skips an arm the producer records
reds here however the arm is spelled.

The charts run for real in node, from the module list the page serves; the
end-to-end pins scan the same source through the real pipeline and drive
the real LibraryView over the real payload.
"""
import html as _html
import json
import re
from pathlib import Path

import pytest

import jsexec
from ambitgraph import omniscient_next, pyshapes
from ambitgraph.config import ScanConfig
from ambitgraph.pipeline import advance
from test_next_library_functions import (  # noqa: F401  (payload is a fixture)
    _fn_entry, _render, _strip_tags, floor_out, floor_repo, payload)

SOURCE = Path(__file__).resolve().parent / "fixtures" / "function_charts_source.txt"

#: The words a loop's else arm is drawn under: it runs only when the loop
#: finished every round without a `break`.
ELSE_WORDS = "when the loop ends without leaving early"

#: The sentence a function with no loop statement of its own body is given in
#: place of a chart. The producer records the loop statements of the function's
#: own body only, never a comprehension's and never one written inside a
#: function or class the function defines, so the sentence speaks of that body
#: and names both.
NO_LOOPS = ("This function's own body has no for or while statement; a loop inside "
            "a comprehension, or inside a function or class this one defines, is "
            "not counted here.")

#: The words a sentence would open with if it said the function, rather than
#: its own body, holds no loop statement; false of a function whose loop sits
#: inside a function or class it defines.
NO_LOOPS_ANYWHERE = "This function has no for or while statement"

#: The sentence a file page carries when its language is not among those the
#: run read function structure for; the run's own languages follow it. It names
#: what was read for function structure, never every language the run read,
#: since a run reads other languages for their symbols.
NOT_READ_LANGUAGE = ("Function charts are drawn only for the languages this run read "
                     "function structure for: ")

#: The sentence a file page carries when the run recorded no function
#: structure at all.
NO_STRUCTURE_RUN = "This run recorded no function structure, so no function carries a Diagram."

#: The sentence a file page carries when the run read its language but its
#: parser could not parse the file.
UNPARSED_FILE = "This scan could not parse this file as Python, so its functions carry no Diagram."

#: The sentence a file page carries when the run read its language but could
#: not read the file from the disk.
UNREADABLE_FILE = "This scan could not read this file, so its functions carry no Diagram."

#: The sentence a file page carries when the run set the file aside for a
#: reason the page has no words for; it states the fact and names no reason.
UNREAD_STRUCTURE = ("This scan could not read this file's function structure, "
                    "so its functions carry no Diagram.")

#: Every sentence a file page may carry for a file whose structure the run
#: could not read.
NOT_READ_FILE_SENTENCES = (UNPARSED_FILE, UNREADABLE_FILE, UNREAD_STRUCTURE)

#: The middle of the sentence a page of a read file carries when some of its
#: functions have no structure at their line; a count opens it.
UNPLACED = " of this file's functions carr"

#: What a structure the scan set aside reads as when its name is bound more
#: than once in one scope.
SAME_NAME_WORDS = "of a name bound more than once in one scope"

#: The words a file page says when the scan found no static inbound edge to
#: it, and when it found at least one.
NO_INBOUND = "No static inbound edge"
SOME_INBOUND = "Static inbound edge present"

#: The mark a file page's characteristics carry for a file at either end of a
#: proven edge, and for a file at neither.
WIRED = "✓ wired"
UNLINKED = "● unlinked"

#: An invented repository that puts one file at each place a proven edge can
#: leave it: top.py imports and calls mid.py, which imports and calls leaf.py,
#: and alone.py has no edge. lone.c names held.h in an angle include, which
#: the scan matches to the file but never proves, and held.h itself names
#: util.h in a quoted include, which the scan proves.
EDGE_ENDS_FILES = {
    "top.py": "import mid\n\n\ndef run():\n    return mid.step()\n",
    "mid.py": "import leaf\n\n\ndef step():\n    return leaf.base()\n",
    "leaf.py": "def base():\n    return 1\n",
    "alone.py": "def solo():\n    return 2\n",
    "lone.c": "#include <held.h>\n\nint lone(void) { return 0; }\n",
    "held.h": "#include \"util.h\"\n\nint held(void);\n",
    "util.h": "int util(void);\n",
}

#: The opening of one loop card in the chart's markup; each card is a flat
#: sibling of the next, so the text between two openings is one card's own.
CARD_OPEN = '<div class="ch-card ch-loop"'

#: What the chart strip says the loops chart shows: the loop statements of the
#: function's own body, which are what it draws, never every loop.
LOOPS_NOTE = ("each for and while statement of this function's own body, what its body "
              "holds, and its ways back and out")

#: The line under a loops chart's cards saying which loops it never draws.
LOOPS_NOT_DRAWN = ("A loop inside a comprehension, or inside a function or class this one "
                   "defines, is not drawn here.")

#: The opening of that line in the chart's markup; it follows the last card.
LOOPS_NOT_DRAWN_OPEN = '<div class="ch-loops-note">'

#: How far each loop that holds a card's loop indents the card, in pixels.
INDENT_PX = 18

#: The characters markup gives a meaning to; the page escapes every one.
MARKUP_CHARACTERS = set("<>&\"'")

#: The arms a loop's own rows are found under somewhere in the source, each as
#: (node kind, arm key) of the first arm below the loop: a question's no
#: answer, a try's body, handler, else and finally, and a match's case.
UNDER_A_LOOP = {("branch", "no"), ("try", "body"), ("try", "handlers"), ("try", "otherwise"),
                ("try", "always"), ("switch", "cases")}


# ===========================================================================
# the rows, derived by the producer
# ===========================================================================

def _rows():
    """The producer's rows for the invented source, by function name.

    @return: function name -> its shape row, as `pyshapes.shape_module`
        cut it (dict)
    """
    rows = pyshapes.shape_module(SOURCE.read_text(encoding="utf-8"))
    assert rows is not None, "the invented source no longer parses"
    return {row["name"]: row for row in rows}


def _children(node):
    """Every arm one flow node holds, read through the producer's own lists.

    @param node: one flow node (dict)
    @return: (arm key, the arm's own record or None, the arm's nodes) for
        each arm present (list of tuple)
    """
    # an if's answers, a loop's body and else, and a try's body, else and
    # finally are lists held directly under their own key
    found = [(key, None, node[key]) for key in pyshapes.BRANCH_KEYS if key in node]
    # a try's handlers and a match's cases are records, each holding its
    # list under "body"; a missing list of records or body reads as empty
    for key in pyshapes.ARM_KEYS:
        found.extend((key, arm, arm.get("body") or []) for arm in node.get(key) or ())
    return found


def _all_nodes(nodes):
    """Every node of a flow tree, however deep.

    @param nodes: a list of flow nodes (list of dict)
    @return: each node followed by everything its arms hold (list of dict)
    """
    return [node for node, _trail in _trails(nodes)]


def _trails(nodes, trail=()):
    """Every node of a flow tree, each with the arms that lead down to it.

    @param nodes: a list of flow nodes, or None (list of dict)
    @param trail: the arms from the function's top down to these nodes, each
        (the node holding the arm, the arm's key, the arm's own record or
        None) (tuple)
    @return: (node, its trail) for every node, each node before everything
        its arms hold (list of tuple)
    """
    found = []
    for node in nodes or ():
        found.append((node, trail))
        for key, record, arm_nodes in _children(node):
            found.extend(_trails(arm_nodes, trail + ((node, key, record),)))
    return found


def _acts_on(trail):
    """Where a jump's loop is entered on its trail: the last arm on it that
    is a loop's body, since a jump acts on the nearest loop whose rounds it
    runs in.

    @param trail: the arms down to a jump (tuple)
    @return: that arm's index on the trail, or -1 when no loop's body holds
        the jump (int)
    """
    # the index of every arm on the trail that is a loop's body
    entered = [at for at, (owner, key, _record) in enumerate(trail)
               if owner["kind"] == "loop" and key == "body"]
    return entered[-1] if entered else -1


def _loops(row):
    """Every loop node in one function's flow, in source order.

    @param row: one shape row (dict)
    @return: the loop nodes (list of dict)
    """
    return [node for node in _all_nodes(row.get("flow")) if node["kind"] == "loop"]


def _listed(row, loop, key):
    """The jumps and ways out one part of a loop's card lists.
    Logic: walks the whole function, so each node's trail runs from the
      function's top. A return or raise leaves every loop around it, so it
      is listed in each part of a card whose arm holds it. A jump acts on
      the nearest loop whose body holds it: it is listed in that loop's body
      part, and in the else part of each loop whose else arm holds it inside
      that nearest loop.

    @param row: one shape row (dict)
    @param loop: one loop node of that row (dict)
    @param key: "body" for the card's own rows, "otherwise" for its else
        part (str)
    @return: (node, the arms between the part's own arm and the node, the
        loop a jump acts on or None) for each listed node (list of tuple)
    """
    found = []
    for node, trail in _trails(row["flow"]):
        if node["kind"] not in ("jump", "exit", "raise"):
            continue
        # where on the trail the part's own arm is entered, when it is at all
        at = next((at for at, (owner, arm_key, _record) in enumerate(trail)
                   if owner is loop and arm_key == key), None)
        if at is None:
            continue
        target = None
        if node["kind"] == "jump":
            entered = _acts_on(trail)
            # the body part lists a jump only when this loop's body is the one
            # it acts on; the else part lists it only when the loop it acts on
            # is entered above this loop's else arm, so outside this loop
            if (entered != at) if key == "body" else not 0 <= entered < at:
                continue
            target = trail[entered][0]
        found.append((node, trail[at + 1:], target))
    return found


def _owned(row, loop, kinds):
    """The nodes of the given kinds a loop's card lists as its own rows.

    @param row: one shape row (dict)
    @param loop: one loop node of that row (dict)
    @param kinds: the node kinds to collect (set of str)
    @return: the matching nodes (list of dict)
    """
    # the nodes the card's body part lists, kept when their kind is asked for
    return [node for node, _below, _target in _listed(row, loop, "body")
            if node["kind"] in kinds]


def _handlers_over(row, target):
    """The handlers in force over one node: those of every try whose body
    holds it, the nearest try's first and each try's in source order.

    @param row: one shape row (dict)
    @param target: one node of that row (dict)
    @return: the handler records (list of dict)
    """
    # the arms that lead from the function's top down to the target
    trail = next(trail for node, trail in _trails(row["flow"]) if node is target)
    # walking that trail from the target up, each try whose body holds the
    # target gives its handlers, in the order the try writes them
    return [handler for owner, key, _record in reversed(trail)
            if owner["kind"] == "try" and key == "body"
            for handler in owner["handlers"]]


def _owner_text(step):
    """The producer's own text for the arm one step of a trail enters: a
    handler's or a case's own, otherwise the text of the node holding it.

    @param step: (the node holding the arm, its key, its record or None) (tuple)
    @return: the text (str)
    """
    owner, _key, record = step
    return (record or owner)["text"]


def _worded(below):
    """The arms of a trail a card states as conditions: every arm but a
    try's own body, which runs with no condition.

    @param below: the arms between a part of a card and a node (tuple)
    @return: those arms, in order (list of tuple)
    """
    # every step of the trail but one that enters a try's own body
    return [step for step in below if not (step[0]["kind"] == "try" and step[1] == "body")]


# ===========================================================================
# the harness: the shipped charts module, run in node
# ===========================================================================

def _draw(kind, shape):
    """The markup the served charts module writes for one chart of one row.

    @param kind: the chart's key (str)
    @param shape: one shape row, or None (dict or None)
    @return: the chart's markup (str)
    """
    if not jsexec.NODE:
        pytest.skip("node not available")
    source = jsexec.served_source(omniscient_next._DIR, "charts.js",
                                  deps=("escape.js",))
    # one appended line draws the chart of PAYLOAD (the row node_eval hands
    # the script) and prints the markup as JSON
    script = (source + "\nconsole.log(JSON.stringify({html: CodeCharts.draw(" +
              json.dumps(kind) + ", PAYLOAD)}));")
    return jsexec.node_eval(script, shape)["html"]


def _kinds():
    """The charts the served charts module offers, in its own order.

    @return: each kind's record, its key, label and note (list of dict)
    """
    if not jsexec.NODE:
        pytest.skip("node not available")
    source = jsexec.served_source(omniscient_next._DIR, "charts.js",
                                  deps=("escape.js",))
    # one appended line prints the module's list of kinds as JSON
    script = source + "\nconsole.log(JSON.stringify({kinds: CodeCharts.kinds()}));"
    return jsexec.node_eval(script, None)["kinds"]


def _text(markup):
    """The words a reader sees: each tag becomes a space, entities come back.

    @param markup: rendered markup (str)
    @return: the visible text (str)
    """
    # each tag collapses to one space so two elements' words never fuse
    return _html.unescape(re.sub(r"<[^>]+>", " ", markup))


def _browser_text(markup):
    """The text a browser gives for markup, as its textContent reads it.
    Logic: each tag is removed with nothing in its place, the way a browser
      joins an element's text nodes, so two pieces of text that touch in the
      markup touch in what a reader copies and a screen reader speaks.

    @param markup: rendered markup (str)
    @return: the text, entities decoded (str)
    """
    return _html.unescape(re.sub(r"<[^>]+>", "", markup))


def _cards(markup):
    """Each loop card's own markup, keyed by the line of the loop it draws.

    @param markup: the loops chart's markup (str)
    @return: loop line -> that card's markup, up to the next card or, for the
        last card, up to the line under the cards (dict)
    """
    cards = {}
    # every piece after a card's opening is that card's own markup; the line
    # under the cards belongs to no card, so the markup is cut before it
    for piece in markup.split(LOOPS_NOT_DRAWN_OPEN)[0].split(CARD_OPEN)[1:]:
        line = int(re.search(r'data-loop-line="(\d+)"', piece).group(1))
        cards[line] = piece
    return cards


def _marks(card, attribute):
    """The (value, line) pairs one card lists under a data attribute.

    @param card: one card's markup (str)
    @param attribute: "data-jump" or "data-out" (str)
    @return: each listed (kind word, line) pair (set of tuple)
    """
    # a listed row carries its kind word, then its own source line
    pattern = attribute + r'="([a-z]+)" data-line="(\d+)"'
    return {(value, int(line)) for value, line in re.findall(pattern, card)}


def _mark(node, key):
    """The data attribute and kind word the row of one listed node carries.

    @param node: a jump, exit or raise node (dict)
    @param key: the part of the card it is listed in, "body" or "otherwise" (str)
    @return: (the attribute, the kind word) (tuple of str)
    """
    value = node["jump"] if node["kind"] == "jump" else node["kind"]
    if key == "otherwise":
        return "data-else", value
    return ("data-jump" if node["kind"] == "jump" else "data-out"), value


def _row(card, mark, value, line):
    """The inner markup of the one row a card lists under a mark at a line.

    @param card: one card's markup (str)
    @param mark: "data-jump", "data-out" or "data-else" (str)
    @param value: the row's kind word (str)
    @param line: the row's source line (int)
    @return: the row's markup from its opening tag to its closing div (str)
    @raises AttributeError: when the card lists no such row
    """
    # the row's own opening tag, then everything up to the first closing div
    pattern = r'%s="%s" data-line="%d"[^>]*>(.*?)</div>' % (mark, value, line)
    return re.search(pattern, card).group(1)


def _row_parts(row):
    """A row's own words and the conditions its note states, as a reader
    reads them.

    @param row: one row's inner markup, from `_row` (str)
    @return: (the words before the note, each condition after its line)
        (tuple of str and list of str)
    """
    words, note = row.split(' <span class="ch-dim">', 1)
    # the note reads "· line N · the first condition · the next one", and the
    # row closes on a space, which belongs to no condition
    stated = _html.unescape(re.sub(r"<[^>]+>", "", note)).rstrip(" ").split(" · ")[1:]
    return _html.unescape(words), stated


def _listed_row(cards, loop, node, key):
    """The parts of the row a loop's card lists for one node.

    @param cards: loop line -> card markup, from `_cards` (dict)
    @param loop: the loop whose card it is (dict)
    @param node: the listed node (dict)
    @param key: the part of the card it is listed in, "body" or "otherwise" (str)
    @return: (the row's markup, its words, its stated conditions) (tuple)
    """
    markup = _row(cards[loop["line"]], *_mark(node, key), node["line"])
    return (markup,) + _row_parts(markup)


def _loop_named(row, text):
    """The loop node in a row whose label is exactly the given text.

    @param row: one shape row (dict)
    @param text: the loop's label as the producer cut it (str)
    @return: the loop node (dict)
    """
    return next(node for node in _loops(row) if node["text"] == text)


# ===========================================================================
# controls
# ===========================================================================

def _arm_pairs():
    """Every (node kind, arm key) pair the producer records an arm under,
    read from the producer's own table of arms by kind when a test asks, so
    a producer without the table fails that test alone.

    @return: the pairs (set of tuple)
    """
    # one (kind, key) pair for each arm key the table lists under each kind
    return {(kind, key) for kind, keys in pyshapes.ARMS_BY_KIND.items() for key in keys}


def test_the_invented_source_carries_every_arm_and_every_jump_kind():
    """Every (kind, arm) pair the producer records holds a node somewhere in
    the source, and both jump kinds occur, so the pins below cover the whole
    tree; a kind that gains an arm in the producer's table reds here until
    the source holds a node under it."""
    seen_arms, seen_jumps = set(), set()
    for row in _rows().values():
        for node in _all_nodes(row["flow"]):
            # each (kind, arm key) pair that holds at least one node somewhere
            seen_arms.update((node["kind"], key) for key, _record, arm_nodes
                             in _children(node) if arm_nodes)
            if node["kind"] == "jump":
                seen_jumps.add(node["jump"])
    assert seen_arms == _arm_pairs()
    assert seen_jumps == set(pyshapes.JUMP_KINDS.values())


def test_the_invented_source_gives_every_loop_card_rule_a_row_to_act_on():
    """Somewhere in the source a loop lists a row under each arm its body can
    hold, a raise sits inside a loop, a jump sits below the top of a loop's
    else arm, a loop is held two loops deep, a loop held in a worded arm
    lists a row, and a listed row's words and a stated condition each hold
    a character markup gives a meaning to; so each pin below has rows that
    break when its rule does."""
    under, kinds, deep_else, held_lists, depths = set(), set(), 0, 0, set()
    words, conditions = [], []
    for row in _rows().values():
        for node, trail in _trails(row["flow"]):
            if node["kind"] == "loop":
                # how many loops hold this loop: the loops among its trail's owners
                depths.add(sum(1 for owner, _key, _record in trail if owner["kind"] == "loop"))
        for loop in _loops(row):
            # the arms that lead from the function's top down to this loop
            loop_trail = next(trail for node, trail in _trails(row["flow"]) if node is loop)
            for key in ("body", "otherwise"):
                for node, below, _target in _listed(row, loop, key):
                    kinds.add(node["kind"])
                    if key == "body" and below:
                        # the kind and key of the first arm below the loop's body
                        under.add((below[0][0]["kind"], below[0][1]))
                    # a jump of the else part that sits below the arm's top
                    deep_else += key == "otherwise" and node["kind"] == "jump" and bool(below)
                    # a listed row of a loop that itself sits in a worded arm
                    held_lists += bool(_worded(loop_trail))
                    if node["kind"] != "jump":
                        words.append(node["text"])
                    # the text of each worded arm between the part and the row
                    conditions.extend(_owner_text(step) for step in _worded(below))
    assert UNDER_A_LOOP <= under
    assert {"jump", "exit", "raise"} <= kinds
    assert deep_else and held_lists
    assert 2 in depths
    assert any(MARKUP_CHARACTERS & set(text) for text in words)
    assert any(MARKUP_CHARACTERS & set(text) for text in conditions)


def test_the_harness_runs_the_served_charts_module():
    """A chart of a derived row prints that row's own first step, proving
    node ran the served module rather than returning nothing."""
    row = _rows()["sweep_shelves"]
    first_step = next(node for node in row["flow"] if node["kind"] == "step")
    assert first_step["text"] in _text(_draw("rails", row))


# ===========================================================================
# the loops chart
# ===========================================================================

def test_the_loops_chart_is_offered_beside_the_other_charts():
    """The chart strip's list of kinds names the loops chart, and says what
    its cards hold: the loop statements of the function's own body, what a
    body holds, never what one round runs, and never every loop, since a
    loop inside a comprehension or a nested definition has no card."""
    loops = next(kind for kind in _kinds() if kind["key"] == "loops")
    assert loops["note"] == LOOPS_NOTE
    assert "every loop" not in loops["note"]


def test_the_loops_chip_sits_between_decisions_and_ways_out():
    """The chart strip offers Loops right after Decisions and right before
    Ways out, the chart a loop's ways out lead on to."""
    keys = [kind["key"] for kind in _kinds()]
    at = keys.index("loops")
    # the chip before Loops, Loops itself, and the chip after it
    assert keys[at - 1:at + 2] == ["decisions", "loops", "ways"], keys


def test_the_calls_out_chip_writes_lines_before_a_list_of_several_lines():
    """A name called on two lines reads "2 calls · lines 3, 5", and a name called once "1 call · line 7".

    Logic: the chip's last word labels the list of line numbers after it, so
    it follows how many numbers that list holds, as the word before it
    follows how many calls there are.
    """
    row = {"calls": [{"name": "load", "line": 3}, {"name": "load", "line": 5},
                     {"name": "save", "line": 7}]}
    words = _text(_draw("calls", row))
    assert "2 calls · lines 3, 5" in words, words
    assert "1 call · line 7" in words, words
    assert "calls · line 3" not in words, words


def test_a_chart_with_cards_says_once_under_them_which_loops_it_does_not_draw():
    """Under the cards one line says that a loop inside a comprehension, or
    inside a function or class the function defines, is not drawn here, so a
    function with a loop statement and a comprehension is told why the
    comprehension has no card; a function with no card is given the no-loop
    sentence instead, which says the same."""
    rows = dict(_rows())
    rows.update({row["name"]: row for row in pyshapes.shape_module(
        "def mix(rows):\n"
        "    total = sum(r.cost for r in rows)\n"
        "    for r in rows:\n"
        "        total += 1\n"
        "    return total\n")})
    assert rows["mix"]["counts"]["loops"] == 1, "premise: the comprehension is no loop"
    for name, row in rows.items():
        markup = _draw("loops", row)
        if CARD_OPEN not in markup:
            assert LOOPS_NOT_DRAWN not in _text(markup), name
            continue
        assert _text(markup).count(LOOPS_NOT_DRAWN) == 1, name
        # the line sits after the last card, never inside one
        assert markup.index(LOOPS_NOT_DRAWN_OPEN) > markup.rindex(CARD_OPEN), name
        assert all(LOOPS_NOT_DRAWN not in _text(card) for card in _cards(markup).values()), name


def test_every_loop_gets_one_card_whatever_arm_it_sits_in():
    """One card per loop, and the cards are exactly the function's loops:
    as many as the row's own loop count, at the loops' own lines."""
    for name, row in _rows().items():
        cards = _cards(_draw("loops", row))
        assert len(cards) == row["counts"]["loops"], name
        assert set(cards) == {loop["line"] for loop in _loops(row)}, name


def test_a_loop_card_names_its_own_header():
    """Each card carries the loop's label as the producer cut it."""
    for name, row in _rows().items():
        cards = _cards(_draw("loops", row))
        for loop in _loops(row):
            assert loop["text"] in _text(cards.get(loop["line"], "")), (name, loop["line"])


def test_a_loop_cards_words_never_run_into_its_line_numbers():
    """Every "line N" on a card is set apart by a space in the markup itself
    from the words before it and from the words after it, so the card's text
    reads "leave the loop · line 8" and never "leave the loopline 8", and a
    title reads "line 2 its body holds" and never "line 2its body holds"."""
    for name, row in _rows().items():
        for line, card in _cards(_draw("loops", row)).items():
            text = _browser_text(card)
            # the character just before each "line N", where a space belongs
            fused = re.findall(r"\S(?=line \d)", text)
            assert not fused, (name, line, fused)
            # the character just after each "line N", where a space belongs too
            fused = re.findall(r"line \d+(?=[^\d\s])", text)
            assert not fused, (name, line, fused)
            # every part of the card closes on a space or on a part inside it,
            # so no part's last word joins the next part's first
            assert not re.findall(r"[^\s>]</div>", card), (name, line)


def test_a_loop_card_says_how_many_steps_its_body_holds():
    """A card states how many steps its body holds, nested ones included, and
    its words say exactly that: every node of the loop's body however deeply
    nested, both answers of a question among them, never a claim about what
    one round runs."""
    for name, row in _rows().items():
        cards = _cards(_draw("loops", row))
        for loop in _loops(row):
            expected = len(_all_nodes(loop["body"]))
            card = cards.get(loop["line"], "")
            assert 'data-body-steps="%d"' % expected in card, (name, loop["line"])
            words = "its body holds %d step%s, nested ones included" % (
                expected, "" if expected == 1 else "s")
            assert words in _text(card), (name, loop["line"])
            assert "each round runs" not in _text(card), (name, loop["line"])


def test_a_jump_in_a_loops_else_arm_names_the_loop_it_acts_on():
    """A jump row in a loop's body says the producer's own words for its
    kind. One in a loop's else arm acts on the loop around it, so it says
    those words with "the loop" made that loop's name: settle's card for the
    loop at line 20 reads "next round of while ledger.open" at line 23."""
    # every jump's words end on the loop they act on, which the else row names
    assert all(words.endswith("the loop") for words in pyshapes.JUMP_WORDS.values())
    for name, row in _rows().items():
        cards = _cards(_draw("loops", row))
        for loop in _loops(row):
            for key in ("body", "otherwise"):
                for node, _below, target in _listed(row, loop, key):
                    if node["kind"] != "jump":
                        continue
                    # the body part says the jump's own words; the else part
                    # says them with "the loop" replaced by the loop it acts on
                    expected = node["text"] if key == "body" else \
                        node["text"][:-len("the loop")] + target["text"]
                    _markup, words, _stated = _listed_row(cards, loop, node, key)
                    assert words == expected, (name, loop["line"], node["line"], words)
    settle_cards = _cards(_draw("loops", _rows()["settle"]))
    assert _row_parts(_row(settle_cards[20], "data-else", "again", 23))[0] == \
        "next round of while ledger.open"


def test_every_next_round_and_leave_jump_is_listed_on_its_own_loops_card():
    """Each `continue` and `break` appears on the card of the loop it acts
    on, with its own line, and on no other card."""
    for name, row in _rows().items():
        cards = _cards(_draw("loops", row))
        for loop in _loops(row):
            # each jump this loop's card lists, as its kind word and its line
            expected = {(node["jump"], node["line"])
                        for node in _owned(row, loop, {"jump"})}
            assert _marks(cards.get(loop["line"], ""), "data-jump") == expected, (
                name, loop["line"])


def test_a_jump_in_a_nested_loops_else_acts_on_the_loop_around_it():
    """The `continue` written in an inner loop's else arm is listed on the
    outer loop's card, with the conditions that lead to it."""
    row = _rows()["settle"]
    outer = _loop_named(row, "while ledger.open")
    inner = next(loop for loop in _loops(row)
                 if loop["text"] == "for part in entry.parts" and loop["otherwise"])
    jump = inner["otherwise"][0]
    cards = _cards(_draw("loops", row))
    assert ("again", jump["line"]) in _marks(cards[outer["line"]], "data-jump")
    assert ("again", jump["line"]) not in _marks(cards[inner["line"]], "data-jump")
    listed = _row(cards[outer["line"]], "data-jump", "again", jump["line"])
    assert "entry.ready" in _text(listed)


def test_each_jump_carries_the_conditions_in_force_from_its_loop_down():
    """A `continue` behind an if names that if's test; a `break` in a loop
    nested inside a handler names the test it sits behind, counted from that
    loop down, so the handler around the loop is not among its conditions."""
    rows = _rows()
    shelves = rows["sweep_shelves"]
    outer = _loop_named(shelves, "for shelf in shelves")
    card = _cards(_draw("loops", shelves))[outer["line"]]
    by_kind = {node["jump"]: node for node in _owned(shelves, outer, {"jump"})}
    again = _row(card, "data-jump", "again", by_kind["again"]["line"])
    leave = _row(card, "data-jump", "leave", by_kind["leave"]["line"])
    assert "shelf is None" in _text(again)
    assert "kept >= limit" in _text(leave) and "shelf is None" not in _text(leave)
    ledger = rows["settle"]
    retry = _loop_named(ledger, "for retry in range(3)")
    retry_card = _cards(_draw("loops", ledger))[retry["line"]]
    jump = _owned(ledger, retry, {"jump"})[0]
    listed = _row(retry_card, "data-jump", "leave", jump["line"])
    assert "apply(missing)" in _text(listed)
    # the handler around the retry loop is outside it, so not among the conditions
    assert "except KeyError as missing" not in _text(listed)


def test_a_return_or_raise_inside_a_loop_is_listed_on_every_loop_around_it():
    """A way out of the function written anywhere inside a loop's body,
    nested loops' bodies included, appears on that loop's card, with its
    kind and its line."""
    for name, row in _rows().items():
        cards = _cards(_draw("loops", row))
        for loop in _loops(row):
            # each return and raise this loop's card lists, as its kind and its line
            expected = {(node["kind"], node["line"])
                        for node in _owned(row, loop, {"exit", "raise"})}
            assert _marks(cards.get(loop["line"], ""), "data-out") == expected, (
                name, loop["line"])
    # line 50 is the `return tier` inside the `for tier` loop that opens on
    # line 48 of the invented source
    grade = _rows()["grade"]
    assert ("exit", 50) in _marks(_cards(_draw("loops", grade))[48], "data-out")
    # route's `return stop` on line 99 sits in the `for stop` loop of line 93,
    # inside the `for leg` loop of line 92, inside the `for order` loop of line 68
    route_cards = _cards(_draw("loops", _rows()["route"]))
    for line in (68, 92, 93):
        assert ("exit", 99) in _marks(route_cards[line], "data-out"), line


def test_a_loops_else_arm_is_said_in_words_only_where_it_has_one():
    """A loop with an else arm says when that arm runs; a loop without one
    says nothing about it."""
    for name, row in _rows().items():
        cards = _cards(_draw("loops", row))
        for loop in _loops(row):
            card_text = _text(cards.get(loop["line"], ""))
            assert (ELSE_WORDS in card_text) is bool(loop["otherwise"]), (name, loop["line"])


def test_a_loops_else_part_lists_every_jump_and_way_out_inside_it():
    """The part of a card for a loop's else arm says how many steps the arm
    holds, nested ones included, and lists each way out of the function
    anywhere inside the arm and each jump there that acts on the loop around
    it; a jump inside a loop nested in the arm is that loop's own and is not
    listed, and no plain step is listed."""
    for name, row in _rows().items():
        cards = _cards(_draw("loops", row))
        for loop in _loops(row):
            card = cards[loop["line"]]
            # each node the else part lists, as its kind word and its line
            expected = {(_mark(node, "otherwise")[1], node["line"])
                        for node, _below, _target in _listed(row, loop, "otherwise")}
            assert _marks(card, "data-else") == expected, (name, loop["line"])
            if loop["otherwise"]:
                held = len(_all_nodes(loop["otherwise"]))
                assert 'data-else-steps="%d"' % held in card, (name, loop["line"])
                words = "this part holds %d step%s, nested ones included" % (
                    held, "" if held == 1 else "s")
                assert words in _text(card), (name, loop["line"])


def test_a_loop_card_is_indented_by_how_many_loops_hold_it():
    """A card's depth is the number of loops whose arms hold its loop, carried
    as data and drawn as an indent of 18 pixels for each such loop."""
    for name, row in _rows().items():
        cards = _cards(_draw("loops", row))
        for node, trail in _trails(row["flow"]):
            if node["kind"] != "loop":
                continue
            # how many loops hold this loop: the loops among its trail's owners
            depth = sum(1 for owner, _key, _record in trail if owner["kind"] == "loop")
            card = cards[node["line"]]
            assert 'data-depth="%d"' % depth in card, (name, node["line"])
            assert "margin-left:%dpx" % (depth * INDENT_PX) in card, (name, node["line"])


def test_a_deep_loop_card_with_long_unbroken_labels_stays_inside_a_narrow_column():
    """A loop card held five loops deep, whose title and rows carry labels of
    45 characters with no space to break at, stays inside a 360-pixel column
    in a real browser: each line breaks inside a word where it must, so no
    card ends past the column and no line runs past its card, while the
    title's "line N" stays whole on one line."""
    playwright_api = pytest.importorskip("playwright.sync_api", reason="playwright is not installed")
    long_name = "reconciliation_failed_for_this_quarter_entry_and_more"
    rows = pyshapes.shape_module(
        "def nest(grid):\n"
        "    for plane in grid:\n"
        "        for row in plane:\n"
        "            for cell in row:\n"
        "                for part in cell:\n"
        "                    for bit in part:\n"
        "                        while bit.%s:\n"
        "                            if bit.%s:\n"
        "                                break\n"
        "                            raise ValueError(bit.%s)\n"
        "    return grid\n" % (long_name, long_name, long_name))
    markup = _draw("loops", rows[0])
    # premise: the deepest card is held five loops deep, and its title and a
    # row each carry a label cut to 45 characters with no space inside it
    deepest = _cards(markup)[7]
    assert 'data-depth="5"' in deepest
    cut = ("bit." + long_name)[:pyshapes.TEXT_CAP - len("while ")]
    assert ("while " + cut) in _text(deepest) and " " not in cut
    css = (Path(omniscient_next._DIR) / "next_embed.css").read_text(encoding="utf-8")
    document = ("<!doctype html><html><head><meta charset='utf-8'><style>:root{--mono:monospace}"
                + css + "</style></head><body style='margin:0'>"
                "<div id='column' style='width:360px'>" + markup + "</div></body></html>")
    with playwright_api.sync_playwright() as driver:
        browser = driver.chromium.launch()
        page = browser.new_page(viewport={"width": 800, "height": 900})
        page.set_content(document)
        # how far each card's right edge stands from the column's, each title
        # or row whose text is wider than its own box, and each title's line
        # number that is drawn over more than one line
        seen = page.evaluate("""() => {
          const column = document.getElementById('column').getBoundingClientRect().right;
          const cards = [...document.querySelectorAll('.ch-loop')];
          const parts = [...document.querySelectorAll('.ch-loop .ch-title, .ch-loop .ch-line')];
          const lineCount = element => {
            const range = document.createRange();
            range.selectNodeContents(element);
            return new Set([...range.getClientRects()].map(rect => Math.round(rect.top))).size;
          };
          return {cards: cards.length,
                  past: cards.map(card => card.getBoundingClientRect().right - column),
                  spilled: parts.filter(part => part.scrollWidth > part.clientWidth)
                                .map(part => part.textContent),
                  broken: [...document.querySelectorAll('.ch-loop .ch-title i')]
                            .filter(number => lineCount(number) > 1)
                            .map(number => number.textContent)};
        }""")
        browser.close()
    assert seen["cards"] == 6
    assert all(past <= 0.5 for past in seen["past"]), seen["past"]
    assert not seen["spilled"], seen["spilled"]
    assert not seen["broken"], seen["broken"]


def test_every_listed_row_states_the_conditions_from_its_loop_down():
    """Each row a card lists states one condition for each worded arm between
    the part of the card it is listed in and the row, in order, each naming
    that arm's own test, loop, handler or case; nothing above the loop is
    stated, so a loop held in a handler or a case states none of it."""
    for name, row in _rows().items():
        cards = _cards(_draw("loops", row))
        for loop in _loops(row):
            for key in ("body", "otherwise"):
                for node, below, _target in _listed(row, loop, key):
                    _markup, _words, stated = _listed_row(cards, loop, node, key)
                    # the text of each worded arm between the part and the row
                    owners = [_owner_text(step) for step in _worded(below)]
                    where = (name, loop["line"], key, node["line"], stated)
                    assert len(stated) == len(owners), where
                    for condition, owner in zip(stated, owners):
                        assert owner in condition, where + (owner,)


def test_a_rows_words_and_conditions_reach_the_reader_as_written():
    """Each way out's row carries the producer's text, and each stated
    condition its arm's text, exactly as a reader sees them; a text holding
    a character markup gives a meaning to never stands in the markup as
    written, so text cut from a file cannot open a tag on the page."""
    for name, row in _rows().items():
        cards = _cards(_draw("loops", row))
        for loop in _loops(row):
            for key in ("body", "otherwise"):
                for node, below, _target in _listed(row, loop, key):
                    markup, words, stated = _listed_row(cards, loop, node, key)
                    # each worded arm's text beside the condition stated for it
                    pairs = list(zip([_owner_text(step) for step in _worded(below)], stated))
                    if node["kind"] != "jump":
                        pairs.append((node["text"], words))
                    for text, seen in pairs:
                        assert text in seen, (name, loop["line"], node["line"], text)
                        if MARKUP_CHARACTERS & set(text):
                            assert text not in markup, (name, loop["line"], node["line"], text)


def test_a_no_answer_negates_its_whole_test():
    """A no answer's condition puts "not" before a test that is one plain
    name, attribute or call, and before the whole test in parentheses
    otherwise, on the loops chart and the ways-out chart alike: route's
    `continue` behind `order.held or order.late` states "not (order.held or
    order.late)", and the one behind `stop.open` states "not stop.open"."""
    route = _rows()["route"]
    cards = _cards(_draw("loops", route))
    assert _row_parts(_row(cards[68], "data-jump", "again", 72))[1] == [
        "not (order.held or order.late)"]
    assert _row_parts(_row(cards[93], "data-jump", "again", 97))[1] == ["not stop.open"]
    ways = _text(_draw("ways", route))
    assert "not (order.held or order.late)" in ways and "not stop.open" in ways
    assert "not order.held or order.late" not in ways


def test_a_raise_names_each_handler_that_may_catch_it_and_never_leaves_the_function():
    """A raise is listed as raising an error, never as leaving the function,
    and names each handler of every try whose body holds it, with that
    handler's line, the nearest first; a raise no handler is over names
    none. No raise is said to leave, because the producer records a `with`
    as a step followed by its body, and the manager of a `with` around a
    raise may stop it. A return is listed as leaving the function."""
    for name, row in _rows().items():
        cards = _cards(_draw("loops", row))
        for loop in _loops(row):
            for key in ("body", "otherwise"):
                for node, _below, _target in _listed(row, loop, key):
                    if node["kind"] == "jump":
                        continue
                    _markup, words, _stated = _listed_row(cards, loop, node, key)
                    expected = "leaves the function: " + node["text"]
                    if node["kind"] == "raise":
                        handlers = _handlers_over(row, node)
                        # the raise's text, then each handler over it with its
                        # line, joined by "or", when any handler is over it
                        expected = "raises an error: " + node["text"] + (
                            ", which may be caught by " + " or ".join(
                                "%s at line %d" % (handler["text"], handler["line"])
                                for handler in handlers) if handlers else "")
                    assert words == expected, (name, loop["line"], node["line"], words)
    # line 75's raise sits in a try inside the `for order` loop, whose handler
    # on line 77 is the nearest; line 84's sits in that try's finally, which
    # its handler does not guard; line 110's sits in the `with` of line 109,
    # and line 111's in a handler, with no try and no `with` around it
    route = _rows()["route"]
    cards = _cards(_draw("loops", route))
    assert "except LookupError as gap at line 77 or except OSError as fault at line 107" in \
        _row_parts(_row(cards[68], "data-out", "raise", 75))[0]
    assert "except LookupError" not in _row_parts(_row(cards[68], "data-out", "raise", 84))[0]
    guard = next(node for node in _all_nodes(route["flow"]) if node["line"] == 109)
    assert guard["kind"] == "step" and guard["text"].startswith("with "), "premise: a with"
    assert _row_parts(_row(cards[108], "data-out", "raise", 110))[0] == \
        "raises an error: raise RuntimeError(retry)"
    assert _row_parts(_row(cards[108], "data-out", "raise", 111))[0] == "raises an error: raise"


def test_a_function_with_no_loop_says_so_in_words():
    """No loop statement: one sentence, and no card. A function whose only
    loop sits in a comprehension records no loop, so it is given the same
    sentence, which says a comprehension is not counted."""
    markup = _draw("loops", _rows()["add"])
    assert NO_LOOPS in _text(markup)
    assert CARD_OPEN not in markup
    rows = pyshapes.shape_module("def total(rows):\n"
                                 "    return sum(row.cost for row in rows)\n")
    assert rows[0]["counts"]["loops"] == 0, "premise: a comprehension is no loop"
    markup = _draw("loops", rows[0])
    assert _text(markup).count(NO_LOOPS) == 1 and CARD_OPEN not in markup


def test_a_loop_inside_a_nested_definition_is_not_said_to_be_absent():
    """A function whose only loop is written inside a function or a class it
    defines has a for statement in its text, though not in its own body. Its
    chart says its own body holds none and that a loop inside a definition
    is not counted here, and never that the function has no loop statement."""
    rows = pyshapes.shape_module("def outer(xs):\n"
                                 "    def inner():\n"
                                 "        for x in xs:\n"
                                 "            print(x)\n"
                                 "    class Holder:\n"
                                 "        while xs:\n"
                                 "            xs.pop()\n"
                                 "    return inner, Holder\n")
    outer = next(row for row in rows if row["name"] == "outer")
    assert outer["counts"]["loops"] == 0, "premise: a nested definition's loop is not counted"
    markup = _draw("loops", outer)
    assert _text(markup).count(NO_LOOPS) == 1 and CARD_OPEN not in markup
    assert NO_LOOPS_ANYWHERE not in _text(markup)


# ===========================================================================
# end to end: the engine's own rows, through the real page
# ===========================================================================

@pytest.fixture
def charts_payload(tmp_path, no_git):
    """The real page payload for a scanned repository holding the invented
    source as a Python file and one function in a language with no recorded
    structure.

    @param tmp_path: the test's own scratch folder (Path)
    @param no_git: the conftest fixture that makes the inventory walk the
        folder instead of asking git for its files (None)
    @return: the payload build_data wrote for the scan (dict)
    """
    repo = tmp_path / "repo"
    (repo / "web").mkdir(parents=True)
    (repo / "shelves.py").write_text(SOURCE.read_text(encoding="utf-8"),
                                     encoding="utf-8")
    (repo / "web" / "greet.js").write_text(
        "function greet(name) {\n  return name;\n}\n", encoding="utf-8")
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out)
    return omniscient_next.build_data(str(out))


def _scan(tmp_path, files):
    """Scan an invented repository and return its run folder.

    @param tmp_path: the test's own scratch folder (Path)
    @param files: path inside the repository -> its text (dict)
    @return: the run folder advance wrote (Path)
    """
    repo = tmp_path / "repo"
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text, encoding="utf-8")
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out)
    return out


def _languages_read(out):
    """The languages the run's own shapes artifact says it read.

    @param out: the run folder (Path)
    @return: coverage.languages_shaped, sorted (list of str)
    """
    artifact = json.loads((out / "results" / "function_shapes.json").read_text(encoding="utf-8"))
    return sorted(artifact["coverage"]["languages_shaped"])


def test_a_file_in_a_language_the_run_did_not_read_names_the_languages_it_did(
        tmp_path, no_git):
    """The page of a file whose language the run read no structure for says
    once that charts are drawn only for the languages it read function
    structure for, named from the run's own list, and never claims those are
    all the languages the run read; a file of a read language says nothing of
    the kind.

    @param tmp_path: the test's own scratch folder (Path)
    @param no_git: the conftest fixture that makes the inventory walk the
        folder instead of asking git for its files (None)
    """
    out = _scan(tmp_path, {"shelves.py": SOURCE.read_text(encoding="utf-8"),
                           "web/greet.js": "function greet(name) {\n  return name;\n}\n"})
    payload = omniscient_next.build_data(str(out))
    assert payload.get("shapes_languages") == _languages_read(out)
    sentence = NOT_READ_LANGUAGE + ", ".join(payload["shapes_languages"]) + "."
    js_page = _strip_tags(_render(payload, [("openFile", "web/greet.js")]))
    assert js_page.count(sentence) == 1
    # the run read the JavaScript file for its symbols, so no sentence may say
    # the listed languages are the only ones it read
    assert "the languages this run read: " not in js_page
    py_page = _strip_tags(_render(payload, [("openFile", "shelves.py")]))
    for words in (NOT_READ_LANGUAGE, NO_STRUCTURE_RUN, UNPLACED) + NOT_READ_FILE_SENTENCES:
        assert words not in py_page, words


def test_a_run_with_no_function_structure_says_so_and_names_no_language(tmp_path, no_git):
    """A run whose shapes artifact is gone says on a Python file's page that it
    recorded no function structure, and never that charts are drawn for other
    languages.

    @param tmp_path: the test's own scratch folder (Path)
    @param no_git: the conftest fixture that makes the inventory walk the
        folder instead of asking git for its files (None)
    """
    out = _scan(tmp_path, {"shelves.py": SOURCE.read_text(encoding="utf-8")})
    (out / "results" / "function_shapes.json").unlink()
    payload = omniscient_next.build_data(str(out))
    # with no shape lane the payload names no language at all
    assert "shapes_languages" not in payload
    py_page = _strip_tags(_render(payload, [("openFile", "shelves.py")]))
    assert py_page.count(NO_STRUCTURE_RUN) == 1
    assert NOT_READ_LANGUAGE not in py_page


def test_a_run_whose_record_names_no_shaped_language_says_it_has_no_function_structure(
        tmp_path, no_git):
    """A shapes artifact whose coverage names no language read for function
    structure records none, so a Python file's page says the run recorded no
    function structure, and never a sentence whose list of languages is empty.

    @param tmp_path: the test's own scratch folder (Path)
    @param no_git: the conftest fixture that makes the inventory walk the
        folder instead of asking git for its files (None)
    """
    out = _scan(tmp_path, {"shelves.py": SOURCE.read_text(encoding="utf-8")})
    path = out / "results" / "function_shapes.json"
    artifact = json.loads(path.read_text(encoding="utf-8"))
    artifact["coverage"]["languages_shaped"] = []
    path.write_text(json.dumps(artifact), encoding="utf-8")
    payload = omniscient_next.build_data(str(out))
    py_page = _strip_tags(_render(payload, [("openFile", "shelves.py")]))
    assert py_page.count(NO_STRUCTURE_RUN) == 1
    assert NOT_READ_LANGUAGE not in py_page
    assert "function structure for: ." not in py_page


def _blind_page(tmp_path):
    """A scanned repository holding one Python file that does not parse, its
    payload and its file page's text.

    @param tmp_path: the test's own scratch folder (Path)
    @return: (the run folder, the payload, the broken file's payload node)
        (tuple)
    """
    out = _scan(tmp_path, {"shelves.py": SOURCE.read_text(encoding="utf-8"),
                           "broken.py": "def mend(item):\n    return item +\n"})
    payload = omniscient_next.build_data(str(out))
    node = next(node for node in payload["nodes"] if node["id"] == "broken.py")
    return out, payload, node


def test_a_file_of_a_read_language_the_scan_could_not_read_says_why(tmp_path, no_git):
    """A Python file that does not parse still lists its function, whose
    Diagram the run could not draw; its page says in plain words that the
    scan could not parse the file as Python, and never prints the reason's
    code the run recorded.

    @param tmp_path: the test's own scratch folder (Path)
    @param no_git: the conftest fixture that makes the inventory walk the
        folder instead of asking git for its files (None)
    """
    out, payload, node = _blind_page(tmp_path)
    assert [row["name"] for row in node["fns"]] == ["mend"], "premise: mend is listed"
    # the reason the page carries is the run's own, from the artifact's coverage
    artifact = json.loads((out / "results" / "function_shapes.json").read_text(encoding="utf-8"))
    reason = artifact["coverage"]["blind_by_uid"]["broken.py"]
    assert reason == "py_parse_error", "premise: the run recorded a parse failure"
    assert node.get("shapes_blind") == reason
    lane = omniscient_next._structure_lane(str(out), "function_shapes.json", "shapes")
    assert lane["blind"] == artifact["coverage"]["blind_by_uid"]
    page = _strip_tags(_render(payload, [("openFile", "broken.py")]))
    assert page.count(UNPARSED_FILE) == 1
    assert reason not in page


def test_each_reason_a_file_was_not_read_is_said_in_its_own_plain_words(tmp_path, no_git):
    """A file the scan could not read from the disk says so, and a reason the
    page has no words for still says the structure was not read, with no
    reason; neither page prints the reason's code, and each says one
    sentence only.

    @param tmp_path: the test's own scratch folder (Path)
    @param no_git: the conftest fixture that makes the inventory walk the
        folder instead of asking git for its files (None)
    """
    _out, payload, node = _blind_page(tmp_path)
    # the reason each payload would carry, and the one sentence it is said by
    for reason, sentence in (("py_unreadable", UNREADABLE_FILE),
                             ("a_reason_with_no_words", UNREAD_STRUCTURE)):
        node["shapes_blind"] = reason
        page = _strip_tags(_render(payload, [("openFile", "broken.py")]))
        assert page.count(sentence) == 1, reason
        assert reason not in page, reason
        # no other not-read sentence stands beside the one for this reason
        assert sum(page.count(words) for words in NOT_READ_FILE_SENTENCES) == 1, reason


def test_a_read_file_whose_functions_the_scan_could_not_place_says_why(tmp_path, no_git):
    """A Python file that parses but binds one name twice in one scope lists
    both functions with no Diagram, because the scan sets aside a structure
    it cannot match to one function for certain; its page says how many
    functions carry no Diagram, how many structures were set aside, and why.

    @param tmp_path: the test's own scratch folder (Path)
    @param no_git: the conftest fixture that makes the inventory walk the
        folder instead of asking git for its files (None)
    """
    out = _scan(tmp_path, {"twice.py": "def mend(item):\n    return item\n\n\n"
                                       "def mend(item):\n    return item + 1\n"})
    payload = omniscient_next.build_data(str(out))
    node = next(node for node in payload["nodes"] if node["id"] == "twice.py")
    assert [row["name"] for row in node["fns"]] == ["mend", "mend"], "premise: both listed"
    assert node["shapes"] == {}, "premise: neither placed"
    refused = node["shapes_refused"]
    assert refused["same_name"] == 2 and sum(refused.values()) == 2, refused
    page = _strip_tags(_render(payload, [("openFile", "twice.py")]))
    sentence = ("2 of this file's functions carry no Diagram; the scan set aside 2 measured "
                "structures it could not match to one function for certain: 2 " +
                SAME_NAME_WORDS + ".")
    assert page.count(sentence) == 1


def test_a_function_with_no_structure_at_its_line_and_none_set_aside_is_counted(
        tmp_path, no_git):
    """A read file where one function has no structure at its line, and the
    scan set no structure aside, says that one function carries no Diagram
    because no structure was recorded at its line.

    @param tmp_path: the test's own scratch folder (Path)
    @param no_git: the conftest fixture that makes the inventory walk the
        folder instead of asking git for its files (None)
    """
    out = _scan(tmp_path, {"shelves.py": SOURCE.read_text(encoding="utf-8")})
    payload = omniscient_next.build_data(str(out))
    node = next(node for node in payload["nodes"] if node["id"] == "shelves.py")
    assert not sum(node["shapes_refused"].values()), "premise: nothing set aside"
    # the payload a run would carry had it recorded no structure for one function
    del node["shapes"][next(iter(node["shapes"]))]
    page = _strip_tags(_render(payload, [("openFile", "shelves.py")]))
    assert page.count("1" + UNPLACED + "ies no Diagram, because the scan recorded no "
                      "structure at its line.") == 1


def _inbound_files(payload):
    """One file the scan found no static inbound edge to, and one it found an
    edge to, from the payload's own counts.

    @param payload: a page payload (dict)
    @return: (a file id with d 0, a file id with d of 1 or more) (tuple)
    """
    # the first file with no inbound edge, then the first with at least one
    unlinked = next(node["id"] for node in payload["nodes"] if node.get("d") == 0)
    linked = next(node["id"] for node in payload["nodes"] if (node.get("d") or 0) > 0)
    return unlinked, linked


def test_a_file_page_says_whether_a_static_inbound_edge_reaches_it(payload):
    """The file page's characteristics say "No static inbound edge" for a file
    the scan found none to, and "Static inbound edge present" only for a file
    it found one to.

    @param payload: the borrowed scanned repository's page payload (dict)
    """
    unlinked, linked = _inbound_files(payload)
    unlinked_page = _strip_tags(_render(payload, [("openFile", unlinked)]))
    assert NO_INBOUND in unlinked_page and SOME_INBOUND not in unlinked_page, unlinked
    linked_page = _strip_tags(_render(payload, [("openFile", linked)]))
    assert SOME_INBOUND in linked_page and NO_INBOUND not in linked_page, linked


def _edge_ends(payload, uid):
    """How many edges of the page data end at one file, and how many leave it.

    @param payload: a page payload (dict)
    @param uid: the file's id (str)
    @return: (proven edges ending at it, proven edges leaving it, unproven
        includes ending at it) (tuple of int)
    """
    at = next(position for position, node in enumerate(payload["nodes"])
              if node["id"] == uid)
    # an edge of kind "unp" is an include the scan matched but never proved
    proven = [edge for edge in payload["edges"] if edge["k"] != "unp"]
    unproven = [edge for edge in payload["edges"] if edge["k"] == "unp"]
    return (sum(edge["t"] == at for edge in proven),
            sum(edge["s"] == at for edge in proven),
            sum(edge["t"] == at for edge in unproven))


def _characteristics(payload, uid):
    """The text of one file page's characteristics panel, the last panel of
    the page, so the marks the connection rows give each neighbour are not
    read as this file's own.

    @param payload: a page payload (dict)
    @param uid: the file's id (str)
    @return: the rendered text after the panel's heading (str)
    """
    page = _strip_tags(_render(payload, [("openFile", uid)]))
    assert page.count("CHARACTERISTICS") == 1, uid
    return page.split("CHARACTERISTICS", 1)[1]


@pytest.mark.parametrize("uid, ends, sentence, mark", [
    ("top.py", (0, 2, 0), NO_INBOUND, WIRED),
    ("leaf.py", (2, 0, 0), SOME_INBOUND, WIRED),
    ("mid.py", (2, 2, 0), SOME_INBOUND, WIRED),
    ("alone.py", (0, 0, 0), NO_INBOUND, UNLINKED),
    ("held.h", (0, 1, 1), NO_INBOUND, WIRED),
], ids=["points-outward-only", "pointed-at-only", "both", "no-edge",
        "only-an-unproven-include-ends-here"])
def test_a_file_page_says_a_static_inbound_edge_is_present_only_when_one_ends_there(
        tmp_path, no_git, uid, ends, sentence, mark):
    """The file page's characteristics read "Static inbound edge present"
    only for a file at which a proven edge ends, and "No static inbound edge"
    for a file that only points at others, for one no edge reaches, and for
    one whose only inbound edge is an include the scan matched but never
    proved. The mark beside them says "wired" for a file at either end of a
    proven edge and "unlinked" for a file at neither.

    @param tmp_path: the test's own scratch folder (Path)
    @param no_git: the conftest fixture that makes the inventory walk the
        folder instead of asking git for its files (None)
    @param uid: the file whose page is read (str)
    @param ends: the premise, as _edge_ends returns it (tuple of int)
    @param sentence: the sentence its page must carry (str)
    @param mark: the mark its page must carry (str)
    """
    payload = omniscient_next.build_data(str(_scan(tmp_path, EDGE_ENDS_FILES)))
    assert _edge_ends(payload, uid) == ends, "premise: the scan's edges at " + uid
    panel = _characteristics(payload, uid)
    other_sentence = SOME_INBOUND if sentence == NO_INBOUND else NO_INBOUND
    other_mark = UNLINKED if mark == WIRED else WIRED
    assert sentence in panel and other_sentence not in panel, (uid, panel)
    assert mark in panel and other_mark not in panel, (uid, panel)


def test_opening_a_functions_loops_chart_draws_the_engines_own_loops(charts_payload):
    """Through the real page: open the file, open one function's Diagram,
    choose Loops, and one card is drawn per loop the engine recorded.

    @param charts_payload: the scanned repository's page payload (dict)
    """
    node = next(node for node in charts_payload["nodes"] if node["id"] == "shelves.py")
    # the shapes map is keyed by each function's definition line, as text
    line, shape = next((int(key), row) for key, row in node["shapes"].items()
                       if row["name"] == "settle")
    rendered = _render(charts_payload, [
        ("openFile", "shelves.py"),
        ("click", "diagram|%d" % line),
        ("click", "chart|%d:loops" % line)])
    entry = _fn_entry(rendered, line)
    assert "Loops" in _strip_tags(entry)
    # settle holds seven loops: the while, two `for part` loops, then the
    # `for step`, `for retry`, `for check` and `for waiter` loops
    assert entry.count(CARD_OPEN) == shape["counts"]["loops"] == 7
