"""The pre-scan cost model. `ambit estimate` turns a file census into a
MODELED dollar BAND before any LLM spend — the "the first scan meters YOUR
repo" promise made real ahead of the run.

Method discipline (labels everywhere):
- MEASURED: the per-byte token rates below, taken from two real scans
  (run-a 29.0 MB, run-b 1.9 MB; meter.json), and the price sheet
  (`cockpit.RATES`, dated).
- MODELED: projecting those rates onto a new repo's census, and widening the
  measured range by MARGIN to a band.
- ASSUMED: that a new repo's token/byte behaves like the calibration runs.
  A repo of all-huge files (read strategically) or all-tiny files can fall
  outside the band — that is why it is a band, not a number.

DELTA re-scans (a --baseline given) are a special case for one stage only:
roles cost tracks the number of ROLES JOBS the delta opens, not bytes
(tokens/byte swings widely across runs while tokens/JOB stays in a narrow
band). `estimate_scan(..., roles_jobs=...)` prices the roles row from
a predicted JOB count instead of the byte census, using the SAME
two-MEASURED-endpoints idiom as every other stage — see
CALIBRATION_ROLES_DELTA and predict_delta_roles_jobs below.

A FAMILY count is not a JOB count —
`emit.emit_roles` chunks every family into `ceil(members / ROLES_JOB_MEMBERS)`
jobs, so pricing the raw family count would under-quote a delta that
concentrates many changed members into one big family, the exact
direction delta pricing exists to prevent. `_job_band`'s high
end is the WIDER of two MEASURED correctives — see FAMILY_JOB_RATIO_HIGH
below.

The cold-scan byte model (CALIBRATION, no baseline) prices by bytes alone: predicting
job counts needs the baseline's OWN family map, which does not exist for a
cold scan.
"""
import json
import math
from pathlib import Path

from .config import DEFAULT_MODELS
from .cockpit import RATES
from .emit import ROLES_JOB_MEMBERS
from .explain import count_word

# Per stage, TWO MEASURED (tokens-per-byte, output-token-share) pairs — one
# from each calibration run — kept together so each band endpoint stays
# INTERNALLY consistent (a run's tok/byte pairs with ITS OWN output share, not
# a blended average, which would desync the pair). run-a is the 29 MB
# scan, run-b the 1.9 MB scan (meter.json + inventory.json). Only the
# four always-on stages are modeled; vocab/ownership fire only when declared,
# suggest only on a non-empty queue — all additive and small next to
# extract+roles.
CALIBRATION = {
    "extract": {"a": (0.6009, 0.1118), "b": (1.1344, 0.3225)},
    "cluster": {"a": (0.0594, 0.4948), "b": (0.1679, 0.3375)},
    "roles":   {"a": (0.6364, 0.1406), "b": (1.6826, 0.1656)},
    "suggest": {"a": (0.0196, 0.3304), "b": (0.0248, 0.5872)},
}

MARGIN = 0.10          # widen the measured cost range ±10% into the band

# Stages the band names but cannot price yet. The explain stage is priced from
# definition text and file excerpts, and no measured run calibrates that rate,
# so its row carries no number and states why; it never enters the band's sum.
# The band names these stages only when the run asks for them.
UNMEASURED_STAGES = ("explain",)
UNMEASURED_BASIS = ("UNMEASURED: priced from definition text and file excerpts "
                    "once two measured runs calibrate it; not in this band")

# The roles stage's per-family-JOB pricing for a DELTA re-scan. TWO MEASURED
# endpoints, same idiom as CALIBRATION above but tokens-per-JOB instead of
# tokens-per-byte: run-a-delta3 (22 roles jobs, 1,064,960 roles tokens — the
# small-delta end) and run-a-delta2 (217 roles jobs, 18,521,956 roles tokens
# — the large-delta end). tokens/job = total_tokens / jobs; out_frac =
# output_tokens / total_tokens (measured from the two runs' meter
# files). The fit is jobs-only: a two-term jobs+bytes fit on
# these two points solves to a negative per-byte coefficient (physically
# meaningless).
CALIBRATION_ROLES_DELTA = {
    "lo": (48407.27, 0.0856),   # run-a-delta3: 1,064,960 tok / 22 jobs
    "hi": (85354.64, 0.1315),   # run-a-delta2: 18,521,956 tok / 217 jobs
}

