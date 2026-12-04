"""Strict blanking: blank_for_ext / blank_comments_only /
blank_for_gate_matching never FAIL OPEN. Were an extension with no known
lang (or a malformed argument like the bare string "js" instead of the
dotted ".ts") to return the input text UNCHANGED, a caller doing
CODE-scanning (blank_for_ext is the seam edges.py's call-graph pass uses
to make sure a call-site regex can never match inside a string literal)
would get back UNBLANKED text and manufacture false matches from
comments/string literals -- so the bare call RAISES
naming the bad argument, and mixed-tree passthrough is an explicit
`allow_unknown=True` at the two call sites that genuinely need it
(edges.py's reference/src=href= scan, and symbols.py's own FileCache,
both of which run over EVERY manifest file regardless of extension).

Part 1 (characterization pins): every KNOWN extension
still blanks BYTE-IDENTICAL to the code without the strict gate -- values
captured from that code, frozen into
tests/fixtures/strictblank/baseline_capture.json. These pass with AND
without the strict gate; a diff here means the strict gate accidentally
changed dispatch behavior for a known extension, not just added a guard
in front of it.

Part 2 (the strict contract):
blank_for_ext("js", ...) / blank_comments_only("js", ...) /
blank_for_gate_matching("js", ...) raise, naming 'js' as not a dotted
extension, ALWAYS (allow_unknown does not silence a malformed argument --
that flag is for a real extension this module has no grammar for, never
for a caller bug). ".xyz" (a real dotted extension, no known grammar)
raises unless allow_unknown=True, in which case text passes through
unchanged -- the fail-open behavior, given per call rather than to EVERY unknown
extension unconditionally. "" (Path(...).suffix's own value for a real
extensionless file -- Makefile, LICENSE, a dotfile like .gitignore/.env)
is treated as an unknown extension, not a malformed argument -- it
raises by default (consistent) but allow_unknown=True passes it through,
so a scanned mixed tree full of ordinary extensionless files never
needs special-casing.
"""
import json
from pathlib import Path

import pytest

from ambitgraph import symbols as sym

FIXTURES_JSON = json.loads(
    (Path(__file__).parent / "fixtures" / "strictblank" /
     "baseline_capture.json").read_text(encoding="utf-8"))
FIXTURES = FIXTURES_JSON["fixtures"]
EXPECTED = FIXTURES_JSON["outputs"]


# ===========================================================================
# Part 1 -- characterization pins: known extensions, byte-identical.
# ===========================================================================

@pytest.mark.parametrize("ext", sorted(FIXTURES))
def test_blank_for_ext_known_extension_unchanged(ext):
    assert sym.blank_for_ext(ext, FIXTURES[ext]) == EXPECTED[ext]["blank_for_ext"]


@pytest.mark.parametrize("ext", sorted(FIXTURES))
def test_blank_comments_only_known_extension_unchanged(ext):
    assert (sym.blank_comments_only(ext, FIXTURES[ext])
           == EXPECTED[ext]["blank_comments_only"])


@pytest.mark.parametrize("ext", [".jsp", ".java"])
def test_blank_for_gate_matching_known_extension_unchanged(ext):
    assert (sym.blank_for_gate_matching(ext, FIXTURES[ext])
           == EXPECTED[ext]["blank_for_gate_matching"])


def test_known_extensions_still_blank_something_not_a_noop():
    """Sanity companion to the pins above: guards against a vacuous pass
    (e.g. a fixture with no comment at all, where "unchanged" would also
    trivially equal the raw input). Every known-ext fixture must differ
    from its own raw text under at least one of the two functions."""
    for ext, raw in FIXTURES.items():
        assert sym.blank_for_ext(ext, raw) != raw, ext
        assert sym.blank_comments_only(ext, raw) != raw, ext


# ===========================================================================
# Part 2 -- the strict contract.
# ===========================================================================

_STRICT_FUNCS = [sym.blank_for_ext, sym.blank_comments_only,
                 sym.blank_for_gate_matching]


@pytest.mark.parametrize("fn", _STRICT_FUNCS, ids=lambda f: f.__name__)
def test_bare_word_instead_of_dotted_extension_always_raises(fn):
    with pytest.raises(ValueError) as exc:
        fn("js", "some text")
    msg = str(exc.value)
    assert "'js'" in msg or '"js"' in msg
    assert "dotted extension" in msg


