"""ambit_map/registry.py -- the single source of voice, glyphs and escaping
for the Library surface.

Pure, no I/O, no clock, stdlib-only. Imports permitted: `urllib.parse.quote`
and `datetime.datetime`, plus (for the static export) `urllib.parse.parse_qs`,
`collections.namedtuple`, `hashlib` and `re` -- still no
`time`, no `os`, no filesystem I/O. No wall-clock read of any spelling may
appear anywhere below; every timestamp this module reasons about is an
argument, never read from the environment.

One in-package import, `from . import langmirror as langm` -- langmirror.py
is itself a pure, dependency-free declaration module (no imports of its own,
not even stdlib), so aliasing its literals here does not reintroduce the
cycle risk this module's stdlib-only posture otherwise polices: every other
module in this package may still import registry.py without fear of an
indirect cycle through it.
"""
import hashlib
import re
from collections import namedtuple
from urllib.parse import parse_qs, quote
from datetime import datetime

from . import langmirror as langm

# ---------------------------------------------------------------------------
# esc
# ---------------------------------------------------------------------------


def esc(value):
    """HTML-escape for BOTH text and attribute context. None -> "".
    Non-str coerced with str(). Escapes & < > " ' -- & FIRST -- and is
    byte-identical to html.escape(s, quote=True) for every string with no
    C0 control byte.

    C0 controls other than \\t/\\n are
    STRIPPED first -- html.escape leaves them untouched, so a raw byte like
    a query-string NUL (?t=%00) would otherwise ride straight through esc() into
    the served document (a valid document must never contain one; the
    HTML5 tokenizer swaps a document NUL for U+FFFD, which is not the same
    text a caller asked to render)."""
    if value is None:
        return ""
    s = value if isinstance(value, str) else str(value)
    if any(ord(ch) < 0x20 and ch not in "\t\n" for ch in s):
        s = "".join(ch for ch in s if ord(ch) >= 0x20 or ch in "\t\n")
    s = s.replace("&", "&amp;")
    s = s.replace("<", "&lt;")
    s = s.replace(">", "&gt;")
    s = s.replace('"', "&quot;")
    s = s.replace("'", "&#x27;")
    return s


# ---------------------------------------------------------------------------
# count_phrase
# ---------------------------------------------------------------------------

COUNT_PHRASE = "showing {shown} of {total} {noun} — {hidden} not shown here"


def count_phrase(shown, total, noun):
    """The single wording for every cut, everywhere. Returns "" when
    nothing is cut (total <= shown, or either value is not a
    non-negative int) -- it NEVER prints a zero count."""
    if not isinstance(shown, int) or isinstance(shown, bool):
        return ""
    if not isinstance(total, int) or isinstance(total, bool):
        return ""
    if shown < 0 or total < 0:
        return ""
    if total <= shown:
        return ""
    hidden = total - shown
    return COUNT_PHRASE.format(shown=shown, total=total, noun=noun, hidden=hidden)


# ---------------------------------------------------------------------------
# count_word
# ---------------------------------------------------------------------------


def count_word(count, one, many):
    """Return the word that agrees with a count: `one` for exactly one, `many` otherwise.

    Logic: this package's one chooser for a text built in code. A noun, the
    verb that agrees with it and its pronoun take their number here, so a
    count of one reads "1 file points at it" and every other count, zero
    included, reads the plural ("0 files", "2 files point at them"). A
    template constant written with a `noun(s)` marker is resolved instead by
    inflect_counts below, against the number printed left of the marker; both
    answer the same word for the same count. The contract is the same as the
    ambitgraph package's own count_word, and this package keeps its own copy
    because it imports nothing from that package.

    @param count: the number the word agrees with (int)
    @param one: the word for a count of exactly one, e.g. "file" or "points" (str)
    @param many: the word for every other count, e.g. "files" or "point" (str)
    @return: one of the two words (str)
    """
    return one if count == 1 else many


# ---------------------------------------------------------------------------
# The edge-kind registry
# ---------------------------------------------------------------------------

# Sourced from ambit_map/langmirror.py (values UNCHANGED, including the
# reader-tolerance members langmirror.py's own comment documents) --
# kind_key's src_lang branch below reads these two bare names.
JS_LANGS = langm.JS_LANGS
PY_LANGS = langm.PY_LANGS
# The third src_lang bucket kind_key's import branch needs, for
# include/import.java beside include/import.py and include/import.js.
# Same alias-only shape as the two lines above.
JAVA_LANGS = langm.JAVA_LANGS
# The fourth src_lang bucket, same alias-only shape as the three above:
# kind_key's include branch reads it to route a C preprocessor include.
C_LANGS = langm.C_LANGS
CPP_LANGS = langm.CPP_LANGS
# The fifth src_lang bucket, same alias-only shape as the four above:
# kind_key's include branch reads it to route a resolved Ruby
# require_relative.
RB_LANGS = langm.RB_LANGS
# The sixth src_lang bucket (Go's import lane), same alias-only shape as the
# five above: kind_key's include branch reads it to route a Go `import` onto
# the include/static row.
GO_LANGS = langm.GO_LANGS

# rank, key, plane, color, weight
#
# Colours follow the four reference lanes -- EVERY row of a plane carries
# its lane's own colour, so EDGE_KINDS and GRAPH_LANES can never disagree
# about what a kind paints. #0f766e is families.pigment("styles") (include),
# #4d7c0f is families.pigment("modules") (reference/script), #6d28d9 is
# families.pigment("pages") (calls), #64748b is the DB-table slate the theme
# carries (table/*, plus the three planes -- unresolved, self,
# unknown -- that reach no pixel and so carry no colour of their own).
# The include-family rows include/reexport and include/dynamic-import paint
# the include lane's own colour (no lane or colour of their own);
# include/member-resolved is a DATA-PLANE row that NO GRAPH_LANES entry ever
# paints -- see its own comment below and
# test_include_member_resolved_is_never_a_paintable_graph_lane. They rank
# right after the include plane's other rows so every include-family row
# stays contiguous.
# include/import.java is ranked right after include/import.js so the three
# per-source-language import rows (py/js/java) stay contiguous inside the
# include family -- the SAME contiguity rule. It carries the same
# colour/measured shape as its py/js siblings.
# These rank NUMBERS are not stable as rows are added -- only the KEY
# strings are (see route_sentence's own note on stability of names, not
# positions); a consumer must key on the string, never the position.
_ROWS = (
    (1, "include/static", "include", "#0f766e", 3.0, True),
    (2, "include/import.py", "include", "#0f766e", 2.6, True),
    (3, "include/import.js", "include", "#0f766e", 2.6, True),
    (4, "include/import.java", "include", "#0f766e", 2.6, True),
    (5, "include/require", "include", "#0f766e", 2.6, True),
    (6, "include/dynamic", "include", "#0f766e", 2.2, True),
    (7, "include/reexport", "include", "#0f766e", 2.4, True),
    (8, "include/dynamic-import", "include", "#0f766e", 2.5, True),
    # plane "member" (not "include"): distinct from every GRAPH_LANES key
    # on purpose -- the quarantine precedent (present in data, never
    # painted). Weight is unused (this kind never reaches merge_edges'
    # weight-sorted cut) but still a positive float, per the registry's
    # own required-field shape.
    (9, "include/member-resolved", "member", "#0f766e", 0.5, True),
    (10, "reference/script", "reference", "#4d7c0f", 2.0, True),
    (11, "calls", "call", "#6d28d9", 1.8, True),
    (12, "table/read", "table", "#64748b", 1.4, True),
    (13, "table/write", "table", "#64748b", 1.6, True),
    (14, "table/ddl", "table", "#64748b", 2.0, True),
    (15, "table/unknown", "table", "#64748b", 1.0, True),
    (16, "unresolved", "quarantine", "#64748b", 0.8, True),
    (17, "self", "quarantine", "#64748b", 0.8, True),
    (18, "unknown", "unknown", "#64748b", 1.0, True),
    # A route/mount unit->unit edge -- `app.use(prefix, router)` /
    # `include_router(router, prefix=...)` /
    # `register_blueprint(bp, url_prefix=...)` resolved to the unit that
    # DECLARES the mounted router, never a route/rpc/bucket node.
    # The Routes-family teal (#0e7490) a Routes-family unit wears elsewhere
    # on this map measures only 34.1 from include's #0f766e -- a
    # blue-channel-only difference, the weakest separation on thin curved
    # strokes and the first to vanish for a colour-blind reader. With no
    # distinct hue left, the mount edge SHARES the structural include hue and
    # distinguishes on a non-colour axis: the HOLLOW arrowhead (GRAPH_LANES
    # "hollow"), the same non-colour distinction the dashed matched rows use.
    # A mount composes structure the way an include does, so sharing the
    # structural hue is principled, not a compromise.
    (19, "route/mount", "route", "#0f766e", 4.0, True),
    # Five MATCHED-kind rows -- the three-grade voice's "matched" grade
    # (measured / matched / quarantined; see ALLOWED_EPISTEMIC_GRADES
    # below), told apart on a non-hue axis only (a dashed stroke; no
    # distinct hue is left, so no colours of their own). Each row's colour is its
    # GOVERNING lane's existing colour, never a new hue: net/fetch-route
    # rides the "call" lane (a fetch call site reaching into another unit's
    # declared route handler is call-shaped); ui/component-use[-matched]
    # rides "include" (a component brought into a unit's markup is
    # include-shaped); event/emit and event/listen ride "reference" (a
    # runtime-only, browser/worker-side relationship, never a compile-time
    # one -- reference/script's own domain). ui/component-use (PROVEN grade,
    # via the re-export tracing) is the one row here with measured=True;
    # every other matched row is measured=False -- see _build_registry's own
    # per-row unpack below.
    (20, "net/fetch-route", "net", "#6d28d9", 1.5, False),
    (21, "ui/component-use", "ui", "#0f766e", 2.0, True),
    (22, "ui/component-use-matched", "ui", "#0f766e", 1.2, False),
    (23, "event/emit", "event", "#4d7c0f", 1.0, False),
    (24, "event/listen", "event", "#4d7c0f", 1.0, False),
)

# One authored sentence per edge kind, byte for byte. Slots as written: only
# the literal tokens _SLOT_NAMES lists ever appear, and only
# where that kind's row needs them.
_TEMPLATES = {
    "include/static": (
        "{A} pulls in {B} verbatim at include time — a static include, "
        "whose target never varies at runtime."),
    "include/import.py": (
        "{A} imports {B} — a Python import resolved to a file this scan read."),
    "include/import.js": (
        "{A} imports {B} — a JavaScript/TypeScript import resolved to a "
        "file this scan read."),
    # Same shape as its py/js siblings above.
    "include/import.java": (
        "{A} imports {B} — a Java import resolved to a file this scan read."),
    "include/require": (
        "{A} requires {B} — a CommonJS require() resolved to a file "
        "this scan read."),
    "include/dynamic": (
        "{A} includes {B} by a path built at runtime — the target was "
        "still recoverable, but the path itself was not literal."),
    "include/reexport": (
        "{A} re-exports {B} — a JavaScript/TypeScript re-export "
        "declaration resolved to a file this scan read."),
    "include/dynamic-import": (
        "{A} imports {B} via a dynamic import() — a literal specifier, "
        "resolved to a file this scan read, loaded lazily rather than at "
        "module load time."),
    # The {via} slot names the via-chain: "directly" at zero hops,
    # "through X, Y" for a real multi-hop trace -- so the sentence never
    # attributes to `through` a declaration only an intermediate re-export
    # actually made.
    "include/member-resolved": (
        "{A} imports {name} from {through}, which declares — {via} — "
        "that it originates in {target}."),
    "reference/script": (
        "{A} loads {B} as a script tag — a browser-side reference, not "
        "a server-side include."),
    # One sentence for every row on the calls plane, so it names a
    # BINDING rather than a match: Java's exact-evidence tiers bind a
    # site through the caller's own imports and package, while every
    # lane's fallback tier matches a repo-unique name -- both are static
    # reads of source text, and neither traces execution. {site_word} is
    # the noun sentence() chooses for {n} with count_word.
    "calls": (
        "{A} calls {B} at {n} {site_word} — a static name binding, not a "
        "traced call."),
    "table/read": "{A} reads the {t} table.",
    "table/write": "{A} writes the {t} table.",
    "table/ddl": "{A} declares the {t} table's schema — a DDL owner.",
    "table/unknown": (
        "{A} touches SQL built as a string at line {n} — which table "
        "it reaches is not statically known."),
    "unresolved": (
        "{A} names a target this scan never read: '{raw}' — held out "
        "of the map, never invented as a node."),
    "self": (
        "{A} refers to itself — a self-edge, quarantined rather than "
        "drawn as a loop."),
    "unknown": (
        "{A} touches {B} in a way this scan's registry does not name "
        "({kind}) — shown honestly rather than guessed."),
    # {B} is the MOUNTED file (already carries its own <a> via uid_html at
    # the call site, the same pattern table/read's {A} does not need but a
    # cross-file edge does -- two named files, not one); {prefix} is the
    # mount's own literal prefix, read verbatim from the pack fact.
    "route/mount": (
        "{A} mounts the router declared in {B} under the prefix {prefix} — "
        "a runtime app.use()/include_router()/register_blueprint() call, "
        "not a static include."),
    # Five MATCHED-kind sentences, the three-grade voice's own "matched"
    # grade -- every one of the five names its own match rule verbatim (via
    # {rule}), never a hedge. {raw}/{tag}/{channel}/{system} are read
    # verbatim from the site fact each sentence describes.
    "net/fetch-route": (
        "{A} requests {raw} — matched to the route declared in {B}, by "
        "{rule}."),
    "ui/component-use": (
        "{A}'s markup uses the component {tag}, whose defining file is "
        "{B} — resolved through the import-binding chain, re-exports "
        "followed to the definition."),
    "ui/component-use-matched": (
        "{A}'s markup uses the component {tag} — matched to {B} by "
        "{rule}, not proven."),
    "event/emit": (
        "{A} emits on channel {channel} within the {system} system — {B} "
        "listens on the same channel; pairing asserts a shared channel, "
        "not delivery."),
    "event/listen": (
        "{A} listens on channel {channel} within the {system} system — "
        "{B} emits on the same channel; pairing asserts a shared channel, "
        "not delivery."),
}

_EPISTEMIC = {
    "include/static": (
        "this is a literal include path read from the source text; it "
        "does not vary at runtime."),
    "include/import.py": (
        "this is a Python import statement resolved by static name "
        "matching; a conditional or lazily-executed import is still read."),
    "include/import.js": (
        "this is a JS/TS import statement resolved by static name matching "
        "against files this scan read."),
    # Same shape as its py/js siblings above; a wildcard import
    # (`import com.foo.*;`) and an import from a file whose own package root
    # could not be derived are BOTH refused here rather than guessed -- see
    # wildcard_import_sentence and
    # importer_root_underivable_sentence below for the two dedicated
    # disclosures a refused import of either shape renders instead.
    "include/import.java": (
        "this is a Java import statement resolved by static name matching "
        "against files this scan read; a wildcard import or an import from "
        "a file whose own package root could not be derived is refused and "
        "counted, never guessed."),
    "include/require": (
        "this is a CommonJS require() call with a literal string argument; "
        "a computed argument is not resolved."),
    "include/dynamic": (
        "the include target was built from a variable or concatenation at "
        "runtime; only what was still recoverable statically is shown."),
    "include/reexport": (
        "this is a re-export declaration (export * from / export { a } "
        "from / export { a as b } from / export type { T } from, marked "
        "type-only but never dropped) resolved by static name matching "
        "against files this scan read; it is a declaration of provenance, "
        "true regardless of whether the exported name is ever imported."),
    "include/dynamic-import": (
        "this is a dynamic import() call whose specifier is a literal "
        "string, including one wrapped inside next/dynamic(() => "
        "import(...)) or React.lazy(() => import(...)); a non-literal "
        "specifier -- a variable, a template literal with interpolation, "
        "or a computed expression -- is refused and counted, never "
        "guessed."),
    "include/member-resolved": (
        "this edge traces a named or CommonJS-destructured import through "
        "a chain of re-export declarations to the module that first "
        "declares the name; every hop is a declaration read from source, "
        "never an execution claim. A chain deeper than the bounded hop "
        "limit, a cycle among re-export declarations, or a name reachable "
        "through more than one distinct defining module is refused and "
        "counted, never guessed."),
    "reference/script": (
        "this is a <script src> tag read from markup; a tag injected by "
        "client-side JS is not seen."),
    # tests/test_map_registry.py pins this string by the exact phrase
    # "unique-name static match" -- that phrase stays, as the fallback
    # tier's own name, whatever else this string carries.
    "calls": (
        "every lane ends in the same unique-name static match — a name "
        "defined in two places is dropped rather than guessed; a Java "
        "site may first bind proven on exact evidence: a constructor "
        "resolved through the caller's own imports and package, a static "
        "receiver resolved there whose method the target file declares, "
        "or a static import whose target declares the member."),
    "table/read": (
        "a SQL SELECT (or equivalent read) naming a validated table, read "
        "from the source text."),
    "table/write": (
        "a SQL INSERT/UPDATE/DELETE naming a validated table, read from "
        "the source text."),
    "table/ddl": (
        "a SQL CREATE/ALTER statement naming this table; the file that "
        "owns its schema."),
    "table/unknown": (
        "SQL assembled from a string at runtime; which table it reaches "
        "is not statically knowable."),
    "unresolved": (
        "the target does not match any file this scan read; it is "
        "quarantined rather than guessed at."),
    "self": (
        "the file refers to itself; a self-edge is quarantined rather "
        "than drawn as a loop."),
    "unknown": (
        "this edge's plane or kind is not one this scan's registry names; "
        "nothing is inferred beyond what the artifact stated."),
    "route/mount": (
        "the router named at the mount call site resolves to a real file "
        "only when this scan's own facts already say so (a symbol this "
        "scan captured, in a file this file includes) -- an unresolved "
        "mount is never guessed at, and its fact still stands wherever the "
        "route board already shows it; same-file mounts, and any mount "
        "that would resolve to the mounting file itself, are never drawn "
        "as an edge (no self-edges)."),
    # The five MATCHED-kind epistemic paragraphs.
    "net/fetch-route": (
        "a call site's literal request path is matched against the "
        "composed route table (routes joined with resolved mount "
        "prefixes) by exact path equality only; zero matches, more than "
        "one, or a target that is itself uncomposable (an ambiguously-"
        "mounted router) all quarantine rather than guess; an absolute "
        "external URL is excluded by rule, never suffix-matched; matched, "
        "never proven -- no execution is traced."),
    "ui/component-use": (
        "a JSX tag's import binding is traced through re-export "
        "declarations to the module that first declares it (the "
        "member-resolved machinery) -- proven only when that chain "
        "reaches a real definition; a chain that only ever reaches a "
        "barrel, or that could not be traced at all, is never stamped "
        "proven here."),
    "ui/component-use-matched": (
        "a JSX tag whose import binding could not be traced (refused, "
        "capped, a default import, or genuinely unbound) is matched "
        "instead by repo-unique symbol name only; a name more than one "
        "file defines, or that no file defines, quarantines rather than "
        "guesses; matched, never proven."),
    "event/emit": (
        "paired against every listen site on the identical (channel "
        "system, channel name) pair only -- never across two different "
        "channel systems, and never against a DOM/browser built-in event "
        "name (excluded at the source); an emit with no listener on its "
        "own channel quarantines; pairing asserts a shared channel, never "
        "that a specific emit reaches a specific listener."),
    "event/listen": (
        "the same channel-system-scoped pairing as event/emit, from the "
        "listener's own side; a listen with no emitter on its own channel "
        "quarantines."),
}


