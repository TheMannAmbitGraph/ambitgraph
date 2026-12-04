"""Standing pins for one class of mis-read: a string that holds code.

THE CLASS. In several languages a string may hold code, and that code may hold
further strings: `"${if (a) "x" else "y"}"` in Kotlin, a template literal
inside a template literal's `${...}` in JavaScript, `"#{h["k"]}"` in Ruby. A
reader that ends a string at the first quote it meets ends the OUTER string at
the INNER one's opening quote and takes the inner string's text for code. Two
things then go wrong, and this file pins both:

  LOST    the text spells a comment opener, so real code after it is skipped --
          the rest of the line for a line-comment opener, the stretch up to
          the next real comment for a block-comment opener.
  MINTED  the text is declaration-shaped, so a row is written for something the
          file never declares: a symbol, an include, a call.

THE PLANT TABLE. One row per language and form the language has. Each plant is
a string whose code holds an inner string that spells the opener, then a table
statement in the stretch a mis-read skips (`lost_between` for the block form,
`lost_on_line` for the line form), then a real comment, then a table statement
after it (`real_after`). Read rightly, both statements are read; the second is
also what shows the plant was read at all.

JAVASCRIPT's AND TYPESCRIPT's OTHER PLANES. The table plane is one reader of
the blanked views. One planted tree, and its TypeScript twin, is read by the
scan's own three passes, and its symbol, include and call rows are pinned: `mint.js` for rows written from an inner
template literal's text, `loss.js` for rows lost after one, `control.js` -- the
same file with no inner template literal -- for what a right reading gives.

THE DECLARATION. A language's entry in the lexical tables says how its strings
hold code -- which reader ends them -- or says, written out, that they hold
none. The last test reads the tables entry by entry.
"""
import pytest

from ambitgraph import edges
from ambitgraph import langs
from ambitgraph import symbols as sym
from ambitgraph import tables
from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory

# language, form, file name, the plant, the name a mis-read loses
PLANTS = (
    ("Kotlin", "block", "file.kt",
     'val pattern = "${root}${if (recursive) "/**/*.kt" else "/*.kt"}"\n'
     'fun early() { db.execute("CREATE TABLE lost_between (id INT)") }\n'
     "/* helpers */\n"
     'fun load() { db.execute("CREATE TABLE real_after (id INT)") }\n',
     "lost_between"),
    ("Kotlin", "line", "file.kt",
     'val url = "${base}${if (secure) "https://a" else "http://a"}"; '
     'db.execute("CREATE TABLE lost_on_line (id INT)")\n'
     "// helpers\n"
     'fun load() { db.execute("CREATE TABLE real_after (id INT)") }\n',
     "lost_on_line"),
    ("Swift", "block", "file.swift",
     'let pattern = "\\(root)\\(recursive ? "/**/*.swift" : "/*.swift")"\n'
     'func early() { db.execute("CREATE TABLE lost_between (id INT)") }\n'
     "/* helpers */\n"
     'func load() { db.execute("CREATE TABLE real_after (id INT)") }\n',
     "lost_between"),
    ("Swift", "line", "file.swift",
     'let url = "\\(secure ? "https://a" : "http://a")"; '
     'db.execute("CREATE TABLE lost_on_line (id INT)")\n'
     "// helpers\n"
     'func load() { db.execute("CREATE TABLE real_after (id INT)") }\n',
     "lost_on_line"),
    ("JavaScript", "block", "file.js",
     "const pattern = `${root}${recursive ? `/**/*.js` : `/*.js`}`;\n"
     'function early() { db.query("CREATE TABLE lost_between (id INT)"); }\n'
     "/* helpers */\n"
     'function load() { db.query("CREATE TABLE real_after (id INT)"); }\n',
     "lost_between"),
    ("JavaScript", "line", "file.js",
     "const url = `${secure ? `https://a` : `http://a`}`; "
     'db.query("CREATE TABLE lost_on_line (id INT)");\n'
     "// helpers\n"
     'function load() { db.query("CREATE TABLE real_after (id INT)"); }\n',
     "lost_on_line"),
    ("TypeScript", "block", "file.ts",
     "const pattern: string = `${root}${recursive ? `/**/*.ts` : `/*.ts`}`;\n"
     'function early(): void { db.query("CREATE TABLE lost_between (id INT)"); }\n'
     "/* helpers */\n"
     'function load(): void { db.query("CREATE TABLE real_after (id INT)"); }\n',
     "lost_between"),
    ("TypeScript", "line", "file.ts",
     "const url: string = `${secure ? `https://a` : `http://a`}`; "
     'db.query("CREATE TABLE lost_on_line (id INT)");\n'
     "// helpers\n"
     'function load(): void { db.query("CREATE TABLE real_after (id INT)"); }\n',
     "lost_on_line"),
    ("C#", "block", "file.cs",
     'var pattern = $"{root}{(deep ? "/**/*.cs" : "/*.cs")}";\n'
     'void Early() { db.Execute("CREATE TABLE lost_between (id INT)"); }\n'
     "/* helpers */\n"
     'void Load() { db.Execute("CREATE TABLE real_after (id INT)"); }\n',
     "lost_between"),
    ("C#", "line", "file.cs",
     'var url = $"{(secure ? "https://a" : "http://a")}"; '
     'db.Execute("CREATE TABLE lost_on_line (id INT)");\n'
     "// helpers\n"
     'void Load() { db.Execute("CREATE TABLE real_after (id INT)"); }\n',
     "lost_on_line"),
    ("PHP", "block", "file.php",
     "<?php\n"
     '$pattern = "{$roots["/*"]}/x";\n'
     'function early() { $db->query("CREATE TABLE lost_between (id INT)"); }\n'
     "/* helpers */\n"
     'function load() { $db->query("CREATE TABLE real_after (id INT)"); }\n',
     "lost_between"),
    ("PHP", "line", "file.php",
     "<?php\n"
     '$url = "{$hosts["//cdn"]}/x"; $db->query("CREATE TABLE lost_on_line (id INT)");\n'
     "// helpers\n"
     'function load() { $db->query("CREATE TABLE real_after (id INT)"); }\n',
     "lost_on_line"),
    ("Ruby", "line", "file.rb",
     'label = "#{names["#first"]}"; db.execute("CREATE TABLE lost_on_line (id INT)")\n'
     "# helpers\n"
     'db.execute("CREATE TABLE real_after (id INT)")\n',
     "lost_on_line"),
    ("Shell", "line", "file.sh",
     'count="$(grep -c "#include" main.c)"; mysql -e "CREATE TABLE lost_on_line (id INT)"\n'
     "# helpers\n"
     'mysql -e "CREATE TABLE real_after (id INT)"\n',
     "lost_on_line"),
    ("Python", "line", "file.py",
     'label = f"{root}{"#x" if deep else "#y"}"; db.execute("CREATE TABLE lost_on_line (id INT)")\n'
     "# helpers\n"
     'db.execute("CREATE TABLE real_after (id INT)")\n',
     "lost_on_line"),
)


