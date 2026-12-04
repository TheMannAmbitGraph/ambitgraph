"""tests/_render_law.py -- THE ONE SHARED HELPER
for the render law -- eleven rules every rendered page of this product
obeys, named a..k in the order of `RULES`. Pure: `re`, `urllib.parse.unquote`, and
`_objects_walk` only. No pytest, no filesystem, no clock -- so this module
can run as a plain script over real served/exported pages with no test
harness at all.

Each rule is defined here once and shared: the test modules that apply
it keep their own test names and fixtures and call into this module.
"""
import re

from _objects_walk import classes, floating_text, hrefs, text_nodes

RULES = ("objects", "emoji", "weight", "gold", "zero", "paths", "jsp",
         "vocab", "singletons", "links", "bytes")        # a..k, the order of the sections below


# ---------------------------------------------------------------------------
# (a) the objects walk
# ---------------------------------------------------------------------------


def rule_objects(html):
    return ["floating text: " + t for t in floating_text(html)]


# ---------------------------------------------------------------------------
# (b) emoji
# ---------------------------------------------------------------------------

EMOJI_ALLOW = frozenset(("✕", "✗"))          # block-collapse "X", negative-law "cross"
EMOJI_RANGES = ((0x1F000, 0x1FAFF), (0x2600, 0x27BF))


def rule_emoji(html):
    bad = []
    for ch in html:
        if ch in EMOJI_ALLOW:
            continue
        cp = ord(ch)
        for lo, hi in EMOJI_RANGES:
            if lo <= cp <= hi:
                bad.append("U+%04X" % cp)
                break
    return sorted(set(bad))


# ---------------------------------------------------------------------------
# (c) weight
# ---------------------------------------------------------------------------

_WEIGHT_RE = re.compile(r"font-weight\s*:\s*(?:[6-9]00|bold|bolder)", re.I)
_FONT_RE = re.compile(r"font\s*:\s*(?:[6-9]00|bold|bolder)\b", re.I)
_STYLE_ATTR = re.compile(r'style="([^"]*)"')
_STYLE_TAG = re.compile(r"<style>(.*?)</style>", re.S)


def rule_weight(html):
    bad = []
    for chunk in _STYLE_ATTR.findall(html) + _STYLE_TAG.findall(html):
        for rx in (_WEIGHT_RE, _FONT_RE):
            m = rx.search(chunk)
            if m:
                bad.append(m.group(0))
    return bad


# ---------------------------------------------------------------------------
# (d) gold hex
# ---------------------------------------------------------------------------

GOLD_HEXES = ("#c8a951", "#f5b301", "#826820", "#9c5f06", "#ffd34d", "#a16207", "#fbbf24")


def rule_gold(html):
    low = html.lower()
    return [h for h in GOLD_HEXES if h in low]


# ---------------------------------------------------------------------------
# (e) zero
# ---------------------------------------------------------------------------

ZERO_NOUNS = ("units", "functions", "tables", "edges", "files", "neighbours",
              "references", "routes")
_ZERO_PATTERNS = (
    r"·\s0\b",                                          # "· 0" before any word end, not only "· 0<"
    r"\b0\s(?:" + "|".join(ZERO_NOUNS) + r")\b",              # a zero count of a counted noun
    r"\(0\)",
    r"\br0\b", r"\bw0\b",                                    # table-chip op clauses
    r"\b0\sfn\b",                                             # the glance fn chip
)


def rule_zero(html):
    bad = []
    for t in text_nodes(html, skip_code=True, join=" "):
        for pat in _ZERO_PATTERNS:
            if re.search(pat, t):
                bad.append(pat + " :: " + t[:60])
    return bad


# ---------------------------------------------------------------------------
# (f) absolute / temp paths
# ---------------------------------------------------------------------------

PATH_PATTERNS = (r"[A-Za-z]:\\", r"/Users/", r"AppData", r"/tmp\b", r"Temp\\",
                 r"<transcriptDir>")


def rule_paths(html):
    bad = []
    for t in text_nodes(html, skip_code=False, join=" "):     # <code> INCLUDED
        for pat in PATH_PATTERNS:
            if re.search(pat, t):
                bad.append(pat + " :: " + t[:60])
    return bad


