"""The Library file page's Inside view: one file opened as a graph of what
it defines, pinned against a real scan through the real payload builder.

Without insideview.js every pin below goes red, each failing on its OWN
assertion about what the Inside pane must draw rather than on a thrown
error: a click on a control the page does not handle is a safe no-op in
library.js, so the render that follows is read for the markup it is
missing, never for a crash. The assertions are designed from the Inside
view's own drawing (read, never imported):
`InsideView.render(node, nodeIndex, state)`, its model, its layout, its
walls and ports, `_portLineText`, `_grade`, `_footer`, `_edges`.

THE PAGE CONTRACT PINNED HERE: `data-lb` actions, `data-iv-id` node ids,
`data-iv-rel` rings, visible text, and the svg/CSS facts named below --
never an internal function name. A node's own id is never hard-coded: it
is discovered from the markup itself, by the one visible word that names
it, through `_iv_id_for` below -- so a pin never depends on which id
scheme the build settles on.

NO FLOOR, NO SCROLL: the Inside svg is never floored at a share of its
own drawn width (85%, say) with `.iv-canvas-wrap` scrolling below that
floor -- that shape is the right-edge defect, a drawing cut off at the
pane's right edge. `test_the_whole_inside_drawing_stays_in_frame...`
below pins the no-floor rule.
"""
import json
import pathlib
import re

import pytest

import jsexec
from ambitgraph import omniscient_next
from ambitgraph.config import ScanConfig
from ambitgraph.pipeline import advance
# the node harness's generic payload-reading helpers, and the direct-
# ObjectCard probe, are generic over the payload and the row handed in, so
# this file's own fixture repo runs through the same borrowed machinery
# rather than a second copy of it
from test_next_library_functions import _entry_html, _node, _strip_tags
from test_next_library_objects import (_RENDER_CALL, _definition,
                                       _object_card_probe, _object_row)
# no_git is a conftest.py fixture; pytest makes it available to floor_out's
# own parameter list below with no import needed, the same way every other
# test file in this directory reaches it


# ===========================================================================
# the fixture repository: one Python file with several functions calling
# each other, a class with a same-file base and a field holding another
# class, a dict-literal record built and read in two places each; a
# second Python file calling into the first, gradable to one calling
# function; a third, isolated Python file with no calls either way; a
# TypeScript file with a class and an interface, carrying a generic type
# and a literal value that each need escaping; a Python pair where a
# module-level function is called only through an import alias while an
# attribute call elsewhere shares its name; a SQL file whose
# table and index the scan lists as "Also defined here"; a TypeScript
# function no other file calls
# ===========================================================================

_FIXTURE_FILES = {
    # alpha calls beta and gamma; beta calls gamma -- three local call
    # edges, and alpha itself is called by nobody, anywhere
    "pkg/core.py": (
        "def alpha():\n"
        "    beta()\n"
        "    gamma()\n"
        "    return 1\n\n\n"
        "def beta():\n"
        "    gamma()\n"
        "    return 2\n\n\n"
        "def gamma():\n"
        "    return 3\n\n\n"
        # Base/Holder/Child: a same-file resolved base (isa) and a
        # same-file held field (has)
        "class Base:\n"
        "    def root(self):\n"
        "        return 1\n\n\n"
        "class Holder:\n"
        "    def use(self):\n"
        "        return 1\n\n\n"
        "class Child(Base):\n"
        "    other: Holder\n\n\n"
        # a dict-literal shape built in two places and read, at two
        # distinct keys each, in two other places -- the admission rule's
        # own floor on both its built and its read arm
        "def build_record_a():\n"
        "    return {'name': 'a', 'value': 1}\n\n\n"
        "def build_record_b():\n"
        "    return {'name': 'b', 'value': 2}\n\n\n"
        "def read_record_one(rec):\n"
        "    return rec['name'] + str(rec['value'])\n\n\n"
        "def read_record_two(rec):\n"
        "    return rec.get('name') + str(rec.get('value'))\n"
    ),
    # calls gamma twice from the one function this file defines, so the
    # engine can grade the pair "a": one function accounts for every site
    "pkg/caller.py": (
        "from pkg.core import gamma\n\n\n"
        "def use_gamma():\n"
        "    gamma()\n"
        "    gamma()\n"
        "    return 1\n"
    ),
    # calls nobody and is called by nobody -- both walls empty
    "pkg/isolated.py": (
        "def lonely():\n"
        "    return 1\n"
    ),
    # Widget implements Labelled and carries a generic field type; Tag is
    # a literal-union alias whose first operand carries a markup character
    # -- Python is the only RELATED_LANGS member, so neither of this
    # file's rows ever carries bases_resolved, and neither is shape-traced
    "ts/shapes.ts": (
        "interface Labelled {\n"
        "  label: string;\n"
        "}\n\n"
        "class Widget implements Labelled {\n"
        "  label: string;\n"
        "  mapped: Map<string, Item>;\n"
        "}\n\n"
        "type Tag = '<b>' | 'i';\n"
    ),
    # get_all: a module-level function, called from svc/consumer.py only
    # through the alias get_all_items -- the engine records that one site
    "svc/items.py": (
        "def get_all():\n"
        "    return []\n"
    ),
    # list_things() calls the alias, a bare name that is not get_all;
    # consume() calls plugin_service.get_all(), an ATTRIBUTE call sharing
    # get_all's name, whose receiver the scan does not record -- here it is
    # no call of svc/items.py's function, which the page cannot know
    "svc/consumer.py": (
        "from svc.items import get_all as get_all_items\n\n\n"
        "def list_things():\n"
        "    return get_all_items()\n\n\n"
        "def consume(plugin_service):\n"
        "    return plugin_service.get_all()\n"
    ),
    # a table and an index: database objects the scan lists in node.others,
    # never in node.fns, so the List shows them under "Also defined here"
    "db/schema.sql": (
        "CREATE TABLE accounts (\n"
        "  id INTEGER PRIMARY KEY,\n"
        "  email TEXT NOT NULL\n"
        ");\n\n"
        "CREATE INDEX by_email ON accounts (email);\n"
    ),
    # a function the call lane traced and found no other file calling: its
    # row carries `callers: []`, while the file carries no shapes at all
    "ts/lonely.ts": (
        "export function lonelyTs(): number {\n"
        "  return 1;\n"
        "}\n"
    ),
}


@pytest.fixture
def floor_repo(tmp_path):
    """Writes the fixture repository above to disk under tmp_path and
    returns its root, ready for a real scan."""
    repo = tmp_path / "repo"
    for relative_path, text in _FIXTURE_FILES.items():
        target = repo / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return repo


@pytest.fixture
def floor_out(tmp_path, floor_repo, no_git):
    """Scans the fixture repository through the real pipeline entry point
    and returns the run directory build_data reads."""
    out = tmp_path / "out"
    advance(floor_repo, ScanConfig(), out)
    return out


@pytest.fixture
def payload(floor_out):
    """The real page payload, built by the real payload builder over the
    real scan output -- never a hand-built dict."""
    return omniscient_next.build_data(str(floor_out))


# ===========================================================================
# the node harness: a stub `document` (for the keyboard pin) beside a
# stub `container` keyed by listener KIND rather than the single
# `_handler` slot test_next_library_functions.py's own harness uses for
# library.js's one click listener -- the Inside view installs hover/focus
# listeners of its own beside its click listener, replaying actions
# against a freshly built LibraryView
# ===========================================================================

