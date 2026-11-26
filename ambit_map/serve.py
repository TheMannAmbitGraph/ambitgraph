"""ambit_map/serve.py -- the loopback HTTP server: watches the scanned repo,
re-runs the engine when it changes, and serves the rendered map.

ambit_map/serve.py NEVER imports ambitgraph/console.py. Every hardening item
below is copied BY VALUE from ambitgraph/console.py, each with a comment
naming its source: this package imports nothing from ambitgraph, so
the idiom is duplicated rather than shared.

NOT COPIED from console.py, and why:
 - console.py's `_Cache` + its lazy `from . import cli as _cli` import of
   build_cockpit_html/cockpit_input_paths/EXIT_ERROR: console fingerprints
   its OWN artifacts and rebuilds HTML in memory; ambit_map fingerprints the
   SOURCE REPO and RE-RUNS THE ENGINE as a subprocess. Different mechanism,
   and importing ambitgraph's `.cli` here is engine code -- forbidden by the
   wall (tests/test_import_boundaries.py).
 - console.py's /healthz JSON payload (runs/damaged counts): the map has no
   runs/damaged concept. /healthz here is a plain-text 200, answered BEFORE
   any rescan is attempted -- a liveness probe must never trigger the engine.
 - console.py's `X-Ambit-Generated-At` header: operator plumbing; the
   staleness line rendered on the page itself is the product surface here.
 - console.py's `self.send_error(404, "Not Found")`: the map answers an
   unknown path with its own honest RENDERED page, never the stdlib error
   page.
 - console.py's `--host` prohibition is copied as PROSE below (there is no
   --host flag on this server and never will be) but there is no code to
   copy -- build_server's host is hard-coded, never a parameter.

Imports: stdlib only (`dataclasses, hashlib, hmac, http.server, json, os,
secrets, shutil, signal, socket, sys, threading, time, urllib.parse`,
`datetime`, `pathlib`) plus `from . import registry as reg, load,
orchestrate as orch, model as model_mod`. NEVER `ambitgraph`, NEVER
console.py.

Detached-server hardening -- each item below closes a specific failure mode:
CTRL_BREAK_EVENT cannot reach a DETACHED child on Windows (no console to
share) -- the stop path is HTTP (POST /stop, a per-boot random token),
never a signal alone. A bind failure on a port nobody explicitly asked for
falls back once to an OS-assigned port rather than fighting for it. The
freshness watch records which fingerprint it already knows is broken and
skips re-attempting THAT one (a direct request still retries); a failed
scan attempt's own half-written run dir is removed, never left to
accumulate. Every route answers a damaged run honestly.

The detached server's own lifecycle surface (a single-command run): this file
carries write_serve_file/remove_serve_file (the file a re-attach probe reads,
written only after a bind succeeds), two loopback-only routes
(/health, /ping -- both dispatched BEFORE the freshness check, the same as
"/" -- a liveness/status probe or a page beacon must never itself trigger
a rescan; /health?fresh=1 is the ONE exception, run only by the launcher's
own re-attach/first-start probe, never by a beacon), an idle-minutes
watchdog daemon thread (it always runs, and shuts the server down only
when idle_minutes > 0; this file's own default is 0, never), and a stop-signal handler (SIGTERM) that shuts the
server down through the SAME serve_forever() cleanup Ctrl+C uses.
None of this has a console.py precedent to copy by value -- console.py has
no detached mode. The launcher that spawns/probes/re-attaches this server
from a short-lived parent process is NOT this file; it is built against
this file's own contract, elsewhere.

FRESH BY CONSTRUCTION: a served response is
built from a scan of the tree as it is when the request is answered, or it
is an honest DamagedRun error naming why -- never an older tree presented
as current. MapState.ensure_fresh WAITS out the remainder of the
debounce window under its own lock rather than serving the old model, and
a rescan that fails twice in a row (one immediate retry) becomes a
DamagedRun rather than keeping the last good page alive with no further
attempt; a background "freshness watch" thread (_start_freshness_watch)
calls ensure_fresh on its own timer so a save is usually already scanned
before the next page load asks. stale_reason/pending_rebuild/prune_note
stay on MapState for render() to read, but are never given a truthy value,
so no served page carries a staleness or prune banner.
"""
import hashlib
import hmac
import http.server
import json
import os
import secrets
import shutil
import signal
import socket
import sys
import threading
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

from . import registry as reg
from . import load
from . import orchestrate as orch
from . import model as model_mod

# ---------------------------------------------------------------------------
# constants
# ---------------------------------------------------------------------------

DEFAULT_PORT = orch.DEFAULT_PORT  # 8787
DEBOUNCE_SECONDS = 2.0  # minimum wall seconds between rescans
MAX_PARAM_CHARS = 2000  # per decoded value -> 400
MAX_QUERY_CHARS = 8000  # raw query string -> 400 (bounds parse cost)
SERVER_VERSION = "AmbitGraph/1"
# copied by value from ambitgraph/console.py's _ALLOWED_HOSTS -- ambit_map imports no
# ambitgraph code, so the set is duplicated rather than shared
_ALLOWED_HOSTS = frozenset({"127.0.0.1", "localhost", "[::1]", "::1"})
_ROUTES = ("/", "/library", "/graph", "/overview", "/search", "/unit", "/table",
           "/paths", "/table-closure", "/health", "/ping", "/stop")
# The map is one page, and these addresses of the separate pages are not
# answered: a reader who kept a link is told plainly that it is not
# here, rather than handed a page the product does not stand behind.
#
# The refusal lives at the door, not in the parser. Reading an address and
# deciding to answer it are two jobs -- `route` still understands every one
# of these addresses, which is what lets the export, which walks those
# addresses itself, go on being tested while the server declines to serve
# them.
_RETIRED_ROUTES = ("/library", "/graph", "/overview", "/search", "/unit",
                   "/table", "/paths", "/table-closure")
# Named here, beside the route it gates, rather than as a literal
# buried in _handle_stop -- daemon.py (the launcher, a different module
# entirely) POSTs /stop and needs the EXACT SAME header name; importing
# `srv.STOP_TOKEN_HEADER` there means the two sides can never spell it
# differently.
STOP_TOKEN_HEADER = "X-Stop-Token"

# The detached server's own lifecycle constants.
SERVE_FILENAME = "serve.json"
# The ONE wire-shape version number the detached server introduces, shared by
# serve.json AND /health's own body -- both are "the detached server's
# vital facts, as JSON, version 1", never two independently-numbered
# shapes that could drift out of step with each other.
DETACHED_WIRE_VERSION = 1


def engine_stamp(coverage) -> dict:
    """The served run's own engine identity, read verbatim off its
    symbols.json stamp -- never re-derived, never computed by this
    process itself (ambit_map may not import the engine that would let
    it). {"engine": <version string>, "engine_fingerprint": <64-hex or
    None>[, "engine_fingerprint_absent": True]} -- the absent key present
    only when true, mirroring the artifact's own convention, so a reader
    can tell a run recorded before this field existed (silently missing)
    from one that computed an honest null."""
    d = {"engine": coverage.symbols_engine,
         "engine_fingerprint": coverage.symbols_engine_fingerprint}
    if coverage.symbols_engine_fingerprint_absent:
        d["engine_fingerprint_absent"] = True
    return d
# 0 = never, and 0 IS the default here. The served page asks for /ping
# while it is open, so the timer measures nobody there rather than nobody
# clicking, and a map started by the command carries a real span.
# The watchdog thread always runs and ARMS (fires) whenever a caller
# passes idle_minutes > 0 (--idle-minutes N); it never arms on its
# own. `--stop` and re-attach (never a second server for the same repo) are
# this server's own lifetime mechanisms.
#
# This is the LIBRARY default, for a caller that threads nothing -- not the
# product's. A map started by the command carries its own span
# (daemon.PRODUCT_IDLE_MINUTES) and passes it explicitly on every path, so
# the two never have to agree and are deliberately not named alike.
DEFAULT_IDLE_MINUTES = 0
IDLE_WATCHDOG_INTERVAL_SECONDS = 30.0
_UNCAP_KEYS = ("board", "u", "tables", "q", "ambiguous", "bounds", "phantom", "routes",
               "supabase")


# ---------------------------------------------------------------------------
# clock -- the ONLY clock read in ambit_map
# ---------------------------------------------------------------------------

# copied by value from ambitgraph/console.py's _now_iso -- the format
# reg._parse_ts parses first.
def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------------
# fingerprint
# ---------------------------------------------------------------------------


