"""The Design view: a codebase drawn as its classes, pinned against
classdiagram.js run for real in node over the payload build_data writes for
a real scan of a small fixture codebase.

Every pin reds past its own premises on its own assertion, never on a
thrown error: the node harness reads an unservable or undeclared module as
a VALUE -- {"error": "..."} -- rather than letting an exception through,
and each pin that needs it asserts every payload fact it relies on first,
then fails naming what the page is missing.

What a stranger expects of a class diagram drawn the way the design books
draw one, and what the page must never claim:
  * the index opens as a folder tree, top-down, every folder folded, never
    one flat list of every class;
  * within a level, classes rank by resolved relations, most first; a level
    with none states that count once, under one head, with no zero cells;
  * a class opens into its bases above, its subclasses below, the classes
    its fields hold to the right and the classes whose fields hold it to
    the left;
  * a holds arrow is labelled with the field's name and `1` or `*`;
  * an arrow joins two boxes only through an identity the scan resolved,
    and a holds target two rows answer to draws no arrow and says so;
  * a TypeScript class shows its bases and interfaces as written and draws
    no inheritance arrow, never claiming it is drawn alone;
  * a Python class with no relations says so, a TypeScript one never does;
  * every box is the one object card, drawn by ObjectCard itself, and the
    diagram draws no card of its own;
  * a file page's object entry opens the diagram, and a box opens its file.

The fixture plants a decoy beside every true answer -- a second Shape and a
second Point in another file, two rows both named Twin in a third -- so an
arrow found by name rather than by the scan's own identity lands on the
wrong box, or on none, and a pin reds. Beyond the decoys, the fixture adds
a folder two levels deep reached only through another folder (a cross-folder
base), a folder whose only content is one subfolder (a compaction case), a
class at the repository's own root, a folder named with an ampersand (an
escaping case), and a TypeScript base written with a generic argument (bases
as written, generics included).
"""
import copy
import html
import json
import pathlib
import re
from collections import Counter

import pytest

import jsexec
from ambitgraph import omniscient_next
from ambitgraph.config import ScanConfig
from ambitgraph.omniscient_next import _init_js
from ambitgraph.pipeline import advance
from test_next_inside_view import _retired_words

NEXT = omniscient_next._DIR

_FIXTURE_FILES = {
    "pkg/__init__.py": "",
    # the class two others hold: one by a single field, one by a list
    "pkg/geo.py": (
        "class Point:\n"
        '    """A position."""\n'
        "    x: float\n"
        "    y: float\n\n\n"
        "class Path:\n"
        "    points: list[Point]\n"
    ),
    # a base with subclasses; one subclass holds a Point from geo.py
    "pkg/shapes.py": (
        "from pkg.geo import Point\n\n\n"
        "class Shape:\n"
        '    """Something with an area."""\n\n'
        "    def area(self):\n"
        "        return 0\n\n\n"
        "class Circle(Shape):\n"
        "    centre: Point\n"
        "    radius: float\n\n"
        "    def area(self):\n"
        "        return 3\n\n\n"
        "class Square(Shape):\n"
        "    side: float\n"
    ),
    # the decoys: the same names in another file, related to nothing
    "pkg/other.py": (
        "class Shape:\n"
        "    pass\n\n\n"
        "class Point:\n"
        "    pass\n"
    ),
    # two rows answer to Twin in one file, so a field holding Twin cannot be
    # placed on either of them
    "pkg/dup.py": (
        "class Twin:\n"
        "    a: int\n\n\n"
        "class Twin:\n"
        "    b: int\n\n\n"
        "class Holder:\n"
        "    twins: list[Twin]\n"
    ),
    "pkg/lonely.py": (
        "class Lonely:\n"
        '    """Nothing points here."""\n'
        "    name: str\n"
    ),
    # a chain three deep: Grand <- Parent <- Child
    "pkg/chain.py": (
        "class Grand:\n"
        "    pass\n\n\n"
        "class Parent(Grand):\n"
        "    pass\n\n\n"
        "class Child(Parent):\n"
        "    pass\n"
    ),
    # more subclasses than one row shows
    "pkg/family.py": "class Base:\n    pass\n" + "".join(
        "\n\nclass Kid{0}(Base):\n    pass\n".format(i) for i in range(1, 7)),
    # a cross-folder base: pkg/sub sits one level under pkg, and its own
    # class is built on a class declared in pkg's own file
    "pkg/sub/deep.py": (
        "from pkg.shapes import Shape\n\n\n"
        "class Deep(Shape):\n"
        "    pass\n"
    ),
    # a folder whose only content is one subfolder, with no class in its
    # own files -- the compaction case
    "lib/only/one.py": (
        "class Solo:\n"
        '    """Alone in a compacted folder."""\n'
    ),
    # a class at the repository's own root, holding a class from another folder
    "app.py": (
        "from pkg.geo import Point\n\n\n"
        "class Settings:\n"
        "    origin: Point\n"
    ),
    # a folder name carrying a character markup must escape
    "odd&dir/amp.py": (
        "class AmpClass:\n"
        "    pass\n"
    ),
    # a stress file: every class here is related, so quiet/unmeasured
    # counts elsewhere are untouched; each class targets one layout edge
    # case (a long field name, a class holding itself, a base that is
    # also a held class, three labels sharing one text)
    "pkg/stress.py": (
        "class Target:\n"
        "    pass\n\n\n"
        "class Keeper:\n"
        "    a_field_name_long_enough_to_lose_its_mark: Target\n\n\n"
        "class Node:\n"
        "    nxt: Node\n\n\n"
        "class B1:\n"
        "    pass\n\n\n"
        "class B2:\n"
        "    pass\n\n\n"
        "class B3:\n"
        "    pass\n\n\n"
        "class B4:\n"
        "    pass\n\n\n"
        "class B5:\n"
        "    pass\n\n\n"
        "class Z(B1, B2, B3, B4, B5):\n"
        "    b5: B5\n\n\n"
        "class Popular:\n"
        "    pass\n\n\n"
        "class H1:\n"
        "    p: Popular\n\n\n"
        "class H2:\n"
        "    p: Popular\n\n\n"
        "class H3:\n"
        "    p: Popular\n"
    ),
    # a TypeScript class: its bases are read as written, generics included,
    # never resolved
    "web/widget.ts": (
        "interface Clickable {\n"
        "  click(): void;\n"
        "}\n\n"
        "export class Widget extends Base<Map<string, number>> implements Clickable {\n"
        "  label: string;\n"
        "  click(): void {}\n"
        "}\n"
    ),
}


@pytest.fixture(scope="module")
def payload(tmp_path_factory):
    """The real page payload for a real scan of the fixture codebase."""
    root = tmp_path_factory.mktemp("design")
    repo = root / "repo"
    for relative_path, text in _FIXTURE_FILES.items():
        target = repo / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    import ambitgraph.inventory as inventory
    # the walk fallback, so the scan never depends on the host's git state
    saved = inventory._git_files
    inventory._git_files = lambda repo_path: None
    try:
        advance(repo, ScanConfig(), root / "out")
    finally:
        inventory._git_files = saved
    data = omniscient_next.build_data(str(root / "out"))
    data["_run"] = str(root / "out")
    return data


# ===========================================================================
# payload-reading premises: the fixture facts a pin leans on, read off the
# real scan rather than assumed
# ===========================================================================

def _node(data, uid):
    """The payload node for one file id."""
    return next(n for n in data["nodes"] if n["id"] == uid)


def _row(data, uid, name, nth=0):
    """The nth object row named `name` in file `uid`."""
    return [o for o in _node(data, uid)["objects"] if o["name"] == name][nth]


def _key(row):
    """The identity a box and an edge carry: unit, definition line, name."""
    return "%s:%s:%s" % (row["unit"], row["def_line"], row["name"])


def _non_record_entries(data):
    """Every (unit, row) pair the index lists -- every object row that is
    not a record, across every file the scan read."""
    return [(node["id"], row) for node in data["nodes"]
            for row in node.get("objects", []) if row.get("kind") != "record"]


def _relation_totals(data):
    """Each listed row's resolved-relation total, computed the way the
    index itself must compute it, so a pin's premise tracks the real scan
    rather than a hand count.
    Logic: a base, a subclass and an own holds count by raw resolved-list
      length regardless of whether a holds target can later be placed. A
      held-by count is credited only where exactly one row of the target's
      file answers to the held name, the same ambiguity rule a drawn
      arrow's own placement uses.
    @param data: the real page payload (dict)
    @return: {(unit, def_line, name): total or None} -- None where the
      file's relations were not measured (dict)
    """
    entries = _non_record_entries(data)
    rows_named = {}
    entries_named = {}
    for node in data["nodes"]:
        for row in node.get("objects", []):
            name_key = (row.get("unit") or node["id"], row["name"])
            rows_named[name_key] = rows_named.get(name_key, 0) + 1
            if row.get("kind") == "record":
                continue
            entries_named.setdefault(name_key, []).append((node["id"], row))

    held_by = {}
    for unit, row in entries:
        node = _node(data, unit)
        if "objects_relations" not in node:
            continue
        for held in row.get("holds") or ():
            name_key = (held["unit"], held["class"])
            answering = rows_named.get(name_key, 0)
            listed = entries_named.get(name_key, [])
            if answering == 1 and len(listed) == 1:
                target_unit, target_row = listed[0]
                target_key = (target_unit, target_row["def_line"], target_row["name"])
                held_by[target_key] = held_by.get(target_key, 0) + 1

    totals = {}
    for unit, row in entries:
        node = _node(data, unit)
        key = (unit, row["def_line"], row["name"])
        if "objects_relations" not in node:
            totals[key] = None
            continue
        totals[key] = (len(row.get("bases_resolved") or ()) +
                       len(row.get("subclasses") or ()) +
                       len(row.get("holds") or ()) +
                       held_by.get(key, 0))
    return totals


def _named_ambiguously(data):
    """Every row whose own name is an ambiguous holds target -- some
    field elsewhere holds a class by this (unit, name), and two or more
    object rows of that unit answer to it, so the scan cannot say which
    row the field means. Such a row is a measured fact nothing can place,
    never a silent absence, so it must not be read as quiet.
    @param data: the real page payload (dict)
    @return: {(unit, def_line, name)} -- every such row's own identity (set)
    """
    rows_named = {}
    entries_named = {}
    held_targets = set()
    for node in data["nodes"]:
        for row in node.get("objects", []):
            name_key = (row.get("unit") or node["id"], row["name"])
            rows_named[name_key] = rows_named.get(name_key, 0) + 1
            if row.get("kind") != "record":
                entries_named.setdefault(name_key, []).append((node["id"], row))
            for held in row.get("holds") or ():
                held_targets.add((held["unit"], held["class"]))
    ambiguous = set()
    for name_key in held_targets:
        if rows_named.get(name_key, 0) >= 2:
            for unit, row in entries_named.get(name_key, []):
                ambiguous.add((unit, row["def_line"], row["name"]))
    return ambiguous


