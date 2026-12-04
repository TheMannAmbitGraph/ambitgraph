"""Pins for the unvalidated member `file` field on `ambit merge`.

`ambit merge --scan <out> --cluster <id> --repo <working copy>` selects a
cluster from `<out>/results/duplication.json` and, for every member, joins
that member's `file` field straight onto the working copy with no check
that the join stays inside it (cli.py's own chain: `stale_members` at
`_cmd_merge` -> merge.py, then whichever of `plan_merge` (merge.py),
`plan_merge_jsp` (merge_jsp.py) or `_resolve_members`
(parameterize.py) the lane picks, then `record_outputs`
(merge.py, which also EXECUTES the extracted code) and finally the
write in `apply_merge` (merge.py), `apply_merge_jsp`
(merge_jsp.py) or `apply_parameterized_merge`). A member `file` that
reads `../outside_target.py`, an absolute path, or a symlink whose target
leaves the repo therefore makes the merge open, execute and overwrite
whatever that path actually points at -- on disk, outside the working
copy the operator named on the command line.

The guard under test: right after the cluster is selected and before any
member path is opened, every member's `file` (and the anchor's file part)
resolves, with symlinks followed, to somewhere under the resolved `--repo`
root; otherwise the command prints "refused: ..." naming the offending
path and returns `cli.EXIT_ERROR`, having opened or written nothing.

What goes red without the guard: every hostile pin below plants a
cluster with one legitimate member (`pkg/a.py::round2`) and one hostile
member carrying the same `round2` logic under a path that escapes the
repo. That is exactly the shape
`tests/test_merge.py::test_cli_merge_accepts_a_relative_repo_path`
proves the literal merge lane carries end to end with `--demo --execute`,
so with no guard the hostile member rides the SAME path all the way
through: `plan_merge` reads it, `record_outputs` EXECUTES its extracted
`r2` function, and `apply_merge` WRITES a consolidation stub over it --
the command prints "safe merge complete" and returns 0. Each hostile pin
then records `("returned", 0)`, so its own first assertion
(`outcome == ("returned", cli.EXIT_ERROR)`) fails with `0 != 2` -- never a
raised exception, never a vacuous pass. The symlink pin instead SKIPS,
with the operating system's own refusal reason, on a machine where an
unprivileged `os.symlink` cannot be created at all (observed: unprivileged
Windows). The positive companion (both members legitimate, inside the
repo) returns `("returned", 0)` with the guard and without it -- it is
not expected to go red.
"""
import json
import os

import pytest

from ambitgraph import cli


# ── the legitimate member's body, reused verbatim from tests/test_merge.py's
# own HELPER_A, so the cluster below is byte-identical (after name-blanking)
# to the one that fixture already proves the literal lane merges end to end
HELPER_A = '''"""Module a."""

def round2(value):
    """Round to cents."""
    return round(value, 2)


def other(x):
    return x
'''

# the hostile member's body: the SAME logic as tests/test_merge.py's own
# HELPER_B (so the identity gate accepts it as one unit with pkg/a.py), its
# module docstring swapped for a marker a pin can look for in the bytes a
# refused run must leave untouched -- same line count as HELPER_B, so the
# cluster's "line": 5 anchor still points at "def r2(value):"
HOSTILE_BODY = '''"""OUTSIDE_TARGET_MARKER -- ambit merge must never open or write this file."""
import math


def r2(value):
    """Round to cents."""
    return round(value, 2)
'''


def _legitimate_repo(tmp_path):
    """Builds a repo holding only the one legitimate member (pkg/a.py,
    defining round2) and the --inputs file the literal merge lane reads
    to skip its LLM input-proposal step. Every pin adds its own second,
    hostile member on top of this same repo."""
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text(HELPER_A, encoding="utf-8")
    inputs_file = tmp_path / "inputs.json"
    inputs_file.write_text(json.dumps([[2.345], [0.1]]), encoding="utf-8")
    return repo, inputs_file


def _two_member_cluster(second_file, cluster_id):
    """A two-member duplicate cluster naming the legitimate pkg/a.py
    (round2) alongside a second member whose `file` field is the path
    under test -- a hostile, repo-escaping path in the pins below, or
    another legitimate repo-relative path in the positive companion.
    Mirrors tests/test_merge.py's own CLUSTER fixture -- only the second
    member's `file` changes between callers."""
    return {"id": cluster_id, "size": 2, "medoid": "pkg/a.py::round2",
            "mean_similarity": 1.0, "mean_drift": 0.0,
            "members": [
                {"anchor": "pkg/a.py::round2", "file": "pkg/a.py",
                 "line": 3, "drift": 0.0},
                {"anchor": f"{second_file}::r2", "file": second_file,
                 "line": 5, "drift": 0.0}]}


def _write_duplication_results(scan, cluster):
    """Writes <scan>/results/duplication.json naming exactly one
    cluster, the shape _cmd_merge reads."""
    (scan / "results").mkdir(parents=True)
    (scan / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [cluster]}), encoding="utf-8")


