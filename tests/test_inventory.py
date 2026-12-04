"""Behavioral tests for stage 1 (inventory). These run against the CURRENT
shipped module first — green here proves equivalence when it is later touched.
"""
import inspect
import re
from pathlib import Path

import pytest

from ambitgraph.config import ScanConfig
from ambitgraph.inventory import (
    BOUND_VALUES_NOT_RECORDED, _BOUND_SPECS, build_inventory,
    carried_coverage_bounds, unknown_coverage_bounds)

from test_security import _dense_text_cut_inside_a_character


def paths(inv):
    return [m["path"] for m in inv["manifest"]]


def test_filters(mini_repo, no_git):
    inv = build_inventory(mini_repo, ScanConfig())
    got = paths(inv)
    assert "src/app.py" in got
    assert "src/util.js" in got
    assert "sql/001-init.sql" in got
    assert all("node_modules" not in p for p in got)          # excluded dir
    assert all(not p.endswith(".txt") for p in got)           # extension filter
    assert "src/min.js" not in got                            # minified skip
    assert inv["skipped"]["minified"] == 1


def test_minified_kept_when_disabled(mini_repo, no_git):
    cfg = ScanConfig()
    cfg.skip_minified = False
    inv = build_inventory(mini_repo, cfg)
    assert "src/min.js" in paths(inv)


def test_too_large(mini_repo, no_git):
    cfg = ScanConfig()
    cfg.max_file_bytes = 10
    inv = build_inventory(mini_repo, cfg)
    assert paths(inv) == []
    assert inv["skipped"]["too_large"] >= 3


def test_exclude_globs(mini_repo, no_git):
    cfg = ScanConfig()
    cfg.exclude_globs = ["sql/*"]
    inv = build_inventory(mini_repo, cfg)
    assert all(not p.startswith("sql/") for p in paths(inv))


def test_include_globs_scopes_the_scan(mini_repo, no_git):
    cfg = ScanConfig()
    cfg.include_globs = ["src/app.py", "sql/*"]      # literal + wildcard
    inv = build_inventory(mini_repo, cfg)
    assert sorted(paths(inv)) == ["sql/001-init.sql", "src/app.py"]
    assert inv["skipped"]["not_included"] >= 1


def test_manifest_entries_have_hash_and_bytes(mini_repo, no_git):
    inv = build_inventory(mini_repo, ScanConfig())
    for m in inv["manifest"]:
        assert len(m["sha1"]) == 12
        assert m["bytes"] > 0


def test_sha_stable_across_runs(mini_repo, no_git):
    a = build_inventory(mini_repo, ScanConfig())
    b = build_inventory(mini_repo, ScanConfig())
    assert {m["path"]: m["sha1"] for m in a["manifest"]} == \
           {m["path"]: m["sha1"] for m in b["manifest"]}


def test_batches_partition_manifest(mini_repo, no_git):
    cfg = ScanConfig()
    cfg.batch_max_files = 2
    inv = build_inventory(mini_repo, cfg)
    flat = [p for b in inv["batches"] for p in b]
    assert sorted(flat) == sorted(paths(inv))                 # exactly once
    for b in inv["batches"]:
        assert len(b) <= cfg.batch_max_files


def test_batch_byte_cap(mini_repo, no_git):
    cfg = ScanConfig()
    cfg.batch_max_bytes = 40
    inv = build_inventory(mini_repo, cfg)
    sizes = {m["path"]: m["bytes"] for m in inv["manifest"]}
    for b in inv["batches"]:
        total = sum(sizes[p] for p in b)
        assert total <= cfg.batch_max_bytes or len(b) == 1    # oversize file rides alone


# ===========================================================================
# coverage_bounds — the measured defect: max_file_bytes/skip_minified/
# exclude_dirs/exclude_globs/redact_secret_files/include_ext/include_globs
# already collect their casualties in `skipped`/`skipped_detail`, but a
# consumer of the manifest artifact (inventory.json) had no way to tell a
# bound EXCLUDED a file apart from the file never having existed at all --
# "silent truncation reads as full coverage." coverage_bounds makes every
# bound explicit, with its configured value and the exact files it cost.
# ===========================================================================

def by_bound(inv):
    return {b["bound"]: b for b in inv["coverage_bounds"]["bounds"]}


