"""Regex-based JS/TS import-binding + call-site facts extraction.

FOR edges.py ONLY. Mirrors pycalls.py's role for Python exactly: a single,
per-file, single-pass extraction of everything edges.py's JS call-graph lane
needs. Cross-file resolution (module specifier -> repo file, tsconfig alias
loading, a default import's target-file lookup) lives in edges.py itself --
the SAME module boundary drawn for Python (_resolve_python_import et al.
live in edges.py, not pycalls.py).

THE RULE: an edge fires only for a
bare-name call whose name is bound in the caller's OWN file by a static
default/named/CJS-destructured import (never namespace, type-only, dynamic
import(), side-effect, or whole-module require -- no name-match fallback
anywhere, the caller's local name is never itself a resolution key), whose
specifier resolves in exactly one hop to a repo file, whose bound name's
ORIGINAL exported identifier is a repo-unique entry in the definer pool with
a function-kind target, agreeing with the import's resolved target by FILE
IDENTITY, excluding self, and never sitting inside the scope of a real
in-file parameter/destructuring shadow of that same name.

Regex, not a JS parser -- symbols.py's own header makes the same call for
extract_js_symbols and the argument carries over verbatim here: no AST
exists for this engine, and the module takes no esprima/acorn/typescript
dependency (a deliberate zero-dependency constraint). Every
shortcut is named where it is taken; regex-fidelity limits are noted at each
site they apply.
"""
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import symbols as sym

# ===========================================================================
# Per-file facts
# ===========================================================================


@dataclass
class JsFileFacts:
    """Everything edges.py's JS call-graph lane needs from one file, built
    in a single extraction pass.

    import_bindings -- bound_name -> {"spec": str, "orig_name": str|None,
        "form": "default"|"named"|"require_destructure"}. Only the THREE
        forms that can ever bind a directly-callable name are recorded at
        all (mirroring pycalls.py, where a plain `import X` binds nothing
        for the call lane) -- namespace, type-only (clause- or specifier-
        level), dynamic import(), side-effect import, and any require(...)
        form OTHER than a destructure are never recorded here: each is
        refused by name and is never a resolution key. orig_name is None
        ONLY for form=="default" (its target's
        own default-export identifier is not knowable from this file alone
        -- edges.py resolves it against the TARGET file); named and
        require_destructure always carry the real literal exported/
        destructured name (never the caller's own local alias -- the same
        precedent Python's via_symbols follows).
    call_sites -- (name, line) for every bare-name call site on FULLY
        blanked text (comments AND strings blanked), name length
        unfiltered here (min_name_len is applied by the caller, mirroring
        pycalls.py's call_sites contract exactly).
    shadow_regions -- name -> [(start_line, end_line), ...], one entry per
        real function/arrow parameter or destructuring binding that
        shadows `name` inside this file, giving the (inclusive) line range
        its body covers. This is the enforced half of the
        shadow rule -- a candidate call site whose own line falls inside
        one of these regions for that name is never emitted. Whether the
        shadowing scope is genuinely REACHED at runtime before the call
        site executes is a separate question this line-range check cannot
        answer -- a known limit, the same one the Python lane has for
        shadow reachability.
    """
    import_bindings: dict = field(default_factory=dict)
    call_sites: list = field(default_factory=list)
    shadow_regions: dict = field(default_factory=dict)

    # ---- Additional per-file facts (all default empty, so a
    # JsFileFacts(import_bindings=..., call_sites=..., shadow_regions=...)
    # positional/keyword construction needs none of them) ----
    #
    # import_binding_lines -- bound_name -> the 1-based line of the import
    # statement that created the binding. A separate field, deliberately
    # NOT folded into import_bindings' own dict: the import_bindings unit
    # tests pin import_bindings[name] with an EXACT dict== against
    # {"spec", "orig_name", "form"} only -- adding a fourth key there would
    # silently break them. edges.py's member-resolved lane is the only
    # consumer.
    #
    # reexports -- one entry per export-from STATEMENT (never per name):
    # {"spec": str, "names": "*" | ((orig, exported_as), ...), "type_only":
    # bool, "line": int}. Grammar: `export * from 'm'`, `export { a } from
    # 'm'`, `export { a as b } from 'm'`, `export type { T } from 'm'`
    # (type_only True for the whole site in the last form; an individual
    # `type` prefix inside an otherwise-plain `export { a, type B } from`
    # is parsed away to its bare name by the same _NAMED_SPECIFIER piece
    # parser an import clause already uses, but is not tracked per-name --
    # a re-export is a DECLARATION, true regardless of runtime callability,
    # so it is never dropped for being type-only the way an import
    # BINDING is.
    #
    # dynamic_imports -- (spec, line) for import('literal') sites,
    # LITERAL specifiers only, including the inner literal of a wrapped
    # form (next/dynamic(() => import('x')), React.lazy(() => import('x')))
    # -- the wrapper is ordinary surrounding JS around the same import(...)
    # call text, needing no special-casing to reach.
    #
    # dynamic_imports_refused -- count of import(...) call sites whose
    # argument is NOT a literal string (a variable, a template literal
    # with interpolation, a computed expression) -- never guessed at, only
    # counted (an unreadable specifier is counted, never resolved).
    #
    # sideeffect_imports -- (spec, line) for `import './x'` with no bound
    # name at all -- a DECLARATION of the same shape as include/import.js,
    # a grammar extension rather than a new kind.
    reexports: tuple = field(default_factory=tuple)
    dynamic_imports: tuple = field(default_factory=tuple)
    dynamic_imports_refused: int = 0
    sideeffect_imports: tuple = field(default_factory=tuple)
    import_binding_lines: dict = field(default_factory=dict)

    # import_statements -- the per-STATEMENT view: one
    # entry per static import DECLARATION -- {"spec": str, "line": int,
    # "type_only": bool, "multiline": bool} -- covering EVERY clause form
    # (default / named / namespace / mixed / type-only clause) PLUS a
    # side-effect import (merged in from the already-
    # extracted `sideeffect_imports` rather than re-matched -- one
    # extraction, one guard pass, never two). Unlike import_bindings,
    # this records EVERY statement regardless of what it binds (or binds
    # nothing at all): edges.py's includes lane needs the DECLARATION,
    # not the binding. edges.py's own single-line _JS_IMPORT (whose clause
    # span `[^;\n"']*?` excludes `\n`) cannot match a clause that spans a
    # newline, while _STATIC_IMPORT here (re.S, `\n` allowed in its clause)
    # binds one; without this view member_resolved's `through` could cite
    # a declaration with no include edge from the same source at all (not
    # unresolved -- ABSENT). Default empty tuple, so a positional/keyword
    # JsFileFacts(...) construction need not pass it.
    import_statements: tuple = field(default_factory=tuple)

    # exported_names -- the set of identifiers this module genuinely
    # exports under (`import { NAME } from thisModule` is real for
    # exactly these names) -- see _extract_exported_names' own docstring.
    # edges.py's member-resolved trace uses this as its terminal
    # test instead of the top-level DECLARED-name set (symbols.py's own
    # `symbols` list, which includes a private, never-exported helper).
    exported_names: frozenset = field(default_factory=frozenset)

    # exported_type_names -- the TYPE-SPACE half of the export set
    # (`export interface X`, `export type X = ...`, `export const enum X`
    # -- fully erased at compile time, unlike a plain `export enum`, which
    # is a runtime object and lives in exported_names). Without it a
    # type-heavy barrel (a `types/index.ts` of `export *` sites)
    # is invisible to the member-resolved
    # trace even though a type export is exactly as DECLARED as a
    # value export.
    exported_type_names: frozenset = field(default_factory=frozenset)

    # ---- HTTP-request / event / component-use site facts (all default
    # empty/zero, so a positional/keyword JsFileFacts(...)
    # construction need not pass them) ----
    #
    # request_sites -- one entry per client HTTP call site with a LITERAL
    # path argument: {"path": str, "line": int, "method_hint": str,
    # "is_external": bool}. fetch("...") and axios.get/post/put/delete/
    # patch/head/options("...") only (claim net/fetch-route's own engine-
    # side half; the COMPOSED-route JOIN this feeds is product-side, out
    # of this module entirely). method_hint is the literal HTTP verb when
    # the callee names it (axios.<verb>), else "" (a bare fetch() never
    # names a verb in its first argument). is_external is True for a
    # scheme:// or protocol-relative //... path -- recorded honestly, not
    # dropped here; the JOIN excludes external targets by its own rule.
    #
    # request_sites_refused -- count of a candidate fetch()/axios.<verb>()
    # call site whose first argument is NOT a literal string (a variable,
    # a template with interpolation, a computed expression) -- never
    # guessed at, only counted.
    request_sites: tuple = field(default_factory=tuple)
    request_sites_refused: int = 0

    # event_sites -- one entry per app-channel emit/listen site:
    # {"role": "emit"|"listen", "system": str, "channel": str, "line":
    # int}, for three ENUMERATED channel systems only (claim event/emit +
    # event/listen's engine-side half; the PAIRING join is product-side):
    #   "eventemitter" -- X.emit("name") / X.on("name") where X is not a
    #       DOM/window/document receiver (_DOM_RECEIVER_NAMES).
    #   "postmessage"  -- a worker postMessage({type: "..."}) call (emit)
    #       or a `.data.type === "..."` / `.data.channel === "..."`
    #       discriminator (listen), literal channel/type only.
    #   "customevent"  -- new CustomEvent("name") (emit) / X.addEventListener
    #       ("name", ...) (listen), for a name NOT in the explicit DOM-
    #       built-in exclusion set (_DOM_BUILTIN_EVENT_NAMES) -- a built-in
    #       name on ANY target is never recorded as an app channel.
    #
    # event_sites_refused -- count of a candidate site whose channel/type/
    # name argument is not a literal string -- never guessed, only counted.
    event_sites: tuple = field(default_factory=tuple)
    event_sites_refused: int = 0

    # component_use_sites -- one entry per JSX tag whose name is
    # Capitalized (the component convention): {"tag": str, "line": int}
    # (claim ui/component-use's engine-side half; the import-binding-chain
    # RESOLUTION this feeds -- re-exports followed to a real definition --
    # is product-side). No refusal counter: a JSX tag name is always a
    # bare identifier text, never an expression that can be "non-literal"
    # the way a call argument can.
    component_use_sites: tuple = field(default_factory=tuple)


