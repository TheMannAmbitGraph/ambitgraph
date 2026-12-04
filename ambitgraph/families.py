"""ambitgraph/families.py -- the human family taxonomy for the Library home.
A structural, deterministic classification into
nine fixed, human-named families a reader
recognizes on sight (Routes, Pages & Components, Modules, Helpers, Models &
Tables, Scripts, Config, Styles, Tests), never a path key like ``js:(root)``.

Pure: imports NOTHING (not even stdlib) -- a leaf module below `registry`,
so `library.py`, `page.py` and every future caller can import it without a
cycle, and `family_of` is trivially deterministic across hash seeds (no
dict-iteration order is ever consulted for a decision, only for a return
value already built from a sorted walk).
"""

# ---------------------------------------------------------------------------
# 1.1 The nine families -- FIXED order, key . name . letter . light . dark
# ---------------------------------------------------------------------------
# TWO PIGMENT COLUMNS, ONE PER THEME, the same shape the folder palette carries.
# A family keeps ONE identity and wears the column its surface calls for; the
# hue is held across the pair so the green family is green in both.
#
# THE LIGHT COLUMN IS THE AUTHORED ONE for every family but tests; the dark
# column derives from it. Measured rather than assumed: all eight clear the
# 3:1 non-text floor on the light grounds and only four clear it on the dark
# ones, which is what says these were authored for a light surface. The dark
# column holds each hue and raises lightness until each clears both dark
# grounds -- four need no change.
#
# `modules`'S KEY AND DISPLAY NAME DIFFER ON PURPOSE: the key stays "modules"
# while its displayed name is "Logic". The key is what every pin, artifact and
# stored ruling refers to, so the display string can be renamed freely with no
# file moved and no reference broken; the key cannot be renamed without doing
# both, for no reader-visible gain.
#
# `tests`' HUE IS PLACED BY MEASUREMENT against the other eight rather than
# taken from an authored palette. It sits in the widest unused gap --
# 89 degrees between olive and teal, centred at 131 -- and its separation from
# every other family is measured, not eyeballed: dE76 27.2 in the light column
# and 23.1 in the dark, against the tightest pair among the other eight at 20.9 and
# 17.6. It is deliberately dark and unsaturated: it will be the second-largest
# family on a typical map, and a fifth of every picture wearing a shout is a
# picture about its tests.
FAMILIES = (
    ("routes", "Routes", "R", "#0e7490", "#0e7490"),
    ("pages", "Pages & Components", "P", "#6d28d9", "#8246de"),
    ("modules", "Logic", "L", "#4d7c0f", "#4d7c0f"),
    ("helpers", "Helpers", "H", "#b45309", "#b45309"),
    ("tables", "Models & Tables", "T", "#26418f", "#3e62cc"),
    ("scripts", "Scripts", "S", "#a8324f", "#bc3858"),
    ("config", "Config", "C", "#475569", "#5a6b84"),
    ("styles", "Styles", "Y", "#0f766e", "#0f766e"),
    ("tests", "Tests", "E", "#1e4825", "#31773d"),
)

KEYS = tuple(k for k, *_rest in FAMILIES)   # k: a family's key
_BY_KEY = {k: (name, letter, light, dark)   # k: a family's key, as above
           for k, name, letter, light, dark in FAMILIES}
_FALLBACK_PIG = "#475569"

# ---------------------------------------------------------------------------
# 1.2 family_of -- uid decomposition helpers
# ---------------------------------------------------------------------------


def _uid_of(unit):
    """Return a unit's uid, accepting either a real unit or a bare uid string.

    @param unit: a Unit object (read via `.uid`) or a uid string already (Unit or str)
    @return: the uid (str) -- unit.uid when unit carries one, else unit itself
    """
    return unit.uid if hasattr(unit, "uid") else unit


def _base(uid_lower):
    """Return a lowercased uid's final path segment (its filename).

    @param uid_lower: the uid, already lowercased (str)
    @return: the text after the last "/" (str)
    """
    return uid_lower.split("/")[-1]   # the text after the last slash


