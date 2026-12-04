"""No shipped module may cut text with str.splitlines unless the call is listed here.

str.splitlines also ends a line at a form feed, a line separator and six more
characters that git, a patch and a JSON-lines file do not count as line ends.
Every call in the shipped packages is therefore either converted or named in
the list below by its own text, so a new call cannot arrive unseen, an edited
call has to be looked at again, and a converted call cannot stay listed.

The method reached without a call written on it counts as a use too: a bare
reference such as text.splitlines or str.splitlines handed on to be called
elsewhere, and the method's name as a whole string, the form getattr takes.
"""
import ast
import tomllib
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

#: Calls that still cut text with str.splitlines, by kind:
#: (module path, enclosing function, the call expression as written).
_LISTED_CALLS = {
    "builds the line lists of a patch": (
        ('ambitgraph/mds.py', 'apply_bundle',
         'new_text.replace("\\r\\n", "\\n").splitlines(keepends=True)'),
        ('ambitgraph/mds.py', 'apply_bundle',
         'old_text.replace("\\r\\n", "\\n").splitlines(keepends=True)'),
        ('ambitgraph/merge_jsp.py', 'apply_merge_jsp',
         'new.decode("utf-8", "replace").splitlines(keepends=True)'),
        ('ambitgraph/merge_jsp.py', 'apply_merge_jsp',
         'old.decode("utf-8", "replace").splitlines(keepends=True)'),
        ('ambitgraph/merge_jsp.py', 'apply_merge_jsp',
         'old.decode("utf-8", "replace").splitlines(keepends=True)'),
        ('ambitgraph/merge_jsp.py', 'apply_merge_jsp',
         'plan["fragment"].decode("utf-8", "replace") .splitlines(keepends=True)'),
        ('ambitgraph/merge_jsp.py', 'apply_merge_jsp',
         'web_xml_edit["new"].decode("utf-8", "replace").splitlines(keepends=True)'),
    ),
    "parses a text file line by line": (
        ('ambit_map/dialects/contract.py', 'deps_from_requirements',
         'text.splitlines()'),
        ('ambitgraph/action_items.py', '_parse',
         'text.splitlines()'),
        ('ambitgraph/action_items.py', 'render_guide',
         '(text or "").splitlines()'),
        ('ambitgraph/docs_discovery.py', 'parse_front_matter',
         'text.splitlines()'),
        ('ambitgraph/inventory.py', '_is_minified',
         'text.splitlines()'),
        ('ambitgraph/symbols.py', '_cpp_header_by_constructs',
         'text.splitlines()'),
        ('ambitgraph/symbols.py', '_swift_declaration_span',
         'head[:start].splitlines()'),
        ('ambitgraph/symbols.py', '_swift_signature',
         'decl_span.splitlines()'),
        ('ambitgraph/symbols.py', '_swift_statement_head',
         'head.splitlines()'),
    ),
    "takes the first or last line of a tool's output for a message": (
        ('ambit_map/daemon.py', '_installed_engine_identity',
         'proc.stdout.strip().splitlines()'),
        ('ambitgraph/cli.py', '_run_characterization',
         '(r.stdout + r.stderr).strip().splitlines()'),
        ('ambitgraph/gate_check.py', '_base_blobs',
         'stderr.splitlines()'),
        ('ambitgraph/gate_check.py', '_commit_epoch',
         'out.strip().splitlines()'),
        ('ambitgraph/gate_check.py', '_git_bytes',
         'stderr.splitlines()'),
        ('ambitgraph/gate_check.py', '_git_bytes',
         'stderr.strip().splitlines()'),
        ('ambitgraph/parameterize.py', 'build_parameterized_report',
         'd["text"].splitlines()'),
    ),
}


def _shipped_modules():
    """Return every Python file of the packages the wheel ships.
    Logic: the package list is read from pyproject.toml, and a package ships
    the modules directly inside its own folder.

    @return: the module paths, repo-relative with forward slashes, sorted (list of str)
    """
    project = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    modules = []
    for package in project["tool"]["setuptools"]["packages"]:
        folder = REPO / package.replace(".", "/")      # a dotted package is a nested folder
        modules += [path.relative_to(REPO).as_posix() for path in folder.glob("*.py")]
    return sorted(modules)