# ===========================================================================
# markup-reading helpers: every attribute read by NAME, never by its
# position in a tag, since the page's own builder chooses that order
# ===========================================================================

_TAG_ATTR_RE = re.compile(r'([a-zA-Z_:][-a-zA-Z0-9_:.]*)="([^"]*)"')


def _attrs(tag_text):
    """One element's start tag parsed into its attribute map, entities
    decoded -- a correct build escapes "&" in an attribute value, and a
    reader comparing that value against the identity it names must see the
    same string the payload wrote, never the markup's own escaped spelling
    of it. test_every_payload_string_in_the_index_and_the_diagram_is_escaped
    reads the raw, undecoded markup directly instead, since what it pins is
    the escaping itself.
    @param tag_text: one element's start tag, e.g. '<g class="a" data-x="1">' (string)
    @return: {attribute name: decoded attribute value} (dict)
    """
    return {name: html.unescape(value) for name, value in _TAG_ATTR_RE.findall(tag_text)}


def _label_span(attrs, text):
    """A label's estimated horizontal extent, honouring its text-anchor.
    @param attrs: the label's own attributes, read by name (dict)
    @param text: the label's visible text (string)
    @return: (left, right) in the canvas's own units (tuple)
    """
    # the page's own sans estimate: 0.52 em per character at the label's 10.5 size
    width = len(text) * 0.52 * 10.5
    anchor_x = float(attrs["x"])
    anchor = attrs.get("text-anchor", "start")
    if anchor == "end":
        return anchor_x - width, anchor_x
    if anchor == "middle":
        return anchor_x - width / 2, anchor_x + width / 2
    return anchor_x, anchor_x + width


def _controls(markup):
    """Every data-lb control value the markup carries, read by name off each start tag."""
    # each start tag's own attributes, keeping only the data-lb values present
    return {_attrs(tag).get("data-lb") for tag in re.findall(r"<[a-zA-Z][^>]*>", markup)} - {None}


def _classes(tag_text):
    """An element's class tokens, from its own start tag."""
    return set(_attrs(tag_text).get("class", "").split())


def _elements(markup, cls_token, tag=r"[a-zA-Z][\w-]*"):
    """Every element carrying one class token, whatever its tag name.
    @param markup: the markup to search (string)
    @param cls_token: the required class token (string)
    @param tag: a tag-name pattern, narrowed only where the contract names
      one (string, a regex fragment)
    @return: [(attrs dict, start index, end-of-open-tag index), ...] (list)
    """
    found = []
    for match in re.finditer(r"<" + tag + r"\b[^>]*>", markup):
        attrs = _attrs(match.group(0))
        if cls_token in attrs.get("class", "").split():
            found.append((attrs, match.start(), match.end()))
    return found


def _text(markup):
    """A markup fragment's visible words: every tag a space, whitespace runs
    collapsed, entities decoded."""
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", markup))).strip()


def _canvas(markup):
    """The diagram's own drawing -- the <svg class="cd-canvas"...> element,
    start tag through its own matching close, depth-balanced against any
    <svg> nested inside it, so a nested element's own </svg> can never be
    mistaken for the outer one."""
    start = re.search(r'<svg\b[^>]*\bclass="[^"]*\bcd-canvas\b[^"]*"[^>]*>', markup)
    assert start, "no <svg class=\"cd-canvas\"...> found: {!r}".format(markup[:600])
    depth = 1
    close_at = None
    for tag in re.finditer(r"<svg\b[^>]*>|</svg>", markup[start.end():]):
        depth += 1 if tag.group(0)[1] != "/" else -1
        if depth == 0:
            close_at = start.end() + tag.end()
            break
    assert close_at is not None, (
        "the Design canvas is never closed at its own nesting depth: "
        "{!r}".format(markup[:600]))
    return markup[start.start():close_at]


def _boxes(markup):
    """Every drawn box's identity, its drawn corner and its drawn size.

    A box is ObjectCard.draw's own <g>, carrying the land's "cd-box" class
    among its own -- never a second wrapper -- and its corner and size are
    its own first <rect>'s x/y/width/height, all read by attribute NAME
    since draw() appends the land's own attributes in whatever order its
    caller built them.
    @param markup: the diagram's rendered markup (string)
    @return: {key: {"x", "y", "w", "h", "focus": bool}} (dict)
    """
    found = {}
    for attrs, start, end in _elements(markup, "cd-box", tag="g"):
        key = attrs.get("data-cd-key")
        assert key, "a cd-box <g> carries no data-cd-key: {!r}".format(markup[start:end])
        rect = re.search(r"<rect\b[^>]*>", markup[end:])
        assert rect, "the cd-box for {!r} has no <rect> inside it".format(key)
        rect_attrs = _attrs(rect.group(0))
        for field in ("x", "y", "width", "height"):
            assert field in rect_attrs, (
                "the cd-box for {!r}'s own <rect> carries no {}: {!r}"
                .format(key, field, rect.group(0)))
        found[key] = {
            "x": float(rect_attrs["x"]), "y": float(rect_attrs["y"]),
            "w": float(rect_attrs["width"]), "h": float(rect_attrs["height"]),
            "focus": "cd-focus" in attrs.get("class", "").split()}
    return found


def _box_slice(markup, key):
    """The one box's own raw markup, from its <g> to its own matching
    close, depth-balanced against any <g> nested inside it, so a nested
    element's own </g> can never be mistaken for the box's own."""
    for attrs, start, end in _elements(markup, "cd-box", tag="g"):
        if attrs.get("data-cd-key") != key:
            continue
        depth = 1
        close_at = None
        for tag in re.finditer(r"<g\b[^>]*>|</g>", markup[end:]):
            depth += 1 if tag.group(0)[1] != "/" else -1
            if depth == 0:
                close_at = end + tag.end()
                break
        assert close_at is not None, (
            "the cd-box for {!r} is never closed at its own nesting depth".format(key))
        return markup[start:close_at]
    raise AssertionError("no cd-box carries data-cd-key={!r}".format(key))


def _edges(markup, kind):
    """Every drawn edge of one kind, as (from identity, to identity) pairs.
    @param kind: "isa" or "holds" (string)
    """
    pairs = []
    for attrs, start, end in _elements(markup, "cd-edge", tag="path"):
        if ("cd-" + kind) in attrs.get("class", "").split():
            pairs.append((attrs.get("data-cd-from"), attrs.get("data-cd-to")))
    return pairs


def _labels(markup):
    """Every arrow label's raw text, undecoded, in drawing order."""
    out = []
    for match in re.finditer(r"<text\b[^>]*>([^<]*)</text>", markup):
        if "cd-label" in _classes(match.group(0)):
            out.append(match.group(1))
    return out


def _fold_heads(markup):
    """Every folder-fold head, keyed by its own full folder path.
    @return: {folder path: {"count": str, "expanded": str, "attrs": dict}} (dict)
    """
    found = {}
    for attrs, start, end in _elements(markup, "cd-fold"):
        path = attrs.get("data-cd-dir")
        assert path is not None, (
            "a cd-fold head carries no data-cd-dir: {!r}".format(markup[start:end]))
        found[path] = attrs
    return found


def _class_rows(markup):
    """Every class row in the index: its own attributes, read from its own
    opening tag only -- never from the row's whole span, which would also
    hand a nested cell's own "class" or other attribute to the row's own
    map -- and its own inner markup, in drawing order."""
    rows = []
    for match in re.finditer(r"(<tr\b[^>]*>)(.*?)</tr>", markup, re.S):
        open_tag, inner = match.group(1), match.group(2)
        if "cd-row" in _classes(open_tag):
            rows.append((_attrs(open_tag), inner))
    return rows


def _cell_text(row_html, cls_token):
    """One row's own cell carrying a class token, its visible words."""
    match = re.search(
        r'<t[dh]\b[^>]*\bclass="[^"]*\b' + cls_token + r'\b[^"]*"[^>]*>(.*?)</t[dh]>',
        row_html, re.S)
    assert match, "no cell carrying class {!r}: {!r}".format(cls_token, row_html)
    return _text(match.group(1))


def _cell_texts(row_html, cls_token):
    """Every one of a row's own cells carrying a class token, each cell's
    visible words, in drawing order -- the plural form _cell_text cannot
    give, needed where a row carries several cells of the same class."""
    return [_text(match.group(1)) for match in re.finditer(
        r'<t[dh]\b[^>]*\bclass="[^"]*\b' + cls_token + r'\b[^"]*"[^>]*>(.*?)</t[dh]>',
        row_html, re.S)]


def _row_identity(attrs, row_html):
    """One class row's own identity -- (unit, def_line, name) -- rebuilt
    from its own data-cd-dir and its own cd-path cell (file's own name ·
    line n), never from its visible name alone: a decoy shares a name
    with the real class it decoys, so name alone cannot tell them apart.
    @param attrs: the row's own opening-tag attributes (dict)
    @param row_html: the row's own inner markup (string)
    @return: (unit, def_line, name) (tuple)
    """
    name = _cell_text(row_html, "cd-name")
    path_text = _cell_text(row_html, "cd-path")
    match = re.match(r"(.+) · line (\d+)$", path_text)
    assert match, (
        "a class row's own path cell does not read '<file's own name> "
        "· line <n>': {!r}".format(path_text))
    file_name, def_line = match.group(1), int(match.group(2))
    folder = attrs.get("data-cd-dir")
    assert folder is not None, "a class row carries no data-cd-dir: {!r}".format(row_html)
    unit = file_name if not folder else folder + "/" + file_name
    return (unit, def_line, name)


# ===========================================================================
# the node harness: classdiagram.js's own absence read as a VALUE, never a
# thrown traceback, so every pin below fails on its OWN assertion
# ===========================================================================

def _run(data, body):
    """Run `body` in node after the served modules, with `cd` a
    ClassDiagram over `data` and `container` its stub pane; `body` assigns
    `out`.

    Logic: a served_source() refusal (classdiagram.js absent from
      _MODULES) and an undefined ClassDiagram (served, but declaring no
      global of that name) are both turned into a VALUE here --
      {"error": "..."} -- rather than let through as a harness exception,
      so a pin calling this fails on its own stated reason instead of on a
      traceback. classdiagram.js needs no InsideView or LibraryView: its
      own deps are escape.js, graph.js and objectcard.js only.
    @param data: the real page payload (dict)
    @param body: the node program body; must assign `out` (string)
    @return: {"error": "..."} or whatever `out` the body built (dict)
    """
    if not jsexec.NODE:
        pytest.skip("node not available")
    try:
        source = jsexec.served_source(
            NEXT, "classdiagram.js", deps=("escape.js", "graph.js", "objectcard.js"))
    except AssertionError as exc:
        return {"error": str(exc)}
    script = source + """
;var handlers = {};
function stubPane() {
  return { innerHTML: "", addEventListener: function (kind, fn) { handlers[kind] = fn; },
           querySelector: function () { return null; },
           querySelectorAll: function () { return []; },
           contains: function () { return false; } };
}
function clickOn(lb) {
  handlers.click({ target: { closest: function () {
    return { getAttribute: function () { return lb; } }; } } });
}
function keyOn(key, lb) {
  if (!handlers.keydown) { out.__noKeydownListener = true; return; }
  handlers.keydown({ key: key, preventDefault: function () {}, target: lb === null ? null : {
    closest: function () { return { getAttribute: function () { return lb; } }; } } });
}
if (typeof ClassDiagram === "undefined") {
  console.log(JSON.stringify({ error: "ClassDiagram is not declared by the served modules" }));
} else {
  var container = stubPane();
  var cd = new ClassDiagram(container, PAYLOAD);
  var out = {};
""" + body + """
  console.log(JSON.stringify(out));
}
"""
    clean = {k: v for k, v in data.items() if k != "_run"}
    return jsexec.node_eval(script, clean)