def _segments(uid_lower):
    """Return a lowercased uid's directory segments, basename excluded.

    @param uid_lower: the uid, already lowercased (str)
    @return: every "/"-separated segment before the basename, in order (list of str)
    """
    # the basename is never a segment (forced by flask/src/flask/views.py: a file
    # named views.py must NOT satisfy the views/ page-directory rule)
    return uid_lower.split("/")[:-1]


def _ext(base):
    """Return a basename's extension.

    @param base: a filename with no directory part (str)
    @return: the text after the last ".", or "" when there is no "." or the
             "." is the filename's first character (str)
    """
    i = base.rfind(".")               # -1: no "." at all; 0: a leading "." (e.g. ".env")
    if i <= 0:
        return ""
    return base[i + 1:]               # text after the last "."


def _stem(base, ext):
    """Return a basename with its extension removed.

    @param base: a filename with no directory part (str)
    @param ext: the extension to strip, no leading "." (empty when base has none) (str)
    @return: base without its trailing ".ext", or base unchanged when ext is empty (str)
    """
    if ext:
        return base[: -(len(ext) + 1)]   # drop the trailing "." plus ext's own length
    return base


_ROUTE_STEMS = frozenset(("route", "routes", "router", "routers", "urls", "middleware"))
_TABLE_SEGMENTS = frozenset(("models", "migrations", "db", "alembic"))
_TABLE_STEMS = frozenset(("model", "models", "schema", "schemas"))
_STYLE_EXTS = frozenset(("css", "scss", "sass", "less", "styl"))
_CONFIG_EXTS = frozenset(("json", "yaml", "yml", "toml", "ini", "cfg", "env"))
_CONFIG_BASES = frozenset(("makefile", "package.json"))
_SCRIPT_EXTS = frozenset(("sh", "bash", "ps1", "bat", "cmd"))
# only generic names: a folder name one code base gives its own scripts
# arrives through that code base's scan config (`script_dirs`), never here
_SCRIPT_SEGMENTS = frozenset(("scripts", "bin", "tools"))
_ROUTE_STRUCT_SEGMENTS = frozenset(("routes", "routers"))
_PAGE_EXTS = frozenset(("tsx", "jsx", "vue", "svelte", "html", "jsp", "astro", "mdx"))
_PAGE_SEGMENTS = frozenset(("pages", "components", "views", "templates", "layouts"))
_PAGE_ANCHOR_EXTS = frozenset(("tsx", "jsx", "vue", "svelte", "astro", "mdx", "html"))
_HELPER_SEGMENTS = frozenset(("utils", "util", "lib", "libs", "helpers", "hooks",
                               "includes", "shared", "common"))
_HELPER_STEMS = frozenset(("utils", "util", "helpers", "helper"))
_TEST_SEGMENTS = frozenset(("tests", "test", "__tests__", "spec", "specs"))
_TEST_BASES = frozenset(("conftest.py",))


