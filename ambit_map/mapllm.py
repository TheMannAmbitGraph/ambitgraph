"""ambit_map/mapllm.py -- `ambit mapllm <repo>`: the LLM-assisted map for
languages the deterministic readers don't parse yet -- THE CONDUCTOR.
One command that closes the manual
scan/harvest loop -- scan, present ONE instruction, watch for the result,
harvest, advance, repeat -- then serves exactly as `ambit map` does. Its
generated config turns the explain capture on, so the loop's first stage is
`explain` (one line per definition with no words of its own) and the six map
stages follow; every stage takes the same pending-marker, harvest-child and
direct-results door.

THE TRANSMISSION BOUNDARY IS KEPT VERBATIM: this
module executes nothing of the user's own LLM and holds no key. It spawns
two kinds of child by NAME, both through orch.python_child -- `ambitgraph
scan` (reused wholesale via orchestrate.run_scan) and `ambitgraph harvest`
(this module's own child, spawned the identical way) -- never an `import
ambitgraph` (the wall every ambit_map module keeps,
tests/test_import_boundaries.py). The one thing this module ever runs that
is not a child process is a plain-file poll: watching for the journal the
user's own assistant session writes at a documented location, or the
results file it writes directly (the ingestion contract's own "direct
results door").

Imports: stdlib only, plus `from . import daemon, load, orchestrate as
orch, registry as reg` -- never ambitgraph, never any dynamic import,
never eval/exec (the SAME wall orchestrate.py/daemon.py themselves state
in their own module docstrings). `serve` is imported lazily inside
cmd_mapllm's own body -- the identical reason orchestrate.run_scan's own
docstring gives for its lazy import of the same module (serve.py imports
orchestrate at its own top level; a module-level import here would be
circular for the same reason, one layer further out).

A DISCLOSED LIMIT (no mechanism covers it): serve.MapState's own
ensure_fresh() rescans the tree on its own schedule (a request-triggered
fingerprint check) via a PLAIN orch.run_scan(self.plan) call, with no
`run_dir=` and no knowledge of the conductor thread -- if that rescan
fires while the conductor is still advancing the boot scan's own run_dir,
it rotates to a NEW run_dir of its own, and the conductor's own eventual
draft lands in a directory the served state has already moved on from.
Named here rather than silently shipped as if it could not happen.
"""
import os
import subprocess
import threading
import time
from pathlib import Path

from . import daemon
from . import load
from . import orchestrate as orch
from . import registry as reg

# A generous poll, never a busy loop -- the journal/results file this
# watches for is written by a human-paced assistant session, not another
# process racing to answer within milliseconds.
MAPLLM_POLL_INTERVAL_SECONDS = 5.0

# THE SLEEP SEAM (kept narrow deliberately): _advance_from's
# own default resolves to THIS module-level name, never `time.sleep`
# looked up directly at call time -- a test patches `_sleep` itself
# (monkeypatch.setattr(mapllm, "_sleep", fake)), which touches only this
# module's own attribute, never stdlib `time.sleep` process-wide (which
# would also freeze pytest's own internals and any other code running
# during the same test, not just this module's own poll loop).
_sleep = time.sleep

# The documented location a user (or their assistant) drops a stage's
# completed journal, relative to the run directory the scan just paused
# in -- named in the sentence this module prints (reg.MAPLLM_WATCHING),
# never guessed by a reader of this file alone.
INCOMING_DIRNAME = "incoming"

# The opening words of the scan's steps 2 and 3, which tell a person to harvest
# the stage's journal and re-run the scan. This loop does both itself, so its
# reprint of the scan's output leaves those two lines out. Copied by value from
# ambitgraph/cli.py's _cmd_scan, which this module may never import.
_SCAN_STEPS_THIS_LOOP_TAKES = ("  2. harvest its journal:",
                               "  3. re-run this same scan command")

# The honest signal for stranger-language disclosure: reuses
# orch.MAPLLM_EXTRA_INCLUDE_EXT -- the scanner's real admission list --
# rather than a second, separately-maintained guess at the stranger-language
# list. Reused, never re-derived: whatever that list finally admits is
# exactly what this module discloses connections-not-drawn-for. Never used
# to decide what the scan itself reads (the scanner owns that entirely);
# used only to decide whether this run's repo contains a file in a language
# this map cannot yet draw connections for.