def _inside_script(js_source, actions):
    """The node program for one Inside-pin render.
    @param js_source: the concatenated served modules (string)
    @param actions: ("openFile", uid) | ("click", data_lb) |
        ("keydown", key, data_lb_or_none) tuples, replayed in order (list)
    @return: the node program's full source (string)
    """
    lines = [js_source, ""]
    # captures the one keydown listener the view's constructor installs on
    # `document`, exactly as a real page's document would hold it; once a
    # `document` exists, every in-place re-render also reads its scroll
    # position, so the stub carries one at the top
    lines.append(
        "var __keydownHandler = null;\n"
        "var document = {\n"
        "  scrollingElement: { scrollTop: 0 },\n"
        "  addEventListener: function(kind, fn) {\n"
        "    if (kind === 'keydown') { __keydownHandler = fn; }\n"
        "  },\n"
        "  removeEventListener: function() {}\n"
        "};"
    )
    # contains()/querySelectorAll() answer honestly enough for a keyboard
    # focus-restoration step to run without a real DOM: every fake target
    # IS inside this container, and no element is ever found to refocus,
    # which is a safe no-op rather than a thrown TypeError; closest() and
    # querySelector() find no scrolling pane, which the page's scroll
    # keeping reads as "nothing to hold"
    # listeners are kept BY KIND, since the view may install its
    # hover/focus listeners in either order beside its click listener --
    # a single shared slot would let whichever one registers last
    # silently replace the other
    lines.append(
        "var container = {\n"
        "  innerHTML: '',\n"
        "  _handlers: {},\n"
        "  addEventListener: function(kind, fn) { this._handlers[kind] = fn; },\n"
        "  contains: function() { return true; },\n"
        "  closest: function() { return null; },\n"
        "  querySelector: function() { return null; },\n"
        "  querySelectorAll: function() { return []; }\n"
        "};"
    )
    lines.append("var view = new LibraryView(container, PAYLOAD);")
    for action in actions:
        kind = action[0]
        if kind == "openFile":
            lines.append("view.openFile({});".format(json.dumps(action[1])))
        elif kind == "click":
            # the same fake-closest idiom the precedent harness uses for a
            # click: target.closest(selector) answers with the exact
            # data-lb value this action names; replayed through the click
            # listener's own kept slot, never whichever listener happens
            # to have registered last
            lines.append(
                "container._handlers.click({target: {closest: function(sel) {"
                " return {getAttribute: function(name) { return "
                + json.dumps(action[1]) + "; }}; }}});"
            )
        elif kind == "keydown":
            key, lb = action[1], action[2]
            # Escape carries no data-lb target at all; every other key
            # names the control it is pressed on, the same fake-closest
            # idiom a click uses
            target = ("null" if lb is None else
                      "{closest: function(sel) { return {getAttribute: "
                      "function(name) { return " + json.dumps(lb) +
                      "; }}; }}")
            lines.append(
                "if (__keydownHandler) { __keydownHandler({key: "
                + json.dumps(key) + ", target: " + target +
                ", preventDefault: function(){}}); }"
            )
        else:
            raise AssertionError("unknown harness action: {!r}".format(kind))
    lines.append("console.log(JSON.stringify({html: container.innerHTML}));")
    return "\n".join(lines)


def _render_inside(payload_data, actions):
    """Runs the real served modules in node against `payload_data`, replays
    `actions` on a fresh LibraryView, and returns the raw rendered
    innerHTML after the last action.

    insideview.js rides in THIS helper's own deps tuple -- never in the
    precedent harness's, which library.js itself does not call yet -- so a
    tree that does not serve it renders without it and every pin below
    fails on the MARKUP it is missing rather than on an absent dependency.
    """
    if not jsexec.NODE:
        pytest.skip("node not available")
    js_source = jsexec.served_source(
        omniscient_next._DIR, "library.js",
        deps=("escape.js", "paths.js", "charts.js", "graph.js",
              "objectcard.js", "insideview.js"))
    script = _inside_script(js_source, actions)
    result = jsexec.node_eval(script, payload_data)
    return result["html"]


# ===========================================================================
# page-contract lookups: an id is never typed out by hand, only ever
# discovered from the one visible word that names its own element
# ===========================================================================

def _iv_ids(rendered):
    """Every data-iv-id value the rendered markup carries at all."""
    return set(re.findall(r'data-iv-id="([^"]+)"', rendered))


def _iv_id_for(rendered, label, exclude=()):
    """The data-iv-id of the one Inside element whose own scoped markup
    carries `label` as visible text and none of `exclude`'s substrings --
    the second argument tells a short function name's own chip apart from
    a wall port whose grading sentence happens to name the same function.
    """
    candidates = []
    for iv_id in _iv_ids(rendered):
        text = _strip_tags(_entry_html(rendered, "data-iv-id", iv_id))
        if label in text and not any(bad in text for bad in exclude):
            candidates.append(iv_id)
    assert candidates, (
        "no Inside element's own markup carries {!r} as visible text "
        "(data-iv-id values seen: {!r})".format(label, sorted(_iv_ids(rendered))))
    assert len(candidates) == 1, (
        "{!r} matched more than one Inside element: {!r}".format(label, candidates))
    return candidates[0]


def _iv_rel(rendered, iv_id):
    """The data-iv-rel ring recorded on the element carrying this data-iv-id."""
    scoped = _entry_html(rendered, "data-iv-id", iv_id)
    m = re.search(r'data-iv-rel="([^"]*)"', scoped)
    assert m, "the data-iv-id={!r} element carries no data-iv-rel: {!r}".format(
        iv_id, scoped)
    return set(m.group(1).split())


def _iv_box_xy(rendered, iv_id):
    """The (x, y) of the first <rect> inside the element carrying this
    data-iv-id -- the box's own drawn position."""
    scoped = _entry_html(rendered, "data-iv-id", iv_id)
    rect = re.search(r'<rect\b[^>]*>', scoped)
    assert rect, "no <rect> inside the data-iv-id={!r} element: {!r}".format(
        iv_id, scoped)
    x = re.search(r'\bx="([\d.]+)"', rect.group(0))
    y = re.search(r'\by="([\d.]+)"', rect.group(0))
    assert x and y, (
        "the data-iv-id={!r} element's own <rect> carries no x/y: "
        "{!r}".format(iv_id, rect.group(0)))
    return float(x.group(1)), float(y.group(1))


def _iv_classes(rendered, iv_id):
    """The space-separated class tokens of the element carrying this
    data-iv-id -- read from its own start tag, the first one its scoped
    markup can carry."""
    scoped = _entry_html(rendered, "data-iv-id", iv_id)
    m = re.search(r'\bclass="([^"]*)"', scoped)
    assert m, "the data-iv-id={!r} element carries no class attribute: {!r}".format(
        iv_id, scoped)
    return set(m.group(1).split())


def _oc_card_elements(rendered):
    """Every class attribute inside the Inside pane's own drawing
    (_iv_canvas_svg's own scope, never the whole rendered page) whose own
    token set carries the exact token "oc-card" -- never a longer class
    merely prefixed by it, such as oc-card-title, since each attribute's
    value is split into whitespace-separated tokens rather than matched
    as a substring. Either quote style the markup may use for the
    attribute is read, not double quotes alone."""
    canvas = _iv_canvas_svg(rendered)
    # class="..." and class='...' read separately, then pooled into one
    # token-set-per-attribute sequence, same as the double-quoted-only read
    # this helper used before
    double_quoted = re.findall(r'\bclass="([^"]*)"', canvas)
    single_quoted = re.findall(r"\bclass='([^']*)'", canvas)
    token_sets = (cls.split() for cls in double_quoted + single_quoted)
    return [tokens for tokens in token_sets if "oc-card" in tokens]


def _iv_edges(rendered):
    """Every (s, t) pair a drawn edge element carries, from its own
    data-iv-s/data-iv-t attributes -- read from each element's own start
    tag as a whole, so neither attribute's position within it nor its
    tag name or class (which marks the edge's own kind) matters."""
    pairs = []
    # one tag at a time: [^<>]* cannot cross into a neighbouring tag
    for tag in re.findall(r'<[a-zA-Z][^<>]*>', rendered):
        if "data-iv-s=" not in tag or "data-iv-t=" not in tag:
            continue
        s = re.search(r'data-iv-s="([^"]*)"', tag)
        t = re.search(r'data-iv-t="([^"]*)"', tag)
        if s and t:
            pairs.append((s.group(1), t.group(1)))
    return pairs