def _diagram(data, row):
    """The result of opening one class's diagram: {"ok", "html"}, or
    {"error": ...} when classdiagram.js cannot be run through the served
    modules."""
    body = "out.ok = cd.openClass(%s, %d, %s); out.html = container.innerHTML;" % (
        json.dumps(row["unit"]), row["def_line"], json.dumps(row["name"]))
    return _run(data, body)


def _index(data):
    """The result of showing the index: {"html"}, or {"error": ...}."""
    return _run(data, "cd.home(); out.html = container.innerHTML;")


def _fail_if_unbuilt(result):
    """Stop the pin here, naming what is missing, when the harness read
    classdiagram.js's absence as a value rather than running it, or found
    no keydown listener on the container when a pin called keyOn -- the
    contract puts the view's own click and keydown listeners on its own
    container, never on the document, and a missing one must fail by
    this name, never as a TypeError from calling an undefined function."""
    if "error" in result:
        pytest.fail(result["error"])
    if result.get("__noKeydownListener"):
        pytest.fail("no keydown listener on the container")


def _render_library(data, actions):
    """Runs library.js (plus its current deps) in node and replays
    `actions` against a fresh LibraryView, returning its final innerHTML
    and every (id, line, name) handed to onOpenDesign.

    No classdiagram.js dependency: this exercises only the file page's own
    entry markup and its onOpenDesign wiring, both library.js's own to
    carry, so a pin calling this fails on the markup that is missing,
    never on an absent module.
    """
    if not jsexec.NODE:
        pytest.skip("node not available")
    js_source = jsexec.served_source(
        omniscient_next._DIR, "library.js",
        deps=("escape.js", "paths.js", "charts.js", "graph.js",
              "objectcard.js", "insideview.js"))
    lines = [js_source, "",
             # listeners kept BY KIND, never a single last-wins slot: a real
             # page registers more than one on this element, and a stub that
             # overwrites one with another could replay the wrong kind
             'var container = { innerHTML: "", _handlers: {}, '
             'addEventListener: function (kind, fn) { this._handlers[kind] = fn; } };',
             "var view = new LibraryView(container, PAYLOAD);",
             "var asked = [];",
             "view.onOpenDesign = function (id, line, name) { asked.push([id, line, name]); };"]
    for action in actions:
        kind = action[0]
        if kind == "openFile":
            lines.append("view.openFile({});".format(json.dumps(action[1])))
        elif kind == "click":
            lines.append(
                'container._handlers.click({target: {closest: function (sel) {'
                " return {getAttribute: function (name) { return "
                + json.dumps(action[1]) + "; }}; }}});")
        else:
            raise AssertionError("unknown harness action: {!r}".format(kind))
    lines.append('console.log(JSON.stringify({html: container.innerHTML, asked: asked}));')
    clean = {k: v for k, v in data.items() if k != "_run"}
    return jsexec.node_eval("\n".join(lines), clean)


# ===========================================================================
# 1. the index is a tree, folded by default, never a flat list
# ===========================================================================

def test_the_index_opens_as_a_folder_tree_every_folder_folded(payload):
    """On cd.home() with no click, root's own class (Settings) is visible,
    root's own subfolders are listed as folded fold heads, and nothing
    nested under a folded folder -- not Circle, not Point, not Widget --
    appears anywhere in the rendered text; count() still reports every
    listed row regardless of what is open."""
    entries = _non_record_entries(payload)
    assert ("app.py", "Settings") in [(unit, row["name"]) for unit, row in entries]  # premise
    expected_total = len(entries)

    result = _index(payload)
    _fail_if_unbuilt(result)
    html_doc = result["html"]
    text = _text(html_doc)
    assert "Settings" in text, "root's own class must be visible unopened: {!r}".format(text[:600])
    for hidden_name in ("Circle", "Point", "Widget", "Solo", "AmpClass"):
        assert hidden_name not in text, (
            "{!r} is nested under a folded folder and must not appear before "
            "anything is opened -- a flat list was drawn instead: {!r}"
            .format(hidden_name, text[:600]))

    heads = _fold_heads(html_doc)
    for folder in ("lib/only", "odd&dir", "pkg", "web"):
        assert folder in heads, (
            "no folded head for {!r}: {!r}".format(folder, sorted(heads)))
        expanded = heads[folder].get("aria-expanded")
        assert expanded == "false", (
            "{!r} must open folded: aria-expanded={!r}".format(folder, expanded))

    count_result = _run(payload, "out.count = cd.count();")
    _fail_if_unbuilt(count_result)
    assert count_result["count"] == expected_total, (
        "count() must report every listed row regardless of fold state: "
        "{!r} vs the payload's own {!r}".format(count_result["count"], expected_total))


# ===========================================================================
# 2. opening a folder reveals its subfolders then its own files' classes;
#    fully opened, every listed class appears exactly once, no record does
# ===========================================================================

def test_opening_a_folder_shows_its_subfolders_then_its_own_classes_each_named_by_its_file(payload):
    """pkg opens into its own subfolder (pkg/sub) and its own files'
    classes; fully opening every folder in the tree lists every non-record
    row exactly once and nothing else."""
    entries = _non_record_entries(payload)
    pkg_own = {row["name"] for unit, row in entries if unit.startswith("pkg/") and "/" not in unit[4:]}
    assert {"Shape", "Circle", "Square", "Point", "Path"} <= pkg_own  # premise
    assert ("pkg/sub/deep.py", "Deep") in [(unit, row["name"]) for unit, row in entries]  # premise

    body = (
        'clickOn("cdfold|pkg");'
        'clickOn("cdfold|pkg/sub");'
        'clickOn("cdfold|lib/only");'
        'clickOn("cdfold|odd&dir");'
        'clickOn("cdfold|web");'
        "out.html = container.innerHTML;"
    )
    result = _run(payload, body)
    _fail_if_unbuilt(result)
    html_doc = result["html"]

    heads = _fold_heads(html_doc)
    assert "pkg/sub" in heads, (
        "pkg's own subfolder must be listed once pkg is open: {!r}".format(sorted(heads)))

    # subfolders come first within a level: pkg/sub's own fold head must be
    # positioned before every one of pkg's own class rows, never after
    pkg_sub_at = next((start for attrs, start, end in _elements(html_doc, "cd-fold")
                       if attrs.get("data-cd-dir") == "pkg/sub"), None)
    assert pkg_sub_at is not None, "pkg/sub's own fold head must exist"
    pkg_row_positions = [match.start() for match in re.finditer(r"<tr\b[^>]*>", html_doc)
                        if "cd-row" in _classes(match.group(0))
                        and _attrs(match.group(0)).get("data-cd-dir") == "pkg"]
    assert pkg_row_positions, "premise: pkg's own level must list at least one class row"
    assert all(pkg_sub_at < position for position in pkg_row_positions), (
        "pkg/sub's own fold head must be positioned before every one of "
        "pkg's own class rows: head at {!r}, rows at {!r}"
        .format(pkg_sub_at, pkg_row_positions))

    found = [_row_identity(attrs, row_html) for attrs, row_html in _class_rows(html_doc)]
    expected = [(unit, row["def_line"], row["name"]) for unit, row in entries]
    # a Counter, not a set: two different entries sharing a (unit, line,
    # name) by accident is not this pin's concern, but a row DUPLICATED or
    # DROPPED must be caught even where its identity collides with another
    found_counts, expected_counts = Counter(found), Counter(expected)
    assert found_counts == expected_counts, (
        "fully opened, every listed class must appear exactly once: missing "
        "{!r}, extra {!r}".format(
            list((expected_counts - found_counts).elements()),
            list((found_counts - expected_counts).elements())))
    assert "{" not in "".join(name for _, _, name in found), "a record was listed as a class"


# ===========================================================================
# 3. a folder with only one subfolder and no class of its own compacts
# ===========================================================================

def test_a_folder_holding_only_one_subfolder_reads_as_one_head(payload):
    """lib has no class in its own files and holds only the subfolder
    "only" -- the two merge into the single head "lib/only" rather than
    two nested folds."""
    entries = _non_record_entries(payload)
    assert ("lib/only/one.py", "Solo") in [(unit, row["name"]) for unit, row in entries]  # premise

    result = _index(payload)
    _fail_if_unbuilt(result)
    heads = _fold_heads(result["html"])
    assert "lib/only" in heads, "the compacted head 'lib/only' must exist: {!r}".format(sorted(heads))
    assert "lib" not in heads, (
        "'lib' must not appear as its own, separate head once compacted: {!r}".format(sorted(heads)))
    assert heads["lib/only"].get("data-cd-count") == "1", (
        "the compacted head must count the one class beneath it: {!r}".format(heads["lib/only"]))

    opened = _run(payload, 'clickOn("cdfold|lib/only"); out.html = container.innerHTML;')
    _fail_if_unbuilt(opened)
    assert "Solo" in _text(opened["html"]), (
        "opening the compacted head must show Solo: {!r}".format(opened["html"][:600]))


# ===========================================================================
# 4. within a level, classes rank by resolved relations, most first
# ===========================================================================

