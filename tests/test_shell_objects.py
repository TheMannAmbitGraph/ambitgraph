"""Cockpit object anatomy:
Header / Tile / Block discipline INSIDE every screen, plus the Block Bar and
the honest-static chat. Every string on a screen must live inside exactly
ONE leading `.cp-hero` or inside a `.cp-panel` — never floating directly on
`section[data-screen]`. This module is the output-level ontology guard for
that rule (mirrors the render-gate idea, stdlib-only — no bs4 dependency).
"""
import json
import re
from html import escape as esc
from html.parser import HTMLParser

from test_shell import run_fixture, shell_html

from ambitgraph.portal import load_portal
from ambitgraph.shell import build_shell, GLYPHS, _KICKERS, _SHELL_CSS

# --- a tiny stdlib DOM tree, just enough to check direct-child anatomy -----

_VOID_TAGS = {"input", "br", "hr", "meta", "link", "img", "col", "area",
              "base", "embed", "source", "track", "wbr"}


class _Node:
    def __init__(self, tag, attrs):
        self.tag = tag
        self.attrs = dict(attrs)
        self.children = []


class _TreeBuilder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = _Node("#root", {})
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = _Node(tag, attrs)
        self.stack[-1].children.append(node)
        if tag not in _VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.stack[-1].children.append(_Node(tag, attrs))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        if data.strip():
            self.stack[-1].children.append(("#text", data.strip()))


def parse_tree(html: str) -> _Node:
    tb = _TreeBuilder()
    tb.feed(html)
    return tb.root


def _find_all(node, tag=None, attr=None):
    out = []
    for c in node.children:
        if isinstance(c, _Node):
            if (tag is None or c.tag == tag) and (
                    attr is None or attr in c.attrs):
                out.append(c)
            out.extend(_find_all(c, tag, attr))
    return out


# map/ratify are the two Audits destinations — still eight screens, each
# held to the same hero-then-blocks anatomy.
SCREENS = ("overview", "audits-scans", "audits-ratify", "finances",
           "library", "permissions", "manager", "tasks")


def _assert_hero_then_blocks(sections):
    # The render-gate idea: no text/h1/h2/p/div is EVER a direct child of a
    # screen section — only one leading header.cp-hero, then section.cp-panel.
    for s in sections:
        name = s.attrs["data-screen"]
        kids = s.children
        assert kids, f"{name}: empty screen"
        first = kids[0]
        assert isinstance(first, _Node) and first.tag == "header", name
        assert "cp-hero" in first.attrs.get("class", ""), name
        for k in kids[1:]:
            assert isinstance(k, _Node), f"{name}: stray text node {k!r}"
            assert k.tag == "section", (
                f"{name}: direct child {k.tag!r} is not a section.cp-panel")
            assert "cp-panel" in k.attrs.get("class", ""), name
        # and no more than one hero
        assert sum(1 for k in kids if isinstance(k, _Node)
                   and "cp-hero" in k.attrs.get("class", "")) == 1, name


def test_ontology_every_screen_is_hero_then_blocks():
    html = shell_html(runs=[run_fixture()])
    tree = parse_tree(html)
    sections = _find_all(tree, "section", attr="data-screen")
    assert len(sections) == 8
    _assert_hero_then_blocks(sections)


def test_hero_anatomy_all_eight_screens():
    html = shell_html()
    tree = parse_tree(html)
    sections = _find_all(tree, "section", attr="data-screen")
    assert {s.attrs["data-screen"] for s in sections} == set(SCREENS)
    for s in sections:
        hero = s.children[0]
        dir_node = _find_all(hero, "div")[0]
        assert dir_node.attrs.get("class") == "cp-hero__dir"
        # dir crumb text is a #text child of dir_node
        text = next(c for c in dir_node.children if isinstance(c, tuple))
        # the crumb root is the portal's own title where a portal names the
        # page, and the brand where nothing does — never an invented
        # product noun.
        assert text[1].startswith("AmbitGraph ▸"), s.attrs["data-screen"]
        kicker = _find_all(hero, "div")[1]
        assert kicker.attrs.get("class") == "cp-hero__kicker"
        title = _find_all(hero, "h1")
        assert title and title[0].attrs.get("class") == "cp-hero__title"


