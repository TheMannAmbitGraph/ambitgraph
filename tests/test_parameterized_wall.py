"""THE NEVER-AUTOMATIC WALL. This file pins the parameterized apply path's
constitution in tests, because a never-automatic rule held only in prose
is not enforced.

What the wall says, in plain words:

  A PARAMETERIZED merge changes the SHAPE of code at every call site — it
  lifts a name each site spells differently into an explicit parameter and
  rewrites every site to pass its own binding. That is not the literal
  path's "these bytes are the same bytes, put them in one place". It is a
  design decision about somebody else's codebase, and nothing in the source
  can answer whether a difference is a parameter or a distinction worth
  keeping. So it NEVER applies without a recorded human
  ratification. There is no flag that skips it.

  `--demo` does NOT bypass it. The demo waiver exists for the LITERAL path,
  where the cluster ratification answers one question — "are these copies
  one unit?" — and a labeled demo run on an unratified cluster consolidates
  byte-identical text. A parameterized proposal asks a SECOND question that
  the demo waiver never covered, and answering it wrongly rewrites every
  member site. So the demo waiver stops at this wall, loudly.

  A ratification names the HUMAN verbatim (decided_by provenance:
  authority is delegated, never assumed) and identifies the PROPOSAL by
  content hash. A ratification of a proposal that has since changed is a
  stale "yes", and a stale yes is not consent — the stale-map guard
  applied to a ratification instead of a map.

Everything here is a CLI-level assertion (exit code + message shape) plus
the gate function underneath it, because the wall has to hold at the surface
a human actually touches. Refuse-by-default, in plain words, never a
traceback.
"""
import json
import sys

import pytest

from ambitgraph.cli import main
from ambitgraph.shell_word import shell_word

from _shell_quoting import quoted_spaced_path  # tests/_shell_quoting.py

# ── the fixture: dup003's shape ─────────────────────────────────────────────
# Two async `async_start_platform` sites in ONE package directory whose bodies
# are identical except for a single free entity-class name — the shape the
# engine calls `parameterizable`: one or two discrete free-name substitution
# points in an otherwise byte-for-byte identical body. An invented package,
# written out as fixture literals so the proof stays hermetic — the same
# rule test_merge_async.py's dup004 fixture follows.

_SITE = '''from plantkit.settings_store import SettingsRecord
from plantkit.core import PlantCore

from .const import DOMAIN
from .entity import {cls}


async def async_start_platform(
    core: PlantCore,
    entry: SettingsRecord,
    async_register_items,
) -> None:
    """{doc}"""
    coordinator = core.data[DOMAIN]
    entity = {cls}(coordinator, entry)
    async_register_items([entity])
'''

_ENTITY = '''class DemoSwitch:
    """A switch entity."""


class DemoClimate:
    """A climate entity."""


class DemoLight:
    """A light entity."""
'''


def param_repo(tmp_path, *, sites=(("switch", "DemoSwitch"),
                                   ("climate", "DemoClimate")),
               entity_imports=True, is_async=True):
    """The working copy. `sites` is (module stem, entity class) pairs;
    `entity_imports=False` drops the `from .entity import X` line at every
    NON-medoid site, which is how the unresolvable-binding refusal fixture
    is built. `is_async=False` turns every site into a plain `def` — dup006's
    own shape, the sync-narrowing refusal fixture."""
    repo = tmp_path / "repo"
    pkg = repo / "pkg"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8", newline="\n")
    (pkg / "const.py").write_text('DOMAIN = "demo"\n', encoding="utf-8",
                                  newline="\n")
    (pkg / "entity.py").write_text(_ENTITY, encoding="utf-8", newline="\n")
    for i, (stem, cls) in enumerate(sites):
        text = _SITE.format(cls=cls, doc=f"Set up the demo {stem} platform.")
        if not entity_imports and i > 0:
            text = text.replace(f"from .entity import {cls}\n", "")
        if not is_async:
            text = text.replace("async def async_start_platform(",
                                "def async_start_platform(")
        (pkg / f"{stem}.py").write_text(text, encoding="utf-8", newline="\n")
    return repo


