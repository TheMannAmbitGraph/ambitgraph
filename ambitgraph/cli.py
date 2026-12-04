"""ambit — the command line.

`scan` advances the scan state machine: exit 0 when the draft map is
assembled, exit 3 while an LLM stage's workflow results are pending (the
printed instructions say exactly what to run next).

`harvest` reduces a completed workflow run's journal.jsonl into the pending
stage's validated results file, letting the next `scan` advance.
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

from . import emit
from . import explain_stage
from . import harvest as hv
from . import portal as pt
from . import tasks as tk
from .config import ScanConfig, load_vocab
from .duplication import is_same_site
from .explain import count_word
from .inventory import unknown_coverage_bounds
from .jsonlines import describe_unparsed, parse_json_lines
from .pipeline import LLM_STAGES, ScanError, advance, engine_stamp
from .ratify import build_ratified, carry_rulings
from .report import queue_units
from .shell import audit_findings, build_shell
from .shell_word import CMD_SPECIAL, shell_word

EXIT_AWAITING = 3
EXIT_ERROR = 2
# `gate check` reuses the numeric value 3 for the same convention as
# EXIT_AWAITING above — "not a confirmed failure, but not a clean pass
# either; a human needs to act before this counts as verified" — for its
# own distinct case: mapped unit(s) the check could not fingerprint at
# the base, or changed file(s) it did not read. Kept as its own name
# because it is a different command's condition, never "awaiting LLM results".
EXIT_GATE_UNVERIFIED = 3


def _result_path(out: Path, stage: str) -> Path:
    return out / "results" / f"{stage}.json"


def _load_result(out: Path, stage: str) -> dict:
    p = _result_path(out, stage)
    if not p.exists():
        raise SystemExit(f"missing prerequisite results file: {p}")
    return json.loads(p.read_text(encoding="utf-8"))


def _journal_records(journal: str, not_records: list) -> list:
    """Return the result records of the journal file a command was given.
    Logic: a --journal path that names no file is the caller's own slip, so it
    is refused in one sentence that names the path as typed, before the file
    is opened; any file that is there is read by harvest.read_journal.

    @param journal: the --journal path as typed (str)
    @param not_records: a list that receives (line number, reason) for every
                        journal line that is not a record (list)
    @return: one dict per result record, each with "label" and "value" (list)
    @raises SystemExit: carrying the refusal's sentence when the path names no file
    """
    if not Path(journal).is_file():
        raise SystemExit(f"journal file not found: {journal} — pass the "
                         f"journal.jsonl of your assistant's workflow run by "
                         f"its path")
    return hv.read_journal(journal, unparsed=not_records)


def _demo_cluster_lines(scan_out: Path) -> list:
    """Name EVERY duplicate cluster the Cockpit will draw, with the
    similarity read back from the run's own artifact.

    Beside the sample's planted duplicate the scan also finds a second,
    unplanted near-duplicate, and the Cockpit draws both; a first-time
    stranger told of only one would read the second as a leftover or a
    bug, so every cluster is named. Numbers are read from
    duplication.json rather than typed here, so this line can never drift
    from the figures on the screen. Same-site clusters are excluded with the
    surface's own `is_same_site` — a scan artifact is not a finding."""
    from .duplication import is_same_site
    try:
        dup = json.loads((scan_out / "results" / "duplication.json")
                         .read_text(encoding="utf-8"))
        real = [c for c in dup.get("clusters") or [] if not is_same_site(c)]
    except (OSError, ValueError, KeyError):     # a hint never breaks the demo
        return []
    if not real:
        return []
    from .report import count_phrase
    n = count_phrase([(len(real), "duplicate cluster")], bold=False)
    lines = [f"  {n} in Audits→Scans — every one real, every one yours "
             f"to rule:"]
    for c in sorted(real, key=lambda c: str(c.get("id"))):
        sim = c.get("mean_similarity")
        sim = f"similarity {round(float(sim), 4)}" if sim is not None \
            else "similarity not recorded"
        lines.append(f"    {c.get('id')} — {len(c.get('members') or [])} "
                     f"copies, {sim} (MEASURED)")
    first = sorted(real, key=lambda c: str(c.get("id")))[0]
    if len(real) == 1:
        lines.append(f"    {first.get('id')} is the pair the sample plants "
                     f"on purpose.")
    else:
        lines.append(f"    {first.get('id')} is the pair the sample plants "
                     f"on purpose; the rest the scan found on its own.")
    return lines


def _cmd_demo(args) -> int:
    import subprocess
    from . import demo
    work = Path(args.out) if args.out else Path("ambit-demo")
    try:
        r = demo.run_demo(work)
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
        print(f"error: {e}")
        return EXIT_ERROR
    print("")
    print("demo ready — the whole experience on the bundled sample:")
    print(f"  open the Cockpit:  {Path(r['cockpit']).resolve()}")
    print("  (Overview · Audits→Scans/Ratify · Finances · Library)")
    for line in _demo_cluster_lines(Path(r["scan_out"])):
        print(line)
    if r.get("walkthrough"):
        print(f"  5-minute per-screen script: "
              f"{Path(r['walkthrough']).resolve()}")
    print("  note: the LLM stages were filled by SYNTHETIC demo journals — "
          "no key, no spend (the Cockpit is labelled so).")
    return 0


def _load_config(path):
    """The scan config a command was given, or the default one when it was given none.

    A key the config does not know is the config's fault, like a value of the wrong shape, so
    it is raised as the same kind of error, with the sentence that names the key: the command
    then reports it in one line. Only the loader's own KeyError is turned; one raised anywhere
    else in a command still shows where it came from.

    @param path: the --config value, or None (str or None)
    @return: the config (ScanConfig)
    @raises ValueError: the file holds a key the scan does not know, or a value of the wrong shape
    """
    if not path:
        return ScanConfig()
    try:
        return ScanConfig.load(path)
    except KeyError as unknown_key:
        raise ValueError(unknown_key.args[0]) from None


def _cmd_estimate(args) -> int:
    from . import estimate as est
    from .inventory import build_inventory
    try:
        cfg = _load_config(args.config)
        inv = build_inventory(args.repo, cfg)
        m = inv["manifest"]
        census = {"files": len(m), "bytes": sum(x.get("bytes", 0) for x in m)}
        band = est.estimate_scan(census, models=cfg.models,
                                 batch=getattr(args, "batch", False),
                                 explain=cfg.explain_capture)
    except (FileNotFoundError, ValueError, KeyError) as e:
        print(f"error: {e}")
        return EXIT_ERROR
    print(est.format_estimate(band))
    return 0


def _print_cost_band(out_dir: Path, models: dict, baseline=None,
                     explain=False) -> None:
    """Cost honesty BEFORE any spend: at the first LLM pause, show the MODELED
    band from the inventory the scan just built (no rebuild). On a delta
    re-scan only the CHANGED files are about to be sent, so the band is over
    exactly that work set, never the whole repo.

    With a baseline, roles is ALSO re-priced per family JOB instead of bytes:
    roles cost tracks families touched, not bytes — a byte-priced band
    under-quotes a small delta that touches many families.

    With `explain` (the run's explain capture is on), one more line says the
    explain stage is UNMEASURED and outside the band, so the band is never
    read as covering a stage it cannot price."""
    from . import estimate as est
    inv_p = out_dir / "inventory.json"
    if not inv_p.exists():
        return
    try:
        data = json.loads(inv_p.read_text(encoding="utf-8"))
        m = data.get("manifest", []) if isinstance(data, dict) else []
        cache = _opt_json(out_dir / "results" / "extract.cache.json")
        roles_jobs = None
        if isinstance(cache, dict) and isinstance(cache.get("changed"), list):
            changed = cache["changed"]        # the files this run will send
            m = [x for x in m if x.get("path") in set(changed)]
            if baseline is not None:
                roles_jobs = est.predict_delta_roles_jobs(changed, baseline)
        census = {"files": len(m),
                  "bytes": sum(x.get("bytes", 0) for x in m)}
        band = est.estimate_scan(census, models=models, roles_jobs=roles_jobs,
                                 explain=explain)
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        return                                 # cost hint is best-effort
    print(f"  before you spend: MODELED cost band ${band['low']:.2f}-"
          f"${band['high']:.2f} for {census['files']} "
          f"{count_word(census['files'], 'file', 'files')} "
          f"(`ambit estimate` for the breakdown).")
    if explain:
        explain_row = next(r for r in band["rows"] if r["stage"] == "explain")
        print(f"  explain stage: {explain_row['basis']}.")
    if roles_jobs is not None:
        roles_row = next(r for r in band["rows"] if r["stage"] == "roles")
        cal = est.CALIBRATION_ROLES_DELTA
        print(f"  roles priced per family job for this delta: MEASURED two "
              f"endpoints ({cal['lo'][0]:,.2f} / {cal['hi'][0]:,.2f} "
              f"{count_word(cal['hi'][0], 'token', 'tokens')} "
              f"per job) MODELED onto a predicted {roles_jobs['low']}-"
              f"{roles_jobs['high']} job band -> ${roles_row['low']:.2f}-"
              f"${roles_row['high']:.2f}.")
        print(f"  {roles_jobs['basis']}")


def _cmd_scan(args) -> int:
    try:
        cfg = _load_config(args.config)
        if args.vocab:
            cfg.vocabulary = load_vocab(args.vocab)
        r = advance(args.repo, cfg, args.out, baseline=args.baseline,
                   deterministic=args.deterministic)
    except (ScanError, FileNotFoundError, ValueError) as e:
        print(f"error: {e}")
        return EXIT_ERROR
    # The verdict on this run directory's (repository, engine) pair, FIRST on
    # stdout in every status branch: what a second scan into the same
    # directory reused or rebuilt is the first thing a reader needs, and the
    # preview bake reads exactly this line from the child's output. Indexed,
    # not `.get()`: every branch of advance() carries it, and a missing key
    # is a broken contract that should be seen rather than skipped.
    print(r["free_plane"])
    if r["status"] == "complete":
        print(f"scan complete: {r['draft_map']}")
        print("stats: " + json.dumps(r["stats"]))
        if args.baseline:
            # your ruling stands until the code changes: a delta run
            # inherits the baseline's rulings for unchanged units
            _carry_from_baseline(Path(args.out), Path(args.baseline),
                                 overwrite=False, quiet_missing=True)
            # and a merged cluster stays merged-looking, like rulings do
            _carry_merges_from_baseline(Path(args.out), Path(args.baseline))
        return 0
    if r["status"] == "deterministic":
        # the explicit, exit-0 shape of the
        # SAME free plane the no-flag path already writes before its first
        # LLM gate -- plain words on what was skipped and how to get the
        # rest, never a bare exit code standing in for the claim.
        print("deterministic scan complete: the free plane only; no LLM "
              "stage ran.")
        print(f"  skipped: {', '.join(r['skipped_stages'])} — the LLM "
              f"stages this scan did not run.")
        print("  to run them: re-run this same scan command without "
              "--deterministic.")
        return 0
    print(f"stage '{r['stage']}' is awaiting LLM results.")
    # cost honesty before the FIRST spend: show the modeled band at the first
    # paid stage, whichever it is (explain when the capture is on, else
    # extract), from the inventory just built
    if r["first_paid"]:
        _print_cost_band(Path(args.out), cfg.models,
                         baseline=Path(args.baseline) if args.baseline else None,
                         explain=cfg.explain_capture)
    # absolute paths only: the script line gets pasted verbatim into a
    # Workflow {scriptPath} and the harvest line runs from any cwd — a
    # relative path here breaks when run from a different working directory
    print(f"  1. run the workflow script:  {Path(r['script']).resolve()}")
    print(f"  2. harvest its journal:      ambit harvest "
          f"{r['stage']} --scan {shell_word(Path(args.out).resolve())} "
          f"--journal <transcriptDir>/journal.jsonl")
    print("  3. re-run this same scan command to advance.")
    return EXIT_AWAITING


def _opt_json(p: Path):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def _read_raw(p: Path) -> str:
    """Read a file's exact text, with NO universal-newline translation — a
    CRLF line comes back as CRLF. Used only where the text may later be
    written back verbatim (a merge backup): reading with the default
    (translating) mode and writing back untranslated silently flips every
    CRLF line to LF, not just the ones actually touched. `Path.read_text()`
    only gained a `newline` argument in Python
    3.13; this project's floor is 3.11, so this goes through
    `Path.open()`, which has always accepted it."""
    with p.open(encoding="utf-8", newline="") as f:
        return f.read()


def _load_draft(out: Path) -> dict:
    p = out / "map" / "draft_map.json"
    if not p.exists():
        raise SystemExit(f"missing draft_map.json at {p} — run `ambit scan` "
                         f"until the draft map exists; this command only "
                         f"works over existing scan artifacts")
    return json.loads(p.read_text(encoding="utf-8"))


def _member_outside_repo(cluster: dict, repo: Path):
    """Return the first path a cluster member names that does not resolve
    inside `repo`, or None when every member stays inside.

    A member names its file twice: its `file`, and the part of its
    `anchor` before "::". Each is joined to the repository and resolved
    with symlinks followed, so a ".." step, an absolute path and a link
    that leads out of the tree all land where they really point, and the
    resolved path must sit under the resolved repository root.
    """
    root = repo.resolve()
    for member in cluster.get("members", []):
        # the anchor is "<file>::<name>"; its file part is the text before "::"
        anchor_file = str(member.get("anchor", "")).split("::", 1)[0]
        for named in (member.get("file", ""), anchor_file):
            if not named:
                continue
            if not (repo / named).resolve().is_relative_to(root):
                return named
    return None


# The encoding and error handler of the characterization child's standard
# streams, as PYTHONIOENCODING spells them. The child's output is read back
# as UTF-8, so the child is told to write UTF-8 whatever the console code page
# or the caller's own environment names; backslashreplace writes a character
# the stream cannot carry as escape text instead of raising.
_TEST_CHILD_STREAMS = "utf-8:backslashreplace"


def _run_characterization(tfile, repo):
    """Run pytest over one generated characterization file inside the scanned
    repository and return its exit code and pytest's own summary line
    ("6 passed in 0.12s").

    Steps: start `python -m pytest -q <file>` in the repository with its
    standard streams set to UTF-8; read both pipes back as UTF-8, an
    undecodable byte becoming a replacement character rather than an error
    that loses the whole output; then take the last line that carries a
    pytest count, never a stray configuration-warning fragment from the
    scanned repository's own pytest setup, since the evidence line is
    product surface."""
    import subprocess
    env = {**os.environ, "PYTHONIOENCODING": _TEST_CHILD_STREAMS}
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", str(tfile)],
                       cwd=str(repo), env=env, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    lines = (r.stdout + r.stderr).strip().splitlines()
    pat = re.compile(r"\b\d+ (passed|failed|error)")
    summary = next((ln.strip() for ln in reversed(lines) if pat.search(ln)),
                   lines[-1].strip() if lines else "")
    return r.returncode, summary


