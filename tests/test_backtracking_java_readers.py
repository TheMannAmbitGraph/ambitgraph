"""The Java access-door reader finishes a unit holding one long comment within the read bound.

The door reader finds the unit's method declarations and splits each refusing entry condition into the terms it
classifies. Comment blanking turns a long comment into a run of spaces of the same length, so a long comment after a
throws clause, inside an equality call, after a negation, or inside a key lookup puts one long run of spaces where a
pattern with overlapping repeats would retry it many ways. Each test builds such a unit, reads it through the scan's
own loader, checks the doors the gate rules define, and checks that the read finished within the bound.

The empty-check, the matches-check and the key-lookup check open with the same overlapping stretch and are tried on the
same term in that order, so a long comment right after a term's negation reaches all three; the key-lookup check's
second stretch, inside its call, is reached alone.

Two comparison checks, a value against null and a value's equality with a string literal, read each term from its
start as one shortest run before their own "==" or "."; a run of spaces costs them far less per character, so their
test's comment is much longer and its unit is padded with short lines to stay a file the inventory admits.

An assignment cut off after its "=" by a long comment, with no semicolon anywhere after it, puts one long run of spaces
where the assignment reader's two overlapping repeats would retry the whole rest of the unit at every split of it; that
test is padded the same way.
"""
from ambitgraph import symbols
from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory

from _linear_read import READ_BOUND_SECONDS, timed  # tests/_linear_read.py

# Lengths of the long comment in each unit: long enough that a backtracking read takes tens of seconds, short enough
# that it ends within about a minute. A comment after a negation reaches three checks, so it is shorter.
THROWS_COMMENT_LENGTH = 4300
EQUALS_COMMENT_LENGTH = 4300
NEGATION_COMMENT_LENGTH = 3000
LOOKUP_COMMENT_LENGTH = 4300
# The comparison checks cost far less per character of the run, so their comment is far longer.
COMPARISON_COMMENT_LENGTH = 58000
# The assignment reader costs far less per character of the run too.
ASSIGNMENT_COMMENT_LENGTH = 100000

# Two gate rules: a negated call to either helper is a door named by its label.
GATE_CONFIG = ScanConfig(access_gates=[{"label": "member", "negated_call": "isMember"},
                                       {"label": "badge", "negated_call": "hasBadge"}])


def ledger_unit(gate_condition, throws_comment=""):
    """Build a Java unit with one interface method and one servlet method guarded by a refusing condition.

    @param gate_condition: the condition of the guard whose body refuses with 403 (str)
    @param throws_comment: the body of the comment inside the interface method's throws clause (str)
    @return: the unit's text (str)
    """
    return ("import java.io.IOException;\n"
            "\n"
            "interface Audit {\n"
            f"    public void tally() throws /*{throws_comment}*/ IOException;\n"
            "}\n"
            "\n"
            "public class Ledger {\n"
            "    public void doGet(Request request, Response response) throws IOException {\n"
            f"        if ({gate_condition}) {{\n"
            "            response.sendError(403);\n"
            "            return;\n"
            "        }\n"
            "    }\n"
            "}\n")


def cut_off_assignment_unit(comment):
    """Build a Java unit whose guarded servlet method is followed by one cut off after an assignment's "=".

    @param comment: the body of the comment after the "=", with no semicolon anywhere after it (str)
    @return: the unit's text (str)
    """
    return ("import java.io.IOException;\n"
            "\n"
            "public class Ledger {\n"
            "    public void doGet(Request request, Response response) throws IOException {\n"
            "        if (!isMember(request)) {\n"
            "            response.sendError(403, \"the ledger is for members\");\n"
            "            return;\n"
            "        }\n"
            "    }\n"
            "\n"
            "    public void doPost(Request request, Response response) throws IOException {\n"
            f"        boolean granted = /*{comment}*/\n"
            "    }\n"
            "}\n")


