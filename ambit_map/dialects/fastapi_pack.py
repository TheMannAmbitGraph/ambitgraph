"""ambit_map/dialects/fastapi_pack.py -- the FastAPI dialect pack. Reads
@obj.get/post/put/delete/patch(...) verb decorators from Python source
text handed to it (read-only). No file I/O, no platform code.
"""
import re

from . import contract
from .. import registry as reg

NAME = "fastapi_pack"
VERSION = "2"

BLIND = (reg.FASTAPI_BLIND_PREFIX, reg.FASTAPI_BLIND_APIROUTE, reg.FASTAPI_BLIND_MOUNT)

# ONE NOTE FOR EVERY `re.compile(...)` CONSTANT BELOW: each builds its pattern once at import and
# decides nothing at run time; group(1) is always the identifier and group(2), where there is one,
# the verb. Two of the three -- DECO_RE here and ROUTER_DECL_RE further down -- carry re.M and
# anchor to a LINE START, because a decorator's `@` and a declaration's assignment are both
# statement-initial: an `@` inside an expression is not a decorator. MOUNT_RE is deliberately NOT
# anchored, because an include_router call is reached through an attribute and may sit anywhere in
# an expression.
#
# The verb decorators: group(1) the receiver object, group(2) the HTTP verb.
DECO_RE = re.compile(
    r'^[ \t]*@([A-Za-z_][A-Za-z0-9_]*)\.(get|post|put|delete|patch)\s*\(', re.M)

# Route/mount facts: `<app>.include_router(<router>, prefix='/literal')`.
# No receiver-binding discipline exists in this pack (DECO_RE never checks
# one either) -- the receiver is unconstrained, matching that same posture.
MOUNT_RE = re.compile(r'\.\s*include_router\s*\(')
_PREFIX_KWARG = "prefix"

# A plain module-level `router = APIRouter()` -- the near-universal
# FastAPI idiom -- is never a function/class the engine's own symbol table
# names, so _resolve_mount_target could never resolve it, and such a mount
# would draw nothing on realistic input. This regex reads
# the SAME literal-constructor-call shape supabase_pack's CREATE_PY_RE
# already reads for create_client(...): an optional type annotation
# tolerated, an optional module-qualifying prefix (`fastapi.APIRouter()`)
# tolerated, indentation tolerated (module level OR inside a function/
# class body -- never guessed either way, just read).
ROUTER_DECL_RE = re.compile(
    r'^[ \t]*([A-Za-z_]\w*)\s*(?::[^=\n]+)?=\s*(?:\w+\.)?APIRouter\s*\(', re.M)


def detect(probe):
    """Return whether the scanned project declares fastapi as a dependency.

    @param probe: the read-only project probe (Probe)
    @return: True when `fastapi` is an exact dependency name (bool)
    """
    # set membership over the dependency NAMES read from requirements.txt and pyproject.toml, never a
    # substring test, so a package merely named like fastapi cannot satisfy it
    return "fastapi" in contract.probe_py_deps(probe)