_EXPECTED_BLOCK_PREFIXES = {
    "overview.runs", "overview.events", "audits.scans.runs",
    "fin.budget", "fin.stages",
    "lib.assets", "permissions.later", "manager.later", "tasks.later",
}
_EXPECTED_PER_RUN_PREFIXES = ("audits.scans.findings.",
                              "audits.scans.families.",
                              "audits.ratify.queue.")


def test_block_hd_has_icon_and_title_and_binding_keys_exist():
    html = shell_html(runs=[run_fixture("run-x")])
    tree = parse_tree(html)
    blocks = [n for n in _find_all(tree, "section")
             if "cp-panel" in n.attrs.get("class", "")]
    keys = {b.attrs.get("data-panel") for b in blocks}
    assert _EXPECTED_BLOCK_PREFIXES <= keys
    for prefix in _EXPECTED_PER_RUN_PREFIXES:
        assert any(k.startswith(prefix) for k in keys), prefix

    for b in blocks:
        hd = _find_all(b, "div")[0]
        assert hd.attrs.get("class") == "cp-panel__hd"
        svg = _find_all(hd, "svg")
        assert svg, b.attrs.get("data-panel")
        use = _find_all(svg[0], "use")
        assert use and use[0].attrs.get("href", "").startswith("#"), \
            b.attrs.get("data-panel")
        # the title is a real h2 heading (screen-reader heading map),
        # still class-bound so every consumer (Block Bar, chat context,
        # this test) reads the same hook
        title = _find_all(hd, "h2")
        assert title and "cp-panel__title" in title[0].attrs.get("class", "")


def test_new_sprite_tokens_defined_exactly_once():
    html = shell_html()
    for token in ("ic-signal", "ic-layers", "ic-chart", "ic-hammer",
                  "ic-chat", "ic-eye", "ic-audit"):
        assert token in GLYPHS
        assert html.count(f'id="{token}"') == 1, token


def test_fabs_and_panels_present():
    html = shell_html()
    assert 'id="cp-fab-chat"' in html and 'id="cp-fab-panels"' in html
    assert 'href="#ic-hammer"' in html
    assert 'href="#ic-chat"' in html
    assert 'class="cp-panelbar"' in html
    assert "Blocks on this screen" in html
    assert 'class="cp-chatpanel"' in html
    assert "Ask your assistant" in html
    assert "nothing leaves this file" in html
    assert 'class="cp-chat__preview"' in html
    assert 'class="cp-chat__q"' in html


def test_storage_discipline_localStorage_only_in_cpstore():
    from ambitgraph.shell import _SHELL_JS
    js = _SHELL_JS
    start = js.index("function cpStore(")
    depth = 0
    end = start
    started = False
    for i in range(start, len(js)):
        if js[i] == "{":
            depth += 1
            started = True
        elif js[i] == "}":
            depth -= 1
            if started and depth == 0:
                end = i + 1
                break
    fn_body = js[start:end]
    total = js.count("localStorage")
    inside = fn_body.count("localStorage")
    assert inside > 0, "cpStore never touches localStorage"
    assert inside == total, (
        "localStorage referenced outside the cpStore helper "
        f"({total - inside} stray reference(s))")


def test_chips_carry_data_tile():
    html = shell_html()
    assert 'class="chip" data-ui-kind="data"' in html


def test_ratify_screen_has_no_floating_mid_body_heading():
    # a "Ratification queue — ..." line rendered as a bare bold heading with
    # no glyph/count/collapse, floating between the bulk-accept cards and
    # the queue cards, is the exact thing rule (1)/(2) forbids. The block
    # that wraps it ("Queue — {run}") already carries that label + count,
    # so the redundant floating heading never renders.
    html = shell_html(runs=[run_fixture("run-a")])
    assert "Ratification queue" not in html
    assert "Queue — run-a" in html


def _css_rule(css, selector):
    # anchor on "<newline>selector" so e.g. ".cp-chatpanel {" doesn't match
    # inside the combined ".cp-panelbar, .cp-chatpanel {" selector list —
    # every rule in this stylesheet starts its own line.
    idx = css.find("\n" + selector)
    assert idx != -1, f"missing selector {selector!r}"
    idx += 1
    return css[idx:css.index("}", idx) + 1]