def _build_registry():
    out = {}
    for row in _ROWS:
        # every _ROWS entry is a uniform 6-tuple (rank, key, plane, color,
        # weight, measured) -- a variable arity would break every consumer
        # that unpacks a row positionally; a fixed arity keeps each such
        # unpack valid, with no slicing or conditional default.
        rank, key, plane, color, weight, measured = row
        template = _TEMPLATES[key]
        out[key] = {
            "key": key,
            "plane": plane,
            "color": color,
            "rank": rank,
            "weight": weight,
            "outbound_template": template,
            "inbound_template": template,
            "epistemic": _EPISTEMIC[key],
            "measured": measured,
        }
    return out


EDGE_KINDS = _build_registry()

# The three-grade voice's own enumerated set -- a guard consults this,
# never a hand-rolled string literal, so "the allowed epistemic values"
# stays ONE list. "measured" is EDGE_KINDS' pre-existing per-row flag
# (every kind through route/mount); "matched" is a matched-kind row with
# measured=False; "quarantined" is never an EDGE_KINDS row at all -- a
# quarantined site is never rendered as an edge, so it carries no
# registry key of its own.
GRADE_MEASURED = "measured"
GRADE_MATCHED = "matched"
GRADE_QUARANTINED = "quarantined"
ALLOWED_EPISTEMIC_GRADES = frozenset({GRADE_MEASURED, GRADE_MATCHED, GRADE_QUARANTINED})


def epistemic_grade(key):
    """-> one of ALLOWED_EPISTEMIC_GRADES for a real EDGE_KINDS key.
    Never raises; an unknown key reads as "measured" (EDGE_KINDS["unknown"]
    itself carries measured=True, the same fallback entry() already
    gives)."""
    return GRADE_MEASURED if entry(key).get("measured", True) else GRADE_MATCHED


# ---------------------------------------------------------------------------
# kind_key / entry / sentence
# ---------------------------------------------------------------------------


def kind_key(plane, kind="", src_lang=""):
    """Map a model edge onto a registry key. NEVER raises; anything
    unmatched returns "unknown"."""
    try:
        if plane == "include":
            if kind == "static":
                return "include/static"
            # The C preprocessor's own edge kind, "include". It lands on
            # the include/static row deliberately, not on a row of its
            # own: that row's sentence and epistemic text -- a literal
            # path read from the source text, spliced in at include time,
            # never varying at runtime -- is exactly what a C `#include`
            # is, and a row of its own would repeat it word for word. The
            # src_lang gate is what keeps the reuse honest: without it,
            # any producer's edge spelled kind "include" would inherit
            # JSP's row by accident. langmirror.KIND_READER_LANGS'
            # include/static row carries "c" beside "jsp" for the same
            # reason, and tests/test_langs_mirror_diff.py's include-rows
            # union check is what holds the two together.
            if kind == "include" and src_lang in C_LANGS + CPP_LANGS:
                return "include/static"
            # "cpp" joins C's arm rather than opening a row of its own,
            # because a C++ `#include` IS the C preprocessor's directive --
            # same literal path, same splice-at-include-time claim, so
            # include/static's sentence is already exactly true of it.
            #
            # THE ARM MATCHES THE DECLARATION, NOT THE LANE. The cpp
            # LangSpec sets include_lane=True alongside this arm; without
            # this arm every C++ include edge, the moment the lane emits
            # one, would map to "unknown" and be dropped behind a
            # correct-looking branch -- a loss that stays invisible until
            # the lane is wired, so the arm exists as soon as the
            # declaration makes it reachable.
            # The Ruby include lane's own edge kind is
            # "require_relative", never "include" or "static" -- it is
            # the literal string ambitgraph/edges.py stamps onto a RESOLVED
            # require_relative row (a HELD, never-drawn plain `require`
            # never reaches this function at all: load.py shunts an
            # unresolved row into unresolved_refs before an IncludeEdge is
            # ever built, so "require" can never arrive here as a kind).
            # It lands on the include/static row for the identical reason
            # a C `#include` does: the target is a literal path read from
            # the source text, resolved once at include time, never
            # varying at runtime. The src_lang gate is what keeps the
            # reuse honest, exactly as it does for the C arm above --
            # without it, a foreign producer's edge spelled kind
            # "require_relative" would inherit this row by accident.
            # langmirror.KIND_READER_LANGS' include/static row carries
            # "rb" beside "jsp"/"c" for the same reason, and
            # tests/test_langs_mirror_diff.py's include-rows union check
            # is what holds the two together.
            if kind == "require_relative" and src_lang in RB_LANGS:
                return "include/static"
            if kind == "import":
                if src_lang in PY_LANGS:
                    return "include/import.py"
                if src_lang in JS_LANGS:
                    return "include/import.js"
                # The third src_lang bucket, same shape as the two branches
                # above.
                if src_lang in JAVA_LANGS:
                    return "include/import.java"
                # The fourth src_lang bucket in this block -- but the ONLY
                # one that routes to a SHARED row instead of minting its
                # own. include/static's sentence
                # (a literal path read from the source text, resolved at
                # compile time, never varying at runtime) is already
                # exactly true of the one Go import class this tier
                # resolves: an import whose prefix matches go.mod's own
                # `module` line. A row of its own would repeat that sentence
                # word for word.
                #
                # THE src_lang GATE IS WHAT KEEPS THE REUSE HONEST, exactly
                # as it does for the C and Ruby arms above: "import" is a
                # word many producers spell, and the producer-portability
                # contract means a foreign symbols.json may spell it for a
                # language include/static's sentence is NOT true of. The
                # gate, not the kind, is the license.
                #
                # NOTE the asymmetry with those arms: C reaches this row on
                # kind "include" and Ruby on "require_relative"; Go reaches
                # it on "import", which is why this clause sits HERE, in
                # the import block, ahead of its own `return "unknown"` --
                # a Go import edge reaching that line would be a fall-through
                # no reader would see, because an unrouted edge is dropped
                # from the served table silently.
                if src_lang in GO_LANGS:
                    return "include/static"
                return "unknown"
            if kind == "require":
                return "include/require"
            if kind == "dynamic":
                return "include/dynamic"
            # Distinct kinds/rows from the "dynamic" row above
            # -- a dynamic import() specifier IS a literal string (that
            # row's own sentence would falsely say "the path itself was not
            # literal" if reused here).
            if kind == "reexport":
                return "include/reexport"
            if kind == "dynamic-import":
                return "include/dynamic-import"
            return "unknown"
        if plane == "reference":
            if kind == "script":
                return "reference/script"
            return "unknown"
        if plane == "call":
            return "calls"
        if plane == "table":
            if kind in ("read", "write", "ddl", "unknown"):
                return "table/" + kind
            return "unknown"
        if plane == "quarantine-unresolved":
            return "unresolved"
        if plane == "quarantine-self":
            return "self"
        # The three MATCHED-kind planes.
        # "ui" needs a `kind` disambiguator: "matched" vs "proven" is its
        # own grade signal, distinct from the plane.
        if plane == "net":
            return "net/fetch-route"
        if plane == "ui":
            if kind == "component-use-matched":
                return "ui/component-use-matched"
            return "ui/component-use"
        if plane == "event":
            if kind == "listen":
                return "event/listen"
            return "event/emit"
        return "unknown"
    except Exception:
        return "unknown"


def entry(key):
    """-> dict; unknown/garbage key -> EDGE_KINDS["unknown"]."""
    try:
        return EDGE_KINDS[key]
    except Exception:
        return EDGE_KINDS["unknown"]


# Every slot name any EDGE_KINDS template uses. A name listed here is safe
# for every OTHER template, since _fill() only ever replaces a literal
# "{token}" a template actually contains.
# "name"/"through"/"target" are include/member-resolved's own three slots.
# "via": the qualifier that carries the edge's via-chain in the sentence --
# without it a multi-hop trace would render prose attributing to `through` a
# declaration it never made. Filled with "directly" at zero hops, or
# "through X, Y" for a real chain.
# "prefix": route/mount's own slot, the mount's literal prefix text.
# "rule"/"tag"/"channel"/"system": the five MATCHED-kind templates' own
# slots; "raw" (the literal path a net/fetch-route sentence names) is the
# "unresolved" kind's slot reused with the same meaning: literal text read
# from the source.
# "site_word": the calls template's noun for {n}, which sentence() fills
# itself, so a caller passes only the count.
_SLOT_NAMES = ("A", "B", "n", "t", "kind", "raw", "name", "through", "target", "via", "prefix",
              "rule", "tag", "channel", "system", "site_word")


def _fill(template, slot_names, slots, raw_names=()):
    """The two-pass NUL-marker filler every templated sentence in this
    module goes through -- sentence() and route_sentence()/
    route_unknown_sentence() alike, so there is one filler, not two.
    Pass 1 replaces every literal token with a NUL-delimited marker,
    scanning the ORIGINAL template only -- this guarantees a slot value
    that happens to contain "{A}"-shaped text can never be re-substituted
    in pass 2 (no recursion, ever). Pass 2 fills each marker with its
    escaped value, or "(unknown)" when the caller did not supply it.

    A slot named in `raw_names` is inserted VERBATIM when its value is a
    str -- it is already-escaped html the caller built (e.g. the unit's
    own <a> around the same uid). Every other slot still goes through
    esc(), and a raw slot whose value is not a str falls back to esc()
    too, so no code path can ever emit unescaped repo data. Never raises."""
    try:
        out = template
        for name in slot_names:
            out = out.replace("{" + name + "}", "\x00" + name + "\x00")
        for name in slot_names:
            marker = "\x00" + name + "\x00"
            if name in slots and slots[name] is not None:
                v = slots[name]
                val = v if (name in raw_names and isinstance(v, str)) else esc(v)
            else:
                val = "(unknown)"
            out = out.replace(marker, val)
        return out
    except Exception:
        return template


def sentence(key, direction="outbound", **slots):
    """Fill the template. Every slot value goes through esc(). Slot
    substitution is str.replace over the literal _SLOT_NAMES tokens (never
    .format), so a brace inside hostile data cannot break it. Any token
    the caller did not supply is replaced with "(unknown)". The noun that
    follows {n} in the calls template is chosen here from {n} with
    count_word, "site" at one and "sites" at every other count or when {n}
    is missing. Never raises."""
    try:
        e = entry(key)
        if direction not in ("outbound", "inbound"):
            direction = "outbound"
        template = e["outbound_template"] if direction == "outbound" else e["inbound_template"]
        slots = dict(slots, site_word=count_word(slots.get("n"), "site", "sites"))
        return _fill(template, _SLOT_NAMES, slots)
    except Exception:
        return entry("unknown")["outbound_template"]


# ---------------------------------------------------------------------------
# Route sentences -- NOT in EDGE_KINDS. Standalone templates filled by
# the SAME _fill mechanism, so hostile data can never recurse.
# ---------------------------------------------------------------------------

ROUTE_SENTENCE_DECORATOR = ("{A} serves {method} {path} — declared by the "
                            "{via} decorator at line {n}.")
ROUTE_SENTENCE_EXPRESS   = ("{A} handles {method} {path} — registered on the "
                            "{via} object at line {n}.")
_ROUTE_SLOT_NAMES = ("A", "method", "path", "via", "n")
ROUTE_SENTENCE_STYLE = {"express_pack": "express"}

ROUTE_SENTENCE_FILE = ("{A} IS the route {path} — this framework routes by file "
                       "location, so the path is the file's address.")
# One map, so a style is a lookup rather than a chain of ifs. "decorator"
# is the fallback for EVERY unknown style.
ROUTE_SENTENCE_TEMPLATES = {
    "decorator": ROUTE_SENTENCE_DECORATOR,
    "express": ROUTE_SENTENCE_EXPRESS,
    "file": ROUTE_SENTENCE_FILE,
}
# Further pack->style rows. ROUTE_SENTENCE_STYLE above is pinned byte for byte
# by the tests, so the rows for any other pack sit here, consulted after it;
# route_style_for reads both.
ROUTE_SENTENCE_STYLE_EXTRA = {"nextjs_pack": "file"}


def route_sentence(style, uid_html=None, **slots):
    """Every slot escaped, missing slot -> "(unknown)", never raises --
    sentence()'s exact posture. An unknown style falls back to the
    decorator voice.

    `uid_html`, when given, becomes {A} VERBATIM -- it is the row's own
    already-escaped <a> around the same uid, so the row names its unit ONCE
    (the sentence's own subject IS the link) instead of printing a separate
    chip and then repeating the uid. Without it {A} is whatever the caller
    passed, escaped like every other slot."""
    template = ROUTE_SENTENCE_TEMPLATES.get(style, ROUTE_SENTENCE_DECORATOR)
    raw = ()
    if uid_html is not None:
        slots = dict(slots, A=uid_html)
        raw = ("A",)
    return _fill(template, _ROUTE_SLOT_NAMES, slots, raw_names=raw)


def route_style_for(pack_name):
    if pack_name in ROUTE_SENTENCE_STYLE:
        return ROUTE_SENTENCE_STYLE[pack_name]
    return ROUTE_SENTENCE_STYLE_EXTRA.get(pack_name, "decorator")


ROUTE_UNKNOWN_SENTENCE = ("{A} declares a route at line {n} whose {why} — which "
                          "URL it serves is not statically known.")
_ROUTE_UNKNOWN_SLOT_NAMES = ("A", "n", "why")

# The methods-unknown case is NOT "which URL it serves is not statically
# known" -- the pack parsed the path literal successfully, so the URL IS
# known exactly. Only the HTTP method set is unknown, so it gets its own
# template that says that, and surfaces the path the URL_SENTENCE would
# otherwise leave the reader never seeing anywhere.
ROUTE_UNKNOWN_METHODS_SENTENCE = ("{A} declares a route to {path} at line {n} whose "
                                  "{why} — which HTTP methods it answers is not "
                                  "statically known.")
_ROUTE_UNKNOWN_METHODS_SLOT_NAMES = ("A", "n", "why", "path")

# The unparseable-declaration case is neither of the above: the pack never
# got far enough to read a path OR a methods list, because the declaration
# itself never closed. Saying "whose {why} — which URL it serves is not
# statically known" would be false comfort (it implies everything BUT the
# URL was read); this template says plainly that the read stopped partway
# and quotes the reason, in the same "shown honestly rather than guessed"
# voice EDGE_KINDS["unknown"] uses. DIALECT_UNKNOWN_CALL's
# own prose is baked into the template rather than filled as a {why} slot
# (the same posture the EDGE_KINDS templates take toward their own
# static punctuation, e.g. table/ddl's "table's") -- this is the ONE why-
# value that ever reaches this branch (the branch condition below IS the
# equality check), and baking it keeps its apostrophe a literal apostrophe
# rather than an escaped slot value, since this text is fixed, trusted,
# code-authored prose, never data read from a scanned repository.
ROUTE_UNKNOWN_UNPARSEABLE_SENTENCE = ("{A} declares a route at line {n} that this scan "
                                      "could not read to the end — the declaration's "
                                      "parentheses do not close in this file; shown "
                                      "honestly rather than guessed.")
_ROUTE_UNKNOWN_UNPARSEABLE_SLOT_NAMES = ("A", "n")


