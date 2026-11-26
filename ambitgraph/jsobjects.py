"""The members a TypeScript or JavaScript class, interface or object type declares.

THE SECRET THIS MODULE HIDES: the member grammar of the JS family -- where one
member ends and the next begins, which words before a name are modifiers, and
which text is a member's type. Python's members are read from its own syntax
tree; this family has no tree here, so its members are read off the same
blanked text the symbol plane reads, through the same ambient mask and the same
declaration patterns. A row therefore lands on the line its symbol row does, and
a declaration file or an ambient block yields nothing in either plane.

Three views of one file are read side by side, and every one keeps each
character's position, so an index means the same place in all three:
- the BLANKED view, the symbol plane's own, hides strings and comments; the
  declarations are found in it, exactly as the symbol plane finds them;
- the SCAN view is the blanked view with each string's two quote marks shown
  again and every line break inside a string turned to a space, so a string is
  one visible token and never ends a line; every boundary is decided in it;
- the CLEAN view hides comments only, so every text written down -- a type, a
  signature, a value -- reads as the source wrote it, strings and all. Line
  numbers are counted in it, since it keeps every line break.

WHAT A ROW CARRIES is what the language lets that kind declare: a class has the
bases it extends, the interfaces it implements, decorators and an abstract flag;
an interface has the bases it extends; an object type alias has the other
operands of its intersection as bases. An alias that is a union of literal
values, and an enum, are made of values, so their rows carry those values as
written and no member or base keys. A key a kind cannot express is absent. The
run-level relations are not read here.

WHAT IS COUNTED RATHER THAN MINTED, each by class, so the artifact says what it
left out: a member with no name of its own (an index, call or construct
signature); an alias that holds an object type inside a union or a generic
wrapper, or is a mapped type; a body whose brackets do not balance, which is
what a regular expression literal holding a brace does, since the blanked view
leaves those as they are.

Public surface: `object_rows`.
"""
import re
import string
from collections import Counter

from . import langs
from . import symbols

#: The words that may stand before a member's name without being its name.
MEMBER_MODIFIERS = frozenset({
    "public", "private", "protected", "static", "readonly", "abstract",
    "override", "declare", "accessor", "async", "get", "set"})

#: The modifiers that make a constructor parameter declare a field as well.
PARAMETER_PROPERTY_MODIFIERS = frozenset({
    "public", "private", "protected", "readonly", "override"})

#: The modifiers a signature keeps, because they say what kind of method it is.
ACCESSOR_WORDS = frozenset({"get", "set"})

#: The characters that open and close a string.
QUOTES = "'\"`"

#: A line ending in one of these leaves its type or expression unfinished. A
#: slash is not among them: a line ending in one ends a regular expression far
#: more often than it divides across a line break.
CONTINUES_AFTER = frozenset("|&=,:?(<[{.+-*%")

#: A line starting with one of these continues the type or expression above; a
#: `{` there opens the body of the method whose return type ended the line.
CONTINUES_BEFORE = frozenset("|&.?:=>,+-/%{")

#: The characters a decorator's dotted name is made of, read in either direction.
_DECORATOR_NAME_CHARS = frozenset(string.ascii_letters + string.digits + "_$.")

# a member name: a plain or private identifier, or a numeric key
_NAME = re.compile(r"#?[A-Za-z_$][\w$]*|\d[\w.]*")

# a dotted type name, the head of a type reference such as `React.FC`
_QUALIFIED = re.compile(r"[A-Za-z_$][\w$]*(?:\s*\.\s*[A-Za-z_$][\w$]*)*")

# the inside of `[key: string]`: a name followed by a colon is an index signature
_INDEX_SIGNATURE = re.compile(r"\s*[A-Za-z_$][\w$]*\s*:")

# the opening of a mapped type's body: `[K in Keys]`, after an optional readonly mark
_MAPPED_KEY = re.compile(r"\s*(?:[+-]?readonly\s+)?\[\s*[A-Za-z_$][\w$]*\s+in\b")

# a heritage keyword standing alone as a word
_HERITAGE_WORD = re.compile(r"\b(?:extends|implements)\b")