def family_of(unit, routes_by_uid=None, script_dirs=()):
    """Return the family key a unit's uid is classified into.
    Logic: applies route, test, filename-convention, tables, styles,
    config, scripts, structural-route, pages and helper rules in that
    fixed cascade, falling back to modules when none match.

    @param unit: a Unit object (its .uid is used) or a bare uid string (Unit or str)
    @param routes_by_uid: route facts from a dialect pack, consulted only by
           rule 1a; every other rule is dialect-independent, so omitting this
           (None or {}) agrees with passing real routes on every unit that
           carries no route fact (dict of uid to route facts, or None)
    @param script_dirs: the scan config's extra scripts-folder names, read by
           rule 5 beside the built-in ones and matched the same way: against
           any directory segment, in any case; a non-string entry is ignored
           (iterable of str)
    @return: a member of KEYS, always; never raises (str)
    """
    uid = _uid_of(unit)
    if not isinstance(uid, str):
        uid = str(uid)
    uid_lower = uid.lower()
    base = _base(uid_lower)
    segs = _segments(uid_lower)        # segs: uid's directory segments (short for "segments")
    ext = _ext(base)                   # ext: base's extension (short for "extension")
    stem = _stem(base, ext)

    # 1a -- a route fact beats every other rule.
    if routes_by_uid and uid in routes_by_uid:
        return "routes"

    # 1b -- a file that exists to CHECK other files is a test, whatever its
    # extension or its directory. This sits second on purpose. A test's
    # identity as a test dominates both: components/Button.test.tsx is a test,
    # not a page. Placed lower it would catch almost nothing, because the page
    # rule takes .tsx, the helper rule takes anything under lib/, and the table
    # rule takes anything under db/ -- each would claim the file first.
    #
    # It sits AFTER the route fact because that fact is a real mount read from
    # a dialect pack, and a test file cannot hold one.
    #
    # The prefix is `test_` WITH its underscore rather than a bare startswith,
    # so contest.py and latest.py are not swept in. `scripts/run-tests.sh` is
    # likewise untouched: it RUNS tests and is not one.
    if (any(s in _TEST_SEGMENTS for s in segs)
            or base in _TEST_BASES
            or stem.startswith("test_") or stem.endswith("_test")
            or stem.endswith(".test") or stem.endswith(".spec")):
        return "tests"

    # 1c -- filename convention, evaluated whether or not any pack fired.
    if stem in _ROUTE_STEMS:
        return "routes"

    # 2 -- tables.
    if (uid_lower.startswith("supabase/migrations/")
            or ext == "sql"
            or base == "schema.prisma"
            or any(s in _TABLE_SEGMENTS for s in segs)   # any directory segment is a table-ish folder
            or ".model." in base
            or stem in _TABLE_STEMS):
        return "tables"

    # 3 -- styles.
    if ext in _STYLE_EXTS:
        return "styles"

    # 4 -- config.
    if (ext in _CONFIG_EXTS
            or base in _CONFIG_BASES
            or base.startswith("dockerfile")
            or (base.startswith("tsconfig") and ext == "json")
            or ".config." in base
            or base.startswith(".env")
            or ext == "lock"
            or (base.startswith("requirements") and ext == "txt")
            or (base.startswith(".") and base.rfind(".") == 0)):
        return "config"

    # 5 -- scripts: a script extension, or a built-in or configured scripts folder.
    if ext in _SCRIPT_EXTS or any(s in _SCRIPT_SEGMENTS for s in segs):
        return "scripts"
    if script_dirs:
        # configured: lowercased like the segments they are compared with; a
        # bare string is one name, never a run of one-letter names
        names = (script_dirs,) if isinstance(script_dirs, str) else script_dirs
        extra = {d.lower() for d in names if isinstance(d, str)}
        if any(s in extra for s in segs):
            return "scripts"

    # 5b -- routes (structural), deliberately AFTER tables/styles/config/scripts.
    if any(s in _ROUTE_STRUCT_SEGMENTS for s in segs):
        return "routes"
    for i in range(len(segs) - 1):
        if segs[i] == "pages" and segs[i + 1] == "api":   # "pages" immediately followed by "api"
            return "routes"

    # 6 -- pages.
    if ext in _PAGE_EXTS or any(s in _PAGE_SEGMENTS for s in segs):
        return "pages"
    if (uid_lower.startswith("app/") or uid_lower.startswith("src/app/")) and ext in _PAGE_ANCHOR_EXTS:
        return "pages"

    # 7 -- helpers.
    if any(s in _HELPER_SEGMENTS for s in segs) or stem in _HELPER_STEMS:
        return "helpers"

    # 8 -- modules.
    return "modules"


# ---------------------------------------------------------------------------
# 1.4 families_in_use
# ---------------------------------------------------------------------------


def families_in_use(units, routes_by_uid=None, script_dirs=()):
    """Return every family that has at least one unit, each with its units.
    Logic: walks units once, bucketing by family_of, then emits the
    non-empty buckets in FAMILIES order with each bucket's units sorted
    by uid.

    @param units: the units to classify, each exposing or being a uid (iterable of Unit or str)
    @param routes_by_uid: forwarded to family_of unchanged (dict of uid to route facts, or None)
    @param script_dirs: forwarded to family_of unchanged (iterable of str)
    @return: (key, units) pairs in FAMILIES order; a family with no units is
             omitted -- deterministic across hash seeds, since every bucket
             is re-sorted before it is returned (tuple of tuple)
    """
    buckets = {}
    for u in units:                       # u: one unit being classified
        key = family_of(u, routes_by_uid, script_dirs)
        buckets.setdefault(key, []).append(u)   # add to this family's bucket, creating it if new
    out = []
    for key, _name, _letter, _light, _dark in FAMILIES:   # walk families in fixed display order
        if key in buckets:
            # sorted by uid, deterministic regardless of bucket insertion order
            out.append((key, tuple(sorted(buckets[key], key=lambda u: _uid_of(u)))))
    return tuple(out)


