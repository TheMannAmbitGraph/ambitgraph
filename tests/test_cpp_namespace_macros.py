"""A NAMESPACE OPENED BY A MACRO OPENS NO FRAME.

A library can write `LOGKIT_NAMESPACE_BEGIN`, not `namespace logkit {`. The
namespace regex needs the keyword and a brace, so no frame opens and every
symbol in the library is read WITHOUT its namespace — the name on the page
is not the name a caller would type.

DISCLOSURE ONLY. The real fix (expanding, or learning, a project's own
namespace macros) is not built; the gap is counted and stated instead of
silent. A library that opens its namespaces this way tends to do so in every
header, sometimes beside a bundled dependency's own macro pair, while a
library that writes the keyword carries no such line at all.

WHY THE COUNTER COUNTS LINES AND NOT NAMESPACES, which is the honest limit
and is stated in the sentence itself: what a macro expands to is not on the
line. This grammar can see that a namespace macro was used; it cannot see
how many names it cost, and a counter named for the cost would be claiming
a measurement nobody took.

WHY THE PREDICATE ASKS FOR `NAMESPACE` IN THE IDENTIFIER. A bare ALL-CAPS
line alone is too loose: a library also writes bare ALL-CAPS lines that are
not namespace macros at all. The name-shaped test is narrower than the truth
(a project calling its macro `LOGKIT_BEGIN` would not be counted) and that
is the safe direction — a counter that claims less than it counts is honest;
one that claims more is disclosure inflation.
"""
from ambitgraph import symbols as sym


def _names(src):
    return [r["name"] for r in sym.extract_cpp_symbols(src)]


def _held_delta(src, token="cpp_namespace_macro_lines_held"):
    """Snapshot-and-subtract rather than a reset: CPP_HELD_COUNTS is a
    module global and a test that clears it changes what other readers
    see."""
    before = sym.CPP_HELD_COUNTS[token]
    sym.extract_cpp_symbols(src)
    return sym.CPP_HELD_COUNTS[token] - before


MACRO_OPENED = ("LOGKIT_NAMESPACE_BEGIN\n"
                "void flush_all() { }\n"
                "LOGKIT_NAMESPACE_END\n")
KEYWORD_OPENED = ("namespace logkit {\n"
                  "void flush_all() { }\n"
                  "}\n")


def test_a_macro_opened_namespace_leaves_its_symbols_unqualified():
    """THE GAP ITSELF, stated as the difference between the two spellings
    of the same intent. This documents current behaviour — it is what the
    disclosure sentence claims, and if it ever stops being true the
    sentence must be retired rather than left standing.

    REVERT-RED: none, and that is correct — this pins the BEHAVIOUR the
    sentence describes, so it goes red the day someone fixes the gap,
    which is exactly when the sentence has to change."""
    assert _names(MACRO_OPENED) == ["flush_all"]
    assert _names(KEYWORD_OPENED) == ["logkit::flush_all"]


def test_both_ends_of_a_macro_opened_namespace_are_counted():
    """Two lines, two counts. The BEGIN and the END are both lines this
    grammar saw and could not act on, and counting only the opener would
    make the number disagree with the file.

    REVERT-RED: delete the counter increment and the delta is 0."""
    assert _held_delta(MACRO_OPENED) == 2


def test_a_keyword_opened_namespace_is_not_counted():
    """The boundary. A real `namespace x {` is read, not held, and must
    contribute nothing to a counter about macros.

    REVERT-RED: widen the predicate past the NAMESPACE-in-the-name test
    and this stops being zero."""
    assert _held_delta(KEYWORD_OPENED) == 0


def test_an_ordinary_all_caps_line_is_not_a_namespace_macro():
    """WHY THE PREDICATE IS NAME-SHAPED: a library also carries bare
    ALL-CAPS lines that are not namespace macros. A rule
    keyed on "a bare all-caps line" would count every one of them and
    inflate the disclosure.

    REVERT-RED: drop the NAMESPACE requirement and this reds."""
    src = ("LOGKIT_INLINE\n"
           "void flush_all() { }\n"
           "LOGKIT_HEADER_ONLY\n")
    assert _held_delta(src) == 0
