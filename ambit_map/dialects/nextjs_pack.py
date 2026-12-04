"""ambit_map/dialects/nextjs_pack.py -- the Next.js dialect pack. This pack
reads NO CODE. Next.js routes by FILE LOCATION, so the fact is the file's
own address: a file at pages/**/*.{js,jsx,ts,tsx} or app/**/page.* /
app/**/route.* IS a route, and the URL is derived from where the file sits.
The source text handed to this pack is deliberately never looked at. No file
I/O, no platform code, no network -- the pack is handed uids and returns
facts about them.
"""
from . import contract
from .. import registry as reg

NAME = "nextjs_pack"
VERSION = "1"
# This pack declares no `mounts` (the DialectFacts default, ()) -- Next.js
# has no mount concept at all. It routes by file location, never by a
# runtime `.use(prefix, router)`/`include_router(prefix=...)` call, so
# there is no site for a mount fact to describe, and so no change to
# this pack's VERSION.
BLIND = (reg.NEXTJS_BLIND_ROUTE_GROUPS, reg.NEXTJS_BLIND_CONFIG,
         reg.NEXTJS_BLIND_HANDLERS, reg.NEXTJS_BLIND_LOCAL)
VIA = "file location"
NO_LINE = 0          # this fact has NO line: the file's EXISTENCE is the fact.
_EXT = (".js", ".jsx", ".ts", ".tsx")
_DECL_SUFFIX = ".d.ts"
_ROOTS = ("pages", "app")
_SRC = "src"
_PAGES_SPECIAL = frozenset({"_app", "_document", "_error"})
_API_DIR = "api"
_INDEX = "index"
_APP_PAGE = "page"
_APP_ROUTE = "route"
METHOD_PAGE = "PAGE"
METHOD_ROUTE = "ROUTE"


def detect(probe):
    """Return whether the scanned project declares Next.js as a dependency.

    @param probe: the read-only project probe (Probe)
    @return: True when `next` is an exact dependency name (bool)
    """
    # set membership over lower-cased package.json KEYS, never a substring test, so a package
    # merely named like next ("next-auth", "next-seo") can never satisfy it
    return "next" in contract.probe_js_deps(probe)


def _split_uid(uid):
    """Split a uid into its routing root and the segments under it.
    Logic: drops empty segments, strips a leading `src/`, then keeps the result only
    when the first remaining segment is a routing root.

    @param uid: the scanned project's path-shaped unit id (str)
    @return: (root, rest_segments) as (str, tuple of str), or (None, ()) when the uid
             is not under pages/ or app/
    """
    # a leading src/ is stripped because Next serves src/pages and src/app identically
    # THE SEGMENT CONVENTION EVERY INDEX BELOW USES, stated once here: `parts` is the uid split on
    # "/" with empty segments dropped, so a doubled or trailing slash cannot shift a position;
    # parts[0] is the routing root and parts[-1] is the filename.
    parts = [p for p in uid.split("/") if p]
    # the length test is what makes parts[0] safe at all: a uid with no segments ("/" or "") leaves an
    # empty list, and an unguarded parts[0] raises IndexError on it. The threshold itself changes no
    # output -- >= 1 gives the same answer on every input, since a bare "src" is rejected by the next
    # test either way
    if len(parts) >= 2 and parts[0] == _SRC:
        parts = parts[1:]                  # src/pages/... becomes pages/..., so one derivation serves both
    if len(parts) < 2 or parts[0] not in _ROOTS:
        return None, ()                    # a root that is neither pages/ nor app/ routes nothing here
    return parts[0], tuple(parts[1:])      # the root, then everything under it INCLUDING the filename


