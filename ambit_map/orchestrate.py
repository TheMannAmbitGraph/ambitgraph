"""ambit_map/orchestrate.py -- plan a map, run the engine as a subprocess,
rotate its runs, and speak the greeting.

Imports: stdlib only (`hashlib, json, os, re, shutil, subprocess, sys, time,
webbrowser`, `datetime`, `pathlib`) plus `from . import registry as reg`,
`from . import load` and `from . import langmirror as langm` -- never
`ambitgraph`, never any dynamic import, never eval/exec (the absolute
wall, test_import_boundaries.py's own rule_message wall rule).

`serve` is imported LAZILY, inside run_scan() only: serve.py imports this
module (`orchestrate as orch`) at its own top level, so a module-level
import here would be circular (and would try to read orch.DEFAULT_PORT
before this module finishes defining it). Importing it once, inside the
one function that needs it, breaks the cycle without ever touching
ambitgraph.
"""
import hashlib
import json
import os
import re
import shutil
import site
import subprocess
import sys
import time
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

from . import registry as reg
from . import load
from . import langmirror as langm
from .dialects import contract as dcontract

# ---------------------------------------------------------------------------
# 1.1 constants
# ---------------------------------------------------------------------------

DEFAULT_PORT = 8787
KEEP_RUNS = 2
CENSUS_TOP = 4
RUN_PREFIX = "run-"
RUN_STAMP_FMT = "%Y%m%dT%H%M%SZ"
PAGE_FILENAME = "map.html"
CONFIG_FILENAME = "ambitgraph-map.config.json"
# The engine subprocess's DECLARED time budget. It is a budget, not a hang
# guard: when it is spent the map STOPS and says so in plain words (see
# reg.SCAN_TIMED_OUT) instead of dying with subprocess.TimeoutExpired --
# a raw traceback would otherwise reach the user on a very large repository
# (many thousands of .py files). Threaded as a plain parameter through plan() -> Plan.budget
# -> run_scan(), so a test injects a tiny one without patching anything.
ENGINE_BUDGET_SECONDS = 600
# --patience on the CLI raises it. It never lowers it and never refuses.
PATIENCE_BUDGET_SECONDS = 3600

# ENVELOPE_FILES -- the repository size this map's one-minute promise is
# timed for. It is sized by MEASURED_SECONDS_PER_FILE below, which is the
# GUARD'S OWN QUOTIENT: engine seconds from the scan result over its
# preflight file count, the same division the corpus-timing check makes.
# Wall time around a run is a different measure and is not part of it.
#
# ⛔ MEASURED_SECONDS_PER_FILE IS A DECLARED CEILING, NOT A MEASUREMENT. It
# is set at or above the engine's rate on a slow run (cold file-system
# cache, loaded machine), and that is the point: the guard below is
# ONE-SIDED, so a generous rate costs headroom while a low one breaks the
# promise, and the right object is therefore an upper bound rather than a
# central estimate.
# A quiet-machine best would be the OPTIMISTIC end -- the under-quote
# direction, which is what a median would produce.
# The rate moves with OS file-cache state and machine load, not only with
# the scanner. Because the object is a maximum, a reading taken in unknown,
# possibly worse conditions can only push the ceiling the safe way; that
# would not hold for a mean, and no mean is taken.
#
# THE LAW BESIDE THIS CONSTANT: declare the CEILING above the observed
# rates, and change it only with a RE-MEASUREMENT.
# See tests/test_map_serve.py's corpus-timing check. That guard is
# deliberately ONE-SIDED: this constant feeds the user-facing
# "expect about {est}s" promise, and that promise must never UNDER-quote
# reality, so the guard fails this build only when a corpus run comes
# in SLOWER than the declared rate by more than its tolerance (declared too
# low -- the promise under-quotes). It does NOT fail when a run is
# FASTER -- a faster machine is not a regression. A slow-side failure after
# a cold start is the check doing its job, not a flake: the rate needs
# re-measuring.
#
# ENVELOPE_SECONDS is the promise itself, named rather than implied, and
# ENVELOPE_FILES is DERIVED from it. The two are one fact: the file count
# is the promised seconds divided by the rate, so a re-declared rate moves
# the envelope with it and cannot leave it quoting a minute the rate does
# not buy.
ENVELOPE_SECONDS = 60
MEASURED_SECONDS_PER_FILE = 0.120
ENVELOPE_FILES = int(ENVELOPE_SECONDS / MEASURED_SECONDS_PER_FILE)
# The last time the rate guard (a timed scan of a real open-source tree, held
# against MEASURED_SECONDS_PER_FILE) ran and passed: the day, and the commit
# and machine of that run. Nothing routine runs that guard, so a release check
# reads this day instead and fails once it is more than thirty days old.
#
# THE COMMIT NAMED HERE IS THE TREE THE PASSING RUN MEASURED: the guard ran
# against the commit RATE_REMEASURED_AT names. The record names that sha
# rather than "the parent commit", because a rebase re-creates every commit
# it replays while a named sha stays exactly what was measured.
#
# The machine is a development laptop, not the CI VM, because that is where a
# user runs this map; the CI VM runs no timing guards at all.
RATE_REMEASURED_ON = "2026-12-03"
RATE_REMEASURED_AT = {"commit": "aa784d535f7de50e7af84c6b1837ba3b95c35e26",
                      "machine": "Windows, CPython 3.13.3"}

# sourced from ambit_map/langmirror.py, the product-side mirror of
# ambitgraph/langs.py -- the engine truth this tuple duplicates by value
# lives at ambitgraph/langs.py's own ENGINE_DEFAULT_INCLUDE_EXT
# (this comment points at a file, never a line number, so it cannot drift
# as ScanConfig's real default moves).
# ambit_map still imports no
# engine code -- langmirror.py is an ASSERTED COPY, the same posture
# ENGINE_DEFAULT_EXCLUDE_DIRS already takes. tests/test_map_serve.py
# asserts this still equals ScanConfig().include_ext, so the two can never
# silently drift.
ENGINE_DEFAULT_INCLUDE_EXT = langm.ENGINE_DEFAULT_INCLUDE_EXT
# the extra extensions a mapllm run admits beyond the
# shared engine default above: languages with no grammar. A language
# leaves this list for the engine default when it gains a real LangSpec.
# `map`'s and `scan`'s own defaults are unchanged by this list (the
# ENGINE_DEFAULT_INCLUDE_EXT equality pin just above holds them to the
# engine): this list only ever widens a mapllm run's OWN generated product
# config (product_config()/
# write_product_config()/plan()'s own extra_include_ext argument, below),
# never ENGINE_DEFAULT_INCLUDE_EXT itself. sourced from langmirror.py,
# same posture as the admission tuple above.
MAPLLM_EXTRA_INCLUDE_EXT = langm.MAPLLM_EXTRA_INCLUDE_EXT
# the per-file excerpt bounds a mapllm run's generated config sets beside the
# explain capture switch: wider than the engine's default, so a definition deep
# in a long file is still inside the text the explain task can quote. The
# engine records the pair in each run's scan.json.
MAPLLM_CAPTURE_BOUNDS = {"lines": 3000, "chars": 150000}
FAIL_TAIL_CHARS = 1200
DIALECT_FILENAME = "product-dialect.json"
_DIALECT_ROOT_FILES = ("package.json", "requirements.txt", "pyproject.toml")
# the monorepo manifest walk. repo/a/b/c/<manifest> is the deepest
# read (relative depth 3); each KIND is capped independently, not in total.
DIALECT_MANIFEST_DEPTH = 3
DIALECT_MANIFEST_CAP = 20
_DIALECT_DEEP_DIRS = ("supabase",)
DIALECT_DEEP_DIR_DEPTH = 2

