"""The regex-based JS/TS import-confirmed bare-name call-edge pass, and
five pinned conditions, each held by the tests that name it:
an anonymous default export never edges; an in-scope shadow is
refused and measured; a default export or import with no trailing
semicolon still binds; every resolver reads BLANKED text, so a
commented-out shape never binds; `extends` is never taken for a
default class's name.

Two layers, mirroring test_edges_pycalls.py exactly: (1) unit tests
directly on ambitgraph.jscalls (fast, precise -- proves the regex
extraction and the default-export resolver in isolation); (2) integration
tests on the real edges_artifact built from tests/fixtures/jscalls/, a
tree authored for this suite (never copied from a real corpus). The
default-export fixture matrix in Layer 1 holds the "must-never-emit"
shapes for anonymous/unreadable default exports; real corpora are never
suite fixtures.
"""
from pathlib import Path

import pytest

from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory
from ambitgraph import symbols, edges, jscalls

FIX = Path(__file__).parent / "fixtures" / "jscalls"


def _by(rows, **kv):
    for r in rows:
        if all(r.get(k) == v for k, v in kv.items()):
            return r
    return None


@pytest.fixture(scope="module")
def edges_artifact(tmp_path_factory):
    root = tmp_path_factory.mktemp("jscalls_repo")
    import shutil
    shutil.copytree(FIX, root, dirs_exist_ok=True)
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    sym_artifact = symbols.build_symbols_artifact(root, inv["manifest"], cfg)
    return edges.build_edges_artifact(root, sym_artifact, cfg)


# ===========================================================================
# Layer 1 -- ambitgraph.jscalls, unit-level
# ===========================================================================

def test_u01_named_import_binds_the_original_name_not_the_alias():
    facts = jscalls.extract_js_file_facts(
        'import { crossFileHelper as aliasedHelper } from "./helper_mod";\n',
        ".ts", 4)
    assert facts.import_bindings["aliasedHelper"] == {
        "spec": "./helper_mod", "orig_name": "crossFileHelper", "form": "named"}
    assert "crossFileHelper" not in facts.import_bindings


def test_u02_default_import_binding_carries_no_orig_name_yet():
    facts = jscalls.extract_js_file_facts(
        'import defaultHelperFn from "./default_target";\n', ".ts", 4)
    assert facts.import_bindings["defaultHelperFn"] == {
        "spec": "./default_target", "orig_name": None, "form": "default"}


def test_u03_require_destructure_binding_carries_the_real_property_name():
    facts = jscalls.extract_js_file_facts(
        'const { requireDestructureHelper } = require("./require_destructure_target");\n',
        ".ts", 4)
    assert facts.import_bindings["requireDestructureHelper"] == {
        "spec": "./require_destructure_target",
        "orig_name": "requireDestructureHelper", "form": "require_destructure"}


def test_u04_require_bare_binds_nothing():
    """A bare `const x = require(...)` is never chased for
    its export shape -- x is never recorded as a callable binding at all,
    the same "a plain `import X` binds nothing" precedent pycalls.py sets
    for Python."""
    facts = jscalls.extract_js_file_facts(
        'const requireBareHelper = require("./require_bare_target");\n'
        'function use() {\n  requireBareHelper();\n}\n', ".ts", 4)
    assert facts.import_bindings == {}
    assert ("requireBareHelper", 3) in facts.call_sites


def test_u05_namespace_import_binds_nothing():
    facts = jscalls.extract_js_file_facts(
        'import * as namespaceHelper from "./namespace_target";\n', ".ts", 4)
    assert facts.import_bindings == {}


def test_u06_type_only_clause_binds_nothing():
    facts = jscalls.extract_js_file_facts(
        'import type { typeOnlyHelper } from "./typeonly_target";\n', ".ts", 4)
    assert facts.import_bindings == {}


def test_u07_type_only_specifier_inside_a_mixed_clause_binds_nothing_but_its_sibling_does():
    facts = jscalls.extract_js_file_facts(
        'import { type typeOnlyHelper, realNamedHelper } from "./typeonly_target";\n',
        ".ts", 4)
    assert "typeOnlyHelper" not in facts.import_bindings
    assert facts.import_bindings["realNamedHelper"]["orig_name"] == "realNamedHelper"


def test_u08_dynamic_import_and_side_effect_import_bind_nothing():
    facts = jscalls.extract_js_file_facts(
        'import("./dynamic_target").then(() => {});\n'
        'import "./sideeffect_target";\n', ".ts", 4)
    assert facts.import_bindings == {}


def test_u09_attribute_call_never_becomes_a_call_site():
    facts = jscalls.extract_js_file_facts(
        'function use(obj) {\n'
        '  obj.attrOnlyHelper();\n'
        '  Obj.attrOnlyHelper(obj);\n'
        '}\n', ".ts", 4)
    assert facts.call_sites == []


def test_u10_call_site_below_min_name_len_excluded():
    facts = jscalls.extract_js_file_facts(
        'import { abc } from "./short_name_def";\nfunction use() {\n  abc(1);\n}\n',
        ".ts", 4)
    assert facts.call_sites == []
    assert "abc" in facts.import_bindings   # imports are never length-filtered


def test_u11_js_keyword_before_paren_never_a_call_site():
    facts = jscalls.extract_js_file_facts(
        'function use(x) {\n  if (x) {\n    return;\n  }\n}\n', ".ts", 4)
    assert facts.call_sites == []


def test_u12_r4_blanking_is_genuinely_active_not_a_noop():
    """A bare-name-shaped mention inside a `//` comment must never
    become a call site -- if blank_for_ext were ever invoked with a
    malformed (non-dotted) extension and silently no-op'd, this would see
    TWO call sites instead of one."""
    facts = jscalls.extract_js_file_facts(
        '// realCall() is fake\nrealCall();\n', ".ts", 4)
    assert facts.call_sites == [("realCall", 2)]


def test_u13_shadow_region_covers_the_parameter_scope_only():
    facts = jscalls.extract_js_file_facts(
        'function wrapper(shadowedFn) {\n'
        '  shadowedFn();\n'
        '}\n\n'
        'function outside() {\n'
        '  shadowedFn();\n'
        '}\n', ".ts", 4)
    regions = facts.shadow_regions["shadowedFn"]
    assert len(regions) == 1
    start, end = regions[0]
    assert start <= 2 <= end          # the call inside wrapper() falls in range
    assert not (start <= 6 <= end)    # the call inside outside() does not