def _cmd_merge(args) -> int:
    """Safe-merge executor. The four-step sequence, enforced:
    refuse before guessing, never proceed red, restore on failure, and the
    produced artifact SHOWS each step with its evidence."""
    from . import merge as mg

    out_scan = Path(args.scan)
    # resolve: the pytest gate runs with cwd INSIDE the repo while being
    # handed this path — a relative --repo would make it report
    # file-not-found for a file that exists
    repo = Path(args.repo).resolve()
    dup_p = out_scan / "results" / "duplication.json"
    if not dup_p.exists():
        print(f"error: missing duplication results at {dup_p}")
        return EXIT_ERROR
    dup = json.loads(dup_p.read_text(encoding="utf-8"))
    cluster = next((c for c in dup.get("clusters", [])
                    if c["id"] == args.cluster), None)
    if cluster is None:
        known = len(dup.get('clusters', []))
        print(f"error: cluster {args.cluster!r} not found "
              f"({known} {count_word(known, 'cluster', 'clusters')} "
              f"in this scan)")
        return EXIT_ERROR
    # every member path comes from a file on disk and is read, run and
    # rewritten below, so each must resolve inside the working copy first
    outside = _member_outside_repo(cluster, repo)
    if outside is not None:
        print(f"refused: cluster {args.cluster} names a member outside the "
              f"repository: {outside} does not resolve under {repo}")
        return EXIT_ERROR
    if is_same_site(cluster):
        described = len(cluster.get('members', []))
        print(f"refused: {args.cluster} is a same-site scan artifact "
              f"({described} {count_word(described, 'unit', 'units')} "
              f"describing one code site) — not duplication; there is nothing to merge")
        return EXIT_ERROR

    # the map must still describe the tree in front of us: a merge plan is
    # grown from anchor LINES the scan recorded, so a member that moved
    # since means those lines point at other code (and a planner would
    # then blame the COPIES rather than the stale map)
    stale = mg.stale_members(cluster, repo, out_scan)
    if stale is None:
        print("note: could not verify the map against the tree — this scan "
              "kept no inventory manifest, so whether these files changed "
              "since the scan is unknown")
    elif stale:
        print(f"refused: the map is STALE for {args.cluster} — the anchor "
              f"lines this merge plans from describe the scanned version of "
              f"these files, not what is on disk now:")
        for s in stale:
            was = (f"recorded {s['recorded_sha']} ({s['recorded_bytes']}B)"
                   if s["recorded_sha"] else "not in the scan's manifest")
            now = (f"now {s['now_sha']} ({s['now_bytes']}B)"
                   if s["now_sha"] else "cannot be read now")
            print(f"  {s['file']}: changed since the scan — {was}, {now}")
        print("  Cutting on stale anchors could consolidate code the map "
              "never analyzed. Re-scan (a delta scan reuses every unchanged "
              "file by sha), then re-run this merge.")
        return EXIT_ERROR

    # the PARAMETERIZED lane is a different motion with a
    # stricter wall — it changes the shape of code at every site, so it runs
    # only behind a ratified proposal and `--demo` never waives that. It
    # branches here, after the map-staleness gate (which applies to both
    # lanes) and before the literal lane's own ratification handling.
    if getattr(args, "parameterized", False):
        return _merge_parameterized_flow(out_scan, cluster, repo, args)

    # human authority: is this cluster ratified? (all members ruled 'ratified')
    ratified = _units_ratified(out_scan, cluster)
    if not ratified and not getattr(args, "demo", False):
        print("refused: cluster is NOT ratified — a human has not confirmed "
              "these copies are one unit. Ratify it first, or pass --demo to "
              "run it as an explicitly labeled demo.")
        return EXIT_ERROR
    if not ratified:
        print("note: cluster is NOT ratified — running as a labeled DEMO; "
              "production runs only on ratified clusters")

    if all(m["file"].endswith((".jsp", ".jspf"))
           for m in cluster["members"]):
        return _merge_jsp_flow(out_scan, cluster, repo, args, ratified)

    plan = mg.plan_merge(cluster, repo)
    if not plan["ok"]:
        print(f"refused: {plan['reason']}")
        return EXIT_ERROR

    art_dir = Path(args.out) if args.out else out_scan / f"merge-{cluster['id']}"
    art_dir.mkdir(parents=True, exist_ok=True)
    _clear_merge_markers(art_dir)      # a stale success must never linger
    _sync_merge_record(out_scan, cluster["id"], art_dir, success=False)

    # async members ride a DIFFERENT characterization path:
    # asyncio.run over duck-typed stubs, not literal --inputs — there is no
    # literal an LLM could propose for a framework object parameter.
    # plan_merge's own identity gate
    # already proved every member's body is byte-identical, so this is
    # uniform across the whole cluster (mixed sync/async in one cluster
    # cannot happen: normalize_def equality would already have refused it).
    # Running record_outputs / make_test_file on an async member through the
    # SYNC path would call them against a coroutine.
    is_async = bool(plan["members"]) \
        and all(m.get("is_async") for m in plan["members"])
    # whole-class clusters ride a THIRD characterization path: the class
    # is rebuilt under duck-typed stubs, instantiated
    # and exercised member by member. plan_merge already refused any cluster
    # that mixes a class with a function, so this is uniform.
    is_class = plan.get("kind") == "class"

    if is_class:
        if not getattr(args, "execute", False):
            print("refused: this step EXECUTES the scanned repo's own code "
                  "on this machine to characterize it (the safe-merge "
                  "sequence builds and exercises each copy of the class to "
                  "pin its behavior). Re-run with --execute to authorize "
                  "running code from this repository.")
            return EXIT_ERROR
        rec = mg.record_class_outputs(plan, repo)
        if not rec["ok"]:
            print(f"refused: {rec['reason']}")
            return EXIT_ERROR
        test_code = mg.make_class_test_file(plan, rec)
    elif is_async:
        if not getattr(args, "execute", False):
            print("refused: this step EXECUTES the scanned repo's own code "
                  "on this machine to characterize it (the safe-merge "
                  "sequence runs each copy to pin its behavior). Re-run "
                  "with --execute to authorize running code from this "
                  "repository.")
            return EXIT_ERROR
        rec = mg.record_async_outputs(plan, repo)
        if not rec["ok"]:
            print(f"refused: {rec['reason']}")
            return EXIT_ERROR
        test_code = mg.make_async_test_file(plan, rec)
    else:
        inputs = None
        if args.inputs:
            # a mistyped --inputs path is refused in one line, as --journal is
            if not Path(args.inputs).is_file():
                print(f"error: inputs file not found: {args.inputs} — pass "
                      f"the JSON file of input argument lists by its path")
                return EXIT_ERROR
            inputs = json.loads(Path(args.inputs).read_text(encoding="utf-8"))
        elif args.journal:
            not_records = []            # positions of journal lines that are not records
            try:
                journal_records = _journal_records(args.journal, not_records)
            except SystemExit as e:
                print(f"error: {e}")
                return EXIT_ERROR
            _warn_unparsed(Path(args.journal).name, not_records)
            for rec in journal_records:
                if isinstance(rec.get("value"), dict) and rec["value"].get("inputs"):
                    inputs = rec["value"]["inputs"]
                    break
            if inputs is None:
                print("error: journal carries no input proposals")
                return EXIT_ERROR
        else:
            script = emit.emit_characterize(
                ScanConfig(**(json.loads((out_scan / "scan.json").read_text(
                    encoding="utf-8"))["config"])) if (out_scan / "scan.json").exists()
                else ScanConfig(),
                cluster, plan["shared_code"])
            path = emit.write_script(
                art_dir / "pending" / "characterize.workflow.js", script)
            # "characterize" is the name every doc and the emitted script use —
            # the banner must match it
            print("step 0 (characterize: input proposals) is awaiting "
                  "LLM results.")
            # absolute, like the scan pauses: this line gets pasted verbatim
            # into a Workflow {scriptPath}
            print(f"  1. run the workflow script:  {Path(path).resolve()}")
            print(f"  2. re-run this command adding: "
                  f"--journal <transcriptDir>/journal.jsonl --execute")
            print("  note: step 2 EXECUTES the scanned repo's own code to "
                  "characterize it — pass --execute to authorize running it on "
                  "this machine.")
            return EXIT_AWAITING

        # the characterization RUNS the scanned repo's function bodies on
        # this machine — never silently. Executing code from a repo we did
        # not write is the RCE surface this gate defends: it happens
        # only on explicit --execute. (Full OS sandboxing of that execution
        # is not built; this gate prevents SILENT execution.)
        if not getattr(args, "execute", False):
            print("refused: this step EXECUTES the scanned repo's own code on "
                  "this machine to characterize it (the safe-merge sequence runs "
                  "each copy to pin its behavior). Re-run with --execute to "
                  "authorize running code from this repository.")
            return EXIT_ERROR

        rec = mg.record_outputs(plan, repo, inputs)
        if not rec["ok"]:
            print(f"refused: {rec['reason']}")
            return EXIT_ERROR

        test_code = mg.make_test_file(plan, rec)

    tdir = repo / "tests_ambit"
    tdir.mkdir(exist_ok=True)
    tfile = tdir / f"test_characterize_{cluster['id']}.py"
    tfile.write_text(test_code, encoding="utf-8", newline="\n")

    def run_tests():
        return _run_characterization(tfile, repo)

    rc1, ev1 = run_tests()
    steps = [{"n": 1, "title": "tests pin today's behavior",
              "status": "done",
              "evidence": _pinned_samples_evidence(
                  len(rec['pinned']), rec['agreement'], tfile.name)},
             {"n": 2, "title": "green on your current code",
              "status": "pass" if rc1 == 0 else "FAIL", "evidence": ev1}]
    if rc1 != 0:
        print(f"stopped: characterization tests are not green on the CURRENT "
              f"code ({ev1}) — your code is untouched; the characterization "
              f"test file remains at tests_ambit/{tfile.name} for inspection")
        return EXIT_ERROR

    # _read_raw + write_text(newline="") below: read raw, write raw, so a
    # restore is byte-identical and an untouched line never moves
    backups = {e["file"]: _read_raw(repo / e["file"])
               for e in plan["edits"]}
    try:
        applied = mg.apply_merge(plan, repo)
        steps.append({"n": 3,
                      "title": "copies consolidated into one shared unit",
                      "status": "done", "evidence": plan["shared_module"]})
        rc2, ev2 = run_tests()
    except Exception as exc:           # a crash mid-apply must restore too
        applied, rc2, ev2 = None, 1, f"exception during apply: {exc}"
    steps.append({"n": 4, "title": "the SAME tests pass on the shared unit",
                  "status": "pass" if rc2 == 0 else "FAIL", "evidence": ev2})
    if rc2 != 0:
        for f, text in backups.items():                # never ship red
            (repo / f).write_text(text, encoding="utf-8", newline="")
        (repo / plan["shared_module"]).unlink(missing_ok=True)
        print(f"stopped and RESTORED: the merged unit failed the pinned "
              f"tests ({ev2}) — every source file this merge touched is "
              f"back to its pre-merge state; the characterization test "
              f"file stays at tests_ambit/{tfile.name} for inspection")
        return EXIT_ERROR

    (art_dir / "change.patch").write_text(applied["patch"], encoding="utf-8",
                                          newline="\n")
    # the tests ship alongside the change: keep a copy in the artifact bundle
    (art_dir / tfile.name).write_text(test_code, encoding="utf-8",
                                      newline="\n")
    html = mg.build_merge_report(cluster, plan, rec, steps,
                                 applied["patch"], ratified)
    report_p = art_dir / "merge-report.html"
    report_p.write_text(html, encoding="utf-8", newline="\n")
    _sync_merge_record(out_scan, cluster["id"], art_dir, success=True)
    _write_merged_map(out_scan, cluster)     # merge state must survive deltas
    _clear_pending(art_dir)          # the characterize script is consumed
    # absolute everywhere, like the pause printouts: one message mixing
    # relative and absolute paths reads as two locations
    print(f"safe merge complete: {report_p.resolve()}")
    print(f"  4/4 steps green · patch: "
          f"{(art_dir / 'change.patch').resolve()} · tests: {tfile}")
    return 0


def _units_ratified(out_scan: Path, cluster: dict) -> bool:
    """Has a human confirmed every member of this cluster is one unit? The
    literal lane's question, factored out so the parameterized lane asks the
    identical one rather than growing its own copy."""
    ratified_map = _opt_json(out_scan / "map" / "ratified_map.json")
    if not ratified_map:
        return False
    status = {u["anchor"]: u.get("status")
              for u in ratified_map.get("units", [])}
    return all(status.get(m["anchor"]) == "ratified"
               for m in cluster["members"])


def _merge_parameterized_flow(out_scan: Path, cluster: dict, repo: Path,
                              args) -> int:
    """The parameterized consolidation lane.

    The order is deliberate and it is load-bearing:

      1. build the PROPOSAL (writes nothing into the working copy) or refuse;
         with `--execute`, a dry per-site proof also runs each site under
         stubs, so that the proposal states its provability;
      2. write the proposal artifact into the scan out dir, so a refusal
         still hands the human the thing they are being asked to rule on —
         the refusal is the opening act, not a dead end;
      3. THE NEVER-AUTOMATIC WALL: a ratified proposal, identified by
         content hash, signed by a named human. `--demo` does not waive it.
         Nothing is applied to the working copy before it;
         with `--execute`, the dry per-site proof of step 1 has already run
         each site's code, before any human has ratified the proposal;
      4. per-site pins on today's code, and green per site BEFORE anything
         is edited;
      5. apply; the SAME tests per site again; any red restores every
         touched file and deletes the shared unit.
    """
    from . import parameterize as pz

    # With --execute already authorizing this repo's code to run, the
    # per-site proof runs DRY here so the proposal states
    # provable/not-provable BEFORE the ratification check below — that gate
    # order is deliberate: the human ratifies with provability already known.
    # Without --execute nothing is executed and the proposal says NOT
    # CHECKED, in its own row.
    plan = pz.plan_parameterized_merge(
        cluster, repo, prove=bool(getattr(args, "execute", False)))
    if not plan["ok"]:
        print(f"refused: {plan['reason']}")
        return EXIT_ERROR

    cid = cluster["id"]
    art_dir = Path(args.out) if args.out else out_scan / f"parameterize-{cid}"
    art_dir.mkdir(parents=True, exist_ok=True)
    _clear_merge_markers(art_dir)      # a stale success must never linger
    _sync_merge_record(out_scan, cid, art_dir, success=False)
    written = pz.write_proposal(plan, out_scan, art_dir=art_dir)

    verdict = pz.check_ratification(plan, _opt_json(
        out_scan / "map" / "ratified_map.json"))
    if not verdict["ok"]:
        print(f"refused: {verdict['reason']}")
        print(f"  the proposal, in full: {written['md'].resolve()}")
        print(f"  proposal content hash: {plan['proposal_sha256']}")
        print('  to ratify it, add to your rulings file, beside a '
              '"decided_by" that names who ruled:')
        print(f'    "parameterizations": {{"{cid}": {{"ruling": '
              f'"ratified", "proposal_sha256": '
              f'"{plan["proposal_sha256"]}"}}}}')
        print(f"  then run `ambit ratify --scan {shell_word(out_scan)} "
              f"--rulings <that file>` and re-run this command.")
        return EXIT_ERROR
    if not _units_ratified(out_scan, cluster):
        print(f"refused: the parameterization of {cid} is ratified, but not "
              f"every member unit is ruled 'ratified' — both questions get "
              f"an answer before code moves. Rule the units, then re-run.")
        return EXIT_ERROR

    # a human may rename a parameter during ratification, and the
    # ratified name is what gets built, not the mechanical auto-derived name
    # the proposal proposed
    if verdict["parameters"]:
        renamed = pz.apply_parameter_renames(plan, verdict["parameters"])
        if not renamed["ok"]:
            print(f"refused: {renamed['reason']}")
            return EXIT_ERROR
        plan = renamed

    if not getattr(args, "execute", False):
        print("refused: this step EXECUTES the scanned repo's own code on "
              "this machine to characterize it (each site is run to pin its "
              "own behavior). Re-run with --execute to authorize running "
              "code from this repository.")
        return EXIT_ERROR

    rec = pz.record_parameterized_outputs(plan, repo)
    if not rec["ok"]:
        print(f"refused: {rec['reason']}")
        return EXIT_ERROR

    # the drift guard: the verdict the human READ and the verdict that
    # holds NOW must agree. Same function, same tree — a disagreement means
    # the working copy moved under the ruling, so the proof they ruled on is
    # stale. Fail closed rather than acting on either.
    agreed = pz.check_provability_agreement(plan, rec)
    if not agreed["ok"]:
        print(f"refused: {agreed['reason']}")
        return EXIT_ERROR

    test_code = pz.make_parameterized_test_file(plan, rec)
    tdir = repo / "tests_ambit"
    tdir.mkdir(exist_ok=True)
    tfile = tdir / f"test_parameterized_{cid}.py"
    tfile.write_text(test_code, encoding="utf-8", newline="\n")

    def run_tests():
        return _run_characterization(tfile, repo)

    rc1, ev1 = run_tests()
    steps = [{"n": 1, "title": "each site's behavior pinned, separately",
              "status": "done",
              "evidence": f"{rec['evidence']} · {tfile.name}"},
             {"n": 2, "title": "green on your current code, per site",
              "status": "pass" if rc1 == 0 else "FAIL", "evidence": ev1}]
    if rc1 != 0:
        print(f"stopped: the per-site characterization tests are not green "
              f"on the CURRENT code ({ev1}) — your code is untouched; the "
              f"test file remains at tests_ambit/{tfile.name}")
        return EXIT_ERROR

    # see the literal lane's identical use of _read_raw above
    backups = {e["file"]: _read_raw(repo / e["file"])
               for e in plan["edits"]}
    try:
        applied = pz.apply_parameterized_merge(plan, repo)
        steps.append({"n": 3, "title": "one shared implementation, each site "
                                       "delegating with its own binding",
                      "status": "done", "evidence": plan["shared_module"]})
        rc2, ev2 = run_tests()
    except Exception as exc:           # a crash mid-apply must restore too
        applied, rc2, ev2 = None, 1, f"exception during apply: {exc}"
    steps.append({"n": 4, "title": "the SAME tests pass, per site, on the "
                                   "parameterized form",
                  "status": "pass" if rc2 == 0 else "FAIL", "evidence": ev2})
    if rc2 != 0:
        for f, text in backups.items():                # never ship red
            (repo / f).write_text(text, encoding="utf-8", newline="")
        (repo / plan["shared_module"]).unlink(missing_ok=True)
        print(f"stopped and RESTORED: at least one site did not behave as it "
              f"did before ({ev2}) — every source file this merge touched "
              f"is back to its pre-merge state; the characterization test "
              f"file stays at tests_ambit/{tfile.name} for inspection")
        return EXIT_ERROR

    (art_dir / "change.patch").write_text(applied["patch"], encoding="utf-8",
                                          newline="\n")
    (art_dir / tfile.name).write_text(test_code, encoding="utf-8",
                                      newline="\n")
    html = pz.build_parameterized_report(cluster, plan, rec, steps,
                                         applied["patch"], verdict)
    report_p = art_dir / "merge-report.html"
    report_p.write_text(html, encoding="utf-8", newline="\n")
    _sync_merge_record(out_scan, cid, art_dir, success=True)
    _write_merged_map(out_scan, cluster,
                      extra=pz.parameterized_record_fields(plan, verdict, rec))
    _clear_pending(art_dir)
    print(f"consolidated, with proof: {report_p.resolve()}")
    for mm in plan["members"]:
        key = pz.site_key(mm["file"], mm["name"])
        print(_pinned_calls_line(mm['file'], mm['name'],
                                 rec['proof_counts'][key]))
    print(f"  ratified by {verdict['decided_by']} · proposal "
          f"{plan['proposal_sha256'][:16]}… · patch: "
          f"{(art_dir / 'change.patch').resolve()}")
    return 0


