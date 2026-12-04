"""No regular expression in the shipped packages carries an unnamed chain of three overlapping unbounded repeats.

A chain of k unbounded repeats that can each match the same character, with nothing between them that must consume
input, lets the regular-expression engine split one run of that character among them in about n**k ways before a
search gives up, so a failed search over a run of n such characters costs time growing like n**k. These tests read
every pattern the shipped packages build -- written as a literal, held by a module-level name, or assembled from
module-level strings, and every delimiter opener a language table declares -- with Python's own pattern parser,
measure the longest such chain in each, and fail on any chain of three or more not named in NAMED_CHAINS and on any
name there whose pattern carries none. They also fail on any pattern site this reader cannot evaluate that is not
named in NAMED_UNREADABLE, so every pattern the reader cannot see is one a person has read.

What the reader does not see: a pattern built from a function's local variables or a function's return value, a
pattern compiled through any name other than the re module's own, and the characters inside re.escape of a value only
known at run time, which it reads as one letter.
"""
import ast
import itertools
import pathlib
import re
import tomllib
from re import _constants as constants
from re import _parser

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]   # the repository root: this file's folder's parent
# the top-level packages pyproject distributes: each listed package's first dotted component
SHIPPED_PACKAGES = tuple(sorted({
    name.split(".")[0]
    for name in tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["setuptools"]["packages"]}))
RE_FUNCTIONS = {"compile", "search", "match", "fullmatch", "sub", "subn", "findall", "finditer", "split"}
# Where each re function takes its flags positionally, as an argument index: 1 for compile, 3 for split, 4 for sub and
# subn, and 2 for every other function, which call_flags supplies when a function is not listed here.
FLAGS_POSITION = {"compile": 1, "split": 3, "sub": 4, "subn": 4}
PROBE = [*range(128), 0x00E9, 0x00A0, 0x4E2D]   # ASCII, an accented letter, a no-break space, an ideograph
VARIANT_CAP = 64                                  # alternation choices spread per sequence before giving up
REPEATS = (constants.MAX_REPEAT, constants.MIN_REPEAT, constants.POSSESSIVE_REPEAT)
NEWLINE = 10                                      # the one character "." skips unless DOTALL is set
# Each character category the pattern parser writes, as a pattern that tests one character for that category.
CATEGORY_TEST = {constants.CATEGORY_DIGIT: r"\d", constants.CATEGORY_NOT_DIGIT: r"\D",
                 constants.CATEGORY_SPACE: r"\s", constants.CATEGORY_NOT_SPACE: r"\S",
                 constants.CATEGORY_WORD: r"\w", constants.CATEGORY_NOT_WORD: r"\W",
                 constants.CATEGORY_LINEBREAK: r"\n", constants.CATEGORY_NOT_LINEBREAK: r"[^\n]"}
ESCAPED_STAND_IN = "q"   # what re.escape of a value known only at run time is read as

# Every pattern site whose longest overlapping chain is three or more, by file and owning name, with why it stands.
NAMED_CHAINS = {
    "ambitgraph/action_items.py:_ITEM":
        "the chain cannot fail after it, so a run costs quadratic time; it reads the one page file its module keeps",
    "ambitgraph/action_items.py:_UPDATED":
        "the chain cannot fail after it, so a run costs quadratic time; it reads the one page file its module keeps",
    "ambitgraph/action_items.py:_DONE_ITEM":
        "the chain cannot fail after it, so a run costs quadratic time; it reads the one page file its module keeps",
    "ambitgraph/docs_discovery.py:_HEADING_RE":
        "the chain cannot fail after it, so a run costs quadratic time; it reads declared documentation files, "
        "each at most 400,000 bytes",
}

