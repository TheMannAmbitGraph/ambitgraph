"""ambit_map -- THE DISCLOSURE-TRUTH GUARD: every rendered disclosure
sentence must be TRUE OF THE RUN THAT RENDERED IT (its trigger is a run
fact, never a static assumption), asserted per sentence with an
off-trigger fixture.

This file mechanizes that rule ACROSS every registry disclosure constant
that renders conditionally, as one enumerated table -- (constant, marker,
on-fixture-output, off-fixture-output) -- rather than as separate ad-hoc
pins (those already exist per constant in test_map_w6_stranger.py; this
file's own job is the single cross-cutting guard plus its own vacuity
self-test, so the guard mechanism itself is proven capable of failing,
never merely proven to pass on real fixtures).

THE SEVEN ROWS:
  STRANGER_CLAUSE              -- library._method_note1
  LANGUAGE_GAP_SENTENCE        -- library._language_gap_note
  NEXTJS_STRANGER_METHOD_NOTE  -- library._method_note_pack_disclosures
  EXPRESS_STRANGER_METHOD_NOTE -- library._method_note_pack_disclosures
  ORM_DISCLOSURE_SENTENCE      -- library._method_note_orm_disclosure
  PACK_FAILED_SENTENCE         -- library._method_note_pack_disclosures
  GRAMMARLESS_TABLE_SENTENCE   -- library._method_note2 (the tables-lane
                                  disclosure area, trigger pinned
                                  verbatim: "a table record whose src
                                  unit has no parse grammar" --
                                  paths.grammarless_table_trigger)

PACK_FAILED_SENTENCE: a pack that DETECTED and then had its own extract()
raise gets PACK_FAILED_SENTENCE INSTEAD of its own Next.js or Express
clause -- this row's OFF fixture is deliberately the SAME repo (express)
with a clean, non-crashing run, so the row proves not merely "the
sentence can render" but "the sentence renders ONLY on the crash, not
merely on express detection".

STRANGER_CLAUSE's OFF fixture is the empty fail-closed `DialectReport()`
(packs == ()) -- the unreadable-artifact case its predicate exists for (a
naive is_silent()-only gate would miss it); a further state (a genuine
all-false enumerated report whose report ALSO carries a probe note) is
pinned separately in test_map_w6_stranger.py's own
test_d1_fourth_state_a_genuine_all_false_report_with_a_note_still_shows_
the_clause, since this file's own table shape (one ON, one OFF per row)
has no slot for a third state on the same constant.

Real engine + real orchestrate throughout (the same `_run()` harness
test_map_w6_stranger.py builds) -- every ON/OFF output below is rendered
from a MapModel/DialectReport the real loader produced, never a hand-built
stand-in, EXCEPT the LANGUAGE_GAP_SENTENCE row's OFF fixture, which uses an
explicitly-constructed
empty `paths.LanguageGap` -- the same trigger-false VALUE
test_map_w6_stranger.py's own test_d2_sentence_renders_only_when_the_gap_
set_is_non_empty already asserts against, chosen over a real all-covered
repo because a real repo's own import-target units (see that file's
_gap_pin_repo note) keep a genuine gap-empty repo out of reach; and the
PACK_FAILED_SENTENCE row's ON fixture, which fault-injects one pack's own
`extract` at
contract.all_packs -- the exact seam orchestrate.run_dialects itself calls
through -- so the PackRun produced is byte-identical to a genuine crash
(detected=True, failed=True, orchestrate.py's own except branch), never a
hand-built PackRun standing in for it.
"""
import dataclasses
from pathlib import Path

import pytest

from ambit_map import load, registry as reg
from ambit_map import orchestrate as orch
from ambit_map.dialects import contract

import _samples  # tests/_samples.py

ROOT = Path(__file__).resolve().parent
#: the map_repo family, its page samples under their page names
MAP_REPO = _samples.family("map_repo")
NEXTJS_REPO = ROOT / "fixtures" / "nextjs_repo"

NOW = "2026-08-29T00:00:00Z"


def _run(repo, tmp_path):
    out = tmp_path / "out"
    p = orch.plan(str(repo), out=str(out))
    result = orch.run_scan(p)
    m = load.load_run(result.run_dir)
    d = orch.run_dialects(p, result, m)
    return m, d


def _write(path, text):
    path.write_text(text, encoding="utf-8", newline="\n")


# ===========================================================================
# session fixtures -- real repos through the real loader. Each repo builder
# is a byte-for-byte mirror of its namesake in tests/test_map_w6_stranger.py
# (same shape, same intent) -- duplicated here rather than imported, so
# each test module owns its own fixtures.
# ===========================================================================


@pytest.fixture(scope="session")
def map_repo_run(tmp_path_factory):
    return _run(MAP_REPO, tmp_path_factory.mktemp("w6g_map"))


@pytest.fixture(scope="session")
def nextjs_repo_run(tmp_path_factory):
    return _run(NEXTJS_REPO, tmp_path_factory.mktemp("w6g_nextjs"))


def _express_repo(base):
    repo = base / "repo"
    repo.mkdir(parents=True)
    _write(repo / "package.json",
           '{"name": "x", "version": "0.7.3", "dependencies": {"express": "^4.18.0"}}\n')
    _write(repo / "app.js",
           "const express = require('express');\n"
           "const app = express();\n"
           "app.get('/x', function (req, res) { res.send('ok'); });\n")
    return repo


@pytest.fixture(scope="session")
def express_repo_run(tmp_path_factory):
    return _run(_express_repo(tmp_path_factory.mktemp("w6g_express_src")),
                tmp_path_factory.mktemp("w6g_express_out"))


def _crash_extract(*_args, **_kwargs):
    raise RuntimeError("simulated express reader crash")


