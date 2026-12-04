"""`_strip_jsonc` must know when it is inside a string.

WHY. A tsconfig path alias key is written `"@/*"`. To a comment regex that
does not know it is inside a string literal, the `/*` inside that string
opens a block comment, and the substitution then deletes everything up to
the next `*/` — which any ordinary `"include": ["**/*.ts"]` supplies. On the
stock create-next-app shape that leaves:

    stripped -> '{"compilerOptions":{"paths":{"@*.ts"]}'
    json     -> Expecting ':' delimiter

so `load_tsconfig_paths` would read `paths: {}` and every `@/...` specifier
would resolve to nothing, on both the includes lane and the calls lane.

A single-line tsconfig with no `include` PARSES, because the spurious comment
is never closed and the regex never fires: isolated fixtures pass while real
files fail. So every test here goes through the REAL loader,
`load_tsconfig_paths(Path(repo))`, never a hand-built string.

NO EXISTING PRIMITIVE FITS. The product's `blank_js_stringbodies` blanks
string BODIES — here the bodies are the payload that must survive — and lives
in `ambit_map`, which `ambitgraph` may import only inside
`_cmd_map`/`_cmd_mapllm` in cli.py, which `jscalls.py` is not. The engine's
`symbols.blank_comments_only` explicitly clears string tracking
(`cfg["strings"] = ()`), so it is string-blind for this purpose. Hence a
small string-aware walk inside `_strip_jsonc`.

THE SECOND HALF: `found: True` with `paths: {}` after a PARSE FAILURE would
be a silent lie. "This repo declares no aliases" and "this repo's tsconfig
could not be read" are different facts, so a parse failure is named.
"""
import json
from pathlib import Path

import pytest

from ambitgraph.jscalls import load_tsconfig_paths, match_ts_alias

# The stock `create-next-app` tsconfig, which is what makes this a real bug
# and not a curiosity: aliases AND an include list, both present, as every
# scaffolded Next.js project on earth writes them.
STOCK_NEXT = """{
  "compilerOptions": {
    "baseUrl": ".",
    "paths": { "@/*": ["./*"] }
  },
  "include": ["next-env.d.ts", "**/*.ts", "**/*.tsx"],
  "exclude": ["node_modules"]
}
"""


def _repo(tmp_path, tsconfig_text, name="tsconfig.json"):
    repo = tmp_path / "repo"
    repo.mkdir(parents=True)      # callers nest under tmp_path for isolation
    (repo / name).write_text(tsconfig_text, encoding="utf-8", newline="\n")
    return repo


# ══ 1. THE DEFECT ═════════════════════════════════════════════════════════

def test_the_stock_nextjs_tsconfig_yields_its_real_aliases(tmp_path):
    """Through the REAL loader, on the REAL shape: the stock tsconfig's
    "@/*" alias is read, never an empty map."""
    cfg = load_tsconfig_paths(_repo(tmp_path, STOCK_NEXT))
    assert cfg["found"] is True
    assert cfg["paths"] == {"@/*": ["./*"]}


def test_and_the_alias_therefore_matches(tmp_path):
    """The consequence a real project would suffer: every `@/...` specifier
    resolving to nothing. A paths map nobody can match on is not a fix."""
    cfg = load_tsconfig_paths(_repo(tmp_path, STOCK_NEXT))
    matched, target = match_ts_alias("@/db/assistants", cfg)
    assert matched is True
    assert target


# ══ 2. COMMENTS MUST STILL GO — string-awareness must not stop stripping ══

def test_a_real_block_comment_is_still_stripped(tmp_path):
    text = ('{\n  /* the shared base for every package */\n'
            '  "compilerOptions": { "paths": { "@/*": ["./*"] } }\n}\n')
    cfg = load_tsconfig_paths(_repo(tmp_path, text))
    assert cfg["paths"] == {"@/*": ["./*"]}


def test_a_real_line_comment_is_still_stripped(tmp_path):
    text = ('{\n  // keep this in step with the bundler\n'
            '  "compilerOptions": { "paths": { "@/*": ["./*"] } }\n}\n')
    cfg = load_tsconfig_paths(_repo(tmp_path, text))
    assert cfg["paths"] == {"@/*": ["./*"]}


def test_a_trailing_comma_is_still_tolerated(tmp_path):
    text = ('{\n  "compilerOptions": { "paths": { "@/*": ["./*"], }, },\n}\n')
    cfg = load_tsconfig_paths(_repo(tmp_path, text))
    assert cfg["paths"] == {"@/*": ["./*"]}


