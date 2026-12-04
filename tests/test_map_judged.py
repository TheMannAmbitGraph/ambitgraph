"""The Layer-2 run fixture and the map registry's frozen surface.

The fixture loads as a sound model with map_repo's nine units and holds
exactly its tracked files; the --once page names no command and no temp
path; the registry's sentences and constants are byte-frozen and its
imports stay stdlib-only; orchestrate.py and cli.py carry no judged wiring.
This file carries its OWN fixtures and helpers: it imports no other test
module and not tests/conftest.py.
"""
import ast
import html
import json
import re
import shutil
import subprocess
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from ambit_map import load
from ambit_map import registry as reg
from ambit_map import orchestrate as orch
from ambit_map import serve as srv

import _samples  # tests/_samples.py

ROOT = Path(__file__).resolve().parents[1]
L2 = ROOT / "tests" / "fixtures" / "map_run_layer2"
#: the map_repo family, its page samples under their page names
FIXTURE_REPO = _samples.family("map_repo")
NOW = "2026-08-25T00:00:00Z"
# measured: len(render.encode("utf-8")) over the L2 fixture with
# the full judged plane and a two-script enrich block == 47754 bytes.
# 47754 rounded up to the next 10000 = 50000, times 3 = 150000. If this trips,
# re-measure M, round up to the next 10000, multiply by 3 -- never raise it by
# hand, never raise it without re-measuring.
PAGE_BYTES_CEILING = 150_000
JUDGED_PROBES = ("helper function", "structure_owner", "module-export-consume",
                 "entry point / consumer of helper", "high confidence",
                 "js/util.js::fmtLabel, fmtCount (module.exports)")

NINE_UIDS = (
    "app/__init__.py", "app/helpers.py", "app/main.py",
    "js/app.js", "js/util.js",
    "sql/001_init.sql",
    "web/page.jsp", "web/report.jsp", "web/shared.jsp",
)


# ---------------------------------------------------------------------------
# a tiny HTML tree for ontology checks -- a local copy of test_map_serve.py's
# _Node/_TreeBuilder/parse_tree/find_all, so this file imports no test module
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


def _text_of(node):
    out = []

    def walk(n):
        for c in n.children:
            if isinstance(c, str):
                out.append(c)
            else:
                walk(c)
    walk(node)
    return html.unescape("".join(out))


def _block_region(body, data_block_value):
    m = re.search(r'data-panel="{0}".*?(?=<section |\Z)'.format(re.escape(data_block_value)),
                   body, re.S)
    assert m, data_block_value
    return m.group(0)


def _unit_chunk(body, uid):
    marker = 'data-uid="{0}"'.format(reg.esc(uid))
    idx = body.find(marker)
    assert idx != -1, uid
    end = body.find('data-uid="', idx + len(marker))
    return body[idx:end] if end != -1 else body[idx:]


def _append(path, text):
    with Path(path).open("a", encoding="utf-8", newline="\n") as f:
        f.write(text)


# ---------------------------------------------------------------------------
# the page-diff pattern _excise implements below
# ---------------------------------------------------------------------------


def _excise(html_text, open_marker, tag):
    """From the first index of open_marker, scan forward counting "<"+tag
    opens and "</"+tag+">" closes until depth 0, and return the html with
    that whole region deleted; repeat until the marker is gone."""
    open_tok = "<" + tag
    close_tok = "</" + tag + ">"
    while True:
        start = html_text.find(open_marker)
        if start == -1:
            return html_text
        pos = start
        depth = 0
        end = None
        while True:
            next_open = html_text.find(open_tok, pos)
            next_close = html_text.find(close_tok, pos)
            if next_close == -1:
                end = len(html_text)
                break
            if next_open != -1 and next_open < next_close:
                depth += 1
                pos = next_open + len(open_tok)
            else:
                depth -= 1
                pos = next_close + len(close_tok)
                if depth == 0:
                    end = pos
                    break
        html_text = html_text[:start] + html_text[end:]


_LIB_JUDGED_OPEN = ('<details class="amgb-block amg-card" data-fold-away data-panel-frame="1" '
                     'data-amg-object="block" data-block-key="lib-judged"')


