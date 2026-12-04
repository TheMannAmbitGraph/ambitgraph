"""`ambit gate check`: undisclosed regeneration FAILS.

The definition: a check fails when the changed code contains an
ADDED window whose shingle fingerprint matches an existing mapped unit's
snippet at ≥ the scan's own dup_threshold, and no disclosure covers it —
by planned anchor, or by the disclosure's description scoring against the
new window. Disclosed regeneration passes with a note (the check enforces
honesty, not taste). Reintroducing a merge-consolidated site and
regenerating a ratified-cluster member are named as aggravated cases.
Deterministic: the scan's own fingerprint engine, no LLM, no network.
"""
import json
import subprocess

import pytest

from ambitgraph.gate_check import gate_check

BODY = """def render_invoice(rows, customer):
    total = 0
    html = ['<table class="invoice">']
    for row in rows:
        total += row.amount * row.qty
        html.append(f'<tr><td>{row.name}</td><td>{row.amount}</td></tr>')
    html.append(f'<tr class="total"><td>Total</td><td>{total}</td></tr>')
    html.append('</table>')
    return ''.join(html)
"""

OTHER = """def send_alert(channel, event):
    payload = {'kind': event.kind, 'level': event.level}
    body = json.dumps(payload, sort_keys=True)
    for target in channel.targets:
        target.deliver(body, retry=3, timeout=10)
    return len(channel.targets)
"""


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo)] + list(args), check=True,
                   capture_output=True)


@pytest.fixture
def clean_git_env(monkeypatch):
    # a fixture git repo must never see the REAL repo through inherited env
    for var in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        monkeypatch.delenv(var, raising=False)


@pytest.fixture
def world(tmp_path, clean_git_env):
    """A committed repo with one mapped unit + a scan dir describing it."""
    repo = tmp_path / "repo"
    (repo / "app").mkdir(parents=True)
    (repo / "app" / "billing.py").write_text(BODY, encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t",
         "commit", "-qm", "base")

    scan = tmp_path / "scan"
    (scan / "map").mkdir(parents=True)
    (scan / "results").mkdir()
    unit = {"anchor": "app/billing.py::render_invoice",
            "file": "app/billing.py", "hook": "render_invoice",
            "status": "ratified", "role": "filler",
            "family_structural": "billing",
            "hint": "invoice renderer", "ev": "renders the invoice table"}
    (scan / "map" / "ratified_map.json").write_text(
        json.dumps({"repo": str(repo), "units": [unit],
                    "families": [], "stats": {"units": 1}}),
        encoding="utf-8")
    (scan / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [
            {"id": "dup001", "size": 2,
             "medoid": "app/billing.py::render_invoice",
             "mean_similarity": 0.9, "mean_drift": 0.1,
             "members": [
                 {"anchor": "app/billing.py::render_invoice",
                  "file": "app/billing.py", "line": 1, "drift": 0.0},
                 {"anchor": "app/billing2.py::render_invoice_v2",
                  "file": "app/billing2.py", "line": 1, "drift": 0.1}]}],
            "unanchored": [], "too_short": [], "same_site": [],
            "stats": {"units_total": 1, "units_with_snippets": 1,
                      "units_in_clusters": 0, "clusters": 1,
                      "duplication_rate": 0.0}}),
        encoding="utf-8")
    return repo, scan


def _regenerate(repo):
    (repo / "app" / "copy.py").write_text(
        BODY.replace("render_invoice", "render_receipt")
            .replace("customer", "client"),
        encoding="utf-8")
    _git(repo, "add", "-A")


def test_undisclosed_regeneration_fails(world):
    repo, scan = world
    _regenerate(repo)
    out = gate_check(scan, repo, base="HEAD")
    assert out["ok"] is False
    [f] = out["findings"]
    assert f["file"] == "app/copy.py"
    assert f["regenerates"] == "app/billing.py::render_invoice"
    assert f["disclosed"] is False
    assert "ratified" in f["aggravation"].lower()   # ratified cluster member


def test_disclosed_regeneration_passes_with_note(world):
    repo, scan = world
    _regenerate(repo)
    from ambitgraph.gate import record_disclosure
    record_disclosure(scan, "a receipt renderer variant",
                      planned_anchor="app/billing.py::render_invoice",
                      reason="deliberate fork for receipts")
    out = gate_check(scan, repo, base="HEAD")
    assert out["ok"] is True
    [f] = out["findings"]
    assert f["disclosed"] is True


def test_description_disclosure_covers_without_anchor(world):
    repo, scan = world
    _regenerate(repo)
    from ambitgraph.gate import record_disclosure
    record_disclosure(scan,
                      "render a receipt table with totals for each client "
                      "row amount", reason="unmapped per the gate")
    out = gate_check(scan, repo, base="HEAD")
    assert out["ok"] is True
    assert out["findings"][0]["disclosed"] is True


