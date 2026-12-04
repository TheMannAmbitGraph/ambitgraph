"""Every file the inventory walk saw must be accounted for by the pair of
deterministic artifacts: either it is a unit, or its bound is recorded and
the file is named under it.

symbols.json accounts on its own -- it names every excluded file under the
bound that dropped it. edges.json carries each bound's COUNT and points at
the symbols.json built from the same inventory, so it accounts through that
join rather than through a second copy of every path. THE POINTER NAMES ITS
SIBLING AND IS RESOLVED RELATIVE TO THE FILE THAT CARRIES IT, never against
a scan-output root the value does not name; WHICH symbols.json is settled by
the inventory digest, not by the string. The join is checked wherever it is
relied on: same inventory digest on both artifacts, and each count equal to
the length of the list it points at.

The population is read back from the run's own inventory.json (the manifest
plus every `skipped_detail` category), never recomputed here, so a new skip
category in the walk joins the claim without an edit to this file.

That population is only as complete as the inventory's own classification,
so a second claim checks it against the walk's input: every candidate the
walk started from is in the manifest or in a skip category.

edges.json has no unit list of its own; its units are the uids of the
symbols.json built from the same inventory, and both artifacts carry that
inventory's digest, so the pair can be checked as built from one inventory.
That digest proves the shared input, not a shared run and not identical
repository bytes: two runs over one repository and config write byte-identical
inventories, and the builders read the repository live.

Not covered, stated rather than pinned: files git does not track, which the
walk never sees.
"""
import hashlib
import json
import os
import subprocess
from pathlib import Path

import pytest

from ambitgraph import inventory as inventory_module
from ambitgraph.config import ScanConfig
from ambitgraph.pipeline import advance


def _read(path: Path) -> dict:
    """Load one JSON artifact the scan wrote to disk."""
    return json.loads(path.read_text(encoding="utf-8"))


def _saw(inventory: dict) -> dict:
    """Map every path the walk saw to where the walk put it.

    Manifest entries map to "manifest"; every skipped file maps to its skip
    category. The categories are whatever keys `skipped_detail` carries.
    """
    where = {m["path"]: "manifest" for m in inventory["manifest"]}
    for category, paths in inventory["skipped_detail"].items():
        for path in paths:
            where[path] = category
    return where


def _named(artifact: dict, symbols: dict | None = None) -> set:
    """Every file the artifact's coverage accounts for as excluded, over all
    of its declared bounds. An artifact with no bounds block names none.

    An artifact that carries the lists names its files directly. One that
    carries only per-bound COUNTS -- edges.json -- accounts for them through
    its pointer at the symbols.json holding the lists, and `symbols` must be
    supplied to resolve it. THAT HOP IS CHECKED BEFORE IT IS TRUSTED: the two
    artifacts must carry the same inventory digest, and each count must equal
    the length of the list it points at. A disclosure moved one hop away is a
    disclosure only if the hop is checked; an unchecked pointer would let
    this helper report files that nothing actually names.
    """
    return {path for paths in _excluded_by_bound(artifact, symbols).values()
            for path in paths}


def _excluded_by_bound(artifact: dict, symbols: dict | None = None) -> dict:
    """Map each bound in the artifact's coverage to the excluded files it
    accounts for.

    This is the one place either artifact shape is resolved. An artifact
    carrying the lists is read directly. One carrying only per-bound COUNTS
    is resolved through its pointer at the symbols.json holding the lists,
    and the hop is checked as it is followed: same inventory digest on both
    artifacts, and each count equal to the length of the list it points at.
    """
    bounds = artifact.get("coverage", {}).get("coverage_bounds", {})
    if "excluded_files_listed_in" not in bounds:
        return {bound["bound"]: list(bound["excluded_files"])
                for bound in bounds.get("bounds", [])}
    assert symbols is not None, (
        "this artifact carries counts and a pointer, so the symbols.json it "
        "points at is needed to resolve what it accounts for")
    # the join key: both artifacts must have been built from one inventory
    assert (artifact["coverage"]["inventory_sha256"]
            == symbols["coverage"]["inventory_sha256"])
    # the lists live here, keyed by the bound each one belongs to, each with
    # the remainder its row declares (0 when the list is complete)
    listed_by_bound = {
        bound["bound"]: (bound["excluded_files"],
                         bound.get("excluded_files_omitted") or 0)
        for bound in symbols["coverage"]["coverage_bounds"]["bounds"]}
    resolved = {}
    for bound in bounds["bounds"]:
        listed, omitted = listed_by_bound[bound["bound"]]
        # The count carried must match the SCALE of the list it points at, or
        # the pointer is naming something other than what it counted. On a
        # kept capped row that scale is the list plus its remainder mark, not
        # the list alone -- comparing against the cut list would let the
        # understatement pass by agreeing with itself.
        assert bound["excluded_count"] == len(listed) + omitted
        resolved[bound["bound"]] = list(listed)
    return resolved


