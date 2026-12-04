"""Standing pins for how the engine reads PHP's double-quoted and backtick strings, through PHP's entry.

THE FORMS. A double-quoted PHP string, and a backtick string (a shell command), honour backslash
escapes and hold code in `{$...}` and `${...}`; the code may hold further strings. Read by
first-quote rules, a hole holding a string ends the outer string at the inner one's opening quote,
and its text is read as code: a `//`, `#` or `/*` in it hides the table statements after it, and a
quote in it hides a real comment, whose text is then read as a statement.

ONE LINE, AND WHY. PHP lets such a string span lines, but this engine does not know where a file's
`<?php ... ?>` regions begin, and a quote in the markup outside them read as a string spanning
lines would shift every reading after it, silently. So each form is read on one line: a string that
does not close on its line is declined -- its line listed for every plane that reads the view -- and
read as the same form with no hole. Such a string holding no hole is a false alarm, and is counted as one.

THE PLANES. PHP has no symbol grammar here; its strings are read by the comments-only view, which
keeps string text, and the table plane and the references plane read that view.
"""
import pytest

from ambitgraph import edges
from ambitgraph import symbols as sym
from ambitgraph import tables
from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory

BLOCK_TAIL = ('function early() { $db->query("CREATE TABLE lost_between (id INT)"); }\n'
              "/* helpers */\n"
              'function load() { $db->query("CREATE TABLE real_after (id INT)"); }\n')
LINE_TAIL = ("// helpers\n"
             'function load() { $db->query("CREATE TABLE real_after (id INT)"); }\n')
LOAD = 'function load() { $db->query("CREATE TABLE real_after (id INT)"); }\n'


def table_names(tmp_path, text):
    """Write text as one PHP file and return the table plane's names and decline record for it.

    @param tmp_path: the test's own folder (pathlib.Path)
    @param text: the file's text (str)
    @return: (the sorted table names read, the decline record or None) (tuple of list and dict)
    """
    (tmp_path / "file.php").write_text(text, encoding="utf-8", newline="\n")
    result = tables.build_tables(tmp_path, ["file.php"])
    names = sorted(str(row["table"]) for row in result["tables"] if "table" in row)
    return names, result.get("string_reader_declined")


def reference_targets(text):
    """Return the reference targets the references plane reads from one PHP file.

    @param text: the file's text (str)
    @return: the sorted target paths (list of str)
    """
    known = {"file.php", "js/app.js", "js/ghost.js"}
    rows, _nested = edges.extract_references_for_file("file.php", ".php", text, ".", ["js"], [], known)
    return sorted(row["target_file"] for row in rows)


# the shapes that hide a table statement when read by first-quote rules: id, the lines after <?php, tail, at risk
LOST_SHAPES = (
    ("brace-dollar-hole-block", '$pattern = "{$roots["/*"]}/x";\n', BLOCK_TAIL, "lost_between"),
    ("brace-dollar-hole-slash-line",
     '$url = "{$hosts["//cdn"]}/x"; $db->query("CREATE TABLE lost_on_line (id INT)");\n',
     LINE_TAIL, "lost_on_line"),
    ("brace-dollar-hole-hash-line",
     '$label = "{$names["#first"]}"; $db->query("CREATE TABLE lost_on_line (id INT)");\n',
     LINE_TAIL, "lost_on_line"),
    ("dollar-brace-hole-block", '$pattern = "${roots["/*"]}/x";\n', BLOCK_TAIL, "lost_between"),
    ("dollar-brace-hole-line",
     '$url = "${hosts["//cdn"]}/x"; $db->query("CREATE TABLE lost_on_line (id INT)");\n',
     LINE_TAIL, "lost_on_line"),
    ("backtick-text-block", "$out = `rm -f /var/cache/app/*.tmp`;\n", BLOCK_TAIL, "lost_between"),
)


@pytest.mark.parametrize("first, tail, at_risk",
                         [shape[1:] for shape in LOST_SHAPES],
                         ids=[shape[0] for shape in LOST_SHAPES])
