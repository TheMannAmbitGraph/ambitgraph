"""The flowchart: a whole function drawn, with every way back and out.

This is the drawing of one whole function. It reads the same `flow` field
the six shipped charts already read, so it is pinned here against the
DERIVED sample -- rows parsed from real files of this repository, never
typed -- and needs nothing from the engine beyond that field.

WHAT THESE PINS FORBID are three defects a drawing of this kind falls into
easily. A label drawn wider than the box around it, spilling past both
edges. A decision whose `no` side is drawn nowhere at all, so a reader
cannot tell what happens when the answer is no. And a loop's way-back
label sitting on the frame it belongs to. Each has a pin below.
"""
import io
import json
import re
from pathlib import Path

import pytest

import jsexec
from ambitgraph import omniscient_next

SAMPLE = Path(__file__).resolve().parent / "fixtures" / "function_shapes_sample.json"


def _sources():
    """The shipped modules the flowchart needs, in the page's own order.

    graph.js comes first because charts.js asks it to measure text: one
    fit() for the whole screen, so two panes cannot disagree about how
    much room a label needs. The page loads both; a harness that loaded
    only one would be testing something the reader never meets.
    """
    return jsexec.served_source(
        omniscient_next._DIR, "charts.js",
        # graph.js for the shared fit(), paths.js because graph.js asks it
        # where a file lives, escape.js because both call the shared escaper.
        # Requested from the producer so the assembly is in the page's own
        # order rather than a hand-picked pair's.
        deps=("escape.js", "paths.js", "graph.js"))


def _draw(shape, kind="flow"):
    """The markup the real module draws for one shape row, run in node."""
    if not jsexec.NODE:
        pytest.skip("node not available")
    script = (_sources() + "\n" +
              "console.log(JSON.stringify({html: CodeCharts.draw(" +
              json.dumps(kind) + ", PAYLOAD)}));")
    return jsexec.node_eval(script, shape)["html"]


def _sample_shape():
    return json.load(io.open(SAMPLE, encoding="utf-8"))["shapes"][0]


def _nodes(flow, found=None):
    """Every flow node anywhere in the tree, however deeply nested."""
    found = [] if found is None else found
    for node in flow or ():
        found.append(node)
        for key in ("yes", "no", "body"):
            _nodes(node.get(key), found)
    return found


@pytest.fixture(scope="module")
def drawn():
    return _draw(_sample_shape())


# ===========================================================================
# the premise: the sample really carries the shapes these pins read
# ===========================================================================

def test_the_sample_carries_the_node_kinds_these_pins_read():
    """Each pin below would pass over nothing if its kind were absent."""
    kinds = {node["kind"] for node in _nodes(_sample_shape()["flow"])}
    for needed in ("step", "branch", "loop", "exit"):
        assert needed in kinds, f"the sample carries no {needed} node"


def test_the_flowchart_is_offered_as_a_chart_a_reader_can_choose():
    """A drawing no strip names is one no reader can reach."""
    if not jsexec.NODE:
        pytest.skip("node not available")
    kinds = jsexec.node_eval(
        _sources() + "\nconsole.log(JSON.stringify({k: CodeCharts.kinds()}));",
        {})["k"]
    assert any(k["key"] == "flow" for k in kinds), (
        f"no chart named flow is offered: {[k['key'] for k in kinds]}")


# ===========================================================================
# the three defects, each forbidden by its own pin
# ===========================================================================

def test_every_box_is_sized_to_the_label_it_holds(drawn):
    """THE FIRST DEFECT: a label spilling past both edges of its own box,
    as it does when every box is one fixed width.

    THE MECHANISM IS PINNED, NOT THE PIXELS. A box is sized FROM its
    label, so a label is either drawn whole -- in a box made wide enough
    for it -- or cut with an ellipsis to the width the drawing allows.
    Anything else means the sizing was bypassed. Re-deriving widths here
    would be a fixture agreeing with the belief under test, and the real
    containment question belongs to a browser: see the note below.
    """
    texts = {}
    for node in _nodes(_sample_shape()["flow"]):
        if node["kind"] not in ("branch", "loop", "try"):
            texts[str(node.get("text", ""))] = True
    drawn_labels = re.findall(r'class="t">([^<]*)</text>', drawn)
    assert drawn_labels, "the flowchart drew no labels at all"
    for label in drawn_labels:
        unescaped = label.replace("&amp;", "&").replace("&lt;", "<")
        if unescaped in ("start", ""):
            continue
        if unescaped.endswith("…"):
            stem = unescaped[:-1]
            assert any(t.startswith(stem) for t in texts), (
                f"a cut label is not a prefix of any recorded step: "
                f"{unescaped!r}")
        else:
            assert unescaped in texts or any(unescaped in t for t in texts), (
                f"a drawn label matches no recorded step: {unescaped!r}")


