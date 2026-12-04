"""A runtime CONTENT fingerprint over the executing package's own module
bytes, stamped everywhere `engine` is stamped. `__version__` can stay
unchanged while the duplication engine changes underneath it, so a
version-based guard would be false comfort. `engine_commit` is best-effort
and informational only -- it is NEVER the comparison key.
"""
import hashlib
import json
from pathlib import Path

import pytest

from ambitgraph import engine_identity
from ambitgraph.config import ScanConfig


def _write_pkg(root, files: dict):
    for rel, content in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content if isinstance(content, bytes)
                      else content.encode("utf-8"))
    return root


# ===========================================================================
# (1) fingerprint determinism
# ===========================================================================

def test_same_tree_hashed_twice_is_identical(tmp_path):
    pkg = _write_pkg(tmp_path / "pkg", {
        "__init__.py": "x = 1\n",
        "sub/mod.py": "def f():\n    return 1\n",
    })
    a = engine_identity.compute_fingerprint(pkg)
    b = engine_identity.compute_fingerprint(pkg)
    assert a == b
    assert len(a) == 64                      # full sha256 hex, never truncated
    int(a, 16)                               # actually hex


def test_one_byte_changed_in_any_module_changes_the_fingerprint(tmp_path):
    pkg = _write_pkg(tmp_path / "pkg", {
        "__init__.py": "x = 1\n",
        "sub/mod.py": "def f():\n    return 1\n",
    })
    before = engine_identity.compute_fingerprint(pkg)
    (pkg / "sub" / "mod.py").write_text("def f():\n    return 2\n",
                                        encoding="utf-8")
    after = engine_identity.compute_fingerprint(pkg)
    assert before != after


def test_crlf_copy_of_the_tree_matches_the_lf_original(tmp_path):
    lf = _write_pkg(tmp_path / "lf", {
        "__init__.py": "x = 1\ny = 2\n",
        "sub/mod.py": "def f():\n    return 1\n",
    })
    lf_fp = engine_identity.compute_fingerprint(lf)

    crlf = tmp_path / "crlf"
    for rel in ("__init__.py", "sub/mod.py"):
        src = (lf / rel).read_bytes()
        dst = crlf / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(src.replace(b"\n", b"\r\n"))
    crlf_fp = engine_identity.compute_fingerprint(crlf)
    assert crlf_fp == lf_fp


def test_pycache_contents_are_ignored(tmp_path):
    pkg = _write_pkg(tmp_path / "pkg", {"__init__.py": "x = 1\n"})
    before = engine_identity.compute_fingerprint(pkg)
    (pkg / "__pycache__").mkdir()
    # a .py file inside __pycache__ would match the *.py glob -- the
    # exclusion must be by PATH (any "__pycache__" component), not by
    # extension, or a stray decoy would silently enter the digest
    (pkg / "__pycache__" / "decoy.py").write_bytes(b"SHOULD_BE_IGNORED = 1\n")
    (pkg / "__pycache__" / "__init__.cpython-313.pyc").write_bytes(
        b"\x00\x01garbage")
    after = engine_identity.compute_fingerprint(pkg)
    assert after == before


def test_empty_directory_is_an_honest_none_not_the_empty_sha256(tmp_path):
    # an empty (or nonexistent) package_dir must never hash to the
    # empty-input sha256 constant
    # (e3b0c442...b855) -- a plausible-looking 64-hex digest
    # indistinguishable from a real one, so a sourceless/.pyc-only install
    # (or a caller passing the wrong directory) would silently read as
    # "the same instrument" as any OTHER such install, or as a totally
    # unrelated one that happened to also come up empty. Honest absence:
    # None, never a guessed digest -- the unsafe direction of this
    # module's own stated disclosure bias.
    empty = tmp_path / "empty"
    empty.mkdir()
    assert engine_identity.compute_fingerprint(empty) is None
    missing = tmp_path / "does-not-exist"
    assert engine_identity.compute_fingerprint(missing) is None