def test_fab_badge_hidden_attribute_actually_hides_it():
    # with nothing hidden, the badge must not show a permanent "0".
    # Root cause — `.cp-fab-badge`
    # sets `display:flex` unconditionally, and an AUTHOR rule beats the
    # browser's UA `[hidden] { display:none }` rule regardless of
    # specificity, so the `hidden` attribute the JS toggles takes no
    # visual effect alone. The badge needs its own `[hidden]` override.
    rule = _css_rule(_SHELL_CSS, ".cp-fab-badge[hidden]")
    assert "display:none" in rule.replace(" ", "")


def _px(css, selector, prop):
    rule = _css_rule(css, selector)
    m = re.search(prop + r"\s*:\s*(-?\d+)px", rule)
    assert m, f"{prop} not found in {selector!r} rule: {rule}"
    return int(m.group(1))


def test_blockbar_panel_never_occludes_the_chat_fab():
    # opening the
    # Block Bar panel must not cover the chat FAB (its own panel sits
    # well above both fabs), an asymmetry between the two persistent
    # controls. Guard the INVARIANT, not a pinned pixel, so a future
    # reposition of either fab can't silently introduce the overlap.
    fab_h = _px(_SHELL_CSS, ".cp-fab {", "height")
    chat_fab_bottom = _px(_SHELL_CSS, ".cp-fab-chat {", "bottom")
    chat_fab_top = chat_fab_bottom + fab_h
    blockbar_bottom = _px(_SHELL_CSS, ".cp-panelbar {", "bottom")
    chatpanel_bottom = _px(_SHELL_CSS, ".cp-chatpanel {", "bottom")
    assert blockbar_bottom >= chat_fab_top, (
        "the Block Bar panel's bottom edge sits inside the chat FAB's "
        "vertical span — opening it covers the chat FAB")
    assert chatpanel_bottom >= chat_fab_top


def test_block_collapse_never_uses_overflow_hidden():
    # collapse must toggle `display` only — never
    # overflow/height tricks, or the sticky ratify .progressbar breaks.
    for sel in (".cp-panel {", ".cp-panel__bd {", ".cp-panel.closed"):
        idx = _SHELL_CSS.find(sel)
        assert idx != -1, sel
        rule = _SHELL_CSS[idx:_SHELL_CSS.index("}", idx) + 1]
        assert "overflow:hidden" not in rule.replace(" ", ""), rule
        assert "max-height" not in rule, rule


# ===========================================================================
# The Home screen anatomy.
# The Home screen exists only
# when a portal config loaded; it is held to the exact same hero-then-blocks
# law as every other screen, just one screen deeper in the
# rail. `_assert_hero_then_blocks` above is the SAME guard extended to
# cover it — not loosened, not duplicated.
# ===========================================================================

def _minimal_portal(tmp_path, title=None, sub=None, group_tiles=None,
                    name="portal.json"):
    tiles = group_tiles if group_tiles is not None else [
        {"kind": "link", "href": "https://x.example.com", "label": "X"}]
    data = {"v": 1, "groups": [{"id": "g1", "label": "G1", "tiles": tiles}]}
    if title is not None:
        data["title"] = title
    if sub is not None:
        data["sub"] = sub
    p = tmp_path / name
    p.write_text(json.dumps(data), encoding="utf-8")
    return load_portal(p)


def _home_section_html(html: str) -> str:
    marker = '<section data-screen="home">'
    start = html.index(marker)
    rest = html[start + len(marker):]
    nxt = rest.find('<section data-screen="')
    return rest if nxt == -1 else rest[:nxt]


def test_screen_count_is_eight_without_a_portal_and_nine_with_one(tmp_path):
    html_no = shell_html(runs=[run_fixture()])
    sections_no = _find_all(parse_tree(html_no), "section",
                            attr="data-screen")
    assert len(sections_no) == 8
    _assert_hero_then_blocks(sections_no)

    cfg = _minimal_portal(tmp_path)
    html_yes = build_shell([run_fixture()], None, [], [], portal=cfg)
    sections_yes = _find_all(parse_tree(html_yes), "section",
                             attr="data-screen")
    assert len(sections_yes) == 9
    _assert_hero_then_blocks(sections_yes)


def test_home_screen_is_hero_then_blocks_like_every_other(tmp_path):
    cfg = _minimal_portal(tmp_path)
    html = build_shell([run_fixture()], None, [], [], portal=cfg)
    sections = _find_all(parse_tree(html), "section", attr="data-screen")
    home = [s for s in sections if s.attrs["data-screen"] == "home"]
    assert len(home) == 1
    _assert_hero_then_blocks(home)