# Duplicated BY VALUE from ambitgraph/config.py's default exclude_dirs --
# ambit_map imports no engine code. test_map_serve asserts this tuple still
# equals ScanConfig().exclude_dirs (the test side MAY import the engine), so
# the two copies can never silently drift.
ENGINE_DEFAULT_EXCLUDE_DIRS = (".git", ".ambit", "node_modules", "vendor",
                               "dist", "build", "__pycache__", "venv", ".venv")
PRODUCT_EXTRA_EXCLUDE_DIRS = ("venv", ".venv", ".tox", ".mypy_cache", ".next", ".nuxt", "coverage", "target")
DEFAULT_EXCLUDE_DIRS = ENGINE_DEFAULT_EXCLUDE_DIRS + PRODUCT_EXTRA_EXCLUDE_DIRS

def _is_site_dir(path) -> bool:
    """True when `path` is a Python site directory: getsitepackages()/
    getusersitepackages() (each guarded with getattr -- some interpreters
    lack one or the other) name it, or its last path component is
    "site-packages"/"dist-packages" (matched case-insensitively -- the Path
    equality check just above it already is, on Windows, so the name check
    must not be stricter than the machine it runs on). A package installed
    under a site directory already imports normally there; python_child()
    below reads this to decide whether the child needs any PYTHONPATH help
    at all."""
    resolved = Path(path).resolve()
    site_dirs = []
    get_all = getattr(site, "getsitepackages", None)
    if get_all is not None:
        site_dirs.extend(get_all())
    get_user = getattr(site, "getusersitepackages", None)
    if get_user is not None:
        user_dir = get_user()
        if user_dir:
            site_dirs.append(user_dir)
    for d in site_dirs:
        if resolved == Path(d).resolve():
            return True
    return resolved.name.lower() in ("site-packages", "dist-packages")


# The encoding and error handler of a child's stdin, stdout and stderr, as
# PYTHONIOENCODING spells them. UTF-8 is what every caller decodes the
# child's pipes with; with backslashreplace, no string the child prints can
# raise. A child may set its own error handler over it: the page builder
# keeps this one and writes a lone surrogate (a POSIX file name with
# undecodable bytes) as visible escape text, while the engine's command line
# (the scan, harvest, identity and server children) sets replace and writes
# it as '?'. Only the three standard streams change: files the child opens
# keep their own explicit encodings.
CHILD_STREAM_ENCODING = "utf-8:backslashreplace"


def python_child(module, tail, executable=None):
    """Build the (argv, env) pair a `python -m <module> <tail...>` child is
    spawned with. Guarantees: the child runs with "-P" (the safe-path flag
    -- present on every interpreter this package supports, requires-python
    >= 3.11) so its cwd and script directory are never prepended to
    sys.path ahead of the standard library; and it imports the SAME
    package tree this process is itself running from -- a worktree, a
    checkout, an editable install, or the installed wheel -- never a stray
    copy the child would otherwise pick up from wherever its own cwd
    happens to be.

    root is THIS module's own grandparent directory (ambit_map/orchestrate.py
    -> ambit_map/ -> root/) rather than ambitgraph's, because ambit_map and
    ambitgraph are siblings under one root in every one of those four
    shapes and `import ambitgraph` here is exactly what this package's own
    absolute import wall forbids (tests/test_import_boundaries.py). When
    root is a site directory the sibling package already imports normally
    there, so nothing is added to the caller's PYTHONPATH; only when it is
    not (a worktree or checkout root) does root go on PYTHONPATH, ahead of
    whatever the caller's own environment already carried.

    Either way each relative or empty PYTHONPATH entry the caller carried is
    first made absolute against this process's current folder. Python reads
    such an entry against the folder the interpreter starts in, and the scan
    child starts in the scanned repository, so passed on unchanged it would
    put that repository ahead of the standard library.

    The child's standard streams are set to CHILD_STREAM_ENCODING, over
    whatever the caller's environment names, because every caller reads the
    child's output as UTF-8. Left to the console code page, a child that
    prints a path holding letters the code page lacks dies of
    UnicodeEncodeError after doing its work."""
    argv = [str(executable or sys.executable), "-P", "-m", module, *tail]
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = CHILD_STREAM_ENCODING
    existing = _absolute_pythonpath(env.get("PYTHONPATH"))
    if existing:
        env["PYTHONPATH"] = existing
    root = Path(__file__).resolve().parent.parent
    if not _is_site_dir(root):
        env["PYTHONPATH"] = str(root) + (os.pathsep + existing if existing else "")
    return argv, env


def _absolute_pythonpath(value):
    """Return the PYTHONPATH `value` with each relative or empty entry made
    absolute against this process's current folder, the folder Python itself
    read those entries against when this process started.

    An unset or wholly empty PYTHONPATH adds no folder to the import path,
    so it is returned as it is; an absolute entry is kept as written."""
    if not value:
        return value
    return os.pathsep.join(entry if os.path.isabs(entry) else os.path.abspath(entry)
                           for entry in value.split(os.pathsep))


_SLUG_SAFE = re.compile(r"[^A-Za-z0-9._-]")


# ---------------------------------------------------------------------------
# 1.2 data shapes -- plain classes with __slots__, carriers not behaviour
# ---------------------------------------------------------------------------


class Plan:
    __slots__ = ("repo", "out_dir", "config_path", "generated", "exclude_dirs",
                 "include_ext", "budget", "envelope_warned", "mapllm_stranger_groups")

    def __init__(self, repo, out_dir, config_path, generated, exclude_dirs,
                 include_ext=ENGINE_DEFAULT_INCLUDE_EXT, budget=ENGINE_BUDGET_SECONDS):
        self.repo = repo
        self.out_dir = out_dir
        self.config_path = config_path
        self.generated = generated
        self.exclude_dirs = exclude_dirs
        self.include_ext = tuple(include_ext)
        self.budget = budget
        # Printing ENVELOPE_WARNING on EACH serve-mode rescan would read as
        # a fresh finding every 2s once a watched repo crossed the envelope --
        # it is the same fact restated. A mutable flag on the Plan itself
        # (the ONE object threaded, unchanged, from the boot scan through
        # every MapState.ensure_fresh() rescan) makes
        # "once per orchestrate session" the plan's own session, not a
        # module global that would leak across unrelated Plans/tests: a
        # fresh Plan (a new --once invocation, a new serve boot) always
        # starts False and so always gets its own first warning.
        self.envelope_warned = False
        # mapllm: the (ext, count) pairs for
        # every stranger-language file THIS plan's own repo carries --
        # `ambit mapllm` admits them, `ambit map` does not. () here,
        # unconditionally, exactly like envelope_warned above -- a Plan
        # built by `ambit map` (or by any caller that has never heard of
        # mapllm) never touches this slot again, so its served page
        # carries no stranger-language groups (an empty tuple is falsy).
        # Only
        # ambit_map.mapllm._advance_from ever sets it, once, before its
        # first scan -- read fail-closed by serve.MapState via
        # getattr(plan, "mapllm_stranger_groups", ()), never guessed from
        # scan output.
        self.mapllm_stranger_groups = ()