# The predicted roles-JOB band's high end must not be a bare family count:
# a FAMILY count is not a JOB count -- emit_roles chunks
# each family into ceil(members / ROLES_JOB_MEMBERS) jobs (emit.py), so a
# family-count model alone under-quotes. Two
# MEASURED correctives, widest kept:
#  (a) FAMILY_JOB_RATIO -- jobs-per-touched-family actually emitted, across
#      six calibration runs (222/180=1.2333, 43/28=1.5357, 10/10=1.0,
#      217/186=1.1667, 22/22=1.0, 13/13=1.0). Catches recluster
#      spread the baseline lookup cannot see ahead of the scan.
#  (b) the touched known families' OWN baseline member counts, chunked at
#      ROLES_JOB_MEMBERS -- the same arithmetic emit_roles itself runs, on
#      data predict_delta_roles_jobs already has loaded. Catches one big
#      family alone (ratio 1.5357x on a single family rounds to 2 jobs; a
#      111-member family needs 4 -- checked against two calibration
#      deltas).
# (a) alone reproduces the actual job counts of all four calibration deltas
# inside its band; (b) alone does not (it lacks the recluster/new-file
# margin). The band takes the max of both, which holds on BOTH the four
# calibration deltas AND the two single-family cases.
FAMILY_JOB_RATIO_LOW = 1.0          # every calibration run's floor: >=1 job/family
FAMILY_JOB_RATIO_HIGH = 43 / 28     # the highest measured ratio: ~1.5357


def _rate_for(stage: str, models: dict | None):
    base = DEFAULT_MODELS.get(stage, {"model": "sonnet"})
    model = {**base, **((models or {}).get(stage) or {})}["model"]
    if model not in RATES:
        # never silently fall back to a CHEAPER rate — that would understate
        # a cost band, the one direction that must never happen
        raise ValueError(f"unknown model {model!r} for stage {stage!r} — "
                         f"no list price; known: {sorted(RATES)}")
    return model, RATES[model]


def _stage_cost(n: int, coeff: float, out_frac: float,
                rin: float, rout: float, batch: bool) -> float:
    """n is bytes for the byte-priced stages, family JOBS for delta roles —
    the arithmetic (tokens = n * coeff, split by out_frac) is identical."""
    total = n * coeff
    out_t = total * out_frac
    in_t = total - out_t
    in_mult = 0.5 if batch else 1.0          # batch API halves INPUT price
    return (in_t * rin * in_mult + out_t * rout) / 1e6


def _row(stage: str, model: str, rin: float, rout: float,
        n_lo: int, n_hi: int, endpoints, batch: bool) -> dict:
    """A band row from two MEASURED (rate, out-share) endpoints applied to a
    [n_lo, n_hi] count range. n_lo == n_hi for the byte-priced stages (one
    known census number); n_lo < n_hi for delta roles (a predicted job
    RANGE — both the rate and the count are uncertain, so every combination
    of count-bound x endpoint is checked and the widest span kept)."""
    costs = [_stage_cost(n, tpb, of, rin, rout, batch)
             for n in {n_lo, n_hi} for tpb, of in endpoints]
    lo, hi = min(costs) * (1 - MARGIN), max(costs) * (1 + MARGIN)
    return {"stage": stage, "model": model,
            "low": round(lo, 2), "high": round(hi, 2)}


def _job_band(known_families: int, known_files: int, new_files: int,
              known_chunk_jobs: int | None = None) -> dict:
    """The predicted roles JOB count for a delta, from the changed-file
    counts, the family count the baseline already knows, and (when the
    caller has it — see predict_delta_roles_jobs) the touched families' own
    baseline member counts.

    MEASURED: known_families — families the baseline's own units, at the
    changed files it already has a record of (known_files), belong to.
    known_chunk_jobs — those same families' member counts chunked at
    ROLES_JOB_MEMBERS, i.e. the actual emit_roles arithmetic applied to data
    already on hand. Defaults to known_families (one job per family) for
    callers with no per-family size data, e.g. direct unit tests.
    ASSUMED: new_files (no baseline record — the extraction hasn't run yet,
    so their family is unknowable pre-scan) touch families at the SAME
    average rate the known files did. LOW assumes they add none (join
    already-touched families, at one job each — families never SHRINK a job
    count). HIGH is the WIDER of two MEASURED correctives (see
    FAMILY_JOB_RATIO_HIGH above the calibration table): the family->job
    ratio observed across six calibration runs, and known_chunk_jobs plus
    one job per assumed new family. Two terms because either alone
    under-quotes a case: the ratio alone misses a single big known family
    (chunking, which a delta touching one large family shows); the chunk
    count alone misses recluster spread into families the baseline lookup
    cannot see (a delta with new_files==0 leaves no other source of
    headroom). With zero known files to measure a rate
    from, the fallback is one new family per new file — the most
    conservative single-file assumption available."""
    if known_chunk_jobs is None:
        known_chunk_jobs = known_families
    density = (known_families / known_files) if known_files else 1.0
    extra = math.ceil(density * new_files)
    families_high = known_families + extra
    ratio_high = math.ceil(families_high * FAMILY_JOB_RATIO_HIGH)
    chunk_high = known_chunk_jobs + extra
    low = math.ceil(known_families * FAMILY_JOB_RATIO_LOW)
    high = max(ratio_high, chunk_high)
    return {"low": low, "high": high,
            "known_families": known_families, "known_files": known_files,
            "new_files": new_files, "density": round(density, 4),
            "extra": extra, "known_chunk_jobs": known_chunk_jobs}


