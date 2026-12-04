"""ambit_map/dialects/* and the dialect wiring in orchestrate.py, serve.py,
library.py, registry.py, graph.py and page.py.

Its own copy of the real-engine-scan fixtures, by the map test files' own rule: this
file must not import test_map_library.py / test_map_graph.py / test_map_
serve.py / conftest.py and carries its own small helpers. Real subprocess
engine scans (flask_repo and map_repo) are session-scoped; hostile/
synthetic pack-level tests build a tiny fake model directly (SimpleNamespace
with a `.units` mapping) since the packs' own join law needs nothing more
than "is this uid one the model carries".
"""
import ast
import dataclasses
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from ambit_map import orchestrate as orch
from ambit_map import serve as srv
from ambit_map import load, model
from ambit_map import registry as reg
from ambit_map.dialects import contract
from ambit_map.dialects import flask_pack, fastapi_pack, express_pack
from ambit_map.dialects import nextjs_pack, supabase_pack

import _samples  # tests/_samples.py

ROOT = Path(__file__).resolve().parents[1]
FLASK_REPO = ROOT / "tests" / "fixtures" / "flask_repo"
#: the map_repo family, its page samples under their page names
MAP_REPO = _samples.family("map_repo")
NEXTJS_REPO = ROOT / "tests" / "fixtures" / "nextjs_repo"
SUPABASE_REPO = ROOT / "tests" / "fixtures" / "supabase_repo"
#: the dialects family, its sample that is not Python under its .py name
DIALECT_FIXTURES = _samples.family("dialects")
MONOREPO_REPO = ROOT / "tests" / "fixtures" / "monorepo_repo"

TIMING_CEILING_SECONDS = 25.0  # measured well under 5s; re-measure, never raise


def _wall():
    sys.path.insert(0, str(ROOT / "tests"))
    try:
        import test_import_boundaries as wall
    finally:
        sys.path.pop(0)
    return wall


def _fake_model(uids):
    return SimpleNamespace(units={u: object() for u in uids})


def _read(path):
    return (DIALECT_FIXTURES / path).read_text(encoding="utf-8")


def _extract_one(pack, path, uid=None):
    uid = uid or Path(path).name
    text = _read(path)
    return pack.extract([(uid, text)], _fake_model([uid])), uid


# ===========================================================================
# Real-engine session fixtures
# ===========================================================================

@pytest.fixture(scope="session")
def _flask_engine(tmp_path_factory):
    base = tmp_path_factory.mktemp("map_dialects_flask")
    repo = base / "repo"
    shutil.copytree(FLASK_REPO, repo)
    out = base / "out"
    p = orch.plan(str(repo), out=str(out))
    result = orch.run_scan(p)
    return p, result


@pytest.fixture(scope="session")
def flask_plan(_flask_engine):
    return _flask_engine[0]


@pytest.fixture(scope="session")
def flask_result(_flask_engine):
    return _flask_engine[1]


@pytest.fixture(scope="session")
def flask_model_(flask_result):
    m = load.load_run(flask_result.run_dir)
    assert isinstance(m, model.MapModel), m
    return m


@pytest.fixture(scope="session")
def flask_dialects(flask_plan, flask_result, flask_model_):
    return orch.run_dialects(flask_plan, flask_result, flask_model_)


# A self-hosting-library shape -- root pyproject.toml declares
# the PROJECT itself (name="Flask", no dependency on flask), a nested
# examples/demo/ subtree is the only manifest that actually DEPENDS on
# flask, and decoy_appctx.py in the fixture's tests folder sits OUTSIDE every such subtree using the
# identical @app.route(...) decorator syntax on a throwaway app -- the
# shape in which a whole-repo read would count a library's own test suite
# as its routes.
FLASK_EXAMPLES_REPO = ROOT / "tests" / "fixtures" / "flask_examples_repo"


@pytest.fixture(scope="session")
def _flask_examples_engine(tmp_path_factory):
    base = tmp_path_factory.mktemp("map_dialects_flask_examples")
    repo = base / "repo"
    shutil.copytree(FLASK_EXAMPLES_REPO, repo)
    out = base / "out"
    p = orch.plan(str(repo), out=str(out))
    result = orch.run_scan(p)
    return p, result


@pytest.fixture(scope="session")
def flask_examples_plan(_flask_examples_engine):
    return _flask_examples_engine[0]


@pytest.fixture(scope="session")
def flask_examples_result(_flask_examples_engine):
    return _flask_examples_engine[1]


@pytest.fixture(scope="session")
def flask_examples_model_(flask_examples_result):
    m = load.load_run(flask_examples_result.run_dir)
    assert isinstance(m, model.MapModel), m
    return m


@pytest.fixture(scope="session")
def flask_examples_dialects(flask_examples_plan, flask_examples_result, flask_examples_model_):
    return orch.run_dialects(flask_examples_plan, flask_examples_result, flask_examples_model_)


@pytest.fixture(scope="session")
def _map_engine(tmp_path_factory):
    base = tmp_path_factory.mktemp("map_dialects_maprepo")
    repo = base / "repo"
    shutil.copytree(MAP_REPO, repo)
    out = base / "out"
    p = orch.plan(str(repo), out=str(out))
    result = orch.run_scan(p)
    return p, result


@pytest.fixture(scope="session")
def map_plan(_map_engine):
    return _map_engine[0]


@pytest.fixture(scope="session")
def map_result(_map_engine):
    return _map_engine[1]


@pytest.fixture(scope="session")
def map_model_(map_result):
    return load.load_run(map_result.run_dir)


# ===========================================================================
# dialects/__init__.py -- house stub law
# ===========================================================================

def test_dialects_init_is_a_docstring_only_stub_with_no_imports():
    path = ROOT / "ambit_map" / "dialects" / "__init__.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    assert len(tree.body) == 1
    node = tree.body[0]
    assert isinstance(node, ast.Expr)
    assert isinstance(node.value, ast.Constant)
    assert isinstance(node.value.value, str)
    for n in ast.walk(tree):
        assert not isinstance(n, (ast.Import, ast.ImportFrom))


# ===========================================================================
# The wall over the dialects subpackage
# ===========================================================================

def test_the_wall_still_holds_over_the_dialects_subpackage():
    wall = _wall()
    dialects_dir = ROOT / "ambit_map" / "dialects"
    # rglob, not glob: a top-level-only glob would let a future nested
    # subpackage (e.g. a helpers package inside the dialects folder) escape every
    # purity guard in this section silently.
    files = sorted(p.relative_to(ROOT).as_posix() for p in dialects_dir.rglob("*.py"))
    for name in ("contract.py", "flask_pack.py", "fastapi_pack.py", "express_pack.py"):
        assert any(f.endswith(name) for f in files), files
    all_violations = []
    for rel in files:
        source = (ROOT / rel).read_text(encoding="utf-8")
        all_violations.extend(wall.violations(source, rel))
    assert all_violations == [], all_violations

    walked = wall._walk()
    for name in ("contract.py", "flask_pack.py", "fastapi_pack.py", "express_pack.py"):
        assert any(f.endswith("dialects/" + name) for f in walked), walked


def test_no_dialect_module_makes_a_dynamic_import_or_touches_sys_modules():
    wall = _wall()
    dialects_dir = ROOT / "ambit_map" / "dialects"
    for path in sorted(dialects_dir.rglob("*.py")):
        rel = path.relative_to(ROOT).as_posix()
        source = path.read_text(encoding="utf-8")
        assert wall.violations(source, rel) == [], rel


def test_no_dialect_module_reads_a_clock():
    dialects_dir = ROOT / "ambit_map" / "dialects"
    for path in sorted(dialects_dir.rglob("*.py")):
        src = path.read_text(encoding="utf-8")
        for bad in ("now(", "utcnow", "time.time", "datetime."):
            assert bad not in src, (path, bad)


# ---------------------------------------------------------------------------
# Pack no-I/O guard: packs are pure functions over
# provided text -- extract(files, model) is handed (path, source-text)
# pairs, never a filesystem to read from. This is an AST guard, the same
# posture as test_import_boundaries.violations(): a pure function over a
# file's source text and its repo-relative path, no filesystem access of
# its own, so it can be proven RED with a planted string before it is ever
# pointed at a real file (see the self-tests right below it).
# ---------------------------------------------------------------------------

_PACK_IO_ATTR_NAMES = frozenset({
    "read_text", "read_bytes", "write_text", "write_bytes",
    "iterdir", "glob", "rglob",
})


def _pack_io_violations(source, rel_path):
    """Every I/O-or-`os` violation in one pack module's source, as plain-
    words strings. Pure over its two arguments. Flags: (1) any Call whose
    func is the bare name `open`; (2) any Attribute node whose `.attr` is
    one of the filesystem read/write/listing methods a Path or file object
    exposes (read_text/read_bytes/write_text/write_bytes/iterdir/glob/
    rglob), whether or not it is actually called; (3) `import os` or
    `from os import ...` in any form. A file that does not parse is a
    violation, never a silent skip -- same posture as the wall."""
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        line = exc.lineno or 1
        return [f"{rel_path}:{line}: this file does not parse, so the "
                "pack no-I/O guard cannot check it"]
    out = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "open"):
            out.append(f"{rel_path}:{node.lineno}: pack modules may not call "
                        "open() -- they are pure functions over provided text")
        elif isinstance(node, ast.Attribute) and node.attr in _PACK_IO_ATTR_NAMES:
            out.append(f"{rel_path}:{node.lineno}: pack modules may not use "
                        f".{node.attr}() -- they are pure functions over provided text")
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".", 1)[0] == "os":
                    out.append(f"{rel_path}:{node.lineno}: pack modules may "
                                "not import os")
        elif isinstance(node, ast.ImportFrom):
            if node.module and node.module.split(".", 1)[0] == "os":
                out.append(f"{rel_path}:{node.lineno}: pack modules may not "
                            "import os")
    return out


def test_self_test_pack_io_guard_catches_a_bare_open_call():
    # RED-proof, scratch probe -- a hostile string fed straight to the
    # checker, no pack file touched.
    src = "def f(path):\n    return open(path).read()\n"
    assert len(_pack_io_violations(src, "ambit_map/dialects/fake_pack.py")) >= 1


def test_self_test_pack_io_guard_catches_read_text():
    src = "def f(p):\n    return p.read_text()\n"
    assert len(_pack_io_violations(src, "ambit_map/dialects/fake_pack.py")) == 1


def test_self_test_pack_io_guard_catches_read_bytes():
    src = "def f(p):\n    return p.read_bytes()\n"
    assert len(_pack_io_violations(src, "ambit_map/dialects/fake_pack.py")) == 1


def test_self_test_pack_io_guard_catches_write_text_and_write_bytes():
    src = "def f(p):\n    p.write_text('x')\n    p.write_bytes(b'x')\n"
    assert len(_pack_io_violations(src, "ambit_map/dialects/fake_pack.py")) == 2


def test_self_test_pack_io_guard_catches_iterdir_glob_and_rglob():
    src = "def f(p):\n    return list(p.iterdir()) + list(p.glob('*')) + list(p.rglob('*'))\n"
    assert len(_pack_io_violations(src, "ambit_map/dialects/fake_pack.py")) == 3


def test_self_test_pack_io_guard_catches_import_os():
    src = "import os\n"
    assert len(_pack_io_violations(src, "ambit_map/dialects/fake_pack.py")) == 1


def test_self_test_pack_io_guard_catches_from_os_import():
    src = "from os import path as p\n"
    assert len(_pack_io_violations(src, "ambit_map/dialects/fake_pack.py")) == 1


def test_self_test_pack_io_guard_catches_import_os_path_submodule():
    src = "import os.path\n"
    assert len(_pack_io_violations(src, "ambit_map/dialects/fake_pack.py")) == 1


def test_self_test_pack_io_guard_is_clean_on_pure_text_only_source():
    src = (
        "import re\n"
        "def f(text):\n"
        "    return re.findall(r'x', text.upper())\n")
    assert _pack_io_violations(src, "ambit_map/dialects/fake_pack.py") == []


def test_self_test_pack_io_guard_unparseable_source_is_a_violation_not_a_skip():
    result = _pack_io_violations("def broken(:\n", "ambit_map/dialects/fake_pack.py")
    assert len(result) == 1
    assert "does not parse" in result[0]


def test_no_dialect_module_does_io_or_imports_os():
    # The real walk, proven non-vacuous by the self-tests above: rglob, so
    # a future nested subpackage cannot escape this guard either.
    dialects_dir = ROOT / "ambit_map" / "dialects"
    for path in sorted(dialects_dir.rglob("*.py")):
        rel = path.relative_to(ROOT).as_posix()
        src = path.read_text(encoding="utf-8")
        assert _pack_io_violations(src, rel) == [], rel


# ---------------------------------------------------------------------------
# The "never connects to your cloud" guard -- AST-based, the same posture as
# _pack_io_violations above (not the substring-over-three-hardcoded-files
# scan this replaces): flags any Import/ImportFrom whose imported module is,
# or sits under, a network-capable DOTTED PATH, however it is spelled or
# aliased (`from urllib import request as R` is caught because the check is
# on the MODULE PATH, not on a substring token). The path is matched by
# PREFIX, not by top-level package alone, so a multi-purpose stdlib package
# is never treated as a single yes/no unit: `urllib.parse` (pure string
# encoding, no network) and `http.cookies` (a data class) stay clean, while
# `urllib.request` and `http.client` (both open connections) are caught --
# the same distinction the stdlib documentation itself draws, and the one
# an all-of-`urllib`/all-of-`http` block would blur, flagging registry.py's
# legitimate `from urllib.parse import quote` as if it were live network
# code. Walked over every file rglob finds under ambit_map/dialects/ plus
# library.py and registry.py, so a sixth pack added later -- or a fetch
# hidden in contract.py, the shared helper the packs import -- is never
# unguarded by construction, as a hardcoded list of files would leave it.
# A file that does not parse is a violation, never a silent skip -- same
# posture as the wall and the I/O guard.
# ---------------------------------------------------------------------------

_NETWORK_DOTTED_PATHS = frozenset({
    "socket", "ssl", "urllib.request", "http.client", "http.server",
    "ftplib", "telnetlib", "smtplib", "asyncio", "subprocess",
    "requests", "httpx", "aiohttp",
})


def _is_network_dotted(dotted):
    """True when `dotted` IS, or sits UNDER (as a dotted-path prefix), one
    of _NETWORK_DOTTED_PATHS. 'urllib.request.something' matches via the
    'urllib.request' prefix; 'urllib.parse' matches no prefix and is clean."""
    if not dotted:
        return False
    parts = dotted.split(".")
    return any(".".join(parts[:i]) in _NETWORK_DOTTED_PATHS
               for i in range(1, len(parts) + 1))


def _network_import_violations(source, rel_path):
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        line = exc.lineno or 1
        return [f"{rel_path}:{line}: this file does not parse, so the "
                "network guard cannot check it"]
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if _is_network_dotted(alias.name):
                    out.append(f"{rel_path}:{node.lineno}: this module may not "
                                f"import {alias.name} -- nothing here may open "
                                "a network connection")
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if _is_network_dotted(base):
                out.append(f"{rel_path}:{node.lineno}: this module may not "
                            f"import from {base} -- nothing here may open a "
                            "network connection")
                continue
            for alias in node.names:
                combined = f"{base}.{alias.name}" if base else alias.name
                if _is_network_dotted(combined):
                    out.append(f"{rel_path}:{node.lineno}: this module may not "
                                f"import {combined} -- nothing here may open a "
                                "network connection")
    return out


def test_self_test_network_guard_catches_import_urllib_request():
    src = "import urllib.request\nurllib.request.urlopen('x').read()\n"
    assert len(_network_import_violations(src, "ambit_map/dialects/fake_pack.py")) == 1


def test_self_test_network_guard_catches_import_socket():
    src = "import socket\nsocket.create_connection(('h', 443)).recv(1)\n"
    assert len(_network_import_violations(src, "ambit_map/dialects/fake_pack.py")) == 1


def test_self_test_network_guard_catches_import_http_client():
    src = "import http.client\nhttp.client.HTTPSConnection('h').request('GET', '/x')\n"
    assert len(_network_import_violations(src, "ambit_map/dialects/fake_pack.py")) == 1


def test_self_test_network_guard_catches_import_subprocess():
    src = "import subprocess\nsubprocess.run(['curl', 'https://x.supabase.co'])\n"
    assert len(_network_import_violations(src, "ambit_map/dialects/fake_pack.py")) == 1


def test_self_test_network_guard_catches_a_from_import_alias_dodge():
    # The exact dodge a substring scan misses: none of the five literal
    # tokens ("socket", "http.client", "urllib.request", "requests",
    # "httpx") appear in this source, yet it is a live network import.
    src = "from urllib import request as R\nR.urlopen('x')\n"
    assert len(_network_import_violations(src, "ambit_map/dialects/fake_pack.py")) == 1


def test_self_test_network_guard_catches_requests_httpx_aiohttp():
    for mod in ("requests", "httpx", "aiohttp"):
        src = f"import {mod}\n"
        assert len(_network_import_violations(src, "ambit_map/dialects/fake_pack.py")) == 1, mod


def test_self_test_network_guard_is_clean_on_pure_text_only_source():
    src = ("import re\n"
           "def f(text):\n"
           "    return re.findall(r'x', text.upper())\n")
    assert _network_import_violations(src, "ambit_map/dialects/fake_pack.py") == []


def test_self_test_network_guard_never_flags_urllib_parse_or_http_cookies():
    # The dotted-path precision this guard exists for: urllib.parse.quote
    # (pure string encoding -- registry.py's own esc()/href helpers use it)
    # and http.cookies (a data class) never open a connection, unlike their
    # siblings urllib.request and http.client. A whole-package block would
    # have flagged this exact legitimate import as a false positive.
    src = "from urllib.parse import quote\nfrom http.cookies import SimpleCookie\n"
    assert _network_import_violations(src, "ambit_map/registry.py") == []


def test_self_test_network_guard_unparseable_source_is_a_violation_not_a_skip():
    result = _network_import_violations("def broken(:\n", "ambit_map/dialects/fake_pack.py")
    assert len(result) == 1
    assert "does not parse" in result[0]


def test_no_pack_or_renderer_module_imports_anything_network_capable():
    # The real walk, proven non-vacuous by the self-tests above: rglob over
    # the WHOLE dialects package (contract.py included) plus registry.py by
    # name -- no hardcoded file list, so nothing added to this tree later
    # is unguarded by construction.
    dialects_dir = ROOT / "ambit_map" / "dialects"
    paths = list(sorted(dialects_dir.rglob("*.py")))
    paths += [ROOT / "ambit_map" / "registry.py"]
    for path in paths:
        rel = path.relative_to(ROOT).as_posix()
        src = path.read_text(encoding="utf-8")
        assert _network_import_violations(src, rel) == [], rel


# ===========================================================================
# The registry + dataclass shapes
# ===========================================================================

def test_all_packs_returns_the_five_packs_name_sorted():
    names = [p.name for p in contract.all_packs()]
    assert names == ["express_pack", "fastapi_pack", "flask_pack", "nextjs_pack", "supabase_pack"]


# Every route pack + supabase_pack carries a second fact kind (mounts or
# realtime table refs) and a version bumped for it; nextjs_pack has
# no mount concept at all (see the module comment in nextjs_pack.py) and
# its version is unchanged. Each pack's version is pinned on its own,
# never a blanket "everything is 2".
_EXPECTED_PACK_VERSION = {
    "express_pack": "2", "fastapi_pack": "2", "flask_pack": "2",
    "nextjs_pack": "1", "supabase_pack": "2",
}