_JS_KEYWORDS = {
    "if", "for", "while", "switch", "catch", "function", "do", "else",
    "try", "return", "throw", "new", "yield", "typeof", "instanceof",
    "in", "of", "void", "delete", "with", "finally", "class", "await",
    "async", "super", "this", "import", "export", "default", "case",
    "break", "continue", "extends", "static", "get", "set", "true",
    "false", "null", "undefined", "constructor",
}

# ===========================================================================
# Import-clause extraction. Two guards, referenced by name below:
#
# The two-view cross-check -- matching runs on blank_comments_only(ext, raw)
# (comments blanked, STRINGS KEPT, since the module specifier lives in a
# string this tier's own callers must read). But that same string-preserving
# property means an import STATEMENT whose entire text sits inside a real
# string or template literal -- a codegen template, a fixture string, a
# doc-comment example written as a string -- is matched too: a false
# edge on perfectly valid JavaScript. So every match
# is CROSS-CHECKED against blank_for_ext(ext, raw) (full blanking --
# comments AND strings gone) at the match's own CLAUSE span -- a real import
# clause never legitimately contains a string (the quote-guard below makes
# that structural, not assumed), so the two blanked variants must read
# IDENTICALLY there for a genuine statement. Matching cannot run on
# blank_for_ext directly: it blanks a string's own delimiting quote
# characters along with its content, so the quote-anchored spec pattern
# (`['"](?P<spec>...)['"]`) can never match blank_for_ext text at all --
# only blank_comments_only keeps the real quotes a genuine spec needs.
# See _extract_import_bindings's own _is_real() check, the only place
# this cross-check happens.
#
# The quote-guard -- the clause body excludes quote characters. Without
# that exclusion, a semicolon-less side-effect import (`import "./x"`, no
# `;`, the Prettier "semi": false style) with no "from" on its own line
# could swallow PAST its own string literal, across the newline, into a
# FOLLOWING statement's own quoted content -- including a legal
# `export { X } from "M"` re-export, misreading X as a NAMED IMPORT
# BINDING even though a re-export creates no local binding at all, or
# corrupting a nearby genuine import's own spec. A real import clause
# (identifiers, commas, `as`, `type`, braces, whitespace) never
# legitimately contains a quote character -- `'`, `"`, and `` ` `` are
# excluded from the clause body outright, so the match can never cross a
# string-literal boundary in the first place, quote-guarded exactly the
# way the reserved word `import` already blocks crossing a NEXT import
# statement's own boundary.
# ===========================================================================

# NOT line-anchored, NOT single-line: a prettier-formatted multi-line
# `import {\n  a,\n  b,\n} from "m"` is the common shape in a React/TS repo,
# not the exception. The clause can never contain the literal word `import`
# (a reserved word, never a real identifier) -- this is what stops a
# semicolon-less side-effect import from swallowing the FOLLOWING import
# statement's own clause; a plain `[^;]` exclusion alone cannot see that
# boundary at all. Quote characters are excluded too (the quote-guard, above).
#
# The clause body is unbounded (lazy, "one or more"): a wrapped barrel
# import (a large icon-library or UI-barrel named-specifier list) can run
# to thousands of clause characters, and a length cap would make the
# match fail OUTRIGHT past that point (no import_statements entry AT ALL,
# not merely unresolved), reproducing the exact blind class this extractor
# exists to close -- and making the multi-line lane strictly WEAKER than
# edges.py's own single-line `_JS_IMPORT`, which has no length cap at all.
# The character-class exclusions above (no `;`, no quote, no literal
# `import`) are what stop the match from crossing a real statement
# boundary -- the LENGTH is not the safety mechanism, so the unbounded
# clause keeps the boundary guard intact, the same unbounded
# posture `_JS_IMPORT` relies on safely.
#
# The clause takes one of three forms, each failing at once where it cannot
# start, so a long run of spaces after `import` that never reaches `from` is
# read in linear time: a lone newline; a clause that opens on a character
# other than a space or tab and ends on one other than a space, tab or
# newline; or, for a clause of whitespace alone, the one space or tab before
# a newline that the run after `import` gives back.
_STATIC_IMPORT = re.compile(
    r'\bimport[ \t]+(?P<typeonly>type[ \t]+)?'
    # the clause: a lone newline; or text that opens on neither a space nor a tab and ends on no whitespace;
    # or the one space or tab just before a newline
    r'(?P<clause>\n|(?![ \t])(?:(?!\bimport\b)[^;\'"`])*?(?!\bimport\b)[^;\'"` \t\n]|[ \t](?=\n))'
    r'[ \t\n]+from[ \t]+[\'"](?P<spec>[^\'"]+)[\'"]', re.S
)
_CONST_REQUIRE = re.compile(
    r'(?m)^[ \t]*(?:export[ \t]+)?(?:const|let|var)[ \t]+'
    r'(?P<binder>\{[^}]*\})[ \t]*='
    r'[ \t]*require\(\s*[\'"](?P<spec>[^\'"]+)[\'"]\s*\)'
)
_NAMED_SPECIFIER = re.compile(
    r'(?P<typeonly>type[ \t]+)?(?P<orig>[A-Za-z_$][\w$]*)'
    r'(?:[ \t]+as[ \t]+(?P<alias>[A-Za-z_$][\w$]*))?'
)


def _parse_static_import_clause(clause: str) -> list:
    """clause is everything between 'import ' and ' from', with any
    leading top-level 'type ' already stripped by the caller. Returns
    binding dicts {bound, orig, form, type_only}; a namespace piece
    (`* as ns`) is parsed out and DISCARDED -- never a callable
    binding."""
    clause = clause.strip()
    default_part, brace_part = None, None
    m_ns = re.search(r'\*\s*as\s+[A-Za-z_$][\w$]*', clause)
    if m_ns:
        clause = clause[:m_ns.start()] + clause[m_ns.end():]
    m_brace = re.search(r'\{([^}]*)\}', clause)
    if m_brace:
        brace_part = m_brace.group(1)
        clause = clause[:m_brace.start()] + clause[m_brace.end():]
    rest = clause.replace(",", "").strip()
    if rest:
        default_part = rest

    bindings = []
    if default_part:
        bindings.append({"bound": default_part, "orig": None,
                         "form": "default", "type_only": False})
    if brace_part is not None:
        for piece in brace_part.split(","):
            piece = piece.strip()
            if not piece:
                continue
            m = _NAMED_SPECIFIER.match(piece)
            if not m:
                continue
            orig = m.group("orig")
            alias = m.group("alias")
            bindings.append({"bound": alias or orig, "orig": orig,
                             "form": "named",
                             "type_only": bool(m.group("typeonly"))})
    return bindings


def _parse_require_binder(binder: str) -> list:
    """binder is always a `{...}` destructure here (the caller only invokes
    this for _CONST_REQUIRE's brace-form binder) -- a bare `const x =
    require(...)` is refused, never parsed into a binding at all (see
    extract_js_file_facts)."""
    inner = binder[1:-1] if binder.endswith("}") else binder[1:]
    bindings = []
    for piece in inner.split(","):
        piece = piece.strip()
        if not piece:
            continue
        m = re.match(r'(?P<orig>[A-Za-z_$][\w$]*)'
                     r'(?:[ \t]*:[ \t]*(?P<alias>[A-Za-z_$][\w$]*))?', piece)
        if not m:
            continue
        orig = m.group("orig")
        alias = m.group("alias")
        bindings.append({"bound": alias or orig, "orig": orig,
                         "form": "require_destructure", "type_only": False})
    return bindings


