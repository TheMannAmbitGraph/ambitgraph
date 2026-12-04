"""ambit_map/serve.py tests -- "/" itself, and only "/": every request to
the root calls state.ensure_fresh() before answering, the same as every
other page route, and refuses with an honest 503 (naming why) instead of
ever serving the last successfully-drawn screen as though it were still
current once a rescan can no longer be trusted.

Carries its own harness for the same reason
tests/test_map_serve_daemon.py's own module docstring gives for carrying
one itself -- this file must not import test_map_serve.py /
test_map_serve_daemon.py / conftest -- so
`_Client`/`_Ctx`/`_boot`/`_shutdown`/`_add_unit`/`watched` below are a
copy, by value, of tests/test_map_serve_daemon.py's own harness of the
same names.

Every HTTP test hits a REAL server (ThreadingHTTPServer bound to an
ephemeral port on 127.0.0.1) built over a REAL engine scan of a COPY of
tests/fixtures/map_repo. Damage is reached the way production reaches it
-- a genuine repository edit plus a failing orch.run_scan -- never by
assigning model.DamagedRun to state.model directly, mirroring
tests/test_map_serve_daemon.py::test_the_root_survives_a_damaged_run_
without_crashing.
"""
import http.client
import shutil
import threading
import time

import pytest

from ambit_map import orchestrate as orch
from ambit_map import serve as srv
from ambit_map import model

import _samples  # tests/_samples.py

#: the map_repo family, its page samples under their page names
FIXTURE_REPO = _samples.family("map_repo")


# ===========================================================================
# harness -- a by-value copy of tests/test_map_serve_daemon.py's own
# _Client/_Ctx/_boot/_shutdown/_add_unit/watched
# ===========================================================================


class _Client:
    def __init__(self, port):
        self.port = port

    def get(self, path, headers=None, method="GET"):
        # Opens one real HTTP/1.1 connection per call, reads the whole
        # response (status, headers, decoded body) and closes it -- the
        # same shape a browser's single request/response pair takes.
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
    # A real boot scan of a throwaway copy of the fixture repo, served by
    # a real background thread -- no freshness-watch thread is started
    # here (that is a separate, opt-in call), so "/" picking up a later
    # edit can only be its OWN ensure_fresh() call, never the watch's.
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
    try:
        ctx.httpd.shutdown()
    except Exception:
        pass
    try:
        ctx.httpd.server_close()
    except Exception:
        pass
    ctx.thread.join(timeout=5)


@pytest.fixture
def watched(tmp_path):
    ctx = _boot(tmp_path)
    try:
        yield ctx
    finally:
        _shutdown(ctx)


def _add_unit(repo, marker):
    """Adds app/{marker}.py and wires app/main.py to import it -- gives a
    rescan a genuine new edge to show, never just a byte changed, and
    changes the repository's fingerprint so ensure_fresh's own HIT
    shortcut cannot skip the scan a test is trying to provoke."""
    (repo / "app" / "{0}.py".format(marker)).write_text(
        '"""New unit added after boot."""\n\n\ndef {0}_helper():\n    return 2\n'.format(marker),
        encoding="utf-8", newline="\n")
    (repo / "app" / "main.py").write_text(
        '"""Entry point: one import that resolves, one that never will."""\n'
        "import app.helpers\n"
        "import app.{0}\n"
        "import requests\n\n\n"
        "def run_report(rows):\n"
        '    """Fold the helper over rows."""\n'
        "    return [app.helpers.shout(r) for r in rows] + [app.{0}.{0}_helper()]\n".format(marker),
        encoding="utf-8", newline="\n")


def _break_scanning(monkeypatch, reason="boom"):
    """Makes every future orch.run_scan attempt fail with `reason`,
    the same stub tests/test_map_serve_daemon.py's own damage tests use."""
    def failing(plan, *a, **kw):
        raise orch.ScanFailed(reason, returncode=1, tail=reason)
    monkeypatch.setattr(orch, "run_scan", failing)


# ===========================================================================
# pins
# ===========================================================================


