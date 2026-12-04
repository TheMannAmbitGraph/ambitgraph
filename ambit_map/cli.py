"""ambit_map/cli.py -- `python -m ambit_map <repo>`: map a repository and
serve it on loopback. Adds a detached launcher
(--stop/--status/--foreground/--idle-minutes) on top of serving.

Imports: `argparse, os, sys`, `pathlib.Path` plus `from . import
orchestrate as orch, serve as srv, registry as reg, load, daemon`.
"""
import argparse
import os
import sys
from pathlib import Path

from . import orchestrate as orch
from . import serve as srv
from . import registry as reg
from . import load
from . import daemon


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser for `python -m ambit_map`.

    @return: the configured parser, every map and launcher flag registered (argparse.ArgumentParser)
    """
    # p: the parser being built
    p = argparse.ArgumentParser(prog="ambit-map",
                                 description="Map a repository and serve it on loopback.")
    p.add_argument("repo", help="the repository to map (read-only)")
    p.add_argument("--port", type=int, default=None,
                    help="serve on this port; without it the map uses "
                         "8787 or, if that is busy, a free port it prints")
    p.add_argument("--out", default=None,
                    help="where this map's runs and config live "
                         "(default: your user app-data folder -- never inside the repo); "
                         "the map deletes older run-* folders there")
    p.add_argument("--config", default=None,
                    help="your own scan config, handed to the engine verbatim")
    p.add_argument("--no-open", dest="no_open", action="store_true", default=False,
                    help="do not open a browser -- or set AMBIT_NO_BROWSER=1 "
                         "in the environment")
    p.add_argument("--once", action="store_true", default=False,
                    help="scan, render, write the page, and exit without serving")
    p.add_argument("--patience", action="store_true", default=False,
                    help="give the scan a larger time budget ({0}s instead of {1}s) "
                         "for a repository above the size this map is timed for"
                         .format(orch.PATIENCE_BUDGET_SECONDS, orch.ENGINE_BUDGET_SECONDS))
    # The detached launcher's own flags.
    p.add_argument("--stop", action="store_true", default=False,
                    help="stop the map already running for this repository, if any, "
                         "and exit -- no scan, nothing spawned")
    p.add_argument("--status", action="store_true", default=False,
                    help="report whether a map is already running for this "
                         "repository, and exit -- no scan, nothing spawned")
    p.add_argument("--foreground", action="store_true", default=False,
                    help="serve here, blocking, in this terminal -- Ctrl+C to stop, "
                         "no detached child; it opens your browser unless --no-open")
    p.add_argument("--idle-minutes", dest="idle_minutes", type=int,
                    default=daemon.PRODUCT_IDLE_MINUTES,
                    help="end the map after N minutes with nobody looking at "
                         "it; an open page keeps it alive on its own; 0 or less = never")
    return p


def cmd_map(args) -> int:
    """Map a repository and serve it on loopback, or run the launcher's
    stop/status/foreground control paths. THE ONE ENTRY POINT.
    Logic: stop/status answer and exit without scanning; --once scans,
    renders once and exits; the default re-attaches to a running map or
    launches a detached child; --foreground serves in this process.

    @param args: a Namespace carrying at least repo, port, out, config, no_open and once --
                 the engine seam (a lazy `from ambit_map import cli` inside an
                 ambitgraph/cli.py command body, following its own _cmd_gate
                 pattern) calls cmd_map(args) UNCHANGED and needs only those six, so
                 this function must never gain a required positional parameter;
                 --patience/--stop/--status/--foreground/--idle-minutes are read
                 with getattr and a default so a Namespace built by an OLDER
                 engine parser, which has none of them, keeps working verbatim (Namespace)
    @return: the process exit code (int)
    """
    # getattr, never args.stop/.status/.foreground/.idle_minutes/.patience
    # directly -- see the docstring above.
    stop_flag = getattr(args, "stop", False)
    status_flag = getattr(args, "status", False)
    foreground = getattr(args, "foreground", False)
    idle_minutes = getattr(args, "idle_minutes", daemon.PRODUCT_IDLE_MINUTES)
    budget = (orch.PATIENCE_BUDGET_SECONDS if getattr(args, "patience", False)
              else orch.ENGINE_BUDGET_SECONDS)

    # --stop / --status: control operations. Neither ever scans or spawns
    # anything -- both only need repo/out resolved the SAME WAY orch.plan()
    # resolves them (repo_slug is a pure function of the resolved repo
    # path), never orch.plan() itself, which would mkdir the out dir and
    # write a fresh config just to answer a status question.
    if stop_flag or status_flag:
        # repo_p: the repo path, resolved; out_p: the given --out, resolved, or the repo's own default
        repo_p = Path(args.repo).resolve()
        out_p = Path(args.out).resolve() if getattr(args, "out", None) else orch.default_out_dir(repo_p)
        if stop_flag:
            # rc: the process exit code the called daemon function reports
            rc, message = daemon.stop(out_p, str(repo_p))
            print(message)
            return rc
        rc, message = daemon.status(out_p, str(repo_p))  # rc: the exit code; message: the line to print
        print(message)
        return rc

    if args.once:
        try:
            plan = orch.plan(args.repo, out=args.out, config=args.config, budget=budget)
            result, model = orch.bootstrap(plan)  # result: this run's ScanResult; model: its MapModel
            # Drawing the page is the second child of this path, after the
            # scan, and it fails in its own ways -- inside the try so that a
            # builder that cannot draw says so and leaves, exactly as a scan
            # that cannot read does, rather than reaching the customer as a
            # traceback.
            srv.render_once(plan, result, model)
        except (orch.OutInsideRepo, orch.ScanFailed, orch.ScreenFailed) as exc:
            print(str(exc))
            return 2
        path = plan.out_dir / orch.PAGE_FILENAME
        # port=None: --once never binds a socket, so the greeting must not
        # hand out a URL that refuses the connection.
        print(orch.greeting(result, model))
        print(reg.ONCE_WROTE.format(path=path))
        return 0  # NO server is built

    if not foreground:
        # The default path: THIS process never scans -- it
        # either finds an already-running server for this repo (re-attach)
        # or spawns a detached child that scans and serves, then RETURNS,
        # terminal free. orch.plan() is called here (not just
        # default_out_dir) so a repo/--out combination that refuses
        # (OutInsideRepo) is refused HERE, in this process, before a child
        # is ever spawned and burns the probe budget only to hit the exact
        # same refusal itself -- plan()'s own mkdir + config write are
        # harmless (no scan happens here) and idempotent (the child's own
        # plan() call, moments later, repeats them by design).
        try:
            plan = orch.plan(args.repo, out=args.out, config=args.config, budget=budget)
        except orch.OutInsideRepo as exc:
            print(str(exc))
            return 2
        cmd = daemon.invocation_form() + " map"
        # rc: the detached child's exit code; lines: its lines to print; url: its page url or None
        rc, lines, url = daemon.launch(args, plan.out_dir, str(plan.repo), idle_minutes,
                                        budget_s=budget + 30, cmd=cmd)
        # flush=True, every line, BEFORE open_browser: a caller that piped
        # this process's stdout (for example through
        # Popen(..., stdout=PIPE, stderr=STDOUT)) must see reg.DAEMON_OPEN's
        # url on the pipe as soon as it is printed, not whenever Python's
        # own block-buffering (the default once stdout is not a terminal)
        # next happens to flush -- and never gated behind whatever
        # open_browser's own webbrowser.open() call takes.
        for line in lines:
            print(line, flush=True)
        if url is not None:
            orch.open_browser(url, not args.no_open)
        return rc

    # --foreground: serves through srv.serve() (never duplicating
    # bind/greet/open/serve, which is what makes reg.SERVE_BANNER print at
    # all), writing the serve file after the bind (on_bound) and carrying
    # idle_minutes, so a `--stop`/`--status` from another terminal can find
    # and manage a foreground-launched map exactly as it would a detached
    # one.
    try:
        plan = orch.plan(args.repo, out=args.out, config=args.config, budget=budget)
    except orch.OutInsideRepo as exc:
        print(str(exc))
        return 2

    # The identity check runs BEFORE the scan and before anything is
    # written, because a serve file written without it could replace a
    # different, still-running map's own record. A live map for this
    # repo refuses here instead: the running url is printed, nothing is
    # scanned, nothing is written or removed.
    #
    # DAEMON_ALREADY_RUNNING carries {url} itself (DAEMON_DAMAGED precedes
    # it only when the running map reports damage); this path opens nothing.
    #
    # A stale record that already_running's own identity check found and
    # removed along the way (dead pid, unreachable, wrong repo, pid
    # mismatch) is never disclosed here either -- a stranger's terminal
    # says what happened to THEM, never our bookkeeping about a record
    # they never knew existed.
    #
    # A record that IS alive and IS ours, but whose engine differs (or
    # could not be confirmed), is not an ordinary already-running refusal
    # -- the old daemon is stopped through its own recorded token, the
    # change is disclosed in one line, and this path CONTINUES exactly as
    # if nothing had been running (falls through to the scan/serve
    # below), never returning the refusal code. A refused or failed stop
    # is the one exception: it is reported and this path returns 2
    # instead of continuing, because scanning and serving now would write
    # a fresh serve file OVER the still-live daemon's own record -- two
    # servers on two ports, one of them unreachable through that file
    # ever again.
    info, health, reason, installed = daemon.already_running(plan.out_dir, str(plan.repo))
    if health is not None and reason in (daemon.ENGINE_CHANGED, daemon.ENGINE_UNREADABLE):
        # stop_code: daemon.stop's exit code; stop_message: its printable line
        stop_code, stop_message = daemon.stop(plan.out_dir, str(plan.repo))
        if stop_code != 0:
            print(stop_message)
            return 2
        if reason == daemon.ENGINE_UNREADABLE:
            print(reg.DAEMON_ENGINE_UNREADABLE)
        else:
            old_engine = daemon.served_engine_name(health)
            # `installed` is already_running()'s own `ambit identity` read --
            # never a second child spawned here, and never ambitgraph.
            # __version__: this package may not import ambitgraph, ever
            # (tests/test_import_boundaries.py).
            print(reg.DAEMON_ENGINE_CHANGED.format(old=old_engine,
                                                   new=installed.get("engine")))
    elif health is not None:
        url = "http://127.0.0.1:{0}/".format(info.get("port"))
        if health.get("damaged"):
            print(reg.DAEMON_DAMAGED.format(reason=health["damaged"]))  # confirmed set by the check above
        print(reg.DAEMON_ALREADY_RUNNING.format(url=url, repo=daemon.typed_word(args.repo),
                                                  cmd=daemon.invocation_form() + " map",
                                                  out=daemon.out_segment(args)))
        return 2

    try:
        result, model = orch.bootstrap(plan)  # result: this run's ScanResult; model: its MapModel
    except orch.ScanFailed as exc:
        print(str(exc))
        return 2

    # srv.fingerprint_hex / srv.run_started_stamp -- the SAME two functions
    # MapState.fingerprint / MapState.started (its own @property pair) call
    # on every /health read, applied here to the SAME two boot-scan facts
    # (result.fp_before, result.run_dir) -- so the serve file's own first
    # values can never read differently from what the server reports a
    # moment later just because two call sites computed them two ways.
    log_path = daemon.log_path_for(plan.out_dir)

    def on_bound(bound_port, token):
        """Write the serve file once the server has actually bound its port.

        @param bound_port: the port the server bound to (int)
        @param token: the token the /stop route checks requests against, minted by serve() before the bind (str)
        """
        # `token` is minted by serve() itself (before the bind) and
        # handed to this closure the same way `bound_port` is -- this
        # process never invents or reads it from anywhere else, so the
        # serve file's own token can never drift from the one the /stop
        # route actually checks requests against.
        srv.write_serve_file(plan.out_dir, bound_port, os.getpid(), str(plan.repo),
                              srv.fingerprint_hex(result.fp_before),
                              srv.run_started_stamp(result.run_dir),
                              str(log_path), token, srv.engine_stamp(model.coverage))

    return srv.serve(plan, result, model, port=args.port, open_browser=not args.no_open,
                      idle_minutes=idle_minutes, on_bound=on_bound)


def _force_utf8_console() -> None:
    """Set this process's stdout and stderr to UTF-8 with replacement, so a
    line naming a path whose letters the console code page lacks is written
    instead of raising UnicodeEncodeError and ending the command. The same
    rule as ambitgraph/cli.py's _force_utf8_console, kept by value because
    this package imports no engine code. A stream that cannot be
    reconfigured is left as it is."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def main(argv) -> int:
    """Parse the command line and run cmd_map with it.

    @param argv: the command-line arguments, excluding the program name (list of str)
    @return: the process exit code (int)
    """
    # Windows looks for a bare program name such as "git" in the current
    # folder before PATH unless this variable is set; every program this
    # process starts inherits it
    os.environ.setdefault("NoDefaultCurrentDirectoryInExePath", "1")
    _force_utf8_console()
    parser = build_parser()
    args = parser.parse_args(argv)
    return cmd_map(args)
