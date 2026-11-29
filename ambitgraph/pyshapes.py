"""THE SECRET THIS MODULE HIDES: what the scan records about the SHAPE of a
function -- its steps, its decisions, its loops and its ways out -- so the
Library can draw a flowchart of code nobody has read.

Python is the only lane today. The day a second language's reading arrives it
becomes its own module and this one keeps the artifact; until then a second
module would be an abstraction with one user.

THE PUBLIC SURFACE, and nothing else is reached from outside:
    TEXT_CAP                        the characters a drawn label may hold
    MAX_NODES_PER_FUNCTION          the flow tree this scan will record
    JUMP_KINDS                      the jump kinds this walker can record
    JUMP_WORDS                      what each jump kind says to a reader
    BRANCH_KEYS, ARM_KEYS           where a node holds more nodes
    ARMS_BY_KIND                    which of those arms each node kind holds
    shape_module(text)              one module's rows, or None if unparseable
    build_function_shapes_artifact  the whole artifact for one repository

WHY THE PAGE IS NOT LEFT TO WORK ANY OF THIS OUT. Each label is cut HERE,
once, so two screens cannot show one function two ways; each jump carries its
kind as a FIELD, so no reader has to recognise English prose to tell a
`continue` from a `break`; and each count is stated even when it is zero,
because a function with no branches and a function nobody measured must never
read alike.
"""
import ast
from pathlib import Path

from . import __version__
from . import symbols
from .merge import _parser_lines   # ambitgraph/merge.py

INSTRUMENT = {"name": "ambitgraph.pyshapes", "version": __version__}

# A drawn label's characters. Stated as a number, and carried in the artifact,
# because the page fits labels to pixels AFTER this cut: without the number a
# reader cannot tell a label THIS engine shortened from one the page did, and
# the page would imply it had done the cutting.
TEXT_CAP = 45

# The flow tree this scan will record for one function. It sits well above
# the size of ordinary functions, so it is a guard against a pathological
# file and never a budget
# control -- which is why its refusal is exercised by a fixture built to
# exceed it rather than by any real function.
MAX_NODES_PER_FUNCTION = 400

# The mark a cut label ends with. The page cuts with this same character, so
# two cuts in series read as one convention to the eye.
ELLIPSIS = "…"

# Every jump this walker can record, and the ENUMERATION IS THE CONTRACT: the
# drawn arrow is chosen from this value, never from the prose beside it. A
# jump-shaped statement absent from this mapping is recorded as a plain step
# rather than as a jump whose kind the reader would have to guess.
JUMP_KINDS = {"Break": "leave", "Continue": "again"}

# What each jump says in words, for the reader. The kind above is what the
# drawing acts on; this is what a person reads.
JUMP_WORDS = {"leave": "leave the loop", "again": "next round of the loop"}

# The six counts the page draws bars for: no more, because a seventh would be
# drawn nowhere, and no fewer, because a missing one leaves a bar unfillable.
COUNT_NAMES = ("statements", "branches", "loops", "exits", "raises", "depth")

# WHERE A NODE HOLDS MORE NODES, declared once and read by every walker here
# and in the tests. A walker that retypes these names can add an arm to the
# tree that silently escapes the counting, the depth and the drawing.
BRANCH_KEYS = ("yes", "no", "body", "otherwise", "always")
#: Arms that are lists of their own little records, each holding nodes.
ARM_KEYS = ("handlers", "cases")

#: The arms each node kind holds, in the order the code runs them: the same
#: keys as above, paired with the kinds that carry them, so a reader of the
#: rows can tell a loop's `body` from a try's. A kind not named here holds no
#: arm.
ARMS_BY_KIND = {
    "branch": ("yes", "no"),
    "loop": ("body", "otherwise"),
    "try": ("body", "handlers", "otherwise", "always"),
    "switch": ("cases",),
}

_LOOP_NODES = (ast.For, ast.AsyncFor, ast.While)
_DEF_NODES = (ast.FunctionDef, ast.AsyncFunctionDef)


# ===========================================================================
# a node's label
# ===========================================================================