def test_every_pack_declares_a_version_and_a_nonempty_blind_tuple():
    all_constants = {v for k, v in vars(reg).items() if isinstance(v, str)}
    for pack in contract.all_packs():
        assert pack.version == _EXPECTED_PACK_VERSION[pack.name]
        blind = _blind_of(pack)
        assert len(blind) >= 2
        for sentence in blind:
            assert sentence in all_constants


def _blind_of(pack):
    facts, _ = _extract_one(pack, {
        "express_pack": "express/routes.js",
        "fastapi_pack": "fastapi/routes.py",
        "flask_pack": "flask/routes.py",
        "nextjs_pack": "nextjs/index.tsx",
        "supabase_pack": "supabase/ops.js",
    }[pack.name])
    return facts.blind


def test_pack_detect_and_extract_are_plain_functions_not_bound_methods():
    import inspect
    for pack in contract.all_packs():
        sig = inspect.signature(pack.detect)
        assert len(sig.parameters) == 1
        # calling with a bare Probe works -- no implicit "self" is consumed
        assert pack.detect(contract.Probe()) in (True, False)


def test_dialect_dataclasses_are_frozen_and_reject_rebinding():
    route = contract.Route(method="GET", path="/", uid="a.py", line=1, via="app.route")
    tref = contract.TableRef(table="widgets", op="read", uid="a.py", line=1, api="x")
    us = contract.UnknownSite(uid="a.py", line=1, why="x")
    facts = contract.DialectFacts(pack="p", version="1")
    probe = contract.Probe()
    pack = contract.DialectPack(name="p", version="1", detect=lambda p: False, extract=lambda f, m: facts)
    run = contract.PackRun(name="p", version="1", detected=False)
    report = contract.DialectReport()
    for obj in (route, tref, us, facts, probe, pack, run, report):
        with pytest.raises(dataclasses.FrozenInstanceError):
            obj.__setattr__("uid" if hasattr(obj, "uid") else "name" if hasattr(obj, "name") else "pack", "x")


def test_probe_carries_the_seven_declared_fields():
    fields = [f.name for f in dataclasses.fields(contract.Probe)]
    assert fields == ["package_json", "requirements", "pyproject", "has_dirs",
                       "package_jsons", "requirements_txts", "pyprojects"]
    assert isinstance(contract.Probe().has_dirs, frozenset)
    assert contract.Probe().package_jsons == ()
    assert contract.Probe().requirements_txts == ()
    assert contract.Probe().pyprojects == ()


# ===========================================================================
# Shared parse helpers
# ===========================================================================

def test_line_of_returns_one_based_lines_for_every_offset():
    text = "a\nb\nc\nd\ne"
    lines = text.split("\n")
    offset = 0
    for i, ln in enumerate(lines, start=1):
        assert contract.line_of(text, offset) == i
        assert contract.line_of(text, offset + len(ln) - 1 if ln else offset) == i
        offset += len(ln) + 1


def test_blank_py_noncode_preserves_length_and_newlines():
    for path in ("flask/routes.py", "flask/never_guess.py", "flask/comments.py"):
        src = _read(path)
        out = contract.blank_py_noncode(src)
        assert len(out) == len(src)
        assert out.count("\n") == src.count("\n")


def test_blank_py_noncode_blanks_comments_and_triple_strings_but_keeps_single_line_literals():
    src = _read("flask/comments.py")
    out = contract.blank_py_noncode(src)
    assert "@app.route(\"/commented\")" not in out
    assert "@app.route(\"/inside-a-docstring\")" not in out
    assert '"/has#hash-in-path"' in out


def test_blank_py_noncode_does_not_treat_a_hash_inside_a_string_as_a_comment():
    src = '@app.route("/a#b")\ndef x(): pass\n'
    out = contract.blank_py_noncode(src)
    assert '"/a#b"' in out
    assert "def x(): pass" in out


def test_blank_js_noncode_blanks_line_and_block_comments_but_keeps_template_literals():
    src = '// app.get("/x")\napp.get(`/y/${1}`, f);\n/* app.post("/z") */\n'
    out = contract.blank_js_noncode(src)
    assert 'app.get("/x")' not in out
    assert "app.post(\"/z\")" not in out
    assert "`/y/${1}`" in out
    assert out.count("\n") == src.count("\n")
    assert len(out) == len(src)


def test_blank_js_stringbodies_blanks_string_and_template_bodies_but_keeps_quotes_and_length():
    src = 'app.get("/x", f);\nconst t = `a${1}b`;\n'
    out = contract.blank_js_stringbodies(contract.blank_js_noncode(src))
    assert len(out) == len(src)
    assert out.count("\n") == src.count("\n")
    assert '"/x"' not in out
    assert '"  "' in out
    assert "app.get(" in out  # code outside any string survives untouched


def test_literal_string_arg_and_rest_splits_on_the_first_arguments_own_boundary():
    assert contract.literal_string_arg_and_rest('"/x", methods=["GET"]') == ("/x", 'methods=["GET"]')
    assert contract.literal_string_arg_and_rest('"/x"') == ("/x", "")
    assert contract.literal_string_arg_and_rest('cfg.path, methods=["GET"]') == (None, "")


def test_call_args_returns_the_balanced_argument_text():
    text = 'foo("a)b", bar(1, 2))'
    open_idx = text.index("(")
    assert contract.call_args(text, open_idx) == '"a)b", bar(1, 2)'
    unbalanced = "foo(bar(1, 2"
    assert contract.call_args(unbalanced, unbalanced.index("(")) is None


def test_literal_string_arg_accepts_a_plain_literal_and_an_r_prefix():
    assert contract.literal_string_arg('"/x"') == "/x"
    assert contract.literal_string_arg("'/x'") == "/x"
    assert contract.literal_string_arg('r"/x"') == "/x"


def test_literal_string_arg_refuses_every_non_literal_form():
    cases = [
        'f"/x/{v}"',
        '"/a" + b',
        '"/a" "/b"',
        "PREFIX",
        "cfg.path",
        '"/a".format(x)',
        'b"/x"',
        '`/x/${v}`',
    ]
    for c in cases:
        assert contract.literal_string_arg(c) is None, c


def test_leading_string_literal_reads_a_value_followed_by_object_syntax():
    # unlike literal_string_arg, a '}' or ', nextkey: ...' tail is valid --
    # this reads an object-literal VALUE, not a call argument.
    assert contract.leading_string_literal('"messages" }, cb') == "messages"
    assert contract.leading_string_literal("'orders', schema: 'public' }") == "orders"


def test_leading_string_literal_refuses_a_bare_name_and_a_triple_quote():
    assert contract.leading_string_literal("tableName }") is None
    assert contract.leading_string_literal('"""x""" }') is None
    assert contract.leading_string_literal("") is None


def test_split_top_level_args_never_splits_inside_nested_brackets_or_a_string():
    assert contract.split_top_level_args('"/mw", function (a, b) { c(1, 2); }') == (
        '"/mw"', 'function (a, b) { c(1, 2); }')
    assert contract.split_top_level_args("a, b, c") == ("a", "b", "c")
    assert contract.split_top_level_args("") == ()
    assert contract.split_top_level_args("solo") == ("solo",)


def test_bare_identifier_accepts_only_a_plain_name():
    assert contract.bare_identifier("adminRouter") == "adminRouter"
    assert contract.bare_identifier("  spaced  ") == "spaced"
    assert contract.bare_identifier("get_router()") is None
    assert contract.bare_identifier("a.b") is None
    assert contract.bare_identifier("") is None


def test_kwarg_text_finds_the_exact_keyword_only():
    parts = ("router", 'prefix="/admin"')
    assert contract.kwarg_text(parts, "prefix") == (True, '"/admin"')
    assert contract.kwarg_text(parts, "url_prefix") == (False, "")
    # a `url_prefix=` argument must never satisfy a `prefix` search.
    assert contract.kwarg_text(("bp", 'url_prefix="/x"'), "prefix") == (False, "")


def test_deps_from_requirements_folds_case_and_strips_comments_and_options():
    text = "Flask==3.0.0\n# fastapi==1\n-r base.txt\n-e .\n"
    deps = contract.deps_from_requirements(text)
    assert "flask" in deps
    assert "fastapi" not in deps
    assert len(deps) == 1


def test_deps_from_requirements_does_not_confuse_a_lookalike_distribution():
    deps = contract.deps_from_requirements(_read("flask/req_lookalike.txt"))
    assert "flask" not in deps
    assert "flask-login" in deps
    assert "flask_sqlalchemy" in deps


def test_deps_from_pyproject_reads_project_and_poetry_tables():
    yes = contract.deps_from_pyproject(_read("flask/pyproject_yes.toml"))[0]
    poetry = contract.deps_from_pyproject(_read("flask/pyproject_poetry.toml"))[0]
    assert "flask" in yes
    assert "flask" in poetry


def test_deps_from_pyproject_is_fail_closed_and_notes_an_unparseable_file():
    out = contract.deps_from_pyproject(_read("flask/pyproject_broken.toml"))
    assert out == (frozenset(), reg.DIALECT_PYPROJECT_UNREADABLE)


def test_deps_from_package_json_reads_dependencies_and_devdependencies():
    assert "express" in contract.deps_from_package_json(_read("express/pkg_yes.json"))[0]
    assert "express" in contract.deps_from_package_json(_read("express/pkg_dev.json"))[0]


def test_deps_from_package_json_is_fail_closed_and_notes_an_unparseable_file():
    out = contract.deps_from_package_json(_read("express/pkg_broken.json"))
    assert out == (frozenset(), reg.DIALECT_PACKAGE_JSON_UNREADABLE)


def test_probe_notes_emits_one_sentence_per_unreadable_manifest_and_nothing_otherwise():
    probe = contract.Probe(package_json=_read("express/pkg_broken.json"),
                            pyproject=_read("flask/pyproject_broken.toml"))
    notes = contract.probe_notes(probe)
    assert notes == (reg.DIALECT_PACKAGE_JSON_UNREADABLE, reg.DIALECT_PYPROJECT_UNREADABLE)
    clean = contract.Probe()
    assert contract.probe_notes(clean) == ()


# ===========================================================================
# flask_pack
# ===========================================================================

def test_flask_detect_is_true_for_requirements_and_for_pyproject():
    assert flask_pack.detect(contract.Probe(requirements=_read("flask/req_yes.txt"))) is True
    assert flask_pack.detect(contract.Probe(pyproject=_read("flask/pyproject_yes.toml"))) is True


def test_flask_detect_is_false_for_a_commented_out_dependency():
    assert flask_pack.detect(contract.Probe(requirements=_read("flask/req_commented.txt"))) is False


def test_flask_detect_is_false_for_a_lookalike_and_for_an_empty_probe():
    assert flask_pack.detect(contract.Probe(requirements=_read("flask/req_lookalike.txt"))) is False
    assert flask_pack.detect(contract.Probe()) is False


def test_flask_extract_reads_a_literal_path_with_the_default_get_method():
    facts, uid = _extract_one(flask_pack, "flask/routes.py")
    home = [r for r in facts.routes if r.path == "/"]
    assert len(home) == 1
    assert home[0].method == "GET"
    assert home[0].via == "app.route"


def test_flask_extract_reads_a_literal_methods_list_as_one_route_per_method():
    facts, uid = _extract_one(flask_pack, "flask/routes.py")
    widgets = sorted(r.method for r in facts.routes if r.path == "/widgets")
    assert widgets == ["GET", "POST"]


def test_flask_extract_names_the_decorator_object_in_via_from_the_flask_repo(flask_dialects):
    facts = [f for f in flask_dialects.facts if f.pack == "flask_pack"][0]
    admin_routes = [r for r in facts.routes if r.uid == "blueprints/admin.py"]
    assert admin_routes
    assert all(r.via == "admin.route" for r in admin_routes)
    assert all(r.via != "app.route" for r in admin_routes)


def test_flask_extract_records_an_unknown_site_for_an_fstring_path_and_no_route():
    facts, uid = _extract_one(flask_pack, "flask/never_guess.py")
    fstring_unknowns = [u for u in facts.unknown_sites if u.line == 9]
    assert len(fstring_unknowns) == 1
    assert fstring_unknowns[0].why == reg.DIALECT_UNKNOWN_ROUTE_PATH
    assert not any(r.line == 9 for r in facts.routes)


def test_flask_extract_records_an_unknown_site_for_a_concatenated_or_variable_path():
    facts, uid = _extract_one(flask_pack, "flask/never_guess.py")
    for line in (14, 19):
        matches = [u for u in facts.unknown_sites if u.line == line]
        assert len(matches) == 1, line
        assert matches[0].why == reg.DIALECT_UNKNOWN_ROUTE_PATH
    assert len(facts.routes) == 2  # only the two stacked decorators are real routes


def test_flask_extract_records_an_unknown_site_for_a_non_literal_methods_list_and_no_route():
    facts, uid = _extract_one(flask_pack, "flask/never_guess.py")
    for line in (24, 29):
        matches = [u for u in facts.unknown_sites if u.line == line]
        assert len(matches) == 1, line
        assert matches[0].why == reg.DIALECT_UNKNOWN_ROUTE_METHODS
    assert not any(r.line in (24, 29) for r in facts.routes)


def test_flask_extract_does_not_read_methods_out_of_the_path_literals_own_text():
    facts, uid = _extract_one(flask_pack, "flask/methods_edge_cases.py")
    # line 11: @app.route("/search?methods=['DELETE']") -- Flask serves this
    # GET only; the "methods=['DELETE']" text is part of the PATH, not a
    # real keyword argument, and must never be read as one.
    at_11 = [r for r in facts.routes if r.line == 11]
    assert [r.method for r in at_11] == ["GET"]
    assert not any(r.method == "DELETE" for r in facts.routes)


def test_flask_extract_does_not_suppress_a_real_route_over_lookalike_path_text():
    facts, uid = _extract_one(flask_pack, "flask/methods_edge_cases.py")
    # lines 16, 21: ordinary GET routes whose PATH happens to contain
    # "methods=list" / "methods=[GET]" -- must still read as plain GET
    # routes, never as an UnknownSite.
    for line in (16, 21):
        matches = [r for r in facts.routes if r.line == line]
        assert len(matches) == 1, line
        assert matches[0].method == "GET"
        unknown_here = [u for u in facts.unknown_sites if u.line == line]
        assert unknown_here == []


def test_flask_extract_refuses_a_methods_expression_that_only_begins_with_a_literal_list():
    facts, uid = _extract_one(flask_pack, "flask/methods_edge_cases.py")
    # lines 26, 31: methods=["GET"] + EXTRA and a ternary -- the true
    # method set is not statically known, so both must be UnknownSite,
    # never a Route stating "GET" as if it were complete.
    for line in (26, 31):
        matches = [u for u in facts.unknown_sites if u.line == line]
        assert len(matches) == 1, line
        assert matches[0].why == reg.DIALECT_UNKNOWN_ROUTE_METHODS
        assert not any(r.line == line for r in facts.routes)


def test_flask_extract_surfaces_the_known_path_on_a_methods_unknown_site():
    facts, uid = _extract_one(flask_pack, "flask/methods_edge_cases.py")
    at_26 = [u for u in facts.unknown_sites if u.line == 26][0]
    assert at_26.path == "/c"


def test_flask_extract_ignores_a_commented_out_decorator():
    facts, uid = _extract_one(flask_pack, "flask/comments.py")
    assert not any(r.path == "/commented" for r in facts.routes)
    assert not any(u.why for u in facts.unknown_sites if "/commented" in str(u))


def test_flask_extract_ignores_a_decorator_inside_a_docstring():
    facts, uid = _extract_one(flask_pack, "flask/comments.py")
    assert not any(r.path == "/inside-a-docstring" for r in facts.routes)


def test_flask_extract_reads_two_stacked_decorators_on_one_function():
    facts, uid = _extract_one(flask_pack, "flask/never_guess.py")
    stacked = sorted((r.path, r.line) for r in facts.routes)
    assert stacked == [("/stacked-a", 34), ("/stacked-b", 35)]


def test_flask_extract_skips_non_python_files_it_is_handed():
    m = _fake_model(["a.js"])
    facts = flask_pack.extract([("a.js", '@app.route("/x")\ndef f(): pass\n')], m)
    assert facts.routes == ()
    assert facts.unknown_sites == ()


def test_flask_extract_declares_three_blind_sentences_verbatim():
    facts, uid = _extract_one(flask_pack, "flask/routes.py")
    assert facts.blind == (reg.FLASK_BLIND_PREFIX, reg.FLASK_BLIND_ADDURL, reg.FLASK_BLIND_MOUNT)


def test_flask_extract_does_not_compose_the_blueprint_prefix(flask_dialects):
    facts = [f for f in flask_dialects.facts if f.pack == "flask_pack"][0]
    admin_routes = [r for r in facts.routes if r.uid == "blueprints/admin.py"]
    assert all(not r.path.startswith("/admin") for r in admin_routes)
    assert any(r.path == "/users" for r in admin_routes)


# ---------------------------------------------------------------------------
# flask_pack -- route/mount facts
# ---------------------------------------------------------------------------

def test_flask_extract_reads_a_literal_url_prefix_mount():
    facts, uid = _extract_one(flask_pack, "flask/mounts.py")
    mount = [m for m in facts.mounts if m.line == 9][0]
    assert (mount.prefix, mount.router_name, mount.line) == ("/admin", "admin_bp", 9)


def test_flask_extract_discloses_a_non_literal_url_prefix_never_guesses_it():
    facts, uid = _extract_one(flask_pack, "flask/mounts.py")
    mount_unknown = [u for u in facts.unknown_sites if u.why == reg.DIALECT_UNKNOWN_MOUNT_PREFIX]
    assert [(u.uid, u.line) for u in mount_unknown] == [(uid, 10)]
    assert not any(m.router_name == "public_bp" for m in facts.mounts)


def test_flask_extract_reads_a_register_blueprint_with_no_prefix_as_a_root_mount():
    # `register_blueprint(admin_bp)` -- NO url_prefix= at all --
    # is a REAL mount at the application root, not "nothing to say".
    facts, uid = _extract_one(flask_pack, "flask/mounts.py")
    mount = [m for m in facts.mounts if m.line == 11][0]
    assert (mount.prefix, mount.router_name, mount.root) == ("", "admin_bp", True)


def test_flask_extract_ignores_a_computed_blueprint_expression():
    facts, uid = _extract_one(flask_pack, "flask/mounts.py")
    # line 12 (get_bp() -- not a bare name, not a dotted attribute
    # either) produces neither a fact nor a mount-prefix disclosure.
    assert not any(m.line == 12 for m in facts.mounts)
    assert len([u for u in facts.unknown_sites if u.why == reg.DIALECT_UNKNOWN_MOUNT_PREFIX]) == 1


def test_flask_extract_ignores_an_empty_or_non_slash_url_prefix():
    # Line 13 (url_prefix="") and line 14 (url_prefix="noslash")
    # are both literal, so they are NOT the never-guess disclosure case --
    # they must draw no fact and no disclosure, matching express's own
    # startswith("/") posture for a mount prefix.
    facts, uid = _extract_one(flask_pack, "flask/mounts.py")
    assert not any(m.line in (13, 14) for m in facts.mounts)
    assert not any(u.line in (13, 14) for u in facts.unknown_sites)