def _unaccounted(saw: dict, units: set, artifact: dict,
                 symbols: dict | None = None) -> dict:
    """The walk's files that are neither units nor accounted for by
    `artifact`, each with the category the walk recorded, so a red says why.

    `symbols` is passed through for an artifact that accounts through a
    pointer rather than through its own lists.
    """
    missing = set(saw) - units - _named(artifact, symbols)
    return {path: saw[path] for path in sorted(missing)}


def _candidates(repo: Path) -> set:
    """The files the walk must start from, enumerated WITHOUT the module
    under test: git's own tracked list when `repo` is a work tree, otherwise
    every file os.walk finds. Call it before the scan, so a file another
    process writes mid-scan is not counted.

    It asks git directly rather than calling the inventory's own enumerator.
    Borrowing that function would leave this leg proving CLASSIFICATION
    alone: an enumeration bug would sit identically on both sides of the
    comparison, and a difference is the only thing a comparison can see.
    """
    try:
        found = subprocess.run(["git", "-C", str(repo), "ls-files", "-z"],
                               capture_output=True, check=True)
    except (subprocess.CalledProcessError, FileNotFoundError):
        tracked = []
    else:
        # -z separates raw path bytes with NUL, so no quoting to undo;
        # surrogateescape keeps a path this platform cannot decode rather
        # than dropping it from the population being checked
        tracked = [raw.decode("utf-8", "surrogateescape")
                   for raw in found.stdout.split(b"\0") if raw]
    # an empty listing is not proof of an empty tree: a fresh init or a
    # fully ignored tree lists nothing, and the walk is what runs there
    if tracked:
        return set(tracked)
    return {Path(directory, name).relative_to(repo).as_posix()
            for directory, _, names in os.walk(repo) for name in names}


def _scan(repo: Path, out: Path, cfg: ScanConfig) -> tuple:
    """Run the real pipeline once and return the three artifacts it wrote:
    inventory, symbols and edges.

    The two artifacts' inventory digests are checked equal here, once, so
    every leg below that borrows symbols' units or lists for edges rests on a
    checked join rather than on the assumption that one scan wrote both.
    """
    advance(repo, cfg, out)
    inventory = _read(out / "inventory.json")
    symbols = _read(out / "results" / "symbols.json")
    edges = _read(out / "results" / "edges.json")
    assert (symbols["coverage"]["inventory_sha256"]
            == edges["coverage"]["inventory_sha256"])
    return inventory, symbols, edges


@pytest.fixture
def skip_repo(tmp_path):
    """A non-git repo holding one scannable file and one file for each skip
    category the default config can reach from file content alone: too
    large, binary by content, minified, under an excluded directory,
    matching an excluded glob, secret-named, and an extension that is never
    read. `unreadable` (an OS read failure) has no portable fixture."""
    root = tmp_path / "repo"
    (root / "src").mkdir(parents=True)
    (root / "node_modules" / "lib").mkdir(parents=True)
    (root / "src" / "app.py").write_text(
        "def main():\n    return 1\n", encoding="utf-8")
    # One byte over the default cap, built from short lines so the
    # minified check can never be the reason it is dropped.
    oversized_line = "x = 1\n"
    oversized_count = ScanConfig().max_file_bytes // len(oversized_line) + 1
    (root / "src" / "big.py").write_text(
        oversized_line * oversized_count, encoding="utf-8")
    (root / "src" / "blob.js").write_bytes(b"\x00\xff" * 1024)
    (root / "src" / "min.js").write_text(
        "var a=" + "x" * 900 + ";\n", encoding="utf-8")
    (root / "node_modules" / "lib" / "dep.js").write_text(
        "module.exports = 1;\n", encoding="utf-8")
    (root / "src" / "ambit_probe_x.py").write_text(
        "def probe():\n    return 1\n", encoding="utf-8")
    (root / ".env").write_text("TOKEN=not-a-real-one\n", encoding="utf-8")
    (root / "notes.txt").write_text("not source\n", encoding="utf-8")
    return root


