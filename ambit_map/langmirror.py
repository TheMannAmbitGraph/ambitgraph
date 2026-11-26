"""ambit_map/langmirror.py -- the product-side ASSERTED MIRROR of
ambitgraph/langs.py's declared language vocabulary.

ONE file holding the language facts that ambit_map/orchestrate.py (admission
+ MAPLLM_EXTRA_INCLUDE_EXT), ambit_map/registry.py (JS_LANGS/PY_LANGS/
ROUTEDNESS_LANGS), ambit_map/paths.py (KIND_READER_LANGS/_GRAMMAR_EXTS) and
ambit_map/library.py (the blind-sentence language vocabulary) read, so
each fact has one address; see the module-docstring note below for
the no-member-deletion rule.

THE WALL (tests/test_import_boundaries.py's violations helper, the
ambit_map stdlib-only rule inside rule_message, and that file's own
test_self_test_map_importing_contracts_is_caught test): ambit_map may
NEVER import ambitgraph, nor any package shared with it -- there is no
third shared package to choose; the wall forecloses one outright, by
architectural rule. So this
module cannot import ambitgraph/
langs.py and DERIVE its values the way ambitgraph/symbols.py, edges.py,
config.py and codelib.py derive theirs from langs.py -- it is instead
an ASSERTED COPY: every value below is retyped by hand, checked against
langs.py's own values ONLY by a TEST (tests/test_langs_mirror_diff.py),
NEVER by any import at runtime. The same both-sides-import shape is
tests/test_map_serve.py's own
test_engine_include_ext_is_duplicated_by_value_and_never_drifts test
(ENGINE_DEFAULT_INCLUDE_EXT vs ScanConfig().include_ext).

Unlike ambitgraph/langs.py (which imports `re` and `dataclasses` for its
own LangSpec declarations), this module is a pure, dependency-free LEAF:
no imports at all, not even stdlib. Every value below is a literal, and
the single function here (`blind_langs`) reads only the table declared
directly above it, so it needs no import either. Every consumer inside
this package imports IT; it imports NONE of them, so no consumer risks
a cycle by depending, transitively, on this module.

NO MEMBER DELETION -- the dead-looking members below are kept deliberately,
not by oversight, and deleting one is a real regression:
tests/test_map_registry.py's own
test_kind_key_maps_import_by_source_language_not_by_kind test already
pins kind_key("include", "import", "ts") == "include/import.js" --
deleting "ts" from JS_LANGS reds that live pin. And ambit_map/load.py's
load_run reads a unit's `lang` value VERBATIM off of symbols.json with NO
vocabulary gate at all, under this product's own shipped producer-
portability contract (ambit-mapllm-contract.md, pyproject.toml) -- an
older or foreign producer's artifact can carry a `lang` this engine's OWN
current writer (ambitgraph/symbols.py's build_file_plane) never emits
today. So every grouping below keeps its READER-TOLERANCE members: they
document what a FILE may say, not only what this engine currently
writes.
"""

# ===========================================================================
# Admission. Byte-duplicated from ambitgraph/langs.py's
# ENGINE_DEFAULT_INCLUDE_EXT, IN ORDER: the order is byte-load-bearing
# through ambitgraph/symbols.py's config_hash and through the cross-import
# equality pin at tests/test_map_serve.py's own
# test_engine_include_ext_is_duplicated_by_value_and_never_drifts test
# (see that engine module's own docstring for the full argument).
# orchestrate.py aliases this tuple instead of carrying its own literal.
# ===========================================================================
ENGINE_DEFAULT_INCLUDE_EXT = (
    ".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".jsp", ".jspf",
    ".css", ".html", ".go", ".rb", ".php", ".cs", ".sql", ".sh",
    ".c", ".h",
    ".cpp", ".cc", ".hpp", ".hh",
    # Swift -- tail-append, mirroring langs.py's own tuple exactly.
    ".swift",
    # Rust -- tail-append, mirroring langs.py's own tuple exactly.
    ".rs",
)