# ---------------------------------------------------------------------------
# 1.5 wired -- the truth table
# ---------------------------------------------------------------------------

# The families nothing needs to point AT. A unit here with no inbound edge is
# not a loose end -- it is how that kind of file is supposed to look, so it
# reads "live" rather than joining the unlinked review queue.
#
# ⚠ TESTS BELONG HERE AND THE OMISSION IS EXPENSIVE. A test runner DISCOVERS
# test files; production code never imports them, so every test in a repository
# has zero inbound edges by design. This list is a POSITIVE one -- anything
# absent from it falls through to "coming" -- so leaving tests out would
# flag every test file on the map as a possible loose end. That is a fifth
# of a typical picture, every one of them accused of being unreachable code
# while being exactly what it should be.
ENTRY_FAMILIES = frozenset(("routes", "pages", "scripts", "config", "styles",
                            "tables", "tests"))


def _inbound(model, uid):
    """Return how many edges point at this uid, across every inbound kind.

    @param model: the join spine, read for its included_by/referenced_by/called_by maps (MapModel)
    @param uid: the uid to count inbound edges for (str)
    @return: the total inbound edge count across inclusion, reference and call edges (int)
    """
    return (len(model.included_by.get(uid, ()))   # sum of inbound edges: inclusion, reference, call
            + len(model.referenced_by.get(uid, ()))
            + len(model.called_by.get(uid, ())))


def wired(unit, model, family=None, script_dirs=()):
    """Return whether a unit reads as live, coming, or only partially known.
    Logic: model.edges_damaged forces "partial" for every unit; otherwise
    an inbound edge means "live", and so does an entry-point family
    (ENTRY_FAMILIES); anything else is "coming".

    @param unit: a Unit object or a bare uid string (Unit or str)
    @param model: the join spine, read for edges_damaged and the inbound edge maps (MapModel)
    @param family: the caller's already-computed family key -- the same
           bucketing families_in_use produced for this render -- so the
           status drawn beside a unit never disagrees with the family
           chip it sits under; omitted (None), falls back to
           family_of(unit, None, script_dirs), the route-blind answer, for a
           caller with no bucketing of its own (e.g. a bare unit test) (str or None)
    @param script_dirs: the scan config's extra scripts-folder names, read
           only by that fallback, so a configured scripts folder reads as a
           built-in one (iterable of str, or one str)
    @return: "live", "coming", or "partial" -- only "helpers" and "modules"
             can ever be "coming", since every other family is an entry
             point by nature (str)
    """
    if getattr(model, "edges_damaged", False):
        return "partial"
    uid = _uid_of(unit)
    if _inbound(model, uid) > 0:
        return "live"
    # fkey: the family key actually used below (short for "family key")
    fkey = family if family is not None else family_of(unit, None, script_dirs)
    if fkey in ENTRY_FAMILIES:
        return "live"
    return "coming"


# ---------------------------------------------------------------------------
# 1.6 The rest of the API
# ---------------------------------------------------------------------------


def letter(key):
    """Return a family's one-letter glyph.

    @param key: a family key, or an unknown value (str)
    @return: the family's letter, or "?" for a key this table has not heard of (str)
    """
    v = _BY_KEY.get(key)   # v: key's (name, letter, light, dark) tuple, or None
    return v[1] if v else "?"   # the stored letter, or the fallback when unknown


def pigment(key, theme="light"):
    """Return a family's fill color for one theme.
    Logic: looks the family up, then returns the column the theme names,
    falling back to light for an unrecognized theme.

    @param key: a family key, or an unknown value (str)
    @param theme: "light" or "dark"; anything else is treated as light (str)
    @return: the family's fill color for that theme ("#rrggbb"), or
             _FALLBACK_PIG when key is not one of KEYS (str)
    """
    # light is the default on purpose: a caller that names no theme draws the
    # colours authored for a light surface; a dark default would repaint
    # every such page silently
    v = _BY_KEY.get(key)
    if not v:
        return _FALLBACK_PIG
    return v[3] if theme == "dark" else v[2]   # the dark or light color field, by theme