def fingerprint(repo, exclude_dirs) -> frozenset:
    """(relpath-posix, size, st_mtime_ns) per file under `repo`, pruning any
    directory whose NAME is in exclude_dirs -- the SAME rule
    ambitgraph/inventory.py applies to the manifest ('any part in
    cfg.exclude_dirs'), and the set itself is read back from the scan's own
    <run>/scan.json (orchestrate.read_exclude_dirs), so the watch set and the
    read set cannot drift. Tuple shape copied by value from
    ambitgraph/console.py's _fingerprint; the walk is adapted (source repo, pruned).
    A file that vanishes mid-walk is skipped -- its absence is already one
    fewer tuple, itself a change worth rebuilding for."""
    repo = Path(repo)
    ex = set(exclude_dirs or ())
    out = set()
    if not repo.is_dir():
        return frozenset(out)
    for dirpath, dirnames, filenames in os.walk(repo):
        dirnames[:] = sorted(d for d in dirnames if d not in ex)
        for name in filenames:
            p = Path(dirpath) / name
            try:
                st = p.stat()
            except OSError:
                continue
            rel = p.relative_to(repo).as_posix()
            out.add((rel, st.st_size, st.st_mtime_ns))
    return frozenset(out)


def fingerprint_hex(fp) -> str:
    """A stable, JSON-safe stand-in for a fingerprint() result (a frozenset
    of (relpath, size, mtime_ns) tuples -- not itself serializable, and too
    large to serialize honestly even if it were). sha256 over the SORTED
    tuple reprs, so two fingerprints of the identical tree hash identically
    regardless of os.walk's own directory-entry order (which the OS does
    not guarantee), matching frozenset's own order-independent equality.

    Exported (not `_`-prefixed): the ONE algorithm both sides of the
    detached lifecycle need -- MapState.fingerprint (below) reports it for
    /health, and whoever writes the FIRST serve.json (at bind time, before
    a MapState's own .fingerprint has ever been read) needs the identical
    string for the SAME raw fp a boot ScanResult already carries as
    fp_before. One function, never two implementations the two call sites
    could quietly drift apart on."""
    h = hashlib.sha256()
    for item in sorted(fp):
        h.update(repr(item).encode("utf-8"))
    return h.hexdigest()


# the rendered width of orch.RUN_STAMP_FMT ("%Y%m%dT%H%M%SZ"), computed
# rather than hardcoded so a format change elsewhere is never silently
# out of step with the slice below.
_RUN_STAMP_LEN = len(datetime(2000, 1, 1, tzinfo=timezone.utc).strftime(orch.RUN_STAMP_FMT))


def run_started_stamp(run_dir) -> str:
    """The engine's own scan stamp, read off run_dir's OWN name -- NEVER
    the wall clock at write (a /health or serve.json 'started' field must
    say WHEN THE ENGINE RAN, not when this function happened to be
    called). orchestrate.new_run_dir names every run dir
    '<RUN_PREFIX><stamp>' or '<RUN_PREFIX><stamp>-<n>' on a same-second
    collision -- the fixed-width stamp is always the first
    _RUN_STAMP_LEN characters after the prefix, collision suffix or not.
    An unrecognised run_dir name (defensive only -- every real run_dir
    this program ever creates matches) is returned WHOLE rather than
    emptied, so a bug here is visibly wrong on inspection, never a blank
    field that reads as "no run happened"."""
    name = Path(run_dir).name
    prefix = orch.RUN_PREFIX
    if name.startswith(prefix):
        return name[len(prefix):len(prefix) + _RUN_STAMP_LEN]
    return name


# ---------------------------------------------------------------------------
# state + the rebuild flow
# ---------------------------------------------------------------------------


