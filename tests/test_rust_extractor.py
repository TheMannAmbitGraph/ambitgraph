"""Behavior of `ambitgraph.symbols.extract_rust_symbols`: what it mints
and what it holds. Every test below calls it through the DISPATCH entry
point (`sym.extract_rust_symbols(text)`, never imported at module scope)
-- the same seam every extractor is reached through, so a broken seam is
what a test here would report (the ADAPTED-FROM note in
tests/test_swift_extractor.py explains why).

Visibility spelling: an item with no `pub` reads "private"; a
`macro_rules!` with no `#[macro_export]` reads "private";
`#[macro_export]` reads "pub".
"""
import pytest

from ambitgraph import symbols as sym


# ===========================================================================
# Visibility spelling
# ===========================================================================

VIS_SRC = """\
pub fn a() {}
pub(crate) fn b() {}
pub(super) fn c() {}
fn d() {}
"""


@pytest.fixture
def vis_rows():
    return sym.extract_rust_symbols(VIS_SRC)


@pytest.mark.parametrize("name,want_vis", [
    ("a", "pub"), ("b", "pub(crate)"), ("c", "pub(super)"), ("d", "private"),
])
def test_free_fn_visibility_spelling(vis_rows, name, want_vis):
    by_name = {r["name"]: r for r in vis_rows}
    assert name in by_name, "%s not minted; minted names were %s" % (
        name, sorted(by_name))
    assert by_name[name]["kind"] == "fn"
    assert by_name[name]["visibility"] == want_vis


# ===========================================================================
# Item-keyword kinds
# ===========================================================================

KIND_SRC = """\
struct S { x: i32 }

enum E { A }

union U { a: i32, b: f32 }

trait T {}

type Alias = i32;

const C: i32 = 1;

static ST: i32 = 1;

mod inline_mod {
    fn inner_fn() {}
}

mod file_mod;
"""


@pytest.fixture
def kind_rows():
    return sym.extract_rust_symbols(KIND_SRC)


@pytest.mark.parametrize("name,want_kind", [
    ("S", "struct"), ("E", "enum"), ("U", "union"), ("T", "trait"),
    ("Alias", "type"), ("C", "const"), ("ST", "static"),
    ("inline_mod", "mod"), ("file_mod", "mod"),
])
def test_each_item_keyword_mints_its_designed_kind(kind_rows, name, want_kind):
    by_name = {r["name"]: r for r in kind_rows}
    assert name in by_name, "%s not minted; minted names were %s" % (
        name, sorted(by_name))
    assert by_name[name]["kind"] == want_kind


# ===========================================================================
# macro_rules! kind and visibility
# ===========================================================================

MACRO_SRC = """\
macro_rules! priv_macro {
    () => {};
}

#[macro_export]
macro_rules! pub_macro {
    () => {};
}
"""


@pytest.fixture
def macro_rows():
    return sym.extract_rust_symbols(MACRO_SRC)


@pytest.mark.parametrize("name,want_vis", [
    ("priv_macro", "private"), ("pub_macro", "pub"),
])
def test_macro_rules_kind_and_visibility(macro_rows, name, want_vis):
    by_name = {r["name"]: r for r in macro_rows}
    assert name in by_name
    assert by_name[name]["kind"] == "macro"
    assert by_name[name]["visibility"] == want_vis


# ===========================================================================
# Method rows -- receiver, trait, and the impl-target owner rule
# ===========================================================================

INHERENT_IMPL_SRC = """\
impl<T> a::B<T> {
    fn f(&self) {}
}
"""


def test_inherent_impl_method_receiver_is_the_targets_last_path_segment():
    rows = sym.extract_rust_symbols(INHERENT_IMPL_SRC)
    by_name = {r["name"]: r for r in rows}
    assert "f" in by_name
    row = by_name["f"]
    assert row["kind"] == "method"
    assert row["receiver"] == "B", (
        "the owner is the impl target's LAST path segment with generics "
        "stripped (`impl<T> a::B<T>` -> \"B\"); got %r" % row.get("receiver"))
    assert "trait" not in row, (
        "an INHERENT impl method carries no \"trait\" key -- only a "
        "trait-impl method does")


TRAIT_IMPL_SRC = """\
impl Display for X {
    fn fmt(&self, f: &mut Formatter) -> Result { Ok(()) }
}

impl Debug for X {
    fn fmt(&self, f: &mut Formatter) -> Result { Ok(()) }
}
"""


