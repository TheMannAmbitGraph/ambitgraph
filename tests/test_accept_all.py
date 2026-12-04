"""Accept All is an
ACTION, not just state. The engine-side mechanics under test:

- the page carries `ambitAcceptAll(run)` — composes a rulings file where every
  OPEN (unselected) item is filled with the accepting value; the human's
  explicit on-screen picks are NEVER overridden (their newest word wins), and
  the payload is stamped `accept_all` so the ingest knows to act;
- `ambit ratify` on an accept-all rulings file builds the ratified map exactly
  as before AND pins a task into the tasks manifest (tasks.json next to the
  runs) carrying the accepted findings now cleared for safe-merge;
- `ambit tasks` is the Cockpit→IDE direction of the events channel: the IDE
  chat reads the manifest on request; --done closes a task;
- the manifest is a plain file a session hook may read to remind the IDE
  chat of its open tasks; such a hook is fail-soft: it must NEVER break
  the developer's session.

The Cockpit still changes nothing by itself — the fear pillars hold: the
artifact is a download, the ingest is a human-run command, and the task is
an instruction to a human/IDE chat, never an execution.
"""
import json
import re
import sys

import pytest

import jsexec
from ambitgraph.cli import main
from ambitgraph.report import RATIFY_JS, queue_units
from ambitgraph.shell import build_shell
from ambitgraph.shell_word import shell_word

from test_shell import run_fixture
from _shell_quoting import quoted_spaced_path  # tests/_shell_quoting.py



def u(anchor, role="filler", conf="high", fam="tiles", **kw):
    return {"anchor": anchor, "file": anchor.split("::")[0],
            "hook": anchor.split("::")[-1], "granularity": "component",
            "role": role, "parent": "", "confidence": conf,
            "family_structural": fam,
            "hint": kw.pop("hint", "h"), "evidence": kw.pop("evidence", "e"),
            **kw}


UNITS = [
    u("a/x.py::one"), u("a/x.py::two"), u("b/y.py::three"),
    u("c/z.py::q1", role="unclear"),                       # queue item
]

DUP = {"clusters": [
    # a real two-site duplicate cluster -> the accepted finding
    {"id": "dupGO", "size": 2, "medoid": "a/x.py::one",
     "mean_similarity": 0.95, "mean_drift": 0.0,
     "members": [
         {"anchor": "a/x.py::one", "file": "a/x.py", "line": 3, "drift": 0.0},
         {"anchor": "b/y.py::three", "file": "b/y.py", "line": 9,
          "drift": 0.0}]},
    # a same-site artifact (one file:line) -> never a task item
    {"id": "dupSAME", "size": 2, "medoid": "a/x.py::two",
     "mean_similarity": 0.99, "mean_drift": 0.0,
     "members": [
         {"anchor": "a/x.py::two", "file": "a/x.py", "line": 12, "drift": 0.0},
         {"anchor": "c/z.py::q1", "file": "a/x.py", "line": 12,
          "drift": 0.0}]},
], "unanchored": [], "too_short": [], "stats": {}}


def scan_dir(tmp_path, name="run-a", dup=None):
    out = tmp_path / "runs" / name
    (out / "map").mkdir(parents=True)
    (out / "results").mkdir()
    draft = {"repo": "C:/fake/repo", "engine": "ambitgraph 0.1.0",
             "units": UNITS,
             "families": [{"name": "tiles",
                           "members": [x["anchor"] for x in UNITS]}],
             "stats": {"units": len(UNITS), "families": 1}}
    (out / "map" / "draft_map.json").write_text(
        json.dumps(draft), encoding="utf-8", newline="\n")
    (out / "results" / "duplication.json").write_text(
        json.dumps(dup if dup is not None else DUP),
        encoding="utf-8", newline="\n")
    return out


