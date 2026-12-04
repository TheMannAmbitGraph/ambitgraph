"""The declared-vocabulary rule, and the retirement of `rule_agclass` into it.

WHY THIS EXISTS. A class prefix can move more than once (`ag-` -> `amg-`,
plus `amgb-`). A render law that bans one prefix, as `rule_agclass`
banned `ag-`, then leaves the only vocabulary guard that runs **incapable of
firing**, while nothing asserts the prefix that actually ships. That is
INVERTED COVERAGE: "the guard that executes is incapable of firing, and the
property that matters is unguarded."

Two halves, on purpose, because they catch different things:

  FOREIGN — an optional list of prefixes a caller forbids outright, passed to
  `rule_vocab` as `foreign`; a token carrying one is named foreign rather than
  merely undeclared. The tests below need no such list.

  VOCABULARY — a token outside the declared set fails, so the next unfamiliar
  prefix must be declared deliberately instead of arriving unnoticed. A
  known-bad list cannot do this: it catches only the prefixes someone thought
  of, and a vocabulary can move three times in a day.

These tests are BEHAVIOURAL. They never assert the contents of the declared
set — that set is measured from rendered output at build time, and a test that
pinned it would have to be edited in lockstep with it, which is how a guard
becomes a formality.
"""
import _render_law as law


# ---------------------------------------------------------------------------
# The VOCABULARY half — undeclared is the failure condition
# ---------------------------------------------------------------------------

def test_an_UNDECLARED_prefix_FAILS():
    """Planted undeclared violation. Half two of the vacuity proof.

    `zz-` is not in the declared set and never will be; if this ever passes,
    the rule has stopped enumerating and started permitting."""
    bad = law.rule_vocab('<div class="zz-widget">x</div>')
    assert bad, "an undeclared prefix must fail — that IS the rule"
    assert any("zz-widget" in b for b in bad)


def test_an_UNDECLARED_BARE_token_FAILS():
    """Bare tokens are declared too. A rule that exempted them would leave a
    whole shape of the vocabulary unguarded."""
    bad = law.rule_vocab('<div class="zzwidget">x</div>')
    assert bad, "an undeclared bare token must fail"


def test_a_DECLARED_prefix_passes():
    assert law.rule_vocab('<div class="amg-hero">x</div>') == []


def test_a_DECLARED_bare_token_passes():
    assert law.rule_vocab('<span class="badge">x</span>') == []


def test_a_multi_class_element_is_judged_TOKEN_BY_TOKEN():
    """One bad token among good ones must still fail: a page does not become
    legal by having mostly-legal classes on the element."""
    bad = law.rule_vocab('<div class="amg-card zz-widget">x</div>')
    assert bad and any("zz-widget" in b for b in bad)
    assert not any("amg-card" in b for b in bad)


# ---------------------------------------------------------------------------
# NOT A TAUTOLOGY — the rule must pass real pages
# ---------------------------------------------------------------------------

def test_the_rule_is_not_always_fail():
    """A rule that fails everything is as useless as one that fails nothing,
    and is far more likely to be silenced than fixed."""
    assert law.rule_vocab('<div class="amg-hero"><span class="cm-box">'
                          '</span></div>') == []


def test_the_rule_is_not_always_pass():
    """Guard the guard: prove the same call that returns [] above can return
    findings, so an empty result is a measurement rather than a default."""
    assert law.rule_vocab('<div class="zz-nope">x</div>') != []


def test_an_empty_document_passes_without_crashing():
    assert law.rule_vocab("") == []


# ---------------------------------------------------------------------------
# THE FOLD — rule_agclass retires INTO this rule, in every registry
# ---------------------------------------------------------------------------

def test_rule_agclass_is_GONE():
    """Retired, not left standing beside its replacement. Two rules that can
    disagree about the same property is the drift this fold removes."""
    assert not hasattr(law, "rule_agclass"), (
        "rule_agclass must be RETIRED INTO the vocabulary rule, not kept "
        "alongside it — it banned `ag-`, a prefix that no longer exists")


def test_the_three_registries_AGREE():
    """The fold touches RULES, _RULE_FUNCS and check()'s own dict. Unless
    something asserts they agree, and with RULES read by nothing else, a rule
    could be renamed in two places and silently kept in the third. This guards
    every change that touches the three registries."""
    reported = set(law.check("<html></html>"))
    assert set(law.RULES) == set(law._RULE_FUNCS), (
        "RULES and _RULE_FUNCS disagree — a rule exists in one registry only")
    assert set(law.RULES) == reported, (
        "RULES and check()'s own output disagree — a rule is registered but "
        "not reported, or reported but not registered")


def test_vocab_is_the_registered_name():
    assert "vocab" in law.RULES
    assert "agclass" not in law.RULES
    assert "vocab" in law.check("<html></html>")


# ---------------------------------------------------------------------------
# CURRENCY — the set is evidence with a date, and says so where it is edited
# ---------------------------------------------------------------------------

def test_the_declared_set_records_its_own_currency_rule():
    """A declared set is a measured claim with a timestamp. The reason must
    stand where the future editor stands, or the next prefix gets added to the
    code and not to the set — which is how a rule's set goes stale while
    parked."""
    import inspect

    src = inspect.getsource(law.rule_vocab)
    doc = (law.rule_vocab.__doc__ or "") + src
    assert "measured" in doc.lower(), (
        "the rule must record that its set is MEASURED, not inherited")
    assert "declare" in doc.lower(), (
        "the rule must tell the next editor to declare a new prefix HERE")


def test_the_declared_set_is_no_longer_PROVISIONAL():
    """The declared set must not be source-derived.

    A set measured from source UNDER-counts: classes built at
    render time (f-strings, concatenation) never appear as a literal
    class="…", so a source-derived set is not merely incomplete — it is wrong
    in the direction that passes review and fails on real pages. This test is
    the forcing function: it stays RED until the constants are replaced from
    the rendered census, so a provisional set cannot ship by being forgotten.
    """
    assert getattr(law, "_PROVISIONAL", False) is False, (
        "the declared set is still the SOURCE-derived provisional one — "
        "re-measure from rendered output and set _PROVISIONAL = False")
# ---------------------------------------------------------------------------
# THE REGISTRY GUARD — the declared set maintains itself against the theme
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# CASE — the declared half stays case-sensitive
# ---------------------------------------------------------------------------

def test_case_insensitivity_did_not_loosen_the_DECLARED_set():
    """A case-insensitive FOREIGN check must not make the DECLARED check
    case-insensitive too. This codebase is kebab-case; an upper-case variant
    of a declared prefix is not a token the product ships, and accepting it
    would widen the vocabulary as a side effect of the foreign check."""
    assert law.rule_vocab('<div class="AMG-Hero">x</div>') != [], (
        "an upper-case variant of a declared prefix must still fail")
    assert law.rule_vocab('<div class="BADGE">x</div>') != [], (
        "an upper-case variant of a declared bare token must still fail")
    # ...while the real lower-case ones still pass: the case rule costs no
    # declared token.
    assert law.rule_vocab('<div class="amg-hero"><span class="badge">'
                          '</span></div>') == []