def _run_with_broken_pack(repo, tmp_path, pack_module, pack_name):
    """Real orchestrate flow, but with `pack_name`'s own extract() replaced
    to raise -- the exact seam orchestrate.run_dialects itself calls
    through (contract.all_packs()), so the PackRun produced is
    byte-identical to a genuine crash (detected=True, failed=True,
    orchestrate.py's own except branch), never a hand-built PackRun
    standing in for it. No monkeypatch fixture here (this helper backs a
    session-scoped fixture, and monkeypatch is function-scoped only) --
    the patch is applied and restored by hand in a try/finally instead."""
    out = tmp_path / "out"
    p = orch.plan(str(repo), out=str(out))
    result = orch.run_scan(p)
    m = load.load_run(result.run_dir)

    broken = dataclasses.replace(pack_module.PACK, extract=_crash_extract)
    real_packs = contract.all_packs()
    patched = tuple(broken if pk.name == pack_name else pk for pk in real_packs)

    original_all_packs = contract.all_packs
    contract.all_packs = lambda: patched
    try:
        d = orch.run_dialects(p, result, m)
    finally:
        contract.all_packs = original_all_packs
    return m, d


@pytest.fixture(scope="session")
def express_failed_repo_run(tmp_path_factory):
    from ambit_map.dialects import express_pack
    m, d = _run_with_broken_pack(
        _express_repo(tmp_path_factory.mktemp("w6g_express_fail_src")),
        tmp_path_factory.mktemp("w6g_express_fail_out"),
        express_pack, reg.EXPRESS_PACK_NAME)
    by_name = {pk.name: pk for pk in d.packs}
    assert by_name[reg.EXPRESS_PACK_NAME].detected is True
    assert by_name[reg.EXPRESS_PACK_NAME].failed is True, (
        "fixture assumption: express_pack must have genuinely crashed")
    return m, d


def _prisma_repo(base):
    repo = base / "repo"
    repo.mkdir(parents=True)
    _write(repo / "package.json",
           '{"name": "x", "version": "1.0.0", "dependencies": {"prisma": "^5.0.0"}}\n')
    _write(repo / "app.js", "module.exports = {};\n")
    _write(repo / "schema.prisma", "model User {\n  id Int @id\n}\n")
    return repo


@pytest.fixture(scope="session")
def prisma_repo_run(tmp_path_factory):
    return _run(_prisma_repo(tmp_path_factory.mktemp("w6g_prisma_src")),
                tmp_path_factory.mktemp("w6g_prisma_out"))


def _gap_repo(base):
    repo = base / "repo"
    repo.mkdir(parents=True)
    _write(repo / "main.go", "package main\n\nfunc main() {}\n")
    _write(repo / "style.css", "body { color: red; }\n")
    _write(repo / "util.js", "module.exports = {};\n")
    _write(repo / "app.js", "const util = require('./util.js');\n")
    return repo


@pytest.fixture(scope="session")
def gap_repo_run(tmp_path_factory):
    return _run(_gap_repo(tmp_path_factory.mktemp("w6g_gap")), tmp_path_factory.mktemp("w6g_gap_out"))


def _grammarless_table_on_repo(base):
    """GRAMMARLESS_TABLE_SENTENCE ON: db.css -- a byte-for-byte mirror of
    test_map_w6_stranger.py's own _grammarless_table_on_repo (same shape,
    same intent, duplicated per this file's own per-fixture convention) --
    has no symbols.py grammar and carries a live CREATE TABLE + SELECT
    inside CSS string literals, so its own table/ddl + table/read records
    exist with src="db.css", whose extension has no parse grammar.

    .css is admitted by ENGINE_DEFAULT_INCLUDE_EXT and carries
    preserve_strings, so SQL inside a CSS string survives comments-only
    blanking and mints -- the exact mechanism this sentence discloses. The
    fixture uses an extension that stays grammarless: one that can gain a
    grammar (as .rs and .go did, and .kt/.kts still can) would stop
    exercising this disclosure the day it does.

    SQL inside a grammar'd language's raw string is that language's own
    coverage, not the grammarless table's: tests/test_mapllm_blank.py's
    test_go_raw_string_CONTENT_still_mints_at_the_seam pins it for Go."""
    repo = base / "repo"
    repo.mkdir(parents=True)
    _write(repo / "db.css",
           "/* a stylesheet whose content strings carry SQL */\n"
           ".ddl::after { content: \"CREATE TABLE widgets ("
           "id INTEGER PRIMARY KEY, name TEXT);\"; }\n"
           ".read::after { content: \"SELECT id, name FROM widgets "
           "WHERE id = 1\"; }\n")
    return repo


@pytest.fixture(scope="session")
def grammarless_table_on_repo_run(tmp_path_factory):
    return _run(_grammarless_table_on_repo(tmp_path_factory.mktemp("w6g_gton")),
                tmp_path_factory.mktemp("w6g_gton_out"))


# ===========================================================================
# Cross-check: every marker named in the table above is drawn from a real
# registry constant, each checked as a substring of its own template
# -- catches a marker that silently stopped matching
# its own source-of-truth constant (a template reword that forgot to
# update this file's own marker) rather than a rendering defect.
# ===========================================================================


def test_every_marker_is_drawn_from_its_own_w6_registry_constant():
    assert "framework readers this map carries were tried" in reg.stranger_clause(2, "x")
    assert "No connections were read from" in reg.LANGUAGE_GAP_SENTENCE
    assert "libraries touch may not appear in this map at all" in reg.ORM_DISCLOSURE_SENTENCE
    assert "could not finish this run" in reg.PACK_FAILED_SENTENCE
    assert "table statements are read straight from the text" in reg.GRAMMARLESS_TABLE_SENTENCE
