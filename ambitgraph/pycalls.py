"""ast-based Python call-edge extraction for the call graph.

FOR edges.py ONLY. symbols.py's own Python extractor (regex-based, module
functions only, no methods) is a separate reader that serves its other
consumers -- this is a separate ast pass edges.py reads for the call graph
alone. Nothing here writes anywhere; it only parses text already read by
the caller.

THE LAW: an edge is emitted only when the callee name at a call site is
BOUND, IN THE SCOPE THAT SITE ACTUALLY SEES, to a repo import -- never by
textual name-match alone. A single flow-insensitive scope pass
(_ScopeBuilder/_resolve below) decides, for every bare-Name call and every
clean module.attr(...) call, which binding -- if any -- is in force: a
parameter, an assignment, a loop variable, a nested def, or any other
in-scope rebinding SHADOWS an outer import (no edge, no guess), two
bindings of one name in one scope are AMBIGUOUS (refused, never
last-wins), and only a name resolving to exactly one import in the
nearest scope that binds it draws an edge -- and then only when that
import's target file itself defines the name. Attribute/method calls
whose receiver is anything but a clean Name/Attribute chain (a call
result, a subscript) are dropped entirely and never guessed.

The definer pool (extract_py_file_facts's `definer_names`) includes class
methods as well as module functions. It only REPORTS which names more than
one file defines; it never decides a call, since the import already names
the target file and that file's own module_names decide.
"""
import ast
import re
from dataclasses import dataclass, field