# one quote character, of any of the three kinds
_QUOTE = re.compile(r"['\"`]")

# a number literal: signed; decimal with a fraction or exponent, or starting at
# the point; hexadecimal, binary or octal; a big integer; `_` separators allowed.
# The fraction's digits are read only after its point, so a long digit run that is not a number is not split again
# between the integer part and the fraction.
_NUMBER = re.compile(
    r"-?(?:0[xXbBoO][\da-fA-F_]+n?|\d[\d_]*n"
    r"|(?:\d[\d_]*(?:\.\d*)?|\.\d[\d_]*)(?:[eE][+-]?\d+)?)")


def _string_close(clean: str, index: int, end: int) -> int:
    """The index of the quote that closes the string opening at `index`, or
    `end` when it never closes. A backslash escapes the character after it."""
    quote, position = clean[index], index + 1
    while position < end:
        if clean[position] == "\\":
            position += 2
            continue
        if clean[position] == quote:
            return position
        position += 1
    return end


def _scan_view(blanked: str, clean: str) -> str:
    """The blanked view with each string's quote marks shown and no line break
    inside a string.

    Logic: a quote the clean view shows where the blanked view hides one opens a
    string; a quote inside an already-found string is skipped, a quote the
    blanked view shows belongs to a regular expression and is left alone.
    @param blanked: the file with strings and comments blanked (str)
    @param clean: the file with comments blanked (str)
    @return: the scan view, the same length as both (str)
    """
    view, resume = list(blanked), 0
    for found in _QUOTE.finditer(clean):
        start = found.start()
        if start < resume or not blanked[start].isspace():
            continue
        closing = _string_close(clean, start, len(clean))
        view[start] = clean[start]
        if closing < len(clean):
            view[closing] = clean[closing]
        newline = clean.find("\n", start, closing)
        while newline != -1:
            view[newline] = " "
            newline = clean.find("\n", newline + 1, closing)
        resume = closing + 1
    return "".join(view)


def _line_of(clean: str, index: int) -> int:
    """The 1-based line an index falls on."""
    return clean.count("\n", 0, index) + 1


def _written(scan: str, clean: str, start: int, end: int) -> str:
    """The source between two indices as written: no comments, every run of
    whitespace outside a string one space, and every string exactly as is."""
    parts, index = [], start
    while index < end:
        quote = _QUOTE.search(scan, index, end)
        closing = scan.find(quote.group(), quote.start() + 1, end) \
            if quote else -1
        if closing == -1:
            break
        parts.append(re.sub(r"\s+", " ", clean[index:quote.start()]))
        parts.append(clean[quote.start():closing + 1])
        index = closing + 1
    parts.append(re.sub(r"\s+", " ", clean[index:end]))
    return "".join(parts).strip()


def _skip_blank(scan: str, index: int, end: int) -> int:
    """The first position at or after `index` that holds code, or `end`."""
    while index < end and scan[index].isspace():
        index += 1
    return index


def _skip_inline(scan: str, index: int, end: int) -> int:
    """The first position at or after `index` that is not a space or a tab."""
    while index < end and scan[index] in " \t":
        index += 1
    return index


def _last_code(scan: str, index: int, start: int) -> int:
    """The last position at or before `index`, and not before `start`, that
    holds code, or `start - 1` when there is none."""
    while index >= start and scan[index].isspace():
        index -= 1
    return index


def _is_arrow(scan: str, index: int) -> bool:
    """Whether the `=` at `index` is the first half of an arrow `=>`."""
    return scan[index] == "=" and scan[index + 1:index + 2] == ">"


def _closes_angle(scan: str, index: int) -> bool:
    """Whether the `>` at `index` closes a `<`, rather than ending an arrow."""
    return scan[index] == ">" and scan[index - 1:index] != "="