# Rows whose language has no reader yet, each with the piece of work that
# brings it. Such a row is an EXPECTED failure, strictly: the day its reader
# lands the row passes, the strict mark fails the run, and the row is removed
# from here and from the list pinned below in the same change.
ROWS_AWAITING_THEIR_READER = {
    "Ruby-line": "Ruby declares no string form yet",
    "Shell-line": "Shell declares no string form yet",
}


def _plant_rows() -> list:
    """Return the plant table as test parameters, awaiting rows marked as expected failures."""
    rows = []
    for language, form, file_name, text, at_risk in PLANTS:
        row_id = f"{language}-{form}"
        marks = ()
        if row_id in ROWS_AWAITING_THEIR_READER:
            marks = (pytest.mark.xfail(strict=True, reason=ROWS_AWAITING_THEIR_READER[row_id]),)
        rows.append(pytest.param(file_name, text, at_risk, id=row_id, marks=marks))
    return rows


def test_the_rows_awaiting_a_reader_are_exactly_these():
    """The set of rows excused as expected failures is written out here a
    second time, so a row cannot be added to the excuse list quietly to hide a
    language that stopped being read rightly."""
    assert sorted(ROWS_AWAITING_THEIR_READER) == ["Ruby-line", "Shell-line"]


@pytest.mark.parametrize("file_name, text, at_risk", _plant_rows())
def test_a_statement_after_a_string_that_holds_code_is_read(tmp_path, file_name, text, at_risk):
    """The table statement that stands after the string, in the stretch a
    first-quote reader skips, is read by the table plane.

    The statement after the real comment is asserted first: it shows the
    plant reached the table plane, so the second assertion cannot pass or fail
    on a file that was never read. Fails for a language whose strings are
    ended at an inner string's opening quote."""
    (tmp_path / file_name).write_text(text, encoding="utf-8", newline="\n")
    result = tables.build_tables(tmp_path, [file_name])
    names = sorted(str(row.get("table")) for row in result["tables"])
    assert "real_after" in names
    assert at_risk in names


