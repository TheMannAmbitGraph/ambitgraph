"""The JavaScript reader reads a member-shaped name followed by a long run of spaces and no parameter list within the
read bound, and its class-member pattern finds exactly the members the backtracking pattern it replaces found.

The JavaScript symbol reader finds a class member by its head: modifier words, a name, optional type parameters in
angle brackets, then the "(" that opens its parameter list. A pattern that reads the spaces after the name with one
repeat, then the optional type parameters, then the spaces before the "(" with a second repeat shares the run between
the two repeats whenever no type parameters are written. On a line where a name is followed by a long run and no "(",
a failed match tries every split of the run and rescans the rest of it each time: its cost grows with the square of
the run. Comment blanking turns a long comment after a field's name into such a run.

One test times the reader's own call of the pattern on such a line, over the text the reader hands it, against the
read bound, then checks the reader's symbols for the file. Three tests compare every match's span, modifier
words and name with the backtracking pattern's, on every short text over the characters that tell the two apart, on
named shapes and on seeded random texts, so the reader finds exactly the members it found before. A control shows
those texts tell apart a near miss: a pattern that reads no run after the type parameters, which loses a member
written with spaces between its type parameters and its "(".
"""
import itertools
import random
import re

from ambitgraph import symbols

from _linear_read import READ_BOUND_SECONDS, timed  # tests/_linear_read.py

# The run of spaces after a field's name on a line with no "(": long enough that a backtracking reader takes tens of
# seconds, short enough that it ends within about two minutes on the slower test machine.
CLASS_MEMBER_RUN_LENGTH = 160000

# The head every member pattern below shares: the line's indent, the modifier words, then the member's name.
MEMBER_HEAD = (r"(?m)^[ \t]*(?P<mods>(?:(?:static|async|get|set|public|private|"
               r"protected|readonly|abstract|override)[ \t]+)*)"
               r"(?P<name>\#?[A-Za-z_$][\w$]*)")

# The pattern whose matches the reader must reproduce: a run after the name, optional type parameters, a second run,
# then the "(".
BACKTRACKING_CLASS_MEMBER = re.compile(MEMBER_HEAD + r"[ \t]*(?:<[^<>{}]*>)?[ \t]*\(")

# A near miss the texts below must tell apart from the reader: it reads no run between the type parameters and the "(".
NO_RUN_AFTER_TYPE_PARAMETERS = re.compile(MEMBER_HEAD + r"[ \t]*(?:<[^<>{}]*>)?\(")

# Line openings written before each tail: a bare name, an indented name, a name after one modifier word, a name after a
# tab and a modifier word, a modifier word as the name itself, and a private name.
OPENINGS = ("m", "  m", "static m", "\tget m", "static", "#m")

# Characters that tell the patterns apart: a letter, a space, a tab, both angle brackets, the parenthesis, a brace, a
# line break and a carriage return; the last two end a run, and only the line break starts a new line.
ALPHABET = ("a", " ", "\t", "<", ">", "(", "{", "\n", "\r")

# The longest tail written after an opening when every tail is tried.
SHORT_TAIL_LENGTH = 4

# Named texts, by the shape each one stands for.
NAMED_TEXTS = {
    "a method": "    add(value) {",
    "a method after a run": "    add     (value) {",
    "a generic method": "  map<T>(fn) {",
    "a generic method with spacing": "  map <T, U> (fn) {",
    "type parameters over two lines": "  map<T,\n    U>(fn) {",
    "a field with a run and no parenthesis": "    total     = 0;",
    "type parameters, a run and no parenthesis": "  map <T>    = 0;",
    "a run to the end of the line": "    total        \n",
    "a static async method": "  static async load(a) {",
    "a getter": "  get size() {",
    "a private name": "  #secret(a) {",
    "a modifier word as the name": "  static (a) {",
    "a modifier word and a run with no name": "  static        ",
    "a comparison shaped like a generic member": "  a < b > (c)",
    "a brace inside angle brackets": "  m<{a}>(x)",
    "nested angle brackets": "  m<A<B>>(x)",
    "a run of tabs": "\tm\t\t\t(x)",
    "a run, a line break, then a parenthesis": "  m   \n(x)",
    "a call statement": "  foo(bar);",
    "two members on two lines": "  a(x) {}\n  b (y) {}",
    "an empty text": "",
}


def members(pattern, text):
    """Read one text with one pattern the way the reader reads a file: every match, from the start of the text.

    @param pattern: the pattern (re.Pattern)
    @param text: the text (str)
    @return: each match's span, modifier words and name (list of tuple)
    """
    # each match's span, its modifier words and its name, in the order the matches occur
    return [(found.span(), found.group("mods"), found.group("name")) for found in pattern.finditer(text)]