# Every pattern site this reader cannot evaluate, by file and owning name, with what the pattern is.
NAMED_UNREADABLE = {
    "ambitgraph/_delimited.py:Delimited.__init__":
        "compiles a delimiter's own opener to count its groups; every opener is read at its Delimited construction",
    "ambitgraph/_delimited.py:Delimited.__init__#2":
        "compiles a delimiter's own opener to count its groups; every opener is read at its Delimited construction",
    "ambitgraph/symbols.py:_compile_delimited":
        "compiles each language table's delimiter openers; every opener is read at its Delimited construction",
    "ambitgraph/symbols.py:glob_match":
        "a pattern translated from a configured glob, whose translation writes no adjacent repeats",
    "ambitgraph/symbols.py:_tag_self_closes":
        "an opening-tag pattern for one fixed tag name, followed by one lazy run up to the tag's close",
    "ambitgraph/symbols.py:_tag_present":
        "an opening-tag pattern for one fixed tag name, with no repeat after the name",
    "ambitgraph/symbols.py:_count_tag_opens":
        "an opening-tag pattern for one fixed tag name, with no repeat after the name",
    "ambitgraph/symbols.py:_xml_block_body_spans":
        "an element pattern for one fixed tag name, whose one lazy body run is bounded by a literal close tag",
}


class Unreadable(Exception):
    """A pattern expression built from something other than strings this reader can evaluate."""