def _line_ends_member(scan: str, newline: int, start: int, end: int) -> bool:
    """Whether a line break at depth zero ends the text that began at `start`.

    Logic: the text continues when nothing has begun yet, when the line ends on
    an operator or an arrow (but not on `++` or `--`, which finish their
    operand), or when the next line opens with one; a string opening the next
    line is a new member's quoted name.
    @param newline: the index of the line break (int)
    @param start: where the text being scanned began (int)
    @param end: where the enclosing body ends (int)
    @return: True when the line break ends the text (bool)
    """
    last = _last_code(scan, newline - 1, start)
    if last < start:
        return False
    char = scan[last]
    increment = char in "+-" and last > start and scan[last - 1] == char
    if (char in CONTINUES_AFTER and not increment) \
            or _is_arrow(scan, last - 1):
        return False
    following = _skip_blank(scan, newline + 1, end)
    if following >= end or scan[following] in QUOTES:
        return True
    return scan[following] not in CONTINUES_BEFORE


def _scan_to_end(scan: str, index: int, end: int, *, typed: bool, stops: str,
                 lines: bool = True, body_brace: bool = False) -> int:
    """Where a type or an expression starting at `index` stops.

    Logic: walk forward counting brackets; at depth zero, stop on a character in
    `stops` (never the `=` of an arrow), on a line break that ends the member,
    or, for a method's return type, on the `{` that opens its body. In a type
    `<` and `>` are brackets too, except an arrow's `>`; in an expression they
    are comparisons. A closing bracket with nothing open stops the scan.
    @param index: where the text starts (int)
    @param end: the enclosing body's end, never passed (int)
    @param typed: whether the text is a type rather than an expression (bool)
    @param stops: the characters that end the text at depth zero (str)
    @param lines: whether a line break may end the text (bool)
    @param body_brace: whether a `{` after a complete type opens a body (bool)
    @return: the index of the stopping character, or `end` (int)
    """
    start, depth = index, 0
    while index < end:
        char = scan[index]
        if depth == 0:
            if char in stops and not _is_arrow(scan, index):
                return index
            if char == "\n" and lines and _line_ends_member(scan, index,
                                                            start, end):
                return index
            if char == "{" and body_brace:
                last = _last_code(scan, index - 1, start)
                # a brace right after `:` or an operator is an object type
                if last >= start and scan[last] not in "|&:,<(" \
                        and not _is_arrow(scan, last - 1):
                    return index
        if char in "([{" or (typed and char == "<"):
            depth += 1
        elif char in ")]}" or (typed and _closes_angle(scan, index)):
            depth -= 1
            if depth < 0:
                return index
        index += 1
    return end


def _closing(scan: str, index: int, opening: str, closing: str, end: int):
    """The index of the bracket that closes the one at `index`, looking no
    further than `end`, or None."""
    matched, _consumed = symbols._capture_balanced_delim(scan[index:end],
                                                         opening, closing)
    return None if matched is None else index + len(matched) - 1


def _split_depth_zero(scan: str, start: int, end: int, separators: str, *,
                      typed: bool = True):
    """The pieces of a span cut at its depth-zero separators.

    @param separators: the characters that cut, such as "," or "|&" (str)
    @param typed: whether `<` and `>` are brackets, as in a type; in an
        expression they are operators (bool)
    @return: one (piece start, piece end, the separator before it or "")
        triple per piece, in order (list)
    """
    pieces, depth, piece_start, before = [], 0, start, ""
    for index in range(start, end):
        char = scan[index]
        if char in "([{" or (typed and char == "<"):
            depth += 1
        elif char in ")]}" or (typed and _closes_angle(scan, index)):
            depth -= 1
        elif depth == 0 and char in separators:
            pieces.append((piece_start, index, before))
            piece_start, before = index + 1, char
    pieces.append((piece_start, end, before))
    return pieces


def _trimmed(scan: str, start: int, end: int):
    """A span narrowed to its first and last code, or None when it holds none."""
    first = _skip_blank(scan, start, end)
    last = _last_code(scan, end - 1, first)
    return None if first >= end or last < first else (first, last + 1)


def _skip_decorator(scan: str, index: int, end: int) -> int:
    """The position just past a member decorator starting with `@` at `index`."""
    index += 1
    while index < end and scan[index] in _DECORATOR_NAME_CHARS:
        index += 1
    if index < end and scan[index] == "(":
        closing = _closing(scan, index, "(", ")", end)
        index = end if closing is None else closing + 1
    return index