class MapState:
    """One per server (held by the closure of _make_handler, the shape of console.py's
    _make_handler -- never a class attribute, so two servers in one process share nothing)."""

    __slots__ = ("plan", "lock", "fp", "model", "run_dir", "exclude_dirs",
                 "prune_note", "stale_reason", "last_attempt", "scans", "dialects",
                 "envelope", "pending_rebuild",
                 "repo_root", "last_request", "_clock", "idle_minutes",
                 "_sleep", "watch_failures", "token", "failed_fp",
                 "mapllm_stranger_groups", "screen_cache", "engine")

    def __init__(self, plan, result, model, clock=time.monotonic,
                 idle_minutes=DEFAULT_IDLE_MINUTES, sleep=time.sleep, token=None):
        self.plan = plan
        # The stop-route's own shared secret. serve() mints ONE token
        # before the bind and threads it through build_server so the SAME
        # value the launcher is handed (via on_bound) is the value POST
        # /stop is checked against -- never two independently-generated
        # values that could disagree. A caller that does not care about
        # the stop route (most tests) gets one auto-minted here, so
        # a build_server() call that passes no token still works.
        self.token = token if token is not None else secrets.token_hex(16)
        self.lock = threading.Lock()  # one rebuild at a time, console's posture
        self.fp = result.fp_before  # taken BEFORE the boot scan read the tree
        self.model = model
        # The engine stamp of THIS model -- kept, like self.fp/self.run_dir
        # below, only on a GOOD scan (ensure_fresh's success branch), never
        # adopted from a DamagedRun, so a rescan that fails still reports
        # the last engine that actually served a page rather than nothing.
        self.engine = engine_stamp(model.coverage)
        # ONE clock for the whole idle mechanism -- every handler stamp
        # of last_request AND the watchdog's own elapsed-time check read
        # THIS callable, never time.monotonic directly in two places that
        # could then be given two different clocks in a test (the
        # tools/suite_lock.py rule this program already follows elsewhere:
        # inject the whole clock, or none of it). Defaults to the real
        # clock; a test constructs its own MapState (via build_server's
        # own clock= passthrough) to inject a fake one.
        self._clock = clock
        # ensure_fresh's OWN debounce wait (below) reads THIS, never
        # time.sleep directly -- the identical "one clock" reasoning
        # applies to the paired sleeper: a test that controls the clock
        # but not the sleep would watch a wait that never advances the
        # very clock it is timed against.
        self._sleep = sleep
        self.last_request = clock()  # the idle timer starts at boot, not
        # at the first request -- an opened-and-never-touched server is
        # still idle from the moment it came up.
        self.idle_minutes = idle_minutes
        self.watch_failures = 0  # THE WATCH: incremented only when
        # ensure_fresh() itself raises from inside the watch thread (it
        # is not supposed to -- a scan failure becomes a DamagedRun model,
        # never an exception -- but a daemon thread that dies silently on
        # the one bug that DOES escape is worse than one that is caught,
        # counted, and logged).
        self.failed_fp = None  # the fingerprint a rescan JUST
        # failed against, once two attempts in a row fail (None = no
        # known-broken fingerprint, or the last attempt succeeded) --
        # THE WATCH thread reads this to skip re-attempting a tree it
        # already knows cannot scan, without ever stopping a DIRECT
        # request from retrying (ensure_fresh itself never reads this
        # field).
        # The absolute repo root, computed ONCE here --
        # serve.py already touches disk; the renderers never do. Used only
        # as the join base inside reg.href_editor's vscode:// hrefs.
        self.repo_root = str(Path(plan.repo).resolve()).replace("\\", "/")
        self.run_dir = result.run_dir
        # The page this server hands out, paired with the run it was drawn
        # from. Drawing it costs a child process, so it is kept until the
        # scan it describes is replaced -- and it is compared against the
        # run it came from rather than a flag, so a rescan that rotates to
        # a new run directory can never be served last scan's page. The two
        # facts are ONE attribute holding the pair (None until a screen has
        # ever been drawn), read once and written once, never a page and
        # its run dir stored as two separate attributes in two separate
        # statements -- a reader between those two stores would see one
        # already updated and the other still the old value.
        self.screen_cache = None
        self.exclude_dirs = result.exclude_dirs
        # A served page never shows a staleness/prune banner: every
        # response is fresh for the moment it is served. These three
        # fields are never given a truthy value anywhere after this line,
        # so render()'s reads of them are always False/"" and its banner
        # code (_stale_block/_prune_block, the `stale=` kwargs) never
        # fires. Pruning itself still runs every scan (in
        # ensure_fresh); nothing narrates it, on this field or any surface.
        self.prune_note = ""
        self.envelope = orch.envelope_of(result)   # None below the envelope
        self.stale_reason = ""
        self.pending_rebuild = False  # never set True: a fingerprint
        # miss inside the debounce window WAITS and rescans instead of
        # flagging a pending rebuild and serving the old tree. Nothing in
        # this package reads the slot.
        self.last_attempt = None  # UNSET: the first change after boot
        # rescans immediately, no dead 2s
        self.scans = 1  # engine invocations, incl. the boot one
        # read fail-closed off
        # the Plan itself, once, at boot -- a `map`-built Plan never
        # carries a non-empty value here (orchestrate.Plan sets it to ()
        # unconditionally; only ambit_map.mapllm._mark_stranger_groups
        # ever populates it -- called from both bootstrap_mapllm's own
        # attended loop and cmd_mapllm's --foreground boot scan, always
        # before the first scan runs), so a served `ambit map` page is
        # byte-unaffected by these markers. Never re-read on a rescan
        # (ensure_fresh below): this is a property of which COMMAND built
        # this Plan, not of any one scan result.
        self.mapllm_stranger_groups = tuple(getattr(plan, "mapllm_stranger_groups", ()) or ())
        # the dialect pack facts, READ from the report the finished scan
        # wrote -- one producer per run, never a second pack run here
        self.dialects = orch.read_dialects(result.run_dir)

    def _attempt_scan(self):
        """ONE scan attempt -> (ok, model, dialects, result, exc). Never
        raises -- a failure is reported through the tuple, never an
        exception, so ensure_fresh can call this TWICE (one
        immediate retry) without a second try/except at each call site.
        Factored out of ensure_fresh so the retry is one more call, not a
        second copy of the body."""
        try:
            result = orch.run_scan(self.plan)
            model = load.load_run(result.run_dir)
            if not getattr(model, "ok", True):
                raise RuntimeError(str(model.reason))
            # the finished-scan step writes this run's dialect report; the
            # facts are then READ back, so a rescan produces them exactly
            # once, the same as the boot scan
            orch.finish_run(self.plan, result, model)
            dialects = orch.read_dialects(result.run_dir)
            return True, model, dialects, result, None
        except Exception as exc:
            return False, None, None, None, exc

    def _prune_failed_run_dirs(self):
        """orchestrate.run_scan only removes its own half-written
        run dir on a TIMEOUT (shutil.rmtree there) -- a plain bad-exit-code
        ScanFailed leaves the run dir it created on disk. THE WATCH retries
        a permanently broken tree at most once per its own skip,
        but even one abandoned directory per genuinely new failure would
        let out_dir grow without bound over a long session. Removes every
        'run-*' directory in out_dir EXCEPT the one still actually served
        (self.run_dir) -- the only directory this program has any reason
        to keep. Never raises: an unreadable out_dir or an already-gone
        directory is not this method's problem to report."""
        try:
            candidates = list(Path(self.plan.out_dir).iterdir())
        except OSError:
            return
        keep_name = Path(self.run_dir).name
        for d in candidates:
            if d.is_dir() and d.name.startswith(orch.RUN_PREFIX) and d.name != keep_name:
                shutil.rmtree(d, ignore_errors=True)

    def ensure_fresh(self):
        """FRESH BY CONSTRUCTION: a response is built from a scan of
        the tree as it is now, or it is an honest DamagedRun error; it is
        NEVER an older tree presented as current. Two callers: every
        request (below, in the handler) AND the freshness watch thread
        (_start_freshness_watch) on its own timer -- both go through this ONE method, and
        both are correctly serialized by self.lock, whichever gets there
        first."""
        fp = fingerprint(self.plan.repo, self.exclude_dirs)
        with self.lock:
            # The HIT condition must never short-circuit while
            # the served model is damaged -- self.fp is never adopted on a
            # failure (below), so a tree genuinely restored to its exact
            # last-good fingerprint would otherwise be served the STALE
            # DamagedRun page forever, since a fingerprint match alone
            # would be trusted regardless of what self.model actually
            # is. A restored tree therefore always gets ONE real rescan.
            if fp == self.fp and not isinstance(self.model, model_mod.DamagedRun):
                return  # fingerprint HIT
            now = self._clock()
            if (self.last_attempt is not None
                    and now - self.last_attempt < DEBOUNCE_SECONDS):
                # NEVER serve the old tree. Wait out the
                # remainder of the window RIGHT HERE, under this lock --
                # any concurrent request queues on the lock itself (never
                # a second, independent wait), so by the time it gets in,
                # the rescan below has already happened and the fp/self.fp
                # check at the top of ITS OWN call answers it immediately.
                # The window still bounds ENGINE cost (at most one scan
                # attempt per DEBOUNCE_SECONDS); it never buys a
                # license to answer with a tree that is not true.
                self._sleep(DEBOUNCE_SECONDS - (now - self.last_attempt))
            ok, model, dialects, result, exc = self._attempt_scan()
            if not ok:
                ok, model, dialects, result, exc = self._attempt_scan()  # one immediate retry (a transient)
            # Stamped AFTER the attempt pair, never before. The
            # window bounds how often the ENGINE runs, so it must be
            # measured from when the engine last FINISHED, not when it
            # was last ASKED -- stamping before would let a scan that itself
            # took several seconds be "past the window" for a second
            # request that arrived while the first was still mid-flight.
            self.last_attempt = self._clock()
            if not ok:
                # Two failures in a row is not a transient -- an honest
                # ERROR the reader must see (page.py's own render_damaged_
                # page), never commentary served alongside a stale page.
                # fp is NOT adopted: the next request past this window
                # tries again (a refresh doubles as a retry; the debounce
                # still bounds how often the engine pays for one).
                self.failed_fp = fp  # THE WATCH skips exactly this
                # fingerprint until it changes; ensure_fresh itself never
                # reads this field, so a direct request is unaffected and
                # always retries past the window.
                self._prune_failed_run_dirs()  # never let out_dir grow
                self.model = model_mod.DamagedRun(
                    artifact="scan", reason=str(exc), run_dir=str(self.run_dir))
                self.dialects = None
                return
            self.failed_fp = None  # a success clears any prior damage record
            self.scans += 1
            self.model, self.run_dir = model, result.run_dir
            self.engine = engine_stamp(model.coverage)
            self.exclude_dirs = result.exclude_dirs
            self.envelope = orch.envelope_of(result)
            self.fp = result.fp_before  # the snapshot the NEW scan actually read
            self.dialects = dialects

    # /health's own two facts. Properties, not slots -- both are
    # DERIVED from state this class already holds (self.fp, self.run_dir),
    # never a second copy that ensure_fresh would have to remember to keep
    # in step. Reading either NEVER touches disk or the lock: fp/run_dir
    # are plain attribute reads, and fingerprint_hex/run_started_stamp are
    # pure functions over them.

    @property
    def fingerprint(self) -> str:
        """The CURRENTLY SERVED tree fingerprint, wire form -- whatever
        ensure_fresh's own self.fp holds at read time. Calling this before
        ensure_fresh() has run for the request answers the OLD fingerprint
        (correct: nothing has confirmed the tree fresh yet).

        Plain /health
        does NOT call ensure_fresh() first -- /health is a status probe that
        reports the LAST-SERVED fingerprint with no walk, precisely so a
        beacon or a poller never triggers a rescan. Only /health?fresh=1
        -- the launcher's own re-attach/first-start probe -- calls
        ensure_fresh() before reading this property; every other route
        (the real pages) calls ensure_fresh() too, for the ordinary
        per-request freshness reason, unrelated to /health at all."""
        return fingerprint_hex(self.fp)

    @property
    def started(self) -> str:
        """The engine's own scan stamp for the run currently served --
        never the wall clock at read time (see run_started_stamp's own
        docstring)."""
        return run_started_stamp(self.run_dir)


# ---------------------------------------------------------------------------
# route parsing
# ---------------------------------------------------------------------------


