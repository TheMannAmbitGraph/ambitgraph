"""PER-SITE CHARACTERIZATION of a parameterized merge. This is the entire
safety claim.

The literal path's recorder runs every copy and REFUSES if their traces
differ, because for byte-identical copies disagreement means they were never
one unit. For a parameterizable cluster that check fires every time and must
not simply be deleted — deleting a refusal is precisely how false greens are
born. It is REPLACED by a stronger obligation, the per-site obligation:

    Each site's trace is recorded and stored separately, keyed by that site.
    Nothing is required to agree with anything. Each site is required to
    still equal ITSELF.

Four laws this file pins:

  per-site sequence  the Feathers sequence runs ONCE PER SITE over one
        shared consolidation — pin, green before, consolidate, green after,
        per site. A site whose tests cannot be generated refuses the WHOLE
        proposal: partial proof is no proof.
  the shim run  the post-merge run executes the site's SHIM, not the shared
        unit directly, so the parameter's stub carries the SITE'S OWN
        binding name. The binding identity is never normalized out of the
        trace.
  the discrimination gate  if a substitution point is UNOBSERVED in a
        site's pin, the tests would pass no matter which binding was passed.
        Refuse rather than report a proof the engine does not have.
  the cross-site ban  SAMPLED-BEHAVIOR EQUALITY ACROSS SITES IS PERMANENTLY
        BANNED AS MERGE EVIDENCE. Characterization is used in ONE direction
        only — this site before versus this site after. Turning the same
        traces sideways is the banned inference and the two look almost
        identical in a test file.
"""
import re
import subprocess
import sys
from pathlib import Path

import pytest

from ambitgraph import parameterize as pz
from test_parameterized_wall import param_cluster, param_repo

ENGINE = Path(__file__).resolve().parents[1] / "ambitgraph" / "parameterize.py"


@pytest.fixture
def planned(tmp_path):
    repo = param_repo(tmp_path)
    plan = pz.plan_parameterized_merge(param_cluster(), repo)
    assert plan["ok"], plan.get("reason")
    return repo, plan


# ── the per-site pins ──────────────────────────────────────────────────────

def test_pins_are_stored_per_site_and_are_allowed_to_differ(planned):
    """Each site's pin is `{n: pin_at_n,
    ...}`, one pin per `_DUAL_ITER_N` value, not a single flat pin — the
    per-site/never-cross-site guard below holds at EVERY N."""
    repo, plan = planned
    rec = pz.record_parameterized_outputs(plan, repo)
    assert rec["ok"], rec.get("reason")
    assert set(rec["pins"]) == {"pkg/switch.py::async_start_platform",
                                "pkg/climate.py::async_start_platform"}
    a_by_n = rec["pins"]["pkg/switch.py::async_start_platform"]
    b_by_n = rec["pins"]["pkg/climate.py::async_start_platform"]
    assert set(a_by_n) == set(b_by_n) == set(pz._DUAL_ITER_N)
    for n in pz._DUAL_ITER_N:
        a, b = a_by_n[n], b_by_n[n]
        # THE GUARD (the per-site obligation and the cross-site ban in the
        # module docstring): these two traces genuinely differ — one
        # constructs DemoSwitch, the other DemoClimate — and that is
        # LEGITIMATE. Anyone re-adding a cross-site agreement check turns
        # this red.
        assert a != b
        assert any("DemoSwitch" in c["path"] for c in a["calls"])
        assert any("DemoClimate" in c["path"] for c in b["calls"])
    assert all(v > 0 for v in rec["proof_counts"].values())


def test_the_recorder_carries_no_cross_site_comparison_vocabulary():
    """A mechanical guard on the engine's own source. The literal lane's
    refusal — "copies disagree under stub characterization ... they are not
    one unit" — is exactly the sentence that must never appear in this lane,
    because here the copies are SUPPOSED to disagree. A source check is a
    weak proof on its own; it rides alongside the behavioral guard above,
    which is the real one."""
    import inspect

    src = (inspect.getsource(pz.record_parameterized_outputs)
           + pz._TEST_TAIL).lower()
    for banned in ("copies disagree", "copies agree",
                   "they are not one unit", "interchangeable"):
        assert banned not in src, banned
    # and there is exactly one place a pin is compared: a site against its
    # own key. `pins` is never iterated into a set or a pairwise loop.
    for banned in ("set(sigs", "len(set(pins", "pins.values()"):
        assert banned not in src, banned


def test_zero_scenarios_refuses_rather_than_pinning_nothing(planned):
    repo, plan = planned
    for n in (0, -1):
        out = pz.record_parameterized_outputs(plan, repo, n_scenarios=n)
        assert not out["ok"]
        assert "zero" in out["reason"].lower() or \
            "no stub scenarios" in out["reason"].lower()


def test_a_site_that_cannot_be_characterized_refuses_the_whole_proposal(
        tmp_path):
    """Partial proof is no proof. Both sites here iterate a stubbed value
    AND branch on an iterated element's truthiness — content sentinels
    cannot faithfully model (plain iteration itself is
    DEFINED and succeeds — see test_parameterized_iteration.py — but a
    body that branches on what it found while iterating still cannot be
    characterized), so nothing about either body's real branch-taken
    behavior was observed."""
    repo = param_repo(tmp_path)
    for stem in ("switch", "climate"):
        p = repo / "pkg" / f"{stem}.py"
        p.write_text(p.read_text(encoding="utf-8").replace(
            "    async_register_items([entity])",
            "    for extra in coordinator:\n"
            "        if extra:\n"
            "            async_register_items([extra])"),
            encoding="utf-8", newline="\n")
    plan = pz.plan_parameterized_merge(param_cluster(), repo)
    assert plan["ok"], plan.get("reason")
    out = pz.record_parameterized_outputs(plan, repo)
    assert not out["ok"]
    assert "Traceback" not in out["reason"]
    reason = out["reason"].lower()
    assert "iterat" in reason
    assert "truthiness" in reason