def test_trait_impl_methods_sharing_a_name_are_distinguished_by_trait():
    """THE KEY CASE: without the `trait` key, `impl Display for X { fn
    fmt }` and `impl Debug for X { fn fmt }` mint two indistinguishable
    `fmt` rows, which reads as a duplicate declaration that does not
    exist."""
    rows = sym.extract_rust_symbols(TRAIT_IMPL_SRC)
    fmt_rows = [r for r in rows if r["name"] == "fmt"]
    assert len(fmt_rows) == 2, (
        "expected two distinct \"fmt\" rows (one per trait impl); got %d"
        % len(fmt_rows))
    for row in fmt_rows:
        assert row["kind"] == "method"
        assert row["receiver"] == "X"
    traits = {row["trait"] for row in fmt_rows}
    assert traits == {"Display", "Debug"}, (
        "the two \"fmt\" rows must carry DIFFERENT \"trait\" values; got %s"
        % sorted(traits))


TYPE_POSITION_IMPL_SRC = """\
fn f(x: impl AsRef<str>) {}

fn g() -> impl Iterator<Item = u8> {}
"""


def test_type_position_impl_opens_no_block_and_mints_no_method_rows():
    """`impl` in TYPE position (a param bound or a return type) never
    reaches the item scanner at all: a fn's own header -- its parameter
    list and any `-> ReturnType` -- is consumed WHOLE, as one span
    located by depth (_rs_find_header_end), before the scanner looks for
    another item keyword; the text "impl" sitting inside that span is
    just header bytes, never a position the item-keyword dispatch
    visits. It must open no scope and mint no "method" row, and the
    enclosing free fns are minted normally as kind "fn"."""
    rows = sym.extract_rust_symbols(TYPE_POSITION_IMPL_SRC)
    names = {r["name"] for r in rows}
    assert names == {"f", "g"}, (
        "a type-position `impl` minted phantom rows: %s" % sorted(names))
    for r in rows:
        assert r["kind"] == "fn"
    assert not any(r["kind"] == "method" for r in rows)


MULTILINE_IMPL_HEADER_SRC = """\
impl<T>
    Foo for Bar<T>
where T: Clone
{
    fn m(&self) {}
}
"""


def test_a_multiline_impl_header_still_resolves_receiver_and_trait():
    rows = sym.extract_rust_symbols(MULTILINE_IMPL_HEADER_SRC)
    by_name = {r["name"]: r for r in rows}
    assert "m" in by_name
    row = by_name["m"]
    assert row["kind"] == "method"
    assert row["receiver"] == "Bar"
    assert row["trait"] == "Foo"


# ===========================================================================
# Names
# ===========================================================================

RAW_IDENT_SRC = "fn r#async() {}\n"


def test_raw_identifier_name_strips_the_r_hash_prefix():
    """`r#async` names the identifier, not the raw-identifier prefix."""
    rows = sym.extract_rust_symbols(RAW_IDENT_SRC)
    names = {r["name"] for r in rows}
    assert "async" in names, "raw identifier did not resolve: %s" % sorted(names)
    assert "r#async" not in names


# ===========================================================================
# `gates` -- item then enclosing mods, verbatim, source order
# ===========================================================================

CFG_TEST_MOD_SRC = """\
#[cfg(test)]
mod tests {
    fn t() {}
}
"""


def test_cfg_test_mod_tags_its_inner_fn_with_the_enclosing_gate():
    """`#[cfg(test)]` is READ AND TAGGED, not held: an item's own gate is
    captured even when its enclosing scope carries no gate of its own."""
    rows = sym.extract_rust_symbols(CFG_TEST_MOD_SRC)
    by_name = {r["name"]: r for r in rows}
    assert "t" in by_name
    assert by_name["t"]["gates"] == ["#[cfg(test)]"]


NESTED_GATES_SRC = """\
#[cfg(target_os = "linux")]
mod plat {
    #[cfg(test)]
    fn probe() {}
}
"""


def test_gates_orders_the_items_own_attribute_before_its_enclosing_mods():
    rows = sym.extract_rust_symbols(NESTED_GATES_SRC)
    by_name = {r["name"]: r for r in rows}
    assert "probe" in by_name
    assert by_name["probe"]["gates"] == [
        "#[cfg(test)]", '#[cfg(target_os = "linux")]',
    ], by_name["probe"].get("gates")


# ===========================================================================
# cfg-gated duplicate merge
# ===========================================================================

CFG_DUPLICATE_SRC = """\
#[cfg(unix)]
fn platform_specific() {}

#[cfg(windows)]
fn platform_specific() {}
"""