class ScanResult:
    __slots__ = ("run_dir", "returncode", "seconds", "pruned", "kept", "stdout",
                 "stderr", "files", "census", "exclude_dirs", "fp_before",
                 "preflight_files", "envelope")

    def __init__(self, run_dir, returncode, seconds, pruned, kept, stdout,
                 stderr, files, census, exclude_dirs, fp_before,
                 preflight_files=0, envelope=ENVELOPE_FILES):
        self.run_dir = run_dir
        self.returncode = returncode
        self.seconds = seconds
        self.pruned = pruned
        self.kept = kept
        self.stdout = stdout
        self.stderr = stderr
        self.files = files
        self.census = census
        self.exclude_dirs = exclude_dirs
        self.fp_before = fp_before
        self.preflight_files = preflight_files
        self.envelope = envelope


class ScanFailed(Exception):
    """str(exc) == reg.SCAN_FAILED.format(...) -- the message IS the args[0]
    the base Exception carries; returncode/tail are additional attributes."""

    def __init__(self, message, returncode=None, tail=""):
        super().__init__(message)
        self.returncode = returncode
        self.tail = tail


class ScreenFailed(Exception):
    """str(exc) == reg.SCREEN_FAILED.format(...) -- the message IS the args[0]
    the base Exception carries; returncode/tail are additional attributes.
    The same shape as ScanFailed, so a caller that already reports one engine
    child failing reports this one through the identical path."""

    def __init__(self, message, returncode=None, tail=""):
        super().__init__(message)
        self.returncode = returncode
        self.tail = tail


def screen_title(repo):
    """What the page calls itself: the mapped folder's own name.

    The file travels, so its title is read by someone who may not know where
    it came from -- the folder name is the shortest true answer. A path with
    a trailing separator, or a drive root with no name of its own, falls back
    to the whole path rather than to an empty title."""
    name = Path(str(repo).rstrip("/\\")).name
    return name or str(repo)


# How long the page builder may take to draw one already-scanned run. It
# reads a finished run directory and writes one file, so this is a hang
# guard rather than a work budget -- a run that reaches it is stuck, not slow.
SCREEN_BUDGET_SECONDS = 120


def build_screen(run_dir, out_path, *, title, as_export=False, runner=None,
                 budget=SCREEN_BUDGET_SECONDS):
    """Draw one scan's page and hand back its text.

    The page is drawn by the engine's own page builder, spawned as a child
    exactly as the scan is -- this package never imports the engine, so a
    child process is the only road, and `python_child` is the one place that
    knows how to build the pair a child runs with.

    `as_export` asks for the shape a person keeps: a file that says its
    controls work without a running map. Left off, the builder draws the
    shape a server hands out, which says nothing about files because it is
    not one.

    `runner` replaces subprocess.run for tests, the same injection point the
    scan's own spawn is driven through, so no test here starts a real child.

    Three ways this can fail, and each says what happened rather than
    handing back half a page: the builder exits non-zero, it outruns the
    hang guard above, or it reports success while writing nothing. The last
    one matters most -- an empty file served as a map is a blank screen with
    no explanation anywhere.
    """
    tail_args = ["--run", str(run_dir), "--out", str(out_path), "--title", title]
    if as_export:
        tail_args.append("--export")
    argv, env = python_child("ambitgraph.omniscient_next.standalone", tail_args)
    runner = runner if runner is not None else subprocess.run
    try:
        proc = runner(argv, cwd=None, env=env, capture_output=True, text=True,
                      encoding="utf-8", errors="replace", timeout=budget)
    except subprocess.TimeoutExpired:
        raise ScreenFailed(
            reg.SCREEN_FAILED.format(code="timeout", tail=reg.SCREEN_TIMEOUT),
            returncode=None, tail=reg.SCREEN_TIMEOUT)
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip()[-FAIL_TAIL_CHARS:]
        raise ScreenFailed(
            reg.SCREEN_FAILED.format(code=proc.returncode, tail=tail),
            returncode=proc.returncode, tail=tail)
    page = Path(out_path)
    text = page.read_text(encoding="utf-8") if page.is_file() else ""
    if not text.strip():
        raise ScreenFailed(
            reg.SCREEN_FAILED.format(code=0, tail=reg.SCREEN_EMPTY),
            returncode=0, tail=reg.SCREEN_EMPTY)
    return text


class OutInsideRepo(Exception):
    """str(exc) == reg.OUT_INSIDE_REPO.format(...)."""


# ---------------------------------------------------------------------------
# 1.3 slug + default out dir
# ---------------------------------------------------------------------------


def repo_slug(repo, flavor=None) -> str:
    """<sanitised basename>-<first 8 hex of sha1 of the ABSOLUTE path>,
    plus -<flavor> when `flavor` is given. Two checkouts of the same
    project never collide; the same checkout always lands in the same
    place across runs.

    THE SERVE FLAVOR: `flavor`, when
    truthy (a command name such as "mapllm"), is sanitised the SAME way
    the base name is and appended -- so two DIFFERENT commands mapping
    the SAME repo never land in the same out dir, never share a
    serve.json, and a --stop/--status against one can never touch the
    other's server. `flavor=None` (the default, `ambit map`'s own
    posture) renders the plain <basename>-<hash> slug with no
    suffix."""
    p = Path(repo).resolve()
    base = _SLUG_SAFE.sub("-", p.name) or "repo"
    h = hashlib.sha1(str(p).encode("utf-8")).hexdigest()[:8]
    slug = "{0}-{1}".format(base, h)
    if flavor:
        slug = "{0}-{1}".format(slug, _SLUG_SAFE.sub("-", flavor))
    return slug


def default_out_dir(repo, platform=None, env=None, flavor=None) -> Path:
    """NEVER inside the scanned repo -- the engine refuses that outright
    (ambitgraph/pipeline.py:164-170), and the map must not put its own
    artifacts into the scanned repo. `platform`/`env` are injectable so
    BOTH branches are testable on one machine. `flavor` is threaded to
    repo_slug() unchanged -- see its own docstring (the serve flavor)."""
    platform = sys.platform if platform is None else platform
    env = os.environ if env is None else env
    slug = repo_slug(repo, flavor=flavor)
    if platform == "win32":
        base = env.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "AmbitGraph" / slug
    return Path.home() / ".local" / "share" / "ambitgraph" / slug


# ---------------------------------------------------------------------------
# 1.4 plan -- the refusal happens here, before anything is spawned
# ---------------------------------------------------------------------------


