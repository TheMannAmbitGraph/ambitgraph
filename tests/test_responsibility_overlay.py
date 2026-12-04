"""Acceptance tests for the responsibility overlay -- the engine-side leaf that
turns a repository's responsibility record into overlay data keyed by the
map's unit ids, for the UrCode screen's responsibilities toggle.

One direction only: record file in, overlay dict out. The FILE FORMAT is
the contract, so the fixtures here write the record's lines directly, in
the format every writer of the record produces. Absence is not an alarm: no
record file means an empty overlay."""

import datetime as dt
import json
from pathlib import Path

import pytest

from ambitgraph.responsibility import (
    RESPONSIBILITY_RELPATH,
    load_ownership,
)

UTC = dt.timezone.utc
NOW = dt.datetime(2026, 1, 15, tzinfo=UTC)
TS = "2026-01-15T09:00:00Z"


def put(root, node, chain, *, state="on", set_by=None, why="held", ts=TS,
        expires=None):
    """Append one record line to ROOT's responsibility record, defaulting
    the author to the chain's root so fixtures stay one line.
    Logic: the record's id counts the lines already in the file, so every
    id in one file is distinct and every run writes the same bytes.

    @param root: the repository root the record sits under (Path)
    @param node: the folder (ending "/") or file the record claims (str)
    @param chain: the holders from root to leaf (list of str)
    @param state: "on" to claim the node, "off" to close the claim (str)
    @param set_by: the record's author, the chain's root when None (str or None)
    @param why: the reason the record gives (str)
    @param ts: the record's own timestamp (str)
    @param expires: when the claim lapses, or None for never (str or None)
    @return: the record written (dict)
    """
    path = Path(root) / RESPONSIBILITY_RELPATH
    path.parent.mkdir(parents=True, exist_ok=True)
    count = len(path.read_text(encoding="utf-8").splitlines()) if path.exists() else 0
    record = {"v": 1, "id": "r-%012x" % (count + 1), "node": node,
              "chain": list(chain), "state": state, "ts": ts,
              "set_by": chain[0] if set_by is None else set_by,
              "why": why, "expires": expires}
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(record, ensure_ascii=False,
                                separators=(", ", ": ")) + "\n")
    return record


def test_the_overlay_names_the_holder_for_every_covered_unit(tmp_path):
    put(tmp_path, "src/", ["ROOT", "LEAD"])
    put(tmp_path, "docs/guide.md", ["ROOT", "SCRIBE"])
    overlay = load_ownership(tmp_path, ["src/app.py", "docs/guide.md",
                                        "free.py"], now=NOW)
    assert [o["holder"] for o in overlay["src/app.py"]] == ["LEAD"]
    assert overlay["src/app.py"][0]["via"] == "src/"
    assert [o["holder"] for o in overlay["docs/guide.md"]] == ["SCRIBE"]
    assert "free.py" not in overlay


def test_the_overlay_adds_a_file_owner_beside_the_folders_owner(tmp_path):
    """A file claim inside a claimed folder ADDS an owner rather than
    replacing it -- both rows appear for the file, the file's own row
    first (via the file node), then the folder's row (via the folder
    node); a sibling file the claim never named still answers through the
    folder alone."""
    put(tmp_path, "tools/", ["ROOT", "LEAD"])
    put(tmp_path, "tools/land.py", ["ROOT", "AUDITOR"])
    overlay = load_ownership(tmp_path, ["tools/land.py", "tools/other.py"],
                             now=NOW)
    rows = overlay["tools/land.py"]
    assert [r["holder"] for r in rows] == ["AUDITOR", "LEAD"]
    assert [r["via"] for r in rows] == ["tools/land.py", "tools/"]
    assert [r["holder"] for r in overlay["tools/other.py"]] == ["LEAD"]


def test_the_overlay_lets_a_sub_folder_claim_carve_out_the_outer_owner(tmp_path):
    """A nested folder's own claim is itself a folder node, so an outer
    folder claim never reaches past it: files beneath the sub-folder
    answer through the sub-folder's holder alone."""
    put(tmp_path, "ambitgraph/", ["ROOT", "STEWARD"])
    put(tmp_path, "ambitgraph/omniscient_next/", ["ROOT", "SCREENS"])
    overlay = load_ownership(
        tmp_path, ["ambitgraph/omniscient_next/screen.py", "ambitgraph/cli.py"],
        now=NOW)
    assert [r["holder"] for r in overlay["ambitgraph/omniscient_next/screen.py"]] \
        == ["SCREENS"]
    assert [r["holder"] for r in overlay["ambitgraph/cli.py"]] == ["STEWARD"]


def test_the_overlay_leaves_the_folders_owner_answering_after_a_file_level_off(tmp_path):
    """Turning a file's own chain off closes only that chain's claim; the
    nearest folder's owner is untouched and keeps answering."""
    put(tmp_path, "tools/", ["ROOT", "LEAD"])
    put(tmp_path, "tools/land.py", ["ROOT", "AUDITOR"])
    put(tmp_path, "tools/land.py", ["ROOT", "AUDITOR"], state="off",
        set_by="AUDITOR", ts="2026-01-16T09:00:00Z")
    overlay = load_ownership(tmp_path, ["tools/land.py"], now=NOW)
    assert [r["holder"] for r in overlay["tools/land.py"]] == ["LEAD"]


def test_the_overlay_answers_alone_for_a_file_claim_with_no_covering_folder(tmp_path):
    """No folder claim reaches this file, so the exact record is the whole
    answer: one row, via the file's own node."""
    put(tmp_path, "standalone.py", ["ROOT", "AUDITOR"])
    overlay = load_ownership(tmp_path, ["standalone.py"], now=NOW)
    assert [r["holder"] for r in overlay["standalone.py"]] == ["AUDITOR"]
    assert overlay["standalone.py"][0]["via"] == "standalone.py"