# ===========================================================================
# JavaScript's symbol, include and call planes, from one planted tree.
# ===========================================================================
JS_TREE = {
    "helper.js": "export function helperTarget() { return 1; }\n",
    "real.js": "export const real = 1;\n",
    "ghost.js": "export const ghost = 1;\n",
    # a template literal with no inner one: what a right reading gives
    "control.js": (
        'import { helperTarget } from "./helper.js";\n'
        "const pattern = `${root}/x`;\n"
        'import { real } from "./real.js";\n'
        "function keptBetween() { return helperTarget(); }\n"
        "/* helpers */\n"
        "function realAfter() { return 2; }\n"),
    # the inner template literal's TEXT, on lines of its own, spells an import
    # and a function that calls: none of the three is in the file
    "mint.js": (
        'import { helperTarget } from "./helper.js";\n'
        "const text = `${flag ? `\n"
        'import { ghost } from "./ghost.js";\n'
        "function ghostMinted() { return helperTarget(); }\n"
        "` : ``}`;\n"
        "function realAfter() { return 2; }\n"),
    # two inner template literals, the second spelling a block-comment opener:
    # the import, the function and its call stand before the next real comment
    "loss.js": (
        'import { helperTarget } from "./helper.js";\n'
        "const pattern = `${root}${recursive ? `/**/*.js` : `/*.js`}`;\n"
        'import { real } from "./real.js";\n'
        "function lostBetween() { return helperTarget(); }\n"
        "/* helpers */\n"
        "function realAfter() { return 2; }\n"),
}


# The same tree as TypeScript writes it: typed signatures, imports with no extension.
TS_TREE = {
    "helper.ts": "export function helperTarget(): number { return 1; }\n",
    "real.ts": "export const real: number = 1;\n",
    "ghost.ts": "export const ghost: number = 1;\n",
    "control.ts": (
        'import { helperTarget } from "./helper";\n'
        "const pattern: string = `${root}/x`;\n"
        'import { real } from "./real";\n'
        "function keptBetween(): number { return helperTarget(); }\n"
        "/* helpers */\n"
        "function realAfter(): number { return 2; }\n"),
    "mint.ts": (
        'import { helperTarget } from "./helper";\n'
        "const text: string = `${flag ? `\n"
        'import { ghost } from "./ghost";\n'
        "function ghostMinted(): number { return helperTarget(); }\n"
        "` : ``}`;\n"
        "function realAfter(): number { return 2; }\n"),
    "loss.ts": (
        'import { helperTarget } from "./helper";\n'
        "const pattern: string = `${root}${recursive ? `/**/*.ts` : `/*.ts`}`;\n"
        'import { real } from "./real";\n'
        "function lostBetween(): number { return helperTarget(); }\n"
        "/* helpers */\n"
        "function realAfter(): number { return 2; }\n"),
}


@pytest.fixture(scope="module", params=["js", "ts"])
def js_rows(request, tmp_path_factory):
    """Scan one planted tree once and return its rows by file, extension removed.

    The fixture runs for the JavaScript tree and for its TypeScript twin, so
    every test that takes it holds both languages to the same rows.

    @return: {file stem: {"symbols": sorted names, "includes": sorted
             (target stem, resolved) pairs, "calls": sorted (callee stem, sites)
             pairs}} for the three planted files (dict)
    """
    extension = request.param
    tree = JS_TREE if extension == "js" else TS_TREE
    suffix = "." + extension
    root = tmp_path_factory.mktemp(extension + "_tree")
    for name, text in tree.items():
        (root / name).write_text(text, encoding="utf-8", newline="\n")
    config = ScanConfig()
    inventory = build_inventory(root, config)
    symbols_artifact = sym.build_symbols_artifact(root, inventory["manifest"], config)
    edges_artifact = edges.build_edges_artifact(root, symbols_artifact, config)
    rows = {}
    for stem in ("control", "mint", "loss"):
        name = stem + suffix
        rows[stem + ".js"] = {
            "symbols": sorted(
                str(symbol.get("name")) for file_row in symbols_artifact["files"]
                if file_row.get("uid") == name for symbol in file_row.get("symbols", [])),
            # targets are named with ".js" for both trees, so one expectation serves both
            "includes": sorted(
                (str(row.get("target_file")).removesuffix(suffix) + ".js", bool(row.get("resolved")))
                for row in edges_artifact["includes"] if row.get("src_file") == name),
            "calls": sorted(
                (str(row.get("callee_unit")).removesuffix(suffix) + ".js", int(row.get("n_sites", 0)))
                for row in edges_artifact["calls"] if row.get("caller_unit") == name),
        }
    return rows


def test_the_control_file_is_read_whole(js_rows):
    """With no inner template literal the file's two functions, two imports
    and one call are all read. Every other test of this tree is read against
    this one: the same scan, the same three planes."""
    assert js_rows["control.js"] == {
        "symbols": ["keptBetween", "realAfter"],
        "includes": [("helper.js", True), ("real.js", True)],
        "calls": [("helper.js", 1)],
    }


