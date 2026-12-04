"""Rust (.rs) admission facts: a "rs" LangSpec exists with a bound
extractor and a real grammar, so ".rs" sits in ENGINE_DEFAULT_INCLUDE_EXT,
LANGS and _EXTRACTORS, and has left the two grammarless-only lists
(MAPLLM_EXTRA_INCLUDE_EXT, _GRAMMARLESS_BLANK_CONFIG).

Follows tests/test_language_admission_invariants.py's law: no test here
hardcodes the full admission tuple. Position is asserted relative to
".swift" (the tail-append law every other admitted language's own tests
state), never as a literal index or a full-tuple equality -- a literal would
break for whichever language is admitted after this one, for a reason
unrelated to Rust's own admission.
"""
from ambit_map import orchestrate as orch
from ambitgraph import langs
from ambitgraph import symbols as sym


def test_rs_is_the_last_engine_admission_extension_after_swift():
    """Tail-append law (langs.py's own module comment): a new admission
    extension is APPENDED, never inserted, so ".rs" must sit immediately
    after ".swift", the current tail, in
    ambitgraph.langs.ENGINE_DEFAULT_INCLUDE_EXT."""
    tail = langs.ENGINE_DEFAULT_INCLUDE_EXT
    assert tail[-1] == ".rs", (
        "expected \".rs\" to be the tail-appended last member; tail is %r"
        % (tail[-5:],))
    assert tail[-2] == ".swift", (
        "\".swift\" must be the element immediately before \".rs\"; "
        "found %r before the last element" % (tail[-2],))


def test_rs_is_the_last_langmirror_admission_extension_after_swift():
    """The product-side byte-duplicate (ambit_map.langmirror) must carry
    the identical tail-append, never drifting from the engine tuple's own
    order (langmirror.py's own module docstring: an ASSERTED COPY, checked
    only by test)."""
    tail = orch.ENGINE_DEFAULT_INCLUDE_EXT
    assert tail[-1] == ".rs", (
        "expected \".rs\" to be the tail-appended last member of "
        "ambit_map.langmirror.ENGINE_DEFAULT_INCLUDE_EXT (mirrored via "
        "orchestrate); tail is %r" % (tail[-5:],))
    assert tail[-2] == ".swift"


def test_rs_leaves_the_mapllm_extra_include_ext_list():
    """FORBIDDEN, per test_language_admission_invariants.py's double-
    admission law: ".rs" in BOTH ENGINE_DEFAULT_INCLUDE_EXT and
    MAPLLM_EXTRA_INCLUDE_EXT would double-admit it (orchestrate
    concatenates the two into Plan.include_ext). An extension with a real
    LangSpec is off the grammarless-extra list -- the
    ".c"/".h" and ".cpp" precedent langs.py's own module comment
    documents."""
    assert ".rs" not in orch.MAPLLM_EXTRA_INCLUDE_EXT, (
        "\".rs\" is still in MAPLLM_EXTRA_INCLUDE_EXT: %r -- it must leave "
        "the grammarless-extra list in the same commit it joins the "
        "engine's own admission tuple with a real grammar"
        % (orch.MAPLLM_EXTRA_INCLUDE_EXT,))
    assert orch.MAPLLM_EXTRA_INCLUDE_EXT, (
        "MAPLLM_EXTRA_INCLUDE_EXT emptied out entirely -- \".kt\"/\".kts\" "
        "must remain; only \".rs\" leaves")


def test_rs_leaves_the_grammarless_blank_config():
    """FORBIDDEN, per test_language_admission_invariants.py's third
    invariant: an extension keyed in _GRAMMARLESS_BLANK_CONFIG for which
    lang_for_ext returns a language. ".rs" is off that table because Rust
    has a real LangSpec, the identical ".c"/".h"/".cpp"/".go"
    precedent."""
    assert ".rs" not in langs._GRAMMARLESS_BLANK_CONFIG, (
        "\".rs\" is still keyed in _GRAMMARLESS_BLANK_CONFIG -- its own "
        "invariant (every key has no grammar) is broken the moment a real "
        "LangSpec exists for it")


def test_lang_for_ext_resolves_rs_to_the_rs_tag():
    """symbols.lang_for_ext(".rs") resolves to the "rs" tag: the "rs"
    LangSpec names ".rs" in its naming_exts."""
    assert sym.lang_for_ext(".rs") == "rs"


def test_rs_langspec_declares_the_designed_facts():
    """A LangSpec tagged "rs" whose admission_exts and naming_exts are
    both exactly {".rs"} (no shared-extension complication the way ".h"
    has for c/cpp), whose extractor binds "extract_rust_symbols", and
    whose lane flags are the symbol-tier-only configuration:
    include_lane=False, call_lane=False (the Swift precedent),
    namespace=False (Rust shares its namespace with nothing admitted).

    Read via .get() rather than a bare lookup, so a missing "rs" key
    fails the assertion below by name instead of raising a bare
    KeyError."""
    spec = langs.LANGS_BY_TAG.get("rs")
    assert spec is not None, (
        "no LangSpec tagged \"rs\" exists in langs.LANGS_BY_TAG; keys are %s"
        % sorted(langs.LANGS_BY_TAG))
    assert spec.admission_exts == frozenset({".rs"})
    assert spec.naming_exts == frozenset({".rs"})
    assert spec.extractor.fn_name == "extract_rust_symbols"
    assert spec.include_lane is False
    assert spec.call_lane is False
    assert spec.namespace is False


def test_extractors_dispatch_entry_is_the_rust_extractor():
    """symbols._EXTRACTORS["rs"] must be bound to
    symbols.extract_rust_symbols itself (the dispatch entry, not merely a
    same-named function) -- the atomic-unit law every other language's own
    admission test states: a LangSpec naming an extractor with no
    matching _EXTRACTORS entry is a KeyError on the first real .rs file
    scanned."""
    assert "rs" in sym._EXTRACTORS, (
        "symbols._EXTRACTORS has no \"rs\" key; keys are %s"
        % sorted(sym._EXTRACTORS))
    assert sym._EXTRACTORS["rs"] is sym.extract_rust_symbols


def test_the_emitted_lang_for_rs_stays_the_string_rs_across_the_grammar_boundary():
    """grammarless_fallback_lang(None, ".rs") is what a .rs file's `lang`
    field reads before any LangSpec claims the extension (bare extension
    without its dot, langs.py's own grammarless_fallback_lang docstring).
    The "rs" LangSpec's own tag is that exact same string, "rs" -- never
    "rust" or any other spelling -- so every artifact already on disk
    carrying lang="rs" keeps meaning the same thing once the real
    grammar lands; a differently spelled tag would silently orphan every
    existing "rs"-tagged row."""
    pre_grammar_lang = langs.grammarless_fallback_lang(None, ".rs")
    assert pre_grammar_lang == "rs"
    spec = langs.LANGS_BY_TAG.get("rs")
    assert spec is not None, (
        "no LangSpec tagged \"rs\" exists yet, so there is nothing to "
        "compare the pre-grammar fallback lang (%r) against" % pre_grammar_lang)
    assert spec.tag == pre_grammar_lang, (
        "the LangSpec's own tag %r must equal the pre-grammar fallback "
        "lang %r -- a mismatch would mean a .rs file's emitted `lang` "
        "value changes the moment the grammar lands"
        % (spec.tag, pre_grammar_lang))