def extract(files, model):
    """Return every route, mount, router declaration and unreadable site this pack can see.
    Logic: per admitted Python file, runs three scans over the blanked text -- router
    declarations, verb decorators, then include_router calls -- and reads a mount's
    target identity through that file's own import bindings.

    @param files: an iterable of (uid, source_text) pairs, CONSUMED ONCE -- the production caller
                  passes a generator, so a second pass over it would iterate nothing (iterable)
    @param model: the join spine, read only for `model.units` membership (MapModel)
    @return: one DialectFacts record with routes, mounts, router declarations and unknown sites,
             each sorted (DialectFacts)
    """
    # a RouterDecl is emitted so a mount in ANOTHER file has something to resolve against. Not every
    # include_router call yields a Mount: a computed router expression, and a literal prefix that is
    # not a path, each yield no fact and no per-site disclosure, because BLIND already says so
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
        # (`include_router(auth_router, ...)`, where `auth_router` is a
        # local alias for `router` imported from `.auth`) to its TARGET
        # IDENTITY; module_imports resolves an ATTRIBUTE-FORM mount's own
        # head (`include_router(mod.router, ...)`).
        name_imports, module_imports = contract.py_import_maps(blanked)
        for m in ROUTER_DECL_RE.finditer(blanked):
            router_decls.append(contract.RouterDecl(
                name=m.group(1), uid=uid, line=contract.line_of(blanked, m.start())))

        for m in DECO_RE.finditer(blanked):
            obj, verb = m.group(1), m.group(2)   # DECO_RE's two groups: the decorated receiver, then the verb
            via = "{0}.{1}".format(obj, verb)
            method = verb.upper()
            line = contract.line_of(blanked, m.start())
            open_idx = m.end() - 1
            args = contract.call_args(blanked, open_idx)
            if args is None:
                unknown.append(contract.UnknownSite(uid=uid, line=line, why=reg.DIALECT_UNKNOWN_CALL))
                continue
            path = contract.literal_string_arg(args)
            if path is None:
                unknown.append(contract.UnknownSite(uid=uid, line=line, why=reg.DIALECT_UNKNOWN_ROUTE_PATH))
                continue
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
            router_name = contract.bare_identifier(parts[0])   # parts[0] is the FIRST argument: the router being mounted
            # ONE NOTE FOR EVERY `module_spec, declared_name = ...` BELOW, including the two inside
            # the branches: the pair is the mounted router's TARGET IDENTITY -- which module it was
            # declared in, and the name it was declared under there. Both stay "" when this file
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
                # Handle `include_router(mod.router, ...)`
                # -- the DOMINANT FastAPI form (a router imported from
                # another file) -- is a dotted attribute, not a bare name;
                # its own trailing identifier IS the router's bound name,
                # the same name a RouterDecl fact in that other file
                # carries.
                router_name = contract.attribute_tail(parts[0])
                if router_name is None:
                    continue  # a computed router expression -- no fact,
                              # no disclosure, FASTAPI_BLIND_MOUNT already
                              # says so
                # The attribute's own HEAD resolves through this
                # file's own `import <module_spec> [as head]` or `from
                # <module_spec> import head` -- the common
                # shape (`from .routers import (ledgers, ...)` then
                # `ledgers.router`). declared_name is the attribute's
                # tail either way.
                head = contract.attribute_head(parts[0])
                mod = contract.attribute_head_module_spec(head, module_imports, name_imports)
                if mod is not None:
                    module_spec, declared_name = mod, router_name
            # `found` and `raw` are separate answers on purpose: ABSENT (found False) means a mount
            # at the application root, while PRESENT-but-unreadable (found True, raw not a literal)
            # is a genuine miss. Collapsing them into one falsy value would report a real root mount
            # as an unknown, or an unreadable prefix as a root mount.
            found, raw = contract.kwarg_text(parts, _PREFIX_KWARG)
            if not found:
                # NO prefix= at all -- a REAL mount at the
                # application root (FastAPI's own default), not "nothing
                # to say" -- this is the common shape
                # (`app.include_router(ledgers.router)`, no prefix=
                # anywhere), and it is recorded as a root mount.
                mounts.append(contract.Mount(prefix="", router_name=router_name, uid=uid, line=line,
                                              module_spec=module_spec, declared_name=declared_name,
                                              root=True))
                continue
            prefix = contract.literal_string_arg(raw)
            if prefix is None:
                unknown.append(contract.UnknownSite(uid=uid, line=line, why=reg.DIALECT_UNKNOWN_MOUNT_PREFIX))
                continue
            if not prefix.startswith("/"):
                continue  # an empty or non-slash literal prefix (prefix="" is
                          # legal FastAPI for "mount at the app root", but this
                          # pack does not speak that as a mount today) -- no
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


# A full-stack FastAPI project layout keeps its app at "backend/app/main.py",
# so it is included as a known entry-point path.
ENTRY_POINTS = (
    ("main.py", ""), ("app/main.py", ""), ("backend/app/main.py", ""),
)

PACK = contract.DialectPack(name=NAME, version=VERSION, detect=detect, extract=extract,
                             entry_points=ENTRY_POINTS)
