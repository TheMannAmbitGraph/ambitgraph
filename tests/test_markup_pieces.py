"""The markup of the small page pieces, read as a browser reads it.

Each test parses a piece into its sequence of parse events -- a start tag with its set of attributes, an end tag,
a run of text -- and compares that sequence. The order of attributes inside a tag and the white space between tags
never reach the comparison; every element, attribute, attribute value and visible text does.
"""
from html.parser import HTMLParser

from ambitgraph import shell

# the elements whose content the parser hands over as one raw run of text
RAW_TEXT_TAGS = ("style", "script")


class _EventParser(HTMLParser):
    """Collects the parse events of one piece of markup."""

    def __init__(self):
        """Start an empty event list."""
        super().__init__(convert_charrefs=True)
        self.events = []
        self.open_raw = None

    def handle_decl(self, decl):
        """Record a declaration such as the doctype, in lower case.

        @param decl: the declaration's text (str)
        """
        self.events.append(("decl", decl.lower()))

    def handle_starttag(self, tag, attrs):
        """Record a start tag with the set of its attributes.

        @param tag: the tag name (str)
        @param attrs: the (name, value) pairs, value None for a bare attribute (list)
        """
        self.events.append(start(tag, dict(attrs)))
        self.open_raw = tag if tag in RAW_TEXT_TAGS else None

    def handle_endtag(self, tag):
        """Record an end tag.

        @param tag: the tag name (str)
        """
        self.events.append(end(tag))
        self.open_raw = None

    def handle_data(self, data):
        """Record a run of text: raw text whole, other text trimmed, white space alone not at all.

        @param data: the text (str)
        """
        if self.open_raw:
            # a raw run handed over in pieces is one run
            if self.events and self.events[-1][0] == "raw":
                self.events[-1] = ("raw", self.events[-1][1] + data)
            else:
                self.events.append(("raw", data))
        elif data.strip():
            self.events.append(("text", " ".join(data.split())))


def events(markup):
    """Parse markup into its event sequence.

    @param markup: a piece of HTML (str)
    @return: the parse events in document order (list of tuple)
    """
    parser = _EventParser()
    parser.feed(markup)
    parser.close()
    return parser.events


def start(tag, attributes=None):
    """Build the event of a start tag.

    @param tag: the tag name (str)
    @param attributes: attribute name to value, None for a bare attribute (dict)
    @return: the event (tuple)
    """
    return ("start", tag, frozenset((attributes or {}).items()))


def end(tag):
    """Build the event of an end tag.

    @param tag: the tag name (str)
    @return: the event (tuple)
    """
    return ("end", tag)


# ── icons: the symbol, the sprite that holds every symbol, the reference to one ──

LINE_ATTRIBUTES = {"viewbox": "0 0 24 24", "fill": "none", "stroke": "currentColor", "stroke-width": "1.7",
                   "stroke-linecap": "round", "stroke-linejoin": "round"}


def test_a_symbol_wraps_its_drawing_in_the_one_line_convention():
    assert events(shell._symbol("ic-test", "<path d='M1 1h2'/>")) == [
        start("symbol", {"id": "ic-test", **LINE_ATTRIBUTES}),
        start("path", {"d": "M1 1h2"}), end("path"),
        end("symbol"),
    ]


def test_the_sprite_is_a_hidden_svg_holding_one_symbol_per_glyph_in_order():
    sprite = events(shell._sprite())
    assert sprite[:2] == [
        start("svg", {"width": "0", "height": "0", "style": "position:absolute;overflow:hidden",
                      "aria-hidden": "true"}),
        start("defs"),
    ]
    assert sprite[-2:] == [end("defs"), end("svg")]
    # the middle is each glyph's own symbol, in the glyph table's order
    expected = [event for token, body in shell.GLYPHS.items() for event in events(shell._symbol(token, body))]
    assert sprite[2:-2] == expected


def test_an_icon_is_a_decorative_svg_that_uses_one_symbol():
    assert events(shell._icon("ic-chat")) == [
        start("svg", {"class": "uic", "viewbox": "0 0 24 24", "aria-hidden": "true", "focusable": "false"}),
        start("use", {"href": "#ic-chat"}), end("use"),
        end("svg"),
    ]


def test_an_icon_token_is_escaped_inside_its_reference():
    icon = events(shell._icon('a"b<c'))
    assert icon[1] == start("use", {"href": '#a"b<c'})


# ── the documents panel: the pivot bar, the two views, a card's editor actions ──

def _md_asset(name="AGENTS.md"):
    """Build one editable document asset classified onto both axes.

    @param name: the document's display name, which keys its controls (str)
    @return: the asset (dict)
    """
    return {"name": name, "kind": "md", "owner": "o", "may_edit": "o", "mtype": "practices canon",
            "binds": "organizational", "control": "o", "path": name, "sha1": "x", "editable": True,
            "text": "hello"}


