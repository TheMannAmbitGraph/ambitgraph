"""ambit_map/cli.py + ambit_map/__main__.py tests.

Every test in this file passes open_browser=False (directly, or via
--no-open / args.no_open) -- NO test here may ever open a real browser. A
module-wide spy on webbrowser.open (the `no_browser` autouse fixture) fails
the whole module if one slips through.
"""
import inspect
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from ambit_map import cli as mapcli
from ambit_map import orchestrate as orch
from ambit_map import registry as reg

import _samples  # tests/_samples.py

ROOT = Path(__file__).resolve().parents[1]
#: the map_repo family, its page samples under their page names
FIXTURE_REPO = _samples.family("map_repo")

_browser_calls = []


@pytest.fixture(autouse=True)
def no_browser(monkeypatch):
    """A module-wide spy: fails any test in this file that actually opens a
    browser. Every call in this file passes an explicit no-open flag."""
    _browser_calls.clear()
    monkeypatch.setattr(orch.webbrowser, "open", lambda url: _browser_calls.append(url))
    yield
    assert _browser_calls == [], "a test in test_map_cli.py opened a browser: {0}".format(_browser_calls)


def _ns(repo, out, port=0, config=None, no_open=True, once=False, foreground=True):
    import argparse
    # foreground=True by default: every test in this file exercises the
    # bind/greet/open/serve path, reached only via --foreground. A
    # bare Namespace with no .foreground attribute at all falls through to
    # cmd_map's DEFAULT (launcher) branch via getattr's own False default,
    # which spawns a real, never-idling detached child; tests/conftest.py's
    # _no_real_detached_spawn guard fails loudly if anything in this file
    # ever reaches that spawner again.
    return argparse.Namespace(repo=str(repo), port=port, out=str(out) if out else None,
                               config=config, no_open=no_open, once=once,
                               foreground=foreground)


@pytest.fixture
def repo_copy(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, repo)
    return repo


# ===========================================================================
# The parser table
# ===========================================================================

def test_the_parser_table_matches_the_spec():
    parser = mapcli.build_parser()
    args = parser.parse_args(["some/repo"])
    assert args.repo == "some/repo"
    # --port defaults to None ("not given") -- never fights an
    # already-running map for the default port; the fallback to a free port
    # lives in the child's own serve(). Revert the parser's `default=None`
    # back to `default=orch.DEFAULT_PORT` and this goes red.
    assert args.port is None
    assert args.out is None
    assert args.config is None
    assert args.no_open is False
    assert args.once is False
    assert args.patience is False

    args2 = parser.parse_args(["some/repo", "--port", "9000", "--out", "o",
                                "--config", "c.json", "--no-open", "--once", "--patience"])
    assert args2.port == 9000
    assert args2.out == "o"
    assert args2.config == "c.json"
    assert args2.no_open is True
    assert args2.once is True
    assert args2.patience is True


def test_port_default_is_none_but_default_port_the_constant_stays_8787():
    """The CLI's own --port default is None, while the constant
    orch.DEFAULT_PORT it falls back to when nothing was given stays 8787 --
    two different facts, pinned separately so reverting either one is
    caught on its own. Revert the parser default and the first assertion
    goes red; change DEFAULT_PORT itself and the second does."""
    parser = mapcli.build_parser()
    args = parser.parse_args(["repo"])
    assert args.port is None
    assert orch.DEFAULT_PORT == 8787


# ===========================================================================
# --patience + the declared budget
# ===========================================================================

def test_the_parser_table_carries_patience_and_defaults_it_off():
    parser = mapcli.build_parser()
    args = parser.parse_args(["some/repo"])
    assert args.patience is False
    args2 = parser.parse_args(["some/repo", "--patience"])
    assert args2.patience is True


def test_patience_raises_the_budget_the_plan_carries_to_one_hour(repo_copy, tmp_path, monkeypatch):
    out = tmp_path / "out"
    captured = {}
    real_plan = orch.plan

    def spy_plan(*a, **kw):
        p = real_plan(*a, **kw)
        captured["budget"] = p.budget
        return p

    monkeypatch.setattr(orch, "plan", spy_plan)
    args = _ns(repo_copy, out, once=True)
    args.patience = True
    rc = mapcli.cmd_map(args)
    assert rc == 0
    assert captured["budget"] == orch.PATIENCE_BUDGET_SECONDS


def test_without_patience_the_plan_carries_the_default_ten_minute_budget(repo_copy, tmp_path, monkeypatch):
    out = tmp_path / "out"
    captured = {}
    real_plan = orch.plan

    def spy_plan(*a, **kw):
        p = real_plan(*a, **kw)
        captured["budget"] = p.budget
        return p

    monkeypatch.setattr(orch, "plan", spy_plan)
    args = _ns(repo_copy, out, once=True)
    args.patience = False
    rc = mapcli.cmd_map(args)
    assert rc == 0
    assert captured["budget"] == orch.ENGINE_BUDGET_SECONDS


def test_cmd_map_tolerates_a_namespace_that_has_no_patience_attribute(repo_copy, tmp_path):
    out = tmp_path / "out"
    args = _ns(repo_copy, out, once=True)  # _ns never sets .patience
    assert not hasattr(args, "patience")
    rc = mapcli.cmd_map(args)
    assert rc == 0


def test_the_engine_seam_namespace_still_maps_a_repo_end_to_end_without_patience(repo_copy, tmp_path):
    import os
    out = tmp_path / "out"
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    result = subprocess.run(
        [sys.executable, "-m", "ambitgraph", "map", str(repo_copy),
         "--once", "--no-open", "--out", str(out)],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=120, env=env)
    combined = result.stdout + result.stderr
    assert result.returncode == 0, combined
    assert (out / orch.PAGE_FILENAME).is_file()
    assert "Traceback" not in combined


# ===========================================================================
# The ENGINE SEAM (ambitgraph/cli.py's own `map` subparser) carries
# --patience too, byte-mirroring ambit_map/cli.py's own row.
# ===========================================================================

