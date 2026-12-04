"""Safe-merge executor: one ratified duplicate cluster, consolidated
under the four-step safety sequence. The sequence is the product:

  1. characterization tests PIN today's behavior (recorded from the actual
     copies — the LLM only ever proposes input samples, never expectations)
  2. the tests must be GREEN on the current code
  3. the copies are consolidated into ONE shared unit (deterministic:
     only byte-identical bodies modulo the function name; anything drifted is
     REFUSED with the reason — no silent guessing)
  4. the SAME tests must be green on the shared unit — proof of equivalence,
     not hope — and the change ships as a reviewable patch awaiting approval.

Characterization runs WITHOUT importing the module a copy sits in: the
recorder in this process, and then each test under pytest in the working
copy, extracts the unit's source from its file and executes just that def or
class; after consolidation the loader resolves the site's import line to the
shared module — statically modeling the runtime lookup. That keeps the proof
runnable in any environment. The executed code is not isolated: Python's
builtins are the real ones and an import written inside the unit is a real
import (the async and class lanes give stand-ins only to the parameters and
the outside names the code reads), so every step that executes it requires
--execute. Before that, step 0 of a plain-function cluster asks the LLM for
input samples through a workflow script that carries the shared code: the
function, with every import line and module-level assignment it reads.

REFUSAL CLASSES — the honest limit list. A merge also refuses for reasons
that are not about the copies themselves: a stale map, a cluster not
ratified (the literal path accepts --demo instead; --parameterized never
does), a parameterization proposal not ratified, a same-site scan
artifact, a member outside the working copy, or a step that runs the
repository's code without --execute (the one exception is a
--jsp-compile-gate command you name, which runs in the working copy
without --execute). The list below is the limits on the copies, in plain
words; QUICKSTART.md carries the same list for the person who never opens
this file. Each class below is a refusal the engine enforces:

  * drifted copies — bodies differ by more than their own names; only
    byte-identical bodies are consolidated
  * renamed copies — identical after a systematic rename of parameters,
    locals or referenced free names; measured and REPORTED, never merged
    on that proof alone (copies of an undecorated async def, all in one
    directory, that differ in a few free names can go through
    `ambit merge --parameterized`, which applies its proposal only after a
    human has ratified it)
  * mixed shapes — a class at one site, a function at another
  * anchors that are not top-level — nested defs, closures, prose anchors
  * ambiguous anchors — one name bound twice in one file, nothing resolving
    which is meant (the recorded line is a hint, never trusted as truth)
  * files this Python cannot read — newer syntax than the running
    interpreter, or a file that is not valid UTF-8
  * free names that are not portable — a name the body reads is bound
    differently at each site (four identical texts, four behaviors)
  * class-level state that is not provably immutable — an allowlist, not a
    blocklist: constants, tuples of them, and +/-/~/not over them
  * class bodies that write into an object the class does not own — a
    per-site write would become one shared write after the hoist
  * mutable parameter defaults — evaluated once at def time and stored on
    the function object, so a hoist shares one default across every site
  * cross-package hoists that could close an import cycle — the shared unit
    importing back into a member package while members import it
  * import paths that are not valid Python — copies spanning a directory
    whose name is not an identifier
  * class bodies the stub run cannot characterize — for/while/with/try or
    bare-call statements, and nested classes
  * decorators and annotations evaluated at def time — characterization runs
    the unit alone, so a name only the site module defines cannot resolve
  * copies that do not behave the same — the pinned run disagrees across
    sites; the sequence stops there, which is the sequence working
"""
import ast
import asyncio
import builtins
import difflib
import inspect
import io
import keyword
import re
from pathlib import Path

from .explain import count_word     # ambitgraph/explain.py: the package's one word chooser
from .html_safe import esc, page_opening


class UnparseableSource(Exception):
    """extract_def raises this when the FILE cannot be parsed under this
    interpreter — a distinct signal from returning
    None ("no such module-level def"). ast.parse failing means the source
    uses syntax this Python doesn't support (e.g. a newer PEP the scanned
    repo's own interpreter accepts), not that the function is missing or
    non-module-level. Conflating the two would be a false diagnosis: every
    caller would report "is not a module-level function def" for a file that
    never got far enough to say anything about the def at all."""


class AmbiguousAnchor(Exception):
    """extract_def raises this when NAME resolves to more than one
    module-level def in the same file — e.g. a
    version-gated `if TYPE_CHECKING: def f(): ... / def f(): ...`. The
    recorded `line` is a HINT ONLY, never trusted as truth — it is often
    wrong — so it is consulted
    solely to pick the candidate it falls INSIDE; when it doesn't resolve
    to exactly one candidate, this is raised naming every candidate's span
    so the caller can refuse in plain words instead of guessing which
    def is the real anchor."""


def _parse_or_raise(text: str) -> ast.Module:
    try:
        return ast.parse(text)
    except SyntaxError as e:
        raise UnparseableSource(str(e)) from e


def _find_named_node(body: list, name: str, kinds: tuple,
                      hint_line: int | None, noun: str):
    """The single node in BODY (a module's or a class's statement list)
    whose (isinstance, .name) matches; `hint_line` disambiguates when NAME
    binds more than one node here (the candidate whose span it falls
    inside), and this RAISES AmbiguousAnchor — never silently the first
    match — when it still can't. Returns None when NAME binds nothing here
    at all (that is not ambiguity, it is absence). Shared by extract_def,
    extract_class, extract_unit and extract_method so the SAME
    verify-or-refuse discipline
    covers every anchor kind the harvest scan now resolves, not just
    top-level functions."""
    matches = [node for node in body
               if isinstance(node, kinds) and node.name == name]
    if not matches:
        return None
    if len(matches) == 1:
        return matches[0]
    # The containment test uses the DECORATOR-
    # inclusive span, one consistent convention with `_node_span` (which
    # anchors a def at its first `@decorator` line) and with resolve_line
    # (which reports `block["start"] + 1`, i.e. the decorator line). A test
    # on `n.lineno` — the bare `def`/`class` line, decorators EXCLUDED —
    # would let a recorded line that lands on a decorated candidate's own
    # decorator fall in NEITHER candidate's [lineno, end_lineno] window, and
    # a resolvable anchor would be refused as ambiguous (a false REFUSAL,
    # the safe direction, but an avoidable one). The decorator-inclusive
    # span only ever resolves a hint to the ONE candidate whose full span
    # contains it — it can never make two candidates both match one hint,
    # so it introduces no false-green.
    def _dec_start(n):
        return (n.decorator_list[0].lineno
                if getattr(n, "decorator_list", None) else n.lineno)
    containing = [n for n in matches if hint_line is not None
                  and _dec_start(n) <= hint_line <= n.end_lineno]
    if len(containing) != 1:
        spans = " and ".join(f"lines {n.lineno}-{n.end_lineno}"
                              for n in matches)
        where = (f"the recorded line ({hint_line})"
                 if hint_line is not None else "no recorded line")
        raise AmbiguousAnchor(
            f"{len(matches)} {noun} named {name!r} in this "
            f"file ({spans}) — {where} does not resolve which one; "
            f"refusing to guess")
    return containing[0]


def _node_span(node, lines: list) -> tuple:
    """(start, end) 0-based/exclusive line bounds, decorators included,
    trailing blank lines trimmed — the ONE span rule every extractor here
    shares."""
    start_node = (node.decorator_list[0]
                  if getattr(node, "decorator_list", None) else node)
    start = start_node.lineno - 1
    end = node.end_lineno
    while end - 1 > start and not lines[end - 1].strip():
        end -= 1
    return start, end


def extract_def(text: str, name: str, hint_line: int | None = None):
    """The module-level `def`/`async def name(...)` block: start line
    (decorators included), end line (excl), code, and whether it is async.
    Scope: top-level functions.

    Bounded with `ast`, not an indentation heuristic:
    a "next non-blank, non-indented line ends the block" scanner
    would mistake a Black/ruff-style multi-line signature's closing `) -> T:`
    line (column 0) for the next top-level statement and return a truncated,
    non-compiling fragment. Parsing the whole file finds the function's real
    boundary regardless of how its signature wraps. When the source doesn't
    even parse, this RAISES UnparseableSource rather than returning None
    — a parse failure is never "no such def", so callers can
    give the honest reason instead of blaming the copies.

    `async def` is matched by the SAME boundary logic as
    `def` — reuse, not a fork, since the boundary logic does not depend on
    sync vs async. The block's start also includes its
    decorator lines, when it has any (`node.lineno`
    is the `def` line itself, not the first `@decorator` line). NAME can
    resolve to more than one module-level def; `hint_line` disambiguates
    when given (the candidate whose span it falls inside), and this RAISES
    AmbiguousAnchor rather than silently returning the first match when it
    can't.
    """
    tree = _parse_or_raise(text)
    # split("\n"), not splitlines() — splitlines()
    # also breaks on \x0c/\x1c/\x1d/\x1e/\x85/U+2028/U+2029, which ast's own
    # line numbering does NOT treat as line separators. A form feed above a
    # def would shift every line index by +1 and truncate the
    # body (a false-green identity match on the truncated fragment, then an
    # unparseable "shared" unit on apply). read_text's universal-newline
    # mode already normalized \r\n/\r, so split("\n") is exactly aligned
    # with ast.parse's line numbers.
    lines = text.split("\n")
    node = _find_named_node(tree.body, name,
                            (ast.FunctionDef, ast.AsyncFunctionDef),
                            hint_line, "module-level defs")
    if node is None:
        return None
    start, end = _node_span(node, lines)
    return {"start": start, "end": end, "code": "\n".join(lines[start:end]),
            "is_async": isinstance(node, ast.AsyncFunctionDef)}


def extract_class(text: str, name: str, hint_line: int | None = None):
    """The module-level `class NAME(...)` block, by the SAME name+AST
    discipline as `extract_def`, reused wherever a class anchor needs its true
    span: start line including decorators, end line (excl), code. Raises
    UnparseableSource / AmbiguousAnchor exactly as extract_def does; a NAME
    that binds no module-level class here returns None."""
    tree = _parse_or_raise(text)
    # split("\n"), not splitlines() — splitlines()
    # also breaks on \x0c/\x1c/\x1d/\x1e/\x85/U+2028/U+2029, which ast's own
    # line numbering does NOT treat as line separators. A form feed above a
    # def would shift every line index by +1 and truncate the
    # body (a false-green identity match on the truncated fragment, then an
    # unparseable "shared" unit on apply). read_text's universal-newline
    # mode already normalized \r\n/\r, so split("\n") is exactly aligned
    # with ast.parse's line numbers.
    lines = text.split("\n")
    node = _find_named_node(tree.body, name, (ast.ClassDef,), hint_line,
                            "module-level classes")
    if node is None:
        return None
    start, end = _node_span(node, lines)
    return {"start": start, "end": end, "code": "\n".join(lines[start:end])}


def extract_unit(text: str, name: str, hint_line: int | None = None):
    """The module-level def OR class named NAME — the anchor-resolution
    lens `_resolve_member_unit` uses, which must not know in advance which
    shape a cluster member is; built
    on the SAME `_find_named_node`/`_node_span` discipline extract_def and
    extract_class already use, rather than a second boundary
    implementation — one span rule, every extractor here shares it.
    Raises UnparseableSource / AmbiguousAnchor exactly as they do; a NAME
    that binds neither a module-level def nor a module-level class here
    returns None."""
    tree = _parse_or_raise(text)
    # split("\n"), not splitlines() — splitlines()
    # also breaks on \x0c/\x1c/\x1d/\x1e/\x85/U+2028/U+2029, which ast's own
    # line numbering does NOT treat as line separators. A form feed above a
    # def would shift every line index by +1 and truncate the
    # body (a false-green identity match on the truncated fragment, then an
    # unparseable "shared" unit on apply). read_text's universal-newline
    # mode already normalized \r\n/\r, so split("\n") is exactly aligned
    # with ast.parse's line numbers.
    lines = text.split("\n")
    node = _find_named_node(
        tree.body, name,
        (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef), hint_line,
        "module-level function or class defs")
    if node is None:
        return None
    start, end = _node_span(node, lines)
    return {"start": start, "end": end, "code": "\n".join(lines[start:end]),
            "is_async": isinstance(node, ast.AsyncFunctionDef),
            "kind": "class" if isinstance(node, ast.ClassDef) else "function"}


def _assign_targets(node) -> list:
    """Every module-level NAME this one Assign/AnnAssign statement binds —
    `x = y = 1` binds both; an AnnAssign with no value (`x: int`, a bare
    declaration) binds nothing extractable, same as a def/class stub."""
    if isinstance(node, ast.Assign):
        return [t.id for t in node.targets if isinstance(t, ast.Name)]
    if (isinstance(node, ast.AnnAssign) and node.value is not None
            and isinstance(node.target, ast.Name)):
        return [node.target.id]
    return []


def extract_assign(text: str, name: str, hint_line: int | None = None):
    """The module-level `NAME = ...` / `NAME: TYPE = ...` statement, by the
    SAME name+AST discipline as extract_def/extract_class — it handles the
    hook shape `_hook_ast_candidates` produces for a
    harvest hook naming an annotated constant, e.g.
    `GAUGE_SPECS: tuple[PanelGaugeSpec, ...]`
    — without this, that hook's only identifier-token candidate would be the
    CLASS named in its own annotation, not the assignment target. Raises
    UnparseableSource / AmbiguousAnchor exactly as extract_def does; a NAME
    that binds no module-level assignment here (including a def/class of
    that name — those belong to extract_def/extract_class) returns None."""
    tree = _parse_or_raise(text)
    # split("\n"), not splitlines() — splitlines()
    # also breaks on \x0c/\x1c/\x1d/\x1e/\x85/U+2028/U+2029, which ast's own
    # line numbering does NOT treat as line separators. A form feed above a
    # def would shift every line index by +1 and truncate the
    # body (a false-green identity match on the truncated fragment, then an
    # unparseable "shared" unit on apply). read_text's universal-newline
    # mode already normalized \r\n/\r, so split("\n") is exactly aligned
    # with ast.parse's line numbers.
    lines = text.split("\n")
    matches = [node for node in tree.body
               if isinstance(node, (ast.Assign, ast.AnnAssign))
               and name in _assign_targets(node)]
    if not matches:
        return None
    if len(matches) == 1:
        node = matches[0]
    else:
        containing = [n for n in matches if hint_line is not None
                      and n.lineno <= hint_line <= n.end_lineno]
        if len(containing) != 1:
            spans = " and ".join(f"lines {n.lineno}-{n.end_lineno}"
                                  for n in matches)
            where = (f"the recorded line ({hint_line})"
                     if hint_line is not None else "no recorded line")
            raise AmbiguousAnchor(
                f"{len(matches)} module-level assignments named {name!r} "
                f"in this file ({spans}) — {where} does not resolve which "
                f"one; refusing to guess")
        node = containing[0]
    start, end = _node_span(node, lines)
    return {"start": start, "end": end, "code": "\n".join(lines[start:end])}


def extract_method(text: str, class_name: str, method_name: str,
                   hint_line: int | None = None):
    """The `def`/`async def METHOD_NAME` block nested inside module-level
    `class CLASS_NAME`, resolved by name+AST at BOTH levels — the dotted
    'Class.method' hook shape anchors use,
    e.g. 'PanelButton.press'. `hint_line` disambiguates
    a same-named class or a same-named method inside it, independently, by
    the same refuse-rather-than-guess rule as extract_def. Either level
    unresolved (no such class, or no such method in that class) returns
    None — never a guess at the other."""
    tree = _parse_or_raise(text)
    # split("\n"), not splitlines() — splitlines()
    # also breaks on \x0c/\x1c/\x1d/\x1e/\x85/U+2028/U+2029, which ast's own
    # line numbering does NOT treat as line separators. A form feed above a
    # def would shift every line index by +1 and truncate the
    # body (a false-green identity match on the truncated fragment, then an
    # unparseable "shared" unit on apply). read_text's universal-newline
    # mode already normalized \r\n/\r, so split("\n") is exactly aligned
    # with ast.parse's line numbers.
    lines = text.split("\n")
    cls = _find_named_node(tree.body, class_name, (ast.ClassDef,),
                           hint_line, "module-level classes")
    if cls is None:
        return None
    node = _find_named_node(cls.body, method_name,
                            (ast.FunctionDef, ast.AsyncFunctionDef),
                            hint_line, f"methods in class {class_name!r}")
    if node is None:
        return None
    start, end = _node_span(node, lines)
    return {"start": start, "end": end, "code": "\n".join(lines[start:end]),
            "is_async": isinstance(node, ast.AsyncFunctionDef)}


def normalize_def(code: str, name: str) -> str:
    """The function body with its own name blanked — renamed byte-identical
    copies normalize equal; any real drift stays visible."""
    return re.sub(rf"\b{re.escape(name)}\b", "§FN§",
                  code).rstrip()


def _module_of(rel_path: str) -> str:
    return rel_path[:-3].replace("/", ".").replace("\\", ".")


_HOOK_NAME = re.compile(r"^(?:async\s+)?def\s+([A-Za-z_]\w*)\s*\(")
_HOOK_CLASS = re.compile(r"^([A-Za-z_]\w*)\s*\(")


def _hook_unit_name(hook: str):
    """The unit name a hook denotes: a bare identifier, a 'def name(...)'
    signature (the harvest emits signatures), or a class hook carrying
    its BASE LIST — 'PanelGauge(PanelBase[...], Gauge)'
    is how a whole-class anchor reads; an
    identifier-only parser would match none of them.
    None for anything else — prose hooks stay honestly unmergeable, and
    dotted hooks ('PanelButton.press', a method inside a class) are
    outside the module-level scope, which the caller says in plain words."""
    hook = hook.strip()
    m = _HOOK_NAME.match(hook)
    if m:
        return m.group(1)
    if re.fullmatch(r"[A-Za-z_]\w*", hook):
        return hook
    m = _HOOK_CLASS.match(hook)
    return m.group(1) if m else None


def _anchor_hook_candidates(anchor: str) -> list:
    """Every hook this member's anchor names, in order, deduped — an
    anchor chains EVERY hook the harvest walked on the way to
    the matched unit ("file.py::async_start / async_start_unit /
    async_stop_unit"), and which position in the chain is the actual
    match varies per member (an anchor can carry an
    EXTRA hook, 'is_ready', appended after the true match) — so no fixed
    position (first, last) is ever assumed; every candidate is
    independently verified against the file via AST in
    `_resolve_member_unit` below, never guessed from position, from a
    `resolved_name` field the harvest pipeline never writes, or by taking
    the WHOLE chain as one name (which matches nothing)."""
    suffix = anchor.split("::", 1)[-1] if "::" in anchor else anchor
    seen, out = set(), []
    for hook in suffix.split(" / "):
        n = _hook_unit_name(hook)
        if n and n not in seen:
            seen.add(n)
            out.append(n)
    return out


def _resolve_member_unit(text: str, anchor: str, hint_line):
    """Resolve which hook in this member's anchor chain names a real
    module-level def in TEXT. Every candidate is verified to exist via AST
    (`extract_def`); the recorded line is consulted ONLY to pick among
    candidates that are ALL real defs — never trusted as extraction truth
    (the recorded line is often wrong) — and this refuses in plain
    words (raising AmbiguousAnchor) rather than guessing when it doesn't
    resolve to exactly one. Returns (name, block); (None, None) when the
    anchor names no usable hook at all (prose anchors stay honestly
    unmergeable, this module's law)."""
    candidates = _anchor_hook_candidates(anchor)
    if not candidates:
        return None, None
    if len(candidates) == 1:
        block = extract_unit(text, candidates[0], hint_line=hint_line)
        return (candidates[0], block) if block is not None else (None, None)
    resolved = []
    for cand in candidates:
        try:
            b = extract_unit(text, cand, hint_line=None)
        except AmbiguousAnchor:
            continue        # this hook NAME alone is multiply defined in
                             # the file — too risky to pick blindly; it is
                             # simply not a usable candidate here
        if b is not None:
            resolved.append((cand, b))
    if not resolved:
        return None, None
    if len(resolved) == 1:
        return resolved[0]
    if hint_line is not None:
        containing = [(n, b) for n, b in resolved
                      if b["start"] < hint_line <= b["end"]]
        if len(containing) == 1:
            return containing[0]
    spans = ", ".join(f"{n!r} (lines {b['start'] + 1}-{b['end']})"
                       for n, b in resolved)
    where = (f"the recorded line ({hint_line})" if hint_line is not None
             else "no recorded line")
    raise AmbiguousAnchor(
        f"{len(resolved)} of this anchor's hooks are all real module-level "
        f"defs in this file ({spans}) — {where} does not resolve which one "
        f"is the matched unit; refusing to guess")


_SCOPE_NODES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda,
                ast.ClassDef, ast.ListComp, ast.SetComp, ast.DictComp,
                ast.GeneratorExp)
_COMP_NODES = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)


def _scope_children(node):
    """NODE's descendants that belong to NODE's OWN scope. The walk descends
    through statements and expressions but STOPS at a nested function,
    lambda, class or comprehension — each of which owns its own scope and
    binds its own names. NODE itself is not yielded.

    A flat `ast.walk` cannot make this distinction, and it causes both
    failure directions:
    `lambda self, device: ...` makes `device` look like an unresolvable
    module-level global (a refusal whose stated reason is false), while a
    comprehension target `[v for v in items]` makes a genuinely
    module-level `v` elsewhere in the body look BOUND — which would hoist a
    body referencing a global its new module does not have. The second is
    the false-green direction, which is why this is real scope analysis and
    not a bigger subtraction set."""
    stack = list(ast.iter_child_nodes(node))
    while stack:
        n = stack.pop()
        yield n
        if not isinstance(n, _SCOPE_NODES):
            stack.extend(ast.iter_child_nodes(n))


def _scope_nodes(node):
    """The expression lens on the same walk: NODE is CONTENT (a bare
    `Name`, an `Assign`, an annotation) rather than a scope owner, so it is
    yielded too."""
    yield node
    if not isinstance(node, _SCOPE_NODES):
        yield from _scope_children(node)


def _type_param_names(node) -> set:
    """PEP 695 type parameters (`class Desc[_T](Base)`, `def f[T](...)`),
    which the node binds itself. `getattr` because ast has no `type_params`
    before Python 3.12 — where the syntax is a SyntaxError anyway, so the
    3.11 interpreter reaches this with an empty list."""
    return {tp.name for tp in getattr(node, "type_params", None) or []
            if getattr(tp, "name", None)}


def _enclosing_walrus_targets(node) -> set:
    """PEP 572: a walrus (`:=`) target inside a
    comprehension binds in the nearest enclosing NON-comprehension scope —
    this function/lambda/module — not the comprehension. Collect those
    targets for NODE's own frame: walrus targets reachable from NODE while
    descending THROUGH comprehensions (whose own scope does not capture
    them) but NOT through nested functions/lambdas/classes, which own their
    own scope and capture their own walruses."""
    out: set = set()
    stack = list(ast.iter_child_nodes(node))
    while stack:
        n = stack.pop()
        if isinstance(n, ast.NamedExpr) and isinstance(n.target, ast.Name):
            out.add(n.target.id)
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef,
                          ast.Lambda, ast.ClassDef)):
            continue
        stack.extend(ast.iter_child_nodes(n))
    return out


def _scope_bindings(node) -> set:
    """Every name NODE's own scope binds: its parameters and type
    parameters, plus assignments, imports, defs, classes, `except ... as`
    captures and match captures inside it. `except`/match captures are
    plain strings on their AST nodes rather than `Name` nodes, which is why
    a Store-only scan misses them (and would refuse over a bound `err`)."""
    bound = set(_type_param_names(node))
    declared_outer: set = set()
    args = getattr(node, "args", None)
    if args is not None and isinstance(
            node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
        bound |= {a.arg for a in
                  (args.posonlyargs + args.args + args.kwonlyargs)}
        if args.vararg:
            bound.add(args.vararg.arg)
        if args.kwarg:
            bound.add(args.kwarg.arg)
    for n in _scope_children(node):
        if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
            bound.add(n.id)
        elif isinstance(n, ast.ExceptHandler) and n.name:
            bound.add(n.name)
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef,
                            ast.ClassDef)):
            bound.add(n.name)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            for alias in n.names:
                bound.add(alias.asname or alias.name.split(".")[0])
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            declared_outer.update(n.names)
        else:
            kind = type(n).__name__          # match captures, 3.10+
            if kind in ("MatchAs", "MatchStar") and getattr(n, "name", None):
                bound.add(n.name)
            elif kind == "MatchMapping" and getattr(n, "rest", None):
                bound.add(n.rest)
    # Reconcile walrus (`:=`) targets with PEP 572.
    # A comprehension does NOT bind its own walrus targets — they belong to
    # the nearest enclosing non-comprehension scope — so subtract them here;
    # a function/lambda/module DOES bind the walrus targets of any
    # comprehension nested directly in it, so add those (the Store-only scan
    # above never sees them, because `_scope_children` stops at the
    # comprehension boundary).
    if isinstance(node, _COMP_NODES):
        bound -= {n.target.id for n in _scope_children(node)
                  if isinstance(n, ast.NamedExpr)
                  and isinstance(n.target, ast.Name)}
    else:
        bound |= _enclosing_walrus_targets(node)
    # a name declared `global`/`nonlocal` in THIS frame is never local to
    # it, even when the frame also assigns it (that assignment writes
    # through to the outer binding). Without this exclusion, a
    # `nonlocal x; x = 99` reads as "x is bound
    # HERE", which hides the outer-frame bijection this name must actually
    # resolve through.
    return bound - declared_outer


