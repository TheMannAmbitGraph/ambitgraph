"""ambit_map/dialects/contract.py -- shapes every dialect pack satisfies,
the shared parse helpers packs are built from, the pack registry, and the
pure JSON serializer for the persisted product-dialect.json artifact.

Imports: `json`, `re`, `tomllib` (stdlib) plus `from .. import registry as
reg`. No file I/O anywhere in this module -- the orchestrator reads every
file and hands packs plain text; a pack (and this module) never touches
the filesystem.
"""
import json
import re
import tomllib
from dataclasses import dataclass, field

from .. import registry as reg

# ---------------------------------------------------------------------------
# Frozen dataclasses
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Probe:
    """What a pack is allowed to see about the repo's shape. The
    ORCHESTRATOR builds it (orchestrate.build_probe); a pack never
    touches the filesystem.

    The three ROOT fields carry the repo-root manifest of each kind, so a
    hand-built `Probe(package_json=...)` needs nothing else. The three
    TUPLE fields carry
    every manifest of that kind the orchestrator's walk read
    below the root, as (rel_path, text) pairs, root-first then shallowest
    first. probe_manifests()/probe_js_deps()/probe_py_deps() below fold
    the root field and its tuple sibling into one answer, so a pack never
    has to know which Probe shape it was handed."""
    package_json: object = None
    requirements: object = None
    pyproject: object = None
    has_dirs: frozenset = frozenset()
    package_jsons: tuple = ()
    requirements_txts: tuple = ()
    pyprojects: tuple = ()


MANIFEST_PACKAGE_JSON = "package.json"
MANIFEST_REQUIREMENTS = "requirements.txt"
MANIFEST_PYPROJECT = "pyproject.toml"
# (root field name, tuple field name) per manifest kind -- ONE table, so a
# hand-built Probe (root field only) and a build_probe Probe (tuple) answer
# every helper below identically.
_MANIFEST_FIELDS = {
    MANIFEST_PACKAGE_JSON: ("package_json", "package_jsons"),
    MANIFEST_REQUIREMENTS: ("requirements", "requirements_txts"),
    MANIFEST_PYPROJECT: ("pyproject", "pyprojects"),
}
# Public iteration order over the same three kinds, for a caller (the
# orchestrator) that needs to walk every kind without reaching into the
# table above.
MANIFEST_KINDS = (MANIFEST_PACKAGE_JSON, MANIFEST_REQUIREMENTS, MANIFEST_PYPROJECT)


@dataclass(frozen=True)
class Route:
    method: str
    path: str
    uid: str
    line: int
    via: str


@dataclass(frozen=True)
class TableRef:
    table: str
    op: str
    uid: str
    line: int
    api: str


@dataclass(frozen=True)
class RpcRef:
    """A supabase.rpc('name') call site. `name` is the Postgres function as
    WRITTEN; whether this repo defines it is the RENDERER's join, never a
    field on this row -- a pack does not know what the model holds."""
    name: str
    uid: str
    line: int
    api: str


@dataclass(frozen=True)
class BucketRef:
    """A supabase.storage.from('bucket') call site. A bucket lives in the
    Supabase dashboard, never in code, so there is nothing to validate it
    against and no `validated` field exists anywhere for one."""
    name: str
    uid: str
    line: int
    api: str


@dataclass(frozen=True)
class UnknownSite:
    uid: str
    line: int
    why: str
    path: str = ""


@dataclass(frozen=True)
class Mount:
    """A LITERAL route-mount site -- express `app.use('/prefix', router)`,
    fastapi `app.include_router(router, prefix='/literal')`, flask
    `app.register_blueprint(bp, url_prefix='/literal')`. `router_name` is
    the bound identifier the pack saw mounted (never resolved against the
    model here -- that join, like every other pack fact, belongs to the
    renderer). Next.js has no mount concept at all (it routes by file
    location) and never emits one.

    `module_spec`/`declared_name`: the TARGET IDENTITY
    a Python pack's own literal import statements resolve `router_name`
    to -- `module_spec` is a literal python import spec (leading dots plus
    a dotted module path, e.g. ".auth", "..pkg.sub", "routers.users"),
    read verbatim from a `from <module_spec> import <declared_name> [as
    router_name]` or (for an attribute-form mount) a plain `import
    <module_spec> [as <alias>]` this same file's own text carries.
    `declared_name` is the name AS DECLARED in that module -- never the
    local alias `router_name` names it by. Both "" (the default) when
    this file's own text carries no import binding for `router_name` at
    all (same-file declaration, express/JS mounts, or a genuinely
    unresolvable alias) -- the renderer's fallback name-coincidence
    resolution applies in that case (see
    library._resolve_mount_target). Never resolved to a real uid here --
    that join, like every other pack fact, belongs to the renderer.

    `root`: True when this mount call site carries NO
    prefix/url_prefix keyword at all -- a REAL mount at the application
    root (FastAPI's/Flask's own default), never a blank prefix guessed
    at. `prefix` stays "" alongside it."""
    prefix: str
    router_name: str
    uid: str
    line: int
    module_spec: str = ""
    declared_name: str = ""
    root: bool = False


@dataclass(frozen=True)
class RouterDecl:
    """A LITERAL router/blueprint object declaration this pack recognises
    as its own framework's router-constructor call, bound to a plain
    module-level name -- `router = APIRouter()` (fastapi), `bp =
    Blueprint(__name__, __name__)` (flask). Exists because the engine's
    OWN symbol table never captures a plain variable binding (only
    functions/classes/etc it names as a "symbol") -- without this fact,
    _resolve_mount_target could never resolve the near-universal
    module-level-router pattern (`router = APIRouter()`, no def/class of
    that name anywhere), even though a Mount fact naming it was read
    perfectly well. `name` is the bound identifier, never resolved
    against another unit here -- that join, like every other pack fact,
    belongs to the renderer."""
    name: str
    uid: str
    line: int


@dataclass(frozen=True)
class DialectFacts:
    pack: str
    version: str
    routes: tuple = ()
    table_refs: tuple = ()
    rpc_refs: tuple = ()
    bucket_refs: tuple = ()
    # route/mount facts: the default keeps a construction that omits
    # them (a hand-built DialectFacts, an artifact written without this
    # field) valid.
    mounts: tuple = ()
    # see RouterDecl's own docstring.
    router_decls: tuple = ()
    blind: tuple = ()
    unknown_sites: tuple = ()