def resolve_text(node, names):
    """Evaluate a pattern expression built only from strings and module-level names.

    Logic: a literal is itself; a name is its module-level value; `+` joins two strings; an f-string joins its parts;
    a separator's join of a tuple of strings joins them; re.escape of a string is that string escaped, and of a value
    known only at run time a one-letter stand-in, since escaped text matches only itself.

    @param node: the expression's syntax node (ast.AST)
    @param names: module-level names already evaluated, each to a string or a tuple of strings (dict)
    @return: the evaluated value (str, bytes, or tuple of str)
    @raises Unreadable: when any part is of another form
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes)):
        return node.value
    if isinstance(node, ast.Name) and node.id in names:
        return names[node.id]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        # the two sides of the "+", each evaluated
        left, right = resolve_text(node.left, names), resolve_text(node.right, names)
        if type(left) is not type(right) or isinstance(left, tuple):
            raise Unreadable("a sum of unlike parts")
        return left + right
    if isinstance(node, ast.JoinedStr):
        # each part of the f-string evaluated, in order, then joined
        return "".join(resolve_fstring_part(part, names) for part in node.values)
    if isinstance(node, (ast.Tuple, ast.List)):
        # each element of the sequence evaluated, in order
        items = tuple(resolve_text(item, names) for item in node.elts)
        # a sequence is readable only when every element is a string
        if not all(isinstance(item, str) for item in items):
            raise Unreadable("a sequence holding a non-string")
        return items
    if isinstance(node, ast.Call) and not node.keywords and len(node.args) == 1:
        function = node.func
        # re.escape(<argument>): the argument escaped, or the stand-in when it is only known at run time
        if (isinstance(function, ast.Attribute) and function.attr == "escape"
                and isinstance(function.value, ast.Name) and function.value.id == "re"):
            try:
                value = resolve_text(node.args[0], names)
            except Unreadable:
                return ESCAPED_STAND_IN
            # a string escaped as re.escape writes it; a bytes or tuple value is read as the stand-in
            return re.escape(value) if isinstance(value, str) else ESCAPED_STAND_IN
        # "<separator>".join(<tuple of strings>)
        if (isinstance(function, ast.Attribute) and function.attr == "join"
                and isinstance(function.value, ast.Constant) and isinstance(function.value.value, str)):
            items = resolve_text(node.args[0], names)
            if not isinstance(items, tuple):
                raise Unreadable("a join of a non-sequence")
            return function.value.value.join(items)
    raise Unreadable(type(node).__name__)


def resolve_fstring_part(part, names):
    """Evaluate one part of an f-string: literal text, or a plain replacement field holding a string.

    @param part: the part's syntax node (ast.AST)
    @param names: module-level names already evaluated (dict)
    @return: the part's text (str)
    @raises Unreadable: when the field carries a conversion or a format spec, or its value is not a string
    """
    if isinstance(part, ast.Constant):
        return part.value
    # a replacement field with no !s, !r or !a conversion, which the tree writes as -1, and no format spec
    if isinstance(part, ast.FormattedValue) and part.conversion == -1 and part.format_spec is None:
        value = resolve_text(part.value, names)
        if isinstance(value, str):
            return value
    raise Unreadable("an f-string field of another form")


def module_names(tree):
    """Evaluate every module-level assignment whose value is built only from strings and earlier such names.

    @param tree: the module's syntax tree (ast.Module)
    @return: each such name and its value (dict)
    """
    names = {}
    for statement in tree.body:
        if isinstance(statement, ast.Assign):
            # a plain assignment: its targets and its value
            targets, value = statement.targets, statement.value
        elif isinstance(statement, ast.AnnAssign) and statement.value is not None:
            # an annotated assignment that carries a value: its one target and its value
            targets, value = [statement.target], statement.value
        else:
            continue
        try:
            resolved = resolve_text(value, names)
        except Unreadable:
            continue
        for target in targets:
            if isinstance(target, ast.Name):
                names[target.id] = resolved
    return names


def site_owners(tree):
    """Name the owner of every call in a module: the module-level name a call is assigned to, else its enclosing
    definitions.

    @param tree: the module's syntax tree (ast.Module)
    @return: the owner of each call, keyed by the call node's id (dict of int to str)
    """
    owners = {}

    def walk(node, scope):
        """Record owners below one node.

        @param node: the node to walk (ast.AST)
        @param scope: the names of the definitions enclosing it, outermost first (tuple of str)
        """
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            # a definition adds its own name to the scope of everything inside it
            scope = scope + (node.name,)
        # a module-level `NAME = <call>`: the call is owned by NAME
        if (not scope and isinstance(node, ast.Assign) and isinstance(node.value, ast.Call)
                and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)):
            owners[id(node.value)] = node.targets[0].id
        if isinstance(node, ast.Call) and id(node) not in owners:
            # the dotted names of the enclosing definitions, or "<module>" at the top level
            owners[id(node)] = ".".join(scope) or "<module>"
        for child in ast.iter_child_nodes(node):
            walk(child, scope)

    walk(tree, ())
    return owners


def flags_value(node):
    """Evaluate a flags argument written as re.<FLAG> names joined by "|", or an integer.

    @param node: the argument's syntax node, or None when no flags are passed (ast.AST or None)
    @return: the flags (int)
    @raises Unreadable: when the expression is of another form
    """
    if node is None:
        return 0
    # re.<FLAG>: that flag's value, read from the re module itself
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "re":
        return int(getattr(re, node.attr))
    # <flags> | <flags>: both sides' flags combined
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return flags_value(node.left) | flags_value(node.right)
    if isinstance(node, ast.Constant) and isinstance(node.value, int):
        return node.value
    raise Unreadable("flags of another form")


def is_re_call(function):
    """Say whether a call's function is re.<one of RE_FUNCTIONS>.

    @param function: the call's function node (ast.AST)
    @return: True for a call of the re module's pattern functions (bool)
    """
    return (isinstance(function, ast.Attribute) and isinstance(function.value, ast.Name)
            and function.value.id == "re" and function.attr in RE_FUNCTIONS)


def is_delimiter(function):
    """Say whether a call's function is the Delimited constructor, whose first argument is a pattern.

    @param function: the call's function node (ast.AST)
    @return: True for a call of Delimited (bool)
    """
    return isinstance(function, ast.Name) and function.id == "Delimited"


def call_flags(call):
    """Evaluate the flags a pattern call passes: none for a delimiter, else the keyword or the positional argument.

    @param call: the call's syntax node (ast.Call)
    @return: the flags (int)
    @raises Unreadable: when the flags expression is of another form
    """
    if is_delimiter(call.func):
        return 0
    position = FLAGS_POSITION.get(call.func.attr, 2)   # the argument index this function takes its flags at
    # the value of a flags= keyword, or None when the call passes none
    keyword = next((keyword.value for keyword in call.keywords if keyword.arg == "flags"), None)
    if keyword is not None:
        return flags_value(keyword)
    # the positional flags when the call passes that many arguments, else no flags
    return flags_value(call.args[position] if len(call.args) > position else None)


def pattern_sites(path, relative):
    """Find every re call and every Delimited construction in one source file, with its pattern where readable.

    Logic: a site's key is the file and its owner; a second site with the same owner, in source order, takes "#2".

    @param path: the source file (pathlib.Path)
    @param relative: the file's path inside the repository, as written in keys (str)
    @return: the readable sites as (key, pattern, flags) and the keys of the unreadable ones (tuple of two lists)
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = module_names(tree)
    owners = site_owners(tree)
    # every call to re.<function>(pattern, ...) or Delimited(opener, ...), in source order
    calls = sorted((node for node in ast.walk(tree) if isinstance(node, ast.Call) and node.args
                    and (is_re_call(node.func) or is_delimiter(node.func))),
                   key=lambda node: (node.lineno, node.col_offset))
    # the readable sites as (key, pattern, flags), and the keys of the unreadable ones
    readable, unreadable = [], []
    seen = {}   # how many sites each owner key has had so far
    for call in calls:
        # the file and the call's owner, as NAMED_CHAINS and NAMED_UNREADABLE write their keys
        owner_key = f"{relative}:{owners[id(call)]}"
        seen[owner_key] = seen.get(owner_key, 0) + 1   # count this site against its owner
        # the owner alone for its first site, then "#2", "#3" for the next ones
        key = owner_key if seen[owner_key] == 1 else f"{owner_key}#{seen[owner_key]}"
        try:
            pattern = resolve_text(call.args[0], names)   # the pattern is the call's first argument
            flags = call_flags(call)
        except Unreadable:
            unreadable.append(key)
            continue
        if isinstance(pattern, tuple):
            unreadable.append(key)
        else:
            readable.append((key, pattern, flags))
    return readable, unreadable


