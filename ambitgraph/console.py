"""`ambit console serve` — a local, read-only HTTP mirror of the Cockpit.

Same trust
story as the static `ambit cockpit` build (RULE ZERO: the shell reads scan
artifacts on disk and changes nothing), now servable over plain HTTP for a
browser tab that stays open while you work, instead of a file you have to
rebuild and reopen by hand.

Binding design choices (deliberate, not accidents):
  - stdlib only: http.server.ThreadingHTTPServer, hardened against a silent
    Windows double-bind (see _ExclusiveThreadingHTTPServer below).
  - bound to 127.0.0.1, hard-coded. There is no --host flag and never will
    be one on this server — the whole trust pitch is "serves your own
    machine," and a --host flag is the footgun that quietly turns that
    claim false. The Host HEADER is checked too (_ALLOWED_HOSTS): binding
    to 127.0.0.1 alone does not stop DNS rebinding, where a page served
    from a real hostname that later resolves to 127.0.0.1 asks the browser
    to fetch this server under that foreign hostname — the browser still
    connects to 127.0.0.1, but the Host header carries the attacker's
    name. A request whose Host header names anything else is refused
    before anything is read or rendered.
  - GET / rebuilds the cockpit HTML IN MEMORY only when the inputs have
    actually changed (a fingerprint over every file under --runs PLUS the
    Library canon files read from --repo-root); otherwise it serves the
    cached build. A lock guards the rebuild so concurrent requests never
    race each other into building twice, and one load of the runs
    directory produces the html, the healthz counts and the print counts
    together — never re-read separately, so they can never disagree about
    what was actually served.
  - WRITES NOTHING: never cockpit.html, never anything else under the runs
    directory or the repo root or the process's own cwd, ever. There is no
    code path in this module that opens a file under any of those for
    writing.
  - A request that raises while being served (a corrupt cache, a bad
    monkeypatch, an unexpected bug) gets a plain-words 500, not a torn
    connection — and the server keeps serving the next request.

Mirrors the wiring pattern of ambitgraph/gate_server.py: build_server()
constructs (but does not start) the server object, so tests can start and
stop it themselves in a background thread; serve() is the CLI-facing
convenience that builds it, prints the startup banner, and blocks.

Imports `.cli` (build_cockpit_html, load_cockpit_runs, cockpit_input_paths,
EXIT_ERROR) lazily, inside functions, matching how ambitgraph/cli.py itself
imports optional/heavier modules lazily inside command bodies (_cmd_gate ->
gate_server) — this keeps module import order irrelevant and avoids any
chance of a circular import between cli.py and this module.
"""
from __future__ import annotations

import http.server
import json
import socket
import sys
import threading
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_PORT = 8787

# Host header allowlist (bare hostname only -- the port is deliberately NOT
# checked: a reverse proxy or a port=0 OS-assigned port makes any specific
# port brittle to pin here, and the port carries no rebinding risk on its
# own).
_ALLOWED_HOSTS = frozenset({"127.0.0.1", "localhost", "[::1]", "::1"})


def _hostname_from_host_header(host_header: str) -> str:
    """Return the bare hostname from a Host header, with the port stripped.
    Logic: IPv6 bracket notation is kept intact ('[::1]:8787' -> '[::1]'); everything
    else splits on the LAST colon ('127.0.0.1:8787' -> '127.0.0.1', 'evil.example' ->
    unchanged).

    @param host_header: the raw Host header value (str)
    @return: the bracketed part of an IPv6 form, else the text before the last colon (str)
    """
    host_header = host_header.strip()
    if host_header.startswith("["):
        end = host_header.find("]")
        return host_header[:end + 1] if end != -1 else host_header  # to the bracket, else unchanged
    if ":" in host_header:
        return host_header.rsplit(":", 1)[0]  # the part before the last colon
    return host_header


