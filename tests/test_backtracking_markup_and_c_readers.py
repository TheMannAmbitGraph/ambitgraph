"""The web.xml reader and the C include reader finish a file holding one long run of spaces within the read bound.

An unterminated url-pattern element whose value opens with a long run of spaces, and an include line whose quoted path
opens with one and never closes, each put that run where a pattern with overlapping repeats would retry it many ways.
Each test builds such a file, reads it through the reader the scan calls, checks what the reader is meant to return
for the file's well-formed parts, and checks that the read finished within the bound.
"""
from ambitgraph import edges
from ambitgraph import symbols

from _linear_read import READ_BOUND_SECONDS, timed  # tests/_linear_read.py

# Lengths of the run of spaces in each file: long enough that a backtracking read takes tens of seconds, short enough
# that it ends within about a minute.
URL_PATTERN_RUN_LENGTH = 4300
INCLUDE_RUN_LENGTH = 2550


def two_mapping_descriptor(run_length):
    """Build a web.xml with one well-formed servlet mapping and one whose url-pattern element never closes.

    @param run_length: how many spaces open the unterminated url-pattern's value (int)
    @return: the descriptor's text (str)
    """
    return ("<web-app>\n"
            "  <servlet-mapping>\n"
            "    <servlet-name>reports</servlet-name>\n"
            "    <url-pattern>/reports/*</url-pattern>\n"
            "  </servlet-mapping>\n"
            "  <servlet-mapping>\n"
            "    <servlet-name>exports</servlet-name>\n"
            # the unterminated element: run_length spaces open its value, and no closing tag follows
            f"    <url-pattern>{' ' * run_length}/exports/*\n"
            "  </servlet-mapping>\n"
            "</web-app>\n")


def two_include_source(run_length):
    """Build a C source with one well-formed include and one whose quoted path opens with spaces and never closes.

    @param run_length: how many spaces open the unterminated include's path (int)
    @return: the source's text (str)
    """
    return ('#include "gauge.h"\n'
            # the unterminated include: run_length spaces open its quoted path, and no closing quote follows
            f'#include "{" " * run_length}dial.h\n'
            "int reading(void) { return 0; }\n")


def test_an_unterminated_url_pattern_opening_with_spaces_reads_within_the_bound():
    """The well-formed mapping's pattern is read, and the unterminated one costs no backtracking."""
    text = two_mapping_descriptor(URL_PATTERN_RUN_LENGTH)
    # the result of the read and its seconds; the lambda hands timed the read to run and time
    parsed, seconds = timed("web-xml-url-pattern", lambda: symbols.parse_web_xml(text))
    assert parsed == {"constraints": [], "deny_patterns": [], "servlet_mapping_patterns": ["/reports/*"]}
    assert seconds < READ_BOUND_SECONDS, f"the descriptor read took {seconds:.2f} s"


def test_an_unterminated_include_opening_with_spaces_reads_within_the_bound():
    """The well-formed include resolves to its header, the unterminated one yields nothing, and neither backtracks."""
    text = two_include_source(INCLUDE_RUN_LENGTH)
    # the result of the read and its seconds; the lambda hands timed the read to run and time
    rows, seconds = timed("c-include", lambda: edges.extract_includes_for_file("gauge.c", ".c", text, "",
                                                                               {"gauge.c", "gauge.h"}))
    # each include row reduced to its target, its line and whether it resolved inside the repository
    assert [(row["target_file"], row["line"], row["resolved"]) for row in rows] == [("gauge.h", 1, True)]
    assert seconds < READ_BOUND_SECONDS, f"the include read took {seconds:.2f} s"
