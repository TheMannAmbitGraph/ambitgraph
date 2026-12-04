"""Shaping asks the standard reader for no segment, splits each module once, and draws edge labels as written.

The stage draws one label per statement, and each label is a slice of the
module's own text. The standard library's segment reader, asked once per label,
splits the module into lines again on every call: one character at a time under
Python 3.11, up to the statement's own line under 3.13. A module of n lines and
m labels then costs about n * m steps, which on a large repository is most of
the scan's time under 3.11.

Three pins. The first counts the standard reader's calls while modules are shaped
and must count none: a count, so it fails or passes alike under every
interpreter. The second states, for modules written to sit on each edge the
stage's line rule has to keep, the exact labels the stage draws, so a faster
reading that drew one label differently fails here. The third requires the
stage to read its lines through the engine's one parser-line splitter,
merge._parser_lines, and to call it once per shaped module, so the line rule
lives in one place and each module's text is split once.
"""
import ast

import pytest

from ambitgraph import merge, pyshapes

#: The name each arm record is reported under, keyed by the stage's own arm keys.
ARM_NAMES = {"handlers": "handler", "cases": "case"}

#: One function holding a statement of every kind the stage labels, and one call written over four lines.
EVERY_KIND = (
    'def first(a, b):\n'
    '    """Says what it does."""\n'
    '    total = a + b\n'
    '    if total > 10:\n'
    '        return "big"\n'
    '    for item in range(b):\n'
    '        total += item\n'
    '    while total:\n'
    '        total -= 1\n'
    '        if total == 3:\n'
    '            break\n'
    '    with open("x") as handle:\n'
    '        handle.read()\n'
    '    try:\n'
    '        risky(\n'
    '            a,\n'
    '            b,\n'
    '        )\n'
    '    except ValueError as error:\n'
    '        raise RuntimeError("bad") from error\n'
    '    match a:\n'
    '        case 1:\n'
    '            pass\n'
    '        case _:\n'
    '            pass\n'
    '    return total\n'
)

#: The labels EVERY_KIND draws, as (kind, text, line), in the order `_labels` walks them.
EVERY_KIND_LABELS = [
    ("step", "total = a + b", 3),
    ("branch", "total > 10", 4),
    ("exit", 'return "big"', 5),
    ("loop", "for item in range(b)", 6),
    ("step", "total += item", 7),
    ("loop", "while total", 8),
    ("step", "total -= 1", 9),
    ("branch", "total == 3", 10),
    ("jump", "leave the loop", 11),
    ("step", 'with open("x") as handle', 12),
    ("step", "handle.read()", 13),
    ("try", "try", 14),
    ("step", "risky( a, b, )", 15),
    ("handler", "except ValueError as error", 19),
    ("raise", 'raise RuntimeError("bad") from error', 20),
    ("switch", "match a", 21),
    ("case", "1", 22),
    ("step", "pass", 23),
    ("case", "_", 24),
    ("step", "pass", 25),
    ("exit", "return total", 26),
]

#: The same labels in a file whose lines end in a carriage return alone. A block's first line
#: is cut at "\n" only, so there a `with` label runs on into the line after it.
EVERY_KIND_LABELS_CR = [
    ("step", 'with open("x") as handle: handle.read()', 12) if label[2] == 12 else label
    for label in EVERY_KIND_LABELS
]

#: Characters that str.splitlines breaks a line at and the parser does not, inside a string, with
#: a second statement after them on the same line and more statements on the lines below.
SEPARATORS = (
    'def second():\n'
    '    note = "a\x0cb\x1cc\u2028d"; flag = 1\n'
    '    if flag:\n'
    '        return note\n'
)

#: Characters of two UTF-8 bytes before a statement on its own line, where the parser's column is a byte count.
MULTIBYTE = (
    'def third():\n'
    '    caf\u00e9 = "\u00e9"; done = caf\u00e9\n'
    '    return done\n'
)

