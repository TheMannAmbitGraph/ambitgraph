"""The public test tree stands on its own: no test reaches the private tooling, and neither a user document nor
the test tree names a file the public repository does not carry.

Logic: parses the shared fixtures file and every test module for imports, sys.path changes and path joins
that reach the tooling folder, and reads the four user documents for dates, evidence folders and the
repository paths they name. The comments and docstrings of every file below tests/ are held to the same
rules for paths and evidence folders; every file below tests/ is read whole for an absolute path of a real machine;
and every skip or xfail reason, which a public run prints, is read for a path, a commit hash or a date.
"""
import ast
import re
import tomllib
from pathlib import Path

from _comment_text import comment_regions, files_below_tests, read_text, region_lines

#: the repository root: this file sits in tests/, one level below it
REPO = Path(__file__).resolve().parent.parent
#: the test tree this file guards
TESTS = REPO / "tests"
#: the folder of invented sample repositories, whose sources stand in for other people's code
FIXTURES = TESTS / "fixtures"
#: the private tooling folder and package, which the public repository never carries
TOOLING = "tools"
#: the repository's top-level folders that the public repository never carries
PRIVATE_FOLDERS = (TOOLING, "docs")
#: the four documents a user reads at the repository root
USER_DOCUMENTS = ("README.md", "QUICKSTART.md", "DATA-FLOW.md", "ADDING-A-PACK.md")
#: every root document the public repository carries: the four above and the changelog
CARRIED_ROOT_DOCUMENTS = USER_DOCUMENTS + ("CHANGELOG.md",)
#: the calls whose string arguments are path segments joined in order
JOIN_CALLS = ("join", "joinpath")
#: the calls that list a pattern below the folder they are called on
GLOB_CALLS = ("glob", "rglob")
#: the segments that step up or stay put, so a path joined from them is still a folder found from __file__
STEPS = (".", "..")
#: the sys.path methods that add a folder to the import path
PATH_CHANGES = ("insert", "append", "extend")

# a calendar date written year-month-day
ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
# an evidence folder in either of its two shapes: a name that starts with the word and a hyphen, or the word as
# a folder of its own followed by a slash; in any letter case
EVIDENCE_FOLDER = re.compile(r"\bevidence-|(?<![\w./-])evidence[/]", re.IGNORECASE)
# the text between one pair of single backticks on one line
INLINE_CODE = re.compile(r"`([^`\n]+)`")
# the target of a Markdown link: the text inside the parentheses right after "]"
LINK_TARGET = re.compile(r"\]\(([^)\s]+)\)")
# a bare Markdown file name, a word ending ".md" with no path character right before it
MARKDOWN_NAME = re.compile(r"(?<![\w./-])[A-Za-z0-9][\w-]*\.md\b")
# a leading placeholder folder such as "<path-to-checkout>/"
PLACEHOLDER = re.compile(r"^<[^>]+>/")
# a path in prose whose first folder is a top-level folder of the repository, private or carried; a "*" in it
# makes it a pattern of file names
PROSE_PATH = re.compile(r"(?<![\w./-])(?:tools|docs|ambitgraph|ambit_map|tests)/[\w./*-]*[\w*-]")
# a bare Python file name, with no folder before it
PYTHON_FILE_NAME = re.compile(r"(?<![\w./-])[A-Za-z_][\w-]*\.py\b")
# a commit hash: seven to forty hexadecimal digits holding at least one digit and one letter
COMMIT_HASH = re.compile(r"\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b")
# an absolute path of a real machine: a drive-root interpreter install folder, a user's home folder, or a
# checkout of this repository, with either slash, doubled backslashes included
MACHINE_PATH = re.compile(
    r"\b[A-Za-z]:(?:\\\\|\\|/)+(?:Python\d{2,3}\b|Users(?:\\\\|\\|/)+[^\\/\s\"'`]+"
    r"|(?:[^\s\"'`]*?(?:\\\\|\\|/))?ambitgraph(?:\\\\|\\|/)+tests\b)", re.IGNORECASE)
#: the folder of the test tree whose files are invented sample repositories: a path their comments name is a
#: folder of that sample, never of this repository, so the path rule leaves their comments alone
SAMPLE_REPOSITORIES = "tests/fixtures/"
#: the calls whose reason a public run prints when a test is skipped or expected to fail
SKIP_CALLS = ("skip", "skipif", "xfail", "importorskip", "skipIf", "skipUnless")