def test_u14_control_flow_condition_never_mistaken_for_a_parameter_list():
    """An `if` condition is never mistaken for a parameter list
    (MIN_FONT_SIZE misread as a parameter of an `if` condition) -- a
    direct regression pin."""
    facts = jscalls.extract_js_file_facts(
        'function use(nextFontSize, MIN_FONT_SIZE) {\n'
        '  if (nextFontSize < MIN_FONT_SIZE) {\n'
        '    return;\n'
        '  }\n'
        '}\n', ".ts", 4)
    # MIN_FONT_SIZE genuinely IS a real parameter of use() -- but the `if`
    # condition line itself must not ALSO be read as a second, bogus
    # parameter-list match reusing the same paren-then-brace shape.
    starts = [s for s, _e in facts.shadow_regions.get("MIN_FONT_SIZE", [])]
    assert len(starts) == 1


# ===========================================================================
# Layer 1b -- default-export resolution: the fixture matrix, every row
# reproduced directly.
# ===========================================================================

def _resolved(src: str, ext: str = ".ts"):
    return jscalls.resolve_default_export_name(symbols.blank_for_ext(ext, src))


@pytest.mark.parametrize("src,expected_name", [
    ("export default function foo() {}", "foo"),
    ("export default async function bar() {}", "bar"),
    ("export default function* gen() {}", "gen"),
    ("export default class Baz {}", "Baz"),
    ("export default myThing;", "myThing"),
    # Optional semicolon -- prettier "semi": false style, a shape real
    # code uses.
    ("export default myThing", "myThing"),
    ("module.exports = handler;", "handler"),
])
def test_v7_default_export_binds(src, expected_name):
    name, how = _resolved(src)
    assert name == expected_name, f"{src!r} -> {name!r} (how={how})"


@pytest.mark.parametrize("src,label", [
    ("export default () => {};", "anonymous arrow"),
    ("export default function () {}", "anonymous fn"),
    ("export default class {}", "anonymous class"),
    # `extends` sits where a name would; must never bind to the
    # keyword -- an anonymous class-with-extends is refused, not bound.
    ("export default class extends Base {}", "anonymous class w/ extends"),
    ("export default { a: 1 };", "object literal"),
    ("export default 42;", "numeric literal"),
    ("export default new Foo();", "new expression"),
    ("module.exports = { a, b };", "CJS object"),
    # A naive "optional semicolon" widening, done with no further
    # guard, would also swallow a member/call/subscript expression (none
    # of which is a plain identifier reference).
    ("export default myThing.someProp;", "member expression"),
    ("export default factory();", "call expression"),
    ("export default arr[0];", "subscript expression"),
])
def test_v7_default_export_refused(src, label):
    name, how = _resolved(src)
    assert name is None, f"{label} ({src!r}) incorrectly bound to {name!r} (how={how})"


def test_r5_default_class_with_implements_also_never_binds_to_the_keyword():
    name, how = _resolved("export default class implements Iface {}")
    assert name is None


def test_r4_default_export_resolver_never_reads_a_commented_out_shape():
    """resolve_default_export_name must run on BLANKED text -- a
    comment containing a plausible-looking `export default X;` must never
    bind. (Real corpora may show no such divergence, but the guarantee
    belongs in the resolver's contract, not in the corpora's good luck.)"""
    raw = "// export default fakeName;\nexport default realName;\n"
    name, how = jscalls.resolve_default_export_name(symbols.blank_for_ext(".ts", raw))
    assert name == "realName"


# ===========================================================================
# Layer 2 -- the real edges_artifact (integration; edges.py aggregation)
# ===========================================================================

def test_i01_cross_file_import_confirmed_edge_is_emitted(edges_artifact):
    edge = _by(edges_artifact["calls"], caller_unit="caller_import.ts",
              callee_unit="helper_mod.ts")
    assert edge is not None
    assert edge["n_sites"] == 2
    assert edge["first_site"] == 4
    assert edge["via_symbols"] == ["crossFileHelper"]


def test_i02_aliased_import_resolves_to_the_original_definer(edges_artifact):
    edge = _by(edges_artifact["calls"], caller_unit="caller_alias.ts",
              callee_unit="helper_mod.ts")
    assert edge is not None
    assert edge["via_symbols"] == ["crossFileHelper"]   # never "aliasedHelper"


def test_i03_same_file_def_call_produces_no_edge_self_skip(edges_artifact):
    assert _by(edges_artifact["calls"], caller_unit="same_file.ts") is None
    resolved_uid, method, used_alias = edges.resolve_js_specifier(
        "./same_file", "same_file.ts",
        {"paths": {}, "base_url_uid": ""}, {"same_file.ts"})
    assert resolved_uid == "same_file.ts"


def test_i04_name_matching_a_real_unique_definer_but_never_bound_is_dropped(edges_artifact):
    """The general law the must-never-emit shapes are instances of: a
    real, globally-unique repo definer (unbound_def.ts's trulyUnbound)
    exists, but the caller never imports or defines it -- name-match-
    without-binding."""
    assert _by(edges_artifact["calls"], caller_unit="unbound_caller.ts") is None
    # companion: prove trulyUnbound is a REAL repo-unique definer, so the
    # negative result above is "correctly refused a real target", not
    # vacuously true because no such definer exists anywhere.
    raw = (FIX / "unbound_def.ts").read_text(encoding="utf-8")
    syms = symbols.extract_js_symbols(raw)
    assert any(s["name"] == "trulyUnbound" and s["kind"] == "function" for s in syms)


def test_i05_ambiguous_name_dropped_even_with_a_correct_import(edges_artifact):
    assert _by(edges_artifact["calls"], caller_unit="ambig_caller.ts") is None
    assert "ambiguousHelper" in edges_artifact["coverage"]["ambiguous_sample"] \
        or edges_artifact["coverage"]["ambiguous_names"] >= 1


def test_i06_attribute_calls_never_produce_an_edge_even_when_imported_and_unique(edges_artifact):
    assert _by(edges_artifact["calls"], caller_unit="attr_caller.ts") is None
    facts = jscalls.extract_js_file_facts(
        (FIX / "attr_caller.ts").read_text(encoding="utf-8"), ".ts", 4)
    assert "attrOnlyHelper" in facts.import_bindings
    assert facts.call_sites == []


