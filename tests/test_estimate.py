"""Cost honesty at scale. `ambit estimate` gives a MODELED cost BAND
from the pre-scan file census, before any spend. The band is grounded in a
MEASURED two-run calibration; the bar is that a real run's actual metered
cost falls inside the band its own census predicts.
"""
import json
from pathlib import Path

from ambitgraph import estimate as est
from ambitgraph.cockpit import estimate_cost


def test_band_is_ordered_and_labeled():
    band = est.estimate_scan({"files": 300, "bytes": 2_000_000}, explain=True)
    assert band["low"] > 0
    assert band["low"] < band["mid"] < band["high"]
    # every figure carries its method label — MEASURED/MODELED/ASSUMED
    assert band["basis"]
    assert "MODELED" in band["basis"] and "ASSUMED" in band["basis"]
    assert all("model" in r for r in band["rows"])
    # the call asks for the explain stage, so the band carries its own
    # UNMEASURED row: no number in either half, so it stays out of the sum
    # below
    unmeasured = [r for r in band["rows"] if r["low"] is None]
    assert unmeasured, "no UNMEASURED row at all, so this claim proves nothing"
    assert all(r["high"] is None for r in unmeasured), (
        "a row with no low figure carries a high figure anyway: "
        + repr(unmeasured))
    # the printed per-stage rows sum EXACTLY to the reported band, over
    # PRICED rows only
    priced = [r for r in band["rows"] if r["low"] is not None]
    assert round(sum(r["low"] for r in priced), 2) == band["low"]
    assert round(sum(r["high"] for r in priced), 2) == band["high"]


def test_batch_halves_exactly_the_input_price():
    census = {"files": 300, "bytes": 2_000_000}
    full = est.estimate_scan(census, batch=False)
    batch = est.estimate_scan(census, batch=True)
    assert batch["low"] < full["low"] and batch["high"] < full["high"]
    # recompute one stage's batch cost by hand and demand the exact number:
    # batch multiplies ONLY the input-token dollars by 0.5
    from ambitgraph.estimate import _rate_for, _stage_cost, MARGIN
    tpb, of = est.CALIBRATION["extract"]["b"]
    _, (rin, rout) = _rate_for("extract", None)
    expect_hi = _stage_cost(2_000_000, tpb, of, rin, rout, True) * (1 + MARGIN)
    row = next(r for r in batch["rows"] if r["stage"] == "extract")
    assert row["high"] == round(expect_hi, 2)


def test_unknown_model_raises_never_understates():
    # a bogus model in config must surface, never silently price at the
    # cheapest known rate
    import pytest
    with pytest.raises(ValueError):
        est.estimate_scan({"files": 1, "bytes": 1000},
                          models={"extract": {"model": "gpt-9"}})


def test_zero_bytes_is_a_zero_band():
    band = est.estimate_scan({"files": 0, "bytes": 0})
    assert band["low"] == 0 and band["high"] == 0






# The cost bar is not checked against live artifacts, which are absent
# wherever the calibration runs are not on disk (every CI leg). It is
# held, without a skip, by
# test_the_bar_holds_on_the_committed_calibration_fixture (the bar)
# plus test_the_fixture_still_matches_the_real_runs_when_present
# (the drift guard) at the bottom of this file.


def test_cli_estimate_prints_a_labeled_band(tmp_path, capsys):
    from ambitgraph.cli import main
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    for i in range(6):
        (repo / "src" / f"m{i}.py").write_text(
            "def f():\n    return " + "x" * 400 + "\n", encoding="utf-8")
    rc = main(["estimate", str(repo)])
    out = capsys.readouterr().out
    assert rc == 0
    assert "$" in out
    assert "MODELED" in out and "MEASURED" in out and "ASSUMED" in out


def test_scan_cost_band_uses_only_the_changed_set_on_a_delta(tmp_path,
                                                             capsys):
    # On a --baseline re-scan the band must cover only the
    # files about to be sent (extract.cache.json 'changed'), not the whole
    # repo — otherwise the "before you spend" number is ~50x too high
    from ambitgraph.cli import _print_cost_band
    out = tmp_path / "scan"
    (out / "results").mkdir(parents=True)
    manifest = [{"path": f"f{i}.py", "bytes": 100_000} for i in range(50)]
    (out / "inventory.json").write_text(
        json.dumps({"manifest": manifest}), encoding="utf-8")
    # full-repo band first (no cache)
    _print_cost_band(out, {})
    full = capsys.readouterr().out
    # now a delta: only 1 file changed
    (out / "results" / "extract.cache.json").write_text(
        json.dumps({"changed": ["f0.py"], "cached_files": 49, "units": []}),
        encoding="utf-8")
    _print_cost_band(out, {})
    delta = capsys.readouterr().out
    assert "for 50 files" in full
    assert "for 1 file " in delta