@dataclass
class PyFileFacts:
    """Everything edges.py's Python call-graph pass needs from one file's
    AST, extracted in a single parse + a single scope-building walk.

    definer_names   -- module-level function/def names AND class method
                        names (len >= min_name_len). Definer-pool input
                        only; see module docstring for why methods count.
    call_sites      -- (name, lineno) for every ast.Call whose .func is a
                        plain ast.Name, len(name) >= min_name_len. Every
                        other call shape (attribute, subscript, call-of-
                        a-call, ...) is structurally absent from this list.
                        The call graph reads resolved_call_sites, the
                        scope-aware view of the same population; this list
                        is scope-BLIND and is read by this module's
                        extraction unit tests.
    import_bindings -- bound_name -> (dots, remainder, original_name) for
                        every `from <dots><remainder> import original_name
                        [as bound_name]` anywhere in the file (any nesting
                        depth -- a file-level "is this name bound
                        somewhere in this file" check, scope-BLIND). The
                        Python call lanes read module_scope_imports and the
                        scope pass's own resolutions; objects.py reads this
                        map to resolve a class's base names.
                        `dots`
                        and `remainder` are exactly the shape
                        edges.py's `_resolve_python_import(dots, remainder,
                        uid, known_uids)` already expects. A star import
                        (`from X import *`) is never a statically-known
                        binding and contributes nothing here (see
                        star_imports below for its own disclosure).
    scope_too_deep  -- True when the file nests deeper than the parser or
                        this pass can follow; parse_error is set with it,
                        so every existing reader treats the file as one it
                        could not read, and the count is published apart
                        from a syntax error.
    parse_error     -- True if the file is not parseable Python (or ast.parse
                        raised for any other reason -- a single malformed or
                        non-Python-3 file must never crash a whole-repo
                        pass); callers must treat this file as contributing
                        no python facts at all, same as an empty file.

    request_sites   -- (additive, default empty list): one
                        entry per requests.<verb>(...)/httpx.<verb>(...)
                        call site with a LITERAL path argument --
                        {"path": str, "line": int, "method_hint": str,
                        "is_external": bool} -- the Python half of the
                        net/fetch-route engine-side site facts (see
                        jscalls.py's own request_sites for the JS half;
                        same shape, same is_external rule). The path is
                        read from the first positional argument, or from
                        a literal `url=` keyword when there is no
                        positional argument -- the two real call shapes
                        `requests.get("/x")` and `requests.get(url="/x")`.
                        Matched purely on the literal module.method(...)
                        TEXT -- "requests"/"httpx" as the receiver, never
                        traced through a binding.
    request_sites_refused -- count of a requests.<verb>(...)/httpx.<verb>(
                        ...) call site whose path argument is NOT a
                        literal string (a variable, an f-string, a
                        computed expression) -- never guessed, only
                        counted, the same never-guess law jscalls.py's
                        own refusal counters already apply.

    own_calls       -- {called_name: {enclosing: n}} for every bare-Name
                        call site that SCOPE-RESOLVES to one of this
                        file's own MODULE-LEVEL definitions -- a def,
                        an async def or a class, the same kinds an
                        importing file can resolve a call to. A call
                        counts here only when the winning scope is the
                        module scope AND it binds that name exactly once:
                        a nested def of the same name is another function,
                        a parameter or any other rebinding shadows the
                        definition, and a name the module also rebinds
                        names no one definition.
                        `enclosing` is the innermost TEXTUAL def the call
                        site sits in, or "<module>" at top level (a class
                        body or a lambda does not change it). len(name) >=
                        min_name_len, the same floor call_sites applies.
    module_names    -- every def, async def and class name bound at this
                        file's module level (the direct children of the
                        module body): the names an import of this file can
                        resolve a call to, since it defines them itself.
    module_imports  -- every dotted path this file's plain `import a.b.c
                        [as m]` statements make reachable, at ANY nesting
                        depth (file-wide, scope-blind, matching
                        import_bindings' own granularity): an ALIASED
                        import contributes only its full path ("a.b.c");
                        an UNALIASED import contributes every prefix
                        ("a", "a.b", "a.b.c"), since `import a.b.c` binds
                        only the root "a" but makes "a.b" and "a.b.c"
                        reachable as attributes of it at runtime too. The
                        attribute lane's own longest-imported-prefix match
                        reads this set.
    module_scope_bindings -- every name this file binds AT MODULE SCOPE,
                        mapped to HOW MANY TIMES the module scope binds it,
                        by ANY binding form (import, assignment, def,
                        class, for-target, with-as, ...). The count is what
                        lets a reader apply this lane's standing law --
                        two bindings of one name in one scope refuse -- to
                        a package's own file; membership alone cannot see a
                        name that is imported AND then reassigned. The
                        package-
                        attribute-precedence check the attribute lane
                        applies to `from pkg import mod`: Python itself
                        prefers an already-bound attribute of `pkg` over
                        importing `pkg.mod` as a submodule, so any module-
                        scope binding of "mod" in pkg's own file wins,
                        not just an assignment.
    module_scope_imports -- of those, the ones bound BY AN IMPORT, mapped
                        to that import's own (dots, remainder,
                        original_name) details: the same check then asks
                        whether the module-scope binding IS the submodule
                        it would otherwise shadow. An import nested in a
                        function binds that function, never the module, so
                        it is absent here even though import_bindings, a
                        scope-blind map, still records it.
    star_imports    -- [(dots, remainder), ...] for every `from X import *`
                        anywhere in the file -- a star import binds no
                        particular name (so it never enters any scope's
                        bindings), but the attribute lane still needs to
                        know, per file, whether an in-repo star import
                        exists at all, to tell "genuinely unbound" apart
                        from "unbound because a star import could be
                        hiding it" (edges.py resolves each entry against
                        known_uids to decide "in-repo").
    resolved_call_sites -- the scope-aware sibling of call_sites: one
                        entry per bare-Name call, each
                        {"name", "line", "resolution", "detail"}.
                        `resolution` is one of "import" (bound exactly
                        once, by an import, in the nearest scope that
                        binds the name -- "detail" carries {"dots",
                        "remainder", "original_name"}), "type_checking_only"
                        (the same, but the import's own statement sits
                        under `if TYPE_CHECKING:` and no OTHER binding of
                        the name exists anywhere in the chain -- "detail"
                        has the same shape), "shadowed" (bound by anything
                        else, hiding an import an outer scope holds),
                        "local" (bound by anything else, with no outer
                        import to hide), "ambiguous" (two or more
                        bindings in the first scope that binds the name at
                        all), or "unbound" (no scope binds it). Lookup
                        walks the call site's own scope outward, SKIPPING
                        a class scope unless the site sits directly in
                        that class's own body (real Python name-resolution
                        semantics: a class body's own namespace is never
                        part of a nested function's scope chain).
    attribute_call_sites -- one entry per ast.Call whose func is an
                        ast.Attribute over a clean Name/Attribute chain (no
                        Call or Subscript anywhere in the receiver): each
                        {"root", "segments", "attr", "line", "resolution",
                        "detail"} -- `root` is the chain's leftmost Name,
                        `segments` the dotted Attribute names between the
                        root and the final `.attr` being called (e.g.
                        `a.b.compute()` records root="a", segments=["b"],
                        attr="compute"), `resolution`/`detail` are the
                        ROOT name's own scope resolution, in the exact
                        same shape resolved_call_sites uses (module.attr()
                        needs `module` itself to be genuinely bound, not
                        shadowed by a parameter or another rebind). A
                        receiver holding a Call or Subscript anywhere
                        (`f().attr()`, `a[0].attr()`) is not recorded at
                        all -- the same never-guess law as the bare lane.
    """
    definer_names: set = field(default_factory=set)
    module_names: set = field(default_factory=set)
    module_imports: set = field(default_factory=set)
    scope_too_deep: bool = False
    module_scope_bindings: dict = field(default_factory=dict)
    module_scope_imports: dict = field(default_factory=dict)
    star_imports: list = field(default_factory=list)
    call_sites: list = field(default_factory=list)
    resolved_call_sites: list = field(default_factory=list)
    attribute_call_sites: list = field(default_factory=list)
    import_bindings: dict = field(default_factory=dict)
    parse_error: bool = False
    request_sites: list = field(default_factory=list)
    request_sites_refused: int = 0
    own_calls: dict = field(default_factory=dict)
    own_call_name_rebound: int = 0
    module_def_names: set = field(default_factory=set)
    module_def_binding_counts: dict = field(default_factory=dict)


_DEF_TYPES = (ast.FunctionDef, ast.AsyncFunctionDef)
_TRY_TYPES = (ast.Try, ast.TryStar) if hasattr(ast, "TryStar") else (ast.Try,)
_HTTP_MODULE_NAMES = frozenset({"requests", "httpx"})
_HTTP_METHOD_NAMES = frozenset({
    "get", "post", "put", "delete", "patch", "head", "options"})
_URL_SCHEME = re.compile(r'^[A-Za-z][A-Za-z0-9+.\-]*://')

_IMPORT = "import"
_OTHER = "other"
_NO_BIND = {"is_def": False, "is_method": False}


def _is_external_url(path: str) -> bool:
    """Mirrors jscalls._is_external_url exactly -- a scheme://... or
    protocol-relative //... path, recorded honestly, never dropped here;
    the product-side JOIN excludes it by its own rule."""
    return bool(_URL_SCHEME.match(path)) or path.startswith("//")


