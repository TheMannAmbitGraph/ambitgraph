"""ambit_map -- the stranger honesty disclosures:

  THE STRANGER CLAUSE           -- library.py's `_method_note1`.
  THE LANGUAGE-GAP SENTENCE     -- paths.language_gap + library.py's
                                     `_method_block`.
  THE NEXTJS MIDDLEWARE/NESTED-APP GAP -- detection-gated method-block
                                     clause.
  THE EXPRESS SURFACE GAP       -- detection-gated method-block clause.
  THE ORM DISCLOSURE            -- orchestrate.run_dialects' own run-derived
                                     DialectReport.orm_deps field +
                                     library.py's `_method_note_orm_disclosure`.
  THE GRAMMARLESS-TABLE DISCLOSURE -- trigger pinned verbatim: "a table
                                     record whose src unit has no parse
                                     grammar" -- paths.grammarless_table_trigger +
                                     library.py's `_method_note2` (the
                                     tables-lane disclosure area).

Real engine + real orchestrate throughout, the same `_run()` harness
test_map_paths_table.py and test_map_paths_closure.py build -- every
content-bearing assertion here is over a MapModel/DialectReport the real
loader produced, never a hand-built stand-in. The stranger clause's
genuine-enumerated pin reuses tests/fixtures/map_repo (a real repo with no
framework dependency at all -- the SAME fixture test_map_dialects.py's own
absence tests use); the Next.js gap's on-detection pin reuses
tests/fixtures/nextjs_repo; the language-gap and Express pins build tiny
bespoke tmp_path repos, since no existing fixture carries an
unknown-extension file or an Express dependency.
"""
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
# session fixtures -- real repos through the real loader
# ===========================================================================


@pytest.fixture(scope="session")
def map_repo_run(tmp_path_factory):
    return _run(MAP_REPO, tmp_path_factory.mktemp("w6_map"))


@pytest.fixture(scope="session")
def nextjs_repo_run(tmp_path_factory):
    return _run(NEXTJS_REPO, tmp_path_factory.mktemp("w6_nextjs"))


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
    return _run(_express_repo(tmp_path_factory.mktemp("w6_express_src")),
                tmp_path_factory.mktemp("w6_express_out"))


def _prisma_repo(base):
    repo = base / "repo"
    repo.mkdir(parents=True)
    _write(repo / "package.json",
           '{"name": "x", "version": "1.0.0", "dependencies": {"prisma": "^5.0.0"}}\n')
    # package.json (excluded) and schema.prisma (not a scannable extension)
    # are not enough on their own -- "inventory found no scannable files"
    # is a real engine refusal, not something detect()/probe_js_deps ever
    # sees; a genuine .js unit is what every other dependency-only
    # fixture in this file already carries (see _express_repo above).
    _write(repo / "app.js", "module.exports = {};\n")
    _write(repo / "schema.prisma", "model User {\n  id Int @id\n}\n")
    return repo


@pytest.fixture(scope="session")
def prisma_repo_run(tmp_path_factory):
    return _run(_prisma_repo(tmp_path_factory.mktemp("w6_prisma_src")),
                tmp_path_factory.mktemp("w6_prisma_out"))


# ===========================================================================
# THE STRANGER CLAUSE (three pins, each with its own failure mode)
# ===========================================================================


def test_d1_pack_display_never_falls_back_to_the_internal_name_for_a_shipped_pack():
    # the enumeration never shows an internal pack name such as
    # "express_pack" in customer text: every shipped pack has a friendly
    # name.
    for internal in ("express_pack", "fastapi_pack", "flask_pack",
                      "nextjs_pack", "supabase_pack"):
        assert reg.PACK_DISPLAY[internal] != internal


def _malformed_manifest_repo(base):
    repo = base / "repo"
    repo.mkdir(parents=True)
    # trailing commas -> invalid JSON -> deps_from_package_json's own
    # DIALECT_PACKAGE_JSON_UNREADABLE note, with every pack still seeing an
    # EMPTY dependency set (never a crash) -- a genuine 5-pack
    # all-detected-false, all-failed-false run whose report also carries
    # a note.
    _write(repo / "package.json", '{"name": "x", "dependencies": {"foo": "1.0.0",},}\n')
    _write(repo / "app.js", "module.exports = {};\n")
    return repo


# ===========================================================================
# THE LANGUAGE-GAP SET (paths.language_gap + its method-block
# sentence)
# ===========================================================================