def matches_code(opcode, argument, code, flags):
    """Say whether one single-character item of a parsed pattern matches one character.

    @param opcode: the item's opcode (re._constants opcode)
    @param argument: the item's argument (object)
    @param code: the character's code point (int)
    @param flags: the pattern's flags (int)
    @return: True when the item matches that character (bool)
    """
    character = chr(code)
    # the code point itself, and under IGNORECASE its lower- and upper-case forms too
    folded = {code, ord(character.lower()), ord(character.upper())} if flags & re.IGNORECASE else {code}
    if opcode == constants.LITERAL:
        return argument in folded
    if opcode == constants.NOT_LITERAL:
        return argument not in folded
    if opcode == constants.ANY:
        # "." matches everything but a newline, and a newline too under DOTALL
        return code != NEWLINE or bool(flags & re.DOTALL)
    if opcode == constants.CATEGORY:
        # the category's own test pattern, run on the one character
        return re.fullmatch(CATEGORY_TEST[argument], character) is not None
    if opcode == constants.IN:
        # whether the set is negated: its first member's opcode is the NEGATE marker
        negate = bool(argument) and argument[0][0] == constants.NEGATE
        # the set's members, after that marker when it is there
        members = argument[1:] if negate else argument
        # any member of the set matches: a range by its bounds, any other member by this same test
        hit = any(matches_code(member_opcode, member_argument, code, flags) if member_opcode != constants.RANGE
                  else any(member_argument[0] <= each <= member_argument[1] for each in folded)
                  for member_opcode, member_argument in members)
        return hit != negate   # a negated set matches exactly the characters none of its members match
    return False


def characters_of(items, flags):
    """Collect the probe characters any part of a parsed sub-pattern can consume.

    @param items: the sub-pattern's (opcode, argument) list (list of tuple)
    @param flags: the pattern's flags (int)
    @return: the probe code points the sub-pattern can consume somewhere (frozenset of int)
    """
    found = set()
    # each parsed item: its opcode and its argument
    for opcode, argument in items:
        if opcode in (constants.LITERAL, constants.NOT_LITERAL, constants.ANY, constants.IN, constants.CATEGORY):
            # every probe character this one item matches
            found.update(code for code in PROBE if matches_code(opcode, argument, code, flags))
        elif opcode in REPEATS:
            # a repeat's argument is its least count, its most count and its body; it consumes what its body does
            _low, _high, body = argument
            found |= characters_of(body, flags)
        elif opcode == constants.SUBPATTERN:
            # a group's argument is its number, the flags it adds, the flags it removes and its body
            _group, _added_flags, _removed_flags, body = argument
            found |= characters_of(body, flags)
        elif opcode == constants.ATOMIC_GROUP:
            found |= characters_of(argument, flags)   # an atomic group's argument is its body
        elif opcode == constants.BRANCH:
            # an alternation's argument is an unused slot and its branches; it consumes what any branch does
            _unused, branches = argument
            for branch in branches:
                found |= characters_of(branch, flags)
    return frozenset(found)


