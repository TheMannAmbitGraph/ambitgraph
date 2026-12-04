"""The Cockpit's tab rail keeps its fixed order, and no panel of a default build opts out of being hidden."""
import re

from test_shell import shell_html


def test_the_rail_keeps_its_order():
    """The tab rail lists the screens in their fixed order."""
    tabs = re.findall(r'data-nav="([^"]+)"', shell_html())
    assert tabs == ["overview", "audits", "finances", "library", "permissions", "manager", "tasks"]


def test_no_panel_of_a_default_build_opts_out_of_being_hidden():
    """No section of a default build carries the opt-out from the hide control."""
    # anchored at a real tag: an unanchored scan runs straight through the inline <script>, where a querySelector
    # string and a code comment can sit either side of no '>' at all and read as a match
    keys = re.findall(r'<section[^>]*data-panel="([^"]+)"[^>]*data-nohide', shell_html())
    assert keys == []