def _splitlines_uses(source):
    """Return every use of str.splitlines in a module's source with what encloses it.
    Logic: walks the syntax tree, so a mention in a comment or inside a longer string
    is not a use. Three shapes are a use: a call written on the method, a reference to
    the method with no call written on it, and the method's name as a whole string.
    A use's text is its own expression with every run of whitespace made one space.

    @param source: the module's text (str)
    @return: (enclosing function, use text) per use; the function is
        "(module level)" outside any definition (list of tuple)
    """
    found = []
    called = set()      # id() of each method reference that a recorded call is written on

    def text_of(node):
        """
        @param node: one expression of the module (ast.AST)
        @return: the expression as written, on one line (str)
        """
        # a node with no recorded end position has no source segment: it is written back
        # out from the tree instead
        written = ast.get_source_segment(source, node) or ast.unparse(node)
        # split() with no argument cuts at any whitespace run, line breaks included
        return " ".join(written.split())

    def visit(node, owner):
        """Record the uses under one node, descending with the name of what encloses them.

        @param node: the syntax node whose children are examined (ast.AST)
        @param owner: the qualified name of the function or class enclosing them (str)
        """
        for child in ast.iter_child_nodes(node):
            inner = owner
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                # a nested definition extends the name; a top-level one starts it
                inner = child.name if owner == "(module level)" else owner + "." + child.name
            if (isinstance(child, ast.Call) and isinstance(child.func, ast.Attribute)
                    and child.func.attr == "splitlines"):
                found.append((owner, text_of(child)))
                # the call is met before the reference it is written on, which is
                # marked here so the walk below does not record it a second time
                called.add(id(child.func))
            elif (isinstance(child, ast.Attribute) and child.attr == "splitlines"
                    and id(child) not in called):
                found.append((owner, text_of(child)))
            elif isinstance(child, ast.Constant) and child.value == "splitlines":
                found.append((owner, text_of(child)))
            visit(child, inner)

    visit(ast.parse(source), "(module level)")
    return found


def _uses_in_shipped_modules():
    """Count the uses of str.splitlines in every shipped module.

    @return: {(module path, enclosing function, use text): occurrences} (Counter)
    """
    uses = Counter()
    for module in _shipped_modules():
        for owner, text in _splitlines_uses((REPO / module).read_text(encoding="utf-8")):
            uses[(module, owner, text)] += 1
    return uses


def _listed():
    """Flatten the listed calls into the same shape the scan produces.

    @return: {(module path, enclosing function, call text): occurrences} (Counter)
    """
    return Counter(entry for entries in _LISTED_CALLS.values() for entry in entries)


def _beyond(counted, allowed):
    """Return what one count holds beyond another, as lines a person can act on.

    @param counted: the occurrences to check (Counter)
    @param allowed: the occurrences they may reach (Counter)
    @return: one "module::function  call text" line per excess occurrence, sorted (list of str)
    """
    # Counter subtraction keeps only the positive differences
    return sorted(f"{module}::{owner}  {text}"
                  for (module, owner, text), extra in (counted - allowed).items()
                  for _occurrence in range(extra))


def test_the_scan_sees_a_call_and_ignores_a_mention():
    source = ("def reader(text):\n"
              "    # text.splitlines() in a comment is not a call\n"
              "    note = 'text.splitlines() in a string is not a call'\n"
              "    return text.splitlines(), note\n")
    assert _splitlines_uses(source) == [("reader", "text.splitlines()")]


def test_the_scan_sees_the_method_reached_without_a_call_written_on_it():
    source = ("def reader(text, texts):\n"
              "    cut = text.splitlines\n"
              "    every = list(map(str.splitlines, texts))\n"
              "    named = getattr(text, 'splitlines')()\n"
              "    return cut(), every, named\n")
    assert _splitlines_uses(source) == [
        ("reader", "text.splitlines"),
        ("reader", "str.splitlines"),
        ("reader", "'splitlines'")]


def test_an_edited_listed_call_is_both_a_new_call_and_a_missing_one():
    listed = Counter({("module.py", "reader", "text.splitlines()"): 1})
    edited = Counter(("module.py", owner, text) for owner, text in _splitlines_uses(
        "def reader(text):\n    return text.strip().splitlines()\n"))
    assert _beyond(edited, listed) == ["module.py::reader  text.strip().splitlines()"]
    assert _beyond(listed, edited) == ["module.py::reader  text.splitlines()"]


def test_every_shipped_package_has_modules_to_scan():
    modules = _shipped_modules()
    project = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    for package in project["tool"]["setuptools"]["packages"]:
        prefix = package.replace(".", "/") + "/"
        # at least one module sits directly in this package's own folder
        assert any(module.startswith(prefix) and "/" not in module[len(prefix):]
                   for module in modules), f"no module found for {package}"


def test_no_shipped_module_holds_an_unlisted_splitlines_call():
    unlisted = _beyond(_uses_in_shipped_modules(), _listed())
    assert not unlisted, (
        "str.splitlines also cuts at a form feed, a line separator and their kin; "
        "cut at the line ends the text's own format counts, or list the call with "
        "its kind:\n  " + "\n  ".join(unlisted))


def test_every_listed_splitlines_call_is_still_there():
    gone = _beyond(_listed(), _uses_in_shipped_modules())
    assert not gone, (
        "a listed call was converted, edited or removed; take it off the list:\n  "
        + "\n  ".join(gone))
