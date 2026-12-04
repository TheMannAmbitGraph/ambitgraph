"""Tests for the JavaScript include lane and the text of a string.

THE LANE. The include lane finds `import ... from "x"` and `require("x")` in a
file's comments-only view, the view that keeps a string's text so the target
path between the quotes can be read. That view keeps every other string's
text too, so an import or a require spelled INSIDE a string -- a code sample
in a template literal, a message in a quoted string -- reads like a statement.

WHAT IS PINNED HERE, every scan through the real loader (build_inventory, the
symbols pass and build_edges_artifact on a planted tree), each tree read as
JavaScript and again as its TypeScript twin:

  TEXT IS NOT A STATEMENT   import or require text in a template literal, in a
                            quoted string, or in a literal nested in a hole
                            writes no include row.
  A HOLE HOLDS CODE         a require written in a template literal's `${...}`
                            is code and keeps its row.
  A DECLINED LITERAL        a template literal the string reader could not close
                            is read with no hole: its matches keep their rows, and
                            the file is listed as declined.
  THE COUNT                 every match left out because it stands in a string's
                            text is counted in the coverage record under
                            `js_include_in_string_dropped`; a scan that leaves
                            none out carries no such key.
  ONE READING PER FILE      the view that keeps a hole's code is built only for
                            a file with a match the code view puts in a string,
                            and once for it.
  THE CODE VIEW             the view every code reader shares does not move.
"""
import pytest

from ambitgraph import edges
from ambitgraph import symbols as sym
from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory


def spaces(text: str) -> str:
    """Return `text` as the blanker blanks it: every character a space but a newline."""
    return "".join(c if c == "\n" else " " for c in text)


# The planted tree as JavaScript writes it. Each caller imports helper.js for
# real first, so its rows show the file was read.
JS_TREE = {
    "helper.js": "export function helperTarget() { return 1; }\n",
    "ghost.js": "export const ghost = 1;\n",
    "asset.js": "export const asset = 1;\n",
    "control.js": 'import { helperTarget } from "./helper.js";\n',
    # a template literal with no hole, its text on a line of its own spelling an import
    "plain.js": (
        'import { helperTarget } from "./helper.js";\n'
        "const text = `\n"
        'import { ghost } from "./ghost.js";\n'
        "`;\n"),
    # a single-quoted string whose text spells an import
    "quoted.js": (
        'import { helperTarget } from "./helper.js";\n'
        "const text = 'import { ghost } from \"./ghost.js\"';\n"),
    # a template literal whose text spells a require
    "required.js": (
        'import { helperTarget } from "./helper.js";\n'
        'const text = `const g = require("./ghost.js")`;\n'),
    # an inner template literal, standing in a hole, whose text spells an import
    "nested.js": (
        'import { helperTarget } from "./helper.js";\n'
        "const text = `${flag ? `\n"
        'import { ghost } from "./ghost.js";\n'
        "` : ``}`;\n"),
    # a require written in a hole: code
    "hole.js": (
        'import { helperTarget } from "./helper.js";\n'
        'const src = `${require("./asset.js")}`;\n'),
    # one hole holding a real require and an inner literal whose text spells another
    "mixed.js": (
        'import { helperTarget } from "./helper.js";\n'
        'const src = `${require("./asset.js") + `require("./ghost.js")`}`;\n'),
    # a hole the reader cannot close: the literal is read with no hole, ending
    # at its next backtick, and the import between the two backticks is kept as before
    "declined.js": (
        'import { helperTarget } from "./helper.js";\n'
        "const text = `${ open(\n"
        'import { ghost } from "./ghost.js";\n'
        "`;\n"),
}

# The same tree as TypeScript writes it: every specifier without its extension.
TS_TREE = {name[:-len(".js")] + ".ts": text.replace('.js"', '"')
           for name, text in JS_TREE.items()}

# the callers whose string text spells an import or a require, each once
TEXT_CALLERS = ("plain", "quoted", "required", "nested")