def test_flask_extract_reads_router_decls_for_module_level_blueprints():
    # A plain module-level
    # `bp = Blueprint(...)` -- the near-universal idiom, never a
    # function/class the engine's own symbol table names.
    facts, uid = _extract_one(flask_pack, "flask/mounts.py")
    names = {(rd.name, rd.line) for rd in facts.router_decls}
    assert ("admin_bp", 6) in names
    assert ("public_bp", 7) in names


def test_flask_extract_reads_an_attribute_form_mount_router_name():
    # the case a bare-name reader misses (it draws nothing on
    # realistic input): `register_blueprint(mod.attr_bp, ...)` -- a
    # blueprint imported from another file -- is a dotted attribute, not
    # a bare name; its trailing identifier is still read as the name.
    facts, uid = _extract_one(flask_pack, "flask/mounts.py")
    mount = [m for m in facts.mounts if m.line == 15][0]
    assert (mount.prefix, mount.router_name) == ("/attr", "attr_bp")


# ---------------------------------------------------------------------------
# flask_pack -- ALIAS -> IDENTITY (mount_alias.py)
# ---------------------------------------------------------------------------


def test_flask_extract_resolves_a_bare_mount_alias_to_its_target_identity():
    # `from .auth import bp as auth_bp` then `register_blueprint(auth_bp,
    # ...)` -- the local alias `auth_bp` must carry the TARGET IDENTITY
    # (module ".auth", declared name "bp"), never guessed by name-
    # coincidence against the local alias itself.
    facts, uid = _extract_one(flask_pack, "flask/mount_alias.py")
    mount = [m for m in facts.mounts if m.line == 12][0]
    assert (mount.router_name, mount.module_spec, mount.declared_name) == ("auth_bp", ".auth", "bp")


def test_flask_extract_resolves_a_bare_mount_import_with_no_alias():
    facts, uid = _extract_one(flask_pack, "flask/mount_alias.py")
    mount = [m for m in facts.mounts if m.line == 13][0]
    assert (mount.router_name, mount.module_spec, mount.declared_name) == ("bp", ".public", "bp")


def test_flask_extract_resolves_an_attribute_form_mount_head_via_module_import():
    facts, uid = _extract_one(flask_pack, "flask/mount_alias.py")
    mount = [m for m in facts.mounts if m.line == 14][0]
    assert (mount.router_name, mount.module_spec, mount.declared_name) == (
        "bp", "blueprints.admin", "bp")


# ===========================================================================
# fastapi_pack
# ===========================================================================

def test_fastapi_detect_is_true_only_for_a_fastapi_dependency():
    assert fastapi_pack.detect(contract.Probe(requirements="fastapi==0.110\n")) is True
    assert fastapi_pack.detect(contract.Probe(requirements=_read("flask/req_yes.txt"))) is False


def test_fastapi_extract_reads_every_verb_decorator_on_app_and_router():
    facts, uid = _extract_one(fastapi_pack, "fastapi/routes.py")
    by_method = {(r.method, r.via) for r in facts.routes}
    assert ("GET", "app.get") in by_method
    assert ("POST", "router.post") in by_method
    assert ("DELETE", "app.delete") in by_method
    assert ("PUT", "router.put") in by_method
    assert ("PATCH", "app.patch") in by_method


def test_fastapi_extract_records_an_unknown_site_for_a_non_literal_path_and_no_route():
    facts, uid = _extract_one(fastapi_pack, "fastapi/never_guess.py")
    assert len(facts.unknown_sites) == 2
    assert all(u.why == reg.DIALECT_UNKNOWN_ROUTE_PATH for u in facts.unknown_sites)
    assert facts.routes == ()


def test_fastapi_extract_declares_three_blind_sentences_verbatim():
    facts, uid = _extract_one(fastapi_pack, "fastapi/routes.py")
    assert facts.blind == (reg.FASTAPI_BLIND_PREFIX, reg.FASTAPI_BLIND_APIROUTE, reg.FASTAPI_BLIND_MOUNT)


# ---------------------------------------------------------------------------
# fastapi_pack -- route/mount facts
# ---------------------------------------------------------------------------

def test_fastapi_extract_reads_a_literal_prefix_mount():
    facts, uid = _extract_one(fastapi_pack, "fastapi/mounts.py")
    mount = [m for m in facts.mounts if m.line == 9][0]
    assert (mount.prefix, mount.router_name, mount.line) == ("/admin", "admin_router", 9)


def test_fastapi_extract_discloses_a_non_literal_prefix_never_guesses_it():
    facts, uid = _extract_one(fastapi_pack, "fastapi/mounts.py")
    mount_unknown = [u for u in facts.unknown_sites if u.why == reg.DIALECT_UNKNOWN_MOUNT_PREFIX]
    assert [(u.uid, u.line) for u in mount_unknown] == [(uid, 10)]
    assert not any(m.router_name == "public_router" for m in facts.mounts)


def test_fastapi_extract_reads_an_include_router_with_no_prefix_as_a_root_mount():
    # `include_router(admin_router)` -- NO prefix= at all -- is a
    # REAL mount at the application root; this is the DOMINANT shape on a
    # real corpus (`app.include_router(members.router)`, no prefix=
    # anywhere), which must not vanish here.
    facts, uid = _extract_one(fastapi_pack, "fastapi/mounts.py")
    mount = [m for m in facts.mounts if m.line == 11][0]
    assert (mount.prefix, mount.router_name, mount.root) == ("", "admin_router", True)


def test_fastapi_extract_ignores_a_computed_router_expression():
    facts, uid = _extract_one(fastapi_pack, "fastapi/mounts.py")
    # line 12 (get_router() -- not a bare name, not a dotted attribute
    # either) produces neither a fact nor a mount-prefix disclosure.
    assert not any(m.line == 12 for m in facts.mounts)
    assert len([u for u in facts.unknown_sites if u.why == reg.DIALECT_UNKNOWN_MOUNT_PREFIX]) == 1


def test_fastapi_extract_ignores_an_empty_or_non_slash_prefix():
    # Line 13 (prefix="") and line 14 (prefix="noslash") are both
    # literal, so they are NOT the never-guess disclosure case -- they
    # must draw no fact and no disclosure, matching express's own
    # startswith("/") posture for a mount prefix.
    facts, uid = _extract_one(fastapi_pack, "fastapi/mounts.py")
    assert not any(m.line in (13, 14) for m in facts.mounts)
    assert not any(u.line in (13, 14) for u in facts.unknown_sites)
    assert len(facts.mounts) == 3  # /admin (line 9) + root (line 11) + /attr (line 15)


def test_fastapi_extract_reads_router_decls_for_module_level_routers():
    # A plain module-level
    # `router = APIRouter()` -- the near-universal idiom, never a
    # function/class the engine's own symbol table names.
    facts, uid = _extract_one(fastapi_pack, "fastapi/mounts.py")
    names = {(rd.name, rd.line) for rd in facts.router_decls}
    assert ("admin_router", 6) in names
    assert ("public_router", 7) in names


def test_fastapi_extract_resolves_a_bare_mount_alias_to_its_target_identity():
    # `from .auth import router as auth_router` then
    # `include_router(auth_router, ...)` -- the local alias `auth_router`
    # must carry the TARGET IDENTITY (module ".auth", declared name
    # "router"), never guessed by name-coincidence against the local
    # alias itself.
    facts, uid = _extract_one(fastapi_pack, "fastapi/mount_alias.py")
    mount = [m for m in facts.mounts if m.line == 12][0]
    assert (mount.router_name, mount.module_spec, mount.declared_name) == (
        "auth_router", ".auth", "router")


def test_fastapi_extract_resolves_a_bare_mount_import_with_no_alias():
    facts, uid = _extract_one(fastapi_pack, "fastapi/mount_alias.py")
    mount = [m for m in facts.mounts if m.line == 13][0]
    assert (mount.router_name, mount.module_spec, mount.declared_name) == (
        "router", ".public", "router")


def test_fastapi_extract_resolves_an_attribute_form_mount_head_via_module_import():
    facts, uid = _extract_one(fastapi_pack, "fastapi/mount_alias.py")
    mount = [m for m in facts.mounts if m.line == 14][0]
    assert (mount.router_name, mount.module_spec, mount.declared_name) == (
        "router", "routers.admin", "router")


def test_fastapi_extract_resolves_an_attribute_head_via_a_multiline_from_import():
    # The multi-line clause shape: `from .routers import
    # (members, studios,)` -- a parenthesized clause spanning several
    # physical lines -- then `members.router` / `studios.router` as
    # attribute-form mount heads. This is the DOMINANT FastAPI shape in
    # real applications (a main module including one router per
    # aggregate).
    facts, uid = _extract_one(fastapi_pack, "fastapi/mount_submodule.py")
    root_mount = [m for m in facts.mounts if m.line == 16][0]
    assert (root_mount.router_name, root_mount.module_spec, root_mount.declared_name, root_mount.root) == (
        "router", ".routers.members", "router", True)
    prefixed_mount = [m for m in facts.mounts if m.line == 17][0]
    assert (prefixed_mount.prefix, prefixed_mount.router_name, prefixed_mount.module_spec,
            prefixed_mount.declared_name) == ("/studios", "router", ".routers.studios", "router")


def test_fastapi_extract_reads_an_attribute_form_mount_router_name():
    # the case a bare-name reader misses (it draws nothing on
    # realistic input): `include_router(mod.attr_router, ...)` -- the
    # DOMINANT cross-file FastAPI form -- is a dotted attribute, not a
    # bare name; its trailing identifier is still read as the router name.
    facts, uid = _extract_one(fastapi_pack, "fastapi/mounts.py")
    mount = [m for m in facts.mounts if m.line == 15][0]
    assert (mount.prefix, mount.router_name) == ("/attr", "attr_router")


# ===========================================================================
# py_import_maps is
# FILE-GLOBAL, so a last-write-wins map would let a name bound twice in one
# file (the flask/fastapi app-factory idiom -- two functions, each doing
# its own local `from .X import <same name>`) attribute every mount to
# the LAST binding -- drawing an edge to the WRONG unit while asserting it
# in the measured() voice. A name bound more than once to distinct targets
# resolves to NEITHER target.
# ===========================================================================


def test_flask_extract_refuses_a_bare_mount_name_shadowed_by_two_local_imports():
    text = (
        "from flask import Flask\n"
        "app = Flask(__name__)\n"
        "\n"
        "def wire_admin():\n"
        "    from .admin import bp\n"
        "    app.register_blueprint(bp, url_prefix=\"/admin\")\n"
        "\n"
        "def wire_public():\n"
        "    from .public import bp\n"
        "    app.register_blueprint(bp, url_prefix=\"/public\")\n"
    )
    facts = flask_pack.extract([("main.py", text)], _fake_model(["main.py"]))
    admin_mount = [m for m in facts.mounts if m.line == 6][0]
    public_mount = [m for m in facts.mounts if m.line == 10][0]
    # Neither mount may carry a target identity -- refused, not guessed
    # from whichever binding happened to be read last.
    assert (admin_mount.module_spec, admin_mount.declared_name) == ("", "")
    assert (public_mount.module_spec, public_mount.declared_name) == ("", "")
    assert admin_mount.router_name == "bp"
    assert public_mount.router_name == "bp"


def test_fastapi_extract_refuses_a_bare_mount_name_shadowed_by_two_local_imports():
    text = (
        "from fastapi import FastAPI\n"
        "app = FastAPI()\n"
        "\n"
        "def wire_admin():\n"
        "    from .admin import router\n"
        "    app.include_router(router, prefix=\"/admin\")\n"
        "\n"
        "def wire_public():\n"
        "    from .public import router\n"
        "    app.include_router(router, prefix=\"/public\")\n"
    )
    facts = fastapi_pack.extract([("main.py", text)], _fake_model(["main.py"]))
    admin_mount = [m for m in facts.mounts if m.line == 6][0]
    public_mount = [m for m in facts.mounts if m.line == 10][0]
    assert (admin_mount.module_spec, admin_mount.declared_name) == ("", "")
    assert (public_mount.module_spec, public_mount.declared_name) == ("", "")


def test_py_import_maps_drops_a_name_bound_to_two_distinct_targets():
    text = (
        "def a():\n"
        "    from .admin import bp\n"
        "def b():\n"
        "    from .public import bp\n"
    )
    blanked = contract.blank_py_noncode(text)
    name_imports, module_imports = contract.py_import_maps(blanked)
    assert "bp" not in name_imports


def test_py_import_maps_keeps_a_name_bound_once():
    blanked = contract.blank_py_noncode("from .auth import bp\n")
    name_imports, module_imports = contract.py_import_maps(blanked)
    assert name_imports["bp"] == (".auth", "bp")


def test_py_import_maps_keeps_a_name_bound_repeatedly_to_the_same_target():
    # Refusal is for a DISTINCT-target collision, not mere repetition.
    text = "from .auth import bp\nfrom .auth import bp\n"
    blanked = contract.blank_py_noncode(text)
    name_imports, module_imports = contract.py_import_maps(blanked)
    assert name_imports["bp"] == (".auth", "bp")


def test_py_import_maps_drops_a_module_alias_bound_to_two_distinct_modules():
    # The attribute-form mount head (`include_router(mod.router, ...)`)
    # reads module_imports the same way -- the same shadowing hole, so the
    # same refusal applies symmetrically.
    text = (
        "def a():\n"
        "    import admin as head\n"
        "def b():\n"
        "    import public as head\n"
    )
    blanked = contract.blank_py_noncode(text)
    name_imports, module_imports = contract.py_import_maps(blanked)
    assert "head" not in module_imports


# ===========================================================================
# A router/blueprint that carries
# its OWN literal prefix on its constructor (`APIRouter(prefix="/items")`,
# `Blueprint(..., url_prefix="/items")`) is not mounted at the application
# root just because the MOUNT CALL itself has no prefix= keyword -- the
# rendered story must say only what was read at the call, never claim the
# runtime root.
# ===========================================================================


def test_mount_root_sentence_states_what_was_read_never_claims_the_runtime_root():
    assert reg.mount_root_sentence("main.py", "items.py") == (
        "main.py mounts the router declared in items.py with no prefix given at "
        "the mount call — a runtime app.use()/include_router()/register_blueprint() "
        "call, not a static include.")
    assert "at the application root" not in reg.mount_root_sentence("main.py", "items.py")


def test_mount_unresolved_root_sentence_states_what_was_read_never_claims_the_runtime_root():
    s = reg.mount_unresolved_sentence("main.py", "items_router", "", 5, root=True)
    assert "with no prefix given at the mount call" in s
    assert "at the application root" not in s


# ===========================================================================
# express_pack
# ===========================================================================

def test_express_detect_reads_dependencies_and_devdependencies():
    assert express_pack.detect(contract.Probe(package_json=_read("express/pkg_yes.json"))) is True
    assert express_pack.detect(contract.Probe(package_json=_read("express/pkg_dev.json"))) is True


def test_express_detect_is_false_without_express_and_false_for_an_unparseable_package_json():
    assert express_pack.detect(contract.Probe(package_json=_read("express/pkg_no.json"))) is False
    assert express_pack.detect(contract.Probe(package_json=_read("express/pkg_broken.json"))) is False


def test_express_detect_false_on_a_broken_manifest_still_surfaces_the_probe_note():
    probe = contract.Probe(package_json=_read("express/pkg_broken.json"))
    assert express_pack.detect(probe) is False
    assert reg.DIALECT_PACKAGE_JSON_UNREADABLE in contract.probe_notes(probe)


def test_express_extract_reads_app_and_router_calls_with_a_literal_slash_path():
    facts, uid = _extract_one(express_pack, "express/routes.js")
    by_path = {(r.path, r.method, r.via) for r in facts.routes}
    assert ("/a", "GET", "app.get") in by_path
    assert ("/b", "POST", "app.post") in by_path


def test_express_extract_reads_use_as_the_use_method():
    facts, uid = _extract_one(express_pack, "express/routes.js")
    use_routes = [r for r in facts.routes if r.method == "USE"]
    assert len(use_routes) == 1
    assert use_routes[0].path == "/admin"


def test_express_extract_reads_a_typescript_file():
    facts, uid = _extract_one(express_pack, "express/routes.ts")
    assert any(r.path == "/c" and r.via == "router.get" for r in facts.routes)


def test_express_extract_records_an_unknown_site_for_a_template_literal_path_and_no_route():
    facts, uid = _extract_one(express_pack, "express/never_guess.js")
    assert len(facts.unknown_sites) == 1
    assert facts.unknown_sites[0].why == reg.DIALECT_UNKNOWN_ROUTE_PATH
    assert facts.routes == ()


def test_express_extract_ignores_a_call_on_an_unbound_receiver():
    facts, uid = _extract_one(express_pack, "express/never_guess.js")
    assert not any("Content-Type" in r.path for r in facts.routes)
    assert len(facts.unknown_sites) == 1  # only the template-literal app.get call


def test_express_extract_ignores_a_literal_first_arg_that_is_not_a_path():
    m = _fake_model(["a.js"])
    text = 'const app = express();\napp.use("mw", function (req, res, next) { next(); });\n'
    facts = express_pack.extract([("a.js", text)], m)
    assert facts.routes == ()
    assert facts.unknown_sites == ()


def test_express_extract_declares_three_blind_sentences_verbatim():
    facts, uid = _extract_one(express_pack, "express/routes.js")
    assert facts.blind == (reg.EXPRESS_BLIND_PREFIX, reg.EXPRESS_BLIND_LOCAL, reg.EXPRESS_BLIND_MOUNT)


def test_express_extract_never_fabricates_a_route_from_a_string_or_template_literals_text():
    facts, uid = _extract_one(express_pack, "express/string_fabrication.js")
    paths = {r.path for r in facts.routes}
    assert paths == {"/api/health"}
    assert not any("admin/keys" in r.path for r in facts.routes)
    assert not any("v1/import" in r.path for r in facts.routes)
    # the fabricated call sites sit entirely inside string/template text --
    # undiscoverable, so they are not even an UnknownSite.
    assert facts.unknown_sites == ()


def test_express_extract_treats_a_non_literal_use_first_arg_as_middleware_not_a_route():
    facts, uid = _extract_one(express_pack, "express/middleware.js")
    by_method_path = {(r.method, r.path) for r in facts.routes}
    assert by_method_path == {("USE", "/admin"), ("GET", "/api/health")}
    # cors(), express.json() and express.urlencoded({...}) are middleware --
    # no route, and no false "path is built at runtime" disclosure either.
    assert facts.unknown_sites == ()


def test_express_extract_still_discloses_a_use_mount_with_a_genuinely_unknown_path():
    m = _fake_model(["a.js"])
    text = 'const app = express();\napp.use(`/api/${version}`, mw);\n'
    facts = express_pack.extract([("a.js", text)], m)
    assert facts.routes == ()
    assert len(facts.unknown_sites) == 1
    assert facts.unknown_sites[0].why == reg.DIALECT_UNKNOWN_ROUTE_PATH


# ---------------------------------------------------------------------------
# express_pack -- route/mount facts
# ---------------------------------------------------------------------------

def test_express_extract_reads_a_literal_prefix_mount_onto_a_router_bound_in_file():
    facts, uid = _extract_one(express_pack, "express/mounts.js")
    assert len(facts.mounts) == 1
    mount = facts.mounts[0]
    assert (mount.prefix, mount.router_name, mount.line) == ("/admin", "adminRouter", 6)


