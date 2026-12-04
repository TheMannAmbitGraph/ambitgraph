"""`ambit console serve`.

A local, read-only HTTP mirror of `ambit cockpit`'s output: it reads the
same --runs directory and rebuilds the shell IN MEMORY when the directory
changes, but it never writes cockpit.html or anything else to disk. Bound
to 127.0.0.1 only, by design -- no --host flag.

Mirrors the `gate serve` wiring pattern (cli.py's _cmd_gate lazily imports
gate_server; console.py mirrors that with build_server()/serve()). Reuses
the completed_scan_dir / mini_repo / no_git / units_fixture fixture idiom
from test_cli.py / conftest.py.
"""
import http.client
import json
import os
import threading
import time
import urllib.error
import urllib.request

import pytest

from ambitgraph.cli import build_parser
from test_cli import completed_scan_dir


def _make_runs_dir(mini_repo, tmp_path, units_fixture, *, damaged=False):
    runs_dir = tmp_path / "allruns"
    runs_dir.mkdir()
    base = tmp_path / "base"
    base.mkdir()
    out = completed_scan_dir(mini_repo, base, units_fixture)
    out.rename(runs_dir / "run-ok")
    if damaged:
        bad = runs_dir / "run-bad"
        (bad / "map").mkdir(parents=True)
        (bad / "map" / "draft_map.json").write_text("{broken", encoding="utf-8")
    return runs_dir


def _url(port, path=""):
    return f"http://127.0.0.1:{port}{path}"