class MapllmProtocolError(Exception):
    """Raised when an "awaiting" scan names no single pending stage, or the stage just handled
    again (no progress) -- shapes the pipeline must never produce. str(exc) is the refusal."""


class MapllmHarvestFailed(Exception):
    """Raised when a harvest child exits non-zero; str(exc) names the stage and the
    child's own output tail. Carries `stage`, `tail` and `returncode` as attributes."""

    def __init__(self, stage, tail, returncode=None):
        """Build the refusal from the stage and the harvest child's output tail.

        @param stage: the stage whose harvest failed (str)
        @param tail: the harvest child's output tail (str)
        @param returncode: the harvest child's exit code, when known (int or None)
        """
        # str(exc) becomes this formatted refusal message
        super().__init__(reg.MAPLLM_HARVEST_FAILED.format(stage=stage, tail=tail))
        self.stage = stage
        self.tail = tail
        self.returncode = returncode


class HarvestChildResult:
    """What _spawn_harvest returns: the three fields this module reads off a completed
    `ambitgraph harvest` child, the same shape orchestrate.ScanResult exposes."""

    __slots__ = ("returncode", "stdout", "stderr")

    def __init__(self, returncode, stdout, stderr):
        """Hold one completed harvest child's three fields.

        @param returncode: the child's exit code (int)
        @param stdout: the child's captured standard output (str)
        @param stderr: the child's captured standard error (str)
        """
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _pending_stage(run_dir):
    """Return the one stage this run is waiting on, or None when that is not exactly one.
    Logic: reads the marker files under <run>/pending/ (never a child's stdout, which can
    be reworded without this seam noticing), drops any stage already harvested, collapses
    repeated marker names to one stage each, and refuses unless exactly one stage remains.

    @param run_dir: the run directory to inspect (str or Path)
    @return: the single pending stage's name, or None when zero or more than one qualify,
             since a healthy linear pipeline can only ever leave one stage waiting at a
             time -- either other shape means the run is damaged or was edited by hand (str or None)
    """
    pending = Path(run_dir) / "pending"
    if not pending.is_dir():
        return None
    # markers: every marker file under pending/, sorted for a stable order; p is one such file.
    # The engine never deletes a marker once written, so pending/ ACCUMULATES one entry per
    # stage this run has EVER paused at, and a stage may leave more than one file behind.
    markers = sorted(p for p in pending.glob("*.*") if p.is_file())
    if not markers:
        return None
    remaining = []
    for p in markers:
        # "<stage>.<ext>" -- stage names are plain identifiers with no dot
        # of their own, so splitting on the FIRST dot is exact, never a
        # guess. A name with nothing before its dot (a placeholder such as
        # .gitkeep) names no stage and is skipped below.
        stage = p.name.split(".", 1)[0]
        if not stage or _results_path(run_dir, stage).exists():  # not a real stage, or already harvested
            continue
        # ONE STAGE MAY LEAVE SEVERAL FILES. Counting files here instead of
        # stages would see two waiting stages where there is one, and the
        # refusal below would reject a healthy run as damaged.
        if stage not in remaining:
            remaining.append(stage)
    if len(remaining) != 1:
        return None
    return remaining[0]  # the single stage found, length confirmed above


def _incoming_journal_path(run_dir, stage) -> Path:
    """Return the path a stage's incoming journal would be written to.

    @param run_dir: the run directory (str or Path)
    @param stage: the stage name (str)
    @return: the journal's path under run_dir, whether or not it exists yet (Path)
    """
    # joins the run directory, the incoming folder, and this stage's journal filename
    return Path(run_dir) / INCOMING_DIRNAME / f"{stage}.journal.jsonl"


def _results_path(run_dir, stage) -> Path:
    """Return the path a stage's harvested (or directly supplied) results file would be at.

    @param run_dir: the run directory (str or Path)
    @param stage: the stage name (str)
    @return: the results file's path under run_dir, whether or not it exists yet (Path)
    """
    # byte-identical to ambitgraph/cli.py's own _result_path -- this
    # module may never import ambitgraph, so the same two path segments
    # are duplicated BY VALUE (the orchestrate.py ENGINE_DEFAULT_INCLUDE_EXT
    # precedent).
    return Path(run_dir) / "results" / f"{stage}.json"