def nullable(items):
    """Say whether a parsed sub-pattern can match the empty string.

    @param items: the sub-pattern's (opcode, argument) list (list of tuple)
    @return: True when every part can match nothing (bool)
    """
    # each parsed item: its opcode and its argument
    for opcode, argument in items:
        if opcode in (constants.AT, constants.ASSERT, constants.ASSERT_NOT, constants.GROUPREF):
            continue
        if opcode in REPEATS:
            # a repeat matches nothing when it may run zero times or its body matches nothing
            low, _high, body = argument
            if low == 0 or nullable(body):
                continue
            return False
        if opcode == constants.SUBPATTERN:
            # a group matches nothing when its body does; its argument ends with that body
            _group, _added_flags, _removed_flags, body = argument
            if nullable(body):
                continue
            return False
        if opcode == constants.ATOMIC_GROUP:
            if nullable(argument):
                continue
            return False
        if opcode == constants.BRANCH:
            # an alternation's branches, after its unused first slot
            _unused, branches = argument
            # an alternation matches nothing when any one branch does
            if any(nullable(branch) for branch in branches):
                continue
            return False
        return False   # any other item is taken to consume input
    return True


def flatten(items, flags, groups, counter, nested_out):
    """Spread the groups and optional groups of a parsed sequence into flat entry lists, one per alternation choice.

    @param items: the sequence's (opcode, argument) list (list of tuple)
    @param flags: the pattern's flags (int)
    @param groups: the ids of the optional groups the sequence sits inside (tuple of int)
    @param counter: a one-item list holding the next free optional-group id (list of int)
    @param nested_out: where an unbounded repeat whose iterations can split two ways is recorded (list of dict)
    @return: the alternative flat sequences, each a list of entry dicts, or None past VARIANT_CAP (list or None)
    """
    variants = [[]]   # one empty variant, extended item by item
    # each parsed item: its opcode and its argument
    for opcode, argument in items:
        choices = flatten_item(opcode, argument, flags, groups, counter, nested_out)
        if choices is None:
            return None
        # every way of following each variant so far with each choice for this item
        variants = [variant + choice for variant, choice in itertools.product(variants, choices)]
        if len(variants) > VARIANT_CAP:
            return None
    return variants


