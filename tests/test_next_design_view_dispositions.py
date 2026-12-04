"""The Design view's subclass boxes: what each subclass inherits, overrides,
adds and declines, drawn on its box from the facts the object schema measured.

Pinned against classdiagram.js run for real in node over the payload
build_data writes for a real scan of a small invented codebase, through the
same node harness the Design view's own pins use.

What a stranger expects of a subclass drawn the way the design books draw
one, and what the page must never claim:
  * a subclass's box names each member it overrides and the base it came
    from, each member it adds, each member it inherits without redefining,
    and each member it declines;
  * a member redefined only to refuse is listed once, under declines;
  * a reassigned field is an overridden field and says so;
  * a subclass whose chain of bases reaches outside the scanned code never
    lists its members as added: it says what it adds is unknown and names
    the base outside, and an empty list of its reads "none in the scanned
    code", never a bare "none" it cannot know;
  * a class with no resolved base, a TypeScript class, and a row missing
    one of the lists the delta reads, draw no such rows;
  * no box draws a disposition the scan does not measure;
  * the cards the Library and the Inside view draw carry none of it.

THE MARKUP CONTRACT these pins read: every line of a box's delta is a <text>
whose classes include "oc-delta" and one of "oc-delta-inherits",
"oc-delta-overrides", "oc-delta-adds", "oc-delta-declines" or
"oc-delta-unknown" (the sentence a cut chain earns). The lines are read from
the box's own group and from any group of class "oc-delta" carrying the
box's data-cd-key, so the pins hold whether the delta is drawn inside the
card or as a compartment beside it.
"""
import copy
import html
import json
import re

import pytest

from ambitgraph import omniscient_next
from ambitgraph.config import ScanConfig
from ambitgraph.pipeline import advance
from test_next_design_view import (
    _box_slice, _boxes, _diagram, _edges, _elements, _fail_if_unbuilt, _key,
    _node, _render_library, _row, _run, _text)
from test_next_design_view_records import _rows_past_the_card, _scan

# The four dispositions the object schema measures, the only ones a box may draw.
MEASURED_DISPOSITIONS = ("inherits", "overrides", "adds", "declines")

_FIXTURE_FILES = {
    "app/__init__.py": "",
    # a base with fields and methods, and a subclass whose delta exercises
    # every disposition: an overridden method, a reassigned field, a member
    # refused by raising, a member refused by returning emptiness where the
    # base computed, a member returning emptiness where the base did too,
    # members added, and members inherited
    "app/figures.py": (
        "class Figure:\n"
        '    """A plane figure."""\n'
        "    sides: int = 4\n"
        '    label: str = ""\n\n'
        "    def area(self):\n"
        "        return self.sides * 2\n\n"
        "    def perimeter(self):\n"
        "        return self.sides * 3\n\n"
        "    def describe(self):\n"
        "        return self.label\n\n"
        "    def corners(self):\n"
        "        return [self.sides]\n\n"
        "    def notes(self):\n"
        "        return []\n\n\n"
        "class Disc(Figure):\n"
        "    sides = 0\n"
        "    radius: float = 1.0\n"
        '    rim: str = "plain"\n\n'
        "    def area(self):\n"
        "        return self.radius * 3\n\n"
        "    def perimeter(self):\n"
        '        raise NotImplementedError("a disc has no straight edges")\n\n'
        "    def corners(self):\n"
        "        return []\n\n"
        "    def notes(self):\n"
        "        return []\n\n"
        "    def roll(self):\n"
        "        return self.radius\n"
    ),
    # a chain cut above the subclass: Gateway's own base comes from outside
    # the scanned code, so nothing can say what LoudGateway adds
    "app/adapters.py": (
        "from outside_library import Remote\n\n\n"
        "class Gateway(Remote):\n"
        '    endpoint: str = ""\n\n'
        "    def send(self):\n"
        "        return self.endpoint\n\n\n"
        "class LoudGateway(Gateway):\n"
        "    volume: int = 3\n\n"
        "    def send(self):\n"
        "        return self.endpoint.upper()\n"
    ),
    # two subclasses with empty lists: QuietChild's chain is cut at Quiet's
    # base Remote and its scanned base declares nothing, so every list it
    # carries covers the scanned part only; PlainChild's chain is whole, so
    # its empty overrides and declines are measured zeros
    "app/quiet.py": (
        "from outside_library import Remote\n\n\n"
        "class Quiet(Remote):\n"
        "    pass\n\n\n"
        "class QuietChild(Quiet):\n"
        "    def hush(self):\n"
        "        return 0\n\n\n"
        "class Plain:\n"
        "    def tell(self):\n"
        "        return 1\n\n\n"
        "class PlainChild(Plain):\n"
        "    def ask(self):\n"
        "        return 2\n"
    ),
    # a TypeScript class: its relations are not measured, so it draws no delta
    "web/lever.ts": (
        "export class Lever extends Machine {\n"
        "  reach: number;\n"
        "  pull(): void {}\n"
        "}\n"
    ),
}


@pytest.fixture(scope="module")
def payload(tmp_path_factory):
    """The real page payload for a real scan of the invented codebase.

    Logic: writes the fixture files into a fresh folder, scans it with the
      inventory's plain folder walk in place of git, and builds the page payload
      from the run.
    @param tmp_path_factory: pytest's factory of per-session folders (object)
    @return: the page payload, with the run folder under "_run" (dict)
    """
    root = tmp_path_factory.mktemp("design_dispositions")
    repo = root / "repo"
    # write each fixture file under the repo folder, creating its parent folders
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
# markup readers
# ===========================================================================

# a <text> element's start tag and its own text, which holds no nested element
_TEXT_RE = re.compile(r"(<text\b[^>]*>)([^<]*)</text>")
# one class attribute's value
_CLASS_RE = re.compile(r'\bclass="([^"]*)"')