def test_within_a_level_classes_rank_by_resolved_relations_most_first(payload):
    """Every related row among pkg's own files -- twenty-nine of them:
    stress.py's own thirteen related classes and the other files'
    sixteen -- ranks by its resolved total, most first, ties broken by
    name, then file, then definition line: the whole sequence, computed
    from the real scan rather than hand-picked, not just a few names
    from the top."""
    totals = _relation_totals(payload)
    pkg_related = [
        (unit, row) for unit, row in _non_record_entries(payload)
        if unit.startswith("pkg/") and "/" not in unit[4:]
        and totals[(unit, row["def_line"], row["name"])]]
    assert len(pkg_related) == 29, sorted(row["name"] for _, row in pkg_related)  # premise

    expected_order = sorted(
        pkg_related,
        key=lambda item: (-totals[(item[0], item[1]["def_line"], item[1]["name"])],
                          item[1]["name"], item[0], item[1]["def_line"]))
    expected_names = [row["name"] for _, row in expected_order]
    expected_totals = [str(totals[(unit, row["def_line"], row["name"])])
                       for unit, row in expected_order]

    result = _run(payload, 'clickOn("cdfold|pkg"); out.html = container.innerHTML;')
    _fail_if_unbuilt(result)
    names, totals_seen = [], []
    for attrs, row_html in _class_rows(result["html"]):
        if attrs.get("data-cd-dir") != "pkg" or "data-cd-total" not in attrs:
            continue
        names.append(_cell_text(row_html, "cd-name"))
        totals_seen.append(attrs["data-cd-total"])
    assert names == expected_names, (
        "pkg's own related rows must rank by resolved total, most first, "
        "ties by name/file/line: expected {!r}, got {!r}".format(expected_names, names))
    assert totals_seen == expected_totals, (
        "each related row must carry its own resolved total: expected {!r}, "
        "got {!r}".format(expected_totals, totals_seen))


# ===========================================================================
# 5. each level states its no-relation count once, no zero cells; the index
#    states the measured-none and TypeScript sentences once each; a
#    TypeScript class is never counted among the none
# ===========================================================================

def test_each_level_counts_its_unrelated_once_and_the_index_states_the_two_sentences_once(payload):
    """pkg's own quiet rows (the decoys, Lonely) are three, and lib/only's
    and odd&dir's are one each, each stated once under its own level's
    head with no numeric cells; web's two TypeScript/JavaScript rows
    (Widget, Clickable) are counted under their own level's head and
    never carry a numeric cell either; across the whole tree, the index
    top states the measured-none and TypeScript sentences once each, with
    the real counts. Both rows named Twin are named ambiguously by
    Holder's own field (test_a_row_named_ambiguously_by_anothers_field_is_
    never_called_quiet covers their own head and markup) and are excluded
    here, never double-counted as quiet. The positive companion: a
    related row's own four count cells (built on, built on it, holds,
    held by) sum to its own data-cd-total. Every row checked is
    identified by its own folder plus its own file (never by its visible
    name), since a decoy shares a name with the real class it decoys."""
    totals = _relation_totals(payload)
    ambiguous = _named_ambiguously(payload)
    quiet = [key for key, total in totals.items() if total == 0 and key not in ambiguous]
    unmeasured = [key for key, total in totals.items() if total is None]
    pkg_quiet = [key for key in quiet if key[0] in
                ("pkg/other.py", "pkg/dup.py", "pkg/lonely.py")]
    lib_quiet = [key for key in quiet if key[0] == "lib/only/one.py"]
    odd_quiet = [key for key in quiet if key[0] == "odd&dir/amp.py"]
    # premise: the fixture's own arithmetic, read off the real scan rather than assumed
    assert len(quiet) == 5, sorted(quiet)
    assert len(unmeasured) == 2, sorted(unmeasured)
    assert {name for _, _, name in unmeasured} == {"Widget", "Clickable"}
    assert len(pkg_quiet) == 3, sorted(pkg_quiet)
    assert len(lib_quiet) == 1, sorted(lib_quiet)
    assert len(odd_quiet) == 1, sorted(odd_quiet)
    assert len(ambiguous) == 2, sorted(ambiguous)  # premise: both Twin rows, named ambiguously

    result = _run(payload, 'clickOn("cdfold|pkg"); clickOn("cdfold|lib/only"); '
                 'clickOn("cdfold|odd&dir"); clickOn("cdfold|web"); '
                 "out.html = container.innerHTML;")
    _fail_if_unbuilt(result)
    html_doc = result["html"]
    text = _text(html_doc)
    assert text.count("5 have no recorded inheritance or holds with another scanned "
                      "class — measured by the scan, not assumed.") == 1, (
        "the index top must state the measured-none sentence once, with the real "
        "count, both Twin rows excluded: {!r}".format(text[:600]))
    assert text.count("2 TypeScript and JavaScript classes are not counted among "
                      "them: their inheritance is not resolved yet.") == 1, (
        "the index top must state the TypeScript sentence once, with the real "
        "count: {!r}".format(text[:600]))
    assert text.count("No recorded relations · 3") == 1, (
        "pkg's own level must state its no-relation count once: {!r}".format(text[:600]))
    # lib/only's level and odd&dir's level each hold one quiet class, each said once
    assert text.count("No recorded relations · 1") == 2, (
        "lib/only's and odd&dir's own levels must each state their no-relation count "
        "once: {!r}".format(text[:600]))
    assert text.count("Not resolved yet · 2") == 1, (
        "web's own level must state its unresolved count once: {!r}".format(text[:600]))

    quiet_or_unmeasured = set(quiet) | set(unmeasured)
    checked = set()
    related_checked = 0
    for attrs, row_html in _class_rows(html_doc):
        identity = _row_identity(attrs, row_html)
        if identity in ambiguous:
            continue  # the ambiguous-name pin covers these rows' own head and markup
        if identity in quiet_or_unmeasured:
            checked.add(identity)
            assert "data-cd-total" not in attrs, (
                "{!r}'s own row must carry no data-cd-total: {!r}".format(identity, row_html))
            assert not _elements(row_html, "cd-num", tag="td"), (
                "{!r}'s own row must carry no numeric cell: {!r}".format(identity, row_html))
            continue
        total = totals.get(identity)
        if not total:
            continue
        cell_texts = _cell_texts(row_html, "cd-num")
        assert len(cell_texts) == 4, (
            "a related row must carry exactly four count cells (built on, "
            "built on it, holds, held by): {!r} has {!r}: {!r}"
            .format(identity, len(cell_texts), row_html))
        # a count cell reads its number, a measured zero included, never a dash or a blank
        assert all(value.isdigit() for value in cell_texts), (
            "every count cell must read its number: {!r} has {!r}".format(identity, cell_texts))
        assert sum(int(value) for value in cell_texts) == total, (
            "a related row's four count cells must sum to its own "
            "data-cd-total: {!r} cells {!r} vs total {!r}"
            .format(identity, cell_texts, total))
        related_checked += 1
    assert checked == quiet_or_unmeasured, (
        "every quiet and unresolved row must be checked, identified by "
        "folder and file rather than name: missing {!r}"
        .format(quiet_or_unmeasured - checked))
    assert related_checked, "premise: at least one related row rendered to check the positive companion"


# ===========================================================================
# 6. returning to the index keeps the folders the reader opened
# ===========================================================================

def test_returning_to_the_index_keeps_the_folders_the_reader_opened(payload):
    """Opening pkg, then a class's diagram, then returning to the index --
    either through the "Design" crumb (cdhome|) or through home(), the
    call the rail's own view switch makes -- must show pkg still open,
    with no second click either way."""
    circle = _row(payload, "pkg/shapes.py", "Circle")
    body = (
        'clickOn("cdfold|pkg");'
        "var opened = container.innerHTML;"
        "cd.openClass(%s, %d, %s);"
        'clickOn("cdhome|");'
        "out.openedPkg = opened.indexOf('Circle') >= 0;"
        "out.afterCrumb = container.innerHTML;"
        "cd.openClass(%s, %d, %s);"
        "cd.home();"
        "out.afterHome = container.innerHTML;"
    ) % (json.dumps(circle["unit"]), circle["def_line"], json.dumps(circle["name"]),
         json.dumps(circle["unit"]), circle["def_line"], json.dumps(circle["name"]))
    result = _run(payload, body)
    _fail_if_unbuilt(result)
    assert result["openedPkg"], "premise: opening pkg's fold must have shown Circle"
    assert "Circle" in _text(result["afterCrumb"]), (
        "returning to the index through the \"Design\" crumb must keep pkg "
        "open, with no further click: {!r}".format(result["afterCrumb"][:600]))
    assert "Circle" in _text(result["afterHome"]), (
        "returning to the index through home() -- the call the rail's own "
        "view switch makes -- must keep pkg open too: "
        "{!r}".format(result["afterHome"][:600]))


# ===========================================================================
# 7. a class opens into its four sides: bases above, subclasses below,
#    held classes right, holders left
# ===========================================================================

def test_a_class_opens_into_its_four_sides(payload):
    """Every one of these deliberately small neighbourhoods is drawn
    whole, with nothing capped: Shape's three subclasses all sit below it,
    and Point's three holders all sit left of it -- not merely whichever
    of them the layout happened to keep."""
    circle = _row(payload, "pkg/shapes.py", "Circle")
    shape = _row(payload, "pkg/shapes.py", "Shape")
    point = _row(payload, "pkg/geo.py", "Point")
    settings = _row(payload, "app.py", "Settings")
    square = _row(payload, "pkg/shapes.py", "Square")
    deep = _row(payload, "pkg/sub/deep.py", "Deep")
    path = _row(payload, "pkg/geo.py", "Path")
    assert point["unit"] == "pkg/geo.py" and settings.get("holds")  # premise
    assert len(shape["subclasses"]) == 3  # premise: Circle, Square, Deep
    assert any(h["class"] == "Point" for h in path["holds"])  # premise

    result = _diagram(payload, circle)
    _fail_if_unbuilt(result)
    boxes = _boxes(result["html"])
    assert boxes[_key(shape)]["y"] < boxes[_key(circle)]["y"], "a base must be drawn above"
    assert boxes[_key(point)]["x"] > boxes[_key(circle)]["x"], "a held class must be drawn right"

    result = _diagram(payload, shape)
    _fail_if_unbuilt(result)
    boxes = _boxes(result["html"])
    for subclass_row in (circle, square, deep):
        key = _key(subclass_row)
        assert key in boxes, (
            "{!r} must be one of Shape's three drawn subclasses: {!r}"
            .format(subclass_row["name"], sorted(boxes)))
        assert boxes[key]["y"] > boxes[_key(shape)]["y"], (
            "a drawn subclass must sit below its base: {!r}".format(subclass_row["name"]))

    result = _diagram(payload, point)
    _fail_if_unbuilt(result)
    boxes = _boxes(result["html"])
    for holder_row in (circle, path, settings):
        key = _key(holder_row)
        assert key in boxes, (
            "{!r} must be one of Point's three drawn holders: {!r}"
            .format(holder_row["name"], sorted(boxes)))
        assert boxes[key]["x"] < boxes[_key(point)]["x"], (
            "a drawn holder must sit left of what it holds: {!r}".format(holder_row["name"]))


# ===========================================================================
# 8. a chain of bases climbs to its root
# ===========================================================================