def scan(root, tree):
    """Write `tree` under `root` and scan it with the engine's own three passes.

    @param root: an empty directory (Path)
    @param tree: file name -> text (dict)
    @return: the edges artifact (dict)
    """
    for name, text in tree.items():
        (root / name).write_text(text, encoding="utf-8", newline="\n")
    config = ScanConfig()
    inventory = build_inventory(root, config)
    symbols_artifact = sym.build_symbols_artifact(root, inventory["manifest"], config)
    return edges.build_edges_artifact(root, symbols_artifact, config)


def include_rows(edges_artifact, stem, extension):
    """Return one caller's include rows as (target named with ".js", kind, resolved), sorted.

    @param edges_artifact: a scan's edges artifact (dict)
    @param stem: the caller's file name without its extension (str)
    @param extension: "js" or "ts" (str)
    @return: the rows (list of tuple)
    """
    suffix = "." + extension
    return sorted(
        (str(row.get("target_file")).removesuffix(suffix) + ".js", str(row.get("kind")),
         bool(row.get("resolved")))
        for row in edges_artifact["includes"] if row.get("src_file") == stem + suffix)


@pytest.fixture(scope="module", params=["js", "ts"])
def planted(request, tmp_path_factory):
    """Scan the planted tree once, as JavaScript and as its TypeScript twin.

    @return: (the extension, the edges artifact) (tuple)
    """
    extension = request.param
    tree = JS_TREE if extension == "js" else TS_TREE
    return extension, scan(tmp_path_factory.mktemp(extension + "_strings"), tree)


HELPER = ("helper.js", "import", True)
GHOST = ("ghost.js", "import", True)
ASSET = ("asset.js", "require", True)


# ===========================================================================
# Text is not a statement.
# ===========================================================================

def test_a_real_import_is_read(planted):
    """The control: an import written as a statement writes its row. Every
    other test of this tree is read against it."""
    extension, artifact = planted
    assert include_rows(artifact, "control", extension) == [HELPER]


@pytest.mark.parametrize("stem", TEXT_CALLERS)
def test_import_text_in_a_strings_text_writes_no_include_row(planted, stem):
    """An import or a require spelled in a string's text is text: the file's
    one row is its real import of helper.js.

    Fails for a lane that matches import text wherever the comments-only view
    keeps it: a resolved row for ghost.js, a file the caller never imports."""
    extension, artifact = planted
    assert include_rows(artifact, stem, extension) == [HELPER]


# ===========================================================================
# A hole holds code.
# ===========================================================================

def test_a_require_in_a_hole_keeps_its_row(planted):
    """`${require("./asset.js")}` runs the require: the row stands beside the
    real import.

    Fails for a lane that drops every match the code view puts in a string:
    that view blanks a hole with its literal."""
    extension, artifact = planted
    assert include_rows(artifact, "hole", extension) == sorted([ASSET, HELPER])


def test_a_hole_keeps_its_require_and_drops_the_text_of_a_literal_inside_it(planted):
    """One hole holds a real require and an inner literal whose text spells a
    second one: the first keeps its row, the second writes none."""
    extension, artifact = planted
    assert include_rows(artifact, "mixed", extension) == sorted([ASSET, HELPER])


# ===========================================================================
# A declined literal.
# ===========================================================================

def test_a_declined_literal_keeps_its_rows_and_the_file_is_listed(planted):
    """The reader cannot close the literal, so it is read with no hole, ending
    at its next backtick: the import between the two backticks keeps its row,
    and the file is listed as declined on its line 2.

    Fails for a lane that drops a declined literal's matches: a decline adds a
    mark and changes no row."""
    extension, artifact = planted
    assert include_rows(artifact, "declined", extension) == sorted([GHOST, HELPER])
    assert artifact["coverage"]["string_reader_declined"] == {"declined." + extension: [2]}


# ===========================================================================
# The count.
# ===========================================================================