def _iv_canvas_svg(rendered):
    """The raw markup of the Inside pane's own drawing -- the
    <svg class="iv-canvas"...> element, from its own start tag through ITS
    OWN matching close tag, depth-balanced against every <svg> nested
    inside it (an icon drawn inline), so a nested element's own </svg> can
    never be mistaken for the outer one -- so an escaping check is scoped
    to the element that actually holds the drawing, never to the whole
    rendered page nor to a drawing cut short at its first nested close."""
    # (?![\w-]) rules out matching into iv-canvas-wrap's own class, whose
    # name is this one's with a longer suffix
    start = re.search(
        r'<svg\b[^>]*\bclass="[^"]*\biv-canvas(?![\w-])[^"]*"[^>]*>', rendered)
    assert start, "no Inside <svg class=\"iv-canvas\"...> found: {!r}".format(
        rendered[:800])
    # depth begins at 1 for the start tag already open; every further
    # <svg...> found before the matching close adds a level its own
    # </svg> must close first, so depth reaches 0 only at THIS svg's own
    # close, never at a nested one's
    depth = 1
    close_at = None
    for tag in re.finditer(r'<svg\b[^>]*>|</svg>', rendered[start.end():]):
        depth += 1 if tag.group(0)[1] != "/" else -1  # '<svg' opens, '</svg' closes
        if depth == 0:
            close_at = start.end() + tag.end()
            break
    assert close_at is not None, (
        "the Inside svg is never closed at its own nesting depth: "
        "{!r}".format(rendered[:800]))
    return rendered[start.start():close_at]


def _words(markup):
    """A markup fragment's visible words: every tag a space, entities
    decoded, every run of whitespace one space."""
    return re.sub(r"\s+", " ", _strip_tags(markup)).strip()


def _solid_and_dashed_edges(rendered):
    """Every drawn edge's (s, t) pair, split by how it is stroked: a tag
    carrying a stroke-dasharray is dashed, any other is solid -- read from
    each edge element's own start tag, as _iv_edges reads its ends.
    @return: (solid pairs, dashed pairs) (tuple of two lists)"""
    solid, dashed = [], []
    for tag in re.findall(r'<[a-zA-Z][^<>]*>', rendered):
        s = re.search(r'data-iv-s="([^"]*)"', tag)
        t = re.search(r'data-iv-t="([^"]*)"', tag)
        if s and t:
            (dashed if "stroke-dasharray" in tag else solid).append((s.group(1), t.group(1)))
    return solid, dashed


def _matched_by_name(rendered):
    """The footer's own count of the drawn connections matched by name. One connection
    alone is worded "it is matched by name" or "it is not matched by name"."""
    words = _words(rendered)
    if "it is matched by name" in words:
        return 1
    if "it is not matched by name" in words:
        return 0
    m = re.search(r'(\d+) of them matched by name', words)
    assert m, "no footer count of name-matched connections: {!r}".format(rendered[-600:])
    return int(m.group(1))


# ===========================================================================
# 1. the List/Inside switch, List default, Inside replacing only the
#    definitions block
# ===========================================================================

def test_a_file_page_offers_a_list_inside_switch_with_list_selected_by_default(payload):
    """The switch itself exists on a file page, and List -- the page's
    existing behaviour -- is the one selected when nothing has chosen
    Inside yet. The existing lb-chip/lb-on idiom this same page already
    uses for every other two- and three-way toggle (narrow, sort, chart
    kind) is what a chosen side is drawn with."""
    uid = "pkg/core.py"
    rendered = _render_inside(payload, [("openFile", uid)])
    assert 'data-lb="fileview|list"' in rendered, (
        "no List control in the switch: {!r}".format(rendered[:500]))
    assert 'data-lb="fileview|inside"' in rendered, (
        "no Inside control in the switch: {!r}".format(rendered[:500]))
    list_chip = _entry_html(rendered, "data-lb", "fileview|list")
    inside_chip = _entry_html(rendered, "data-lb", "fileview|inside")
    assert "lb-on" in list_chip, (
        "List must be selected by default: {!r}".format(list_chip))
    assert "lb-on" not in inside_chip, (
        "Inside must not be selected by default: {!r}".format(inside_chip))
    # the definitions block itself, drawn as the List view draws it, by default
    alpha = _definition(payload, uid, "alpha")
    assert 'data-fn="{}"'.format(alpha["line"]) in rendered, (
        "List must still draw the definitions block by default")


def test_choosing_inside_replaces_the_definitions_block_and_leaves_the_rest_of_the_page_unchanged(payload):
    """Clicking Inside swaps the definitions block for the Inside drawing
    -- alpha's own List entry (data-fn) must disappear -- while the
    surrounding page (the graph action, the connections section) stays."""
    uid = "pkg/core.py"
    alpha = _definition(payload, uid, "alpha")
    file_index = next(i for i, n in enumerate(payload["nodes"]) if n["id"] == uid)

    list_view = _render_inside(payload, [("openFile", uid)])
    inside_view = _render_inside(payload, [
        ("openFile", uid), ("click", "fileview|inside")])

    assert 'data-fn="{}"'.format(alpha["line"]) in list_view  # premise
    assert 'data-fn="{}"'.format(alpha["line"]) not in inside_view, (
        "choosing Inside must replace the definitions block, not merge "
        "with it: {!r}".format(inside_view[:500]))
    for marker in ('data-lb="graph|{}"'.format(file_index), "Connections"):
        assert marker in list_view, "premise: {!r} is part of today's page".format(marker)
        assert marker in inside_view, (
            "choosing Inside must leave the rest of the page unchanged, "
            "but {!r} is gone".format(marker))


# ===========================================================================
# 2. every definition the List lists, drawn; the one-renderer pin for a
#    declared class
# ===========================================================================

def test_inside_draws_every_definition_the_list_lists_and_every_card_is_objectcards_own(payload):
    """Every name node.fns lists for this file must resolve to its OWN
    Inside element -- never merely a substring found somewhere on the
    pane, which a wall port's grading sentence or another card's own row
    can also carry. Beyond mere presence, Child's own card says exactly
    what ObjectCard.render says for Child's own row -- the one-renderer
    pin. The Inside card is placed by the layout and carries the drawing's
    own hooks, so it is compared as the words it draws, not as bytes;
    Child is small enough that the drawing's card and the full card list
    the same rows. Beyond Child's own words, the drawing's own oc-card
    COUNT must equal this file's own object-row count (classes and
    records together), and every definition an object row backs must sit
    on such an element -- catching a second card ObjectCard never drew.
    What this still cannot catch: a second drawer that copies ObjectCard's
    own class name and words onto a card of its own."""
    uid = "pkg/core.py"
    names = {row["name"] for row in _node(payload, uid)["fns"]}
    assert {"alpha", "beta", "gamma", "Base", "Holder", "Child"} <= names  # premise

    rendered = _render_inside(payload, [("openFile", uid), ("click", "fileview|inside")])
    # the exclusions that keep another element's correct text from answering
    # for a definition's own name: the wall port "gamma ← use_gamma()" (it
    # names both gamma and use), Child's card ("built on Base", its "other"
    # field holding Holder, "+1 inherited: root"); the word is the port's or
    # the row's own, never a mark a chip may also carry, such as its caller
    # badge "←1f"
    excludes = {"gamma": ("use_gamma",), "use": ("use_gamma",), "root": ("inherited:",),
                "Base": ("built on",), "Holder": ("other",)}
    for name in sorted(names):
        _iv_id_for(rendered, name, exclude=excludes.get(name, ()))

    child = _object_row(payload, uid, "Child")
    # premise: few enough members that a capped card lists them all
    assert len(child.get("fields", [])) <= 8 and not child.get("methods"), child
    probe = _object_card_probe(_RENDER_CALL, row=child)
    if "error" in probe:
        pytest.fail("no ObjectCard to render Child's card: {}".format(probe["error"]))
    child_id = _iv_id_for(rendered, "class Child")
    card = _entry_html(rendered, "data-iv-id", child_id)
    # a markup fragment's words, tags as spaces and whitespace runs collapsed
    words = lambda markup: re.sub(r"\s+", " ", _strip_tags(markup)).strip()
    assert words(card) == words(probe["value"]), (
        "Child's card in the Inside drawing does not say what ObjectCard "
        "says for Child's own row: {!r} vs {!r}".format(words(card), words(probe["value"])))

    # one renderer, strengthened: the drawing's own oc-card count matches
    # this file's own object-row count (every class plus the one record),
    # and every definition backed by an object row sits on such an element
    objects = _node(payload, uid)["objects"]
    assert len(_oc_card_elements(rendered)) == len(objects), (
        "the Inside drawing's own oc-card count ({}) does not match this "
        "file's own object-row count ({}): {!r}".format(
            len(_oc_card_elements(rendered)), len(objects), rendered[:1500]))
    for obj in objects:
        if obj["kind"] == "record":
            continue  # a record never joins a definition row, so it has no data-iv-id to check here
        obj_id = _iv_id_for(rendered, obj["kind"] + " " + obj["name"])
        assert "oc-card" in _iv_classes(rendered, obj_id), (
            "{!r}'s own element must be ObjectCard's own <g class=\"oc-card\">, "
            "never a second renderer's own markup: {!r}".format(
                obj["name"], _entry_html(rendered, "data-iv-id", obj_id)))