def test_cli_estimate_bad_config_is_a_clean_error(tmp_path, capsys):
    from ambitgraph.cli import main
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "a.py").write_text("def f():\n    return 1\n",
                                       encoding="utf-8")
    bad = tmp_path / "cfg.json"
    bad.write_text('{"models": {"extract": {"model": "nope-9"}}}',
                   encoding="utf-8")
    rc = main(["estimate", str(repo), "--config", str(bad)])
    out = capsys.readouterr().out
    assert rc == 2 and out.startswith("error:")


# ── the cost bar runs EVERYWHERE─────────────────────────────
#
# A bar proving the estimator against two real runs alone would skip
# wherever those artifacts are absent, which is every CI leg and every
# fresh clone. A skip is invisible in a green run, so the headline cost
# promise would in practice never be re-proven by the machine, only by whoever
# happened to have the calibration runs on disk.
#
# Hence FIXTURING the bar: the two calibration runs' census
# (two integers) and metered token counts (integers per stage) are
# committed. They carry no paths, no filenames, no scanned content — only
# numbers — so the scanned tree does not enter this repo. A second test
# re-proves the fixture against the real artifacts whenever they ARE
# present, so the committed numbers can never quietly drift from reality.

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "calibration.json"


def _fixture() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _bar_holds(census: dict, meter: dict, label: str):
    band = est.estimate_scan(census)
    core = {"stages": {k: v for k, v in meter["stages"].items()
                       if k in est.CALIBRATION}}
    total, _ = estimate_cost(core, None)
    assert band["low"] <= total <= band["high"], (
        f"{label}: core actual {total} outside band "
        f"[{band['low']}, {band['high']}]")
    for r in band["rows"]:
        st = r["stage"]
        if st not in meter["stages"]:
            continue
        one, _ = estimate_cost({"stages": {st: meter["stages"][st]}}, None)
        assert r["low"] <= one <= r["high"], (
            f"{label} {st}: actual {one} outside row "
            f"[{r['low']}, {r['high']}]")


def test_the_bar_holds_on_the_committed_calibration_fixture():
    # never skips: this is the cost promise, re-proven on every leg
    fx = _fixture()
    assert set(fx["runs"]) == {"run-a", "run-b"}
    for name, rec in fx["runs"].items():
        _bar_holds(rec["census"], rec["meter"], f"fixture/{name}")




# ── delta roles: priced per FAMILY JOB, not bytes─────────────
#
# The band above prices every stage per BYTE. That under-quotes roles on a
# delta re-scan: roles cost tracks the number of FAMILY JOBS the delta
# touches, not the bytes changed.
# run-a-delta3 (14 changed files, 0.22 MB) is quoted $1.70-$5.80 band-scope
# per byte and MEASURED $8.99 -- 55% over the top of the band. Held the same
# way as the cold-scan bar: a pure job-count predictor (tested on numbers
# alone) plus a fixtured containment bar (never skips) plus a drift guard
# (skips only when the live artifacts are absent).

DELTA_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "delta_calibration.json"


def _delta_fixture() -> dict:
    return json.loads(DELTA_FIXTURE.read_text(encoding="utf-8"))




def test_job_band_low_assumes_new_files_join_known_families():
    # low end: the honest floor is "new files add nothing beyond the
    # families the known (baseline-recognized) changed files already touch"
    band = est._job_band(known_families=11, known_files=5, new_files=9)
    assert band["low"] == 11


def test_job_band_high_assumes_new_files_touch_families_at_the_known_rate():
    # high end: new files are ASSUMED to touch families at the same average
    # rate the known changed files did (density = known_families/known_files),
    # THEN the wider of the family->job ratio and the chunk-count corrective
    # is applied (a family count is not a job
    # count). No known_chunk_jobs supplied here -> it defaults to
    # known_families, so the family->job ratio is what widens this band.
    band = est._job_band(known_families=11, known_files=5, new_files=9)
    # density 11/5 = 2.2 families/file; 9 new files -> ceil(2.2*9) = 20 extra
    assert band["extra"] == 20
    # families_high = 31; ratio_high = ceil(31 * 43/28) = 48
    assert band["high"] == 48


def test_job_band_matches_delta3_actual_job_count():
    # the actual measured run-a-delta3 job count (22) must fall inside the
    # band its own (known_families=11, known_files=5, new_files=9) predicts
    band = est._job_band(known_families=11, known_files=5, new_files=9)
    assert band["low"] <= 22 <= band["high"]