def _free_of(nodes) -> set:
    """The names a run of same-scope nodes needs from OUTSIDE that scope:
    what they load directly, plus whatever the scopes nested among them
    still need after their own bindings are accounted for."""
    free = set()
    for n in nodes:
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
            free.add(n.id)
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef,
                            ast.Lambda)):
            free |= _scope_free(n)
        elif isinstance(n, ast.ClassDef):
            free |= set(_class_free_names(n))
        elif isinstance(n, _COMP_NODES):
            free |= _comp_free(n)
    return free


def _comp_free(node) -> set:
    """A comprehension's free names — its own generator targets bind only
    within it."""
    bound = {t.id for gen in node.generators for t in ast.walk(gen.target)
             if isinstance(t, ast.Name)}
    return _free_of(_scope_children(node)) - bound


def _scope_free(node) -> set:
    """Free names of ONE function or lambda scope, recursively."""
    return _free_of(_scope_children(node)) - _scope_bindings(node)


def _expr_free_names(node) -> set:
    """Every name this expression or statement LOADS from an enclosing
    scope, minus builtins — used to check what a candidate module-level
    binding's own value still depends on, and what a class body needs."""
    return _free_of(_scope_nodes(node)) - _BUILTIN_NAMES


def _import_from_target(file: str, node: ast.ImportFrom):
    """The ABSOLUTE, repo-root-anchored dotted module NODE's `from` clause
    resolves to, given FILE's own location — the identity that actually
    determines what object a name binds to, as opposed to the import
    statement's TEXT (a RELATIVE import's text
    is package-relative, so `from .const import KEY` at two sites in two
    different packages is byte-identical text that names two different
    objects — text equality proved nothing).

    level == 0 (already absolute) resolves to `node.module` unchanged.
    level > 0 resolves against FILE's own package the same way Python's
    import system does: level 1 is the package containing FILE, each
    further level climbs one package up. None when that climbs above the
    repo root — it is not resolved there."""
    if node.level == 0:
        return node.module
    package = list(Path(file).with_suffix("").parts[:-1])
    climb = node.level - 1
    if climb > len(package):
        return None
    if climb:
        package = package[: len(package) - climb]
    base = ".".join(package)
    if node.module:
        return f"{base}.{node.module}" if base else node.module
    return base or None


def _module_level_stmts(body: list):
    """Every statement that runs at MODULE level when the module is
    imported — descending into if/try/for/while/with blocks (their bodies
    execute at module scope too) but never into a def/class, which owns
    its own scope (see `_module_level_binding`)."""
    for node in body:
        yield node
        if isinstance(node, (ast.If, ast.For, ast.While)):
            yield from _module_level_stmts(node.body)
            yield from _module_level_stmts(node.orelse)
        elif isinstance(node, ast.Try):
            yield from _module_level_stmts(node.body)
            for h in node.handlers:
                yield from _module_level_stmts(h.body)
            yield from _module_level_stmts(node.orelse)
            yield from _module_level_stmts(node.finalbody)
        elif isinstance(node, ast.With):
            yield from _module_level_stmts(node.body)


def _one_module_level_binding(node, name: str, file: str):
    """NODE's own binding of NAME, if it has one — the single-statement
    lens `_module_level_binding` below folds over every module-level
    statement."""
    if isinstance(node, ast.Import):
        for a in node.names:
            if (a.asname or a.name.split(".")[0]) == name:
                return {"kind": "import", "text": ast.unparse(node),
                        "level": 0, "target": a.name, "orig_name": None,
                        "asname": None}
    elif isinstance(node, ast.ImportFrom):
        for a in node.names:
            if (a.asname or a.name) == name:
                return {"kind": "import", "text": ast.unparse(node),
                        "level": node.level,
                        "target": _import_from_target(file, node),
                        "orig_name": a.name, "asname": a.asname}
    elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                            ast.ClassDef)):
        if node.name == name:
            return {"kind": "def"}
    elif isinstance(node, ast.Assign):
        for t in node.targets:
            if isinstance(t, ast.Name) and t.id == name:
                return {"kind": "assign", "text": ast.unparse(node),
                        "free_names": _expr_free_names(node.value)}
    elif isinstance(node, ast.AnnAssign):
        if isinstance(node.target, ast.Name) and node.target.id == name:
            if node.value is None:
                return {"kind": "def"}
            return {"kind": "assign", "text": ast.unparse(node),
                    "free_names": _expr_free_names(node.value)}
    return None


def _module_level_binding(tree: ast.Module, name: str, file: str = ""):
    """How NAME is bound at this module's top level, or None when nothing
    there binds it. An import is always portable (kind 'import') PROVIDED
    it resolves to the same absolute target at every site — see
    `_import_from_target`; a relative import's raw TEXT is not enough. An
    assignment (plain or annotated) is portable ONLY when byte-identical
    across every site AND its own free names all resolve the same way too
    (checked by the caller, recursively) — returned as kind 'assign' with
    its own free names attached. A def/class binding, or anything else,
    is kind 'def': those are never proven portable (a whole-class or
    whole-def merge is outside this scope).

    The FIRST statement that binds NAME is not taken as the answer,
    because Python modules are last-write-wins — a
    module reading `SCALE = 1` then, later, `SCALE = 10` genuinely holds
    10 at runtime, and a gate that reports the first binding as `SCALE = 1`
    would prove two sites portable by comparing text neither site's module
    actually evaluates to. Rather than guess which later write wins (a
    conditional rebind — `if X: SCALE = 'a'` — may or may not execute), any
    name bound by more than one module-level-executing statement, found
    anywhere via `_module_level_stmts` (including inside if/try/for/while/
    with), is reported as kind 'rebound': not provably portable, refuse
    rather than guess."""
    found = None
    for node in _module_level_stmts(tree.body):
        binding = _one_module_level_binding(node, name, file)
        if binding is not None:
            if found is not None:
                return {"kind": "rebound"}
            found = binding
    return found


def _resolve_free_names(names: list, members: list, repo: Path):
    """Prove every free name a merged body's members ALL reference resolves
    to the SAME thing at every site before hoisting can trust it — refusing
    rather than merging four different behaviors wearing identical
    function text (the false-green class: sites that each close over their
    OWN module-level `SLOT_TOKEN`, a different `SlotToken` per component;
    text-equality of the FUNCTION body alone proves nothing
    about names it merely references). Two shapes are provable:
      - an IDENTICAL import statement at every site (a shared library
        symbol) — safe to hoist verbatim;
      - a module-level assignment whose own statement text is
        byte-identical at every site AND whose own free names all resolve
        the same way too, recursively, depth-bounded — closes the
        transitive gap (a byte-identical `KEY = DOMAIN + "_data"` is NOT
        safe when DOMAIN itself differs per site).
    Anything else — a def/class binding, divergent text, no binding found
    at all anywhere, or a chain too deep/circular to prove — refuses
    honestly. Returns {"import_lines": [...]} (dependency-ordered, deduped
    statements to hoist) or {"reason": "..."}."""
    tree_cache: dict = {}

    def _tree(mm):
        f = mm["file"]
        if f not in tree_cache:
            try:
                tree_cache[f] = ast.parse(
                    (repo / f).read_text(encoding="utf-8"))
            except SyntaxError as e:
                tree_cache[f] = e
        t = tree_cache[f]
        if isinstance(t, SyntaxError):
            raise t
        return t

    hoist_lines: list = []
    seen_lines: set = set()

    def _add_line(line: str):
        if line not in seen_lines:
            seen_lines.add(line)
            hoist_lines.append(line)

    def _resolve(name, depth, chain):
        if name in chain:
            return (f"module-level `{name}` is part of a circular "
                    f"definition ({' -> '.join(chain)} -> {name}) — "
                    f"refusing to guess")
        if depth > 4:
            return (f"module-level `{name}` sits {depth} free-name levels "
                    f"deep — too deep for v0 to prove portable; needs "
                    f"human-reviewed adaptation")
        bindings = []
        for mm in members:
            try:
                tree = _tree(mm)
            except SyntaxError as e:
                return (f"{mm['file']} does not parse under this Python "
                        f"({e}) — v0 cannot inspect its module-level "
                        f"bindings; needs human-reviewed adaptation")
            bindings.append((mm, _module_level_binding(tree, name,
                                                        mm["file"])))
        missing = [mm["file"] for mm, b in bindings if b is None]
        if missing:
            # A bare "no module-level binding" message
            # is silent about the one legal shape that binds a
            # name invisibly — a `from x import *`. Name it so the reviewer
            # knows a star import (which cannot be resolved to a concrete
            # symbol either) is the likely source rather than a typo.
            star = any(
                isinstance(n, ast.ImportFrom)
                and any(al.name == "*" for al in n.names)
                for mm in members if mm["file"] in missing
                for n in _module_level_stmts(_tree(mm).body))
            star_note = (" (one or more of these files uses a `from x import "
                         "*`, which could bind it opaquely — v0 cannot "
                         "resolve a star-imported name to a concrete symbol)"
                         if star else "")
            return (f"free name `{name}` (referenced by the shared body) "
                     f"has no module-level binding at "
                     f"{', '.join(missing)}{star_note} — v0 cannot prove it "
                     f"resolves after hoisting; needs human-reviewed "
                     f"adaptation")
        rebound = [mm["file"] for mm, b in bindings if b["kind"] == "rebound"]
        if rebound:
            # A name bound more than once at
            # module level is last-write-wins at runtime — an early
            # textual match (what a single-first-binding read would have
            # reported) is not what the module actually holds, and there is
            # no way to prove which write, if any, is the one that runs.
            return (f"module-level `{name}` is bound more than once at "
                     f"{', '.join(rebound)} — v0 cannot prove a single "
                     f"portable value (last-write-wins, and an early "
                     f"binding is not the runtime value); needs "
                     f"human-reviewed adaptation")
        kinds = {b["kind"] for _, b in bindings}
        if kinds == {"import"}:
            # compare what each import RESOLVES TO, never its raw text — a
            # relative import's text is package-relative, so identical text
            # at two sites in two different packages can name two entirely
            # different objects (text-equality of
            # `from .const import KEY` proves nothing about which `const`).
            targets = {b["target"] for _, b in bindings}
            if None in targets:
                return (f"a relative import of `{name}` climbs above the "
                        f"repo root at one of the sites — v0 cannot resolve "
                        f"what it targets there; needs human-reviewed "
                        f"adaptation")
            if len(targets) > 1:
                stmts = sorted(b["text"] for _, b in bindings)
                return (f"the copies import `{name}` differently "
                        f"({sorted(stmts)}) — resolving to "
                        f"{sorted(targets)} respectively — v0 cannot prove "
                        f"it is the same object at every site; needs "
                        f"human-reviewed adaptation")
            _, one = bindings[0]
            member_dirs = {Path(mm["file"]).parent.as_posix()
                           for mm in members}
            if one["level"] > 0 and len(member_dirs) != 1:
                # Only cross-directory clusters
                # need the root-anchored rewrite. When every site lives in
                # ONE directory, the shared unit lands in that SAME
                # directory (plan_merge's own `first_dir` — and only then
                # does it give the SITE a relative sibling import, exactly
                # because a root-anchored form "resolved only from the
                # repo root" — see the same-directory branch below). Rewriting
                # the shared unit's OWN dependency import to the root-
                # anchored form while the site import stays relative puts
                # the two edits in DIFFERENT universes: the site resolves,
                # the shared module's `import src.pkg...` does not, in the
                # the scanned repo's own real import (dead on arrival, a green
                # plan). Cross-directory clusters still need the absolute
                # form — there is no single directory the relative text
                # would stay correct in.
                hoist = f"from {one['target']} import {one['orig_name']}"
                if one["asname"]:
                    hoist += f" as {one['asname']}"
                _add_line(hoist)
            else:
                _add_line(one["text"])
            return None
        if kinds == {"assign"}:
            stmts = {b["text"] for _, b in bindings}
            if len(stmts) > 1:
                return (f"each copy's own module-level `{name}` is bound "
                        f"differently ({sorted(stmts)}) — these are "
                        f"different behaviors wearing identical function "
                        f"text; refusing to merge")
            _, one = bindings[0]
            for nested in sorted(one["free_names"]):
                err = _resolve(nested, depth + 1, chain + [name])
                if err:
                    return err
            _add_line(one["text"])
            return None
        return (f"each copy's own module-level `{name}` is not a plain "
                f"import or a byte-identical assignment (it is locally "
                f"defined, e.g. a def/class) — v0 cannot prove these are "
                f"the same `{name}` across sites; needs human-reviewed "
                f"adaptation")

    for name in names:
        err = _resolve(name, 0, [])
        if err:
            return {"reason": err}
    return {"import_lines": hoist_lines}


# --- The rename-aware identity rung -----------------------------------------
#
# Three rungs classify a pair `plan_merge`'s byte-identical-modulo-name gate
# (`normalize_def`) already found DRIFTED. This is a syntactic, deterministic
# proof — never sampled-behavior equality (never merge evidence):
#
#   1. alpha-equivalent: identical after a strict, CONSISTENT, BIJECTIVE
#      renaming of LOCALLY-BOUND names only (params, local assigns,
#      comprehension vars, the defined name itself). Every free name
#      (imports, globals, base classes, attribute names, keyword-argument
#      names at call sites, string literals) must be byte-identical — a
#      free-name difference is NEVER alpha-noise (a different base class is
#      different BEHAVIOR).
#   2. parameterizable: the SAME bijective bound-rename holds, but the
#      divergence also includes free names, expressible as N discrete,
#      internally-consistent substitution points.
#   3. genuinely-drifted: anything else — structural drift, a non-bijective
#      or inconsistent bound mapping, or a disqualified free-name position
#      (a base class, a decorator, a keyword-argument name, a literal).
#
# `unmeasurable` covers unparseable/unresolvable input — named, never folded
# into a rung.
#
# The walk is a LOCKSTEP comparison of both trees: bound names are matched by
# ORDER OF FIRST APPEARANCE within each lexical scope frame (function/lambda/
# comprehension — never a class body, whose direct children are the external
# API, see below), which is what makes the bijection consistency check and
# the a<->b-crossing-meanings test fall out for free — no separate "is this
# swap legal" special case needed.

class _Drifted(Exception):
    """Raised internally the moment two nodes provably cannot be the same
    unit under any bound-name renaming — caught once, at the top, and
    turned into a `genuinely_drifted` verdict."""


class _AlphaCompare:
    """Scope-aware bijection state for one pairwise walk. `scope_ab`/
    `scope_ba` are parallel stacks of per-frame dicts (pushed/popped
    together whenever the walk enters/leaves a function, lambda or
    comprehension) — a name bound in an inner frame shadows an
    outer-frame binding of the same spelling without disturbing it,
    because lookup always searches innermost-first and each frame is its
    own dict. `bound_a`/`bound_b` are the PARALLEL stack of each frame's
    FULL bound-name set, computed once up front at `push_scope`
    — Python decides local-vs-free for a whole
    frame at compile time, so a name bound later in the frame still makes
    every earlier reference to that spelling local too. A model that only
    knew "bound so far" (populated by `bind()` as the walk reaches each
    Store) would get this wrong for any reference lexically before its own
    binding, which is exactly the shape a bound rename shadowing a free
    name of the same spelling produces. `free_diffs` collects every
    FREE-position identifier divergence as a parameterizable candidate."""

    def __init__(self):
        self.scope_ab: list = []
        self.scope_ba: list = []
        self.bound_a: list = []
        self.bound_b: list = []
        self.is_comp: list = []
        self.free_diffs: list = []
        self._seen: set = set()

    def push_scope(self, bound_a=frozenset(), bound_b=frozenset(),
                   is_comp: bool = False):
        """BOUND_A/BOUND_B are the FRAME-WIDE set of names this frame binds
        on each side — the caller precomputes them (`_scope_bindings` for a
        function/lambda/comprehension; explicit type-param names for a
        class, whose body is not in its methods' lexical enclosing chain)
        BEFORE any of the frame's body is walked, so `lookup` always sees
        the whole frame regardless of walk order. IS_COMP marks a
        comprehension frame: a walrus (`:=`) target reaches PAST it to the
        nearest enclosing non-comprehension frame (PEP 572; see
        `bind_walrus`)."""
        self.scope_ab.append({})
        self.scope_ba.append({})
        self.bound_a.append(bound_a)
        self.bound_b.append(bound_b)
        self.is_comp.append(is_comp)

    def pop_scope(self):
        self.scope_ab.pop()
        self.scope_ba.pop()
        self.bound_a.pop()
        self.bound_b.pop()
        self.is_comp.pop()

    def bind_walrus(self, id_a: str, id_b: str):
        """Bind ID_A<->ID_B in the nearest enclosing NON-comprehension frame
        (PEP 572). An assignment expression's target
        binds in the containing scope, skipping any comprehension scopes it
        sits inside — so a walrus target can COLLIDE with a parameter or
        local of the enclosing function (making the pair not a clean rename),
        which a comprehension-local model hid as alpha-noise. Outside a
        comprehension the nearest non-comp frame IS the current one, so this
        degrades to a plain `bind` there."""
        for ab, ba, comp in zip(reversed(self.scope_ab),
                                reversed(self.scope_ba),
                                reversed(self.is_comp)):
            if not comp:
                self._bind_in(ab, ba, id_a, id_b)
                return
        self._bind_in(self.scope_ab[-1], self.scope_ba[-1], id_a, id_b)

    def _bind_in(self, frame_ab: dict, frame_ba: dict,
                id_a: str, id_b: str):
        """Register (or re-confirm) that ID_A on side A and ID_B on side B
        are the SAME locally-bound name, in the given frame. A name bound
        to two different counterparts in the same frame — from either
        direction — is not a bijection."""
        if id_a in frame_ab and frame_ab[id_a] != id_b:
            raise _Drifted(
                f"`{id_a}` is bound to two different names here "
                f"({frame_ab[id_a]!r} and {id_b!r}) — not a bijection")
        if id_b in frame_ba and frame_ba[id_b] != id_a:
            raise _Drifted(
                f"`{id_b}` is bound from two different names here "
                f"({frame_ba[id_b]!r} and {id_a!r}) — not a bijection")
        frame_ab[id_a] = id_b
        frame_ba[id_b] = id_a

    def bind(self, id_a: str, id_b: str):
        """Register (or re-confirm) ID_A<->ID_B in the current (innermost)
        frame — the Store-site entry point (params, assignment targets,
        import names, ...)."""
        self._bind_in(self.scope_ab[-1], self.scope_ba[-1], id_a, id_b)

    def lookup(self, id_a: str, id_b: str) -> bool:
        """True when (id_a, id_b) are BOTH bound, in the SAME frame,
        searching innermost frame outward — "bound" per each frame's
        precomputed FRAME-WIDE set, never merely "bound so far" (see class
        docstring); False when both are free at every visible frame.
        Raises _Drifted when only one side is locally bound in a frame
        where the other is free (a bound reference on one side lined up
        against a free reference on the other is not a renaming), or when
        the pair conflicts with a mapping already established there (the
        a<->b-crossing-meanings case) — reusing `_bind_in`'s own
        consistency check, since this may be that pair's first
        appearance in either direction (a Load can precede the frame's own
        Store, e.g. inside a `global`/`nonlocal` declaration, or — in
        already-broken code — a genuine used-before-assigned read)."""
        for ab, ba, sa, sb in zip(reversed(self.scope_ab),
                                  reversed(self.scope_ba),
                                  reversed(self.bound_a),
                                  reversed(self.bound_b)):
            in_a, in_b = id_a in sa, id_b in sb
            if not (in_a or in_b):
                continue
            if not (in_a and in_b):
                raise _Drifted(
                    f"`{id_a}` / `{id_b}` — one copy references a name "
                    f"bound in this scope, the other a name free here; "
                    f"not a renaming")
            self._bind_in(ab, ba, id_a, id_b)
            return True
        return False

    def free_name(self, kind: str, id_a: str, id_b: str):
        if id_a == id_b:
            return
        key = (kind, id_a, id_b)
        if key not in self._seen:
            self._seen.add(key)
            self.free_diffs.append({"kind": kind, "a": id_a, "b": id_b})


def _strip_docstring(body: list) -> list:
    """Docstrings are ignored by design — a leading bare string
    expression-statement is dropped from BOTH sides independently before
    comparison, whatever its own content."""
    if body and isinstance(body[0], ast.Expr) \
            and isinstance(body[0].value, ast.Constant) \
            and isinstance(body[0].value.value, str):
        return body[1:]
    return body


def _ordered_type_params(node) -> list:
    return [tp.name for tp in getattr(node, "type_params", None) or []
            if getattr(tp, "name", None)]


def _cmp(a, b, w: _AlphaCompare, strict: bool):
    """Recursively compare AST nodes/lists/primitives A and B under W's
    current scope state. STRICT=True bans any free-name substitution —
    used for decorators, base classes/keywords and other positions where
    a divergence is too behavior-risky to ever call a template hole
    (never alpha-noise, and here never a parameterizable point
    either); a leaf divergence there is an immediate hard fail."""
    if isinstance(a, ast.AST):
        if type(a) is not type(b):
            raise _Drifted(f"{type(a).__name__} vs {type(b).__name__}")
        handler = _NODE_HANDLERS.get(type(a).__name__)
        if handler:
            handler(a, b, w, strict)
        else:
            for name, va in ast.iter_fields(a):
                _cmp(va, getattr(b, name), w, strict)
    elif isinstance(a, list):
        if not isinstance(b, list) or len(a) != len(b):
            raise _Drifted("differing statement/child count")
        for xa, xb in zip(a, b):
            _cmp(xa, xb, w, strict)
    else:
        if type(a) is not type(b) or a != b:
            raise _Drifted(f"differing literal value ({a!r} vs {b!r})")


def _h_name(a: ast.Name, b: ast.Name, w: _AlphaCompare, strict: bool):
    if type(a.ctx) is not type(b.ctx):
        raise _Drifted("differing Name context (Load/Store/Del)")
    if isinstance(a.ctx, ast.Store):
        w.bind(a.id, b.id)
        return
    if not w.lookup(a.id, b.id) and a.id != b.id:
        if strict:
            raise _Drifted(
                f"free name differs here ({a.id!r} vs {b.id!r}) in a "
                f"base-class/decorator/import position — never a "
                f"substitution candidate")
        w.free_name("name", a.id, b.id)


def _h_attribute(a: ast.Attribute, b: ast.Attribute, w: _AlphaCompare,
                 strict: bool):
    _cmp(a.value, b.value, w, strict)
    if type(a.ctx) is not type(b.ctx):
        raise _Drifted("differing Attribute context")
    if a.attr != b.attr:
        if strict:
            raise _Drifted(
                f"attribute name differs here ({a.attr!r} vs {b.attr!r}) "
                f"in a base-class/decorator/import position — never a "
                f"substitution candidate")
        # The substitution point's identity
        # is the WHOLE attribute expression (the binding is the whole
        # expression `Platform.MEDIA_PLAYER`), not
        # the bare trailing attr name — otherwise two structurally
        # distinct expressions on different bases (`Platform.FOO` and
        # `Other.FOO`) collapse into one reported substitution point.
        w.free_name("attr", ast.unparse(a), ast.unparse(b))


def _h_keyword(a: ast.keyword, b: ast.keyword, w: _AlphaCompare,
              strict: bool):
    if (a.arg is None) != (b.arg is None):
        raise _Drifted("differing **kwargs-unpack vs named keyword")
    if a.arg is not None and a.arg != b.arg:
        # a keyword-argument name at a call site into foreign code —
        # changing WHICH parameter receives a value can silently route to
        # a different parameter or fail outright; never a substitution
        # candidate, not even under a consistent mapping.
        raise _Drifted(
            f"keyword-argument name differs at a call site ({a.arg!r} "
            f"vs {b.arg!r}) — never a substitution candidate")
    _cmp(a.value, b.value, w, strict)