def test_cfg_gated_duplicates_merge_into_one_row_and_are_counted():
    sym.RS_HELD_COUNTS.clear()
    try:
        rows = sym.extract_rust_symbols(CFG_DUPLICATE_SRC)
        held = dict(sym.RS_HELD_COUNTS)
    finally:
        sym.RS_HELD_COUNTS.clear()
    dupe_rows = [r for r in rows if r["name"] == "platform_specific"]
    assert len(dupe_rows) == 1, (
        "cfg-gated duplicates merge to one row per name per file per scope -- got %d rows"
        % len(dupe_rows))
    assert dupe_rows[0]["gates"] == ["#[cfg(unix)]", "#[cfg(windows)]"]
    assert held.get("rs_cfg_gated_duplicate_merged") == 1, (
        "one row merged away (2 sites, 1 row) -- counter says %r"
        % held.get("rs_cfg_gated_duplicate_merged"))


# ===========================================================================
# Held facts
# ===========================================================================

ENUM_THREE_VARIANTS_SRC = """\
enum Color {
    Red,
    Green,
    Blue,
}
"""


def test_enum_with_three_variants_holds_and_counts_them():
    sym.RS_HELD_COUNTS.clear()
    try:
        rows = sym.extract_rust_symbols(ENUM_THREE_VARIANTS_SRC)
        held = dict(sym.RS_HELD_COUNTS)
    finally:
        sym.RS_HELD_COUNTS.clear()
    by_name = {r["name"]: r for r in rows}
    assert by_name["Color"]["variants_held"] == 3
    assert held.get("rs_enum_variant_held") == 3, held.get("rs_enum_variant_held")


NESTED_FN_SRC = """\
fn outer() {
    fn inner() {}
}
"""


def test_a_fn_nested_in_a_fn_body_is_held_not_drawn():
    sym.RS_HELD_COUNTS.clear()
    try:
        rows = sym.extract_rust_symbols(NESTED_FN_SRC)
        held = dict(sym.RS_HELD_COUNTS)
    finally:
        sym.RS_HELD_COUNTS.clear()
    names = {r["name"] for r in rows}
    assert "outer" in names
    assert "inner" not in names, "a nested fn was drawn as a row"
    assert held.get("rs_nested_item_held") == 1, held.get("rs_nested_item_held")


MACRO_BODY_ITEM_SRC = """\
macro_rules! make_fn {
    () => {
        fn ghost() {}
    };
}
"""


def test_items_inside_a_macro_rules_body_are_held_not_drawn():
    sym.RS_HELD_COUNTS.clear()
    try:
        rows = sym.extract_rust_symbols(MACRO_BODY_ITEM_SRC)
        held = dict(sym.RS_HELD_COUNTS)
    finally:
        sym.RS_HELD_COUNTS.clear()
    names = {r["name"] for r in rows}
    assert "make_fn" in names
    assert "ghost" not in names, "an item inside a macro_rules! body was drawn"
    assert held.get("rs_macro_body_held") == 1, held.get("rs_macro_body_held")


STRUCT_TWO_FIELDS_SRC = """\
struct Point {
    x: i32,
    y: i32,
}
"""


def test_struct_named_fields_are_held_and_counted():
    """Fields are not drawn as their own rows; they are held under
    `rs_fields_held`, the precedent being Swift's
    `swift_stored_properties_held`."""
    sym.RS_HELD_COUNTS.clear()
    try:
        rows = sym.extract_rust_symbols(STRUCT_TWO_FIELDS_SRC)
        held = dict(sym.RS_HELD_COUNTS)
    finally:
        sym.RS_HELD_COUNTS.clear()
    names = {r["name"] for r in rows}
    assert "x" not in names and "y" not in names, (
        "a struct field was minted as its own row")
    assert held.get("rs_fields_held") == 2, held.get("rs_fields_held")


# ===========================================================================
# The row shape -- six base keys always, extra keys only on their kinds
# ===========================================================================

SIX_KEY_SRC = """\
struct S { x: i32 }

enum E { A, B }

fn plain() {}

#[cfg(unix)]
fn gated() {}

impl S {
    fn method_fn(&self) {}
}
"""