def test_unreadable_module_file_returns_none_not_a_crash(tmp_path, monkeypatch):
    # compute_fingerprint guards its own read_bytes() call -- an
    # unreadable file (permissions, an AV lock) degrades honestly
    # instead of crashing the whole scan, the same honest-absence
    # class as the compute_commit git-timeout guard above.
    pkg = _write_pkg(tmp_path / "pkg", {"a.py": "a = 1\n", "b.py": "b = 2\n"})
    real_read_bytes = Path.read_bytes

    def _flaky(self, *a, **k):
        if self.name == "b.py":
            raise PermissionError(13, "Permission denied")
        return real_read_bytes(self, *a, **k)

    monkeypatch.setattr(Path, "read_bytes", _flaky)
    assert engine_identity.compute_fingerprint(pkg) is None


def test_fingerprint_is_pinned_to_sorted_traversal_order(tmp_path):
    # nothing else pins the `sorted(...)` call in
    # compute_fingerprint -- deleting it would leave the whole suite
    # green, because every OTHER test only ever compares
    # compute_fingerprint against itself in the same (real
    # filesystem) traversal order. This
    # test builds the digest by hand in a KNOWN sorted order and a KNOWN
    # scrambled order and pins compute_fingerprint to the sorted one, so a
    # future removal of the sort is caught even when the OS traversal
    # order happens to already look sorted on this machine.
    pkg = _write_pkg(tmp_path / "pkg", {
        "a.py": "a = 1\n", "m.py": "m = 2\n", "z.py": "z = 3\n",
        "sub/a.py": "sa = 4\n",
    })
    rels = ["a.py", "m.py", "sub/a.py", "z.py"]

    def _digest(order):
        h = hashlib.sha256()
        for rel in order:
            content = (pkg / rel).read_bytes()
            relb = rel.encode("utf-8")
            h.update(len(relb).to_bytes(4, "big"))
            h.update(relb)
            h.update(len(content).to_bytes(8, "big"))
            h.update(content)
        return h.hexdigest()

    sorted_order = sorted(rels)
    scrambled = ["z.py", "a.py", "sub/a.py", "m.py"]
    assert sorted_order != scrambled, "fixture sanity: orders must differ"
    got = engine_identity.compute_fingerprint(pkg)
    assert got == _digest(sorted_order)
    assert got != _digest(scrambled)


def test_compute_commit_is_none_with_no_reachable_git(tmp_path):
    lone = tmp_path / "no-git" / "pkg"
    lone.mkdir(parents=True)
    assert engine_identity.compute_commit(lone) is None


def test_compute_commit_reads_head_of_a_real_git_checkout(tmp_path):
    import subprocess
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"],
                   cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=repo, check=True)
    (repo / "a.py").write_text("x = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "a.py"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo, check=True)
    expected = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True,
        text=True, check=True).stdout.strip()

    pkg = repo / "sub" / "pkg"
    pkg.mkdir(parents=True)
    got = engine_identity.compute_commit(pkg)          # walks UP to repo/.git
    assert got == expected
    assert len(got) == 40


def test_compute_commit_returns_none_on_git_timeout(tmp_path, monkeypatch):
    # subprocess.TimeoutExpired is a SubprocessError, not an
    # OSError -- an `except OSError` here would let a git hang
    # (timeout=5, git locked/AV-scanned/network-backed) propagate
    # out and crash the whole scan, for a field this module's own
    # docstring calls best-effort/informational.
    import subprocess as sp
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)

    def _timeout(*a, **k):
        raise sp.TimeoutExpired(cmd="git", timeout=5)

    monkeypatch.setattr(sp, "run", _timeout)
    assert engine_identity.compute_commit(repo) is None


# ===========================================================================
# (2) stamping: draft_map + duplication stats carry engine_fingerprint
# (+ engine_commit when reachable); the --baseline path copies the
# baseline's fingerprint; a fingerprint-less baseline is an honest absence.
# ===========================================================================

def test_assemble_stamps_engine_fingerprint_and_commit(monkeypatch):
    import ambitgraph.pipeline as pipeline
    monkeypatch.setattr(pipeline.engine_identity, "compute_fingerprint",
                        lambda *a, **k: "f" * 64)
    monkeypatch.setattr(pipeline.engine_identity, "compute_commit",
                        lambda *a, **k: "c" * 40)
    draft = pipeline.assemble("C:/repo", [], [], {}, None, None)
    assert draft["engine_fingerprint"] == "f" * 64
    assert draft["engine_commit"] == "c" * 40
    assert draft["engine"] == f"ambitgraph {pipeline.__version__}"  # untouched