def accept_all_rulings(out_scan, path=None):
    """What the page's ambitAcceptAll download carries: every open item
    filled with the accepting value + the accept_all stamp."""
    draft = json.loads((out_scan / "map" / "draft_map.json")
                       .read_text(encoding="utf-8"))
    bulk, queue = queue_units(draft["units"])
    rulings = {"bulk": {f"g{i}": "accept" for i in range(len(bulk))},
               "queue": {q["anchor"]: "keep" for q in queue},
               "accept_all": {"run": out_scan.name,
                              "accepted": {"bulk_groups": len(bulk),
                                           "queue_items": len(queue)}}}
    p = path or out_scan / "rulings.json"
    p.write_text(json.dumps(rulings), encoding="utf-8", newline="\n")
    return p


def manifest_of(runs_dir):
    return json.loads((runs_dir / "tasks.json").read_text(encoding="utf-8"))


# --- the page mechanics: the composer the page's Accept All control calls ---

def test_page_carries_the_accept_all_composer():
    assert "function ambitAcceptAll(" in RATIFY_JS
    # the download is a rulings file, recognizably accept-all
    assert "-accept-all.json'" in RATIFY_JS
    assert "accept_all" in RATIFY_JS


def test_composer_fills_open_items_and_keeps_explicit_picks():
    # an explicit pick always survives (keep/wrong/reject) — but 'defer'
    # IS the no-ruling state, and the page pre-checks it on every queue
    # item, so Accept All must rule it accepted: the pre-checked default
    # must never read as an explicit pick that leaves the item untouched.
    assert "'defer'" in RATIFY_JS
    assert "'bulk' ? 'accept' : 'keep'" in RATIFY_JS


def _ratify_radios(html: str, slug: str) -> list:
    """The REAL rendered radio states, parsed from the page markup."""
    out = []
    for tag in re.findall(r'<input type="radio"[^>]*>', html):
        def attr(a):
            m = re.search(rf'{a}="([^"]*)"', tag)
            return m.group(1) if m else None
        if attr("name") and attr("name").startswith(f"{slug}:"):
            out.append({"name": attr("name"), "scope": attr("data-scope"),
                        "id": attr("data-id"), "value": attr("value"),
                        "checked": " checked" in tag})
    return out


COMPOSER_HARNESS = """
var radios = PAYLOAD.radios;
var root = {
  getAttribute: function (a) { return PAYLOAD.slug; },
  /* no island: these two tests pin the composer's RULING logic on the
     pre-U8a artifact shape (a cockpit built before the open-channel
     island existed, which must still compose exactly as it always did).
     The island path — where the artifact stops depending on what was
     rendered — is covered in tests/test_ratify_channel.py. */
  querySelector: function (sel) { return null; },   /* no island, no box */
  querySelectorAll: function (sel) {
    return radios.map(function (r) {
      return { name: r.name, value: r.value, checked: r.checked,
               getAttribute: function (a) {
                 return a === 'data-scope' ? r.scope : r.id; } };
    });
  }
};
%s
console.log(JSON.stringify(ambitAcceptAllPayload(root)));
"""


@pytest.mark.skipif(not jsexec.NODE, reason="node not available")
def test_composer_executed_rules_untouched_queue_items_keep():
    # execute the REAL composer against the REAL rendered radio states —
    # never a Python re-implementation (that tests a copy, not the code)
    html = build_shell([run_fixture()], None, [], [])
    radios = _ratify_radios(html, "run-x")
    assert radios, "no ratify radios found for run-x"
    # untouched page: the queue default 'defer' is pre-checked
    assert any(r["scope"] == "queue" and r["value"] == "defer"
               and r["checked"] for r in radios)
    fn = chr(10).join(jsexec.extract_fn(RATIFY_JS, n) for n in
                      ("ambitRatifyOpen", "ambitDecidedBy",
                       "ambitUnitRulings", "ambitAcceptAllPayload"))
    payload = jsexec.node_eval(COMPOSER_HARNESS % fn,
                               {"slug": "run-x", "radios": radios})
    # every untouched queue item is ACCEPTED, not deferred
    assert payload["queue"], "composer produced no queue rulings"
    assert all(v == "keep" for v in payload["queue"].values()), payload
    assert all(v == "accept" for v in payload["bulk"].values()), payload
    assert payload["accept_all"]["run"] == "run-x"