def plan(repo, out=None, config=None, budget=ENGINE_BUDGET_SECONDS, flavor=None,
        extra_include_ext=(), explain_capture=False) -> Plan:
    """`flavor` (the serve flavor) only
    ever affects the COMPUTED default out dir -- an explicit `out` is
    always honoured VERBATIM, so a caller who
    names --out gets exactly what they typed regardless of flavor.
    `flavor=None` (the default, `ambit map`'s own posture) computes the
    unflavored default out dir.

    `extra_include_ext` (the mapllm admission widening): threaded ONLY to the
    GENERATED product config -- a caller-supplied `config` stays VERBATIM
    below, so this can never silently rewrite a
    config the caller already controls. `extra_include_ext=()` (the
    default, `ambit map`'s own posture) widens nothing -- see
    product_config()'s own docstring for
    what a non-empty value does.

    `explain_capture` (the mapllm explain stage): threaded, like
    extra_include_ext, ONLY to the generated product config -- a
    caller-supplied `config` is never rewritten. False (the default) leaves
    the generated config without it."""
    repo_p = Path(repo).resolve()
    out_p = Path(out).resolve() if out else default_out_dir(repo_p, flavor=flavor)
    # duplicated BY VALUE from ambitgraph/pipeline.py:164-170 -- refuse HERE so
    # the customer gets our plain words instead of a subprocess exit 2.
    if out_p == repo_p or out_p.is_relative_to(repo_p):
        raise OutInsideRepo(reg.OUT_INSIDE_REPO.format(out=out_p, repo=repo_p))
    out_p.mkdir(parents=True, exist_ok=True)
    if config:
        cfg_path, generated = Path(config), False  # VERBATIM, untouched
    else:
        cfg_path, generated = write_product_config(
            out_p, extra_include_ext, explain_capture), True
    return Plan(repo_p, out_p, cfg_path, generated,
                _exclude_dirs_from_config(cfg_path, generated),
                _include_ext_from_config(cfg_path, generated, extra_include_ext),
                budget)


# ---------------------------------------------------------------------------
# 1.5 the generated product config
# ---------------------------------------------------------------------------


def product_config(extra_include_ext=(), explain_capture=False) -> dict:
    """ONLY the keys we override. ScanConfig.load (config.py:114-127) starts
    from every engine default and applies just what the file names, so one
    key here IS 'the engine's defaults plus ours'.

    `extra_include_ext` (the mapllm admission widening): when non-empty, ALSO
    names "include_ext" explicitly, as the engine's own default list
    (ENGINE_DEFAULT_INCLUDE_EXT) plus this one -- so ScanConfig.load
    widens the admitted extensions for THIS generated config alone.
    Empty (the `map`/`scan` default) -> the returned dict names no
    "include_ext", so the engine's own default applies;
    ENGINE_DEFAULT_INCLUDE_EXT itself is never touched.

    `explain_capture` (the mapllm explain stage): when True, ALSO turns the
    engine's `explain_capture` on with MAPLLM_CAPTURE_BOUNDS, so the scan keeps
    each file's text and pauses for the explain stage. False adds nothing."""
    cfg = {"exclude_dirs": list(DEFAULT_EXCLUDE_DIRS)}
    if extra_include_ext:
        cfg["include_ext"] = list(ENGINE_DEFAULT_INCLUDE_EXT) + list(extra_include_ext)
    if explain_capture:
        cfg["explain_capture"] = True
        # a fresh copy each call, so no caller can edit the shared bounds
        cfg["capture_bounds"] = dict(MAPLLM_CAPTURE_BOUNDS)
    return cfg


def write_product_config(out_dir, extra_include_ext=(), explain_capture=False) -> Path:
    """Written into the OUT dir, never the repo -- the map writes nothing
    into the code it reads. Overwritten each plan() so a version bump of the
    exclusion list reaches an existing install. `extra_include_ext` and
    `explain_capture` are threaded straight through to product_config() --
    see its own docstring."""
    p = Path(out_dir) / CONFIG_FILENAME
    p.write_text(json.dumps(product_config(extra_include_ext, explain_capture),
                            indent=1) + "\n",
                  encoding="utf-8", newline="\n")
    return p


def _exclude_dirs_from_config(cfg_path, generated) -> tuple:
    """Best knowledge BEFORE a scan has recorded its own scan.json.
    generated -> ours. A customer JSON -> its own exclude_dirs if it names
    them, else the engine defaults (which .load will apply). A YAML or
    unreadable config -> the engine defaults, honestly conservative: after
    the first scan run_scan() replaces this with scan.json's recorded truth,
    so a YAML customer is never watched with the wrong set for more
    than the boot scan."""
    if generated:
        return DEFAULT_EXCLUDE_DIRS
    try:
        if Path(cfg_path).suffix.lower() not in (".json",):
            return ENGINE_DEFAULT_EXCLUDE_DIRS
        data = json.loads(Path(cfg_path).read_text(encoding="utf-8"))
        ed = data.get("exclude_dirs") if isinstance(data, dict) else None
        if isinstance(ed, list) and ed:
            return tuple(ed)
    except Exception:
        pass
    return ENGINE_DEFAULT_EXCLUDE_DIRS


def _include_ext_from_config(cfg_path, generated, extra_include_ext=()) -> tuple:
    """The extension set the scan will actually read, best knowledge BEFORE
    a scan. generated -> the engine defaults (our generated config overrides
    only exclude_dirs, so ScanConfig.load leaves include_ext at its own
    defaults) PLUS `extra_include_ext` (the mapllm admission widening: the SAME
    widening write_product_config() already put on disk for a generated
    config, mirrored here so Plan.include_ext -- what preflight counting
    reads -- never disagrees with the file the scan will actually load).
    A customer JSON -> its own include_ext when it names one, else the
    engine defaults (a customer config is never widened by
    extra_include_ext -- see plan()'s own docstring). A YAML or unreadable
    config -> the engine defaults, honestly conservative -- this feeds a
    WARNING, never a refusal and never a number the map claims to have
    read."""
    if generated:
        return tuple(ENGINE_DEFAULT_INCLUDE_EXT) + tuple(extra_include_ext)
    try:
        if Path(cfg_path).suffix.lower() not in (".json",):
            return ENGINE_DEFAULT_INCLUDE_EXT
        data = json.loads(Path(cfg_path).read_text(encoding="utf-8"))
        ie = data.get("include_ext") if isinstance(data, dict) else None
        if isinstance(ie, list) and ie:
            return tuple(ie)
    except Exception:
        pass
    return ENGINE_DEFAULT_INCLUDE_EXT


# ---------------------------------------------------------------------------
# 1.6 the engine subprocess
# ---------------------------------------------------------------------------


def new_run_dir(out_dir, now=None) -> Path:
    """<out>/run-YYYYMMDDTHHMMSSZ/. A same-second collision (two --once runs,
    a fast manual rerun) appends -2, -3, ... -- the stamp format sorts
    lexicographically in chronological order, and the suffix sorts after its
    own base, so prune_runs' name sort stays correct."""
    out_dir = Path(out_dir)
    dt = now if now is not None else datetime.now(timezone.utc)
    stamp = dt.strftime(RUN_STAMP_FMT)
    base = out_dir / (RUN_PREFIX + stamp)
    if not base.exists():
        return base
    i = 2
    while True:
        candidate = out_dir / "{0}{1}-{2}".format(RUN_PREFIX, stamp, i)
        if not candidate.exists():
            return candidate
        i += 1


def _tail(proc) -> str:
    """prefer stderr, fall back to stdout (ambitgraph/cli.py's _cmd_scan
    prints its `error: {e}` failures to STDOUT), last FAIL_TAIL_CHARS
    characters, rstripped."""
    text = proc.stderr if proc.stderr else proc.stdout
    text = text or ""
    return text[-FAIL_TAIL_CHARS:].rstrip()