@pytest.mark.parametrize("fn", _STRICT_FUNCS, ids=lambda f: f.__name__)
def test_bare_word_raises_even_with_allow_unknown(fn):
    """A malformed argument is a caller bug, never a legitimate mixed-tree
    extension -- allow_unknown must NOT silence it."""
    with pytest.raises(ValueError):
        fn("js", "some text", allow_unknown=True)


@pytest.mark.parametrize("fn", _STRICT_FUNCS, ids=lambda f: f.__name__)
def test_unknown_dotted_extension_raises_by_default(fn):
    with pytest.raises(ValueError) as exc:
        fn(".xyz", "some text")
    msg = str(exc.value)
    assert ".xyz" in msg
    assert "allow_unknown" in msg


@pytest.mark.parametrize("fn", _STRICT_FUNCS, ids=lambda f: f.__name__)
def test_unknown_dotted_extension_allow_unknown_returns_text_unchanged(fn):
    text = "whatever this file contains, // not java, # not python\n"
    assert fn(".xyz", text, allow_unknown=True) == text


@pytest.mark.parametrize("fn", _STRICT_FUNCS, ids=lambda f: f.__name__)
def test_extensionless_file_raises_by_default(fn):
    """Path('Makefile').suffix / Path('.gitignore').suffix == '' -- a real,
    common shape, but still "no known grammar" by default."""
    with pytest.raises(ValueError) as exc:
        fn("", "some text")
    assert "allow_unknown" in str(exc.value)


@pytest.mark.parametrize("fn", _STRICT_FUNCS, ids=lambda f: f.__name__)
def test_extensionless_file_allow_unknown_returns_text_unchanged(fn):
    text = "PY := python3\nall:\n\tpy $(PY)\n"
    assert fn("", text, allow_unknown=True) == text


def test_rb_extension_no_longer_raises_now_that_it_has_a_real_grammar():
    """A GRAMMAR-DEPENDENT BEHAVIOR, not a drift: without ambitgraph/langs.py's
    "rb" LangSpec, ".rb" would be a genuinely unknown extension here
    (like ".xyz" above) and every one of _STRICT_FUNCS would raise for it
    without allow_unknown=True (_lang_or_raise's own gate: raise unless
    `lang is None`, which allow_unknown alone would silence). Because
    lang_for_ext(".rb") returns "rb", the same bare call succeeds instead
    -- and the returned text is genuinely BLANKED (the "#" comment gone),
    not a silent allow_unknown-style passthrough of the raw bytes. Revert:
    undo ambitgraph/langs.py's "rb" LangSpec (or drop ".rb" from its
    naming_exts) and every call below goes red with ValueError, the same
    shape test_unknown_dotted_extension_raises_by_default asserts for
    ".xyz"."""
    text = "# secret comment\ndef foo; end\n"
    for fn in _STRICT_FUNCS:
        out = fn(".rb", text)          # must not raise
        assert "secret comment" not in out, fn.__name__
        assert "foo" in out, fn.__name__


def test_lang_for_ext_never_raises_and_stays_a_pure_query():
    """lang_for_ext is the QUERY half of this contract -- design judgement:
    every real caller already branches on None
    deliberately (edges.py's _INCLUDE_LANGS/_CALL_LANGS gates,
    _coverage_skip_reason, symbols_for_text, build_symbols_artifact's
    skipped_exts bookkeeping), so it returns None for both a
    malformed argument and a genuinely unknown extension -- it never
    raises, and has no strict=True variant."""
    assert sym.lang_for_ext("js") is None
    assert sym.lang_for_ext(".xyz") is None
    assert sym.lang_for_ext("") is None
    assert sym.lang_for_ext(".py") == "py"


# ===========================================================================
# FileCache -- the one declared allow_unknown=True seam (design judgement):
# product code threads ONE FileCache across a mixed tree, so the flag is
# hard-coded inside its two blanking methods rather than re-passed at every
# one of its many callers.
# ===========================================================================

