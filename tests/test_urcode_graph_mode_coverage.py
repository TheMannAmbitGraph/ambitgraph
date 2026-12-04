"""Every mode the Graph pane offers must carry the pane's two guarantees:
a file it names can be opened in the Library, and a label it draws is
measured against its card rather than cut to a character count.

These pins read the module's SOURCE, so they run without a browser and
cover the whole mode set on every leg. They are deliberately the weaker
half of the pair: source coverage catches a mode that was missed entirely
-- no Library door at all, a filename still cut by a fixed number of
characters -- while the rendered pin in tests/test_urcode_graph_containment.py
is what proves a label actually sits inside its card, in pixels. A mode can
satisfy everything here and still overflow, which is why both exist.

NOTHING HERE IS A TYPED LIST. The mode set is read from the toolbar's own
`data-m` buttons and the mode-to-method mapping is read from the render
dispatch, so a mode added to the pane joins these pins by existing rather
than by someone remembering to add it.
"""
import re

from ambitgraph.omniscient_next import _read


def _source():
    """The module's text with its comments removed.

    Comments are stripped because these pins match on code shapes: a
    sentence in a comment mentioning a character count would otherwise
    read as the very truncation being forbidden, and a comment naming a
    door would satisfy a pin no code satisfies.
    """
    text = _read("graph.js")
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)   # block comments
    # line comments, but never a "//" inside a string literal: the only
    # such cases here are URLs and path separators, which carry no space
    # before the slashes, so the anchor requires start-of-line or space
    text = re.sub(r"(^|\s)//[^\n]*", r"\1", text)
    return text


def _modes():
    """Every mode name the pane's own toolbar offers, in its order."""
    modes = re.findall(r'data-m="([a-z]+)"', _read("graph.js"))
    assert len(modes) >= 5, (
        f"read {modes!r} from the toolbar — the pane offers at least five "
        f"modes, so this is a bent reader rather than a smaller pane")
    return modes


def _mode_methods():
    """{mode name: the method that renders it}, read from the dispatch.

    The render dispatch is a chain of `this.mode==="x" ? this._xSVG(g) :`
    arms ending in a bare default arm. Both forms are read here, so the
    mapping cannot drift from the code that does the dispatching, and a
    sixth arm is picked up without an edit.
    """
    src = _source()
    # each explicit arm names its mode and the method that draws it
    arms = dict(re.findall(
        r'this\.mode\s*===\s*"([a-z]+)"\s*\?\s*this\.(_[A-Za-z]+)\(', src))
    # the final arm has no test: it is whatever the chain falls through to
    tail = re.search(r':\s*this\.(_[A-Za-z]+)\(g\)\s*;', src)
    assert tail, "the render dispatch's default arm was not found"
    default_method = tail.group(1)

    mapping = dict(arms)
    for mode in _modes():
        mapping.setdefault(mode, default_method)

    missing = [m for m in _modes() if m not in mapping]
    assert not missing, f"no render method found for modes {missing}"
    return mapping


def _method_body(src, method):
    """One class method's text, from its own signature to the next method.

    Sliced by the two-space-indented method signatures the class uses, so
    a body is never identified by a line number: line numbers move every
    time anything above them changes.
    """
    starts = [(m.start(), m.group(1)) for m in
              re.finditer(r"\n  ([A-Za-z_]+)\([^)]*\)\s*\{", src)]
    for index, (offset, name) in enumerate(starts):
        if name == method:
            end = starts[index + 1][0] if index + 1 < len(starts) else len(src)
            return src[offset:end]
    raise AssertionError(f"method {method} not found in the source")


# the mode set and the mapping are read once, at import, so a broken
# reader fails collection loudly instead of quietly shrinking the
# population every parameterized pin below runs over
MODES = _modes()
MODE_METHODS = _mode_methods()


import pytest  # noqa: E402  (after the readers, so a bent read fails first)


def test_every_mode_in_the_toolbar_has_a_render_method():
    """The toolbar and the dispatch describe the same set of modes: a
    button with no method is a mode that renders nothing."""
    assert set(MODES) <= set(MODE_METHODS), (
        f"toolbar modes {sorted(set(MODES) - set(MODE_METHODS))} have no "
        f"render method")
    assert len(MODES) == len(MODE_METHODS), (
        f"the toolbar offers {len(MODES)} modes but the mapping resolved "
        f"{len(MODE_METHODS)}: {MODE_METHODS}")