def test_the_fixture_reaches_every_skip_category_it_claims(
        skip_repo, no_git, tmp_path):
    """Run the scan and confirm the walk dropped each fixture file for the
    reason the fixture was built to trigger -- otherwise the claims below
    would hold over a population missing the categories they are about."""
    inventory, _, _ = _scan(skip_repo, tmp_path / "out", ScanConfig())
    saw = _saw(inventory)
    assert {path: saw[path] for path in (
        "src/app.py", "src/big.py", "src/blob.js", "src/min.js",
        "node_modules/lib/dep.js", "src/ambit_probe_x.py", ".env",
        "notes.txt")} == {
        "src/app.py": "manifest",
        "src/big.py": "too_large",
        "src/blob.js": "binary",
        "src/min.js": "minified",
        "node_modules/lib/dep.js": "excluded_dir",
        "src/ambit_probe_x.py": "excluded_glob",
        ".env": "secret",
        "notes.txt": "extension",
    }


def test_the_inventory_classifies_every_candidate(
        skip_repo, no_git, tmp_path):
    """List the repo's files, scan, then subtract everything inventory.json
    recorded; nothing may remain, so a branch that drops a file without
    recording it cannot shrink the population the claims below rely on."""
    candidates = _candidates(skip_repo)
    inventory, _, _ = _scan(skip_repo, tmp_path / "out", ScanConfig())
    assert candidates - set(_saw(inventory)) == set()


def test_both_artifacts_carry_the_digest_of_their_inventory(
        skip_repo, no_git, tmp_path):
    """Scan, hash the inventory.json bytes on disk, and require both
    artifacts to carry that digest: edges.json borrows its units from
    symbols.json, and only a shared input digest proves they are the same
    run's."""
    out = tmp_path / "out"
    _, symbols, edges = _scan(skip_repo, out, ScanConfig())
    digest = hashlib.sha256((out / "inventory.json").read_bytes()).hexdigest()
    assert symbols["coverage"]["inventory_sha256"] == digest
    assert edges["coverage"]["inventory_sha256"] == digest


def test_symbols_accounts_for_every_file_the_walk_saw(
        skip_repo, no_git, tmp_path):
    """Scan, then subtract symbols.json's units and the files its coverage
    names from everything the walk saw; nothing may remain."""
    inventory, symbols, _ = _scan(skip_repo, tmp_path / "out", ScanConfig())
    units = {row["uid"] for row in symbols["files"]}
    assert _unaccounted(_saw(inventory), units, symbols) == {}


def test_edges_accounts_for_every_file_the_walk_saw(
        skip_repo, no_git, tmp_path):
    """Scan, resolve edges.json's coverage through its pointer to
    symbols.json, then subtract the run's units and the files that pointer
    resolves to from everything the walk saw; nothing may remain.

    edges.json carries no second copy of every excluded path, so the claim
    is proven through the join instead of through a duplicate list.
    """
    inventory, symbols, edges = _scan(skip_repo, tmp_path / "out",
                                      ScanConfig())
    units = {row["uid"] for row in symbols["files"]}
    saw = _saw(inventory)
    named = _named(edges, symbols)
    # what the walk saw that is neither a unit nor named through the join
    missing = set(saw) - units - named
    assert {path: saw[path] for path in sorted(missing)} == {}