def _read_prefix(scan: str, index: int, end: int, allowed: frozenset):
    """Skip a member's decorators and read the modifiers before its key.

    A word is a modifier only when a key follows it; otherwise the word is the
    key itself, as in `get(): T` or `static {`.
    @param index: where the member begins (int)
    @param end: where the enclosing body or parameter list ends (int)
    @param allowed: the words that may be modifiers here (frozenset of str)
    @return: the modifiers read, the index of the member's key, and the index
        of a `get` or `set` among them or None (tuple)
    """
    index = _skip_blank(scan, index, end)
    while index < end and scan[index] == "@":
        index = _skip_blank(scan, _skip_decorator(scan, index, end), end)
    modifiers, accessor = set(), None
    while True:
        word = _NAME.match(scan, index)
        if not word or word.group() not in allowed:
            return modifiers, index, accessor
        after = _skip_blank(scan, word.end(), end)
        if after >= end or not (scan[after] in "#[*" or scan[after] in QUOTES
                                or _NAME.match(scan, after)):
            return modifiers, index, accessor
        modifiers.add(word.group())
        if word.group() in ACCESSOR_WORDS:
            accessor = index
        index = after


def _class_decorators(scan: str, clean: str, declaration: int) -> list:
    """The decorators written above a class, in source order, without their `@`.

    Logic: walk backwards from the declaration's line over whitespace; a `)` is
    walked back to its `(`, then a `>` to its `<`; a name before that preceded
    by `@` is a decorator. Stops at the first thing that is not one.
    @param declaration: the index the class declaration's line starts at (int)
    @return: each decorator's text as written (list of str)
    """
    found, index = [], declaration
    while True:
        last = _last_code(scan, index - 1, 0)
        if last < 0:
            break
        end, position = last + 1, last
        for closer, opener in ((")", "("), (">", "<")):
            if position < 0 or scan[position] != closer:
                continue
            depth = 0
            while position >= 0:
                depth += {closer: 1, opener: -1}.get(scan[position], 0)
                if depth == 0:
                    break
                position -= 1
            position -= 1
        name_end = position
        while position >= 0 and scan[position] in _DECORATOR_NAME_CHARS:
            position -= 1
        if position < 0 or position == name_end or scan[position] != "@":
            break
        found.append(_written(scan, clean, position + 1, end))
        index = position
    return list(reversed(found))


def _depth_at(scan: str, start: int, index: int) -> int:
    """The bracket depth, angles counted, at `index` from a depth-zero `start`."""
    depth = 0
    for position in range(start, index):
        char = scan[position]
        if char in "([{<":
            depth += 1
        elif char in ")]}" or _closes_angle(scan, position):
            depth -= 1
    return depth


def _heritage(scan: str, clean: str, start: int, brace: int) -> dict:
    """What a class or interface extends and implements, as written, in order.

    @param start: the index just past the declaration's name and generics (int)
    @param brace: the index of the body's `{` (int)
    @return: each heritage keyword mapped to the names it lists (dict)
    """
    # a keyword inside a generic argument is not a clause of this declaration
    keywords = [word for word in _HERITAGE_WORD.finditer(scan, start, brace)
                if _depth_at(scan, start, word.start()) == 0]
    clauses = {}
    for position, word in enumerate(keywords):
        clause_end = (keywords[position + 1].start()
                      if position + 1 < len(keywords) else brace)
        names = clauses.setdefault(word.group(), [])
        for piece_start, piece_end, _ in _split_depth_zero(
                scan, word.end(), clause_end, ","):
            text = _written(scan, clean, piece_start, piece_end)
            if text:
                names.append(text)
    return clauses


