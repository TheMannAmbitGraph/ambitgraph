"""tests/README.md tells a reader how to run this suite.

Each thing the document says that the project sets somewhere else is held to that place. The two commands of
its "Run them" section, the extras its commands install, the packages it says the first command adds, the marks
and the test folder its pytest commands name, and the Python floor are compared with pyproject.toml. The browser
it tells a reader to install is compared with the browsers the tests launch.
"""
import re
import shlex
import tomllib
from pathlib import Path

#: the root of the clone or checkout that holds this suite
ROOT = Path(__file__).resolve().parent.parent
DOCUMENT = ROOT / "tests" / "README.md"
RUN_HEADING = "## Run them"
INSTALL = 'python -m pip install -e ".[dev]"'
RUN = 'python -m pytest tests -q -m "not timing"'
#: the words of a pytest mark expression that are not marks
MARK_OPERATORS = {"not", "and", "or"}
#: the words that open the list of packages the first command adds
PACKAGES_LEAD = "the packages the tests import:"


def _project():
    """pyproject.toml of this clone, parsed.

    @return: the tables of the project file (dict)
    """
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def _document():
    """The whole text of tests/README.md.

    @return: the document (str)
    """
    return DOCUMENT.read_text(encoding="utf-8")


def _commands(text):
    """Every command the document shows, as argument lists.

    A command is a line indented by four spaces, or a code span that opens with "python -m".

    @param text: the document (str)
    @return: one argument list per command, in the order shown (list of list of str)
    """
    shown = [line.strip() for line in text.splitlines() if line.startswith("    ") and line.strip()]
    shown += [span for span in re.findall(r"`([^`]+)`", text) if span.startswith("python -m ")]
    return [shlex.split(command) for command in shown]


def _extras_installed(argv):
    """The extras one pip command installs from the clone itself.

    @param argv: one command (list of str)
    @return: the extras named inside ".[...]", in the order written (list of str)
    """
    if argv[:4] != ["python", "-m", "pip", "install"]:
        return []
    return [extra for word in argv for group in re.findall(r"^\.\[([\w,-]+)\]$", word) for extra in group.split(",")]


def _requirement_name(requirement):
    """The package a requirement names, without its version bounds.

    @param requirement: one entry of an extra, such as "mcp>=1.2,<2" (str)
    @return: the package name (str)
    """
    return re.split(r"[<>=!~;\[ ]", requirement, maxsplit=1)[0]


def test_the_run_section_shows_the_install_and_then_the_run_and_no_other_command():
    """The section a reader copies from holds exactly the two commands, in order: the lines indented by four
    spaces between the heading and the next heading are the install and then the run."""
    lines = _document().splitlines()
    assert lines.count(RUN_HEADING) == 1
    section = []
    for line in lines[lines.index(RUN_HEADING) + 1:]:
        if line.startswith("#"):
            break
        section.append(line)
    assert [line for line in section if line.startswith("    ") and line.strip()] == ["    " + INSTALL, "    " + RUN]


def test_every_extra_a_command_installs_is_one_the_project_declares():
    """A reader who types an install command gets an extra that exists: each name inside ".[...]" in any command
    is a key of the project's optional dependencies, and the commands name at least the two the document needs."""
    declared = set(_project()["project"]["optional-dependencies"])
    named = [extra for argv in _commands(_document()) for extra in _extras_installed(argv)]
    assert set(named) <= declared, sorted(set(named) - declared)
    assert named[:1] == ["dev"] and "ui" in named


def test_the_first_command_installs_pytest_and_the_packages_the_document_lists():
    """The sentence under the commands lists what the first command adds. The packages it lists are exactly the
    requirements of the extra that command installs, and pytest is one of them."""
    text = _document()
    assert text.count(PACKAGES_LEAD) == 1
    sentence = text.split(PACKAGES_LEAD, 1)[1].split(". ", 1)[0]
    listed = re.findall(r"`([^`]+)`", sentence)
    extras = _project()["project"]["optional-dependencies"]
    installed = [_requirement_name(requirement) for extra in _extras_installed(shlex.split(INSTALL))
                 for requirement in extras[extra]]
    assert sorted(listed) == sorted(installed)
    assert "pytest" in installed


def test_each_pytest_command_names_the_configured_folder_and_only_declared_marks():
    """Each pytest command of the document runs the folder the project configures and selects by marks the
    project declares, so no command of the document is refused as naming an unknown mark."""
    settings = _project()["tool"]["pytest"]["ini_options"]
    declared = {entry.split(":", 1)[0].strip() for entry in settings["markers"]}
    assert "--strict-markers" in settings["addopts"].split()
    pytest_commands = [argv[3:] for argv in _commands(_document()) if argv[:3] == ["python", "-m", "pytest"]]
    assert len(pytest_commands) == 2
    for arguments in pytest_commands:
        expressions = [arguments[place + 1] for place, word in enumerate(arguments) if word == "-m"]
        assert len(expressions) == 1, arguments
        assert set(expressions[0].split()) - MARK_OPERATORS <= declared, arguments
        folders = [word for word in arguments if not word.startswith("-") and word not in expressions]
        assert folders == settings["testpaths"], arguments


def test_the_run_leaves_out_exactly_the_mark_the_timed_command_selects():
    """The two pytest commands divide the suite between them: the run leaves out one mark and the timed command
    selects that same mark, so every test belongs to exactly one of the two."""
    selected = [arguments[arguments.index("-m") + 1] for arguments in
                (argv[3:] for argv in _commands(_document()) if argv[:3] == ["python", "-m", "pytest"])]
    assert selected[0] == "not " + selected[1]


def test_the_python_floor_the_document_states_is_the_projects():
    """The oldest Python the document names is the one the project requires."""
    floor = _project()["project"]["requires-python"]
    assert floor.startswith(">=")
    assert "Python " + floor[2:] + " or newer" in _document()


def test_the_browser_the_document_installs_is_the_one_the_tests_launch():
    """The document tells a reader which browser to install for the tests that open a page. Those are exactly
    the browsers the test files launch through Playwright."""
    launched = set()
    for path in sorted((ROOT / "tests").rglob("*.py")):
        launched.update(re.findall(r"\.(chromium|firefox|webkit)\.launch\(", path.read_text(encoding="utf-8")))
    installs = [argv[4:] for argv in _commands(_document()) if argv[:4] == ["python", "-m", "playwright", "install"]]
    assert len(installs) == 1
    assert set(installs[0]) == launched