# ---------------------------------------------------------------------------
# (g) JSP / Java / web.xml on a run with none
# ---------------------------------------------------------------------------

JSP_LANGS = frozenset(("jsp", "jspf", "java"))
JSP_PATTERNS = (r"\bJSP\b", r"\bJava\b", r"\bweb\.xml\b")


def _jsp_engine_disclosure_allow():
    """Two of the engine's own STATIC, ALWAYS-PRESENT disclosure sentences
    legitimately name "JSP/Java" on every repo regardless of language mix
    -- they describe how the "calls" edge kind is resolved in general, not
    a claim about this run's content (`registry.CALL_BLIND_MATCH`, the
    graph/unit blind-call note; and
    `registry.EDGE_KINDS["calls"]["epistemic"]`, the calls-lane legend
    text). The same class of exception as `cov.bounds`'s lowercase-jsp
    extension allowlist -- an honest statement of what the engine CAN read, not a
    claim about what THIS run read. Lazily imported so this module stays
    importable with no `ambit_map` on sys.path in a bare-script context."""
    try:
        from ambit_map import registry as reg
    except ImportError:
        return ()
    allow = [reg.CALL_BLIND_MATCH]
    epi = reg.EDGE_KINDS.get("calls", {}).get("epistemic", "")
    if epi:
        allow.append(epi)
    return tuple(a for a in allow if a)


def rule_jsp(html, model):
    """Only an allowed disclosure substring itself is removed from a joined
    text node before the pattern check runs, never the whole node -- so a
    genuine bad JSP/Java claim sitting in the SAME joined paragraph as the
    engine's own disclosure sentence is still caught by the check on the
    rest of the node. The allowlist stays narrow and named: it
    covers exactly the engine's own two static, always-present capability
    sentences (see `_jsp_engine_disclosure_allow`'s docstring for why they
    are not a claim about THIS run), never a blanket exemption."""
    if model is None:
        return []
    units = getattr(model, "units", None) or {}
    if any(getattr(u, "lang", "") in JSP_LANGS for u in units.values()):
        return []                        # the run HAS jsp/java -- the words are true
    allow = _jsp_engine_disclosure_allow()
    bad = []
    for t in text_nodes(html, skip_code=True, join=" "):
        remainder = t
        for a in allow:
            remainder = remainder.replace(a, " ")
        for pat in JSP_PATTERNS:
            if re.search(pat, remainder):
                bad.append(pat + " :: " + t[:60])
    return bad


# ---------------------------------------------------------------------------
# (h) declared class vocabulary — the product's own list only, a caller's foreign list never
# ---------------------------------------------------------------------------
#
# Asserts the DECLARED vocabulary instead of banning one prefix. A ban such as
# "no `ag-` token anywhere" is a guard INCAPABLE OF FIRING once the product's
# prefix has been renamed (`ag-` to `amg-`): it bans a prefix that no
# longer exists while nothing asserts the one that ships. Inverted coverage —
# the guard that executes cannot fail, and the property that matters is
# unguarded.

# FOREIGN prefixes: an IDENTITY rule, not a style rule. A caller may pass
# `rule_vocab` a list of prefixes that must never ship; this module names
# none, because a list spelled here would publish the very prefixes it
# forbids. Do not fold such a list into the declared set below — that would
# look like a simplification and would delete the half that catches a
# HALF-FINISHED rename: a scrub can rename the BEM root
# (`<foreign>-hero` -> `amg-hero`) and leave its children (`<foreign>-hero__title`,
# `<foreign>-hero__sub`) behind: the foreign prefix then ships on every page while the
# obvious tokens look clean. Matched as PREFIXES, hyphen included, so a bare
# token that happens to share the letters is not foreign.
#
# CASE-INSENSITIVE, and ONLY for the foreign list. `classes()` preserves
# attribute-value case (HTMLParser lowercases tag and attribute NAMES, never
# values), so a class written with an upper-case foreign prefix would
# otherwise be missed. It would still FAIL -- as an undeclared prefix -- but
# the message then reads like a legitimate new prefix awaiting registration,
# and the obvious response to that message is to DECLARE it. A guard that
# misroutes the reader into the wrong fix is worse than a silent one.
#
# The DECLARED set below stays case-SENSITIVE on purpose: this
# codebase is kebab-case, `AMG-Hero` is not a token this product ships, and
# accepting it would widen the vocabulary as a side effect of a bug
# fix. `test_case_insensitivity_did_not_loosen_the_DECLARED_set`
# holds that line.