def _parameter_properties(scan: str, clean: str, start: int, end: int) -> list:
    """The fields a constructor's parameter list declares with a modifier.

    @param start: the index just inside the parameter list's `(` (int)
    @param end: the index of its `)` (int)
    @return: one field entry per parameter carrying a modifier (list of dict)
    """
    fields = []
    for piece_start, piece_end, _ in _split_depth_zero(scan, start, end, ","):
        modifiers, index, _accessor = _read_prefix(
            scan, piece_start, piece_end, PARAMETER_PROPERTY_MODIFIERS)
        name = _NAME.match(scan, index)
        if not modifiers or not name:
            continue
        index = _skip_inline(scan, name.end(), piece_end)
        optional = index < piece_end and scan[index] == "?"
        if optional:
            index += 1
        index = _skip_blank(scan, index, piece_end)
        type_text = None
        if index < piece_end and scan[index] == ":":
            type_end = _scan_to_end(scan, index + 1, piece_end, typed=True,
                                    stops="=", lines=False)
            type_text = _written(scan, clean, index + 1, type_end)
        fields.append({"name": name.group(), "type": type_text,
                       "line": _line_of(clean, name.start()),
                       "optional": optional,
                       "visibility": symbols._js_member_visibility(
                           modifiers, name.group())})
    return fields


def _members(scan: str, clean: str, start: int, end: int, *, in_class: bool,
             counts: Counter):
    """The fields and methods a body declares, each in source order.

    Logic: from each member's start, skip its decorators and modifiers, read its
    key, then decide by the next character: `(` or `<` begins a method, `:` a
    typed field, `=` a field with a value, anything that ends the member an
    untyped field. A method's body, a field's type and its value are skipped by
    bracket depth; a value is an expression, so only a semicolon or a finished
    line ends it. Unnamed signatures are counted rather than minted.
    @param start: the index just inside the body's `{` (int)
    @param end: the index of the body's `}` (int)
    @param in_class: whether the body is a class's, where a constructor declares
        parameter properties and `static {` opens a block (bool)
    @param counts: the per-class counter of what is left out, updated (Counter)
    @return: the field entries and the method entries (tuple of two lists)
    """
    fields, methods, index = [], [], start
    while True:
        index = _skip_blank(scan, index, end)
        if index < end and scan[index] in ";,":
            index += 1
            continue
        if index >= end:
            return fields, methods
        modifiers, index, accessor = _read_prefix(scan, index, end,
                                                  MEMBER_MODIFIERS)
        if index < end and scan[index] == "*":
            index = _skip_blank(scan, index + 1, end)
        key_start = index
        if index >= end:
            return fields, methods
        if scan[index] in QUOTES:
            closing = scan.find(scan[index], index + 1, end)
            if closing == -1:
                counts["js_member_unread"] += 1
                return fields, methods
            name, index = clean[index + 1:closing], closing + 1
        elif scan[index] == "[":
            closing = _closing(scan, index, "[", "]", end)
            if closing is None:
                counts["js_member_unread"] += 1
                return fields, methods
            if _INDEX_SIGNATURE.match(scan, index + 1, closing):
                counts["js_index_signature"] += 1
                index = _scan_to_end(scan, closing + 1, end, typed=True,
                                     stops=";,")
                continue
            name = _written(scan, clean, index, closing + 1)
            index = closing + 1
        elif scan[index] in "(<":
            counts["js_call_signature"] += 1
            index = _scan_to_end(scan, index, end, typed=True, stops=";,")
            continue
        else:
            word = _NAME.match(scan, index)
            if not word:
                counts["js_member_unread"] += 1
                index = _scan_to_end(scan, index + 1, end, typed=False,
                                     stops=";")
                continue
            name, index = word.group(), word.end()
            following = _skip_inline(scan, index, end)
            if name == "new" and not in_class and following < end \
                    and scan[following] in "(<":
                counts["js_construct_signature"] += 1
                index = _scan_to_end(scan, following, end, typed=True,
                                     stops=";,")
                continue
            if name == "static" and in_class and following < end \
                    and scan[following] == "{":
                closing = _closing(scan, following, "{", "}", end)
                index = end if closing is None else closing + 1
                continue
        index = _skip_inline(scan, index, end)
        optional = index < end and scan[index] == "?"
        if index < end and scan[index] in "?!":
            index = _skip_inline(scan, index + 1, end)
        char = scan[index] if index < end else ";"
        line = _line_of(clean, key_start)
        visibility = symbols._js_member_visibility(modifiers, name)
        if char in "(<":
            past, signature_end = _method_head(scan, index, end,
                                               in_class=in_class)
            if past is None:
                # a parameter list that never closes: count it, skip one member
                counts["js_member_unread"] += 1
                index = _scan_to_end(scan, key_start, end, typed=False,
                                     stops=";")
                continue
            # an accessor's `get` or `set` is part of what its signature says
            signature_start = key_start if accessor is None else accessor
            methods.append({"name": name, "def_line": line,
                            "visibility": visibility, "optional": optional,
                            "signature": _written(scan, clean, signature_start,
                                                  signature_end)})
            if in_class and name == "constructor":
                opening = scan.index("(", key_start)
                fields.extend(_parameter_properties(
                    scan, clean, opening + 1,
                    _closing(scan, opening, "(", ")", end)))
            index = past
            continue
        type_text = None
        if char == ":":
            type_end = _scan_to_end(scan, index + 1, end, typed=True,
                                    stops=";,=")
            type_text = _written(scan, clean, index + 1, type_end)
            index = type_end
        if index < end and scan[index] == "=":
            index = _scan_to_end(scan, index + 1, end, typed=False, stops=";")
        fields.append({"name": name, "type": type_text, "line": line,
                       "optional": optional, "visibility": visibility})


