"""ambit_map/dialects/flask_pack.py -- the Flask dialect pack. Reads
@obj.route(...) decorators from Python source text handed to it (read-
only). No file I/O, no platform code.
"""
import re

from . import contract
from .. import registry as reg

NAME = "flask_pack"
VERSION = "2"

BLIND = (reg.FLASK_BLIND_PREFIX, reg.FLASK_BLIND_ADDURL, reg.FLASK_BLIND_MOUNT)

# ONE NOTE FOR EVERY `re.compile(...)` CONSTANT BELOW: each builds its pattern once at import and
# decides nothing at run time. DECO_RE and ROUTER_DECL_RE carry re.M and anchor to a LINE START,
# because a decorator's `@` and a declaration's assignment are both statement-initial; METHODS_RE
# and MOUNT_RE are deliberately unanchored, because a keyword argument and an attribute call both
# sit inside an expression.
#
# The route decorator: group(1) is the receiver, an app or a blueprint.
DECO_RE = re.compile(r'^[ \t]*@([A-Za-z_][A-Za-z0-9_]*)\.route\s*\(', re.M)
# A methods= keyword's VALUE TEXT, group(1): a bracketed list, a parenthesised tuple, or anything
# else up to the next comma or close paren. The third alternative matches deliberately, so that a
# non-literal value is SEEN and reported as unreadable rather than silently missed.
METHODS_RE = re.compile(r'\bmethods\s*=\s*(\[[^\]]*\]|\([^)]*\)|[^,)\s][^,)]*)')

# Route/mount facts: `<app>.register_blueprint(<bp>, url_prefix='/literal')`.
MOUNT_RE = re.compile(r'\.\s*register_blueprint\s*\(')
_URL_PREFIX_KWARG = "url_prefix"

# Match plain module-level Blueprint declarations, which otherwise draw
# nothing on realistic input: a `bp = Blueprint(__name__, __name__)` -- the
# near-universal Flask idiom -- is never a function/class the engine's own
# symbol table names, so _resolve_mount_target could never resolve it. Same
# shape as fastapi_pack's own ROUTER_DECL_RE.
ROUTER_DECL_RE = re.compile(
    r'^[ \t]*([A-Za-z_]\w*)\s*(?::[^=\n]+)?=\s*(?:\w+\.)?Blueprint\s*\(', re.M)


def detect(probe):
    """Return whether the scanned project declares flask as a dependency.

    @param probe: the read-only project probe (Probe)
    @return: True when `flask` is an exact dependency name (bool)
    """
    # set membership over the dependency NAMES read from requirements.txt and pyproject.toml, never a
    # substring test, so a package merely named like flask cannot satisfy it
    return "flask" in contract.probe_py_deps(probe)


def _methods_for(rest):
    """Return the HTTP methods a route decorator declares.
    Logic: finds a methods= keyword, requires its value to be a bracketed or parenthesised
    literal that nothing extends, then upper-cases and de-duplicates it; with no
    methods= at all, Flask's own default of GET applies.

    @param rest: ONLY the argument text AFTER the route's own path literal -- never the full
                 argument text, so a "methods="-shaped substring inside the path string cannot be
                 misread as a keyword, and a real keyword cannot be missed because the path
                 contained a bracket (str)
    @return: the methods in sorted order, or None meaning "present but not a literal list of
             literal strings", on which the caller records an UnknownSite and emits no
             Route (tuple of str | None)
    """
    m = METHODS_RE.search(rest)
    if m is None:
        return ("GET",)
    val = m.group(1)
    if not (val.startswith("[") or val.startswith("(")):
        return None
    tail = rest[m.end():].lstrip()      # whatever FOLLOWS the matched value, to prove nothing extends it
    if tail and not tail.startswith(","):
        return None  # e.g. methods=["GET"] + EXTRA, or a ternary -- not a literal list
    lst = contract.literal_string_list(val)
    if lst is None:
        return None
    # upper-cased, de-duplicated and sorted, so ["get", "GET", "post"] yields ("GET", "POST") -- one
    # Route per distinct method, in an order that does not depend on how the list was written
    methods = tuple(sorted({x.upper() for x in lst}))
    return methods if methods else ("GET",)


