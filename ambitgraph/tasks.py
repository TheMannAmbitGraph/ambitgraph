"""The tasks manifest — the work list an accept-all ratification hands on.

`ambit ratify` on an accept-all export PINS a task carrying the accepted
work list in tasks.json, in the parent of the run folder's path as typed
(or the file its --tasks names), and `ambit tasks` prints it for the person
or their assistant to act on. A task is an instruction to a human or their
assistant — nothing in this module executes anything.

Manifest shape (tasks.json, next to the runs):
  {"version": 1, "tasks": [{id, kind, run, pinned, status, created, title,
                            summary, items, instruction, done_at?}]}
A corrupted manifest is a HARD error for `ambit tasks`: it must never
quietly become the work list. The Cockpit build reads the same file for its
Tasks screen and fails soft instead: an unreadable manifest only leaves that
screen empty.
"""
import json
from pathlib import Path

from .explain import count_word

_EMPTY = {"version": 1, "tasks": []}


def load_manifest(path: Path) -> dict:
    """Return the tasks manifest at `path`, or an empty one when it does not
    exist yet.

    @param path: the tasks.json file's path (Path)
    @return: {"version": 1, "tasks": [...]} (dict)
    @raises ValueError: when the file exists but is not a tasks manifest
    """
    p = Path(path)   # p: path, as a Path even when called with a str
    if not p.exists():
        return {**_EMPTY, "tasks": []}
    data = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("tasks"), list):
        raise ValueError(f"{p} is not a tasks manifest "
                         f"(expected {{'version', 'tasks': [...]}})")
    return data


def save_manifest(path: Path, manifest: dict) -> None:
    """Write `manifest` to `path` as indented JSON, creating parent
    directories as needed.

    @param path: the tasks.json file's path (Path)
    @param manifest: the manifest to write (dict)
    """
    p = Path(path)   # p: path, as a Path even when called with a str
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(manifest, indent=1), encoding="utf-8",
                 newline="\n")


def next_id(manifest: dict) -> str:
    """Return the next sequential task id, formatted "task-NNN".

    @param manifest: the tasks manifest, read for its existing ids (dict)
    @return: one id past the highest existing "task-NNN" id, or "task-001"
             when none exists (str)
    """
    highest = 0
    for t in manifest["tasks"]:         # t: one task record
        tid = str(t.get("id", ""))      # tid: that task's own id field, as a string
        if tid.startswith("task-") and tid[5:].isdigit():   # tid[5:]: digits after prefix
            highest = max(highest, int(tid[5:]))   # keep the highest numeric suffix seen so far
    return f"task-{highest + 1:03d}"    # zero-padded to 3 digits, e.g. task-004


def accepted_set_task(run: str, findings: list, created: str) -> dict:
    """Return the pinned task record an accept-all ingest produces.
    Logic: builds one work-list item per finding, with a title and summary
    naming the finding count, for a human to hand to the IDE chat.

    @param run: the run's identifier the findings belong to (str)
    @param findings: audit findings, in the shell.audit_findings shape (list of dict)
    @param created: the task's creation timestamp, as the caller's clock provides it (str)
    @return: the task record, its id left unassigned ("id": None) for the
             caller's upsert to fill in (dict)
    """
    # one safe-merge item per finding (f), carrying the finding's cluster id
    items = [{"cluster": f["id"], "evidence": f["evidence"],
              "severity": f["severity"],   # copied from the finding's own severity field
              "action": "safe-merge consolidation"} for f in findings]
    n = len(items)   # n: finding count, used below for English pluralization
    return {
        "id": None,                      # assigned by upsert
        "kind": "accepted-set",
        "run": run,
        "pinned": True,
        "status": "open",
        "created": created,
        # noun and verb agree with n: one finding is, any other count are
        "title": f"Accepted recommendations — {run}: {n} "
                 f"{count_word(n, 'finding', 'findings')} cleared for safe-merge",
        "summary": (f"Accept All ruled every open item accepted; {n} "
                    f"duplicate-cluster {count_word(n, 'finding', 'findings')} "
                    f"{count_word(n, 'is', 'are')} now ratified and unmerged."),
        "items": items,
        "instruction": (
            "Nothing has been changed. Tell the IDE chat to take care of "
            "it: `ambit tasks --runs <runs-dir>` lists this "
            "task; each item runs through `ambit merge` and its four-step "
            "safety sequence, one reviewable change set per cluster."),
    }


def upsert_accepted_task(manifest: dict, task: dict) -> dict:
    """Return the single open accepted-set task for `task`'s run, replacing
    it if one already exists.
    Logic: a re-accept on the same run refreshes the existing open task in
    place — the most recent acceptance wins — rather than stacking a
    duplicate; otherwise `task` is appended with a freshly assigned id.

    @param manifest: the tasks manifest, searched and mutated in place (dict)
    @param task: the task record to upsert, as `accepted_set_task` returns it (dict)
    @return: the task actually stored — the refreshed existing record, or
             the newly appended one (dict)
    """
    for i, t in enumerate(manifest["tasks"]):   # i: index; t: that index's task record
        # the one open accepted-set task already standing for this run, if any
        if (t.get("kind") == "accepted-set" and t.get("run") == task["run"]
                and t.get("status") == "open"):
            manifest["tasks"][i] = {**task, "id": t["id"]}   # old id kept; rest from task
            return manifest["tasks"][i]   # the record just updated, read back by its index
    task = {**task, "id": next_id(manifest)}
    manifest["tasks"].append(task)   # add the new task record to the manifest's list
    return task


def open_tasks(manifest: dict) -> list:
    """Return every open task, pinned first, then oldest-created, then by id.

    @param manifest: the tasks manifest (dict)
    @return: the open task records in that order (list of dict)
    """
    out = [t for t in manifest["tasks"] if t.get("status") == "open"]   # t: a task
    # pinned tasks first, then oldest-created, then by id; created and id
    # fall back to "" when absent, so a task missing one sorts first
    out.sort(key=lambda t: (not t.get("pinned"), t.get("created") or "",
                            t.get("id") or ""))
    return out


def mark_done(manifest: dict, task_id: str, at: str) -> dict:
    """Mark one task done and return it.

    @param manifest: the tasks manifest, searched and mutated in place (dict)
    @param task_id: the task's id to mark done (str)
    @param at: the completion timestamp to record (str)
    @return: the matching task record, now updated (dict)
    @raises ValueError: when no task in the manifest has that id
    """
    for t in manifest["tasks"]:   # t: one task record
        if t.get("id") == task_id:
            t["status"] = "done"   # mark this task done
            t["done_at"] = at   # record the completion timestamp
            return t
    n_tasks = len(manifest["tasks"])   # n_tasks: count of tasks in the manifest
    raise ValueError(f"no task {task_id!r} in the manifest "
                     f"({n_tasks} {count_word(n_tasks, 'task', 'tasks')} present)")
