"""results/object_schema.json -- the objects a repository declares, as the code
declares them.

THE SECRET THIS MODULE HIDES: what an object IS across one scan. The symbol
plane answers "what definitions does this file hold"; this answers "what shape
does this object have, and how does it stand to the others". Those are different
questions with different inputs -- the second needs the whole run, because a base
class named in one file is declared in another -- so they are different modules,
and `symbols.py` never learns about relations.

WHAT ONE FILE PROVES: the half of a class row readable without leaving the
file -- the bases it declares as it declares them, its decorators, its fields
with the types they name, its methods with their visibility, and whether it is
abstract. For the JS family -- a class, an interface, an object type alias --
`jsobjects` reads the same half from that family's own text, with the keys each
kind can declare.

WHAT THE WHOLE RUN PROVES: `bases_resolved`, `bases_unresolved`, `subclasses`,
`depth`, `holds`, and the four dispositions `overrides`, `inherits`, `adds` and
`declines` all need the OTHER units -- which class a base name refers to is a
question about the run, not about the file. A run-level pass fills them once
every file has been read. A row that pass does not measure carries none of
these keys, ABSENT rather than present and empty, because an empty list would
say "measured, and there are none" about something nothing measured.

RECORDS: an object with a stable field set that no `class` statement declares,
admitted from how the code builds and reads dict literals, under the rule the
artifact itself states. A record carries no relation key.

THE ARTIFACT IS NOT A MEMBER OF THE RUN'S COHERENCE SET. A run directory written
by an engine that never knew about this file is COMPLETE, not incoherent: its
absence means the engine had not learned to draw these objects, which is absence
and never an alarm. It IS a member of the regenerated set, so an engine change
rebuilds it rather than leaving a stale schema beside fresh artifacts. Those two
predicates are separate tuples in `pipeline.py` for exactly this reason.

The relations are resolved for the languages in `RELATED_LANGS` only. A shaped
language outside it has its members read and its relations left absent, and the
artifact names which languages are which.

THE PARSE COST, stated rather than hidden: this pass parses each Python file
once, and the symbol pass parses it once, so a Python file is parsed twice per
scan. A JS-family file's blanked views come from the scan's shared cache, so
it is not blanked again here. The two passes do not share one Python tree;
that is named here so the cost is known rather than discovered.
"""
import ast
from collections import Counter
from pathlib import Path

from . import __version__
from . import edges
from .explain import count_word     # ambitgraph/explain.py: the package's one word chooser
from . import jsobjects
from . import pycalls
from . import symbols

INSTRUMENT = {"name": "ambitgraph.objects", "version": __version__}

#: The languages this pass can read structure for. A language absent from here
#: is counted as present and left out of `languages_shaped`, so the page says
#: once per file that this scan does not read its structure. Python's rows come
#: from its own syntax tree here; the JS family's from `jsobjects`.
SHAPED_LANGS = ("js", "py")

#: The shaped languages whose rows also carry the run-level relations -- resolved
#: bases, subclasses, depth, composition and the four dispositions. A shaped
#: language absent from here has its members read and its relations NOT, so its
#: rows carry no relation key and no package row counts a zero for it: a count
#: nobody measured must never read as a measured zero.
RELATED_LANGS = ("py",)

#: The not-implemented error a Python body raises to declare itself abstract.
#: Named here rather than matched inline so the one spelling has one home.
PYTHON_NOT_IMPLEMENTED = "NotImplementedError"


def _expression_text(node) -> str:
    """One expression as written, for a base, a decorator or an annotation.

    Uses the standard library's own unparser rather than a printer of our own:
    a base is `Wire`, `abc.ABC` or `Generic[T]`, and every one of those already
    has exactly one correct rendering that ast knows how to produce.
    """
    return ast.unparse(node)


def _raises_not_implemented(body: list) -> bool:
    """Whether a method body does nothing but raise the not-implemented error.

    A docstring above the raise is still nothing but the raise -- a stub that
    explains itself is the commonest form of the shape. Accepts both
    `raise NotImplementedError` and `raise NotImplementedError("...")`, and
    refuses a body that does anything else at all.
    """
    statements = [statement for statement in body
                  if not (isinstance(statement, ast.Expr)
                          and isinstance(statement.value, ast.Constant)
                          and isinstance(statement.value.value, str))]
    if len(statements) != 1 or not isinstance(statements[0], ast.Raise):
        return False
    raised = statements[0].exc
    if isinstance(raised, ast.Call):  # raise NotImplementedError("why")
        raised = raised.func
    if isinstance(raised, ast.Name):
        return raised.id == PYTHON_NOT_IMPLEMENTED
    if isinstance(raised, ast.Attribute):  # a module-qualified spelling
        return raised.attr == PYTHON_NOT_IMPLEMENTED
    return False


#: The decorator names the language recognises as declaring a member abstract.
#: A DECLARED SET matched against a decorator's TERMINAL NAME -- never a
#: substring of the whole expression, which would make
#: `@register("abstract widgets")` mark its class abstract: the word appears in
#: an ARGUMENT, which is the caller's data and says nothing about the member.
ABSTRACT_DECORATORS = frozenset({
    "abstractmethod", "abstractproperty",
    "abstractclassmethod", "abstractstaticmethod"})


