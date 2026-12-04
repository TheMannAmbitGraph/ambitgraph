"""GATE ORDER. The proof that can refuse everything must run BEFORE
the human rules, not three steps after.

THE DEFECT: with only the real gate, a ratified consolidation is refused at
the second gate on a stub it cannot iterate. The one consequential decision
is spent on a cut the tool already knows it cannot prove.

The order of the real gates in `cli.py`:

    :552  write_proposal          <- what the human reads
    :554  check_ratification      <- the human's YES
    :577  apply_parameter_renames
    :583  the --execute wall
    :590  record_parameterized_outputs   <- the per-site proof that can
                                            refuse EVERYTHING

`tests/test_parameterized_iteration.py::
test_branching_on_iterated_element_truthiness_still_refuses` is that exact
shape sitting green in this suite already: `plan_parameterized_merge` returns
ok, so a proposal IS generated and shown, and `record_parameterized_outputs`
then refuses it. A human asked to rule between those two lines is being asked
to spend a decision on a cut the tool has already decided it cannot prove.

The per-site proof runs DRY at proposal time and prints
provable / not provable, and why, ON the proposal before any human rules.

THE LAW:

  * The dry proof runs at propose time ONLY under `--execute`, because
    `record_parameterized_outputs` EXECUTES the scanned repo's own code and
    the `--execute` flag (read in `cli.py::_merge_parameterized_flow`)
    exists to authorize exactly that. Propose stays safe by default.
  * WITHOUT `--execute` the proposal still carries the line — as an explicit
    NOT CHECKED naming the reason, the exact command that checks it, and the
    risk of ratifying unchecked (a refusal after the human has ratified). Never silent. This is
    the codebase's own honest-empty idiom: a bound that excluded nothing
    still says so, in its own row.
  * ONE ORACLE, NOT TWO. The dry verdict is required to agree with the real
    gate's because it IS the real gate, called earlier — never a second
    implementation that could drift into disagreeing.
  * The verdict must BIND the ratification, but NOT through `proposal_sha256` —
    see `test_the_proposal_hash_does_NOT_depend_on_whether_it_was
    _checked`. The verdict exists only under `--execute`, so hashing it would
    make identical code hash two ways depending on a flag, and the human would
    read and ratify one proposal while executing a different one. The binding is
    therefore enforced where it is unconditional: a consolidation measured
    NOT PROVABLE is refused at the wall no matter what was ratified — which
    closes the harm even for a human who never saw the verdict, and so
    is strictly stronger than a hash coupling.
  * For the same reason the verdict is rendered BESIDE the proposal
    (`provability_words`, printed first in the proposal document) rather than inside
    `plain_words`, which is itself hashed.
  * Never-automatic is untouched: the ratification wall stays exactly where
    it is, and nothing here lets a merge run without a recorded human ratification.
    The dry-proof refusal sits in FRONT of that wall and can only ever refuse.
"""
import pytest

from ambitgraph import parameterize as pz
from test_parameterized_iteration import (
    _ITER_SITE_FILTERED_ATTR, _ITER_SITE_FILTERED_DIRECT, _iter_cluster,
    _iter_repo,
)
from test_parameterized_wall import param_cluster, param_repo


# ── the two shapes, named ─────────────────────────────────────────────────
# NOT provable: the taint-law shape named as the dup074 fixture —
# the proposal builds, and the per-site proof refuses it on iterated-element
# truthiness. PROVABLE: the ordinary parameterizable cluster the wall and
# proof suites already use.

def _unprovable(tmp_path, body=_ITER_SITE_FILTERED_DIRECT):
    repo = _iter_repo(tmp_path, body=body)
    return repo, _iter_cluster()


def _provable(tmp_path):
    repo = param_repo(tmp_path)
    return repo, param_cluster()


# ══ 1. THE DEFECT ITSELF ══════════════════════════════════════════════════

def test_todays_order_asks_for_a_ruling_on_a_cut_it_cannot_prove(tmp_path):
    """The defect, pinned as a fact about the tool rather than a story about
    one cluster. This test passes with or without the dry proof — it is the
    characterization that proves the gap is real, and it must keep passing,
    because the proof's verdict itself is not what the gate order changes;
    only WHEN it is known is."""
    repo, cluster = _unprovable(tmp_path)
    plan = pz.plan_parameterized_merge(cluster, repo)
    assert plan["ok"], plan.get("reason")          # a proposal IS produced
    rec = pz.record_parameterized_outputs(plan, repo)
    assert not rec["ok"]                           # and it can never be built
    assert "truthiness" in rec["reason"].lower()


# ══ 2. THE VERDICT REACHES THE PROPOSAL ═══════════════════════════════════

