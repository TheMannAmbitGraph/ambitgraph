"""Every git call in this repository that lists file names reads them NUL-separated, with -z.

Without -z, git prints a path holding a non-ASCII byte, a double quote, a backslash or a control character
inside double quotes with octal escapes. A reader that splits such output on newlines holds a mangled name, so
a check built on it can pass the very file it exists to refuse, or refuse a file it should pass. The rule is
kept by these tests rather than by care.

THE RULE, for every tracked Python file: every call, or list or tuple literal outside a call, whose string
arguments name a listing subcommand also carries "-z", alone or inside a combined short flag such as "-rz".
The listing subcommands are ls-files, ls-tree, diff-tree, diff-index, diff-files, check-ignore, check-attr and
whatchanged always; diff, show, log and merge-tree with a name flag (--name-only, --name-status, --numstat,
--raw, --stat, --summary, --dirstat, --patch-with-stat, --patch-with-raw, --compact-summary); apply with
--numstat; status with a short or porcelain format; grep unless file names are suppressed (-h, --no-filename,
-q, --quiet); rev-list with --objects; clean with -n or --dry-run; worktree with list. A combined short flag
counts as each of its letters, so "-sb" is a short status format. A module-level tuple or list of string
constants, or a sum of them, passed to a call whole, splatted or summed, is read there as its strings, and not
again where it is written.

A string handed to a call named like a process start (run, Popen, call, check_call, check_output, getoutput,
getstatusoutput, system, popen, create_subprocess_shell, create_subprocess_exec) or to any call given
shell=True is a command line, and so is one assigned to a name, the way a command is built before it is run.
Every git command in a command line is read as the shell rule below reads a script line, wherever it stands,
after "cd dir &&" or an environment assignment as well. An f-string is read with each interpolated value as a
placeholder word, and a %-format by its format string. The same string handed to any other call is text, such
as an error message, and is not read. A call that only tests whether anything was listed carries -z too, since
an empty -z listing is empty exactly when the plain one is.

grep has to be told apart from the system's grep, so it counts as a listing only in a git call: one whose
callee or words name git, or one made through a parameter of the function it sits in or of any function
enclosing it, because an injected runner's own name cannot say what it runs.

THE RULE, for every tracked shell script: each "git ..." command on a line, up to a pipe, a list operator, a
closing parenthesis or a backtick, is split into words and held to the same rule; comment lines are skipped.
A line count of such a listing stops being an emptiness test once it carries -z, since its records then end
in NUL rather than a newline, so a script counts bytes instead.

WHAT IT CANNOT SEE: a subcommand or flag built at run time (a variable, a concatenation, str.format, a
command line split into a list, an unpacked sequence other than a module-level tuple of string constants); a
module tuple's name rebound inside a function; a runner bound to a local name or an attribute (runner = _git;
self.run(...)); a git grep through a module-level runner whose name does not say git; git named by a path or
a variable (git.exe, /usr/bin/git, "$GIT"); a "-z" that is not git's own flag, such as one inside a pickaxe
value (-Sfuzz), after "--", or given as another argument's value; a "git ..." string handed straight to a
helper that is not itself a process start; a shell command continued onto the next line by a backslash; a
string compared to a command, which is a matcher in a test and rightly not read; a reader that takes names
from a patch's headers instead of from a listing; files other than .py, .sh and .bash, such as an extensionless
script, a .zsh or a .pyw.

THE CONTROL COMES FIRST: planted sources, one per form a call can take, must each be flagged exactly as often
as stated, and each clean twin with -z must not be. A detector that cannot flag a planted call has not looked.
"""
import ast
import re
import shlex
import subprocess
from pathlib import Path

import pytest

from ambitgraph.inventory import _parse_ls_files_z

REPO = Path(__file__).resolve().parent.parent

#: Tracked Python files that do not parse on purpose: fixtures for the parsers' own error paths. A sample stored
#: under a text name (<stem>_py.txt, given back as <stem>.py by tests/_samples.py) is listed by its stored name.
_UNPARSEABLE_FIXTURES = frozenset({
    "tests/fixtures/dialects/supabase/calls_py.txt",
    "tests/fixtures/symbols/py_unparseable_py.txt",
})

