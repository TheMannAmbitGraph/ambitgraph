import json

import pytest

from ambitgraph.config import ScanConfig, load_vocab
from ambitgraph import symbols as sym


def test_defaults_are_engine_neutral():
    cfg = ScanConfig()
    assert ".py" in cfg.include_ext and ".jsp" in cfg.include_ext
    assert cfg.vocabulary == {}
    assert cfg.areas == {}
    assert cfg.domain_notes == ""


def test_c4a_never_touches_include_ext():
    """include_ext itself is not
    touched, and a test pins that -- the same discipline applied to .md
    discovery. symbols.py adds five grammar tiers over whatever include_ext
    already lets through; it must never grow or shrink that list itself."""
    cfg = ScanConfig()
    assert cfg.include_ext == [
        ".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".jsp", ".jspf",
        ".css", ".html", ".go", ".rb", ".php", ".cs", ".sql", ".sh",
        # ".c"/".h" APPENDED AT THE TAIL --
        # the tuple's ORDER is byte-load-bearing through symbols.py's
        # config_hash, so a new admission extension joins at the end and
        # never in alphabetical or grouped position.
        ".c", ".h",
        # C++: the same tail-append rule. Each language appends at the tail,
        # so the order is the order the languages were added, by design,
        # and must never later be read as drift.
        ".cpp", ".cc", ".hpp", ".hh",
        # Swift: the same tail-append rule.
        ".swift",
        # .rs, admitted under the same tail-append rule as .swift above.
        ".rs",
    ]


# ===========================================================================
# config.py:38-40: a zero-config scan
# of a typical Python repo must not walk its own virtualenv -- so `venv`/`.venv` sit in
# the default exclude_dirs. A product (ambit_map) need not work around it with a
# generated config; the class fix belongs in the engine's own defaults. Pins
# the FULL list (the same discipline test_c4a_never_touches_include_ext
# already applies to include_ext) so a future edit cannot silently drop or
# reorder an entry.
# ===========================================================================

def test_default_exclude_dirs_include_virtualenvs():
    cfg = ScanConfig()
    assert cfg.exclude_dirs == [
        ".git", ".ambit", "node_modules", "vendor", "dist", "build",
        "__pycache__", "venv", ".venv",
    ]


def test_load_json_roundtrip(tmp_path):
    p = tmp_path / "cfg.json"
    p.write_text('{"batch_max_files": 7, "vocabulary": {"tile": "a card"}}',
                 encoding="utf-8")
    cfg = ScanConfig.load(p)
    assert cfg.batch_max_files == 7
    assert cfg.vocabulary == {"tile": "a card"}


def test_load_unknown_key_raises(tmp_path):
    p = tmp_path / "cfg.json"
    p.write_text('{"no_such_key": 1}', encoding="utf-8")
    with pytest.raises(KeyError):
        ScanConfig.load(p)


def test_load_yaml(tmp_path):
    p = tmp_path / "cfg.yml"
    p.write_text("batch_max_files: 9\nvocabulary:\n  menu: navigation\n",
                 encoding="utf-8")
    cfg = ScanConfig.load(p)
    assert cfg.batch_max_files == 9
    assert cfg.vocabulary == {"menu": "navigation"}


def test_model_for_defaults_and_override():
    cfg = ScanConfig()
    d = cfg.model_for("extract")
    assert d["model"] == "sonnet" and d["effort"] == "medium"
    assert cfg.model_for("cluster")["model"] == "opus"
    cfg.models = {"extract": {"model": "opus"}}
    d = cfg.model_for("extract")
    assert d["model"] == "opus"
    assert d["effort"] == "medium"        # unspecified keys keep the default


def test_model_for_unknown_stage_raises():
    with pytest.raises(KeyError):
        ScanConfig().model_for("frobnicate")


def test_load_vocab_yaml(tmp_path):
    p = tmp_path / "vocab.yml"
    p.write_text("menu: navigation surfaces\nblock: a content section\n",
                 encoding="utf-8")
    v = load_vocab(p)
    assert v == {"menu": "navigation surfaces", "block": "a content section"}