def _pinned_samples_evidence(pinned: int, agreement: str, test_name: str) -> str:
    """Return the first safe-merge step's evidence: how many samples the tests pin.

    @param pinned: the samples the characterization tests pin (int)
    @param agreement: the sentence saying the pinned behaviour agrees (str)
    @param test_name: the generated test file's name (str)
    @return: one line, the count agreeing with its noun (str)
    """
    return (f"{pinned} pinned {count_word(pinned, 'sample', 'samples')} · "
            f"{agreement} · {test_name}")


def _pinned_calls_line(file: str, name: str, calls: int) -> str:
    """Return the line that says one member behaves as it did over its pinned calls.

    @param file: the member's file (str)
    @param name: the member's name (str)
    @param calls: the calls pinned for this member, green before and after (int)
    @return: one indented line, the count agreeing with its noun (str)
    """
    return (f"  {file}::{name} behaves as it did — "
            f"{calls} pinned {count_word(calls, 'call', 'calls')}, "
            f"green before and after")


def _jsp_gate_evidence(gate_cmd: str, edited: int) -> str:
    """Return the compile gate step's evidence for a merge over `edited` pages.

    @param gate_cmd: the gate command that exited 0 (str)
    @param edited: how many member pages the merge edited (int)
    @return: one phrase, the count agreeing with its noun (str)
    """
    return (f"{gate_cmd} exit 0 over {edited} edited "
            f"{count_word(edited, 'member', 'members')}")


def _jsp_sites_evidence(sites: int, span_lines: int) -> str:
    """Return the first include-merge step's evidence: the identical block and its sites.

    @param sites: how many sites hold the identical block (int)
    @param span_lines: how many lines the block spans (int)
    @return: one phrase, the count agreeing with its noun (str)
    """
    return (f"{sites} {count_word(sites, 'site', 'sites')} · "
            f"a {span_lines}-line block identical across every copy")


def _clear_merge_markers(art_dir: Path) -> None:
    """The cockpit counts a cluster as merged when merge-<id>/
    merge-report.html exists — so every fresh attempt clears the previous
    run's success markers FIRST. A refusal or red run must leave no stale
    'Safe merge complete' behind."""
    for stale in ("merge-report.html", "change.patch"):
        (art_dir / stale).unlink(missing_ok=True)


def _clear_pending(art_dir: Path) -> None:
    """On a completed merge the step-0 characterize.workflow.js has been
    consumed; drop the pending/ dir so a finished merge leaves only its
    reviewable change set behind."""
    import shutil
    pend = art_dir / "pending"
    if pend.is_dir():
        shutil.rmtree(pend, ignore_errors=True)


def _gate_page_args(edits, webroot: str) -> list:
    """The edited member PAGES as the user's own Jasper gate takes them:
    context-relative to the web app root, leading slash.

    Repo-relative paths would not do: a gate resolving under the webroot
    would look for `<webroot>/<webroot>/...` and fail on every page, a
    FALSE RED on pages that compile fine.
    web.xml rides in `edits` when a non-ASCII
    fragment needs its *.jspf property group; it is not a page and must
    never reach a JSP translator.

    The webroot arithmetic is merge_jsp's own, reused through
    _norm_webroot/_under_root/_webroot_url rather than re-derived, so
    cli.py and merge_jsp.py share ONE definition of what a webroot means.
    """
    from . import merge_jsp as mj
    root = mj._norm_webroot(webroot)
    out = []
    for f in sorted({e["file"] for e in edits}):
        if not f.endswith(".jsp"):
            continue            # a .jspf is not standalone-compilable
        if mj._under_root(root, f) is None:
            continue                    # the planner refuses these upstream
        out.append(mj._webroot_url(f, root))
    return out


def _cmd_unsafe_page(pages, platform=None):
    """Return the first page name that holds a character cmd.exe treats
    specially, with that character, on Windows; None elsewhere or when no
    name holds one.
    Logic: on Windows a .bat or .cmd compile gate runs through cmd.exe, which
    reads the page names after it as part of its own command line, so one of
    those characters in a name could start another command.

    @param pages: the page names the compile gate would be given (list of str)
    @param platform: a sys.platform value, this machine's when None (str or None)
    @return: (page, character), or None (tuple or None)
    """
    if (sys.platform if platform is None else platform) != "win32":
        return None
    for page in pages:
        for ch in page:
            if ch in CMD_SPECIAL:
                return page, ch
    return None


def _split_gate_cmd(cmd: str) -> list:
    """Split the compile-gate command WITHOUT backslash-escape processing:
    a bare Windows path (C:\\tools\\gate.bat) must survive verbatim —
    POSIX shlex.split silently eats the backslashes and the resulting
    FileNotFoundError read as 'the gate rejected the pages'. Quotes still
    group; backslash is an ordinary character."""
    import shlex
    lex = shlex.shlex(cmd, posix=True)
    lex.whitespace_split = True
    lex.escape = ""
    return list(lex)


def _default_merge_dir(out_scan: Path, cid: str) -> Path:
    return out_scan / f"merge-{cid}"


def _sync_merge_record(out_scan: Path, cid: str, art_dir: Path,
                       success: bool) -> None:
    """'merged' = <scan>/merge-<id>/merge-report.html — the cockpit AND the
    Accept-All work list read that one record. A custom --out must never
    hide a success from it (or leave a stale one behind on a red run)."""
    default_dir = _default_merge_dir(out_scan, cid)
    if art_dir.resolve() == default_dir.resolve():
        return
    if not success:
        _clear_merge_markers(default_dir)
        return
    default_dir.mkdir(parents=True, exist_ok=True)
    for name in ("merge-report.html", "change.patch"):
        src = art_dir / name
        if src.exists():
            (default_dir / name).write_bytes(src.read_bytes())


def _merge_jsp_flow(out_scan: Path, cluster: dict, repo: Path, args,
                    ratified: bool) -> int:
    """Safe-merge, JSP static-include consolidation. Deterministic —
    the proof is EXPANSION EQUIVALENCE (byte-for-byte), so there is no LLM
    stage and no journal round-trip. Restores everything on any red."""
    from . import merge as mg
    from . import merge_jsp as mj

    art_dir = (Path(args.out) if args.out
               else out_scan / f"merge-{cluster['id']}")
    art_dir.mkdir(parents=True, exist_ok=True)
    _clear_merge_markers(art_dir)      # a stale success must never linger
    _sync_merge_record(out_scan, cluster["id"], art_dir, success=False)

    if cluster.get("residue_of"):
        print(f"refused: this cluster is the residue of a landed "
              f"consolidation — every member is a pure wrapper of "
              f"{cluster['residue_of']}. The wrappers are intended "
              f"structure; merging them would wrap a wrapper")
        return EXIT_ERROR

    plan = mj.plan_merge_jsp(cluster, repo, args.webroot)
    if not plan["ok"]:
        print(f"refused: {plan['reason']}")
        return EXIT_ERROR

    gate_cmd = getattr(args, "jsp_compile_gate", None)
    # checked before any file is written, so a refusal has nothing to put back
    unsafe = (_cmd_unsafe_page(_gate_page_args(plan["edits"], args.webroot))
              if gate_cmd else None)
    if unsafe is not None:
        print(f"refused: on Windows, cmd.exe would read the {unsafe[1]!r} in "
              f"the page name {unsafe[0]} as part of a command, so this merge "
              f"stops before it changes a file or runs the compile gate")
        return EXIT_ERROR

    backed_up = {e["file"] for e in plan["edits"]}
    if plan.get("web_xml"):
        backed_up.add(plan["web_xml"]["file"])     # restore-on-red covers it
    originals = {f: (repo / f).read_bytes() for f in backed_up}

    try:
        applied = mj.apply_merge_jsp(plan, repo)
        ok, evidence = mj.expansion_equivalent(plan, repo, originals)
    except Exception as exc:           # a crash mid-apply must restore too
        applied, ok = None, False
        evidence = f"exception during apply: {exc}"
    if not ok:
        for f, data in originals.items():
            (repo / f).write_bytes(data)
        (repo / plan["shared_module"]).unlink(missing_ok=True)
        print(f"stopped and RESTORED: {evidence}")
        return EXIT_ERROR

    # stage 5 — the member-compile proof (the Jasper reality check).
    # Expansion equivalence models the SPLICE; only a real translate+javac
    # models the COMPILER (a green splice whose members both 500). The
    # gate is the user's own command; absent, the
    # report says so honestly — never a silent pass.
    gate_status = "skipped"
    compile_ev = ("no compile gate configured — run your JSP compile gate "
                  "before deploying (--jsp-compile-gate automates it here)")
    if gate_cmd:
        import subprocess
        edited = _gate_page_args(plan["edits"], args.webroot)
        if not edited:
            # running the gate over NOTHING would exit 0 and read as a
            # pass — a vacuous green in the stage built to prevent them
            for f, data in originals.items():
                (repo / f).write_bytes(data)
            (repo / plan["shared_module"]).unlink(missing_ok=True)
            print("stopped and RESTORED: no edited page could be expressed "
                  "relative to --webroot "
                  f"{args.webroot!r}, so the compile gate would have run "
                  "over nothing and passed vacuously")
            return EXIT_ERROR
        try:
            gp = subprocess.run(
                _split_gate_cmd(gate_cmd) + edited, cwd=str(repo),
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=600)
            failed, detail = gp.returncode != 0, \
                (gp.stdout + gp.stderr).strip()[-400:]
        except Exception as exc:       # a gate that cannot RUN is a red
            failed, detail = True, f"{type(exc).__name__}: {exc}"
        if failed:
            for f, data in originals.items():
                (repo / f).write_bytes(data)
            (repo / plan["shared_module"]).unlink(missing_ok=True)
            print(f"stopped and RESTORED: the member-compile gate "
                  f"rejected the merged pages — {detail}")
            return EXIT_ERROR
        gate_status = "pass"
        compile_ev = _jsp_gate_evidence(gate_cmd, len(edited))

    steps = [
        {"n": 1, "title": "the copies are proven byte-identical",
         "status": "done",
         "evidence": _jsp_sites_evidence(len(plan['edits']),
                                         plan['span_lines'])},
        {"n": 2, "title": "the block becomes one shared include fragment",
         "status": "done",
         "evidence": plan["shared_module"]
         + (f' · {plan["encoding_note"]}'
            if plan.get("encoding_note") else "")},
        {"n": 3, "title": "every site now includes the shared fragment",
         "status": "done",
         "evidence": plan["include_line"].decode("ascii",
                                                 "replace").strip()},
        {"n": 4, "title": "expansion equivalence: splicing the fragment "
                          "back reproduces every original file exactly",
         "status": "pass", "evidence": evidence},
        {"n": 5, "title": "member pages compile (the Jasper reality "
                          "check)",
         "status": gate_status, "evidence": compile_ev},
    ]
    (art_dir / "change.patch").write_text(applied["patch"],
                                          encoding="utf-8", newline="\n")
    html = mg.build_merge_report(
        cluster, plan, {"pinned": [], "agreement": evidence}, steps,
        applied["patch"], ratified,
        closing="the equivalence proof is byte-for-byte (the same splice "
                "the JSP compiler performs), and it can be re-checked any "
                "time. Run your JSP compile gate before deploying, as with "
                "any change.")
    report_p = art_dir / "merge-report.html"
    report_p.write_text(html, encoding="utf-8", newline="\n")
    # MAP-HONESTY LAW: the success record is written
    # HERE and only here — after the LAST proof stage. Success must never
    # precede the final gate; any new proof stage goes ABOVE this line.
    _sync_merge_record(out_scan, cluster["id"], art_dir, success=True)
    _write_merged_map(out_scan, cluster)     # merge state must survive deltas
    _clear_pending(art_dir)          # the characterize script is consumed
    done = "5/5" if gate_status == "pass" else "4/4 (compile gate skipped)"
    print(f"safe merge complete: {report_p}")
    print(f"  {done} steps green · patch: {art_dir / 'change.patch'} · "
          f"proof: expansion equivalence ({evidence})")
    return 0


_TEXT_CAP = 512_000        # bytes; larger files keep their card, lose inline text


