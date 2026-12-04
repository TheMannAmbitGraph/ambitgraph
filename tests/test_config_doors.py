"""Config v2 for the door-list gate
schema -- `qualifiers` (how to recognize a qualifier call/check conjoined
with a base credential) and `include_gates` (an include directive maps
straight to a pre-known door list + refinements), both additive to the
existing `access_gates` shape. Typed at load; unknown-shaped values refuse
loudly, and a `doors` entry may never smuggle in a boolean-expression
grammar.
"""
import os

import pytest

from ambitgraph.config import ScanConfig


def _load(tmp_path, data: dict):
    import yaml
    p = tmp_path / "scan.yml"
    p.write_text(yaml.safe_dump(data), encoding="utf-8")
    return ScanConfig.load(p)


# ===========================================================================
# qualifiers
# ===========================================================================

def test_qualifiers_default_empty():
    assert ScanConfig().qualifiers == []


def test_qualifiers_call_shape_loads(tmp_path):
    cfg = _load(tmp_path, {"qualifiers": [{"tag": "origin", "call": "refererIsLocal("}]})
    assert cfg.qualifiers == [{"tag": "origin", "call": "refererIsLocal(", "capture_scope": False}]


def test_qualifiers_call_with_capture_scope_loads(tmp_path):
    cfg = _load(tmp_path, {"qualifiers": [
        {"tag": "inPod", "call": "inPod(", "capture_scope": True}]})
    assert cfg.qualifiers == [{"tag": "inPod", "call": "inPod(", "capture_scope": True}]


def test_qualifiers_method_equals_shape_loads(tmp_path):
    cfg = _load(tmp_path, {"qualifiers": [{"tag": "post", "method_equals": "POST"}]})
    assert cfg.qualifiers == [{"tag": "post", "method_equals": "POST"}]


def test_qualifiers_rejects_both_call_and_method_equals(tmp_path):
    with pytest.raises(ValueError, match="exactly one of"):
        _load(tmp_path, {"qualifiers": [
            {"tag": "post", "call": "x(", "method_equals": "POST"}]})


def test_qualifiers_rejects_neither_call_nor_method_equals(tmp_path):
    with pytest.raises(ValueError, match="one of call/method_equals"):
        _load(tmp_path, {"qualifiers": [{"tag": "post"}]})


def test_qualifiers_rejects_bad_tag_shape(tmp_path):
    with pytest.raises(ValueError, match="tag"):
        _load(tmp_path, {"qualifiers": [{"tag": "post+extra", "method_equals": "POST"}]})


def test_qualifiers_rejects_capture_scope_with_method_equals(tmp_path):
    with pytest.raises(ValueError, match="capture_scope"):
        _load(tmp_path, {"qualifiers": [
            {"tag": "post", "method_equals": "POST", "capture_scope": True}]})


def test_qualifiers_rejects_wrong_type():
    from ambitgraph.config import _validate_qualifiers
    with pytest.raises(ValueError, match="qualifiers must be a list"):
        _validate_qualifiers({"tag": "post"})


# ===========================================================================
# include_gates
# ===========================================================================

def test_include_gates_default_empty():
    assert ScanConfig().include_gates == []


def test_include_gates_loads_doors_and_refinements(tmp_path):
    cfg = _load(tmp_path, {"include_gates": [
        {"include": "gatekeeping/entry-turnstile.jsp",
         "doors": ["bearer", "keycard"],
         "refinements": ["write-side guard: POST/PUT/DELETE/PATCH "
                         "additionally require CSRF-or-same-origin"]}]})
    assert cfg.include_gates == [{
        "include": "gatekeeping/entry-turnstile.jsp",
        "doors": ["bearer", "keycard"],
        "refinements": ["write-side guard: POST/PUT/DELETE/PATCH "
                        "additionally require CSRF-or-same-origin"]}]


def test_include_gates_refinements_default_empty(tmp_path):
    cfg = _load(tmp_path, {"include_gates": [
        {"include": "gatekeeping/x.jsp", "doors": ["keycard"]}]})
    assert cfg.include_gates[0]["refinements"] == []


def test_include_gates_rejects_empty_doors_and_no_refinements(tmp_path):
    """doors:[]
    alone, with NO refinements either, contributes nothing at all --
    refused. A doors:[] entry WITH refinements is a legitimate shape
    (see test_include_gates_allows_doors_empty_when_refinements_present),
    the pod-scope-narrower.jsp shape."""
    with pytest.raises(ValueError, match="contributes neither doors nor refinements"):
        _load(tmp_path, {"include_gates": [
            {"include": "gatekeeping/x.jsp", "doors": []}]})


def test_include_gates_allows_doors_empty_when_refinements_present(tmp_path):
    """WEB-INF/gatekeeping/pod-scope-narrower.jsp's shape --
    included AFTER entry-turnstile.jsp, narrows the already-inherited
    doors by a inPod scope the page names, contributing NO door of its
    own (inPod is a qualifier on a door,
    never a door itself)."""
    cfg = _load(tmp_path, {"include_gates": [
        {"include": "gatekeeping/pod-scope-narrower.jsp", "doors": [],
         "refinements": ["scope-restricted via pod-scope-narrower -- the "
                         "scope is named in the page"]}]})
    assert cfg.include_gates[0]["doors"] == []
    assert cfg.include_gates[0]["refinements"] == [
        "scope-restricted via pod-scope-narrower -- the scope is named in the page"]