PERSON_VIEW = start("div", {"class": "mds-view", "data-mds-view": "person"})
TYPE_VIEW = start("div", {"class": "mds-view", "data-mds-view": "type", "hidden": None})


def test_the_pivot_bar_offers_the_person_pivot_pressed_and_the_type_pivot_released():
    body = events(shell._mds_body([_md_asset()]))
    bar = body.index(start("div", {"class": "mds-pivotbar"}))
    assert body[bar:bar + 9] == [
        start("div", {"class": "mds-pivotbar"}),
        start("button", {"type": "button", "class": "mds-pivot-btn active", "aria-pressed": "true",
                         "data-mds-pivot": "person"}),
        ("text", "by person"), end("button"),
        start("button", {"type": "button", "class": "mds-pivot-btn", "aria-pressed": "false",
                         "data-mds-pivot": "type"}),
        ("text", "by type"), end("button"),
        end("div"),
        PERSON_VIEW,
    ]


def test_the_two_views_follow_the_pivot_bar_with_the_type_view_hidden():
    body = events(shell._mds_body([_md_asset("A.md"), _md_asset("B.md")]))
    person, typed = body.index(PERSON_VIEW), body.index(TYPE_VIEW)
    assert person < typed
    # the type view closes the panel body, and the person view closes just before it opens
    assert body[typed - 1] == end("div") and body[-1] == end("div")
    cards = [event for event in body if event[0] == "start" and ("class", "asset") in event[2]]
    # every card is drawn once in each view
    assert len(cards) == 4
    assert len([event for event in body[person:typed] if event in cards]) == 2


def test_an_editable_card_offers_save_and_undo_each_naming_its_card():
    card = events(shell._mds_card(_md_asset()))
    row = card.index(start("div", {"class": "mds-editor__row"}))
    assert card[row + 1:row + 7] == [
        start("button", {"type": "button", "class": "mds-btn mds-btn--primary", "data-mds-save": "AGENTS.md"}),
        ("text", "Save to this browser"), end("button"),
        start("button", {"type": "button", "class": "mds-btn", "data-mds-undo": "AGENTS.md"}),
        ("text", "Undo edit"), end("button"),
    ]


# ── the two floating buttons and the panels they open ─────────────────────────

def test_the_floating_buttons_each_name_and_control_the_panel_they_open():
    fabs = events(shell._fabs())
    chat_icon, hammer_icon = events(shell._icon("ic-chat")), events(shell._icon("ic-hammer"))
    assert fabs[:len(chat_icon) + 2] == [
        start("button", {"class": "cp-fab cp-fab-chat", "id": "cp-fab-chat", "type": "button",
                         "title": "Ask your assistant", "aria-expanded": "false", "aria-controls": "cp-chatpanel",
                         "aria-label": "Ask your assistant"}),
        *chat_icon,
        end("button"),
    ]
    rest = fabs[len(chat_icon) + 2:]
    assert rest[:len(hammer_icon) + 5] == [
        start("button", {"class": "cp-fab cp-fab-panels", "id": "cp-fab-panels", "type": "button",
                         "title": "Blocks on this screen", "aria-expanded": "false", "aria-controls": "cp-panelbar",
                         "aria-label": "Blocks on this screen"}),
        *hammer_icon,
        start("span", {"class": "cp-fab-badge", "id": "cp-fab-badge", "hidden": None}), ("text", "0"), end("span"),
        end("button"),
    ]


def test_the_floating_buttons_are_followed_by_the_two_hidden_panels():
    fabs = events(shell._fabs())
    panels = fabs[fabs.index(start("div", {"class": "cp-panelbar", "id": "cp-panelbar", "hidden": None})):]
    assert panels == [
        start("div", {"class": "cp-panelbar", "id": "cp-panelbar", "hidden": None}),
        start("div", {"class": "cp-panelbar__hd"}),
        start("span"), ("text", "Blocks on this screen"), end("span"),
        start("button", {"class": "cp-panelbar__showall", "id": "cp-panelbar-showall", "type": "button"}),
        ("text", "Show all"), end("button"),
        end("div"),
        start("div", {"class": "cp-panelbar__rows", "id": "cp-panelbar-rows"}), end("div"),
        end("div"),
        start("div", {"class": "cp-chatpanel", "id": "cp-chatpanel", "hidden": None}),
        start("div", {"class": "cp-chatpanel__hd"}), ("text", "Ask your assistant"), end("div"),
        start("p", {"class": "cp-chatpanel__honest"}),
        ("text", "This page has no model inside — nothing leaves this file. It writes a prompt carrying what is "
                 "on screen; paste it to your assistant."),
        end("p"),
        start("textarea", {"class": "cp-chat__q", "id": "cp-chat-q", "placeholder": "Your question…"}),
        end("textarea"),
        start("textarea", {"class": "cp-chat__preview", "id": "cp-chat-preview", "readonly": None}),
        end("textarea"),
        start("button", {"class": "cp-chat__copy", "id": "cp-chat-copy", "type": "button"}),
        ("text", "Copy prompt for your assistant"), end("button"),
        end("div"),
    ]