def test_coverage_bounds_present_and_shaped(mini_repo, no_git):
    inv = build_inventory(mini_repo, ScanConfig())
    cb = inv["coverage_bounds"]
    assert isinstance(cb["bounds"], list) and cb["bounds"]
    for b in cb["bounds"]:
        # "kind" distinguishes a config-bound
        # (has a real ScanConfig knob) from a content-filter (binary/
        # unreadable -- no knob exists, always in force).
        assert set(b) == {"bound", "kind", "value", "active", "description",
                          "excluded_count", "excluded_files"}
        assert b["kind"] in ("config-bound", "content-filter")
        assert b["excluded_count"] == len(b["excluded_files"])


def test_coverage_bounds_enumerates_every_declared_bound_spec(mini_repo, no_git):
    # derived from inventory._BOUND_SPECS itself, never hand-listed here:
    # every bound _BOUND_SPECS declares must be present regardless of which
    # ones happen to fire on this particular fixture repo. No hand-typed
    # list of bound names stands in for it -- see the mechanical guards
    # below, which check _BOUND_SPECS against the WALK's own source instead
    # of a second hand-typed list.
    bounds = by_bound(build_inventory(mini_repo, ScanConfig()))
    expected = {key if key is not None else category
               for key, category, kind, *_ in _BOUND_SPECS}
    assert set(bounds) == expected


def test_coverage_bounds_config_bound_kind_matches_a_scanconfig_field(mini_repo, no_git):
    bounds = by_bound(build_inventory(mini_repo, ScanConfig()))
    for name in ("max_file_bytes", "skip_minified", "redact_secret_files",
                "exclude_dirs", "exclude_globs", "include_ext",
                "include_globs"):
        assert bounds[name]["kind"] == "config-bound"


# ===========================================================================
# honest_empty/total_excluded were
# computed over 7 of the walk's 9 skip categories -- `binary` and
# `unreadable` were unmapped and invisible to every census consumer
# (executed proof: a real binary file dropped by the walk; the deliverable
# said total_excluded=0, honest_empty=true, the filename appeared nowhere).
# Both are CONTENT-CORRECTNESS filters, not ScanConfig knobs -- kind
# "content-filter", always active, value None -- but still declared,
# counted, and named, same as every config-bound.
# ===========================================================================

def test_coverage_bounds_names_the_excluded_files_binary(mini_repo, no_git):
    (mini_repo / "src" / "blob.py").write_bytes(b"\x00" * 100 + b"tail bytes")
    bounds = by_bound(build_inventory(mini_repo, ScanConfig()))
    b = bounds["binary"]
    assert b["kind"] == "content-filter"
    assert b["active"] is True
    assert b["value"] is None
    assert "src/blob.py" in b["excluded_files"]
    assert b["excluded_count"] == len(b["excluded_files"])


def test_coverage_bounds_names_the_excluded_files_unreadable(mini_repo, no_git,
                                                              monkeypatch):
    # the walk itself calls .stat() once already (Path.is_file(), inside
    # _walk_files) before build_inventory's own size-check .stat() call --
    # let the FIRST call through (so the file is still found by the walk)
    # and fail only the SECOND, which is the one build_inventory wraps in
    # its own try/except OSError -> skipped["unreadable"].
    real_stat = Path.stat
    calls = {"n": 0}

    def flaky_stat(self, *a, **kw):
        if self.name == "app.py":
            calls["n"] += 1
            if calls["n"] > 1:
                raise OSError("simulated permission error")
        return real_stat(self, *a, **kw)

    monkeypatch.setattr(Path, "stat", flaky_stat)
    bounds = by_bound(build_inventory(mini_repo, ScanConfig()))
    b = bounds["unreadable"]
    assert b["kind"] == "content-filter"
    assert b["active"] is True
    assert b["value"] is None
    assert "src/app.py" in b["excluded_files"]


def test_coverage_bounds_total_and_honest_empty_include_content_filters(
        mini_repo, no_git):
    (mini_repo / "src" / "blob.py").write_bytes(b"\x00" * 100 + b"tail bytes")
    cb = build_inventory(mini_repo, ScanConfig())["coverage_bounds"]
    assert cb["honest_empty"] is False
    by_cat = {b["bound"]: b["excluded_count"] for b in cb["bounds"]}
    assert cb["total_excluded"] == sum(by_cat.values())
    assert by_cat["binary"] >= 1