#: A module whose last statement is a function whose last statement is a nested definition.
NESTED_LAST = (
    'def last(flag):\n'
    '    if flag:\n'
    '        return 1\n'
    '    def inner():\n'
    '        return 2\n'
)

#: A module whose last statement is a function whose last statement is a branch.
IF_LAST = (
    'def tail(flag):\n'
    '    if flag:\n'
    '        return 1\n'
)

#: A module holding a lone surrogate, which the parser refuses, so the stage reports it unparseable.
SURROGATE = (
    'def bad():\n'
    '    return "\udcff"\n'
)

#: The three line endings the parser accepts, each with the name its cases carry.
ENDINGS = (("lf", "\n"), ("crlf", "\r\n"), ("cr", "\r"))


def _with_endings(text: str, ending: str, final_newline: bool) -> str:
    """The same module with every line ending written as `ending`, its final one kept or dropped.

    @param text: the module, written with "\n" endings and ending in one (str)
    @param ending: the line ending to write instead (str)
    @param final_newline: whether the last line keeps its ending (bool)
    @return: the rewritten module (str)
    """
    lines = text[:-1].split("\n")   # the module's lines, its one final ending dropped first
    # the lines joined by the new ending, then a final one when the last line keeps it
    return ending.join(lines) + (ending if final_newline else "")


def _labels(flow) -> list:
    """Every label in a flow tree, as (kind, text, line), in the order a reader meets them.

    A node comes before what it holds; the nodes it holds follow under the
    stage's branch keys in their declared order, then its arms, each arm's
    record before that arm's own body.

    @param flow: one function's flow nodes (list of dict)
    @return: the labels (list of tuple of str, str, int)
    """
    found = []
    for node in flow:
        found.append((node["kind"], node["text"], node["line"]))
        for key in pyshapes.BRANCH_KEYS:
            found.extend(_labels(node.get(key) or ()))
        for key in pyshapes.ARM_KEYS:
            for arm in node.get(key) or ():
                found.append((ARM_NAMES[key], arm["text"], arm["line"]))
                found.extend(_labels(arm["body"]))
    return found


def _drawn(text: str):
    """Each function's labels in one module, by the function's name.

    @param text: the module's source (str)
    @return: function name -> its labels, or None when the module does not parse (dict or None)
    """
    rows = pyshapes.shape_module(text)
    if rows is None:
        return None
    return {row["name"]: _labels(row["flow"]) for row in rows}   # each function's name and its labels


def _edge_cases() -> list:
    """Every edge module the stage is tested on, with the labels it must draw and the id it is reported under.

    @return: (id, module source, expected labels or None) for each case (list of tuple)
    """
    # one every-kind case per line ending; a carriage-return-only file draws its own labels
    cases = [("every-kind-%s" % name,
              _with_endings(EVERY_KIND, ending, True),
              {"first": EVERY_KIND_LABELS_CR if name == "cr" else EVERY_KIND_LABELS})
             for name, ending in ENDINGS]
    cases.append(("separators-inside-a-string", SEPARATORS,
                  {"second": [("step", 'note = "a b c d"', 2), ("step", "flag = 1", 2),
                              ("branch", "flag", 3), ("exit", "return note", 4)]}))
    cases.append(("multibyte-before-a-statement", MULTIBYTE,
                  {"third": [("step", 'caf\u00e9 = "\u00e9"', 2), ("step", "done = caf\u00e9", 2),
                             ("exit", "return done", 3)]}))
    # each line ending's name and its characters
    for name, ending in ENDINGS:
        for final_newline in (True, False):
            # the case id's suffix: the ending's name, then whether the last line keeps its ending
            suffix = "%s-%s" % (name, "newline" if final_newline else "no-newline")
            # a carriage-return-only file runs a nested definition's first line on, as above
            inner_label = "def inner(): return 2" if name == "cr" else "def inner()"
            cases.append(("nested-def-last-" + suffix, _with_endings(NESTED_LAST, ending, final_newline),
                          {"last": [("branch", "flag", 2), ("exit", "return 1", 3), ("step", inner_label, 4)],
                           "inner": [("exit", "return 2", 5)]}))
            cases.append(("if-last-" + suffix, _with_endings(IF_LAST, ending, final_newline),
                          {"tail": [("branch", "flag", 2), ("exit", "return 1", 3)]}))
    cases.append(("lone-surrogate-unparseable", SURROGATE, None))
    return cases