def test_a_record_shape_draws_as_a_card_distinguished_from_a_declared_class(payload):
    """A dict-literal record never joins a definition row -- its name is
    the engine's own "{key, key}" spelling -- yet it must still draw its
    own card, headed as a record rather than as a class."""
    uid = "pkg/core.py"
    records = [row for row in _node(payload, uid)["objects"] if row["kind"] == "record"]
    assert len(records) == 1, records  # premise: exactly one record shape here
    record = records[0]
    assert record["name"] == "{name, value}"  # premise: the engine's own naming

    rendered = _render_inside(payload, [("openFile", uid), ("click", "fileview|inside")])
    visible = _strip_tags(rendered)
    assert "record " + record["name"] in visible, (
        "the record must draw its own card, headed as a record: "
        "{!r}".format(visible[:800]))
    assert "class Child" in visible and "class Base" in visible, (
        "premise: declared classes draw their own cards too")


# ===========================================================================
# 3. within-file call edges only where recorded; a non-Python file once
# ===========================================================================

def test_within_file_call_edges_exist_only_where_the_scan_recorded_them(payload):
    """alpha calls beta and gamma; beta calls gamma -- three local call
    edges, each end a recorded caller/callee pair, read through the hover
    ring (data-iv-rel) every always-drawn local edge fills on both ends,
    and through the DRAWN edge elements themselves (data-iv-s/data-iv-t),
    so a ring filled by hand with no matching <path> could never pass.
    build_record_a calls and is called by nobody, so no ring may ever
    name it, and no ring it carries may ever name alpha/beta/gamma; no
    drawn edge among these three names may exist beyond the three the
    scan recorded."""
    uid = "pkg/core.py"
    rendered = _render_inside(payload, [("openFile", uid), ("click", "fileview|inside")])

    alpha_id = _iv_id_for(rendered, "alpha")
    beta_id = _iv_id_for(rendered, "beta")
    gamma_id = _iv_id_for(rendered, "gamma", exclude=("use_gamma",))
    record_id = _iv_id_for(rendered, "build_record_a")

    alpha_rel = _iv_rel(rendered, alpha_id)
    beta_rel = _iv_rel(rendered, beta_id)
    gamma_rel = _iv_rel(rendered, gamma_id)

    assert beta_id in alpha_rel and gamma_id in alpha_rel, alpha_rel
    assert gamma_id in beta_rel, beta_rel
    assert alpha_id in gamma_rel and beta_id in gamma_rel, gamma_rel

    assert record_id not in alpha_rel, "no call reaches build_record_a: never invented"
    assert record_id not in beta_rel
    assert record_id not in gamma_rel
    assert alpha_id not in _iv_rel(rendered, record_id)

    # drawn edges, not only the ring: each recorded pair must be its own
    # data-iv-s/data-iv-t edge, and no edge strictly between these three
    # ids may name a pair the scan never recorded
    edges = set(_iv_edges(rendered))
    recorded = {(alpha_id, beta_id), (alpha_id, gamma_id), (beta_id, gamma_id)}
    assert recorded <= edges, (
        "every within-file call the scan recorded must be its own drawn "
        "edge; missing {!r} from {!r}".format(recorded - edges, edges))
    callers = {alpha_id, beta_id, gamma_id}
    # any edge whose two ends both sit among these three names, minus the
    # three the scan actually recorded, is an invented call edge
    invented = {pair for pair in edges if pair[0] in callers and pair[1] in callers} - recorded
    assert not invented, (
        "a local call edge joins a pair the scan never recorded: "
        "{!r}".format(invented))


def test_a_non_python_files_inside_pane_says_once_that_calls_are_not_traced_and_draws_no_local_call_edge(payload):
    """function_shapes.json shapes Python alone, so ts/shapes.ts carries
    no node.shapes at all: its Inside pane must say once that
    function-level calls are not traced for .ts files, and Widget's own
    ring must name nothing -- not even its own "implements", which the
    reference never turns into an edge."""
    uid = "ts/shapes.ts"
    rendered = _render_inside(payload, [("openFile", uid), ("click", "fileview|inside")])
    visible = _strip_tags(rendered)
    assert "Widget" in visible and "Labelled" in visible, (
        "premise: the Inside pane drew something for this file: "
        "{!r}".format(visible[:500]))
    assert visible.count("Function-level calls are not traced for .ts files") == 1, (
        "a non-Python file must say ONCE that function-level calls are "
        "not traced: {!r}".format(visible[:800]))

    widget_id = _iv_id_for(rendered, "Widget")
    assert _iv_rel(rendered, widget_id) == set(), (
        "a .ts file is never shape-traced, so no local call edge may "
        "ever touch it: {!r}".format(_iv_rel(rendered, widget_id)))


# ===========================================================================
# 4. inheritance and holds edges only through resolved identities
# ===========================================================================

def test_inheritance_and_holds_edges_connect_only_through_resolved_identities(payload):
    """Child(Base) resolves to Base in the same file (isa); Child's field
    `other: Holder` resolves to Holder in the same file (has). Both must
    reach Base's and Holder's own cards through the hover ring AND through
    their own drawn edge (data-iv-s/data-iv-t), so a ring filled by hand
    with no matching <path> could never pass."""
    uid = "pkg/core.py"
    child = _object_row(payload, uid, "Child")
    assert [b["name"] for b in child.get("bases_resolved", [])] == ["Base"]  # premise
    assert [h["class"] for h in child.get("holds", [])] == ["Holder"]  # premise

    rendered = _render_inside(payload, [("openFile", uid), ("click", "fileview|inside")])
    child_id = _iv_id_for(rendered, "class Child")
    base_id = _iv_id_for(rendered, "class Base")
    holder_id = _iv_id_for(rendered, "class Holder")

    child_rel = _iv_rel(rendered, child_id)
    assert base_id in child_rel, (
        "Child's inheritance edge must reach Base's own card: "
        "{!r}".format(child_rel))
    assert holder_id in child_rel, (
        "Child's holds edge must reach Holder's own card: "
        "{!r}".format(child_rel))

    edges = set(_iv_edges(rendered))
    assert (child_id, base_id) in edges, (
        "no drawn edge carries Child's inheritance to Base's own card: "
        "{!r}".format(edges))
    assert (child_id, holder_id) in edges, (
        "no drawn edge carries Child's holds relation to Holder's own "
        "card: {!r}".format(edges))


# ===========================================================================
# 5. a pinned focus; Enter/Space on every control; Escape
# ===========================================================================