def _gap_pin_repo(base):
    """A .go-style unknown-extension file, a css file, and a resolvable JS
    require() pair -- the go and css files carry zero records of their
    own; the IMPORTING js file does not (its own require() call is a
    record whose src is itself)."""
    repo = base / "repo"
    repo.mkdir(parents=True)
    _write(repo / "main.go", "package main\n\nfunc main() {}\n")
    _write(repo / "style.css", "body { color: red; }\n")
    _write(repo / "util.js", "module.exports = {};\n")
    _write(repo / "app.js", "const util = require('./util.js');\n")
    return repo


def _sql_css_repo(base):
    repo = base / "repo"
    repo.mkdir(parents=True)
    _write(repo / "a.css", "body { color: blue; }\n")
    # b.css: BARE, LIVE SQL-shaped text -- no comment delimiters at all.
    # Comments-only blanking blanks a css `/* */` COMMENT, so a commented
    # version of this fixture would mint nothing and could not prove this
    # pin's point; as live (uncommented) text it is left untouched, and
    # the harvest legitimately reads it as a real table fact.
    _write(repo / "b.css", "CREATE TABLE widgets (\n  id INT PRIMARY KEY\n);\n")
    return repo


def test_d2_sentence_never_claims_the_files_are_unread():
    # THE WORDING CONSTRAINT: the sentence must never say the files are
    # unread. The one template and its sentence at one and at two are pinned.
    for tmpl in (reg.LANGUAGE_GAP_SENTENCE, reg.language_gap_sentence(1, "x"),
                 reg.language_gap_sentence(2, "x")):
        for bad_word in ("unread", "not read", "never read", "cannot be read"):
            assert bad_word not in tmpl.lower()


def test_d2_sentence_pluralizes_the_file_count_with_no_bare_s_parenthetical():
    # PROPER PLURALIZATION: n=1 picks
    # the real singular form ("...from 1 file this run..."), never a bare
    # "(s)" idiom. Fails visibly if either form regresses to the "(s)"
    # shape or the wrong template is picked at the n=1 boundary.
    assert reg.language_gap_sentence(1, "x") == "No connections were read from 1 file this run: x."
    assert reg.language_gap_sentence(2, "x") == "No connections were read from 2 files this run: x."
    for n in (1, 2, 12):
        assert "(s)" not in reg.language_gap_sentence(n, "x")


def _external_import_repo(base):
    repo = base / "repo"
    repo.mkdir(parents=True)
    _write(repo / "a.js", "const x = require('lodash');\n")
    return repo


def _case_mixed_go_repo(base):
    repo = base / "repo"
    repo.mkdir(parents=True)
    _write(repo / "A.GO", "package main\n\nfunc main() {}\n")
    _write(repo / "b.go", "package main\n")
    return repo


# ===========================================================================
# THE NEXTJS MIDDLEWARE/NESTED-APP GAP (detection-gated)
# ===========================================================================


# ===========================================================================
# THE EXPRESS SURFACE GAP (detection-gated, verified against
# express_pack.py:34's own CALL_RE)
# ===========================================================================


def test_d4_express_note_matches_the_real_call_re_gap():
    # verified against express_pack.py:34 -- CALL_RE reads
    # get/post/put/delete/patch/use only; all/options/head/.route() never.
    from ambit_map.dialects import express_pack
    for verb in ("get", "post", "put", "delete", "patch", "use"):
        assert express_pack.CALL_RE.match("x.{0}(".format(verb))
    for verb in ("all", "options", "head"):
        assert express_pack.CALL_RE.match("x.{0}(".format(verb)) is None
    assert "app.all" in reg.EXPRESS_STRANGER_METHOD_NOTE
    assert "app.options" in reg.EXPRESS_STRANGER_METHOD_NOTE
    assert "app.head" in reg.EXPRESS_STRANGER_METHOD_NOTE
    assert ".route()" in reg.EXPRESS_STRANGER_METHOD_NOTE


# ===========================================================================
# THE FAILED-PACK STATE: a pack that DETECTED and then had its extract()
# raise must get PACK_FAILED_SENTENCE INSTEAD of its own Next.js or Express
# clause, and the stranger clause must stay silent over it too (a
# crashed reader is neither "tried and found nothing" nor genuine
# silence).
# ===========================================================================


def _crash_extract(*_args, **_kwargs):
    raise RuntimeError("simulated express reader crash")


# ===========================================================================
# THE ORM DISCLOSURE (run-derived: orchestrate.run_dialects
# populates DialectReport.orm_deps from contract.probe_js_deps/
# probe_py_deps' union, intersected against reg.ORM_DEPS_ENUM -- exact-name
# membership, never substring)
# ===========================================================================


# the ORM_DISCLOSURE_SENTENCE's own distinctive tail -- "is not read" alone
# is ALSO a substring of an unrelated JS-blind sentence in the
# same method block (the arrow-function/class-expression disclosure), so
# every pin below keys on this string instead.
_ORM_TAIL = "libraries touch may not appear in this map at all"