def _fingerprint(runs_dir: Path, extra_paths=()) -> frozenset:
    """Return a snapshot of every input build_cockpit_html actually reads, as
    (identity, size, mtime_ns) tuples.
    Logic: walks runs_dir, plus each extra path (a file stat'd directly, or a directory
    walked the same recursive way runs_dir is, so an added/removed/edited file inside a
    docs root invalidates the cache too); a file that vanishes mid-walk is skipped
    rather than crashing the fingerprint, since its absence already changes the set.

    @param runs_dir: the runs directory to walk (Path)
    @param extra_paths: further files or directories to include -- the Library canon
                        files at --repo-root, and an explicitly-pathed portal.json's
                        own declared docs_roots directories (iterable of Path)
    @return: one (identity, size, mtime_ns) tuple per file found; two fingerprints
             compare equal exactly when nothing a reader could see has changed, which
             is the staleness test driving the in-memory rebuild (frozenset)
    """
    out = set()
    if runs_dir.is_dir():
        for p in runs_dir.rglob("*"):
            try:
                if p.is_file():
                    st = p.stat()
                    out.add((p.relative_to(runs_dir).as_posix(),  # this file's path, size and mtime
                             st.st_size, st.st_mtime_ns))
            except OSError:
                continue
    for p in extra_paths:
        try:
            if p.is_dir():
                for f in p.rglob("*"):
                    try:
                        if f.is_file():
                            st = f.stat()
                            out.add((str(f), st.st_size, st.st_mtime_ns))
                    except OSError:
                        continue
            elif p.is_file():
                st = p.stat()
                out.add((str(p), st.st_size, st.st_mtime_ns))
        except OSError:
            continue
    return frozenset(out)


def _now_iso() -> str:
    """Return the current UTC time as an ISO-8601 second-precision "Z" timestamp.

    @return: the timestamp, shaped YYYY-MM-DDTHH:MM:SSZ (str)
    """
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")  # current UTC time as ISO-8601 text


class _Cache:
    """The one cached cockpit build behind a lock, rebuilt only when the input
    fingerprint changes since the last build.
    Logic: one instance per server, held by the request handler class, so concurrent
    requests from multiple threads (ThreadingHTTPServer) share one cache and one lock
    rather than each rebuilding independently.
    """

    def __init__(self, runs_dir: Path, repo_root, demo: bool, depth: str,
                portal_path=None):
        """Hold the build inputs; nothing is built until the first get().

        @param runs_dir: the runs directory the cockpit is built from (Path)
        @param repo_root: the repository root the Library canon files are read from, or None (Path or None)
        @param demo: whether to build the demo cockpit (bool)
        @param depth: the cockpit build's own depth setting (str)
        @param portal_path: an explicit portal.json path, or None (str or Path or None)
        """
        self.runs_dir = runs_dir
        self.repo_root = repo_root
        self.demo = demo
        self.depth = depth
        self.portal_path = portal_path
        self._lock = threading.Lock()
        self._fingerprint = None
        self.html = None
        self.generated_at = None
        self.runs = 0
        self.damaged = 0

    def get(self):
        """Return (html, generated_at, runs, damaged) for the current on-disk state,
        rebuilding first if the fingerprint moved.
        Logic: exactly one call into build_cockpit_html per rebuild, so runs/damaged
        always come from the same load that produced the served html.

        @return: the cockpit HTML, when it was generated, the run count and the
                 damaged-run count (tuple of str, str, int and int)
        """
        from . import cli as _cli
        extra = _cli.cockpit_input_paths(self.runs_dir, self.repo_root,
                                         self.portal_path)
        fp = _fingerprint(self.runs_dir, extra)
        with self._lock:
            if fp != self._fingerprint or self.html is None:
                html, runs, _events = _cli.build_cockpit_html(  # this rebuild's three outputs
                    self.runs_dir, repo_root=self.repo_root,
                    demo=self.demo, depth=self.depth,
                    portal_path=self.portal_path)
                self.html = html
                self.runs = len(runs)
                self.damaged = len([r for r in runs if r.get("error")])  # runs that reported an error
                self.generated_at = _now_iso()
                self._fingerprint = fp
            return self.html, self.generated_at, self.runs, self.damaged