def test_a_pinned_focus_dims_outside_its_ring_and_a_second_click_or_ivclear_restores_it(payload):
    """Clicking ivfocus|<gamma> dims everything outside gamma's own ring
    (build_record_a, which never calls or is called by gamma) and never
    dims gamma itself. A second click on the same node, and ivclear|
    separately, must both restore it."""
    uid = "pkg/core.py"
    opened = _render_inside(payload, [("openFile", uid), ("click", "fileview|inside")])
    gamma_id = _iv_id_for(opened, "gamma", exclude=("use_gamma",))
    record_id = _iv_id_for(opened, "build_record_a")

    pinned = _render_inside(payload, [
        ("openFile", uid), ("click", "fileview|inside"),
        ("click", "ivfocus|" + gamma_id)])
    assert "iv-pinned" in _entry_html(pinned, "data-iv-id", gamma_id), (
        "premise: the click actually pinned gamma")
    assert "iv-dim" not in _entry_html(pinned, "data-iv-id", gamma_id), (
        "the pinned node itself must never be dimmed")
    assert "iv-dim" in _entry_html(pinned, "data-iv-id", record_id), (
        "a node outside the pin's ring must be dimmed")

    second_click = _render_inside(payload, [
        ("openFile", uid), ("click", "fileview|inside"),
        ("click", "ivfocus|" + gamma_id), ("click", "ivfocus|" + gamma_id)])
    assert "iv-dim" not in _entry_html(second_click, "data-iv-id", record_id), (
        "a second click on the same pinned node must clear the pin")

    via_ivclear = _render_inside(payload, [
        ("openFile", uid), ("click", "fileview|inside"),
        ("click", "ivfocus|" + gamma_id), ("click", "ivclear|")])
    assert "iv-dim" not in _entry_html(via_ivclear, "data-iv-id", record_id), (
        "ivclear| must clear a pinned focus")


def test_enter_and_space_run_the_switch_and_inside_controls_and_escape_clears_a_pinned_focus(payload):
    """Enter on the Inside chip must select it, exactly as a click would;
    Space on "Show every connection" must run it too; Escape must clear a
    pinned focus -- every path driven through the one keydown listener
    the view installs on `document`, never through a direct call, and
    never replayed on a container-level listener: an in-place re-render
    moves focus to <body>, outside any container, so only a document-level
    listener can ever hear the Escape that follows one."""
    uid = "pkg/core.py"

    switched = _render_inside(payload, [
        ("openFile", uid), ("keydown", "Enter", "fileview|inside")])
    inside_chip = _entry_html(switched, "data-lb", "fileview|inside")
    assert "lb-on" in inside_chip, (
        "Enter on the Inside chip must select it: {!r}".format(inside_chip))

    shown = _render_inside(payload, [
        ("openFile", uid), ("click", "fileview|inside"),
        ("keydown", " ", "ivshowall|")])
    showall_chip = _entry_html(shown, "data-lb", "ivshowall|")
    assert "iv-on" in showall_chip, (
        "Space on Show-every-connection must run it: {!r}".format(showall_chip))

    gamma_id = _iv_id_for(shown, "gamma", exclude=("use_gamma",))
    pinned = _render_inside(payload, [
        ("openFile", uid), ("click", "fileview|inside"),
        ("click", "ivfocus|" + gamma_id)])
    assert "iv-pinned" in _entry_html(pinned, "data-iv-id", gamma_id)  # premise

    escaped = _render_inside(payload, [
        ("openFile", uid), ("click", "fileview|inside"),
        ("click", "ivfocus|" + gamma_id), ("keydown", "Escape", None)])
    assert "iv-pinned" not in _entry_html(escaped, "data-iv-id", gamma_id), (
        "Escape must clear a pinned focus: {!r}".format(
            _entry_html(escaped, "data-iv-id", gamma_id)))


# ===========================================================================
# 6. the left wall names the calling function, graded, with the engine's
#    own site count
# ===========================================================================

def test_the_left_walls_inbound_port_names_the_calling_function_and_its_site_count(payload):
    """use_gamma() calls gamma() twice, the only caller of gamma in the
    whole run, so the engine grades the pair "a": the port must name the
    one calling function, and its site count must equal the engine's own
    recorded count for the pair -- never a guess, never dropped. Both are
    read from the port's OWN decoded visible text, never the raw pane, so
    an &larr; entity and a literal arrow character both pass, and the
    count can never be satisfied by stray text drawn somewhere else."""
    core_uid, caller_uid = "pkg/core.py", "pkg/caller.py"
    gamma_row = _definition(payload, core_uid, "gamma")
    caller_index = next(i for i, n in enumerate(payload["nodes"]) if n["id"] == caller_uid)
    sites = next(n for idx, n in gamma_row.get("callers", []) if idx == caller_index)
    assert sites == 2  # premise: use_gamma() calls gamma() twice, nobody else does

    rendered = _render_inside(payload, [("openFile", core_uid), ("click", "fileview|inside")])
    # the one port whose own scoped text names this exact graded phrase;
    # resolving it also proves no other element on the pane carries it
    port_id = _iv_id_for(rendered, "gamma ← use_gamma()")
    port_text = _strip_tags(_entry_html(rendered, "data-iv-id", port_id))
    assert "gamma ← use_gamma()" in port_text, (
        "the left wall must name the calling FUNCTION, graded 'a': "
        "{!r}".format(port_text))
    assert "{} site".format(sites) in port_text, (
        "the port must carry the engine's own site count ({}): "
        "{!r}".format(sites, port_text))


# ===========================================================================
# 7. "Show every connection" adds hidden edges, never moving a box
# ===========================================================================

def test_show_every_connection_adds_hidden_edges_without_moving_any_box(payload):
    """ivshowall| must draw more connections than the default state --
    this file's own inbound wall pair (pin 6) is hidden until shown -- and
    every node's own box must sit at the identical (x, y) with and
    without it: the layout is always routed against the full show-all
    edge set, so revealing more of it can never move a box. The default
    state's own boxes are checked pairwise-distinct first, a POSITIVE
    companion: without it, every box sitting at one shared origin would
    satisfy the same before/after equality for the wrong reason."""
    uid = "pkg/core.py"
    base_state = _render_inside(payload, [("openFile", uid), ("click", "fileview|inside")])
    shown_state = _render_inside(payload, [
        ("openFile", uid), ("click", "fileview|inside"), ("click", "ivshowall|")])

    before = re.search(r'(\d+) connections? drawn', _strip_tags(base_state))
    after = re.search(r'(\d+) connections? drawn', _strip_tags(shown_state))
    assert before and after, (
        "no connection-count footer found: {!r} / {!r}".format(
            base_state[:300], shown_state[:300]))
    assert int(after.group(1)) > int(before.group(1)), (
        "Show every connection must draw more connections than the "
        "default state: {} -> {}".format(before.group(1), after.group(1)))

    labels = (("alpha", ()), ("Child", ()), ("build_record_a", ()),
             ("gamma", ("use_gamma",)))
    before_boxes = []
    for label, exclude in labels:
        iv_id = _iv_id_for(base_state, label, exclude=exclude)
        assert iv_id in _iv_ids(shown_state), (
            "{!r}'s own id must still exist under show-all".format(label))
        before_xy = _iv_box_xy(base_state, iv_id)
        after_xy = _iv_box_xy(shown_state, iv_id)
        assert before_xy == after_xy, (
            "{!r}'s box moved when Show every connection was toggled: "
            "{} -> {}".format(label, before_xy, after_xy))
        before_boxes.append(before_xy)

    # positive companion: these four boxes sit at pairwise-distinct
    # positions already in the default state, so the equality above
    # cannot pass by every box sitting at one shared origin
    assert len(set(before_boxes)) == len(before_boxes), (
        "the default state's own boxes are not pairwise distinct, so the "
        "before/after equality above proves nothing: {!r}".format(before_boxes))


