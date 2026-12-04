"""A repository sitting in an unresolved merge is one file per path, not one per stage.

Git's index holds THREE entries for a conflicted path while a merge is unresolved — stage 1
the merge base, stage 2 the current branch's side, stage 3 the incoming side — and
`git ls-files` prints the path once for each of them. A scan that enumerates tracked files through that command therefore sees one
conflicted file as three, and because the manifest is built by appending one row per
candidate with no deduplication, the inflation reaches the artifact and every count derived
from it.

This matters because nothing refuses to scan mid-merge, and a half-finished merge is one of
the likelier moments to want a scan of a codebase. The inflated rows ship silently.

These tests deliberately run the REAL git enumeration path: they do NOT take the `no_git`
fixture every other inventory test uses, because that fixture forces the directory-walk
fallback, and the walk has never had this defect. A pin here that mocked git away would pass
on both sides of the fix and prove nothing.
"""
import subprocess

import pytest

from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory

#: The tracked file both branches edit, so the merge cannot resolve it on its own.
CONFLICTED = "conflicted.py"
#: Tracked files no branch touches. Their survival is what makes this a real pin rather
#: than one that any row-dropping change would also satisfy.
UNTOUCHED = ("quiet_one.py", "quiet_two.py")


def _git(repo, *args):
    """Runs one git command inside `repo` and returns the completed process.

    `check` is deliberately NOT passed: the merge step in the fixture below is EXPECTED to
    exit non-zero, because a conflict is what it is for. Callers that need success assert it
    themselves.

    @param repo: the repository directory (pathlib.Path)
    @param args: the git arguments, without the leading "git"
    @return: the completed process, stdout and stderr captured (subprocess.CompletedProcess)
    """
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True)


@pytest.fixture
def repo_mid_conflict(tmp_path):
    """Builds a real repository and leaves it in an unresolved merge.

    Creates a repo with three tracked Python files, commits them, branches, edits the one
    file on each side so the two edits cannot be reconciled, and merges — leaving the merge
    unresolved on purpose. Then asserts, from git's own index, that three stages really are
    staged for that path: if a future git resolved this automatically the fixture would be
    building nothing and every test below would pass for the wrong reason, so the fixture
    refuses rather than hand the tests a quiet no-op.

    @param tmp_path: pytest's per-test temporary directory
    @return: the repository directory (pathlib.Path)
    """
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    # a commit needs an identity, and the machine's global one must not leak into a fixture
    _git(repo, "config", "user.email", "pin@example.invalid")
    _git(repo, "config", "user.name", "inventory pin")

    for name in UNTOUCHED:
        (repo / name).write_text(f"def {name[:-3]}():\n    return 1\n", encoding="utf-8")
    (repo / CONFLICTED).write_text("def shared():\n    return 0\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "base")

    # their side: one edit to the shared file
    _git(repo, "checkout", "-q", "-b", "theirs")
    (repo / CONFLICTED).write_text("def shared():\n    return 222\n", encoding="utf-8")
    _git(repo, "commit", "-qam", "theirs")

    # the current branch's side: a DIFFERENT edit to the same line, so no automatic merge
    # is possible
    _git(repo, "checkout", "-q", "-")
    (repo / CONFLICTED).write_text("def shared():\n    return 111\n", encoding="utf-8")
    _git(repo, "commit", "-qam", "ours")

    _git(repo, "merge", "theirs")          # expected to fail; that is the point

    # the fixture proves its own premise from git's index: `ls-files -s` prints one record per
    # STAGE, so a conflicted path shows stages 1, 2 and 3 rather than a single stage 0
    staged = _git(repo, "ls-files", "-s", "-z").stdout.decode("utf-8", "replace")
    # the NUL-terminated records of the listing, keeping those that end in the conflicted path
    stages = [line for line in staged.split("\0") if line.endswith(CONFLICTED)]
    assert len(stages) == 3, (
        "fixture did not leave an unresolved merge -- git staged "
        f"{len(stages)} entr(ies) for {CONFLICTED}, expected 3 stages:\n{staged}")
    return repo


def _manifest_paths(repo):
    """Every path the inventory records for `repo`, in the order it records them."""
    inventory = build_inventory(repo, ScanConfig())
    return [row["path"] for row in inventory["manifest"]]


def test_a_conflicted_file_is_one_row_not_one_per_merge_stage(repo_mid_conflict):
    """The conflicted path appears exactly once in the manifest.

    Counted rather than checked for mere presence: the defect does not make the file
    disappear, it makes it appear three times, so an `in` test would pass while the artifact
    was wrong.
    """
    recorded = _manifest_paths(repo_mid_conflict)
    assert recorded.count(CONFLICTED) == 1, (
        f"{CONFLICTED} recorded {recorded.count(CONFLICTED)} times -- git's index holds one "
        "entry per merge stage and the enumeration is passing each of them through")


def test_no_path_is_recorded_twice_while_a_merge_is_unresolved(repo_mid_conflict):
    """No path at all repeats in the manifest.

    The companion to the count above, one level more general: it states the property the
    artifact actually needs — a manifest is a set of files — so a future enumeration that
    duplicated some OTHER path reds here even while the conflicted one is recorded once.
    """
    recorded = _manifest_paths(repo_mid_conflict)
    # every path recorded more than once, named in the failure so the reader sees which
    repeated = sorted({p for p in recorded if recorded.count(p) > 1})
    assert not repeated, f"paths recorded more than once: {repeated}"


def test_the_untouched_files_are_still_recorded(repo_mid_conflict):
    """The files no branch edited are all present.

    This is the POSITIVE COMPANION and the reason the two tests above cannot be satisfied by
    a change that simply drops rows: deduplicating by discarding real files would red here.
    A conflicted repository must still be scanned, not skipped.
    """
    recorded = _manifest_paths(repo_mid_conflict)
    missing = [name for name in UNTOUCHED if name not in recorded]
    assert not missing, f"untouched tracked files absent from the inventory: {missing}"
    assert CONFLICTED in recorded, (
        f"{CONFLICTED} absent entirely -- a conflicted file must be scanned, not skipped")