def test_the_discrimination_gate_refuses_an_unobserved_point(tmp_path):
    """The discrimination gate, on a shape real clusters carry: a
    substitution point referenced
    only inside a nested callback that is REGISTERED rather than called never
    appears in the trace. Swap the two bindings and the suite stays green —
    a false green in waiting, and no care in the merge code prevents it."""
    repo = param_repo(tmp_path)
    for stem, cls in (("switch", "DemoSwitch"), ("climate", "DemoClimate")):
        p = repo / "pkg" / f"{stem}.py"
        p.write_text(p.read_text(encoding="utf-8").replace(
            f"    entity = {cls}(coordinator, entry)\n"
            "    async_register_items([entity])",
            "\n    def _add(item):\n"
            f"        return {cls}(item, entry)\n\n"
            "    async_register_items([coordinator])"),
            encoding="utf-8", newline="\n")
    plan = pz.plan_parameterized_merge(param_cluster(), repo)
    assert plan["ok"], plan.get("reason")
    out = pz.record_parameterized_outputs(plan, repo)
    assert not out["ok"]
    reason = out["reason"].lower()
    assert "never observes" in reason or "unobserved" in reason, out["reason"]
    assert "demoswitch" in reason or "democlimate" in reason, out["reason"]
    # the refusal names the SITE, not just the point
    assert "pkg/" in out["reason"]


def test_a_pin_carrying_a_function_repr_refuses(tmp_path):
    """A function object's repr carries a per-run memory address
    AND the nested function's own BOUND name, which consolidation
    legitimately renames. Either makes the pin unable to reproduce itself.
    The engine refuses such a pin; it has no normalizer for function
    reprs."""
    repo = param_repo(tmp_path)
    for stem, cls in (("switch", "DemoSwitch"), ("climate", "DemoClimate")):
        p = repo / "pkg" / f"{stem}.py"
        p.write_text(p.read_text(encoding="utf-8").replace(
            "    async_register_items([entity])",
            "    def _later():\n"
            "        return entity\n"
            f"    async_register_items([{cls}(coordinator, entry)], _later)"),
            encoding="utf-8", newline="\n")
    plan = pz.plan_parameterized_merge(param_cluster(), repo)
    assert plan["ok"], plan.get("reason")
    out = pz.record_parameterized_outputs(plan, repo)
    assert not out["ok"]
    assert "function" in out["reason"].lower()
    assert "reproduce" in out["reason"].lower() or \
        "rename" in out["reason"].lower()


# ── the generated test file ────────────────────────────────────────────────

def _write_tests(repo, plan, rec):
    tdir = Path(repo) / "tests_ambit"
    tdir.mkdir(exist_ok=True)
    tfile = tdir / f"test_parameterized_{plan['cluster_id']}.py"
    tfile.write_text(pz.make_parameterized_test_file(plan, rec),
                     encoding="utf-8", newline="\n")
    return tfile


def _pytest(repo, tfile):
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", str(tfile)],
                       cwd=str(repo), capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def test_the_generated_tests_are_green_on_the_untouched_code(planned):
    repo, plan = planned
    rec = pz.record_parameterized_outputs(plan, repo)
    tfile = _write_tests(repo, plan, rec)
    rc, out = _pytest(repo, tfile)
    assert rc == 0, out
    assert "2 passed" in out or "3 passed" in out, out


def test_each_generated_site_test_reads_only_its_own_pin(planned):
    """The banned inference (the cross-site ban) made structurally
    impossible: PINS is a
    dict keyed by site, and each site's test looks up its own key. There is
    no expression in the generated file that compares two sites."""
    repo, plan = planned
    rec = pz.record_parameterized_outputs(plan, repo)
    text = pz.make_parameterized_test_file(plan, rec)
    assert "PINS[" in text
    assert re.search(r"def test_site_\d+_", text)
    for banned in ("PINS.values()", "set(PINS", "list(PINS.values",
                   "== PINS[other", "for _k, _v in PINS.items()"):
        assert banned not in text, banned


def test_a_behaviour_divergent_sibling_turns_the_generated_tests_red(planned):
    """The suite must be ABLE to fail. Change what one site's body does —
    not its binding — and that site's own test goes red, naming it."""
    repo, plan = planned
    rec = pz.record_parameterized_outputs(plan, repo)
    tfile = _write_tests(repo, plan, rec)
    assert _pytest(repo, tfile)[0] == 0
    site = Path(repo) / "pkg" / "climate.py"
    site.write_text(site.read_text(encoding="utf-8").replace(
        "    async_register_items([entity])",
        "    async_register_items([entity], True)"),
        encoding="utf-8", newline="\n")
    rc, out = _pytest(repo, tfile)
    assert rc != 0, out
    assert "climate.py" in out
    assert "switch" not in out.split("short test summary")[-1].lower() \
        or "1 failed" in out


def test_the_generated_runtime_is_the_engines_own_source(planned):
    """One copy of the stub runtime to fix — emitted verbatim from
    ambitgraph.merge / ambitgraph.parameterize rather than re-typed into a
    template, so a future engine fix can never silently diverge from what
    the generated test re-runs."""
    repo, plan = planned
    rec = pz.record_parameterized_outputs(plan, repo)
    text = pz.make_parameterized_test_file(plan, rec)
    assert "class _StubRecorder:" in text
    assert "def run_module_stub(" in text
    assert "import plantkit" not in text       # never an import of the scanned code