#: Planted Python sources, each with the number of listings without -z the detector must report in it.
_PYTHON_CONTROL = (
    ("a helper call", 'git(repo, "ls-files")\n', 1),
    ("a helper call with -z", 'git(repo, "ls-files", "-z")\n', 0),
    ("a subprocess list", 'subprocess.run(["git", "ls-tree", "-r", "--name-only", sha])\n', 1),
    ("a subprocess list with a combined -rz", 'subprocess.run(["git", "ls-tree", "-rz", "--name-only", sha])\n', 0),
    ("an assigned list", 'command = ["git", "diff", "--name-only", base]\n', 1),
    ("an assigned list with -z", 'command = ["git", "diff", "--name-only", "-z", base]\n', 0),
    ("a keyword tuple", 'subprocess.run(args=("git", "status", "--porcelain"))\n', 1),
    ("a keyword tuple with -z", 'subprocess.run(args=("git", "status", "--porcelain", "-z"))\n', 0),
    ("a shell command string", 'subprocess.run("git diff-tree --no-commit-id --name-only -r HEAD", shell=True)\n', 1),
    ("a shell command string with -z",
     'subprocess.run("git diff-tree -z --no-commit-id --name-only -r HEAD", shell=True)\n', 0),
    ("a grep showing file names", 'git(repo, "grep", "-n", "needle")\n', 1),
    ("a grep with file names suppressed", 'git(repo, "grep", "-h", "needle")\n', 0),
    ("a worktree listing", '_git("worktree", "list", "--porcelain")\n', 1),
    ("a worktree listing with -z", '_git("worktree", "list", "--porcelain", "-z")\n', 0),
    ("a diff printing a patch, no name flag", 'git(repo, "diff", base)\n', 0),
    ("a call that lists nothing", 'git(repo, "rev-parse", "HEAD")\n', 0),
    ("a command string compared, not called", 'found = "git status --porcelain" in joined\n', 0),
    ("a docstring naming a listing", 'def f():\n    """Calls git ls-files without -z."""\n', 0),
    ("a grep through an injected runner", 'def find(run):\n    run("grep", "-n", "needle")\n', 1),
    ("a grep through an injected runner with -z", 'def find(run):\n    run("grep", "-n", "-z", "needle")\n', 0),
    ("a plain grep outside any git call", 'subprocess.run(["grep", "-n", "needle", "notes.txt"])\n', 0),
    ("a shell command string through os.system", 'os.system("git ls-files > tracked.txt")\n', 1),
    ("a message that begins like a command", 'raise GitError("git diff --numstat printed a record it cannot read")\n', 0),
    ("a command list built first, then run", 'command = ["git", "ls-files"]\nsubprocess.run(command)\n', 1),
    ("a command string built first, then run with shell=True",
     'command = "git ls-files"\nsubprocess.run(command, shell=True)\n', 1),
    ("a command string built first, with -z", 'command = "git ls-files -z"\nsubprocess.run(command, shell=True)\n', 0),
    ("a listing through a runner wrapper",
     'def lister(*words):\n    return subprocess.run(["git", *words])\nlister("ls-files")\n', 1),
    ("a grep through a module-level runner whose name does not say git, which is not seen",
     'def lister(*words):\n    return subprocess.run(["git", *words])\nlister("grep", "-n", "needle")\n', 0),
    ("an f-string command line with shell=True", 'subprocess.run(f"git diff --name-only {base}", shell=True)\n', 1),
    ("an f-string command assigned, then run with shell=True",
     'command = f"git ls-files {folder}"\nsubprocess.run(command, shell=True)\n', 1),
    ("an f-string command line through os.system", 'os.system(f"git ls-files > {out}")\n', 1),
    ("a percent-format command line with shell=True",
     'subprocess.run("git diff --name-only %s" % base, shell=True)\n', 1),
    ("a command line led by cd &&, with shell=True", 'subprocess.run("cd repo && git ls-files", shell=True)\n', 1),
    ("a command line led by an environment assignment, with shell=True",
     'subprocess.run("LC_ALL=C git status --porcelain", shell=True)\n', 1),
    ("an asyncio shell command in an async def",
     'async def f():\n    await asyncio.create_subprocess_shell("git ls-files")\n', 1),
    ("a diff-index with --name-only", 'subprocess.run(["git", "diff-index", "--name-only", "HEAD"])\n', 1),
    ("a diff-index with --cached and --name-status",
     'subprocess.run(["git", "diff-index", "--cached", "--name-status", "HEAD"])\n', 1),
    ("a diff-files with --name-only", 'subprocess.run(["git", "diff-files", "--name-only"])\n', 1),
    ("a check-attr over a path", 'subprocess.run(["git", "check-attr", "-a", "--", path])\n', 1),
    ("a whatchanged listing", 'subprocess.run(["git", "whatchanged", "-1"])\n', 1),
    ("an apply with --numstat", 'subprocess.run(["git", "apply", "--numstat", patch])\n', 1),
    ("a log with --patch-with-stat", 'subprocess.run(["git", "log", "--patch-with-stat", "-1"])\n', 1),
    ("a log with --patch-with-raw", 'subprocess.run(["git", "log", "--patch-with-raw", "-1"])\n', 1),
    ("a show with --compact-summary", 'subprocess.run(["git", "show", "--compact-summary", "HEAD"])\n', 1),
    ("a status with combined short flags -sb", 'subprocess.run(["git", "status", "-sb"])\n', 1),
    ("a clean with combined short flags -nd", 'subprocess.run(["git", "clean", "-nd"])\n', 1),
    ("a grep through an enclosing function's runner from a nested helper",
     'def find(run):\n    def batch():\n        return run("grep", "-n", "needle")\n    return batch()\n', 1),
    ("a module tuple splatted into a helper call",
     'SELECTION = ("-c", "core.quotepath=false", "diff")\n_git_bytes(repo, *SELECTION, "--numstat")\n', 1),
    ("a module tuple splatted into a list",
     'SELECTION = ("-c", "core.quotepath=false", "diff")\nsubprocess.run(["git", *SELECTION, "--name-only"])\n', 1),
    ("a sum of module tuples splatted into a call",
     'BASE = ("-c", "core.splitIndex=false")\nSELECTION = BASE + ("diff", "--no-prefix")\n'
     '_git_bytes(repo, *SELECTION, "--name-only")\n', 1),
    ("an f-string command line with -z before the interpolation",
     'subprocess.run(f"git diff --name-only -z {base}", shell=True)\n', 0),
    ("an f-string command line with -z after the interpolation",
     'subprocess.run(f"git ls-files {folder} -z", shell=True)\n', 0),
    ("a percent-format command line with -z", 'subprocess.run("git diff --name-only -z %s" % base, shell=True)\n', 0),
    ("a command line led by cd &&, with -z", 'subprocess.run("cd repo && git ls-files -z", shell=True)\n', 0),
    ("a grep through an enclosing function's runner from a nested helper, with -z",
     'def find(run):\n    def batch():\n        return run("grep", "-n", "-z", "needle")\n    return batch()\n', 0),
    ("an apply with --numstat and -z", 'subprocess.run(["git", "apply", "--numstat", "-z", patch])\n', 0),
    ("a module tuple splatted into a helper call, with -z",
     'SELECTION = ("-c", "core.quotepath=false", "diff")\n_git_bytes(repo, *SELECTION, "--numstat", "-z")\n', 0),
    ("an f-string message handed to an exception", 'raise GitError(f"git ls-files failed in {folder}")\n', 0),
    ("a module tuple holding git and its subcommand, splatted into a call",
     'LISTING = ("git", "ls-files")\nsubprocess.run([*LISTING, "--cached"])\n', 1),
    ("a module tuple holding git and its subcommand, splatted into a call given -z",
     'LISTING = ("git", "ls-files")\nsubprocess.run([*LISTING, "-z"])\n', 0),
    ("a module list summed at the call with a list holding -z",
     'COMMAND = ["git", "ls-files"]\nsubprocess.run(COMMAND + ["-z"])\n', 0),
    ("a module list summed at the call with a list", 'COMMAND = ["git", "ls-files"]\nsubprocess.run(COMMAND + ["--cached"])\n', 1),
    ("a module tuple built on another, splatted into a call given -z",
     'BASE = ("git", "ls-files")\nFULL = BASE + ("--cached",)\nsubprocess.run([*FULL, "-z"])\n', 0),
)

