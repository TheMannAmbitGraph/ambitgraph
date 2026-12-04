"""The Library's per-function charts, run for real in node.

Each chart is a pure reading of one function's recorded shape, so the pins
below drive the shipped charts.js in node over real shape rows and read
what it actually wrote.

Two kinds of pin sit here on purpose:

  * the UNIT pins read tests/fixtures/function_shapes_sample.json, rows
    DERIVED by parsing real files of this repository (never typed by
    hand), so the drawings are pinned apart from the engine code that
    writes those rows;
  * the END-TO-END pin reads the run's own results/function_shapes.json
    through a real scan, and it is the pin that catches any disagreement between the sample's shape and the
    engine's own output.
"""
import html as _html
import io
import json
import math
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

import jsexec
from ambitgraph import omniscient_next, pyshapes
from ambitgraph.config import ScanConfig
from ambitgraph.pipeline import advance
# the file-page harness lives with the pins that own that page: the real
# scan, the real payload, LibraryView driven in node, and one function's
# own markup. The charts are a second reader of the same page, so they
# borrow it rather than growing a second copy that could drift.
from test_next_library_functions import (  # noqa: F401  (payload is a fixture)
    _fn_entry, _node, _render, _strip_tags, floor_out, floor_repo, payload)

SAMPLE = Path(__file__).resolve().parent / "fixtures" / "function_shapes_sample.json"

#: The sentence under the Shape chart's bars: what each of the six counts
#: counts, as `pyshapes._counts` measures it, so "branches 0" over a function
#: whose only choice is a match statement reads as what it is.
SHAPE_NOTE = (
    "Each count reads this function's own body, leaving out its docstring and the "
    "bodies of functions and classes it defines: statements counts each statement, "
    "a function or class defined inside as one; branches counts if and elif "
    "statements, not a match statement or a conditional expression; loops counts "
    "for, async for and while statements, not a loop inside a comprehension; exits "
    "counts return statements; raises counts raise statements; depth counts the "
    "levels of indentation the source is written at: 0 for a body with no step, 1 for "
    "a body with no nesting, and one more for each block written inside another, "
    "though an elif, a with block and the case line of a match add none; the Steps "
    "chart draws an elif inside the no answer of the question before it.")

#: The depth clause the note no longer carries: it named the nesting of "the
#: steps", which the Steps chart beside it draws deeper for an elif chain.
OLD_DEPTH_WORDS = "how many levels the steps nest"

#: An if, two elifs and an else, the chain the Shape note's last clause is about.
ELIF_CHAIN = ("def grade(x):\n"
              "    if x == 1:\n        a = 1\n"
              "    elif x == 2:\n        a = 2\n"
              "    elif x == 3:\n        a = 3\n"
              "    else:\n        a = 4\n"
              "    return a\n")

#: What a bar row says in place of a number for a count the row does not hold.
NOT_RECORDED = "not recorded"

#: One bar row of the Shape chart, its inner markup captured.
BAR_ROW = r'<div class="ch-bar-row">(.*?)</div>'


# ===========================================================================
# the harness: the shipped charts.js, run in node
# ===========================================================================

def _charts_source():
    """The shipping charts module, plus the dependencies the producer serves.

    ⛔ NOT charts.js ALONE. It binds the shared escaper that escape.js declares,
    so a script holding this module by itself dies on the first draw with
    `escMarkup is not defined` — and that red names the harness while the page
    it is standing in for is correct. Asking the producer for the subject plus
    its dependencies also keeps the assembly in the ORDER the page serves them,
    which is the only import mechanism these concatenated modules have.
    """
    return jsexec.served_source(omniscient_next._DIR, "charts.js",
                                deps=("escape.js",))


def _draw(kind, shape):
    """Runs the real charts module in node and returns the markup it wrote
    for one chart of one shape row.

    Steps: build a program that defines the shape, loads the module's
    source, calls its public draw(), and prints one JSON line; run it
    under node; hand back the markup."""
    if not jsexec.NODE:
        pytest.skip("node not available")
    script = (_charts_source() + "\n" +
              "console.log(JSON.stringify({html: CodeCharts.draw(" +
              json.dumps(kind) + ", PAYLOAD)}));")
    return jsexec.node_eval(script, shape)["html"]


