"""THE FORBIDDEN STATE: an EMPTY admission tuple with a LIVE mechanism.

The mapllm "stranger connections" surface reports extensions the measured map
does not read. Its membership list is `orchestrate.MAPLLM_EXTRA_INCLUDE_EXT`,
and a language that gains a grammar leaves it (`.cpp`/`.hpp` left with C++,
`.rs` with Rust; `.kt`/`.kts` remain). The day the last member leaves, the
tuple is `()` -- and a surface whose subject can never have a member again is
permanently dark while still being built, served and tested.

WHY THIS GUARD EXISTS WHILE THE TUPLE STILL HOLDS MEMBERS. A guard added only
with the change that empties the tuple protects nothing before that change,
and makes safety depend on which language's change happens to come first.

THIS GUARD IS ORDER-INDEPENDENT, NOT ORDER-PARAMETERIZED. Its condition is
`== ()`, which is true or false regardless of which extensions left in which
order. Parameterization belongs to the tail-literal pins, where the expected
VALUE depends on the order the extensions leave; here there is no expected
value at all, and no extension literal appears in this file.

THE TRAP INSIDE THIS GUARD, AND WHY THE STATES ARE STATED SEPARATELY. The
obvious test -- "if the tuple is empty, assert the mechanism is gone" --
reads the constant to decide whether the constant was retired. A COMPLETE
retirement deletes the constant, so that reading raises rather than passes.
Three distinct states, only one forbidden:

    ABSENT             the retirement happened -> every OTHER member must be
                       gone too, or the retirement was partial
    PRESENT, non-empty live and justified -> trivially OK
    PRESENT, EMPTY     THE FORBIDDEN STATE -> fail

`absent`, `present-but-empty` and `present-and-populated` are three states,
and a guard that collapses any two of them is the class of defect this
guard is written against.

THE MECHANISM IS FIVE DELETIONS, ENUMERATED. A one-symbol `hasattr` check
would pass while four dead limbs survive -- the partial-retirement hole.
Three are module attributes (`_MECHANISM`); two are TESTS that die with the
set and are checked by name (`_TEST_MEMBERS`), because a `hasattr` sweep
cannot see a dead test.

WHY A TEST THIS ODD EXISTS -- **NO SINGLE REMOVAL DOES ANYTHING WRONG.** Each
removal is correct in isolation: a language that the measured map reads is
not a stranger, so it leaves the stranger list. The defect is emergent, owned
by no single removal, and visible only from above all of them -- which is
exactly the shape a look at any one change cannot catch, and therefore the
shape that needs a standing guard.

LIVENESS. While the tuple still holds a member, this guard's forbidden branch
is FALSE and it passes without ever executing across the whole interval it
protects. Unexercised green is not protection, so the
companion below CONSTRUCTS the forbidden state and asserts this guard goes
RED -- driving the real test function, never a local re-implementation of its
decision.

=========================================================================
IF YOU ARE READING THIS WONDERING WHY A TEST THAT HAS NEVER FIRED EXISTS
=========================================================================
Do not delete it. Its event has not happened yet, and the reason it has not
is a SEQUENCING PROMISE, not an absence of risk.

Kotlin's `.kt`/`.kts` are on this list, so the tuple is not `()` with `.rs`
gone -- which means this guard is VACUOUS until Kotlin gains a grammar, and
the liveness companion below is THE ONLY THING THAT EXERCISES IT until then.

THE STATE IT WAITS FOR IS NOT HYPOTHETICAL. `.kt` leaves this list the day
Kotlin gains a real grammar -- the same way `.c`, `.rs` and `.cpp`/`.hpp`
left it -- and the tuple empties THEN. Every member of this list is on its way
out by design; the list's purpose is to name languages the measured map
cannot yet read, and reading them is the aim.

So the danger this guard is written against is not "someone empties the tuple
carelessly". It is that a never-firing test, whose reason is written
somewhere else, gets cleaned up as dead weight in precisely the interval
before the event it was written for. A guard whose branch is unreachable by
sequencing decays into decoration, and decoration gets deleted. That is why
the reason is HERE, in the file it protects.
"""
import pytest

from ambit_map import mapllm, registry as reg
from ambit_map import orchestrate as orch

# THE THREE DELETIONS a retirement performs, named so a partial retirement
# fails with a readable name rather than an AttributeError downstream.
# The mechanism carries no note-rendering member: no page renders the
# stranger note, so there is no renderer to retire with the rest. This
# guard names the three symbols whose all-or-nothing retirement it can
# meaningfully enforce.
_MECHANISM = (
    (orch, "MAPLLM_EXTRA_INCLUDE_EXT"),
    (mapllm, "_stranger_extension_groups"),
    (reg, "mapllm_stranger_connections_sentence"),
)

