"""ambit_map/dialects/express_pack.py -- the Express dialect pack. Reads
<app|router>.<verb>(...) calls from JS/TS source text handed to it
(read-only), but only when this file itself bound that receiver to an
express app or router object. No file I/O, no platform code.
"""
import re

from . import contract
from .. import registry as reg

NAME = "express_pack"
VERSION = "2"

BLIND = (reg.EXPRESS_BLIND_PREFIX, reg.EXPRESS_BLIND_LOCAL, reg.EXPRESS_BLIND_MOUNT)

_EXT = (".js", ".mjs", ".cjs", ".ts")

# ONE NOTE FOR EVERY `re.compile(...)` CONSTANT BELOW, AND IT CLAIMS ONLY THIS: each builds a pattern
# once at import and never decides anything at run time. Their GROUPS do NOT share a meaning and must
# be read per pattern -- an identifier in the binding patterns, a whole brace LIST in the two import
# patterns, a receiver AND a verb in CALL_RE, and none at all in _SPEC_SPLIT_RE. Each is named where
# it is compiled.
#
# Binds a receiver from the four ways express hands one out: express(), express.Router(),
# require('express')(), and <alias>.Router().
BIND_RE = re.compile(
    r'\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:'
    r'express\s*\(\s*\)'
    r'|express\.Router\s*\(\s*\)'
    r'|require\(\s*[\'"]express[\'"]\s*\)\s*\(\s*\)'
    r'|[A-Za-z_$][\w$]*\.Router\s*\(\s*\)'
    r')')

# "the express identifier itself" -- a file that imports express (either
# spelling) has that binding added to the bound set too, so a chain like
# `<name>.Router()` is recognised regardless of the local alias.
IMPORT_DEFAULT_RE = re.compile(
    r'\bimport\s+([A-Za-z_$][\w$]*)\s+from\s+[\'"]express[\'"]')
# `const e = require('express')`, whose local name goes into the bound set like any other. The
# trailing (?!\s*\() has ONE observable effect, and it is not the plain require('express')() form --
# BIND_RE claims that one whether the lookahead is here or not. It is `require('express')(opts)`:
# BIND_RE wants empty parens and so declines it, and without this lookahead THIS pattern would match
# and bind a receiver off a call it cannot read the arguments of.
REQUIRE_REF_RE = re.compile(
    r'\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*require\(\s*[\'"]express[\'"]\s*\)(?!\s*\()')

# Every candidate route call site: group(1) the receiver, group(2) the verb. `use` rides along with
# the five HTTP verbs because a mount is read off the same call shape.
CALL_RE = re.compile(r'\b([A-Za-z_$][\w$]*)\.(get|post|put|delete|patch|use)\s*\(')

ROUTER_EXPORT = "Router"

# `import {A, Router as R} from 'express'` and `import express, {Router} from 'express'`.
# `import type { Router } from 'express'` can never match: the optional default
# clause requires a comma, so `type ` is not consumable and `{` does not follow
# `import\s*` -- a TYPE-only import binds no runtime value, and reading one as a
# factory would be a guess.
NAMED_IMPORT_RE = re.compile(
    r'\bimport\s*(?:[A-Za-z_$][\w$]*\s*,\s*)?\{([^}]*)\}\s*from\s*[\'"]express[\'"]')
# `const { Router } = require('express')` and `const { Router: R } = require('express')`.
REQUIRE_DESTRUCTURE_RE = re.compile(
    r'\b(?:const|let|var)\s*\{([^}]*)\}\s*=\s*require\(\s*[\'"]express[\'"]\s*\)')
# Splits one import specifier on either rename spelling, so `Router as R` and `Router: R` both
# yield ["Router", "R"] -- the exported name first, the local name last.
_SPEC_SPLIT_RE = re.compile(r'\s+as\s+|\s*:\s*')
# `const router = Router();` / `const router: Router = Router();` -- a BARE
# factory call. The receiver binds ONLY when the factory name was itself taken
# out of an express import above; a `Router()` from anywhere else binds nothing.
FACTORY_BIND_RE = re.compile(
    r'\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=\n]*)?=\s*([A-Za-z_$][\w$]*)\s*\(\s*\)')


def detect(probe):
    """Return whether the scanned project declares express as a dependency.

    @param probe: the read-only project probe (Probe)
    @return: True when `express` is an exact dependency name (bool)
    """
    # set membership over lower-cased package.json KEYS, never a substring test, so a package merely
    # named like express cannot satisfy it
    return "express" in contract.probe_js_deps(probe)