def param_cluster(sites=(("switch", "DemoSwitch"),
                         ("climate", "DemoClimate")), cid="dup003"):
    members = [{"file": f"pkg/{stem}.py",
                "anchor": f"pkg/{stem}.py::async_start_platform",
                "line": 8}
               for stem, _cls in sites]
    return {"id": cid, "size": len(members), "mean_similarity": 0.97,
            "medoid": members[0]["anchor"], "members": members}


def param_scan(tmp_path, cluster=None, ratified_map=None):
    """A scan --out dir shaped exactly the way `ambit merge` reads one.
    No inventory manifest: `stale_members` then returns None and the CLI
    prints its honest "could not verify the map against the tree" note,
    which is the same posture test_merge_async.py's CLI fixture uses."""
    scan = tmp_path / "scan"
    (scan / "results").mkdir(parents=True)
    (scan / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [cluster or param_cluster()]}),
        encoding="utf-8", newline="\n")
    if ratified_map is not None:
        (scan / "map").mkdir(parents=True, exist_ok=True)
        (scan / "map" / "ratified_map.json").write_text(
            json.dumps(ratified_map), encoding="utf-8", newline="\n")
    return scan


def ratified_map_for(cluster, *, proposal_sha, decided_by,
                     ruling="ratified", parameters=None):
    """A ratified_map.json carrying BOTH channels: every member unit ruled
    through the ordinary per-unit rulings channel, and the
    cluster's PARAMETERIZATION ruled in the parameterizations block that
    channel also carries. Built by hand here on purpose — the wall must
    refuse a hand-written map exactly as it refuses a generated one."""
    return {"repo": "", "engine": "",
            "units": [{"anchor": m["anchor"], "status": "ratified",
                       "ruled_via": "unit-ruling", "ruled_by": decided_by}
                      for m in cluster["members"]],
            "parameterizations": {
                cluster["id"]: {"ruling": ruling,
                                "proposal_sha256": proposal_sha,
                                "parameters": parameters or {},
                                "decided_by": decided_by}},
            "stats": {}, "ignored": {}}


def _merge(scan, repo, *extra, cid="dup003"):
    return main(["merge", "--scan", str(scan), "--cluster", cid,
                 "--repo", str(repo), "--parameterized", "--execute", *extra])


def _untouched(repo, cid="dup003"):
    """Nothing was written: no shared unit, and every site still owns its
    own def rather than a delegating shim."""
    assert not (repo / "pkg" / f"ambit_shared_{cid}.py").exists()
    for stem in ("switch", "climate"):
        text = (repo / "pkg" / f"{stem}.py").read_text(encoding="utf-8")
        assert "async def async_start_platform(" in text
        assert "ambit_shared" not in text


# ── (0) the wall itself ─────────────────────────────────────────────────────

def test_unratified_parameterized_merge_is_a_hard_refusal(tmp_path, capsys):
    repo = param_repo(tmp_path)
    scan = param_scan(tmp_path)
    rc = _merge(scan, repo)
    out = capsys.readouterr().out
    assert rc != 0, out
    assert out.lstrip().startswith("refused:") or "\nrefused:" in out, out
    assert "Traceback" not in out
    low = out.lower()
    assert "ratif" in low, out
    assert "parameter" in low, out
    _untouched(repo)


def test_the_unratified_refusal_says_how_to_ratify_in_steps_that_work(
        tmp_path, capsys):
    # the refusal is the one place that says how to ratify a proposal:
    # `ambit ratify` without --rulings reads only <scan>/rulings.json, and a
    # parameterization entry without a top-level decided_by is refused
    repo = param_repo(tmp_path)
    scan = param_scan(tmp_path)
    rc = main(["merge", "--scan", str(scan), "--cluster", "dup003",
               "--repo", str(repo), "--parameterized"])
    lines = capsys.readouterr().out.splitlines()
    assert rc != 0, lines
    assert ('  to ratify it, add to your rulings file, beside a "decided_by" '
            'that names who ruled:') in lines, lines
    assert (f"  then run `ambit ratify --scan {shell_word(scan)} "
            f"--rulings <that file>` "
            f"and re-run this command.") in lines, lines
    _untouched(repo)