#: invented modules, each holding one shape of reach and the line the walk must report it on
REACHING_SOURCES = (
    ("import tools.box\n", 1),
    ("from tools import helper\n", 1),
    ("def load():\n    from tools.box import leg\n", 2),
    ("import sys\nfrom pathlib import Path\nsys.path.insert(0, str(Path(__file__).parent.parent / 'tools'))\n", 3),
    ("import os\nimport sys\nSOURCE_FILE = os.path.abspath(__file__)\nOWN_FOLDER = os.path.dirname(SOURCE_FILE)\n"
     "sys.path.append(os.path.join(OWN_FOLDER, '..', 'tools'))\n", 5),
    ("from pathlib import Path\nREPO = Path(__file__).resolve().parents[1]\n"
     "SCRIPT = REPO / 'tools' / 'box' / 'run.sh'\n", 3),
    ("from pathlib import Path\nREPO = Path(__file__).resolve().parent.parent\n"
     "FOUND = sorted(REPO.glob('tools/*.py'))\n", 3),
    ("from pathlib import Path\nHERE = Path(__file__).parent\nUP = HERE / '..'\n"
     "HELPER = UP.joinpath('.', 'tools', 'helper.py')\n", 4),
    ("import os\nTOOL = os.path.join(os.path.dirname(__file__), 'tools', 'x.py')\n", 2),
)
#: invented modules the walk must pass: a sample folder or a name that only looks like the tooling
INNOCENT_SOURCES = (
    "def test_x(tmp_path):\n    (tmp_path / 'tools' / 'build.lua').write_text('')\n",
    "from pathlib import Path\nFIXTURES = Path(__file__).parent / 'fixtures'\n"
    "SAMPLE = FIXTURES / 'tools' / 'build.lua'\n",
    "def test_x(result):\n    assert result.tools.tools\n",
    "import tools_of_the_trade\nfrom sample_pkg import tools_view\n",
    "from pathlib import Path\nREPO = Path(__file__).parent.parent\nSHED = REPO / 'shed' / 'tools.py'\n",
    "PATTERN = 'tools/*.py'\n",
    "import sys\nsys.path.insert(0, '/opt/sample')\n",
)


def first_segment(path):
    """Return the first folder of a path written with either slash.

    @param path: a path as source or prose writes it (str)
    @return: the text before the first slash or backslash, or the whole text when it holds none (str)
    """
    return re.split(r"[/\\]", path, maxsplit=1)[0]


def is_text(node):
    """Return whether a node is a string constant.

    @param node: any node of a parsed module (ast.AST)
    @return: True for a str literal (bool)
    """
    return isinstance(node, ast.Constant) and isinstance(node.value, str)


def names_tooling(node):
    """Return whether a node is a string constant naming the tooling folder or a path inside it.

    @param node: any node of a parsed module (ast.AST)
    @return: True for "tools" or a path whose first folder is "tools" (bool)
    """
    return is_text(node) and first_segment(node.value) == TOOLING


def call_name(node):
    """Return the name a call is made by: the function's own name, or the method's attribute name.

    @param node: a call (ast.Call)
    @return: the bare name, or "" for a call on a computed function (str)
    """
    if isinstance(node.func, ast.Name):
        return node.func.id
    return node.func.attr if isinstance(node.func, ast.Attribute) else ""