def _text(markup):
    """The words a reader sees: tags become spaces, entities come back."""
    # each tag collapses to one space so two elements' text never fuses
    return _html.unescape(re.sub(r"<[^>]+>", " ", markup))


def _bar_texts(markup):
    """Each Shape bar row's text as a browser gives it, in drawn order.
    Logic: each tag is removed with nothing in its place, the way a browser
      joins an element's text nodes, so a name and a number that touch in the
      markup touch here too, as they do for a reader who copies the row.

    @param markup: the Shape chart's markup (str)
    @return: each row's text, entities decoded (list of str)
    """
    # every bar row's inner markup, its tags dropped and its entities decoded
    return [_html.unescape(re.sub(r"<[^>]+>", "", row)) for row in re.findall(BAR_ROW, markup)]


def _read(text):
    """Text as a page shows it, each run of white space drawn as one space.

    @param text: text from `_bar_texts` (str)
    @return: the text with its white space runs made single spaces (str)
    """
    return " ".join(text.split())


def _sample():
    """The derived sample: real rows, parsed from this repository."""
    return json.load(io.open(SAMPLE, encoding="utf-8"))


def _sample_shape():
    """The one function row in the sample."""
    return _sample()["shapes"][0]


def _branches(nodes, found):
    """Every branch anywhere in a flow tree, however deeply nested."""
    for node in nodes or ():
        if node["kind"] == "branch":
            found.append(node)
            _branches(node.get("yes"), found)
            _branches(node.get("no"), found)
        elif node["kind"] in ("loop", "try"):
            _branches(node.get("body"), found)
    return found


# ===========================================================================
# controls
# ===========================================================================

def test_the_sample_rows_were_derived_from_this_repository():
    """The control for every unit pin: the sample names the file it was
    parsed from, carries a flow, and is not a hand-typed stub."""
    shape = _sample_shape()
    assert shape["unit"].endswith("omniscient_next/__init__.py")
    assert shape["flow"] and shape["values"] and shape["counts"]
    assert "derived" in _sample()["generated"]


def test_the_harness_runs_the_shipped_module():
    """A chart of a real row prints that row's own code text, proving node
    executed charts.js rather than silently returning nothing."""
    shape = _sample_shape()
    first_step = next(node for node in shape["flow"] if node["kind"] == "step")
    assert first_step["text"] in _text(_draw("rails", shape))


# ===========================================================================
# one pin per chart
# ===========================================================================

def test_the_steps_chart_nests_a_loop_body_under_its_loop():
    """A loop's own steps sit inside a nested rail under it, so a reader
    sees what belongs to the loop without following a line."""
    shape = _sample_shape()
    loop = next(node for node in shape["flow"] if node["kind"] == "loop")
    inner = next(child for child in loop["body"] if child["kind"] == "step")
    markup = _draw("rails", shape)
    # the loop's head, then the nested rail, then the inner step's text
    position_of_loop = markup.index(_html.escape(loop["text"], quote=False))
    position_of_nest = markup.index("ch-nest", position_of_loop)
    position_of_inner = markup.index(_html.escape(inner["text"], quote=False),
                                     position_of_nest)
    assert position_of_loop < position_of_nest < position_of_inner


def test_every_step_shows_its_own_line_number():
    """Each drawn step carries the line it is written on, so a picture can
    always be taken back to the code."""
    shape = _sample_shape()
    markup = _draw("rails", shape)
    for node in shape["flow"]:
        if node["kind"] == "step":
            assert ">{}<".format(node["line"]) in markup


def test_the_decisions_chart_shows_both_answers_of_every_question():
    """Every branch in the row becomes one card naming its test, with what
    each answer leads to; an answer that does nothing says so."""
    shape = _sample_shape()
    markup = _draw("decisions", shape)
    text = _text(markup)
    branches = _branches(shape["flow"], [])
    assert branches, "premise: the sample must contain a branch"
    for branch in branches:
        assert branch["text"] in text
    assert text.count("yes") >= 1 and text.count("no") >= 1


def test_the_ways_out_chart_names_what_must_hold_for_each_ending():
    """Every exit, raise and jump becomes a card carrying the conditions in
    force where it sits."""
    shape = _sample_shape()
    text = _text(_draw("ways", shape))
    exits = [node for node in shape["flow"] if node["kind"] == "exit"]
    assert exits, "premise: the sample must contain a return"
    for node in exits:
        assert node["text"] in text


