"""THE FORBIDDEN STATES OF LANGUAGE ADMISSION, as invariants.

Properties that must hold at ANY tree state -- not "in the same commit",
which is a property of history that a rebase or a split merge does not
preserve. Prose saying "these edits are atomic" enforces nothing; these do.

Each guard states the forbidden state it makes unreachable, and each carries
its REVERT STORY: the specific edit that turns it red. A guard whose revert
has never been executed is a guard nobody has proven can fail. The guard
roster is the parametrised list at the foot of this file, which asserts that
every member names its own forbidden state -- so the roster is read there and
is never restated as a count here, where it would rot as guards are added.

WHY GUARDS LIKE THESE. A language joining the engine touches several lists
that must agree, and every disagreement below is a real defect:

  - an extension in BOTH admission lists -> the double-admission defect
    (orchestrate concatenates them and returns a duplicated tuple into
    Plan.include_ext)
  - a LangSpec naming an extractor with no dispatch entry -> KeyError on any
    pipeline scan of that extension
  - an extension keyed in the grammarless blanking table that HAS a grammar
    -> the table's own stated invariant broken, and its completeness claim
    silently false
  - an extension keyed in that table that NO admission source admits -> dead
    configuration the pipeline can never reach, which otherwise only a
    hand-typed expected-key literal could catch

These are ORDER-INDEPENDENT and carry no extension literals: they hold before
any new language is added, after all of them, and at every point between.
That is deliberate -- languages are added to the admission tuple
independently, and an expected literal depends on the order they are merged,
so a guard that hard-typed one would go red for whichever language is merged
first, for a reason unrelated to the property. The grammarless table's
membership guard is derived for exactly that reason: it reads what the tree
declares instead of restating it, so adding one language cannot redden
another language's pin.
"""
import pytest

from ambit_map import orchestrate as orch
from ambitgraph import langs
from ambitgraph import symbols as sym


def _every_admitted_extension() -> set:
    """Collects every file extension that any admission source lets into a scan.

    Reads the three sources that actually ADMIT: the engine's own default
    include tuple, every LangSpec's declared admission_exts, and the map's
    extra include tuple. The domain lives in one function so two guards asking
    "is this extension admitted?" cannot answer from different lists -- a
    domain that reads two of the three sources is a blind spot.

    DELIBERATELY NARROWER THAN THE RESOLUTION GUARD'S DOMAIN, which also
    unions every LangSpec's naming_exts. Those are the extensions
    `lang_for_ext` maps, not extensions anything admits -- `.mjs` and `.cjs`
    are named without being admitted by any list -- so they do not belong in
    an answer about admission. The difference cannot change a verdict about
    grammarless membership either way: an extension in naming_exts resolves to
    a tag by the very construction of the lookup, so it always has a grammar
    and is always subtracted out.
    """
    engine_defaults = set(langs.ENGINE_DEFAULT_INCLUDE_EXT)
    # every extension any LangSpec claims admission for, flattened over specs
    langspec_admissions = {ext for spec in langs.LANGS
                           for ext in spec.admission_exts}
    map_extras = set(orch.MAPLLM_EXTRA_INCLUDE_EXT)
    return engine_defaults | langspec_admissions | map_extras


def _grammarless_membership_faults(table_keys, admitted_extensions):
    """Reports every way the grammarless blanking table's membership can
    disagree with the tree that determines it.

    Membership is not a judgement call: an extension belongs in that table
    exactly when some admission source lets it into a scan AND no LangSpec
    gives it a grammar. Three disagreements are therefore possible, and all
    three are returned rather than the first, so that whoever fixes one sees
    the others in the same failure:

      missing     admitted and ungrammared, yet NOT keyed -- scanned by the
                  pipeline and understood by nothing
      grammared   keyed although a LangSpec now names it -- the table's own
                  stated invariant broken
      unadmitted  keyed although NO admission source claims it -- a config
                  nothing can ever reach

    Takes its two inputs as arguments rather than reading the tree, so each
    class can be exercised on a constructed fixture; the guard that reads the
    real tree passes the real values in.
    """
    # an extension carries a grammar exactly when lang_for_ext resolves it
    every_extension_named = set(table_keys) | set(admitted_extensions)
    grammared_extensions = {ext for ext in every_extension_named
                            if sym.lang_for_ext(ext) is not None}
    missing = sorted(ext for ext in admitted_extensions
                     if ext not in grammared_extensions
                     and ext not in table_keys)
    grammared = sorted(ext for ext in table_keys
                       if ext in grammared_extensions)
    unadmitted = sorted(ext for ext in table_keys
                        if ext not in admitted_extensions)
    return missing, grammared, unadmitted