def _decorator_terminal_name(node) -> str:
    """The name a decorator expression ends in.

    `abstractmethod` gives abstractmethod, `abc.abstractmethod` gives
    abstractmethod, and `register("abstract widgets")` gives register. The
    terminal name is what the language itself looks up, so it is what a marker
    is matched against.
    """
    if isinstance(node, ast.Call):
        node = node.func
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Name):
        return node.id
    return ""


def _is_abstract_marker(node) -> bool:
    """Whether one method declares its class abstract.

    Two markers, both the contract's: a decorator the language recognises as
    abstract (`abstractmethod`, however it is imported or qualified), or a body
    that only raises the not-implemented error.
    """
    for decorator in node.decorator_list:
        if _decorator_terminal_name(decorator) in ABSTRACT_DECORATORS:
            return True
    return _raises_not_implemented(node.body)


def _class_fields(node) -> list:
    """The fields a class body declares, in source order.

    An annotated assignment carries the type it names; a plain assignment is
    still a field and its type is None -- ABSENT rather than inferred, because
    a type read off a value is a guess and this artifact does not guess.
    Assignments to anything but a plain name (a subscript, an attribute) are not
    field declarations and are left out.
    """
    fields = []
    for statement in node.body:
        if isinstance(statement, ast.AnnAssign):
            if isinstance(statement.target, ast.Name):
                fields.append({"name": statement.target.id,
                               "type": _expression_text(statement.annotation),
                               "line": statement.lineno})
        elif isinstance(statement, ast.Assign):
            for target in statement.targets:
                if isinstance(target, ast.Name):
                    fields.append({"name": target.id, "type": None,
                                   "line": statement.lineno})
    return fields


def _class_methods(node) -> list:
    """The methods a class body defines, in source order.

    Visibility comes from the symbol plane's own rule, so a method's visibility
    is one answer computed in one place rather than two that could drift.
    """
    function_types = (ast.FunctionDef, ast.AsyncFunctionDef)
    return [{"name": statement.name, "def_line": statement.lineno,
             "visibility": symbols._python_member_visibility(statement.name)}
            for statement in node.body if isinstance(statement, function_types)]


def _class_row(unit: str, node) -> dict:
    """One object row for one class definition, from what its own file proves."""
    methods = _class_methods(node)
    function_types = (ast.FunctionDef, ast.AsyncFunctionDef)
    abstract = any(_is_abstract_marker(statement) for statement in node.body
                   if isinstance(statement, function_types))
    return {"unit": unit, "name": node.name, "def_line": node.lineno,
            "kind": "class",
            # `bases` is what the code wrote, in the order it wrote them,
            # because that order decides which parent's method wins
            "bases": [_expression_text(base) for base in node.bases],
            "decorators": [_expression_text(decorator)
                           for decorator in node.decorator_list],
            "fields": _class_fields(node),
            "methods": methods,
            "abstract": abstract}


def _class_entries_from_tree(unit: str, tree) -> list:
    """(row, extra) for every class in an already-parsed tree."""
    return [(_class_row(unit, node), _class_extra(node))
            for node in ast.walk(tree) if isinstance(node, ast.ClassDef)]


def _python_class_entries(unit: str, text: str) -> list:
    """(row, extra) for every class the file declares, at any depth.

    Walks the whole tree rather than the module body alone: a class nested in a
    function or in another class is an object a reader can be shown, and its
    (unit, def_line) identifies it exactly as a module-level one's does. The
    extra travels beside the row, never inside it -- the run-level pass needs
    method bodies and the artifact must not carry them.

    Raises nothing of its own: a caller that hands unparseable text gets the
    parser's own error and decides what to do with the file.
    """
    return _class_entries_from_tree(unit, ast.parse(text))


def python_object_rows(unit: str, text: str) -> list:
    """Every class the file declares, at any depth, as object rows."""
    return [row for row, _extra in _python_class_entries(unit, text)]


#: Annotations that hold MANY of the class they name. `Wire | None` is still one
#: Wire, which is why an optional is a union and not a member of this set.
CONTAINER_NAMES = frozenset({
    "list", "set", "tuple", "dict", "frozenset", "deque",
    "List", "Set", "Tuple", "Dict", "FrozenSet",
    "Sequence", "Iterable", "Iterator", "Collection", "Mapping"})

#: The constants a declining member returns in place of what the base computed.
#: Narrow on purpose: `0` and `False` are not in this set, because a subclass
#: answering False where its base answered True has given a different ANSWER,
#: not declined to answer. Only an absence counts: None, an empty string, an
#: empty container.
EMPTY_RETURN_VALUES = (None, "")


def _returns_constant_emptiness(body: list) -> bool:
    """Whether a method body does nothing but return an empty constant.

    One of the two shapes that count as DECLINING a member. A docstring above
    the return is still nothing but the return. An empty container literal counts
    and so does None; a return of anything computed does not, because a member
    with a body is a member, however small.
    """
    statements = [statement for statement in body
                  if not (isinstance(statement, ast.Expr)
                          and isinstance(statement.value, ast.Constant)
                          and isinstance(statement.value.value, str))]
    if len(statements) != 1 or not isinstance(statements[0], ast.Return):
        return False
    returned = statements[0].value
    if returned is None:  # a bare `return`
        return True
    if isinstance(returned, ast.Constant):
        return returned.value in EMPTY_RETURN_VALUES
    if isinstance(returned, (ast.List, ast.Set, ast.Tuple)):
        return not returned.elts
    if isinstance(returned, ast.Dict):
        return not returned.keys
    return False