def test_one_undrawn_caller_callee_pair_is_not_drawn_in_the_singular(tmp_path, no_git):
    """One wall pair left off the canvas reads "1 caller/callee pair in this file's own data is not drawn here".

    Logic: a call written in module-level code reaches another file but is
    written in no function, so no function can be credited with it and its
    pair is counted under "Show every connection" without a line. one_call.py
    makes one such call; two_calls.py makes two, to two files, the control,
    whose footer reads exactly the plural sentence it always has.
    """
    repo = tmp_path / "repo"
    files = {
        "pkg/__init__.py": "",
        "pkg/target_a.py": "def target_alpha():\n    return 1\n",
        "pkg/target_b.py": "def target_beta():\n    return 2\n",
        "pkg/one_call.py": "from pkg.target_a import target_alpha\n\ntarget_alpha()\n",
        "pkg/two_calls.py": ("from pkg.target_a import target_alpha\n"
                             "from pkg.target_b import target_beta\n\n"
                             "target_alpha()\ntarget_beta()\n"),
    }
    for relative_path, text in files.items():
        (repo / relative_path).parent.mkdir(parents=True, exist_ok=True)
        (repo / relative_path).write_text(text, encoding="utf-8")
    advance(repo, ScanConfig(), tmp_path / "out")
    data = omniscient_next.build_data(str(tmp_path / "out"))
    footers = {}
    for uid in ("pkg/one_call.py", "pkg/two_calls.py"):
        index = next(i for i, node in enumerate(data["nodes"]) if node["id"] == uid)
        calls = [edge for edge in data["edges"] if edge["k"] == "call" and edge["s"] == index]
        assert len(calls) == (1 if uid == "pkg/one_call.py" else 2), (uid, calls)  # premise
        rendered = _render_inside(data, [
            ("openFile", uid), ("click", "fileview|inside"), ("click", "ivshowall|")])
        footer = re.search(r'<div class="iv-footer">(.*?)</div>', rendered, re.S)
        assert footer, rendered[-600:]
        footers[uid] = _strip_tags(footer.group(1))
    assert (" · 2 caller/callee pairs in this file's own data are not drawn here "
            "(folder-port cap, or no single function to credit)") in footers["pkg/two_calls.py"], footers
    assert (" · 1 caller/callee pair in this file's own data is not drawn here "
            "(folder-port cap, or no single function to credit)") in footers["pkg/one_call.py"], footers


# ===========================================================================
# 8. "unused" is never the word for a function no other file calls
# ===========================================================================

def test_a_function_no_other_file_calls_is_never_called_unused(payload):
    """alpha is called by nobody, in this file or any other. Its own chip
    must say what the scan actually measured -- "no call recorded" -- and
    the word "unused" must never appear anywhere in the Inside markup: the
    scan cannot see every real caller (a decorator, a route table, a
    framework), so it never claims one."""
    uid = "pkg/core.py"
    alpha = _definition(payload, uid, "alpha")
    assert alpha.get("callers") == [], alpha  # premise: nobody calls alpha, in or out of file

    rendered = _render_inside(payload, [("openFile", uid), ("click", "fileview|inside")])
    alpha_id = _iv_id_for(rendered, "alpha")
    alpha_text = _strip_tags(_entry_html(rendered, "data-iv-id", alpha_id))
    assert "no call recorded" in alpha_text, (
        "a function with no recorded caller must say what was measured: "
        "{!r}".format(alpha_text))
    assert "unused" not in _strip_tags(rendered).lower(), (
        "the word 'unused' must never appear in the Inside markup")


# ===========================================================================
# 9. an empty wall's own sentence, plus the file's own lane note
# ===========================================================================

def test_an_empty_wall_states_the_sentence_and_the_files_own_lane_note(payload):
    """pkg/isolated.py calls nobody and is called by nobody: both walls
    are empty, and the right wall's own empty sentence is followed by
    this file's own lane note, verbatim."""
    uid = "pkg/isolated.py"
    node = _node(payload, uid)
    assert node.get("lane_note"), "premise: a scanned Python file carries its own lane note"

    rendered = _render_inside(payload, [("openFile", uid), ("click", "fileview|inside")])
    visible = _strip_tags(rendered)
    assert "lonely" in visible, (
        "premise: the Inside pane drew something for this file: "
        "{!r}".format(visible[:500]))
    assert "No call from another scanned file into this one was recorded." in visible, (
        "an empty left wall must say so, verbatim: {!r}".format(visible[:1500]))
    assert ("No call from this file into another scanned file was "
            "recorded. " + node["lane_note"]) in visible, (
        "an empty right wall must say so, verbatim, followed by this "
        "file's own lane note: {!r}".format(visible[:1500]))


# ===========================================================================
# 10. the whole drawing in frame: real width/height, no min-width floor,
#     no horizontal scroll
# ===========================================================================

def test_the_whole_inside_drawing_stays_in_frame_with_no_min_width_floor_or_horizontal_scroll(payload):
    """The Inside svg carries its own drawn size as real width/height
    attributes, never a percentage; the stylesheet shrinks it to the
    column with max-width:100% and height:auto, with NO min-width floor;
    and the wrapper around it never scrolls horizontally. A positive
    companion sits beside every one of these checks -- the rule's own
    existence, or the drawing's own attributes -- so a rule that is
    simply absent cannot pass any of them for the wrong reason. Every
    rule either class states anywhere in the sheet is read, not only the
    first: a second rule behind a compound selector or inside an @media
    block could otherwise reinstate the very floor or scroll this pin
    exists to forbid. Every /* ... */ comment is stripped before either
    class is searched for, so a comment merely naming the class (e.g.
    "/* .iv-canvas floor removed */") can never glue onto the next real
    rule's own body and be misread as that rule's text.

    WHAT THIS STILL DOES NOT COVER: a floor or scroll reinstated through a
    selector that never names either class at all, such as
    `.lb-wrap svg{min-width:...}` reaching the same element by a different
    path -- this pin reads the two class selectors named above, not every
    selector that could ever match this svg."""
    uid = "pkg/core.py"
    rendered = _render_inside(payload, [("openFile", uid), ("click", "fileview|inside")])
    # (?![\w-]) rules out a DIFFERENT, longer class merely prefixed by this
    # one's name (iv-canvas-wrap is exactly such a class, on the element
    # that wraps this svg rather than on the svg itself)
    svg = re.search(r'<svg\b[^>]*\bclass="[^"]*\biv-canvas(?![\w-])[^"]*"[^>]*>', rendered)
    assert svg, "no Inside <svg class=\"iv-canvas\"...> found: {!r}".format(rendered[:800])
    tag = svg.group(0)
    view_box = re.search(r'\bviewBox="0 0 ([\d.]+) ([\d.]+)"', tag)
    assert view_box, "the Inside svg carries no viewBox: {!r}".format(tag)
    width_attr = re.search(r'\bwidth="([^"]+)"', tag)
    height_attr = re.search(r'\bheight="([^"]+)"', tag)
    assert width_attr and height_attr, (
        "the Inside svg carries no width/height attribute of its own: "
        "{!r}".format(tag))
    assert width_attr.group(1) == view_box.group(1), (
        "the svg's width must equal its viewBox width, never a "
        "percentage: {!r}".format(tag))
    assert height_attr.group(1) == view_box.group(2), (
        "the svg's height must equal its viewBox height, never a "
        "percentage: {!r}".format(tag))
    # a floor set inline on the svg itself cuts the drawing exactly as one in
    # the stylesheet does
    assert "min-width" not in tag, (
        "the Inside svg carries an inline min-width floor: {!r}".format(tag))

    css = omniscient_next.css_text()
    # strip every /* ... */ comment first: a comment naming one of these
    # classes must never glue onto the NEXT real rule's own body when the
    # patterns below read "everything up to the first {"
    css = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
    # findall, not search: a SECOND rule for the same class -- a compound
    # selector like svg.iv-canvas, or one reinstated inside an @media
    # block -- must be read too, never only the first the sheet happens
    # to state; (?![\w-]) still rules out matching into .iv-canvas-wrap's
    # own rule when reading .iv-canvas's
    canvas_bodies = re.findall(r'\.iv-canvas(?![\w-])[^{]*\{([^}]*)\}', css)
    wrap_bodies = re.findall(r'\.iv-canvas-wrap(?![\w-])[^{]*\{([^}]*)\}', css)
    assert canvas_bodies, "no .iv-canvas rule in the stylesheet"
    assert wrap_bodies, "no .iv-canvas-wrap rule in the stylesheet"
    # positive: at least one .iv-canvas rule carries the shrink-to-column pair
    assert any(re.search(r'max-width\s*:\s*100%', body) and
               re.search(r'height\s*:\s*auto\b', body) for body in canvas_bodies), (
        "no .iv-canvas rule carries both max-width:100% and height:auto, "
        "so it shrinks to the column: {!r}".format(canvas_bodies))
    # negative: EVERY rule either class states, anywhere in the sheet
    # (including inside an @media block), carries neither floor
    for body in canvas_bodies + wrap_bodies:
        assert not re.search(r'min-width', body), (
            ".iv-canvas/.iv-canvas-wrap must carry no min-width floor -- "
            "that floor is what cuts the drawing off at the right edge: "
            "{!r}".format(body))
        # overflow-x, or the overflow shorthand, set to scroll or auto
        assert not re.search(r'overflow(-x)?\s*:\s*(auto|scroll)', body), (
            ".iv-canvas/.iv-canvas-wrap must not scroll horizontally: "
            "{!r}".format(body))