# ── the opening of each page: doctype, root, head, through the opening body tag ──

WIDE_VIEWPORT = "width=device-width, initial-scale=1"


def opening(page):
    """Return a page's parse events from its doctype through its opening body tag.

    @param page: a whole page (str)
    @return: the events of its opening (list of tuple)
    """
    found = events(page)
    return found[:found.index(start("body")) + 1]


def expected_opening(title, css, root=None, viewport=WIDE_VIEWPORT, extra=()):
    """Build the events a page opening is expected to parse into.

    @param title: the title text (str)
    @param css: the stylesheet text (str)
    @param root: the root element's attributes (dict)
    @param viewport: the viewport meta tag's content (str)
    @param extra: further head events between the viewport and the title (tuple)
    @return: the events (list of tuple)
    """
    return [
        ("decl", "doctype html"),
        start("html", {"lang": "en"} if root is None else root),
        start("head"),
        start("meta", {"charset": "utf-8"}),
        start("meta", {"name": "viewport", "content": viewport}),
        *extra,
        start("title"), ("text", title), end("title"),
        start("style"), ("raw", css), end("style"),
        end("head"),
        start("body"),
    ]


def _merge_report(cluster_id="dup7"):
    """Build the literal lane's merge report for a cluster with no copies listed.

    @param cluster_id: the cluster's id (str)
    @return: the page (str)
    """
    from ambitgraph import merge
    cluster = {"id": cluster_id, "size": 2, "mean_similarity": 1.0}
    plan = {"shared_module": "pkg/shared.py", "members": []}
    return merge.build_merge_report(cluster, plan, {}, [], "", ratified=True)


def _parameterized_report(cluster_id="dup7"):
    """Build the parameterized lane's report for a cluster with no sites listed.

    @param cluster_id: the cluster's id (str)
    @return: the page (str)
    """
    from ambitgraph import parameterize
    plan = {"parameters": [], "members": [], "shared_module": "pkg/shared.py",
            "proposal_sha256": "0" * 64, "dropped": []}
    return parameterize.build_parameterized_report({"id": cluster_id}, plan, {"proof_counts": {}}, [], "",
                                                   {"decided_by": "reviewer"})


def test_the_cockpit_opens_with_its_head_and_its_stylesheet():
    page = shell.build_shell([], None, [], [])
    assert opening(page) == expected_opening("AmbitGraph", shell._SHELL_CSS)


def test_a_portal_that_asks_for_a_refresh_puts_the_refresh_between_the_viewport_and_the_title():
    from ambitgraph import portal
    config = portal.PortalConfig(v=1, title="Home", sub=None, refresh_seconds=300)
    page = shell.build_shell([], None, [], [], portal=config)
    refresh = start("meta", {"http-equiv": "refresh", "content": "300"})
    assert opening(page) == expected_opening("AmbitGraph Home", shell._SHELL_CSS, extra=(refresh,))


def test_the_merge_report_opens_with_its_head_and_its_escaped_title():
    from ambitgraph import merge
    assert opening(_merge_report()) == expected_opening("AmbitGraph — safe merge dup7", merge._REPORT_CSS)
    assert opening(_merge_report("<b>"))[6] == ("text", "AmbitGraph — safe merge <b>")


def test_the_parameterized_report_opens_with_its_head_and_its_escaped_title():
    from ambitgraph import merge
    assert opening(_parameterized_report()) == expected_opening(
        "AmbitGraph — parameterized consolidation dup7", merge._REPORT_CSS)
    assert opening(_parameterized_report("<b>"))[6] == ("text", "AmbitGraph — parameterized consolidation <b>")


def test_the_standalone_page_opens_with_no_language_and_its_narrow_viewport(tmp_path):
    from ambitgraph import design_tokens
    from ambitgraph.omniscient_next import embed_css
    from ambitgraph.omniscient_next import standalone
    css = (design_tokens.css_root(design_tokens.DARK) + "\n" + design_tokens.css_light_override() + "\n"
           + shell.THEME_SWITCH_CSS + standalone._PAGE_CSS + embed_css())
    page = standalone.standalone_page(str(tmp_path / "nowhere"), title="a <preview> & more")
    assert opening(page) == expected_opening("a <preview> & more", css, root={},
                                             viewport="width=device-width,initial-scale=1")
    # the theme boot runs first in the body, before anything paints
    after = events(page)[len(opening(page)):]
    assert after[:3] == [start("script"), ("raw", shell.THEME_BOOT_JS), end("script")]