def test_i07_method_in_definer_pool_makes_a_module_function_name_ambiguous(edges_artifact):
    """The law's core claim, the same as the Python call lane's: the JS
    definer-AMBIGUITY pool must include class methods (and object-literal
    method-shorthand properties), because a bare name colliding with ANY
    method anywhere is ambiguous -- func_definer.ts's module-level
    methodClash is a valid, correctly-imported target for method_caller.ts
    and is STILL dropped, because method_definer.ts's class method of the
    same name makes it repo-ambiguous."""
    assert _by(edges_artifact["calls"], caller_unit="method_caller.ts") is None


def test_i08_call_site_below_min_call_name_len_never_edges(edges_artifact):
    assert _by(edges_artifact["calls"], caller_unit="short_name_caller.ts") is None


def test_i09_relative_import_in_a_subdirectory_resolves(edges_artifact):
    edge = _by(edges_artifact["calls"], caller_unit="pkg/relative_caller.ts",
              callee_unit="pkg/sibling_target.ts")
    assert edge is not None
    assert edge["via_symbols"] == ["relHelper"]


# ===========================================================================
# The must-never-emit shapes -- every drop class in the blind sentence,
# each proven against a real edges_artifact, not just the unit layer.
# ===========================================================================

def test_m01_default_import_to_a_named_function_default_export_edges(edges_artifact):
    edge = _by(edges_artifact["calls"], caller_unit="default_caller.ts",
              callee_unit="default_target.ts")
    assert edge is not None
    assert edge["via_symbols"] == ["defaultHelperFn"]


def test_m02_default_import_to_a_class_never_edges(edges_artifact):
    """The definer-TARGET pool holds function-kind entries only -- a
    default-exported CLASS resolves a real name (the keyword and anonymous
    guards both work), but that name is never a valid resolution target."""
    assert _by(edges_artifact["calls"], caller_unit="default_class_caller.ts") is None


def test_m03_r1_anonymous_default_export_never_edges(edges_artifact):
    """The largest single default-form refusal class -- an anonymous
    default export has no name to resolve to."""
    assert _by(edges_artifact["calls"], caller_unit="default_anonymous_caller.ts") is None


def test_m04_r3_semicolonless_default_ident_edges(edges_artifact):
    """A real-world shape: a default
    import/export pair with NO trailing semicolon on either side (prettier
    "semi": false) must still bind and edge."""
    edge = _by(edges_artifact["calls"], caller_unit="default_semicolonless_caller.ts",
              callee_unit="default_semicolonless_target.ts")
    assert edge is not None
    assert edge["via_symbols"] == ["semicolonlessHelper"]


def test_m05_r5_default_class_extends_never_binds_to_the_keyword(edges_artifact):
    """`export default class extends Base {}` must never be treated
    as if `extends` were the class's own name."""
    assert _by(edges_artifact["calls"], caller_unit="default_class_extends_caller.ts") is None


def test_m06_default_export_of_a_member_expression_never_edges(edges_artifact):
    assert _by(edges_artifact["calls"], caller_unit="default_member_expr_caller.ts") is None


def test_m07_require_destructure_edges(edges_artifact):
    edge = _by(edges_artifact["calls"], caller_unit="require_destructure_caller.ts",
              callee_unit="require_destructure_target.ts")
    assert edge is not None
    assert edge["via_symbols"] == ["requireDestructureHelper"]


def test_m08_bare_require_assignment_never_edges_drop_class_5(edges_artifact):
    """Even though require_bare_target.ts genuinely,
    uniquely defines requireBareHelper as a function, the caller's bare
    `const x = require(...)` binding is never chased for its export
    shape -- refused by name-match-without-binding, the same law as an
    unbound call, never a name-match fallback."""
    assert _by(edges_artifact["calls"], caller_unit="require_bare_caller.ts") is None


def test_m09_namespace_import_used_as_a_bare_call_never_edges(edges_artifact):
    assert _by(edges_artifact["calls"], caller_unit="namespace_caller.ts") is None


def test_m10_type_only_import_never_edges(edges_artifact):
    assert _by(edges_artifact["calls"], caller_unit="typeonly_caller.ts") is None


def test_m11_type_only_specifier_in_a_mixed_clause_never_edges_its_sibling_does(edges_artifact):
    edge = _by(edges_artifact["calls"], caller_unit="typeonly_mixed_caller.ts")
    assert edge is not None
    assert edge["via_symbols"] == ["realNamedHelper"]
    assert edge["n_sites"] == 1   # only realNamedHelper() edges; typeOnlyHelper() refused


def test_m12_jsx_component_tag_never_edges(edges_artifact):
    assert _by(edges_artifact["calls"], caller_unit="jsx_caller.tsx") is None


def test_m13_bound_name_passed_by_reference_never_edges(edges_artifact):
    assert _by(edges_artifact["calls"], caller_unit="value_not_called_caller.ts") is None


def test_m14_barrel_reexport_beyond_one_hop_never_edges(edges_artifact):
    """Only one import hop is ever followed: barrel_index.ts RE-EXPORTS
    barrelRealThing from barrel_real_def.ts rather than defining it --
    the import's resolved target (barrel_index.ts) disagrees with the
    name's real repo-unique definer (barrel_real_def.ts), so it is
    refused, never chased a second hop."""
    assert _by(edges_artifact["calls"], caller_unit="barrel_caller.ts") is None


def test_m15_tsconfig_path_alias_resolves_and_edges(edges_artifact):
    """A tsconfig path alias resolves and its call edges are drawn."""
    edge = _by(edges_artifact["calls"], caller_unit="alias_caller.ts",
              callee_unit="src/lib/aliased_target.ts")
    assert edge is not None
    assert edge["via_symbols"] == ["aliasedFn"]


def test_m16_r2_in_scope_shadow_never_edges_the_same_name_elsewhere_still_does(edges_artifact):
    """In-scope shadowing is REFUSED and MEASURED, not merely
    disclosed. shadow_caller.ts calls shadowedFn() twice -- once inside a
    function whose own parameter shadows the import (must never edge),
    once outside any such scope (must edge normally)."""
    edge = _by(edges_artifact["calls"], caller_unit="shadow_caller.ts",
              callee_unit="shadow_target.ts")
    assert edge is not None
    assert edge["n_sites"] == 1        # only the outside() call site
    assert edge["first_site"] == 8     # outside()'s call line, not wrapper()'s
    assert edges_artifact["coverage"]["js_shadow_scope_refused"] >= 1