# ── prefix cut inside a multi-byte character: a real source file must reach
# the manifest, while a real binary file beside it stays excluded ──────────

def test_a_dense_utf8_file_cut_inside_a_character_at_the_prefix_reaches_the_manifest(
        mini_repo, no_git):
    """A dense, valid UTF-8 source file whose 8192-byte prefix cut lands mid-character must reach the manifest, while a real binary file beside it stays excluded."""
    # the fixture's own prefix-cut precondition is pinned in test_security.py;
    # here only the manifest/exclusion outcome is asserted
    dense_data = _dense_text_cut_inside_a_character("ж", 1)
    (mini_repo / "src" / "dense_cyrillic.py").write_bytes(dense_data)
    # real PNG magic bytes followed by a large non-text blob
    (mini_repo / "src" / "image.py").write_bytes(
        b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 40)
    inv = build_inventory(mini_repo, ScanConfig())
    assert "src/dense_cyrillic.py" in paths(inv)
    binary_bound = by_bound(inv)["binary"]
    assert "src/dense_cyrillic.py" not in binary_bound["excluded_files"]
    assert "src/image.py" in binary_bound["excluded_files"]


# ===========================================================================
# The class guard: a mechanical test tying _BOUND_SPECS + the
# content-filter entries to (a) every category the WALK's own code can
# emit into `skipped`, derived by reading build_inventory's own source --
# never a second hand-typed set -- and (b) every ScanConfig field the walk
# actually reads to decide an exclusion. A new bound or skip category added
# to the walk tomorrow without a matching _BOUND_SPECS entry FAILS here.
# ===========================================================================

def _walk_source():
    """Return the source of every function the inventory walk is built from.
    Logic: build_inventory itself, plus the walk and the per-file filter it
    delegates to where those exist, so the guards below read the whole walk
    whichever shape it is written in.

    @return: the functions' source joined into one text (str)
    """
    from ambitgraph import inventory
    parts = [getattr(inventory, name, None)
             for name in ("build_inventory", "read_inventory", "_admit")]
    return "\n".join(inspect.getsource(part) for part in parts if part)


def test_bound_specs_cover_every_skip_category_the_walk_can_emit():
    walk_src = _walk_source()
    # a category is emitted either straight into skipped["..."] or as the
    # category a filter returns when it refuses a file
    emitted = set(re.findall(r'skipped\[["\'](\w+)["\']\]', walk_src)) | set(
        re.findall(r'return None, None, ["\'](\w+)["\']', walk_src))
    declared = {category for _key, category, *_ in _BOUND_SPECS}
    assert emitted, "the regex found nothing -- the walk's source shape changed"
    assert emitted == declared, (
        f"a skip category is emitted by the walk with no declared bound, "
        f"or vice versa -- walk emits {emitted!r}, _BOUND_SPECS declares "
        f"{declared!r}")


def test_bound_specs_config_keys_match_every_cfg_field_the_walk_reads():
    walk_src = _walk_source()
    read_fields = set(re.findall(r"\bcfg\.(\w+)\b", walk_src))
    declared_keys = {key for key, _cat, kind, *_ in _BOUND_SPECS
                     if kind == "config-bound"}
    assert read_fields, "the regex found nothing -- the walk's source shape changed"
    assert read_fields == declared_keys, (
        f"a ScanConfig field the walk reads to decide an exclusion has no "
        f"declared bound, or vice versa -- walk reads {read_fields!r}, "
        f"_BOUND_SPECS declares {declared_keys!r}")


# ===========================================================================
# an inactive bound's description must never read
# in the ACTIVE voice ("the scan is scoped ONLY to []") -- false for a
# consumer rendering description alone with no other signal that the bound
# is off. Every conditionally-active bound states "not in force" plus
# what it WOULD do, so description alone can never print a falsehood.
# ===========================================================================