def test_every_row_carries_the_six_base_keys_and_only_its_kinds_extras():
    """The rule this test enforces, stated once: `gates` is present on a
    row ONLY when at least one cfg attribute was captured for it (never
    present as an empty list on an ungated row); `receiver`/`trait` are
    present ONLY on method rows (`trait` only for a trait-impl method);
    `variants_held` is present ONLY on an enum row. A key that does not
    apply to a row's kind is ABSENT from that row's dict, never present
    with an empty/None placeholder value."""
    rows = sym.extract_rust_symbols(SIX_KEY_SRC)
    base = {"name", "kind", "signature", "line", "doc", "visibility"}
    by_name = {r["name"]: r for r in rows}
    for row in rows:
        assert base <= set(row), (
            "%s is missing base keys: %s" % (row.get("name"), base - set(row)))

    assert set(by_name["S"]) - base == set()
    assert set(by_name["E"]) - base == {"variants_held"}
    assert set(by_name["plain"]) - base == set()
    assert set(by_name["gated"]) - base == {"gates"}
    assert set(by_name["method_fn"]) - base == {"receiver"}, (
        "an INHERENT method row carries \"receiver\" and nothing else extra")


# ===========================================================================
# Lexical robustness -- raw strings and nested block comments ARE
# modelled by this extractor's grammar (_LANG_BLANK_CONFIG["rs"] declares
# a raw-string spec under `preserve_delimited`, which the code view reads
# as `delimited`, and `nested_block_comments=True`); both are exercised
# below (RAW_STRING_SRC, NESTED_BLOCK_COMMENT_SRC,
# COMMENT_OPENER_IN_RAW_STRING_SRC).
# Raw identifiers are covered above
# (test_raw_identifier_name_strips_the_r_hash_prefix).
# ===========================================================================


# ===========================================================================
# RS_HELD_TOKENS -- the symbol-tier tokens this per-file extractor
# computes, never a cross-file one
# ===========================================================================

_EXPECTED_RS_HELD_TOKENS = frozenset({
    "rs_nested_item_held",
    "rs_macro_body_held",
    "rs_enum_variant_held",
    "rs_name_refused",
    "rs_cfg_gated_duplicate_merged",
    "rs_fields_held",
    "rs_header_unterminated",
})

# Facts that need whole-scan, cross-file visibility a `raw_text -> list`
# call signature does not have: the mod/`use` resolution lane, plus
# `rs_impl_orphan_target` ("an impl whose target type is declared in no
# scanned file"), which is a symbol-tier fact but the same cross-file
# shape as the other three.
_CROSS_FILE_TOKENS = frozenset({
    "rs_path_attr_held", "rs_mod_unresolved", "rs_mod_unresolved_absent",
    "rs_impl_orphan_target",
})


def test_rs_held_tokens_names_exactly_the_symbol_tier_tokens_plus_fields():
    """The symbol-tier tokens this per-file extractor computes, plus
    `rs_fields_held` -- RS_HELD_TOKENS must carry exactly those and
    none of the cross-file tokens, which this extractor has no visibility
    to compute."""
    assert frozenset(sym.RS_HELD_TOKENS) == _EXPECTED_RS_HELD_TOKENS, (
        sorted(sym.RS_HELD_TOKENS))
    assert not (frozenset(sym.RS_HELD_TOKENS) & _CROSS_FILE_TOKENS), (
        "RS_HELD_TOKENS carries a cross-file token it cannot compute: %s"
        % sorted(frozenset(sym.RS_HELD_TOKENS) & _CROSS_FILE_TOKENS))


# the `;` before `fn phantom()` matters: an item scan that reads the raw string's
# body ends the const there and reads the rest as a new item, while a body
# swallowed by the const's own span would hide the phantom either way
RAW_STRING_SRC = r'''
const PHANTOM: &str = r#"; fn phantom() {}"#;
const WIN_PATH: &str = r"C:\";
fn real() {}
'''


def test_raw_strings_mint_no_phantom_rows_and_do_not_break_the_following_fn():
    """The extractor scans the code view, where a raw string's body is
    blanked: `fn phantom()` inside one, behind a `;`, mints no row, and a raw string
    ending in a backslash (`r"C:\\"`, legal because raw strings process no
    escapes) does not desynchronize the scan for the `fn real()` after it."""
    rows = sym.extract_rust_symbols(RAW_STRING_SRC)
    names = {r["name"] for r in rows}
    assert "phantom" not in names, "a raw string's body minted a phantom row"
    assert "real" in names
    real_row = [r for r in rows if r["name"] == "real"][0]
    assert real_row["kind"] == "fn"


NESTED_BLOCK_COMMENT_SRC = "/* a /* b */ fn ghost() {} */\nfn real() {}\n"


