"""The parameterized consolidation engine.

WHAT THIS IS, from scratch. The literal safe-merge path (`merge.py`)
consolidates copies that are byte-identical: it deletes each site's
definition and replaces it with a one-line import of one shared unit. Few
real duplicates are byte-identical, so that path leaves most clusters alone.
The alpha-equivalence detector (in `merge.py`) shows WHY: some drifted
clusters are identical logic that differs only at a small set of discrete
FREE NAMES — the entity class per platform, and its like. This module is
what such a cluster can become: ONE shared implementation with each
divergent free name lifted to an explicit keyword-only parameter, every
member site rewritten to call it with its own binding, and the change proven
PER SITE by that site's own characterization tests.

THE THREE LAWS THIS MODULE EXISTS TO KEEP.

 1. NEVER AUTOMATIC. A parameterized consolidation changes the SHAPE of code
    at every call site, and nothing in the source can answer whether a
    difference is a parameter or a distinction the team wants to keep.
    So it applies only behind a recorded human ratification, carried
    by the existing rulings channel with `decided_by` provenance
    naming the human verbatim, and identifying THE PROPOSAL BY CONTENT HASH
    so a ratification cannot cover a since-changed proposal. `--demo` does
    not waive it: the demo waiver covers a LITERAL consolidation of
    byte-identical text, which is a different question. `check_ratification`
    takes no waiver argument, so no caller can pass one. The proposal
    itself, carrying the whole shared implementation, is written into the
    artifact directory before that check. With `--execute`, the provability
    check that fills the proposal runs before it too: each site's own async
    def is executed in this process with stand-ins for the names it reads
    from its module, while Python's builtins and any import the body
    performs are real, so that run happens before any human has ruled.

 2. THE PARTITION LAW. Every free name the shared body references is
    exactly one of two things: a substitution point, or a name the
    PORTABILITY GATE proved identical at every site. A name that is neither
    refuses the cluster. The substitution table describes the differences
    the tool FOUND; the gate establishes there are no others. Neither half
    is sufficient — a table without a gate would have consolidated a real
    drifted cluster and silently changed a project's behavior.

 3. SAMPLED-BEHAVIOR EQUALITY IS NEVER MERGE EVIDENCE. The literal
    lane's recorder compares every copy's trace and refuses if they differ.
    Here the copies are SUPPOSED to differ — one constructs `DemoRelay`, the
    next `DemoDimmer`. That check is not deleted (deleting a refusal is
    how false greens are born); it is REPLACED by per-site pins: each site's
    trace is stored under its own key, nothing is required to agree with
    anything, and each site is required to still equal ITSELF, before the
    change and after it. Characterization runs in ONE direction only.

WHAT THIS ENGINE REFUSES — narrowings, stated not hidden:

  - a substitution point inside the SIGNATURE (an annotation or a default).
    Expressing it would require the shared unit's own
    default to reference the parameter it is a default FOR, which this engine
    cannot write. It refuses rather than emit a shared unit that NameErrors
    at def time.
  - a cluster whose sites span more than one directory. A cross-directory
    parameterized hoist stacks a new inbound import edge (the import-cycle
    hazard `merge.py` guards against) on top of a shape change at every
    site, and this engine cannot prove the cycle absent.
  - a SYNC body. The per-site pin runs the extracted unit via asyncio,
    with duck-typed stubs for its parameters and the names it reads from
    its module; the sync lane's literal `--inputs` characterization is not
    a shape a parameterized cluster can use.
  - a decorated unit, and `**kwargs` in the medoid's signature.

Every one of those is a refusal in plain words, never a traceback, and every
one leaves the working copy untouched.
"""
import ast
import asyncio
import hashlib
import inspect
import io
import json
import keyword
import re
import tokenize
from pathlib import Path

from .duplication import is_same_site
from .explain import count_word     # ambitgraph/explain.py: the package's one word chooser
from .html_safe import esc, page_opening
from .merge import (AmbiguousAnchor, UnparseableSource, _base_root_name,
                    _call_signature, _class_free_names,
                    _classify_cluster_identity, _comp_free,
                    _enclosing_walrus_targets, _expr_free_names, _free_names,
                    _free_of, _module_level_stmts,
                    _one_module_level_binding, _pin_repr, _REPORT_CSS,
                    _resolve_free_names, _resolve_member_unit,
                    _scope_bindings, _scope_children, _scope_free,
                    _scope_nodes, _stub_call_args, _StubProtocolGap,
                    _StubRecorder, _type_param_names,
                    _unprovable_method_default, apply_merge, extract_def,
                    merge_record, normalize_def)

# The divergence bound: a parameterized cluster may differ only at a small,
# finite set of free names; three is the bound and
# anything past it refuses rather than being silently truncated. A cluster
# with more holes than this is a template, and a template is a design
# decision no static comparison should be making on somebody's behalf.
MAX_SUBSTITUTION_POINTS = 3

# The fixed-N truncation defense. At a SINGLE `_StubRecorder._ITER_N`, a body
# that truncates iteration to a fixed count (`list(X)[:2]`, an
# `enumerate`/`islice` cap, a manual `break`) pins IDENTICALLY to honest
# unbounded iteration whenever that fixed count equals `_ITER_N` — and
# `a, b = X` unpacking is the same shape at its worst: clean at N==2, a
# `ValueError` on any real list longer than 2. Every site is characterized
# at BOTH values here and both pins must agree (`record_parameterized_
# outputs`, `_check_site` in the generated test file): raising N past a
# small fixed truncation reveals it, and the unpack case raises outright
# once N exceeds 2. 7 is chosen large enough to exceed the
# "first 2, first 3" truncations code plausibly writes, while
# staying cheap to run twice per site. It does NOT prove anything against
# a fixed truncation at k >= 7; that residual gap is named, not hidden —
# see `_StubRecorder`'s own docstring for the full account.
_DUAL_ITER_N = (2, 7)

_RULING_VALUES = ("ratified", "rejected")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
# a repr that cannot reproduce itself across runs, or that carries a BOUND
# name consolidation legitimately renames
_UNSTABLE_REPR = re.compile(
    r"<(function|generator object|coroutine object|async_generator object|"
    r"bound method)\b")


def _no(reason: str) -> dict:
    return {"ok": False, "reason": reason}


# ── (1) the proposal generator ─────────────────────────────────────────────

def _resolve_members(cluster: dict, repo: Path):
    """Every member's extracted unit, or an honest refusal. The same reads
    and the same four failure modes `plan_merge` already names — reused
    verbatim rather than re-derived, so both lanes refuse a broken anchor in
    the same words."""
    members = []
    for m in cluster["members"]:
        p = repo / m["file"]
        if not p.exists():
            return None, _no(f"member file missing: {m['file']} — nothing to "
                             f"propose from")
        try:
            text = p.read_text(encoding="utf-8")
        except UnicodeDecodeError as e:
            return None, _no(f"{m['file']} is not valid UTF-8 ({e}) — v0 "
                             f"cannot inspect it; needs human-reviewed "
                             f"adaptation")
        try:
            name, block = _resolve_member_unit(text, m["anchor"],
                                                m.get("line"))
        except UnparseableSource as e:
            return None, _no(f"{m['file']} does not parse under this Python "
                             f"({e}) — v0 cannot inspect it; needs "
                             f"human-reviewed adaptation")
        except AmbiguousAnchor as e:
            return None, _no(f"{m['file']}::{m['anchor'].split('::')[-1]} is "
                             f"ambiguous ({e}) — needs human-reviewed "
                             f"adaptation")
        if block is None:
            return None, _no(f"v0 scope: {m['anchor']} is not a module-level "
                             f"function def or class def; nested and prose "
                             f"anchors need human-reviewed adaptation")
        members.append({**m, "name": name, "block": block})
    return members, None


def _binding_evidence(tree: ast.Module, name: str, file: str):
    """WHERE a site binds NAME, quoted with its line — `file:LINE: the
    statement`. `_module_level_binding` proves WHAT the binding is; this
    reads the same statements again for the line the proposal quotes, so a
    reviewer can go look. A cell the tool had to invent is a behavior the
    tool invented, so a cell always points at a real line."""
    found = None
    for node in _module_level_stmts(tree.body):
        if _one_module_level_binding(node, name, file) is not None:
            if found is not None:
                return None            # rebound: last-write-wins, unprovable
            found = node
    if found is None:
        return None
    try:
        text = ast.unparse(found)
    except Exception:                  # pragma: no cover - unparse is total
        text = f"<{type(found).__name__}>"
    return f"{file}:{found.lineno}: {text}"


def _snake(name: str) -> str:
    """The parameter is named after the MEDOID's own binding at that
    point, converted to snake_case. Deterministic, traceable back to the
    source, no semantic guessing. It sometimes reads oddly (`demo_relay`
    bound to `DemoDimmer` at the dimmer site) and that oddity is a
    feature of the honest version: the tool declines to decide that the
    parameter "is really the entity class". A human may rename it during
    ratification, and the ratified name is what gets built."""
    name = name.replace(".", "_")
    out = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", "_", name)
    out = re.sub(r"[^0-9A-Za-z_]", "_", out).lower().strip("_")
    if not out or not out[0].isalpha() and out[0] != "_":
        out = "p_" + out
    if keyword.iskeyword(out):
        out += "_"
    return out