def route(path, raw_query):
    """-> "redirect" (path == "/" -> 302 /library), dict(active, seed,
    n_cap, pinned, q, uncap, f) or None (=> 400) or "notfound" (=> 404).
    Percent-decoding is urllib.parse.parse_qs (keep_blank_values=True); the
    FIRST value of a repeated key wins."""
    if len(raw_query) > MAX_QUERY_CHARS:
        return None

    parsed = urllib.parse.parse_qs(raw_query, keep_blank_values=True, errors="replace")
    for values in parsed.values():
        for v in values:
            if len(v) > MAX_PARAM_CHARS:
                return None

    if path == "/":
        return "redirect"

    if path not in _ROUTES:
        return "notfound"

    def first(key):
        vals = parsed.get(key)
        return vals[0] if vals else None

    all_flag = first("all") == "1"

    uncap = frozenset()
    if all_flag:
        pairs = set()
        for key in _UNCAP_KEYS:
            val = first(key)
            if val is not None:
                pairs.add(reg.uncap_pair(key, val))
        uncap = frozenset(pairs)

    u = first("u")
    t = first("t")
    # u/t are read whatever `all=1` says: the path decides the document,
    # so /graph?u=x&all=1 must draw x, not silently fall back to the
    # default seed.
    seed = None
    if u is not None:
        seed = u
    elif t is not None:
        seed = "t:" + t

    n_raw = first("n")
    n_cap = None
    if n_raw is not None:
        try:
            n_cap = int(n_raw)
        except ValueError:
            n_cap = None

    # The wire name of the pinned-story parameter is `pin`, which has
    # exactly one producer (reg.href_seed_*) and one consumer (this line).
    pinned = first("pin")
    q = first("q")
    if q is None:
        q = ""
    f = first("f")

    # `active` is derived from the PATH first, not from the params --
    # one request renders one document, and which document that is must
    # not depend on an inference from the params. The two path branches
    # (/unit, /table) MUST be checked before the u/t inference below
    # -- otherwise /unit?u=x would render the GRAPH, silently and totally,
    # the single highest-risk line in this dispatch. The one
    # exception kept on purpose: a /library?u=... or /library?t=... link
    # still lands on the graph.
    # The two JSON routes are checked FIRST -- distinct paths,
    # never overlapping the u/t inference below (neither route ever
    # reads `u`/`t`, only their own `src`/`dst`/`depth`/`table`). The
    # /health and /ping routes are the same shape -- distinct paths, no u/t of
    # their own -- checked alongside them for the identical reason.
    if path == "/paths":
        active = "paths-json"
    elif path == "/table-closure":
        active = "table-closure-json"
    elif path == "/health":
        active = "health"
    elif path == "/ping":
        active = "ping"
    elif path == "/stop":
        # POST-only (do_POST's own dispatch handles the real work);
        # this `active` value exists so a GET/HEAD /stop is a clean 405
        # in `_handle`, never the generic 404 a path outside _ROUTES
        # would get, and never a 200 -- there is no view here to render.
        active = "stop"
    elif path == "/graph":
        active = "graph"
    elif path == "/overview":
        # the Whole map tab. NOT "/map": map.html is already the default
        # graph seed page and the export manifest points at it, so the
        # user-facing LABEL carries the "Whole map" phrase while the ROUTE
        # stays plumbing that names nothing.
        active = "overview"
    elif path == "/search":
        active = "search"
    elif path == "/unit":
        active = "unit"
    elif path == "/table":
        active = "table"
    elif u is not None or t is not None:
        active = "graph"
    else:
        active = "library"

    return {"active": active, "seed": seed, "n_cap": n_cap, "pinned": pinned,
            "q": q, "uncap": uncap, "f": f, "u": u, "t": t,
            # Raw wire values only, exactly like `u`/`t` above
            # -- every bad-param check (missing, unknown, non-integer) is
            # the JSON body builder's own job, never route()'s.
            "src": first("src"), "dst": first("dst"), "depth": first("depth"),
            "table_q": first("table"),
            # `fresh` is
            # /health's OWN escape hatch, the SAME `== "1"` shape `all_flag`
            # above already uses -- the ONE query /health ever reads. No
            # other route reads it; /ping never does (a beacon must never
            # be able to ask for a rescan, by construction, not by
            # discipline).
            "fresh": first("fresh") == "1"}


# ---------------------------------------------------------------------------
# /health -- the detached server's own status probe
#
# A FIXED-SHAPE, ten-key object: v, pid, port, repo, fingerprint, started,
# last_request_age_s, idle_minutes, damaged, engine -- none of them an
# unbounded list, unlike /paths and /table-closure just above. `engine`
# is the served run's own stamp (engine_stamp(), read off state.engine so
# a damaged rescan still reports the last model that actually served). RESPONSE_BYTE_CAP's
# own truncation machinery (_cap_list_to_byte_budget / _cap_closure_to_
# byte_budget) exists to bound a list that GROWS with the repo; nothing
# here can grow with the repo (the two path-shaped fields are already-
# computed strings, not raw repo content, and `damaged` is one error
# sentence or null), so no cap-and-truncate logic is wired to this body --
# there is no list a real request could ever push over RESPONSE_BYTE_CAP
# (1 MB) to exercise it against. Loopback/Host enforcement is the SAME
# `_check_host()` call every route already goes through, in `_handle`
# itself, before `route()` is even reached.
#
# _health_body itself does NOT call
# ensure_fresh. Whether the CALLER (the
# handler, below) ran ensure_fresh first is entirely the handler's own
# decision (plain /health: no; /health?fresh=1: yes) -- this function only
# ever reports whatever state.fp/state.model/state.run_dir hold at the
# moment it is called, honestly, either way.
# ---------------------------------------------------------------------------


def _health_body(state, bound_port) -> bytes:
    # The served model can be a DamagedRun mid-session (a rescan's
    # own two failures in a row, MapState.ensure_fresh) -- .fingerprint/
    # .started still answer honestly here (the LAST GOOD tree's own facts,
    # since a damaged rescan never adopts a new fp/run_dir); "damaged"
    # names why they may be stale relative to right now, without either
    # field needing to lie about what it actually reflects. state.model is
    # read ONCE, into `served_model`, the same single-read shape "/"'s own
    # damaged-run branch uses -- a concurrent rescan landing between the
    # isinstance check and the `.reason` read would otherwise swap in a
    # healthy model with no `.reason` field, turning this line into an
    # AttributeError.
    served_model = state.model
    damaged = served_model.reason if isinstance(served_model, model_mod.DamagedRun) else None
    # Plain /health is OBSERVATION -- the handler below never stamps
    # state.last_request for this route (a poller must not itself keep a
    # map alive), so reading it here is reading the PREVIOUS real stamp,
    # exactly as a caller polling /health repeatedly needs to see the age
    # actually grow rather than pinning at ~0. Whole seconds (round()).
    d = {
        "v": DETACHED_WIRE_VERSION,
        "pid": os.getpid(),
        "port": bound_port,
        "repo": str(state.plan.repo),
        "fingerprint": state.fingerprint,
        "started": state.started,
        "last_request_age_s": round(state._clock() - state.last_request),
        "idle_minutes": state.idle_minutes,
        "damaged": damaged,
        "engine": state.engine,
    }
    return json.dumps(d).encode("utf-8")


# ---------------------------------------------------------------------------
# the honest 404 / 400 pages
# ---------------------------------------------------------------------------


# Plain text, the same pattern as the ScreenFailed/generic 500 answers below:
# no markup means a refused value placed straight into the body (a hostile
# path, an overlong query) needs no escaping and can never be parsed as
# anything but text -- _write's nosniff header keeps a browser from
# guessing otherwise.
def _not_found_page(state, now_iso, path):
    return reg.NOT_FOUND_TITLE + "\n\n" + reg.NOT_FOUND_LEAD.format(path=path)


def _too_long_page(state, now_iso):
    return reg.TOO_LONG_TITLE + "\n\n" + reg.TOO_LONG_LEAD.format(limit=MAX_PARAM_CHARS)


# ---------------------------------------------------------------------------
# the handler
# ---------------------------------------------------------------------------


# copied by value from ambitgraph/console.py's _hostname_from_host_header -- the bare
# hostname from a Host header, port stripped. IPv6 bracket notation is kept intact
# ('[::1]:8787' -> '[::1]'); everything else splits on the LAST colon.
def _hostname_from_host_header(host_header: str) -> str:
    host_header = host_header.strip()
    if host_header.startswith("["):
        end = host_header.find("]")
        return host_header[:end + 1] if end != -1 else host_header
    if ":" in host_header:
        return host_header.rsplit(":", 1)[0]
    return host_header


