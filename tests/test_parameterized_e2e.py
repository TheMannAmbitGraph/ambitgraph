"""The ratification CHANNEL, apply + restore, and the fixture end to end.

Ratification rides the EXISTING per-unit rulings channel,
    extended — never a parallel mechanism. `rulings.json` carries one block for it:

        "parameterizations": {"dup003": {"ruling": "ratified",
                                         "proposal_sha256": "<64 hex>",
                                         "parameters": {"demo_switch":
                                                        "entity_cls"}}}

    `build_ratified` validates it and stamps the SAME `decided_by`
    provenance every other ratification carries — the human named verbatim
    (authority is delegated, never assumed). The proposal is
    identified by CONTENT HASH so a ratification cannot cover a
    since-changed proposal: the stale-map guard, applied to a
    ratification instead of a map.

Apply happens only after every earlier gate passes. Any red restores every
touched file.

The whole sequence over a synthetic parameterizable pair — identical async
    bodies differing in one free entity-class name —
    detect, propose, ratify, per-site green BEFORE, apply, per-site green
    AFTER, record. Plus a SABOTAGE proof: cross-bind one site's shim
    and the suite MUST go red. A characterization suite that cannot fail
    proves nothing.
"""
import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest

from ambitgraph import parameterize as pz
from ambitgraph.cli import EXIT_ERROR, main
from ambitgraph.ratify import build_ratified
from test_parameterized_wall import param_cluster, param_repo, param_scan

WHO = "Keeper (owner), verbatim approval"


# ── the channel ────────────────────────────────────────────────────────────

def _u(anchor):
    return {"anchor": anchor, "file": anchor.split("::")[0],
            "hook": anchor.split("::")[-1], "granularity": "component",
            "role": "filler", "parent": "", "confidence": "high",
            "family_structural": "platforms", "family_declared": "platform",
            "family_declared_confidence": "high", "hint": "h",
            "evidence": "e"}


def _draft(cluster):
    return {"repo": "r", "engine": "e",
            "units": [_u(m["anchor"]) for m in cluster["members"]],
            "families": [], "stats": {}}


def _rulings(cluster, sha, *, ruling="ratified", who=WHO, parameters=None):
    return {"bulk": {}, "queue": {},
            "units": {m["anchor"]: "keep" for m in cluster["members"]},
            "decided_by": who,
            "parameterizations": {
                cluster["id"]: {"ruling": ruling, "proposal_sha256": sha,
                                **({"parameters": parameters}
                                   if parameters else {})}}}


def test_the_channel_carries_a_parameterization_ruling_with_provenance():
    cluster = param_cluster()
    out = build_ratified(_draft(cluster), _rulings(cluster, "a" * 64))
    got = out["parameterizations"]["dup003"]
    assert got["ruling"] == "ratified"
    assert got["proposal_sha256"] == "a" * 64
    assert got["decided_by"] == WHO           # the human, verbatim
    # and the ORDINARY channel is untouched — same units, same statuses
    assert all(u["status"] == "ratified" for u in out["units"])
    assert all(u["ruled_by"] == WHO for u in out["units"])


def test_the_channel_carries_a_parameter_rename_the_human_made():
    """Renames in ratification are binding. The mechanical parameter name
    is a starting point, not a decision."""
    cluster = param_cluster()
    out = build_ratified(_draft(cluster),
                         _rulings(cluster, "a" * 64,
                                  parameters={"demo_switch": "entity_cls"}))
    assert out["parameterizations"]["dup003"]["parameters"] == \
        {"demo_switch": "entity_cls"}


def test_a_corrupt_parameterization_ruling_is_a_hard_error_never_a_map():
    """Nothing in a rulings file is silently dropped, and an invalid
    ratification value must never quietly become an authoritative map — the ingest's
    standing posture, extended to this block."""
    cluster = param_cluster()
    for block, word in (
            ({"dup003": {"ruling": "maybe", "proposal_sha256": "a" * 64}},
             "maybe"),
            ({"dup003": {"ruling": "ratified", "proposal_sha256": "nope"}},
             "sha256"),
            ({"dup003": {"ruling": "ratified"}}, "sha256"),
            ({"dup003": "ratified"}, "dup003"),
    ):
        r = _rulings(cluster, "a" * 64)
        r["parameterizations"] = block
        with pytest.raises(ValueError) as e:
            build_ratified(_draft(cluster), r)
        assert word in str(e.value), (block, str(e.value))