def test_inactive_bounds_describe_themselves_as_not_in_force(mini_repo, no_git):
    cfg = ScanConfig()
    cfg.skip_minified = False
    cfg.redact_secret_files = False
    cfg.exclude_dirs = []
    cfg.exclude_globs = []
    cfg.include_globs = []
    bounds = by_bound(build_inventory(mini_repo, cfg))
    for name in ("skip_minified", "redact_secret_files", "exclude_dirs",
                "exclude_globs", "include_globs"):
        b = bounds[name]
        assert b["active"] is False, name
        assert b["description"].startswith("not in force"), (
            name, b["description"])
        assert "ONLY" not in b["description"], name       # the reported case


def test_active_bounds_still_describe_the_live_exclusion(mini_repo, no_git):
    cfg = ScanConfig()
    cfg.include_globs = ["src/*"]
    bounds = by_bound(build_inventory(mini_repo, cfg))
    b = bounds["include_globs"]
    assert b["active"] is True
    assert b["description"].startswith("the scan is scoped ONLY to")
    assert not b["description"].startswith("not in force")


def test_coverage_bounds_value_matches_live_config(mini_repo, no_git):
    cfg = ScanConfig()
    cfg.max_file_bytes = 12345
    bounds = by_bound(build_inventory(mini_repo, cfg))
    assert bounds["max_file_bytes"]["value"] == 12345    # DERIVED, not hand-typed


def test_coverage_bounds_names_the_excluded_files_too_large(mini_repo, no_git):
    cfg = ScanConfig()
    cfg.max_file_bytes = 10
    bounds = by_bound(build_inventory(mini_repo, cfg))
    b = bounds["max_file_bytes"]
    assert b["active"] is True
    assert b["excluded_count"] >= 3


# ===========================================================================
# config.py::ScanConfig.exclude_dirs: the DEFAULT
# exclude_dirs (no --config at all) must keep a virtualenv out of a scan --
# so this tests the DEFAULT config path, not just a configured
# fixture. A second fixture (not mini_repo) so this stays
# independent of that fixture's own shape; a nested .venv proves the
# exclusion matches at ANY depth, the same semantics node_modules already
# gets via _walk_files'/build_inventory's `any(part in cfg.exclude_dirs for
# part in ...parts)` checks -- not a top-level-only string prefix.
# ===========================================================================

def _venv_repo(tmp_path):
    root = tmp_path / "repo"
    (root / "src").mkdir(parents=True)
    (root / "src" / "app.py").write_text("x = 1\n", encoding="utf-8")
    (root / ".venv" / "lib").mkdir(parents=True)
    (root / ".venv" / "lib" / "site.py").write_text(
        "SHOULD_BE_IGNORED = 1\n", encoding="utf-8")
    (root / "venv" / "lib").mkdir(parents=True)
    (root / "venv" / "lib" / "site.py").write_text(
        "SHOULD_BE_IGNORED = 1\n", encoding="utf-8")
    # nested, not top-level -- proves any-depth matching, not a prefix check
    (root / "src" / "service" / ".venv").mkdir(parents=True)
    (root / "src" / "service" / ".venv" / "nested.py").write_text(
        "SHOULD_BE_IGNORED = 1\n", encoding="utf-8")
    return root


def test_default_config_excludes_a_top_level_venv(tmp_path, no_git):
    root = _venv_repo(tmp_path)
    inv = build_inventory(root, ScanConfig())          # DEFAULT config
    got = paths(inv)
    assert "src/app.py" in got
    assert all(".venv" not in Path(p).parts for p in got)
    assert all("venv" not in Path(p).parts for p in got)


def test_default_config_excludes_a_nested_venv_at_any_depth(tmp_path, no_git):
    root = _venv_repo(tmp_path)
    inv = build_inventory(root, ScanConfig())          # DEFAULT config
    got = paths(inv)
    assert not any(p.startswith("src/service/.venv/") for p in got)