def absolute_imports(tree):
    """Return every module a parsed file imports by absolute name, with the line of its import.

    @param tree: a parsed module (ast.Module)
    @return: (line, dotted module name) per imported module, at any depth of the file (list of tuple)
    """
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            # one "import a, b.c" line imports each of its names
            found += [(node.lineno, alias.name) for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            found.append((node.lineno, node.module))
    return found


def tooling_imports(tree):
    """Return every import whose first module part is the tooling package.

    @param tree: a parsed module (ast.Module)
    @return: (line, dotted module name) per such import (list of tuple)
    """
    # the first dotted part names the package a module comes from
    return [(line, module) for line, module in absolute_imports(tree) if module.split(".")[0] == TOOLING]


def joined_strings(expression):
    """Return every string constant an expression joins as a path segment.

    @param expression: any expression (ast.AST)
    @return: the string operands of each "/" and the string arguments of each join() or joinpath() (list)
    """
    joined = []
    for node in ast.walk(expression):
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            # either side of a "/" that is a string literal
            joined += [part for part in (node.left, node.right) if is_text(part)]
        elif isinstance(node, ast.Call) and call_name(node) in JOIN_CALLS:
            # every string literal handed to join() or joinpath()
            joined += [argument for argument in node.args if is_text(argument)]
    return joined


def is_anchored(expression, anchored):
    """Return whether an expression is the module's own folder, or one of its parents, found from __file__.

    Logic: it must read __file__ or a name already anchored, and join no segment but "." or "..".

    @param expression: any expression (ast.AST)
    @param anchored: the names already known to hold such a folder (set of str)
    @return: True when the expression is a folder found from the module's own location (bool)
    """
    # every bare name the expression reads
    read = {node.id for node in ast.walk(expression) if isinstance(node, ast.Name)}
    if "__file__" not in read and not read & anchored:
        return False
    return all(segment.value in STEPS for segment in joined_strings(expression))


def anchored_names(tree):
    """Return every name a module binds to its own folder or one of its parents.

    Logic: repeats over the module's plain and annotated assignments until no further name joins the set, so a
    name built from another anchored name is found whatever order the assignments come in.

    @param tree: a parsed module (ast.Module)
    @return: the anchored names (set of str)
    """
    # every (name, value) pair a plain or annotated assignment binds, at any depth of the module
    bindings = [(target.id, node.value) for node in ast.walk(tree)
                if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None
                for target in (node.targets if isinstance(node, ast.Assign) else [node.target])
                if isinstance(target, ast.Name)]
    anchored = set()
    grew = True
    while grew:
        grew = False
        for name, value in bindings:
            if name not in anchored and is_anchored(value, anchored):
                anchored.add(name)
                grew = True
    return anchored


def joins_tooling_onto_an_anchor(node, anchored):
    """Return whether one node puts the tooling folder directly onto a folder found from __file__.

    Logic: a "/" whose right side names the tooling and whose left side is anchored; a join() or joinpath()
    whose first segment past any "." or ".." names the tooling and whose base is anchored; a glob() or rglob()
    on an anchored folder whose pattern starts in the tooling folder.

    @param node: one node of a parsed module (ast.AST)
    @param anchored: the module's anchored names (set of str)
    @return: True when the node reaches the tooling folder from the module's own location (bool)
    """
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        return names_tooling(node.right) and is_anchored(node.left, anchored)
    if not isinstance(node, ast.Call):
        return False
    name = call_name(node)
    # the object a method is called on, which is the folder joinpath, glob and rglob work from
    receiver = node.func.value if isinstance(node.func, ast.Attribute) else None
    if name in GLOB_CALLS:
        return (receiver is not None and is_anchored(receiver, anchored)
                and bool(node.args) and names_tooling(node.args[0]))
    if name == "joinpath":
        base, segments = receiver, node.args
    elif name == "join" and node.args:
        # os.path.join takes its base as the first argument and the segments after it
        base, segments = node.args[0], node.args[1:]
    else:
        return False
    # the first segment past any "." or ".." steps is the one placed directly on the base
    first = next((segment for segment in segments if not (is_text(segment) and segment.value in STEPS)), None)
    return base is not None and is_anchored(base, anchored) and first is not None and names_tooling(first)


def changes_the_import_path_toward_tooling(node):
    """Return whether one node adds a folder holding the tooling name to sys.path.

    @param node: one node of a parsed module (ast.AST)
    @return: True for sys.path.insert, append or extend with a tooling constant anywhere in its arguments (bool)
    """
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr in PATH_CHANGES):
        return False
    owner = node.func.value
    # the method must be called on sys.path itself
    on_sys_path = (isinstance(owner, ast.Attribute) and owner.attr == "path"
                   and isinstance(owner.value, ast.Name) and owner.value.id == "sys")
    return on_sys_path and any(names_tooling(part) for argument in node.args for part in ast.walk(argument))


def tooling_reaches(source, filename):
    """Return every place one module's source reaches the tooling folder or package.

    @param source: the module's text (str)
    @param filename: the name each reach is reported under (str)
    @return: "<filename>:<line> <what>" per reach, in line order (list of str)
    @raises SyntaxError: when the source does not parse
    """
    tree = ast.parse(source, filename=filename)
    anchored = anchored_names(tree)
    # (line, what) per reach; a set, so one line reached twice by one route is reported once
    reaches = {(line, "imports " + module) for line, module in tooling_imports(tree)}
    for node in ast.walk(tree):
        if changes_the_import_path_toward_tooling(node):
            reaches.add((node.lineno, "puts the tooling folder on sys.path"))
        elif joins_tooling_onto_an_anchor(node, anchored):
            reaches.add((node.lineno, "joins the tooling folder onto a path built from __file__"))
    # each reach as "<filename>:<line> <what>", in line order
    return ["%s:%d %s" % (filename, line, what) for line, what in sorted(reaches)]


