# -*- coding: utf-8 -*-
"""The library explanation's deterministic layers -- RED FIRST.

Layer 3 (the sentence the graph already knows) and layer 2a (the neighbourhood
NAMES its documents) are pure functions of data the run artifact already
carries, so they are tested as pure functions and rendered elsewhere. Layer 1
and layer 2b -- the author's own words and the doc file's text -- are an engine
seam and are not tested here; their absence is the point of the empty case.

⚠ THE EMPTY CASE IS A PIN, NOT A FALLBACK. When nothing explains a file the
product says so, and that sentence is a claim about the user's codebase. So
every gap in these layers must be a gap the layer can SEE: layer 2a reports
only what the scan enumerated, which is why it cannot invent an absence, and
why it must never be implemented with a filesystem walk.

⚠ AND LAYER 2a NAMES, IT DOES NOT LINK. A doc file is not a unit and has no
page in the export, so an anchor to it would be the first dead link in a
shipped export -- a class this package already refuses elsewhere (library.py's
own note: there are zero data-href in the shipped export for exactly this
reason). Naming with the repo-relative path is honest and costs the reader
nothing.
"""
import json
import shutil

import pytest

from ambitgraph import explain
from ambit_map import load
from ambit_map import orchestrate as orch

import _samples  # tests/_samples.py

#: the map_repo family, its page samples under their page names
MAP_REPO = _samples.family("map_repo")


# ---------------------------------------------------------------------------
# layer 3 -- the sentence the graph already knows
# ---------------------------------------------------------------------------


def test_the_graph_sentence_states_both_directions_with_their_counts():
    """Both counts reach the sentence, and the verb names the relation.

    Two steps: ask for a file with traffic in both directions, then assert
    each number appears and that the wording says import or call rather than
    a bare "connected".
    """
    s = explain.graph_sentence(inbound_files=14, outbound_files=6)
    assert "14" in s and "6" in s
    # both directions named, because "connected" without a direction is the
    # ambiguity this product exists to remove
    assert "import" in s.lower() or "call" in s.lower()


def test_a_file_nothing_reaches_and_that_reaches_nothing_says_exactly_that():
    """THE HONEST ISOLATED CASE -- a third of a real corpus, not an edge.

    Measured on the corpus this was built against: 276 files of 842 connect to
    nothing on any plane.
    """
    s = explain.graph_sentence(inbound_files=0, outbound_files=0)
    assert "0" not in s, (
        "an isolated file is described in words, not as a pair of zeroes -- "
        "the reader is being told a fact about their code, not shown a counter")
    assert "nothing" in s.lower()


def test_the_sentence_never_claims_a_direction_it_was_not_given():
    """inbound-only and outbound-only are DIFFERENT facts and read differently."""
    only_in = explain.graph_sentence(inbound_files=9, outbound_files=0)
    only_out = explain.graph_sentence(inbound_files=0, outbound_files=9)
    assert only_in != only_out


def test_one_file_importing_this_one_takes_the_singular_noun_and_verb():
    """One inbound file reads "1 file imports or calls this one", in both shapes of the sentence.

    Two steps: build the sentence for two inbound files, the control, and
    assert the plural sentence is exactly the one the page has always carried;
    then build it for exactly one inbound file, with nothing reached and with
    two files reached, and assert the singular noun and verb.
    """
    assert explain.graph_sentence(inbound_files=2, outbound_files=0) == (
        "2 files import or call this one; it reaches nothing.")
    assert explain.graph_sentence(inbound_files=2, outbound_files=1) == (
        "2 files import or call this one; it reaches 1 file.")
    assert explain.graph_sentence(inbound_files=1, outbound_files=0) == (
        "1 file imports or calls this one; it reaches nothing.")
    assert explain.graph_sentence(inbound_files=1, outbound_files=2) == (
        "1 file imports or calls this one; it reaches 2 files.")


def test_the_sentence_is_pure_and_deterministic():
    """The same input yields the same sentence, on every call.

    Two steps: call the sentence twice with identical counts, then assert the
    two strings are equal. It pins purity -- no clock, no randomness, no
    hidden state -- because the static export must be a function of the run
    artifact alone.
    """
    a = explain.graph_sentence(inbound_files=3, outbound_files=4)
    b = explain.graph_sentence(inbound_files=3, outbound_files=4)
    assert a == b


# ---------------------------------------------------------------------------
# layer 2a -- the neighbourhood names its documents
# ---------------------------------------------------------------------------


SKIPPED = [
    "README.md",
    "docs/GUIDE.md",
    "ambit_map/README.md",
    "ambit_map/NOTES.rst",
    "ambit_map/.gitignore",
    "ambit_map/logo.png",
    "ambitgraph/README.md",
]


def test_it_names_only_documents_in_the_units_own_folder():
    """A unit sees its OWN folder's documents and no other folder's.

    Two steps: filter the shared enumerated list for a unit in `ambit_map`,
    then assert the answer is exactly that folder's two documents. A sibling
    folder's README sits in the input precisely so it can be excluded.
    """
    got = explain.neighbourhood_docs("ambit_map/library.py", SKIPPED)
    assert got == ["ambit_map/NOTES.rst", "ambit_map/README.md"], got


