"""strictblank's own allow_unknown=True seam feeds classify_access_gate RAW,
unblanked text for a grammarless extension -- a `//`/`#` comment never
actually blanked could fire a `contains` rule and fabricate an access_gate
verdict. Reproduced with a two-extension fixture: the
IDENTICAL comment text in .java (a real grammar -- blanked, never matches)
vs .go (no grammar -- must REFUSE, never match either).

THE GUARD: classify_access_gate has a `has_grammar` clause -- when a
unit's language has no blanking grammar AND at least one access_gates
rule is configured, it returns the reserved label "no-grammar"
instead of matching against unblanked text. A scan with zero access_gates
rules never attempts content matching in the first place, so `default`
there is already honest -- byte-identical for every default-config scan
(all five corpus repos included, and at the codelib-export layer too).
"""
from ambitgraph import symbols as sym


_KEYCARD_COMMENT_JAVA = (
    "public class H {\n"
    "  // calls isGatekept(sess) to gate this page\n"
    "  public void serve() {}\n"
    "}\n")
_KEYCARD_COMMENT_GO = (
    "package main\n"
    "// calls isGatekept(sess) to gate this page\n"
    "func serve() {}\n")
_KEYCARD_RULE = [{"label": "keycard", "contains": "isGatekept("}]


def test_f1_classify_access_gate_has_grammar_true_matches_normally():
    # a real grammar (has_grammar defaults True): blanked_text has ALREADY
    # had its comment blanked by the caller before this ever runs, so the
    # rule correctly does NOT fire on comment-only text.
    blanked = sym.blank_comments_only(".java", _KEYCARD_COMMENT_JAVA)
    assert "isGatekept(" not in blanked        # the comment marker itself blanked
    result = sym.classify_access_gate(blanked, _KEYCARD_RULE, "public")
    assert result == "public"


def test_f1_classify_access_gate_has_grammar_false_with_rules_refuses():
    # the fabrication repro: RAW (never blanked) text handed in
    # -- exactly what FileCache's allow_unknown=True passthrough produces
    # for a grammarless extension -- must NOT let the comment fire the
    # rule, even though the raw substring IS literally present.
    assert "isGatekept(" in _KEYCARD_COMMENT_GO       # the fixture's own premise
    result = sym.classify_access_gate(
        _KEYCARD_COMMENT_GO, _KEYCARD_RULE, "public", has_grammar=False)
    assert result == "no-grammar"
    assert result != "keycard"        # the fabricated verdict, refused


def test_f1_classify_access_gate_has_grammar_false_no_rules_stays_default():
    # BYTE-IDENTITY clause: zero access_gates configured means matching was
    # never attempted regardless of grammar -- `default` was already
    # honest, so has_grammar=False must NOT change the answer here (this
    # is what keeps every default-config scan's access_gate field
    # untouched, corpus floors included).
    result = sym.classify_access_gate(
        _KEYCARD_COMMENT_GO, [], "public", has_grammar=False)
    assert result == "public"


def test_f1_classify_access_gate_routedness_and_container_role_still_win():
    # the clause sits AFTER routedness/container-role, never before --
    # those are determined without reading content, so they stay
    # authoritative regardless of grammar.
    assert sym.classify_access_gate(
        _KEYCARD_COMMENT_GO, _KEYCARD_RULE, "public",
        routedness="internal", has_grammar=False) == "internal"
    assert sym.classify_access_gate(
        _KEYCARD_COMMENT_GO, _KEYCARD_RULE, "public",
        container_roles=["admin"], has_grammar=False) == "container-role"


def test_f1_no_grammar_is_a_reserved_gate_label():
    from ambitgraph.config import _validate_access_gates
    import pytest
    with pytest.raises(ValueError, match="reserved"):
        _validate_access_gates([{"label": "no-grammar", "contains": "x"}])