def test_the_root_answers_an_honest_503_naming_the_failure_after_two_failed_rescans_never_the_last_good_screen(
        watched, monkeypatch):
    """A healthy GET / first caches the last-good screen (served_screen's
    own by-run-dir cache). Two failed rescans (one ensure_fresh call, one
    immediate retry inside it -- MapState.ensure_fresh's own contract)
    then turn state.model into a REAL model.DamagedRun, reached by a
    genuine edit plus a failing orch.run_scan, never by assigning
    DamagedRun directly. The next GET / must refuse with 503, plain text,
    naming the scan's own reason -- and must NOT be the cached HTML from
    the healthy request, which would be exactly the defect this pins:
    an older tree presented as current."""
    status0, _, good_body = watched.client.get("/")
    assert status0 == 200
    assert good_body

    _break_scanning(monkeypatch, reason="boom")
    _add_unit(watched.repo, "p1dmg")

    status, hdrs, body = watched.client.get("/")
    assert status == 503, "a damaged run must never be answered as 200"
    assert hdrs.get("Content-Type") == "text/plain; charset=utf-8"
    assert isinstance(watched.state.model, model.DamagedRun)
    assert "boom" in body, "the refusal must name the scan's own reason, verbatim"
    assert "Reload this page once the repository can be scanned again" in body, (
        "the refusal must tell the reader a reload is what brings the map back, "
        "never a promise that the next scan does it on its own")
    assert "<html" not in body.lower(), "the refusal must not be the cached HTML screen"
    assert good_body not in body, "the last good screen must never be served as current"


def _shows_marker(body, marker):
    """True when `body` names the unit `_add_unit(repo, marker)` planted --
    either the file's own path or the helper function's own name, either
    of which only appears in a page actually drawn from a run that read
    the edit."""
    return (("app/%s.py" % marker) in body or ("app.%s" % marker) in body
            or ("%s_helper" % marker) in body)


def test_the_root_serves_a_changed_tree_on_the_next_request_without_waiting_for_the_watch(watched):
    """No freshness-watch thread runs under this fixture (build_server
    never starts one; only the separate, opt-in _start_freshness_watch
    does) -- so if "/" reflects an edit at all here, it is only because
    "/" calls state.ensure_fresh() itself. A page is loaded and
    cached BEFORE the edit (served_screen's own by-run-dir cache), the
    repo is edited, then a second GET / must both prove a REAL rescan
    happened (state.scans grew, state.run_dir rotated, served_screen's
    own freshness test state.screen_cache[0] == state.run_dir holds) AND
    show the edit in its body -- a served_screen that kept the FIRST
    page and only relabelled it (never redrawing) would still pass every
    counter/run_dir assertion here while serving stale content; checking
    the body is what that mutant cannot pass."""
    watched.client.get("/")  # caches the pre-edit page (served_screen's own cache)
    old_run_dir = watched.state.run_dir
    old_scans = watched.state.scans
    _add_unit(watched.repo, "p2fresh")

    status, _, body = watched.client.get("/")
    assert status == 200
    assert body
    assert watched.state.scans == old_scans + 1, "the root did not rescan the changed tree"
    assert watched.state.run_dir != old_run_dir, "the served run never rotated to the new scan"
    assert watched.state.screen_cache[0] == watched.state.run_dir, (
        "the served page was not drawn from the new run directory")
    assert _shows_marker(body, "p2fresh"), (
        "the served page did not show the edit -- a relabel-without-redraw "
        "would pass every assertion above while still serving the stale page")


def test_a_rescan_that_lands_while_the_page_is_drawn_never_labels_the_old_page_as_current(
        watched, monkeypatch):
    """orch.build_screen is wrapped so that, the instant it finishes
    drawing the FIRST screen (built from the run directory current at
    that moment), a second thread runs state.ensure_fresh() to
    completion -- standing in for the freshness watch or a concurrent
    request landing mid-draw -- rotating state.run_dir to a NEW run
    before served_screen's own caller (still inside the wrapped
    build_screen call) resumes. served_screen reads state.run_dir into
    one local up front and uses that same local for the cache check,
    the page path, and the final store, so drawing the page never
    re-reads state.run_dir afterward; a served_screen that DID re-read
    it after drawing would store the just-drawn OLD-tree page under the
    NEW run dir's label, so every later GET / would find
    state.screen_cache[0] == state.run_dir (both the NEW run) and serve
    that stale page as a cache HIT forever. Two requests after the race
    must show the unit the race added -- the request racing WITH the
    draw is not checked (its own answer is legitimately drawn from
    whichever tree was current when it started). Fails as either later
    request missing the unit the race added, which would mean the
    pre-race page was mislabelled and cached as current."""
    real_build = orch.build_screen
    fired = {"n": 0}

    def racing_build(run_dir, page, **kw):
        text = real_build(run_dir, page, **kw)
        if fired["n"] == 0:
            fired["n"] = 1
            _add_unit(watched.repo, "racemark")
            t = threading.Thread(target=watched.state.ensure_fresh)
            t.start()
            t.join()
        return text

    monkeypatch.setattr(orch, "build_screen", racing_build)

    status0, _, _ = watched.client.get("/")  # triggers the race mid-draw
    assert status0 == 200

    status1, _, body1 = watched.client.get("/")
    status2, _, body2 = watched.client.get("/")
    assert status1 == 200 and status2 == 200
    assert _shows_marker(body1, "racemark"), (
        "a request after the race must show the unit added during it, "
        "never the pre-race page mislabelled as the new run")
    assert _shows_marker(body2, "racemark")


