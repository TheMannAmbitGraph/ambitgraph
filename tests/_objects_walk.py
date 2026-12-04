"""tests/_objects_walk.py -- the shared floating-text walk,
_AncestorWalker, so every product page shares ONE
definition of "no text outside an object".

Pure: stdlib only (html.parser). No I/O beyond feeding strings already in
memory.
"""
from html.parser import HTMLParser

# The class/attribute tokens that count as "inside an object" for the
# text-outside-objects walk. Among them: "tree-row" (a compact glance/
# search/unlinked row is itself an object root even outside a block) and
# "cl-chips" (the bare busiest-tables chip strip).
# "amg-solo-note" (objects.solo_note) -- a note paragraph that stands
# alone on the page rather than inside a panel body.
# "amg-embed-graph" (graph.render_graph_embed_fragment)
# -- the embed fragment's own root, wrapping the canvas and its pinned-
# edge story panel with no panel/hero above them at all (an embed
# fragment carries the canvas and its own interaction only, with no
# chrome to wrap it in). "amg-embed-overview"
# (graph.render_overview_embed_fragment) -- the SAME embed contract's
# second fragment, wrapping the islands canvas and its own composition-
# cap disclosure note with no block/hero above them either.
# "amg-embed-library" (library.render_library_embed_fragment)
# -- the third fragment, wrapping the Library home's own content (fam
# tiles, glance, tables, tree rows) with no hero/block above it either.
OBJECT_ANCESTOR_TOKENS = frozenset((
    "amg-hero", "data-hide-block", "data-ui-kind", "amg-navtiles",
    "amg-stat-grid", "glance", "fam-tiles", "tree-row", "cl-chips",
    "amg-solo-note", "amg-embed-graph", "amg-embed-overview", "amg-embed-library",
))
OBJECT_TAG_ALLOW = frozenset(("title", "style", "script"))


class _AncestorWalker(HTMLParser):
    VOID = frozenset(("br", "hr", "img", "input", "meta", "link", "use", "circle",
                      "path", "rect", "ellipse"))

    def __init__(self):
        super().__init__()
        self.stack = []
        self.offenders = []
        self.ids = set()
        self.block_keys = []

    def handle_starttag(self, tag, attrs):
        attrd = dict(attrs)
        tokens = set()
        for cls in (attrd.get("class") or "").split():
            tokens.add(cls)
        for k in attrd:
            tokens.add(k)
        if attrd.get("id"):
            self.ids.add(attrd["id"])
        if attrd.get("data-block-key"):
            self.block_keys.append(attrd["data-block-key"])
        self.stack.append((tag, tokens))
        if tag in self.VOID:
            self.stack.pop()

    def handle_startendtag(self, tag, attrs):
        pass

    def handle_endtag(self, tag):
        if self.stack and self.stack[-1][0] == tag:
            self.stack.pop()

    def handle_data(self, data):
        if not data.strip():
            return
        for tag, _tokens in self.stack:
            if tag in OBJECT_TAG_ALLOW:
                return
        for _tag, tokens in self.stack:
            if tokens & OBJECT_ANCESTOR_TOKENS:
                return
        self.offenders.append((list(self.stack), data.strip()[:40]))


def walk(html):
    """-> the fed _AncestorWalker, so a caller can read .offenders / .ids /
    .block_keys from one parse."""
    w = _AncestorWalker()
    w.feed(html)
    return w


def floating_text(html):
    """Every non-whitespace text run whose nearest ancestor chain reaches
    <body> without passing through an object root: a data-amg-object
    element, a .fam-tile, a .tree-row, a .cl-chips, a .fam-tiles, or a
    <details class="amgb-block"> (data-hide-block) body."""
    w = walk(html)
    return [text for _stack, text in w.offenders]


def block_keys(html):
    """data-block-key values, in document order."""
    return list(walk(html).block_keys)


_HREF_RE_TAGS = frozenset(("a", "link"))


class _HrefWalker(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs = []

    def handle_starttag(self, tag, attrs):
        attrd = dict(attrs)
        for key in ("href", "data-href", "action"):
            if attrd.get(key):
                self.hrefs.append(attrd[key])

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)


def hrefs(html):
    """Every href=, data-href= and action= value, in document order."""
    w = _HrefWalker()
    w.feed(html)
    return list(w.hrefs)


class _ClassWalker(HTMLParser):
    def __init__(self):
        super().__init__()
        self.classes = set()

    def handle_starttag(self, tag, attrs):
        attrd = dict(attrs)
        for cls in (attrd.get("class") or "").split():
            self.classes.add(cls)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)


def classes(html):
    """Every class token in the document, as a set."""
    w = _ClassWalker()
    w.feed(html)
    return w.classes


# ---------------------------------------------------------------------------
# text_nodes -- a rule against absolute paths is about what a
# READER SEES, and an href is not a text node -- a vscode:// link puts
# the repo root in an attribute on purpose. This walk collects every
# non-whitespace text run OUTSIDE <style>, <script> and <title>, so a test
# can assert the absolute root never appears there while still allowing it
# inside the one href it belongs in.
# ---------------------------------------------------------------------------


class _TextNodeWalker(HTMLParser):
    SKIP_TAGS = frozenset(("style", "script", "title"))

    # The flush set for join=" " mode -- a
    # block-level close (or an anchor close, which nests inline text like
    # ``<a>foo <b>0</b> units</a>``) ends one joined text node.
    BLOCK_FLUSH_TAGS = frozenset(("p", "li", "td", "th", "summary", "h1", "h2",
                                  "h3", "h4", "h5", "h6", "div", "a"))

    def __init__(self, skip_code=False, join=None):
        super().__init__()
        self.skip_tags = set(self.SKIP_TAGS)
        if skip_code:
            self.skip_tags.add("code")
        self.join = join
        self.skip_depth = 0
        self.texts = []
        self._buf = []

    def handle_starttag(self, tag, attrs):
        if tag in self.skip_tags:
            self.skip_depth += 1

    def handle_startendtag(self, tag, attrs):
        pass

    def _flush(self):
        if not self._buf:
            return
        joined = self.join.join(self._buf).strip()
        self._buf = []
        if joined:
            self.texts.append(joined)

    def handle_endtag(self, tag):
        if tag in self.skip_tags and self.skip_depth > 0:
            self.skip_depth -= 1
        if self.join is not None and tag in self.BLOCK_FLUSH_TAGS:
            self._flush()

    def handle_data(self, data):
        if self.skip_depth:
            return
        if not data.strip():
            return
        if self.join is None:
            self.texts.append(data.strip())
        else:
            self._buf.append(data.strip())

    def close(self):
        super().close()
        if self.join is not None:
            self._flush()


def text_nodes(html, skip_code=False, join=None):
    """Every non-whitespace text run outside <style>/<script>/<title> (and
    outside <code> too when skip_code=True). By default each text run is
    its own entry. `join=" "`
    instead emits ONE entry per block-level
    element (p/li/td/th/summary/h1..h6/div/a), its inline children joined
    by `join` -- so ``<p>Read <b>0</b> units</p>`` yields one node ``"Read
    0 units"`` rather than three separate runs a naive per-run scan would
    miss the noun pattern across."""
    w = _TextNodeWalker(skip_code=skip_code, join=join)
    w.feed(html)
    w.close()
    return w.texts