def _make_handler(state):
    class Handler(http.server.BaseHTTPRequestHandler):
        server_version = SERVER_VERSION

        def log_message(self, fmt, *args):
            pass  # copied by value from ambitgraph/console.py's Handler.log_message --
            # a request log here would be disk-facing noise for a tool
            # whose whole pitch is "changes nothing"

        # copied by value from ambitgraph/console.py's Handler._write, with one
        # addition: X-Content-Type-Options is sent on every response so a
        # reflected value in a plain-text body (a refused path, a refused
        # host) is never sniffed by a browser as HTML.
        def _write(self, status, content_type, body, extra_headers=None, send_body=True):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(body)))
            for k, v in (extra_headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if send_body:
                self.wfile.write(body)

        # copied by value from ambitgraph/console.py's Handler._check_host -- the EXACT
        # absent-Host posture: an ABSENT Host is ALLOWED (it carries no
        # attacker-chosen hostname, so there is nothing to rebind; treating
        # absence as hostile breaks legitimate raw HTTP/1.0 loopback
        # clients for no security gain). A present-but-foreign hostname
        # gets a 403 plain text.
        def _check_host(self):
            raw = self.headers.get("Host", "")
            if not raw:
                return True
            hostname = _hostname_from_host_header(raw)
            if hostname.lower() in _ALLOWED_HOSTS:
                return True
            body = reg.HOST_REFUSED.format(host=hostname).encode("utf-8")
            self._write(403, "text/plain; charset=utf-8", body)
            return False

        def _handle(self, send_body):
            if not self._check_host():
                return
            split = urllib.parse.urlsplit(self.path)
            if split.path == "/healthz":
                return self._write(200, "text/plain; charset=utf-8", b"ok",
                                    send_body=send_body)
            if split.path in _RETIRED_ROUTES:
                # Answered like any address this server does not have. Said
                # before the address is parsed at all, so a retired page can
                # never be reached by a query that happens to parse.
                return self._write(404, "text/plain; charset=utf-8",
                                    _not_found_page(state, _now_iso(),
                                                    split.path).encode("utf-8"),
                                    send_body=send_body)
            try:
                r = route(split.path, split.query)
                now = _now_iso()  # per REQUEST, always
                # Plain /health is OBSERVATION, never activity -- a
                # poller must not itself keep a map alive. Every OTHER
                # accepted request (a 404/400/redirect included)
                # stamps, so /ping's entire purpose is
                # this one line and every other route gets it as a side
                # effect of simply being handled. state._clock is the SAME
                # clock the idle watchdog reads (MapState's own docstring)
                # -- one clock, never a second one here. `/health?fresh=1`
                # is STILL "health" (not a page load either) -- the "plain
                # /health does NOT stamp" rule covers the whole route, not
                # just the un-fresh case.
                plain_health = isinstance(r, dict) and r["active"] == "health"
                if not plain_health:
                    state.last_request = state._clock()
                if r == "redirect":
                    # The map opens on its own screen -- one page carrying
                    # the whole map, the graph and the library together.
                    state.ensure_fresh()
                    model = state.model
                    if isinstance(model, model_mod.DamagedRun):
                        # FRESH BY CONSTRUCTION (MapState.ensure_fresh's own
                        # docstring): a repository that just failed to
                        # rescan gets an honest refusal, never the last
                        # successfully-drawn screen served as though it
                        # were still current. served_screen below is
                        # reached only once the model is no longer damaged.
                        # state.model is read ONCE, into `model`, above --
                        # ensure_fresh releases the lock before returning,
                        # so a second read here could observe a concurrent
                        # rescan that already SUCCEEDED, landing a healthy
                        # MapModel with no .reason field and turning this
                        # branch's own damage report into an AttributeError.
                        body = reg.ROOT_DAMAGED.format(reason=model.reason)
                        return self._write(503, "text/plain; charset=utf-8",
                                            body.encode("utf-8"), send_body=send_body)
                    try:
                        screen = served_screen(state)
                    except orch.ScreenFailed as exc:
                        # Plain words and a refusal, never a blank page: a
                        # reader who is shown nothing has no way to tell a
                        # broken drawing from an empty repository.
                        return self._write(
                            500, "text/plain; charset=utf-8",
                            str(exc).encode("utf-8"), send_body=send_body)
                    return self._write(200, "text/html; charset=utf-8",
                                        screen.encode("utf-8"),
                                        send_body=send_body)
                if r is None:
                    return self._write(400, "text/plain; charset=utf-8",
                                        _too_long_page(state, now).encode("utf-8"),
                                        send_body=send_body)
                elif r == "notfound":
                    shown_path = urllib.parse.unquote(split.path, errors="replace")
                    return self._write(404, "text/plain; charset=utf-8",
                                        _not_found_page(state, now, shown_path).encode("utf-8"),
                                        send_body=send_body)
                elif r["active"] == "stop":
                    # POST-only -- do_POST's own dispatch handles a
                    # real stop; GET/HEAD here is a plain method refusal,
                    # never the generic 404 (this path IS in _ROUTES) and
                    # never a 200 (there is no view to render).
                    return self._write(405, "text/plain; charset=utf-8",
                                        reg.METHOD_REFUSED.encode("utf-8"),
                                        {"Allow": "POST"}, send_body=send_body)
                elif r["active"] == "ping":
                    # A HEARTBEAT, not a view -- ensure_fresh is
                    # DELIBERATELY skipped (this route never triggers a
                    # rescan, ever, by construction: route() never lets it
                    # read a `fresh` param), so a page that keeps a map
                    # open with a periodic /ping never pays a rescan's cost
                    # just for staying open. last_request is already
                    # current (stamped above); that IS /ping's whole job.
                    return self._write(204, "text/plain; charset=utf-8", b"",
                                        send_body=send_body)
                elif r["active"] == "health":
                    # Reached from its own branch, before the shared
                    # freshness call in the final `else` below -- a
                    # liveness/status probe that rescans is not a liveness
                    # probe, and with a page beacon it would be a
                    # fingerprint walk twice a minute per open tab. Plain
                    # /health reports the fingerprint the server LAST
                    # SERVED (state.fp), no walk, no scan -- unlike "/"
                    # just above, which calls state.ensure_fresh() itself
                    # on every request. The ONE exception: `?fresh=1`
                    # -- the launcher's own re-attach/first-start probe, and
                    # NOTHING else -- runs ensure_fresh() first, the SAME
                    # shared path every page already goes through (it waits
                    # under the lock for a scan already in flight, and
                    # reports "damaged" the same way a page would), so
                    # re-attach serving the current tree holds by the
                    # LAUNCHER asking explicitly, never by every probe
                    # paying to ask.
                    if r["fresh"]:
                        state.ensure_fresh()
                    return self._write(
                        200, "application/json; charset=utf-8",
                        _health_body(state, self.server.server_address[1]),
                        send_body=send_body)
            except Exception as e:
                return self._write(500, "text/plain; charset=utf-8",
                                    reg.SERVE_FAULT.format(kind=type(e).__name__, detail=e)
                                    .encode("utf-8"), send_body=send_body)

        def do_GET(self):
            self._handle(True)

        def do_HEAD(self):
            self._handle(False)

        def _not_allowed(self):
            if not self._check_host():
                return
            self._write(405, "text/plain; charset=utf-8",
                        reg.METHOD_REFUSED.encode("utf-8"), {"Allow": "GET, HEAD"})

        def _handle_stop(self):
            """The ONLY route this server ever writes anything for,
            and the ONLY one gated by identity rather than by GET's own
            honest-rendering discipline: CTRL_BREAK_EVENT cannot reach a
            DETACHED child on Windows (no console to share -- see the
            module docstring's note), so the stop path is HTTP,
            gated by a per-boot random token (secrets.token_hex(16),
            minted in serve() before the bind, compared here with
            hmac.compare_digest -- constant-time, so a wrong guess is
            never timed into a right one). Host-checked FIRST, like every
            route (a foreign Host is refused before the token is
            even read) -- 403 with NO body detail on either a foreign
            Host or a token mismatch, so a failed attempt learns nothing
            about which check it failed. On a match: 204 is written
            FIRST, then the exact _make_stop_handler body runs (a
            one-shot thread -> httpd.shutdown()) -- answering the caller
            before shutting down, so this request's own connection is
            never itself a party to the race with serve_forever()'s
            exit.

            http.server decodes header VALUES as
            latin-1 (email.parser's own rule, RFC 7230's octet stream),
            so a raw byte like 0xFF arrives here as the single Python str
            character U+00FF -- hmac.compare_digest on two `str` operands
            requires BOTH to be ASCII-only internally and raises TypeError
            otherwise, which would propagate out of this handler as
            an unhandled exception (no response at all), never the intended
            403. Comparing BYTES instead accepts any header content:
            `latin-1` re-encodes exactly the byte the client sent (never
            fails -- every codepoint 0-255 round-trips through latin-1 by
            construction); `ascii` is safe for our own token because
            secrets.token_hex() only ever emits hex digits."""
            if not self._check_host():
                return
            token_header = self.headers.get(STOP_TOKEN_HEADER, "")
            header_bytes = token_header.encode("latin-1", "replace")
            token_bytes = state.token.encode("ascii")
            if not hmac.compare_digest(header_bytes, token_bytes):
                return self._write(403, "text/plain; charset=utf-8", b"")
            self._write(204, "text/plain; charset=utf-8", b"")
            _make_stop_handler(self.server)()

        def do_POST(self):
            split = urllib.parse.urlsplit(self.path)
            if split.path == "/stop":
                return self._handle_stop()
            return self._not_allowed()

        do_PUT = do_DELETE = do_PATCH = do_OPTIONS = _not_allowed

    return Handler


# ---------------------------------------------------------------------------
# server construction
# ---------------------------------------------------------------------------


# copied by value from ambitgraph/console.py's _ExclusiveThreadingHTTPServer --
# ThreadingHTTPServer inherits allow_reuse_address = 1 (SO_REUSEADDR) from TCPServer. On
# Windows, SO_REUSEADDR is far more permissive than on POSIX: it can let a
# SECOND process bind the same port while the first is still listening, so
# a second map on the same port binds silently and only one of the two ever
# gets the traffic. allow_reuse_address = False turns that off;
# SO_EXCLUSIVEADDRUSE (Windows-only) closes the rest of the gap.
class _ExclusiveThreadingHTTPServer(http.server.ThreadingHTTPServer):
    allow_reuse_address = False

    def server_bind(self):
        if sys.platform == "win32":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def build_server(plan, result, model, port=None, clock=time.monotonic,
                  idle_minutes=DEFAULT_IDLE_MINUTES, sleep=time.sleep, token=None):
    """Build but do NOT start. Bound to ("127.0.0.1", <port>) -- the HOST
    is HARD-CODED, always. There is no --host flag and never will be one:
    the whole trust pitch is 'serves your own machine'. Returns
    (httpd, state); httpd.map_state = state so tests can read .scans /
    .run_dir without reaching into the closure.

    `port=None` means "not asked for" (the default) --
    DEFAULT_PORT is tried FIRST, and a bind OSError there falls back ONCE
    to port=0 (OS-assigned) rather than fighting for a port nobody
    actually requested. Any EXPLICIT port (an int -- 0 included, which
    already means "OS-assigned" and cannot itself fail this way, and
    DEFAULT_PORT's own numeric value passed explicitly, which counts as a
    real ask) that fails to bind raises OSError straight through -- the
    caller asked for exactly that port and gets BIND_REFUSED, not a
    silent substitute. Read the bound port back from
    httpd.server_address[1] either way.

    On the port=None path, if the FALLBACK bind (port
    0, OS-assigned) also fails, that OSError is tagged with its own
    `.ambit_attempted_port = 0` before propagating -- serve()'s own
    except clause (below) reads it back, so BIND_REFUSED names the port
    that actually failed last (0) rather than always guessing
    DEFAULT_PORT, which would be a plain wrong claim once the fallback
    itself is the one that could not bind.

    `clock`/`idle_minutes`/`sleep` are threaded straight
    through to MapState ("without reaching into the closure" covers the
    idle mechanism AND the debounce wait too -- a test builds a server
    with a fake clock/sleep the SAME way it reads .scans, no private
    reach-in required). `token` is threaded through to MapState.token the
    same way; None auto-mints one (MapState.__init__'s own default) so a
    caller that never touches the stop route need not pass one."""
    state = MapState(plan, result, model, clock=clock, idle_minutes=idle_minutes,
                      sleep=sleep, token=token)
    handler_cls = _make_handler(state)
    if port is None:
        try:
            httpd = _ExclusiveThreadingHTTPServer(("127.0.0.1", DEFAULT_PORT), handler_cls)
        except OSError:
            try:
                httpd = _ExclusiveThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
            except OSError as fallback_err:
                fallback_err.ambit_attempted_port = 0  # name the REAL failure, not DEFAULT_PORT
                raise
    else:
        httpd = _ExclusiveThreadingHTTPServer(("127.0.0.1", port), handler_cls)
    httpd.map_state = state
    return httpd, state


SERVED_SCREEN_FILENAME = "screen.html"

# How often an open page says it is still being read. The map ends itself
# after a span of nobody looking (ambit_map/daemon.py), and this is what
# tells it the difference between nobody there and nobody clicking.
KEEPALIVE_SECONDS = 60

# Said by asking for the one route that answers without re-reading the tree:
# a page that kept the map alive by making it rescan would have it rebuilding
# the repository for as long as a tab stayed open. Failures are swallowed --
# a page that cannot reach its map has nothing useful to say about it, and an
# error in a console helps nobody.
_KEEPALIVE_JS = (
    "<script>setInterval(function(){"
    "fetch('/ping',{cache:'no-store'}).catch(function(){});"
    "}," + str(KEEPALIVE_SECONDS * 1000) + ");</script>")


def with_keepalive(text):
    """The served copy of the page, carrying the script that keeps its map
    alive while it is open.

    It goes into what is served and never into what is saved: keeping a
    server alive is a property of being served, and a saved file has no
    server to keep. A file that quietly called an address when someone opened
    it months later would be both useless and rude.

    A page with no closing body tag gets the script appended -- a browser
    runs it either way, and refusing to add it would trade a working
    keepalive for tidiness."""
    closing = "</body>"
    at = text.rfind(closing)
    if at < 0:
        return text + _KEEPALIVE_JS
    return text[:at] + _KEEPALIVE_JS + text[at:]


def run_stamp(run_dir):
    """A value that changes whenever a file the served page is drawn from
    changes.

    Logic: lists every file directly in the run folder, except the page the
    draw itself writes there, and every file in its results folder, each with
    its size and its modification time in nanoseconds, in path order. A file
    that appears, disappears or is rewritten changes the stamp; a file absent
    both times leaves it alone. Deeper folders are not walked, because the
    page builder reads nothing below those two levels. A file removed while
    it is being listed is left out rather than raising.

    @param run_dir: the run directory (str or Path)
    @return: one (run-relative name, size, mtime_ns) entry per file (tuple)
    """
    root = Path(run_dir)
    entries = []
    for folder, prefix in ((root, ""), (root / "results", "results/")):
        try:
            children = sorted(folder.iterdir())
        except OSError:
            continue
        for child in children:
            name = prefix + child.name
            if name == SERVED_SCREEN_FILENAME:
                continue
            try:
                if not child.is_file():
                    continue
                info = child.stat()
            except OSError:
                continue
            entries.append((name, info.st_size, info.st_mtime_ns))
    return tuple(entries)


def served_screen(state):
    """The page this server hands out, drawn again whenever what it is drawn
    from changes.

    It is drawn by the same producer that writes a saved map, so what a
    person sees here and what they get to keep cannot drift into showing
    different things.

    It is NOT asked for in the shape a saved file takes. That shape carries a
    sentence about working without a running map, which would be a strange
    thing to read on a page being served by one.

    The page is kept while nothing it is drawn from has changed. The test for
    that is the run directory it was drawn from together with run_stamp() of
    that directory, not a flag someone has to remember to clear. A rescan
    that rotates to a new directory changes the first. Work that lands in the
    SAME directory changes the second: the mapllm conductor rescans its run
    in place after each stage, writing that stage's checked results there,
    and a finished run's dialect report is written into it after its last
    scan. So a stale page survives neither.

    state.run_dir is read ONCE, into `run_dir`, and every step below --
    the stamp, the cache check, the page path, and build_screen's own
    argument -- uses that one local, never a second read of state.run_dir.
    Drawing a screen costs a child process (orch.build_screen), long enough
    for a concurrent rescan (the freshness watch, or another request) to
    rotate state.run_dir to a NEW run while this call is still mid-draw;
    re-reading state.run_dir after that would label the page just drawn
    from the OLD run with the NEW run's name, and every later request
    would then trust that mislabelled cache and serve the stale page as
    current forever. The stamp is read BEFORE the draw for the same reason:
    a file that lands while the page is being drawn leaves the cache holding
    the older stamp, so the next request draws again rather than trusting a
    page that may predate it.

    The cache is ONE attribute, state.screen_cache -- None until a screen
    has ever been drawn, otherwise the triple (run_dir, stamp, drawn_html)
    -- read once at the top of this function and written once at the bottom,
    never the page and what it was drawn from held as separate attributes
    updated by separate statements. Separate statements would let another
    thread observe one already updated and another still holding its old
    value; one attribute, set by one assignment, cannot be read half-written.
    """
    run_dir = state.run_dir
    stamp = run_stamp(run_dir)
    cached = state.screen_cache
    if cached is not None and cached[0] == run_dir and cached[1] == stamp:
        return cached[2]
    page = Path(run_dir) / SERVED_SCREEN_FILENAME
    text = with_keepalive(orch.build_screen(
        run_dir, page, title=orch.screen_title(state.plan.repo)))
    state.screen_cache = (run_dir, stamp, text)
    return text


def render_once(plan, result, model) -> str:
    """Write the one file a person keeps, and hand back its text.

    A saved map is a single self-contained page rather than a directory of
    them: one file carries the whole map and can be sent to someone who has
    neither this tool nor the code it describes.

    It is asked for in the shape that says so -- the page states that its
    controls work without a running map, which is true of this file, so
    the sentence travels with the file rather than being remembered by
    whoever sends it.

    The page is drawn by the same producer the served map uses, so the two
    cannot drift into showing different things. Running it twice over an
    unchanged repository writes the same page again."""
    page = plan.out_dir / orch.PAGE_FILENAME
    return orch.build_screen(result.run_dir, page,
                             title=orch.screen_title(plan.repo),
                             as_export=True)


# ---------------------------------------------------------------------------
# the serve file -- the file a re-attach probe reads
#
# <out_dir>/serve.json. Write-beside-then-replace -- the SAME idiom
# tools/suite_lock.py's own write_holder uses (a name this file cannot
# import: this program's own import wall forbids reaching outside
# ambit_map/stdlib, so the idiom is repeated by value, not shared, per the
# module docstring's own "NOT COPIED" ledger). A reader (a re-attach probe,
# a crash mid-write) can never observe a partially written file: os.replace
# is atomic on both platforms this program runs on.
# ---------------------------------------------------------------------------


def write_serve_file(out_dir, port, pid, repo, fingerprint, started, log_path, token,
                     engine) -> Path:
    """Written ONLY by the caller AFTER a bind has already succeeded --
    this function itself does not know or care whether that is true, the
    same way write_product_config doesn't know whether its own caller
    already refused an inside-the-repo out dir. `fingerprint` is a wire
    string (fingerprint_hex's own output, or a MapState.fingerprint read)
    never a raw fingerprint() frozenset -- this function does not hash it
    for you, so two callers computing it differently would still write two
    different strings; there is exactly one algorithm, fingerprint_hex,
    and both this module's own /health and any external caller of this
    function must use it. `token` is the POST /stop shared
    secret -- REQUIRED, no default, so a caller can never forget to thread
    it through and end up with a serve file whose stop route is
    unreachable; written under the key "token". `engine` is the served
    run's own engine_stamp() dict, REQUIRED for the identical reason
    `token` is: a caller that forgot it would write a serve file every
    daemon started before this field existed looks exactly like, silently
    defeating the engine-identity comparison this field exists for.
    `v` stays 1: this file is read only by this program, so the
    shape gaining a key is not a wire break the way a public API's
    would be. Returns the path written."""
    out_dir = Path(out_dir)
    path = out_dir / SERVE_FILENAME
    data = {
        "v": DETACHED_WIRE_VERSION,
        "pid": pid,
        "port": port,
        "repo": str(repo),
        "fingerprint": fingerprint,
        "started": started,
        "log": str(log_path),
        "token": token,
        "engine": engine,
    }
    tmp = path.with_name(path.name + ".{0}.tmp".format(os.getpid()))
    try:
        tmp.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8", newline="\n")
        os.replace(str(tmp), str(path))
    finally:
        # The instant os.replace succeeds, `tmp` no longer exists -- this
        # unlink is for the OTHER path, an exception between write_text and
        # os.replace, so no half-written temp is ever left beside a serve
        # file that itself was never touched.
        try:
            tmp.unlink()
        except OSError:
            pass
    return path


def remove_serve_file(out_dir, pid) -> bool:
    """True if a serve file NAMING `pid` was actually removed; False if
    none was there, the file was unreadable, OR it names a DIFFERENT pid
    (a second run's own cleanup must never unregister the FIRST
    run's still-live server; only a record naming the caller's own pid is
    ever touched). NEVER raises -- both the clean-shutdown path (which
    always calls this, whether or not on_bound ever ran) and a future
    stale-file cleanup need to call this unconditionally, without first
    checking existence or content themselves.

    Valid JSON is not always an object -- "null", "5",
    "[]" all parse without error. `data.get("pid")` on anything but a
    dict raises AttributeError (None/int/list have no `.get`), which
    would have propagated out of this "NEVER raises" function. The
    isinstance check treats any non-dict content as "no usable record"
    (False), the same honest answer an unreadable or missing file already
    gets, rather than special-casing it into its own branch."""
    path = Path(out_dir) / SERVE_FILENAME
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(data, dict) or data.get("pid") != pid:
        return False
    try:
        path.unlink()
        return True
    except OSError:
        return False


# ---------------------------------------------------------------------------
# the idle watchdog
#
# ONE clock for the whole mechanism: state._clock, the SAME callable that
# stamps state.last_request on every request in the handler above. The
# watchdog below never reads time.monotonic itself -- reading a second,
# un-injected clock here while the request side reads an injectable one would
# compare two clocks of different scales against each other and misjudge
# idleness. `interval` is the other injectable: real code
# never needs it faster than IDLE_WATCHDOG_INTERVAL_SECONDS, a test does.
# ---------------------------------------------------------------------------


def _start_idle_watchdog(httpd, state, idle_minutes,
                          interval=IDLE_WATCHDOG_INTERVAL_SECONDS):
    """Daemon thread: every `interval` seconds, shuts httpd down once
    state._clock() - state.last_request exceeds idle_minutes*60.
    idle_minutes <= 0 means never ("0 = never") -- the thread still
    runs (one code path regardless of idle_minutes, never a second one for
    the "disabled" case) but the shutdown branch can never fire. Returns
    (thread, stop_event); `stop_event.set()` ends the loop at the NEXT
    wait() wake -- callers (serve()'s own finally block, tests) call this
    on the way out so a watchdog from one served session never survives
    into the next in the same process."""
    stop_event = threading.Event()

    def _loop():
        while not stop_event.wait(interval):
            # `> 0`, not truthiness: every elapsed time is greater than a
            # negative threshold, so a negative span would shut the server
            # down at the first tick instead of meaning never
            if idle_minutes > 0 and (state._clock() - state.last_request) > idle_minutes * 60:
                httpd.shutdown()
                return

    thread = threading.Thread(target=_loop, daemon=True)
    thread.start()
    return thread, stop_event


# ---------------------------------------------------------------------------
# THE WATCH -- a save is usually already scanned before the next
# page load asks
#
# Same "one clock" posture as the idle watchdog just above, but THE WATCH
# does not need to read state._clock at all: it simply calls
# state.ensure_fresh() on its own timer, and ensure_fresh is the ONE place
# that already reads state._clock/_sleep for the debounce arithmetic. This
# thread's own scheduling (`interval`) is real wall time via Event.wait,
# exactly like the idle watchdog -- a test injects a SMALL interval to
# avoid a real DEBOUNCE_SECONDS-scale wait, never a fake clock for the
# scheduling itself (there is nothing here for a fake clock to distort;
# ensure_fresh's OWN clock is what matters, and that comes from state).
# ---------------------------------------------------------------------------


def _start_freshness_watch(state, interval=DEBOUNCE_SECONDS):
    """Daemon thread: every `interval` seconds, calls state.ensure_fresh().
    ensure_fresh() itself never raises in normal operation -- a scan
    failure becomes a DamagedRun model (MapState.ensure_fresh's own
    docstring), never a propagated exception -- but this wraps the call in
    try/except anyway: a daemon thread that silently dies on the one bug
    that DOES escape is a worse failure than one that is caught, counted
    (state.watch_failures), and logged (a stdout line, this program's own
    log -- never a page). Returns (thread, stop_event), the same shape
    _start_idle_watchdog returns, for the same reason: `stop_event.set()`
    on the way out, so a watch from one served session never outlives it
    in the same process."""
    stop_event = threading.Event()

    def _loop():
        while not stop_event.wait(interval):
            try:
                # Skip a tree THE WATCH already knows cannot scan
                # (the exact fingerprint the last attempt pair failed
                # against) -- otherwise two engine subprocesses run every
                # `interval` forever on a permanently-broken tree, in a
                # process the idle watchdog never gets to end (a failing
                # scan is not idle). A DIRECT request is UNAFFECTED: it
                # calls state.ensure_fresh() itself, which never reads
                # failed_fp and always retries past the debounce window.
                if state.failed_fp is not None:
                    current = fingerprint(state.plan.repo, state.exclude_dirs)
                    if current == state.failed_fp:
                        continue
                state.ensure_fresh()
            except Exception as exc:
                state.watch_failures += 1
                print("ambit map: the freshness watch failed: {0}: {1}".format(
                    type(exc).__name__, exc))

    thread = threading.Thread(target=_loop, daemon=True)
    thread.start()
    return thread, stop_event


# ---------------------------------------------------------------------------
# the stop signal -- POSIX SIGTERM only.
#
# SIGBREAK (CTRL_BREAK_EVENT on Windows) is not registered --
# it is UNREACHABLE for the detached child
# this whole mechanism exists to stop: GenerateConsoleCtrlEvent (what
# os.kill(pid, CTRL_BREAK_EVENT) calls under the hood) only delivers to a
# process sharing the CALLER's console, and a DETACHED_PROCESS has no
# console at all -- the call would raise OSError [WinError 87], never
# reach a handler. The stop path for a detached server is POST /stop
# (the handler's _handle_stop, gated by state.token) instead; SIGTERM stays for
# POSIX and for `--foreground`, where a real console (and Ctrl+C) exists.
#
# httpd.shutdown() blocks until serve_forever()'s own loop notices the
# shutdown request and stops -- but serve_forever() runs in the SAME thread
# a signal handler fires in (Python delivers signals to the main thread,
# and serve() calls serve_forever() from the main thread), so a handler
# that called httpd.shutdown() directly would deadlock: shutdown() waits
# for a loop iteration that can never run again until the handler itself
# returns. http.server's own docs require shutdown() be called from a
# DIFFERENT thread than the one running serve_forever() -- so the handler
# below does exactly that: spawns a one-shot thread and returns immediately.
# POST /stop (above) reuses this SAME body, never a second implementation.
# ---------------------------------------------------------------------------

_STOP_SIGNAL_NAMES = ("SIGTERM",)


def _make_stop_handler(httpd):
    """The signal handler's own body -- ALSO POST /stop's own body (the
    handler's _handle_stop calls this directly, no signal involved) -- factored out
    so it is testable without ever calling signal.signal() (a global,
    main-thread-only, process-wide call a test suite must not make just to
    exercise this logic) -- a test calls this directly with a fake httpd
    and polls its `.shutdown` for the dispatched call."""
    def _handler(signum=None, frame=None):
        threading.Thread(target=httpd.shutdown, daemon=True).start()
    return _handler


def _install_stop_signal_handlers(httpd):
    """Installs the SAME handler under every stop-signal name this
    platform defines (_STOP_SIGNAL_NAMES is SIGTERM only; the
    getattr/skip shape passes over any listed name the platform does not
    define). Returns
    {signum: previous_handler} so the caller can restore them on the way
    out -- serve() runs in a process that is about to exit in production,
    but the SAME function is exercised in-process by tests, which must
    never leave a stray handler installed for the next test in the same
    run.

    signal.signal() itself only works on the main thread of the main
    interpreter (a CPython restriction, not this program's own choice) --
    production always calls serve() from a dedicated child process's own
    main thread, so this is never reached there. A caller that runs
    serve() from any OTHER thread (this file's own test harness runs the
    served loop in a background thread, exactly as production's
    `--foreground` child does NOT) gets Ctrl+C and the idle watchdog
    still, and the ValueError is swallowed per signal name rather than
    raised -- a stop signal this process cannot catch is a strictly
    SMALLER guarantee than a crash on startup, never a silently broken
    one: Ctrl+C and the idle timeout are unaffected either way, and this
    degradation is exercised by its own test, never only asserted in
    prose."""
    handler = _make_stop_handler(httpd)
    previous = {}
    for name in _STOP_SIGNAL_NAMES:
        sig = getattr(signal, name, None)
        if sig is None:
            continue
        try:
            previous[sig] = signal.signal(sig, handler)
        except ValueError:
            continue
    return previous


def _restore_stop_signal_handlers(previous):
    for sig, handler in previous.items():
        signal.signal(sig, handler)


def serve_forever(httpd) -> int:
    """Block until Ctrl+C -- OR until something else (the idle watchdog, a
    stop-signal handler) calls httpd.shutdown() from another thread, which
    makes the serve_forever() call below return NORMALLY, raising nothing:
    the `except KeyboardInterrupt` simply never fires, execution falls
    through to the SAME `finally: httpd.server_close()`, and the SAME
    `return 0` -- one clean-shutdown code path for all three triggers, not
    three. Returns 0 on a normal Ctrl+C exit (and on every other trigger)."""
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


def serve(plan, result, model, port=None, open_browser=True,
          idle_minutes=DEFAULT_IDLE_MINUTES, on_bound=None) -> int:
    """Build, print reg.SERVE_BANNER + the greeting, optionally open the
    browser, serve_forever until Ctrl+C (or the idle watchdog, POST
    /stop, or SIGTERM -- serve_forever's own docstring). OSError on an
    EXPLICIT port's bind -> print reg.BIND_REFUSED and return 2, never a
    traceback; port=None falls back once to an OS-assigned
    port instead (build_server's own docstring) and never reaches this
    except clause for that reason alone.

    `on_bound(bound_port, token)` -- if given -- is this function's
    OWN first statement inside the try below (see that
    try's own comment). `token` is minted HERE, before the bind, and
    is the SAME value POST /stop is checked against (state.token) --
    on_bound's caller needs it to write the serve file (the "only AFTER
    the bind succeeds" rule; the stop route needs it written there for the
    launcher to read back). Facts on_bound's own closure already holds
    (the log path, the fingerprint/started strings from the caller's OWN
    boot scan) are not threaded through this signature too -- that would
    be a second copy of data the caller is already holding. Removing the
    serve file on the way OUT is the opposite case: out_dir IS available
    here (plan.out_dir), so it needs no callback -- this function calls
    remove_serve_file itself (pid-checked, os.getpid() -- never
    another run's still-live record), unconditionally, on every exit past
    a successful bind (Ctrl+C, POST /stop, SIGTERM, idle timeout, or an
    unexpected exception -- covering the unexpected exception is the whole
    point), matching the "a detached server is never another orphan" rule
    for every one of those exits, not
    only the clean ones."""
    token = secrets.token_hex(16)
    try:
        httpd, state = build_server(plan, result, model, port=port,
                                     idle_minutes=idle_minutes, token=token)
    except OSError as e:
        # build_server tags a failed FALLBACK bind's own OSError with
        # `.ambit_attempted_port` (the port that actually failed -- 0, the
        # OS-assigned attempt -- never DEFAULT_PORT, which every other
        # OSError here still falls back to naming: DEFAULT_PORT's own
        # first attempt failing, or an EXPLICIT port failing, both name
        # exactly the port the caller was, in effect, asking about).
        shown_port = getattr(e, "ambit_attempted_port", DEFAULT_PORT if port is None else port)
        print(reg.BIND_REFUSED.format(port=shown_port, err=e))
        return 2
    bound_port = httpd.server_address[1]

    # The try opens IMMEDIATELY after the
    # bind, with on_bound as its own FIRST statement -- the serve file
    # exists from the moment on_bound returns, so EVERYTHING that can
    # still fail (the greeting, the browser open, thread startup) is
    # inside the SAME try whose finally removes it. Were on_bound to run
    # before the try opened, an exception from the greeting (say) would
    # propagate straight out, skipping the cleanup and leaving an orphaned
    # serve file naming a process that had already crashed. The three
    # handles read in finally are None-initialised so it can tell "never
    # started" from "started and needs stopping" without touching anything
    # unreached: the three names below
    # (watchdog_stop, watch_stop, previous_handlers) -- each is set by its
    # own statement inside the try and read only in finally, so a
    # statement that never ran must not make finally touch something that
    # was never created.
    watchdog_stop = None
    watch_stop = None
    previous_handlers = None
    try:
        if on_bound is not None:
            on_bound(bound_port, token)
        print(reg.SERVE_BANNER.format(port=bound_port))
        print(orch.greeting(result, model, bound_port))
        orch.open_browser("http://127.0.0.1:{0}/".format(bound_port), open_browser)
        _watchdog_thread, watchdog_stop = _start_idle_watchdog(httpd, state, idle_minutes)
        _watch_thread, watch_stop = _start_freshness_watch(state)  # THE WATCH
        previous_handlers = _install_stop_signal_handlers(httpd)
        return serve_forever(httpd)
    finally:
        # The file removal comes FIRST, not last -- placed behind the
        # statements below it, a raise in one of them
        # (_restore_stop_signal_handlers is unguarded) would skip it: a
        # `finally` block that raises partway through ABANDONS its own
        # remaining statements, leaving an orphaned record. Removing it first
        # means every one of THIS finally's own statements failing still
        # leaves the file gone -- the one guarantee this actually needs.
        remove_serve_file(plan.out_dir, os.getpid())
        if watchdog_stop is not None:
            watchdog_stop.set()
        if watch_stop is not None:
            watch_stop.set()
        if previous_handlers is not None:
            _restore_stop_signal_handlers(previous_handlers)
        # Joins the finally so the listening socket is never leaked
        # on a pre-serve_forever exit (on_bound, the greeting, browser
        # open, or starting a thread/handler all raising before
        # serve_forever is ever reached would leave httpd's socket
        # open with nothing left to close it). Idempotent with
        # serve_forever's own httpd.server_close() in its finally
        # (socket.close() on an already-closed socket is a no-op) -- so
        # this is never a SECOND close of a live socket, only insurance
        # for the path where serve_forever's own finally never ran.
        httpd.server_close()
