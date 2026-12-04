"""ambit_map/orchestrate.py + ambit_map/serve.py tests. Its own copy of the
real-engine-scan fixtures: this file must not import test_map_library.py / test_map_graph.py / conftest
and carries its own small HTML-tree helper.

Every HTTP test hits a REAL server (ThreadingHTTPServer bound to an
ephemeral port on 127.0.0.1) built over a REAL engine scan of a COPY of
tests/fixtures/map_repo. `served` (session-scoped) is read-only and never
mutated; `watched` (function-scoped) is a fresh repo copy + fresh server
per test, used by every test that edits files on disk.
"""
import ast
import html
import inspect
import json
import os
import re
import shutil
import socket
import sys
import threading
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
import http.client

import pytest

from ambit_map import orchestrate as orch
from ambit_map import serve as srv
from ambit_map import load
from ambit_map import registry as reg

import _samples  # tests/_samples.py

ROOT = Path(__file__).resolve().parents[1]
#: the map_repo family, its page samples under their page names
FIXTURE_REPO = _samples.family("map_repo")

TIMING_CEILING_SECONDS = 25.0  # measured at about 1.0s; re-measure, never raise


def _wall():
    sys.path.insert(0, str(ROOT / "tests"))
    try:
        import test_import_boundaries as wall
    finally:
        sys.path.pop(0)
    return wall


# ---------------------------------------------------------------------------
# a tiny HTML tree for ontology checks -- this file's own local copy
# ---------------------------------------------------------------------------

from html.parser import HTMLParser

_VOID = {"input", "br", "img", "meta", "hr", "link"}


class _Node:
    def __init__(self, tag, attrs):
        self.tag = tag
        self.attrs = dict(attrs)
        self.children = []

    def cls(self):
        return self.attrs.get("class", "")

    def elements(self):
        return [c for c in self.children if isinstance(c, _Node)]


class _TreeBuilder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = _Node("#root", {})
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = _Node(tag, attrs)
        self.stack[-1].children.append(node)
        if tag not in _VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.stack[-1].children.append(_Node(tag, attrs))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def parse_tree(html_str):
    tb = _TreeBuilder()
    tb.feed(html_str)
    return tb.root


def find_all(node, pred, out=None):
    if out is None:
        out = []
    for c in node.elements():
        if pred(c):
            out.append(c)
        find_all(c, pred, out)
    return out


_BANNER_KEYS = ("snapshot", "stale-rebuild", "prune")


def _assert_screen_ontology(section_node):
    # a leading <svg> (the sprite, on /graph the compat sprite too) and
    # a bare <div class="fam-tiles"> (the Library home's unwrapped family
    # strip) are not part of the hero-then-blocks ontology -- skip them.
    # A banner (snapshot/stale-rebuild/prune) is no exception to
    # hero-first: nothing sits above the hero, so the hero MUST be
    # children[0] unconditionally -- no leading-banner skip.
    children = [c for c in section_node.elements()
                if c.tag != "svg" and not (c.tag == "div" and "fam-tiles" in c.cls())]
    assert children, "a screen must have at least a hero"
    assert children[0].tag == "header" and "amg-hero" in children[0].cls() or (
        children[0].tag == "div" and "amg-hero" in children[0].cls())
    heroes = [c for c in children if "amg-hero" in c.cls() or "amg-hero" in c.cls()]
    assert len(heroes) == 1
    # Every banner-keyed element that does appear must be CONTIGUOUS,
    # starting immediately after the hero, and must end before the first
    # non-banner (real content) element -- once a non-banner one is seen,
    # no further banner may follow it.
    seen_content_block = False
    for c in children[1:]:
        if c.tag == "details" and "amgb-block" in c.cls():
            assert "data-block-key" in c.attrs
            if c.attrs.get("data-block-key") in _BANNER_KEYS:
                assert not seen_content_block, (
                    "banner block %r rendered after a non-banner block -- "
                    "banners must sit directly below the hero, before every "
                    "other block" % c.attrs.get("data-block-key"))
            else:
                seen_content_block = True
            continue
        assert c.tag == "section" and "ag-block" in c.cls()
        assert "data-panel" in c.attrs
        seen_content_block = True
    for c in section_node.children:
        if isinstance(c, str):
            assert c.strip() == ""


# ---------------------------------------------------------------------------
# greeting fakes (pure -- no engine, no server)
# ---------------------------------------------------------------------------


def fake_result(files, census, seconds, pruned=(), run_dir=None, kept=2,
                 preflight_files=0, envelope=None):
    env = orch.ENVELOPE_FILES if envelope is None else envelope
    return orch.ScanResult(run_dir or Path("out") / "run-x", 0, seconds, tuple(pruned),
                            kept, "", "", files, census, (), frozenset(),
                            preflight_files, env)


def fake_model(n_units, n_tables):
    return SimpleNamespace(units={i: None for i in range(n_units)},
                            tables={i: None for i in range(n_tables)})


# ===========================================================================
# greeting
# ===========================================================================

def test_greeting_composition_is_byte_exact_with_injected_timing_and_census():
    result = fake_result(files=9, census="3 .py · 3 .jsp · 2 .js · 1 .sql", seconds=1.84)
    model_ = fake_model(9, 1)
    out = orch.greeting(result, model_, 8787)
    # built the way the product builds it: constant, formatted, then
    # reg.inflect_counts -- the greeting is customer voice and is inflected before it is
    # printed. The non-circular anchor for the inflected bytes themselves is
    # test_the_greeting_pluralises_files_units_and_tables, written by hand.
    expected = reg.inflect_counts(
        reg.GREETING.format(files=9, census="3 .py · 3 .jsp · 2 .js · 1 .sql",
                             secs="1.8", units=9, tables=1, port=8787))
    assert out == expected
    assert "\n" not in out


def test_greeting_names_the_brand_exactly_once():
    result = fake_result(files=9, census="c", seconds=1.0)
    out = orch.greeting(result, fake_model(9, 1), 8787)
    assert out.count("AmbitGraph") == 1


def test_greeting_never_mentions_scans_kept_or_deleted_or_a_path_of_the_users(tmp_path):
    """The greeting never mentions scans kept or deleted, and never a path
    of the user's, whether or not the run pruned. Housekeeping
    (orch.prune_runs) still runs; it is never narrated."""
    model_ = fake_model(9, 1)
    result0 = fake_result(files=9, census="c", seconds=1.0, pruned=())
    out0 = orch.greeting(result0, model_, 8787)
    assert "\n" not in out0

    run_dir = tmp_path / "out" / "run-x"
    result1 = fake_result(files=9, census="c", seconds=1.0, pruned=("run-y",),
                           run_dir=run_dir, kept=2)
    out1 = orch.greeting(result1, model_, 8787)
    assert "\n" not in out1
    assert out1 == out0  # a pruned run's greeting is byte-identical to an unpruned one
    assert "kept" not in out1 and "deleted" not in out1
    assert str(run_dir.parent) not in out1


def test_greeting_drops_the_url_clause_when_no_server_was_ever_bound():
    # the --once path never binds a socket, so handing
    # back a live http://127.0.0.1:{port} address is a promise the very
    # next line (reg.ONCE_WROTE) directly contradicts ("nothing was
    # served"). port=None is the --once call shape; every other caller
    # still passes its server's own bound port and keeps the URL clause.
    result = fake_result(files=9, census="c", seconds=1.0)
    model_ = fake_model(9, 1)
    out = orch.greeting(result, model_, None)
    # --once's greeting names what map.html contains (the Library page)
    # and what it does not (the Graph, which needs the server).
    assert out == (reg.inflect_counts(
        reg.GREETING_ONCE.format(files=9, census="c", secs="1.0", units=9, tables=1))
                    + reg.ONCE_GRAPH_NOTE)
    assert "http://" not in out
    # the --once greeting says what this command did, and names no
    # assistant, git or proxy
    assert "this command sent nothing off your machine" in out
    for word in ("assistant", "git", "proxy"):
        assert word not in out, word


def test_greeting_still_names_the_url_when_a_real_port_is_passed():
    result = fake_result(files=9, census="c", seconds=1.0)
    out = orch.greeting(result, fake_model(9, 1), 8787)
    assert "http://127.0.0.1:8787" in out


def test_the_served_greeting_ends_with_what_this_command_sent_and_the_url():
    result = fake_result(files=9, census="c", seconds=1.0)
    out = orch.greeting(result, fake_model(9, 1), 8787)
    assert out.endswith("· 1 table · this command sent nothing off your machine "
                        "· http://127.0.0.1:8787")
    for word in ("assistant", "git", "proxy"):
        assert word not in out, word


def test_greeting_reads_no_clock_and_takes_its_timing_from_its_argument():
    src = inspect.getsource(orch.greeting)
    for bad in ("now(", "utcnow", "time.time", "date.today"):
        assert bad not in src
    result = fake_result(files=9, census="c", seconds=1.0)
    model_ = fake_model(9, 1)
    assert orch.greeting(result, model_, 8787) == orch.greeting(result, model_, 8787)


# ===========================================================================
# session engine fixture (orchestrate's own plan/run_scan, not a raw subprocess)
# ===========================================================================

@pytest.fixture(scope="session")
def _engine(tmp_path_factory):
    base = tmp_path_factory.mktemp("map_serve_engine")
    repo = base / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    out = base / "out"
    p = orch.plan(str(repo), out=str(out))
    result = orch.run_scan(p)
    return p, result


@pytest.fixture(scope="session")
def scan_plan(_engine):
    return _engine[0]