def flatten_item(opcode, argument, flags, groups, counter, nested_out):
    """Flatten one item of a parsed sequence into its alternative entry lists.

    Logic: a group spreads into its sequence; an alternation into one list per branch; an optional item into its
    body, marked with a fresh optional-group id; an unbounded greedy or lazy repeat into one entry that records the
    run it can absorb; anything else, a possessive repeat and an atomic group included, into one fixed entry.

    @param opcode: the item's opcode (re._constants opcode)
    @param argument: the item's argument (object)
    @param flags: the pattern's flags (int)
    @param groups: the ids of the optional groups the item sits inside (tuple of int)
    @param counter: a one-item list holding the next free optional-group id (list of int)
    @param nested_out: where an unbounded repeat whose iterations can split two ways is recorded (list of dict)
    @return: the item's alternative entry lists, or None past VARIANT_CAP (list or None)
    """
    if opcode == constants.SUBPATTERN:
        # a group spreads into its body's variants; its argument ends with that body
        _group, _added_flags, _removed_flags, body = argument
        return flatten(body, flags, groups, counter, nested_out)
    if opcode == constants.BRANCH:
        # an alternation's branches, after its unused first slot; every branch's variants become choices
        _unused, branches = argument
        choices = []
        for branch in branches:
            spread = flatten(branch, flags, groups, counter, nested_out)
            if spread is None:
                return None
            choices.extend(spread)
        return choices
    if opcode in (constants.MAX_REPEAT, constants.MIN_REPEAT):
        # a greedy or lazy repeat: its least count, its most count and its body
        low, high, body = argument
        if low == 0 and high == 1:
            # an optional item: its body's entries, marked with a fresh optional-group id
            counter[0] += 1
            return flatten(body, flags, groups + (counter[0],), counter, nested_out)
        if high == constants.MAXREPEAT:
            # the body's variants, read outside any optional group; none when they pass VARIANT_CAP
            spreads = flatten(body, flags, (), counter, nested_out) or []
            # record the repeat once when any variant's iterations can split two ways
            for spread in spreads:
                ambiguous = ambiguous_iteration(spread)
                if ambiguous:
                    nested_out.append({"characters": ambiguous})
                    break
            # one unbounded entry: what its body consumes, the run it can absorb, and whether it may match nothing
            return [[{"unbounded": True, "characters": characters_of(body, flags), "run": run_characters(spreads),
                      "nullable": low == 0 or nullable(body), "groups": groups}]]
        # one bounded repeat entry: what its body consumes and whether it may match nothing
        return [[{"unbounded": False, "characters": characters_of(body, flags),
                  "nullable": low == 0 or nullable(body), "groups": groups}]]
    zero_width = opcode in (constants.AT, constants.ASSERT, constants.ASSERT_NOT)   # an anchor or a lookaround
    # an assertion consumes nothing; any other single item consumes what its one item matches
    consumed = frozenset() if zero_width else characters_of([(opcode, argument)], flags)
    # one fixed entry for the item
    return [[{"unbounded": False, "characters": consumed, "nullable": zero_width or nullable([(opcode, argument)]),
              "groups": groups}]]


def run_characters(spreads):
    """Find the characters a repeat can absorb as an unbroken run of one character.

    Logic: a body of one character class absorbs a run of any of its characters; a body like `\\.[a-z]\\w*` absorbs
    none, since every iteration must open with a dot and then a letter.

    @param spreads: the flattened variants of the repeat's body (list of list of dict)
    @return: per variant, the characters every part that must consume input can consume, joined over the variants;
             a variant whose parts may all match nothing contributes everything it can consume (frozenset of int)
    """
    found = frozenset()
    for body in spreads:
        # what each part that must consume input can consume
        required = [entry["characters"] for entry in body if not entry["nullable"]]
        if required:
            # the characters every such part shares
            found |= frozenset.intersection(*required)
        else:
            # every character any part can consume
            found |= frozenset().union(*(entry["characters"] for entry in body))
    return found


def ambiguous_iteration(body):
    """Find the characters at which a repeated body can either continue one iteration or start the next.

    @param body: one flattened variant of an unbounded repeat's body (list of dict)
    @return: the characters an unbounded repeat inside the body shares with what can open an iteration, empty when
             iterations cannot be split two ways (frozenset of int)
    """
    opening = frozenset()
    # what an iteration can open with: each entry's characters, up to and including the first that must consume input
    for entry in body:
        opening |= entry["characters"]
        if not entry["nullable"]:
            break
    # what each unbounded repeat inside the body shares with the opening characters, joined
    return frozenset().union(*(entry["characters"] & opening for entry in body if entry["unbounded"]))


def skippable(entry, first, last):
    """Say whether an entry between two repeats can be passed over without consuming input.

    @param entry: the entry between them (dict)
    @param first: the earlier repeat (dict)
    @param last: the later repeat (dict)
    @return: True when the entry may match nothing, or lies in an optional group that holds neither repeat (bool)
    """
    # an optional group holding the entry but neither repeat can be skipped as a whole
    outside_both = any(group not in first["groups"] and group not in last["groups"] for group in entry["groups"])
    return entry["nullable"] or outside_both