def _h_constant(a: ast.Constant, b: ast.Constant, w: _AlphaCompare,
                strict: bool):
    if type(a.value) is not type(b.value) or a.value != b.value:
        raise _Drifted(f"constant value differs ({a.value!r} vs "
                       f"{b.value!r}) — a literal, never a substitution "
                       f"candidate")


def _arguments_shape(a: ast.arguments, b: ast.arguments):
    """Raise _Drifted the moment the two signatures differ in ARITY/SHAPE
    (parameter counts, *args / **kwargs presence) — checked once so both
    the annotation pass and the name-binding pass can zip safely."""
    if len(a.posonlyargs) != len(b.posonlyargs) \
            or len(a.args) != len(b.args) \
            or len(a.kwonlyargs) != len(b.kwonlyargs):
        raise _Drifted("differing parameter count")
    if (a.vararg is None) != (b.vararg is None):
        raise _Drifted("differing *args presence")
    if (a.kwarg is None) != (b.kwarg is None):
        raise _Drifted("differing **kwargs presence")


def _cmp_arg_annotations(a: ast.arguments, b: ast.arguments,
                         w: _AlphaCompare, strict: bool):
    """Compare every parameter's annotation. Called in the ENCLOSING
    (type-param) scope, BEFORE the parameter frame is pushed: a Python
    annotation is evaluated at def time in the
    enclosing scope and never sees the function's own parameters, so a name
    in an annotation that happens to match a parameter's spelling is the
    enclosing/global name, not that parameter. Comparing annotations inside
    the param frame (where that spelling is a bound local) would turn two
    genuinely different module globals into a bogus bound rename — a false
    alpha_equivalent. Type parameters ARE visible here (PEP 695), which is
    why the caller binds them first."""
    _arguments_shape(a, b)
    for xa, xb in zip(a.posonlyargs, b.posonlyargs):
        _cmp(xa.annotation, xb.annotation, w, strict)
    for xa, xb in zip(a.args, b.args):
        _cmp(xa.annotation, xb.annotation, w, strict)
    if a.vararg:
        _cmp(a.vararg.annotation, b.vararg.annotation, w, strict)
    for xa, xb in zip(a.kwonlyargs, b.kwonlyargs):
        _cmp(xa.annotation, xb.annotation, w, strict)
    if a.kwarg:
        _cmp(a.kwarg.annotation, b.kwarg.annotation, w, strict)


def _bind_arguments(a: ast.arguments, b: ast.arguments, w: _AlphaCompare):
    """Bind every parameter NAME a<->b (all kinds), in the CURRENT (param)
    frame. Annotations are NOT touched here — see `_cmp_arg_annotations`."""
    _arguments_shape(a, b)
    for xa, xb in zip(a.posonlyargs, b.posonlyargs):
        w.bind(xa.arg, xb.arg)
    for xa, xb in zip(a.args, b.args):
        w.bind(xa.arg, xb.arg)
    if a.vararg:
        w.bind(a.vararg.arg, b.vararg.arg)
    for xa, xb in zip(a.kwonlyargs, b.kwonlyargs):
        w.bind(xa.arg, xb.arg)
    if a.kwarg:
        w.bind(a.kwarg.arg, b.kwarg.arg)


def _cmp_type_params(tpa: list, tpb: list, w: _AlphaCompare):
    """PEP 695 type parameters (`def f[T: int](...)`, `class C[T = int]`):
    bound, default_value (PEP 696, 3.13+) and KIND (TypeVar vs
    TypeVarTuple vs ParamSpec) are part of the contract, not noise. Comparing
    only `tp.name`, via `_ordered_type_params`, would classify `def f[T: int]`
    and `def f[T: str]`, or `def f[T]` and `def f[*T]`, as
    alpha_equivalent. Names bind
    FIRST, same as any other parameter, so a consistent rename still reads
    as alpha-noise; bound/default compare STRICT unconditionally, the same
    base-class/decorator reasoning `_h_funcdef` already applies — a
    different constraint is different behavior, never a template hole."""
    if len(tpa) != len(tpb):
        raise _Drifted("differing type-parameter count")
    for xa, xb in zip(tpa, tpb):
        if type(xa) is not type(xb):
            raise _Drifted(
                f"type-parameter kind differs ({type(xa).__name__} vs "
                f"{type(xb).__name__}) — TypeVar/TypeVarTuple/ParamSpec "
                f"are never interchangeable")
        w.bind(xa.name, xb.name)
    for xa, xb in zip(tpa, tpb):
        _cmp(getattr(xa, "bound", None), getattr(xb, "bound", None), w, True)
        _cmp(getattr(xa, "default_value", None),
             getattr(xb, "default_value", None), w, True)


def _h_funcdef(a, b, w: _AlphaCompare, strict: bool, bind_name: bool):
    """FunctionDef/AsyncFunctionDef. Decorators and parameter defaults
    evaluate in the ENCLOSING scope, so they are compared BEFORE a new
    frame is pushed; decorators are always a STRICT zone regardless of
    the caller's own `strict` (the same base-class reasoning: a
    different decorator is different behavior). `bind_name` is False
    only for a method compared as a direct child of a class body — a
    method's own name is called from OUTSIDE (`instance.method()`), an
    external contract, never a locally-renameable bound name."""
    if len(a.decorator_list) != len(b.decorator_list):
        raise _Drifted("differing decorator count")
    for da, db in zip(a.decorator_list, b.decorator_list):
        _cmp(da, db, w, True)
    _cmp(a.args.defaults, b.args.defaults, w, strict)
    _cmp(a.args.kw_defaults, b.args.kw_defaults, w, strict)
    if bind_name:
        w.bind(a.name, b.name)
    elif a.name != b.name:
        w.free_name("def_name", a.name, b.name)
    # A type-parameter scope wraps the parameter
    # scope. PEP 695 type params bind the function's own type names and ARE
    # visible to its annotations and return annotation; the annotations do
    # NOT see the regular parameters, so they are compared here — type
    # params bound, parameters not yet — before the parameter frame is
    # pushed. Only then does the body frame bind the parameters and walk
    # the body.
    w.push_scope(_type_param_names(a), _type_param_names(b))
    try:
        _cmp_type_params(getattr(a, "type_params", None) or [],
                         getattr(b, "type_params", None) or [], w)
        _cmp_arg_annotations(a.args, b.args, w, strict)
        _cmp(a.returns, b.returns, w, strict)
        w.push_scope(_scope_bindings(a), _scope_bindings(b))
        try:
            _bind_arguments(a.args, b.args, w)
            _cmp(_strip_docstring(a.body), _strip_docstring(b.body), w,
                 strict)
        finally:
            w.pop_scope()
    finally:
        w.pop_scope()


def _h_lambda(a: ast.Lambda, b: ast.Lambda, w: _AlphaCompare, strict: bool):
    """Defaults evaluate in the ENCLOSING
    scope, same as `_h_funcdef`'s reasoning — so compared BEFORE a new
    frame is pushed. `_bind_arguments` only binds names and never touches
    `args.defaults`/`kw_defaults`, so without this comparison an entire
    AST field would be dropped for every lambda (a literal default, a
    free-name default, even a decorator-STRICT-zone default would all
    classify as alpha-noise)."""
    _cmp(a.args.defaults, b.args.defaults, w, strict)
    _cmp(a.args.kw_defaults, b.args.kw_defaults, w, strict)
    w.push_scope(_scope_bindings(a), _scope_bindings(b))
    try:
        # a lambda has no annotations and no PEP 695 type params — only its
        # parameter NAMES bind (an annotation comparison pass would be a
        # no-op here anyway).
        _bind_arguments(a.args, b.args, w)
        _cmp(a.body, b.body, w, strict)
    finally:
        w.pop_scope()


_COMP_ELT_FIELDS = {"ListComp": ("elt",), "SetComp": ("elt",),
                    "GeneratorExp": ("elt",), "DictComp": ("key", "value")}


def _h_namedexpr(a, b, w: _AlphaCompare, strict: bool):
    """A walrus expression `(target := value)`. The
    value is compared in place; the target binds in the nearest enclosing
    NON-comprehension frame (PEP 572), via `bind_walrus` — so a walrus
    inside a comprehension can collide with an enclosing parameter/local,
    exactly as Python's own scoping does, instead of being modelled as a
    private comprehension binding."""
    _cmp(a.value, b.value, w, strict)
    if isinstance(a.target, ast.Name) and isinstance(b.target, ast.Name):
        if type(a.target.ctx) is not type(b.target.ctx):
            raise _Drifted("differing walrus-target context")
        w.bind_walrus(a.target.id, b.target.id)
    else:
        _cmp(a.target, b.target, w, strict)


def _h_comp(a, b, w: _AlphaCompare, strict: bool):
    w.push_scope(_scope_bindings(a), _scope_bindings(b), is_comp=True)
    try:
        if len(a.generators) != len(b.generators):
            raise _Drifted("differing number of comprehension clauses")
        for ga, gb in zip(a.generators, b.generators):
            _cmp(ga.target, gb.target, w, strict)
            _cmp(ga.iter, gb.iter, w, strict)
            if len(ga.ifs) != len(gb.ifs):
                raise _Drifted("differing comprehension `if` clause count")
            for ia, ib in zip(ga.ifs, gb.ifs):
                _cmp(ia, ib, w, strict)
            if ga.is_async != gb.is_async:
                raise _Drifted("differing comprehension async-ness")
        for field in _COMP_ELT_FIELDS[type(a).__name__]:
            _cmp(getattr(a, field), getattr(b, field), w, strict)
    finally:
        w.pop_scope()


def _h_excepthandler(a: ast.ExceptHandler, b: ast.ExceptHandler,
                     w: _AlphaCompare, strict: bool):
    _cmp(a.type, b.type, w, strict)
    if (a.name is None) != (b.name is None):
        raise _Drifted("differing `except ... as NAME` presence")
    if a.name:
        w.bind(a.name, b.name)
    _cmp(a.body, b.body, w, strict)


def _h_import(a: ast.Import, b: ast.Import, w: _AlphaCompare, strict: bool):
    if len(a.names) != len(b.names):
        raise _Drifted("differing import count")
    for al_a, al_b in zip(a.names, b.names):
        if al_a.name != al_b.name:
            raise _Drifted(
                f"import target differs ({al_a.name!r} vs {al_b.name!r}) "
                f"— never a substitution candidate")
        w.bind(al_a.asname or al_a.name.split(".")[0],
              al_b.asname or al_b.name.split(".")[0])


def _h_importfrom(a: ast.ImportFrom, b: ast.ImportFrom, w: _AlphaCompare,
                  strict: bool):
    if a.level != b.level or a.module != b.module:
        raise _Drifted(
            f"import source differs ({a.level, a.module} vs "
            f"{b.level, b.module}) — never a substitution candidate")
    if len(a.names) != len(b.names):
        raise _Drifted("differing import count")
    for al_a, al_b in zip(a.names, b.names):
        if al_a.name != al_b.name:
            raise _Drifted(
                f"imported name differs ({al_a.name!r} vs {al_b.name!r}) "
                f"— never a substitution candidate")
        w.bind(al_a.asname or al_a.name, al_b.asname or al_b.name)


def _h_global(a, b, w: _AlphaCompare, strict: bool):
    """Equal SPELLING proves nothing about
    WHICH enclosing variable a `global`/`nonlocal` declares — two
    same-spelled declarations can resolve to different counterparts under
    the established outer-frame bijection (each side's own outer locals
    renamed independently), and differently-spelled declarations can
    still be the correct renamed counterpart. `lookup` performs the exact
    same free-vs-bound / consistency check a Name reference would (and,
    since a `global`/`nonlocal` statement must lexically precede any use
    of that name in the frame, this always runs before any Store/Load of
    it — establishing or confirming the mapping there, never later)."""
    if len(a.names) != len(b.names):
        raise _Drifted(
            f"global/nonlocal declaration differs ({a.names!r} vs "
            f"{b.names!r}) — never a substitution candidate")
    for na, nb in zip(a.names, b.names):
        if not w.lookup(na, nb) and na != nb:
            # not bound in any tracked frame on either side — a true
            # module-level global outside what this walk tracks; byte
            # equality is the only thing this can prove for it.
            raise _Drifted(
                f"global/nonlocal declaration differs ({na!r} vs {nb!r}) "
                f"— never a substitution candidate")


def _h_matchas(a, b, w: _AlphaCompare, strict: bool):
    _cmp(a.pattern, b.pattern, w, strict)
    if (a.name is None) != (b.name is None):
        raise _Drifted("differing match-capture presence")
    if a.name:
        w.bind(a.name, b.name)


def _h_matchstar(a, b, w: _AlphaCompare, strict: bool):
    if (a.name is None) != (b.name is None):
        raise _Drifted("differing match-capture presence")
    if a.name:
        w.bind(a.name, b.name)


def _cmp_class_target(ta, tb, w: _AlphaCompare, strict: bool):
    """One assignment target inside a class body's DIRECT statement list.
    A bare `Name` target is a class attribute — external, like a method
    name (the framework/caller reads it by that fixed spelling) — so a
    divergence there is a free-name substitution candidate, never a
    locally-bound rename. Anything else (tuple/attribute/subscript
    targets) falls back to the generic walk."""
    if type(ta) is not type(tb):
        raise _Drifted("differing class-attribute target shape")
    if isinstance(ta, ast.Name):
        if ta.id != tb.id:
            w.free_name("class_attr", ta.id, tb.id)
    else:
        _cmp(ta, tb, w, strict)


def _cmp_class_attr(a, b, w: _AlphaCompare, strict: bool):
    if isinstance(a, ast.Assign):
        if len(a.targets) != len(b.targets):
            raise _Drifted("differing assignment target count")
        for ta, tb in zip(a.targets, b.targets):
            _cmp_class_target(ta, tb, w, strict)
        _cmp(a.value, b.value, w, strict)
    else:                                            # ast.AnnAssign
        _cmp_class_target(a.target, b.target, w, strict)
        # The class-body annotation is a STRICT zone.
        # A class-level `field: TYPE` declares the field's TYPE, which is
        # behavior (a dataclass field's type drives its whole contract) — a
        # divergent type (`amount: int` vs `amount: str`, or `x: ClassVar[int]`
        # vs `x: int`) is real drift, NEVER a clean substitution point. Only
        # the VALUE may vary; the annotation compares strict regardless of the
        # caller's own `strict`, the same base-class/decorator reasoning
        # _h_classdef already applies to its bases.
        _cmp(a.annotation, b.annotation, w, True)
        _cmp(a.value, b.value, w, strict)


def _cmp_class_body(body_a: list, body_b: list, w: _AlphaCompare,
                    strict: bool):
    """The class body's DIRECT statement list — NOT lexically nested
    inside the class for name resolution (Python's class scope is not in
    the enclosing chain of its own methods), so this is walked
    statement-by-statement rather than via the generic scope machinery.
    A nested def/class is dispatched with its OWN name treated as free
    (see `_h_funcdef`'s `bind_name=False` / this module's docstring);
    every other statement's plain assignment targets are class
    attributes, likewise free (`_cmp_class_attr`)."""
    if len(body_a) != len(body_b):
        raise _Drifted("differing class-body statement count")
    for sa, sb in zip(body_a, body_b):
        if type(sa) is not type(sb):
            raise _Drifted(
                f"{type(sa).__name__} vs {type(sb).__name__} in class body")
        if isinstance(sa, (ast.FunctionDef, ast.AsyncFunctionDef)):
            _h_funcdef(sa, sb, w, strict, bind_name=False)
        elif isinstance(sa, ast.ClassDef):
            _h_classdef(sa, sb, w, strict, bind_name=False)
        elif isinstance(sa, (ast.Assign, ast.AnnAssign)):
            _cmp_class_attr(sa, sb, w, strict)
        else:
            _cmp(sa, sb, w, strict)


def _h_classdef(a: ast.ClassDef, b: ast.ClassDef, w: _AlphaCompare,
                strict: bool, bind_name: bool = True):
    """Bases, keywords and decorators are a STRICT zone (a different
    imported base class is different behavior, never alpha-noise and never
    a safe template hole — it changes the whole class's MRO). The class's
    own name binds like any other def when
    BIND_NAME (top-level dispatch); `bind_name=False` is for a NESTED
    class compared as a direct child of a class body — it mirrors
    `_h_funcdef`'s own `bind_name`. A nested `class Meta` or `class Config`
    must not bind its name as alpha-noise, because it is reached from
    outside as `Outer.Meta`/`Outer.Config` — an external,
    spelling-sensitive contract, exactly like a method's own name. BODY is
    walked by
    `_cmp_class_body`, not the generic scope machinery, because a method
    cannot see class-level names the way nested functions see their
    enclosing function's locals."""
    _cmp(a.bases, b.bases, w, True)
    _cmp(a.keywords, b.keywords, w, True)
    _cmp(a.decorator_list, b.decorator_list, w, True)
    if bind_name:
        w.bind(a.name, b.name)
    elif a.name != b.name:
        w.free_name("class_name", a.name, b.name)
    tp_a, tp_b = _ordered_type_params(a), _ordered_type_params(b)
    # this frame's ONLY locally-bound names are its PEP 695 type params —
    # the class body's own assignments/methods are NOT in the lexical
    # enclosing chain the way a function's locals are (a method cannot see
    # a class attribute by plain name), so unlike `_h_funcdef`/`_h_comp`
    # this must NOT pass the class's full `_scope_bindings` here.
    w.push_scope(set(tp_a), set(tp_b))
    try:
        _cmp_type_params(getattr(a, "type_params", None) or [],
                         getattr(b, "type_params", None) or [], w)
        _cmp_class_body(_strip_docstring(a.body), _strip_docstring(b.body),
                       w, strict)
    finally:
        w.pop_scope()


_NODE_HANDLERS = {
    "Name": _h_name,
    "Attribute": _h_attribute,
    "keyword": _h_keyword,
    "Constant": _h_constant,
    "FunctionDef": lambda a, b, w, s: _h_funcdef(a, b, w, s, True),
    "AsyncFunctionDef": lambda a, b, w, s: _h_funcdef(a, b, w, s, True),
    "Lambda": _h_lambda,
    "ListComp": _h_comp, "SetComp": _h_comp, "DictComp": _h_comp,
    "GeneratorExp": _h_comp,
    "ExceptHandler": _h_excepthandler,
    "Import": _h_import,
    "ImportFrom": _h_importfrom,
    "Global": _h_global,
    "Nonlocal": _h_global,
    "ClassDef": _h_classdef,
    "MatchAs": _h_matchas,
    "MatchStar": _h_matchstar,
    "NamedExpr": _h_namedexpr,
}


def classify_identity_pair(code_a: str, name_a: str, code_b: str,
                           name_b: str, kind: str = "function") -> dict:
    """Classify one pair `plan_merge` already found not byte-identical
    (after each side's own top-level name is blanked) into the
    rename-aware identity rung. CODE_A/CODE_B are one extracted unit's raw
    source each (`extract_unit`/`extract_def`/`extract_class`'s `code`);
    NAME_A/NAME_B its own top-level name at that site. KIND is "function"
    (def/async def) or "class", matching `plan_merge`'s own single-shape
    gate.

    Returns one of:
      {"rung": "alpha_equivalent"}
      {"rung": "parameterizable", "n": N,
       "substitutions": [{"kind", "a", "b"}, ...]}   # N discrete points
      {"rung": "genuinely_drifted", "reason": "..."}
      {"rung": "unmeasurable", "reason": "..."}

    This does NOT run either copy — it is a pure AST comparison. Sampled-
    behavior equality is never accepted as merge evidence; this function
    is how the rename rung stays inside that rule."""
    try:
        tree_a, tree_b = ast.parse(code_a), ast.parse(code_b)
    except SyntaxError as e:
        return {"rung": "unmeasurable",
                "reason": f"does not parse under this Python ({e})"}
    if len(tree_a.body) != 1 or len(tree_b.body) != 1:
        return {"rung": "unmeasurable",
                "reason": "extracted unit is not exactly one top-level "
                          "statement"}
    node_a, node_b = tree_a.body[0], tree_b.body[0]
    want = (ast.ClassDef,) if kind == "class" \
        else (ast.FunctionDef, ast.AsyncFunctionDef)
    if not isinstance(node_a, want) or not isinstance(node_b, want):
        return {"rung": "unmeasurable",
                "reason": f"extracted unit is not a {kind}"}

    w = _AlphaCompare()
    # the module-level frame: the unit's OWN top-level name binds here,
    # like any other def/class name binds in its enclosing scope — nothing
    # else is bound at this level, so it is the frame's whole bound set.
    w.push_scope({node_a.name}, {node_b.name})
    try:
        _cmp(node_a, node_b, w, False)
    except _Drifted as e:
        return {"rung": "genuinely_drifted", "reason": str(e)}
    finally:
        w.pop_scope()

    if not w.free_diffs:
        return {"rung": "alpha_equivalent"}

    # every substitution point must be a CONSISTENT, single-valued mapping
    # both directions — the same free name substituting for two different
    # names across the body is drift wearing a rename's clothes, not a
    # clean template hole.
    by_a: dict = {}
    by_b: dict = {}
    for d in w.free_diffs:
        key_a, key_b = (d["kind"], d["a"]), (d["kind"], d["b"])
        if key_a in by_a and by_a[key_a] != d["b"]:
            return {"rung": "genuinely_drifted",
                    "reason": f"free name `{d['a']}` substitutes for more "
                              f"than one name across the body "
                              f"({by_a[key_a]!r} and {d['b']!r}) — not a "
                              f"single discrete substitution point"}
        if key_b in by_b and by_b[key_b] != d["a"]:
            return {"rung": "genuinely_drifted",
                    "reason": f"free name `{d['b']}` is substituted from "
                              f"more than one name across the body "
                              f"({by_b[key_b]!r} and {d['a']!r}) — not a "
                              f"single discrete substitution point"}
        by_a[key_a] = d["b"]
        by_b[key_b] = d["a"]
    points = sorted({(d["kind"], d["a"], d["b"]) for d in w.free_diffs})
    return {"rung": "parameterizable", "n": len(points),
            "substitutions": [{"kind": k, "a": a, "b": b}
                              for k, a, b in points]}


def _classify_cluster_identity(members: list, kind: str, medoid: dict) -> dict:
    """The cluster-level rollup `plan_merge` calls: every OTHER member
    classified pairwise against MEDOID (the body plan_merge would adopt
    as the shared unit if this clears) — the cluster's rung is the WORST
    of its pairs (genuinely_drifted/unmeasurable > parameterizable >
    alpha_equivalent), because one drifted pair means the cluster is not
    provably one unit no matter how clean the rest are."""
    order = {"alpha_equivalent": 0, "parameterizable": 1,
            "genuinely_drifted": 2, "unmeasurable": 2}
    worst = {"rung": "alpha_equivalent"}
    pairs = []
    for mm in members:
        if mm is medoid:
            continue
        result = classify_identity_pair(
            medoid["block"]["code"], medoid["name"],
            mm["block"]["code"], mm["name"], kind=kind)
        pairs.append({"a": medoid["anchor"], "b": mm["anchor"], **result})
        if order[result["rung"]] > order[worst["rung"]]:
            worst = result
    worst = dict(worst)
    worst["pairs"] = pairs
    return worst


_IMMUTABLE_CONSTANT_TYPES = (str, bytes, int, float, complex, bool,
                             type(None), type(...))

_UNARY_IMMUTABLE_OPS = (ast.UAdd, ast.USub, ast.Invert, ast.Not)