# ===========================================================================
# 11. limit 1 -- an object row on a different line than its definition row
# ===========================================================================

def test_limit_1_an_object_row_on_a_different_line_than_its_definition_still_draws_one_card(payload):
    """KNOWN LIMIT 1: the symbol plane and the
    object plane can name one definition's line differently. THE ONE
    ALLOWED MUTATION: Child's own object row's def_line is pushed off its
    definition row's own line, by hand, on the real scanned payload --
    the only way to force the two planes to disagree without a second
    scanner. Even so, Inside must draw exactly ONE card for Child,
    carrying its real members, and the edges that touch it must still
    reach that one card -- never a second, memberless card beside it."""
    uid = "pkg/core.py"
    child_def = _definition(payload, uid, "Child")
    child_obj = _object_row(payload, uid, "Child")
    assert child_obj["def_line"] == child_def["line"]  # premise: the two planes agree
    child_obj["def_line"] = child_def["line"] + 1000  # THE ONE HAND-MUTATED FIELD

    rendered = _render_inside(payload, [("openFile", uid), ("click", "fileview|inside")])
    visible = _strip_tags(rendered)
    assert visible.count("class Child") == 1, (
        "Child must draw exactly one card even though its object row's "
        "def_line disagrees with its definition row's own line: "
        "{!r}".format(visible[:1500]))

    # Child's own members, read from its OWN card element -- never the
    # pane -- since a second card drawn elsewhere could otherwise supply
    # the same words
    child_id = _iv_id_for(rendered, "class Child")
    card_text = _strip_tags(_entry_html(rendered, "data-iv-id", child_id))
    assert "other" in card_text and "Holder" in card_text, (
        "Child's one card must still carry its own members: "
        "{!r}".format(card_text))

    # the negative reads the SPEC's own memberless sentences, never the
    # retired "no structure recorded" words, and stays scoped to the whole
    # pane: a second card would carry a DIFFERENT data-iv-id, so only a
    # pane-wide read can catch it appearing anywhere at all
    assert "The scan does not read this" not in visible, (
        "a second, memberless card must never appear beside the real one: "
        "{!r}".format(visible[:1500]))
    assert "'s members yet." not in visible, (
        "a second, memberless card must never appear beside the real one: "
        "{!r}".format(visible[:1500]))
    assert "The scan recorded no members for this type." not in visible, (
        "a second, memberless card must never appear beside the real one: "
        "{!r}".format(visible[:1500]))

    base_id = _iv_id_for(rendered, "class Base")
    holder_id = _iv_id_for(rendered, "class Holder")
    child_rel = _iv_rel(rendered, child_id)
    assert base_id in child_rel, "Child's inheritance edge must still reach the one real card"
    assert holder_id in child_rel, "Child's holds edge must still reach the one real card"


# ===========================================================================
# 12. every payload string in the Inside markup is escaped
# ===========================================================================

def test_every_payload_string_in_the_inside_markup_is_escaped(payload):
    """Widget's `mapped` field is typed Map<string, Item>; Tag's first
    operand is written '<b>'. Both carry raw angle brackets a browser
    would read as a tag -- the RAW markup, read directly, must show both
    escaped and must never show either raw form. The escaped type is read
    from the Inside pane's own drawing element (the svg the cards are
    drawn inside), never the whole rendered page, so it cannot pass by
    matching text that belongs to some other part of the page."""
    uid = "ts/shapes.ts"
    widget = _object_row(payload, uid, "Widget")
    mapped = next(f for f in widget["fields"] if f["name"] == "mapped")
    assert mapped["type"] == "Map<string, Item>"  # premise
    tag = _object_row(payload, uid, "Tag")
    assert tag["values"] == ["'<b>'", "'i'"]  # premise

    rendered = _render_inside(payload, [("openFile", uid), ("click", "fileview|inside")])
    assert "Widget" in _strip_tags(rendered) and "Tag" in _strip_tags(rendered), (
        "premise: the Inside pane drew both of these objects: "
        "{!r}".format(rendered[:500]))
    canvas = _iv_canvas_svg(rendered)
    assert "Map&lt;string, Item&gt;" in canvas, (
        "a type carrying angle brackets must render escaped, inside the "
        "Inside pane's own drawing: {!r}".format(canvas[:3000]))
    assert "<string," not in rendered, (
        "the raw, unescaped type must never appear in the markup")
    assert "&lt;b&gt;" in canvas, (
        "a value carrying angle brackets must render escaped, inside the "
        "Inside pane's own drawing: {!r}".format(canvas[:3000]))
    assert "'<b>'" not in rendered, (
        "the raw, unescaped value must never appear in the markup")


# ===========================================================================
# 13. the Inside module's own source never carries a retired word
# ===========================================================================

def _retired_words():
    """The banned-words tuple test_shell_urcode_next.py's own retirement
    pin reads, parsed from ITS source rather than retyped here."""
    source = (pathlib.Path(__file__).resolve().parent /
              "test_shell_urcode_next.py").read_text(encoding="utf-8")
    m = re.search(r'for dead in \((.*?)\):', source, re.S)
    assert m, "premise: test_shell_urcode_next.py's retired-words tuple format changed"
    return re.findall(r'"((?:[^"\\]|\\.)*)"', m.group(1))


def test_the_inside_module_never_carries_the_retired_words():
    """insideview.js ships inside every page, so it is read for the same
    retired words test_shell_urcode_next.py already bans elsewhere."""
    path = pathlib.Path(omniscient_next._DIR) / "insideview.js"
    assert path.exists(), (
        "insideview.js is absent from {}: the Inside module has not been "
        "built".format(omniscient_next._DIR))
    source = path.read_text(encoding="utf-8")
    for word in _retired_words():
        assert word not in source, (
            "retired word {!r} present in insideview.js".format(word))


# ===========================================================================
# 14. a wall attribution only attribute calls back is a "maybe", never
#     definite -- the scan does not record what an attribute call was
#     called on, so it cannot tell `service.get_all()` from
#     `plugin_service.get_all()`
# ===========================================================================

