"""Every icon token resolves to a real sprite symbol.

The defect class this pins: an icon token referenced at call sites but
never added to GLYPHS — "ic-flag", for instance, which marks the Action
items rail tab and the Action items list blocks — makes
<use href="#ic-flag"> resolve to no <symbol>, and every such icon slot
renders EMPTY — silently, because a dangling SVG <use> draws nothing and
errors nowhere. An icon that fails invisibly
is exactly the kind of gap only a class-level pin catches.

Two pins, one class:
- the STATIC half: every "ic-*" string literal in shell.py's source is a
  GLYPHS key, so an unregistered token cannot be typed anywhere in the
  module (call sites, rail tuples, registry dicts) without going red;
- the RENDERED half: on a built page that includes the Action items tab
  (an ic-flag site), every <use href="#ic-*"> has a matching
  <symbol id="ic-*"> in the document's one sprite.
"""
import ast
import pathlib
import re

from ambitgraph import shell

from test_shell_action_items import _page

_TOKEN = re.compile(r"ic-[a-z0-9-]+")


def test_every_icon_token_in_the_source_is_a_defined_glyph():
    src = pathlib.Path(shell.__file__.rstrip("c")).read_text(encoding="utf-8")
    tree = ast.parse(src)
    tokens = {node.value for node in ast.walk(tree)
              if isinstance(node, ast.Constant)
              and isinstance(node.value, str)
              and _TOKEN.fullmatch(node.value)}
    missing = sorted(tokens - set(shell.GLYPHS))
    assert not missing, (
        f"icon tokens referenced in shell.py with no GLYPHS symbol — these "
        f"render as EMPTY icon slots: {missing}")


def test_every_svg_use_on_a_rendered_page_resolves_to_a_sprite_symbol(tmp_path):
    html = _page(tmp_path)
    uses = set(re.findall(r'<use href="#(ic-[a-z0-9-]+)"', html))
    symbols = set(re.findall(r'<symbol id="(ic-[a-z0-9-]+)"', html))
    assert uses, "no <use> references found — the probe is broken, not green"
    missing = sorted(uses - symbols)
    assert not missing, (
        f"the rendered page references sprite symbols that do not exist — "
        f"these icons draw nothing: {missing}")