def test_m17_r4_comment_and_string_mentions_never_manufacture_extra_sites(edges_artifact):
    """A name mentioned inside a `//` comment or inside a string literal
    like `describe("parseClipboard()", ...)` is a false edge in waiting --
    the real call below must be the ONLY site counted, never 2 or 3."""
    edge = _by(edges_artifact["calls"], caller_unit="comment_string_caller.ts",
              callee_unit="comment_string_target.ts")
    assert edge is not None
    assert edge["n_sites"] == 1
    assert edge["first_site"] == 5


# ===========================================================================
# False-edge shapes: an import statement inside a template literal, a
# semicolon-less import, and further shapes, each pinned so that a
# regression cannot survive green.
# ===========================================================================

def test_f1_import_statement_inside_a_template_literal_never_binds(edges_artifact):
    """A codegen template literal containing `import { renderThing }
    from "./f1_real"` as literal STRING TEXT must never be read as a real
    import statement -- comments_blanked (which KEEPS string content, the
    payload extract_imports needs for a REAL spec) lets this match when
    nothing else guards it. f1_caller.ts's only real `renderThing` is its own local
    arrow, never f1_real.ts's export."""
    assert _by(edges_artifact["calls"], caller_unit="f1_caller.ts") is None
    # companion: prove f1_real.ts's renderThing is a REAL repo-unique
    # definer, so the negative result is "correctly refused a real
    # target inside a string", not vacuous.
    raw = (FIX / "f1_real.ts").read_text(encoding="utf-8")
    syms = symbols.extract_js_symbols(raw)
    assert any(s["name"] == "renderThing" and s["kind"] == "function" for s in syms)


def test_f2_semicolonless_side_effect_import_never_swallows_a_following_reexport(edges_artifact):
    """`import "./styles.css"` (no semicolon) immediately followed by
    `export { mapThing } from "./f2_real"` must never bind `mapThing` as
    a named import -- a re-export creates NO local binding at all, and
    a clause pattern with no quote guard swallows across the
    statement boundary and misread it as one. f2_caller.ts's own local
    `mapThing` handles its real call; the caller has NO import binding
    for that name at all, so it must never even reach resolution."""
    assert _by(edges_artifact["calls"], caller_unit="f2_caller.ts") is None
    facts = jscalls.extract_js_file_facts(
        (FIX / "f2_caller.ts").read_text(encoding="utf-8"), ".ts", 4)
    assert "mapThing" not in facts.import_bindings
    # companion: prove f2_real.ts's mapThing is a REAL repo-unique
    # definer too, so this is "correctly refused", not vacuous.
    raw = (FIX / "f2_real.ts").read_text(encoding="utf-8")
    syms = symbols.extract_js_symbols(raw)
    assert any(s["name"] == "mapThing" and s["kind"] == "function" for s in syms)


def test_obs2_static_import_never_matches_across_a_quote_boundary():
    """The quote guard is redundant
    with the span cross-check (_is_real) -- nothing would notice if it
    were removed, since the span check alone already catches the
    semicolon-less repro shape by a different route. Bound here directly against the
    compiled regex, calling neither _is_real nor _at_statement_position
    at all: a semicolon-less side-effect import immediately followed by
    a quoted re-export (the exact repro shape) must never match
    _STATIC_IMPORT in the first place -- the quote guard on the clause
    body is what stops it, independent of any downstream cross-check."""
    text = 'import "./styles.css"\nexport { mapThing } from "./f2_real"\n'
    assert jscalls._STATIC_IMPORT.search(text) is None


def test_obs2_neither_import_regex_ever_captures_a_quote_in_its_clause_or_binder():
    """The general property behind the specific case above: fed
    text engineered so a quote character sits inside what a quote-blind
    clause/binder scan would capture, the compiled regex either finds no
    match there at all, or its own clause/binder group never contains a
    quote character -- called directly against _STATIC_IMPORT and
    _CONST_REQUIRE, no blanking, no cross-check function involved."""
    m = jscalls._STATIC_IMPORT.search(
        'import "./styles.css"\nexport { mapThing } from "./f2_real"\n')
    if m:
        assert not set(m.group("clause")) & set("'\"`")

    m2 = jscalls._CONST_REQUIRE.search('const { a } = "}" + require("./x")\n')
    if m2:
        assert not set(m2.group("binder")) & set("'\"`")


def test_f3a_default_export_only_inside_a_comment_never_binds(edges_artifact):
    """Integration proof at the edges.py layer, bound to its mutation (not
    just jscalls.resolve_default_export_name in isolation): the target's
    `export default commentedDefaultFn` sits only inside a `//` comment
    -- edges.py's own default-export blanking call must refuse it."""
    assert _by(edges_artifact["calls"], caller_unit="f3_caller.ts") is None


def test_f3b_tsx_caller_binds_a_default_export_from_a_ts_target(edges_artifact):
    """A .tsx caller resolving a default import from a .ts target
    -- edges.py's default-export resolver must use the TARGET's own
    extension (never the caller's) when blanking the target's text."""
    edge = _by(edges_artifact["calls"], caller_unit="f3b_caller.tsx",
              callee_unit="f3b_target.ts")
    assert edge is not None
    assert edge["via_symbols"] == ["tsxTargetDefaultFn"]


def test_f4_name_existing_only_as_a_class_method_never_binds(edges_artifact):
    """Integration proof bound to its mutation: classOnlyMethod exists in
    f4_target.ts ONLY as a class method (never a module-level function)
    -- build_js_definer_maps' definer_target pool must stay function-kind
    only, so this call is refused, never resolved to a method."""
    assert _by(edges_artifact["calls"], caller_unit="f4_caller.ts") is None
    raw = (FIX / "f4_target.ts").read_text(encoding="utf-8")
    syms = symbols.extract_js_symbols(raw)
    kinds = {s["kind"] for s in syms if s["name"] == "classOnlyMethod"}
    assert kinds == {"method"}


def test_f5_import_inside_a_nested_template_literal_never_binds(edges_artifact):
    """An import spelled in a template literal that stands inside another
    template literal's `${...}` --
    `` `outer ${`inner import { nThetaFn } from "./f5_target"`} end` `` --
    binds nothing. f5_caller.ts's only real nThetaFn is its own local arrow,
    never f5_target.ts's export.

    Two independent guards hold this. The blanker reads the outer literal as
    one string, so the code view blanks it and the span cross-check discards
    the clause; and the clause does not sit at a statement position. Either
    alone keeps this test green, so it does not tell them apart:
    test_wb10_a_multiline_clause_in_a_nested_template_literal_is_text is the
    one the blanker alone decides."""
    assert _by(edges_artifact["calls"], caller_unit="f5_caller.ts") is None
    # companion: prove f5_target.ts's nThetaFn is a REAL repo-unique
    # definer, so the negative result is not vacuous.
    raw = (FIX / "f5_target.ts").read_text(encoding="utf-8")
    syms = symbols.extract_js_symbols(raw)
    assert any(s["name"] == "nThetaFn" and s["kind"] == "function" for s in syms)