def _snapshot_tree(*roots):
    """Walks every given directory and records each regular file's full
    path and exact bytes, so a later call can prove nothing on disk
    changed under any of them."""
    snapshot = {}
    for root in roots:
        # a directory that was never created contributes no files at all
        if not root.exists():
            continue
        for found in sorted(root.rglob("*")):
            # only regular files carry content worth comparing
            if found.is_file():
                snapshot[found] = found.read_bytes()
    return snapshot


def _cli_outcome(argv):
    """Run the cli on `argv` and say how it ended, letting no exception
    escape: ("exit", code) for a SystemExit, ("returned", code) for a
    normal return, ("raised", the exception's type name) for anything
    else. A pin asserts the outcome, so whatever a tree without the guard
    does -- proceed, crash on a path it cannot open, return an error of
    its own -- fails the pin's own assertion and names what happened,
    instead of erroring the test."""
    try:
        return ("returned", cli.main(argv))
    except SystemExit as stop:
        return ("exit", stop.code)
    except Exception as crash:  # a tree without the guard may fail anywhere
        return ("raised", type(crash).__name__)


# ── pin 1: a member file that climbs out of the repo with ".." ─────────────

def test_a_member_path_that_climbs_out_of_the_repo_is_refused_before_anything_is_opened_or_run(
        tmp_path, capsys):
    """Aimed at the whole open/execute/write chain the hostile member
    reaches once nothing resolves it against the repo: a member `file` of
    "../outside_target.py" (one level above `repo`, inside `tmp_path`)
    must be refused before that file is opened, executed or written."""
    repo, inputs_file = _legitimate_repo(tmp_path)
    # one level above `repo` is `tmp_path` itself -- outside the working
    # copy, but still inside the test's own disposable directory
    hostile_file = "../outside_target.py"
    outside_path = tmp_path / "outside_target.py"
    outside_path.write_text(HOSTILE_BODY, encoding="utf-8")
    planted_bytes = outside_path.read_bytes()
    planted_mtime = outside_path.stat().st_mtime_ns
    scan = tmp_path / "scan"
    _write_duplication_results(
        scan, _two_member_cluster(hostile_file, "dup501"))
    before = _snapshot_tree(tmp_path)
    outcome = _cli_outcome(["merge", "--scan", str(scan), "--cluster",
                            "dup501", "--repo", str(repo), "--inputs",
                            str(inputs_file), "--demo", "--execute"])
    # the guard's own refusal, a plain return value, never a SystemExit
    assert outcome == ("returned", cli.EXIT_ERROR)
    out = capsys.readouterr().out
    assert "refused" in out
    assert hostile_file in out
    after = _snapshot_tree(tmp_path)
    # no shared module, no edited pkg/a.py, no write through the traversal
    assert after == before
    assert outside_path.read_bytes() == planted_bytes
    assert outside_path.stat().st_mtime_ns == planted_mtime


# ── pin 2: an absolute member file ──────────────────────────────────────────

def test_an_absolute_member_path_is_refused_before_anything_is_opened_or_run(
        tmp_path, capsys):
    """Aimed at the same chain as pin 1, through the OTHER way a member
    `file` escapes the repo: `repo / file` with an absolute `file`
    discards `repo` entirely (pathlib's own join rule), so an absolute
    member path must be refused just as a relative traversal is."""
    repo, inputs_file = _legitimate_repo(tmp_path)
    outside_path = tmp_path / "abs_target.py"
    outside_path.write_text(HOSTILE_BODY, encoding="utf-8")
    planted_bytes = outside_path.read_bytes()
    planted_mtime = outside_path.stat().st_mtime_ns
    hostile_file = str(outside_path)
    scan = tmp_path / "scan"
    _write_duplication_results(
        scan, _two_member_cluster(hostile_file, "dup502"))
    before = _snapshot_tree(tmp_path)
    outcome = _cli_outcome(["merge", "--scan", str(scan), "--cluster",
                            "dup502", "--repo", str(repo), "--inputs",
                            str(inputs_file), "--demo", "--execute"])
    assert outcome == ("returned", cli.EXIT_ERROR)
    out = capsys.readouterr().out
    assert "refused" in out
    assert hostile_file in out
    after = _snapshot_tree(tmp_path)
    assert after == before
    assert outside_path.read_bytes() == planted_bytes
    assert outside_path.stat().st_mtime_ns == planted_mtime


# ── pin 3: a member file that is a symlink leaving the repo ────────────────