# The extra extensions a mapllm run admits beyond the shared engine default
# above -- (this constant is not part of
# ambitgraph/langs.py at all -- it is this product's OWN scope extension,
# mirrored here only so orchestrate.py can source every admission fact
# from this one file).
# An extension in BOTH this list and ENGINE_DEFAULT_INCLUDE_EXT is a
# double admission: orchestrate concatenates them, so it would arrive twice
# in Plan.include_ext. A test asserts the two sets are disjoint.
#
# ".kt" AND ".kts" are admitted together -- ONE
# admission, TWO extensions, because
# .kts (Kotlin Script: build.gradle.kts and friends) is the SAME language read
# by the SAME lexer, and its grammarless entry is a value copy of .kt's. They
# are admitted together because admitting only .kt would leave .kts files
# unmanifested: an unadmitted extension is not reported as skipped, it is
# simply absent from every coverage surface, so the omission would be silent.
# They satisfy the disjointness rule above BY CONSTRUCTION: Kotlin has no
# LangSpec and no extractor, so neither extension is an
# ENGINE_DEFAULT_INCLUDE_EXT member and neither can double-admit -- it is read
# by the LLM-assisted path only. Admitting them here MOVES config_hash on the
# GENERATED-config path (orchestrate.product_config bakes this widened list
# into include_ext, which is the first of the twelve config_hash keys) and does
# NOT move it for a caller-supplied --config, which plan() leaves byte-verbatim.
# Appended at the tail like every other widening.
# An extension whose language has a real LangSpec (".rs", ".c", ".h",
# ".cpp", ".hpp") is an ENGINE_DEFAULT_INCLUDE_EXT member above, never a
# mapllm-only widening.
MAPLLM_EXTRA_INCLUDE_EXT = (".kt", ".kts")


# ===========================================================================
# Naming's product-side grouping (a third spelling of the naming
# vocabulary) -- JS_LANGS and PY_LANGS, the pair
# kind_key's src_lang branch reads. READER-TOLERANCE VOCABULARY (see module
# docstring): today ambitgraph/symbols.py's build_file_plane (the only
# writer of a file row's `lang` field) folds .jsx/.mjs/.cjs/.ts/.tsx all
# into the single tag "js" -- so "jsx"/"mjs"/"cjs"/"ts"/"tsx" can never
# appear as a REAL `lang` value THIS engine emits today. They stay in
# JS_LANGS anyway: an older or foreign producer's symbols.json is free to
# spell it differently under this product's own producer-portability
# contract, and ambit_map/load.py's load_run reads `lang` with no
# vocabulary gate at all. PY_LANGS carries no such extra member -- "py" is
# the only tag ambitgraph/langs.py's "py" LangSpec ever declares.
#
# JAVA_LANGS: the identical one-tag
# grouping shape as PY_LANGS -- "java" is the only tag ambitgraph/langs.py's
# "java" LangSpec ever declares, so this carries no reader-tolerance member
# either. Exists as its own named grouping (never folded into JS_LANGS or
# PY_LANGS) because kind_key's import branch needs a THIRD disjoint
# src_lang bucket: include/import.java, beside include/import.py and
# include/import.js.
# ===========================================================================
JS_LANGS = ("js", "jsx", "mjs", "cjs", "ts", "tsx")
PY_LANGS = ("py",)
JAVA_LANGS = ("java",)
# C_LANGS: the identical one-tag grouping shape as PY_LANGS/JAVA_LANGS --
# "c" is the only tag ambitgraph/langs.py's "c" LangSpec ever declares
# (its naming_exts {".c", ".h"} both fold to that one tag), so this
# carries no reader-tolerance member either. Read by kind_key's include
# branch, which maps a C preprocessor include onto the include/static row
# (see registry.py's own comment there), and by the unit story's type-kind
# count gate.
C_LANGS = ("c",)

# RB_LANGS: the identical one-tag grouping shape as
# PY_LANGS/JAVA_LANGS/C_LANGS -- "rb" is the only tag ambitgraph/langs.py's
# "rb" LangSpec ever declares (naming_exts {".rb"}), so this carries no
# reader-tolerance member either. Read by kind_key's include branch, which
# maps a resolved `require_relative` onto the include/static row (see
# registry.py's own comment there), and by the unit story's type-kind
# count gate.
RB_LANGS = ("rb",)

# CPP_LANGS: the same one-tag grouping shape. Read by
# kind_key's include branch, which maps a C++ preprocessor include onto the
# include/static row beside C's -- the directive is the same one, so the
# row's sentence is already exactly true of it.
CPP_LANGS = ("cpp",)