def test_every_match_left_out_for_standing_in_a_strings_text_is_counted(planted):
    """Five matches stand in a string's text: one in each of the four text
    callers and the inner literal's require in mixed. The coverage record
    counts the five; the rows they would have written are absent.

    Fails for a lane that leaves a match out in silence."""
    extension, artifact = planted
    assert artifact["coverage"]["js_include_in_string_dropped"] == 5
    ghost_rows = [row for row in artifact["includes"]
                  if str(row.get("target_file")).startswith("ghost.")
                  and row.get("src_file") != "declined." + extension]
    assert ghost_rows == []


def test_a_scan_that_leaves_no_match_out_carries_no_count(tmp_path):
    """A tree whose only string-held require is in a hole leaves nothing out:
    its rows are all written and the coverage record has no count key."""
    tree = {name: JS_TREE[name] for name in ("helper.js", "asset.js", "hole.js")}
    artifact = scan(tmp_path, tree)
    assert include_rows(artifact, "hole", "js") == sorted([ASSET, HELPER])
    assert "js_include_in_string_dropped" not in artifact["coverage"]


# ===========================================================================
# One reading per file.
# ===========================================================================

def test_the_view_that_keeps_a_holes_code_is_built_once_for_each_file_that_needs_it(
        tmp_path, monkeypatch):
    """The view is asked for only when the code view puts a match in a
    string, and a file asks once however many such matches it holds: every
    caller but control asks once, and mixed, with two, asks once.

    Fails for a lane that builds the view for every file, or once per match."""
    built = []   # the text of each file the view was built for, in call order
    shared_view = sym.blank_for_ext

    def counting_view(ext, text, **options):
        if options.get("keep_hole_code"):
            built.append(text)
        return shared_view(ext, text, **options)

    monkeypatch.setattr(sym, "blank_for_ext", counting_view)
    scan(tmp_path, JS_TREE)
    callers = [name for name in JS_TREE if name not in ("helper.js", "ghost.js", "asset.js")]
    times_built = {name: built.count(JS_TREE[name]) for name in callers}
    assert times_built == {name: (0 if name == "control.js" else 1) for name in callers}


def test_each_files_code_view_is_built_once_in_a_scan(tmp_path, monkeypatch):
    """The scan's passes share one code view per file: the facts pass and the
    include lane read the same one, so every file's view is built once.

    Fails for a lane that builds its own code view beside the facts pass's:
    each file with an include match is then read twice."""
    built = []   # the text of each file a code view was built for, in call order
    shared_view = sym.blank_for_ext

    def counting_view(ext, text, **options):
        if not options.get("keep_hole_code"):
            built.append(text)
        return shared_view(ext, text, **options)

    monkeypatch.setattr(sym, "blank_for_ext", counting_view)
    scan(tmp_path, JS_TREE)
    assert {name: built.count(text) for name, text in JS_TREE.items()} == {name: 1 for name in JS_TREE}


# ===========================================================================
# The code view.
# ===========================================================================

CODE_VIEW_TEXTS = (
    # a require in a hole, then a line comment
    ('const s = `${require("./a.js")}`; // c\n',
     "const s = " + spaces('`${require("./a.js")}`') + "; " + spaces("// c") + "\n"),
    # a literal nested in a hole
    ("const t = `${f(`in ${g()} ner`)}`;\n",
     "const t = " + spaces("`${f(`in ${g()} ner`)}`") + ";\n"),
    # a declined literal: read with no hole, it ends at its next backtick
    ("b = `${ open(\n` + c();\n",
     "b = " + spaces("`${ open(\n`") + " + c();\n"),
)


@pytest.mark.parametrize("extension", [".js", ".ts"])
@pytest.mark.parametrize("text, code_view", CODE_VIEW_TEXTS, ids=["hole", "nested", "declined"])
def test_the_code_view_of_a_template_literal_does_not_move(extension, text, code_view):
    """The code view blanks a template literal whole -- its delimiters, its
    text and its holes -- and reads a declined one with no hole. The lane's
    second reading is a view of its own; this one is unchanged by it."""
    assert sym.blank_for_ext(extension, text) == code_view