def _extract_import_bindings(full_blanked: str, comments_blanked: str) -> tuple:
    """The two-view cross-check: matches run on `comments_blanked`
    (comments blanked, strings KEPT -- required, since the spec lives
    inside a real quoted string that blank_for_ext blanks away entirely,
    quote delimiters included). Each match is CROSS-CHECKED against
    `full_blanked` at its own CLAUSE (or, for require(...), BINDER) span:
    a real clause/binder never legitimately contains a string (the
    quote-guard on the clause pattern enforces this structurally), so
    `full_blanked` and `comments_blanked` must read IDENTICALLY there for
    a genuine statement. If they differ, the matched text was not real
    code -- it sat inside an OUTER real string or template literal that
    `comments_blanked` preserves (the payload a `blank_comments_only`
    caller needs) but `full_blanked` correctly blanks away as one opaque
    span -- and the match is discarded (no false edge from an import
    statement written inside a codegen template or fixture string).
    `full_blanked` and `comments_blanked` are the two blankings of the
    exact same raw text (identical length, identical line positions --
    symbols.py's own blanking model), so a `full_blanked` slice at any
    `comments_blanked` match's own offsets is always a valid, aligned
    slice.

    The statement-position guard, a second and independent one. The span
    cross-check above holds only where the blanker ends a string where the
    language does. A template literal standing inside another's `${...}`
    is read as part of the outer string, so
    `` const s = `outer ${`inner import { x } from "y"`} end` `` is one
    blanked span in `full_blanked` and the cross-check discards the clause
    by itself. A literal the blanker CANNOT close is another matter: it is
    read as ending at its first backtick (symbols.blank's `report` lists
    its line), and the rest of its text then reads as live code in BOTH
    blanked variants -- the clause compares equal. So a genuine
    import/require statement must also sit at a
    STATEMENT position in the fully blanked text -- the text on its own
    line before the keyword, right-stripped, must be empty (statement is
    the first thing on the line) or end in one of `;{}()` (immediately
    follows a statement/block boundary or an opening paren). String text
    that follows a word on its line does not satisfy this; string text
    that begins a line of its own does, which is why this guard stands
    behind the cross-check and not in its place -- see
    _at_statement_position below, the sole home of this check.

    Also returns `lines`, bound_name -> the 1-based line of
    the import/require statement that created the binding -- a SEPARATE
    dict from `bindings` itself (see JsFileFacts.import_binding_lines'
    own docstring for why: the import_bindings unit tests pin bindings[name]
    with an exact dict== against exactly {"spec", "orig_name", "form"})."""
    bindings = {}
    lines = {}

    def _record(b, line_no):
        if b["type_only"]:
            return   # a TS type has no runtime callable value -- refused
                     # up front, never merely unresolved
        bindings[b["bound"]] = {"spec": b["spec"], "orig_name": b["orig"],
                                "form": b["form"]}
        lines[b["bound"]] = line_no

    def _is_real(span) -> bool:
        start, end = span
        return full_blanked[start:end] == comments_blanked[start:end]

    def _at_statement_position(kw_start) -> bool:
        nl = full_blanked.rfind("\n", 0, kw_start)
        before = full_blanked[nl + 1:kw_start].rstrip()
        return before == "" or before[-1] in ";{}()"

    for m in _STATIC_IMPORT.finditer(comments_blanked):
        if not _is_real(m.span("clause")) or not _at_statement_position(m.start()):
            continue   # this "import" text lives inside a real
                       # string or template literal -- never a real
                       # statement.
        spec = m.group("spec")
        top_type_only = bool(m.group("typeonly"))
        line_no = comments_blanked.count("\n", 0, m.start()) + 1
        for b in _parse_static_import_clause(m.group("clause")):
            b["spec"] = spec
            b["type_only"] = b["type_only"] or top_type_only
            _record(b, line_no)

    for m in _CONST_REQUIRE.finditer(comments_blanked):
        if not _is_real(m.span("binder")) or not _at_statement_position(m.start()):
            continue   # the require(...) analog.
        spec = m.group("spec")
        line_no = comments_blanked.count("\n", 0, m.start()) + 1
        for b in _parse_require_binder(m.group("binder")):
            b["spec"] = spec
            _record(b, line_no)

    return bindings, lines


# ===========================================================================
# Re-export / dynamic import / side-effect import grammar. Same
# two-view guard discipline as _extract_import_bindings above -- factored
# into two standalone helpers so the extractors below can reuse them;
# _extract_import_bindings keeps its own inline copies of the same two
# checks.
# ===========================================================================

def _two_view_real(full_blanked: str, comments_blanked: str, span: tuple) -> bool:
    """The two-view cross-check: a genuine clause never legitimately
    contains a quote, so the two blanked variants must read IDENTICALLY at a
    real clause's own span; a mismatch means the matched text sat inside an
    outer real string or template literal that only comments_blanked
    preserves. Identical discipline to _extract_import_bindings's own
    _is_real, factored out for reuse by every grammar extractor."""
    start, end = span
    return full_blanked[start:end] == comments_blanked[start:end]


def _stmt_position(full_blanked: str, kw_start: int) -> bool:
    """The statement-position guard, factored out for reuse -- identical
    to _extract_import_bindings's own _at_statement_position."""
    nl = full_blanked.rfind("\n", 0, kw_start)
    before = full_blanked[nl + 1:kw_start].rstrip()
    return before == "" or before[-1] in ";{}()"


# `clause` spans "export" .. the string's opening quote (never the spec
# itself -- spec legitimately reads differently between the two blankings,
# same reason _STATIC_IMPORT's own clause group excludes it). Quotes and
# backticks are excluded from the brace body (the quote-guard, reused): a
# real export-from clause never legitimately contains one.
_EXPORT_STAR_FROM = re.compile(
    r'\bexport[ \t]+(?P<clause>(?P<typeonly>type[ \t]+)?\*)[ \t]*'
    r'from[ \t]+[\'"](?P<spec>[^\'"]+)[\'"]'
)
# `export * as ns from 'm'` (ES2020): a real, common re-export declaration,
# carried under a SEPARATE
# names-sentinel ("namespace", never "*"): unlike `export * from`, this
# form creates exactly ONE namespace binding (`ns`) -- an importer must
# write `import { ns } from './barrel'` then `ns.member`, never `import {
# member } from './barrel'` directly -- so it must NEVER enter the
# member-resolved star-path trace (_resolve_member_through's star branch
# only ever looks at names == "*"); doing so would manufacture a
# false member-resolved edge, which the exported-name check
# (_module_defines_name / exported_names) exists to prevent. It still
# produces a real include/reexport EDGE (the source
# file DOES declare that its `ns` binding originates in the target
# module) -- extract_includes_for_file reads "names" only to pass it
# through, never to gate the edge.
_EXPORT_STAR_AS_FROM = re.compile(
    r'\bexport[ \t]+(?P<clause>(?P<typeonly>type[ \t]+)?\*[ \t]+as[ \t]+'
    r'[A-Za-z_$][\w$]*)[ \t]*from[ \t]+[\'"](?P<spec>[^\'"]+)[\'"]'
)
_EXPORT_NAMED_FROM = re.compile(
    r'\bexport[ \t]+(?P<clause>(?P<typeonly>type[ \t]+)?\{[^}\'"`]*\})'
    r'[ \t\n]*from[ \t]+[\'"](?P<spec>[^\'"]+)[\'"]', re.S
)
# A side-effect import has NO clause at all between `import` and the quoted
# spec -- distinct in shape from both _STATIC_IMPORT (always has a `from`
# clause with real binding text) and a dynamic import('x') call (requires
# an immediate '(', never whitespace-then-quote).
#
# `clause` is the `import` keyword itself (never extended through the
# opening quote -- blank_for_ext blanks a string's own delimiter quotes
# too, so a span reaching the quote reads as a SPACE in full_blanked even
# for a genuinely real statement, breaking the common case; every other
# clause span in this file stops short of the opening quote for the same
# reason). A `clause` spanning only `[ \t]+` -- pure whitespace -- would
# read IDENTICALLY in full_blanked (which turns an entire string/template
# span into spaces) and comments_blanked (which preserves it) no matter
# where the fake text sits, so the two-view cross-check below could never
# fire for this grammar. For a real statement `import` is ordinary code,
# untouched by either blanking mode, so both views agree; for a fake one
# living inside a real string/template, `import` itself sits inside the
# blanked span -- spaces in full_blanked, the literal word in
# comments_blanked -- a genuine mismatch the guard catches (e.g. a
# template literal on its own line, a shape a whitespace-only span could
# never reject).
_SIDE_EFFECT_IMPORT = re.compile(r'(?P<clause>\bimport)[ \t]+[\'"](?P<spec>[^\'"]+)[\'"]')
# The literal form; `clause` is everything between `import` and the opening
# quote (the call parens and any whitespace), so the two-view cross-check
# never touches the spec itself.
#
# `(?:,[^)]*)?` optionally allows a trailing attributes clause before the
# closing `[ \t\n]*\)`: an ES2025 import-attributes call
# (`import("./x", { with: { type: "json" } })`) has a literal specifier
# but a trailing `, {...}` clause before `)`. A pattern requiring the
# quote to be followed immediately (mod whitespace) by the closing paren
# would send that call to the ANY counter, where it would be refused under
# the WRONG disclosed reason (the disclosed refusal reason says refusal
# means "not a literal string", which is false for this shape). The
# attributes clause is bounded to "no nested `)`", the same safe-direction
# miss discipline as every other never-guess clause in this module: a
# genuinely parenthesized attributes expression simply falls through to a
# refusal instead of a false accept, never the reverse).
_DYNAMIC_IMPORT_LITERAL = re.compile(
    r'\bimport(?P<clause>[ \t\n]*\([ \t\n]*)[\'"](?P<spec>[^\'"]+)[\'"]'
    r'[ \t\n]*(?:,[^)]*)?\)', re.S
)
# Every import(...) CALL, literal or not -- used only to find and count the
# non-literal ones (the literal regex above already claims its own spans).
#
# Both this regex and the literal one above allow a newline between
# `import` and `\(` (`[ \t\n]*`): `import\n("./x")` is a real, if
# unusually formatted, dynamic import, and a pattern admitting only
# [ \t]* there would match NEITHER regex, producing no edge and no
# refusal: silence, against the never-silence law for dynamic imports.
_DYNAMIC_IMPORT_ANY = re.compile(r'\bimport[ \t\n]*\(')


