"""A count of exactly one reads in the singular on the ratification screen, the
accepted-set task, the table-index reconcile error and the feed verdict; every
other count, zero included, keeps its plural. The tests read the finished
text the product functions return, never the source."""
import re
from datetime import datetime, timedelta, timezone

import pytest

from ambitgraph import report, tables, tasks
from ambitgraph.feeds import _read_one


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


def draft(units=(), families=(), stats=None):
    return {"repo": "C:/fake/repo", "engine": "ambitgraph 0.1.0",
            "units": list(units), "families": list(families),
            "stats": stats if stats is not None else {}}


def cluster(cid, files):
    """A duplicate cluster whose members sit at distinct files, so it is a real one."""
    members = [{"anchor": "%s::f" % f, "file": f, "line": 1, "drift": 0.0}
               for f in files]
    return {"id": cid, "size": len(members), "medoid": members[0]["anchor"],
            "mean_similarity": 0.9, "mean_drift": 0.1, "members": members}


def chips(html):
    """The (value, label text) pairs of the stat chips."""
    return [(v, plain(label).strip())
            for v, label in re.findall(
                r'<div class="chip"><b>(.*?)</b><span>(.*?)</span></div>', html)]


def noun(n, one, many):
    return one if n == 1 else many


@pytest.mark.parametrize("n", [0, 1, 2])
def test_each_stat_chip_label_agrees_with_its_count(n):
    stats = {"units": n, "families": n,
             "roles": {"structure_owner": n, "filler": n}}
    got = dict((label, v) for v, label in chips(
        report.ratify_screen(draft(stats=stats), {"clusters": []})))
    assert got[noun(n, "unit", "units")] == str(n)
    assert got[noun(n, "structural family", "structural families")] == str(n)
    assert got[noun(n, "structure owner", "structure owners")] == str(n)
    assert got[noun(n, "filler", "fillers")] == str(n)


@pytest.mark.parametrize("n", [0, 1, 2])
def test_the_remainder_chip_agrees_with_its_count(n):
    stats = {"units": n + 2, "roles": {"structure_owner": 1, "filler": 1}}
    got = dict((label, v) for v, label in chips(
        report.ratify_screen(draft(stats=stats), {"clusters": []})))
    assert got[noun(n, "other role", "other roles")] == str(n)


@pytest.mark.parametrize("n", [0, 1, 2])
def test_the_duplicate_cluster_chip_agrees_with_its_count(n):
    dup = {"clusters": [cluster("dup%d" % i, ["a%d.py" % i, "b%d.py" % i])
                        for i in range(n)], "stats": {}}
    got = dict((label, v) for v, label in chips(
        report.ratify_screen(draft(stats={"units": 1}), dup)))
    assert got[noun(n, "duplicate cluster", "duplicate clusters")] == str(n)


@pytest.mark.parametrize("total, flagged, words", [
    (0, 0, "0 of 0 units need a human ruling"),
    (1, 0, "0 of 1 unit need a human ruling"),
    (1, 1, "1 of 1 unit needs a human ruling"),
    (2, 1, "1 of 2 units needs a human ruling"),
    (5, 1, "1 of 5 units needs a human ruling"),
    (5, 2, "2 of 5 units need a human ruling"),
])
def test_the_queue_bar_names_the_whole_set_and_its_verb_agrees_with_the_flagged_part(
        total, flagged, words):
    """The noun counts every unit and the verb agrees with the units flagged, its subject."""
    units = [unit("f%d.py::u" % i, queued=i < flagged) for i in range(total)]
    assert words in plain(report.ratify_screen(draft(units), {"clusters": []}))


@pytest.mark.parametrize("n, words", [
    (1, "(1 unit)."), (2, "(2 units)."), (3, "(3 units).")])
def test_the_family_example_in_the_explainer_counts_its_units(n, words):
    members = ["f%d.py::u" % i for i in range(n)]
    html = report.ratify_screen(
        draft([unit(members[0])], [{"name": "tiles", "members": members}]),
        {"clusters": []})
    assert words in plain(html)


@pytest.mark.parametrize("size, words", [
    (1, "1 near-identical copy; the other"),
    (2, "2 near-identical copies; the other"),
    (3, "3 near-identical copies; the other")])
def test_the_discuss_prompt_counts_the_copies(size, words):
    c = cluster("dup1", ["a.py", "b.py"])
    c["size"] = size
    q = {"anchor": "a.py::f", "why": "w"}
    assert words in report._discuss_prompt(q, None, c)


