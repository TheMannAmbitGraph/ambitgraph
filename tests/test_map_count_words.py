"""Every text the map package prints beside a count reads that count's number.

A count of exactly one reads the noun, its verb and its pronoun in the
singular; every other count, zero included, reads the plural, and no `(s)`
hedge reaches a reader. The pins below call the product function that returns
the finished text -- the label, the sentence, the printed line -- and assert on
those words, at zero, one and two.

The labels pinned first were already right at every count; their pins hold
today's text at 0, 1 and 2, so routing the choice through registry.count_word
is proven to change no word.

The texts pinned after them read wrongly at one ("1 lines", "1 file point at
it", "1 minutes") or carried a `(s)` hedge to the reader at every count; their
pins assert the singular at one and the plural, with no hedge, at 0 and 2.
"""
import subprocess

import pytest

from ambit_map import daemon
from ambit_map import orchestrate as orch
from ambit_map import registry as reg
from ambit_map import serve as srv


# ------------------------------------------------- labels already right at one

@pytest.mark.parametrize("count,expected", [
    (0, "src/app — 0 files"), (1, "src/app — 1 file"), (2, "src/app — 2 files")])
def test_the_family_group_label_reads_its_count(count, expected):
    assert reg.fam_group_label("src/app", count) == expected


@pytest.mark.parametrize("count,units,functions", [
    (0, "0 files", "0 functions"), (1, "1 file", "1 function"), (2, "2 files", "2 functions")])
def test_the_family_folder_tags_read_their_count(count, units, functions):
    assert reg.fam_dir_tag_units(count) == units
    assert reg.fam_dir_tag_fns(count) == functions


@pytest.mark.parametrize("count,noun", [(0, "0 files"), (1, "1 file"), (2, "2 files")])
def test_the_table_page_panel_labels_read_their_count(count, noun):
    assert reg.tbl_readers_label(count) == "Readers — " + noun
    assert reg.tbl_writers_label(count) == "Writers — " + noun
    assert reg.tbl_client_api_label(count) == "Referenced through the client API — " + noun


@pytest.mark.parametrize("count,noun", [(0, "0 files"), (1, "1 file"), (2, "2 files")])
def test_the_language_gap_sentence_reads_its_count(count, noun):
    assert reg.language_gap_sentence(count, "x") == (
        "No connections were read from " + noun + " this run: x.")


@pytest.mark.parametrize("limit", [0, 2, srv.MAX_PARAM_CHARS])
def test_the_too_long_page_reads_its_limit(limit, monkeypatch):
    monkeypatch.setattr(srv, "MAX_PARAM_CHARS", limit)
    assert srv._too_long_page(None, None) == (
        "That address is too long to read\n\n"
        "One value in that address is longer than %d characters. "
        "Nothing was read and nothing was rendered — a link that long is "
        "not one this map wrote, so it is refused rather than guessed at." % limit)


# ------------------------------------------------- texts that read wrongly at one

@pytest.mark.parametrize("count,sites", [(0, "0 sites"), (1, "1 site"), (2, "2 sites")])
def test_the_calls_sentence_reads_its_site_count(count, sites):
    assert reg.sentence("calls", A="a", B="b", n=count) == (
        "a calls b at " + sites + " — a static name binding, not a traced call.")


def test_a_one_line_file_story_reads_one_line():
    assert reg.unit_story("one.py", "py", 1, 0, 0, 0, 0) == (
        "one.py — py, 1 line; the scan could name no functions or classes in it.")
    assert reg.unit_story("one", "", 1, 0, 0, 0, 0) == (
        "one — 1 line; the scan could name no functions or classes in it.")


def test_a_story_of_ones_reads_every_clause_in_the_singular():
    assert reg.unit_story("m.py", "py", 2, 1, 1, 1, 1, other=1) == (
        "m.py — py, 2 lines; the scan read 1 function and 1 class and 1 other "
        "named symbol; touches 1 table; 1 file points at it.")


def test_a_story_of_twos_reads_every_clause_in_the_plural_with_no_hedge():
    assert reg.unit_story("m.py", "py", 2, 2, 2, 2, 2, other=2) == (
        "m.py — py, 2 lines; the scan read 2 functions and 2 classes and 2 other "
        "named symbols; touches 2 tables; 2 files point at it.")


def test_a_story_reads_a_callers_own_class_word_by_its_count():
    one = reg.unit_story("c.c", "c", 3, 0, 1, 0, 0, class_word="{n} type(s)")
    two = reg.unit_story("c.c", "c", 3, 0, 2, 0, 0, class_word="{n} type(s)")
    assert one == "c.c — c, 3 lines; the scan read 1 type."
    assert two == "c.c — c, 3 lines; the scan read 2 types."


@pytest.mark.parametrize("now,age", [
    ("2026-08-24T00:01:00Z", "1 minute"), ("2026-08-24T00:02:00Z", "2 minutes"),
    ("2026-08-24T01:00:00Z", "1 hour"), ("2026-08-24T02:00:00Z", "2 hours"),
    ("2026-08-26T00:00:00Z", "2 days")])