def test_express_extract_discloses_a_non_literal_prefix_onto_a_bound_router_never_guesses_it():
    facts, uid = _extract_one(express_pack, "express/mounts.js")
    mount_unknown = [u for u in facts.unknown_sites if u.why == reg.DIALECT_UNKNOWN_MOUNT_PREFIX]
    assert [(u.uid, u.line) for u in mount_unknown] == [(uid, 7)]
    assert not any(m.router_name == "publicRouter" for m in facts.mounts)


def test_express_extract_ignores_a_mount_onto_a_router_it_never_saw_bound():
    facts, uid = _extract_one(express_pack, "express/mounts.js")
    # line 8 -- "/external" is a perfectly literal prefix, but
    # externalRouter was never created in this file, so this pack draws
    # no mount conclusion at all: no fact, no per-site disclosure
    # (EXPRESS_BLIND_MOUNT already says so).
    assert not any(m.router_name == "externalRouter" for m in facts.mounts)
    assert not any(m.prefix == "/external" for m in facts.mounts)


def test_express_extract_mount_router_name_ignores_an_inline_middleware_function():
    facts, uid = _extract_one(express_pack, "express/mounts.js")
    # line 9's second .use() argument is an anonymous function, not an
    # identifier -- it is still read as the existing USE route, but it is
    # never a mount (no bare identifier to name a router with).
    assert len(facts.mounts) == 1
    assert facts.mounts[0].prefix == "/admin"


def test_express_extract_never_emits_a_mount_for_a_single_argument_use_call():
    m = _fake_model(["a.js"])
    text = 'const app = express();\napp.use(cors());\n'
    facts = express_pack.extract([("a.js", text)], m)
    assert facts.mounts == ()


# ===========================================================================
# Cross-pack matrix, sorting, join law
# ===========================================================================

def test_every_never_guess_case_across_all_three_packs_asserts_an_unknown_site_never_a_fact():
    # flask/never_guess.py also carries two REAL routes (the stacked-
    # decorator positive case the fixture carries) -- the never-guess
    # LINES within it (9, 14, 19, 24, 29) are checked individually.
    cases = [
        (flask_pack, "flask/never_guess.py", (9, 14, 19, 24, 29)),
        (fastapi_pack, "fastapi/never_guess.py", (8, 13)),
        (express_pack, "express/never_guess.js", (4,)),
    ]
    for pack, path, lines in cases:
        facts, uid = _extract_one(pack, path)
        unknown_lines = {u.line for u in facts.unknown_sites}
        route_lines = {r.line for r in facts.routes}
        for line in lines:
            assert line in unknown_lines, (pack.NAME, path, line)
            assert line not in route_lines, (pack.NAME, path, line)
        assert len(facts.unknown_sites) > 0, (pack.NAME, path)


def test_facts_tuples_are_sorted_by_the_declared_keys():
    facts, uid = _extract_one(flask_pack, "flask/routes.py")
    assert list(facts.routes) == sorted(facts.routes, key=lambda r: (r.path, r.method, r.uid, r.line, r.via))
    facts2, uid2 = _extract_one(flask_pack, "flask/never_guess.py")
    assert list(facts2.unknown_sites) == sorted(
        facts2.unknown_sites, key=lambda u: (u.uid, u.line, u.why))


def test_a_pack_emits_no_fact_for_a_uid_the_model_does_not_carry():
    text = _read("flask/routes.py")
    m = _fake_model(["something-else.py"])
    facts = flask_pack.extract([("routes.py", text)], m)
    assert facts.routes == ()
    assert facts.unknown_sites == ()


# ===========================================================================
# orchestrate -- build_probe, dialect_files
# ===========================================================================

def test_build_probe_reads_only_the_three_root_manifests_and_the_child_dir_names(flask_plan):
    probe = orch.build_probe(flask_plan.repo, flask_plan.exclude_dirs)
    assert probe.requirements is not None
    assert "flask" in probe.requirements.lower() or "Flask" in probe.requirements
    assert probe.package_json is None
    assert probe.pyproject is None
    assert probe.has_dirs == frozenset({"blueprints", "sql"})


def test_build_probe_prunes_excluded_dirs_from_has_dirs(tmp_path):
    repo = tmp_path / "repo"
    (repo / "node_modules").mkdir(parents=True)
    (repo / "src").mkdir()
    probe = orch.build_probe(repo, exclude_dirs=("node_modules",))
    assert "node_modules" not in probe.has_dirs
    assert "src" in probe.has_dirs


def test_build_probe_is_honest_about_an_unreadable_manifest(tmp_path):
    repo = tmp_path / "repo"
    (repo / "package.json").mkdir(parents=True)  # a DIRECTORY named package.json
    probe = orch.build_probe(repo, ())
    assert probe.package_json is None


def test_dialect_files_streams_the_scans_own_manifest_uids(flask_result, flask_plan, flask_model_):
    streamed = {uid for uid, _text in orch.dialect_files(flask_result.run_dir, flask_plan.repo)}
    assert streamed == set(flask_model_.unit_ids)


def test_dialect_files_returns_a_fresh_generator_on_every_call(flask_result, flask_plan):
    first = list(orch.dialect_files(flask_result.run_dir, flask_plan.repo))
    second = list(orch.dialect_files(flask_result.run_dir, flask_plan.repo))
    assert len(first) == len(second) and len(first) > 0
    assert {u for u, _ in first} == {u for u, _ in second}


def test_dialect_files_skips_a_file_that_will_not_read_without_raising(tmp_path, flask_plan):
    repo = tmp_path / "repo2"
    shutil.copytree(FLASK_REPO, repo)
    out = tmp_path / "out2"
    p = orch.plan(str(repo), out=str(out))
    result = orch.run_scan(p)
    (repo / "models.py").unlink()
    rows = list(orch.dialect_files(result.run_dir, p.repo))
    uids = {u for u, _ in rows}
    assert "models.py" not in uids
    assert "app.py" in uids


# ===========================================================================
# run_dialects / product-dialect.json / read_dialects
# ===========================================================================

def test_run_dialects_detects_flask_only_on_the_flask_repo(flask_dialects):
    by_name = {p.name: p for p in flask_dialects.packs}
    assert by_name["flask_pack"].detected is True
    assert by_name["fastapi_pack"].detected is False
    assert by_name["express_pack"].detected is False


def test_run_dialects_writes_product_dialect_json_beside_the_run_never_inside_results(flask_result):
    run_dir = Path(flask_result.run_dir)
    assert (run_dir / orch.DIALECT_FILENAME).exists()
    assert not (run_dir / "results" / orch.DIALECT_FILENAME).exists()


def test_product_dialect_json_carries_v1_the_scan_stamp_and_every_pack_row(flask_result, flask_model_):
    data = json.loads((Path(flask_result.run_dir) / orch.DIALECT_FILENAME).read_text(encoding="utf-8"))
    assert data["v"] == 1
    assert data["generated_at"] == flask_model_.coverage.symbols_generated_at
    names = {row["name"] for row in data["packs"]}
    assert names == {"express_pack", "fastapi_pack", "flask_pack", "nextjs_pack", "supabase_pack"}
    for row in data["packs"]:
        assert "version" in row and "detected" in row


def test_product_dialect_json_facts_hold_every_route_and_unknown_site(flask_result, flask_dialects):
    data = json.loads((Path(flask_result.run_dir) / orch.DIALECT_FILENAME).read_text(encoding="utf-8"))
    fpack = [f for f in flask_dialects.facts if f.pack == "flask_pack"][0]
    on_disk = data["facts"]["flask_pack"]
    assert len(on_disk["routes"]) == len(fpack.routes)
    assert len(on_disk["unknown_sites"]) == len(fpack.unknown_sites) == 1


def test_product_dialect_json_is_written_lf_and_utf8(flask_result):
    raw = (Path(flask_result.run_dir) / orch.DIALECT_FILENAME).read_bytes()
    assert b"\r\n" not in raw
    raw.decode("utf-8")


def test_read_dialects_round_trips_the_written_report(flask_result, flask_dialects):
    reread = orch.read_dialects(flask_result.run_dir)
    assert reread.packs == flask_dialects.packs
    assert reread.notes == flask_dialects.notes
    assert len(reread.facts) == len(flask_dialects.facts)
    for a, b in zip(reread.facts, flask_dialects.facts):
        assert a.pack == b.pack and a.routes == b.routes and a.unknown_sites == b.unknown_sites
        assert a.blind == b.blind


def test_read_dialects_is_fail_closed_on_a_missing_file(tmp_path):
    report = orch.read_dialects(tmp_path)
    assert report.is_silent() is True


def test_read_dialects_is_fail_closed_on_damaged_json_and_on_a_wrong_version(tmp_path):
    (tmp_path / orch.DIALECT_FILENAME).write_bytes(b"{not json")
    assert orch.read_dialects(tmp_path).is_silent() is True

    tmp_path2 = tmp_path / "v2"
    tmp_path2.mkdir()
    (tmp_path2 / orch.DIALECT_FILENAME).write_text(json.dumps({"v": 2}), encoding="utf-8")
    assert orch.read_dialects(tmp_path2).is_silent() is True


def test_read_dialects_ignores_unknown_keys_and_skips_malformed_rows(tmp_path):
    data = {
        "v": 1, "generated_at": "x", "notes": [], "packs": [],
        "future_field": "whatever",
        "facts": {"flask_pack": {"version": "1", "routes": [{"method": "GET"}], "unknown_sites": []}},
    }
    (tmp_path / orch.DIALECT_FILENAME).write_text(json.dumps(data), encoding="utf-8")
    report = orch.read_dialects(tmp_path)
    assert report.facts[0].pack == "flask_pack"
    assert report.facts[0].routes == ()  # the malformed row (missing 'path') was dropped


# ===========================================================================
# Library rendering -- pills, the routes and dialects panels, absence
# ===========================================================================


def _unit_stub(uid, lang="py", lines=10, routedness=""):
    return model.Unit(id=uid, uid=uid, lang=lang, lines=lines, routedness=routedness,
                       grouping_key="{0}:(root)".format(lang))


def _model_stub():
    """A minimal stand-in for a MapModel, carrying just enough shape for
    _unit_row/_fold_*/_routes_block to run over a synthetic unit without a
    real engine scan."""
    return SimpleNamespace(
        edges_damaged=False, tables={}, coverage=model.CoverageReport(),
        includes={}, included_by={}, references={}, referenced_by={},
        calls={}, called_by={}, units={}, derived_grouping=False)


# ---------------------------------------------------------------------------
# One anchor on the route row, the sentence's own subject
# ---------------------------------------------------------------------------


def _with_flask_pack_replaced(monkeypatch, **overrides):
    """Swaps flask_pack.PACK for a dataclasses.replace()'d copy (frozen, so
    it cannot be mutated in place) inside contract.all_packs()'s returned
    tuple -- the only way to make ONE pack misbehave without touching the
    other two, since DialectPack itself is frozen."""
    broken = dataclasses.replace(flask_pack.PACK, **overrides)
    real_all_packs = contract.all_packs

    def fake_all_packs():
        return tuple(broken if p.name == "flask_pack" else p for p in real_all_packs())

    monkeypatch.setattr(orch.dcontract, "all_packs", fake_all_packs)


def test_a_failing_pack_never_leaves_a_half_written_product_dialect_file(
        monkeypatch, flask_plan, flask_result, flask_model_):
    def boom(files, model_):
        raise ValueError("boom-write")
    _with_flask_pack_replaced(monkeypatch, extract=boom)
    try:
        orch.run_dialects(flask_plan, flask_result, flask_model_)
        data = json.loads((Path(flask_result.run_dir) / orch.DIALECT_FILENAME).read_text(encoding="utf-8"))
    finally:
        monkeypatch.undo()
        orch.run_dialects(flask_plan, flask_result, flask_model_)  # restore the file on disk
    row = [p for p in data["packs"] if p["name"] == "flask_pack"][0]
    assert row["failed"] is True
    assert "flask_pack" not in data["facts"]


# The report-level containment, pinned directly against
# `ambit_map/orchestrate.py`: `orchestrate.run_dialects` returns a
# PackResult.failed row, `error` names the exception, and the OTHER packs
# are unaffected.
def test_a_pack_that_raises_in_detect_is_contained_and_named(monkeypatch, flask_plan, flask_result, flask_model_):
    def boom(probe):
        raise ValueError("boom-detect")
    _with_flask_pack_replaced(monkeypatch, detect=boom)
    try:
        report = orch.run_dialects(flask_plan, flask_result, flask_model_)
    finally:
        monkeypatch.undo()
        orch.run_dialects(flask_plan, flask_result, flask_model_)  # restore the file on disk
    by_name = {p.name: p for p in report.packs}
    assert by_name["flask_pack"].failed is True
    assert "boom-detect" in by_name["flask_pack"].error
    assert by_name["fastapi_pack"].failed is False


def test_map_repo_detects_no_pack_at_all(map_plan, map_result, map_model_):
    report = orch.run_dialects(map_plan, map_result, map_model_)
    assert report.is_silent() is True
    assert all(not p.detected for p in report.packs)
    assert len(report.packs) == 5


# "/library", "/graph" and "/search" are not served addresses -- only "/",
# "/health", "/ping" and "/stop" answer, and srv.route(path, "") answers
# "notfound" (a plain string) for any of the three rather than the dict
# srv.render() needs. lib.render_library/graph.py/page.py are all
# shipping code, so this builds the exact dict route() gives each of
# these three paths with no query string, keeping the tests below
# calling straight into the real rendering path instead of an address
# that does not answer.
def _route_for(active):
    return {"active": active, "seed": None, "n_cap": None, "pinned": None,
            "q": "", "uncap": frozenset(), "f": None, "u": None, "t": None,
            "src": None, "dst": None, "depth": None, "table_q": None,
            "fresh": False}


# ===========================================================================
# Served flask_repo integration + timing + PYTHONHASHSEED
# ===========================================================================