def test_home_hero_has_crumb_kicker_title_and_sub(tmp_path):
    cfg = _minimal_portal(tmp_path, title="Platform team",
                          sub="Everything in one place.")
    html = build_shell([run_fixture()], None, [], [], portal=cfg)
    home = _home_section_html(html)
    # this build HAS a portal, and its title is "Platform team" - so
    # the crumb root is that title, not the brand fallback: when a portal
    # names the page, the chrome follows the portal.
    assert "Platform team ▸ Home" in home
    assert esc(_KICKERS["home"]) in home
    assert 'cp-hero__title">Platform team<' in home
    assert "Everything in one place." in home


def test_portal_group_blocks_carry_namespaced_data_block_keys(tmp_path):
    cfg = _minimal_portal(tmp_path)
    html = build_shell([run_fixture()], None, [], [], portal=cfg)
    assert 'data-panel="portal.g1"' in html


def test_home_has_a_glossary_block(tmp_path):
    cfg = _minimal_portal(tmp_path)
    html = build_shell([run_fixture()], None, [], [], portal=cfg)
    assert 'data-panel="home.glossary"' in html
    idx = html.index('data-panel="home.glossary"')
    assert "What these words mean" in html[idx:idx + 300]


def test_portal_tiles_carry_data_tile(tmp_path):
    cfg = _minimal_portal(tmp_path)
    html = build_shell([run_fixture()], None, [], [], portal=cfg)
    home = _home_section_html(html)
    assert "data-ui-kind=" in home


def test_a_group_with_no_visible_tiles_draws_no_empty_block(tmp_path):
    # every tile in this group is a SCREEN tile, so it rides up into the
    # descent row and the group is left with nothing of its own to show —
    # no visibility axis exists, so this is the one way this
    # condition can arise.
    cfg = _minimal_portal(tmp_path, group_tiles=[
        {"kind": "screen", "target": "library"}])
    html = build_shell([run_fixture()], None, [], [], portal=cfg)
    assert 'data-panel="portal.g1"' not in html


def test_home_is_first_in_the_rail_and_overview_keeps_ic_grid(tmp_path):
    cfg = _minimal_portal(tmp_path)
    html = build_shell([run_fixture()], None, [], [], portal=cfg)
    rail = html.split('class="cp-tb-rail"')[1].split("</nav>")[0]
    assert rail.index('data-nav="home"') < rail.index('data-nav="overview"')
    home_tab = rail.split('data-nav="home"')[1][:250]
    overview_tab = rail.split('data-nav="overview"')[1][:250]
    assert 'href="#ic-home"' in home_tab
    assert 'href="#ic-grid"' in overview_tab


# ===========================================================================
# The Audits ▸ Code library screen anatomy.
# Exists only when at
# least one run carries a loadable results/symbols.json plane — the exact
# "home" precedent (`portal is not None`) applied to a different
# artifact. `_assert_hero_then_blocks` above is the SAME guard, unchanged.
# ===========================================================================

def test_screen_count_is_eight_without_a_symbols_plane_and_nine_with_one():
    from test_shell_library import lib_run
    html_no = shell_html(runs=[run_fixture()])
    sections_no = _find_all(parse_tree(html_no), "section",
                            attr="data-screen")
    assert len(sections_no) == 8
    _assert_hero_then_blocks(sections_no)

    html_yes = build_shell([lib_run("run-x")], None, [], [])
    sections_yes = _find_all(parse_tree(html_yes), "section",
                             attr="data-screen")
    assert len(sections_yes) == 9
    _assert_hero_then_blocks(sections_yes)


def test_audits_library_screen_is_hero_then_blocks_like_every_other():
    from test_shell_library import lib_run
    html = build_shell([lib_run("run-x")], None, [], [])
    sections = _find_all(parse_tree(html), "section", attr="data-screen")
    lib = [s for s in sections if s.attrs["data-screen"] == "audits-library"]
    assert len(lib) == 1
    _assert_hero_then_blocks(lib)


