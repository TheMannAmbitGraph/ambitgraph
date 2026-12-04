"""Texts that already agree with their count are pinned at 0, 1 and 2 (or at the
counts a place can reach), so choosing each word through the shared chooser
leaves every one of them as it was."""
import json
import re
from datetime import datetime, timedelta, timezone

import pytest

from ambitgraph import pipeline, report, tables, tasks
from ambitgraph.feeds import _read_one
from ambitgraph.portal import PortalError, load_portal


def plain(html):
    """The visible text of a markup string: tags dropped, whitespace joined."""
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html))


def unit(anchor, queued=False, family="tiles"):
    """One draft unit; a queued one carries a weak confidence so it needs a ruling."""
    return {"anchor": anchor, "file": anchor.split("::")[0],
            "hook": anchor.split("::")[-1], "granularity": "component",
            "role": "filler", "parent": "",
            "confidence": "low" if queued else "high",
            "family_structural": family, "family_declared": "tile",
            "family_declared_confidence": "high", "hint": "h", "evidence": "e"}


def cluster(cid, files, line=1):
    """A duplicate cluster with one member per file name given."""
    members = [{"anchor": "%s::f" % f, "file": f, "line": line, "drift": 0.0}
               for f in files]
    return {"id": cid, "size": len(members), "medoid": members[0]["anchor"],
            "mean_similarity": 0.9, "mean_drift": 0.1, "members": members}


def screen(units, dup=None, **kw):
    draft = {"repo": "C:/fake/repo", "engine": "ambitgraph 0.1.0",
             "units": units, "families": [], "stats": {}}
    return report.ratify_screen(draft, dup or {"clusters": []}, **kw)


@pytest.mark.parametrize("pairs, words", [
    ([(0, "flagged unit")], ""),
    ([(1, "flagged unit")], "1 flagged unit"),
    ([(2, "flagged unit")], "2 flagged units"),
    ([(0, "bulk group"), (3, "flagged unit")], "3 flagged units"),
    ([(1, "bulk group"), (2, "flagged unit")], "1 bulk group and 2 flagged units"),
])
def test_count_phrase_drops_zeros_and_agrees_each_noun(pairs, words):
    assert report.count_phrase(pairs, bold=False) == words


@pytest.mark.parametrize("n, words", [
    (1, "1 finding you ruled here was renumbered there because that code "
        "moved, and that ruling did not carry"),
    (2, "2 findings you ruled here were renumbered there because that code "
        "moved, and those rulings did not carry")])
def test_the_renumbered_clause_agrees_noun_verb_and_pronoun(n, words):
    exc = [("dup%d" % i, "dup9%d" % i) for i in range(n)]
    text = plain(report._nocarry_clause(exc, "next"))
    assert words in text
    assert (" It asks you again on " if n == 1 else " They ask you again on ") in text


def test_the_renumbered_clause_is_empty_at_zero():
    assert report._nocarry_clause([], "next") == ""


@pytest.mark.parametrize("n_q, n_g, words", [
    (1, 0, "1 flagged unit still needs your ruling"),
    (2, 0, "2 flagged units still need your ruling"),
    (0, 1, "1 bulk group is still to accept"),
    (0, 2, "2 bulk groups are still to accept"),
    (1, 1, "1 flagged unit still needs your ruling and 1 bulk group is still to accept"),
    (2, 2, "2 flagged units still need your ruling and 2 bulk groups are still to accept"),
])
def test_a_superseded_run_note_agrees_each_noun_with_its_verb(n_q, n_g, words):
    units = [unit("q%d.py::u" % i, queued=True) for i in range(n_q)]
    units += [unit("g%d.py::u" % i, family="fam%d" % i) for i in range(n_g)]
    assert words in plain(screen(units, depth="summary", successor="next"))


@pytest.mark.parametrize("n, words", [
    (1, "1 same-site scan artifact excluded"),
    (2, "2 same-site scan artifacts excluded"),
    (1, "not copies; it is not duplication and carries no merge action."),
    (2, "not copies; they are not duplication and carry no merge action.")])
def test_the_same_site_note_counts_its_artifacts(n, words):
    dup = {"clusters": [cluster("dup%d" % i, ["a.py", "b.py"])
                        for i in range(n)], "stats": {}}
    # every member of a same-site cluster sits at one file and line
    for c in dup["clusters"]:
        for m in c["members"]:
            m["file"] = "a.py"
    assert words in plain(screen([], dup))