def longest_chain(entries):
    """Find the longest run of unbounded repeats, each next to the one before, sharing at least one character.

    @param entries: one flattened sequence (list of dict)
    @return: the chain's length, 0 when there is none (int)
    """
    best = 0
    # the positions of the unbounded repeats in the sequence
    repeats = [index for index, entry in enumerate(entries) if entry["unbounded"]]
    for start in repeats:
        # a chain of one: the characters its run absorbs, its length, and the position of its last repeat
        shared, length, current = entries[start]["run"], 1, start
        for following in repeats:
            if following <= current:
                continue
            # the entries strictly between the chain's last repeat and this one
            between = entries[current + 1:following]
            # every entry between them can be passed over without consuming input
            passable = all(skippable(entry, entries[current], entries[following]) for entry in between)
            # the characters this repeat's run shares with every run already in the chain
            overlap = shared & entries[following]["run"]
            if overlap and passable:
                # the chain grows by this repeat, and its shared characters narrow to the overlap
                shared, length, current = overlap, length + 1, following
            elif not passable:
                break   # an entry that must consume input ends the chain
        if length >= 2:
            best = max(best, length)
    return best


def analyse(pattern, flags):
    """Read one pattern's tree and measure its longest overlapping-repeat chain.

    @param pattern: the pattern source (str or bytes)
    @param flags: the pattern's flags (int)
    @return: the chain's length and whether a repeat's iterations can split two ways, or None for the length past
             VARIANT_CAP (tuple of int or None, bool)
    """
    parsed = _parser.parse(pattern, flags)   # Python's own parse of the pattern into (opcode, argument) items
    nested = []   # filled by flatten with every repeat whose iterations can split two ways
    # the parsed sequence spread at the top level: no enclosing optional groups, optional-group ids from 0
    variants = flatten(list(parsed), parsed.state.flags, (), [0], nested)
    if variants is None:
        return None, bool(nested)
    # the longest chain over every alternation variant
    return max((longest_chain(variant) for variant in variants), default=0), bool(nested)


def census(root, packages):
    """Read every pattern site in the given packages and collect the chains of three or more and the unreadable sites.

    @param root: the folder holding the packages (pathlib.Path)
    @param packages: the package folder names under that folder (tuple of str)
    @return: the keys of the sites with a chain of three or more, and the keys of the unreadable sites, each sorted;
             a pattern too branchy to spread is counted as unreadable (tuple of two lists of str)
    """
    # the keys of the sites with a chain of three or more, and of the sites this reader cannot evaluate
    chained, unreadable = [], []
    for package in packages:
        # every Python source under the package, in path order
        for path in sorted((root / package).rglob("*.py")):
            # the file's path inside the repository, with forward slashes
            relative = path.relative_to(root).as_posix()
            # the file's readable sites and the keys of its unreadable ones
            readable, missing = pattern_sites(path, relative)
            unreadable.extend(missing)
            # each readable site's key, pattern source and flags
            for key, pattern, flags in readable:
                # the pattern's longest chain; whether its iterations split two ways is not judged here
                degree, _nested = analyse(pattern, flags)
                if degree is None:
                    unreadable.append(key)
                elif degree >= 3:
                    chained.append(key)
    return sorted(chained), sorted(unreadable)


def describe_difference(found, named):
    """Say which keys a census found that a named list lacks, and which named keys it does not find.

    @param found: the census's keys, one per site (list of str)
    @param named: the named list's keys (iterable of str)
    @return: one readable line per difference, empty when the two agree (list of str)
    """
    unnamed = sorted(set(found) - set(named))   # keys the census found that the list does not name
    stale = sorted(set(named) - set(found))     # keys the list names that the census did not find
    # one line per unnamed key, then one per named key not found
    return [f"not named: {key}" for key in unnamed] + [f"named but not found: {key}" for key in stale]