def _literal_str(node) -> str | None:
    """A plain string literal's own value, or None for anything else (an
    f-string, a variable, a concatenation, a call) -- never guessed."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _type_checking_branches(node, alias_names: set) -> tuple:
    """Which branches of an `if` run only for a type checker, as
    (body, orelse) booleans.

    The test is a type-checking guard when it is the name TYPE_CHECKING,
    any name the file bound to it (`from typing import TYPE_CHECKING as
    TC`), or an attribute ending in .TYPE_CHECKING; then the body is
    type-checking-only. Negated, it is the else branch instead.
    """
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        body, orelse = _type_checking_branches(node.operand, alias_names)
        return orelse, body
    if isinstance(node, ast.Name) and (node.id == "TYPE_CHECKING"
                                       or node.id in alias_names):
        return True, False
    if isinstance(node, ast.Attribute) and node.attr == "TYPE_CHECKING":
        return True, False
    return False, False


def _pure_chain(node):
    """The (root_name, [segments]) of a clean Name/Attribute chain read
    off `node` (a Call's receiver, i.e. func.value) -- segments are the
    dotted attribute names between the root and wherever `node` stops,
    outermost last. (None, None) when `node` is not, at every level, a
    Name or an Attribute over one -- a Call or Subscript anywhere in the
    chain refuses the whole receiver, never guessed."""
    segments = []
    cur = node
    while isinstance(cur, ast.Attribute):
        segments.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        segments.reverse()
        return cur.id, segments
    return None, None


class _Scope:
    """One lexical scope in the file's scope tree. `bindings` maps a name
    to the list of binding events recorded directly in THIS scope (never
    redirected elsewhere by global/nonlocal); two or more entries for one
    name means that scope can never singularly resolve it. `kind` is one
    of "module", "function", "lambda", "comprehension", "class"."""
    __slots__ = ("kind", "parent", "bindings", "globals_", "nonlocals_")

    def __init__(self, kind: str, parent):
        self.kind = kind
        self.parent = parent
        self.bindings: dict = {}
        self.globals_: set = set()
        self.nonlocals_: set = set()

    def add(self, name: str, form: str, detail) -> None:
        self.bindings.setdefault(name, []).append((form, detail))


def _nonlocal_scope(scope, name: str):
    """The scope a `nonlocal name` declaration reaches: the nearest
    enclosing def or lambda that binds `name` itself, and otherwise the
    nearest enclosing def or lambda, so a declaration whose target this
    pass cannot see still lands outside the declaring scope."""
    node = scope
    fallback = None
    while node is not None:
        if node.kind in ("function", "lambda"):
            if name in node.bindings:
                return node
            if fallback is None:
                fallback = node
        node = node.parent
    return fallback


def _nearest(scope, kinds):
    """The first scope, walking from `scope` itself outward through
    .parent, whose kind is in `kinds`; None once the chain is exhausted."""
    node = scope
    while node is not None:
        if node.kind in kinds:
            return node
        node = node.parent
    return None


def _bind_type_params(node, scope) -> None:
    """Binds a def's or class's own type parameters (`def f[T]()`) in the
    scope they belong to. Older grammars carry no type_params at all, so
    nothing is bound there."""
    for param in getattr(node, "type_params", ()) or ():
        name = getattr(param, "name", None)
        if name:
            scope.add(name, _OTHER, dict(_NO_BIND))


def _shallow_global_nonlocal(node, out_globals: set, out_nonlocals: set) -> None:
    """Collects every name a `global`/`nonlocal` statement declares
    anywhere in `node`'s own subtree, walking every nested control-flow
    block (if/for/while/try/with/match) but stopping at a nested
    def/async def/class/lambda boundary -- each of those owns its own,
    separate declarations. Called once per top-level statement of a
    function body BEFORE that function's own bindings are recorded, so a
    `global x` appearing after an earlier use still redirects every
    binding of x in this scope (Python's declarations apply to the whole
    scope, never just the statements after them)."""
    pending = [node]
    while pending:
        current = pending.pop()
        if isinstance(current, ast.Global):
            out_globals.update(current.names)
            continue
        if isinstance(current, ast.Nonlocal):
            out_nonlocals.update(current.names)
            continue
        # a nested scope carries its own declarations, never this one's
        if isinstance(current, (*_DEF_TYPES, ast.ClassDef, ast.Lambda)):
            continue
        pending.extend(ast.iter_child_nodes(current))


class _ScopeBuilder:
    """One recursive pass over a module's AST that builds its full scope
    tree (module / function / lambda / comprehension / class scopes, each
    carrying every name bound directly in it) and records every call site
    worth resolving -- bare-Name and clean-Attribute-chain -- against the
    scope it lexically sits in. Resolution itself is deferred until the
    whole tree is built (_resolve, below): Python's own binding rule is
    flow-insensitive -- a name used before its binding statement, or on a
    branch that never runs it, is still local throughout the scope."""

    def __init__(self, min_name_len: int):
        self.min_name_len = min_name_len
        self.module = _Scope("module", None)
        self.module_imports: set = set()
        self.star_imports: list = []
        # names this file binds to typing.TYPE_CHECKING, so a guard
        # written with an alias reads as the guard it is
        self.type_checking_names: set = {"TYPE_CHECKING"}
        # nonlocal bindings, placed once the tree is complete
        self.deferred_nonlocals: list = []
        # (name, line, scope, enclosing_textual_def)
        self.bare_sites: list = []
        # (root, segments, attr, line, scope)
        self.attr_sites: list = []

    # ---- binding-target resolution ----------------------------------

    def _bind(self, scope: _Scope, name: str, form: str, detail) -> None:
        """Records one binding event of `name` into the scope it actually
        lands in: `scope` itself, unless a `global`/`nonlocal` declaration
        in `scope` redirects it to the module scope or to an enclosing
        function. A nonlocal binding is held until the whole tree is
        built, since the function it belongs to is the nearest enclosing
        one that binds the name, which a later statement may still be."""
        if name in scope.globals_:
            self.module.add(name, form, detail)
            return
        if name in scope.nonlocals_:
            self.deferred_nonlocals.append((scope, name, form, detail))
            return
        scope.add(name, form, detail)

    def settle_nonlocals(self) -> None:
        """Places every held nonlocal binding once the scope tree is
        complete, so the search sees every binding the file makes."""
        for scope, name, form, detail in self.deferred_nonlocals:
            target = _nonlocal_scope(scope.parent, name) or self.module
            target.add(name, form, detail)
        self.deferred_nonlocals = []

    def _bind_walrus(self, scope: _Scope, name: str) -> None:
        """A walrus target binds in the scope it sits in, except a
        comprehension, which hands it to the nearest enclosing def, lambda,
        class or module scope."""
        if scope.kind != "comprehension":
            self._bind(scope, name, _OTHER, dict(_NO_BIND))
            return
        target = _nearest(scope, ("function", "lambda", "class", "module")) \
            or self.module
        self._bind(target, name, _OTHER, dict(_NO_BIND))

    def _bind_target(self, node, scope: _Scope, enclosing: str, tc: bool) -> None:
        """Registers every Name an assignment-like target binds
        (Name/Tuple/List/Starred, recursively) and still walks every
        other sub-expression (an Attribute's own value, a Subscript's
        value/slice) for its own call sites -- storing into an attribute
        or a subscript is never itself a binding of the object it is
        stored on."""
        if isinstance(node, ast.Name):
            self._bind(scope, node.id, _OTHER, dict(_NO_BIND))
        elif isinstance(node, (ast.Tuple, ast.List)):
            for elt in node.elts:
                self._bind_target(elt, scope, enclosing, tc)
        elif isinstance(node, ast.Starred):
            self._bind_target(node.value, scope, enclosing, tc)
        else:
            self.walk(node, scope, enclosing, tc)

    def _bind_match_pattern(self, pattern, scope: _Scope) -> None:
        """Recursively binds every capture in a `match` case pattern:
        MatchAs.name (a plain `as` binding, or a bare name pattern),
        MatchStar.name (`*rest` in a sequence pattern) and
        MatchMapping.rest (`**rest` in a mapping pattern); a `_` wildcard
        carries name=None and binds nothing."""
        if pattern is None:
            return
        if isinstance(pattern, ast.MatchAs):
            if pattern.pattern is not None:
                self._bind_match_pattern(pattern.pattern, scope)
            if pattern.name is not None:
                self._bind(scope, pattern.name, _OTHER, dict(_NO_BIND))
        elif isinstance(pattern, ast.MatchStar):
            if pattern.name is not None:
                self._bind(scope, pattern.name, _OTHER, dict(_NO_BIND))
        elif isinstance(pattern, ast.MatchMapping):
            for p in pattern.patterns:
                self._bind_match_pattern(p, scope)
            if pattern.rest is not None:
                self._bind(scope, pattern.rest, _OTHER, dict(_NO_BIND))
        elif isinstance(pattern, ast.MatchSequence):
            for p in pattern.patterns:
                self._bind_match_pattern(p, scope)
        elif isinstance(pattern, ast.MatchOr):
            for p in pattern.patterns:
                self._bind_match_pattern(p, scope)
        elif isinstance(pattern, ast.MatchClass):
            for p in pattern.patterns:
                self._bind_match_pattern(p, scope)
            for p in pattern.kwd_patterns:
                self._bind_match_pattern(p, scope)

    # ---- call-site recording -----------------------------------------

    def _record_call(self, node: ast.Call, scope: _Scope, enclosing: str) -> None:
        """Appends a bare-Name call to bare_sites or a clean-chain
        attribute call to attr_sites, each gated by min_name_len on the
        name actually being called (the bare name, or the final attr)."""
        func = node.func
        if isinstance(func, ast.Name):
            if len(func.id) >= self.min_name_len:
                self.bare_sites.append((func.id, node.lineno, scope, enclosing))
            return
        if isinstance(func, ast.Attribute):
            root, segments = _pure_chain(func.value)
            if root is None:
                return
            if len(func.attr) >= self.min_name_len:
                self.attr_sites.append(
                    (root, segments, func.attr, node.lineno, scope))

    # ---- statement-level walk -----------------------------------------

    def walk_body(self, stmts, scope: _Scope, enclosing: str, tc: bool) -> None:
        """Visits every statement of a body in order (order only matters
        for textual bookkeeping like `enclosing`; binding collection
        itself is flow-insensitive)."""
        for stmt in stmts:
            self.walk_stmt(stmt, scope, enclosing, tc)

    def walk_stmt(self, node, scope: _Scope, enclosing: str, tc: bool) -> None:
        """Dispatches one statement: every statement type that carries a
        nested statement LIST is handled explicitly here (routing that
        list back through walk_body); every other statement type (Expr,
        Return, Raise, Assert, Pass, Break, Continue, ...) falls through
        to the generic expression walk over its own children."""
        if isinstance(node, (*_DEF_TYPES, )):
            self._walk_def(node, scope, enclosing, tc)
            return
        if isinstance(node, ast.ClassDef):
            self._walk_class(node, scope, enclosing, tc)
            return
        if isinstance(node, ast.Assign):
            self.walk(node.value, scope, enclosing, tc)
            for t in node.targets:
                self._bind_target(t, scope, enclosing, tc)
            return
        if isinstance(node, ast.AugAssign):
            self.walk(node.value, scope, enclosing, tc)
            self._bind_target(node.target, scope, enclosing, tc)
            return
        if isinstance(node, ast.AnnAssign):
            self.walk(node.annotation, scope, enclosing, tc)
            if node.value is not None:
                self.walk(node.value, scope, enclosing, tc)
            # a bare annotation (`x: T`, no value) still makes x local
            self._bind_target(node.target, scope, enclosing, tc)
            return
        if isinstance(node, getattr(ast, "TypeAlias", ())):
            # `type X = ...` binds X in the scope the statement sits in
            if isinstance(node.name, ast.Name):
                self._bind(scope, node.name.id, _OTHER, dict(_NO_BIND))
            return
        if isinstance(node, (ast.For, ast.AsyncFor)):
            self.walk(node.iter, scope, enclosing, tc)
            self._bind_target(node.target, scope, enclosing, tc)
            self.walk_body(node.body, scope, enclosing, tc)
            self.walk_body(node.orelse, scope, enclosing, tc)
            return
        if isinstance(node, ast.While):
            self.walk(node.test, scope, enclosing, tc)
            self.walk_body(node.body, scope, enclosing, tc)
            self.walk_body(node.orelse, scope, enclosing, tc)
            return
        if isinstance(node, ast.If):
            # `elif` is a nested If in orelse: chained here rather than
            # recursed into, so a long chain costs no interpreter frames
            while True:
                self.walk(node.test, scope, enclosing, tc)
                body_guard, else_guard = _type_checking_branches(
                    node.test, self.type_checking_names)
                self.walk_body(node.body, scope, enclosing, tc or body_guard)
                orelse = node.orelse
                tc = tc or else_guard
                if len(orelse) == 1 and isinstance(orelse[0], ast.If):
                    node = orelse[0]
                    continue
                self.walk_body(orelse, scope, enclosing, tc)
                return
        if isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                self.walk(item.context_expr, scope, enclosing, tc)
                if item.optional_vars is not None:
                    self._bind_target(item.optional_vars, scope, enclosing, tc)
            self.walk_body(node.body, scope, enclosing, tc)
            return
        if isinstance(node, _TRY_TYPES):
            self.walk_body(node.body, scope, enclosing, tc)
            for h in node.handlers:
                if h.type is not None:
                    self.walk(h.type, scope, enclosing, tc)
                if h.name:
                    self._bind(scope, h.name, _OTHER, dict(_NO_BIND))
                self.walk_body(h.body, scope, enclosing, tc)
            self.walk_body(node.orelse, scope, enclosing, tc)
            self.walk_body(node.finalbody, scope, enclosing, tc)
            return
        if isinstance(node, ast.Match):
            self.walk(node.subject, scope, enclosing, tc)
            for case in node.cases:
                self._bind_match_pattern(case.pattern, scope)
                if case.guard is not None:
                    self.walk(case.guard, scope, enclosing, tc)
                self.walk_body(case.body, scope, enclosing, tc)
            return
        if isinstance(node, ast.Global):
            scope.globals_.update(node.names)
            return
        if isinstance(node, ast.Nonlocal):
            scope.nonlocals_.update(node.names)
            return
        if isinstance(node, ast.Import):
            self._walk_import(node, scope, tc)
            return
        if isinstance(node, ast.ImportFrom):
            self._walk_import_from(node, scope, tc)
            return
        if isinstance(node, ast.Delete):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    self._bind(scope, t.id, _OTHER, dict(_NO_BIND))
                else:
                    self.walk(t, scope, enclosing, tc)
            return
        # Return, Raise, Assert, Expr, Pass, Break, Continue, ...: every
        # child left is an expression (or nothing at all).
        for child in ast.iter_child_nodes(node):
            self.walk(child, scope, enclosing, tc)

    def _walk_def(self, node, scope: _Scope, enclosing: str, tc: bool) -> None:
        """def/async def: the name binds in the ENCLOSING scope;
        decorators, parameter annotations/defaults and the return
        annotation evaluate in the enclosing scope too (real Python
        semantics -- they run at def time, before the new scope exists);
        the body and the parameters themselves belong to a fresh function
        scope."""
        self._bind(scope, node.name, _OTHER,
                  {"is_def": True, "is_method": scope.kind == "class"})
        for dec in node.decorator_list:
            self.walk(dec, scope, enclosing, tc)
        args = node.args
        all_args = (*args.posonlyargs, *args.args, *args.kwonlyargs)
        for a in all_args:
            if a.annotation is not None:
                self.walk(a.annotation, scope, enclosing, tc)
        if args.vararg is not None and args.vararg.annotation is not None:
            self.walk(args.vararg.annotation, scope, enclosing, tc)
        if args.kwarg is not None and args.kwarg.annotation is not None:
            self.walk(args.kwarg.annotation, scope, enclosing, tc)
        for d in (*args.defaults, *args.kw_defaults):
            if d is not None:
                self.walk(d, scope, enclosing, tc)
        if node.returns is not None:
            self.walk(node.returns, scope, enclosing, tc)
        fn_scope = _Scope("function", scope)
        _bind_type_params(node, fn_scope)
        for a in all_args:
            fn_scope.add(a.arg, _OTHER, dict(_NO_BIND))
        if args.vararg is not None:
            fn_scope.add(args.vararg.arg, _OTHER, dict(_NO_BIND))
        if args.kwarg is not None:
            fn_scope.add(args.kwarg.arg, _OTHER, dict(_NO_BIND))
        for stmt in node.body:
            _shallow_global_nonlocal(stmt, fn_scope.globals_, fn_scope.nonlocals_)
        self.walk_body(node.body, fn_scope, node.name, tc)

    def _walk_class(self, node: ast.ClassDef, scope: _Scope, enclosing: str,
                    tc: bool) -> None:
        """class: the name binds in the ENCLOSING scope; bases, keywords
        and decorators evaluate in the enclosing scope; the body gets its
        own class scope, which lookup skips for every site except one
        sitting directly in it (see _resolve)."""
        self._bind(scope, node.name, _OTHER, {"is_def": True, "is_method": False})
        for dec in node.decorator_list:
            self.walk(dec, scope, enclosing, tc)
        for b in node.bases:
            self.walk(b, scope, enclosing, tc)
        for kw in node.keywords:
            self.walk(kw.value, scope, enclosing, tc)
        cls_scope = _Scope("class", scope)
        _bind_type_params(node, cls_scope)
        for stmt in node.body:
            _shallow_global_nonlocal(stmt, cls_scope.globals_,
                                     cls_scope.nonlocals_)
        self.walk_body(node.body, cls_scope, enclosing, tc)

    def _walk_import(self, node: ast.Import, scope: _Scope, tc: bool) -> None:
        """`import a.b.c [as m]`: aliased binds the alias to the full
        dotted path; unaliased binds only the ROOT component ("a") --
        real Python semantics -- while every prefix of the dotted path
        still joins module_imports (both "a" and "a.b" become reachable
        attributes of the bound "a" at runtime). Real Python also lets
        `import a` and a later `import a.b` coexist -- both keep "a"
        bound to the SAME package, the second only adding "b" as one of
        its attributes -- so repeated unaliased imports of one root (in
        one scope, same TYPE_CHECKING-ness) coalesce into the root's
        FIRST binding instead of each adding its own competing entry;
        anything else rebinding that root still counts as its own event
        (an aliased import of it, or a plain assignment, IS a genuine
        second binding)."""
        for alias in node.names:
            dotted = alias.name
            if alias.asname:
                self.module_imports.add(dotted)
                self._bind(scope, alias.asname, _IMPORT,
                          {"kind": "module", "dots": "", "remainder": dotted,
                           "original_name": None, "type_checking": tc})
            else:
                parts = dotted.split(".")
                for i in range(1, len(parts) + 1):
                    self.module_imports.add(".".join(parts[:i]))
                root = parts[0]
                if not self._root_already_plain_imported(scope, root, tc):
                    self._bind(scope, root, _IMPORT,
                              {"kind": "module", "dots": "", "remainder": root,
                               "original_name": None, "type_checking": tc})

    @staticmethod
    def _root_already_plain_imported(scope: _Scope, root: str, tc: bool) -> bool:
        """True when `scope` already binds `root` through exactly one
        prior unaliased plain import -- the one case a repeated
        `import <root>.<anything>` must coalesce into rather than add a
        competing binding. A TYPE_CHECKING-only import and a runtime one
        coalesce with each other, since at runtime they name one object."""
        existing = scope.bindings.get(root)
        if not existing or len(existing) != 1:
            return False
        form, detail = existing[0]
        if not (form == _IMPORT and detail["kind"] == "module"
                and detail["remainder"] == root):
            return False
        # A runtime import and a TYPE_CHECKING-only import of the same root
        # bind ONE name to ONE object at runtime -- `import numpy` beside
        # `if TYPE_CHECKING: import numpy.typing` is one binding, not two
        # competing ones, and reading it as two refuses every numpy.*()
        # call in the file while publishing a count that says the file
        # binds the name twice. They coalesce; the surviving binding is a
        # runtime one as soon as any of them is, whichever came first.
        if not tc:
            detail["type_checking"] = False
        return True

    def _walk_import_from(self, node: ast.ImportFrom, scope: _Scope,
                          tc: bool) -> None:
        """`from <dots><module> import name [as bound]`: a star import
        binds nothing (recorded separately in star_imports); every other
        clause binds `bound` (or `name`) to an "import" event carrying the
        (dots, remainder, original name) triple _resolve_python_import
        already expects."""
        dots = "." * (node.level or 0)
        remainder = node.module or ""
        for alias in node.names:
            if alias.name == "*":
                self.star_imports.append((dots, remainder))
                continue
            bound = alias.asname or alias.name
            if alias.name == "TYPE_CHECKING":
                # the name this file will write its own guards with
                self.type_checking_names.add(bound)
            self._bind(scope, bound, _IMPORT,
                      {"kind": "from", "dots": dots, "remainder": remainder,
                       "original_name": alias.name, "type_checking": tc})

    # ---- expression-level walk -----------------------------------------

    def walk(self, node, scope: _Scope, enclosing: str, tc: bool) -> None:
        """Visits one expression subtree: Call/Lambda/comprehension/
        walrus each get scope-aware handling (a Call is recorded and its
        own children still walked in the CALLER's scope; the other three
        open a fresh scope for part of their own children); everything
        else recurses generically into its children, unchanged."""
        if node is None:
            return
        if isinstance(node, ast.Call):
            self._record_call(node, scope, enclosing)
            self.walk(node.func, scope, enclosing, tc)
            for a in node.args:
                self.walk(a, scope, enclosing, tc)
            for kw in node.keywords:
                self.walk(kw.value, scope, enclosing, tc)
            return
        if isinstance(node, ast.Lambda):
            args = node.args
            for d in (*args.defaults, *args.kw_defaults):
                if d is not None:
                    self.walk(d, scope, enclosing, tc)
            lam_scope = _Scope("lambda", scope)
            all_args = (*args.posonlyargs, *args.args, *args.kwonlyargs)
            for a in all_args:
                lam_scope.add(a.arg, _OTHER, dict(_NO_BIND))
            if args.vararg is not None:
                lam_scope.add(args.vararg.arg, _OTHER, dict(_NO_BIND))
            if args.kwarg is not None:
                lam_scope.add(args.kwarg.arg, _OTHER, dict(_NO_BIND))
            self.walk(node.body, lam_scope, enclosing, tc)
            return
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp,
                             ast.GeneratorExp)):
            comp_scope = _Scope("comprehension", scope)
            for i, gen in enumerate(node.generators):
                # only the OUTERMOST iterable evaluates in the enclosing
                # scope; every other clause is the comprehension's own
                iter_scope = scope if i == 0 else comp_scope
                self.walk(gen.iter, iter_scope, enclosing, tc)
                self._bind_target(gen.target, comp_scope, enclosing, tc)
                for cond in gen.ifs:
                    self.walk(cond, comp_scope, enclosing, tc)
            if isinstance(node, ast.DictComp):
                self.walk(node.key, comp_scope, enclosing, tc)
                self.walk(node.value, comp_scope, enclosing, tc)
            else:
                self.walk(node.elt, comp_scope, enclosing, tc)
            return
        if isinstance(node, ast.NamedExpr):
            self.walk(node.value, scope, enclosing, tc)
            if isinstance(node.target, ast.Name):
                self._bind_walrus(scope, node.target.id)
            return
        # A node that opens no scope of its own descends on an explicit
        # stack, so an expression nested as deeply as Python allows (a long
        # operator chain) costs stack entries, never interpreter frames.
        pending = list(ast.iter_child_nodes(node))
        while pending:
            child = pending.pop()
            if isinstance(child, (ast.Call, ast.Lambda, ast.ListComp,
                                  ast.SetComp, ast.DictComp,
                                  ast.GeneratorExp, ast.NamedExpr)):
                self.walk(child, scope, enclosing, tc)
                continue
            pending.extend(ast.iter_child_nodes(child))


def _resolve(scope: _Scope, name: str):
    """Walks the scope chain from `scope` (the call site's own immediate
    scope) outward, skipping a class scope unless it is `scope` itself --
    real Python semantics: a nested function or comprehension never sees
    its enclosing class body's own namespace, but a site sitting directly
    in a class body does. Returns (kind, detail): "import" (exactly one
    import binding and no other kind -- detail is {"dots","remainder",
    "original_name"}), "type_checking_only" (the same, but that one
    import's own statement sits under `if TYPE_CHECKING:`, same detail
    shape), "shadowed" (one or more NON-import bindings and no import in
    that scope, while an outer scope binds the name by an import the
    nearer binding hides), "local" (the same, with no outer import: a
    local callable or object) -- for both, detail is the FIRST such
    binding's own {"is_def","is_method"};
    several same-kind rebinds of one name -- an assignment followed by
    its own augmented assignment or a `del` -- are one coherent,
    unambiguous outcome, never a multi-way collision), "ambiguous" (two
    or more import bindings, or an import contested by at least one
    non-import binding, in the first scope that binds the name at all --
    which one is "the" binding is genuinely undecidable, so refused
    rather than guessed; detail is None), or "unbound" (no scope binds it
    at all -- detail is None)."""
    # a declaration in the call's own scope says where the name lives
    if name in scope.globals_:
        while scope.parent is not None:
            scope = scope.parent
    elif name in scope.nonlocals_:
        scope = _nonlocal_scope(scope.parent, name) or scope
    node = scope
    innermost = True
    while node is not None:
        if node.kind == "class" and not innermost:
            node = node.parent
            continue
        innermost = False
        bindings = node.bindings.get(name)
        if bindings:
            imports = [d for form, d in bindings if form == _IMPORT]
            others = [d for form, d in bindings if form == _OTHER]
            if len(imports) >= 2 or (imports and others):
                return "ambiguous", None, node
            if imports:
                detail = imports[0]
                if detail.get("type_checking"):
                    return "type_checking_only", detail, node
                return "import", detail, node
            # a non-import binding wins; it shadows an import only when an
            # outer scope binds the same name by one, else it is a local
            return ("shadowed" if _outer_import(node.parent, name)
                    else "local"), others[0], node
        node = node.parent
    return "unbound", None, None


def _outer_import(scope, name: str) -> bool:
    """Whether any scope from `scope` outward, class scopes skipped, binds
    `name` by an import -- the binding a nearer non-import one hides."""
    node = scope
    while node is not None:
        if node.kind != "class" and any(
                form == _IMPORT for form, _ in node.bindings.get(name, ())):
            return True
        node = node.parent
    return False


def extract_py_file_facts(raw: str, min_name_len: int) -> PyFileFacts:
    """`min_name_len` is passed in, never duplicated as a local constant --
    edges.MIN_CALL_NAME_LEN (defined in edges.py) is the single source of
    truth for the "names shorter than 4 characters are excluded" rule; this
    pass must stay in lockstep with that definition."""
    facts = PyFileFacts()
    try:
        tree = ast.parse(raw)
    except RecursionError:
        # the source nests deeper than the parser itself can follow
        return PyFileFacts(parse_error=True, scope_too_deep=True)
    except Exception:
        # ast.parse is documented to raise SyntaxError/ValueError/
        # TypeError-ish on bad input; caught broadly here on purpose --
        # this pass runs over an entire, possibly-hostile, possibly non-
        # Python-3 corpus (a Python 2 file, a template with embedded {{}},
        # a truncated read), and one unparseable file must degrade to
        # "no python facts for this file", never abort the scan.
        facts.parse_error = True
        return facts

    try:
        # Module-level defs: BOTH the definer-pool entry and module_names. Only
        # `tree.body`'s direct children qualify -- a def nested inside a
        # function or an `if` block does not bind a name at module scope.
        for node in tree.body:
            if isinstance(node, _DEF_TYPES) and len(node.name) >= min_name_len:
                facts.definer_names.add(node.name)
            if isinstance(node, (*_DEF_TYPES, ast.ClassDef)):
                facts.module_names.add(node.name)

        # One walk covers everything else: class
        # methods (definer pool only), `from X import ...` bindings (the
        # flat, scope-blind import_bindings field), bare-Name call sites
        # (the flat call_sites field), and requests/httpx literal-path sites.
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                for item in node.body:
                    if isinstance(item, _DEF_TYPES) and len(item.name) >= min_name_len:
                        facts.definer_names.add(item.name)
            elif isinstance(node, ast.ImportFrom):
                dots = "." * (node.level or 0)
                remainder = node.module or ""
                for alias in node.names:
                    if alias.name == "*":
                        continue
                    bound_name = alias.asname or alias.name
                    facts.import_bindings[bound_name] = (dots, remainder, alias.name)
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                name = node.func.id
                if len(name) >= min_name_len:
                    facts.call_sites.append((name, node.lineno))
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                # requests.<verb>(...) / httpx.<verb>(...) -- the Python half of
                # net/fetch-route extraction. Matched on the literal
                # receiver TEXT ("requests"/"httpx"), never through a
                # binding -- a plain `import requests` binds only the module
                # name, so the receiver name is read directly off the AST
                # node.
                recv = node.func.value
                if (node.func.attr in _HTTP_METHOD_NAMES
                        and isinstance(recv, ast.Name)
                        and recv.id in _HTTP_MODULE_NAMES):
                    path_node = node.args[0] if node.args else None
                    if path_node is None:
                        for kw in node.keywords:
                            if kw.arg == "url":
                                path_node = kw.value
                                break
                    path = _literal_str(path_node) if path_node is not None else None
                    if path is None:
                        facts.request_sites_refused += 1
                    else:
                        facts.request_sites.append({
                            "path": path, "line": node.lineno,
                            "method_hint": node.func.attr,
                            "is_external": _is_external_url(path)})

        # The scope-aware pass: one recursive walk builds the full scope tree
        # and records every bare-Name / clean-attribute-chain call site
        # against its own lexical scope; resolution runs only once the tree
        # is complete (flow-insensitive -- see _ScopeBuilder's own docstring).
        builder = _ScopeBuilder(min_name_len)
        builder.walk_body(tree.body, builder.module, "<module>", False)
        builder.settle_nonlocals()
        facts.module_imports = builder.module_imports
        facts.star_imports = builder.star_imports
        facts.module_scope_bindings = {
            name: len(events) for name, events in builder.module.bindings.items()}
        # Names the module scope binds BY A DEFINITION -- a def, an async
        # def or a class -- wherever that definition is written, including
        # inside an if, a try, a with or a loop. module_names above holds
        # only the definitions written as direct children of the module
        # body, which is what this lane resolves a call to; this wider set
        # exists so a refusal can say WHICH of the two it is, instead of
        # telling a reader the file merely re-exports a name it defines.
        facts.module_def_names = {
            name for name, events in builder.module.bindings.items()
            if any(detail and detail.get("is_def")
                   for _form, detail in events)}
        # How many of each name's module-scope bindings are DEFINITIONS.
        # Compared against the total above, this separates a file that
        # defines a name twice -- where whichever definition wins, the
        # function still lives in that file -- from one that defines it and
        # also binds it by an import or a value, where the object a caller
        # reaches may come from somewhere else entirely.
        facts.module_def_binding_counts = {
            name: sum(1 for _form, detail in events
                      if detail and detail.get("is_def"))
            for name, events in builder.module.bindings.items()}
        facts.module_scope_imports = {
            name: [detail for form, detail in events if form == _IMPORT]
            for name, events in builder.module.bindings.items()
            if any(form == _IMPORT for form, _ in events)}

        own_calls: dict = {}
        for name, line, scope, enclosing in builder.bare_sites:
            kind, detail, winner = _resolve(scope, name)
            public_detail = (
                {"dots": detail["dots"], "remainder": detail["remainder"],
                 "original_name": detail["original_name"]}
                if kind in ("import", "type_checking_only") else None)
            facts.resolved_call_sites.append(
                {"name": name, "line": line, "resolution": kind,
                 "detail": public_detail})
            # a same-file call counts only where the module scope binds the
            # name once, by a definition: a nested def of the same name is
            # another function, and a name the file also rebinds names no
            # one definition. The module scope has no outer scope to hide
            # an import in, so its winner is always "local".
            if (kind == "local" and detail is not None
                    and detail.get("is_def") and not detail.get("is_method")
                    and winner is builder.module):
                if len(builder.module.bindings.get(name, ())) == 1:
                    bucket = own_calls.setdefault(name, {})
                    bucket[enclosing] = bucket.get(enclosing, 0) + 1
                else:
                    # The file defines this name at module level AND binds
                    # it again -- a redefinition, or a later reassignment
                    # over the def. No single definition answers the call,
                    # so it is not recorded; it is counted instead, because
                    # the artifact tells a machine consumer that this
                    # language's same-file counts are complete, and an
                    # uncounted drop would make that claim false.
                    #
                    # THIS LANE IS STRICTER THAN THE CROSS-FILE ONE, and
                    # the difference is the granularity of the answer, not
                    # an inconsistency: here a call is attributed to ONE
                    # definition, and two definitions of a name make that
                    # attribution ambiguous. The cross-file lane answers at
                    # FILE level, where a name defined twice in one file is
                    # still answered truthfully by naming that file, so it
                    # refuses only when a NON-definition binding could put
                    # the object somewhere else.
                    facts.own_call_name_rebound += 1
        facts.own_calls = own_calls

        for root, segments, attr, line, scope in builder.attr_sites:
            kind, detail, _winner = _resolve(scope, root)
            public_detail = (
                {"dots": detail["dots"], "remainder": detail["remainder"],
                 "original_name": detail["original_name"],
                 "kind": detail["kind"]}
                if kind in ("import", "type_checking_only") else None)
            facts.attribute_call_sites.append(
                {"root": root, "segments": segments, "attr": attr, "line": line,
                 "resolution": kind, "detail": public_detail})

    except RecursionError:
        # a legal file nested deeper than this walk can follow:
        # reported, never a scan that ends mid-corpus
        return PyFileFacts(parse_error=True, scope_too_deep=True)

    return facts