@pytest.mark.parametrize("plane, expected", [
    ("symbols", ["realAfter"]),
    ("includes", [("helper.js", True)]),
    ("calls", []),
], ids=["symbols", "includes", "calls"])
def test_the_text_of_an_inner_template_literal_writes_no_row(js_rows, plane, expected):
    """A function, an import and a call spelled in an inner template literal's
    text are text: no symbol row, no include row and no call row is written
    for them, and the file's real import and real function are still read.

    Fails for a reader that ends the outer literal at the inner one's opening
    backtick: the three lines between the backticks are then read as code."""
    assert js_rows["mint.js"][plane] == expected


@pytest.mark.parametrize("plane, expected", [
    ("symbols", ["lostBetween", "realAfter"]),
    ("includes", [("helper.js", True), ("real.js", True)]),
    ("calls", [("helper.js", 1)]),
], ids=["symbols", "includes", "calls"])
def test_code_after_a_template_literal_that_holds_one_is_read(js_rows, plane, expected):
    """The function, the import and the call that stand between a template
    literal holding inner ones and the next real comment are read, as they are
    in the control file.

    Fails for a reader that takes an inner literal's text for a block-comment
    opener: everything up to the end of the next real comment is skipped."""
    assert js_rows["loss.js"][plane] == expected


# ===========================================================================
# The declaration every entry of the lexical tables carries.
# ===========================================================================

def test_every_entry_of_the_lexical_tables_declares_how_its_strings_hold_code():
    """Every entry of the three language-keyed lexical tables says how its
    strings hold code, in one of the ways the engine has:

      - a delimited span that declares a hole, among its `delimited` or
        `preserve_delimited` specs: the one walk reads it;
      - the key `string_reader`, written out: the marker that a reader is
        owed, or None for a language whose strings hold no code;
      - Python's own keyword, `python_fstrings`: its reader, under the name
        it had before any general form existed.

    An entry with none of these fails here by name, so "nobody asked" cannot
    pass for "no code".

    What this test cannot see: an entry that writes None for a language whose
    strings do hold code. The plant table above is what shows that."""
    undeclared = []
    for table_name in TABLES_READ:
        for key, entry in getattr(langs, table_name).items():
            specs = entry.get("delimited", ()) + entry.get("preserve_delimited", ())
            declares_a_hole = any(spec.hole_open for spec in specs)
            if not (declares_a_hole or "string_reader" in entry or entry.get("python_fstrings")):
                undeclared.append(f"{table_name}[{key!r}]")
    assert undeclared == []


def test_the_entries_whose_reader_is_owed_are_exactly_these():
    """The entries marked as owing a reader -- their strings hold code and
    nothing reads it yet -- are written out here, so the marker cannot be put
    on one more entry quietly. Each language's reader removes its own entry
    from this list in the change that brings it."""
    owed = sorted(f"{table_name}[{key!r}]" for table_name in TABLES_READ
                  for key, entry in getattr(langs, table_name).items()
                  if entry.get("string_reader", None) == langs.READER_OWED)
    assert owed == ["_LANG_BLANK_CONFIG['rb']", "_LANG_BLANK_CONFIG['sh']"]


# The tables whose every entry must carry the declaration: each is keyed by a
# language or by an extension, and each entry is one language's reading.
TABLES_READ = ("_LANG_BLANK_CONFIG", "_GRAMMARLESS_BLANK_CONFIG", "_LANG_INTERIOR_BLANK_CONFIG")

# The blanking tables the test above does NOT read, each with why. An excluded
# table declares nothing about strings that hold code: it is the same statement
# as "none", made for a whole table, and is listed here to be read as one.
TABLES_EXCLUDED = {
    "_JSP_TOP_LEVEL_CONFIG":
        "the markup level of a JSP page: it names one page-comment form and no string at all",
    "_SYNTAX_BLANK_CONFIG":
        "readings by syntax family (xml, c-style, hash) for a text the engine holds no "
        "language entry for; no language is named, so no reader can be",
    "_C_EXTRACT_BLANK_CONFIG":
        "the C extractor's own view, built from C's entry; C strings hold no code",
    "_GO_EXTRACT_BLANK_CONFIG":
        "the Go extractor's own view, built from Go's entry; Go strings hold no code",
}


def test_every_blanking_table_is_either_read_or_excluded_by_name():
    """Every module-level blanking table of the two modules that hold them is
    in one of the two lists above, so a table added later cannot stand outside
    the declaration test without a written reason."""
    found = {name for module in (langs, sym) for name, value in vars(module).items()
             if name.endswith("_CONFIG") and isinstance(value, dict)}
    assert found == set(TABLES_READ) | set(TABLES_EXCLUDED)