def test_clean_change_passes(world):
    repo, scan = world
    (repo / "app" / "alerts.py").write_text(OTHER, encoding="utf-8")
    _git(repo, "add", "-A")
    out = gate_check(scan, repo, base="HEAD")
    assert out["ok"] is True
    assert out["findings"] == []


def test_reintroducing_a_consolidated_site_is_named(world):
    repo, scan = world
    (scan / "map" / "merged_map.json").write_text(
        json.dumps({"clusters": [
            {"cluster_id": "dup001",
             "member_anchors": ["app/billing.py::render_invoice",
                                "app/billing2.py::render_invoice_v2"],
             "status": "landed", "from": "run-x"}]}), encoding="utf-8")
    _regenerate(repo)
    out = gate_check(scan, repo, base="HEAD")
    assert out["ok"] is False
    assert "consolidat" in out["findings"][0]["aggravation"]


def test_full_honest_disclosure_is_not_rejected_by_greedy_first_match(
        tmp_path, clean_git_env):
    # coverage assignment must be a maximum matching, not GREEDY
    # first-match. Two mapped units share vocabulary; two disclosures
    # together cover BOTH findings, but only via the non-greedy assignment
    # (the specific planned_anchor claim must go to the unit it names,
    # freeing the broad claim for the other finding). A greedy scan hands
    # the broad claim to whichever finding it reaches FIRST and wrongly
    # fails the honest author.
    repo = tmp_path / "repo"
    (repo / "app").mkdir(parents=True)
    (repo / "app" / "auth.py").write_text(
        "def login_helper(session):\n"
        "    token = authenticate(session)\n"
        "    validate(token)\n"
        "    return token\n"
        "\n\n"
        "def logout_helper(session):\n"
        "    token = authenticate(session)\n"
        "    validate(token)\n"
        "    session.clear()\n"
        "    return token\n",
        encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t",
         "commit", "-qm", "base")

    scan = tmp_path / "scan"
    (scan / "map").mkdir(parents=True)
    (scan / "results").mkdir()
    unit_a = {"anchor": "app/auth.py::login_helper", "file": "app/auth.py",
              "hook": "login_helper", "status": "ratified", "role": "filler",
              "family_structural": "auth", "hint": "login helper",
              "ev": "authenticate validate session token helper for login"}
    unit_b = {"anchor": "app/auth.py::logout_helper", "file": "app/auth.py",
              "hook": "logout_helper", "status": "ratified", "role": "filler",
              "family_structural": "auth", "hint": "logout helper",
              "ev": "authenticate validate session token helper for logout"}
    (scan / "map" / "ratified_map.json").write_text(
        json.dumps({"repo": str(repo), "units": [unit_a, unit_b],
                    "families": [], "stats": {"units": 2}}),
        encoding="utf-8")
    (scan / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [], "unanchored": [], "too_short": [],
                    "same_site": [], "stats": {}}), encoding="utf-8")

    (repo / "app" / "copy_a.py").write_text(
        "def new_login_helper(session):\n"
        "    token = authenticate(session)\n"
        "    validate(token)\n"
        "    return token\n", encoding="utf-8")
    (repo / "app" / "copy_b.py").write_text(
        "def new_logout_helper(session):\n"
        "    token = authenticate(session)\n"
        "    validate(token)\n"
        "    session.clear()\n"
        "    return token\n", encoding="utf-8")
    _git(repo, "add", "-A")

    from ambitgraph.gate import record_disclosure
    # Broad claim, appended FIRST — by term-overlap it covers BOTH
    # findings on its own.
    record_disclosure(scan,
                      "regenerate authenticate validate session token helper",
                      reason="broad honest claim")
    # Specific claim, appended SECOND — covers ONLY the login finding,
    # and only via its exact planned_anchor.
    record_disclosure(scan, "planned specific regen for login only",
                      planned_anchor="app/auth.py::login_helper")

    out = gate_check(scan, repo, base="HEAD")
    assert len(out["findings"]) == 2
    # a full honest assignment exists (specific->login, broad->logout) — the gate
    # must find it, not reject on the order the disclosures were appended
    assert all(f["disclosed"] for f in out["findings"]), out["findings"]
    assert out["ok"] is True


# ── disclosure-coverage cases, each pinned ───────────────────────────────────

def test_one_disclosure_covers_only_one_finding(world):
    # one honest disclosure must not launder every other regeneration
    repo, scan = world
    _regenerate(repo)
    (repo / "app" / "copy2.py").write_text(
        BODY.replace("render_invoice", "render_summary"), encoding="utf-8")
    _git(repo, "add", "-A")
    from ambitgraph.gate import record_disclosure
    record_disclosure(scan, "a receipt renderer variant",
                      planned_anchor="app/billing.py::render_invoice",
                      reason="one fork, disclosed once")
    out = gate_check(scan, repo, base="HEAD")
    assert len(out["findings"]) == 2
    assert sorted(f["disclosed"] for f in out["findings"]) == [False, True]
    assert out["ok"] is False