def _provably_immutable(node) -> bool:
    """Whether this expression node PROVABLY evaluates to an immutable
    object, by inspection alone.

    An ALLOWLIST, deliberately. A BLOCKLIST naming the value kinds known to
    be mutable (List/Dict/Set/comprehension/Call) misses `slots = [1] + [2]`
    and `grid = [0] * 3`: each is an `ast.BinOp` at top level, a kind the
    list never names, composing a FRESH mutable list. Walking the value's
    subtree for a mutable LITERAL closes those two and still misses
    `slots = BASE + EXTRA`, where both operands are module-level lists and
    the subtree holds no literal to find. The weakness is structural, not a
    matter of naming one more node kind: a blocklist of unsafe shapes
    always has another hole; an allowlist of proven-safe shapes does not.

    True for exactly three shapes and nothing else:

      * `ast.Constant` holding str/bytes/int/float/complex/bool/None/
        Ellipsis — immutable by the language definition;
      * `ast.Tuple` EVERY element of which is itself provably immutable —
        the tuple is immutable but `(1, [2])` still shares the inner list;
      * `ast.UnaryOp` with +/-/~/not over a provably immutable operand —
        those four operators on such an operand return immutables.

    Everything else is False, INCLUDING shapes that are often immutable in
    practice: a `Name` or `Attribute` (what it is bound to cannot be
    proven), any `Call` — `frozenset(...)` is deliberately NOT special-cased,
    because proving a call returns an immutable means resolving the callee
    and that is not done here — any `BinOp`/`BoolOp`/`IfExp`, an f-string
    (`JoinedStr`), a `Starred` element, a lambda, a subscript, and every
    display or comprehension. False is not a claim the value IS mutable;
    it is the honest statement that it cannot be PROVEN not to be, which
    under a fail-closed wall is the same answer."""
    if isinstance(node, ast.Constant):
        return isinstance(node.value, _IMMUTABLE_CONSTANT_TYPES)
    if isinstance(node, ast.Tuple):
        return all(_provably_immutable(el) for el in node.elts)
    if isinstance(node, ast.UnaryOp) \
            and isinstance(node.op, _UNARY_IMMUTABLE_OPS):
        return _provably_immutable(node.operand)
    return False


_VALUE_KIND_WORDS = {
    "List": "list", "Dict": "dict", "Set": "set",
    "ListComp": "list comprehension", "SetComp": "set comprehension",
    "DictComp": "dict comprehension", "GeneratorExp": "generator expression",
    "Call": "call", "Attribute": "attribute reference",
    "Name": "name reference", "Subscript": "subscript expression",
    "BinOp": "computed expression", "BoolOp": "boolean expression",
    "UnaryOp": "unary expression", "IfExp": "conditional expression",
    "JoinedStr": "f-string", "Lambda": "lambda",
    "Starred": "starred expression",
    "Tuple": "tuple containing a non-constant element",
    "NamedExpr": "walrus assignment",
}


def _describe_value_kind(node) -> str:
    """A grammatical, plain-words noun phrase (its article included) for
    NODE's AST kind — 'a list', 'an attribute reference', 'a call' — for a
    user-facing refusal sentence. `type(node).__name__` is the PARSER's own
    internal class
    name, not English: 'Attribute' would produce the ungrammatical "a Attribute",
    and 'List' would read as the tool's node-kind label rather than the
    language's `list`. `_VALUE_KIND_WORDS` names every shape
    `_provably_immutable` can return False for; anything unlisted falls
    back to its lowercased AST name — plainer, but still grammatical rather
    than silently wrong."""
    word = _VALUE_KIND_WORDS.get(type(node).__name__,
                                  type(node).__name__.lower())
    return f"an {word}" if word[0] in "aeiou" else f"a {word}"


def _assign_target_names(target) -> list:
    """Every class attribute name this assignment target binds — a plain
    `Name`, or the names inside a tuple/list unpacking (`x, y = ...`),
    which binds class attributes exactly as a simple target does and which
    an `isinstance(t, ast.Name)` filter alone would drop on the floor. A
    target that is neither (an `Attribute` or `Subscript`, which writes
    into some OTHER object rather than binding a class attribute) yields no
    names and is left to its own finding class."""
    if isinstance(target, ast.Name):
        return [target.id]
    if isinstance(target, ast.Starred):
        return _assign_target_names(target.value)
    if isinstance(target, (ast.Tuple, ast.List)):
        return [n for el in target.elts for n in _assign_target_names(el)]
    return []


def _starred_target_names(target) -> list:
    """The names inside TARGET that are bound through an `ast.Starred`
    element — `a, *rest = ...` -> `["rest"]`, `a, (b, *c) = ...` ->
    `["c"]`. A starred target ALWAYS
    binds a fresh, independently-mutable `list` — that is what `*` in an
    unpacking target means in the language, unconditionally — no matter how
    immutable the assigned VALUE is. `_assign_target_names` already walks
    into `ast.Starred` to collect the bound name for the general case, but
    `_provably_immutable` only ever inspects the value, so
    `a, *rest = (1, 2, 3)` (value: a tuple of constants, provably immutable)
    would sail through with `rest` unexamined. This is the other half of
    that walk: which of the bound names came from a `*`, so the caller can
    refuse regardless of the value's own immutability."""
    if isinstance(target, ast.Starred):
        return _assign_target_names(target.value)
    if isinstance(target, (ast.Tuple, ast.List)):
        return [n for el in target.elts for n in _starred_target_names(el)]
    return []


def _unprovable_method_default(fdef):
    """The (method name, parameter name, node-kind) of the first parameter
    default on FDEF whose value is not provably immutable, or None. Python
    evaluates a default expression
    exactly ONCE — at class-body (or module) execution time, the moment the
    `def` statement runs — and stores the result on the function object
    itself; every call that omits the argument reuses that SAME object.
    `def add(self, v, into=[])` is therefore class-level (or module-level)
    mutable state precisely the way `_registry = {}` is, even though it is
    not an assignment statement at all: a def is no assignment, but its
    defaults are state.

    Covers every parameter kind that can carry a default: positional
    (`args.posonlyargs + args.args`, right-aligned against `args.defaults`
    exactly as Python itself pairs them) and keyword-only (`args.kw_defaults`
    pairs 1:1 with `args.kwonlyargs`; a `None` entry means THAT keyword-only
    parameter has no default at all, not a `None` default, and is skipped)."""
    args = fdef.args
    positional = args.posonlyargs + args.args
    n = len(args.defaults)
    paired = list(zip(positional[len(positional) - n:], args.defaults))
    paired += [(a, d) for a, d in zip(args.kwonlyargs, args.kw_defaults)
               if d is not None]
    for arg, default in paired:
        if not _provably_immutable(default):
            return fdef.name, arg.arg, _describe_value_kind(default)
    return None


def _outer_object_write_names(target) -> list:
    """Every Attribute/Subscript writing site inside TARGET, as unparsed
    source text — a target element that writes into some object OTHER than
    a class attribute binding (`sys.registry = ...`, the starred
    `a, *sys.argv = (1, 2, 3)`) — found wherever `_assign_target_names`
    itself documents leaving it "to its own finding class". Hoisting a class
    whose body performs such a write turns a write that ran ONCE PER SITE
    into a write that runs once, in the shared module — the same
    once-vs-many hazard `_unprovable_class_state` already refuses for a
    class attribute binding, just aimed outward instead of inward."""
    if isinstance(target, (ast.Attribute, ast.Subscript)):
        return [ast.unparse(target)]
    if isinstance(target, ast.Starred):
        return _outer_object_write_names(target.value)
    if isinstance(target, (ast.Tuple, ast.List)):
        return [n for el in target.elts for n in _outer_object_write_names(el)]
    return []


def _class_body_stmts(body: list):
    """Every statement in BODY that runs at class-body-EXECUTION time,
    peeled out from underneath any `for`/`while`/`if`/`with`/`try` control
    flow wrapped around it — plus those wrapping compound statements
    themselves, so a caller can still inspect a `for`/`with` statement's
    OWN target-binding shape. The class body is not a new scope: an
    assignment inside `if TYPE_CHECKING: ...` or a `try:/except:` fallback
    binds a class attribute exactly the way one at the top of the body
    does, so control flow around it is not a hiding place from this wall.

    A nested `ClassDef`'s OWN body is deliberately NOT descended into — it
    is a distinct class with its own state, already refused categorically,
    downstream, by `class_characterization_wall` ("contains a nested
    class") — this wall staying silent about a nested class's *contents*
    is that other wall's job, not a hole in this one."""
    for stmt in body:
        yield stmt
        if isinstance(stmt, (ast.For, ast.AsyncFor, ast.While, ast.If)):
            yield from _class_body_stmts(stmt.body)
            yield from _class_body_stmts(stmt.orelse)
        elif isinstance(stmt, (ast.With, ast.AsyncWith)):
            yield from _class_body_stmts(stmt.body)
        elif isinstance(stmt, ast.Try):
            yield from _class_body_stmts(stmt.body)
            for handler in stmt.handlers:
                yield from _class_body_stmts(handler.body)
            yield from _class_body_stmts(stmt.orelse)
            yield from _class_body_stmts(stmt.finalbody)


_UNPROVABLE_TAIL = ("v0 proves immutability only for constants, tuples of "
                     "them, and +/-/~/not over them) — merging would share "
                     "one mutable object across every site, so a mutation "
                     "at one site leaks to the others; v0 refuses until a "
                     "no-cross-site-state-leak pin exists")


def _unprovable_class_state(cnode):
    """A plain-words refusal reason for the first piece of class-body state
    that cannot be proven safe to hoist, or None. Implemented as an allowlist
    (see `_provably_immutable`); it covers starred targets and method
    defaults, and state bound by for/while/with/try control flow, a bare
    walrus expression, and a write into an OUTER object.

    Every source of shared class-level state this proves unsafe:

      * a class-body ASSIGNMENT (`_registry = {}`), an ANNOTATED assignment
        (`_registry: dict = {}`), or a bare WALRUS expression statement
        (`(_registry := {})`) — including one nested inside `for`/`while`/
        `if`/`with`/`try` control flow (`_class_body_stmts`);
      * a STARRED unpacking target within one of the above, or within a
        `for`/`with...as` target (`first, *rest = ...`, `for x, *xs in
        ...`, `with cm() as (x, *xs):`) — a star ALWAYS binds a fresh list
        regardless of the assigned value's own provable immutability;
      * a plain `for`/`with...as` target NAME — it persists after the
        loop/block bound to whichever value ran last, which is not
        evaluated, so it is treated as unprovable outright;
      * a METHOD DEFAULT (`def add(self, into=[]):`) — see
        `_unprovable_method_default` for why this is class-level state too;
      * an assignment (plain or starred) whose target writes into an
        object the class does NOT own — `sys.registry = []`,
        `a, *sys.argv = (...)` — see `_outer_object_write_names`; the
        hazard here is write FREQUENCY (once-per-site becoming
        once-shared), not the written value's mutability, so this refuses
        regardless of whether that value is itself provably immutable.

    Bare annotations (no value) bind no object at class scope. A nested
    `ClassDef`'s own body, and a method's own BODY (which runs per-call,
    not at class-definition time), are both left to their own finding
    classes — see `_class_body_stmts`."""

    def mutable(subject, kindname):
        return (f"{subject} is not provably immutable (its value is "
                f"{kindname}; {_UNPROVABLE_TAIL}")

    def outer_write(subject, target_text):
        return (f"{subject} writes into `{target_text}`, an object the "
                f"class does not own, not a class attribute binding — "
                f"hoisting would turn a write that runs once PER SITE "
                f"today into a write that runs once, shared, in the new "
                f"module; v0 refuses until a no-cross-site-state-leak pin "
                f"exists")

    for stmt in _class_body_stmts(cnode.body):
        if isinstance(stmt, ast.Assign):
            outer = [n for t in stmt.targets
                     for n in _outer_object_write_names(t)]
            if outer:
                return outer_write("a class-body assignment", outer[0])
            names = [n for t in stmt.targets
                     for n in _assign_target_names(t)]
            star_names = [n for t in stmt.targets
                          for n in _starred_target_names(t)]
            value = stmt.value
        elif (isinstance(stmt, ast.AnnAssign) and stmt.value is not None
                and isinstance(stmt.target, ast.Name)):
            names, star_names, value = [stmt.target.id], [], stmt.value
        elif (isinstance(stmt, ast.Expr)
                and isinstance(stmt.value, ast.NamedExpr)
                and isinstance(stmt.value.target, ast.Name)):
            names = [stmt.value.target.id]
            star_names, value = [], stmt.value.value
        elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            bad = _unprovable_method_default(stmt)
            if bad:
                method, param, kindname = bad
                return mutable(
                    f"method `{method}`'s parameter `{param}` default",
                    kindname)
            continue
        elif isinstance(stmt, (ast.For, ast.AsyncFor)):
            outer = _outer_object_write_names(stmt.target)
            if outer:
                return outer_write("a class-level `for` loop target",
                                    outer[0])
            star = _starred_target_names(stmt.target)
            if star:
                return mutable(f"class-level `for` loop target `{star[0]}`",
                               "a list")
            plain = _assign_target_names(stmt.target)
            if plain:
                return mutable(
                    f"class-level `for` loop target `{plain[0]}`",
                    "a for-loop-bound value")
            continue
        elif isinstance(stmt, (ast.With, ast.AsyncWith)):
            with_targets = [item.optional_vars for item in stmt.items
                            if item.optional_vars is not None]
            outer = [n for t in with_targets
                     for n in _outer_object_write_names(t)]
            if outer:
                return outer_write("a class-level `with...as` target",
                                    outer[0])
            star = [n for t in with_targets
                    for n in _starred_target_names(t)]
            if star:
                return mutable(
                    f"class-level `with...as` target `{star[0]}`", "a list")
            plain = [n for t in with_targets
                     for n in _assign_target_names(t)]
            if plain:
                return mutable(
                    f"class-level `with...as` target `{plain[0]}`",
                    "a context-manager-bound value")
            continue
        else:
            continue
        if star_names:
            return mutable(f"class-level assignment `{star_names[0]}`",
                           "a list")
        if names and not _provably_immutable(value):
            return mutable(f"class-level assignment `{names[0]}`",
                           _describe_value_kind(value))
    return None


def _import_full_targets(lines: list) -> set:
    """The set of FULL dotted module paths the given (already absolute)
    hoist import statements TARGET — `from pkg.sub import X` -> `pkg.sub`,
    `import a.b` -> `a.b`. The full dotted path is used, not just the
    top-level root — see `_pkg_overlaps` for why one leading segment is not
    enough. Relative
    imports (level > 0) are only produced for same-directory clusters, which
    the cross-package cycle gate never reaches, so they need no resolution
    here."""
    targets: set = set()
    for line in lines:
        try:
            tree = ast.parse(line)
        except SyntaxError:
            continue
        for node in tree.body:
            if isinstance(node, ast.ImportFrom) and node.level == 0 \
                    and node.module:
                targets.add(node.module)
            elif isinstance(node, ast.Import):
                for al in node.names:
                    targets.add(al.name)
    return targets


def _pkg_overlaps(target: str, member_pkg: str) -> bool:
    """Whether importing dotted module `target` reaches INTO `member_pkg` —
    the same package, or either one nested inside the other.

    Both directions count, because importing any submodule executes its
    parent packages' `__init__.py` on the way: importing
    `pkg_b.base` runs `pkg_b/__init__.py`, and importing `pkg_b` runs the
    same file, which in real code re-exports from its own siblings. So a
    target at, above, or below a member's package is an edge into that
    member's package either way.

    Comparing the FULL dotted paths is what makes the cycle gate usable at
    all. Comparing only each path's FIRST segment is sound in a
    two-package toy repo and catastrophic in a monorepo: in a
    `lanternwork`-shaped tree EVERY member and EVERY plausible hoist
    import share the segment `lanternwork`, so the gate would refuse
    `from lanternwork.core import LanternApp` — an ordinary framework
    import, in no member's package — as if it were an inbound edge.
    Full-path comparison
    keeps every genuine inbound edge (the cross-package cycle still refuses
    in BOTH lanes) and drops the false ones.

    Still an approximation, and named as one: it is a DIRECT-edge gate. The
    gate does not follow `lanternwork.core`'s own imports to prove no transitive
    path returns to a member, which is the documented reachability limit of
    the whole gate."""
    return (target == member_pkg
            or target.startswith(member_pkg + ".")
            or member_pkg.startswith(target + "."))


def plan_merge(cluster: dict, repo: Path) -> dict:
    """Deterministic consolidation plan, or an honest refusal."""
    repo = Path(repo)
    members = []
    for m in cluster["members"]:
        p = repo / m["file"]
        if not p.exists():
            return {"ok": False,
                    "reason": f"member file missing: {m['file']}"}
        try:
            text = p.read_text(encoding="utf-8")
        except UnicodeDecodeError as e:
            # A strict UTF-8 read with no
            # try/except would let a legal-but-non-UTF-8 Python file (a PEP
            # 263 coding cookie, e.g. cp1252) escape as a raw
            # UnicodeDecodeError traceback out of the CLI's top level,
            # breaking plan_merge's "refuse in plain words, never a
            # traceback" discipline. The scan side already reads
            # such files leniently (errors="replace"); this only needs to
            # refuse honestly, not decode them.
            return {"ok": False,
                    "reason": f"{m['file']} is not valid UTF-8 ({e}) — v0 "
                              f"cannot inspect it; needs human-reviewed "
                              f"adaptation"}
        try:
            name, block = _resolve_member_unit(text, m["anchor"],
                                                m.get("line"))
        except UnparseableSource as e:
            return {"ok": False,
                    "reason": f"{m['file']} does not parse under this "
                              f"Python ({e}) — v0 cannot inspect it; "
                              f"needs human-reviewed adaptation"}
        except AmbiguousAnchor as e:
            return {"ok": False,
                    "reason": f"{m['file']}::"
                              f"{m['anchor'].split('::')[-1]} is ambiguous "
                              f"({e}) — needs human-reviewed adaptation"}
        if block is None:
            return {"ok": False,
                    "reason": f"v0 scope: {m['anchor']} is not a module-level "
                              f"function def or class def; nested and prose "
                              f"anchors need human-reviewed adaptation"}
        members.append({**m, "name": name, "block": block})

    # one cluster, one shape: a cluster whose members are
    # a class at one site and a function at another is not one unit, and
    # saying so up front is honester than letting the drift gate blame the
    # copies for "drifting apart beyond their names".
    kinds = {mm["block"]["kind"] for mm in members}
    if len(kinds) > 1:
        where = ", ".join(f"{mm['file']}::{mm['name']} is a "
                          f"{mm['block']['kind']}" for mm in members)
        return {"ok": False,
                "reason": f"this cluster mixes a class and a function across "
                          f"its sites ({where}) — they are not one unit; "
                          f"refusing to merge"}
    kind = kinds.pop()
    medoid = next((mm for mm in members
                   if mm["anchor"] == cluster.get("medoid")), members[0])

    norms = {normalize_def(mm["block"]["code"], mm["name"])
             for mm in members}
    if len(norms) > 1:
        # not byte-identical after each side's own name is blanked —
        # before refusing outright, check whether the drift is PROVABLY
        # nothing but a bound-name rename (never sampled-behavior
        # equality; a pure, deterministic AST comparison).
        classification = _classify_cluster_identity(members, kind, medoid)
        rung = classification["rung"]
        if rung == "parameterizable":
            points = ", ".join(
                f"`{s['a']}`->`{s['b']}`"
                for p in classification["pairs"]
                if p["rung"] == "parameterizable"
                for s in p.get("substitutions", []))
            return {"ok": False,
                    "reason": "the copies are alpha-equivalent except for "
                              f"free-name substitutions ({points}) — "
                              "`ambit merge --parameterized` can propose a "
                              "shared form for a human to ratify (it takes "
                              "only undecorated `async def` copies in one "
                              "directory, and says why when it refuses); "
                              "this literal path refuses to merge"}
        if rung == "alpha_equivalent":
            # An alpha-equivalent pair can
            # still rename PARAMETER names, which are a caller-visible
            # keyword contract — the only executable shape this literal
            # path knows is aliasing every site straight to the medoid's
            # own def (`from shared import canonical as site_name`), which
            # would silently replace a non-medoid site's own parameter
            # spelling. The case is reachable, not hypothetical: a
            # cluster such as calc_total/compute_sum plus one ordinary
            # keyword caller of compute_sum — the merge would go green
            # and the caller would crash with TypeError. A bound-rename
            # proof alone never merges; this rung is measured and reported,
            # and the parameterized path refuses it too, since the copies have
            # no free-name difference for a parameter to carry.
            return {"ok": False,
                    "reason": "the copies are alpha-equivalent (identical "
                              "after a bound-name renaming of parameters, "
                              "locals and comprehension vars) — but a "
                              "renamed parameter is still a caller-visible "
                              "keyword name, and v0's only executable path "
                              "here is aliasing each site straight to the "
                              "medoid, which would silently replace that "
                              "site's own parameter spelling for any "
                              "keyword caller; v0 never merges on a "
                              "bound-rename proof alone, and no command "
                              "merges these copies; refusing to merge"}
        return {"ok": False,
                "reason": "the copies are not identical (they have "
                          "drifted apart beyond their names) — v0 "
                          "consolidates only byte-identical bodies; "
                          "drifted copies need human-reviewed adaptation "
                          "first"}

    free_names = []
    # The portability gate parses the consolidated
    # unit's OWN source to read its free names. A parse that fails from ANY
    # cause, or yields an empty body, would skip the gate and green-light a
    # hoist of a body whose free names were never vetted (a class
    # referencing a global its new module will not have). A parse failure
    # (SyntaxError; ValueError for a source string with embedded null
    # bytes; RecursionError for a pathologically deep expression) or an
    # empty body therefore refuses in plain words rather than proceeding
    # un-gated, and never escapes plan_merge as a RAW TRACEBACK — the one
    # thing the refuse-in-plain-words law forbids. A form feed above the def
    # is handled at the extractor.
    try:
        body_tree = ast.parse(members[0]["block"]["code"])
    except (SyntaxError, ValueError, RecursionError) as e:
        return {"ok": False,
                "reason": f"the consolidated unit's own source does not "
                          f"re-parse ({e}) — v0 cannot vet its free names for "
                          f"portability, so it refuses rather than hoisting "
                          f"an un-gated body; needs human-reviewed adaptation"}
    if not body_tree.body:
        return {"ok": False,
                "reason": "the consolidated unit's own source parsed to an "
                          "empty body — v0 cannot vet its free names for "
                          "portability; refusing rather than hoisting an "
                          "un-gated body"}
    if body_tree is not None and body_tree.body:
        # the PORTABILITY gate applies to the WHOLE class body — base
        # classes, decorators, class-level annotations and assignments and
        # every method's own free names are ALL names the hoisted class
        # will look up in its new module. A class inheriting a
        # same-named but genuinely different base at each site is the same
        # free-name hazard in class form, and this is what refuses it.
        free_names = (_class_free_names(body_tree.body[0]) if kind == "class"
                      else _free_names(body_tree.body[0]))
    hoist_lines = []
    if free_names:
        resolution = _resolve_free_names(free_names, members, repo)
        if resolution.get("reason"):
            return {"ok": False, "reason": resolution["reason"]}
        hoist_lines = resolution["import_lines"]

    if kind == "class":
        cnode = body_tree.body[0]
        # The class-state wall is an allowlist (see
        # `_unprovable_class_state`'s own docstring for the full list): a
        # class carrying class-level state that is not provably immutable is
        # TWO independently-mutable class objects today; hoisting unifies
        # them into one, so a mutation at one site silently leaks to the
        # other. The question asked of each value is "can the check PROVE
        # this value immutable?", and anything that cannot be proven
        # refuses. The reverse question, "is this value one of the kinds
        # known to be mutable?", fails: `slots = [1] + [2]` is mutable yet
        # is no known mutable kind. Constants, tuples of them, +/-/~/not
        # over them, bare annotations and constant-defaulted methods still
        # merge; see
        # `_provably_immutable` for why a blocklist here cannot be closed.
        unprovable = _unprovable_class_state(cnode)
        if unprovable:
            return {"ok": False, "reason": unprovable}

    if kind != "class":
        # The function-lane twin of the class-state wall: a plain top-level
        # function's mutable default is the exact
        # same hazard a class-level assignment is — Python evaluates the
        # default once, at `def`-execution time, and stores it on the
        # function object itself, which hoisting would turn into ONE shared
        # function object across every site. The class-state wall above
        # runs only inside `if kind == "class":`, so this check is what
        # inspects a function's own defaults; see
        # `_unprovable_method_default`, which this reuses unchanged (a
        # module-level `def` and a class-body `def` evaluate their defaults
        # the same way).
        fdef = body_tree.body[0]
        bad = _unprovable_method_default(fdef)
        if bad:
            name, param, kindname = bad
            return {"ok": False,
                    "reason": f"parameter `{param}` default on `{name}` is "
                              f"not provably immutable (its value is "
                              f"{kindname}; v0 proves immutability only for "
                              f"constants, tuples of them, and +/-/~/not "
                              f"over them) — Python evaluates a default "
                              f"once, at def time, and stores it on the "
                              f"function object itself, so hoisting would "
                              f"share ONE mutable default across every "
                              f"site; v0 refuses until a "
                              f"no-cross-site-state-leak pin exists"}

    # This gate runs for both lanes: a cross-package hoist whose shared
    # module must import
    # BACK into a member package introduces a new inbound import edge, while
    # every member now imports the shared module — the two directions that
    # can close an import cycle and make the merged code ImportError at
    # runtime. A full import-graph reachability check is not run, so the
    # gate fails closed on that shape. Nothing about the cycle is
    # class-specific: a hoisted FUNCTION closes exactly the same loop, so
    # the check runs for both kinds (function and class), after the
    # class-only wall above so the class lane's refusal ORDER and wording
    # stay as they are.
    # Every member's OWN package is checked, members[0]'s included. The
    # shared module lands beside members[0], so an import back into THAT
    # directory looks harmless — but when members[0] is the package's
    # `__init__.py` (a common package shape), importing any
    # module under it executes members[0], which by then imports the shared
    # module: the same loop, one hop shorter. No member is exempt.
    member_pkgs = {".".join(Path(mm["file"]).parent.parts)
                   for mm in members if Path(mm["file"]).parent.parts}
    member_dirs_now = {Path(mm["file"]).parent.as_posix()
                       for mm in members}
    if len(member_dirs_now) > 1 and member_pkgs:
        import_targets = _import_full_targets(hoist_lines)
        inbound = {pkg for pkg in member_pkgs
                   if any(_pkg_overlaps(t, pkg) for t in import_targets)}
        if inbound:
            return {"ok": False,
                    "reason": f"cross-package {kind} hoist would make the "
                              f"shared module import back into member "
                              f"{count_word(len(inbound), 'package', 'packages')} "
                              f"{sorted(inbound)} while every "
                              f"member imports the shared module — a new "
                              f"inbound import edge that can close an "
                              f"import cycle (ImportError at runtime). v0 "
                              f"cannot prove the cycle is absent, so it "
                              f"refuses this hoist; needs human-reviewed "
                              f"adaptation"}

    canonical = medoid["name"]
    first_dir = Path(members[0]["file"]).parent.as_posix()
    shared_rel = (f"{first_dir}/ambit_shared_{cluster['id']}.py"
                  if first_dir != "." else f"ambit_shared_{cluster['id']}.py")
    # The consolidation import must be VALID PYTHON where it lands (a
    # false-green hazard: "WEB-INF" in a dotted path is a SyntaxError
    # the moment the edited script actually runs). Dotted path only when
    # every segment is an identifier; one shared directory earns a sibling
    # import (how sibling scripts resolve at runtime); otherwise refuse.
    segments = Path(shared_rel).with_suffix("").parts
    member_dirs = {Path(mm["file"]).parent.as_posix() for mm in members}
    def _importable(seg: str) -> bool:
        # isidentifier() alone passes Python KEYWORDS ('class', 'for') —
        # a dir named like one would produce an unparseable import that
        # fails buried in step 4 instead of refusing up front.
        return seg.isidentifier() and not keyword.iskeyword(seg)

    dir_segments = Path(first_dir).parts if first_dir != "." else ()
    if len(member_dirs) == 1 and dir_segments \
            and all(_importable(seg) for seg in dir_segments):
        # every copy sits in ONE package directory and the shared unit
        # lands beside them: a RELATIVE import resolves in every universe
        # the site itself is importable from (the gate's root-anchored
        # src.reports.weekly AND the repo's own reports.weekly). A
        # root-dotted form resolves only from the repo root — the gate
        # would stay green while the scanned repo's own entrypoint breaks
        # with ModuleNotFoundError.
        shared_mod = "." + Path(shared_rel).stem
    elif len(member_dirs) == 1:
        # top-level sites, or a directory that is not a Python identifier
        # (WEB-INF): sibling import, the way scripts there resolve each
        # other at runtime
        shared_mod = Path(shared_rel).stem
    elif all(_importable(seg) for seg in segments):
        # copies span directories: the root-anchored dotted path is the
        # only expressible form — a documented limitation (the quickstart doc
        # scopes what the gate's green covers)
        shared_mod = _module_of(shared_rel)
    else:
        bad = [seg for seg in segments if not seg.isidentifier()]
        return {"ok": False,
                "reason": f"cannot express a valid Python import for the "
                          f"consolidation: path "
                          f"{count_word(len(bad), 'segment', 'segments')} "
                          f"{bad!r} "
                          f"{count_word(len(bad), 'is not an identifier', 'are not identifiers')}"
                          f" and the copies span directories "
                          f"({sorted(member_dirs)}) — needs human-reviewed "
                          f"adaptation"}
    # every free name the body needs was already proven portable above —
    # hoist those import/assignment statements alongside the def itself,
    # so the shared unit is not "dead on arrival" for referencing a name
    # nothing in its own module defines (the false-green class this gate
    # closes: a hoist that carries the def but none of its globals).
    hoist_block = ("\n".join(hoist_lines) + "\n\n\n") if hoist_lines else ""
    if kind == "class":
        # `class Foo:` has no parens at all, so the def-shaped rewrite
        # pattern never matches a base-less class — the name token is what
        # is renamed, once, on the class statement itself
        canonical_code = re.sub(rf"\bclass {re.escape(medoid['name'])}\b",
                                f"class {canonical}",
                                medoid["block"]["code"], count=1)
    else:
        canonical_code = re.sub(rf"\bdef {re.escape(medoid['name'])}\(",
                                f"def {canonical}(", medoid["block"]["code"])
    shared_code = (f'"""One shared unit for duplicate cluster '
                   f'{cluster["id"]} — consolidated by AmbitGraph under the '
                   f'four-step safety sequence."""\n\n\n'
                   + hoist_block + canonical_code + "\n")

    edits = []
    for mm in members:
        imp = (f"from {shared_mod} import {canonical}"
               if mm["name"] == canonical else
               f"from {shared_mod} import {canonical} as {mm['name']}")
        edits.append({"file": mm["file"], "name": mm["name"],
                      "start": mm["block"]["start"],
                      "end": mm["block"]["end"], "replacement": imp})

    # Two cluster members can resolve to the SAME
    # physical unit (a scan emitting one anchor twice, or two anchor chains
    # that verify to one def). apply_merge groups edits by file and splices
    # each in turn — so two edits over the identical [start, end) span
    # would splice the region TWICE, and the second splice would eat the
    # lines FOLLOWING the unit: a silent corruption behind a green diff. Emit ONE
    # edit per (file, start, end) — the replacement import is identical, so
    # de-duplication loses nothing. A genuine PARTIAL overlap (distinct
    # spans that intersect — impossible for two module-level units, but
    # never merge-corrupt on the strength of that) is refused in plain words
    # rather than spliced.
    deduped, by_span = [], {}
    for e in edits:
        key = (e["file"], e["start"], e["end"])
        if key in by_span:
            if by_span[key]["replacement"] != e["replacement"]:
                return {"ok": False,
                        "reason": f"two members resolve to the same unit "
                                  f"{e['file']} lines {e['start'] + 1}-"
                                  f"{e['end']} but would rewrite it to "
                                  f"different imports — refusing to splice "
                                  f"one span twice"}
            continue                       # identical duplicate — one edit
        by_span[key] = e
        deduped.append(e)
    by_file_spans: dict = {}
    for e in deduped:
        by_file_spans.setdefault(e["file"], []).append((e["start"], e["end"]))
    for file, spans in by_file_spans.items():
        spans.sort()
        for (s1, e1), (s2, e2) in zip(spans, spans[1:]):
            if s2 < e1:                    # a real partial overlap
                return {"ok": False,
                        "reason": f"two members of this cluster map to "
                                  f"overlapping spans in {file} "
                                  f"(lines {s1 + 1}-{e1} and {s2 + 1}-{e2}) "
                                  f"— refusing to splice overlapping edits"}
    edits = deduped

    # disclosed, never silent: a
    # cross-directory cluster creates a NEW import edge — sites in other
    # package directories now execute the medoid's directory at import
    # time, coupling components that previously had no dependency on each
    # other. Revertible (the patch undoes it), but the report must say so.
    return {"ok": True, "cluster_id": cluster["id"], "canonical": canonical,
            "kind": kind,
            "shared_module": shared_rel, "shared_module_import": shared_mod,
            "shared_code": shared_code, "edits": edits,
            "cross_directory_import": len(member_dirs) > 1,
            "members": [{"anchor": mm["anchor"], "file": mm["file"],
                         "name": mm["name"], "line": mm.get("line"),
                         "kind": mm["block"]["kind"],
                         "is_async": mm["block"].get("is_async", False)}
                        for mm in members]}