def _delta_scopes(markup, key):
    """The markup a box's delta may be drawn in: the box's own group, then any
    group of class "oc-delta" carrying the box's identity.

    @param markup: the diagram's rendered markup (str)
    @param key: the box's identity, unit:def_line:name (str)
    @return: the markup slices to read, the box's own first (list of str)
    """
    scopes = [_box_slice(markup, key)]
    # each oc-delta group: its attributes, and where it starts and ends in the markup
    for attrs, start, end in _elements(markup, "oc-delta", tag="g"):
        if attrs.get("data-cd-key") == key:
            # a compartment holds text rows only, so its own close is the next one
            close_at = markup.index("</g>", end) + len("</g>")
            scopes.append(markup[start:close_at])
    return scopes


def _delta_lines(markup, key):
    """Every delta line of one box, grouped by the disposition its class names.

    @param markup: the diagram's rendered markup (str)
    @param key: the box's identity, unit:def_line:name (str)
    @return: disposition -> its lines' text joined by single spaces, entities
      decoded; a disposition the box draws no line for is absent (dict)
    """
    # one string per disposition: its lines joined by single spaces
    return {kind: " ".join(lines) for kind, lines in _delta_rows(markup, key).items()}


def _delta_rows(markup, key):
    """Every delta line of one box as drawn, one entry per drawn line, grouped
    by the disposition its class names.

    @param markup: the diagram's rendered markup (str)
    @param key: the box's identity, unit:def_line:name (str)
    @return: disposition -> its drawn lines' texts, entities decoded and
      trimmed, in drawing order (dict)
    """
    found = {}
    for scope in _delta_scopes(markup, key):
        # each text element in the scope: its start tag and its text
        for start_tag, content in _TEXT_RE.findall(scope):
            class_match = _CLASS_RE.search(start_tag)
            # the element's class names, none when it has no class attribute
            tokens = class_match.group(1).split() if class_match else []
            if "oc-delta" not in tokens:
                continue
            # the one token naming the line's disposition, e.g. oc-delta-adds -> adds
            kinds = [token[len("oc-delta-"):] for token in tokens if token.startswith("oc-delta-")]
            for kind in kinds:
                # file the decoded, trimmed line text under its disposition
                found.setdefault(kind, []).append(html.unescape(content).strip())
    return found


def _names_in(text):
    """The member names a delta line's text lists, as a set of words.

    @param text: one disposition's joined text (str)
    @return: every identifier-shaped word in it (set of str)
    """
    # every run of letters, digits and underscores that does not start with a digit
    return set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", text))


def _legend(markup):
    """The visible words of the key printed under a drawing, or "" if none.

    @param markup: the class page's rendered markup (str)
    @return: the legend's text (str)
    """
    # the legend div's inner markup, which may span lines
    match = re.search(r'<div class="cd-legend">(.*?)</div>', markup, re.S)
    return _text(match.group(1)) if match else ""


def _page(payload, unit, name):
    """One class's Design page, opened by the identity the scan gave it.

    @param payload: the page payload (dict)
    @param unit: the file the class is in (str)
    @param name: the class's name (str)
    @return: (the class's object row, the page's markup) (tuple)
    """
    row = _row(payload, unit, name)
    result = _diagram(payload, row)
    _fail_if_unbuilt(result)
    assert result["ok"], "openClass refused {}:{}".format(unit, name)
    return row, result["html"]


# ===========================================================================
# premises: the measured facts these pins draw from, read off the real scan
# ===========================================================================

def _disc_premises(disc):
    """Fail naming the fact when the scan did not measure Disc as the fixture
    intends, so a later pin can never pass or fail on a changed premise.

    @param disc: Disc's object row (dict)
    """
    # Disc's override entries by member name, a field entry keyed by its field name
    overrides = {entry.get("method") or entry.get("field"): entry for entry in disc["overrides"]}
    assert set(overrides) == {"area", "corners", "notes", "perimeter", "sides"}, disc["overrides"]
    assert all(entry["from"] == "Figure" for entry in disc["overrides"]), disc["overrides"]
    assert "field" in overrides["sides"], "premise: sides is overridden as a field"
    assert disc["declines"] == ["corners", "perimeter"], disc["declines"]
    assert disc["adds"] == ["radius", "rim", "roll"], disc.get("adds")
    assert disc["inherits"] == ["describe", "label"], disc["inherits"]


# ===========================================================================
# the four dispositions, drawn
# ===========================================================================

def test_a_subclass_box_names_each_member_it_overrides_with_the_base_it_came_from(payload):
    """Disc's box lists area and notes as overridden, each with Figure beside it.

    @param payload: the real page payload for a real scan of the invented codebase (dict)
    """
    disc, markup = _page(payload, "app/figures.py", "Disc")
    _disc_premises(disc)
    lines = _delta_lines(markup, _key(disc))
    assert "overrides" in lines, "Disc's box draws no overrides line: {!r}".format(lines)
    for member in ("area", "notes"):
        # the member's name, then Figure before the next comma
        assert re.search(r"\b" + member + r"\b[^,]*\bFigure\b", lines["overrides"]), (
            "Disc's overrides line must name {} with the base it came from, Figure: {!r}"
            .format(member, lines["overrides"]))


def test_a_subclass_box_names_what_it_adds_that_no_base_has(payload):
    """Disc's box lists exactly radius, rim and roll as added.

    @param payload: the real page payload for a real scan of the invented codebase (dict)
    """
    disc, markup = _page(payload, "app/figures.py", "Disc")
    _disc_premises(disc)
    lines = _delta_lines(markup, _key(disc))
    assert "adds" in lines, "Disc's box draws no adds line: {!r}".format(lines)
    listed = _names_in(lines["adds"]) - {"adds", "none"}
    assert listed == {"radius", "rim", "roll"}, (
        "Disc's adds line must list exactly radius, rim and roll: {!r}".format(lines["adds"]))


def test_a_subclass_box_names_what_it_inherits_without_redefining(payload):
    """Disc's box lists describe and label as inherited, and nothing it redefines.

    @param payload: the real page payload for a real scan of the invented codebase (dict)
    """
    disc, markup = _page(payload, "app/figures.py", "Disc")
    _disc_premises(disc)
    lines = _delta_lines(markup, _key(disc))
    assert "inherits" in lines, "Disc's box draws no inherits line: {!r}".format(lines)
    listed = _names_in(lines["inherits"])
    assert {"describe", "label"} <= listed, lines["inherits"]
    assert not listed & {"area", "corners", "notes", "perimeter", "sides"}, (
        "a member Disc redefines is never listed as inherited: {!r}".format(lines["inherits"]))