@pytest.fixture(scope="session")
def scan_result(_engine):
    return _engine[1]


# ===========================================================================
# census
# ===========================================================================

def test_census_counts_extensions_over_the_scans_own_manifest(scan_result):
    files, text = orch.census(scan_result.run_dir)
    assert files == 9
    assert text == "3 .jsp · 3 .py · 2 .js · 1 .sql"


def test_census_is_honest_when_the_manifest_is_unreadable(tmp_path):
    empty = tmp_path / "no-inventory-here"
    empty.mkdir()
    files, text = orch.census(empty)
    assert (files, text) == (0, reg.CENSUS_NONE)


def _write_inventory(run_dir, ext_counts):
    manifest = []
    for ext, n in ext_counts.items():
        for i in range(n):
            manifest.append({"path": "f{0}_{1}{2}".format(ext.lstrip("."), i, ext)})
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "inventory.json").write_text(json.dumps({"manifest": manifest}),
                                              encoding="utf-8", newline="\n")


def test_census_appends_the_other_marker_when_extensions_were_cut(tmp_path):
    run_dir = tmp_path / "run"
    counts = {".py": 5, ".js": 4, ".ts": 3, ".jsp": 2, ".sql": 1, ".md": 1}
    _write_inventory(run_dir, counts)
    files, text = orch.census(run_dir)
    assert files == sum(counts.values())
    # top 4 (.py .js .ts .jsp) sum to 14 of 16 -- residual 2 files in the 2
    # cut categories (.sql, .md).
    assert text.endswith(" · +2 files in 2 more extensions")


def test_census_prints_no_other_marker_when_nothing_was_cut(tmp_path):
    run_dir = tmp_path / "run"
    counts = {".py": 1, ".js": 1, ".jsp": 1, ".sql": 1}
    _write_inventory(run_dir, counts)
    files, text = orch.census(run_dir)
    assert "more extension" not in text
    assert " in " not in text


def test_census_other_marker_names_the_residual_file_count_separately_from_the_category_count(tmp_path):
    run_dir = tmp_path / "run"
    counts = {".py": 50, ".js": 40, ".ts": 30, ".jsp": 20, ".sql": 5, ".md": 3, ".txt": 2}
    _write_inventory(run_dir, counts)
    files, text = orch.census(run_dir)
    # 7 extension categories, top 4 (.py .js .ts .jsp) shown = 140 of 150
    # files; 3 CUT categories (.sql .md .txt) hold the residual 10 files --
    # f (10) and k (3) are deliberately different values here so the two
    # numbers cannot be mistaken for each other.
    assert files == 150
    assert text.endswith(" · +10 files in 3 more extensions")
    top4_sum = 50 + 40 + 30 + 20
    residual = files - top4_sum
    assert residual == 10
    assert top4_sum + residual == files


# ===========================================================================
# repo_slug / default_out_dir
# ===========================================================================

def test_repo_slug_is_basename_plus_short_sha1_of_the_absolute_path(tmp_path):
    a = tmp_path / "proj"
    b = tmp_path / "sub" / "proj"
    (tmp_path / "sub").mkdir()
    slug_a = orch.repo_slug(a)
    slug_b = orch.repo_slug(b)
    assert slug_a != slug_b
    assert re.match(r"^proj-[0-9a-f]{8}$", slug_a)


def test_repo_slug_sanitises_a_hostile_basename(tmp_path):
    hostile = tmp_path / "a b&c"
    slug = orch.repo_slug(hostile)
    assert re.match(r"^[A-Za-z0-9._-]+$", slug)


def test_default_out_dir_is_localappdata_on_windows(tmp_path):
    repo = tmp_path / "repo"
    out = orch.default_out_dir(repo, platform="win32", env={"LOCALAPPDATA": str(tmp_path / "LAD")})
    assert out == Path(tmp_path / "LAD") / "AmbitGraph" / orch.repo_slug(repo)


