"""The demo kit. `ambit demo` must spin the whole experience on the
bundled sample in one command, offline, and hand back a Cockpit to open.
The BAR is that a stranger runs it from one sentence; this file proves the
command itself produces the surface with no key and no network.
"""
import json
from pathlib import Path

from ambitgraph.cli import main
from ambitgraph import sample
from ambitgraph.shell_word import shell_word




def test_demo_builds_a_self_contained_cockpit_offline(tmp_path, capsys,
                                                      monkeypatch):
    work = tmp_path / "demo"
    rc = main(["demo", "--out", str(work)])
    out = capsys.readouterr().out
    assert rc == 0, out
    # a Cockpit page exists and the command points the user at it
    page = work / "scans" / "cockpit.html"
    assert page.exists()
    assert "open the Cockpit" in out
    assert "WALKTHROUGH.md" in out
    # The demo shows the gate's honest verdict and the serve command.
    # The verdict is pinned, not just its presence: the WALKTHROUGH's sales
    # script narrates CONTESTED-on-a-draft-map verbatim, so the demo MUST
    # print exactly that; a description that scores UNMAPPED, or a
    # fallback reason that contradicts the verdict, fails here.
    assert "gate verdict: CONTESTED (draft-unratified)" in out
    assert "a ratified unit covers it" not in out
    assert "ambit gate serve" in out
    # the registration commands live in QUICKSTART.md, section 6; the README
    # carries none, so the serve line points there; the scan folder is
    # written as one shell word, so the line holds whatever the temp
    # folder's path holds
    assert "(see QUICKSTART.md, section 6)" in out
    scan_out = shell_word((work / "scans" / "ledgerette").resolve())
    assert (f"ambit gate serve --scan {scan_out}   (see QUICKSTART.md, "
            f"section 6)") in out, out
    assert "project README" not in out
    # The closing lines must account for EVERY cluster the Cockpit draws.
    # Naming only dup001 ("the sample's planted duplicate") would leave the
    # second cluster the scanner finds on its own unexplained, and it would
    # read, to a first-time stranger, as a leftover or a bug.
    # Both are named, with their MEASURED similarity read back
    # from the run's own duplication artifact — never hand-typed, so the
    # line cannot drift from the numbers on the screen.
    assert "dup001" in out and "dup002" in out
    assert "similarity 1.0" in out
    assert "similarity 0.7143" in out         # dup002's own MEASURED figure,
    # not just its id — WALKTHROUGH.md quotes this number too, and both
    # figures are pinned here, not only dup001's.
    # self-contained: no network
    html = page.read_text(encoding="utf-8")
    for banned in ("http://", "https://", "src=", "@import"):
        assert banned not in html, banned
    # the cockpit itself is LABELLED demo — a viewer can't mistake it for a
    # real scan (never hide demo data)
    assert "SYNTHETIC DEMO DATA" in html
    assert "SYNTHETIC" in out
    # the scanning line says plainly what the demo needs: no key, no
    # network connection
    scanning = [ln for ln in out.splitlines() if ln.startswith("2/4  scanning")]
    assert len(scanning) == 1, out
    assert scanning[0].endswith("— no key, no network connection)"), scanning[0]
    assert "git" not in scanning[0]
    # the walkthrough is written beside the cockpit (present even for a
    # wheel-only install, where the repo doc is absent)
    assert (work / "WALKTHROUGH.md").exists()
    # the real pipeline actually ran: a draft map with the sample's units
    draft = work / "scans" / "ledgerette" / "map" / "draft_map.json"
    assert draft.exists()
    units = json.loads(draft.read_text(encoding="utf-8")).get("units", [])
    assert len(units) >= 5          # the sample's real files, extracted
    # THE PAYOFF: the demo's headline finding actually appears — the planted
    # duplicate surfaces as a real cross-site cluster at similarity 1.0,
    # exactly what WALKTHROUGH.md and the CLI output promise — guarding
    # against the demo shipping with that cluster empty.
    dup = json.loads((work / "scans" / "ledgerette" / "results"
                      / "duplication.json").read_text(encoding="utf-8"))
    real = [c for c in dup.get("clusters", [])
            if len({(m["file"], m["line"]) for m in c["members"]}) >= 2]
    assert real, "the demo produced NO real duplicate cluster"
    files = {m["file"] for c in real for m in c["members"]}
    assert "src/reports/weekly.py" in files
    assert "src/reports/monthly.py" in files
    assert any(round(c.get("mean_similarity", 0), 2) == 1.0 for c in real)

    # ACT TWO of the WALKTHROUGH's gate beat: "Ratify the map, and the same
    # question answers REUSE — here's the unit, call it, don't rewrite it."
    # Proven on the SAME demo scan with the real ingest. The rulings file
    # mirrors ambitAcceptAllPayload (report.py) INCLUDING the accept_all
    # stamp — the ingest branches on that stamp to pin the accepted work
    # list as a task, so the stamp is part of the button's real shape, not
    # decoration (an unstamped fixture would skip the task-pinning path
    # the real download takes).
    from ambitgraph.report import queue_units
    from ambitgraph.gate import load_gate_context, resolve_intent
    scan = work / "scans" / "ledgerette"
    bulk, queue = queue_units(units)
    rulings = {"bulk": {f"g{i}": "accept" for i in range(len(bulk))},
               "queue": {q["anchor"]: "keep" for q in queue},
               "accept_all": {"run": "ledgerette",
                              "filled": len(bulk) + len(queue),
                              "accepted": {"bulk_groups": len(bulk),
                                           "queue_items": len(queue)}}}
    rp = work / "rulings.json"
    rp.write_text(json.dumps(rulings), encoding="utf-8")
    assert main(["ratify", "--scan", str(scan),
                 "--rulings", str(rp)]) == 0
    # the stamp's real consequence happened: the accepted work list is
    # pinned as a task beside the runs
    assert (work / "scans" / "tasks.json").exists()
    ctx = load_gate_context(scan)
    assert ctx["map_source"] == "ratified"
    r = resolve_intent("build the weekly summary report", ctx)
    assert r["verdict"] == "reuse", r
    # "here's the unit": the ratified weekly build_summary leads the rows
    assert r["matches"][0]["anchor"] == "src/reports/weekly.py::build_summary"

    # and the gate's disclosure records reach the Cockpit's RUN PAYLOAD
    # end to end, with the honest total beside them — pinned at the
    # build_shell seam, because
    # RENDERING them is the shell's concern and is not tested here
    from ambitgraph import cli as cli_mod
    from ambitgraph.gate import record_disclosure
    record_disclosure(scan, "demo disclosure: a genuinely new widget",
                      reason="act-two payload pin")
    seen = {}
    real_build = cli_mod.build_shell

    def spy(runs, *a, **k):
        seen["runs"] = runs
        return real_build(runs, *a, **k)

    monkeypatch.setattr(cli_mod, "build_shell", spy)
    assert main(["cockpit", "--runs", str(work / "scans"),
                 "--out", str(page), "--demo"]) == 0
    run = seen["runs"][0]
    assert run["disclosures_total"] == 1
    assert run["disclosures"][0]["description"] == \
        "demo disclosure: a genuinely new widget"