def test_the_overlay_answers_through_the_nearest_two_levels_only(tmp_path):
    """The overlay mirrors the three-level rule: a file inside a nearer
    folder inside an outer folder answers through its own row and the
    nearer folder's row alone, never the outer folder's."""
    put(tmp_path, "a/", ["ROOT", "X"])
    put(tmp_path, "a/b/", ["ROOT", "Y"])
    put(tmp_path, "a/b/c.py", ["ROOT", "Z"])
    overlay = load_ownership(
        tmp_path, ["a/b/c.py", "a/b/d.py", "a/e.py"], now=NOW)
    assert [r["holder"] for r in overlay["a/b/c.py"]] == ["Z", "Y"]
    assert [r["via"] for r in overlay["a/b/c.py"]] == ["a/b/c.py", "a/b/"]
    assert [r["holder"] for r in overlay["a/b/d.py"]] == ["Y"]
    assert [r["holder"] for r in overlay["a/e.py"]] == ["X"]


def test_the_overlay_leaves_a_file_unanswered_when_its_nearer_folder_is_off(tmp_path):
    """The overlay mirrors the carve-out on an off nearer folder: the
    outer folder's row never reaches past it, so the unit is absent from
    the overlay entirely."""
    put(tmp_path, "a/", ["ROOT", "X"])
    put(tmp_path, "a/b/", ["ROOT", "Y"])
    put(tmp_path, "a/b/", ["ROOT", "Y"], state="off", set_by="Y",
        ts="2026-01-16T09:00:00Z")
    overlay = load_ownership(tmp_path, ["a/b/d.py"], now=NOW)
    assert "a/b/d.py" not in overlay


def test_the_overlay_folder_query_keeps_the_longest_prefix_answer(tmp_path):
    """Querying a folder unit itself is untouched by the new file rule --
    the longest matching folder prefix still wins alone."""
    put(tmp_path, "ambitgraph/", ["ROOT", "STEWARD"])
    put(tmp_path, "ambitgraph/omniscient_next/", ["ROOT", "SCREENS"])
    overlay = load_ownership(tmp_path, ["ambitgraph/omniscient_next/"], now=NOW)
    assert [r["holder"] for r in overlay["ambitgraph/omniscient_next/"]] \
        == ["SCREENS"]


def test_an_absent_record_yields_an_empty_overlay_and_no_alarm(tmp_path):
    assert load_ownership(tmp_path, ["src/app.py"], now=NOW) == {}


def test_a_torn_record_line_yields_a_damaged_marker_not_a_crash(tmp_path):
    put(tmp_path, "src/", ["ROOT", "LEAD"])
    path = tmp_path / RESPONSIBILITY_RELPATH
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write("{torn json\n")
    overlay = load_ownership(tmp_path, ["src/app.py"], now=NOW)
    assert overlay["__damaged__"]
    assert "src/app.py" not in overlay


def test_an_unusable_expires_or_chain_damages_never_crashes(tmp_path):
    """The fail-soft promise covers every field the resolver touches: a
    hand-written line with an unparseable expiry, a naive expiry, or a
    non-string chain element must become the damaged marker, never a
    raise inside load_ownership."""
    bad_lines = (
        '{"v":1,"id":"r-aaaaaaaaaaaa","node":"a/","chain":["R","L"],'
        '"state":"on","ts":"2026-01-15T09:00:00Z","set_by":"R",'
        '"why":"x","expires":"not-a-time"}',
        '{"v":1,"id":"r-bbbbbbbbbbbb","node":"b/","chain":["R","L"],'
        '"state":"on","ts":"2026-01-15T09:00:00Z","set_by":"R",'
        '"why":"x","expires":"2026-02-01T00:00:00"}',
        '{"v":1,"id":"r-cccccccccccc","node":"c/","chain":["R",7],'
        '"state":"on","ts":"2026-01-15T09:00:00Z","set_by":"R",'
        '"why":"x","expires":null}',
    )
    for index, bad in enumerate(bad_lines):
        root = tmp_path / "case{0}".format(index)
        root.mkdir()
        path = root / RESPONSIBILITY_RELPATH
        path.parent.mkdir(parents=True)
        path.write_text(bad + "\n", encoding="utf-8", newline="\n")
        overlay = load_ownership(root, ["a/x.py", "b/x.py", "c/x.py"],
                                 now=NOW)
        assert set(overlay) == {"__damaged__"}, bad


def test_multi_ownership_puts_two_owners_on_one_unit(tmp_path):
    put(tmp_path, "shared.py", ["ROOT", "LEAD"])
    put(tmp_path, "shared.py", ["ROOT", "KEEPER"])
    overlay = load_ownership(tmp_path, ["shared.py"], now=NOW)
    assert sorted(o["holder"] for o in overlay["shared.py"]) == \
        ["KEEPER", "LEAD"]


def test_an_expiry_rolls_the_overlay_holder_up(tmp_path):
    put(tmp_path, "tools/audit.py", ["ROOT", "LEAD", "GUEST"],
        expires="2026-02-01T00:00:00Z")
    late = dt.datetime(2026, 3, 1, tzinfo=UTC)
    early = load_ownership(tmp_path, ["tools/audit.py"], now=NOW)
    after = load_ownership(tmp_path, ["tools/audit.py"], now=late)
    assert [o["holder"] for o in early["tools/audit.py"]] == ["GUEST"]
    assert early["tools/audit.py"][0]["guest"] is True
    assert [o["holder"] for o in after["tools/audit.py"]] == ["LEAD"]