def _class_extra(node) -> dict:
    """What the run-level pass needs about one class and the artifact does not.

    The dispositions cannot be read from a row: telling a redefinition that
    REFUSES a member from one that reimplements it needs the method's body, and
    the body is gone by the time a row exists. Collected here, on the same walk
    that builds the row, and never emitted.
    """
    function_types = (ast.FunctionDef, ast.AsyncFunctionDef)
    refuses, returns_empty = set(), set()
    for statement in node.body:
        if not isinstance(statement, function_types):
            continue
        if _raises_not_implemented(statement.body):
            refuses.add(statement.name)
        elif _returns_constant_emptiness(statement.body):
            returns_empty.add(statement.name)
    return {"refuses": refuses, "returns_empty": returns_empty}


def _annotation_holds(type_text: str, unit: str, index: dict, bindings: dict,
                      known_uids: set,
                      module_names: dict) -> dict | None:
    """The known class an annotation names, and whether it names many of them.

    Re-parses the annotation as an expression rather than matching its text: a
    union, a subscripted container and a dotted name are three different shapes
    and the parser already tells them apart. `many` is true when a container is
    subscripted anywhere in the annotation, so `list[Wire]` and `dict[str, Wire]`
    hold many while `Wire | None` holds one. Returns None when the annotation
    names no class this run declared -- a field, not a composition edge, because
    a line drawn to something the run never saw is a line drawn to nothing.
    """
    try:
        tree = ast.parse(type_text, mode="eval")
    except SyntaxError:
        return None
    many = any(isinstance(node, ast.Subscript)
               and ast.unparse(node.value).split(".")[-1] in CONTAINER_NAMES
               for node in ast.walk(tree))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Name):
            continue
        target = _resolve_one_base(node.id, unit, index, bindings, known_uids,
                                  module_names)
        if target is not None:
            return {"class": target["name"], "unit": target["unit"],
                    "many": many}
    return None


def _resolve_one_base(base: str, unit: str, index: dict, bindings: dict,
                      known_uids: set, module_names: dict,
                      defining: dict | None = None) -> dict | None:
    """Which declared class one base name refers to, or None when unknowable.

    Two ways a base resolves, and no third. Its own file first: a class declared
    in the same unit needs no import at all -- but only a MODULE-LEVEL one. A
    class declared inside a function is never a base target, because no other
    module could import that twin and the language would not resolve a
    module-level base name to it; reaching it would draw a confident wrong edge
    at exactly the place a name is ambiguous. The cost of the narrowing is a
    nested class inheriting a nested sibling, which now goes NAMED-unresolved
    instead: a named absence beats a wrong edge, which is this artifact's rule
    everywhere else too.

    Nor is the class being defined ever its own base. While `class Echo(Echo):`
    runs, the name still means what it meant before the statement -- an import,
    or an earlier class of the file -- so a same-file answer that is `defining`
    itself is passed over and the imports answer instead; an import from outside
    the scanned code leaves the base unresolved, which cuts the chain. Where the
    file declares the name more than once before `defining`, the name means
    the NEAREST earlier module-level class of it, the one the file bound last:
    of three `Tri`, each built on the one before, the third is built on the
    second.

    Then the file's OWN IMPORTS -- the `from X import Name` bindings, resolved
    through the call graph's own resolver so a base and a call edge agree about
    what a repo import means.

    A base is only a candidate when it is a PLAIN IDENTIFIER. `mod.Base` cannot
    resolve here, because a plain `import mod` binds only `mod` and the call
    graph deliberately does not track it; `Generic[T]` is not a name at all.
    Those come back None and are NAMED as unresolved, never dropped and never
    guessed -- a tree short a parent with no word said is the failure this whole
    field exists to prevent.

    `index` maps (unit, name) to every class of that name in the unit, in line
    order; `module_names` maps each module-level class name of the unit to the
    lines it is declared on.
    """
    if not base.isidentifier():
        return None
    if base in module_names:
        same_file = _same_file_class(index.get((unit, base), []),
                                     module_names[base], defining)
        if same_file is not None:
            return same_file
    binding = bindings.get(base)
    if binding is None:
        return None
    dots, remainder, original_name = binding
    target, resolved = edges._resolve_python_import(dots, remainder, unit,
                                                    known_uids)
    if not resolved:
        return None
    # an imported name answers with the file's first class of that name
    return next(iter(index.get((target, original_name), [])), None)


def _same_file_class(declared: list, module_lines, defining: dict | None) -> dict | None:
    """Which class of its own file a base name means, or None for none.

    Logic: for a class being defined, the latest module-level class of the name
      declared above it, since that is what the name is bound to while its class
      statement runs; with none above it, the file's first class of the name
      unless that is the class being defined, which is never its own base. With
      no class being defined, as for a field's annotation, the first class of
      the name.
    @param declared: every class of the file with that name, in line order (list)
    @param module_lines: the lines the file declares a module-level class of
      that name on (set)
    @param defining: the class whose base is being resolved, or None (dict/None)
    @return: the class's row, or None (dict/None)
    """
    if defining is not None:
        # the module-level classes of the name declared above the class being defined
        above = [row for row in declared if row["def_line"] in module_lines
                 and row["def_line"] < defining["def_line"]]
        if above:
            return above[-1]
    first = declared[0] if declared else None
    # the class being defined is never its own base: the name meant something else
    return first if first is not defining else None