@pytest.fixture
def running_server(mini_repo, no_git, tmp_path, units_fixture):
    """A real console server, started in a background thread on an
    OS-assigned port, over a fixture with one healthy + one damaged run."""
    from ambitgraph import console
    runs_dir = _make_runs_dir(mini_repo, tmp_path, units_fixture, damaged=True)
    httpd = console.build_server(str(runs_dir), port=0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    port = httpd.server_address[1]
    try:
        yield httpd, runs_dir, port
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


# --- the basic surface -------------------------------------------------

def test_get_root_returns_200_html_with_shell_and_fixture_runs(running_server):
    _, _, port = running_server
    resp = urllib.request.urlopen(_url(port, "/"), timeout=5)
    assert resp.status == 200
    body = resp.read().decode("utf-8")
    assert "<title>AmbitGraph</title>" in body
    assert 'data-run-card="run-ok"' in body
    assert 'data-run-error="run-bad"' in body            # damaged run serves fine
    assert resp.headers.get("Content-Type") == "text/html; charset=utf-8"
    assert resp.headers.get("Cache-Control") == "no-store"
    assert resp.headers.get("X-Ambit-Generated-At")


def test_unknown_path_is_404(running_server):
    _, _, port = running_server
    with pytest.raises(urllib.error.HTTPError) as exc:
        urllib.request.urlopen(_url(port, "/nope"), timeout=5)
    assert exc.value.code == 404


def test_post_is_405(running_server):
    _, _, port = running_server
    req = urllib.request.Request(_url(port, "/"), data=b"", method="POST")
    with pytest.raises(urllib.error.HTTPError) as exc:
        urllib.request.urlopen(req, timeout=5)
    assert exc.value.code == 405
    assert exc.value.headers.get("Allow") == "GET, HEAD"


def test_healthz_shape(running_server):
    _, _, port = running_server
    resp = urllib.request.urlopen(_url(port, "/healthz"), timeout=5)
    assert resp.status == 200
    assert resp.headers.get("Content-Type", "").startswith("application/json")
    payload = json.loads(resp.read().decode("utf-8"))
    assert payload["ok"] is True
    assert payload["runs"] == 2                          # run-ok + run-bad
    assert payload["damaged"] == 1
    assert payload["generated_at"]


def test_bound_to_127_0_0_1_only(running_server):
    httpd, _, _ = running_server
    assert httpd.server_address[0] == "127.0.0.1"


def test_serve_writes_nothing_to_the_runs_dir(running_server):
    httpd, runs_dir, port = running_server

    def _snapshot():
        return sorted(p.relative_to(runs_dir).as_posix()
                      for p in runs_dir.rglob("*") if p.is_file())

    before = _snapshot()
    for _ in range(3):
        urllib.request.urlopen(_url(port, "/"), timeout=5).read()
        urllib.request.urlopen(_url(port, "/healthz"), timeout=5).read()
    after = _snapshot()
    assert after == before
    assert not (runs_dir / "cockpit.html").exists()


# --- live rebuild on change ----------------------------------------------

def test_live_rebuild_reflects_mutated_draft_after_mtime_bump(
        mini_repo, no_git, tmp_path, units_fixture):
    from ambitgraph import console
    runs_dir = _make_runs_dir(mini_repo, tmp_path, units_fixture)
    httpd = console.build_server(str(runs_dir), port=0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    port = httpd.server_address[1]
    try:
        body1 = urllib.request.urlopen(_url(port, "/"), timeout=5).read().decode("utf-8")
        assert "MUTATED-MARKER-REPO" not in body1

        draft_p = runs_dir / "run-ok" / "map" / "draft_map.json"
        data = json.loads(draft_p.read_text(encoding="utf-8"))
        data["repo"] = "MUTATED-MARKER-REPO"
        draft_p.write_text(json.dumps(data), encoding="utf-8")
        future = time.time() + 5
        os.utime(draft_p, (future, future))

        body2 = urllib.request.urlopen(_url(port, "/"), timeout=5).read().decode("utf-8")
        assert "MUTATED-MARKER-REPO" in body2
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


# --- CLI wiring -------------------------------------------------------

def test_console_serve_cli_parses_its_flags():
    ap = build_parser()
    ns = ap.parse_args(["console", "serve", "--runs", "X", "--port", "9",
                        "--repo-root", "Y", "--depth", "full", "--demo"])
    assert ns.cmd == "console"
    assert ns.console_cmd == "serve"
    assert ns.runs == "X"
    assert ns.port == 9
    assert ns.repo_root == "Y"
    assert ns.depth == "full"
    assert ns.demo is True


def test_console_serve_cli_defaults():
    ap = build_parser()
    ns = ap.parse_args(["console", "serve", "--runs", "X"])
    assert ns.port == 8787
    assert ns.repo_root is None
    assert ns.depth == "auto"
    assert ns.demo is False


# --- hardening: host checks, rebuild coverage, errors, HEAD ------------

# Host header allowlist (DNS rebinding)

def test_forged_host_header_is_403(running_server):
    _, _, port = running_server
    req = urllib.request.Request(_url(port, "/"),
                                 headers={"Host": "evil.example:9999"})
    with pytest.raises(urllib.error.HTTPError) as exc:
        urllib.request.urlopen(req, timeout=5)
    assert exc.value.code == 403
    body = exc.value.read().decode("utf-8")
    # localhost and [::1] are answered too, so the refusal names no one address
    assert "answers only to requests addressed to this machine" in body
    assert "only to 127.0.0.1" not in body
    assert "evil.example" in body


def test_forged_host_on_healthz_is_also_403(running_server):
    _, _, port = running_server
    req = urllib.request.Request(_url(port, "/healthz"),
                                 headers={"Host": "evil.example"})
    with pytest.raises(urllib.error.HTTPError) as exc:
        urllib.request.urlopen(req, timeout=5)
    assert exc.value.code == 403


# The staleness fingerprint must cover repo_root canon files too

def test_live_rebuild_reflects_repo_root_canon_file_change(
        mini_repo, no_git, tmp_path, units_fixture):
    from ambitgraph import console
    runs_dir = _make_runs_dir(mini_repo, tmp_path, units_fixture)
    canon = tmp_path / "canon"
    canon.mkdir()
    (canon / "AGENTS.md").write_text("original canon text\n", encoding="utf-8")
    httpd = console.build_server(str(runs_dir), port=0, repo_root=str(canon))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    port = httpd.server_address[1]
    try:
        body1 = urllib.request.urlopen(_url(port, "/"), timeout=5).read().decode("utf-8")
        assert "original canon text" in body1
        assert "EDITED-CANON-MARKER" not in body1

        agents_p = canon / "AGENTS.md"
        agents_p.write_text("EDITED-CANON-MARKER\n", encoding="utf-8")
        future = time.time() + 5
        os.utime(agents_p, (future, future))

        body2 = urllib.request.urlopen(_url(port, "/"), timeout=5).read().decode("utf-8")
        assert "EDITED-CANON-MARKER" in body2
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


# Windows double-bind

def test_double_bind_same_port_raises(mini_repo, no_git, tmp_path,
                                      units_fixture):
    from ambitgraph import console
    runs_dir = _make_runs_dir(mini_repo, tmp_path, units_fixture)
    first = console.build_server(str(runs_dir), port=0)
    taken_port = first.server_address[1]
    try:
        with pytest.raises(OSError):
            console.build_server(str(runs_dir), port=taken_port)
    finally:
        first.server_close()


# do_GET exception guard -> 500, server survives

def test_get_root_survives_builder_exception_with_500(
        mini_repo, no_git, tmp_path, units_fixture, monkeypatch):
    import ambitgraph.cli as cli_mod
    from ambitgraph import console
    runs_dir = _make_runs_dir(mini_repo, tmp_path, units_fixture)
    httpd = console.build_server(str(runs_dir), port=0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    port = httpd.server_address[1]

    def _boom(*a, **k):
        raise RuntimeError("simulated build failure")
    monkeypatch.setattr(cli_mod, "build_cockpit_html", _boom)
    try:
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(_url(port, "/"), timeout=5)
        assert exc.value.code == 500
        body = exc.value.read().decode("utf-8")
        assert "simulated build failure" in body

        # the server survives -- undo the monkeypatch and confirm the very
        # next request is served normally
        monkeypatch.undo()
        resp = urllib.request.urlopen(_url(port, "/"), timeout=5)
        assert resp.status == 200
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


# A damaged run's handling is covered loader-side in
# test_cockpit_failclosed.py, not here on the serve side

# _cmd_console --runs handling

def test_console_serve_refuses_nonexistent_runs_dir(tmp_path, capsys):
    from ambitgraph.cli import EXIT_ERROR, main
    missing = tmp_path / "nope"
    rc = main(["console", "serve", "--runs", str(missing)])
    assert rc == EXIT_ERROR
    out = capsys.readouterr().out
    assert "no scan runs" in out.lower()


def test_console_serve_banner_names_resolved_path_and_empty_notice(
        tmp_path, monkeypatch, capsys):
    from ambitgraph import console as con_mod
    monkeypatch.setattr(con_mod, "serve", lambda *a, **k: 0)
    from ambitgraph.cli import main
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    rc = main(["console", "serve", "--runs", str(empty_dir)])
    assert rc == 0
    out = capsys.readouterr().out
    assert str(empty_dir.resolve()) in out
    assert "no scan runs found yet" in out.lower()


# Path matching via urlsplit -- query strings must not 404

def test_root_with_query_string_still_200(running_server):
    _, _, port = running_server
    resp = urllib.request.urlopen(_url(port, "/?x=1"), timeout=5)
    assert resp.status == 200


def test_healthz_with_query_string_still_200(running_server):
    _, _, port = running_server
    resp = urllib.request.urlopen(_url(port, "/healthz?probe=1"), timeout=5)
    assert resp.status == 200
    payload = json.loads(resp.read().decode("utf-8"))
    assert payload["ok"] is True


# HEAD support

def test_head_request_on_root_returns_200_headers_no_body(running_server):
    _, _, port = running_server
    req = urllib.request.Request(_url(port, "/"), method="HEAD")
    resp = urllib.request.urlopen(req, timeout=5)
    assert resp.status == 200
    assert resp.headers.get("Content-Type") == "text/html; charset=utf-8"
    content_length = int(resp.headers.get("Content-Length", "0"))
    assert content_length > 0
    assert resp.read() == b""


# Port range validation + serve() bind-failure handling

def test_port_out_of_range_rejected_by_argparse():
    ap = build_parser()
    with pytest.raises(SystemExit):
        ap.parse_args(["console", "serve", "--runs", "X", "--port", "99999"])


def test_serve_bind_failure_returns_error_without_blocking(
        mini_repo, no_git, tmp_path, units_fixture, capsys):
    from ambitgraph import console
    runs_dir = _make_runs_dir(mini_repo, tmp_path, units_fixture)
    blocker = console.build_server(str(runs_dir), port=0)
    taken_port = blocker.server_address[1]
    try:
        rc = console.serve(str(runs_dir), port=taken_port)
        assert rc != 0
        out = capsys.readouterr().out
        assert str(taken_port) in out
    finally:
        blocker.server_close()


# Caching precision + writes-nothing extended to cwd/repo_root

def test_two_consecutive_gets_trigger_exactly_one_build_then_a_real_write_triggers_another(
        mini_repo, no_git, tmp_path, units_fixture, monkeypatch):
    import ambitgraph.cli as cli_mod
    from ambitgraph import console
    runs_dir = _make_runs_dir(mini_repo, tmp_path, units_fixture)
    calls = []
    orig = cli_mod.build_cockpit_html

    def counting(*a, **k):
        calls.append(1)
        return orig(*a, **k)
    monkeypatch.setattr(cli_mod, "build_cockpit_html", counting)

    httpd = console.build_server(str(runs_dir), port=0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    port = httpd.server_address[1]
    try:
        urllib.request.urlopen(_url(port, "/"), timeout=5).read()
        urllib.request.urlopen(_url(port, "/"), timeout=5).read()
        assert len(calls) == 1

        draft_p = runs_dir / "run-ok" / "map" / "draft_map.json"
        draft_p.write_text(
            draft_p.read_text(encoding="utf-8") + " ", encoding="utf-8")
        urllib.request.urlopen(_url(port, "/"), timeout=5).read()
        assert len(calls) == 2
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


def test_writes_nothing_to_cwd_or_repo_root(
        mini_repo, no_git, tmp_path, units_fixture, monkeypatch):
    from ambitgraph import console
    runs_dir = _make_runs_dir(mini_repo, tmp_path, units_fixture)
    repo_root_dir = tmp_path / "canon"
    repo_root_dir.mkdir()
    (repo_root_dir / "AGENTS.md").write_text("canon\n", encoding="utf-8")
    fake_cwd = tmp_path / "cwd"
    fake_cwd.mkdir()
    monkeypatch.chdir(fake_cwd)

    def snap(d):
        return sorted(p.relative_to(d).as_posix()
                      for p in d.rglob("*") if p.is_file())

    before_cwd = snap(fake_cwd)
    before_root = snap(repo_root_dir)

    httpd = console.build_server(str(runs_dir), port=0,
                                 repo_root=str(repo_root_dir))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    port = httpd.server_address[1]
    try:
        for _ in range(3):
            urllib.request.urlopen(_url(port, "/"), timeout=5).read()
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)

    assert snap(fake_cwd) == before_cwd
    assert snap(repo_root_dir) == before_root