def test_a_rescan_rewrites_product_dialect_json_in_the_new_run_dir(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(FLASK_REPO, repo)
    out = tmp_path / "out"
    p = orch.plan(str(repo), out=str(out))
    result, m = orch.bootstrap(p)
    old_run = result.run_dir
    httpd, state = srv.build_server(p, result, m, port=0)
    try:
        state.last_attempt = None
        with (repo / "app.py").open("a", encoding="utf-8", newline="\n") as fh:
            fh.write("""

@app.route("/again")
def again():
    return "ok"
""")
        state.ensure_fresh()
        assert Path(state.run_dir).exists()
        assert (Path(state.run_dir) / orch.DIALECT_FILENAME).exists()
        assert state.run_dir != old_run
    finally:
        httpd.server_close()


_DIALECT_SUBPROC_SNIPPET = (
    "import sys, json\n"
    "from pathlib import Path\n"
    "from ambit_map import orchestrate as orch, load\n"
    "p = orch.plan(sys.argv[1], out=sys.argv[2])\n"
    "result = orch.run_scan(p)\n"
    "m = load.load_run(result.run_dir)\n"
    "orch.run_dialects(p, result, m)\n"
    "data = json.loads((Path(result.run_dir) / orch.DIALECT_FILENAME).read_text(encoding='utf-8'))\n"
    "data.pop('generated_at', None)\n"  # the scan's own wall-clock stamp -- volatile, not the point
    "text = json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False)\n"
    # .buffer.write, never .write -- Windows' default console codepage
    # cannot encode the sentences' own em dashes.
    "sys.stdout.buffer.write(text.encode('utf-8'))\n"
)


def test_dialect_facts_are_byte_stable_across_two_pythonhashseed_subprocesses(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(FLASK_REPO, repo)
    outs = []
    for seed, outdir in (("0", tmp_path / "out0"), ("1", tmp_path / "out1")):
        env = dict(os.environ)
        env["PYTHONHASHSEED"] = seed
        proc = subprocess.run(
            [sys.executable, "-c", _DIALECT_SUBPROC_SNIPPET, str(repo), str(outdir)],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", env=env, timeout=120)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        outs.append(proc.stdout)
    assert outs[0] == outs[1]


_TS_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
_AGE_RE = re.compile(r"code read .*? ago")
# A page may carry the scan's own REAL absolute run dir, or a path below
# it, in its text. Two independent `orch.bootstrap` calls in this test mint two DIFFERENT
# run-<timestamp> dirs even under the same PYTHONHASHSEED, so that path is
# volatile for a reason that has nothing to do with hash-seed determinism.
# Normalized the same way _TS_RE/_AGE_RE already normalize the other two
# per-run volatile spellings on this page.
_RUNDIR_PATH_RE = re.compile(r"[A-Za-z]:[\\/][^<\"]*?run-\d{8}T\d{6}Z(?:-\d+)?[^<\"]*")

_RENDER_SUBPROC_SNIPPET = (
    "import sys\n"
    "from ambit_map import orchestrate as orch, serve as srv\n"
    "p = orch.plan(sys.argv[1], out=sys.argv[2])\n"
    "result, m = orch.bootstrap(p)\n"
    "html = srv.render_once(p, result, m)\n"
    "sys.stdout.buffer.write(html.encode('utf-8'))\n"
)


# A run names itself after the moment it happened, and that name reaches the
# page. Two scans are two runs, so those names differ and are meant to: what
# is being checked is that NOTHING ELSE does. The mask covers exactly the
# run's own identity -- the stamp a run is named by, wherever it appears,
# and the full path of the directory it wrote into -- and nothing beyond it.
_RUNDIR_NAME_RE = re.compile(r"run-\d{8}T\d{6}Z(?:-\d+)?")


def _sanitize_volatile(html):
    html = _TS_RE.sub("<TS>", html)
    html = _AGE_RE.sub("code read <AGE> ago", html)
    html = _RUNDIR_PATH_RE.sub("<RUNDIR-PATH>", html)
    return _RUNDIR_NAME_RE.sub("<RUNDIR>", html)


def test_the_rendered_page_is_byte_stable_across_two_pythonhashseed_subprocesses(tmp_path):
    """The same code, mapped twice, draws the same page -- so nothing in it
    is decided by the order a set happened to iterate in.

    The comparison masks the run's own identity and nothing else: the page
    names the run it came from, and that name is SUPPOSED to differ between
    two scans. Everything outside the mask must still match exactly, and a
    difference there is a defect, not a reason to widen the mask."""
    repo = tmp_path / "repo"
    shutil.copytree(FLASK_REPO, repo)
    outs = []
    for seed, outdir in (("0", tmp_path / "out2_0"), ("1", tmp_path / "out2_1")):
        env = dict(os.environ)
        env["PYTHONHASHSEED"] = seed
        proc = subprocess.run(
            [sys.executable, "-c", _RENDER_SUBPROC_SNIPPET, str(repo), str(outdir)],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", env=env, timeout=120)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        outs.append(_sanitize_volatile(proc.stdout))
    assert outs[0] == outs[1]


@pytest.mark.timing
def test_the_flask_repo_integration_runs_inside_the_timing_budget(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(FLASK_REPO, repo)
    out = tmp_path / "out"
    t0 = time.monotonic()
    p = orch.plan(str(repo), out=str(out))
    result, m = orch.bootstrap(p)
    orch.run_dialects(p, result, m)
    srv.render_once(p, result, m)
    elapsed = time.monotonic() - t0
    assert elapsed < TIMING_CEILING_SECONDS


# ===========================================================================
# Registry sentences, escaping, voice edits, greeting
# ===========================================================================

def test_sentence_18_is_byte_exact():
    out = reg.route_sentence("decorator", A="a", method="GET", path="/p", via="app.route", n=3)
    assert out == "a serves GET /p — declared by the app.route decorator at line 3."


def test_sentence_19_is_byte_exact():
    out = reg.route_sentence("express", A="a", method="GET", path="/p", via="app.get", n=3)
    assert out == "a handles GET /p — registered on the app.get object at line 3."


def test_route_sentence_escapes_every_slot_and_survives_braces_in_hostile_data():
    out = reg.route_sentence("decorator", A="a", method="GET", path="{A}<script>", via="app.route", n=1)
    assert "\x00" not in out
    assert "<script>" not in out
    assert "&lt;script&gt;" in out


def test_route_sentence_leaves_no_unfilled_slot_token():
    out = reg.route_sentence("decorator", A="a", method="GET", path="/p", via="app.route")
    assert "(unknown)" in out
    assert "{" not in out


def test_route_sentence_style_maps_express_pack_to_the_express_voice():
    assert reg.route_style_for("express_pack") == "express"
    assert reg.route_style_for("flask_pack") == "decorator"
    assert reg.route_style_for("fastapi_pack") == "decorator"
    assert reg.route_style_for("something_else") == "decorator"


def test_route_unknown_sentence_default_says_the_url_is_unknown():
    # Voice-grammar golden: the rendered
    # sentence must read exactly this, verbatim, byte for byte.
    out = reg.route_unknown_sentence("a.py", 3, reg.DIALECT_UNKNOWN_ROUTE_PATH)
    assert out == ("a.py declares a route at line 3 whose path is built at runtime "
                    "— which URL it serves is not statically known.")


def test_route_unknown_sentence_for_methods_names_http_methods_not_the_url_and_surfaces_the_path():
    # Voice-grammar golden: verbatim.
    out = reg.route_unknown_sentence("a.py", 3, reg.DIALECT_UNKNOWN_ROUTE_METHODS, path="/widgets")
    assert out == ("a.py declares a route to /widgets at line 3 whose methods list is built "
                    "at runtime — which HTTP methods it answers is not statically known.")
    assert "URL it serves is not statically known" not in out


def test_route_unknown_sentence_falls_back_to_the_url_template_when_no_path_is_known():
    # A methods-unknown why with NO path (should never happen from a real
    # pack, since methods are only checked after the path is known) must
    # still fail safe to the default template rather than emit a sentence
    # with an empty path slot.
    out = reg.route_unknown_sentence("a.py", 3, reg.DIALECT_UNKNOWN_ROUTE_METHODS)
    assert out == ("a.py declares a route at line 3 whose methods list is built at runtime "
                    "— which URL it serves is not statically known.")


def test_route_unknown_sentence_for_an_unparseable_declaration_says_the_read_stopped_partway():
    # Voice-grammar golden: the
    # unparseable-declaration case (the pack's own DIALECT_UNKNOWN_CALL
    # why-value) is neither the path-unknown nor the methods-unknown
    # shape -- it gets its own template, checked verbatim.
    out = reg.route_unknown_sentence("a.py", 3, reg.DIALECT_UNKNOWN_CALL)
    assert out == ("a.py declares a route at line 3 that this scan could not read to "
                    "the end — the declaration's parentheses do not close in this "
                    "file; shown honestly rather than guessed.")
    assert "URL it serves is not statically known" not in out
    assert "HTTP methods it answers" not in out


def test_route_unknown_sentence_prefers_the_unparseable_template_even_with_a_path():
    # DIALECT_UNKNOWN_CALL is checked FIRST in route_unknown_sentence, so
    # even a (never-should-happen-from-a-real-pack) call that also carries
    # a path still gets the unparseable template, not the methods one --
    # an unparseable declaration was never read far enough to know a path.
    out = reg.route_unknown_sentence("a.py", 3, reg.DIALECT_UNKNOWN_CALL, path="/widgets")
    assert out == ("a.py declares a route at line 3 that this scan could not read to "
                    "the end — the declaration's parentheses do not close in this "
                    "file; shown honestly rather than guessed.")


def test_the_registry_sentences_are_byte_exact():
    # 24 edge kinds, include/import.java ranked inside the include family
    # -- see registry.py's _ROWS comment,
    # tests/test_map_w1_reexport_member_resolved.py and
    # tests/test_map_registry.py's own twenty-four-key tests.
    assert len(reg.EDGE_KINDS) == 24
    ranks = sorted(e["rank"] for e in reg.EDGE_KINDS.values())
    assert ranks == list(range(1, 25))
    assert reg.sentence("table/read", A="a", t="widgets") == "a reads the widgets table."
    assert reg.sentence("self", A="a") == (
        "a refers to itself — a self-edge, quarantined rather than drawn as a loop.")


def test_widen_label_is_now_show_all():
    assert reg.WIDEN_LABEL == "show all"
    assert "when this page is served" not in reg.WIDEN_LABEL


def test_the_saved_page_says_once_what_works_without_a_running_map(
        flask_plan, flask_result, flask_model_):
    """A saved map tells a reader that its controls work from the file. Said
    twice it reads as a page arguing with itself; not said at all, a reader
    has no way to know whether the search in front of them is live, and a
    wrong guess either way costs them the control.

    The sentence is the builder's, which pins its wording; what is pinned
    here is that a page this product saves carries it, exactly once."""
    out = srv.render_once(flask_plan, flask_result, flask_model_)
    assert out.lower().count("running server") == 1


def test_the_greeting_pluralises_files_units_and_tables():
    result = SimpleNamespace(files=9, census="c", seconds=1.0, pruned=(), run_dir=Path("x"), kept=2,
                              preflight_files=0, envelope=orch.ENVELOPE_FILES)
    m = SimpleNamespace(units={i: None for i in range(9)}, tables={0: None})
    out = orch.greeting(result, m, 8787)
    assert "9 files" in out
    assert "9 units" in out
    assert "1 table" in out


def test_the_greeting_still_names_the_brand_once_and_reads_no_clock():
    result = SimpleNamespace(files=9, census="c", seconds=1.0, pruned=(), run_dir=Path("x"), kept=2,
                              preflight_files=0, envelope=orch.ENVELOPE_FILES)
    m = SimpleNamespace(units={}, tables={})
    out = orch.greeting(result, m, 8787)
    assert out.count("AmbitGraph") == 1
    src = (ROOT / "ambit_map" / "registry.py").read_text(encoding="utf-8")
    for bad in ("now(", "utcnow", "time.time("):
        assert bad not in src


# ===========================================================================
# Routedness pill
# ===========================================================================


# ===========================================================================
# Search rail active state
# ===========================================================================


# ===========================================================================
# Graph geometry
# ===========================================================================


def _rect_of(cx, cy, w, h):
    return (cx - w / 2.0, cy - h / 2.0, cx + w / 2.0, cy + h / 2.0)


def _point_in_rect(px, py, rect):
    x0, y0, x1, y1 = rect
    return x0 <= px <= x1 and y0 <= py <= y1


def _convex_polys_overlap_sat(corners_a, corners_b):
    """True if two convex polygons (each a list of (x, y) corners in order
    round the shape -- a rectangle's 4 or a triangle's 3, any convex
    count) overlap, by the separating axis theorem: two convex shapes are
    disjoint iff some edge-normal of EITHER shape is an axis on which
    their projections do not overlap. Exact for a rotated shape against an
    axis-aligned one (unlike bounding one shape in the other's axis-
    aligned box first, which is conservative enough to report touches
    that are not really there)."""
    def edge_axes(corners):
        axes = []
        for i in range(len(corners)):
            x1, y1 = corners[i]
            x2, y2 = corners[(i + 1) % len(corners)]
            axes.append((-(y2 - y1), x2 - x1))
        return axes

    for ax, ay in edge_axes(corners_a) + edge_axes(corners_b):
        proj_a = [cx * ax + cy * ay for cx, cy in corners_a]
        proj_b = [cx * ax + cy * ay for cx, cy in corners_b]
        if max(proj_a) < min(proj_b) or max(proj_b) < min(proj_a):
            return False  # this axis separates them
    return True


# ===========================================================================
# Page weight, ontology, hostile escaping
# ===========================================================================


# ===========================================================================
# nextjs_pack + supabase_pack + the contract/registry/library
# changes that make room for them.
# ===========================================================================

@pytest.fixture(scope="session")
def _nextjs_engine(tmp_path_factory):
    base = tmp_path_factory.mktemp("map_dialects_nextjs")
    repo = base / "repo"
    shutil.copytree(NEXTJS_REPO, repo)
    out = base / "out"
    p = orch.plan(str(repo), out=str(out))
    result = orch.run_scan(p)
    return p, result


@pytest.fixture(scope="session")
def nextjs_plan(_nextjs_engine):
    return _nextjs_engine[0]


@pytest.fixture(scope="session")
def nextjs_result(_nextjs_engine):
    return _nextjs_engine[1]


@pytest.fixture(scope="session")
def nextjs_model_(nextjs_result):
    m = load.load_run(nextjs_result.run_dir)
    assert isinstance(m, model.MapModel), m
    return m


@pytest.fixture(scope="session")
def nextjs_dialects(nextjs_plan, nextjs_result, nextjs_model_):
    return orch.run_dialects(nextjs_plan, nextjs_result, nextjs_model_)


@pytest.fixture(scope="session")
def _supabase_engine(tmp_path_factory):
    base = tmp_path_factory.mktemp("map_dialects_supabase")
    repo = base / "repo"
    shutil.copytree(SUPABASE_REPO, repo)
    out = base / "out"
    p = orch.plan(str(repo), out=str(out))
    result = orch.run_scan(p)
    return p, result


@pytest.fixture(scope="session")
def supabase_plan(_supabase_engine):
    return _supabase_engine[0]


@pytest.fixture(scope="session")
def supabase_result(_supabase_engine):
    return _supabase_engine[1]


@pytest.fixture(scope="session")
def supabase_model_(supabase_result):
    m = load.load_run(supabase_result.run_dir)
    assert isinstance(m, model.MapModel), m
    return m


@pytest.fixture(scope="session")
def supabase_dialects(supabase_plan, supabase_result, supabase_model_):
    return orch.run_dialects(supabase_plan, supabase_result, supabase_model_)


# ---------------------------------------------------------------------------
# contract.py -- RpcRef / BucketRef shapes, sorters, all_packs, JSON round-trip
# ---------------------------------------------------------------------------

def test_every_pack_declares_a_version_and_a_nonempty_blind_tuple_covers_five():
    for pack in contract.all_packs():
        assert pack.version == _EXPECTED_PACK_VERSION[pack.name]
        blind = _blind_of(pack)
        assert len(blind) >= 2


def test_new_dialect_dataclasses_are_frozen_and_reject_rebinding():
    r = contract.RpcRef(name="f", uid="a.js", line=1, api="supabase.rpc")
    with pytest.raises(dataclasses.FrozenInstanceError):
        r.__setattr__("name", "x")
    b = contract.BucketRef(name="bkt", uid="a.js", line=1, api="supabase.storage.from")
    with pytest.raises(dataclasses.FrozenInstanceError):
        b.__setattr__("name", "x")


def test_rpcref_and_bucketref_carry_only_the_four_declared_fields():
    assert [f.name for f in dataclasses.fields(contract.RpcRef)] == ["name", "uid", "line", "api"]
    assert [f.name for f in dataclasses.fields(contract.BucketRef)] == ["name", "uid", "line", "api"]


def test_sort_rpc_refs_sorts_by_name_uid_line_api():
    rows = (
        contract.RpcRef(name="z", uid="b.js", line=1, api="supabase.rpc"),
        contract.RpcRef(name="a", uid="b.js", line=2, api="supabase.rpc"),
        contract.RpcRef(name="a", uid="a.js", line=1, api="supabase.rpc"),
    )
    out = contract.sort_rpc_refs(rows)
    assert out == tuple(sorted(rows, key=lambda r: (r.name, r.uid, r.line, r.api)))
    assert out[0].uid == "a.js"


def test_sort_bucket_refs_sorts_by_name_uid_line_api():
    rows = (
        contract.BucketRef(name="z", uid="b.js", line=1, api="supabase.storage.from"),
        contract.BucketRef(name="a", uid="b.js", line=2, api="supabase.storage.from"),
        contract.BucketRef(name="a", uid="a.js", line=1, api="supabase.storage.from"),
    )
    out = contract.sort_bucket_refs(rows)
    assert out == tuple(sorted(rows, key=lambda r: (r.name, r.uid, r.line, r.api)))
    assert out[0].uid == "a.js"


def test_sort_mounts_sorts_by_prefix_router_name_uid_line():
    rows = (
        contract.Mount(prefix="/z", router_name="r", uid="b.js", line=1),
        contract.Mount(prefix="/a", router_name="z", uid="b.js", line=2),
        contract.Mount(prefix="/a", router_name="a", uid="a.js", line=1),
    )
    out = contract.sort_mounts(rows)
    assert out == tuple(sorted(rows, key=lambda r: (r.prefix, r.router_name, r.uid, r.line)))
    assert out[0].router_name == "a"


def test_product_dialect_json_carries_the_rpc_and_bucket_rows_as_objects():
    facts = contract.DialectFacts(
        pack="supabase_pack", version="1",
        rpc_refs=(contract.RpcRef(name="f", uid="a.js", line=1, api="supabase.rpc"),),
        bucket_refs=(contract.BucketRef(name="bkt", uid="a.js", line=2, api="supabase.storage.from"),))
    report = contract.DialectReport(facts=(facts,))
    payload = contract.report_to_json(report, "2026-08-25T00:00:00Z")
    row = payload["facts"]["supabase_pack"]
    assert row["rpc_refs"] == [{"name": "f", "uid": "a.js", "line": 1, "api": "supabase.rpc"}]
    assert row["bucket_refs"] == [{"name": "bkt", "uid": "a.js", "line": 2, "api": "supabase.storage.from"}]


def test_product_dialect_json_carries_the_mount_rows_as_objects():
    facts = contract.DialectFacts(
        pack="express_pack", version="2",
        mounts=(contract.Mount(prefix="/admin", router_name="adminRouter", uid="a.js", line=6),))
    report = contract.DialectReport(facts=(facts,))
    payload = contract.report_to_json(report, "2026-08-29T00:00:00Z")
    row = payload["facts"]["express_pack"]
    assert row["mounts"] == [{"prefix": "/admin", "router_name": "adminRouter", "uid": "a.js", "line": 6}]


def test_read_dialects_round_trips_every_supabase_fact():
    facts = contract.DialectFacts(
        pack="supabase_pack", version="1",
        table_refs=(contract.TableRef(table="t", op="read", uid="a.js", line=1, api="supabase.from"),),
        rpc_refs=(contract.RpcRef(name="f", uid="a.js", line=2, api="supabase.rpc"),),
        bucket_refs=(contract.BucketRef(name="bkt", uid="a.js", line=3, api="supabase.storage.from"),),
        blind=(reg.SUPABASE_BLIND_LOCAL,))
    report = contract.DialectReport(facts=(facts,))
    payload = contract.report_to_json(report, "x")
    back = contract.report_from_json(payload)
    assert back.facts[0].table_refs == facts.table_refs
    assert back.facts[0].rpc_refs == facts.rpc_refs
    assert back.facts[0].bucket_refs == facts.bucket_refs


def test_read_dialects_round_trips_every_mount_fact():
    facts = contract.DialectFacts(
        pack="express_pack", version="2",
        mounts=(contract.Mount(prefix="/admin", router_name="adminRouter", uid="a.js", line=6),),
        blind=(reg.EXPRESS_BLIND_MOUNT,))
    report = contract.DialectReport(facts=(facts,))
    payload = contract.report_to_json(report, "x")
    back = contract.report_from_json(payload)
    assert back.facts[0].mounts == facts.mounts


def test_read_dialects_reads_a_pre_w3_artifact_with_no_mounts_key_as_empty():
    # the absence law (as for the `manifests` field): an artifact written
    # before the `mounts` field existed carries no "mounts" key at all.
    data = {"v": 1, "generated_at": "x", "notes": [], "packs": [],
            "facts": {"express_pack": {"version": "1",
                                        "routes": [{"method": "GET", "path": "/a", "uid": "a.js",
                                                    "line": 1, "via": "app.get"}]}}}
    report = contract.report_from_json(data)
    assert report.facts[0].mounts == ()
    assert len(report.facts[0].routes) == 1


def test_read_dialects_round_trips_every_router_decl_fact():
    # An additive field -- same shape as mounts above.
    facts = contract.DialectFacts(
        pack="fastapi_pack", version="2",
        router_decls=(contract.RouterDecl(name="router", uid="a.py", line=2),),
        blind=(reg.FASTAPI_BLIND_MOUNT,))
    report = contract.DialectReport(facts=(facts,))
    payload = contract.report_to_json(report, "x")
    back = contract.report_from_json(payload)
    assert back.facts[0].router_decls == facts.router_decls


def test_read_dialects_reads_a_pre_router_decls_artifact_with_no_key_as_empty():
    # the absence law: an artifact written before the `router_decls` field
    # existed carries no such key at all.
    data = {"v": 1, "generated_at": "x", "notes": [], "packs": [],
            "facts": {"fastapi_pack": {"version": "2",
                                        "mounts": [{"prefix": "/a", "router_name": "r",
                                                     "uid": "a.py", "line": 1}]}}}
    report = contract.report_from_json(data)
    assert report.facts[0].router_decls == ()
    assert len(report.facts[0].mounts) == 1


def test_read_dialects_drops_a_bare_string_router_decl_row():
    data = {"v": 1, "generated_at": "x", "notes": [], "packs": [],
            "facts": {"fastapi_pack": {"version": "2", "router_decls": ["also_bare"]}}}
    report = contract.report_from_json(data)
    assert report.facts[0].router_decls == ()


def test_read_dialects_drops_a_bare_string_rpc_bucket_or_mount_row():
    data = {"v": 1, "generated_at": "x", "notes": [], "packs": [],
            "facts": {"supabase_pack": {"version": "1", "rpc_refs": ["not_an_object"],
                                          "bucket_refs": ["also_bare"]},
                      "express_pack": {"version": "2", "mounts": ["also_bare"]}}}
    report = contract.report_from_json(data)
    by_pack = {f.pack: f for f in report.facts}
    assert by_pack["supabase_pack"].rpc_refs == ()
    assert by_pack["supabase_pack"].bucket_refs == ()
    assert by_pack["express_pack"].mounts == ()


def test_read_dialects_drops_a_malformed_rpc_row_without_losing_its_siblings():
    data = {"v": 1, "generated_at": "x", "notes": [], "packs": [],
            "facts": {"supabase_pack": {"version": "1",
                                          "rpc_refs": [{"name": "f", "line": 1, "api": "supabase.rpc"},
                                                       {"name": "g", "uid": "a.js", "line": 2, "api": "supabase.rpc"}]}}}
    report = contract.report_from_json(data)
    assert len(report.facts[0].rpc_refs) == 1
    assert report.facts[0].rpc_refs[0].name == "g"


def test_read_dialects_drops_a_malformed_mount_row_without_losing_its_siblings():
    data = {"v": 1, "generated_at": "x", "notes": [], "packs": [],
            "facts": {"express_pack": {"version": "2",
                                        "mounts": [{"prefix": "/a", "uid": "a.js", "line": 1},
                                                   {"prefix": "/b", "router_name": "r", "uid": "a.js",
                                                    "line": 2}]}}}
    report = contract.report_from_json(data)
    assert len(report.facts[0].mounts) == 1
    assert report.facts[0].mounts[0].prefix == "/b"


def test_the_schema_version_is_still_one():
    assert contract.SCHEMA_VERSION == 1


# ---------------------------------------------------------------------------
# nextjs_pack -- pure derivation matrix
# ---------------------------------------------------------------------------

_NEXTJS_MATRIX = [
    ("pages/index.tsx", ("PAGE", "/")),
    ("pages/about.tsx", ("PAGE", "/about")),
    ("pages/posts/[id].tsx", ("PAGE", "/posts/[id]")),
    ("pages/docs/[...slug].tsx", ("PAGE", "/docs/[...slug]")),
    ("pages/shop/[[...all]].tsx", ("PAGE", "/shop/[[...all]]")),
    ("pages/api/hello.ts", ("ROUTE", "/api/hello")),
    ("pages/api/index.ts", ("ROUTE", "/api")),
    ("pages/api/v1/[id].ts", ("ROUTE", "/api/v1/[id]")),
    ("pages/_app.tsx", None),
    ("pages/_document.tsx", None),
    ("pages/_error.tsx", None),
    ("pages/blog/_app.tsx", ("PAGE", "/blog/_app")),
    ("src/pages/about.tsx", ("PAGE", "/about")),
    ("app/page.tsx", ("PAGE", "/")),
    ("app/dash/page.tsx", ("PAGE", "/dash")),
    ("app/(marketing)/pricing/page.tsx", ("PAGE", "/(marketing)/pricing")),
    ("app/@modal/photo/page.tsx", ("PAGE", "/@modal/photo")),
    ("app/api/items/route.ts", ("ROUTE", "/api/items")),
    ("app/route.ts", ("ROUTE", "/")),
    ("src/app/dash/page.tsx", ("PAGE", "/dash")),
    ("app/dash/layout.tsx", None),
    ("app/dash/loading.tsx", None),
    ("app/dash/page.css", None),
    ("app/dash/page.d.ts", None),
    ("lib/format.ts", None),
    ("pages.tsx", None),
    ("pages/", None),
    ("", None),
]


def test_nextjs_route_for_derives_every_pages_router_path():
    for uid, expected in _NEXTJS_MATRIX:
        if not uid.startswith("pages/") or uid.startswith("pages/blog") or "src/pages" in uid:
            continue
        assert nextjs_pack.route_for(uid) == expected, uid


def test_nextjs_route_for_derives_every_app_router_path():
    for uid, expected in _NEXTJS_MATRIX:
        if not uid.startswith("app/") and "src/app" not in uid:
            continue
        assert nextjs_pack.route_for(uid) == expected, uid


def test_nextjs_route_for_full_matrix_hand_verified():
    for uid, expected in _NEXTJS_MATRIX:
        assert nextjs_pack.route_for(uid) == expected, uid


def test_nextjs_route_for_keeps_route_groups_and_parallel_slots_as_written():
    assert nextjs_pack.route_for("app/(marketing)/pricing/page.tsx") == ("PAGE", "/(marketing)/pricing")
    assert nextjs_pack.route_for("app/@modal/photo/page.tsx") == ("PAGE", "/@modal/photo")


def test_nextjs_route_for_marks_pages_api_files_as_route_and_every_other_page_as_page():
    assert nextjs_pack.route_for("pages/api/hello.ts") == ("ROUTE", "/api/hello")
    assert nextjs_pack.route_for("pages/about.tsx") == ("PAGE", "/about")


def test_nextjs_route_for_excludes_app_document_and_error_only_at_the_pages_root():
    assert nextjs_pack.route_for("pages/_app.tsx") is None
    assert nextjs_pack.route_for("pages/blog/_app.tsx") == ("PAGE", "/blog/_app")


def test_nextjs_route_for_ignores_every_non_route_app_file():
    for uid in ("app/dash/layout.tsx", "app/dash/loading.tsx", "app/dash/page.css", "app/dash/page.d.ts"):
        assert nextjs_pack.route_for(uid) is None, uid


def test_nextjs_route_for_strips_a_leading_src_segment():
    assert nextjs_pack.route_for("src/pages/about.tsx") == nextjs_pack.route_for("pages/about.tsx")
    assert nextjs_pack.route_for("src/app/dash/page.tsx") == nextjs_pack.route_for("app/dash/page.tsx")


def test_nextjs_route_for_returns_none_for_a_file_outside_pages_and_app():
    for uid in ("lib/format.ts", "pages.tsx", "", "pages/"):
        assert nextjs_pack.route_for(uid) is None, uid


def test_nextjs_route_for_returns_none_for_an_extension_it_does_not_route():
    for uid in ("pages/style.css", "pages/notes.md", "pages/data.json"):
        assert nextjs_pack.route_for(uid) is None, uid


def test_nextjs_route_for_never_raises_on_hostile_input():
    for uid in (None, 123, [], "pages/[weird/../path].tsx", "app/" + "x" * 500 + "/page.tsx"):
        try:
            nextjs_pack.route_for(uid)
        except Exception as exc:
            pytest.fail("route_for raised on {0!r}: {1}".format(uid, exc))


# ---------------------------------------------------------------------------
# nextjs_pack -- detect
# ---------------------------------------------------------------------------

def test_nextjs_detect_is_true_for_dependencies_and_devdependencies():
    assert nextjs_pack.detect(contract.Probe(package_json=_read("nextjs/pkg_yes.json"))) is True
    assert nextjs_pack.detect(contract.Probe(package_json=_read("nextjs/pkg_dev.json"))) is True


def test_nextjs_detect_is_false_for_a_lookalike_dependency():
    assert nextjs_pack.detect(contract.Probe(package_json=_read("nextjs/pkg_lookalike.json"))) is False


def test_nextjs_detect_is_false_for_an_empty_probe_and_an_unparseable_manifest():
    assert nextjs_pack.detect(contract.Probe()) is False
    probe = contract.Probe(package_json=_read("nextjs/pkg_broken.json"))
    assert nextjs_pack.detect(probe) is False
    assert reg.DIALECT_PACKAGE_JSON_UNREADABLE in contract.probe_notes(probe)


# ---------------------------------------------------------------------------
# nextjs_pack -- extract
# ---------------------------------------------------------------------------

def test_nextjs_extract_reads_no_source_text_at_all():
    m = _fake_model(["pages/about.tsx"])
    a = nextjs_pack.extract([("pages/about.tsx", "")], m)
    b = nextjs_pack.extract([("pages/about.tsx", "garbage {{{ not even valid js")], m)
    assert a.routes == b.routes


def test_nextjs_extract_emits_no_unknown_site_ever(nextjs_dialects):
    facts = [f for f in nextjs_dialects.facts if f.pack == "nextjs_pack"][0]
    assert facts.unknown_sites == ()


def test_nextjs_extract_stamps_line_zero_and_via_file_location(nextjs_dialects):
    facts = [f for f in nextjs_dialects.facts if f.pack == "nextjs_pack"][0]
    assert facts.routes
    for r in facts.routes:
        assert r.line == 0
        assert r.via == "file location"


def test_nextjs_extract_emits_no_fact_for_a_uid_the_model_does_not_carry():
    m = _fake_model(["something-else.tsx"])
    facts = nextjs_pack.extract([("pages/about.tsx", "")], m)
    assert facts.routes == ()


def test_nextjs_extract_declares_all_four_blind_sentences_verbatim(nextjs_dialects):
    facts = [f for f in nextjs_dialects.facts if f.pack == "nextjs_pack"][0]
    assert facts.blind == (reg.NEXTJS_BLIND_ROUTE_GROUPS, reg.NEXTJS_BLIND_CONFIG,
                            reg.NEXTJS_BLIND_HANDLERS, reg.NEXTJS_BLIND_LOCAL)


_NEXTJS_HAND_COUNT = sorted([
    ("PAGE", "/", "pages/index.tsx", 0, "file location"),
    ("PAGE", "/about", "pages/about.tsx", 0, "file location"),
    ("ROUTE", "/api/hello", "pages/api/hello.ts", 0, "file location"),
    ("ROUTE", "/api/items", "app/api/items/route.ts", 0, "file location"),
    ("PAGE", "/dash", "app/dash/page.tsx", 0, "file location"),
    ("PAGE", "/posts/[id]", "pages/posts/[id].tsx", 0, "file location"),
])


def test_nextjs_repo_yields_exactly_the_six_hand_counted_routes(nextjs_dialects):
    facts = [f for f in nextjs_dialects.facts if f.pack == "nextjs_pack"][0]
    got = sorted((r.method, r.path, r.uid, r.line, r.via) for r in facts.routes)
    assert got == _NEXTJS_HAND_COUNT


def test_nextjs_repo_reads_one_route_from_a_route_file_that_exports_two_handlers(nextjs_dialects):
    facts = [f for f in nextjs_dialects.facts if f.pack == "nextjs_pack"][0]
    matches = [r for r in facts.routes if r.uid == "app/api/items/route.ts"]
    assert len(matches) == 1


def test_nextjs_repo_app_file_yields_nothing(nextjs_dialects):
    facts = [f for f in nextjs_dialects.facts if f.pack == "nextjs_pack"][0]
    assert not any(r.uid == "pages/_app.tsx" for r in facts.routes)
    assert not any(r.uid == "lib/format.ts" for r in facts.routes)


def test_nextjs_repo_detects_only_the_nextjs_pack(nextjs_dialects):
    by_name = {p.name: p for p in nextjs_dialects.packs}
    assert by_name["nextjs_pack"].detected is True
    for other in ("express_pack", "fastapi_pack", "flask_pack", "supabase_pack"):
        assert by_name[other].detected is False


# ---------------------------------------------------------------------------
# supabase_pack -- detect
# ---------------------------------------------------------------------------

def test_supabase_detect_is_true_for_the_js_client_the_bare_name_the_python_dep_and_the_supabase_dir():
    assert supabase_pack.detect(contract.Probe(package_json=_read("supabase/pkg_yes.json"))) is True
    assert supabase_pack.detect(contract.Probe(package_json=_read("supabase/pkg_bare.json"))) is True
    assert supabase_pack.detect(contract.Probe(requirements=_read("supabase/req_yes.txt"))) is True
    assert supabase_pack.detect(contract.Probe(has_dirs=frozenset({"supabase"}))) is True


def test_supabase_detect_is_false_for_a_lookalike_dependency_and_an_empty_probe():
    assert supabase_pack.detect(contract.Probe(package_json=_read("supabase/pkg_lookalike.json"))) is False
    assert supabase_pack.detect(contract.Probe()) is False


def test_supabase_detect_is_false_for_a_lookalike_directory_name():
    assert supabase_pack.detect(contract.Probe(has_dirs=frozenset({"supabase-fns"}))) is False


# ---------------------------------------------------------------------------
# supabase_pack -- extract: op mapping, chain tail
# ---------------------------------------------------------------------------

def test_supabase_extract_maps_select_to_read_and_the_four_write_verbs_to_write():
    facts, uid = _extract_one(supabase_pack, "supabase/ops.js")
    by_line = {r.line: r.op for r in facts.table_refs}
    assert by_line[2] == "read"
    assert by_line[3] == "write"
    assert by_line[4] == "write"
    assert by_line[5] == "write"
    assert by_line[6] == "write"


def test_supabase_extract_records_unknown_op_when_the_chain_carries_no_verb():
    facts, uid = _extract_one(supabase_pack, "supabase/ops.js")
    row = [r for r in facts.table_refs if r.line == 7][0]
    assert row.op == reg.SUPABASE_OP_UNKNOWN
    assert row.table == "t_none"


def test_supabase_extract_reads_a_verb_across_a_multiline_chain():
    facts, uid = _extract_one(supabase_pack, "supabase/multiline.js")
    assert len(facts.table_refs) == 1
    assert facts.table_refs[0].table == "spread"
    assert facts.table_refs[0].op == "read"


def test_supabase_extract_never_steals_a_verb_from_the_following_statement():
    facts, uid = _extract_one(supabase_pack, "supabase/multiline.js")
    # exactly one row: "other.select('nope')" on the next statement never
    # becomes a second TableRef and never changes 'spread's op.
    assert len(facts.table_refs) == 1


def test_supabase_chain_tail_stops_at_a_semicolon_a_blank_line_and_the_window():
    assert supabase_pack._chain_tail("abc;def", 0) == "abc"
    text = "abc\n   .select()"
    assert supabase_pack._chain_tail(text, 0) == text
    text2 = "abc\n\ndef"
    assert supabase_pack._chain_tail(text2, 0) == "abc"
    long_text = "x" * 1000
    assert len(supabase_pack._chain_tail(long_text, 0)) == supabase_pack.CHAIN_WINDOW


def test_supabase_extract_never_guesses_a_template_literal_a_variable_or_a_concatenation():
    facts, uid = _extract_one(supabase_pack, "supabase/never_guess.js")
    unknown_lines = sorted(u.line for u in facts.unknown_sites)
    assert unknown_lines == [2, 3, 4, 5, 6]
    assert facts.table_refs == ()
    assert facts.rpc_refs == ()
    assert facts.bucket_refs == ()


def test_supabase_extract_records_dialect_unknown_call_for_a_declaration_that_never_closes():
    facts, uid = _extract_one(supabase_pack, "supabase/unclosed.js")
    assert len(facts.unknown_sites) == 1
    assert facts.unknown_sites[0].line == 2
    assert facts.unknown_sites[0].why == reg.DIALECT_UNKNOWN_CALL
    assert facts.table_refs == ()


def test_supabase_extract_never_fabricates_a_ref_from_a_string_or_template_literals_own_text():
    facts, uid = _extract_one(supabase_pack, "supabase/string_fabrication.js")
    assert facts.table_refs == ()
    assert facts.rpc_refs == ()
    assert facts.bucket_refs == ()
    assert facts.unknown_sites == ()


def test_supabase_extract_ignores_array_from_and_object_fromentries():
    facts, uid = _extract_one(supabase_pack, "supabase/unbound.js")
    assert facts.table_refs == ()
    assert facts.unknown_sites == ()


def test_supabase_extract_ignores_a_client_it_could_not_see_bound():
    facts, uid = _extract_one(supabase_pack, "supabase/unbound.js")
    assert not any(r.table == "secret" for r in facts.table_refs)
    assert facts.unknown_sites == ()


def test_supabase_extract_reads_a_client_bound_by_createclient_in_the_same_file():
    text = "const db = createClient(url, key);\nconst rows = db.from('t').select('*');\n"
    m = _fake_model(["x.js"])
    facts = supabase_pack.extract([("x.js", text)], m)
    assert len(facts.table_refs) == 1
    assert facts.table_refs[0].table == "t"


def test_supabase_extract_reads_a_client_recognised_by_its_own_name():
    text = "const rows = supabaseAdmin.from('t').select('*');\n"
    m = _fake_model(["x.js"])
    facts = supabase_pack.extract([("x.js", text)], m)
    assert len(facts.table_refs) == 1
    assert facts.table_refs[0].table == "t"


def test_supabase_extract_never_matches_a_name_that_merely_contains_supabase_mid_word():
    # PROVEN false-positive class: `notSupabaseAtAll` is not bound by
    # createClient/create_client and does not START WITH "supabase" -- the
    # SUPABASE_BLIND_LOCAL disclosure's own prefix rule -- it only contains
    # the word in its middle. `_is_client` must reject it, so this receiver
    # is never treated as a Supabase client and its .from('1999-12-31')
    # never becomes a fabricated table fact.
    text = ("const notSupabaseAtAll = new DateRange();\n"
            "const r2 = notSupabaseAtAll.from('1999-12-31');\n")
    m = _fake_model(["x.js"])
    facts = supabase_pack.extract([("x.js", text)], m)
    assert facts.table_refs == ()
    assert facts.unknown_sites == ()


def test_supabase_extract_reads_the_python_lane_and_blanks_its_docstrings():
    facts, uid = _extract_one(supabase_pack, "supabase/calls.py")
    assert len(facts.table_refs) == 1
    assert facts.table_refs[0].table == "py_table"
    assert not any("in_a_docstring" in r.table for r in facts.table_refs)


def test_supabase_code_only_variant_is_length_preserving_over_python_blanked_text():
    src = _read("supabase/calls.py")
    blanked = contract.blank_py_noncode(src)
    code_only = contract.blank_js_stringbodies(blanked)
    assert len(code_only) == len(src)


def test_supabase_extract_separates_a_storage_bucket_from_a_table(supabase_dialects):
    facts = [f for f in supabase_dialects.facts if f.pack == "supabase_pack"][0]
    storage_refs = [r for r in facts.table_refs if r.uid == "src/storage.js"]
    assert storage_refs == []
    assert len(facts.bucket_refs) == 1
    assert facts.bucket_refs[0].name == "avatars"


def test_supabase_extract_declares_all_five_blind_sentences_verbatim(supabase_dialects):
    facts = [f for f in supabase_dialects.facts if f.pack == "supabase_pack"][0]
    assert facts.blind == (reg.SUPABASE_BLIND_LOCAL, reg.SUPABASE_BLIND_PYTHON,
                            reg.SUPABASE_BLIND_RLS, reg.SUPABASE_BLIND_NEVER_CONNECTS,
                            reg.SUPABASE_BLIND_REALTIME)


def test_supabase_never_connects_sentence_is_about_the_project_not_every_connection():
    # the served map page pings its own server on 127.0.0.1, so the sentence
    # says the map never connects to the project the board describes
    assert reg.SUPABASE_BLIND_NEVER_CONNECTS.endswith(
        "and this map never connects to that project.")
    assert "network connection" not in reg.SUPABASE_BLIND_NEVER_CONNECTS


# ---------------------------------------------------------------------------
# supabase_pack -- extract: realtime channel table refs
# ---------------------------------------------------------------------------

def test_supabase_extract_reads_the_inline_chain_channel_on_form():
    facts, uid = _extract_one(supabase_pack, "supabase/realtime.js")
    row = [r for r in facts.table_refs if r.line == 4][0]
    assert (row.table, row.op, row.api) == ("messages", "read", supabase_pack.API_REALTIME)


def test_supabase_extract_reads_the_schema_qualified_variant():
    facts, uid = _extract_one(supabase_pack, "supabase/realtime.js")
    row = [r for r in facts.table_refs if r.line == 5][0]
    assert (row.table, row.op, row.api) == ("orders", "read", supabase_pack.API_REALTIME)


def test_supabase_extract_reads_the_bound_channel_variable_form():
    facts, uid = _extract_one(supabase_pack, "supabase/realtime.js")
    row = [r for r in facts.table_refs if r.line == 8][0]
    assert (row.table, row.op, row.api) == ("profiles", "read", supabase_pack.API_REALTIME)


def test_supabase_extract_never_guesses_a_non_literal_realtime_table_name():
    facts, uid = _extract_one(supabase_pack, "supabase/realtime.js")
    assert not any(r.line == 10 for r in facts.table_refs)
    unk = [u for u in facts.unknown_sites if u.line == 10]
    assert len(unk) == 1
    assert unk[0].why == reg.SUPABASE_UNKNOWN_TABLE


def test_supabase_extract_ignores_a_non_postgres_changes_event_and_a_whole_schema_filter():
    facts, uid = _extract_one(supabase_pack, "supabase/realtime.js")
    # room5 (line 12, event "presence") and room6 (line 14, postgres_changes
    # with no `table:` key at all) draw no conclusion -- no fact, no
    # disclosure, either one.
    assert not any(r.line in (12, 14) for r in facts.table_refs)
    assert not any(u.line in (12, 14) for u in facts.unknown_sites)


def test_supabase_extract_never_reads_a_table_key_inside_the_callback_body():
    # room7 (line 19): the FILTER carries no `table:` key at all (a
    # whole-schema subscription); the CALLBACK body happens to build an
    # object with a `table:`-shaped key. That key must never be read as
    # the subscription's table -- no fact, no disclosure.
    facts, uid = _extract_one(supabase_pack, "supabase/realtime.js")
    assert not any(r.table == "audit_log" for r in facts.table_refs)
    assert not any(u.line == 19 for u in facts.unknown_sites)


def test_supabase_extract_reads_every_on_in_a_chained_multi_subscription():
    # room8 (lines 28-31): `.channel(...).on(...).on(...).on(...)` -- the
    # common one-channel-several-filters idiom. All three must be read,
    # not just the first.
    facts, uid = _extract_one(supabase_pack, "supabase/realtime.js")
    rows = sorted((r.table, r.op, r.line) for r in facts.table_refs
                  if r.table in ("widgets", "gadgets"))
    assert rows == [("gadgets", "read", 31), ("widgets", "read", 29), ("widgets", "read", 30)]


def test_supabase_extract_reads_a_chained_on_after_a_bound_channel_variable():
    # room9 (lines 37-38): `channel9.on(...).on(...)` -- the bound-variable
    # form ALSO chained; the second `.on(` has no identifier receiver so it
    # needs the same chain walk as the inline-chain form.
    facts, uid = _extract_one(supabase_pack, "supabase/realtime.js")
    rows = sorted((r.table, r.op, r.line) for r in facts.table_refs
                  if r.table in ("carts", "checkouts"))
    assert rows == [("carts", "read", 37), ("checkouts", "read", 38)]


def test_supabase_realtime_repo_yields_exactly_the_hand_counted_refs():
    facts, uid = _extract_one(supabase_pack, "supabase/realtime.js")
    realtime_rows = sorted((r.table, r.op, r.line, r.api) for r in facts.table_refs
                            if r.api == supabase_pack.API_REALTIME)
    assert realtime_rows == sorted([
        ("messages", "read", 4, "realtime"),
        ("orders", "read", 5, "realtime"),
        ("profiles", "read", 8, "realtime"),
        ("widgets", "read", 29, "realtime"),
        ("widgets", "read", 30, "realtime"),
        ("gadgets", "read", 31, "realtime"),
        ("carts", "read", 37, "realtime"),
        ("checkouts", "read", 38, "realtime"),
    ])
    assert [(u.line, u.why) for u in facts.unknown_sites] == [(10, reg.SUPABASE_UNKNOWN_TABLE)]


def test_supabase_extract_emits_no_route_ever(supabase_dialects):
    facts = [f for f in supabase_dialects.facts if f.pack == "supabase_pack"][0]
    assert facts.routes == ()


def test_supabase_extract_emits_no_fact_for_a_uid_the_model_does_not_carry():
    m = _fake_model(["something-else.js"])
    facts = supabase_pack.extract([("src/orders.js", "supabase.from('orders').select('*');")], m)
    assert facts.table_refs == () and facts.rpc_refs == () and facts.bucket_refs == ()


_SUPABASE_HAND_TABLE = sorted([
    ("orders", "read", "src/orders.js", 4, "supabase.from"),
    ("profiles", "read", "src/profiles.js", 4, "supabase.from"),
    ("profiles", "write", "src/profiles.js", 12, "supabase.from"),
])
_SUPABASE_HAND_RPC = sorted([
    ("recent_orders", "src/rpcs.js", 4, "supabase.rpc"),
    ("unknown_metric", "src/rpcs.js", 9, "supabase.rpc"),
])
_SUPABASE_HAND_BUCKET = sorted([
    ("avatars", "src/storage.js", 4, "supabase.storage.from"),
])


def test_supabase_repo_yields_exactly_the_hand_counted_refs(supabase_dialects):
    facts = [f for f in supabase_dialects.facts if f.pack == "supabase_pack"][0]
    got_t = sorted((r.table, r.op, r.uid, r.line, r.api) for r in facts.table_refs)
    got_r = sorted((r.name, r.uid, r.line, r.api) for r in facts.rpc_refs)
    got_b = sorted((r.name, r.uid, r.line, r.api) for r in facts.bucket_refs)
    assert got_t == _SUPABASE_HAND_TABLE
    assert got_r == _SUPABASE_HAND_RPC
    assert got_b == _SUPABASE_HAND_BUCKET
    assert [(u.uid, u.line, u.why) for u in facts.unknown_sites] == [
        ("src/dynamic.js", 4, reg.SUPABASE_UNKNOWN_TABLE)]


def test_supabase_facts_tuples_are_sorted_by_the_declared_keys(supabase_dialects):
    facts = [f for f in supabase_dialects.facts if f.pack == "supabase_pack"][0]
    assert list(facts.table_refs) == list(contract.sort_table_refs(facts.table_refs))
    assert list(facts.rpc_refs) == list(contract.sort_rpc_refs(facts.rpc_refs))
    assert list(facts.bucket_refs) == list(contract.sort_bucket_refs(facts.bucket_refs))
    assert list(facts.unknown_sites) == list(contract.sort_unknown(facts.unknown_sites))


def test_supabase_repo_detects_only_the_supabase_pack(supabase_dialects):
    by_name = {p.name: p for p in supabase_dialects.packs}
    assert by_name["supabase_pack"].detected is True
    for other in ("express_pack", "fastapi_pack", "flask_pack", "nextjs_pack"):
        assert by_name[other].detected is False


# ---------------------------------------------------------------------------
# registry.py -- route/supabase sentences
# ---------------------------------------------------------------------------

def test_sentence_20_is_byte_exact():
    got = reg.route_sentence("file", A="app/dash/page.tsx", method="PAGE", path="/dash",
                              via="file location", n=0)
    assert got == ("app/dash/page.tsx IS the route /dash — this framework routes by file "
                   "location, so the path is the file's address.")


def test_sentence_20_drops_the_slots_its_template_does_not_carry():
    got = reg.route_sentence("file", A="a", method="PAGE", path="/x", via="some other via", n=0)
    assert "(unknown)" not in got
    assert "PAGE" not in got
    assert "some other via" not in got


def test_route_style_for_maps_nextjs_pack_to_the_file_voice_and_leaves_the_others_untouched():
    assert reg.route_style_for("nextjs_pack") == "file"
    assert reg.route_style_for("express_pack") == "express"
    assert reg.route_style_for("flask_pack") == "decorator"
    assert reg.route_style_for("fastapi_pack") == "decorator"
    assert reg.route_style_for("nonsense") == "decorator"


def test_route_sentence_style_is_byte_frozen():
    assert reg.ROUTE_SENTENCE_STYLE == {"express_pack": "express"}


def test_the_further_pack_styles_sit_in_their_own_map_read_after_the_frozen_one():
    assert reg.ROUTE_SENTENCE_STYLE_EXTRA == {"nextjs_pack": "file"}
    # the two maps share no pack, so the order they are read in changes no pack's style
    assert not set(reg.ROUTE_SENTENCE_STYLE) & set(reg.ROUTE_SENTENCE_STYLE_EXTRA)


def test_sentences_15a_and_15b_are_byte_exact():
    got_read = reg.supabase_table_sentence("src/profiles.js", "profiles", "read", True)
    assert got_read == ("src/profiles.js reads Supabase table profiles through the client "
                         "API — a migration in this repo defines it.")
    got_write_undef = reg.supabase_table_sentence("src/orders.js", "orders", "read", False)
    assert got_write_undef == ("src/orders.js reads Supabase table orders through the client "
                                "API — no migration in this repo defines it; it lives only in "
                                "your Supabase dashboard.")
    got_write = reg.supabase_table_sentence("src/profiles.js", "profiles", "write", True)
    assert "writes Supabase table profiles" in got_write


def test_sentences_15c_and_15d_are_byte_exact():
    got_def = reg.supabase_table_sentence("a.js", "t", reg.SUPABASE_OP_UNKNOWN, True)
    assert got_def == ("a.js touches Supabase table t through the client API — which operation "
                        "is not statically known; a migration in this repo defines the table.")
    got_dash = reg.supabase_table_sentence("a.js", "t", reg.SUPABASE_OP_UNKNOWN, False)
    assert got_dash == ("a.js touches Supabase table t through the client API — which operation "
                         "is not statically known, and no migration in this repo defines it; it "
                         "lives only in your Supabase dashboard.")


def test_sentences_16a_and_16b_are_byte_exact():
    got = reg.supabase_rpc_sentence("src/rpcs.js", "recent_orders", True)
    assert got == ("src/rpcs.js calls the Postgres function recent_orders via supabase.rpc — "
                    "defined in this repo's migrations.")
    got2 = reg.supabase_rpc_sentence("src/rpcs.js", "unknown_metric", False)
    assert got2 == ("src/rpcs.js calls the Postgres function unknown_metric via supabase.rpc — "
                     "not defined in this repo; it lives in your dashboard.")


def test_sentence_17_is_byte_exact():
    got = reg.supabase_bucket_sentence("src/storage.js", "avatars")
    assert got == ("src/storage.js uses the storage bucket avatars — buckets live in your "
                    "dashboard, not in code; the name is shown as written.")


def test_the_supabase_summary_says_both_wordings_byte_exactly():
    assert reg.supabase_summary(2, 1) == (
        "2 Supabase tables referenced in code, 1 defined in this repo — the rest live only "
        "in your dashboard; this map never connects to your cloud.")
    assert reg.supabase_summary(2, 2) == (
        "2 Supabase tables referenced in code, all validated against this repo's migrations; "
        "this map never connects to your cloud.")


def test_the_supabase_summary_never_claims_more_defined_than_referenced():
    assert reg.supabase_summary(2, 5) == reg.supabase_summary(2, 2)


def test_every_supabase_sentence_escapes_hostile_data_and_survives_braces():
    hostile = "{A}<script>"
    for sent in (
        reg.supabase_table_sentence("a", hostile, "read", True),
        reg.supabase_rpc_sentence("a", hostile, True),
        reg.supabase_bucket_sentence("a", hostile),
        reg.supabase_unknown_sentence("a", 1, hostile),
    ):
        assert "<script>" not in sent
        assert "\x00" not in sent


def test_supabase_unknown_sentence_quotes_its_reason_verbatim():
    for why in (reg.SUPABASE_UNKNOWN_TABLE, reg.SUPABASE_UNKNOWN_RPC,
                reg.SUPABASE_UNKNOWN_BUCKET, reg.DIALECT_UNKNOWN_CALL):
        assert reg.esc(why) in reg.supabase_unknown_sentence("a.js", 1, why)


# ---------------------------------------------------------------------------
# library.py -- the join (validated vs. dashboard-only)
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# library.py -- the Supabase block: ordering, caps, ontology, disclosure
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# library.py -- the two-instrument separation
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# library.py -- Next routes ride the existing Routes rendering
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# library.py -- the dialects block does not accuse supabase_pack
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# orchestrate / serve integration
# ---------------------------------------------------------------------------

def test_orchestrate_needed_no_wiring_edit(nextjs_plan, nextjs_result, nextjs_model_,
                                            supabase_plan, supabase_result, supabase_model_):
    r1 = orch.run_dialects(nextjs_plan, nextjs_result, nextjs_model_)
    r2 = orch.run_dialects(supabase_plan, supabase_result, supabase_model_)
    assert any(p.detected for p in r1.packs if p.name == "nextjs_pack")
    assert any(p.detected for p in r2.packs if p.name == "supabase_pack")


# ===========================================================================
# Monorepo dialect detection -- the manifest walk
# ===========================================================================


def _write(path, text=""):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def _run_dialects_fast(repo, run_dir, exclude_dirs=()):
    """A no-engine run_dialects call: builds the probe over a REAL repo tree
    and writes/reads product-dialect.json for real, but skips the
    ambitgraph subprocess entirely -- run_dialects only needs plan.repo,
    result.exclude_dirs, result.run_dir and a model with a .units mapping
    (dialect_files() yields nothing when run_dir carries no inventory.json,
    so every pack's extract() sees an empty file list, harmlessly)."""
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    plan_ = orch.Plan(Path(repo), run_dir.parent, None, True, tuple(exclude_dirs))
    result_ = orch.ScanResult(run_dir, 0, 0.01, (), 2, "", "", 0, "", tuple(exclude_dirs), frozenset())
    fake_model_ = SimpleNamespace(units={}, coverage=SimpleNamespace(symbols_generated_at=""))
    return orch.run_dialects(plan_, result_, fake_model_)


def test_build_probe_keeps_the_root_manifest_fields_unchanged():
    probe = orch.build_probe(str(FLASK_REPO))
    assert probe.package_json is None
    assert probe.pyproject is None
    assert probe.requirements == (FLASK_REPO / "requirements.txt").read_text(encoding="utf-8")


def test_build_probe_collects_manifests_at_depth_up_to_three(tmp_path):
    repo = tmp_path / "repo"
    _write(repo / "a" / "b" / "c" / "pyproject.toml", "[project]\nname = \"deep\"\n")
    _write(repo / "a" / "b" / "c" / "d" / "pyproject.toml", "[project]\nname = \"toodeep\"\n")
    probe = orch.build_probe(str(repo))
    paths = {p for p, _ in probe.pyprojects}
    assert "a/b/c/pyproject.toml" in paths
    assert "a/b/c/d/pyproject.toml" not in paths


def test_build_probe_orders_manifests_root_first_then_shallowest(tmp_path):
    repo = tmp_path / "repo"
    _write(repo / "pyproject.toml", "[project]\nname = \"root\"\n")
    _write(repo / "z" / "pyproject.toml", "[project]\nname = \"z\"\n")
    _write(repo / "a" / "b" / "pyproject.toml", "[project]\nname = \"ab\"\n")
    probe = orch.build_probe(str(repo))
    paths = [p for p, _ in probe.pyprojects]
    assert paths[0] == "pyproject.toml"
    assert paths == sorted(paths, key=lambda p: (p.count("/"), p))


def test_build_probe_prunes_the_manifest_walk_with_the_scan_exclusion_set(tmp_path):
    repo = tmp_path / "repo"
    _write(repo / "node_modules" / "pkg" / "package.json", '{"dependencies":{"express":"1"}}\n')
    _write(repo / ".venv" / "pyproject.toml", "[project]\nname = \"venv\"\n")
    _write(repo / "package.json", '{"name":"root"}\n')
    probe = orch.build_probe(str(repo), exclude_dirs=("node_modules", ".venv"))
    paths = {p for p, _ in probe.package_jsons}
    assert "node_modules/pkg/package.json" not in paths
    assert "package.json" in paths
    pypaths = {p for p, _ in probe.pyprojects}
    assert ".venv/pyproject.toml" not in pypaths


def test_build_probe_caps_each_manifest_kind_at_twenty(tmp_path):
    repo = tmp_path / "repo"
    for i in range(21):
        _write(repo / "p{0:02d}".format(i) / "package.json", '{{"name":"p{0}"}}\n'.format(i))
    probe = orch.build_probe(str(repo))
    assert len(probe.package_jsons) == 20


def test_build_probe_declares_the_manifest_cap_in_a_note(tmp_path):
    repo = tmp_path / "repo"
    for i in range(21):
        _write(repo / "p{0:02d}".format(i) / "package.json", '{{"name":"p{0}"}}\n'.format(i))
    report = _run_dialects_fast(repo, tmp_path / "out" / "run-x")
    joined = " ".join(report.notes)
    assert "20" in joined
    assert "package.json" in joined


def test_build_probe_prints_no_cap_note_when_nothing_was_cut(tmp_path):
    repo = tmp_path / "repo"
    _write(repo / "package.json", '{"name":"root"}\n')
    report = _run_dialects_fast(repo, tmp_path / "out" / "run-x")
    for n in report.notes:
        assert "more than" not in n


def test_build_probe_collects_a_supabase_dir_at_depth_two(tmp_path):
    repo = tmp_path / "repo"
    (repo / "backend" / "supabase").mkdir(parents=True)
    (repo / "x" / "y" / "supabase").mkdir(parents=True)
    probe = orch.build_probe(str(repo))
    assert "backend/supabase" in probe.has_dirs
    assert "x/y/supabase" not in probe.has_dirs


def test_build_probe_still_prunes_excluded_dirs_from_has_dirs(tmp_path):
    repo = tmp_path / "repo"
    (repo / "node_modules").mkdir(parents=True)
    (repo / "src").mkdir()
    probe = orch.build_probe(str(repo), exclude_dirs=("node_modules",))
    assert "node_modules" not in probe.has_dirs
    assert "src" in probe.has_dirs


def test_build_probe_skips_a_manifest_that_will_not_read_without_raising(tmp_path):
    repo = tmp_path / "repo"
    (repo / "backend" / "pyproject.toml").mkdir(parents=True)  # a DIRECTORY, not a file
    probe = orch.build_probe(str(repo))  # must not raise
    paths = {p for p, _ in probe.pyprojects}
    assert "backend/pyproject.toml" not in paths


def test_probe_manifests_falls_back_to_the_legacy_root_field():
    hand = contract.Probe(package_json='{"dependencies":{"express":"1"}}')
    walked = contract.Probe(package_jsons=(("package.json", '{"dependencies":{"express":"1"}}'),))
    assert (contract.probe_manifests(hand, contract.MANIFEST_PACKAGE_JSON)
            == contract.probe_manifests(walked, contract.MANIFEST_PACKAGE_JSON))


def test_probe_manifests_never_double_counts_the_root_file():
    probe = contract.Probe(package_json='{"a":1}',
                            package_jsons=(("package.json", '{"a":1}'),))
    out = contract.probe_manifests(probe, contract.MANIFEST_PACKAGE_JSON)
    assert len(out) == 1


def test_probe_manifest_paths_lists_every_manifest_read_sorted_and_deduped():
    probe = contract.Probe(
        package_json='{"a":1}',
        package_jsons=(("frontend/package.json", "{}"),),
        pyprojects=(("backend/pyproject.toml", ""), ("backend/pyproject.toml", "")))
    paths = contract.probe_manifest_paths(probe)
    assert paths == tuple(sorted(set(paths)))
    assert "package.json" in paths
    assert "frontend/package.json" in paths
    assert list(paths).count("backend/pyproject.toml") == 1


def test_probe_js_deps_unions_every_package_json_the_probe_read():
    probe = contract.Probe(
        package_jsons=(("package.json", '{"dependencies":{"a":"1"}}'),
                        ("frontend/package.json", '{"dependencies":{"next":"1"}}')))
    deps = contract.probe_js_deps(probe)
    assert "a" in deps and "next" in deps


def test_probe_py_deps_unions_every_requirements_and_pyproject_the_probe_read():
    probe = contract.Probe(
        requirements_txts=(("requirements.txt", "flask==1\n"),),
        pyprojects=(("backend/pyproject.toml", '[project]\ndependencies=["fastapi"]\n'),))
    deps = contract.probe_py_deps(probe)
    assert "flask" in deps and "fastapi" in deps


def test_probe_notes_names_an_unreadable_deep_manifest():
    probe = contract.Probe(package_jsons=(("backend/package.json", "{not json"),))
    notes = contract.probe_notes(probe)
    assert reg.DIALECT_PACKAGE_JSON_UNREADABLE in notes


def test_probe_notes_dedupes_two_unreadable_manifests_of_the_same_kind():
    probe = contract.Probe(package_jsons=(("a/package.json", "{not json"),
                                           ("b/package.json", "{also not json")))
    notes = contract.probe_notes(probe)
    assert notes.count(reg.DIALECT_PACKAGE_JSON_UNREADABLE) == 1


def test_probe_has_dir_named_matches_a_bare_name_and_a_slash_joined_path():
    probe = contract.Probe(has_dirs=frozenset({"backend/supabase"}))
    assert contract.probe_has_dir_named(probe, "supabase") is True
    probe2 = contract.Probe(has_dirs=frozenset({"supabase"}))
    assert contract.probe_has_dir_named(probe2, "supabase") is True
    probe3 = contract.Probe(has_dirs=frozenset({"notsupabase"}))
    assert contract.probe_has_dir_named(probe3, "supabase") is False


def test_fastapi_detect_fires_on_a_subpackage_pyproject():
    probe = contract.Probe(pyprojects=(("backend/pyproject.toml",
                                         '[project]\ndependencies=["fastapi"]\n'),))
    assert fastapi_pack.detect(probe) is True


def test_flask_detect_fires_on_a_subpackage_pyproject():
    probe = contract.Probe(pyprojects=(("backend/pyproject.toml",
                                         '[project]\ndependencies=["flask"]\n'),))
    assert flask_pack.detect(probe) is True


def test_express_detect_fires_on_a_subpackage_package_json():
    probe = contract.Probe(package_jsons=(("frontend/package.json",
                                            '{"dependencies":{"express":"1"}}'),))
    assert express_pack.detect(probe) is True


def test_nextjs_detect_fires_on_a_subpackage_package_json():
    probe = contract.Probe(package_jsons=(("frontend/package.json",
                                            '{"dependencies":{"next":"1"}}'),))
    assert nextjs_pack.detect(probe) is True


def test_supabase_detect_fires_on_a_supabase_dir_below_the_root():
    probe = contract.Probe(has_dirs=frozenset({"backend/supabase"}))
    assert supabase_pack.detect(probe) is True


def test_every_pack_detect_is_still_an_exact_name_match_not_a_substring():
    probe = contract.Probe(
        package_jsons=(("frontend/package.json",
                         '{"dependencies":{"next-auth":"1","express-session":"1"}}'),),
        pyprojects=(("backend/pyproject.toml",
                      '[project]\ndependencies=["flask-login"]\n'),))
    assert express_pack.detect(probe) is False
    assert nextjs_pack.detect(probe) is False
    assert flask_pack.detect(probe) is False


@pytest.fixture(scope="session")
def _monorepo_engine(tmp_path_factory):
    base = tmp_path_factory.mktemp("map_dialects_monorepo")
    repo = base / "repo"
    shutil.copytree(MONOREPO_REPO, repo)
    out = base / "out"
    p = orch.plan(str(repo), out=str(out))
    result = orch.run_scan(p)
    return p, result


@pytest.fixture(scope="session")
def monorepo_plan(_monorepo_engine):
    return _monorepo_engine[0]


@pytest.fixture(scope="session")
def monorepo_result(_monorepo_engine):
    return _monorepo_engine[1]


@pytest.fixture(scope="session")
def monorepo_model_(monorepo_result):
    m = load.load_run(monorepo_result.run_dir)
    assert isinstance(m, model.MapModel), m
    return m


@pytest.fixture(scope="session")
def monorepo_dialects(monorepo_plan, monorepo_result, monorepo_model_):
    return orch.run_dialects(monorepo_plan, monorepo_result, monorepo_model_)


def test_the_monorepo_fixture_detects_fastapi_from_backend_and_next_from_frontend(monorepo_dialects):
    by_name = {p.name: p for p in monorepo_dialects.packs}
    assert by_name["fastapi_pack"].detected is True
    assert by_name["nextjs_pack"].detected is True
    assert "backend/pyproject.toml" in monorepo_dialects.manifests


def test_the_monorepo_fixture_surfaces_the_backend_router_route(monorepo_dialects):
    facts = [f for f in monorepo_dialects.facts if f.pack == "fastapi_pack"][0]
    routes = [r for r in facts.routes if r.uid == "backend/app/routes.py"]
    assert len(routes) == 1
    assert routes[0].method == "GET"
    assert routes[0].path == "/widgets"
    assert routes[0].via == "router.get"


def test_the_dialect_artifact_records_every_manifest_path_read(monorepo_dialects):
    assert "backend/pyproject.toml" in monorepo_dialects.manifests
    assert "frontend/package.json" in monorepo_dialects.manifests
    assert list(monorepo_dialects.manifests) == sorted(monorepo_dialects.manifests)


def test_read_dialects_round_trips_the_manifest_paths(monorepo_result, monorepo_dialects):
    report = orch.read_dialects(monorepo_result.run_dir)
    assert "backend/pyproject.toml" in report.manifests


def test_read_dialects_is_fail_closed_on_a_malformed_manifests_list():
    data = {"v": contract.SCHEMA_VERSION, "generated_at": "", "packs": [], "notes": [],
            "facts": {}, "manifests": [1, 2, "ok.json", None]}
    report = contract.report_from_json(data)
    assert report.manifests == ("ok.json",)


# ===========================================================================
# The ORM-DISCLOSURE additive field, contract
# level. The trigger + rendering pins (a real run's package.json declaring
# "prisma" -> populated + sentence renders; an empty DialectReport() ->
# silent) live in tests/test_map_w6_stranger.py, through the real loader --
# this file's own job is the PURE serialization law: default, round trip,
# and the absence law over a hand-built payload dict.
# ===========================================================================


def test_dialect_report_orm_deps_defaults_to_empty_tuple():
    assert contract.DialectReport().orm_deps == ()


def test_product_dialect_json_round_trips_orm_deps():
    report = contract.DialectReport(orm_deps=("django", "prisma"))
    payload = contract.report_to_json(report, "x")
    assert payload["orm_deps"] == ["django", "prisma"]
    back = contract.report_from_json(payload)
    assert back.orm_deps == ("django", "prisma")


def test_read_dialects_reads_a_pre_orm_deps_artifact_with_no_key_as_empty():
    # the absence law (as for the `manifests` field): an artifact written
    # before the `orm_deps` field existed carries no such key at all.
    data = {"v": contract.SCHEMA_VERSION, "generated_at": "x", "notes": [], "packs": [],
            "facts": {}}
    report = contract.report_from_json(data)
    assert report.orm_deps == ()


def test_read_dialects_is_fail_closed_on_a_malformed_orm_deps_list():
    data = {"v": contract.SCHEMA_VERSION, "generated_at": "", "packs": [], "notes": [],
            "facts": {}, "orm_deps": [1, 2, "django", None]}
    report = contract.report_from_json(data)
    assert report.orm_deps == ("django",)


# A scalar orm_deps fails closed: a bare str is iterable-of-characters, and
# every character IS a str, so an `isinstance(x, str)` filter over
# `data.get("orm_deps") or []` alone would pass all six single-letter
# "names" of "prisma" into the sentence. The container shape (must be a
# JSON list) is checked FIRST.
def test_read_dialects_is_fail_closed_on_a_scalar_orm_deps_string():
    data = {"v": contract.SCHEMA_VERSION, "generated_at": "", "packs": [], "notes": [],
            "facts": {}, "orm_deps": "prisma"}
    report = contract.report_from_json(data)
    assert report.orm_deps == ()


def test_read_dialects_is_fail_closed_on_an_orm_deps_mapping():
    data = {"v": contract.SCHEMA_VERSION, "generated_at": "", "packs": [], "notes": [],
            "facts": {}, "orm_deps": {"prisma": 1, "zzz": 2}}
    report = contract.report_from_json(data)
    assert report.orm_deps == ()


# THE TRIGGER, at the reader: the render layer trusts the enumeration, so
# the reader enforces it -- an unknown/hostile member is dropped HERE,
# fail-closed, never merely escaped downstream: a member outside
# reg.ORM_DEPS_ENUM is dropped
# silently, never read back, regardless of its shape.
def test_read_dialects_drops_a_member_outside_the_orm_enum():
    data = {"v": contract.SCHEMA_VERSION, "generated_at": "", "packs": [], "notes": [],
            "facts": {}, "orm_deps": ["prisma", "<img src=x onerror=alert(1)>", "not-an-orm"]}
    report = contract.report_from_json(data)
    assert report.orm_deps == ("prisma",)


def test_read_dialects_dedupes_a_repeated_orm_deps_member():
    data = {"v": contract.SCHEMA_VERSION, "generated_at": "", "packs": [], "notes": [],
            "facts": {}, "orm_deps": ["prisma", "prisma"]}
    report = contract.report_from_json(data)
    assert report.orm_deps == ("prisma",)


def test_orm_deps_enum_carries_the_prisma_client_runtime_package():
    # ORM_DEPS_ENUM carries @prisma/client: the runtime package
    # every Prisma application actually imports, distinct from the "prisma"
    # CLI (frequently a devDependency only, hoisted, or global).
    assert "@prisma/client" in reg.ORM_DEPS_ENUM
    assert reg.ORM_DISPLAY["@prisma/client"] == reg.ORM_DISPLAY["prisma"] == "Prisma"


# ===========================================================================
# Extraction scoped to the manifest subtree that satisfied
# detect() -- a repo-wide detected=True must not license repo-wide
# EXTRACTION when only one nested subtree actually declared the dependency.
# ===========================================================================


def test_flask_still_detects_on_the_self_hosting_examples_repo(flask_examples_dialects):
    by_name = {p.name: p for p in flask_examples_dialects.packs}
    assert by_name["flask_pack"].detected is True


def test_flask_extraction_keeps_the_real_route_from_the_declaring_subtree(flask_examples_dialects):
    facts = [f for f in flask_examples_dialects.facts if f.pack == "flask_pack"][0]
    routes = [r for r in facts.routes if r.uid == "examples/demo/app.py"]
    assert len(routes) == 1
    assert routes[0].path == "/real"


def test_flask_extraction_never_reads_a_decoy_outside_the_declaring_subtree(flask_examples_dialects):
    """decoy_appctx.py, in the fixture's tests folder, uses the identical @app.route(...) syntax but
    sits outside examples/demo/ -- the only subtree whose OWN manifest
    declares flask as a dependency. No manifest anywhere declares flask
    for the repo root or for tests/, so no route from that file may ever
    reach the page, however faithfully it mimics real Flask syntax."""
    facts = [f for f in flask_examples_dialects.facts if f.pack == "flask_pack"][0]
    assert not any(r.uid == "tests/decoy_appctx.py" for r in facts.routes)
    assert not any(r.path == "/decoy" for r in facts.routes)


def test_flask_extraction_stays_whole_repo_when_the_root_manifest_itself_declares_the_dep(flask_dialects):
    """Guard for the common single-project case (flask_repo:
    requirements.txt AT THE ROOT declares Flask) -- scoping must never
    narrow a repo whose OWN root manifest already satisfies detect().
    As with no scoping at all: app.py AND blueprints/admin.py (a
    nested subdirectory with no manifest of its own) both still surface."""
    facts = [f for f in flask_dialects.facts if f.pack == "flask_pack"][0]
    uids = {r.uid for r in facts.routes}
    assert "app.py" in uids
    assert "blueprints/admin.py" in uids


def test_probe_for_one_manifest_answers_only_for_its_own_kind_and_path():
    probe = contract.probe_for_one_manifest(
        contract.MANIFEST_PYPROJECT, "sub/pyproject.toml", '[project]\ndependencies=["flask"]\n')
    assert contract.probe_manifests(probe, contract.MANIFEST_PYPROJECT) == (
        ("sub/pyproject.toml", '[project]\ndependencies=["flask"]\n'),)
    assert contract.probe_manifests(probe, contract.MANIFEST_PACKAGE_JSON) == ()
    assert contract.probe_manifests(probe, contract.MANIFEST_REQUIREMENTS) == ()
    assert contract.probe_has_dir_named(probe, "supabase") is False


def test_pack_trigger_dirs_isolates_the_declaring_manifest_from_a_non_declaring_root():
    probe = contract.Probe(
        pyproject='[project]\nname="Flask"\n',
        pyprojects=(
            ("pyproject.toml", '[project]\nname="Flask"\n'),
            ("examples/demo/pyproject.toml", '[project]\ndependencies=["flask"]\n'),
        ))
    dirs = orch._pack_trigger_dirs(flask_pack.PACK, probe)
    assert dirs == {"examples/demo"}


def test_pack_trigger_dirs_is_whole_repo_when_the_root_manifest_itself_declares_it():
    probe = contract.Probe(
        requirements="Flask==3.0.0\n",
        requirements_txts=(("requirements.txt", "Flask==3.0.0\n"),))
    dirs = orch._pack_trigger_dirs(flask_pack.PACK, probe)
    assert dirs == {""}


def test_pack_trigger_dirs_is_whole_repo_when_only_the_directory_signal_fires():
    probe = contract.Probe(has_dirs=frozenset({"supabase"}))
    dirs = orch._pack_trigger_dirs(supabase_pack.PACK, probe)
    assert dirs == {""}


def test_scoped_dialect_files_filters_out_a_uid_outside_every_trigger_dir(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    inv = {"manifest": [{"path": "examples/demo/app.py"}, {"path": "tests/decoy.py"}]}
    (run_dir / "inventory.json").write_text(json.dumps(inv), encoding="utf-8")
    repo = tmp_path / "repo"
    (repo / "examples" / "demo").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "examples" / "demo" / "app.py").write_text("x = 1\n", encoding="utf-8")
    (repo / "tests" / "decoy.py").write_text("y = 2\n", encoding="utf-8")
    got = {uid for uid, _text in orch._scoped_dialect_files(run_dir, repo, {"examples/demo"})}
    assert got == {"examples/demo/app.py"}


def test_scoped_dialect_files_is_unfiltered_when_root_is_a_trigger_dir(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    inv = {"manifest": [{"path": "app.py"}, {"path": "tests/decoy.py"}]}
    (run_dir / "inventory.json").write_text(json.dumps(inv), encoding="utf-8")
    repo = tmp_path / "repo"
    (repo / "tests").mkdir(parents=True)
    (repo / "app.py").write_text("x = 1\n", encoding="utf-8")
    (repo / "tests" / "decoy.py").write_text("y = 2\n", encoding="utf-8")
    got = {uid for uid, _text in orch._scoped_dialect_files(run_dir, repo, {""})}
    assert got == {"app.py", "tests/decoy.py"}


# ===========================================================================
# express named-import Router
# ===========================================================================


def test_express_binds_a_router_from_a_named_import():
    facts, uid = _extract_one(express_pack, "express/named_import.ts")
    got = sorted((r.path, r.method) for r in facts.routes)
    assert got == [("/articles", "GET"), ("/articles", "POST")]
    assert facts.unknown_sites == ()


def test_express_binds_a_router_from_an_aliased_named_import():
    facts, uid = _extract_one(express_pack, "express/named_import_alias.js")
    got = sorted((r.path, r.method) for r in facts.routes)
    assert got == [("/user", "PUT")]
    assert facts.unknown_sites == ()


def test_express_binds_a_router_from_a_require_destructure():
    facts, uid = _extract_one(express_pack, "express/require_destructure.js")
    got = sorted((r.path, r.method) for r in facts.routes)
    assert ("/one", "DELETE") in got


def test_express_binds_a_router_from_an_aliased_require_destructure():
    facts, uid = _extract_one(express_pack, "express/require_destructure.js")
    got = sorted((r.path, r.method) for r in facts.routes)
    assert ("/two", "PATCH") in got


def test_express_binds_a_router_from_a_mixed_default_and_named_import():
    facts, uid = _extract_one(express_pack, "express/named_import_alias.js")
    assert any(r.path == "/user" and r.method == "PUT" for r in facts.routes)


def test_express_binds_a_router_through_a_typescript_type_annotation():
    text = ("import { Router } from 'express';\n"
            "const router: Router = Router();\n"
            "router.get('/typed', (req, res) => { res.json([]); });\n")
    facts = express_pack.extract([("typed.ts", text)], _fake_model(["typed.ts"]))
    assert [(r.path, r.method) for r in facts.routes] == [("/typed", "GET")]


def test_express_does_not_bind_a_bare_factory_call_that_is_not_the_express_router():
    text = ("import { Router } from 'express';\n"
            "const other = SomethingElse();\n"
            "other.get('/never', (req, res) => {});\n")
    facts = express_pack.extract([("x.ts", text)], _fake_model(["x.ts"]))
    assert facts.routes == ()
    assert facts.unknown_sites == ()


def test_express_does_not_bind_from_a_type_only_named_import():
    facts, uid = _extract_one(express_pack, "express/type_only_import.ts")
    assert facts.routes == ()
    assert facts.unknown_sites == ()


def test_express_does_not_bind_a_receiver_created_inside_a_string_literal():
    facts, uid = _extract_one(express_pack, "express/string_bind.js")
    got = [(r.path, r.method) for r in facts.routes]
    assert got == [("/real", "GET")]


def test_express_does_not_arm_a_factory_receiver_from_import_text_sitting_inside_a_string():
    """The receiver-through-a-named-import-of-Router path never arms on
    text alone. A
    string literal whose TEXT merely contains "import { Router } from
    'express'" (never a real import -- a doc string, a fixture-in-a-
    string, a code sample) must never make `Router` a recognised
    factory name; the CALL and the RECEIVER here are both genuinely in
    code, so only the identity signal itself may be string-sourced."""
    facts, uid = _extract_one(express_pack, "express/string_bind_factory.js")
    assert facts.routes == ()


def test_express_still_binds_a_router_factory_when_the_import_is_real_code():
    """Companion to the test above: the SAME factory-through-import path
    must keep working when the import is genuinely code, not string
    text -- refusing string-sourced identity must not blind the pack to a
    real Router() bind."""
    text = ("import { Router } from 'express';\n"
            "const router = Router();\n"
            "router.get('/real-factory', (req, res) => {});\n")
    facts = express_pack.extract([("f.ts", text)], _fake_model(["f.ts"]))
    assert [(r.path, r.method) for r in facts.routes] == [("/real-factory", "GET")]


def test_express_named_import_router_still_produces_no_row_for_middleware_use():
    text = ("import { Router } from 'express';\n"
            "const router = Router();\n"
            "router.use(cors());\n"
            "Router().use(somethingElse);\n"
            "router.get('/x', (req, res) => {});\n")
    facts = express_pack.extract([("u.ts", text)], _fake_model(["u.ts"]))
    assert [(r.path, r.method) for r in facts.routes] == [("/x", "GET")]


def test_express_blind_local_is_byte_exact_to_the_authorized_text():
    assert reg.EXPRESS_BLIND_LOCAL == (
        "only app and router objects this pack saw created in this same file "
        "are read — a router created in another file and imported here, or "
        "built by a helper, is not; those routes are missing from this list, "
        "not from your app.")


def test_express_blind_local_no_longer_names_a_cause_that_is_not_the_cause():
    assert "a router built elsewhere and imported is not" not in reg.EXPRESS_BLIND_LOCAL


# ===========================================================================
# One anchor, once, on Supabase rows
# ===========================================================================


# ---------------------------------------------------------------------------
# The library home page carries no per-board routes or supabase panel, so no
# test here pins one. The kit's own `_routes_block_ob`/`_supabase_block_ob`
# (called by `render_family`, one board at a time, never by
# `render_library`) are covered over the real board layout by
# test_map_family_board.py's own routes/supabase suite: the route/supabase
# sentence, the cap, the widen link and the reseed href, one anchor on each
# row.
# ---------------------------------------------------------------------------
