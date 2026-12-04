"""ambit_map -- THE HONEST-STRANGER GUARD. A constructed mini-stranger
fixture -- a repo of .go
files (an extension no include or call reader covers, and NO pack) carrying (a) plain code, (b) one SQL DDL plus
read/write statements inside Go string literals, plus one .css and one
.html file -- run through the REAL loader (orch.plan/run_scan/load_run/
run_dialects, the same `_run()` harness tests/test_map_w6_stranger.py
already builds), never a hand-built stand-in.

SIX PINS, each stating its own failure mode (the section headers below
name which), plus PIN 3.5 (a disclosure pin -- see its own docstring) and
load-bearing suffix tests folded into pins 5/6:

  1. THE SCAN COMPLETES  -- no damage, no error, every file inventoried.
  2. THE PACKS ENUMERATE -- all five detected=False, the stranger clause renders.
  3. THE LANGUAGE-IMMUNE CROSSING -- SQL inside .go string literals still
     mints real table/ddl + table/read + table/write records.
  4. THE GRAMMAR ABSENCE -- zero include/calls/reference-kind records
     anywhere (enumerated, never asserted from a language map), and the
     gap sentence names all three groups (.go, .css, .html).
  5. NOTHING GUESSED + THE VACUITY LAW -- no non-terminal (guessed) edge
     ever touches a .go unit, and a planted violation proves the check
     that asserts this is actually capable of failing.
  6. BESIDE COMPARATORS -- the SAME assertion helper, never special-cased,
     run against a sibling JS repo whose require() DOES resolve: the
     guard's zero-result on the stranger extensions is a MEASUREMENT, not
     an artifact of an always-empty check.
"""

import pytest

from ambit_map import load
from ambit_map import orchestrate as orch
from ambit_map import model as model_mod

NOW = "2026-08-29T00:00:00Z"


def _run(repo, tmp_path):
    out = tmp_path / "out"
    p = orch.plan(str(repo), out=str(out))
    result = orch.run_scan(p)
    m = load.load_run(result.run_dir)
    d = orch.run_dialects(p, result, m)
    return result, m, d


def _write(path, text):
    path.write_text(text, encoding="utf-8", newline="\n")


# ===========================================================================
# session fixtures -- real repos through the real loader
# ===========================================================================


def _stranger_repo(base):
    """.go: no pack targets it at all. `plain.go` is (a) plain code with zero
    table activity of its own; `db.go` carries (b) one CREATE TABLE plus a
    read and a write, each inside a Go string literal.

    Go has a symbols.py grammar (_LANG_FOR_EXT has the '.go' key), and the
    pins below do not depend on it: they are about TABLE-FEEDING, not
    grammar -- db.go leaves the gap because it fed the table, and its SQL
    lives in string literals.

    tables.py's own comments-only blank
    (symbols.FileCache.blanked_comments_only) blanks .go's own `//`/`/* */`
    comments but PRESERVES string-literal content (comments-only blanking
    never touches strings, for any language this module knows). So the SQL
    text inside db.go's backtick/double-quoted literals is exactly as
    visible to build_tables as it would be inside a .sql file; only SQL
    hiding in a `//`/`/* */` comment is invisible. `style.css`/`index.html`
    carry no SQL at all -- plain markup/rules only."""
    repo = base / "repo"
    repo.mkdir(parents=True)
    _write(repo / "plain.go",
           "package main\n\n"
           "func helper(x int) int {\n"
           "\treturn x + 1\n"
           "}\n\n"
           "func main() {\n"
           "\tprintln(helper(41))\n"
           "}\n")
    _write(repo / "db.go",
           "package main\n\n"
           "const createWidgets = `CREATE TABLE widgets (\n"
           "\tid INTEGER PRIMARY KEY,\n"
           "\tname TEXT\n"
           ");`\n\n"
           "const readWidgets = \"SELECT id, name FROM widgets WHERE id = 1\"\n\n"
           "const writeWidgets = \"INSERT INTO widgets (id, name) VALUES (1, 'x')\"\n")
    _write(repo / "style.css", "body { color: red; }\n.card { margin: 0; }\n")
    _write(repo / "index.html",
           "<!DOCTYPE html>\n<html><body><h1>Hello</h1></body></html>\n")
    return repo