@pytest.mark.parametrize("size, words", [
    (1, "(1 copy; the others"),
    (2, "(2 copies; the others"),
    (3, "(3 copies; the others")])
def test_the_question_card_counts_the_copies(size, words):
    c = cluster("dup1", ["a.py", "b.py"])
    c["size"] = size
    q = {"anchor": "a.py::f", "why": "w", "hint": "h", "evidence": "e"}
    assert words in plain(report._qcard(1, q, None, c, ""))


@pytest.mark.parametrize("n, words", [
    (1, "1 unit</span>"), (2, "2 units</span>"), (7, "7 units</span>")])
def test_a_bulk_group_counts_its_units(n, words):
    units = [unit("f%d.py::u" % i) for i in range(n)]
    html = report.ratify_screen(draft(units), {"clusters": []})
    assert '<span class="count">' + words in html


@pytest.mark.parametrize("snippets, words", [
    (1, "among 1 fingerprinted unit "),
    (2, "among 2 fingerprinted units "),
    (0, "among 0 fingerprinted units ")])
def test_the_duplicate_appendix_counts_fingerprinted_units(snippets, words):
    dup = {"clusters": [cluster("dup1", ["a.py", "b.py"])],
           "stats": {"units_with_snippets": snippets}}
    assert words in plain(report.ratify_screen(draft(), dup))


@pytest.mark.parametrize("n, words", [
    (1, "in 1 near-duplicate cluster "),
    (2, "in 2 near-duplicate clusters ")])
def test_the_duplicate_appendix_counts_its_clusters(n, words):
    dup = {"clusters": [cluster("dup%d" % i, ["a%d.py" % i, "b%d.py" % i])
                        for i in range(n)],
           "stats": {"units_with_snippets": 4}}
    assert words in plain(report.ratify_screen(draft(), dup))


@pytest.mark.parametrize("n, words", [
    (1, "1 finding cleared for safe-merge"),
    (2, "2 findings cleared for safe-merge"),
    (0, "0 findings cleared for safe-merge")])
def test_the_accepted_set_title_counts_findings(n, words):
    findings = [{"id": "dup%d" % i, "evidence": "e", "severity": "s"}
                for i in range(n)]
    assert words in tasks.accepted_set_task("run1", findings, "t")["title"]


@pytest.mark.parametrize("n, words", [
    (1, "1 duplicate-cluster finding is now ratified and unmerged."),
    (2, "2 duplicate-cluster findings are now ratified and unmerged."),
    (0, "0 duplicate-cluster findings are now ratified and unmerged.")])
def test_the_accepted_set_summary_agrees_noun_and_verb(n, words):
    findings = [{"id": "dup%d" % i, "evidence": "e", "severity": "s"}
                for i in range(n)]
    assert words in tasks.accepted_set_task("run1", findings, "t")["summary"]


@pytest.mark.parametrize("n, words", [
    (1, "(1 task present)"), (2, "(2 tasks present)"), (0, "(0 tasks present)")])
def test_the_missing_task_error_counts_the_tasks(n, words):
    manifest = {"tasks": [{"id": "task-%03d" % i} for i in range(n)]}
    with pytest.raises(ValueError) as caught:
        tasks.mark_done(manifest, "task-999", "t")
    assert words in str(caught.value)


@pytest.mark.parametrize("n, words", [
    (1, "table_index has 1 entry"), (2, "table_index has 2 entries"),
    (0, "table_index has 0 entries")])
def test_the_table_totals_error_counts_the_entries(n, words):
    index = {"t%d" % i: {} for i in range(n)}
    with pytest.raises(ValueError) as caught:
        tables.reconcile_table_totals(n + 5, index)
    assert words in str(caught.value)


@pytest.mark.parametrize("minutes, words", [
    (1, "generated 1 minute ago"), (2, "generated 2 minutes ago"),
    (0, "generated 0 minutes ago")])
def test_a_stale_feed_reads_its_age_in_the_right_number(tmp_path, minutes, words):
    stamp = datetime.now(timezone.utc) - timedelta(minutes=minutes, seconds=20)
    feed = tmp_path / "feed.json"
    feed.write_text('{"generated_at": "%s"}' % stamp.isoformat(), encoding="utf-8")
    verdict = _read_one("feed.json", tmp_path, 0.0)
    assert verdict["state"] == "stale"
    assert words in verdict["reason"]