def _spawn_harvest(plan, run_dir, stage, journal_path, runner=None) -> HarvestChildResult:
    """Run `ambitgraph harvest <stage> --scan <run_dir> --journal <journal_path>` as a
    child process, via orch.python_child -- never an import of ambitgraph.
    Logic: builds the harvest child's argv/env through orch.python_child, runs it with
    `runner` (or subprocess.run), and wraps the result.

    @param plan: unused by this function's own body; kept so its call shape matches
                 orch.run_scan(plan, ...)'s first parameter, so a future per-plan harvest
                 timeout would not have to change every call site's own signature (Plan)
    @param run_dir: the run directory passed to the harvest child's --scan (str or Path)
    @param stage: the stage being harvested (str)
    @param journal_path: the journal file passed to the harvest child's --journal (str or Path)
    @param runner: replaces subprocess.run when given, the injection point a conductor
                   test drives directly (callable or None)
    @return: the harvest child's returncode, stdout and stderr (HarvestChildResult)
    """
    runner = runner if runner is not None else subprocess.run
    tail = ["harvest", stage, "--scan", str(run_dir), "--journal", str(journal_path)]
    argv, env = orch.python_child("ambitgraph", tail)  # the child's command line and environment
    proc = runner(argv, cwd=None, env=env, capture_output=True, text=True,
                   encoding="utf-8", errors="replace")
    return HarvestChildResult(proc.returncode, proc.stdout, proc.stderr)


def _stranger_extension_groups(plan) -> tuple:
    """Return the (ext, count) pairs found under plan.repo for the extensions a mapllm run
    admits beyond the engine's default include list.
    Logic: walks plan.repo, pruning plan.exclude_dirs by name, and counts each file whose
    extension is in orch.MAPLLM_EXTRA_INCLUDE_EXT; an unreadable repo path yields no groups.

    @param plan: the orchestrate Plan naming the repo and its excluded directories (Plan)
    @return: (ext, count) pairs sorted by ext; empty when none are found or the repo
             cannot be walked (tuple of (str, int))
    """
    # the honest signal the stranger-connections sentence is gated on: real per-extension
    # counts (never a bare boolean), lowercased in `exts` for a case-insensitive match
    exts = {e.lower() for e in orch.MAPLLM_EXTRA_INCLUDE_EXT}
    exclude = set(plan.exclude_dirs or ())
    counts = {}
    try:
        # dirpath: unused; dirnames: this dir's subdirs; filenames: this dir's file names
        for dirpath, dirnames, filenames in os.walk(plan.repo):
            # mutated in place (not reassigned) so os.walk itself skips these dirs below
            dirnames[:] = [d for d in dirnames if d not in exclude]
            for name in filenames:
                ext = Path(name).suffix.lower()
                if ext in exts:
                    counts[ext] = counts.get(ext, 0) + 1  # one more file counted for this extension
    except OSError:
        return ()
    return tuple(sorted(counts.items()))


def _mark_stranger_groups(plan) -> None:
    """Set plan.mapllm_stranger_groups once, from this Plan's own repo and excluded dirs.
    Logic: computed via _stranger_extension_groups; callers run this once, before the
    first scan, so every stage of the same run reads the same cached value.

    @param plan: the Plan whose mapllm_stranger_groups attribute this sets (Plan)
    """
    plan.mapllm_stranger_groups = _stranger_extension_groups(plan)


def _print_now(line):
    """Print one line and flush it at once. A detached map's stdout is serve.log, a
    block-buffered file, so a line printed without a flush would reach that log only
    when the process ends, long after the user looked there.

    @param line: the line to print (str)
    """
    print(line, flush=True)