def _all_bound_names(fdef) -> set:
    """Every name BOUND anywhere inside the unit, at ANY scope depth.

    A substitution point whose spelling is ALSO bound somewhere inside the
    body — a comprehension variable, a nested function's local, an `except
    ... as` name — is not a clean template hole: the same spelling means two
    things in one unit, and `_rewrite_points` would rewrite the binding
    occurrence along with the free one. It might come out equivalent; "might"
    is not the standard here, so this guard refuses instead.

    Deliberately FLAT and over-broad — one walk of the whole subtree, no
    scope analysis. The engine's `_scope_bindings` answers a different and
    narrower question (what does THIS frame bind), and would miss every
    nested frame: a comprehension binding `DemoSwitch` would not
    register at all. For a refusal guard, over-refusing fails safe and
    under-refusing is a false green, so the coarse walk is the correct
    instrument."""
    out = {fdef.name}
    for node in ast.walk(fdef):
        if isinstance(node, ast.Name) and isinstance(node.ctx,
                                                     (ast.Store, ast.Del)):
            out.add(node.id)
        elif isinstance(node, ast.arg):
            out.add(node.arg)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                               ast.ClassDef)):
            out.add(node.name)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            out.add(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for al in node.names:
                out.add((al.asname or al.name).split(".")[0])
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            out.update(node.names)
        elif isinstance(node, ast.MatchAs) and node.name:
            out.add(node.name)
        elif isinstance(node, ast.MatchStar) and node.name:
            out.add(node.name)
    return out


def _signature_nodes(fdef):
    """Every node that belongs to the SIGNATURE rather than the body —
    annotations, defaults, the return annotation, decorators."""
    a = fdef.args
    for arg in (a.posonlyargs + a.args + a.kwonlyargs
                + ([a.vararg] if a.vararg else [])
                + ([a.kwarg] if a.kwarg else [])):
        if arg.annotation is not None:
            yield from ast.walk(arg.annotation)
    for d in list(a.defaults) + [d for d in a.kw_defaults if d is not None]:
        yield from ast.walk(d)
    if fdef.returns is not None:
        yield from ast.walk(fdef.returns)
    for d in fdef.decorator_list:
        yield from ast.walk(d)


def _point_positions(fdef, kind: str, point: str) -> list:
    """Every node in the unit that IS this substitution point."""
    out = []
    for node in ast.walk(fdef):
        if kind == "attr" and isinstance(node, ast.Attribute):
            try:
                if ast.unparse(node) == point:
                    out.append(node)
            except Exception:          # pragma: no cover - unparse is total
                pass
        elif kind == "name" and isinstance(node, ast.Name) \
                and node.id == point:
            out.append(node)
    return out


def _char_col(lines: list, lineno: int, byte_col: int) -> int:
    """Turn a parser column on one line into a character column on that line.

    The parser reports col_offset and end_col_offset in UTF-8 bytes, while the
    lines here are text sliced by character; without the conversion, a
    character wider than one byte earlier on the line moves every edit to its
    right off the name it was meant to replace.
    """
    return len(lines[lineno - 1].encode("utf-8")[:byte_col].decode("utf-8"))


def _rewrite_points(code: str, points: list) -> str:
    """Replace each substitution point with its parameter name, by POSITION
    off a real parse — never a regex over source (a regex would rewrite the
    same spelling inside a string literal or a comment)."""
    tree = ast.parse(code)
    fdef = tree.body[0]
    lines = code.split("\n")
    spans = []
    for p in points:
        for node in _point_positions(fdef, p["kind"], p["point"]):
            spans.append((
                node.lineno, _char_col(lines, node.lineno, node.col_offset),
                node.end_lineno,
                _char_col(lines, node.end_lineno, node.end_col_offset),
                p["parameter"]))
    for lineno, col, end_lineno, end_col, text in sorted(spans, reverse=True):
        if lineno == end_lineno:
            ln = lines[lineno - 1]
            lines[lineno - 1] = ln[:col] + text + ln[end_col:]
        else:                          # an attribute point can span lines
            head = lines[lineno - 1][:col] + text
            lines[lineno - 1:end_lineno] = [head + lines[end_lineno - 1]
                                            [end_col:]]
    return "\n".join(lines)


def _paren_span(code: str, name: str):
    """(open, close) token positions of the parameter list of the
    module-level def named NAME, and the position of the `:` that ends its
    header — read from a real tokenization, so a default containing a paren,
    a multi-line signature, or a subscripted return annotation cannot
    confuse it. Returns None — never raises — when the source cannot be
    tokenized at all, so the caller refuses in plain words rather than
    letting a TokenError escape as a raw traceback."""
    try:
        toks = list(tokenize.generate_tokens(io.StringIO(code).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return None
    for i, t in enumerate(toks):
        if t.type != tokenize.NAME or t.string != "def":
            continue
        j = i + 1
        while j < len(toks) and toks[j].type != tokenize.NAME:
            j += 1
        if j >= len(toks) or toks[j].string != name:
            continue
        k = j + 1
        while k < len(toks) and toks[k].string != "(":
            k += 1
        depth, close = 0, None
        while k < len(toks):
            s = toks[k].string
            if s in "([{":
                depth += 1
            elif s in ")]}":
                depth -= 1
                if depth == 0:
                    close = toks[k]
                    break
            k += 1
        if close is None:
            return None
        # the header ends at the first `:` at bracket depth 0 AFTER the
        # parameter list — a subscripted return annotation (`-> dict[str,
        # int]:`) has colons of its own inside brackets, so depth is tracked
        # again from scratch here rather than reused
        k, depth = k + 1, 0
        while k < len(toks):
            s = toks[k].string
            if s in "([{":
                depth += 1
            elif s in ")]}":
                depth -= 1
            elif toks[k].type == tokenize.OP and s == ":" and depth == 0:
                return close.start, toks[k].end
            k += 1
        return None
    return None


def _insert_at(code: str, pos, text: str) -> str:
    lines = code.split("\n")
    row, col = pos
    lines[row - 1] = lines[row - 1][:col] + text + lines[row - 1][col:]
    return "\n".join(lines)


def _add_keyword_only_params(code: str, name: str, params: list):
    """Append PARAMS to the def's signature as KEYWORD-ONLY parameters.
    A positional parameter appended to a signature can be filled by
    accident by a caller passing one extra positional argument; a
    keyword-only one cannot, and it makes the binding readable at the call
    (`demo_relay=DemoDimmer`). Returns (code, None) or (None, reason)."""
    span = _paren_span(code, name)
    if span is None:
        return None, ("v0 could not locate the parameter list of "
                      f"`{name}` in its own extracted source — refusing "
                      f"rather than editing a signature it cannot read")
    close, _colon = span
    fdef = ast.parse(code).body[0]
    a = fdef.args
    if a.kwarg is not None:
        return None, (f"`{name}` already takes `**{a.kwarg.arg}` — v0 cannot "
                      f"express a new keyword-only parameter after it; needs "
                      f"human-reviewed adaptation")
    joined = ", ".join(params)
    # a bare `*` is needed only when the signature has no keyword-only
    # section yet; after `*args` or an existing `*`, a plain name is
    # ALREADY keyword-only and a second `*` is a SyntaxError
    star = "" if (a.vararg is not None or a.kwonlyargs) else "*, "
    lines = code.split("\n")
    before = lines[close[0] - 1][:close[1]].rstrip()
    lead = "" if (not before or before.endswith(("(", ","))) else ", "
    # when the closing paren sits alone on its own line (a common multi-
    # line-signature style — Black/ruff put it flush with the `def`), the
    # insertion point is column 0 of that line, and writing the clause there
    # would break the visual indentation of every parameter above it, so the
    # clause takes the indentation of the nearest actual parameter line.
    indent = ""
    if not before:
        prev = next((lines[i] for i in range(close[0] - 2, -1, -1)
                    if lines[i].strip()), "")
        indent = prev[:len(prev) - len(prev.lstrip())]
    out = _insert_at(code, close, f"{indent}{lead}{star}{joined}")
    # mechanical self-check: the edit must have produced exactly the
    # requested keyword-only parameters, with no defaults. A signature
    # rewrite that "looked right" is not evidence.
    try:
        new = ast.parse(out).body[0]
    except SyntaxError as e:
        return None, (f"the parameterized signature for `{name}` does not "
                      f"parse ({e}) — refusing to emit a shared unit v0 "
                      f"cannot itself read")
    got = [x.arg for x in new.args.kwonlyargs]
    if got[-len(params):] != params or \
            any(d is not None for d in new.args.kw_defaults[-len(params):]):
        return None, (f"the parameterized signature for `{name}` did not "
                      f"come out as expected (got keyword-only {got}) — "
                      f"refusing rather than emitting a shape v0 cannot "
                      f"prove")
    return out, None


def _docstring_span(code: str, fdef):
    """The site's own docstring, verbatim from its source — the shim keeps
    it, because the shared unit inherits the MEDOID's docstring and
    that one is wrong for every other site."""
    body = fdef.body
    if not body or not isinstance(body[0], ast.Expr) \
            or not isinstance(body[0].value, ast.Constant) \
            or not isinstance(body[0].value.value, str):
        return None
    lines = code.split("\n")
    return "\n".join(lines[body[0].lineno - 1:body[0].end_lineno])


def _comments(code: str) -> list:
    try:
        return [t.string for t in
                tokenize.generate_tokens(io.StringIO(code).readline)
                if t.type == tokenize.COMMENT]
    except (tokenize.TokenError, IndentationError):   # pragma: no cover
        return []


def _forward_args(fdef, points) -> str:
    a = fdef.args
    parts = [x.arg for x in a.posonlyargs + a.args]
    if a.vararg is not None:
        parts.append("*" + a.vararg.arg)
    parts += [f"{x.arg}={x.arg}" for x in a.kwonlyargs]
    parts += [f"{p['parameter']}={p['binding']}" for p in points]
    return ", ".join(parts)


def _shim(member, plan_bits, points):
    """The site's own definition, kept and turned into a one-line
    delegation. Generated from the SITE's signature, never the medoid's:
    parameter names are BOUND names, so alpha-equivalence permits them to
    differ, and a caller passing one by keyword breaks if the signature is
    replaced. The shim adds no calls and no branches, so it is invisible to
    the characterization trace."""
    code = member["block"]["code"]
    fdef = ast.parse(code).body[0]
    span = _paren_span(code, member["name"])
    if span is None:
        return None, (f"v0 could not read the header of "
                      f"{member['file']}::{member['name']} out of its own "
                      f"extracted source — refusing rather than composing a "
                      f"delegation from a signature it cannot see")
    colon = span[1]
    lines = code.split("\n")
    header = "\n".join(lines[:colon[0] - 1]
                       + [lines[colon[0] - 1][:colon[1]]])
    doc = _docstring_span(code, fdef)
    call = _forward_args(fdef, points)
    kw = "await " if member["block"].get("is_async") else ""
    alias = plan_bits["alias"]
    one = f"    return {kw}{alias}({call})"
    body = one if len(one) <= 79 else \
        f"    return {kw}{alias}(\n        {call}\n    )"
    out = [f"from {plan_bits['import']} import "
           f"{plan_bits['canonical']} as {alias}", "", "", header]
    if doc:
        out.append(doc)
    out.append(body)
    return "\n".join(out), None


def plan_parameterized_merge(cluster: dict, repo, *, prove: bool = False) -> dict:
    """The PROPOSAL. Writes nothing, decides nothing — it produces the
    artifact a human is asked to rule on, or refuses in plain words.
    (Steps 1-3 of the safety sequence.)

    `prove` runs the per-site proof DRY here, so the
    proposal carries "provable / not provable, and why" BEFORE anyone
    rules. It defaults OFF because that proof EXECUTES the scanned repo's
    own code, which `cli.py`'s `--execute` wall exists to authorize; with
    it off the proposal still carries the line, as an explicit NOT CHECKED
    (see `_provability`). Executes nothing unless `prove` is set."""
    repo = Path(repo)
    if is_same_site(cluster):
        described = len(cluster.get("members") or [])    # units pointing at the one site
        return _no(f"{cluster.get('id')} is a same-site scan artifact "
                   f"({described} {count_word(described, 'unit', 'units')} "
                   f"describing one code site) — not duplication; there is nothing to "
                   f"parameterize")
    members, bad = _resolve_members(cluster, repo)
    if bad:
        return bad

    kinds = {mm["block"]["kind"] for mm in members}
    if len(kinds) > 1:
        where = ", ".join(f"{mm['file']}::{mm['name']} is a "
                          f"{mm['block']['kind']}" for mm in members)
        return _no(f"this cluster mixes a class and a function across its "
                   f"sites ({where}) — they are not one unit; refusing to "
                   f"parameterize")
    kind = kinds.pop()
    if kind == "class":
        # class-shaped divergence (a base class, a decorator, a class
        # keyword) is marked STRICT by the comparison and is never a
        # substitution point, so the subclass-hook carrier can never fire;
        # the refusal below names that limit outright.
        return _no("this cluster's members are whole classes — the only "
                   "differences a class can carry that a parameter could "
                   "stand in for are base classes, decorators and "
                   "class-keyword positions, and v0 refuses those "
                   "permanently (a different base class is different "
                   "inherited behavior, not a template hole); refusing to "
                   "parameterize a class")
    medoid = next((mm for mm in members
                   if mm["anchor"] == cluster.get("medoid")), members[0])

    if len({normalize_def(mm["block"]["code"], mm["name"])
            for mm in members}) == 1:
        return _no("these copies are byte-identical once each side's own "
                   "name is blanked — there is nothing to parameterize; "
                   "this cluster belongs to the literal consolidation path, "
                   "not this one")

    classification = _classify_cluster_identity(members, kind, medoid)
    if classification["rung"] == "alpha_equivalent":
        # identical after a bound-name renaming, with ZERO free-name
        # divergence: there is no difference for a parameter to carry, so a
        # parameterized form would invent a parameter that is handed the
        # same value at every site. That is a different question (the
        # keyword-contract one the literal lane records) and not this one.
        return _no("these copies are already identical after a bound-name "
                   "renaming — there are no substitution points, so there "
                   "is nothing for a parameter to carry. This cluster's "
                   "open question belongs to the literal consolidation "
                   "path, not this one")
    if classification["rung"] != "parameterizable":
        why = classification.get("reason", "")
        return _no(f"this cluster is on the `{classification['rung']}` rung, "
                   f"not `parameterizable`"
                   + (f" ({why})" if why else "")
                   + " — v0 parameterizes only a cluster whose copies are "
                     "identical after a bound-name renaming EXCEPT for a "
                     "small set of discrete free names; refusing to "
                     "parameterize drifted code")

    fdef = ast.parse(medoid["block"]["code"]).body[0]
    if fdef.decorator_list:
        return _no(f"`{medoid['name']}` is decorated — what a decorated "
                   f"definition actually calls is not provable through stub "
                   f"characterization, so v0 cannot prove a parameterized "
                   f"form behaves as each site does today; refusing")

    # The per-site pin (`run_module_stub`) only knows how to run an
    # extracted unit as a coroutine — a SYNC body can never be
    # characterized at all. The refusal therefore fires here, at the
    # proposal, before a human is asked to read and ratify a proposal that
    # `--execute` could never complete, using the SAME words
    # `run_module_stub` uses for the identical fact.
    sync_sites = [mm for mm in members if not mm["block"].get("is_async")]
    if sync_sites:
        where = ", ".join(f"{mm['file']}::{mm['name']}" for mm in sync_sites)
        return _no(f"{where} is not an async def — v0's per-site pin runs "
                   f"the extracted unit as a coroutine under stubs, so a "
                   f"sync body can never be characterized; refusing at the "
                   f"proposal rather than asking you to ratify (and "
                   f"--execute) a consolidation v0 can never carry out")

    # the shim is generated from the SITE's own signature, never the
    # medoid's — a keyword-only parameter is a BOUND name, so alpha-
    # equivalence permits a non-medoid site to spell it differently.  But
    # the shared unit's signature is built from the MEDOID's keyword-only
    # names, and the shim forwards each of the site's OWN keyword-only
    # names verbatim (`_forward_args`) — a site that spells one differently
    # would generate a call the shared unit does not have that keyword for,
    # a provable TypeError. Refuse here, cheaply, rather than after a human
    # ratifies and --execute runs it.
    medoid_kwonly = [a.arg for a in fdef.args.kwonlyargs]
    for mm in members:
        if mm is medoid:
            continue
        mkw = [a.arg for a in ast.parse(mm["block"]["code"]).body[0]
               .args.kwonlyargs]
        if mkw != medoid_kwonly:
            return _no(f"`{medoid['name']}`'s keyword-only parameters "
                       f"{medoid_kwonly} are spelled differently at "
                       f"{mm['file']} ({mkw}) — the shared unit's signature "
                       f"is built from the medoid, so a site whose "
                       f"keyword-only names differ would delegate with a "
                       f"keyword the shared unit does not have; refusing "
                       f"rather than emitting a shim that TypeErrors")

    dirs = {Path(mm["file"]).parent.as_posix() for mm in members}
    if len(dirs) > 1:
        return _no(f"these sites span more than one package directory "
                   f"({sorted(dirs)}) — a cross-directory parameterized "
                   f"consolidation adds a new inbound import edge on top of "
                   f"a shape change at every site, and v0 cannot prove the "
                   f"resulting import cycle absent; refusing rather than "
                   f"hoisting")

    # ── step 1: the substitution table, across ALL sites at once ──
    cells: dict = {}
    for pair in classification["pairs"]:
        for s in pair.get("substitutions", []):
            cells.setdefault((s["kind"], s["a"]), {})[pair["b"]] = s["b"]
    ordered = sorted(cells)
    if len(ordered) > MAX_SUBSTITUTION_POINTS:
        return _no(f"this cluster has {len(ordered)} substitution points "
                   f"({', '.join(a for _k, a in ordered)}) — more than the "
                   f"{MAX_SUBSTITUTION_POINTS} v0 will carry. Past that a "
                   f"shared unit is a template, and whether these sites "
                   f"should share one is a design judgement no comparison "
                   f"should make on your behalf; refusing")

    bound_here = _all_bound_names(fdef)
    sig_nodes = list(_signature_nodes(fdef))
    trees: dict = {}
    for mm in members:
        try:
            trees[mm["file"]] = ast.parse(
                (repo / mm["file"]).read_text(encoding="utf-8"))
        except SyntaxError as e:
            return _no(f"{mm['file']} does not parse under this Python "
                       f"({e}) — v0 cannot read its module-level bindings; "
                       f"needs human-reviewed adaptation")

    parameters, taken = [], set(bound_here) | set(_free_names(fdef))
    for pkind, point in ordered:
        if pkind not in ("name", "attr"):        # pragma: no cover - guard
            return _no(f"substitution point `{point}` is of kind "
                       f"`{pkind}`, which v0 cannot carry as a parameter; "
                       f"refusing")
        if pkind == "attr" and not re.fullmatch(
                r"[A-Za-z_]\w*(\.[A-Za-z_]\w*)+", point):
            return _no(f"substitution point `{point}` is not a static chain "
                       f"of plain attribute accesses — v0 will not reason "
                       f"about a value, only about a reference; refusing")
        base = point.split(".")[0]
        if base in bound_here:
            return _no(f"`{base}` is also bound inside `{medoid['name']}` "
                       f"itself, so the same spelling means two things in "
                       f"one unit — v0 will not lift a name it cannot tell "
                       f"apart from a local; refusing")
        nodes = _point_positions(fdef, pkind, point)
        if not nodes:                            # pragma: no cover - guard
            return _no(f"substitution point `{point}` is reported by the "
                       f"comparison but v0 cannot locate it in the source it "
                       f"would rewrite; refusing")
        if any(n in sig_nodes for n in nodes):
            return _no(f"substitution point `{point}` appears in "
                       f"`{medoid['name']}`'s SIGNATURE (an annotation or a "
                       f"default value). The shared unit's own default would "
                       f"then have to reference the parameter it is a "
                       f"default for, which v0 cannot express — refusing "
                       f"rather than emitting a shared unit that fails the "
                       f"moment it is defined")
        # the parameter name, made unique against everything the
        # body already uses
        pname = _snake(point)
        while pname in taken:
            pname += "_"
        taken.add(pname)

        bindings = []
        for mm in members:
            binding = (point if mm is medoid
                       else cells[(pkind, point)].get(mm["anchor"], point))
            bbase = binding.split(".")[0]
            ev = _binding_evidence(trees[mm["file"]], bbase, mm["file"])
            if ev is None:
                return _no(f"substitution point `{point}` would be "
                           f"`{binding}` at {mm['file']}, but that binding "
                           f"is not statically resolvable there: nothing v0 "
                           f"can read binds `{bbase}` at that file's module "
                           f"level (or it is bound more than once, which is "
                           f"last-write-wins and unprovable) — v0 will not "
                           f"guess what a site would pass, because a table "
                           f"cell the tool had to invent is a behavior the "
                           f"tool invented; refusing")
            bindings.append({"file": mm["file"], "anchor": mm["anchor"],
                             "binding": binding, "evidence": ev})
        seen: dict = {}
        for b in bindings:
            if seen.setdefault(b["anchor"], b["binding"]) != b["binding"]:
                # pragma: no cover - the pairwise gate already refuses this
                return _no(f"two substitution points collapse onto one "
                           f"binding at {b['file']} — not discrete points; "
                           f"refusing")
        parameters.append({"kind": pkind, "point": point, "parameter": pname,
                           "carrier": "argument", "bindings": bindings})

    # a point maps one-to-one PER SITE: two medoid names may not
    # collapse onto one binding at the same site
    for mm in members:
        per_site = [p["bindings"][members.index(mm)]["binding"]
                    for p in parameters]
        if len(set(per_site)) != len(per_site):
            return _no(f"two substitution points would both be "
                       f"`{sorted(per_site)}` at {mm['file']} — they are not "
                       f"discrete points; refusing")

    # ── step 2: the partition law — the portability gate over
    # everything that is NOT a substitution point ──
    point_names = {p["point"].split(".")[0] for p in parameters
                   if p["kind"] == "name"}
    rest = [n for n in _free_names(fdef) if n not in point_names]
    hoist_lines = []
    if rest:
        resolution = _resolve_free_names(rest, members, repo)
        if resolution.get("reason"):
            return _no(resolution["reason"])
        hoist_lines = resolution["import_lines"]

    # the immutable-value allowlist stands, unweakened: Python evaluates a
    # default once, at def time, and stores it on the function object, so a
    # hoist would share ONE mutable default across every site
    unprovable = _unprovable_method_default(fdef)
    if unprovable:
        uname, param, kindname = unprovable
        return _no(f"parameter `{param}` default on `{uname}` is not "
                   f"provably immutable (its value is {kindname}) — Python "
                   f"evaluates a default once, at def time, and stores it on "
                   f"the function object itself, so one shared unit would "
                   f"share ONE mutable default across every site; refusing")

    # ── step 3: the shared unit and the per-site call shape ──
    canonical = medoid["name"]
    cid = cluster["id"]
    first_dir = Path(members[0]["file"]).parent.as_posix()
    shared_rel = (f"{first_dir}/ambit_shared_{cid}.py" if first_dir != "."
                  else f"ambit_shared_{cid}.py")
    stem = Path(shared_rel).stem
    segs = Path(first_dir).parts if first_dir != "." else ()
    importable = all(s.isidentifier() and not keyword.iskeyword(s)
                     for s in segs)
    # one package directory and the shared unit lands beside them: a
    # RELATIVE import resolves in every universe the site itself is
    # importable from (a relative import survives being imported from an
    # unexpected location, where an absolute one can fail)
    shared_mod = ("." + stem) if (segs and importable) else stem
    alias = f"_ambit_{canonical}"

    rewritten = _rewrite_points(medoid["block"]["code"], parameters)
    rewritten, why = _add_keyword_only_params(
        rewritten, canonical, [p["parameter"] for p in parameters])
    if why:
        return _no(why)
    # the medoid's own top-level name becomes the canonical one (it already
    # is — a def rename would be a bound-name change the sites' shims
    # already absorb)
    hoist_block = ("\n".join(hoist_lines) + "\n\n\n") if hoist_lines else ""
    plist = ", ".join(f"`{p['parameter']}`" for p in parameters)
    shared_code = (
        f'"""One shared unit for duplicate cluster {cid} — consolidated by '
        f'AmbitGraph under the four-step safety sequence, per site.\n\n'
        f'{len(parameters)} ratified '
        f'{count_word(len(parameters), "parameter", "parameters")}: {plist}. '
        f'Each site keeps '
        f'its own definition, which delegates here with its own binding."""'
        f"\n\n\n" + hoist_block + rewritten + "\n")
    try:
        ast.parse(shared_code)
    except SyntaxError as e:                     # pragma: no cover - guard
        return _no(f"the shared parameterized unit v0 composed does not "
                   f"parse ({e}) — refusing to propose a form it cannot "
                   f"itself read")

    bits = {"import": shared_mod, "canonical": canonical, "alias": alias}
    edits, call_shapes = [], []
    for i, mm in enumerate(members):
        pts = [{"parameter": p["parameter"],
                "binding": p["bindings"][i]["binding"]} for p in parameters]
        shim, why = _shim(mm, bits, pts)
        if why:
            return _no(why)
        try:
            ast.parse(shim)
        except SyntaxError as e:                 # pragma: no cover - guard
            return _no(f"the delegating definition v0 composed for "
                       f"{mm['file']} does not parse ({e}) — refusing")
        edits.append({"file": mm["file"], "name": mm["name"],
                      "start": mm["block"]["start"],
                      "end": mm["block"]["end"], "replacement": shim})
        call_shapes.append({"file": mm["file"], "name": mm["name"],
                            "call": shim.split("\n")[-1].strip()})

    # A same-file cluster (the common shape) gets one
    # `_shim` per member, and every shim prepends the identical shared-unit
    # import. `apply_merge` splices each replacement into the file
    # independently, so two members in one file would emit the same
    # `from ... import ... as ...` line twice — a redefinition a linter
    # flags. The import text is identical for
    # every member of one plan (same shared unit, same alias), so it is
    # always safe to keep exactly one copy per file: the one attached to
    # whichever edit sits FIRST in that file.
    import_prefix = (f"from {shared_mod} import {canonical} as {alias}"
                     "\n\n\n")
    by_file_edits: dict = {}
    for e in edits:
        by_file_edits.setdefault(e["file"], []).append(e)
    for group in by_file_edits.values():
        for e in sorted(group, key=lambda e: e["start"])[1:]:
            if e["replacement"].startswith(import_prefix):
                e["replacement"] = e["replacement"][len(import_prefix):]

    spans = {}
    for e in edits:
        key = (e["file"], e["start"], e["end"])
        if key in spans:
            return _no(f"two members resolve to the same unit {e['file']} "
                       f"lines {e['start'] + 1}-{e['end']} — refusing to "
                       f"rewrite one span twice")
        spans[key] = e

    dropped = _dropped(members, medoid)
    proposal = {
        "ok": True, "cluster_id": cid, "kind": kind, "canonical": canonical,
        "medoid": medoid["anchor"], "is_async": bool(
            medoid["block"].get("is_async")),
        "shared_module": shared_rel, "shared_module_import": shared_mod,
        "shared_alias": alias, "shared_code": shared_code,
        "parameters": parameters, "hoist_lines": hoist_lines,
        "portable_names": sorted(rest), "edits": edits,
        "call_shapes": call_shapes, "dropped": dropped,
        "cross_directory_import": False,
        "members": [{"anchor": mm["anchor"], "file": mm["file"],
                     "name": mm["name"], "line": mm.get("line"),
                     "kind": mm["block"]["kind"],
                     "is_async": mm["block"].get("is_async", False)}
                    for mm in members],
    }
    # the verdict is set BEFORE plain_words and BEFORE the hash, so the
    # human reads it and their ratification BINDS the proposal that carried
    # it — a yes to an unchecked proposal cannot silently cover a checked one.
    proposal["provability"] = _provability(proposal, repo, prove)
    proposal["plain_words"] = _plain_words(proposal)
    proposal["proposal_sha256"] = proposal_hash(proposal)
    return proposal


_UNCHECKED_REASON = (
    "not checked — proving it EXECUTES this repository's own code on this "
    "machine (each site is run under stubs to pin its own behavior), which "
    "is not done without your authorization")
_UNCHECKED_RISK = (
    "ratifying a proposal whose provability was never checked risks spending "
    "your ruling on a consolidation this tool then refuses to carry out — "
    "the second gate can still refuse after you have already said yes")


def _provability(proposal: dict, repo, prove: bool) -> dict:
    """The per-site proof, run DRY at proposal time.

    WHY AT PROPOSAL TIME: the proof can refuse EVERYTHING, so it runs
    before the human's decision, not after it. Were it to run only at
    execute time, a human could ratify a cluster and the tool then refuse at
    that second gate on a stub it could not iterate — one consequential
    decision spent on a cut the tool already knew it could not prove.

    The sync-body refusal in `plan_parameterized_merge` fires at the
    proposal for the same reason; this applies that placement to the
    remaining, heavier gate.

    ONE ORACLE, NOT TWO. The verdict is `record_parameterized_outputs`'s own
    return value, not a cheaper prediction of it — a second implementation
    could drift into disagreeing with the gate it is supposed to forecast,
    and a forecast that disagrees with the gate is worse than none. Running
    it twice is deliberate: `check_provability_agreement` re-runs it at
    execute time and REQUIRES agreement, because the working copy can change
    between propose, rule and execute and a stale proof is its own defect.

    `prove=False` is safe by default and never silent: no repo code runs,
    no verdict is claimed in either direction (there is no `provable` key to
    misread), and the row states why it was not checked, the exact command
    that checks it, and what ratifying unchecked risks — the honest-empty
    idiom this codebase already applies to a bound that excluded nothing."""
    if not prove:
        return {"checked": False, "reason": _UNCHECKED_REASON,
                "how": "re-run this proposal with --execute to have it "
                       "proven before you rule",
                "risk": _UNCHECKED_RISK}
    rec = record_parameterized_outputs(proposal, repo)
    return {"checked": True, "provable": bool(rec["ok"]),
            "reason": None if rec["ok"] else rec["reason"]}


def provability_words(proposal: dict) -> str:
    """The verdict in the words the human READS — rendered BESIDE the plain
    words, deliberately not inside them.

    `plain_words` is hashed, and the verdict exists only under --execute, so
    folding the verdict into it would make the identical code hash two ways
    depending on a flag and break the read-then-ratify-then-execute ceremony
    (see `proposal_hash`). This text is therefore a sibling of the proposal
    rather than part of it: it is what the reader is shown, while what they
    RATIFY stays the proposal itself."""
    prov = proposal.get("provability") or {}
    if not prov.get("checked", False):
        return ("Can this be proven? NOT CHECKED — " + prov["reason"] + ".\n"
                "    To check it: " + prov["how"] + ".\n"
                "    Why that matters: " + prov["risk"] + ".")
    if prov.get("provable"):
        return ("Can this be proven? YES — this consolidation can be proven: "
                "every site's behavior pins individually on today's code, "
                "which is what makes the proof after the change mean "
                "anything. Checked before you were asked, not after.")
    return ("Can this be proven? NO — this consolidation CANNOT BE PROVEN, "
            "and it will be refused even if you rule yes. The reason, in "
            "full:\n"
            f"    {prov.get('reason')}\n"
            "    You are told this BEFORE ruling rather than after, so your "
            "decision is not spent on a cut that cannot be completed. The "
            "whole proposal is still shown below — nothing is hidden, so you "
            "can see exactly what was refused.")


def check_provability_agreement(proposal: dict, rec: dict) -> dict:
    """The drift guard. The proposal's dry verdict and the real gate's
    verdict must AGREE. They are the same function over the same tree, so a
    disagreement means the tree moved between the proposal being read and the
    ruling being executed — which makes the verdict the human ruled on stale,
    and a stale proof is exactly what this product refuses to ship. Fail
    closed: refuse rather than picking whichever verdict is convenient.

    An UNCHECKED proposal claimed nothing, so there is nothing to disagree
    with and this is vacuously ok — the guard must never turn "not checked"
    into a refusal at execute time."""
    prov = proposal.get("provability") or {}
    if not prov.get("checked"):
        return {"ok": True}
    if bool(prov.get("provable")) == bool(rec.get("ok")):
        return {"ok": True}
    return _no(
        f"the proposal you ratified said this consolidation "
        f"{'CAN' if prov.get('provable') else 'CANNOT'} be proven, and "
        f"re-running that same proof now says the opposite "
        f"({'provable' if rec.get('ok') else 'not provable'}"
        + (f": {rec.get('reason')}" if not rec.get("ok") else "")
        + "). The working copy changed under the ruling, so the verdict you "
          "read is no longer the verdict that holds — refusing rather than "
          "acting on either. Re-run the proposal and rule on the new one.")


def _dropped(members: list, medoid: dict) -> list:
    """What does NOT survive consolidation, listed per site BEFORE
    the human rules. Neither is a behavior change; both are the original
    author's writing, and deleting a person's comment without telling
    them is the kind of small dishonesty that costs trust disproportionately."""
    keep = _comments(medoid["block"]["code"])
    out = []
    for mm in members:
        if mm is medoid:
            continue
        code = mm["block"]["code"]
        rest = list(keep)
        for c in _comments(code):
            if c in rest:
                rest.remove(c)
                continue
            out.append({"file": mm["file"], "kind": "comment", "text": c})
        doc = ast.get_docstring(ast.parse(code).body[0])
        mdoc = ast.get_docstring(ast.parse(medoid["block"]["code"]).body[0])
        if doc and doc != mdoc:
            out.append({"file": mm["file"], "kind": "docstring", "text": doc})
    return out


def _plain_words(p: dict) -> str:
    """A parameter is a QUESTION, not a finding. The tool presents a
    substitution table and asks whether these differences should become
    parameters; it never reports that a cluster "has parameters" as though
    it had discovered a fact about the codebase's design."""
    n, sites = len(p["parameters"]), len(p["members"])
    lines = [
        f"Proposed: one shared implementation with {n} "
        f"{count_word(n, 'parameter', 'parameters')}, across {sites} "
        f"{count_word(sites, 'site', 'sites')}. Awaiting your "
        f"ratification — nothing has been changed and nothing will be until "
        f"you rule on this.",
        "",
        f"Each site keeps its own definition (its callers still find it by "
        f"name) and that definition becomes a one-line delegation to "
        f"{p['shared_module']}, passing that site's own binding. What is "
        f"proven, if you ratify: each site's behavior is pinned by its own "
        f"characterization tests before the change, and the same tests are "
        f"run against the shared form with that site's binding bound after "
        f"it. Green per site is the proof. Nothing is inferred from one "
        f"site behaving like another.",
    ]
    for par in p["parameters"]:
        lines.append("")
        lines.append(f"  parameter `{par['parameter']}` (carried as an "
                     f"argument), for `{par['point']}`:")
        for b in par["bindings"]:
            lines.append(f"    {b['file']} passes `{b['binding']}`  "
                         f"— {b['evidence']}")
    if p["hoist_lines"]:
        lines += ["", "These import statements move to the shared unit "
                      "(whole statements, so a name sharing a line comes "
                      "along; that changes no behavior):"]
        lines += [f"    {ln}" for ln in p["hoist_lines"]]
    if p["dropped"]:
        lines += ["", "What this drops from the shared implementation — your "
                      "writing, shown here rather than discovered later in a "
                      "diff:"]
        for d in p["dropped"]:
            first = d["text"].split("\n")[0]
            lines.append(f"    {d['file']}: {d['kind']} — {first}")
    lines += ["", "If you rule no, nothing happens and the cost is one "
                  "reading. If you rule yes, the change arrives as a "
                  "reviewable patch you can revert with one command."]
    return "\n".join(lines)


def proposal_hash(proposal: dict) -> str:
    """The PROPOSAL's identity. Everything the human is agreeing to goes in
    — the substitution table, the shared source, every site's call shape —
    so a ratification cannot cover a proposal that has since changed. A
    stale yes is not consent."""
    # `provability` is EXCLUDED. Binding the verdict into the hash would
    # make a yes cover the proposal that carried the verdict, but the
    # verdict is only computed under --execute, so the identical code would
    # produce TWO hashes depending on a flag: the human would read and
    # ratify one proposal and execute a different one.
    #
    # The guarantee lives in `check_ratification`: a proposal measured NOT
    # PROVABLE refuses outright, so a ruling can never carry out a cut that
    # cannot be proven — whether or not the ruler saw the verdict. That
    # closes the ratify-then-refuse harm at the gate rather than hoping a
    # hash mismatch stands in for it.
    body = {k: v for k, v in proposal.items()
            if k not in ("proposal_sha256", "ok", "provability")}
    return hashlib.sha256(
        json.dumps(body, sort_keys=True, ensure_ascii=False,
                   default=str).encode("utf-8")).hexdigest()


def write_proposal(proposal: dict, out_dir, art_dir=None) -> dict:
    """The proposal artifact, in the scan out dir — the same runs-dir idiom
    every other merge artifact uses (`<scan>/parameterize-<id>/`)."""
    d = Path(art_dir) if art_dir is not None \
        else Path(out_dir) / f"parameterize-{proposal['cluster_id']}"
    d.mkdir(parents=True, exist_ok=True)
    j = d / "proposal.json"
    j.write_text(json.dumps(proposal, indent=1, ensure_ascii=False,
                            default=str),
                 encoding="utf-8", newline="\n")
    md = d / "proposal.md"
    md.write_text(
        f"# Parameterized consolidation proposal — {proposal['cluster_id']}\n"
        # the verdict goes FIRST, above the hash and the proposal — the
        # whole point is that it reaches the reader before they decide.
        f"\n{provability_words(proposal)}\n"
        f"\nProposal content hash (a ratification names this exact string):\n"
        f"\n    {proposal['proposal_sha256']}\n\n"
        + proposal["plain_words"] + "\n\n"
        f"## The shared implementation\n\n```python\n"
        + proposal["shared_code"] + "```\n\n"
        f"## What each site becomes\n\n"
        + "\n".join(f"- `{c['file']}` — `{c['call']}`"
                    for c in proposal["call_shapes"]) + "\n",
        encoding="utf-8", newline="\n")
    return {"json": j, "md": md}


# ── (2) ratification, through the existing channel ─────────────────────────

def check_ratification(proposal: dict, ratified_map) -> dict:
    """THE NEVER-AUTOMATIC WALL. Takes no waiver argument — there is no flag
    that skips this, and no caller can invent one."""
    cid = proposal["cluster_id"]
    # a consolidation MEASURED not provable is refused no matter what
    # anyone ruled, enforced here rather than by a hash. Were it left to the
    # ratification, a human could ratify a cluster and the tool then refuse
    # on a stub it could not iterate, spending one consequential decision
    # on a cut it already knew it could not carry out. This refusal fires
    # BEFORE the ratification is even consulted, so the answer does not
    # depend on whether the ruler happened to read the verdict — and it
    # can only ever REFUSE, never approve, so it cannot weaken the wall it
    # sits in front of.
    prov = proposal.get("provability") or {}
    if prov.get("checked") and not prov.get("provable"):
        return _no(
            f"this consolidation cannot be proven, so no ruling can carry "
            f"it out: {prov.get('reason')} — every site in a parameterized "
            f"consolidation is proven individually before anything moves, "
            f"and a proposal that fails that proof is refused whether or "
            f"not it was ratified. You are told this instead of being asked "
            f"to rule on it.")
    all_blocks = (ratified_map or {}).get("parameterizations")
    # a corrupted map (a list, a string — anything not an object keyed by
    # cluster id) must refuse in plain words, never crash: refuse-by-
    # default in plain words is the standing product law, and ratify.py's
    # own ingest already guards this exact shape
    if all_blocks is not None and not isinstance(all_blocks, dict):
        return _no(f"the ratified map's `parameterizations` block is a "
                   f"{type(all_blocks).__name__}, not an object keyed by "
                   f"cluster id — refusing to read a malformed map rather "
                   f"than guessing")
    block = (all_blocks or {}).get(cid)
    if not isinstance(block, dict):
        return _no(
            f"no human has ratified this PARAMETERIZATION of {cid}. A "
            f"parameterized consolidation changes the shape of code at "
            f"every one of its call sites — it lifts a name each site "
            f"spells differently into an explicit parameter — and nothing "
            f"in your source can say whether that difference is a parameter "
            f"or a distinction you want to keep. Ratifying these units as "
            f"one duplicate cluster answers a different question and does "
            f"not cover this one, and `--demo` does not waive it either: "
            f"the demo waiver covers a literal consolidation of "
            f"byte-identical text, not a change of shape at every site. "
            f"Read the proposal, then rule on it through the rulings "
            f"channel. Nothing has been changed.")
    ruling = block.get("ruling")
    if ruling not in _RULING_VALUES:
        return _no(f"the parameterization ruling for {cid} reads "
                   f"{ruling!r}, which is not one of {_RULING_VALUES} — v0 "
                   f"will not read a ruling it does not understand as a yes")
    if ruling == "rejected":
        return _no(f"this parameterization of {cid} was REJECTED by "
                   f"{block.get('decided_by') or 'the reviewer'} — the "
                   f"copies stay as they are, which is a complete answer; "
                   f"nothing has been changed")
    if block.get("proposal_sha256") != proposal["proposal_sha256"]:
        return _no(
            f"the ratification for {cid} names proposal "
            f"{str(block.get('proposal_sha256'))[:12]}…, but the proposal "
            f"generated from the code in front of us now is "
            f"{proposal['proposal_sha256'][:12]}… — a binding, a call shape "
            f"or the shared form has CHANGED since that ruling, so the "
            f"ratified table no longer describes this code. A stale yes is "
            f"not consent. Re-read the current proposal and rule again.")
    who = (block.get("decided_by") or "").strip()
    if not who:
        return _no(f"the parameterization ruling for {cid} names no "
                   f"`decided_by` — authority is delegated, never assumed, "
                   f"so a ruling that does not say WHO ruled and how is not "
                   f"a ruling v0 will act on")
    return {"ok": True, "decided_by": who, "ruling": ruling,
            "proposal_sha256": block["proposal_sha256"],
            "parameters": block.get("parameters") or {}}


def apply_parameter_renames(plan: dict, renames: dict) -> dict:
    """A human may rename a parameter during ratification, and the ratified
    name is what gets built (as `_snake` documents). `check_ratification`
    validates and returns the human's rename map; this function APPLIES it
    to the shared unit, every site's shim, the call shapes and the
    parameter list the merge record carries, so a recorded rename is never
    accepted and then left unbuilt.

    Every parameter name is a plain identifier used consistently as a
    keyword-only argument, so a word-boundary substitution across the
    already-built shared code, every edit's replacement text, and the
    call-shape strings is exact and safe — PROVIDED the new name cannot
    collide with anything already meaning something else in this proposal;
    that is checked first, and a bad rename refuses rather than silently
    building a shared unit with two things meaning the same spelling.

    Returns the plan with renames applied, or `_no(...)` (same refusal
    shape `plan_parameterized_merge` uses) if a rename cannot be honored."""
    if not renames:
        return plan
    current = {p["parameter"] for p in plan["parameters"]}
    reserved = set(current) | {plan["canonical"], plan["shared_alias"]}
    for old, new in renames.items():
        if old not in current:
            return _no(f"the ratification renames `{old}` to `{new}`, but "
                       f"proposal {plan['cluster_id']} has no parameter "
                       f"named `{old}` (it has: {sorted(current)}) — "
                       f"refusing rather than silently ignoring a rename "
                       f"that does not match this proposal")
        if not isinstance(new, str) or not new.isidentifier() or \
                keyword.iskeyword(new):
            return _no(f"the ratification renames `{old}` to `{new!r}`, "
                       f"which is not a usable Python identifier — "
                       f"refusing")
        if new != old and new in reserved:
            return _no(f"the ratification renames `{old}` to `{new}`, but "
                       f"`{new}` is already used by this proposal (another "
                       f"parameter, the consolidated name, or the shared-"
                       f"unit alias) — v0 will not build a shared unit "
                       f"where two things mean the same spelling; "
                       f"refusing")
        reserved.add(new)

    def _sub(text: str) -> str:
        for old, new in renames.items():
            text = re.sub(rf"\b{re.escape(old)}\b", new, text)
        return text

    return {
        **plan,
        "parameters": [{**p, "parameter": renames.get(p["parameter"],
                                                       p["parameter"])}
                       for p in plan["parameters"]],
        "edits": [{**e, "replacement": _sub(e["replacement"])}
                 for e in plan["edits"]],
        "call_shapes": [{**c, "call": _sub(c["call"])}
                        for c in plan["call_shapes"]],
        "shared_code": _sub(plan["shared_code"]),
    }


# ── (3) per-site characterization ──────────────────────────────────────────

def _module_bound_names(tree) -> set:
    """Names the composed module binds itself — everything else its defs
    reference is a corpus global and gets a stub."""
    out = set()
    for n in tree.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef,
                          ast.ClassDef)):
            out.add(n.name)
        elif isinstance(n, ast.Assign):
            for t in n.targets:
                if isinstance(t, ast.Name):
                    out.add(t.id)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            for al in n.names:
                out.add((al.asname or al.name).split(".")[0])
    return out


def _iteration_coverage_gap(log: list):
    """The max-index coverage check (the
    fixed-N truncation defense's SECOND, independent half; see
    `_DUAL_ITER_N`). For every `"kind": "iterate"` event a run logged, the
    trace must show SOME later access at that event's LAST manufactured
    index (`_ITER_N - 1`) — the same coverage honest, unbounded iteration
    naturally gives every sentinel element. A run whose trace never
    reaches that last index (`list(X)[:2]`, an `enumerate`/`islice` cap, a
    manual `break` — any fixed-count truncation under this N) refuses: the
    max index actually touched is not proof of full coverage at a LARGER
    N, but it IS proof of incomplete coverage at the N this run just used
    — needing no stored baseline to compare against. Returns a plain-words
    reason, or None when every logged iteration reached its own last
    index."""
    for it in log:
        if it.get("kind") != "iterate":
            continue
        path, n = it["path"], int(it["args"][0])
        if n <= 0:
            continue
        last = f"{path}[{n - 1}]"
        # search the WHOLE log entry, not just its own "path" field: the
        # last element is usually touched as an ARGUMENT to some other
        # call (`DemoProbe(coordinator, item)` logs path="DemoProbe", with
        # item's repr — "<stub:SENSOR_TYPES[6]>" — inside "args", not in
        # "path" at all), so `str(c)` catches path, args, and kwargs alike
        # without three separate field-by-field checks.
        if not any(c is not it and last in str(c) for c in log):
            return (f"iterating {path!r} manufactured {n} sentinel "
                    f"{count_word(n, 'element', 'elements')} but the trace never reaches the last one "
                    f"({last}) — the body stopped short of the full "
                    f"sequence, which is exactly what a fixed-count "
                    f"truncation (a slice, an early break, an "
                    f"enumerate/islice cap) looks like under this stub; "
                    f"refusing rather than pinning a trace that might be "
                    f"hiding one")
    return None


def run_module_stub(code: str, name: str, iter_n: int = 2) -> dict:
    """Run ONE call site's unit under duck-typed stubs — never a corpus
    import. CODE is a whole module: BEFORE the change, just that site's own
    def; AFTER it, the site's SHIM composed with the shared parameterized
    unit it delegates to, the shared def renamed to the alias the shim
    imports.

    Running the composition rather than the shared unit directly is the law
    that keeps the proof from going vacuous. The SHIM is what
    references `DemoDimmer`, so the stub namespace built from the module's
    free names contains a stub NAMED `DemoDimmer`, so the trace says
    `DemoDimmer` — exactly as that site's pin does. Bind the parameter
    directly instead and every site would trace the parameter's name,
    matching all three pins or none; the second outcome is a suite that goes
    green regardless of which binding was passed, which proves nothing about
    the one thing this whole motion turns on. Binding identity is never
    normalized out of the comparison.

    ITER_N: how many sentinel elements
    `_StubRecorder.__iter__` manufactures for THIS run — a temporary
    override of the class attribute, restored in `finally` regardless of
    how this function returns, so one run's choice of N never leaks into
    the next (this program is single-threaded/synchronous throughout, so
    there is no concurrent run to race with). Callers characterizing a
    site for real ALWAYS call this at every value in `_DUAL_ITER_N`, never
    once — see that constant for why."""
    prev_iter_n = _StubRecorder._ITER_N
    _StubRecorder._ITER_N = iter_n
    try:
        try:
            tree = ast.parse(code)
        except SyntaxError as e:
            return {"calls": [], "return": None,
                    "vacuous": f"the composed unit does not parse ({e})"}
        defs = [n for n in tree.body
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
        target = next((n for n in defs if n.name == name), None)
        if target is None:
            return {"calls": [], "return": None,
                    "vacuous": f"no module-level def named {name!r} to run"}
        if not isinstance(target, ast.AsyncFunctionDef):
            return {"calls": [], "return": None, "vacuous":
                    f"{name} is not an async def — v0's per-site pin runs "
                    f"the extracted unit as a coroutine under stubs"}
        for n in defs:
            if n.decorator_list:
                return {"calls": [], "return": None, "vacuous":
                        f"{n.name} is decorated — what a decorated def "
                        f"actually calls is not provable through stub "
                        f"execution"}
            if any(isinstance(c, (ast.Yield, ast.YieldFrom))
                   for c in _scope_children(n)):
                return {"calls": [], "return": None, "vacuous":
                        f"{n.name} is an async generator (contains yield) "
                        f"— not a coroutine; stub characterization cannot "
                        f"run it"}
        log: list = []
        bound = _module_bound_names(tree)
        free = sorted({g for n in defs for g in _free_names(n)} - bound)
        ns = {g: _StubRecorder(g, log) for g in free}
        try:
            exec(compile(code, f"<{name}>", "exec"), ns)  # noqa: S102 — run-
            # ning the extracted unit under a fully stubbed namespace IS
            # the point
        except BaseException as e:
            return {"calls": [], "return": None, "vacuous":
                    f"{name} could not even be defined under stubs "
                    f"({type(e).__name__}: {e})"}
        stub_args, stub_kwargs = _stub_call_args(target, log)
        try:
            ret = _pin_repr(asyncio.run(ns[name](*stub_args, **stub_kwargs)))
        except _StubProtocolGap as e:
            return {"calls": log, "return": None, "vacuous": str(e)}
        except BaseException as e:                 # pinned as behavior
            return {"calls": log, "return": f"raises {type(e).__name__}: {e}"}
        gap = _iteration_coverage_gap(log)
        if gap:
            return {"calls": log, "return": None, "vacuous": gap}
        return {"calls": log, "return": ret}
    finally:
        _StubRecorder._ITER_N = prev_iter_n


def _pin_signature(pin: dict):
    return (tuple(_call_signature(c) for c in pin["calls"]), pin["return"])


def _pin_strings(pin: dict):
    for c in pin["calls"]:
        yield c["path"]
        yield from c["args"]
        yield from c["kwargs"].values()
    if pin["return"] is not None:
        yield pin["return"]


def _observes(pin: dict, binding: str) -> bool:
    pat = re.compile(r"(?<![\w.])" + re.escape(binding) + r"(?![\w])")
    return any(pat.search(s) for s in _pin_strings(pin))


def site_key(file: str, name: str) -> str:
    return f"{file}::{name}"


def record_parameterized_outputs(plan: dict, repo, n_scenarios: int = 1):
    """Step 5: PIN every site, individually, on today's code. Each
    site's trace is stored under its OWN key. Nothing is compared across
    sites — the sites legitimately differ, and turning these traces sideways
    into "site A behaved like site B, therefore they are one unit" is the
    inference this product bans permanently.

    Each site is pinned at EVERY value in `_DUAL_ITER_N`, not once —
    `pins[key]` is `{n: pin_at_n, ...}`, not a
    single pin. The generated per-site test re-runs the SAME dual
    characterization on the composed post-merge code and requires
    agreement at every N; see `_DUAL_ITER_N`'s own comment for why one N
    alone lets a fixed-count truncation pin as unchanged."""
    if n_scenarios <= 0:
        return _no("no stub scenarios to characterize on — zero runs pins "
                   "zero behavior; refusing rather than reporting a false "
                   "green")
    repo = Path(repo)
    pins: dict = {}
    for mm in plan["members"]:
        key = site_key(mm["file"], mm["name"])
        try:
            block = extract_def((repo / mm["file"]).read_text(
                encoding="utf-8"), mm["name"], hint_line=mm.get("line"))
        except UnparseableSource as e:
            return _no(f"v0 scope: {mm['file']} does not parse under this "
                       f"Python ({e}) — refusing rather than guessing")
        except AmbiguousAnchor as e:
            return _no(f"v0 scope: {key} is ambiguous on re-extraction "
                       f"({e}) — refusing rather than guessing")
        if block is None:
            return _no(f"v0 scope: {key} could not be re-extracted from the "
                       f"working copy — refusing rather than guessing")
        pins_by_n: dict = {}
        for n in _DUAL_ITER_N:
            runs = [run_module_stub(block["code"], mm["name"], iter_n=n)
                    for _ in range(n_scenarios)]
            vac = next((r["vacuous"] for r in runs if r.get("vacuous")),
                      None)
            if vac:
                return _no(
                    f"this site's behavior could not be characterized at "
                    f"all (at N={n} "
                    f"{count_word(n, 'sentinel element', 'sentinel elements')}: "
                    f"{key} — {vac}) — "
                    f"every site in a parameterized consolidation must be "
                    f"proven individually, so a site that cannot be "
                    f"pinned refuses the whole proposal; partial proof is "
                    f"no proof")
            if len({_pin_signature(r) for r in runs}) > 1:
                return _no(
                    f"{key} does not pin the same behavior twice on "
                    f"UNTOUCHED code at N={n} — the body is not "
                    f"deterministic under stubs, so a green after the "
                    f"change would prove nothing; refusing before "
                    f"anything is edited")
            pin = {"calls": runs[0]["calls"], "return": runs[0]["return"]}
            unstable = next((s for s in _pin_strings(pin)
                             if _UNSTABLE_REPR.search(s)), None)
            if unstable:
                return _no(
                    f"{key}'s pin at N={n} records a function or "
                    f"generator object ({unstable}) — that text carries a "
                    f"per-run memory address, and the object's own BOUND "
                    f"name, which this consolidation legitimately "
                    f"renames. A pin that cannot reproduce itself is a "
                    f"permanent false red, which is how real reds get "
                    f"ignored; refusing rather than normalizing a name "
                    f"out of the evidence")
            pins_by_n[n] = pin
        pins[key] = pins_by_n

    # ── the discrimination gate — checked against the smallest N's
    # pin; a substitution point's binding is either referenced in the
    # trace or it is not, and that fact does not depend on how many
    # sentinel elements were manufactured ──
    for par in plan["parameters"]:
        for b in par["bindings"]:
            key = site_key(b["file"],
                           next(m["name"] for m in plan["members"]
                                if m["anchor"] == b["anchor"]))
            if not _observes(pins[key][_DUAL_ITER_N[0]], b["binding"]):
                return _no(
                    f"the characterization never observes `{b['binding']}` "
                    f"at {b['file']} — it is referenced only somewhere the "
                    f"stub run never reaches (typically inside a callback "
                    f"that is registered rather than called, or a generator "
                    f"handed on without being consumed), so these tests "
                    f"cannot prove the parameter `{par['parameter']}` was "
                    f"carried correctly: they would pass no matter which "
                    f"binding was passed. Refusing rather than reporting a "
                    f"proof we do not have.")
    counts = {k: sum(len(p["calls"]) for p in by_n.values())
             for k, by_n in pins.items()}
    return {"ok": True, "pins": pins, "proof_counts": counts,
            "evidence": f"{len(pins)} {count_word(len(pins), 'site', 'sites')} "
                        f"pinned individually at "
                        f"{len(_DUAL_ITER_N)} "
                        f"{count_word(len(_DUAL_ITER_N), 'element count', 'element counts')} each "
                        f"({', '.join(str(n) for n in _DUAL_ITER_N)}), 1 "
                        f"stub scenario per count"
                        + (f" (reconfirmed {n_scenarios}x)"
                           if n_scenarios > 1 else "")}


_PARAM_RUNTIME_OBJECTS = (_StubProtocolGap, _StubRecorder, _pin_repr,
                          _scope_children, _scope_nodes, _type_param_names,
                          _enclosing_walrus_targets, _scope_bindings,
                          _free_of, _comp_free, _scope_free, _expr_free_names,
                          _base_root_name, _class_free_names, _free_names,
                          _stub_call_args, _call_signature,
                          _module_bound_names, _iteration_coverage_gap,
                          run_module_stub)

_TEST_HEAD = '''"""Per-site characterization tests for duplicate cluster
{cid} — generated by AmbitGraph.

Each site is pinned SEPARATELY, under its own key, and each test below
asserts that ONE site still behaves exactly as it did before the
consolidation. Nothing here compares one site to another: the sites
legitimately differ (that difference is what became a parameter), and
"site A behaves like site B, therefore they are one unit" is an inference
this product does not make.

After the consolidation each site keeps its own definition — a one-line
delegation — and these tests run that delegation composed with the shared
unit, so the parameter's stub carries the SITE'S OWN binding name. Every
parameter is therefore visible in the trace, and a site wired to the wrong
binding turns its own test red.

Duck-typed stubs stand in for every free name the bodies touch; the scanned
project is never imported. The stub runtime below is emitted VERBATIM from
the engine's own source, so there is exactly one copy to fix.
"""
import ast
import asyncio
import builtins
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

SITES = {sites!r}
SHARED = ({shared_rel!r}, {canonical!r}, {shared_import!r}, {alias!r})
PINS = {pins!r}
# the fixed-N truncation defense: PINS[key] is
# {{n: pin_at_n, ...}}, one pin per element count below, and _check_site
# requires agreement at EVERY one (see ambitgraph.parameterize._DUAL_ITER_N
# for why a single N cannot tell honest unbounded iteration apart from a
# fixed-count truncation that happens to equal that N).
DUAL_ITER_N = {dual_iter_n!r}

_MODULE_DUNDERS = frozenset({{"__name__", "__package__", "__spec__",
                             "__loader__", "__doc__"}})
_BUILTIN_NAMES = frozenset(dir(builtins)) - _MODULE_DUNDERS
_SCOPE_NODES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda,
                ast.ClassDef, ast.ListComp, ast.SetComp, ast.DictComp,
                ast.GeneratorExp)
_COMP_NODES = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)


'''

_TEST_TAIL = '''

def _extract(text, name, hint_line=None):
    """The site's def block, bounded by a real parse."""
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
    lines = text.split(chr(10))
    start_node = node.decorator_list[0] if node.decorator_list else node
    start = start_node.lineno - 1
    end = node.end_lineno
    while end - 1 > start and not lines[end - 1].strip():
        end -= 1
    return "\\n".join(lines[start:end]), None


def _compose(rel, name, hint_line):
    """The module this site's proof runs: its own def before the change, and
    afterwards its DELEGATION composed with the shared unit it calls."""
    shared_rel, canonical, shared_import, alias = SHARED
    text = (REPO / rel).read_text(encoding="utf-8")
    code, err = _extract(text, name, hint_line)
    assert err is None, f"{rel}::{name} — {err}"
    assert code, f"{rel}::{name} — no module-level def of that name"
    pat = (r"^from\\s+" + re.escape(shared_import) + r"\\s+import\\s+"
           + re.escape(canonical) + r"\\s+as\\s+" + re.escape(alias)
           + r"\\s*$")
    delegates = re.search(pat, text, re.M) is not None
    if (REPO / shared_rel).exists():
        assert delegates, (
            f"{rel} does not delegate to the consolidation's shared module "
            f"({shared_import!r} import {canonical!r} as {alias!r}) — the "
            f"import is missing, points elsewhere, or names another symbol")
    if not delegates:
        return code
    stext = (REPO / shared_rel).read_text(encoding="utf-8")
    scode, serr = _extract(stext, canonical, None)
    assert serr is None, (f"shared unit {shared_rel} does not parse under "
                          f"this Python ({serr})")
    assert scode, f"shared unit {canonical} missing in {shared_rel}"
    scode = re.sub(r"\\bdef\\s+" + re.escape(canonical) + r"\\s*\\(",
                   "def " + alias + "(", scode, count=1)
    return scode + "\\n\\n\\n" + code


def _check_site(rel, name, hint_line):
    """ONE site, against ITS OWN pin — at EVERY element count in
    DUAL_ITER_N, all of which must agree.
    There is no other site in scope, at any N."""
    want_by_n = PINS[rel + "::" + name]
    code = _compose(rel, name, hint_line)
    for n in DUAL_ITER_N:
        got = run_module_stub(code, name, iter_n=n)
        assert not got.get("vacuous"), (
            f"{rel}::{name} (N={n}) — {got.get('vacuous')}")
        want = want_by_n[n]
        got_sig = (tuple(_call_signature(c) for c in got["calls"]),
                  got["return"])
        want_sig = (tuple(_call_signature(c) for c in want["calls"]),
                   want["return"])
        assert got_sig == want_sig, (
            f"{rel}::{name} changed behavior under stub characterization "
            f"(N={n}): pinned {want}, got {got}")


def test_consolidated_files_are_valid_python():
    for rel, _name, _line in SITES:
        compile((REPO / rel).read_text(encoding="utf-8"), rel, "exec")
    srel = SHARED[0]
    p = REPO / srel
    if p.exists():
        compile(p.read_text(encoding="utf-8"), srel, "exec")


'''


def _param_stub_runtime() -> str:
    return "\n\n".join(inspect.getsource(o).rstrip()
                       for o in _PARAM_RUNTIME_OBJECTS) + "\n"


def make_parameterized_test_file(plan: dict, rec: dict) -> str:
    sites = [(mm["file"], mm["name"], mm.get("line"))
             for mm in plan["members"]]
    body = "\n\n".join(
        f"def test_site_{i}_{re.sub(r'[^A-Za-z0-9]', '_', rel + name)}():\n"
        f"    _check_site({rel!r}, {name!r}, {line!r})"
        for i, (rel, name, line) in enumerate(sites))
    head = _TEST_HEAD.format(
        cid=plan["cluster_id"], sites=sites,
        shared_rel=plan["shared_module"], canonical=plan["canonical"],
        shared_import=plan["shared_module_import"],
        alias=plan["shared_alias"], pins=rec["pins"],
        dual_iter_n=_DUAL_ITER_N)
    return head + _param_stub_runtime() + _TEST_TAIL + body + "\n"


# ── (4) apply, record, report ──────────────────────────────────────────────

def apply_parameterized_merge(plan: dict, repo) -> dict:
    """Step 3 of the sequence: write the shared parameterized unit and
    replace each site's definition with its delegation. Identical mechanics
    to the literal lane's `apply_merge` — same span splicing, same
    last-offset-first ordering, same patch — reused rather than forked, so
    one revert of the patch restores everything here too."""
    return apply_merge(plan, repo)


def parameterized_record_fields(plan: dict, ratification: dict,
                                rec: dict) -> dict:
    """What the merge record carries beyond the literal lane's: WHICH shape
    was cut, WHICH proposal the human agreed to, WHO agreed, and how much
    was actually proven at each site."""
    return {"kind": "parameterized",
            "proposal_sha256": plan["proposal_sha256"],
            "ruling": ratification["ruling"],
            "ratified_by": ratification["decided_by"],
            "parameters": [p["parameter"] for p in plan["parameters"]],
            "per_site_proof": dict(rec["proof_counts"])}


def parameterized_merge_record(cluster: dict, plan: dict,
                               ratification: dict, rec: dict,
                               run_name: str = "") -> dict:
    return {**merge_record(cluster, run_name),
            **parameterized_record_fields(plan, ratification, rec)}


def build_parameterized_report(cluster: dict, plan: dict, rec: dict,
                               steps: list, diff_text: str,
                               ratification: dict) -> str:
    """This lane's plain-words language, on its own surface. The literal lane's report says
    "the copies were proven interchangeable" — which is precisely what was
    NOT proven here — so this lane gets its own words rather than borrowing
    a sentence that would be false."""
    w = [].append
    out: list = []
    w = out.append
    w(page_opening(f"AmbitGraph — parameterized consolidation {cluster['id']}", _REPORT_CSS))
    w('<div class="trust"><b>Nothing ships without you.</b> This '
      'consolidation is a reviewable change you already ratified — one '
      'revert of the patch below undoes it entirely.</div>')
    w("<main>")
    w(f"<h1>Consolidated, with proof — duplicate cluster "
      f"{esc(cluster['id'])}</h1>")
    n = len(plan["parameters"])
    w(f'<p class="sub">{len(plan["members"])} '
      f'{count_word(len(plan["members"]), "site", "sites")} · one shared '
      f'implementation with {n} {count_word(n, "parameter", "parameters")} · '
      f'<code>{esc(plan["shared_module"])}</code></p>')
    w(f'<div class="demo"><b>Ratified by:</b> {esc(ratification["decided_by"])}'
      f' · proposal <code>{esc(plan["proposal_sha256"][:16])}…</code></div>')

    w("<h2>The safety sequence — what actually happened</h2>")
    for s in steps:
        w(f'<div class="step"><span class="n">{s["n"]}</span>'
          f'<span><b>{esc(s["title"])}</b>'
          f'<span class="ev">{esc(s["evidence"])}</span></span>'
          f'<span class="st">{esc(s["status"])}</span></div>')

    w("<h2>What was proven, per site</h2><ul class=\"members\">")
    for mm in plan["members"]:
        key = site_key(mm["file"], mm["name"])
        pinned = rec["proof_counts"].get(key, 0)     # this site's pinned calls
        w(f'<li><code>{esc(mm["file"])}</code> · <code>{esc(mm["name"])}'
          f'</code> — behaves as it did: '
          f'{pinned} {count_word(pinned, "pinned call", "pinned calls")}, green before the '
          f'change and green after it.</li>')
    w("</ul>")
    w('<p class="sub">Each site was proven against ITS OWN recorded '
      'behavior, before and after. No site\'s behavior was inferred from '
      'another\'s.</p>')

    w("<h2>The substitution table</h2><ul class=\"members\">")
    for p in plan["parameters"]:
        cells = " · ".join(f"{esc(b['file'])} passes <code>"
                           f"{esc(b['binding'])}</code>"
                           for b in p["bindings"])
        w(f'<li><code>{esc(p["parameter"])}</code> (for '
          f'<code>{esc(p["point"])}</code>, carried as an argument): '
          f'{cells}</li>')
    w("</ul>")

    if plan["dropped"]:
        w("<h2>What the consolidation dropped — your writing</h2>"
          "<ul class=\"members\">")
        for d in plan["dropped"]:
            w(f'<li><code>{esc(d["file"])}</code> · {esc(d["kind"])} — '
              f'{esc(d["text"].splitlines()[0])}</li>')
        w("</ul>")

    w("<h2>The reviewable change (unified patch)</h2>")
    w(f"<pre>{esc(diff_text)}</pre>")
    w('<div class="await"><b>Revert with one command.</b> The '
      'characterization tests ship alongside this change and keep guarding '
      'each site\'s behavior.</div>')
    w("</main>\n</body>\n</html>")
    return "\n".join(out)