def test_a_member_redefined_only_to_raise_is_drawn_under_declines_and_not_again_under_overrides(payload):
    """perimeter raises the not-implemented error in Disc: listed once, under declines.

    @param payload: the real page payload for a real scan of the invented codebase (dict)
    """
    disc, markup = _page(payload, "app/figures.py", "Disc")
    _disc_premises(disc)
    lines = _delta_lines(markup, _key(disc))
    assert "declines" in lines, "Disc's box draws no declines line: {!r}".format(lines)
    assert "perimeter" in _names_in(lines["declines"]), lines["declines"]
    assert "perimeter" not in _names_in(lines.get("overrides", "")), (
        "a declined member is listed once, under declines, never again under overrides: "
        "{!r}".format(lines.get("overrides")))


def test_returning_emptiness_where_the_base_computed_declines_and_where_the_base_did_too_does_not(payload):
    """corners returns [] where Figure computed one: declined. notes returns []
    as Figure's does: an override, never a refusal.

    @param payload: the real page payload for a real scan of the invented codebase (dict)
    """
    disc, markup = _page(payload, "app/figures.py", "Disc")
    _disc_premises(disc)
    lines = _delta_lines(markup, _key(disc))
    declined = _names_in(lines.get("declines", ""))
    assert "corners" in declined, "corners must be drawn under declines: {!r}".format(lines)
    assert "notes" not in declined, "notes agrees with its base and is not declined: {!r}".format(lines)
    assert "notes" in _names_in(lines.get("overrides", "")), (
        "notes is an override and must be drawn as one: {!r}".format(lines))


def test_a_field_reassigned_over_its_bases_field_is_drawn_as_an_overridden_field(payload):
    """sides = 0 over Figure's sides: int = 4 is drawn as an overridden field.

    @param payload: the real page payload for a real scan of the invented codebase (dict)
    """
    disc, markup = _page(payload, "app/figures.py", "Disc")
    _disc_premises(disc)
    overrides = _delta_lines(markup, _key(disc)).get("overrides", "")
    # the name sides, then the marker "(field)" before the next comma
    assert re.search(r"\bsides\b[^,]*\(field\)", overrides), (
        "the overridden field sides must be marked as a field: {!r}".format(overrides))


def test_a_subclass_whose_chain_reaches_outside_draws_no_adds_and_says_what_it_adds_is_unknown(payload):
    """LoudGateway's chain is cut at Gateway's base Remote: its box lists
    nothing as added and says why, naming Remote.

    @param payload: the real page payload for a real scan of the invented codebase (dict)
    """
    loud = _row(payload, "app/adapters.py", "LoudGateway")
    gateway = _row(payload, "app/adapters.py", "Gateway")
    assert "adds" not in loud, "premise: a cut chain carries no adds key: {!r}".format(loud)
    assert gateway["bases_unresolved"] == ["Remote"], gateway
    # the only resolved base of LoudGateway is Gateway
    assert [base["name"] for base in loud["bases_resolved"]] == ["Gateway"], loud
    _, markup = _page(payload, "app/adapters.py", "LoudGateway")
    lines = _delta_lines(markup, _key(loud))
    assert "adds" not in lines, (
        "a subclass whose chain is cut must draw no adds list: {!r}".format(lines))
    # no line other than the unknown sentence names volume
    assert not any("volume" in _names_in(text) for kind, text in lines.items()
                   if kind != "unknown"), (
        "volume is never presented as added, inherited or overridden: {!r}".format(lines))
    unknown = lines.get("unknown", "")
    assert "unknown" in unknown and "Remote" in unknown and "outside the scanned code" in unknown, (
        "the box must say what it adds is unknown and name Remote, the base outside the "
        "scanned code: {!r}".format(lines))
    # send, then Gateway before the next comma, in the overrides line
    assert re.search(r"\bsend\b[^,]*\bGateway\b", lines.get("overrides", "")), (
        "what the resolved part of the chain proves is still drawn: {!r}".format(lines))


def test_an_empty_list_on_a_cut_chain_reads_none_in_the_scanned_code_and_a_whole_chains_reads_none(payload):
    """A cut chain's lists cover the scanned part of the chain only, so an
    empty one reads "none in the scanned code", never a bare "none":
    LoudGateway declines nothing the scan read, and QuietChild's scanned base
    declares nothing at all. PlainChild's chain is whole, so its empty lists
    are measured zeros and read "none" -- the control that the longer words
    are kept for a cut chain.

    @param payload: the real page payload for a real scan of the invented codebase (dict)
    """
    # each cut-chain class, its file, and the dispositions it carries empty
    for name, unit, empty in (("LoudGateway", "app/adapters.py", ("declines",)),
                              ("QuietChild", "app/quiet.py", ("inherits", "overrides", "declines"))):
        row, markup = _page(payload, unit, name)
        assert "adds" not in row and row["bases_resolved"], "premise: {}'s chain is cut".format(name)
        assert all(row[kind] == [] for kind in empty), "premise: {} {!r}".format(name, row)
        lines = _delta_lines(markup, _key(row))
        for kind in empty:
            assert lines.get(kind) == kind + ": none in the scanned code", (
                "{}'s chain is cut, so its empty {} list must read 'none in the scanned "
                "code': {!r}".format(name, kind, lines))
    plain, markup = _page(payload, "app/quiet.py", "PlainChild")
    assert "adds" in plain and plain["overrides"] == [] and plain["declines"] == [], (
        "premise: PlainChild's chain is whole and it overrides and declines nothing: {!r}"
        .format(plain))
    lines = _delta_lines(markup, _key(plain))
    for kind in ("overrides", "declines"):
        assert lines.get(kind) == kind + ": none", (
            "a whole chain's empty {} list is a measured zero and reads 'none': {!r}"
            .format(kind, lines))