def test_a_parameterization_ruling_without_decided_by_is_a_hard_error():
    cluster = param_cluster()
    with pytest.raises(ValueError) as e:
        build_ratified(_draft(cluster), _rulings(cluster, "a" * 64, who=""))
    assert "decided_by" in str(e.value)


def test_a_delta_carry_does_not_drop_a_parameterization_ruling():
    """A carried ratification must not silently lose the second question's answer;
    the content hash is what keeps the carry honest."""
    from ambitgraph.ratify import carry_rulings

    cluster = param_cluster()
    base = build_ratified(_draft(cluster), _rulings(cluster, "a" * 64))
    out = carry_rulings(base, _draft(cluster),
                        [m["anchor"] for m in cluster["members"]], "run-a")
    assert out["parameterizations"]["dup003"]["decided_by"] == WHO


def test_a_malformed_baseline_parameterizations_refuses_not_crashes():
    """`_parameterizations` guards this shape at
    rulings-file INGEST (build_ratified), and `carry_rulings` reads a
    baseline map's `parameterizations` block too: a bare `dict(...)` call
    there would crash (AttributeError/TypeError) on a corrupted baseline
    instead of refusing in plain words — refuse-by-default is the standing law even
    for a baseline this module did not itself just validate."""
    from ambitgraph.ratify import carry_rulings

    cluster = param_cluster()
    for bad in ([{"dup003": {"ruling": "ratified"}}], "dup003"):
        with pytest.raises(ValueError) as e:
            carry_rulings({"parameterizations": bad}, _draft(cluster),
                          [m["anchor"] for m in cluster["members"]], "run-a")
        assert "parameterizations" in str(e.value)


# ── the fixture, end to end, through the real CLI ──────────────────────────

def _ratify(scan, cluster, sha, **kw):
    (scan / "map").mkdir(parents=True, exist_ok=True)
    (scan / "map" / "draft_map.json").write_text(
        json.dumps(_draft(cluster)), encoding="utf-8", newline="\n")
    (scan / "rulings.json").write_text(
        json.dumps(_rulings(cluster, sha, **kw)), encoding="utf-8",
        newline="\n")
    return main(["ratify", "--scan", str(scan)])


def _merge(scan, repo, *extra):
    return main(["merge", "--scan", str(scan), "--cluster", "dup003",
                 "--repo", str(repo), "--parameterized", "--execute", *extra])