def test_a_statement_after_each_string_form_is_read(tmp_path, first, tail, at_risk):
    """Each string ends where PHP ends it, so the statement the old reading hid is read. The
    file's last statement is asserted first: it shows the file was read at all."""
    names, declined = table_names(tmp_path, "<?php\n" + first + tail)
    assert "real_after" in names
    assert at_risk in names
    assert declined is None


def test_a_quote_inside_a_hole_hides_no_real_comment(tmp_path):
    names, _declined = table_names(
        tmp_path, '<?php\n$key = "{$map["\'"]}"; /* CREATE TABLE ghost_minted (id INT) */\n' + LOAD)
    assert "real_after" in names
    assert "ghost_minted" not in names


def test_a_hole_with_no_inner_string_reads_as_before(tmp_path):
    names, declined = table_names(
        tmp_path, '<?php\n$pattern = "{$root}/x"; $db->query("CREATE TABLE kept_between (id INT)");\n'
        "/* helpers */\n" + LOAD)
    assert "kept_between" in names
    assert declined is None


def test_a_string_spanning_lines_is_declined_on_each_line_it_opens_and_read_as_before(tmp_path):
    """The string on line 2 does not close on its line, and the quote that ends it on line 3
    opens one that does not close on its own either: each is declined, its line listed, and
    read as it was before, so the statement after them is still read."""
    names, declined = table_names(
        tmp_path, '<?php\n$sql = "SELECT *\n  FROM t WHERE id = {$ids["/*"]}";\n' + BLOCK_TAIL)
    assert "lost_between" in names
    assert declined == {"file.php": [2, 3]}


def test_a_lone_quote_in_markup_is_declined_and_shifts_no_reading(tmp_path):
    """The markup before the tag is read as code here; its lone quote opens a string that does
    not close on its line, which is declined, so the comment below stays a comment."""
    names, declined = table_names(
        tmp_path, '<p>Size: 5" screen</p>\n<?php\n'
        'function early() { $db->query("CREATE TABLE kept_markup (id INT)"); }\n'
        "/* CREATE TABLE ghost_markup (id INT) */\n" + LOAD)
    assert "kept_markup" in names
    assert "ghost_markup" not in names
    assert declined == {"file.php": [1]}


def test_a_hole_whose_comment_holds_its_closer_is_declined(tmp_path):
    names, declined = table_names(
        tmp_path, '<?php\n$s = "{$f(1, // note })"; $db->query("CREATE TABLE after_hole (id INT)");\n' + LOAD)
    assert "real_after" in names
    assert declined == {"file.php": [2]}


def test_a_declined_string_is_listed_in_the_scans_coverage(tmp_path):
    """Through the scan's own loader: the decline is published in coverage, with its sentence,
    for every plane that reads the view."""
    (tmp_path / "file.php").write_text('<?php\n$sql = "SELECT *\n  FROM t";\n', encoding="utf-8", newline="\n")
    config = ScanConfig()
    inventory = build_inventory(tmp_path, config)
    symbols_artifact = sym.build_symbols_artifact(tmp_path, inventory["manifest"], config)
    edges_artifact = edges.build_edges_artifact(tmp_path, symbols_artifact, config)
    assert edges_artifact["coverage"]["string_reader_declined"] == {"file.php": [2, 3]}
    assert (tables.string_reader_declined_blind_sentence({"file.php": [2, 3]})
            in edges_artifact["coverage"]["blind"])


def test_a_reference_after_a_hole_holding_a_comment_marker_is_read():
    assert reference_targets('<?php $u = "{$a["//x"]}"; ?><script src="js/app.js"></script>\n') == ["js/app.js"]


def test_a_reference_after_a_plain_string_is_read():
    """The control for the plane: with no inner string, the reference is read either way."""
    assert reference_targets('<?php $u = "{$a["x"]}"; ?><script src="js/app.js"></script>\n') == ["js/app.js"]


def test_a_quote_inside_a_hole_mints_no_reference():
    assert reference_targets('<?php $u = "{$a["\'"]}"; /* <script src="js/ghost.js"></script> */ ?>\n') == []