def test_a_row_carrying_adds_on_a_chain_the_page_finds_cut_draws_it_as_cut(payload):
    """An artifact from an engine that wrote an adds list on every row still
    carries one on a cut chain. The page's own proof that the chain is cut --
    a base outside the scanned code on the row or on a placed base above it --
    decides, not the key: the box says what it adds is unknown and its empty
    lists read "none in the scanned code". LoudGateway is given an adds list
    under Gateway, whose base Remote is outside; PlainChild is given Remote as
    an outside base of its own beside its adds list. The control is PlainChild
    untouched, whose whole chain draws its adds list and a bare "none".

    @param payload: the real page payload for a real scan of the invented codebase (dict)
    """
    plain, markup = _page(payload, "app/quiet.py", "PlainChild")
    lines = _delta_lines(markup, _key(plain))
    assert lines.get("adds") == "adds: ask" and lines.get("declines") == "declines: none", (
        "control: PlainChild's whole chain draws its adds list: {!r}".format(lines))
    stale = copy.deepcopy(payload)
    loud = _row(stale, "app/adapters.py", "LoudGateway")
    loud["adds"] = ["volume"]
    stale_plain = _row(stale, "app/quiet.py", "PlainChild")
    stale_plain["bases_unresolved"] = ["Remote"]
    # each row given an adds list on a cut chain, and its lists that are empty
    for row, unit, empty in ((loud, "app/adapters.py", ("declines",)),
                             (stale_plain, "app/quiet.py", ("overrides", "declines"))):
        assert "adds" in row and row["bases_resolved"], "premise: {!r}".format(row)
        _, stale_markup = _page(stale, unit, row["name"])
        lines = _delta_lines(stale_markup, _key(row))
        assert "adds" not in lines, (
            "{} sits on a cut chain, so no adds list is drawn: {!r}".format(row["name"], lines))
        unknown = lines.get("unknown", "")
        assert "What it adds is unknown" in unknown and "Remote" in unknown, (
            "{} must say what it adds is unknown, naming Remote: {!r}".format(row["name"], lines))
        for kind in empty:
            assert lines.get(kind) == kind + ": none in the scanned code", (
                "{}'s empty {} list covers the scanned part only: {!r}".format(row["name"], kind, lines))


@pytest.mark.parametrize("missing", ("inherits", "overrides", "declines"))
def test_a_subclass_row_missing_a_disposition_list_draws_no_delta_and_never_says_none(payload, missing):
    """A row whose inherits, overrides or declines key is absent -- an older
    artifact, or a malformed one -- holds no measurement of that list, so the
    box draws no delta at all rather than a "none" the scan never wrote. Each
    of the three keys is taken out of a copy of Disc's row on its own; the
    control is Disc's untouched row, whose box the same reader finds drawn.

    @param payload: the real page payload for a real scan of the invented codebase (dict)
    @param missing: the disposition key taken out of the copy of Disc's row (str)
    """
    disc, markup = _page(payload, "app/figures.py", "Disc")
    assert _delta_lines(markup, _key(disc)), "control: Disc's untouched box must carry its delta"
    stripped = copy.deepcopy(payload)
    stripped_disc = _row(stripped, "app/figures.py", "Disc")
    del stripped_disc[missing]
    assert stripped_disc["bases_resolved"], "premise: Disc keeps its resolved base"
    _, stripped_markup = _page(stripped, "app/figures.py", "Disc")
    lines = _delta_lines(stripped_markup, _key(stripped_disc))
    assert lines == {}, (
        "a row without its {} list must draw no delta line: {!r}".format(missing, lines))
    # a disposition word followed, past any punctuation, by "none"
    claim = re.search(r"\b(inherits|overrides|adds|declines)\b\W{0,3}none\b",
                      _text(_box_slice(stripped_markup, _key(stripped_disc))))
    assert claim is None, (
        "a row without its {} list never claims {!r}".format(missing, claim and claim.group(0)))


def test_a_class_with_no_resolved_base_draws_no_delta(payload):
    """Figure (no base) and Gateway (only a base from outside) draw no delta
    line, while the subclass drawn below each on the same page does -- the
    control that proves the reader sees a delta where one is drawn.

    @param payload: the real page payload for a real scan of the invented codebase (dict)
    """
    # each class with no resolved base: its name, its file, and the subclass drawn below it
    for name, unit, below in (("Figure", "app/figures.py", "Disc"),
                              ("Gateway", "app/adapters.py", "LoudGateway")):
        row, markup = _page(payload, unit, name)
        assert not row.get("bases_resolved"), "premise: {} has no resolved base".format(name)
        subclass = _row(payload, unit, below)
        assert _delta_lines(markup, _key(subclass)), (
            "control: {} is drawn on {}'s page and must carry its delta".format(below, name))
        assert _delta_lines(markup, _key(row)) == {}, (
            "{} has no resolved base and must draw no delta line".format(name))
        assert "oc-delta" not in _box_slice(markup, _key(row)), name


def test_a_typescript_class_draws_no_delta_and_never_says_none_for_one(payload):
    """Lever's relations are not measured: no delta line, and no claim of none;
    the control is Disc's page, where the same reader finds the delta drawn.

    @param payload: the real page payload for a real scan of the invented codebase (dict)
    """
    disc, disc_markup = _page(payload, "app/figures.py", "Disc")
    assert _delta_lines(disc_markup, _key(disc)), "control: Disc's box must carry its delta"
    lever = _row(payload, "web/lever.ts", "Lever")
    assert "bases_resolved" not in lever, "premise: TypeScript relations are not measured"
    _, markup = _page(payload, "web/lever.ts", "Lever")
    assert _delta_lines(markup, _key(lever)) == {}, "a TypeScript class draws no delta line"
    # a disposition word followed, past any punctuation, by "none"
    claim = re.search(r"\b(inherits|overrides|adds|declines)\b\W{0,3}none\b", _text(markup))
    assert claim is None, "a TypeScript class never claims {!r}".format(claim and claim.group(0))


