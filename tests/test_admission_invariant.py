"""THE UNIVERSAL ADMISSION INVARIANT.

Every extension the scanner ADMITS must be one the blanker can READ:

    for every ext in ENGINE_DEFAULT_INCLUDE_EXT | MAPLLM_EXTRA_INCLUDE_EXT:
        symbols.lang_for_ext(ext) is not None      (it has a real grammar)
     OR ext in langs._GRAMMARLESS_BLANK_CONFIG     (it has a lexical entry)

The revert story below uses Kotlin's ".kt" as its example, but the class is
not Kotlin's -- it belongs to every change that ever widens an admission list.

WHY IT EXISTS -- the class it closes. An admission that satisfies NEITHER arm
FAILS OPEN rather than loudly: symbols.blank_comments_only takes the
allow_unknown passthrough and hands the file back COMPLETELY UNBLANKED, so
every comment in that language is read as live code by every text-matching
pass downstream. Nothing goes red. Every existing pin stays green, because
every existing pin asserts a VALUE (which tuple holds which member) and none
asserts the RELATION between the two tables. That is why this file asserts a
relation and holds no extension literals: a value pin cannot catch a missing
partner, and a hand-written list of "the extensions we currently admit" would
have to be edited by the very change whose omission it exists to catch.

It is the same class as an unblanked Ruby `=begin` block: a lexical construct
read as code because nothing taught the blanker otherwise.

REVERT STORY:
  Remove the ".kt" entry from langs._GRAMMARLESS_BLANK_CONFIG while leaving
  ".kt" in ambit_map.langmirror.MAPLLM_EXTRA_INCLUDE_EXT -- the exact
  half-made state a change produces when it admits an extension and forgets
  its lexical entry. test_every_admitted_extension_is_blankable goes RED and
  names ".kt". Restore the entry and green returns.
  The same story runs for any extension: drop the partner, watch it fire.
"""
import ambit_map.langmirror as langmirror
import ambitgraph.langs as langs
import ambitgraph.symbols as symbols


def _admitted_extensions():
    """The union of every list that admits a file into a scan, derived from
    the shipped constants -- never retyped here. A literal in this file would
    be a second source of truth that drifts exactly when it matters."""
    return frozenset(langs.ENGINE_DEFAULT_INCLUDE_EXT) | frozenset(
        langmirror.MAPLLM_EXTRA_INCLUDE_EXT
    )


def _unblankable(admitted, grammarless):
    """The property, as a pure function so the liveness companion below can
    drive it with a constructed union instead of mutating module state."""
    return sorted(
        ext
        for ext in admitted
        if symbols.lang_for_ext(ext) is None and ext not in grammarless
    )


def test_every_admitted_extension_is_blankable():
    """THE INVARIANT. Every admitted extension has either a grammar or a
    grammarless lexical entry -- so no admitted file can reach a text-matching
    pass unblanked."""
    offenders = _unblankable(
        _admitted_extensions(), langs._GRAMMARLESS_BLANK_CONFIG
    )
    assert offenders == [], (
        "these extensions are ADMITTED but cannot be blanked, so their "
        "comments will be read as live code: %r. Give each one either a real "
        "LangSpec or an entry in langs._GRAMMARLESS_BLANK_CONFIG." % (offenders,)
    )


def test_the_invariant_can_fire():
    """GATE-CAN-FIRE (the liveness companion). A guard that has never been
    seen to go red is a guard nobody has tested; this one is vacuous on a
    tree where the invariant holds, because then it has nothing to name.

    Construct the forbidden state -- an extension admitted with neither
    partner -- and prove the check names it."""
    forbidden = _admitted_extensions() | {".nolang"}
    offenders = _unblankable(forbidden, langs._GRAMMARLESS_BLANK_CONFIG)
    assert offenders == [".nolang"]

    # ...and the other direction: give the same extension a lexical entry and
    # the check falls silent again. Both directions: a guard that only ever
    # fires is as useless as one that never does.
    with_entry = dict(langs._GRAMMARLESS_BLANK_CONFIG)
    with_entry[".nolang"] = dict(line_comments=("//",))
    assert _unblankable(forbidden, with_entry) == []


def test_the_failure_mode_the_invariant_closes_is_real():
    """Pins WHY the invariant is not decorative: an unknown extension does not
    raise on the seam the scan actually uses -- it passes through UNBLANKED.

    symbols.FileCache.blanked_comments_only hard-codes allow_unknown=True (its
    own docstring calls it "the ONE declared seam") and build_symbols_artifact
    runs it for EVERY manifest file, so this passthrough is the live path, not
    a corner. The text below comes back byte-identical: a nested block comment
    and everything in it surviving as live code."""
    unknown = ".nolang"
    assert unknown not in _admitted_extensions()
    assert symbols.lang_for_ext(unknown) is None
    assert unknown not in langs._GRAMMARLESS_BLANK_CONFIG

    source = "/* a /* b */ c */ live_code_here()"
    assert symbols.blank_comments_only(unknown, source, allow_unknown=True) == source