#: Planted shell lines, each with the number of listings without -z the detector must report in it.
_SHELL_CONTROL = (
    ("a counted status", 'DIRTY=$(git -C "$WT" status --porcelain | wc -l)\n', 1),
    ("a status counted in bytes with -z", 'DIRTY=$(git -C "$WT" status --porcelain -z | wc -c)\n', 0),
    ("a listing redirected to a file", 'git ls-files > tracked.txt\n', 1),
    ("a listing in backticks", 'changed=`git diff --name-only HEAD`\n', 1),
    ("a listing after a list operator", 'cd "$WT" && git ls-tree -r --name-only HEAD\n', 1),
    ("a listing with -z after a list operator", 'cd "$WT" && git ls-tree -rz --name-only HEAD\n', 0),
    ("a call that lists nothing", 'HEAD_SHA=$(git -C "$WT" rev-parse HEAD)\n', 0),
    ("a comment naming a listing", '# git ls-files would quote this name\n', 0),
    ("a diff-index listing", 'git diff-index --name-only HEAD\n', 1),
    ("a diff-index listing with -z", 'git diff-index --name-only -z HEAD\n', 0),
    ("a status with combined short flags", 'git status -sb\n', 1),
    ("a status with combined short flags and -z", 'git status -sb -z\n', 0),
)