def test_edges_counts_its_exclusions_and_points_at_the_symbols_list(
        skip_repo, no_git, tmp_path):
    """Scan, then require edges.json's coverage to carry a count per bound
    and a reference to the symbols.json holding the list -- and no second
    copy of the paths themselves.

    Carrying every excluded path in both artifacts doubles the largest thing
    either of them holds, on exactly the no-git walk where exclusions are
    most numerous. symbols.json is the unit accounting's home, so it keeps
    the one full list and edges.json points at it.
    """
    _, symbols, edges = _scan(skip_repo, tmp_path / "out", ScanConfig())
    edges_bounds = edges["coverage"]["coverage_bounds"]
    # the sibling's name, resolvable from the artifact that carries it
    assert edges_bounds["excluded_files_listed_in"] == "symbols.json"
    for bound in edges_bounds["bounds"]:
        assert "excluded_files" not in bound
        assert isinstance(bound["excluded_count"], int)
    # the one full list still exists, in the artifact that owns it
    for bound in symbols["coverage"]["coverage_bounds"]["bounds"]:
        assert isinstance(bound["excluded_files"], list)


#: Which bound must name each file the fixture builds, written out here and
#: never derived from the engine's own _BOUND_SPECS: a table derived from the
#: thing under test agrees with it by construction, including when the thing
#: under test files a path under the wrong bound.
_BOUND_THAT_MUST_NAME = {
    "src/big.py": "max_file_bytes",
    "src/blob.js": "binary",
    "src/min.js": "skip_minified",
    "node_modules/lib/dep.js": "exclude_dirs",
    "src/ambit_probe_x.py": "exclude_globs",
    ".env": "redact_secret_files",
    "notes.txt": "include_ext",
}


@pytest.mark.parametrize("artifact_name", ["symbols", "edges"])
def test_each_excluded_file_is_named_under_the_bound_that_dropped_it(
        skip_repo, no_git, tmp_path, artifact_name):
    """Scan, then for every file the fixture builds, find which bounds in the
    artifact's coverage name it: exactly one must, and it must be the bound
    this file's table entry says.

    Naming a file under SOME bound is not the claim a reader relies on -- the
    claim is that the bound named is the one that actually dropped it. A
    check that only counts names stays green when two categories' file lists
    are exchanged, so the attribution is what is pinned here, for every
    category the fixture reaches rather than for the size cap alone.
    """
    _, symbols, edges = _scan(skip_repo, tmp_path / "out", ScanConfig())
    artifact = {"symbols": symbols, "edges": edges}[artifact_name]
    excluded_by_bound = _excluded_by_bound(artifact, symbols)
    for path, expected_bound in sorted(_BOUND_THAT_MUST_NAME.items()):
        # every bound whose list carries this path; one, and the right one
        naming = sorted(bound for bound, paths in excluded_by_bound.items()
                        if path in paths)
        assert naming == [expected_bound], path


@pytest.mark.parametrize("artifact_name", ["symbols", "edges"])
def test_the_size_bound_carries_the_cap_in_force(
        skip_repo, no_git, tmp_path, artifact_name):
    """Scan, then read the value on the bound that accounts for the oversized
    file: it must be the cap the running config declares, not a remembered
    number.

    Checked on BOTH artifacts. edges.json carries no list to find the file
    by, so its bound is resolved through the pointer -- but the VALUE is its
    own, carried on its own row, and the projection that drops the lists must
    not drop it. Without this half, a projection that popped `value` would
    stay green: the bound's value would simply stop being stated by the
    artifact a reader has in hand.
    """
    _, symbols, edges = _scan(skip_repo, tmp_path / "out", ScanConfig())
    artifact = {"symbols": symbols, "edges": edges}[artifact_name]
    # which bound accounts for the file, resolved the way this artifact's
    # own shape allows
    naming = [bound for bound, paths
              in _excluded_by_bound(artifact, symbols).items()
              if "src/big.py" in paths]
    rows = [row for row in artifact["coverage"]["coverage_bounds"]["bounds"]
            if row["bound"] in naming]
    assert [(row["bound"], row["value"]) for row in rows] == [
        ("max_file_bytes", ScanConfig().max_file_bytes)]