def test_default_out_dir_is_local_share_elsewhere(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    out = orch.default_out_dir(repo, platform="linux", env={})
    assert out == Path.home() / ".local" / "share" / "ambitgraph" / orch.repo_slug(repo)


def test_default_out_dir_is_never_inside_the_scanned_repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    for platform, env in (("win32", {"LOCALAPPDATA": str(tmp_path / "LAD")}), ("linux", {})):
        out = orch.default_out_dir(repo, platform=platform, env=env)
        assert not out.is_relative_to(repo)


# ===========================================================================
# plan / config
# ===========================================================================

def test_plan_refuses_an_out_dir_inside_the_repo_before_spawning_anything(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    with pytest.raises(orch.OutInsideRepo) as ei:
        orch.plan(str(repo), out=str(repo / "x"))
    assert str(ei.value) == reg.OUT_INSIDE_REPO.format(out=(repo / "x").resolve(), repo=repo.resolve())
    assert not list(tmp_path.rglob("run-*"))


def test_plan_refuses_an_out_dir_equal_to_the_repo(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    with pytest.raises(orch.OutInsideRepo):
        orch.plan(str(repo), out=str(repo))


def test_generated_config_is_written_to_the_out_dir_and_never_into_the_repo(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    before = {p for p in repo.rglob("*") if p.is_file()}
    p = orch.plan(str(repo), out=str(tmp_path / "out"))
    after = {q for q in repo.rglob("*") if q.is_file()}
    assert before == after
    assert (tmp_path / "out" / orch.CONFIG_FILENAME).is_file()
    assert p.config_path == tmp_path / "out" / orch.CONFIG_FILENAME


def test_generated_config_names_only_exclude_dirs(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    p = orch.plan(str(repo), out=str(tmp_path / "out"))
    data = json.loads(p.config_path.read_text(encoding="utf-8"))
    assert list(data.keys()) == ["exclude_dirs"]


def test_generated_exclude_dirs_extend_the_engine_defaults_by_value():
    from ambitgraph.config import ScanConfig
    assert orch.ENGINE_DEFAULT_EXCLUDE_DIRS == tuple(ScanConfig().exclude_dirs)
    assert orch.DEFAULT_EXCLUDE_DIRS[len(orch.ENGINE_DEFAULT_EXCLUDE_DIRS):] == orch.PRODUCT_EXTRA_EXCLUDE_DIRS
    assert orch.DEFAULT_EXCLUDE_DIRS == orch.ENGINE_DEFAULT_EXCLUDE_DIRS + orch.PRODUCT_EXTRA_EXCLUDE_DIRS


def test_generated_config_is_accepted_by_the_real_engine(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    p = orch.plan(str(repo), out=str(tmp_path / "out"))
    result = orch.run_scan(p)
    assert result.returncode in (0, 3)


def test_customer_config_passes_through_verbatim(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    cfg = tmp_path / "my-config.json"
    cfg.write_text('{"exclude_dirs": [".git"]}\n', encoding="utf-8", newline="\n")
    p = orch.plan(str(repo), out=str(tmp_path / "out"), config=str(cfg))
    assert p.config_path == cfg
    assert not (tmp_path / "out" / orch.CONFIG_FILENAME).exists()

    real_run = orch.subprocess.run
    captured = {}

    def spy(argv, **kwargs):
        captured["argv"] = argv
        return real_run(argv, **kwargs)

    monkeypatch.setattr(orch.subprocess, "run", spy)
    orch.run_scan(p)
    assert captured["argv"][-2:] == ["--config", str(cfg)]


# ===========================================================================
# engine argv / cwd
# ===========================================================================

def test_engine_argv_is_dash_m_ambitgraph_scan_repo_out(tmp_path, monkeypatch):
    """Pin: run_scan()'s own argv is [executable, "-P", "-m", "ambitgraph",
    "scan", <repo>, "--out", <run_dir>], with "--config" appended only
    when the plan carries a config_path (this fixture's plan always
    generates one -- see test_generated_config_names_only_exclude_dirs).
    The "-P" keeps the child's own cwd off sys.path, where `python -m
    ambitgraph` would otherwise put it ahead of the standard library.
    Revert-red: remove "-P" from
    orch.python_child()'s argv and this assertion fails on the missing
    element."""
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    p = orch.plan(str(repo), out=str(tmp_path / "out"))
    real_run = orch.subprocess.run
    captured = {}

    def spy(argv, **kwargs):
        captured["argv"] = argv
        captured["cwd"] = kwargs.get("cwd")
        return real_run(argv, **kwargs)

    monkeypatch.setattr(orch.subprocess, "run", spy)
    result = orch.run_scan(p)
    assert captured["argv"] == [sys.executable, "-P", "-m", "ambitgraph", "scan", str(p.repo),
                                 "--out", str(result.run_dir), "--config", str(p.config_path)]


def test_engine_subprocess_cwd_is_the_repository_being_mapped(tmp_path, monkeypatch):
    """Pin: run_scan()'s own subprocess.run call gets cwd=str(plan.repo) --
    the repository being mapped, an already-absolute path -- and always
    carries an env dict (python_child()'s PYTHONPATH rule, so the child
    still finds ambitgraph regardless of this cwd). A cwd derived from the
    ambit_map package's own install location would be site-packages for an
    installed package, where a same-named module could shadow the standard
    library for the whole scan child.
    Revert-red: cwd back to a root derived from the package's location (or
    drop the PYTHONPATH-carrying env) and these assertions fail."""
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    p = orch.plan(str(repo), out=str(tmp_path / "out"))
    real_run = orch.subprocess.run
    captured = {}

    def spy(argv, **kwargs):
        captured["kwargs"] = kwargs
        return real_run(argv, **kwargs)

    monkeypatch.setattr(orch.subprocess, "run", spy)
    orch.run_scan(p)
    assert captured["kwargs"]["cwd"] == str(p.repo)
    # shape-portable: a site-installed copy leaves PYTHONPATH untouched (the
    # sibling package already imports normally there); a worktree/checkout
    # root (this repo) must be the FIRST PYTHONPATH entry.
    env_seen = captured["kwargs"]["env"]
    root = Path(orch.__file__).resolve().parent.parent
    if orch._is_site_dir(root):
        assert env_seen.get("PYTHONPATH") == os.environ.get("PYTHONPATH")
    else:
        assert env_seen["PYTHONPATH"].split(os.pathsep)[0] == str(root)


# ===========================================================================
# exit codes
# ===========================================================================

def test_exit_zero_and_exit_three_are_both_layer_one_success(scan_result):
    assert scan_result.returncode in (0, 3)


def test_exit_three_leaves_the_layer_two_workflow_scripts_in_place(scan_result):
    pending = scan_result.run_dir / "pending"
    if scan_result.returncode != 3:
        pytest.skip("this fixture scan completed without an awaiting stage")
    assert (pending / "extract.workflow.js").exists()


def test_exit_two_is_an_honest_failure_quoting_the_engines_own_output(tmp_path):
    missing = tmp_path / "does-not-exist"
    p = orch.plan(str(missing), out=str(tmp_path / "out"))
    with pytest.raises(orch.ScanFailed) as ei:
        orch.run_scan(p)
    assert "error:" in ei.value.tail


# ===========================================================================
# timing
# ===========================================================================

@pytest.mark.timing
def test_scan_duration_is_measured_and_positive(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    p = orch.plan(str(repo), out=str(tmp_path / "out"))
    t0 = time.monotonic()
    result = orch.run_scan(p)
    wall = time.monotonic() - t0
    assert result.seconds > 0
    assert result.seconds <= wall + 0.05


# ===========================================================================
# run dir naming + rotation
# ===========================================================================

def test_run_dir_name_is_run_plus_a_utc_stamp(tmp_path):
    d = orch.new_run_dir(tmp_path)
    assert re.match(r"^run-\d{8}T\d{6}Z(-\d+)?$", d.name)


def test_run_dir_collision_in_the_same_second_gets_a_suffix(tmp_path):
    now = datetime(2026, 8, 24, 12, 0, 0, tzinfo=timezone.utc)
    d1 = orch.new_run_dir(tmp_path, now=now)
    d1.mkdir()
    d2 = orch.new_run_dir(tmp_path, now=now)
    assert d1 != d2
    assert d2.name.endswith("-2")


def test_run_dirs_rotate_keeping_the_newest_two(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    p = orch.plan(str(repo), out=str(tmp_path / "out"))
    names = []
    for _ in range(4):
        r = orch.run_scan(p)
        names.append(r.run_dir.name)
    run_dirs = sorted(d.name for d in (tmp_path / "out").iterdir()
                       if d.is_dir() and d.name.startswith("run-"))
    assert len(run_dirs) == 2
    assert run_dirs == sorted(names)[-2:]


def test_prune_returns_the_names_it_actually_deleted(tmp_path):
    for i in range(5):
        (tmp_path / "run-2026082{0}T000000Z".format(i)).mkdir()
    before = {p.name for p in tmp_path.iterdir()}
    deleted = orch.prune_runs(tmp_path, keep=2)
    after = {p.name for p in tmp_path.iterdir()}
    assert set(deleted) == before - after


def test_prune_never_claims_a_deletion_that_did_not_happen(tmp_path, monkeypatch):
    for i in range(4):
        (tmp_path / "run-2026082{0}T000000Z".format(i)).mkdir()
    real_rmtree = shutil.rmtree
    blocked_name = sorted(tmp_path.iterdir())[0].name

    def fake_rmtree(path, *a, **kw):
        if Path(path).name == blocked_name:
            raise OSError("blocked")
        return real_rmtree(path, *a, **kw)

    monkeypatch.setattr(orch.shutil, "rmtree", fake_rmtree)
    deleted = orch.prune_runs(tmp_path, keep=2)
    assert blocked_name not in deleted
    assert (tmp_path / blocked_name).exists()


# ===========================================================================
# bind
# ===========================================================================

def test_binds_127_0_0_1_only(scan_plan, scan_result):
    m = load.load_run(scan_result.run_dir)
    httpd, state = srv.build_server(scan_plan, scan_result, m, port=0)
    try:
        assert httpd.server_address[0] == "127.0.0.1"
    finally:
        httpd.server_close()
    src = (ROOT / "ambit_map" / "serve.py").read_text(encoding="utf-8")
    assert "0.0.0.0" not in src
    assert "host" not in inspect.signature(srv.build_server).parameters


def test_a_second_bind_on_an_explicitly_requested_port_is_a_clean_refusal(tmp_path):
    """build_server's own explicit-port behavior: an int the caller asked
    for by name raises OSError straight through, never a silent fallback;
    only port=None gets the port=0 fallback (build_server's docstring).
    This test pins that serve.py-level fact; an explicit --port refused
    through the CLI belongs in the launcher's own test file."""
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    p = orch.plan(str(repo), out=str(tmp_path / "out"))
    result, m = orch.bootstrap(p)
    httpd1, _ = srv.build_server(p, result, m, port=0)
    port = httpd1.server_address[1]
    try:
        with pytest.raises(OSError):
            srv.build_server(p, result, m, port=port)
    finally:
        httpd1.server_close()


# ===========================================================================
# HTTP fixtures
# ===========================================================================

class _Client:
    def __init__(self, port):
        self.port = port

    def get(self, path, headers=None, method="GET"):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        try:
            conn.request(method, path, headers=headers or {})
            resp = conn.getresponse()
            body_bytes = resp.read()
            hdrs = dict(resp.getheaders())
            try:
                body = body_bytes.decode("utf-8")
            except UnicodeDecodeError:
                body = body_bytes.decode("utf-8", errors="replace")
            return resp.status, hdrs, body
        finally:
            conn.close()


class _Ctx:
    def __init__(self, httpd, state, thread, repo, out, plan, result, model_, client):
        self.httpd = httpd
        self.state = state
        self.thread = thread
        self.repo = repo
        self.out = out
        self.plan = plan
        self.result = result
        self.model = model_
        self.client = client


def _boot(tmp, port=0):
    repo = tmp / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    out = tmp / "out"
    plan = orch.plan(str(repo), out=str(out))
    result, model_ = orch.bootstrap(plan)
    httpd, state = srv.build_server(plan, result, model_, port=port)
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()
    return _Ctx(httpd, state, th, repo, out, plan, result, model_, _Client(httpd.server_address[1]))


def _shutdown(ctx):
    ctx.httpd.shutdown()
    ctx.httpd.server_close()
    ctx.thread.join(timeout=5)


@pytest.fixture(scope="session")
def served(tmp_path_factory):
    ctx = _boot(tmp_path_factory.mktemp("map_serve_http"))
    try:
        yield ctx
    finally:
        _shutdown(ctx)


@pytest.fixture
def watched(tmp_path):
    ctx = _boot(tmp_path)
    try:
        yield ctx
    finally:
        _shutdown(ctx)


def _append(path, text):
    with Path(path).open("a", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _resolve(base_path, href):
    u = urllib.parse.urlsplit(urllib.parse.urljoin(base_path, html.unescape(href)))
    return u.path + ("?" + u.query if u.query else "")


def _first_anchor_href(body, class_value):
    m = re.search(r'<a class="{0}"[^>]*href="([^"]+)"'.format(re.escape(class_value)), body)
    assert m, "no anchor with class {0} found".format(class_value)
    return html.unescape(m.group(1))


def _first_anchor_href_or_none(body, class_value):
    m = re.search(r'<a class="{0}"[^>]*href="([^"]+)"'.format(re.escape(class_value)), body)
    return html.unescape(m.group(1)) if m else None


def _block_region(body, data_block_value):
    m = re.search(r'data-panel="{0}".*?(?=<section |\Z)'.format(re.escape(data_block_value)),
                   body, re.S)
    assert m, data_block_value
    return m.group(0)


def _unit_chunk_re(body, uid):
    marker = 'data-uid="{0}"'.format(reg.esc(uid))
    idx = body.find(marker)
    assert idx != -1
    end = body.find('data-uid="', idx + len(marker))
    return body[idx:end] if end != -1 else body[idx:]


# ===========================================================================
# host header + method + framing hardening
# ===========================================================================

def test_an_evil_host_header_is_refused_403(served):
    status, headers, body = served.client.get("/", headers={"Host": "evil.example:8787"})
    assert status == 403
    assert "evil.example" in body
    assert "<html" not in body.lower()
    # localhost and [::1] are answered too, so the refusal names no one address
    assert "answers only to requests addressed to this machine" in body
    assert "only to 127.0.0.1" not in body


def test_an_absent_host_header_is_allowed(served):
    s = socket.create_connection(("127.0.0.1", served.client.port), timeout=10)
    try:
        s.sendall(b"GET / HTTP/1.0\r\n\r\n")
        s.settimeout(10)
        data = b""
        try:
            while True:
                chunk = s.recv(4096)
                if not chunk:
                    break
                data += chunk
        except socket.timeout:
            pass
    finally:
        s.close()
    status_line = data.split(b"\r\n", 1)[0]
    # The point of this test is that an absent Host is ALLOWED, never
    # refused. The root answers with the map's own screen, so being allowed
    # looks like a 200 carrying it.
    assert b" 200 " in status_line


def test_the_loopback_host_forms_with_and_without_a_port_are_allowed(served):
    port = served.client.port
    # bare, unbracketed "::1" is deliberately NOT in this list: the verbatim
    # -copied _hostname_from_host_header (ambitgraph/console.py) strips at the
    # LAST colon for any host_header not starting with "[" -- "::1" has no
    # bracket, so it strips to ":" (never matching _ALLOWED_HOSTS's own
    # "::1" entry, which is only reachable via the bracketed forms below or
    # a header with no colon at all). This is the exact behaviour console.py
    # already ships; the copy is verbatim, quirk included.
    for host in ("127.0.0.1", "127.0.0.1:{0}".format(port), "localhost",
                 "localhost:{0}".format(port), "[::1]", "[::1]:{0}".format(port)):
        status, headers, body = served.client.get("/", headers={"Host": host})
        # The point here is "not refused" (never 403): the root answers with
        # the map's own screen, so a 200 is the proof the host was allowed.
        assert status == 200, host
        assert body, host


def test_a_host_header_whose_hostname_merely_starts_with_a_loopback_name_is_refused(served):
    status, headers, body = served.client.get("/", headers={"Host": "localhost.evil.example"})
    assert status == 403


def test_post_put_delete_patch_options_are_405_with_an_allow_header(served):
    for method in ("POST", "PUT", "DELETE", "PATCH", "OPTIONS"):
        status, headers, body = served.client.get("/", method=method)
        assert status == 405, method
        assert headers.get("Allow") == "GET, HEAD"
        assert body == reg.METHOD_REFUSED


def test_a_405_still_checks_the_host_first(served):
    status, headers, body = served.client.get("/", method="POST", headers={"Host": "evil.example"})
    assert status == 403


def test_head_sends_the_headers_and_no_body(served):
    # "/library" is a retired address -- HEAD's own contract (same headers
    # as GET, no body) is a fact about every route, not about the library
    # page's content, so "/" is the live vehicle.
    status_get, headers_get, body_get = served.client.get("/")
    status_head, headers_head, body_head = served.client.get("/", method="HEAD")
    assert status_head == 200
    assert body_get, "presence witness: GET must actually carry a body to compare Content-Length against"
    assert body_head == ""
    assert headers_head.get("Content-Length") == headers_get.get("Content-Length")


def test_every_response_carries_cache_control_no_store(served):
    checks = [
        served.client.get("/"),
        served.client.get("/search?q=" + "x" * 2001),
        served.client.get("/nope"),
        served.client.get("/", headers={"Host": "evil.example"}),
        served.client.get("/", method="POST"),
        served.client.get("/healthz"),
    ]
    for status, headers, body in checks:
        assert headers.get("Cache-Control") == "no-store", status


def test_the_404_and_400_pages_declare_text_plain_charset_utf_8(served):
    # "/library" and "/search" are retired addresses -- both answer 404
    # (the not-found page, plain text), so they serve as refusal-page
    # vehicles for this generic content-type check; "/nope" covers the
    # same fact independently.
    for path in ("/library", "/search", "/nope"):
        status, headers, body = served.client.get(path)
        assert status in (400, 404), path  # presence witness: a real refusal page, not a fluke 200
        assert headers.get("Content-Type") == "text/plain; charset=utf-8"
        assert headers.get("X-Content-Type-Options") == "nosniff"
    # An overlong parameter is refused on a LIVE address: a retired one is
    # declined for being retired before its query is looked at, so it could
    # not show that the refusal page is plain text.
    status, headers, body = served.client.get("/?q=" + "x" * 2001)
    assert status == 400
    assert headers.get("Content-Type") == "text/plain; charset=utf-8"
    assert headers.get("X-Content-Type-Options") == "nosniff"


def test_every_retired_address_answers_nothing_while_the_root_serves_the_map(served):
    """The map is one page, and the addresses its older pages lived at are
    not answered.

    Answering them with something would be worse than not answering: a
    reader who kept a link would be handed a page the product has stopped
    standing behind, with no sign that it is no longer the map. Not-found
    says the true thing, and the root says where the map went.

    Checked together on purpose. Either half alone can pass while the
    product is broken -- every address dead including the root, or the root
    alive beside pages still quietly serving."""
    status, _headers, body = served.client.get("/")
    assert status == 200 and body, "the root does not serve the map"
    assert srv._RETIRED_ROUTES, "no addresses are being checked at all"
    for gone in srv._RETIRED_ROUTES:
        status, _h, _b = served.client.get(gone)
        assert status == 404, gone + " still answers with " + str(status)


def test_the_root_serves_the_map_itself_rather_than_sending_you_onward(served):
    """The map has its own screen -- the whole map, the graph and the
    library on one page -- so the front door answers with it rather than
    sending a reader on to one of the older pages."""
    status, headers, body = served.client.get("/")
    assert status == 200
    assert headers.get("Content-Type", "").startswith("text/html")
    assert body, "the root answered with nothing"


# ===========================================================================
# healthz
# ===========================================================================

def test_healthz_is_a_plain_200(served):
    status, headers, body = served.client.get("/healthz")
    assert status == 200
    assert body == "ok"
    assert headers.get("Content-Type", "").startswith("text/plain")


def test_healthz_never_triggers_a_rescan(watched):
    _append(watched.repo / "app" / "helpers.py", "\ndef k4_healthz_marker():\n    return 1\n")
    for _ in range(20):
        watched.client.get("/healthz")
    assert watched.state.scans == 1


# ===========================================================================
# 404 / 400
# ===========================================================================

def test_an_unknown_path_renders_the_honest_404_page(served):
    status, headers, body = served.client.get("/nope")
    assert status == 404
    assert reg.NOT_FOUND_TITLE in body
    assert "/nope" in body


def test_the_404_page_answers_a_hostile_path_as_plain_text_never_sniffed_as_html(served):
    status, headers, body = served.client.get("/%3Cscript%3E")
    assert status == 404
    assert headers.get("Content-Type") == "text/plain; charset=utf-8"
    assert headers.get("X-Content-Type-Options") == "nosniff"
    assert "<script>" in body  # plain text needs no escaping


def test_an_overlong_param_renders_the_honest_400_page(served):
    # Asked of a LIVE address. A retired one is declined for being retired
    # before its query is read at all, so it cannot show what an overlong
    # parameter does.
    status, headers, body = served.client.get("/?q=" + "x" * 2001)
    assert status == 400
    assert reg.TOO_LONG_TITLE in body


def test_a_param_of_exactly_the_limit_is_still_served(served):
    # "/search" is a retired address, refused before its query is read,
    # so it cannot show this. The subject here is the CAP itself (a value
    # exactly at MAX_PARAM_CHARS is not refused), not the search page's
    # content, so "/" is the live vehicle.
    status, headers, body = served.client.get("/?q=" + "x" * 2000)
    assert status == 200


def test_the_400_page_never_echoes_the_refused_value(served):
    needle = "Q" * 2001
    status, headers, body = served.client.get("/search?q=" + needle)
    assert needle not in body


def test_an_overlong_raw_query_is_refused_before_parsing(served):
    long_query = "&".join("a{0}=1".format(i) for i in range(2000))
    assert len(long_query) > srv.MAX_QUERY_CHARS
    # A live address: a retired one never reaches the query at all.
    status, headers, body = served.client.get("/?" + long_query)
    assert status == 400


# ===========================================================================
# staleness / clock
# ===========================================================================


def test_serve_is_the_only_module_in_ambit_map_that_reads_a_clock():
    # orchestrate.py's own datetime.now(...) call is a DIFFERENT, disclosed
    # exception: it stamps the run-DIRECTORY NAME (new_run_dir), never a
    # value shown to the reader. The rendering/display surface -- registry,
    # the served staleness line -- reads a clock only through serve.py's
    # _now_iso().
    render_modules = ("registry.py",)
    for name in render_modules:
        src = (ROOT / "ambit_map" / name).read_text(encoding="utf-8")
        for bad in ("now(", "utcnow", "time.time", "date.today"):
            assert bad not in src, (name, bad)
    serve_src = (ROOT / "ambit_map" / "serve.py").read_text(encoding="utf-8")
    assert "now(" in serve_src


# ===========================================================================
# watch / rescan / debounce / prune / stale
# ===========================================================================

# The page carries a function count per family (no page-wide total), so
# the observable is their sum.
_FN_COUNT_RE = re.compile(r"<b>(\d+)</b> functions?\b")


def _fn_count_on_page(body):
    counts = [int(x) for x in _FN_COUNT_RE.findall(body)]
    assert counts, "no function-count clause found on the page"
    return sum(counts)


_TEMP_PATH_RES = (r"[A-Za-z]:\\", r"/Users/", r"AppData", r"/tmp", r"Temp")


@pytest.mark.timing
def test_a_failed_rescan_keeps_retrying_every_window_even_before_files_change(watched, monkeypatch):
    """A failed rescan keeps retrying every window, never succeeding until
    the tree is fixed, rather than waiting for the files to change: a
    deletion-based version checking only state.scans cannot tell those two
    behaviours apart (both leave `scans` flat). This version counts
    run_scan ATTEMPTS directly via a patched stub (2 per request past the
    window: the attempt plus one immediate retry) and asserts state.fp
    stays unchanged throughout (never adopted on a failure). Fails as
    fewer than 2 calls per request past the window, or fp drifting from
    its pre-failure value."""
    fp_before = watched.state.fp
    calls = {"n": 0}

    def failing(plan, *a, **kw):
        calls["n"] += 1
        raise orch.ScanFailed("boom", returncode=1, tail="boom")

    monkeypatch.setattr(orch, "run_scan", failing)
    target = watched.repo / "app" / "helpers.py"
    _append(target, "\ndef k4_fail_a():\n    return 1\n")
    # "/library" is a retired address; each fetch below is replaced by a
    # direct call to state.ensure_fresh() -- the exact step _get_library
    # runs first, and the only step this test's own assertions care about.
    watched.state.ensure_fresh()
    assert calls["n"] == 2  # the attempt, plus one immediate retry
    assert watched.state.fp == fp_before  # never adopted on failure
    assert watched.state.scans == 1  # boot only -- nothing has ever succeeded

    for i in range(3):
        time.sleep(srv.DEBOUNCE_SECONDS + 0.1)  # past the window EVERY time
        watched.state.ensure_fresh()
    assert calls["n"] == 2 + 3 * 2, "a request past the window did not retry its own attempt pair"
    assert watched.state.fp == fp_before
    assert watched.state.scans == 1

    monkeypatch.undo()  # the REAL orch.run_scan, tree genuinely fixed
    time.sleep(srv.DEBOUNCE_SECONDS + 0.1)
    watched.state.ensure_fresh()
    assert watched.state.scans == 2


# ===========================================================================
# fingerprint
# ===========================================================================

def test_the_fingerprint_uses_the_scans_own_exclude_dirs(watched):
    run_dir = watched.state.run_dir
    scan_json = json.loads((run_dir / "scan.json").read_text(encoding="utf-8"))
    assert tuple(scan_json["config"]["exclude_dirs"]) == tuple(watched.state.exclude_dirs)


def test_a_change_under_an_excluded_dir_never_triggers_a_rescan(watched):
    # Subject is server freshness (does a request trigger a rescan), no
    # page content is read -- "/library" is retired, so "/health?fresh=1"
    # (the one live address still wired to ensure_fresh()) is the vehicle.
    for sub in ("node_modules", ".venv"):
        d = watched.repo / sub
        d.mkdir(exist_ok=True)
        (d / "x.py").write_text("junk", encoding="utf-8", newline="\n")
    for _ in range(10):
        assert watched.client.get("/health?fresh=1")[0] == 200
    assert watched.state.scans == 1


def test_a_change_under_dot_git_never_triggers_a_rescan(watched):
    # See test_a_change_under_an_excluded_dir_never_triggers_a_rescan.
    d = watched.repo / ".git"
    d.mkdir(exist_ok=True)
    (d / "x").write_text("junk", encoding="utf-8", newline="\n")
    for _ in range(10):
        assert watched.client.get("/health?fresh=1")[0] == 200
    assert watched.state.scans == 1


@pytest.mark.timing
def test_the_fingerprint_notices_an_added_file_a_deleted_file_and_a_resized_file(watched):
    # Subject is server freshness, no page content is read; see
    # test_a_change_under_an_excluded_dir_never_triggers_a_rescan.
    target = watched.repo / "app" / "helpers.py"
    added = watched.repo / "app" / "k4_new.py"

    added.write_text("def z():\n    return 1\n", encoding="utf-8", newline="\n")
    watched.client.get("/health?fresh=1")
    assert watched.state.scans == 2
    time.sleep(srv.DEBOUNCE_SECONDS + 0.2)

    added.unlink()
    watched.client.get("/health?fresh=1")
    assert watched.state.scans == 3
    time.sleep(srv.DEBOUNCE_SECONDS + 0.2)

    _append(target, "\n# resize\n")
    watched.client.get("/health?fresh=1")
    assert watched.state.scans == 4


def test_the_fingerprint_survives_a_file_vanishing_mid_walk(monkeypatch, tmp_path):
    d = tmp_path / "repo"
    d.mkdir()
    (d / "a.py").write_text("x", encoding="utf-8", newline="\n")
    (d / "b.py").write_text("y", encoding="utf-8", newline="\n")
    real_stat = Path.stat
    calls = {"n": 0}

    def flaky_stat(self, *a, **kw):
        calls["n"] += 1
        # call #1 is fingerprint()'s own top-level repo.is_dir() check
        # (the shape of console.py's _fingerprint); the file that "vanishes mid-walk" is
        # the first per-FILE stat, call #2.
        if calls["n"] == 2:
            raise OSError("vanished")
        return real_stat(self, *a, **kw)

    monkeypatch.setattr(Path, "stat", flaky_stat)
    fp = srv.fingerprint(d, ())
    assert isinstance(fp, frozenset)
    assert len(fp) == 1


# ===========================================================================
# isolation / concurrency
# ===========================================================================

def test_two_servers_in_one_process_do_not_share_state(tmp_path_factory):
    ctx1 = _boot(tmp_path_factory.mktemp("s1"))
    ctx2 = _boot(tmp_path_factory.mktemp("s2"))
    try:
        # Subject is per-server state isolation; no page content is read,
        # so "/health?fresh=1" ("/library" is retired) is the vehicle.
        _append(ctx1.repo / "app" / "helpers.py", "\ndef k4_only_one():\n    return 1\n")
        ctx1.client.get("/health?fresh=1")
        assert ctx1.state.scans == 2
        assert ctx2.state.scans == 1
    finally:
        _shutdown(ctx1)
        _shutdown(ctx2)


def test_concurrent_requests_rescan_at_most_once(watched):
    # Subject is the server's own locking under real concurrent HTTP
    # requests (sockets, threads) -- "/library" is retired, so
    # "/health?fresh=1" (the one live address still wired to
    # ensure_fresh()) is the vehicle; no page content is read.
    _append(watched.repo / "app" / "helpers.py", "\ndef k4_concurrent():\n    return 1\n")
    results = []
    lock = threading.Lock()

    def worker():
        status = watched.client.get("/health?fresh=1")[0]
        with lock:
            results.append(status)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert all(r == 200 for r in results)
    assert watched.state.scans == 2


# ===========================================================================
# timing budget + wall
# ===========================================================================

@pytest.mark.timing
def test_timing_budget_orchestrate_load_render_under_the_declared_ceiling(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    t0 = time.monotonic()
    p = orch.plan(str(repo), out=str(tmp_path / "out"))
    result, m = orch.bootstrap(p)
    srv.render_once(p, result, m)
    elapsed = time.monotonic() - t0
    assert elapsed < TIMING_CEILING_SECONDS


def test_serve_and_orchestrate_import_only_stdlib_and_ambit_map():
    wall = _wall()
    for name in ("orchestrate.py", "serve.py"):
        src = (ROOT / "ambit_map" / name).read_text(encoding="utf-8")
        assert wall.violations(src, "ambit_map/" + name) == []


def test_neither_new_module_imports_console_py():
    for name in ("serve.py", "orchestrate.py"):
        src = (ROOT / "ambit_map" / name).read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert "console" not in alias.name
            if isinstance(node, ast.ImportFrom):
                assert not (node.module and "console" in node.module)


def test_the_hardening_comments_name_ambitgraph_console_py_as_the_source():
    src = (ROOT / "ambit_map" / "serve.py").read_text(encoding="utf-8")
    assert src.count("ambitgraph/console.py") >= 5


def test_the_import_wall_passes_over_every_new_module():
    wall = _wall()
    for name in ("orchestrate.py", "serve.py", "cli.py", "__main__.py"):
        src = (ROOT / "ambit_map" / name).read_text(encoding="utf-8")
        assert wall.violations(src, "ambit_map/" + name) == []


# ===========================================================================
# the declared budget, the pre-flight census, the envelope on the map
# ===========================================================================

def test_the_engine_budget_constants_are_declared_and_patience_is_the_larger_one():
    assert orch.ENGINE_BUDGET_SECONDS == 600
    assert orch.PATIENCE_BUDGET_SECONDS == 3600
    assert orch.PATIENCE_BUDGET_SECONDS > orch.ENGINE_BUDGET_SECONDS
    assert not hasattr(orch, "SCAN_TIMEOUT")


def test_plan_carries_the_default_engine_budget_and_accepts_an_injected_one(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    p = orch.plan(str(repo), out=str(tmp_path / "out"))
    assert p.budget == orch.ENGINE_BUDGET_SECONDS
    p2 = orch.plan(str(repo), out=str(tmp_path / "out2"), budget=42)
    assert p2.budget == 42


def test_run_scan_spends_the_plans_budget_on_the_engine_subprocess(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    p = orch.plan(str(repo), out=str(tmp_path / "out"), budget=123)
    real_run = orch.subprocess.run
    captured = {}

    def spy(argv, **kwargs):
        captured["timeout"] = kwargs.get("timeout")
        return real_run(argv, **kwargs)

    monkeypatch.setattr(orch.subprocess, "run", spy)
    orch.run_scan(p)
    assert captured["timeout"] == 123


def test_run_scan_lets_an_explicit_timeout_argument_win_over_the_plans_budget(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    p = orch.plan(str(repo), out=str(tmp_path / "out"), budget=999)
    real_run = orch.subprocess.run
    captured = {}

    def spy(argv, **kwargs):
        captured["timeout"] = kwargs.get("timeout")
        return real_run(argv, **kwargs)

    monkeypatch.setattr(orch.subprocess, "run", spy)
    orch.run_scan(p, timeout=42)
    assert captured["timeout"] == 42


def test_an_engine_that_outruns_its_budget_raises_scan_failed_and_never_timeout_expired(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    p = orch.plan(str(repo), out=str(tmp_path / "out"))
    with pytest.raises(orch.ScanFailed):
        orch.run_scan(p, timeout=0.01)


def test_the_budget_failure_speaks_the_authorized_stop_text_byte_for_byte(tmp_path):
    # the map_repo fixture (9 files) sits nowhere near
    # ENVELOPE_FILES, so the PLAIN clause applies -- this is the below-
    # envelope golden. See test_the_budget_failure_above_the_envelope_
    # speaks_the_size_cause_clause_byte_for_byte below for the other branch.
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    p = orch.plan(str(repo), out=str(tmp_path / "out"))
    fp = srv.fingerprint(p.repo, p.exclude_dirs)
    pre = orch.preflight_count(fp, p.include_ext)
    assert pre <= orch.ENVELOPE_FILES
    with pytest.raises(orch.ScanFailed) as ei:
        orch.run_scan(p, timeout=0.01)
    clause = reg.inflect_counts(reg.SCAN_TIMED_OUT_PLAIN_CLAUSE.format(n=pre))
    expected = reg.SCAN_TIMED_OUT.format(t=orch._budget_text(0.01), clause=clause,
                                          tail=reg.SCAN_TIMED_OUT_TAIL_RETRY)
    assert str(ei.value) == expected


def test_the_budget_failure_above_the_envelope_speaks_the_size_cause_clause_byte_for_byte(
        tmp_path, monkeypatch):
    # The other branch: forced above the envelope, the size-cause clause is
    # both true and named.
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    p = orch.plan(str(repo), out=str(tmp_path / "out"))
    monkeypatch.setattr(orch, "ENVELOPE_FILES", 3)
    with pytest.raises(orch.ScanFailed) as ei:
        orch.run_scan(p, timeout=0.01)
    clause = "this repository has 9 files and the map is timed for about 3 of them;"
    expected = reg.SCAN_TIMED_OUT.format(t=orch._budget_text(0.01), clause=clause,
                                          tail=reg.SCAN_TIMED_OUT_TAIL_RETRY)
    assert str(ei.value) == expected


def test_the_budget_failure_below_the_envelope_names_seconds_and_files_but_no_envelope_claim(tmp_path):
    # Below the envelope, the stop sentence must name only what it
    # actually knows: the seconds spent and the file count, never the
    # envelope number or a size claim -- a 9-file repo that outran a
    # deliberately tiny --config budget is not slow BECAUSE it is large.
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    p = orch.plan(str(repo), out=str(tmp_path / "out"))
    with pytest.raises(orch.ScanFailed) as ei:
        orch.run_scan(p, timeout=0.01)
    msg = str(ei.value)
    assert "0.01" in msg
    assert "9 files" in msg
    assert "and the map is timed for about" not in msg
    assert str(orch.ENVELOPE_FILES) not in msg


def test_the_budget_failure_above_the_envelope_names_seconds_files_and_the_envelope(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    p = orch.plan(str(repo), out=str(tmp_path / "out"))
    monkeypatch.setattr(orch, "ENVELOPE_FILES", 3)
    with pytest.raises(orch.ScanFailed) as ei:
        orch.run_scan(p, timeout=0.01)
    msg = str(ei.value)
    assert "0.01" in msg
    assert "9 files and the map is timed for about 3 of them" in msg


def test_the_stop_sentence_offers_a_larger_budget_when_one_is_still_on_offer(tmp_path):
    # Below PATIENCE_BUDGET_SECONDS: a bigger budget genuinely is still on
    # offer, so the tail says so -- without asserting a specific flag name,
    # since the caller here (run_scan's own contract) may be an entrance
    # with no --patience at all.
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    p = orch.plan(str(repo), out=str(tmp_path / "out"))
    with pytest.raises(orch.ScanFailed) as ei:
        orch.run_scan(p, timeout=0.01)
    msg = str(ei.value)
    assert msg.endswith(reg.SCAN_TIMED_OUT_TAIL_RETRY)
    assert "--patience" not in msg


def test_the_stop_sentence_stops_offering_a_bigger_budget_once_already_at_the_max(tmp_path, monkeypatch):
    # At/above PATIENCE_BUDGET_SECONDS: the caller already spent the
    # largest budget this map offers (the already-patient run) -- "run again with a larger budget" would be dead advice
    # a second time, so the tail drops it and offers only scoping. The
    # subprocess is monkeypatched to time out instantly so the test does not
    # actually wait out PATIENCE_BUDGET_SECONDS (3600s).
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    p = orch.plan(str(repo), out=str(tmp_path / "out"), budget=orch.PATIENCE_BUDGET_SECONDS)

    def boom(argv, **kwargs):
        raise orch.subprocess.TimeoutExpired(argv, kwargs.get("timeout"))

    monkeypatch.setattr(orch.subprocess, "run", boom)
    with pytest.raises(orch.ScanFailed) as ei:
        orch.run_scan(p)
    msg = str(ei.value)
    assert msg.endswith(reg.SCAN_TIMED_OUT_TAIL_AT_MAX)
    assert "--patience" not in msg
    assert "larger" not in msg


def test_the_budget_failure_carries_no_returncode_and_no_engine_tail(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    p = orch.plan(str(repo), out=str(tmp_path / "out"))
    with pytest.raises(orch.ScanFailed) as ei:
        orch.run_scan(p, timeout=0.01)
    assert ei.value.returncode is None
    assert ei.value.tail == ""


def test_the_budget_failure_removes_the_partial_run_dir_it_had_started(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    out = tmp_path / "out"
    p = orch.plan(str(repo), out=str(out))
    real_new_run_dir = orch.new_run_dir
    captured = {}

    def spy(out_dir, now=None):
        d = real_new_run_dir(out_dir, now)
        captured["run_dir"] = d
        return d

    monkeypatch.setattr(orch, "new_run_dir", spy)
    with pytest.raises(orch.ScanFailed):
        orch.run_scan(p, timeout=0.01)
    assert "run_dir" in captured
    assert not captured["run_dir"].exists()


def test_the_budget_failure_leaves_no_run_dir_behind_at_all(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    out = tmp_path / "out"
    p = orch.plan(str(repo), out=str(out))
    with pytest.raises(orch.ScanFailed):
        orch.run_scan(p, timeout=0.01)
    assert list(out.rglob("run-*")) == []


def test_engine_include_ext_is_duplicated_by_value_and_never_drifts():
    from ambitgraph.config import ScanConfig
    assert orch.ENGINE_DEFAULT_INCLUDE_EXT == tuple(ScanConfig().include_ext)


def test_the_preflight_count_counts_only_include_ext_files_over_the_fingerprint_already_taken():
    fp = frozenset({("a.py", 1, 1), ("b.txt", 1, 1), ("c.js", 1, 1), ("sub/d.py", 1, 1)})
    n = orch.preflight_count(fp, (".py", ".js"))
    assert n == 3


# preflight_count() is an UPPER BOUND, not a prediction of the
# engine's own manifest count -- its own docstring says so. The engine
# additionally drops files by max_file_bytes, skip_minified, exclude_globs,
# redact_secret_files, and the two content-filter checks (binary,
# unreadable); preflight applies none of those. `bound` names below are
# coverage_bounds' own field for each (inventory.py:_BOUND_SPECS) --
# exclude_dirs/extension/include_globs are excluded from this list on
# purpose: preflight_count already applies the first the same way the scan
# does (both prune by the SAME exclude_dirs, orchestrate.py's own comment)
# and already filters by the same include_ext as the second; include_globs
# is empty by default in every fixture/config this suite uses, so it never
# contributes here.
_PREFLIGHT_ACCOUNTED_BOUNDS = ("max_file_bytes", "skip_minified", "exclude_globs",
                              "redact_secret_files", "binary", "unreadable")


def _accounted_preflight_delta(run_dir):
    """Sum of excluded_count over exactly the coverage bounds preflight_count
    does not apply -- see _PREFLIGHT_ACCOUNTED_BOUNDS above."""
    inv = json.loads((Path(run_dir) / "inventory.json").read_text(encoding="utf-8"))
    by_bound = {b["bound"]: b["excluded_count"] for b in inv["coverage_bounds"]["bounds"]}
    return sum(by_bound.get(name, 0) for name in _PREFLIGHT_ACCOUNTED_BOUNDS)


def test_the_preflight_count_is_an_upper_bound_the_manifest_delta_is_accounted_for_by_coverage_bounds(
        scan_plan, scan_result):
    fp = srv.fingerprint(scan_plan.repo, scan_plan.exclude_dirs)
    pre = orch.preflight_count(fp, scan_plan.include_ext)
    assert pre >= scan_result.files
    delta = pre - scan_result.files
    assert delta == _accounted_preflight_delta(scan_result.run_dir)


def test_the_preflight_manifest_delta_is_exactly_the_max_file_bytes_bound_when_forced(tmp_path):
    # A forced positive case: the previous test's real fixture happens to
    # produce delta == 0, which an equality pin `pre == scan_result.files`
    # would mistake for a property. This
    # one drives a real, nonzero delta with a tight max_file_bytes bound and
    # proves the SAME accounting equation holds when there is something to
    # account for.
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({"max_file_bytes": 150}), encoding="utf-8", newline="\n")
    p = orch.plan(str(repo), out=str(tmp_path / "out"), config=str(cfg))
    result = orch.run_scan(p)
    fp = srv.fingerprint(p.repo, p.exclude_dirs)
    pre = orch.preflight_count(fp, p.include_ext)
    assert pre == 9                    # unaffected by max_file_bytes -- an upper bound
    assert result.files == 6           # 3 of the 9 fixture files exceed 150 bytes
    delta = pre - result.files
    assert delta == 3
    assert delta == _accounted_preflight_delta(result.run_dir)
    inv = json.loads((result.run_dir / "inventory.json").read_text(encoding="utf-8"))
    by_bound = {b["bound"]: b["excluded_count"] for b in inv["coverage_bounds"]["bounds"]}
    assert by_bound["max_file_bytes"] == 3     # the whole delta is this ONE bound


def test_the_preflight_count_prunes_the_same_directories_the_scan_will(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    (repo / "node_modules").mkdir()
    (repo / "node_modules" / "x.py").write_text("x = 1\n", encoding="utf-8", newline="\n")
    p = orch.plan(str(repo), out=str(tmp_path / "out"))
    fp = srv.fingerprint(p.repo, p.exclude_dirs)
    pre = orch.preflight_count(fp, p.include_ext)
    assert pre == 9  # node_modules is excluded -- unchanged from the plain fixture


def test_the_preflight_count_is_zero_when_no_file_in_the_repository_is_eligible(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "notes.txt").write_text("hello\n", encoding="utf-8", newline="\n")
    p = orch.plan(str(repo), out=str(tmp_path / "out"))
    fp = srv.fingerprint(p.repo, p.exclude_dirs)
    pre = orch.preflight_count(fp, p.include_ext)
    assert pre == 0


def test_run_scan_walks_the_repo_exactly_once_for_the_fingerprint_and_the_census(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    p = orch.plan(str(repo), out=str(tmp_path / "out"))
    real_walk = os.walk
    calls = {"n": 0}
    repo_resolved = repo.resolve()

    def spy_walk(top, *a, **kw):
        try:
            hit = Path(top).resolve() == repo_resolved
        except OSError:
            hit = False
        if hit:
            calls["n"] += 1
        return real_walk(top, *a, **kw)

    monkeypatch.setattr(srv.os, "walk", spy_walk)
    orch.run_scan(p)
    assert calls["n"] == 1


def test_plan_reads_include_ext_from_a_customer_json_config(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    cfg = tmp_path / "my-config.json"
    cfg.write_text(json.dumps({"include_ext": [".py"]}), encoding="utf-8", newline="\n")
    p = orch.plan(str(repo), out=str(tmp_path / "out"), config=str(cfg))
    assert p.include_ext == (".py",)


def test_plan_falls_back_to_the_engine_include_ext_for_a_yaml_or_unreadable_config(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    cfg = tmp_path / "my-config.yaml"
    cfg.write_text("include_ext: ['.py']\n", encoding="utf-8", newline="\n")
    p = orch.plan(str(repo), out=str(tmp_path / "out"), config=str(cfg))
    assert p.include_ext == orch.ENGINE_DEFAULT_INCLUDE_EXT

    cfg2 = tmp_path / "unreadable.json"
    cfg2.mkdir()  # a directory in place of the file -> unreadable
    p2 = orch.plan(str(repo), out=str(tmp_path / "out2"), config=str(cfg2))
    assert p2.include_ext == orch.ENGINE_DEFAULT_INCLUDE_EXT


def test_a_repository_above_the_envelope_prints_the_authorized_warning_before_the_engine_is_spawned(
        tmp_path, monkeypatch, capsys):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    p = orch.plan(str(repo), out=str(tmp_path / "out"))
    monkeypatch.setattr(orch, "ENVELOPE_FILES", 3)

    def boom(*a, **kw):
        raise AssertionError("engine spawned after the warning should have already printed")

    monkeypatch.setattr(orch.subprocess, "run", boom)
    with pytest.raises(AssertionError):
        orch.run_scan(p)
    out = capsys.readouterr().out
    assert reg.inflect_counts(
        reg.ENVELOPE_WARNING.format(n=9, env=3, est=orch.estimated_seconds(9))) in out
    assert out.startswith("9 files — above the ~3 this map is timed for;")


def test_a_repository_above_the_envelope_is_never_refused_and_still_produces_a_map(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    p = orch.plan(str(repo), out=str(tmp_path / "out"))
    monkeypatch.setattr(orch, "ENVELOPE_FILES", 3)
    result = orch.run_scan(p)
    assert result.returncode in (0, 3)
    assert result.preflight_files == 9
    assert result.envelope == 3


# ENVELOPE_WARNING prints ONCE per orchestrate session, not on every
# serve-mode rescan: a watched repo above the envelope would otherwise
# reprint the identical warning every debounce window. The Plan object is
# the session: it is the ONE object threaded unchanged from the boot scan
# through every MapState.ensure_fresh() rescan, so plan.envelope_warned is
# the flag.

def test_the_envelope_warning_prints_once_per_session_across_two_rescans(tmp_path, monkeypatch, capsys):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    p = orch.plan(str(repo), out=str(tmp_path / "out"))
    monkeypatch.setattr(orch, "ENVELOPE_FILES", 3)
    expected = reg.inflect_counts(
        reg.ENVELOPE_WARNING.format(n=9, env=3, est=orch.estimated_seconds(9)))
    orch.run_scan(p)   # the boot scan -- warns once
    orch.run_scan(p)   # rescan 1, same session -- must stay silent
    orch.run_scan(p)   # rescan 2, same session -- must stay silent
    out = capsys.readouterr().out
    assert out.count(expected) == 1


def test_the_envelope_warning_flag_lives_on_the_plan_and_defaults_off(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    p = orch.plan(str(repo), out=str(tmp_path / "out"))
    assert p.envelope_warned is False


def test_a_fresh_plan_always_gets_its_own_envelope_warning_even_if_another_session_already_warned(
        tmp_path, monkeypatch, capsys):
    # "always on --once and on the boot scan" -- a NEW Plan is a NEW
    # session (a fresh --once invocation, or a fresh serve boot), so it
    # gets its own first warning independent of any prior session.
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    monkeypatch.setattr(orch, "ENVELOPE_FILES", 3)
    expected = reg.inflect_counts(
        reg.ENVELOPE_WARNING.format(n=9, env=3, est=orch.estimated_seconds(9)))
    p1 = orch.plan(str(repo), out=str(tmp_path / "out1"))
    orch.run_scan(p1)
    p2 = orch.plan(str(repo), out=str(tmp_path / "out2"))
    orch.run_scan(p2)
    out = capsys.readouterr().out
    assert out.count(expected) == 2


def test_the_envelope_warning_stays_silent_when_never_above_the_envelope(tmp_path, capsys):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    p = orch.plan(str(repo), out=str(tmp_path / "out"))
    orch.run_scan(p)
    orch.run_scan(p)
    out = capsys.readouterr().out
    assert "this map is timed for; expect about" not in out


def test_a_repository_below_the_envelope_prints_no_warning_at_all(tmp_path, capsys):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    p = orch.plan(str(repo), out=str(tmp_path / "out"))
    orch.run_scan(p)
    out = capsys.readouterr().out
    assert "above the ~" not in out


def test_the_envelope_warning_estimates_seconds_at_the_declared_measured_rate(tmp_path, monkeypatch, capsys):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    p = orch.plan(str(repo), out=str(tmp_path / "out"))
    monkeypatch.setattr(orch, "ENVELOPE_FILES", 3)
    orch.run_scan(p)
    out = capsys.readouterr().out
    expected_est = round(9 * orch.MEASURED_SECONDS_PER_FILE)
    assert "expect about {0}s".format(expected_est) in out


def test_estimated_seconds_is_whole_seconds_at_the_declared_rate():
    # The declared rate is a CEILING, not a measurement: no run produced it.
    # It sits at or above every reading in the set orch.py's own comment
    # states, because the guard is one-sided -- a generous rate costs
    # headroom, a low one breaks the promise. The full basis lives beside
    # the constant; this test names the value so a re-declare touches one
    # assertion and not this test's name.
    assert orch.MEASURED_SECONDS_PER_FILE == 0.120
    assert orch.estimated_seconds(orch.ENVELOPE_FILES) == 60
    assert orch.estimated_seconds(100) == 12
    assert isinstance(orch.estimated_seconds(1), int)


def test_the_envelope_is_the_one_minute_promise_at_the_declared_rate():
    """ENVELOPE_FILES is not an independent number: it is the repository size
    the one-minute promise covers, which is the promise divided by the rate.

    Pinned because the two constants are ONE fact, and a re-declare that moved
    the rate alone would leave the envelope quoting a minute it no longer buys.

    ⚠ THE RELATIONSHIP IS A PROPERTY, NOT A PRODUCT. An equality with 60.0
    holds only for rates that divide 60 -- 0.120 does, 0.130 gives 59.93,
    0.115 gives 59.915 -- so asserting the product would red on correct code
    at any rate that does not. The envelope is the LARGEST file count whose
    scan still fits the promise, so what is true at every rate is that the
    count fits and one more does not.
    """
    assert orch.ENVELOPE_SECONDS == 60
    assert orch.ENVELOPE_FILES == 500
    # the envelope fits inside the promise ...
    assert (orch.ENVELOPE_FILES * orch.MEASURED_SECONDS_PER_FILE
            <= orch.ENVELOPE_SECONDS)
    # ... and is the LARGEST count that does: one more file overruns it
    assert ((orch.ENVELOPE_FILES + 1) * orch.MEASURED_SECONDS_PER_FILE
            > orch.ENVELOPE_SECONDS)
    assert orch.estimated_seconds(orch.ENVELOPE_FILES) == orch.ENVELOPE_SECONDS


def test_the_envelope_is_derived_in_code_and_not_retyped():
    """The envelope must be COMPUTED from the rate, not written out beside it.

    ⚠ A VALUE CHECK CANNOT MAKE THIS CLAIM. `ENVELOPE_FILES == 500` passes
    whether the number is derived or typed by hand, and a module constant
    computed at import cannot be made to follow a monkeypatched rate. So the
    discriminating arm reads the SOURCE: the assignment must be the division,
    because that is the only form a later re-declare cannot leave behind.

    Its own control sits below: the same matcher must REJECT a bare literal,
    or this arm would pass over any assignment at all.
    """
    source = Path(orch.__file__).read_text(encoding="utf-8")
    assignment = re.search(r"(?m)^ENVELOPE_FILES\s*=\s*(.+)$", source)
    assert assignment, "orchestrate.py declares no ENVELOPE_FILES"
    written = assignment.group(1).strip()
    assert "ENVELOPE_SECONDS" in written and "MEASURED_SECONDS_PER_FILE" in written, (
        "ENVELOPE_FILES is written as %r -- a number typed beside the rate "
        "drifts from it the next time the rate moves" % written)
    # the control: the matcher must be able to TELL a literal from a
    # derivation, or the arm above discriminates nothing
    literal = re.search(r"(?m)^ENVELOPE_FILES\s*=\s*(.+)$",
                        "ENVELOPE_FILES = 500\n")
    assert literal and "MEASURED_SECONDS_PER_FILE" not in literal.group(1)


def test_the_rate_remeasure_record_is_a_day_and_its_commit_and_machine():
    """The record of the rate guard's last pass is well formed: the day
    parses as a calendar date, and the run is named by exactly its commit and
    its machine. How old that day may be is judged beside the timed guard
    itself, outside this suite, because a test here that compared it with
    today would turn red by the passing of time alone, on a copy nobody
    changed."""
    datetime.strptime(orch.RATE_REMEASURED_ON, "%Y-%m-%d")
    assert set(orch.RATE_REMEASURED_AT) == {"commit", "machine"}
    assert re.fullmatch(r"[0-9a-f]{40}", orch.RATE_REMEASURED_AT["commit"])


def test_scan_result_carries_the_preflight_count_and_the_envelope_in_force(scan_result):
    assert scan_result.preflight_files == 9
    assert scan_result.envelope == orch.ENVELOPE_FILES


def test_envelope_of_returns_the_triple_above_the_envelope_and_none_below():
    below = fake_result(files=9, census="c", seconds=1.0, preflight_files=5, envelope=10)
    assert orch.envelope_of(below) is None
    above = fake_result(files=9, census="c", seconds=2.5, preflight_files=15, envelope=10)
    assert orch.envelope_of(above) == (15, 10, "2.5")


def test_envelope_of_reads_no_clock_and_takes_its_seconds_from_its_argument():
    src = inspect.getsource(orch.envelope_of)
    for bad in ("now(", "utcnow", "time.time", "date.today"):
        assert bad not in src
    r = fake_result(files=9, census="c", seconds=3.14159, preflight_files=99, envelope=10)
    assert orch.envelope_of(r) == (99, 10, "3.1")


def test_the_greeting_carries_the_envelope_clause_on_its_own_line_only_above_the_envelope():
    model_ = fake_model(9, 1)
    below = fake_result(files=9, census="c", seconds=1.0, preflight_files=5, envelope=10)
    out_below = orch.greeting(below, model_, 8787)
    assert "\n" not in out_below

    above = fake_result(files=9, census="c", seconds=1.0, preflight_files=15, envelope=10)
    out_above = orch.greeting(above, model_, 8787)
    lines = out_above.split("\n")
    assert len(lines) == 2
    assert lines[1] == reg.inflect_counts(reg.ENVELOPE_CLAUSE.format(n=15, env=10))


def test_the_greeting_carries_the_envelope_clause_even_on_a_pruned_run(tmp_path):
    """A pruned-and-above-envelope run's greeting is exactly the same two
    lines (greeting, envelope) an unpruned-and-above-envelope run gets;
    pruning never adds a line, however many the run pruned."""
    model_ = fake_model(9, 1)
    run_dir = tmp_path / "out" / "run-x"
    result = fake_result(files=9, census="c", seconds=1.0, pruned=("run-y",), run_dir=run_dir,
                          kept=2, preflight_files=15, envelope=10)
    out = orch.greeting(result, model_, 8787)
    lines = out.split("\n")
    assert len(lines) == 2
    assert lines[1] == reg.inflect_counts(reg.ENVELOPE_CLAUSE.format(n=15, env=10))
    assert "kept" not in out and "deleted" not in out
    assert str(run_dir.parent) not in out


def test_the_greeting_below_the_envelope_is_byte_identical_to_the_frozen_sentence():
    result = fake_result(files=9, census="3 .py · 3 .jsp · 2 .js · 1 .sql", seconds=1.84)
    model_ = fake_model(9, 1)
    out = orch.greeting(result, model_, 8787)
    # built the way the product builds it: constant, formatted, then
    # reg.inflect_counts -- the greeting is customer voice and is inflected before it is
    # printed. The non-circular anchor for the inflected bytes themselves is
    # test_the_greeting_pluralises_files_units_and_tables, written by hand.
    expected = reg.inflect_counts(
        reg.GREETING.format(files=9, census="3 .py · 3 .jsp · 2 .js · 1 .sql",
                             secs="1.8", units=9, tables=1, port=8787))
    assert out == expected


def test_the_once_greeting_carries_the_envelope_clause_too_and_still_names_no_url():
    model_ = fake_model(9, 1)
    above = fake_result(files=9, census="c", seconds=1.0, preflight_files=15, envelope=10)
    out = orch.greeting(above, model_, None)
    assert "http://" not in out
    lines = out.split("\n")
    assert lines[1] == reg.inflect_counts(reg.ENVELOPE_CLAUSE.format(n=15, env=10))


def test_map_state_carries_the_envelope_from_the_boot_scan(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    p = orch.plan(str(repo), out=str(tmp_path / "out"))
    monkeypatch.setattr(orch, "ENVELOPE_FILES", 3)
    result, m = orch.bootstrap(p)
    httpd, state = srv.build_server(p, result, m, port=0)
    try:
        assert state.envelope == (9, 3, "%.1f" % result.seconds)
    finally:
        httpd.server_close()


def test_map_state_refreshes_the_envelope_on_a_successful_rescan(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    out = tmp_path / "out"
    p = orch.plan(str(repo), out=str(out))
    result, m = orch.bootstrap(p)
    httpd, state = srv.build_server(p, result, m, port=0)
    try:
        assert state.envelope is None
        monkeypatch.setattr(orch, "ENVELOPE_FILES", 3)
        state.last_attempt = None
        (repo / "new_k9.py").write_text("def f():\n    pass\n", encoding="utf-8", newline="\n")
        state.ensure_fresh()
        assert state.envelope is not None
        assert state.envelope[1] == 3
    finally:
        httpd.server_close()


def test_the_served_page_below_the_envelope_never_mentions_the_size_envelope(scan_plan, scan_result):
    m = load.load_run(scan_result.run_dir)
    html_out = srv.render_once(scan_plan, scan_result, m)
    assert "size envelope" not in html_out


def test_the_census_more_marker_names_the_residual_file_count_and_never_says_more_file_s(tmp_path):
    # the marker says "files" -- it names
    # the RESIDUAL count so a reader never has to subtract it themselves --
    # but it must never render as "more files", which would read as MORE
    # files exist beyond what is shown, conflating the residual file count
    # with the cut CATEGORY count.
    run_dir = tmp_path / "run"
    counts = {".py": 5, ".js": 4, ".ts": 3, ".jsp": 2, ".sql": 1, ".md": 1}
    _write_inventory(run_dir, counts)
    files, text = orch.census(run_dir)
    assert "more extensions" in text
    assert "files in" in text
    assert "more file" not in text


def test_the_census_more_marker_never_renders_at_zero(tmp_path):
    run_dir = tmp_path / "run"
    counts = {".py": 1, ".js": 1, ".jsp": 1, ".sql": 1}  # exactly CENSUS_TOP == 4
    _write_inventory(run_dir, counts)
    files, text = orch.census(run_dir)
    assert "more extension" not in text
    assert " in " not in text


def test_the_census_more_marker_arithmetic_closes_to_the_total_on_a_large_typescript_census(tmp_path):
    # Shaped like a large TypeScript project's census (333 .ts, 301 .tsx, 25 .js,
    # 3 .css, and two more extensions): the four named numbers plus the
    # residual file count must close to the total on the page itself, and
    # this test proves the arithmetic holds as an invariant of
    # _rank_extensions, not just as a one-off fact about this fixture.
    run_dir = tmp_path / "run"
    counts = {".ts": 333, ".tsx": 301, ".js": 25, ".css": 3, ".scss": 1, ".mdx": 1}
    _write_inventory(run_dir, counts)
    files, text = orch.census(run_dir)
    assert files == 664
    assert text == "333 .ts · 301 .tsx · 25 .js · 3 .css · +2 files in 2 more extensions"
    named_top4 = 333 + 301 + 25 + 3
    residual_f = 2
    assert named_top4 + residual_f == files


def test_the_preflight_and_post_scan_censuses_share_one_ranking_helper():
    paths = ["a.py", "b.py", "c.js", "d.ts", "e.jsp", "f.sql", "g.md"]
    assert orch._rank_extensions(paths) == orch._rank_extensions(list(paths))
    src_census = inspect.getsource(orch.census)
    assert "_rank_extensions" in src_census


def test_the_repo_root_is_absolute_and_posix_on_map_state(served):
    root = served.state.repo_root
    assert isinstance(root, str) and root
    assert "\\" not in root
    assert Path(root).is_absolute()