def extract(files, model):
    """Return every route, mount, blueprint declaration and unreadable site this pack can see.
    Logic: per admitted Python file, runs three scans over the blanked text -- blueprint
    declarations, route decorators, then register_blueprint calls -- and reads a mount's
    target identity through that file's own import bindings.

    @param files: an iterable of (uid, source_text) pairs, CONSUMED ONCE -- the production caller
                  passes a generator, so a second pass over it would iterate nothing (iterable)
    @param model: the join spine, read only for `model.units` membership (MapModel)
    @return: one DialectFacts record with routes, mounts, blueprint declarations and unknown sites,
             each sorted (DialectFacts)
    """
    # one decorator can yield SEVERAL Routes, one per method in its methods= list -- the only place
    # this pack's output is not one fact per site
    routes = []
    unknown = []
    mounts = []
    router_decls = []
    for uid, text in files:                 # one (uid, text) pair per scanned file, in the caller's order
        if not uid.endswith(".py"):
            continue
        if uid not in model.units:
            continue
        blanked = contract.blank_py_noncode(text)
        # This file's own literal import statements, read once per
        # file -- name_imports resolves a BARE mount identifier
        # (`register_blueprint(auth_bp, ...)`, where `auth_bp` is a local
        # alias for `bp` imported from `.auth`) to its TARGET IDENTITY;
        # module_imports resolves an ATTRIBUTE-FORM mount's own head
        # (`register_blueprint(mod.attr_bp, ...)`).
        name_imports, module_imports = contract.py_import_maps(blanked)
        for m in ROUTER_DECL_RE.finditer(blanked):
            router_decls.append(contract.RouterDecl(
                name=m.group(1), uid=uid, line=contract.line_of(blanked, m.start())))

        for m in DECO_RE.finditer(blanked):
            via = "{0}.route".format(m.group(1))
            line = contract.line_of(blanked, m.start())
            open_idx = m.end() - 1
            args = contract.call_args(blanked, open_idx)
            if args is None:
                unknown.append(contract.UnknownSite(uid=uid, line=line, why=reg.DIALECT_UNKNOWN_CALL))
                continue
            # the path literal, and SEPARATELY the argument text after it -- _methods_for reads only
            # `rest`, so a "methods="-shaped substring inside the path itself cannot be misread
            path, rest = contract.literal_string_arg_and_rest(args)
            if path is None:
                unknown.append(contract.UnknownSite(uid=uid, line=line, why=reg.DIALECT_UNKNOWN_ROUTE_PATH))
                continue
            methods = _methods_for(rest)
            if methods is None:
                unknown.append(contract.UnknownSite(uid=uid, line=line, why=reg.DIALECT_UNKNOWN_ROUTE_METHODS,
                                                      path=path))
                continue
            for method in methods:
                routes.append(contract.Route(method=method, path=path, uid=uid, line=line, via=via))

        for m in MOUNT_RE.finditer(blanked):
            line = contract.line_of(blanked, m.start())
            open_idx = m.end() - 1
            args = contract.call_args(blanked, open_idx)
            if args is None:
                unknown.append(contract.UnknownSite(uid=uid, line=line, why=reg.DIALECT_UNKNOWN_CALL))
                continue
            parts = contract.split_top_level_args(args)
            if not parts:
                continue
            router_name = contract.bare_identifier(parts[0])   # parts[0] is the FIRST argument: the blueprint being registered
            # ONE NOTE FOR EVERY `module_spec, declared_name = ...` BELOW, including the two inside
            # the branches: the pair is the registered blueprint's TARGET IDENTITY -- which module it
            # was declared in, and the name it was declared under there. Both stay "" when this file
            # cannot resolve it, which is a same-file declaration or an expression, never a guess.
            module_spec, declared_name = "", ""
            if router_name is not None:
                # A bare mount identifier resolves through THIS
                # file's own `from <module_spec> import <declared_name>
                # [as router_name]` binding, when one exists -- the exact
                # TARGET IDENTITY, never the local alias by name-
                # coincidence. No binding found -- same-file declaration
                # -- stays "" (the renderer's legacy resolution applies).
                binding = name_imports.get(router_name)
                if binding is not None:
                    module_spec, declared_name = binding
            else:
                # `register_blueprint(mod.bp, ...)`
                # -- a blueprint imported from another file -- is a dotted
                # attribute, not a bare name; its own trailing identifier
                # IS the blueprint's bound name.
                router_name = contract.attribute_tail(parts[0])
                if router_name is None:
                    continue  # a computed blueprint expression -- no
                              # fact, no disclosure, FLASK_BLIND_MOUNT
                              # already says so
                # The attribute's own HEAD resolves through this
                # file's own `import <module_spec> [as head]` or `from
                # <module_spec> import head` -- declared_name is the
                # attribute's tail either way.
                head = contract.attribute_head(parts[0])
                mod = contract.attribute_head_module_spec(head, module_imports, name_imports)
                if mod is not None:
                    module_spec, declared_name = mod, router_name
            # `found` and `raw` are separate answers on purpose: ABSENT (found False) means a mount
            # at the application root, while PRESENT-but-unreadable (found True, raw not a literal)
            # is a genuine miss. Collapsing them into one falsy value would report a real root mount
            # as an unknown, or an unreadable prefix as a root mount.
            found, raw = contract.kwarg_text(parts, _URL_PREFIX_KWARG)
            if not found:
                # NO url_prefix= at all -- a REAL mount at the
                # application root (Flask's own default), not "nothing to
                # say" -- never a blank prefix guessed at.
                mounts.append(contract.Mount(prefix="", router_name=router_name, uid=uid, line=line,
                                              module_spec=module_spec, declared_name=declared_name,
                                              root=True))
                continue
            prefix = contract.literal_string_arg(raw)
            if prefix is None:
                unknown.append(contract.UnknownSite(uid=uid, line=line, why=reg.DIALECT_UNKNOWN_MOUNT_PREFIX))
                continue
            if not prefix.startswith("/"):
                continue  # an empty or non-slash literal url_prefix -- no
                          # fact, no disclosure, matching express's own
                          # startswith("/") posture for a mount prefix.
            mounts.append(contract.Mount(prefix=prefix, router_name=router_name, uid=uid, line=line,
                                          module_spec=module_spec, declared_name=declared_name))

    return contract.DialectFacts(
        pack=NAME, version=VERSION,
        routes=contract.sort_routes(routes),
        mounts=contract.sort_mounts(mounts),
        router_decls=contract.sort_router_decls(router_decls),
        unknown_sites=contract.sort_unknown(unknown),
        blind=BLIND,
    )


# The `create_app` requirement on the third glob
# is load-bearing -- in the flask corpus repo it selects
# examples/tutorial/flaskr/__init__.py and examples/celery/src/task_app/
# __init__.py (both declare create_app) and correctly REJECTS
# src/flask/__init__.py, which declares none.
ENTRY_POINTS = (
    ("app.py", ""), ("wsgi.py", ""),
    ("*/__init__.py", "create_app"), ("src/*/app.py", ""),
)

PACK = contract.DialectPack(name=NAME, version=VERSION, detect=detect, extract=extract,
                             entry_points=ENTRY_POINTS)