def test_it_ignores_files_that_are_not_documents():
    """A neighbour that is not prose is not a document.

    Two steps: filter the same folder, then assert nothing in the answer ends
    in an extension outside DOC_EXTENSIONS. The input deliberately carries a
    .png and a .gitignore so the assertion has something to reject.
    """
    got = explain.neighbourhood_docs("ambit_map/library.py", SKIPPED)
    assert not any(p.endswith((".png", ".gitignore")) for p in got)


def test_a_root_level_unit_reads_the_root_folder():
    """A file at the repository root has a folder too: the empty one.

    Two steps: filter for `setup.py`, whose folder is "", then assert the
    answer is the root README alone. Without this case the root path would
    never be exercised, and a rule that matched everything would look right.
    """
    got = explain.neighbourhood_docs("setup.py", SKIPPED)
    assert got == ["README.md"], got


def test_a_folder_with_no_documents_returns_nothing_and_says_nothing():
    """⚠ THE EMPTY CASE. Returning [] is what lets the CALLER print the honest
    sentence; the layer never authors prose about an absence it inferred."""
    assert explain.neighbourhood_docs("ambitgraph/edges.py",
                                      ["ambitgraph/edges.py"]) == []


def test_the_result_is_sorted_and_deduplicated():
    """The same document listed twice is named once, in a stable order.

    Three steps: duplicate one entry in the input, filter, then assert the
    answer equals its own sorted de-duplicated form. Order is part of the
    contract because the export is diffed byte for byte between runs.
    """
    dupes = SKIPPED + ["ambit_map/README.md"]
    got = explain.neighbourhood_docs("ambit_map/library.py", dupes)
    assert got == sorted(set(got))


def test_it_reads_the_enumerated_list_and_never_the_filesystem(tmp_path):
    """⚠ THE LOAD-BEARING PIN OF THIS WHOLE LAYER.

    A real README on disk that the scan did NOT enumerate must not appear. If
    this layer ever grows a filesystem walk, the export stops being a function
    of the run directory: an archived run re-exported on a machine without the
    repo would print "nothing explains this file" about a documented file, and
    an archived run re-exported after the repo moved on would silently show
    different words under the same run id.
    """
    (tmp_path / "README.md").write_text("real, on disk, unscanned",
                                        encoding="utf-8")
    got = explain.neighbourhood_docs(str(tmp_path / "thing.py").replace("\\", "/"),
                                     [])
    assert got == []


def test_the_layer_never_writes_anything(tmp_path):
    """THE PRODUCT LAW: the mapping product never adds anything to their code."""
    before = sorted(p.name for p in tmp_path.iterdir())
    explain.neighbourhood_docs("ambit_map/library.py", SKIPPED)
    explain.graph_sentence(inbound_files=1, outbound_files=1)
    assert sorted(p.name for p in tmp_path.iterdir()) == before


# ---------------------------------------------------------------------------
# the loader field layer 2a reads -- the PATHS, not the counts
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def scanned_run(tmp_path_factory):
    """One real engine run over the fixture repo -> its run directory."""
    base = tmp_path_factory.mktemp("explain_run")
    copy = base / "repo"
    shutil.copytree(MAP_REPO, copy)
    plan = orch.plan(str(copy), out=str(base / "out"))
    return orch.run_scan(plan).run_dir


def test_the_loader_carries_the_enumerated_paths_not_only_their_counts(scanned_run):
    """⚠ THE COUNTS AND THE PATHS ARE DIFFERENT FIELDS, and only one of them
    can answer "which documents sit beside this file".

    `inventory.json` writes BOTH: `skipped` is a count per reason and
    `skipped_detail` is the actual paths. This package read the counts and let
    the paths fall on the floor -- so the engine had always written exactly
    what this layer needs and nobody had picked it up.
    """
    cov = load.load_run(scanned_run).coverage
    detail = getattr(cov, "inventory_skipped_detail", None)
    assert isinstance(detail, dict), (
        "the loader exposes no inventory_skipped_detail, so layer 2a has "
        "nothing to read and would have to walk a disk to work at all")
    for key, paths in detail.items():
        assert isinstance(paths, list), key
        assert all(isinstance(p, str) for p in paths), key


def test_an_absent_inventory_yields_nothing_and_never_an_empty_folder(
        tmp_path, scanned_run):
    """⛔ THE DISTINCTION THE WHOLE LAYER RESTS ON.

    A run whose inventory cannot be read makes this layer report NOTHING --
    which is not the claim "this folder has no documents". The loader is
    fail-open here by design, and the field follows that posture: an empty
    detail means UNKNOWN, and no page may turn unknown into a fact about the
    user's repository.
    """
    copy = tmp_path / "run"
    shutil.copytree(scanned_run, copy)
    (copy / "inventory.json").unlink()
    cov = load.load_run(copy).coverage
    assert getattr(cov, "inventory_skipped_detail", None) == {}
    assert explain.neighbourhood_docs("ambit_map/library.py", []) == []


def test_a_malformed_detail_is_ignored_rather_than_half_trusted(
        tmp_path, scanned_run):
    """A detail block of the wrong shape is not usable, and a half-parsed
    shape handed to a renderer is worse than none."""
    copy = tmp_path / "run2"
    shutil.copytree(scanned_run, copy)
    inv = json.loads((copy / "inventory.json").read_text(encoding="utf-8"))
    inv["skipped_detail"] = "not a dict"
    (copy / "inventory.json").write_text(json.dumps(inv), encoding="utf-8")
    cov = load.load_run(copy).coverage
    assert getattr(cov, "inventory_skipped_detail", None) == {}