def test_the_no_git_walk_names_every_file_past_the_inventory_cap(
        tmp_path, no_git):
    """Build a no-git repo with more extension-skipped files than
    inventory.json lists per bound, scan it, and require both artifacts to
    name every one of them: a capped list would leave the remainder
    unaccounted exactly where exclusions are most numerous."""
    from ambitgraph.inventory import _NO_GIT_WALK_EXCLUDED_FILES_CAP
    root = tmp_path / "repo"
    (root / "docs").mkdir(parents=True)
    (root / "app.py").write_text("def main():\n    return 1\n",
                                 encoding="utf-8")
    for index in range(_NO_GIT_WALK_EXCLUDED_FILES_CAP + 5):
        (root / "docs" / f"page{index}.txt").write_text("text\n",
                                                        encoding="utf-8")
    inventory, symbols, edges = _scan(root, tmp_path / "out", ScanConfig())
    units = {row["uid"] for row in symbols["files"]}
    saw = _saw(inventory)
    assert _unaccounted(saw, units, symbols) == {}
    assert _unaccounted(saw, units, edges, symbols) == {}
    # inventory.json marks a capped list with a remainder count; an artifact
    # carrying the full list must not inherit that mark, or it would claim a
    # truncation that did not happen to it
    for artifact in (symbols, edges):
        bounds = artifact["coverage"]["coverage_bounds"]["bounds"]
        assert [b["bound"] for b in bounds
                if "excluded_files_omitted" in b] == []


def test_a_reused_inventory_that_recorded_nothing_carries_the_unknown_note(
        skip_repo, no_git, tmp_path):
    """Scan once, strip BOTH coverage_bounds and skipped_detail from
    inventory.json as a scan from before either was recorded would have
    written it, drop the two artifacts, and scan again: both must say the
    exclusions are unknown rather than carry an empty list that reads as
    none.

    An inventory that recorded skip detail but no bounds is a different
    population with a different answer, pinned separately: its files are
    still named, because they are still on record.
    """
    from ambitgraph.inventory import unknown_coverage_bounds
    out = tmp_path / "out"
    _scan(skip_repo, out, ScanConfig())
    inventory = _read(out / "inventory.json")
    del inventory["coverage_bounds"]
    del inventory["skipped_detail"]
    (out / "inventory.json").write_text(json.dumps(inventory),
                                        encoding="utf-8")
    for name in ("symbols.json", "edges.json"):
        (out / "results" / name).unlink()
    _, symbols, edges = _scan(skip_repo, out, ScanConfig())
    assert symbols["coverage"]["coverage_bounds"] == unknown_coverage_bounds()
    assert edges["coverage"]["coverage_bounds"] == unknown_coverage_bounds()


def test_a_reused_inventory_missing_a_bound_still_names_its_files(
        skip_repo, no_git, tmp_path):
    """Scan once, delete the binary bound from inventory.json as an engine
    that declared fewer bounds would have written it, drop the two
    artifacts, and scan again: both must still name the binary file, and
    their totals must count every file the walk skipped."""
    out = tmp_path / "out"
    _scan(skip_repo, out, ScanConfig())
    inventory = _read(out / "inventory.json")
    recorded = inventory["coverage_bounds"]
    recorded["bounds"] = [bound for bound in recorded["bounds"]
                          if bound["bound"] != "binary"]
    recorded["total_excluded"] = sum(bound["excluded_count"]
                                     for bound in recorded["bounds"])
    (out / "inventory.json").write_text(json.dumps(inventory),
                                        encoding="utf-8")
    for name in ("symbols.json", "edges.json"):
        (out / "results" / name).unlink()
    _, symbols, edges = _scan(skip_repo, out, ScanConfig())
    skipped_total = sum(len(paths)
                        for paths in inventory["skipped_detail"].values())
    for artifact in (symbols, edges):
        assert "src/blob.js" in _named(artifact, symbols)
        bounds = artifact["coverage"]["coverage_bounds"]
        assert bounds["total_excluded"] == skipped_total
        assert bounds["honest_empty"] is False