def _foreign_selector(foreign):
    """The stylesheet pattern for a foreign list: a `.` then any listed
    prefix then a class character, case-insensitive. None for an empty list,
    so a caller with no foreign list matches no selector at all."""
    if not foreign:
        return None
    return re.compile(r"\.(?:%s)[a-z0-9_-]" % "|".join(re.escape(p) for p in foreign), re.I)

# MEASURED, not inherited, at the tree that ships. THREE
# instruments, because no single one is complete and the two obvious ones
# disagree about which tokens exist:
#
#   1. RENDERED HTML — 243 pages from `tests/test_map_export.py`, read with
#      this module's own `classes()`. 102 tokens, 22 prefix families. Primary:
#      it sees render-time construction, and it cannot mistake a JS identifier
#      for a class the way a regex over source does.
#   2. SOURCE literals — contributes no prefix family that (1) missed
#      (union-only prefixes: none). That agreement is what makes the PREFIX
#      half below complete; it is corroboration, not a second opinion.
#   3. `theme.CSS` selectors + dynamic `cls += " token"` concatenation — the
#      only instrument that can see a token this export never exercised. It
#      found the two bare tokens BOTH censuses missed, and it is now enforced
#      mechanically by `test_every_styled_class_in_the_theme_is_DECLARED`, so
#      the next one does not depend on somebody remembering to look.
#
# The two it found: `here` (objects.py `cls += " here"`, styled `.tree-row.here`)
# marks the current node, and `sel` (graph.py `class="cm-edge …{sel}"`, styled
# `.cm-edge.sel`) marks a pinned edge. Neither is ever a literal `class="…"`,
# and neither renders unless something is current or pinned — so a census of
# either source OR one export's output misses both.
#
# `hidden` is deliberately ABSENT: every apparent hit was the `[hidden]`
# ATTRIBUTE or the JS DOM property `kids[i].hidden`, never a class token, so
# declaring it would admit a token nothing emits.
_PROVISIONAL = False

_DECLARED_PREFIXES = (
    "amg-", "amgb-",                      # the product's own object kit
    "cm-", "cl-", "cy-",                  # code map, code library, containment
    "isl-",                               # the Whole map tab's islands renderer
    "tr-", "tree-",                       # taxonomy tree rows
    "b-", "blk-", "chip-", "dict-", "dir-", "f-", "fam-", "g-",
    "glance-", "mini-", "odot-", "sec-", "static-", "tbl-",
)

_DECLARED_BARE = (
    "active", "badge", "chip", "compact", "glance", "here",
    # `lnk` -- the classic hyperlink class
    # (objects.text_link, tree_row's action, the Graph's Library links).
    "lnk",
    "note", "odot", "sel", "uic",
)


def rule_vocab(html, foreign=()):
    """Every class token is DECLARED, and none carries a FOREIGN prefix.

    `foreign` is the caller's list of prefixes that must never ship, hyphen
    included; a token or stylesheet selector carrying one is reported as
    foreign, whatever its case. With no list, such a token still fails as
    undeclared.

    THE DECLARED SET IS EVIDENCE, NOT INHERITANCE. It is MEASURED each time
    it changes — never copied forward, and never off the source alone, which
    under-counts classes that only exist at render time.

    RE-MEASURE WITH ALL THREE INSTRUMENTS (see the set's own comment). One
    export's rendered output is authoritative for what it drew and silent
    about the rest: a token that only appears on a current node or a pinned
    edge is absent from BOTH a source scan and a clean render; `here` and
    `sel` are two such tokens.

    A NEW PREFIX MUST BE DECLARED HERE OR THE BUILD FAILS. That is the whole
    mechanism: a vocabulary rule goes stale when nothing forces the
    vocabulary's own move to be written down. A list nobody must update is a
    list nobody does.

    WHEN THIS RULE FIRES, DECLARE THE TOKEN — NEVER WIDEN THE RULE. A guard
    whose first failure is answered by loosening dies on its first real catch.

    The case that will tempt you, and the one residual hole here: a token that
    is EMITTED, UNSTYLED, and not drawn by the census sits outside BOTH
    instruments — the theme test cannot see it because nothing styles it, and
    the rendered census did not draw it. `here` and `sel` sit in exactly
    that gap and are covered only because they are styled. Such a
    token is inert until the day its page first renders, and on that day this
    rule fails the page, correctly. Declaring it is the whole answer; widening
    a prefix to swallow it forfeits the guard to save one line.
    """
    foreign = tuple(p.lower() for p in foreign)
    bad = []
    for c in sorted(classes(html)):
        if any(c.lower().startswith(p) for p in foreign):
            bad.append("foreign class token " + c
                       + " (a foreign prefix must never ship)")
        elif "-" in c:
            if not any(c.startswith(p) for p in _DECLARED_PREFIXES):
                bad.append("undeclared class prefix in token " + c)
        elif c not in _DECLARED_BARE:
            bad.append("undeclared bare class token " + c)
    selector = _foreign_selector(foreign)
    if selector is not None:
        for chunk in _STYLE_TAG.findall(html):
            for m in sorted(set(selector.findall(chunk))):
                bad.append("foreign selector " + m)
    return bad


