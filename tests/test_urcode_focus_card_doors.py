"""The whole map's file focus card carries two doors, not one: the file
opens in the Graph and in the Library, and each door is wired to its own
view through the screen's public surfaces.

The card is the map's own; a door that exists in the markup but reaches
no view would be a label about nothing, so the wiring is pinned beside
the markup.
"""
from test_shell_urcode_next import _screen


def test_the_file_focus_card_opens_in_the_library_as_well_as_the_graph(tmp_path):
    """Render the screen, then check the card's two doors and their wires.

    Steps: build the screen over the fixture scan; assert the card markup
    names both doors by their data-go key and their visible words; assert
    the whole map exposes a library door beside its graph door; assert the
    screen's wiring sends that door to the library view's own openFile and
    switches to the library pane."""
    _, screen = _screen(tmp_path)
    assert 'data-go="graph"' in screen and "Open in Graph" in screen, \
        "the Graph door stays"
    assert 'data-go="library"' in screen and "Open in Library" in screen, \
        "the Library door is on the card"
    assert "wm.onFileLibrary" in screen and "lb.openFile(" in screen, \
        "the Library door reaches the library view's own openFile"
    assert 'switchView("library")' in screen, \
        "opening a file in the Library also shows the Library pane"