def _method_head(scan: str, index: int, end: int, *, in_class: bool):
    """Where a method member ends, and where its signature ends.

    Logic: skip generic parameters, capture the parameter list, read a return
    annotation up to the member's end or the body's `{`, then skip the body.
    @param index: the index of the `(` or `<` after the method's key (int)
    @param end: the index of the enclosing body's `}` (int)
    @param in_class: whether a `{` after the return type opens a body (bool)
    @return: the index past the member and the index its signature ends at, or
        (None, None) when the parameter list never closes (tuple)
    """
    if scan[index] == "<":
        index = _skip_inline(scan, symbols._skip_generic_params(scan, index),
                             end)
    if index >= end or scan[index] != "(":
        return None, None
    closing = _closing(scan, index, "(", ")", end)
    if closing is None:
        return None, None
    signature_end = closing + 1
    after = _skip_blank(scan, closing + 1, end)
    if after < end and scan[after] == ":":
        type_end = _scan_to_end(scan, after + 1, end, typed=True, stops=";,",
                                body_brace=in_class)
        signature_end = _last_code(scan, type_end - 1, after) + 1
        after = type_end
    if after < end and scan[after] == "{":
        body_end = _closing(scan, after, "{", "}", end)
        return (end if body_end is None else body_end + 1), signature_end
    return after, signature_end


def _body(scan: str, start: int, counts: Counter):
    """The span of a declaration's body, found from just past its name.

    @param start: the index just past the declaration's name (int)
    @param counts: the per-class counter of what is left out, updated (Counter)
    @return: (where the heritage starts, the body's `{`, the body's `}`), or
        None after counting the declaration as an unbalanced body (tuple)
    """
    heritage_start = symbols._skip_generic_params(scan, start)
    brace = _scan_to_end(scan, heritage_start, len(scan), typed=True,
                         stops="{;", lines=False)
    closing = (_closing(scan, brace, "{", "}", len(scan))
               if brace < len(scan) and scan[brace] == "{" else None)
    if closing is None:
        counts["js_unbalanced_body"] += 1
        return None
    return heritage_start, brace, closing


def _class_row(unit, scan, clean, match, counts):
    """One class's row, or None when its body cannot be read.

    @param unit: the file's path in the repository (str)
    @param scan: the scan view (str)
    @param clean: the comment-blanked view (str)
    @param match: the symbol plane's class declaration match (re.Match)
    @param counts: the per-class counter of what is left out, updated (Counter)
    @return: the row, with `implements` only when the class names any (dict)
    """
    found = _body(scan, match.end(), counts)
    if found is None:
        return None
    heritage_start, brace, closing = found
    heritage = _heritage(scan, clean, heritage_start, brace)
    fields, methods = _members(scan, clean, brace + 1, closing, in_class=True,
                               counts=counts)
    row = {"unit": unit, "name": match.group(1),
           "def_line": _line_of(clean, match.start()), "kind": "class",
           "bases": heritage.get("extends", [])}
    if heritage.get("implements"):
        row["implements"] = heritage["implements"]
    row.update(decorators=_class_decorators(scan, clean, match.start()),
               fields=fields, methods=methods,
               abstract="abstract" in match.group(0).split())
    return row