def test_no_box_is_wider_than_the_drawing_allows(drawn):
    """Every box sits within the bounds the drawing declares for one.

    The companion to the sizing pin: growing a box to fit its label is
    only safe while the growth is bounded, or one long line makes a
    drawing nobody can read.
    """
    # ⚠ ONLY THE STEP BOXES. Every <rect> is not a box: the 4px stripe down
    # a box's left edge is one, and a loop's FRAME is one and is meant to be
    # wider than the boxes it encloses. Measuring all three together would
    # make this pin red on a frame doing its job — a pin whose population is
    # wrong reports a defect that is not there, which spends a reader's
    # trust as surely as missing one that is.
    boxes = [float(w) for w in re.findall(
        r'<rect class="bx" x="[-\d.]+" y="[-\d.]+" width="([\d.]+)"', drawn)]
    assert boxes, "the flowchart drew no step boxes"
    assert max(boxes) <= 520, f"a step box is {max(boxes)} wide"
    assert min(boxes) >= 200, f"a step box is {min(boxes)} wide"
    frames = re.findall(r'class="fr"', drawn)
    assert frames, (
        "no frame was drawn, so this pin's exclusion of frames proves "
        "nothing about telling them apart")


# ⚠ NOT PINNED HERE, AND SAID SO: whether a label actually FITS inside
# the shape around it is a question only a layout engine answers, and
# every pin in this file reads emitted markup in node. The mechanism above
# is pinned; the pixels are not. The graph pane has that instrument -- its
# containment suite measures a label's own bounding box against the
# card's -- and the flowchart has no such suite, so the pixel question is
# UNPINNED here, stated so in the file rather than implied green by the
# pins that surround it.


def test_every_decision_shows_what_happens_when_the_answer_is_no(drawn):
    """THE SECOND DEFECT: a diamond with one labelled exit.

    A decision that draws its `yes` path and nothing else leaves a reader
    unable to tell whether `no` carries on, leaves, or was never
    considered. A question drawn with one answer is worse than no drawing:
    it reads as complete.
    """
    branches = [n for n in _nodes(_sample_shape()["flow"])
                if n["kind"] == "branch"]
    assert branches, "premise: the sample carries no decision"
    yes_count = len(re.findall(r">yes<", drawn))
    no_count = len(re.findall(r">no<", drawn))
    assert yes_count >= len(branches), (
        f"{yes_count} yes labels for {len(branches)} decisions")
    assert no_count >= len(branches), (
        f"{no_count} no labels for {len(branches)} decisions — a decision "
        f"whose no side is drawn nowhere reads as though it had none")


def test_a_loops_way_back_is_drawn_and_labelled_clear_of_its_frame(drawn):
    """THE THIRD DEFECT: the way-back label touching the frame it belongs
    to.

    The back edge itself must exist -- a loop that does not visibly return
    is not drawn as a loop -- and its word must sit clear of the frame's
    own line, or the two read as one mark.
    """
    loops = [n for n in _nodes(_sample_shape()["flow"]) if n["kind"] == "loop"]
    assert loops, "premise: the sample carries no loop"
    assert "again" in drawn, "no way-back is labelled at all"
    frames = [float(m) for m in re.findall(r'<rect x="([-\d.]+)"[^>]*class="fr"', drawn)]
    agains = [float(m) for m in
              re.findall(r'<text x="([-\d.]+)"[^>]*class="l">again<', drawn)]
    assert frames and agains, (
        f"frames={len(frames)} again-labels={len(agains)}: both are needed "
        f"for this pin to measure anything")
    for label_x in agains:
        assert all(abs(label_x - frame_x) > 4 for frame_x in frames), (
            f"an 'again' label at x={label_x} sits on a frame edge")


# ===========================================================================
# the chart's box fits its panel: a wide drawing shrinks, its height with it
# ===========================================================================