# ---------------------------------------------------------------------------
# (i) exactly one sprite, one hero
# ---------------------------------------------------------------------------

SPRITE_MARK = "<svg%s><defs>" % "".join(' %s="%s"' % pair for pair in (("width", "0"),
    ("height", "0"), ("style", "position:absolute;overflow:hidden"), ("aria-hidden", "true")))
# The hero ROOT only (`objects.hero`'s outer <div data-amg-object="hero">) --
# NOT the class-token substring 'class="amg-hero': that substring also
# matches the hero's own CHILD elements (amg-hero__kicker, amg-hero__title,
# amg-hero__sub, amg-hero__situation), which would over-count a single
# hero() call as 4-5 "heroes" (every product page would read
# "hero: 5 (want 1)"). data-amg-object=
# "hero" is emitted exactly once per hero() invocation, on the outer div
# alone, which is what "one hero" actually means.
HERO_MARK = 'data-amg-object="hero"'
# Counted by the data-amg-object="hero" mark, never by the substring
# 'class="amg-hero' (which also matches a hero's own child elements --
# amg-hero__kicker/__title/__sub/__situation -- AND `_crumb_block()`'s bare
# `<div class="amg-hero">` demo ground, which the module's own comment
# states carries "no data-amg-object stamp" precisely because it is NOT a
# hero object). By that mark, `kitdemo.render()` calls `ob.hero()` exactly
# TWICE: the page's own top hero, and `_hero_block()`'s one live specimen.
KIT_HERO_COUNT = 2


def rule_singletons(html, hero_count=1):
    bad = []
    for name, mark, want in (("sprite", SPRITE_MARK, 1),
                              ("hero", HERO_MARK, hero_count)):
        got = html.count(mark)
        if got != want:
            bad.append("%s: %d (want %d)" % (name, got, want))
    return bad


# ---------------------------------------------------------------------------
# (j) every href resolves
# ---------------------------------------------------------------------------


def rule_links(html, model, extra_ok=(), doc_ids=None, file_set=None, depth=0, id_index=None,
                extra_tables=()):
    """`file_set` is None -> SERVED mode (`_rule_links_served`). `file_set`
    is a set[str] of export-relative POSIX paths ->
    STATIC mode: every href must be `#...`, `vscode://...`, or a relative
    path which, joined to the page's own directory (`depth` levels below
    the export root) and normalised, is a member of `file_set`. `doc_ids`
    (this page's own ids) and `id_index` ({relpath: ids} for every file in
    `file_set`) are optional in static mode -- when given, a bare `#id`
    is checked against `doc_ids` and a `path#id` href's fragment is
    checked against the TARGET file's own ids.
    `extra_tables`: table names the caller knows are real
    DOORS beyond `model.tables` -- a table no engine DDL defines but a
    pack's own table_refs still names (dashboard-only). This module
    stays dependency-free (no ambit_map import) by taking the set as plain
    data rather than computing it itself; the empty default adds no
    table."""
    if file_set is not None:
        return _rule_links_static(html, file_set, depth, doc_ids=doc_ids, id_index=id_index)
    return _rule_links_served(html, model, extra_ok, doc_ids, extra_tables)