def test_no_extension_is_admitted_by_both_lists():
    """FORBIDDEN: an extension in ENGINE_DEFAULT_INCLUDE_EXT *and* in
    MAPLLM_EXTRA_INCLUDE_EXT.

    `orchestrate` concatenates the two, so an extension in both arrives twice
    in `Plan.include_ext`. The lists mean different things -- one is what the
    engine reads, the other is what the map admits WITHOUT a grammar -- and a
    language that has graduated from the second to the first must leave the
    second in the same breath.

    REVERT-RED: put `.cpp` back into MAPLLM_EXTRA_INCLUDE_EXT after it joins
    the engine tuple, or add an engine extension to the extra list."""
    both = set(langs.ENGINE_DEFAULT_INCLUDE_EXT) & set(
        orch.MAPLLM_EXTRA_INCLUDE_EXT)
    assert not both, (
        "double admission: %s appear in BOTH the engine tuple and the mapllm "
        "extra list; orchestrate concatenates them, so these arrive twice in "
        "Plan.include_ext" % sorted(both))


def test_every_langspec_extractor_has_a_dispatch_entry_and_back():
    """FORBIDDEN, IN BOTH DIRECTIONS: a LangSpec naming an extractor that
    `symbols._EXTRACTORS` does not carry, or a dispatch entry no LangSpec
    names.

    `_EXTRACTORS` is a hand-written dict consumed as a bare bracket lookup
    with no fallback, so the first direction is a KeyError on any scan of that
    language. The second direction is dead dispatch -- a language the map can
    reach through the table but which no declaration admits.

    The pair is asserted TOGETHER because a one-directional check passes while
    the other half rots, and the two edits are the atomic unit this guard
    exists to enforce.

    REVERT-RED: add a LangSpec without its `_EXTRACTORS` entry (or the
    reverse) and this goes red at collection time for every scan."""
    declared = {s.extractor.fn_name for s in langs.LANGS
                if s.extractor is not None}
    dispatch_fns = {fn.__name__ for fn in sym._EXTRACTORS.values()}
    missing = declared - dispatch_fns
    assert not missing, (
        "LangSpec names %s but symbols._EXTRACTORS has no entry -- a bare "
        "bracket lookup with no fallback, so this is a KeyError on any "
        "pipeline scan of that language" % sorted(missing))
    orphaned = dispatch_fns - declared
    assert not orphaned, (
        "symbols._EXTRACTORS dispatches to %s which no LangSpec names -- dead "
        "dispatch, reachable through the table and admitted by no declaration"
        % sorted(orphaned))


def test_every_grammarless_key_really_has_no_grammar():
    """FORBIDDEN: an extension keyed in `_GRAMMARLESS_BLANK_CONFIG` for which
    `lang_for_ext` returns a language.

    That table's own stated invariant is that every key it holds has no symbol
    grammar. An extension that gains one must LEAVE the table in the same
    change -- the `.c`/`.h` precedent, which left it the moment they gained a
    real LangSpec.

    REVERT-RED: add a LangSpec for an extension without removing its
    grammarless entry."""
    offenders = sorted(k for k in langs._GRAMMARLESS_BLANK_CONFIG
                       if sym.lang_for_ext(k) is not None)
    assert not offenders, (
        "%s are keyed in _GRAMMARLESS_BLANK_CONFIG but lang_for_ext returns a "
        "language for them -- the table's invariant is broken and its "
        "completeness claim is silently false" % offenders)


