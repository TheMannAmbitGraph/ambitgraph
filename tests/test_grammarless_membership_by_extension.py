"""ONE OWNED ROW PER GRAMMARLESS EXTENSION -- the half a derived guard cannot see.

The sibling guard in test_language_admission_invariants.py derives the
grammarless blanking table's membership from the tree: admitted extensions
with no grammar, compared both ways. Being derived, it needs no hand-typed
expected-key literal: with one, every change that adds a language would have
to edit the same shared frozenset, and so could redden a test for a language
it had nothing to do with.

WHAT A DERIVED GUARD CANNOT SEE, and why these rows exist. A derived
expectation recomputes itself, so it stays green whenever BOTH sides move
together. That is the right outcome when a grammar is added for an extension
-- and the wrong one when something is dropped by accident. Remove an
extension from the admission tuple AND from the blanking table in one edit and
the derived guard is perfectly happy: the product has silently stopped reading
that file type, and nothing says so.

So each extension keeps ONE ROW OF ITS OWN below, and the row asserts the
three facts that together mean "this file type is read, and read without a
grammar": it is admitted by some admission source, no LangSpec gives it a
grammar, and the blanking table has an entry for it.

THE ROWS ARE DATA, NOT FUNCTION NAMES, and that is load-bearing rather than a
style choice. A completeness guard that recovered each row from its own test
function's NAME would impose a constraint the extensions themselves do not
obey: an extension must then round-trip through a Python identifier. A
TWO-PART extension cannot. `.d.ts` has no identifier that carries it --
`test_d.ts_is_read_without_a_grammar` is a syntax error -- so such a guard
would not merely be awkward on the day that extension was admitted
grammarless, it would be UNSATISFIABLE: red with no correct fix available,
leaving only the choice to weaken or delete it, which is how a guard dies.
The concept is already live in this engine (`langs.DTS_FILENAME_SUFFIX`), so
this is a wall a future admission really can walk into. Keyed as data, an
extension is just a string and the constraint does not exist.

⚑ ONE ENTRY PER LINE, EACH WITH ITS OWN COMMENT, SEPARATED BY TWO BLANK LINES,
and the layout is the point rather than the formatting. A change that adds a
grammar REMOVES its own entry here, and two branches doing that independently
must still merge.

THE RULE, MEASURED RATHER THAN ASSUMED: git merges two neighbouring removals
cleanly exactly when AT LEAST ONE LINE BETWEEN THEM SURVIVES BOTH EDITS. It is
not the number of blank lines that matters, it is whether one of them is left
behind. Measured on this very file in a scratch repository, two branches each
removing a different adjacent entry:

  * entries packed with no separator              -> CONFLICT
  * one blank, and the branch removes it too      -> CONFLICT
  * one blank, and the branch leaves it           -> clean
  * two blanks, branch removes entry + one blank  -> clean
  * two blanks, branch removes entry + both       -> CONFLICT

TWO blanks is therefore the shipped layout, not one: it survives the natural
edit -- deleting your own comment, your own value, and the blank that trails
them -- which a single separator does not. Only deliberately deleting the
whole gap breaks it. Pack the entries, or sweep every blank with your entry,
and two branches removing adjacent extensions conflict: the collision between
unrelated language changes that the derived guard exists to prevent,
reintroduced in miniature.

REVERT-RED, for the rows: change an entry on one side only -- claim an
extension is grammarless after its grammar lands, or drop its blanking entry
while it is still admitted -- and that row alone reddens.
"""
import pytest

from ambit_map import orchestrate as orch
from ambitgraph import langs
from ambitgraph import symbols as sym

# Every extension that is admitted into a scan and carries no symbol grammar,
# one entry per line. A change adding a grammar removes its own entry; see the
# layout note in the module docstring for why the spacing is not cosmetic.
_GRAMMARLESS_ROWS = (

    # PHP. No grammar reads it, so this row is its only standing statement.
    ".php",


    # C#. Leaves when a C# LangSpec and extractor are added.
    ".cs",


    # CSS. Comment-only blanking is the whole of what it needs.
    ".css",


    # HTML. Its blanking entry carries only the comment delimiters.
    ".html",


    # Kotlin. Admitted by the map's extra list, grammarless by declaration.
    ".kt",


    # Kotlin script. Its own admitted extension, so its own row, even though
    # its blanking entry is a value copy of the one above.
    ".kts",
)


def _is_admitted(ext: str) -> bool:
    """Says whether any admission source lets this extension into a scan.

    Reads all three sources the admission guards read -- the engine's default
    include tuple, every LangSpec's declared admission_exts, and the map's
    extra include tuple -- so a row cannot read "admitted" from a narrower
    list than the derived guard uses.
    """
    if ext in langs.ENGINE_DEFAULT_INCLUDE_EXT:
        return True
    if ext in orch.MAPLLM_EXTRA_INCLUDE_EXT:
        return True
    # a LangSpec may admit an extension it does not also name for grammar
    return any(ext in spec.admission_exts for spec in langs.LANGS)


@pytest.mark.parametrize("ext", _GRAMMARLESS_ROWS)
def test_the_extension_is_read_without_a_grammar(ext):
    """Each row's own three facts: admitted, ungrammared, and blankable.

    Steps: the extension must be admitted by some source, or the product has
    stopped reading that file type; it must resolve to no language, or this
    row is the stale half of the change that added its grammar; and it must
    have a blanking entry, or its comments go unblanked and the table-harvest
    false-fact class is open for it.
    """
    assert _is_admitted(ext), (
        "%s is no longer admitted by any admission source -- the product has "
        "stopped reading this file type, which a derived membership guard "
        "cannot see because both sides moved together" % ext)
    assert sym.lang_for_ext(ext) is None, (
        "%s now resolves to a grammar, so this row is the stale half of a "
        "land: remove it here, since the extension has left the grammarless "
        "table" % ext)
    assert ext in langs._GRAMMARLESS_BLANK_CONFIG, (
        "%s is admitted and has no grammar, so its comments cannot be blanked "
        "without an entry in the grammarless table" % ext)


def test_every_grammarless_extension_has_a_row_here():
    """FORBIDDEN: an extension in the grammarless blanking table with no row
    in this file, or a row here for an extension the table does not carry.

    Compares DATA against DATA -- the row tuple against the table's keys, both
    as dotted extensions, with no name parsing and no round trip through a
    Python identifier.

    Steps: assert both sides are populated before comparing them, then compare
    them as sets and name the difference in each direction.

    REVERT-RED: admit a new grammarless extension and add no row for it, or
    leave a row behind for an extension that has gained a grammar.
    """
    rows = set(_GRAMMARLESS_ROWS)
    keyed = set(langs._GRAMMARLESS_BLANK_CONFIG)

    # THE COMPANION: an equality between two derived sets is green when BOTH
    # are empty, so a comparison that never checks either is populated proves
    # nothing on an empty tree. Asserted before the comparison so the failure
    # names the real problem rather than an empty diff.
    assert rows, "the row tuple is empty -- nothing below is being pinned"
    assert keyed, (
        "the grammarless blanking table is empty -- either the table moved or "
        "this guard is reading the wrong object")
    assert len(rows) == len(_GRAMMARLESS_ROWS), (
        "an extension is listed twice in the row tuple: %s" % sorted(
            e for e in rows if _GRAMMARLESS_ROWS.count(e) > 1))

    assert rows == keyed, (
        "the per-extension rows and the grammarless table disagree -- rows "
        "with no table entry: %s / table entries with no row: %s"
        % (sorted(rows - keyed), sorted(keyed - rows)))
