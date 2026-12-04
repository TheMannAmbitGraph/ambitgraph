"""The substitution rewrite lands on the name, whatever characters surround it.

`_rewrite_points` replaces each substitution point at the position the parser
reports. The parser reports columns in UTF-8 bytes, while the source is edited as
text, so both ends of every edit are converted to character columns first. The
one-byte case and the earlier-line case are controls. At three and four bytes a
misplaced edit can still parse, so the shared unit's own syntax check cannot
catch it; those cases are pinned here, at the unit and at the whole proposal.
"""
import ast

import pytest

from ambitgraph import parameterize as pz
from test_parameterized_wall import param_cluster, param_repo

HM_POINT = [{"kind": "name", "point": "HMSwitch", "parameter": "hm_switch"}]
HM_ATTR_POINT = [{"kind": "attr", "point": "mod.HMSwitch",
                  "parameter": "hm_switch"}]

# one character of each UTF-8 width: 1, 2, 3 and 4 bytes
WIDTHS = [("a", 1), ("é", 2), ("中", 3), ("\U0001F600", 4)]


@pytest.mark.parametrize("char, width", WIDTHS,
                         ids=[f"{width}-byte" for _, width in WIDTHS])
def test_a_name_after_a_wide_character_is_replaced_in_place(char, width):
    """Put one character of the given width before the name on its line,
    rewrite, and expect only the name changed."""
    assert len(char.encode("utf-8")) == width
    code = f"def f():\n    x = '{char}'; return HMSwitch()\n"
    assert pz._rewrite_points(code, HM_POINT) == \
        f"def f():\n    x = '{char}'; return hm_switch()\n"


def test_every_occurrence_on_one_line_is_replaced_around_wide_characters():
    """Two occurrences on one line, each preceded by a wide character, both
    land on the name."""
    code = "def f():\n    return ('中', HMSwitch, '\U0001F600', HMSwitch)\n"
    assert pz._rewrite_points(code, HM_POINT) == \
        "def f():\n    return ('中', hm_switch, '\U0001F600', hm_switch)\n"


def test_the_end_of_the_name_is_converted_as_well_as_its_start():
    """A four-byte character before the name and a three-byte one after it:
    the edit keeps everything after the name, down to the closing parenthesis."""
    code = "def f():\n    x = '\U0001F600'; return HMSwitch('中')\n"
    assert pz._rewrite_points(code, HM_POINT) == \
        "def f():\n    x = '\U0001F600'; return hm_switch('中')\n"


def test_a_full_width_name_is_replaced_by_its_width_in_the_source():
    """The parser reads the full-width spelling as HMSwitch, but in the source
    it is eight characters and twelve bytes; the edit covers exactly those
    eight characters."""
    code = "def f():\n    return ＨＭSwitch()\n"
    assert ast.parse(code).body[0].body[0].value.func.id == "HMSwitch"
    assert pz._rewrite_points(code, HM_POINT) == \
        "def f():\n    return hm_switch()\n"


def test_an_attribute_point_after_a_wide_character_is_replaced_whole():
    """An attribute point after a three-byte character is replaced as one
    expression."""
    code = "def f(mod):\n    x = '中'; return mod.HMSwitch()\n"
    assert pz._rewrite_points(code, HM_ATTR_POINT) == \
        "def f(mod):\n    x = '中'; return hm_switch()\n"


def test_an_attribute_point_spanning_two_lines_after_a_wide_character():
    """An attribute point that starts after a three-byte character and ends on
    the next line collapses to the parameter on its first line."""
    code = "def f(mod):\n    return ('中', mod\n            .HMSwitch)\n"
    assert pz._rewrite_points(code, HM_ATTR_POINT) == \
        "def f(mod):\n    return ('中', hm_switch)\n"


def test_a_wide_character_on_an_earlier_line_moves_nothing():
    """A wide character on a line above the name does not affect the edit."""
    code = "def f():\n    x = '中'\n    return HMSwitch()\n"
    assert pz._rewrite_points(code, HM_POINT) == \
        "def f():\n    x = '中'\n    return hm_switch()\n"


def _add_to_every_site(repo, old, new):
    """Replace one line shape in both fixture sites, keeping their bodies alike."""
    for stem, cls in (("switch", "DemoSwitch"), ("climate", "DemoClimate")):
        site = repo / "pkg" / f"{stem}.py"
        text = site.read_text(encoding="utf-8")
        text = text.replace(old.format(cls=cls), new.format(cls=cls))
        site.write_text(text, encoding="utf-8", newline="\n")


def test_the_proposal_lifts_the_right_name_after_a_wide_character(tmp_path):
    """Plan a merge whose sites carry a three-byte character before the point
    on the same line, and read the shared unit."""
    repo = param_repo(tmp_path)
    _add_to_every_site(repo, "    entity = {cls}(coordinator, entry)",
                       '    entity = "中" and {cls}(coordinator, entry)')
    out = pz.plan_parameterized_merge(param_cluster(), repo)
    assert out["ok"], out.get("reason")
    shared = out["shared_code"]
    ast.parse(shared)
    assert 'entity = "中" and demo_switch(coordinator, entry)' in shared


def test_the_proposal_is_right_where_a_misplaced_edit_would_still_parse(
        tmp_path):
    """The point ends its line after a three-byte character, the shape where
    a misplaced edit still parses; the shared unit must name the parameter."""
    repo = param_repo(tmp_path)
    _add_to_every_site(repo, "    entity = {cls}(coordinator, entry)",
                       '    factory = "中" and {cls}\n'
                       "    entity = factory(coordinator, entry)")
    out = pz.plan_parameterized_merge(param_cluster(), repo)
    assert out["ok"], out.get("reason")
    shared = out["shared_code"]
    ast.parse(shared)
    assert 'factory = "中" and demo_switch\n' in shared