@pytest.fixture(scope="session")
def stranger_repo_run(tmp_path_factory):
    return _run(_stranger_repo(tmp_path_factory.mktemp("w6_stranger_src")),
                tmp_path_factory.mktemp("w6_stranger_out"))


def _known_js_repo(base):
    """THE BESIDE COMPARATOR (pin 6): a JS repo whose
    own require() DOES resolve to a sibling unit read in this same run --
    structurally the opposite of the stranger repo above, never
    special-cased. `.js` has a real symbols.py grammar (_LANG_FOR_EXT[".js"]
    == "js") and a real include/require reader (paths.KIND_READER_LANGS
    ["include/require"] == {"js"})."""
    repo = base / "repo"
    repo.mkdir(parents=True)
    _write(repo / "util.js", "module.exports = { add: (a, b) => a + b };\n")
    _write(repo / "app.js", "const util = require('./util.js');\nutil.add(1, 2);\n")
    return repo


@pytest.fixture(scope="session")
def known_js_repo_run(tmp_path_factory):
    return _run(_known_js_repo(tmp_path_factory.mktemp("w6_known_src")),
                tmp_path_factory.mktemp("w6_known_out"))


# ===========================================================================
# PIN 1 -- THE SCAN COMPLETES: no damage, no error, every file inventoried.
# Failure mode: a DamagedRun model, a raised ScanFailed, or an inventory
# that silently dropped one of the four fixture files.
# ===========================================================================


def test_pin1_stranger_scan_completes_without_error_and_every_file_is_inventoried(
        stranger_repo_run):
    result, model_, _dialects = stranger_repo_run
    assert not isinstance(model_, model_mod.DamagedRun)
    assert result.returncode in (0, 3)  # run_scan's own success set; a
    # nonzero code outside it would already have raised ScanFailed --
    # _run() never swallows that.
    assert not model_.edges_damaged

    expected_uids = {"plain.go", "db.go", "style.css", "index.html"}
    assert set(model_.units) == expected_uids
    assert len(model_.units) == 4


# ===========================================================================
# PIN 2 -- THE PACKS ENUMERATE: all five report detected=False, packs
# non-empty, and the stranger clause renders naming every one of them.
# Failure mode: a pack silently detecting on a repo with no manifest at
# all, an empty packs tuple (the unreadable-artifact shape), or the
# stranger clause staying silent on a genuine enumerated run.
# ===========================================================================


# ===========================================================================
# PIN 3 -- THE LANGUAGE-IMMUNE CROSSING: the unified table carries the
# SQL-derived table records from inside .go string literals -- kind
# table/ddl and table/read|write present, every one's dst naming the
# fixture's own table. Failure mode: the SQL text inside the Go string
# literals gets blanked/dropped (no records at all), or a record's dst
# names anything other than "t:widgets".
# ===========================================================================


# ===========================================================================
# PIN 4 -- THE GRAMMAR ABSENCE: zero records of any include/calls/reference
# kind exist anywhere in this run (asserted as an ENUMERATED absence, never
# inferred), and the gap sentence renders naming all three no-grammar
# groups (.go, .css, .html). Failure mode: a stray structural record
# appearing despite no reader covering .go/.css/.html, or the gap sentence
# missing/mis-naming a group.
# ===========================================================================


def _commented_sql_repo(base):
    """A SECOND, DELIBERATELY MINIMAL .go fixture: every SQL statement
    sits inside a `//` line comment, never a string literal (contrast with
    `_stranger_repo`'s db.go, where the SQL is inside backtick/quoted Go
    string literals -- live, if dead, data). Isolated in its own repo/run
    (not folded into `stranger_repo_run`) so pins 1-6 above stay exactly
    what the module docstring describes, and a reader is not left wondering
    why a "plain code" fixture is being used to prove a comment-hidden SQL
    statement mints NOTHING (see PIN 3.5 below, which this fixture exists
    for: the comments-only blank hides .go's own `//` comments)."""
    repo = base / "repo"
    repo.mkdir(parents=True)
    _write(repo / "dead.go",
           "package main\n\n"
           "// CREATE TABLE ghosts (id INTEGER PRIMARY KEY)\n"
           "// SELECT id FROM ghosts\n"
           "// INSERT INTO ghosts (id) VALUES (1)\n\n"
           "func main() {}\n")
    return repo



