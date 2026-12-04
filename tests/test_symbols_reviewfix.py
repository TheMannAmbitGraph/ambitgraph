"""False JS/TS symbol shapes, each pinned by a fixture. THE PRODUCT LAW:
a false symbol pollutes the scanned project's inventory — fail toward MISS.

Fixtures are this suite's own (tests/fixtures/symbols/reviewfix_*), invented samples of
the SHAPE each test's docstring names.
"""

import pytest

from ambitgraph import symbols as sym

import _samples  # tests/_samples.py

#: the symbols family, its page samples under their page names
FIX = _samples.family("symbols")


def _read(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


# ===========================================================================
# _JS_OBJ_PROP_ARROW must not fire inside a generic type ARGUMENT or a
# parameter-list's object TYPE annotation. Two grammar discriminators hold
# it there -- reject a property-arrow match whose nearest enclosing delimiter is
# "(" (a parameter list: parameters are "name: Type", never "name: value");
# reject a member terminated by ";" inside a "{}" (object-literal members
# are ","-separated; type members, named or anonymous, are ";"-terminated).
# ===========================================================================

@pytest.fixture(scope="module")
def type_position_syms():
    return sym.extract_js_symbols(_read("reviewfix_type_positions.tsx"))


def test_major1_generic_type_arg_member_arrow_never_emits(type_position_syms):
    """A component typed as `React.FC<{ onOpenDialog: () => any; ...;
    refresh: () => void; }>`."""
    names = {s["name"] for s in type_position_syms}
    assert "onOpenDialog" not in names
    assert "refresh" not in names


def test_major1_param_type_annotation_member_arrow_never_emits(type_position_syms):
    """A destructured constructor parameter's object TYPE annotation."""
    names = {s["name"] for s in type_position_syms}
    assert "fetch" not in names
    assert "save" not in names


def test_major1_real_object_literal_arrow_method_still_emits(type_position_syms):
    by_name = {s["name"]: s for s in type_position_syms}
    assert by_name["onClick"]["kind"] == "method"
    assert by_name["onHover"]["kind"] == "method"


# ===========================================================================
# _bounded_paren_capture returns truncated=True at the 8-line window, and
# the class-member guard must not consult text PAST that window (a "{"
# there is mis-read from inside the still-open, truncated argument list).
# A truncated capture is rejected outright, failing toward a miss.
# ===========================================================================

@pytest.fixture(scope="module")
def truncated_call_syms():
    return sym.extract_js_symbols(_read("reviewfix_truncated_calls.js"))


def test_major2_truncated_it_call_site_never_becomes_a_member(truncated_call_syms):
    """A test suite's `it("...", () => { ... >8 lines ... })` read as a
    class member named "it"."""
    names = {s["name"] for s in truncated_call_syms}
    assert "it" not in names
    assert "describe" not in names


def test_major2_truncated_call_site_never_becomes_a_member(truncated_call_syms):
    """A helper call `drawGrid(el, () => { ... >8 lines ... })`."""
    names = {s["name"] for s in truncated_call_syms}
    assert "drawGrid" not in names


def test_major2_real_short_function_declaration_still_emits(truncated_call_syms):
    names = {s["name"] for s in truncated_call_syms}
    assert "realFunction" in names


# ===========================================================================
# `class extends Image {` (an anonymous class EXPRESSION with no name of
# its own, sitting alone as a call argument) must not capture "extends" as
# if it were the class name. The captured name is guarded against reserved
# words; an anonymous class (with or without `export default`) is skipped,
# disclosed in BLIND_SENTENCES.
# ===========================================================================

@pytest.fixture(scope="module")
def class_extends_syms():
    return sym.extract_js_symbols(_read("reviewfix_class_extends.ts"))


def test_major3_anonymous_class_expression_yields_no_extends_symbol(
        class_extends_syms):
    """A test helper stubbing a global with `class extends Image {`."""
    names = {s["name"] for s in class_extends_syms}
    assert "extends" not in names


def test_major3_anonymous_default_export_class_yields_no_extends_symbol(
        class_extends_syms):
    names = [s["name"] for s in class_extends_syms if s["kind"] == "class"]
    assert "extends" not in names


def test_major3_real_named_class_still_emits(class_extends_syms):
    by_name = {s["name"]: s for s in class_extends_syms}
    assert by_name["RealNamed"]["kind"] == "class"


# ===========================================================================
# `namespace X {}` and `declare module "..." {}` bodies are never read, as
# the blind sentence about them states -- ambient declarations describe
# third-party APIs or a repo-wide augmentation, never a repo symbol. BOTH
# bodies are masked before every tier reads the text, not only the two
# arrow-property tiers.
#
# This fixture is a plain `.ts` file, not a `.d.ts` one: the
# SEPARATE `.d.ts` rule (every top-level declaration in a `.d.ts` file is
# itself ambient) would otherwise swallow this fixture's own "real
# top-level declarations still emit" control -- that control is testing a
# different thing entirely (the declare-block mask must not over-blank
# past its own span) and needs an ordinary, non-ambient file to prove it
# in. See test_symbols_fixpass2.py for the `.d.ts` rule's own tests.
# ===========================================================================

@pytest.fixture(scope="module")
def ambient_block_syms():
    return sym.extract_js_symbols(_read("reviewfix_ambient_blocks.ts"))


def test_major4_declare_module_function_bodies_never_emit(ambient_block_syms):
    """`declare module "tag-codec" { function encode(...); function
    decode(...); }` and its sibling module block."""
    names = {s["name"] for s in ambient_block_syms}
    assert "encode" not in names
    assert "decode" not in names
    assert "extract" not in names


def test_major4_declare_namespace_interface_bodies_never_emit(ambient_block_syms):
    """`declare namespace jest { interface Expect {...} interface
    Matchers {...} }`."""
    names = {s["name"] for s in ambient_block_syms}
    assert "Expect" not in names
    assert "Matchers" not in names


def test_major4_real_top_level_declarations_still_emit(ambient_block_syms):
    names = {s["name"] for s in ambient_block_syms}
    assert "TagEntry" in names            # top-level type, not ambient
    assert "CustomMatchers" in names      # top-level interface, not nested
    assert "realTopLevel" in names        # ordinary function after the blocks


# ===========================================================================
# An overload set merges by name to ONE symbol, and the surviving symbol
# points at the IMPLEMENTATION line, never the FIRST (bodyless) signature.
# No blind sentence may claim that each bodyless signature reads as its
# own symbol: the name-keyed merge means that never happens.
# ===========================================================================

def test_major5_overload_set_merges_to_one_symbol_at_implementation_line():
    syms = sym.extract_js_symbols(_read("reviewfix_overload.ts"))
    wraps = [s for s in syms if s["name"] == "wrap"]
    assert len(wraps) == 1
    assert wraps[0]["line"] == 8   # the implementation, not line 6 (1st overload)


# ===========================================================================
# The interface/type body mask must not anchor on the FIRST "{" after the
# declaration's name when that brace sits INSIDE the generic parameter
# list's own constraint/default (`interface Wrapper<T extends { id: string
# }> {...}`) rather than the real body: a balanced "<...>" section after
# the name is skipped before searching for the body brace.
# ===========================================================================

@pytest.fixture(scope="module")
def generic_mask_syms():
    return sym.extract_js_symbols(_read("reviewfix_generic_mask_escape.ts"))


def test_major6_generic_constraint_brace_is_not_the_mask_anchor(generic_mask_syms):
    names = {s["name"] for s in generic_mask_syms}
    assert "onPick" not in names
    by_name = {s["name"]: s for s in generic_mask_syms}
    assert by_name["Wrapper"]["kind"] == "interface"


def test_major6_generic_default_brace_is_not_the_mask_anchor(generic_mask_syms):
    """`type Props<P = {}> = {` -- the default value's own "{}" must not
    become the mask anchor."""
    names = {s["name"] for s in generic_mask_syms}
    assert "onClose" not in names
    by_name = {s["name"]: s for s in generic_mask_syms}
    assert by_name["Props"]["kind"] == "type"


def test_major6_multiline_generic_with_brace_constraint_survives(generic_mask_syms):
    """A multi-line `Tables<... | { schema: ... }, ...>` generic list --
    must not crash and the declaration itself must still be read by
    name."""
    by_name = {s["name"]: s for s in generic_mask_syms}
    assert by_name["Tables"]["kind"] == "type"


# ===========================================================================
# BLIND_SENTENCES is the shipped disclosure — it must name the
# class-field-arrow over-read, and blind sentence 2 must name the
# window./this./obj.-arrow-assignment + class-expression misses, not only
# the bare-identifier form.
# ===========================================================================

def test_minor7_class_field_arrow_over_read_is_disclosed_in_blind_sentences():
    assert any("class-field" in s or "class field" in s
              for s in sym.BLIND_SENTENCES), sym.BLIND_SENTENCES


def test_minor8_blind_sentence_2_names_window_this_obj_arrow_misses():
    s2 = sym.BLIND_SENTENCES[1]
    assert "window." in s2 and "this." in s2
    assert "const Foo = class Bar" in s2