def test_extra3_unreadable_js_file_is_counted_never_silent(tmp_path):
    """Mirrors the Python call lane's parse_errors idiom for a Python
    parse failure -- a JS/TS file this pass could not READ (an OSError,
    never a genuinely empty file) must be counted, never silently
    contribute nothing. Exercised directly against _collect_js_facts
    (bypassing a real inventory scan, which would never list a uid that
    does not exist on disk) -- a FileNotFoundError is a real OSError
    subclass, portable across platforms, unlike a permissions trick."""
    (tmp_path / "real.ts").write_text(
        "export function realFn() { return 1; }\n", encoding="utf-8")
    files = [
        {"lang": "js", "uid": "real.ts", "symbols": []},
        {"lang": "js", "uid": "missing.ts", "symbols": []},
    ]
    facts, unreadable = edges._collect_js_facts(files, tmp_path, cache=None)
    assert unreadable == ["missing.ts"]
    assert "real.ts" in facts
    assert "missing.ts" not in facts


def test_extra3_genuinely_empty_js_file_is_never_miscounted_as_unreadable(tmp_path):
    """Companion to the test above: a real, empty (0-byte) file reads as
    "" with NO exception -- it must never be miscounted as unreadable."""
    (tmp_path / "empty.ts").write_text("", encoding="utf-8")
    files = [{"lang": "js", "uid": "empty.ts", "symbols": []}]
    facts, unreadable = edges._collect_js_facts(files, tmp_path, cache=None)
    assert unreadable == []
    assert "empty.ts" in facts


def test_extra3_coverage_carries_the_js_unreadable_files_field(edges_artifact):
    assert edges_artifact["coverage"]["js_unreadable_files"] == 0
    assert edges_artifact["coverage"]["js_unreadable_file_list"] == []


# ===========================================================================
# The blind sentence -- the JS call lane's additions
# ===========================================================================

def test_b01_blind_sentence_names_the_ce2_js_law(edges_artifact):
    blind = " ".join(edges_artifact["coverage"]["blind"])
    low = blind.lower()
    assert "JavaScript" in blind
    assert "bare-name call site is read the same way" in low
    assert "tsconfig" in low
    assert "anonymous default export" in low
    assert "shadow" in low
    assert "jsx" in low
    assert "barrel" in low
    assert "template-literal" in low
    assert "class instantiation" in low or "instantiation" in low
    import re
    assert re.search(r"\d{1,3}(?:,\d{3})+", blind) is None   # classes, never counts


def test_b02_coverage_carries_the_js_shadow_scope_refused_field(edges_artifact):
    assert "js_shadow_scope_refused" in edges_artifact["coverage"]
    assert isinstance(edges_artifact["coverage"]["js_shadow_scope_refused"], int)


# ===========================================================================
# Three more grammars -- re-export, dynamic import, side-effect import -- at the
# jscalls unit layer. Same two-view guard discipline as the
# import-binding tests in Layer 1 above; each new grammar gets its own
# overrun pin (grammar text sitting inside a real string must
# produce NOTHING).
# ===========================================================================

def test_w01_star_reexport_is_recorded():
    facts = jscalls.extract_js_file_facts(
        'export * from "./starReexportTarget";\n', ".ts", 4)
    assert facts.reexports == (
        {"spec": "./starReexportTarget", "names": "*",
         "type_only": False, "line": 1},)


def test_w02_named_reexport_with_alias_records_orig_and_exported_as():
    facts = jscalls.extract_js_file_facts(
        'export { origReexportName as aliasReexportName } '
        'from "./namedReexportTarget";\n', ".ts", 4)
    assert facts.reexports == (
        {"spec": "./namedReexportTarget",
         "names": (("origReexportName", "aliasReexportName"),),
         "type_only": False, "line": 1},)


def test_w03_export_type_from_is_marked_type_only_but_still_emitted():
    """A re-export is a DECLARATION, true regardless of runtime
    callability -- unlike an import BINDING, a type-only
    re-export is never dropped, only marked."""
    facts = jscalls.extract_js_file_facts(
        'export type { ReexportedType } from "./typeReexportTarget";\n',
        ".ts", 4)
    assert facts.reexports == (
        {"spec": "./typeReexportTarget",
         "names": (("ReexportedType", "ReexportedType"),),
         "type_only": True, "line": 1},)


def test_w04_multiple_names_in_one_named_reexport_clause():
    facts = jscalls.extract_js_file_facts(
        'export { firstReexportName, secondReexportName as secondAlias } '
        'from "./multiReexportTarget";\n', ".ts", 4)
    assert facts.reexports[0]["names"] == (
        ("firstReexportName", "firstReexportName"),
        ("secondReexportName", "secondAlias"))


def test_w05_a_per_name_type_prefix_inside_a_plain_clause_still_parses():
    facts = jscalls.extract_js_file_facts(
        'export { plainReexportName, type OnlyTypeReexportName } '
        'from "./mixedReexportTarget";\n', ".ts", 4)
    assert facts.reexports[0]["names"] == (
        ("plainReexportName", "plainReexportName"),
        ("OnlyTypeReexportName", "OnlyTypeReexportName"))
    assert facts.reexports[0]["type_only"] is False   # only the whole-
                                                       # clause form sets this


def test_w06_dynamic_import_with_a_literal_specifier_is_recorded():
    facts = jscalls.extract_js_file_facts(
        'const p = import("./dynamicLiteralTarget");\n', ".ts", 4)
    assert facts.dynamic_imports == (("./dynamicLiteralTarget", 1),)
    assert facts.dynamic_imports_refused == 0


def test_w07_dynamic_import_wrapped_in_next_dynamic_reads_the_inner_literal():
    facts = jscalls.extract_js_file_facts(
        'const C = dynamic(() => import("./nextDynamicWrappedTarget"));\n',
        ".ts", 4)
    assert facts.dynamic_imports == (("./nextDynamicWrappedTarget", 1),)