def test_a_nested_block_comment_hides_its_interior_and_the_real_fn_after_it_parses():
    """`fn ghost()` sits after the INNER `*/`, still inside the outer
    comment: a first-close scan ends the comment early and reads it as
    live code."""
    rows = sym.extract_rust_symbols(NESTED_BLOCK_COMMENT_SRC)
    names = {r["name"] for r in rows}
    assert "ghost" not in names, "a commented-out fn minted a row"
    assert "real" in names, "the fn AFTER the comment vanished"


COMMENT_OPENER_IN_RAW_STRING_SRC = ('const MAN: &str = r#"say " foo/** bar"#;\n'
          "fn live() {}\n/* c */\nfn also() {}\n")


def test_a_comment_opener_inside_a_raw_string_hides_no_following_item():
    """A hashed raw string holding an odd number of `"` and a `/*`: without
    raw-string reading the quotes mis-pair, the `/*` reads as live, and a
    nesting scan never closes it, taking every later item with it."""
    names = {r["name"] for r in sym.extract_rust_symbols(COMMENT_OPENER_IN_RAW_STRING_SRC)}
    assert {"live", "also"} <= names


NESTED_ITEMS_SRC = '''\
fn outer() {
    let s: &'static str = "x";
    let f: fn(u32) -> u32 = double;
    enum State { A, B }
    macro_rules! t { () => { fn not_an_item() {} }; }
    #[cfg(unix)]
    fn imp() {}
    #[cfg(windows)]
    fn imp() {}
    if s.is_empty() {
        struct Inner;
    }
    let c = |x: u32| { x + 1 };
    fn helper() {
        const LIMIT: u32 = 3;
    }
}
'''


def test_items_declared_inside_a_fn_body_are_held_and_counted_not_drawn():
    """Every item declared in a fn body, at any block depth, counts once:
    enum State, macro_rules! t, the two cfg-gated fn imp, struct Inner, fn
    helper and the const inside it -- seven. A `'static` lifetime, a
    `fn(u32)` pointer type, a closure and the fn inside the macro body are
    not items and do not count."""
    sym.RS_HELD_COUNTS.clear()
    rows = sym.extract_rust_symbols(NESTED_ITEMS_SRC)
    assert [r["name"] for r in rows] == ["outer"]
    assert sym.RS_HELD_COUNTS["rs_nested_item_held"] == 7
    assert sym.RS_HELD_COUNTS["rs_name_refused"] == 0


def test_a_method_body_counts_its_nested_items_too():
    sym.RS_HELD_COUNTS.clear()
    sym.extract_rust_symbols("impl W {\n    fn m(&self) {\n        struct Tmp;\n    }\n}\n")
    assert sym.RS_HELD_COUNTS["rs_nested_item_held"] == 1


# ===========================================================================
# `static mut`, `const` as a modifier, `const _`, const-generic braces
# ===========================================================================

@pytest.mark.parametrize("src,want_name", [
    ("static mut COUNTER: u32 = 0;\n", "COUNTER"),
    ("pub static mut GLOBAL: u8 = 0;\n", "GLOBAL"),
])
def test_static_mut_names_the_static_not_the_mut_keyword(src, want_name):
    rows = sym.extract_rust_symbols(src)
    names = {r["name"] for r in rows}
    assert want_name in names, "mut was read as the name: %s" % sorted(names)
    assert "mut" not in names
    row = [r for r in rows if r["name"] == want_name][0]
    assert row["kind"] == "static"


@pytest.mark.parametrize("src,want_name", [
    ("const unsafe fn a() {}\n", "a"),
    ("const async fn ca() {}\n", "ca"),
    ('const extern "C" fn ce() {}\n', "ce"),
    ("pub const unsafe fn a() {}\n", "a"),
])
def test_const_before_other_modifiers_still_reaches_fn(src, want_name):
    """`const` is a modifier only when the modifiers after it end at
    `fn` -- `unsafe`/`async`/`extern "ABI"` may sit between `const` and
    `fn`, not only directly before it."""
    rows = sym.extract_rust_symbols(src)
    by_name = {r["name"]: r for r in rows}
    assert want_name in by_name, sorted(by_name)
    assert by_name[want_name]["kind"] == "fn"


def test_const_underscore_mints_no_row_and_is_refused():
    sym.RS_HELD_COUNTS.clear()
    rows = sym.extract_rust_symbols("const _: () = ();\nfn after() {}\n")
    names = {r["name"] for r in rows}
    assert "_" not in names, "an anonymous const was minted as a row"
    assert "after" in names
    assert sym.RS_HELD_COUNTS["rs_name_refused"] == 1