def _advance_from(plan, run_dir, initial_result=None, run_scan=None, spawn_harvest=None,
                  sleep=None, print_fn=_print_now,
                  poll_interval_s=MAPLLM_POLL_INTERVAL_SECONDS, announce_first=True):
    """Watch, harvest and advance a single run_dir until the scan reports complete.
    Logic: scans (or starts from `initial_result`), and for each "awaiting" result finds
    the one pending stage, waits for its results file or incoming journal, harvests when
    needed, then re-scans the SAME run_dir and repeats.

    @param plan: the orchestrate Plan being advanced (Plan)
    @param run_dir: the run directory to resume, or None to start a fresh scan (str or None)
    @param initial_result: used for the first iteration instead of calling `run_scan`
                           again, so a caller that already has a boot scan's result in
                           hand never triggers a redundant second scan of the same,
                           still-awaiting tree (ScanResult or None)
    @param run_scan: replaces orch.run_scan when given (callable or None)
    @param spawn_harvest: replaces _spawn_harvest when given (callable or None)
    @param sleep: replaces this module's `_sleep` seam when given (callable or None)
    @param print_fn: called with each line this loop prints; the default, _print_now,
                     flushes each line as it prints it (callable)
    @param poll_interval_s: seconds slept between polls of the results/incoming files,
                            at least once per outer iteration (float)
    @param announce_first: False suppresses the first stage's own MAPLLM_WATCHING print,
                           for a caller that already printed that exact line itself before
                           this loop started; every later stage change still announces (bool)
    @return: (result, model) once the scan reports complete (tuple of ScanResult and MapModel)
    @raises MapllmProtocolError: when an "awaiting" scan does not name exactly one pending
                                 stage, or names the stage this loop just handled
    @raises MapllmHarvestFailed: when a harvest child exits non-zero
    """
    run_scan = run_scan if run_scan is not None else orch.run_scan
    spawn_harvest = spawn_harvest if spawn_harvest is not None else _spawn_harvest
    sleep = sleep if sleep is not None else _sleep

    result = initial_result
    last_stage = None
    first_iteration = True
    while True:
        if result is None:
            result = run_scan(plan, run_dir=run_dir)
        if result.returncode == 0:
            model = load.load_run(result.run_dir)
            # the same last step every other finished scan takes, so a run
            # this loop produced carries the dialect facts too
            return orch.finish_run(plan, result, model)
        run_dir = result.run_dir
        # the scan child's own stdout (honest stage name, the modeled cost band at the
        # first paid stage, the script path) is reprinted word for word -- never
        # re-derived, which would risk a second, driftable copy of the same claim --
        # except the scan's own harvest and re-run steps, which this loop takes itself
        kept = "\n".join(line for line in (result.stdout or "").rstrip("\n").split("\n")
                         if not line.startswith(_SCAN_STEPS_THIS_LOOP_TAKES))
        if kept:
            print_fn(kept)
        stage = _pending_stage(run_dir)
        if stage is None:
            raise MapllmProtocolError(
                reg.MAPLLM_NO_PENDING_STAGE.format(run_dir=run_dir))
        if stage == last_stage:
            # LIVELOCK GUARD: catches a no-op harvest or a results file written to the
            # wrong path -- either would otherwise re-offer the same stage forever
            raise MapllmProtocolError(reg.MAPLLM_NO_PROGRESS.format(stage=stage))
        incoming = _incoming_journal_path(run_dir, stage)
        results_p = _results_path(run_dir, stage)
        if announce_first or not first_iteration:
            print_fn(reg.MAPLLM_WATCHING.format(stage=stage, incoming=incoming,
                                                results=results_p))
        first_iteration = False
        while not results_p.exists() and not incoming.exists():
            sleep(poll_interval_s)  # poll until the user's assistant answers either door
        if results_p.exists():
            # THE DIRECT DOOR: the user's assistant wrote the stage's
            # results file itself -- no harvest step needed, the scan's
            # own next run reads it exactly as a harvested one.
            print_fn(reg.MAPLLM_DIRECT_RESULTS.format(stage=stage, results=results_p))
        else:
            # hv: this stage's harvest child result
            hv = spawn_harvest(plan, run_dir, stage, incoming)
            if hv.returncode != 0:
                # tail: the last 1200 characters of stderr, or of stdout when stderr
                # is empty, after stripping surrounding whitespace
                tail = (hv.stderr or hv.stdout or "").strip()[-1200:]
                raise MapllmHarvestFailed(stage, tail, returncode=hv.returncode)
            print_fn(reg.MAPLLM_HARVESTED.format(stage=stage))
        last_stage = stage
        sleep(poll_interval_s)   # PACING: never a hot loop into the next run_scan
        result = None