# Invented patterns with the reading this reader must give: (pattern, chain length, whether iterations split two ways).
CONTROLS = (
    # a field label, an optional type whose three stretches share spaces, then "= (": a chain of three
    (r"(?m)^[ \t]*(\#?[A-Za-z_$][\w$]*)(?:[ \t]*:[ \t]*[^=\n]+?)?[ \t]*=[ \t]*\(", 3, False),
    # the same binding part written as one alternative per shape: no chain
    (r"(?:[ \t]*:[^=\n]+|[ \t]*)=", 0, False),
    # spaces, a colon, spaces: the colon must be consumed between the two runs, so no chain
    (r"[ \t]*:[ \t]*(?:async[ \t]+)?\(", 0, False),
    # spaces, word characters that may be absent, spaces: the two space runs meet, a chain of two
    (r"\s*\w*\s*x", 2, False),
    # a group of spaces then word characters, repeated: an iteration's spaces can end the previous one
    (r"(\s*\w+)*$", 0, True),
    # a dotted tail: every iteration opens with a dot, so no run and no chain
    (r"(?:\.[a-z]\w*)*", 0, False),
    # a dotted identifier anchored at both ends: no chain
    (r"^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*\Z", 0, False),
    # spaces, repeated "space then word", spaces: the inner repeat absorbs no run of one character, a chain of two
    (r"\s*(?:\s\w)*\s*x", 2, False),
    # spaces, repeated pairs of spaces, spaces: all three absorb a run of spaces, a chain of three
    (r"\s*(?:\s\s)*\s*x", 3, False),
    # a possessive run of spaces, then two greedy runs: the possessive one never gives back, a chain of two
    (r"\s*+\s*\s*x", 2, False),
)


@pytest.mark.parametrize("pattern, degree, nested", CONTROLS)
def test_the_chain_reader_gives_each_invented_control_its_known_reading(pattern, degree, nested):
    """Each invented control reads as the chain length and nesting worked out for it by hand.

    @param pattern: the invented pattern's source (str)
    @param degree: its longest chain worked out by hand (int)
    @param nested: whether its repeat's iterations can split two ways, worked out by hand (bool)
    """
    assert analyse(pattern, 0) == (degree, nested)   # read with no flags


def test_a_planted_chain_of_three_is_found_as_a_literal_and_as_an_assembled_pattern(tmp_path):
    """A module holding the same chain once as a literal and once assembled from names yields both, and nothing else.

    @param tmp_path: a fresh folder the planted package is written into, given by pytest (pathlib.Path)
    """
    package = tmp_path / "planted"
    package.mkdir()
    # the planted module: a chain of three as a literal, another assembled from a module-level name, a pattern with
    # no chain, and one built inside a function from its parameter, whose escaped value is read as the stand-in
    (package / "module.py").write_text(
        "import re\n"
        "_SPACES = r'[ \\t]*'\n"
        "LITERAL = re.compile(r'\\s*\\w*\\s*\\w*\\s*x')\n"
        "ASSEMBLED = re.compile(_SPACES + r':' + _SPACES + r'[^=]+?' + _SPACES + r'=')\n"
        "LINEAR = re.compile(r'[ \\t]*:[^=]+=')\n"
        "def lookup(name):\n"
        "    return re.compile(re.escape(name) + r'\\s*\\(')\n",
        encoding="utf-8", newline="\n")
    # both chained sites, sorted by key, and no site the reader cannot evaluate
    assert census(tmp_path, ("planted",)) == (["planted/module.py:ASSEMBLED", "planted/module.py:LITERAL"], [])


def test_every_chain_of_three_in_the_shipped_packages_is_named_and_every_named_one_is_found():
    """The census of the shipped packages finds exactly the chains NAMED_CHAINS lists."""
    # the census's chained sites; its unreadable ones are the next test's
    chained, _unreadable = census(ROOT, SHIPPED_PACKAGES)
    difference = describe_difference(chained, NAMED_CHAINS)
    assert difference == [], "\n".join(difference)   # on a failure, one line per difference


def test_every_pattern_site_the_reader_cannot_evaluate_is_named_and_every_named_one_is_found():
    """The census of the shipped packages finds exactly the unreadable sites NAMED_UNREADABLE lists."""
    # the census's unreadable sites; its chained ones are the previous test's
    _chained, unreadable = census(ROOT, SHIPPED_PACKAGES)
    difference = describe_difference(unreadable, NAMED_UNREADABLE)
    assert difference == [], "\n".join(difference)   # on a failure, one line per difference