def test_w08_dynamic_import_wrapped_in_react_lazy_reads_the_inner_literal():
    facts = jscalls.extract_js_file_facts(
        'const C = React.lazy(() => import("./reactLazyWrappedTarget"));\n',
        ".ts", 4)
    assert facts.dynamic_imports == (("./reactLazyWrappedTarget", 1),)


def test_w09_dynamic_import_with_a_variable_argument_is_refused_never_guessed():
    facts = jscalls.extract_js_file_facts(
        'const modulePathVar = "./whatever";\n'
        'const p = import(modulePathVar);\n', ".ts", 4)
    assert facts.dynamic_imports == ()
    assert facts.dynamic_imports_refused == 1


def test_w10_dynamic_import_with_a_template_interpolation_is_refused():
    facts = jscalls.extract_js_file_facts(
        'const p = import(`./dyn/${dynamicSegment}`);\n', ".ts", 4)
    assert facts.dynamic_imports == ()
    assert facts.dynamic_imports_refused == 1


def test_w10b_dynamic_import_with_import_attributes_reads_the_literal():
    # an ES2025
    # import-attributes call has a literal specifier but a trailing
    # `, {...}` clause before the closing paren -- it is read as a
    # literal, never counted non-literal and refused under the WRONG
    # disclosed reason ("not a literal string" is false for this shape).
    facts = jscalls.extract_js_file_facts(
        'const p = import("./attrTarget", { with: { type: "json" } });\n',
        ".ts", 4)
    assert facts.dynamic_imports == (("./attrTarget", 1),)
    assert facts.dynamic_imports_refused == 0


def test_w10c_dynamic_import_across_a_newline_before_the_call_paren():
    # a newline
    # between `import` and `(` is read: `import\n("./x")` matching
    # neither the literal nor the ANY regex would produce no edge and no
    # refusal (silent, against the lane's own "never silence" law).
    facts = jscalls.extract_js_file_facts(
        'const p = import\n("./nlTarget");\n', ".ts", 4)
    assert facts.dynamic_imports == (("./nlTarget", 1),)
    assert facts.dynamic_imports_refused == 0


def test_w11_side_effect_import_binds_nothing_but_is_recorded():
    facts = jscalls.extract_js_file_facts(
        'import "./sideEffectPolyfillTarget";\n', ".ts", 4)
    assert facts.sideeffect_imports == (("./sideEffectPolyfillTarget", 1),)
    assert facts.import_bindings == {}


def test_w12_binding_line_is_recorded_separately_from_the_binding_dict():
    """import_binding_lines is a SEPARATE field from import_bindings
    (never a 4th key inside it) -- u01-u03 above pin an exact dict== on
    {"spec","orig_name","form"} and would break if this were folded in."""
    facts = jscalls.extract_js_file_facts(
        'import { lineTrackedHelper } from "./line_tracked_target";\n',
        ".ts", 4)
    assert facts.import_bindings["lineTrackedHelper"] == {
        "spec": "./line_tracked_target", "orig_name": "lineTrackedHelper",
        "form": "named"}
    assert facts.import_binding_lines["lineTrackedHelper"] == 1


# ── Overrun pins: each new grammar's text, sitting inside a real
# string, must produce NOTHING -- the same overrun class, applied to the three
# grammars above. The outer literal uses single quotes so the double-quoted "import
# path" text inside it is ordinary character data, not a real spec. ──────

def test_w13_overrun_pin_reexport_text_inside_a_string_produces_nothing():
    facts = jscalls.extract_js_file_facts(
        '''const codeSample = 'export { overrunFakeExport } from "./overrunFakeTarget";';\n''',
        ".ts", 4)
    assert facts.reexports == ()


def test_w14_overrun_pin_star_reexport_text_inside_a_string_produces_nothing():
    facts = jscalls.extract_js_file_facts(
        '''const codeSample = 'export * from "./overrunFakeStarTarget";';\n''',
        ".ts", 4)
    assert facts.reexports == ()


def test_w15_overrun_pin_dynamic_import_text_inside_a_string_produces_nothing():
    facts = jscalls.extract_js_file_facts(
        '''const codeSample = 'import("./overrunFakeDynamicTarget")';\n''',
        ".ts", 4)
    assert facts.dynamic_imports == ()
    assert facts.dynamic_imports_refused == 0


def test_w16_overrun_pin_side_effect_import_text_inside_a_string_produces_nothing():
    facts = jscalls.extract_js_file_facts(
        '''const codeSample = 'import "./overrunFakeSideEffectTarget";';\n''',
        ".ts", 4)
    assert facts.sideeffect_imports == ()


def test_w16b_overrun_pin_side_effect_import_on_its_own_line_inside_a_template():
    # The single-line overrun pin above covers a SINGLE-LINE fake (the
    # outer `= '...'` text before it
    # gives _stmt_position a real non-space character to reject on) --
    # it does not exercise the two-view guard.
    # A fake `import "./x";` sitting on ITS OWN LINE inside a template
    # literal has NOTHING before it on that line once the template is
    # blanked, so only the two-view guard -- not _stmt_position -- can
    # reject it. A monkeypatch of _two_view_real -> True here makes the
    # test fail; disabling _stmt_position alone does not.
    facts = jscalls.extract_js_file_facts(
        'const codeSample = `\n'
        'import "./overrunFakeSideEffectOwnLineTarget";\n'
        '`;\n', ".ts", 4)
    assert facts.sideeffect_imports == ()


def test_w16c_a_real_side_effect_import_after_other_statements_still_binds():
    # companion to the own-line overrun pin above: the two-view guard must
    # not cost the ordinary case its own detection -- a real side-effect
    # import is still real code, not string content, regardless of what
    # statements precede it.
    facts = jscalls.extract_js_file_facts(
        'const unrelated = 1;\n'
        'import "./realSideEffectAfterOtherCodeTarget";\n', ".ts", 4)
    assert facts.sideeffect_imports == (
        ("./realSideEffectAfterOtherCodeTarget", 2),)


# ── exported_names -- direct/functional and bare-list export coverage,
# plus the overrun-pin class extended to this extractor too. ──────────

def test_w17_exported_names_covers_function_class_and_var_declarations():
    facts = jscalls.extract_js_file_facts(
        'export function w17Fn() {}\n'
        'export class W17Class {}\n'
        'export const w17Const = 1;\n'
        'function w17PrivateFn() {}\n',
        ".ts", 4)
    assert facts.exported_names == frozenset(
        {"w17Fn", "W17Class", "w17Const"})