def test_a_chain_of_bases_climbs_to_its_root(payload):
    """Grand <- Parent <- Child: every resolved base in the chain is drawn,
    each one level above the child built on it."""
    grand = _row(payload, "pkg/chain.py", "Grand")
    parent = _row(payload, "pkg/chain.py", "Parent")
    child = _row(payload, "pkg/chain.py", "Child")
    assert [b["name"] for b in parent["bases_resolved"]] == ["Grand"]  # premise
    assert [b["name"] for b in child["bases_resolved"]] == ["Parent"]  # premise

    result = _diagram(payload, child)
    _fail_if_unbuilt(result)
    boxes = _boxes(result["html"])
    assert boxes[_key(grand)]["y"] < boxes[_key(parent)]["y"] < boxes[_key(child)]["y"], (
        "each base must sit one level above the child built on it")
    assert sorted(_edges(result["html"], "isa")) == sorted(
        [(_key(child), _key(parent)), (_key(parent), _key(grand))]), (
        "the chain's own two isa edges must both be drawn")


# ===========================================================================
# 9. a holds arrow is labelled with its field and 1 or *
# ===========================================================================

def test_a_holds_arrow_is_labelled_with_its_field_and_multiplicity(payload):
    """A single-valued field draws "<field> 1"; a list-valued field draws
    "<field> *"."""
    circle = _row(payload, "pkg/shapes.py", "Circle")
    path = _row(payload, "pkg/geo.py", "Path")
    assert any(h["field"] == "centre" and not h.get("many") for h in circle["holds"])  # premise
    assert any(h["field"] == "points" and h.get("many") for h in path["holds"])  # premise

    result = _diagram(payload, circle)
    _fail_if_unbuilt(result)
    assert _labels(result["html"]) == ["centre 1"], result["html"][:600]

    result = _diagram(payload, path)
    _fail_if_unbuilt(result)
    assert _labels(result["html"]) == ["points *"], result["html"][:600]


# ===========================================================================
# 10. an arrow joins two boxes only through a resolved identity; an
#     ambiguous holds target draws none and says so
# ===========================================================================

def test_an_arrow_is_drawn_only_through_a_resolved_identity(payload):
    """Circle's base and held class are the real Shape and Point, never the
    decoys of the same name in pkg/other.py; Holder's field holds Twin, a
    name two rows in pkg/dup.py answer to, so no holds arrow is drawn and
    the diagram says why."""
    circle = _row(payload, "pkg/shapes.py", "Circle")
    shape = _row(payload, "pkg/shapes.py", "Shape")
    point = _row(payload, "pkg/geo.py", "Point")
    decoy_shape = _row(payload, "pkg/other.py", "Shape")
    decoy_point = _row(payload, "pkg/other.py", "Point")
    holder = _row(payload, "pkg/dup.py", "Holder")
    assert _key(decoy_shape) != _key(shape) and _key(decoy_point) != _key(point)  # premise
    twin_rows = [o for o in _node(payload, "pkg/dup.py")["objects"] if o["name"] == "Twin"]
    assert len(twin_rows) == 2  # premise: an ambiguous target

    result = _diagram(payload, circle)
    _fail_if_unbuilt(result)
    assert _edges(result["html"], "isa") == [(_key(circle), _key(shape))], result["html"][:600]
    assert _edges(result["html"], "holds") == [(_key(circle), _key(point))], result["html"][:600]
    assert _key(decoy_shape) not in _boxes(result["html"]), "a decoy box was drawn"

    result = _diagram(payload, holder)
    _fail_if_unbuilt(result)
    assert _edges(result["html"], "holds") == [], (
        "an ambiguous holds target must draw no arrow: {!r}".format(result["html"][:600]))
    text = _text(result["html"])
    # the note's own sentence, not Holder's own card ("twins list[Twin]"
    # is a field row, not an explanation): both the field and the class it
    # names must sit together in the ONE sentence saying why no arrow was drawn
    placed_sentences = [s for s in re.split(r"(?<=[.!?])\s+", text) if "could not be placed" in s]
    assert placed_sentences, (
        "the diagram must say why no arrow was drawn: {!r}".format(text[:600]))
    assert any("twins" in s and "Twin" in s for s in placed_sentences), (
        "the note saying why no arrow was drawn must name both the field "
        "(\"twins\") and the class (\"Twin\") in its own sentence: {!r}"
        .format(placed_sentences))


# ===========================================================================
# 11. a TypeScript class shows its bases and interfaces as written, draws
#     no inheritance arrow, and its sentence speaks of inheritance only
# ===========================================================================

def test_a_typescript_class_shows_its_bases_as_written_and_draws_no_inheritance_arrow(payload):
    """Widget's written base carries its generic argument whole, and its
    own card -- inside the canvas, drawn by ObjectCard the same way it
    draws any unmeasured row's bases and interfaces -- states it and its
    interface, as written; no isa or holds arrow is drawn for it; its
    sentence is the one that never says it is drawn alone, never claims
    none, and never claims it has no subclass."""
    widget = _row(payload, "web/widget.ts", "Widget")
    assert widget["bases"] == ["Base<Map<string, number>>"]  # premise
    assert "bases_resolved" not in widget  # premise: TypeScript relations are not measured
    assert widget.get("implements") == ["Clickable"]  # premise

    result = _diagram(payload, widget)
    _fail_if_unbuilt(result)
    text = _text(result["html"])
    assert ("Inheritance is not resolved for TypeScript and JavaScript yet, and "
            "neither is what this class's own fields hold; what it is built on "
            "is shown on its card as written.") in text, text[:800]
    assert "drawn alone" not in text, "the sentence must never say the class is drawn alone"
    assert "no recorded inheritance" not in text, "a TypeScript class must never claim none"
    assert "no subclass" not in text.lower(), "a TypeScript class must never claim it has no subclass"
    assert _edges(result["html"], "isa") == [] and _edges(result["html"], "holds") == []

    canvas_text = _text(_canvas(result["html"]))
    assert "built on Base<Map<string, number>>" in canvas_text, (
        "Widget's own card must name its written, generic base: "
        "{!r}".format(canvas_text[:800]))
    assert "implements Clickable" in canvas_text, (
        "Widget's own card must name what it implements: "
        "{!r}".format(canvas_text[:800]))


# ===========================================================================
# 12. a Python field holding a TypeScript class draws its holds arrow; the
#     TypeScript box's own sentence stays true beside it
# ===========================================================================

def test_a_python_field_holding_a_typescript_class_draws_its_holds_arrow(payload):
    """The engine resolves `holds` against Python classes only (measured,
    objects.py's _annotation_holds), so this pin hand-injects one holds row
    into a COPY of the payload -- a Python field typed at a TypeScript
    class is a real, if rare, shape the measured engine never produces on
    its own -- and checks the diagram still draws it, and that Widget's own
    sentence, opened on its own, is unaffected by being held."""
    settings = _row(payload, "app.py", "Settings")
    widget = _row(payload, "web/widget.ts", "Widget")
    assert any(h["field"] == "origin" for h in settings["holds"])  # premise

    injected = copy.deepcopy(payload)
    injected_settings = _row(injected, "app.py", "Settings")
    injected_settings["holds"].append(
        {"field": "widget", "class": "Widget", "unit": "web/widget.ts", "many": False})

    result = _diagram(injected, injected_settings)
    _fail_if_unbuilt(result)
    assert (_key(injected_settings), _key(widget)) in _edges(result["html"], "holds"), (
        "a Python field typed at a TypeScript class must still draw its holds "
        "arrow, landing on the TypeScript box: {!r}".format(result["html"][:800]))
    assert "widget 1" in _labels(result["html"]), _labels(result["html"])

    widget_result = _diagram(injected, widget)
    _fail_if_unbuilt(widget_result)
    assert ("Inheritance is not resolved for TypeScript and JavaScript yet"
            in _text(widget_result["html"])), (
        "Widget's own sentence must stay true even though a Python field holds "
        "it: {!r}".format(widget_result["html"][:800]))
    # the same relation, seen from Widget's own side: Settings must be
    # drawn too, as a holder, left of the class it holds
    widget_boxes = _boxes(widget_result["html"])
    assert _key(injected_settings) in widget_boxes, (
        "Settings must be drawn as one of Widget's own holders: "
        "{!r}".format(sorted(widget_boxes)))
    assert widget_boxes[_key(injected_settings)]["x"] < widget_boxes[_key(widget)]["x"], (
        "Settings must sit left of Widget, the class it holds")
    assert (_key(injected_settings), _key(widget)) in _edges(widget_result["html"], "holds"), (
        "Widget's own diagram must also draw the holds edge from Settings")
    assert "widget 1" in _labels(widget_result["html"]), (
        "Widget's own diagram must also carry the holds arrow's own label")


# ===========================================================================
# 13. a Python class with no relations says so
# ===========================================================================

def test_a_python_class_with_no_relations_says_so(payload):
    """Lonely's relations were measured and are empty -- stated as
    measured, never as a silent absence; Circle, a related class, must
    never say the same thing about itself."""
    lonely = _row(payload, "pkg/lonely.py", "Lonely")
    circle = _row(payload, "pkg/shapes.py", "Circle")
    assert lonely.get("bases_resolved", []) == [] and lonely.get("holds", []) == []  # premise
    assert "bases_resolved" in lonely  # premise: Python relations are measured, even to zero
    assert circle.get("bases_resolved")  # premise: Circle is related

    result = _diagram(payload, lonely)
    _fail_if_unbuilt(result)
    assert ("no recorded inheritance or holds" in _text(result["html"])), result["html"][:600]

    circle_result = _diagram(payload, circle)
    _fail_if_unbuilt(circle_result)
    assert "no recorded inheritance or holds" not in _text(circle_result["html"]), (
        "a related class must never say it has no recorded relations: "
        "{!r}".format(circle_result["html"][:600]))


# ===========================================================================
# 14. every box is ObjectCard's own card, byte-for-byte; nothing else
#     draws a card
# ===========================================================================