def differences(pattern, texts):
    """Find the texts on which a pattern's matches differ from the backtracking pattern's.

    @param pattern: the pattern compared (re.Pattern)
    @param texts: the texts to read (iterable of str)
    @return: each differing text with both readings, at most ten (list of str)
    """
    found = []
    for text in texts:
        # the compared pattern's matches in the text, and the backtracking pattern's
        mine, before = members(pattern, text), members(BACKTRACKING_CLASS_MEMBER, text)
        if mine != before:
            found.append(f"{text!r}: {mine!r} where the backtracking pattern read {before!r}")
            if len(found) == 10:
                break
    return found


def short_texts():
    """Every opening followed by every tail of at most SHORT_TAIL_LENGTH characters over ALPHABET.

    @return: the texts (iterator of str)
    """
    for opening in OPENINGS:
        for length in range(SHORT_TAIL_LENGTH + 1):
            for tail in itertools.product(ALPHABET, repeat=length):
                yield opening + "".join(tail)


def random_texts(count, seed):
    """Seeded random texts: an opening, then a tail of up to forty characters over ALPHABET and a few code characters.

    @param count: how many texts (int)
    @param seed: the generator's seed (int)
    @return: the texts (list of str)
    """
    random_source = random.Random(seed)
    characters = ALPHABET + ("b", "#", "}", ")", "=", ",")
    # each text: a random opening, then a random tail of a random length
    return [random_source.choice(OPENINGS)
            + "".join(random_source.choice(characters) for _ in range(random_source.randint(0, 40)))
            for _ in range(count)]


def test_a_member_name_followed_by_a_long_run_and_no_parameter_list_is_read_within_the_bound():
    """A long run of spaces after a field's name, on a line with no "(", costs the class-member pattern no backtracking.

    The read timed is the reader's own call of the pattern, over the text the reader hands it: the file with its
    comments and strings blanked and its ambient blocks masked. The reader's other work on a line this long is linear
    but takes a sizeable part of the read bound, so it stays outside the timed read, and the reader's symbols for the
    file are checked once the timed read has passed.
    """
    text = ("export class Tally {\n"
            # a field's name, a long run of spaces, then its value, with no "(" anywhere on the line
            "    total" + " " * CLASS_MEMBER_RUN_LENGTH + "= 0;\n"
            "    add(value) { this.total += value; return this.total; }\n"
            "}\n")
    # the text the reader runs the class-member pattern over: comments and strings blanked, ambient blocks masked
    member_text = symbols._mask_ambient_blocks(symbols._blank_lang(text, "js"))
    # the member names the pattern finds in that text, and the seconds of the pattern's read
    names, seconds = timed("js-class-member-run",
                           lambda: [found.group("name") for found in symbols._JS_CLASS_MEMBER.finditer(member_text)])
    assert names == ["add"]
    assert seconds < READ_BOUND_SECONDS, f"the read took {seconds:.2f} s"
    # the reader's own symbols for the whole file, each by its name and kind: the class and its one method
    assert [(symbol["name"], symbol["kind"]) for symbol in symbols.extract_js_symbols(text)] == [
        ("Tally", "class"), ("add", "method")]


def test_the_reader_finds_what_the_backtracking_pattern_found_on_every_short_text():
    """Every opening with every short tail over the telling characters reads the same members at the same spans."""
    assert differences(symbols._JS_CLASS_MEMBER, short_texts()) == []


def test_the_reader_finds_what_the_backtracking_pattern_found_on_each_named_shape():
    """Methods, generic methods, runs with and without a parameter list, and modifier words read the same members."""
    assert differences(symbols._JS_CLASS_MEMBER, NAMED_TEXTS.values()) == []


def test_the_reader_finds_what_the_backtracking_pattern_found_on_seeded_random_texts():
    """Three thousand seeded random texts read the same members at the same spans."""
    assert differences(symbols._JS_CLASS_MEMBER, random_texts(3000, 1729)) == []


def test_the_texts_tell_apart_a_pattern_that_reads_no_run_after_the_type_parameters():
    """A near miss loses a member written with spaces before its "(", and both the named and the short texts show it."""
    named = differences(NO_RUN_AFTER_TYPE_PARAMETERS, NAMED_TEXTS.values())
    spaced = repr(NAMED_TEXTS["a generic method with spacing"])
    # a difference line opens with its text's repr, so one of them is the spaced generic method's
    assert any(line.startswith(spaced + ":") for line in named), named
    assert differences(NO_RUN_AFTER_TYPE_PARAMETERS, short_texts()) != []