# ---------------------------------------------------------------------------
# ALIAS -> IDENTITY, the RESOLUTION half -- module_spec (a literal python
# import spec dialects.contract.py_import_maps read off a mounting file's
# own text) -> a real uid. Lives HERE, in the map's own package, because
# `ambit_map` imports no `ambitgraph`: this is a declared BY-VALUE mirror
# of ambitgraph/edges.py's own resolution logic, kept independently and
# drift-tested against it (tests/test_registry_import_roots_mirror.py).
#
# `ambit_map` imports no `ambitgraph` (orchestrate.py's own wall, "ambit_map
# imports no ambitgraph"), so this is a BY-VALUE mirror of
# ambitgraph/edges.py's own `_resolve_python_import` / `_resolve_python_
# target` / `_python_relative_base` -- same two laws, same never-guess
# completions (a literal match, or one of `.py`/`/__init__.py` -- nothing
# else), same fail-closed posture on an escape past the manifest root.
# Never file I/O; pure over the `known_uids` set already handed to it.
#
# An absolute spec resolves through the SAME EVIDENCE LADDER edges.py's own
# absolute-spec resolution uses (see _py_resolve_absolute below) -- the ''
# root wins outright whenever it resolves, so a mount that resolves under
# '' resolves to that same target regardless of what other roots exist. A
# naive "an absolute spec resolves from the manifest root" is true only of
# the '' root and false of the whole domain once edges.py derives further
# roots (backend/-, src/-layout, ...) from the scan itself. A relative
# spec's law (hops parent directories from the IMPORTER's own package
# directory) is separate and simpler.
#
# The ladder DRAWS on only two tiers -- '' resolves, or the mounting file's
# OWN derived root resolves (position evidence); any OTHER root resolving
# (one, or several) is HELD, not drawn -- uniqueness alone was never
# evidence, only position is. See _py_resolve_absolute.
# ---------------------------------------------------------------------------


def _py_relative_base(uid, level):
    """The directory `level` dot-hops up from `uid`'s own directory --
    level 1 (one leading dot) is that same directory, each further dot
    one more hop up. None when the hop count runs past the manifest root
    -- an escape attempt fails closed, never guessed at."""
    if not isinstance(uid, str):
        return None
    norm = uid.replace("\\", "/")
    parts = [p for p in norm.rsplit("/", 1)[0].split("/") if p] if "/" in norm else []
    hops = level - 1
    if hops > len(parts):
        return None
    if hops:
        parts = parts[: len(parts) - hops]
    return "/".join(parts)


def _py_resolve_target(candidate_path, known_uids):
    """A literal match, or one of the two Python extension completions
    (`.py`, `/__init__.py`) against `known_uids` -- nothing else, never
    guessed."""
    if not candidate_path:
        return ("__init__.py", True) if "__init__.py" in known_uids else ("", False)
    for candidate in (candidate_path, candidate_path + ".py", candidate_path + "/__init__.py"):
        if candidate in known_uids:
            return candidate, True
    return candidate_path, False


# ---------------------------------------------------------------------------
# A BY-VALUE mirror of ambitgraph/edges.py's own derive_import_roots /
# _importer_own_root / the evidence-ladder absolute-spec walk -- `ambit_map`
# imports no `ambitgraph` (orchestrate.py's own wall), so this second copy
# exists on purpose, over the SAME known_uids set, same never-guess
# completions, same two-tier-draws-the-rest-holds precedence. A divergence
# between the two copies is caught by
# tests/test_registry_import_roots_mirror.py, which imports BOTH sides and
# asserts behavioral equality on a shared fixture set -- so drift here fails
# the build rather than letting the mount lane resolve absolute specs from
# the manifest root alone while edges.json's own
# coverage.python_import_roots names the real roots the SAME scan tried.
# ---------------------------------------------------------------------------


def _py_package_chain_has_init(d, known_uids):
    """BY-VALUE mirror of ambitgraph/edges.py's own _package_chain_has_init
    -- same ancestor walk, same law."""
    node = d
    while True:
        marker = f"{node}/__init__.py" if node else "__init__.py"
        if marker in known_uids:
            return True
        if not node:
            return False
        node, _, _ = node.rpartition("/")


def derive_py_import_roots(known_uids):
    """BY-VALUE mirror of ambitgraph/edges.py's own derive_import_roots --
    '' always first and unconditional, then every other qualifying
    directory D (contains a top-level package as an immediate child;
    neither D nor any ancestor of D carries its own __init__.py),
    sorted. Pure over `known_uids`; never touches disk, never reads
    config -- the identical posture edges.py's own version documents."""
    others = set()
    for uid in known_uids:
        if not isinstance(uid, str):
            continue
        norm = uid.replace("\\", "/")
        if not norm.endswith("/__init__.py"):
            continue
        parent = norm[: -len("/__init__.py")]
        d, sep, _c = parent.rpartition("/")
        if not sep:
            d = ""
        if not _py_package_chain_has_init(d, known_uids):
            others.add(d)
    others.discard("")
    return ("",) + tuple(sorted(others))


def _py_importer_own_root(uid, roots):
    """BY-VALUE mirror of ambitgraph/edges.py's own _importer_own_root."""
    if not isinstance(uid, str):
        return None
    candidates = [r for r in roots if r and (uid == r or uid.startswith(r + "/"))]
    if not candidates:
        return None
    return max(candidates, key=len)


def _py_resolve_absolute(remainder_path, mounting_uid, known_uids):
    """BY-VALUE mirror of ambitgraph/edges.py's own evidence-ladder walk
    (the absolute-spec branch of _resolve_python_import): (i) '' wins
    outright if it resolves; (ii) else the mounting file's own derived root
    wins if it resolves -- these two tiers are POSITION evidence, the only
    kind this ladder draws an edge on; (iii) anything else that resolves
    (one other root, or several) is HELD, never drawn -- uniqueness alone is
    not evidence, only position is, so an importer with no derived root of
    its own gets no edge into some OTHER project's root, unique match or
    not."""
    resolved0, ok0 = _py_resolve_target(remainder_path, known_uids)
    if ok0:
        return resolved0, True
    roots = derive_py_import_roots(known_uids)
    other_hits = []
    for root in roots:
        if not root:
            continue
        candidate = f"{root}/{remainder_path}"
        resolved, ok = _py_resolve_target(candidate, known_uids)
        if ok:
            other_hits.append((root, resolved))
    if not other_hits:
        return remainder_path, False
    importer_root = _py_importer_own_root(mounting_uid, roots)
    if importer_root is not None:
        for root, resolved in other_hits:
            if root == importer_root:
                return resolved, True
    # HELD, not drawn -- see the module-level ladder note above.
    return remainder_path, False


def resolve_py_module_spec(module_spec, mounting_uid, known_uids):
    """(uid, ok) for a LITERAL python module_spec (leading dots plus a
    dotted module path, exactly as dialects.contract.py_import_maps
    encoded it) against `known_uids` -- an absolute spec (no leading dot)
    resolves through the SAME derived-import-root evidence ladder
    ambitgraph/edges.py's own absolute-spec resolution uses (by-value
    mirror, above); a
    relative spec (one or more leading dots) hops parent directories from
    `mounting_uid`'s own package directory. Never raises; a malformed
    spec or an escape past the manifest root answers ("", False) /
    (spec, False), never a guess."""
    try:
        if not isinstance(module_spec, str) or not module_spec:
            return "", False
        i = 0
        n = len(module_spec)
        while i < n and module_spec[i] == ".":
            i += 1
        level = i
        remainder = module_spec[i:]
        remainder_path = remainder.replace(".", "/")
        if level == 0:
            return _py_resolve_absolute(remainder_path, mounting_uid, known_uids)
        base = _py_relative_base(mounting_uid, level)
        if base is None:
            return remainder_path, False
        candidate = "/".join(p for p in (base, remainder_path) if p)
        return _py_resolve_target(candidate, known_uids)
    except Exception:
        return "", False


# EDGE_KINDS["unresolved"]'s own template ("{A} names a target this scan
# never read...") is FALSE for an import HELD on the cross-root tier of its
# language's own evidence ladder (ambitgraph/edges.py's ladder for Python)
# -- the scan read a matching file, under a root this importer does not
# itself sit under, and holds rather than draws, never guessing that this
# file's runtime sys.path would actually include that other root. Rendered
# instead of EDGE_KINDS["unresolved"] whenever the underlying
# UnresolvedRef.reason == "cross_root_import_held", through
# unresolved_reason_sentence below -- one dispatch shared by every caption
# site, so this sentence is what tells the reader the target WAS read,
# under another root, rather than the plain "could not resolve" a
# generic unresolved note would say.
#
# The sentence names NO language: the java ladder's cross-root tier reuses
# this exact same reason token for a java-sourced hold, never a java-named
# twin.
#
# Wording: finding first, action named, reason last in the reader's terms.
# The reason is stated because
# "held" alone reads as a shortfall while the reason reads as the product --
# the scan never guesses that this file's runtime path includes that other
# root. "Nothing in the code says" keeps the subject on what was READ
# (instrument, not world).
CROSS_ROOT_IMPORT_HELD_SENTENCE = (
    "{A} names {raw} — a matching file exists, but only under a root this "
    "file does not sit in. Held, not drawn: nothing in the code says that "
    "root is on the path when this runs.")
_CROSS_ROOT_IMPORT_HELD_SLOT_NAMES = ("A", "raw")


def cross_root_import_held_sentence(A, raw):
    return _fill(CROSS_ROOT_IMPORT_HELD_SENTENCE,
                 _CROSS_ROOT_IMPORT_HELD_SLOT_NAMES, {"A": A, "raw": raw})


# The two java import-ladder unresolved_reason tokens ("machine tokens are
# interfaces"): "wildcard_import" (`import com.foo.*;`) and
# "importer_root_underivable" (a default-package or root-mismatched file,
# whose own imports can never be tested against another file's derived root,
# per root(file) = uid_dir - package_path). EDGE_KINDS["unresolved"]'s own
# template ("{A} names a target this scan never read...") is FALSE for
# both, the same way it is false for cross_root_import_held above: a
# wildcard names a real PACKAGE this scan did read files under (never a
# single file, so never a guessable target), and an underivable-root
# file's import is refused for a reason that has nothing to do with
# whether some target file was ever read. Rendered instead of
# EDGE_KINDS["unresolved"] whenever the underlying UnresolvedRef.reason
# equals one of these two tokens (unresolved_reason_sentence below, the
# same dispatch cross_root_import_held_sentence above rides, serving
# every caption site).
WILDCARD_IMPORT_SENTENCE = (
    # The verb is "names", not "imports" -- every OTHER
    # quarantine-side sentence in this module uses "names" deliberately
    # (EDGE_KINDS["unresolved"]: "{A} names a target this scan never
    # read..."; CROSS_ROOT_IMPORT_HELD_SENTENCE and
    # IMPORTER_ROOT_UNDERIVABLE_SENTENCE just above/below: "{A} names
    # {raw} —..."), the resolved-edge verb "imports" belongs on a DRAWN
    # edge's own sentence, never on a quarantine chip's.
    "{A} names {raw} — a wildcard import names a package, not a single "
    "file: no one target is guessed for it.")
_WILDCARD_IMPORT_SLOT_NAMES = ("A", "raw")


def wildcard_import_sentence(A, raw):
    return _fill(WILDCARD_IMPORT_SENTENCE, _WILDCARD_IMPORT_SLOT_NAMES, {"A": A, "raw": raw})


IMPORTER_ROOT_UNDERIVABLE_SENTENCE = (
    "{A} names {raw} — this file's own package root could not be derived, "
    "so its imports are never tested against another file's root; held out "
    "of the map, never guessed.")
_IMPORTER_ROOT_UNDERIVABLE_SLOT_NAMES = ("A", "raw")


def importer_root_underivable_sentence(A, raw):
    return _fill(IMPORTER_ROOT_UNDERIVABLE_SENTENCE, _IMPORTER_ROOT_UNDERIVABLE_SLOT_NAMES,
                 {"A": A, "raw": raw})


# The C include lane's four reason tokens, one sentence each -- the same
# dispatch the three above ride. EDGE_KINDS["unresolved"]'s own template
# ("{A} names a target this scan never read...") is false for all four:
# an angle include is HELD, never searched for; a quoted system header is
# the toolchain's to find; an absent target may sit in a directory this
# scan excludes, which is a scope fact, not an unread file; and the last
# names a file this scan DID read and refused to draw for position. Each
# sentence says which of those it is, in the same words the run's own
# coverage sentence uses, so the chip and the disclosure never disagree.
C_ANGLE_INCLUDE_HELD_SENTENCE = (
    "{A} names {raw} in angle brackets — the toolchain search path decides "
    "what that reaches, so the connection is held rather than drawn: a name "
    "matching inside this scan is not evidence the compiler reached that "
    "file.")
_C_ANGLE_INCLUDE_HELD_SLOT_NAMES = ("A", "raw")


def c_angle_include_held_sentence(A, raw):
    return _fill(C_ANGLE_INCLUDE_HELD_SENTENCE,
                 _C_ANGLE_INCLUDE_HELD_SLOT_NAMES, {"A": A, "raw": raw})


C_QUOTED_INCLUDE_SYSTEM_SENTENCE = (
    "{A} names {raw} — a C standard library header, resolved by the "
    "toolchain search path rather than by position. Held, not an error "
    "row: imported third-party code quotes its own system headers.")
_C_QUOTED_INCLUDE_SYSTEM_SLOT_NAMES = ("A", "raw")


def c_quoted_include_system_sentence(A, raw):
    return _fill(C_QUOTED_INCLUDE_SYSTEM_SENTENCE,
                 _C_QUOTED_INCLUDE_SYSTEM_SLOT_NAMES, {"A": A, "raw": raw})


C_QUOTED_INCLUDE_ABSENT_SENTENCE = (
    "{A} names {raw} — this scan holds no candidate for it anywhere: the "
    "target is generated at build time, or it lives in a directory this "
    "scan excludes, or it is a header from outside this repository that "
    "the C standard list does not name.")
_C_QUOTED_INCLUDE_ABSENT_SLOT_NAMES = ("A", "raw")


def c_quoted_include_absent_sentence(A, raw):
    return _fill(C_QUOTED_INCLUDE_ABSENT_SENTENCE,
                 _C_QUOTED_INCLUDE_ABSENT_SLOT_NAMES, {"A": A, "raw": raw})


C_QUOTED_INCLUDE_UNRESOLVED_SENTENCE = (
    "{A} names {raw} — this scan does hold a file for it, but position "
    "does not license the edge: a one-segment name is licensed only from "
    "the including directory, and a multi-segment path must end exactly "
    "one file in the scan.")
_C_QUOTED_INCLUDE_UNRESOLVED_SLOT_NAMES = ("A", "raw")


def c_quoted_include_unresolved_sentence(A, raw):
    return _fill(C_QUOTED_INCLUDE_UNRESOLVED_SENTENCE,
                 _C_QUOTED_INCLUDE_UNRESOLVED_SLOT_NAMES, {"A": A, "raw": raw})


def unresolved_reason_sentence(reason, A, raw):
    """The reason-token dispatch every unresolved-ref caption site shares
    (graph.py's _quarantine_note, unitpage.py's connections panel): maps
    an UnresolvedRef.reason machine token to its own sentence, already
    slot-filled and escaped by _fill; "" for a ref carrying no
    distinguishing reason, so a caller keeps its generic wording for that
    case. One dispatch, one origin -- a token can never render on one
    page and fall through to the generic caption on another."""
    if reason == "cross_root_import_held":
        return cross_root_import_held_sentence(A=A, raw=raw)
    if reason == "wildcard_import":
        return wildcard_import_sentence(A=A, raw=raw)
    if reason == "importer_root_underivable":
        return importer_root_underivable_sentence(A=A, raw=raw)
    if reason == "c_angle_include_held":
        return c_angle_include_held_sentence(A=A, raw=raw)
    if reason == "c_quoted_include_unresolved_system":
        return c_quoted_include_system_sentence(A=A, raw=raw)
    if reason == "c_quoted_include_unresolved_absent":
        return c_quoted_include_absent_sentence(A=A, raw=raw)
    if reason == "c_quoted_include_unresolved":
        return c_quoted_include_unresolved_sentence(A=A, raw=raw)
    return ""


# EDGE_KINDS["route/mount"]'s own epistemic text claims an
# unresolved mount's "fact still stands wherever the route board already
# shows it" -- this sentence is what makes that claim true: a note on the
# SAME route board a resolved mount's edge would use, naming the mount's own
# facts (router, prefix, line) without guessing a target for it.
MOUNT_UNRESOLVED_SENTENCE = ("{A} mounts {router} under the prefix {prefix} at line {n} — its "
                             "target does not resolve to a file this scan can name (an "
                             "unincluded file, a router this scan does not capture as a "
                             "symbol, or an ambiguous match), so no edge is drawn — shown "
                             "honestly rather than guessed.")
_MOUNT_UNRESOLVED_SLOT_NAMES = ("A", "router", "prefix", "n")

# The SAME unresolved-mount disclosure, worded for a root mount (no prefix=
# keyword at all) -- "under the prefix {prefix}" would render a blank for a
# root mount's empty prefix; this says "with no prefix given at the mount
# call" instead, never a blank.
#
# It deliberately does NOT say "at the application root" -- that would claim
# a RUNTIME URL-space fact from the mere ABSENCE of a prefix= keyword at the
# call site. FastAPI and Flask both also let the prefix live on the
# router/blueprint CONSTRUCTOR instead (`APIRouter(prefix="/items")`,
# `Blueprint(..., url_prefix="/items")`) -- a first-class, common idiom --
# in which case the mount is not at the root at all. This sentence states
# only what was actually read: no prefix keyword at THIS call. Never a guess
# about the resulting URL space.
MOUNT_UNRESOLVED_ROOT_SENTENCE = ("{A} mounts {router} with no prefix given at the mount call, "
                                  "at line {n} — its "
                                  "target does not resolve to a file this scan can name (an "
                                  "unincluded file, a router this scan does not capture as a "
                                  "symbol, or an ambiguous match), so no edge is drawn — shown "
                                  "honestly rather than guessed.")
_MOUNT_UNRESOLVED_ROOT_SLOT_NAMES = ("A", "router", "n")


