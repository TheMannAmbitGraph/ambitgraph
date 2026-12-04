"""tests/test_edges_ruby_blind.py -- the Ruby disclosure sentences of
ambitgraph/edges.py: the require load-path honesty split, the
two require_relative unresolved causes, and the three call-ceiling facts
(the paren-less lower bound, the shape-unreachable definer count, and the
ambiguous-name share). Every counter read here is one the Ruby include
lane / Ruby call lane already wired (RB_REQUIRE_LOADPATH_HELD and
siblings, rb_bare_call_lower_bound, rb_shape_unreachable_definers,
build_rb_definer_map) -- this file adds no new counting to either lane.
"""
from ambitgraph import edges
from ambitgraph import symbols as sym


# ===========================================================================
# rb_include_blind_sentences -- pure function of a coverage dict, the
# identical shape as edges.c_include_blind_sentences.
# ===========================================================================


def test_absent_causes_render_no_sentences():
    assert edges.rb_include_blind_sentences({}) == []


def test_require_loadpath_sentence_carries_the_honesty_ratio():
    """PIN: BOTH numbers, held and naming-in-
    repo, in the SAME sentence -- 56 held alone reads as 56 potentially
    missing connections when at most 1 could ever be drawn.
    revert the fix -- what goes red? Drop the naming-in-repo clause from
    the f-string (report only the held count) and this goes red -- "1"
    is absent from the rendered text, where this fixture expects it
    present beside "56"."""
    out = edges.rb_include_blind_sentences({
        edges.RB_REQUIRE_LOADPATH_HELD: 56,
        edges.RB_REQUIRE_NAMING_IN_REPO: 1,
    })
    assert len(out) == 1
    s = out[0]
    assert s.startswith(edges.RB_REQUIRE_LOADPATH_SENTENCE_PREFIX)
    assert "56" in s
    assert "1" in s
    assert s.langs == frozenset({"rb"})


def test_require_loadpath_sentence_states_zero_naming_in_repo_explicitly():
    """The honesty split's OTHER branch: naming_in_repo at 0 must still
    be legible in the prose, not merely a missing number -- the same
    "0 of them" shape edges.c_include_blind_sentences already uses for
    the C angle-include split."""
    out = edges.rb_include_blind_sentences({
        edges.RB_REQUIRE_LOADPATH_HELD: 10,
        edges.RB_REQUIRE_NAMING_IN_REPO: 0,
    })
    assert len(out) == 1
    assert "none" in out[0].lower() or "0" in out[0]


def test_require_relative_unresolved_and_absent_are_two_sentences():
    """PIN: two distinct causes (a name match elsewhere in the tree vs no
    candidate anywhere) get two distinct sentences, never merged --
    mirrors the C quoted-include split (system/absent/unresolved as three
    separate sentences, never one).
    revert the fix -- what goes red? Merge both causes into one sentence
    keyed on their sum and this goes red -- len(out) == 1 instead of 2."""
    out = edges.rb_include_blind_sentences({
        edges.RB_REQUIRE_RELATIVE_UNRESOLVED: 3,
        edges.RB_REQUIRE_RELATIVE_UNRESOLVED_ABSENT: 5,
    })
    assert len(out) == 2
    unresolved = next(
        s for s in out
        if s.startswith(edges.RB_REQUIRE_RELATIVE_UNRESOLVED_SENTENCE_PREFIX))
    absent = next(
        s for s in out
        if s.startswith(
            edges.RB_REQUIRE_RELATIVE_UNRESOLVED_ABSENT_SENTENCE_PREFIX))
    assert "3" in unresolved and "5" not in unresolved
    assert "5" in absent and "3" not in absent
    for s in out:
        assert s.langs == frozenset({"rb"})


def test_no_include_sentence_carries_a_render_law_escaped_character():
    out = edges.rb_include_blind_sentences({
        edges.RB_REQUIRE_LOADPATH_HELD: 1,
        edges.RB_REQUIRE_NAMING_IN_REPO: 1,
        edges.RB_REQUIRE_RELATIVE_UNRESOLVED: 1,
        edges.RB_REQUIRE_RELATIVE_UNRESOLVED_ABSENT: 1,
    })
    assert len(out) == 3
    for s in out:
        assert not any(ch in s for ch in "'\"&<>"), s[:60]