def _pytest(repo, tfile):
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", str(tfile)],
                       cwd=str(repo), capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def test_detect_propose_ratify_prove_apply_prove_record(tmp_path, capsys):
    repo = param_repo(tmp_path)
    cluster = param_cluster()
    scan = param_scan(tmp_path, cluster)
    before = {s: (repo / "pkg" / f"{s}.py").read_text(encoding="utf-8")
              for s in ("switch", "climate")}

    # ── the refusal is the opening act, and it hands over the proposal ──
    assert _merge(scan, repo) == EXIT_ERROR
    out = capsys.readouterr().out
    proposal_p = scan / "parameterize-dup003" / "proposal.json"
    assert proposal_p.exists(), out
    assert "proposal" in out.lower(), out
    proposal = json.loads(proposal_p.read_text(encoding="utf-8"))
    sha = proposal["proposal_sha256"]
    # nothing moved
    for s, text in before.items():
        assert (repo / "pkg" / f"{s}.py").read_text(encoding="utf-8") == text

    # ── the human rules, through the existing channel ──
    assert _ratify(scan, cluster, sha) == 0
    rmap = json.loads((scan / "map" / "ratified_map.json")
                      .read_text(encoding="utf-8"))
    assert rmap["parameterizations"]["dup003"]["decided_by"] == WHO

    # ── the whole sequence ──
    rc = _merge(scan, repo)
    out = capsys.readouterr().out
    assert rc == 0, out

    shared = repo / "pkg" / "ambit_shared_dup003.py"
    assert shared.exists()
    shared_text = shared.read_text(encoding="utf-8")
    assert "*, demo_switch" in shared_text
    assert "demo_switch(coordinator, entry)" in shared_text
    for stem, binding in (("switch", "DemoSwitch"), ("climate", "DemoClimate")):
        site = (repo / "pkg" / f"{stem}.py").read_text(encoding="utf-8")
        assert ("from .ambit_shared_dup003 import async_start_platform as "
                "_ambit_async_start_platform") in site
        assert f"demo_switch={binding}" in site
        assert "async def async_start_platform(" in site      # the site keeps a def

    art = scan / "parameterize-dup003"
    assert (art / "change.patch").exists()
    report = (art / "merge-report.html").read_text(encoding="utf-8")
    assert "demo_switch" in report and "DemoClimate" in report
    assert "delete your code" not in report.lower()

    # ── the record ──
    rec = json.loads((scan / "map" / "merged_map.json")
                     .read_text(encoding="utf-8"))["clusters"][0]
    assert rec["kind"] == "parameterized"
    assert rec["proposal_sha256"] == sha
    assert rec["ratified_by"] == WHO
    assert set(rec["per_site_proof"]) == {
        "pkg/switch.py::async_start_platform",
        "pkg/climate.py::async_start_platform"}
    assert all(v > 0 for v in rec["per_site_proof"].values())

    # ── the same tests are still green, from the shipped artifact ──
    tfile = repo / "tests_ambit" / "test_parameterized_dup003.py"
    assert tfile.exists()
    rc2, tout = _pytest(repo, tfile)
    assert rc2 == 0, tout


def test_a_ratified_parameter_rename_is_what_gets_built(tmp_path, capsys):
    """Renames in ratification are binding: `check_ratification` validates and
    returns the human's rename, and the shared unit, every site's shim and
    the merge record must all carry it -- never the mechanical name.
    The ratified name must be what gets built, end to end."""
    repo = param_repo(tmp_path)
    cluster = param_cluster()
    scan = param_scan(tmp_path, cluster)
    assert _merge(scan, repo) == EXIT_ERROR
    sha = json.loads((scan / "parameterize-dup003" / "proposal.json")
                     .read_text(encoding="utf-8"))["proposal_sha256"]
    assert _ratify(scan, cluster, sha,
                   parameters={"demo_switch": "entity_cls"}) == 0

    rc = _merge(scan, repo)
    out = capsys.readouterr().out
    assert rc == 0, out

    shared_text = (repo / "pkg" / "ambit_shared_dup003.py").read_text(
        encoding="utf-8")
    assert "entity_cls" in shared_text
    assert "demo_switch" not in shared_text

    for stem, binding in (("switch", "DemoSwitch"), ("climate", "DemoClimate")):
        site = (repo / "pkg" / f"{stem}.py").read_text(encoding="utf-8")
        assert f"entity_cls={binding}" in site
        assert "demo_switch" not in site

    rec = json.loads((scan / "map" / "merged_map.json")
                     .read_text(encoding="utf-8"))["clusters"][0]
    assert rec["parameters"] == ["entity_cls"]

    # and the SAME shipped tests are still green under the ratified name
    tfile = repo / "tests_ambit" / "test_parameterized_dup003.py"
    rc2, tout = _pytest(repo, tfile)
    assert rc2 == 0, tout