# GO_LANGS (the import lane): the same one-tag grouping
# shape as PY_LANGS/JAVA_LANGS/C_LANGS/CPP_LANGS -- "go" is the only tag
# ambitgraph/langs.py's "go" LangSpec ever declares (naming_exts {".go"}),
# so it carries no reader-tolerance member, unlike JS_LANGS. Read by
# kind_key's include branch, which maps a Go `import` onto the
# include/static row.
#
# NOTE THE KIND, because it is the one thing that differs from the two
# reuse languages above: C reaches that row on kind "include" and Ruby on
# "require_relative"; Go reaches it on its own kind, "import". So Go's
# clause sits INSIDE kind_key's `import` block, ahead of that block's own
# `return "unknown"` -- the line a Go import edge falls to today. Three
# kinds, one row: the shared thing is the DESTINATION, never the route.
GO_LANGS = ("go",)

# TYPE_SYMBOL_KINDS (the wall-legal PRODUCT-side
# mirror of ambitgraph/codelib.py's own _TYPE_SYMBOL_KINDS): the literal
# kind strings symbols.py's own class alternation emits for a Java type
# declaration ("class"/"interface"/"enum"/"record") -- "constructor" is
# DELIBERATELY not a member, the same exclusion codelib.py's own set
# states (a constructor is a member OF a type, never itself a type
# declaration). Diffed
# against ambitgraph.codelib._TYPE_SYMBOL_KINDS by
# tests/test_langs_mirror_diff.py (DIFFED_FACT_NAMES entry
# "type_symbol_kinds") -- one origin (symbols.py's own kind literals), two
# independently-declared copies, never a cross-wall import.
TYPE_SYMBOL_KINDS = ("class", "interface", "enum", "record")

# NAMESPACE_LANGS (the wall-legal PRODUCT-side mirror of
# ambitgraph/langs.py's own NAMESPACE_LANGS): the `lang` tags whose units
# get the java-namespace treatment (the languages whose LangSpec declares
# namespace=True) -- symbols.py emits the SAME literal kinds
# ("interface"/"enum") for TypeScript declarations, which must keep
# rendering as "other named symbol(s)", exactly the boundary
# ambitgraph/codelib.py draws with its own is_java_namespace check at
# export. Diffed against ambitgraph.langs.NAMESPACE_LANGS by
# tests/test_langs_mirror_diff.py (DIFFED_FACT_NAMES entry
# "namespace_langs") -- one origin (the LangSpec namespace flags), two
# independently-declared copies, never a cross-wall import.
NAMESPACE_LANGS = frozenset({"java", "jsp"})


# ===========================================================================
# ROUTEDNESS_LANGS. READER-TOLERANCE VOCABULARY, same law as JS_LANGS
# above: "jspf" can never appear as a real `lang` value today (ambitgraph/symbols.py's
# build_file_plane folds .jspf into the tag "jsp", never into "jspf"
# itself) but stays for the identical producer-portability reason.
# ambit_map/registry.py re-exports the name (`ROUTEDNESS_LANGS =
# langm.ROUTEDNESS_LANGS`), kept alive because
# tests/test_langs_value_pins.py's own locked oracle pin asserts
# `reg.ROUTEDNESS_LANGS` by value; no product call site reads it today.
# ===========================================================================
ROUTEDNESS_LANGS = ("jsp", "jspf", "java")