def mount_unresolved_sentence(uid, router_name, prefix, line, root=False):
    """`root=False` (the default) is byte-identical to the prefixed form.
    `root=True` uses the root-mount wording instead of "under the
    prefix {prefix}" -- `prefix` is then ignored (it is "" for a root
    mount, and this sentence never renders a blank)."""
    if root:
        return _fill(MOUNT_UNRESOLVED_ROOT_SENTENCE, _MOUNT_UNRESOLVED_ROOT_SLOT_NAMES,
                     {"A": uid, "router": router_name, "n": line})
    return _fill(MOUNT_UNRESOLVED_SENTENCE, _MOUNT_UNRESOLVED_SLOT_NAMES,
                 {"A": uid, "router": router_name, "prefix": prefix, "n": line})


# The RESOLVED route/mount hover sentence for a root mount --
# EDGE_KINDS["route/mount"]'s own template (used verbatim
# for a prefixed mount) says "under the prefix {prefix}"; this standalone
# twin says "with no prefix given at the mount call" instead, never a blank
# prefix.
#
# See MOUNT_UNRESOLVED_ROOT_SENTENCE above for why "at the application root"
# would be a false claim whenever the router/blueprint's own constructor
# carries a literal prefix -- this sentence likewise states only what was
# read at the mount call, never the inferred runtime URL space.
MOUNT_ROOT_SENTENCE = ("{A} mounts the router declared in {B} with no prefix given at the "
                       "mount call — "
                       "a runtime app.use()/include_router()/register_blueprint() call, "
                       "not a static include.")
_MOUNT_ROOT_SLOT_NAMES = ("A", "B")


def mount_root_sentence(A, B):
    return _fill(MOUNT_ROOT_SENTENCE, _MOUNT_ROOT_SLOT_NAMES, {"A": A, "B": B})


def route_unknown_sentence(uid, line, why, path=""):
    """`path` is the never-guess UnknownSite's own `.path` -- "" for a
    site whose URL is genuinely unknown or whose declaration never closed
    (both default/unparseable templates), non-empty ONLY for the
    methods-unknown case, where the path was already parsed successfully
    and deserves its own template + slot rather than being hidden from the
    reader. `why` picks the template: DIALECT_UNKNOWN_CALL always gets the
    unparseable template (checked first -- an unparseable declaration can
    never also carry a known path), DIALECT_UNKNOWN_ROUTE_METHODS with a
    path gets the methods template, everything else falls back to the
    default path-unknown template."""
    if why == DIALECT_UNKNOWN_CALL:
        return _fill(ROUTE_UNKNOWN_UNPARSEABLE_SENTENCE, _ROUTE_UNKNOWN_UNPARSEABLE_SLOT_NAMES,
                     {"A": uid, "n": line})
    if why == DIALECT_UNKNOWN_ROUTE_METHODS and path:
        return _fill(ROUTE_UNKNOWN_METHODS_SENTENCE, _ROUTE_UNKNOWN_METHODS_SLOT_NAMES,
                     {"A": uid, "n": line, "why": why, "path": path})
    return _fill(ROUTE_UNKNOWN_SENTENCE, _ROUTE_UNKNOWN_SLOT_NAMES,
                 {"A": uid, "n": line, "why": why})


# ---------------------------------------------------------------------------
# Fixed prose constants
# ---------------------------------------------------------------------------

# UNIT_STORY is composed from several composable clauses, never one
# language-naming template -- no unit's story may ever claim
# "JSP"/"Java"/"Python and JS", languages this scan may never have scanned.
# Every zero clause is OMITTED by unit_story() below, never printed as a
# bare 0. The `noun(s)` markers in the clauses below are resolved by
# unit_story() through inflect_counts; the {line_word}, {file_word} and
# {point_word} slots are chosen there with count_word, since a verb has no
# marker.
UNIT_STORY_LEAD = "{name} — {lang}, {lines} {line_word}"
UNIT_STORY_LEAD_NOLANG = "{name} — {lines} {line_word}"
# This states only what the scan READ, never what the file HOLDS -- a
# file can hold symbols this scan's own grammar gaps left unread (a
# method inside an anonymous class body, an annotation type's own
# elements), so a
# completeness claim here would be false next to those gaps. Same posture
# UNIT_STORY_NO_SYMS already takes at zero ("the scan could name no
# functions or classes in it").
UNIT_STORY_HOLDS = "the scan read {parts}"
UNIT_STORY_FNS = "{n} function(s)"
UNIT_STORY_CLASSES = "{n} class(es)"
# A unit whose symbols are all a kind other than function/method/class (a
# SQL table/index/trigger/sql_function, a TS interface/type/const...) gets
# this holds-clause rather than UNIT_STORY_NO_SYMS, because "Blocks -- what
# the scan read" renders those symbols two panels below and an absence claim
# would be disproved on the same page. UNIT_STORY_NO_SYMS fires iff
# len(u.symbols) == 0, never merely f + c == 0: unit_story()'s `other`
# parameter (len(symbols) - f - c) carries the rest.
UNIT_STORY_OTHER = "{n} other named symbol(s)"
UNIT_STORY_TABLES = "touches {n} table(s)"
UNIT_STORY_INBOUND = "{n} {file_word} {point_word} at it"
UNIT_STORY_NO_SYMS = "the scan could name no functions or classes in it"
UNIT_STORY_DAMAGED = ("the edge planes did not load, so what it touches and "
                       "what points at it are unknown")
STALENESS = "code read {age} ago — the map rebuilds when your files change."
WIDEN_LABEL = "show all"
# The visibility chip's display words: the record's own captured word,
# verbatim, with ONE display mapping -- "package", Java's bare default,
# reads as nothing to a stranger, so its display form is
# "package-private"; the record value itself is never rewritten.
SYM_VISIBILITY_DISPLAY_PACKAGE = "package-private"


def sym_visibility_label(visibility):
    """The display word for a symbol's captured visibility (the chip
    unitpage.py renders beside the signature on java-namespace unit
    pages). Returns the record's own word, except "package" ->
    SYM_VISIBILITY_DISPLAY_PACKAGE; "" stays ""."""
    if visibility == "package":
        return SYM_VISIBILITY_DISPLAY_PACKAGE
    return visibility
MEASURED = "measured by {name} v{version}"
MEASURED_ABSENT = "measured — this run's artifact did not name its instrument"
STALENESS_UNKNOWN = "code read at an unknown time — this run's artifact carries no readable timestamp."
STALENESS_FUTURE = "code read at a timestamp later than now — this run's clock and yours disagree."
# An anchor for edges.CALL_GRAPH_BLIND_SENTENCE: only its stable leading
# prefix, not a verbatim copy of the whole sentence, so the clauses that
# follow it (such as the Python bare-name clause) can change without the
# anchor losing the sentence.
CALL_BLIND_MATCH = "call sites are read for the JSP/Java namespace"


def _pos(n):
    return isinstance(n, int) and not isinstance(n, bool) and n > 0


def unit_story(name, lang, lines, f, c, t, inbound, edges_damaged=False, other=0,
               class_word=UNIT_STORY_CLASSES):
    """One sentence, no language-specific CLAUSE ever. `class_word` is the
    one language-shaped choice, and it is the caller's: the type-count
    bucket is filled under a per-language gate that lives there, and a
    language with no classes must not have its types counted under that
    word. The default is the "class(es)" wording every non-C page renders,
    so a caller that never passes it gets that sentence.

    Every zero clause is
    OMITTED by the builder -- never a bare 0. `edges_damaged` replaces the
    touches/inbound clauses with one honest "unknown" clause instead of a
    false zero. `other` is every symbol counted
    neither as a function/method nor a class -- a table, an index, a
    trigger, a sql_function, an interface, a type, a const... -- so
    UNIT_STORY_NO_SYMS renders iff f == c == other == 0, which is
    iff len(u.symbols) == 0 when the caller passes other correctly. A unit
    with ONLY non-fn/class symbols says "the scan read N other named
    symbols" rather than claiming the scan named none.

    Every count clause reads its own count: a clause written with a
    `noun(s)` marker (the functions, classes, other symbols and tables, and
    a caller's own class_word) is resolved by inflect_counts as soon as its
    number is placed, before any repository name joins the sentence, so the
    resolver never reads a name; the line count and the inbound clause,
    whose verb agrees with its count, are worded by count_word."""
    holds_parts = []
    if _pos(f):
        holds_parts.append(inflect_counts(UNIT_STORY_FNS.format(n=f)))
    if _pos(c):
        holds_parts.append(inflect_counts(class_word.format(n=c)))
    if _pos(other):
        holds_parts.append(inflect_counts(UNIT_STORY_OTHER.format(n=other)))
    segments = []
    if holds_parts:
        segments.append(UNIT_STORY_HOLDS.format(parts=" and ".join(holds_parts)))
    else:
        segments.append(UNIT_STORY_NO_SYMS)
    if edges_damaged:
        segments.append(UNIT_STORY_DAMAGED)
    else:
        if _pos(t):
            segments.append(inflect_counts(UNIT_STORY_TABLES.format(n=t)))
        if _pos(inbound):
            segments.append(UNIT_STORY_INBOUND.format(
                n=inbound, file_word=count_word(inbound, "file", "files"),
                point_word=count_word(inbound, "points", "point")))
    lead_tmpl = UNIT_STORY_LEAD if lang else UNIT_STORY_LEAD_NOLANG
    lead = lead_tmpl.format(name=esc(name), lang=esc(lang), lines=esc(lines),
                            line_word=count_word(lines, "line", "lines"))
    # The lead (subject: the file) and the first segment (subject: the
    # scan) are two independent clauses -- "; " joins them the same way
    # it joins every later segment, whether or not the scan found
    # anything to hold.
    return lead + "; " + "; ".join(segments) + "."


def measured(instrument):
    if not isinstance(instrument, dict):
        return MEASURED_ABSENT
    name = instrument.get("name")
    version = instrument.get("version")
    if not name or not version:
        return MEASURED_ABSENT
    return MEASURED.format(name=esc(name), version=esc(version))


# ---------------------------------------------------------------------------
# age_phrase
# ---------------------------------------------------------------------------


def _parse_ts(s):
    if not isinstance(s, str) or not s:
        return None
    try:
        dt = datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ")
    except (ValueError, TypeError):
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except (ValueError, TypeError):
            return None
    if dt.tzinfo is not None:
        off = dt.utcoffset()
        if off is not None:
            dt = dt - off
        dt = dt.replace(tzinfo=None)
    return dt