def test_assemble_omits_engine_commit_when_git_unreachable(monkeypatch):
    import ambitgraph.pipeline as pipeline
    monkeypatch.setattr(pipeline.engine_identity, "compute_fingerprint",
                        lambda *a, **k: "f" * 64)
    monkeypatch.setattr(pipeline.engine_identity, "compute_commit",
                        lambda *a, **k: None)
    draft = pipeline.assemble("C:/repo", [], [], {}, None, None)
    assert draft["engine_fingerprint"] == "f" * 64
    assert "engine_commit" not in draft           # never a null placeholder


def test_assemble_marks_fingerprint_absent_when_engine_cannot_be_hashed(
        monkeypatch):
    # compute_fingerprint returning None
    # (honest absence) must be STAMPED, not silently swallowed into a
    # missing key -- the same explicit-absent shape already built for
    # baseline_engine_fingerprint_absent.
    import ambitgraph.pipeline as pipeline
    monkeypatch.setattr(pipeline.engine_identity, "compute_fingerprint",
                        lambda *a, **k: None)
    monkeypatch.setattr(pipeline.engine_identity, "compute_commit",
                        lambda *a, **k: None)
    draft = pipeline.assemble("C:/repo", [], [], {}, None, None)
    assert draft["engine_fingerprint"] is None
    assert draft["engine_fingerprint_absent"] is True


def test_build_duplication_stats_carry_engine_fingerprint_and_commit(
        tmp_path, monkeypatch):
    import ambitgraph.duplication as duplication
    monkeypatch.setattr(duplication.engine_identity, "compute_fingerprint",
                        lambda *a, **k: "f" * 64)
    monkeypatch.setattr(duplication.engine_identity, "compute_commit",
                        lambda *a, **k: "c" * 40)
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    units = [{"anchor": "a.py::f", "file": "a.py", "hook": "f"}]
    out = duplication.build_duplication(repo, units, ScanConfig())
    assert out["stats"]["engine_fingerprint"] == "f" * 64
    assert out["stats"]["engine_commit"] == "c" * 40


def test_build_duplication_stats_omit_engine_commit_when_unreachable(
        tmp_path, monkeypatch):
    import ambitgraph.duplication as duplication
    monkeypatch.setattr(duplication.engine_identity, "compute_fingerprint",
                        lambda *a, **k: "f" * 64)
    monkeypatch.setattr(duplication.engine_identity, "compute_commit",
                        lambda *a, **k: None)
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    units = [{"anchor": "a.py::f", "file": "a.py", "hook": "f"}]
    out = duplication.build_duplication(repo, units, ScanConfig())
    assert "engine_commit" not in out["stats"]


def test_build_duplication_stats_mark_fingerprint_absent_when_uncomputable(
        tmp_path, monkeypatch):
    import ambitgraph.duplication as duplication
    monkeypatch.setattr(duplication.engine_identity, "compute_fingerprint",
                        lambda *a, **k: None)
    monkeypatch.setattr(duplication.engine_identity, "compute_commit",
                        lambda *a, **k: None)
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    units = [{"anchor": "a.py::f", "file": "a.py", "hook": "f"}]
    out = duplication.build_duplication(repo, units, ScanConfig())
    assert out["stats"]["engine_fingerprint"] is None
    assert out["stats"]["engine_fingerprint_absent"] is True


def test_cold_scan_carries_no_baseline_fingerprint_keys(tmp_path, monkeypatch):
    import ambitgraph.duplication as duplication
    monkeypatch.setattr(duplication.engine_identity, "compute_fingerprint",
                        lambda *a, **k: "f" * 64)
    monkeypatch.setattr(duplication.engine_identity, "compute_commit",
                        lambda *a, **k: None)
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    units = [{"anchor": "a.py::f", "file": "a.py", "hook": "f"}]
    out = duplication.build_duplication(repo, units, ScanConfig())
    assert "baseline_engine_fingerprint" not in out["stats"]
    assert "baseline_engine_fingerprint_absent" not in out["stats"]