def _in_real_code(blanked, code_only, start):
    """Return whether a match position is real code rather than text inside another string literal.

    @param blanked: the source with non-code blanked, string BODIES left intact (str)
    @param code_only: the same text with string bodies blanked to spaces, the same length by
                      construction, so an offset means the same place in both (str)
    @param start: the offset to judge (int)
    @return: True when the position is genuine source (bool)
    """
    # the two texts differ at exactly one kind of position -- inside a string body -- so ONE
    # character compared at the match's own start separates real code from a quoted look-alike,
    # including a look-alike import statement sitting inside some other string's text
    return 0 <= start < len(blanked) and blanked[start] == code_only[start]


def _real_matches(rx, blanked, code_only):
    """Yield the matches of a pattern that sit in real code, dropping the ones quoted inside a string.

    @param rx: the compiled pattern to run (re.Pattern)
    @param blanked: the source with non-code blanked, string bodies intact (str)
    @param code_only: the same text with string bodies blanked, for the real-code test (str)
    @return: a generator of re.Match, in source order (generator)
    """
    # a match dropped here exists only because its whole text sits inside another string literal --
    # a docstring, a fixture-in-a-string, a code sample -- and is not source this file executes
    for m in rx.finditer(blanked):
        if _in_real_code(blanked, code_only, m.start()):
            yield m


def _router_factory_names(blanked, code_only):
    """Return the local names this file bound to express's own Router export.
    Logic: reads both import spellings, keeps a specifier only when its EXPORTED name is
    Router, and records the LOCAL name, which is what a call site will use.

    @param blanked: the source with non-code blanked, string bodies intact (str)
    @param code_only: the same text with string bodies blanked, for the real-code test (str)
    @return: the local names, empty when the file never named Router in real code (set of str)
    """
    names = set()
    for rx in (NAMED_IMPORT_RE, REQUIRE_DESTRUCTURE_RE):
        for m in _real_matches(rx, blanked, code_only):
            for spec in m.group(1).split(","):   # group(1) is the whole brace list, one specifier per comma
                # ["Router"] when unaliased, ["Router", "R"] when renamed either spelling
                parts = [p.strip() for p in _SPEC_SPLIT_RE.split(spec.strip()) if p.strip()]
                if parts and parts[0] == ROUTER_EXPORT:   # the EXPORTED name decides, never the local one
                    names.add(parts[-1])        # the LOCAL name is what appears at a call site, so that is what is kept
    return names


def _bound_names(blanked, code_only):
    """Return every local name this file bound to an express app or router.
    Logic: collects the three direct binding forms, then adds a bare factory call whose
    factory name was itself taken out of an express import.

    @param blanked: the source with non-code blanked, string bodies INTACT -- the identity
                    patterns each match a quoted module specifier, so they need the bodies (str)
    @param code_only: the same text with string bodies blanked, for the real-code test (str)
    @return: the names a route call may be read off (set of str)
    """
    # the patterns run over `blanked` because each matches the QUOTED specifier ['"]express['"],
    # which `code_only` blanks into invisibility -- but every match is then filtered for real code,
    # so a receiver can never be armed by an import whose text merely sits inside another string
    # THE SHAPE THE NEXT TWO LINES REPEAT: group(1) of each identity pattern is the identifier being
    # bound, and every match is taken through _real_matches first, so the set only ever grows by a
    # name that was bound in genuine source. The three patterns are alternatives, not stages -- a
    # file may arm a receiver by any one of them.
    bound = set(m.group(1) for m in _real_matches(BIND_RE, blanked, code_only))
    bound.update(m.group(1) for m in _real_matches(IMPORT_DEFAULT_RE, blanked, code_only))
    bound.update(m.group(1) for m in _real_matches(REQUIRE_REF_RE, blanked, code_only))
    factories = _router_factory_names(blanked, code_only)
    if factories:
        for m in _real_matches(FACTORY_BIND_RE, blanked, code_only):
            if m.group(2) in factories:
                bound.add(m.group(1))
    return bound


def _looks_path_shaped(args_text):
    """Return whether a call's first argument looks like a path rather than middleware.

    @param args_text: the call's whole argument text, first argument first (str)
    @return: True when it opens with a quote character (bool)
    """
    s = args_text.lstrip() if isinstance(args_text, str) else ""
    # a quote means string-typed even when it is not a plain literal -- a template literal or a
    # concatenation still counts; anything else (a call, a bare name, an object) is the shape an
    # app.use(...) middleware registration always has
    return bool(s) and s[0] in ('"', "'", "`")