def test_the_values_chart_says_which_value_leaves_the_function():
    """A value the function returns is marked as leaving; the rest are
    marked as staying inside."""
    shape = _sample_shape()
    text = _text(_draw("values", shape))
    leaving = [row["name"] for row in shape["values"] if row["leaves"]]
    staying = [row["name"] for row in shape["values"] if not row["leaves"]]
    assert leaving and staying, "premise: the sample must have both"
    assert "leaves the function" in text
    assert "stays inside" in text


def test_the_calls_chart_counts_each_name_in_the_singular_and_plural():
    """A name called once reads "1 call"; a name called more reads its own
    count, and both carry the lines they sit on."""
    shape = _sample_shape()
    markup = _draw("calls", shape)
    text = _text(markup)
    counts = {}
    for call in shape["calls"]:
        counts[call["name"]] = counts.get(call["name"], 0) + 1
    assert counts, "premise: the sample must record calls"
    for name, number in counts.items():
        assert name in text
        assert "{} call{}".format(number, "" if number == 1 else "s") in text


def test_the_shape_chart_carries_every_count_the_row_recorded():
    """The counts are the row's own: each bar row reads exactly its count's
    name and that count's own value, in the producer's order of statements,
    branches, loops, exits, raises and depth, so two counts drawn against
    each other's names red here."""
    shape = _sample_shape()
    counts = shape["counts"]
    assert len(set(counts.values())) == len(counts), "premise: no two counts are equal"
    rows = [_read(text) for text in _bar_texts(_draw("shape", shape))]
    # each count's name, then its own value, in the producer's order
    assert rows == ["%s %d" % (name, counts[name]) for name in pyshapes.COUNT_NAMES]


def test_a_bar_rows_name_and_number_never_run_together():
    """The text a browser holds for each bar row keeps a space between the
    count's name and its number, so a reader who copies it reads "statements
    20" and never "statements20", and closes on a space."""
    shape = _sample_shape()
    for text in _bar_texts(_draw("shape", shape)):
        assert re.fullmatch(r"[a-z]+\s+\d+ ", text), text


#: A row whose shares of 170 pixels end below one half and above it: 3, 2, 1
#: and 5 of 11 are 46.36, 30.91, 15.45 and 77.27, so rounding to the nearest
#: pixel, rounding up and rounding down each draw different widths.
OFF_HALF_COUNTS = {"statements": 11, "branches": 3, "loops": 2,
                   "exits": 2, "raises": 1, "depth": 5}


def _bar_widths(shape):
    """Each drawn Shape bar's width in pixels, in drawn order.

    @param shape: one function's shape row (dict)
    @return: each bar's width (list of int)
    """
    # the width written into each bar's own style
    return [int(width) for width in
            re.findall(r'class="ch-bar" style="width:(\d+)px', _draw("shape", shape))]


def test_each_shape_bar_is_scaled_to_the_largest_count_the_row_holds():
    """The bars compare within the one function: the largest count draws 170
    pixels, each other count its share of that, rounded to the nearest pixel
    with a share ending in one half rounded up, as the page rounds, and no
    bar is narrower than 4 pixels. The sample holds a 0 and two counts whose
    share ends in exactly one half, so the floor and the half are read; a
    second row's shares end below one half and above it, so a rule that
    always rounds up or always rounds down draws other widths there."""
    shape = _sample_shape()
    counts = shape["counts"]
    biggest = max(counts[name] for name in pyshapes.COUNT_NAMES)
    # each count's share of 170 pixels, before rounding
    shares = [counts[name] / biggest * 170 for name in pyshapes.COUNT_NAMES]
    assert 0 in counts.values() and any(share % 1 == 0.5 for share in shares), (
        "premise: the sample holds a 0 and a share ending in one half")
    # each share rounded half up, and never under the 4-pixel floor
    assert _bar_widths(shape) == [max(4, math.floor(share + 0.5)) for share in shares]
    # 46.36 -> 46, 30.91 -> 31, 15.45 -> 15, 77.27 -> 77: nearest, not up or down
    assert _bar_widths(dict(shape, counts=OFF_HALF_COUNTS)) == [170, 46, 31, 31, 15, 77]