def public_test_modules():
    """Return every Python file of the test tree outside its fixtures folder.

    @return: the files, sorted (list of Path)
    """
    # a file is outside the fixtures when the fixtures folder is none of its parents
    return sorted(path for path in TESTS.rglob("*.py") if FIXTURES not in path.parents)


def carried_folders():
    """Return the top-level folders the public repository carries: each distributed package and the test tree.

    @return: the folder names (set of str)
    """
    config = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    packages = config.get("tool", {}).get("setuptools", {}).get("packages", [])
    # a dotted subpackage lives inside its top-level package's folder
    return {package.split(".")[0] for package in packages} | {"tests"}


def named_paths(document):
    """Return every word of a user document that could name a repository path, with its line.

    Logic: reads each line between two fence lines as code and every other line as prose; code yields its
    whitespace-separated words, prose its inline code words, its link targets and its bare Markdown file names.

    @param document: the document's text (str)
    @return: (line, word) per candidate, a leading "<placeholder>/" or "./" removed (list of tuple)
    """
    found, in_fence = [], False
    for number, line in enumerate(document.splitlines(), 1):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            words = line.split()
        else:
            # each inline code span splits into words; a link target and a bare .md name are one word each
            words = [word for span in INLINE_CODE.findall(line) for word in span.split()]
            words += LINK_TARGET.findall(line) + MARKDOWN_NAME.findall(line)
        for word in words:
            # quotes, brackets and edge punctuation around a word are not part of the path it names
            word = PLACEHOLDER.sub("", word.strip("\"'()[]{},;:"))
            found.append((number, word[2:] if word.startswith("./") else word))
    return found


def path_problem(word, carried):
    """Return why one word a document names breaks the public repository's promise, or "" when it holds.

    Logic: a link to another site is left alone; a path whose first folder is private is never carried; a path
    whose first folder is carried must exist; a bare Markdown name must be a root document the repository
    carries; any other word is not a repository path.

    @param word: one candidate the document names (str)
    @param carried: the carried top-level folders (set of str)
    @return: the problem in words, or "" (str)
    """
    if "://" in word or word.startswith(("#", "mailto:")):
        return ""
    if "/" in word or "\\" in word:
        folder = first_segment(word)
        if folder in PRIVATE_FOLDERS:
            return "names %s, which the public repository does not carry" % word
        if folder in carried and not (REPO / word).exists():
            return "names %s, which does not exist" % word
        return ""
    if MARKDOWN_NAME.fullmatch(word) and word not in CARRIED_ROOT_DOCUMENTS:
        return "names %s, which is not a root document the public repository carries" % word
    return ""


def carried_file_names(root, carried):
    """Return the name of every file inside a carried folder, so a bare file name can be checked as carried.

    @param root: the checkout root (Path)
    @param carried: the carried top-level folders (set of str)
    @return: the file names (set of str)
    """
    return {path.name for folder in carried for path in (root / folder).rglob("*")
            if path.is_file() and "__pycache__" not in path.parts}


def prose_problem(word, carried, names, root=REPO):
    """Return why one word of a comment, docstring or printed reason names what the public repository lacks.

    Logic: a path is judged by path_problem's rules against the given root, a pattern of file names passing when
    some carried file matches it; a bare file name passes when it is a carried root document or the name of a
    carried file.

    @param word: one path or file name the prose names (str)
    @param carried: the carried top-level folders (set of str)
    @param names: the names of the files the carried folders hold (set of str)
    @param root: the checkout root a carried path must exist below (Path)
    @return: the problem in words, or "" (str)
    """
    if "/" in word:
        folder = first_segment(word)
        if folder in PRIVATE_FOLDERS:
            return "names %s, which the public repository does not carry" % word
        found = any(root.glob(word)) if "*" in word else (root / word).exists()
        if folder in carried and not found:
            return "names %s, which does not exist" % word
        return ""
    if word in CARRIED_ROOT_DOCUMENTS or word in names:
        return ""
    return "names %s, which the public repository does not carry" % word