def _cut(text: str) -> str:
    """One line, at most TEXT_CAP characters, cut and marked.

    Collapses every run of whitespace so a statement written over three
    lines reads as one label, then, when it is still too long, cuts it on the
    last space inside the cap when that keeps at least half of the cap, and
    at the cap itself otherwise. A word cut that keeps less would shrink a
    header of long names to its keyword: two loops would both read "for…"
    and a handler "except…", and the reader could not tell them apart.
    """
    one_line = " ".join(text.split())
    if len(one_line) <= TEXT_CAP:
        return one_line
    within_cap = one_line[:TEXT_CAP]
    # everything before the last space inside the cap; the whole of it when
    # there is no space to cut on
    to_last_word = within_cap.rsplit(" ", 1)[0]
    kept = to_last_word if 2 * len(to_last_word) >= TEXT_CAP else within_cap
    return kept + ELLIPSIS


def _source(node, lines: list) -> str:
    """The source a node was written as, exactly, or "" when it has none.

    Cut from the module's lines by the node's own positions, by the same
    arithmetic as the standard library's segment reader: the node's first and
    last lines are sliced as UTF-8 bytes and decoded back, because a column is
    a BYTE count and slicing a str by it yields silently wrong text as soon as
    a multi-byte character sits earlier on the line; the lines between are kept
    whole.

    @param node: a parsed node (ast.AST)
    @param lines: the module's lines, from `merge._parser_lines` (list of str)
    @return: the node's source, or "" (str)
    """
    try:
        if node.end_lineno is None or node.end_col_offset is None:
            return ""
        first, last = node.lineno - 1, node.end_lineno - 1
        if first == last:
            return lines[first].encode()[node.col_offset:node.end_col_offset].decode()
        # the first line from the node's column, the whole lines between, the last line up to its end column
        head = lines[first].encode()[node.col_offset:].decode()
        tail = lines[last].encode()[:node.end_col_offset].decode()
        return head + "".join(lines[first + 1:last]) + tail
    except Exception:
        # A malformed position is a label this engine cannot state; an empty
        # one is drawn as an unlabelled box rather than crashing the scan.
        return ""


def _header_text(statement, lines: list) -> str:
    """The label for one statement: its own words for a simple statement,
    its HEADER alone for a compound one.

    A compound statement's body is drawn as its own nodes, so repeating the
    block in its header's label would draw the same code twice. The forms
    below are assembled from their parts -- never reprinted from the parse
    tree -- so the author's own quotes, brackets and spacing survive: a
    reprint turns `split("/")` into `split('/')` and a `for a, b in ...`
    into `for (a, b) in ...`, and the page would then show a line the file
    does not contain.

    @param lines: the module's lines as the parser numbers them, each with its
        own ending, from `merge._parser_lines` (list of str)
    @return: the statement's label, before it is cut to TEXT_CAP (str)
    """
    if isinstance(statement, ast.If):
        return _source(statement.test, lines)
    if isinstance(statement, ast.While):
        return "while " + _source(statement.test, lines)
    if isinstance(statement, (ast.For, ast.AsyncFor)):
        # an `async for` keeps its keyword, so the label reads as written
        return "%sfor %s in %s" % ("async " if isinstance(statement, ast.AsyncFor) else "",
                                   _source(statement.target, lines),
                                   _source(statement.iter, lines))
    if isinstance(statement, ast.Try) or _is_try_star(statement):
        return "try"
    if isinstance(statement, (ast.With, ast.AsyncWith)):
        return _first_line_of(statement, lines)
    if isinstance(statement, _DEF_NODES) or isinstance(statement, ast.ClassDef):
        return _first_line_of(statement, lines)
    if _is_match(statement):
        return "match " + _source(statement.subject, lines)
    return _source(statement, lines)


def _first_line_of(statement, lines: list) -> str:
    """A block statement's opening line without its colon.

    Used where the header IS the first line -- a def, a class, a with -- so
    the label reads as the author wrote it and the body stays with the
    nodes that draw it.

    @param lines: the module's lines as the parser numbers them, each with its
        own ending, from `merge._parser_lines` (list of str)
    @return: the opening line, its colon dropped (str)
    """
    first = _source(statement, lines).split("\n")[0].strip()
    return first[:-1].rstrip() if first.endswith(":") else first