def _interface_row(unit, scan, clean, match, counts):
    """One interface's row, or None when its body cannot be read.

    @param unit: the file's path in the repository (str)
    @param scan: the scan view (str)
    @param clean: the comment-blanked view (str)
    @param match: the symbol plane's interface declaration match (re.Match)
    @param counts: the per-class counter of what is left out, updated (Counter)
    @return: the row (dict)
    """
    found = _body(scan, match.end(), counts)
    if found is None:
        return None
    heritage_start, brace, closing = found
    fields, methods = _members(scan, clean, brace + 1, closing, in_class=False,
                               counts=counts)
    return {"unit": unit, "name": match.group(1),
            "def_line": _line_of(clean, match.start()), "kind": "interface",
            "bases": _heritage(scan, clean, heritage_start,
                               brace).get("extends", []),
            "fields": fields, "methods": methods}


def _is_value(scan: str, clean: str, start: int, end: int) -> bool:
    """Whether a span is one literal value: a string (a backtick one with no
    `${` hole), a number of any spelling, or a boolean."""
    if scan[start] in QUOTES:
        return (scan.find(scan[start], start + 1, end) == end - 1
                and not (scan[start] == "`" and "${" in clean[start:end]))
    return bool(_NUMBER.fullmatch(scan, start, end)) or \
        scan[start:end] in ("true", "false")


def _operand(scan: str, clean: str, start: int, end: int):
    """What one operand of an alias's right-hand side is, and where.

    Parentheses around the whole operand are looked through.
    @param start: the operand's first code index (int)
    @param end: the index just past its last code (int)
    @return: the kind -- "value" for a literal value, "literal" for an object
        type, "wrapped" for a type reference with an object type among its
        generic arguments, "reference" for any other type reference, else
        "other" -- and the span it was read from (tuple)
    """
    while scan[start] == "(" and _closing(scan, start, "(", ")", end) == end - 1:
        inner = _trimmed(scan, start + 1, end - 1)
        if inner is None:
            return "other", (start, end)
        start, end = inner
    if _is_value(scan, clean, start, end):
        return "value", (start, end)
    if scan[start] == "{":
        kind = "literal" if _closing(scan, start, "{", "}", end) == end - 1 \
            else "other"
        return kind, (start, end)
    head = _QUALIFIED.match(scan, start, end)
    if not head:
        return "other", (start, end)
    after = _skip_blank(scan, head.end(), end)
    if after == end:
        return "reference", (start, end)
    if scan[after] != "<":
        return "other", (start, end)
    past = symbols._skip_generic_params(scan, after)
    if _skip_blank(scan, past, end) != end:
        return "other", (start, end)
    for piece_start, piece_end, _ in _split_depth_zero(scan, after + 1,
                                                       past - 1, ","):
        first = _skip_blank(scan, piece_start, piece_end)
        if first < piece_end and scan[first] == "{":
            return "wrapped", (start, end)
    return "reference", (start, end)