def comment_problems(relative, text, carried, names, root=REPO):
    """Return each place a test-tree file's comments or docstrings name what the public repository lacks.

    Logic: reads the file's comments and docstrings line by line; outside the sample repositories every
    repository path and bare Markdown name is judged by prose_problem (rule R-a); in every file an evidence
    folder name is a problem of its own (rule R-d).

    @param relative: the file's path from the root (str)
    @param text: the file's text (str)
    @param carried: the carried top-level folders (set of str)
    @param names: the names of the files the carried folders hold (set of str)
    @param root: the checkout root (Path)
    @return: (line, rule, word, problem) per problem, in line order (list of tuple)
    """
    found = []
    sample = relative.startswith(SAMPLE_REPOSITORIES)
    for number, line in region_lines(comment_regions(relative, text)):
        for match in EVIDENCE_FOLDER.finditer(line):
            found.append((number, "R-d", match.group(0), "names an evidence folder"))
        if sample:
            continue
        for word in PROSE_PATH.findall(line) + MARKDOWN_NAME.findall(line):
            problem = prose_problem(word, carried, names, root)
            if problem:
                found.append((number, "R-a", word, problem))
    return found


def machine_paths(text):
    """Return each absolute path of a real machine a file's text holds, anywhere in it.

    @param text: the file's text (str)
    @return: (line, rule, path) per match, in text order (list of tuple)
    """
    return [(text.count("\n", 0, match.start()) + 1, "R-e", match.group(0)) for match in MACHINE_PATH.finditer(text)]


def skip_reasons(text):
    """Return the text of every skip or xfail reason a Python file gives, with its line.

    Logic: a call or decorator named in SKIP_CALLS gives its reason as the keyword "reason" or "msg", or as the
    first argument of a skip or xfail and the second of a skipif, skipIf or skipUnless; the reason's text is
    every string literal its expression holds, joined in order, an f-string's placeholders left out.

    @param text: the file's text (str)
    @return: (line, reason) per reason; a file that does not parse gives none (list of tuple)
    """
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return []
    found = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and call_name(node) in SKIP_CALLS):
            continue
        name = call_name(node)
        reasons = [keyword.value for keyword in node.keywords if keyword.arg in ("reason", "msg")]
        position = 0 if name in ("skip", "xfail") else 1
        if not reasons and len(node.args) > position and name != "importorskip":
            reasons = [node.args[position]]
        for reason in reasons:
            words = "".join(part.value for part in ast.walk(reason) if is_text(part))
            if words:
                found.append((reason.lineno, words))
    return found


def reason_problems(relative, text, carried, names, root=REPO):
    """Return each place a skip or xfail reason tells what a public reader cannot follow (rule R-f).

    Logic: every repository path, bare Markdown name and bare Python file name in a reason is judged by
    prose_problem; a commit hash and a calendar date are problems of their own.

    @param relative: the file's path from the root (str)
    @param text: the file's text (str)
    @param carried: the carried top-level folders (set of str)
    @param names: the names of the files the carried folders hold (set of str)
    @param root: the checkout root (Path)
    @return: (line, rule, word, problem) per problem (list of tuple)
    """
    if not relative.endswith(".py"):
        return []
    found = []
    for number, reason in skip_reasons(text):
        for word in PROSE_PATH.findall(reason) + MARKDOWN_NAME.findall(reason) + PYTHON_FILE_NAME.findall(reason):
            problem = prose_problem(word, carried, names, root)
            if problem:
                found.append((number, "R-f", word, problem))
        for match in COMMIT_HASH.finditer(reason):
            found.append((number, "R-f", match.group(0), "names a commit"))
        for match in ISO_DATE.finditer(reason):
            found.append((number, "R-f", match.group(0), "carries a date"))
    return found


def tree_problems(root=REPO, only=None):
    """Return every R-a, R-d, R-e and R-f problem of the files below root/tests.

    @param root: the checkout root (Path)
    @param only: paths from the root to judge; None judges every file below tests/ (collection of str or None)
    @return: (path, line, rule, word, problem) per problem, and the count of files read (tuple of list and int)
    """
    carried = carried_folders()
    names = carried_file_names(root, carried)
    problems, read = [], 0
    for relative in files_below_tests(root):
        if only is not None and relative not in only:
            continue
        read += 1
        text = read_text(root, relative)
        rows = comment_problems(relative, text, carried, names, root) + reason_problems(
            relative, text, carried, names, root)
        rows += [(line, rule, word, "names an absolute path of a real machine") for line, rule, word in
                 machine_paths(text)]
        problems += [(relative,) + row for row in rows]
    return problems, read