def bootstrap_mapllm(plan, run_scan=None, spawn_harvest=None, sleep=None,
                     print_fn=_print_now, poll_interval_s=MAPLLM_POLL_INTERVAL_SECONDS):
    """Drive `plan` through the scan/harvest loop and return once it completes.
    Logic: marks plan's stranger-language groups once, then shares its advancing loop
    with _advance_from (the same mechanism cmd_mapllm's --foreground path uses, there
    for an existing run_dir; here for a fresh one). --once has no server to bind, so
    this stays the full synchronous wait for the complete draft.

    @param plan: the orchestrate Plan being driven to completion (Plan)
    @param run_scan: replaces orch.run_scan when given (callable or None)
    @param spawn_harvest: replaces _spawn_harvest when given (callable or None)
    @param sleep: replaces this module's `_sleep` seam when given (callable or None)
    @param print_fn: called with each line this loop prints, as in _advance_from (callable)
    @param poll_interval_s: seconds slept between polls, as in _advance_from (float)
    @return: (result, model) once the scan reports complete, the same pair
             orch.bootstrap() returns (tuple of ScanResult and MapModel)
    @raises MapllmProtocolError: see _advance_from
    @raises MapllmHarvestFailed: see _advance_from
    """
    _mark_stranger_groups(plan)
    return _advance_from(plan, None, run_scan=run_scan, spawn_harvest=spawn_harvest,
                         sleep=sleep, print_fn=print_fn, poll_interval_s=poll_interval_s)


def _conduct_in_background(plan, run_dir, initial_result, run_scan=None,
                           spawn_harvest=None, sleep=None, print_fn=_print_now,
                           poll_interval_s=MAPLLM_POLL_INTERVAL_SECONDS):
    """SERVE FIRST, CONDUCT BESIDE: keep advancing an already-serving run's run_dir in a
    background thread, so the served page's own draft re-read picks up progress as it lands.
    Logic: calls _advance_from on the SAME run_dir the boot scan established, with its
    first-stage announcement suppressed; any failure is printed through `print_fn` rather
    than left to a background thread's silent death.

    @param plan: the orchestrate Plan being advanced (Plan)
    @param run_dir: the run directory the boot scan already established (str)
    @param initial_result: the boot scan's own result, used for the first iteration (ScanResult)
    @param run_scan: replaces orch.run_scan when given (callable or None)
    @param spawn_harvest: replaces _spawn_harvest when given (callable or None)
    @param sleep: replaces this module's `_sleep` seam when given (callable or None)
    @param print_fn: called with each line this loop prints, including any caught
                     failure; the default flushes each line, so a detached map's
                     serve.log shows it at once (callable)
    @param poll_interval_s: seconds slept between polls, as in _advance_from (float)
    """
    try:
        _advance_from(plan, run_dir, initial_result=initial_result, run_scan=run_scan,
                      spawn_harvest=spawn_harvest, sleep=sleep, print_fn=print_fn,
                      poll_interval_s=poll_interval_s, announce_first=False)
    except (orch.ScanFailed, MapllmProtocolError, MapllmHarvestFailed) as exc:
        print_fn(str(exc))  # each of these three carries its own plain-words message
    except Exception as exc:
        # a background thread's uncaught exception would otherwise be invisible --
        # Python prints it to stderr and the thread dies silently -- so anything
        # unanticipated is still reported here, by type and message
        print_fn(f"mapllm conductor thread failed: {type(exc).__name__}: {exc}")