def _depth_of(row_key, resolved_parents: dict, seen=None) -> int:
    """The longest chain of resolved bases above one class.

    Counts only what resolved: a class whose parent could not be resolved
    carries the depth it can PROVE, and the unresolved name beside it is what
    tells the page the chain is cut. Cycle-safe, because a repository can
    declare a cycle the language would refuse at import time and a scan must
    survive reading it.
    """
    seen = seen or set()
    if row_key in seen:
        return 0
    seen = seen | {row_key}
    parents = resolved_parents.get(row_key, ())
    if not parents:
        return 0
    return 1 + max(_depth_of(parent, resolved_parents, seen)
                   for parent in parents)


def _binds_at_module_level(tree, name: str) -> bool:
    """Whether a file's module scope binds one name.

    Logic: walks the module's own statements without entering a function, class
      or lambda body, each a scope of its own, looking for the name as an
      assignment target, an import's bound name, or a def or class name; a star
      import may bind anything, so it counts as binding the name.
    @param tree: the file's parsed module (ast.Module)
    @param name: the name to look for (str)
    @return: True when the module scope binds the name (bool)
    """
    pending = list(tree.body)
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if node.name == name:
                return True
            continue  # its body is a scope of its own
        if isinstance(node, ast.Lambda):
            continue
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store) and node.id == name:
            return True
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            # `import a.b` binds `a`; an `as` name is what an alias binds
            if any(alias.name == "*" or (alias.asname or alias.name.split(".")[0]) == name
                   for alias in node.names):
                return True
        pending.extend(ast.iter_child_nodes(node))
    return False


def _resolve_relations(rows: list, by_unit: dict, known_uids: set,
                       extras: dict, module_classes: dict,
                       object_rebound: set) -> None:
    """Fill each row's relations in place, from the whole run.

    Runs after every file has been read, because which class a base name refers
    to is a question about the RUN and not about the file. Fills, per row:
    `bases_resolved` in declaration order (two resolved bases are two parents,
    and that order decides which one's method wins), `bases_unresolved` by name,
    `subclasses` as the inverse computed once so no page re-derives it, and
    `depth`.

    A base written exactly `object` is NO base: it names the root every class
    already has, so `class X(object):` stands to its bases as `class X:` does.
    In a file that binds the name `object` itself it names whatever the file
    bound, and it is resolved like any other base.

    @param object_rebound: the units whose module scope binds the name `object` (set)
    """
    # (unit, name) -> every row of that name in the unit, lowest def_line first
    # because rows arrive sorted, so a base name resolves to the declaration it
    # was bound to where the class statement stands
    index = {}
    for row in rows:
        index.setdefault((row["unit"], row["name"]), []).append(row)

    resolved_parents = {}
    for row in rows:
        row_key = (row["unit"], row["name"], row["def_line"])
        bindings = by_unit.get(row["unit"], {})
        module_names = module_classes.get(row["unit"], {})
        resolved, unresolved, parent_keys = [], [], []
        for base in row["bases"]:
            if base == "object" and row["unit"] not in object_rebound:
                continue  # the root every class has, never a parent of its own
            parent = _resolve_one_base(base, row["unit"], index, bindings,
                                       known_uids, module_names, defining=row)
            if parent is None:
                unresolved.append(base)
                continue
            resolved.append({"name": parent["name"], "unit": parent["unit"],
                             "def_line": parent["def_line"]})
            parent_keys.append((parent["unit"], parent["name"],
                                parent["def_line"]))
        row["bases_resolved"] = resolved
        row["bases_unresolved"] = unresolved
        row["subclasses"] = []
        resolved_parents[row_key] = parent_keys

    by_key = {(row["unit"], row["name"], row["def_line"]): row for row in rows}
    for row in rows:
        row_key = (row["unit"], row["name"], row["def_line"])
        for parent_key in resolved_parents[row_key]:
            by_key[parent_key]["subclasses"].append(
                {"name": row["name"], "unit": row["unit"],
                 "def_line": row["def_line"]})
    for row in rows:
        row["depth"] = _depth_of((row["unit"], row["name"], row["def_line"]),
                                 resolved_parents)
    _fill_dispositions(rows, by_key, resolved_parents, extras, index,
                       by_unit, known_uids, module_classes)


def _ancestors_of(row_key, resolved_parents: dict) -> list:
    """Every resolved class above one, NEAREST FIRST and without repeats.

    The fallback order for a hierarchy that has no method order: breadth-first
    from the class, its parents in the order it declares them. Cycle-safe for
    the same reason the depth walk is.
    """
    order, queue, seen = [], list(resolved_parents.get(row_key, ())), set()
    while queue:
        parent = queue.pop(0)
        if parent in seen:
            continue
        seen.add(parent)
        order.append(parent)
        queue.extend(resolved_parents.get(parent, ()))
    return order


