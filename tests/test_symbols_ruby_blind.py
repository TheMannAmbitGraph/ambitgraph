"""tests/test_symbols_ruby_blind.py -- the Ruby disclosure sentences of
ambitgraph/symbols.py: two static, universal-to-Ruby facts
(BLIND_SENTENCES entries, tagged {"rb"}) and the per-scan facts built by
rb_symbol_blind_sentences from the SAME coverage cell the artifact
publishes (RB_HELD_COUNTS/RB_DEFINITION_REFUSALS's own tokens, plus the
separately-walked rb_visibility_unstated_methods population).

Every RB_HELD_COUNTS/RB_DEFINITION_REFUSALS counter this file reads is one
extract_ruby_symbols counts itself -- this file does no counting of its
own and never calls that function directly to mutate global state beyond
what its own fixtures need.
"""
from pathlib import Path

from ambitgraph import symbols as sym


# ===========================================================================
# The two static, universal-to-Ruby capability sentences.
# ===========================================================================


def test_heredoc_and_percent_literal_sentences_are_shipped_tagged_rb():
    """Both facts are STRUCTURAL (true of the instrument on every scan,
    never data-dependent -- no counter anywhere tracks a heredoc body or a
    percent literal seen), so they are module-level BLIND_SENTENCES
    entries, not built per scan -- the same shape as most of the C
    grammar's own static gaps (a C #define, a K&R definition, ...), never
    the C include lane's per-scan four.
    revert the fix -- what goes red? Drop `langs=frozenset({"rb"})` from
    either entry and the reverted code returns frozenset() from
    `getattr(s, "langs", frozenset())` for it, where this fixture expects
    frozenset({"rb"}) -- and it would render on every run, including one
    holding no Ruby unit at all."""
    heredoc = next((s for s in sym.BLIND_SENTENCES
                    if "heredoc" in s.lower()), None)
    percent = next((s for s in sym.BLIND_SENTENCES
                    if "percent literal" in s.lower()), None)
    assert heredoc is not None, "no heredoc-as-text sentence found"
    assert percent is not None, "no percent-literal sentence found"
    assert heredoc.langs == frozenset({"rb"})
    assert percent.langs == frozenset({"rb"})
    # Neither carries a scan count -- a static fact names no number.
    assert not any(ch.isdigit() for ch in heredoc)
    assert not any(ch.isdigit() for ch in percent)


# ===========================================================================
# rb_visibility_unstated_methods: the population a marker count alone
# understates. Fixtures reuse extract_ruby_symbols's own scope-stack rules
# (class/module/singleton push a frame; every other construct does not),
# so a fixture proving one also proves the other reads the identical
# scope the real extractor would have read.
# ===========================================================================