def test_default_config_excludes_the_ambit_control_dir(tmp_path, no_git):
    # .ambit is ambit's own control directory -- a scanned repo's
    # responsibility record and message ledger live at <repo>/.ambit/. It is
    # excluded by default like .git, at any depth, so the tool's own metadata
    # never enters the code census.
    root = tmp_path / "repo"
    (root / "src").mkdir(parents=True)
    (root / "src" / "app.py").write_text("x = 1\n", encoding="utf-8")
    (root / ".ambit").mkdir()
    (root / ".ambit" / "responsibility.jsonl").write_text(
        '{"owner": "x"}\n', encoding="utf-8")
    # a CODE file inside .ambit/ is what makes this assertion reddens-on-revert
    # rather than vacuous: a .jsonl is not a code unit regardless of the
    # exclusion, but this .py WOULD be a unit if .ambit were not excluded.
    (root / ".ambit" / "probe.py").write_text("y = 2\n", encoding="utf-8")
    # nested, not top-level -- proves any-depth matching
    (root / "src" / "svc" / ".ambit").mkdir(parents=True)
    (root / "src" / "svc" / ".ambit" / "probe.py").write_text(
        "z = 3\n", encoding="utf-8")
    inv = build_inventory(root, ScanConfig())          # DEFAULT config
    got = paths(inv)
    assert "src/app.py" in got
    assert all(".ambit" not in Path(p).parts for p in got)
    assert all(".venv" not in Path(p).parts for p in got)


def test_coverage_bounds_declares_the_default_venv_exclusion(tmp_path, no_git):
    # "declared like every other bound" means the bound's
    # own VALUE names venv/.venv -- derived from live cfg, never hand-typed,
    # the same discipline test_coverage_bounds_value_matches_live_config
    # already pins for max_file_bytes. NOT asserted here: per-file
    # attribution in `excluded_files` for this bound on the no-git walk
    # path -- that is pinned by
    # test_coverage_bounds_names_the_excluded_files_exclude_dirs_no_git_walk,
    # where _walk_files returns every file and build_inventory's own
    # `skipped["excluded_dir"]` recording loop attributes each one.
    root = _venv_repo(tmp_path)
    bounds = by_bound(build_inventory(root, ScanConfig()))
    b = bounds["exclude_dirs"]
    assert "venv" in b["value"] and ".venv" in b["value"]


def test_coverage_bounds_names_the_excluded_files_minified(mini_repo, no_git):
    bounds = by_bound(build_inventory(mini_repo, ScanConfig()))
    b = bounds["skip_minified"]
    assert b["excluded_count"] == 1
    assert b["excluded_files"] == ["src/min.js"]


def test_coverage_bounds_inactive_bound_still_declared_zero_cost(mini_repo, no_git):
    cfg = ScanConfig()
    cfg.skip_minified = False       # bound OFF -- must still appear, honestly
    bounds = by_bound(build_inventory(mini_repo, cfg))
    b = bounds["skip_minified"]
    assert b["active"] is False
    assert b["excluded_count"] == 0
    assert b["excluded_files"] == []


def test_coverage_bounds_honest_empty_when_nothing_skipped(tmp_path, no_git):
    root = tmp_path / "clean"
    root.mkdir()
    (root / "a.py").write_text("def f():\n    pass\n", encoding="utf-8")
    inv = build_inventory(root, ScanConfig())
    cb = inv["coverage_bounds"]
    assert cb["total_excluded"] == 0
    assert cb["honest_empty"] is True         # said explicitly, never just absent
    for b in cb["bounds"]:
        assert b["excluded_count"] == 0


def test_coverage_bounds_not_honest_empty_when_something_skipped(mini_repo, no_git):
    inv = build_inventory(mini_repo, ScanConfig())
    assert inv["coverage_bounds"]["honest_empty"] is False
    assert inv["coverage_bounds"]["total_excluded"] >= 1


# ===========================================================================
# The bounds count on the NO-GIT walk-fallback path: _walk_files
# (inventory.py's own candidate enumerator) must not drop an excluded-dir
# file from `candidates` BEFORE build_inventory's own skip-recording loop
# (`skipped["excluded_dir"].append(rel)`) sees it -- if it did, that
# recording line would be dead code for every walk-sourced candidate, and
# the exclude_dirs bound would report excluded_count=0 / excluded_files=[]
# on this path regardless of how many files a directory exclusion actually
# cost. "Silent truncation reads as full coverage" (coverage_bounds' own
# founding law) applies here exactly.
# mini_repo already carries a real casualty of that defect for free:
# node_modules/lib/dep.js, excluded by the DEFAULT exclude_dirs, on the
# `no_git`-forced walk path every other coverage_bounds test in this file
# already uses.
# ===========================================================================