#: The flag pairs of the two listings in ambitgraph/gate_check.py whose subcommand sits in a module tuple it
#: splats into the call, so only a detector that resolves that tuple can see a -z go missing there.
_SPLATTED_LISTINGS = ('"--numstat", "-z"', '"--name-only", "-z"')

# The flags that make diff, show, log and merge-tree print file names.
_NAME_FLAGS = frozenset({"--name-only", "--name-status", "--numstat", "--raw", "--stat", "--summary", "--dirstat",
                         "--patch-with-stat", "--patch-with-raw", "--compact-summary"})

# Subcommands that always print file names, and the ones that do only with one of their flags.
_ALWAYS_LISTING = frozenset({"ls-files", "ls-tree", "diff-tree", "diff-index", "diff-files", "check-ignore",
                             "check-attr", "whatchanged"})
_LISTING_WITH_FLAG = {
    "diff": _NAME_FLAGS,
    "show": _NAME_FLAGS,
    "log": _NAME_FLAGS,
    "merge-tree": _NAME_FLAGS,
    "status": frozenset({"-s", "--short", "--porcelain"}),
    "rev-list": frozenset({"--objects"}),
    "clean": frozenset({"-n", "--dry-run"}),
    "worktree": frozenset({"list"}),
    "apply": frozenset({"--numstat"}),
}

# Flags with which git grep prints no file name at all.
_GREP_WITHOUT_NAMES = frozenset({"-h", "--no-filename", "-q", "--quiet"})

# The names of the calls that start a process (subprocess's, os's and asyncio's), which run a string they are
# handed as a command line.
_PROCESS_STARTS = frozenset({"run", "Popen", "call", "check_call", "check_output", "getoutput", "getstatusoutput",
                             "system", "popen", "create_subprocess_shell", "create_subprocess_exec"})

# One git command inside a shell line: from the word git up to a pipe, a list operator, a closing
# parenthesis or a backtick; the word must start the line or follow white space or one of those.
_SHELL_GIT_COMMAND = re.compile(r"(?:^|[\s(;&|`])git\s+([^|;&)`]*)")


def carries_z(words):
    """Whether a call's words include -z, alone or inside a combined short flag such as -rz.

    @param words: the call's string arguments, in order (list of str)
    @return: True when -z is among them (bool)
    """
    return any(word.startswith("-") and not word.startswith("--") and "z" in word[1:] for word in words)


def listed_subcommand(words, git_context):
    """The git subcommand in a call's words that prints file names, or None.

    @param words: the call's string arguments, in order (list of str)
    @param git_context: whether the call is known to run git, which "grep" alone cannot show (bool)
    @return: the subcommand's name when the words make it print file names, else None (str or None)
    """
    # each flag compared without any "=value" it carries, so --porcelain=v2 reads as --porcelain
    flags = {word.split("=", 1)[0] for word in words}
    # a combined short flag also counts as each of its letters, so -sb reads as -s and -b, as carries_z reads -rz
    flags |= {"-" + letter for word in words if word.startswith("-") and not word.startswith("--")
              for letter in word[1:]}
    for word in words:
        if word in _ALWAYS_LISTING:
            return word
        if word in _LISTING_WITH_FLAG and flags & _LISTING_WITH_FLAG[word]:
            return word
        if word == "grep" and git_context and not flags & _GREP_WITHOUT_NAMES:
            return word
    return None