def test_baseline_engine_fingerprint_is_copied_from_the_baseline_artifact(
        tmp_path, monkeypatch):
    import ambitgraph.duplication as duplication
    monkeypatch.setattr(duplication.engine_identity, "compute_fingerprint",
                        lambda *a, **k: "n" * 64)
    monkeypatch.setattr(duplication.engine_identity, "compute_commit",
                        lambda *a, **k: None)
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    units = [{"anchor": "a.py::f", "file": "a.py", "hook": "f"}]
    baseline_dup = {"clusters": [], "stats": {
        "next_cluster_id": 1, "retired_ids": [],
        "engine_fingerprint": "o" * 64}}
    out = duplication.build_duplication(repo, units, ScanConfig(),
                                        baseline_dup=baseline_dup)
    assert out["stats"]["engine_fingerprint"] == "n" * 64       # THIS run's
    assert out["stats"]["baseline_engine_fingerprint"] == "o" * 64  # copied
    assert "baseline_engine_fingerprint_absent" not in out["stats"]


def test_draft_map_carries_the_baseline_engine_fingerprint_too(
        mini_repo, no_git, tmp_path, cfg_plain, units_fixture):
    # draft_map.json (the artifact a consumer reaches for) carries
    # baseline_engine_fingerprint /
    # baseline_engine_fingerprint_absent, as duplication.json's stats do
    # (build_duplication, above), so a reader holding draft_map.json alone
    # can answer "did the instrument change since the baseline?" -- this
    # end-to-end run through advance() (same harvest shape as
    # test_pipeline.py's test_full_walk_without_vocab_or_areas) proves both
    # keys land on the SAME artifact `engine_fingerprint` already lands on.
    from conftest import write_json

    from ambitgraph.pipeline import advance

    def cluster_result(units):
        a = [u["anchor"] for u in units]
        return {"families": [{"name": "widgets", "members": a[:2]},
                             {"name": "singletons", "members": a[2:]}]}

    def roles_result(units):
        a = [u["anchor"] for u in units]
        return {"roles": {a[0]: {"role": "structure_owner", "parent": "",
                                  "confidence": "high", "family": "widgets"}}}

    def suggest_result(units):
        return {"suggestions": {}, "missing": [], "invalid": []}

    stage_data = {
        "extract": {"units": units_fixture, "uncovered": []},
        "cluster": cluster_result(units_fixture),
        "roles": roles_result(units_fixture),
        "suggest": suggest_result(units_fixture),
    }

    def run_to_completion(out, baseline=None):
        # a config-identical, content-unchanged baseline can reuse every
        # cached stage and complete in one call -- so this drives by
        # whatever stage is actually awaited, not a fixed stage sequence
        seen = set()
        r = advance(mini_repo, cfg_plain, out, baseline=baseline)
        while r["status"] == "awaiting":
            stage = r["stage"]
            assert stage not in seen, f"stage {stage} awaited twice"
            seen.add(stage)
            write_json(out / "results" / f"{stage}.json", stage_data[stage])
            r = advance(mini_repo, cfg_plain, out, baseline=baseline)
        assert r["status"] == "complete"

    base_out = tmp_path / "base"
    run_to_completion(base_out)
    base_dup = json.loads((base_out / "results" / "duplication.json")
                          .read_text(encoding="utf-8"))
    assert "engine_fingerprint" in base_dup["stats"]

    delta_out = tmp_path / "delta"
    run_to_completion(delta_out, baseline=base_out)

    draft = json.loads((delta_out / "map" / "draft_map.json")
                       .read_text(encoding="utf-8"))
    assert draft["engine_fingerprint"] == base_dup["stats"]["engine_fingerprint"]
    assert draft["baseline_engine_fingerprint"] == \
        base_dup["stats"]["engine_fingerprint"]
    assert "baseline_engine_fingerprint_absent" not in draft


def test_fingerprint_less_baseline_is_an_honest_absence_not_a_guess(
        tmp_path, monkeypatch):
    import ambitgraph.duplication as duplication
    monkeypatch.setattr(duplication.engine_identity, "compute_fingerprint",
                        lambda *a, **k: "n" * 64)
    monkeypatch.setattr(duplication.engine_identity, "compute_commit",
                        lambda *a, **k: None)
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    units = [{"anchor": "a.py::f", "file": "a.py", "hook": "f"}]
    baseline_dup = {"clusters": [],
                    "stats": {"next_cluster_id": 1, "retired_ids": []}}
    out = duplication.build_duplication(repo, units, ScanConfig(),
                                        baseline_dup=baseline_dup)
    assert out["stats"]["baseline_engine_fingerprint"] is None
    assert out["stats"]["baseline_engine_fingerprint_absent"] is True