# ===========================================================================
# KIND_READER_LANGS: the full reader-coverage matrix, 19 ALLOWED_KINDS
# rows -> the Unit.lang frozenset each kind's reader covers.
#
# Three named divergences apply this table with an override, rather than
# a bare language-overlap lookup:
#   1. TERMINAL_KINDS (table/read|write|ddl) -- LANGUAGE-AGNOSTIC by the
#      real reader's own construction (ambitgraph/tables.py's build_tables
#      carries no language gate at all): applicable whenever the model
#      holds any unit at all -- this table's own three TERMINAL rows are
#      never actually consulted for that decision.
#   2. "reference/script" -- unconditionally False: CONFIG-gated on
#      ScanConfig.asset_roots, never language-gated, and this product's own
#      scan config never sets asset_roots -- so this row's frozenset below
#      is never actually consulted either; kept only so this dict's key
#      set still equals the full 19-kind domain.
#   3. "route/mount" -- language overlap against this row IS consulted, but
#      is NECESSARY, not SUFFICIENT: applicability additionally requires at
#      least one of MOUNT_CAPABLE_PACKS (express_pack/fastapi_pack/
#      flask_pack) to have DETECTED this run.
# ===========================================================================
KIND_READER_LANGS = {
    # "c" sits in this row rather than in a twentieth: the C
    # preprocessor's own `#include` IS a static include -- the target is a
    # literal read from the source text and never varies at runtime, which
    # is this row's whole claim -- so registry.kind_key maps a C include
    # edge here instead of minting a row whose sentence would repeat
    # include/static's word for word. A C repo's include reader is
    # therefore named as having run, where a missing member would report
    # the include plane unmeasured on every C repo.
    # "rb" sits in this row the same way: a resolved
    # `require_relative` IS a static include -- a literal path read from
    # the source text, spliced in at include time, never varying at
    # runtime -- the identical claim this row already makes. Without the
    # member a Ruby repo's include lane would report the include
    # plane unmeasured despite having drawn every one of its edges.
    # "go" joins this row the same way. A Go `import`
    # names a package path, and the ONE class this tier resolves -- an
    # import whose prefix matches go.mod's own `module` line -- is a
    # literal statement made in the repo, read from the source text and
    # fixed at compile time, which is exactly this row's claim. Everything
    # else (stdlib, external modules) is HELD and counted, never guessed,
    # because what it reaches is decided by a toolchain path this scan
    # cannot see. Without the member a Go repo's include lane would report
    # the include plane unmeasured on every repo it drew edges for.
    "include/static": frozenset({"jsp", "c", "rb", "cpp", "go"}),
    "include/import.py": frozenset({"py"}),
    "include/import.js": frozenset({"js"}),
    # langs.py's java LangSpec declares
    # include_lane=True -- the row sits beside its import.py/
    # import.js siblings, same shape, one reader language.
    "include/import.java": frozenset({"java"}),
    "include/require": frozenset({"js"}),
    "include/dynamic": frozenset({"jsp"}),
    "include/reexport": frozenset({"js"}),
    "include/dynamic-import": frozenset({"js"}),
    "include/member-resolved": frozenset({"js"}),
    # The Java exact-evidence call tiers (constructor resolution,
    # static-receiver resolution, static-import binding) record PROVEN
    # rows into this same "calls" kind: no new kind key, no new lang
    # tag, no new symbol kind, and no new blind-prose word crosses the
    # wall for them, so nothing about them enters this mirror or the
    # DIFFED_FACT_NAMES set. Their twelve coverage keys -- the nine
    # refusal/correction counters (java_ctor_target_missing,
    # java_ctor_qualified_unresolved, java_expr_new_refused,
    # java_static_receiver_undeclared,
    # java_static_receiver_multisegment, java_static_import_overrides,
    # java_static_import_target_missing,
    # java_declaration_window_refused, java_annotation_window_refused)
    # and the java_call_counter_samples/_files/_samples_omitted
    # attribution trio -- are engine-side coverage keys with no
    # product-side reader. A matched-marked calls carrier would be its
    # OWN registry kind row, with its own entry here beside this one.
    # "c" is in this row for the C call lane (langs.py's c LangSpec
    # declares call_lane=True and edges.py builds C its own definer pool):
    # without the member a C repo would be told the calls reader never
    # heard of C.
    # "rb" is in this row the same way: langs.py's rb
    # LangSpec declares call_lane=True and edges.py builds Ruby its own
    # definer pool.
    "calls": frozenset({"jsp", "java", "py", "js", "c", "rb", "cpp", "go"}),
    "reference/script": frozenset({"jsp"}),
    "route/mount": frozenset({"py", "js"}),
    "ui/component-use": frozenset({"js"}),
    "net/fetch-route": frozenset({"js", "py"}),
    "ui/component-use-matched": frozenset({"js"}),
    "event/emit": frozenset({"js"}),
    "table/read": frozenset({"sql", "js", "py", "jsp"}),
    "table/write": frozenset({"sql", "js", "py", "jsp"}),
    "table/ddl": frozenset({"sql", "js", "py", "jsp"}),
}


