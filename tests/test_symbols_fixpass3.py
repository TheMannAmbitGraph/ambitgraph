"""False and killed-real JS/TS symbol shapes, each pinned by a fixture
(the set beside test_symbols_fixpass2.py's). THE PRODUCT LAW: a false
symbol pollutes the symbol inventory; a KILLED REAL symbol is just as
bad -- fail toward MISS, but never toward killing a real symbol either.

Fixtures are this suite's own (tests/fixtures/symbols/fixpass3_*), invented
samples of the SHAPE each test's docstring names.
"""

import pytest

from ambitgraph import symbols as sym

import _samples  # tests/_samples.py

#: the symbols family, its page samples under their page names
FIX = _samples.family("symbols")


def _read(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


# ===========================================================================
# _skip_generic_params treats "=>" as one indivisible token. Tracking only
# '<'/'>' depth, the '>' half of an "=>" token INSIDE a generic parameter
# list would close the list early; _looks_like_real_type_alias would then
# miss the alias's real "=" just past the list's true end and discard it as
# an import specifier. "=>" is skipped as a pair, never touching depth.
# ===========================================================================

@pytest.fixture(scope="module")
def generic_arrow_syms():
    return sym.extract_js_symbols(
        _read("fixpass3_generic_arrow_constraint.ts"))


def test_finding7_generic_constraint_with_arrow_type_still_emits(
        generic_arrow_syms):
    """A conditional type alias whose generic constraint is an arrow type,
    its body wrapped across lines (FirstArgument), emits on its own line."""
    by_name = {s["name"]: s for s in generic_arrow_syms}
    assert by_name["FirstArgument"]["kind"] == "type"
    assert by_name["FirstArgument"]["line"] == 11


def test_finding7_second_generic_constraint_with_arrow_type_still_emits(
        generic_arrow_syms):
    """A function type alias whose generic constraint is an arrow type
    (HandlerShape) emits."""
    by_name = {s["name"]: s for s in generic_arrow_syms}
    assert by_name["HandlerShape"]["kind"] == "type"


def test_finding7_generic_default_with_arrow_type_still_emits(
        generic_arrow_syms):
    """a generic DEFAULT (not just a constraint) that is itself an arrow
    function type -- `type Cb<T = () => void> = {...}`."""
    by_name = {s["name"]: s for s in generic_arrow_syms}
    assert by_name["Cb"]["kind"] == "type"


def test_finding7_plain_generic_constraint_control_still_works(
        generic_arrow_syms):
    """The `{}`-inside-a-generic-constraint/default shape (no arrow
    involved) must be completely unaffected by the "=>" pair skip."""
    names = {s["name"] for s in generic_arrow_syms}
    by_name = {s["name"]: s for s in generic_arrow_syms}
    assert by_name["Wrapper"]["kind"] == "interface"
    assert by_name["Props"]["kind"] == "type"
    assert "onPick" not in names        # still masked as an interface member
    assert "onClose" not in names       # still masked as a type member


# ===========================================================================
# _TS_DECLARE_MODULE_DECL carries the optional `export` prefix its sibling
# (_TS_NAMESPACE_DECL) has -- without it, `export declare module X { }`
# would not be masked.
# ===========================================================================

@pytest.fixture(scope="module")
def export_declare_module_syms():
    return sym.extract_js_symbols(
        _read("fixpass3_export_declare_module.ts"))


def test_finding8_export_declare_module_body_never_emits(
        export_declare_module_syms):
    names = {s["name"] for s in export_declare_module_syms}
    assert "Y" not in names


def test_finding8_export_declare_namespace_control_stays_masked(
        export_declare_module_syms):
    names = {s["name"] for s in export_declare_module_syms}
    assert "W" not in names


def test_finding8_real_top_level_declaration_control_still_emits(
        export_declare_module_syms):
    names = {s["name"] for s in export_declare_module_syms}
    assert "RealTopLevel" in names


# ===========================================================================
# Disclosure only: the type-alias check's fail-toward-miss guard (a
# `type NAME` not followed by "=" is discarded) carries a blind sentence.
# ===========================================================================

def test_finding9_blind_sentence_discloses_type_alias_discard_guard():
    assert any(
        "not immediately followed by" in s and "discarded" in s
        for s in sym.BLIND_SENTENCES
    ), sym.BLIND_SENTENCES