def _wrong_lane(member: dict, want: str):
    """Refuse a member the wrong characterization lane was handed. The CLI
    routes by `plan["kind"]`, but every recorder is
    also the last layer before executing the code under test and must not trust
    its callers: running a CLASS body through the function loader (or a
    function through instantiate-and-exercise) is a crash at best and a
    meaningless pin at worst. Returns a refusal dict, or None."""
    got_kind = member.get("kind", "function")    # a kind word, not a count
    if got_kind == want:
        return None
    lane = ("record_class_outputs" if got_kind == "class"
            else "record_outputs / record_async_outputs")
    return {"ok": False,
            "reason": f"v0 scope: {member['file']}::{member['name']} is a "
                      f"{got_kind}, not a {want} — {got_kind} clusters ride {lane}; "
                      f"refusing to characterize it on the wrong path"}


def _load_fn_from_source(code: str, name: str):
    ns = {}
    exec(compile(code, f"<{name}>", "exec"), ns)      # noqa: S102 — the
    # executor's whole purpose is running the function under test
    return ns[name]


def record_outputs(plan: dict, repo: Path, inputs: list) -> dict:
    """Run every copy on every proposed input and PIN the observed outputs.
    All copies must agree — disagreement means they are not one unit and the
    merge is refused. The pinned outputs become the test expectations.

    Defense-in-depth: re-extraction and compilation
    degrade in plain words here too, the same "refuse before guessing"
    posture as every other scope refusal in this module — never a raw
    traceback out of the CLI's top level. extract_def keeps both branches
    below from firing on an unchanged file, but a site
    file can still change between plan_merge and record_outputs (the file
    no longer defines the function at all, or no longer parses at all under
    this Python — kept distinct from "could not be
    re-extracted" the same honest way plan_merge does), and this is the
    last layer before executing the code under test — it must not trust its own
    callers.

    Also refuses an EMPTY input list outright:
    zero sampled inputs pins zero behavior, so "ok" with no samples is a
    false green regardless of which caller got here with an empty list —
    the CLI's --inputs file, a --journal record, or direct API use.
    """
    if not inputs:
        return {"ok": False,
                "reason": "no input samples to characterize on — an empty "
                          "input list pins zero behavior; refusing rather "
                          "than reporting a false green"}
    repo = Path(repo)
    fns = []
    for mm in plan["members"]:
        wrong = _wrong_lane(mm, "function")
        if wrong:
            return wrong
        text = (repo / mm["file"]).read_text(encoding="utf-8")
        try:
            block = extract_def(text, mm["name"], hint_line=mm.get("line"))
        except UnparseableSource as e:
            return {"ok": False,
                    "reason": f"v0 scope: {mm['file']} does not parse under "
                              f"this Python ({e}) — refusing rather than "
                              f"guessing; needs human-reviewed adaptation"}
        except AmbiguousAnchor as e:
            return {"ok": False,
                    "reason": f"v0 scope: {mm['file']}::{mm['name']} is "
                              f"ambiguous on re-extraction ({e}) — refusing "
                              f"rather than guessing; needs human-reviewed "
                              f"adaptation"}
        if block is None:
            return {"ok": False,
                    "reason": f"v0 scope: {mm['file']}::{mm['name']} could "
                              f"not be re-extracted from the working copy — "
                              f"refusing rather than guessing; needs "
                              f"human-reviewed adaptation"}
        try:
            fn = _load_fn_from_source(block["code"], mm["name"])
        except SyntaxError as e:
            return {"ok": False,
                    "reason": f"v0 scope: {mm['file']}::{mm['name']} "
                              f"extracted as code that does not compile "
                              f"({e}) — refusing rather than guessing; "
                              f"needs human-reviewed adaptation"}
        except NameError as e:
            # fail-closed:
            # a decorator or an annotation is a def-time-evaluated
            # expression exactly like a parameter default (the mutable-default
            # wall's own subject), but plan_merge's free-name resolution only proves
            # such a name PORTABLE for the final hoisted module — it is
            # never injected here, because `_load_fn_from_source` execs the
            # re-extracted def ALONE, in an empty namespace, to pin real
            # behavior on real inputs (unlike the async lane's stub
            # execution, this must run the actual decorator/annotation
            # expression, so stubbing them out is not an option). An
            # undefined decorator/annotation name would otherwise reach here
            # as a raw NameError, in direct contradiction of this function's
            # own "never a raw traceback out of the CLI's top level"
            # promise — so it refuses honestly, the same scope shape
            # every other re-extraction gap in this function uses.
            return {"ok": False,
                    "reason": f"v0 scope: {mm['file']}::{mm['name']} could "
                              f"not be characterized in isolation ({e}) — "
                              f"a decorator or an annotation is evaluated "
                              f"at def time and references a name only the "
                              f"site module defines (typically an import); "
                              f"v0 does not resolve those before pinning "
                              f"outputs — refusing rather than guessing; "
                              f"needs human-reviewed adaptation"}
        fns.append((mm, fn))

    pinned = []
    for args in inputs:
        outs = []
        for mm, fn in fns:
            try:
                outs.append(repr(fn(*args)))
            except Exception as e:                     # pinned as behavior too
                outs.append(f"raises {type(e).__name__}: {e}")
        if len(set(outs)) > 1:
            return {"ok": False,
                    "reason": f"copies disagree on input {args!r}: {outs} — "
                              f"they are not one unit; refusing to merge"}
        pinned.append({"args": args, "output": outs[0]})
    return {"ok": True, "pinned": pinned,
            "agreement": f"{len(fns)} "
                         f"{count_word(len(fns), 'copy agrees', 'copies agree')} on "
                         f"{len(inputs)} sampled "
                         f"{count_word(len(inputs), 'input', 'inputs')}"}


_TEST_TEMPLATE = '''"""Characterization tests for duplicate cluster {cid} —
generated by AmbitGraph. They PIN what the code does TODAY; green before the
merge and green after it is the proof of equivalence. Self-contained: no
imports of the scanned project's dependency tree.
"""
import ast
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

SITES = {sites!r}
SHARED = ({shared_rel!r}, {canonical!r}, {shared_import!r})
PINNED = {pinned!r}


def _extract(text, name):
    # bounded with ast, not an indentation heuristic:
    # a multi-line signature's closing paren at column 0 (Black/ruff) is not
    # "the next top-level statement" — only a real parse knows the boundary.
    # Returns (code, parse_error): a parse failure is a DISTINCT signal from
    # "no such def" — the same
    # UnparseableSource-vs-None distinction merge.py's own extract_def makes,
    # duplicated here because the generated file is self-contained.
    try:
        tree = ast.parse(text)
    except SyntaxError as e:
        return None, str(e)
    # split on newline only, matching ast's own line
    # numbering (splitlines() also splits on a form feed and other rare
    # separators that ast does not treat as line breaks, which would
    # shift every line index and silently truncate the body here).
    lines = text.split(chr(10))
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            start = node.lineno - 1
            end = node.end_lineno
            while end - 1 > start and not lines[end - 1].strip():
                end -= 1
            return "\\n".join(lines[start:end]), None
    return None, None


def _load(rel, name):
    """The site's function: its own def if present, else resolved through
    the consolidation import to the shared unit (the runtime lookup, modeled
    statically)."""
    text = (REPO / rel).read_text(encoding="utf-8")
    code, err = _extract(text, name)
    if err is not None:
        raise AssertionError(f"{{rel}} does not parse under this Python "
                             f"({{err}})")
    if code is None:
        shared_rel, canonical, shared_import = SHARED
        # the delegation proof itself, anchored to the EXACT module +
        # symbol this plan wired: a pattern that captured the imported
        # module and then discarded it would pass any `from <anywhere>
        # import <any symbol> as {{name}}` line, and the behavior would
        # then load from a shared unit this site was never actually wired
        # to.
        pat = (r"^from\\s+" + re.escape(shared_import) + r"\\s+import\\s+"
               + re.escape(canonical)
               + (r"\\s+as\\s+" + re.escape(name) if name != canonical
                  else "") + r"\\s*$")
        m = re.search(pat, text, re.M)
        assert m, (f"{{rel}} does not delegate to the consolidation's "
                   f"shared module ({{shared_import!r}} import "
                   f"{{canonical!r}}) — the import is missing, points "
                   f"elsewhere, or names a different symbol")
        stext = (REPO / shared_rel).read_text(encoding="utf-8")
        code, serr = _extract(stext, canonical)
        assert serr is None, (f"shared unit {{shared_rel}} does not parse "
                              f"under this Python ({{serr}})")
        assert code, f"shared unit {{canonical}} missing in {{shared_rel}}"
        code = code.replace("def " + canonical + "(",
                            "def " + name + "(", 1)
    ns = {{}}
    exec(compile(code, rel, "exec"), ns)
    return ns[name]


def _run(fn, args):
    try:
        return repr(fn(*args))
    except Exception as e:
        return f"raises {{type(e).__name__}}: {{e}}"


def _check_site(rel, name):
    fn = _load(rel, name)
    for case in PINNED:
        got = _run(fn, case["args"])
        assert got == case["output"], (
            f"{{rel}}::{{name}}{{tuple(case['args'])}} changed behavior: "
            f"pinned {{case['output']}}, got {{got}}")


def test_consolidated_files_are_valid_python():
    # the false-green guard: a consolidation import that cannot even
    # compile must turn this red BEFORE anyone trusts the merge
    for rel, _name in SITES:
        compile((REPO / rel).read_text(encoding="utf-8"), rel, "exec")
    srel, _c, _i = SHARED
    p = REPO / srel
    if p.exists():
        compile(p.read_text(encoding="utf-8"), srel, "exec")


{site_tests}
'''


def make_test_file(plan: dict, rec: dict) -> str:
    sites = [(mm["file"], mm["name"]) for mm in plan["members"]]
    site_tests = "\n\n".join(
        f"def test_site_{i}_{re.sub(r'[^A-Za-z0-9]', '_', name)}():\n"
        f"    _check_site({rel!r}, {name!r})"
        for i, (rel, name) in enumerate(sites))
    return _TEST_TEMPLATE.format(
        cid=plan["cluster_id"], sites=sites,
        shared_rel=plan["shared_module"], canonical=plan["canonical"],
        shared_import=plan["shared_module_import"],
        pinned=rec["pinned"], site_tests=site_tests)


# ── async characterization ──────────────────────────────────────────────────
# A coroutine's parameters (hub, entry, ...) are corpus OBJECTS, not values
# an LLM could propose as literal --inputs the way `round(value, 2)` takes a
# float. record_async_outputs is the async sibling of record_outputs: every
# parameter, and every free corpus-global name the body touches (constants,
# sibling functions, imported types — the provability field calls these
# "corpus_local"), becomes a _StubRecorder instead. The law stays identical:
# characterization injects duck-typed stubs and NEVER imports corpus modules.

# dir(builtins) incidentally includes MODULE
# dunders — __name__, __package__, __spec__, __loader__, __doc__ — because
# they are attributes of the `builtins` MODULE object itself, not names
# available bare in ordinary code. Subtracting them wholesale would mean a
# class or function reading `__name__` (a per-component logger name, a
# relative `importlib.import_module(..., __package__)`) never reports it as
# a free name at all: the portability gate would never see it to vet, and
# stub characterization would pin a hard-coded placeholder for it before
# AND after a hoist that silently changes what it actually resolves to
# (module identity is exactly what changes when code moves to a shared module).
_MODULE_DUNDERS = frozenset({"__name__", "__package__", "__spec__",
                             "__loader__", "__doc__"})
_BUILTIN_NAMES = frozenset(dir(builtins)) - _MODULE_DUNDERS


def _free_names(node) -> list:
    """Names this def's signature/annotations/body LOAD that are neither
    its own parameters, nor assigned within it, nor a Python builtin — the
    corpus-only globals the extracted text can't run without. `ast.walk`
    descends into `arg.annotation` too, so a signature like
    `hub: Hub` needs no special case: Hub is just
    another free name, and the stub built for it satisfies the annotation
    the same way it satisfies a body reference — this is what lets a
    typed async def (with no `from __future__ import
    annotations`) execute at all without a corpus import: annotations are
    evaluated at def time, and an undefined name there is a NameError
    before the function is even callable.

    Computed by real lexical-scope analysis rather than a
    flat subtree walk — see `_scope_children` for the two failure directions
    a flat walk causes."""
    return sorted(_scope_free(node) - _BUILTIN_NAMES)


class _StubProtocolGap(Exception):
    """Raised when a body exercises a protocol _StubRecorder cannot
    faithfully model — item assignment, an async or sync context manager,
    `async for`, or the TRUTHINESS of a
    value that came from iterating a stub (see
    `_StubRecorder.__bool__`). Each of these would otherwise hit
    Python's IMPLICIT special-method lookup (bypassing __getattr__
    entirely, since that only intercepts ORDINARY attribute access) and
    abort the coroutine with a generic, PATH-FREE TypeError — 'does not
    support item assignment', '...asynchronous context manager protocol'
    — that `run_async_stub` would then pin as if it were the body's real
    behavior. Two genuinely divergent bodies sharing that same abort shape
    would pin byte-identical 'behavior' and characterize as agreeing: a
    false green on the tool's own worst-named defect class. Rather than
    invent fake container/context-manager semantics (never widen what the
    tool claims to know), this is caught by `run_async_stub` /
    `run_module_stub` and turned into an honest non-vacuity refusal
    instead.

    PLAIN SYNC iteration (`for`/`iter()`/a comprehension) over a stub is
    not in this refused set — refusing it would leave NOTHING that
    iterated a free name characterizable, which is exactly the shape a
    typical consolidation candidate (`shared = ctx.payload;
    register_all([Cls(shared, item) for item in ITEMS])`) is
    built from. Iterating
    a stub yields a fixed, deterministic sequence of sentinel elements
    (`_StubRecorder.__iter__`). What remains refused, narrower and by
    design, is a body that turns an element's CONTENT into a real Python
    value it can branch, compare, sort, or dedupe on — direct or
    attribute-derived truthiness (`if item:`, `if item.enabled:`), `==`/
    `!=`/`<`/`>` against anything, `str()`/`format()`/an f-string, `len()`,
    `hash()` (so `dict.fromkeys(...)`/`set(...)` dedupe refuses too), and
    `in`/`not in` — because the sentinel elements' real-world content is
    unknowable, so whatever these protocols answered would prove nothing
    about what real data would answer (`_StubRecorder._refuse_tainted`;
    a `__bool__`-only guard would pin such rewrites identically, hence the
    full set above). `is` / `is not None` is the ONE such
    comparison that stays UNCAUGHT, permanently: Python's identity test
    has no dunder to intercept, so a filter written as `if item is not
    None` still pins identically before and after a rewrite that adds or
    removes it. Named here so it is never implied-covered by the rest of
    this list — see `_StubRecorder`'s own docstring for the full account.
    `async for` stays refused outright — a stubbed async iterator is a
    materially different protocol (an awaitable per element), so it is not
    built speculatively."""