def _handler_text(handler, lines: list, star: bool = False) -> str:
    """`except` (or `except*` in a try that catches exception groups), the
    exception it catches, and the name it binds.

    @param handler: one parsed handler (ast.ExceptHandler)
    @param lines: the module's lines as the parser numbers them, each with its
        own ending, from `merge._parser_lines` (list of str)
    @param star: whether the handler's try is a `try/except*` (bool)
    @return: the handler's label (str)
    """
    words = "except*" if star else "except"
    if handler.type is not None:
        words += " " + _source(handler.type, lines)
    if handler.name:
        words += " as " + handler.name
    return words


def _case_text(case, lines: list) -> str:
    """A match case's label: its pattern, then ` if ` and its guard when it
    has one.

    A guarded case runs only for the values its guard admits, so a label of
    the pattern alone would say the case runs for every value the pattern
    matches. Both parts are cut from the source as the author wrote them.

    @param case: one parsed case of a match statement (ast.match_case)
    @param lines: the module's lines as the parser numbers them, each with its
        own ending, from `merge._parser_lines` (list of str)
    @return: the case's label, before it is cut to TEXT_CAP (str)
    """
    words = _source(case.pattern, lines)
    if case.guard is not None:
        words += " if " + _source(case.guard, lines)
    return words


def _is_match(statement) -> bool:
    """A match statement, asked by name so this module imports cleanly on an
    interpreter whose ast has no Match node."""
    return type(statement).__name__ == "Match"


def _is_try_star(statement) -> bool:
    """`try/except*`, asked the same way and for the same reason."""
    return type(statement).__name__ == "TryStar"


# ===========================================================================
# the flow tree
# ===========================================================================

def _own_body(function) -> list:
    """A function's statements with its own docstring left out.

    The Library's drawings start at the statement AFTER the docstring and
    leave it out of the statement count. A docstring is what a function
    says, not a step in what it
    does. The rule is deliberately narrow -- the first statement only, and
    only when it is a plain string -- because only that position is a
    docstring; a bare string anywhere else is a statement like any other.
    """
    statements = list(function.body)
    first = statements[0] if statements else None
    if (isinstance(first, ast.Expr)
            and isinstance(getattr(first, "value", None), ast.Constant)
            and isinstance(first.value.value, str)):
        return statements[1:]
    return statements


def _flow(statements, lines: list) -> list:
    """The flow nodes for one statement sequence, in source order.

    Each statement becomes exactly one node of one of the eight recorded
    kinds, and a compound statement carries its own body under the key its
    kind gives it, so the tree's shape is the code's shape. Every label is cut
    from `lines`, the module's lines split once by `merge._parser_lines`.

    @param lines: the module's lines as the parser numbers them, each with its
        own ending, from `merge._parser_lines` (list of str)
    @return: the flow nodes, in source order (list of dict)
    """
    nodes = []
    for statement in statements:
        node = {"kind": "step", "text": _cut(_header_text(statement, lines)),
                "line": statement.lineno}
        if isinstance(statement, ast.If):
            node["kind"] = "branch"
            node["yes"] = _flow(statement.body, lines)
            node["no"] = _flow(statement.orelse, lines)
        elif isinstance(statement, _LOOP_NODES):
            node["kind"] = "loop"
            node["loop"] = "while" if isinstance(statement, ast.While) else "for"
            node["body"] = _flow(statement.body, lines)
            # A loop's `else` runs when the loop ended without a break. It is
            # drawn, because a statement the counts include and the drawing
            # omits is a function the page reports two ways.
            node["otherwise"] = _flow(statement.orelse, lines)
        elif isinstance(statement, ast.Try) or _is_try_star(statement):
            node["kind"] = "try"
            node["body"] = _flow(statement.body, lines)
            node["handlers"] = [
                {"text": _cut(_handler_text(handler, lines, _is_try_star(statement))),
                 "line": handler.lineno,
                 "body": _flow(handler.body, lines)}
                for handler in statement.handlers]
            # The two arms a reader most often looks for: `else` runs when
            # the body raised nothing, `finally` runs whatever happened. Both are always
            # present and empty when the source has none, the way a branch's
            # `no` side is -- an absent key and an empty arm would otherwise
            # say the same thing about two different pieces of code.
            node["otherwise"] = _flow(statement.orelse, lines)
            node["always"] = _flow(statement.finalbody, lines)
        elif isinstance(statement, ast.Return):
            node["kind"] = "exit"
        elif isinstance(statement, ast.Raise):
            node["kind"] = "raise"
        elif type(statement).__name__ in JUMP_KINDS:
            node["kind"] = "jump"
            node["jump"] = JUMP_KINDS[type(statement).__name__]
            node["text"] = JUMP_WORDS[node["jump"]]
        elif _is_match(statement):
            node["kind"] = "switch"
            node["cases"] = [
                {"text": _cut(_case_text(case, lines)),
                 "line": case.pattern.lineno,
                 "body": _flow(case.body, lines)}
                for case in statement.cases]
        elif isinstance(statement, (ast.With, ast.AsyncWith)):
            # No ninth kind is invented for a `with`: its header is a step
            # and the work it guards follows in sequence, so the reader sees
            # both and the recorded kind set stays the eight that are drawn.
            nodes.append(node)
            nodes.extend(_flow(statement.body, lines))
            continue
        nodes.append(node)
    return nodes