def _asset_text(p: Path):
    """(text, sha1) for the reader/editor — sha1 is the base fingerprint
    drift detection compares against at apply time."""
    import hashlib
    if not p.exists():
        return None, None
    raw = p.read_bytes()
    sha = hashlib.sha1(raw).hexdigest()
    if len(raw) > _TEXT_CAP:
        return None, sha
    return raw.decode("utf-8", "replace"), sha


def _resolve_repo_root(repo_root) -> Path:
    """The engine canon root _library_assets and cockpit_input_paths agree
    on: an explicit override, or this engine's own checkout by default.
    Pulled out so the two can never drift apart -- a staleness fingerprint
    computed from a DIFFERENT default than the one _library_assets actually
    reads from would silently miss edits.

    NEVER use this for the tools/cockpit_event.py existence gate:
    --repo-root is a canon-docs pointer a checkout developer legitimately
    aims at somebody else's project, so gating THIS engine's own dev
    tooling on it silently denies a checkout developer the true
    instruction the moment they point the Library elsewhere. That gate
    reads _cockpit_event_probe_base() instead, which never depends on
    repo_root at all."""
    return Path(repo_root) if repo_root else Path(__file__).resolve().parent.parent


def _cockpit_event_probe_base() -> Path:
    """The ENGINE'S OWN source tree -- the directory containing the
    installed ambitgraph package -- independent of --repo-root.
    tools/cockpit_event.py sits beside it in a checkout; it is
    absent once ambitgraph is unpacked into site-packages by a wheel
    install, because MANIFEST.in prunes tools/ from the distribution."""
    return Path(__file__).resolve().parent.parent


def _cockpit_event_available(probe_base: Path = None) -> bool:
    """Whether tools/cockpit_event.py exists beside the engine's own tree.
    `probe_base` defaults to _cockpit_event_probe_base() -- production
    code never passes it -- but stays a parameter so a seeded test
    fixture can point it at a tmp directory and pin BOTH branches (present
    -> True, absent -> False) without needing a second real checkout to
    prove the False side."""
    base = probe_base if probe_base is not None else \
        _cockpit_event_probe_base()
    return (Path(base) / "tools" / "cockpit_event.py").exists()


def cockpit_input_paths(runs_dir, repo_root=None, portal_path=None) -> list:
    """Every path build_cockpit_html reads OUTSIDE runs_dir itself — the
    two Library canon files _library_assets reads from repo_root
    (AGENTS.md, README.md), whether or not they currently exist (a file
    that gets CREATED later must also invalidate a stale cache), PLUS
    (the same staleness class, extended) an explicitly-pathed
    portal.json and every declared docs_roots directory that resolves
    OUTSIDE runs_dir — a team's own portal and docs routinely live in
    their own repo, not the scan-output directory.
    A path already living INSIDE runs_dir needs nothing here: the
    fingerprint's own whole-runs_dir walk already covers it.

    Returned entries may be files OR directories — console.py's
    _fingerprint stats a file directly and walks a directory recursively,
    so a directory here is watched for added/removed/edited files inside
    it, not just its own edit. A corrupt/refused portal.json contributes
    no docs-root paths (there is nothing valid to resolve them against),
    which matches build_cockpit_html's own refusal handling exactly."""
    root = _resolve_repo_root(repo_root)
    paths = [root / "AGENTS.md", root / "README.md"]
    portal, _err = _load_portal_for_cockpit(Path(runs_dir), portal_path)
    if portal is not None:
        paths.append(Path(portal.path))
        base_dir = Path(portal.path).resolve().parent
        for root_cfg in portal.docs_roots:
            raw = Path(root_cfg["path"])
            paths.append(raw if raw.is_absolute() else (base_dir / raw))
        for b in portal.panels:
            # an edited feed snapshot must invalidate a
            # served cockpit exactly like an edited doc or portal —
            # same staleness class, same fix.
            if b.get("kind") == "feed" and isinstance(b.get("path"), str):
                raw = Path(b["path"])
                paths.append(raw if raw.is_absolute() else (base_dir / raw))
    return paths


def _port_type(value: str) -> int:
    """argparse type= for --port: a plain int() accepts -1 or 99999, which
    socket.bind() would reject anyway but only after a confusing OSError.
    Fail at parse time instead, in argparse's own plain-words style."""
    n = int(value)
    if not (0 <= n <= 65535):
        raise argparse.ArgumentTypeError(
            f"--port must be 0-65535, got {n}")
    return n


# a duplicate cluster id as the engine mints it (dup001, dup002, ...):
# letters, digits, underscore and hyphen only, because the id becomes part
# of file and folder names, of a JSP include path written into the target
# app's own pages, and of the text of a generated test module
_CLUSTER_ID = re.compile(r"[A-Za-z0-9_-]+")


def _cluster_id_type(value: str) -> str:
    """argparse type= for --cluster: the id is checked against the shape the
    engine mints before any file is opened, so a value carrying a quote, a
    path separator or a dot never reaches a path, a directive or a
    generated source file. Refused in argparse's own plain-words style,
    naming the value."""
    if not _CLUSTER_ID.fullmatch(value):
        raise argparse.ArgumentTypeError(
            f"{value!r} is not a cluster id: an id holds only letters, "
            f"digits, '_' and '-' (the scan names its clusters dup001, "
            f"dup002, ...)")
    return value


def _library_assets(runs_dir: Path, runs: list, repo_root: Path = None) -> list:
    """The instruction assets in play (Library screen): the engine's own
    canon files, each run's declared vocabulary, and the budget file — with
    the intended ownership shown. Each asset also carries the MD
    instruction taxonomy axes: `binds` (WHO the
    instruction binds: personal/team/organizational), `control` (the SEPARATE
    control edge — who may change it), `mtype` (the TYPE axis), `locked`
    (manager-set, immutable to the holder), `path` (source), plus
    `text`/`sha1` (the reader) and `editable` (free-text MD
    files only; locked and structured-config assets are read-only)."""
    assets = []
    repo_root = _resolve_repo_root(repo_root)
    for name, mtype, detail in [
            ("AGENTS.md", "practices canon",
             "the repo's own practices canon — the instruction fabric we "
             "model"),
            ("README.md", "orientation / manual",
             "operating manual for the scan")]:
        p = repo_root / name
        if p.exists():
            text, sha = _asset_text(p)
            assets.append({"name": name, "kind": mtype,
                           "owner": "AmbitGraph",
                           "may_edit": "AmbitGraph",
                           "detail": detail,
                           "binds": "organizational",
                           "control": "AmbitGraph",
                           "mtype": mtype, "locked": False,
                           "path": str(p),
                           "text": text, "sha1": sha, "editable": True})
    for r in runs:
        vocab = ((r.get("scan_meta") or {}).get("config") or {}).get(
            "vocabulary") or {}
        if vocab:
            text, sha = _asset_text(runs_dir / r["name"] / "scan.json")
            assets.append({"name": f'{r["name"]} vocabulary',
                           "kind": "vocabulary config",
                           "owner": "customer",
                           "may_edit": "customer",
                           # "declared" spelled out: this hand-written
                           # taxonomy is NOT the structural families the
                           # scan discovers
                           "detail": f"{len(vocab)} hand-declared "
                                     f"vocabulary "
                                     f"{count_word(len(vocab), 'family', 'families')}"
                                     f" the scan "
                                     f"classified against (separate from "
                                     f"the structural families it "
                                     f"discovers)",
                           "binds": "team",
                           "control": "customer",
                           "mtype": "scan vocabulary", "locked": False,
                           "path": f'{r["name"]}/scan.json',
                           # structured JSON the scan runs on — free-text
                           # editing would break it; edited via config
                           # tooling, never a textarea
                           "text": text, "sha1": sha, "editable": False})
    if (runs_dir / "budget.json").exists():
        # the deliberately interesting row: binds a PERSON, controlled from
        # ABOVE (the operator) — the first manager-set, holder-immutable asset.
        text, sha = _asset_text(runs_dir / "budget.json")
        assets.append({"name": "budget.json", "kind": "budget config",
                       "owner": "operator",
                       "may_edit": "manager",
                       "detail": "the ASSUMED budget Finances compares "
                                 "spend against",
                       "binds": "personal",
                       "control": "manager",
                       "mtype": "policy / budget", "locked": True,
                       "path": str(runs_dir / "budget.json"),
                       # readable, never editable: the holder-immutable edge
                       "text": text, "sha1": sha, "editable": False})
    return assets


def _cockpit_json(p: Path):
    """Read+parse one cockpit-run JSON artifact, or fail with the file's OWN
    name in the message. The fail-closed loader's single seam for every
    per-run JSON read (draft_map.json, duplication.json, suggest.json,
    ratified_map.json, merged_map.json, meter.json, scan.json, delta.json,
    extract.json): a corrupt file names itself instead of vanishing into an
    opaque json.JSONDecodeError that aborts the whole cockpit build."""
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
    except (OSError, ValueError) as e:
        raise RuntimeError(f"{p.name} unreadable ({e})") from e


def load_cockpit_runs(runs_dir: Path) -> list:
    """Every candidate scan run under runs_dir (a child dir with
    map/draft_map.json), loaded fail-closed: a run whose artifacts raise
    ANY exception while loading yields {"name", "error"} — a plain-words
    one-line reason naming the failing file — instead of aborting every
    other run's build too. A child with neither map/draft_map.json nor
    results/symbols.json is not a candidate and is silently skipped."""
    runs_dir = Path(runs_dir)
    runs = []
    for child in sorted(runs_dir.iterdir()) if runs_dir.is_dir() else []:
        draft_p = child / "map" / "draft_map.json"
        # a SECOND discovery door. A child with no map but a loadable symbols
        # plane is a DETERMINISTIC run -- `ambit scan --deterministic`, the
        # $0 free plane that stops before any LLM stage. It has no map yet
        # it still counts as a run, so the engine's own self-scan can appear
        # on the Cockpit. It is discovered as a run with
        # `draft: None`, never a fabricated map: the Overview card says
        # "free plane only" with MEASURED counts, the Code library screen
        # renders its symbols like any run's, and it never enters a queue
        # or a unit count. A child with NEITHER artifact is still skipped.
        deterministic = not draft_p.exists()
        if deterministic and not (child / "results" / "symbols.json").exists():
            continue
        try:
            draft = None
            if not deterministic:
                draft = _cockpit_json(draft_p)
                # valid JSON is not the same claim as "a scan map": a
                # shaped-wrong draft (a list, a string, a dict with no
                # "units" list) would reach queue_units/draft["units"]
                # and raise a bare Python fragment ("list indices must be
                # integers...") naming no file at all -- name it here, in
                # plain words, up front.
                if not isinstance(draft, dict) or not isinstance(
                        draft.get("units"), list):
                    raise RuntimeError(
                        f"{draft_p.name} does not look like a scan map "
                        f"(expected an object with a \"units\" list)")
            scan_meta = _cockpit_json(child / "scan.json") or {}
            delta = _cockpit_json(child / "results" / "delta.json")
            _, queue = (queue_units(draft["units"]) if draft is not None
                        else (None, []))
            merged = sorted(d.name[len("merge-"):]
                            for d in child.glob("merge-*")
                            if (d / "merge-report.html").exists())
            merged_map = _cockpit_json(child / "map" / "merged_map.json") \
                or _legacy_merged_map(child)
            harvest_rejected = (_cockpit_json(child / "results"
                                              / "extract.json")
                                or {}).get("rejected") or []
            not_records = []            # positions of disclosure lines that are not records
            disclosures, disclosures_total = _load_disclosures(
                child, unparsed=not_records)
            _warn_unparsed(f"{child.name}/map/disclosures.jsonl", not_records)
            # the Code library screen exists
            # only when at least one run carries a loadable symbols
            # plane. Read through the SAME fail-closed seam as every
            # other per-run artifact -- a corrupt symbols.json (or
            # edges.json) raises here and turns this WHOLE run into a
            # damaged card (the existing try/except below), never a
            # silently missing screen on an otherwise-fine run.
            #
            # A further shape guard: valid JSON of the WRONG SHAPE would
            # otherwise sail past this point unnoticed -- a symbols.json
            # shaped {"files": "nope"} or a top-level array is not a
            # dict/list error here, it is a bare AttributeError raised later,
            # deep inside shell.py's rendering, OUTSIDE this try, aborting the
            # entire cockpit build instead of damaging one card. Same
            # shape-guard idiom as draft_map above, one door earlier.
            sym = _cockpit_json(child / "results" / "symbols.json")
            if sym is not None and (
                    not isinstance(sym, dict)
                    or not isinstance(sym.get("files"), list)):
                raise RuntimeError(
                    "symbols.json does not look like a code-library "
                    "artifact (expected an object with a \"files\" list)")
            edges = _cockpit_json(child / "results" / "edges.json")
            if edges is not None and not isinstance(edges, dict):
                raise RuntimeError(
                    "edges.json does not look like a code-library "
                    "artifact (expected an object)")
            # coverage_bounds: inventory.json's own declared
            # scan bounds, threaded through so the Code library screen's
            # "what was read, skipped, and could not be seen" disclosure
            # can name a file a bound excluded before symbols.py ever read
            # it. Read through the same fail-closed _cockpit_json seam as
            # every other per-run artifact above.
            #
            # a run without the field (or with no inventory.json at all)
            # degrades to the UNKNOWN idiom, never a bare null, so
            # the Cockpit's own library block can render it in plain words
            # rather than silently saying nothing.
            inv = _cockpit_json(child / "inventory.json")
            cov_bounds = (inv.get("coverage_bounds")
                         if isinstance(inv, dict) else None)
            coverage_bounds = (cov_bounds if cov_bounds is not None
                               else unknown_coverage_bounds())
            runs.append({
                "name": child.name,
                "draft": draft,
                "deterministic": deterministic,
                "duplication": _cockpit_json(child / "results"
                                             / "duplication.json"),
                "symbols": sym,
                "edges": edges,
                "coverage_bounds": coverage_bounds,
                "queue_size": len(queue),
                "meter": _cockpit_json(child / "meter.json"),
                "models": (scan_meta.get("config") or {}).get("models") or {},
                # the default a unit's access gate is compared against on
                # the Code library screen is THIS SCAN's own config, never
                # a hardcoded "public" in shell.py.
                "access_gate_default": (scan_meta.get("config") or {}).get(
                    "access_gate_default") or "public",
                "scan_meta": scan_meta,
                "suggest": _cockpit_json(child / "results" / "suggest.json"),
                "ratified": _cockpit_json(child / "map" / "ratified_map.json"),
                "delta": delta,
                "baseline_name": (Path(delta["baseline"]).name
                                  if delta and delta.get("baseline")
                                  else None),
                "merged_clusters": merged,
                "merge_carry": merged_map.get("clusters") or [],
                "harvest_rejected": harvest_rejected,
                "disclosures": disclosures,
                "disclosures_total": disclosures_total,
            })
        except RuntimeError as e:
            # a RuntimeError raised in this block already names its own
            # file in plain words (either _cockpit_json's own message, or
            # the shape check just above) -- pass it through verbatim.
            runs.append({"name": child.name, "error": str(e)})
        except Exception as e:
            # anything else (a KeyError from a genuinely stranger shape,
            # a TypeError, ...) still gets a plain-words message naming
            # the RUN, even though it cannot name a specific file.
            runs.append({"name": child.name,
                        "error": f"{child.name}'s artifacts could not be "
                                 f"read ({type(e).__name__}: {e})"})
    return runs