def test_a_rename_of_a_nonexistent_parameter_refuses_in_plain_words(
        tmp_path, capsys):
    repo = param_repo(tmp_path)
    cluster = param_cluster()
    scan = param_scan(tmp_path, cluster)
    assert _merge(scan, repo) == EXIT_ERROR
    sha = json.loads((scan / "parameterize-dup003" / "proposal.json")
                     .read_text(encoding="utf-8"))["proposal_sha256"]
    assert _ratify(scan, cluster, sha,
                   parameters={"not_a_real_parameter": "entity_cls"}) == 0

    rc = _merge(scan, repo)
    out = capsys.readouterr().out
    assert rc != 0, out
    assert "refused:" in out and "Traceback" not in out, out
    assert "not_a_real_parameter" in out, out
    assert not (repo / "pkg" / "ambit_shared_dup003.py").exists()


def test_the_sabotage_proof_cross_bound_shim_turns_the_suite_red(tmp_path):
    """The sabotage proof, a build gate and not a nicety. Take a consolidated, all-green
    cluster; edit one site's shim to pass a DIFFERENT site's binding. The
    suite MUST go red, naming that site. If it stays green, the tests do not
    observe the parameter and every green in the cluster is worthless."""
    repo = param_repo(tmp_path)
    cluster = param_cluster()
    scan = param_scan(tmp_path, cluster)
    assert _merge(scan, repo) == EXIT_ERROR
    sha = json.loads((scan / "parameterize-dup003" / "proposal.json")
                     .read_text(encoding="utf-8"))["proposal_sha256"]
    assert _ratify(scan, cluster, sha) == 0
    assert _merge(scan, repo) == 0

    tfile = repo / "tests_ambit" / "test_parameterized_dup003.py"
    assert _pytest(repo, tfile)[0] == 0                     # green first

    site = repo / "pkg" / "switch.py"
    site.write_text(site.read_text(encoding="utf-8")
                    .replace("demo_switch=DemoSwitch",
                             "demo_switch=DemoClimate"),
                    encoding="utf-8", newline="\n")
    rc, out = _pytest(repo, tfile)
    assert rc != 0, out
    # RED, and it names the site that was cross-bound — not the other one
    assert "test_site_0_pkg_switch_pyasync_start_platform" in out, out
    assert "climate" not in out.split("short test summary")[-1], out
    assert "1 failed, 2 passed" in out, out
    # and the trace shows WHICH binding arrived: the proof observes the
    # parameter, which is the whole point of the sabotage proof
    assert "DemoClimate" in out and "DemoSwitch" in out, out


def test_a_red_after_apply_restores_every_touched_file(tmp_path, monkeypatch,
                                                       capsys):
    """Never ship red. The cross-bind sabotage driven through the REAL CLI:
    apply writes a wrong binding, step 4 goes red, and the working copy must
    come back byte-identical with no shared unit and no success marker."""
    repo = param_repo(tmp_path)
    cluster = param_cluster()
    scan = param_scan(tmp_path, cluster)
    assert _merge(scan, repo) == EXIT_ERROR
    sha = json.loads((scan / "parameterize-dup003" / "proposal.json")
                     .read_text(encoding="utf-8"))["proposal_sha256"]
    assert _ratify(scan, cluster, sha) == 0

    before = {p.name: p.read_bytes() for p in (repo / "pkg").glob("*.py")}
    real = pz.apply_parameterized_merge

    def sabotage(plan, repo_):
        applied = real(plan, repo_)
        site = Path(repo_) / "pkg" / "switch.py"
        site.write_text(site.read_text(encoding="utf-8")
                        .replace("demo_switch=DemoSwitch",
                                 "demo_switch=DemoClimate"),
                        encoding="utf-8", newline="\n")
        return applied

    monkeypatch.setattr(pz, "apply_parameterized_merge", sabotage)
    rc = _merge(scan, repo)
    out = capsys.readouterr().out
    assert rc != 0, out
    assert "RESTORED" in out, out
    assert not (repo / "pkg" / "ambit_shared_dup003.py").exists()
    after = {p.name: p.read_bytes() for p in (repo / "pkg").glob("*.py")}
    assert after == before
    assert not (scan / "parameterize-dup003" / "merge-report.html").exists()