def _duration_phrase(total_seconds):
    """An age in whole minutes, hours or days, its unit read by its count ("1 hour", "2 hours")."""
    if total_seconds < 60:
        return "less than a minute"
    minutes = int(total_seconds // 60)
    if minutes < 60:
        return "{0} {1}".format(minutes, count_word(minutes, "minute", "minutes"))
    hours = int(total_seconds // 3600)
    if hours < 48:
        return "{0} {1}".format(hours, count_word(hours, "hour", "hours"))
    days = int(total_seconds // 86400)
    return "{0} {1}".format(days, count_word(days, "day", "days"))


def age_phrase(generated_at, now_iso):
    """-> (state, sentence). state is "ok" | "unknown" | "future".
    Reads NO clock; both timestamps are arguments."""
    g = _parse_ts(generated_at)
    n = _parse_ts(now_iso)
    if g is None or n is None:
        return ("unknown", STALENESS_UNKNOWN)
    delta_seconds = (n - g).total_seconds()
    if delta_seconds < 0:
        return ("future", STALENESS_FUTURE)
    return ("ok", STALENESS.format(age=_duration_phrase(delta_seconds)))




# ---------------------------------------------------------------------------
# Href helpers (the join law)
# ---------------------------------------------------------------------------


def href_unit(uid):
    """THE one place a unit link target is spelled -- the real node page,
    /unit?u=. href_seed_unit is the GRAPH RESEED shape and stays its own
    spelling: the unit/table pages' "See it on the Graph" chip uses
    href_seed_unit/href_seed_table directly, the ABSOLUTE reseed shape,
    since a reseed link and a plain graph link are the same address while
    /graph is query-first and hash-free."""
    return "/unit?u={0}".format(esc(quote(str(uid), safe="")))


def href_table(name):
    """THE one place a table link target is spelled -- /table?t=. A Graph
    link to a table uses href_seed_table (see href_unit's docstring)."""
    return "/table?t={0}".format(esc(quote(str(name), safe="")))


def href_unit_all(uid):
    return href_unit(uid) + "&amp;all=1"


def href_table_all(name):
    """Unlike href_unit_all (whose "u" query key IS already one of
    serve._UNCAP_KEYS, so "&all=1" alone reproduces the ("u", uid) pair),
    the table page's widen key is "tables", not "t" -- this link must also
    carry "&tables=<name>" so serve.route's ?all=1 parse actually forms the
    ("tables", name) pair library._cut expects."""
    return href_table(name) + "&amp;all=1&amp;tables={0}".format(esc(quote(str(name), safe="")))


def href_table_client_all(name):
    """The client-API rows panel's OWN widen link -- rides the ("tables",
    "client-<name>") uncap pair _client_api_rows_panel's own _cut call
    produces (the same "client-" + name key it already passed to _cut),
    distinct from href_table_all's ("tables", name) pair for the
    readers/writers rosters on the SAME table page (CAPPED-LIST convention:
    a cut list needs its own widen affordance)."""
    return href_table(name) + "&amp;all=1&amp;tables=client-{0}".format(esc(quote(str(name), safe="")))


def href_family_all(key, group_key):
    """The family board's per-DIRECTORY-GROUP widen link -- rides the
    existing ("board", group_key) uncap pair (serve._UNCAP_KEYS already
    carries "board"); no new uncap key is introduced."""
    return "/library?f={0}&amp;all=1&amp;board={1}".format(
        esc(quote(str(key), safe="")), esc(quote(str(group_key), safe="")))


def href_family_widen(key, uncap_target):
    """The board-routes / board-supabase panels' OWN widen link: rides the
    existing (uncap_target, key) pair the `_cut(..., "routes", key)`
    / `_cut(..., "supabase", key)` calls already produce (`uncap_target` is
    "routes" or "supabase", both already in serve._UNCAP_KEYS) -- distinct
    from `href_family_all` above, whose key is a DIRECTORY group, not the
    family key itself."""
    q = esc(quote(str(key), safe=""))
    return "/library?f={0}&amp;all=1&amp;{1}={2}".format(
        q, esc(quote(str(uncap_target), safe="")), q)


def _pos_int(v, default=1):
    if isinstance(v, bool) or not isinstance(v, int) or v <= 0:
        return default
    return v


def href_editor(repo_root, uid, line=1):
    """A vscode://file/ URI -- the ONE href in this whole product that may
    carry an absolute filesystem path. `repo_root` is a plain string the
    server computed once (serve.MapState.repo_root); this function does no
    filesystem I/O of its own. Backslashes are normalised to forward
    slashes so a Windows root still produces a valid URI."""
    root = str(repo_root).replace("\\", "/").rstrip("/")
    path = root + "/" + str(uid)
    return "vscode://file/{0}:{1}".format(
        esc(quote(path, safe="/:")), esc(_pos_int(line, 1)))


def href_widen(target, key="", lens="library"):
    t = esc(target)
    route = "#/{0}".format(lens)
    if key:
        return "?all=1&amp;{0}={1}{2}".format(t, esc(quote(str(key), safe="")), route)
    return "?all=1&amp;{0}=1{1}".format(t, route)


def uncap_pair(target, key=""):
    """The (target, key) pair href_widen(target, key) MEANS -- the same two
    arguments _cap() already receives. One spelling for the producer
    (href_widen's rendered link), the consumer (serve.route's ?all=1 parse)
    and the test (the renderers' cut check), so the three can never drift.
    href_widen(t) with no key renders '<t>=1', so the keyless pair is
    (t, "1")."""
    return (str(target), str(key) if key else "1")


# A search hit's LIBRARY-lens link is not the bare
# in-page hash href_unit/href_table spelling -- that would be a silent no-op
# once the unit's own board (or the tables panel) is past its cap, because
# the client router can only highlight/scroll to a row that actually made it
# into the served document. These build on href_widen (the SAME uncap
# href_widen's own widen link renders, so serve.route's ?all=1 parse
# always agrees) and splice the in-page seed query onto its "#/library"
# route -- library-lens navigation that survives the cap, not just the
# graph-lens reseed hrefs above.
def href_search_unit(uid, board_key=""):
    return href_widen("board", board_key, "library") + "?u={0}".format(
        esc(quote(str(uid), safe="")))


def href_search_table(name):
    return href_widen("tables", "", "library") + "?t={0}".format(
        esc(quote(str(name), safe="")))


# ---------------------------------------------------------------------------
# Graph — the canonical reseed URLs + the code-map prose, built block
# for block against the shell's own code map. The Graph is always seeded.
# ---------------------------------------------------------------------------


def _seed_extra(n=None, pin=None):
    """The optional params on a reseed URL, RAW (not yet html-attribute
    escaped -- seed_url_unit/seed_url_table's own callers decide whether
    they need the raw form (a redirect Location: header) or the escaped
    attribute form (href_seed_unit/href_seed_table)).
    `?pin=<src>%7C<dst>` is the one, hand-shared deep-link parameter
    name; serve.route reads it as `pin`."""
    out = ""
    if n is not None:
        out += "&n={0}".format(quote(str(n), safe=""))
    if pin is not None:
        src, dst = pin
        out += "&pin={0}%7C{1}".format(quote(str(src), safe=""), quote(str(dst), safe=""))
    return out


def seed_url_unit(uid, n=None, pin=None):
    """The canonical RESEED shape: ABSOLUTE, query-only, RAW -- safe
    to hand a redirect's `Location:` header verbatim. `/graph` is
    query-first and hash-free; there is no client router to carry a
    `#/graph` fragment, so a bookmark or a paste of this URL resolves the
    same way from anywhere."""
    return "/graph?u={0}{1}".format(quote(str(uid), safe=""), _seed_extra(n, pin))


def seed_url_table(name, n=None, pin=None):
    return "/graph?t={0}{1}".format(quote(str(name), safe=""), _seed_extra(n, pin))


def href_seed_unit(uid, n=None, pin=None):
    """seed_url_unit(...), html-attribute escaped -- the ONE rendering for
    every reseed link a document emits."""
    return esc(seed_url_unit(uid, n, pin))


def href_seed_table(name, n=None, pin=None):
    return esc(seed_url_table(name, n, pin))


# ---------------------------------------------------------------------------
# Static export -- the href translation
# ---------------------------------------------------------------------------

# The table-seed prefix for a table's own seed key.
SEED_TABLE_PREFIX = "t:"


# depth: how many directory levels below the export root this page lives
# (0 for index.html/map.html/library.html, 1 for unit/table/library/graph
# pages). graph_slugs: the frozenset of "graph"-kind export_slug() values
# that were actually pre-rendered (a /graph?u= link whose graph page was NOT
# pre-rendered resolves to that unit's own page instead).
# foot_html: the pre-built static-export footer, spliced into every
# exported document by objects.document.
# The default graph seed page's exported filename, spelled ONCE here so the
# rewriter and the writer cannot disagree about it.
EXPORT_MAP_REL = "map.html"
# The Whole map tab's exported filename, spelled ONCE -- two spellings of
# one filename is how a rewriter and a writer silently disagree.
EXPORT_OVERVIEW_REL = "overview.html"

StaticCtx = namedtuple("StaticCtx", "depth graph_slugs foot_html")


class StaticHrefUnknown(ValueError):
    """A href shape the static export cannot translate. Raised, never
    swallowed: the export must not write a page carrying a link it could
    not resolve -- a partial export that failed loudly beats a complete
    export with dead links."""


_SLUG_BAD = re.compile(r"[^A-Za-z0-9._-]")


def export_slug(kind, key):
    """The static export's filesystem name for one repo-derived key.
    UNIQUE (a 6-hex sha1 suffix salted with `kind`, so a unit and a table
    sharing a bare name can never collide even in one directory),
    FILESYSTEM-SAFE (Windows and POSIX -- `[:96]` keeps the whole path
    inside Windows' 260-char MAX_PATH for any plausible --out; `.strip(".")`
    satisfies Windows' no-trailing-dot rule; a reserved device name is
    unreachable by construction since every stem ends "-<6 hex>"),
    DETERMINISTIC (no clock, no dict order, no platform branch -- reuses
    orchestrate.repo_slug's own hashlib.sha1 precedent). `kind` is one of
    "unit", "table", "family", "graph"."""
    safe = _SLUG_BAD.sub("-", str(key).replace("/", "__"))[:96].strip(".") or "x"
    h = hashlib.sha1((str(kind) + "\x00" + str(key)).encode("utf-8")).hexdigest()[:6]
    return safe + "-" + h


def _famfile(f):
    return re.sub(r"[^a-z0-9_-]", "-", (f or "").lower()) + ".html"


def static_href(value, ctx):
    """`value` is the ALREADY-ESCAPED attribute value as it stands in the
    rendered document; the return is its escaped static replacement.
    Raises StaticHrefUnknown on any shape it cannot translate -- never a
    silent fallback."""
    raw = value.replace("&amp;", "&")           # the ONE entity our href builders emit;
                                                  # quote() percent-encodes everything else
    if not raw or raw.startswith("#") or raw.startswith("vscode:"):
        return value                            # fragment / editor URI -- untouched
    path, _, query = raw.partition("?")
    q = parse_qs(query, keep_blank_values=True)

    def first(k):
        return q[k][0] if q.get(k) else None

    p = "../" * ctx.depth                       # depth 0 -> ""
    u, t, f = first("u"), first("t"), first("f")
    if path in ("/", "/library") and f is None:
        return esc(p + "library.html")
    if path == "/library":
        return esc(p + "library/" + _famfile(f))
    if path == "/search":
        return esc(p + "library.html")
    if path == "/overview":
        # the Whole map tab. static_href is FAIL-CLOSED, so a rail link
        # with no mapping here does not become one dead link -- it raises
        # StaticHrefUnknown and REFUSES THE WHOLE EXPORT. That is the
        # right severity: the rail is on every page, so an unmappable tab
        # is a broken artifact, not a broken corner of one.
        return esc(p + EXPORT_OVERVIEW_REL)
    if path == "/unit" and u is not None:
        return esc(p + "unit/" + export_slug("unit", u) + ".html")
    if path == "/table" and t is not None:
        return esc(p + "table/" + export_slug("table", t) + ".html")
    if path == "/graph" and not query:
        # Bare "/graph" (no query at all) is the ONLY shape that means "the
        # default seed" -- a link like
        # "/graph?all=1&board=x" carries a query but no u/t, and is not a
        # shape any emitter produces; it falls through to raise
        # below rather than silently resolving to a page.
        # A bare graph link goes to map.html, not index.html: index.html is
        # the Library, so resolving there would silently land the reader on
        # the Library -- nothing would look broken; they would just arrive
        # somewhere else.
        return esc(p + EXPORT_MAP_REL)
    if path == "/graph" and u is not None:
        s = export_slug("graph", u)
        return esc(p + ("graph/" + s if s in ctx.graph_slugs
                         else "unit/" + export_slug("unit", u)) + ".html")
    if path == "/graph" and t is not None:
        s = export_slug("graph", SEED_TABLE_PREFIX + t)
        return esc(p + ("graph/" + s if s in ctx.graph_slugs
                         else "table/" + export_slug("table", t)) + ".html")
    raise StaticHrefUnknown(value)


_HREF_ATTR = re.compile(r'\b(href|action)="([^"]*)"')


# ---------------------------------------------------------------------------
# `file(s)` is placeholder text, not reader copy: "Every unit the scan read
# -- 250 file(s)" must reach the page as "250 files". This section resolves
# every such marker against its own count before a page is served.
#
# WHY THIS RESOLVES CENTRALLY RATHER THAN AT ~35 CALL SITES. The obvious fix
# is count_noun(n, "file") at each site. But most of these live in TEMPLATED
# registry constants ("{n} function(s)", "{n} file(s) point at it") whose
# callers are scattered, and several sentences carry TWO counts with two nouns
# ("{n} read/write site(s) across {u} unit(s)") -- so a single per-sentence
# count cannot inflect both. By the time the text is assembled the count is
# already sitting immediately left of its own noun, which makes the whole
# document the natural place to resolve, and each noun finds ITS OWN number.
# The pattern is not invented here: static_rewrite below is already "the ONE,
# total, whole-document" pass, and this mirrors it.
#
# `(s)` in a constant is therefore an INFLECTION MARKER, not shipped text.
# The pin that enforces that is the RENDERED one -- a source-level pin would
# only assert the marker's spelling, and the requirement is about bytes a
# reader sees.
# THE VOCABULARY IS THE SAFETY. _NOUN_BACK's `([A-Za-z][\w-]*)` with no
# vocabulary check behind it would turn the rendered fragment "line 46 title_case(s)"
# into "title_cases" -- a code identifier corrupted on a rendered page by a
# resolver meant for nouns. Two failure modes are on offer and only one of
# them is visible: an unregistered noun ships its `(s)` and the rendered pin
# catches it; a permissive pattern silently rewrites the reader's own source
# text and no pin would ever fire. Choose the mechanism that fails where
# someone is looking.
# THE VOCABULARY IS DERIVED, NOT INVENTED: this list is the union of every
# `word(s)` marker appearing in a string literal in this package. A
# hand-typed list drifts from the strings that use it, and a probe that
# carries the same list as the resolver agrees with it precisely where both
# are blind. The rendered pin therefore uses a GENERIC `word(s)` pattern
# rather than this list, so the next unregistered noun fails where somebody
# can see it instead of being invisible to the resolver and the check at once.
_COUNT_NOUNS = ("bucket", "class", "column", "day", "directory", "edge",
                "extension", "file", "function", "hour", "id", "kind",
                "match", "minute", "name", "neighbour", "node", "note",
                "noun", "one", "origin", "page", "path", "reader",
                "reference", "route", "self-reference", "site", "subtree",
                "symbol", "table", "type", "unit")
# Two inflection markers: "(s)" (plural adds "s") and "(es)" (plural adds
# "es", e.g. "class(es)" -> "class" / "classes"). One alternation, one
# capture group naming which suffix a hit's own noun takes.
_PAREN_MARKER = re.compile(r"\((es|s)\)")
_NOUN_BACK = re.compile(r"([A-Za-z][\w-]*)$")
# The count sits left of the noun: optionally closing a tag the number was
# wrapped in, then at most two words, none of them punctuation, so a count
# cannot reach across a clause boundary and inflect a noun that is not its own.
_COUNT_BACK = re.compile(
    r"(\d[\d,]*)(?:\s*</[a-z]+>)?(?:\s+[A-Za-z][\w/-]*){0,2}\s+$")
_BACK_WINDOW = 64


def inflect_counts(text):
    r"""Resolve every `N noun(s)` (or `N noun(es)`) against the N that
    precedes it.

    ANCHORED ON THE LITERAL `(s)`/`(es)` markers, which are the genuinely
    rare tokens here. A pattern anchored on a character class instead pays
    at every match of that class: one beginning `(\d[\d,]*)` pays at every
    DIGIT, one beginning `([A-Za-z][\w-]*)` at every LETTER. A rendered page
    holds a hundred thousand letters, thousands of digits, and about a
    dozen markers.

    A whole-document regex on every render is precisely how render time
    degrades by accident, so this one is anchored on the rarest token.
    """
    hits = _PAREN_MARKER.search(text)
    if hits is None:
        return text
    out, pos = [], 0
    for m in _PAREN_MARKER.finditer(text):
        suffix = m.group(1)
        win = text[max(0, m.start() - _BACK_WINDOW):m.start()]
        nb = _NOUN_BACK.search(win)
        if nb is None:
            continue
        noun = nb.group(1)
        if noun.lower() not in _COUNT_NOUNS:
            continue               # unregistered: ship the marker visibly
        cb = _COUNT_BACK.search(win[:nb.start()])
        if cb is None:
            continue               # no count to inflect against
        out.append(text[pos:m.start() - len(noun)])
        out.append(noun if cb.group(1).replace(",", "") == "1" else noun + suffix)
        pos = m.end()
    if not out:
        return text
    out.append(text[pos:])
    return "".join(out)


def static_rewrite(html, ctx):
    """The whole-document rewrite. Safe by the esc() invariant:
    esc() turns '"' into '&quot;' in every text and attribute value the
    product emits, so the byte sequence 'href="' (or 'action="') can only
    ever be a real attribute delimiter -- never repository text a hostile
    unit name could forge."""
    return _HREF_ATTR.sub(
        lambda m: m.group(1) + '="' + static_href(m.group(2), ctx) + '"', html)


_A_OPEN_TAG = re.compile(r'<a\b([^>]*)>')
_CLASS_ATTR_VALUE = re.compile(r'\bclass="([^"]*)"')


def neutralize_anchors(html):
    """Every `<a ...>...</a>` becomes `<span class="...">...</span>` --
    the tag and its href/data-*/other attributes are gone, the CLASS
    (if any) and every byte of inner content survive untouched, so
    every existing CSS rule keyed on that class still paints the SAME
    look -- just on an element with no default link affordance
    (no browser hand-cursor, no click-through) instead of removing the
    content entirely.

    An embedded fragment must SHOW its own content (family chips,
    tables, tree rows) but drop the navigation: a relative href that
    404s once inlined into a foreign document. Content built across many
    separate render functions makes a single POST-PROCESS pass over the
    whole rendered body simpler than editing every call site.

    Safe by two invariants, not assumed: (1) the esc() invariant
    static_rewrite's own docstring names -- a `"` inside a class value
    can only ever be a real attribute delimiter, never forged content,
    so the class value this function copies through is exactly what the
    producer wrote; (2) THIS PRODUCT NEVER NESTS an `<a>` inside another
    `<a>` (a nested `<a>` is invalid HTML the parser would repair by
    force-closing the outer one, so no renderer emits the shape), so a
    bare `.replace("</a>", "</span>")` after the opening-tag rewrite
    below is exactly 1:1 with every opening tag it matches, never
    closing the wrong one."""
    def _open(m):
        cls = _CLASS_ATTR_VALUE.search(m.group(1))
        return '<span class="{0}">'.format(cls.group(1)) if cls else "<span>"
    return _A_OPEN_TAG.sub(_open, html).replace("</a>", "</span>")


_PURE_AFFORDANCE_ANCHOR = re.compile(
    r'<a\b[^>]*\bclass="[^"]*\b(?:tr-act|fam-drill-open)\b[^"]*"[^>]*>.*?</a>')


def drop_pure_affordance_anchors(html):
    """Removes every PURE-NAVIGATION-AFFORDANCE anchor ENTIRELY -- not
    de-linked (neutralize_anchors' own job), gone, tag and text both.
    Two registered classes, each a single, dedicated marker for a shape
    that never carries information a reader needs (the row/panel it sits
    beside already names the fact): `.tr-act` is the row's own "See it on
    the Graph" jump; `.fam-drill-open` is the family drill-down panel's
    own "Open full family page" link -- unlike a table-reference chip or
    a family chip, whose text IS the fact being shown, these two exist
    ONLY to navigate.

    neutralize_anchors alone leaves the label AND its arrow glyph standing,
    which still reads as clickable even with no href behind it -- a visual
    affordance is a proxy for clickability. Removing the whole chip is the
    complete neutralize, for both registered classes (the row jump and the
    family drill-down link), since this class of content adds nothing once
    its own click stops working."""
    return _PURE_AFFORDANCE_ANCHOR.sub("", html)


GRAPH_LEGEND_INCLUDE = "include (compile-time merge)"
GRAPH_LEGEND_CALLS = "calls (×N call sites)"
GRAPH_LEGEND_SCRIPT = "browser script"
GRAPH_LEGEND_TABLE = "DB table (r/w/ddl)"
# route/mount is a MODIFIER on other lanes, not a lane a reader can use --
# it has no colour of its own and (measured) the merged edge usually paints
# in the dominant include lane. So its legend entry is worded like the
# sibling modifier "arrowhead = direction" and rendered BESIDE it, never in
# the lane list: two arrowhead facts together, both saying what the glyph
# means, and the lane list is four colours for four lanes -- literally true.
GRAPH_LEGEND_ROUTE = "open arrowhead = also a route mount"

GRAPH_LANES = (
    {"key": "include", "rank": 0, "word": "include", "plural": "includes", "stroke": 2.6,
     "marker": "cm-mk-include", "color": EDGE_KINDS["include/static"]["color"],
     "legend": GRAPH_LEGEND_INCLUDE},
    {"key": "call", "rank": 1, "word": "call", "plural": "calls", "stroke": 2.0,
     "marker": "cm-mk-call", "color": EDGE_KINDS["calls"]["color"],
     "legend": GRAPH_LEGEND_CALLS},
    {"key": "reference", "rank": 2, "word": "script", "plural": "scripts", "stroke": 1.8,
     "marker": "cm-mk-reference", "color": EDGE_KINDS["reference/script"]["color"],
     "legend": GRAPH_LEGEND_SCRIPT},
    {"key": "table", "rank": 3, "word": "table", "plural": "tables", "stroke": 1.6,
     "marker": "cm-mk-table", "color": EDGE_KINDS["table/read"]["color"],
     "legend": GRAPH_LEGEND_TABLE},
    # route/mount unit->unit edges -- ranked last, after table, so a mount
    # never displaces an include/call/script/table edge out of the default
    # cap.
    # "hollow": the route lane's distinction is its MARKER SHAPE, not a hue
    # (see the route/mount row's own comment): an outline arrowhead in the
    # shared structural colour, and the legend swatch carries the same open
    # glyph so the reader can decode it.
    {"key": "route", "rank": 4, "word": "mount", "plural": "mounts", "stroke": 1.6,
     "marker": "cm-mk-route", "color": EDGE_KINDS["route/mount"]["color"],
     "legend": GRAPH_LEGEND_ROUTE, "hollow": True},
)


# ---------------------------------------------------------------------------
# Serve -- the words the served map says
# ---------------------------------------------------------------------------

# The greeting `ambit map` and `ambit mapllm` both print once the map is
# drawn: what was mapped, that this command sent nothing off the machine, and
# the served address. GREETING_ONCE is the --once form, with no address,
# since --once serves nothing.
GREETING = ("AmbitGraph — mapped {files} file(s) ({census}) in {secs}s · "
            "{units} unit(s) · {tables} table(s) · this command sent nothing off "
            "your machine · http://127.0.0.1:{port}")
GREETING_ONCE = ("AmbitGraph — mapped {files} file(s) ({census}) in {secs}s · "
                 "{units} unit(s) · {tables} table(s) · this command sent nothing "
                 "off your machine")
# The line `ambit mapllm --once` prints right after its greeting, which comes
# after every stage has run in the user's own assistant.
MAPLLM_ASSISTANT_READ = ("your assistant read the files each stage listed and sent "
                         "them to its own model provider (DATA-FLOW.md says which)")
CENSUS_JOIN = " · "
CENSUS_NONE = "no file in this repository was one this scan can read"


NOT_FOUND_TITLE = "No page at this address"
NOT_FOUND_LEAD  = "Nothing is served at '{path}'. This map serves one page, at /."

TOO_LONG_TITLE = "That address is too long to read"
TOO_LONG_LEAD  = ("One value in that address is longer than {limit} {character_word}. "
                  "Nothing was read and nothing was rendered — a link that long is "
                  "not one this map wrote, so it is refused rather than guessed at.")

HOST_REFUSED   = ("this map answers only to requests addressed to this machine — the "
                  "request asked for {host}")
METHOD_REFUSED = "this map answers GET and HEAD only"
SERVE_FAULT    = "the map hit an error building this page: {kind}: {detail}"
SERVE_BANNER   = "serving http://127.0.0.1:{port}/ — Ctrl+C to stop"
BIND_REFUSED   = ("could not bind 127.0.0.1:{port} ({err}) — if another map is already "
                  "serving that port, stop it or pass a different --port")
ONCE_WROTE     = ("wrote the map to {path} — one file carrying the whole map, with your "
                  "code's names, signature lines and doc comments; open it in any browser, "
                  "and send it only where that code may go; nothing was served")
SCAN_FAILED    = ("could not map {repo} — the scan engine exited {code} and said:\n{tail}")
# Drawing the page is a second child, after the scan and separate from it, so
# its failure names the page rather than the mapping -- a reader who is told
# the scan failed will go looking at their repository for a problem that is
# not there.
SCREEN_FAILED  = ("could not draw the map page — the page builder exited {code} and "
                  "said:\n{tail}")
# "/" itself answers with this when the repository last failed to
# rescan -- never the last successfully-drawn screen served as if it were
# current. {reason} is the DamagedRun's own reason, verbatim, so the
# reader sees exactly what the scan said rather than a paraphrase. Says
# plainly that nothing brings the page back on its own: ensure_fresh
# records the fingerprint that just failed (MapState.failed_fp), and the
# background watch skips re-attempting that exact fingerprint until it
# changes, so a reload -- the one action that always tries a fresh scan --
# is what a reader actually needs to do.
ROOT_DAMAGED   = ("the map could not scan this repository, so no older page is "
                  "shown in its place. The scan said:\n{reason}\nReload this page "
                  "once the repository can be scanned again.")
SCREEN_TIMEOUT = ("it did not finish drawing in time; the page was left unwritten rather "
                  "than half-written")
SCREEN_EMPTY   = ("it reported success but wrote nothing; an empty page is never served as "
                  "a map")
OUT_INSIDE_REPO = ("the map's output directory {out} is inside the repository it maps "
                   "({repo}) — the scan never writes into the code it reads; pass an "
                   "--out outside it")

# The detached launcher's own words -- ambit_map/daemon.py's
# launch/reattach/stop/status. {repo} in DAEMON_OPEN
# is always the caller's OWN typed argument as daemon.typed_word writes it
# for this machine's shell: one word that passes it as one argument and
# runs nothing else, or, on Windows, <folder> for a path that no quoting keeps
# literal in both cmd.exe and PowerShell -- never a path this product
# resolved.
# {cmd} is the invocation form of the RUNNING command (ambit_map/daemon.py's
# own invocation_form(), plus the literal " map" every caller appends) --
# never a literal "ambit map", so the stop instruction names a command
# this caller actually has.
# The map runs in the background, so it says how it ends. Left unsaid, the
# only way to learn a map stops itself is to lose one, and the only way to
# learn it does not is to find it still running days later.
# {out} is "" for a default-directory map, and " --out <as typed>" when the
# caller launched with --out, written by the same rule as {repo} -- the
# state file lives under that directory, so a stop command omitting it
# searches the wrong place and finds no map while the server holds its port.
# The instruction is runnable as printed unless it carries <folder>.
# {minute_word} is the noun for {minutes}, "minute" at one and "minutes" at
# every other count, chosen with count_word by daemon.open_line.
DAEMON_OPEN = ("map open at {url} — running in the background; it stops on its own "
               "{minutes} {minute_word} after the last page is closed, or stop it now with: "
               "{cmd} {repo}{out} --stop")
# The same line for a span that never ends. A countdown sentence with the span
# interpolated reads "stops on its own 0 minutes after the last page is closed"
# — the opposite of what 0 means — so the never case gets its own sentence
# rather than a number. It keeps the stop command: a map that never ends itself
# is the one a reader most needs to be able to stop.
DAEMON_OPEN_NEVER = ("map open at {url} — running in the background; it never stops "
                      "on its own, so stop it when you are done with: "
                      "{cmd} {repo}{out} --stop")
DAEMON_REATTACH = "already running at {url} — opened it"
DAEMON_DIED = "the map could not start (exit {code}); the last lines of its log:"
DAEMON_STOPPED = "stopped the map that was serving {url}"
DAEMON_NOT_RUNNING = "no map is running for this repository"
DAEMON_PORT_TAKEN = ("port {port} was busy with something else — serving on {bound} "
                      "instead")
# Two status lines because a span either counts down or does not.
# DAEMON_STATUS is the no-timeout text, shown when the span never ends (0 or
# less, or absent); DAEMON_STATUS_IDLE carries the countdown. Which is
# "common" follows the parsers' default, and all three of them --
# ambit_map/cli.py via PRODUCT_IDLE_MINUTES, and ambitgraph/cli.py for both
# `map` and `mapllm` -- default to 30, so the countdown is the ordinary case
# and the no-timeout line is what an explicit 0 or less asks for.
# {minute_word} agrees with {idle_minutes}, chosen with count_word by
# daemon's status line.
DAEMON_STATUS = ("running: pid {pid} at {url}, tree {fingerprint}, "
                  "engine {engine} ({engine_fingerprint}), no timeout")
DAEMON_STATUS_IDLE = ("running: pid {pid} at {url}, idle {age}s of {idle_minutes} "
                       "{minute_word}, tree {fingerprint}, engine {engine} ({engine_fingerprint})")
# cmd_map's --foreground path, finding a live daemon built by a different
# engine, stops it and starts fresh rather than refusing -- this is the
# ONE line that disclosure prints. An old engine this process could not
# name (a daemon started before the engine stamp existed, its stamp
# absent) prints as "an older engine", never a blank or a placeholder.
DAEMON_ENGINE_CHANGED = ("the map running for this repository was built by {old}; "
                         "stopped it and starting on {new}")
# The installed engine's OWN identity could not be read at all (the `ambit
# identity` child failed or answered nothing parseable) -- fails closed the
# same direction as a real mismatch (stop and start fresh), but the old
# daemon's version, if any, is not worth naming beside a check that never
# completed on the other side.
DAEMON_ENGINE_UNREADABLE = ("could not read the installed engine's identity; "
                            "stopping the map running for this repository and "
                            "starting fresh")
# A fresh probe that timed out AFTER identity already passed is proof the
# server is still mid-rescan, never proof of absence -- its record is kept,
# never removed, and this is what re-attach says instead of DAEMON_REATTACH.
# {url}: formatted at the call, from the record's own port, so this
# re-attach outcome names the URL like every other.
DAEMON_RESCANNING = ("a map is running for this repository at {url} and is still "
                      "re-reading the tree — its page shows the new tree when it "
                      "is done")
# The first-start probe (a freshly spawned child) timed out on its OWN
# fresh check, but the child's serve file already named a real, bound
# port -- there is something honestly running, even though this command
# never confirmed its tree. Never DAEMON_DIED: the map IS up.
DAEMON_UNCONFIRMED = ("the map is running at {url} but did not confirm its tree in "
                       "time — open it; its page shows the tree when the scan is "
                       "done")
# The OTHER first-start timeout branch: the serve file
# itself never appeared at all within the budget -- nothing is known to be
# running, so there is no {url} to name; the honest DAEMON_DIED-shaped
# line for a genuinely absent server, log tail printed after it exactly as
# DAEMON_DIED's own second line is.
DAEMON_NO_START = ("the map did not start within the time allowed; the last lines "
                    "of its log:")
# --foreground refuses rather than writing blindly when a map for this
# repo is already up (a second foreground run would orphan the first
# and then delete ITS record on its own way out). {url}: this is the
# refusal's own line -- DAEMON_REATTACH's "— opened it" is not
# printed beside it, since the refusal opens nothing; this line alone
# must carry the url.
# {cmd}, {repo} and {out}, exactly as DAEMON_OPEN's own comment above
# states: the invocation form of the RUNNING command, never a literal
# "ambit map", and the repository and --out as the caller typed them,
# written by daemon.typed_word, so the stop command looks in the folder that
# holds this map's state file.
DAEMON_ALREADY_RUNNING = ("a map is already running for this repository at {url} — "
                           "stop it first with: {cmd} {repo}{out} --stop")
# A record that is alive, confirmed OURS (pid alive, plain /health
# names this repo, health's own pid matches the file's) but carries no
# stop token -- a build from before the stop-token mechanism existed. KEPT
# (never removed: this is real evidence of a live map, not absence), but
# --stop cannot authenticate a clean POST /stop against it, so stopping it
# is disclosed as a hard stop up front rather than discovered as a
# surprise DAEMON_STOP_FORCED the first time someone tries.
DAEMON_UNSTOPPABLE_RECORD = ("a map is running for this repository at {url} but was "
                              "started by an older version — --stop will end it "
                              "without a clean shutdown")
# /health's own "damaged" field, produced by the server, surfaced here --
# printed before the url/status line on every path that reports one.
DAEMON_DAMAGED = ("the map is running but could not be built from this tree: "
                   "{reason} — its page says so")
# `ambit mapllm`'s own already-running refusal: cmd_mapllm keeps the
# plain refusal on every already-running record; only cmd_map's
# --foreground path replaces a daemon built by a different engine. A
# known, disclosed limit: mapllm re-attach never restarts on an engine
# change, so when the served engine differs from what is installed now
# (or could not be confirmed), a reader told "a map is running" is also
# told which engine built it, printed before the url/status line the
# same way DAEMON_DAMAGED is. A served engine that still matches prints
# no such line, since there is nothing to disclose.
MAPLLM_ENGINE_NOTE = "this map was built by {engine}"
# The stop signal is POST /stop with the serve file's own token
# (never a Windows console-event signal, which cannot reach a detached
# child at all). Two honest outcomes beyond a clean DAEMON_STOPPED:
DAEMON_STOP_FORCED = ("the map did not stop cleanly and was ended; its record was "
                       "removed")
# The token the serve file carried did not match what the server wanted
# -- reported, never retried, and
# nothing about the record is touched (this function does not know WHY
# the token mismatched, so it changes nothing on its own guess).
DAEMON_STOP_REFUSED = ("the map at {url} refused to stop (its token did not match) "
                        "— nothing was changed; try again or end it directly")
# The command's OWN failure gets its own exit code (2) and its own line --
# an unreadable record is NOT this (read_serve_file is fail-closed and
# never raises; that is exit 1, not running); this is for anything
# actually unexpected inside --status/--stop -- a prober that raises
# rather than refuses, or any other exception -- so the caller sees one
# plain line, never a Python traceback.
DAEMON_STATUS_FAILED = "could not check the map: {reason}"
DAEMON_STOP_FAILED = "could not stop the map: {reason}"


# ---------------------------------------------------------------------------
# Dialect packs -- pack legend/note constants
# ---------------------------------------------------------------------------


DIALECT_UNKNOWN_ROUTE_PATH = "path is built at runtime"
DIALECT_UNKNOWN_ROUTE_METHODS = "methods list is built at runtime"
DIALECT_UNKNOWN_CALL = "the declaration's parentheses do not close in this file"

DIALECT_PACKAGE_JSON_UNREADABLE = ("this repository has a package.json this map could "
    "not parse, so no JavaScript framework was looked for — treat that as unread, "
    "not as absent.")
DIALECT_PYPROJECT_UNREADABLE = ("this repository has a pyproject.toml this map could "
    "not parse, so its dependencies were not read — treat that as unread, not as absent.")


FLASK_BLIND_PREFIX = "blueprint prefixes are not composed in v1 — the path shown is as written at the decorator."
FLASK_BLIND_ADDURL = "routes registered by app.add_url_rule() rather than a decorator are not read by this pack."
FASTAPI_BLIND_PREFIX = "include_router prefixes are not composed in v1 — the path shown is as written at the decorator."
FASTAPI_BLIND_APIROUTE = "routes declared with @app.api_route() or add_api_route() rather than a verb decorator are not read by this pack."
EXPRESS_BLIND_PREFIX = "router mount prefixes are not composed in v1 — the path shown is as written at the call."
# EXPRESS_BLIND_LOCAL states the express pack's local-receiver law: only
# app and router objects created in the same file are read as routes.
EXPRESS_BLIND_LOCAL = ("only app and router objects this pack saw created in this same file "
                       "are read — a router created in another file and imported here, or "
                       "built by a helper, is not; those routes are missing from this list, "
                       "not from your app.")


# Sourced from ambit_map/langmirror.py (value UNCHANGED, including the
# dead "jspf" reader-tolerance member -- see that module's own comment).
ROUTEDNESS_LANGS = langm.ROUTEDNESS_LANGS


# ---------------------------------------------------------------------------
# Dialect packs -- Next.js + Supabase.
# ---------------------------------------------------------------------------

NEXTJS_BLIND_ROUTE_GROUPS = ("route group '(name)', parallel '@slot' and private '_folder' segments are shown "
                             "as written and never collapsed in v1 — the address Next.js actually serves may be "
                             "shorter than the path shown here.")
NEXTJS_BLIND_CONFIG = ("next.config is not read by this pack — middleware, rewrites, redirects and a custom "
                       "pageExtensions list can each add, move or hide an address this map never sees.")
NEXTJS_BLIND_HANDLERS = ("the HTTP handlers a route file exports (GET, POST, ...) are not enumerated in v1 — the "
                         "file is shown as one address, and which methods it answers is left unstated rather "
                         "than guessed.")
NEXTJS_BLIND_LOCAL = ("only files under pages/ and app/ — or src/pages/ and src/app/ — are read as routes; a page "
                      "reached by any other mechanism is not read by this pack.")


SUPABASE_OP_UNKNOWN = "unknown-op"
SUPABASE_OP_VERBS = {"read": "read", "write": "write"}

# A Supabase table reference, with and without a migration defining it.
SUPABASE_TABLE_DEFINED = ("{A} {verb}s Supabase table {t} through the client API — a migration in this repo "
                          "defines it.")
SUPABASE_TABLE_DASHBOARD = ("{A} {verb}s Supabase table {t} through the client API — no migration in this repo "
                            "defines it; it lives only in your Supabase dashboard.")
# The chain-unreadable case. The TABLE is still a fact; only the
# operation is unknown, so it gets its own pair rather than being forced into
# a read/write verb the pack never read (the same posture
# ROUTE_UNKNOWN_METHODS_SENTENCE already takes toward a known path).
SUPABASE_TABLE_UNKNOWN_OP_DEFINED = ("{A} touches Supabase table {t} through the client API — which operation is "
                                     "not statically known; a migration in this repo defines the table.")
SUPABASE_TABLE_UNKNOWN_OP_DASHBOARD = ("{A} touches Supabase table {t} through the client API — which operation is "
                                       "not statically known, and no migration in this repo defines it; it lives "
                                       "only in your Supabase dashboard.")
_SUPABASE_TABLE_SLOT_NAMES = ("A", "verb", "t")

# A Supabase rpc call, with and without a migration defining the function.
SUPABASE_RPC_DEFINED = ("{A} calls the Postgres function {f} via supabase.rpc — defined in this repo's migrations.")
SUPABASE_RPC_DASHBOARD = ("{A} calls the Postgres function {f} via supabase.rpc — not defined in this repo; it "
                          "lives in your dashboard.")
_SUPABASE_RPC_SLOT_NAMES = ("A", "f")

# A Supabase storage bucket reference.
SUPABASE_BUCKET = ("{A} uses the storage bucket {b} — buckets live in your dashboard, not in code; the name is "
                   "shown as written.")
_SUPABASE_BUCKET_SLOT_NAMES = ("A", "b")

# The SUMMARY. n and m are counted by the renderer from its own rows and are
# never repo data, so .format is safe here -- the same posture PHANTOM_NOTE
# and COLLISION_NOTE already take.
SUPABASE_SUMMARY_PARTIAL = ("{n} Supabase table(s) referenced in code, {m} defined in this repo — the rest live "
                            "only in your dashboard; this map never connects to your cloud.")
SUPABASE_SUMMARY_ALL = ("{n} Supabase table(s) referenced in code, all validated against this repo's migrations; "
                        "this map never connects to your cloud.")

SUPABASE_UNKNOWN_TABLE  = "the table name is built at runtime"
SUPABASE_UNKNOWN_RPC    = "the function name is built at runtime"
SUPABASE_UNKNOWN_BUCKET = "the bucket name is built at runtime"
SUPABASE_UNKNOWN_SENTENCE = ("{A} reaches Supabase at line {n} where {why} — which name it reaches is not "
                             "statically known.")
_SUPABASE_UNKNOWN_SLOT_NAMES = ("A", "n", "why")

SUPABASE_BLIND_LOCAL = ("only a client this pack saw created by createClient()/create_client() in the same file, "
                        "or named 'supabase...', is read — a client built elsewhere and imported under another "
                        "name is not.")
SUPABASE_BLIND_PYTHON = ("in Python only the .from(...), .rpc(...) and .storage.from(...) spellings are read — "
                         "the Python client's .table(...) spelling is not read in v1.")
SUPABASE_BLIND_RLS = ("row-level-security policies, triggers and grants are not read — this map says which names "
                      "your code reaches, never who is allowed to reach them.")
SUPABASE_BLIND_NEVER_CONNECTS = ("nothing on this board was read from your Supabase project — every name here came "
                                  "out of files in this repository, and this map never connects to that project.")


def supabase_table_sentence(uid, table, op, validated, uid_html=None):
    """The DEFINED/DASHBOARD pair for a read or a write; the UNKNOWN_OP pair
    when the chain was unreadable and only the operation is unknown. Every
    slot escaped by _fill, EXCEPT {A} when `uid_html` is given -- then {A}
    carries that already-escaped html verbatim (the row's own anchor around
    the same uid), so the row never repeats the uid a second time beside the
    sentence. Without `uid_html`, {A} is the plain uid, escaped like every
    other slot."""
    a = uid_html if uid_html is not None else uid
    raw = ("A",) if uid_html is not None else ()
    if op == SUPABASE_OP_UNKNOWN:
        template = (SUPABASE_TABLE_UNKNOWN_OP_DEFINED if validated
                     else SUPABASE_TABLE_UNKNOWN_OP_DASHBOARD)
        return _fill(template, _SUPABASE_TABLE_SLOT_NAMES, {"A": a, "t": table}, raw_names=raw)
    template = SUPABASE_TABLE_DEFINED if validated else SUPABASE_TABLE_DASHBOARD
    return _fill(template, _SUPABASE_TABLE_SLOT_NAMES,
                 {"A": a, "verb": SUPABASE_OP_VERBS.get(op, op), "t": table}, raw_names=raw)


def supabase_rpc_sentence(uid, name, validated, uid_html=None):
    a = uid_html if uid_html is not None else uid
    raw = ("A",) if uid_html is not None else ()
    template = SUPABASE_RPC_DEFINED if validated else SUPABASE_RPC_DASHBOARD
    return _fill(template, _SUPABASE_RPC_SLOT_NAMES, {"A": a, "f": name}, raw_names=raw)


def supabase_bucket_sentence(uid, name, uid_html=None):
    a = uid_html if uid_html is not None else uid
    raw = ("A",) if uid_html is not None else ()
    return _fill(SUPABASE_BUCKET, _SUPABASE_BUCKET_SLOT_NAMES, {"A": a, "b": name}, raw_names=raw)


def supabase_unknown_sentence(uid, line, why):
    return _fill(SUPABASE_UNKNOWN_SENTENCE, _SUPABASE_UNKNOWN_SLOT_NAMES,
                 {"A": uid, "n": line, "why": why})


def supabase_summary(n, m):
    """PLAIN TEXT (library renders it through _note, which escapes). m >= n
    is the all-validated wording -- m can never exceed n, and >= rather than
    == means an impossible count still says something true. The table(s)
    marker is resolved against n by inflect_counts; only the two counts are
    placed in the template, so the resolver reads no repository text."""
    if m >= n:
        return inflect_counts(SUPABASE_SUMMARY_ALL.format(n=n))
    return inflect_counts(SUPABASE_SUMMARY_PARTIAL.format(n=n, m=m))


# ---------------------------------------------------------------------------
# The Layer-2 prose plane -- judged notes + the enrich offer.
# The TWO-VOCABULARIES LAW: nothing in this section may ever be spoken in the
# MEASURED voice, and no number below is ever added to a measured number.
# ---------------------------------------------------------------------------

# the real `ambit harvest` parser requires --journal too (ambitgraph/cli.py) --
# a fixed value, not a real path this map can ever know ahead of time (the
# journal is written by the Workflow session itself, after this page rendered
# the command), so it is named the same placeholder spelling the engine's own
# printed instruction uses. It rides the FILL path (a slot, not literal
# template text) so esc() renders the angle brackets safely.
JOURNAL_PATH_PLACEHOLDER = "<transcriptDir>/journal.jsonl"
# Double-quoted: an unquoted run_dir with a space in it would split into two
# argv tokens the moment a reader pasted the sentence into a shell. --journal
# keeps the engine's own unquoted placeholder spelling; it is never a real
# path this map renders.
ENRICH_RUN = ("Today's supported path is Claude Code: run the script in a Workflow session, "
              "then: ambit harvest {stage} --scan \"{run_dir}\" --journal {journal}")
_ENRICH_RUN_SLOT_NAMES = ("stage", "run_dir", "journal")
# A single harvest never produces a judged note
# (extract, cluster and roles -- and vocab/ownership when configured -- must
# each run first), and this page's own "run scan" always starts a brand-new
# run and can never resume this one. Naming the full loop, honestly, instead
# of promising a refresh will show judgment.


def enrich_command(stage, run_dir, journal=JOURNAL_PATH_PLACEHOLDER):
    """Every slot escaped by _fill; a missing slot -> "(unknown)"; never raises."""
    return _fill(ENRICH_RUN, _ENRICH_RUN_SLOT_NAMES,
                 {"stage": stage, "run_dir": run_dir, "journal": journal})


JUDGED_ROLE_CONFIDENCE = "{role} · {confidence} confidence"
JUDGED_CONFIDENCE_ONLY = "{confidence} confidence"
_JUDGED_ROLE_SLOT_NAMES = ("role", "confidence")


def judged_role_line(role, confidence):
    """-> already-escaped html, or "" when the row has neither. Never raises."""
    if role and confidence:
        return _fill(JUDGED_ROLE_CONFIDENCE, _JUDGED_ROLE_SLOT_NAMES,
                     {"role": role, "confidence": confidence})
    if role:
        return esc(role)
    if confidence:
        return _fill(JUDGED_CONFIDENCE_ONLY, _JUDGED_ROLE_SLOT_NAMES, {"confidence": confidence})
    return ""


# ---------------------------------------------------------------------------
# The honest edges split, the unresolved dedup, the census "+N other"
# marker, and the monorepo manifest-cap note.
# ---------------------------------------------------------------------------


# The marker appended after the top extension counts when extension
# categories were cut. A bare category count ("+2 other") would read as
# "+2 other FILES" beside "333 .ts · 301 .tsx", and would leave the reader's
# own subtraction undone: the named counts would not sum to the total the
# greeting states. CENSUS_MORE carries its own CENSUS_JOIN separator (the
# call site in orchestrate.py's _rank_extensions prepends none)
# and names BOTH the residual FILE count `f` (total minus the top-4 shown)
# and the category count `k` it was cut into, so the four named counts
# plus f close the arithmetic to the total every time. Rendered only when
# cut > 0 -- never at zero.
CENSUS_MORE = " · +{f} file(s) in {k} more extension(s)"

DIALECT_MANIFEST_CAP_NOTE = ("this repository declares its dependencies in more than {cap} "
                             "{kind} files; the first {cap} nearest the repository root were "
                             "read and the rest were not — treat the rest as unread, not as "
                             "absent.")


# ---------------------------------------------------------------------------
# The size envelope. A repository larger than the one this
# map is timed for is still a real repository -- it is told so in plain
# words BEFORE the wait starts, the bound is declared on the map itself, and a
# scan that spends its declared budget stops with a sentence, never a
# traceback.
# ---------------------------------------------------------------------------

ENVELOPE_WARNING = ("{n} file(s) — above the ~{env} this map is timed for; expect about "
                    "{est}s at the measured rate (run with --patience for a larger "
                    "budget).")

ENVELOPE_CLAUSE = "{n} file(s) — above the ~{env} this map is timed for"

SIZE_ENVELOPE_BOUND = ("size envelope — this repository has {n} file(s); the map is timed "
                       "for about {env}: it took {t}s.")


def size_envelope_bound(n, env, t):
    """SIZE_ENVELOPE_BOUND filled, its file(s) marker resolved against n by inflect_counts.

    Only the three numbers are placed in the template, so the resolver reads
    no repository text.

    @param n: the repository's eligible file count (int)
    @param env: the file count the map is timed for (int)
    @param t: the seconds the scan took, already formatted (str)
    @return: the bound's sentence (str)
    """
    return inflect_counts(SIZE_ENVELOPE_BOUND.format(n=n, env=env, t=t))

SCAN_TIMED_OUT = ("AmbitGraph stopped after {t}s — {clause} scope the scan with --config "
                  "(include_globs / exclude_dirs){tail}")

# The stop sentence's MIDDLE clause branches on whether this repository is
# actually above the size envelope, never asserted unconditionally: a 9-file
# repo that outran a deliberately tiny --config budget is not slow BECAUSE it
# is large, and "the map is timed for about {env} of them" beside a file
# count nowhere near {env} reads as a size claim that is not true of this
# run. Above the envelope, the size cause is real and stays named; at or
# below it, the sentence names only the file count it actually knows.
SCAN_TIMED_OUT_SIZE_CLAUSE = ("this repository has {n} file(s) and the map is timed for about "
                              "{env} of them;")
SCAN_TIMED_OUT_PLAIN_CLAUSE = "this repository has {n} file(s);"

# The stop sentence's tail branches on the budget actually in force, never on
# a flag name -- this run's caller may be `python -m ambit_map` (which HAS
# --patience) or the engine seam `python -m ambitgraph map` (which does
# not and which this package may not edit). "run again with --patience" would
# be dead advice to both a caller who already passed --patience (the budget
# cannot go any higher) and a caller whose entry point has no such flag at
# all. Naming no flag
# keeps the sentence true from every entrance; branching on
# orch.PATIENCE_BUDGET_SECONDS keeps it honest about whether a bigger budget
# is even still on offer.
SCAN_TIMED_OUT_TAIL_RETRY = (", or give it a larger time budget if this entry point offers "
                             "one, to let it finish.")
SCAN_TIMED_OUT_TAIL_AT_MAX = (" — this run already spent the largest time budget this map "
                              "offers; scoping is the only way left to let it finish.")

# ---------------------------------------------------------------------------
# The Library home + Search page voice.
# ---------------------------------------------------------------------------


def age_only(generated_at, now_iso):
    """(state, phrase). Reuses _parse_ts/_duration_phrase verbatim, but
    returns the BARE age ("5 days"), never the full STALENESS sentence --
    age_phrase() keeps the full sentence for page.py's damaged path and
    serve's own greeting. Reads no clock; both timestamps are
    arguments."""
    g = _parse_ts(generated_at)
    n = _parse_ts(now_iso)
    if g is None or n is None:
        return ("unknown", "")
    delta_seconds = (n - g).total_seconds()
    if delta_seconds < 0:
        return ("future", "")
    return ("ok", _duration_phrase(delta_seconds))


# ---------------------------------------------------------------------------
# THE STRANGER HONESTY DISCLOSURES. For each sentence below the TRIGGER, the
# DATA, and the exact wording are all fixed.
# ---------------------------------------------------------------------------


PACK_DISPLAY = {
    "express_pack": "Express",
    "fastapi_pack": "FastAPI",
    "flask_pack": "Flask",
    "nextjs_pack": "Next.js",
    "supabase_pack": "Supabase",
}
EXPRESS_PACK_NAME = "express_pack"

# THE STRANGER CLAUSE (the absence law). Renders in the method panel
# ONLY when dialects.packs is NON-EMPTY
# and every pack carries detected=False, failed=False -- a genuine run that
# enumerated every pack it tried and found none applicable. NEVER renders
# merely because dialects.is_silent() is True: a fail-closed
# DialectReport() from an absent/unreadable/wrong-version artifact has
# packs == () and MUST stay silent (the unreadable-artifact pin) -- "it
# checked" must be evidenced by the enumeration of what was checked, never
# inferred from the absence of findings. {k} is the LENGTH of the run's own
# pack enumeration (dialects.packs), NEVER a literal -- a report whose
# enumeration lacks one pack must count and name only the packs it actually
# tried. {names} is PACK_DISPLAY's own name for every pack this run tried,
# derived from dialects.packs itself (never by iterating PACK_DISPLAY,
# which would silently name a pack this run never enumerated), in
# dialects.packs' own (name-sorted) order -- THE ABSENT-PACK PIN: a report
# whose enumeration lacks one pack renders without that pack's display
# name even though PACK_DISPLAY knows it (pinned directly by
# test_map_w6_stranger.py's own
# test_d1_absent_pack_pin_names_render_only_for_the_runs_own_enumeration).
# {all_word}, {reader_word}, {were_word} and {none_clause} agree with {k};
# stranger_clause below chooses them with count_word, so an enumeration of one
# pack reads "The 1 framework reader ... was tried ... and it recognised
# nothing here", never "All 1".
STRANGER_CLAUSE = ("{all_word} {k} framework {reader_word} this map carries {were_word} tried — "
                    "{names} — and {none_clause} here.")


def stranger_clause(k, names):
    """The stranger clause for an enumeration of k packs, named by `names`.

    Logic: the opening quantifier, the noun, the verb and the closing pronoun
    clause each take their number from k through count_word -- the singular
    at exactly one, the plural at every other count. PLAIN TEXT, as supabase_summary is: the
    caller escapes it where it renders.

    @param k: the number of packs the run enumerated (int)
    @param names: the packs' display names, already joined (str)
    @return: the clause (str)
    """
    return STRANGER_CLAUSE.format(
        k=k, names=names,
        all_word=count_word(k, "The", "All"),
        reader_word=count_word(k, "reader", "readers"),
        were_word=count_word(k, "was", "were"),
        none_clause=count_word(k, "it recognised nothing", "none of them recognised anything"))

# THE LANGUAGE-GAP SENTENCE. Renders when `n` (the run-derived gap count)
# is > 0 -- every unit nothing connection-shaped was read from this run,
# grouped by casefolded extension. THE WORDING CONSTRAINT (binding): this
# sentence must NEVER say the files are unread -- they are read, listed and
# counted; what is missing is CONNECTIONS, never readership. {n} is the
# total gap count; {per_group} renders each language-gap group row as
# "GROUP gap_count of total_count" (e.g. ".go 403 of 421"), joined by the
# renderer.
#
# PROPER PLURALIZATION (see FAM_GROUP_LABEL and fam_group_label(), the
# SAME slot shape, never a bare "(s)"): {file_word} is filled by count_word,
# "file" at a count of one and "files" at every other.
LANGUAGE_GAP_SENTENCE = "No connections were read from {n} {file_word} this run: {per_group}."


def language_gap_sentence(n, per_group):
    return LANGUAGE_GAP_SENTENCE.format(n=n, per_group=per_group,
                                        file_word=count_word(n, "file", "files"))


# THE EXPRESS SURFACE GAP (verified against express_pack.py's own CALL_RE).
# Renders in the method panel ONLY when express_pack DETECTED this run.
# Ordered "capability BEFORE limit": this wording states the pack's own
# capability first ("only app.get/post/... are read as routes") and closes
# on what is not ("app.all() ... are not").
EXPRESS_STRANGER_METHOD_NOTE = (
    "Express was tried and detected: only app.get/post/put/delete/patch/use calls, on "
    "a receiver this pack saw created in the same file, are read as routes — "
    "app.all(), app.options(), app.head() and a router's own .route() chain are not.")

# ORM DISCLOSURE. Internal dependency name -> a name a stranger has actually
# heard of -- the SAME shape/fallback law as PACK_DISPLAY above.
# ORM_DEPS_ENUM is DERIVED from this dict's own keys, so there is one
# enumeration to keep in sync, never two lists that can drift apart.
# Exact-name membership only (orchestrate.run_dialects intersects
# contract.probe_js_deps/probe_py_deps' union against this key set) --
# never substring, so a dependency merely named "django-rest-framework" or
# "prisma-client-extension" never falsely triggers the disclosure below.
# "@prisma/client" is the RUNTIME package every Prisma application actually
# imports, distinct from the "prisma" CLI, which is frequently a
# devDependency only, hoisted to a workspace root, or installed globally --
# so a repo declaring only the client package still gets the ORM
# disclosure. Maps to the SAME display name as "prisma": one library, two possible
# manifest entries, deduped by display name so they never render as two
# separate rows in one sentence.
ORM_DISPLAY = {
    "prisma": "Prisma",
    "@prisma/client": "Prisma",
    "sqlmodel": "SQLModel",
    "django": "Django",
}
ORM_DEPS_ENUM = frozenset(ORM_DISPLAY)

# ORM DISCLOSURE. Renders in the method panel ONLY when dialects.orm_deps
# (the run-derived enumeration orchestrate.run_dialects populated) is
# non-empty -- the absence law: "" for dialects=None, an empty
# DialectReport() (the unreadable-artifact posture, same as the stranger
# clause's second pin), or a genuine run whose manifests declared no ORM at
# all.
# {names} is ORM_DISPLAY's own name for every ORM dependency this run found,
# in dialects.orm_deps' own (sorted) order, deduped by display name (a repo
# can declare BOTH "prisma" and "@prisma/client"; the sentence names the
# library once). The wording avoids promising a schema the map cannot show:
# "show their schema only" would be a positive promise the page cannot keep
# -- schema.prisma sits outside ScanConfig.include_ext and is never even a
# scanned unit, and a SQLModel `class Hero(SQLModel, table=True)` mints no
# table fact either, so a genuine Prisma/SQLModel run shows NO tables at
# all, not "schema only". The sentence promises only what the trigger
# (manifest dependency presence) can actually establish.
# GUARD: "may" is the MEASURED word -- never sharpen it to "will not". A
# table those libraries touch CAN still surface through the raw-text tables
# lane (GRAMMARLESS_TABLE_SENTENCE below, and ambitgraph/tables.py's own
# no-lang-gate scan more generally: SQL-shaped text is read straight off the
# raw source regardless of what ORM sits on top of it) -- "will not appear"
# would be a lie about a lane this sentence's own trigger (manifest
# dependency presence) says nothing about.
ORM_DISCLOSURE_SENTENCE = ("Database access through {names} is not read — tables those "
                           "libraries touch may not appear in this map at all.")

# Failed-pack disclosure. The derived-from-the-run law applied to FAILURE,
# not just absence: a PackRun that carries detected=True AND failed=True was
# recognized but its extract() raised before producing a single fact, so
# neither silence (which would look like "nothing to report") nor that
# pack's own on-detection clause (which would describe reads that never
# happened) is honest. Renders INSTEAD of, never alongside, that pack's own
# on-detection clause. {name} is PACK_DISPLAY's own name for the pack that
# failed.
PACK_FAILED_SENTENCE = ("{name} was recognised here, but its reader could not finish this "
                        "run — its findings are absent, not empty.")

# THE GRAMMARLESS-TABLES DISCLOSURE. Renders in the method panel's
# tables-lane disclosure area, beside ZERO_DDL_BLIND_SENTENCE /
# KNOWN_LIMITATION_BLIND_SENTENCE (ambitgraph/tables.py's own
# always-present table-lane disclosures), ONLY when the unified table
# carries at least one TERMINAL-kind record (table/read|write|ddl) whose
# src unit's file extension has no comment-blanking grammar. Pinned as
# naming CURRENT,
# SHIPPED behavior by tests/test_map_stranger.py's own pin 3.5 -- a
# grammarless file's commented-out (or live-code) SQL still mints a
# measured-grade table fact, because comments cannot be blanked without a
# grammar; the identical text in a file WITH a grammar (e.g. a real .sql
# file) would instead be blanked or protected as a string literal, exactly
# as this sentence says.
GRAMMARLESS_TABLE_SENTENCE = (
    "In files whose language this map cannot parse, table statements are "
    "read straight from the text — comments included. A commented-out "
    "statement can still appear here."
)

# The artifact-absent state. ABSENCE CLAIMS NOTHING, BUT A CHECK THAT RAN SAYS
# IT CHECKED -- the same law the stranger clause runs on. The subject stays on
# what this RUN did, never on the reader's codebase, and the way onward points
# at a surface that actually exists (an offer whose target is unreachable is
# worse than no offer).
OVERVIEW_NO_LAYOUT = ("No whole-map layout was written for this run, so there is "
                      "nothing to draw here. The Library lists every unit the "
                      "scan read.")
# The artifact-STALE state: a run whose
# code changed since its layout was computed is a DIFFERENT fact from one
# that wrote nothing at all -- OVERVIEW_NO_LAYOUT is false of it too. A
# stale artifact is drawn NEVER (a picture computed from a population that
# no longer matches the code on disk would be exactly the guess-with-a-
# progress-bar this product refuses to ship); this sentence names why the
# tab shows nothing without claiming absence.
OVERVIEW_LAYOUT_STALE = ("A whole-map layout exists for this run, but the code has "
                         "changed since it was written, so this view will not draw "
                         "a picture that no longer matches it. The Library lists "
                         "every unit the current scan read.")
# The artifact-DRAWABLE-BUT-EMPTY state: a fresh, current layout that
# names zero islands (every unit isolated with no unit-to-unit records at
# all, or none scanned). Still a real, checked state -- never a blank
# <svg> a reader could mistake for a bug.
OVERVIEW_LAYOUT_EMPTY = ("The whole-map layout for this run is current, but it "
                         "connects nothing -- every unit the scan read stands "
                         "alone. The Library lists them.")


# --once writes the Graph, defaulted to the most-connected seed -- this
# clause names what the saved file is: one file, and every control on it
# works without a running map.
# What a saved map can do is a claim about the file, so it is stated from
# what the file actually carries. Its controls run inside it, which is why
# this sends no reader to a running map for them: being told a
# working control is dead costs the control, because it is never tried.
ONCE_GRAPH_NOTE = (" (one file, and every control on it works without a running map)")


# ---------------------------------------------------------------------------
# The family board + the unit page + the table page.
# ---------------------------------------------------------------------------


# The "(s)" plural idiom cannot survive objects.title_case (a "(" ends a
# word, so the "s" inside it starts a new one and gets capitalised --
# "Components — 134 Unit(S)"), so these labels carry a {file_word} or
# {function_word} slot that the helper beside each one fills with
# count_word, "file" at a count of one and "files" at every other.
# `dir` in FAM_GROUP_LABEL is a real repository path, so its block is
# rendered with block_open(..., cased=False) -- the same "identifiers are
# never re-cased" law that governs any panel carrying a real repository
# path.
FAM_GROUP_LABEL = "{dir} — {n} {file_word}"
FAM_DIR_TAG_UNITS = "{n} {file_word}"
FAM_DIR_TAG_FNS = "{n} {function_word}"


def fam_group_label(dirname, n):
    return FAM_GROUP_LABEL.format(dir=dirname, n=n,
                                  file_word=count_word(n, "file", "files"))


def fam_dir_tag_units(n):
    return FAM_DIR_TAG_UNITS.format(n=n, file_word=count_word(n, "file", "files"))


def fam_dir_tag_fns(n):
    return FAM_DIR_TAG_FNS.format(n=n, function_word=count_word(n, "function", "functions"))


# Data-plane only, never a GRAPH_LANES-painted section (see
# include/member-resolved's own registry row): the barrel-trace prose.
#
# The header wording itself, byte-exact -- unlike every sibling CONN_* label
# above, deliberately in full caps, marking this as the one section that is
# data-plane-only prose, never a painted graph lane (the same quarantine
# precedent include/member-resolved's own registry row and _SLOT_NAMES'
# comment already state).
CONN_MEMBER_RESOLVED = "TRACED THROUGH RE-EXPORTS — WHERE A NAME ORIGINATES"


GATE_INTERNAL = ("This file is not reachable over HTTP: the scan placed it "
                 "outside the declared webroot, in a server-only location, or behind a "
                 "security-constraint that denies it.")
GATE_CONTAINER_ROLE = ("A container auth-constraint names one or more roles "
                       "for this URL — an anonymous visitor cannot reach it.")
GATE_UNVERIFIED = ("This repository declares a security-constraint this "
                   "scan could not parse, so this URL's protection was NOT "
                   "verified.")
GATE_NO_GRAMMAR = ("This file's language has no blanking grammar in this "
                   "scan, so the configured gate rules were never matched "
                   "against it — refused rather than guessed.")
GATE_LABELLED = "The scan labelled this file's access gate {g}."
_GATE_RESERVED_SENTENCES = {
    "internal": GATE_INTERNAL,
    "container-role": GATE_CONTAINER_ROLE,
    "unverified": GATE_UNVERIFIED,
    "no-grammar": GATE_NO_GRAMMAR,
}


def gate_sentence(label):
    """-> already-escaped html. The four RESERVED engine labels get their
    own plain-words sentence; any other label is quoted verbatim inside
    <code> and nothing is inferred about what it means."""
    if label in _GATE_RESERVED_SENTENCES:
        return _GATE_RESERVED_SENTENCES[label]
    return GATE_LABELLED.format(g="<code>" + esc(label) + "</code>")


# A bare "{n} units" format string reads "Readers — 1 units" for a
# single-reader table, so the noun is a {file_word} slot filled by
# count_word, the same shape as FAM_GROUP_LABEL above.
TBL_READERS_LABEL = "Readers — {n} {file_word}"
TBL_WRITERS_LABEL = "Writers — {n} {file_word}"


def tbl_readers_label(n):
    return TBL_READERS_LABEL.format(n=n, file_word=count_word(n, "file", "files"))


def tbl_writers_label(n):
    return TBL_WRITERS_LABEL.format(n=n, file_word=count_word(n, "file", "files"))


# ---------------------------------------------------------------------------
# route/mount facts (express/fastapi/flask) + Supabase realtime channel
# table refs.
# ---------------------------------------------------------------------------

# Shared across every route pack that gains a mount fact -- the same
# "shown honestly rather than guessed" posture DIALECT_UNKNOWN_ROUTE_PATH
# already takes toward an unreadable path, one level up the call.
DIALECT_UNKNOWN_MOUNT_PREFIX = "mount prefix is built at runtime"

EXPRESS_BLIND_MOUNT = ("a route mount is read only from app.use(prefix, router) calls whose second "
                       "argument is a router this pack saw created in this same file — the same "
                       "local-receiver law EXPRESS_BLIND_LOCAL already states for routes; a router "
                       "built or imported elsewhere is not read as a mount.")
# No prefix= at all is read as a mount AT THE APPLICATION ROOT
# (FastAPI's own default), as in app.include_router(ledgers.router). A
# LITERAL prefix that does not start with '/'
# (including the empty-string default written explicitly) is not
# read as a mount -- that shape is genuinely distinct from "no keyword at
# all", and it gets no per-site note (FASTAPI_BLIND_MOUNT below states it).
FASTAPI_BLIND_MOUNT = ("include_router(...) is read as a mount only when its first argument is a bare "
                       "router name (or a dotted attribute whose head this file itself imports) — a "
                       "literal prefix= value that starts with '/' is read as a prefix mount, and no "
                       "prefix= keyword at all is read as a mount at the application root; a computed "
                       "router expression, or a literal prefix that does not start with '/' (including "
                       "the empty-string default written explicitly), is not read as a mount.")
FLASK_BLIND_MOUNT = ("register_blueprint(...) is read as a mount only when its first argument is a bare "
                     "blueprint name (or a dotted attribute whose head this file itself imports) — a "
                     "literal url_prefix= value that starts with '/' is read as a prefix mount, and no "
                     "url_prefix= keyword at all is read as a mount at the application root; a "
                     "computed blueprint expression, or a literal url_prefix that does not start with "
                     "'/', is not read as a mount.")

SUPABASE_BLIND_REALTIME = ("a realtime .channel(...).on('postgres_changes', ...) subscription is read "
                           "as a table reference only when its filter's table name is a plain string "
                           "literal, in JS/TS source — the Python client's realtime API is not read in "
                           "v1, and a computed or destructured filter is not read in either language; "
                           "the operation is always shown as read, since a subscription observes a "
                           "table's changes and never writes to it.")


# ---------------------------------------------------------------------------
# pack TableRefs (including realtime) fold
# into the SAME table-edge structures the Graph canvas and the table page
# read (each row carrying its own instrument, via the measured()
# voice, so an engine-SQL row and a client-API row are never blurred into
# one unlabelled fact); route/mount facts fold into unit->unit Graph edges
# (the route/mount row of the edge-kind registry above) where the mounted
# router resolves to a real unit via this scan's own facts.
# ---------------------------------------------------------------------------

# A DASHBOARD-ONLY table (no DDL anywhere in this repo) still gets a table
# PAGE and a table BOX on the canvas the moment ANY pack names it --
# "a node is an artifact that exists outside the code": a Supabase table is
# a real Postgres table whether or not this repo happens to carry its
# migration. This table's own DDL block still says so honestly
# (TBL_NO_DDL_NOTE) -- this label heads the
# panel beneath it that a purely-engine table never carries: the roster of
# units that reach it only through a client-API call, one row per unit,
# each row's own sentence naming its instrument.
TBL_CLIENT_API_LABEL = "Referenced through the client API"

# CAPPED-LIST convention: every peer panel on this same page leads with its
# own noun+count ("Readers — 30 units") -- this panel's label must too,
# with the same count_word-filled {file_word} slot as
# tbl_readers_label/tbl_writers_label just above.
TBL_CLIENT_API_LABEL_COUNTED = TBL_CLIENT_API_LABEL + " — {n} {file_word}"


def tbl_client_api_label(n):
    return TBL_CLIENT_API_LABEL_COUNTED.format(n=n, file_word=count_word(n, "file", "files"))


# ---------------------------------------------------------------------------
# THE DISPLAY-NAME PLANE. Page text never shows a bare registry kind slug
# ("table/read", "include/member-resolved"): every domain-statement
# sentence names a DISPLAY GROUP instead, the reader-language word the
# legend already uses where the legend already names something (LEGEND
# RULE). Several raw kinds share one display name on purpose --
# import.js/import.py/static/member-resolved are all "imports" to a
# reader who has never heard the word "member-resolved" -- so a group
# can be FED by one folded kind while a sibling kind in the SAME group is
# still zero; see display_kind_groups' own docstring for how a cell is
# decided once folding is in play. This dict is intentionally kind-shaped
# data, not a function of ALLOWED_KINDS.
# ---------------------------------------------------------------------------

KIND_DISPLAY = {
    "include/import.js": "imports",
    "include/import.py": "imports",
    # Folds into the same "imports" group as its py/js siblings above -- a
    # reader has never heard "include/import.java" as a distinct name from
    # plain "imports" either.
    "include/import.java": "imports",
    "include/static": "imports",
    "include/member-resolved": "imports",
    "include/require": "require() calls",
    "include/dynamic-import": "dynamic imports",
    "include/reexport": "re-exports",
    "include/dynamic": "dynamic includes",
    # LEGEND RULE: reference/script's display name matches
    # GRAPH_LEGEND_SCRIPT's own wording family -- the legend is the
    # reader's glossary, so a second word for the identical thing is never
    # invented.
    "reference/script": "browser scripts",
    # LEGEND RULE: GRAPH_LEGEND_CALLS opens with the identical word.
    "calls": "calls",
    "route/mount": "route mounts",
    "net/fetch-route": "calls to your own routes",
    # matched-ness rides the dash + the composition clause elsewhere on the
    # page, so the display name does not carry it a third time:
    # component-use and its matched sibling share one display name.
    "ui/component-use": "component usage",
    "ui/component-use-matched": "component usage",
    "event/emit": "events sent",
    "table/read": "table reads",
    "table/write": "table writes",
    "table/ddl": "table definitions",
}


def display_kind_groups(kinds):
    """-> an ORDERED, DEDUPED tuple of KIND_DISPLAY names for `kinds` (an
    iterable of registry kind keys). Order is FIRST-SIGHT order over
    `kinds` -- never re-sorted here, so a caller that already hands this
    sorted-by-kind-key input gets a canonically ordered result for free,
    without this function knowing or caring that it was sorted. A kind
    absent from KIND_DISPLAY falls back to its own raw key rather than
    raising, so a future kind added to the registry before its own display
    name lands is still shown, honestly, as itself, rather than crashing
    the sentence that would name it."""
    seen = set()
    out = []
    for k in kinds:
        name = KIND_DISPLAY.get(k, k)
        if name not in seen:
            seen.add(name)
            out.append(name)
    return tuple(out)



# ---------------------------------------------------------------------------
# mapllm -- THE CONDUCTOR's own printed sentences. Plain TERMINAL text,
# the same posture as reg.DAEMON_*/reg.GREETING above
# (ambit_map/mapllm.py prints every one of these through its own print_fn,
# exactly as ambit_map/cli.py's cmd_map already does toward reg.DAEMON_OPEN)
# -- never rendered as HTML, so no _fill/esc() escaping (there is nothing
# here for a hostile scanned repo to inject: every slot is a stage name from
# LLM_STAGES or a path this program itself built). The one exception is
# MAPLLM_STRANGER_CONNECTIONS_SENTENCE at the end of this section -- a
# served-page sentence, HTML, rendered through ob.note like
# reg.METHOD_ENRICH_LINE beside it.
# ---------------------------------------------------------------------------

MAPLLM_WATCHING = (
    "watching for stage {stage!r}'s results -- either save your "
    "assistant's journal to {incoming}, or have it write {results} "
    "directly; this command will harvest and continue automatically the "
    "moment one appears.")
MAPLLM_HARVESTED = "harvested stage {stage!r} -- advancing."
MAPLLM_DIRECT_RESULTS = (
    "found stage {stage!r}'s results already written at {results} -- "
    "advancing without a harvest step.")
MAPLLM_NO_PENDING_STAGE = (
    "scan is awaiting LLM results but no pending workflow script was "
    "found under {run_dir} -- this run is corrupted or was hand-edited; "
    "refusing to guess which stage to harvest.")
MAPLLM_HARVEST_FAILED = "the harvest for stage {stage!r} failed:\n{tail}"
# THE DETACHED PATH'S OWN TERMINAL LINE: the detached child's own
# MAPLLM_WATCHING print
# lands in ITS log file, never this terminal (it runs --foreground inside
# a process with no console of its own) -- this sentence, printed by the
# PARENT (the one process actually still attached to the user's
# terminal), says where the real, live answer is instead.
MAPLLM_FOLLOW_ON_PAGE = (
    "the map is served at {url}; the stage it is waiting for, and where "
    "your assistant's answer goes, are written to serve.log in this map's "
    "folder")
# THE LIVELOCK GUARD: a harvest or direct-door step that
# leaves the SAME stage still pending is a shape the pipeline is never
# supposed to produce (a silent no-op harvest, a results file the harvest
# wrote to the wrong path) -- refused honestly rather than re-harvesting
# the identical stage forever.
MAPLLM_NO_PROGRESS = (
    "harvested stage {stage!r}, but the scan still names {stage!r} as "
    "pending -- no progress was made, so this command refuses rather than "
    "re-harvesting the same stage forever.")

# The served library method panel (pinned by
# test_the_stranger_language_page_says_connections_await_a_later_tier), beside
# the existing no-connections disclosure (LANGUAGE_GAP_SENTENCE above)
# -- rendered ONLY when the
# run came through `ambit mapllm` over a repository carrying a stranger-
# language file (library._mapllm_stranger_note, gated on the groups tuple
# serve.MapState reads off the Plan, fail-closed). THE WORDING CONSTRAINT
# (the SAME law the language-gap sentence carries,
# tests/test_map_w6_stranger.py's
# test_d2_sentence_never_claims_the_files_are_unread): never says the files
# are UNREAD -- these files were read structurally; only their connections
# are not yet drawn.
#
# {groups}: "this language" needs a concrete antecedent, never a bare,
# unnamed claim -- the per-extension counts _stranger_extension_groups()
# detected, joined the SAME "{ext} {n}" per-group shape
# LANGUAGE_GAP_SENTENCE's own {per_group} slot already uses
# (language_gap_sentence(), just above).
MAPLLM_STRANGER_CONNECTIONS_SENTENCE = (
    "Connections are not yet drawn for this language — they arrive with a "
    "later tier ({groups}).")
_MAPLLM_STRANGER_GROUP_JOIN = ", "


def mapllm_stranger_connections_sentence(groups):
    """`groups`: an iterable of (ext, count) pairs -- joined as "{ext}
    {count}" (the language_gap_sentence()/{per_group} precedent just
    above), so "this language" always names the extension(s) it means.
    Never raises; an empty `groups` still renders (defensive -- the real
    caller, library._mapllm_stranger_note, only calls this when `groups`
    is non-empty, but this function never assumes that)."""
    per_group = _MAPLLM_STRANGER_GROUP_JOIN.join(
        "{0} {1}".format(ext, n) for ext, n in groups)
    return MAPLLM_STRANGER_CONNECTIONS_SENTENCE.format(groups=per_group)
