"""The safe-merge command's counted sentences, read through `ambit merge` itself.

Two command-line helpers build a counted text for the merge command:
`_pinned_samples_evidence` writes the first step's evidence of the literal
lane into the merge report, and `_pinned_calls_line` prints one line per site
when a parameterized consolidation completes. Each is reached here through
`main(["merge", ...])` with a count of exactly one and a count of two, and the
whole sentence is asserted, so a text that reads "1 pinned samples" or
"1 pinned calls" fails by name.

HOW EACH COUNT IS REACHED. The literal lane pins one sample per input list,
so an inputs file of one list pins one sample and a file of two lists pins
two. The parameterized lane pins every site at each element count of
`parameterize._DUAL_ITER_N` and adds up the calls of every pin; a site body
that makes one call per run therefore pins two calls with the shipped two
element counts, and one call when the module pins at a single element count,
which is the only way the real characterization yields exactly one.
"""
import json

import pytest

from ambitgraph import parameterize as pz
from ambitgraph.cli import EXIT_ERROR, main
from test_merge import _cli_merge_fixture
from test_parameterized_e2e import _merge, _ratify
from test_parameterized_wall import param_cluster, param_repo, param_scan


@pytest.mark.parametrize("inputs, sentence", [
    ([[2.345]], "1 pinned sample · 2 copies agree on 1 sampled input · "
                "test_characterize_dup007.py"),
    ([[2.345], [0.1]], "2 pinned samples · 2 copies agree on 2 sampled inputs · "
                       "test_characterize_dup007.py"),
])
def test_the_literal_merge_report_counts_its_pinned_samples(tmp_path, capsys,
                                                            inputs, sentence):
    repo, scan, inputs_p = _cli_merge_fixture(tmp_path)
    inputs_p.write_text(json.dumps(inputs), encoding="utf-8")
    rc = main(["merge", "--scan", str(scan), "--cluster", "dup007",
               "--repo", str(repo), "--inputs", str(inputs_p),
               "--demo", "--execute"])
    out = capsys.readouterr().out
    assert rc == 0, out
    report = (scan / "merge-dup007" / "merge-report.html").read_text(
        encoding="utf-8")
    assert '<span class="ev">' + sentence + "</span>" in report, report


def _one_call_repo(tmp_path):
    """The parameterized fixture with each site's body cut to one stub call.

    @param tmp_path: the test's own folder (Path)
    @return: the working copy, whose sites each call only their entity class (Path)
    """
    repo = param_repo(tmp_path)
    for stem in ("switch", "climate"):
        site = repo / "pkg" / f"{stem}.py"
        site.write_text(site.read_text(encoding="utf-8").replace(
            "    async_register_items([entity])\n", ""),
            encoding="utf-8", newline="\n")
    return repo


@pytest.mark.parametrize("element_counts, noun", [
    ((2,), "1 pinned call"),
    ((2, 7), "2 pinned calls"),
])
def test_the_parameterized_merge_counts_each_sites_pinned_calls(
        tmp_path, capsys, monkeypatch, element_counts, noun):
    monkeypatch.setattr(pz, "_DUAL_ITER_N", element_counts)
    repo = _one_call_repo(tmp_path)
    cluster = param_cluster()
    scan = param_scan(tmp_path, cluster)
    assert _merge(scan, repo) == EXIT_ERROR
    sha = json.loads((scan / "parameterize-dup003" / "proposal.json")
                     .read_text(encoding="utf-8"))["proposal_sha256"]
    assert _ratify(scan, cluster, sha) == 0
    capsys.readouterr()

    rc = _merge(scan, repo)
    out = capsys.readouterr().out
    assert rc == 0, out
    lines = out.splitlines()
    for stem in ("switch", "climate"):
        sentence = (f"  pkg/{stem}.py::async_start_platform behaves as it did "
                    f"— {noun}, green before and after")
        assert sentence in lines, out