def test_audits_library_blocks_have_stable_data_block_keys():
    from test_shell_library import lib_run
    html = build_shell([lib_run("run-x")], None, [], [])
    tree = parse_tree(html)
    lib = [s for s in _find_all(tree, "section", attr="data-screen")
          if s.attrs["data-screen"] == "audits-library"][0]
    blocks = [n for n in _find_all(lib, "section")
             if "cp-panel" in n.attrs.get("class", "")]
    keys = [b.attrs.get("data-panel") for b in blocks]
    assert keys, "no blocks on audits-library"
    assert all(keys), "every block needs a stable data-panel key"
    assert len(keys) == len(set(keys)), "data-panel keys must be unique"


def test_audits_library_screen_labels_and_glossary_registered():
    from ambitgraph.shell import _GLOSSARY, _KICKERS, _SCREEN_LABEL
    from test_shell_library import lib_run
    assert "audits-library" in _SCREEN_LABEL
    assert "audits-library" in _KICKERS
    assert "audits-library" in _GLOSSARY
    # _glossary_panel does a bare _GLOSSARY[screen] lookup (shell.py) -- a
    # missing key is a hard KeyError; this build would raise if the entry
    # above weren't real.
    html = build_shell([lib_run("run-x")], None, [], [])
    assert "What these words mean" in html


def test_audits_library_has_no_emoji_only_sprite_glyphs():
    from test_shell_library import lib_run
    html = build_shell([lib_run("run-x")], None, [], [])
    start = html.index('data-screen="audits-library"')
    body = html[start:html.index("</section>", start)]
    for ch in body:
        assert not (0x1F300 <= ord(ch) <= 0x1FAFF), f"emoji-range char {ch!r}"
        assert not (0x2600 <= ord(ch) <= 0x27BF), f"emoji/dingbat {ch!r}"
    assert body.count("<use href=") > 0


def test_a_nav_tile_is_never_rendered_inside_a_block():
    """A nav tile is never rendered inside a block, enforced mechanically.

    A Block is CONTENT: beamable, collapsible, removable by a viewer. A
    nav tile is NAVIGATION and must never inherit those affordances -
    links that can be collapsed away are links that can be lost. A rule
    written only in docstrings is enforced by none of them, which is
    exactly the failure mode this test closes: prose that
    describes a constraint does not enforce it.
    """
    tree = parse_tree(build_shell([run_fixture()], None, [], []))

    bad = []

    def walk(node, inside_block):
        attrs = getattr(node, "attrs", None) or {}
        here = inside_block or ("cp-panel" in (attrs.get("class") or "").split())
        if attrs.get("data-ui-kind") and inside_block:
            bad.append((attrs.get("data-ui-kind"), attrs.get("data-goto") or "?"))
        for kid in getattr(node, "kids", []) or []:
            walk(kid, here)

    for sec in _find_all(tree, "section", attr="data-screen"):
        walk(sec, False)

    assert not bad, (
        "navigation rendered inside a Block, where a viewer can collapse or "
        "remove it:\n" + "\n".join(f"  data-ui-kind={k!r} {n}" for k, n in bad))


# ===========================================================================
# Main stylesheet looks that keep a piece usable at any width and in every
# state. Each pin reads the rules of one selector (comments dropped, selector
# lists split, bodies flattened) and asks for the look, never for the exact
# declaration text, so the values may change while the look holds.
# ===========================================================================

def _bodies(selector):
    """The flattened bodies of every rule whose selector list holds exactly `selector`.

    @param selector: one selector, written with single spaces (str)
    @return: the bodies in sheet order, rules inside an at-rule included (list[str])
    """
    from test_shell_theme import _rules
    return [body for selectors, body in _rules(_SHELL_CSS) if selector in selectors]


def test_the_map_frame_never_cuts_its_content_off_sideways():
    # a pane wider than a narrow window runs on past the right edge and the
    # page scrolls to it; a frame that clips or scrolls sideways hides the
    # pane's far controls and can slide the rail and search bar out of reach
    bodies = _bodies(".cp-next-shell")
    assert bodies, "no rule for the map frame"
    for body in bodies:
        assert not re.search(r"overflow(-x)?:(hidden|clip|auto|scroll)", body), body


