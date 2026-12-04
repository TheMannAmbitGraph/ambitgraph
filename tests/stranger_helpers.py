"""Shared helpers for judging a build from the stranger's chair.

IN PLAIN WORDS: two harnesses need the identical guarantees — that a "clean"
machine really is clean, and that no map the run started is left running after —
so the guarantees live in one place instead of two.

ORIGIN. Everything above the marked line is copied from the stranger
harness's frozen script, its code extracted by the AST rather than by eye;
the extraction refuses to run unless the source's sha256 is the pinned one,
and the pin names a frozen copy because a hash of a file that can still be
saved over certifies its bytes only at the instant of reading:

  sha256  : f1dc6e2e22f15b061fff39fe0618acbcf49eade3880cd8ecbc6d29aa2afc6886

WHAT CAME ACROSS: three constants and twelve functions — the clean-environment
pair, and the process census with every helper it transitively needs. The list
was computed by closing over the call graph rather than written by hand,
because a hand-listed set of dependencies goes stale exactly where the new work
happened.

  PY_NAMES, SHELL_RUN_FLAGS, SHELL_WRAPPERS
  _norm, folders_of_ours_in, our_folders_on_path
  is_ours, _base, _tokens, looks_like_a_map_command
  self_pids, drop_self, _process_table, list_map_processes, classify_maps

SELF-CONTAINED, CHECKED: none of the twelve reaches for a name that exists only
in the source script. `tests/test_stranger_helpers.py` proves that on the AST
and will keep proving it for anything added here later.

DELIBERATELY NOT COPIED: `stop_our_maps`, which reports into the source
script's own results structure. Teardown reporting belongs to each harness.

WHY `our_folders_on_path` TAKES ITS TREE AS A PARAMETER, and why this matters
more than it looks: finding the tree with `Path(__file__).parents[3]` is
correct only while the file sits exactly three levels below what it tests
for. Copied to a different depth it would look in
the wrong place, find nothing, and report a clean environment every time.
That failure is silent. A FUNCTION WHOSE
CORRECTNESS DEPENDS ON ITS OWN FILE'S LOCATION CANNOT BE SHARED.

`clean_child_env` below the line is written here, not copied, and is the other
half: the copied block PROVES an environment is clean, that one MAKES it clean
first. Both, because they fail differently.
"""
import json
import ntpath
import os
import posixpath
import re
import shlex
import subprocess
from pathlib import Path

# The repository itself is what must never be importable inside a stranger's
# environment: if it is, the installed command imports the working tree and
# every judgement about the wheel is really a judgement about source.
REPO_ROOT = Path(__file__).resolve().parents[1]