@pytest.mark.skipif(not jsexec.NODE, reason="node not available")
def test_composer_executed_preserves_explicit_rulings():
    html = build_shell([run_fixture()], None, [], [])
    radios = _ratify_radios(html, "run-x")
    # simulate the human having clicked 'wrong' on one queue item
    target = next(r["id"] for r in radios if r["scope"] == "queue")
    for r in radios:
        if r["id"] == target:
            r["checked"] = (r["value"] == "wrong")
    fn = chr(10).join(jsexec.extract_fn(RATIFY_JS, n) for n in
                      ("ambitRatifyOpen", "ambitDecidedBy",
                       "ambitUnitRulings", "ambitAcceptAllPayload"))
    payload = jsexec.node_eval(COMPOSER_HARNESS % fn,
                               {"slug": "run-x", "radios": radios})
    assert payload["queue"][target] == "wrong"       # the explicit pick survives
    others = {k: v for k, v in payload["queue"].items() if k != target}
    assert all(v == "keep" for v in others.values())


# --- the ingest: ratify + accept_all pins a task ----------------------------

def test_accept_all_ingest_writes_map_and_pinned_task(tmp_path, capsys):
    out = scan_dir(tmp_path)
    rulings = accept_all_rulings(out)
    rc = main(["ratify", "--scan", str(out), "--rulings", str(rulings)])
    assert rc == 0
    # the map is built exactly as a plain rulings ingest would
    rat = json.loads((out / "map" / "ratified_map.json")
                     .read_text(encoding="utf-8"))
    assert all(x["status"] == "ratified" for x in rat["units"])
    # the ACTION: a pinned open task in the manifest next to the runs
    m = manifest_of(tmp_path / "runs")
    assert len(m["tasks"]) == 1
    t = m["tasks"][0]
    assert t["kind"] == "accepted-set"
    assert t["run"] == "run-a"
    assert t["pinned"] is True
    assert t["status"] == "open"
    assert t["created"]
    # the accepted list = findings cleared for safe-merge: the real two-site
    # cluster, never the same-site artifact
    ids = [i["cluster"] for i in t["items"]]
    assert ids == ["dupGO"]
    assert "a/x.py:3" in t["items"][0]["evidence"]
    # the task instructs a human/IDE chat — it never executes anything
    assert "ambit" in t["instruction"] or "IDE" in t["instruction"]
    # canonical command form everywhere a newcomer can see: the
    # instruction field AND the printout say `ambit tasks`, never the
    # retired `python -m ambitgraph` spelling
    assert "python -m ambitgraph" not in t["instruction"]
    out = capsys.readouterr().out
    assert "tasks.json" in out
    assert "ambit tasks" in out
    assert "python -m ambitgraph" not in out
    # the runs folder is written as one shell word, so the line holds for a
    # temp folder whose path carries a space or a shell character too
    assert (f"  the IDE chat reads it with: ambit tasks --runs "
            f"{shell_word(tmp_path / 'runs')}") in out.splitlines(), out


def test_the_tasks_command_quotes_a_runs_folder_with_a_space_for_this_shell(
        tmp_path, capsys):
    out = scan_dir(tmp_path / "my work")
    rulings = accept_all_rulings(out)
    assert main(["ratify", "--scan", str(out), "--rulings", str(rulings)]) == 0
    runs = tmp_path / "my work" / "runs"
    # the space in "my work" means the folder can never be printed bare; the
    # quoted form is spelled by the test, never by the product's own rule
    quoted = quoted_spaced_path(runs)
    assert (f"  the IDE chat reads it with: ambit tasks --runs {quoted}"
            in capsys.readouterr().out.splitlines())


def test_plain_ratify_never_touches_the_manifest(tmp_path):
    out = scan_dir(tmp_path)
    draft = json.loads((out / "map" / "draft_map.json")
                       .read_text(encoding="utf-8"))
    bulk, queue = queue_units(draft["units"])
    rulings = {"bulk": {f"g{i}": "accept" for i in range(len(bulk))},
               "queue": {q["anchor"]: "keep" for q in queue}}
    p = out / "rulings.json"
    p.write_text(json.dumps(rulings), encoding="utf-8", newline="\n")
    assert main(["ratify", "--scan", str(out), "--rulings", str(p)]) == 0
    assert not (tmp_path / "runs" / "tasks.json").exists()