def test_a_subclass_box_draws_the_four_measured_dispositions_and_no_other(payload):
    """Disc's box carries exactly the four measured dispositions, and nothing
    on the page names a disposition the scan cannot measure.

    @param payload: the real page payload for a real scan of the invented codebase (dict)
    """
    disc, markup = _page(payload, "app/figures.py", "Disc")
    _disc_premises(disc)
    lines = _delta_lines(markup, _key(disc))
    assert set(lines) == set(MEASURED_DISPOSITIONS), (
        "Disc's box must draw exactly inherits, overrides, adds and declines: {!r}"
        .format(sorted(lines)))
    words = _text(markup).lower()
    for unmeasured in ("must never", "never take", "must not take", "forbidden member"):
        assert unmeasured not in words, (
            "a disposition the scan does not measure is never drawn: {!r}".format(unmeasured))


def test_the_legend_under_a_subclass_explains_the_four_dispositions(payload):
    """The key under Disc's drawing names the four rows and says a declined
    member is listed once, under declines.

    @param payload: the real page payload for a real scan of the invented codebase (dict)
    """
    _, markup = _page(payload, "app/figures.py", "Disc")
    legend = _legend(markup)
    for word in MEASURED_DISPOSITIONS:
        assert word in legend, "the legend must explain {!r}: {!r}".format(word, legend)
    assert "listed once, under declines" in legend, legend


def test_the_legend_states_declines_by_the_shape_the_scan_counts(payload):
    """The key says what a declined member is in the terms the scan counts
    it by -- redefined only to raise NotImplementedError, or to return an
    empty value where its base computed one -- and never by a word of intent
    such as "refuse".

    @param payload: the real page payload for a real scan of the invented codebase (dict)
    """
    _, markup = _page(payload, "app/figures.py", "Disc")
    legend = _legend(markup)
    assert ("declines: redefined only to raise NotImplementedError or to return an empty "
            "value where its base computed one") in legend, legend
    assert "refuse" not in legend, (
        "the key states the counted shape, never a word of intent: {!r}".format(legend))


def test_the_legend_names_an_overrides_base_as_the_first_scanned_base_declaring_the_member(payload):
    """On a cut chain the base named beside an override is the first SCANNED
    base that declares the member, which a base outside the scanned code may
    precede; so the key says exactly that, on LoudGateway's cut chain and on
    Disc's whole one alike, and never "the base it came from".

    @param payload: the real page payload for a real scan of the invented codebase (dict)
    """
    for unit, name in (("app/adapters.py", "LoudGateway"), ("app/figures.py", "Disc")):
        _, markup = _page(payload, unit, name)
        legend = _legend(markup)
        assert "overrides: redefined, each with the first scanned base that declares it" in legend, (
            "{}'s key must name the first scanned base declaring the member: {!r}".format(name, legend))
        assert "the base it came from" not in legend, legend


def test_a_subclass_whose_base_is_not_placed_still_carries_the_key_to_its_rows(payload):
    """Disc's resolved base cannot be placed when Figure's row is not listed
    -- here taken out of a copy of the payload -- so no arrow is drawn; Disc's
    box still carries its four rows, and the key under the drawing still
    explains them, while saying nothing about arrows the drawing does not have.

    @param payload: the real page payload for a real scan of the invented codebase (dict)
    """
    unplaced = copy.deepcopy(payload)
    node = _node(unplaced, "app/figures.py")
    # Figure's row taken out of its file's objects, so Disc's base has no box to land on
    node["objects"] = [row for row in node["objects"] if row["name"] != "Figure"]
    disc, markup = _page(unplaced, "app/figures.py", "Disc")
    assert [base["name"] for base in disc["bases_resolved"]] == ["Figure"], (
        "premise: Disc keeps Figure as its resolved base: {!r}".format(disc["bases_resolved"]))
    assert not _edges(markup, "isa") and not _edges(markup, "holds"), (
        "premise: Disc's drawing has no arrow once Figure is not listed")
    assert set(_delta_lines(markup, _key(disc))) == set(MEASURED_DISPOSITIONS), (
        "premise: Disc's box still draws its four rows")
    legend = _legend(markup)
    for word in MEASURED_DISPOSITIONS:
        assert word in legend, (
            "a drawing whose subclass box carries its rows must explain {!r} even with no "
            "arrow drawn: {!r}".format(word, legend))
    assert "listed once, under declines" in legend, legend
    assert "hollow triangle" not in legend and "arrow:" not in legend, (
        "a drawing with no arrow never carries the key to arrows: {!r}".format(legend))


def test_a_neighbourhood_box_that_is_a_subclass_carries_its_delta_too(payload):
    """On Figure's page Disc is drawn below as a neighbour: its box carries its
    delta as it does when centred.

    @param payload: the real page payload for a real scan of the invented codebase (dict)
    """
    figure, markup = _page(payload, "app/figures.py", "Figure")
    disc = _row(payload, "app/figures.py", "Disc")
    assert _key(disc) in _boxes(markup), "premise: Disc is drawn on Figure's page"
    lines = _delta_lines(markup, _key(disc))
    assert set(lines) == set(MEASURED_DISPOSITIONS), (
        "Disc's neighbour box must carry its four dispositions: {!r}".format(sorted(lines)))


def test_a_bases_page_whose_subclass_box_below_carries_rows_carries_their_key(payload):
    """On Figure's page Figure itself carries no delta, having no resolved
    base, while Disc's box drawn below it carries its four rows: the key under
    the drawing explains those rows, since it follows every drawn box and not
    the centred one alone.

    @param payload: the real page payload for a real scan of the invented codebase (dict)
    """
    figure, markup = _page(payload, "app/figures.py", "Figure")
    disc = _row(payload, "app/figures.py", "Disc")
    assert not figure.get("bases_resolved") and _delta_lines(markup, _key(figure)) == {}, (
        "premise: Figure carries no delta")
    assert set(_delta_lines(markup, _key(disc))) == set(MEASURED_DISPOSITIONS), (
        "premise: Disc's box below carries its four rows")
    legend = _legend(markup)
    assert "under a subclass's members — inherits: kept from its bases unchanged" in legend, (
        "the key explains the rows a box below the centred class draws: {!r}".format(legend))
    for word in ("overrides:", "adds:", "declines:"):
        assert word in legend, "the key must explain {!r}: {!r}".format(word, legend)


# ===========================================================================
# a class named after the outside class it is built on
# ===========================================================================