def _files_for(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8", newline="\n")
    return [{"uid": name, "lang": "rb"}]


def test_a_bare_private_marker_counts_every_method_after_it_in_scope(
        tmp_path):
    """PIN: the core case. Two methods after a bare `private` marker are
    both counted; the one method before it is not.
    revert the fix -- what goes red? Read the regime from the marker's
    OWN line instead of from the enclosing scope's mutated state (e.g.
    check `stripped` at the def line for a marker keyword) and this goes
    red -- 0 instead of 2, because a def line itself never matches
    _RB_VIS_BARE_RX."""
    files = _files_for(tmp_path, "a.rb", (
        "class Foo\n"
        "  def before\n"
        "  end\n"
        "  private\n"
        "  def one\n"
        "  end\n"
        "  def two\n"
        "  end\n"
        "end\n"
    ))
    assert sym.rb_visibility_unstated_methods(files, tmp_path) == 2


def test_public_marker_resets_the_regime_back_to_stated(tmp_path):
    """PIN: `public` is not a fourth counted regime -- it is the reset.
    revert the fix -- what goes red? Treat every non-empty keyword
    (public included) as a counted regime (`stack[-1] = (col, keyword)`
    unconditionally) and this goes red -- 3 instead of 1, `after` wrongly
    joining `during`."""
    files = _files_for(tmp_path, "a.rb", (
        "class Foo\n"
        "  private\n"
        "  def during\n"
        "  end\n"
        "  public\n"
        "  def after\n"
        "  end\n"
        "end\n"
    ))
    assert sym.rb_visibility_unstated_methods(files, tmp_path) == 1


def test_protected_and_module_function_both_count_toward_the_same_total(
        tmp_path):
    """PIN: all three keywords (private/protected/module_function) count
    -- not private alone.
    revert the fix -- what goes red? Narrow the counted-regime check to
    `regime == "private"` only and this goes red -- 1 instead of 3."""
    files = _files_for(tmp_path, "a.rb", (
        "class Foo\n"
        "  protected\n"
        "  def a\n"
        "  end\n"
        "  module_function\n"
        "  def b\n"
        "  end\n"
        "  private\n"
        "  def c\n"
        "  end\n"
        "end\n"
    ))
    assert sym.rb_visibility_unstated_methods(files, tmp_path) == 3


def test_a_nested_class_resets_the_regime_for_its_own_body(tmp_path):
    """PIN: visibility state does not leak across a class boundary --
    real Ruby semantics start every new class/module body at the public
    default, and this walk's scope push already models that (a new
    frame's regime starts at None).
    revert the fix -- what goes red? Push a nested class frame carrying
    the ENCLOSING scope's own regime instead of None and this goes red --
    2 instead of 1, `nested_method` wrongly counted."""
    files = _files_for(tmp_path, "a.rb", (
        "class Outer\n"
        "  private\n"
        "  def outer_method\n"
        "  end\n"
        "  class Inner\n"
        "    def nested_method\n"
        "    end\n"
        "  end\n"
        "end\n"
    ))
    assert sym.rb_visibility_unstated_methods(files, tmp_path) == 1


def test_a_refused_definition_is_never_counted_toward_unstated(tmp_path):
    """A def the extractor refuses (a receiver naming a local variable) mints
    no symbol at all, so it must not inflate a population of "methods
    whose visibility is not stated" -- there is no method row for it to
    be true or false about.
    revert the fix -- what goes red? Count every def LINE regardless of
    receiver-refusal and this goes red -- 1 instead of 0."""
    files = _files_for(tmp_path, "a.rb", (
        "class Foo\n"
        "  private\n"
        "  def obj.close\n"
        "  end\n"
        "end\n"
    ))
    assert sym.rb_visibility_unstated_methods(files, tmp_path) == 0


def test_zero_ruby_files_costs_nothing(tmp_path):
    """The golden-neutrality shape: a repo with no rb unit returns 0
    without raising, cheaply (no per-language branch fires)."""
    assert sym.rb_visibility_unstated_methods([], tmp_path) == 0
    assert sym.rb_visibility_unstated_methods(
        [{"uid": "a.py", "lang": "py"}], tmp_path) == 0


# ===========================================================================
# rb_symbol_blind_sentences: pure function of a coverage-shaped dict.
# ===========================================================================


def test_absent_causes_render_no_sentences_at_all():
    """The C-precedent posture: a coverage dict naming none of the causes
    produces an empty list, never a sentence naming zero."""
    assert sym.rb_symbol_blind_sentences({}) == []


def test_method_name_refused_sentence_carries_its_count():
    out = sym.rb_symbol_blind_sentences(
        {"rb_definitions_refused": {"method_name_refused": 3}})
    assert len(out) == 1
    s = out[0]
    assert s.startswith(sym.RB_METHOD_NAME_REFUSED_SENTENCE_PREFIX)
    assert s.langs == frozenset({"rb"})
    assert "3" in s


def test_singleton_on_object_sentence_carries_its_count():
    out = sym.rb_symbol_blind_sentences(
        {"rb_definitions_refused": {"rb_singleton_on_object_refused": 48}})
    assert len(out) == 1
    assert out[0].startswith(sym.RB_SINGLETON_ON_OBJECT_SENTENCE_PREFIX)
    assert "48" in out[0]


def test_visibility_sentence_carries_both_the_marker_and_unstated_counts():
    """MINIMUM PIN: the sentence must carry BOTH numbers,
    not only the marker count -- the marker count alone is exactly the
    dishonest reading this sentence exists to correct.
    revert the fix -- what goes red? Build the sentence from `marker`
    alone (drop `unstated` from the f-string) and this goes red -- "100"
    is absent from the rendered text, where this fixture expects it
    present beside "29"."""
    out = sym.rb_symbol_blind_sentences({
        "rb_visibility_marker_held": 29,
        sym.RB_VISIBILITY_UNSTATED_METHODS: 100,
    })
    assert len(out) == 1
    s = out[0]
    assert s.startswith(sym.RB_VISIBILITY_SENTENCE_PREFIX)
    assert "29" in s
    assert "100" in s
    assert s.langs == frozenset({"rb"})


def test_visibility_sentence_absent_when_both_causes_are_zero():
    assert sym.rb_symbol_blind_sentences(
        {"rb_visibility_marker_held": 0,
         sym.RB_VISIBILITY_UNSTATED_METHODS: 0}) == []


def test_metaprogramming_attr_family_and_rest_are_two_distinct_sentences():
    """PIN: two facts, not one -- the attr_* family (certain, unread
    methods) and the rest (uncertain -- may or may not create a method,
    under an unpredictable name) are never merged into a single count.
    revert the fix -- what goes red? Sum both families into ONE sentence
    and this goes red -- len(out) == 1 instead of 2, and the merged
    sentence would carry a single count (41) neither pin expects."""
    out = sym.rb_symbol_blind_sentences({
        sym.RB_META_ATTR_HELD: 41,
        sym.RB_META_OTHER_HELD: 30,
    })
    assert len(out) == 2
    attr = next(s for s in out
               if s.startswith(sym.RB_META_ATTR_SENTENCE_PREFIX))
    rest = next(s for s in out
               if s.startswith(sym.RB_META_REST_SENTENCE_PREFIX))
    assert "41" in attr and "30" not in attr
    assert "30" in rest and "41" not in rest
    assert attr.langs == frozenset({"rb"})
    assert rest.langs == frozenset({"rb"})


def test_same_line_compound_sentence_carries_its_count():
    out = sym.rb_symbol_blind_sentences({"rb_same_line_compound_held": 122})
    assert len(out) == 1
    assert out[0].startswith(sym.RB_SAME_LINE_COMPOUND_SENTENCE_PREFIX)
    assert "122" in out[0]


def test_block_scope_owner_sentence_carries_its_count():
    out = sym.rb_symbol_blind_sentences({"rb_block_scope_owner_held": 94})
    assert len(out) == 1
    assert out[0].startswith(sym.RB_BLOCK_SCOPE_OWNER_SENTENCE_PREFIX)
    assert "94" in out[0]


def test_every_symbol_sentence_carries_no_render_law_escaped_character():
    """Same discipline as ambitgraph.edges.c_include_blind_sentences:
    these are rendered unescaped-vs-escaped-compared, so an apostrophe, a
    quote, an ampersand, or an angle bracket in the prose breaks that
    comparison.
    revert the fix -- what goes red? Write any one sentence with a
    contraction or a literal `<<`/`class << self` fragment and this goes
    red on that character."""
    out = sym.rb_symbol_blind_sentences({
        "rb_definitions_refused": {"method_name_refused": 1,
                                   "rb_singleton_on_object_refused": 1},
        "rb_visibility_marker_held": 1,
        sym.RB_VISIBILITY_UNSTATED_METHODS: 1,
        sym.RB_META_ATTR_HELD: 1,
        sym.RB_META_OTHER_HELD: 1,
        "rb_same_line_compound_held": 1,
        "rb_block_scope_owner_held": 1,
    })
    assert len(out) == 7
    for s in out:
        assert not any(ch in s for ch in "'\"&<>"), s[:60]


def test_all_seven_per_scan_sentences_are_tagged_rb_and_all_are_strings():
    out = sym.rb_symbol_blind_sentences({
        "rb_definitions_refused": {"method_name_refused": 1,
                                   "rb_singleton_on_object_refused": 1},
        "rb_visibility_marker_held": 1,
        sym.RB_VISIBILITY_UNSTATED_METHODS: 1,
        sym.RB_META_ATTR_HELD: 1,
        sym.RB_META_OTHER_HELD: 1,
        "rb_same_line_compound_held": 1,
        "rb_block_scope_owner_held": 1,
    })
    assert len(out) == 7
    for s in out:
        assert isinstance(s, sym.BlindSentence)
        assert isinstance(s, str)
        assert s.langs == frozenset({"rb"})


# ===========================================================================
# The clear/read cycle inside build_symbols_artifact, through a real scan.
# ===========================================================================


def _cfg():
    from ambitgraph.config import ScanConfig
    return ScanConfig()


def _build(tmp_path, files: dict) -> dict:
    from ambitgraph.inventory import build_inventory
    repo = tmp_path / "repo"
    for name, text in files.items():
        p = repo / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")
    cfg = _cfg()
    inv = build_inventory(repo, cfg)
    return sym.build_symbols_artifact(repo, inv["manifest"], cfg)


def test_a_ruby_scan_publishes_the_raw_counts_and_the_matching_sentences(
        tmp_path):
    """End to end: a real scan with a bare private marker publishes BOTH
    the flat coverage keys (machine-readable) and a rendered sentence
    (human-readable) carrying the identical numbers -- one value, read
    once, so the two can never disagree.
    revert the fix -- what goes red? Stop copying RB_HELD_COUNTS onto the
    artifact's coverage dict (comment out the RB_HELD_TOKENS loop) and
    this goes red with a KeyError on `coverage["rb_visibility_marker_
    held"]`, where this fixture expects 1."""
    art = _build(tmp_path, {"a.rb": (
        "class Foo\n"
        "  private\n"
        "  def one\n"
        "  end\n"
        "end\n"
    )})
    cov = art["coverage"]
    assert cov["rb_visibility_marker_held"] == 1
    assert cov[sym.RB_VISIBILITY_UNSTATED_METHODS] == 1
    matches = [s for s in cov["blind"]
              if s.startswith(sym.RB_VISIBILITY_SENTENCE_PREFIX)]
    assert len(matches) == 1
    assert "1" in matches[0]


def test_a_non_ruby_scan_is_byte_unaffected_by_the_rb_clear_read_cycle(
        tmp_path):
    """The golden-neutrality shape, proven through the real artifact
    builder: a scan holding no .rb file carries none of the RB_*
    coverage keys at all -- absent, never present-and-zero.
    revert the fix -- what goes red? Drop the `if RB_HELD_COUNTS or ...`
    guard (always copy the keys) and this goes red -- "rb_same_line_
    compound_held" appears as 0 in coverage, where this fixture expects
    the key absent entirely."""
    art = _build(tmp_path, {"a.py": "def f():\n    return 1\n"})
    cov = art["coverage"]
    for key in sym.RB_HELD_TOKENS:
        assert key not in cov
    assert "rb_definitions_refused" not in cov
    assert sym.RB_VISIBILITY_UNSTATED_METHODS not in cov
    rb_tagged_present = [s for s in cov["blind"]
                        if getattr(s, "langs", frozenset())
                        == frozenset({"rb"})]
    # The two STATIC sentences are always present in the raw artifact
    # (unconditional module constants) -- only the PER-SCAN ones are
    # conditional on this scan's own counters. Both kinds carry the "rb"
    # tag and are filtered out later, at export time, by codelib.py.
    assert len(rb_tagged_present) == 2


def test_calling_rb_symbol_blind_sentences_twice_on_the_same_coverage_agrees(
        tmp_path):
    """The re-render precedent (ambitgraph.codelib._declared_blind_langs
    calls the SAME builder again, later, from the published coverage
    dict): calling it twice on an identical input must return identical
    text, so registering a sentence for its language tag never risks
    seeing a different string than the one actually shipped."""
    art = _build(tmp_path, {"a.rb": (
        "class Foo\n"
        "  attr_reader :x\n"
        "end\n"
    )})
    cov = art["coverage"]
    once = sym.rb_symbol_blind_sentences(cov)
    twice = sym.rb_symbol_blind_sentences(dict(cov))
    assert once == twice
    assert len(once) == 1
    assert once[0].startswith(sym.RB_META_ATTR_SENTENCE_PREFIX)