IMPL_CONST_GENERIC_BRACE_SRC = "impl Foo<{ 3 }> { fn m(&self) {} }\n"


def test_a_const_generic_brace_inside_angle_brackets_does_not_end_the_impl_header():
    """A `{` at angle-bracket depth > 0 is a const-generic argument's own
    brace, never the impl body's opener."""
    rows = sym.extract_rust_symbols(IMPL_CONST_GENERIC_BRACE_SRC)
    by_name = {r["name"]: r for r in rows}
    assert "m" in by_name
    assert by_name["m"]["kind"] == "method"
    assert by_name["m"]["receiver"] == "Foo"


def test_a_const_generic_brace_in_a_return_type_does_not_end_the_fn_header():
    rows = sym.extract_rust_symbols(
        "fn f() -> Foo<{ 1 + 2 }> { body() }\nfn after() {}\n")
    by_name = {r["name"]: r for r in rows}
    assert "f" in by_name
    assert by_name["f"]["kind"] == "fn"
    assert by_name["f"]["signature"] == "fn f() -> Foo<{ 1 + 2 }>"
    assert "after" in by_name


# ===========================================================================
# Macro invocations and macros-2.0 definitions at item position
# ===========================================================================

def test_an_item_position_macro_invocation_draws_nothing_and_holds_its_body():
    sym.RS_HELD_COUNTS.clear()
    rows = sym.extract_rust_symbols("my_macro!(fn ghost_fn() {});\nfn real() {}\n")
    names = {r["name"] for r in rows}
    assert names == {"real"}, (
        "a macro invocation's body was drawn as real top-level code: %s"
        % sorted(names))
    assert sym.RS_HELD_COUNTS["rs_macro_body_held"] == 1


CFG_IF_SRC = (
    "cfg_if! {\n"
    "    if #[cfg(unix)] {\n"
    "        fn plat() {}\n"
    "    } else {\n"
    "        fn plat() {}\n"
    "    }\n"
    "}\n"
)


def test_cfg_if_invocation_draws_nothing_merges_nothing_and_holds_both_arms():
    """A brace-invoked macro (`cfg_if! { ... }`) is skipped whole exactly
    like a paren-invoked one -- its two `fn plat` arms are never seen as
    real, same-scope duplicates, so no merge is counted either."""
    sym.RS_HELD_COUNTS.clear()
    rows = sym.extract_rust_symbols(CFG_IF_SRC)
    assert rows == []
    assert sym.RS_HELD_COUNTS["rs_macro_body_held"] == 2
    assert sym.RS_HELD_COUNTS["rs_cfg_gated_duplicate_merged"] == 0


def test_a_macros_2_0_definition_draws_nothing_and_holds_its_body():
    sym.RS_HELD_COUNTS.clear()
    rows = sym.extract_rust_symbols(
        "pub macro m2($x:expr) { fn inside() {} }\nfn after() {}\n")
    names = {r["name"] for r in rows}
    assert names == {"after"}, sorted(names)
    assert sym.RS_HELD_COUNTS["rs_macro_body_held"] == 1


def test_macro_rules_own_cfg_attribute_is_captured_as_a_gate():
    rows = sym.extract_rust_symbols(
        "#[cfg(unix)]\nmacro_rules! m { () => {} }\n")
    by_name = {r["name"]: r for r in rows}
    assert by_name["m"]["kind"] == "macro"
    assert by_name["m"]["gates"] == ["#[cfg(unix)]"]


def test_two_ungated_macro_rules_redefinitions_stay_two_rows():
    sym.RS_HELD_COUNTS.clear()
    rows = sym.extract_rust_symbols(
        "macro_rules! dup { () => {} }\nmacro_rules! dup { ($x:expr) => {} }\n")
    dup_rows = [r for r in rows if r["name"] == "dup"]
    assert len(dup_rows) == 2, (
        "a legal macro_rules! redefinition was merged into one row: %r"
        % dup_rows)
    for row in dup_rows:
        assert "gates" not in row
    assert sym.RS_HELD_COUNTS["rs_cfg_gated_duplicate_merged"] == 0


def test_macro_export_with_an_argument_is_still_exported():
    rows = sym.extract_rust_symbols(
        "#[macro_export(local_inner_macros)]\nmacro_rules! m2 { () => {} }\n")
    by_name = {r["name"]: r for r in rows}
    assert by_name["m2"]["visibility"] == "pub"