# Echo is built on the Echo it imports from outside the scanned code, never on itself
_SELF_NAMED_FILES = {
    "app/__init__.py": "",
    "app/echo.py": (
        "from outside_library import Echo\n\n\n"
        "class Echo(Echo):\n"
        "    def ring(self):\n"
        "        return 1\n"
    ),
}


@pytest.fixture(scope="module")
def self_named_payload(tmp_path_factory):
    """The payload of a codebase whose one class is named after its imported base.

    @param tmp_path_factory: pytest's factory of per-session folders (object)
    @return: the page payload (dict)
    """
    return _scan(tmp_path_factory, "design_self_named", _SELF_NAMED_FILES)


def test_a_class_named_after_its_imported_base_is_never_drawn_as_built_on_itself(self_named_payload):
    """Echo's box names Echo as a base outside the scanned code and draws no
    delta, since no base was resolved; it never reads "built on Echo", never
    lists what it overrides or adds as if Echo were its own base, and the page
    never speaks of a loop of bases.

    @param self_named_payload: the payload of the self-named codebase (dict)
    """
    echo, markup = _page(self_named_payload, "app/echo.py", "Echo")
    box = _text(_box_slice(markup, _key(echo)))
    assert "outside the scanned code: Echo" in box, box
    assert "built on Echo" not in box, box
    assert _delta_lines(markup, _key(echo)) == {}, (
        "a class with no resolved base draws no delta: {!r}".format(_delta_lines(markup, _key(echo))))
    assert "loop of bases" not in _text(markup), _text(markup)


# ===========================================================================
# two scanned bases sharing a class name
# ===========================================================================

# Child overrides run, declared by m1's Base, and stop, declared by m2's Base,
# which is built on m1's: two different bases both named Base
_SAME_NAMED_FILES = {
    "m1/__init__.py": "",
    "m1/base.py": "class Base:\n    def run(self):\n        return 1\n",
    "m2/__init__.py": "",
    "m2/base.py": (
        "from m1.base import Base as Root\n\n\n"
        "class Base(Root):\n"
        "    def stop(self):\n"
        "        return 2\n"
    ),
    "m2/child.py": (
        "from m2.base import Base\n\n\n"
        "class Child(Base):\n"
        "    def run(self):\n"
        "        return 3\n\n"
        "    def stop(self):\n"
        "        return 4\n"
    ),
}


@pytest.fixture(scope="module")
def same_named_payload(tmp_path_factory):
    """The payload of a codebase whose subclass overrides two bases of one name.

    @param tmp_path_factory: pytest's factory of per-session folders (object)
    @return: the page payload (dict)
    """
    return _scan(tmp_path_factory, "design_same_named", _SAME_NAMED_FILES)


def test_overrides_from_two_bases_sharing_a_name_each_say_which_file_their_base_is_in(
        same_named_payload, payload):
    """Child's overrides come from two different classes both named Base, so
    each says the file its base is in; the control is Disc, whose one base's
    name is unique in its box, so its overrides carry no file.

    @param same_named_payload: the payload of the same-named codebase (dict)
    @param payload: the real page payload for a real scan of the invented codebase (dict)
    """
    child, markup = _page(same_named_payload, "m2/child.py", "Child")
    froms = {entry["method"]: (entry["from"], entry["unit"]) for entry in child["overrides"]}
    assert froms == {"run": ("Base", "m1/base.py"), "stop": ("Base", "m2/base.py")}, (
        "premise: {!r}".format(child["overrides"]))
    overrides = _delta_lines(markup, _key(child)).get("overrides", "")
    for member, unit in (("run", "m1/base.py"), ("stop", "m2/base.py")):
        # the member, its base's name, then that base's file before the next comma
        assert re.search(r"\b" + member + r" ← Base\b[^,]*" + re.escape(unit), overrides), (
            "{}'s base must say it is in {}: {!r}".format(member, unit, overrides))
    disc, disc_markup = _page(payload, "app/figures.py", "Disc")
    disc_overrides = _delta_lines(disc_markup, _key(disc)).get("overrides", "")
    assert "area ← Figure" in disc_overrides and ".py" not in disc_overrides, (
        "a base whose name is unique in its box carries no file: {!r}".format(disc_overrides))


# m2's Base is built on m1's Base, which it imports under the same name; OnlyRun
# is built on m2's Base and overrides run, which only m1's Base declares
_BUILT_ON_ONE_BASE_FILES = {
    "m1/__init__.py": "",
    "m1/base.py": (
        "class Base:\n"
        "    def run(self):\n"
        "        return 1\n\n"
        "    def stop(self):\n"
        "        return 2\n"
    ),
    "m2/__init__.py": "",
    "m2/base.py": (
        "from m1.base import Base\n\n\n"
        "class Base(Base):\n"
        "    def stop(self):\n"
        "        return 3\n"
    ),
    "m2/child.py": (
        "from m2.base import Base\n\n\n"
        "class Child(Base):\n"
        "    def run(self):\n"
        "        return 4\n\n"
        "    def stop(self):\n"
        "        return 5\n\n\n"
        "class OnlyRun(Base):\n"
        "    def run(self):\n"
        "        return 6\n"
    ),
}


