"""The retired within-file disclosure field is gone from everything that carried it.

The retired field is two coverage keys about one limit: a MAP from each file's uid
to the within-file names that same scan listed no function row for, and a bare
TOTAL of those names, with the limit also disclosed in words inside the call-graph
blind sentence. All three stay out together, because a Python within-file name with
no symbol row is not reachable: the map, the total, and the sentence clause that
advertised them.

Four pins, deliberately four and not one. Three assert the retirement -- in the scan
artifact, in the client export, and in the shipped prose -- so each reds on its own
and names which carrier still holds the field. The fourth is the POSITIVE COMPANION,
and it is the reason this file cannot pass vacuously: every "not in" test here would
also be satisfied by an empty artifact, a failed scan, or a carrier that stripped the
coverage block wholesale. The companion asserts that what STAYS is still there, so
removing too much reds exactly as loudly as removing too little.
"""
import json
import shutil

import pytest

from ambitgraph import codelib
from ambitgraph.config import ScanConfig
from ambitgraph.pipeline import advance

import _samples  # tests/_samples.py

#: the golden repository of the codelib family, its page samples under their page names
GOLDEN = _samples.family("codelib") / "golden"

#: The one key literal this file matches on, as a STEM rather than a pair of full
#: names. The retired total's key is this stem plus "_total", so a single substring
#: test finds both names -- and would also find a third spelling of the same field,
#: which two exact-equality tests would miss.
RETIRED_KEY_STEM = "within_file_names_without_symbol_row"

#: A distinctive fragment of the RETIRED limit's disclosure phrase, and one of the
#: limit that STAYS beside it. Fragments, not whole sentences: the sentence holding
#: them is rewritten by other work, and a whole-sentence literal would then red on
#: that work rather than on this field.
RETIRED_PHRASE_FRAGMENT = "no row to hang it on"
STAYING_PHRASE_FRAGMENT = "decides four of the refusals"

#: Edges-coverage keys that stay. Their presence is what makes the absence pins
#: meaningful: it proves the block this file reads was really built and really
#: populated, rather than absent for some unrelated reason.
STAYING_COVERAGE_KEYS = (
    "ambiguous_names",
    "imports_total",
    "parse_errors",
    "unvalidated_names",
)


def _golden_scan_config():
    """Builds the scan config the golden fixture tree is read under.

    Mirrors the families and routes the export tests use for the same tree, so the
    artifact these pins read is the artifact those tests already pin. Written out
    here rather than imported from another test module: a private helper in a
    sibling test file is that file's own, and reaching into it couples two suites
    that only happen to share a fixture.
    """
    cfg = ScanConfig()
    cfg.families = [
        {"name": "sql", "label": "SQL", "match": ["*.sql"]},
        {"name": "js", "label": "JS", "match": ["*.js"]},
        {"name": "helper", "label": "Helper", "match": ["shared/**"]},
        {"name": "page", "label": "Pages", "match": ["**"]},
    ]
    cfg.routes = [{"match": "shared/**", "url": None},
                  {"match": "*.jsp", "url": "/{path}"}]
    return cfg


@pytest.fixture(scope="module")
def scan_dir(tmp_path_factory):
    """Runs one scan of the golden fixture tree and hands back its output directory.

    Copies the fixture tree to a scratch root, advances it once -- which stops at
    "awaiting extract", by which point the deterministic artifacts including
    results/edges.json have been written -- and returns the output directory. Module
    scoped because all four pins read the same scan and a scan is the slow part.
    """
    root = tmp_path_factory.mktemp("retired") / "repo"
    shutil.copytree(GOLDEN, root)
    out = root.parent / "repo_scan"
    advance(root, _golden_scan_config(), out)
    return out


@pytest.fixture(scope="module")
def edges_coverage(scan_dir):
    """The coverage block of the scan's own edges artifact, before any export."""
    edges = json.loads(
        (scan_dir / "results" / "edges.json").read_text(encoding="utf-8"))
    return edges["coverage"]


@pytest.fixture(scope="module")
def exported_edges_coverage(scan_dir):
    """The coverage block as the client export publishes it.

    Read separately from the scan artifact because the two are not the same set: the
    export omits some scan keys deliberately, so a field can be gone from one and
    still live in the other.
    """
    payload = codelib.build_codelib_export(scan_dir)
    return payload["_ambit"]["coverage"]["edges"]


def test_the_retired_field_is_absent_from_the_scan_artifact(edges_coverage):
    """No key of the scan's own edges coverage block carries the retired stem.

    Tested as a substring over every key rather than as two exact absences, so the
    map, the total, and any other spelling of the same field all fail here.
    """
    # every coverage key still carrying the retired stem, named in the failure so a
    # reader sees WHICH carrier held it rather than only that one did
    still_present = [key for key in edges_coverage if RETIRED_KEY_STEM in key]
    assert not still_present, (
        f"scan artifact still publishes the retired field: {still_present}")


def test_the_retired_field_is_absent_from_the_client_export(
        exported_edges_coverage):
    """No key of the exported edges coverage block carries the retired stem.

    Separate from the scan-artifact pin above because the export filters the scan:
    the export holds the map back and would publish the total, so only this pin can
    see the total gone from the export.
    """
    still_exported = [key for key in exported_edges_coverage
                      if RETIRED_KEY_STEM in key]
    assert not still_exported, (
        f"export still publishes the retired field: {still_exported}")


def test_the_retired_limit_is_no_longer_advertised_in_prose(edges_coverage):
    """No blind sentence still describes the limit in words.

    The keys and the sentence are two carriers of one claim, and prose outlives a
    key: a scan that dropped both keys while still telling a reader it discloses
    this limit would be advertising something it no longer publishes. Searched
    across every blind sentence rather than at a fixed index, because the sentences
    are reordered and rewritten by other work.
    """
    advertising = [sentence for sentence in edges_coverage["blind"]
                   if RETIRED_PHRASE_FRAGMENT in sentence]
    assert not advertising, (
        "a blind sentence still discloses the retired limit: "
        f"{len(advertising)} sentence(s)")


def test_the_fields_and_the_limit_that_stay_are_still_present(
        edges_coverage, exported_edges_coverage):
    """Everything this retirement must NOT touch is still in place.

    This is the pin that stops the three above from passing on an empty or broken
    artifact. It asserts, in order: the staying coverage keys are in the scan block
    and in the export; there is at least one blind sentence; and the limit that
    stays is still disclosed in prose. A carrier that removed the whole coverage
    block, or every blind sentence, reds here.
    """
    # missing on either side, listed rather than asserted one key at a time so one
    # run names every absence instead of stopping at the first
    missing_from_scan = [k for k in STAYING_COVERAGE_KEYS
                         if k not in edges_coverage]
    missing_from_export = [k for k in STAYING_COVERAGE_KEYS
                           if k not in exported_edges_coverage]
    assert not missing_from_scan, f"scan lost keys it keeps: {missing_from_scan}"
    assert not missing_from_export, (
        f"export lost keys it keeps: {missing_from_export}")

    assert edges_coverage["blind"], "the blind sentences are gone entirely"
    kept = [s for s in edges_coverage["blind"] if STAYING_PHRASE_FRAGMENT in s]
    assert kept, "the limit that stays is no longer disclosed in prose"