class _StubRecorder:
    """A duck-typed stand-in for any corpus object, module, or type an
    async member's body touches. Attribute access, subscripting, calling,
    and awaiting all work and never raise — each returns a FRESH
    _StubRecorder describing the path taken to reach it (`ctx.data[...]
    .unload`), so two different access paths are provably
    distinguishable objects. Every CALL is appended to a shared log with
    its args/kwargs (repr'd, so the log is plain data) — the log plus the
    final return value's repr ARE the pinned behavior: a sibling that
    ignores its argument logs a different call, and a sibling that returns
    a hard-coded constant returns something that is not this stub-derived
    repr at all. Never a corpus import — the object graph is invented
    entirely from the NAMES the body happens to touch.

    Item ASSIGNMENT, `async with` and `async for` are protocols this
    stand-in cannot faithfully model: each raises
    `_StubProtocolGap` in plain words rather than either silently
    succeeding into an un-observed void (attribute assignment, logged
    below) or aborting with a path-free generic message that would be pinned as
    if it were real behavior.

    Plain SYNC iteration (`for`/`iter()`/a comprehension) is DEFINED:
    it yields `_ITER_N` sentinel elements, each itself
    a `_StubRecorder` — so accessing, calling or subscripting an element
    is captured in the trace at that element's own path
    (`FREE_NAME[0].attr`, `FREE_NAME[1]()`, ...), exactly as any other stub
    access is. Every element this recorder ever manufactures via `__iter__`
    is marked TAINTED, and so is everything reached FROM one by further
    attribute access, subscript, call, or await — never anything merely
    PASSED as an argument to an untainted stub, which stays untainted
    itself.

    A tainted value cannot answer TRUTHINESS, EQUALITY/INEQUALITY,
    ORDERING, `str()`/`format()`, `len()`, `hash()`, or `in`/`not in`
    (`_refuse_tainted`, called from `__bool__`/`__eq__`/`__ne__`/`__lt__`/
    `__gt__`/`__str__`/`__format__`/`__len__`/`__hash__`/`__contains__`):
    the real content behind a sentinel element is unknowable, so whatever
    any of these answered would prove nothing about what real data would
    answer, and a rewrite that turns element content into a filter,
    ordering key, or dedupe key via one of them must not silently pin as
    unchanged. `__repr__` is deliberately EXEMPT — the trace itself is
    built from `repr()`, so refusing it would blind the proof rather than
    protect it. The full set covers the content-branching rewrites — `!=`
    against a literal, the
    same on a tainted attribute, a `str()` substring or prefix filter,
    `len(str(item))`, `sorted(..., key=str)`, and a `dict.fromkeys`/`set`
    dedupe — that a `__bool__`-only guard would pin identically.

    PERMANENT, NAMED LIMIT: `is` / `is not None` cannot be guarded at all.
    Python's identity test has no dunder hook — there is no `__is__` to
    override — so `if item is not None:` pins identically whether or not
    a rewrite adds, removes, or changes that check. It is a hard language
    limit, named here so it is never implied-covered by the rest of this
    list.

    FIXED-N TRUNCATION: at a
    single `_ITER_N`, a body that TRUNCATES iteration to a fixed count —
    `list(X)[:2]`, `enumerate(X)` guarded by an index, `itertools.
    islice(X, 2)`, a manual `break` — pins IDENTICALLY to honest unbounded
    iteration whenever that fixed count happens to equal `_ITER_N`, and
    `a, b = X` unpacking is the same shape at its most dangerous: it pins
    clean at `_ITER_N == 2` but raises `ValueError` on any real list
    longer than 2. `run_module_stub` (parameterize.py) closes this with
    TWO independent, redundant checks, both applied to the SAME sentinel
    semantics before and after: (1) every site is characterized at BOTH
    `_ITER_N` values in `_DUAL_ITER_N` (2 and 7) and both pins must agree
    — a fixed-k truncation for k < 7 diverges the moment N rises past k,
    and the arity-2 unpack raises outright at N=7; (2) independently of
    any comparison, a run whose trace logged an `iterate` event but never
    touched that event's LAST manufactured index (`_ITER_N - 1`) refuses
    on the spot — catching under-N truncation even with nothing to
    compare against. Neither check is a proof against a fixed truncation
    at k >= the largest tested N (7) — an acknowledged, finite-N limit,
    not silently hidden by widening N further than is cheap to run.
    `async for` stays refused outright — a stubbed async iterator is a
    materially different protocol (an awaitable per element), so it is not
    built speculatively.

    Attribute MUTATION (`holder.payload = x`) would be silently
    absorbed by the default `object.__setattr__` — never logged, never
    raised — so a member whose entire effect is mutating a stub would pin
    `{'calls': [], 'return': ...}` no matter WHICH attribute it set (the
    async form of what the class lane's ATTRS/POST_ATTRS pins catch). `__setattr__`
    therefore logs the mutation into the same call log
    everything else is pinned through, so two sites mutating different
    attributes (or the same attribute with different values) pin
    genuinely different signatures — the class lane's `object.__setattr__`
    bypass in `__init__` is preserved via `object.__setattr__` there too,
    so the recorder's OWN bookkeeping is never itself logged as a mutation
    of the body's stub."""

    # The divergence bound for iteration: a FIXED,
    # deterministic element count, never derived from anything in the real
    # corpus (there is no corpus import to derive it from). 2 is the
    # smallest count that can still tell "the body touched element 0" apart
    # from "the body touched element 1" — a constructor-argument swap
    # inside a comprehension shows up as a trace difference at index 0 with
    # only one element; a body that only ever reads element 0 pins
    # identically whether N is 2 or 200. A class attribute, not a bare
    # module constant, so `inspect.getsource(_StubRecorder)` — the exact
    # mechanism every generated per-site test file embeds this class
    # through — carries it along automatically; a second, separately
    # embedded constant would be a second copy of the number to keep in
    # sync (reuse first).
    _ITER_N = 2

    def __init__(self, path: str, log: list, pending: bool = False,
                 tainted: bool = False):
        object.__setattr__(self, "_path", path)
        object.__setattr__(self, "_log", log)
        # True ONLY for a CALL's own return value that has not yet been
        # awaited. A real dropped `await` leaves an un-awaited coroutine
        # behind instead of the real result, while an already-resolved stub
        # would make `await f(x)` and `f(x)` byte-identical reprs; this
        # marker is what lets the pinned repr tell the two apart.
        object.__setattr__(self, "_pending", pending)
        # True for a sentinel element __iter__ manufactured, and for
        # everything reached FROM one by further attribute access,
        # subscript, call, or await — never for a value
        # merely passed as an ARGUMENT to an untainted stub. See __iter__
        # and __bool__.
        object.__setattr__(self, "_tainted", tainted)

    def __getattr__(self, attr):
        if attr.startswith("__") and attr.endswith("__"):
            raise AttributeError(attr)
        return _StubRecorder(f"{self._path}.{attr}", self._log,
                             tainted=self._tainted)

    def __setattr__(self, attr, value):
        self._log.append({"path": f"{self._path}.{attr}", "kind": "setattr",
                           "args": [_pin_repr(value)], "kwargs": {}})
        object.__setattr__(self, attr, value)

    def __getitem__(self, key):
        return _StubRecorder(f"{self._path}[{key!r}]", self._log,
                             tainted=self._tainted)

    def __setitem__(self, key, value):
        raise _StubProtocolGap(
            f"item assignment on {self._path!r} — a stub has no real "
            f"container to mutate")

    def __iter__(self):
        # a fixed, deterministic sequence of _ITER_N
        # sentinel elements — never a real container's contents, since
        # there is no real container. The iteration itself is logged
        # (kind="iterate") so that whether a body iterated at all, and how
        # many elements it was handed, is part of the pinned trace rather
        # than invisible plumbing — a rewritten body that stops iterating
        # entirely still shows up as a missing log entry, not a silent
        # agreement. Each element carries its own index in its path
        # (`{self._path}[0]`, `{self._path}[1]`, ...) so two different
        # elements are provably distinguishable objects, exactly the same
        # guarantee __getattr__/__getitem__ already give non-iterated
        # access. tainted=True: see __bool__ for why.
        self._log.append({"path": self._path, "kind": "iterate",
                          "args": [repr(self._ITER_N)], "kwargs": {}})
        return iter([_StubRecorder(f"{self._path}[{i}]", self._log,
                                   tainted=True)
                    for i in range(self._ITER_N)])

    def _refuse_tainted(self, protocol: str):
        # the false-green guard for iteration. A refusal on __bool__ alone
        # would let a content-branching rewrite pin IDENTICALLY to the
        # original: a `!=` comparison, a str()/format() view, a len(), a
        # hash-based dedupe, and an ordering key all turn a tainted element
        # into a REAL Python value a body can branch, sort, or dedupe on
        # WITHOUT ever calling bool() on it directly. Every protocol that
        # can produce such a value from a tainted operand refuses here,
        # via the SAME `_StubProtocolGap` `__bool__` raises — one
        # message shape, one guard, applied uniformly. `__repr__` is
        # deliberately EXEMPT: the trace itself is built from `repr()`
        # (`_pin_repr`), so refusing it would blind the proof rather than
        # protect it. `is` / `is not None` cannot be guarded AT ALL —
        # Python's identity test has no dunder hook to intercept — see the
        # class docstring's "PERMANENT, NAMED LIMIT" paragraph; it is never
        # implied-covered by this method.
        raise _StubProtocolGap(
            f"{protocol} of {self._path!r} — this value comes from "
            f"iterating a stub, whose element content cannot be pinned; "
            f"a body that branches, compares, or orders on it is a shape "
            f"v0 cannot characterize")

    def __bool__(self):
        # An UNTAINTED stub (any ordinary free name that was never itself
        # iterated) keeps the default-True truthiness Python gives any
        # plain object. See _refuse_tainted for why a TAINTED value refuses.
        if self._tainted:
            self._refuse_tainted("truthiness")
        return True

    def __eq__(self, other):
        # UNTAINTED: NotImplemented reproduces Python's own default
        # object.__eq__ exactly (Python falls back to identity comparison
        # when both sides return NotImplemented) — no behavior change for
        # any stub that was never iterated.
        if self._tainted:
            self._refuse_tainted("equality")
        return NotImplemented

    def __ne__(self, other):
        if self._tainted:
            self._refuse_tainted("inequality")
        return NotImplemented

    def __lt__(self, other):
        if self._tainted:
            self._refuse_tainted("ordering")
        return NotImplemented

    def __gt__(self, other):
        if self._tainted:
            self._refuse_tainted("ordering")
        return NotImplemented

    def __hash__(self):
        # UNTAINTED: object.__hash__ is the default identity hash a plain
        # object has (defining __eq__ without __hash__ would otherwise
        # make instances unhashable — this keeps the default
        # hashability).
        if self._tainted:
            self._refuse_tainted("hash")
        return object.__hash__(self)

    def __str__(self):
        if self._tainted:
            self._refuse_tainted("str()")
        return self.__repr__()

    def __format__(self, format_spec):
        if self._tainted:
            self._refuse_tainted("format")
        return format(str(self), format_spec)

    def __len__(self):
        if self._tainted:
            self._refuse_tainted("len()")
        raise TypeError("object of type '_StubRecorder' has no len()")

    def __contains__(self, item):
        # UNTAINTED self: reproduce Python's OWN fallback exactly (absent
        # an explicit __contains__, `x in stub` iterates the stub and
        # compares each element with ==) rather than inventing a
        # membership answer — and since __iter__ always taints the
        # elements it manufactures, that fallback already refuses via
        # __eq__ above the moment a real element is compared. Defined
        # explicitly (rather than left to fall back on its own) so a
        # future change to __iter__ can never silently un-guard `in`.
        if self._tainted:
            self._refuse_tainted("membership")
        for elem in self:
            if elem == item:
                return True
        return False

    def __aiter__(self):
        raise _StubProtocolGap(
            f"'async for' over {self._path!r} — a stub has no defined "
            f"contents")

    async def __aenter__(self):
        raise _StubProtocolGap(
            f"'async with' over {self._path!r} — a stub cannot faithfully "
            f"model an async context manager")

    async def __aexit__(self, exc_type, exc, tb):
        raise _StubProtocolGap(
            f"'async with' over {self._path!r} — a stub cannot faithfully "
            f"model an async context manager")

    def __call__(self, *args, **kwargs):
        self._log.append({"path": self._path,
                           "args": [_pin_repr(a) for a in args],
                           "kwargs": {k: _pin_repr(v) for k, v in
                                      sorted(kwargs.items())}})
        return _StubRecorder(f"{self._path}()", self._log, pending=True,
                             tainted=self._tainted)

    def __await__(self):
        async def _resolved():
            return _StubRecorder(self._path, self._log, pending=False,
                                 tainted=self._tainted)
        return _resolved().__await__()

    def __repr__(self):
        marker = "unawaited-call" if self._pending else "stub"
        return f"<{marker}:{self._path}>"


def _call_signature(call: dict):
    # "kind" distinguishes a logged CALL from a logged attribute MUTATION
    # — .get() defaults to "call" so the class
    # lane's own call log, which never sets "kind", compares as a log of
    # calls.
    return (call["path"], call.get("kind", "call"), tuple(call["args"]),
            tuple(sorted(call["kwargs"].items())))


def _scenario_agreement(n_copies: int, n_scenarios: int) -> str:
    """The honest evidence string for record_async_outputs /
    record_class_outputs: both run the SAME
    deterministic stub scenario `n_scenarios` times — the stub namespace is
    derived purely from the body's free names, so there is no input
    variation between runs, and every run past the first is byte-identical
    to it by construction. A message reading "N copies agree on
    n_scenarios stub scenario(s)" would claim n_scenarios DISTINCT scenarios
    were checked when exactly one was — in a tool whose entire posture is
    that an overstated proof is the worst defect class. There is truly one
    scenario; repeating it beyond once reconfirms determinism rather than
    adding coverage, so that repeat count is named, not hidden."""
    agreement = (f"{n_copies} "
                 f"{count_word(n_copies, 'copy agrees', 'copies agree')} "
                 f"on 1 stub scenario")
    if n_scenarios > 1:
        agreement += f" (reconfirmed {n_scenarios}x)"
    return agreement


def _stub_call_args(fdef, log: list, drop_first: bool = False):
    """Stub arguments covering EVERY parameter kind the signature declares
    (stubbing only `fdef.args.args` would leave a keyword-only
    or positional-only parameter unsupplied in the real call — an
    arity TypeError that stays green for ANY body sharing that signature,
    including a hard-coded constant, because every variant crashes the
    same way before its own logic ever runs). `*args`/`**kwargs` need no
    stub of their own — Python accepts zero extra values for either.

    `drop_first` skips the leading positional parameter — `self` on a bound
    method or a constructor, `cls` on a classmethod, which Python supplies
    itself."""
    args = fdef.args
    positional = args.posonlyargs + args.args
    if drop_first:
        positional = positional[1:]
    pos = [_StubRecorder(a.arg, log) for a in positional]
    kwargs = {a.arg: _StubRecorder(a.arg, log) for a in args.kwonlyargs}
    return pos, kwargs


def run_async_stub(code: str, name: str) -> dict:
    """Execute ONE async member's real, extracted body via asyncio.run with
    every parameter and every free corpus-global replaced by a
    _StubRecorder — no corpus import, ever. Returns {"calls": [...],
    "return": <repr or "raises ...">}, or {"calls": [...], "return": None,
    "vacuous": "<plain-words reason>"} when nothing about the body's real
    behavior could be observed at all (see below).
    An exception the body raises (including one a stub can't satisfy, e.g.
    an isinstance() check against a stubbed type) is PINNED as behavior,
    the same "raising is a legitimate observed outcome" posture
    record_outputs already takes for sync."""
    tree = ast.parse(code)
    fdef = tree.body[0]
    if fdef.decorator_list:
        # A decorator applied at
        # exec time to a stubbed namespace CALLS the stub, not the real
        # decorator — `ns[name]` becomes a _StubRecorder (not a coroutine
        # function) carrying a per-run memory address in its own call log,
        # so asyncio.run rejects it with a message embedding that address.
        # Two byte-identical decorated sites would intermittently disagree
        # (a false "not one unit" refusal quoting a raw address) or
        # intermittently AGREE by address coincidence (a false green
        # pinning zero real body execution). Mirrors the class lane's
        # `class_characterization_wall`: what a decorated async def
        # actually calls is not provable through stub execution; refuse
        # honestly rather than guess.
        return {"calls": [], "return": None, "vacuous":
                f"{name} is decorated — what a decorated async def "
                f"actually calls is not provable through stub execution"}
    if any(isinstance(n, (ast.Yield, ast.YieldFrom))
           for n in _scope_children(fdef)):
        # An async generator returns an
        # async_generator object, not a coroutine — asyncio.run rejects it
        # before a single statement of the body runs, and the rejection
        # text embeds the generator object's own per-run memory address,
        # so two byte-identical sites could even agree by address
        # coincidence on a run that executed nothing at all.
        return {"calls": [], "return": None, "vacuous":
                f"{name} is an async generator (contains yield) — not a "
                f"coroutine; stub characterization cannot run it"}
    log: list = []
    ns = {g: _StubRecorder(g, log) for g in _free_names(fdef)}
    exec(compile(code, f"<{name}>", "exec"), ns)      # noqa: S102 — running
    # the extracted def under a fully stubbed namespace IS the point; every
    # name besides its own parameters is a _StubRecorder, never a real import
    fn = ns[name]
    stub_args, stub_kwargs = _stub_call_args(fdef, log)
    try:
        result = asyncio.run(fn(*stub_args, **stub_kwargs))
        return {"calls": log, "return": _pin_repr(result)}
    except _StubProtocolGap as e:
        # the body aborted at a protocol
        # _StubRecorder cannot faithfully model (item assignment, `async
        # with`, `async for`, iteration) — everything AFTER that point in
        # the body never ran. Pinning the abort's text as "behavior" would
        # let two genuinely divergent bodies (same abort shape, different
        # logic after it) characterize as agreeing: a false green.
        # Refusing honestly beats guessing confidently.
        return {"calls": log, "return": None, "vacuous": str(e)}
    except BaseException as e:                        # pinned as behavior
        # BaseException rather than `except Exception` —
        # asyncio.CancelledError/SystemExit/KeyboardInterrupt derive from
        # BaseException and would escape run_async_stub as a raw
        # traceback out of the CLI's top level (SystemExit would even exit
        # the whole process silently at whatever code the body passed — a
        # false success with nothing characterized). They are contained and
        # pinned the same "raising is a legitimate observed outcome" way a
        # plain Exception is.
        return {"calls": log, "return": f"raises {type(e).__name__}: {e}"}


def record_async_outputs(plan: dict, repo: Path, n_scenarios: int = 1) -> dict:
    """The async analog of record_outputs. Refuses `n_scenarios == 0` the
    same way record_outputs refuses an empty --inputs list: zero
    characterization runs pins zero behavior, a false green regardless of
    which caller asked for it. It runs the SAME deterministic stub scenario
    `n_scenarios` times rather than accepting literal args (there is no
    literal an LLM could propose for a framework object) — the plan's own
    byte-identical-bodies gate (plan_merge's drift refusal) means every
    member already runs the identical source, so one stub run already
    proves interchangeability; every additional run reconfirms determinism."""
    if n_scenarios <= 0:
        return {"ok": False,
                "reason": "no stub scenarios to characterize on — zero runs "
                          "pins zero behavior; refusing rather than "
                          "reporting a false green"}
    repo = Path(repo)
    fns = []
    for mm in plan["members"]:
        wrong = _wrong_lane(mm, "function")
        if wrong:
            return wrong
        text = (repo / mm["file"]).read_text(encoding="utf-8")
        try:
            block = extract_def(text, mm["name"], hint_line=mm.get("line"))
        except UnparseableSource as e:
            return {"ok": False,
                    "reason": f"v0 scope: {mm['file']} does not parse under "
                              f"this Python ({e}) — refusing rather than "
                              f"guessing; needs human-reviewed adaptation"}
        except AmbiguousAnchor as e:
            return {"ok": False,
                    "reason": f"v0 scope: {mm['file']}::{mm['name']} is "
                              f"ambiguous on re-extraction ({e}) — refusing "
                              f"rather than guessing; needs human-reviewed "
                              f"adaptation"}
        if block is None:
            return {"ok": False,
                    "reason": f"v0 scope: {mm['file']}::{mm['name']} could "
                              f"not be re-extracted from the working copy — "
                              f"refusing rather than guessing; needs "
                              f"human-reviewed adaptation"}
        if not block.get("is_async"):
            return {"ok": False,
                    "reason": f"v0 scope: {mm['file']}::{mm['name']} is not "
                              f"an async def — refusing to run stub "
                              f"characterization on a sync body"}
        fns.append((mm, block))

    pinned = []
    for _ in range(n_scenarios):
        outs = [run_async_stub(block["code"], mm["name"]) for mm, block in fns]
        vacuous = [(mm["file"], mm["name"], o["vacuous"])
                   for (mm, _), o in zip(fns, outs) if o.get("vacuous")]
        if vacuous:
            # at least one member never ran its
            # real body far enough to characterize (a stub-unsupported
            # protocol, a decorator, or an async generator) — refusing
            # honestly beats pinning an aborted run as if it were behavior.
            detail = "; ".join(f"{f}::{n} — {why}" for f, n, why in vacuous)
            return {"ok": False,
                    "reason": f"stub characterization cannot faithfully "
                              f"run this body ({detail}) — refusing rather "
                              f"than pinning an aborted or unexecuted run "
                              f"as behavior"}
        sigs = [(tuple(_call_signature(c) for c in o["calls"]), o["return"])
                for o in outs]
        if len(set(sigs)) > 1:
            return {"ok": False,
                    "reason": f"copies disagree under stub characterization "
                              f"({outs}) — they are not one unit; refusing "
                              f"to merge"}
        pinned.append({"calls": outs[0]["calls"], "return": outs[0]["return"]})
    return {"ok": True, "pinned": pinned,
            "agreement": _scenario_agreement(len(fns), n_scenarios)}


_ASYNC_TEST_HEAD = '''"""Async characterization tests for duplicate cluster
{cid} — generated by AmbitGraph. Runs the coroutine via asyncio.run with
DUCK-TYPED STUBS standing in for every parameter and every free corpus-global
the body touches — never a corpus import. PIN what the code does TODAY; green
before the merge and green after it is the proof of equivalence.
Self-contained: no imports of the scanned project's dependency tree.

The stub runtime below is emitted VERBATIM from the engine's own
ambitgraph.merge source rather than re-typed into a template (mirroring
the whole-class lane), so there is exactly ONE copy
of _StubRecorder / _free_names / run_async_stub to fix; a future engine fix
can never silently diverge from what the generated test re-runs.
"""
import ast
import asyncio
import builtins
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

SITES = {sites!r}
SHARED = ({shared_rel!r}, {canonical!r}, {shared_import!r})
PINNED = {pinned!r}

_MODULE_DUNDERS = frozenset({{"__name__", "__package__", "__spec__",
                             "__loader__", "__doc__"}})
_BUILTIN_NAMES = frozenset(dir(builtins)) - _MODULE_DUNDERS
_SCOPE_NODES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda,
                ast.ClassDef, ast.ListComp, ast.SetComp, ast.DictComp,
                ast.GeneratorExp)
_COMP_NODES = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)


'''


# never passed through .format() — f-strings and dict literals below are
# ordinary Python, not template braces
_ASYNC_TEST_TAIL = '''

def _extract(text, name, hint_line=None):
    """The site's async def block, bounded by a real parse — decorators and a
    multi-line signature included, a parse failure kept DISTINCT from "no such
    def". hint_line is a HINT only (the scan's recorded line is often
    wrong)."""
    try:
        tree = ast.parse(text)
    except SyntaxError as e:
        return None, str(e)
    matches = [n for n in tree.body
               if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
               and n.name == name]
    if not matches:
        return None, None
    if len(matches) > 1:
        containing = [n for n in matches if hint_line is not None
                      and n.lineno <= hint_line <= n.end_lineno]
        if len(containing) != 1:
            spans = " and ".join(f"lines {n.lineno}-{n.end_lineno}"
                                 for n in matches)
            return None, (f"{len(matches)} module-level defs named "
                          f"{name!r} ({spans}) — ambiguous, refusing to "
                          f"guess")
        node = containing[0]
    else:
        node = matches[0]
    # split on newline only, matching ast's own line numbering.
    lines = text.split(chr(10))
    start_node = node.decorator_list[0] if node.decorator_list else node
    start = start_node.lineno - 1
    end = node.end_lineno
    while end - 1 > start and not lines[end - 1].strip():
        end -= 1
    return "\\n".join(lines[start:end]), None


def _load(rel, name, hint_line):
    """The site's coroutine source: its own def if present, else resolved
    through the consolidation import to the shared unit (the runtime lookup,
    modeled statically). The delegation check is anchored to the EXACT module
    and symbol this plan wired — an import of the right NAME from somewhere
    else is a broken consolidation, not a passing one."""
    text = (REPO / rel).read_text(encoding="utf-8")
    code, err = _extract(text, name, hint_line)
    if err is not None:
        raise AssertionError(f"{rel}::{name} — {err}")
    if code is None:
        shared_rel, canonical, shared_import = SHARED
        pat = (r"^from\\s+" + re.escape(shared_import) + r"\\s+import\\s+"
               + re.escape(canonical)
               + (r"\\s+as\\s+" + re.escape(name) if name != canonical
                  else "") + r"\\s*$")
        assert re.search(pat, text, re.M), (
            f"{rel} does not delegate to the consolidation's shared module "
            f"({shared_import!r} import {canonical!r}) — the import is "
            f"missing, points elsewhere, or names a different symbol")
        stext = (REPO / shared_rel).read_text(encoding="utf-8")
        code, serr = _extract(stext, canonical, None)
        assert serr is None, (f"shared unit {shared_rel} does not parse "
                              f"under this Python ({serr})")
        assert code, f"shared unit {canonical} missing in {shared_rel}"
        code = code.replace("async def " + canonical + "(",
                            "async def " + name + "(", 1)
    return code


def _check_site(rel, name, hint_line):
    code = _load(rel, name, hint_line)
    for case in PINNED:
        got = run_async_stub(code, name)
        got_sig = (tuple(_call_signature(c) for c in got["calls"]),
                   got["return"])
        want_sig = (tuple(_call_signature(c) for c in case["calls"]),
                    case["return"])
        assert got_sig == want_sig, (
            f"{rel}::{name} changed behavior under stub characterization: "
            f"pinned {case}, got {got}")


def test_consolidated_files_are_valid_python():
    # the false-green guard: a consolidation import that cannot even
    # compile must turn this red BEFORE anyone trusts the merge
    for rel, _name, _line in SITES:
        compile((REPO / rel).read_text(encoding="utf-8"), rel, "exec")
    srel, _c, _i = SHARED
    p = REPO / srel
    if p.exists():
        compile(p.read_text(encoding="utf-8"), srel, "exec")


'''


