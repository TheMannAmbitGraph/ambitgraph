"""GO CONST/VAR MEMBER COUNT -- the depth conditions, and the one case no depth can see.

This file constrains the symbols.py member-filter conditions, and pins the disclosure
that goes with them: a guard described only in prose enforces nothing, so the
behaviour and the sentence that discloses it are pinned together here.

WHAT IS PINNED, IN TWO ARMS.

  ARM (a) -- NO DEPTH-VISIBLE OVER-COUNT. A line at member position that sits inside a
            brace, bracket, or nested paren is a CONTINUATION of the preceding member's
            expression, not a new member. All three are excluded. This arm constrains the
            fix: delete the two depth conditions and it reds.

  ARM (b) -- THE SURVIVING CASE, DISCLOSED WITH ITS REAL REASON. A continuation joined by
            a BARE OPERATOR carries no depth signal at all:

                var (
                    x = a +
                        b        <- paren=1 brace=0 bracket=0, MEASURED
                )

            and is still counted as a member. The engine over-counts here, by two, and
            says so. "Fix" this case and this arm reds, so the fix cannot land while
            the disclosure still claims the behaviour exists.

THE DISCLOSURE IS NARROW, NOT ABSENT. Its CLAIM is true -- the count may over-count a
member. "Because the engine does not evaluate expressions" is not its reason: excluding
the depth-visible cases takes no expression evaluation, only two depths `_GoScan`
already computes. Deleting the whole sentence would replace a DISCLOSED imprecision with
an UNDISCLOSED one, which is strictly worse than the over-count it is written for.

    A FIX MEASURED ONLY ON A CORPUS PROVES WHAT THE CORPUS CONTAINS, NEVER WHAT THE
    MECHANISM DOES. A corpus can land exact because it holds no bare-operator
    continuations at member position -- not because the mechanism handles them. Every
    case in this file is CONSTRUCTED, not corpus-drawn, for that reason.

DEPTHS BELOW ARE MEASURED, not reasoned: each was read off `_GoScan` at the continuation
line and is stated in the case table.
"""
from ambitgraph.symbols import GO_HELD_COUNTS, symbols_for_text

KEY = "const_var_member_lines"


def _members(src):
    """The member count for one source, from a cleared counter.

    GO_HELD_COUNTS ACCUMULATES -- symbols.py does `GO_HELD_COUNTS.update(held)`, so a
    reader that does not clear measures every case that ran before it in the process.
    Clearing here rather than in each test keeps that fact in one place.
    """
    GO_HELD_COUNTS.clear()
    symbols_for_text(".go", src)
    return GO_HELD_COUNTS.get(KEY, 0)


# ---------------------------------------------------------------- the controls

PLAIN = "package main\n\nvar (\n\ta = 1\n\tb = 2\n)\n"
MULTI_NAME = "package main\n\nvar (\n\ta, b = 1, 2\n)\n"
UNGROUPED = "package main\n\nvar x = 1\n"


def test_plain_members_count_one_each():
    assert _members(PLAIN) == 2


def test_a_multi_name_member_counts_its_names_not_its_line():
    """`a, b = 1, 2` is ONE line and TWO declared names, and the count is of names."""
    assert _members(MULTI_NAME) == 2


def test_an_ungrouped_declaration_still_counts():
    assert _members(UNGROUPED) == 1


# ------------------------------------------------- ARM (a): depth-visible continuations

# `hash: emptyHash,` -- MEASURED paren=1 brace=1 bracket=0
BRACE_NESTED = ("package main\n\nvar (\n\tx = Config{\n"
                "\t\thash: emptyHash,\n\t}\n)\n")
# `key]` -- MEASURED paren=1 brace=0 bracket=1
BRACKET_NESTED = "package main\n\nvar (\n\tx = m[\n\t\tkey]\n)\n"
# `msg,` -- MEASURED paren=2 brace=0 bracket=0
PAREN_NESTED = ("package main\n\nvar (\n\tx = errors.New(\n"
                "\t\tmsg,\n\t)\n)\n")
# the same brace case under `const`, because the filter serves both spellings
CONST_BRACE_NESTED = ("package main\n\nconst (\n\tx = Config{\n"
                      "\t\thash: emptyHash,\n\t}\n)\n")


def test_a_brace_nested_literal_field_is_not_a_member():
    """`hash: emptyHash,` inside a composite literal is one member's value, not a member.

    This is the composite-literal shape, at brace depth >= 1.
    """
    assert _members(BRACE_NESTED) == 1


def test_a_bracket_nested_continuation_is_not_a_member():
    assert _members(BRACKET_NESTED) == 1


def test_a_paren_nested_call_argument_is_not_a_member():
    """Excluded by `paren == group depth`, independent of the brace/bracket conditions.

    A control: it proves those conditions leave an exclusion that already works
    undisturbed.
    """
    assert _members(PAREN_NESTED) == 1


def test_const_groups_get_the_same_depth_treatment_as_var():
    assert _members(CONST_BRACE_NESTED) == 1


# ------------------------------------------------ ARM (b): the case no depth can see

# `b` -- MEASURED paren=1 brace=0 bracket=0. Nothing is nested; nothing sees it.
BARE_OPERATOR = "package main\n\nvar (\n\tx = a +\n\t\tb\n)\n"


def test_a_bare_operator_continuation_STILL_OVER_COUNTS_and_this_is_disclosed():
    """THE PIN ON THE DISCLOSED BEHAVIOUR. Two names counted where Go declares one.

    `b` continues `x`'s expression, but it is not inside a brace, a bracket, or a nested
    paren -- the three dimensions the filter has -- so no condition excludes it and it is
    counted as a second member.

    THIS ASSERTION IS DELIBERATELY EXACT AT 2. If a future change makes it 1, this test
    reds, and whoever made that change must also narrow the disclosure that currently
    describes it. That coupling -- behaviour and its disclosure landing together -- is the
    entire purpose of the pin.
    """
    assert _members(BARE_OPERATOR) == 2


def test_the_residue_is_invisible_to_every_dimension_the_filter_has():
    """Names WHY arm (b) survives, so a reader need not re-derive it from the count.

    Asserting the depths directly makes the mechanism the pinned fact. A future filter
    that gained a fourth dimension would still satisfy the count assertion above by
    accident; this one states what the current three actually see.
    """
    from ambitgraph.symbols import _GoScan

    scan = _GoScan(BARE_OPERATOR)
    j = 4                                   # the line holding the bare `b`
    assert scan.lines[j].strip() == "b"
    assert scan.paren_before[j] == 1        # the group's own paren -- the member position
    assert scan.brace_before[j] == 0        # nothing braced
    assert scan.bracket_before[j] == 0      # nothing bracketed
