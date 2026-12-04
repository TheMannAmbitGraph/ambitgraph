"""The Library file page's made-of line and Structure card, pinned against a
real scan.

WHAT THIS FILE PINS: the one-line "made of" summary library.js draws under a
definition with a real object row (node.objects, written by
object_schema.json), and the full card its Structure control opens -- both
drawn by ObjectCard (ambitgraph/omniscient_next/objectcard.js), whose
summary() and render() library.js calls. A direct call to ObjectCard runs
inside a probe that reports a thrown error as data, so a pin fails on what
was or was not drawn, never on a harness crash.

THE FIXTURE IS ITS OWN, separate from test_next_library_functions.py's: that
fixture is Python, Go and JavaScript with no TypeScript classes, interfaces,
intersection or literal-union aliases, or enums. The node harness is
borrowed from that file -- _render, _strip_tags, _entry_html and _node --
because it is generic over whatever payload and actions it is given. This
file keeps its own definition lookup, _definition, rather than that file's
_fn, because a name missing from node.fns must fail as a premise named for
this file's own fixtures, not as a StopIteration raised inside a shared
helper written for the other file's rows.
"""
import html
import json
import re
from pathlib import Path

import pytest

import jsexec
from ambitgraph import omniscient_next
from ambitgraph.config import ScanConfig
from ambitgraph.pipeline import advance
# the node harness and the payload-reading helpers are generic over the
# payload and actions handed to them, so this file's own fixture repo runs
# through the same borrowed machinery rather than a second copy of it
from test_next_library_functions import _entry_html, _node, _render, _strip_tags
# no_git is a conftest.py fixture; pytest makes it available to floor_out's
# own parameter list below with no import needed, the same way every other
# test file in this directory reaches it


# ===========================================================================
# the fixture repository: TypeScript shapes that carry an object row (a
# class, an interface, an intersection alias, a literal-union alias, two
# enums), one TypeScript shape that carries none, and a Python class whose
# base the scan resolves through an aliased import
# ===========================================================================

# an interface name long enough that its card's title cannot fit one row at
# the size the title is drawn, so the title must take a second row
_LONG_INTERFACE = "AnInterfaceWhoseNameIsLongEnoughToNeedTwoTitleRowsOnItsOwnStructureCard"
# a string literal over 120 characters long with no spaces, quotes as
# written: a value a card can show whole only by breaking it across rows
_LONG_LITERAL = "'" + "-".join("segment%02d" % i for i in range(13)) + "'"