@pytest.mark.parametrize("mode", MODES)
def test_this_mode_offers_a_library_door(mode):
    """Every mode that names a file emits the Library door beside it.

    The door is one attribute, `data-lib`, read by the pane's single click
    handler; a mode that draws file names without it lets a reader re-aim
    the graph at a file but never open it.
    """
    body = _method_body(_source(), MODE_METHODS[mode])
    # a mode that names no file has no door to owe; every mode here does,
    # so the premise is asserted rather than assumed
    assert "data-seed=" in body or "data-seed" in body, (
        f"{MODE_METHODS[mode]} names no file, so this pin proved nothing")
    assert "data-lib" in body, (
        f"{mode} ({MODE_METHODS[mode]}) names files but emits no data-lib: "
        f"no way to open a file's own page from this mode")


@pytest.mark.parametrize("mode", MODES)
def test_this_mode_never_cuts_a_filename_to_a_character_count(mode):
    """A filename is fitted to the room its card gives it, never sliced to
    a fixed number of characters.

    A character count against a fixed pixel box is the defect itself: the
    count cannot know the box, so the label either overflows or is cut
    shorter than it needed to be.
    """
    body = _method_body(_source(), MODE_METHODS[mode])
    # `.pop()` yields the basename; a numeric slice straight after it is a
    # character-count truncation of a visible label
    cuts = re.findall(r"\.pop\(\)\s*\.slice\(0,\s*\d+\s*\)", body)
    assert not cuts, (
        f"{mode} ({MODE_METHODS[mode]}) cuts {len(cuts)} filename label(s) "
        f"to a character count: {cuts} — the card's own room is what should "
        f"decide, through fit()")


@pytest.mark.parametrize("mode", MODES)
def test_this_mode_measures_its_labels_against_its_cards(mode):
    """Every mode that draws boxed labels asks the fit helper for its
    room, so the guarantee is the pane's rather than one view's.

    The table mode is exempt and says so: it renders an HTML table, whose
    containment is the cell's and is pinned in the rendered suite.
    """
    method = MODE_METHODS[mode]
    body = _method_body(_source(), method)
    if "<text" not in body:
        # an HTML mode draws no SVG label; its containment is CSS's
        assert "<td" in body or "<table" in body, (
            f"{method} draws neither SVG text nor an HTML table")
        return
    assert "fit(" in body, (
        f"{mode} ({method}) draws SVG labels but never calls fit(), so no "
        f"label in this mode knows how much room its card gives it")


def _views_drawing_the_seed():
    """The views that draw the seeded file's own name.

    Derived from the source rather than listed: a view that renders
    `seed.id` is showing the reader the file the whole view is about, and
    that file is as much a file as any neighbour. Reading it this way means
    a new view cannot draw the seed and escape the pin below.
    """
    source = _source()
    return [mode for mode in MODES
            if "seed.id" in _method_body(source, MODE_METHODS[mode])]


SEED_VIEWS = _views_drawing_the_seed()


@pytest.mark.parametrize("mode", SEED_VIEWS)
def test_the_seeded_file_offers_a_library_door_too(mode):
    """The file a view is ABOUT must be openable, not only its neighbours.

    Every door on this pane is keyed to the index of the file it opens. A
    door for a neighbour is keyed to that neighbour's own index; the seed's
    door is the only one keyed to `this.seed`, so its absence is invisible
    to any count of doors in aggregate — which is exactly how a pane full of
    doors can leave the file at its centre with none.
    """
    body = _method_body(_source(), MODE_METHODS[mode])
    assert "data-lib" in body, (
        f"{mode} ({MODE_METHODS[mode]}) emits no Library door at all")
    # The door must be KEYED TO THE SEED. Matching a bare "this.seed" would
    # pass on every view, because each one opens by reading N[this.seed] --
    # so the emission itself is what gets matched, not the mention.
    seed_doors = re.findall(r"data-lib=\"'\+\s*this\.seed\s*\+'\"", body)
    assert seed_doors, (
        f"{mode} ({MODE_METHODS[mode]}) draws the seeded file's name but emits "
        f"no data-lib keyed to this.seed: the neighbours can be opened and the "
        f"file the view is about cannot")


def test_every_view_that_draws_the_seed_is_under_the_seed_door_pin():
    """The seed population is non-empty and smaller than the mode set.

    A derived population that silently came back empty would make the pin
    above pass by having nothing to run on; and a population equal to every
    mode would mean the reader matched something other than the seed.
    """
    assert SEED_VIEWS, "no view was found drawing the seed — a bent reader"
    assert len(SEED_VIEWS) < len(MODES), (
        f"every mode matched the seed reader ({SEED_VIEWS}), which the table "
        f"view should not: it lists neighbours and draws no seed card")


def test_the_fit_helper_is_defined_once_and_shared():
    """One helper, at module scope, so every mode measures the same way.

    Two copies would let one view's idea of room drift from another's,
    which is how a fix lands in one mode and looks like a fix to the pane.
    """
    src = _source()
    definitions = re.findall(r"\nfunction fit\s*\(", src)
    assert len(definitions) == 1, (
        f"expected exactly one module-scope fit() definition, found "
        f"{len(definitions)}")