def extract(files, model):
    """Return every route, mount and unreadable site this pack can see.
    Logic: per admitted file, finds the names this file bound to an express app or router,
    then reads each verb call on one of those receivers, taking a Mount off an
    app.use(prefix, router) whose router is also locally bound.

    @param files: an iterable of (uid, source_text) pairs, CONSUMED ONCE -- the production caller
                  passes a generator, so a second pass over it would iterate nothing (iterable)
    @param model: the join spine, read only for `model.units` membership (MapModel)
    @return: one DialectFacts record with routes, mounts and unknown sites each sorted (DialectFacts)
    """
    # a route is emitted ONLY when this file itself bound the receiver, which is what keeps the
    # pack's claims local and checkable; an unreadable site becomes an UnknownSite rather than a
    # guess, and a shape this pack does not speak at all yields neither, because BLIND says so in
    # words instead
    routes = []
    unknown = []
    mounts = []
    for uid, text in files:                 # one (uid, text) pair per scanned file, in the caller's order
        if not uid.endswith(_EXT):
            continue
        if uid not in model.units:
            continue
        blanked = contract.blank_js_noncode(text)
        # Route-call DISCOVERY runs over a variant with string/template
        # BODIES also blanked, so a call written inside a string's own
        # text (a doc example, an error message) can never be matched as
        # a real call site -- the never-guess law applies to discovery,
        # not just to argument parsing. `code_only` is the same length as
        # `blanked`, so every match offset below still indexes correctly
        # into `blanked` for the actual (string-preserving) path read.
        # It is computed BEFORE _bound_names so the identity pass can use
        # it too, to tell a real import/require from one whose text only
        # sits inside some other string's own body (see _in_real_code).
        code_only = contract.blank_js_stringbodies(blanked)
        bound = _bound_names(blanked, code_only)

        for m in CALL_RE.finditer(code_only):
            recv, verb = m.group(1), m.group(2)   # CALL_RE's two groups: the receiver, then the verb
            if recv not in bound:
                continue
            via = "{0}.{1}".format(recv, verb)
            method = "USE" if verb == "use" else verb.upper()
            line = contract.line_of(blanked, m.start())
            open_idx = m.end() - 1
            args = contract.call_args(blanked, open_idx)
            if args is None:
                unknown.append(contract.UnknownSite(uid=uid, line=line, why=reg.DIALECT_UNKNOWN_CALL))
                continue
            path = contract.literal_string_arg(args)
            if path is None:
                if not (verb == "use" and not _looks_path_shaped(args)):
                    # not a middleware registration (a bare non-literal
                    # first arg on .use() is middleware, no fact, no
                    # disclosure) -- everything else is a genuine miss.
                    unknown.append(contract.UnknownSite(uid=uid, line=line, why=reg.DIALECT_UNKNOWN_ROUTE_PATH))
            elif path.startswith("/"):
                routes.append(contract.Route(method=method, path=path, uid=uid, line=line, via=via))

            # Route/mount facts: a SEPARATE fact from the ROUTE above,
            # read only off app.use(prefix, router) calls whose SECOND
            # argument names a router this file itself bound -- reusing
            # `bound`, the same local-receiver law EXPRESS_BLIND_LOCAL
            # already discloses for routes (see EXPRESS_BLIND_MOUNT). A
            # second argument that is not a name this file bound is not a
            # mount attempt this pack recognises at all -- no fact, no
            # per-site disclosure, the blind sentence already says so.
            if verb == "use":
                parts = contract.split_top_level_args(args)
                if len(parts) >= 2:
                    router_name = contract.bare_identifier(parts[1])   # parts[1] is the SECOND argument: the router, the first being the prefix
                    if router_name is not None and router_name in bound:
                        if path is None:
                            unknown.append(contract.UnknownSite(
                                uid=uid, line=line, why=reg.DIALECT_UNKNOWN_MOUNT_PREFIX))
                        elif path.startswith("/"):
                            mounts.append(contract.Mount(
                                prefix=path, router_name=router_name, uid=uid, line=line))
                            # else: a literal first arg that is not a mount
                            # path (e.g. "mw") -- no fact, no disclosure,
                            # matching the route law just above.

    return contract.DialectFacts(
        pack=NAME, version=VERSION,
        routes=contract.sort_routes(routes),
        mounts=contract.sort_mounts(mounts),
        unknown_sites=contract.sort_unknown(unknown),
        blind=BLIND,
    )


# The two `src/main.*` globs cover a project whose bootstrap is
# src/main.ts (a typical Express example application is one), which none
# of the six root and src/index globs matches.
ENTRY_POINTS = (
    ("app.ts", ""), ("app.js", ""), ("server.ts", ""), ("server.js", ""),
    ("src/index.ts", ""), ("src/index.js", ""),
    ("src/main.ts", ""), ("src/main.js", ""),
)

PACK = contract.DialectPack(name=NAME, version=VERSION, detect=detect, extract=extract,
                             entry_points=ENTRY_POINTS)