# ===========================================================================
# Product-side mirror -- the _GRAMMAR_EXTS set, a hand-kept copy of
# ambitgraph/symbols.py's _LANG_FOR_EXT key set (exactly the extensions
# with a real comment-blanking grammar). Unlike JS_LANGS/PY_LANGS/ROUTEDNESS_LANGS above, this
# set carries NO reader-tolerance members: it is a copy of the ENGINE's own
# key set (every ambitgraph/langs.py LangSpec's naming_exts, unioned), not
# a copy of a possibly-foreign `lang` value's vocabulary.
# ===========================================================================
_GRAMMAR_EXTS = frozenset({
    ".jsp", ".jspf", ".java", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx",
    ".py", ".sh", ".sql", ".c", ".h", ".rb",
    # C++. ".h" is already here via the "c" tag and stays there: a `.h`
    # file's language is a per-FILE fact, not an extension-level one.
    ".cpp", ".cc", ".hpp", ".hh",
    # Swift -- the identical edit the mirror-diff test demands
    # whenever a LangSpec's naming_exts grows.
    ".swift",
    # Go -- the same edit, for the eleventh grammar. Go has a blanking
    # grammar, so `.go` belongs here and grammarless_table_trigger does not
    # fire on Go-sourced table facts (with no grammar, blank_comments_only
    # returns text RAW, so a `--` inside a Go comment or string could mint
    # a table fact). Omitting this line does not fail safe: the trigger would
    # report Go's parsed facts as grammarless, which is a FALSE
    # WARNING on the product surface, not a missing one.
    ".go",
    # Rust -- the same edit, for the twelfth grammar. Its LangSpec makes
    # ".rs" belong here, and grammarless_table_trigger does not fire on
    # Rust-sourced table facts.
    ".rs",
})