def test_every_box_is_byte_for_byte_objectcards_own_draw(payload):
    """Each drawn box's own markup must equal ObjectCard.draw(ObjectCard.
    measure(row, cd.cardWidth, true), at) where `at` is read off that same
    box's own x, y, class and attributes -- never a second renderer's
    markup wearing the same class."""
    circle = _row(payload, "pkg/shapes.py", "Circle")
    shape = _row(payload, "pkg/shapes.py", "Shape")
    point = _row(payload, "pkg/geo.py", "Point")
    expected_rows = {_key(circle): circle, _key(shape): shape, _key(point): point}

    result = _diagram(payload, circle)
    _fail_if_unbuilt(result)
    html_doc = result["html"]
    boxes = _boxes(html_doc)
    assert set(boxes) == set(expected_rows), (
        "Circle's own neighbourhood must draw exactly Circle, Shape and Point: "
        "{!r}".format(sorted(boxes)))

    width_result = _run(payload, "out.width = cd.cardWidth;")
    _fail_if_unbuilt(width_result)
    card_width = width_result["width"]

    # premise: a capped and a full card must actually draw DIFFERENTLY for
    # at least one box in this neighbourhood, or the byte-for-byte check
    # below could pass by coincidence against the wrong one of the two.
    # Shape declares one method and no fields: a capped card counts it
    # ("1 method"), a full one lists its own signature, so the two draws
    # differ on this row without needing any row's fields to differ too
    discriminator_probe = (
        "out.cappedVsFull = (function () {"
        "  var capped = ObjectCard.draw(ObjectCard.measure(%s, %d, true), {x: 0, y: 0});"
        "  var full = ObjectCard.draw(ObjectCard.measure(%s, %d, false), {x: 0, y: 0});"
        "  return capped !== full;"
        "})();"
    ) % (json.dumps(shape), card_width, json.dumps(shape), card_width)
    discriminator = _run(payload, discriminator_probe)
    _fail_if_unbuilt(discriminator)
    assert discriminator["cappedVsFull"], (
        "premise: Shape's own card must draw differently capped vs full -- "
        "it declares one method, counted when capped and listed in full -- "
        "or this pin's byte-for-byte check cannot tell a capped card from a "
        "full one: {!r}".format(discriminator))

    for key, row in expected_rows.items():
        slice_markup = _box_slice(html_doc, key)
        open_tag = re.match(r"<g\b[^>]*>", slice_markup).group(0)
        ordered_attrs = [(name, html.unescape(value))
                         for name, value in _TAG_ATTR_RE.findall(open_tag) if name != "class"]
        # the tag's OWN class order, never a set's arbitrary one: draw()
        # writes "oc-card" (+ " oc-record") then at.cls verbatim, so cls
        # must be the tag's own tail, in the order it was written
        class_attr = next(value for name, value in _TAG_ATTR_RE.findall(open_tag) if name == "class")
        class_tokens = [token for token in class_attr.split() if token not in ("oc-card", "oc-record")]
        box = boxes[key]
        probe = (
            "out.row_%s = (function () {"
            "  var card = ObjectCard.measure(%s, %d, true, {delta: true});"
            "  return ObjectCard.draw(card, {x: %s, y: %s, cls: %s, attrs: %s});"
            "})();"
        ) % (re.sub(r"\W", "_", key), json.dumps(row), card_width, json.dumps(box["x"]),
             json.dumps(box["y"]), json.dumps(" ".join(class_tokens)),
             json.dumps(dict(ordered_attrs)))
        regenerated = _run(payload, probe)
        _fail_if_unbuilt(regenerated)
        assert regenerated["row_" + re.sub(r"\W", "_", key)] == slice_markup, (
            "the drawn box for {!r} does not match ObjectCard.draw's own output "
            "for the same card and the same at: diagram drew {!r}, ObjectCard "
            "draws {!r}".format(key, slice_markup, regenerated))

    assert len(boxes) == len(expected_rows), "the drawing's own box count must equal its card count"
    canvas_minus_boxes = _canvas(html_doc)
    for key in boxes:
        canvas_minus_boxes = canvas_minus_boxes.replace(_box_slice(html_doc, key), "")
    assert "oc-card" not in canvas_minus_boxes, (
        "nothing outside the boxes already accounted for may carry an oc-card "
        "class: {!r}".format(canvas_minus_boxes[:800]))


# ===========================================================================
# 15. a neighbourhood too large draws the nearest ring and counts the rest
# ===========================================================================

def test_a_neighbourhood_too_large_draws_the_nearest_ring_and_counts_the_rest(payload):
    """Base has six resolved subclasses -- more than any reasonable row
    holds -- so the diagram draws some of them and counts the remainder,
    never dropping one silently: drawn + counted must equal six."""
    base = _row(payload, "pkg/family.py", "Base")
    assert len(base["subclasses"]) == 6  # premise

    result = _diagram(payload, base)
    _fail_if_unbuilt(result)
    drawn = len(_edges(result["html"], "isa"))
    assert 0 < drawn < 6, (
        "a too-large neighbourhood must draw fewer than all six, never zero: "
        "drew {!r}".format(drawn))
    # the count of subclasses left undrawn, never a card's own "+N more fields"
    match = re.search(r"\+(\d+) more subclass", _text(result["html"]))
    assert match, "the diagram must count what it does not draw: {!r}".format(
        result["html"][:800])
    assert drawn + int(match.group(1)) == 6, (
        "drawn plus counted must account for every one of the six subclasses: "
        "drew {!r}, counted {!r}".format(drawn, match.group(1)))


# ===========================================================================
# 16. clicking a box re-centres the diagram; a box's file link opens its
#     Library page
# ===========================================================================

def test_clicking_a_box_recentres_and_its_file_link_opens_its_library_page(payload):
    """A neighbour's own box re-centres the diagram on it; that box's own
    file link carries the SAME index as its cdopen control (the contract's
    own rule), so once the control is read by name the link needs no
    separate discovery in the markup."""
    circle = _row(payload, "pkg/shapes.py", "Circle")
    point = _row(payload, "pkg/geo.py", "Point")

    first = _diagram(payload, circle)
    _fail_if_unbuilt(first)
    point_box = _box_slice(first["html"], _key(point))
    open_tag = re.match(r"<g\b[^>]*>", point_box).group(0)
    open_control = _attrs(open_tag).get("data-lb")
    assert open_control and open_control.startswith("cdopen|"), (
        "a non-centred box must carry its own cdopen control, read by name: "
        "{!r}".format(open_tag))
    link_control = "cdlib|" + open_control.split("|", 1)[1]

    body = (
        "cd.openClass(%s, %d, %s);"
        "clickOn(%s);"
        "out.html = container.innerHTML;"
        "var opened = [];"
        "cd.onOpenLibrary = function (id) { opened.push(id); };"
        "clickOn(%s);"
        "out.opened = opened;"
    ) % (json.dumps(circle["unit"]), circle["def_line"], json.dumps(circle["name"]),
         json.dumps(open_control), json.dumps(link_control))
    result = _run(payload, body)
    _fail_if_unbuilt(result)
    recentred = _boxes(result["html"])
    assert recentred.get(_key(point), {}).get("focus"), (
        "clicking Point's own box must re-centre the diagram on Point: "
        "{!r}".format(sorted(key for key, box in recentred.items() if box["focus"])))
    assert link_control in _controls(result["html"]), (
        "the re-centred drawing must carry Point's own file link {!r}".format(link_control))
    assert result["opened"] == ["pkg/geo.py"], (
        "the box's own file link (cdlib| at the same index as its cdopen "
        "control) must hand its own file id to onOpenLibrary: "
        "{!r}".format(result["opened"]))


# ===========================================================================
# 17. Enter and Space run a focused control the way a click runs it
# ===========================================================================

def test_enter_and_space_run_a_focused_control(payload):
    """A fold head, a class row, a box and a file link each answer Enter
    and Space the same way they answer a click. The contract puts the
    view's own click and keydown listeners on its own container, never on
    the document, which is why the stub pane alone is enough to drive
    both. Every control's own data-lb value is read by name, in Python,
    from the element it belongs to -- never found by scanning nearby text
    or assumed from attribute order, since neither the entries array's own
    order nor a tag's own attribute order is this pin's to assume."""
    circle = _row(payload, "pkg/shapes.py", "Circle")
    point = _row(payload, "pkg/geo.py", "Point")

    folded = _run(payload, 'keyOn("Enter", "cdfold|pkg"); out.html = container.innerHTML;')
    _fail_if_unbuilt(folded)
    assert "Circle" in _text(folded["html"]), (
        "Enter on a fold head's own control must open it, the way a click does")

    row_control = next(
        (attrs.get("data-lb") for attrs, row_html in _class_rows(folded["html"])
         if _cell_text(row_html, "cd-name") == "Circle"), None)
    assert row_control and row_control.startswith("cdopen|"), (
        "Circle's own row must carry its own cdopen control, read by name")

    by_space = _run(payload, 'keyOn("Enter", "cdfold|pkg"); keyOn(" ", %s); '
                    "out.html = container.innerHTML;" % json.dumps(row_control))
    _fail_if_unbuilt(by_space)
    assert _boxes(by_space["html"]).get(_key(circle), {}).get("focus"), (
        "Space on a class row's own control must open its diagram, the way "
        "a click does: {!r}".format(sorted(_boxes(by_space["html"]))))

    diagram = _diagram(payload, circle)
    _fail_if_unbuilt(diagram)
    point_box = _box_slice(diagram["html"], _key(point))
    box_control = _attrs(re.match(r"<g\b[^>]*>", point_box).group(0)).get("data-lb")
    assert box_control and box_control.startswith("cdopen|"), (
        "a non-centred box must carry its own cdopen control, read by name")
    link_control = "cdlib|" + box_control.split("|", 1)[1]

    body = (
        "cd.openClass(%s, %d, %s);"
        "keyOn(\"Enter\", %s);"
        "out.html = container.innerHTML;"
        "cd.onOpenLibrary = function (id) { out.opened = id; };"
        "keyOn(\" \", %s);"
    ) % (json.dumps(circle["unit"]), circle["def_line"], json.dumps(circle["name"]),
         json.dumps(box_control), json.dumps(link_control))
    result = _run(payload, body)
    _fail_if_unbuilt(result)
    recentred = _boxes(result["html"])
    assert recentred.get(_key(point), {}).get("focus"), (
        "Enter on a neighbour's own box must re-centre the diagram on it, "
        "the way a click does: {!r}"
        .format(sorted(key for key, box in recentred.items() if box["focus"])))
    assert link_control in _controls(result["html"]), (
        "the re-centred drawing must carry Point's own file link {!r}".format(link_control))
    assert result.get("opened") == "pkg/geo.py", (
        "Space on a file link's own control (cdlib| at the box's own index) "
        "must open its file, the way a click does: {!r}".format(result.get("opened")))


# ===========================================================================
# 18. no two boxes overlap; the drawing stays in frame
# ===========================================================================

