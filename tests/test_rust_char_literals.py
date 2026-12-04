"""Rust character literals in the code view: each one is a single-line span, and a lifetime or a label never is.

The Rust extractor finds where an item ends by counting brackets in the code view. A character literal holding a
bracket, such as `'{'` or `b'('`, must therefore be blanked there, or the count runs past the item and the items after
it are lost. A lifetime or a label (`'a`, `&'a str`, `'static`, `'outer: loop`) also starts with a quote but has no
closing quote after one character, so it is never read as a literal. The comments-only view keeps each literal's text.
"""
import pytest

from ambitgraph import symbols as sym


def _names_and_held(text):
    """Extract a Rust text's rows and the held counts that extraction adds.

    @param text: the Rust source (str)
    @return: each row's name in order, and every held count this text raised above zero (tuple of list and dict)
    """
    sym.RS_HELD_COUNTS.clear()
    try:
        rows = sym.extract_rust_symbols(text)
        # the counter keeps a key for every held cause, so only the causes this text counted are kept
        held = {cause: count for cause, count in sym.RS_HELD_COUNTS.items() if count}
    finally:
        sym.RS_HELD_COUNTS.clear()
    return [row["name"] for row in rows], held


def test_an_item_after_a_const_holding_an_open_brace_char_literal_is_listed():
    """`'{'` in a const's value does not open a block, so the function after the const is listed."""
    names, held = _names_and_held("const OPEN: char = '{';\nfn after() {}\n")
    assert names == ["OPEN", "after"]
    assert held == {}


def test_an_item_after_a_function_comparing_with_an_open_brace_char_literal_is_listed_and_nothing_is_held():
    """`'{'` inside a function body does not open a block, so the next function is a module item, not a nested one."""
    names, held = _names_and_held("fn is_open(c: char) -> bool { c == '{' }\nfn after() {}\n")
    assert names == ["is_open", "after"]
    assert held == {}


def test_a_const_holding_an_open_paren_char_literal_is_listed_and_not_held_as_unterminated():
    """`'('` in a const's value does not open a group, so the const's header ends at its own semicolon."""
    names, held = _names_and_held("const OPEN: char = '(';\nfn after() {}\n")
    assert names == ["OPEN", "after"]
    assert held == {}


# each literal a const can hold, with the type it is written with; 'x' is the control that reads right already
LITERALS = [
    ("char", "'x'"), ("char", "'}'"), ("char", "')'"), ("char", "'['"), ("char", "']'"),
    ("char", "'{'"), ("char", "'('"), ("u8", "b'{'"), ("char", r"'\''"), ("char", r"'\\'"),
    ("char", r"'\x7B'"), ("char", r"'\u{7B}'"), ("char", "'\"'"), ("char", r"'\"'"),
]


@pytest.mark.parametrize("kind, literal", LITERALS, ids=[literal for _kind, literal in LITERALS])
def test_every_char_literal_form_leaves_the_items_after_it_listed(kind, literal):
    """Whatever a character literal holds, the items after a const and after a function using it are listed."""
    text = ("const C: %s = %s;\n" % (kind, literal)
            + "fn uses(c: %s) -> bool { c == %s }\n" % (kind, literal)
            + "fn after() {}\n")
    names, held = _names_and_held(text)
    assert names == ["C", "uses", "after"]
    assert held == {}


def test_the_code_view_blanks_a_char_literal_and_the_comments_only_view_keeps_it():
    """The code view hides the bracket a literal holds; the comments-only view keeps the literal as written."""
    text = "let open = '{';\nlet close = b'}';\n"
    code = sym.blank_for_ext(".rs", text)
    assert len(code) == len(text)
    assert "{" not in code and "}" not in code
    assert sym.blank_comments_only(".rs", text) == text


def test_lifetimes_and_labels_are_never_read_as_char_literals():
    """A text holding only lifetimes, labels and code reads unchanged in the code view, and its items are listed."""
    text = ("fn pick<'a, 'b>(x: &'a str, _y: &'b str) -> &'a str {\n"
            "    'outer: loop {\n"
            "        break 'outer;\n"
            "    }\n"
            "    x\n"
            "}\n"
            "struct Holder<'a> {\n"
            "    name: &'a str,\n"
            "}\n"
            "static NAME: &'static str = NAME_TEXT;\n"
            "fn after() {}\n")
    assert sym.blank_for_ext(".rs", text) == text
    names, held = _names_and_held(text)
    assert names == ["pick", "Holder", "NAME", "after"]
    assert held == {"rs_fields_held": 1}