# ===========================================================================
# rb_call_blind_sentences -- THE CALL CEILING, three facts.
# ===========================================================================


def test_bare_call_lower_bound_says_exact_count_is_impossible_not_uncountable():
    """The wording is "an EXACT count is impossible", never "it cannot
    be counted" -- a lower bound IS shipped, and that
    second phrasing would contradict the very number in the same
    sentence.
    revert the fix -- what goes red? Reword the prefix to say the count
    "cannot be counted" and this goes red on the literal string check."""
    out = edges.rb_call_blind_sentences({
        edges.RB_CALL_BARE_LOWER_BOUND: 243,
    })
    assert len(out) == 1
    s = out[0]
    assert s.startswith(edges.RB_CALL_BARE_LOWER_BOUND_SENTENCE_PREFIX)
    assert "an EXACT count" in s and "impossible" in s
    assert "cannot be counted" not in s
    assert "243" in s
    assert s.langs == frozenset({"rb"})


def test_shape_unreachable_sentence_carries_its_count():
    out = edges.rb_call_blind_sentences({
        edges.RB_CALL_SHAPE_UNREACHABLE: 18,
    })
    assert len(out) == 1
    assert out[0].startswith(edges.RB_CALL_SHAPE_UNREACHABLE_SENTENCE_PREFIX)
    assert "18" in out[0]


def test_ambiguous_share_sentence_carries_both_the_ambiguous_and_distinct_counts():
    """The share is a fraction: naming the ambiguous count alone, with no
    denominator, tells a reader nothing about how large a slice of the
    callable surface it is.
    revert the fix -- what goes red? Drop the distinct-pool count from
    the f-string and this goes red -- "462" absent, where this fixture
    expects it present beside "66"."""
    out = edges.rb_call_blind_sentences({
        edges.RB_CALL_DEFINER_POOL_DISTINCT: 462,
        edges.RB_CALL_DEFINER_POOL_AMBIGUOUS: 66,
    })
    assert len(out) == 1
    s = out[0]
    assert s.startswith(edges.RB_CALL_AMBIGUOUS_SHARE_SENTENCE_PREFIX)
    assert "66" in s
    assert "462" in s
    assert s.langs == frozenset({"rb"})


def test_ambiguous_share_sentence_absent_when_the_pool_is_empty():
    """No definer pool at all (no Ruby files, or none pass the length/
    core-name filter) means no denominator -- rendering "0 of 0" would be
    a division-by-zero away from a crash and says nothing useful either
    way."""
    assert edges.rb_call_blind_sentences(
        {edges.RB_CALL_DEFINER_POOL_DISTINCT: 0,
         edges.RB_CALL_DEFINER_POOL_AMBIGUOUS: 0}) == []


def test_no_call_sentence_carries_a_render_law_escaped_character():
    out = edges.rb_call_blind_sentences({
        edges.RB_CALL_BARE_LOWER_BOUND: 1,
        edges.RB_CALL_SHAPE_UNREACHABLE: 1,
        edges.RB_CALL_DEFINER_POOL_DISTINCT: 2,
        edges.RB_CALL_DEFINER_POOL_AMBIGUOUS: 1,
    })
    assert len(out) == 3
    for s in out:
        assert not any(ch in s for ch in "'\"&<>"), s[:60]


def test_all_call_ceiling_sentences_are_tagged_rb_only_never_joining_the_shared_one():
    """Ruby gets its OWN {"rb"}-tagged ceiling
    sentence and never joins CALL_GRAPH_BLIND_SENTENCE (whose own words
    name the JSP/Java/C namespace and would be FALSE on a Ruby page).
    revert the fix -- what goes red? Tag a ceiling sentence with
    CALL_GRAPH_BLIND_SENTENCE.langs (jsp|jspf|java|c) instead of {"rb"}
    and this goes red on the langs equality check."""
    out = edges.rb_call_blind_sentences({
        edges.RB_CALL_BARE_LOWER_BOUND: 1,
        edges.RB_CALL_SHAPE_UNREACHABLE: 1,
        edges.RB_CALL_DEFINER_POOL_DISTINCT: 2,
        edges.RB_CALL_DEFINER_POOL_AMBIGUOUS: 1,
    })
    for s in out:
        assert s.langs == frozenset({"rb"})
    assert edges.CALL_GRAPH_BLIND_SENTENCE.langs != frozenset({"rb"})
    assert not any(
        s in edges.CALL_GRAPH_BLIND_SENTENCE or edges.CALL_GRAPH_BLIND_SENTENCE
        in s for s in out)