def _node_count(flow) -> int:
    """How many nodes a flow tree holds, every arm at every depth counted: the
    size the bound on one function's recorded structure is read against."""
    count = 0
    for node in flow or ():
        count += 1
        for key in BRANCH_KEYS:
            count += _node_count(node.get(key))
        for key in ARM_KEYS:
            for arm in node.get(key) or ():
                count += _node_count(arm.get("body"))
    return count


# ===========================================================================
# the counts, the values, the calls
# ===========================================================================

def _blocks_of(statement) -> list:
    """The statement blocks one compound statement holds, in source order.

    Read by name rather than by kind -- a body, an else part, a finally, each
    handler's body, each case's body -- so every walk below reaches the same
    blocks, and a compound statement of a kind not named here still has its
    blocks walked.

    @param statement: one parsed statement (ast.stmt)
    @return: each block it holds, a list of statements each (list of list)
    """
    blocks = [getattr(statement, field, None) or []
              for field in ("body", "orelse", "finalbody")]
    blocks.extend(arm.body for arm in getattr(statement, "handlers", None) or [])
    blocks.extend(arm.body for arm in getattr(statement, "cases", None) or [])
    return blocks


def _statements_of(function) -> list:
    """Every statement inside one function, its nested definitions' own
    bodies left out: a nested function's statements belong to that
    function's row and are never counted twice."""
    found = []

    def visit(statements):
        for statement in statements:
            found.append(statement)
            if isinstance(statement, _DEF_NODES) \
                    or isinstance(statement, ast.ClassDef):
                continue
            for block in _blocks_of(statement):
                visit(block)

    visit(_own_body(function))
    return found


def _is_elif(statement, lines: list) -> bool:
    """Whether an if statement's else part is an `elif`.

    The parser gives an `elif` and an `else:` holding an if the same tree: an
    else part of exactly one if. Only the source tells them apart, by the
    keyword written where that inner if starts, and the two read differently:
    an elif is written at its if's indentation, an if inside `else:` one
    indentation deeper.

    @param statement: one parsed if statement (ast.If)
    @param lines: the module's lines as the parser numbers them, each with its
        own ending, from `merge._parser_lines` (list of str)
    @return: True when the else part is written as an elif (bool)
    """
    if len(statement.orelse) != 1 or not isinstance(statement.orelse[0], ast.If):
        return False
    return _source(statement.orelse[0], lines).startswith("elif")


