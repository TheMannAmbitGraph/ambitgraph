"""The null-first comparison check reads an operand that continues on the next line within the read bound, and
captures exactly what the backtracking pattern it replaces captured.

The door reader's value-validation check recognises `null == <operand>` and `null != <operand>` and takes the operand as
group 1. A pattern that reads the whitespace after the operator with one repeat and the operand with a second repeat
that cannot cross a line break shares every space of that run between the two. When the operand continues on the next
line, no split of the run lets the operand reach the end of the term, so a failed match tries every split and rescans
the rest of the run up to the line break each time: its cost grows with the square of the run. Comment blanking turns a
long comment after the operator into such a run.

One test times the check on such a comparison against the read bound. Three tests compare the check's capture with the
backtracking pattern's, on every short term over the characters that tell the two apart, on named shapes and on seeded
random terms, so the check reads exactly what it read before. A control shows those terms tell apart a near miss: a
pattern whose run never gives back a character, which loses the capture of a term of whitespace alone.
"""
import itertools
import random
import re

from ambitgraph import symbols

from _linear_read import READ_BOUND_SECONDS, timed  # tests/_linear_read.py

# The run of spaces before an operand that continues on the next line: long enough that a backtracking check takes tens
# of seconds, short enough that it ends within about two minutes on the slower test machine.
NULL_FIRST_RUN_LENGTH = 65000

# The pattern whose captures the check must reproduce: the operator's whitespace run, then the shortest operand that
# reaches the end of the term.
BACKTRACKING_NULL_FIRST = re.compile(r"^null\s*[!=]=\s*(.+?)\Z")

# A near miss the terms below must tell apart from the check: its run never gives back a character.
NEVER_GIVES_BACK = re.compile(r"^null\s*[!=]=\s*+(.+?)\Z")

# Openings of the comparison as written before its operand: both operators, with and without spacing around them.
OPENINGS = ("null==", "null ==", "null!=", "null\n!=", "null\t== ")

# Characters that tell the two patterns apart: a letter, a parenthesis, a space, a tab, a line break, a carriage return,
# a form feed and the next-line character; the last two are whitespace to the run and not a line break to the operand.
ALPHABET = ("a", "(", " ", "\t", "\n", "\r", chr(0x0C), chr(0x85))

# The longest tail written after an opening when every tail is tried.
SHORT_TAIL_LENGTH = 4

# Named terms, by the shape each one stands for.
NAMED_TERMS = {
    "nothing after the operator": "null ==",
    "whitespace alone, ending on a space": "null == ",
    "whitespace alone, ending on a tab": "null ==  \t",
    "whitespace alone, ending on a line break": "null == \n",
    "whitespace alone, a line break then a space": "null ==\n ",
    "whitespace alone, ending on a carriage return": "null == \r",
    "an operand that continues on the next line": "null ==   value\n            .trim()",
    "an operand after a line break": "null ==\n    value",
    "an operand followed by a line break": "null == value\n",
    "an operand over three lines": "null != a\nb\nc",
    "a parameter call": 'null == request.getParameter("id")',
    "a parameter call over two lines": 'null == request.getParameter(\n"id")',
    "a bare name with no spacing": "null!=kind",
    "a chained call": "null != kind.trim()",
    "a literal holding spaces": 'null == map.get("a b")',
    "an operand ending on spaces": "null == kind  ",
    "an operand ending on a carriage return": "null == kind\r",
    "a third equals sign": "null === kind",
    "not a null comparison": "nil == kind",
}


def capture(pattern, term):
    """Read one term with one pattern.

    @param pattern: the pattern (re.Pattern)
    @param term: the condition term (str)
    @return: the operand and its span, or None when the pattern refuses the term (tuple of str and tuple, or None)
    """
    found = pattern.match(term)
    return None if found is None else (found.group(1), found.span(1))


def differences(pattern, terms):
    """Find the terms on which a pattern's capture differs from the backtracking pattern's.

    @param pattern: the pattern compared (re.Pattern)
    @param terms: the terms to read (iterable of str)
    @return: each differing term with both readings, at most ten (list of str)
    """
    found = []
    for term in terms:
        # the compared pattern's reading of the term, and the backtracking pattern's
        mine, before = capture(pattern, term), capture(BACKTRACKING_NULL_FIRST, term)
        if mine != before:
            found.append(f"{term!r}: {mine!r} where the backtracking pattern read {before!r}")
            if len(found) == 10:
                break
    return found


def short_terms():
    """Every opening followed by every tail of at most SHORT_TAIL_LENGTH characters over ALPHABET.

    @return: the terms (iterator of str)
    """
    for opening in OPENINGS:
        for length in range(SHORT_TAIL_LENGTH + 1):
            for tail in itertools.product(ALPHABET, repeat=length):
                yield opening + "".join(tail)


def random_terms(count, seed):
    """Seeded random terms: an opening, then a tail of up to forty characters over ALPHABET and a few operand characters.

    @param count: how many terms (int)
    @param seed: the generator's seed (int)
    @return: the terms (list of str)
    """
    random_source = random.Random(seed)
    characters = ALPHABET + (".", ")", '"', "x")
    # each term: a random opening, then a random tail of a random length
    return [random_source.choice(OPENINGS)
            + "".join(random_source.choice(characters) for _ in range(random_source.randint(0, 40)))
            for _ in range(count)]


def test_a_null_first_comparison_whose_operand_continues_on_the_next_line_is_checked_within_the_bound():
    """A long run of spaces before an operand that continues on the next line costs the check no backtracking."""
    # "null ==", a long run of spaces, then an operand whose method call continues on the next line
    term = "null ==" + " " * NULL_FIRST_RUN_LENGTH + " value\n            .trim()"
    # whether the check took the term for validation, and the seconds of the check
    validated, seconds = timed("java-null-first-comparison",
                               lambda: symbols._is_value_validation_piece(term, term, ""))
    assert validated is False
    assert seconds < READ_BOUND_SECONDS, f"the check took {seconds:.2f} s"


def test_the_check_captures_what_the_backtracking_pattern_captured_on_every_short_term():
    """Every opening with every short tail over the telling characters reads the same operand and span, or none."""
    assert differences(symbols._NULL_EQ_RX_B, short_terms()) == []


def test_the_check_captures_what_the_backtracking_pattern_captured_on_each_named_shape():
    """Whitespace alone, a line break in or after the run, and each operand form read the same operand, or none."""
    assert differences(symbols._NULL_EQ_RX_B, NAMED_TERMS.values()) == []


def test_the_check_captures_what_the_backtracking_pattern_captured_on_seeded_random_terms():
    """Three thousand seeded random terms read the same operand and span, or none."""
    assert differences(symbols._NULL_EQ_RX_B, random_terms(3000, 20261102)) == []


def test_the_terms_tell_apart_a_run_that_never_gives_back_a_character():
    """A near miss loses the capture of a term of whitespace alone, and both the named and the short terms show it."""
    named = differences(NEVER_GIVES_BACK, NAMED_TERMS.values())
    whitespace_alone = repr(NAMED_TERMS["whitespace alone, ending on a space"])
    # a difference line opens with its term's repr, so one of them is the whitespace-alone term's
    assert any(line.startswith(whitespace_alone + ":") for line in named), named
    assert differences(NEVER_GIVES_BACK, short_terms()) != []
