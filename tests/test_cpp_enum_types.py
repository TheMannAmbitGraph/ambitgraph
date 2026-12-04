"""AN ENUMERATION TYPE IS NOT READ.

`_CPP_TAG_RX`'s kind alternation is `class|struct|union`. `enum class
queue_full_policy {` matches none of them, and neither does a plain
`enum Colour {`, so an enumeration contributes no symbol and its
enumerators are not read either.

DISCLOSURE ONLY. Enumerations stay unread; the scan counts the gap and
states it instead of leaving it silent.

WHAT IS DELIBERATELY *NOT* COUNTED HERE, and this is the whole reason the
two shapes are counted apart rather than summed:

  * `enum { ... }` with NO TAG is already disclosed, by a sentence this
    grammar SHARES with C ("A bodied `struct`/`union`/`enum` with no
    tag..."). A second sentence over the same shape is a duplicate, not a
    disclosure, and a second counter over it would double-count the same
    blindness in the same coverage block, so such lines are excluded on
    purpose.
  * `enum class Foo;` — an OPAQUE DECLARATION. It has no body, defines
    nothing, and this grammar's standing rule is that only definitions are
    read. Counting it would report a blindness about a line that declares
    no type to be blind about.

One library may write only `enum class` and another only plain `enum X {`,
so the counter reads both. It requires a body brace on the line, which
keeps an opaque declaration out of it.
"""
from ambitgraph import symbols as sym


def _names(src):
    return [r["name"] for r in sym.extract_cpp_symbols(src)]


def _held_delta(src, token="cpp_enum_types_held"):
    before = sym.CPP_HELD_COUNTS[token]
    sym.extract_cpp_symbols(src)
    return sym.CPP_HELD_COUNTS[token] - before


def test_an_enum_class_mints_no_symbol():
    """THE GAP. A logging library's `queue_full_policy` is a real, public,
    named type and this grammar reads nothing for it.

    REVERT-RED: none — this pins the BEHAVIOUR the sentence describes, so
    it reds the day the gap is fixed, which is when the sentence must be
    retired rather than left standing as a false claim."""
    src = ("namespace logkit {\n"
           "enum class queue_full_policy {\n"
           "  block,\n"
           "  drop_oldest,\n"
           "};\n"
           "}\n")
    assert _names(src) == []


def test_a_plain_enum_mints_no_symbol():
    """The other spelling — a library may carry only these and no `enum
    class` at all, so a rule written from the first spelling alone would
    have missed this shape entirely."""
    src = ("namespace kvstore {\n"
           "enum EntryKind {\n"
           "  kKindRemoved = 0x0,\n"
           "};\n"
           "}\n")
    assert _names(src) == []


def test_both_enum_shapes_are_counted():
    """Two named enumeration definitions, two counts.

    REVERT-RED: delete the increment and the delta is 0."""
    src = ("namespace n {\n"
           "enum class Policy {\n  a,\n};\n"
           "enum EntryKind {\n  b,\n};\n"
           "}\n")
    assert _held_delta(src) == 2


def test_an_enum_with_an_explicit_base_type_is_counted():
    """`enum class tint_mode : int {` — the base clause sits between the
    name and the brace, and a predicate anchored straight to `{` after the
    name would miss it.

    REVERT-RED: anchor the predicate to `\\s*{` and this reds."""
    src = ("namespace n {\n"
           "enum class tint_mode : int {\n  automatic,\n};\n"
           "}\n")
    assert _held_delta(src) == 1


def test_an_untagged_enum_is_not_counted_here():
    """THE DELIBERATE EXCLUSION. An untagged `enum { ... }` is already
    disclosed by the no-tag sentence this grammar shares with C. Counting
    it here would report one blindness twice in one coverage block.

    REVERT-RED: make the name optional in the predicate and this reds."""
    src = ("namespace n {\n"
           "enum {\n  kAnon = 1,\n};\n"
           "}\n")
    assert _held_delta(src) == 0


def test_an_opaque_enum_declaration_is_not_counted():
    """`enum class Foo;` declares no type body. Only definitions are read,
    and only definitions are held — a counter that fired here would claim
    a blindness about a line with nothing to be blind about.

    REVERT-RED: drop the body-brace requirement and this reds."""
    src = ("namespace n {\n"
           "enum class Forward;\n"
           "}\n")
    assert _held_delta(src) == 0