# ===========================================================================
# The disclosure-gate vocabulary -- THE PER-SENTENCE LANGUAGE
# TAG, product side. It lives here, with every other cross-wall copy.
#
# The engine declares each blind sentence's own languages AT the sentence
# (ambitgraph.symbols.BlindSentence's `langs`, empty meaning the sentence
# holds for every run). That attribute cannot reach this side of the wall:
# this package reads a run's ARTIFACT FILES, and json.loads hands back
# plain strings, so the tag is mirrored here -- the same shape
# ambit_map/registry.py's CALL_BLIND_MATCH already uses, an opening
# fragment of one engine sentence held as a stable anchor.
# tests/test_blind_sentence_langs.py diffs the two declarations entry by
# entry, in both directions, so a sentence tagged on one side and not the
# other is red, never a page quietly telling a reader a law about a
# language it never scanned.
#
# Each row is (anchor, langs): the anchor is a fragment no other blind
# sentence contains, and `langs` is that sentence's own `lang` tags. A
# sentence no row matches is universal and renders on every run.
#
# TWO KINDS OF ANCHOR, one shape. The static sentences
# (ambitgraph.symbols.BLIND_SENTENCES) are anchored on their opening
# words. The C include lane's four sentences are built per scan and carry
# their counts at the END, so each is anchored on the FIXED OPENING PREFIX
# ambitgraph/edges.py declares beside it -- retyped here by value, exactly
# as this module retypes every other engine literal, because the wall
# forbids asking the engine for it. The prefix constants and these rows are
# held equal by the seam tests, never by an import.
#
# The tags are declared, not read off a sentence's English: a guess from the
# prose words would be all-or-nothing and would go wrong in both directions (Java-only
# pages rendering C sentences, C-only pages dropping their own call-coverage
# note), so the tag rows below state each sentence's languages outright.
# ===========================================================================
_JSP_JAVA = frozenset({"jsp", "jspf", "java"})
_C = frozenset({"c"})
# _RB: the identical one-tag alias shape as _C above -- "rb"
# is the only tag any Ruby-declared sentence ever carries.
_RB = frozenset({"rb"})
# _CPP: its OWN set, never `_C` widened -- C's scope sentence
# says definitions are read at column 0 and brace depth 0 only, and the C++
# grammar reads inside namespace and class bodies at any indent.
_CPP = frozenset({"cpp"})
# Go: the import lane's own tag. Go shares no blind sentence with
# any other language -- its ceiling is the module system, which nothing
# else here has.
_GO = frozenset({"go"})
BLIND_SENTENCE_LANGS = (
    ("Java declarations inside JSP scriptlet blocks", _JSP_JAVA),
    ("A Java class whose modifiers are written on their own line", _JSP_JAVA),
    ("A Java method declared inside an ANONYMOUS class body", _JSP_JAVA),
    ("A Java annotation-type declaration", _JSP_JAVA),
    ("A Java declaration with an annotation ANYWHERE on the declaration",
     _JSP_JAVA),
    ("In Java, a constructor or static-receiver call can bind", _JSP_JAVA),
    ("A Java method inherited from a supertype", _JSP_JAVA),
    ("An anonymous class creation over a Java interface or class", _JSP_JAVA),
    ("A Java receiver separated from its method call by a line break",
     _JSP_JAVA),
    ("Java call and type names under four characters", _JSP_JAVA),
    ("For Java, three exact-evidence tiers run before the name-match",
     _JSP_JAVA),
    # The call-coverage sentence names the C lane beside the JSP/Java one:
    # a C-only run draws call edges and must keep the note that says how
    # they were read. Anchor duplicated by value from
    # ambit_map/registry.py's CALL_BLIND_MATCH (this module imports
    # nothing, not even its own package's registry, which imports IT).
    ("call sites are read for the JSP/Java namespace", _JSP_JAVA | _C | _CPP),
    # The C declaration grammar's own gaps (ambitgraph.symbols.
    # BLIND_SENTENCES), anchored on their opening words.
    ("A C `#define` is never read as a symbol", _C | _CPP),
    ("A function that a macro DEFINES is not read at all", _C | _CPP),
    ("Conditional and macro-body text is read exactly as written", _C | _CPP),
    ("A K&R-style C definition", _C),
    ("A C definition is read at column 0 and brace depth 0 only", _C),
    ("A bodied `struct`/`union`/`enum` with no tag", _C | _CPP),
    ("Only definitions are read, never declarations", _C | _CPP),
    # The C include lane's four per-scan sentences, anchored on
    # ambitgraph/edges.py's C_ANGLE_INCLUDE_SENTENCE_PREFIX,
    # C_QUOTED_UNRESOLVED_SYSTEM_SENTENCE_PREFIX,
    # C_QUOTED_UNRESOLVED_ABSENT_SENTENCE_PREFIX and
    # C_QUOTED_UNRESOLVED_SENTENCE_PREFIX, in that order.
    ("Angle-bracket C includes are never drawn", _C | _CPP),
    ("A quoted C include naming a C standard library header", _C | _CPP),
    ("A quoted C include with no candidate anywhere in this scan", _C | _CPP),
    ("A quoted C include this scan does hold a file for, but position "
     "does not license,", _C | _CPP),
    # The Go import lane's three per-scan sentences, anchored on their
    # fixed opening prefixes exactly as C's four above are. Each appears
    # only when its own cause occurred in that scan, so a Go repository
    # with a readable go.mod ships the first alone -- and on a real one
    # that first sentence covers most of the imports, because the
    # standard library and every external module resolve outside the
    # scan. The anchors are the edges.GO_*_SENTENCE_PREFIX constants; a
    # retyped string here would drift from the shipped one silently,
    # which is why the test imports the constants rather than quoting
    # them.
    ("A Go import outside the declared module path is never drawn", _GO),
    ("With no module directive at the scan root, no Go import is drawn",
     _GO),
    ("A Go import inside the declared module naming a directory with no "
     "Go file this scan reads", _GO),
    # The Go CALL lane's held causes, each shipped only on a scan where its
    # own cause occurred. They are separate rows because they are different
    # admissions: the first says the callee is outside the repository, the
    # second that the caller's own text does not say what type the receiver
    # holds, the third that the name is a value the caller's own function
    # bound, the fourth that no module line says which directory an import
    # names, the fifth that a file stays in the lane although the go tool
    # rejects its build constraint.
    ("A Go call qualified by a package outside the declared module", _GO),
    ("A Go call qualified by anything but an import its file binds", _GO),
    ("A Go call to a name its own function binds", _GO),
    ("A Go call qualified by an import, in a scan with no module directive",
     _GO),
    ("A Go call into or out of a file whose build constraint cannot be read",
     _GO),
    # Ruby's own two STATIC, structural gaps (ambitgraph.symbols.
    # BLIND_SENTENCES), anchored on their opening words -- the same
    # shape as the C declaration grammar's own gaps just above.
    ("A Ruby heredoc body, from its opener line", _RB),
    ("A Ruby percent literal (", _RB),
    # C++'s nine STATIC sentences (ambitgraph.symbols.
    # BLIND_SENTENCES), anchored on their opening words -- the same shape
    # as the C and Ruby gaps above. WITHOUT these rows every one of them
    # renders on EVERY run: blind_langs answers frozenset() for a sentence
    # this table does not describe, and empty means universal. The engine
    # sentences and these rows change together, which
    # tests/test_blind_sentence_langs.py enforces.
    ("A C++ definition is read inside namespace and class bodies", _CPP),
    ("A pure virtual declaration (`= 0`) mints no symbol", _CPP),
    ("Overloads — two definitions of one name", _CPP),
    ("A template's parameterization is not read", _CPP),
    ("A `friend` definition written inside a class body", _CPP),
    ("A constructor's member initializer list mints no symbols", _CPP),
    ("A bare call is bound only to a free function", _CPP),
    ("A bare call in a file that spans more than one namespace", _CPP),
    ("A bare call is also held when the evidence is AMBIGUOUS", _CPP),
    ("A `.h` header is read as C++ only when", _CPP),
    ("When NEITHER grammar reads a symbol from a `.h` file", _CPP),
    # The macro-at-definition-position refusal. WITHOUT this row
    # `blind_langs` answers frozenset() for it, empty means universal, and
    # a Python-only or Ruby-only page would state a C++ grammar law about a
    # language that run never scanned.
    ("A macro invocation written where a definition would go", _CPP),
    ("A namespace opened by a macro rather than by the", _CPP),
    ("An enumeration type is not read", _CPP),
    # Ruby's seven PER-SCAN symbol-grammar sentences
    # (ambitgraph.symbols.rb_symbol_blind_sentences), anchored on the
    # fixed prefix constants declared beside that function -- retyped
    # here by value, exactly as the C include lane's four prefixes are
    # above.
    ("A method definition line whose name does not fit any Ruby method "
     "name shape is refused outright", _RB),
    ("A method defined directly on one specific runtime object, or a "
     "singleton class opened on an object other than self, is refused",
     _RB),
    ("A private, protected, or module_function marker changes the "
     "default visibility of every method written after it, a stateful "
     "effect this grammar discloses rather than simulates", _RB),
    ("An attr_accessor, attr_reader, or attr_writer call defines one or "
     "more methods by name that this grammar does not read as symbols",
     _RB),
    ("A define_method, method_missing, class_eval, instance_eval, "
     "alias, or alias_method call can define or rename a method by a "
     "name this grammar cannot predict", _RB),
    ("A class, module, or method opener sharing its physical line with "
     "another statement, separated by a semicolon, is read for its own "
     "name only", _RB),
    ("A method definition found indented with no enclosing class, "
     "module, or singleton scope on the stack sits inside a block "
     "construct this grammar does not track", _RB),
    # Ruby's six PER-SCAN edges.py sentences (the include lane's
    # three, ambitgraph.edges.rb_include_blind_sentences, plus the call
    # ceiling's three, ambitgraph.edges.rb_call_blind_sentences),
    # anchored on their own fixed prefix constants, same discipline.
    ("A require naming a plain load-path string, rather than a "
     "relative file, searches the Ruby runtime load path and is never "
     "drawn as an edge", _RB),
    ("A require_relative naming a file this scan does hold somewhere, "
     "but not at the position this call computes to, draws no edge",
     _RB),
    ("A require_relative naming no file anywhere in this scan draws no "
     "edge", _RB),
    ("Ruby calls need neither a receiver nor parentheses, so an EXACT "
     "count of receiverless, parenless call sites is impossible", _RB),
    ("A method whose name is a setter or an operator can never be "
     "reached by either call site shape this lane recognizes", _RB),
    ("A method name defined in more than one place is dropped from the "
     "call resolution pool entirely rather than guessed at", _RB),
)


def blind_langs(sentence):
    """The `lang` tags one blind sentence is about -- the union of every
    anchor it carries, empty when it names no language at all. Empty is
    the universal answer, not the unknown one: a sentence this vocabulary
    does not describe is a sentence about the instrument, true on every
    run, so it is kept rather than guessed at.

    The one function in this module: it reads only the table right above
    it and the string handed to it, so it stays as dependency-free as
    every literal here."""
    out = set()
    for anchor, tags in BLIND_SENTENCE_LANGS:
        if anchor in sentence:
            out |= tags
    return frozenset(out)