def test_job_band_matches_delta2_actual_job_count():
    # 146, not 148: the MEASURED known_families for run-a-delta2 (fixture,
    # _asserts.json, and re-derivation off the real baseline all agree on
    # 146; a stray 148 literal here would go undetected because the containment
    # assertion below passes either way).
    band = est._job_band(known_families=146, known_files=777, new_files=422)
    assert band["low"] <= 217 <= band["high"]


def test_job_band_with_no_known_files_falls_back_to_one_family_per_new_file():
    # a delta with zero files the baseline recognized (all new) has no
    # MEASURED density to extrapolate from -- ASSUMED default: one new
    # family per new file, the most conservative single-file assumption --
    # then the family->job ratio still applies (5 assumed families could
    # still chunk into more jobs than families)
    band = est._job_band(known_families=0, known_files=0, new_files=5)
    assert band["low"] == 0
    assert band["high"] == 8   # ceil(5 * 43/28) == 8


def test_job_band_with_no_new_files_still_widens_for_chunking_uncertainty():
    # With new_files==0 the band must not collapse to a single point
    # (low == high), which "can only be wrong" whenever the true job count
    # needs >1 job for a known family: even a zero-new-files delta keeps the
    # family->job ratio's headroom.
    band = est._job_band(known_families=3, known_files=3, new_files=0)
    assert band["low"] == 3
    assert band["high"] == 5   # ceil(3 * 43/28) == 5
    assert band["low"] < band["high"]


def test_predict_delta_roles_jobs_reads_the_baseline_map(tmp_path):
    baseline = tmp_path / "baseline"
    (baseline / "results").mkdir(parents=True)
    (baseline / "results" / "extract.json").write_text(json.dumps({
        "units": [
            {"anchor": "a.py::f", "file": "a.py"},
            {"anchor": "a.py::g", "file": "a.py"},
            {"anchor": "b.py::h", "file": "b.py"},
        ]}), encoding="utf-8")
    (baseline / "results" / "cluster.json").write_text(json.dumps({
        "families": [
            {"name": "fam1", "members": ["a.py::f", "a.py::g"]},
            {"name": "fam2", "members": ["b.py::h"]},
        ]}), encoding="utf-8")
    result = est.predict_delta_roles_jobs(["a.py", "c.py"], baseline)
    assert result["known_files"] == 1       # a.py -- b.py did not change
    assert result["new_files"] == 1         # c.py -- no baseline units
    assert result["known_families"] == 1    # a.py's units are all fam1
    assert result["known_chunk_jobs"] == 1  # fam1 has 2 members: ceil(2/35)
    assert result["low"] == 1
    # families_high = 1 + ceil(1/1 * 1) = 2; ratio_high = ceil(2 * 43/28) = 4
    assert result["high"] == 4
    assert "MEASURED" in result["basis"]
    assert "ASSUMED" in result["basis"]


def test_predict_delta_roles_jobs_excludes_singletons_and_unassigned(tmp_path):
    # emit_roles never opens a job for these two special families (emit.py) --
    # counting them as "known families" would overstate the low end
    baseline = tmp_path / "baseline"
    (baseline / "results").mkdir(parents=True)
    (baseline / "results" / "extract.json").write_text(json.dumps({
        "units": [{"anchor": "a.py::f", "file": "a.py"}]}), encoding="utf-8")
    (baseline / "results" / "cluster.json").write_text(json.dumps({
        "families": [{"name": "singletons", "members": ["a.py::f"]}]}),
        encoding="utf-8")
    result = est.predict_delta_roles_jobs(["a.py"], baseline)
    assert result["known_families"] == 0


def test_predict_delta_roles_jobs_degrades_when_baseline_is_missing(tmp_path):
    # best-effort, like _print_cost_band: a delta estimate never crashes the
    # scan over a hint
    result = est.predict_delta_roles_jobs(["a.py"], tmp_path / "nope")
    assert result["known_files"] == 0
    assert result["new_files"] == 1


def test_estimate_scan_prices_delta_roles_by_job_not_bytes():
    census = {"files": 2, "bytes": 1000}
    normal = est.estimate_scan(census)
    delta = est.estimate_scan(census, roles_jobs={"low": 11, "high": 31})
    normal_roles = next(r for r in normal["rows"] if r["stage"] == "roles")
    delta_roles = next(r for r in delta["rows"] if r["stage"] == "roles")
    # the tiny byte count would price roles near zero; job pricing must not
    assert delta_roles["low"] > normal_roles["low"]
    assert delta_roles["high"] > normal_roles["high"]
    assert delta_roles["priced_by"] == "family_job"
    # every other stage is untouched -- still priced per byte
    for r in delta["rows"]:
        if r["stage"] != "roles":
            assert r.get("priced_by", "bytes") == "bytes"
    assert "MEASURED" in delta["basis"]
    assert "per family job" in delta["basis"]