def test_every_admitted_extension_resolves_to_a_grammar_or_a_grammarless_config():
    """FORBIDDEN: an extension admitted by ANY admission source for which
    `lang_for_ext` returns None AND which is absent from
    `_GRAMMARLESS_BLANK_CONFIG`.

    Such an extension is scanned by the pipeline and then understood by
    NOTHING: the three strict blanking seams raise on it, on a USER'S SCAN
    rather than in a suite. The other three guards in this file forbid two lists
    disagreeing, a LangSpec without its dispatch entry, and a mislabelled
    grammarless key -- NONE of them forbids admission without ANY resolution.

    ==> THE DOMAIN IS ALL THREE ADMISSION SOURCES. MAPLLM_EXTRA_INCLUDE_EXT
    is what the map admits WITHOUT a grammar (the words of
    test_no_extension_is_admitted_by_both_lists above), so its members are
    scanned by the pipeline and their ONLY legal resolution is the
    grammarless config -- the exact forbidden state this guard exists for,
    with no grammar ever coming. A domain that read two of the three
    admission sources would be scope camouflage: green over engine+LangSpec
    while a mapllm-admitted extension could resolve to nothing, unwatched.
    EXTENDING A CLASS'S DOMAIN EXTENDS ITS CENSUS -- the counts below are
    measured over the whole three-source domain, not carried over from a
    narrower one.

    ==> WHOSE SAFETY THIS IS. A language whose admission and grammar arrive
    in one commit never creates the forbidden state, so no single language's
    history justifies this guard; a guard justified only by a case that no
    longer exists quietly becomes ceremony. THIS ONE EARNS ITS PLACE ON THE
    GENERAL PROPERTY: it holds at any tree state, so a future rebase, split
    merge, or reordering cannot recreate the forbidden state without
    reddening. It is the safety of every language added later whose
    admission commit is not atomic.

    ==> ORDER-INDEPENDENT AND CARRYING NO EXTENSION LITERALS, like its three
    siblings. It names no `.swift`, no `.cs`, nothing: it enumerates whatever
    the two lists hold and asserts the forbidden bucket is empty. A guard that
    hard-typed the current members would redden for whichever language is
    added next, for a reason unrelated to the property it guards.

    ==> AND IT ASSERTS ITS OWN SUBJECT EXISTS. A guard that iterates a list is
    only as real as the list: if the admission sources came back empty, the
    forbidden bucket would be empty too and this test would pass over nothing.
    The floor assertions below are what enforce that, and they are deliberately
    floors rather than exact counts: every extension this domain holds either
    resolves to a grammar or carries a grammarless entry, and the SPLIT between
    those two moves every time a language is added. A docstring restating the
    current split has nothing reading it, so it goes stale at the next addition
    while still reading as measured. The split is derived where it is needed:
    the grammarless half is compared to the tree by the membership guard below.
    """
    admitted = set(langs.ENGINE_DEFAULT_INCLUDE_EXT)
    for spec in langs.LANGS:
        admitted |= set(spec.admission_exts) | set(spec.naming_exts)
    # The two-source union is held apart so the third source's contribution is
    # assertable below -- a union built in one expression can never say which
    # arm supplied what.
    engine_and_langspec = set(admitted)
    # THE THIRD SOURCE: what the map admits WITHOUT a grammar. Bound at the
    # concatenation site (orch), like test_no_extension_is_admitted_by_both_lists
    # -- the consumer contract, not the mirror that defines it.
    admitted |= set(orch.MAPLLM_EXTRA_INCLUDE_EXT)

    # THE SUBJECT EXISTS. Not a ceremonial floor -- a green over an empty set is
    # the vacuum every guard in this file must rule out. DERIVED over all three
    # sources (a constant kept while its population changed is a different
    # constant): its subject is emptiness/truncation, NOT composition --
    # composition has its own two strict-subset assertions below -- so the
    # vacuum floor stands at 20 over a measured 28.
    assert len(admitted) >= 20, (
        "only %d admitted extensions found; this guard would be passing over "
        "an empty or truncated set" % len(admitted))
    # AND BOTH SOURCES CONTRIBUTE. A strict subset: the union must exceed the
    # engine default list alone, or the LangSpec side is being read as empty and
    # "either list" has silently become one list.
    #
    # WRITTEN AS `... < admitted or admitted` THIS LINE COULD NOT FAIL. The floor
    # above already guarantees `admitted` is non-empty, so an `or admitted` arm
    # makes the whole expression unconditionally truthy and the strict-subset
    # half can be as false as it likes. AN ASSERTION WRITTEN TO ENSURE "EITHER
    # LIST" NEVER BECOMES ONE LIST WOULD ITSELF BE INCAPABLE OF NOTICING IT.
    #
    # A mutation that empties the sources does not catch that form: it reddens
    # the floor above before execution ever reaches here. ONE MUTATION PER
    # MECHANISM, or an unmutated assertion stays vacuous forever -- the mutation
    # aimed at this line is the one that empties the LangSpec side alone.
    #
    # BOUND TO THE TWO-SOURCE LOCAL, NOT TO `admitted`, deliberately. Against
    # the full union this line would hold via the mapllm arm alone and could no
    # longer notice a LangSpec side reading empty: adding the third source would
    # vacate the assertion while its text stayed green-looking. A population
    # change re-derives every assertion over it.
    assert set(langs.ENGINE_DEFAULT_INCLUDE_EXT) < engine_and_langspec, (
        "the LangSpec side contributed nothing beyond ENGINE_DEFAULT_INCLUDE_EXT "
        "(%d in the two-source union, %d in the default list) -- a source is "
        "reading empty"
        % (len(engine_and_langspec), len(langs.ENGINE_DEFAULT_INCLUDE_EXT)))
    # AND THE THIRD SOURCE CONTRIBUTES. Same law, the mapllm arm: if the extra
    # list reads empty, "three sources" has silently become two. The mutation
    # aimed at this line is the one that empties MAPLLM_EXTRA_INCLUDE_EXT alone.
    assert engine_and_langspec < admitted, (
        "MAPLLM_EXTRA_INCLUDE_EXT contributed nothing beyond engine+LangSpec "
        "(%d in the full union, %d without the extra list) -- the third source "
        "is reading empty" % (len(admitted), len(engine_and_langspec)))

    grammarless = set(langs._GRAMMARLESS_BLANK_CONFIG)
    unresolved = sorted(
        ext for ext in admitted
        if sym.lang_for_ext(ext) is None and ext not in grammarless)

    assert unresolved == [], (
        "%d admitted extension(s) resolve to NOTHING -- scanned by the pipeline "
        "and understood by nothing, so the three strict blanking seams raise on "
        "a user's scan rather than in this suite: %s" % (len(unresolved),
                                                         unresolved))