def test_load_vocab_rejects_reserved_and_nonstring(tmp_path):
    p = tmp_path / "vocab.yml"
    p.write_text("none: reserved name\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_vocab(p)
    p2 = tmp_path / "vocab2.yml"
    p2.write_text("menu:\n  nested: wrong\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_vocab(p2)


# ===========================================================================
# The remaining
# ScanConfig keys -- access_gates, access_gate_default, routes,
# stale_after_hours -- typed at load.
# ===========================================================================

def test_c4d_01_new_keys_round_trip_through_load(tmp_path):
    p = tmp_path / "cfg.json"
    p.write_text(json.dumps({
        "access_gates": [{"label": "admin", "contains": "panelAccessId"}],
        "access_gate_default": "internal",
        "routes": [{"match": "**/*.jsp", "url": "/{path}"},
                  {"match": "WEB-INF/**", "url": None}],
        "stale_after_hours": 72,
    }), encoding="utf-8")
    cfg = ScanConfig.load(p)
    assert cfg.access_gates == [{"label": "admin", "contains": "panelAccessId"}]
    assert cfg.access_gate_default == "internal"
    assert cfg.routes == [{"match": "**/*.jsp", "url": "/{path}"},
                          {"match": "WEB-INF/**", "url": None}]
    assert cfg.stale_after_hours == 72


@pytest.mark.parametrize("key,bad_value", [
    ("access_gates", "not-a-list"),
    ("access_gates", [{"label": 5, "contains": "x"}]),
    ("access_gates", [{"label": "ok"}]),          # missing contains
    ("access_gate_default", 5),
    ("access_gate_default", ""),
    ("routes", "not-a-list"),
    ("routes", [{"match": "x", "url": 5}]),
    ("stale_after_hours", "48"),
    ("stale_after_hours", -1),
])
def test_c4d_02_wrong_typed_value_refused_naming_the_key(tmp_path, key, bad_value):
    p = tmp_path / "cfg.json"
    p.write_text(json.dumps({key: bad_value}), encoding="utf-8")
    with pytest.raises(ValueError, match=key):
        ScanConfig.load(p)


def test_c4d_03_unknown_key_still_raises_keyerror(tmp_path):
    p = tmp_path / "cfg.json"
    p.write_text('{"totally_unknown_key": 1}', encoding="utf-8")
    with pytest.raises(KeyError):
        ScanConfig.load(p)


@pytest.mark.parametrize("bad_label",
                         ["gate", "none", "unknown", "GATE",
                          "internal", "INTERNAL"])
def test_c4d_04_access_gates_label_reserved_refused(tmp_path, bad_label):
    p = tmp_path / "cfg.json"
    p.write_text(json.dumps({
        "access_gates": [{"label": bad_label, "contains": "x"}]}),
        encoding="utf-8")
    with pytest.raises(ValueError):
        ScanConfig.load(p)


# ===========================================================================
# access_gates
# entries may ALSO be {label, negated_call} -- an argument-agnostic
# function-name pattern matched only in its negated-refusal shape (see
# symbols.py's negated_refusal_present). Additive: `contains` is untouched.
# ===========================================================================

def test_c4d_06_access_gates_negated_call_round_trips(tmp_path):
    p = tmp_path / "cfg.json"
    p.write_text(json.dumps({
        "access_gates": [{"label": "keycard", "negated_call": "isGatekept"}],
    }), encoding="utf-8")
    cfg = ScanConfig.load(p)
    assert cfg.access_gates == [
        {"label": "keycard", "negated_call": "isGatekept"}]


def test_c4d_07_access_gates_rejects_both_contains_and_negated_call(tmp_path):
    p = tmp_path / "cfg.json"
    p.write_text(json.dumps({
        "access_gates": [
            {"label": "x", "contains": "a", "negated_call": "b"}],
    }), encoding="utf-8")
    with pytest.raises(ValueError, match="access_gates"):
        ScanConfig.load(p)


def test_c4d_08_access_gates_rejects_neither_contains_nor_negated_call(tmp_path):
    p = tmp_path / "cfg.json"
    p.write_text(json.dumps({"access_gates": [{"label": "x"}]}),
                 encoding="utf-8")
    with pytest.raises(ValueError, match="access_gates"):
        ScanConfig.load(p)


def test_c4d_09_access_gates_negated_call_must_be_a_non_empty_string(tmp_path):
    p = tmp_path / "cfg.json"
    p.write_text(json.dumps({
        "access_gates": [{"label": "x", "negated_call": ""}]}),
        encoding="utf-8")
    with pytest.raises(ValueError, match="access_gates"):
        ScanConfig.load(p)


# ===========================================================================
# negated_call must be IDENTIFIER-shaped
# -- the validator's own docstring promises "an argument-agnostic
# function-name pattern," never a regex or a paren-carrying call-site
# spelling. A non-empty-string check alone (test_c4d_09 above) lets a
# regex-shaped or paren-carrying value through undetected until it
# silently never matches (or, worse, matches too broadly) at scan time.
# ===========================================================================

@pytest.mark.parametrize("bad_negated_call", [
    "isGatekept(",          # paren-carrying (the matcher appends its own \s*\()
    "isGatekept()",
    "isGatekept.*",         # regex-shaped
    "is Gatekept",          # not identifier-shaped (embedded space)
    "   ",                  # blank/whitespace-only (not caught by a truthy check)
])
def test_f9_negated_call_must_be_identifier_shaped(tmp_path, bad_negated_call):
    p = tmp_path / "cfg.json"
    p.write_text(json.dumps({
        "access_gates": [{"label": "x", "negated_call": bad_negated_call}]}),
        encoding="utf-8")
    with pytest.raises(ValueError, match="access_gates"):
        ScanConfig.load(p)


def test_f9_negated_call_allows_dotted_identifier(tmp_path):
    """A dotted call name must keep
    round-tripping (MessageDigest.isEqual)."""
    p = tmp_path / "cfg.json"
    p.write_text(json.dumps({
        "access_gates": [
            {"label": "bearer", "negated_call": "MessageDigest.isEqual"}]}),
        encoding="utf-8")
    cfg = ScanConfig.load(p)
    assert cfg.access_gates == [
        {"label": "bearer", "negated_call": "MessageDigest.isEqual"}]


# ===========================================================================
# A pattern's trailing `$` matches
# just BEFORE a trailing newline, not only the true end of string -- a
# YAML block-scalar value with a trailing "\n" (real content, so not
# caught by the blank/whitespace-only check either) would silently PASS a
# `$`-anchored validator, then never match anything at scan time (a literal "\n"
# never sits adjacent to a "(" in real source) -- a dead rule, not a
# false label, but a config author's belief that a gate fires when it
# never does.
# ===========================================================================

def test_l7_negated_call_rejects_a_trailing_newline(tmp_path):
    p = tmp_path / "cfg.json"
    p.write_text(json.dumps({
        "access_gates": [{"label": "x", "negated_call": "isGatekept\n"}]}),
        encoding="utf-8")
    with pytest.raises(ValueError, match="access_gates"):
        ScanConfig.load(p)


def test_c4d_05_config_hash_semantic_vs_cosmetic():
    base = ScanConfig()
    semantic_changed = ScanConfig()
    semantic_changed.families = [{"name": "js", "label": "JS", "match": ["js/**"]}]
    cosmetic_changed = ScanConfig()
    cosmetic_changed.access_gate_default = "internal"
    cosmetic_changed.stale_after_hours = 999

    assert sym.config_hash(base) != sym.config_hash(semantic_changed)
    assert sym.config_hash(base) == sym.config_hash(cosmetic_changed)


def test_c4d_09_unknown_route_placeholder_refused_at_load(tmp_path):
    p = tmp_path / "cfg.json"
    p.write_text(json.dumps({
        "routes": [{"match": "**/*.jsp", "url": "/{oops}/{path}"}]}),
        encoding="utf-8")
    with pytest.raises(ValueError, match="placeholder"):
        ScanConfig.load(p)


# ===========================================================================
# asset_roots is matched against the
# markup's OWN src=/href= value (webroot-relative), never the repo-
# relative manifest path every other config key uses -- a customer who
# writes the webroot as a prefix ("webapp/js/") by the same mental model
# as families/routes/include_globs gets zero matches, silently. Refused
# at load, loudly, instead.
# ===========================================================================

def test_g1_m1_asset_roots_prefixed_with_the_webroot_refuses(tmp_path):
    p = tmp_path / "cfg.json"
    p.write_text(
        '{"webroot": "webapp", "asset_roots": ["webapp/js/"]}',
        encoding="utf-8")
    with pytest.raises(ValueError) as exc_info:
        ScanConfig.load(p)
    msg = str(exc_info.value)
    assert "webapp/js/" in msg
    assert "webapp" in msg


def test_g1_m1_asset_roots_matching_the_webroot_exactly_refuses(tmp_path):
    p = tmp_path / "cfg.json"
    p.write_text('{"webroot": "webapp", "asset_roots": ["webapp"]}',
                 encoding="utf-8")
    with pytest.raises(ValueError):
        ScanConfig.load(p)


def test_g1_m1_correctly_webroot_relative_asset_roots_loads_fine(tmp_path):
    p = tmp_path / "cfg.json"
    p.write_text('{"webroot": "webapp", "asset_roots": ["js/"]}',
                 encoding="utf-8")
    cfg = ScanConfig.load(p)      # must not raise
    assert cfg.asset_roots == ["js/"]


def test_g1_m1_dot_webroot_never_refuses_any_asset_roots_spelling(tmp_path):
    p = tmp_path / "cfg.json"
    p.write_text('{"asset_roots": ["js/"]}', encoding="utf-8")
    cfg = ScanConfig.load(p)      # webroot defaults to "." -- never refuses
    assert cfg.asset_roots == ["js/"]


def test_g1_m1_unrelated_asset_roots_name_never_refuses(tmp_path):
    # "webapplication/" merely STARTS WITH the letters "webapp" but is
    # NOT the webroot "webapp" followed by "/" -- must not false-positive
    p = tmp_path / "cfg.json"
    p.write_text(
        '{"webroot": "webapp", "asset_roots": ["webapplication/"]}',
        encoding="utf-8")
    cfg = ScanConfig.load(p)      # must not raise
    assert cfg.asset_roots == ["webapplication/"]


# ===========================================================================
# asset_exclude gets the SAME
# webroot-space guard as asset_roots -- it is matched (via glob_match)
# against the SAME markup-relative candidate string asset_roots itself
# produces, so a customer writing it repo-relative ("webapp/js/
# vendor/**") is making the identical mistake class, silently.
# ===========================================================================

def test_g1_verify_asset_exclude_prefixed_with_the_webroot_refuses(tmp_path):
    p = tmp_path / "cfg.json"
    p.write_text(
        '{"webroot": "webapp", "asset_exclude": ["webapp/js/vendor/**"]}',
        encoding="utf-8")
    with pytest.raises(ValueError) as exc_info:
        ScanConfig.load(p)
    msg = str(exc_info.value)
    assert "webapp/js/vendor/**" in msg
    assert "asset_exclude" in msg


def test_g1_verify_correctly_webroot_relative_asset_exclude_loads_fine(
        tmp_path):
    p = tmp_path / "cfg.json"
    p.write_text(
        '{"webroot": "webapp", "asset_exclude": ["js/vendor/**"]}',
        encoding="utf-8")
    cfg = ScanConfig.load(p)      # must not raise
    assert cfg.asset_exclude == ["js/vendor/**"]


def test_g1_verify_dot_webroot_never_refuses_asset_exclude(tmp_path):
    p = tmp_path / "cfg.json"
    p.write_text('{"asset_exclude": ["js/vendor/**"]}', encoding="utf-8")
    cfg = ScanConfig.load(p)      # webroot defaults to "." -- never refuses
    assert cfg.asset_exclude == ["js/vendor/**"]


def test_g1_verify_asset_roots_and_asset_exclude_refuse_symmetrically(
        tmp_path):
    # ONE validator, parameterized by key name -- proven by BEHAVIOR
    # (both keys refuse the identical webroot-prefixed mistake, with the
    # offending key's own name in the message), not by pinning an
    # internal helper's name.
    for key in ("asset_roots", "asset_exclude"):
        p = tmp_path / f"cfg_{key}.json"
        p.write_text(
            '{"webroot": "webapp", "' + key + '": ["webapp/js/"]}',
            encoding="utf-8")
        with pytest.raises(ValueError) as exc_info:
            ScanConfig.load(p)
        assert key in str(exc_info.value)