def test_file_cache_blanked_comments_only_never_raises_on_unknown_ext(tmp_path):
    (tmp_path / "notes.txt").write_text("just some // notes, not code\n",
                                        encoding="utf-8", newline="\n")
    cache = sym.FileCache(tmp_path)
    out = cache.blanked_comments_only("notes.txt", ".txt")
    assert out == "just some // notes, not code\n"


def test_file_cache_blanked_for_gate_matching_never_raises_on_unknown_ext(tmp_path):
    (tmp_path / "README").write_text("if (fake) { not real java }\n",
                                     encoding="utf-8", newline="\n")
    cache = sym.FileCache(tmp_path)
    out = cache.blanked_for_gate_matching("README", "")
    assert out == "if (fake) { not real java }\n"


def test_file_cache_still_blanks_known_extensions_correctly(tmp_path):
    (tmp_path / "x.java").write_text(FIXTURES[".java"], encoding="utf-8",
                                     newline="\n")
    cache = sym.FileCache(tmp_path)
    assert (cache.blanked_comments_only("x.java", ".java")
           == EXPECTED[".java"]["blank_comments_only"])


# ===========================================================================
# Pipeline-level: a mixed tree (known extensions + genuinely unknown ones)
# scans to completion without raising, through the product's own explicit
# allow_unknown seams (build_symbols_artifact / build_edges_artifact).
# ===========================================================================

def test_mixed_tree_scan_does_not_crash_on_unknown_extensions(tmp_path):
    """ScanConfig's own default include_ext (config.py) admits .css/.html/
    .go/.php/.cs into the manifest -- none of which has a symbols.py
    blanking grammar (.rb is admitted too, but it has a real grammar
    of its own -- ambitgraph/langs.py's "rb" LangSpec -- so it is not
    one of this test's grammarless examples). This is the REAL,
    default-config mixed-tree case;
    build_symbols_artifact/build_edges_artifact must keep scanning these
    files (via the explicit allow_unknown seams: FileCache's two methods,
    and extract_references_for_file's own bare fallback) rather than
    raising on the very first .html file."""
    from ambitgraph.config import ScanConfig
    from ambitgraph.inventory import build_inventory
    from ambitgraph import edges as edg

    (tmp_path / "app.py").write_text(
        "def greet(name):\n    return name\n", encoding="utf-8", newline="\n")
    (tmp_path / "index.html").write_text(
        '<html><!-- a comment --><a href="js/x.js">l</a></html>\n',
        encoding="utf-8", newline="\n")
    (tmp_path / "style.css").write_text(
        "/* a comment */\nbody { color: red; }\n", encoding="utf-8", newline="\n")
    (tmp_path / "main.go").write_text(
        "package main\n// a comment\nfunc main() {}\n", encoding="utf-8",
        newline="\n")

    cfg = ScanConfig()   # default include_ext already admits all four
    cfg.asset_roots = ["js/"]   # exercises extract_references_for_file's
                                # OWN unguarded (no lang gate) call site
                                # over every one of these unknown-ext files
    inv = build_inventory(tmp_path, cfg)
    sym_artifact = sym.build_symbols_artifact(tmp_path, inv["manifest"], cfg)
    edges_artifact = edg.build_edges_artifact(tmp_path, sym_artifact, cfg)

    by_uid = {f["uid"]: f for f in sym_artifact["files"]}
    assert {"app.py", "index.html", "style.css", "main.go"} <= set(by_uid)
    # the known .py file: real symbols extracted, as always.
    assert any(s["name"] == "greet" for s in by_uid["app.py"]["symbols"])
    # the unknown-lang files: no grammar, no symbols -- but a manifest row
    # (never dropped) and no raise anywhere in the pipeline.
    # ".go" is not in this loop: Go has a grammar. The loop's subject is
    # "admitted but ungrammared" -- a real class, still populated by markup and
    # styles -- and keeping main.go in it would assert that a
    # grammar'd language emits nothing, which is the opposite of a grammar.
    for uid in ("index.html", "style.css"):
        assert by_uid[uid]["symbols"] == []
    # ...and the positive half: `func main()` is a
    # declaration at column 0, so the file yields it.
    # Asserted BESIDE the negatives rather than replacing them, so the test still
    # proves the ungrammared class is intact.
    assert any(s["name"] == "main" and s["kind"] == "function"
               for s in by_uid["main.go"]["symbols"])
    assert isinstance(edges_artifact["includes"], list)
    assert isinstance(edges_artifact["references"], list)