def test_w18_exported_names_bare_list_uses_the_export_facing_alias():
    facts = jscalls.extract_js_file_facts(
        'const w18Local = 1;\n'
        'function w18Other() {}\n'
        'export { w18Local as w18Public, w18Other };\n',
        ".ts", 4)
    assert facts.exported_names == frozenset({"w18Public", "w18Other"})


def test_w19_exported_names_never_includes_a_default_export():
    # a default import's original identifier is a different lookup
    # entirely, out of scope for the named/CJS-destructured trace
    # exported_names backs.
    facts = jscalls.extract_js_file_facts(
        'export default function w19DefaultFn() {}\n', ".ts", 4)
    assert facts.exported_names == frozenset()


def test_w20_exported_names_bare_list_never_collides_with_a_from_clause_reexport():
    # `export { a } from 'm'` is the re-export grammar (a re-export,
    # tracked separately in facts.reexports) -- the bare-list regex's
    # negative lookahead must never also treat it as a direct export of
    # a local symbol named `a` this file does not itself define.
    facts = jscalls.extract_js_file_facts(
        'export { w20ReexportedName } from "./w20_target";\n', ".ts", 4)
    assert facts.exported_names == frozenset()
    assert len(facts.reexports) == 1


def test_w21_overrun_pin_exported_function_text_inside_a_string_produces_nothing():
    facts = jscalls.extract_js_file_facts(
        'const codeSample = `\n'
        'export function w21OverrunFakeFn() {}\n'
        '`;\n', ".ts", 4)
    assert facts.exported_names == frozenset()


def test_b03_blind_sentence_names_nested_rebinding_and_case_mismatch(edges_artifact):
    """Classes (i) and (ii) are disclosed-not-
    fixed classes with no detection code (nested let/function rebinding)
    or a deliberately safe-direction miss (case-mismatched specifiers) --
    named in plain words, never silently absent."""
    blind = " ".join(edges_artifact["coverage"]["blind"])
    low = blind.lower()
    assert "nested" in low and "let" in low            # (i)
    assert "case-insensitive" in low                    # (ii)
    assert "unreadable" in low                          # (iii) an unreadable file


# ---------------------------------------------------------------------------
# exported_type_names -- the
# type-space half of the export set (interface / type alias / const enum),
# extracted from full_blanked exactly like exported_names, so a type-heavy
# barrel is not invisible to the member trace.
# ---------------------------------------------------------------------------

def _facts(src, ext=".ts"):
    import ambitgraph.jscalls as J
    return J.extract_js_file_facts(src, ext, 4)


def test_w22_exported_type_names_cover_interface_alias_and_const_enum():
    f = _facts(
        "export interface W22If { n: number }\n"
        "export type W22Alias = string;\n"
        "export const enum W22ConstEnum { X }\n")
    assert {"W22If", "W22Alias", "W22ConstEnum"} <= set(f.exported_type_names)


def test_w23_plain_enum_is_a_value_export_not_a_type_export():
    f = _facts("export enum W23Enum { A }\n")
    assert "W23Enum" in f.exported_names
    assert "W23Enum" not in f.exported_type_names


def test_w24_unexported_interface_and_type_never_enter_either_set():
    f = _facts(
        "interface W24Private { n: number }\n"
        "type W24Alias = string;\n")
    assert "W24Private" not in f.exported_type_names
    assert "W24Alias" not in f.exported_type_names
    assert "W24Private" not in f.exported_names


def test_w25_overrun_pin_fake_type_exports_inside_a_template_literal():
    f = _facts(
        "const doc = `\n"
        "export interface W25Fake { n: number }\n"
        "export type W25FakeAlias = string;\n"
        "`;\n")
    assert "W25Fake" not in f.exported_type_names
    assert "W25FakeAlias" not in f.exported_type_names


def test_w26_export_type_brace_list_never_enters_the_type_decl_set():
    # `export type { A };` is the bare-list grammar (already contributes to
    # exported_names); the TYPE-DECL regexes must not double-claim it.
    f = _facts("export type { W26Listed };\n")
    assert "W26Listed" not in f.exported_type_names


# ---------------------------------------------------------------------------
# The fourth blind JS shape --
# a multi-line import clause. import_statements is the per-STATEMENT view
# (jscalls' own DECLARATION list, distinct from import_bindings' per-NAME
# view) edges.py's includes lane reads, so a clause spanning lines is not
# lost to _JS_IMPORT's own newline-excluding clause span. Same
# two-view + statement-position guard discipline as every other
# grammar extractor above.
# ---------------------------------------------------------------------------

def test_wb01_multiline_named_clause_is_one_statement_at_its_own_line():
    f = _facts(
        'import {\n'
        '  wb01A,\n'
        '  wb01B,\n'
        '} from "./wb01_target";\n'
        'const unrelated = 1;\n')
    assert f.import_statements == (
        {"spec": "./wb01_target", "line": 1, "type_only": False, "multiline": True},)


def test_wb02_multiline_mixed_default_and_named_clause_is_one_statement():
    f = _facts(
        'import wb02Default, {\n'
        '  wb02Named,\n'
        '} from "./wb02_target";\n')
    assert f.import_statements == (
        {"spec": "./wb02_target", "line": 1, "type_only": False, "multiline": True},)
    # the binding view still sees both names -- proves this is genuinely
    # the SAME statement _extract_import_bindings already traces, not a
    # coincidentally-matching second regex.
    assert "wb02Default" in f.import_bindings
    assert "wb02Named" in f.import_bindings


def test_wb03_multiline_type_only_clause_is_still_one_declared_statement():
    # A type-only import binds nothing (import_bindings ==
    # {}), but it is still a real DECLARATION -- the re-export law ("a
    # declaration is true regardless of runtime callability") extends
    # here exactly as it does for a re-export; a SINGLE-LINE `import type
    # {...} from "y"` produces an include row (_JS_IMPORT
    # does not special-case "type" at all), so the multi-line form must
    # not become the one shape that is suddenly dropped.
    f = _facts(
        'import type {\n'
        '  Wb03Type,\n'
        '} from "./wb03_target";\n')
    assert f.import_statements == (
        {"spec": "./wb03_target", "line": 1, "type_only": True, "multiline": True},)
    assert f.import_bindings == {}