# ══ 3. STRINGS ARE PAYLOAD — every character that opens a comment, inside
#      one, must survive. These are the seams a string-blind regex breaks on.
# ══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("alias,target", [
    ("@/*", "./*"),                       # the one that actually bites
    ("~/*", "./src/*"),
    ("@app/*", "./app/*"),
])
def test_wildcard_aliases_survive(tmp_path, alias, target):
    text = json.dumps({"compilerOptions": {"paths": {alias: [target]}},
                       "include": ["**/*.ts", "**/*.tsx"]})
    cfg = load_tsconfig_paths(_repo(tmp_path, text))
    assert cfg["paths"] == {alias: [target]}


def test_a_url_inside_a_string_is_not_a_line_comment(tmp_path):
    text = json.dumps({"$schema": "https://json.schemastore.org/tsconfig",
                       "compilerOptions": {"paths": {"@/*": ["./*"]}}})
    cfg = load_tsconfig_paths(_repo(tmp_path, text))
    assert cfg["paths"] == {"@/*": ["./*"]}


def test_a_string_containing_comment_openers_survives_intact(tmp_path):
    """`/*`, `*/` and `//` inside string VALUES are data, not syntax."""
    text = json.dumps({"compilerOptions": {"paths": {
        "@/*": ["./*"], "weird/*": ["./a/*b*/c//d/*"]}}})
    cfg = load_tsconfig_paths(_repo(tmp_path, text))
    assert cfg["paths"]["weird/*"] == ["./a/*b*/c//d/*"]
    assert cfg["paths"]["@/*"] == ["./*"]


def test_an_escaped_quote_does_not_end_the_string(tmp_path):
    r"""A `\"` inside a string must not be read as the closing quote — if it
    were, the scanner would think it had left the string and start treating
    the rest as syntax, which is the same defect in a new place."""
    text = ('{"compilerOptions": {"paths": {"@/*": ["./*"]}},\n'
            ' "note": "a quote \\" then /* not a comment */ still text",\n'
            ' "include": ["**/*.ts"]}\n')
    cfg = load_tsconfig_paths(_repo(tmp_path, text))
    assert cfg["paths"] == {"@/*": ["./*"]}


def test_a_comma_brace_inside_a_string_is_not_a_trailing_comma(tmp_path):
    """The trailing-comma pass must be string-safe too — it runs in the same
    walk, so it gets this for free and the test holds it to that."""
    text = json.dumps({"compilerOptions": {"paths": {"@/*": ["./*,}"]}}})
    cfg = load_tsconfig_paths(_repo(tmp_path, text))
    assert cfg["paths"] == {"@/*": ["./*,}"]}


# ══ 4. THE HONESTY FIELD — a parse failure must be nameable ══════════

def test_a_repo_that_declares_no_aliases_says_so_honestly(tmp_path):
    """The empty that is a real MEASUREMENT: read fine, declares nothing."""
    cfg = load_tsconfig_paths(_repo(tmp_path, '{"compilerOptions": {}}\n'))
    assert cfg["found"] is True
    assert cfg["paths"] == {}
    assert cfg["unreadable"] == []


def test_a_tsconfig_that_cannot_be_read_is_NAMED_not_silently_empty(
        tmp_path):
    """The empty that is a FAILURE. If an unreadable tsconfig returned
    found:True with paths:{}, no consumer could tell it from a real empty
    one — a silent lie in an artifact whose whole job is to say what it
    knows."""
    cfg = load_tsconfig_paths(_repo(tmp_path, '{"compilerOptions": {,,,\n'))
    assert cfg["found"] is True
    assert cfg["paths"] == {}
    assert cfg["unreadable"] == ["tsconfig.json"]


def test_no_tsconfig_at_all_is_a_third_distinct_fact(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    cfg = load_tsconfig_paths(repo)
    assert cfg["found"] is False
    assert cfg["paths"] == {}
    assert cfg["unreadable"] == []


def test_the_unreadable_key_is_always_present(tmp_path):
    """Additive, and never conditionally absent — an absent key would make
    a consumer's `.get("unreadable", [])` silently mean "fine" on an old
    artifact, which is the same silence this closes."""
    for i, text in enumerate((STOCK_NEXT, '{"compilerOptions": {}}\n',
                              '{,,,\n')):
        cfg = load_tsconfig_paths(_repo(tmp_path / f"case{i}", text))
        assert "unreadable" in cfg