def test_demo_help_says_offline_no_key_no_network_connection():
    from ambitgraph.cli import build_parser
    helps = {ch.dest: ch.help
             for a in build_parser()._subparsers._group_actions
             for ch in a._choices_actions}
    assert helps["demo"] == ("spin the WHOLE experience on the bundled sample "
                             "repo, offline: no key, no network connection")


def test_non_demo_cockpit_has_no_demo_banner(tmp_path):
    # the banner is opt-in — a real scan's cockpit must NOT carry it
    from ambitgraph.shell import build_shell
    plain = build_shell([], None, [], [], demo=False)
    assert "SYNTHETIC DEMO DATA" not in plain
    labelled = build_shell([], None, [], [], demo=True)
    assert "SYNTHETIC DEMO DATA" in labelled


def test_demo_repo_carries_the_planted_pair(tmp_path):
    from ambitgraph import demo
    r = demo.run_demo(tmp_path / "d", emit=lambda *a: None)
    repo = Path(r["repo"])
    w = (repo / "src" / "reports" / "weekly.py").read_text(encoding="utf-8")
    m = (repo / "src" / "reports" / "monthly.py").read_text(encoding="utf-8")
    assert w.rstrip().endswith(sample.PAIR_TAIL.rstrip())
    assert m.rstrip().endswith(sample.PAIR_TAIL.rstrip())