def test_a_box_built_on_one_base_and_overriding_another_of_its_name_says_which_file_each_is_in(
        tmp_path_factory, payload):
    """OnlyRun's box names two different classes called Base: m2's, which it is
    built on, and m1's, whose run it overrides. Counting every base the box
    names, the built-on line and the overrides alike, each says the file its
    Base is in. The controls are m2's Base, whose box names m1's Base alone, and
    Disc, whose one base Figure is unique in its box: neither carries a file.

    @param tmp_path_factory: pytest's factory of per-session folders (object)
    @param payload: the real page payload for a real scan of the invented codebase (dict)
    """
    data = _scan(tmp_path_factory, "design_built_on_one_base", _BUILT_ON_ONE_BASE_FILES)
    only_run, markup = _page(data, "m2/child.py", "OnlyRun")
    assert only_run["bases_resolved"] == [{"name": "Base", "unit": "m2/base.py", "def_line": 4}], (
        "premise: {!r}".format(only_run["bases_resolved"]))
    assert only_run["overrides"] == [{"method": "run", "from": "Base", "unit": "m1/base.py"}], (
        "premise: {!r}".format(only_run["overrides"]))
    overrides = _delta_lines(markup, _key(only_run)).get("overrides", "")
    assert overrides == "overrides: run ← Base (m1/base.py)", overrides
    assert _built_on_line(markup, _key(only_run)) == "built on Base (m2/base.py)", (
        _built_on_line(markup, _key(only_run)))
    m2_base, m2_markup = _page(data, "m2/base.py", "Base")
    assert m2_base["bases_resolved"][0]["unit"] == "m1/base.py", "premise: {!r}".format(m2_base)
    assert _built_on_line(m2_markup, _key(m2_base)) == "built on Base", (
        "control: a box naming one class Base carries no file: {!r}".format(
            _built_on_line(m2_markup, _key(m2_base))))
    assert _delta_lines(m2_markup, _key(m2_base)).get("overrides") == "overrides: stop ← Base", (
        "control: {!r}".format(_delta_lines(m2_markup, _key(m2_base))))
    disc, disc_markup = _page(payload, "app/figures.py", "Disc")
    assert _built_on_line(disc_markup, _key(disc)) == "built on Figure", (
        "control: Disc's box, whose base is unique in it, carries no file: {!r}".format(
            _built_on_line(disc_markup, _key(disc))))


def _built_on_line(markup, key):
    """The line of one box that says what it is built on, its drawn rows joined.

    @param markup: the diagram's rendered markup (str)
    @param key: the box's identity, unit:def_line:name (str)
    @return: the line's text, or "" where the box draws none (str)
    """
    # each text element of the box: its start tag and its text, decoded and trimmed
    texts = [(start_tag, html.unescape(content).strip())
             for start_tag, content in _TEXT_RE.findall(_box_slice(markup, key))]
    # the rows of the built-on line: the oc-more row starting "built on", then any row it wraps onto
    rows = []
    for start_tag, content in texts:
        if 'class="oc-more"' not in start_tag:
            if rows:
                break
            continue
        if content.startswith("built on") or rows:
            rows.append(content)
    return " ".join(rows)


# ===========================================================================
# a subclass overriding more members than a box lists
# ===========================================================================

# Narrow overrides all twelve members of Wide, its one base: more than the
# eight names a Design box lists of one disposition
_WIDE_FILES = {
    "big/__init__.py": "",
    "big/wide.py": "class Wide:\n" + "".join(
        "    def m{0:02d}(self):\n        return {0}\n\n".format(number) for number in range(1, 13)),
    "big/narrow.py": "from big.wide import Wide\n\n\nclass Narrow(Wide):\n" + "".join(
        "    def m{0:02d}(self):\n        return -{0}\n\n".format(number) for number in range(1, 13)),
}


@pytest.fixture(scope="module")
def wide_payload(tmp_path_factory):
    """The payload of a codebase whose subclass overrides twelve members of its base.

    @param tmp_path_factory: pytest's factory of per-session folders (object)
    @return: the page payload (dict)
    """
    return _scan(tmp_path_factory, "design_wide_overrides", _WIDE_FILES)


def _narrow_page(wide_payload):
    """Narrow's row and page, failing naming the fact when the scan did not
    measure twelve overrides of Wide and nothing declined.

    @param wide_payload: the payload of the twelve-override codebase (dict)
    @return: (Narrow's object row, its page's markup) (tuple)
    """
    narrow, markup = _page(wide_payload, "big/narrow.py", "Narrow")
    assert len(narrow["overrides"]) == 12 and all(entry["from"] == "Wide" for entry in narrow["overrides"]), (
        "premise: {!r}".format(narrow["overrides"]))
    assert narrow["declines"] == [], "premise: {!r}".format(narrow["declines"])
    return narrow, markup


def test_a_subclass_overriding_twelve_members_names_the_first_eight_then_counts_four_more(wide_payload):
    """A Design box lists the first eight names of a disposition and counts the
    rest: Narrow's overrides row names its first eight overrides, each with
    Wide, then ", +4 more".

    @param wide_payload: the payload of the twelve-override codebase (dict)
    """
    narrow, markup = _narrow_page(wide_payload)
    # the first eight overrides in the order the row lists them, each with its base
    first_eight = ", ".join(entry["method"] + " ← Wide" for entry in narrow["overrides"][:8])
    overrides = _delta_lines(markup, _key(narrow)).get("overrides")
    assert overrides == "overrides: " + first_eight + ", +4 more", overrides


def test_an_overrides_name_arrow_and_base_are_drawn_on_one_line(wide_payload):
    """Narrow's overrides wrap over several lines of its box, and each override
    -- its name, the arrow and its base -- sits whole on one line: a line never
    ends or starts at an arrow.

    @param wide_payload: the payload of the twelve-override codebase (dict)
    """
    narrow, markup = _narrow_page(wide_payload)
    lines = _delta_rows(markup, _key(narrow)).get("overrides", [])
    assert len(lines) > 1, "premise: the overrides row wraps: {!r}".format(lines)
    for line in lines:
        assert not line.endswith("←") and not line.startswith("←"), (
            "a line never breaks at an arrow: {!r}".format(lines))
    for entry in narrow["overrides"][:8]:
        override = entry["method"] + " ← Wide"
        assert sum(override in line for line in lines) == 1, (
            "{!r} is drawn whole on one line: {!r}".format(override, lines))


# ===========================================================================
# a field name longer than a box is wide
# ===========================================================================

# a field whose name is longer than a Design box is wide, declared with its type
# on a base and reassigned, with no type of its own, on its subclass
LONG_FIELD = "connection_pool_maximum_idle_timeout_in_milliseconds"
_LONG_FIELD_FILES = {
    "cfg/__init__.py": "",
    "cfg/pool.py": (
        "class PoolSettings:\n"
        "    " + LONG_FIELD + ": int = 30000\n\n\n"
        "class FastPoolSettings(PoolSettings):\n"
        "    " + LONG_FIELD + " = 500\n"
    ),
}


