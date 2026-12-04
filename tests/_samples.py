"""tests/_samples.py -- gives a family of test samples back under its real names, in a temporary copy.

The samples of the tests are stored as plain text for every tool that reads the repository, and they take their page
names only where the product needs them: a page <stem>.jsp is stored as <stem>_jsp.txt, a page fragment <stem>.jspf
as <stem>_jspf.txt, and the two samples named .py that are not Python on purpose as <stem>_py.txt. Asked for a
family, a folder under tests/fixtures, this module copies it once per test session into a temporary folder, writing
each stored name under its real name and every other file as it is, and returns that folder. The copy keeps the
family's own folder name, writes bytes only (no link, no permission bits) and refuses two files that would land on one
name, case aside, so it reads the same on Windows and on Linux.

family(name) -> the copy of tests/fixtures/<name>; every_family() -> the copy of tests/fixtures itself.
"""
import atexit
import shutil
import tempfile
from pathlib import Path

#: the fixtures folder: this file sits in tests/, beside it
FIXTURES = Path(__file__).resolve().parent / "fixtures"

#: each stored name ending -> the real name ending it gives back
STORED_ENDINGS = {"_jsp.txt": ".jsp", "_jspf.txt": ".jspf"}

#: the two samples named .py that a Python reader refuses: their stored paths under the fixtures folder. Only these
#: give back <stem>_py.txt as <stem>.py, since the fixtures hold real .py files and other text named so.
NOT_PYTHON = frozenset({"dialects/supabase/calls_py.txt", "symbols/py_unparseable_py.txt"})

#: (fixtures folder, family) -> the copy already made this session
_COPIES = {}
#: the one temporary folder every copy of this session sits in, made at the first request
_SESSION = []


def given_back_names(names, family):
    """Map each name of a family to the name it is given back under.

    Steps: turn each stored page or fragment name into its page name, and each of the two listed .py samples into
    its .py name; leave every other name as it is; then refuse any two names whose real names meet when case is
    ignored, since such a pair is one file on Windows.

    @param names: posix paths relative to the family's folder (iterable of str)
    @param family: the family's posix path relative to the fixtures folder, "" for the fixtures folder itself (str)
    @return: each name -> its real name (dict)
    @raises ValueError: when two names would give back one real name, naming both
    """
    real_names = {}
    for name in names:
        real = name
        for stored, ending in STORED_ENDINGS.items():
            if name.endswith(stored):
                real = name[:-len(stored)] + ending
        # the path under the fixtures folder decides whether a _py.txt name is one of the two listed samples
        under_fixtures = family + "/" + name if family else name
        if under_fixtures in NOT_PYTHON:
            real = name[:-len("_py.txt")] + ".py"
        real_names[name] = real
    landed = {}
    for name, real in sorted(real_names.items()):
        # the key a file system that ignores case uses for the same path
        key = real.lower()
        if key in landed:
            raise ValueError("two samples of %r give back one name, %r: %r and %r"
                             % (family, real, landed[key], name))
        landed[key] = name
    return real_names


def _session_folder():
    """Return the temporary folder this session's copies sit in, making it, and its removal at exit, once.

    @return: the folder (Path)
    """
    if not _SESSION:
        folder = Path(tempfile.mkdtemp(prefix="ambit-samples-"))
        atexit.register(shutil.rmtree, folder, ignore_errors=True)
        _SESSION.append(folder)
    return _SESSION[0]


def _copy(source, family):
    """Copy one folder into the session folder under its own name, every stored sample under its real name.

    @param source: the folder to copy (Path)
    @param family: its posix path relative to the fixtures folder, "" for the fixtures folder itself (str)
    @return: the copy (Path)
    """
    if not source.is_dir():
        raise FileNotFoundError("no sample folder at %s" % source)
    files = {path.relative_to(source).as_posix(): path for path in sorted(source.rglob("*")) if path.is_file()}
    real_names = given_back_names(files, family)
    # a numbered folder per copy, so two families of one name from different fixtures folders never meet
    target = _session_folder() / str(len(_COPIES)) / source.name
    target.mkdir(parents=True)
    for name, path in files.items():
        destination = target / real_names[name]
        destination.parent.mkdir(parents=True, exist_ok=True)
        # bytes only: no link, no permission bits and no time stamps travel with the copy
        destination.write_bytes(path.read_bytes())
    return target


def family(name, fixtures=FIXTURES):
    """Return the session's copy of one family, its stored samples under their real names.

    @param name: the family's folder under the fixtures folder, a posix path such as "edges" (str)
    @param fixtures: the fixtures folder, tests/fixtures unless a test of this module builds its own (Path)
    @return: the copy, a folder named as the family's own (Path)
    @raises FileNotFoundError: when the fixtures folder holds no such family
    @raises ValueError: when two of its files would give back one name
    """
    key = (Path(fixtures).resolve(), name)
    if key not in _COPIES:
        _COPIES[key] = _copy(key[0] / name, name)
    return _COPIES[key]


def every_family(fixtures=FIXTURES):
    """Return the session's copy of the whole fixtures folder, every family's stored samples under their real names.

    @param fixtures: the fixtures folder, tests/fixtures unless a test of this module builds its own (Path)
    @return: the copy, a folder named as the fixtures folder (Path)
    """
    key = (Path(fixtures).resolve(), "")
    if key not in _COPIES:
        _COPIES[key] = _copy(key[0], "")
    return _COPIES[key]
