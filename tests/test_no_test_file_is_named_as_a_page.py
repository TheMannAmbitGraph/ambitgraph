"""No file of the tests folder is named as a page, and the two samples that are not Python are not named as Python.

The page samples are stored as <stem>_jsp.txt and <stem>_jspf.txt, and the two .py samples that a Python reader
refuses on purpose as <stem>_py.txt, so every tool that reads the repository reads them as plain text. The tests ask
for them through tests/_samples.py, which gives each family back under its real names in a temporary folder.
"""
from pathlib import Path

#: the tests folder: this file sits in it
TESTS = Path(__file__).resolve().parent
#: the name endings of a page and of a page fragment, lower case
PAGE_ENDINGS = (".jsp", ".jspf")
#: each sample that is not Python: its real path under tests/fixtures -> the family that holds it
NOT_PYTHON = {
    "dialects/supabase/calls.py": "dialects",
    "symbols/py_unparseable.py": "symbols",
}


def _files_under_tests():
    """Return every file under the tests folder, as a posix path relative to it.

    @return: the paths in sorted order (list of str)
    """
    return [path.relative_to(TESTS).as_posix() for path in sorted(TESTS.rglob("*")) if path.is_file()]


def test_the_walk_reaches_the_tests_folder():
    """The walk below finds this file and the fixtures, so an empty answer from it says something."""
    files = _files_under_tests()
    assert Path(__file__).name in files
    assert sum(1 for rel in files if rel.startswith("fixtures/")) > 100, len(files)


def test_no_file_under_tests_is_named_as_a_page():
    """No file under tests/ has a name ending in .jsp or .jspf, in any case."""
    named_as_pages = [rel for rel in _files_under_tests() if rel.lower().endswith(PAGE_ENDINGS)]
    assert not named_as_pages, "%d files named as pages:\n  %s" % (len(named_as_pages), "\n  ".join(named_as_pages))


def test_the_samples_that_are_not_python_are_stored_as_text_and_given_back_as_python():
    """Neither .py path exists under tests/fixtures, and each family given back holds it with the stored bytes.

    The helper is imported here rather than at the top, so the two pins above read the tree on their own.
    """
    import _samples  # tests/_samples.py
    for real, family in NOT_PYTHON.items():
        stored = TESTS / "fixtures" / (real[:-len(".py")] + "_py.txt")
        assert not (TESTS / "fixtures" / real).exists(), real
        given_back = _samples.family(family) / real[len(family) + 1:]
        assert given_back.read_bytes() == stored.read_bytes(), real
