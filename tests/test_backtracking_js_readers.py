"""The JavaScript and TypeScript readers finish a file holding one long blanked stretch or digit run within the bound.

Blanking turns the inside of a string literal or a comment into spaces of the same length, so a long string after a
field label, a long string type after a binding, a long comment after the word import, or a long comment between an
anonymous default-exported function's keyword and its parameters becomes one long run of spaces in the text the
readers search. A long run of digits that is not a number, such as the literal type of an array, is the number
pattern's own long stretch. Each timed test builds such a file, reads it through the reader the scan calls, checks
the rows the language defines for the file's ordinary lines, and checks that the read finished within the bound.

The import reader reads a statement only where something other than spaces and tabs stands between the word import
and the word from. Two tests pin an import with only spaces and tabs there: it names nothing, so the import reader
reads no statement from it, and the include reader writes only the rows its own one-line pattern writes.
"""
from ambitgraph import edges
from ambitgraph import jscalls
from ambitgraph import jsobjects
from ambitgraph import symbols

from _linear_read import READ_BOUND_SECONDS, timed  # tests/_linear_read.py

# Lengths of the long string or comment in each file: long enough that a backtracking read takes tens of seconds,
# short enough that it ends within about a minute.
FIELD_STRING_LENGTH = 4400
BINDING_TYPE_LENGTH = 4500
IMPORT_COMMENT_LENGTH = 2900
# The default-export reader and the number pattern cost far less per character, so their stretches are far longer.
DEFAULT_EXPORT_COMMENT_LENGTH = 85000
NUMBER_DIGIT_COUNT = 48000