def long_comment(length):
    """Build a comment body of a given length.

    @param length: how many characters the body holds (int)
    @return: the body (str)
    """
    # "w " pairs: a body of the given length, rounded down to an even count
    return "w " * (length // 2)


def padded(unit_text):
    """Add short comment lines after a unit so its average line stays under the inventory's minified limit.

    @param unit_text: the unit's text (str)
    @return: the unit followed by one short comment line for every 300 characters of it (str)
    """
    # one short line per 300 characters keeps the average line far under the 400-character limit
    return unit_text + "".join(f"// note {index}\n" for index in range(len(unit_text) // 300 + 1))


def door_fields(tmp_path, unit_text, label):
    """Read one unit through the scan's loader and keep the fields its gate rules decide.

    @param tmp_path: a fresh folder for the invented repository (pathlib.Path)
    @param unit_text: the unit's text (str)
    @param label: a name for the read, printed beside its seconds (str)
    @return: the plane row's access gate, door list and partial flag, and the read's seconds (tuple of tuple, float)
    """
    root = tmp_path / "repo"
    root.mkdir()
    # the unit as the repository's one file, with LF line ends
    (root / "Ledger.java").write_text(unit_text, encoding="utf-8", newline="\n")
    inventory = build_inventory(root, GATE_CONFIG)
    # the result of the read and its seconds; the lambda hands timed the read to run and time
    plane, seconds = timed(label, lambda: symbols.build_file_plane(root, inventory["manifest"], GATE_CONFIG))
    # the one file's row, found by its path inside the repository
    row = next(file_row for file_row in plane["files"] if file_row["uid"] == "Ledger.java")
    # the row's three gate fields as one tuple, beside the read's seconds
    return (row["access_gate"], row["access_doors"], row["doors_partial"]), seconds


def test_a_long_comment_in_a_throws_clause_reads_within_the_bound(tmp_path):
    """The member door is read, and the long comment in the interface method's throws clause costs no backtracking.

    @param tmp_path: a fresh folder the invented repository is written under, given by pytest (pathlib.Path)
    """
    unit = ledger_unit("!isMember(request)", throws_comment=long_comment(THROWS_COMMENT_LENGTH))
    # the gate fields of the file row, and the seconds of the read
    fields, seconds = door_fields(tmp_path, unit, "java-throws-comment")
    assert fields == ("member", ["member"], False)
    assert seconds < READ_BOUND_SECONDS, f"the door read took {seconds:.2f} s"


def test_a_long_comment_inside_a_string_equality_reads_within_the_bound(tmp_path):
    """The member door is read beside an equality it cannot classify, and the comment costs no backtracking.

    @param tmp_path: a fresh folder the invented repository is written under, given by pytest (pathlib.Path)
    """
    # the member door, then a negated string equality compared with a flag, the long comment before its argument
    condition = f'!isMember(request) && !"memo".equals(/*{long_comment(EQUALS_COMMENT_LENGTH)}*/ kind) == strict'
    # the gate fields of the file row, and the seconds of the read
    fields, seconds = door_fields(tmp_path, ledger_unit(condition), "java-equals-comment")
    assert fields == ("member", ["member"], True)
    assert seconds < READ_BOUND_SECONDS, f"the door read took {seconds:.2f} s"


def test_a_long_comment_after_a_negated_empty_check_reads_within_the_bound(tmp_path):
    """Both doors are read beside an empty-check they cannot classify, and the comment costs no backtracking.

    @param tmp_path: a fresh folder the invented repository is written under, given by pytest (pathlib.Path)
    """
    # the member door, then a negated group: the badge door, or a negated empty-check compared with a flag, the long
    # comment right after its negation
    condition = (f"!isMember(request) && !(hasBadge(request) || "
                 f"!/*{long_comment(NEGATION_COMMENT_LENGTH)}*/ notes.isEmpty() == strict)")
    # the gate fields of the file row, and the seconds of the read
    fields, seconds = door_fields(tmp_path, ledger_unit(condition), "java-empty-check-comment")
    assert fields == ("member", ["member", "badge"], True)
    assert seconds < READ_BOUND_SECONDS, f"the door read took {seconds:.2f} s"


def test_a_long_comment_after_a_negated_matches_check_reads_within_the_bound(tmp_path):
    """Both doors are read beside a matches-check they cannot classify, and the comment costs no backtracking.

    @param tmp_path: a fresh folder the invented repository is written under, given by pytest (pathlib.Path)
    """
    # the member door, then a negated group: the badge door, or a negated matches-check compared with a flag, the long
    # comment right after its negation
    condition = (f"!isMember(request) && !(hasBadge(request) || "
                 f'!/*{long_comment(NEGATION_COMMENT_LENGTH)}*/ code.matches("[a-z]+") == strict)')
    # the gate fields of the file row, and the seconds of the read
    fields, seconds = door_fields(tmp_path, ledger_unit(condition), "java-matches-check-comment")
    assert fields == ("member", ["member", "badge"], True)
    assert seconds < READ_BOUND_SECONDS, f"the door read took {seconds:.2f} s"


def test_a_long_comment_inside_a_key_lookup_reads_within_the_bound(tmp_path):
    """The member door is read beside a key lookup it cannot classify, and the comment costs no backtracking.

    @param tmp_path: a fresh folder the invented repository is written under, given by pytest (pathlib.Path)
    """
    # the member door, then a negated key lookup compared with a flag, the long comment before its argument
    condition = f"!isMember(request) && !rules.containsKey(/*{long_comment(LOOKUP_COMMENT_LENGTH)}*/ region) == granted"
    # the gate fields of the file row, and the seconds of the read
    fields, seconds = door_fields(tmp_path, ledger_unit(condition), "java-key-lookup-comment")
    assert fields == ("member", ["member"], True)
    assert seconds < READ_BOUND_SECONDS, f"the door read took {seconds:.2f} s"


def test_a_long_comment_before_a_comparison_reads_within_the_bound(tmp_path):
    """The member door is read beside a compared key lookup, and a far longer comment costs no backtracking.

    @param tmp_path: a fresh folder the invented repository is written under, given by pytest (pathlib.Path)
    """
    # the same key lookup as the test above, its comment far longer
    condition = (f"!isMember(request) && "
                 f"!rules.containsKey(/*{long_comment(COMPARISON_COMMENT_LENGTH)}*/ region) == granted")
    # the gate fields of the file row, and the seconds of the read
    fields, seconds = door_fields(tmp_path, padded(ledger_unit(condition)), "java-comparison-comment")
    assert fields == ("member", ["member"], True)
    assert seconds < READ_BOUND_SECONDS, f"the door read took {seconds:.2f} s"


def test_a_long_comment_after_a_cut_off_assignment_reads_within_the_bound(tmp_path):
    """The member door is read, and a long comment after an assignment that never ends costs no backtracking.

    @param tmp_path: a fresh folder the invented repository is written under, given by pytest (pathlib.Path)
    """
    unit = cut_off_assignment_unit(long_comment(ASSIGNMENT_COMMENT_LENGTH))
    # the gate fields of the file row, and the seconds of the read
    fields, seconds = door_fields(tmp_path, padded(unit), "java-cut-off-assignment")
    assert fields == ("member", ["member"], False)
    assert seconds < READ_BOUND_SECONDS, f"the door read took {seconds:.2f} s"