def our_folders_on_path(py, our_tree):
    """Prove no folder of the tested tree is importable in the clean environment.

    The claim is "a machine with none of the team's folders". This
    checks the claim rather than asserting it: it asks the CLEAN interpreter
    where it would import from, and looks for `our_tree` in the answer.

    `our_tree` IS A PARAMETER ON PURPOSE. Derived from
    `Path(__file__).parents[3]`, it would be correct only while this file sits
    exactly three levels below the tree it is testing for. This function is
    shared between two repositories; in the second, `parents[3]` points
    somewhere else entirely and the check would go quietly vacuous — finding no
    leaks because it is looking in the wrong place, which reads exactly like a
    clean environment. A FUNCTION WHOSE CORRECTNESS DEPENDS ON ITS OWN FILE'S
    LOCATION CANNOT BE SHARED; it can only be re-broken in each new home.

    Prefix matching is on path BOUNDARIES, not raw substrings, so a sibling
    directory whose name merely starts with the tree's name is not swept in.
    """
    r = subprocess.run([str(py), "-c", "import sys, json; print(json.dumps(sys.path))"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return ["(could not read sys.path: " + (r.stderr or "").strip()[:200] + ")"]
    try:
        entries = json.loads((r.stdout or "").strip() or "[]")
    except ValueError:
        return ["(sys.path was not readable JSON)"]
    return folders_of_ours_in(entries, our_tree)


def folders_of_ours_in(sys_path_entries, our_tree):
    """PURE half of the check above: which of these import locations are inside
    `our_tree`? Separated so it can be tested without an interpreter to shell to.
    """
    ours = _norm(Path(our_tree).resolve())
    out = []
    for e in sys_path_entries:
        if not e:
            continue
        try:
            resolved = _norm(Path(e).resolve())
        except OSError:
            continue
        if resolved == ours or resolved.startswith(ours.rstrip("/") + "/"):
            out.append(e)
    return out


def _norm(p):
    """Compare paths the way this filesystem does, not the way they were typed."""
    return str(p).replace("\\", "/").casefold()


def is_ours(cmdline, workdir, corpus):
    """A map process is OURS (this run's) iff its command line names this run's
    own temp workdir or its own corpus. PURE — no pid, no allowlist, no process
    table.

    Positive identification, not exclusion by pid. A pid does not survive a
    reboot, so an exclusion list is wrong in both directions: the owner's map
    comes back with a new pid and gets called this run's leftover, and the
    owner's old pid is reused so a genuine orphan of this run is dropped from
    the audit. This is also automatically right about every map anyone ELSE
    started, which an owner-pid check does not even attempt.
    """
    c = _norm(cmdline)
    return _norm(workdir) in c or _norm(corpus) in c


SHELL_WRAPPERS = {"cmd", "cmd.exe", "sh", "bash", "zsh", "powershell",
                  "powershell.exe", "pwsh", "pwsh.exe", "env"}


SHELL_RUN_FLAGS = {"/c", "/k", "-c", "-command", "-nologo"}


PY_NAMES = {"python", "python3", "pythonw", "py"}


def _base(token):
    """The program's name, without its path, its quotes or its .exe."""
    t = token.strip('"').strip("'")
    name = ntpath.basename(t) if ("\\" in t or ":" in t) else posixpath.basename(t)
    name = name.lower()
    return name[:-4] if name.endswith(".exe") else name


def _tokens(cmdline):
    """Split a command line into arguments, respecting quotes."""
    try:
        return [t for t in shlex.split(cmdline or "", posix=False) if t]
    except ValueError:                     # unbalanced quotes: fall back to space
        return [t for t in re.split(r"\s+", cmdline or "") if t]


def looks_like_a_map_command(cmdline, _depth=0):
    """Is this command line an `ambit map <repo>` INVOCATION?

    THE DISCRIMINATOR IS NOT A CHARACTER CLASS — IT IS A POSITION. `ambit`
    has to be the PROGRAM and `map` its first argument. Every false friend puts
    those words somewhere else, and no prefix pattern can express "is the
    executable", so both pattern shapes fail:

      Matching "ambit" then "map" as loose substrings lets THE CENSUS SEE
      ITSELF — the shell command carrying the filter contains the literal
      '*ambit*map*' — and worse, THIS HARNESS matches too, because its command
      line holds "Ambit" (the folder) and the corpus (an argument). `is_ours` is
      already true for it, so the only thing preventing the teardown from
      killing the harness mid-run is that "map" does not follow "ambit". A
      corpus under `roadmap-repo` supplies the missing word. SUCH A GUARD IS AN
      ACCIDENT OF FOLDER NAMING.

      Anchoring the program on a path boundary is better, and still wrong both
      ways: it MISSES a real `cmd /c ambit map <repo>`, and it still matches
      `code.exe "C:\\notes\\ambit map ideas.txt"` — a FILENAME containing the
      phrase, which is a path boundary too.

    Reading the argument vector answers exactly the question being asked, and it
    is the same correction as replacing a text search for `run(` with an AST
    walk (see test_stranger_helpers.py): MATCH THE STRUCTURE, NOT THE SPELLING
    OF IT. Measured over 19
    command lines — every real launch form, both shell wrappers, the census, this
    harness with a deadly corpus name, and the other subcommands (`scan`,
    `wires`) that must never read as a map — it is wrong on none.
    """
    toks = _tokens(cmdline)
    if not toks or _depth > 2:
        return False
    prog = _base(toks[0])

    # A shell wrapper is not the program; what it was told to run is.
    if prog in SHELL_WRAPPERS:
        rest = toks[1:]
        while rest and (rest[0].lower() in SHELL_RUN_FLAGS or rest[0].startswith("-")):
            flag = rest[0].lower()
            rest = rest[1:]
            if flag in SHELL_RUN_FLAGS:
                break
        if not rest:
            return False
        inner = " ".join(rest)
        if inner[:1] in "\"'" and inner[-1:] == inner[:1]:
            inner = inner[1:-1]
        return looks_like_a_map_command(inner, _depth + 1)

    if prog == "ambit":                                   # the console command
        return len(toks) > 1 and toks[1].strip("\"'").lower() == "map"

    if prog in PY_NAMES or prog.startswith("python"):     # the module forms
        for i, t in enumerate(toks[1:], start=1):
            if t == "-m" and i + 1 < len(toks):
                mod = toks[i + 1].strip("\"'").lower()
                if mod == "ambit_map":
                    return True
                if mod == "ambitgraph":
                    return (i + 2 < len(toks)
                            and toks[i + 2].strip("\"'").lower() == "map")
                return False
    return False


def self_pids():
    """This process and its ancestors.

    A listing that can see itself must remove itself BY IDENTITY, not by hoping
    its command line never matches a pattern. Identity is a fact; a pattern is a
    guess that holds until someone names a folder `roadmap`.
    """
    mine = {os.getpid()}
    try:
        table = {pid: ppid for pid, ppid, _ in _process_table()}
        cur = os.getpid()
        for _ in range(16):                       # bounded: no cycle can hang the walk
            cur = table.get(cur)
            if not cur or cur in mine:
                break
            mine.add(cur)
    except Exception:
        pass                                      # os.getpid() alone still holds
    return mine


def drop_self(rows, exclude=None):
    """Remove this process and its ancestors from a census. PURE given `exclude`."""
    exclude = self_pids() if exclude is None else exclude
    return [(pid, cmd) for pid, cmd in rows if pid not in exclude]


def _process_table():
    """Every process as (pid, parent pid, command line). NO PATTERN IS PASSED TO
    THE SHELL — the whole list comes back and Python does the filtering.

    That is the structural half of the self-matching bug: a filter expressed
    inside the command that carries it will always be able to match its own
    literal. Keeping the pattern on this side means the census cannot describe
    itself to the thing it is asking.
    """
    out = []
    if os.name != "nt":
        r = subprocess.run(["ps", "-eo", "pid,ppid,args"], capture_output=True, text=True)
        for ln in r.stdout.splitlines()[1:]:
            parts = ln.strip().split(None, 2)
            if len(parts) == 3:
                try:
                    out.append((int(parts[0]), int(parts[1]), parts[2]))
                except ValueError:
                    pass
    else:
        ps = ("Get-CimInstance Win32_Process | ForEach-Object { "
              "\"$($_.ProcessId)`t$($_.ParentProcessId)`t$($_.CommandLine)\" }")
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                           capture_output=True, text=True)
        for line in r.stdout.splitlines():
            parts = line.split("\t", 2)
            if len(parts) == 3:
                try:
                    out.append((int(parts[0].strip()), int(parts[1].strip()), parts[2].strip()))
                except ValueError:
                    pass
    return out


def list_map_processes():
    """Every `ambit map` process on this machine, this harness's or not, as (pid, cmdline).

    Order matters: DROP OURSELVES FIRST, by identity, and only then apply the
    pattern. Ownership of what remains is decided elsewhere, by `is_ours`.

    The engine also writes a serve file (`serve.json`, in the map's output
    folder, naming the server's pid and port). Identifying by "the pid named in
    a serve file under this run's workdir", with this path match as the
    fallback, would beat a string match; this census does not read that file, so the path
    match is its whole identification.
    """
    rows = [(pid, cmd) for pid, _ppid, cmd in _process_table()]
    return [(pid, cmd) for pid, cmd in drop_self(rows)
            if looks_like_a_map_command(cmd)]


def classify_maps(before, after, workdir, corpus):
    """Three states, from the census taken before the run and the one after.

    PURE. `before` makes everyone else's servers out of scope by construction,
    without this harness ever needing to know whose they are.
    """
    # IDENTITY IS (pid, command line), NOT pid ALONE. Keyed on the pid, the
    # census-first order below would break the pid-reuse protection: the owner's
    # server dies, THIS RUN's map draws pid 42596, and "42596 was there before"
    # would exempt this run's own orphan. A REUSED PID WITH A DIFFERENT
    # COMMAND LINE IS A DIFFERENT PROCESS, and the census recorded both
    # halves, so it can say so.
    before_seen = {(p, _norm(c)) for p, c in before}
    ours, present_before, elsewhere, pre_existing_ours = [], [], [], []
    for pid, cmd in after:
        # THE CENSUS OUTRANKS THE PATH MATCH, AND THE ORDER IS THE WHOLE SAFETY
        # PROPERTY. `is_ours` is true for ANY command line containing the corpus
        # path — INCLUDING THE OWNER'S OWN MAP WHEN IT IS SERVING THE FOLDER THIS
        # RUN WAS HANDED. Asked first, it would put the owner's server in
        # `ours_leftover`, and a teardown would call `taskkill /F` on it, although
        # its pid is in the census taken before the run and the census already
        # holds the right answer.
        #
        # ANYTHING ALREADY SERVING WHEN THIS RUN STARTED IS OUT OF SCOPE. That is the
        # census's entire purpose, it needs to know nothing about whose the
        # process is, and it must outrank a string match on a path.
        if (pid, _norm(cmd)) in before_seen:
            present_before.append((pid, cmd))
            # Visible, never killed: a map that was ALREADY RUNNING and also
            # looks like this harness's own by path. It may be a leftover of an earlier harness run,
            # or it may be someone else serving the same folder, and FROM OUT
            # HERE THOSE ARE THE SAME
            # STRING. So it is reported for a human, and never made the target of
            # an irreversible act on a guess.
            if is_ours(cmd, workdir, corpus):
                pre_existing_ours.append((pid, cmd))
        elif is_ours(cmd, workdir, corpus):
            ours.append((pid, cmd))          # started during THIS run, matched by path
        else:
            elsewhere.append((pid, cmd))
    # `pre_existing_ours` is a SUBSET of `present_before`, added rather than
    # carved out, so an existing reader of the three original keys is unaffected
    # and the kill set only ever shrinks.
    return {"ours_leftover": ours,
            "present_before": present_before,
            "pre_existing_ours": pre_existing_ours,
            "appeared_elsewhere": elsewhere}


# ---------------------------------------------------------------------------
# BELOW THE LINE: written for this module, not copied — kept separate so the
# boundary between what was copied and what was written stays visible.

# Variables that can silently point a child interpreter back at the repository's code.
LEAKY = ("PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP")


def clean_child_env(extra=None):
    """The environment a stranger's shell would have, not the test process's.

    THIS EXISTS BECAUSE OF A REAL LEAK, not a hypothetical one: this code base
    sets PYTHONPATH itself (ambitgraph/demo.py), and a child that inherits it
    imports the working tree instead of the installed package. Every acceptance
    test would then judge the source while reporting on the wheel.
    """
    env = {k: v for k, v in os.environ.items() if k not in LEAKY}
    env["PYTHONNOUSERSITE"] = "1"      # ignore ~/.local site-packages too
    if extra:
        env.update(extra)
    return env