@pytest.mark.parametrize("n, words", [
    (2, "2 duplicated code sites among 6 fingerprinted units sit in 1 "
        "near-duplicate cluster"),
    (3, "3 duplicated code sites among 6 fingerprinted units sit in 1 "
        "near-duplicate cluster")])
def test_the_duplicate_appendix_sentence_reads_as_before(n, words):
    dup = {"clusters": [cluster("dup1", ["f%d.py" % i for i in range(n)])],
           "stats": {"units_with_snippets": 6}}
    assert words in plain(screen([], dup))


@pytest.mark.parametrize("n, words", [(2, "2 copies ·"), (3, "3 copies ·")])
def test_a_cluster_card_counts_its_copies(n, words):
    dup = {"clusters": [cluster("dup1", ["f%d.py" % i for i in range(n)])],
           "stats": {}}
    assert words in plain(screen([], dup))


@pytest.mark.parametrize("n, words", [
    (0, "0 files"), (1, "1 file"), (2, "2 files")])
def test_the_inventory_delta_words_agree(n, words):
    assert "%d %s" % (n, pipeline._files(n)) == words


@pytest.mark.parametrize("n", [1, 2])
def test_the_unclosed_comment_sentence_counts_files(n):
    files = ["f%d.jsp" % i for i in range(n)]
    sentence = tables.comment_unclosed_blind_sentence(files)
    assert sentence.startswith("a block comment never closes in %d file" % n)
    assert "%d %s, so" % (n, "file" if n == 1 else "files") in sentence


@pytest.mark.parametrize("n", [1, 2])
def test_the_unclosed_string_sentence_counts_files(n):
    sentence = tables.string_unclosed_blind_sentence(
        ["f%d.jsp" % i for i in range(n)])
    assert sentence.startswith("a string never closes in %d %s, so" % (
        n, "file" if n == 1 else "files"))


@pytest.mark.parametrize("files, places, words", [
    (1, 1, "in 1 file (1 place), so"),
    (1, 2, "in 1 file (2 places), so"),
    (2, 2, "in 2 files (2 places), so"),
    (2, 3, "in 2 files (3 places), so")])
def test_the_declined_string_sentence_counts_files_and_places(files, places, words):
    lines = {"f%d.jsp" % i: [] for i in range(files)}
    names = sorted(lines)
    for i in range(places):
        lines[names[i % files]].append(i + 1)
    sentence = tables.string_reader_declined_blind_sentence(lines)
    assert words in sentence


@pytest.mark.parametrize("mins, words", [
    (1, "stamped 1 minute in the future"),
    (2, "stamped 2 minutes in the future"),
    (5, "stamped 5 minutes in the future")])
def test_a_future_stamp_counts_its_minutes(tmp_path, mins, words):
    stamp = datetime.now(timezone.utc) + timedelta(minutes=mins, seconds=30)
    (tmp_path / "feed.json").write_text(
        json.dumps({"generated_at": stamp.isoformat()}), encoding="utf-8")
    verdict = _read_one("feed.json", tmp_path, None)
    assert verdict["state"] == "stale"
    assert words in verdict["reason"]


def test_an_oversized_feed_reads_its_size_in_bytes(tmp_path):
    (tmp_path / "feed.json").write_bytes(b" " * 1_000_001)
    verdict = _read_one("feed.json", tmp_path, None)
    assert "the feed file is 1000001 bytes — over the 1000000-byte cap" in verdict["reason"]


@pytest.mark.parametrize("n, words", [(1, "1 finding"), (2, "2 findings")])
def test_the_accepted_set_title_counts_its_findings(n, words):
    findings = [{"id": "dup%d" % i, "evidence": "e", "severity": "s"}
                for i in range(n)]
    title = tasks.accepted_set_task("run1", findings, "t")["title"]
    assert title == "Accepted recommendations — run1: %s cleared for safe-merge" % words


def test_too_many_screen_tiles_name_their_count(tmp_path):
    targets = ["overview", "audits-scans", "audits-ratify", "finances",
               "library", "tasks", "permissions"]
    tiles = [{"kind": "screen", "target": t} for t in targets]
    p = tmp_path / "portal.json"
    p.write_text(json.dumps({"v": 1, "groups": [
        {"id": "g1", "label": "G1", "tiles": tiles}]}), encoding="utf-8")
    with pytest.raises(PortalError, match="7 screen tiles across all groups"):
        load_portal(p)