def _linearised(row_key, resolved_parents: dict, orders: dict,
                visiting: set) -> list | None:
    """The class followed by every resolved class above it, in Python's C3 order.

    Logic: merges the parents' own orders with the parents' declared order,
      each step taking the first head no other sequence holds later on; no
      such head, or a class above itself, means the language would refuse the
      hierarchy and the answer is None.
    @param row_key: (unit, name, def_line) of the class (tuple)
    @param resolved_parents: each class's resolved parents, in declared order (dict)
    @param orders: the orders already worked out, keyed like row_key, filled in place (dict)
    @param visiting: the classes whose order is being worked out above this call (set)
    @return: the order, the class itself first, or None where none exists (list/None)
    """
    if row_key in orders:
        return orders[row_key]
    if row_key in visiting:
        return None  # the class sits above itself: a cycle has no order
    visiting.add(row_key)
    parents = list(resolved_parents.get(row_key, ()))
    sequences = []
    for parent in parents:
        parent_order = _linearised(parent, resolved_parents, orders, visiting)
        if parent_order is None:
            break
        sequences.append(list(parent_order))
    else:
        sequences.append(parents)
    visiting.discard(row_key)
    if len(sequences) != len(parents) + 1:
        orders[row_key] = None  # a parent with no order leaves none for its child
        return None
    order = [row_key]
    while True:
        sequences = [sequence for sequence in sequences if sequence]
        if not sequences:
            break
        # the first head that no sequence holds later on, or None if every head is
        head = next((sequence[0] for sequence in sequences
                     if not any(sequence[0] in other[1:] for other in sequences)),
                    None)
        if head is None:
            orders[row_key] = None  # the parents order the same classes both ways
            return None
        order.append(head)
        for sequence in sequences:
            if sequence[0] == head:
                sequence.pop(0)
    orders[row_key] = order
    return order


def _method_order(row_key, resolved_parents: dict, orders: dict) -> list:
    """Every resolved class above one, in the order the language looks a member up.

    Logic: Python's C3 order over the bases the scan resolved; where the
      hierarchy has none, the resolved classes nearest first.
    @param row_key: (unit, name, def_line) of the class (tuple)
    @param resolved_parents: each class's resolved parents, in declared order (dict)
    @param orders: the orders already worked out, shared across one run (dict)
    @return: the classes above it, the first looked up first (list)
    """
    order = _linearised(row_key, resolved_parents, orders, set())
    if order is None:
        return _ancestors_of(row_key, resolved_parents)
    return order[1:]


def _members_of(row: dict) -> set:
    """Every member name a class declares: its methods and its fields."""
    return ({method["name"] for method in row["methods"]}
            | {field["name"] for field in row["fields"]})


def _fill_dispositions(rows, by_key, resolved_parents, extras, index,
                       by_unit, known_uids, module_classes) -> None:
    """Fill each row's overrides, inherits, adds, declines and holds in place.

    All five are EMITTED rather than left to the page, because the page cannot
    compute them: whenever a base sits outside the scanned scope the page does
    not hold its member list, and a set difference taken against a list you do
    not have prints a confident wrong answer exactly there.

    An override is any member the class redefines, a field as much as a
    method: reassigning a field its base declares changes what the class
    holds, and leaving it out would drop it from all four dispositions at once.

    A class whose base chain is CUT -- a base the run cannot resolve, on the
    class itself or on any resolved class above it -- carries NO `adds` key.
    Calling its members added would assert that no base declares them, and the
    unresolved base was never read; an empty list would claim the class adds
    nothing, so the list is absent rather than empty. Its other dispositions
    still state what the resolved part of the chain proves, and a class with no
    resolved base at all inherits and overrides nothing the scan can name.

    A class with NO bases at all adds every member it defines: no base declares
    any of them, so its `adds` is its own members, and empty only when it has none.
    """
    orders = {}  # each class's method order, worked out once per run
    for row in rows:
        row_key = (row["unit"], row["name"], row["def_line"])
        own = _members_of(row)
        own_methods = {method["name"] for method in row["methods"]}
        ancestors = _method_order(row_key, resolved_parents, orders)
        base_members = {}  # member name -> the first ancestor declaring it
        for ancestor_key in ancestors:
            for member in _members_of(by_key[ancestor_key]):
                base_members.setdefault(member, ancestor_key)

        overrides, declines = [], []
        for name in sorted(own & set(base_members)):
            ancestor_key = base_members[name]
            ancestor = by_key[ancestor_key]
            # the key naming the member says which kind the class redefines it
            # as, so a method entry and a field entry differ in that key alone
            kind = "method" if name in own_methods else "field"
            overrides.append({kind: name, "from": ancestor["name"],
                              "unit": ancestor["unit"]})
            own_extra = extras.get(row_key, {})
            ancestor_extra = extras.get(ancestor_key, {})
            if name in own_extra.get("refuses", ()):
                declines.append(name)
            elif name in own_extra.get("returns_empty", ()):
                # only "where the base COMPUTED": a base that itself refuses or
                # returns the same emptiness was never computing anything, so
                # matching it is agreement, not a refusal
                if (name not in ancestor_extra.get("refuses", ())
                        and name not in ancestor_extra.get("returns_empty", ())):
                    declines.append(name)
        row["overrides"] = overrides
        row["declines"] = declines
        row["inherits"] = sorted(set(base_members) - own)
        # cut when an unresolved base sits on the class or on any class above it
        chain_cut = bool(row["bases_unresolved"]) or any(
            by_key[ancestor_key]["bases_unresolved"] for ancestor_key in ancestors)
        if not chain_cut:
            row["adds"] = sorted(own - set(base_members))

        bindings = by_unit.get(row["unit"], {})
        holds = []
        for field in row["fields"]:
            if not field["type"]:
                continue
            held = _annotation_holds(field["type"], row["unit"], index,
                                     bindings, known_uids,
                                     module_classes.get(row["unit"], {}))
            if held is not None:
                holds.append(dict(field=field["name"], **held))
        row["holds"] = holds