def test_a_red_after_apply_restores_crlf_files_byte_identical(tmp_path,
                                                               monkeypatch,
                                                               capsys):
    """The restore-after-red path restores each backup byte for byte:
    reading it with universal-newline translation and writing it back raw
    would silently rewrite every line ending of a CRLF source file while
    printing "back to its pre-merge state". A CRLF fixture, driven through
    the sabotage rig `test_a_red_after_apply_restores_every_
    touched_file` already uses, proves the restore is byte-identical."""
    repo = param_repo(tmp_path)
    for stem in ("switch", "climate"):
        p = repo / "pkg" / f"{stem}.py"
        p.write_bytes(p.read_text(encoding="utf-8")
                      .replace("\n", "\r\n").encode("utf-8"))
    cluster = param_cluster()
    scan = param_scan(tmp_path, cluster)
    assert _merge(scan, repo) == EXIT_ERROR
    sha = json.loads((scan / "parameterize-dup003" / "proposal.json")
                     .read_text(encoding="utf-8"))["proposal_sha256"]
    assert _ratify(scan, cluster, sha) == 0

    before = {p.name: p.read_bytes() for p in (repo / "pkg").glob("*.py")}
    real = pz.apply_parameterized_merge

    def sabotage(plan, repo_):
        applied = real(plan, repo_)
        site = Path(repo_) / "pkg" / "switch.py"
        site.write_text(site.read_text(encoding="utf-8")
                        .replace("demo_switch=DemoSwitch",
                                 "demo_switch=DemoClimate"),
                        encoding="utf-8", newline="\n")
        return applied

    monkeypatch.setattr(pz, "apply_parameterized_merge", sabotage)
    rc = _merge(scan, repo)
    out = capsys.readouterr().out
    assert rc != 0, out
    assert "RESTORED" in out, out
    after = {p.name: p.read_bytes() for p in (repo / "pkg").glob("*.py")}
    assert after == before                  # byte-identical, CRLF and all
    for name in ("switch.py", "climate.py"):
        assert after[name].count(b"\r\n") == before[name].count(b"\r\n")


def test_a_sync_body_refuses_at_the_proposal_not_after_ratification(
        tmp_path, capsys):
    """v0's per-site pin can only run a body as a
    coroutine, so a SYNC body can never be characterized, and the refusal
    comes first: refusing only from `run_module_stub`, deep inside
    `--execute`, would come AFTER a human had been asked to read and ratify
    a proposal v0 could never complete. dup006 — a named `parameterizable`
    target — is exactly this shape (a plain `def`, not `async def`). The
    refusal has to be the opening act: no proposal.json, no rulings-file
    instructions, nothing to ratify."""
    repo = param_repo(tmp_path, is_async=False)
    cluster = param_cluster()
    scan = param_scan(tmp_path, cluster)
    rc = _merge(scan, repo)
    out = capsys.readouterr().out
    assert rc != 0, out
    assert "refused:" in out and "Traceback" not in out, out
    assert "async" in out.lower(), out
    assert not (scan / "parameterize-dup003" / "proposal.json").exists(), out
    assert not (scan / "parameterize-dup003" / "proposal.md").exists(), out


def test_a_kwonly_name_mismatch_refuses_at_the_proposal(tmp_path, capsys):
    """The shim is generated from the SITE's
    own signature so a keyword caller stays correct. When a non-medoid
    site spells its keyword-only parameter differently from the medoid
    (legal — it's a BOUND name, alpha-equivalence permits it), a naive
    shim would forward the site's own spelling to a shared unit built from
    the medoid's, which TypeErrors. Catch it at the proposal, not after a human
    ratifies and --execute runs code that provably fails."""
    from test_parameterized_wall import _ENTITY, _SITE

    def site(stem, cls, kw):
        text = _SITE.format(cls=cls, doc=f"Set up the demo {stem} platform.")
        return text.replace(
            "    async_register_items,\n) -> None:",
            f"    async_register_items,\n    *,\n    {kw}=False,\n) -> None:")

    repo = tmp_path / "repo"
    pkg = repo / "pkg"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8", newline="\n")
    (pkg / "const.py").write_text('DOMAIN = "demo"\n', encoding="utf-8",
                                  newline="\n")
    (pkg / "entity.py").write_text(_ENTITY, encoding="utf-8", newline="\n")
    (pkg / "switch.py").write_text(site("switch", "DemoSwitch", "loud"),
                                   encoding="utf-8", newline="\n")
    (pkg / "climate.py").write_text(site("climate", "DemoClimate", "noisy"),
                                    encoding="utf-8", newline="\n")

    cluster = param_cluster()
    scan = param_scan(tmp_path, cluster)
    rc = _merge(scan, repo)
    out = capsys.readouterr().out
    assert rc != 0, out
    assert "refused:" in out and "Traceback" not in out, out
    assert "loud" in out and "noisy" in out, out
    assert not (scan / "parameterize-dup003" / "proposal.json").exists(), out