_FIXTURE_FILES = {
    # Store: a class with a written base, two written interfaces, a
    # private field, an optional field, an accessor and an ordinary method
    # -- the one row the full worked example of a made-of line is checked
    # against
    "ts/store.ts": (
        "interface Disposable {\n"
        "  dispose(): void;\n"
        "}\n\n"
        "interface Serializable {\n"
        "  serialize(): string;\n"
        "}\n\n"
        "class BaseStore {\n"
        "  base: number;\n"
        "}\n\n"
        "export class Store extends BaseStore implements Disposable, Serializable {\n"
        "  private items: Item[] = [];\n"
        "  count?: number;\n"
        "  get size(): number {\n"
        "    return this.items.length;\n"
        "  }\n"
        "  add(item: Item): void {\n"
        "    this.items.push(item);\n"
        "  }\n"
        "}\n"
    ),
    # Variant: a literal-union alias, quotes as written.
    # Color: an enum of ten members, past the eight-value fold.
    # Empty: an enum with no members at all.
    # Tag: a literal-union alias whose two operands carry markup characters,
    # as written -- a made-of line built by string concatenation rather than
    # through the page's own escaper would leak a raw tag into the page.
    "ts/values.ts": (
        "type Variant = 'primary' | \"secondary\";\n\n"
        "enum Color {\n"
        "  Red, Green, Blue, Yellow, Purple, Orange, Pink, Black, White, Grey\n"
        "}\n\n"
        "enum Empty {}\n\n"
        "type Tag = '<b>' | 'i';\n"
    ),
    # Props: an intersection alias, built on a written base with its own
    # two fields, one of them optional.
    # Id: a union of two plain type keywords -- not a union of literal
    # VALUES and not an object type, so the row is never admitted at all.
    "ts/shapes.ts": (
        "interface BaseProps {\n"
        "  id: string;\n"
        "}\n\n"
        "type Props = BaseProps & { label: string; size?: number };\n\n"
        "type Id = string | number;\n"
    ),
    # Wide: an interface with nine fields, one past the eight-field fold a
    # closed card is to offer and a full card must never apply.
    "ts/wide.ts": (
        "interface Wide {\n"
        "  a: number;\n"
        "  b: number;\n"
        "  c: number;\n"
        "  d: number;\n"
        "  e: number;\n"
        "  f: number;\n"
        "  g: number;\n"
        "  h: number;\n"
        "  i: number;\n"
        "}\n"
    ),
    # Wrap: one field whose type is 130 characters with no spaces at all
    # (a full card must wrap it, never cut it with an ellipsis), and one
    # field whose type carries angle brackets a card must escape.
    "ts/wrap.ts": (
        "interface Wrap {\n"
        "  nested: Map<string,Array<Map<string,Array<Map<string,Array<Map<"
        "string,Array<Map<string,Array<Map<string,Array<Map<string,Item"
        ">>>>>>>>>>>>>;\n"
        "  mapped: Map<string, Item>;\n"
        "}\n"
    ),
    # Base/Widget: a Python base class imported under an alias, so the
    # written base ("Parent") and the scan's own resolved name ("Base")
    # differ and a card that named the wrong one would be caught.
    "py/base.py": (
        "class Base:\n"
        "    def root(self):\n"
        "        return 1\n"
    ),
    "py/widget.py": (
        "from py.base import Base as Parent\n\n\n"
        "class Widget(Parent):\n"
        '    """A Widget."""\n'
        "    name: str\n"
        "    size: int = 0\n\n"
        "    def paint(self):\n"
        "        return 1\n"
    ),
    # Zoned/Audited/Contact: a Python class written with a base outside the
    # scanned code first (Exception), then two bases the scan resolves
    # (Zoned, Audited, defined beside it). The written order differs from
    # the alphabetical one, from resolved-first and from its reverse, so a
    # line that sorts, regroups or reverses its bases cannot match it
    "py/contact.py": (
        "class Zoned:\n"
        "    def zone(self):\n"
        "        return 1\n\n\n"
        "class Audited:\n"
        "    def audit(self):\n"
        "        return 1\n\n\n"
        "class Contact(Exception, Zoned, Audited):\n"
        "    def reach(self):\n"
        "        return 1\n"
    ),
    # an interface whose title needs two rows on its card
    "ts/long.ts": "interface " + _LONG_INTERFACE + " {\n  id: number;\n}\n",
    # Slug: a literal-union alias whose first value is the long literal above
    "ts/slug.ts": "type Slug = " + _LONG_LITERAL + " | 'short';\n",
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
# payload lookup helpers specific to this file: the object plane
# ===========================================================================

def _object_row(data, uid, name):
    """The first row named `name` in file `uid`'s object list (node.objects),
    the half of the payload ObjectCard.rowFor matches a function row
    against."""
    node = _node(data, uid)
    return next(row for row in node.get("objects", []) if row["name"] == name)


def _has_object_row(data, uid, name):
    """Whether file `uid` carries an object row named `name` at all."""
    return any(row["name"] == name for row in _node(data, uid).get("objects", []))


def _definition(data, uid, name):
    """The row named `name` among file `uid`'s own definition entries
    (node.fns) -- the half of the payload that carries the `line` an
    entry is drawn and scoped at. Asserted as a NAMED premise rather than
    read with a bare `next(...)`, so a producer change that stops listing
    some kind of row in fns (a never-constructed class filed elsewhere, for
    example) reds here with its own stated reason instead of as a
    StopIteration raised inside a shared helper and blamed on whichever
    pin happened to call it first."""
    row = next((r for r in _node(data, uid).get("fns", []) if r["name"] == name),
                None)
    assert row is not None, (
        "premise: the scan lists {} among {}'s definitions (node.fns)"
        .format(name, uid))
    return row


# ===========================================================================
# the direct-ObjectCard harness: calls summary()/render() over a real
# object row with no page involved, for the pins that are about the card's
# own words rather than about where library.js places it
# ===========================================================================

def _object_card_probe(body, **objects):
    """Runs `body` -- a JS function body that must `return` a JSON-safe
    value -- against library.js and the modules it needs, as the page serves
    them (a requested module the page does not serve is skipped by
    jsexec.served_source). Each keyword argument is bound to a
    `var NAME = <that JSON value>;` declaration before `body` runs, so a
    real object row or function row read from the payload can be handed in
    without hand-building one.

    A thrown error -- ObjectCard undefined on a tree that does not serve
    objectcard.js -- is caught and returned as {"error": "..."}, so a pin
    that calls this reads its red off the dict, never off a node crash.
    """
    if not jsexec.NODE:
        pytest.skip("node not available")
    js_source = jsexec.served_source(
        omniscient_next._DIR, "library.js",
        deps=("escape.js", "paths.js", "charts.js", "graph.js", "objectcard.js"))
    lines = [js_source, ""]
    for name, value in objects.items():
        lines.append("var {} = {};".format(name, json.dumps(value)))
    lines.append("var __RESULT;")
    lines.append("try {")
    lines.append("  __RESULT = {value: (function(){ " + body + " })()};")
    lines.append("} catch (err) {")
    # the message alone, never the whole Error object: a thrown
    # ReferenceError round-trips through JSON as {} and loses the one
    # thing a reader needs, its own text
    lines.append("  __RESULT = {error: String(err && err.message || err)};")
    lines.append("}")
    lines.append("console.log(JSON.stringify(__RESULT));")
    return jsexec.node_eval("\n".join(lines), {})


_RENDER_CALL = "return ObjectCard.render(row);"

# the entry's own made-of element, matched by its class rather than by a
# window of surrounding entry text; the backreference requires its own
# closing tag, which is correct for a plain-text element with nothing
# nested inside it
_MADE_OF_RE = re.compile(
    r'<(\w+)[^>]*\bclass="[^"]*\blb-made-of\b[^"]*"[^>]*>(.*?)</\1>', re.S)


def _visible_card_text(raw_markup):
    """A card's VISIBLE text: every tag collapses to one separating space
    (so two adjacent elements' words never fuse), entities are unescaped,
    and every run of whitespace then collapses to one space -- fair to a
    card that draws each word in its own <tspan>, which a raw-markup
    phrase search would wrongly miss."""
    return re.sub(r"\s+", " ", _strip_tags(raw_markup)).strip()


def _fold_card(opened_entry, line):
    """The card the Structure fold drew for the control at `data-lb="schema|
    <line>"`: the first `<svg` ... matching `</svg>` that FOLLOWS that
    control in the opened entry's markup. The entry also holds the made-of
    SUMMARY line, which folds its own count ("+N more") on its own
    threshold -- a check that wants the OPENED CARD's own text, never the
    summary's, must read this, not the whole entry."""
    marker = 'data-lb="schema|{}"'.format(line)
    marker_at = opened_entry.find(marker)
    assert marker_at != -1, (
        "no schema|{} control in the opened entry: {!r}"
        .format(line, opened_entry))
    svg_at = opened_entry.find("<svg", marker_at)
    assert svg_at != -1, (
        "the Structure fold's own control is present but no <svg card "
        "follows it: {!r}".format(opened_entry))
    close_at = opened_entry.find("</svg>", svg_at)
    assert close_at != -1, (
        "the opened entry's <svg card is never closed: {!r}"
        .format(opened_entry))
    return opened_entry[svg_at:close_at + len("</svg>")]


# ===========================================================================
# a TypeScript class's made-of line
# ===========================================================================

def test_a_typescript_classs_entry_reads_one_made_of_line(payload):
    """Store's made-of line states what it is built from, read straight off
    the real object row the scan recorded for it: its written base, its two
    written interfaces, its two fields (one optional) and its two methods
    (its accessor counts as one)."""
    uid = "ts/store.ts"
    store = _object_row(payload, uid, "Store")
    # premise: the fixture's own shape, so a later change to it cannot
    # silently stop testing what this pin claims to test
    assert store["bases"] == ["BaseStore"]
    assert store["implements"] == ["Disposable", "Serializable"]
    assert [f["name"] for f in store["fields"]] == ["items", "count"]
    # premise: matches the expected line's "items, count?" -- the "?" marks
    # exactly the second field as optional, never the first
    assert [f["optional"] for f in store["fields"]] == [False, True]
    assert [m["name"] for m in store["methods"]] == ["size", "add"]
    probe = _object_card_probe("return ObjectCard.summary(row);", row=store)
    expected = ("built on BaseStore · implements Disposable, Serializable "
               "· 2 fields: items, count? · 2 methods")
    assert probe.get("value") == expected, probe


# ===========================================================================
# the ENTRY carries the made-of text, not only ObjectCard.summary
# in isolation
# ===========================================================================

def test_an_entrys_made_of_element_is_exactly_one_and_matches_the_cards_own_words(
        payload):
    """test_a_typescript_classs_entry_reads_one_made_of_line above calls
    ObjectCard.summary directly, over a hand-picked row -- it never looks
    at the entry library.js actually draws. A `_madeOfLine` that names
    another row's summary, draws an empty element, draws the summary
    twice, or leaves it unescaped, would still pass that test. Store's and
    Variant's own entries must each carry EXACTLY ONE `lb-made-of` element,
    and its stripped text must equal the probe's own summary(row) for that
    row -- the one true source of what the line is supposed to say."""
    cases = (
        ("ts/store.ts", "Store"),
        ("ts/values.ts", "Variant"),
    )
    for uid, name in cases:
        row = _object_row(payload, uid, name)
        def_row = _definition(payload, uid, name)
        probe = _object_card_probe("return ObjectCard.summary(row);", row=row)

        rendered = _render(payload, [("openFile", uid)])
        entry = _entry_html(rendered, "data-def", def_row["line"])
        # exactly one lb-made-of element in the entry, counted on the raw
        # markup rather than on whatever the depth-aware parser below finds,
        # so a second one could never hide behind the first
        assert entry.count('class="lb-made-of"') == 1, (name, entry)
        made_of = _entry_html(entry, "class", "lb-made-of")
        text = _visible_card_text(made_of)
        assert text == probe.get("value"), (name, probe, text)


# ===========================================================================
# values-made objects -- a literal-union alias, a long enum, an
# empty enum
# ===========================================================================

def test_a_literal_union_alias_and_an_enum_read_one_of_their_operands_and_an_empty_enum_says_so(
        payload):
    """Variant's two operands read back with the exact quote characters the
    source wrote. Color is ten members long, past the eight-value fold, so
    its summary names the first eight and counts the rest. Empty declares
    none, so its summary says so rather than reading 'one of' nothing."""
    uid = "ts/values.ts"
    variant = _object_row(payload, uid, "Variant")
    color = _object_row(payload, uid, "Color")
    empty = _object_row(payload, uid, "Empty")
    assert variant["values"] == ["'primary'", '"secondary"']  # premise
    assert len(color["values"]) == 10  # premise: past the eight-value fold
    assert empty["values"] == []  # premise: a real empty enum

    probe_variant = _object_card_probe("return ObjectCard.summary(row);", row=variant)
    assert probe_variant.get("value") == "one of 'primary' · \"secondary\"", probe_variant

    probe_color = _object_card_probe("return ObjectCard.summary(row);", row=color)
    expected_color = ("one of Red · Green · Blue · Yellow · "
                      "Purple · Orange · Pink · Black · +2 more")
    assert probe_color.get("value") == expected_color, probe_color

    probe_empty = _object_card_probe("return ObjectCard.summary(row);", row=empty)
    assert probe_empty.get("value") == "declares no members", probe_empty


# ===========================================================================
# markup characters in a value render escaped in the made-of LINE
# ===========================================================================

def test_a_literal_union_alias_with_markup_characters_in_a_value_renders_them_escaped_in_the_made_of_line(
        payload):
    """Tag's two operands are written '<b>' and 'i', carrying the exact
    characters a browser would read as a tag.
    test_a_types_markup_characters_render_as_escaped_text_never_as_a_raw_tag
    pins this escaping for the opened CARD; no other fixture shape puts a
    markup character in a summary-visible part, so only this pin catches a
    `_madeOfLine` that escapes the card but concatenates the LINE raw."""
    uid = "ts/values.ts"
    tag = _object_row(payload, uid, "Tag")
    assert tag["values"] == ["'<b>'", "'i'"]  # premise: the real scan's own operand text
    tag_def = _definition(payload, uid, "Tag")

    rendered = _render(payload, [("openFile", uid)])
    # read the RAW page markup, never _entry_html's rebuild: that parser
    # decodes entities in text, so an escaped line and a raw one rebuild alike
    entry_at = rendered.find('data-def="{}"'.format(tag_def["line"]))
    assert entry_at != -1, "no entry for Tag on the page"
    # the entry's markup up to the next entry's own start, raw
    next_at = rendered.find('data-def="', entry_at + 1)
    raw_entry = rendered[entry_at:next_at if next_at != -1 else len(rendered)]
    made_of = _MADE_OF_RE.findall(raw_entry)
    assert len(made_of) == 1, (made_of, raw_entry)
    raw_made_of = made_of[0][1]
    assert "&lt;b&gt;" in raw_made_of, raw_made_of
    assert "'<b>'" not in raw_made_of, raw_made_of


# ===========================================================================
# an intersection alias
# ===========================================================================

def test_an_intersection_alias_reads_its_written_base_then_its_own_fields(payload):
    """Props is BaseProps intersected with an object literal of its own: its
    summary names the written base, then its own two fields, one of them
    marked optional."""
    uid = "ts/shapes.ts"
    props = _object_row(payload, uid, "Props")
    assert props["bases"] == ["BaseProps"]  # premise
    assert [f["name"] for f in props["fields"]] == ["label", "size"]  # premise
    # premise: matches the expected line's "label, size?" -- the "?" marks
    # exactly the second field as optional, never the first
    assert [f["optional"] for f in props["fields"]] == [False, True]
    probe = _object_card_probe("return ObjectCard.summary(row);", row=props)
    assert probe.get("value") == "built on BaseProps · 2 fields: label, size?", probe


# ===========================================================================
# a definition with no object row at all, beside its row-bearing sibling
# ===========================================================================

def test_a_definition_with_no_object_row_shows_neither_a_made_of_line_nor_a_structure_control_while_its_sibling_shows_both(
        payload):
    """Id is a union of two type keywords, not of literal values and not an
    object type, so jsobjects admits no row for it at all -- its entry must
    carry no made-of line and no Structure control. Props, in the same
    file, has a real row and is the POSITIVE COMPANION: without it, two
    absent controls would be just as absent from a page drawing nothing at
    all."""
    uid = "ts/shapes.ts"
    assert not _has_object_row(payload, uid, "Id")      # premise
    assert _has_object_row(payload, uid, "Props")        # premise
    id_row = _definition(payload, uid, "Id")
    props_row = _definition(payload, uid, "Props")
    rendered = _render(payload, [("openFile", uid)])
    id_entry = _entry_html(rendered, "data-def", id_row["line"])
    props_entry = _entry_html(rendered, "data-def", props_row["line"])

    assert "lb-made-of" not in id_entry
    assert 'data-lb="schema|{}"'.format(id_row["line"]) not in id_entry

    # the positive companion: Props has a real object row, so its entry
    # carries both the made-of line and the Structure control
    assert "lb-made-of" in props_entry, (
        "Props carries a real object row but its entry draws no made-of "
        "line: %r" % props_entry)
    assert 'data-lb="schema|{}"'.format(props_row["line"]) in props_entry, (
        "Props carries a real object row but its entry offers no Structure "
        "control: %r" % props_entry)


# ===========================================================================
# a wide interface's closed control, opened
# ===========================================================================

def test_a_wide_interfaces_made_of_summary_names_six_fields_and_folds_the_rest(
        payload):
    """Wide carries nine fields. Its made-of summary line names only the
    first six, by name, then folds the remaining three into a count -- a
    different threshold from the eight-value fold a values row's summary
    uses (Color's, pinned above), and from the full card opened below,
    which lists every one of the nine."""
    uid = "ts/wide.ts"
    wide = _object_row(payload, uid, "Wide")
    assert [f["name"] for f in wide["fields"]] == list("abcdefghi")  # premise
    probe = _object_card_probe("return ObjectCard.summary(row);", row=wide)
    expected = "9 fields: a, b, c, d, e, f, +3 more"
    assert probe.get("value") == expected, probe


def test_an_interface_past_its_made_of_summarys_field_fold_offers_a_closed_structure_control_that_lists_every_field_when_opened(
        payload):
    """Wide carries nine fields, more than its made-of summary line names
    (pinned exactly, above). Its entry must still offer a closed
    '▸ Structure' control, and opening it must list every one of the nine
    fields by name with no '+N more' -- the fold belongs to the SUMMARY
    line only, never to the full card."""
    uid = "ts/wide.ts"
    row = _definition(payload, uid, "Wide")
    obj_row = _object_row(payload, uid, "Wide")
    assert len(obj_row["fields"]) == 9  # premise: one past the fold

    rendered = _render(payload, [("openFile", uid)])
    entry = _entry_html(rendered, "data-def", row["line"])
    control = 'data-lb="schema|{}"'.format(row["line"])
    assert control in entry, (
        "no Structure control rendered for Wide: %r" % entry)
    assert "▸ Structure" in _strip_tags(entry), entry

    opened = _render(payload, [
        ("openFile", uid), ("click", "schema|{}".format(row["line"]))])
    entry = _entry_html(opened, "data-def", row["line"])
    # scoped to the fold's own card, never the whole entry: the entry also
    # holds the made-of SUMMARY line, which folds on its own threshold and
    # would otherwise satisfy both checks below for the wrong reason
    card_text = _strip_tags(_fold_card(entry, row["line"]))
    # each one-letter field must appear as its own card row, "a number":
    # the bare letter alone would match any word on the page
    for field in obj_row["fields"]:
        assert re.search(r"\b%s\s+number\b" % re.escape(field["name"]), card_text), (
            field["name"], card_text)
    # the fold line a capped card draws, "+N more fields"
    assert not re.search(r"\+\d+ more", card_text), card_text


# ===========================================================================
# a values row (a literal-union alias or an enum) carries an object
# row the same as a class or interface, so it offers the same control
# ===========================================================================

def test_an_enum_offers_a_structure_control_that_lists_every_member_when_opened(
        payload):
    """A values row DOES have an object row -- the same ground Wide's
    Structure-control test above stands on -- so it offers the Structure
    control the same way: Color's entry offers it, and opening it lists
    every one of Color's ten members by name, with no '+N more'. The
    eight-value fold (pinned by
    test_a_literal_union_alias_and_an_enum_read_one_of_their_operands_and_an_empty_enum_says_so)
    belongs to the made-of SUMMARY line only, never to the opened card."""
    uid = "ts/values.ts"
    color = _object_row(payload, uid, "Color")
    color_def = _definition(payload, uid, "Color")
    assert len(color["values"]) == 10  # premise: past the eight-value fold

    rendered = _render(payload, [("openFile", uid)])
    entry = _entry_html(rendered, "data-def", color_def["line"])
    control = 'data-lb="schema|{}"'.format(color_def["line"])
    assert control in entry, (
        "no Structure control rendered for Color: %r" % entry)

    opened = _render(payload, [
        ("openFile", uid), ("click", "schema|{}".format(color_def["line"]))])
    entry = _entry_html(opened, "data-def", color_def["line"])
    # scoped to the fold's own card, never the whole entry: eight of
    # Color's ten members would otherwise also be satisfied by the
    # made-of SUMMARY line's own eight-value fold, proving nothing about
    # the opened card itself
    card_text = _strip_tags(_fold_card(entry, color_def["line"]))
    for member in color["values"]:
        assert re.search(r"\b%s\b" % re.escape(member), card_text), (
            member, card_text)
    assert not re.search(r"\+\d+ more", card_text), card_text


# ===========================================================================
# a Python class's Structure fold
# ===========================================================================

def test_a_python_classs_structure_fold_lists_its_fields(payload):
    """Widget's own object row carries two fields; opening its Structure
    fold lists both, each with the type the scan recorded."""
    uid = "py/widget.py"
    row = _definition(payload, uid, "Widget")
    obj_row = _object_row(payload, uid, "Widget")
    assert [f["name"] for f in obj_row["fields"]] == ["name", "size"]  # premise

    rendered = _render(payload, [("openFile", uid)])
    entry = _entry_html(rendered, "data-def", row["line"])
    control = 'data-lb="schema|{}"'.format(row["line"])
    assert control in entry, (
        "no Structure control rendered for Widget: %r" % entry)

    opened = _render(payload, [
        ("openFile", uid), ("click", "schema|{}".format(row["line"]))])
    opened_text = _strip_tags(_entry_html(opened, "data-def", row["line"]))
    # each field as its own card row, its name followed by its recorded type
    for field in obj_row["fields"]:
        assert re.search(r"\b%s\s+%s\b" % (re.escape(field["name"]), re.escape(field["type"])),
                         opened_text), (field, opened_text)


# ===========================================================================
# access words and the optional mark, on a card row
# ===========================================================================

def test_a_private_members_card_row_reads_its_access_word_and_an_optional_field_reads_a_question_mark(
        payload):
    """Store's `items` field is private; its card row must read the access
    word. Store's `count` field is optional; its card row must read a
    trailing '?' after the name."""
    uid = "ts/store.ts"
    store = _object_row(payload, uid, "Store")
    items = next(f for f in store["fields"] if f["name"] == "items")
    count = next(f for f in store["fields"] if f["name"] == "count")
    assert items["visibility"] == "private" and not items["optional"]  # premise
    assert count["optional"] and count["visibility"] != "private"      # premise

    probe = _object_card_probe(_RENDER_CALL, row=store)
    # the card's VISIBLE text, never raw markup: a correct card that puts
    # the access word in its own <tspan> must still pass
    value = _visible_card_text(probe.get("value", ""))
    assert "private items" in value, probe
    assert "count?" in value, probe


# ===========================================================================
# an accessor's signature, as written
# ===========================================================================

def test_an_accessors_card_row_keeps_get_as_written(payload):
    """Store's size accessor is a getter; its card row must read the
    signature exactly as the source wrote it, 'get' included."""
    uid = "ts/store.ts"
    store = _object_row(payload, uid, "Store")
    size = next(m for m in store["methods"] if m["name"] == "size")
    assert size["signature"] == "get size(): number"  # premise
    probe = _object_card_probe(_RENDER_CALL, row=store)
    # the card's VISIBLE text, never raw markup: a correct card that puts
    # the signature across its own <tspan> must still pass
    assert "get size(): number" in _visible_card_text(probe.get("value", "")), probe


# ===========================================================================
# written bases for TypeScript, resolved bases for Python
# ===========================================================================

def test_a_typescript_card_names_its_bases_as_written_and_a_python_card_names_the_scans_resolved_base(
        payload):
    """Store's row carries no bases_resolved key at all (TypeScript is
    outside RELATED_LANGS), so its card must name BaseStore as written and
    never claim a resolved base or an absence of one. Widget's base is
    written as 'Parent', an import alias, but the scan resolved it to the
    real class 'Base' -- Widget's card must name the resolved class, never
    the alias."""
    ts_uid, py_uid = "ts/store.ts", "py/widget.py"
    store = _object_row(payload, ts_uid, "Store")
    assert "bases_resolved" not in store  # premise: TS rows never carry it
    probe_ts = _object_card_probe(_RENDER_CALL, row=store)
    # the card's VISIBLE text, never raw markup: a correct card that splits
    # "built on BaseStore" across its own <tspan>s must still pass
    ts_value = _visible_card_text(probe_ts.get("value", ""))
    assert "built on BaseStore" in ts_value, probe_ts
    # what it implements is its own row, never folded into "built on"
    assert "implements Disposable, Serializable" in ts_value, probe_ts
    assert "built on BaseStore, Disposable" not in ts_value, probe_ts
    assert "no bases" not in ts_value.lower(), probe_ts

    widget = _object_row(payload, py_uid, "Widget")
    assert widget.get("bases") == ["Parent"]  # premise: written under an alias
    # premise: the scan must resolve the alias to Base's real name -- by
    # NAME only, so an engine key added beside it cannot break this premise
    assert [b["name"] for b in widget.get("bases_resolved", [])] == ["Base"], (
        "premise: the scan must resolve the alias to Base's real name "
        "(got %r)" % widget.get("bases_resolved"))
    probe_py = _object_card_probe(_RENDER_CALL, row=widget)
    py_value = _visible_card_text(probe_py.get("value", ""))
    assert "built on Base" in py_value, probe_py
    assert "Parent" not in py_value, probe_py


# ===========================================================================
# a long, space-free type wraps rather than being cut with an ellipsis
# ===========================================================================

def test_a_full_card_wraps_a_long_space_free_type_without_an_ellipsis(payload):
    """Wrap's `nested` field is 130 characters with no spaces at all. A full
    card must show every one of those characters, in order, and never cut
    it with an ellipsis -- whatever row-splitting it does to wrap the text
    may only insert whitespace at the break points, never drop a
    character."""
    uid = "ts/wrap.ts"
    wrap = _object_row(payload, uid, "Wrap")
    nested = next(f for f in wrap["fields"] if f["name"] == "nested")
    assert len(nested["type"]) >= 120 and " " not in nested["type"]  # premise

    probe = _object_card_probe(_RENDER_CALL, row=wrap)
    value = probe.get("value", "")
    visible = _strip_tags(value)
    # every character the wrap may have inserted between rows is
    # whitespace, so removing all whitespace must reconstitute the
    # original, unbroken and uncut, as one contiguous substring
    visible_no_space = re.sub(r"\s+", "", visible)
    assert nested["type"] in visible_no_space, probe
    assert "…" not in value, probe  # the ellipsis character, never used
    # wrapped, not overflowing: element-agnostic, so a one-<text>-many-<tspan>
    # wrap and a many-<text> wrap both pass and only a truly unbroken node
    # fails. Every text NODE (not a whole element, which may nest several)
    # is the text between two tags; a wrap that puts each line in its own
    # <tspan> inside one <text> leaves that outer <text>'s own node empty
    escaped_type = nested["type"].replace("<", "&lt;").replace(">", "&gt;")
    text_nodes = re.split(r"<[^>]+>", value)
    visible_nodes = [re.sub(r"\s+", "", node) for node in text_nodes if node.strip()]
    assert visible_nodes and not any(escaped_type in node for node in visible_nodes), probe


# ===========================================================================
# a Structure fold closes when another file is opened and this one
# is returned to
# ===========================================================================

def test_opening_another_file_and_coming_back_finds_the_structure_fold_closed(payload):
    """Opens Store's Structure fold, opens a different file, then opens
    Store's file again: the fold must be closed, because openFile is to
    reset every open Structure fold, never carry one over from a file the
    reader already left. Both open/closed checks are scoped to the
    Structure control's OWN element (data-lb="schema|<line>"), because
    '▾ Close' is also the Diagram fold's label -- reading the whole entry's
    text would let an unrelated Diagram fold decide this pin. Before it is
    closed, the fold's own opened content is read through the PAGE: Store's
    method row 'add' and its accessor row 'get size(): number' must both
    appear, not only in ObjectCard.render's direct output (pinned by
    test_the_opened_structure_fold_is_exactly_what_objectcard_render_returns)."""
    uid_a, uid_b = "ts/store.ts", "ts/wide.ts"
    row = _definition(payload, uid_a, "Store")
    schema_lb = "schema|{}".format(row["line"])
    rendered = _render(payload, [("openFile", uid_a)])
    entry = _entry_html(rendered, "data-def", row["line"])
    control = 'data-lb="{}"'.format(schema_lb)
    assert control in entry, (
        "no Structure control rendered for Store, so opening it, "
        "switching files and coming back cannot be exercised: %r" % entry)

    opened = _render(payload, [
        ("openFile", uid_a), ("click", schema_lb)])
    opened_control = _strip_tags(_entry_html(opened, "data-lb", schema_lb)).strip()
    assert opened_control == "▾ Close", opened_control
    opened_entry = _entry_html(opened, "data-def", row["line"])
    # scoped to the fold's own card: a closed entry's signature list already
    # shows both of these, so reading the whole entry would pass whether or
    # not the click actually opened anything
    card_text = _strip_tags(_fold_card(opened_entry, row["line"]))
    assert re.search(r"\badd\b", card_text), card_text
    assert "get size(): number" in card_text, card_text

    back = _render(payload, [
        ("openFile", uid_a), ("click", schema_lb),
        ("openFile", uid_b), ("openFile", uid_a)])
    back_control = _strip_tags(_entry_html(back, "data-lb", schema_lb)).strip()
    assert back_control == "▸ Structure", (
        "the Structure fold stayed open across openFile: %r" % back_control)


# ===========================================================================
# no drawer keyed on node.schemas exists for a row with no object row,
# beside the row that has one
# ===========================================================================

def test_a_node_carrying_a_schemas_map_shows_no_structure_control_for_a_row_with_no_object_row(
        payload):
    """A `node.schemas` map is never a reason to offer a Structure control:
    only an object row is. Id has no object row and shows no control even
    though node.schemas carries an entry for its line; Props, which has a
    real row, is the POSITIVE COMPANION and still shows one.

    THE ONE HAND-MUTATED NODE THIS FILE PERMITS: no pipeline stage writes
    node.schemas, so it is set directly on the real scanned payload -- the
    only way to show that a drawer keyed on it does not exist.
    """
    uid = "ts/shapes.ts"
    id_row = _definition(payload, uid, "Id")
    props_row = _definition(payload, uid, "Props")
    node = _node(payload, uid)
    node["schemas"] = {str(id_row["line"]): {}, str(props_row["line"]): {}}

    rendered = _render(payload, [("openFile", uid)])
    id_entry = _entry_html(rendered, "data-def", id_row["line"])
    props_entry = _entry_html(rendered, "data-def", props_row["line"])

    assert 'data-lb="schema|{}"'.format(props_row["line"]) in props_entry, (
        "positive companion: Props carries a real object row, so a "
        "Structure control must still be offered for it")
    assert 'data-lb="schema|{}"'.format(id_row["line"]) not in id_entry, (
        "Id carries no object row, so no Structure control may be offered "
        "for it -- a drawer reading node.schemas offered one: %r" % id_entry)


# ===========================================================================
# one renderer -- the opened fold is ObjectCard's own markup
# ===========================================================================

def test_the_opened_structure_fold_is_exactly_what_objectcard_render_returns(payload):
    """Whatever markup an opened Structure fold shows for Store is exactly
    what ObjectCard.render returns for that row -- never a second drawing
    library.js builds for itself. An ObjectCard the page does not serve is
    reported by the probe as data, and the test fails on that by name.
    Opening the fold must draw exactly one more <svg than the same entry
    closed -- robust to any other drawing the entry may carry beside it,
    unlike a bare count of the opened entry alone."""
    uid = "ts/store.ts"
    store = _object_row(payload, uid, "Store")
    fn_row = _definition(payload, uid, "Store")
    probe = _object_card_probe(_RENDER_CALL, row=store)
    if "error" in probe:
        pytest.fail("no Structure fold / no ObjectCard: %s" % probe["error"])

    closed = _render(payload, [("openFile", uid)])
    closed_entry = _entry_html(closed, "data-def", fn_row["line"])
    closed_svgs = closed_entry.count("<svg")

    opened = _render(payload, [
        ("openFile", uid), ("click", "schema|{}".format(fn_row["line"]))])
    entry = _entry_html(opened, "data-def", fn_row["line"])
    opened_svgs = entry.count("<svg")
    assert opened_svgs == closed_svgs + 1, (
        "opening the Structure fold must draw exactly one more card than "
        "the same entry closed (closed %d, opened %d): %r"
        % (closed_svgs, opened_svgs, entry))

    # the probe's markup normalized through the SAME html-parser rebuild
    # _entry_html already applied to the page's own entry (lower-cased
    # attribute names, self-closing tags rewritten), so the product is free
    # to write viewBox or a self-closing <rect .../> and still match
    wrapped = _entry_html(
        '<div data-probe="1">' + probe["value"] + "</div>", "data-probe", "1")
    normalized_value = wrapped[wrapped.index(">") + 1:-len("</div>")]
    assert normalized_value in entry, (
        "the opened Structure fold does not contain ObjectCard's own "
        "rendering verbatim: %r" % entry)


# ===========================================================================
# markup characters in a type render as escaped text
# ===========================================================================

def test_a_types_markup_characters_render_as_escaped_text_never_as_a_raw_tag(payload):
    """Wrap's `mapped` field is typed `Map<string, Item>`; a full card must
    show it escaped, and the raw, unescaped form of that same type --
    "<string," -- must never appear anywhere in the card's markup. (Not
    "<Item>": the raw unescaped type's own text is "<string, Item>", which
    never contains that substring, so checking for it could never fire.)"""
    uid = "ts/wrap.ts"
    wrap = _object_row(payload, uid, "Wrap")
    mapped = next(f for f in wrap["fields"] if f["name"] == "mapped")
    assert mapped["type"] == "Map<string, Item>"  # premise

    probe = _object_card_probe(_RENDER_CALL, row=wrap)
    value = probe.get("value", "")
    assert "Map&lt;string, Item&gt;" in value, probe
    assert "<string," not in value, probe


# ===========================================================================
# a Python class's made-of LINE, after resolving an aliased base
# ===========================================================================

def test_a_python_classs_made_of_line_names_the_base_the_scan_resolved_as_its_card_does(
        payload):
    """Widget's written base is 'Parent', an import alias; the scan resolves
    it to the real class 'Base' --
    test_a_typescript_card_names_its_bases_as_written_and_a_python_card_names_the_scans_resolved_base
    pins this for the opened CARD already. This pin is the made-of LINE
    under the closed entry, the same ground
    test_a_typescript_classs_entry_reads_one_made_of_line stands on for
    Store: it must name the same resolved base, never the
    alias the source wrote, so a reader never has to open the card to learn
    what a class is built on."""
    uid = "py/widget.py"
    widget = _object_row(payload, uid, "Widget")
    def_row = _definition(payload, uid, "Widget")
    assert widget.get("bases") == ["Parent"]  # premise: written under an alias
    # premise: the scan resolves the alias to Base's real name
    assert [b["name"] for b in widget.get("bases_resolved", [])] == ["Base"]
    assert [f["name"] for f in widget["fields"]] == ["name", "size"]  # premise
    assert [m["name"] for m in widget["methods"]] == ["paint"]  # premise

    rendered = _render(payload, [("openFile", uid)])
    entry = _entry_html(rendered, "data-def", def_row["line"])
    assert entry.count('class="lb-made-of"') == 1, (uid, entry)
    made_of = _entry_html(entry, "class", "lb-made-of")
    text = _visible_card_text(made_of)
    assert text == "built on Base · 2 fields: name, size · 1 method", text
    assert "Parent" not in text, text


# ===========================================================================
# a made-of line keeps the order the source wrote the bases in
# ===========================================================================

def test_a_python_classs_made_of_line_names_its_bases_in_the_order_the_source_wrote_them(
        payload):
    """Contact is written `class Contact(Exception, Zoned, Audited)`:
    Exception is outside the scanned code, so the scan cannot resolve it;
    Zoned and Audited are defined beside Contact, so the scan resolves
    them. The scan files the two halves in two lists, and the base order
    decides which parent's method wins, so the line reads them as written:
    "built on Exception, Zoned, Audited" -- never resolved-first, sorted
    or reversed, each of which this fixture's written order differs from."""
    uid = "py/contact.py"
    contact = _object_row(payload, uid, "Contact")
    def_row = _definition(payload, uid, "Contact")
    written = ["Exception", "Zoned", "Audited"]
    # premises: the real scan's own three base lists for this class
    assert contact.get("bases") == written, contact
    assert [b["name"] for b in contact.get("bases_resolved", [])] == ["Zoned", "Audited"], contact
    assert contact.get("bases_unresolved") == ["Exception"], contact
    # premise: the written order is none of the orders a wrong walk produces
    assert written not in (sorted(written), ["Zoned", "Audited", "Exception"],
                           written[::-1]), written
    assert contact["fields"] == []  # premise
    assert [m["name"] for m in contact["methods"]] == ["reach"]  # premise

    rendered = _render(payload, [("openFile", uid)])
    entry = _entry_html(rendered, "data-def", def_row["line"])
    assert entry.count('class="lb-made-of"') == 1, (uid, entry)
    text = _visible_card_text(_entry_html(entry, "class", "lb-made-of"))
    assert text == "built on Exception, Zoned, Audited · 1 method", text


# ===========================================================================
# a card's title rows each fit the card at the size the title is drawn
# ===========================================================================

def test_each_row_of_a_long_card_title_fits_the_card_at_the_size_the_title_is_drawn(
        payload):
    """The interface in ts/long.ts has a name too long for one title row,
    so its card wraps the title. Each row it draws must fit inside the
    card's text width when measured at the size the stylesheet DRAWS a card
    title at -- a title wrapped by an estimate at a smaller size makes rows
    that run past the card's right edge. Measured with graph.js's own textW,
    the width model the card itself wraps by; the size is read from the
    stylesheet, so the pin follows whatever size the page really draws."""
    uid = "ts/long.ts"
    row = _object_row(payload, uid, _LONG_INTERFACE)
    assert row["kind"] == "interface"  # premise
    heading = row["kind"] + " " + row["name"]

    drawn = re.search(r"\.oc-card-title\{[^}]*font-size:([\d.]+)px",
                      omniscient_next.css_text())
    assert drawn, "premise: the stylesheet states the size a card title is drawn at"
    drawn_size = float(drawn.group(1))

    probe = _object_card_probe(_RENDER_CALL, row=row)
    markup = probe.get("value", "")
    card_width = re.search(r'<rect[^>]*\bwidth="([\d.]+)"', markup)
    assert card_width, probe
    # a card's text starts 10 units in from its left edge and keeps 10 clear
    # of its right one
    room = float(card_width.group(1)) - 20
    title = re.search(r'<text[^>]*class="oc-card-title"[^>]*>(.*?)</text>', markup, re.S)
    assert title, probe
    # each title row's own text, entities decoded; the trailing space a row
    # keeps as a separator is stripped, since it draws no ink
    rows = [html.unescape(text).rstrip()
            for text in re.findall(r"<tspan[^>]*>(.*?)</tspan>", title.group(1), re.S)]
    measured = _object_card_probe(
        "return titleTexts.map(text => textW(text, drawnSize, true));",
        titleTexts=rows + [heading], drawnSize=drawn_size)
    widths = measured.get("value")
    assert widths, measured
    # premises: the heading cannot fit one row at the drawn size, so the
    # title really does wrap
    assert widths[-1] > room, (heading, widths[-1], room)
    assert len(rows) >= 2, rows
    over = [(text, width) for text, width in zip(rows, widths) if width > room]
    assert not over, (
        "title rows wider than the card's text width %.1f at the drawn size "
        "%.1f: %r" % (room, drawn_size, over))


def test_a_card_titles_own_text_read_whole_is_its_heading_exactly(payload):
    """A wrapped title is one <text> of <tspan> rows, so its text read
    whole -- what a reader copies or a page search finds -- is the rows
    joined. A row break that falls between two words keeps that space; one
    that falls inside a name too long for a row adds none, so the name is
    never read with a space in it."""
    uid = "ts/long.ts"
    row = _object_row(payload, uid, _LONG_INTERFACE)
    heading = row["kind"] + " " + row["name"]
    probe = _object_card_probe(_RENDER_CALL, row=row)
    markup = probe.get("value", "")
    title = re.search(r'<text[^>]*class="oc-card-title"[^>]*>(.*?)</text>', markup, re.S)
    assert title, probe
    # each row's own text, entities decoded, in drawing order
    rows = [html.unescape(text)
            for text in re.findall(r"<tspan[^>]*>(.*?)</tspan>", title.group(1), re.S)]
    # premise: the name itself is broken across rows, not only the heading at its space
    assert not any(text.strip() == row["name"] for text in rows), rows
    assert "".join(rows) == heading, rows


# ===========================================================================
# a long literal value wraps whole in the card, never one overflowing row
# ===========================================================================

def test_a_long_literal_value_wraps_whole_in_the_card_rather_than_running_past_it(
        payload):
    """Slug's first value is a string literal over 120 characters long with
    no spaces. The card must show every one of its characters, in order,
    never cut with an ellipsis -- and never as one unbroken text node, which
    runs past the card's right edge the way an unwrapped type would (see
    test_a_full_card_wraps_a_long_space_free_type_without_an_ellipsis)."""
    uid = "ts/slug.ts"
    slug = _object_row(payload, uid, "Slug")
    # premise: the real scan records both operands as written, quotes included
    assert slug["values"] == [_LONG_LITERAL, "'short'"], slug
    long_value = slug["values"][0]
    assert len(long_value) >= 120 and " " not in long_value  # premise

    probe = _object_card_probe(_RENDER_CALL, row=slug)
    value = probe.get("value", "")
    # every break a wrap inserts is whitespace, so removing all whitespace
    # must give back the whole value as one contiguous substring
    visible_no_space = re.sub(r"\s+", "", _strip_tags(value))
    assert long_value in visible_no_space, probe
    assert "…" not in value, probe  # the ellipsis character, never used
    # each text NODE -- the text between two tags -- decoded, whitespace
    # removed; none may hold the whole value on its own
    text_nodes = [html.unescape(re.sub(r"\s+", "", node))
                  for node in re.split(r"<[^>]+>", value) if node.strip()]
    assert text_nodes and not any(long_value in node for node in text_nodes), probe


# ===========================================================================
# GUARD -- every click action library.js handles is reachable
# ===========================================================================

def test_every_click_action_library_handles_is_emitted_by_some_served_module():
    """GUARD: every `act === "x"` branch inside LibraryView._click is
    emitted as a `data-lb="x|..."` attribute by SOME served module (read
    through the real _MODULES order, never a glob of the directory). A
    click branch whose last emitter is deleted -- a drawer's link removed
    while its handler stays -- is a dead branch nothing on the page can
    reach, and this guard names it.
    """
    next_dir = omniscient_next._DIR
    library_source = (Path(next_dir) / "library.js").read_text(encoding="utf-8")
    # every action word _click compares against, read from its own source
    # rather than typed out by hand, so a branch added later is covered --
    # upper and lower case both, so a camelCase action word is read too;
    # letters only, so a digit-bearing action word would still need its
    # own widening of this pattern
    actions = set(re.findall(r'act === "([A-Za-z]+)"', library_source))
    assert actions, (
        "no act === \"...\" branches found in library.js -- the pattern no "
        "longer matches how _click dispatches, so this guard is vacuous "
        "and must be fixed rather than trusted")

    served = jsexec.served_modules(next_dir)
    everything = "\n".join(
        (Path(next_dir) / name).read_text(encoding="utf-8") for name in served)
    missing = [action for action in sorted(actions)
              if not re.search(r'data-lb=[\'"]%s\|' % re.escape(action), everything)]
    assert not missing, (
        "these actions are handled by _click but never emitted by any "
        "served module, so nothing on the page can ever reach them: %r"
        % missing)