def string_value(node):
    """The text a string expression holds as far as the source writes it out, or None.

    Logic: a str constant is its own text; an f-string is its literal parts with "{}" standing in for each
    interpolated value; a %-format is its format string, its placeholders such as %s left in place.
    @param node: an expression node (ast.AST)
    @return: the text, or None for any other expression (str or None)
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        # each interpolated value becomes "{}", so the words on either side of it stay apart and in order
        return "".join(part.value if isinstance(part, ast.Constant) else "{}" for part in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
        return string_value(node.left)
    return None


def sequence_strings(node, tuples):
    """The strings a tuple or list of string constants holds, read through module names and sums of them.

    @param node: an expression node (ast.AST)
    @param tuples: the module's names already known to hold such a sequence, name -> its strings (dict)
    @return: the strings in order, or None when any part is not a string constant or such a sequence (list or None)
    """
    if isinstance(node, ast.Name):
        return tuples.get(node.id)
    if isinstance(node, (ast.Tuple, ast.List)):
        strings = []
        for element in node.elts:
            if not (isinstance(element, ast.Constant) and isinstance(element.value, str)):
                return None
            strings.append(element.value)
        return strings
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = sequence_strings(node.left, tuples), sequence_strings(node.right, tuples)
        return None if left is None or right is None else left + right
    return None


def module_tuples(tree):
    """Every module-level name whose last binding is a tuple or list of string constants, or a sum of such.

    Logic: each binding's tuple and list literals are recorded under its name, together with those of the names
    it is built from, so a call that reads the name stands in for every literal the name was written with.
    @param tree: a parsed module (ast.Module)
    @return: name -> its strings in order, and name -> the ids of the literals it is written with (tuple of dicts)
    """
    tuples, literals = {}, {}
    for statement in tree.body:
        if isinstance(statement, ast.Assign) and len(statement.targets) == 1:
            target, value = statement.targets[0], statement.value
        elif isinstance(statement, ast.AnnAssign) and statement.value is not None:
            target, value = statement.target, statement.value
        else:
            continue
        if isinstance(target, ast.Name):
            strings = sequence_strings(value, tuples)
            # a later binding to anything unreadable takes the name out again
            if strings is None:
                tuples.pop(target.id, None)
                continue
            tuples[target.id] = strings
            written = literals.setdefault(target.id, set())
            for node in ast.walk(value):
                if isinstance(node, (ast.Tuple, ast.List)):
                    written.add(id(node))
                elif isinstance(node, ast.Name):
                    written |= literals.get(node.id, set())
    return tuples, literals


def literal_words(node, tuples, used):
    """The strings a call argument holds: itself, a list or tuple literal's elements, or a module tuple it names.

    Logic: a module tuple counts passed whole, splatted, or summed with others or with a literal; each module name
    read that way is added to `used`.
    @param node: one argument's syntax node (ast.AST)
    @param tuples: the module's names bound to tuples of string constants, name -> its strings (dict)
    @param used: the module tuple names read so far, added to here (set of str)
    @return: the string values, in order; empty for anything built at run time (list of str)
    """
    if isinstance(node, ast.Starred):
        node = node.value
    if isinstance(node, (ast.Name, ast.BinOp)):
        strings = sequence_strings(node, tuples)
        if strings is not None:
            used.update(name.id for name in ast.walk(node) if isinstance(name, ast.Name))
            return strings
    text = string_value(node)
    if text is not None:
        return [text]
    if isinstance(node, (ast.List, ast.Tuple)):
        words = []
        for element in node.elts:
            # an element is read when it is a string or a splatted module tuple; a nested list is its own literal
            if isinstance(element, ast.Starred) or string_value(element) is not None:
                words += literal_words(element, tuples, used)
        return words
    return []


def callee_name(call):
    """The called function's own name, without its object: git, _run, run, ...

    @param call: a call node (ast.Call)
    @return: the name, or "" for a call through anything else (str)
    """
    if isinstance(call.func, ast.Name):
        return call.func.id
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return ""


def starts_a_process(call):
    """Whether a call runs a "git ..." string it is handed as a command line.

    @param call: a call node (ast.Call)
    @return: True when the call is named like a process start or is given shell=True (bool)
    """
    return callee_name(call) in _PROCESS_STARTS or any(keyword.arg == "shell" for keyword in call.keywords)


def parameter_names(function):
    """Every parameter name of a function or lambda, *args and **kwargs included.

    @param function: a function or lambda node (ast.FunctionDef, ast.AsyncFunctionDef or ast.Lambda)
    @return: the names (frozenset of str)
    """
    spec = function.args
    names = [argument.arg for argument in spec.posonlyargs + spec.args + spec.kwonlyargs]
    names += [extra.arg for extra in (spec.vararg, spec.kwarg) if extra is not None]
    return frozenset(names)


def calls_with_parameters(tree):
    """Every call in a module, each paired with the parameter names of every function it sits in.

    @param tree: a parsed module (ast.Module)
    @return: (call, parameter names) pairs; module-level calls carry an empty set (list of tuple)
    """
    found = []
    pending = [(tree, frozenset())]
    while pending:
        node, parameters = pending.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            # a nested function still calls through its enclosing functions' parameters
            parameters = parameters | parameter_names(node)
        if isinstance(node, ast.Call):
            found.append((node, parameters))
        pending.extend((child, parameters) for child in ast.iter_child_nodes(node))
    return found


def git_commands(text):
    """The words of each git command in one command line, split as a shell would split them.

    @param text: a command line, or one line of a shell script (str)
    @return: one word list per git command found, the word git itself left out (list of list of str)
    """
    commands = []
    for command in _SHELL_GIT_COMMAND.finditer(text):
        try:
            commands.append(shlex.split(command.group(1)))
        except ValueError:
            commands.append(command.group(1).split())
    return commands


def listing_violations(source, file_name):
    """Every listing call in one Python source that does not carry -z.

    Logic: a call is read with all its literal arguments together (a helper's words arrive one by one, the words
    of a module tuple it names with them); a list or tuple literal outside any call's arguments, and not written
    into a module tuple a call reads, is read on its own (an assigned command); a string handed to a process
    start, or assigned to a name, is a command line, and every git command in it is read the way the shell rule
    reads a script line.
    @param source: the file's text or bytes (str or bytes)
    @param file_name: the name used in each report line (str)
    @return: one "<file>:<line>: <subcommand> without -z" line per violation, in line order (list of str)
    @raises SyntaxError: when the source does not parse
    """
    tree = ast.parse(source)
    tuples, written_with = module_tuples(tree)
    used = set()
    found = []

    def judge(words, git_context, line):
        """Record one violation when these words list names without -z."""
        subcommand = listed_subcommand(words, git_context)
        if subcommand is not None and not carries_z(words):
            found.append((line, "%s:%d: %s without -z" % (file_name, line, subcommand)))

    def judge_command_line(text, line):
        """Judge every git command a command-line string holds, wherever in the line it stands."""
        for words in git_commands(text):
            judge(words, True, line)

    calls = calls_with_parameters(tree)
    # every list or tuple literal handed straight to a call, so it is read once, as part of that call
    argument_ids = {id(value) for call, _parameters in calls
                    for value in list(call.args) + [keyword.value for keyword in call.keywords]}
    for call, parameters in calls:
        arguments = list(call.args) + [keyword.value for keyword in call.keywords]
        words = [word for argument in arguments for word in literal_words(argument, tuples, used)]
        injected = isinstance(call.func, ast.Name) and call.func.id in parameters
        judge(words, "git" in callee_name(call).lower() or "git" in words or injected, call.lineno)
        for word in words if starts_a_process(call) else ():
            judge_command_line(word, call.lineno)
    # a module tuple a call reads is judged there, as part of that call, never again where it is written
    read_elsewhere = argument_ids | {literal for name in used for literal in written_with.get(name, ())}
    for node in ast.walk(tree):
        if isinstance(node, (ast.List, ast.Tuple)) and id(node) not in read_elsewhere:
            # a literal read on its own marks no module tuple as read at a call, so a throwaway set takes its names
            words = literal_words(node, tuples, set())
            judge(words, "git" in words, node.lineno)
        # a command string assigned to a name, to be run later
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
            text = string_value(node.value)
            if text is not None:
                judge_command_line(text, node.lineno)
    return [report for _line, report in sorted(found)]


def shell_listing_violations(text, file_name):
    """Every git listing in one shell script that does not carry -z.

    @param text: the script's text (str)
    @param file_name: the name used in each report line (str)
    @return: one "<file>:<line>: <subcommand> without -z" line per violation, in line order (list of str)
    """
    found = []
    for number, line in enumerate(text.split("\n"), 1):
        if line.lstrip().startswith("#"):
            continue
        for words in git_commands(line):
            subcommand = listed_subcommand(words, True)
            if subcommand is not None and not carries_z(words):
                found.append("%s:%d: %s without -z" % (file_name, number, subcommand))
    return found


def tracked(*pathspecs):
    """Every tracked path matching the pathspecs, read NUL-separated from git's index.

    @param pathspecs: git pathspecs such as "*.py" (str)
    @return: repository-relative paths, as git stores them (list of str)
    """
    listing = subprocess.run(["git", "-C", str(REPO), "ls-files", "-z", "--", *pathspecs],
                             capture_output=True, check=True)
    return _parse_ls_files_z(listing.stdout)


@pytest.mark.parametrize("label, source, expected", _PYTHON_CONTROL, ids=[case[0] for case in _PYTHON_CONTROL])
def test_the_detector_flags_each_planted_python_form_exactly_as_often_as_stated(label, source, expected):
    assert len(listing_violations(source, "planted.py")) == expected, label


@pytest.mark.parametrize("label, text, expected", _SHELL_CONTROL, ids=[case[0] for case in _SHELL_CONTROL])
def test_the_detector_flags_each_planted_shell_form_exactly_as_often_as_stated(label, text, expected):
    assert len(shell_listing_violations(text, "planted.sh")) == expected, label


@pytest.mark.parametrize("flags", _SPLATTED_LISTINGS)
def test_removing_z_from_a_listing_built_on_a_splatted_module_tuple_is_reported(flags):
    """A copy of gate_check.py with one splatted listing's -z removed reports exactly one violation more."""
    source = (REPO / "ambitgraph" / "gate_check.py").read_text(encoding="utf-8")
    assert source.count(flags) == 1, "%s no longer appears exactly once in ambitgraph/gate_check.py" % flags
    without_z = source.replace(flags, flags.replace(', "-z"', ""))
    before = len(listing_violations(source, "ambitgraph/gate_check.py"))
    assert len(listing_violations(without_z, "ambitgraph/gate_check.py")) == before + 1