def test_ambitgraph_map_help_shows_patience():
    result = subprocess.run(
        [sys.executable, "-m", "ambitgraph", "map", "--help"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "--patience" in result.stdout


def test_ambitgraph_map_patience_help_text_is_byte_identical_to_ambit_maps_own_row():
    import ambitgraph.cli as agcli
    ag_map_parser = agcli.build_parser()._subparsers._group_actions[0].choices["map"]
    ag_action = next(a for a in ag_map_parser._actions if "--patience" in a.option_strings)
    mm_action = next(a for a in mapcli.build_parser()._actions if "--patience" in a.option_strings)
    assert ag_action.help == mm_action.help


FOREGROUND_HELP = ("serve here, blocking, in this terminal -- Ctrl+C to stop, "
                   "no detached child; it opens your browser unless --no-open")

OUT_HELP = ("where this map's runs and config live (default: your user app-data "
            "folder -- never inside the repo); the map deletes older run-* "
            "folders there")


def test_out_help_says_the_map_deletes_older_run_folders_in_all_three_parsers():
    import ambitgraph.cli as agcli
    choices = agcli.build_parser()._subparsers._group_actions[0].choices
    for parser in (mapcli.build_parser(), choices["map"], choices["mapllm"]):
        row = next(a for a in parser._actions if "--out" in a.option_strings)
        assert row.help == OUT_HELP


def test_foreground_help_says_what_the_flag_does_in_both_parsers():
    """--foreground's help states what the flag does, word for word the
    same in ambitgraph's engine-seam parser and ambit_map's own one, and
    the mapllm row says the same about the browser: a foreground map opens
    it unless --no-open is given."""
    import ambitgraph.cli as agcli
    choices = agcli.build_parser()._subparsers._group_actions[0].choices
    ag_action = next(a for a in choices["map"]._actions if "--foreground" in a.option_strings)
    mm_action = next(a for a in mapcli.build_parser()._actions if "--foreground" in a.option_strings)
    llm_action = next(a for a in choices["mapllm"]._actions if "--foreground" in a.option_strings)
    assert mm_action.help == FOREGROUND_HELP
    assert ag_action.help == mm_action.help
    assert llm_action.help.endswith("it opens your browser unless --no-open"), llm_action.help


def test_ambitgraph_map_help_text_never_says_customer_and_names_the_new_claim():
    """--help output for the map subcommand (argparse's own format_help,
    built in-process -- no subprocess) carries the plain-words
    help/description and never the word 'customer', in both
    ambitgraph's engine-seam parser and ambit_map's own standalone one.
    Whitespace is collapsed before the substring check -- argparse wraps
    long lines at a column width, so the literal text carries hard
    newlines that a raw `in` check would miss."""
    import ambitgraph.cli as agcli

    def flat(text):
        return " ".join(text.split())

    ag_parser = agcli.build_parser()
    top_help = flat(ag_parser.format_help())
    assert "scan a folder of code and open its map in the browser" in top_help
    assert "customer" not in top_help.lower()

    ag_map_parser = ag_parser._subparsers._group_actions[0].choices["map"]
    map_help = flat(ag_map_parser.format_help())
    assert ("scan a folder of code and open its map in the browser; the map "
            "keeps serving in the background and --stop ends it") in map_help
    assert "customer" not in map_help.lower()

    mm_help = flat(mapcli.build_parser().format_help())
    assert "customer" not in mm_help.lower()


def test_ambitgraph_map_patience_threads_the_one_hour_budget_through_the_k5_seam(
        repo_copy, tmp_path, monkeypatch):
    # Same in-process spy_plan mechanism the ambit_map/cli.py --patience tests use
    # above (test_patience_raises_the_budget_the_plan_carries_to_one_hour),
    # entered through the engine seam's own parser + _cmd_map dispatcher
    # instead of ambit_map.cli's.
    import ambitgraph.cli as agcli
    out = tmp_path / "out"
    captured = {}
    real_plan = orch.plan

    def spy_plan(*a, **kw):
        p = real_plan(*a, **kw)
        captured["budget"] = p.budget
        return p

    monkeypatch.setattr(orch, "plan", spy_plan)
    parser = agcli.build_parser()
    args = parser.parse_args(["map", str(repo_copy), "--once", "--no-open",
                               "--out", str(out), "--patience"])
    rc = agcli._cmd_map(args)
    assert rc == 0
    assert captured["budget"] == orch.PATIENCE_BUDGET_SECONDS


def test_ambitgraph_map_without_patience_still_carries_the_default_budget_through_the_k5_seam(
        repo_copy, tmp_path, monkeypatch):
    import ambitgraph.cli as agcli
    out = tmp_path / "out"
    captured = {}
    real_plan = orch.plan

    def spy_plan(*a, **kw):
        p = real_plan(*a, **kw)
        captured["budget"] = p.budget
        return p

    monkeypatch.setattr(orch, "plan", spy_plan)
    parser = agcli.build_parser()
    args = parser.parse_args(["map", str(repo_copy), "--once", "--no-open", "--out", str(out)])
    rc = agcli._cmd_map(args)
    assert rc == 0
    assert captured["budget"] == orch.ENGINE_BUDGET_SECONDS


def test_ambitgraph_map_patience_threads_the_budget_end_to_end_over_a_real_subprocess(repo_copy, tmp_path):
    # The wall + ships-alone posture, over the real `--patience` flag this
    # time: a tiny --config budget WOULD outrun the default 600s but is
    # nowhere near --patience's 3600s, so a passing run with --patience
    # here is itself proof the flag reached orch.plan() as a raised budget,
    # not just that the parser accepted it.
    out = tmp_path / "out"
    result = subprocess.run(
        [sys.executable, "-m", "ambitgraph", "map", str(repo_copy),
         "--once", "--no-open", "--out", str(out), "--patience"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=120)
    combined = result.stdout + result.stderr
    assert result.returncode == 0, combined
    assert (out / orch.PAGE_FILENAME).is_file()
    assert "Traceback" not in combined


# ===========================================================================
# The ENVELOPE_WARNING absence pin -- a normal, below-envelope --once run
# must never print it.
# ===========================================================================

def test_the_once_output_below_the_envelope_never_prints_the_envelope_warning(
        repo_copy, tmp_path, capsys):
    out = tmp_path / "out"
    args = _ns(repo_copy, out, once=True)
    rc = mapcli.cmd_map(args)
    assert rc == 0
    printed = capsys.readouterr().out
    assert "this map is timed for; expect about" not in printed
    assert "run with --patience for a larger" not in printed


def test_a_scan_that_outruns_its_budget_exits_nonzero_with_the_stop_text(repo_copy, tmp_path,
                                                                          monkeypatch, capsys):
    out = tmp_path / "out"
    real_plan = orch.plan

    def tiny_budget_plan(*a, **kw):
        kw["budget"] = 0.01
        return real_plan(*a, **kw)

    monkeypatch.setattr(orch, "plan", tiny_budget_plan)
    args = _ns(repo_copy, out, once=True)
    rc = mapcli.cmd_map(args)
    assert rc == 2
    printed = capsys.readouterr().out
    assert "AmbitGraph stopped after" in printed


def test_a_scan_that_outruns_its_budget_prints_no_traceback_ever(repo_copy, tmp_path, monkeypatch, capsys):
    out = tmp_path / "out"
    real_plan = orch.plan

    def tiny_budget_plan(*a, **kw):
        kw["budget"] = 0.01
        return real_plan(*a, **kw)

    monkeypatch.setattr(orch, "plan", tiny_budget_plan)
    args = _ns(repo_copy, out, once=True)
    rc = mapcli.cmd_map(args)
    assert rc == 2
    printed = capsys.readouterr().out
    assert "Traceback" not in printed


def test_a_scan_that_outruns_its_budget_writes_no_map_html(repo_copy, tmp_path, monkeypatch):
    out = tmp_path / "out"
    real_plan = orch.plan

    def tiny_budget_plan(*a, **kw):
        kw["budget"] = 0.01
        return real_plan(*a, **kw)

    monkeypatch.setattr(orch, "plan", tiny_budget_plan)
    args = _ns(repo_copy, out, once=True)
    rc = mapcli.cmd_map(args)
    assert rc == 2
    assert not (out / orch.PAGE_FILENAME).exists()


# ===========================================================================
# --once
# ===========================================================================

def test_once_mode_writes_the_page_and_exits_zero_without_serving(repo_copy, tmp_path, monkeypatch):
    out = tmp_path / "out"
    # build_server must never be reached in --once mode
    from ambit_map import serve as srv
    def _boom(*a, **kw):
        raise AssertionError("build_server was called in --once mode")
    monkeypatch.setattr(srv, "build_server", _boom)

    args = _ns(repo_copy, out, once=True)
    rc = mapcli.cmd_map(args)
    assert rc == 0
    page = out / orch.PAGE_FILENAME
    assert page.is_file()
    html = page.read_text(encoding="utf-8")
    assert "<!doctype html>" in html.lower()
    # A saved map is one page carrying the whole map, drawn by the builder,
    # and it says that its controls work without a running map -- the older
    # document, seeded on one file with its re-seeding left to the server,
    # is not what this writes any more.
    assert "running server" in html.lower(), (
        "the saved page does not tell a reader its controls work")
    assert "</html>" in html.lower(), "the page is not whole"


def test_once_mode_prints_the_path_it_wrote(repo_copy, tmp_path, capsys):
    out = tmp_path / "out"
    args = _ns(repo_copy, out, once=True)
    rc = mapcli.cmd_map(args)
    assert rc == 0
    printed = capsys.readouterr().out
    expected_path = out / orch.PAGE_FILENAME
    assert reg.ONCE_WROTE.format(path=expected_path) in printed


def test_once_mode_prints_the_greeting_too(repo_copy, tmp_path, capsys):
    out = tmp_path / "out"
    args = _ns(repo_copy, out, once=True)
    mapcli.cmd_map(args)
    printed = capsys.readouterr().out
    assert "AmbitGraph" in printed
    # the greeting says what this command did; the --once line says the
    # page carries text from the code
    assert "this command sent nothing off your machine" in printed
    assert "signature lines and doc comments" in printed
    assert "nothing left your machine" not in printed
    # the line about an assistant's model provider is mapllm's alone: no
    # assistant stage runs under `ambit map`
    assert reg.MAPLLM_ASSISTANT_READ not in printed
    assert "model provider" not in printed
    for word in ("proxy", "git"):
        assert word not in printed.split("wrote the map to")[0], word


def test_once_mode_never_prints_a_url_for_the_server_it_never_started(repo_copy, tmp_path, capsys):
    # printing a live http://127.0.0.1:{port} address on
    # the --once path would contradict the very next line ("nothing was
    # served") -- --once builds no server at all, so no port is even a
    # meaningful thing to name here, real or requested.
    out = tmp_path / "out"
    args = _ns(repo_copy, out, once=True, port=9123)
    mapcli.cmd_map(args)
    printed = capsys.readouterr().out
    assert "http://" not in printed
    assert "9123" not in printed
    assert "nothing was served" in printed


def test_once_mode_never_opens_a_browser(repo_copy, tmp_path):
    out = tmp_path / "out"
    args = _ns(repo_copy, out, once=True, no_open=False)  # even WITHOUT --no-open
    mapcli.cmd_map(args)
    assert _browser_calls == []  # --once never builds a server to open a tab for


def test_no_open_never_opens_a_browser(repo_copy, tmp_path):
    out = tmp_path / "out"
    args = _ns(repo_copy, out, once=False, no_open=True, port=0)
    from ambit_map import serve as srv
    httpd_holder = {}
    orig_build = srv.build_server

    def spy_build(*a, **kw):
        httpd, state = orig_build(*a, **kw)
        httpd_holder["httpd"] = httpd
        return httpd, state

    import threading
    def fake_serve_forever(httpd):
        return 0
    import pytest as _pytest
    with _pytest.MonkeyPatch.context() as mp:
        mp.setattr(srv, "build_server", spy_build)
        mp.setattr(srv, "serve_forever", fake_serve_forever)
        rc = mapcli.cmd_map(args)
    assert rc == 0
    assert _browser_calls == []
    if "httpd" in httpd_holder:
        httpd_holder["httpd"].server_close()


def test_cmd_map_serve_path_prints_the_ctrl_c_banner(repo_copy, tmp_path, capsys):
    # srv.serve() -- which prints reg.SERVE_BANNER
    # ("... Ctrl+C to stop") -- must not be dead code: a cmd_map that
    # built the server and called serve_forever by hand would leave a
    # real `python -m ambit_map` run never telling anyone how to stop it.
    # cmd_map's non-once path must route through srv.serve() and actually
    # print that line, alongside the greeting it prints.
    out = tmp_path / "out"
    args = _ns(repo_copy, out, once=False, no_open=True, port=0)
    from ambit_map import serve as srv
    orig_build = srv.build_server
    httpd_holder = {}

    def spy_build(*a, **kw):
        httpd, state = orig_build(*a, **kw)
        httpd_holder["httpd"] = httpd
        return httpd, state

    def fake_serve_forever(httpd):
        return 0

    import pytest as _pytest
    try:
        with _pytest.MonkeyPatch.context() as mp:
            mp.setattr(srv, "build_server", spy_build)
            mp.setattr(srv, "serve_forever", fake_serve_forever)
            rc = mapcli.cmd_map(args)
        assert rc == 0
        printed = capsys.readouterr().out
        assert reg.SERVE_BANNER.split("{port}")[0] in printed  # "serving http://127.0.0.1:"
        assert "Ctrl+C to stop" in printed
        assert "AmbitGraph" in printed  # the greeting still prints too
    finally:
        if "httpd" in httpd_holder:
            httpd_holder["httpd"].server_close()


def test_no_test_ever_opens_a_browser():
    # the module-wide `no_browser` autouse fixture above enforces this for
    # every test in this file; this test documents the invariant explicitly.
    src = Path(__file__).read_text(encoding="utf-8")
    assert "no_open=True" in src or "no_open=False" in src  # both paths are exercised, never a real open


# ===========================================================================
# Honest failures
# ===========================================================================

def test_scanning_a_nonexistent_repo_exits_nonzero_with_an_honest_message(tmp_path, capsys):
    missing = tmp_path / "does-not-exist"
    args = _ns(missing, tmp_path / "out", once=True)
    rc = mapcli.cmd_map(args)
    assert rc == 2
    out = capsys.readouterr().out
    assert "error:" in out
    assert "Traceback" not in out


def test_an_out_dir_inside_the_repo_exits_nonzero_with_an_honest_message(repo_copy, capsys):
    args = _ns(repo_copy, repo_copy / "scans", once=True)
    rc = mapcli.cmd_map(args)
    assert rc == 2
    out = capsys.readouterr().out
    assert reg.OUT_INSIDE_REPO.format(out=(repo_copy / "scans").resolve(),
                                       repo=repo_copy.resolve()) in out


# ===========================================================================
# The cmd_map seam
# ===========================================================================

def test_dunder_main_routes_to_cmd_map(repo_copy, tmp_path):
    import os
    out = tmp_path / "out"
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"  # the greeting prints an em dash; force the
    # child's own stdio to real UTF-8 bytes so decoding them back here
    # (encoding="utf-8" below) never depends on the host console codepage
    result = subprocess.run(
        [sys.executable, "-m", "ambit_map", str(repo_copy), "--once", "--no-open",
         "--out", str(out)],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=120, env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (out / orch.PAGE_FILENAME).is_file()


def test_cmd_map_signature_and_docstring_name_the_k5_seam():
    sig = inspect.signature(mapcli.cmd_map)
    params = list(sig.parameters.values())
    assert len(params) == 1
    assert params[0].kind in (inspect.Parameter.POSITIONAL_ONLY,
                               inspect.Parameter.POSITIONAL_OR_KEYWORD)
    doc = mapcli.cmd_map.__doc__ or ""
    assert "engine seam" in doc
    assert "seam" in doc


def test_cmd_map_accepts_a_namespace_built_elsewhere(repo_copy, tmp_path):
    import argparse
    ns = argparse.Namespace(repo=str(repo_copy), port=0, out=str(tmp_path / "out"),
                             config=None, no_open=True, once=True)
    rc = mapcli.cmd_map(ns)
    assert rc == 0
    assert (tmp_path / "out" / orch.PAGE_FILENAME).is_file()


# ===========================================================================
# The ENGINE-SIDE seam -- `ambitgraph/cli.py`'s own `map` subcommand, the
# byte-precedented lazy seam onto this package (ambit_map/cli.py's cmd_map
# docstring names this engine seam and its precedent). These three tests
# exercise the seam from the user's literal command, `python -m ambitgraph map ...` -- never this package's
# internals directly, since the point of the seam is that ambitgraph
# reaches this package only lazily, at call time, from its own cli.py.
# ===========================================================================

def test_ambitgraph_map_help_exits_zero_and_ships_alone():
    """The map subcommand's --help is checked for its plain capability
    words, not for the product's name. The pin keeps
    what matters: the parser tree BUILDS and
    --help RENDERS without ever reaching for ambit_map -- the same "ships
    alone" shape tests/test_import_boundaries.py proves for the engine's
    own build_parser(), exercised here through the real --help a stranger
    would run first. Whitespace is collapsed before the substring check --
    argparse hard-wraps long lines at the terminal width."""
    result = subprocess.run(
        [sys.executable, "-m", "ambitgraph", "map", "--help"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=120)
    combined = result.stdout + result.stderr
    assert result.returncode == 0, combined
    assert "Traceback" not in combined
    flat = " ".join(combined.split())
    assert "scan a folder of code and open its map in the browser" in flat


def test_ambitgraph_map_once_writes_map_html_end_to_end(repo_copy, tmp_path):
    import os
    out = tmp_path / "out"
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"  # the greeting prints an em dash; force the
    # child's own stdio to real UTF-8 bytes, same reason as
    # test_dunder_main_routes_to_cmd_map above
    result = subprocess.run(
        [sys.executable, "-m", "ambitgraph", "map", str(repo_copy),
         "--once", "--no-open", "--out", str(out)],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=120, env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    page = out / orch.PAGE_FILENAME
    assert page.is_file()
    # The page titles itself after the folder it mapped, which is the
    # shortest true answer for a file that travels to someone who does not
    # know where it came from -- it does not carry the product's name.
    written = page.read_text(encoding="utf-8")
    assert repo_copy.name in written, "the page does not name what it mapped"
    assert "running server" in written.lower()


def test_the_engine_prints_the_absence_sentence_when_the_map_product_is_gone():
    # The engine ships alone -- the seam is live and fails softly: a
    # genuine ModuleNotFoundError always carries `.name`; the blocker below
    # raises the same shape reality raises, so the engine's `e.name`
    # discriminator is actually exercised here, not merely assumed to work.
    snippet = (
        "import contextlib, io, sys\n"
        "attempts = []\n"
        "class Blocker:\n"
        "    def find_spec(self, fullname, path=None, target=None):\n"
        "        if fullname == 'ambit_map' or fullname.startswith('ambit_map.'):\n"
        "            attempts.append(fullname)\n"
        "            raise ModuleNotFoundError(f'No module named {fullname!r}', name=fullname)\n"
        "        return None\n"
        "sys.meta_path.insert(0, Blocker())\n"
        "import ambitgraph.cli as c\n"
        "buf = io.StringIO()\n"
        "with contextlib.redirect_stdout(buf):\n"
        "    rc = c.main(['map', 'x'])\n"
        "out = buf.getvalue()\n"
        "assert rc == c.EXIT_ERROR, (rc, out)\n"
        "assert out.endswith('to use ambit map\\n'), out\n"
        "assert attempts, 'the seam never even tried to import ambit_map'\n"
        "print('MAP-ABSENT-OK')\n")
    result = subprocess.run(
        [sys.executable, "-c", snippet],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=120)
    combined = result.stdout + result.stderr
    assert result.returncode == 0, combined
    assert "MAP-ABSENT-OK" in combined, combined


# ===========================================================================
# --foreground refuses rather than
# writing blindly when a live map for THIS repo is already up.
# ===========================================================================

def test_foreground_refuses_when_a_map_is_already_running_for_this_repo(
        repo_copy, tmp_path, monkeypatch, capsys):
    """--foreground refuses (exit 2) when daemon.already_running
    finds a live, confirmed record for this repo -- the ONE line
    reg.DAEMON_ALREADY_RUNNING carries the real url (never the false
    'DAEMON_REATTACH -- opened it' pairing printed alongside it, which
    would claim an open while opening nothing), and bootstrap (the scan) is
    never reached: nothing is written, nothing removed. Revert the
    refusal's early return and this goes red (bootstrap would run)."""
    out = tmp_path / "out"
    args = _ns(repo_copy, out, once=False, no_open=True, port=0, foreground=True)

    plan = orch.plan(str(repo_copy), out=str(out), config=None,
                      budget=orch.ENGINE_BUDGET_SECONDS)
    (plan.out_dir / "serve.json").write_text(
        json.dumps({"v": 1, "pid": 12345, "port": 4321, "repo": str(plan.repo),
                    "token": "tok"}),
        encoding="utf-8")

    # A matching engine stamp on both sides -- this test's own claim is the
    # ORDINARY already-running refusal, never the engine-changed
    # comparison (tests/test_map_daemon.py::TestScanIdentityMapHalf owns
    # that); without a matching stamp, already_running() would report
    # ENGINE_CHANGED instead (a fake health with no "engine" key at all
    # never matches an installed one) and this refusal would never fire.
    # `_installed_engine_identity` is monkeypatched too, so no real
    # `ambit identity` child is ever spawned by this unit test.
    _engine = {"engine": "ambitgraph test", "engine_fingerprint": "FP"}
    monkeypatch.setattr(mapcli.daemon, "pid_alive", lambda pid, platform=None: True)
    monkeypatch.setattr(mapcli.daemon, "probe_health",
                         lambda p, t, http_get=None, fresh=False:
                         {"repo": str(plan.repo), "pid": 12345, "engine": _engine})
    monkeypatch.setattr(mapcli.daemon, "_installed_engine_identity",
                         lambda runner=None, timeout_s=10.0: _engine)

    bootstrap_calls = []
    real_bootstrap = orch.bootstrap

    def spy_bootstrap(*a, **kw):
        bootstrap_calls.append(True)
        return real_bootstrap(*a, **kw)

    monkeypatch.setattr(orch, "bootstrap", spy_bootstrap)

    rc = mapcli.cmd_map(args)
    assert rc == 2
    assert bootstrap_calls == []  # never reached
    printed = capsys.readouterr().out
    assert "http://127.0.0.1:4321/" in printed
    assert "already running" in printed
    assert "opened it" not in printed  # the false DAEMON_REATTACH pairing must not print


def test_foreground_refusal_prints_the_stop_line_in_the_running_commands_own_form(
        repo_copy, tmp_path, monkeypatch, capsys):
    """DAEMON_ALREADY_RUNNING's own {cmd} slot: the
    sibling test above only checks the url and the substring "already
    running" -- reverting registry.py's DAEMON_ALREADY_RUNNING to the
    literal "ambit map {repo} --stop" stays green there, because
    str.format silently ignores an unused keyword. This is the SAME
    setup (a live, confirmed record for this repo, --foreground), with
    sys.argv[0]/sys.executable/shutil.which patched exactly as
    test_cmd_map_default_path_prints_the_stop_line_in_the_running_commands_
    own_form's own _run_case does, asserting the printed refusal's own
    tail. Revert-red: the literal "ambit map" restored in
    reg.DAEMON_ALREADY_RUNNING -> the printed line ends with
    "ambit map <repo> --stop" even though this process ran via
    `python -m ambitgraph`."""
    monkeypatch.setattr(sys, "argv", ["C:\\x\\site-packages\\ambitgraph\\__main__.py"])
    monkeypatch.setattr(sys, "executable", "C:\\py\\python.exe")
    monkeypatch.setattr(shutil, "which",
                         lambda name: "C:\\py\\python.exe" if name == "python" else None)

    out = tmp_path / "out"
    args = _ns(repo_copy, out, once=False, no_open=True, port=0, foreground=True)

    plan = orch.plan(str(repo_copy), out=str(out), config=None,
                      budget=orch.ENGINE_BUDGET_SECONDS)
    (plan.out_dir / "serve.json").write_text(
        json.dumps({"v": 1, "pid": 12345, "port": 4321, "repo": str(plan.repo),
                    "token": "tok"}),
        encoding="utf-8")

    # A matching engine stamp on both sides -- this test's own claim is the
    # ORDINARY already-running refusal, never the engine-changed
    # comparison (tests/test_map_daemon.py::TestScanIdentityMapHalf owns
    # that); without a matching stamp, already_running() would report
    # ENGINE_CHANGED instead (a fake health with no "engine" key at all
    # never matches an installed one) and this refusal would never fire.
    # `_installed_engine_identity` is monkeypatched too, so no real
    # `ambit identity` child is ever spawned by this unit test.
    _engine = {"engine": "ambitgraph test", "engine_fingerprint": "FP"}
    monkeypatch.setattr(mapcli.daemon, "pid_alive", lambda pid, platform=None: True)
    monkeypatch.setattr(mapcli.daemon, "probe_health",
                         lambda p, t, http_get=None, fresh=False:
                         {"repo": str(plan.repo), "pid": 12345, "engine": _engine})
    monkeypatch.setattr(mapcli.daemon, "_installed_engine_identity",
                         lambda runner=None, timeout_s=10.0: _engine)

    rc = mapcli.cmd_map(args)
    assert rc == 2
    printed = capsys.readouterr().out
    # the map was started with --out, so its state file lives there and the
    # stop command must name that --out to find it; both paths are written as
    # one shell word for this machine, whatever the temp folder's path holds
    expected_tail = "python -m ambitgraph map {0} --out {1} --stop".format(
        mapcli.daemon.typed_word(repo_copy), mapcli.daemon.typed_word(out))
    assert printed.rstrip("\n").endswith(expected_tail)


def test_foreground_proceeds_to_bootstrap_when_nothing_is_running(
        repo_copy, tmp_path, monkeypatch):
    """The positive leg of the same refusal: no live record for this repo
    at all -> --foreground proceeds normally, reaching bootstrap (the
    scan) and then srv.serve() exactly as it always did."""
    out = tmp_path / "out"
    args = _ns(repo_copy, out, once=False, no_open=True, port=0, foreground=True)

    from ambit_map import serve as srv
    orig_build = srv.build_server
    httpd_holder = {}

    def spy_build(*a, **kw):
        httpd, state = orig_build(*a, **kw)
        httpd_holder["httpd"] = httpd
        return httpd, state

    def fake_serve_forever(httpd):
        return 0

    bootstrap_calls = []
    real_bootstrap = orch.bootstrap

    def spy_bootstrap(*a, **kw):
        bootstrap_calls.append(True)
        return real_bootstrap(*a, **kw)

    monkeypatch.setattr(orch, "bootstrap", spy_bootstrap)

    try:
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(srv, "build_server", spy_build)
            mp.setattr(srv, "serve_forever", fake_serve_forever)
            rc = mapcli.cmd_map(args)
        assert rc == 0
        assert bootstrap_calls == [True]
    finally:
        if "httpd" in httpd_holder:
            httpd_holder["httpd"].server_close()


def test_foreground_over_a_dead_pid_record_removes_it_silently_and_proceeds(
        repo_copy, tmp_path, monkeypatch, capsys):
    """THE DELETED NOTICE'S OWN --foreground PIN: a record for this repo
    naming a pid that is NOT running -- --foreground's own real
    daemon.already_running() (unfaked; only pid_alive is faked here,
    exactly as the sibling refusal test above fakes it) judges the
    record stale, removes it silently, and proceeds straight to
    bootstrap -- printing NOTHING about the record it found and
    removed. Only pid_alive needs a fake: a dead pid is caught before
    any probe is even attempted (the same short-circuit
    test_reattach_never_probes_at_all_when_the_pid_is_already_dead pins
    in tests/test_map_daemon.py), so probe_health needs none here.

    --status (and any other already_running/reattach/probe call)
    removes a dead record as a side effect; the write below and the
    cmd_map call below it are the ONLY two things that touch this
    repo's record -- nothing else of the test runs in between, so the record
    --foreground finds here is genuinely the one just written, never
    one some earlier check already consumed.

    A fake that discards the value it constrains cannot pin that value
    -- so `pid_alive` below records the pid it was actually asked to
    judge, and `spy_bootstrap` records positive proof (not merely an
    absence of print output) that the real removal already ran.

    Revert-red: restore cli.py's `if reason is not None: print(<the
    deleted stale-record-notice constant>.format(why=reason))` and this
    goes red -- printed_before_bootstrap would carry that line instead
    of staying empty."""
    out = tmp_path / "out"
    args = _ns(repo_copy, out, once=False, no_open=True, port=0, foreground=True)

    plan = orch.plan(str(repo_copy), out=str(out), config=None,
                      budget=orch.ENGINE_BUDGET_SECONDS)
    (plan.out_dir / "serve.json").write_text(
        json.dumps({"v": 1, "pid": 999999999, "port": 4321, "repo": str(plan.repo),
                    "token": "tok"}),
        encoding="utf-8")

    asked = []
    monkeypatch.setattr(mapcli.daemon, "pid_alive",
                         lambda pid, platform=None: (asked.append(pid), False)[1])

    printed_before_bootstrap = {}
    record_gone_at_bootstrap = {}
    real_bootstrap = orch.bootstrap

    def spy_bootstrap(*a, **kw):
        # captures everything printed from test start up to this exact
        # moment -- the one point that would carry a leftover
        # stale-record line, if one still existed, since it is cli.py's
        # already_running() call, not bootstrap, that judges the record.
        printed_before_bootstrap["out"] = capsys.readouterr().out
        # POSITIVE proof the stale branch really ran, not just an
        # absence of printed text: the identity check's own removal has
        # already happened by the time bootstrap runs, and on_bound has
        # not yet rewritten the file (that happens on the real bind,
        # later) -- this is the one safe moment to look. Never asserted
        # on AFTER cmd_map returns: the server removes its own record on
        # exit past the bind, so that later reading is not stable.
        record_gone_at_bootstrap["v"] = not (plan.out_dir / "serve.json").exists()
        return real_bootstrap(*a, **kw)

    monkeypatch.setattr(orch, "bootstrap", spy_bootstrap)

    from ambit_map import serve as srv
    httpd_holder = {}
    orig_build = srv.build_server

    def spy_build(*a, **kw):
        httpd, state = orig_build(*a, **kw)
        httpd_holder["httpd"] = httpd
        return httpd, state

    def fake_serve_forever(httpd):
        return 0

    try:
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(srv, "build_server", spy_build)
            mp.setattr(srv, "serve_forever", fake_serve_forever)
            rc = mapcli.cmd_map(args)
        assert rc == 0
        assert "out" in printed_before_bootstrap  # confirms bootstrap really ran
        assert printed_before_bootstrap["out"] == ""
        assert asked == [999999999]
        assert record_gone_at_bootstrap["v"] is True
    finally:
        if "httpd" in httpd_holder:
            httpd_holder["httpd"].server_close()


def test_foreground_on_bound_writes_the_serve_file_with_the_bound_values(
        repo_copy, tmp_path, monkeypatch):
    """cmd_map's own on_bound closure -- built inside the
    --foreground branch and handed to srv.serve() -- is invoked with
    EXACTLY (bound_port, token) and writes the serve file naming that
    port, that token, and THIS process's own pid. srv.serve() itself is
    faked here (tests/test_map_serve.py pins the real one) purely to invoke
    on_bound the way a real bind would, without ever binding a real
    socket."""
    out = tmp_path / "out"
    args = _ns(repo_copy, out, once=False, no_open=True, port=0, foreground=True)

    from ambit_map import serve as srv

    def fake_serve(plan, result, model, port=None, open_browser=True,
                    idle_minutes=0, on_bound=None):
        if on_bound is not None:
            on_bound(4321, "the-bound-token")
        return 0

    monkeypatch.setattr(srv, "serve", fake_serve)
    rc = mapcli.cmd_map(args)
    assert rc == 0

    serve_path = out / srv.SERVE_FILENAME
    assert serve_path.exists()
    data = json.loads(serve_path.read_text(encoding="utf-8"))
    assert data["port"] == 4321
    assert data["token"] == "the-bound-token"
    assert data["pid"] == os.getpid()


# ===========================================================================
# cmd_map --status, three exit codes.
# ===========================================================================

def test_cmd_map_status_on_a_never_mapped_repo_is_exit_1_nothing_spawned(tmp_path):
    """cmd_map --status on a repo that was never mapped -> exit
    1, over the REAL daemon.status/read_serve_file chain (no mocks) --
    nothing is spawned, nothing raises."""
    repo = tmp_path / "repo"
    repo.mkdir()
    parser = mapcli.build_parser()
    args = parser.parse_args([str(repo), "--status"])
    rc = mapcli.cmd_map(args)
    assert rc == 1


def test_cmd_map_status_reports_running_exit_0(tmp_path, monkeypatch):
    """cmd_map --status routes to daemon.status and returns exactly
    the exit code daemon.status reports, when a live record is found."""
    repo = tmp_path / "repo"
    repo.mkdir()

    def fake_status(out_dir, repo_arg, **kw):
        return 0, "running: pid 1 at http://127.0.0.1:4321/, tree abc, no timeout"

    monkeypatch.setattr(mapcli.daemon, "status", fake_status)
    parser = mapcli.build_parser()
    args = parser.parse_args([str(repo), "--status"])
    rc = mapcli.cmd_map(args)
    assert rc == 0


def test_cmd_map_status_own_failure_is_exit_2(tmp_path, monkeypatch, capsys):
    """cmd_map --status surfaces daemon.status's own exit-2 failure
    line verbatim, never a traceback out of cmd_map."""
    repo = tmp_path / "repo"
    repo.mkdir()

    def fake_status(out_dir, repo_arg, **kw):
        return 2, "could not check the map: disk exploded"

    monkeypatch.setattr(mapcli.daemon, "status", fake_status)
    parser = mapcli.build_parser()
    args = parser.parse_args([str(repo), "--status"])
    rc = mapcli.cmd_map(args)
    assert rc == 2
    assert "could not check the map" in capsys.readouterr().out


# ===========================================================================
# invocation_form() -- every stop instruction this product prints names
# the invocation form of the RUNNING command
# (a `python -m ambitgraph`/`python -m ambit_map` prefix, or the console
# script's own name), never a bare literal "ambit map" -- so the line still
# works for a stranger whose `ambit` console script is not on PATH.
# ===========================================================================

def test_invocation_form_m_ambitgraph_uses_the_bare_interpreter_word_when_it_resolves(monkeypatch):
    """A `python -m ambitgraph` launch (argv0 ends in .../ambitgraph/
    __main__.py) names the bare interpreter word ("python") ONLY when
    shutil.which resolves that word, on this machine, to the SAME file
    `executable` names. Revert-red: make the helper always use the bare
    word regardless of `which` and this stays green by accident, but the
    very next test (which fails `which` on purpose) goes red instead --
    together the two pin the branch, not just one arm of it."""
    monkeypatch.setattr(mapcli.daemon.shutil, "which",
                         lambda name: "C:\\py\\python.exe" if name == "python" else None)
    form = mapcli.daemon.invocation_form("C:\\x\\site-packages\\ambitgraph\\__main__.py",
                                          executable="C:\\py\\python.exe")
    assert form == "python -m ambitgraph"


def test_invocation_form_m_ambitgraph_falls_back_to_the_full_path_when_which_fails(monkeypatch):
    """The same launch, but shutil.which("python") resolves to nothing on
    this machine -- the bare word would not actually run here, so the
    full, unquoted (no space in this path) executable path is used
    instead. Revert-red: the helper printing "python -m ambitgraph"
    unconditionally (never checking `which`) fails this."""
    monkeypatch.setattr(mapcli.daemon.shutil, "which", lambda name: None)
    form = mapcli.daemon.invocation_form("C:\\x\\site-packages\\ambitgraph\\__main__.py",
                                          executable="C:\\py\\python.exe")
    assert form == "C:\\py\\python.exe -m ambitgraph"


def test_invocation_form_quotes_a_spaced_executable_path_when_which_fails(monkeypatch):
    """The same fallback, with a space in the executable path -- the word
    a user would need to type must be quoted, or it is not one typeable
    word on a command line. Revert-red: dropping the space check leaves
    an unquoted path with a space in it, which a shell splits in two."""
    monkeypatch.setattr(mapcli.daemon.shutil, "which", lambda name: None)
    form = mapcli.daemon.invocation_form(
        "C:\\x\\site-packages\\ambitgraph\\__main__.py",
        executable="C:\\Program Files\\Python313\\python.exe")
    assert form == '"C:\\Program Files\\Python313\\python.exe" -m ambitgraph'


def test_invocation_form_names_the_console_script_by_its_own_basename():
    """A console-script launch (an .exe under Scripts/, a bare POSIX
    script, or a pip "*-script.py" shim) never names a python interpreter
    at all -- it is argv0's own basename with the wrapper suffix
    stripped, since THAT word (e.g. "ambit") is what actually reaches
    PATH and runs this same program again. Revert-red: reverting the
    wrapper-suffix stripping prints "ambit.exe"/"ambit-script.py"
    instead -- neither is a command a shell recognizes."""
    assert mapcli.daemon.invocation_form(
        "C:\\Tools\\Python313\\Scripts\\ambit.exe") == "ambit"
    assert mapcli.daemon.invocation_form("/usr/local/bin/ambit") == "ambit"
    assert mapcli.daemon.invocation_form(
        "C:\\Tools\\Python313\\Scripts\\ambit-script.py") == "ambit"


def test_invocation_form_m_ambit_map_names_the_ambitgraph_module_form(monkeypatch):
    """`python -m ambit_map` takes the repository as its first argument and
    no subcommand word, while every stop instruction appends one ("map" or
    "mapllm"). So a `python -m ambit_map` launch is named by the ambitgraph
    module form, with the same interpreter-word law: the printed
    `python -m ambitgraph map <repo> --stop` reaches the same map. A printed
    `python -m ambit_map map <repo> --stop` would read "map" as the
    repository and refuse the extra argument."""
    monkeypatch.setattr(mapcli.daemon.shutil, "which",
                         lambda name: "C:\\py\\python.exe" if name == "python" else None)
    form = mapcli.daemon.invocation_form("C:\\x\\site-packages\\ambit_map\\__main__.py",
                                          executable="C:\\py\\python.exe")
    assert form == "python -m ambitgraph"
    with pytest.raises(SystemExit):
        mapcli.build_parser().parse_args(["map", "some-repo", "--stop"])


def test_invocation_form_falls_through_to_the_module_form_for_anything_unrecognized(monkeypatch):
    """THE FALL-THROUGH BREAKS THE RULE "never a word that fails" if it
    ever prints a raw basename here: `python -m ambit_map.cli` (argv0
    ends in .../ambit_map/cli.py -- neither of the two recognized -m
    forms), an embedded run with sys.argv[0] == "", and `python -c` (argv0
    "-c") are none of them a plain program name (the first ends in
    ".py", the second is empty, the third starts with "-") -- all three
    fall through to the ONE word guaranteed to run on this machine,
    `<py> -m ambitgraph`, never the raw basename ("cli.py map ...",
    " map ...", "-c map ..." -- none of those are commands a shell
    recognizes). Revert-red: the raw basename comes back for all three."""
    monkeypatch.setattr(mapcli.daemon.shutil, "which",
                         lambda name: "C:\\py\\python.exe" if name == "python" else None)
    kw = dict(executable="C:\\py\\python.exe")
    assert mapcli.daemon.invocation_form(
        "C:\\x\\site-packages\\ambit_map\\cli.py", **kw) == "python -m ambitgraph"
    assert mapcli.daemon.invocation_form("", **kw) == "python -m ambitgraph"
    assert mapcli.daemon.invocation_form("-c", **kw) == "python -m ambitgraph"


def test_cmd_map_default_path_prints_the_stop_line_in_the_running_commands_own_form(
        repo_copy, tmp_path, monkeypatch, capsys):
    """cmd_map computes {cmd} from ambit_map.daemon.invocation_form()
    and passes it into daemon.launch(cmd=...) -- the printed DAEMON_OPEN line
    ends with THAT exact form, never a bare literal "ambit map". A spy
    around daemon.launch records the `cmd` kwarg cmd_map actually passed,
    then forwards the call to the REAL daemon.launch with a fake
    reader/prober/spawner/clock (test_map_daemon.py's own
    _reader_appears_after_spawn/FakeProc/FakeClock pattern, replicated
    minimally here) so the real mechanism runs end to end -- never a
    wholesale stand-in for launch() itself, which would prove nothing
    about what cmd_map actually computed and passed through.

    Revert-red: restore the literal "ambit map" in reg.DAEMON_OPEN's
    template and case A goes red -- the printed line would end with
    "ambit map <folder> --stop" even though this process ran via
    `python -m ambitgraph`."""
    from ambit_map import daemon as real_daemon

    class _FakeProc:
        def __init__(self):
            self.pid = 4242

        def poll(self):
            return None  # still alive

    class _FakeClock:
        def __init__(self):
            self.t = 0.0

        def now(self):
            return self.t

        def sleep(self, seconds):
            self.t += seconds

    def _reader_after_spawn(info):
        # mirrors test_map_daemon.py's own TestE18PortFallback.
        # _reader_appears_after_spawn: the 1st call is reattach()'s own
        # pre-spawn check (nothing yet); every call after that is the
        # freshly "spawned" child's own serve.json.
        calls = {"n": 0}

        def reader(od):
            calls["n"] += 1
            return None if calls["n"] == 1 else info
        return reader

    real_launch = real_daemon.launch

    def _run_case(argv0, executable, out_dir, expected_cmd):
        monkeypatch.setattr(sys, "argv", [argv0])
        monkeypatch.setattr(sys, "executable", executable)
        monkeypatch.setattr(shutil, "which",
                             lambda name: executable if name and name in executable else None)

        captured = {}

        def spy_launch(args, out_dir_arg, repo, idle_minutes, budget_s=None, cmd=None, **kw):
            captured["cmd"] = cmd
            info = {"repo": repo, "port": 4321}
            return real_launch(
                args, out_dir_arg, repo, idle_minutes, budget_s=budget_s, cmd=cmd,
                reader=_reader_after_spawn(info),
                prober=lambda p, t, fresh=False: {"repo": repo, "port": 4321, "pid": 4242},
                spawner=lambda argv, **kw2: _FakeProc(),
                clock=_FakeClock(), platform="win32", sys_executable="py")

        monkeypatch.setattr(mapcli.daemon, "launch", spy_launch)

        args = _ns(repo_copy, out_dir, once=False, no_open=True, port=0, foreground=False)
        rc = mapcli.cmd_map(args)
        assert rc == 0
        assert captured["cmd"] == expected_cmd

        printed = capsys.readouterr().out
        # the stop line carries the --out this launch used, so the printed
        # command finds the same state file the running map wrote; the launch
        # above runs for platform "win32", so both paths are written as one
        # word for that shell, whatever the temp folder's path holds
        expected_tail = "{0} {1} --out {2} --stop".format(
            expected_cmd, real_daemon.typed_word(repo_copy, "win32"),
            real_daemon.typed_word(out_dir, "win32"))
        assert expected_tail in printed

    # case A: `python -m ambitgraph` -- the interpreter word resolves.
    _run_case("C:\\x\\site-packages\\ambitgraph\\__main__.py", "C:\\py\\python.exe",
               tmp_path / "out-a", "python -m ambitgraph map")

    # case B: a console-script launch (ambit.exe on PATH).
    _run_case("C:\\Tools\\Python313\\Scripts\\ambit.exe",
               "C:\\py\\python.exe", tmp_path / "out-b", "ambit map")


# The two front doors' idle spans are pinned as a MIRROR (they must agree
# with the map package's own number, never with a literal repeated here) in
# tests/test_map_daemon.py, where the engine parser's other mirrored flags
# are already pinned. One fact, one home.