def _budget_text(seconds) -> str:
    """600 -> '600', 3600 -> '3600', 0.01 -> '0.01'. Never '600.0'."""
    return "%g" % float(seconds)


def estimated_seconds(n) -> int:
    """What n files cost at the DECLARED rate, whole seconds.

    Honest about what it is: not a prediction and not a measurement, but an
    upper bound. The rate is a ceiling declared at or above every reading in
    the set beside the constant, on one repository and one machine, so a real
    run should come in at or under this and the word "about" carries the
    rest. Over-quoting here costs a reader nothing; under-quoting is the
    defect the whole arrangement exists to prevent.
    """
    return int(round(n * MEASURED_SECONDS_PER_FILE))


def run_scan(plan, port_unused=None, timeout=None, run_dir=None) -> ScanResult:
    """`run_dir` (the mapllm resume path): when
    given, this call resumes an EXISTING run directory this same Plan
    already scanned into, instead of allocating a fresh one -- the
    pipeline's own resumable state machine (ambitgraph.pipeline.advance)
    picks up exactly where it left off there, the identical mechanism a
    direct `ambitgraph scan --out <same dir>` re-invocation uses.
    `run_dir=None` (the default, `ambit map`'s own
    posture) allocates a freshly rotated run-* directory via
    new_run_dir()."""
    from . import serve as _serve  # lazy: see the module docstring
    budget = plan.budget if timeout is None else timeout
    fp_before = _serve.fingerprint(plan.repo, plan.exclude_dirs)  # BEFORE the read
    # THE PRE-FLIGHT CENSUS. No second walk: fp_before is already a walk of
    # this repo pruned by exactly the exclusion set the scan will use, so the
    # eligible count is a filter over a set we hold, not another os.walk.
    pre_files = preflight_count(fp_before, plan.include_ext)
    if pre_files > ENVELOPE_FILES and not plan.envelope_warned:
        # NEVER a refusal. The customer is told, in plain words, before the
        # wait starts, and the scan proceeds. ONCE PER SESSION:
        # plan.envelope_warned is the same Plan object every rescan in this
        # serve session shares (serve.py's MapState.ensure_fresh() calls
        # run_scan(self.plan) unchanged), so this fires on the boot scan --
        # and on every --once invocation, which only ever calls run_scan
        # once -- and stays silent on every later rescan of the same session.
        # inflect_counts resolves the template's file(s) marker against the
        # count, as greeting() does for the greeting.
        print(reg.inflect_counts(reg.ENVELOPE_WARNING.format(
            n=pre_files, env=ENVELOPE_FILES, est=estimated_seconds(pre_files))))
        plan.envelope_warned = True
    resuming = run_dir is not None
    run_dir = Path(run_dir) if resuming else new_run_dir(plan.out_dir)
    # plan.repo and run_dir are already absolute here -- plan() resolves
    # repo_p before building the Plan, and run_dir descends from
    # plan.out_dir, which plan() resolves the same way. plan.config_path is
    # the one exception: plan() keeps a customer-supplied config VERBATIM,
    # untouched, so it may still be relative -- resolved here, in the
    # PARENT, whose cwd is the one the user's own relative path was typed
    # against (the child's cwd is about to become the repo, per `scan_cwd`
    # below, so a relative --config passed through unresolved would resolve
    # against the wrong directory once it reaches the child).
    config_arg = str(Path(plan.config_path).resolve()) if plan.config_path else None
    tail = ["scan", str(plan.repo), "--out", str(run_dir)]
    if config_arg:
        tail += ["--config", config_arg]
    argv, env = python_child("ambitgraph", tail)
    # A missing repo (a typo'd path) must never raise before the child even
    # starts -- subprocess.run's own cwd check would beat ScanFailed to it
    # and hand the customer a raw traceback instead of the engine's own
    # honest "error:" tail. Falling back to None runs the child in the
    # PARENT's own cwd (the directory the user's shell already stands in --
    # their choice, not ours) and the engine itself reports the missing
    # repository in its own words, through the same ScanFailed path a real
    # scan failure already takes.
    scan_cwd = str(plan.repo) if Path(plan.repo).is_dir() else None
    t0 = time.monotonic()
    try:
        proc = subprocess.run(argv, cwd=scan_cwd, env=env, capture_output=True,
                               text=True, encoding="utf-8", errors="replace",
                               timeout=budget)
    except subprocess.TimeoutExpired:
        # The engine outran its DECLARED budget. Two things must be true from
        # here: the customer never sees a traceback, and the half-written run
        # dir is never served as a map. Becoming ScanFailed means every caller
        # that already handles an engine failure -- cli's exit 2, serve's
        # stale-banner path -- handles this one identically, with no new
        # except clause anywhere.
        #
        # A RESUMED run_dir is never removed here: it already
        # carries earlier stages' harvested results, the exact state the
        # conductor's next attempt needs to resume from -- deleting it on a
        # timeout would destroy real, already-harvested work, not an
        # abandoned half-write.
        if not resuming:
            shutil.rmtree(run_dir, ignore_errors=True)
        # See reg.SCAN_TIMED_OUT_TAIL_RETRY/_AT_MAX: the tail names no flag
        # (some entrances, e.g. the engine seam, have none) and instead
        # tells the truth about whether a bigger budget is even on offer.
        stop_tail = (reg.SCAN_TIMED_OUT_TAIL_AT_MAX if budget >= PATIENCE_BUDGET_SECONDS
                     else reg.SCAN_TIMED_OUT_TAIL_RETRY)
        # the middle clause asserts a SIZE cause ("the map is
        # timed for about {env} of them") only above the envelope -- a
        # 9-file repo that outran a deliberately tiny --config budget is
        # not slow BECAUSE it is large. At or below the envelope the
        # sentence names just the file count it actually knows. Its file(s)
        # marker is resolved against that count by inflect_counts.
        stop_clause = reg.inflect_counts(
            reg.SCAN_TIMED_OUT_SIZE_CLAUSE.format(n=pre_files, env=ENVELOPE_FILES)
            if pre_files > ENVELOPE_FILES
            else reg.SCAN_TIMED_OUT_PLAIN_CLAUSE.format(n=pre_files))
        raise ScanFailed(reg.SCAN_TIMED_OUT.format(t=_budget_text(budget),
                                                    clause=stop_clause,
                                                    tail=stop_tail),
                          returncode=None, tail="")
    seconds = time.monotonic() - t0
    if proc.returncode not in (0, 3):
        raise ScanFailed(reg.SCAN_FAILED.format(repo=plan.repo,
                          code=proc.returncode, tail=_tail(proc)),
                          returncode=proc.returncode, tail=_tail(proc))
    # A resumed run_dir is not a NEW run entering the out dir's rotation --
    # pruning (and the "runs kept/deleted" bookkeeping it feeds) applies
    # only to `ambit map`'s own fresh-run-every-poll posture.
    pruned = () if resuming else prune_runs(plan.out_dir)
    files, census_text = census(run_dir)
    return ScanResult(run_dir, proc.returncode, seconds, tuple(pruned),
                       KEEP_RUNS, proc.stdout, proc.stderr, files, census_text,
                       read_exclude_dirs(run_dir, plan.exclude_dirs), fp_before,
                       pre_files, ENVELOPE_FILES)