def test_a_field_name_longer_than_its_box_wraps_inside_the_box(tmp_path_factory):
    """On FastPoolSettings's page both boxes draw the long field: each draws its
    name whole over as many rows as it needs, the base's type with it, every row
    inside the box's border and no row empty -- the field row wraps as the delta
    rows do.

    @param tmp_path_factory: pytest's factory of per-session folders (object)
    """
    data = _scan(tmp_path_factory, "design_long_field", _LONG_FIELD_FILES)
    fast, markup = _page(data, "cfg/pool.py", "FastPoolSettings")
    base = _row(data, "cfg/pool.py", "PoolSettings")
    assert [field["name"] for field in base["fields"]] == [LONG_FIELD], "premise: {!r}".format(base["fields"])
    assert [field["name"] for field in fast["fields"]] == [LONG_FIELD], "premise: {!r}".format(fast["fields"])
    for row in (base, fast):
        box = _box_slice(markup, _key(row))
        past = _rows_past_the_card(box)
        assert past == [], "{}'s rows stay inside its box: {!r}".format(row["name"], past)
        # the box's drawn text, with nothing put between its rows, holds the name whole
        drawn = "".join(html.unescape(text) for text in re.findall(r">([^<]*)<", box))
        assert LONG_FIELD in drawn, "{} draws the whole field name: {!r}".format(row["name"], drawn)
    assert "int" in _text(_box_slice(markup, _key(base))).split(), "the base's field keeps its type"


# a base and a subclass whose names, and whose overridden field's name, are each
# longer than a Design box is wide, so one override is wider than a whole row
LONG_BASE = "DistributedConfigurationRepositoryBaseWithAnExtraordinarilyLongName"
LONG_SUBCLASS = "DistributedConfigurationRepositoryForTheEuropeanRegionalDeployment"
_LONG_NAMES_FILES = {
    "app/__init__.py": "",
    "app/longnames.py": (
        "class " + LONG_BASE + ":\n"
        "    " + LONG_FIELD + ": int = 30000\n\n"
        "    def resolve_every_registered_partition_with_its_replica_placement(self):\n"
        "        return [1]\n\n"
        "    def summarise_the_aggregate_statistics_of_all_known_clusters(self):\n"
        "        return {'a': 1}\n\n\n"
        "class " + LONG_SUBCLASS + "(\n"
        "        " + LONG_BASE + "):\n"
        "    " + LONG_FIELD + " = 60000\n\n"
        "    def resolve_every_registered_partition_with_its_replica_placement(self):\n"
        "        return []\n\n"
        "    def a_member_added_only_by_the_european_deployment_with_a_long_name(self):\n"
        "        return 2\n"
    ),
}


def test_an_override_wider_than_a_row_keeps_its_arrow_with_the_base_it_points_at(tmp_path_factory):
    """The long-name subclass reassigns a field whose name, with its base's
    name, is wider than a whole row of its box, so the override is wrapped over
    several rows; still no row ends at the arrow or holds it alone at its
    start: the arrow begins the row that carries the base's name, and the
    override is drawn whole.

    @param tmp_path_factory: pytest's factory of per-session folders (object)
    """
    data = _scan(tmp_path_factory, "design_long_names", _LONG_NAMES_FILES)
    subclass, markup = _page(data, "app/longnames.py", LONG_SUBCLASS)
    # the overrides the box draws: every redefinition the subclass does not decline
    drawn_overrides = [entry for entry in subclass["overrides"]
                       if (entry.get("field") or entry.get("method")) not in subclass["declines"]]
    assert [entry.get("field") for entry in drawn_overrides] == [LONG_FIELD], (
        "premise: {!r}".format(subclass["overrides"]))
    assert drawn_overrides[0]["from"] == LONG_BASE, "premise: {!r}".format(drawn_overrides)
    lines = _delta_rows(markup, _key(subclass)).get("overrides", [])
    assert len(lines) > 2 and sum("←" in line for line in lines) == 1, (
        "premise: the one override wraps over several rows: {!r}".format(lines))
    for line in lines:
        assert not line.endswith("←"), "a row never ends at an arrow: {!r}".format(lines)
        if "←" in line:
            # the arrow, a space, then the start of the base's name on the same row
            assert re.search(r"← " + LONG_BASE[:8], line), (
                "the arrow stays on the row of the base it points at: {!r}".format(lines))
    # the rows read together, with nothing put between them, hold the override whole
    drawn = "".join(lines)
    assert LONG_FIELD in drawn.replace(" ", "") and LONG_BASE in drawn.replace(" ", ""), drawn


# ===========================================================================
# no break: the Library's own cards and the Inside view's cards carry none of the delta
# ===========================================================================

def test_the_library_and_inside_view_cards_carry_no_delta(payload):
    """The cards every other page draws are unchanged: the Library's page for
    app/figures.py carries no delta line, no overrides or declines row and no
    cut-chain sentence; and a subclass's card asked for the way the Library
    (full) and the Inside view (capped) ask for it -- three arguments, no
    option -- draws no delta line either.

    @param payload: the real page payload for a real scan of the invented codebase (dict)
    """
    result = _render_library(payload, [("openFile", "app/figures.py")])
    assert "error" not in result, result
    page = result["html"]
    assert "Disc" in page, "premise: the Library page lists Disc"
    assert "oc-delta" not in page, "the Library's cards never carry a delta line"
    words = _text(page)
    for phrase in ("overrides", "declines", "What it adds is unknown"):
        assert phrase not in words, "the Library's cards never say {!r}".format(phrase)
    disc = _row(payload, "app/figures.py", "Disc")
    _disc_premises(disc)
    # the two calls other pages make: the Library's full card, the Inside view's capped one
    probe = ("out.full = ObjectCard.draw(ObjectCard.measure(%s, 520, false), {x: 0, y: 0});"
             "out.capped = ObjectCard.draw(ObjectCard.measure(%s, 300, true), {x: 0, y: 0});"
             ) % (json.dumps(disc), json.dumps(disc))
    cards = _run(payload, probe)
    _fail_if_unbuilt(cards)
    for form in ("full", "capped"):
        assert "oc-delta" not in cards[form], (
            "a {} card asked for without the option never carries a delta line: {!r}"
            .format(form, cards[form]))