def test_shaping_a_module_reads_no_segment_through_the_standard_reader(monkeypatch):
    """Shaping five functions asks the standard segment reader for no segment at all.

    Every call of `ast.get_source_segment` splits the module's text into lines
    again, so a stage that asked it once per label would pay the module's
    length once per label. Counted, not timed: the count is the same under
    every interpreter, and it is zero only when the stage cuts its labels from
    one reading of the module's lines.

    @param monkeypatch: pytest's patcher; it swaps the standard reader for a counting copy and restores it after
        the test (pytest.MonkeyPatch)
    """
    calls = []
    real_reader = ast.get_source_segment

    def counted_reader(*args, **kwargs):
        """The standard reader, each call recorded before it runs.

        @param args: the reader's positional arguments, passed through (tuple)
        @param kwargs: the reader's keyword arguments, passed through (dict)
        @return: what the standard reader returns (str or None)
        """
        calls.append(args)
        return real_reader(*args, **kwargs)

    monkeypatch.setattr(ast, "get_source_segment", counted_reader)
    # five copies of the every-kind module, its function renamed first_0 to first_4 so each copy defines its own
    module = "".join(EVERY_KIND.replace("def first(", "def first_%d(" % index) for index in range(5))
    rows = pyshapes.shape_module(module)
    assert rows is not None and len(rows) == 5
    assert len(calls) == 0, (
        "shaping five functions asked the standard reader for %d segments, and each call splits "
        "the whole module into lines again" % len(calls))


@pytest.mark.parametrize("text, expected",
                         # each case's module and its expected labels, its id left off
                         [case[1:] for case in _edge_cases()],
                         # each case's id, so a failing case is reported by its name
                         ids=[case[0] for case in _edge_cases()])
def test_each_edge_module_draws_exactly_the_labels_written_beside_it(text, expected):
    """Each module on an edge of the line rule draws exactly the labels written beside it.

    Covered: every ending the parser accepts; characters str.splitlines breaks
    at and the parser does not; columns counted in UTF-8 bytes; a module whose
    last statement is a block ending at the end of the file, with and without a
    final line ending; and a module the parser refuses.

    @param text: the edge module's source (str)
    @param expected: each function's labels by its name, or None for a module the parser refuses (dict or None)
    """
    assert _drawn(text) == expected


def test_each_shaped_module_is_split_into_lines_once_by_merge_parser_lines(monkeypatch):
    """Shaping splits each module into lines once, with the engine's one parser-line splitter.

    The engine already holds the splitter for the lines Python's parser counts,
    merge._parser_lines. The stage reads its lines through that same function, so
    there is one line rule to keep, and asks it once per module, so a module's
    text is split once however many labels it draws.

    @param monkeypatch: pytest's patcher; it swaps the stage's line splitter for a counting copy and restores it
        after the test (pytest.MonkeyPatch)
    """
    assert getattr(pyshapes, "_parser_lines", None) is merge._parser_lines, (
        "the stage does not read its lines through merge._parser_lines")
    calls = []
    real_splitter = merge._parser_lines

    def counted_splitter(text):
        """The engine's splitter, each call recorded before it runs.

        @param text: the module's source (str)
        @return: what the engine's splitter returns: the module's lines, each with its ending (list of str)
        """
        calls.append(text)
        return real_splitter(text)

    monkeypatch.setattr(pyshapes, "_parser_lines", counted_splitter, raising=False)
    modules = [EVERY_KIND, SEPARATORS, MULTIBYTE]
    for module in modules:
        assert pyshapes.shape_module(module) is not None
    assert calls == modules, (
        "shaping %d modules split their text %d times; each module is split once, in order"
        % (len(modules), len(calls)))
