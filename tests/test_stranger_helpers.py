"""The proof travels with the copy.

IN PLAIN WORDS: a check that quietly stops checking is worse than no check, and
the shared helpers next door have exactly that failure mode — so two tests of
the stranger harness came across with them.

ORIGIN: both mirror tests in the stranger harness's own test file (the
stranger harness is the script stranger_helpers.py is extracted from), aimed
at this repository's copy and written as plain assertions rather than through
that script's own `check()` reporter. The proof must travel with the copy, or
it checks code nobody uses.

WHY THESE TWO AND NOT THE WHOLE FILE: the rest of that harness tests its own
script — its reporting, its flags, its results file. These two test the SHARED
BLOCK, which is the only part that lives in two places.
"""
import ast
import inspect
import tempfile
from pathlib import Path

import stranger_helpers as S

# Every function in stranger_helpers except clean_child_env, which is written
# there rather than copied and is excluded by name. A function added to the copy
# later is covered automatically, because a test that must be REMEMBERED when
# the copy grows is a test that will be forgotten.
MINE_NOT_THEIRS = {"clean_child_env"}


def copied_functions():
    return [f for name, f in sorted(vars(S).items())
            if inspect.isfunction(f)
            and f.__module__ == S.__name__
            and name not in MINE_NOT_THEIRS]


def test_the_clean_check_still_works_when_the_file_is_moved():
    """`our_folders_on_path` runs in more than one repository. Finding the tree
    with `Path(__file__).parents[3]` is correct only while the file sits exactly
    three levels below the tree it tests for; anywhere else that points
    elsewhere, so the check would find no leaks because it was looking in the
    wrong place, WHICH READS EXACTLY LIKE A CLEAN ENVIRONMENT. The root must be
    an argument, and the matching must be on path boundaries so a sibling with a
    similar name is not swept in.

    This repository is one of those other places, so this test is the
    moved-file case rather than a simulation of it.

    The outside path is BUILT, not typed: a Windows-style literal read on a
    posix filesystem is one relative component, resolves under the working
    directory — inside the tree when pytest runs at the repo root — and the
    check then reports a leak for a path that exists on no filesystem. The
    system temp directory is absolute and outside the tree on every platform
    this suite runs on."""
    tree = str(S.REPO_ROOT)
    outside = str(Path(tempfile.gettempdir()) / "site-packages")
    assert S.folders_of_ours_in([tree + "/ambit_map"], tree) != [], \
        "a path inside our tree must be reported"
    assert S.folders_of_ours_in([outside], tree) == [], \
        "a path outside our tree must not be"
    assert S.folders_of_ours_in([tree], tree) != [], "the tree itself counts"
    assert S.folders_of_ours_in([tree + "-backup"], tree) == [], \
        "a SIBLING whose name merely starts with ours must not be swept in"
    assert S.folders_of_ours_in(["", None], tree) == [], \
        "empty entries are ignored, not crashed on"


def test_the_shared_block_reaches_for_nothing_of_ours():
    """The shared functions live in two repositories. If any of them calls a
    helper or a constant of the script they came from, the copy compiles here
    and then fails somewhere the copy cannot see.

    MATCHED ON THE AST, NOT ON TEXT. A forbidden literal `run(` also matches
    `subprocess.run(`, a call every shared function is entitled to make, so a
    text match reports clean code as dirty when it is the CHECK that is wrong.
    A regex on identifier boundaries is a better guess about text and still a
    guess; `subprocess.run(...)` contributes the bare Name `subprocess`, while
    a call to the source script's own `run(...)` contributes `run`, and the AST
    draws that line exactly with nothing to trust. Comments and docstrings drop
    out for free.

    THE SUBJECTS ARE DISCOVERED, NOT LISTED. A list of function names written
    by hand here would go stale exactly where new code is added, so the
    SUBJECTS come from copied_functions() above, and the only list written
    here is the MATCHER: the source script's own helper and constant names.
    """
    FORBIDDEN_NAMES = {"record", "CHILD_ENV", "OUR_TREE", "NO_OPEN", "run",
                       "die_did_not_run", "RESULTS", "DEFAULT_PORT"}

    def borrowed_names(fn):
        tree = ast.parse(inspect.getsource(fn))
        return sorted({n.id for n in ast.walk(tree)
                       if isinstance(n, ast.Name) and n.id in FORBIDDEN_NAMES})

    for fn in copied_functions():
        hits = borrowed_names(fn)
        assert not hits, "%s depends on %s, which does not exist here" % (
            fn.__name__, hits)