def _make_handler(cache: _Cache):
    """Build a BaseHTTPRequestHandler subclass closed over one cache instance.
    Logic: a fresh class per server, so two servers in the same process (as tests
    that start several) never share state through a class attribute.

    @param cache: the cache this handler's requests read through (_Cache)
    @return: the Handler class, not yet bound to any server (type)
    """

    class Handler(http.server.BaseHTTPRequestHandler):
        """Serves the cockpit page and its health check, over loopback only."""

        server_version = "AmbitConsole/1"

        def log_message(self, fmt, *args):
            """Suppress the base class's own per-request access log.

            @param fmt: the base class's log format string, unused (str)
            @param args: the base class's log format arguments, unused (tuple)
            """
            pass          # the startup print already said what matters;
                          # a request log here would be disk-facing noise
                          # for a tool whose whole pitch is "changes nothing"

        def _write(self, status: int, content_type: str, body: bytes,
                  extra_headers: dict | None = None,
                  send_body: bool = True) -> None:
            """Write one complete HTTP response.

            @param status: the HTTP status code (int)
            @param content_type: the Content-Type header's value (str)
            @param body: the response body (bytes)
            @param extra_headers: further headers to send, beyond Content-Type,
                                  Cache-Control and Content-Length (dict or None)
            @param send_body: False writes the headers only, for a HEAD request (bool)
            """
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            for k, v in (extra_headers or {}).items():  # k, v: one extra header name and value
                self.send_header(k, v)
            self.end_headers()
            if send_body:
                self.wfile.write(body)

        def _check_host(self) -> bool:
            """Refuse (403) a request whose Host header names anything but this
            loopback console -- the DNS-rebinding defense.
            Logic: an ABSENT Host header is let through, since a header that is simply
            missing (some raw HTTP/1.0 clients never send one) carries no
            attacker-chosen hostname, so there is nothing to rebind.

            @return: True when the request may proceed; False when it was refused
                     (a 403 is already written in that case) (bool)
            """
            raw = self.headers.get("Host", "")
            if not raw:
                return True
            hostname = _hostname_from_host_header(raw)
            if hostname.lower() in _ALLOWED_HOSTS:
                return True
            body = (f"this console answers only to requests addressed to this "
                    f"machine -- the request asked for {hostname}").encode("utf-8")
            self._write(403, "text/plain; charset=utf-8", body)
            return False

        def _handle(self, send_body: bool):
            """Route one request to / or /healthz, or answer 404/500.

            @param send_body: False writes headers only, for a HEAD request (bool)
            """
            if not self._check_host():
                return
            path = urllib.parse.urlsplit(self.path).path
            try:
                if path == "/":
                    html, generated_at, _runs, _damaged = cache.get()  # generated_at: when this build ran
                    self._write(200, "text/html; charset=utf-8",
                               html.encode("utf-8"),
                               {"X-Ambit-Generated-At": generated_at},
                               send_body=send_body)
                elif path == "/healthz":
                    _html, generated_at, runs, damaged = cache.get()  # this build's run counts
                    payload = json.dumps({  # the /healthz JSON body
                        "ok": True, "generated_at": generated_at,
                        "runs": runs, "damaged": damaged}).encode("utf-8")
                    self._write(200, "application/json; charset=utf-8",
                               payload, send_body=send_body)
                else:
                    self.send_error(404, "Not Found")
            except Exception as e:
                # a rebuild that throws mid-request must never leave the
                # browser with a torn connection, and must never take the
                # server down with it -- ThreadingHTTPServer already
                # isolates this to one request's thread, but the CLIENT
                # still deserves a real response naming what failed.
                body = (f"the console hit an error building this page: "
                        f"{type(e).__name__}: {e}").encode("utf-8")
                self._write(500, "text/plain; charset=utf-8", body,
                           send_body=send_body)

        def do_GET(self):
            self._handle(send_body=True)

        def do_HEAD(self):
            self._handle(send_body=False)

        def _not_allowed(self):
            """Answer any non-GET/HEAD method with 405, after the same Host check."""
            if not self._check_host():
                return
            self._write(405, "text/plain; charset=utf-8",
                       b"Method Not Allowed", {"Allow": "GET, HEAD"})

        # every non-GET/HEAD method shares this one 405 response
        do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = _not_allowed

    return Handler