def test_no_two_shape_rows_run_together_in_the_chart_text():
    """Every bar row closes on a space, as every part of a loop card does, so
    in the text a browser joins for the whole chart no row's number or "not
    recorded" runs into the next row's name or into the sentence under the
    bars: never "20branches" and never "recordedbranches"."""
    shape = dict(_sample_shape())
    absent = dict(shape, counts={name: value for name, value in shape["counts"].items()
                                 if name != "loops"})
    for row in (shape, absent, {key: value for key, value in shape.items() if key != "counts"}):
        # the whole chart's text, its tags removed with nothing in their place
        text = _html.unescape(re.sub(r"<[^>]+>", "", _draw("shape", row)))
        assert not re.findall(r"(\d|recorded)(?=[A-Za-z])", text), text


def test_the_shape_chart_says_what_each_count_counts():
    """Under the bars, once, one sentence says what each count counts, so a
    function whose only choice is a match statement is not read as having
    no choice at all, and depth is not read as a count of things."""
    markup = _draw("shape", _sample_shape())
    assert _read(_text(markup)).count(SHAPE_NOTE) == 1
    # the sentence follows the bars, never sits among them: the markup from
    # the last bar row on holds it whole
    assert SHAPE_NOTE in _read(_text(markup[markup.rindex('class="ch-bar-row"'):]))
    # depth is no longer called the nesting of the steps, which the Steps
    # chart draws otherwise for an elif chain
    assert OLD_DEPTH_WORDS not in _read(_text(markup))


class _NestReader(HTMLParser):
    """Reads the Steps chart's markup and records, for each question it
    draws, how many nested rails hold it and the answer tag of the innermost.

    A nested rail is a div of class ch-nest whose first child is its answer
    tag ("yes" or "no"); a question is a div of class ch-head.
    """

    def __init__(self):
        super().__init__()
        self.open_divs = []      # each open div's class, outermost first
        self.nest_tags = []      # each open nested rail's answer tag, outermost first
        self.questions = []      # (question text, nests holding it, innermost tag)
        self.reading = None      # what the open ch-tag or ch-head div is collecting

    def handle_starttag(self, tag, attrs):
        if tag != "div":
            return
        kind = dict(attrs).get("class", "")
        self.open_divs.append(kind)
        if kind == "ch-nest":
            self.nest_tags.append("")
        if kind in ("ch-tag", "ch-head"):
            self.reading = [kind, ""]

    def handle_endtag(self, tag):
        if tag != "div" or not self.open_divs:
            return
        kind = self.open_divs.pop()
        if kind == "ch-nest":
            self.nest_tags.pop()
        if kind == "ch-tag" and self.reading and self.nest_tags:
            self.nest_tags[-1] = self.reading[1].strip()
        if kind == "ch-head" and self.reading:
            # a question's text drops the line number the head prints first
            text = re.sub(r"^\d+", "", self.reading[1]).strip()
            self.questions.append((text, len(self.nest_tags),
                                   self.nest_tags[-1] if self.nest_tags else None))
        if kind in ("ch-tag", "ch-head"):
            self.reading = None

    def handle_data(self, data):
        if self.reading:
            self.reading[1] += data


def test_the_steps_chart_draws_an_elif_inside_the_no_answer_before_it():
    """The Shape note says the Steps chart draws an elif inside the no answer
    of the question before it; this holds the Steps chart to those words. Over
    an if with two elifs, as the producer records it, each elif's question is
    drawn one nested rail deeper than the question before it, inside that
    question's "no" rail. Should the Steps chart ever draw an elif chain at
    one level, this reds and the note's last clause must change with it."""
    shape = pyshapes.shape_module(ELIF_CHAIN)[0]
    reader = _NestReader()
    reader.feed(_draw("rails", shape))
    # each question, how many nested rails hold it, and its innermost answer
    assert reader.questions == [("? x == 1", 0, None),
                                ("? x == 2", 1, "no"),
                                ("? x == 3", 2, "no")]
    # the note under the Shape chart of the same function says so
    assert "the Steps chart draws an elif inside the no answer of the question " \
        "before it" in _read(_text(_draw("shape", shape)))