def _depth(statements, lines: list, level: int = 1) -> int:
    """How many levels of indentation one block's steps are written at.

    Each statement is a step at `level`, and each block a compound statement
    holds sits one level in, as the source indents it. Four statements are
    read apart from that rule: a with block's body continues at the with's
    own level, since the flow draws it in sequence after its header; an elif
    continues its if's chain at that if's level, since the source writes it
    at that indentation, though the Steps chart and the flowchart draw each
    elif inside the no answer of the question before it, one level deeper; a
    match's case bodies sit one level in from the match, their case line
    adding none; and a function or class defined here is one step, its body
    left to its own row. A block that holds no statement holds no step and
    reads 0.

    @param statements: one block's statements (list of ast.stmt)
    @param lines: the module's lines as the parser numbers them, each with its
        own ending, from `merge._parser_lines` (list of str)
    @param level: the level this block's statements sit at (int)
    @return: the deepest level a step reaches, 0 for no step (int)
    """
    deepest = 0
    for statement in statements:
        deepest = max(deepest, level)
        if isinstance(statement, _DEF_NODES) or isinstance(statement, ast.ClassDef):
            continue
        if isinstance(statement, (ast.With, ast.AsyncWith)):
            deepest = max(deepest, _depth(statement.body, lines, level))
            continue
        if isinstance(statement, ast.If) and _is_elif(statement, lines):
            # the if's own body one level in, its elif at the if's own level
            deepest = max(deepest, _depth(statement.body, lines, level + 1),
                          _depth(statement.orelse, lines, level))
            continue
        for block in _blocks_of(statement):
            deepest = max(deepest, _depth(block, lines, level + 1))
    return deepest


def _counts(function, lines: list) -> dict:
    """The six counts, every one stated even when it is zero.

    @param function: one parsed function (ast.FunctionDef or AsyncFunctionDef)
    @param lines: the module's lines as the parser numbers them, each with its
        own ending, from `merge._parser_lines` (list of str)
    @return: each of COUNT_NAMES with its number (dict)
    """
    statements = _statements_of(function)
    return {
        "statements": len(statements),
        "branches": sum(1 for s in statements if isinstance(s, ast.If)),
        "loops": sum(1 for s in statements if isinstance(s, _LOOP_NODES)),
        "exits": sum(1 for s in statements if isinstance(s, ast.Return)),
        "raises": sum(1 for s in statements if isinstance(s, ast.Raise)),
        "depth": _depth(_own_body(function), lines),
    }


def _own_nodes(function):
    """Every ast node inside one function, its nested definitions' bodies left
    out, so this function's rows describe THIS function.

    `ast.walk` descends into a nested `def`, which would give the parent the
    names and the calls of a child that already has a row of its own -- the
    same work counted twice, and a parent credited with a call it does not
    make. The statement walk already stops at a nested definition; this is the
    same boundary for the expression walk, so one function means one thing to
    every field of its row.
    """
    seen = list(_own_body(function))
    while seen:
        node = seen.pop()
        yield node
        # A nested definition is itself part of this function -- it is a
        # statement here, and the reader sees that this function defines it --
        # but its INSIDES belong to its own row, so the walk stops at its edge.
        # Its DEFINITION-TIME parts are not insides: they run here, where the
        # definition is written, so they stay in this function's walk.
        # THE STOP IS LOAD-BEARING FOR MORE THAN THE BODY: a definition's type
        # parameters are among its child nodes, so without this stop they would
        # ride the generic walk below into the enclosing function and be
        # credited as calls it makes -- which they are not, since a type
        # parameter's default is evaluated lazily. Taking the stop out reds the
        # type-parameter pin as well as the depth ones.
        if isinstance(node, _DEF_NODES) or isinstance(node, ast.ClassDef):
            seen.extend(_definition_time_parts(node))
            continue
        seen.extend(ast.iter_child_nodes(node))


def _definition_time_parts(definition) -> list:
    """The parts of a nested definition that run in the ENCLOSING scope.
    Logic: collects the decorators, then the argument defaults where the node
    has arguments, then a class's bases and keywords -- every expression
    evaluated when the definition is written rather than when the nested unit
    is later called.

    A DEFINITION'S TYPE PARAMETERS ARE LEFT OUT ON PURPOSE, and the reason is
    measured rather than assumed, because the obvious repair here is to add
    them. A type parameter's bound and its default are evaluated LAZILY: for
    `def unit[T = make_default()](value=arg_default())`, after the definition
    and after a call to the unit, only the ARGUMENT default has run. The type
    parameter's default runs when something first reads it, which may be never.
    So it is not a definition-time call, and crediting it to the enclosing
    scope would claim a call that nothing makes. Annotations, including a
    return annotation, are left out for a near relative of the same reason:
    whether they are evaluated at all depends on the module carrying
    `from __future__ import annotations`.

    @param definition: a nested function, async function or class node (ast.AST)
    @return: the nodes the enclosing function's walk should continue through
        (list of ast.AST)
    """
    # a decorator is evaluated at definition time on every kind of definition
    parts = list(definition.decorator_list)
    arguments = getattr(definition, "args", None)
    if arguments is not None:
        parts.extend(arguments.defaults)
        # a keyword-only argument with no default holds None in this list
        parts.extend(default for default in arguments.kw_defaults
                     if default is not None)
    # a class states its bases and keywords where it is written, not on call
    parts.extend(getattr(definition, "bases", ()))
    parts.extend(getattr(definition, "keywords", ()))
    return parts