def test_no_two_boxes_overlap_and_the_whole_drawing_stays_in_frame(payload):
    """The canvas carries its own drawn size as real width/height, never a
    percentage, with no inline or stylesheet min-width floor and no
    horizontal scroll; no two drawn boxes' rectangles overlap; every box
    sits inside the canvas's own viewBox."""
    css = omniscient_next.css_text()
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    canvas_bodies = re.findall(r"\.cd-canvas(?![\w-])[^{]*\{([^}]*)\}", css)
    wrap_bodies = re.findall(r"\.cd-canvas-wrap(?![\w-])[^{]*\{([^}]*)\}", css)
    if not canvas_bodies:
        pytest.fail("no .cd-canvas rule in the stylesheet")
    assert wrap_bodies, "no .cd-canvas-wrap rule in the stylesheet"
    assert any(re.search(r"max-width\s*:\s*100%", body) and
               re.search(r"height\s*:\s*auto\b", body) for body in canvas_bodies), (
        "no .cd-canvas rule shrinks to its column (max-width:100% and "
        "height:auto): {!r}".format(canvas_bodies))
    for body in canvas_bodies + wrap_bodies:
        assert "min-width" not in body, ".cd-canvas/.cd-canvas-wrap must carry no min-width floor"
        assert not re.search(r"overflow(-x)?\s*:\s*(auto|scroll)", body), (
            ".cd-canvas/.cd-canvas-wrap must not scroll horizontally")

    circle = _row(payload, "pkg/shapes.py", "Circle")
    result = _diagram(payload, circle)
    _fail_if_unbuilt(result)
    html_doc = result["html"]
    canvas_tag = re.search(r'<svg\b[^>]*\bclass="[^"]*\bcd-canvas\b[^"]*"[^>]*>', html_doc)
    assert canvas_tag, "no <svg class=\"cd-canvas\"...> found: {!r}".format(html_doc[:600])
    canvas_attrs = _attrs(canvas_tag.group(0))
    view_box = canvas_attrs.get("viewBox", "")
    match = re.match(r"0 0 ([\d.]+) ([\d.]+)$", view_box)
    assert match, "the canvas carries no viewBox: {!r}".format(canvas_attrs)
    width, height = float(match.group(1)), float(match.group(2))
    assert canvas_attrs.get("width") == match.group(1), "the canvas width must equal its viewBox width"
    assert canvas_attrs.get("height") == match.group(2), "the canvas height must equal its viewBox height"
    assert "min-width" not in canvas_tag.group(0), "the canvas must carry no inline min-width floor"

    boxes = _boxes(html_doc)
    assert len(boxes) >= 2, "premise: at least two boxes to check for overlap"
    keys = list(boxes)
    for first in range(len(keys)):
        for second in range(first + 1, len(keys)):
            a, b = boxes[keys[first]], boxes[keys[second]]
            overlap = not (a["x"] + a["w"] <= b["x"] or b["x"] + b["w"] <= a["x"] or
                          a["y"] + a["h"] <= b["y"] or b["y"] + b["h"] <= a["y"])
            assert not overlap, "{!r} and {!r} overlap: {!r} / {!r}".format(
                keys[first], keys[second], a, b)
    for key, box in boxes.items():
        assert -0.01 <= box["x"] and box["x"] + box["w"] <= width + 0.01, (
            "{!r} falls outside the canvas's own width: {!r} vs {!r}".format(key, box, width))
        assert -0.01 <= box["y"] and box["y"] + box["h"] <= height + 0.01, (
            "{!r} falls outside the canvas's own height: {!r} vs {!r}".format(key, box, height))


# ===========================================================================
# 19. every payload string in the index and the diagram is escaped
# ===========================================================================

def test_every_payload_string_in_the_index_and_the_diagram_is_escaped(payload):
    """The folder "odd&dir" must render escaped wherever its path appears --
    the fold head's own visible label, its own data-cd-dir attribute and a
    class row's own path cell -- and the raw, unescaped form must never
    appear; Widget's generic base type must render escaped on its own card
    inside the diagram's own canvas."""
    amp_class = _row(payload, "odd&dir/amp.py", "AmpClass")
    assert "&" in amp_class["unit"]  # premise

    result = _run(payload, 'clickOn("cdfold|odd&dir"); out.html = container.innerHTML;')
    _fail_if_unbuilt(result)
    html_doc = result["html"]
    assert "odd&amp;dir" in html_doc, (
        "the folder's own name must render escaped somewhere in the opened "
        "level: {!r}".format(html_doc[:800]))
    assert "odd&dir" not in html_doc, (
        "the raw, unescaped folder name must never appear in the markup")

    widget = _row(payload, "web/widget.ts", "Widget")
    diagram = _diagram(payload, widget)
    _fail_if_unbuilt(diagram)
    canvas = _canvas(diagram["html"])
    assert "Base&lt;Map&lt;string, number&gt;&gt;" in canvas, (
        "Widget's written, generic base must render escaped on its own card: "
        "{!r}".format(canvas[:1500]))
    assert "Map<string," not in diagram["html"], (
        "the raw, unescaped generic type must never appear in the markup")


# ===========================================================================
# 20. the side rail lists Design between Graph and Library; the screen
#     holds a Design pane
# ===========================================================================

def test_the_rail_lists_design_between_graph_and_library_and_the_screen_holds_its_pane(payload):
    """The Design entry's own position in the rail's item list sits after
    Graph and before Library, and the rendered screen carries a pane for
    it -- neither needs classdiagram.js itself to run, both are read
    straight off the page's own bootstrap source and its own HTML shell."""
    source = _init_js.INIT_JS
    assert 'key: "graph"' in source and 'key: "library"' in source  # premise
    if 'key: "design"' not in source:
        pytest.fail('no Design entry (key: "design") in the side rail\'s item list')
    graph = source.index('key: "graph"')
    design = source.index('key: "design"')
    library = source.index('key: "library"')
    assert graph < design < library, (
        "Design must sit between Graph and Library: positions {!r}"
        .format((graph, design, library)))
    window = source[design:design + 300]
    assert ".count()" in window, (
        "the Design entry's own note must be read off the index's own count, "
        "not a fixed number: {!r}".format(window))

    screen = omniscient_next.render_screen(payload["_run"])
    assert 'id="pane-design"' in screen, "the rendered screen carries no pane-design element"


# ===========================================================================
# 21. each file-page object entry the index lists carries a link reading
#     exactly "Design"; no other entry does
# ===========================================================================

def test_each_file_pages_object_entry_links_to_design_and_no_other_entry_does(payload):
    """Every class entry on shapes.py's own file page offers its own
    diagram, under the exact word "Design", handing its own identity to
    onOpenDesign; a file with no classes offers none."""
    uid = "pkg/shapes.py"
    classes = [row for row in _node(payload, uid)["objects"] if row.get("kind") != "record"]
    assert {row["name"] for row in classes} == {"Shape", "Circle", "Square"}  # premise

    result = _render_library(payload, [("openFile", uid)])
    html_doc = result["html"]
    links = re.findall(r'data-lb="design\|(\d+):([^"]+)"', html_doc)
    if not links:
        pytest.fail("no file-page entry carries a design| link in the rendered markup")
    assert len(links) == len(classes), (
        "every object entry must carry exactly one design link, and no other "
        "entry may carry one: expected {!r}, found {!r}".format(len(classes), links))
    assert {name for _, name in links} == {row["name"] for row in classes}

    for def_line, name in links:
        link_match = re.search(
            r'<[a-zA-Z][^>]*\bdata-lb="design\|%s:%s"[^>]*>([^<]*)<'
            % (re.escape(def_line), re.escape(name)), html_doc)
        assert link_match, "no element carries data-lb=\"design|{}:{}\"".format(def_line, name)
        assert link_match.group(1) == "Design", (
            "every design link's own text must read exactly 'Design': "
            "{!r} for {!r}".format(link_match.group(1), name))

    circle = next(row for row in classes if row["name"] == "Circle")
    clicked = _render_library(payload, [
        ("openFile", uid), ("click", "design|{}:Circle".format(circle["def_line"]))])
    assert clicked["asked"] == [[uid, circle["def_line"], "Circle"]], (
        "the link must hand its own file id, line and name to onOpenDesign: "
        "{!r}".format(clicked["asked"]))

    empty = _render_library(payload, [("openFile", "pkg/__init__.py")])
    assert "design|" not in empty["html"], "a file with no classes must offer no design link"


# ===========================================================================
# 23. classdiagram.js's own source never carries a retired word
# ===========================================================================

def test_classdiagram_module_never_carries_the_retired_words():
    """classdiagram.js ships inside every page once built, so it is read
    for the same retired words test_shell_urcode_next.py already bans
    elsewhere, the same check insideview.js already carries."""
    path = pathlib.Path(NEXT) / "classdiagram.js"
    if not path.exists():
        pytest.fail("classdiagram.js is absent from {}".format(NEXT))
    source = path.read_text(encoding="utf-8")
    for word in _retired_words():
        assert word not in source, "retired word {!r} present in classdiagram.js".format(word)


# ===========================================================================
# 24. openClass refuses an identity no listed row has
# ===========================================================================

def test_openclass_refuses_an_identity_no_listed_row_has(payload):
    """A name, file and line nobody in the payload answers to must be
    refused -- answering false and leaving the pane exactly as it was --
    never thrown, never silently accepted. The pane's own content right
    before the call is the baseline, whatever the constructor itself
    rendered, never an assumed empty string."""
    assert not any(
        row["def_line"] == 999999 and row["name"] == "NoSuchClass"
        for row in _node(payload, "pkg/shapes.py")["objects"])  # premise

    body = (
        "out.before = container.innerHTML;"
        'out.ok = cd.openClass("pkg/shapes.py", 999999, "NoSuchClass");'
        "out.after = container.innerHTML;"
    )
    result = _run(payload, body)
    _fail_if_unbuilt(result)
    assert result["ok"] is False, (
        "openClass must answer false for an identity no listed row has: {!r}".format(result))
    assert result["after"] == result["before"], (
        "openClass must leave the pane exactly as it was when it refuses: "
        "before {!r}, after {!r}".format(result["before"][:300], result["after"][:300]))


# ===========================================================================
# a long field name may be shortened, its multiplicity mark never
# ===========================================================================

def test_a_long_field_name_may_be_shortened_but_never_loses_its_multiplicity_mark(payload):
    """Keeper's own field name is 35+ characters -- long enough that a
    label-width budget might cut it -- but whatever the label's own text
    reads, it must end with the multiplicity mark the field's own `many`
    flag calls for, never with the name trimmed INTO the mark itself."""
    keeper = _row(payload, "pkg/stress.py", "Keeper")
    field = next(h for h in keeper["holds"] if h["class"] == "Target")
    assert len(field["field"]) >= 35  # premise
    assert field["many"] is False  # premise

    result = _diagram(payload, keeper)
    _fail_if_unbuilt(result)
    labels = _labels(result["html"])
    assert labels, "Keeper's own holds arrow must carry a label: {!r}".format(result["html"][:600])
    assert all(label.endswith(" 1") for label in labels), (
        "every label on Keeper's own diagram must end with its multiplicity "
        "mark, whatever the field's own name is shortened to: {!r}".format(labels))


# ===========================================================================
# a row named ambiguously by another's field is never called quiet
# ===========================================================================