class _CockpitBuild(tuple):
    """A 3-tuple (html, runs, events) — so every
    `html, runs, events = build_cockpit_html(...)` call site unpacks it
    and the `len(result) == 3` pin checks it — plus one
    extra, non-tuple attribute (`portal_error`) so `_cmd_cockpit` can decide
    its exit code without re-reading and re-validating portal.json a second
    time (one load, one refusal print, two consumers)."""
    def __new__(cls, html, runs, events, portal_error=None):
        self = super().__new__(cls, (html, runs, events))
        self.portal_error = portal_error
        return self


def _load_portal_for_cockpit(runs_dir: Path, portal_path=None):
    """Precedence, highest first: an explicit --portal
    path, then <runs>/portal.json, then absent -> (None, None). A refusal
    returns (None, message) — the Home screen does not render, but every
    other screen still builds.

    An EXPLICIT --portal path that does not
    exist is a REFUSAL (the operator asked for a specific file and it is
    not there — a typo'd path silently building the full-portal-absent
    state would hide the mistake); the IMPLICIT <runs>/portal.json default
    staying silent when absent is intended behavior."""
    if portal_path:
        path = Path(portal_path)
        if not path.exists():
            return None, f"{path}: --portal names a file that does not exist"
    else:
        path = runs_dir / "portal.json"
        if not path.exists():
            return None, None
    try:
        return pt.load_portal(path), None
    except pt.PortalError as e:
        return None, str(e)


def build_cockpit_html(runs_dir, repo_root=None, demo: bool = False,
                       depth: str = "auto", portal_path=None,
                       cockpit_event_probe_base=None):
    """Build the Cockpit shell HTML over every scan run under runs_dir —
    the ONE builder both `ambit cockpit` and `ambit console serve` call, so
    there is exactly one implementation of "read the runs disk and draw the
    shell." Never writes anything; the caller decides what to do with the
    string. Fail-closed per run via load_cockpit_runs: a corrupt run
    artifact yields an honest damaged card, never an aborted build. A
    directory with zero candidate runs still renders (build_shell's
    first-run welcome state) — refusing that case outright is
    `ambit cockpit`'s own CLI behavior, not this builder's.

    Returns (html, runs, events) — the SAME runs/events this call loaded,
    so a caller (the CLI's own summary print, console.py's healthz counts)
    never needs a second pass over the runs directory that could in
    principle observe a different on-disk state than the one just
    rendered.

    `cockpit_event_probe_base` is test-only: production callers
    never pass it, and _cockpit_event_available() derives the real probe
    from the engine's own tree instead. It exists so a seeded fixture can
    pin BOTH the present and absent branches of the tools/cockpit_event.py
    gate without needing a second real checkout to prove the absent one."""
    runs_dir = Path(runs_dir)
    runs = load_cockpit_runs(runs_dir)

    budget = None
    budget_p = runs_dir / "budget.json"
    if budget_p.exists():
        try:
            budget = json.loads(budget_p.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            print(f"warning: {budget_p} unreadable ({e}) — the Finances "
                  f"screen renders as if no budget were set")
            budget = None
        else:
            # valid JSON, wrong shape (a list/string/number) sails through
            # json.loads and would raise inside _finances's own
            # budget.get(...) call, aborting the whole build.
            if budget is not None and not isinstance(budget, dict):
                print(f"warning: {budget_p} is not a JSON object "
                      f"({type(budget).__name__}) — the Finances screen "
                      f"renders as if no budget were set")
                budget = None

    not_records = []                    # positions of event lines that are not records
    events = _load_events(runs_dir, unparsed=not_records)
    _warn_unparsed("events.jsonl", not_records)

    shell_tasks = []
    tasks_p = runs_dir / "tasks.json"
    if tasks_p.exists():
        try:
            shell_tasks = tk.load_manifest(tasks_p)["tasks"]
        except (OSError, ValueError) as e:
            # ValueError also catches json.JSONDecodeError (a subclass);
            # OSError covers a locked/unreadable tasks.json, which would
            # otherwise abort the whole cockpit build instead of just losing Tasks
            print(f"warning: {tasks_p} unreadable ({e}) — the Tasks screen "
                  f"renders none")

    portal, portal_error = _load_portal_for_cockpit(runs_dir, portal_path)
    if portal_error:
        print(f"refused: {portal_error} — the Home screen will not "
              f"render; every other screen still builds")

    resolved_repo_root = _resolve_repo_root(
        Path(repo_root) if repo_root else None)
    # tools/cockpit_event.py is dev-only and never ships in
    # the wheel -- shell.py's binding block may only tell a visitor to run
    # it when THIS build's own ENGINE TREE actually has it (a checkout,
    # never a wheel install), threaded down the same way _library_assets
    # already gates AGENTS.md/README.md on p.exists() -- never re-derived
    # inside shell.py, which has no filesystem of its own to check. NEVER
    # gated on resolved_repo_root: that is --repo-root's own canon-docs
    # root, which a checkout developer legitimately points at somebody
    # else's project, and doing so must not make their own dev tooling
    # disappear.
    cockpit_event_available = _cockpit_event_available(
        cockpit_event_probe_base)
    library = _library_assets(runs_dir, runs, repo_root=resolved_repo_root)
    docs_result = None
    if portal is not None:
        if portal.docs_roots:
            # a separate, deterministic, no-LLM pass --
            # discovered docs land as the exact _library_assets shape, so
            # they flow into lib.assets/lib.mds with zero new rendering
            # code there.
            from . import docs_discovery as dd
            docs_result = dd.discover_all(portal, portal.path)
            library = library + docs_result["assets"]

    feeds_result = None
    if portal is not None:
        # feed snapshots are read once per build, fail-closed
        # per feed — a broken feed arrives as an honest verdict, never an
        # exception (feeds.read_feeds keeps the never-raises promise).
        from . import feeds as fd
        feeds_result = fd.read_feeds(portal)

    action_items_result = None
    if portal is not None:
        # The action-items list, the items awaiting the reader's action:
        # read once per build, never raises — no file is "no list yet",
        # never an alarm.
        from . import action_items as ai
        action_items_result = ai.read_action_items(portal)
    urcode_result = None
    if portal is not None:
        # The UrCode tab's contract: read once per build from the map's
        # out root, never raises — no root, no run, no scan.json is simply
        # no tab.
        from . import urcode as uc
        urcode_result = uc.read_urcode(portal)
    prompts_result = None
    if portal is not None:
        # The Manager screen's standing prompts: copy-ready texts, each
        # declared as a portal entry; read once per build, never raises — no
        # declared root is simply no block.
        from . import prompts as pr
        prompts_result = pr.read_prompts(portal)

    html = build_shell(runs, budget, events, library,
                       tasks=shell_tasks, demo=demo, depth=depth,
                       portal=portal, docs=docs_result,
                       feeds=feeds_result,
                       cockpit_event_available=cockpit_event_available,
                       action_items=action_items_result,
                       urcode=urcode_result,
                       prompts=prompts_result)
    return _CockpitBuild(html, runs, events, portal_error=portal_error)


def _cmd_cockpit(args) -> int:
    """Build the Cockpit SHELL (the one surface, with every screen
    inside) over every scan run found under --runs. Builds ONCE: the
    "no scan runs" refusal below reads the SAME runs list build_cockpit_html
    already loaded, rather than loading the directory a second time just to
    ask "was there anything there" (the double-load class of bug)."""
    runs_dir = Path(args.runs)
    result = build_cockpit_html(
        runs_dir, repo_root=getattr(args, "repo_root", None),
        demo=getattr(args, "demo", False),
        depth=getattr(args, "depth", "auto"),
        portal_path=getattr(args, "portal", None))
    html, runs, events = result
    if not runs:
        print(f"error: no scan runs (map/draft_map.json) found under "
              f"{runs_dir}")
        return EXIT_ERROR

    out_p = Path(args.out) if args.out else runs_dir / "cockpit.html"
    out_p.write_text(html, encoding="utf-8", newline="\n")
    healthy = [r for r in runs if not r.get("error")]
    damaged = [r for r in runs if r.get("error")]
    dmg_clause = f", {len(damaged)} could not be read" if damaged else ""
    print(f"cockpit shell written: {out_p} ({len(healthy)} "
          f"{count_word(len(healthy), 'run', 'runs')}{dmg_clause}, "
          f"{len(events)} {count_word(len(events), 'event', 'events')})")
    # a refused portal.json still builds every OTHER
    # screen (the file above is complete and correct) but the command
    # exits non-zero, so CI and a human both see the degraded state -- the
    # exit code is the difference between "degraded" and "silently
    # degraded".
    return EXIT_ERROR if result.portal_error else 0


def _carry_from_baseline(out_scan: Path, baseline: Path,
                         overwrite: bool, quiet_missing: bool = False) -> int:
    """Ruling carry-over for delta runs: the baseline's HUMAN rulings ride
    over to units that rode over UNCHANGED; fresh/changed units wait for a
    human. Deterministic, no LLM. Auto-invoked at delta-scan completion
    (never overwriting an existing map); explicit via
    `ambit ratify --scan <delta> --carry-from <baseline>` (overwrites)."""
    base_map = _opt_json(Path(baseline) / "map" / "ratified_map.json")
    if not base_map:
        if quiet_missing:
            return 0                    # nothing to carry is NORMAL
        print(f"error: {Path(baseline) / 'map' / 'ratified_map.json'} not "
              f"found — the baseline has no rulings to carry")
        return EXIT_ERROR
    # the unchanged set was computed against the SCAN-TIME baseline — a
    # ruling must never ride over from a baseline this delta was not
    # actually diffed against
    recorded = (_opt_json(out_scan / "results" / "delta.json") or {}) \
        .get("baseline")
    if recorded and Path(recorded).resolve() != Path(baseline).resolve():
        print(f"error: this delta's unchanged set was computed against the "
              f"baseline {recorded} — carry from that run, not "
              f"{baseline}")
        return EXIT_ERROR
    target = out_scan / "map" / "ratified_map.json"
    if target.exists() and not overwrite:
        print("note: this run already has a ratified map — not overwriting "
              "(use `ambit ratify --carry-from` to redo the carry)")
        return 0
    try:
        draft = _load_draft(out_scan)
    except SystemExit as e:
        print(f"error: {e}")
        return EXIT_ERROR
    cache = _opt_json(out_scan / "results" / "extract.cache.json")
    if not cache:
        print("error: no extract cache in this run — ruling carry-over "
              "applies to delta scans (--baseline)")
        return EXIT_ERROR
    unchanged = {u["anchor"] for u in cache.get("units") or []}
    ratified = carry_rulings(base_map, draft, unchanged,
                             baseline_name=Path(baseline).name)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(ratified, indent=1), encoding="utf-8",
                      newline="\n")
    r = ratified["stats"]["ratification"]
    c = r["carried"]
    print(f"rulings carried from {c['from']}: {c['ratified']} ratified + "
          f"{c['disputed']} disputed ride over (unchanged code); "
          f"{r['deferred']} "
          f"{count_word(r['deferred'], 'unit still awaits', 'units still await')}"
          f" a human ruling")
    print(f"ratified map written: {target}")
    return 0


# the cockpit is a STATIC page but disclosures.jsonl appends forever — the
# payload carries the newest slice plus the honest total, never everything
_DISCLOSURE_CAP = 200

# same growth class for events.jsonl: the shell renders
# only the newest 20, so a bounded load changes NOTHING observable — it
# stops a years-old feed from ballooning every cockpit build
_EVENTS_CAP = 200


def _warn_unparsed(label: str, unparsed: list) -> None:
    """Print one warning line for the lines of a JSON-lines file that are not records.
    Logic: names the file, the count and at most five positions with their
    reasons; never a line's own text. Prints nothing when every line was read.

    @param label: what to call the file that was read — its name, with the
                  run folder before it where several runs each hold one (str)
    @param unparsed: the (line number, reason) pairs its reader collected (list of tuple)
    @return: None
    """
    if unparsed:
        print(f"warning: {label}: {len(unparsed)} "
              f"{count_word(len(unparsed), 'line', 'lines')} could not "
              f"be read as a record ({describe_unparsed(unparsed)})")


def _load_events(runs_dir: Path, unparsed: list | None = None) -> list:
    """Return the IDE→Cockpit event feed, its newest _EVENTS_CAP records.
    Logic: a line that is not a record is skipped, never fatal (byte-level
    too, like _load_disclosures), and its position is handed on.

    @param runs_dir: the folder holding events.jsonl (Path)
    @param unparsed: a list that receives (line number, reason) for every line
                     that is not a record, or None to collect none (list or None)
    @return: the newest records, oldest first; empty when the file is absent (list of dict)
    """
    p = runs_dir / "events.jsonl"
    if not p.exists():
        return []
    # the file's bytes are cut where a text read ends a line and each line is decoded
    # on its own, so a line-separator character inside a record stays inside it
    out, not_records = parse_json_lines(p.read_bytes())
    if unparsed is not None:
        unparsed.extend(not_records)
    return out[-_EVENTS_CAP:]


def _load_disclosures(scan_dir: Path, unparsed: list | None = None) -> tuple:
    """Return the gate's append-only disclosure records, for the Cockpit payload (the UI renders them).
    Logic: a line that is not a record is skipped, never fatal, and its
    position is handed on. The bound is declared in the payload as
    disclosures_total, never applied silently.

    @param scan_dir: the scan folder whose map/disclosures.jsonl is read (Path)
    @param unparsed: a list that receives (line number, reason) for every line
                     that is not a record, or None to collect none (list or None)
    @return: (the newest records up to _DISCLOSURE_CAP, how many records the
             file holds); ([], 0) when the file is absent (tuple)
    """
    p = scan_dir / "map" / "disclosures.jsonl"
    if not p.exists():
        return [], 0
    # a torn multi-byte append is one line reported not UTF-8, never a stopped
    # cockpit build and never a record with a character replaced; the bytes are
    # cut where a text read ends a line, so a line-separator character inside a
    # record stays inside it
    out, not_records = parse_json_lines(p.read_bytes())
    if unparsed is not None:
        unparsed.extend(not_records)
    return out[-_DISCLOSURE_CAP:], len(out)


def _merged_clusters(out_scan: Path) -> list:
    return sorted(d.name[len("merge-"):] for d in out_scan.glob("merge-*")
                  if (d / "merge-report.html").exists())


def _write_merged_map(out_scan: Path, cluster: dict, extra: dict = None) -> None:
    """The persisted merge record rulings already have (ratified_map.json) —
    without it a merged cluster would revert to 'ruled' on the next delta
    re-scan. Anchor-keyed; the same anchor set replaces its
    prior record (a re-merge refreshes, never duplicates).

    `extra` carries what a NON-literal lane also has to record — the
    parameterized lane's kind, the ratified proposal's hash, who ratified
    it, and the per-site
    proof counts — so which shape was cut and on whose authority is in the
    record, not only in the report."""
    from . import merge as mg
    p = out_scan / "map" / "merged_map.json"
    data = _opt_json(p) or {"clusters": []}
    rec = {**mg.merge_record(cluster, out_scan.name), **(extra or {})}
    data["clusters"] = [r for r in data.get("clusters") or []
                        if r.get("member_anchors") != rec["member_anchors"]]
    data["clusters"].append(rec)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=1), encoding="utf-8", newline="\n")


def _legacy_merged_map(scan_dir: Path) -> dict:
    """A run that predates merged_map.json still tells its merge story: the
    merge-* marker dirs plus that run's own duplication.json derive the
    records mechanically (the anchor set of the cluster each id names).
    Uses _cockpit_json (not the bare _opt_json) so a corrupt duplication.json
    names itself in the error a cockpit-load caller sees, rather than
    surfacing as a bare, file-less JSONDecodeError."""
    from . import merge as mg
    dup = _cockpit_json(scan_dir / "results" / "duplication.json") or {}
    by_id = {c.get("id"): c for c in dup.get("clusters") or []}
    records = []
    for cid in _merged_clusters(scan_dir):
        c = by_id.get(cid)
        # a same-site PHANTOM merge (one site merged with itself, which an
        # older run's marker dirs can record) is not duplication
        # and must never carry as a merge record
        if c is not None and not is_same_site(c):
            records.append(mg.merge_record(c, scan_dir.name))
    return {"clusters": records}