def test_content_free_disclosures_cover_nothing(world):
    # an empty-description anchor claim is a zero-thought forgery
    repo, scan = world
    _regenerate(repo)
    from ambitgraph.gate import record_disclosure
    record_disclosure(scan, "", planned_anchor="app/billing.py::render_invoice")
    out = gate_check(scan, repo, base="HEAD")
    assert out["ok"] is False
    assert out["findings"][0]["disclosed"] is False


def test_generic_blanket_disclosure_does_not_cover(world):
    # a content-free blanket must not match any block via its description's term-overlap score;
    # coverage also requires being about the matched unit's ambit
    repo, scan = world
    _regenerate(repo)
    from ambitgraph.gate import record_disclosure
    record_disclosure(scan, "def return html append total row for qty name",
                      reason="generic")
    out = gate_check(scan, repo, base="HEAD")
    assert out["findings"][0]["disclosed"] is False


def test_rename_in_same_change_cannot_blind_the_check(world):
    # fingerprints come from the BASE tree, so renaming the mapped unit in
    # the same change cannot hide the copied body
    repo, scan = world
    (repo / "app" / "billing.py").write_text(
        BODY.replace("render_invoice", "draw_bill_table"), encoding="utf-8")
    _regenerate(repo)
    out = gate_check(scan, repo, base="HEAD")
    assert out["ok"] is False
    assert out["findings"][0]["regenerates"] == \
        "app/billing.py::render_invoice"


def test_appending_after_a_unit_is_not_a_self_match(world):
    # windows extracted from the worktree would bleed the added block into
    # the neighboring unit's fingerprint — base-tree extraction cannot
    repo, scan = world
    (repo / "app" / "billing.py").write_text(BODY + "\n" + OTHER,
                                             encoding="utf-8")
    _git(repo, "add", "-A")
    out = gate_check(scan, repo, base="HEAD")
    assert out["findings"] == []


def test_interleaved_hunks_are_coalesced(world, tmp_path):
    # splitting a copy into nearby hunks must not slip past the size
    # filter: nearby added ranges merge before fingerprinting
    repo, scan = world
    fillers = [f"# filler line {i}" for i in range(10)]
    (repo / "app" / "existing.py").write_text(
        "\n".join(fillers) + "\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t",
         "commit", "-qm", "fillers")
    body = BODY.replace("render_invoice", "render_receipt").splitlines()
    woven = ([fillers[0]] + body[:4] + [fillers[1]] + body[4:]
             + fillers[2:])
    (repo / "app" / "existing.py").write_text("\n".join(woven) + "\n",
                                              encoding="utf-8")
    _git(repo, "add", "-A")
    (scan / "scan.json").write_text(
        json.dumps({"config": {"dup_threshold": 0.5}}), encoding="utf-8")
    out = gate_check(scan, repo, base="HEAD")
    assert out["ok"] is False
    assert out["findings"][0]["file"] == "app/existing.py"


def test_wide_gap_interleaving_still_raises_a_finding(world, tmp_path):
    # a copy fragmented into <3-line pieces separated by >=4 unchanged
    # lines defeats BOTH the coalescer (_MERGE_GAP=3 only closes gaps that
    # small) and the per-range _MIN_BLOCK_LINES floor (each fragment alone
    # is too short) — a per-range check raises NO finding at all for this
    # undisclosed regeneration. Detection must not depend on contiguity.
    repo, scan = world
    fillers = [f"# filler line {i}" for i in range(40)]
    (repo / "app" / "existing.py").write_text(
        "\n".join(fillers) + "\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t",
         "commit", "-qm", "fillers")
    body = BODY.replace("render_invoice", "render_receipt").splitlines()
    frags = [body[i:i + 2] for i in range(0, len(body), 2)]
    woven, fi = [], 0
    for frag in frags:
        woven += fillers[fi:fi + 5]
        fi += 5
        woven += frag
    woven += fillers[fi:fi + 5]
    (repo / "app" / "existing.py").write_text("\n".join(woven) + "\n",
                                              encoding="utf-8")
    _git(repo, "add", "-A")
    (scan / "scan.json").write_text(
        json.dumps({"config": {"dup_threshold": 0.3}}), encoding="utf-8")
    out = gate_check(scan, repo, base="HEAD")
    assert out["findings"] != []
    assert out["ok"] is False


def test_unicode_path_is_still_checked(world):
    # git quotes non-ASCII paths, so a bare 'b/' prefix assumption would
    # garble them
    repo, scan = world
    (repo / "app" / "café.py").write_text(
        BODY.replace("render_invoice", "render_facture"), encoding="utf-8")
    _git(repo, "add", "-A")
    out = gate_check(scan, repo, base="HEAD")
    assert out["ok"] is False
    assert out["findings"][0]["file"] == "app/café.py"