def test_a_reused_inventory_without_bounds_still_names_every_skipped_file(
        skip_repo, no_git, tmp_path):
    """Scan once, strip coverage_bounds from inventory.json while leaving
    skipped_detail in place, drop the two artifacts, and scan again.

    An inventory written after skip detail was recorded but before bounds
    were declared has exactly this shape. The bound VALUES are gone, so
    neither artifact can state them; what the walk skipped is still on
    record, so every skipped file must still be named rather than lost
    behind a note that says the exclusions are unknown.
    """
    out = tmp_path / "out"
    _scan(skip_repo, out, ScanConfig())
    inventory = _read(out / "inventory.json")
    del inventory["coverage_bounds"]
    (out / "inventory.json").write_text(json.dumps(inventory),
                                        encoding="utf-8")
    for name in ("symbols.json", "edges.json"):
        (out / "results" / name).unlink()
    _, symbols, edges = _scan(skip_repo, out, ScanConfig())
    # every path the first scan recorded as skipped, flattened over categories
    skipped = {path for paths in inventory["skipped_detail"].values()
               for path in paths}
    for artifact in (symbols, edges):
        bounds = artifact["coverage"]["coverage_bounds"]
        assert bounds["coverage_state"] == (
            inventory_module.BOUND_VALUES_NOT_RECORDED)
        # the flag that means "this block has nothing in it" must never ride
        # a block that names files: every shipped reader branches on it that
        # way, and would report these exclusions unknown
        assert "declared" not in bounds
        assert _named(artifact, symbols) == skipped


def test_a_bound_this_engine_cannot_map_keeps_the_files_it_recorded(
        skip_repo, no_git, tmp_path):
    """Scan once, rename one recorded bound to a key this engine has no
    spec for, drop the two artifacts, and scan again.

    An inventory from a newer engine, carrying a bound this one cannot map,
    reads exactly this way. The row's own recorded list is then the only
    record of those files, so it must survive; and no row may describe them
    as a category the inventory declared no bound for, because it declared
    one.
    """
    out = tmp_path / "out"
    _scan(skip_repo, out, ScanConfig())
    inventory = _read(out / "inventory.json")
    for bound in inventory["coverage_bounds"]["bounds"]:
        if bound["bound"] == "binary":
            bound["bound"] = "binary_by_content_v2"
    (out / "inventory.json").write_text(json.dumps(inventory),
                                        encoding="utf-8")
    for name in ("symbols.json", "edges.json"):
        (out / "results" / name).unlink()
    _, symbols, edges = _scan(skip_repo, out, ScanConfig())
    for artifact in (symbols, edges):
        bounds = artifact["coverage"]["coverage_bounds"]["bounds"]
        excluded_by_bound = _excluded_by_bound(artifact, symbols)
        # the renamed row keeps the list the inventory recorded under it
        assert excluded_by_bound.get("binary_by_content_v2") == ["src/blob.js"]
        # exactly one bound may name the file, and it is the recorded row the
        # inventory carried, never an "undeclared" row invented for it
        naming = sorted(bound for bound, paths in excluded_by_bound.items()
                        if "src/blob.js" in paths)
        assert naming == ["binary_by_content_v2"]
        kinds = [b.get("kind") for b in bounds
                 if b["bound"] == "binary_by_content_v2"]
        assert kinds == ["content-filter"]


@pytest.mark.parametrize("inventory", [
    {},
    {"skipped_detail": {}},
    {"skipped_detail": {"binary": ["a.bin"]}},
    {"coverage_bounds": {"bounds": []}, "skipped_detail": {}},
    {"coverage_bounds": {"bounds": [
        {"bound": "binary", "kind": "content-filter", "value": None,
         "active": True, "description": "bytes that are not readable text",
         "excluded_count": 1, "excluded_files": ["a.bin"]}]},
     "skipped_detail": {"binary": ["a.bin"]}},
    {"coverage_bounds": {"bounds": [
        {"bound": "a_bound_from_a_newer_engine", "kind": "content-filter",
         "value": None, "active": True, "description": "unmappable here",
         "excluded_count": 1, "excluded_files": ["a.bin"]}]},
     "skipped_detail": {"binary": ["a.bin"]}},
    # a recorded block that states declared TRUE beside its bounds: the flag
    # is usable-looking, so the guard admits the block, and the carry must not
    # pass the flag through beside the rows it contradicts
    {"coverage_bounds": {"declared": True, "bounds": [
        {"bound": "binary", "kind": "content-filter", "value": None,
         "active": True, "description": "bytes that are not readable text",
         "excluded_count": 1, "excluded_files": ["a.bin"]}]},
     "skipped_detail": {"binary": ["a.bin"]}},
])
def test_a_coverage_block_never_both_names_files_and_claims_to_be_empty(
        inventory):
    """Call the carry-forward directly on every inventory shape it can be
    handed, and require one invariant of whatever comes back: a block that
    carries a `bounds` list must not also carry the `declared` flag.

    The flag is how every shipped reader recognises "this scan recorded no
    exclusions, say so in words and stop". A block that names files while
    flying that flag would be read as naming none, which is the same false
    statement the unknown idiom exists to refuse -- so the two are kept
    mutually exclusive by construction rather than by each reader
    remembering.
    """
    block = inventory_module.carried_coverage_bounds(inventory)
    assert not ("bounds" in block and "declared" in block)
    # the two absent-states stay distinguishable: the unknown idiom is the
    # one that carries the flag, and it names nothing because it knows
    # nothing -- a block that knows what was skipped is the other state
    if "declared" in block:
        assert block["declared"] is False
        assert "bounds" not in block
    else:
        assert isinstance(block["bounds"], list)