@dataclass(frozen=True)
class DialectPack:
    name: str
    version: str
    detect: object
    extract: object
    # entry-point globs, additive: a tuple of (glob, required_symbol)
    # pairs -- the pack's OWN declaration of where its framework's entry
    # points usually live. Default keeps every existing construction valid.
    # See ENTRY_GLOB_DOC for the glob grammar and resolve_entry_points for
    # how these are turned into real uids.
    entry_points: tuple = ()


@dataclass(frozen=True)
class PackRun:
    name: str
    version: str
    detected: bool
    failed: bool = False
    error: str = ""


@dataclass(frozen=True)
class DialectReport:
    """What the orchestrator persists and the renderers read."""
    packs: tuple = ()
    facts: tuple = ()
    notes: tuple = ()
    manifests: tuple = ()      # every manifest path the probe read, sorted
    entry_points: tuple = ()  # real uids resolved from the detected packs'
                              # own entry_points globs, sorted
    # the SAME pattern as manifests/entry_points above: the
    # default keeps a construction that omits it (a hand-built
    # DialectReport, an artifact written without this field) valid.
    # Populated by
    # orchestrate.run_dialects as contract.probe_js_deps(probe) union
    # probe_py_deps(probe), intersected against reg.ORM_DEPS_ENUM
    # (exact-name membership, never substring) -- sorted, deduped names.
    orm_deps: tuple = ()

    def is_silent(self):
        """Manifests are deliberately NOT consulted: a repo with
        a package.json and no pack must still render the byte-identical
        page it would render with no dialect facts at all."""
        return not self.facts and not self.notes and not any(
            p.detected or p.failed for p in self.packs)


# ---------------------------------------------------------------------------
# Sorting law
# ---------------------------------------------------------------------------


def sort_routes(rows):
    return tuple(sorted(rows, key=lambda r: (r.path, r.method, r.uid, r.line, r.via)))


def sort_table_refs(rows):
    return tuple(sorted(rows, key=lambda r: (r.table, r.op, r.uid, r.line, r.api)))


def sort_unknown(rows):
    return tuple(sorted(rows, key=lambda r: (r.uid, r.line, r.why)))


def sort_rpc_refs(rows):
    return tuple(sorted(rows, key=lambda r: (r.name, r.uid, r.line, r.api)))


def sort_bucket_refs(rows):
    return tuple(sorted(rows, key=lambda r: (r.name, r.uid, r.line, r.api)))


def sort_mounts(rows):
    return tuple(sorted(rows, key=lambda r: (r.prefix, r.router_name, r.uid, r.line)))


def sort_router_decls(rows):
    return tuple(sorted(rows, key=lambda r: (r.name, r.uid, r.line)))


# ---------------------------------------------------------------------------
# Shared parse helpers
# ---------------------------------------------------------------------------


def line_of(text, index):
    """1-based line number of a character offset."""
    if not isinstance(text, str):
        return 1
    idx = max(0, min(index, len(text)))
    return text.count("\n", 0, idx) + 1