def _values(function) -> list:
    """One row per name the function sets: where it is set, where it is read,
    and whether it is what the caller gets back.

    The rows are sorted by name so two scans of one repository write the
    same bytes.
    """
    set_at, read_at, returned = {}, {}, set()
    for node in _own_nodes(function):
        if isinstance(node, ast.Name):
            where = set_at if isinstance(node.ctx, ast.Store) else read_at
            where.setdefault(node.id, set()).add(node.lineno)
        elif isinstance(node, ast.Return) and isinstance(node.value, ast.Name):
            returned.add(node.value.id)
    return [{"name": name,
             "set": sorted(set_at[name]),
             "read": sorted(read_at.get(name, ())),
             "leaves": name in returned}
            for name in sorted(set_at)]


def _calls(function) -> list:
    """One row per call site: the name called, its line, and how it was
    written -- a bare name or a receiver's attribute, which the page draws
    differently. Which file a name resolves to is the call lane's question
    and is deliberately not answered here."""
    rows = []
    for node in _own_nodes(function):
        if not isinstance(node, ast.Call):
            continue
        called = node.func
        if isinstance(called, ast.Name):
            rows.append({"name": called.id, "line": node.lineno,
                         "kind": "name"})
        elif isinstance(called, ast.Attribute):
            rows.append({"name": called.attr, "line": node.lineno,
                         "kind": "attribute"})
    rows.sort(key=lambda row: (row["line"], row["name"], row["kind"]))
    return rows


def _calls_itself(function, calls) -> bool:
    """True when the function calls its own name AS A BARE NAME.

    An attribute call is not counted: `obj.run()` inside a function called
    `run` reaches whatever `obj` holds, which this lane does not resolve, and
    counting it would make an ordinary method call on an unrelated object read as
    recursion. A DISCLOSED LIMIT in the other direction: genuine recursion
    written through a receiver -- `self.run()` -- is not recorded either,
    because telling the two apart needs the scope work the call lane owns and
    this lane deliberately does not do. Absent rather than guessed.
    """
    return any(row["name"] == function.name and row["kind"] == "name"
               for row in calls)


# ===========================================================================
# one module's rows
# ===========================================================================

def _definitions(tree) -> list:
    """Every function definition in a module, at any nesting depth."""
    return [node for node in ast.walk(tree) if isinstance(node, _DEF_NODES)]


def shape_module(text: str):
    """One module's rows, sorted by the line each function is defined on, or
    None when the text is not parseable Python.

    None is the caller's cue to count the file blind: a file nobody could
    read and a file with nothing in it are two states, and only a counted
    one can be told from the other.
    """
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return None
    # split once, here, so every function's labels are cut from the same lines; the
    # splitter ends a line only where the parser does (LF, CR LF, a lone CR), never at
    # the form feeds and separators str.splitlines also breaks at
    lines = _parser_lines(text)
    rows = []
    for function in _definitions(tree):
        flow = _flow(_own_body(function), lines)
        nodes = _node_count(flow)
        row = {"name": function.name, "def_line": function.lineno,
               "counts": _counts(function, lines),
               "values": _values(function), "calls": _calls(function)}
        row["recursive"] = _calls_itself(function, row["calls"])
        if nodes > MAX_NODES_PER_FUNCTION:
            # No flow at all, and the refusal said in a field: the page tells
            # the reader the function is larger than this scan records,
            # rather than drawing a truncated picture as if it were whole.
            row["over_bound"] = True
        else:
            row["flow"] = flow
        rows.append(row)
    rows.sort(key=lambda row: (row["def_line"], row["name"]))
    return rows