@pytest.mark.parametrize("bound_name", ["include_ext", "a_bound_this_engine_cannot_map"])
def test_a_kept_capped_row_keeps_its_true_scale_in_the_counted_artifact(
        tmp_path, no_git, bound_name):
    """Build a no-git repo with more extension-skipped files than
    inventory.json lists per bound, scan it, then strip skipped_detail so the
    capped row is KEPT as recorded rather than refilled, and scan again.

    A kept row carries a TRUNCATED list and the remainder mark that says how
    many it stands for. The counted artifact derives its number from the list
    it removes -- and on a kept row that list is the capped one, so the count
    would state 200 where 1000 files were excluded, exactly on the no-git
    path the cap exists for. Deriving a number is only honest against the
    thing it is derived FROM: here the row's own scale is the list PLUS its
    remainder, and the mark must travel so a reader can see the list was cut.
    """
    from ambitgraph.inventory import _NO_GIT_WALK_EXCLUDED_FILES_CAP
    cap = _NO_GIT_WALK_EXCLUDED_FILES_CAP
    root = tmp_path / "repo"
    (root / "docs").mkdir(parents=True)
    (root / "app.py").write_text("def main():\n    return 1\n",
                                 encoding="utf-8")
    for index in range(cap + 40):
        (root / "docs" / f"page{index}.txt").write_text("text\n",
                                                        encoding="utf-8")
    out = tmp_path / "out"
    inventory, _, _ = _scan(root, out, ScanConfig())
    recorded = [row for row in inventory["coverage_bounds"]["bounds"]
                if row["bound"] == "include_ext"]
    assert [row["excluded_files_omitted"] for row in recorded] == [40]
    # rename the bound to reach the unmappable variant of the same kept row
    for row in inventory["coverage_bounds"]["bounds"]:
        if row["bound"] == "include_ext":
            row["bound"] = bound_name
    # with no skip detail on record the row cannot be refilled, so it is kept
    del inventory["skipped_detail"]
    (out / "inventory.json").write_text(json.dumps(inventory),
                                        encoding="utf-8")
    for name in ("symbols.json", "edges.json"):
        (out / "results" / name).unlink()
    _, symbols, edges = _scan(root, out, ScanConfig())
    kept = [row for row in symbols["coverage"]["coverage_bounds"]["bounds"]
            if row["bound"] == bound_name]
    assert [len(row["excluded_files"]) for row in kept] == [cap]
    counted = [row for row in edges["coverage"]["coverage_bounds"]["bounds"]
               if row["bound"] == bound_name]
    # the counted artifact must state the row's TRUE scale, not the cut list's
    assert [row["excluded_count"] for row in counted] == [cap + 40]
    assert [row["excluded_files_omitted"] for row in counted] == [40]