def _stem_and_ext(name):
    """Split a filename into its stem and its extension.

    @param name: one path segment, the filename (str)
    @return: (stem, extension) as (str, str) -- e.g. ("[...slug]", ".tsx") -- or
             (None, None) for a dotfile or a name with no extension
    """
    # the LAST dot only, so a dynamic segment's own dots stay part of the stem
    i = name.rfind(".")
    if i <= 0:
        return None, None
    return name[:i], name[i:]              # the extension keeps its dot, so it compares against _EXT directly


def route_for(uid):
    """Derive the route a uid declares by its location alone.
    Logic: rejects a declaration file, splits off the routing root, requires a routable
    extension, then reads the method and URL from the directories and the filename.

    @param uid: the scanned project's path-shaped unit id (str)
    @return: (method, path) as (str, str), or None when the location is not a route
    """
    # the whole pack's judgement, pure over a uid string, so the derivation matrix is testable
    # without a filesystem, a model, or a byte of source text
    if not isinstance(uid, str) or not uid:
        return None
    if uid.endswith(_DECL_SUFFIX):
        return None                       # a .d.ts declaration file is never a route
    router, rest = _split_uid(uid)
    if router is None or not rest:
        return None
    stem, ext = _stem_and_ext(rest[-1])   # rest[-1] is the filename; everything before it is directories
    if ext is None or ext not in _EXT:
        return None
    dirs = list(rest[:-1])                # the URL is built from the DIRECTORIES, the filename joining below
    if router == "pages":
        if not dirs and stem in _PAGES_SPECIAL:
            return None                   # _app/_document/_error, and ONLY directly under pages/
        if stem != _INDEX:
            dirs.append(stem)             # index.tsx contributes no segment, every other name contributes its own
        method = METHOD_ROUTE if rest[0] == _API_DIR else METHOD_PAGE   # pages/api/** is the API lane; rest[0] is the FIRST directory under pages/
    else:                                  # router == "app"
        if stem == _APP_PAGE:
            method = METHOD_PAGE
        elif stem == _APP_ROUTE:
            method = METHOD_ROUTE
        else:
            return None                   # layout/loading/error/template/a component -- not a route
    path = "/" + "/".join(dirs) if dirs else "/"
    return method, path


def extract(files, model):
    """Return every route this pack can see, derived from file locations alone.
    Logic: keeps the files the model admitted, derives a method and path from each uid's
    own shape, and emits nothing for a location that is not a route.

    @param files: an iterable of (uid, source_text) pairs, CONSUMED ONCE -- the production caller
                  passes a generator, so a second pass over it would iterate nothing (iterable)
    @param model: the join spine, read only for `model.units` membership (MapModel)
    @return: one DialectFacts record, routes sorted, every route carrying line=NO_LINE (DialectFacts)
    """
    # the source text is never read, and no file or network is opened: for this pack the file's
    # EXISTENCE is the fact, which is also why every route carries no line to point at
    routes = []
    for uid, _text in files:            # _text is deliberately UNUSED -- that IS the design
        if not uid.endswith(_EXT):
            continue
        if uid not in model.units:
            continue
        got = route_for(uid)
        if got is None:
            continue
        method, path = got              # route_for returned a pair, so both halves are known good
        routes.append(contract.Route(method=method, path=path, uid=uid,
                                      line=NO_LINE, via=VIA))
    return contract.DialectFacts(
        pack=NAME, version=VERSION,
        routes=contract.sort_routes(routes),
        blind=BLIND,
    )


# The two `app/*/...` globs cover an App Router whose pages are ALL
# locale-segmented (app/[locale]/page.tsx and app/[locale]/layout.tsx, one
# folder per language), which none of the four root-level globs matches.
ENTRY_POINTS = (
    ("app/page.tsx", ""), ("app/layout.tsx", ""),
    ("pages/index.*", ""), ("pages/_app.*", ""),
    ("app/*/page.tsx", ""), ("app/*/layout.tsx", ""),
)

PACK = contract.DialectPack(name=NAME, version=VERSION, detect=detect, extract=extract,
                             entry_points=ENTRY_POINTS)
