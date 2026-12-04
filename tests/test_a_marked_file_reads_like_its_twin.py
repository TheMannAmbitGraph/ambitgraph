"""A file that opens with a UTF-8 byte-order mark reads exactly like its unmarked twin.

A byte-order mark is three bytes, EF BB BF, that some editors write in front of
a file's first line. The scan decodes each file once and every language tier
reads that one text, so the mark has to be gone from it: a tier that meets the
invisible character U+FEFF in front of line 1 misses the declaration written
there, or keeps the character inside the row it publishes. Every check below
runs the product's own read over repositories written as bytes -- the
inventory's decode, the whole scan, the text capture and the merge gate -- and
compares each marked file with a twin whose bytes are the same after the mark.
The scan still records that a file was marked: its decode reads "utf-8-bom".
"""
import json

import pytest

from ambitgraph import langs
from ambitgraph.config import ScanConfig
from ambitgraph.inventory import read_inventory
from ambitgraph.merge import stale_members
from ambitgraph.pipeline import advance
from ambitgraph.symbols import FileCache
from ambitgraph.text_capture import build_capture

#: The three bytes a UTF-8 byte-order mark is written as: EF BB BF.
MARK = chr(0xFEFF).encode("utf-8")

#: One twin per language tier: the tier's tag -> the file a repository holds for
#: it and that file's text, which declares something on its first line.
TWINS = {
    "py": ("f.py", "def f():\n    pass\n"),
    "java": ("A.java", "public class A { void m() { } }\n"),
    "rb": ("f.rb", "def f\nend\n"),
    "sh": ("f.sh", "f() {\n  :\n}\n"),
    "sql": ("t.sql", "CREATE TABLE t (id INT);\n"),
    "c": ("f.c", "int f(void) { return 0; }\n"),
    "cpp": ("f.cpp", "int f() { return 0; }\n"),
    "go": ("p.go", "package p\n\nfunc F() { }\n"),
    "js": ("f.js", "function f() { }\n"),
    "jsp": ("f.jsp", "<%! int f() { return 0; } %>\n"),
    "swift": ("A.swift", "class A { }\n"),
    "rs": ("f.rs", "fn f() { }\n"),
}


def _write(root, files):
    """Write each file's bytes into a new repository folder.

    @param root: the repository folder to create (Path)
    @param files: repository-relative path -> the file's bytes (dict)
    @return: the repository folder (Path)
    """
    for rel, data in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return root


def _scan(repo, out):
    """Run the scan over one repository and return the symbols artifact it publishes.

    @param repo: the repository to scan (Path)
    @param out: the run folder the scan writes into (Path)
    @return: the parsed results/symbols.json (dict)
    """
    advance(repo, ScanConfig(), out)
    return json.loads((out / "results" / "symbols.json").read_text(encoding="utf-8"))


def _file_row(artifact, rel):
    """Return the row a symbols artifact publishes for one file.

    @param artifact: a scan's symbols artifact (dict)
    @param rel: the file's repository-relative path (str)
    @return: that file's row, its declarations under "symbols" (dict)
    @raises KeyError: when the scan published no row for the file
    """
    return {row["uid"]: row for row in artifact["files"]}[rel]


def _declared(artifact, rel):
    """Return what a file declares in a scan: each row's name, kind and line.

    @param artifact: a scan's symbols artifact (dict)
    @param rel: the file's repository-relative path (str)
    @return: one (name, kind, line) per row, in the published order (list of tuple)
    """
    return [(row["name"], row["kind"], row["line"])
            for row in _file_row(artifact, rel)["symbols"]]


@pytest.fixture(scope="module")
def twins(tmp_path_factory):
    """The marked repository and its twin, each written and scanned once.

    @param tmp_path_factory: pytest's maker of temporary folders (TempPathFactory)
    @return: "marked" and "twin" -> {"repo": the repository, "symbols": its artifact} (dict)
    """
    sides = {}
    for side, prefix in (("marked", MARK), ("twin", b"")):
        root = tmp_path_factory.mktemp(side)
        # every twin's text as UTF-8 bytes, behind the mark on the marked side
        files = {rel: prefix + text.encode("utf-8") for rel, text in TWINS.values()}
        repo = _write(root / "repo", files)
        sides[side] = {"repo": repo, "symbols": _scan(repo, root / "scan")}
    return sides


def test_every_language_tier_has_a_twin_the_scan_admits_and_routes_to_it():
    """A tier that gains an extractor without a twin here fails this check, so
    every tier the scan reads is covered by the comparisons below."""
    specs = {spec.tag: spec for spec in langs.LANGS}
    assert set(TWINS) == set(specs)
    admitted = set(ScanConfig().include_ext)
    for tag, (rel, _text) in TWINS.items():
        suffix = rel[rel.rfind("."):]   # the file's extension, its dot included
        assert suffix in specs[tag].naming_exts and suffix in admitted, (tag, rel)


@pytest.mark.parametrize("tag", sorted(TWINS))
def test_a_marked_file_declares_what_its_twin_declares(twins, tag):
    """Each declaration a tier finds -- its name, kind and line -- is found
    whether or not the file opens with a mark."""
    rel = TWINS[tag][0]
    twin = _declared(twins["twin"]["symbols"], rel)
    assert twin, "the twin declares nothing, so the comparison would prove nothing"
    assert _declared(twins["marked"]["symbols"], rel) == twin