# ===========================================================================
# impl headers -- code-view parsing, `for` across a comment/newline,
# an arrow inside a generic bound
# ===========================================================================

def test_an_arrow_inside_a_generic_bound_does_not_close_the_impl_generics_early():
    """`FnMut() -> FnVisitor<'s>` is a BOUND inside the impl's own leading
    `<...>` list; its arrow must not be read as closing that list."""
    src = (
        "impl<'s, F: FnMut() -> FnVisitor<'s>> ParallelVisitorBuilder<'s> "
        "for FnBuilder<F> {\n    fn build(&mut self) {}\n}\n"
    )
    rows = sym.extract_rust_symbols(src)
    by_name = {r["name"]: r for r in rows}
    assert "build" in by_name, sorted(by_name)
    row = by_name["build"]
    assert row["receiver"] == "FnBuilder", row
    assert row["trait"] == "ParallelVisitorBuilder", row


def test_a_for_inside_a_comment_after_the_receiver_does_not_split_the_header():
    rows = sym.extract_rust_symbols(
        "impl Foo // used for bar\n{ fn m(&self) {} }\n")
    by_name = {r["name"]: r for r in rows}
    assert "m" in by_name
    row = by_name["m"]
    assert row["receiver"] == "Foo", row
    assert "trait" not in row, row


def test_a_for_preceded_by_a_newline_still_splits_receiver_and_trait():
    rows = sym.extract_rust_symbols(
        "impl<T> Trait<T>\nfor Foo<T> { fn m(&self) {} }\n")
    by_name = {r["name"]: r for r in rows}
    assert "m" in by_name
    row = by_name["m"]
    assert row["receiver"] == "Foo", row
    assert row["trait"] == "Trait", row


# ===========================================================================
# Counts -- enum shifts, contextual-keyword false positives, `////`
# ===========================================================================

def test_a_bit_shift_in_an_enum_discriminant_does_not_corrupt_the_variant_count():
    """`1 << 0` spells two `<` with no closing `>` -- angle-tracked depth
    counting would stay inflated for the rest of the body and merge
    every variant after the first shift into one entry."""
    rows = sym.extract_rust_symbols(
        "enum Bits { A = 1 << 0, B = 1 << 1, C = 1 << 2, D = 1 << 3 }\n")
    by_name = {r["name"]: r for r in rows}
    assert by_name["Bits"]["variants_held"] == 4, by_name["Bits"]


def test_union_and_type_of_as_ordinary_identifiers_count_no_nested_items():
    """`union` and `type` are CONTEXTUAL keywords -- legal as ordinary
    identifiers everywhere but item position. A local named `union` and a
    call named `type_of` must not be read as item declarations."""
    sym.RS_HELD_COUNTS.clear()
    sym.extract_rust_symbols(
        "fn f() {\n    let mut union = vec![];\n    union.push(1);\n"
        "    type_of(1);\n}\n")
    assert sym.RS_HELD_COUNTS["rs_nested_item_held"] == 0


SHIFT_INITIALIZER_SRC = """\
pub(crate) const CAPACITY: usize = 64 * (1 << 10);
static MASK: u32 = 1 << 3;

pub(crate) enum Mode {
    Eager,
    Lazy,
}

pub fn after() {}
"""


def test_a_shift_in_a_const_or_static_initializer_hides_no_item_after_it():
    """A `<<` in an initializer is a shift, never a generic opener: the item
    still ends at its `;`, so the enum and the fn after it are read."""
    names = {r["name"] for r in sym.extract_rust_symbols(SHIFT_INITIALIZER_SRC)}
    assert {"CAPACITY", "MASK", "Mode", "after"} <= names, sorted(names)


#: (item source, the row it draws): a `<` or `<<` written in an expression inside the
#: header -- an array length after its `;`, or a const block in braces -- is no generic
#: bracket, so the header still ends at its `{` or `;`
EXPRESSION_ANGLE_SRCS = [
    ("static BUF: [u8; 1 << 4] = [0; 16];\n", "BUF"),
    ("const N: [u8; 1 << 2] = [0; 4];\n", "N"),
    ("fn read(buf: &mut [u8; 1 << 12]) -> usize { 0 }\n", "read"),
    ("fn g() -> [u8; 1 << 3] { [0; 8] }\n", "g"),
    ("impl<const N: usize> Foo<N> where Check<{ N < 8 }>: True { fn m(&self) {} }\n", "m"),
]


@pytest.mark.parametrize("source, own_row", EXPRESSION_ANGLE_SRCS, ids=[
    "static_array_length", "const_array_length", "parameter_array_length",
    "return_array_length", "where_const_block"])