# ---------------------------------------------------------------------------
# 1.7 census / exclude readback / rotation
# ---------------------------------------------------------------------------


def _rank_extensions(paths):
    """(files, text) over a list of relative POSIX paths. The ONE place an
    extension census is ranked and worded -- census() (post-scan, over the
    scan's own manifest) and preflight_count() (pre-scan, over the
    fingerprint) both come through here, so the two can never word the same
    fact two ways.

    When categories are cut, CENSUS_MORE carries its own
    CENSUS_JOIN separator (so it is appended directly, never prepended with
    a second one) and names both the residual FILE count -- total minus the
    sum of the top CENSUS_TOP shown -- and the category count cut, so the
    four named counts plus the residual always sum to the total, with no
    subtraction left to the reader. Its file(s) and extension(s) markers are
    resolved against their own counts by inflect_counts, so the census
    reads "+1 file in 1 more extension" wherever it is shown."""
    counts = {}
    for p in paths:
        ext = Path(p).suffix.lower()
        counts[ext] = counts.get(ext, 0) + 1
    if not counts:
        return (0, reg.CENSUS_NONE)
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    top = ranked[:CENSUS_TOP]
    text = reg.CENSUS_JOIN.join("{0} {1}".format(n, ext) for ext, n in top)
    cut = len(ranked) - len(top)
    if cut > 0:
        residual_files = len(paths) - sum(n for _ext, n in top)
        text += reg.inflect_counts(reg.CENSUS_MORE.format(f=residual_files, k=cut))
    return (len(paths), text)


def census(run_dir):
    """(files, text) over the scan's OWN manifest -- inventory.py:260-262
    writes <run>/inventory.json {"manifest":[{"path",...},...]}, so this is
    REUSE of the manifest-eligible walk, not a second walk with a duplicated
    include_ext list. Extensions are Path(entry["path"]).suffix.lower();
    the top CENSUS_TOP by (-count, ext) join with reg.CENSUS_JOIN as
    "<count> <ext>". Unreadable/absent inventory -> (0, reg.CENSUS_NONE)."""
    inv_path = Path(run_dir) / "inventory.json"
    try:
        data = json.loads(inv_path.read_text(encoding="utf-8"))
        manifest = data.get("manifest")
        if not isinstance(manifest, list):
            raise ValueError("no manifest")
    except Exception:
        return (0, reg.CENSUS_NONE)

    paths = [e["path"] for e in manifest if isinstance(e, dict) and isinstance(e.get("path"), str)]
    return _rank_extensions(paths)


def preflight_count(fp, include_ext) -> int:
    """How many files this scan is ELIGIBLE to read, counted BEFORE the
    engine is spawned, over the fingerprint set run_scan already took --
    one walk, two uses, never a second os.walk of the scanned repo.

    fp is serve.fingerprint()'s frozenset of (relpath, size, mtime_ns),
    already pruned by the SAME exclude_dirs the scan will use (the rule
    ambitgraph/inventory.py:278 applies to the manifest).

    HONESTLY AN UPPER BOUND: the engine additionally drops files by
    exclude_globs, max_file_bytes, skip_minified, redact_secret_files and a
    non-empty include_globs. None of those are applied here. This number
    feeds a WARNING and a stop sentence, never a claim about what was read
    -- every count the map claims to have READ still comes from census(),
    over the scan's own manifest."""
    exts = {str(e).lower() for e in (include_ext or ())}
    return sum(1 for rel, _size, _mtime in fp if Path(rel).suffix.lower() in exts)


def envelope_of(result):
    """The (n, env, secs) triple the page needs when this scan's repository
    was above the envelope, else None. Pure over its argument, no clock --
    the seconds are the scan's own measured seconds, formatted the one way
    greeting() already formats them. Lives here rather than in serve.py so
    it is testable without ever binding a socket."""
    if result.preflight_files > result.envelope:
        return (result.preflight_files, result.envelope, "%.1f" % result.seconds)
    return None


def read_exclude_dirs(run_dir, fallback) -> tuple:
    """<run>/scan.json["config"]["exclude_dirs"] -- the set the scan ACTUALLY
    used (pipeline.py:174 records it), whatever the config's format. This is
    what makes the fingerprint walk provably the same watch as the read."""
    try:
        data = json.loads((Path(run_dir) / "scan.json").read_text(encoding="utf-8"))
        cfg = data.get("config")
        ed = cfg.get("exclude_dirs") if isinstance(cfg, dict) else None
        if isinstance(ed, list):
            return tuple(ed)
    except Exception:
        pass
    return tuple(fallback)


def prune_runs(out_dir, keep=KEEP_RUNS) -> list:
    """Keep the newest `keep` run-* dirs by descending NAME sort, shutil.rmtree
    the rest. Returns the deleted names, newest-first. A dir that will not
    delete (a file open on Windows) is skipped and NOT reported as pruned --
    a prune note must never claim a deletion that did not happen."""
    out_dir = Path(out_dir)
    if not out_dir.is_dir():
        return []
    runs = sorted((p for p in out_dir.iterdir() if p.is_dir() and p.name.startswith(RUN_PREFIX)),
                  key=lambda p: p.name, reverse=True)
    to_delete = runs[keep:]
    deleted = []
    for p in to_delete:
        try:
            shutil.rmtree(p)
            deleted.append(p.name)
        except OSError:
            continue
    return deleted


# ---------------------------------------------------------------------------
# 1.8 greeting -- pure over its arguments, no clock, no port lookup
# ---------------------------------------------------------------------------


def greeting(result, model, port=None) -> str:
    """reg.GREETING once, brand named ONCE. units/tables come from the loaded
    model (len(model.units) / len(model.tables)); a DamagedRun renders 0/0.
    Seconds are formatted '%.1f'. The greeting never mentions scans kept or
    deleted, and never a path of the user's -- housekeeping stays silent.

    port=None (the --once path's ONLY legal call shape here: no socket was
    ever bound) selects reg.GREETING_ONCE, which carries no URL clause --
    printing a live http://127.0.0.1:{port} address for a server that was
    never started contradicts the very next line printed (reg.ONCE_WROTE:
    'nothing was served'). Every OTHER caller passes the server's own
    bound_port, and gets reg.GREETING with the URL clause."""
    units = len(model.units) if hasattr(model, "units") else 0
    tables = len(model.tables) if hasattr(model, "tables") else 0
    if port is None:
        line = reg.GREETING_ONCE.format(files=result.files, census=result.census,
                                          secs="%.1f" % result.seconds,
                                          units=units, tables=tables)
        # --once writes the Library document only (the graph
        # screen needs the server) -- named on the greeting line itself.
        line += reg.ONCE_GRAPH_NOTE
    else:
        line = reg.GREETING.format(files=result.files, census=result.census,
                                    secs="%.1f" % result.seconds,
                                    units=units, tables=tables, port=port)
    # The size envelope is DECLARED, not implied: a repository above it gets
    # told so on the same breath that reports the map, not only when
    # something goes wrong. Its own line -- the greeting sentence itself
    # stays byte-frozen.
    if result.preflight_files > result.envelope:
        line += "\n" + reg.ENVELOPE_CLAUSE.format(n=result.preflight_files,
                                                    env=result.envelope)
    # the greeting is customer voice too -- it is the LAST thing a
    # `--once` reader sees and it never passes through ob.document(), so
    # the one funnel does not cover it. Same resolver, so the terminal and
    # the page cannot disagree about how to spell a count.
    return reg.inflect_counts(line)