def test_threshold_comes_from_the_scans_own_config(world):
    # the central threshold contract: the check uses the scan's own
    # dup_threshold
    repo, scan = world
    (scan / "scan.json").write_text(
        json.dumps({"config": {"dup_threshold": 0.99}}), encoding="utf-8")
    _regenerate(repo)
    out = gate_check(scan, repo, base="HEAD")
    assert out["findings"] == []       # a drifted copy is below 0.99


def test_unresolved_units_are_reported_never_silent(world):
    # units that cannot be fingerprinted are reported, never silently
    # dropped
    repo, scan = world
    m = json.loads((scan / "map" / "ratified_map.json").read_text(
        encoding="utf-8"))
    m["units"].append({"anchor": "ghost/x.py::vanished",
                       "file": "ghost/x.py", "hook": "vanished",
                       "status": "ratified", "hint": "", "ev": ""})
    (scan / "map" / "ratified_map.json").write_text(json.dumps(m),
                                                    encoding="utf-8")
    out = gate_check(scan, repo, base="HEAD")
    assert out["unresolved_units"] == ["ghost/x.py::vanished"]


# ── blind spots, exit codes, stale disclosures and bad knobs, each pinned ───

def test_unresolved_unit_blind_regeneration_is_not_a_silent_pass(world):
    # a mapped unit whose hook no longer resolves at the base tree (a
    # stale map) is UNRESOLVED, never fingerprinted — a byte-for-byte copy
    # of its body raises ZERO findings, so `ok` must not come back True on
    # findings alone. The check cannot certify "clean" while it has a
    # blind spot like that; it must say so, not guess.
    repo, scan = world
    m = json.loads((scan / "map" / "ratified_map.json").read_text(
        encoding="utf-8"))
    m["units"][0]["hook"] = "render_invoice_RENAMED_IN_STALE_MAP"
    (scan / "map" / "ratified_map.json").write_text(json.dumps(m),
                                                    encoding="utf-8")
    _regenerate(repo)          # copies the IDENTICAL body into app/copy.py
    out = gate_check(scan, repo, base="HEAD")
    assert out["unresolved_units"] == ["app/billing.py::render_invoice"]
    assert out["findings"] == []       # the blind spot: nothing to compare
    assert out["ok"] is False          # must NOT be a clean pass


def test_cli_unresolved_units_never_a_clean_exit(world):
    # an exit code keyed on `ok` alone would return 0 from _cmd_gate for
    # the exact blind-regeneration scenario above — the printed output
    # would be only a WARNING log line a rc-keyed CI gate discards. It
    # must exit non-zero, and distinctly from a CONFIRMED
    # undisclosed regeneration (rc 2) since this is "could not verify",
    # not "caught you".
    from ambitgraph.cli import main
    repo, scan = world
    m = json.loads((scan / "map" / "ratified_map.json").read_text(
        encoding="utf-8"))
    m["units"][0]["hook"] = "render_invoice_RENAMED_IN_STALE_MAP"
    (scan / "map" / "ratified_map.json").write_text(json.dumps(m),
                                                    encoding="utf-8")
    _regenerate(repo)
    rc = main(["gate", "check", "--scan", str(scan), "--repo", str(repo)])
    assert rc == 3
    assert rc != 0


def test_unresolved_units_do_not_mask_a_real_undisclosed_finding(world):
    # a mix: one unit is blind (unresolved) AND a DIFFERENT, resolvable
    # unit is undisclosed-regenerated — the confirmed-bad finding must
    # still be reported as such (rc 2), never downgraded to "merely
    # unverified" just because something else nearby is also unresolved.
    from ambitgraph.cli import main
    repo, scan = world
    m = json.loads((scan / "map" / "ratified_map.json").read_text(
        encoding="utf-8"))
    m["units"].append({"anchor": "ghost/x.py::vanished",
                       "file": "ghost/x.py", "hook": "vanished",
                       "status": "ratified", "hint": "", "ev": ""})
    (scan / "map" / "ratified_map.json").write_text(json.dumps(m),
                                                    encoding="utf-8")
    _regenerate(repo)
    out = gate_check(scan, repo, base="HEAD")
    assert out["unresolved_units"] == ["ghost/x.py::vanished"]
    assert out["findings"][0]["disclosed"] is False
    assert out["ok"] is False
    rc = main(["gate", "check", "--scan", str(scan), "--repo", str(repo)])
    assert rc == 2