def _carry_merges_from_baseline(out_scan: Path, baseline: Path) -> None:
    """A merged cluster must stay merged-LOOKING after a delta, like rulings
    do. Quiet when the baseline has no merges (normal). The delta run's OWN
    merge records always win over carried ones for the same anchor set."""
    from . import merge as mg
    baseline = Path(baseline)
    base_map = _opt_json(baseline / "map" / "merged_map.json")
    if not base_map or not base_map.get("clusters"):
        base_map = _legacy_merged_map(baseline)
    if not base_map.get("clusters"):
        return
    dup = _opt_json(out_scan / "results" / "duplication.json")
    ext = _opt_json(out_scan / "results" / "extract.json") or {}
    cur_anchors = {u["anchor"] for u in ext.get("units") or []} or None
    carried = mg.carry_merges(base_map, dup, baseline_name=baseline.name,
                              current_anchors=cur_anchors)
    target = out_scan / "map" / "merged_map.json"
    own = (_opt_json(target) or {}).get("clusters") or []
    own_sets = {tuple(r.get("member_anchors") or []) for r in own}
    records = [r for r in carried["clusters"]
               if tuple(r.get("member_anchors") or []) not in own_sets] + own
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"clusters": records}, indent=1),
                      encoding="utf-8", newline="\n")
    n = len(records) - len(own)
    print(f"merge status carried from {baseline.name}: {n} {count_word(n, 'record', 'records')} — "
          f"matched by member anchors, states built/landed/regressed")


def _cmd_record_landed(args) -> int:
    """The deterministic replacement for hand-editing merged_map.json to
    record a landed merge (a hand edit can record a false success).
    Thin CLI wrapper — resolve/validate/stamp
    all lives in merge.record_landed; this only reads the file, calls it,
    writes the result back, and prints plain words."""
    from . import merge as mg

    out_scan = Path(args.scan)
    map_p = out_scan / "map" / "merged_map.json"
    if not map_p.exists():
        print(f"error: missing merged map at {map_p} — run `ambit merge` "
              f"first; this command only stamps a receipt onto an existing "
              f"BUILT record, it does not create one")
        return EXIT_ERROR
    try:
        merged_map = json.loads(map_p.read_text(encoding="utf-8"))
    except ValueError as e:
        print(f"error: {map_p} is not JSON ({e})")
        return EXIT_ERROR
    if not isinstance(merged_map, dict):
        print(f"error: {map_p} is not a dict at the top level (it is a "
              f"{type(merged_map).__name__}) — not a recognizable merge map")
        return EXIT_ERROR

    r = mg.record_landed(merged_map, args.cluster,
                         client_commit=args.client_commit,
                         deployed_tip=args.deployed_tip,
                         verified_by=args.verified_by,
                         note=args.note, force=args.force)
    if not r["ok"]:
        print(f"refused: {r['reason']}")
        return EXIT_ERROR
    if r["overwritten"]:
        print(f"force: overwriting the existing landed_receipt on "
              f"{args.cluster} with the one just given")

    map_p.write_text(json.dumps(r["map"], indent=1),
                     encoding="utf-8", newline="\n")
    rec = r["record"]["landed_receipt"]
    anchors = ", ".join(r["record"].get("member_anchors") or [])
    print(f"landed receipt recorded: {args.cluster} "
          f"({r['anchor_count']} member "
          f"{count_word(r['anchor_count'], 'anchor', 'anchors')}: {anchors}) -> "
          f"client_commit={rec['client_commit']} "
          f"deployed_tip={rec['deployed_tip']} "
          f"verified_by={rec['verified_by']}")
    return 0


def _accepted_findings(out_scan: Path, ratified: dict) -> list:
    """The accepted work list an Accept All clears for safe-merge: findings
    (≥2 distinct sites) whose every site is ruled, not yet merged, and with
    NO disputed unit — a dispute is the human rejecting the machine, so it
    can never ride into an accepted set."""
    disputed = {u["anchor"] for u in ratified.get("units") or []
                if u.get("status") == "disputed"}
    dup = _opt_json(out_scan / "results" / "duplication.json") or {}
    members_of = {c["id"]: c.get("members") or []
                  for c in dup.get("clusters") or []}
    # carried merge state rides in: a cluster whose change set is already
    # BUILT (or regressed) must never be re-offered as fresh merge work
    merged_map = _opt_json(out_scan / "map" / "merged_map.json") \
        or _legacy_merged_map(out_scan)
    run = {"duplication": dup, "ratified": ratified,
           "merged_clusters": _merged_clusters(out_scan),
           "merge_carry": merged_map.get("clusters") or []}
    return [f for f in audit_findings(run)
            if f["status"] == "ruled"
            and not any(m["anchor"] in disputed
                        for m in members_of.get(f["id"], []))]


def _pin_accepted_task(out: Path, ratified: dict, tasks_arg) -> int:
    """Accept All must produce an ACTION. The ingest pins ONE
    open task per run into the tasks manifest (the Cockpit→IDE direction of
    the events channel); the IDE chat reads it via `ambit tasks`. Nothing
    executes — the task is an instruction carrying the accepted list."""
    from datetime import datetime
    tasks_p = Path(tasks_arg) if tasks_arg else out.parent / "tasks.json"
    findings = _accepted_findings(out, ratified)
    if not findings:
        print("accept-all: no unmerged findings cleared — nothing to hand "
              "the IDE chat, no task pinned")
        return 0
    try:
        manifest = tk.load_manifest(tasks_p)
    except (ValueError, json.JSONDecodeError) as e:
        print(f"error: tasks manifest unreadable — {e}")
        return EXIT_ERROR
    created = datetime.now().strftime("%Y-%m-%dT%H:%M")
    task = tk.upsert_accepted_task(
        manifest, tk.accepted_set_task(out.name, findings, created))
    tk.save_manifest(tasks_p, manifest)
    print(f"accept-all: pinned {task['id']} — {len(findings)} accepted "
          f"{count_word(len(findings), 'finding', 'findings')} "
          f"for the IDE chat -> {tasks_p}")
    print("  the IDE chat reads it with: ambit tasks "
          f"--runs {shell_word(tasks_p.parent)}")
    return 0


def _cmd_ratify(args) -> int:
    """Rulings ingest: you download rulings.json from the Cockpit's
    Audits → Ratify screen (its Download rulings.json button), drop it
    anywhere, and point --rulings at it (default: <scan>/rulings.json).
    Deterministic, no LLM.
    With --carry-from <baseline>, instead CARRIES the baseline's rulings
    onto this delta run's unchanged units. An accept-all export (the page
    stamps it `accept_all`) additionally pins the accepted work list as a
    task — see _pin_accepted_task."""
    out = Path(args.scan)
    if getattr(args, "carry_from", None):
        return _carry_from_baseline(out, Path(args.carry_from),
                                    overwrite=True)
    try:
        draft = _load_draft(out)
    except SystemExit as e:
        print(f"error: {e}")
        return EXIT_ERROR
    rulings_p = Path(args.rulings) if args.rulings else out / "rulings.json"
    if not rulings_p.exists():
        print(f"error: rulings file not found: {rulings_p} — download it "
              f"from the Cockpit's Audits → Ratify screen (its Download "
              f"rulings.json button) and pass its path via --rulings")
        return EXIT_ERROR
    try:
        rulings = json.loads(rulings_p.read_text(encoding="utf-8"))
        prior = _opt_json(out / "map" / "ratified_map.json")
        ratified = build_ratified(draft, rulings, prior)
    except ValueError as e:
        print(f"error: {e}")
        return EXIT_ERROR
    path = out / "map" / "ratified_map.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(ratified, indent=1), encoding="utf-8",
                    newline="\n")
    r = ratified["stats"]["ratification"]
    print(f"ratified map written: {path}")
    print(f"  ratified={r['ratified']} disputed={r['disputed']} "
          f"deferred={r['deferred']} coverage={r['coverage']}")
    ign = ratified["ignored"]
    if ign["bulk"] or ign["queue"] or ign.get("units"):
        print(f"  ignored (unknown ids): bulk={ign['bulk']} "
              f"queue={ign['queue']} units={ign.get('units', [])}")
    if isinstance(rulings, dict) and rulings.get("accept_all"):
        return _pin_accepted_task(out, ratified,
                                  getattr(args, "tasks", None))
    return 0


def _runs_meta(runs_dir: Path) -> list:
    """The minimal runs listing asset collection needs (name + scan meta) —
    lighter than the cockpit's full artifact load."""
    out = []
    for child in sorted(runs_dir.iterdir()) if runs_dir.is_dir() else []:
        meta = _opt_json(child / "scan.json")
        if meta:
            out.append({"name": child.name, "scan_meta": meta})
    return out


def _cmd_mds(args) -> int:
    """The "go get those files" flow: the IDE chat applies
    the Cockpit's exported mds-edits bundle. Allowlisted, control-edge
    enforced, drift-refusing, versioned+diffed — see mds.apply_bundle."""
    from datetime import datetime
    from . import mds as md
    runs_dir = Path(args.runs)
    try:
        bundle_p = Path(args.bundle) if args.bundle \
            else md.newest_downloads_bundle()
        bundle = md.load_bundle(bundle_p)
    except (ValueError, OSError, json.JSONDecodeError) as e:
        print(f"error: {e}")
        return EXIT_ERROR
    assets = _library_assets(
        runs_dir, _runs_meta(runs_dir),
        repo_root=Path(args.repo_root) if args.repo_root else None)
    stamp = datetime.now().strftime("%Y-%m-%dT%H-%M-%S")
    rep = md.apply_bundle(bundle, assets, runs_dir, stamp)
    for a in rep["applied"]:
        print(f"applied: {a['target']} (backup + diff in "
              f"{rep['version_dir']})")
    for u in rep["unchanged"]:
        print(f"unchanged: {u['edit'].get('path', '')} — text identical, "
              f"nothing written")
    for r in rep["refused"]:
        print(f"refused: {r['edit'].get('path', '')} — {r['why']}")
    n_a, n_r = len(rep["applied"]), len(rep["refused"])
    print(f"{n_a} applied · {len(rep['unchanged'])} unchanged · "
          f"{n_r} refused")
    if n_a and rep["version_dir"]:
        print(f"  revert = copy the backup back from {rep['version_dir']}")
    return EXIT_ERROR if n_r else 0


def _cmd_identity(args) -> int:
    """Print the running engine's identity as ONE JSON line, and nothing else.

    The whole of stdout is the line: a reader outside this package takes it
    as one document, so a second line of any kind breaks it. The dict comes
    from `engine_stamp()`, the same producer the free-plane artifacts are
    stamped from, so what the engine reports about itself and what a run
    records about the engine that wrote it cannot drift apart.
    """
    print(json.dumps(engine_stamp()))
    return 0


def _cmd_doctor(args) -> int:
    from . import doctor
    checks = doctor.run_checks(out_dir=getattr(args, "out", None))
    print(doctor.format_report(checks))
    return 1 if doctor.has_hard_failure(checks) else 0


def _cmd_tasks(args) -> int:
    """The Cockpit→IDE channel, read side: list open tasks (pinned first)
    or mark one done. A corrupted manifest is a LOUD error — it must never
    quietly become the work list."""
    from datetime import datetime
    tasks_p = Path(args.runs) / "tasks.json"
    try:
        manifest = tk.load_manifest(tasks_p)
    except (ValueError, json.JSONDecodeError) as e:
        print(f"error: {e}")
        return EXIT_ERROR
    if args.done:
        try:
            t = tk.mark_done(manifest, args.done,
                             datetime.now().strftime("%Y-%m-%dT%H:%M"))
        except ValueError as e:
            print(f"error: {e}")
            return EXIT_ERROR
        tk.save_manifest(tasks_p, manifest)
        print(f"{t['id']} marked done")
        return 0
    open_t = tk.open_tasks(manifest)
    if args.json:
        print(json.dumps(open_t, indent=1))
        return 0
    if not open_t:
        print("no open tasks — the manifest is clear")
        return 0
    for t in open_t:
        pin = "pinned · " if t.get("pinned") else ""
        print(f"{t['id']} [{pin}open] {t.get('title', '')}")
        if t.get("summary"):
            print(f"  {t['summary']}")
        for i in t.get("items") or []:
            print(f"  - {i.get('cluster', '?')}: {i.get('action', '')} · "
                  f"evidence: {i.get('evidence', '')}")
        if t.get("instruction"):
            print(f"  {t['instruction']}")
    return 0


def _cmd_harvest(args) -> int:
    """Run `ambit harvest`; a journal path that names no file, or a stage
    whose earlier results file or draft map is missing, is refused like any
    other: one "error:" line and exit 2."""
    try:
        return _harvest(args)
    except SystemExit as e:
        print(f"error: {e}")
        return EXIT_ERROR