def _excise_judged(html_text):
    """Excises the judged block in WHICHEVER shape the caller's renderer
    produced: the legacy judged and enrich sections, the legacy judged
    fold, or the kit's `lib-judged` details element. Each excise is a
    no-op when its marker is absent."""
    html_text = _excise(html_text, '<section class="ag-block" data-panel="enrich">', "section")
    html_text = _excise(html_text, '<section class="ag-block" data-panel="judged">', "section")
    html_text = _excise(html_text, '<div class="ag-fold ag-judged" data-fold="judged"', "div")
    html_text = _excise(html_text, _LIB_JUDGED_OPEN, "details")
    return html_text


# ---------------------------------------------------------------------------
# fixtures: the real fixture + real-engine scan fixtures (own copies)
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def l2_model():
    m = load.load_run(L2)
    assert getattr(m, "ok", True) is True
    assert m.unit_ids == NINE_UIDS
    return m


@pytest.fixture
def mutated(tmp_path):
    """Factory: shutil.copytree(L2, tmp_path/"runN"), optionally editing
    map/draft_map.json FROM THE REAL BYTES (json.loads -> mutate ->
    json.dumps, or a raw byte splice for the unparseable case). Returns the
    run dir."""
    counter = {"n": 0}

    def _make(edit_json=None, raw_bytes=None):
        counter["n"] += 1
        run = tmp_path / "run{0}".format(counter["n"])
        shutil.copytree(L2, run)
        draft_path = run / "map" / "draft_map.json"
        if raw_bytes is not None:
            draft_path.write_bytes(raw_bytes)
        elif edit_json is not None:
            data = json.loads(draft_path.read_text(encoding="utf-8"))
            edit_json(data)
            draft_path.write_bytes(json.dumps(data).encode("utf-8"))
        return run
    return _make


@pytest.fixture(scope="session")
def fresh_run(tmp_path_factory):
    """A genuine `ambit scan` over a copy of map_repo: exit 3, pending
    scripts written, map/ empty. No subprocess-per-test: session-scoped."""
    tmp = tmp_path_factory.mktemp("map_judged_fresh")
    repo = tmp / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    out = tmp / "out"
    p = orch.plan(str(repo), out=str(out))
    result = orch.run_scan(p)
    assert result.returncode == 3
    assert (Path(result.run_dir) / "pending" / "extract.workflow.js").is_file()
    model_ = load.load_run(result.run_dir)
    assert getattr(model_, "ok", True) is True
    return SimpleNamespace(plan=p, result=result, model=model_, repo=repo)


@pytest.fixture
def fresh_state(fresh_run):
    return srv.MapState(fresh_run.plan, fresh_run.result, fresh_run.model)


# ---------------------------------------------------------------------------
# HTTP fixtures -- own copy of test_map_serve.py's live-server pattern
# ---------------------------------------------------------------------------

import http.client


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


@pytest.fixture
def watched(tmp_path):
    ctx = _boot(tmp_path)
    try:
        yield ctx
    finally:
        _shutdown(ctx)


def _harvest(ctx, hint_override=None):
    dst = Path(ctx.state.run_dir) / "map" / "draft_map.json"
    dst.parent.mkdir(parents=True, exist_ok=True)
    if hint_override is None:
        shutil.copy2(L2 / "map" / "draft_map.json", dst)
    else:
        data = json.loads((L2 / "map" / "draft_map.json").read_text(encoding="utf-8"))
        hint_override(data)
        dst.write_bytes(json.dumps(data).encode("utf-8"))


# A route() dict for a bare "/library" request with no query string, built
# by hand rather than asked of the server: "/library" is an address the
# server does not answer (serve.py's note beside _ROUTES).
_LIBRARY_R = {"active": "library", "seed": None, "n_cap": None, "pinned": None,
              "q": "", "uncap": frozenset(), "f": None, "u": None, "t": None,
              "src": None, "dst": None, "depth": None, "table_q": None,
              "fresh": False}


# ===========================================================================
# the real fixture
# ===========================================================================


def test_the_layer2_fixture_loads_as_a_sound_mapmodel_with_the_nine_map_repo_uids():
    m = load.load_run(L2)
    assert getattr(m, "ok", True) is True
    assert m.unit_ids == NINE_UIDS