def test_the_copy_is_not_silently_empty():
    """The same failure the two tests above guard against, one level up: both
    iterate the copied functions, so if the copy were ever emptied — a bad
    extraction, a bad merge — they would iterate nothing, pass, and report that
    the shared code is sound.

    A guard whose subject can vanish must assert its subject exists."""
    names = [f.__name__ for f in copied_functions()]
    assert "our_folders_on_path" in names, names
    assert "folders_of_ours_in" in names, names
    assert len(names) >= 3, names


def test_the_acceptance_teardown_cannot_fail_a_test_or_stay_silent():
    """THE ACCEPTANCE HARNESS'S OWN TEARDOWN, pinned here because it lives in a
    file that skips without a wheel and this one always runs.

    Each check closes one way a guard fails without saying so:
      · the teardown reads the return code, because subprocess.run does not
        raise without check=True, so a refused stop would otherwise be silent;
      · it never calls `_ambit`, whose timeout path calls `pytest.fail` —
        `Failed` subclasses BaseException, not Exception, so an `except
        Exception` around it misses exactly that failure and a hung stop would
        redden the test; for the same reason it never calls `fail` or raises;
      · every test that can leave a server behind takes the fixture, so a test
        that catches a wrong bind does not leave the server it caught.

    Read on the AST rather than by grep: this is a statement about what the
    function CALLS, and a grep matches the prose about the code."""
    import ast as _ast
    from pathlib import Path as _Path

    src = _Path(__file__).resolve().parent / "test_cake_0_1_0_friends.py"
    tree = _ast.parse(src.read_text(encoding="utf-8"))

    teardown = next((n for n in tree.body
                     if isinstance(n, _ast.FunctionDef)
                     and n.name == "stop_any_served_map"), None)
    assert teardown is not None, "the teardown fixture is gone"

    called = {n.id for n in _ast.walk(teardown) if isinstance(n, _ast.Name)}
    assert "_ambit" not in called, \
        "the teardown calls _ambit, whose timeout path calls pytest.fail"
    attrs = {n.attr for n in _ast.walk(teardown) if isinstance(n, _ast.Attribute)}
    assert "fail" not in attrs, "a teardown must not call pytest.fail"
    assert "returncode" in attrs, \
        "the teardown does not read the return code, so a refused stop is silent"
    assert not any(isinstance(n, _ast.Raise) for n in _ast.walk(teardown)), \
        "a teardown that raises can redden a run it was protecting"

    # every test that can leave a server behind takes the fixture
    for fn in tree.body:
        if not isinstance(fn, _ast.FunctionDef) or not fn.name.startswith("test_"):
            continue
        body = _ast.dump(fn)
        starts_a_server = '"--once"' not in body and "'--once'" not in body \
            and "_ambit" in {n.id for n in _ast.walk(fn) if isinstance(n, _ast.Name)}
        if starts_a_server:
            assert "stop_any_served_map" in [a.arg for a in fn.args.args], \
                "%s can leave a map running and has no teardown" % fn.name


def test_clean_child_env_makes_the_child_clean():
    """clean_child_env is written in stranger_helpers.py, not copied: the
    copied code PROVES an environment is clean, this one MAKES it clean first.
    The leak is real — this code base sets PYTHONPATH itself, and a child that
    inherits it imports the working tree instead of the installed package."""
    env = S.clean_child_env()
    for leaky in S.LEAKY:
        assert leaky not in env, leaky
    assert env.get("PYTHONNOUSERSITE") == "1"
    assert S.clean_child_env({"AMBIT_X": "1"}).get("AMBIT_X") == "1"