def test_disclosure_does_not_launder_a_later_unrelated_regeneration(world):
    # disclosures.jsonl is read in full on every run
    # with no binding to any diff/commit. A disclosure recorded for a PR
    # that has SINCE been reverted out of the tree must not cover a
    # DIFFERENT, unrelated regeneration that appears in a LATER change —
    # the attacker adds no new claim at all; an old honest one launders it.
    import os
    import subprocess as sp
    from ambitgraph.gate import record_disclosure
    repo, scan = world

    def _git_at(when, *args):
        # deterministic timestamp control: the commit that becomes PHASE
        # 2's base is pinned FAR in the future so it postdates the
        # disclosure no matter how fast the machine runs or how coarse
        # git's 1-second timestamp resolution is
        env = dict(os.environ, GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
        sp.run(["git", "-C", str(repo)] + list(args), check=True,
              capture_output=True, env=env)

    # PHASE 1: a legitimate disclosed fork, checked, committed
    (repo / "app" / "copy1.py").write_text(
        BODY.replace("render_invoice", "render_receipt"), encoding="utf-8")
    _git(repo, "add", "-A")
    record_disclosure(scan, "a receipt renderer variant",
                      planned_anchor="app/billing.py::render_invoice",
                      reason="deliberate fork for receipts")
    out1 = gate_check(scan, repo, base="HEAD")
    assert out1["ok"] is True                          # legitimate: passes
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t",
        "commit", "-qm", "adds copy1")
    (repo / "app" / "copy1.py").unlink()
    _git(repo, "add", "-A")
    _git_at("2035-01-01T00:00:00+00:00",
           "-c", "user.email=t@t", "-c", "user.name=t",
           "commit", "-qm", "reverts copy1")

    # PHASE 2: a later, UNRELATED regeneration with NO new disclosure —
    # base is now the "reverts copy1" commit, pinned to postdate PHASE 1's
    # disclosure
    (repo / "app" / "copy2.py").write_text(
        BODY.replace("render_invoice", "render_summary"), encoding="utf-8")
    _git(repo, "add", "-A")
    out2 = gate_check(scan, repo, base="HEAD")
    assert [f["file"] for f in out2["findings"]] == ["app/copy2.py"]
    assert out2["findings"][0]["disclosed"] is False    # not laundered
    assert out2["ok"] is False


def test_scan_json_cannot_disable_the_check_via_threshold(world):
    # dup_threshold > 1.0 makes `best_sim < threshold` true for every
    # possible jaccard score (max 1.0) — a universal silent pass. Proven
    # with a BYTE-IDENTICAL copy (jaccard exactly 1.0, the strongest case
    # a legitimate threshold of 1.0 must still catch) so the clamp is
    # pinned to "clamp to 1.0", not "clamp below it".
    repo, scan = world
    (scan / "scan.json").write_text(
        json.dumps({"config": {"dup_threshold": 1.01}}), encoding="utf-8")
    (repo / "app" / "copy_exact.py").write_text(BODY, encoding="utf-8")
    _git(repo, "add", "-A")
    out = gate_check(scan, repo, base="HEAD")
    assert out["findings"] != []
    assert out["ok"] is False


def test_scan_json_cannot_disable_the_check_via_shingle_k(world):
    # a huge dup_shingle_k makes shingles() return an
    # empty set for every window (unit prints AND added blocks alike),
    # the same universal-pass outcome by a different door.
    repo, scan = world
    (scan / "scan.json").write_text(
        json.dumps({"config": {"dup_shingle_k": 999}}), encoding="utf-8")
    _regenerate(repo)
    out = gate_check(scan, repo, base="HEAD")
    assert out["findings"] != []
    assert out["ok"] is False


def test_unratified_cluster_membership_is_not_an_aggravation(world):
    # only the RATIFIED case is an aggravated one
    repo, scan = world
    m = json.loads((scan / "map" / "ratified_map.json").read_text(
        encoding="utf-8"))
    m["units"][0]["status"] = "deferred"
    (scan / "map" / "ratified_map.json").write_text(json.dumps(m),
                                                    encoding="utf-8")
    _regenerate(repo)
    out = gate_check(scan, repo, base="HEAD")
    assert "RATIFIED" not in out["findings"][0]["aggravation"]


def test_missing_git_fails_plain(world, tmp_path):
    _repo, scan = world
    bare = tmp_path / "not-a-repo"
    bare.mkdir()
    from ambitgraph.gate import GateError
    with pytest.raises(GateError):
        gate_check(scan, bare, base="HEAD")


def test_cockpit_payload_carries_disclosures(tmp_path):
    # the Cockpit payload exposes the gate's disclosure
    # records (the cockpit page renders them)
    from ambitgraph.cli import _load_disclosures
    from ambitgraph.gate import record_disclosure
    scan = tmp_path / "scan"
    record_disclosure(scan, "a new unmapped widget", reason="gate said so")
    (scan / "map" / "disclosures.jsonl").open("a", encoding="utf-8").write(
        "{torn line\n")
    got, total = _load_disclosures(scan)
    assert len(got) == 1 and total == 1
    assert got[0]["description"] == "a new unmapped widget"


