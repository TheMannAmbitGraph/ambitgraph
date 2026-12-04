"""Map-package tests: entry points, lane colours, hostile query
parameters and source-wide guards. Every model here comes from
load.load_run over a REAL `ambitgraph scan` -- never a hand-built model,
except where a mutation of a real one is the only way to reach a rare
branch (state is documented at each such test).
"""
import http.client
import json
import re
import shutil
import sys
import threading
from pathlib import Path

import pytest

from ambit_map import load
from ambit_map import orchestrate as orch
from ambit_map import registry as reg
from ambit_map import serve as srv
from ambit_map.dialects import contract as dcontract

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _render_law as law  # noqa: E402
import _samples  # tests/_samples.py

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
#: the map_repo family, its page samples under their page names
MAP_REPO = _samples.family("map_repo")
FLASK_REPO = FIXTURES / "flask_repo"
NEXTJS_REPO = FIXTURES / "nextjs_repo"

# imported from _render_law, never re-derived here.
GOLD_HEXES = law.GOLD_HEXES

# ===========================================================================
# real-engine session fixtures
# ===========================================================================


@pytest.fixture(scope="session")
def _engine(tmp_path_factory):
    def run(repo, name):
        base = tmp_path_factory.mktemp("map_u3_" + name)
        copy_dir = base / "repo"
        shutil.copytree(repo, copy_dir)
        out = base / "out"
        p = orch.plan(str(copy_dir), out=str(out))
        result = orch.run_scan(p)
        m = load.load_run(result.run_dir)
        d = orch.run_dialects(p, result, m)
        return p, result, m, d
    return run


@pytest.fixture(scope="session")
def map_ctx(_engine):
    return _engine(MAP_REPO, "map")


@pytest.fixture(scope="session")
def flask_ctx(_engine):
    return _engine(FLASK_REPO, "flask")


@pytest.fixture(scope="session")
def nextjs_ctx(_engine):
    return _engine(NEXTJS_REPO, "nextjs")


@pytest.fixture(scope="session")
def map_model_(map_ctx):
    return map_ctx[2]


@pytest.fixture(scope="session")
def map_dialects(map_ctx):
    return map_ctx[3]


@pytest.fixture(scope="session")
def FIXED_NOW(map_model_):
    return map_model_.coverage.symbols_generated_at


# ===========================================================================
# a live server, for the hostile-input tests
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
            body = body_bytes.decode("utf-8", errors="replace")
            return resp.status, hdrs, body
        finally:
            conn.close()


@pytest.fixture(scope="session")
def served(tmp_path_factory, map_ctx):
    plan, result, m, _d = map_ctx
    httpd, state = srv.build_server(plan, result, m, port=0)
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()
    client = _Client(httpd.server_address[1])
    try:
        yield client
    finally:
        httpd.shutdown()
        httpd.server_close()
        th.join(timeout=5)


# ===========================================================================
# mutation helpers: a hostile/rare-branch case deep-copies a REAL run's own
# raw artifacts, mutates them minimally and reloads them with load.load_run,
# never a hand-built model. Mirrors test_map_graph.py's own `_run_from`/`_add_unit`
# (that file's copy is process-isolated by its own `map_run` subprocess
# fixture and must not be imported here).
# ===========================================================================