# ---------------------------------------------------------------------------
# 1.9 bootstrap + browser
# ---------------------------------------------------------------------------


def finish_run(plan, result, model):
    """The last step of every scan, whichever command asked for it: run the
    dialect packs so the run carries their facts, and hand back the pair the
    caller already had.

    Steps: skip the packs when the model did not load (there is nothing for
    them to attach facts to, and the caller is about to report the damage),
    otherwise run them, which writes the report beside the run; then return
    (result, model) unchanged.

    EVERY finished run passes through here so that the facts exist for every
    reader, whichever command drew the map. The run written by `--once` --
    the file a person sends to someone else -- carries them as the served run
    does, so the same file is never sorted into a different family depending
    on which command drew the map.
    """
    if getattr(model, "ok", True):
        run_dialects(plan, result, model)
    return result, model


def bootstrap(plan):
    """Scan the repository, load the run, and finish it: -> (result, model)."""
    result = run_scan(plan)
    model = load.load_run(result.run_dir)
    return finish_run(plan, result, model)


def open_browser(url, enabled):
    """webbrowser.open(url) only when `enabled`. The flag is threaded from
    cli (`not args.no_open`) and is passed False by EVERY test -- no test may
    ever open a browser, and no test monkeypatches webbrowser to achieve it.

    AMBIT_NO_BROWSER=1 in the environment is a SECOND, independent gate,
    checked here because this is the one seam every browser-opening path in
    ambit_map already goes through (cmd_map's default path after launch,
    --foreground's serve(), and re-attach) -- no other call to webbrowser
    exists anywhere in ambit_map or ambitgraph. Set by an
    unattended runner (an acceptance script, CI) that must never pop a
    window on someone's desktop even though it deliberately runs the
    stranger's own bare command (no --no-open) -- `enabled` stays
    whatever the caller computed; this checks the environment ITSELF, so
    the caller's own --no-open logic is untouched and unaware of it.
    Prints nothing new either way -- the env var changes what happens, not
    what is said."""
    if enabled and os.environ.get("AMBIT_NO_BROWSER") != "1":
        webbrowser.open(url)


# ---------------------------------------------------------------------------
# 1.10 Dialect packs -- probe the repo, run the packs, persist, read back
# The model is loaded only AFTER a scan (bootstrap()/serve.py), so
# packs never run inside run_scan() itself -- there is no model there yet.
# ---------------------------------------------------------------------------


def _deep_has_dirs(repo, immediate, ex):
    """Immediate child dir names, minus `ex`, PLUS "{parent}/{name}" for
    each surviving immediate child's own child whose name is in
    _DIALECT_DEEP_DIRS (depth <= DIALECT_DEEP_DIR_DEPTH). OSError at any
    level contributes nothing from that level and never raises."""
    out = set(immediate)
    for parent in immediate:
        try:
            for p in (repo / parent).iterdir():
                if p.is_dir() and p.name in _DIALECT_DEEP_DIRS:
                    out.add("{0}/{1}".format(parent, p.name))
        except OSError:
            continue
    return out


def _read_manifest(path):
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def build_probe(repo, exclude_dirs=(), notes_out=None) -> dcontract.Probe:
    """The orchestrator builds the probe; packs never touch the disk.

    Root reads (package.json/requirements.txt/pyproject.toml at the repo
    ROOT) fill the three root fields. has_dirs is the NAMES
    of the repo's immediate child directories, minus exclude_dirs, plus
    any '{child}/supabase' found one level deeper.

    Additionally walks the repo (pruned at DIALECT_MANIFEST_DEPTH and by
    the SAME exclusion set has_dirs uses) collecting every package.json /
    requirements.txt / pyproject.toml it finds -- root included -- as
    (rel_path, text) pairs, sorted (slash-count, path) so the root file is
    always first and depth ties break alphabetically. Each kind is capped
    at DIALECT_MANIFEST_CAP entries after sorting.

    `notes_out`, when a list is passed, receives every honesty sentence
    the WALK itself owes (today: the per-kind cap note). Never raises."""
    repo = Path(repo)

    package_json, requirements, pyproject = (_read_manifest(repo / n) for n in _DIALECT_ROOT_FILES)

    ex = set(exclude_dirs or ())
    try:
        immediate = frozenset(p.name for p in repo.iterdir()
                               if p.is_dir() and p.name not in ex)
    except OSError:
        immediate = frozenset()
    has_dirs = frozenset(_deep_has_dirs(repo, immediate, ex))

    collected = {"package.json": [], "requirements.txt": [], "pyproject.toml": []}
    try:
        for dirpath, dirnames, filenames in os.walk(repo):
            rel_dir = os.path.relpath(dirpath, repo)
            depth = 0 if rel_dir == "." else rel_dir.replace("\\", "/").count("/") + 1
            if depth >= DIALECT_MANIFEST_DEPTH:
                dirnames[:] = []
            else:
                dirnames[:] = [d for d in dirnames if d not in ex]
            for fname in filenames:
                if fname not in collected:
                    continue
                fpath = Path(dirpath) / fname
                text = _read_manifest(fpath)
                if text is None:
                    continue
                rel_path = fpath.relative_to(repo).as_posix()
                collected[fname].append((rel_path, text))
    except OSError:
        pass

    def _order(rows):
        return tuple(sorted(rows, key=lambda pt: (pt[0].count("/"), pt[0])))

    capped_notes = []
    for kind, rows in collected.items():
        ordered = _order(rows)
        if len(ordered) > DIALECT_MANIFEST_CAP:
            capped_notes.append(reg.DIALECT_MANIFEST_CAP_NOTE.format(
                cap=DIALECT_MANIFEST_CAP, kind=kind))
        collected[kind] = ordered[:DIALECT_MANIFEST_CAP]

    if notes_out is not None:
        notes_out.extend(capped_notes)

    return dcontract.Probe(package_json=package_json, requirements=requirements,
                            pyproject=pyproject, has_dirs=has_dirs,
                            package_jsons=collected["package.json"],
                            requirements_txts=collected["requirements.txt"],
                            pyprojects=collected["pyproject.toml"])


def dialect_files(run_dir, repo):
    """A FRESH generator of (uid, text) over <run>/inventory.json's
    manifest -- the scan's OWN eligible file list, i.e. exactly the uids
    the model carries. REUSE of census()'s manifest read, not a second
    walk. utf-8 with errors="replace"; a file that will not read is
    skipped. Called ONCE PER PACK, because a generator is consumed once
    -- `dialect_files` itself is a plain function, so calling it again
    hands back a brand new generator."""
    def _gen():
        inv_path = Path(run_dir) / "inventory.json"
        try:
            data = json.loads(inv_path.read_text(encoding="utf-8"))
            manifest = data.get("manifest")
        except Exception:
            manifest = None
        if not isinstance(manifest, list):
            return
        repo_p = Path(repo)
        for entry in manifest:
            if not isinstance(entry, dict):
                continue
            p = entry.get("path")
            if not isinstance(p, str):
                continue
            try:
                text = (repo_p / p).read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            yield (p, text)
    return _gen()