def test_wb04_multiline_namespace_clause_is_still_one_declared_statement():
    # import_bindings drops a namespace binding entirely;
    # import_statements must still see the DECLARATION. The newline sits
    # inside the CLAUSE (before "from") -- the multi-line shape; a newline
    # between "from" and the opening quote is a separate, unrelated gap
    # _STATIC_IMPORT does not close either way, and out of this test's scope.
    f = _facts(
        'import *\n'
        '  as wb04Ns\n'
        '  from "./wb04_target";\n')
    assert f.import_statements == (
        {"spec": "./wb04_target", "line": 1, "type_only": False, "multiline": True},)
    assert f.import_bindings == {}


def test_wb05_sideeffect_import_is_merged_into_the_statement_view():
    f = _facts('import "./wb05_target";\n')
    assert f.import_statements == (
        {"spec": "./wb05_target", "line": 1, "type_only": False, "multiline": False},)
    assert f.sideeffect_imports == (("./wb05_target", 1),)


def test_wb06_two_statements_sort_by_line_regardless_of_source_order():
    f = _facts(
        'import "./wb06_sideeffect";\n'
        'import {\n'
        '  wb06Named,\n'
        '} from "./wb06_named";\n')
    assert [s["line"] for s in f.import_statements] == [1, 2]


def test_wb07_overrun_pin_multiline_clause_inside_a_template_literal_produces_nothing():
    # The overrun pin, ported to the multi-line shape: a
    # multi-line import clause sitting inside a real template literal
    # must never be read as a genuine statement -- the two-view
    # cross-check is what rejects it (verified below by disabling it).
    f = _facts(
        'const wb07Sample = `\n'
        'import {\n'
        '  wb07OverrunFake,\n'
        '} from "./wb07_overrun_target";\n'
        '`;\n')
    assert f.import_statements == ()


def test_wb07b_overrun_pin_is_proven_by_disabling_the_two_view_guard(monkeypatch):
    """Mutation-bound: the pin above is not vacuous -- with the
    two-view cross-check forced to always agree, the exact same fake
    multi-line statement DOES get read as real, proving the guard (not
    coincidence, not the statement-position check alone) is what makes
    the multi-line pin pass."""
    import ambitgraph.jscalls as J
    monkeypatch.setattr(J, "_two_view_real", lambda *a, **kw: True)
    f = J.extract_js_file_facts(
        'const wb07bSample = `\n'
        'import {\n'
        '  wb07bOverrunFake,\n'
        '} from "./wb07b_overrun_target";\n'
        '`;\n', ".ts", 4)
    assert f.import_statements != ()
    assert f.import_statements[0]["spec"] == "./wb07b_overrun_target"


# ---------------------------------------------------------------------------
# The clause-span cap and two statements sharing one line.
# ---------------------------------------------------------------------------

def test_wb08_a_clause_past_the_old_2000_char_cap_still_produces_a_statement():
    # _STATIC_IMPORT's clause span must not be bounded: under a
    # `{1,2000}?` bound a prettier-wrapped barrel import (a large icon/UI
    # barrel) crosses 2000 clause characters at roughly 95-110 named
    # specifiers and the match fails OUTRIGHT past that point (no
    # import_statements entry at all, not merely unresolved), the exact
    # blind class the multi-line view closes, left open for this range.
    # 200 names, well past a 2000-character cap either way it is measured.
    names = ",\n  ".join(f"Wb08Name{i}" for i in range(200))
    src = f'import {{\n  {names},\n}} from "./wb08_target";\n'
    assert len(src) > 2000        # genuinely exercises a 2000-character cap
    f = jscalls.extract_js_file_facts(src, ".ts", 4)
    assert f.import_statements == (
        {"spec": "./wb08_target", "line": 1, "type_only": False, "multiline": True},)
    # companion: the binding view (a SEPARATE regex pass sharing the same
    # _STATIC_IMPORT) is silently capped at the same boundary under a bound
    # span -- proving the unbounded span closes the class at its root, not
    # just this one call site.
    assert "Wb08Name0" in f.import_bindings
    assert "Wb08Name199" in f.import_bindings


def test_wb09_two_statements_sharing_a_line_and_target_are_both_declared():
    # A single-line statement and
    # a multi-line statement, both starting on line 1, both targeting the
    # same module -- import_statements must carry BOTH declarations, one
    # flagged multiline and one not, so edges.py's includes lane (which
    # keys off "multiline", not (line, target)) can tell them apart.
    f = jscalls.extract_js_file_facts(
        'import { wb09A } from "./wb09_target"; import {\n'
        '  wb09B,\n'
        '} from "./wb09_target";\n', ".ts", 4)
    assert f.import_statements == (
        {"spec": "./wb09_target", "line": 1, "type_only": False, "multiline": False},
        {"spec": "./wb09_target", "line": 1, "type_only": False, "multiline": True},
    )


def test_wb10_a_multiline_clause_in_a_nested_template_literal_is_text():
    """A multi-line import clause written inside a template literal that
    stands inside another template literal's `${...}` is text of a string:
    no import statement is read from it and no name is bound.

    The blanker reads the outer literal as one string, so the code view
    blanks all of it and the two-view cross-check discards the clause. The
    statement-position guard cannot do this alone: the clause sits on a line
    of its own, where that guard lets a statement through.

    Fails for a blanker that ends the outer literal at the inner one's
    opening backtick: the clause then reads as live code in both views, a
    phantom statement is read and `wb10Fake` is bound."""
    src = (
        'const s = `outer ${`\n'
        'import {\n'
        '  wb10Fake,\n'
        '} from "./wb10_target";\n'
        '`} end`;\n'
    )
    f = jscalls.extract_js_file_facts(src, ".ts", 4)
    assert f.import_statements == ()
    assert "wb10Fake" not in f.import_bindings


def test_an_import_spelled_after_a_literal_the_blanker_cannot_close_binds_nothing():
    """A regular-expression literal holding a backtick, inside a `${...}`, is
    a string the blanker cannot close: the literal is then read as ending at
    that backtick, and the rest of its text reads as live code in both views.
    An import spelled there passes the span cross-check. It binds nothing
    because it does not sit at a statement position: the text before it on
    its line is a word, not a statement boundary.

    Fails with the statement-position guard removed: `sp11Fake` is bound."""
    src = ('const w = `${name.replace(/`/g, "")} see '
           'import { sp11Fake } from "./sp11_target"`;\n')
    f = jscalls.extract_js_file_facts(src, ".ts", 4)
    assert "sp11Fake" not in f.import_bindings
    assert f.import_statements == ()