def test_the_code_age_reads_its_count(now, age):
    assert reg.age_phrase("2026-08-24T00:00:00Z", now) == (
        "ok", "code read " + age + " ago — the map rebuilds when your files change.")
    assert reg.age_only("2026-08-24T00:00:00Z", now) == ("ok", age)


@pytest.mark.parametrize("n,m,expected", [
    (1, 1, "1 Supabase table referenced in code, all validated against this repo's "
           "migrations; this map never connects to your cloud."),
    (1, 0, "1 Supabase table referenced in code, 0 defined in this repo — the rest live "
           "only in your dashboard; this map never connects to your cloud."),
    (2, 1, "2 Supabase tables referenced in code, 1 defined in this repo — the rest live "
           "only in your dashboard; this map never connects to your cloud."),
    (0, 0, "0 Supabase tables referenced in code, all validated against this repo's "
           "migrations; this map never connects to your cloud.")])
def test_the_supabase_summary_reads_its_table_count(n, m, expected):
    assert reg.supabase_summary(n, m) == expected


def test_the_stranger_clause_reads_one_framework_reader_in_the_singular():
    assert reg.stranger_clause(1, "Express") == (
        "The 1 framework reader this map carries was tried — Express — "
        "and it recognised nothing here.")


def test_the_stranger_clause_reads_two_framework_readers_as_it_always_has():
    assert reg.stranger_clause(2, "Express, Flask") == (
        "All 2 framework readers this map carries were tried — Express, Flask — "
        "and none of them recognised anything here.")


@pytest.mark.parametrize("count,files", [(1, "1 file"), (2, "2 files")])
def test_the_size_envelope_bound_reads_its_file_count(count, files):
    assert reg.size_envelope_bound(count, 1, "3.0") == (
        "size envelope — this repository has " + files + "; the map is timed "
        "for about 1: it took 3.0s.")


@pytest.mark.parametrize("minutes,span", [(1, "1 minute"), (2, "2 minutes")])
def test_the_daemon_open_line_reads_its_idle_span(minutes, span):
    line = daemon.open_line("http://127.0.0.1:1/", "repo", "ambit map", minutes, "")
    assert "it stops on its own " + span + " after the last page is closed" in line


@pytest.mark.parametrize("minutes,span", [(1, "1 minute"), (2, "2 minutes")])
def test_the_daemon_status_line_reads_its_idle_span(minutes, span, tmp_path):
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    (out_dir / daemon.SERVE_FILENAME).write_text(
        '{"v": 1, "pid": 1, "port": 5, "repo": "r", "token": "tok"}', encoding="utf-8")
    rc, msg = daemon.status(out_dir, "r", pid_checker=lambda pid: True,
                            prober=lambda p, t, fresh=False: {
                                "repo": "r", "pid": 1, "last_request_age_s": 3,
                                "idle_minutes": minutes, "fingerprint": "abc123"})
    assert rc == 0
    assert ", idle 3s of " + span + ", tree abc123," in msg


def _repo_of(tmp_path, count):
    repo = tmp_path / "repo"
    repo.mkdir()
    for index in range(count):
        (repo / ("m%d.py" % index)).write_text("x = 1\n", encoding="utf-8")
    return orch.plan(str(repo), out=str(tmp_path / "out"))


@pytest.mark.parametrize("count,files", [(1, "1 file"), (2, "2 files")])
def test_the_envelope_warning_reads_its_file_count(count, files, tmp_path, monkeypatch, capsys):
    plan = _repo_of(tmp_path, count)
    monkeypatch.setattr(orch, "ENVELOPE_FILES", 0)

    def refuse(*args, **kwargs):
        raise AssertionError("the warning prints before the engine is spawned")

    monkeypatch.setattr(orch.subprocess, "run", refuse)
    with pytest.raises(AssertionError):
        orch.run_scan(plan)
    assert capsys.readouterr().out.startswith(files + " — above the ~0 this map is timed for;")


@pytest.mark.parametrize("envelope,count,clause", [
    (100, 1, "this repository has 1 file;"),
    (100, 2, "this repository has 2 files;"),
    (0, 1, "this repository has 1 file and the map is timed for about 0 of them;"),
    (0, 2, "this repository has 2 files and the map is timed for about 0 of them;")])
def test_the_budget_stop_reads_its_file_count(envelope, count, clause, tmp_path, monkeypatch):
    plan = _repo_of(tmp_path, count)
    monkeypatch.setattr(orch, "ENVELOPE_FILES", envelope)

    def outrun(argv, **kwargs):
        raise subprocess.TimeoutExpired(argv, kwargs.get("timeout"))

    monkeypatch.setattr(orch.subprocess, "run", outrun)
    with pytest.raises(orch.ScanFailed) as caught:
        orch.run_scan(plan, timeout=0.01)
    assert " — " + clause + " scope the scan with --config" in str(caught.value)


@pytest.mark.parametrize("cut,tail", [
    (1, " · +1 file in 1 more extension"), (2, " · +2 files in 2 more extensions")])
def test_the_census_reads_its_residual_counts(cut, tail):
    paths = ["a.py", "b.js", "c.ts", "d.jsp", "e.sql", "f.md"][:4 + cut]
    files, text = orch._rank_extensions(paths)
    assert files == 4 + cut
    assert text.endswith(tail)