def _extract_reexports(full_blanked: str, comments_blanked: str) -> tuple:
    """Re-exports: `export * from 'm'`, `export { a } from 'm'`, `export
    { a as b } from 'm'`, `export type { T } from 'm'` -- a DECLARATION,
    always emitted (never dropped for being type-only the way an import
    BINDING is; a re-export declares provenance regardless of runtime
    callability). One entry per export-from STATEMENT. Always a statement,
    so the statement-position guard applies exactly as it does for a
    static import."""
    sites = []
    for m in _EXPORT_STAR_FROM.finditer(comments_blanked):
        if not _two_view_real(full_blanked, comments_blanked, m.span("clause")) \
                or not _stmt_position(full_blanked, m.start()):
            continue   # lives inside a real string/template literal
        line = comments_blanked.count("\n", 0, m.start()) + 1
        sites.append({"spec": m.group("spec"), "names": "*",
                     "type_only": bool(m.group("typeonly")), "line": line})
    for m in _EXPORT_STAR_AS_FROM.finditer(comments_blanked):
        if not _two_view_real(full_blanked, comments_blanked, m.span("clause")) \
                or not _stmt_position(full_blanked, m.start()):
            continue   # lives inside a real string/template literal
        line = comments_blanked.count("\n", 0, m.start()) + 1
        # "namespace", never "*" -- see _EXPORT_STAR_AS_FROM's own comment:
        # this must never enter the member-resolved star-path trace.
        sites.append({"spec": m.group("spec"), "names": "namespace",
                     "type_only": bool(m.group("typeonly")), "line": line})
    for m in _EXPORT_NAMED_FROM.finditer(comments_blanked):
        if not _two_view_real(full_blanked, comments_blanked, m.span("clause")) \
                or not _stmt_position(full_blanked, m.start()):
            continue
        inner = m.group("clause")
        brace_start = inner.index("{")
        names = []
        for piece in inner[brace_start + 1:-1].split(","):
            piece = piece.strip()
            if not piece:
                continue
            # the SAME piece grammar an import clause's brace part already
            # parses (_NAMED_SPECIFIER) -- reused verbatim rather than
            # re-derived: "a, type B as C" is the identical shape.
            pm = _NAMED_SPECIFIER.match(piece)
            if not pm:
                continue
            orig = pm.group("orig")
            alias = pm.group("alias")
            names.append((orig, alias or orig))
        line = comments_blanked.count("\n", 0, m.start()) + 1
        sites.append({"spec": m.group("spec"), "names": tuple(names),
                     "type_only": bool(m.group("typeonly")), "line": line})
    sites.sort(key=lambda s: s["line"])
    return tuple(sites)


def _extract_dynamic_imports(full_blanked: str, comments_blanked: str) -> tuple:
    """Dynamic imports: import('literal'), including the inner literal of a wrapped
    form (next/dynamic(() => import('x')), React.lazy(() => import('x')))
    -- the wrapper is ordinary surrounding JS around the same import(...)
    call text, reached with no special-casing. A dynamic import is an
    EXPRESSION, not a statement -- it can sit anywhere a value can (an
    arrow body, a JSX attribute, a ternary branch) -- so only the two-view
    span guard applies; there is no statement position to require. Returns
    (dynamic_imports, refused_count): a non-literal argument (a variable, a
    template with interpolation, a computed expression) is counted, never
    guessed at (the literal text of its specifier is simply never read)."""
    literal_spans = []
    sites = []
    for m in _DYNAMIC_IMPORT_LITERAL.finditer(comments_blanked):
        if not _two_view_real(full_blanked, comments_blanked, m.span("clause")):
            continue
        line = comments_blanked.count("\n", 0, m.start()) + 1
        sites.append((m.group("spec"), line))
        literal_spans.append(m.span())
    sites.sort(key=lambda t: t[1])
    refused = 0
    for m in _DYNAMIC_IMPORT_ANY.finditer(comments_blanked):
        if not _two_view_real(full_blanked, comments_blanked, m.span()):
            continue   # this "import(" text sits inside a real string --
                       # never a real call site, never counted either way
        if any(s <= m.start() < e for s, e in literal_spans):
            continue   # this IS one of the literal sites recorded above
        refused += 1
    return tuple(sites), refused


def _extract_sideeffect_imports(full_blanked: str, comments_blanked: str) -> tuple:
    """Side-effect imports: `import './x'` -- no bindings at all, the same DECLARATION
    shape as include/import.js. Cannot collide with a real `import NAME
    from "spec"` / `import { ... } from "spec"` (both have non-quote text
    between `import` and the string) nor with a dynamic import('x') call
    (that requires an immediate '(', never whitespace-then-quote)."""
    sites = []
    for m in _SIDE_EFFECT_IMPORT.finditer(comments_blanked):
        if not _two_view_real(full_blanked, comments_blanked, m.span("clause")) \
                or not _stmt_position(full_blanked, m.start()):
            continue
        line = comments_blanked.count("\n", 0, m.start()) + 1
        sites.append((m.group("spec"), line))
    sites.sort(key=lambda t: t[1])
    return tuple(sites)


def _extract_import_statements(full_blanked: str, comments_blanked: str,
                                sideeffect_imports: tuple) -> tuple:
    """The per-STATEMENT view -- one entry per
    static import declaration, {"spec", "line", "type_only", "multiline"},
    regardless of what (or nothing) the clause binds. Reuses _STATIC_IMPORT
    verbatim (it is already multi-line-safe -- re.S, and its own clause
    class never excluded `\n` the way edges.py's independent _JS_IMPORT
    regex does), with the SAME two-view + statement-position guard
    discipline every other grammar extractor in this module already
    applies. `sideeffect_imports` is threaded in rather than re-matched --
    the side-effect DECLARATION shape (`import './x'`, no clause at all)
    already went through its own guarded extraction once; a side-effect
    import is never type-only (TypeScript has no `import type './x'`
    side-effect form).

    "multiline" -- True
    when the statement's own match span (from the `import` keyword through
    the closing spec quote) crosses a newline -- the EXACT condition under
    which edges.py's `_JS_IMPORT` (whose own clause span excludes `\n`
    outright) could NOT have matched this same statement. edges.py's
    includes lane uses this flag, not a (line, target) guess, to decide
    whether a statement is genuinely new: two DISTINCT statements can
    share one physical line and resolve to the same target (two imports
    of the same module, one single-line and one wrapped), and a
    (line, target) key alone cannot tell them apart -- multiline is
    computed once, here, from the real source span, never guessed."""
    sites = []
    for m in _STATIC_IMPORT.finditer(comments_blanked):
        if not _two_view_real(full_blanked, comments_blanked, m.span("clause")) \
                or not _stmt_position(full_blanked, m.start()):
            continue   # lives inside a real string/template literal
        line = comments_blanked.count("\n", 0, m.start()) + 1
        multiline = "\n" in comments_blanked[m.start():m.end()]
        sites.append({"spec": m.group("spec"), "line": line,
                     "type_only": bool(m.group("typeonly")),
                     "multiline": multiline})
    for spec, line in sideeffect_imports:
        # a side-effect import is one quoted string literal with no
        # clause at all -- it can never itself span a newline the way a
        # brace clause can, and it is already produced by edges.py's own
        # direct sideeffect_imports loop, so it must never be re-added
        # here.
        sites.append({"spec": spec, "line": line, "type_only": False,
                     "multiline": False})
    sites.sort(key=lambda s: s["line"])
    return tuple(sites)


# ===========================================================================
# The EXPORTED-name set a module genuinely re-export-traces through --
# distinct from symbols.py's own top-level DECLARED-name set (which lists
# every top-level function/class/const regardless of whether `export` ever
# appears on it). A star-path trace ends on "this module EXPORTS N",
# never on "this module DEFINES a top-level symbol named N": a module's
# own private (unexported) helper would be indistinguishable from a real
# export the moment ANY `export * from` sat between the importer and it.
# Only the forms that make a name reachable as `import { N } from
# thisModule` count: a direct `export function/class/const/let/var N`
# (never `export default ...` -- reached only via a default import, a
# different lookup entirely, out of scope for a named/CJS-destructured
# trace) and a bare `export { a as b };` list with no `from` clause
# (contributes the EXPORT-FACING name -- `b` if aliased, else `a` --
# exactly the same (orig, exported_as) pairing _extract_reexports already
# uses for a from-clause reexport).
#
# Runs over full_blanked ONLY (never comments_blanked, no two-view
# guard needed): full_blanked already turns an entire string/template
# span -- including any fake `export function X` text living inside it,
# the word `export` itself included -- into spaces, so a fake declaration
# can never match `^[ \t]*export` at all, regardless of where inside the
# literal it sits. Simpler than the two-view cross-check and structurally
# immune to that guard's own vacuous-clause failure mode (see
# _SIDE_EFFECT_IMPORT's comment above).
# ===========================================================================

_EXPORT_FUNCTION_DECL = re.compile(
    r'(?m)^[ \t]*export[ \t]+(?:async[ \t]+)?function\*?[ \t]+'
    r'([A-Za-z_$][\w$]*)')
_EXPORT_CLASS_DECL = re.compile(
    r'(?m)^[ \t]*export[ \t]+(?:abstract[ \t]+)?class[ \t]+'
    r'([A-Za-z_$][\w$]*)')
_EXPORT_VAR_DECL = re.compile(
    # (?!enum\b): `export const enum X` is a TYPE-SPACE declaration (fully
    # erased) handled by _EXPORT_CONST_ENUM_DECL below -- without the
    # lookahead this pattern would capture the word "enum" as a value name.
    r'(?m)^[ \t]*export[ \t]+(?:const|let|var)[ \t]+(?!enum\b)'
    r'([A-Za-z_$][\w$]*)')
# a plain `export enum X` compiles to a real runtime object -- VALUE set:
_EXPORT_ENUM_DECL = re.compile(
    r'(?m)^[ \t]*export[ \t]+enum[ \t]+([A-Za-z_$][\w$]*)')
# type-space declarations (fully erased at compile time):
_EXPORT_INTERFACE_DECL = re.compile(
    r'(?m)^[ \t]*export[ \t]+interface[ \t]+([A-Za-z_$][\w$]*)')
_EXPORT_TYPE_ALIAS_DECL = re.compile(
    # `export type X = ...` / `export type X<T> = ...` -- the lookahead
    # for `=` or `<` refuses the bare-list form `export type { A };`,
    # which is _EXPORT_BARE_LIST's grammar, never a type declaration.
    r'(?m)^[ \t]*export[ \t]+type[ \t]+([A-Za-z_$][\w$]*)[ \t]*(?=[=<])')
_EXPORT_CONST_ENUM_DECL = re.compile(
    r'(?m)^[ \t]*export[ \t]+const[ \t]+enum[ \t]+([A-Za-z_$][\w$]*)')