def test_the_ratify_step_quotes_a_scan_folder_with_a_space_for_this_shell(
        tmp_path, capsys):
    repo = param_repo(tmp_path)
    scan = param_scan(tmp_path / "my work")
    rc = main(["merge", "--scan", str(scan), "--cluster", "dup003",
               "--repo", str(repo), "--parameterized"])
    lines = capsys.readouterr().out.splitlines()
    assert rc != 0, lines
    # the space in "my work" means the folder can never be printed bare; the
    # quoted form is spelled by the test, never by the product's own rule
    quoted = quoted_spaced_path(scan)
    assert (f"  then run `ambit ratify --scan {quoted} --rulings <that file>` "
            f"and re-run this command.") in lines, lines


def test_demo_does_not_bypass_the_parameterized_wall(tmp_path, capsys):
    repo = param_repo(tmp_path)
    scan = param_scan(tmp_path)
    rc = _merge(scan, repo, "--demo")
    out = capsys.readouterr().out
    assert rc != 0, out
    assert "refused:" in out, out
    assert "Traceback" not in out
    low = out.lower()
    # the refusal must SAY that the demo waiver stops here, not merely
    # decline — a reader who passed --demo deliberately is owed the reason
    assert "demo" in low, out
    assert "ratif" in low, out
    _untouched(repo)


def test_a_unit_ratification_alone_does_not_ratify_a_parameterization(
        tmp_path, capsys):
    """The literal path's question ("are these copies one unit?") answered
    YES for every member is NOT an answer to the parameterization question.
    A ratified_map with every unit ratified and no parameterizations block
    must still refuse."""
    cluster = param_cluster()
    repo = param_repo(tmp_path)
    rmap = {"units": [{"anchor": m["anchor"], "status": "ratified",
                       "ruled_via": "unit-ruling", "ruled_by": "Keeper"}
                      for m in cluster["members"]]}
    scan = param_scan(tmp_path, cluster, ratified_map=rmap)
    rc = _merge(scan, repo)
    out = capsys.readouterr().out
    assert rc != 0, out
    assert "refused:" in out and "Traceback" not in out, out
    _untouched(repo)


def test_a_ratification_of_a_since_changed_proposal_refuses(tmp_path, capsys):
    """The stale-map rule, applied to a RULING: the human agreed to
    a specific substitution table. If the proposal the engine generates now
    hashes differently, that yes described other code."""
    cluster = param_cluster()
    repo = param_repo(tmp_path)
    rmap = ratified_map_for(cluster, proposal_sha="0" * 64,
                            decided_by="Keeper (owner), 2025-01-15")
    scan = param_scan(tmp_path, cluster, ratified_map=rmap)
    rc = _merge(scan, repo)
    out = capsys.readouterr().out
    assert rc != 0, out
    assert "refused:" in out and "Traceback" not in out, out
    low = out.lower()
    assert "stale" in low or "changed" in low, out
    _untouched(repo)


def test_a_ratification_without_decided_by_refuses(tmp_path, capsys):
    """Authority is delegated, never assumed — a ratification that does not
    name the human verbatim is not a ratification."""
    from ambitgraph import parameterize as pz

    cluster = param_cluster()
    repo = param_repo(tmp_path)
    proposal = pz.plan_parameterized_merge(cluster, repo)
    assert proposal["ok"], proposal.get("reason")
    rmap = ratified_map_for(cluster, proposal_sha=proposal["proposal_sha256"],
                            decided_by="")
    scan = param_scan(tmp_path, cluster, ratified_map=rmap)
    rc = _merge(scan, repo)
    out = capsys.readouterr().out
    assert rc != 0, out
    assert "refused:" in out and "Traceback" not in out, out
    assert "decided_by" in out or "who" in out.lower(), out
    _untouched(repo)