def test_the_public_conftest_imports_nothing_from_the_private_tools():
    """The shared fixtures file imports no module of the tooling package, at module level or inside a function.

    Logic: parses tests/conftest.py; the walk must also see the file's pytest import, so an empty list of
    tooling imports is a reading of the file and never a blind walk.
    """
    tree = ast.parse((TESTS / "conftest.py").read_text(encoding="utf-8"), filename="tests/conftest.py")
    # the top-level package of every absolute import the walk saw
    seen = {module.split(".")[0] for _line, module in absolute_imports(tree)}
    assert "pytest" in seen, "the walk saw no pytest import in tests/conftest.py, so it read nothing"
    # each tooling import as ":<line> <module>"
    found = [":%d %s" % (line, module) for line, module in tooling_imports(tree)]
    assert not found, "tests/conftest.py imports the tooling package at " + ", ".join(found)


def test_no_public_test_imports_a_tools_module_or_puts_tools_on_the_path():
    """No module of the test tree outside its fixtures imports, path-loads or joins its way into the tooling.

    Logic: parses every such module and lists each tooling import, each sys.path change naming the folder and
    each join of the folder directly onto a path built from __file__; a module that does not read or parse is
    listed too; the walk must reach this file and find a planted reach, so an empty list is a reading.
    Limit: a tooling path assembled from a computed string, read from an environment variable, held on an
    attribute, carried by a loop variable, or handed as a module name to an import function is not seen here;
    such a reach fails when the suite runs in a checkout that holds no tooling folder.
    """
    planted = "from pathlib import Path\nROOT = Path(__file__).parent.parent\nHELPER = ROOT / 'tools' / 'helper.py'\n"
    assert tooling_reaches(planted, "planted.py"), "the walk misses a planted join, so it cannot read anything clean"
    modules = public_test_modules()
    assert Path(__file__).resolve() in modules, "the walk does not reach this very file"
    problems = []
    for module in modules:
        where = module.relative_to(REPO).as_posix()
        try:
            problems += tooling_reaches(module.read_text(encoding="utf-8"), where)
        except (SyntaxError, UnicodeDecodeError) as unreadable:  # a module the walk cannot read is never clean
            problems.append("%s could not be read: %s" % (where, type(unreadable).__name__))
    assert not problems, "the public test tree reaches the tooling folder:\n  " + "\n  ".join(problems)


def test_the_walk_reports_each_reaching_shape_and_passes_each_sample_folder():
    """The walk reports each planted reach at its own line, and nothing for a sample that only looks alike."""
    for source, line in REACHING_SOURCES:
        found = tooling_reaches(source, "planted.py")
        # some reach is reported at the very line the planted shape sits on
        assert any(reach.startswith("planted.py:%d " % line) for reach in found), (source, found)
    for source in INNOCENT_SOURCES:
        assert tooling_reaches(source, "sample.py") == [], source


def test_every_file_a_public_doc_names_is_in_the_export_and_no_doc_carries_a_date():
    """Each user document sits at the root, carries no date and no evidence folder, and names only carried files.

    Logic: reads each of the four documents; lists a missing one, each dated line, each evidence folder and each
    named path the public repository does not carry; the same reading must verify at least one carried path,
    so an empty list is a reading.
    """
    carried, problems, verified = carried_folders(), [], 0
    for name in USER_DOCUMENTS:
        document = REPO / name
        if not document.is_file():
            problems.append("%s is not at the repository root" % name)
            continue
        text = document.read_text(encoding="utf-8")
        for number, line in enumerate(text.splitlines(), 1):
            if ISO_DATE.search(line):
                problems.append("%s:%d carries a date" % (name, number))
            if EVIDENCE_FOLDER.search(line):
                problems.append("%s:%d names an evidence folder" % (name, number))
        for number, word in sorted(set(named_paths(text))):
            problem = path_problem(word, carried)
            if problem:
                problems.append("%s:%d %s" % (name, number, problem))
            elif "/" in word and first_segment(word) in carried:
                verified += 1
    assert verified, "no document named a carried repository path, so the reading verified nothing"
    assert not problems, "a user document names what the public repository lacks:\n  " + "\n  ".join(problems)