def name(key):
    """Return a family's display name.

    @param key: a family key, or an unknown value (str)
    @return: the family's display name, or the key itself for a key this
             table has not heard of (str)
    """
    v = _BY_KEY.get(key)
    return v[0] if v else key   # the stored display name, or the key itself when unknown


# ---------------------------------------------------------------------------
# 1.7 DEFINITIONS -- one sentence per family, for the reader on its board
# ---------------------------------------------------------------------------

# A SEPARATE TABLE RATHER THAN A SIXTH COLUMN ON `FAMILIES`, so the five-field
# rows and every unpacker of them keep their shape. The completeness this
# costs (a row physically cannot omit a sixth column) is bought back by the
# test that checks these keys against KEYS in BOTH directions.
#
# EVERY SENTENCE IS TRUE ONLY IN CASCADE ORDER, because `family_of` is a
# cascade: the first rule to match wins and later rules never see the unit.
# So a sentence must never claim a signal an EARLIER rule already took --
# "pages are .tsx files" is false the moment a .tsx sits under a tests
# directory. Where that carve-out is the thing a reader would otherwise get
# wrong, the sentence names it rather than leaving a quiet exception.
#
# `modules` IS THE FALLBACK, and its sentence says so instead of naming a
# purpose. Its members share nothing but having matched no earlier rule: a
# changelog, an entry point and a data-access module land there together, so
# any sentence claiming a subject would be false on the first board opened.
DEFINITIONS = {
    "routes": ("Files whose name or folder marks them as a way in — a router, "
               "a URL table, middleware, or anything under a routes folder."),
    "pages": ("What the app draws — components, templates and views, by file "
              "type or by the folder holding them."),
    "modules": ("Everything no other rule claimed. These files share only that "
                "nothing above matched them — a remainder, not a subject."),
    "helpers": ("Shared odds and ends, by a utils, lib or shared folder or by "
                "name. Data models under those same folders are in Models & "
                "Tables."),
    "tables": ("Where the app's data shape lives — migrations, schemas, and "
               "files named or foldered as models."),
    "scripts": ("Things you run rather than import — shell and batch files, and "
                "whatever sits in a scripts, bin or tools folder, or in a "
                "folder the scan config names under script_dirs."),
    "config": ("Settings and manifests rather than code — declaration files, by "
               "extension or by well-known name."),
    "styles": "How the app looks — stylesheets, by file type.",
    "tests": ("Files that exist to check other files. A test's identity beats "
              "its file type, so a test component sits here rather than in "
              "Pages."),
}


def definition(key):
    """Return a family's one-sentence definition.

    @param key: a family key, or an unknown value (str)
    @return: the family's definition, or "" for a key this table has not
             heard of -- so an unknown family still renders its counts
             rather than interrupting the page (str)
    """
    return DEFINITIONS.get(key, "")

_QUOTE_SAFE = frozenset(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_.-~")


def _quote(s):
    """Return a minimal percent-encoded string, with no import.
    Logic: passes each character through unchanged when it is an ASCII letter,
    a digit, or one of "_.-~"; everything else is percent-encoded byte by byte.

    @param s: the text to encode (str)
    @return: the percent-encoded text (str)
    """
    # families.py imports NOTHING, pinned by its own test; every key is
    # `[a-z]+` and needs no encoding, but this is the URL-building sink
    # and the guard costs one small function
    out = []
    for ch in s:                           # ch: one character of s
        if ch in _QUOTE_SAFE:
            out.append(ch)
        else:
            for b in ch.encode("utf-8"):   # b: one UTF-8 byte of ch
                out.append("%{0:02X}".format(b))
    return "".join(out)


def href_family(key):
    """Return the Library page's filter URL for one family.

    @param key: a family key (str)
    @return: a "/library?f=" URL with the key percent-encoded (str)
    """
    return "/library?f=" + _quote(key)