def test_a_char_literal_in_an_attribute_argument_leaves_the_items_after_it_listed():
    """`'{'` inside an attribute's arguments does not open a block."""
    names, held = _names_and_held("#[marker('{')]\nfn marked() {}\nfn after() {}\n")
    assert names == ["marked", "after"]
    assert held == {}


def test_a_char_literal_as_a_const_generic_default_leaves_the_items_after_it_listed():
    """`'<'` as a const generic's default opens no angle bracket, so the struct and the item after it are listed.

    The struct's one field is held by design, as every struct field is.
    """
    names, held = _names_and_held("struct S<const C: char = '<'> {\n    x: u8,\n}\nfn after() {}\n")
    assert names == ["S", "after"]
    assert held == {"rs_fields_held": 1}


# an attribute argument holding an open bracket, as a char literal and, already read right, as a string
BRACKET_ATTRIBUTES = ["#[doc = '[']", '#[cfg(feature = "[")]']


@pytest.mark.parametrize("attribute", BRACKET_ATTRIBUTES, ids=["char", "string"])
def test_an_open_bracket_in_an_attribute_argument_leaves_the_items_after_it_listed(attribute):
    """`[` inside an attribute's argument does not extend the attribute, so the item it marks and the next are listed."""
    names, held = _names_and_held(attribute + "\nfn marked() {}\nfn after() {}\n")
    assert names == ["marked", "after"]
    assert held == {}


def test_a_char_literal_in_a_match_arm_leaves_the_items_after_it_listed():
    """`'{'` as a match arm's pattern does not open a block, even with no matching `'}'` arm."""
    names, held = _names_and_held(
        "fn classify(c: char) -> u8 {\n    match c {\n        '{' => 1,\n        _ => 0,\n    }\n}\nfn after() {}\n")
    assert names == ["classify", "after"]
    assert held == {}


# \u escapes holding underscores, one per placement Rust admits: after one digit, after several digits, several in a
# row, trailing, inside an escaped brace, and after each of six digits
UNDERSCORE_ESCAPES = [r"'\u{1_F600}'", r"'\u{1_F_6_0_0}'", r"'\u{1__F600}'", r"'\u{1F600_}'", r"'\u{7_B}'",
                      r"'\u{1_0_F_F_F_F}'"]


@pytest.mark.parametrize("literal", UNDERSCORE_ESCAPES, ids=UNDERSCORE_ESCAPES)
def test_a_unicode_escape_holding_underscores_is_one_span_in_the_code_view(literal):
    """An escape such as `'\\u{1_F600}'` is blanked whole in the code view and kept as written in the comments-only view."""
    text = "let c = %s;\n" % literal
    code = sym.blank_for_ext(".rs", text)
    assert len(code) == len(text)
    assert "{" not in code and "}" not in code
    assert sym.blank_comments_only(".rs", text) == text


def test_a_unicode_escape_opening_with_an_underscore_is_not_a_char_literal():
    """Rust's escape starts with a hex digit, so `'\\u{_1F600}'` is not a literal and the code view keeps it as written."""
    text = "let c = '\\u{_1F600}';\n"
    assert sym.blank_for_ext(".rs", text) == text


# every literal form above, the underscore-free twins of the underscore escapes, and the underscore escapes, each
# paired with a second literal with no space between them
TIGHT_PAIR_FORMS = (LITERALS + [("char", r"'\u{1F600}'"), ("char", r"'\u{10FFFF}'")]
                    + [("char", literal) for literal in UNDERSCORE_ESCAPES])


@pytest.mark.parametrize("kind, literal", TIGHT_PAIR_FORMS, ids=[literal for _kind, literal in TIGHT_PAIR_FORMS])
def test_an_item_after_two_char_literals_paired_with_no_space_is_listed(kind, literal):
    """In `[x,'(']` the second literal's bracket stays hidden whatever the first holds, and nothing is held.

    A first literal not read as one span would leave its closing quote to pair with the comma and the next opening
    quote as the literal `','`, and the bracket after them would hide the items that follow.
    """
    partner = "b'('" if kind == "u8" else "'('"
    names, held = _names_and_held("const PAIR: [%s; 2] = [%s,%s];\nfn after() {}\n" % (kind, literal, partner))
    assert names == ["PAIR", "after"]
    assert held == {}


@pytest.mark.parametrize("literal", [r"'\u{1_F600}'", r"'\u{1F600}'"], ids=["underscore", "plain"])
def test_a_function_returning_two_char_literals_paired_with_no_space_leaves_the_next_item_listed(literal):
    """`('\\u{1_F600}','{')` in a function body keeps its brace hidden, so the next function is a module item."""
    names, held = _names_and_held("fn pair() -> (char, char) { (%s,'{') }\nfn after() {}\n" % literal)
    assert names == ["pair", "after"]
    assert held == {}