# The admission rule for an INFERRED RECORD -- an object with a stable field set
# that no `class` statement declares. A read floor is part of the definition
# rather than a filter over it: a shape built often with nothing reading it is
# usually data written as a literal (a json-schema fragment, say), not an
# object passed and consumed.
RECORD_MIN_KEYS = 2          # one key is a lookup, not a record
RECORD_MIN_READS = 2         # nothing reads it -> data being written, not an object
RECORD_MIN_BUILDS = 2        # built in more than one place
RECORD_READ_WIDELY = 3       # or built once and read widely, the contract's other arm
RECORD_KEYS_FOR_A_READ = 2   # two shared keys is a signature; one is coincidence

#: The value kinds a literal field is SEEN AS. A computed value has no kind here
#: -- absent rather than inferred from whatever produced it.
_SEEN_AS_LITERALS = ((bool, "boolean"), (int, "number"), (float, "number"),
                     (str, "string"))


def _seen_as(value) -> str | None:
    """How a field's value at a construction site appears, or None if computed."""
    if isinstance(value, ast.Constant):
        if value.value is None:
            return "null"
        for kind, name in _SEEN_AS_LITERALS:
            if isinstance(value.value, kind):
                return name
        return None
    if isinstance(value, (ast.List, ast.Tuple, ast.Set)):
        return "list"
    if isinstance(value, ast.Dict):
        return "mapping"
    return None


def _literal_key_read(node) -> str | None:
    """The key a subscript or a `.get()` call names, when it is a plain string.

    A computed key is a key this pass cannot read, and a key it cannot read is
    one it must not guess at.
    """
    if isinstance(node, ast.Subscript):
        index = node.slice
        if isinstance(index, ast.Constant) and isinstance(index.value, str):
            return index.value
        return None
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == "get" and node.args):
        first = node.args[0]
        if isinstance(first, ast.Constant) and isinstance(first.value, str):
            return first.value
    return None


def _collect_record_facts(unit: str, tree, constructions: dict,
                          reads_by_function: dict) -> None:
    """Gather one file's dict-literal shapes and its per-function key reads.

    A CONSTRUCTION is a dict literal whose every key is a plain string, with at
    least the minimum number of keys; its shape is that sorted key set. A READ is
    a literal-keyed subscript or `.get()`, grouped by the FUNCTION holding it,
    because the contract counts distinct PLACES and a function is the place a
    record is actually handled in.
    """

    def visit(node, function_name):
        """Visit one node and its children, under the function enclosing them."""
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            function_name = f"{unit}::{node.name}:{node.lineno}"
        elif isinstance(node, ast.Dict):
            keys = [key.value for key in node.keys
                    if isinstance(key, ast.Constant)
                    and isinstance(key.value, str)]
            if len(keys) == len(node.keys) and len(keys) >= RECORD_MIN_KEYS:
                seen = {key.value: _seen_as(value)
                        for key, value in zip(node.keys, node.values)}
                constructions.setdefault(tuple(sorted(keys)), []).append(
                    {"unit": unit, "line": node.lineno, "seen_as": seen})
        key = _literal_key_read(node)
        if key is not None and function_name is not None:
            reads_by_function.setdefault(function_name, set()).add(key)
        for child in ast.iter_child_nodes(node):
            visit(child, function_name)

    visit(tree, None)


def _read_counts(shapes, reads_by_function: dict) -> dict:
    """How many distinct functions read at least two keys of each shape.

    Without type inference nothing here can prove that `row["name"]` reads a
    particular shape, and a common key belongs to many shapes -- so a function
    counts for a shape only when it reads at least two DISTINCT keys of it. The
    number is therefore an UPPER bound per shape, and the artifact says so.
    """
    counts = dict.fromkeys(shapes, 0)
    for keys_read in reads_by_function.values():
        for shape in shapes:
            if len(keys_read.intersection(shape)) >= RECORD_KEYS_FOR_A_READ:
                counts[shape] += 1
    return counts