def _rules_in_context(css):
    """Every innermost rule of a stylesheet with the at-rules around it.

    @param css: stylesheet text (str)
    @return: one (enclosing at-rule preludes joined by a space, "" at the top
        level; selectors, whitespace-normalised; flattened body) triple per
        rule, in sheet order (list[tuple[str, list[str], str]])
    """
    from test_shell_theme import _flat
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    # each opening brace pushes the text before it; a closing brace pops it,
    # and a popped prelude that is not an at-rule closes a rule whose body is
    # the text just before that brace
    stack, rules = [], []
    for text, brace in re.findall(r"([^{}]*)([{}])", css):
        if brace == "{":
            stack.append(" ".join(text.split()))
            continue
        prelude = stack.pop() if stack else ""
        if prelude and not prelude.startswith("@"):
            rules.append((" ".join(stack),
                          [" ".join(selector.split()) for selector in prelude.split(",")],
                          _flat(text)))
    return rules


def test_a_bare_table_scrolls_sideways_only_in_a_narrow_window():
    # an unscoped table rule reaches the tables the map pane draws; in a
    # narrow window their columns keep their natural width and the table
    # scrolls as a block, instead of shrinking letter by letter to the pane,
    # while in a wide window the same tables fill their card edge to edge
    def scrolls(body):
        return "display:block" in body and "overflow-x:auto" in body

    bare = [(at, body) for at, selectors, body in _rules_in_context(_SHELL_CSS)
            if "table" in selectors]
    assert any(re.search(r"@media\b.*max-width:\s*760px", at) and scrolls(body)
               for at, body in bare), "no narrow-window rule for a bare table"
    assert not any(at == "" and ("display:block" in body or "overflow-x:auto" in body)
                   for at, body in bare), "a bare table scrolls sideways at every width"


def test_the_accept_all_row_wraps_and_its_note_keeps_a_minimum_width():
    assert any("flex-wrap:wrap" in body for body in _bodies(".acceptall"))
    # a note squeezed beside the button reads one word per line; a floor on
    # its width moves it under the button instead
    assert any(re.search(r"min-width:\d|flex:[^;]*\d+px", body)
               for body in _bodies(".acceptall__note"))


def test_the_succession_chip_has_a_rule_of_its_own():
    # without it the chip beside a finding's status pill reads as plain text
    assert _bodies(".finding .succ")


def test_the_cross_link_has_a_hover_look():
    assert _bodies(".crosslink:hover")


def test_the_floating_panels_are_limited_in_height_and_scroll_inside():
    for selector in (".cp-panelbar", ".cp-chatpanel"):
        bodies = _bodies(selector)
        assert any("max-height:" in body for body in bodies), selector
        assert any(re.search(r"overflow(-y)?:(auto|scroll)", body)
                   for body in bodies), selector


def test_a_disabled_primary_md_button_takes_no_hover_look():
    # the disabled look must win while the pointer rests on the button:
    # either a rule names the disabled state with :hover, or the disabled
    # rule comes after every hover rule that does not exclude the state
    from test_shell_theme import _rules
    hover_at, disabled_at, disabled_hover = [], [], False
    for index, (selectors, _body) in enumerate(_rules(_SHELL_CSS)):
        for selector in selectors:
            if not re.search(r"\.mds-btn(--primary)?(?![\w-])", selector):
                continue
            excluded = re.search(r":not\((:disabled|\[disabled\])\)|:enabled", selector)
            disabled = re.search(r"(?<!:not\():disabled|(?<!:not\()\[disabled\]", selector)
            if disabled and ".mds-btn--primary" in selector:
                disabled_at.append(index)
                disabled_hover = disabled_hover or ":hover" in selector
            elif ":hover" in selector and not excluded:
                hover_at.append(index)
    assert disabled_at, "no rule for the disabled primary button"
    assert disabled_hover or max(disabled_at) > max(hover_at, default=-1)


def test_the_decided_by_field_never_grows_wider_than_its_card():
    bodies = _bodies(".decidedby input")
    assert bodies
    for body in bodies:
        if re.search(r"(?<![\w-])width:\d+px", body):
            assert "max-width:100%" in body, body
        assert not re.search(r"min-width:\d+px", body), body


def test_the_prompt_copy_box_and_the_library_reader_wrap_long_lines():
    for selector in (".cp-prompt", ".mds-panel__text"):
        assert any(re.search(r"white-space:pre-(wrap|line)", body)
                   for body in _bodies(selector)), selector


def test_the_delegation_rows_count_stands_on_one_line():
    from test_shell_theme import _rules
    assert any("white-space:nowrap" in body
               for selectors, body in _rules(_SHELL_CSS)
               for selector in selectors
               if re.search(r"\.dlg-row\b.*\.count\b", selector))