def make_async_test_file(plan: dict, rec: dict) -> str:
    sites = [(mm["file"], mm["name"], mm.get("line"))
             for mm in plan["members"]]
    site_tests = "\n\n".join(
        f"def test_site_{i}_{re.sub(r'[^A-Za-z0-9]', '_', name)}():\n"
        f"    _check_site({rel!r}, {name!r}, {line!r})"
        for i, (rel, name, line) in enumerate(sites))
    head = _ASYNC_TEST_HEAD.format(
        cid=plan["cluster_id"], sites=sites,
        shared_rel=plan["shared_module"], canonical=plan["canonical"],
        shared_import=plan["shared_module_import"], pinned=rec["pinned"])
    return head + _async_stub_runtime() + _ASYNC_TEST_TAIL + site_tests + "\n"


# ── whole-class characterization ────────────────────────────────────────────
# A class is not a function with extra steps. Its behavior lives in three
# places a function has none of: the BASE LIST it inherits from, the
# class-level statements that run once at definition time, and the methods
# that only exist once an instance does. So characterization here is
# instantiate-and-exercise: build the class under duck-typed stubs, construct
# an instance, then drive every member it declares — and REFUSE in plain words
# the moment any of that stops being provable. The law is unchanged:
# stubs are invented from the NAMES the body touches; a corpus module is never
# imported.


def _pin_repr(value) -> str:
    """repr() with CPython's default `<... object at 0x7f...>` identity
    address normalized away. An address is a fresh number every run, so
    pinning one would make the characterization fail on the very code it was
    recorded from — a permanent false RED, which hides the real ones."""
    return re.sub(r" at 0x[0-9a-fA-F]+>", " at 0xADDR>", repr(value))


def _base_root_name(node):
    """The NAME at the root of a base-class expression: `Base` for `Base`,
    for `Base[Coordinator]`, and for `Base[X][Y]`. None for anything
    computed — `make_base()`, `mod.Base` — where it cannot be known what object
    it would be standing a stub in for."""
    while isinstance(node, ast.Subscript):
        node = node.value
    return node.id if isinstance(node, ast.Name) else None


def _class_free_names(node) -> list:
    """Every name this ClassDef LOADS that must still resolve after the
    class is hoisted into a shared module — the class-shaped input to the
    portability gate.

    Python's class scope is NOT in the lexical chain of the methods nested
    inside it, so this is computed per scope rather than by one flat walk:

      - decorators, the base list and class keywords evaluate in the
        ENCLOSING (module) scope;
      - the class BODY executes top to bottom in its own namespace, so a
        name bound earlier in the body covers a later load — and only a
        later one;
      - a METHOD body cannot see class-level names at all, so its free
        names (computed by `_free_names`, the same function the async path
        uses) are module-scope lookups regardless of what the class body
        binds.

    The class's own name is excluded: it travels WITH the class, and each
    site's alias import makes a self-reference resolve to the same object it
    resolved to before. Everything else over-approximates deliberately — an
    extra name on this list costs a refusal, a missing one costs a merge
    that references a global its new module does not have."""
    free = set()
    for expr in list(node.decorator_list) + list(node.bases):
        free |= _expr_free_names(expr)
    for kw in node.keywords:
        free |= _expr_free_names(kw.value)
    for tp in getattr(node, "type_params", None) or []:
        # a PEP 695 type parameter's own BOUND is evaluated in the enclosing
        # scope; the parameter NAME is bound by the class itself
        if getattr(tp, "bound", None) is not None:
            free |= _expr_free_names(tp.bound)
    bound = set(_type_param_names(node))
    for stmt in node.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            free |= set(_free_names(stmt))
            bound.add(stmt.name)
        elif isinstance(stmt, ast.ClassDef):
            free |= set(_class_free_names(stmt))
            bound.add(stmt.name)
        else:
            free |= {n for n in _expr_free_names(stmt) if n not in bound}
            bound |= _scope_bindings(stmt)
    free.discard(node.name)
    return sorted(free - _BUILTIN_NAMES - _type_param_names(node))


class _StubClassMeta(type):
    """The metaclass every stub base class shares. One SHARED metaclass is
    load-bearing: build two stub bases from two separately-defined
    metaclasses and `class Foo(A, B)` dies with "metaclass conflict" — which
    would read as an instantiation wall on a class that has none, i.e. a
    refusal for a reason that isn't true."""

    def __getattr__(cls, attr):
        if attr.startswith("__") and attr.endswith("__"):
            raise AttributeError(attr)
        return _StubRecorder(f"{cls._ambit_path}.{attr}", cls._ambit_log)

    def __getitem__(cls, key):
        # `PanelBase[PanelCoordinator]` — a
        # subscripted generic must still be usable as a base class
        return cls

    def __repr__(cls):
        return f"<stubclass:{cls._ambit_path}>"


def _make_stub_class(path: str, log: list):
    """A real CLASS standing in for a corpus base class. It has to be a
    class, not a `_StubRecorder`: Python raises "bases must be types" for
    anything else long before the subject class exists. Its `__init__`
    RECORDS the arguments a subject's `super().__init__(...)` forwards —
    which is where a class's real delegation behavior lives, and the thing a
    behavior-divergent sibling changes without changing the shape of a
    single line."""

    def __init__(self, *args, **kwargs):
        log.append({"path": f"{path}.__init__",
                    "args": [repr(a) for a in args],
                    "kwargs": {k: repr(v)
                               for k, v in sorted(kwargs.items())}})

    def __getattr__(self, attr):
        if attr.startswith("__") and attr.endswith("__"):
            raise AttributeError(attr)
        return _StubRecorder(f"{path}.{attr}", log)

    def __init_subclass__(cls, **kwargs):
        # tolerate whatever class keywords the subject declares rather than
        # dying with an unrelated TypeError
        pass

    def __repr__(self):
        return f"<stubinstance:{path}>"

    return _StubClassMeta(path, (), {
        "_ambit_path": path, "_ambit_log": log, "__init__": __init__,
        "__getattr__": __getattr__, "__init_subclass__": __init_subclass__,
        "__repr__": __repr__})


def _method_access(fdef):
    """How this method can be exercised: "call" (a bound method), "static"
    (`@staticmethod` — no implicit first argument), "attr" (`@property` —
    the getter runs on attribute access), or None when it is wrapped by a
    decorator this lane cannot execute. `@classmethod` exercises like a bound
    method: Python supplies `cls` exactly the way it supplies `self`."""
    decorators = fdef.decorator_list
    if not decorators:
        return "call"
    if len(decorators) > 1 or not isinstance(decorators[0], ast.Name):
        return None
    return {"property": "attr", "staticmethod": "static",
            "classmethod": "call"}.get(decorators[0].id)


def _exercise_member(inst, fdef, how: str, log: list) -> str:
    """Drive ONE declared member of the constructed instance and pin what
    came back. A raise is a legitimate observed outcome and is pinned as
    behavior — the same posture record_outputs takes."""
    import asyncio as _asyncio

    try:
        if how == "attr":
            return _pin_repr(getattr(inst, fdef.name))
        pos, kwargs = _stub_call_args(fdef, log, drop_first=(how != "static"))
        result = getattr(inst, fdef.name)(*pos, **kwargs)
        if isinstance(fdef, ast.AsyncFunctionDef):
            result = _asyncio.run(result)
        return _pin_repr(result)
    except Exception as e:                            # pinned as behavior too
        return f"raises {type(e).__name__}: {e}"


def run_class_stub(code: str, name: str) -> dict:
    """Execute ONE class member's real, extracted body with every base class
    and every free corpus-global replaced by a stub — no corpus import,
    ever. Returns {"calls": [...], "construct": "ok" | "raises ...",
    "class_attrs": {...}, "attrs": {...}, "post_attrs": {...},
    "exercise": [...]}: the call log (construction AND exercise), whether an
    instance could be built at all, the class-level data the body declared,
    the instance attributes right after construction, the instance
    attributes again after every member has been exercised, and what every
    declared member returned.

    Six independent pins, because one is not enough: a sibling that
    forwards different arguments to `super()` changes only the LOG, one
    that stops setting an attribute at construction changes only ATTRS, one
    whose method returns a constant changes only EXERCISE, one whose
    class-level `_attr_key` says something else changes none of those — and
    one whose entire behavior is MUTATING self and returning None changes
    none of the first five either, because ATTRS is a snapshot taken before
    the exercise loop ever runs. POST_ATTRS, taken after, is what catches
    that shape. Class-level assignments run once at definition time and are
    what registries, frameworks and subclasses actually read; leaving them
    unpinned is the class-shaped form of "a stub that satisfies everything
    pins nothing"."""
    tree = ast.parse(code)
    cnode = tree.body[0]
    log: list = []
    base_roots = {r for r in (_base_root_name(b) for b in cnode.bases) if r}
    # __name__ must exist: a class body assigns __module__ = __name__, and
    # an exec namespace without it raises NameError before the class exists
    ns = {"__name__": "ambit_stub"}
    for g in _class_free_names(cnode):
        ns[g] = (_make_stub_class(g, log) if g in base_roots
                 else _StubRecorder(g, log))
    try:
        exec(compile(code, f"<{name}>", "exec"), ns)  # noqa: S102 — running
        # the extracted class under a fully stubbed namespace IS the point
    except BaseException as e:
        # A class-body statement can execute an
        # operation over a stubbed global at class-definition time — a
        # binary op (`X = G * 2`), an iteration/comprehension, a comparison —
        # that the duck-typed stub cannot model, aborting exec. Uncaught, it
        # would escape run_class_stub as a RAW traceback (and, for the legacy
        # sequence protocol, could hang). Pin it as a construction refusal
        # the same "raising is a legitimate observed outcome" way the
        # instantiate step already does — never execute-and-crash. The
        # `class_characterization_wall` refuses this shape earlier in the
        # pipeline with a more precise message; this is the defense-in-depth
        # net for a direct call.
        return {"calls": log, "construct": f"raises {type(e).__name__}: {e}",
                "class_attrs": {}, "attrs": {}, "post_attrs": {},
                "exercise": []}
    cls = ns[name]
    init = next((n for n in cnode.body
                 if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                 and n.name == "__init__"), None)
    # the class-level data, read off the built class by the names the BODY
    # declares (never by walking the class dict: that would sweep in the
    # methods, whose reprs carry a per-site __qualname__, and the dunders
    # Python adds on its own)
    class_attrs = {}
    for stmt in cnode.body:
        if isinstance(stmt, ast.Assign):
            targets = [t.id for t in stmt.targets if isinstance(t, ast.Name)]
        elif (isinstance(stmt, ast.AnnAssign) and stmt.value is not None
                and isinstance(stmt.target, ast.Name)):
            targets = [stmt.target.id]        # a bare annotation binds
        else:                                  # nothing — nothing to read
            continue
        for target in targets:
            try:
                class_attrs[target] = _pin_repr(getattr(cls, target))
            except Exception as e:
                class_attrs[target] = f"raises {type(e).__name__}: {e}"
    pos, kwargs = (_stub_call_args(init, log, drop_first=True) if init
                   else ([], {}))
    try:
        inst = cls(*pos, **kwargs)
    except Exception as e:
        return {"calls": log, "construct": f"raises {type(e).__name__}: {e}",
                "class_attrs": class_attrs, "attrs": {}, "exercise": []}
    try:
        attrs = {k: _pin_repr(v) for k, v in sorted(vars(inst).items())}
    except TypeError:                          # __slots__, no instance dict
        attrs = {}
    exercise = []
    for stmt in cnode.body:
        if not isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if stmt.name == "__init__":
            continue                           # already exercised by cls(...)
        how = _method_access(stmt)
        if how is None:
            continue     # a decorator this lane cannot execute — never reached in
            # practice: class_characterization_wall refuses the whole cluster
            # before any of this runs, precisely so a member is never
            # silently left unexercised
        exercise.append({"member": stmt.name,
                         "result": _exercise_member(inst, stmt, how, log)})
    # a SIXTH pin: `attrs` above is snapshotted
    # once, right after construction — a member whose entire behavior is
    # MUTATING self and returning None (the common `self.state = ...`
    # idiom) changes nothing `attrs` has
    # already frozen, logs no call for a plain assignment, and returns
    # None either way, so without this it is pinned by NOTHING. Re-reading the instance
    # dict after the exercise loop catches exactly that shape.
    try:
        post_attrs = {k: _pin_repr(v) for k, v in sorted(vars(inst).items())}
    except TypeError:                          # __slots__, no instance dict
        post_attrs = {}
    return {"calls": log, "construct": "ok", "class_attrs": class_attrs,
            "attrs": attrs, "post_attrs": post_attrs, "exercise": exercise}


def _class_run_signature(out: dict):
    """The comparable identity of one class stub run — used both to
    cross-check the copies against each other at record time and to compare
    a site against its pinned record inside the generated test."""
    return (tuple(_call_signature(c) for c in out["calls"]),
            out["construct"],
            tuple(sorted(out["class_attrs"].items())),
            tuple(sorted(out["attrs"].items())),
            tuple(sorted(out.get("post_attrs", {}).items())),
            tuple((e["member"], e["result"]) for e in out["exercise"]))


_STUB_HOSTILE_OPS = {
    ast.BinOp: "a binary operation", ast.UnaryOp: "a unary operation",
    ast.Compare: "a comparison", ast.ListComp: "a list comprehension",
    ast.SetComp: "a set comprehension", ast.DictComp: "a dict comprehension",
    ast.GeneratorExp: "a generator expression"}


def _class_stub_hostile_op(stmt, free_globals: set):
    """The description of the first class-body operation in STMT that would
    execute against a duck-typed stub at class-definition time AND touches a
    free global — a binary/unary op, a comparison, or an iteration —
    crashing or hanging the stub run. None when the
    statement's value is stub-safe (a constant, a plain call, a name/attr,
    a subscript — all of which the stub models without raising). The walk
    stops at any nested def/lambda/class, whose body does not run at
    class-definition time."""
    value = stmt.value if isinstance(stmt, (ast.Assign, ast.AnnAssign)) \
        else None
    if value is None:
        return None
    stack = [value]
    while stack:
        node = stack.pop()
        for op_type, desc in _STUB_HOSTILE_OPS.items():
            if isinstance(node, op_type):
                names = {n.id for n in ast.walk(node)
                         if isinstance(n, ast.Name)
                         and isinstance(n.ctx, ast.Load)}
                if names & free_globals:
                    return desc
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                             ast.Lambda, ast.ClassDef)):
            continue
        stack.extend(ast.iter_child_nodes(node))
    return None


def class_characterization_wall(cnode):
    """The plain-words reason this class's behavior is NOT provable through
    duck-typed stubs, or None when it is.

    Every branch here is a wall this lane refuses AT rather than merging past.
    The guiding rule: a stub that satisfies everything
    pins nothing. If any part of the class would be left unexercised — a
    decorator that cannot be executed, a metaclass that changes how the class is
    built, a member hidden behind a wrapper — then a green characterization
    would be evidence about the parts it happened to reach and silence
    about the rest. Silence that reads as proof is the false-green class."""
    free_globals = set(_class_free_names(cnode))
    if cnode.decorator_list:
        names = ", ".join(f"`{ast.unparse(d)}`" for d in cnode.decorator_list)
        decorators = count_word(len(cnode.decorator_list), "decorator", "decorators")
        return (f"the class is wrapped by {decorators} {names}, which v0 "
                f"cannot execute without importing the corpus — what the "
                f"decorated class actually IS (a dataclass, a registered "
                f"subclass, a proxy) is not provable, so instantiate-and-"
                f"exercise characterization would pin the undecorated class "
                f"and call it evidence; needs human-reviewed adaptation")
    if cnode.keywords:
        kws = ", ".join(k.arg or "**kwargs" for k in cnode.keywords)
        keywords = count_word(len(cnode.keywords), "keyword", "keywords")
        return (f"the class declares class {keywords} ({kws}) — a metaclass "
                f"or __init_subclass__ hook changes how the class is BUILT, "
                f"and v0 cannot reproduce that with duck-typed stubs; needs "
                f"human-reviewed adaptation")
    for base in cnode.bases:
        if _base_root_name(base) is None:
            return (f"base class `{ast.unparse(base)}` is a computed "
                    f"expression, not a plain name — v0 cannot know what "
                    f"object it would be standing a stub in for; needs "
                    f"human-reviewed adaptation")
    for stmt in cnode.body:
        if isinstance(stmt, ast.ClassDef):
            return (f"`{cnode.name}` contains a nested class `{stmt.name}` — "
                    f"v0 characterizes one class body only, and the nested "
                    f"one would ride along unexercised; needs human-reviewed "
                    f"adaptation")
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if _method_access(stmt) is None:
                decs = ", ".join(f"`{ast.unparse(d)}`"
                                 for d in stmt.decorator_list)
                decorators = count_word(len(stmt.decorator_list), "decorator",
                                        "decorators")
                return (f"method `{stmt.name}` is wrapped by {decorators} "
                        f"{decs}, which v0 cannot execute without importing "
                        f"the corpus — the method would be left UNEXERCISED, "
                        f"and a characterization that skips part of the class "
                        f"proves nothing about the part it skipped; needs "
                        f"human-reviewed adaptation")
            continue
        if isinstance(stmt, (ast.Assign, ast.AnnAssign, ast.Pass)):
            # A class-body assignment whose VALUE
            # evaluates an operation over a free global at class-definition
            # time — a binary/unary op, a comparison, or an
            # iteration/comprehension — executes that operation against a
            # duck-typed stub the moment the class body runs, which the stub
            # cannot model (a bare `stub + 1` has no `__add__`). Run, it would
            # abort exec as a raw traceback (or hang, via the legacy sequence
            # protocol). Refuse in plain words, mirroring the decorator and
            # metaclass walls above, rather than execute-and-crash.
            op = _class_stub_hostile_op(stmt, free_globals)
            if op:
                return (f"`{cnode.name}`'s body evaluates {op} over a free "
                        f"global at class-definition time — v0 cannot model "
                        f"that operation with a duck-typed stub (it would "
                        f"crash or hang the characterization rather than pin "
                        f"behavior); needs human-reviewed adaptation")
            continue
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant):
            continue                                # docstring / bare literal
        return (f"`{cnode.name}`'s body contains a class-level "
                f"{type(stmt).__name__} statement, which runs once at class "
                f"definition time and can bind names conditionally — v0 "
                f"cannot model that with stubs; needs human-reviewed "
                f"adaptation")
    return None


def record_class_outputs(plan: dict, repo: Path, n_scenarios: int = 1) -> dict:
    """The whole-class analog of record_outputs / record_async_outputs.
    Refuses `n_scenarios <= 0` the same way both of them do: zero runs pins
    zero behavior, a false green regardless of which caller asked for it."""
    if n_scenarios <= 0:
        return {"ok": False,
                "reason": "no stub scenarios to characterize on — zero runs "
                          "pins zero behavior; refusing rather than "
                          "reporting a false green"}
    repo = Path(repo)
    blocks = []
    for mm in plan["members"]:
        wrong = _wrong_lane(mm, "class")
        if wrong:
            return wrong
        text = (repo / mm["file"]).read_text(encoding="utf-8")
        try:
            block = extract_class(text, mm["name"], hint_line=mm.get("line"))
        except UnparseableSource as e:
            return {"ok": False,
                    "reason": f"v0 scope: {mm['file']} does not parse under "
                              f"this Python ({e}) — refusing rather than "
                              f"guessing; needs human-reviewed adaptation"}
        except AmbiguousAnchor as e:
            return {"ok": False,
                    "reason": f"v0 scope: {mm['file']}::{mm['name']} is "
                              f"ambiguous on re-extraction ({e}) — refusing "
                              f"rather than guessing; needs human-reviewed "
                              f"adaptation"}
        if block is None:
            return {"ok": False,
                    "reason": f"v0 scope: {mm['file']}::{mm['name']} could "
                              f"not be re-extracted from the working copy as "
                              f"a module-level class — refusing rather than "
                              f"guessing; needs human-reviewed adaptation"}
        try:
            cnode = ast.parse(block["code"]).body[0]
        except SyntaxError as e:
            return {"ok": False,
                    "reason": f"v0 scope: {mm['file']}::{mm['name']} "
                              f"extracted as code that does not compile "
                              f"({e}) — refusing rather than guessing; needs "
                              f"human-reviewed adaptation"}
        wall = class_characterization_wall(cnode)
        if wall:
            return {"ok": False,
                    "reason": f"v0 scope: {mm['file']}::{mm['name']} — "
                              f"{wall}"}
        blocks.append((mm, block))

    pinned = []
    for _ in range(n_scenarios):
        outs = [run_class_stub(block["code"], mm["name"])
                for mm, block in blocks]
        for (mm, _b), out in zip(blocks, outs):
            if out["construct"] != "ok":
                return {"ok": False,
                        "reason": f"v0 scope: {mm['file']}::{mm['name']} "
                                  f"cannot be instantiated through duck-typed "
                                  f"stubs ({out['construct']}) — its "
                                  f"constructor needs a real object v0 cannot "
                                  f"invent, and pinning a crash every sibling "
                                  f"shares would stay green for any body at "
                                  f"all; needs human-reviewed adaptation"}
        # the vacuity guard — the same law as "an empty input list pins zero
        # behavior", in class form. A class with no bases, no
        # class-level data, no constructor effect and no members produces an
        # EMPTY run, and an empty run matches every other empty run: the
        # characterization would certify any such class as interchangeable
        # with any other. Agreement on nothing is not agreement.
        if not any(_class_run_signature(out)[0] or out["class_attrs"]
                   or out["attrs"] or out["exercise"] for out in outs):
            mm = blocks[0][0]
            return {"ok": False,
                    "reason": f"v0 scope: {mm['file']}::{mm['name']} exposes "
                              f"nothing a stub run can observe — no base "
                              f"class to record a call against, no "
                              f"class-level data, no constructor effect and "
                              f"no members — so characterizing it pins zero "
                              f"behavior and would stay green for any other "
                              f"empty class; refusing rather than reporting "
                              f"a false green"}
        sigs = {_class_run_signature(out) for out in outs}
        if len(sigs) > 1:
            return {"ok": False,
                    "reason": f"copies disagree under stub characterization "
                              f"({outs}) — they are not one unit; refusing "
                              f"to merge"}
        pinned.append(outs[0])
    return {"ok": True, "pinned": pinned,
            "agreement": _scenario_agreement(len(blocks), n_scenarios)}


# The generated whole-class test emits its stub runtime FROM THE ENGINE'S OWN
# SOURCE rather than from a re-typed template copy. Two hand-maintained
# copies of one runtime would drift apart, a change landing in one and not
# the other; this is one copy.
_CLASS_RUNTIME_OBJECTS = (_StubProtocolGap, _StubRecorder, _StubClassMeta,
                          _make_stub_class,
                          _pin_repr, _scope_children, _scope_nodes,
                          _type_param_names, _enclosing_walrus_targets,
                          _scope_bindings, _free_of,
                          _comp_free, _scope_free, _expr_free_names,
                          _free_names, _class_free_names, _base_root_name,
                          _stub_call_args, _method_access, _call_signature,
                          _exercise_member, run_class_stub,
                          _class_run_signature)

# The async lane emits its stub runtime the SAME way
# — one copy, the engine's own source — instead of a second hand-typed
# template, which would drift from the engine copy as either one changed.
# run_async_stub pulls in the free-name/scope analysis and the stub
# recorder; `_class_free_names`/`_base_root_name` ride along because
# `_free_of` dispatches a nested ClassDef through them.
_ASYNC_RUNTIME_OBJECTS = (_StubProtocolGap, _StubRecorder, _pin_repr,
                          _scope_children, _scope_nodes, _type_param_names,
                          _enclosing_walrus_targets, _scope_bindings,
                          _free_of, _comp_free, _scope_free, _expr_free_names,
                          _base_root_name, _class_free_names, _free_names,
                          _stub_call_args, _call_signature, run_async_stub)