def test_a_row_named_ambiguously_by_anothers_field_is_never_called_quiet(payload):
    """Both rows named Twin in pkg/dup.py are the unplaceable target of
    Holder's own field, a measured fact -- not a silent absence -- so
    neither may be folded into the index's quiet bucket. pkg's own level
    carries a THIRD head, beside the related rows and the quiet ones,
    naming exactly these two, with both rows positioned after it; the
    index top's own measured-none sentence counts five, not seven.
    Opening either Twin's own diagram must say the same thing Holder's
    own diagram already says about this field, never that it has no
    recorded relations of its own."""
    totals = _relation_totals(payload)
    ambiguous = _named_ambiguously(payload)
    twin_rows = [row for row in _node(payload, "pkg/dup.py")["objects"] if row["name"] == "Twin"]
    assert len(twin_rows) == 2  # premise
    twin_keys = {("pkg/dup.py", row["def_line"], "Twin") for row in twin_rows}
    assert twin_keys <= ambiguous  # premise: both rows are named ambiguously
    assert all(totals[key] == 0 for key in twin_keys)  # premise: measured, zero of their own

    result = _run(payload, 'clickOn("cdfold|pkg"); out.html = container.innerHTML;')
    _fail_if_unbuilt(result)
    html_doc = result["html"]
    text = _text(html_doc)
    assert text.count("5 have no recorded inheritance or holds with another scanned "
                      "class — measured by the scan, not assumed.") == 1, (
        "the index top's own measured-none count must exclude both Twin "
        "rows: {!r}".format(text[:600]))

    head_match = re.search(r"Named by a field, not placed · 2", html_doc)
    assert head_match, "pkg's own level must carry the ambiguous-name head: {!r}".format(html_doc[:800])

    twin_positions = []
    for match in re.finditer(r"(<tr\b[^>]*>)(.*?)</tr>", html_doc, re.S):
        open_tag, inner = match.group(1), match.group(2)
        if "cd-row" not in _classes(open_tag):
            continue
        attrs = _attrs(open_tag)
        if _row_identity(attrs, inner) not in twin_keys:
            continue
        twin_positions.append(match.start())
        assert "data-cd-total" not in attrs, (
            "a Twin row must carry no data-cd-total: {!r}".format(inner))
        assert not _elements(inner, "cd-num", tag="td"), (
            "a Twin row must carry no numeric cell: {!r}".format(inner))
    assert len(twin_positions) == 2, "both Twin rows must be listed: found {!r}".format(len(twin_positions))
    assert all(position > head_match.start() for position in twin_positions), (
        "both Twin rows must be listed after their own 'Named by a field, "
        "not placed' head: head at {!r}, rows at {!r}"
        .format(head_match.start(), twin_positions))

    for row in twin_rows:
        diagram = _diagram(payload, row)
        _fail_if_unbuilt(diagram)
        diagram_text = _text(diagram["html"])
        assert "no recorded inheritance or holds" not in diagram_text, (
            "a row named ambiguously by another's field must never claim "
            "it has no recorded relations: {!r}".format(diagram_text[:600]))
        assert ("Holder's field twins holds Twin, which could not be placed: "
                "2 object rows in pkg/dup.py answer to that name, so no "
                "arrow is drawn.") in diagram_text, (
            "each Twin's own diagram must carry the same note Holder's own "
            "diagram already carries: {!r}".format(diagram_text[:600]))


def test_one_object_row_answering_to_a_held_name_takes_the_singular(payload):
    """A held class one object row answers to reads "1 object row in pkg/dup.py answers to that name".

    Logic: the note counts every object row of the held name in its file,
    records included, while an arrow needs exactly one listed class; so one
    answering row that is a record draws no arrow and gets the note with a
    count of one. The payload is the real one with the second Twin row
    removed and the first one made a record. The real payload, where two
    rows answer, is the control: its note is the one the page has always
    printed.
    """
    holder = _row(payload, "pkg/dup.py", "Holder")
    one = json.loads(json.dumps(payload))
    dup = _node(one, "pkg/dup.py")
    twins = [row for row in dup["objects"] if row["name"] == "Twin"]
    assert len(twins) == 2  # premise
    dup["objects"] = [row for row in dup["objects"] if row is not twins[1]]
    twins[0]["kind"] = "record"
    sentences = {}
    for count, data in ((1, one), (2, payload)):
        result = _diagram(data, holder)
        _fail_if_unbuilt(result)
        sentences[count] = re.findall(r"Holder's field \S+ holds \S+, which could not "
                                      r"be placed: .*?arrow is drawn\.", _text(result["html"]))
    assert sentences[2] == ["Holder's field twins holds Twin, which could not be placed: "
                            "2 object rows in pkg/dup.py answer to that name, so no "
                            "arrow is drawn."], sentences[2]
    assert sentences[1] == ["Holder's field twins holds Twin, which could not be placed: "
                            "1 object row in pkg/dup.py answers to that name, so no "
                            "arrow is drawn."], sentences[1]


# ===========================================================================
# a self-holding class's loop edge and its label stay inside the canvas
# ===========================================================================

def test_a_self_holding_classs_loop_and_its_label_stay_inside_the_canvas(payload):
    """Node holds itself through its own `nxt` field -- a loop edge, drawn
    from and to the same box -- so every one of its own path's drawn
    coordinates, and its own label's own estimated extent, must still sit
    inside the canvas's own viewBox, the same frame every other edge is
    held to."""
    node_row = _row(payload, "pkg/stress.py", "Node")
    assert any(h["class"] == "Node" and not h["many"] for h in node_row["holds"])  # premise

    result = _diagram(payload, node_row)
    _fail_if_unbuilt(result)
    html_doc = result["html"]
    canvas_tag = re.search(r'<svg\b[^>]*\bclass="[^"]*\bcd-canvas\b[^"]*"[^>]*>', html_doc)
    assert canvas_tag, "no <svg class=\"cd-canvas\"...> found: {!r}".format(html_doc[:600])
    canvas_attrs = _attrs(canvas_tag.group(0))
    view_box = re.match(r"0 0 ([\d.]+) ([\d.]+)$", canvas_attrs.get("viewBox", ""))
    assert view_box, "the canvas carries no viewBox: {!r}".format(canvas_attrs)
    width, height = float(view_box.group(1)), float(view_box.group(2))

    labels = _labels(html_doc)
    assert "nxt 1" in labels, "Node's own self-holds label must read 'nxt 1': {!r}".format(labels)

    edge_count = 0
    for attrs, start, end in _elements(html_doc, "cd-edge", tag="path"):
        path_data = attrs.get("d")
        assert path_data, "a cd-edge path carries no d attribute: {!r}".format(html_doc[start:end])
        numbers = [float(value) for value in re.findall(r"-?\d+\.?\d*", path_data)]
        assert numbers and len(numbers) % 2 == 0, (
            "a cd-edge path's own d must be a whole number of x,y pairs: {!r}".format(path_data))
        coordinates = list(zip(numbers[0::2], numbers[1::2]))
        for x, y in coordinates:
            assert -0.01 <= x <= width + 0.01, (
                "a cd-edge path's own x coordinate falls outside the canvas: "
                "{!r} vs width {!r}".format(x, width))
            assert -0.01 <= y <= height + 0.01, (
                "a cd-edge path's own y coordinate falls outside the canvas: "
                "{!r} vs height {!r}".format(y, height))
        edge_count += 1
    assert edge_count, "premise: Node's own diagram must draw at least one cd-edge"

    label_count = 0
    for match in re.finditer(r"<text\b[^>]*>([^<]*)</text>", html_doc):
        attrs = _attrs(match.group(0))
        if "cd-label" not in attrs.get("class", "").split():
            continue
        left, right = _label_span(attrs, match.group(1))
        assert -0.01 <= left and right <= width + 0.01, (
            "a cd-label's estimated extent falls outside the canvas: "
            "{!r}..{!r} vs canvas width {!r}".format(left, right, width))
        label_count += 1
    assert label_count, "premise: Node's own diagram must draw at least one cd-label"


# ===========================================================================
# a base also held is either drawn or counted, never both
# ===========================================================================

def test_a_base_also_held_is_either_drawn_or_counted_never_both(payload):
    """Z is built on B1..B5 and also holds B5 through its own `b5` field --
    the one base that is also a held class. Each of the five bases must
    be either drawn as its own box or folded into the "+N more" count,
    never both and never neither; drawn plus counted must equal five; and
    wherever B5 ends up drawn, Z's own isa edge to it must still exist --
    its extra, overlapping holds relation must never cost it its base
    arrow."""
    z_row = _row(payload, "pkg/stress.py", "Z")
    bases = {base["name"]: base for base in z_row["bases_resolved"]}
    assert {"B1", "B2", "B3", "B4", "B5"} == set(bases)  # premise
    assert any(h["class"] == "B5" and not h["many"] for h in z_row["holds"])  # premise

    result = _diagram(payload, z_row)
    _fail_if_unbuilt(result)
    html_doc = result["html"]
    boxes = _boxes(html_doc)
    base_rows = {name: _row(payload, "pkg/stress.py", name) for name in bases}
    drawn = [name for name, row in base_rows.items() if _key(row) in boxes]
    not_drawn = [name for name in base_rows if name not in drawn]

    match = re.search(r"\+(\d+) more base", _text(html_doc))
    counted = int(match.group(1)) if match else 0
    assert match or not not_drawn, (
        "every base not drawn as a box must be counted in a '+N more base' "
        "line: undrawn {!r}, no such count found".format(not_drawn))
    assert len(drawn) + counted == 5, (
        "drawn plus counted must account for every one of Z's five bases: "
        "drew {!r} ({!r}), counted {!r}".format(len(drawn), drawn, counted))
    assert counted == len(not_drawn), (
        "the counted remainder must match exactly the bases not drawn: "
        "counted {!r}, undrawn {!r}".format(counted, not_drawn))

    if "B5" in drawn:
        assert (_key(z_row), _key(base_rows["B5"])) in _edges(html_doc, "isa"), (
            "wherever B5 is drawn, Z's own isa edge to it must still exist")


# ===========================================================================
# three same-text holds labels never overlap
# ===========================================================================

def test_three_same_text_holds_labels_do_not_overlap(payload):
    """Popular is held by three different classes, each through a field
    named "p" -- three labels reading the identical text "p 1" -- so a
    layout that places labels by text alone, rather than by their own
    arrow's own position, could stack them on top of each other. Each
    label's own estimated box (its text's width, and a fixed line height
    around its own baseline) must never overlap another's."""
    popular = _row(payload, "pkg/stress.py", "Popular")
    holders = [row for row in _node(payload, "pkg/stress.py")["objects"]
              if any(h["class"] == "Popular" for h in row.get("holds") or ())]
    assert len(holders) == 3  # premise: H1, H2, H3
    assert {row["name"] for row in holders} == {"H1", "H2", "H3"}  # premise

    result = _diagram(payload, popular)
    _fail_if_unbuilt(result)
    html_doc = result["html"]
    boxes = []
    for match in re.finditer(r"<text\b[^>]*>([^<]*)</text>", html_doc):
        attrs = _attrs(match.group(0))
        if "cd-label" not in attrs.get("class", "").split() or match.group(1) != "p 1":
            continue
        left, right = _label_span(attrs, match.group(1))
        label_y = float(attrs["y"])
        boxes.append((left, label_y - 11, right, label_y + 3))
    assert len(boxes) == 3, "all three 'p 1' labels must be drawn: found {!r}".format(len(boxes))

    for first in range(len(boxes)):
        for second in range(first + 1, len(boxes)):
            a, b = boxes[first], boxes[second]
            overlap = not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])
            assert not overlap, (
                "two of Popular's own 'p 1' labels overlap: {!r} and {!r}".format(a, b))