def _harvest(args) -> int:
    out = Path(args.scan)
    not_records = []                    # positions of journal lines that are not records
    records = _journal_records(args.journal, not_records)
    _warn_unparsed(Path(args.journal).name, not_records)
    stage = args.stage

    delta = _opt_json(out / "results" / "delta.json")

    if stage == explain_stage.STAGE:
        # the explain lane's own check, against this run's graph and the run's
        # record of the keys its task asked, over this journal's answers only
        # -- the next scan's carried pass folds in the cache, so the results
        # file never restates a cached answer as this harvest's own; each
        # answer is recorded under the named producer, so the per-file record
        # names the producer its results claim
        try:
            graph = explain_stage.graph_from_run(out)
        except explain_stage.CaptureRefused as e:
            print(f"error: {e}")
            return EXIT_ERROR
        named = (getattr(args, "producer", None) or "").strip() or None
        result = explain_stage.harvest(
            explain_stage.answers_from_journal(records), graph, producer=named,
            asked=explain_stage.read_asked(out))
        lines = sum(len(unit["lines"]) for unit
                    in result["definitions"]["explained"].values())
        summary = (f"files={len(result['explanations'])} lines={lines} "
                   f"missing={len(result['missing'])} "
                   f"invalid={len(result['invalid'])} "
                   f"lines_invalid={len(result['definitions']['invalid'])}")
    elif stage == "extract":
        inv = json.loads((out / "inventory.json").read_text(encoding="utf-8"))
        scan_meta = json.loads((out / "scan.json").read_text(encoding="utf-8"))
        cache = _opt_json(out / "results" / "extract.cache.json")
        targets = (cache["changed"] if cache
                   else [m["path"] for m in inv["manifest"]])
        result = hv.harvest_extract(records, targets,
                                    repo_root=scan_meta["repo"])
        fresh = len(result["units"])
        if cache:      # unchanged files' units ride over from the baseline
            result["units"] = cache["units"] + result["units"]
        summary = (f"units={len(result['units'])} (fresh={fresh}) "
                   f"uncovered={len(result['uncovered'])}")
    elif stage == "cluster":
        ext = _load_result(out, "extract")
        if delta:
            base = json.loads((Path(delta["baseline"]) / "results"
                               / "cluster.json").read_text(encoding="utf-8"))
            result = hv.harvest_cluster_delta(records, base["families"],
                                              delta["unchanged"],
                                              delta["delta"])
        else:
            result = hv.harvest_cluster(records,
                                        [u["anchor"] for u in ext["units"]])
        summary = f"families={len(result['families'])}"
    elif stage == "roles":
        ext = _load_result(out, "extract")
        clu = _load_result(out, "cluster")
        if delta:
            fam_of = {a: f["name"] for f in clu["families"]
                      for a in (f.get("members") or [])}
            dset = set(delta["delta"])
            delta_units = [u for u in ext["units"] if u["anchor"] in dset]
            harvested = hv.harvest_roles(records, clu["families"], [])["roles"]
            base = json.loads((Path(delta["baseline"]) / "results"
                               / "roles.json").read_text(encoding="utf-8"))
            result = hv.merge_roles_delta(base["roles"], harvested,
                                          delta["unchanged"], delta_units,
                                          fam_of)
        else:
            result = hv.harvest_roles(records, clu["families"], ext["units"])
        summary = f"roles={len(result['roles'])}"
    elif stage == "suggest":
        draft = _load_draft(out)
        _, queue = queue_units(draft["units"])
        anchors = [q["anchor"] for q in queue]
        seed = _opt_json(out / "results" / "suggest.base.json")
        if seed:
            fresh_s = hv.harvest_suggest(records, [])
            result = hv.merge_suggest_delta(seed, fresh_s, anchors)
        else:
            result = hv.harvest_suggest(records, anchors)
        summary = (f"suggestions={len(result['suggestions'])} "
                   f"missing={len(result['missing'])} "
                   f"invalid={len(result['invalid'])}")
    else:                                          # vocab | ownership
        ext = _load_result(out, "extract")
        scan_meta = json.loads((out / "scan.json").read_text(encoding="utf-8"))
        anchors = [u["anchor"] for u in ext["units"]]
        if delta:
            dset = set(delta["delta"])
            anchors = [a for a in anchors if a in dset]
        if stage == "vocab":
            allowed = list(scan_meta["config"]["vocabulary"])
            result = hv.harvest_vocab(records, anchors, allowed)
        else:
            allowed = list(scan_meta["config"]["areas"])
            result = hv.harvest_ownership(records, anchors, allowed)
        if delta:
            base = _opt_json(Path(delta["baseline"]) / "results"
                             / f"{stage}.json") or {}
            result = hv.merge_assign_delta(base, result, delta["unchanged"])
        summary = (f"assigned={len(result['assignments'])} "
                   f"missing={len(result['missing'])} "
                   f"invalid={len(result['invalid'])}")

    # --producer (optional, the provenance door): recorded ONLY when
    # the flag was given AND, once stripped of surrounding whitespace,
    # names something -- absence stays absence (the absent-is-not-false
    # law), never an empty or placeholder tool name. A reader downstream
    # (the judged plane's own provenance record) treats a missing
    # "producer" key as "unrecorded", never as a false negative. A value
    # given but blank after stripping (--producer " ", a copy-paste
    # accident) is disclosed with one plain line rather than silently
    # writing an empty/whitespace tool name or silently dropping it
    # unremarked.
    producer = getattr(args, "producer", None)
    if producer is not None:
        producer = producer.strip()
        if producer:
            result["producer"] = {"tool": producer}
        else:
            print("note: --producer was given but blank -- no producer "
                  "recorded")

    path = _result_path(out, stage)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=1), encoding="utf-8", newline="\n")
    print(f"harvested {stage}: {summary} -> {path}")
    return 0