def _class_stub_runtime() -> str:
    return "\n\n".join(inspect.getsource(o).rstrip()
                       for o in _CLASS_RUNTIME_OBJECTS) + "\n"


def _async_stub_runtime() -> str:
    return "\n\n".join(inspect.getsource(o).rstrip()
                       for o in _ASYNC_RUNTIME_OBJECTS) + "\n"


_CLASS_TEST_HEAD = '''"""Whole-class characterization tests for duplicate
cluster {cid} — generated by AmbitGraph. The class is rebuilt under
DUCK-TYPED STUBS standing in for its base classes and every free
corpus-global it touches, then instantiated and exercised member by member —
never a corpus import. These PIN what the code does TODAY; green before the
merge and green after it is the proof of equivalence. Self-contained: no
imports of the scanned project's dependency tree.

The stub runtime below is emitted VERBATIM from the engine's own
ambitgraph.merge source rather than re-typed into a template, so there is
exactly one copy of it to fix.
"""
import ast
import asyncio
import builtins
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

SITES = {sites!r}
SHARED = ({shared_rel!r}, {canonical!r}, {shared_import!r})
PINNED = {pinned!r}

_MODULE_DUNDERS = frozenset({{"__name__", "__package__", "__spec__",
                             "__loader__", "__doc__"}})
_BUILTIN_NAMES = frozenset(dir(builtins)) - _MODULE_DUNDERS
_SCOPE_NODES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda,
                ast.ClassDef, ast.ListComp, ast.SetComp, ast.DictComp,
                ast.GeneratorExp)
_COMP_NODES = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)


'''


# never passed through .format() — f-strings and dict literals below are
# ordinary Python, not template braces
_CLASS_TEST_TAIL = '''

def _extract(text, name, hint_line=None):
    """The site's class block, bounded by a real parse — decorators and a
    Black/ruff-wrapped base list included, and a parse failure kept as a
    DISTINCT signal from "no such class" (the same UnparseableSource-vs-None
    distinction the engine's own extract_class makes). hint_line is a HINT
    only: the scan's recorded line is often wrong."""
    try:
        tree = ast.parse(text)
    except SyntaxError as e:
        return None, str(e)
    matches = [n for n in tree.body
               if isinstance(n, ast.ClassDef) and n.name == name]
    if not matches:
        return None, None
    if len(matches) > 1:
        containing = [n for n in matches if hint_line is not None
                      and n.lineno <= hint_line <= n.end_lineno]
        if len(containing) != 1:
            spans = " and ".join(f"lines {n.lineno}-{n.end_lineno}"
                                 for n in matches)
            return None, (f"{len(matches)} module-level classes named "
                          f"{name!r} ({spans}) — ambiguous, refusing to "
                          f"guess")
        node = containing[0]
    else:
        node = matches[0]
    # split on newline only, matching ast's own line
    # numbering (splitlines() also splits on a form feed and other rare
    # separators that ast does not treat as line breaks, which would
    # shift every line index and silently truncate the body here).
    lines = text.split(chr(10))
    start_node = node.decorator_list[0] if node.decorator_list else node
    start = start_node.lineno - 1
    end = node.end_lineno
    while end - 1 > start and not lines[end - 1].strip():
        end -= 1
    return "\\n".join(lines[start:end]), None


def _load(rel, name, hint_line):
    """The site's class source: its own class def if present, else resolved
    through the consolidation import to the shared unit (the runtime lookup,
    modeled statically). The delegation check is anchored to the EXACT
    module and symbol this plan wired — an import of the right NAME from
    somewhere else is a broken consolidation, not a passing one."""
    text = (REPO / rel).read_text(encoding="utf-8")
    code, err = _extract(text, name, hint_line)
    if err is not None:
        raise AssertionError(f"{rel}::{name} — {err}")
    if code is None:
        shared_rel, canonical, shared_import = SHARED
        pat = (r"^from\\s+" + re.escape(shared_import) + r"\\s+import\\s+"
               + re.escape(canonical)
               + (r"\\s+as\\s+" + re.escape(name) if name != canonical
                  else "") + r"\\s*$")
        assert re.search(pat, text, re.M), (
            f"{rel} does not delegate to the consolidation's shared module "
            f"({shared_import!r} import {canonical!r}) — the import is "
            f"missing, points elsewhere, or names a different symbol")
        stext = (REPO / shared_rel).read_text(encoding="utf-8")
        code, serr = _extract(stext, canonical, None)
        assert serr is None, (f"shared unit {shared_rel} does not parse "
                              f"under this Python ({serr})")
        assert code, f"shared unit {canonical} missing in {shared_rel}"
        code = re.sub(r"\\bclass " + re.escape(canonical) + r"\\b",
                      "class " + name, code, count=1)
    return code


def _check_site(rel, name, hint_line):
    code = _load(rel, name, hint_line)
    for case in PINNED:
        got = run_class_stub(code, name)
        assert _class_run_signature(got) == _class_run_signature(case), (
            f"{rel}::{name} changed behavior under stub characterization: "
            f"pinned {case}, got {got}")


def test_consolidated_files_are_valid_python():
    # the false-green guard: a consolidation import that cannot even
    # compile must turn this red BEFORE anyone trusts the merge
    for rel, _name, _line in SITES:
        compile((REPO / rel).read_text(encoding="utf-8"), rel, "exec")
    srel, _c, _i = SHARED
    p = REPO / srel
    if p.exists():
        compile(p.read_text(encoding="utf-8"), srel, "exec")


'''


def make_class_test_file(plan: dict, rec: dict) -> str:
    sites = [(mm["file"], mm["name"], mm.get("line"))
             for mm in plan["members"]]
    site_tests = "\n\n".join(
        f"def test_site_{i}_{re.sub(r'[^A-Za-z0-9]', '_', name)}():\n"
        f"    _check_site({rel!r}, {name!r}, {line!r})"
        for i, (rel, name, line) in enumerate(sites))
    head = _CLASS_TEST_HEAD.format(
        cid=plan["cluster_id"], sites=sites,
        shared_rel=plan["shared_module"], canonical=plan["canonical"],
        shared_import=plan["shared_module_import"], pinned=rec["pinned"])
    return head + _class_stub_runtime() + _CLASS_TEST_TAIL + site_tests + "\n"


def _parser_lines(text: str) -> list:
    """Split raw text into the lines Python's parser counts, each keeping its own ending.
    Logic: a line ends at LF, CR LF or a lone CR and nowhere else — the numbering
    the extractors give a plan — so a plan's offsets index this list exactly.

    @param text: a file's text, read without newline translation (str)
    @return: the lines with their endings attached; joined, they are the text again (list[str])
    """
    # newline="" makes readlines() end a line at "\n", "\r\n" or "\r" and hand the ending back as read
    return io.StringIO(text, newline="").readlines()


def _patch_lines(text: str) -> list:
    """Split text into the lines a patch is read by, each keeping its line feed.

    @param text: the text one side of a diff is built from (str)
    @return: the lines, each ending in its line feed except possibly the last (list[str])
    """
    # newline="\n" ends a line at a line feed only, which is how a patch's reader counts lines
    return io.StringIO(text, newline="\n").readlines()


def apply_merge(plan: dict, repo: Path) -> dict:
    """Step 3: write the shared unit, replace each site's def with the
    consolidation import. Nothing is discarded — every removed line is in
    the patch, and one revert of the patch restores it all."""
    repo = Path(repo)
    diffs = []
    shared_p = repo / plan["shared_module"]
    shared_p.parent.mkdir(parents=True, exist_ok=True)
    shared_p.write_text(plan["shared_code"], encoding="utf-8", newline="\n")
    diffs.append("".join(difflib.unified_diff(
        [], _patch_lines(plan["shared_code"]),
        fromfile="/dev/null", tofile=f"b/{plan['shared_module']}")))

    # group edits by file — two members of one cluster routinely live in the
    # SAME file,
    # and every edit's start/end is a PLAN-TIME offset into the file's
    # ORIGINAL lines. Applying them one at a time against a freshly re-read
    # file would let the first edit's line-count change
    # invalidate the second edit's offsets — slicing the wrong lines,
    # truncating the second member mid-body and eating everything after it,
    # silently, with a green diff. Applying every edit for one file in a
    # single pass against ONE line list, from the LAST offset to the first,
    # keeps every not-yet-applied offset valid throughout.
    by_file: dict = {}
    for e in plan["edits"]:
        by_file.setdefault(e["file"], []).append(e)

    for file, edits in by_file.items():
        p = repo / file
        # newline="" reads the file RAW — no universal-newline translation.
        # Reading with the default (translating) mode here and writing back
        # untranslated (newline="", as below) silently flips every CRLF
        # line in the file to LF, not just the touched ones: the file's
        # line count and content stay right, but the bytes on disk for
        # every UNTOUCHED line change, and the diff computed below (from
        # this same already-normalized text) never shows it.
        # _parser_lines keeps a literal "\r\n" as one line's ending, so
        # untouched lines keep their original ending; only the freshly
        # generated replacement lines (below) are LF, same as every other
        # generated-code write in this codebase.
        # Path.read_text() only gained a `newline` argument in Python 3.13;
        # this project's floor is 3.11, so the raw read goes
        # through Path.open() instead — it has always accepted `newline`.
        with p.open(encoding="utf-8", newline="") as f:
            old = f.read()
        # the plan's start/end count lines as the parser does, so the raw text is cut the
        # same way: str.splitlines would also cut at a form feed and its kin, which shifts
        # every later offset and replaces the wrong lines
        new_lines = _parser_lines(old)
        for e in sorted(edits, key=lambda e: e["start"], reverse=True):
            new_lines[e["start"]:e["end"]] = [e["replacement"] + "\n"]
        new = "".join(new_lines)
        p.write_text(new, encoding="utf-8", newline="")
        diffs.append("".join(difflib.unified_diff(
            _patch_lines(old), _patch_lines(new),
            fromfile=f"a/{file}", tofile=f"b/{file}")))
    return {"patch": "\n".join(diffs)}


_REPORT_CSS = """
:root { --ink:#1d232b; --dim:#5b6572; --line:#dde3ea; --bg:#f6f8fa;
        --card:#ffffff; --accent:#155eab; --ok:#1a6b3c; --warn:#8a4b08;
        --trust:#eaf3ff; }
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--ink);
       font:15px/1.5 system-ui, Segoe UI, sans-serif; }
main { max-width:980px; margin:0 auto; padding:12px 20px 60px; }
h1 { font-size:21px; margin:14px 0 4px; }
.sub { color:var(--dim); margin:0 0 16px; }
.trust { background:var(--trust); border-bottom:1px solid var(--line);
         padding:9px 20px; font-size:13.5px; text-align:center; }
.trust b { color:var(--accent); }
.demo { background:#fdf3e3; border:1px solid #edd9b0; border-radius:8px;
        padding:10px 14px; margin:12px 0; font-size:13.5px; }
.step { background:var(--card); border:1px solid var(--line);
        border-radius:8px; padding:12px 16px; margin:10px 0;
        display:flex; gap:14px; align-items:baseline; }
.step .n { background:var(--accent); color:#fff; border-radius:50%;
           min-width:26px; height:26px; display:inline-flex;
           align-items:center; justify-content:center; font-size:14px; }
.step .st { margin-left:auto; font-weight:600; color:var(--ok); }
.step .ev { color:var(--dim); font-size:13px; display:block; }
.await { background:var(--card); border:1px solid var(--line);
         border-left:4px solid var(--accent); border-radius:8px;
         padding:12px 16px; margin:16px 0; }
pre { background:var(--card); border:1px solid var(--line); border-radius:8px;
      padding:12px; overflow-x:auto; font:13px/1.45 Consolas, monospace; }
h2 { font-size:16px; margin:26px 0 8px; }
ul.members { margin:6px 0; padding-left:20px; }
code { font-family:Consolas, monospace; font-size:13px; }
"""


def build_merge_report(cluster: dict, plan: dict, rec: dict, steps: list,
                       diff_text: str, ratified: bool,
                       closing: str = None) -> str:
    closing = closing or ("the characterization tests ship alongside it "
                          "and keep guarding this behavior.")
    out = []
    w = out.append
    w(page_opening(f"AmbitGraph — safe merge {cluster['id']}", _REPORT_CSS))
    w('<div class="trust"><b>Nothing ships without you.</b> This consolidation '
      'is a reviewable change awaiting your approval — one revert of the '
      'patch below undoes it entirely.</div>')
    w("<main>")
    w(f"<h1>Safe merge — duplicate cluster {esc(cluster['id'])}</h1>")
    w(f'<p class="sub">{esc(cluster["size"])} '
      f'{count_word(cluster["size"], "copy", "copies")} · similarity '
      f'{esc(cluster["mean_similarity"])} · consolidated into one shared unit '
      f'<code>{esc(plan["shared_module"])}</code></p>')

    if not ratified:
        w('<div class="demo"><b>Demo run:</b> this cluster has NOT been '
          'ratified by a human yet. In production the executor runs only on '
          "clusters a reviewer ratified on the Cockpit's Audits → Ratify "
          'screen.</div>')

    if plan.get("cross_directory_import"):
        w('<div class="demo"><b>New import edge:</b> these copies live in '
          'different package directories, so the shared unit lands beside '
          'one of them and every OTHER copy now imports that directory at '
          'run time — a dependency that did not exist before. Revertible '
          'like everything else here, but worth reviewing on its own '
          'terms.</div>')

    w("<h2>The four-step safety sequence — what actually happened</h2>")
    for s in steps:
        w(f'<div class="step"><span class="n">{s["n"]}</span>'
          f'<span><b>{esc(s["title"])}</b>'
          f'<span class="ev">{esc(s["evidence"])}</span></span>'
          f'<span class="st">{esc(s["status"])}</span></div>')

    w(f'<p class="sub">{esc(rec.get("agreement", ""))} — the copies were '
      f'proven interchangeable before anything moved. The consolidation '
      f'means every copy now delegates to one shared unit; every removed '
      f'line is preserved in the patch.</p>')

    w("<h2>The copies</h2><ul class=\"members\">")
    for mm in plan["members"]:
        w(f'<li><code>{esc(mm["file"])}</code> · '
          f'<code>{esc(mm["name"])}</code></li>')
    w("</ul>")

    w("<h2>The reviewable change (unified patch)</h2>")
    w(f"<pre>{esc(diff_text)}</pre>")

    w(f'<div class="await"><b>Awaiting your approval.</b> Apply the patch in '
      f'your own review flow (or revert it with one command) — '
      f'{esc(closing)}</div>')
    w("</main>\n</body>\n</html>")
    return "\n".join(out)


# ── merge-status carry ───────────────────────────────────────────────────────
# Rulings carry across delta re-scans (ratify.carry_rulings); merge state
# needs a persisted record too, because a marker dir globbed per run alone
# would let a merged cluster from one scan resurface in a later delta
# re-scan as merely "ruled". These two functions are the ruling-carry
# discipline applied to merges, matched by MEMBER ANCHOR SET — never rank,
# never cluster id (ids can renumber in older artifacts).

def merge_record(cluster: dict, run_name: str = "") -> dict:
    """One map/merged_map.json record: a cluster whose change set was BUILT.
    cluster_id is provenance for humans; member_anchors is the identity."""
    rec = {"cluster_id": cluster.get("id"),
           "member_anchors": sorted({m["anchor"]
                                     for m in cluster.get("members") or []}),
           "status": "built",
           "from": run_name}
    # a finding refactored between scans retires its id and mints a new one;
    # the record names the thread so the map reads as one finding, not three
    if cluster.get("succeeds"):
        rec["succeeds"] = str(cluster["succeeds"])
    return rec


def carry_merges(baseline_merged: dict, current_dup: dict,
                 baseline_name: str = "",
                 current_anchors: set | None = None) -> dict:
    """Carry every baseline merge record onto a fresh scan. Honest states,
    decided by whether the merged sites still cluster together:

    - built: the change set exists but the sites STILL cluster — a merge
      awaiting landing (e.g. a reviewable patch produced but not yet applied
      to the scanned code by the deploy step). Never reported as a regression.
    - landed: the sites ride in this scan as units but no longer cluster
      together — the merge is in the scanned code.
    - out-of-view: fewer than two of the sites appear in this scan's UNITS
      at all (pass current_anchors to enable the check) — absence from
      scope is never evidence of landing.
    - regressed: LANDED once, and the same sites cluster AGAIN. Loud —
      never silently 'ruled', never silently still-'merged'.
    """
    cur = [(c.get("id"), {m["anchor"] for m in c.get("members") or []})
           for c in (current_dup or {}).get("clusters") or []]
    records = []
    for rec in (baseline_merged or {}).get("clusters") or []:
        anchors = set(rec.get("member_anchors") or [])
        prior = rec.get("status") or "built"
        hit = next(((cid, s) for cid, s in cur
                    if len(anchors & s) >= 2), None)
        # everything the baseline record carries rides VERBATIM except the
        # fields this carry computes — provenance like landed_receipt is
        # audit evidence and must survive every delta
        out = {k: v for k, v in rec.items()
               if k not in ("status", "current_cluster_id")}
        out["member_anchors"] = sorted(anchors)
        out["from"] = rec.get("from") or baseline_name or "baseline"
        if hit is not None:
            out["status"] = ("regressed" if prior in ("landed", "regressed")
                             else "built")
            out["current_cluster_id"] = hit[0]
        elif (current_anchors is not None
                and len(anchors & set(current_anchors)) < 2):
            out["status"] = "out-of-view"
        else:
            out["status"] = "landed"
        records.append(out)
    return {"clusters": records}


# ── record-landed ────────────────────────────────────────────────────────────
# The audit evidence that a BUILT change set actually reached the target repo —
# recorded by a command rather than by hand-editing merged_map.json, which
# could record a false success. Identity is the MEMBER-ANCHOR SET (the same law
# carry_merges enforces); landed_receipt rides verbatim through every later
# carry as this record's audit trail.

def stamp_landed_receipt(rec: dict, receipt: dict, note: str | None = None) -> dict:
    """The stamping shape: landed_receipt (and an optional note) inserted right
    after the record's own fields, with status re-appended LAST — the same
    position carry_merges always leaves status in when it recomputes a
    record (it drops status, then re-adds it), so a record that later rides
    through a delta re-scan keeps reading the same way. Stamping never
    changes status itself; only a later carry (built -> landed/regressed)
    does that, and it preserves landed_receipt verbatim when it does.

    A `note` already on the record is audit evidence too (carry_merges
    carries it verbatim across scans) — a re-stamp that passes no NEW note
    (e.g. a --force correction) must carry the existing one forward rather
    than silently dropping it. An explicit new note replaces it."""
    out = {k: v for k, v in rec.items()
           if k not in ("status", "landed_receipt", "note")}
    out["landed_receipt"] = dict(receipt)
    kept_note = note if note else rec.get("note")
    if kept_note:
        out["note"] = kept_note
    out["status"] = rec.get("status")
    return out


def record_landed(merged_map: dict, cluster_id: str, *, client_commit: str,
                  deployed_tip: str, verified_by: str,
                  note: str | None = None, force: bool = False) -> dict:
    """Resolve `cluster_id` to exactly one BUILT record and stamp its
    landed_receipt. Fails closed, in plain words, on every ambiguity —
    never guesses, never writes a half receipt. Returns {"ok": False,
    "reason": ...} or {"ok": True, "record": <stamped>, "map": <new map>,
    "anchor_count": int, "overwritten": bool}. The caller (the CLI) owns
    reading/parsing the file and deciding whether the shape it handed in
    even qualifies as a map at all -- but this refuses that too, rather
    than trusting every caller to have checked."""
    if not isinstance(merged_map, dict) \
            or not isinstance(merged_map.get("clusters"), list):
        return {"ok": False,
                "reason": "merged_map has no 'clusters' list — not a "
                          "recognizable merge map"}
    clusters = merged_map["clusters"]
    matches = [i for i, r in enumerate(clusters)
               if isinstance(r, dict) and r.get("cluster_id") == cluster_id]
    if not matches:
        known = sorted({r.get("cluster_id") for r in clusters
                        if isinstance(r, dict) and r.get("cluster_id")})
        return {"ok": False,
                "reason": f"cluster {cluster_id!r} is not present in this "
                          f"merged map"
                          + (f" (present: {', '.join(known)})"
                             if known else "")}
    if len(matches) > 1:
        return {"ok": False,
                "reason": f"cluster {cluster_id!r} matches {len(matches)} "
                          f"records in this merged map — ambiguous, "
                          f"refusing to guess which one to stamp"}
    idx = matches[0]
    rec = clusters[idx]
    # identity is the member-anchor set (the code law) — a record with none
    # cannot be confirmed as anything, so it cannot be landed either
    anchors = rec.get("member_anchors") or []
    if not anchors:
        return {"ok": False,
                "reason": f"cluster {cluster_id!r} has no member_anchors — "
                          f"cannot confirm its identity; refusing"}
    status = rec.get("status")
    if status != "built":
        return {"ok": False,
                "reason": f"cluster {cluster_id!r} is {status!r}, not "
                          f"'built' — a landed receipt only stamps a BUILT "
                          f"record"}
    had_receipt = bool(rec.get("landed_receipt"))
    if had_receipt and not force:
        return {"ok": False,
                "reason": f"cluster {cluster_id!r} already has a "
                          f"landed_receipt — refusing to overwrite it "
                          f"silently; pass --force to re-stamp"}
    missing = [f for f, v in (("client_commit", client_commit),
                              ("deployed_tip", deployed_tip),
                              ("verified_by", verified_by))
               if not (v and v.strip())]
    if missing:
        return {"ok": False,
                "reason": f"missing required "
                          f"{count_word(len(missing), 'field', 'fields')} for the "
                          f"landed receipt: {', '.join(missing)} — refusing to "
                          f"write a half receipt"}
    receipt = {"client_commit": client_commit.strip(),
              "deployed_tip": deployed_tip.strip(),
              "verified_by": verified_by.strip()}
    clean_note = note.strip() if note and note.strip() else None
    stamped = stamp_landed_receipt(rec, receipt, clean_note)
    new_clusters = list(clusters)
    new_clusters[idx] = stamped
    new_map = dict(merged_map)
    new_map["clusters"] = new_clusters
    return {"ok": True, "record": stamped, "map": new_map,
            "anchor_count": len(anchors), "overwritten": had_receipt}


def stale_members(cluster: dict, repo, scan_dir):
    """Members whose file no longer matches what the SCAN recorded.

    A merge plan is grown from anchor LINES the scan wrote down; if the
    file moved since, those lines point at other code. Cutting anyway is
    the mis-anchor class, and blaming the copies for "drifting apart" is a
    false diagnosis.

    Returns a list of {file, recorded_sha, now_sha, recorded_bytes,
    now_bytes} — empty when every member matches — or None when the scan
    kept no manifest, which is UNVERIFIABLE and must never read as a pass.
    The file on disk is hashed as the scan reads it, so a file that opens
    with a byte-order mark, or is not UTF-8, matches its own record.
    """
    import json as _json

    from .inventory import text_sha1

    repo, scan_dir = Path(repo), Path(scan_dir)
    inv_p = scan_dir / "inventory.json"
    if not inv_p.exists():
        return None
    try:
        manifest = _json.loads(inv_p.read_text(encoding="utf-8"))["manifest"]
    except (ValueError, KeyError, OSError):
        return None
    recorded = {e["path"]: e for e in manifest}

    stale = []
    for f in dict.fromkeys(m["file"] for m in cluster.get("members", [])):
        p = repo / f
        if not p.exists():
            continue                    # the planner's own "member missing"
        e = recorded.get(f)
        # a manifest entry with no sha proves NOTHING — and `startswith("")`
        # is true for every file on earth, so an absent value would defeat
        # the whole gate
        rec = str((e or {}).get("sha1") or "").lower()
        try:
            raw = p.read_bytes()
        except OSError:                 # a directory in its place, a lock,
            raw = None                  # a permission error — never a crash
        now = text_sha1(raw) if raw is not None else None
        if rec and now is not None and now.startswith(rec):
            continue
        stale.append({"file": f,
                      "recorded_sha": (e or {}).get("sha1"),
                      "now_sha": now[:12] if now else None,
                      "recorded_bytes": (e or {}).get("bytes"),
                      "now_bytes": len(raw) if raw is not None else None})
    return stale