def test_a_symlinked_member_whose_target_leaves_the_repo_is_refused_before_anything_is_written(
        tmp_path, capsys):
    """Aimed at the one escape a plain string check (no "..", no leading
    drive/slash) cannot catch: a member `file` that is lexically INSIDE
    the repo but is a symlink whose target resolves outside it. The guard
    must resolve symlinks (Path.resolve()) before trusting the join."""
    repo, inputs_file = _legitimate_repo(tmp_path)
    link_target = tmp_path / "link_target.py"
    link_target.write_text(HOSTILE_BODY, encoding="utf-8")
    planted_bytes = link_target.read_bytes()
    planted_mtime = link_target.stat().st_mtime_ns
    link_path = repo / "pkg" / "link.py"
    try:
        os.symlink(str(link_target), str(link_path))
    except OSError as refusal:
        # never a fake pass: the OS's own refusal is the only legitimate
        # reason this pin does not run (observed on unprivileged Windows)
        pytest.skip(str(refusal))
    hostile_file = "pkg/link.py"
    scan = tmp_path / "scan"
    _write_duplication_results(
        scan, _two_member_cluster(hostile_file, "dup503"))
    before = _snapshot_tree(tmp_path)
    outcome = _cli_outcome(["merge", "--scan", str(scan), "--cluster",
                            "dup503", "--repo", str(repo), "--inputs",
                            str(inputs_file), "--demo", "--execute"])
    assert outcome == ("returned", cli.EXIT_ERROR)
    out = capsys.readouterr().out
    assert "refused" in out
    assert hostile_file in out
    after = _snapshot_tree(tmp_path)
    assert after == before
    assert link_target.read_bytes() == planted_bytes
    assert link_target.stat().st_mtime_ns == planted_mtime


# ── positive companion: a cluster whose members all stay inside the repo ──

def test_a_cluster_whose_members_all_stay_inside_the_repo_still_reaches_a_successful_merge(
        tmp_path, capsys):
    """Control for every hostile pin above: two members that both resolve
    under the repo must still clear the guard and reach the SAME outcome
    the literal lane reaches for any legitimate cluster -- a completed
    merge, exit 0 -- proving the guard's containment check does not also
    reject real, legitimate members."""
    repo, inputs_file = _legitimate_repo(tmp_path)
    (repo / "pkg" / "b.py").write_text(HOSTILE_BODY.replace(
        "OUTSIDE_TARGET_MARKER -- ambit merge must never open or write "
        "this file.", "Module b."), encoding="utf-8")
    legitimate_file = "pkg/b.py"
    scan = tmp_path / "scan"
    _write_duplication_results(
        scan, _two_member_cluster(legitimate_file, "dup504"))
    outcome = _cli_outcome(["merge", "--scan", str(scan), "--cluster",
                            "dup504", "--repo", str(repo), "--inputs",
                            str(inputs_file), "--demo", "--execute"])
    assert outcome == ("returned", 0)
    out = capsys.readouterr().out
    assert "safe merge complete" in out


def test_a_member_whose_anchor_alone_leads_outside_the_repo_is_refused(
        tmp_path, capsys):
    """A member names its file twice -- its `file` and the part of its
    `anchor` before "::". Here every `file` is legitimate and only the
    second member's anchor leads out of the repository, so the guard must
    read the anchor too: the merge is refused, the anchor's path named,
    and nothing in the test folder changes."""
    repo, inputs_file = _legitimate_repo(tmp_path)
    (repo / "pkg" / "b.py").write_text(HOSTILE_BODY.replace(
        "OUTSIDE_TARGET_MARKER -- ambit merge must never open or write "
        "this file.", "Module b."), encoding="utf-8")
    cluster = _two_member_cluster("pkg/b.py", "dup505")
    # only the anchor of the second member leaves the repository
    hostile_anchor_file = "../../outside_anchor.py"
    cluster["members"][1]["anchor"] = f"{hostile_anchor_file}::r2"
    scan = tmp_path / "scan"
    _write_duplication_results(scan, cluster)
    before = _snapshot_tree(tmp_path)
    outcome = _cli_outcome(["merge", "--scan", str(scan), "--cluster",
                            "dup505", "--repo", str(repo), "--inputs",
                            str(inputs_file), "--demo", "--execute"])
    assert outcome == ("returned", cli.EXIT_ERROR)
    out = capsys.readouterr().out
    assert "refused" in out
    assert hostile_anchor_file in out
    assert _snapshot_tree(tmp_path) == before


# ── the JSP lane's webroot containment test ────────────────────────────────

@pytest.mark.parametrize("path, expected", [
    ("webapp/pages/a.jsp", "pages/a.jsp"),
    ("webapp2/pages/a.jsp", None),
    ("webapp/../src/a.jsp", None),
    ("webapp/pages/../../src/a.jsp", None),
    ("webapp/pages/../b.jsp", "b.jsp"),
])
def test_a_file_is_under_the_webroot_only_where_it_resolves_under_it(path, expected):
    """merge_jsp._under_root decides whether a page lives under the declared
    webroot and turns it into the webroot-relative path an include directive
    names. A dot segment can lead out of the webroot while the text still
    begins with it, so the decision is made on the normalized path: a file
    that climbs out reads as not under the root, a sibling directory that
    merely shares the root's name is outside, and a path that steps out and
    back in reads as where it lands."""
    from ambitgraph.merge_jsp import _under_root
    assert _under_root("webapp", path) == expected