@pytest.mark.parametrize("tag", sorted(TWINS))
def test_a_marked_file_is_published_exactly_as_its_twin_is(twins, tag):
    """Every field of the file's published row is its twin's: the hash, the size,
    the line count and every declaration's fields, its signature included."""
    rel = TWINS[tag][0]
    assert (_file_row(twins["marked"]["symbols"], rel)
            == _file_row(twins["twin"]["symbols"], rel))


def test_marked_files_add_nothing_to_what_the_scan_reports_it_held_or_refused(twins):
    """The coverage a scan publishes -- held counts, fallbacks, refusals -- is
    the twins' own when every file opens with a mark."""
    def coverage(side):
        """Return one side's coverage without the digest of its inventory file.

        @param side: "marked" or "twin" (str)
        @return: the coverage, every key but "inventory_sha256" (dict)
        """
        # the inventory digest joins one run's files; it is a key, not a count
        return {key: value
                for key, value in twins[side]["symbols"]["coverage"].items()
                if key != "inventory_sha256"}
    assert coverage("marked") == coverage("twin")


def test_the_scan_reads_a_marked_file_as_its_twins_text_and_records_the_mark(twins):
    """The inventory's one read hands every tier the twin's text, and its decode
    still says the file was marked."""
    _inventory, texts, _documents = read_inventory(twins["marked"]["repo"], ScanConfig())
    assert texts == {rel: (text, "utf-8-bom") for rel, text in TWINS.values()}


def test_a_file_cache_built_outside_a_scan_reads_a_marked_file_as_its_twins_text(twins):
    """A FileCache that reads the files itself, with no scan's texts to start
    from, reads the same text the scan reads."""
    cache = FileCache(twins["marked"]["repo"])
    assert {rel: cache.raw(rel) for rel, _text in TWINS.values()} == dict(TWINS.values())


def test_a_marked_file_that_is_not_utf8_reads_as_its_unmarked_twin_does(tmp_path):
    """A file that opens with a mark but is not valid UTF-8 loses only the mark:
    the scan reads the same replacement-character text from it as from its twin."""
    # 0xE9 opens a three-byte sequence that never completes, so the file is not UTF-8
    body = b"def f():\n    return '" + bytes([0xE9]) + b"'\n"
    marked = _write(tmp_path / "marked", {"f.py": MARK + body})
    twin = _write(tmp_path / "twin", {"f.py": body})
    _inventory, marked_texts, _documents = read_inventory(marked, ScanConfig())
    _inventory, twin_texts, _documents = read_inventory(twin, ScanConfig())
    assert marked_texts == twin_texts


def test_the_capture_of_a_marked_file_loses_no_character_of_its_text(twins):
    """The capture's excerpt and leading words for a marked file are its twin's:
    the mark is removed once, by the read, and no later step removes another
    character from the front of the text."""
    def captured(side):
        """Return one side's capture records without their hash and decode.

        @param side: "marked" or "twin" (str)
        @return: path -> the record's other fields (dict)
        """
        inventory, texts, _documents = read_inventory(twins[side]["repo"], ScanConfig())
        captures = build_capture(inventory["manifest"], texts, {})["captures"]
        # the hash is compared with the published row above; the decode differs by design
        return {rel: {key: value for key, value in record.items()
                      if key not in ("sha1", "decode")}
                for rel, record in captures.items()}
    assert captured("marked") == captured("twin")


@pytest.fixture(scope="module")
def scanned_then_edited(tmp_path_factory):
    """A scanned repository holding a marked file, a file that is not UTF-8, and
    a marked file edited after the scan.

    @param tmp_path_factory: pytest's maker of temporary folders (TempPathFactory)
    @return: the repository and the run folder its scan wrote (tuple)
    """
    root = tmp_path_factory.mktemp("merge")
    repo = _write(root / "repo", {
        "kept.py": MARK + b"def kept():\n    pass\n",
        # 0xE9 opens a three-byte sequence that never completes, so the file is not UTF-8
        "latin.py": b"x = '" + bytes([0xE9]) + b"'\n",
        "edited.py": MARK + b"def edited():\n    pass\n",
    })
    out = root / "scan"
    advance(repo, ScanConfig(), out)
    (repo / "edited.py").write_bytes(MARK + b"def edited():\n    return 1\n")
    return repo, out


def _stale(scanned, rel):
    """Return the files the merge gate calls stale for a cluster of one member.

    @param scanned: the repository and the run folder its scan wrote (tuple)
    @param rel: the member's repository-relative path (str)
    @return: the stale files' paths (list of str)
    """
    repo, out = scanned
    stale = stale_members({"members": [{"file": rel}]}, repo, out)
    assert stale is not None, "the scan wrote no inventory, so nothing was checked"
    return [entry["file"] for entry in stale]


def test_a_marked_file_unchanged_since_the_scan_is_not_stale(scanned_then_edited):
    """The merge gate hashes a marked file the way the scan recorded it."""
    assert _stale(scanned_then_edited, "kept.py") == []


def test_a_marked_file_edited_since_the_scan_is_stale(scanned_then_edited):
    """An edit after the scan still reads as stale when the file opens with a mark."""
    assert _stale(scanned_then_edited, "edited.py") == ["edited.py"]


def test_a_file_that_is_not_utf8_and_unchanged_since_the_scan_is_not_stale(
        scanned_then_edited):
    """A file the scan decoded with replacement characters is hashed the same way
    by the merge gate, so leaving it untouched never makes it stale."""
    assert _stale(scanned_then_edited, "latin.py") == []
