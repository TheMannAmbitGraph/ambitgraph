"""The Python readers finish a module holding one long comment where a name or an annotation belongs within the bound.

Comment blanking turns a long comment into a run of spaces of the same length. A line that opens with "from" and
carries a long comment where its module name belongs, and a definition cut off after its return arrow by a long
comment, each put one long run of spaces where a pattern with two overlapping repeats would retry it many ways. Each
test builds such a module, padded with short lines so it stays a file the inventory admits, reads it through a reader
the scan or the map calls, checks what the module's well-formed part defines, and checks that the read finished within
the bound.
"""
from ambit_map.dialects import contract
from ambitgraph import edges
from ambitgraph import symbols

from _linear_read import READ_BOUND_SECONDS, timed  # tests/_linear_read.py

# Length of the long comment: long enough that a backtracking read takes tens of seconds, short enough that it ends
# within about a minute.
FROM_COMMENT_LENGTH = 150000
# The map's reader costs less per character of the run, so its comment is longer.
HEADER_COMMENT_LENGTH = 200000
# The definition reader rescans the rest of the module once for every character after the arrow, so its comment is
# shorter.
ANNOTATION_COMMENT_LENGTH = 62000


def padded(module_text):
    """Add short comment lines after a module so its average line stays under the inventory's minified limit.

    @param module_text: the module's text (str)
    @return: the module followed by one short comment line for every 300 characters of it (str)
    """
    # one short line per 300 characters keeps the average non-blank line far under the 400-character limit
    return module_text + "".join(f"# note {index}\n" for index in range(len(module_text) // 300 + 1))


def bare_from_module(comment_length):
    """Build a Python module with one well-formed from-import and one "from" line holding only a long comment.

    @param comment_length: how many characters the comment's body holds (int)
    @return: the module's text (str)
    """
    # the comment's body is "w " pairs: the given length, rounded down to an even count
    return ("from ledger import Ledger\n"
            f"from  # {'w ' * (comment_length // 2)}\n"
            "total = Ledger()\n")


def test_a_long_comment_after_a_bare_from_reads_within_the_bound():
    """The well-formed import resolves to its module, the bare "from" yields nothing, and neither backtracks."""
    text = padded(bare_from_module(FROM_COMMENT_LENGTH))
    # the result of the read and its seconds; the lambda hands timed the read to run and time
    rows, seconds = timed("py-from-comment", lambda: edges.extract_includes_for_file("report.py", ".py", text, "",
                                                                                     {"report.py", "ledger.py"}))
    # each import row reduced to its target, its line and whether it resolved inside the repository
    assert [(row["target_file"], row["line"], row["resolved"]) for row in rows] == [("ledger.py", 1, True)]
    assert seconds < READ_BOUND_SECONDS, f"the import read took {seconds:.2f} s"


def test_a_long_comment_after_a_bare_from_reads_its_import_names_within_the_bound():
    """The well-formed import binds its name to its module, the bare "from" binds nothing, and neither backtracks."""
    text = padded(bare_from_module(HEADER_COMMENT_LENGTH))
    # the result of the read and its seconds; the lambda hands timed the read to run and time
    maps, seconds = timed("py-from-header-comment",
                          lambda: contract.py_import_maps(contract.blank_py_noncode(text)))
    # the names bound by from-imports, each to its module and original name, then the plain imports (none here)
    assert maps == ({"Ledger": ("ledger", "Ledger")}, {})
    assert seconds < READ_BOUND_SECONDS, f"the import-name read took {seconds:.2f} s"


def truncated_definition_module(comment_length):
    """Build a module the parser refuses: one whole function, then a definition cut off after its return arrow.

    @param comment_length: how many characters the comment after the arrow holds (int)
    @return: the module's text (str)
    """
    # the comment's body is "w " pairs: the given length, rounded down to an even count
    return ("def opening(ledger):\n"
            "    return ledger\n"
            "\n"
            f"def closing(ledger) ->  # {'w ' * (comment_length // 2)}\n")


def test_a_long_comment_after_an_unfinished_return_arrow_reads_within_the_bound():
    """The whole function is read by pattern, the cut-off definition yields nothing, and neither backtracks."""
    text = padded(truncated_definition_module(ANNOTATION_COMMENT_LENGTH))
    # the result of the read and its seconds; the lambda hands timed the read to run and time
    found, seconds = timed("py-def-arrow-comment", lambda: symbols.extract_python_symbols(text))
    # each definition row reduced to its name, its kind and its line
    assert [(row["name"], row["kind"], row["line"]) for row in found] == [("opening", "function", 1)]
    assert seconds < READ_BOUND_SECONDS, f"the definition read took {seconds:.2f} s"