def test_accept_all_replaces_its_open_task_never_duplicates(tmp_path):
    out = scan_dir(tmp_path)
    for _ in range(2):
        rulings = accept_all_rulings(out)
        assert main(["ratify", "--scan", str(out),
                     "--rulings", str(rulings)]) == 0
    m = manifest_of(tmp_path / "runs")
    assert len(m["tasks"]) == 1            # refreshed, not stacked


def test_accept_all_excludes_clusters_with_a_disputed_unit(tmp_path):
    # a dispute is the human REJECTING the machine — a cluster carrying one
    # must never ride into the accepted work list
    out = scan_dir(tmp_path)
    draft = json.loads((out / "map" / "draft_map.json")
                       .read_text(encoding="utf-8"))
    bulk, queue = queue_units(draft["units"])
    rulings = {"bulk": {f"g{i}": "accept" for i in range(len(bulk))},
               "queue": {q["anchor"]: "keep" for q in queue},
               "accept_all": {"run": "run-a"}}
    # the human explicitly rules one dupGO member WRONG (bulk member ->
    # its whole group rejected)
    gid = next(f"g{i}" for i, g in enumerate(bulk)
               if any(m["anchor"] == "a/x.py::one" for m in g["members"]))
    rulings["bulk"][gid] = "reject"
    p = out / "rulings.json"
    p.write_text(json.dumps(rulings), encoding="utf-8", newline="\n")
    assert main(["ratify", "--scan", str(out), "--rulings", str(p)]) == 0
    # dupGO carries a disputed unit -> excluded -> nothing cleared
    assert not (tmp_path / "runs" / "tasks.json").exists()


def test_accept_all_skips_merged_findings(tmp_path):
    out = scan_dir(tmp_path)
    merged = out / "merge-dupGO"
    merged.mkdir()
    (merged / "merge-report.html").write_text("done", encoding="utf-8")
    rulings = accept_all_rulings(out)
    assert main(["ratify", "--scan", str(out),
                 "--rulings", str(rulings)]) == 0
    # everything accepted is already merged -> nothing to take care of ->
    # no task is pinned (an empty work list would be noise, not action)
    assert not (tmp_path / "runs" / "tasks.json").exists()


def test_accept_all_with_zero_findings_is_honest(tmp_path, capsys):
    out = scan_dir(tmp_path, dup={"clusters": [], "unanchored": [],
                                  "too_short": [], "stats": {}})
    rulings = accept_all_rulings(out)
    assert main(["ratify", "--scan", str(out),
                 "--rulings", str(rulings)]) == 0
    assert not (tmp_path / "runs" / "tasks.json").exists()
    assert "no " in capsys.readouterr().out.lower()


def test_tasks_flag_overrides_manifest_path(tmp_path):
    out = scan_dir(tmp_path)
    rulings = accept_all_rulings(out)
    target = tmp_path / "elsewhere" / "tasks.json"
    assert main(["ratify", "--scan", str(out), "--rulings", str(rulings),
                 "--tasks", str(target)]) == 0
    assert target.exists()
    assert not (tmp_path / "runs" / "tasks.json").exists()


# --- the channel: `ambit tasks` is the IDE chat's read side -----------------

def test_tasks_lists_open_tasks_plainly(tmp_path, capsys):
    out = scan_dir(tmp_path)
    assert main(["ratify", "--scan", str(out),
                 "--rulings", str(accept_all_rulings(out))]) == 0
    capsys.readouterr()
    rc = main(["tasks", "--runs", str(tmp_path / "runs")])
    assert rc == 0
    got = capsys.readouterr().out
    assert "dupGO" in got
    assert "task-001" in got
    assert "pinned" in got.lower()


