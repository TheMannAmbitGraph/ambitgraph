"""Rust's comment/string lexing in the comments-only view: raw strings,
newline-spanning strings, the double-quote char literal and nested block
comments.

These are one capability. Nesting-aware block comments are only safe once
raw strings are consumed as whole spans: a hashed raw string holding an odd
number of `"` and a `/*` is otherwise mis-paired, and a nesting scan never
closes the `/*`. And once ordinary strings span newlines, `'"'` must be read
as a char literal, or it opens a string that inverts string/code parity for
the rest of the file.

Every test here is red on the comment-and-string-only `rs` entry (the
entry without these three forms and without nesting) or under a named
mutation of the capability's config; each docstring names which.
"""
import re._parser as regex_parser

import pytest

from ambitgraph import langs, symbols as sym, tables


def co(text: str) -> str:
    return sym.blank_comments_only(".rs", text)


def _table_names(tmp_path, text: str) -> set:
    (tmp_path / "lib.rs").write_text(text, encoding="utf-8", newline="\n")
    return {r.get("table") for r in tables.build_tables(tmp_path, ["lib.rs"])["tables"]}


@pytest.mark.parametrize("prefix", ["r#", "br#"])
def test_a_hashed_raw_string_holding_a_bare_quote_is_one_span(prefix):
    """Red without the raw-string spec: the bare `"` closes an ordinary
    string early and the `//` after it blanks the real code."""
    text = prefix + '"say " // kept"#; let live = 1; // gone\n'
    out = co(text)
    assert '"say " // kept"#; let live = 1;' in out
    assert "gone" not in out


def test_raw_string_ending_in_a_backslash_closes_at_its_own_quote():
    """Red without the capability and with escapes turned on for the raw spec:
    `r"C:\\"` has no escapes, so the comment after it is a real comment."""
    text = 'let p = r"C:\\"; // gone\nfn next() {}\n'
    out = co(text)
    assert "gone" not in out
    assert "fn next() {}" in out


def test_an_ordinary_string_spanning_lines_keeps_its_body():
    """Red without the capability, whose plain strings stop at a raw newline."""
    text = 'let s = "line one\n// part of the string\n"; // gone\n'
    out = co(text)
    assert "// part of the string" in out
    assert "gone" not in out


def test_an_escaped_quote_does_not_close_an_ordinary_string():
    """Red with escapes turned off for the ordinary-string spec."""
    text = 'let s = "a \\" // still string"; // gone\n'
    out = co(text)
    assert "// still string" in out
    assert "gone" not in out


def test_nested_block_comment_is_consumed_whole():
    """Red without the capability and with nesting off: the first `*/` ends the
    comment and its tail reads as live."""
    text = "/* a /* b */ CREATE TABLE ghost_nested (id INT); */\nfn live() {}\n"
    out = co(text)
    assert "ghost_nested" not in out
    assert "fn live() {}" in out


def test_a_comment_opener_inside_a_raw_string_starts_no_comment():
    """A glob-like `/**` inside a hashed raw string that also holds an odd
    number of `"`. Red without the raw-string spec: the odd `"` mis-pairs,
    the `/*` reads as live, and nesting never closes it."""
    text = ('let m = r#"say " foo/** bar"#;\n'
            "fn live() {}\n/* c */\nfn also() {}\n")
    out = co(text)
    assert "fn live() {}" in out
    assert "fn also() {}" in out


@pytest.mark.parametrize("literal", ["'\"'", "'\\\"'", "b'\"'"])
def test_a_char_literal_spelling_a_double_quote_opens_no_string(literal):
    """Red without the capability and without the char-literal spec."""
    text = "let q = " + literal + "; // gone\nfn after() {}\n"
    out = co(text)
    assert "gone" not in out
    assert "fn after() {}" in out


def test_a_lifetime_beside_a_quote_char_literal_opens_nothing():
    """Red without the capability and without the char-literal spec."""
    text = ("fn f<'a>(x: &'a str) -> char { '\"' } // gone\n"
            "fn g() {}\n")
    out = co(text)
    assert "fn f<'a>(x: &'a str)" in out
    assert "gone" not in out
    assert "fn g() {}" in out


def _opener_first_chars(pattern: str) -> frozenset:
    """The characters a spec's opener can begin with, read off the parsed
    regex's first element. Anything but a plain literal or character class
    raises, so an opener this cannot read is decided by a person, not
    assumed disjoint."""
    op, value = regex_parser.parse(pattern)[0]
    if op is regex_parser.LITERAL:
        return frozenset(chr(value))
    if op is regex_parser.IN and all(o is regex_parser.LITERAL for o, _ in value):
        return frozenset(chr(v) for _, v in value)
    raise AssertionError("cannot derive the first characters of %r" % pattern)


def test_the_rs_spec_openers_start_with_pairwise_disjoint_characters():
    """WHY the specs' order is inert: blank() tries them at one position,
    and no two can open at the same position when their first characters
    never overlap. This flips before order can start to matter: a spec
    whose opener shares a first character with another, or whose first
    characters cannot be read, reds here and forces the order question."""
    specs = langs._LANG_BLANK_CONFIG.get("rs", {}).get("preserve_delimited", ())
    # an absent or empty spec list would leave the loop below nothing to check
    assert len(specs) == 3, (
        "Rust declares %d string specs under preserve_delimited, expected 3"
        % len(specs))
    seen = {}
    for spec in specs:
        for ch in _opener_first_chars(spec.pattern):
            assert ch not in seen, (
                "%r and %r both open at %r" % (seen[ch], spec.pattern, ch))
            seen[ch] = spec.pattern


def test_an_unterminated_raw_string_fails_closed(tmp_path):
    """Red with strict_unterminated off for the raw spec: the unclosed body
    would be kept verbatim to end of file and its CREATE TABLE harvested."""
    text = 'let x = r#"never closed\nfn f() {}\n// CREATE TABLE ghost_unterminated (id INT);\n'
    assert "ghost_unterminated" not in _table_names(tmp_path, text)


def test_an_unterminated_raw_string_keeps_no_body_in_the_comments_only_view():
    """The same fail-closed rule read on the view itself, not through the
    table lane. Red with strict_unterminated off for the raw spec."""
    text = 'const S: &str = r#"never closed\n// CREATE TABLE ghost_rs_unterminated (id INT);\n'
    assert "ghost_rs_unterminated" not in co(text)


def test_an_unterminated_ordinary_string_keeps_no_body_in_the_comments_only_view():
    """An ordinary string spans newlines, so one that never closes would
    otherwise keep the rest of the file verbatim. Red with
    strict_unterminated off for the ordinary-string spec."""
    text = 'let s = "never closed\n// CREATE TABLE ghost_rs_open_string (id INT);\n'
    assert "ghost_rs_open_string" not in co(text)