def test_d5_orm_deps_never_matches_by_substring(tmp_path):
    # EXACT-NAME membership only: a dependency merely named
    # LIKE an ORM -- never the ORM package itself -- must never trigger.
    repo = tmp_path / "repo"
    repo.mkdir()
    _write(repo / "package.json",
           '{"name": "x", "version": "1.0.0", '
           '"dependencies": {"django-rest-framework-lookalike": "^1.0.0"}}\n')
    _write(repo / "app.js", "module.exports = {};\n")
    m, d = _run(repo, tmp_path)
    assert d.orm_deps == ()


def test_d5_orm_deps_round_trips_through_the_persisted_artifact(prisma_repo_run):
    model_, dialects = prisma_repo_run
    payload = contract.report_to_json(dialects, NOW)
    back = contract.report_from_json(payload)
    assert back.orm_deps == dialects.orm_deps == ("prisma",)


def _prisma_client_repo(base):
    repo = base / "repo"
    repo.mkdir(parents=True)
    # ONLY the runtime package -- no "prisma" CLI entry at all: a genuine
    # Prisma app that never declares the CLI (hoisted to a workspace root,
    # or installed globally) still gets the ORM disclosure, because
    # ORM_DEPS_ENUM holds "@prisma/client".
    _write(repo / "package.json",
           '{"name": "x", "version": "1.0.0", '
           '"dependencies": {"@prisma/client": "^5.0.0"}}\n')
    _write(repo / "db.js", "const { PrismaClient } = require('@prisma/client');\n")
    return repo


# ===========================================================================
# THE GRAMMARLESS-TABLE DISCLOSURE (trigger pinned verbatim: "a table
# record whose src unit has no parse grammar").
#
# Comments-only blanking hides commented-out SQL
# (tests/test_map_stranger.py's pin 3.5 pins that a comment-hidden CREATE
# TABLE in .go mints NOTHING), but it never touches STRING-literal content,
# by design, for any language this map knows (a real SQL statement built
# as a string must stay visible) -- so a table record whose source file has
# no parse grammar AT ALL can still arise from live SQL sitting in a string
# literal, exactly as this section's own `_grammarless_table_on_repo`
# fixture below demonstrates (db.css's CREATE TABLE/SELECT live inside CSS
# content strings). That is the case this disclosure names: a grammarless
# source file may harbor other unmodeled constructs this engine's blanking
# does not account for, so its table facts carry a named caveat. This
# section pins the DISCLOSURE that names it.
# ===========================================================================


def _grammarless_table_on_repo(base):
    """GRAMMARLESS-TABLE ON: db.css -- a byte-for-byte mirror of
    test_map_w6_guards.py's own _grammarless_table_on_repo (same shape,
    same intent, duplicated per this file's own per-fixture convention) --
    has no symbols.py grammar and carries a live CREATE TABLE + SELECT
    inside CSS string literals, so its own table/ddl + table/read records
    exist with src="db.css", whose extension has no parse grammar.

    .css is admitted by ENGINE_DEFAULT_INCLUDE_EXT and carries
    preserve_strings, so SQL inside a CSS string survives comments-only
    blanking and mints -- the exact mechanism this disclosure names. The
    fixture uses an extension that stays grammarless: one that can gain a
    grammar (as .kt/.kts can) would stop exercising this disclosure the
    day it does.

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


def _grammarless_table_off_repo(base):
    """OFF: the identical SQL, moved into schema.sql -- ".sql" IS a
    _LANG_FOR_EXT key, so this table record's src DOES
    have a parse grammar -- and plain.go carries no SQL at all (mints no
    table record of its own). Every table record's src has a grammar: the
    trigger does not fire."""
    repo = base / "repo"
    repo.mkdir(parents=True)
    _write(repo / "schema.sql",
           "CREATE TABLE widgets (\n"
           "\tid INTEGER PRIMARY KEY,\n"
           "\tname TEXT\n"
           ");\n\n"
           "SELECT id, name FROM widgets WHERE id = 1;\n")
    _write(repo / "plain.go",
           "package main\n\n"
           "func main() {}\n")
    return repo


@pytest.fixture(scope="session")
def grammarless_table_on_repo_run(tmp_path_factory):
    return _run(_grammarless_table_on_repo(tmp_path_factory.mktemp("w6_gton_src")),
                tmp_path_factory.mktemp("w6_gton_out"))


@pytest.fixture(scope="session")
def grammarless_table_off_repo_run(tmp_path_factory):
    return _run(_grammarless_table_off_repo(tmp_path_factory.mktemp("w6_gtoff_src")),
                tmp_path_factory.mktemp("w6_gtoff_out"))