def predict_delta_roles_jobs(changed_files, baseline_dir) -> dict:
    """_job_band's file-reading wrapper: looks up each changed file's family
    in the BASELINE map (results/extract.json for the file's units,
    results/cluster.json for their family and — same read, no extra I/O —
    that family's total member count). A file absent from the baseline's
    own units is NEW (no family yet). Best-effort: a missing or unreadable
    baseline degrades to "every changed file is new" rather than raising —
    a cost hint must never crash the scan (as cli._print_cost_band does)."""
    baseline_dir = Path(baseline_dir)
    try:
        base_ext = json.loads((baseline_dir / "results" / "extract.json")
                              .read_text(encoding="utf-8"))
    except (OSError, ValueError):
        base_ext = {"units": []}
    try:
        base_clu = json.loads((baseline_dir / "results" / "cluster.json")
                              .read_text(encoding="utf-8"))
    except (OSError, ValueError):
        base_clu = {"families": []}

    fam_of = {}
    fam_size = {}
    for f in base_clu.get("families") or []:
        name = f.get("name", "")
        if name in ("singletons", "unassigned"):
            continue          # emit_roles never opens a job for these
        members = f.get("members") or []
        fam_size[name] = len(members)
        for a in members:
            fam_of.setdefault(a, name)

    files_by_path = {}
    for u in base_ext.get("units") or []:
        files_by_path.setdefault(u.get("file"), []).append(u.get("anchor"))

    known_files = [f for f in changed_files if f in files_by_path]
    new_files = [f for f in changed_files if f not in files_by_path]
    known_families = {fam_of[a] for f in known_files for a in files_by_path[f]
                      if a in fam_of}
    known_chunk_jobs = sum(math.ceil(fam_size.get(name, 1) / ROLES_JOB_MEMBERS)
                           for name in known_families)

    band = _job_band(len(known_families), len(known_files), len(new_files),
                     known_chunk_jobs=known_chunk_jobs)
    families_word = count_word(band["known_families"], "family", "families")
    known_word = count_word(len(known_files), "file", "files")
    jobs_word = count_word(band["known_chunk_jobs"], "job", "jobs")
    new_word = count_word(len(new_files), "file", "files")
    touch_word = count_word(len(new_files), "touches", "touch")
    band["basis"] = (
        f"MEASURED: {band['known_families']} {families_word} touched by "
        f"{len(known_files)} changed {known_word} already in the baseline "
        f"map — "
        f"those families' own member counts chunk (like emit_roles, "
        f"{ROLES_JOB_MEMBERS}/job) to {band['known_chunk_jobs']} {jobs_word}. "
        f"ASSUMED: {len(new_files)} new {new_word} (no baseline record) "
        f"{touch_word} "
        f"families at the same rate ({band['density']}/file) as the known "
        f"changed files, and the family->job chunking overhead seen across "
        f"six real runs (up to {FAMILY_JOB_RATIO_HIGH:.4f}x) may repeat — "
        f"low assumes new files add no jobs, high assumes both.")
    return band