# A bare export list -- `export { a, b as c };` -- MUST NOT also match a
# from-clause reexport (`export { a } from 'm'`, already the re-export
# grammar): the negative lookahead refuses when `from` follows the brace.
_EXPORT_BARE_LIST = re.compile(
    r'\bexport[ \t]+(?:type[ \t]+)?\{(?P<inner>[^}\'"`]*)\}'
    r'(?![ \t\n]*from\b)')


def _extract_exported_names(full_blanked: str) -> frozenset:
    """The set of identifiers by which another file can genuinely write
    `import { NAME } from thisModule` -- the member-resolved trace's terminal test."""
    names = set()
    for rx in (_EXPORT_FUNCTION_DECL, _EXPORT_CLASS_DECL, _EXPORT_VAR_DECL,
               _EXPORT_ENUM_DECL):
        for m in rx.finditer(full_blanked):
            names.add(m.group(1))
    for m in _EXPORT_BARE_LIST.finditer(full_blanked):
        for piece in m.group("inner").split(","):
            piece = piece.strip()
            if not piece:
                continue
            pm = _NAMED_SPECIFIER.match(piece)
            if not pm:
                continue
            names.add(pm.group("alias") or pm.group("orig"))
    return frozenset(names)


def _extract_exported_type_names(full_blanked: str) -> frozenset:
    """The type-space export set (interface / type alias / const enum) --
    same full_blanked-only discipline as _extract_exported_names, so fake
    declarations inside string/template literals can never match."""
    names = set()
    for rx in (_EXPORT_INTERFACE_DECL, _EXPORT_TYPE_ALIAS_DECL,
               _EXPORT_CONST_ENUM_DECL):
        for m in rx.finditer(full_blanked):
            names.add(m.group(1))
    return frozenset(names)


# ===========================================================================
# Request sites (fetch/axios), event sites (EventEmitter /
# postMessage / CustomEvent), and JSX component-use sites -- the ENGINE-side
# half of claims net/fetch-route, event/emit+event/listen, and ui/component-
# use (the architecture split: per-file SITE FACTS live here, the
# route/pairing/import-chain JOIN that turns a site fact into a MATCHED edge
# is product-side, out of this module entirely). Same two-view span-guard
# discipline as every expression-shaped extractor above
# (_two_view_real, reused verbatim); no statement-position guard applies --
# every grammar below is an EXPRESSION call site (it can sit anywhere a
# value can: an arrow body, a JSX attribute, a ternary branch), exactly like
# a dynamic import(), never a statement.
# ===========================================================================

# `clause` spans from the callee text through the open paren (and any
# whitespace) up to -- never including -- the opening quote, mirroring
# _DYNAMIC_IMPORT_LITERAL's own clause shape exactly: the paren character
# itself is non-whitespace, so a full blanking (a fake call sitting inside
# an outer real string/template) reads as a space there while the two-view
# real code reads as "(" -- the guard has teeth even though the clause is
# short. `(?<![.\w$])` (mirroring _BARE_CALL) refuses a member call
# (`myThing.fetch(...)`) from ever being read as the global fetch().
_FETCH_LITERAL = re.compile(
    r'(?<![.\w$])fetch(?P<clause>[ \t\n]*\([ \t\n]*)[\'"](?P<path>[^\'"]+)[\'"]')
_FETCH_ANY = re.compile(r'(?<![.\w$])fetch[ \t\n]*\(')
_AXIOS_LITERAL = re.compile(
    r'(?<![.\w$])axios\.(?P<method>get|post|put|delete|patch|head|options)'
    r'(?P<clause>[ \t\n]*\([ \t\n]*)[\'"](?P<path>[^\'"]+)[\'"]')
_AXIOS_ANY = re.compile(
    r'(?<![.\w$])axios\.(?:get|post|put|delete|patch|head|options)[ \t\n]*\(')
_URL_SCHEME = re.compile(r'^[A-Za-z][A-Za-z0-9+.\-]*://')


def _is_external_url(path: str) -> bool:
    """A scheme://... or protocol-relative //... path -- recorded honestly
    (is_external=True), never dropped here; the product-side JOIN excludes
    it by its own rule, this module only states the fact."""
    return bool(_URL_SCHEME.match(path)) or path.startswith("//")


def _extract_request_sites(full_blanked: str, comments_blanked: str) -> tuple:
    """Claim net/fetch-route's engine-side half: fetch("...") and
    axios.<verb>("...") call sites with a LITERAL first-argument path.
    Same literal-vs-ANY idiom as _extract_dynamic_imports: every ANY match
    not already claimed by a literal site is a genuine refusal (a
    non-literal argument), a real string/template-internal fake, or
    both -- the two-view guard and the already-claimed-span check tell
    them apart exactly the way _extract_dynamic_imports' own refusal count
    already does."""
    sites = []
    literal_spans = []
    for m in _FETCH_LITERAL.finditer(comments_blanked):
        if not _two_view_real(full_blanked, comments_blanked, m.span("clause")):
            continue
        line = comments_blanked.count("\n", 0, m.start()) + 1
        path = m.group("path")
        sites.append({"path": path, "line": line, "method_hint": "",
                     "is_external": _is_external_url(path)})
        literal_spans.append(m.span())
    for m in _AXIOS_LITERAL.finditer(comments_blanked):
        if not _two_view_real(full_blanked, comments_blanked, m.span("clause")):
            continue
        line = comments_blanked.count("\n", 0, m.start()) + 1
        path = m.group("path")
        sites.append({"path": path, "line": line,
                     "method_hint": m.group("method").lower(),
                     "is_external": _is_external_url(path)})
        literal_spans.append(m.span())
    sites.sort(key=lambda s: s["line"])

    refused = 0
    for rx in (_FETCH_ANY, _AXIOS_ANY):
        for m in rx.finditer(comments_blanked):
            if not _two_view_real(full_blanked, comments_blanked, m.span()):
                continue   # lives inside a real string -- never a real
                           # call site, never counted either way
            if any(s <= m.start() < e for s, e in literal_spans):
                continue   # already recorded as a literal site above
            refused += 1
    return tuple(sites), refused


# --- event_sites: three ENUMERATED channel systems -------------------------

# a real EventTarget/DOM receiver never enters claim event/emit's own pairing
# -- excluded here, at the fact-extraction layer, so no downstream join can
# accidentally pair a DOM dispatch with a repo emitter.
_DOM_RECEIVER_NAMES = frozenset({"window", "document", "self", "globalThis"})

# `recv` accepts a dotted CHAIN (`this.emitter`, `obj.bus`), not just a bare
# identifier -- the commonest class-based EventEmitter idiom
# (`this.emitter.on(...)`) has a member expression as its receiver, and a
# grammar limited to a bare identifier would let that call vanish with no
# site AND no refusal, an undisclosed blind spot. The `(?<![.\w$])`
# lookbehind sits before the whole chain, so a match starts at the chain's
# first segment. For the trailing `.(?P<role>emit|on)`/`.(?:emit|on)`,
# regex backtracking finds the correct chain/role split on its own.
_EVENTEMITTER_LITERAL = re.compile(
    r'(?<![.\w$])(?P<recv>[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*)\.(?P<role>emit|on)'
    r'(?P<clause>[ \t\n]*\([ \t\n]*)[\'"](?P<channel>[^\'"]+)[\'"]')
_EVENTEMITTER_ANY = re.compile(
    r'(?<![.\w$])(?P<recv>[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*)\.(?:emit|on)[ \t\n]*\(')


def _eventemitter_recv_is_dom(recv: str) -> bool:
    """True when `recv`'s own FIRST segment (before any dot) is a DOM
    receiver name -- a chain built on top of one (`window.foo.on(...)`,
    unusual but defensively excluded the same as the bare name) is still
    never a repo emitter channel."""
    return recv.split(".", 1)[0] in _DOM_RECEIVER_NAMES


def _extract_eventemitter_sites(full_blanked: str, comments_blanked: str) -> tuple:
    sites, spans = [], []
    for m in _EVENTEMITTER_LITERAL.finditer(comments_blanked):
        if _eventemitter_recv_is_dom(m.group("recv")):
            continue   # never a repo emitter channel -- a different system
        if not _two_view_real(full_blanked, comments_blanked, m.span("clause")):
            continue
        line = comments_blanked.count("\n", 0, m.start()) + 1
        role = "emit" if m.group("role") == "emit" else "listen"
        sites.append({"role": role, "system": "eventemitter",
                     "channel": m.group("channel"), "line": line})
        spans.append(m.span())
    refused = 0
    for m in _EVENTEMITTER_ANY.finditer(comments_blanked):
        if _eventemitter_recv_is_dom(m.group("recv")):
            continue
        if not _two_view_real(full_blanked, comments_blanked, m.span()):
            continue
        if any(s <= m.start() < e for s, e in spans):
            continue
        refused += 1
    return sites, refused


# postMessage: the emit side is a literal `type`/`channel` key inside the
# posted object literal; the listen side is a literal `.data.type ===`/
# `.data.channel ===` discriminator -- the shape a message handler
# genuinely needs to tell channels apart, read wherever it appears (no
# requirement that it sit textually inside an onmessage handler -- the
# discriminator IS the channel declaration, the same "declared, not proven
# reached" epistemic every MATCHED claim in this module already carries).
# postMessage is ALWAYS invoked as a member call in real code
# (worker.postMessage(...), self.postMessage(...), window.postMessage(...))
# -- unlike fetch()/axios.<verb>(), there is deliberately NO negative
# lookbehind refusing a preceding dot here; \b already refuses a
# receiver-less identifier collision (e.g. a local `myPostMessage(...)`).
_POSTMESSAGE_EMIT_LITERAL = re.compile(
    r'\b(?P<clause>postMessage[ \t\n]*\([ \t\n]*\{[^{}]*?'
    r'[\'"]?(?:type|channel)[\'"]?[ \t\n]*:[ \t\n]*)[\'"](?P<channel>[^\'"]+)[\'"]')