def test_a_rejected_parameterization_refuses(tmp_path, capsys):
    from ambitgraph import parameterize as pz

    cluster = param_cluster()
    repo = param_repo(tmp_path)
    proposal = pz.plan_parameterized_merge(cluster, repo)
    rmap = ratified_map_for(cluster, proposal_sha=proposal["proposal_sha256"],
                            decided_by="Keeper (owner)", ruling="rejected")
    scan = param_scan(tmp_path, cluster, ratified_map=rmap)
    rc = _merge(scan, repo)
    out = capsys.readouterr().out
    assert rc != 0, out
    assert "refused:" in out and "Traceback" not in out, out
    _untouched(repo)


# ── the gate underneath the CLI, tested directly ────────────────────────────

def test_check_ratification_refuses_every_missing_shape():
    from ambitgraph import parameterize as pz

    proposal = {"cluster_id": "dupX", "proposal_sha256": "a" * 64}
    for rmap, word in (
            (None, "ratif"),
            ({}, "ratif"),
            ({"parameterizations": {}}, "ratif"),
            ({"parameterizations": {"dupX": {"ruling": "ratified",
                                             "proposal_sha256": "b" * 64,
                                             "decided_by": "S"}}}, "stale"),
            ({"parameterizations": {"dupX": {"ruling": "ratified",
                                             "proposal_sha256": "a" * 64,
                                             "decided_by": "  "}}},
             "decided_by"),
            ({"parameterizations": {"dupX": {"ruling": "rejected",
                                             "proposal_sha256": "a" * 64,
                                             "decided_by": "S"}}}, "reject"),
            # a malformed `parameterizations`
            # block (a list, or a string, instead of an object keyed by
            # cluster id) must refuse in plain words, never crash with a raw
            # AttributeError/TypeError out of `main()` — refuse-by-default
            # holds even for a corrupted map on the READ side (ratify.py
            # guards the same shape at rulings-file INGEST)
            ({"parameterizations": [{"dupX": {"ruling": "ratified",
                                              "proposal_sha256": "a" * 64,
                                              "decided_by": "S"}}]}, "object"),
            ({"parameterizations": "dupX"}, "object"),
    ):
        got = pz.check_ratification(proposal, rmap)
        assert not got["ok"], (rmap, got)
        assert word in got["reason"].lower(), (rmap, got)
        assert "Traceback" not in got["reason"]


def test_check_ratification_passes_only_a_matching_signed_ruling():
    from ambitgraph import parameterize as pz

    proposal = {"cluster_id": "dupX", "proposal_sha256": "a" * 64}
    got = pz.check_ratification(proposal, {"parameterizations": {
        "dupX": {"ruling": "ratified", "proposal_sha256": "a" * 64,
                 "decided_by": "Keeper (owner), verbatim approval"}
    }})
    assert got["ok"], got
    assert got["decided_by"].startswith("Keeper (owner)")


def test_the_wall_has_no_demo_arm_at_all():
    """A mechanical guard against the class of change that would reopen the
    hole: `check_ratification` takes no demo/waiver argument, so no future
    caller can pass one. If a demo arm is ever added, this goes red and the
    author has to come argue with this file."""
    import inspect

    from ambitgraph import parameterize as pz

    params = inspect.signature(pz.check_ratification).parameters
    assert not any("demo" in p or "waive" in p or "force" in p
                   for p in params), sorted(params)


@pytest.mark.parametrize("flag", ["--demo", None])
def test_the_wall_holds_before_anything_is_executed(tmp_path, capsys, flag):
    """The refusal comes BEFORE the characterization step runs a line of the
    scanned repo's code — an unratified parameterized merge must not even
    reach the RCE surface. Proven by dropping --execute: if the wall fired
    first, the message is still the ratification refusal, never the
    --execute one."""
    repo = param_repo(tmp_path)
    scan = param_scan(tmp_path)
    args = ["merge", "--scan", str(scan), "--cluster", "dup003",
            "--repo", str(repo), "--parameterized"]
    if flag:
        args.append(flag)
    rc = main(args)
    out = capsys.readouterr().out
    assert rc != 0, out
    assert "ratif" in out.lower(), out
    _untouched(repo)