def test_coverage_bounds_names_the_excluded_files_exclude_dirs_no_git_walk(
        mini_repo, no_git):
    bounds = by_bound(build_inventory(mini_repo, ScanConfig()))
    b = bounds["exclude_dirs"]
    assert b["active"] is True
    assert b["excluded_count"] >= 1
    assert "node_modules/lib/dep.js" in b["excluded_files"]
    assert b["excluded_count"] == len(b["excluded_files"])


# ===========================================================================
# _walk_files returning every file, unfiltered, means a NO-GIT repo with a
# real, untracked vendor tree honestly names every excluded file --
# which can be thousands of names in inventory.json on exactly the scans
# most likely to hit this path (no .git yet). Capped here, mirroring
# codelib.py's own _capped_bounds/_EXPORT_BOUND_FILES_CAP shape, ONLY on
# the no-git walk path -- the git-tracked path (test right below, and
# every other coverage_bounds test above) is never capped.
# ===========================================================================

def test_coverage_bounds_caps_excluded_files_no_git_walk_stated_remainder(
        tmp_path, no_git):
    """The 77KB-for-1-file case: a repo with exactly ONE real source file
    plus a large untracked node_modules/ tree (250 files) -- on the no-git
    walk fallback, the exclude_dirs bound names 200 of the 250 and STATES
    the remainder, never silently dropped."""
    root = tmp_path / "repo"
    (root / "node_modules" / "lib").mkdir(parents=True)
    (root / "app.py").write_text("x = 1\n", encoding="utf-8")
    n = 250
    for i in range(n):
        (root / "node_modules" / "lib" / f"dep{i}.js").write_text(
            "module.exports = 1;\n", encoding="utf-8")

    inv = build_inventory(root, ScanConfig())
    b = by_bound(inv)["exclude_dirs"]
    assert b["excluded_count"] == n                     # count always true
    assert len(b["excluded_files"]) == 200               # list capped
    assert b["excluded_files_omitted"] == n - 200


def test_coverage_bounds_no_git_cap_untouched_when_under_threshold(
        mini_repo, no_git):
    """The untouched-when-small guarantee (mirrors codelib.py's own):
    a bound under the cap carries no `excluded_files_omitted` key at
    all -- the existing exact-keyset test above stays valid unmodified."""
    bounds = by_bound(build_inventory(mini_repo, ScanConfig()))
    b = bounds["exclude_dirs"]
    assert "excluded_files_omitted" not in b
    assert b["excluded_files"] == ["node_modules/lib/dep.js"]