def _mini_plan_and_result(run_dir):
    """A REAL orch.Plan/orch.ScanResult (never a hand-built stand-in
    class), constructed directly with minimal-but-valid field values, so
    neither orch.plan()'s config-generation machinery nor a real scan
    subprocess runs. `repo` points at `run_dir` itself -- a real, existing
    directory -- so orch.run_dialects' own build_probe() walks something
    real and degrades gracefully (no package.json et al. there), never
    raising."""
    plan = orch.Plan(repo=run_dir, out_dir=run_dir, config_path=None, generated=True,
                     exclude_dirs=(), include_ext=orch.ENGINE_DEFAULT_INCLUDE_EXT,
                     budget=orch.ENGINE_BUDGET_SECONDS)
    result = orch.ScanResult(run_dir=run_dir, returncode=0, seconds=0.01, pruned=(),
                             kept=orch.KEEP_RUNS, stdout="", stderr="", files=0,
                             census="0 files", exclude_dirs=(), fp_before=frozenset(),
                             preflight_files=0, envelope=orch.ENVELOPE_FILES)
    return plan, result


def test_the_golden_fixture_dir_carries_only_its_tracked_files():
    """Guards the golden fixture directory: a test that builds its
    Plan/ScanResult directly against the raw, checked-in L2 fixture
    directory (rather than a mutated() copy) lets orch.run_dialects()
    write real artifacts (product-dialect.json among them) straight into
    tests/fixtures/map_run_layer2/.

    Lists the fixture directory recursively and asserts the on-disk file
    set is EXACTLY `git ls-files`' own tracked set for it -- the REAL
    state, never a hand-kept list that could itself go stale. Reds
    whenever it runs after any test writes an untracked file into this
    directory, or deletes/renames a tracked one."""
    rel = "tests/fixtures/map_run_layer2"
    proc = subprocess.run(["git", "ls-files", "-z", "--", rel], cwd=str(ROOT),
                          capture_output=True, text=True, check=True,
                          encoding="utf-8", errors="replace")
    # the NUL-separated names with the folder prefix sliced off, the empty field after the final NUL skipped
    tracked = {line[len(rel) + 1:] for line in proc.stdout.split("\0") if line}
    on_disk = {p.relative_to(L2).as_posix() for p in L2.rglob("*") if p.is_file()}

    extra = on_disk - tracked
    assert not extra, (
        "tests/fixtures/map_run_layer2 carries untracked files -- a test "
        "wrote real artifacts into this CHECKED-IN golden fixture instead "
        "of a mutated() copy. Untracked: " + ", ".join(sorted(extra)))
    missing = tracked - on_disk
    assert not missing, (
        "tests/fixtures/map_run_layer2's own tracked files are missing "
        "from disk: " + ", ".join(sorted(missing)))


# ===========================================================================
# the measured voice: a snapshot of every count a page shows
# ===========================================================================


def _counts_snapshot(out):
    root = parse_tree(out)
    counts = [_text_of(n) for n in find_all(root, lambda n: "ag-block__count" in n.cls())]
    tiles = [_text_of(n) for n in find_all(root, lambda n: "ag-tile__n" in n.cls())]
    pills = [_text_of(n) for n in find_all(root, lambda n: "ag-pill" in n.cls())]
    hero_sub = [_text_of(n) for n in find_all(root, lambda n: "amg-hero__sub" in n.cls())]
    return counts, tiles, pills, hero_sub


# ===========================================================================
# --once
# ===========================================================================


def test_once_output_names_no_command_and_no_temp_path(fresh_run):
    # the --once page carries no enrich command plumbing anywhere -- no
    # absolute path, no temp path, no live `ambit harvest` command.
    out = srv.render_once(fresh_run.plan, fresh_run.result, fresh_run.model)
    assert "ambit harvest" not in out
    assert str(fresh_run.result.run_dir) not in out


# ===========================================================================
# the wall + the freeze
# ===========================================================================