def call_args(text, open_paren_index):
    """The substring INSIDE a call's parentheses, by balanced-paren scan
    from `open_paren_index` (the '(' itself), quote-aware so a ')' inside
    a string does not close it. Unbalanced (truncated file) -> None."""
    n = len(text)
    if open_paren_index < 0 or open_paren_index >= n or text[open_paren_index] != "(":
        return None
    depth = 0
    i = open_paren_index
    start = open_paren_index + 1
    while i < n:
        c = text[i]
        if c in ('"', "'", "`"):
            quote = c
            if quote != "`" and text[i:i + 3] == quote * 3:
                close = quote * 3
                j = i + 3
                while j < n and text[j:j + 3] != close:
                    j += 1
                i = j + 3 if j < n else n
                continue
            j = i + 1
            while j < n:
                if text[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if text[j] == quote:
                    j += 1
                    break
                if quote != "`" and text[j] == "\n":
                    break
                j += 1
            i = j
            continue
        if c == "(":
            depth += 1
            i += 1
            continue
        if c == ")":
            depth -= 1
            if depth == 0:
                return text[start:i]
            i += 1
            continue
        i += 1
    return None


def literal_string_arg_and_rest(args_text):
    """(value, rest): `value` is exactly literal_string_arg's answer --
    None (the never-guess answer) unless the FIRST argument is a plain
    literal string. `rest` is the raw, unparsed text of every argument
    AFTER that first one (the text following its trailing comma, or ""
    when there is none) -- "" whenever value is None, since there is then
    no known first-argument boundary to split on. Exists so a caller
    (e.g. a methods= scan) can search only the remainder, never the path
    literal's own contents -- scanning `args_text` whole would let a
    keyword-shaped substring INSIDE the path string itself be misread as
    a real keyword argument."""
    if not isinstance(args_text, str):
        return None, ""
    s = args_text.lstrip()
    if not s:
        return None, ""
    if s[0] == "`":
        return None, ""  # a JS template literal is never a literal value
    i = 0
    n = len(s)
    prefix = ""
    while i < n and s[i].isalpha():
        prefix += s[i]
        i += 1
    if i >= n or s[i] not in ('"', "'"):
        return None, ""  # bare name, attribute, or no immediate quote at all
    if prefix.lower() not in ("", "r"):
        return None, ""  # f/F/rf/fr/b/B/rb/br -- never read as a literal
    quote = s[i]
    if s[i:i + 3] == quote * 3:
        return None, ""  # triple-quoted route paths are not supported
    j = i + 1
    buf = []
    closed = False
    while j < n:
        c = s[j]
        if c == "\\" and j + 1 < n and s[j + 1] in ("\\", quote):
            buf.append(s[j + 1])
            j += 2
            continue
        if c == quote:
            closed = True
            break
        buf.append(c)
        j += 1
    if not closed:
        return None, ""
    tail = s[j + 1:]
    stripped = tail.strip()
    if stripped and not stripped.startswith(","):
        return None, ""  # concatenation, .format(), adjacent strings, etc.
    rest = stripped[1:].strip() if stripped.startswith(",") else stripped
    return "".join(buf), rest


def literal_string_arg(args_text):
    """The FIRST argument of `args_text` when and only when it is a plain
    literal string. None (the never-guess answer) for anything else --
    an f-string, a template literal, a bare name/attribute, concatenation,
    a format() call, adjacent-string concatenation, or a bytes prefix."""
    return literal_string_arg_and_rest(args_text)[0]


def literal_string_list(bracket_text):
    """The literal string elements of a `[...]`/`(...)` bracket text, in
    order, when EVERY element is a plain literal string -- None otherwise
    (a bare name, an f-string, anything not statically known)."""
    if not isinstance(bracket_text, str) or len(bracket_text) < 2:
        return None
    inner = bracket_text[1:-1]
    if inner.strip() == "":
        return ()
    parts = []
    cur = []
    i = 0
    n = len(inner)
    while i < n:
        c = inner[i]
        if c in ('"', "'"):
            quote = c
            j = i + 1
            while j < n:
                if inner[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if inner[j] == quote:
                    j += 1
                    break
                j += 1
            cur.append(inner[i:j])
            i = j
            continue
        if c == ",":
            parts.append("".join(cur))
            cur = []
            i += 1
            continue
        cur.append(c)
        i += 1
    tail = "".join(cur)
    if tail.strip():
        parts.append(tail)
    out = []
    for p in parts:
        v = literal_string_arg(p)
        if v is None:
            return None
        out.append(v)
    return tuple(out)


def leading_string_literal(text):
    """The literal string value beginning at the first non-whitespace
    character of `text` -- an ordinary '...' or "..." token only (no f/r/b
    prefix, no triple-quote, the same never-guess posture
    literal_string_arg takes on those). Unlike literal_string_arg, nothing
    about what follows the closing quote is examined -- the CALLER's own
    grammar decides whether trailing text is valid. literal_string_arg
    exists for a call ARGUMENT, where the only valid tail is "" or a
    comma introducing the next argument; this exists for a value sitting
    inside some other grammar (an object-literal `key: '...'` pair, whose
    valid tail is a `}` or `, next_key: ...`) where that same rule would
    be wrong. None (never-guess) for anything else, including no leading
    quote at all."""
    if not isinstance(text, str):
        return None
    s = text.lstrip()
    if not s or s[0] not in ('"', "'"):
        return None
    quote = s[0]
    if s[:3] == quote * 3:
        return None  # triple-quoted -- not supported, matches literal_string_arg
    j = 1
    n = len(s)
    buf = []
    while j < n:
        c = s[j]
        if c == "\\" and j + 1 < n and s[j + 1] in ("\\", quote):
            buf.append(s[j + 1])
            j += 2
            continue
        if c == quote:
            return "".join(buf)
        if c == "\n":
            return None
        buf.append(c)
        j += 1
    return None


def split_top_level_args(args_text):
    """The raw, unparsed text of each top-level argument in a call's
    already-extracted argument text (call_args' own return value), split
    on commas at bracket depth 0 -- quote-aware ('/"/`) and bracket-aware
    ((), [], {}) so a comma inside a nested call, list, object literal or
    string can never split one argument into two. Each element is
    stripped of surrounding whitespace; "" (no arguments) -> (). Never
    raises."""
    if not isinstance(args_text, str):
        return ()
    s = args_text
    n = len(s)
    depth = 0
    start = 0
    parts = []
    i = 0
    while i < n:
        c = s[i]
        if c in ('"', "'", "`"):
            quote = c
            j = i + 1
            while j < n:
                if s[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if s[j] == quote:
                    j += 1
                    break
                if quote != "`" and s[j] == "\n":
                    break
                j += 1
            i = j
            continue
        if c in "([{":
            depth += 1
            i += 1
            continue
        if c in ")]}":
            depth -= 1
            i += 1
            continue
        if c == "," and depth == 0:
            parts.append(s[start:i].strip())
            i += 1
            start = i
            continue
        i += 1
    tail = s[start:].strip()
    if tail:
        parts.append(tail)
    return tuple(parts)


_BARE_IDENT_RE = re.compile(r'^[A-Za-z_$][\w$]*$')


def bare_identifier(text):
    """The identifier name when `text` is EXACTLY a bare name -- no dots,
    no calls, no brackets, nothing else -- surrounding whitespace
    stripped first. None for anything else. The grammar matches every
    existing bound-name regex in every pack: letters/digits/underscore,
    plus a leading/embedded `$` for the JS packs (never produced by
    Python source, so harmless there)."""
    if not isinstance(text, str):
        return None
    s = text.strip()
    return s if _BARE_IDENT_RE.match(s) else None


_ATTR_TAIL_RE = re.compile(
    r'^[A-Za-z_$][\w$]*(?:\s*\.\s*[A-Za-z_$][\w$]*)+$')


def attribute_tail(text):
    """The LAST identifier in a simple dotted attribute chain
    (`users.router` -> "router", `a.b.c` -> "c") -- None for a bare name
    (bare_identifier's own job), a call, a subscript, or anything else
    that is not a plain dotted chain of identifiers. Surrounding
    whitespace stripped first; whitespace around each `.` tolerated.
    Exists so a mount/include call whose router argument is a module
    attribute (`app.include_router(users.router, ...)` -- the dominant
    FastAPI form for a router imported from another file) can still name
    the router by its OWN bound name, the same name a router-declaration
    fact in that other file would carry."""
    if not isinstance(text, str):
        return None
    s = text.strip()
    if not _ATTR_TAIL_RE.match(s):
        return None
    return s.rsplit(".", 1)[1].strip()


def attribute_head(text):
    """The FIRST identifier in a simple dotted attribute chain
    (`ledgers.router` -> "ledgers", `a.b.c` -> "a") -- None on the exact
    same grammar attribute_tail refuses (a bare name, a call, a
    subscript, or anything else that is not a plain dotted chain of
    identifiers). Exists so an attribute-form mount argument's own HEAD
    -- the local name a module was imported under -- can be looked up in
    this file's own module-import map (`py_import_maps`), separately
    from attribute_tail's TAIL (the declared name within that module)."""
    if not isinstance(text, str):
        return None
    s = text.strip()
    if not _ATTR_TAIL_RE.match(s):
        return None
    return s.split(".", 1)[0].strip()


# ---------------------------------------------------------------------------
# ALIAS -> IDENTITY, the EXTRACTION half -- literal python
# import-statement reading. Lives here (shared shape, shared helpers
# module) rather than duplicated per Python pack; never resolved to a
# real uid here (that join belongs to the renderer -- see
# registry.resolve_py_module_spec, a BY-VALUE mirror of
# ambitgraph/edges.py's own `_resolve_python_import`, kept independently
# in registry.py since `ambit_map` imports no `ambitgraph`). Never file
# I/O; every function here is pure over text
# already handed to it, matching every other helper in this module.
# ---------------------------------------------------------------------------

# The gap after "from" is the whole run of spaces and tabs when a dotted name follows it, else the run but its last
# character, which the blank before "import" then takes; possessive runs read a long gap once, never re-split.
_PY_FROM_IMPORT_HEADER_RE = re.compile(r'(?m)^[ \t]*from(?:[ \t]++(?=[\w.])|(?:[ \t](?=[ \t]))++)'
                                       r'(\.*+)([\w.]*+)[ \t]+import\b')
_PY_IMPORT_RE = re.compile(r'(?m)^[ \t]*import[ \t]+([\w.]+)(?:[ \t]+as[ \t]+([A-Za-z_]\w*))?')
_PY_IMPORT_NAME_RE = re.compile(r'^[A-Za-z_]\w*$')


def _py_clause_span(text, import_kw_end):
    """(start, end) of a from-import clause -- the names between `import`
    and the end of the statement, in `text`. A parenthesized clause's
    span (balanced-paren scan) covers every physical line it spans --
    `from .routers import (\\n    ledgers,\\n    ...\\n)` reads correctly
    as one clause, the common multi-line shape (one file importing
    several router modules at once). A bare (non-parenthesized) clause runs to the end of its own
    physical line only -- a backslash line continuation on a bare clause
    is not followed, never guessed at past it. None for an unterminated
    `(` -- the whole clause is simply not read, never guessed at. BY-VALUE
    mirror of ambitgraph/edges.py's own `_py_clause_span`."""
    i, n = import_kw_end, len(text)
    while i < n and text[i] in " \t":
        i += 1
    if i < n and text[i] == "(":
        depth, j = 0, i
        while j < n:
            if text[j] == "(":
                depth += 1
            elif text[j] == ")":
                depth -= 1
                if depth == 0:
                    return i, j + 1
            j += 1
        return None
    nl = text.find("\n", i)
    return i, (nl if nl != -1 else n)


def py_import_maps(blanked_text):
    """(name_imports, module_imports) -- two dicts read off LITERAL Python
    import statements in `blanked_text` (already passed through
    blank_py_noncode by the caller, so a comment or a string's own text
    can never masquerade as an import). Never guessed: a clause shape
    this grammar does not recognise (a starred import, an unterminated
    parenthesized clause, anything but a bare name or `name as alias`)
    contributes nothing for that one clause, silently -- the same
    never-guess posture every other helper in this module takes.

    name_imports   -- bound_name -> (module_spec, original_name) for every
                       `from <module_spec> import <original_name> [as
                       <bound_name>]` -- e.g. `from .auth import bp as
                       auth_bp` yields name_imports["auth_bp"] ==
                       (".auth", "bp"); `from x import y` (no alias)
                       yields name_imports["y"] == ("x", "y"); a
                       parenthesized multi-name clause spanning several
                       physical lines reads every name in it. Covers the
                       BARE-IDENTIFIER mount form
                       (`register_blueprint(auth_bp, ...)`).

                       KNOWN LIMITATION (guarded against regression):
                       this map is FILE-GLOBAL -- it has no notion of
                       which function body or branch a binding lives in.
                       A bound name seen with more than one DISTINCT
                       target anywhere in the file (the flask app-factory
                       idiom -- `def wire_admin(): from .admin import bp`
                       next to `def wire_public(): from .public import
                       bp`, both real, both live in different call
                       paths) is refused entirely: it never appears in
                       name_imports, so module_spec stays "" downstream
                       and the renderer's own never-guess path (fallback
                       name-coincidence resolution, then the honest
                       MOUNT_UNRESOLVED note) applies. A
                       name bound to the SAME target more than once
                       (`from .auth import bp` repeated, or reached via
                       two equivalent clauses) is unaffected -- there is
                       only one distinct target to refuse.
    module_imports -- bound_alias -> module_spec for every plain `import
                       <module_spec> [as <bound_alias>]` -- e.g. `import
                       routers.users as u` yields module_imports["u"] ==
                       "routers.users"; `import ledgers` (no alias, one
                       segment) yields module_imports["ledgers"] ==
                       "ledgers". A DOTTED plain import with no alias
                       (`import routers.users`) binds only the top
                       package name in real Python, one hop short of what
                       a two-segment attribute mount needs -- never
                       guessed at, so it contributes nothing.

    Together with attribute_head_module_spec (below), these cover the
    ATTRIBUTE-FORM mount head (`include_router(ledgers.router, ...)`) --
    including the common shape, `from .routers import
    (ledgers, ...)` then `ledgers.router`: Python's `from package import
    name` is ambiguous between "name is an object inside package" and
    "name is a submodule of package"; attribute_head_module_spec resolves
    that ambiguity the only way an attribute-mount head CAN (the
    submodule reading), and resolution against known_uids downstream
    stays exact-literal either way -- a wrong reading here simply never
    matches a real file, never a fabricated fact.

    `module_spec` is the leading-dots-plus-dotted-path text exactly as
    written -- never resolved to a real uid here (registry.
    resolve_py_module_spec does that); that join belongs to the renderer,
    the same posture RouterDecl's own docstring states for its own `name`
    field."""
    name_targets = {}    # bound_name -> set of (module_spec, original_name)
    module_targets = {}  # bound_alias -> set of module_spec
    if not isinstance(blanked_text, str):
        return {}, {}
    for m in _PY_FROM_IMPORT_HEADER_RE.finditer(blanked_text):
        dots, module = m.group(1), m.group(2)
        module_spec = dots + module
        span = _py_clause_span(blanked_text, m.end())
        if span is None:
            continue
        start, end = span
        text = blanked_text[start:end].strip()
        if text.startswith("(") and text.endswith(")"):
            text = text[1:-1].strip()
        if text in ("", "*"):
            continue
        for item in text.split(","):
            parts = item.split()
            if not parts:
                continue  # a trailing comma before the closing paren
            if len(parts) == 1:
                original = bound = parts[0]
            elif len(parts) == 3 and parts[1] == "as":
                original, bound = parts[0], parts[2]
            else:
                continue  # not a shape this grammar covers
            if _PY_IMPORT_NAME_RE.match(original) and _PY_IMPORT_NAME_RE.match(bound):
                name_targets.setdefault(bound, set()).add((module_spec, original))
    for m in _PY_IMPORT_RE.finditer(blanked_text):
        module, alias = m.group(1), m.group(2)
        if alias:
            module_targets.setdefault(alias, set()).add(module)
        elif "." not in module:
            module_targets.setdefault(module, set()).add(module)
            # else: a dotted plain import with no alias binds only its own
            # top package locally -- one hop short of a two-segment
            # attribute chain, never guessed at.
    # KNOWN LIMITATION: a name bound to more than one DISTINCT target
    # anywhere in the file is refused entirely -- see this function's own
    # docstring. A name bound to the same target repeatedly keeps that
    # one target.
    name_imports = {n: next(iter(t)) for n, t in name_targets.items() if len(t) == 1}
    module_imports = {n: next(iter(t)) for n, t in module_targets.items() if len(t) == 1}
    return name_imports, module_imports


def attribute_head_module_spec(head, module_imports, name_imports):
    """The module_spec an attribute-form mount's own HEAD names -- checks
    `module_imports` first (a plain `import X [as head]`), then falls
    back to `name_imports` read as a SUBMODULE reference (`from X import
    head` -- see py_import_maps' own docstring for why the submodule
    reading is the only one an attribute head can ever mean). None when
    `head` is bound by neither map, or is None."""
    if head is None:
        return None
    if head in module_imports:
        return module_imports[head]
    binding = name_imports.get(head)
    if binding is None:
        return None
    from_mod, from_name = binding
    i = 0
    n = len(from_mod)
    while i < n and from_mod[i] == ".":
        i += 1
    dots, remainder = from_mod[:i], from_mod[i:]
    return dots + (remainder + "." + from_name if remainder else from_name)


# resolve_py_module_spec (the module_spec -> real-uid resolution half)
# lives in registry.py, NOT here -- registry.py already sits BELOW this
# module in the dependency order (contract.py imports registry, never the
# reverse). See registry.py's own import-resolution section for the
# BY-VALUE mirror of ambitgraph/edges.py's `_resolve_python_import` this
# module's docstring above describes.


def kwarg_text(parts, name):
    """(found, raw_text) for a `name=value` keyword argument among `parts`
    (split_top_level_args' own tuple) -- the first match, against the
    EXACT keyword only (a part's text must start with `name` followed
    only by whitespace and `=`, so a `url_prefix=` argument can never
    satisfy a `prefix` search). `found=False` (with raw_text="") means no
    argument carries this keyword at all -- distinct from a keyword
    present with a non-literal value, so a caller can tell "not
    specified, nothing to say" from "specified, but not statically
    known". Never raises."""
    if not isinstance(parts, (tuple, list)) or not isinstance(name, str) or not name:
        return False, ""
    rx = re.compile(r'^' + re.escape(name) + r'\s*=\s*(.*)$', re.S)
    for p in parts:
        if not isinstance(p, str):
            continue
        m = rx.match(p)
        if m:
            return True, m.group(1)
    return False, ""


def blank_py_noncode(text):
    """Same length, same newlines: the CONTENTS of `#` comments and of
    triple-quoted strings become spaces; single-line string literals are
    preserved verbatim."""
    if not isinstance(text, str):
        return ""
    out = []
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c == "#":
            j = i
            while j < n and text[j] != "\n":
                j += 1
            out.append(" " * (j - i))
            i = j
            continue
        if c in ('"', "'"):
            quote = c
            if text[i:i + 3] == quote * 3:
                close = quote * 3
                out.append(close)
                j = i + 3
                content_start = j
                while j < n and text[j:j + 3] != close:
                    j += 1
                content = text[content_start:j]
                out.append("".join(ch if ch == "\n" else " " for ch in content))
                if j < n:
                    out.append(close)
                    i = j + 3
                else:
                    i = j
                continue
            start = i
            j = i + 1
            while j < n:
                if text[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if text[j] == quote:
                    j += 1
                    break
                if text[j] == "\n":
                    break
                j += 1
            out.append(text[start:j])
            i = j
            continue
        out.append(c)
        i += 1
    return "".join(out)


def blank_js_noncode(text):
    """Same contract for JS/TS: `//` and `/* */` contents blanked; ' " and
    ` string bodies preserved. HONEST LIMIT: regex literals are not
    tracked, so a '//' inside a regex can blank the rest of that line --
    the failure mode is a MISSED route, never an invented one."""
    if not isinstance(text, str):
        return ""
    out = []
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c == "/" and i + 1 < n and text[i + 1] == "/":
            j = i
            while j < n and text[j] != "\n":
                j += 1
            out.append(" " * (j - i))
            i = j
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "*":
            j = i + 2
            while j < n and text[j:j + 2] != "*/":
                j += 1
            end = min(j + 2, n)
            seg = text[i:end]
            out.append("".join(ch if ch == "\n" else " " for ch in seg))
            i = end
            continue
        if c in ('"', "'", "`"):
            quote = c
            start = i
            j = i + 1
            while j < n:
                if text[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if text[j] == quote:
                    j += 1
                    break
                if quote != "`" and text[j] == "\n":
                    break
                j += 1
            out.append(text[start:j])
            i = j
            continue
        out.append(c)
        i += 1
    return "".join(out)


def blank_js_stringbodies(text):
    """Same length as `text`, meant to run AFTER blank_js_noncode on its
    output: additionally blanks the CONTENTS of every ' " and ` string/
    template literal to spaces (newlines kept, so the newline count is
    unchanged) while leaving the quote characters themselves in place.
    Produces a CODE-ONLY variant for route-call DISCOVERY, so a call
    written inside a string or template literal's own text (a doc
    example, an error message, a test-name string) can never be matched
    as a real call site. The literal path text is still read from the
    (string-preserving) blank_js_noncode text at the SAME offset -- both
    variants share the same length by construction."""
    if not isinstance(text, str):
        return ""
    out = []
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c in ('"', "'", "`"):
            quote = c
            start = i
            j = i + 1
            while j < n:
                if text[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if text[j] == quote:
                    j += 1
                    break
                if quote != "`" and text[j] == "\n":
                    break
                j += 1
            token = text[start:j]
            closed = len(token) >= 2 and token[-1] == quote
            inner = token[1:-1] if closed else token[1:]
            blanked_inner = "".join(ch if ch == "\n" else " " for ch in inner)
            out.append(quote)
            out.append(blanked_inner)
            if closed:
                out.append(quote)
            i = j
            continue
        out.append(c)
        i += 1
    return "".join(out)


_STOP_CHARS = "[=<>!~;@ ."


def _dep_name_from_spec(spec):
    if not isinstance(spec, str):
        return ""
    spec = spec.strip()
    if not spec:
        return ""
    idx = len(spec)
    for ch in _STOP_CHARS:
        p = spec.find(ch)
        if p != -1:
            idx = min(idx, p)
    return spec[:idx].strip().lower()


def deps_from_requirements(text):
    """Lower-cased distribution names from a requirements.txt. Strips `#`
    comments, blank lines, and option lines (-r, -e, --index-url, ...)."""
    if not isinstance(text, str) or not text:
        return frozenset()
    out = set()
    for raw_line in text.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        name = _dep_name_from_spec(line)
        if name:
            out.add(name)
    return frozenset(out)


def deps_from_pyproject(text):
    """(frozenset(names), note) over a pyproject.toml: project.dependencies,
    project.optional-dependencies (every list), tool.poetry.dependencies
    (keys). tomllib raising -> (frozenset(), reg.DIALECT_PYPROJECT_UNREADABLE)."""
    if not isinstance(text, str) or not text:
        return (frozenset(), "")
    try:
        data = tomllib.loads(text)
    except Exception:
        return (frozenset(), reg.DIALECT_PYPROJECT_UNREADABLE)
    names = set()
    project = data.get("project") if isinstance(data, dict) else None
    if isinstance(project, dict):
        for d in project.get("dependencies") or []:
            n = _dep_name_from_spec(d) if isinstance(d, str) else ""
            if n:
                names.add(n)
        optional = project.get("optional-dependencies")
        if isinstance(optional, dict):
            for lst in optional.values():
                if isinstance(lst, list):
                    for d in lst:
                        n = _dep_name_from_spec(d) if isinstance(d, str) else ""
                        if n:
                            names.add(n)
    tool = data.get("tool") if isinstance(data, dict) else None
    if isinstance(tool, dict):
        poetry = tool.get("poetry")
        if isinstance(poetry, dict):
            pd = poetry.get("dependencies")
            if isinstance(pd, dict):
                for k in pd:
                    if isinstance(k, str):
                        n = k.strip().lower()
                        if n and n != "python":
                            names.add(n)
    return (frozenset(names), "")


def deps_from_package_json(text):
    """(frozenset(names), note): the keys of "dependencies" and
    "devDependencies". Unparseable, or not a JSON object ->
    (frozenset(), reg.DIALECT_PACKAGE_JSON_UNREADABLE)."""
    if not isinstance(text, str) or not text:
        return (frozenset(), "")
    try:
        data = json.loads(text)
    except Exception:
        return (frozenset(), reg.DIALECT_PACKAGE_JSON_UNREADABLE)
    if not isinstance(data, dict):
        return (frozenset(), reg.DIALECT_PACKAGE_JSON_UNREADABLE)
    names = set()
    for key in ("dependencies", "devDependencies"):
        d = data.get(key)
        if isinstance(d, dict):
            for k in d:
                if isinstance(k, str):
                    names.add(k.strip().lower())
    return (frozenset(names), "")


def dedup_notes(seq):
    """First-seen-order dedup over a sequence of note strings. One spelling,
    used by both probe_notes() below and orchestrate.run_dialects() when it
    joins the walk's own cap note ahead of the probe's parse notes."""
    seen = set()
    out = []
    for n in seq:
        if n not in seen:
            seen.add(n)
            out.append(n)
    return tuple(out)


def probe_manifests(probe, kind):
    """((path, text), ...) for ONE manifest kind: every (path, text) pair
    the probe's per-kind tuple carries, PLUS the legacy root field under
    its own bare filename when the tuple does not already carry that
    path. One spelling for both Probe shapes (a hand-built Probe with
    only the root field, and a build_probe Probe with the walked tuple),
    so no helper below needs a branch."""
    root_field, tuple_field = _MANIFEST_FIELDS.get(kind, (None, None))
    if root_field is None:
        return ()
    rows = list(getattr(probe, tuple_field, None) or ())
    paths = {p for p, _ in rows}
    root_text = getattr(probe, root_field, None)
    if root_text is not None and kind not in paths:
        rows = [(kind, root_text)] + rows
    return tuple(rows)


def probe_for_one_manifest(kind, path, text):
    """A Probe carrying ONLY this one (path, text) manifest -- in its own
    tuple field, with no legacy root field and no has_dirs -- so a caller
    (the orchestrator) can ask a pack's OWN detect(probe) "does THIS
    manifest, alone, with no directory signal, already satisfy you?"
    without knowing anything about what that pack actually checks. Every
    OTHER manifest kind, and has_dirs, answers empty on the returned
    Probe -- exactly like a repo where nothing else exists."""
    _, tuple_field = _MANIFEST_FIELDS.get(kind, (None, None))
    if tuple_field is None:
        return Probe()
    return Probe(**{tuple_field: ((path, text),)})


def probe_manifest_paths(probe):
    """Every manifest path this probe read, sorted, deduped -- the honesty
    record the artifact persists."""
    out = set()
    for kind in _MANIFEST_FIELDS:
        for path, _text in probe_manifests(probe, kind):
            out.add(path)
    return tuple(sorted(out))


def probe_js_deps(probe):
    """frozenset: the union of deps_from_package_json over EVERY
    package.json the probe read. A dependency declared in a subpackage
    manifest counts."""
    out = set()
    for _path, text in probe_manifests(probe, MANIFEST_PACKAGE_JSON):
        out |= deps_from_package_json(text)[0]
    return frozenset(out)


def probe_py_deps(probe):
    """frozenset: the union of deps_from_requirements over every
    requirements.txt and deps_from_pyproject over every pyproject.toml."""
    out = set()
    for _path, text in probe_manifests(probe, MANIFEST_REQUIREMENTS):
        out |= deps_from_requirements(text)
    for _path, text in probe_manifests(probe, MANIFEST_PYPROJECT):
        out |= deps_from_pyproject(text)[0]
    return frozenset(out)


def probe_has_dir_named(probe, name):
    """True when the probe saw a directory with this exact NAME -- an
    immediate child (a bare name in has_dirs) or a deeper one carried as a
    '/'-joined relative path."""
    dirs = getattr(probe, "has_dirs", None) or frozenset()
    for d in dirs:
        if d == name or d.rsplit("/", 1)[-1] == name:
            return True
    return False


def probe_notes(probe):
    """Every honesty sentence the PROBE itself owes the reader: the
    unparseable-package.json note and the unparseable-pyproject note, over
    EVERY manifest of each kind the probe read (root first, then walked
    subpackage manifests, per probe_manifests' own order), deduped."""
    out = []
    for _path, text in probe_manifests(probe, MANIFEST_PACKAGE_JSON):
        _, note = deps_from_package_json(text)
        if note:
            out.append(note)
    for _path, text in probe_manifests(probe, MANIFEST_PYPROJECT):
        _, note2 = deps_from_pyproject(text)
        if note2:
            out.append(note2)
    return dedup_notes(out)


# ---------------------------------------------------------------------------
# The entry-point glob language + resolver. Lives here, where the pattern
# language is defined and evaluated, so resolving in one place yields a
# report field that carries REAL PATHS rather than raw patterns a
# renderer would have to re-match itself.
# ---------------------------------------------------------------------------

ENTRY_GLOB_DOC = """A pattern is matched against the WHOLE repo-relative posix uid,
case-folded on both sides. `*` matches within ONE path segment and never crosses `/`;
there is no `**`. `required_symbol`, when non-empty, additionally requires the unit to
declare a symbol of that name."""


def _seg_match(pseg, useg):
    """One path segment of a glob against one uid segment ('/' never
    appears in either, by construction): `*` matches zero or more
    characters WITHIN this segment. A small DP table, not `re` and not
    `fnmatch` (fnmatch's `*` crosses '/')."""
    n, m = len(pseg), len(useg)
    dp = [[False] * (m + 1) for _ in range(n + 1)]
    dp[0][0] = True
    for i in range(1, n + 1):
        if pseg[i - 1] == "*":
            dp[i][0] = dp[i - 1][0]
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            if pseg[i - 1] == "*":
                dp[i][j] = dp[i - 1][j] or dp[i][j - 1]
            elif pseg[i - 1] == useg[j - 1]:
                dp[i][j] = dp[i - 1][j - 1]
    return dp[n][m]


def matches_entry_glob(pattern, uid):
    """See ENTRY_GLOB_DOC. Never raises; a non-string input answers False."""
    try:
        p = str(pattern).casefold().split("/")
        u = str(uid).casefold().split("/")
        if len(p) != len(u):
            return False
        for pseg, useg in zip(p, u):
            if not _seg_match(pseg, useg):
                return False
        return True
    except Exception:
        return False


def resolve_entry_points(packs, model):
    """-> tuple of REAL uids present in this run, sorted, deduplicated --
    every (glob, required_symbol) pair from every pack's own `entry_points`
    tuple, matched against every unit's uid; a non-empty `required_symbol`
    additionally requires the unit to declare a symbol of that exact name.
    `packs` is the set of DialectPack objects that DETECTED in this run (a
    pack that did not detect declares nothing about this repo). Never
    raises."""
    out = set()
    try:
        units = getattr(model, "units", None) or {}
        uids = tuple(getattr(model, "unit_ids", ()) or ())
        for pack in packs or ():
            for pattern, required_symbol in getattr(pack, "entry_points", ()) or ():
                for uid in uids:
                    try:
                        if not matches_entry_glob(pattern, uid):
                            continue
                        if required_symbol:
                            unit = units.get(uid)
                            symbols = getattr(unit, "symbols", ()) or ()
                            if not any(getattr(s, "name", None) == required_symbol
                                       for s in symbols):
                                continue
                        out.add(uid)
                    except Exception:
                        continue
    except Exception:
        return ()
    return tuple(sorted(out))


# ---------------------------------------------------------------------------
# The registry (no dynamic discovery -- the wall bans it)
# ---------------------------------------------------------------------------


def all_packs():
    """The registry: every pack, name-sorted, imported EXPLICITLY."""
    from . import express_pack, fastapi_pack, flask_pack, nextjs_pack, supabase_pack
    return (express_pack.PACK, fastapi_pack.PACK, flask_pack.PACK,
            nextjs_pack.PACK, supabase_pack.PACK)


# ---------------------------------------------------------------------------
# Serialization (pure, no I/O -- orchestrate owns the file)
# ---------------------------------------------------------------------------

SCHEMA_VERSION = 1


def _route_to_json(r):
    return {"method": r.method, "path": r.path, "uid": r.uid, "line": r.line, "via": r.via}


def _tableref_to_json(r):
    return {"table": r.table, "op": r.op, "uid": r.uid, "line": r.line, "api": r.api}


def _rpcref_to_json(r):
    return {"name": r.name, "uid": r.uid, "line": r.line, "api": r.api}


def _bucketref_to_json(r):
    return {"name": r.name, "uid": r.uid, "line": r.line, "api": r.api}


def _mount_to_json(r):
    # module_spec/declared_name/root are
    # persisted ONLY when meaningfully set (the same rule _pack_to_json
    # applies to `failed`/`error`) -- an all-default Mount serializes to
    # just the four base keys, so its row stays byte-stable.
    d = {"prefix": r.prefix, "router_name": r.router_name, "uid": r.uid, "line": r.line}
    if r.module_spec:
        d["module_spec"] = r.module_spec
    if r.declared_name:
        d["declared_name"] = r.declared_name
    if r.root:
        d["root"] = True
    return d


def _routerdecl_to_json(r):
    return {"name": r.name, "uid": r.uid, "line": r.line}


def _unknown_to_json(u):
    return {"uid": u.uid, "line": u.line, "why": u.why, "path": u.path}


def _pack_to_json(p):
    d = {"name": p.name, "version": p.version, "detected": bool(p.detected)}
    if p.failed:
        d["failed"] = True
        d["error"] = p.error
    return d


def _facts_to_json(f):
    return {
        "pack": f.pack,
        "version": f.version,
        "routes": [_route_to_json(r) for r in f.routes],
        "table_refs": [_tableref_to_json(r) for r in f.table_refs],
        "rpc_refs": [_rpcref_to_json(r) for r in f.rpc_refs],
        "bucket_refs": [_bucketref_to_json(r) for r in f.bucket_refs],
        "mounts": [_mount_to_json(r) for r in f.mounts],
        "router_decls": [_routerdecl_to_json(r) for r in f.router_decls],
        "blind": list(f.blind),
        "unknown_sites": [_unknown_to_json(u) for u in f.unknown_sites],
    }


def report_to_json(report, generated_at):
    return {
        "v": SCHEMA_VERSION,
        "generated_at": generated_at,
        "packs": [_pack_to_json(p) for p in report.packs],
        "notes": list(report.notes),
        "facts": {f.pack: _facts_to_json(f) for f in report.facts},
        "manifests": list(report.manifests),
        "entry_points": list(report.entry_points),
        "orm_deps": list(report.orm_deps),
    }


def _route_from_json(r):
    if not isinstance(r, dict):
        return None
    try:
        return Route(method=str(r["method"]), path=str(r["path"]), uid=str(r["uid"]),
                     line=int(r["line"]), via=str(r["via"]))
    except (KeyError, TypeError, ValueError):
        return None


def _tableref_from_json(r):
    if not isinstance(r, dict):
        return None
    try:
        return TableRef(table=str(r["table"]), op=str(r["op"]), uid=str(r["uid"]),
                         line=int(r["line"]), api=str(r["api"]))
    except (KeyError, TypeError, ValueError):
        return None


def _rpcref_from_json(r):
    if not isinstance(r, dict):
        return None
    try:
        return RpcRef(name=str(r["name"]), uid=str(r["uid"]),
                       line=int(r["line"]), api=str(r["api"]))
    except (KeyError, TypeError, ValueError):
        return None


def _bucketref_from_json(r):
    if not isinstance(r, dict):
        return None
    try:
        return BucketRef(name=str(r["name"]), uid=str(r["uid"]),
                          line=int(r["line"]), api=str(r["api"]))
    except (KeyError, TypeError, ValueError):
        return None


def _mount_from_json(r):
    if not isinstance(r, dict):
        return None
    try:
        # additive-tolerant: an older artifact carries no
        # "module_spec"/"declared_name"/"root" key at all -- the absence law.
        module_spec = r.get("module_spec", "")
        module_spec = module_spec if isinstance(module_spec, str) else ""
        declared_name = r.get("declared_name", "")
        declared_name = declared_name if isinstance(declared_name, str) else ""
        return Mount(prefix=str(r["prefix"]), router_name=str(r["router_name"]),
                     uid=str(r["uid"]), line=int(r["line"]),
                     module_spec=module_spec, declared_name=declared_name,
                     root=bool(r.get("root", False)))
    except (KeyError, TypeError, ValueError):
        return None


def _routerdecl_from_json(r):
    if not isinstance(r, dict):
        return None
    try:
        return RouterDecl(name=str(r["name"]), uid=str(r["uid"]), line=int(r["line"]))
    except (KeyError, TypeError, ValueError):
        return None


def _unknown_from_json(u):
    if not isinstance(u, dict):
        return None
    try:
        path = u.get("path", "")
        return UnknownSite(uid=str(u["uid"]), line=int(u["line"]), why=str(u["why"]),
                            path=str(path) if isinstance(path, str) else "")
    except (KeyError, TypeError, ValueError):
        return None


def _facts_from_json(pack_name, row):
    if not isinstance(row, dict) or not isinstance(pack_name, str):
        return None
    version = row.get("version")
    if not isinstance(version, str):
        return None
    routes = [x for x in (_route_from_json(r) for r in row.get("routes") or []) if x is not None]
    table_refs = [x for x in (_tableref_from_json(r) for r in row.get("table_refs") or []) if x is not None]
    unknown = [x for x in (_unknown_from_json(u) for u in row.get("unknown_sites") or []) if x is not None]
    blind = tuple(b for b in (row.get("blind") or []) if isinstance(b, str))
    rpc_refs = [x for x in (_rpcref_from_json(r) for r in row.get("rpc_refs") or []) if x is not None]
    bucket_refs = [x for x in (_bucketref_from_json(r) for r in row.get("bucket_refs") or []) if x is not None]
    # additive-tolerant: an older artifact carries no "mounts" key at all
    # and reads back as () -- the absence law.
    mounts = [x for x in (_mount_from_json(r) for r in row.get("mounts") or []) if x is not None]
    # additive-tolerant, same absence law as mounts above: an older
    # artifact carries no "router_decls" key at all.
    router_decls = [x for x in (_routerdecl_from_json(r) for r in row.get("router_decls") or [])
                     if x is not None]
    return DialectFacts(
        pack=pack_name, version=version,
        routes=sort_routes(routes), table_refs=sort_table_refs(table_refs),
        rpc_refs=sort_rpc_refs(rpc_refs), bucket_refs=sort_bucket_refs(bucket_refs),
        mounts=sort_mounts(mounts), router_decls=sort_router_decls(router_decls),
        blind=blind, unknown_sites=sort_unknown(unknown))


def _pack_from_json(row):
    if not isinstance(row, dict):
        return None
    name = row.get("name")
    version = row.get("version")
    detected = row.get("detected")
    if not isinstance(name, str) or not isinstance(version, str) or not isinstance(detected, bool):
        return None
    failed = bool(row.get("failed", False))
    error = row.get("error") if isinstance(row.get("error"), str) else ""
    return PackRun(name=name, version=version, detected=detected, failed=failed, error=error)


def report_from_json(data):
    """FAIL-CLOSED, additive-tolerant. Never raises."""
    try:
        if not isinstance(data, dict) or data.get("v") != SCHEMA_VERSION:
            return DialectReport()

        packs = [p for p in (_pack_from_json(r) for r in data.get("packs") or []) if p is not None]
        packs = tuple(sorted(packs, key=lambda p: p.name))

        facts = []
        facts_obj = data.get("facts")
        if isinstance(facts_obj, dict):
            for pack_name in sorted(facts_obj):
                f = _facts_from_json(pack_name, facts_obj[pack_name])
                if f is not None:
                    facts.append(f)
        facts = tuple(facts)

        notes = tuple(n for n in (data.get("notes") or []) if isinstance(n, str))
        manifests = tuple(sorted(m for m in (data.get("manifests") or []) if isinstance(m, str)))
        # fail-closed, additive-tolerant: an older artifact carries no
        # "entry_points" key at all and reads back as () -- the absence law.
        entry_points = tuple(sorted(x for x in (data.get("entry_points") or [])
                                     if isinstance(x, str)))
        # fail-closed, additive-tolerant: an older artifact carries no
        # "orm_deps" key at all and reads back as () -- the absence law. A
        # plain `data.get("orm_deps") or []` would accept ANY iterable -- a
        # bare JSON string is iterable-of-characters, so a scalar "prisma"
        # would read back as six fabricated single-letter "ORM names"
        # (isinstance(x, str) is true of a character too). Guard the container shape
        # FIRST (only a JSON list is accepted; anything else, including a
        # string or a mapping, reads back as the empty tuple), then require
        # exact membership in reg.ORM_DEPS_ENUM -- the enumerated trigger, never
        # a value the render layer has to trust the reader never enforced
        # -- so an unknown/hostile member is dropped silently rather than
        # reaching the customer-facing sentence unescaped. set() dedupes:
        # a hand-edited or foreign-producer artifact repeating the same
        # name must not render it twice ("Prisma, Prisma").
        raw_orm_deps = data.get("orm_deps")
        orm_deps = tuple(sorted(set(
            x for x in (raw_orm_deps if isinstance(raw_orm_deps, list) else [])
            if isinstance(x, str) and x in reg.ORM_DEPS_ENUM)))

        return DialectReport(packs=packs, facts=facts, notes=notes, manifests=manifests,
                              entry_points=entry_points, orm_deps=orm_deps)
    except Exception:
        return DialectReport()