def _rule_links_served(html, model, extra_ok, doc_ids, extra_tables=()):
    from urllib.parse import unquote
    bad = []
    known_uids = set(model.unit_ids) if model is not None else set()
    known_tables = (set(model.tables) if model is not None else set()) | set(extra_tables)
    for href in hrefs(html):
        if href.startswith("vscode://"):
            continue
        if href.startswith("#"):
            if doc_ids is not None and href[1:] not in doc_ids:
                bad.append(href)
            continue
        if href in ("/library", "/search", "/graph", "/overview", "/"):
            continue
        if href.startswith("/library?f="):
            rest = href[len("/library?f="):]
            key = rest.split("&", 1)[0]
            if unquote(key) not in _fam_keys():
                bad.append(href)
            continue
        if href.startswith("/search?q="):
            continue
        if href.startswith("/unit?u="):
            rest = href[len("/unit?u="):]
            uid = unquote(rest.split("&", 1)[0])
            if uid not in known_uids:
                bad.append(href)
            continue
        if href.startswith("/table?t="):
            rest = href[len("/table?t="):]
            name = unquote(rest.split("&", 1)[0])
            if name not in known_tables:
                bad.append(href)
            continue
        if href.startswith("/graph?u="):
            rest = href[len("/graph?u="):]
            uid = unquote(rest.split("&", 1)[0])
            if uid not in known_uids:
                bad.append(href)
            continue
        if href.startswith("/graph?t="):
            rest = href[len("/graph?t="):]
            name = unquote(rest.split("&", 1)[0])
            if name not in known_tables:
                bad.append(href)
            continue
        if href not in extra_ok:
            bad.append(href)
    return bad


def _fam_keys():
    # a leaf import, kept lazy so this module stays importable without the
    # package on sys.path in a bare script context, where the caller sets
    # sys.path itself before importing.
    from ambitgraph import families as fam
    return fam.KEYS


def _rule_links_static(html, file_set, depth, doc_ids=None, id_index=None):
    """Every href must be `#...`, `vscode://...`, or a RELATIVE path which,
    resolved against the page's own directory (`depth` levels below the
    export root) and posixpath.normpath'd, names a member of `file_set`. A
    `_PLACEHOLDER` segment stands in for the page's own directory name --
    what it is called does not matter, only how many `../` climbs are
    needed to leave it, so a leftover placeholder segment after normpath
    means the href did not climb back to the root (a missing "../").

    The fragment is split off BEFORE normpath, not left attached --
    otherwise `../unit/x.html#sym-y` would be normpath'd as the single
    (nonexistent) path `unit/x.html#sym-y` and reported dead, a false
    positive on every legitimate cross-page anchor. The PATH half is
    resolved against `file_set` and the FRAGMENT half is checked against
    the target file's own ids via `id_index` ({relpath: ids}), when given;
    a bare `#id` is checked against this page's own `doc_ids`, matching
    served mode. Both are optional so a caller with neither still gets
    the file-resolution half of the rule."""
    import posixpath
    from urllib.parse import unquote
    _PLACEHOLDER = "__depth__"
    bad = []
    page_dir = "/".join([_PLACEHOLDER] * depth)
    for href in hrefs(html):
        if href.startswith("vscode://"):
            continue
        if href.startswith("#"):
            frag = href[1:]
            if doc_ids is not None and frag and frag not in doc_ids:
                bad.append(href)
            continue
        if href.startswith("/"):
            bad.append("absolute: " + href)
            continue
        raw = unquote(href)
        path_part, _, frag = raw.partition("#")
        joined = (posixpath.normpath(posixpath.join(page_dir, path_part)) if page_dir
                  else posixpath.normpath(path_part))
        if joined.startswith(_PLACEHOLDER) or joined not in file_set:
            bad.append(href + " -> " + joined)
            continue
        if frag and id_index is not None:
            target_ids = id_index.get(joined)
            if target_ids is None or frag not in target_ids:
                bad.append(href + " -> " + joined + "#" + frag + " (no such id)")
    return bad


def rule_links_assert(out, model_, extra_ok=(), doc_ids=None):
    """The `_link_checker` SIGNATURE, kept as a shim
    (`test_map_library.py` binds its `_link_checker` to this) -- raises
    AssertionError on the first violation instead of returning a list."""
    bad = _rule_links_served(out, model_, extra_ok, doc_ids)
    if bad:
        raise AssertionError(bad[0])