def estimate_scan(census: dict, models: dict | None = None,
                  batch: bool = False, roles_jobs: dict | None = None,
                  explain: bool = False) -> dict:
    """A MODELED cost band from a pre-scan census ({'files', 'bytes'}). Each
    stage's endpoints are the two calibration runs' own (tok/byte, out-share)
    pairs, so a run's real per-stage cost falls inside its own band; the
    priced rows sum exactly to the reported band, and an UNMEASURED_STAGES row
    names its stage with no number and stays out of the sum. That row is
    named only when `explain` asks for it; the priced rows and the band's
    figures are the same either way.

    roles_jobs (delta re-scans only): a {'low', 'high'} predicted family-JOB
    count from predict_delta_roles_jobs/_job_band. When given, the roles row
    is priced per family job (CALIBRATION_ROLES_DELTA) instead of per byte —
    every other row, and the whole cold-scan (roles_jobs=None) path, is
    unchanged."""
    b = census.get("bytes", 0)
    rows = []
    for stage, cal in CALIBRATION.items():
        model, (rin, rout) = _rate_for(stage, models)
        if stage == "roles" and roles_jobs is not None:
            row = _row(stage, model, rin, rout,
                      roles_jobs["low"], roles_jobs["high"],
                      (CALIBRATION_ROLES_DELTA["lo"],
                       CALIBRATION_ROLES_DELTA["hi"]), batch)
            row["priced_by"] = "family_job"
            row["jobs_low"], row["jobs_high"] = roles_jobs["low"], roles_jobs["high"]
        else:
            row = _row(stage, model, rin, rout, b, b, (cal["a"], cal["b"]),
                      batch)
            row["priced_by"] = "bytes"
        rows.append(row)
    for stage in UNMEASURED_STAGES if explain else ():  # no unmeasured row unless asked
        # the model is still resolved, so an unknown override refuses here too
        model, _rates = _rate_for(stage, models)
        rows.append({"stage": stage, "model": model, "low": None, "high": None,
                     "basis": UNMEASURED_BASIS})
    priced = [r for r in rows if r["low"] is not None]
    low = round(sum(r["low"] for r in priced), 2)    # priced rows sum TO the band
    high = round(sum(r["high"] for r in priced), 2)
    basis = ("MODELED from a MEASURED 2-run per-byte calibration "
             f"(widened +/-{int(MARGIN * 100)}%); ASSUMED the repo "
             "behaves like the calibration runs")
    if roles_jobs is not None:
        hi_tokens = CALIBRATION_ROLES_DELTA['hi'][0]
        basis += (
            f"; DELTA ROLES priced per family job, not bytes: MEASURED two "
            f"endpoints ({CALIBRATION_ROLES_DELTA['lo'][0]:,.2f} / "
            f"{hi_tokens:,.2f} "
            f"{count_word(hi_tokens, 'token', 'tokens')} per job, "
            f"run-a-delta3 / run-a-delta2) MODELED onto a predicted "
            f"{roles_jobs['low']}-{roles_jobs['high']} job band")
    return {
        "low": low, "high": high, "mid": round((low + high) / 2, 2),
        "files": census.get("files", 0), "bytes": b, "batch": batch,
        "rows": rows,
        "basis": basis,
    }


def format_estimate(band: dict) -> str:
    mb = band["bytes"] / 1e6
    lines = [
        f"cost estimate for {band['files']} "
        f"{count_word(band['files'], 'file', 'files')} (~{mb:.1f} MB)"
        + ("  [batch mode]" if band["batch"] else ""),
        "",
        f"  MODELED band:  ${band['low']:.2f} - ${band['high']:.2f}"
        f"   (midpoint ${band['mid']:.2f})",
        "",
        "  per stage (model · $low-$high):",
    ]
    for r in band["rows"]:
        # an unmeasured row prints its basis in place of a number it does not have
        cost = (f"${r['low']:.2f} - ${r['high']:.2f}" if r["low"] is not None
                else r["basis"])
        lines.append(f"    {r['stage']:<9} {r['model']:<7} {cost}")
    lines += [
        "",
        "  MEASURED: token/byte rates from two real scans and the",
        "            dated API price sheet.",
        "  MODELED:  those rates projected onto THIS repo's byte census.",
        "  ASSUMED:  this repo behaves like the calibration runs; all-huge or",
        "            all-tiny files can fall outside the band. suggest only",
        "            runs on a non-empty queue; vocab/ownership only if",
        "            declared — those are additive and not in this band.",
        "",
        "  No spend has happened. This is a pre-scan model, not a bill.",
    ]
    if not band["batch"]:
        lines.append("  Tip: --batch models the batch API's halved input "
                     "price.")
    return "\n".join(lines)
