"""The demo kit. `ambit demo` spins the WHOLE experience on the bundled
sample repo in one command, with no API key and no network: it generates the
sample, drives the real scan -> harvest -> cockpit pipeline, and hands back a
Cockpit page to open. The LLM stages are filled by SYNTHETIC journals
fabricated from the scan's own manifest (the same no-LLM technique the install
smoke and corpus harness use), so a first look can say "show me" and get
the real surface in seconds. The synthetic origin is labelled, never hidden.

Run:  ambit demo [--out <dir>]
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from . import sample
from .shell_word import shell_word

_PENDING = re.compile(r"stage '(\w+)' is awaiting LLM results")   # captures the paused stage's name

# the directory that holds THIS ambitgraph package — site-packages for a
# wheel install, the repo root for a source checkout
_PKG_PARENT = str(Path(__file__).resolve().parents[1])


def _run(args, cwd=None):
    """Run an ambitgraph subcommand as a subprocess, pinned to this package.
    Logic: builds a PYTHONPATH that points at this package's own location and runs
    with -P so the subprocess's cwd is never searched first.

    @param args: the ambitgraph subcommand and its arguments, as argv after the
             module name (list of str)
    @param cwd: the subprocess's working directory, or None for the current one
             (str or Path or None)
    @return: the completed subprocess, captured as text (subprocess.CompletedProcess)
    @raises RuntimeError: when the subprocess exceeds the 300-second timeout
    """
    # Pin the child to the SAME ambitgraph the parent is running: PYTHONPATH
    # points at this package's own location, and -P blocks the cwd from being
    # prepended — so a source tree sitting on the cwd can never shadow an
    # installed wheel (the wheel-shadow class guarded by smoke_install.py),
    # while a not-installed source checkout still resolves via PYTHONPATH.
    pp = _PKG_PARENT                       # pp: this call's PYTHONPATH value
    if os.environ.get("PYTHONPATH"):
        pp += os.pathsep + os.environ["PYTHONPATH"]   # append the caller's existing PYTHONPATH after it
    env = {**os.environ, "PYTHONPATH": pp}   # child env: os.environ with PYTHONPATH set
    # the child is the ambitgraph command line, which sets its own streams to
    # UTF-8 whatever the console code page is, so its output is read back as
    # UTF-8: decoded in the locale's encoding, a path holding letters that
    # encoding lacks is misread, or fails to decode and the output is lost
    try:
        return subprocess.run([sys.executable, "-P", "-m", "ambitgraph",
                               *args], capture_output=True, text=True,
                              encoding="utf-8", errors="replace",
                              timeout=300, cwd=cwd, env=env)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"'{args[0]}' timed out after 300s")   # names the subcommand that timed out


def synthetic_journal(stage: str, out: Path) -> str:
    """Return a synthetic LLM-stage journal fabricated from the sample's own
    planted units.
    Logic: anchors every entry on the REAL hook names (sample.PLANTED), since
    the deterministic fingerprinter locates a unit by greping the file for
    its hook — a fake anchor would leave every unit unanchored and the demo's
    headline duplicate (dup001) would never appear.

    @param stage: the stage awaiting a journal — "extract", "cluster",
             "roles" or "suggest" (str)
    @param out: the scan's output directory, read for its inventory and
             scan manifest (Path)
    @return: one JSON-lines journal for that stage; an empty result record
             for any other stage name (str)
    """
    # inv: the scan's parsed inventory
    inv = json.loads((out / "inventory.json").read_text(encoding="utf-8"))
    repo = json.loads((out / "scan.json").read_text(encoding="utf-8"))["repo"]   # the scanned repo's path
    manifest = {m["path"] for m in inv["manifest"]}   # every file path this scan's inventory covered
    # keep only the planted (path, hook) pairs whose file is in this scan
    planted = [(p, h) for p, h in sample.PLANTED if p in manifest]
    # anchors: "path::hook" per planted pair, the fingerprinter's unit key
    anchors = [f"{p}::{h}" for p, h in planted]

    def rec(label, value):
        """Return one journal result line as JSON.

        @param label: the result's label, as the journal format expects (str)
        @param value: the result's payload (dict)
        @return: the JSON-encoded line (str)
        """
        return json.dumps({"type": "result", "label": label, "value": value})
    if stage == "extract":
        # one "unclear" component unit per planted hook, plus the files it was read from
        return rec("X0", {
            "files_read": [f"{repo}/{p}" for p in sorted(manifest)],
            "units": [{"file": f"{repo}/{p}", "anchor": h,
                       "granularity": "component", "reuse_role": "unclear",
                       "name_hint": h, "evidence": "demo"}
                      for p, h in planted]})
    if stage == "cluster":
        # two JSONL records: the planted anchors as one family, and that family as
        # the single group the next stage reads
        return (rec("F0", {"shard": "S0", "families": [
                    {"id": "S0.F0", "name": "demo-family",
                     "members": anchors}]})
                + "\n" + rec("U", {"groups": [
                    {"name": "demo-family", "ids": ["S0.F0"]}]}))
    if stage == "roles":
        # a: one planted anchor key; one filler/low-confidence role recorded per anchor
        return rec("R0", {"members": [{"anchor": a, "role": "filler",
                                       "confidence": "low"} for a in anchors]})
    if stage == "suggest":
        # a: one planted anchor key; one "keep" ruling recorded per anchor
        return rec("S0", {"assessments": [{"anchor": a, "ruling": "keep",
                                           "rationale": "demo"}
                                          for a in anchors]})
    return rec("Z0", {})


def run_demo(work, emit=print) -> dict:
    """Generate the sample repo, run the offline scan/harvest/cockpit pipeline, and ask
    the gate for one demo verdict on the result.
    Logic: builds the sample, drives scan+harvest rounds (feeding a synthetic journal
    for each stage the scan pauses on) until the scan settles, builds the Cockpit page,
    then resolves one gate query against the result.

    @param work: the directory to generate the demo under (str or Path)
    @param emit: called with each plain-text progress line (callable)
    @return: {"repo", "scan_out", "cockpit", "walkthrough"}, all paths as str;
             "walkthrough" is None when the bundled walkthrough file is not
             present beside this module (dict)
    @raises RuntimeError: when a scan round, a harvest or the cockpit build fails, or
             the scan does not settle within 12 rounds
    """
    work = Path(work).resolve()   # the demo's own output directory, as an absolute path
    work.mkdir(parents=True, exist_ok=True)
    repo = work / "ledgerette"
    sample.make(repo)
    emit(f"1/4  generated the sample repo 'ledgerette'  ({repo})")

    scans = work / "scans"
    out = scans / "ledgerette"
    journal = work / "journal.jsonl"

    emit("2/4  scanning (LLM stages filled by SYNTHETIC demo journals — "
         "no key, no network connection)")
    settled = False
    for _ in range(12):
        r = _run(["scan", str(repo), "--out", str(out)])   # r: this round's scan result
        if r.returncode == 0:
            settled = True
            break
        if r.returncode != 3:
            raise RuntimeError(f"scan failed: {(r.stdout + r.stderr)[-400:]}")  # last 400 chars, combined
        m = _PENDING.search(r.stdout)   # m: the pause message, naming the awaited stage
        if not m:
            raise RuntimeError("scan paused without naming a stage")
        stage = m.group(1)
        journal.write_text(synthetic_journal(stage, out), encoding="utf-8")
        h = _run(["harvest", stage, "--scan", str(out),   # h: harvest result
                  "--journal", str(journal)])
        if h.returncode != 0:
            raise RuntimeError(f"harvest {stage} failed: "
                               f"{(h.stdout + h.stderr)[-400:]}")  # last 400 chars, combined
        emit(f"       · {stage} stage done")
    if not settled:
        raise RuntimeError("scan did not settle in 12 rounds")

    emit("3/4  building the Cockpit")
    page = scans / "cockpit.html"
    # c: this call's cockpit-build result
    c = _run(["cockpit", "--runs", str(scans), "--out", str(page), "--demo"])
    if c.returncode != 0 or not page.exists():
        raise RuntimeError(f"cockpit failed: {(c.stdout + c.stderr)[-400:]}")  # last 400 chars, combined

    # drop the walkthrough beside the cockpit so it is ALWAYS present — even
    # for a wheel-only install where the repo's WALKTHROUGH.md is absent
    walk = work / "WALKTHROUGH.md"
    # src: this package's own bundled copy, if present
    src = Path(__file__).with_name("WALKTHROUGH.md")
    if src.exists():
        walk.write_text(src.read_text(encoding="utf-8"), encoding="utf-8",
                        newline="\n")

    # the gate, live on the demo scan: ask it about the
    # planted duplicate and show the honest verdict (a demo map is a DRAFT,
    # so the gate refuses to green-light until a human ratifies)
    try:
        from .gate import load_gate_context, resolve_intent
        # ctx: the gate's world (ratified/draft map) for this scan
        ctx = load_gate_context(out)
        # the description must match the planted build_summary pair, or the
        # verdict scores UNMAPPED instead of CONTESTED and the WALKTHROUGH's
        # literal script breaks
        # r: the gate's verdict for the query below
        r = resolve_intent("build the weekly summary report", ctx)
        # reason is only set on CONTESTED — gloss the other verdicts by
        # what each actually means, never with a one-size-fits-all string
        # why: CONTESTED's own reason, else a per-verdict gloss, else a generic pointer
        why = r.get("reason") or {
            "reuse": "a ratified unit covers it",
            "unmapped": "nothing in the map covers this",
        }.get(r["verdict"], "see the gate's guidance")
        emit(f"      gate verdict: {r['verdict'].upper()} ({why})")  # the verdict in upper case, with its reason
        emit(f"      plug the gate into your IDE assistant:  "
             f"ambit gate serve --scan {shell_word(out)}   (see QUICKSTART.md, section 6)")
    except Exception:                  # the demo never dies on the extra leg
        pass

    emit("4/4  done")
    return {"repo": str(repo), "scan_out": str(out), "cockpit": str(page),
            "walkthrough": str(walk) if src.exists() else None}