def _type_row(unit, scan, clean, match, counts):
    """One type alias's row, or None when the alias is not an object.

    Logic: cut the right-hand side into its depth-zero operands. A union of
    literal values is a row of those values. With no object type among the
    operands it is not an object (counted when a wrapper hides one). A union, a
    mapped type, or an operand that is not a plain type reference is counted.
    Otherwise the object types' members make the row and the other operands are
    its bases.
    @param unit: the file's path in the repository (str)
    @param scan: the scan view (str)
    @param clean: the comment-blanked view (str)
    @param match: the symbol plane's type alias declaration match (re.Match)
    @param counts: the per-class counter of what is left out, updated (Counter)
    @return: the row, or None (dict or None)
    """
    equals = scan.index("=", symbols._skip_generic_params(scan, match.end()))
    rhs_end = _scan_to_end(scan, equals + 1, len(scan), typed=True, stops=";")
    operands = []
    for piece_start, piece_end, before in _split_depth_zero(
            scan, equals + 1, rhs_end, "|&"):
        span = _trimmed(scan, piece_start, piece_end)
        if span:
            kind, span = _operand(scan, clean, *span)
            operands.append((kind, span, before))
    kinds = {kind for kind, _span, _before in operands}
    head = {"unit": unit, "name": match.group(1),
            "def_line": _line_of(clean, match.start()), "kind": "type"}
    if kinds == {"value"} and all(before != "&"
                                  for _kind, _span, before in operands):
        # a union of literal values is made of those values, and of nothing else
        return dict(head, values=[_written(scan, clean, *span)
                                  for _kind, span, _before in operands])
    if "literal" not in kinds:
        if "wrapped" in kinds:
            counts["js_type_not_shaped"] += 1
        return None
    if any(before == "|" for _kind, _span, before in operands) or \
            not kinds <= {"literal", "reference"}:
        counts["js_type_not_shaped"] += 1
        return None
    literals = [span for kind, span, _before in operands if kind == "literal"]
    if any(_MAPPED_KEY.match(scan, start + 1, end) for start, end in literals):
        counts["js_mapped_type"] += 1
        return None
    fields, methods = [], []
    for start, end in literals:
        more_fields, more_methods = _members(scan, clean, start + 1, end - 1,
                                             in_class=False, counts=counts)
        fields.extend(more_fields)
        methods.extend(more_methods)
    return dict(head, bases=[_written(scan, clean, *span) for kind, span, _
                             in operands if kind == "reference"],
                fields=fields, methods=methods)


def _enum_row(unit, scan, clean, match, counts):
    """One enum's row, or None when its body cannot be read.

    @param unit: the file's path in the repository (str)
    @param scan: the scan view (str)
    @param clean: the comment-blanked view (str)
    @param match: the symbol plane's enum declaration match (re.Match)
    @param counts: the per-class counter of what is left out, updated (Counter)
    @return: the row, each member with its initializer as written (dict)
    """
    found = _body(scan, match.end(), counts)
    if found is None:
        return None
    _heritage_start, brace, closing = found
    values = []
    # a member's value is an expression, where `<<` is an operator
    for piece_start, piece_end, _ in _split_depth_zero(scan, brace + 1, closing,
                                                       ",", typed=False):
        # a trailing comma leaves a last piece holding no code at all
        span = _trimmed(scan, piece_start, piece_end)
        if span:
            values.append(_written(scan, clean, *span))
    return {"unit": unit, "name": match.group(1),
            "def_line": _line_of(clean, match.start()), "kind": "enum",
            "values": values}


def object_rows(unit: str, blanked: str, clean: str):
    """The object rows one TypeScript or JavaScript file declares.

    Logic: a declaration file yields nothing; otherwise every class, interface,
    real type alias and enum the symbol plane's own patterns find in its masked
    text is read, each into a row or a count.
    @param unit: the file's path in the repository (str)
    @param blanked: the file with strings and comments blanked, not yet
        ambient-masked (str)
    @param clean: the file with comments blanked only (str)
    @return: the rows in source order, and the per-class count of what was left
        out (tuple of list and Counter)
    """
    counts = Counter()
    if unit.lower().endswith(langs.DTS_FILENAME_SUFFIX):
        return [], counts
    blanked = symbols._mask_ambient_blocks(blanked)
    scan = _scan_view(blanked, clean)
    rows = []
    for match in symbols._JS_CLASS_DECL.finditer(blanked):
        if match.group(1) not in symbols._JS_CLASS_NAME_NOT_NAMES:
            rows.append(_class_row(unit, scan, clean, match, counts))
    for match in symbols._TS_INTERFACE_DECL.finditer(blanked):
        rows.append(_interface_row(unit, scan, clean, match, counts))
    for match in symbols._TS_TYPE_DECL.finditer(blanked):
        if symbols._looks_like_real_type_alias(blanked, match.end()):
            rows.append(_type_row(unit, scan, clean, match, counts))
    for match in symbols._TS_ENUM_DECL.finditer(blanked):
        rows.append(_enum_row(unit, scan, clean, match, counts))
    rows = [row for row in rows if row is not None]
    return sorted(rows, key=lambda row: (row["def_line"], row["name"])), counts