def test_an_unprovable_proposal_says_so_before_any_human_rules(tmp_path):
    repo, cluster = _unprovable(tmp_path)
    plan = pz.plan_parameterized_merge(cluster, repo, prove=True)
    prov = plan["provability"]
    assert prov["checked"] is True
    assert prov["provable"] is False
    assert "truthiness" in prov["reason"].lower()
    # and it is in the words the human actually READS, not only the JSON.
    # Rendered beside plain_words, never inside it: plain_words is hashed
    # and the verdict only exists under --execute, so folding it in would
    # make identical code hash two ways (see the hash test below).
    assert "cannot be proven" in pz.provability_words(plan).lower()


def test_a_provable_proposal_says_so_too(tmp_path):
    """The honest-empty half: a proposal that CAN be proven says so in its
    own row rather than the line being absent when there is nothing wrong.
    Rendered beside the proposal, for the hash reason below."""
    repo, cluster = _provable(tmp_path)
    plan = pz.plan_parameterized_merge(cluster, repo, prove=True)
    prov = plan["provability"]
    assert prov["checked"] is True
    assert prov["provable"] is True
    assert prov["reason"] is None
    assert "can be proven" in pz.provability_words(plan).lower()


@pytest.mark.parametrize("body", [_ITER_SITE_FILTERED_DIRECT,
                                  _ITER_SITE_FILTERED_ATTR])
def test_the_dry_verdict_agrees_with_the_real_gate_on_both_taint_shapes(
        tmp_path, body):
    """The agreement requirement, on the two shapes whose refusals this
    suite already pins. Agreement is asserted against the REAL gate's own
    return value, so this test cannot pass by the dry verdict being
    independently wrong in the same direction."""
    repo, cluster = _unprovable(tmp_path, body=body)
    plan = pz.plan_parameterized_merge(cluster, repo, prove=True)
    rec = pz.record_parameterized_outputs(plan, repo)
    assert plan["provability"]["provable"] == rec["ok"]
    assert plan["provability"]["reason"] == rec["reason"]


def test_the_dry_verdict_agrees_with_the_real_gate_when_provable(tmp_path):
    repo, cluster = _provable(tmp_path)
    plan = pz.plan_parameterized_merge(cluster, repo, prove=True)
    rec = pz.record_parameterized_outputs(plan, repo)
    assert plan["provability"]["provable"] == rec["ok"] is True


# ══ 3. SAFE BY DEFAULT — propose never executes repo code unauthorized ════

def test_without_authorization_no_repo_code_runs_at_all(tmp_path,
                                                        monkeypatch):
    """The `--execute` flag (`cli.py::_merge_parameterized_flow`) exists
    because this step EXECUTES the scanned repo's own code. Moving the
    proof earlier must not move that execution earlier too. The spy is on
    `run_module_stub`, the one function that runs it."""
    calls = []
    real = pz.run_module_stub
    monkeypatch.setattr(pz, "run_module_stub",
                        lambda *a, **k: (calls.append(1), real(*a, **k))[1])
    repo, cluster = _unprovable(tmp_path)
    plan = pz.plan_parameterized_merge(cluster, repo)      # no prove=
    assert calls == [], "propose executed repo code without authorization"
    assert plan["provability"]["checked"] is False


def test_the_unchecked_line_names_the_reason_the_command_and_the_risk(
        tmp_path):
    """Not silent, and not a shrug: the absence of a verdict is itself
    declared, and it tells the reader what ratifying anyway risks."""
    repo, cluster = _unprovable(tmp_path)
    plan = pz.plan_parameterized_merge(cluster, repo)
    prov = plan["provability"]
    assert prov["checked"] is False
    assert "provable" not in prov          # no verdict is claimed either way
    assert "--execute" in prov["how"]
    low = (prov["reason"] + prov["risk"]).lower()
    assert "executes" in low               # WHY it was not checked
    assert "ratif" in low                  # what ratifying unchecked risks
    words = pz.provability_words(plan)
    assert "not checked" in words.lower() and "--execute" in words


# ══ 4. THE VERDICT BINDS THE RULING ═══════════════════════════════════════