# ===========================================================================
# End to end: real functions, real files, the two-stage wiring inside
# build_edges_artifact (compute once, publish as a coverage key, build
# the sentence from that same key).
# ===========================================================================


def _cfg():
    from ambitgraph.config import ScanConfig
    return ScanConfig()


def _artifacts(tmp_path, files: dict):
    from ambitgraph.inventory import build_inventory
    repo = tmp_path / "repo"
    for name, text in files.items():
        p = repo / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")
    cfg = _cfg()
    inv = build_inventory(repo, cfg)
    sym_art = sym.build_symbols_artifact(repo, inv["manifest"], cfg)
    edges_art = edges.build_edges_artifact(repo, sym_art, cfg)
    return sym_art, edges_art


def test_a_real_scan_with_a_held_require_publishes_the_matching_sentence(
        tmp_path):
    """revert the fix -- what goes red? Stop copying
    RB_CALL_BARE_LOWER_BOUND onto the final coverage dict (leave it only
    in the working accumulator) and this goes red with a KeyError on
    coverage["rb_call_bare_lower_bound"]."""
    _, art = _artifacts(tmp_path, {"a.rb": (
        "require \"json\"\n"
        "def go\nend\n"
    )})
    cov = art["coverage"]
    assert cov[edges.RB_REQUIRE_LOADPATH_HELD] == 1
    matches = [s for s in cov["blind"]
              if s.startswith(edges.RB_REQUIRE_LOADPATH_SENTENCE_PREFIX)]
    assert len(matches) == 1
    assert "1" in matches[0]


def test_a_real_scan_publishes_the_call_ceiling_coverage_keys_and_sentences(
        tmp_path):
    """A real two-file Ruby scan where one 4+ char, non-core method name
    (`assist`) is defined in both files (ambiguous), and one paren-less
    predicate call site exists -- proves the whole call-ceiling chain
    runs end to end, coverage keys and rendered sentences alike, through
    the real pipeline rather than a hand-built coverage dict.
    revert the fix -- what goes red? Never call rb_call_blind_sentences
    from build_edges_artifact (drop the blind.extend(...) line) and this
    goes red -- none of the three RB_CALL_* prefixes appear anywhere in
    coverage["blind"], where this fixture expects at least one."""
    _, art = _artifacts(tmp_path, {
        "a.rb": "class A\n  def assist\n  end\nend\n",
        "b.rb": "class B\n  def assist\n  end\n"
               "  def check\n    valid?\n  end\nend\n",
    })
    cov = art["coverage"]
    assert edges.RB_CALL_DEFINER_POOL_DISTINCT in cov
    assert cov[edges.RB_CALL_DEFINER_POOL_AMBIGUOUS] >= 1
    prefixes = (edges.RB_CALL_BARE_LOWER_BOUND_SENTENCE_PREFIX,
               edges.RB_CALL_SHAPE_UNREACHABLE_SENTENCE_PREFIX,
               edges.RB_CALL_AMBIGUOUS_SHARE_SENTENCE_PREFIX)
    assert any(s.startswith(p) for s in cov["blind"] for p in prefixes)


def test_a_non_ruby_scan_carries_none_of_the_new_rb_call_coverage_keys(
        tmp_path):
    """Golden-neutrality shape: an all-Python repo never even computes
    (let alone publishes) the Ruby call-ceiling facts."""
    _, art = _artifacts(tmp_path, {"a.py": "def f():\n    return 1\n"})
    cov = art["coverage"]
    for key in (edges.RB_CALL_BARE_LOWER_BOUND,
               edges.RB_CALL_SHAPE_UNREACHABLE,
               edges.RB_CALL_DEFINER_POOL_DISTINCT,
               edges.RB_CALL_DEFINER_POOL_AMBIGUOUS,
               edges.RB_REQUIRE_LOADPATH_HELD,
               edges.RB_REQUIRE_NAMING_IN_REPO):
        assert key not in cov
    assert not any(getattr(s, "langs", frozenset()) == frozenset({"rb"})
                  for s in cov["blind"])