def _admit_records(constructions: dict, reads_by_function: dict) -> list:
    """The record rows the admission rule allows.

    Two arms, both the contract's: a shape built in more than one place, or one
    built once and read widely. Both stand on the read floor, because a shape
    nothing reads twice is data being written rather than an object being passed.
    """
    counts = _read_counts(list(constructions), reads_by_function)
    rows = []
    for shape, sites in constructions.items():
        built, read_at = len(sites), counts.get(shape, 0)
        if read_at < RECORD_MIN_READS:
            continue
        if not (built >= RECORD_MIN_BUILDS or read_at >= RECORD_READ_WIDELY):
            continue
        sites = sorted(sites, key=lambda site: (site["unit"], site["line"]))
        evidence = sites[0]
        fields = []
        for name in shape:
            kinds = {site["seen_as"].get(name) for site in sites}
            kinds.discard(None)
            fields.append({"name": name,
                           # one kind across every site, or none claimed at all
                           "seen_as": kinds.pop() if len(kinds) == 1 else None,
                           "line": evidence["line"]})
        rows.append({"unit": evidence["unit"],
                     "name": "{" + ", ".join(shape) + "}",
                     "kind": "record", "declared": False,
                     # def_line mirrors evidence_line so a record sorts and
                     # joins on the same key a class does
                     "def_line": evidence["line"],
                     "evidence_line": evidence["line"],
                     "fields": fields,
                     "constructed_at": [{"unit": site["unit"],
                                         "line": site["line"]}
                                        for site in sites],
                     "built": built, "read_at": read_at})
    return rows


def _packages_block(class_rows: list, related_units: set) -> list:
    """One row per package whose relations this lane MEASURED, with its counts.

    A package whose relations were measured gets a row even when its classes
    have no relations at all, because a MEASURED ZERO IS PRESENT: counting rows
    on a page cannot tell a package with no inheritance from a package nobody
    read, and those are different facts. A package whose relations were never
    measured -- one the lane never read, or read for members only -- gets no row.
    """
    packages = {}
    for unit in sorted(related_units):
        name = unit.split("/")[0] if "/" in unit else "."
        packages.setdefault(name, {"name": name, "inheritance": 0,
                                   "composition": 0})
    for row in class_rows:
        name = row["unit"].split("/")[0] if "/" in row["unit"] else "."
        if name not in packages:
            continue
        packages[name]["inheritance"] += len(row["bases_resolved"])
        packages[name]["composition"] += len(row["holds"])
    return [packages[name] for name in sorted(packages)]