_POSTMESSAGE_EMIT_ANY = re.compile(
    r'\bpostMessage[ \t\n]*\([ \t\n]*\{[^{}]*?'
    r'[\'"]?(?:type|channel)[\'"]?[ \t\n]*:')
# The listen side requires a receiver: a bare
# `.data.type ===` shape with no receiver requirement at all would read an
# ordinary HTTP-response discriminator (axios/fetch's own `.data`, e.g.
# `r.data.type === 'user'`) as a postMessage channel -- a fabricated fact,
# not a refused one, since it is a confident literal match. So the match is
# narrowed to the receiver a real message-event handler binds (`e`, `ev`,
# `evt`, `event`, `msg`, `message`) -- the conventional MessageEvent
# parameter names, never an arbitrary response-variable identifier like
# `r`/`res`/`response`. This keeps every honest case (a worker's own
# onmessage handler) and drops the axios-response false positive.
_MESSAGE_EVENT_RECEIVER_NAMES = ("event", "message", "evt", "msg", "ev", "e")
_MESSAGE_DATA_DISCRIMINATOR_LITERAL = re.compile(
    r'(?<![\w$])(?:' + '|'.join(_MESSAGE_EVENT_RECEIVER_NAMES) + r')'
    r'(?P<clause>\.data\.(?:type|channel)[ \t\n]*={2,3}[ \t\n]*)'
    r'[\'"](?P<channel>[^\'"]+)[\'"]')
_MESSAGE_DATA_DISCRIMINATOR_ANY = re.compile(
    r'(?<![\w$])(?:' + '|'.join(_MESSAGE_EVENT_RECEIVER_NAMES) + r')'
    r'\.data\.(?:type|channel)[ \t\n]*={2,3}[ \t\n]*')


def _extract_postmessage_sites(full_blanked: str, comments_blanked: str) -> tuple:
    sites, spans = [], []
    for m in _POSTMESSAGE_EMIT_LITERAL.finditer(comments_blanked):
        if not _two_view_real(full_blanked, comments_blanked, m.span("clause")):
            continue
        line = comments_blanked.count("\n", 0, m.start()) + 1
        sites.append({"role": "emit", "system": "postmessage",
                     "channel": m.group("channel"), "line": line})
        spans.append(m.span())
    for m in _MESSAGE_DATA_DISCRIMINATOR_LITERAL.finditer(comments_blanked):
        if not _two_view_real(full_blanked, comments_blanked, m.span("clause")):
            continue
        line = comments_blanked.count("\n", 0, m.start()) + 1
        sites.append({"role": "listen", "system": "postmessage",
                     "channel": m.group("channel"), "line": line})
        spans.append(m.span())
    refused = 0
    for rx in (_POSTMESSAGE_EMIT_ANY, _MESSAGE_DATA_DISCRIMINATOR_ANY):
        for m in rx.finditer(comments_blanked):
            if not _two_view_real(full_blanked, comments_blanked, m.span()):
                continue
            if any(s <= m.start() < e for s, e in spans):
                continue
            refused += 1
    return sites, refused


# CustomEvent: construction (emit) and addEventListener (listen), both
# refused when their name is a real browser built-in -- the named,
# frozenset exclusion list claim event/listen's own design requires (a
# built-in name on ANY target is never recorded as an app channel).
_DOM_BUILTIN_EVENT_NAMES = frozenset({
    "click", "dblclick", "mousedown", "mouseup", "mousemove", "mouseover",
    "mouseout", "mouseenter", "mouseleave", "contextmenu", "wheel",
    "keydown", "keyup", "keypress", "focus", "blur", "focusin", "focusout",
    "input", "change", "submit", "reset", "select", "invalid",
    "load", "unload", "beforeunload", "resize", "scroll", "error",
    "message", "messageerror", "abort",
    "animationend", "animationstart", "animationiteration", "transitionend",
    "dragstart", "dragend", "dragover", "dragenter", "dragleave", "drop",
    "drag", "touchstart", "touchend", "touchmove", "touchcancel",
    "pointerdown", "pointerup", "pointermove", "pointerover", "pointerout",
    "pointercancel", "copy", "cut", "paste", "DOMContentLoaded",
    "visibilitychange", "online", "offline", "popstate", "hashchange",
    "storage", "close", "open",
})
_CUSTOM_EVENT_LITERAL = re.compile(
    r'(?<![.\w$])(?P<clause>new[ \t\n]+CustomEvent[ \t\n]*\([ \t\n]*)'
    r'[\'"](?P<channel>[^\'"]+)[\'"]')
_CUSTOM_EVENT_ANY = re.compile(r'(?<![.\w$])new[ \t\n]+CustomEvent[ \t\n]*\(')
_ADD_EVENT_LISTENER_LITERAL = re.compile(
    r'(?<![.\w$])[A-Za-z_$][\w$]*\.addEventListener'
    r'(?P<clause>[ \t\n]*\([ \t\n]*)[\'"](?P<channel>[^\'"]+)[\'"]')
_ADD_EVENT_LISTENER_ANY = re.compile(
    r'(?<![.\w$])[A-Za-z_$][\w$]*\.addEventListener[ \t\n]*\(')


def _extract_customevent_sites(full_blanked: str, comments_blanked: str) -> tuple:
    sites, recorded_spans, excluded_spans = [], [], []
    for rx, role in ((_CUSTOM_EVENT_LITERAL, "emit"),
                    (_ADD_EVENT_LISTENER_LITERAL, "listen")):
        for m in rx.finditer(comments_blanked):
            if not _two_view_real(full_blanked, comments_blanked, m.span("clause")):
                continue
            channel = m.group("channel")
            if channel in _DOM_BUILTIN_EVENT_NAMES:
                excluded_spans.append(m.span())
                continue
            line = comments_blanked.count("\n", 0, m.start()) + 1
            sites.append({"role": role, "system": "customevent",
                         "channel": channel, "line": line})
            recorded_spans.append(m.span())
    refused = 0
    for rx in (_CUSTOM_EVENT_ANY, _ADD_EVENT_LISTENER_ANY):
        for m in rx.finditer(comments_blanked):
            if not _two_view_real(full_blanked, comments_blanked, m.span()):
                continue
            if any(s <= m.start() < e for s, e in recorded_spans) or \
               any(s <= m.start() < e for s, e in excluded_spans):
                continue
            refused += 1
    return sites, refused


def _extract_event_sites(full_blanked: str, comments_blanked: str) -> tuple:
    """Claims event/emit + event/listen's engine-side half: per-file SITE
    FACTS for the three ENUMERATED channel systems above, each its own
    sub-extractor (one system, one shape of literal-vs-refused), summed
    here. The PAIRING within a system, by name, is the product-side join
    (it produces unit->unit edges with the channel carried in the label,
    never a channel node) -- this function only states what one file emits
    or listens for."""
    ee_sites, ee_refused = _extract_eventemitter_sites(full_blanked, comments_blanked)
    pm_sites, pm_refused = _extract_postmessage_sites(full_blanked, comments_blanked)
    ce_sites, ce_refused = _extract_customevent_sites(full_blanked, comments_blanked)
    sites = ee_sites + pm_sites + ce_sites
    sites.sort(key=lambda s: s["line"])
    return tuple(sites), ee_refused + pm_refused + ce_refused


# --- component_use_sites -----------------------------------------------

# `(?<![\w$])` refuses a generic type parameter (`Array<Foo>`,
# `useState<FormData>`, `Map<string, Array<Foo>>` -- the `<` is directly
# preceded by an identifier character in EVERY one of those, never true
# for a real JSX element open); deliberately does NOT exclude a preceding
# `>` -- adjacent/nested real JSX (`<Outer><Inner />`, one tag's `>`
# immediately followed by the next tag's `<`) is the common case, not the
# exception, and must still fire. Requiring the Capitalized name to
# follow `<` with NO intervening space (the convention any JSX formatter
# already produces) keeps an ordinary `a < Foo` comparison out too (that
# space is the one thing a real JSX open tag never has). A disclosed
# regex-fidelity limit, not a parser -- the same posture symbols.py's own
# header already states for this module.
#
# The lookbehind
# above only refuses a preceding IDENTIFIER character -- it does not catch
# old-style TS angle-bracket type assertions (`<MyThing>value`) or a tight
# less-than comparison (`a <B`, a space before `<` but none after `a`).
# Both are real, common shapes ONLY in plain .ts/.js text -- never in real
# JSX -- so restricting the grammar to .jsx/.tsx (_JSX_ALLOWED_EXTS, below)
# closes both hostile cases at the root. There is deliberately no blanket
# refusal on a `<` whose nearest non-space char is `=`/`(`/`,`/`:`:
# every one of those four characters also precedes
# entirely ordinary real JSX inside .jsx/.tsx (`const x = <Widget/>`,
# `return (<Widget/>)`, `[<A/>, <B/>]`, `cond ? <A/> : <B/>`) -- such a rule
# would trade a same-language false positive (already closed by the
# extension restriction alone) for a much larger loss of real, honest
# matches. The extension restriction alone closes both cases.
_JSX_COMPONENT_TAG = re.compile(r'(?<![\w$])<(?P<tag>[A-Z][\w.]*)(?=[\s/>])')
_JSX_ALLOWED_EXTS = frozenset({".jsx", ".tsx"})