_GOLDEN_EDGE_TEMPLATES = {
    "include/static": (
        "{A} pulls in {B} verbatim at include time — a static include, "
        "whose target never varies at runtime."),
    "include/import.py": (
        "{A} imports {B} — a Python import resolved to a file this scan read."),
    "include/import.js": (
        "{A} imports {B} — a JavaScript/TypeScript import resolved to a "
        "file this scan read."),
    "include/require": (
        "{A} requires {B} — a CommonJS require() resolved to a file "
        "this scan read."),
    "include/dynamic": (
        "{A} includes {B} by a path built at runtime — the target was "
        "still recoverable, but the path itself was not literal."),
    "reference/script": (
        "{A} loads {B} as a script tag — a browser-side reference, not "
        "a server-side include."),
    "calls": (
        "{A} calls {B} at {n} {site_word} — a static name binding, not a "
        "traced call."),
    "table/read": "{A} reads the {t} table.",
    "table/write": "{A} writes the {t} table.",
    "table/ddl": "{A} declares the {t} table's schema — a DDL owner.",
    "table/unknown": (
        "{A} touches SQL built as a string at line {n} — which table "
        "it reaches is not statically known."),
    "unresolved": (
        "{A} names a target this scan never read: '{raw}' — held out "
        "of the map, never invented as a node."),
    "self": (
        "{A} refers to itself — a self-edge, quarantined rather than "
        "drawn as a loop."),
    "unknown": (
        "{A} touches {B} in a way this scan's registry does not name "
        "({kind}) — shown honestly rather than guessed."),
}

_GOLDEN_CONSTANTS = {
    # reg.unit_story() composes several clauses from UNIT_STORY_LEAD and its
    # siblings, none of which names JSP/Java/Python, so no single
    # language-naming template is frozen here.
    "GREETING": ("AmbitGraph — mapped {files} file(s) ({census}) in {secs}s · "
                 "{units} unit(s) · {tables} table(s) · this command sent nothing off "
                 "your machine · http://127.0.0.1:{port}"),
    "GREETING_ONCE": ("AmbitGraph — mapped {files} file(s) ({census}) in {secs}s · "
                      "{units} unit(s) · {tables} table(s) · this command sent nothing "
                      "off your machine"),
    "MAPLLM_ASSISTANT_READ": ("your assistant read the files each stage listed and sent "
                              "them to its own model provider (DATA-FLOW.md says which)"),
    "SUPABASE_TABLE_DEFINED": (
        "{A} {verb}s Supabase table {t} through the client API — a migration in this repo "
        "defines it."),
}


def test_the_edge_sentences_and_registry_constants_are_byte_frozen():
    for key, golden in _GOLDEN_EDGE_TEMPLATES.items():
        assert reg.EDGE_KINDS[key]["outbound_template"] == golden
        assert reg.EDGE_KINDS[key]["inbound_template"] == golden
    for name, golden in _GOLDEN_CONSTANTS.items():
        assert getattr(reg, name) == golden


def test_registry_still_imports_only_stdlib_after_the_additive_section():
    # registry.py stays stdlib-only: every import it makes is one of the
    # allowed modules below.
    src = (ROOT / "ambit_map" / "registry.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    allowed_modules = {"urllib.parse", "urllib", "datetime", "contextvars",
                        "hashlib", "re", "collections"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name in allowed_modules, alias.name
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                # a relative (same-package) import is POLICED against a
                # named sibling allowlist, never merely skipped: registry.py's
                # one same-package import (`from . import langmirror as
                # langm`) is explained in its own module docstring --
                # langmirror is pure and dependency-free, so aliasing it does
                # not reintroduce the cycle risk this stdlib-only posture
                # otherwise polices.
                # Only that one, named sibling is let through; any other
                # relative import still fails this guard the same as an
                # unlisted stdlib one would.
                for alias in node.names:
                    assert alias.name in {"langmirror"}, alias.name
                continue
            assert node.module in allowed_modules, node.module
        assert not isinstance(node, ast.Call) or not (
            isinstance(node.func, ast.Name) and node.func.id in ("__import__", "eval", "exec"))


def test_orchestrate_and_cli_needed_no_wiring_edit():
    for name in ("orchestrate.py", "cli.py"):
        src = (ROOT / "ambit_map" / name).read_text(encoding="utf-8")
        for bad in ("judged", "enrich", "draft_map"):
            assert bad not in src