def test_include_gates_rejects_missing_include(tmp_path):
    with pytest.raises(ValueError, match="include"):
        _load(tmp_path, {"include_gates": [{"doors": ["keycard"]}]})


def test_include_gates_rejects_wrong_type():
    from ambitgraph.config import _validate_include_gates
    with pytest.raises(ValueError, match="include_gates must be a list"):
        _validate_include_gates("nope")


# ===========================================================================
# a door string may never be a
# boolean-expression grammar -- '&&', '||', or a bare paren outside a
# '+inPod(<scope>)' qualifier suffix, in EITHER access_gates-adjacent
# schema key that carries a `doors` list (include_gates).
# ===========================================================================

def test_door_string_rejects_double_ampersand(tmp_path):
    with pytest.raises(ValueError, match="boolean-expression grammar"):
        _load(tmp_path, {"include_gates": [
            {"include": "gatekeeping/x.jsp",
             "doors": ["keycard && origin"]}]})


def test_door_string_rejects_double_pipe(tmp_path):
    with pytest.raises(ValueError, match="boolean-expression grammar"):
        _load(tmp_path, {"include_gates": [
            {"include": "gatekeeping/x.jsp",
             "doors": ["keycard || bearer"]}]})


def test_door_string_rejects_bare_parens(tmp_path):
    with pytest.raises(ValueError, match="boolean-expression grammar"):
        _load(tmp_path, {"include_gates": [
            {"include": "gatekeeping/x.jsp",
             "doors": ["(keycard)"]}]})


def test_door_string_allows_inpod_scope_parens(tmp_path):
    cfg = _load(tmp_path, {"include_gates": [
        {"include": "gatekeeping/x.jsp",
         "doors": ["keycard+inPod(finance)"]}]})
    assert cfg.include_gates[0]["doors"] == ["keycard+inPod(finance)"]


def test_door_string_allows_plain_qualifier_chain(tmp_path):
    cfg = _load(tmp_path, {"include_gates": [
        {"include": "gatekeeping/x.jsp",
         "doors": ["keycard+post+origin+csrf"]}]})
    assert cfg.include_gates[0]["doors"] == ["keycard+post+origin+csrf"]


def test_a_door_string_that_is_not_flat_is_refused_with_a_staff_example(tmp_path):
    with pytest.raises(ValueError, match="is not a flat door string") as refused:
        _load(tmp_path, {"include_gates": [
            {"include": "gatekeeping/x.jsp",
             "doors": ["staff origin"]}]})
    assert "'staff+origin+csrf'" in str(refused.value)
    assert "'staff+scopeCan(reports)'" in str(refused.value)


def test_a_paren_outside_a_qualifier_is_refused_with_a_neutral_scope_example(tmp_path):
    with pytest.raises(ValueError, match="parentheses outside") as refused:
        _load(tmp_path, {"include_gates": [
            {"include": "gatekeeping/x.jsp",
             "doors": ["staff+origin)"]}]})
    assert "'+scopeCan(reports)'" in str(refused.value)


# ===========================================================================
# access_gates[].label must
# be BASE-shaped -- never a compound/qualifier-suffix spelling.
# ===========================================================================

def test_access_gates_label_rejects_plus_shape(tmp_path):
    with pytest.raises(ValueError, match="BASE-shaped"):
        _load(tmp_path, {"access_gates": [
            {"label": "keycard+origin", "negated_call": "isGatekept"}]})


def test_access_gates_label_accepts_hyphenated_base(tmp_path):
    cfg = _load(tmp_path, {"access_gates": [
        {"label": "admin-session", "negated_call": "isAdminSession"}]})
    assert cfg.access_gates[0]["label"] == "admin-session"


# ===========================================================================
# qualifiers[].call must be a call PREFIX (ends in a literal '(').
# ===========================================================================

def test_qualifiers_call_rejects_missing_trailing_paren(tmp_path):
    with pytest.raises(ValueError, match="call PREFIX"):
        _load(tmp_path, {"qualifiers": [{"tag": "origin", "call": "refererIsLocal"}]})


def test_qualifiers_call_accepts_dotted_call_prefix(tmp_path):
    cfg = _load(tmp_path, {"qualifiers": [
        {"tag": "eq", "call": "MessageDigest.isEqual("}]})
    assert cfg.qualifiers[0]["call"] == "MessageDigest.isEqual("


# ===========================================================================
# bearer_idiom config.
# ===========================================================================

def test_bearer_idiom_default_none():
    assert ScanConfig().bearer_idiom is None


def test_bearer_idiom_loads_both_calls(tmp_path):
    cfg = _load(tmp_path, {"bearer_idiom": {
        "compare_call": "MessageDigest.isEqual(", "env_call": "getenv("}})
    assert cfg.bearer_idiom == {
        "compare_call": "MessageDigest.isEqual(", "env_call": "getenv("}