def test_coverage_bounds_exclude_dirs_git_path_byte_unchanged(tmp_path):
    """Characterization pin (TDD law, refactor loop): the GIT-tracked path
    (_git_files) never filtered exclude_dirs out of its own candidate list
    -- build_inventory's skip-recording loop was already the sole, correct
    mechanism there, and this test proves it stays that way, unmodified,
    once _walk_files stops doing its own separate (and un-recorded)
    filtering. A real git repo that happens to TRACK a file under a
    default-excluded dir name (unusual, but git allows it) is the exact
    shape build_inventory's own loop already handles."""
    import subprocess
    repo = tmp_path / "repo"
    (repo / "node_modules").mkdir(parents=True)
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"],
                   cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=repo, check=True)
    (repo / "node_modules" / "tracked.js").write_text(
        "module.exports = 1;\n", encoding="utf-8")
    (repo / "keep.py").write_text("x = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo, check=True)

    bounds = by_bound(build_inventory(repo, ScanConfig()))
    b = bounds["exclude_dirs"]
    assert b["excluded_files"] == ["node_modules/tracked.js"]
    assert b["excluded_count"] == 1


# carried_coverage_bounds meets whatever a reused inventory.json carries,
# including blocks no engine writes: a resume reads a file that may have been
# edited, truncated or written by a different version. A shape it cannot use
# must degrade to a statement, never to an exception -- the command line
# catches only ScanError, FileNotFoundError and ValueError, so a TypeError or
# KeyError raised here would end a resume in a traceback. The map loader
# already tolerates these shapes; this is the engine agreeing with it.
_UNUSABLE_BLOCKS = [
    [],                                        # a list where a mapping belongs
    "coverage",                                # a string
    42,                                        # a number
    {"bounds": {}},                            # bounds present but not a list
    {"bounds": [{"kind": "config-bound"}]},    # an entry with no bound name
    {"declared": False, "note": "predates declaration"},   # the unknown idiom
    # A row that NAMES its bound but carries no list, or a list that is not
    # one: the kept-row branch leaves such a row unfilled, and everything
    # downstream indexes excluded_files/excluded_count by bare subscript.
    {"bounds": [{"bound": "binary"}]},
    {"bounds": [{"bound": "binary", "excluded_files": "a.bin",
                 "excluded_count": 1}]},
    {"bounds": [{"bound": "binary", "excluded_files": ["a.bin"],
                 "excluded_count": "1"}]},
    {"bounds": [{"bound": "binary", "excluded_files": [7],
                 "excluded_count": 1}]},
]


@pytest.mark.parametrize("block", _UNUSABLE_BLOCKS)
def test_an_unusable_bounds_block_names_the_files_the_scan_did_record(block):
    """Hand the carry-forward a bounds block it cannot read, alongside skip
    detail that IS on record, and require it to name those files anyway.

    The bound values are unusable, but what the walk skipped is recorded and
    still true, so the answer is the state that says exactly that -- not the
    unknown note, which would discard a list the inventory is still carrying.
    """
    carried = carried_coverage_bounds(
        {"coverage_bounds": block, "skipped_detail": {"binary": ["a.bin"]}})
    assert carried["coverage_state"] == BOUND_VALUES_NOT_RECORDED
    assert [path for row in carried["bounds"]
            for path in row["excluded_files"]] == ["a.bin"]
    assert carried["total_excluded"] == 1
    assert carried["honest_empty"] is False


@pytest.mark.parametrize("block", _UNUSABLE_BLOCKS)
def test_an_unusable_bounds_block_with_no_skip_detail_reads_as_unknown(block):
    """Hand the carry-forward the same unreadable blocks with NO skip detail
    recorded either, and require the unknown note.

    Nothing is known here: not the bounds, not what was skipped. The unknown
    idiom is the only truthful answer, and it must arrive as a value rather
    than as a raised exception out of a resume.
    """
    carried = carried_coverage_bounds({"coverage_bounds": block})
    assert carried == unknown_coverage_bounds()


# Skip detail this engine cannot read is NOT skip detail. Dropping the
# unreadable part and carrying on with the rest leaves the refill believing
# the detail is on record: a mapped row then refills from an absence and
# reports zero -- the manufactured zero the unknown idiom exists to refuse,
# recreated one layer further in. A member that is not a path is the same
# class arriving as an exception instead of a lie.
@pytest.mark.parametrize("skipped_detail", [
    {"binary": "src/blob.js"},                      # the category is a string
    {"binary": 7},                                  # the category is a number
    {"binary": ["src/blob.js", 7]},                 # a member is not a path
    # One readable category beside a malformed one. The readable one names a
    # DIFFERENT file than the recorded row, so refilling from it is visible:
    # with the same file in both, this case would pass before and after the
    # fix and pin nothing.
    {"binary": ["other.bin"], "minified": "x"},
])
def test_skip_detail_this_engine_cannot_read_leaves_recorded_rows_standing(
        skipped_detail):
    """Hand the carry-forward a recorded block beside skip detail it cannot
    read, and require the recorded rows to survive untouched.

    With no readable detail there is nothing to refill FROM, so the recorded
    list is the only record of those files. Emptying the row and recomputing
    the totals would state a measured zero over a block that named a file --
    and reading a malformed member must not raise out of a resume either.
    """
    recorded = {"bounds": [{"bound": "binary", "kind": "content-filter",
                            "value": None, "active": True,
                            "description": "bytes that are not readable text",
                            "excluded_count": 1,
                            "excluded_files": ["src/blob.js"]}],
                "total_excluded": 1, "honest_empty": False}
    carried = carried_coverage_bounds(
        {"coverage_bounds": recorded, "skipped_detail": skipped_detail})
    assert [row["excluded_files"] for row in carried["bounds"]] == [
        ["src/blob.js"]]
    assert carried["total_excluded"] == 1
    assert carried["honest_empty"] is False