def build_object_schema_artifact(repo, manifest: list, cfg, *,
                                 generated_at: str | None = None,
                                 cache=None) -> dict:
    """Build results/object_schema.json for one scan.

    Walks the manifest once. Every file's language is counted as present, and a
    language this pass can shape has its classes read; a file whose parse is
    refused is counted as blind BY CLASS rather than dropped in silence. Rows
    come back sorted by (unit, def_line), the total key the page joins on.

    `generated_at` is the scan's one shared stamp, the same convention the
    symbol artifact follows, so one run's files join on their stamp. `cache` is
    the scan's shared FileCache; omitted, this call makes its own.
    """
    repo = Path(repo)
    cache = cache if cache is not None else symbols.FileCache(repo)
    languages_present = Counter()
    blind = Counter()
    rows = []
    # per unit, the `from X import Name` bindings its own file declares -- the
    # second pass resolves a base name through these
    bindings_by_unit = {}
    # per class, the method bodies' verdicts the relation pass needs and the
    # artifact must not carry
    extras = {}
    # the dict-literal shapes and the per-function key reads the record rows
    # are admitted from, and the units this lane actually read
    constructions = {}
    reads_by_function = {}
    # the units whose relations this pass measures, which are Python's alone
    related_units = set()
    # the JS family's rows, kept apart so the relation pass never touches them
    js_rows = []
    # per unit, the module-level class names a same-file base may bind to, each
    # with the lines it is declared on
    module_classes = {}
    # the units that bind the name `object` themselves, where a base written
    # `object` names what the file bound rather than the root every class has
    object_rebound = set()
    known_uids = {entry["path"] for entry in manifest}
    for entry in manifest:
        unit = entry["path"]
        extension = Path(unit).suffix.lower()
        lang = cache.lang_of(unit, extension)
        if lang is None:
            continue  # a file with no grammar of ours is not a language count
        languages_present[lang] += 1
        if lang not in SHAPED_LANGS:
            continue
        if lang == "js":
            try:
                # both blanked views come from the scan's shared cache, so
                # the file is not blanked again here
                unit_rows, left_out = jsobjects.object_rows(
                    unit, cache.blanked_for_ext(unit, extension),
                    cache.blanked_comments_only(unit, extension))
                js_rows.extend(unit_rows)
                blind.update(left_out)
            except Exception as refusal:
                # the same broad catch as Python's below, counted by class
                blind[f"js_{type(refusal).__name__}"] += 1
            continue
        try:
            text = cache.raw(unit)
            # parsed ONCE here and handed to both collectors: the class walk and
            # the record walk read the same tree rather than each building one
            tree = ast.parse(text)
            for row, extra in _class_entries_from_tree(unit, tree):
                rows.append(row)
                extras[(row["unit"], row["name"], row["def_line"])] = extra
            _collect_record_facts(unit, tree, constructions, reads_by_function)
            # the names a base may bind to within this same file: module-level
            # classes only, for the reason _resolve_one_base states, each name
            # with the lines it is declared on
            module_classes[unit] = {}
            for node in tree.body:
                if isinstance(node, ast.ClassDef):
                    module_classes[unit].setdefault(node.name, set()).add(node.lineno)
            if _binds_at_module_level(tree, "object"):
                object_rebound.add(unit)
            # REUSED, not reimplemented: the call-graph pass already reads a
            # file's import bindings into exactly the shape its resolver
            # expects, and its own docstring says the shape exists for that
            # reuse. Hand-rolling the grammar here would risk a base resolving
            # to one unit while a call edge from the same import resolved to
            # another -- one repository fact answered two ways.
            # min_name_len belongs to edges.py and is passed, never duplicated
            # here: that module is the single source of the name-length rule.
            bindings_by_unit[unit] = pycalls.extract_py_file_facts(
                text, edges.MIN_CALL_NAME_LEN).import_bindings
            # LAST, and that ORDER is the point: a unit counts as read only
            # once every step that reads it has succeeded. Marked earlier, a
            # failure in any later step would leave the unit counted as BOTH
            # read and blind -- one file in two mutually exclusive states.
            related_units.add(unit)
        except Exception as refusal:
            # The same broad catch the symbol and call-graph passes take over
            # this corpus, for the same reason: one file the parser refuses must
            # never abort a whole-repo scan.
            #
            # COUNTED BY EXCEPTION CLASS, and that is not decoration. A broad
            # catch can swallow a TypeError from a wrong call in this very
            # function and report it as a file the parser refused -- a defect
            # in the caller wearing the costume of hostile input. The
            # class name in the counter is what makes that visible in the
            # coverage cell instead of hiding inside one generic bucket.
            blind[f"py_{type(refusal).__name__}"] += 1
    rows.sort(key=lambda row: (row["unit"], row["def_line"], row["name"]))
    # relations are resolved over the DECLARED classes only: a record declares no
    # bases, so it has none to resolve and none are emitted for it
    _resolve_relations(rows, bindings_by_unit, known_uids, extras,
                       module_classes, object_rebound)
    packages = _packages_block(rows, related_units)
    # records and the JS family's rows join after the relation pass, so neither
    # carries a relation key: a record has none, and the JS family's are not
    # measured
    rows = sorted(rows + _admit_records(constructions, reads_by_function)
                  + js_rows,
                  key=lambda row: (row["unit"], row["def_line"], row["name"]))
    shaped = sorted(lang for lang in languages_present if lang in SHAPED_LANGS)
    related = sorted(lang for lang in languages_present
                     if lang in RELATED_LANGS)
    return {"generated": generated_at,
            "engine": f"ambitgraph {__version__}",
            "objects": rows,
            "packages": packages,
            # THE RULE TRAVELS WITH THE DATA. A threshold applied silently is
            # data a reader cannot know was withheld, and a number whose error
            # direction is known but unstated is worse than no number.
            "record_admission": {
                "rule": (f"a dict literal whose every key is a plain string, "
                         f"with at least {RECORD_MIN_KEYS} "
                         f"{count_word(RECORD_MIN_KEYS, 'key', 'keys')}, admitted when "
                         f"read_at >= {RECORD_MIN_READS} and (built >= "
                         f"{RECORD_MIN_BUILDS} or read_at >= "
                         f"{RECORD_READ_WIDELY})"),
                "built": "the number of places that construct the shape",
                "read_at": (f"the number of distinct functions that read at "
                            f"least {RECORD_KEYS_FOR_A_READ} distinct "
                            f"{count_word(RECORD_KEYS_FOR_A_READ, 'key', 'keys')} of "
                            f"the shape. An UPPER BOUND per shape: without type "
                            f"inference, two shapes overlapping in that many "
                            f"keys can each collect the other's readers"),
                "declared": ("false on every row here -- these shapes are "
                             "inferred from how the code builds and reads them, "
                             "never from a declaration the code makes"),
                # the rule's numbers as numbers, so a reader can restate the
                # rule in its own words without parsing the text above
                "thresholds": {"min_keys": RECORD_MIN_KEYS,
                               "min_reads": RECORD_MIN_READS,
                               "min_builds": RECORD_MIN_BUILDS,
                               "read_widely": RECORD_READ_WIDELY,
                               "keys_for_a_read": RECORD_KEYS_FOR_A_READ}},
            # The relation rules a reader of the DATA needs, for the same reason
            # the record rule travels with it: a semantics nobody states is a
            # semantics every reader guesses at differently.
            "relation_semantics": {
                "holds": ("one edge per field, for the FIRST name in the "
                          "annotation that resolves to a class this run "
                          "declared, in source order -- so a union naming two "
                          "known classes emits ONE edge, not two"),
                "bases_resolved": ("a base resolves through the file's own "
                                   "imports, or to a MODULE-LEVEL class in the "
                                   "same file. A class declared inside a "
                                   "function is never a base target, since no "
                                   "other module could import it; such a base "
                                   "is named unresolved rather than bound to "
                                   "the local twin"),
                "many": ("true when a container is subscripted anywhere in the "
                         "annotation, so `list[X]` holds many and `X | None` "
                         "holds one"),
                "overrides": ("one entry per member the class redefines, keyed "
                              "`method` or `field` by what the class defines "
                              "it as. `from` is the first resolved base that "
                              "declares the member in Python's own method "
                              "order (C3); where the hierarchy has no such "
                              "order, the nearest resolved base by "
                              "declaration")},
            "coverage": {"languages_present": dict(sorted(
                             languages_present.items())),
                         "languages_shaped": shaped,
                         "languages_related": related,
                         "blind": dict(sorted(blind.items()))}}