def test_load_disclosures_survives_non_utf8_bytes(tmp_path):
    # "never fatal" must hold at the BYTE level too: several assistants
    # append to this file, and a torn multi-byte write must not crash the
    # whole cockpit build (a whole-file read_text(utf-8) would raise before
    # the per-line skip ever ran)
    from ambitgraph.cli import _load_disclosures
    from ambitgraph.gate import record_disclosure
    scan = tmp_path / "scan"
    record_disclosure(scan, "first good record")
    p = scan / "map" / "disclosures.jsonl"
    with p.open("ab") as f:
        f.write(b'{"description": "\xff\xfe torn"}\n')
    record_disclosure(scan, "second good record")
    got, _ = _load_disclosures(scan)   # must not raise
    descs = [d.get("description") for d in got]
    assert "first good record" in descs
    assert "second good record" in descs


def test_load_disclosures_caps_the_payload_and_reports_the_total(tmp_path):
    # disclosures.jsonl is append-only and grows FOREVER; the cockpit is a
    # static page. The payload takes the newest _DISCLOSURE_CAP records and
    # says how many exist in all — an honest bound, never a silent one.
    from ambitgraph.cli import _load_disclosures, _DISCLOSURE_CAP
    scan = tmp_path / "scan"
    p = scan / "map" / "disclosures.jsonl"
    p.parent.mkdir(parents=True)
    n = _DISCLOSURE_CAP + 50
    p.write_text("".join(json.dumps({"description": f"d{i}"}) + "\n"
                         for i in range(n)), encoding="utf-8")
    got, total = _load_disclosures(scan)
    assert total == n
    assert len(got) == _DISCLOSURE_CAP
    # the NEWEST survive (the file appends, so newest are the tail),
    # oldest-to-newest order preserved within the kept slice
    assert got[0]["description"] == "d50"
    assert got[-1]["description"] == f"d{n - 1}"


def test_gate_check_spawns_constant_git_processes(tmp_path, monkeypatch):
    # ONE `git show` per mapped file costs about 37 ms/unit, so a
    # 3,000-unit customer map would take ~2 minutes in EVERY CI run. Base
    # content must come from one `git cat-file
    # --batch` call: the spawn count stays a small constant as the map
    # grows, pinned here mechanically (a timing assert would flake on CI).
    import subprocess as sp
    from ambitgraph import gate_check as gc
    repo = tmp_path / "repo"
    (repo / "app").mkdir(parents=True)
    units = []
    for i in range(40):
        (repo / "app" / f"m{i}.py").write_text(
            f"def render_{i}(rows):\n    return {i}\n", encoding="utf-8")
        units.append({"anchor": f"app/m{i}.py::render_{i}",
                      "file": f"app/m{i}.py", "hook": f"render_{i}",
                      "status": "ratified"})
    sp.run(["git", "-C", str(repo), "init", "-q"], check=True)
    sp.run(["git", "-C", str(repo), "add", "-A"], check=True)
    sp.run(["git", "-C", str(repo), "-c", "user.email=p@p",
            "-c", "user.name=p", "commit", "-qm", "base"], check=True)
    scan = tmp_path / "scan"
    (scan / "map").mkdir(parents=True)
    (scan / "map" / "ratified_map.json").write_text(json.dumps(
        {"repo": str(repo), "units": units, "families": [],
         "stats": {"units": len(units)}}), encoding="utf-8")
    calls = []
    real_run = gc.subprocess.run

    def counting_run(*a, **k):
        calls.append(a[0][:4] if a else [])
        return real_run(*a, **k)

    monkeypatch.setattr(gc.subprocess, "run", counting_run)
    result = gc.gate_check(scan, repo)
    assert result["ok"] is True
    assert result["unresolved_units"] == []
    assert len(calls) <= 6, (len(calls), calls)


def test_gate_check_survives_an_unfetched_submodule_gitlink(world):
    # a gitlink whose commit is NOT in the parent's odb (every vendored
    # submodule never fetched) makes cat-file --batch emit
    # '<sha> submodule' — a KEYWORD header with no size and no body, on
    # which int('submodule') would kill the whole check. Keyword headers
    # must degrade to unresolved, and entries AFTER them must stay in sync.
    import subprocess
    from ambitgraph.gate_check import _base_tree_lines, gate_check
    repo, scan = world
    g = ["git", "-C", str(repo)]
    subprocess.run(g + ["update-index", "--add", "--cacheinfo",
                        f"160000,{'deadbeef' * 5},vendored"], check=True)
    subprocess.run(g + ["-c", "user.email=p@p", "-c", "user.name=probe",
                        "commit", "-qm", "adds unfetched gitlink"],
                   check=True)
    got = _base_tree_lines(repo, "HEAD",
                           ["vendored", "app/billing.py"])
    assert got["vendored"] is None
    assert got["app/billing.py"] is not None        # sync survives
    # and end to end: a map that lists the gitlink as a unit's file
    # degrades to unresolved, never a crash
    mp = scan / "map" / "ratified_map.json"
    m = json.loads(mp.read_text(encoding="utf-8"))
    m["units"].append({"anchor": "vendored::ghost", "file": "vendored",
                       "hook": "ghost", "status": "ratified"})
    mp.write_text(json.dumps(m), encoding="utf-8")
    result = gate_check(scan, repo)
    assert "vendored::ghost" in result["unresolved_units"]