def _read_json(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def _write_json(p, data):
    Path(p).write_text(json.dumps(data), encoding="utf-8", newline="\n")


def _add_fake_unit(symbols, uid, lang="py"):
    symbols["files"].append({
        "uid": uid, "sha1": "0" * 12, "bytes": 10, "lines": 1, "lang": lang,
        "family": None, "group": uid.split("/")[0], "desc": "", "access_gate": "public",
        "route": None, "routedness": "unknown", "symbols": [],
    })


def _recompute_inbound(symbols, edges):
    uids = sorted(f["uid"] for f in symbols["files"])
    inbound = {u: 0 for u in uids}
    for e in edges.get("includes", []):
        if e.get("resolved"):
            inbound[e["target_file"]] = inbound.get(e["target_file"], 0) + 1
    for e in edges.get("references", []):
        if e.get("resolved"):
            inbound[e["target_file"]] = inbound.get(e["target_file"], 0) + 1
    for e in edges.get("calls", []):
        inbound[e["callee_unit"]] = inbound.get(e["callee_unit"], 0) + 1
    edges["inbound"] = inbound


def _clone_with_duplicate_basename(map_ctx, tmp_path_factory, real_uid):
    """A REAL map_repo run, cloned, with one extra unit added under a
    SECOND directory sharing `real_uid`'s basename -- forces a basename
    collision without ever hand-building a MapModel."""
    _plan, result, _m, _d = map_ctx
    src_run = Path(result.run_dir)
    dest = tmp_path_factory.mktemp("ambiguous") / "run"
    shutil.copytree(src_run, dest)
    sym_path = dest / "results" / "symbols.json"
    edg_path = dest / "results" / "edges.json"
    symbols = _read_json(sym_path)
    edges = _read_json(edg_path)
    basename = real_uid.rsplit("/", 1)[-1]
    dup_uid = "dup2/" + basename
    _add_fake_unit(symbols, dup_uid)
    _recompute_inbound(symbols, edges)
    _write_json(sym_path, symbols)
    _write_json(edg_path, edges)
    return load.load_run(dest), dup_uid


def _clone_with_n_units_and_tables(map_ctx, tmp_path_factory, name, n_extra_units, n_tables):
    """A REAL map_repo run, cloned, with `n_extra_units` brand-new fake
    units and `n_tables` brand-new fake tables appended to the raw
    artifacts -- for exercising the datalist caps at/over their boundary
    without ever hand-building a MapModel."""
    _plan, result, _m, _d = map_ctx
    src_run = Path(result.run_dir)
    dest = tmp_path_factory.mktemp("datalist_" + name) / "run"
    shutil.copytree(src_run, dest)
    sym_path = dest / "results" / "symbols.json"
    edg_path = dest / "results" / "edges.json"
    symbols = _read_json(sym_path)
    edges = _read_json(edg_path)
    for i in range(n_extra_units):
        _add_fake_unit(symbols, "fake/unit{0:04d}.py".format(i))
    edges.setdefault("table_index", {})
    for i in range(n_tables):
        edges["table_index"]["fake_tbl{0:04d}".format(i)] = {
            "readers": 0, "writers": 0, "ddl_owners": []}
    _recompute_inbound(symbols, edges)
    _write_json(sym_path, symbols)
    _write_json(edg_path, edges)
    return load.load_run(dest)


def _clone_with_extra_includes(map_ctx, tmp_path_factory, name, seed_uid, n):
    """A REAL map_repo run, cloned, with `n` extra resolved include edges
    from `seed_uid` to `n` brand-new fake units appended to the raw
    artifacts -- forces the seed's merged-edge count arbitrarily high
    without ever hand-building a MapModel. Returns the reloaded model."""
    _plan, result, _m, _d = map_ctx
    src_run = Path(result.run_dir)
    dest = tmp_path_factory.mktemp("cutnote_" + name) / "run"
    shutil.copytree(src_run, dest)
    sym_path = dest / "results" / "symbols.json"
    edg_path = dest / "results" / "edges.json"
    symbols = _read_json(sym_path)
    edges = _read_json(edg_path)
    for i in range(n):
        uid = "fake/{0}{1:02d}.py".format(name, i)
        _add_fake_unit(symbols, uid)
        edges.setdefault("includes", []).append(
            {"src_file": seed_uid, "target_file": uid, "kind": "static",
             "line": i + 1, "resolved": True})
    _recompute_inbound(symbols, edges)
    _write_json(sym_path, symbols)
    _write_json(edg_path, edges)
    return load.load_run(dest)


# ===========================================================================
# Seed law
# ===========================================================================


def test_resolve_entry_points_on_flask_repo_requires_create_app(flask_ctx):
    _plan, _result, m, dialects = flask_ctx
    assert "app.py" in dialects.entry_points
    assert "blueprints/__init__.py" not in dialects.entry_points


def test_resolve_entry_points_on_nextjs_repo_matches_index_and_app_glob(nextjs_ctx):
    _plan, _result, m, dialects = nextjs_ctx
    assert "pages/index.tsx" in dialects.entry_points
    assert "pages/_app.tsx" in dialects.entry_points
    assert "app/dash/page.tsx" in dialects.entry_points


def test_matches_entry_glob_star_never_crosses_slash_and_is_case_folded():
    assert dcontract.matches_entry_glob("app/*/page.tsx", "app/[locale]/page.tsx")
    assert not dcontract.matches_entry_glob("app/*/page.tsx", "app/a/b/page.tsx")
    assert dcontract.matches_entry_glob("APP.PY", "app.py")
    assert dcontract.matches_entry_glob("app.py", "app.py")
    assert not dcontract.matches_entry_glob("app.py", "src/app.py")
    assert not dcontract.matches_entry_glob(None, "app.py")


def test_entry_points_json_round_trip_and_the_absence_law():
    report = dcontract.DialectReport(entry_points=("app.py", "main.py"))
    payload = dcontract.report_to_json(report, "2026-08-26T00:00:00Z")
    back = dcontract.report_from_json(payload)
    assert back.entry_points == ("app.py", "main.py")

    payload_no_key = dict(payload)
    del payload_no_key["entry_points"]
    back2 = dcontract.report_from_json(payload_no_key)
    assert back2.entry_points == ()


# ===========================================================================
# The page
# ===========================================================================


# Same two exceptions test_map_kitdemo.py's NO_EMOJI_ALLOW / test_map_library.py's
# _EMOJI_ALLOW already carry: the block-collapse glyph (objects.block_open's
# "✕") and containment's negative-law mark ("✗ ") -- legitimate UI dingbats,
# not emoji, and both fall inside the U+2600-27BF band a bare range check
# would otherwise flag.
# imported from _render_law, never re-derived here.
_EMOJI_ALLOW = law.EMOJI_ALLOW


def _has_emoji(text):
    for ch in text:
        if ch in _EMOJI_ALLOW:
            continue
        cp = ord(ch)
        if 0x1F000 <= cp <= 0x1FAFF or 0x2600 <= cp <= 0x27BF:
            return True
    return False


# ===========================================================================
# Paint
# ===========================================================================


def test_the_four_lane_colours_are_exactly_the_reference_four():
    # A separate Routes teal, #0e7490, would sit a colour distance of 34.1
    # from include's #0f766e -- blue-channel-only, ~2.6x closer than any
    # other lane pair, invisible on thin strokes and to a colour-blind
    # reader. The hue vocabulary is spent, so route/mount SHARES the
    # structural include hue and separates on a NON-COLOUR axis, the hollow
    # arrowhead (GRAPH_LANES "hollow"); matched edges likewise take a dash
    # instead of a fifth colour.
    colours = {l["key"]: l["color"] for l in reg.GRAPH_LANES}
    assert colours == {"include": "#0f766e", "call": "#6d28d9",
                        "reference": "#4d7c0f", "table": "#64748b",
                        "route": "#0f766e"}
    for row in reg._ROWS:
        rank, key, plane, color, weight, measured = row
        if plane in colours:
            lane = next(l for l in reg.GRAPH_LANES if l["key"] == plane)
            assert color == lane["color"], (key, color, lane["color"])


# A time budget for the whole-map degree sweep over the bundled map_repo
# fixture (~10 units), scaled down from a large repository's 0.5s rather
# than lifting that figure onto a small one: re-measure it, never raise it.
DEGREE_MAP_BUDGET_SECONDS = 0.25

# A DOM stub for running the graph page's JS under node (jsexec):
# elements with parentNode, a real .cm-edge/.cm-hit pair, a link-wrapped
# group, and a #cmDesc with a real textContent.
_DOM_STUB = """
function makeEl(tag){
  return {
    tagName: tag.toUpperCase(), attrs: {}, _listeners: {}, parentNode: null,
    textContent: "",
    classList: {
      _set: {},
      add: function(c){ this._set[c] = true; },
      remove: function(c){ delete this._set[c]; },
      contains: function(c){ return !!this._set[c]; }
    },
    children: [],
    setAttribute: function(k, v){ this.attrs[k] = String(v); },
    getAttribute: function(k){ return this.attrs.hasOwnProperty(k) ? this.attrs[k] : null; },
    addEventListener: function(ev, fn){ this._listeners[ev] = this._listeners[ev] || []; this._listeners[ev].push(fn); },
    querySelector: function(sel){ if(sel === "svg") return this._svg || null; return null; },
    querySelectorAll: function(sel){ if(sel === ".cm-edge") return this._edges || []; return []; },
    scrollLeft: 0, scrollTop: 0, clientWidth: 500, clientHeight: 500
  };
}
function fire(el, ev, evt){
  var e = evt || {};
  if(!e.preventDefault) e.preventDefault = function(){ e._prevented = true; };
  (el._listeners[ev] || []).forEach(function(f){ f(e); });
  return e;
}

var box = makeEl("div");
box.attrs["class"] = "cm-canvas";
var svg = makeEl("svg");
svg.setAttribute("width", "1000");
svg.setAttribute("height", "800");
box._svg = svg;

var edge1 = makeEl("path"); edge1.attrs["class"] = "cm-edge"; edge1.setAttribute("data-line", "seed|other1");
var edge2 = makeEl("path"); edge2.attrs["class"] = "cm-edge"; edge2.setAttribute("data-line", "seed|other2");
edge2.classList.add("sel");  // pre-selected, to prove pin() clears every OTHER edge
svg._edges = [edge1, edge2];

var hit1 = makeEl("path"); hit1.classList.add("cm-hit"); hit1.parentNode = svg;
hit1.setAttribute("data-edge", "seed|other1"); hit1.setAttribute("data-story", "the hit story");

var anchor = makeEl("a");
var linkGroup = makeEl("g"); linkGroup.parentNode = anchor; anchor.parentNode = svg;

var desc = makeEl("div");

var zoomIn = makeEl("button"); zoomIn.attrs.id = "cmZoomIn";
var zoomOut = makeEl("button"); zoomOut.attrs.id = "cmZoomOut";
var zoomReset = makeEl("button"); zoomReset.attrs.id = "cmZoomReset";
var byId = {"cmZoomIn": zoomIn, "cmZoomOut": zoomOut, "cmZoomReset": zoomReset, "cmDesc": desc};
var document = {
  // querySelector's "#id" branch: GRAPH_JS looks up
  // the canvas/desc/zoom buttons through a root (document.currentScript's
  // own closest embed ancestor, or document itself) via querySelector,
  // never a bare document.getElementById -- root can be a fragment
  // element in a real browser, and only querySelector works on both a
  // document and a plain element. currentScript is undefined on this
  // stub (no real <script> parsing here), so root always resolves to
  // this document object in these tests -- matching production's own
  // single-canvas full-page fallback path exactly.
  querySelector: function(sel){
    if(sel === ".cm-canvas") return box;
    if(sel.charAt(0) === "#") return byId[sel.slice(1)] || null;
    return null;
  },
  getElementById: function(id){ return byId[id] || null; }
};
"""


# ===========================================================================
# Routes
# ===========================================================================


def test_hostile_query_params_never_traceback(served):
    # These query strings exercise the server's own hostile-input handling
    # (script tags, an oversized value, a null byte, a bad integer), not one
    # screen's, so they go to "/": route() enforces the same query-length and
    # per-value-length caps on every path before it dispatches.
    for path in ("/?u=<script>alert(1)</script>",
                 "/?u=" + "a" * 2001,
                 "/?pin=../../etc",
                 "/?t=%00",
                 "/?n=abc",
                 "/?n=-5",
                 "/?u=a&u=b"):
        status, _hdrs, body = served.get(path)
        assert status in (200, 302, 400), (path, status)
        assert "<script>alert" not in body
        assert "Traceback" not in body
        # The served document never carries a raw C0 control byte (here, NUL
        # from ?t=%00) verbatim -- valid HTTP, invalid HTML (the tokenizer
        # replaces a document NUL with U+FFFD, not an XSS, but still a
        # document reg.esc() should never produce). No C0 control other than
        # \n/\t may survive escaping.
        assert "\x00" not in body, path
        assert all(ord(ch) >= 0x20 or ch in "\n\t" for ch in body), path


# ===========================================================================
# Deletion guards
# ===========================================================================

AMBIT_MAP_DIR = ROOT / "ambit_map"


def test_no_ag_substring_anywhere_under_ambit_map_source():
    offenders = []
    for p in AMBIT_MAP_DIR.rglob("*.py"):
        if "__pycache__" in p.parts:
            continue
        text = p.read_text(encoding="utf-8")
        if "ag-" in text:
            offenders.append(str(p.relative_to(ROOT)))
    assert offenders == []


def test_no_retired_gold_hex_anywhere_under_ambit_map_source():
    # theme.py's own module docstring NAMES every retired hex, in prose,
    # to explain the ban (the one sanctioned exception): a line documenting the ban
    # necessarily lists more than one hex; a real CSS/Python usage never
    # does. That is the same distinction test_map_registry.py's own
    # `test_no_edge_kind_carries_a_retired_gold_hex` draws by checking the
    # PALETTE (`reg.EDGE_KINDS`), not raw source text.
    offenders = []
    for p in AMBIT_MAP_DIR.rglob("*.py"):
        if "__pycache__" in p.parts:
            continue
        for line in p.read_text(encoding="utf-8").splitlines():
            hits = [g for g in GOLD_HEXES if g in line]
            if len(hits) == 1:
                offenders.append((str(p.relative_to(ROOT)), hits[0], line.strip()[:80]))
    assert offenders == []


_CONST_RE = re.compile(r"^([A-Z][A-Z0-9_]*)\s*=", re.M)


def test_every_registry_constant_is_referenced_elsewhere_in_ambit_map():
    """A constant with no reader anywhere is dead weight. "Elsewhere" spans
    both the product package and the test suite: a constant left with only
    a regression test (its renderer gone, its wording still pinned by name)
    is a deliberate keep, not an orphan --
    only a constant absent from product code, every test, AND registry.py's
    own internal derivations is flagged."""
    reg_text = (AMBIT_MAP_DIR / "registry.py").read_text(encoding="utf-8")
    names = sorted(set(_CONST_RE.findall(reg_text)))
    other_text = ""
    for p in AMBIT_MAP_DIR.rglob("*.py"):
        if p.name == "registry.py" or "__pycache__" in p.parts:
            continue
        other_text += p.read_text(encoding="utf-8")
    for p in (ROOT / "tests").rglob("*.py"):
        if "__pycache__" in p.parts:
            continue
        other_text += p.read_text(encoding="utf-8")
    reg_internal_uses = reg_text
    dead = []
    for name in names:
        # a constant referenced only inside registry.py's OWN _ROWS-derived
        # machinery (EDGE_KINDS etc.) is still "used" if another module
        # ever spells reg.<name> OR the name appears as a bare token
        # elsewhere in registry.py itself building a derived structure.
        pattern = re.compile(r"\b" + re.escape(name) + r"\b")
        uses_elsewhere = len(pattern.findall(other_text)) > 0
        uses_in_registry = len(pattern.findall(reg_internal_uses)) > 1  # >1: not just its own def
        if not (uses_elsewhere or uses_in_registry):
            dead.append(name)
    assert dead == [], dead