def test_bearer_idiom_rejects_call_missing_trailing_paren(tmp_path):
    with pytest.raises(ValueError, match="call PREFIX"):
        _load(tmp_path, {"bearer_idiom": {
            "compare_call": "MessageDigest.isEqual", "env_call": "getenv("}})


def test_bearer_idiom_rejects_wrong_type(tmp_path):
    with pytest.raises(ValueError, match="bearer_idiom must be an object"):
        _load(tmp_path, {"bearer_idiom": "nope"})


# ===========================================================================
# The sample door config, loaded here directly, as written,
# as a fixture-level guard so a validator change can never silently
# refuse one of its shapes (its pod-scope-narrower.jsp entry carries
# doors:[]).
#
# The config is read from inside this repo: an ABSOLUTE path OUTSIDE it
# is present on one machine and absent on CI or a fresh clone, where a
# test that depends on it SILENTLY SKIPS and gives zero
# signal. It sits at tests/fixtures/doors-sample-config.yml, an invented
# sample owned by this test suite. No skip:
# the sample file is always present, so a load failure is always a
# real failure. test_m9_sample_config_decomposes_a_real_
# negated_call_condition below proves the config can DECOMPOSE a door
# via its own `negated_call`/`bearer_idiom` rules, which include_gates
# accumulation alone does not show.
# ===========================================================================

_DOORS_SAMPLE_CONFIG = os.path.join(
    os.path.dirname(__file__), "fixtures", "doors-sample-config.yml")


def test_m9_sample_config_loads_without_refusal():
    cfg = ScanConfig.load(_DOORS_SAMPLE_CONFIG)
    assert cfg.include_gates[0]["include"] == "gatekeeping/entry-turnstile.jsp"
    assert cfg.include_gates[0]["doors"] == ["bearer", "keycard"]
    second = cfg.include_gates[1]
    assert second["include"] == "gatekeeping/pod-scope-narrower.jsp"
    assert second["doors"] == []          # the exact shape an over-strict validator refuses
    assert second["refinements"] == [
        "scope-restricted via pod-scope-narrower -- the inPod scope is named in the page"]


def test_m9_sample_config_composes_on_a_two_include_page(tmp_path):
    """The include composition on a page carrying BOTH includes,
    using the sample door config loaded as written (not a hand-typed
    stand-in) -- accumulation must show."""
    from ambitgraph.inventory import build_inventory
    from ambitgraph import symbols as sym

    cfg = ScanConfig.load(_DOORS_SAMPLE_CONFIG)
    root = tmp_path / "webapp"
    root.mkdir()
    (root / "keycard-page.jsp").write_text(
        '<%@ include file="/WEB-INF/gatekeeping/entry-turnstile.jsp" %>\n'
        '<%@ include file="/WEB-INF/gatekeeping/pod-scope-narrower.jsp" %>\n'
        '<%! %>\n', encoding="utf-8")
    inv = build_inventory(tmp_path, cfg)
    plane = sym.build_file_plane(tmp_path, inv["manifest"], cfg)
    row = next(f for f in plane["files"] if f["uid"] == "webapp/keycard-page.jsp")
    assert row["access_doors"] == ["bearer", "keycard"]
    assert row["access_refinements"] == [
        "write-side guard: POST/PUT/DELETE/PATCH additionally require CSRF-or-same-origin",
        "scope-restricted via pod-scope-narrower -- the inPod scope is named in the page"]


def test_m9_sample_config_decomposes_a_real_negated_call_condition(tmp_path):
    """The two
    tests above prove INCLUDE-GATE accumulation only -- neither
    exercises the config's OWN `access_gates` `negated_call` rules or
    its `bearer_idiom` block through the pattern DECOMPOSER at all. A
    page with a genuine `if (!isGatekept(session) && ...)` condition,
    scanned with this SAME sample config, must produce at least one
    genuinely DECOMPOSED, multi-part door -- proving the sample
    config's own vocabulary (not a test-authored stand-in) really
    drives the pattern engine end to end."""
    from ambitgraph.inventory import build_inventory
    from ambitgraph import symbols as sym

    cfg = ScanConfig.load(_DOORS_SAMPLE_CONFIG)
    root = tmp_path / "webapp"
    root.mkdir()
    (root / "service").mkdir()
    (root / "service" / "keycard-write.jsp").write_text(
        '<%\n'
        '    if (!isGatekept(session)\n'
        '            && !(java.security.MessageDigest.isEqual(storedKeyDigest, offeredKeyDigest)\n'
        '                 && refererIsLocal(request) && guardForm(request, response))) {\n'
        '        response.sendError(403);\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    inv = build_inventory(tmp_path, cfg)
    plane = sym.build_file_plane(tmp_path, inv["manifest"], cfg)
    row = next(f for f in plane["files"] if f["uid"] == "webapp/service/keycard-write.jsp")
    assert row["access_doors"] == ["keycard", "bearer+origin+csrf"]
    assert row["access_gate"] == "keycard"