def cmd_mapllm(args) -> int:
    """`ambit mapllm <repo>`: run the scan/harvest loop automatically, then serve
    the result -- THE CONDUCTOR, the same --once/detached-launch/--foreground three-branch
    shape as cmd_map.
    Logic: --foreground binds and serves on ONE scan immediately (SERVE FIRST) and advances
    the pipeline in a background thread (CONDUCT BESIDE); --once runs the full attended,
    blocking loop instead, since it has no server to bind.

    @param args: a Namespace read exactly as cmd_map's own: `repo`/`port`/`out`/`config`/
                 `no_open`/`once` directly, and `patience`/`stop`/`status`/`foreground`/
                 `idle_minutes` via getattr with a default, so an older Namespace missing
                 those additive flags still works verbatim (Namespace)
    @return: the process exit code (int)
    """
    stop_flag = getattr(args, "stop", False)
    status_flag = getattr(args, "status", False)
    foreground = getattr(args, "foreground", False)
    idle_minutes = getattr(args, "idle_minutes", daemon.PRODUCT_IDLE_MINUTES)
    budget = (orch.PATIENCE_BUDGET_SECONDS if getattr(args, "patience", False)
              else orch.ENGINE_BUDGET_SECONDS)

    # --stop / --status: control operations, identical shape to cmd_map's
    # own -- neither ever scans or spawns anything.
    if stop_flag or status_flag:
        # repo_p: the repo path, resolved; out_p: the given --out, resolved, or the
        # repo's own mapllm-flavored default out dir
        repo_p = Path(args.repo).resolve()
        out_p = (Path(args.out).resolve() if getattr(args, "out", None)
                 else orch.default_out_dir(repo_p, flavor="mapllm"))
        if stop_flag:
            # rc: the process exit code the called daemon function reports
            rc, message = daemon.stop(out_p, str(repo_p))
            print(message)
            return rc
        rc, message = daemon.status(out_p, str(repo_p))  # rc: the exit code; message: the line to print
        print(message)
        return rc

    if args.once:
        from . import serve as srv
        try:
            # flavor="mapllm" keeps this run's out-dir and serve record separate from a
            # `map` server for the same repo; extra_include_ext admits the stranger-language
            # files orch.plan's GENERATED config would otherwise exclude; explain_capture
            # turns the explain capture on in that same generated config, so the loop's
            # first stage is explain (an explicit --config stays untouched by either)
            plan = orch.plan(args.repo, out=args.out, config=args.config,
                             budget=budget, flavor="mapllm",
                             extra_include_ext=orch.MAPLLM_EXTRA_INCLUDE_EXT,
                             explain_capture=True)
            result, model = bootstrap_mapllm(plan)  # result: this run's ScanResult; model: its MapModel
        except (orch.OutInsideRepo, orch.ScanFailed, MapllmProtocolError,
                MapllmHarvestFailed) as exc:
            print(str(exc))
            return 2
        srv.render_once(plan, result, model)
        path = plan.out_dir / orch.PAGE_FILENAME
        print(orch.greeting(result, model))
        print(reg.MAPLLM_ASSISTANT_READ)
        print(reg.ONCE_WROTE.format(path=path))
        return 0  # NO server is built

    if not foreground:
        # THE DEFAULT PATH, the SAME shape as cmd_map's own: THIS process
        # never scans -- it either re-attaches to an already-running
        # server for this repo, or spawns a DETACHED CHILD (`ambit mapllm
        # <repo> --foreground --no-open ...`, via cmd_name="mapllm") that
        # runs the full conductor loop and serves, then returns.
        try:
            # flavor/extra_include_ext/explain_capture: isolates this server from a `map`
            # server, admits stranger files and turns the explain capture on (as above)
            plan = orch.plan(args.repo, out=args.out, config=args.config,
                             budget=budget, flavor="mapllm",
                             extra_include_ext=orch.MAPLLM_EXTRA_INCLUDE_EXT,
                             explain_capture=True)
        except orch.OutInsideRepo as exc:
            print(str(exc))
            return 2
        cmd = daemon.invocation_form() + " mapllm"
        # cmd_name="mapllm" keeps this detached child's serve record (and its own
        # --stop/--status target) separate from a `map` server for the same repo
        rc, lines, url = daemon.launch(args, plan.out_dir, str(plan.repo), idle_minutes,
                                       budget_s=budget + 30, cmd=cmd, cmd_name="mapllm")
        for line in lines:
            print(line, flush=True)
        if url is not None:
            # THE DETACHED CHILD'S OWN WATCHING LINE NEVER REACHES THIS
            # TERMINAL (say where the user actually
            # looks): the child runs `--foreground` inside a DETACHED
            # process, so its own MAPLLM_WATCHING print lands in its log
            # file, not here. Say plainly where the real answer lives
            # instead of leaving this terminal silent about it.
            print(reg.MAPLLM_FOLLOW_ON_PAGE.format(url=url), flush=True)
            orch.open_browser(url, not args.no_open)
        return rc

    # --foreground: SERVE FIRST, CONDUCT BESIDE -- see this function's own
    # docstring. ONE scan establishes the run_dir and the result this
    # process binds a server on immediately; the conductor then keeps
    # advancing that SAME run_dir in a background thread.
    from . import serve as srv
    try:
        # flavor/extra_include_ext/explain_capture: isolates this server from a `map`
        # server, admits stranger files and turns the explain capture on (as above)
        plan = orch.plan(args.repo, out=args.out, config=args.config,
                         budget=budget, flavor="mapllm",
                         extra_include_ext=orch.MAPLLM_EXTRA_INCLUDE_EXT,
                         explain_capture=True)
    except orch.OutInsideRepo as exc:
        print(str(exc))
        return 2

    # The identity check runs BEFORE anything scans or is written -- the
    # SAME reason cmd_map's own --foreground branch checks first: a live
    # mapllm map for this repo refuses here instead of racing a second one
    # onto the same out dir.
    # cmd_mapllm never stops and restarts a live daemon the way cmd_map's
    # --foreground path does; an engine-changed live mapllm map still
    # refuses exactly as any other already-running record does -- a
    # KNOWN, DISCLOSED limit, never a silent gap. When the served
    # engine's stamp differs from the one installed now (or could not be
    # confirmed), the served run's own engine is printed on its own line
    # (MAPLLM_ENGINE_NOTE) so a reader told "a map is running" also learns
    # which engine built it; a served run that still matches what is
    # installed prints no such note, since there is nothing to disclose.
    info, health, reason, _installed = daemon.already_running(plan.out_dir, str(plan.repo))
    if health is not None:
        url = "http://127.0.0.1:{0}/".format(info.get("port"))
        if health.get("damaged"):
            print(reg.DAEMON_DAMAGED.format(reason=health["damaged"]))  # confirmed set by the check above
        if reason in (daemon.ENGINE_CHANGED, daemon.ENGINE_UNREADABLE):
            engine_name = daemon.served_engine_name(health)
            print(reg.MAPLLM_ENGINE_NOTE.format(engine=engine_name))
        print(reg.DAEMON_ALREADY_RUNNING.format(
            url=url, repo=daemon.typed_word(args.repo),
            cmd=daemon.invocation_form() + " mapllm", out=daemon.out_segment(args)))
        return 2

    _mark_stranger_groups(plan)
    try:
        result = orch.run_scan(plan)
    except orch.ScanFailed as exc:
        print(str(exc))
        return 2
    model = load.load_run(result.run_dir)

    # SERVE FIRST, CONDUCT BESIDE: the conductor is a background thread,
    # started ONLY when the boot scan itself is not already complete (a
    # repo with nothing pending needs no thread at all). It is never
    # joined here -- the server binds and serves on `result`/`model` as
    # they stand right now, whatever stage (or none) is pending.
    watching_line = None
    if result.returncode != 0:
        stage = _pending_stage(result.run_dir)
        if stage is not None:
            incoming = _incoming_journal_path(result.run_dir, stage)
            results_p = _results_path(result.run_dir, stage)
            watching_line = reg.MAPLLM_WATCHING.format(
                stage=stage, incoming=incoming, results=results_p)
        conductor = threading.Thread(
            target=_conduct_in_background, args=(plan, result.run_dir, result),
            daemon=True, name="mapllm-conductor")
        conductor.start()

    log_path = daemon.log_path_for(plan.out_dir)

    def on_bound(bound_port, token):
        """Write the serve file once the server has actually bound its port.

        @param bound_port: the port the server bound to (int)
        @param token: the token the /stop route checks requests against, minted by serve() before the bind (str)
        """
        srv.write_serve_file(plan.out_dir, bound_port, os.getpid(), str(plan.repo),
                             srv.fingerprint_hex(result.fp_before),
                             srv.run_started_stamp(result.run_dir),
                             str(log_path), token, srv.engine_stamp(model.coverage))

    # THE WATCHING LINE, IN THE TERMINAL -- never only in the server's own
    # log file: srv.serve() below blocks (it never returns a `lines` list
    # of its own the way daemon.launch() does), so this line is printed by
    # hand, here, BEFORE the blocking call -- the same "every line before
    # the browser opens" ordering daemon.launch() already keeps for its
    # own printed lines.
    if watching_line:
        print(watching_line, flush=True)

    return srv.serve(plan, result, model, port=args.port, open_browser=not args.no_open,
                     idle_minutes=idle_minutes, on_bound=on_bound)