def test_an_inbound_port_states_an_attribute_only_attribution_as_a_maybe_naming_its_candidate(payload):
    """svc/consumer.py reaches svc/items.py's module-level get_all only
    through the alias get_all_items, and the engine records that one site
    against get_all (premise). The only call in consumer.py named get_all
    is consume()'s plugin_service.get_all() -- an attribute call (premise),
    and the scan does not record what it was called on. So items.py's
    left-wall port for consumer.py names consume() as a candidate only: it
    reads "maybe", says why in words, and never states the definite
    "get_all ← consume()". With every connection drawn, no SOLID edge
    joins that port -- a dashed one at most, counted with the connections
    matched by name."""
    items_uid, consumer_uid = "svc/items.py", "svc/consumer.py"
    consumer_index = next(i for i, n in enumerate(payload["nodes"])
                          if n["id"] == consumer_uid)
    get_all = _definition(payload, items_uid, "get_all")
    assert get_all["kind"] == "function"  # premise: module-level, never a method
    # premise: the engine's own sites, as the scan records them
    assert get_all.get("callers") == [[consumer_index, 1]], get_all
    consume = _definition(payload, consumer_uid, "consume")
    calls = _node(payload, consumer_uid)["shapes"][str(consume["line"])]["calls"]
    # premise: consume()'s one call is an attribute call named get_all
    assert [(call["name"], call["kind"]) for call in calls] == [("get_all", "attribute")], calls

    rendered = _render_inside(payload, [
        ("openFile", items_uid), ("click", "fileview|inside"), ("click", "ivshowall|")])
    # premise: every connection is drawn
    assert "iv-on" in _entry_html(rendered, "data-lb", "ivshowall|")
    port_id = _iv_id_for(rendered, "consumer.py")
    port_text = _words(_entry_html(rendered, "data-iv-id", port_id))
    assert "maybe: get_all ← consume()" in port_text, (
        "an attribute-only attribution reads as a maybe naming its "
        "candidate: {!r}".format(port_text))
    assert "called through an attribute" in port_text, (
        "the maybe says why, in words: {!r}".format(port_text))
    # every "get_all ← consume()" the port carries is the maybe form, so the
    # definite statement never appears on its own
    forms = re.findall(r"(maybe: )?get_all ← consume\(\)", port_text)
    assert forms and all(forms), (
        "the definite \"get_all ← consume()\" must never be stated: "
        "{!r}".format(port_text))

    solid, dashed = _solid_and_dashed_edges(rendered)
    assert not [pair for pair in solid if port_id in pair], (
        "an attribute-only attribution draws no solid edge: {!r}".format(solid))
    assert _matched_by_name(rendered) == len(dashed), (
        "a dashed edge is counted with the connections matched by name: "
        "{} dashed, footer {!r}".format(len(dashed), _words(rendered)[-300:]))


def test_a_maybe_line_is_drawn_as_a_maybe_marked_line_with_a_dashed_edge(payload):
    """The maybe is a claim a reader takes in by its look before its words:
    the attribute-only line on items.py's port for consumer.py is drawn with
    the drawing's maybe mark (the `iv-maybe` class the stylesheet sets in
    italics), and with every connection drawn the edge joining that port is
    dashed, never solid."""
    items_uid = "svc/items.py"
    rendered = _render_inside(payload, [
        ("openFile", items_uid), ("click", "fileview|inside"), ("click", "ivshowall|")])
    port_id = _iv_id_for(rendered, "consumer.py")
    port = _entry_html(rendered, "data-iv-id", port_id)
    # premise: the port carries the maybe line in words
    assert "maybe: get_all" in _words(port), _words(port)
    # an element of the port whose class list holds iv-maybe, either quote style
    assert re.search(r"""class=["'][^"']*\biv-maybe\b""", port), (
        "the maybe line is drawn without the maybe mark: {!r}".format(port))
    # the stylesheet gives the mark its look, so the class is never an empty name
    assert re.search(r"\.iv-maybe\b[^{]*\{[^}]*font-style\s*:\s*italic",
                     omniscient_next.css_text()), "no .iv-maybe rule sets the maybe's look"
    solid, dashed = _solid_and_dashed_edges(rendered)
    assert [pair for pair in dashed if port_id in pair], (
        "the maybe's edge is drawn dashed: solid {!r}, dashed {!r}".format(solid, dashed))
    assert not [pair for pair in solid if port_id in pair], solid


def test_an_outbound_port_states_an_attribute_only_attribution_as_a_maybe_naming_its_candidate(payload):
    """The same rule from the calling side: consumer.py's right wall holds
    a port for svc/items.py, the engine's one recorded call site
    (premise), and the only call in consumer.py named like anything
    items.py defines is consume()'s plugin_service.get_all(), an attribute
    call. So that port names consume() as a candidate only -- "maybe", with
    the reason in words -- and with every connection drawn no SOLID edge
    joins it to consume()'s chip or any other: a dashed one at most,
    counted with the connections matched by name."""
    consumer_uid, items_uid = "svc/consumer.py", "svc/items.py"
    index = {n["id"]: i for i, n in enumerate(payload["nodes"])}
    # premise: the engine's one call site from consumer.py into items.py
    assert [edge["w"] for edge in payload["edges"] if edge["k"] == "call" and
            edge["s"] == index[consumer_uid] and edge["t"] == index[items_uid]] == [1]

    rendered = _render_inside(payload, [
        ("openFile", consumer_uid), ("click", "fileview|inside"), ("click", "ivshowall|")])
    # premise: every connection is drawn
    assert "iv-on" in _entry_html(rendered, "data-lb", "ivshowall|")
    port_id = _iv_id_for(rendered, "items.py")
    port_text = _words(_entry_html(rendered, "data-iv-id", port_id))
    assert "maybe" in port_text and "consume()" in port_text, (
        "an attribute-only attribution reads as a maybe naming its "
        "candidate: {!r}".format(port_text))
    assert "called through an attribute" in port_text, (
        "the maybe says why, in words: {!r}".format(port_text))

    solid, dashed = _solid_and_dashed_edges(rendered)
    assert not [pair for pair in solid if port_id in pair], (
        "an attribute-only attribution draws no solid edge: {!r}".format(solid))
    assert _matched_by_name(rendered) == len(dashed), (
        "a dashed edge is counted with the connections matched by name: "
        "{} dashed, footer {!r}".format(len(dashed), _words(rendered)[-300:]))


# ===========================================================================
# 15. every "Also defined here" row is drawn, once, as its own element
# ===========================================================================

def test_every_also_defined_here_row_is_drawn_once_as_its_own_element(payload):
    """db/schema.sql's table and index are database objects the scan lists
    in node.others (premise), which the List shows under "Also defined
    here" (premise). Inside draws each of them once, as its own element
    named by its kind and its name, joined to nothing -- no ring and no
    drawn edge, since the scan records no call to or from either -- so the
    pane's note that it draws the definitions this scan read stays true."""
    uid = "db/schema.sql"
    others = _node(payload, uid)["others"]
    assert [(row["kind"], row["name"]) for row in others] == [
        ("table", "accounts"), ("index", "by_email")], others  # premise
    list_view = _render_inside(payload, [("openFile", uid)])
    for row in others:
        # premise: the List lists it as an "Also defined here" entry
        assert 'data-def="{}"'.format(row["line"]) in list_view, list_view[:1500]

    rendered = _render_inside(payload, [("openFile", uid), ("click", "fileview|inside")])
    edges = _iv_edges(rendered)
    for row in others:
        iv_id = _iv_id_for(rendered, row["kind"] + " " + row["name"])
        assert _iv_rel(rendered, iv_id) == set(), (
            "{!r} is joined to nothing, so its ring is empty".format(row["name"]))
        assert not any(iv_id in pair for pair in edges), (
            "no edge may touch {!r}: {!r}".format(row["name"], edges))


# ===========================================================================
# 16. a traced function no other file calls reads "no call recorded"
# ===========================================================================

def test_a_traced_function_no_other_file_calls_is_badged_no_call_recorded_never_not_traced(payload):
    """ts/lonely.ts carries no shapes (premise), yet the call lane traced
    lonelyTs and recorded no caller: its row carries `callers: []`
    (premise), and the List says "No other file's call to it was
    recorded." (premise). The chip's badge reads the row's own data the
    same way: "no call recorded" -- "not traced" belongs only to a row
    that carries no callers data at all."""
    uid = "ts/lonely.ts"
    assert "shapes" not in _node(payload, uid)  # premise
    row = _definition(payload, uid, "lonelyTs")
    assert row.get("callers") == [], row  # premise: traced, and no caller found
    list_view = _render_inside(payload, [("openFile", uid)])
    assert "No other file's call to it was recorded." in _words(
        _entry_html(list_view, "data-fn", row["line"]))  # premise

    rendered = _render_inside(payload, [("openFile", uid), ("click", "fileview|inside")])
    chip_text = _words(_entry_html(rendered, "data-iv-id", _iv_id_for(rendered, "lonelyTs")))
    assert "no call recorded" in chip_text, (
        "a traced row with no recorded caller reads as the List reads it: "
        "{!r}".format(chip_text))
    assert "not traced" not in chip_text, chip_text