def test_a_recorded_honest_empty_does_not_survive_a_bound_being_dropped(
        tmp_path, no_git):
    """Scan a repo whose only skipped file is a binary, then rewrite
    inventory.json as an engine that never declared the binary bound would
    have written it: that bound gone, and an honest-empty zero recorded in
    its place. Drop the two artifacts and scan again.

    The file is still in the skip record, so it comes back as an undeclared
    row, and the totals each artifact carries must be recomputed over the
    rows it actually holds. Carrying the recorded zero forward would state a
    MEASURED no-exclusions over a block that names one -- the affirmative lie
    the honest-empty flag exists to make impossible.
    """
    root = tmp_path / "repo"
    root.mkdir()
    (root / "app.py").write_text("def main():\n    return 1\n",
                                 encoding="utf-8")
    (root / "blob.js").write_bytes(b"\x00\xff" * 1024)
    out = tmp_path / "out"
    inventory, _, _ = _scan(root, out, ScanConfig())
    # the fixture's whole point: exactly one skip, and it is the binary
    assert inventory["skipped_detail"].get("binary") == ["blob.js"]
    assert sum(len(paths)
               for paths in inventory["skipped_detail"].values()) == 1
    recorded = inventory["coverage_bounds"]
    recorded["bounds"] = [bound for bound in recorded["bounds"]
                          if bound["bound"] != "binary"]
    recorded["total_excluded"] = 0
    recorded["honest_empty"] = True
    (out / "inventory.json").write_text(json.dumps(inventory),
                                        encoding="utf-8")
    for name in ("symbols.json", "edges.json"):
        (out / "results" / name).unlink()
    _, symbols, edges = _scan(root, out, ScanConfig())
    for artifact in (symbols, edges):
        bounds = artifact["coverage"]["coverage_bounds"]
        assert bounds["honest_empty"] is False
        assert bounds["total_excluded"] == 1
    assert "blob.js" in _named(symbols)
    assert "blob.js" in _named(edges, symbols)


def test_a_reused_inventory_without_skipped_detail_is_not_honest_empty(
        skip_repo, no_git, tmp_path):
    """Scan once, delete skipped_detail from inventory.json while leaving
    the recorded coverage_bounds intact, drop the two artifacts, and scan
    again.

    With nothing left to refill from, the recorded lists are the only truth
    remaining, so they must be kept as recorded. The totals must not
    collapse to zero: honest_empty states that this engine MEASURED no
    exclusions, and a zero assembled from an absent key is not a
    measurement.
    """
    out = tmp_path / "out"
    _scan(skip_repo, out, ScanConfig())
    inventory = _read(out / "inventory.json")
    recorded_total = inventory["coverage_bounds"]["total_excluded"]
    del inventory["skipped_detail"]
    (out / "inventory.json").write_text(json.dumps(inventory),
                                        encoding="utf-8")
    for name in ("symbols.json", "edges.json"):
        (out / "results" / name).unlink()
    _, symbols, edges = _scan(skip_repo, out, ScanConfig())
    for artifact in (symbols, edges):
        bounds = artifact["coverage"]["coverage_bounds"]
        assert bounds["total_excluded"] == recorded_total
        assert bounds["honest_empty"] is False
        assert "src/blob.js" in _named(artifact, symbols)


def _gap_report(gap: dict) -> str:
    """Render an unaccounted set with the too-large members first, since
    the default size cap is the skip the engine's own tree trips."""
    too_large = sorted(p for p, category in gap.items()
                       if category == "too_large")
    return f"too_large: {too_large}; every category: {gap}"


def test_the_engine_accounts_for_its_own_repository(tmp_path):
    """Scan the repository this test file lives in under the default config,
    check the inventory classified every tracked file, then require each
    artifact to leave nothing unaccounted -- reporting any gap with the
    walk's reason, too-large files first."""
    repo = Path(__file__).resolve().parents[1]
    assert (repo / "ambitgraph" / "symbols.py").is_file()
    candidates = _candidates(repo)
    inventory, symbols, edges = _scan(repo, tmp_path / "out", ScanConfig())
    units = {row["uid"] for row in symbols["files"]}
    saw = _saw(inventory)
    assert candidates - set(saw) == set()
    assert "ambitgraph/symbols.py" in saw
    symbols_gap = _unaccounted(saw, units, symbols)
    edges_gap = _unaccounted(saw, units, edges, symbols)
    assert symbols_gap == {}, "symbols.json: " + _gap_report(symbols_gap)
    assert edges_gap == {}, "edges.json: " + _gap_report(edges_gap)