def test_f1_pipeline_java_matches_go_refuses_same_comment_text(tmp_path):
    """The exact executed repro, end to end through
    build_symbols_artifact: the SAME keycard-MENTIONING comment (never a
    real call, only prose inside a comment) in a real grammar (.java/.rb --
    correctly blanked, so the rule never fires, and the file stays at
    `default`) vs a grammarless family (.go/.html/.css -- no grammar
    to blank with, so without the has_grammar clause the raw comment text would fire
    the rule and manufacture "keycard"; with it, refused as
    "no-grammar" instead)."""
    from ambitgraph.config import ScanConfig
    from ambitgraph.inventory import build_inventory

    (tmp_path / "H.java").write_text(_KEYCARD_COMMENT_JAVA, encoding="utf-8",
                                     newline="\n")
    (tmp_path / "h.go").write_text(_KEYCARD_COMMENT_GO, encoding="utf-8",
                                   newline="\n")
    (tmp_path / "p.html").write_text(
        "<!-- calls isGatekept(sess) to gate this page -->\n",
        encoding="utf-8", newline="\n")
    (tmp_path / "s.css").write_text(
        "/* calls isGatekept(sess) to gate this page */\n",
        encoding="utf-8", newline="\n")
    (tmp_path / "r.rb").write_text(
        "# calls isGatekept(sess) to gate this page\n",
        encoding="utf-8", newline="\n")

    cfg = ScanConfig()
    cfg.access_gates = _KEYCARD_RULE
    inv = build_inventory(tmp_path, cfg)
    art = sym.build_symbols_artifact(tmp_path, inv["manifest"], cfg)
    by_uid = {f["uid"]: f for f in art["files"]}

    # real grammar: the comment is genuinely blanked, so the rule never
    # fires -- the file resolves to `default`, exactly as a comment-only
    # mention (never a live call) should. Ruby carries a real grammar
    # too (its "#" line comment blanks the same way java's "//" does), so
    # r.rb joins H.java here instead of the grammarless group below.
    # h.go JOINS this group for the same reason: Go carries a real grammar
    # too.
    for has_grammar in ("H.java", "r.rb", "h.go"):
        assert by_uid[has_grammar]["access_gate"] == cfg.access_gate_default
    for grammarless in ("p.html", "s.css"):
        assert by_uid[grammarless]["access_gate"] == "no-grammar", grammarless

    # the coverage disclosure: every refused uid named, honestly counted.
    cov = art["coverage"]
    # 2: h.go is not refused for want of a grammar. The count is
    # the disclosure of what the tier could not read, and the tier
    # can read Go.
    assert cov["gate_skipped_no_grammar"] == 2
    assert set(cov["gate_skipped_no_grammar_files"]) == {
        "p.html", "s.css"}
    assert "gate_skipped_no_grammar_files_omitted" not in cov


def test_f1_coverage_disclosure_present_and_zero_with_no_rules_configured(tmp_path):
    """BYTE-IDENTITY proof at the artifact level: the SAME grammarless
    files, but access_gates left at ScanConfig's own default ([]) -- every
    access_gate value stays `default`, and the coverage keys are
    present (honest empty state) but zero/empty."""
    from ambitgraph.config import ScanConfig
    from ambitgraph.inventory import build_inventory

    (tmp_path / "h.go").write_text(_KEYCARD_COMMENT_GO, encoding="utf-8",
                                   newline="\n")
    cfg = ScanConfig()      # access_gates default: []
    inv = build_inventory(tmp_path, cfg)
    art = sym.build_symbols_artifact(tmp_path, inv["manifest"], cfg)
    by_uid = {f["uid"]: f for f in art["files"]}
    assert by_uid["h.go"]["access_gate"] == cfg.access_gate_default
    cov = art["coverage"]
    assert cov["gate_skipped_no_grammar"] == 0
    assert cov["gate_skipped_no_grammar_files"] == []
    assert "gate_skipped_no_grammar_files_omitted" not in cov


def test_f1_gate_skipped_sample_cap_states_its_remainder(tmp_path):
    from ambitgraph.config import ScanConfig
    from ambitgraph.inventory import build_inventory

    n = sym.GATE_SKIPPED_NO_GRAMMAR_SAMPLE_CAP + 5
    for i in range(n):
        # This test's property -- the sample cap
        # discloses its remainder -- needs gate-skipped files, and
        # .go files are not gate-skipped.
        # So the subject is .css: markup and styles are GRAMMARLESS FOR LIFE, where
        # no symbol grammar is plausible. An extension that can gain a
        # grammar (as .rs has) would stop being gate-skipped the day it
        # does.
        (tmp_path / f"f{i:03d}.css").write_text(
            _KEYCARD_COMMENT_GO, encoding="utf-8", newline="\n")
    cfg = ScanConfig()
    cfg.access_gates = _KEYCARD_RULE
    inv = build_inventory(tmp_path, cfg)
    art = sym.build_symbols_artifact(tmp_path, inv["manifest"], cfg)
    cov = art["coverage"]
    assert cov["gate_skipped_no_grammar"] == n
    assert len(cov["gate_skipped_no_grammar_files"]) == (
        sym.GATE_SKIPPED_NO_GRAMMAR_SAMPLE_CAP)
    assert cov["gate_skipped_no_grammar_files_omitted"] == 5