_SAME_FILE_MOD = '''from .const import DOMAIN
from .entity import {cls_a}
from .entity import {cls_b}


async def setup_switch(core, entry, add) -> None:
    """Set up the demo switch platform."""
    coordinator = core.data[DOMAIN]
    entity = {cls_a}(coordinator, entry)
    add([entity])


async def setup_climate(core, entry, add) -> None:
    """Set up the demo climate platform."""
    coordinator = core.data[DOMAIN]
    entity = {cls_b}(coordinator, entry)
    add([entity])
'''


def test_a_same_file_cluster_emits_the_import_once(tmp_path):
    """A same-file cluster (the dominant real
    shape per merge.py's own "50 of the 51 real whole-class clusters") had
    `_shim` prepend the shared-unit import into EACH member's replacement,
    and `apply_merge` splices each replacement independently — so one
    module came back with the identical `from ... import ...` line twice, a
    redefinition a linter flags. One shared unit is imported once per file
    that uses it."""
    from test_parameterized_wall import _ENTITY

    repo = tmp_path / "repo"
    pkg = repo / "pkg"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8", newline="\n")
    (pkg / "const.py").write_text('DOMAIN = "demo"\n', encoding="utf-8",
                                  newline="\n")
    (pkg / "entity.py").write_text(_ENTITY, encoding="utf-8", newline="\n")
    (pkg / "m.py").write_text(
        _SAME_FILE_MOD.format(cls_a="DemoSwitch", cls_b="DemoClimate"),
        encoding="utf-8", newline="\n")

    cluster = {"id": "dupSF", "size": 2, "medoid": "pkg/m.py::setup_switch",
              "members": [{"file": "pkg/m.py",
                           "anchor": "pkg/m.py::setup_switch", "line": 6},
                          {"file": "pkg/m.py",
                           "anchor": "pkg/m.py::setup_climate", "line": 13}]}
    plan = pz.plan_parameterized_merge(cluster, repo)
    assert plan["ok"], plan.get("reason")
    pz.apply_parameterized_merge(plan, repo)

    text = (repo / "pkg" / "m.py").read_text(encoding="utf-8")
    import_line = (f"from {plan['shared_module_import']} import "
                   f"{plan['canonical']} as {plan['shared_alias']}")
    assert text.count(import_line) == 1, text
    compile(text, "pkg/m.py", "exec")            # still valid Python


def test_keyword_only_injection_keeps_multiline_signature_indented():
    """`_insert_at` writes at the close-paren
    TOKEN position with no indentation of its own. When the closing paren
    sits alone on its own line (a common Black/ruff multi-line-signature
    style, and the MULTILINE_SIG fixture in test_merge.py), an inserted
    keyword-only clause would land at column 0 — `*, demo_switch)` —
    breaking the visual indentation of code generated to be
    "reviewable"."""
    code = ("async def async_start_platform(\n"
            "    core,\n"
            "    entry,\n"
            "    async_register_items,\n"
            ") -> None:\n"
            "    pass\n")
    out, why = pz._add_keyword_only_params(code, "async_start_platform",
                                           ["demo_switch"])
    assert why is None, why
    assert "\n*, demo_switch)" not in out, out
    assert "\n    *, demo_switch)" in out, out
    ast.parse(out)