def test_the_fault_report_names_an_admitted_extension_with_no_resolution():
    """An extension that is admitted and has no grammar, but is not keyed in
    the table, must be reported as MISSING.

    Fed by hand rather than from the tree: the tree holds no such state, so the
    only way to prove the report can see this state is to construct it.
    """
    missing, grammared, unadmitted = _grammarless_membership_faults(
        table_keys={".css"}, admitted_extensions={".css", ".nosuchlang"})
    assert missing == [".nosuchlang"]
    assert grammared == []
    assert unadmitted == []


def test_the_fault_report_names_a_key_that_has_gained_a_grammar():
    """An extension keyed in the table while a LangSpec names it must be
    reported as GRAMMARED -- the state the sibling guard above also forbids,
    reported here so one failure shows every disagreement at once.

    Uses `.py`, the extension of the engine's own core grammar, so
    the fixture cannot rot into a no-op the way a hand-picked spare extension
    would.
    """
    missing, grammared, unadmitted = _grammarless_membership_faults(
        table_keys={".py"}, admitted_extensions={".py"})
    assert grammared == [".py"]
    assert missing == []


def test_the_fault_report_names_a_key_no_admission_source_claims():
    """An extension keyed in the table that NO admission source admits must be
    reported as UNADMITTED.

    This is the class no older guard in this file can see: a grammarless
    config for a file type the pipeline never opens. It is dead configuration
    that reads as deliberate, and without the derived membership guard below
    only a hand-typed expected-key literal could catch it.
    """
    missing, grammared, unadmitted = _grammarless_membership_faults(
        table_keys={".css", ".nolanghere"}, admitted_extensions={".css"})
    assert unadmitted == [".nolanghere"]
    assert missing == []
    assert grammared == []