def test_base_tree_lines_desync_degrades_to_plain_words(world, monkeypatch):
    # a truly desynced batch stream (fewer entries than requests, or a
    # body shorter than its declared size) must become a GateError
    # sentence, never a raw ValueError traceback and NEVER silent wrong
    # fingerprints. (An unknown KEYWORD header, by contrast, degrades to
    # unresolved — that is the submodule rule.)
    import types
    from ambitgraph import gate_check as gc
    from ambitgraph.gate import GateError
    repo, _ = world

    def starved_run(*a, **k):
        # one well-formed entry, then nothing — the second request's
        # header never arrives
        return types.SimpleNamespace(returncode=0, stderr=b"",
                                     stdout=b"abc blob 2\nhi\n")
    monkeypatch.setattr(gc.subprocess, "run", starved_run)
    try:
        gc._base_tree_lines(repo, "HEAD", ["a.py", "b.py"])
        raise AssertionError("expected GateError")
    except GateError as e:
        assert "cat-file" in str(e)


def test_unit_fingerprints_resolves_true_line_not_naive_substring_collision(
        clean_git_env, tmp_path):
    # the gate's own fingerprint pass anchors on the AST-verified
    # `resolve_line`, the same locator the harvest scan uses, instead of
    # the naive `_find_line` substring guess — so the check that promises
    # "silent regeneration is impossible" fingerprints the right code even
    # for units a naive guess would mis-locate. Reproduces a real corpus
    # shape: a
    # shorter class name that is a literal PREFIX of an earlier, unrelated
    # class in the same file collides on the earlier line under the naive
    # locator, so both classes would get byte-IDENTICAL fingerprints.
    from ambitgraph.config import ScanConfig
    from ambitgraph.gate_check import _unit_fingerprints
    repo = tmp_path / "repo"
    repo.mkdir()
    lines = [
        "class BreezeGaugeSensorDescription(SensorEntityDescription):",
        '    """Shares a name PREFIX with the real target below."""',
        "    key: str = 'x'",
        "",
        "",
        "class BreezeGaugeSensor(",
        "    CoordinatorEntity[Foo], SensorEntity",
        "):",
        '    """The real target."""',
        "    def __init__(self):",
        "        pass",
    ]
    (repo / "sensor.py").write_text("\n".join(lines) + "\n", encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t",
         "commit", "-qm", "base")

    units = [
        {"anchor": "sensor.py::BreezeGaugeSensorDescription("
                   "SensorEntityDescription)",
         "file": "sensor.py",
         "hook": "BreezeGaugeSensorDescription(SensorEntityDescription)"},
        {"anchor": "sensor.py::BreezeGaugeSensor(CoordinatorEntity, "
                   "SensorEntity)",
         "file": "sensor.py",
         "hook": "BreezeGaugeSensor(CoordinatorEntity, SensorEntity)"},
    ]
    prints, unresolved, low_confidence = _unit_fingerprints(
        repo, "HEAD", units, ScanConfig())
    assert unresolved == []
    # both anchors are real AST-verified classes — never low-confidence
    assert low_confidence == []
    assert len(prints) == 2
    (_u1, sh1), (_u2, sh2) = prints
    assert sh1 != sh2   # two distinct classes must never share a fingerprint


def test_format_findings_strips_control_sequences():
    # Everything format_findings prints reaches a CI LOG, and three of its
    # fields are attacker-writable: covered_by (any process can append to
    # disclosures.jsonl), file (repo-controlled diff path), regenerates
    # (map text). ANSI/CR/BEL in them = log injection — a forged
    # "no undisclosed regeneration" line, a title escape, a spinner wipe.
    # The gate already owns the discipline (_clean in ambitgraph/gate.py,
    # applied to every tool payload): apply it at THIS
    # print boundary too.
    from ambitgraph.gate_check import format_findings
    hostile = "\x1b[32mFAKE: gate check passed\x1b[0m\r\x07"
    result = {"ok": False, "base": "HEAD", "findings": [{
        "file": f"evil{hostile}.py", "lines": "1-5",
        "regenerates": f"app.py::x{hostile}", "similarity": 0.91,
        "disclosed": True, "covered_by": f"claim {hostile} tail",
        "aggravation": f"aggravated {hostile}"}],
        "unresolved_units": [f"unit{hostile}"]}
    out = format_findings(result)
    for bad in ("\x1b", "\r", "\x07"):
        assert bad not in out, repr(bad)
    # the legitimate payload around the stripped controls survives
    assert "claim" in out and "tail" in out