def test_a_stale_ratification_refuses_after_the_code_moves(tmp_path, capsys):
    """The ratification stands until the code changes. Ratify, then move a
    site's binding: the ratified table no longer describes the code."""
    repo = param_repo(tmp_path)
    cluster = param_cluster()
    scan = param_scan(tmp_path, cluster)
    assert _merge(scan, repo) == EXIT_ERROR
    sha = json.loads((scan / "parameterize-dup003" / "proposal.json")
                     .read_text(encoding="utf-8"))["proposal_sha256"]
    assert _ratify(scan, cluster, sha) == 0

    site = repo / "pkg" / "climate.py"
    site.write_text(site.read_text(encoding="utf-8")
                    .replace("DemoClimate", "DemoLight"),
                    encoding="utf-8", newline="\n")
    rc = _merge(scan, repo)
    out = capsys.readouterr().out
    assert rc != 0, out
    assert "refused:" in out and "Traceback" not in out, out
    assert "stale" in out.lower() or "changed" in out.lower(), out
    assert not (repo / "pkg" / "ambit_shared_dup003.py").exists()


def test_an_unresolvable_binding_refuses_the_whole_proposal(tmp_path, capsys):
    repo = param_repo(tmp_path, entity_imports=False)
    scan = param_scan(tmp_path)
    rc = _merge(scan, repo)
    out = capsys.readouterr().out
    assert rc != 0, out
    assert "refused:" in out and "Traceback" not in out, out
    assert "DemoClimate" in out, out
    assert not (scan / "parameterize-dup003" / "proposal.json").exists()


def test_a_site_whose_characterization_cannot_generate_refuses(tmp_path,
                                                               capsys):
    """Plain iteration over a stub is DEFINED and
    succeeds on its own (test_parameterized_iteration.py) — so the
    fixture that still has to fail this gate needs a shape sentinels
    genuinely cannot pin: a branch on an iterated element's truthiness,
    not the iteration itself."""
    repo = param_repo(tmp_path)
    for stem in ("switch", "climate"):
        p = repo / "pkg" / f"{stem}.py"
        p.write_text(p.read_text(encoding="utf-8").replace(
            "    async_register_items([entity])",
            "    for extra in coordinator:\n"
            "        if extra:\n"
            "            async_register_items([extra])"),
            encoding="utf-8", newline="\n")
    cluster = param_cluster()
    scan = param_scan(tmp_path, cluster)
    assert _merge(scan, repo) == EXIT_ERROR
    sha = json.loads((scan / "parameterize-dup003" / "proposal.json")
                     .read_text(encoding="utf-8"))["proposal_sha256"]
    assert _ratify(scan, cluster, sha) == 0
    capsys.readouterr()
    rc = _merge(scan, repo)
    out = capsys.readouterr().out
    assert rc != 0, out
    assert "refused:" in out and "Traceback" not in out, out
    assert not (repo / "pkg" / "ambit_shared_dup003.py").exists()


def test_the_execute_gate_still_guards_the_rce_surface(tmp_path, capsys):
    """Characterization EXECUTES the scanned repo's own code on this
    machine. Ratified or not, that happens only behind --execute."""
    repo = param_repo(tmp_path)
    cluster = param_cluster()
    scan = param_scan(tmp_path, cluster)
    assert _merge(scan, repo) == EXIT_ERROR
    sha = json.loads((scan / "parameterize-dup003" / "proposal.json")
                     .read_text(encoding="utf-8"))["proposal_sha256"]
    assert _ratify(scan, cluster, sha) == 0
    capsys.readouterr()
    rc = main(["merge", "--scan", str(scan), "--cluster", "dup003",
               "--repo", str(repo), "--parameterized"])
    out = capsys.readouterr().out
    assert rc != 0, out
    assert "--execute" in out, out
    assert not (repo / "pkg" / "ambit_shared_dup003.py").exists()