def test_a_count_the_row_does_not_hold_reads_not_recorded():
    """A count missing from the row, or held as no number, reads "not
    recorded" and draws no bar, since a 0 or a bar of any width would state
    a value the scan never wrote; the counts the row does hold read as
    before. A row with no counts at all reads "not recorded" six times."""
    shape = dict(_sample_shape())
    counts = dict(shape["counts"])
    del counts["loops"]
    counts["raises"] = None
    shape["counts"] = counts
    markup = _draw("shape", shape)
    # each count's name, then its own value, or "not recorded" where it has none
    expected = ["%s %s" % (name, NOT_RECORDED if counts.get(name) is None else counts[name])
                for name in pyshapes.COUNT_NAMES]
    assert [_read(text) for text in _bar_texts(markup)] == expected
    # each row whose count is absent carries no bar at all
    for name, row in zip(pyshapes.COUNT_NAMES, re.findall(BAR_ROW, markup)):
        assert ('class="ch-bar"' in row) is (counts.get(name) is not None), name
    shape.pop("counts")
    markup = _draw("shape", shape)
    assert [_read(text) for text in _bar_texts(markup)] == [
        name + " " + NOT_RECORDED for name in pyshapes.COUNT_NAMES]
    assert 'class="ch-bar"' not in markup


# ===========================================================================
# absence: a chart never draws what the run did not record
# ===========================================================================

def test_a_function_the_run_did_not_record_is_said_in_words():
    """No shape row at all: the page says so rather than drawing an empty
    picture."""
    text = _text(_draw("rails", None))
    assert "recorded no structure" in text


def test_a_function_past_the_recorded_bound_is_said_in_words():
    """A row marked over the bound carries no flow, and the page says why
    instead of drawing nothing."""
    shape = dict(_sample_shape())
    shape["over_bound"] = True
    shape.pop("flow", None)
    text = _text(_draw("rails", shape))
    assert "larger than the structure this scan records" in text


# ===========================================================================
# end to end: the engine's own rows
# ===========================================================================

def test_a_file_page_offers_a_diagram_only_where_a_shape_was_recorded(payload):
    """A function whose shape the run recorded carries a control that opens
    its drawing; a function with no recorded shape carries none, because an
    empty drawing is worse than no offer."""
    uid = "pkg/util.py"
    node = _node(payload, uid)
    shapes = node.get("shapes")
    assert shapes, (
        "premise: build_data carries no node.shapes for this file")
    rendered = _render(payload, [("openFile", uid)])
    for row in node["fns"]:
        entry = _fn_entry(rendered, row["line"])
        has_shape = str(row["line"]) in shapes
        assert ("diagram" in entry) is has_shape, row["name"]


def test_opening_a_diagram_draws_one_chart_and_offers_the_others(payload):
    """Clicking the control opens the drawing, names every chart on a strip
    with one chosen, and the key appears once above the entries."""
    uid = "pkg/util.py"
    node = _node(payload, uid)
    assert node.get("shapes"), "premise: node.shapes is missing"
    line = int(sorted(node["shapes"])[0])
    opened = _render(payload, [("openFile", uid), ("click", "diagram|%d" % line)])
    entry = _strip_tags(_fn_entry(opened, line))
    assert "Steps" in entry and "Decisions" in entry and "Values" in entry
    # The count is of the key's own CONTAINER rather than of a phrase inside
    # it. The claim is "the key prints once": a phrase count would pin WORDING
    # to express a COUNT, so every rewording of the key would red a test about
    # how many keys there are. The container cannot be reworded away.
    assert opened.count('class="ch-legend"') == 1, "the key prints once"


def test_the_run_writes_the_shapes_the_charts_read(tmp_path, no_git):
    """A real scan writes results/function_shapes.json, and its rows carry
    the fields every chart above reads; any disagreement with the derived
    sample's shape fails here first."""
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "app.py").write_text(
        "def decide(rows):\n"
        '    """Fold the rows."""\n'
        "    out = []\n"
        "    for row in rows:\n"
        "        if row:\n"
        "            out.append(row)\n"
        "    return out\n", encoding="utf-8")
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out)
    shapes_path = out / "results" / "function_shapes.json"
    assert shapes_path.exists(), (
        "premise: the scan wrote no results/function_shapes.json")
    written = json.load(io.open(shapes_path, encoding="utf-8"))
    row = next(shape for shape in written["shapes"]
               if shape["name"] == "decide")
    for field in ("unit", "def_line", "flow", "values", "calls", "counts"):
        assert field in row, field
    kinds = {node["kind"] for node in row["flow"]}
    assert {"loop", "exit"} <= kinds