def _extract_component_use_sites(full_blanked: str, comments_blanked: str,
                                 ext: str) -> tuple:
    """Claim ui/component-use's engine-side half: one entry per JSX tag
    whose name is Capitalized. No separate literal/ANY split is needed the
    way a quoted argument needs one -- a bare identifier reads identically
    in both blanked variants unless it sits inside a real string/template
    (where full_blanked turns the whole span to spaces), so the plain
    two-view span check on the match itself is the complete guard.

    Restricted to
    .jsx/.tsx (`ext`) -- a bare .js/.ts file is never real JSX by
    convention, and this grammar has no way to tell an old-style TS
    angle-bracket type assertion or a tight `a <B` comparison from a real
    open tag on its own; every real component definitely lives in a
    .jsx/.tsx file by the SAME convention component_use_sites' own kind
    already relies on."""
    if ext not in _JSX_ALLOWED_EXTS:
        return ()
    sites = []
    for m in _JSX_COMPONENT_TAG.finditer(comments_blanked):
        if not _two_view_real(full_blanked, comments_blanked, m.span()):
            continue   # this "<Tag" text sits inside a real string/
                       # template literal -- never a real JSX tag
        line = comments_blanked.count("\n", 0, m.start()) + 1
        sites.append({"tag": m.group("tag"), "line": line})
    sites.sort(key=lambda s: s["line"])
    return tuple(sites)


# ===========================================================================
# Call-site scan. Runs on blank_for_ext(ext, raw) -- full string-AND-comment
# blanking, mirroring edges.py's own JSP/Java call-site loop exactly. `ext`
# is always the file's real dotted extension.
# ===========================================================================

_BARE_CALL = re.compile(r'(?<![.\w$])([A-Za-z_$][\w$]*)\s*\(')


def _scan_call_sites(blanked: str, min_name_len: int) -> list:
    out = []
    for m in _BARE_CALL.finditer(blanked):
        name = m.group(1)
        if len(name) < min_name_len or name in _JS_KEYWORDS:
            continue
        out.append((name, blanked.count("\n", 0, m.start()) + 1))
    return out


# ===========================================================================
# Shadow-scope detection (refused-and-measured, not merely disclosed).
# A parenthesized CONDITION followed by a block (`if (x) {`, `while (...) {`,
# `catch (...) {`) has the exact same textual shape as a parameter list:
# rejected by (1) refusing a paren group whose immediately preceding token
# is a control-flow keyword, (2) refusing any piece containing a token that
# cannot appear in a real binding pattern.
# ===========================================================================

_PARAM_LIST = re.compile(r'\(([^()]{0,300})\)\s*(?:=>|\{)')
_CTRL_HEADS = {"if", "while", "for", "switch", "return", "typeof", "await",
              "do", "else", "yield", "instanceof", "in", "of", "delete",
              "void", "new", "throw", "case"}
_BAD_IN_BINDING = re.compile(r'[.<>!&|+\-*/%?"\']|==|=>')


def _strip_type_annotation(piece: str) -> str:
    """A TS parameter is `pattern: Type = default` -- the binding pattern
    is everything before the first TOP-LEVEL ':' (bracket-depth-aware, so
    a destructured default object literal's own ':' does not cut early)."""
    depth = 0
    for i, ch in enumerate(piece):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == ":" and depth == 0:
            return piece[:i]
    return piece


def _real_param_bindings(blanked: str):
    """Yields (match, [binding names]) for a paren group that is genuinely
    a parameter list."""
    out = []
    for m in _PARAM_LIST.finditer(blanked):
        pre = blanked[max(0, m.start() - 24):m.start()]
        head = re.search(r'([A-Za-z_$][\w$]*)\s*$', pre)
        if head and head.group(1) in _CTRL_HEADS:
            continue
        names, ok = [], True
        for piece in m.group(1).split(","):
            piece = piece.strip()
            if not piece:
                continue
            piece = _strip_type_annotation(piece).split("=")[0].strip()
            piece = piece.lstrip(".")   # rest param
            if not piece:
                continue
            if _BAD_IN_BINDING.search(piece):
                ok = False
                break
            names.extend(re.findall(r'[A-Za-z_$][\w$]*', piece))
        if ok and names:
            out.append((m, names))
    return out


def _body_region(blanked: str, m) -> tuple:
    """The (start, end) OFFSET span a real parameter binding's shadow is
    active over -- the matching `{...}` block body if there is one, else to
    the end of a concise-arrow-body statement."""
    if "{" in blanked[m.end() - 1:m.end() + 6]:
        start = blanked.index("{", m.end() - 1)
        depth, k = 0, start
        while k < len(blanked):
            if blanked[k] == "{":
                depth += 1
            elif blanked[k] == "}":
                depth -= 1
                if depth == 0:
                    break
            k += 1
        return (start, k)
    nl = blanked.find("\n", m.end())
    return (m.end(), nl if nl > 0 else len(blanked))


def _shadow_regions_by_name(blanked: str) -> dict:
    out = {}
    for m, names in _real_param_bindings(blanked):
        start_off, end_off = _body_region(blanked, m)
        start_line = blanked.count("\n", 0, start_off) + 1
        end_line = blanked.count("\n", 0, end_off) + 1
        for nm in names:
            out.setdefault(nm, []).append((start_line, end_line))
    return out


# ===========================================================================
# Default-export target resolution. Called by edges.py against a RESOLVED
# TARGET file's own blanked text: this must never read raw text -- a
# comment or string containing `export default X;` must never bind (running
# on raw text is inert-but-wrong).
# ===========================================================================

# A class default-exported with no name (`export default class extends
# Base {}`) has `extends` sitting directly where a name would -- excluded
# by a negative lookahead so it is never captured as if it were the class's
# own name (anonymous class-with-extends is refused, not bound to a
# keyword). `implements` cannot appear in real default-export-class syntax
# but is excluded for the same reason, defensively.
_DEFAULT_EXPORT_PATTERNS = [
    # The runs around the optional star are possessive: when the name cannot start where they end, no shorter split
    # of either run can start it, so a long run before an anonymous function's parameters is read once.
    ("export default function NAME",
     re.compile(r'\bexport\s+default\s+(?:async\s+)?function\s*+\*?+\s*+([A-Za-z_$][\w$]*)')),
    ("export default class NAME",
     re.compile(r'\bexport\s+default\s+(?:abstract\s+)?class\s+'
               r'(?!extends\b|implements\b)([A-Za-z_$][\w$]*)')),
    # The terminator is an OPTIONAL semicolon, not
    # a required one -- a prettier "semi": false style (e.g. `export
    # default useCustomToast` with no trailing `;`) is a genuine nameable
    # default export that a required-semicolon pattern would miss entirely.
    # Widening naively to "identifier, optional ';'" with NO further check
    # would also swallow a member/call/subscript expression
    # (`export default myThing.someProp;`, `export default factory();`) --
    # neither is a plain identifier reference and neither should bind. The
    # negative lookahead blocks exactly those three continuations (and,
    # combined with the identifier-boundary lookahead right before it,
    # cannot be defeated by the engine backtracking into a truncated
    # prefix of the real identifier to satisfy it).
    ("export default IDENT",
     re.compile(r'\bexport\s+default\s+([A-Za-z_$][\w$]*)(?![\w$])'
               r'(?!\s*[.\(\[])\s*;?')),
]
_CJS_MODULE_EXPORTS_IDENT = re.compile(
    r'\bmodule\.exports\s*=\s*([A-Za-z_$][\w$]*)(?![\w$])(?!\s*[.\(\[])\s*;?')
# names a capture group must never resolve to -- a reserved word sitting in
# the identifier position is a syntax shape this regex cannot tell apart
# from a real identifier, never a real export target. `extends`/`implements`
# are refused for the class-name capture specifically; the
# broader set below is needed for the IDENT pattern too -- `export default
# new Foo();` (a "new expression") captures the bare word "new" exactly the
# same way a real
# identifier is captured, since the regex has no notion of "new" being an
# operator rather than a name. Reusing _JS_KEYWORDS (already the call-site
# scanner's own reserved-word set) rather than hand-maintaining a second,
# divergent list -- `implements` is the one addition, a TS-only reserved
# word _JS_KEYWORDS has no reason to carry for its own (call-site) job.
_RESERVED_AS_DEFAULT_NAME = _JS_KEYWORDS | {"implements"}


def resolve_default_export_name(blanked: str):
    """`blanked` MUST already be comment-and-string blanked -- callers
    pass `symbols.blank_for_ext(target_ext, target_raw)`, never raw text.
    Returns (name, how_label) for a NAMEABLE default export, or (None,
    None) for an anonymous/unrecognized shape -- an anonymous default
    export (`export default () => {}`, `export default class {}`,
    `export default { ... }`) has no name to resolve to and is refused,
    never guessed."""
    for label, rx in _DEFAULT_EXPORT_PATTERNS:
        m = rx.search(blanked)
        if m and m.group(1) not in _RESERVED_AS_DEFAULT_NAME:
            return m.group(1), label
    m = _CJS_MODULE_EXPORTS_IDENT.search(blanked)
    if m and m.group(1) not in _RESERVED_AS_DEFAULT_NAME:
        return m.group(1), "module.exports = IDENT"
    return None, None


# ===========================================================================
# Per-file extraction entry point
# ===========================================================================