def test_the_proposal_hash_does_NOT_depend_on_whether_it_was_checked(
        tmp_path):
    """The verdict is NOT part of proposal_sha256.

    The verdict only exists under --execute, so a hash carrying it would give
    identical code TWO hashes depending on a flag, and the human would read
    and ratify one proposal while executing a different one. Two tests catch
    that in OPPOSITE directions — test_the_execute_gate_still_guards_the
    _rce_surface (a ratified checked hash run without --execute must reach
    the --execute prompt, not a stale-hash refusal) and
    test_a_ratification_without_decided_by_refuses (a ratified unchecked
    hash run with --execute).

    The hash is therefore flag-independent, and the goal a hash coupling
    reaches for is met more strongly below: an unprovable consolidation is refused at
    the wall no matter what anyone ruled."""
    repo, cluster = _provable(tmp_path)
    unchecked = pz.plan_parameterized_merge(cluster, repo)
    checked = pz.plan_parameterized_merge(cluster, repo, prove=True)
    assert unchecked["proposal_sha256"] == checked["proposal_sha256"]


def test_an_unprovable_consolidation_is_refused_however_it_was_ratified(
        tmp_path):
    """A STRONGER guarantee than a hash coupling: a
    ratification cannot carry out a cut measured unprovable — not because
    a hash fails to match, but because the wall refuses it outright."""
    from test_parameterized_wall import ratified_map_for
    repo, cluster = _unprovable(tmp_path)
    checked = pz.plan_parameterized_merge(cluster, repo, prove=True)
    assert checked["provability"]["provable"] is False
    rmap = ratified_map_for(cluster,
                            proposal_sha=checked["proposal_sha256"],
                            decided_by="keeper")
    verdict = pz.check_ratification(checked, rmap)      # a VALID ratification
    assert not verdict["ok"]                            # and still refused
    assert "cannot be proven" in verdict["reason"].lower()


def test_the_unprovable_refusal_fires_even_with_no_ratification_at_all(
        tmp_path):
    """It sits in FRONT of the wall, so it cannot be reached only through
    the ratified path — and it can only ever refuse, never approve, so it
    cannot weaken the wall behind it."""
    repo, cluster = _unprovable(tmp_path)
    checked = pz.plan_parameterized_merge(cluster, repo, prove=True)
    verdict = pz.check_ratification(checked, None)
    assert not verdict["ok"]


# ══ 5. DRIFT FAILS CLOSED ═════════════════════════════════════════════════

def test_a_dry_verdict_that_disagrees_at_execute_time_refuses(tmp_path):
    """The working copy can change between propose, rule and execute. A
    stale proof is its own defect, so the two verdicts are REQUIRED to
    agree and a disagreement refuses rather than picking one."""
    repo, cluster = _provable(tmp_path)
    plan = pz.plan_parameterized_merge(cluster, repo, prove=True)
    assert plan["provability"]["provable"] is True
    stale = pz.check_provability_agreement(
        plan, {"ok": False, "reason": "the tree moved under the ruling"})
    assert not stale["ok"]
    assert "agree" in stale["reason"].lower() or \
           "changed" in stale["reason"].lower()


def test_agreement_passes_when_the_two_verdicts_match(tmp_path):
    repo, cluster = _provable(tmp_path)
    plan = pz.plan_parameterized_merge(cluster, repo, prove=True)
    rec = pz.record_parameterized_outputs(plan, repo)
    assert pz.check_provability_agreement(plan, rec)["ok"]


def test_agreement_is_vacuously_ok_when_the_proposal_was_never_checked(
        tmp_path):
    """An unchecked proposal makes no claim, so there is nothing to
    disagree with — the guard must not turn 'not checked' into a refusal at
    execute time, which would break the existing unauthorized path."""
    repo, cluster = _provable(tmp_path)
    plan = pz.plan_parameterized_merge(cluster, repo)
    rec = pz.record_parameterized_outputs(plan, repo)
    assert pz.check_provability_agreement(plan, rec)["ok"]


# ══ 6. WHAT THE GATE ORDER MUST NOT MOVE ═════════════════════════════════════════════

def test_never_automatic_is_untouched(tmp_path):
    """The gate ORDER must not weaken the wall: an
    unratified proposal is still a hard refusal, checked or not."""
    repo, cluster = _provable(tmp_path)
    for plan in (pz.plan_parameterized_merge(cluster, repo),
                 pz.plan_parameterized_merge(cluster, repo, prove=True)):
        verdict = pz.check_ratification(plan, None)
        assert not verdict["ok"]


def test_an_unprovable_proposal_is_still_produced_not_suppressed(tmp_path):
    """The refusal is the opening act, not a disappearance: the reader still
    gets the whole proposal — what it would do, what it drops — and the
    verdict on top. Hiding it would deny the reader the one thing that makes
    a refusal trustworthy, which is seeing what was refused."""
    repo, cluster = _unprovable(tmp_path)
    plan = pz.plan_parameterized_merge(cluster, repo, prove=True)
    assert plan["ok"] is True
    assert plan["members"] and plan["shared_code"]
    assert plan["provability"]["provable"] is False