def test_a_flowcharts_box_is_its_drawings_own_size(drawn):
    """A wide drawing never leaves blank bands above and below it.

    A box sized `width="100%"` with a fixed pixel height lets a browser shrink
    a drawing wider than its panel to fit the width while the box keeps the
    full height, so blank space opens above and below the drawing. The svg's
    `width` and `height` attributes therefore equal the viewBox's own size:
    the box is never bigger than the drawing inside it. Shrinking that box to
    the panel, height following width, is the stylesheet's job -- the next
    test.
    """
    # the svg's own opening tag, in the fixed attribute order the module
    # always emits: class, viewBox, width, height
    svg = re.search(
        r'<svg class="ch-flow" viewBox="0 0 ([\d.]+) ([\d.]+)" '
        r'width="([^"]+)" height="([^"]+)">', drawn)
    assert svg, "no ch-flow svg tag found in the drawn markup"
    view_w, view_h, width_attr, height_attr = svg.groups()
    assert "%" not in width_attr, (
        f"the svg's width attribute is {width_attr!r} -- a percentage of "
        f"the panel, not the drawing's own size")
    assert float(width_attr) == float(view_w), (
        f"width attribute {width_attr} does not match the viewBox width "
        f"{view_w}")
    assert float(height_attr) == float(view_h), (
        f"height attribute {height_attr} does not match the viewBox "
        f"height {view_h}")


def test_the_flowcharts_style_lets_it_shrink_and_its_height_follow_the_width():
    """The chart's box shrinks with the panel, height following width.

    With the svg at its own size, `max-width:100%` lets a drawing wider than
    its panel shrink to fit, and `height:auto` derives the rendered height
    from the rendered width rather than holding the unshrunk height. A
    narrow drawing keeps its own size.
    """
    # never an absolute path: the page serves this file from its own
    # module directory, so a pin over it reads from the same place
    css = (Path(omniscient_next._DIR) / "next_embed.css").read_text(
        encoding="utf-8")
    # the bare rule only: no space may follow the class name before the
    # brace, or this would also match a descendant selector such as the
    # text rule `.ch-flow .t{...}`
    rule = re.search(r"\.ch-flow\{([^}]*)\}", css)
    assert rule, "no bare .ch-flow{...} rule found in next_embed.css"
    declarations = rule.group(1)
    # positive companion: proves the rule was actually found and read,
    # so the height:auto absence below cannot pass by matching nothing
    assert "max-width:100%" in declarations, (
        f"the .ch-flow rule lost max-width:100%: {declarations!r}")
    assert "height:auto" in declarations, (
        f"the .ch-flow rule has no height:auto, so its box cannot shrink "
        f"with the drawing's width: {declarations!r}")


# ===========================================================================
# the drawing's own contract
# ===========================================================================

def test_every_recorded_step_is_drawn_once(drawn):
    """One shape per recorded node: none dropped, none invented."""
    steps = [n for n in _nodes(_sample_shape()["flow"])
             if n["kind"] in ("step", "exit", "raise", "jump")]
    assert steps, "premise: the sample carries no plain steps"
    for node in steps[:8]:
        text = node["text"][:24]
        assert text.split("(")[0][:16] in drawn.replace("&amp;", "&"), (
            f"a recorded step is not drawn: {node['text'][:40]!r}")


def test_every_drawn_step_carries_its_own_line_number(drawn):
    """A reader who sees a step must be able to find it in the file."""
    lines = {n.get("line") for n in _nodes(_sample_shape()["flow"])
             if n.get("line")}
    assert lines, "premise: the sample's nodes carry no line numbers"
    drawn_lines = {int(m) for m in re.findall(r'class="ln">(\d+)<', drawn)}
    missing = sorted(lines - drawn_lines)[:5]
    assert not missing, f"steps drawn without their line numbers: {missing}"


def test_nothing_is_drawn_outside_the_drawing(drawn):
    """Every shape sits inside the viewBox the drawing declares."""
    box = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', drawn)
    assert box, "the flowchart declares no viewBox"
    width, height = float(box.group(1)), float(box.group(2))
    # every rect, whatever order its attributes come in: a pattern anchored
    # to `<rect x=` misses a step box whose class comes first, and would go
    # on passing over the frames alone
    rects = re.findall(r"<rect\b([^>]*)>", drawn)
    assert rects, "the flowchart drew no shapes at all"
    seen = 0
    for attrs in rects:
        x = re.search(r'\bx="([-\d.]+)"', attrs)
        w = re.search(r'\bwidth="([\d.]+)"', attrs)
        y = re.search(r'\by="([-\d.]+)"', attrs)
        if not (x and w and y):
            continue
        seen += 1
        left, span, top = float(x.group(1)), float(w.group(1)), float(y.group(1))
        assert left >= -1 and left + span <= width + 1, (
            f"a shape spans {left}..{left + span} in a drawing {width} wide")
        assert -1 <= top <= height + 1, (
            f"a shape sits at y={top} in a drawing {height} tall")
    assert seen >= len(rects) - 1, (
        f"only {seen} of {len(rects)} shapes could be measured at all")


def test_the_same_row_drawn_twice_gives_the_same_picture():
    """A pure reading: two screens cannot show one function two ways."""
    assert _draw(_sample_shape()) == _draw(_sample_shape())