# ===========================================================================
# FileCache keying and the bad-extension errors are pinned below.
# The no-grammar access-gate refusal is pinned in its own test file:
# tests/test_symbols_strictblank_f1_gate.py.
# ===========================================================================

_WATCHDOG_COMMENT_JAVA = (
    "public class H {\n"
    "  // calls isGatekept(sess) to gate this page\n"
    "  public void serve() {}\n"
    "}\n")

# ---------------------------------------------------------------------------
# FileCache memoized on `uid` alone is a warm-cache trap
# where the FIRST `ext` seen for a `uid` silently wins for every later call
# with a DIFFERENT `ext` on that same `uid`. So it is keyed on `(uid, ext)`.
# ---------------------------------------------------------------------------

def test_f2_file_cache_keys_on_uid_and_ext_not_uid_alone(tmp_path):
    # the three-case repro, case by case.
    (tmp_path / "x").write_text(_WATCHDOG_COMMENT_JAVA, encoding="utf-8",
                                newline="\n")
    cache = sym.FileCache(tmp_path)

    # case A: cold cache, known ext ".java" -- real blanking.
    out_known = cache.blanked_comments_only("x", ".java")
    assert "isGatekept(" not in out_known

    # case B: cold cache, DIFFERENT ext on the SAME uid, unknown -- raw
    # passthrough (allow_unknown=True). Must NOT reuse case A's entry.
    out_unknown = cache.blanked_comments_only("x", ".xyz")
    assert out_unknown == _WATCHDOG_COMMENT_JAVA

    # case C: ask again with ".java" -- must still be the REAL blanked
    # text, not case B's raw passthrough that a uid-only key would have
    # returned once ANY entry for "x" existed.
    out_known_again = cache.blanked_comments_only("x", ".java")
    assert out_known_again == out_known
    assert "isGatekept(" not in out_known_again


def test_f2_file_cache_gate_matching_keys_on_uid_and_ext_too(tmp_path):
    (tmp_path / "x").write_text(_WATCHDOG_COMMENT_JAVA, encoding="utf-8",
                                newline="\n")
    cache = sym.FileCache(tmp_path)
    warmed_unknown = cache.blanked_for_gate_matching("x", ".xyz")
    assert warmed_unknown == _WATCHDOG_COMMENT_JAVA
    real = cache.blanked_for_gate_matching("x", ".java")
    assert "isGatekept(" not in real


# ---------------------------------------------------------------------------
# A non-dotted extension raises through
# FileCache too, same as the bare functions (allow_unknown=True hard-coded
# inside FileCache silences an UNKNOWN extension, never a MALFORMED one).
# ---------------------------------------------------------------------------

def test_f5_file_cache_blanked_comments_only_raises_on_non_dotted_ext(tmp_path):
    (tmp_path / "x.js").write_text("var a = 1;\n", encoding="utf-8",
                                   newline="\n")
    cache = sym.FileCache(tmp_path)
    with pytest.raises(ValueError, match="dotted extension"):
        cache.blanked_comments_only("x.js", "js")


def test_f5_file_cache_blanked_for_gate_matching_raises_on_non_dotted_ext(tmp_path):
    (tmp_path / "x.js").write_text("var a = 1;\n", encoding="utf-8",
                                   newline="\n")
    cache = sym.FileCache(tmp_path)
    with pytest.raises(ValueError, match="dotted extension"):
        cache.blanked_for_gate_matching("x.js", "js")


# ---------------------------------------------------------------------------
# ext=None must never reach lang_for_ext(None) unguarded and raise
# AttributeError instead of the promised plain-words ValueError.
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("fn", _STRICT_FUNCS, ids=lambda f: f.__name__)
def test_f8_ext_none_raises_valueerror_not_attributeerror(fn):
    with pytest.raises(ValueError) as exc:
        fn(None, "some text")
    assert "None" in str(exc.value)
    assert "dotted extension" in str(exc.value)


@pytest.mark.parametrize("fn", _STRICT_FUNCS, ids=lambda f: f.__name__)
def test_f8_ext_none_raises_even_with_allow_unknown(fn):
    with pytest.raises(ValueError):
        fn(None, "some text", allow_unknown=True)