def extract_js_file_facts(raw: str, ext: str, min_name_len: int, *,
                          comments_blanked: str | None = None,
                          full_blanked: str | None = None) -> JsFileFacts:
    """`ext` is always the file's REAL dotted extension (".ts", ".tsx",
    ".js", ...) -- a bare "js" (no
    dot) makes symbols.lang_for_ext return None, and both blank_for_ext /
    blank_comments_only raise ValueError for an unrecognized extension
    (unless called with allow_unknown=True). Passing the real
    extension is the only form this function
    ever uses.

    `comments_blanked`, when given, is this file's comments-only view,
    already computed once by a caller holding a shared FileCache -- a
    known-lang JS/TS file's comments-only view is identical either way,
    so passing it in only skips a second computation of a value this
    function would otherwise derive itself. None, the default, computes
    that view here, so a direct caller that holds no cache passes
    nothing. `full_blanked`, the file's code view, is the same
    matter: given by a caller holding the cache, so the scan builds that
    view once per file; None computes it here."""
    comments_blanked = (comments_blanked if comments_blanked is not None
                        else sym.blank_comments_only(ext, raw))
    full_blanked = (full_blanked if full_blanked is not None
                    else sym.blank_for_ext(ext, raw))
    import_bindings, import_binding_lines = _extract_import_bindings(
        full_blanked, comments_blanked)
    dynamic_imports, dynamic_imports_refused = _extract_dynamic_imports(
        full_blanked, comments_blanked)
    sideeffect_imports = _extract_sideeffect_imports(full_blanked, comments_blanked)
    request_sites, request_sites_refused = _extract_request_sites(
        full_blanked, comments_blanked)
    event_sites, event_sites_refused = _extract_event_sites(
        full_blanked, comments_blanked)
    return JsFileFacts(
        import_bindings=import_bindings,
        call_sites=_scan_call_sites(full_blanked, min_name_len),
        shadow_regions=_shadow_regions_by_name(full_blanked),
        reexports=_extract_reexports(full_blanked, comments_blanked),
        dynamic_imports=dynamic_imports,
        dynamic_imports_refused=dynamic_imports_refused,
        sideeffect_imports=sideeffect_imports,
        import_binding_lines=import_binding_lines,
        import_statements=_extract_import_statements(
            full_blanked, comments_blanked, sideeffect_imports),
        exported_names=_extract_exported_names(full_blanked),
        exported_type_names=_extract_exported_type_names(full_blanked),
        request_sites=request_sites,
        request_sites_refused=request_sites_refused,
        event_sites=event_sites,
        event_sites_refused=event_sites_refused,
        component_use_sites=_extract_component_use_sites(
            full_blanked, comments_blanked, ext),
    )


# ===========================================================================
# tsconfig.json path-alias loading. Repo-
# level, read ONCE per scan -- real filesystem reads, unlike every other
# resolution step in this module/edges.py's JS lane, which work purely off
# the manifest's known_uids (never touching disk again after the initial
# scan). JSONC comment-stripping here is NOT symbols.blank_for_ext/
# blank_comments_only -- tsconfig.json is JSON-with-comments, a different
# grammar this module has never claimed to blank, so the dotted-extension
# discipline for THAT api does not apply to this small, independent
# stripper.
# ===========================================================================

def _strip_jsonc(text: str) -> str:
    """Remove JSONC comments and trailing commas WITHOUT touching string
    interiors — one left-to-right walk that knows when it is inside a string.

    Blind regex substitutions cannot do this, because a block-comment regex
    does not know about strings. A tsconfig path alias is written `"@/*"`;
    the `/*` inside that string would open a comment as far as such a regex
    is concerned, and the substitution would delete everything up to the
    next `*/` — which any ordinary `"include": ["**/*.ts"]` supplies. On a
    typical scaffolded tsconfig the text would become
    `{"compilerOptions":{"paths":{"@*.ts"]}` and `_load_jsonc` would
    swallow the JSONDecodeError, so `load_tsconfig_paths` would return
    found=True with an EMPTY paths map and nothing anywhere would say a
    word: every `@/...` specifier would resolve to nothing, on both the
    includes and the calls lane.

    A single-line tsconfig with no `include` parses fine under such a regex
    — the spurious comment never closes, so the regex never fires — which
    means isolated fixtures can pass where real files fail. Hence
    tests/test_jsonc_strings.py goes through
    `load_tsconfig_paths(Path(repo))`, never a built string.

    No existing primitive fits: the product's
    `blank_js_stringbodies` blanks string BODIES (here the bodies are the
    payload) and lives in `ambit_map`, which `ambitgraph` may import only
    inside `_cmd_map` (the import-wall boundary) — not here; and
    `symbols.blank_comments_only` explicitly clears string tracking, so it is
    string-blind for this purpose.

    The trailing-comma pass rides in the SAME walk, which is what makes it
    string-safe for free: a `,}` inside a string value is data, and a regex
    pass would eat it. A line-comment regex would need a `(?<!:)` lookbehind
    to spare `https://`, which would also keep it from stripping a genuine
    comment written after a colon; because strings are understood, this
    walk needs no such guard and strips that comment correctly."""
    out: list = []
    last_sig = None          # index in `out` of the last significant char
    i, n = 0, len(text)
    in_string = False
    while i < n:
        ch = text[i]
        if in_string:
            out.append(ch)
            if ch == "\\" and i + 1 < n:      # an escape consumes its pair,
                out.append(text[i + 1])       # so \" never ends the string
                i += 2
                continue
            if ch == '"':
                in_string = False
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] in "*/":
            if text[i + 1] == "*":
                end = text.find("*/", i + 2)
                i = n if end == -1 else end + 2
            else:
                end = text.find("\n", i + 2)
                i = n if end == -1 else end   # keep the newline itself
            continue
        if ch in "}]" and last_sig is not None and out[last_sig] == ",":
            out[last_sig] = ""                # a trailing comma, outside a
        if not ch.isspace():                  # string, is the only kind JSON
            last_sig = len(out)               # forbids — drop just that one
        if ch == '"':
            in_string = True
        out.append(ch)
        i += 1
    return "".join(out)


def _load_jsonc(path: Path):
    import json
    try:
        raw = path.read_text(encoding="utf-8-sig", errors="replace")
        return json.loads(_strip_jsonc(raw))
    except Exception:
        return None


def load_tsconfig_paths(repo: Path) -> dict:
    """Returns {"found": bool, "paths": {alias_pattern: [target_patterns]},
    "base_url_uid": str} -- base_url_uid is a repo-root-relative POSIX
    string (never an absolute filesystem path) so every downstream
    specifier resolution in edges.py stays a pure string/known_uids
    operation, the same discipline _resolve_python_target already uses
    (never re-touching disk once the manifest exists). Handles exactly the
    two `paths` shapes this loader reads: an exact string key,
    and a single `prefix/*` -> `target/*` wildcard (first target only --
    `"paths": {"@/*": ["a/*", "b/*"]}` tries only "a/*", a disclosed,
    documented regex-fidelity limit, not a silent guess). `extends`
    is followed up to 3 hops."""
    # `unreadable` names each tsconfig that was FOUND but could not be
    # parsed. Without it such a file would leave found=True with an empty
    # paths map -- byte-identical to a repo that honestly declares no
    # aliases, so no consumer could tell "declares none" from "could not
    # be read". That
    # is the never-guess law at this seam: an empty that is a MEASUREMENT
    # and an empty that is a FAILURE are different facts and must read
    # differently. Always present, never conditionally absent -- an absent
    # key would let `.get("unreadable", [])` mean "fine" on an old artifact,
    # which is the same silence this closes.
    result = {"found": False, "paths": {}, "base_url_uid": "",
              "unreadable": []}
    candidates = sorted(repo.glob("tsconfig*.json"))
    if not candidates:
        return result
    result["found"] = True
    primary = repo / "tsconfig.json"
    if not primary.exists():
        primary = candidates[0]

    merged_base_url_path = None
    merged_paths = {}
    seen = set()

    def visit(path: Path, depth: int):
        nonlocal merged_base_url_path
        if depth > 3 or path in seen or not path.exists():
            return
        seen.add(path)
        data = _load_jsonc(path)
        if not isinstance(data, dict):
            try:                       # name it, repo-relative
                rel = path.resolve().relative_to(repo.resolve())
                uid = str(rel).replace("\\", "/")
            except ValueError:         # an `extends` hop that
                uid = path.name        # climbed out of the repo
            if uid not in result["unreadable"]:
                result["unreadable"].append(uid)
            return
        ext = data.get("extends")
        if isinstance(ext, str):
            ext_path = (path.parent / ext).resolve()
            if ext_path.suffix != ".json":
                ext_path = ext_path.with_suffix(ext_path.suffix + ".json")
            visit(ext_path, depth + 1)
        co = data.get("compilerOptions") or {}
        if "baseUrl" in co:
            merged_base_url_path = (path.parent / co["baseUrl"]).resolve()
        if isinstance(co.get("paths"), dict):
            merged_paths.update(co["paths"])

    visit(primary, 0)
    result["paths"] = merged_paths
    repo_resolved = repo.resolve()
    base_dir = merged_base_url_path if merged_base_url_path is not None else primary.parent
    try:
        base_dir_resolved = base_dir.resolve()
        rel = base_dir_resolved.relative_to(repo_resolved)
        result["base_url_uid"] = "" if str(rel) == "." else str(rel).replace("\\", "/")
    except ValueError:
        # baseUrl/tsconfig dir sits outside the repo root -- never a real
        # target this pass can honestly claim; treated as repo-root (the
        # closest honest fallback, matching a bare "." baseUrl).
        result["base_url_uid"] = ""
    return result


def match_ts_alias(spec: str, tsconfig_cfg: dict):
    """Returns (matched: bool, target_relpath_or_None). Only an exact
    (no-star) entry and the single `prefix/*` -> `target/*` wildcard shape
    are handled -- see load_tsconfig_paths's own docstring. First matching
    pattern wins (tsc's own rule)."""
    paths = tsconfig_cfg.get("paths") or {}
    for pattern, targets in paths.items():
        if not targets:
            continue
        target = targets[0]
        if "*" in pattern:
            prefix, _, suffix = pattern.partition("*")
            if spec.startswith(prefix) and spec.endswith(suffix):
                star = spec[len(prefix):len(spec) - len(suffix) or None]
                tgt_prefix, _, tgt_suffix = target.partition("*")
                return True, tgt_prefix + star + tgt_suffix
        elif spec == pattern:
            return True, target
    return False, None