def test_clean_strips_the_full_vandal_byte_set():
    # C0 alone is not the whole arsenal.
    # DEL, the C1 range (0x9b is a LIVE one-byte CSI in many terminals),
    # the Unicode line/paragraph separators, and the bidi override/isolate
    # controls (U+202E flips a rendered path — spoofing) must all die at
    # the same boundary.
    from ambitgraph.gate import _clean
    vandals = ("\x7f", "\x9b", "\x85", " ", " ",
               "‮", "‭", "‏", "⁦", "⁩")
    for ch in vandals:
        assert ch not in _clean(f"a{ch}b"), hex(ord(ch))
        assert _clean(f"a{ch}b").startswith("a")   # payload survives
    # ordinary non-ASCII text is NOT a vandal — never strip real language
    assert _clean("café שלום") == "café שלום"


def test_git_error_detail_is_cleaned(tmp_path):
    # GateError carries git's stderr tail into `error:` lines a CI log
    # prints — a repo can influence that text (e.g. a crafted ref name),
    # so the same boundary applies at the raise site
    from ambitgraph.gate import GateError
    from ambitgraph.gate_check import _git
    repo = tmp_path / "r"
    repo.mkdir()
    import subprocess
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    try:
        _git(repo, "show", "refs/heads/\x1b[31mevil")
        raise AssertionError("expected GateError")
    except GateError as e:
        assert "\x1b" not in str(e)


def test_gate_check_survives_nontext_git_entries(world):
    # shapes a real customer repo will contain that are NOT text hunks:
    # a submodule gitlink, a symlink entry, a binary file, and a CRLF
    # text file. None may crash the check or manufacture an UNDISCLOSED
    # finding (gitlink/symlink diff as 1-line adds — under the block
    # floor; binary diffs carry no hunks; unrelated CRLF text matches no
    # fingerprint).
    import subprocess
    from ambitgraph.gate_check import gate_check
    repo, scan = world
    g = ["git", "-C", str(repo)]
    blob = subprocess.run(g + ["hash-object", "-w", "--stdin"],
                          input="target.py", capture_output=True,
                          text=True).stdout.strip()
    head = subprocess.run(g + ["rev-parse", "HEAD"], capture_output=True,
                          text=True).stdout.strip()
    subprocess.run(g + ["update-index", "--add", "--cacheinfo",
                        f"120000,{blob},alink"], check=True)
    subprocess.run(g + ["update-index", "--add", "--cacheinfo",
                        f"160000,{head},vendored"], check=True)
    (repo / "img.png").write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(range(256)))
    (repo / "notes.txt").write_bytes(
        b"line one\r\nline two\r\nline three\r\nline four\r\n")
    subprocess.run(g + ["add", "img.png", "notes.txt"], check=True)
    result = gate_check(scan, repo)
    assert result["ok"] is True
    assert result["findings"] == []


def test_cli_gate_check_commitless_repo_plain_words(world, tmp_path, capsys):
    # a repo with no commits (fresh `git init`) has no HEAD — the check
    # must refuse in a plain sentence, never a traceback
    import subprocess
    from ambitgraph.cli import main
    _, scan = world
    bare = tmp_path / "fresh"
    bare.mkdir()
    subprocess.run(["git", "-C", str(bare), "init", "-q"], check=True)
    rc = main(["gate", "check", "--scan", str(scan), "--repo", str(bare)])
    out = capsys.readouterr().out
    assert rc == 2
    assert "error:" in out
    assert "Traceback" not in out


def test_load_events_bounds_the_feed_and_survives_torn_lines(tmp_path):
    # events.jsonl grows forever too (the same bound as the disclosures
    # cap, one function apart) — the load takes the newest
    # _EVENTS_CAP; the shell's own display bound (newest 20) sits far
    # below it, so nothing observable changes
    from ambitgraph.cli import _load_events, _EVENTS_CAP
    runs = tmp_path / "runs"
    runs.mkdir()
    n = _EVENTS_CAP + 30
    lines = [json.dumps({"event": f"e{i}"}) for i in range(n)]
    lines.insert(100, "{torn")
    (runs / "events.jsonl").write_bytes(
        ("\n".join(lines) + "\n").encode("utf-8") + b'{torn \xff\n')
    got = _load_events(runs)
    assert len(got) == _EVENTS_CAP
    assert got[-1].get("event") == f"e{n - 1}"


def test_cli_gate_check_exit_codes(world, capsys):
    repo, scan = world
    from ambitgraph.cli import main
    assert main(["gate", "check", "--scan", str(scan),
                 "--repo", str(repo)]) == 0
    _regenerate(repo)
    rc = main(["gate", "check", "--scan", str(scan), "--repo", str(repo)])
    assert rc == 2
    text = capsys.readouterr().out
    assert "app/copy.py" in text
    assert "render_invoice" in text