def test_the_tracked_listing_finds_python_and_shell_files():
    """An empty listing would let both tree tests pass having read nothing."""
    assert tracked("*.py"), "git listed no tracked Python file"
    assert tracked("*.sh", "*.bash"), "git listed no tracked shell script"


@pytest.mark.parametrize("path", sorted(_UNPARSEABLE_FIXTURES))
def test_each_listed_unparseable_fixture_is_tracked_and_still_does_not_parse(path):
    assert tracked(path) == [path], "%s is listed as an unparseable fixture but is not tracked" % path
    with pytest.raises((SyntaxError, ValueError)):
        ast.parse((REPO / path).read_bytes())


def test_every_tracked_python_file_lists_names_with_z():
    violations = []
    unread = []
    for path in tracked("*.py"):
        try:
            violations += listing_violations((REPO / path).read_bytes(), path)
        except (SyntaxError, ValueError):
            if path not in _UNPARSEABLE_FIXTURES:
                unread.append(path)
    assert not unread, "tracked Python files that do not parse, so their calls were not read: %s" % unread
    assert not violations, "git listings without -z:\n" + "\n".join(violations)


def test_every_tracked_shell_script_lists_names_with_z():
    violations = []
    for path in tracked("*.sh", "*.bash"):
        violations += shell_listing_violations((REPO / path).read_text(encoding="utf-8"), path)
    assert not violations, "git listings without -z:\n" + "\n".join(violations)