# Two members are not attributes: they are TESTS that die with the set, and a
# `hasattr` sweep cannot see a dead test. Checked by name, in the files that
# own them.
#
#   the VACUOUS PROOF LOOP -- asserts an exact set, then iterates it. An
#   emptied tuple with a naively-retyped literal passes as set()==set() while
#   the loop runs zero times.
#
#   the ADMISSION TEST -- its fixture premise is "a MAPLLM_EXTRA_INCLUDE_EXT
#   member and NOTHING ELSE". Its fixture follows the tuple's members (its own
#   docstring names the extension it uses), and once the last member leaves
#   NO extension can satisfy the premise: the test does not merely fail, IT
#   LOSES ITS SUBJECT. The likely repair under time pressure is delete-or-skip,
#   which removes the only executable statement that the widening does
#   anything.
_TEST_MEMBERS = (
    ("test_map_mapllm.py",
     "test_stranger_extension_groups_is_the_exact_c2_admission_set"
     "_never_a_subset_pin"),
    ("test_mapllm_admission.py",
     "test_under_mapllm_admission_a_pure_stranger_repo_produces_a_manifest"
     "_and_an_extract_script"),
)


def _present(module, name):
    return hasattr(module, name)


def _survivors(exclude_constant=True):
    out = [
        "%s.%s" % (module.__name__, name)
        for module, name in _MECHANISM
        if _present(module, name)
        and not (exclude_constant and name == "MAPLLM_EXTRA_INCLUDE_EXT")
    ]
    tests_dir = __import__("pathlib").Path(__file__).parent
    for filename, testname in _TEST_MEMBERS:
        path = tests_dir / filename
        if path.exists() and testname in path.read_text(encoding="utf-8"):
            out.append("%s::%s" % (filename, testname))
    return out


def test_empty_tuple_means_the_mechanism_is_retired():
    """An empty admission tuple with a live stranger mechanism is forbidden.

    A surface that can never have a member is not a surface with zero
    members -- it is a surface that should not exist."""
    if not _present(orch, "MAPLLM_EXTRA_INCLUDE_EXT"):
        # STATE 1 -- the retirement happened. It must have been COMPLETE.
        assert not _survivors(), (
            "partial retirement: MAPLLM_EXTRA_INCLUDE_EXT is gone but %s "
            "survives -- the mechanism retires together or not at all"
            % ", ".join(_survivors()))
        return

    if tuple(orch.MAPLLM_EXTRA_INCLUDE_EXT):
        # STATE 2 -- live and justified; it has members to describe.
        return

    # STATE 3 -- THE FORBIDDEN STATE.
    assert not _survivors(), (
        "MAPLLM_EXTRA_INCLUDE_EXT is EMPTY while the stranger mechanism is "
        "still live (%s). The surface can never have a member again: retire "
        "all three together, with the reason stated, rather than leaving a "
        "permanently dark section and a proof loop that iterates zero times."
        % ", ".join(_survivors()))


def test_the_mechanism_is_wholly_present_or_wholly_absent():
    """All-or-nothing. Catches a retirement that removed some members and
    stopped -- which the test above cannot see while the tuple still holds a
    member, because that lands in STATE 2 and returns."""
    present = [n for m, n in _MECHANISM if _present(m, n)]
    absent = [n for m, n in _MECHANISM if not _present(m, n)]
    assert not (present and absent), (
        "the stranger mechanism is half-retired: present=%s absent=%s"
        % (present, absent))


def test_the_guard_goes_red_in_the_forbidden_state(monkeypatch):
    """LIVENESS COMPANION.

    While the tuple holds a member the guard above returns at STATE 2 and
    never executes its forbidden branch -- so across the entire interval it
    exists to protect, its green says nothing. This constructs the forbidden
    state on the REAL module and asserts the REAL guard fails.

    It drives `test_empty_tuple_means_the_mechanism_is_retired` itself rather
    than re-implementing its decision: a local copy of the logic can pass
    while the guard it stands in for has drifted, which is the fake-that-
    diverges class."""
    monkeypatch.setattr(orch, "MAPLLM_EXTRA_INCLUDE_EXT", ())
    with pytest.raises(AssertionError) as exc:
        test_empty_tuple_means_the_mechanism_is_retired()
    # the message must NAME what survived, or a future reader cannot act on it
    assert "still live" in str(exc.value)
    assert "_stranger_extension_groups" in str(exc.value)


def test_the_guard_passes_when_the_retirement_is_complete(monkeypatch):
    """The mirror: an emptied tuple with the mechanism GONE is legal, and the
    guard must not fire on it. Without this, a guard that fires on every
    empty tuple would block the very retirement it is asking for."""
    for module, name in _MECHANISM:
        monkeypatch.delattr(module, name, raising=False)
    # the two test members retire as files, which this process cannot delete;
    # emptying the list is the equivalent state for the guard's purposes.
    monkeypatch.setattr(__import__("sys").modules[__name__],
                        "_TEST_MEMBERS", (), raising=True)
    test_empty_tuple_means_the_mechanism_is_retired()