def test_the_grammarless_table_is_exactly_the_admitted_extensions_without_a_grammar():
    """FORBIDDEN: the grammarless blanking table's key set differing in ANY
    direction from the extensions that are admitted and carry no grammar.

    The table's membership is fully determined by two things the tree already
    declares -- what the admission sources admit, and what `lang_for_ext`
    resolves -- so this guard DERIVES the expectation instead of restating it.
    A derived expectation cannot go stale, and it cannot make one language's
    addition wait on another's: a language gaining a grammar simply stops
    appearing on both sides at once.

    THIS IS STRICTLY STRONGER THAN A HAND-TYPED LITERAL of the expected keys.
    Such a literal catches the UNADMITTED class (see the report's own
    docstring) which no other guard here sees -- and it also goes red for
    whichever language is added first, an entanglement between additions.
    This guard keeps the catch and drops the entanglement.

    REVERT-RED: add a key for an extension no admission list names, or remove a
    key whose language has no grammar.
    """
    missing, grammared, unadmitted = _grammarless_membership_faults(
        table_keys=set(langs._GRAMMARLESS_BLANK_CONFIG),
        admitted_extensions=_every_admitted_extension())
    assert (missing, grammared, unadmitted) == ([], [], []), (
        "the grammarless blanking table disagrees with the tree that "
        "determines it -- admitted-but-unresolved: %s / keyed-but-grammared: "
        "%s / keyed-but-never-admitted: %s"
        % (missing, grammared, unadmitted))


def test_a_stray_unadmitted_key_slips_past_every_older_guard(monkeypatch):
    """FORBIDDEN: relying on the older guards to catch a grammarless key that
    no admission source claims. THIS TEST EXECUTES THE GAP rather than
    asserting it in prose.

    It plants a key for an extension that no admission source admits and no
    LangSpec names, then RUNS the two older guards over the poisoned table and
    shows they both still pass -- that is the measured blind spot. Only then
    does it show the derived guard above reddening on the same state.

    Patching either module's name reaches the same object: symbols aliases the
    table rather than redefining it, so one setitem poisons both views.
    """
    stray = ".nolanghere"
    # the fixture is only a fault if the tree does not already carry it
    assert stray not in langs._GRAMMARLESS_BLANK_CONFIG
    assert sym.lang_for_ext(stray) is None
    assert stray not in _every_admitted_extension()

    monkeypatch.setitem(langs._GRAMMARLESS_BLANK_CONFIG, stray,
                        dict(line_comments=("//",)))

    # THE GAP, EXECUTED: neither older guard sees anything wrong. If either of
    # these ever raises, the reason the derived guard exists is wrong and should
    # be read again rather than patched.
    test_every_grammarless_key_really_has_no_grammar()
    test_every_admitted_extension_resolves_to_a_grammar_or_a_grammarless_config()

    # and the derived guard is what closes it
    with pytest.raises(AssertionError):
        test_the_grammarless_table_is_exactly_the_admitted_extensions_without_a_grammar()


@pytest.mark.parametrize("guard,forbidden_state", [
    (test_no_extension_is_admitted_by_both_lists,
     "an extension admitted by both lists"),
    (test_every_langspec_extractor_has_a_dispatch_entry_and_back,
     "a declaration and its dispatch out of step"),
    (test_every_grammarless_key_really_has_no_grammar,
     "a grammarless key that has a grammar"),
    (test_every_admitted_extension_resolves_to_a_grammar_or_a_grammarless_config,
     "an admitted extension that resolves to nothing"),
    (test_the_grammarless_table_is_exactly_the_admitted_extensions_without_a_grammar,
     "a grammarless table that disagrees with the tree determining it"),
    (test_a_stray_unadmitted_key_slips_past_every_older_guard,
     "trusting the older guards to catch a never-admitted key"),
])
def test_each_guard_names_its_forbidden_state(guard, forbidden_state):
    """Each guard's docstring must NAME the state it forbids.

    A guard that only asserts, without saying what it is protecting, is one
    tidy-up from being deleted as redundant -- the reason its own rationale
    lives in the file it protects and not only in a planning document."""
    assert guard.__doc__ and "FORBIDDEN" in guard.__doc__, forbidden_state