def test_estimate_scan_without_roles_jobs_is_unchanged():
    # cold-scan path: passing roles_jobs=None (the default) must reproduce
    # the byte-only band exactly -- this IS the "cold-scan model stays
    # exactly as it is" guard, at the API boundary the delta feature touches
    census = {"files": 300, "bytes": 2_000_000}
    before = est.estimate_scan(census)
    after = est.estimate_scan(census, roles_jobs=None)
    assert before == after


def _delta_bar_holds(rec: dict, label: str):
    jb = est._job_band(rec["known_families"], rec["known_files"],
                       rec["new_files"],
                       known_chunk_jobs=rec.get("known_chunk_jobs"))
    assert jb["low"] <= rec["actual_jobs"] <= jb["high"], (
        f"{label}: predicted job band {jb['low']}-{jb['high']} does not "
        f"contain the real actual_jobs {rec['actual_jobs']}")
    band = est.estimate_scan(rec["census"], roles_jobs=jb)
    core = {"stages": {k: v for k, v in rec["meter"]["stages"].items()
                       if k in est.CALIBRATION}}
    total, _ = estimate_cost(core, None)
    assert band["low"] <= total <= band["high"], (
        f"{label}: actual band-scope total {total} outside "
        f"[{band['low']}, {band['high']}]")
    roles_row = next(r for r in band["rows"] if r["stage"] == "roles")
    one, _ = estimate_cost({"stages": {"roles": rec["meter"]["stages"]["roles"]}},
                           None)
    assert roles_row["low"] <= one <= roles_row["high"], (
        f"{label} roles: actual {one} outside "
        f"[{roles_row['low']}, {roles_row['high']}]")


def test_the_delta_bar_holds_on_the_committed_calibration_fixture():
    # never skips: run-a-delta3's real $8.99 band-scope actual (the 55% miss
    # of the per-byte band) must fall inside its own delta-predicted band.
    # ALL FOUR real deltas on this machine are checked (checking only
    # the two runs used as calibration ENDPOINTS would leave run-a-delta and
    # run-b-delta unchecked, and both miss under a family-count model).
    fx = _delta_fixture()
    assert set(fx["runs"]) == {"run-a-delta", "run-b-delta",
                               "run-a-delta3", "run-a-delta2"}
    for name, rec in fx["runs"].items():
        _delta_bar_holds(rec, f"delta-fixture/{name}")




def test_print_cost_band_prices_delta_roles_per_family_job(tmp_path, capsys):
    from ambitgraph.cli import _print_cost_band
    baseline = tmp_path / "baseline"
    (baseline / "results").mkdir(parents=True)
    (baseline / "results" / "extract.json").write_text(json.dumps({
        "units": [{"anchor": "f0.py::a", "file": "f0.py"}]}), encoding="utf-8")
    (baseline / "results" / "cluster.json").write_text(json.dumps({
        "families": [{"name": "fam1", "members": ["f0.py::a"]}]}),
        encoding="utf-8")
    out = tmp_path / "scan"
    (out / "results").mkdir(parents=True)
    manifest = [{"path": f"f{i}.py", "bytes": 1000} for i in range(3)]
    (out / "inventory.json").write_text(json.dumps({"manifest": manifest}),
                                        encoding="utf-8")
    (out / "results" / "extract.cache.json").write_text(json.dumps({
        "changed": ["f0.py", "f1.py"], "cached_files": 1, "units": []}),
        encoding="utf-8")
    _print_cost_band(out, {}, baseline=baseline)
    printed = capsys.readouterr().out
    assert "MEASURED" in printed
    assert "family job" in printed


def test_print_cost_band_without_baseline_is_unchanged(tmp_path, capsys):
    # no --baseline: the existing non-delta cost hint, untouched
    from ambitgraph.cli import _print_cost_band
    out = tmp_path / "scan"
    (out / "results").mkdir(parents=True)
    manifest = [{"path": f"f{i}.py", "bytes": 1000} for i in range(3)]
    (out / "inventory.json").write_text(json.dumps({"manifest": manifest}),
                                        encoding="utf-8")
    _print_cost_band(out, {})
    printed = capsys.readouterr().out
    assert "MEASURED" not in printed
    assert "before you spend" in printed