class _ExclusiveThreadingHTTPServer(http.server.ThreadingHTTPServer):
    """A ThreadingHTTPServer that refuses to share its port with a second process.
    Logic: turns off allow_reuse_address (ThreadingHTTPServer's inherited SO_REUSEADDR,
    far more permissive on Windows than on POSIX -- it can let a second process bind
    the same port while the first is still listening, so only one of the two ever gets
    the traffic and the operator has no way to tell which) and sets the Windows-only
    SO_EXCLUSIVEADDRUSE, closing the rest of the gap plain non-reuse leaves there.
    """
    allow_reuse_address = False

    def server_bind(self):
        if sys.platform == "win32":
            self.socket.setsockopt(socket.SOL_SOCKET,
                                   socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()  # runs ThreadingHTTPServer's own bind after the option above is set


def build_server(runs_dir, port: int = DEFAULT_PORT, repo_root=None,
                 depth: str = "auto", demo: bool = False,
                 portal_path=None) -> http.server.ThreadingHTTPServer:
    """Build (but do not start) the console's HTTP server, bound to 127.0.0.1 only.
    Logic: builds the one _Cache instance and its handler class, then constructs the
    exclusive-bind server around them -- the seam tests use to start and stop serving
    in a background thread with full control, mirroring gate_server.build_server().

    @param runs_dir: the runs directory the cache reads (str or Path)
    @param port: the port to bind; 0 lets the OS assign a free one, read back from the
                returned server's `.server_address` (int)
    @param repo_root: the repository root the Library canon files are read from, or
                      None (str or Path or None)
    @param depth: the cockpit build's own depth setting (str)
    @param demo: whether to build the demo cockpit (bool)
    @param portal_path: an explicit portal.json path, or None (str or Path or None)
    @return: the server, not yet started (http.server.ThreadingHTTPServer)
    @raises OSError: when the port is already bound elsewhere; serve() catches this
                     for a plain-words failure instead
    """
    cache = _Cache(Path(runs_dir),
                   Path(repo_root) if repo_root else None, demo, depth,
                   portal_path=portal_path)
    handler_cls = _make_handler(cache)
    return _ExclusiveThreadingHTTPServer(("127.0.0.1", port), handler_cls)


def serve(runs_dir, port: int = DEFAULT_PORT, repo_root=None,
         depth: str = "auto", demo: bool = False,
         portal_path=None) -> int:
    """The CLI-facing entry point: build the server, print the startup banner, and
    block until Ctrl+C.
    Logic: catches build_server's own OSError (the port already in use) and turns it
    into a plain-words line plus a non-zero return, never a raw traceback -- mirroring
    _cmd_gate's own shape for its domain error.

    @param runs_dir: the runs directory the cache reads (str or Path)
    @param port: the port to bind; 0 lets the OS assign a free one (int)
    @param repo_root: the repository root the Library canon files are read from, or
                      None (str or Path or None)
    @param depth: the cockpit build's own depth setting (str)
    @param demo: whether to build the demo cockpit (bool)
    @param portal_path: an explicit portal.json path, or None (str or Path or None)
    @return: 0 on a normal Ctrl+C exit, or the engine's EXIT_ERROR if the port could
             not be bound (int)
    """
    try:
        httpd = build_server(runs_dir, port=port, repo_root=repo_root,
                             depth=depth, demo=demo, portal_path=portal_path)
    except OSError as e:
        from . import cli as _cli
        bound = port if port else "0 (OS-assigned)"
        print(f"error: could not bind 127.0.0.1:{bound} ({e}) -- if the "
              f"port is already in use, another `ambit console serve` is "
              f"probably running: pick a different --port, or stop that "
              f"one first")
        return _cli.EXIT_ERROR

    bound_port = httpd.server_address[1]  # the port number from the bound socket address
    print(f"ambit console: serving http://127.0.0.1:{bound_port}/ "
          f"(Ctrl+C to stop)")
    print("  bound to 127.0.0.1 only, never a network address — and it "
          "writes nothing: no cockpit.html, nothing under --runs")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0