# ---------------------------------------------------------------------------
# (k) page weight
# ---------------------------------------------------------------------------

# Measured: a 300-round clone of the
# real 9-unit map_repo fixture (2,700 units carrying real symbols and real
# cloned include/reference/call/table edges) rendered to 10,273,097 bytes =
# 3,804.85 B/unit, rounded up to the next 100 (3,900) and multiplied by 3 =
# 11,700 -- re-measure, never raise.
PER_UNIT_BYTES_CEILING = 11_700
# MEASURED on this tree: an empty library document is 35,274 B,
# an empty graph document (theme.CSS/theme.JS/objects.sprite() +
# graph.GRAPH_JS) is 38,027 B. 40,000 is the next round number above the
# heavier shell, leaving ~5% of theme growth before a re-measure is owed.
SHELL_CEILING = 40_000
# 'class="isl-node': the islands/whole-map canvas's
# own per-file drawn unit (far dot AND near-layer node share this class,
# both real drawn content). Without it overview.html would ride the
# max(1, drawn=0) floor however many islands it draws, and a page with
# many held islands materialized exceeds that floor's fixed ceiling.
DRAWN_MARKS = ('class="tree-row', '<td class="cl-fn"', 'class="fam-tile"',
               'class="chip', 'class="cm-box', 'class="isl-node')


def drawn(html):
    return sum(html.count(m) for m in DRAWN_MARKS)


def rule_bytes(html):
    n = len(html.encode("utf-8"))
    ceiling = SHELL_CEILING + PER_UNIT_BYTES_CEILING * max(1, drawn(html))
    if n >= ceiling:
        return ["%d B >= ceiling %d (drawn=%d)" % (n, ceiling, drawn(html))]
    return []


# ---------------------------------------------------------------------------
# The composed entry point
# ---------------------------------------------------------------------------

_RULE_FUNCS = {
    "objects": lambda html, **kw: rule_objects(html),
    "emoji": lambda html, **kw: rule_emoji(html),
    "weight": lambda html, **kw: rule_weight(html),
    "gold": lambda html, **kw: rule_gold(html),
    "zero": lambda html, **kw: rule_zero(html),
    "paths": lambda html, **kw: rule_paths(html),
    "jsp": lambda html, model=None, **kw: rule_jsp(html, model),
    "vocab": lambda html, **kw: rule_vocab(html),
    "singletons": lambda html, hero_count=1, **kw: rule_singletons(html, hero_count),
    "links": lambda html, model=None, extra_ok=(), doc_ids=None, file_set=None, depth=0, **kw:
        rule_links(html, model, extra_ok=extra_ok, doc_ids=doc_ids, file_set=file_set, depth=depth),
    "bytes": lambda html, **kw: rule_bytes(html),
}


def check(html, model=None, *, doc_ids=None, extra_ok=(), file_set=None,
          depth=0, hero_count=1, id_index=None, extra_tables=()):
    """-> {rule_name: [violation strings]}. Every list empty == the page
    obeys the render law. NEVER raises on page content; a malformed
    ARGUMENT (a non-str html) raises. `id_index` ({relpath: ids}) is
    static-mode-only -- see `rule_links`.
    `extra_tables`: see `rule_links`'s own docstring."""
    if not isinstance(html, str):
        raise ValueError("check() requires html: str, got " + type(html).__name__)
    return {
        "objects": rule_objects(html),
        "emoji": rule_emoji(html),
        "weight": rule_weight(html),
        "gold": rule_gold(html),
        "zero": rule_zero(html),
        "paths": rule_paths(html),
        "jsp": rule_jsp(html, model),
        "vocab": rule_vocab(html),
        "singletons": rule_singletons(html, hero_count),
        "links": rule_links(html, model, extra_ok=extra_ok, doc_ids=doc_ids,
                             file_set=file_set, depth=depth, id_index=id_index,
                             extra_tables=extra_tables),
        "bytes": rule_bytes(html),
    }


def violations(report):
    """[(rule, violation), ...] -- flat, sorted, for one assert message."""
    out = []
    for rule, items in report.items():
        for item in items:
            out.append((rule, item))
    return sorted(out)
