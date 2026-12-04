"""False and killed-real JS/TS symbol shapes, each pinned by a fixture.
THE PRODUCT LAW:
a false symbol pollutes the scanned inventory; a KILLED REAL symbol is
just as bad — fail toward MISS, but never toward a real symbol.

Fixtures are authored (tests/fixtures/symbols/fixpass2_*) as invented
samples of the SHAPE each test's docstring names.
"""
import pytest

from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory
from ambitgraph import symbols as sym

import _samples  # tests/_samples.py

#: the symbols family, its page samples under their page names
FIX = _samples.family("symbols")


def _read(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


# ===========================================================================
# Ambient blocks: _mask_ambient_blocks treats a block as ambient -- masks
# it -- ONLY when it is `declare namespace`, `declare module "..."`, or
# `declare global`. A PLAIN `namespace X {}` stays readable, so a real
# `export namespace Thread { ... }` in an ordinary .ts file keeps its
# exported members; a `declare global { }` block is masked like the other
# two forms, so its body declarations never read as false symbols. Every
# top-level declaration in a `.d.ts` file is ambient (the .d.ts rule).
# ===========================================================================

@pytest.fixture(scope="module")
def plain_namespace_syms():
    return sym.extract_js_symbols(_read("fixpass2_plain_namespace.ts"))


def test_finding1_plain_export_namespace_body_is_readable(plain_namespace_syms):
    """`export namespace Thread { export type Note = {...}; export type
    NoteLog = {...}; }` -- both members must emit, never masked."""
    by_name = {s["name"]: s for s in plain_namespace_syms}
    assert by_name["Note"]["kind"] == "type"
    assert by_name["NoteLog"]["kind"] == "type"


def test_finding1_plain_namespace_own_name_still_not_extracted(
        plain_namespace_syms):
    """the namespace WRAPPER's own name is never a symbol -- no tier's
    grammar treats "namespace" as a declaration keyword, readable body or
    not."""
    names = {s["name"] for s in plain_namespace_syms}
    assert "Thread" not in names


def test_finding1_declare_namespace_control_stays_masked(plain_namespace_syms):
    """control living in the SAME file: a `declare namespace jest {}`
    block must still be masked."""
    names = {s["name"] for s in plain_namespace_syms}
    assert "Expect" not in names


def test_finding1_real_top_level_declaration_still_emits(plain_namespace_syms):
    names = {s["name"] for s in plain_namespace_syms}
    assert "RealTopLevel" in names


def test_finding2_declare_global_body_never_emits():
    """`interface Window {...}` and `interface WindowEventMap {...}`
    augmented inside `declare global` -- the declarations inside the block
    must never read as symbols."""
    syms = sym.extract_js_symbols(_read("fixpass2_declare_global.ts"))
    names = {s["name"] for s in syms}
    assert "Window" not in names
    assert "WindowEventMap" not in names


def test_finding2_declare_global_control_real_decl_still_emits():
    syms = sym.extract_js_symbols(_read("fixpass2_declare_global.ts"))
    names = {s["name"] for s in syms}
    assert "realFunction" in names


def test_finding1_plain_module_decided_same_as_plain_namespace():
    """consistency: bare `module Foo {}` is read identically to bare
    `namespace Foo {}` --
    not ambient, body readable."""
    syms = sym.extract_js_symbols(_read("fixpass2_module_plain.ts"))
    by_name = {s["name"]: s for s in syms}
    assert by_name["Bar"]["kind"] == "type"


def test_finding1_dts_file_top_level_never_emits_directly():
    """the .d.ts rule, called directly (unit level): a project's own global
    declaration file with top-level `interface Window`/`HTMLElement`/
    `Document`/`Navigator`, a type alias and its own `CustomMatchers`
    interface -- none of these
    are wrapped in `declare`, only the FILE's own .d.ts-ness makes them
    ambient."""
    syms = sym.extract_js_symbols(
        _read("fixpass2_dts_ambient.d.ts"), is_dts=True)
    assert syms == []


def test_finding1_same_dts_text_WOULD_emit_if_not_flagged_as_dts():
    """control proving the .d.ts rule is doing the work (not some other
    masking accident) -- the identical text, read as an ordinary .ts file
    (is_dts=False, the default), emits normally."""
    syms = sym.extract_js_symbols(
        _read("fixpass2_dts_ambient.d.ts"))
    names = {s["name"] for s in syms}
    assert "Window" in names
    assert "CustomMatchers" in names


def test_finding1_dts_rule_wired_end_to_end_through_build_file_plane(tmp_path):
    """integration level: `Path(rel).suffix` alone can never see the ".d."
    in "global.d.ts" (it only ever returns the LAST suffix, ".ts") -- this
    proves the real production call path (build_file_plane -> rel.lower().
    endswith(".d.ts")) actually threads is_dts through, not just the
    direct-call unit tests above."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "global.d.ts").write_text(
        _read("fixpass2_dts_ambient.d.ts"), encoding="utf-8")
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    plane = sym.build_file_plane(root, inv["manifest"], cfg)
    row = next(f for f in plane["files"] if f["uid"] == "global.d.ts")
    assert row["symbols"] == []


def test_finding3_fix_does_not_rescue_declare_module_or_namespace():
    """sanity: the .d.ts rule and the declare-based ambient masking are
    independent mechanisms -- a `declare module`/`declare namespace`
    inside an ORDINARY (non-.d.ts) file must still be masked exactly as
    before (unaffected by is_dts, since is_dts defaults to False)."""
    syms = sym.extract_js_symbols(_read("reviewfix_ambient_blocks.ts"))
    names = {s["name"] for s in syms}
    assert {"encode", "decode", "extract", "Expect", "Matchers"} & names == set()
    assert {"TagEntry", "CustomMatchers", "realTopLevel"} <= names


# ===========================================================================
# Typed class fields: discriminator 2 (";"-terminated inside {}) must not
# reject a REAL typed class field whose type is a parenthesized function
# type: `handler: (e: Event) => void = (e) => { ... };`. A member whose ";"
# terminates a real "= value" assignment is a field, not a type member.
# ===========================================================================

@pytest.fixture(scope="module")
def typed_field_initializer_syms():
    return sym.extract_js_symbols(
        _read("fixpass2_typed_field_initializer.ts"))


def test_finding3_typed_field_with_parenthesized_function_type_emits(
        typed_field_initializer_syms):
    by_name = {s["name"]: s for s in typed_field_initializer_syms}
    assert by_name["handler"]["kind"] == "method"


def test_finding3_pure_type_member_control_still_rejected(
        typed_field_initializer_syms):
    """no initializer -- `onlyType: (x: string) => void;` is a genuine
    TYPE member and must still be rejected (this is the shape
    discriminator 2 exists to catch in the first place)."""
    names = {s["name"] for s in typed_field_initializer_syms}
    assert "onlyType" not in names


def test_finding3_untyped_field_arrow_control_still_emits(
        typed_field_initializer_syms):
    """control: `untypedHandler = (e) => {...};` -- a DIFFERENT tier
    (_JS_FIELD_ARROW, "="-triggered), never touched by discriminator 2 at
    all -- must be unaffected."""
    names = {s["name"] for s in typed_field_initializer_syms}
    assert "untypedHandler" in names


def test_finding3_typed_reference_field_control_still_emits(
        typed_field_initializer_syms):
    """control: `onClick: ClickHandler = (e) => {...};` -- also
    _JS_FIELD_ARROW (the type isn't itself a parenthesized function type,
    so the colon-triggered tier never fires here at all) -- must be
    unaffected."""
    names = {s["name"] for s in typed_field_initializer_syms}
    assert "onClick" in names


# ===========================================================================
# Parameter defaults (a disclosure, not a behaviour change): BLIND_SENTENCES
# must name the param-list rejection cost -- both discriminators, with the
# one real cost class (a parameter DEFAULT value that is itself an arrow
# function, such as a render helper's `warmCache`). The "= value"
# exception of discriminator 2 does NOT rescue this case (discriminator 1
# -- nearest enclosing "(" -- rejects it before discriminator 2 or its
# initializer exception ever runs).
# ===========================================================================

def test_finding4_param_default_arrow_still_missed_after_finding3_fix():
    """a render helper, renderSnapshot, whose `warmCache`/`makeSurface`
    are arrow-typed PARAMETER DEFAULTS, sitting inside the enclosing
    function's own "(" -- discriminator 1 rejects them before the
    "= value" exception for typed fields (which only ever runs inside
    discriminator 2) is reached."""
    syms = sym.extract_js_symbols(_read("fixpass2_param_default_arrow.ts"))
    names = {s["name"] for s in syms}
    assert "warmCache" not in names
    assert "makeSurface" not in names


def test_finding4_blind_sentence_names_the_param_list_rejection_cost():
    # the cost of the param-list rejection: a real parameter DEFAULT value
    # that is itself an arrow function is missed.
    assert any(
        "parameter DEFAULT value" in s and "missed" in s
        for s in sym.BLIND_SENTENCES
    ), sym.BLIND_SENTENCES


# ===========================================================================
# Anonymous classes: blind sentence 10 (anonymous class) must disclose
# that an anonymous class's MEMBERS still emit, orphaned -- a test
# helper's anonymous `class extends Image { constructor() {...} }`
# whose `constructor` still emits.
# ===========================================================================

def test_extra_ii_anonymous_class_members_still_emit_orphaned():
    syms = sym.extract_js_symbols(_read("reviewfix_class_extends.ts"))
    methods = [s for s in syms if s["kind"] == "method"]
    names = [s["name"] for s in methods]
    assert "constructor" in names          # from the anonymous `class
                                            # extends Image` in stubImage
    assert names.count("render") == 2      # the anonymous default-export
                                            # class's `render` AND
                                            # RealNamed's own
                                            # `render` -- cross-class, not
                                            # deduped (the overload merge
                                            # never crosses classes).


def test_extra_ii_blind_sentence_10_discloses_orphaned_members():
    s10 = next(s for s in sym.BLIND_SENTENCES
              if "anonymous class expression" in s)
    # the disclosure: an anonymous class's MEMBERS still emit, orphaned.
    assert "MEMBERS still emit" in s10 and "orphaned" in s10


# ===========================================================================
# Inline object arrows: a single-line object-literal arrow member
# (`mount({ onClick: () => {} })`) is never read -- a line-anchor
# limitation (every arrow-tier regex here is `(?m)^...`), disclosed in
# BLIND_SENTENCES.
# ===========================================================================

def test_extra_iii_inline_single_line_object_arrow_never_read():
    syms = sym.extract_js_symbols(_read("fixpass2_inline_object_arrow.ts"))
    by_line = {s["line"]: s["name"] for s in syms}
    names = {s["name"] for s in syms}
    assert names == {"onClick", "onHover"}     # only mount2's, never mount's
    assert all(line >= 8 for line in by_line)  # both from mount2's block


def test_extra_iii_blind_sentence_discloses_line_anchor_limitation():
    assert any(
        "line-anchored" in s and "mount(" in s
        for s in sym.BLIND_SENTENCES
    ), sym.BLIND_SENTENCES


# ===========================================================================
# Type-only specifiers: a TS type-only import/export SPECIFIER
# (`import { type Heading } from "./heading"`, written multi-line so the
# specifier sits alone on its own line) has the EXACT line-start shape
# `_TS_TYPE_DECL` looks for, and must not be misread as a real type alias
# (a multi-line import of two point types and a helper). A real
# type alias always carries "=" (TypeScript's own grammar has no other
# legal form); an import/export specifier never does.
# ===========================================================================

@pytest.fixture(scope="module")
def type_import_specifier_syms():
    return sym.extract_js_symbols(
        _read("fixpass2_type_import_specifier.ts"))


def test_finding6_multiline_import_type_specifier_never_emits(
        type_import_specifier_syms):
    names = {s["name"] for s in type_import_specifier_syms}
    assert "WorldSpot" not in names
    assert "ScreenSpot" not in names


def test_finding6_multiline_export_type_specifier_never_emits(
        type_import_specifier_syms):
    names = {s["name"] for s in type_import_specifier_syms}
    assert "ReExported" not in names


def test_finding6_real_type_alias_controls_still_emit(
        type_import_specifier_syms):
    by_name = {s["name"]: s for s in type_import_specifier_syms}
    assert by_name["RealAlias"]["kind"] == "type"
    assert by_name["GenericAlias"]["kind"] == "type"