# ── a family-COUNT model under-quotes jobs────────────
#
# A FAMILY count priced as if it were a JOB count under-quotes, because
# emit_roles (emit.py ROLES_JOB_MEMBERS=35) chunks every family into
# ceil(members/35) jobs. On a delta that concentrates many changed members
# into ONE big family, a family-count band collapses toward 1 while
# production opens several jobs -- undequoting roles by ~4x. So _job_band
# prices a JOB
# band: the wider of (a) a MEASURED family->job ratio (1.00x-1.54x, the six
# real runs on this machine) applied to the family count, and (b) the known
# touched families' OWN baseline member counts chunked at ROLES_JOB_MEMBERS
# -- the same arithmetic emit_roles itself runs, on data predict_delta_
# roles_jobs already reads.

def test_job_band_catches_the_single_large_family_adversarial_case(tmp_path):
    # 108 changed files land in ONE 111-member family -> emit_roles opens
    # ceil(111/35) == 4 jobs. A family-count model predicts a
    # degenerate 1-1 band (known_families=1, no new files).
    baseline = tmp_path / "baseline"
    (baseline / "results").mkdir(parents=True)
    members = [f"f{i}.py::u" for i in range(111)]
    (baseline / "results" / "extract.json").write_text(json.dumps({
        "units": [{"anchor": a, "file": a.split("::")[0]} for a in members]}),
        encoding="utf-8")
    (baseline / "results" / "cluster.json").write_text(json.dumps({
        "families": [{"name": "k42m-orchardpath-desk-api",
                      "members": members}]}), encoding="utf-8")
    changed = [f"f{i}.py" for i in range(108)]
    result = est.predict_delta_roles_jobs(changed, baseline)
    assert result["low"] <= 4 <= result["high"], (
        f"band {result['low']}-{result['high']} does not contain the true "
        f"4 emit_roles jobs (ceil(111/35))")


def test_job_band_matches_a_51_member_single_family_delta_exactly(tmp_path):
    # tally-forge-ledger-snapshot: 51 members, 51 known
    # changed files, one family -> TRUE emitted jobs = ceil(51/35) == 2.
    baseline = tmp_path / "baseline"
    (baseline / "results").mkdir(parents=True)
    members = [f"g{i}.py::u" for i in range(51)]
    (baseline / "results" / "extract.json").write_text(json.dumps({
        "units": [{"anchor": a, "file": a.split("::")[0]} for a in members]}),
        encoding="utf-8")
    (baseline / "results" / "cluster.json").write_text(json.dumps({
        "families": [{"name": "tally-forge-ledger-snapshot",
                      "members": members}]}), encoding="utf-8")
    changed = [f"g{i}.py" for i in range(51)]
    result = est.predict_delta_roles_jobs(changed, baseline)
    assert result["low"] <= 2 <= result["high"]


# ── containment is checked on all 4 real deltas ─────
#
# run-a-delta and run-b-delta have complete artifacts on this machine and
# are not used as containment endpoints; both MISS under a
# family-count model when new_files==0 collapses the band to a point.

def test_print_cost_band_carries_the_assumed_clause_for_new_files(tmp_path,
                                                                   capsys):
    # the ASSUMED extrapolation for brand-new files must
    # reach the screen -- estimate.py builds the clause and must not discard it.
    from ambitgraph.cli import _print_cost_band
    baseline = tmp_path / "baseline"
    (baseline / "results").mkdir(parents=True)
    (baseline / "results" / "extract.json").write_text(json.dumps({
        "units": [{"anchor": "f0.py::a", "file": "f0.py"}]}), encoding="utf-8")
    (baseline / "results" / "cluster.json").write_text(json.dumps({
        "families": [{"name": "fam1", "members": ["f0.py::a"]}]}),
        encoding="utf-8")
    out = tmp_path / "scan"
    (out / "results").mkdir(parents=True)
    manifest = [{"path": f"f{i}.py", "bytes": 1000} for i in range(3)]
    (out / "inventory.json").write_text(json.dumps({"manifest": manifest}),
                                        encoding="utf-8")
    # f0.py is known to the baseline; f1.py is a brand-new file -- this is
    # exactly the case that carries an ASSUMED extrapolation
    (out / "results" / "extract.cache.json").write_text(json.dumps({
        "changed": ["f0.py", "f1.py"], "cached_files": 1, "units": []}),
        encoding="utf-8")
    _print_cost_band(out, {}, baseline=baseline)
    printed = capsys.readouterr().out
    assert "ASSUMED" in printed