def test_an_angle_in_an_array_length_or_const_block_hides_no_item_after_it(source, own_row):
    """The item's own row and the fn after it are both read: the angle written in the
    expression leaves no generic bracket open."""
    # the names of every row the source and a trailing fn draw
    names = {r["name"] for r in sym.extract_rust_symbols(source + "fn after() {}\n")}
    assert {own_row, "after"} <= names, sorted(names)


#: (item source, the row it draws): angles the header reads as generic brackets, or a
#: shift it already reads as one, beside the forms above
TYPE_ANGLE_SRCS = [
    ("fn f(x: [u8; 4 >> 1]) {}\n", "f"),
    ("const C: usize = 1 << 3;\n", "C"),
    ("struct S { data: [u8; 1 << 4] }\n", "S"),
    ("fn f() -> Vec<Vec<u8>> { Vec::new() }\n", "f"),
    ("fn f(x: Vec<<T as Iterator>::Item>) {}\n", "f"),
]


@pytest.mark.parametrize("source, own_row", TYPE_ANGLE_SRCS, ids=[
    "shift_right_in_array_length", "shift_in_initializer", "array_length_in_struct_body",
    "nested_generic_close", "nested_generic_open"])
def test_a_generic_or_shift_the_header_already_reads_keeps_every_row(source, own_row):
    """Generic brackets in a type, and shifts the header already reads as shifts, still
    end the header where they did: the item's row and the fn after it are drawn."""
    # the names of every row the source and a trailing fn draw
    names = {r["name"] for r in sym.extract_rust_symbols(source + "fn after() {}\n")}
    assert {own_row, "after"} <= names, sorted(names)


def test_a_header_that_never_closes_is_held_and_hides_nothing_after_it():
    """A header the scan cannot end -- here a generic list never closed -- holds its
    item, counts the hold, and resumes at the next line, so the fn after it is read."""
    sym.RS_HELD_COUNTS.clear()
    # the names of every row a never-closed struct header and a trailing fn draw
    names = {r["name"] for r in sym.extract_rust_symbols("struct Broken<T\nfn after() {}\n")}
    assert "after" in names, sorted(names)
    assert "Broken" not in names, sorted(names)
    assert sym.RS_HELD_COUNTS["rs_header_unterminated"] == 1


def test_four_slashes_is_not_a_doc_comment():
    rows = sym.extract_rust_symbols("//// not a doc\nfn c() {}\n")
    by_name = {r["name"]: r for r in rows}
    assert by_name["c"]["doc"] == "", by_name["c"]


def test_an_item_position_keyword_with_no_identifier_after_it_is_refused():
    sym.RS_HELD_COUNTS.clear()
    rows = sym.extract_rust_symbols("fn 123() {}\n")
    assert rows == []
    assert sym.RS_HELD_COUNTS["rs_name_refused"] == 1


# ===========================================================================
# An impl's own cfg joins its methods' gates
# ===========================================================================

SPLIT_CFG_IMPL_SRC = (
    "#[cfg(unix)]\n"
    "impl Foo {\n"
    "    fn a(&self) {}\n"
    "}\n"
    "#[cfg(windows)]\n"
    "impl Foo {\n"
    "    fn a(&self) {}\n"
    "}\n"
)


def test_same_method_in_two_cfg_gated_impl_blocks_merges_to_one_row():
    sym.RS_HELD_COUNTS.clear()
    rows = sym.extract_rust_symbols(SPLIT_CFG_IMPL_SRC)
    a_rows = [r for r in rows if r["name"] == "a"]
    assert len(a_rows) == 1, (
        "the impl's own cfg never reached its method, so the two sites "
        "were never recognized as the same declaration: %r" % a_rows)
    row = a_rows[0]
    assert row["kind"] == "method"
    assert row["receiver"] == "Foo"
    assert set(row["gates"]) == {"#[cfg(unix)]", "#[cfg(windows)]"}, row
    assert sym.RS_HELD_COUNTS["rs_cfg_gated_duplicate_merged"] == 1


def test_a_methods_own_cfg_precedes_its_impls_in_the_gates_list():
    rows = sym.extract_rust_symbols(
        "#[cfg(unix)]\nimpl Foo {\n    #[cfg(test)]\n    fn a(&self) {}\n}\n")
    by_name = {r["name"]: r for r in rows}
    assert by_name["a"]["gates"] == ["#[cfg(test)]", "#[cfg(unix)]"], by_name["a"]