# ===========================================================================
# the artifact
# ===========================================================================

def _is_really_empty(repo, uid: str) -> bool:
    """Whether a file that read as the empty string is genuinely empty.

    Returns False when the question cannot be answered -- a file the disk will
    not even describe is certainly not one this lane read, and the safe answer
    for a counter is the one that counts it.
    """
    try:
        return (Path(repo) / uid).stat().st_size == 0
    except OSError:
        return False


def build_function_shapes_artifact(repo, symbols_artifact, cfg, *,
                                   generated_at: str, cache=None,
                                   coverage_bounds=None,
                                   inventory_sha256=None) -> dict:
    """Every function's shape in one repository, as the Library reads it.

    Walks the file plane symbols.json already recorded -- never the disk
    again -- reads each Python file's text through the scan's own cache, and
    returns the artifact: the rows sorted by (unit, def_line), which is the
    seam the page joins on, and a coverage block saying which languages were
    present, which were shaped, what could not be read and what bounds this
    run applied.

    FUNCTIONS ONLY. Class and record rows are another lane's artifact, so a
    reader is never told one fact by two writers.
    """
    cache = cache if cache is not None else symbols.FileCache(repo)
    files = symbols_artifact.get("files") or []
    present, blind_by_uid, rows = {}, {}, []
    for entry in files:
        lang = entry.get("lang") or ""
        if lang:
            present[lang] = present.get(lang, 0) + 1
        if lang != "py":
            continue
        uid = entry["uid"]
        raw = cache.raw(uid)
        if raw == "" and not _is_really_empty(repo, uid):
            # The cache answers an unreadable file with the empty string, which
            # parses perfectly and yields no functions -- so a file nobody could
            # read would leave the same trace as a file with nothing in it, and
            # the page would say "measured, nothing to draw" over a file the
            # scan never read. The disk is asked which of the two it was.
            blind_by_uid[uid] = "py_unreadable"
            continue
        module_rows = shape_module(raw)
        if module_rows is None:
            blind_by_uid[uid] = "py_parse_error"
            continue
        for row in module_rows:
            row["unit"] = uid
            rows.append(row)
    # The counts are read off the per-file list rather than kept beside it, so
    # they always agree with it: a file the listing names twice (an unmerged path
    # appears once per merge stage) is still one blind file.
    blind = {}
    for blind_class in blind_by_uid.values():
        blind[blind_class] = blind.get(blind_class, 0) + 1
    rows.sort(key=lambda row: (row["unit"], row["def_line"], row["name"]))
    over_bound = sum(1 for row in rows if row.get("over_bound"))
    # The run's own disclosures, carried exactly as this artifact's siblings
    # carry them: the exclusion record so a reader of THIS file alone sees what
    # the scan left out, and the digest of the inventory it describes so a
    # directory whose files were written over two scans cannot read as
    # agreeing. An absent record reads UNKNOWN rather than empty -- never
    # measured and measured-as-nothing are different states.
    from .inventory import unknown_coverage_bounds
    coverage = {
        "languages_present": present,
        # One lane today. A language present and not named here is the page's
        # cue to say no structure was read for it, which is a different
        # statement from a file that held nothing.
        "languages_shaped": ["py"],
        # Only the classes that occurred, matching the convention every other
        # coverage block in this engine already follows.
        "blind": blind,
        # Which files those counts are, each with its class, so a page can say
        # "not read" over the file itself. Always written: present and empty is
        # "measured, nothing blind", while an older engine writes no key at all.
        "blind_by_uid": dict(sorted(blind_by_uid.items())),
        "bounds": {"max_nodes_per_function": MAX_NODES_PER_FUNCTION,
                   "functions_over_bound": over_bound,
                   "text_cap": TEXT_CAP},
        "coverage_bounds": (coverage_bounds if coverage_bounds is not None
                            else unknown_coverage_bounds()),
    }
    if inventory_sha256 is not None:
        coverage["inventory_sha256"] = inventory_sha256
    return {
        "v": 1,
        "generated_at": generated_at,
        "instrument": dict(INSTRUMENT),
        "engine": f"ambitgraph {__version__}",
        "config_hash": symbols.config_hash(cfg),
        "coverage": coverage,
        "shapes": rows,
    }