def test_tasks_json_is_machine_readable(tmp_path, capsys):
    out = scan_dir(tmp_path)
    assert main(["ratify", "--scan", str(out),
                 "--rulings", str(accept_all_rulings(out))]) == 0
    capsys.readouterr()
    assert main(["tasks", "--runs", str(tmp_path / "runs"), "--json"]) == 0
    tasks = json.loads(capsys.readouterr().out)
    assert tasks[0]["id"] == "task-001"
    assert tasks[0]["items"][0]["cluster"] == "dupGO"


def test_tasks_done_closes_and_stamps(tmp_path, capsys):
    out = scan_dir(tmp_path)
    assert main(["ratify", "--scan", str(out),
                 "--rulings", str(accept_all_rulings(out))]) == 0
    assert main(["tasks", "--runs", str(tmp_path / "runs"),
                 "--done", "task-001"]) == 0
    m = manifest_of(tmp_path / "runs")
    assert m["tasks"][0]["status"] == "done"
    assert m["tasks"][0]["done_at"]
    capsys.readouterr()
    assert main(["tasks", "--runs", str(tmp_path / "runs")]) == 0
    assert "no open tasks" in capsys.readouterr().out.lower()


def test_tasks_done_unknown_id_is_loud(tmp_path):
    (tmp_path / "tasks.json").write_text(
        json.dumps({"version": 1, "tasks": []}), encoding="utf-8")
    assert main(["tasks", "--runs", str(tmp_path),
                 "--done", "task-999"]) == 2


def test_tasks_empty_state_is_honest(tmp_path, capsys):
    assert main(["tasks", "--runs", str(tmp_path)]) == 0
    assert "no open tasks" in capsys.readouterr().out.lower()


def test_tasks_corrupted_manifest_is_loud(tmp_path):
    (tmp_path / "tasks.json").write_text("{not json", encoding="utf-8")
    assert main(["tasks", "--runs", str(tmp_path)]) == 2


# --- the ping: SessionStart surfaces open pinned tasks, fail-soft -----------









# --- the surface plumbing: open tasks reach the Tasks screen ----------------

def open_task(tid="task-001", run="run-a", title="Accepted recommendations"):
    return {"id": tid, "kind": "accepted-set", "run": run, "pinned": True,
            "status": "open", "created": "2026-08-15T10:00",
            "title": title,
            "items": [{"cluster": "dupGO", "evidence": "a/x.py:3, b/y.py:9",
                       "severity": 4, "action": "safe-merge consolidation"}],
            "instruction": "Tell the IDE chat to take care of it."}


def tasks_screen(html):
    """The whole tasks screen — blocks are <section> elements themselves,
    so slice to the NEXT screen (or the end), never to the first close."""
    start = html.index('data-screen="tasks"')
    try:
        end = html.index('data-screen="', start + 20)
    except ValueError:
        end = len(html)
    return html[start:end]


def test_open_tasks_render_pinned_on_the_tasks_screen():
    html = build_shell([run_fixture()], None, [], [],
                       tasks=[open_task()])
    screen = tasks_screen(html)
    assert 'data-panel="tasks.pinned"' in screen
    assert "task-001" in screen
    assert "dupGO" in screen
    assert "Tell the IDE chat" in screen
    # the pinned block sits ABOVE the designed-later placeholder
    assert screen.index('data-panel="tasks.pinned"') \
        < screen.index('data-panel="tasks.later"')


def test_done_tasks_stay_off_the_screen():
    done = {**open_task(), "status": "done"}
    html = build_shell([run_fixture()], None, [], [], tasks=[done])
    assert 'data-panel="tasks.pinned"' not in tasks_screen(html)


def test_no_tasks_keeps_the_honest_placeholder():
    html = build_shell([run_fixture()], None, [], [])
    screen = tasks_screen(html)
    assert 'data-panel="tasks.pinned"' not in screen
    assert 'data-panel="tasks.later"' in screen


def test_task_titles_are_escaped():
    html = build_shell([run_fixture()], None, [], [],
                       tasks=[open_task(title="<script>alert(1)</script>")])
    assert "<script>alert" not in html
    assert "&lt;script&gt;alert" in html