def field_label_file(string_length):
    """Build a script whose object literal holds one long string after a field label.

    @param string_length: how many characters the long string holds (int)
    @return: the script's text (str)
    """
    # "w " pairs: a body of the given length, rounded down to an even count
    long_string = "w " * (string_length // 2)
    return ("class Panel {\n"
            "  render = () => {\n"
            "    return \"drawn\";\n"
            "  };\n"
            "}\n"
            "\n"
            "function setup(options) {\n"
            "  return options;\n"
            "}\n"
            "\n"
            "const strings = {\n"
            f"  greeting:\"{long_string}\",\n"
            "};\n")


def binding_type_file(type_length):
    """Build a TypeScript module whose first binding carries one long string-literal type.

    @param type_length: how many characters the string-literal type holds (int)
    @return: the module's text (str)
    """
    # "w " pairs: a body of the given length, rounded down to an even count
    long_type = "w " * (type_length // 2)
    return (f"export let motto: \"{long_type}\";\n"
            "\n"
            "export const greet = (who: string) => {\n"
            "  return who;\n"
            "};\n")


def import_comment_file(comment_length):
    """Build a module whose side-effect import carries one long comment between the word import and its path.

    @param comment_length: how many characters the comment's body holds (int)
    @return: the module's text (str)
    """
    # "w " pairs: a body of the given length, rounded down to an even count
    comment_body = "w " * (comment_length // 2)
    return ('import { draw } from "./canvas.js";\n'
            f'import /*{comment_body}*/ "./theme.css";\n'
            "\n"
            "draw();\n")


def default_export_file(comment_length):
    """Build a module whose default export is an anonymous function with one long comment before its parameters.

    @param comment_length: how many characters the comment's body holds (int)
    @return: the module's text (str)
    """
    # "w " pairs: a body of the given length, rounded down to an even count
    comment_body = "w " * (comment_length // 2)
    return (f"export default function /*{comment_body}*/ (ledger) {{\n"
            "  return ledger;\n"
            "}\n")


def number_operand_file(digit_count):
    """Build a TypeScript module with a union of literal values, then an alias of a long digit run's array type.

    @param digit_count: how many digits the run holds (int)
    @return: the module's text (str)
    """
    return ("export type Grade = 1 | 2 | 3;\n"
            "\n"
            # an array of one literal type written as a run of digit_count ones
            f"export type Scales = {'1' * digit_count}[];\n")


def symbol_rows(rows):
    """Reduce the symbol reader's rows to what the language decides about each.

    @param rows: the reader's rows (list of dict)
    @return: each row's name, kind and line, in the reader's order (list of tuple)
    """
    # one (name, kind, line) per row
    return [(row["name"], row["kind"], row["line"]) for row in rows]


def test_a_long_string_after_a_field_label_reads_within_the_bound():
    """The class, its arrow-function field and the function are read, and the long string costs no backtracking."""
    text = field_label_file(FIELD_STRING_LENGTH)
    # the result of the read and its seconds; the lambda hands timed the read to run and time
    rows, seconds = timed("js-field-label", lambda: symbols.symbols_for_text(".js", text))
    assert symbol_rows(rows) == [("Panel", "class", 1), ("render", "method", 2), ("setup", "function", 7)]
    assert seconds < READ_BOUND_SECONDS, f"the symbol read took {seconds:.2f} s"


def test_a_long_string_type_on_a_binding_reads_within_the_bound():
    """The arrow-function binding is read, and the long string type on the binding above it costs no backtracking."""
    text = binding_type_file(BINDING_TYPE_LENGTH)
    # the result of the read and its seconds; the lambda hands timed the read to run and time
    rows, seconds = timed("ts-binding-type", lambda: symbols.symbols_for_text(".ts", text))
    assert symbol_rows(rows) == [("greet", "function", 3)]
    assert seconds < READ_BOUND_SECONDS, f"the symbol read took {seconds:.2f} s"


def test_a_long_comment_inside_a_side_effect_import_reads_within_the_bound():
    """The named import and the side-effect import are both read, and the long comment costs no backtracking."""
    text = import_comment_file(IMPORT_COMMENT_LENGTH)
    # the result of the read and its seconds; the lambda hands timed the read to run and time
    facts, seconds = timed("js-import-comment", lambda: jscalls.extract_js_file_facts(text, ".js", 3))
    # the module path the binding "draw" was imported from
    assert facts.import_bindings["draw"]["spec"] == "./canvas.js"
    assert facts.sideeffect_imports == (("./theme.css", 2),)
    assert seconds < READ_BOUND_SECONDS, f"the import read took {seconds:.2f} s"


def test_a_long_comment_before_an_anonymous_default_function_reads_within_the_bound():
    """The anonymous default export names nothing, and the long comment before its parameters costs no backtracking."""
    blanked = symbols.blank_for_ext(".js", default_export_file(DEFAULT_EXPORT_COMMENT_LENGTH))
    # the result of the read and its seconds; the lambda hands timed the read to run and time
    resolved, seconds = timed("js-default-export-comment", lambda: jscalls.resolve_default_export_name(blanked))
    # a name and how it was found; an anonymous function has neither
    assert resolved == (None, None)
    assert seconds < READ_BOUND_SECONDS, f"the default-export read took {seconds:.2f} s"


def test_a_long_digit_run_in_a_type_alias_reads_within_the_bound():
    """The union of literal values is read, the array of a long literal type makes no row, and the run costs nothing."""
    text = number_operand_file(NUMBER_DIGIT_COUNT)
    # the file with strings and comments blanked, then with comments blanked only
    blanked, clean = symbols.blank_for_ext(".ts", text), symbols.blank_comments_only(".ts", text)
    # the result of the read and its seconds; the lambda hands timed the read to run and time
    (rows, left_out), seconds = timed("ts-number-operand", lambda: jsobjects.object_rows("scales.ts", blanked, clean))
    # each row's name, kind and literal values, in the reader's order
    assert [(row["name"], row["kind"], row["values"]) for row in rows] == [("Grade", "type", ["1", "2", "3"])]
    assert not left_out
    assert seconds < READ_BOUND_SECONDS, f"the object read took {seconds:.2f} s"


def test_an_import_with_only_spaces_between_import_and_from_reads_as_no_statement():
    """The include reader writes the one row its one-line pattern writes, and the import reader reads no statement."""
    # four spaces and nothing else between the two words
    text = "import    from 'm';\n"
    facts = jscalls.extract_js_file_facts(text, ".js", 3)
    rows = edges.extract_includes_for_file("names.js", ".js", text, "", set(), js_facts=facts)
    # each include row's target, kind and line
    assert [(row["target_file"], row["kind"], row["line"]) for row in rows] == [("m", "import", 1)]
    assert facts.import_statements == ()


def test_a_path_running_onto_the_next_line_after_an_import_naming_nothing_adds_no_include_row():
    """The import reader reads no statement, so the include rows are only those its one-line pattern writes."""
    # spaces and tabs alone between import and from, then a quoted path whose text runs onto the next line
    text = "import" + " \t" * 91 + " from" + "\t " * 82 + "\t\"" + " \t" * 9 + "\nfrom \"m\""
    facts = jscalls.extract_js_file_facts(text, ".js", 3)
    # the include rows with the import reader's statements, and the rows written without them
    rows = edges.extract_includes_for_file("names.js", ".js", text, "", set(), js_facts=facts)
    without_statements = edges.extract_includes_for_file("names.js", ".js", text, "", set())
    assert rows == without_statements
    assert facts.import_statements == ()