def _force_utf8_console() -> None:
    """A stranger's first `ambit --help` on a stock Windows console (cp1252)
    crashes on the '->' / bullet / em-dash glyphs argparse and our messages
    print — UnicodeEncodeError from the codec, not from us. Reconfigure the
    streams to UTF-8 (with replacement, so a truly hostile terminal degrades
    a glyph instead of crashing). Python 3.7+; a no-op where already UTF-8."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def build_parser() -> argparse.ArgumentParser:
    """The whole CLI surface as one object.

    Split out of main() so the parser tree can be WALKED (the
    CHANGELOG-freshness guard reads it, rather than regexing source or
    help text — a new subcommand cannot then ship undocumented).
    """
    ap = argparse.ArgumentParser(prog="ambit")
    # The value is read from the package's ONE derived source at BUILD
    # time — `from . import` inside the function fetches the attribute
    # on each call, which is what lets a test rebind it and watch a
    # fresh parser answer with the decoy. Never a literal here: a
    # displayed version with its own literal can disagree with the
    # installed package (tests/test_version_identity.py pins this).
    # OFFLINE-ONLY by design — no "newer version available" network
    # check; the no-network promise outranks the convenience.
    from . import __version__ as _pkg_version
    ap.add_argument("--version", action="version", version=_pkg_version)
    sub = ap.add_subparsers(dest="cmd", required=True)

    scan = sub.add_parser("scan", help="read-only scan of a repository")
    scan.add_argument("repo")
    scan.add_argument("--config", default=None, help="scan config (JSON or YAML)")
    scan.add_argument("--vocab", default=None,
                      help="declared family vocabulary file (overrides config)")
    scan.add_argument("--out", default="scans/latest", help="scan output directory")
    scan.add_argument("--baseline", default=None,
                      help="previous scan dir; unchanged files reuse its results")
    scan.add_argument("--deterministic", action="store_true", default=False,
                      help="stop after the free plane ($0.00, no LLM) and "
                           "exit 0")

    demop = sub.add_parser("demo",
                           help="spin the WHOLE experience on the bundled "
                                "sample repo, offline: no key, no network "
                                "connection")
    demop.add_argument("--out", default=None,
                       help="work directory (default: ./ambit-demo)")

    estp = sub.add_parser("estimate",
                          help="MODELED cost band from the file census, "
                               "BEFORE any spend")
    estp.add_argument("repo")
    estp.add_argument("--config", default=None,
                      help="scan config (JSON or YAML)")
    estp.add_argument("--batch", action="store_true",
                      help="model the batch API's halved input price")

    h = sub.add_parser("harvest",
                       help="reduce a workflow journal into stage results")
    h.add_argument("stage", choices=[explain_stage.STAGE] + list(LLM_STAGES))
    h.add_argument("--scan", required=True, help="the scan --out directory")
    h.add_argument("--journal", required=True,
                   help="the workflow run's journal.jsonl")
    h.add_argument("--producer", default=None,
                   help="free text naming the tool/assistant that produced "
                        "this journal, e.g. \"your assistant's name and "
                        "version\" -- any assistant or tool may be named "
                        "here, never required. Recorded on the results "
                        "file's own header so a later reader knows who "
                        "judged it. Omit it and no producer is recorded at "
                        "all -- never a placeholder value")

    rat = sub.add_parser("ratify", help="ingest exported rulings into the "
                                        "authoritative ratified map")
    rat.add_argument("--scan", required=True, help="the scan --out directory")
    rat.add_argument("--rulings", default=None,
                     help="path to the exported rulings.json "
                          "(default: <scan>/rulings.json)")
    rat.add_argument("--carry-from", dest="carry_from", default=None,
                     help="baseline scan dir: carry its rulings onto this "
                          "delta run's UNCHANGED units (fresh/changed units "
                          "still await a human)")
    rat.add_argument("--tasks", default=None,
                     help="tasks manifest an accept-all export pins its "
                          "task into (default: tasks.json beside the --scan "
                          "folder; with --scan . inside it)")

    mdp = sub.add_parser("mds", help="MD instruction-file flows: apply an "
                                     "edits bundle exported from the Cockpit")
    mdp.add_argument("action", choices=["apply"])
    mdp.add_argument("bundle", nargs="?", default=None,
                     help="path to mds-edits.json (default: newest "
                          "mds-edits*.json in ~/Downloads)")
    mdp.add_argument("--runs", required=True,
                     help="the runs directory (asset allowlist + versions "
                          "land here)")
    mdp.add_argument("--repo-root", dest="repo_root", default=None,
                     help="where AGENTS.md/README.md live — default: "
                          "the engine's own source tree when run from a "
                          "checkout; in an installed copy, pass your "
                          "project root explicitly.")

    doc = sub.add_parser("doctor", help="environment self-check: are you "
                                        "ready to scan? (fixes named)")
    doc.add_argument("--out", default=None,
                     help="scan output dir to test writability of "
                          "(default: ./scans)")

    sub.add_parser("identity",
                   help="print the installed engine's identity as one JSON "
                        "line (version and content fingerprint)")

    tks = sub.add_parser("tasks", help="the Cockpit→IDE channel: list open "
                                       "tasks, or mark one done")
    tks.add_argument("--runs", required=True,
                     help="directory holding tasks.json (the runs dir)")
    tks.add_argument("--json", action="store_true",
                     help="machine-readable list of open tasks")
    tks.add_argument("--done", default=None, help="task id to mark done")

    cp = sub.add_parser("cockpit", help="build the static cockpit page over "
                                        "all scan runs in a directory")
    cp.add_argument("--runs", required=True,
                    help="directory whose children are scan run dirs")
    cp.add_argument("--out", default=None,
                    help="output HTML path (default: <runs>/cockpit.html)")
    cp.add_argument("--repo-root", dest="repo_root", default=None,
                    help="where AGENTS.md/README.md live — default: "
                         "the engine's own source tree when run from a "
                         "checkout; in an installed copy, pass your "
                         "project root explicitly.")
    cp.add_argument("--depth", choices=["auto", "full"], default="auto",
                    help="how much of each run to DRAW (the "
                         "page-weight budget): 'auto' caps the long tail of "
                         "every per-run list and summarises runs a newer "
                         "scan superseded, each cut stating exactly what it "
                         "cut; 'full' draws every row. The accept-all "
                         "rulings file covers every open item either way.")
    cp.add_argument("--demo", action="store_true",
                    help="render a visible SYNTHETIC-DEMO banner (the runs "
                         "were filled by no-LLM demo journals)")
    cp.add_argument("--portal", default=None,
                    help="path to portal.json — beats <runs>/portal.json "
                         "when given; lets a team keep their portal config "
                         "in their own repo instead of a scan-output dir")

    cl = sub.add_parser("codelib", help="the byte-stable client-schema "
                                        "export -- reads a scan directory "
                                        "and writes one file, where --out "
                                        "points")
    clsub = cl.add_subparsers(dest="codelib_cmd", required=True)
    cle = clsub.add_parser("export", help="write ONE file at --out: your "
                                          "code-library.json schema "
                                          "exactly, plus additive extras "
                                          "-- no scan, no LLM")
    cle.add_argument("--scan", required=True,
                     help="a completed scan's --out directory (results/"
                          "symbols.json must exist; results/edges.json, "
                          "results/duplication.json, map/ratified_map.json, "
                          "map/draft_map.json are all optional)")
    cle.add_argument("--out", required=True,
                     help="output JSON path")

    pp = sub.add_parser("portal", help="the Cockpit's Home-screen config "
                                       "(portal.json) -- validate it "
                                       "without building")
    psub = pp.add_subparsers(dest="portal_cmd", required=True)
    pc = psub.add_parser("check", help="validate a portal.json and exit -- "
                                       "the edit loop, no cockpit build")
    pc.add_argument("--portal", required=True,
                    help="path to the portal.json to validate")

    mg = sub.add_parser("merge", help="safe-merge executor: consolidate one "
                                      "duplicate cluster under the four-step "
                                      "safety sequence")
    mg.add_argument("--scan", required=True, help="the scan --out directory")
    mg.add_argument("--cluster", required=True, type=_cluster_id_type,
                    help="duplicate cluster id")
    mg.add_argument("--repo", required=True,
                    help="the WORKING COPY the consolidation lands in")
    mg.add_argument("--inputs", default=None,
                    help="JSON file of input argument lists (skips the LLM "
                         "proposal step)")
    mg.add_argument("--journal", default=None,
                    help="journal.jsonl of the characterize workflow run")
    mg.add_argument("--out", default=None,
                    help="artifact directory (default: <scan>/merge-<id>, "
                         "or <scan>/parameterize-<id> with --parameterized); "
                         "the merge may delete the merge-report.html, "
                         "change.patch and pending/ folder there")
    mg.add_argument("--execute", action="store_true",
                    help="authorize RUNNING the scanned repo's code on this "
                         "machine (the characterization step executes each "
                         "copy to pin its behavior)")
    mg.add_argument("--demo", action="store_true",
                    help="run an UNRATIFIED cluster as an explicitly labeled "
                         "demo (production runs only on ratified clusters). "
                         "Never waives a PARAMETERIZED consolidation's own "
                         "ratification — that one has no waiver")
    mg.add_argument("--parameterized", action="store_true",
                    help="propose ONE shared implementation with each "
                         "divergent free name lifted to an explicit "
                         "parameter, for undecorated async def copies in one "
                         "directory. Writes the proposal; with --execute it "
                         "first runs each copy's code, before any "
                         "ratification. Applies it only once a human has "
                         "ratified THAT proposal by content hash; proven per "
                         "call site, never automatic")
    mg.add_argument("--webroot", default=None,
                    help="JSP clusters only: the web app root the include "
                         "path is context-relative to (e.g. webapp)")
    mg.add_argument("--jsp-compile-gate", default=None,
                    help="JSP clusters only: your JSP compile command, e.g. "
                         "'bash scripts/jspc-javac.sh', run in the working "
                         "copy over every edited page; a program in the "
                         "current folder needs its path. It needs no "
                         "--execute, so a script from the repo runs the "
                         "repo's own code. A non-zero exit puts every file "
                         "back; without it the report says the compile proof "
                         "was skipped")

    rl = sub.add_parser("record-landed", help="stamp a landed receipt onto "
                                              "a BUILT merge record by "
                                              "anchor identity (no more "
                                              "hand-edits of merged_map.json)")
    rl.add_argument("--scan", required=True, help="the scan --out directory")
    rl.add_argument("--cluster", required=True, type=_cluster_id_type,
                    help="duplicate cluster id")
    rl.add_argument("--client-commit", required=True,
                    help="the client repo's commit that carries this "
                         "consolidation")
    rl.add_argument("--deployed-tip", required=True,
                    help="the tip the client had deployed at verification "
                         "time")
    rl.add_argument("--verified-by", required=True,
                    help="who confirmed it, e.g. 'release-engineer, YYYY-MM-DD, sha "
                         "match'")
    rl.add_argument("--note", default=None,
                    help="optional free-text note carried on the record")
    rl.add_argument("--force", action="store_true",
                    help="overwrite an EXISTING landed_receipt on this "
                         "record (default: refuse rather than overwrite "
                         "silently)")

    gp = sub.add_parser("gate", help="the prompt-time gate: an MCP server "
                        "IDE assistants query BEFORE generating code")
    gsub = gp.add_subparsers(dest="gate_cmd", required=True)
    gs = gsub.add_parser("serve", help="serve one scan's map over stdio MCP "
                         "for your IDE assistant (see QUICKSTART.md, "
                         "section 6)")
    gs.add_argument("--scan", required=True,
                    help="scan directory whose map the gate answers from")
    gc = gsub.add_parser("check", help="CI check: fail UNDISCLOSED "
                         "regeneration of mapped units in the changed code")
    gc.add_argument("--scan", required=True,
                    help="scan directory (map + disclosures)")
    gc.add_argument("--repo", required=True,
                    help="the repository whose changes are checked")
    gc.add_argument("--base", default="HEAD",
                    help="git base to diff against (default HEAD; in CI "
                    "pass the PR base, e.g. origin/main)")

    cs = sub.add_parser("console", help="the local read-only web mirror of "
                        "the Cockpit -- serves your own machine, writes "
                        "nothing")
    cssub = cs.add_subparsers(dest="console_cmd", required=True)
    css = cssub.add_parser("serve", help="serve the Cockpit shell over "
                           "HTTP, rebuilt in memory whenever the runs dir "
                           "changes -- bound to 127.0.0.1 only, never "
                           "writes cockpit.html or anything else to disk")
    css.add_argument("--runs", required=True,
                     help="directory whose children are scan run dirs "
                          "(same meaning as `ambit cockpit --runs`)")
    css.add_argument("--port", type=_port_type, default=8787,
                     help="TCP port to bind on 127.0.0.1 (default 8787; "
                          "0 lets the OS choose a free port; must be "
                          "0-65535)")
    css.add_argument("--repo-root", dest="repo_root", default=None,
                     help="engine canon override, same meaning as `ambit "
                          "cockpit --repo-root`")
    css.add_argument("--depth", choices=["auto", "full"], default="auto",
                     help="same meaning as `ambit cockpit --depth`")
    css.add_argument("--demo", action="store_true",
                     help="same meaning as `ambit cockpit --demo`")
    css.add_argument("--portal", default=None,
                     help="same meaning as `ambit cockpit --portal`")

    mp = sub.add_parser("map", help="scan a folder of code and open its "
                        "map in the browser",
                        description="scan a folder of code and open its "
                        "map in the browser; the map keeps serving in the "
                        "background and --stop ends it")
    mp.add_argument("repo", help="the repository to map (read-only)")
    mp.add_argument("--port", type=int, default=None,
                    help="serve on this port; without it the map uses "
                         "8787 or, if that is busy, a free port it prints")
    mp.add_argument("--out", default=None,
                    help="where this map's runs and config live (default: "
                         "your user app-data folder -- never inside the "
                         "repo); the map deletes older run-* folders there")
    mp.add_argument("--config", default=None,
                    help="your own scan config, handed to the engine "
                         "verbatim")
    mp.add_argument("--no-open", dest="no_open", action="store_true",
                    default=False, help="do not open a browser -- or set "
                    "AMBIT_NO_BROWSER=1 in the environment")
    mp.add_argument("--once", action="store_true", default=False,
                    help="scan, render, write the page, and exit without "
                         "serving")
    # help text below is
    # byte-identical to ambit_map/cli.py's own --patience row. 3600 and 600
    # are orch.PATIENCE_BUDGET_SECONDS / orch.ENGINE_BUDGET_SECONDS,
    # duplicated BY VALUE -- the --port precedent just above -- so this
    # parser never has to import ambit_map just to build. ambit_map/cli.py's
    # own cmd_map reads this flag with getattr(args, "patience",
    # False), so the row here is all this seam needs; the
    # value threads through map_cli.cmd_map(args) unchanged.
    mp.add_argument("--patience", action="store_true", default=False,
                    help="give the scan a larger time budget (3600s instead "
                         "of 600s) for a repository above the size this map "
                         "is timed for")
    # the single-command surface: the same four flags ambit_map/cli.py's own
    # build_parser carries, byte-identical help text where the wording is
    # shared. Literal defaults are duplicated BY VALUE -- the --patience
    # precedent just above -- so this parser never has to import ambit_map
    # just to build. ambit_map/cli.py's own cmd_map reads every one
    # of these with getattr(args, "<name>", <default>), so the rows
    # here are all this seam needs; the values thread
    # through map_cli.cmd_map(args) unchanged. --idle-minutes defaults to the
    # span a started map waits with nobody looking at it
    # (ambit_map.daemon.PRODUCT_IDLE_MINUTES); an open page says it is still
    # being read, so the span measures nobody there rather than nobody
    # clicking.
    mp.add_argument("--stop", action="store_true", default=False,
                    help="stop the map already running for this repository, "
                         "if any, and exit -- no scan, nothing spawned")
    mp.add_argument("--status", action="store_true", default=False,
                    help="report whether a map is already running for this "
                         "repository, and exit -- no scan, nothing spawned")
    mp.add_argument("--foreground", action="store_true", default=False,
                    help="serve here, blocking, in this terminal -- Ctrl+C "
                         "to stop, no detached child; it opens your browser "
                         "unless --no-open")
    # Mirrored BY VALUE from the map package's own span before an unwatched
    # map ends (its daemon's PRODUCT_IDLE_MINUTES): this parser is built
    # before that package may be imported, so the number is copied rather
    # than read. A copy drifts unless something compares them, and a test
    # does: a wrong value here is silent, because the flag always carries a
    # value, so the fallback in the map's own command never fires -- a
    # default of zero would leave a map started this way running forever
    # while the terminal says it will stop.
    mp.add_argument("--idle-minutes", dest="idle_minutes", type=int, default=30,
                    help="end the map after N minutes with nobody looking at "
                         "it; an open page keeps it alive on its own; 0 or less = never")

    # `ambit mapllm` -- the LLM-assisted map. Every
    # flag below is duplicated BY VALUE from the `map` block just above,
    # same names, same help text, same defaults (the --patience
    # precedent already stated at that block's own comments) -- so this
    # parser never has to import ambit_map just to build, and
    # ambit_map.mapllm.cmd_mapllm(args) reads every one of them with
    # getattr(args, name, default) exactly as ambit_map/cli.py's own
    # cmd_map already does for `map`'s Namespace. `--facts` (the
    # ingestion-contract door a non-Claude assistant writes through) is
    # not wired here; the conductor's own documented "direct results
    # door" (results/<stage>.json written directly) works without it.
    llm = sub.add_parser("mapllm", help="the LLM-assisted map: scan a "
                         "folder of code, admitting the languages the "
                         "deterministic readers do not parse yet; each stage "
                         "waits for your own assistant to run it, and its "
                         "answers are harvested for you",
                         description="scan a folder of code with the LLM "
                         "lane and stranger-language admission on, "
                         "automatically harvesting your assistant's "
                         "results at each stage, then open the map in the "
                         "browser; the map keeps serving in the background "
                         "and --stop ends it")
    llm.add_argument("repo", help="the repository to map (read-only)")
    llm.add_argument("--port", type=int, default=None,
                     help="serve on this port; without it the map uses "
                          "8787 or, if that is busy, a free port it prints")
    llm.add_argument("--out", default=None,
                     help="where this map's runs and config live (default: "
                          "your user app-data folder -- never inside the "
                          "repo); the map deletes older run-* folders there")
    llm.add_argument("--config", default=None,
                     help="your own scan config, handed to the engine "
                          "verbatim")
    llm.add_argument("--no-open", dest="no_open", action="store_true",
                     default=False, help="do not open a browser -- or set "
                     "AMBIT_NO_BROWSER=1 in the environment")
    llm.add_argument("--once", action="store_true", default=False,
                     help="scan, render, write the page, and exit without "
                          "serving")
    llm.add_argument("--patience", action="store_true", default=False,
                     help="give the scan a larger time budget (3600s "
                          "instead of 600s) for a repository above the "
                          "size this map is timed for")
    llm.add_argument("--stop", action="store_true", default=False,
                     help="stop the mapllm map already running for this "
                          "repository, if any, and exit -- no scan, "
                          "nothing spawned")
    llm.add_argument("--status", action="store_true", default=False,
                     help="report whether a mapllm map is already running "
                          "for this repository, and exit -- no scan, "
                          "nothing spawned")
    llm.add_argument("--foreground", action="store_true", default=False,
                     help="serve here, blocking -- Ctrl+C to stop, no "
                          "detached child; it opens your browser unless "
                          "--no-open")
    # The same mirrored span, for the same reason, pinned by the same test.
    llm.add_argument("--idle-minutes", dest="idle_minutes", type=int,
                     default=30,
                     help="end the map after N minutes with nobody looking at "
                          "it; an open page keeps it alive on its own; 0 or less = never")

    m = sub.add_parser("meter", help="record a stage's token cost")
    m.add_argument("stage")
    m.add_argument("--scan", required=True)
    m.add_argument("--output-tokens", type=int, required=True,
                   help="the workflow's budget-metered output tokens")
    m.add_argument("--total-tokens", type=int, required=True,
                   help="the run's total subagent tokens")
    return ap


def main(argv=None) -> int:
    # Windows looks for a bare program name such as "git" in the current
    # folder before PATH unless this variable is set; every program this
    # process starts inherits it
    os.environ.setdefault("NoDefaultCurrentDirectoryInExePath", "1")
    _force_utf8_console()
    ap = build_parser()
    args = ap.parse_args(argv)
    if args.cmd == "demo":
        return _cmd_demo(args)
    if args.cmd == "estimate":
        return _cmd_estimate(args)
    if args.cmd == "scan":
        return _cmd_scan(args)
    if args.cmd == "meter":
        return _cmd_meter(args)
    if args.cmd == "ratify":
        return _cmd_ratify(args)
    if args.cmd == "tasks":
        return _cmd_tasks(args)
    if args.cmd == "mds":
        return _cmd_mds(args)
    if args.cmd == "identity":
        return _cmd_identity(args)
    if args.cmd == "doctor":
        return _cmd_doctor(args)
    if args.cmd == "cockpit":
        return _cmd_cockpit(args)
    if args.cmd == "codelib":
        return _cmd_codelib(args)
    if args.cmd == "portal":
        return _cmd_portal(args)
    if args.cmd == "merge":
        return _cmd_merge(args)
    if args.cmd == "record-landed":
        return _cmd_record_landed(args)
    if args.cmd == "gate":
        return _cmd_gate(args)
    if args.cmd == "console":
        return _cmd_console(args)
    if args.cmd == "map":
        return _cmd_map(args)
    if args.cmd == "mapllm":
        return _cmd_mapllm(args)
    if args.cmd == "harvest":
        return _cmd_harvest(args)
    # THE FALLTHROUGH REFUSAL: every registered command has its own explicit
    # arm above, and anything else gets a plain-words refusal here instead
    # of a traceback. A default arm would hand a crafted or corrupted
    # Namespace naming any OTHER cmd to a command whose attributes (such as
    # args.stage, args.scan, args.journal) that Namespace does not carry,
    # raising a bare AttributeError.
    print(f"unknown command {args.cmd!r} — run `ambit --help` for the "
          f"commands")
    return EXIT_ERROR


def _cmd_portal(args) -> int:
    """`ambit portal check` -- the edit loop:
    validate a portal.json without touching a cockpit build. Prints the
    exact same plain-words refusal `ambit cockpit` would print, so a team
    iterating on their config never needs a runs directory to see it."""
    if args.portal_cmd == "check":
        try:
            cfg = pt.load_portal(args.portal)
        except pt.PortalError as e:
            print(f"refused: {e}")
            return EXIT_ERROR
        n = len(cfg.groups)
        print(f"portal.json OK: v{cfg.v}, {n} "
              f"{count_word(n, 'group', 'groups')}")
        return 0
    return EXIT_ERROR


def _cmd_gate(args) -> int:
    from .gate import GateError
    try:
        if args.gate_cmd == "check":
            from .gate_check import format_findings, gate_check
            result = gate_check(args.scan, args.repo, base=args.base)
            print(format_findings(result))
            if result["ok"]:
                return 0
            # `ok` alone collapses two different CI
            # outcomes that need different rc's — a CONFIRMED undisclosed
            # regeneration (block the merge) vs. mapped unit(s) the check
            # could not verify, or changed file(s) it did not read (a blind
            # spot, not a proven leak; re-scan, or make the file readable,
            # and try again). Conflating them under one exit code
            # either cries wolf on every stale map or, worse, silently
            # passes CI while an attacker-enumerable blind spot stands.
            undisclosed = any(not f["disclosed"] for f in result["findings"])
            return EXIT_ERROR if undisclosed else EXIT_GATE_UNVERIFIED
        from . import gate_server
        gate_server.serve(args.scan)
    except GateError as e:
        print(f"error: {e}")
        return EXIT_ERROR
    return 0


def _cmd_codelib(args) -> int:
    """`ambit codelib export` -- reads a completed scan directory and
    writes ONE file, the code-library.json schema export. Never
    scans, never calls an LLM, never touches the source tree."""
    from . import codelib
    if args.codelib_cmd == "export":
        scan_dir = Path(args.scan)
        if not scan_dir.is_dir():
            print(f"error: no such scan directory: {scan_dir}")
            return EXIT_ERROR
        try:
            payload = codelib.write_codelib_export(scan_dir, args.out)
        except codelib.ExportError as e:
            print(f"error: {e}")
            return EXIT_ERROR
        totals = payload['totals']
        print(f"codelib export: {totals['units']} "
              f"{count_word(totals['units'], 'unit', 'units')}, "
              f"{totals['methods']} "
              f"{count_word(totals['methods'], 'method', 'methods')}, "
              f"{totals['include_edges']} "
              f"{count_word(totals['include_edges'], 'include edge', 'include edges')}, "
              f"{totals['tables']} "
              f"{count_word(totals['tables'], 'table', 'tables')} -> {args.out}")
        return 0
    return EXIT_ERROR


def _cmd_console(args) -> int:
    """`ambit console serve` -- lazily imports .console the same way
    _cmd_gate lazily imports .gate_server: the parser tree must build (and
    --help must work) without ever touching http.server."""
    from . import console as con
    if args.console_cmd == "serve":
        runs_dir = Path(args.runs)
        if not runs_dir.is_dir():
            # the SAME refusal `ambit cockpit` gives a nonexistent --runs:
            # serve mode still needs SOMETHING to point at on disk, even
            # though (unlike cockpit) an EXISTING-but-empty dir is fine --
            # serve can just show the welcome state until a scan lands.
            print(f"error: no scan runs (map/draft_map.json) found under "
                  f"{runs_dir}")
            return EXIT_ERROR
        resolved = runs_dir.resolve()
        print(f"ambit console: --runs resolved to {resolved}")
        if not load_cockpit_runs(runs_dir):
            print(f"  no scan runs found yet under {resolved} -- the "
                  f"Cockpit will show its first-run welcome screen until "
                  f"one appears")
        return con.serve(str(runs_dir), port=args.port,
                         repo_root=args.repo_root, depth=args.depth,
                         demo=args.demo, portal_path=args.portal)
    return EXIT_ERROR


def _cmd_map(args) -> int:
    """`ambit map` -- a sanctioned lazy seam onto the ambit_map product
    package: a deferred import inside this function's own body, so the
    parser tree builds -- and every other command still works -- with
    ambit_map absent, deleted, or unfinished."""
    try:
        from ambit_map import cli as map_cli
    except ImportError as e:
        if (e.name or "").split(".")[0] != "ambit_map":
            raise
        print("this install has no map product — the engine works "
              "without it; install the ambit_map package to use ambit map")
        return EXIT_ERROR
    return map_cli.cmd_map(args)


def _cmd_mapllm(args) -> int:
    """`ambit mapllm` -- a sanctioned lazy seam onto the ambit_map product
    package, the SAME shape as _cmd_map's own seam just above: a
    deferred import inside this function's own body, so the parser tree
    builds -- and every other command still works -- with ambit_map
    absent, deleted, or unfinished. Granted its own entry in
    tests/test_import_boundaries.py's SEAM_FUNCTIONS_BY_TARGET[MAP],
    alongside _cmd_map, never merged into one name -- each product
    command keeps its own visible grant."""
    try:
        from ambit_map import mapllm as mapllm_cli
    except ImportError as e:
        if (e.name or "").split(".")[0] != "ambit_map":
            raise
        print("this install has no map product — the engine works "
              "without it; install the ambit_map package to use ambit "
              "mapllm")
        return EXIT_ERROR
    return mapllm_cli.cmd_mapllm(args)


def _cmd_meter(args) -> int:
    out = Path(args.scan)
    path = out / "meter.json"
    meter = (json.loads(path.read_text(encoding="utf-8"))
             if path.exists() else {"stages": {}})
    meter["stages"][args.stage] = {"output_tokens": args.output_tokens,
                                   "total_tokens": args.total_tokens}
    path.write_text(json.dumps(meter, indent=1), encoding="utf-8", newline="\n")
    print(f"metered {args.stage}: output={args.output_tokens} "
          f"total={args.total_tokens}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