def _dirname_of(manifest_path):
    """POSIX dirname of a manifest's own rel_path -- "" (repo root) for a
    root-level manifest (no "/" in the path)."""
    i = manifest_path.rfind("/")
    return manifest_path[:i] if i != -1 else ""


def _pack_trigger_dirs(pack, probe):
    """The set of directories this pack's detection can be honestly
    attributed to.

    "" (the repo root) exactly when the repo-WIDE `has_dirs` signal alone
    already satisfies detect() -- a directory-name check (e.g. a bare
    `supabase/` folder) is a structural fact about the whole repo, never
    about one manifest's own subtree, so it can never be narrowed. When
    root wins, every OTHER manifest is skipped: "" already means "the
    whole repo", so nothing finer can add to it.

    Otherwise, the dirname of every manifest that, ALONE (probed with NO
    directory signal at all), already satisfies detect() -- built with
    dcontract.probe_for_one_manifest so this function never needs to know
    WHAT a pack actually checks, only that calling its own detect() on a
    single-manifest Probe answers the question honestly. A repo whose
    root manifest itself declares the dependency (the common single-
    project case) always lands on dirname("requirements.txt") == "" and
    therefore stays whole-repo scoped.

    Never raises: a pack whose detect() cannot handle a pared-down Probe
    shape contributes nothing from that probe rather than crashing the
    walk -- the real, full-probe detect() call already ran cleanly, or
    this pack would not be here to be scoped at all."""
    try:
        dirs_only = dcontract.Probe(has_dirs=probe.has_dirs)
        if pack.detect(dirs_only):
            return {""}
    except Exception:
        pass

    dirs = set()
    for kind in dcontract.MANIFEST_KINDS:
        for path, text in dcontract.probe_manifests(probe, kind):
            try:
                mini = dcontract.probe_for_one_manifest(kind, path, text)
                if pack.detect(mini):
                    dirs.add(_dirname_of(path))
            except Exception:
                continue
    return dirs


def _scoped_dialect_files(run_dir, repo, trigger_dirs):
    """dialect_files(), filtered to uids inside one of `trigger_dirs` --
    unfiltered (the ENTIRE stream, unchanged) when "" (the repo root) is
    among them, since a root trigger means the whole repo already earned
    its scope. Scoping the files a pack's extract() ever sees to the
    subtree(s) that actually declared its dependency is what stops a
    library repo's own test suite (which never declares a dependency on
    itself) from being read as product code that happens to share the
    same decorator syntax."""
    files = dialect_files(run_dir, repo)
    if "" in trigger_dirs:
        return files
    prefixes = tuple(d + "/" for d in trigger_dirs)
    if not prefixes:
        return files  # defensive: detected=True with no attributable dir -> fail open, unscoped

    def _gen():
        for uid, text in files:
            if uid.startswith(prefixes):
                yield (uid, text)
    return _gen()


def run_dialects(plan, result, model) -> dcontract.DialectReport:
    """detect -> extract -> write -> read back. NEVER RAISES. The served
    page is rendered from the persisted artifact (step 6 below reads back
    what step 5 just wrote), so the fail-closed reader (read_dialects) is
    on the hot path and not decoration."""
    walk_notes = []
    try:
        probe = build_probe(plan.repo, result.exclude_dirs, notes_out=walk_notes)
    except Exception:
        probe = dcontract.Probe()
        walk_notes = []

    try:
        notes = dcontract.dedup_notes(tuple(walk_notes) + dcontract.probe_notes(probe))
    except Exception:
        notes = ()

    try:
        manifests = dcontract.probe_manifest_paths(probe)
    except Exception:
        manifests = ()

    pack_runs = []
    facts_list = []
    detected_packs = []
    try:
        packs = dcontract.all_packs()
    except Exception:
        packs = ()

    for pack in packs:
        try:
            detected = bool(pack.detect(probe))
        except Exception as exc:
            pack_runs.append(dcontract.PackRun(name=pack.name, version=pack.version,
                                                detected=False, failed=True, error=str(exc)))
            continue
        if not detected:
            pack_runs.append(dcontract.PackRun(name=pack.name, version=pack.version,
                                                detected=False))
            continue
        detected_packs.append(pack)
        try:
            trigger_dirs = _pack_trigger_dirs(pack, probe) or {""}
            files = _scoped_dialect_files(result.run_dir, plan.repo, trigger_dirs)
            facts = pack.extract(files, model)
        except Exception as exc:
            pack_runs.append(dcontract.PackRun(name=pack.name, version=pack.version,
                                                detected=True, failed=True, error=str(exc)))
            continue
        pack_runs.append(dcontract.PackRun(name=pack.name, version=pack.version, detected=True))
        facts_list.append(facts)

    pack_runs = tuple(sorted(pack_runs, key=lambda p: p.name))
    facts_list = tuple(sorted(facts_list, key=lambda f: f.pack))
    # resolved from the packs that DETECTED (a pack that did not
    # detect declares nothing about this repo) -- real uids, so graph.py's
    # default_seed never pattern-matches anything, only checks membership.
    try:
        entry_points = dcontract.resolve_entry_points(detected_packs, model)
    except Exception:
        entry_points = ()
    # the ORM-DISCLOSURE trigger, run-derived --
    # every manifest dependency this run's own probe read (js + py planes),
    # intersected against the ENUMERATED ORM set (reg.ORM_DEPS_ENUM,
    # exact-name membership, never substring).
    try:
        dep_names = dcontract.probe_js_deps(probe) | dcontract.probe_py_deps(probe)
        orm_deps = tuple(sorted(dep_names & reg.ORM_DEPS_ENUM))
    except Exception:
        orm_deps = ()
    report = dcontract.DialectReport(packs=pack_runs, facts=facts_list, notes=notes,
                                      manifests=manifests, entry_points=entry_points,
                                      orm_deps=orm_deps)

    try:
        generated_at = model.coverage.symbols_generated_at or ""
    except Exception:
        generated_at = ""

    dialect_write_ok = True
    try:
        payload = dcontract.report_to_json(report, generated_at)
        text = json.dumps(payload, indent=1, sort_keys=True, ensure_ascii=False) + "\n"
        out_path = Path(result.run_dir) / DIALECT_FILENAME
        out_path.write_text(text, encoding="utf-8", newline="\n")
    except Exception:
        dialect_write_ok = False

    # dialects_report: read back what was just written when the write
    # actually succeeded (the hot-path fail-closed reader); otherwise fall
    # back to the in-memory `report` this run already computed -- there is
    # no persisted file to read back, but the report itself is still real.
    dialects_report = read_dialects(result.run_dir) if dialect_write_ok else report
    return dialects_report


def read_dialects(run_dir) -> dcontract.DialectReport:
    """Read <run>/product-dialect.json -> dcontract.report_from_json.
    Absent / unreadable / non-JSON / wrong v -> DialectReport() (silent):
    the universal-only page, complete. Never raises."""
    try:
        p = Path(run_dir) / DIALECT_FILENAME
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return dcontract.DialectReport()
    return dcontract.report_from_json(data)
