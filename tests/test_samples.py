"""The sample helper gives a family of samples back under its real names, byte for byte, once per session.

The samples of the tests are stored under neutral text names: a page <stem>.jsp as <stem>_jsp.txt, a fragment
<stem>.jspf as <stem>_jspf.txt, and the two named samples that are not Python as <stem>_py.txt. Every check below
builds a small fixtures folder of its own in a temporary folder, asks the helper for a family of it, and reads the copy
the helper returns: the names it gives back, the bytes of each file, a family with nothing stored, a second request,
and two stored names that would give back one real name.
"""
import pytest

import _samples  # tests/_samples.py


def _write(root, files):
    """Write each file's bytes under a folder, making the folders it needs.

    @param root: the folder to write under (Path)
    @param files: path relative to root -> the file's bytes (dict)
    @return: root (Path)
    """
    for rel, data in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return root


def _listing(folder):
    """Return every file under a folder with its bytes.

    @param folder: the folder to read (Path)
    @return: posix path relative to folder -> the file's bytes (dict)
    """
    return {path.relative_to(folder).as_posix(): path.read_bytes()
            for path in sorted(folder.rglob("*")) if path.is_file()}


#: Bytes no text reader may change: a byte-order mark, a CRLF line end, a lone CR and a byte that is not UTF-8.
AWKWARD = b"\xef\xbb\xbf<%! int f() { return 0; } %>\r\n<p>a</p>\rb\xff\n"


def test_a_stored_page_and_fragment_are_given_back_under_their_page_names(tmp_path):
    """Each <stem>_jsp.txt comes back as <stem>.jsp and each <stem>_jspf.txt as <stem>.jspf, in any subfolder."""
    root = _write(tmp_path / "fixtures", {
        "pages/index_jsp.txt": b"<p>index</p>\n",
        "pages/WEB-INF/head_jspf.txt": b"<p>head</p>\n",
        "pages/Main.java": b"class Main { }\n",
    })
    copy = _samples.family("pages", root)
    assert sorted(_listing(copy)) == ["Main.java", "WEB-INF/head.jspf", "index.jsp"]


def test_every_file_keeps_its_bytes(tmp_path):
    """A given-back page holds the stored file's bytes exactly, marks, carriage returns and stray bytes included."""
    root = _write(tmp_path / "fixtures", {"pages/odd_jsp.txt": AWKWARD, "pages/plain.txt": AWKWARD})
    copy = _samples.family("pages", root)
    assert _listing(copy) == {"odd.jsp": AWKWARD, "plain.txt": AWKWARD}


def test_a_family_without_stored_samples_is_copied_unchanged(tmp_path):
    """A family with no stored name comes back with the same names and the same bytes, under its own folder name."""
    files = {"app/main.py": b"def main():\n    pass\n", "app/notes_py.txt": b"not listed\n", "README": b"r\n"}
    root = _write(tmp_path / "fixtures", {"plain/" + rel: data for rel, data in files.items()})
    copy = _samples.family("plain", root)
    assert copy.name == "plain"
    assert copy != root / "plain"
    assert _listing(copy) == files


def test_a_second_request_in_one_session_is_answered_from_the_same_copy(tmp_path):
    """The family is copied once: a second request returns the same folder and sees no file added since."""
    root = _write(tmp_path / "fixtures", {"pages/a_jsp.txt": b"a\n"})
    first = _samples.family("pages", root)
    _write(root, {"pages/b_jsp.txt": b"b\n"})
    second = _samples.family("pages", root)
    assert second == first
    assert sorted(_listing(second)) == ["a.jsp"]


def test_a_stored_name_beside_its_real_name_stops_the_copy(tmp_path):
    """a_jsp.txt beside a.jsp would give back a.jsp twice: the request fails and names both files."""
    root = _write(tmp_path / "fixtures", {"pages/a_jsp.txt": b"stored\n", "pages/a.jsp": b"real\n"})
    with pytest.raises(ValueError) as refused:
        _samples.family("pages", root)
    assert "a_jsp.txt" in str(refused.value) and "a.jsp" in str(refused.value)


@pytest.mark.parametrize("names", [
    ("a_jsp.txt", "a.jsp"),
    ("A_jsp.txt", "a_jsp.txt"),
    ("sub/x_jspf.txt", "SUB/x.jspf"),
], ids=["stored-beside-real", "differ-by-case", "folders-differ-by-case"])
def test_two_names_that_give_back_one_real_name_are_refused(names):
    """Names that would land on one file, on a file system that ignores case too, are refused with both named.

    Read on the names alone, since two names that differ only by case cannot both be written on every file system.
    """
    with pytest.raises(ValueError) as refused:
        _samples.given_back_names(names, "pages")
    for name in names:
        assert name in str(refused.value)


def test_names_that_do_not_meet_are_given_back_one_for_one():
    """Each stored name maps to its real name and every other name to itself."""
    names = ["index_jsp.txt", "WEB-INF/head_jspf.txt", "Main.java", "notes_py.txt"]
    assert _samples.given_back_names(names, "pages") == {
        "index_jsp.txt": "index.jsp", "WEB-INF/head_jspf.txt": "WEB-INF/head.jspf",
        "Main.java": "Main.java", "notes_py.txt": "notes_py.txt"}


def test_the_two_samples_that_are_not_python_are_given_back_as_py_and_no_other(tmp_path):
    """Only the two listed stored names come back as .py; any other <stem>_py.txt stays as it is stored."""
    root = _write(tmp_path / "fixtures", {
        "symbols/py_unparseable_py.txt": b"def (:\n",
        "symbols/other_py.txt": b"text\n",
        "dialects/supabase/calls_py.txt": b"x = (\n",
    })
    assert _listing(_samples.family("symbols", root)) == {"py_unparseable.py": b"def (:\n",
                                                          "other_py.txt": b"text\n"}
    assert _listing(_samples.family("dialects", root)) == {"supabase/calls.py": b"x = (\n"}


def test_every_family_at_once_is_the_whole_fixtures_folder_given_back(tmp_path):
    """The whole fixtures folder comes back under its own name with every family's samples under their real names."""
    root = _write(tmp_path / "fixtures", {
        "pages/a_jsp.txt": b"a\n",
        "symbols/py_unparseable_py.txt": b"def (:\n",
        "calibration.json": b"{}\n",
    })
    copy = _samples.every_family(root)
    assert copy.name == "fixtures"
    assert _listing(copy) == {"pages/a.jsp": b"a\n", "symbols/py_unparseable.py": b"def (:\n",
                              "calibration.json": b"{}\n"}


def test_a_family_that_is_not_there_is_refused(tmp_path):
    """Asking for a folder the fixtures do not hold fails at once rather than returning an empty copy."""
    root = _write(tmp_path / "fixtures", {"pages/a_jsp.txt": b"a\n"})
    with pytest.raises(FileNotFoundError):
        _samples.family("absent", root)