@pytest.mark.timing
def test_a_repaired_tree_brings_the_root_back_to_200_after_one_real_rescan(watched, monkeypatch):
    """Mirrors tests/test_map_serve_daemon.py::test_a_repaired_tree_
    clears_the_damaged_state_with_no_residue, but through "/" itself:
    two failed rescans first put "/" into its 503 refusal, then restoring
    the real orch.run_scan and waiting out the debounce window lets one
    more real rescan clear the damage -- "/" must answer 200 again with a
    genuine screen, not the refusal text."""
    _break_scanning(monkeypatch, reason="boom")
    _add_unit(watched.repo, "p3dmg")
    status1, _, body1 = watched.client.get("/")
    assert status1 == 503
    assert isinstance(watched.state.model, model.DamagedRun)

    monkeypatch.undo()  # restore the REAL orch.run_scan
    time.sleep(srv.DEBOUNCE_SECONDS + 0.2)  # past the window -- no wait needed
    status2, _, body2 = watched.client.get("/")
    assert status2 == 200, "a repaired tree must bring the root back to a real page"
    assert not isinstance(watched.state.model, model.DamagedRun)
    assert "boom" not in body2


def test_head_on_the_root_follows_the_same_freshness_and_damage_rule(watched, monkeypatch):
    """HEAD / runs the identical _handle(send_body=False) path GET /
    does. While healthy it answers 200 with a real Content-Length and no
    body bytes; once the tree can no longer be rescanned it must answer
    503 the same way GET / does -- never silently staying 200 just
    because no body is read back on a HEAD request."""
    status0, hdrs0, body0 = watched.client.get("/", method="HEAD")
    assert status0 == 200
    assert body0 == ""
    assert int(hdrs0["Content-Length"]) > 0

    _break_scanning(monkeypatch, reason="boom")
    _add_unit(watched.repo, "p4dmg")

    status1, hdrs1, body1 = watched.client.get("/", method="HEAD")
    assert status1 == 503, "HEAD / must follow the same damage rule as GET /"
    assert body1 == ""
    assert hdrs1.get("Content-Type") == "text/plain; charset=utf-8"
    assert int(hdrs1["Content-Length"]) > 0


def test_ping_and_plain_health_still_never_rescan_while_the_root_does(watched, monkeypatch):
    """Counts real orch.run_scan calls rather than faking a failure.
    The tree is edited FIRST, so a route that called ensure_fresh would
    find a changed fingerprint and scan: /ping and plain /health must
    still trigger no scan, however many times either is hit, and the
    first "/" afterwards must trigger exactly one."""
    real_run_scan = orch.run_scan
    calls = {"n": 0}

    def counting(plan, *a, **kw):
        calls["n"] += 1
        return real_run_scan(plan, *a, **kw)

    monkeypatch.setattr(orch, "run_scan", counting)
    _add_unit(watched.repo, "p5fresh")

    for _ in range(3):
        status, _, _ = watched.client.get("/ping")
        assert status == 204
    for _ in range(3):
        status, _, _ = watched.client.get("/health")
        assert status == 200
    assert calls["n"] == 0, "a heartbeat or a plain status probe triggered a rescan"

    status, _, _ = watched.client.get("/")
    assert status == 200
    assert calls["n"] == 1, "the root did not rescan a genuinely changed tree"