def problem_report(problems):
    """Return one line per problem: path, line, rule, the matched word and what is wrong.

    @param problems: rows as tree_problems returns them (list of tuple)
    @return: the report (str)
    """
    return "\n  ".join("%s:%d  %s  %s  -- %s" % row for row in problems)


def test_no_file_below_tests_names_what_the_public_repository_lacks():
    """The comments and docstrings below tests/ name only carried files and no evidence folder, no file holds an
    absolute path of a real machine, and no skip or xfail reason names a commit, a date or an uncarried file.

    Logic: tree_problems over this checkout; the walk must read the test modules and the samples beside them,
    so an empty list is a reading.
    """
    problems, read = tree_problems()
    assert read > 400, "only %d files read below tests/, so the walk is broken" % read
    assert not problems, "the test tree names what a public reader cannot follow:\n  " + problem_report(problems)


def _plant(root, relative, text):
    """Write one file below a temporary checkout root, its folders made.

    @param root: the temporary root (Path)
    @param relative: the file's path from the root (str)
    @param text: the file's text (str)
    """
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")


def test_each_rule_finds_its_planted_hit_and_passes_what_is_carried(tmp_path):
    """Each planted hit is reported at its line under its rule; a carried path, a sample repository's own
    folders and a string that is test data are passed."""
    machine = "C:" + "\\\\" + "Python" + "313"
    evidence = "evidence" + "/"
    _plant(tmp_path, "ambitgraph/real.py", "VALUE = 1\n")
    _plant(tmp_path, "tests/test_planted.py", (
        '"""Reads ambitgraph/real.py and ambitgraph/gone.py."""\n'
        "import pytest\n"
        "# the helper lives in tools/helper.py, as NOTES.md says, beside README.md\n"
        "# measured under " + evidence + "run\n"
        "DATA = 'tools/sample.py'\n"
        "EXE = '" + machine + "\\\\python.exe'\n"
        "@pytest.mark.skip(reason='needs land.py, since a1b2c3d4')\n"
        "def test_x():\n"
        "    pytest.skip('dated ' + '2020-01-02')\n"))
    _plant(tmp_path, "tests/fixtures/sample/build.py", "# the sample's own docs/guide.md and tools/gen.py\n")
    problems, read = tree_problems(tmp_path)
    assert read == 2
    assert [row[:4] for row in problems] == [
        ("tests/test_planted.py", 1, "R-a", "ambitgraph/gone.py"),
        ("tests/test_planted.py", 3, "R-a", "tools/helper.py"),
        ("tests/test_planted.py", 3, "R-a", "NOTES.md"),
        ("tests/test_planted.py", 4, "R-d", evidence),
        ("tests/test_planted.py", 7, "R-f", "land.py"),
        ("tests/test_planted.py", 7, "R-f", "a1b2c3d4"),
        ("tests/test_planted.py", 9, "R-f", "2020-01-02"),
        ("tests/test_planted.py", 6, "R-e", machine),
    ], problems


def test_a_pattern_of_file_names_passes_when_a_carried_file_matches_it(tmp_path):
    """A path with a "*" names the files it matches: it passes when one exists and fails when none does."""
    _plant(tmp_path, "tests/test_pattern.py", "# read by tests/test_pat*.py and tests/test_none_*.py\n")
    problems, _read = tree_problems(tmp_path)
    assert [row[1:4] for row in problems] == [(1, "R-a", "tests/test_none_*.py")], problems


def test_a_subset_judges_only_the_named_files(tmp_path):
    """tree_problems with `only` reads the named files and no other."""
    _plant(tmp_path, "tests/test_one.py", "# see tools/a.py\n")
    _plant(tmp_path, "tests/test_two.py", "# see tools/b.py\n")
    problems, read = tree_problems(tmp_path, only={"tests/test_two.py"})
    assert read == 1 and [row[0] for row in problems] == ["tests/test_two.py"], problems


def test_a_file_led_by_a_byte_order_mark_is_read(tmp_path):
    """A sample that starts with a byte-order mark is read like any other, its comments included."""
    target = tmp_path / "tests" / "test_marked.py"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"\xef\xbb\xbf# see tools/a.py\nVALUE = 1\n")
    problems, _read = tree_problems(tmp_path)
    assert [row[:3] for row in problems] == [("tests/test_marked.py", 1, "R-a")], problems
