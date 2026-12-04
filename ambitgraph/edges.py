"""Deterministic edge extraction: includes, references, the cross-symbol
call graph, the inversion contract, and SQL/DDL table reach.
No LLM, no network, no API spend. Called from pipeline.advance()
immediately after symbols.py and BEFORE the first LLM gate, so
results/edges.json is complete on a scan that never runs a single agent.

The frozen output contract is `includes`, `calls`, `tables`, and the ONE
derived rollup, `inbound`, plus two additive sets the contract permits:
`references` (page->script edges, a different kind of edge than
`includes`) and `table_index` (the rollup over `tables`). `tables`/
`table_index` themselves are built by ambitgraph/tables.py and merged
into this artifact here, at the one seam that already owns the output
shape.

`calls` carries a Python bare-name lane alongside the JSP/Java
namespace, built from an ast-based pass (ambitgraph/pycalls.py) that
shares this module's own unique-definer/ambiguous-drop/self-skip/edge_calls_cap
aggregation -- see build_call_graph's two loops below.

Each `calls` row's `via_symbols` is a sorted, VIA_SYMBOLS_CAP-capped
sample of the names a site was recorded under; `sites_by_symbol` splits
the same sites by the CALLEE'S OWN SYMBOL-ROW NAME, UNCAPPED, mapping
every such name to its own site count and summing to the row's `n_sites`
by construction. The two agree in every lane but the C++ namespace tier,
where `via_symbols` keeps the bare call text and the sites_by_symbol key
is the qualified definer row (`shapes::clamp_width`), so a reader must
index sites_by_symbol by the callee's row name and never by a name taken
out of via_symbols. A reader attributing sites to the callee's own
functions needs via_symbols' cap only until it reads sites_by_symbol.

The C lanes add a C `#include` grammar (position licenses drawing -- two
resolution passes, a three-way unresolved split by cause, and angle
includes never drawn) and a C call lane with its OWN definer pool, read
at brace depth >= 1 only. Every language with a call grammar runs its own
pool except jsp and java, which share one because they share one
namespace -- _SHARED_POOL_LANGS below is the declaration of exactly that.
"""
import bisect
import posixpath
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from . import codelib
from . import jscalls
from . import langs
from . import pycalls
from . import symbols as sym
from . import tables as sql_tables
from .explain import count_word     # ambitgraph/explain.py: the package's one word chooser
from .inventory import counted_coverage_bounds, unknown_coverage_bounds

INSTRUMENT = {"name": "ambitgraph.edges", "version": __version__}

# Names shorter than 4 characters are excluded from the call lane (the
# call-site pattern requires {3,} after the first character).
MIN_CALL_NAME_LEN = 4
VIA_SYMBOLS_CAP = 8
AMBIGUOUS_SAMPLE_CAP = 20
# Same cap-states-its-remainder idiom as AMBIGUOUS_SAMPLE_CAP above and
# codelib.py's _EXPORT_BOUND_FILES_CAP -- coverage.parse_errors stays the
# TRUE total, only the file list is capped, and parse_error_files_omitted
# names exactly what the cap cut.
PARSE_ERROR_SAMPLE_CAP = 20

# ---------------------------------------------------------------------
# What the Python call lanes refuse, and what they never read at all.
#
# THESE TWO TABLES ARE THE SINGLE SOURCE OF BOTH THE COUNTERS AND THE
# WORDS. The coverage block's per-reason counters are initialized from the
# first one, and the sentence a page shows a reader is BUILT from both
# below -- so a refusal cannot be added without the words that disclose
# it, and no shape can be named to a reader that the engine does not treat
# that way. A sentence written by hand beside code drifts when the code
# moves; generating it is the only form that cannot.
#
# A phrase here is read by a stranger looking at a function with no
# callers, asking why. It says what was refused, never how the pass is
# built.
PY_COUNTED_REFUSALS = (
    # the bare lane: a call written as a plain name
    ("py_call_unbound",
     "a bare name no scope binds, which may be a builtin or a global this "
     "pass cannot see"),
    ("py_call_under_star_import",
     "a bare name no scope binds where a star import of a file in this scan "
     "could have carried it in"),
    ("py_call_import_unresolved",
     "a name bound by an import this scan cannot resolve to a file it holds"),
    ("py_call_self_import",
     "a name bound by an import of the calling file itself"),
    ("py_call_not_defined_in_target",
     "a name the imported file does not bind as a module-level function or "
     "class -- it re-exports the name from somewhere else, or binds it as a "
     "value, and no hop is followed either way"),
    ("py_call_target_binding_mixed",
     "a name the imported file defines AND also binds by something that is "
     "not a definition -- an import, or a value -- so what a call reaches "
     "may not be that definition, and may not be in that file at all; a "
     "name the file merely defines twice still draws, since either "
     "definition is in the same file"),
    ("py_call_target_not_python",
     "a name imported from a file this scan holds that is not Python, which "
     "only a scan admitting files with no extension can reach"),
    ("py_call_target_unreadable",
     "a name imported from a Python file this pass could not read, so what "
     "that file defines is unknown rather than absent"),
    ("py_call_target_definition_not_top_level",
     "a name the imported file does define, but somewhere other than the "
     "top level of the file -- inside a block, or under a declaration that "
     "hands the name to the module scope from elsewhere -- and only a "
     "top-level definition is read as a module-level one"),
    ("py_call_shadowed",
     "a name the nearest scope that binds it rebinds over an import an "
     "outer scope would otherwise have supplied -- that nearer scope may be "
     "an enclosing function rather than the one the call sits in"),
    ("py_call_binding_ambiguous",
     "a name one scope binds twice, so no single binding answers the call"),
    ("py_call_type_checking_only",
     "a name bound only under TYPE_CHECKING, which never runs"),
    ("py_call_module_path_ambiguous",
     "a name whose import names no one file -- either something that exists "
     "both as a module and as a package, or a dot-only relative import that "
     "landed on a plain module rather than a package's own file"),
    ("py_call_same_file_name_rebound",
     "a call to one of this file's own functions whose name the module scope "
     "binds more than once"),
    # the attribute lane: a call written as receiver.name()
    ("py_attr_call_shadowed",
     "a receiver the nearest scope that binds it rebinds over an import an "
     "outer scope would otherwise have supplied, which may be an enclosing "
     "function rather than the one the call sits in"),
    ("py_attr_binding_ambiguous",
     "a receiver one scope binds twice"),
    ("py_attr_type_checking_only",
     "a receiver bound only under TYPE_CHECKING"),
    ("py_attr_receiver_unbound",
     "a receiver nothing in the calling file binds"),
    ("py_attr_receiver_under_star_import",
     "a receiver nothing binds where a star import could have carried it in"),
    ("py_attr_import_unresolved",
     "a receiver bound by an import this scan cannot resolve to a file it "
     "holds"),
    ("py_attr_self_import",
     "a receiver that resolves to the calling file itself"),
    ("py_attr_receiver_not_module",
     "a receiver that resolves to something other than a module this scan "
     "holds"),
    ("py_attr_submodule_not_imported",
     "a receiver naming a submodule the calling file never imported"),
    ("py_attr_package_attribute_shadows_module",
     "a receiver whose package binds that name itself rather than leaving "
     "its own submodule standing"),
    ("py_attr_package_unreadable",
     "a receiver whose package this pass could not read, so what that "
     "package binds is unknown rather than absent"),
    ("py_attr_module_path_ambiguous",
     "a receiver naming something that exists both as a module and as a "
     "package"),
    ("py_attr_not_defined_in_target",
     "a name the resolved module does not bind as a module-level function "
     "or class"),
    ("py_attr_target_binding_mixed",
     "a name the resolved module defines AND also binds by an import or a "
     "value, so what a call reaches may not be that definition"),
    ("py_attr_target_not_python",
     "a name reached through a file this scan holds that is not Python"),
    ("py_attr_target_unreadable",
     "a name reached through a Python file this pass could not read, so "
     "what that file defines is unknown rather than absent"),
    ("py_attr_target_definition_not_top_level",
     "a name the resolved module does define, but somewhere other than the "
     "top level of the file"),
)

# The shapes that reach NO counter. Each entry is (id, phrase, site) and the
# SITE IS LOAD-BEARING: it names the function and the guard where that shape
# stops, so a declared silence is bound to code exactly as a counted refusal
# is bound to the arm that emits it. Each entry names its site because a
# shape disclosed in prose alone is tied to no code, and nothing could
# contradict it; with the site named, tests walk these
# sites and fail if one stops existing, or if one starts counting.
#
# They divide by mechanism, and the phrases say which:
#   * NEVER RECORDED -- the extraction pass declines to make a call site at
#     all, so nothing downstream could count it;
#   * RECORDED, RESOLVED, THEN DROPPED -- a real site the call graph reads
#     and refuses without a counter. These are NOT absent by construction.
PY_SILENT_SHAPES = (
    ("receiver_is_not_a_plain_chain",
     "a receiver that is a call's result or a subscript rather than a plain "
     "name or attribute chain, which is never recorded as a call site",
     ("pycalls.py", "_ScopeBuilder._record_call", "_pure_chain returns None")),
    ("called_expression_is_not_a_name",
     "a called expression that is itself a call rather than a name or an "
     "attribute, which is never recorded as a call site",
     ("pycalls.py", "_ScopeBuilder._record_call", "func is neither Name nor Attribute")),
    ("bare_call_to_a_local_callable",
     "a bare call to a name the calling scope binds itself -- a parameter, a "
     "local holding a callable, a nested definition or a method -- which is "
     "read and resolved and then dropped, never counted",
     ("edges.py", "build_call_graph", 'bare lane: resolution == "local"')),
    ("attribute_call_on_a_local_receiver",
     "an attribute call whose receiver is a local rather than a module -- "
     "self.x() and obj.m() among them -- which is read and resolved and then "
     "dropped, never counted",
     ("edges.py", "build_call_graph", 'attribute lane: resolution == "local"')),
)

# Limits the artifact DISCLOSES about itself rather than counts as refusals.
# Same derivation law as the tables above: the key carries the words, the
# sentence is built from them, and nothing about a limit is written twice.
PY_DISCLOSED_LIMITS = (
    # The four refusals are named outright, rather than summarised, so that a
    # consumer filtering ANY of them can see that one shape decides all four.
    ("module_level_definition_shape_decides_four_refusals",
     "one reading of what a module-level definition IS -- only a definition "
     "written at the top level of its own file, never one inside a block -- "
     "decides four of the refusals above at once, so py_call_not_defined_in_"
     "target, py_call_target_definition_not_top_level, py_attr_not_defined_"
     "in_target and py_attr_target_definition_not_top_level move together "
     "with that single shape rather than as four independent facts"),
)

_PY_COUNTED_CLAUSE = "; ".join(phrase for _token, phrase in PY_COUNTED_REFUSALS)
_PY_LIMITS_CLAUSE = "; ".join(phrase for _key, phrase in PY_DISCLOSED_LIMITS)
_PY_SILENT_CLAUSE = "; ".join(phrase for _shape, phrase, _site in PY_SILENT_SHAPES)

# ---------------------------------------------------------------------
# coverage.blind -- the call-graph sentence in its mandated wording, and
# plain words elsewhere (nested-reference-skipped; tables.py contributes
# its own zero-DDL and known-limitation sentences, folded in below).
# ---------------------------------------------------------------------
CALL_GRAPH_BLIND_SENTENCE = sym.BlindSentence(
    # no apostrophe/quote/&/</> here on purpose -- this sentence is
    # rendered unescaped-vs-escaped-compared by ambit_map's graph/library
    # pages (their callers do a raw substring check against HTML-escaped
    # output), the same discipline every other sentence in this module
    # follows. The opening clause up to "JSP/Java namespace" is a STABLE
    # PREFIX -- ambit_map/registry.py's CALL_BLIND_MATCH anchors on it
    # verbatim; do not reword that opening without re-pinning the anchor
    # (with a citation comment) and running the ambit_map suite.
    #
    # The sentence names every CLASS of dropped call, never a corpus count
    # (those numbers are not carried in shipped strings): attribute/method
    # calls, dynamic call targets, class instantiation, re-export/pass-
    # through chains, and unparseable files. Scope-shadowed rebinding of an
    # imported name is a real gap not structurally ruled out -- disclosed
    # here, not fixed.
    #
    # The parenthetical describes what an edge CAN come from rather than a
    # route that dead-ends: a same-file def binds a name too but always
    # resolves back to the caller and self-skips, so it never yields an
    # edge.
    #
    # The rebinding clause names every case, including a later module-level
    # reassignment of the same name after the import -- same disclosed-not-
    # fixed disposition as the rest. The anchored opening (everything up to
    # "JSP/Java namespace") stays byte-unchanged per the anchor contract
    # above. Everything AFTER the anchor stays free of the standalone words
    # JSP and Java: the graph page's no-edges note renders this sentence
    # RAW on runs of any language mix (ambit_map/graph.py reads the
    # unfiltered blind list), and the render law strips only the anchor
    # itself before checking those words -- so the Java tier detail lives
    # in JAVA_CALL_TIER_SENTENCES below, which the library page's language
    # filter drops on a run with no java unit, and this sentence's
    # parenthetical only points at it in neutral words.
    "call sites are read for the JSP/Java namespace (name-match last; "
    "the exact-evidence tiers that run before it carry their own blind "
    "sentence) "
    "and Python calls -- an edge is emitted only where the name a call "
    "uses is bound, in the scope the call sits in, by exactly one "
    "statically-resolved repo import, and the imported file itself "
    "defines that name at module level as a function or a class: a bare "
    "call through `from X import name`, or a module call (X.name()) "
    "through `import X` or `from pkg import mod`. A call to a name the "
    "file itself defines never yields an edge, and is reported one of two "
    "ways: counted inside that file when the module scope binds the name "
    "exactly once by a definition, and counted in this coverage block "
    "when the module scope binds it more than once, since no single "
    "definition answers such a call. Never guessed, "
    "always blind. Two kinds of silence, told apart because a reader "
    "summing this block needs to know which is which. First, the shapes "
    "that reach no counter here at all, so their sites are in none of the "
    "numbers below: " + _PY_SILENT_CLAUSE + ". Second, "
    "every site that does reach resolution and is then refused, each "
    "counted under its own name in this coverage block: "
    + _PY_COUNTED_CLAUSE + ". One limit this block discloses about itself "
    "rather than counts: " + _PY_LIMITS_CLAUSE + ". A file this pass could not parse, "
    "or whose nesting the parser could not follow, contributes no "
    "facts at all, the same as a file never read. A "
    "JavaScript/TypeScript bare-name call site is read the same way: an "
    "edge is emitted only for a name bound, in the calling file itself, "
    "by a static default, named, or CommonJS-destructured import (never "
    "a namespace import, a type-only import or specifier, a dynamic "
    "import, a side-effect import, or a bare require(...) -- none of "
    "these bind a directly-callable name and none is ever a resolution "
    "key), whose specifier resolves in exactly one hop -- relative-path "
    "extension/index completion, or a tsconfig.json path alias, first "
    "declared target only -- to a repo file, and whose original "
    "exported identifier -- never a local alias -- is a repo-unique "
    "function-kind definer agreeing with that resolved file; a class "
    "method or an object-literal method-shorthand property is counted "
    "only to make name-collision honest, never itself a resolution "
    "target, the same rule already applied to Python above. Never "
    "guessed, always blind: a JS/TS attribute or method call (obj.x(), "
    "this.x(), ns.x() for a namespace import) and a JSX component tag, "
    "neither read as a call at all; a bound name only ever passed by "
    "reference (a callback, an HOC argument, a JSX prop) and never "
    "itself invoked; a class instantiation (new MyClass(), or a bare "
    "MyClass() acting as a constructor), since the definer pool holds "
    "functions and methods only, never classes; a name re-exported from "
    "a barrel/index file rather than defined where the import itself "
    "points, since only one import hop is ever followed; an anonymous "
    "default export -- an arrow function, an unnamed class body, or a "
    "plain object or literal value with no identifier attached -- which "
    "has no name to resolve to; a module "
    "specifier that is a bare package name or an alias not declared in "
    "tsconfig.json compilerOptions.paths, since a framework-injected "
    "alias (Next.js, webpack, Vite, Docusaurus config) is invisible by "
    "design, not a bug; and a call genuinely written inside a "
    "template-literal ${...} interpolation, lost the same way a call "
    "inside an ordinary string literal is lost, since the blanking pass "
    "treats the whole literal as one opaque span. A call site whose "
    "name is shadowed by a real function parameter or destructuring "
    "pattern in the very scope that call site sits in is refused, not "
    "guessed; whether that shadowing scope is genuinely reached at "
    "runtime before the call site executes is a separate question this "
    "pass cannot answer, and stays disclosed, not fixed, the same "
    "disposition as the Python rebinding gap above. A name rebound by a "
    "nested let declaration or a nested function declaration inside a "
    "deeper scope is read by neither symbol tier and is not itself "
    "detected as a shadow the way a parameter or destructuring binding "
    "is -- today it is refused only when that same rebinding happens to "
    "also make the name ambiguous somewhere else in the repo, never by "
    "direct design; disclosed, not fixed, the same reachability gap as "
    "the parameter shadow above. A specifier whose written case differs "
    "from the real on-disk case of the file it would resolve to is "
    "refused, not resolved, even on a case-insensitive filesystem where "
    "the same specifier would genuinely resolve at build time -- a "
    "safe-direction miss, never a false edge, disclosed rather than "
    "silently chased. A JS/TS file this "
    "pass could not read at all -- an unreadable file, never a "
    "genuinely empty one -- contributes no facts, the same as a file "
    "never read.",
    # The name-match tier this sentence opens on is read for the JSP/Java
    # namespace and for C, so a run holding any one of those languages is
    # a run this sentence is about; C carries no separate call-coverage
    # sentence of its own, and dropping this one would leave a C-only page
    # silent about the tier that drew its call edges.
    # "cpp" is included because the C++ call lane draws its edges through
    # this same tier, so a C++-only run must keep the note that says HOW
    # they were read. Same reason C is here.
    langs=frozenset({"jsp", "jspf", "java", "c", "cpp"}))
NESTED_REFERENCE_SENTENCE = (
    "a script/href reference nested one or more directories below a "
    "declared asset root is not tracked as one of our units -- only "
    "files directly inside the root are references."
)
# Unconditional, the same "classes, never corpus counts" discipline
# CALL_GRAPH_BLIND_SENTENCE follows -- safe to state regardless of
# whether this scan has any JS/TS files at all, mirroring that sentence's
# own always-present JS/Python paragraphs.
#
# Kept deliberately terse: the zero-unit library page has a hard
# render-law byte ceiling (tests/_render_law.py; drawn=0 collapses the
# per-unit allowance to its floor), which is unconditionally enforced on
# every page kind. The substrings a test pins ("re-export",
# "dynamic import", "side-effect", "member_resolved") are all present.
JS_GRAMMAR_BLIND_SENTENCE = (
    "re-export/dynamic import/side-effect -> edge or refusal, "
    "never silence; member_resolved traces re-export chains, refused "
    "past bound."
)
# Same "classes, never corpus counts" discipline and the same render-law
# byte-budget concern that keeps JS_GRAMMAR_BLIND_SENTENCE above short --
# kept comparably terse on purpose.
SITE_FACTS_BLIND_SENTENCE = (
    "fetch/axios/requests/httpx, EventEmitter/postMessage/CustomEvent, "
    "JSX tags -- literal only, else refused; DOM built-ins never a channel."
)
# The Java exact-evidence call tiers' own disclosure sentences. Each
# carries the jsp/java tag: these are laws about the Java namespace
# alone, so a run holding no unit of it must never be told them, and the
# tag is what says so -- the prose wording is free of the filter's reach.
# The tier-naming sentence sits HERE and not inside
# CALL_GRAPH_BLIND_SENTENCE's parenthetical because that sentence also
# reaches the graph page's no-edges note untagged-and-unfiltered on runs
# of every language mix, while this list is tag-filtered wherever it
# renders. Same no-apostrophe/quote/&/</> discipline as
# CALL_GRAPH_BLIND_SENTENCE above (rendered unescaped-vs-escaped-
# compared), and the same classes-never-corpus-counts rule.
JAVA_CALL_TIER_SENTENCES = (
    sym.BlindSentence(
        "In Java, a constructor or static-receiver call can bind through "
        "the imports and package of the calling file even when the name is "
        "declared in several files; in Python and JavaScript/TypeScript a "
        "globally-ambiguous name is refused outright, never narrowed per "
        "caller.",
        langs=frozenset({"jsp", "jspf", "java"})),
    sym.BlindSentence(
        "A Java method inherited from a supertype binds to the file that "
        "declares it -- a static call written through a subclass may draw "
        "to the parent file; when the declaring file is outside the scan, "
        "nothing draws.",
        langs=frozenset({"jsp", "jspf", "java"})),
    sym.BlindSentence(
        "An anonymous class creation over a Java interface or class -- new "
        "Face() with a body -- draws to the file declaring that type; the "
        "type is referenced, no method in that file is invoked, and the "
        "body that runs belongs to the calling file.",
        langs=frozenset({"jsp", "jspf", "java"})),
    sym.BlindSentence(
        "A Java receiver separated from its method call by a line break "
        "falls to the name-match tier; formatting, not semantics, decides "
        "which tier reads such a site.",
        langs=frozenset({"jsp", "jspf", "java"})),
    sym.BlindSentence(
        "Java call and type names under four characters are invisible to "
        "the call lane entirely.",
        langs=frozenset({"jsp", "jspf", "java"})),
    sym.BlindSentence(
        "For Java, three exact-evidence tiers run before the name-match "
        "tier: an unqualified constructor site whose type name resolves "
        "through the calling file itself -- its own imports and package, "
        "its own declared types suppressing every outward binding of a "
        "name they claim -- to a file whose symbols declare the type; a "
        "static call through a single-segment receiver resolved the same "
        "way, recorded only when that file itself declares the method; and "
        "a bare call bound by a single-static import; a tier that refuses "
        "falls through, every refusal is counted, and the name-match tier "
        "runs last, unchanged -- for JSP, name-match only.",
        langs=frozenset({"jsp", "jspf", "java"})),
)

# The C include lane's own disclosures. Unlike every sentence above, each
# of these CARRIES ITS NUMBER: a held or refused include is disclosed
# with the count it stands for, so a reader can tell one quoted header
# the toolchain owns from four hundred of them. That makes the sentences
# DATA-DEPENDENT -- they are built per scan by c_include_blind_sentences
# below and appear only when the cause they name actually occurred, the
# same conditional posture NESTED_REFERENCE_SENTENCE and the inert-
# asset_roots note already have.
#
# Each sentence opens on a FIXED PREFIX declared beside it: the count
# lives at the END, so the opening bytes stay stable across scans and the
# product-side tag mirror (an (anchor, langs) row) has something constant
# to anchor on -- the same stable-anchor contract CALL_BLIND_MATCH holds
# over CALL_GRAPH_BLIND_SENTENCE. Same no-apostrophe/quote/&/</>
# discipline as every sentence above (they are rendered
# unescaped-vs-escaped-compared), and the wording law's banned `unread`
# stem is avoided: these files ARE read, only these connections are not
# drawn.
C_ANGLE_INCLUDE_SENTENCE_PREFIX = (
    "Angle-bracket C includes are never drawn")
C_QUOTED_UNRESOLVED_SYSTEM_SENTENCE_PREFIX = (
    "A quoted C include naming a C standard library header")
C_QUOTED_UNRESOLVED_ABSENT_SENTENCE_PREFIX = (
    "A quoted C include with no candidate anywhere in this scan")
C_QUOTED_UNRESOLVED_SENTENCE_PREFIX = (
    "A quoted C include this scan does hold a file for, but position "
    "does not license,")


def c_include_blind_sentences(coverage: dict) -> list:
    """The C include lane's disclosures for ONE scan, in a fixed order,
    each present only when its own cause occurred. `coverage` is the
    same counter cell extract_includes_for_file mutates in place (the
    import_coverage dict build_edges_artifact threads through), so every
    number quoted here is the one the artifact also publishes as a
    coverage key -- a shipped string and a machine-readable count that
    can never disagree, because they are the same value read once.

    THE ANGLE SENTENCE CARRIES ITS OWN HONESTY SPLIT: an angle include is
    held whether or not this scan happens to hold a file by that name, and
    a bare held count would read as that many missing connections even
    when NONE of them names anything in the repo. So the sentence states
    how many of them do."""
    out = []
    angle = coverage.get(C_ANGLE_HELD, 0)
    if angle:
        in_repo = coverage.get(C_ANGLE_NAMING_IN_REPO, 0)
        split = (f"none of them naming a file this scan holds"
                 if not in_repo
                 else f"{in_repo} of them naming a file this scan holds")
        out.append(sym.BlindSentence(
            f"{C_ANGLE_INCLUDE_SENTENCE_PREFIX}: the toolchain search "
            f"path decides what they reach, and a name matching inside "
            f"this scan is not evidence the compiler reached that file. "
            f"Held on this scan: {angle}, {split}.",
            langs=frozenset({"c", "cpp"})))
    system = coverage.get(C_QUOTED_UNRESOLVED_SYSTEM, 0)
    if system:
        out.append(sym.BlindSentence(
            f"{C_QUOTED_UNRESOLVED_SYSTEM_SENTENCE_PREFIX} is resolved by "
            f"the toolchain search path rather than by position, so no "
            f"edge is drawn for it; imported third-party code quotes its "
            f"own system headers, and this is not an error row. Held on "
            f"this scan: {system}.",
            langs=frozenset({"c", "cpp"})))
    absent = coverage.get(C_QUOTED_UNRESOLVED_ABSENT, 0)
    if absent:
        out.append(sym.BlindSentence(
            # THREE causes reach this bucket, and the sentence names all
            # three: a sentence that lists two of them reads as a closed
            # set, and the third -- an ordinary third-party header the
            # scan simply does not hold -- is the commonest of them on a
            # repository that vendors nothing.
            f"{C_QUOTED_UNRESOLVED_ABSENT_SENTENCE_PREFIX} draws no edge: "
            f"the target is generated at build time, or it lives in a "
            f"directory this scan excludes, or it is a header from outside "
            f"this repository that the C standard list does not name. Held "
            f"on this scan: {absent}.",
            langs=frozenset({"c", "cpp"})))
    unresolved = coverage.get(C_QUOTED_UNRESOLVED, 0)
    if unresolved:
        out.append(sym.BlindSentence(
            f"{C_QUOTED_UNRESOLVED_SENTENCE_PREFIX} draws no edge: a "
            f"one-segment name is licensed only from the including "
            f"directory, never by matching a header of that name "
            f"elsewhere, and a multi-segment path must end exactly one "
            f"file in the scan. Position licenses an include edge; a name "
            f"match alone never does. Held on this scan: {unresolved}.",
            langs=frozenset({"c", "cpp"})))
    return out


# ===========================================================================
# The Ruby include lane's own disclosures. Same
# fixed-prefix-plus-count shape as c_include_blind_sentences just above --
# each sentence carries the exact number the coverage dict beside it
# publishes, present only when its own cause occurred on this scan.
# ===========================================================================
RB_REQUIRE_LOADPATH_SENTENCE_PREFIX = (
    "A require naming a plain load-path string, rather than a relative "
    "file, searches the Ruby runtime load path and is never drawn as an "
    "edge")
RB_REQUIRE_RELATIVE_UNRESOLVED_SENTENCE_PREFIX = (
    "A require_relative naming a file this scan does hold somewhere, "
    "but not at the position this call computes to, draws no edge")
RB_REQUIRE_RELATIVE_UNRESOLVED_ABSENT_SENTENCE_PREFIX = (
    "A require_relative naming no file anywhere in this scan draws no "
    "edge")


def rb_include_blind_sentences(coverage: dict) -> list:
    """The Ruby include lane's disclosures for ONE scan, in a fixed
    order, each present only when its own cause occurred. `coverage` is
    the same counter cell extract_includes_for_file mutates in place
    (the import_coverage dict build_edges_artifact threads through), so
    every number quoted here is the one the artifact also publishes as a
    coverage key.

    THE HELD SENTENCE CARRIES ITS OWN HONESTY SPLIT, the identical shape
    the C angle-include sentence uses: a `require` is held whether or not
    this scan happens to hold a file by that name, and a bare held count
    would read as that many missing connections even when at most a
    handful of them could ever be drawn."""
    out = []
    held = coverage.get(RB_REQUIRE_LOADPATH_HELD, 0)
    if held:
        naming_in_repo = coverage.get(RB_REQUIRE_NAMING_IN_REPO, 0)
        split = (f"none of them naming a file this scan holds"
                if not naming_in_repo
                else f"{naming_in_repo} of them naming a file this scan "
                     f"holds")
        out.append(sym.BlindSentence(
            f"{RB_REQUIRE_LOADPATH_SENTENCE_PREFIX}, regardless of "
            f"whether some file in this scan happens to share its name "
            f"— position licenses drawing an edge, a name match never "
            f"does. Held on this scan: {held}, {split}.",
            langs=frozenset({"rb"})))
    unresolved = coverage.get(RB_REQUIRE_RELATIVE_UNRESOLVED, 0)
    if unresolved:
        out.append(sym.BlindSentence(
            f"{RB_REQUIRE_RELATIVE_UNRESOLVED_SENTENCE_PREFIX}: a name "
            f"match elsewhere in the tree is never substituted for the "
            f"directory the requiring file itself sits in. Held on this "
            f"scan: {unresolved}.",
            langs=frozenset({"rb"})))
    absent = coverage.get(RB_REQUIRE_RELATIVE_UNRESOLVED_ABSENT, 0)
    if absent:
        out.append(sym.BlindSentence(
            f"{RB_REQUIRE_RELATIVE_UNRESOLVED_ABSENT_SENTENCE_PREFIX}: "
            f"the target may be generated at build time, live outside "
            f"the bounds this scan admits, or simply not exist in this "
            f"tree. Held on this scan: {absent}.",
            langs=frozenset({"rb"})))
    return out


# ===========================================================================
# THE RUBY CALL CEILING: three facts about what the Ruby call
# lane structurally cannot reach, each with its own count. Unlike the
# include lane above, no per-file loop already threads these through a
# coverage dict -- build_edges_artifact computes them once, straight from
# `files`, and publishes them as flat coverage keys (see that function),
# which is what this reads.
# ===========================================================================
RB_CALL_BARE_LOWER_BOUND = "rb_call_bare_lower_bound"
RB_CALL_SHAPE_UNREACHABLE = "rb_call_shape_unreachable_definers"
RB_CALL_DEFINER_POOL_DISTINCT = "rb_call_definer_pool_distinct"
RB_CALL_DEFINER_POOL_AMBIGUOUS = "rb_call_definer_pool_ambiguous"

RB_CALL_BARE_LOWER_BOUND_SENTENCE_PREFIX = (
    "Ruby calls need neither a receiver nor parentheses, so an EXACT "
    "count of receiverless, parenless call sites is impossible")
RB_CALL_SHAPE_UNREACHABLE_SENTENCE_PREFIX = (
    "A method whose name is a setter or an operator can never be "
    "reached by either call site shape this lane recognizes")
RB_CALL_AMBIGUOUS_SHARE_SENTENCE_PREFIX = (
    "A method name defined in more than one place is dropped from the "
    "call resolution pool entirely rather than guessed at")


GO_IMPORT_EXTERNAL_SENTENCE_PREFIX = (
    "A Go import outside the declared module path is never drawn")
GO_MODULE_UNDECLARED_SENTENCE_PREFIX = (
    "With no module directive at the scan root, no Go import is drawn")
GO_IMPORT_INMODULE_ABSENT_SENTENCE_PREFIX = (
    "A Go import inside the declared module naming a directory with no "
    "Go file this scan reads")
GO_CALL_EXTERNAL_HELD_SENTENCE_PREFIX = (
    "A Go call qualified by a package outside the declared module")
GO_CALL_RECEIVER_HELD_SENTENCE_PREFIX = (
    "A Go call qualified by anything but an import its file binds")
GO_CALL_SHADOWED_SENTENCE_PREFIX = (
    "A Go call to a name its own function binds")
GO_CALL_MODULE_UNDECLARED_SENTENCE_PREFIX = (
    "A Go call qualified by an import, in a scan with no module directive")
GO_CALL_CONSTRAINT_UNREAD_SENTENCE_PREFIX = (
    "A Go call into or out of a file whose build constraint cannot be read")


def go_include_blind_sentences(coverage: dict) -> list:
    """The Go import lane's disclosures for ONE scan, fixed order, each
    present only when its own cause occurred -- the same shape as
    c_include_blind_sentences and rb_include_blind_sentences above, and
    reading the same counter cell extract_includes_for_file mutates, so
    every number quoted here is the value the artifact publishes as a
    coverage key. One value read once; a shipped sentence and a
    machine-readable count that cannot disagree.

    THE EXTERNAL SENTENCE CARRIES THE HONESTY SPLIT, exactly as C's angle
    sentence does. A Go import is held whether or not this scan happens
    to hold a directory by that name, and a bare held count would read as
    that many missing connections even when NONE of them names anything
    here. On a real Go repository the held count is most of the imports,
    because the standard library and every external module resolve
    outside the scan -- so the split is not a nicety, it is the
    difference between refusing to guess and refusing to see.
    """
    out = []
    external = coverage.get(GO_IMPORT_EXTERNAL_HELD, 0)
    if external:
        in_repo = coverage.get(GO_IMPORT_NAMING_IN_REPO, 0)
        split = ("none of them naming a directory this scan holds"
                 if not in_repo
                 else f"{in_repo} of them naming a directory this scan holds")
        out.append(sym.BlindSentence(
            f"{GO_IMPORT_EXTERNAL_SENTENCE_PREFIX}: a Go import is a "
            f"package path, and what it reaches is decided by the module "
            f"system -- GOROOT for the standard library, the module cache "
            f"or a vendor tree for everything else -- none of which this "
            f"scan can see. Only an import whose prefix matches the module "
            f"directive in go.mod is licensed by the repository itself, "
            f"which is what makes that one class position rather than "
            f"name-matching. Held on this scan: {external}, {split}.",
            langs=frozenset({"go"})))
    undeclared = coverage.get(GO_MODULE_UNDECLARED_HELD, 0)
    if undeclared:
        out.append(sym.BlindSentence(
            f"{GO_MODULE_UNDECLARED_SENTENCE_PREFIX}: without that line "
            f"nothing in the repository states which import prefix means "
            f"which directory, so every import is held rather than guessed "
            f"from its name. A scan rooted below the module root reaches "
            f"this state too, and so does a manifest this tier cannot "
            f"parse. Held on this scan: {undeclared}.",
            langs=frozenset({"go"})))
    absent = coverage.get(GO_IMPORT_INMODULE_ABSENT, 0)
    if absent:
        out.append(sym.BlindSentence(
            f"{GO_IMPORT_INMODULE_ABSENT_SENTENCE_PREFIX} is held rather "
            f"than drawn: the module directive does license the prefix, "
            f"and the directory it names holds no non-test Go file in this "
            f"scan, so there is nothing to draw to. A package excluded "
            f"from the scan root, or one carrying only test files, reaches "
            f"this state. Held on this scan: {absent}.",
            langs=frozenset({"go"})))
    return out


def go_call_blind_sentences(coverage: dict) -> list:
    """Return the Go call lane's held-cause sentences for one scan, in a fixed order.
    Logic: one sentence per cause -- a qualifier outside the module, a qualifier
    that is no import, a name the caller's own function binds, an import in a
    scan with no module line, a file kept past a build constraint nobody can
    read -- each present only when its own count is nonzero, quoting that count.

    @param coverage: the flat dict build_edges_artifact publishes, so each sentence
        quotes the cell a machine reader finds under the same key (dict)
    @return: the sentences, each tagged for Go (list[BlindSentence])
    """
    out = []
    # the causes stay separate sentences because each is a different admission:
    # the external one says the repository does not hold the callee, the receiver
    # one that the call site does not write the type -- the first shrinks if the
    # scan widens, the second never does, and one "held" number would hide that
    external = coverage.get(GO_CALL_EXTERNAL_HELD, 0)
    if external:
        out.append(sym.BlindSentence(
            f"{GO_CALL_EXTERNAL_HELD_SENTENCE_PREFIX} draws no edge: the "
            f"qualifier is a package this file imports, but its package "
            f"path lies outside the module directive in go.mod, so what it "
            f"names is resolved by the module system -- GOROOT for the "
            f"standard library, the module cache or a vendor tree for "
            f"everything else -- and none of that is in this scan. The count "
            f"includes a conversion to a type such a package declares, such as "
            f"`time.Duration(5)`, which is call-shaped and calls nothing. A bare "
            f"call into an external package imported with `import .` is not "
            f"in it: written bare, it cannot be told from a builtin or a "
            f"conversion. Held on this scan: {external}.",
            langs=frozenset({"go"})))
    receiver = coverage.get(GO_CALL_RECEIVER_HELD, 0)
    if receiver:
        out.append(sym.BlindSentence(
            f"{GO_CALL_RECEIVER_HELD_SENTENCE_PREFIX} draws no edge: what "
            f"stands before the dot is a variable -- a local, a parameter, a "
            f"package-level variable -- or a longer receiver such as a field "
            f"chain or a call's result, and the type it holds is not written "
            f"at the call site. Resolving it would mean inferring that type, "
            f"which is the name-matching this lane refuses everywhere else -- "
            f"a method of the right name on the wrong type is exactly the "
            f"false edge that refusal prevents. The count also holds a method "
            f"expression on a type (`T.Method(v)`), and a call on a package "
            f"imported under a name the scan cannot read from the repository -- "
            f"an external package whose name its path does not spell, or an "
            f"in-module directory declaring more than one package. This is the "
            f"lane's ceiling, not a gap in it. Held on this scan: {receiver}.",
            langs=frozenset({"go"})))
    shadowed = coverage.get(GO_CALL_SHADOWED, 0)
    if shadowed:
        out.append(sym.BlindSentence(
            f"{GO_CALL_SHADOWED_SENTENCE_PREFIX} draws no edge: a "
            f"parameter, a receiver, a named result, a `:=` local, a `var`, a "
            f"`const`, a local type or a closure of that name holds whatever the function "
            f"gave it, so the call reaches that and never a package function "
            f"of the same name. A name counts as bound from the end of the "
            f"function head or statement that binds it -- a `range` clause's "
            f"and a type switch's names from the brace of their body -- to the end of "
            f"its top-level declaration, so a binding inside a block that has "
            f"already closed is counted too: an over-count, never a false "
            f"edge. Held on this scan: {shadowed}.",
            langs=frozenset({"go"})))
    undeclared = coverage.get(GO_CALL_MODULE_UNDECLARED_HELD, 0)
    if undeclared:
        out.append(sym.BlindSentence(
            f"{GO_CALL_MODULE_UNDECLARED_SENTENCE_PREFIX} draws no edge: "
            f"without go.mod's module line nothing in the repository states "
            f"which import path names which directory, so the call's package "
            f"is held rather than guessed from its name. A bare call still "
            f"draws, because a package is a directory and needs no module "
            f"line. A scan rooted below the module root reaches this state "
            f"too. Held on this scan: {undeclared}.",
            langs=frozenset({"go"})))
    unread = coverage.get(GO_CALL_CONSTRAINT_UNREAD, 0)
    if unread:
        out.append(sym.BlindSentence(
            f"{GO_CALL_CONSTRAINT_UNREAD_SENTENCE_PREFIX} is traced all the "
            f"same: the go tool rejects such a constraint outright -- two "
            f"`//go:build` lines in one header, or an expression its grammar "
            f"cannot read -- so no build says whether the file is compiled. "
            f"The scan keeps the file, as caller and as definer, rather than "
            f"leave it out on the strength of a line nobody could read. Files "
            f"kept on this scan: {unread}.",
            langs=frozenset({"go"})))
    return out


def rb_call_blind_sentences(coverage: dict) -> list:
    """The Ruby call lane's own structural ceiling, in a fixed order,
    each present only when its own cause is nonzero. `coverage` is the
    flat dict build_edges_artifact populates from rb_bare_call_lower_
    bound / rb_shape_unreachable_definers / build_rb_definer_map (see
    that function), so every number here is the one the artifact also
    publishes as a coverage key.

    THE LOWER-BOUND SENTENCE NAMES ITS OWN LIMIT PRECISELY: "an EXACT
    count is impossible", never "cannot be counted" -- a lower bound IS
    shipped in the same sentence, and the second phrasing would
    contradict it."""
    out = []
    lower_bound = coverage.get(RB_CALL_BARE_LOWER_BOUND, 0)
    if lower_bound:
        out.append(sym.BlindSentence(
            f"{RB_CALL_BARE_LOWER_BOUND_SENTENCE_PREFIX}: a bare word "
            f"can be a call or a local variable, indistinguishable "
            f"without evaluating the method. A LOWER BOUND is drawn "
            f"instead, restricted to names ending in a question mark or "
            f"an exclamation mark, since Ruby forbids a local variable "
            f"or parameter from ending either way — at least "
            f"{lower_bound} such "
            f"{count_word(lower_bound, 'call site was', 'call sites were')}"
            f" found on this scan.",
            langs=frozenset({"rb"})))
    shape_unreachable = coverage.get(RB_CALL_SHAPE_UNREACHABLE, 0)
    if shape_unreachable:
        out.append(sym.BlindSentence(
            f"{RB_CALL_SHAPE_UNREACHABLE_SENTENCE_PREFIX}: a setter call "
            f"always separates the name from its trailing equals sign, "
            f"and an operator is always used infix, so neither is ever "
            f"dotted or paren-called the way this lane looks for a "
            f"call. Definitions this affects on this scan: "
            f"{shape_unreachable}.",
            langs=frozenset({"rb"})))
    distinct = coverage.get(RB_CALL_DEFINER_POOL_DISTINCT, 0)
    ambiguous = coverage.get(RB_CALL_DEFINER_POOL_AMBIGUOUS, 0)
    if distinct and ambiguous:
        pct = round(100 * ambiguous / distinct)
        # the subject is the ambiguous names, whose count picks the verb; "they"
        # is the several definitions that share one name, plural at every count
        out.append(sym.BlindSentence(
            f"{RB_CALL_AMBIGUOUS_SHARE_SENTENCE_PREFIX}: of {distinct} "
            f"distinct callable {count_word(distinct, 'name', 'names')} this "
            f"scan found, {ambiguous} "
            f"({pct} percent) {count_word(ambiguous, 'is', 'are')} defined "
            f"more than once and so "
            f"{count_word(ambiguous, 'draws', 'draw')} no "
            f"call edge under any name they share.",
            langs=frozenset({"rb"})))
    return out


# The inversion contract, documented in the artifact's own README key.
# This IS that key: the string below is the canonical, verbatim
# definition consumers must compute against.
INVERSION_CONTRACT = (
    "Inversion contract, v1. included_by[t] = [e.src_file for e in "
    "includes if e.target_file == t and e.resolved]. referenced_by[t] "
    "likewise over references. called_by[t] = [(e.caller_unit, "
    "e.n_sites) for e in calls if e.callee_unit == t], conventionally "
    "sorted by n_sites descending then caller. inbound[u] = "
    "len(included_by[u]) + len(called_by[u]) + len(referenced_by[u]), "
    "counting only resolved: true edges. A consumer that computes "
    "anything else is not computing this contract."
)

# Include/call lane membership is declared per language at
# ambitgraph/langs.py's LangSpec.include_lane/call_lane -- these two sets
# are DERIVED from that declaration, membership preserved exactly (shell
# and SQL have no include syntax modeled; a superset of symbols.py's own
# PARSED_GLOBS would overclaim coverage this module does not have).
# coverage.parsed/skipped must reflect the UNION of the include grammar
# and the call grammar build_call_graph actually reads -- .java has NO
# include grammar but DOES have a call grammar, so it must never be
# reported as "skipped"; py/js are genuinely in both lanes. All of this
# is each LangSpec's own include_lane/call_lane pair, declared once per
# language instead of hand-kept in two separate set literals.
_INCLUDE_LANGS = {spec.tag for spec in langs.LANGS if spec.include_lane}
_CALL_LANGS = {spec.tag for spec in langs.LANGS if spec.call_lane}

# The symbol kinds each call-lane language's definer pool resolves a bare
# call TO -- None when the pool is kind-blind (java/jsp bind through the
# shared namespace dict, which never filters by kind). The js, c, cpp, rb and
# go pool builders read their TARGET filter from here, through
# _call_target_kinds, instead of restating the kind literal. Python's entry is a DESCRIPTION, not a
# filter: its lane resolves through the imported file's own module-level definitions
# (pycalls' module_names), so the entry names the symbol kinds those
# definitions appear as, and a test holds the two in step.
CALL_TARGET_KINDS = {
    # py resolves through the import's target file (its module-level defs
    # and classes, from the AST), not symbol rows; these are the symbol-row
    # kinds those targets appear as
    "py": frozenset({"function", "class"}),
    "js": frozenset({"function"}),
    "c": frozenset({"function"}),
    "cpp": frozenset({"function"}),
    "rb": frozenset({"method"}),
    # a method needs its receiver's type, which no Go call site writes
    "go": frozenset({"function"}),
    "java": None,
    "jsp": None,
}
assert set(CALL_TARGET_KINDS) == _CALL_LANGS, (
    "CALL_TARGET_KINDS must declare exactly the call-lane languages in "
    f"_CALL_LANGS: {set(CALL_TARGET_KINDS)!r} != {_CALL_LANGS!r}")


def _call_target_kinds(tag: str) -> frozenset:
    """Return the symbol kinds one kind-filtered pool resolves calls to.
    Logic: a language turned off has no CALL_TARGET_KINDS entry, and its pool then
    admits no symbol, so building it finds nothing instead of failing the scan.

    @param tag: the tag of a pool that filters by kind -- js, c, cpp, rb or go (str)
    @return: its target kinds, or an empty set when it has no entry (frozenset)
    """
    return CALL_TARGET_KINDS.get(tag, frozenset())


# Call lanes whose same-file calls reach calls_within_file. Only Python
# resolves a same-file call by scope; every other lane reads its call
# sites by text, where a definition header matches its own name, so their
# same-file calls are not recorded rather than recorded wrong.
WITHIN_FILE_COMPLETE_LANGS = frozenset({"py"})

# WHICH LANGUAGES SHARE ONE DEFINER POOL -- the membership of the
# "JSP/Java namespace" this module's own docstrings already name, derived
# from the LangSpec facets that MAKE it one pool instead of being spelled
# as a literal at each of the two sites that read it (build_definer_map's
# symbol contribution and build_call_graph's caller loop). With a literal
# at each site, widening one alone would be a silent half-fix in either
# direction -- widen only the caller loop
# and a language contributes no definers, widen only the definer map and
# its names poison every other language's pool.
#
# Deliberately NOT _CALL_LANGS: that set is every language with a call
# grammar at all, and js, py and c each run their OWN separate pool
# (build_js_definer_maps, pycalls' ast pass, build_c_definer_map below).
# The facet that makes jsp and java ONE pool is that they share one
# namespace -- a JSP scriptlet declares Java -- so pool membership is
# call_lane AND namespace together. A language declaring namespace=False
# (js, py, c) can never land here, so a C definition and a Java method of
# the same name stay in separate pools and neither can drop the other's
# edge by making that name ambiguous.
_SHARED_POOL_LANGS = frozenset(
    spec.tag for spec in langs.LANGS if spec.call_lane and spec.namespace)
# Derived, not hand-built -- the glob for every naming extension of every
# language in EITHER lane. Set-comprehended
# (deduped), not a bare generator: two LangSpecs are declared disjoint on
# naming_exts (tests/test_langs_declaration.py pins it), but a dedup costs
# nothing and keeps this expression correct even if that invariant is ever
# violated, rather than silently emitting the same glob twice.
PARSED_GLOBS = sorted({
    f"*{ext}"
    for spec in langs.LANGS
    if spec.include_lane or spec.call_lane
    for ext in spec.naming_exts
})


def _coverage_skip_reason(lang: str | None) -> str | None:
    """None means this language is in the UNION of the include grammar
    and the call grammar -- it must never appear in coverage.skipped, no
    matter which ONE of the two covers it (.java has a call grammar only
    and must not be reported as having zero coverage). Only a language in
    NEITHER set gets a reason, and that reason names both grammars since
    both are genuinely absent. Reads the declaration transitively, through
    _INCLUDE_LANGS/_CALL_LANGS above (themselves derived from
    ambitgraph.langs)."""
    if lang in _INCLUDE_LANGS or lang in _CALL_LANGS:
        return None
    return "no include/call grammar in v1"

# A JSP page takes in another file in one of two forms:
#   the include directive, merged in when the page is translated:  <%@ include file="header.jspf" %>
#   the include action, run each time the page is requested:      <jsp:include page="nav.jsp" />
# Each names the file in one attribute: its name, an "=" with optional white space around it, then
# the path between quote marks of either kind, the path itself holding no quote mark. Group 1 of each
# pattern is that path. The directive is read whole, to its closing "%>"; the action is read up to its
# path, which must be its first attribute. Both read with re.VERBOSE, so their spaces only separate the
# parts; white space in the page is matched by \s, which takes line ends too.
_JSP_PATH_ATTRIBUTE = r""" \s* = \s* ["'] ( [^"']+ ) ["'] """
_JSP_STATIC_INCLUDE = re.compile(
    r"<%@ \s* include \s+ file" + _JSP_PATH_ATTRIBUTE + r"\s* %>", re.VERBOSE)
_JSP_DYNAMIC_INCLUDE = re.compile(
    r"<jsp:include \s+ page" + _JSP_PATH_ATTRIBUTE, re.VERBOSE)
_PY_IMPORT = re.compile(r'(?m)^[ \t]*import\s+([\w.]+)')
# `from` supports Python's leading-dot relative-import
# syntax ("from . import x", "from ..pkg import y"), which a plain
# includer-relative rule cannot express -- group 1 is the leading dots
# (possibly none: an absolute "from a.b import c"), group 2 is whatever
# dotted path follows them (possibly empty: "from . import x").
# The gap after "from" is the whole whitespace run when a dotted name follows it, else the run but its last character,
# which the whitespace before "import" then takes; possessive runs read a long gap once instead of re-splitting it.
_PY_FROM_IMPORT = re.compile(r'(?m)^[ \t]*from(?:\s++(?=[\w.])|(?:\s(?=\s))++)(\.*+)([\w.]*+)\s+import\b')
_JS_REQUIRE = re.compile(r'\brequire\(\s*["\']([^"\']+)["\']\s*\)')
_JS_IMPORT = re.compile(r'\bimport\b[^;\n"\']*?\bfrom\s+["\']([^"\']+)["\']')
# The coverage key counting the matches of the two patterns above that the
# JavaScript include lane leaves out because the keyword stands in a string's
# text. Present only when nonzero.
JS_INCLUDE_IN_STRING_DROPPED = "js_include_in_string_dropped"
# ONE regex covers all
# four import shapes (static-wildcard/wildcard/static/plain) --
# classification happens in code, on the SAME match, from the `static`/
# `wildcard` group presence, in the priority order that kills the
# misclassification hazard (a static-wildcard is a resolvable CLASS
# import, not the always-unresolved plain-wildcard case -- see the java
# arm of extract_includes_for_file below). `path` never includes the
# trailing `.*` (the wildcard group is separate), so a static-wildcard's
# `path` is already exactly the class name to target; `.*` itself is
# not a valid identifier character, so `path`'s
# own alternation naturally stops one segment short of it without any
# lookahead.
# Java permits whitespace around EVERY dot in an import
# statement (`import com . foo . Bar;`, `import com.foo .*;` are all
# legal JLS grammar), so the dotted-path separators and the wildcard's
# own dot each tolerate `\s*` on both sides -- and `\s` includes
# NEWLINES, so a statement broken across physical lines at a dot
# (`import com.x\n    .util.B;`, equally legal JLS) matches too, with
# the row's `line` derived from the match START: always the statement's
# FIRST line (the `import` keyword's own), never its last. A shape the
# pattern cannot express fails to match AT ALL -- not misclassified,
# invisible, silently missing a legal import with no row of any kind --
# which is why every dot tolerates whitespace on both sides. The
# captured groups therefore may CONTAIN whitespace; the java arm
# normalizes them (re.sub(r"\s+", "") on `path` and `wildcard`) before
# any resolution or rendering, so a resolved target and a rendered
# wildcard chip read `com.foo.*`, never `com.foo. *`.
_JAVA_IMPORT = re.compile(
    r'(?m)^[ \t]*import\s+(?P<static>static\s+)?'
    r'(?P<path>[A-Za-z_$][\w$]*(?:\s*\.\s*[A-Za-z_$][\w$]*)*)'
    r'(?P<wildcard>\s*\.\s*\*)?\s*;')

# Matches double- and single-quoted attributes (two alternated capture
# groups; whichever one matched is the value).
_SRC_HREF = re.compile(r"""\b(?:src|href)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
# ANY leading JSP expression (<%= ... %>) or EL expression (${...}) is a
# runtime-computed base, not a real path segment -- not just the one
# literal request.getContextPath() spelling.
_LEADING_EXPR_PREFIX = re.compile(r"^(?:<%=.*?%>|\$\{[^}]*\})+", re.S)
# A query string or fragment is never part of the file path a reference
# resolves to.
_QUERY_OR_FRAGMENT = re.compile(r"[?#].*$", re.S)

_CALL_SITE = re.compile(r'\b([A-Za-z_][A-Za-z0-9_]{3,})\(')

# ---------------------------------------------------------------------
# C: the include directive, the standard-header list, and the unresolved
# cause tokens. Whitespace is legal on BOTH sides of
# the `#` and after `include`; the opening delimiter decides quoted vs
# angle. The target is read out of the delimiters themselves, so the
# closing delimiter is either quote character -- a malformed
# `#include "x>` still yields the text a reader would call the target
# rather than silently producing no row at all. The target opens and ends
# on a character that is neither whitespace nor `"` nor `>`, so the
# whitespace around it belongs only to the runs outside it and a long run
# of spaces that never reaches a closing delimiter fails in linear time; a
# target of whitespace alone is the one whitespace character just before
# the closing delimiter.
# ---------------------------------------------------------------------
# the opening delimiter, then the target: trimmed text, or one whitespace character before the close
_C_INCLUDE = re.compile(r'^\s*#\s*include\s*(["<])\s*([^">\s](?:[^">]*?[^">\s])??|\s(?=[">]))\s*[">]')

# The fixed list of C standard library header names. A quoted include
# naming one of these is resolved by the toolchain search path, not by
# position -- imported third-party code routinely quotes its own system
# headers -- so it is its own unresolved CAUSE, never an error row.
_C_SYSTEM_HEADERS = frozenset((
    "assert.h", "complex.h", "ctype.h", "errno.h", "fenv.h", "float.h",
    "inttypes.h", "iso646.h", "limits.h", "locale.h", "math.h",
    "setjmp.h", "signal.h", "stdalign.h", "stdarg.h", "stdatomic.h",
    "stdbool.h", "stddef.h", "stdint.h", "stdio.h", "stdlib.h",
    "stdnoreturn.h", "string.h", "tgmath.h", "threads.h", "time.h",
    "uchar.h", "wchar.h", "wctype.h",
))

# ONE TOKEN PER FACT, frozen in the same `unresolved_reason` /
# coverage-key vocabulary the java import ladder's own tokens already
# live in -- a format is an interface, and a reader joining on these
# names must find the cause split, never one undifferentiated bucket.
C_ANGLE_HELD = "c_angle_include_held"
C_ANGLE_NAMING_IN_REPO = "c_angle_include_naming_in_repo"
C_QUOTED_UNRESOLVED_SYSTEM = "c_quoted_include_unresolved_system"
C_QUOTED_UNRESOLVED_ABSENT = "c_quoted_include_unresolved_absent"
C_QUOTED_UNRESOLVED = "c_quoted_include_unresolved"

# ---------------------------------------------------------------------
# Ruby: the two require forms and their cause tokens. Matched at the
# START of a comments-only-blanked line -- a line-anchored discipline,
# and the shape real Ruby style always writes either keyword in (a
# leading keyword, one quoted argument).
# ---------------------------------------------------------------------
_RB_REQUIRE_RELATIVE = re.compile(r"^\s*require_relative\s+['\"]([^'\"]+)['\"]")
_RB_REQUIRE = re.compile(r"^\s*require\s+['\"]([^'\"]+)['\"]")

# ONE TOKEN PER FACT: `require_relative` is proven by position and is
# drawn when it resolves; `require` searches the runtime load path,
# exactly like a C angle include, and is HELD -- never drawn, regardless
# of whether some in-repo file happens to share its name. The "_held"
# stem is this engine's standing verb for seen-and-understood-but-
# deliberately-not-drawn.
RB_REQUIRE_LOADPATH_HELD = "rb_require_loadpath_held"
RB_REQUIRE_NAMING_IN_REPO = "rb_require_naming_in_repo"
RB_REQUIRE_RELATIVE_UNRESOLVED_ABSENT = "rb_require_relative_unresolved_absent"
RB_REQUIRE_RELATIVE_UNRESOLVED = "rb_require_relative_unresolved"

# ---------------------------------------------------------------------
# Go: the import lane. A Go import is a PACKAGE PATH resolved by
# the module system -- GOROOT for the standard library, the module cache
# or a vendor tree for externals. Every one of those is the angle-include
# class this file's C law already names: what it reaches is decided by a
# toolchain search path this scan cannot see, so on name-matching alone
# the Go import lane would draw NOTHING.
#
# THE ONE EXCEPTION IS THE WHOLE LANE: an import whose prefix matches the
# module path declared in go.mod. `module example.test/golden` is a
# LITERAL STATEMENT IN THE REPO that this prefix means this directory, so
# the mapping is READ from the source tree rather than guessed from a
# name. go.mod is what converts name-matching into position-licensing.
#
# ONE TOKEN PER FACT, in the same vocabulary as the C and Ruby tokens
# above. The two held reasons stay DISTINCT on purpose: "we know the
# module and this import is outside it" and "we do not know the module at
# all" are different facts about our OWN knowledge, and a collapsed count
# would claim knowledge from ignorance. The naming companion carries the
# same honesty split C's does -- written beside the held count even when
# it is ZERO, because a held import naming nothing in repo means we are
# refusing to GUESS, while one that DOES name something in repo means we
# are refusing to SEE, and only the second cost the reader an edge.
GO_IMPORT_EXTERNAL_HELD = "go_import_external_held"
GO_MODULE_UNDECLARED_HELD = "go_module_undeclared_held"
GO_IMPORT_NAMING_IN_REPO = "go_import_naming_in_repo"
# A FOURTH TOKEN beyond the three obvious states. Those three do not
# cover one that a real repo reaches: an import whose prefix DOES match
# the declared module, but whose licensed directory holds no non-test .go
# file this scan can see -- a package excluded from the scan root, or one
# carrying only _test.go files. Calling that "external" would be false
# about a path the manifest itself licensed, and leaving it uncounted
# would make it the lane's one silent state, which is the defect class
# the state enumeration exists to prevent. Same shape as the C lane's own
# C_QUOTED_UNRESOLVED_ABSENT.
GO_IMPORT_INMODULE_ABSENT = "go_import_inmodule_absent"

# THE CALL LANE'S HELD CLASSES, kept apart because they are different facts
# about what the scan cannot see and folding them into one number would
# claim a single cause for several ceilings. EXTERNAL: the qualifier IS
# a package alias the caller's own import block binds, but the package
# resolves outside the declared module -- the standard library, a module
# cache, a vendor tree -- none of which this scan reads. RECEIVER: the
# qualifier is no import the file binds -- a variable or a longer receiver,
# or an external package imported under a name its path does not spell --
# and the type it holds is not written at the call site; inferring one would be
# exactly the name-matching the lane refuses. The first is a boundary of
# the repository, the second a boundary of the method. SHADOWED: a bare
# call to a name the caller's own function binds -- a parameter, a local,
# a closure -- reaches that local value, never a package function. MODULE
# UNDECLARED: a qualified call in a scan with no module directive, where
# nothing states which directory an import names -- the import lane's
# GO_MODULE_UNDECLARED_HELD, for calls. CONSTRAINT UNREAD counts FILES, not
# calls: each one carries a `//go:build` header the go tool itself rejects,
# and is kept in the lane, as caller and as definer, rather than left out
# on the strength of a line nobody could read.
GO_CALL_EXTERNAL_HELD = "go_call_external_held"
GO_CALL_RECEIVER_HELD = "go_call_receiver_held"
GO_CALL_SHADOWED = "go_call_shadowed"
GO_CALL_MODULE_UNDECLARED_HELD = "go_call_module_undeclared_held"
GO_CALL_CONSTRAINT_UNREAD = "go_call_constraint_unread_files"

# A C call site: the shared _CALL_SITE shape (a name of at least four
# characters directly before an argument list) plus tolerance for
# whitespace between the name and the opening parenthesis, which real C
# style writes. Every extra site the tolerance admits over _CALL_SITE is
# a keyword pseudo-site
# (`return (x)`, `while (p)`, `sizeof (int)`) -- these bind nothing,
# because the C symbol grammar's keyword guard refuses to mint a
# definition under any of those names, so no keyword filter is needed
# here for correctness.
_C_CALL_SITE = re.compile(r'\b([A-Za-z_][A-Za-z0-9_]{3,})\s*\(')

# THE LINKAGE BLOCK and THE CONDITIONAL STACK: the two rules the call
# lane's depth walk shares with the extractor's, taken from the one place
# that declares them (ambitgraph.symbols) rather than retyped here, since
# a retyped rule drifts. Without them, a linkage brace written on the
# line BELOW `extern "C"` would darken a whole header, and a brace opened
# in each arm of an `#ifdef` would be counted once per arm, after which
# every prototype in the file would read as function-body text and
# "call" what it declares.
_c_conditional_depth = sym.c_conditional_depth
_c_linkage_transparent = sym.c_linkage_transparent


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ===========================================================================
# Relative-path normalization, applied uniformly across languages
# ===========================================================================

def resolve_target(candidate: str, src_uid: str, webroot: str,
                   known_uids: set) -> tuple:
    """A path starting '/' is context-relative and resolves against the
    configured webroot; anything else resolves against the DIRECTORY of
    the file it is written in. `../` beyond the manifest root simply
    never matches a known uid (a uid never starts with '..'), so an
    escape attempt fails closed with no special-case code -- it is never
    followed out of the scanned tree and never guessed at."""
    if candidate.startswith("/"):
        base = "" if webroot in (".", "") else webroot.strip("/")
        joined = f"{base}/{candidate.lstrip('/')}" if base else candidate.lstrip("/")
    else:
        includer_dir = str(Path(src_uid).parent).replace("\\", "/")
        joined = candidate if includer_dir in (".", "") else f"{includer_dir}/{candidate}"
    norm = posixpath.normpath(joined)
    if norm in known_uids:
        return norm, True
    # extension-less targets (a Python dotted import, a JS require with no
    # suffix) get one completion pass against the real extensions this
    # engine knows about; still never a guess when nothing matches.
    for suffix in (".py", "/__init__.py", ".js", ".jsp", ".jspf"):
        alt = norm + suffix
        if alt in known_uids:
            return alt, True
    return norm, False


# Python import resolution is NOT the generic includer-relative rule
# above -- it has its own two laws. An absolute import ("import a.b.c")
# resolves against THE REPO'S OWN IMPORT ROOTS -- the manifest root plus
# every directory the scan proves holds a top-level package (see
# derive_import_roots below; the '' root is only one of these). This is
# an unrelated concept to a JSP webroot (Python's sys.path root is the
# scanned repo's own top, never displaced by cfg.webroot). A relative
# import ("from . import x", "from ..pkg import y") hops parent
# directories from the IMPORTER'S OWN PACKAGE directory -- level 1 (one
# leading dot) is that same directory, each further dot is one more hop
# up.
def _resolve_python_target(candidate_path: str, known_uids: set) -> tuple:
    """`candidate_path` is already a slash-joined path relative to the
    manifest root (never webroot-adjusted). Same never-guess discipline
    as resolve_target: only a literal match or one of the two Python
    extension completions counts as resolved."""
    if not candidate_path:
        # "from . import x" with the importer AT the manifest root: the
        # only honest target is a top-level package init, if one exists.
        return ("__init__.py", True) if "__init__.py" in known_uids else ("", False)
    norm = posixpath.normpath(candidate_path)
    for candidate in (norm, f"{norm}.py", f"{norm}/__init__.py"):
        if candidate in known_uids:
            return candidate, True
    return norm, False


def _python_relative_base(uid: str, level: int) -> str | None:
    """The directory `level` dot-hops up from the IMPORTER's own package
    directory: level 1 (a single leading dot) is that same directory;
    each additional dot goes one more directory up. Returns None when
    `level` hops beyond the manifest root -- a genuine escape attempt
    that must fail closed.

    A subtle correctness point: a plain `base = base.parent` loop would be
    wrong here, because Path(".").parent is IDEMPOTENT (it returns
    Path(".") again, never an error or a sentinel), so a root-level file's
    `from ..other import x` (one hop further than exists) would silently
    CLAMP to the root and resolve as if it were `from .other import x` --
    an escape attempt that quietly succeeds instead of failing closed.
    This counts the importer's own real directory depth first and refuses
    before ever calling .parent past it."""
    parts = Path(uid).parent.parts
    hops = level - 1
    if hops > len(parts):
        return None
    base = Path(uid).parent
    for _ in range(hops):
        base = base.parent
    s = str(base).replace("\\", "/")
    return "" if s in (".", "") else s


# ===========================================================================
# Import-root derivation. ROOT DERIVATION is a PURE function over
# known_uids -- the derived-from-the-run law applied to the resolver
# itself: a root is a directory that CONTAINS a top-level package
# (child/__init__.py in known_uids) but is not itself one (no own
# __init__.py); '' (the manifest root) is always a root. No config
# parsing, no filesystem discovery, no setup.cfg/pyproject reading --
# known_uids (the scan's own file list) is the only input, so the same
# manifest always derives the same roots.
# ===========================================================================

def _package_chain_has_init(d: str, known_uids: set) -> bool:
    """True iff `d` ITSELF, or ANY ancestor of `d` (walking up one
    directory at a time, down to but excluding the manifest root), carries
    its own __init__.py. Testing only `d`'s OWN init would be wrong: a
    directory nested TWO OR MORE levels inside a real package (a vendored
    dep, a scaffold/template tree -- e.g. mypkg/internal/six, where
    mypkg/__init__.py exists but mypkg/internal/__init__.py does not)
    would wrongly qualify as a root if only its immediate parent
    (mypkg/internal) were checked, never mypkg itself. Walking the FULL
    ancestor chain closes that gap -- a root can never sit inside a
    package at any depth, not just one level deep."""
    node = d
    while True:
        marker = f"{node}/__init__.py" if node else "__init__.py"
        if marker in known_uids:
            return True
        if not node:
            return False
        node, _, _ = node.rpartition("/")


def derive_import_roots(known_uids: set) -> tuple:
    """Returns ('', then every other qualifying directory D, SORTED) --
    '' is unconditional (always present, regardless of what the scan
    found) and always first; everything after it is ordered for a
    deterministic resolution walk.

    For every known uid of the shape "D/C/__init__.py" (C a single path
    component -- a real top-level package directly under D), D qualifies
    as a root UNLESS D, or any ancestor of D, carries its own
    __init__.py (_package_chain_has_init) -- that would make D (or
    some directory D itself sits inside) a package, too deep to be a
    root of its own child. A uid of the bare form "C/__init__.py"
    (D=="") is the '' root's own case and never adds a second, redundant
    '' entry (dropped by the trailing discard below).

    Out of scope (a known, unresolved case): a PEP 420 namespace-package
    directory (no __init__.py anywhere in its own chain, by construction)
    is INDISTINGUISHABLE, from known_uids alone, from a genuine multi-level
    root (a real repository's examples/celery/src/task_app/__init__.py is
    structurally identical to a synthetic src/ns/sub/__init__.py hazard,
    yet is a real root a real import in that repository depends on). No
    rule over known_uids alone drops the hazard case without also dropping
    that real one; reading config (pyproject.toml/setup.cfg) to
    disambiguate is excluded by the derived-from-the-run rule. Namespace
    layouts therefore stay NAMED OUT."""
    others = set()
    for uid in known_uids:
        norm = uid.replace("\\", "/")
        if not norm.endswith("/__init__.py"):
            continue
        parent = norm[: -len("/__init__.py")]      # "D/C" (or "C" when D=="")
        d, sep, _c = parent.rpartition("/")
        if not sep:
            d = ""
        if not _package_chain_has_init(d, known_uids):
            others.add(d)
    others.discard("")
    return ("",) + tuple(sorted(others))


def _importer_own_root(uid: str, roots: tuple) -> str | None:
    """The derived root (excluding '', which the '' tier already settled)
    whose directory `uid` itself sits under -- the
    runtime-plausible root, since it is the one entry that would
    genuinely need to be on sys.path for `uid` to import anything at
    all. When more than one derived root's directory prefix contains
    `uid` (a root nested inside another root's own directory -- legal in
    principle), the LONGEST (most
    specific) match wins, deterministically. None when `uid` sits under
    no derived root (e.g. a file at the manifest root itself)."""
    candidates = [r for r in roots if r and (uid == r or uid.startswith(r + "/"))]
    if not candidates:
        return None
    return max(candidates, key=len)


_PY_TARGET_SUFFIXES = ("", ".py", "/__init__.py")


def _py_root_hit(root: str, remainder_path: str, known_uids: set) -> str | None:
    """The SAME three-completion probe _resolve_python_target performs,
    without its posixpath.normpath call -- `root` (already a clean
    directory string out of derive_import_roots) and `remainder_path`
    (dots already turned into slashes, never '..') join into an
    already-normal POSIX path with no redundant separator or '.'/'..'
    segment to collapse, so normpath is pure per-(root x import) overhead
    once this loop runs over every derived root for every absolute import
    statement -- millions of no-op calls on a large monorepo. Only ever
    used for
    a NON-'' root; the '' tier still calls _resolve_python_target verbatim
    (byte-identical, unaffected by this helper)."""
    base = f"{root}/{remainder_path}"
    for suffix in _PY_TARGET_SUFFIXES:
        cand = base + suffix
        if cand in known_uids:
            return cand
    return None


def _resolve_python_import(dots: str, remainder: str, uid: str,
                           known_uids: set, import_roots: tuple | None = None,
                           refusal_reason: list | None = None) -> tuple:
    """`import_roots`, threaded from build_edges_artifact (the SAME
    derive-once-per-scan precedent tsconfig_cfg/py_facts/js_facts already
    use), avoids recomputing derive_import_roots on every one of a large
    corpus' import statements; omitted (a direct caller, a test among
    them), it is derived here from known_uids, with the same result.

    `refusal_reason` (additive, optional -- omitted, the result is the
    same and nothing is reported): when given (a fresh list, one per
    call), a HELD refusal (the
    cross-root tier below) appends "cross_root_import_held" to it so the
    caller can tell a held disclosure apart from an ordinary
    external/unrecognized import -- both still return (remainder_path,
    False), the SAME row shape (additive, never redirecting: it alters no
    resolved row and not the returned tuple's own arity).

    THE EVIDENCE LADDER. Three tiers ever DRAW an edge -- (i) '' resolves,
    (i-b) the importer's OWN DIRECTORY resolves when that directory is not
    itself a package, (ii) the importer's OWN derived root resolves --
    because all three are POSITION evidence: '' is every repo's positional
    truth; a non-package own directory is on its own sys.path[0] when its
    file runs as a script, so a bare sibling import there resolves to a
    neighbor in that same directory; and the importer's own derived root
    is the one entry that would genuinely need to be on sys.path for a file
    INSIDE a package to import anything at all. A FURTHER tier that drew
    an edge whenever exactly ONE other (non-'', non-own-dir, non-own-root)
    root resolved would treat uniqueness as disambiguating -- but
    uniqueness is not evidence, only position is: an importer with no
    positional claim on some OTHER project's root has no more warrant to
    land in it than if two others had matched, and such a tier lets a
    monorepo/examples-tree/vendored-tree shape silently gain a fabricated
    edge (an importer in one subtree resolving into an unrelated
    subtree's package). So there is no such tier: ANY other resolution --
    one other root, or several -- that none of the three position tiers
    settles is a HELD DISCLOSURE, never a drawn edge, same row shape as
    any other unresolved row, with reason 'cross_root_import_held'."""
    remainder_path = remainder.replace(".", "/")
    if not dots:
        # FINAL precedence. '' is always tried FIRST and, if it resolves,
        # WINS outright -- collecting hits from every root and refusing on
        # >1 would wrongly REFUSE a spec that resolves under '' alone,
        # deleting an edge the '' tier already earned (a violation of the
        # additive, never-redirect rule). The tiers, each tried only
        # after the one before it fails to settle the spec; every tier is
        # deterministic and never guesses:
        #
        # (i) '' -- always tried FIRST. If it resolves, '' WINS outright,
        # regardless of whether any other root would ALSO resolve -- this
        # is the exact call _resolve_python_target would make on its own
        # (byte-identical), and a case like pkg/ at the manifest root AND
        # backend/pkg/ (both carrying "pkg") keeps all three edges,
        # refusing nothing.
        roots = import_roots if import_roots is not None else derive_import_roots(known_uids)
        resolved0, ok0 = _resolve_python_target(remainder_path, known_uids)
        if ok0:
            return resolved0, True
        # (i-b) THE IMPORTER'S OWN DIRECTORY -- position evidence of the
        # strongest kind, tried the moment '' fails and BEFORE any derived
        # root. When the importer's own directory is NOT itself a package
        # (no <own_dir>/__init__.py in known_uids), that directory is on
        # sys.path[0] at runtime: a file there is a SCRIPT (it cannot be a
        # module of a package, since its own package marker is absent), so
        # `python <own_dir>/thatfile.py` prepends <own_dir> to the path and
        # a bare sibling import resolves to a neighbor in that directory.
        # This is what a flat folder of scripts (no __init__.py anywhere)
        # needs and what nothing before this tier could give it. THE "NOT A
        # PACKAGE" CONDITION IS THE CRUX: a file INSIDE a package must NOT
        # resolve a bare sibling via the package dir -- Python 3 puts a
        # package's PARENT on sys.path, never the package itself, so
        # `import helper` from a package module is an ABSOLUTE import that
        # never finds <package>/helper.py (it would need `from . import
        # helper`, the relative branch below). Only the OWN dir's marker is
        # consulted, never the ancestor chain: a marker-less folder nested
        # under a real package still runs its files as scripts (the dotted
        # module path is broken at the marker-less level, so they cannot be
        # imported as a submodule), so its own directory is still on
        # sys.path and a genuine sibling there still resolves. An empty
        # own_dir (a file at the manifest root) is already tier (i)'s exact
        # domain -- '' IS that directory -- so it adds nothing and is
        # skipped, which also keeps _py_root_hit off a '' root (never its
        # contract).
        own_dir = uid.rpartition("/")[0]
        if own_dir and f"{own_dir}/__init__.py" not in known_uids:
            own_hit = _py_root_hit(own_dir, remainder_path, known_uids)
            if own_hit is not None:
                return own_hit, True
        # (ii)/(iii)/(iv): '' did not resolve -- collect every OTHER
        # derived root that does (never short-circuited on the first
        # hit, so a genuine multi-root match is never silently decided
        # by try-order), via the normpath-free probe (_py_root_hit;
        # only the '' tier above still calls _resolve_python_target,
        # preserving its exact byte-identity guarantee).
        other_hits = []   # [(root, resolved_uid), ...]
        for root in roots:
            if not root:
                continue
            hit = _py_root_hit(root, remainder_path, known_uids)
            if hit is not None:
                other_hits.append((root, hit))
        if not other_hits:
            # zero -- the plain unresolved answer (the '' root's own
            # failed attempt, already computed above as ok0=False).
            return remainder_path, False
        # (ii) the IMPORTER'S OWN root -- the derived root `uid` itself
        # sits under, if any -- wins if it is among the roots that
        # resolved, regardless of how many others also did: the
        # runtime-plausible root, since it is the one entry that would
        # genuinely need to be on sys.path for this file to import
        # anything from in the first place.
        importer_root = _importer_own_root(uid, roots)
        if importer_root is not None:
            for root, hit in other_hits:
                if root == importer_root:
                    return hit, True
        # Neither '', nor the importer's own directory, nor its own derived
        # root settled it, and yet at
        # least one OTHER root resolves (one, or several -- the count does
        # not matter, since uniqueness was never the evidence; position
        # was). HELD, never drawn: the row carries the SAME shape as any
        # other unresolved row (raw spec as target_file at the call site;
        # the roots tried are named once, in coverage, never per row) --
        # the HELD disclosure itself is named additively via
        # `refusal_reason`, a distinct channel from the row shape.
        if refusal_reason is not None:
            refusal_reason.append("cross_root_import_held")
        return remainder_path, False
    base = _python_relative_base(uid, len(dots))
    if base is None:
        # level hops beyond the manifest root -- fail closed, never
        # guess at a candidate that cannot exist.
        return remainder_path, False
    candidate = "/".join(p for p in (base, remainder_path) if p)
    return _resolve_python_target(candidate, known_uids)


# ===========================================================================
# Python import-clause parsing. _PY_FROM_IMPORT above captures dots+module
# only -- its own match/call site (in extract_includes_for_file below)
# emits the module row as it is (additive, never redirected). What follows parses the CLAUSE
# -- the names between `import` and the end of the statement -- to find,
# for each ORIGINAL name (never an alias) that resolves to a real
# submodule of the package the module row already resolved to, a SECOND
# row to ADD alongside it. A name that resolves to nothing emits nothing:
# never guessed, no phantom rows. Both readers below take the SAME full
# (string-and-comment) blanking view `_PY_FROM_IMPORT` itself matches
# against: string content is already space-blanked there, so a quote's
# own text can never supply a fake ')' or a fake name -- there is no
# second, string-preserving view left to disagree with it.
# ===========================================================================

_PY_IMPORT_NAME = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')


def _py_clause_span(full_blanked: str, import_kw_end: int):
    """(start, end) of the from-import clause -- the names between
    `import` and the end of the statement, in `full_blanked` (string and
    comment content already space-blanked, the same view the module-row
    match itself was found on). A parenthesized clause's span INCLUDES
    both parens; a bare clause runs to the end of its own physical line
    OR to a top-level ';' (a second statement sharing the line), whichever
    comes first -- a semicolon can never legally appear inside a from-
    import's own name list, so it always marks a real statement boundary.
    LITERALLY to that stopping point: a backslash line continuation on a
    bare clause is not followed, so any name after the backslash falls
    outside the span and is never read by `_py_clause_names` (not guessed
    at, but not read either; see
    test_backslash_continuation_on_a_bare_clause_reads_only_the_first_line).
    Returns None for an unterminated `(` -- never guess past it (the
    whole clause is simply not read; the module row is unaffected). A
    parenthesized clause that never closes in genuine code cannot find a
    stray ')' inside a later string to close on either, since that text
    is already blanked here -- the search simply runs out and reports
    unterminated, the same never-guess outcome."""
    i, n = import_kw_end, len(full_blanked)
    while i < n and full_blanked[i] in " \t":
        i += 1
    if i < n and full_blanked[i] == "(":
        depth, j = 0, i
        while j < n:
            if full_blanked[j] == "(":
                depth += 1
            elif full_blanked[j] == ")":
                depth -= 1
                if depth == 0:
                    return i, j + 1
            j += 1
        return None
    nl = full_blanked.find("\n", i)
    semi = full_blanked.find(";", i)
    stops = [x for x in (nl, semi) if x != -1]
    return i, (min(stops) if stops else n)


def _py_clause_names(full_blanked: str, span: tuple) -> list:
    """The ORIGINAL (never-alias) names a from-import clause reads, read
    from `full_blanked` (see `_py_clause_span`). `*` (no `from`/`as`
    clause to parse) yields none -- module row only.
    Trailing commas and inner comments (already space-blanked)
    yield no phantom empty name. A shape this grammar does not recognize
    (neither a bare name nor `name as alias`) is skipped, never guessed
    at. This is per-NAME, not per-clause: a bare (non-parenthesized)
    clause spanning a backslash line continuation is only ever handed its
    first physical line by `_py_clause_span` (which does not follow the
    continuation), so names after the backslash are silently never seen
    by this function at all -- not guessed at, but not read either. See
    test_backslash_continuation_on_a_bare_clause_reads_only_the_first_line
    in tests/test_includes_py_clauses.py."""
    start, end = span
    text = full_blanked[start:end].strip()
    if text.startswith("(") and text.endswith(")"):
        text = text[1:-1]
    if text == "*":
        return []
    names = []
    for item in text.split(","):
        parts = item.split()
        if not parts:
            continue                       # trailing comma / blank line
        if len(parts) == 1:
            original = parts[0]
        elif len(parts) == 3 and parts[1] == "as":
            original = parts[0]            # the ORIGINAL name resolves, never the alias
        else:
            continue                       # not a shape this grammar covers
        if _PY_IMPORT_NAME.match(original):
            names.append(original)
    return names


def _py_submodule_add_rows(uid: str, full_blanked: str, match, resolved_uid: str,
                           known_uids: set, line_no: int) -> list:
    """ADD-not-REDIRECT: for each name the clause genuinely reads, add a
    SECOND include row to that name's own submodule file when one exists
    -- alongside, never instead of, the module row `match` already
    produced. Only called when the module row resolved to a PACKAGE (a
    plain module has no submodules to probe -- see the caller's own
    gate); the probe itself is relative to the RESOLVED package
    directory, so a relative import's dots need no handling here at all
    -- they already did their work resolving `resolved_uid`."""
    span = _py_clause_span(full_blanked, match.end())
    if span is None:
        return []                          # unterminated `(...)` -- never guess
    names = _py_clause_names(full_blanked, span)
    if not names:
        return []                          # star import, or nothing this grammar reads
    package_dir = ("" if resolved_uid == "__init__.py"
                  else resolved_uid[:-len("/__init__.py")])
    rows, seen = [], set()
    for name in names:
        if name in seen:
            continue
        seen.add(name)
        # .py tried before /__init__.py -- the SAME order (and the same
        # engine-wide convention) _resolve_python_target uses; a repo that
        # somehow carries BOTH `{name}.py` and `{name}/__init__.py` favors
        # the .py spelling here, unlike CPython's own FileFinder (which
        # checks directories first). The order is shared with
        # _resolve_python_target, so any change to it belongs there, for
        # both call sites at once, not here.
        candidates = (f"{package_dir}/{name}.py" if package_dir else f"{name}.py",
                     f"{package_dir}/{name}/__init__.py" if package_dir
                     else f"{name}/__init__.py")
        target = next((c for c in candidates if c in known_uids), None)
        if target is None:
            continue                       # not a real submodule -- never guessed
        if target == resolved_uid:
            continue                       # `from pkg import __init__` -- byte-identical
                                            # to the module row `match` already produced,
                                            # not a second dependency to ADD
        rows.append({"src_file": uid, "target_file": target, "kind": "import",
                    "line": line_no, "resolved": True})
    return rows


# ===========================================================================
# JS/TS module-specifier resolution. A pure string/known_uids operation,
# the SAME discipline _resolve_python_target already uses --
# never touching disk once the manifest exists (tsconfig.json loading
# itself, jscalls.load_tsconfig_paths, is the one deliberate exception, and
# it already converts every filesystem Path back into a repo-root-relative
# POSIX string before returning, so nothing below this point ever calls
# Path.is_file()/.exists() again).
# ===========================================================================

_JS_RESOLVE_EXT_ORDER = [".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"]
_JS_RESOLVE_EXT_SET = set(_JS_RESOLVE_EXT_ORDER)
_JS_INDEX_BASENAMES = [f"index{e}" for e in _JS_RESOLVE_EXT_ORDER]


def _resolve_js_candidate(norm_uid: str, known_uids: set) -> tuple:
    """Returns (resolved_uid_or_None, method) -- method in exact/+ext/index,
    the standard JS/TS module resolution order (tried in
    _JS_RESOLVE_EXT_ORDER, first hit wins; never a guess past the first)."""
    if norm_uid in known_uids and Path(norm_uid).suffix.lower() in _JS_RESOLVE_EXT_SET:
        return norm_uid, "exact"
    for ext in _JS_RESOLVE_EXT_ORDER:
        cand = norm_uid + ext
        if cand in known_uids:
            return cand, "+ext"
    for name in _JS_INDEX_BASENAMES:
        cand = f"{norm_uid}/{name}" if norm_uid else name
        if cand in known_uids:
            return cand, "index"
    return None, None


def resolve_js_specifier(spec: str, importer_uid: str, tsconfig_cfg: dict,
                         known_uids: set) -> tuple:
    """Returns (resolved_uid_or_None, method_or_None, used_alias: bool). A
    relative specifier ("./x", "../x") resolves against the IMPORTER's own
    directory; a repo-root-absolute one ("/x") resolves against the
    manifest root; anything else is tried against a declared tsconfig.json
    path alias ONLY (match_ts_alias) -- a bare npm package name matches no
    alias and returns (None, None, False), external and never followed, by
    construction."""
    if spec.startswith("."):
        base = posixpath.normpath(
            posixpath.join(posixpath.dirname(importer_uid), spec))
        resolved, method = _resolve_js_candidate(base, known_uids)
        return resolved, method, False
    if spec.startswith("/"):
        base = posixpath.normpath(spec.lstrip("/"))
        resolved, method = _resolve_js_candidate(base, known_uids)
        return resolved, method, False
    matched, target_rel = jscalls.match_ts_alias(spec, tsconfig_cfg)
    if not matched:
        return None, None, False
    base = posixpath.normpath(
        posixpath.join(tsconfig_cfg.get("base_url_uid", ""), target_rel))
    resolved, method = _resolve_js_candidate(base, known_uids)
    return resolved, method, True


# ===========================================================================
# Java import resolution.
# The generic resolve_target is REFUSED here (its own completion tuple has
# no .java suffix, and its includer-relative rule is a JSP/JS concept -- a
# Java import resolves against the file's own PACKAGE POSITION, never the
# directory it happens to sit in), the same refusal Python's own import
# lane above makes for the same reason; for Java the position mismatch is
# structural, so the generic path cannot fit it.
# ===========================================================================

def _java_own_root(uid: str, package: str) -> str | None:
    """root(file) = uid's own directory MINUS its package path, when the
    directory's TRAILING segments equal the package path exactly --
    position evidence (uniqueness is not evidence, only position is,
    applied per-file instead of per-repo): the ONE root a real build tool
    would need on its classpath for THIS file to resolve anything at all.
    The default package (package=="", the key entirely ABSENT on a
    non-java or default-package row, never present-and-empty) derives NO
    root -- absence is never a license to guess '' -- and a directory that
    does not end with the package path at all (a misfiled/mismatched
    source file) derives none either. A directory EQUAL to the package
    path derives the legitimate empty root '' (the flat-layout case: a
    file sitting directly under its own package, no src/main/java-style
    prefix above it) -- a "never implicit ''" reading would instead zero
    every flat-layout repo, which is why the equal-directory case derives
    ''."""
    if not package:
        return None
    pkg_path = package.replace(".", "/")
    uid_dir = str(Path(uid).parent).replace("\\", "/")
    if uid_dir == ".":
        uid_dir = ""
    if uid_dir == pkg_path:
        return ""
    if uid_dir.endswith("/" + pkg_path):
        return uid_dir[: -(len(pkg_path) + 1)]
    return None


def _derive_java_roots(files: list) -> tuple:
    """Every DISTINCT root some java file in this scan derives from
    its own (uid, package) pair (_java_own_root) -- deduped, sorted. Built
    ONCE per scan (the SAME derive-once precedent derive_import_roots
    already sets for Python), consumed by the ladder's tier (ii): the set
    of roots OTHER java files in the repo actually sit under, tried only
    after tier (i) (the importer's own root, computed directly per file,
    no search needed) fails to resolve. Unlike Python's roots tuple
    (unconditionally seeded with ''), a Java '' only ever appears here
    when some real flat-layout file's own package position actually
    derives it -- an unnamed root is never assumed into existence."""
    roots = set()
    for f in files:
        if f.get("lang") != "java":
            continue
        root = _java_own_root(f["uid"], f.get("package", ""))
        if root is not None:
            roots.add(root)
    return tuple(sorted(roots))


def _java_root_hit(root: str, path: str, known_uids: set) -> str | None:
    """Progressive suffix-stripping -- the FULL dotted path first (an
    ordinary top-level class), then one segment shorter each retry (a
    nested-class import `Outer.Inner`, whose own file on disk is always
    `Outer.java`; a static import's trailing MEMBER `Bar.baz`, whose own
    file is always the class one segment up -- the SAME stripping drops
    either case, no separate member-dropping step needed), stopping at
    the FIRST candidate that is a real known file. Position evidence --
    which prefix of the dotted path is actually a file on disk -- never a
    naming-convention guess (this never once looks at capitalization)."""
    segments = path.split(".")
    while segments:
        rel = "/".join(segments) + ".java"
        candidate = posixpath.normpath(f"{root}/{rel}" if root else rel)
        if candidate in known_uids:
            return candidate
        segments = segments[:-1]
    return None


def _resolve_java_import(path: str, own_root: str, known_uids: set,
                         java_roots: tuple,
                         refusal_reason: list | None = None) -> tuple:
    """The SAME two-tier evidence ladder already established for
    Python (position, never uniqueness, is the evidence) -- (i) the
    importer's OWN derived root, tried directly (this file already
    carries it -- `own_root`, computed once per file by the caller -- so
    there is no prefix search and no '' filter hazard, unlike Python's
    own-root tier); (ii) any OTHER root some OTHER java file in the scan
    derives -- HELD, never drawn (a match under a root this file does not
    itself sit under is not evidence this file can reach it at runtime),
    appending "cross_root_import_held" to `refusal_reason` -- the SAME
    additive channel and the SAME machine token Python's own ladder
    already uses, but java's OWN coverage counter (see
    extract_includes_for_file's java arm); (iii) neither tier settles it
    -- plain unresolved, no reason at all, the same as any ordinary
    external/unrecognized import (`java.util.List`, a third-party
    dependency never in this scan)."""
    hit = _java_root_hit(own_root, path, known_uids)
    if hit is not None:
        return hit, True
    for root in java_roots:
        if root == own_root:
            continue
        hit = _java_root_hit(root, path, known_uids)
        if hit is not None:
            if refusal_reason is not None:
                refusal_reason.append("cross_root_import_held")
            return path, False
    return path, False


# ===========================================================================
# C include resolution: position licenses drawing,
# name-matching does not. Two passes and one refusal, over a domain of
# the scan's OWN C units -- never the whole manifest: a `#include` names
# a translation unit or a header, so a quoted target that happens to
# spell some .py or .java file in the tree is not a candidate at all.
# ===========================================================================

def derive_c_include_domain(known_uids) -> tuple:
    """Every scanned uid the C grammar names -- the resolution domain a
    quoted C include may land in, derived ONCE per scan (the same
    derive-once threading precedent as derive_import_roots and
    _derive_java_roots) and sorted, so the suffix rule below walks the
    same candidates in the same order on every run."""
    return tuple(sorted(
        u for u in known_uids
        if sym.lang_for_ext(Path(u).suffix.lower()) == "c"))


def _resolve_c_quoted_include(target: str, uid: str,
                              c_domain: tuple) -> tuple:
    """Returns (target_or_uid, resolved, unresolved_reason).

    PASS (i) -- the language's own rule: the target resolves against the
    INCLUDER's own directory. A single-segment target ("widget.h") gets
    this pass and nothing else: position, never name. THE BASENAME TRAP
    is exactly here -- a file of that name in some
    other directory of the scan does NOT license the edge, and is counted
    rather than silently drawn.

    PASS (ii) -- THE SUFFIX RULE, for a target of two or more segments
    ("sub/inner.h"): it resolves iff EXACTLY ONE file in the domain ends
    with that suffix. Two matches is an ambiguity refused, never guessed
    at by taking the first. There is no `.h` restriction on either pass:
    a source-inclusion architecture quoting a `.c` file gets its real
    edge, since the domain is what the C grammar names, not a suffix
    list.

    Everything that resolves neither way is split BY CAUSE, one token per
    fact: a standard-library basename (the toolchain owns it), a target
    the scan holds no candidate of any shape for, and the refusal proper
    -- suffix ambiguity, a multi-segment miss, and the basename trap.

    ONE walk of the domain gathers every fact all three passes need, and
    the passes then decide in their own order over the facts -- rather
    than three separate walks building three throwaway lists per
    directive, which is the shape that turns a large C tree into a
    quadratic scan."""
    includer_dir = posixpath.dirname(uid)
    joined = posixpath.join(includer_dir, target) if includer_dir else target
    candidate = posixpath.normpath(joined)
    base = posixpath.basename(target)
    needle = "/" + target
    candidate_hit = False
    suffix_hits = []
    name_hit = False        # any file here the target names, any shape
    for p in c_domain:
        if p == candidate:
            candidate_hit = True
        if p == target or p.endswith(needle):
            suffix_hits.append(p)
            name_hit = True
        elif posixpath.basename(p) == base:
            name_hit = True
    if candidate_hit:
        return candidate, True, None
    if len(target.split("/")) >= 2:
        if len(suffix_hits) == 1:
            return suffix_hits[0], True, None
        if len(suffix_hits) > 1:
            return target, False, C_QUOTED_UNRESOLVED
    if base in _C_SYSTEM_HEADERS:
        return target, False, C_QUOTED_UNRESOLVED_SYSTEM
    if name_hit:
        # the basename trap: this scan does hold a file the target names,
        # and position refuses it. Counted, so the cost of this rule has
        # a number instead of being invisible.
        return target, False, C_QUOTED_UNRESOLVED
    return target, False, C_QUOTED_UNRESOLVED_ABSENT


def _c_angle_names_in_repo(target: str, c_domain: tuple) -> bool:
    """True when an angle include's target spells a file this scan holds
    -- by exact path, by path suffix, or by bare file name. NEVER a
    resolution: the angle sentence's own honesty split is the only
    consumer, so that a held count is never read as that many missing
    connections when none of them names anything here."""
    base = posixpath.basename(target)
    needle = "/" + target
    return any(p == target or p.endswith(needle)
               or posixpath.basename(p) == base for p in c_domain)


# ===========================================================================
# Ruby include resolution: require_relative is PROVEN
# BY POSITION -- resolved against the includer's own directory, a fact
# fixed in the source text and never varying at runtime. `require`
# searches the runtime load path, exactly like a C angle include, and is
# never resolved, not even on an exact in-repo name match: position
# licenses drawing, name-matching never does.
# ===========================================================================

def derive_rb_include_domain(known_uids) -> tuple:
    """Every scanned uid the Ruby grammar names, sorted -- the same
    derive-once precedent as derive_c_include_domain: one walk of
    known_uids for the whole scan, not one per Ruby file."""
    return tuple(sorted(
        u for u in known_uids
        if sym.lang_for_ext(Path(u).suffix.lower()) == "rb"))


def _resolve_rb_require_relative(target: str, uid: str,
                                 rb_domain: tuple) -> tuple:
    """Returns (target_or_uid, resolved, unresolved_reason).

    EQUALITY ONLY, no suffix or ambiguity pass: require_relative already
    names its own directory, so (unlike a multi-segment C quoted
    include) there is nothing left to disambiguate. Ruby conventionally
    omits the '.rb' extension in the literal, so it is appended before
    the join. NORMALIZATION IS LOAD-BEARING: a '..'-bearing target joins
    to a path carrying literal '..' segments, which can never be a
    member of an admitted set built from real (already-normal) paths --
    skipping the normpath call below would lose every multi-level-up
    target that would otherwise resolve.

    Everything that fails is split BY CAUSE, one token per fact, the
    same one-walk-gathers-every-fact shape _resolve_c_quoted_include
    uses: a target this scan holds no file of that name for AT ALL
    (generated or gem-provided) versus one it DOES hold a same-named
    file of, just not where this require_relative's own position
    computes to -- counted, never drawn, the identical basename-trap
    accounting C's own quoted form already keeps."""
    literal = target if target.endswith(".rb") else f"{target}.rb"
    includer_dir = posixpath.dirname(uid)
    joined = posixpath.join(includer_dir, literal) if includer_dir else literal
    candidate = posixpath.normpath(joined)
    base = posixpath.basename(literal)
    name_hit = False
    for p in rb_domain:
        if p == candidate:
            return candidate, True, None
        if posixpath.basename(p) == base:
            name_hit = True
    if name_hit:
        return target, False, RB_REQUIRE_RELATIVE_UNRESOLVED
    return target, False, RB_REQUIRE_RELATIVE_UNRESOLVED_ABSENT


def _rb_require_names_in_repo(target: str, rb_domain: tuple) -> bool:
    """True when a held `require` target names a file this scan actually
    admits -- by exact path or by path suffix (a bare gem-style spec
    such as "pkg/utils" beside a real "lib/pkg/utils.rb"). NEVER a
    resolution: `require` is held regardless of this answer -- position
    licenses drawing, name-matching never does -- so this exists only to
    state how many of the held count WOULD have been a false edge had
    this scan ever matched by name."""
    literal = target if target.endswith(".rb") else f"{target}.rb"
    return any(p == literal or p.endswith(f"/{literal}") for p in rb_domain)


# ===========================================================================
# Includes
# ===========================================================================

# ---------------------------------------------------------------------
# Go's imports. Both spellings the language allows: the single form
# `import "fmt"` and the parenthesised block. An optional alias
# (`alias "x"`, `_ "x"`, `. "x"`) precedes the quoted path in either.
# Matched at the START of a line -- the same line-anchored discipline
# the Ruby lane above reads through.
# ---------------------------------------------------------------------
# a line opening an import block: `import (`
_GO_IMPORT_BLOCK_OPEN = re.compile(r'^import\s*\(')
# a line holding one import statement: `import [alias] "path"`
_GO_IMPORT_STATEMENT = re.compile(r'^import\b')
# an import path, in double quotes or in backticks
_GO_IMPORT_PATH = r'(?:"(?P<target>[^"]+)"|`(?P<raw_target>[^`]+)`)'
# a single-line import: optional alias, then the package path
_GO_IMPORT_SINGLE = re.compile(
    r'^import\s+(?:(?P<alias>[A-Za-z_.][\w.]*)\s+)?' + _GO_IMPORT_PATH)
# one spec inside a block: optional alias, then the package path
_GO_IMPORT_SPEC = re.compile(
    r'^(?:(?P<alias>[A-Za-z_.][\w.]*)\s+)?' + _GO_IMPORT_PATH)


def go_import_specs(code_view: str, import_view: str) -> list:
    """Return every import spec one Go file declares, with its line, alias and path.
    Logic: the code view, where every string and raw-string body is blank, says
    which lines are import statements and where a block's parentheses stand, so
    text inside a raw string that reads like an import block is never one; the
    comments-only view, aligned character for character, supplies each spec's
    alias and path. Inside a block every `;`-separated spec before the closing
    `)` is read, on the line that opens the block and the line that closes it too.

    @param code_view: the file with comments and string bodies blanked (str)
    @param import_view: the same file with only its comments blanked (str)
    @return: (line, alias or None, path) per spec, lines 1-based (list[tuple])
    """
    specs = []
    in_block = False
    # both views keep every newline, so their lines pair one to one
    for line_no, (code_line, import_line) in enumerate(
            zip(code_view.split("\n"), import_view.split("\n")), start=1):
        statement = code_line.strip()
        if in_block:
            start = 0
        elif _GO_IMPORT_BLOCK_OPEN.match(statement) is not None:
            in_block = True
            start = code_line.index("(") + 1
        elif _GO_IMPORT_STATEMENT.match(statement) is not None:
            match = _GO_IMPORT_SINGLE.match(import_line.strip())
            if match is not None:
                specs.append((line_no, match.group("alias"),
                              match.group("target") or match.group("raw_target")))
            continue
        else:
            continue
        # the block's closing paren on this line, if it closes here
        close = code_line.find(")", start)
        segment = import_line[start:] if close == -1 else import_line[start:close]
        for piece in segment.split(";"):
            match = _GO_IMPORT_SPEC.match(piece.strip())
            if match is not None:
                specs.append((line_no, match.group("alias"),
                              match.group("target") or match.group("raw_target")))
        if close != -1:
            in_block = False
    return specs


def read_go_module_path(root) -> str:
    """The module path declared by <root>/go.mod, or "" when this tier
    cannot read one.

    THE ONLY DIRECTIVE THIS TIER PARSES IS `module`. `require`, `exclude`
    and -- named explicitly -- `replace` are NOT modelled. `replace` is
    the one directive that COULD position-license a local path
    (`replace x => ./local/x`); a repo using it will show those imports
    as held. That is a stated ceiling, not a defect.

    MISSING, EMPTY AND MALFORMED ARE ONE STATE, and it never raises: a
    scan must not die because a repo's manifest is odd, and "no file",
    "no module line" and "a line this tier cannot read" are the same fact
    about our own knowledge. The guarded `len(parts) >= 2` is load-
    bearing -- a bare `module` keyword with no operand would IndexError
    under a plain split()[1].

    Discovered at the SCAN ROOT only: a nested module's go.mod is not
    read, and a scan rooted below the module root finds none -- both land
    in the same third state.
    """
    try:
        text = (Path(root) / "go.mod").read_text(encoding="utf-8",
                                                 errors="replace")
    except OSError:
        return ""
    for line in text.split("\n"):
        parts = line.strip().split()
        if len(parts) >= 2 and parts[0] == "module":
            return parts[1]
    return ""


def _go_package_files(rel_dir: str, known_uids) -> tuple:
    """Every non-test .go file lying DIRECTLY in rel_dir, sorted.

    A GO PACKAGE IS ONE DIRECTORY, so this is deliberately NOT recursive:
    a subdirectory is a different package with its own import path, and
    recursing would draw edges the language does not have.

    `_test.go` FILES ARE EXCLUDED. They compile only for their own
    package's test binary, so an import of the package structurally
    cannot reach them; including them would over-draw edges Go itself
    says do not exist.

    rel_dir "" means the module-root package -- the files with no
    directory component at all.
    """
    prefix = (rel_dir + "/") if rel_dir else ""
    out = []
    for u in known_uids:
        if not u.endswith(".go") or u.endswith("_test.go"):
            continue
        if not u.startswith(prefix):
            continue
        if "/" in u[len(prefix):]:
            continue
        out.append(u)
    return tuple(sorted(out))


def _go_import_names_in_repo(target: str, known_uids) -> bool:
    """Does a HELD import NAME a package this scan can see?

    The honesty companion's whole job, on C's precedent: a held import
    that names nothing in repo means we are refusing to GUESS; one that
    DOES name something means we are refusing to SEE, and only the second
    cost the reader an edge. This is deliberately a NAMING test, not a
    resolution -- a heuristic is the right instrument precisely because
    we are not drawing anything from it.

    Every PROPER trailing sub-path is tried (range starts at 1): the full
    path is skipped because an import matching it in full would have
    resolved and never reached here.
    """
    parts = [p for p in target.split("/") if p]
    for i in range(1, len(parts)):
        if _go_package_files("/".join(parts[i:]), known_uids):
            return True
    return False


def extract_includes_for_file(uid: str, ext: str, raw: str, webroot: str,
                              known_uids: set, cache=None,
                              tsconfig_cfg: dict | None = None,
                              js_facts=None,
                              import_roots: tuple | None = None,
                              coverage_out: dict | None = None,
                              java_package: str = "",
                              java_roots: tuple = (),
                              c_include_domain: tuple | None = None,
                              rb_include_domain: tuple | None = None,
                              go_module_path: str = "") -> list:
    lang = sym.lang_for_ext(ext)
    if lang not in _INCLUDE_LANGS:
        return []
    # comments-only blanking: the include TARGET lives inside a quoted
    # string, which is the payload here, not code to protect against
    # (unlike symbols.py's full blanking, whose job is the opposite).
    # shared with symbols.py's gate classification, the reference
    # extractor below, and tables.py via `cache` when the caller threads
    # one through; omitted, the view is computed here directly.
    blanked = (cache.blanked_comments_only(uid, ext) if cache is not None
              else sym.blank_comments_only(ext, raw))
    rows = []

    def add(match, raw_target: str, kind: str, path_candidate: str | None = None):
        line_no = blanked.count("\n", 0, match.start()) + 1
        candidate = path_candidate if path_candidate is not None else raw_target
        resolved_uid, ok = resolve_target(candidate, uid, webroot, known_uids)
        rows.append({"src_file": uid,
                    "target_file": resolved_uid if ok else raw_target,
                    "kind": kind, "line": line_no, "resolved": ok})

    if lang == "jsp":
        for m in _JSP_STATIC_INCLUDE.finditer(blanked):
            add(m, m.group(1), "static")
        for m in _JSP_DYNAMIC_INCLUDE.finditer(blanked):
            add(m, m.group(1), "dynamic")
    elif lang == "py":
        # genuine Python import semantics, not the generic includer-
        # relative rule `add()` applies for JSP/JS -- see
        # _resolve_python_import.
        # roots derived ONCE per file (not once per import statement) --
        # import_roots is threaded from build_edges_artifact (one
        # derive_import_roots call per scan, the SAME derive-once
        # precedent tsconfig_cfg/py_facts/js_facts already use); a direct
        # caller that omits it (every existing test) still gets the
        # identical roots, just derived here instead.
        py_roots = import_roots if import_roots is not None else derive_import_roots(known_uids)
        # the FULL (string-AND-comment) blanking view -- unlike the JSP/JS
        # include target `add()` reads above (a legitimate string
        # payload), a real import statement's keyword and module name can
        # never sit inside a string, so both patterns below read this view
        # instead of `blanked`: an import-shaped line inside a docstring
        # or a string literal is blanked to spaces and cannot match.
        # Computed ONCE per file (not once per match, not lazily only for
        # the clause-add probe below, which shares this same call).
        full_blanked = (cache.blanked_for_ext(uid, ext) if cache is not None
                        else sym.blank_for_ext(ext, raw))
        for m in _PY_IMPORT.finditer(full_blanked):
            raw_target = m.group(1)
            line_no = full_blanked.count("\n", 0, m.start()) + 1
            refusal_reason = []
            resolved_uid, ok = _resolve_python_import(
                "", raw_target, uid, known_uids, import_roots=py_roots,
                refusal_reason=refusal_reason)
            row = {"src_file": uid,
                  "target_file": resolved_uid if ok else raw_target,
                  "kind": "import", "line": line_no, "resolved": ok}
            # a HELD refusal carries its OWN reason -- additive, only ever
            # present on a row this tier actually refused; every other row
            # (resolved, or genuinely never read) carries no such key.
            if refusal_reason:
                row["unresolved_reason"] = refusal_reason[0]
                if coverage_out is not None:
                    # counts ROWS, one per refused import row -- the
                    # statement-level rollup in build_edges_artifact counts
                    # STATEMENTS instead; the two are never divided one by
                    # the other.
                    coverage_out["python_import_cross_root_held"] = (
                        coverage_out.get("python_import_cross_root_held", 0) + 1)
            rows.append(row)
        for m in _PY_FROM_IMPORT.finditer(full_blanked):
            dots, remainder = m.group(1), m.group(2)
            raw_target = dots + remainder
            line_no = full_blanked.count("\n", 0, m.start()) + 1
            refusal_reason = []
            resolved_uid, ok = _resolve_python_import(
                dots, remainder, uid, known_uids, import_roots=py_roots,
                refusal_reason=refusal_reason)
            row = {"src_file": uid,
                  "target_file": resolved_uid if ok else raw_target,
                  "kind": "import", "line": line_no, "resolved": ok}
            if refusal_reason:
                row["unresolved_reason"] = refusal_reason[0]
                if coverage_out is not None:
                    # counts ROWS, one per refused import row -- the
                    # statement-level rollup in build_edges_artifact counts
                    # STATEMENTS instead; the two are never divided one by
                    # the other.
                    coverage_out["python_import_cross_root_held"] = (
                        coverage_out.get("python_import_cross_root_held", 0) + 1)
            rows.append(row)
            # ADD-not-REDIRECT submodule rows -- the row above (the
            # module row) stays exactly as emitted, whatever
            # it is. Only fires when it resolved to a PACKAGE
            # (`.../__init__.py`) -- a plain module (e.g. `a/b.py`) has no
            # submodules, so there is nothing to probe and nothing is
            # added for it.
            if ok and (resolved_uid == "__init__.py"
                      or resolved_uid.endswith("/__init__.py")):
                submodule_rows = _py_submodule_add_rows(
                    uid, full_blanked, m, resolved_uid,
                    known_uids, line_no)
                rows.extend(submodule_rows)
                # count submodule ADD rows AT THEIR OWN EMISSION SITE --
                # the units law (see coverage.python_submodule_rows
                # below): count the thing, never derive it by subtracting
                # two different units (rows minus statements) after the
                # fact. A clause name that resolves to nothing
                # (submodule_rows == []) adds nothing here either -- the
                # never-guess law, counted the same way it is emitted.
                if submodule_rows and coverage_out is not None:
                    coverage_out["python_submodule_rows"] = (
                        coverage_out.get("python_submodule_rows", 0)
                        + len(submodule_rows))
    elif lang == "java":
        # own_root computed ONCE per file (not once per import statement)
        # -- direct from this file's own (uid, package) pair, never a
        # search. A default-package or mismatched file derives NO root at
        # all; EVERY import in such a file is unresolved with
        # "importer_root_underivable" -- neither resolution tier is even
        # attempted, since a file whose own position is unknown gives the
        # ladder nothing to stand on.
        own_root = _java_own_root(uid, java_package)
        # the java import scan reads the string-content-
        # DESTROYING view (blank_for_ext -- the SAME view the span
        # walker's own _blank_lang(raw, "java") computes: comments AND
        # string/text-block payloads both space-blanked), never the
        # comments-only view every other arm of this function reads. An
        # import statement can never legally contain a string literal,
        # so nothing a real import needs survives only on the preserving
        # view -- while everything a FAKE import needs lives exactly
        # there: a JLS text block whose interior carries a line shaped
        # like `import com.example.Evil;` (a source generator, an
        # annotation-processor test fixture, doc content quoting real
        # Java) is preserved verbatim by blank_comments_only's own
        # contract and would emit a false include row -- resolved and
        # drawn as a measured edge when a matching file exists. The
        # mirror holds too: a preserved string carrying a
        # line-start FAKE type header would truncate the header-derived
        # region bound below to before the file's REAL imports, silently
        # dropping every one of them. Both views are length-and-newline-
        # preserving over the same raw text, so line numbers are
        # identical either way. Reading the comments-only
        # `blanked` here would reopen both directions -- pinned in
        # tests/test_edges_java_imports.py's text-block pins.
        # both branches make the SAME call: FileCache.blanked_for_ext
        # passes allow_unknown=True, so the no-cache fallback does too --
        # one view by construction, whichever branch runs.
        java_code_blanked = (cache.blanked_for_ext(uid, ext)
                             if cache is not None
                             else sym.blank_for_ext(ext, raw,
                                                    allow_unknown=True))
        # The header bound stays as a cheap second belt: real Java
        # grammar (JLS) requires every import statement to precede the
        # file's first type declaration, so nothing after the first
        # header (searched on the SAME destroyed view -- a header inside
        # a string cannot match) is a live import statement.
        # Reuses symbols.py's own _JAVA_CLASS_DECL type-declaration-
        # header regex (one origin, no drift). The regex matches no
        # header shape led by an annotation on the same line and no
        # @interface header, so the bound alone cannot close the class
        # -- the destroyed view above is what closes the class; this bound
        # only trims the scan.
        first_type_decl = sym._JAVA_CLASS_DECL.search(java_code_blanked)
        import_region_end = (first_type_decl.start() if first_type_decl
                             else len(java_code_blanked))
        for m in _JAVA_IMPORT.finditer(java_code_blanked, 0,
                                       import_region_end):
            line_no = java_code_blanked.count("\n", 0, m.start()) + 1
            # whitespace around dots is legal JLS grammar and captured
            # by _JAVA_IMPORT's tolerant separators -- normalized away
            # HERE, before any resolution or rendering, so every
            # downstream consumer sees the canonical dotted spec.
            path = re.sub(r"\s+", "", m.group("path"))
            is_static = m.group("static") is not None
            is_wildcard = m.group("wildcard") is not None
            # the misclassification hazard the grammar ordering exists to
            # kill: a PLAIN wildcard (never `static`)
            # names a whole PACKAGE, never a single class -- no file on
            # disk could ever be "the" target, so it is always unresolved
            # and never enters the resolver at all. Checked with
            # `is_static` already known (not merely "is this a
            # wildcard"), so a static-wildcard -- which DOES resolve, to
            # the class its members belong to; `path` already excludes
            # the trailing `.*` -- is never misfiled into this branch.
            if is_wildcard and not is_static:
                rows.append({"src_file": uid,
                            "target_file":
                                path + re.sub(r"\s+", "",
                                              m.group("wildcard")),
                            "kind": "import", "line": line_no,
                            "resolved": False,
                            "unresolved_reason": "wildcard_import"})
                continue
            if own_root is None:
                rows.append({"src_file": uid, "target_file": path,
                            "kind": "import", "line": line_no,
                            "resolved": False,
                            "unresolved_reason": "importer_root_underivable"})
                continue
            # Static-wildcard and plain/static all resolve THE SAME way
            # from here: `path` is the full dotted spec (a static
            # import's trailing member name included) -- the resolver's
            # own progressive suffix-stripping drops it exactly like a
            # nested-class segment, so no separate member-dropping step
            # is needed; the resolved file is always the CLASS, never a
            # member, by construction of what can exist on disk.
            refusal_reason = []
            resolved_uid, ok = _resolve_java_import(
                path, own_root, known_uids, java_roots,
                refusal_reason=refusal_reason)
            row = {"src_file": uid,
                  "target_file": resolved_uid if ok else path,
                  "kind": "import", "line": line_no, "resolved": ok}
            if refusal_reason:
                row["unresolved_reason"] = refusal_reason[0]
                if coverage_out is not None:
                    # counts ROWS, one per refused import row -- the
                    # statement-level rollup in build_edges_artifact counts
                    # STATEMENTS instead; the two are never divided one by
                    # the other.
                    coverage_out["java_import_cross_root_held"] = (
                        coverage_out.get("java_import_cross_root_held", 0)
                        + 1)
            rows.append(row)
    elif lang == "js":
        # the JS/TS lane gets its OWN resolution, exactly as the Python
        # lane above does, instead of the generic add()/resolve_target
        # path. The two resolvers are not interchangeable: resolve_target
        # completes only (.py, /__init__.py, .js, .jsp, .jspf) and knows
        # nothing of index.* or tsconfig aliases, so an import landing on
        # a .ts/.tsx/.jsx/.mjs/.cjs file, an import into a directory, and
        # EVERY alias import could never resolve here -- only a specifier
        # carrying a literal .js suffix could, an idiom TypeScript projects
        # specifically avoid. resolve_js_specifier, the resolver
        # build_call_graph also uses, handles all of those, so this lane
        # calls it. Bare package names stay correctly unresolved.
        # `tsconfig_cfg` is an optional parameter; absent, aliases simply
        # do not resolve (never a guessed one) and everything else still
        # does.
        #
        # A match counts only where its keyword stands in code. The
        # comments-only view this lane reads keeps every string's text, so an
        # import or a require spelled inside a string matches too. The check
        # is jscalls' two-view cross-check over the keyword and what follows
        # it up to the specifier's opening quote: the code view blanks every
        # string, so that stretch reads alike in both views only where it is
        # code. Where the code view says "in a string", the view that keeps a
        # hole's code is asked: a require written in a template literal's
        # `${...}` is code there, and a template literal the string reader
        # declined is kept there as written, so its matches stay as they
        # were. A match that is text in both is left out and counted. Each
        # view is built once per file, the second only for a file that
        # needs it.
        code_view = None        # the code view, built at the first match
        hole_code_view = None   # the view keeping a hole's code, built at the first match in a string
        in_string = 0           # the matches left out for standing in a string's text
        for pattern, kind in ((_JS_REQUIRE, "require"),
                              (_JS_IMPORT, "import")):
            for m in pattern.finditer(blanked):
                # the keyword up to the specifier's opening quote: the quoted
                # specifier is blanked by the code view wherever it stands
                clause = (m.start(), m.start(1) - 1)
                if code_view is None:
                    code_view = (cache.blanked_for_ext(uid, ext) if cache is not None
                                 else sym.blank_for_ext(ext, raw))
                if not jscalls._two_view_real(code_view, blanked, clause):
                    if hole_code_view is None:
                        hole_code_view = (
                            cache.blanked_keeping_hole_code(uid, ext) if cache is not None
                            else sym.blank_for_ext(ext, raw, keep_hole_code=True))
                    if not jscalls._two_view_real(hole_code_view, blanked, clause):
                        in_string += 1
                        continue
                spec = m.group(1)
                resolved_uid, _method, _alias = resolve_js_specifier(
                    spec, uid, tsconfig_cfg or {}, known_uids)
                rows.append({"src_file": uid,
                            "target_file": resolved_uid or spec,
                            "kind": kind,
                            "line": blanked.count("\n", 0, m.start()) + 1,
                            "resolved": resolved_uid is not None})
        if in_string and coverage_out is not None:
            coverage_out[JS_INCLUDE_IN_STRING_DROPPED] = (
                coverage_out.get(JS_INCLUDE_IN_STRING_DROPPED, 0) + in_string)
        # ADD-not-REDIRECT -- the rows below are NEW rows, from the SAME
        # hoisted `js_facts` pass build_call_graph already shares, never a
        # second read/re-parse of this file. `js_facts` is optional and
        # defaults to None, so a caller that threads no facts (every test
        # that calls this function directly included) gets none of these
        # rows -- the same tsconfig_cfg precedent.
        if js_facts is not None:
            for site in js_facts.reexports:
                resolved_uid, _method, _alias = resolve_js_specifier(
                    site["spec"], uid, tsconfig_cfg or {}, known_uids)
                rows.append({"src_file": uid,
                            "target_file": resolved_uid or site["spec"],
                            "kind": "reexport", "line": site["line"],
                            "resolved": resolved_uid is not None,
                            "names": site["names"],
                            "type_only": site["type_only"]})
            for spec, line in js_facts.dynamic_imports:
                resolved_uid, _method, _alias = resolve_js_specifier(
                    spec, uid, tsconfig_cfg or {}, known_uids)
                rows.append({"src_file": uid,
                            "target_file": resolved_uid or spec,
                            "kind": "dynamic-import", "line": line,
                            "resolved": resolved_uid is not None})
            for spec, line in js_facts.sideeffect_imports:
                # same shape as include/import.js -- a grammar extension
                # of the EXISTING "import" kind, never a new kind of its
                # own.
                resolved_uid, _method, _alias = resolve_js_specifier(
                    spec, uid, tsconfig_cfg or {}, known_uids)
                rows.append({"src_file": uid,
                            "target_file": resolved_uid or spec,
                            "kind": "import", "line": line,
                            "resolved": resolved_uid is not None})
            # _JS_IMPORT's own clause span
            # `[^;\n"']*?` explicitly excludes `\n`, so a multi-line clause
            # import (`import {\n  a,\n} from "m"`) gets NO include row
            # from the loop above (not unresolved -- ABSENT), although
            # jscalls' own _STATIC_IMPORT (multi-line-safe) traces the SAME
            # statement's binding; without a row here a member_resolved
            # row's own `through` could cite a declaration with no include
            # edge from the same source at all. ADD-not-REDIRECT:
            # js_facts.import_statements carries ONE entry per static
            # import DECLARATION (every clause form, multi-line included).
            #
            # a row is
            # added here for a statement iff its own `multiline` flag is
            # True -- computed once in jscalls.py from the statement's
            # real source span, never guessed here. This is the exact
            # condition under which the single-line loop above (and the
            # sideeffect loop just above) cannot already have produced
            # this row, since `_JS_IMPORT`'s own clause span excludes `\n`
            # outright -- so a multiline statement is unconditionally new,
            # and a non-multiline one is unconditionally already present.
            # A (line, target) dedup key would be wrong: two
            # DISTINCT statements can share one physical line and resolve
            # to the same target (one single-line, one wrapped, both
            # importing the same module) -- keying on the pair would
            # conflate the genuinely-new multi-line statement with the
            # already-produced single-line one and drop it.
            for stmt in js_facts.import_statements:
                if not stmt.get("multiline"):
                    continue   # already produced by an earlier loop above
                resolved_uid, _method, _alias = resolve_js_specifier(
                    stmt["spec"], uid, tsconfig_cfg or {}, known_uids)
                rows.append({"src_file": uid,
                            "target_file": resolved_uid or stmt["spec"],
                            "kind": "import", "line": stmt["line"],
                            "resolved": resolved_uid is not None})
    elif lang == "c":
        # The directive is read LINE BY LINE off two
        # views of the same text at the same positions: the GATE is the
        # comments-only blanked line (so a `#include` living inside a
        # block comment is not a directive at all), and the TARGET is
        # read back off the RAW line. That pairing is what keeps a real
        # `#include "a.h" /* note */` whole while refusing the commented
        # one, and it is why the C entry in _LANG_BLANK_CONFIG is keyed
        # `strings` and not `preserve_strings` -- this comments-only seam
        # pops that key to protect the quoted target, and an entry
        # already spelled `preserve_strings` would leave the pop nothing
        # to find and blank the target away.
        #
        # A physical line whose predecessor ends in a backslash is a
        # directive/macro TAIL, never a directive of its own: a
        # continued `#define` whose tail line happens to be shaped like
        # `#include "x"` mints nothing.
        domain = (c_include_domain if c_include_domain is not None
                  else derive_c_include_domain(known_uids))
        raw_lines = raw.split("\n")
        blank_lines = blanked.split("\n")
        for i, gate_line in enumerate(blank_lines):
            if i >= len(raw_lines):
                break
            if i and raw_lines[i - 1].rstrip().endswith("\\"):
                continue
            if not gate_line.lstrip().startswith("#"):
                continue
            m = _C_INCLUDE.match(raw_lines[i])
            if m is None:
                continue
            delimiter, target = m.group(1), m.group(2).replace("\\", "/")
            if delimiter == "<":
                # ANGLE: never resolved, not even on an exact in-repo
                # match. Position licenses drawing; name-matching does
                # not, and what an angle include reaches is decided by a
                # toolchain search path this scan cannot see.
                rows.append({"src_file": uid, "target_file": target,
                            "kind": "include", "line": i + 1,
                            "resolved": False,
                            "unresolved_reason": C_ANGLE_HELD})
                if coverage_out is not None:
                    coverage_out[C_ANGLE_HELD] = (
                        coverage_out.get(C_ANGLE_HELD, 0) + 1)
                    # always written beside the held count, 0 included --
                    # the sentence's honesty split needs the zero as much
                    # as it needs the number.
                    coverage_out[C_ANGLE_NAMING_IN_REPO] = (
                        coverage_out.get(C_ANGLE_NAMING_IN_REPO, 0)
                        + (1 if _c_angle_names_in_repo(target, domain)
                           else 0))
                continue
            resolved_target, ok, reason = _resolve_c_quoted_include(
                target, uid, domain)
            row = {"src_file": uid, "target_file": resolved_target,
                  "kind": "include", "line": i + 1, "resolved": ok}
            if reason is not None:
                row["unresolved_reason"] = reason
                if coverage_out is not None:
                    coverage_out[reason] = coverage_out.get(reason, 0) + 1
            rows.append(row)
    elif lang == "rb":
        # both keywords are read off the SAME comments-only `blanked` view
        # every arm above reads -- a require/require_relative living
        # inside a `#` comment is blanked away before either regex below
        # ever sees it, and a trailing same-line comment blanks only its
        # own tail, leaving the statement before it whole. Unlike C, there
        # is no second, raw-text read here: a target read off the
        # destructive code view instead loses every site -- string content
        # is exactly the payload this lane wants.
        domain = (rb_include_domain if rb_include_domain is not None
                  else derive_rb_include_domain(known_uids))
        for line_no, line in enumerate(blanked.split("\n"), start=1):
            m = _RB_REQUIRE_RELATIVE.match(line)
            if m is not None:
                target = m.group(1)
                resolved_target, ok, reason = _resolve_rb_require_relative(
                    target, uid, domain)
                row = {"src_file": uid, "target_file": resolved_target,
                      "kind": "require_relative", "line": line_no,
                      "resolved": ok}
                if reason is not None:
                    row["unresolved_reason"] = reason
                    if coverage_out is not None:
                        coverage_out[reason] = coverage_out.get(reason, 0) + 1
                rows.append(row)
                continue
            m = _RB_REQUIRE.match(line)
            if m is not None:
                target = m.group(1)
                rows.append({"src_file": uid, "target_file": target,
                            "kind": "require", "line": line_no,
                            "resolved": False,
                            "unresolved_reason": RB_REQUIRE_LOADPATH_HELD})
                if coverage_out is not None:
                    coverage_out[RB_REQUIRE_LOADPATH_HELD] = (
                        coverage_out.get(RB_REQUIRE_LOADPATH_HELD, 0) + 1)
                    coverage_out[RB_REQUIRE_NAMING_IN_REPO] = (
                        coverage_out.get(RB_REQUIRE_NAMING_IN_REPO, 0)
                        + (1 if _rb_require_names_in_repo(target, domain)
                           else 0))

    if lang == "go":
        # THE GRAIN, disclosed where consumers will look: a resolved Go
        # import emits ONE ROW PER .go FILE in the licensed directory,
        # because go.mod licenses a prefix -> DIRECTORY mapping and every
        # file in that directory is inside the license. Electing a single
        # representative file would be name-matching wearing resolution's
        # clothes -- nothing in the repo states the import reaches THAT
        # file rather than its sibling. The consequence is honest and
        # deliberate: this is a PACKAGE-GRAIN fact expressed at FILE
        # grain, so a consumer counting at file grain sees counts that
        # scale with package size BY DESIGN, not by defect.
        code_view = (cache.blanked_for_ext(uid, ext) if cache is not None
                     else sym.blank_for_ext(ext, raw))
        for line_no, _alias, target in go_import_specs(code_view, blanked):
            if not go_module_path:
                # THE THIRD STATE. We do not know the module at all, so
                # nothing is position-licensed and EVERYTHING holds. Kept
                # distinct from the external reason on purpose: "this
                # import is outside the module we know" and "we do not
                # know the module" are different facts about our OWN
                # knowledge, and collapsing them would claim knowledge
                # from ignorance.
                reason = GO_MODULE_UNDECLARED_HELD
            elif (target == go_module_path
                  or target.startswith(go_module_path + "/")):
                rel = target[len(go_module_path):].lstrip("/")
                pkg_files = _go_package_files(rel, known_uids)
                if pkg_files:
                    for target_file in pkg_files:
                        rows.append({"src_file": uid,
                                    "target_file": target_file,
                                    "kind": "import", "line": line_no,
                                    "resolved": True})
                    continue
                # In the module, but the licensed directory holds no
                # non-test .go file this scan can see (excluded from the
                # scan, or test-only). NOT "external" -- saying so would
                # be false about a path the manifest DID license -- and
                # not silent either, which is why it is counted.
                reason = GO_IMPORT_INMODULE_ABSENT
            else:
                reason = GO_IMPORT_EXTERNAL_HELD

            rows.append({"src_file": uid, "target_file": target,
                        "kind": "import", "line": line_no,
                        "resolved": False, "unresolved_reason": reason})
            if coverage_out is not None:
                coverage_out[reason] = coverage_out.get(reason, 0) + 1
                if reason == GO_IMPORT_EXTERNAL_HELD:
                    # C's shape verbatim, THE ZERO INCLUDED -- the
                    # sentence's honesty split needs the zero as much as
                    # it needs the number. Written only beside the
                    # external count: with no module path there is no
                    # prefix to strip, so "names in repo" has no
                    # defensible meaning in the undeclared state.
                    coverage_out[GO_IMPORT_NAMING_IN_REPO] = (
                        coverage_out.get(GO_IMPORT_NAMING_IN_REPO, 0)
                        + (1 if _go_import_names_in_repo(target, known_uids)
                           else 0))
    return rows


# ===========================================================================
# References: src=/href= under a declared asset root
# ===========================================================================

def extract_references_for_file(uid: str, ext: str, raw: str, webroot: str,
                                asset_roots: list, asset_exclude: list,
                                known_uids: set, cache=None) -> tuple:
    """Returns (rows, nested_skip_triggered). A config declaring no
    asset_roots produces no references at all -- config-not-code, an
    empty default is inert, never a guessed root.

    The raw attribute value is cleaned in three steps -- strip a leading
    JSP/EL expression prefix
    (generically, not one literal spelling), strip a query string or
    fragment, then the CLEANED (still webroot-relative, asset-root-
    anchored) candidate is routed through resolve_target so the
    configured webroot actually applies -- a membership check directly
    against a bare, un-joined path would leave EVERY reference unresolved
    whenever a scanned repo's webroot is anything other than the default
    "."."""
    if not asset_roots:
        return [], False
    # shared via `cache` when threaded through -- see
    # extract_includes_for_file's identical note. Unlike
    # extract_includes_for_file, this scan has NO prior lang gate -- it
    # runs over EVERY manifest file regardless of extension (src=/href=
    # references can live in .html/.css/any asset-adjacent file, not just
    # a known code grammar), so the bare fallback below opts into the
    # mixed-tree passthrough explicitly, matching
    # FileCache.blanked_comments_only's own hard-coded allow_unknown=True.
    blanked = (cache.blanked_comments_only(uid, ext) if cache is not None
              else sym.blank_comments_only(ext, raw, allow_unknown=True))
    rows = []
    nested_skip = False
    for m in _SRC_HREF.finditer(blanked):
        raw_val = m.group(1) if m.group(1) is not None else m.group(2)
        cleaned = _LEADING_EXPR_PREFIX.sub("", raw_val)
        cleaned = _QUERY_OR_FRAGMENT.sub("", cleaned)
        cleaned = cleaned.lstrip("/")
        # normalized through the same posixpath.normpath discipline
        # _norm_webroot uses -- "js/",
        # "js//", and "./js" in EITHER the declared asset_roots entry or
        # the markup's own src=/href= value must compare equal, never
        # silently miss each other over a spelling variance neither side
        # is wrong to have used.
        if cleaned:
            cleaned = posixpath.normpath(cleaned)
        line_no = blanked.count("\n", 0, m.start()) + 1
        matched_root = next(
            (posixpath.normpath(r.strip("/")) + "/" for r in asset_roots
             if cleaned.startswith(posixpath.normpath(r.strip("/")) + "/")),
            None)
        if matched_root is None:
            continue
        if any(sym.glob_match(cleaned, pat) for pat in asset_exclude):
            continue
        remainder = cleaned[len(matched_root):]
        if "/" in remainder:
            # a reference nested one or more directories below the root is
            # not one of our units (mirrors the scanned repo's own scanner) --
            # skipped, and the reason is recorded once in coverage.blind.
            nested_skip = True
            continue
        # asset references are conventionally webroot-anchored regardless
        # of whether the markup wrote a leading "/" (unlike includes,
        # which are genuinely includer-relative) -- always route through
        # resolve_target's webroot branch.
        resolved_uid, ok = resolve_target("/" + cleaned, uid, webroot, known_uids)
        rows.append({"src_file": uid, "target_file": resolved_uid if ok else cleaned,
                    "kind": "script", "line": line_no, "resolved": ok})
    return rows, nested_skip


# ===========================================================================
# The cross-symbol call graph: the JSP/Java namespace, both as callers
# and as callees, and a Python bare-name lane -- see ambitgraph/pycalls.py
# for the ast pass and the module docstring above. Further lanes (JS/TS,
# C, Ruby, C++) follow below.
# ===========================================================================

def _read_raw_fallback(repo: Path, uid: str) -> str:
    try:
        return (repo / uid).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _collect_py_facts(files: list, repo: Path, cache=None) -> dict:
    """uid -> pycalls.PyFileFacts for every "py" file, parsed exactly
    once and shared between build_definer_map's definer-pool contribution
    and build_call_graph's caller-side pass below -- ast.parse-ing every
    .py file in a large corpus twice would be
    pure waste for no benefit."""
    facts = {}
    for f in files:
        if f.get("lang") != "py":
            continue
        uid = f["uid"]
        raw = cache.raw(uid) if cache is not None else _read_raw_fallback(repo, uid)
        facts[uid] = pycalls.extract_py_file_facts(raw, MIN_CALL_NAME_LEN)
    return facts


def build_definer_map(files: list) -> dict:
    """name -> set of defining uids over the JSP/Java namespace alone
    (symbols-based, names >= MIN_CALL_NAME_LEN).

    THE SHARED POOL, and only it: the language gate below reads
    _SHARED_POOL_LANGS, so python, js and c (each with their own pool)
    and every future namespace-less language stay out of this dict by
    declaration rather than by a literal kept in step by hand."""
    definer = defaultdict(set)
    for f in files:
        # THE SHARED POOL'S GATE, derived (_SHARED_POOL_LANGS above),
        # never a literal: this is one of the two sites that read the
        # pool's membership, and moving only one of them would be a
        # silent half-fix in either direction.
        if f.get("lang") not in _SHARED_POOL_LANGS:
            continue
        for s in f.get("symbols") or []:
            name = s["name"]
            if len(name) >= MIN_CALL_NAME_LEN:
                definer[name].add(f["uid"])
    return definer


def build_py_definer_map(py_facts: dict) -> dict:
    """name -> set of defining uids over Python files alone: each file's
    module functions, class methods and module-level classes. The pool
    reports which Python names more than one file defines; it never joins
    another language's pool."""
    definer = defaultdict(set)
    for uid, facts in (py_facts or {}).items():
        # module functions and class methods, plus the module-level
        # classes a call can land on: a name is ambiguous over everything
        # a Python call could mean, never a subset of it. module_names is
        # filtered here rather than at its source, which needs every name
        # exactly as written to answer "does the target define this?":
        # the pool is a DISCLOSURE, and a name under the lane's own length
        # floor is one no lane ever traces, so reporting it as an
        # ambiguous name would publish a collision for a population the
        # same coverage block declares out of the lane -- and would not be
        # comparable with the other pools, which all filter before a name
        # enters them.
        pooled = facts.definer_names | {
            name for name in facts.module_names
            if len(name) >= MIN_CALL_NAME_LEN}
        for name in pooled:
            definer[name].add(uid)
    return definer


def _collect_js_facts(files: list, repo: Path, cache=None) -> tuple:
    """Returns (facts: uid -> jscalls.JsFileFacts, unreadable_uids: sorted
    list) for every "js" file (the single lang tag every JS/TS extension
    maps to -- .js/.jsx/.ts/.tsx/.mjs/.cjs), read exactly once and shared
    between the definer-pool contribution and build_call_graph's
    caller-side pass below, the same one-parse-per-file discipline
    _collect_py_facts already uses.

    Both `cache.raw` (symbols.py's FileCache) and this module's own
    `_read_raw_fallback` catch OSError and return "" silently --
    indistinguishable, at this layer, from a genuinely empty file. The
    never-silent law ("a file this pass could not parse contributes no
    facts at all, the same as a file never read" -- counted, never
    silent) applies to a JS read failure too, not just a Python parse
    failure. This module never touches symbols.py, so the detection
    happens here: only when `raw` comes back empty is the file
    independently re-probed with its own try/except -- a genuinely empty
    file re-reads as "" with no exception (never miscounted); a real read
    failure raises again and is recorded."""
    facts = {}
    unreadable = []
    for f in files:
        if f.get("lang") != "js":
            continue
        uid = f["uid"]
        raw = cache.raw(uid) if cache is not None else _read_raw_fallback(repo, uid)
        if raw == "":
            try:
                (repo / uid).read_text(encoding="utf-8", errors="replace")
            except OSError:
                unreadable.append(uid)
                continue
        ext = Path(uid).suffix.lower()
        # every uid reaching here already passed the f["lang"] == "js" gate
        # above, so the cache's own lang resolution agrees with this call's
        # ext by construction -- safe to hand the cache's memoized view
        # straight through instead of a second, uncached computation
        comments_blanked = (
            cache.blanked_comments_only(uid, ext) if cache is not None else None)
        # the code view too: the include lane reads the same one from the cache
        full_blanked = cache.blanked_for_ext(uid, ext) if cache is not None else None
        facts[uid] = jscalls.extract_js_file_facts(
            raw, ext, MIN_CALL_NAME_LEN, comments_blanked=comments_blanked,
            full_blanked=full_blanked)
    return facts, sorted(unreadable)


def build_js_definer_maps(files: list) -> tuple:
    """Returns (definer_ambiguity, definer_target) -- TWO separate name ->
    set(uids) maps, deliberately NOT one shared dict the way
    build_definer_map is for JSP/Java: a `method`-kind symbol here
    is EITHER a real class method OR an object-literal method-shorthand
    property -- this regex extractor
    cannot structurally tell them apart, and NEITHER is ever reachable via
    a top-level named/default import (`import { foo } from './x'` requires
    `foo` to be `x`'s own top-level export, never a property nested inside
    an exported object). So a method-kind name counts for AMBIGUITY
    (definer_ambiguity: function+method) but is NEVER a resolution TARGET
    (definer_target: function only) -- kept as two pools, on purpose, so a
    caller cannot accidentally resolve a bare call to a method (this pool
    is JS-only and never touches build_definer_map's own dict at all)."""
    definer_ambiguity = defaultdict(set)
    definer_target = defaultdict(set)
    for f in files:
        if f.get("lang") != "js":
            continue
        uid = f["uid"]
        for s in f.get("symbols") or []:
            name, kind = s["name"], s["kind"]
            if len(name) < MIN_CALL_NAME_LEN:
                continue
            if kind in ("function", "method"):
                definer_ambiguity[name].add(uid)
            if kind in _call_target_kinds("js"):
                definer_target[name].add(uid)
    return definer_ambiguity, definer_target


def build_c_definer_map(files: list) -> dict:
    """name -> set of defining uids, over C files ONLY -- C's own definer
    pool, the same separate-pool posture
    build_js_definer_maps above already gives JS/TS and for the same
    reason: a name is only honestly ambiguous against the other
    definitions a caller of THAT language could have meant. Folding C
    into build_definer_map's shared pool would let a C definition make a
    previously-unique Java or Python name ambiguous and silently delete
    that language's existing edge -- a cross-language regression no test
    of a single-language corpus can exhibit.

    KIND FILTER: only kind "function" is a definer. C's four type kinds
    (struct/union/enum/typedef) are never call targets, so the shared
    map's kind-blindness is deliberately not inherited -- a struct named
    the same as a function must not make that function's name ambiguous.
    """
    definer = defaultdict(set)
    for f in files:
        if f.get("lang") != "c":
            continue
        uid = f["uid"]
        for s in f.get("symbols") or []:
            if s.get("kind") not in _call_target_kinds("c"):
                continue
            name = s["name"]
            if len(name) >= MIN_CALL_NAME_LEN:
                definer[name].add(uid)
    return definer


CPP_CALL_HELD = defaultdict(int)
# Every reason the C++ call lane holds a site back; each is published in
# edges.json coverage, zero included, whenever the scan holds a C++ file.
CPP_CALL_HELD_TOKENS = (
    "cpp_namespace_definer_ambiguous", "cpp_call_ambiguous_across_tiers",
    "cpp_call_bare_and_qualified_held", "cpp_caller_file_multi_namespace",
    "cpp_namespace_definer_out_of_scope",
    "cpp_member_definer_no_position_evidence")


CPP_TYPE_KINDS = ("class", "struct", "union")
CPP_GLOBAL_NS = "<global>"


def _cpp_type_names(files: list) -> set:
    """Every class/struct/union row name THIS corpus emits, C++ only.

    THE LANG FILTER IS LICENSE, NOT HYGIENE: without it a Java class named
    `Widget` would classify C++'s `Widget::parse` as a member, and the
    separate-pool wall this lane is built on would leak at the classifier
    instead of at the definer pool.
    """
    out = set()
    for f in files:
        if f.get("lang") != "cpp":
            continue
        for s in f.get("symbols") or []:
            if s.get("kind") in CPP_TYPE_KINDS:
                out.add(s.get("name"))
    return out


def _cpp_ns_prefix(name: str, type_names: set) -> str:
    """The NAMESPACE a row lives in -> a prefix, or CPP_GLOBAL_NS.

    Drop the row's own final component, then peel any trailing components
    that are known TYPES, so `shapes::Widget::area` and `shapes::clamp_width`
    both live in `shapes` while `widget_version` lives at global scope.
    Peeling is a LOOP, not one step: a nested class contributes two
    components and a single strip would leave a type in the prefix.
    """
    parts = name.split("::")[:-1]
    while parts and "::".join(parts) in type_names:
        parts.pop()
    return "::".join(parts) if parts else CPP_GLOBAL_NS


def build_cpp_namespace_index(files: list):
    """-> (ns_definers, file_ns). The namespace tier's TWO indexes.

    `ns_definers`: (namespace_prefix, final_component) -> uids, for free
    functions at NAMESPACE scope. Keyed on the PREFIX TOO, never the bare
    name -- keying on the name alone would resolve a bare call to a
    same-named function in an unrelated namespace, letting uniqueness
    stand in for position, which this engine refuses.

    `file_ns`: uid -> the ONE namespace prefix that file's own rows live in,
    or None when they live in two or more.

    WHY THE SINGLE-NAMESPACE CLAUSE EXISTS, and it closes a window that cannot
    be closed otherwise: `c_call_sites` yields no enclosing frame, so the
    namespace of a CALL SITE is unknown. A file's namespace is therefore
    FILE-granular evidence standing in for a SITE-granular fact -- sound
    only when the file exhibits exactly one namespace. A file carrying rows
    in both `util::` and `shapes::` would otherwise draw a bare call inside
    `util::` to `shapes::clamp_width`, which real unqualified lookup never
    reaches.

    GLOBAL SCOPE COUNTS AS A PREFIX. A file mixing `namespace shapes {...}`
    with any file-scope definition (an `extern "C"` shim, a static helper)
    is ambiguous in exactly the same way and holds. Admitting such files
    would recover only about 2% more call sites on a real corpus, at the
    cost of a false-edge window; the strict reading costs almost nothing,
    so it is not a close call.
    """
    type_names = _cpp_type_names(files)
    ns_definers = defaultdict(set)
    file_ns = {}
    for f in files:
        if f.get("lang") != "cpp":
            continue
        uid = f["uid"]
        prefixes = set()
        for s in f.get("symbols") or []:
            name = s.get("name") or ""
            prefixes.add(_cpp_ns_prefix(name, type_names))
            if s.get("kind") not in _call_target_kinds("cpp") or "::" not in name:
                continue
            prefix, tail = name.rsplit("::", 1)
            if len(tail) < MIN_CALL_NAME_LEN or prefix in type_names:
                continue                  # short, or a genuine class member
            ns_definers[(_cpp_ns_prefix(name, type_names), tail)].add(uid)
        file_ns[uid] = next(iter(prefixes)) if len(prefixes) == 1 else None
    return ns_definers, file_ns


def build_cpp_definer_maps(files: list):
    """-> (drawable, class_member_held, namespace_fn_held). C++'s OWN
    definer pool, split THREE ways -- because `"::" in name` conflates two
    epistemically different things and the second one dominates.

    `drawable`: name -> uids, for UNQUALIFIED definers only. These are the
    only definers a bare call site can reach TODAY, and the only ones this
    lane ever draws to.

    WHY THIS SPLIT EXISTS: a qualified definer is not always a MEMBER. On
    a real C++ corpus about a quarter of the qualified function names are
    **free functions at NAMESPACE scope** -- several times the entire
    drawable pool -- so a counter that called every qualified definer a
    "member" would be wrong about a quarter of what it counted, and would
    make the published ceiling ("this lane binds free functions only")
    false in the harmful direction: it binds GLOBAL-scope free functions
    only. A ceiling stated as a number is only worth its label.

    `class_member_held`: final components of definers whose qualifier
    prefix IS a class/struct/union row THIS CORPUS emits. `Widget::parse`
    contributes `parse`. A bare `parse(x)` at namespace scope cannot reach
    it -- no object, no position -- so the position rule stands untouched:
    this is the HELD COUNTER'S INDEX, NOT a resolution index, and it is
    deliberately
    never consulted to draw.

    `namespace_fn_held`: final components of definers whose qualifier is
    NOT a known type, i.e. free functions inside a namespace. A bare call
    from INSIDE that namespace genuinely can reach these. They are still
    not drawn: `c_call_sites` yields no enclosing frame, so drawing them on
    name uniqueness alone would let uniqueness stand in for position.
    Counted separately so the two ceilings never hide inside one
    number, and so this population is measured on every scan.

    CLASSIFYING BY CORPUS EVIDENCE, NOT NAME SHAPE. `A::B::c` is a member
    only if `A::B` is a type row here. A class declared outside the corpus
    therefore lands in `namespace_fn_held` -- it inflates a counter and
    draws nothing, which is the safe direction for a wrong guess.

    A FREE FUNCTION BEATS A SAME-NAMED MEMBER, always -- the caller loop
    consults `drawable` first and only counts a held case when no
    unqualified definer exists. Position over uniqueness, in that order.

    KIND FILTER, as C's pool has: only kind "function" is a definer. C++'s
    class/struct/union rows are types, never call targets.
    """
    type_names = _cpp_type_names(files)
    drawable = defaultdict(set)
    class_member_held, namespace_fn_held = set(), set()
    for f in files:
        if f.get("lang") != "cpp":
            continue
        uid = f["uid"]
        for s in f.get("symbols") or []:
            if s.get("kind") not in _call_target_kinds("cpp"):
                continue
            name = s["name"]
            if "::" in name:
                prefix, tail = name.rsplit("::", 1)
                if len(tail) >= MIN_CALL_NAME_LEN:
                    if prefix in type_names:
                        class_member_held.add(tail)
                    else:
                        namespace_fn_held.add(tail)
                continue
            if len(name) >= MIN_CALL_NAME_LEN:
                drawable[name].add(uid)
    return drawable, class_member_held, namespace_fn_held


def c_call_sites(blanked: str, raw: str) -> list:
    """[(name, line_no)] for every C call site at BRACE DEPTH >= 1.

    THE DEPTH RULE. A parenthesis group at depth 0 in C is a
    prototype, a definition head, or a macro invocation -- never an
    executed call. Without the rule a header of declarations "calls"
    every function it declares, which is one false statement per
    declaration on a rendered page, and every brace-less macro-invocation
    header becomes a site as well; the one rule closes both classes.

    Depth is per POSITION, not per line: `} else { work(); }` carries its
    site at depth 1 even though the line opens at depth 1 and starts with
    a closing brace. Preprocessor DIRECTIVE lines and macro/directive
    CONTINUATION TAILS (a line whose predecessor ends in a backslash) are
    excluded from the site scan AND from the brace counting, so a macro
    body full of unbalanced braces cannot shift the depth of the real code
    after it -- but a CONDITIONAL directive still steers the walk, because
    both arms of an `#ifdef` are live text here and a brace opened in each
    arm would otherwise be counted twice (_c_conditional_depth). A linkage
    brace is transparent whether it is written on the `extern "C"` line or
    on the next one (_c_linkage_transparent), and a stray close clamps at
    zero rather than going negative.

    `blanked` is the full (string-AND-comment) blanked view -- a call
    site is CODE, so a name inside a string literal must not match, and
    a brace inside one must not count. `raw` is read for the backslash
    continuation marks alone, which a comment-blanking pass can erase;
    both views are length-and-newline-preserving over the same text, so
    the two line lists index each other."""
    lines = blanked.split("\n")
    raw_lines = raw.split("\n")
    out = []
    depth = 0
    conditional = []
    prev_code = ""
    for i, line in enumerate(lines):
        if i and i - 1 < len(raw_lines) and raw_lines[i - 1].rstrip().endswith("\\"):
            continue                          # a directive/macro tail
        if line.lstrip().startswith("#"):
            depth = _c_conditional_depth(line, depth, conditional)
            continue                          # a preprocessor directive
        linkage_open = _c_linkage_transparent(line, prev_code)
        if line.strip():
            prev_code = line
        at = []
        for ch in line:
            at.append(depth)
            if ch == "{":
                if linkage_open:
                    linkage_open = False      # transparent: linkage, not scope
                else:
                    depth += 1
            elif ch == "}":
                depth = max(0, depth - 1)
        for m in _C_CALL_SITE.finditer(line):
            if at[m.start()] < 1:
                continue
            out.append((m.group(1), i + 1))
    return out


# ---------------------------------------------------------------------
# Ruby: its OWN definer pool, never the shared one --
# the same separate-pool posture build_js_definer_maps and
# build_c_definer_map already give JS and C, and for the identical
# reason: a Ruby method name is only honestly ambiguous against the
# OTHER Ruby definitions a Ruby caller could have meant. Folding Ruby
# into the shared pool would let a Ruby definition make a previously
# unique Java or Python name ambiguous and silently delete that
# language's existing edge -- a cross-language regression no test of a
# single-language corpus can exhibit.
#
# KIND FILTER: only kind "method" is a definer. Ruby's "class" and
# "module" symbols are never call-binding, so the shared map's
# kind-blindness is deliberately not inherited here either -- a class
# named the same as a method must not make that method's name
# ambiguous.
#
# CORE-NAME EXCLUSION: a handful of method names are also core-library
# vocabulary (Hash/Array/String/Enumerable's own methods) -- a local
# definition of one of these attracts a call site whenever the real
# receiver is a builtin object, which this engine has no type
# information to rule out. These names would account for a large share
# of the lane's edges,
# every one of them wrong whenever the receiver is a builtin rather
# than the local definer. Excluded from the pool entirely (never a
# resolution target) -- a call site can still name one of these (the
# site scan below does not know this list exists), it simply never
# resolves.
#
# OCCURRENCE-KEYED, not file-keyed -- the one way this pool's shape
# differs from build_c_definer_map's. Each set holds one (uid, line)
# tuple per DEFINITION, never one uid per file. A re-opened Ruby class
# can define the same method name twice in the SAME file, two genuinely
# different bodies -- the standing law ("a name defined in more than
# one place draws nothing, never first-wins") applies to that shape
# exactly as it applies across files. A file-keyed set would silently
# collapse the second definition into the first and read the name as
# unique; the occurrence key does not.
RB_CORE_NAMES = frozenset({
    "size", "length", "map", "merge", "select", "reject", "slice",
    "update", "match", "match?", "to_a", "to_h", "to_proc", "bytesize",
    "rewind", "closed?", "=~",
})


def build_rb_definer_map(files: list) -> dict:
    """name -> set of (uid, line) DEFINITION occurrences, over Ruby files
    only. See the module comment directly above for the kind filter, the
    core-name exclusion, and why occurrences are keyed by (uid, line)
    rather than by uid alone."""
    definer = defaultdict(set)
    for f in files:
        if f.get("lang") != "rb":
            continue
        uid = f["uid"]
        for s in f.get("symbols") or []:
            if s.get("kind") not in _call_target_kinds("rb"):
                continue
            name = s["name"]
            if name in RB_CORE_NAMES:
                continue
            if len(name) >= MIN_CALL_NAME_LEN:
                definer[name].add((uid, s["line"]))
    return definer


# THE RUBY SITE RULE: a call site is either a bare NAME
# immediately followed by "(" (no receiver dot) or a DOT-qualified NAME
# with the parens optional -- Ruby never requires parens on a
# receiver-qualified call ("obj.valid?" is a complete call on its own).
# The NAME charset is the method-name charset restricted to what these
# two shapes can actually express: an identifier plus an OPTIONAL
# trailing "?" or "!" -- never a trailing "=" (a setter call is written
# "recv.name = v"; the "=" is never adjacent to the name at a call site)
# and never a bare operator token (used infix -- "a + b", "h[k]" --
# never dotted, never paren-called). Matching only \w+ here would read
# ".empty?" as a call to "empty": a truncated name that either misses
# its real definer entirely or binds a DIFFERENT method that merely
# shares the truncated prefix.
_RB_CALL_NAME = r"[A-Za-z_]\w*[?!]?"
_RB_CALL_SITE = re.compile(
    r"\.\s*(?P<rb_dot>" + _RB_CALL_NAME + r")"
    r"|(?<!\.)\b(?P<rb_bare>" + _RB_CALL_NAME + r")\s*\(")


def rb_call_sites(blanked: str) -> list:
    """[(name, line_no)] for every Ruby call site on the given (string-
    AND-comment-AND-heredoc) blanked view -- production always passes
    the view sym.blank_for_ext(".rb", ...) returns, never raw text, so a
    name spelled inside a string or a heredoc body cannot match. The two
    site shapes are mutually exclusive by construction: the dot branch
    only ever starts at a literal ".", and the bare branch's own
    negative lookbehind refuses to start immediately after one -- so
    "obj.foo(" is read once, as the dot form, never twice."""
    out = []
    for m in _RB_CALL_SITE.finditer(blanked):
        name = m.group("rb_dot") or m.group("rb_bare")
        line_no = blanked.count("\n", 0, m.start()) + 1
        out.append((name, line_no))
    return out


def rb_shape_unreachable_definers(files: list) -> set:
    """The names among every Ruby "method" symbol (any file, no length
    or core-name filter -- this counts DEFINER SHAPES, not pool
    membership) that rb_call_sites' own two shapes -- NAME( and .NAME --
    can never express: a setter (the name ends in "="; its call shape is
    "recv.name = v", where the "=" never sits adjacent to the name) or
    an operator (used infix; never dotted, never paren-called at all).
    Unlike a paren-less bare call, these definer names are a FINITE,
    enumerable set on the definer side alone -- a real count, not a
    prose disclosure standing in for one."""
    names = {s["name"] for f in files if f.get("lang") == "rb"
             for s in (f.get("symbols") or []) if s.get("kind") == "method"}
    return {n for n in names
            if n in sym._RB_OPERATORS_BY_LEN or n.endswith("=")}


# THE RUBY BARE-CALL LOWER BOUND: Ruby calls need neither a
# receiver nor parentheses, so a bare "valid" could be a call or a local
# variable -- indistinguishable without evaluating the method, which
# this engine does not do. An EXACT count of bare calls is genuinely
# impossible on that account. A LOWER bound is not: Ruby's own grammar
# forbids a local variable or parameter name from ending in "?" or "!",
# so a bare "valid?" or "persist!" -- no leading dot, no trailing paren,
# both shapes already read by rb_call_sites above -- CANNOT be anything
# other than a method call, whichever definer it resolves to (or fails
# to). This undercounts by construction (a bare plain-named call like
# "run" is never countable this way) -- that is the bound, not a gap in
# it.
_RB_BARE_PREDICATE_BANG = re.compile(r"(?<!\.)\b([A-Za-z_]\w*[?!])(?!\s*\()")


def rb_bare_call_lower_bound(files: list, repo, cache=None) -> int:
    """A sound lower bound on receiverless, parenless Ruby call sites --
    see the rule above. Scoped to names this scan already knows are real
    Ruby method definitions (build_rb_definer_map's own pool, ambiguous
    entries included: even an ambiguous name's bare occurrence is still
    grammatically a call, merely not one this lane can draw an edge for)
    -- a bare "?"/"!" token spelling a name nothing in this scan defines
    is not counted, since there would be no definer to relate the count
    to. The pool this reuses already excludes core names and short
    names, so neither can inflate this count either.

    A paren-less predicate/bang DEFINITION line ("def valid?") matches
    the same bare shape as a real call to it -- it is a bare "?"-suffixed
    identifier with no dot before it and no paren after -- so it is
    excluded by checking the match's own (uid, line) against the pool's
    own occurrence set for that name: a location the pool already knows
    is a DEFINITION of the name is never also counted as a bare CALL to
    it."""
    repo = Path(repo)
    pool = build_rb_definer_map(files)
    eligible = {n for n in pool if n[-1:] in ("?", "!")}
    if not eligible:
        return 0
    total = 0
    for f in files:
        if f.get("lang") != "rb":
            continue
        uid = f["uid"]
        raw = (cache.raw(uid) if cache is not None
               else _read_raw_fallback(repo, uid))
        if not raw:
            continue
        ext = Path(uid).suffix.lower()
        blanked = (cache.blanked_for_ext(uid, ext) if cache is not None
                   else sym.blank_for_ext(ext, raw))
        for m in _RB_BARE_PREDICATE_BANG.finditer(blanked):
            name = m.group(1)
            if name not in eligible:
                continue
            line_no = blanked.count("\n", 0, m.start()) + 1
            if (uid, line_no) in pool[name]:
                continue                      # the definition line itself
            total += 1
    return total


# THE GO CALL SITE. A name directly before an argument list, or before an
# explicit type-argument list that an argument list follows (`F[int](x)`);
# what stands before the name -- nothing, one receiver name and a dot, or a
# longer receiver and a dot -- is read separately by _go_call_qualifier.
# Three shapes must NOT become sites, and are refused here by construction
# rather than left to fail at resolution, because a phantom name reaching the
# definer lookup is a name that can collide with a real one:
#   `func Name(`          a declaration head, not a use of its own name
#   `func (r T) Name(`    a method declaration head, same reason
#   `f := func() {`       an anonymous function VALUE; the word before the
#                         paren is the keyword itself, never a callee
_GO_CALL_NAME = r"[A-Za-z_]\w*"
# a name, not the tail of a longer word, directly before `(` or `[`
_GO_CALL_SITE = re.compile(r"(?<!\w)(?P<go_name>" + _GO_CALL_NAME + r")\s*(?=[(\[])")

# The qualifier of a call whose receiver is longer than one name: a field
# chain (`c.Request.Header.Get(`), a call's result (`build().Start(`), an
# index or a composite literal. No import alias is spelled this way, so the
# caller can never resolve it as a package and counts it with the receiver
# calls, whose type this scan never infers.
GO_CHAINED_RECEIVER = "<chained receiver>"


def _go_space_before(text: str, index: int) -> int:
    """The position just after the last non-whitespace character before
    `index`; newlines count as whitespace.

    @param text: the blanked file (str)
    @param index: the position to read back from (int)
    @return: that position, or 0 when only whitespace precedes `index` (int)
    """
    while index > 0 and text[index - 1].isspace():
        index -= 1
    return index


def _go_call_qualifier(blanked: str, name_start: int):
    """What qualifies the call whose name begins at `name_start`.

    Logic: read back past whitespace, newlines included; no dot there means a
    bare call. Past the dot, a lone identifier is the qualifier; anything
    longer -- a dot before that identifier, or a receiver ending in a
    bracket -- is a chained receiver.

    @param blanked: the code view of one Go file (str)
    @param name_start: where the call's name begins (int)
    @return: None for a bare call, the receiver's name, or GO_CHAINED_RECEIVER
        (str | None)
    """
    dot_end = _go_space_before(blanked, name_start)
    if dot_end == 0 or blanked[dot_end - 1] != ".":
        return None
    receiver_end = _go_space_before(blanked, dot_end - 1)
    receiver_start = receiver_end
    # walk back over the identifier characters that end the receiver
    while receiver_start > 0 and (blanked[receiver_start - 1].isalnum()
                                  or blanked[receiver_start - 1] == "_"):
        receiver_start -= 1
    if receiver_start == receiver_end:
        return GO_CHAINED_RECEIVER          # `)`, `]` or `}` ends the receiver
    before_receiver = _go_space_before(blanked, receiver_start)
    if before_receiver > 0 and blanked[before_receiver - 1] == ".":
        return GO_CHAINED_RECEIVER          # the receiver is itself a field
    return blanked[receiver_start:receiver_end]


# an interface type's opening: the keyword and its body's brace
_GO_INTERFACE_OPEN = re.compile(r"\binterface\s*\{")


def _go_interface_bodies(blanked: str) -> list:
    """Return the span of every interface type's body in one Go file.

    @param blanked: the code view of one Go file (str)
    @return: (start, end) per body, inside its braces, in file order (list[tuple])
    """
    spans = []
    for match in _GO_INTERFACE_OPEN.finditer(blanked):
        depth = 1
        index = match.end()
        # walk to the brace that closes this body, nested braces counted
        while index < len(blanked) and depth:
            depth += {"{": 1, "}": -1}.get(blanked[index], 0)
            index += 1
        spans.append((match.end(), index))
    return spans


def go_call_sites(blanked: str) -> list:
    """Every Go call site on one file's code view, with its qualifier and line.

    Production passes the view sym.blank_for_ext(".go", ...) returns, never
    raw text, so a call-shaped token inside a comment or a string -- a raw
    string included -- cannot match.
    The tuple is uniform: a bare call carries None in the qualifier slot, so no
    caller branches on the tuple's shape.

    @param blanked: the code view of one Go file (str)
    @return: (qualifier, name, line) per site, qualifier as _go_call_qualifier
        returns it and line 1-based from the start of the file (list[tuple])
    """
    return [(qualifier, name, line_no)
            for _position, qualifier, name, line_no in _go_site_matches(blanked)]


def _go_site_matches(blanked: str) -> list:
    """Return every Go call site on one file's code view, with where its name starts.
    Logic: one pass over the whole text, so a method written on the line after
    its dot keeps that dot as its qualifier. A bracket group after a name is a
    type-argument list only when an argument list follows it. Skipped: a
    declaration's own name, a name a `var`, `const` or `type` spec declares
    (its type may open with a parenthesis), a site named `func` (an anonymous
    function value), and every name inside an interface body (a method
    specification). Lines are counted as the pass moves forward.

    @param blanked: the code view of one Go file (str)
    @return: (name position, qualifier, name, line) per site, as go_call_sites
        describes the last three (list[tuple])
    """
    out = []
    line_no = 1
    counted_to = 0
    interface_bodies = _go_interface_bodies(blanked)
    declared_names = _go_declared_name_positions(blanked)
    # where each name a `var`, `const` or `type` spec declares is written
    spec_names = {position for named, _bound_from in _go_declared_specs(blanked)
                  for _name, position in named}
    for match in _GO_CALL_SITE.finditer(blanked):
        name = match.group("go_name")
        line_no += blanked.count("\n", counted_to, match.start())
        counted_to = match.start()
        if blanked[match.end()] == "[":
            # the first position past the bracket group and the blanks after it on its line
            after = _go_skip_blanks(blanked, _go_group_end(blanked, match.end()))
            if blanked[after:after + 1] != "(":
                continue            # an index or a generic type, not a call
        if any(start <= match.start() < end for start, end in interface_bodies):
            continue                # a method specification, not a call
        if name == "func":
            continue                # `func() {` -- a value, never a callee
        if match.start() in declared_names or match.start() in spec_names:
            continue                # a declaration's own name, or a spec's
        out.append((match.start(), _go_call_qualifier(blanked, match.start()),
                    name, line_no))
    return out


# a Go file's package clause, the first `package <name>` line of its code view,
# a byte-order mark at the file's start allowed before it
_GO_PACKAGE_CLAUSE = re.compile(r"^\N{BYTE ORDER MARK}?[ \t]*package[ \t]+(\w+)", re.M)


def go_package_clause(code_view: str) -> str:
    """The package a Go file declares.

    @param code_view: the file's code view, comments and strings blanked (str)
    @return: the package clause's name, or "" when the file declares none (str)
    """
    match = _GO_PACKAGE_CLAUSE.search(code_view)
    return match.group(1) if match else ""


def go_tool_ignores(uid: str) -> bool:
    """Return whether the go tool leaves a file out of every package.
    Logic: a directory named testdata, and a file or directory whose name
    begins with `.` or `_`, are never part of a package the tool builds.

    @param uid: the file's repository-relative path (str)
    @return: True when the go tool ignores the file (bool)
    """
    return any(part == "testdata" or part.startswith((".", "_"))
               for part in uid.split("/"))


# A Go build constraint, read the way the go tool reads it. Every value below
# is one of three: True, False, or None for "it turns on a tag this scan does
# not fix". Only the tag no build sets is fixed -- `ignore`, and any term of a
# `// +build` line that names no tag at all -- so a constraint comes out False
# exactly when those terms decide it alone.
#
# a `//go:build` line with its margins stripped: the marker, then white space
# as the go tool counts it and the expression, or nothing at all. The class is
# Python's white space less the separators U+001C to U+001F, which the tool
# reads as ordinary characters: a line holding one there is no constraint line
_GO_BUILD_LINE = re.compile(r"//go:build(?:[^\S\x1c-\x1f]+(.*))?$")
# an older `// +build` line with its margins stripped: blanks may stand between
# the slashes and the keyword, and the options, if any, follow a blank
_GO_PLUS_BUILD_LINE = re.compile(r"//[ \t]*\+build(?:[ \t]+(.*))?$")
# one token of a `//go:build` expression, past the blanks before it: a
# parenthesis, `!`, `&&`, `||`, or a run of word characters and dots, which
# _go_is_build_tag then accepts or refuses as a tag
_GO_CONSTRAINT_TOKEN = re.compile(r"[ \t]*(\(|\)|!|&&|\|\||[\w.]+)")
# the most `,` and blank joins one `// +build` line may hold and still be read
_GO_PLUS_BUILD_JOINS = 100
# the most operands -- tags and parenthesised groups together -- one `//go:build`
# expression may hold and still be read
_GO_BUILD_OPERANDS = 1000


def _go_either(left, right):
    """Return the three-valued `||` of two constraint values.

    @param left: True, False or None (bool | None)
    @param right: True, False or None (bool | None)
    @return: True when either side is, False when both are, else None (bool | None)
    """
    if left is True or right is True:
        return True
    return False if left is False and right is False else None


def _go_both(left, right):
    """Return the three-valued `&&` of two constraint values.

    @param left: True, False or None (bool | None)
    @param right: True, False or None (bool | None)
    @return: False when either side is, True when both are, else None (bool | None)
    """
    if left is False or right is False:
        return False
    return True if left is True and right is True else None


def _go_is_build_tag(text: str) -> bool:
    """Return whether a text is a build tag as the go tool spells one.

    @param text: one token of a constraint (str)
    @return: True for one or more letters, decimal digits, `_` or `.` (bool)
    """
    return bool(text) and all(
        char in "_." or char.isalpha() or char.isdecimal() for char in text)


def _go_build_expression_value(expression: str):
    """Return what a `//go:build` expression comes to in a build that never sets `ignore`.
    Logic: the go tool's grammar -- `||` over `&&` over `!` over a tag or a
    parenthesised expression, a doubled `!` refused -- evaluated on two stacks,
    one of values and one of pending operators, so no depth of nesting costs
    more than its own tokens. `ignore` is False and every other tag None. An
    expression of more operands than the go tool reads is refused as it refuses it.

    @param expression: the text after the `//go:build` marker (str)
    @return: False when its `ignore` terms alone make it false, True when they
        alone make it true, None when it turns on other tags (bool | None)
    @raises ValueError: the text is not an expression the go tool's grammar
        reads, or holds more operands than the tool reads
    """
    expression = expression.strip()
    tokens = []
    position = 0
    # cut the text into tokens; anything but blanks between two tokens is unreadable
    while position < len(expression):
        match = _GO_CONSTRAINT_TOKEN.match(expression, position)
        if match is None:
            raise ValueError(f"unreadable text at {expression[position:]!r}")
        tokens.append(match.group(1))
        position = match.end()
    # every tag and every opening parenthesis begins one operand
    operands = sum(token == "(" or _go_is_build_tag(token) for token in tokens)
    if operands > _GO_BUILD_OPERANDS:
        raise ValueError(f"{operands} operands, more than the go tool reads")
    values = []
    # `!`, `&&`, `||` and `(` waiting for the operand or the parenthesis that completes them
    pending = []

    def complete_operand():
        """Apply a `!` that waited for the operand just completed."""
        if pending and pending[-1] == "!":
            pending.pop()
            if values[-1] is not None:
                values[-1] = not values[-1]

    def reduce_while(operators: str):
        """Combine the two top values for each pending operator of the named kinds.

        @param operators: the operators to reduce, as a blank-separated list (str)
        """
        while pending and pending[-1] in operators.split():
            right = values.pop()
            left = values.pop()
            combine = _go_both if pending.pop() == "&&" else _go_either
            values.append(combine(left, right))

    operand_owed = True
    for token in tokens:
        if operand_owed and token == "!" and (not pending or pending[-1] != "!"):
            pending.append("!")
        elif operand_owed and token == "(":
            pending.append("(")
        elif operand_owed and _go_is_build_tag(token):
            # the one tag no build sets is known false; any other could go either way
            values.append(False if token == "ignore" else None)
            complete_operand()
            operand_owed = False
        elif not operand_owed and token in ("&&", "||"):
            # `&&` binds tighter: it waits only for an earlier `&&`, `||` for either
            reduce_while("&&" if token == "&&" else "&& ||")
            pending.append(token)
            operand_owed = True
        elif not operand_owed and token == ")":
            reduce_while("&& ||")
            if not pending or pending.pop() != "(":
                raise ValueError("a `)` closes no parenthesis")
            complete_operand()
        else:
            raise ValueError(f"{token!r} stands where the grammar allows no such token")
    if operand_owed:
        raise ValueError("the expression ends where an operand belongs")
    reduce_while("&& ||")
    if pending:
        raise ValueError("a parenthesis is never closed")
    return values[0]


def _go_plus_build_value(options: str):
    """Return what one `// +build` line comes to in a build that never sets `ignore`.
    Logic: the blank-separated options are alternatives, and an option's
    comma-separated terms must all hold. A term the old syntax cannot read as a
    tag -- empty, a lone or doubled `!`, a name holding any other character --
    is the tag no build sets, as the go tool reads it; so the line never raises,
    and a line with no option at all never holds. A line of more joins than the
    go tool reads is one it refuses, and a refused line constrains nothing.

    @param options: the text after the `+build` keyword (str)
    @return: False, True or None, as _go_build_expression_value answers (bool | None)
    """
    # every comma joins two terms and every gap between options joins two options
    joins = options.count(",") + max(len(options.split()) - 1, 0)
    if joins > _GO_PLUS_BUILD_JOINS:
        return True
    line_value = False
    for option in options.split():
        option_value = True
        for term in option.split(","):
            if term == "!" or term.startswith("!!"):
                term_value = False
            else:
                negated = term.startswith("!")
                name = term[1:] if negated else term
                # an unreadable name and `ignore` are both the never-set tag
                unset = name == "ignore" or not _go_is_build_tag(name)
                term_value = False if unset else None
                if negated and term_value is not None:
                    term_value = not term_value
            option_value = _go_both(option_value, term_value)
        line_value = _go_either(line_value, option_value)
    return line_value


def _go_header_constraints(header: str) -> tuple:
    """Return the build constraint lines the go tool reads in a file's header.
    Logic: walks the lines as the go tool does and stops at the first code. A
    `//go:build` line counts wherever it stands outside a block comment,
    indented or not. A `// +build` line counts only above the last blank line
    that comes before the first line which is not a `//` comment -- so one with
    a block comment between it and that blank line, or with no blank line under
    it, is a plain comment.

    @param header: the file's text from its start, ending just past a newline; the
        text after the last newline is never read (str)
    @return: (each `//go:build` expression, each counted `// +build` line's options) (tuple)
    """
    build_expressions = []
    # every `// +build` line met, as (line index, its options)
    plus_lines = []
    # `// +build` lines count only at a line index below this one
    plus_limit = 0
    # True once a line that is neither blank nor a `//` comment has been met
    past_line_comments = False
    in_block_comment = False
    reached_code = False
    # every whole line: what follows the last newline is the package clause's own line
    for index, line in enumerate(header.split("\n")[:-1]):
        line = line.strip()
        if not line and not past_line_comments:
            plus_limit = index + 1          # the latest blank line still in the comment run
            continue
        if not line.startswith("//"):
            past_line_comments = True
        if not in_block_comment:
            build_line = _GO_BUILD_LINE.fullmatch(line)
            if build_line is not None:
                build_expressions.append(build_line.group(1) or "")
            plus_line = _GO_PLUS_BUILD_LINE.fullmatch(line)
            if plus_line is not None:
                plus_lines.append((index, plus_line.group(1) or ""))
        # walk the line's comments by position, copying nothing: is a block comment
        # open at the line's end, or is this code
        at = 0
        while at < len(line):
            if in_block_comment:
                closed_at = line.find("*/", at)
                if closed_at == -1:
                    break
                in_block_comment = False
                at = closed_at + 2
            elif line[at].isspace():
                at += 1
            elif line.startswith("//", at):
                break
            elif line.startswith("/*", at):
                in_block_comment = True
                at += 2
            else:
                reached_code = True
                break
        if reached_code:
            break
    # of the `// +build` lines met, only those above the limit are constraints
    counted = [options for index, options in plus_lines if index < plus_limit]
    return build_expressions, counted


def _go_build_constraint_value(raw: str, code_view: str):
    """Return what a Go file's build constraint comes to in a build that never sets `ignore`.
    Logic: reads the constraint lines above the package clause; one `//go:build`
    line decides alone, and without one every `// +build` line must hold.

    @param raw: the file's text (str)
    @param code_view: the same file's code view, which locates the clause (str)
    @return: False when no such build compiles the file, True when every one
        does, None when it turns on other tags (bool | None)
    @raises ValueError: the header holds two `//go:build` lines, or one whose
        expression the go tool refuses -- outside its grammar, or of more
        operands than it reads
    """
    clause = _GO_PACKAGE_CLAUSE.search(code_view)
    # the text above the clause's line; a file with no clause is walked whole,
    # every line of it, to its first code
    above = raw[:clause.start()] if clause else raw + "\n"
    build_expressions, plus_lines = _go_header_constraints(
        above.lstrip("\N{BYTE ORDER MARK}"))
    if len(build_expressions) > 1:
        raise ValueError("two //go:build lines in one header")
    if build_expressions:
        return _go_build_expression_value(build_expressions[0])
    value = True
    for options in plus_lines:
        value = _go_both(value, _go_plus_build_value(options))
    return value


def go_build_ignored(raw: str, code_view: str) -> bool:
    """Return whether a Go file's build constraint can never hold, leaving it out of every build.
    Logic: no build sets the `ignore` tag, so a constraint that comes to False
    with `ignore` false and every other tag open can hold in no build. A
    constraint the go tool itself rejects proves nothing, and keeps the file in.

    @param raw: the file's text (str)
    @param code_view: the same file's code view, which locates the clause (str)
    @return: True when the file is never compiled into its package (bool)
    """
    try:
        return _go_build_constraint_value(raw, code_view) is False
    except ValueError:
        return False


def go_build_constraint_unreadable(raw: str, code_view: str) -> bool:
    """Return whether a Go file's header carries a build constraint the go tool rejects.

    @param raw: the file's text (str)
    @param code_view: the same file's code view, which locates the clause (str)
    @return: True for two `//go:build` lines, or an expression the go tool refuses --
        one outside its grammar, or one of more operands than it reads (bool)
    """
    try:
        _go_build_constraint_value(raw, code_view)
    except ValueError:
        return True
    return False


# A Go function's own names. A parameter, a receiver, a named result, a
# declaration's type parameter, a `:=` local, a `var`, a `const` and a local
# `type` all bind a name for the rest of their function, so a call written with that name
# reaches the local value, never a package function. Not read: the type
# parameters written inside a receiver's own type (`func (s *Set[Elem])`).
# The read is per top-level declaration and errs toward binding: a name bound
# inside an inner block that has closed still counts.
_GO_IDENTIFIER = re.compile(_GO_CALL_NAME)
# the keywords that open a type, and so never name a parameter
_GO_TYPE_KEYWORDS = frozenset({"chan", "func", "interface", "map", "struct"})
# the `func` keyword, a declaration's or a function literal's
_GO_FUNC_KEYWORD = re.compile(r"\bfunc\b")
# the short variable declaration operator; its names are read backwards from it
_GO_SHORT_DECLARATION = re.compile(r":=")
# the `range` keyword opening a short declaration's right side
_GO_RANGE_CLAUSE = re.compile(r"[ \t]*range\b")
# a type switch's guard, `.(type)`, as its four tokens read backwards from the brace
_GO_TYPE_SWITCH_GUARD_TOKENS = (")", "type", "(", ".")
# a `var`, `const` or `type` statement: its keyword, then the group form's
# paren or the names of the single form
_GO_SPEC_STATEMENT = re.compile(
    r"\b(var|const|type)\b\s*(\(|(?:[A-Za-z_]\w*\s*,\s*)*[A-Za-z_]\w*)")
# the names opening one spec line inside a group, followed by `=` or by a blank
# and a type, which may itself open with a parenthesis. A value's continuation
# line can be spelled the same way (`check (1)`): _go_declared_specs tells the
# two apart by whether the statement above the line has ended
_GO_VAR_SPEC_NAMES = re.compile(
    r"[ \t]*((?:[A-Za-z_]\w*[ \t]*,[ \t]*)*[A-Za-z_]\w*)(?=[ \t]*=|[ \t]+[^\s=,])")
# a spec line inside a group that lists names and ends in a comma, the rest of
# the list continuing on the next line; the line may end CR-LF
_GO_VAR_SPEC_CONTINUED = re.compile(r"[ \t]*((?:[A-Za-z_]\w*[ \t]*,[ \t]*)+)\r?$")
# a line inside a `const` group holding a name list and nothing else: each name
# on it repeats the spec above; the line may end CR-LF
_GO_CONST_REPEAT = re.compile(r"[ \t]*((?:[A-Za-z_]\w*[ \t]*,[ \t]*)*[A-Za-z_]\w*)[ \t]*\r?$")


def _go_skip_blanks(text: str, index: int) -> int:
    """Return the first position at or after `index` that is not a space or a tab.
    Logic: stops at a newline, which ends a Go statement once a closing bracket
    or a name ends its line.

    @param text: the code view (str)
    @param index: where to start (int)
    @return: that position, or len(text) (int)
    """
    while index < len(text) and text[index] in " \t":
        index += 1
    return index


def _go_group_end(text: str, open_index: int) -> int:
    """Return the position just past the bracket closing the group that opens at `open_index`.

    @param text: the code view (str)
    @param open_index: the position of an opening `(` or `[` (int)
    @return: the position after its closing bracket, or len(text) when it never closes (int)
    """
    depth = 0
    for index in range(open_index, len(text)):
        if text[index] in "([{":
            depth += 1
        elif text[index] in ")]}":
            depth -= 1
            if depth == 0:
                return index + 1
    return len(text)


def _go_parameter_names(group: str) -> list:
    """Return the names one parameter, receiver, result or type-parameter list binds.
    Logic: Go names every entry of such a list or none; an entry of two words or
    more is a name and its type, and a lone word is a name only when another
    entry of the list is named (`a, b int`).

    @param group: the list with its brackets (str)
    @return: the bound names, in order (list[str])
    """
    entries = []
    depth = 0
    start = 1
    # split inside the outer brackets at each top-level comma
    for index in range(1, len(group) - 1):
        if group[index] in "([{":
            depth += 1
        elif group[index] in ")]}":
            depth -= 1
        elif group[index] == "," and depth == 0:
            entries.append(group[start:index])
            start = index + 1
    entries.append(group[start:len(group) - 1])
    # each entry's words; the first word is a name when it is an identifier
    words = [entry.split() for entry in entries if entry.strip()]
    first_words = [entry[0] for entry in words
                   if _GO_IDENTIFIER.fullmatch(entry[0])
                   and entry[0] not in _GO_TYPE_KEYWORDS]
    named = any(len(entry) >= 2 and entry[0] in first_words for entry in words)
    return first_words if named else []


def _go_func_head(text: str, after_keyword: int) -> tuple:
    """Return the names one `func` head binds, and where its last group ends.
    Logic: an optional parenthesised group (a receiver, or a literal's
    parameters); then, for a declaration, its name, type parameters and
    parameters; then a parenthesised result list, whose names bind too. Every
    group after the first starts on the line the previous one ends on.

    @param text: the code view (str)
    @param after_keyword: the position just past the `func` keyword (int)
    @return: (bound names, the position past the head's last group) (tuple)
    """
    names = []
    head_end = after_keyword
    index = _go_skip_blanks(text, after_keyword)
    opened_with_group = index < len(text) and text[index] == "("
    if opened_with_group:
        head_end = _go_group_end(text, index)
        names += _go_parameter_names(text[index:head_end])
        index = _go_skip_blanks(text, head_end)
    declared = _GO_IDENTIFIER.match(text, index)
    # a declaration's name is directly followed by its parameters or type parameters
    if declared is not None and declared.group() not in _GO_TYPE_KEYWORDS:
        after_name = _go_skip_blanks(text, declared.end())
        if after_name < len(text) and text[after_name] in "([":
            index = after_name
            if text[index] == "[":
                head_end = _go_group_end(text, index)
                names += _go_parameter_names(text[index:head_end])
                index = _go_skip_blanks(text, head_end)
            if index < len(text) and text[index] == "(":
                head_end = _go_group_end(text, index)
                names += _go_parameter_names(text[index:head_end])
                index = _go_skip_blanks(text, head_end)
    elif not opened_with_group:
        return [], after_keyword
    # a parenthesised result list may name its results
    if index < len(text) and text[index] == "(":
        head_end = _go_group_end(text, index)
        names += _go_parameter_names(text[index:head_end])
    return names, head_end


def _go_declared_name_positions(blanked: str) -> set:
    """Return where every function and method declaration's own name starts.
    Logic: a declaration opens its line with `func`; a receiver group, matched by
    its brackets so a parenthesised type or a receiver over several lines is read
    whole, may follow; the name is the identifier after it, when an argument or
    type-parameter list follows the name. A function literal has no such name.

    @param blanked: the code view of one Go file (str)
    @return: the start position of each declared name (set[int])
    """
    positions = set()
    for match in _GO_FUNC_KEYWORD.finditer(blanked):
        line_start = blanked.rfind("\n", 0, match.start()) + 1
        if blanked[line_start:match.start()].strip():
            continue                # not at its line's start: a literal or a type
        index = _go_skip_blanks(blanked, match.end())
        if index < len(blanked) and blanked[index] == "(":
            index = _go_skip_blanks(blanked, _go_group_end(blanked, index))
        name = _GO_IDENTIFIER.match(blanked, index)
        if name is None:
            continue
        after = _go_skip_blanks(blanked, name.end())
        if after < len(blanked) and blanked[after] in "([":
            positions.add(name.start())
    return positions


def _go_word_before(text: str, index: int) -> str:
    """Return the identifier that ends just before a position, blanks between them skipped.

    @param text: the code view (str)
    @param index: the position to read back from (int)
    @return: that identifier, or "" when anything but a name stands there (str)
    """
    end = index
    while end > 0 and text[end - 1] in " \t":
        end -= 1
    start = end
    # back over the letters, digits and underscores of the name that ends there
    while start > 0 and (text[start - 1].isalnum() or text[start - 1] == "_"):
        start -= 1
    return text[start:end]


def _go_func_is_a_type(text: str, keyword_start: int) -> bool:
    """Return whether a `func` keyword writes a function TYPE, judged by the bracket before it.
    Logic: past the blanks on its own line, a `)` before the keyword closes the
    parameter list whose result the type is, and a `]` closes the brackets of a
    slice, array or map type whose element it is; a brace after such a type is
    never its body. After the keyword `chan` the `func` is the channel's element
    type. Every other position is left to _go_body_follows, which binds a head's
    names only when a body follows it. Given up toward binding: a func type
    after `*` or after `chan<-`, a position a function literal can stand in too.

    @param text: the code view (str)
    @param keyword_start: the position of the `func` keyword (int)
    @return: True when the keyword can open neither a declaration nor a literal (bool)
    """
    if _go_word_before(text, keyword_start) == "chan":
        return True                 # no function literal can follow the keyword `chan`
    before = keyword_start
    # back over the spaces and tabs between the keyword and what stands before it
    while before > 0 and text[before - 1] in " \t":
        before -= 1
    return before > 0 and text[before - 1] in ")]"


def _go_body_follows(text: str, index: int) -> bool:
    """Return whether a function body's brace follows a `func` head on its own line.
    Logic: walks past a result type at bracket depth 0, stepping over the braces
    of an `interface{...}` or `struct{...}` type, which belong to the type; the
    next `{` opens a body, while a newline, a `;`, a `,`, an `=` or a closing
    bracket first means the head was a function TYPE, whose names bind nothing.

    @param text: the code view (str)
    @param index: the position past the head's last group (int)
    @return: True when a body follows (bool)
    """
    depth = 0
    while index < len(text):
        char = text[index]
        if char in "([":
            depth += 1
        elif char in ")]":
            if depth == 0:
                return False        # the head sits inside an enclosing list
            depth -= 1
        elif depth == 0:
            if char == "{" and _go_word_before(text, index) in ("interface", "struct"):
                index = _go_group_end(text, index)      # the result type's own braces
                continue
            if char == "{":
                return True
            if char in "\n;,=}":
                return False
        index += 1
    return False


def _go_short_declaration_names(text: str, operator_index: int) -> tuple:
    """Return the names a `:=` declares and where their list starts, read backwards from it.
    Logic: a name, then a comma before it, then the name before that; the list
    may break its line after a comma, so the blanks crossed there include a line
    end, while a name and the comma after it always share a line.

    @param text: the code view (str)
    @param operator_index: the position of the `:=` (int)
    @return: (the declared names, last first; the position of the first name
        written, or of the operator when it declares none) (tuple)
    """
    names = []
    list_start = operator_index
    index = operator_index
    while True:
        # back over the spaces and tabs before a name
        while index > 0 and text[index - 1] in " \t":
            index -= 1
        name_end = index
        while index > 0 and (text[index - 1].isalnum() or text[index - 1] == "_"):
            index -= 1
        if index == name_end or not (text[index].isalpha() or text[index] == "_"):
            return names, list_start
        names.append(text[index:name_end])
        list_start = index
        before = index
        # back over the blanks before the name, a line end among them
        while before > 0 and text[before - 1] in " \t\r\n":
            before -= 1
        if before == 0 or text[before - 1] != ",":
            return names, list_start
        index = before - 1


def _go_guard_ends_at(text: str, start: int, end: int) -> bool:
    """Return whether a type switch's `.(type)` guard is the last thing written before a position.
    Logic: reads backwards from the position, past the white space before each
    of the guard's four tokens -- a blanked comment is white space too -- so the
    guard is found however far it stands from its brace, and a brace that no
    guard precedes costs only the white space before it.

    @param text: the code view (str)
    @param start: where the declaration's right side begins; nothing before it is read (int)
    @param end: the position of the brace (int)
    @return: True when the text between the two ends in the guard (bool)
    """
    for token in _GO_TYPE_SWITCH_GUARD_TOKENS:
        while end > start and text[end - 1].isspace():
            end -= 1
        # the token must fit after `start` and be the text that ends here
        if end - len(token) < start or not text.startswith(token, end - len(token)):
            return False
        end -= len(token)
    return True


def _go_statement_end(text: str, index: int, in_case: bool) -> int:
    """Return where the statement holding a declaration ends, so its names bind from there.
    Logic: walks at the declaration's own bracket depth to the first `;` or
    newline; a closing bracket below that depth ends the statement too, and a
    function literal's body on the right side is walked through, so the literal
    never sees the name it is assigned to. Two headers bind at the brace that
    opens their body instead -- a `range` clause, and a type switch's `.(type)`
    guard -- and a `case` clause's declaration ends at the clause's colon.

    @param text: the code view (str)
    @param index: the position just past the declaration's operator or keyword (int)
    @param in_case: True when the declaration is a `case` clause's own (bool)
    @return: the position the names bind from (int)
    """
    ranged = _GO_RANGE_CLAUSE.match(text, index) is not None
    depth = 0
    position = index
    while position < len(text):
        char = text[position]
        if depth == 0:
            if char in ";\n" or (in_case and char == ":"):
                return position
            # the brace opening a range loop's body, or a type switch's after its guard
            if char == "{" and (ranged or _go_guard_ends_at(text, index, position)):
                return position
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
            if depth < 0:
                return position
        position += 1
    return len(text)


def _go_names_in(text: str, start: int, end: int) -> list:
    """Return each identifier written in one span of a name list, with where it stands.

    @param text: the code view (str)
    @param start: where the list begins (int)
    @param end: where the list ends (int)
    @return: (name, position) pairs in written order (list[tuple])
    """
    return [(name.group(), name.start()) for name in _GO_IDENTIFIER.finditer(text, start, end)]


def _go_statement_runs_on(line: str) -> bool:
    """Return whether a line of the code view ends with its Go statement unfinished.
    Logic: Go ends a statement at a `;`, and at a line end that follows a name,
    a literal or a closing bracket. In the code view a quoted string and a
    comment are blank and a raw string keeps its two backticks: a backtick
    before the line end closes a literal, and a blank there may stand for a
    string or a comment and is read as an end. Only a line ending directly in
    another character -- an operator, a comma, an opening bracket -- is known
    to run on. Given up, each read as ended: an operator with a comment or a
    blank after it, a statement carried over a blank or comment line, and a
    selector broken after its dot.

    @param line: one line of the code view, without its newline (str)
    @return: True when the next line continues this line's statement (bool)
    """
    # the character directly before the line end, a CR-LF ending's `\r` set aside
    last = line.rstrip("\r")[-1:]
    return bool(last) and not (last.isspace() or last.isalnum() or last in "_.;)]}`")


def _go_declared_specs(code_view: str) -> list:
    """Return every `var`, `const` and `type` spec in one Go file, with where its names bind.
    Logic: a spec's names bind where _go_statement_end ends its statement, in
    the single form and in a group alike: at the first line end outside its
    brackets, so a value that runs on past such a line end binds its name at
    the end of the first line. In a group a spec opens a line at the group's own
    bracket depth -- a line inside a nested body, such as a struct type's
    fields, is no spec -- and only once the statement above it has ended, so a
    line that continues a value declares nothing. A name list ending its line
    in a comma waits for the line that types it. In a `const` group a line of
    names alone repeats the spec above it, and binds at its own end.

    @param code_view: the code view of one Go file (str)
    @return: per spec, (its names as (name, position) pairs, the position they
        bind from) (list[tuple])
    """
    specs = []
    for match in _GO_SPEC_STATEMENT.finditer(code_view):
        keyword = match.group(1)
        if match.group(2) != "(":
            specs.append((_go_names_in(code_view, match.start(2), match.end(2)),
                          _go_statement_end(code_view, match.end(), False)))
            continue
        group_end = _go_group_end(code_view, match.start(2))
        line_start = match.end()
        # names listed on lines ending in a comma, waiting for the line that types them
        continued = []
        # the bracket depth inside the group where the current line starts
        depth = 0
        # True while the statement on the line above is still unfinished
        runs_on = False
        while line_start < group_end:
            newline = code_view.find("\n", line_start)
            line_end = newline if newline != -1 else len(code_view)
            # a spec may open here: the line is the group's own, and either the statement
            # above it has ended or a name list above it still waits for its type
            if depth == 0 and (continued or not runs_on):
                listed = _GO_VAR_SPEC_CONTINUED.match(code_view, line_start, line_end)
                spec = _GO_VAR_SPEC_NAMES.match(code_view, line_start, line_end)
                # a line of names alone is a spec in a `const` group only
                repeat = (_GO_CONST_REPEAT.match(code_view, line_start, line_end)
                          if keyword == "const" else None)
                if listed is not None:
                    continued += _go_names_in(code_view, listed.start(1), listed.end(1))
                elif spec is not None:
                    names = continued + _go_names_in(code_view, spec.start(1), spec.end(1))
                    specs.append((names, _go_statement_end(code_view, spec.end(1), False)))
                    continued = []
                elif repeat is not None:
                    names = continued + _go_names_in(code_view, repeat.start(1), repeat.end(1))
                    specs.append((names, line_end))
                    continued = []
                elif code_view[line_start:line_end].strip():
                    continued = []      # a line of other text ends the list; a blank one does not
            # this line's own text, the group's closing paren left out
            line = code_view[line_start:min(line_end, group_end - 1)]
            depth += sum(line.count(bracket) for bracket in "([{")
            depth -= sum(line.count(bracket) for bracket in ")]}")
            runs_on = _go_statement_runs_on(line)
            line_start = line_end + 1
    return specs


def go_local_scope(code_view: str):
    """Return a test of whether a name is bound by its own function at a position.
    Logic: cuts the file into top-level declarations at each line that starts at
    bracket depth 0; records, per declaration, where each of its names is first
    bound -- a `func` head's names from the end of the head when a body follows
    it, a `:=` name from the end of its statement or the brace of its range or
    type-switch body, a `var`, `const` or local `type` name from the end of its
    spec; a name is bound at a position in the same declaration at or after
    that point.

    @param code_view: the code view of one Go file (str)
    @return: is_bound(name, position) -> bool (callable)
    """
    # every position where a new top-level declaration may begin
    declaration_starts = [0]
    depth = 0
    for index, char in enumerate(code_view):
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
        elif char == "\n" and depth == 0:
            declaration_starts.append(index + 1)
    first_bound = {}

    def bind(names, from_position):
        """Record each name as bound from a position, in that position's declaration.

        @param names: the names bound there (list[str])
        @param from_position: where the binding takes effect (int)
        """
        # the declaration whose start is the last one at or before the position
        declaration = bisect.bisect_right(declaration_starts, from_position) - 1
        for name in names:
            key = (declaration, name)
            first_bound[key] = min(first_bound.get(key, from_position), from_position)

    for match in _GO_FUNC_KEYWORD.finditer(code_view):
        if _go_func_is_a_type(code_view, match.start()):
            continue                # a type's parameter names declare nothing
        names, head_end = _go_func_head(code_view, match.end())
        # a function TYPE's parameters name nothing: only a head with a body binds
        if names and _go_body_follows(code_view, head_end):
            bind(names, head_end)
    for match in _GO_SHORT_DECLARATION.finditer(code_view):
        names, list_start = _go_short_declaration_names(code_view, match.start())
        # a `case` clause's declaration: the keyword stands right before its names
        in_case = _go_word_before(code_view, list_start) == "case"
        bind(names, _go_statement_end(code_view, match.end(), in_case))
    for named, bound_from in _go_declared_specs(code_view):
        bind([name for name, _position in named], bound_from)

    def is_bound(name, position):
        """Return whether a name is its own declaration's at a position.

        @param name: a call's name or qualifier (str)
        @param position: where that name is written (int)
        @return: True when the declaration holding the position binds the name at or
            before it (bool)
        """
        # the declaration whose start is the last one at or before the position
        declaration = bisect.bisect_right(declaration_starts, position) - 1
        bound_from = first_bound.get((declaration, name))
        return bound_from is not None and bound_from <= position

    return is_bound


def build_go_definer_map(files: list, package_of: dict) -> dict:
    """The Go call pool: every traceable top-level function, keyed by the
    package that declares it.

    Logic: a package is what Go says it is -- the files of one directory that
    share one package clause, so a directory holding `package x` and its
    external test package `package x_test` holds two. Two files of ONE package
    declaring a name -- the platform-gated build variant a text scanner always
    sees both halves of -- is a collision to drop, never a definer to guess.
    Left out: methods (a receiver's type is never written at the call site),
    names under MIN_CALL_NAME_LEN (the floor the coverage block states for
    every lane), and `init` (no code may refer to a package initialiser).
    The pool needs no module path: a package is a directory and a clause.

    @param files: the symbols artifact's file rows (list[dict])
    @param package_of: each Go file's package clause, by uid (dict[str, str])
    @return: {(directory, package): {name: {uid, ...}}} (dict)
    """
    pool = defaultdict(lambda: defaultdict(set))
    for f in files:
        if f.get("lang") != "go":
            continue
        uid = f["uid"]
        package_key = (posixpath.dirname(uid), package_of.get(uid, ""))
        for s in f.get("symbols") or []:
            if s.get("kind") not in _call_target_kinds("go"):
                continue
            if len(s["name"]) < MIN_CALL_NAME_LEN:
                continue
            if s["name"] == "init":
                continue            # a package initialiser: no code may refer to it
            pool[package_key][s["name"]].add(uid)
    return pool


# a major-version element ending an import path, `/v2` and up: Go's convention
# keeps the package's name in the element before it
_GO_MAJOR_VERSION_ELEMENT = re.compile(r"/v(?:[2-9]|[1-9]\d+)$")
# a gopkg.in path's version suffix on its last element, as in `yaml.v3`
_GO_GOPKG_VERSION = re.compile(r"\.v\d+$")


def _go_module_directory(target: str, go_module_path: str):
    """Return the directory an import path names inside the declared module.

    @param target: the import's package path (str)
    @param go_module_path: go.mod's module path, "" when none is declared (str)
    @return: the repository-relative directory, "" for the module root, or None
        when the path lies outside the module or no module is declared (str | None)
    """
    if go_module_path and (target == go_module_path
                           or target.startswith(go_module_path + "/")):
        return target[len(go_module_path):].lstrip("/")
    return None


def _go_path_names(target: str, directory) -> list:
    """Return the names an import's path suggests when no package clause states one.
    Logic: the path's last element past a `/vN` major-version suffix and past a
    gopkg.in `.vN` suffix -- the convention that names nearly every package. A
    path outside the module that ended in a version element also suggests that
    element, since some such packages are named for it.

    @param target: the import's package path (str)
    @param directory: the directory it names inside the module, or None (str | None)
    @return: the suggested names, the conventional one first (list[str])
    """
    stripped = _GO_MAJOR_VERSION_ELEMENT.sub("", target)
    last = stripped.rsplit("/", 1)[-1]
    if target.startswith("gopkg.in/"):
        last = _GO_GOPKG_VERSION.sub("", last)
    names = [last]
    if directory is None and stripped != target:
        names.append(target.rsplit("/", 1)[-1])     # the version element itself
    return names


def go_call_qualifier_bindings(specs: list, go_module_path: str,
                               importable: dict) -> dict:
    """Return the name each import binds in one Go file, and the directory it licenses.
    Logic: an explicit alias binds first, then the package clause an in-module
    directory states when it states exactly one; a name the path only suggests
    binds last and never takes a name another import holds. A dot-import and a
    blank import bind no qualifier. The licensed and the unlicensed come back
    together, because presence here separates an external call from a receiver call.

    @param specs: the file's imports, as go_import_specs returns them (list[tuple])
    @param go_module_path: go.mod's module path, "" when none is declared (str)
    @param importable: per directory, the package clauses an import can name (dict)
    @return: {name: directory under the module, or None for a package outside
        it}; a qualifier absent from the mapping is no import at all (dict)
    """
    bindings = {}
    # the imports whose name the path only suggests, bound after every stated name
    suggested = []
    for _line_no, alias, target in specs:
        if alias in (".", "_"):
            continue
        directory = _go_module_directory(target, go_module_path)
        clauses = importable.get(directory, ()) if directory is not None else ()
        if alias:
            bindings[alias] = directory
        elif len(clauses) == 1:
            bindings[next(iter(clauses))] = directory
        else:
            suggested.append((_go_path_names(target, directory), directory))
    for names, directory in suggested:
        for name in names:
            # None: a package the module does not license
            bindings.setdefault(name, directory)
    return bindings


def ambiguous_sample(names, cap: int = AMBIGUOUS_SAMPLE_CAP) -> list:
    """Sorted, then capped -- so the sample is always the SAME capped
    slice regardless of set-iteration order (a set has none)."""
    return sorted(names)[:cap]


# ===========================================================================
# Java exact-evidence call tiers: a per-caller namespace built from the
# caller's own import statements and same-package siblings, consumed by
# three tiers that run BEFORE the unique-name tier inside
# build_call_graph's jsp/java loop. The ladder law: the first tier that
# RECORDS wins a site; a tier that refuses falls through to the later
# tiers, every refusal is counted, and no tier ever records a self-edge.
# The unique-name tier skips exactly the sites an earlier tier recorded
# and reads every other site.
# ===========================================================================

# A constructor site: `new`, an optional qualified prefix, the type name,
# an optional type-argument list, then the argument-list opener. The
# type-argument span (diamond `<>` included) is what _CALL_SITE cannot
# see at all -- `new Widget<>(2)` produces no _CALL_SITE match, so this
# scan is the only reader of that shape. Type arguments never legally
# contain parentheses, braces or semicolons, so the lazy span stops at
# the first `>` the opener actually follows.
_JAVA_CTOR_SITE = re.compile(
    r'\bnew\s+(?P<prefix>(?:[A-Za-z_$][\w$]*\s*\.\s*)+)?'
    r'(?P<name>[A-Za-z_$][\w$]*)\s*(?:<[^;{}()]*?>)?\s*\(')

# The FULL receiver chain directly before a call site -- every dotted
# segment, not just the last. A multi-segment chain is refused rather
# than tail-matched, so `Outer.Bar.thing(` can never bind through a
# top-level file that merely shares the last segment's name.
_JAVA_RECEIVER_CHAIN = re.compile(
    r'((?:[A-Za-z_$][\w$]*\s*\.\s*)*[A-Za-z_$][\w$]*)\s*\.\s*$')

# Keywords that legally introduce an expression directly before a bare
# call name -- a window tail ending in one of these is a real call
# position, never a declaration header.
_JAVA_EXPR_KEYWORDS = frozenset((
    "return", "throw", "else", "case", "yield", "assert", "do", "new"))

# The symbol kinds a constructor-site join accepts as "this file declares
# the type" -- the target file's own symbols, read per target, never the
# global definer map. The vocabulary is codelib's own _TYPE_SYMBOL_KINDS,
# the engine-side canonical set (its product-side mirror is diffed by
# tests/test_langs_mirror_diff.py) -- reused here, never a further
# independently-declared copy, and tuple-ized so the self clause can
# concatenate it with the member kinds.
_JAVA_TYPE_SYMBOL_KINDS = tuple(sorted(codelib._TYPE_SYMBOL_KINDS))

# Same cap-states-its-remainder idiom as PARSE_ERROR_SAMPLE_CAP above and
# symbols.py's span-walk fallback samples: the counter dict carries true
# totals, only the attributed-file sample list is capped, and the
# _omitted key names exactly what the cap cut.
JAVA_CALL_COUNTER_SAMPLE_CAP = 5


def _java_file_type_names(blanked: str) -> tuple:
    """(file_scope_names, top_level_names) for one blanked java view.
    In the namespace, file_scope_names only ever SUPPRESSES: a name the
    file itself claims never binds outward. Suppression is subtractive
    -- widening it can delete a wrong edge, never create one -- so
    file_scope_names holds EVERY declared type name at any depth: every
    named span the walk maps (a method-local class, a member type of an
    anonymous or enum-constant body included) unioned with every
    _JAVA_CLASS_DECL header (a member type whose enclosing header the
    walk could not name still suppresses). top_level_names keeps the
    depth-0 gate: only a top-level type may bind outward as a sibling.
    When the span walk cannot map the file (unbalanced braces), every
    declared type name lands in file_scope_names and top_level_names
    stays empty, since a sibling name admitted without a span map could
    bind a local type outward.
    The walker counts its own fallbacks for the symbols artifact; this
    read is not that artifact's, so the counter is restored around a
    failed walk."""
    before = dict(sym.JAVA_SPAN_WALK_FALLBACKS)
    walk = sym._java_type_body_spans(blanked)
    if walk is None:
        sym.JAVA_SPAN_WALK_FALLBACKS.clear()
        sym.JAVA_SPAN_WALK_FALLBACKS.update(before)
        names = {m.group("name")
                 for m in sym._JAVA_CLASS_DECL.finditer(blanked)}
        return names, set()
    spans, breakpoints = walk
    file_scope = {span["name"] for span in spans}
    file_scope.update(m.group("name")
                      for m in sym._JAVA_CLASS_DECL.finditer(blanked))
    top_level = set()
    for span in spans:
        brace = span["body_start"] - 1
        if sym._depth_at(breakpoints, brace) == 0:
            top_level.add(span["name"])
    return file_scope, top_level


def _java_caller_namespace(caller_uid: str, blanked: str, own_root,
                           java_roots: tuple, known_uids: set) -> tuple:
    """(import_map, static_map) for one java caller. Import statements
    are re-read from the SAME blanked view the include lane's java arm
    reads (identical bytes, the same before-first-type-header region
    bound) and resolved by the SAME ladder (_resolve_java_import over
    the caller's own root) -- never a second resolver. A held,
    underivable or plain-unresolved import contributes no entry, exactly
    as it draws no include edge. Both maps key the dotted spec's LAST
    segment (a nested-type import `a.b.Outer.Inner` keys `Inner`; a
    single-static import keys the member name); a wildcard of either
    kind enters no map at all. Two entries colliding on one simple name
    with different targets DROP the name: the mapped value None is that
    tombstone, and a tombstoned name never binds and never falls through
    to a weaker map -- ambiguity is dropped, never resolved by
    preference."""
    import_map: dict = {}
    static_map: dict = {}
    first_type_decl = sym._JAVA_CLASS_DECL.search(blanked)
    region_end = (first_type_decl.start() if first_type_decl
                  else len(blanked))
    for m in _JAVA_IMPORT.finditer(blanked, 0, region_end):
        if m.group("wildcard") is not None:
            continue
        if own_root is None:
            continue
        path = re.sub(r"\s+", "", m.group("path"))
        resolved_uid, ok = _resolve_java_import(
            path, own_root, known_uids, java_roots)
        if not ok:
            continue
        simple = path.rsplit(".", 1)[-1]
        target_map = (static_map if m.group("static") is not None
                      else import_map)
        if simple in target_map:
            if target_map[simple] != resolved_uid:
                target_map[simple] = None
        else:
            target_map[simple] = resolved_uid
    return import_map, static_map


def _java_resolve_type(name: str, same_file_names: set, import_map: dict,
                       package_map: dict):
    """The bound target uid for a type name in one caller's namespace,
    or None. Same-file declared types take precedence over everything
    and only ever suppress; a single-type import outranks a same-package
    sibling; a tombstoned (dropped) name in either map binds nothing and
    consults no weaker map."""
    if name in same_file_names:
        return None
    if name in import_map:
        return import_map[name]
    return package_map.get(name)


def _java_declares(files_by_uid: dict, uid: str, name: str, kinds) -> bool:
    """True when the file row's own symbols carry `name` with one of the
    given kinds -- the per-target symbol join, never the global definer
    map."""
    f = files_by_uid.get(uid)
    if f is None:
        return False
    for s in f.get("symbols") or []:
        if s.get("name") == name and s.get("kind") in kinds:
            return True
    return False


def _java_bare_window_refusal(window: str):
    """The counter token when `window` (the site's own line up to the
    name) marks an annotation or a declaration header -- positions where
    a bare name is never an invocation -- or None for an expression
    position. Only the exact-evidence tiers consult it, and only for a
    site they would otherwise claim; the name-match tier reads no window
    at all, so what it draws today it draws tomorrow."""
    tail = window.rstrip()
    if tail.endswith("@"):
        return "java_annotation_window_refused"
    if not tail:
        return None
    last = tail.split()[-1]
    if "." in last:
        return None
    if re.fullmatch(r"[A-Za-z_$][\w$]*", last):
        if last in _JAVA_EXPR_KEYWORDS:
            return None
        return "java_declaration_window_refused"
    if (last[-1] == ">" and "<" in last
            and re.match(r"[A-Za-z_$]", last)):
        return "java_declaration_window_refused"
    if last[-1] == "]" and re.match(r"[A-Za-z_$]", last):
        return "java_declaration_window_refused"
    return None


def _java_exact_call_tiers(caller_uid: str, blanked: str,
                           files_by_uid: dict, type_info: dict,
                           pkg_groups: dict, java_roots: tuple,
                           known_uids: set, unique_definer: dict,
                           record, counters: dict,
                           counted_files: set) -> set:
    """Runs the three exact-evidence tiers over one java caller and
    returns the set of site offsets a tier RECORDED -- the name-match
    tier skips exactly those offsets and reads every other site
    unchanged. A tier that refuses counts its reason under the caller's
    uid and leaves the site to the later tiers. No tier records a
    self-edge, and a name the caller's own file declares never binds
    outward from any tier here."""
    same_file_names, package, own_root = type_info[caller_uid]
    import_map, static_map = _java_caller_namespace(
        caller_uid, blanked, own_root, java_roots, known_uids)
    # Same-package siblings: java files sharing this caller's package
    # fact AND its own derived root (a same-package name under a
    # DIFFERENT root stays out -- position never licenses reaching
    # across roots). A rootless caller (default package, or a misfiled
    # file whose directory contradicts its package fact) reads NO
    # sibling map at all -- the same refusal _java_caller_namespace
    # applies to its imports: None carries no position evidence, and
    # None == None must never group strangers. Only a sibling's
    # top-level types enter (a nested type is not reachable by its bare
    # simple name from another file); two siblings claiming one simple
    # name drop it.
    package_map: dict = {}
    if own_root is not None:
        for sib_uid, top_names in pkg_groups.get((package, own_root), ()):
            if sib_uid == caller_uid:
                continue
            for n in top_names:
                if n in package_map:
                    if package_map[n] != sib_uid:
                        package_map[n] = None
                else:
                    package_map[n] = sib_uid

    def count(token):
        counters[token] = counters.get(token, 0) + 1
        counted_files.add(caller_uid)

    claimed = set()
    ctor_positions = set()
    # --- constructor tier: the dedicated site scan -----------------------
    for cm in _JAVA_CTOR_SITE.finditer(blanked):
        name = cm.group("name")
        if len(name) < MIN_CALL_NAME_LEN:
            # The call lane's name-length floor, applied here exactly as
            # _CALL_SITE's own grammar applies it: a type name under four
            # characters is invisible to every tier -- never recorded,
            # never refused, never counted.
            continue
        name_pos = cm.start("name")
        ctor_positions.add(name_pos)
        line_no = blanked.count("\n", 0, name_pos) + 1
        # `expr.new Inner(` names a member type of the receiver's own
        # runtime type; nothing in this scan can see that type, so the
        # shape is refused outright, never routed to the namespace.
        j = cm.start() - 1
        while j >= 0 and blanked[j] in " \t\n":
            j -= 1
        if j >= 0 and blanked[j] == ".":
            count("java_expr_new_refused")
            continue
        prefix = cm.group("prefix")
        if prefix is not None:
            # A qualified creation names its type by position alone:
            # the dotted spec resolves through the import ladder or the
            # site is refused -- the per-caller namespace is never
            # consulted for it, so an import of a same-named type can
            # never redirect a fully-qualified creation.
            if own_root is None:
                count("java_ctor_qualified_unresolved")
                continue
            dotted = re.sub(r"\s+", "", prefix) + name
            resolved_uid, ok = _resolve_java_import(
                dotted, own_root, known_uids, java_roots)
            if not ok:
                count("java_ctor_qualified_unresolved")
                continue
            if resolved_uid == caller_uid:
                continue
            record(caller_uid, resolved_uid, name, line_no)
            # The claim covers the name's WHOLE SPAN, not one offset: a
            # "$" in a type name is outside _CALL_SITE's word class, so
            # that scan re-anchors INSIDE the name, and a point claim
            # would let the name-match tier record the same site again.
            claimed.update(range(name_pos, cm.end("name")))
            continue
        target = _java_resolve_type(name, same_file_names, import_map,
                                    package_map)
        if target is None or target == caller_uid:
            continue
        if _java_declares(files_by_uid, target, name,
                          _JAVA_TYPE_SYMBOL_KINDS):
            record(caller_uid, target, name, line_no)
            claimed.update(range(name_pos, cm.end("name")))
        else:
            # Counted for a resolved target whose symbols do not carry
            # the type. Two causes land here indistinguishably: a stale
            # or misfiled import (the repo's anomaly), AND a target
            # whose header the symbols pass could not read -- an
            # annotation-led header hides the declaration from
            # _JAVA_CLASS_DECL -- so this token also measures the
            # scanner's own header blindness, not only the repo's data.
            # The site falls through either way.
            count("java_ctor_target_missing")

    # --- static-receiver and static-import tiers over the shared site
    # grammar; constructor-scanned offsets are already ruled above ------
    for m in _CALL_SITE.finditer(blanked):
        pos = m.start()
        if pos in ctor_positions:
            continue
        name = m.group(1)
        line_start = blanked.rfind("\n", 0, pos) + 1
        window = blanked[line_start:pos]
        tail = window.rstrip()
        if tail.endswith("."):
            chain_m = _JAVA_RECEIVER_CHAIN.search(window)
            if chain_m is None:
                # A dot with no identifier chain on this line: the
                # receiver sits on an earlier line or is an expression.
                # The site goes to the name-match tier untouched.
                continue
            segments = re.sub(r"\s+", "", chain_m.group(1)).split(".")
            if len(segments) > 1:
                # Refused, never tail-matched. Counted only when the
                # tail WOULD have bound -- the exact wrong-file claim
                # this refusal exists to prevent; a chain whose tail
                # resolves to nothing prevented nothing.
                if _java_resolve_type(segments[-1], same_file_names,
                                      import_map,
                                      package_map) is not None:
                    count("java_static_receiver_multisegment")
                continue
            receiver = segments[0]
            if len(receiver) < MIN_CALL_NAME_LEN:
                # The call lane's name-length floor, applied to the
                # receiver TYPE name exactly as the constructor scan
                # applies it to the type name: a name under four
                # characters is invisible to every tier -- never
                # recorded, never refused, never counted -- and the
                # site falls to the name-match tier unchanged.
                continue
            target = _java_resolve_type(receiver, same_file_names,
                                        import_map, package_map)
            if target is None or target == caller_uid:
                continue
            line_no = blanked.count("\n", 0, pos) + 1
            if _java_declares(files_by_uid, target, name, ("method",)):
                record(caller_uid, target, name, line_no)
                claimed.add(pos)
            else:
                # The receiver file does not declare the method (an
                # inherited static): counted, and the site falls
                # through -- the name-match tier then draws to the true
                # declarer when one exists.
                count("java_static_receiver_undeclared")
            continue
        if not tail:
            # The site's own line is blank up to the name, so any
            # receiver dot sits on an EARLIER line: scan backward across
            # newlines over the blanked text, and when the last
            # non-whitespace character before the site is "." the site
            # HAS a receiver -- it must never reach the static-import
            # tier, whose bare-name binding would read the wrong
            # receiver. It falls to the name-match tier, which is
            # exactly what the formatting-bound blind sentence states.
            k = line_start - 1
            while k >= 0 and blanked[k] in " \t\n":
                k -= 1
            if k >= 0 and blanked[k] == ".":
                continue
        # --- bare site: the static-import tier, primed only when a
        # single-static import binds this exact name ---------------------
        if name not in static_map or static_map[name] is None:
            continue
        target = static_map[name]
        refusal = _java_bare_window_refusal(window)
        if refusal is not None:
            count(refusal)
            continue
        if target == caller_uid:
            continue
        if _java_declares(files_by_uid, caller_uid, name,
                          ("method", "constructor")
                          + _JAVA_TYPE_SYMBOL_KINDS):
            # A name the calling file itself declares binds to the
            # caller before any static import -- the self clause; the
            # name-match tier applies its own self/ambiguity logic to
            # the site unchanged.
            continue
        if _java_declares(files_by_uid, target, name, ("method",)):
            if unique_definer.get(name) != target:
                # The static import binds a site the unique-name tier
                # would not have drawn to this target -- for a name
                # declared in several files, the semantics side with the
                # import, and the divergence is counted, never silent.
                # (A target declaring the member is always itself in the
                # definer map, so a repo-unique definer can only ever BE
                # the target -- the counted population is exactly the
                # ambiguous names the unique tier refuses outright.)
                count("java_static_import_overrides")
            line_no = blanked.count("\n", 0, pos) + 1
            record(caller_uid, target, name, line_no)
            claimed.add(pos)
        else:
            count("java_static_import_target_missing")
    return claimed


def _py_dir_of_init(uid: str) -> str:
    """The directory a package's own __init__.py sits in ("" for a
    top-level "__init__.py", "pkg" for "pkg/__init__.py") -- `uid` must
    already be known to be an __init__.py (see _py_is_pkg_init)."""
    return "" if uid == "__init__.py" else uid[: -len("/__init__.py")]


def _py_is_pkg_init(uid: str) -> bool:
    """True when `uid` is itself a package's own __init__.py -- the shape
    the attribute lane's package-attribute and submodule checks both
    require before they mean anything (a plain module.py has no
    directory of its own submodules to look in)."""
    return uid == "__init__.py" or uid.endswith("/__init__.py")


def _py_child_path(dir_part: str, name: str, suffix: str) -> str:
    """`dir_part/name<suffix>`, or `name<suffix>` at the manifest root --
    the same join _resolve_python_target's own candidates use, spelled
    out here since the attribute lane checks existence directly against
    known_uids rather than through a second resolver call."""
    return f"{dir_part}/{name}{suffix}" if dir_part else f"{name}{suffix}"


def _py_module_path_is_ambiguous(uid: str, known_uids: set) -> bool:
    """Whether the module `uid` stands for exists in the scan both as a
    file and as a package: `x.py` beside `x/__init__.py`. Python loads the
    package, but a scan that picked either would be guessing which file the
    author meant, so a call lane refuses instead."""
    if uid.endswith("/__init__.py"):
        return uid[:-len("/__init__.py")] + ".py" in known_uids
    if uid.endswith(".py"):
        return uid[:-len(".py")] + "/__init__.py" in known_uids
    return False


def _py_package_rebinds(package_facts, name: str, package_uid: str,
                        submodule_uid: str, known_uids: set,
                        import_roots: tuple) -> bool:
    """Whether a package's own __init__ binds `name` to something other
    than its submodule of that name.

    Steps: a package that binds the name nowhere leaves the submodule
    standing; a package whose SINGLE module-scope binding is an import
    resolving to that very submodule is naming the module itself, not
    shadowing it; any other module-scope binding is an attribute Python
    would return before the submodule, so the call cannot be sent to the
    file.

    A name the package binds more than once refuses here for the same
    reason it refuses in a calling scope: two bindings of one name in one
    scope leave no single binding to follow. That covers the file that
    imports its own submodule and THEN reassigns the name -- at runtime the
    attribute is whatever the last binding made it, which is not the
    submodule -- and it costs the edge in the narrower shape where the
    second binding is an ImportError fallback that never runs. The refusal
    is counted, never silent.

    Returns the reason it refused, or None to let the submodule stand, so
    the caller can count "we could not read the package" apart from "the
    package binds this name itself". A package this pass could not parse
    binds NOTHING AS FAR AS THIS PASS KNOWS, which is not the same fact as
    a package that genuinely binds nothing: reading the empty facts of an
    unparseable file as permission would draw an edge licensed by the very
    absence the artifact declares. Every Python gate that reads a target's
    facts refuses a target it has no facts for: this one, and the two
    defines-gates in the call loop, which each separate a file they could
    not read, and a resolved path that is not a Python file at all, from a
    readable file that simply does not define the name.
    """
    if package_facts is None or package_facts.parse_error:
        return "py_attr_package_unreadable"
    binding_count = package_facts.module_scope_bindings.get(name, 0)
    if not binding_count:
        return None
    imports = package_facts.module_scope_imports.get(name) or ()
    if binding_count != 1 or len(imports) != 1:
        # bound more than once, or bound by something that is not an import
        return "py_attr_package_attribute_shadows_module"
    detail = imports[0]
    bound_uid, ok = _resolve_python_import(
        detail["dots"], detail["remainder"], package_uid, known_uids,
        import_roots=import_roots)
    # `from . import mod` resolves to the package itself; the name is then
    # the submodule, which the caller may follow
    if ok and bound_uid in (package_uid, submodule_uid):
        return None
    return "py_attr_package_attribute_shadows_module"


def _py_deeper_segment_reason(detail: dict, segments: list, caller_uid: str,
                              known_uids: set, import_roots: tuple) -> str:
    """Why a `from pkg import mod` receiver that walks deeper than the bound
    name is refused: the submodule was never imported, or the receiver is
    not a module at all.

    Steps: resolve the bound name to its own file, and if that file is a
    package holding a child of the next segment's name, the true reason is
    that this caller never imported that child -- the same reason the other
    arm publishes for the same shape. Anything else is a plain non-module
    receiver.
    """
    x_uid, ok = _resolve_python_import(
        detail["dots"], detail["remainder"], caller_uid, known_uids,
        import_roots=import_roots)
    # One question, asked once, so this helper adds ONE arm to each of the
    # two tokens rather than one per intermediate failure: does the bound
    # name resolve to a package that holds a child of the next segment's
    # name? Everything else -- an unresolvable import, a plain module, a
    # package with no such child -- is a receiver that is not a module, and
    # says so through a single return.
    names_a_held_submodule = False
    if ok and _py_is_pkg_init(x_uid):
        child = _py_child_path(_py_dir_of_init(x_uid),
                               detail["original_name"], "/__init__.py")
        if child in known_uids:
            child_dir = _py_dir_of_init(child)
            names_a_held_submodule = (
                _py_child_path(child_dir, segments[0], ".py") in known_uids
                or _py_child_path(child_dir, segments[0],
                                  "/__init__.py") in known_uids)
    if names_a_held_submodule:
        return "py_attr_submodule_not_imported"
    return "py_attr_receiver_not_module"


def _py_parent_package_rebinds(module_uid: str, known_uids: set,
                               import_roots: tuple, py_facts: dict):
    """Whether ANY package on the path to `module_uid` rebinds the next name
    on that path, which would make the attribute chain reach something other
    than this file at runtime.

    EVERY HOP IS ASKED, not only the last. `import pkg.sub.mod` reaches the
    file through two attribute lookups -- pkg.sub, then .mod -- and either
    package can bind that name to something of its own. A guard that checks
    only the final hop walks straight past the first, for example
    pkg/__init__ doing `from . import
    sub` and then `sub = _Wrapper(sub)`.

    Steps: walk the path from the outermost package inward; at each hop
    whose parent is a package __init__ this scan holds, ask the same
    question the `from` spelling asks, and return the first refusal. A
    module with no package above it has no attribute to be shadowed.
    """
    if not module_uid.endswith(".py"):
        return None
    # The dotted path as attribute lookups: for pkg/sub/mod.py that is
    # ["pkg", "sub", "mod"], and for pkg/sub/__init__.py it is
    # ["pkg", "sub"] -- a package is reached by its own name, never by the
    # word __init__.
    parts = module_uid[:-len(".py")].split("/")
    if parts[-1] == "__init__":
        parts = parts[:-1]
    for index in range(len(parts) - 1):
        parent_init = "/".join(parts[:index + 1]) + "/__init__.py"
        if parent_init not in known_uids:
            continue                     # not a package this scan holds
        name = parts[index + 1]
        child_file = "/".join(parts[:index + 2]) + ".py"
        child_pkg = "/".join(parts[:index + 2]) + "/__init__.py"
        child_uid = (child_file if child_file in known_uids
                     else (child_pkg if child_pkg in known_uids else None))
        if child_uid is None:
            continue
        refusal = _py_package_rebinds(py_facts.get(parent_init), name,
                                      parent_init, child_uid, known_uids,
                                      import_roots)
        if refusal is not None:
            return refusal
    return None


def _py_attribute_target(detail: dict, segments: list, caller_uid: str,
                         known_uids: set, import_roots: tuple,
                         module_imports: set, py_facts: dict):
    """Resolves an attribute call's root to a target file, given the
    root's own "import"/"type_checking_only" resolution `detail` ({"kind":
    "from"|"module", "dots", "remainder", "original_name"}) and the
    `segments` between the root and the final attribute. Returns
    (target_uid, None) on a resolved target, or (None, drop_reason) naming
    the py_drops token the caller should count.

    kind == "from" (root bound by `from pkg import mod [as m]`): only a receiver with no further segments is handled --
    pkg's own file is resolved once (the SAME _resolve_python_import the
    bare lane's from-import path uses); if pkg's own file is a package
    __init__.py that itself binds `mod` at module scope (by ANY form --
    Python prefers an already-bound attribute over importing a
    submodule), that binding wins and the call is refused, never sent to
    the submodule file; otherwise, if pkg/mod.py and pkg/mod/__init__.py
    BOTH exist the choice is undecidable and refused; if exactly one
    exists it is the target; if neither exists (and pkg has no attribute
    named mod either) the receiver names nothing this pass can resolve.

    kind == "module" (root bound by a plain `import a.b [as m]`): the
    receiver is the imported dotted path (aliased) or
    the root itself (unaliased) plus `segments`; the LONGEST prefix of
    that receiver present in `module_imports` is resolved (the one
    resolver, reused verbatim); a fully-covered receiver is the target
    outright, a leftover whose next segment names a real submodule file
    this caller never imported is refused as that specific shape, and any
    other leftover (an attribute of a class/function, not a submodule) is
    refused as a plain non-module receiver."""
    if detail["kind"] == "from":
        if segments:
            # `from pkg import mod` then mod.sub.thing(): the receiver walks
            # PAST the bound name. If that next segment names a module this
            # scan holds, the refusal's reason is that nothing imported it,
            # exactly as the module arm says for the same shape -- calling a
            # file the scan holds "not a module" would be false about it.
            return None, _py_deeper_segment_reason(
                detail, segments, caller_uid, known_uids, import_roots)
        x_uid, ok = _resolve_python_import(
            detail["dots"], detail["remainder"], caller_uid, known_uids,
            import_roots=import_roots)
        if not ok:
            return None, "py_attr_import_unresolved"
        mod_name = detail["original_name"]
        if _py_is_pkg_init(x_uid):
            x_dir = _py_dir_of_init(x_uid)
            cand_file = _py_child_path(x_dir, mod_name, ".py")
            cand_pkg = _py_child_path(x_dir, mod_name, "/__init__.py")
            file_exists = cand_file in known_uids
            pkg_exists = cand_pkg in known_uids
            if file_exists and pkg_exists:
                return None, "py_attr_module_path_ambiguous"
            submodule = cand_file if file_exists else (
                cand_pkg if pkg_exists else None)
            if submodule is None:
                # the package binds a class, a function or a value of that
                # name, and holds no module it could stand for
                return None, "py_attr_receiver_not_module"
            refusal = _py_package_rebinds(py_facts.get(x_uid), mod_name,
                                          x_uid, submodule, known_uids,
                                          import_roots)
            if refusal is not None:
                return None, refusal
            return submodule, None
        return None, "py_attr_receiver_not_module"

    # kind == "module"
    base = detail["remainder"]
    receiver = base + ("." + ".".join(segments) if segments else "")
    parts = receiver.split(".")
    matched_n = None
    for k in range(len(parts), 0, -1):
        if ".".join(parts[:k]) in module_imports:
            matched_n = k
            break
    # No "unmatched" arm: a module-kind binding is only ever created beside
    # its own entry in module_imports -- the full dotted path for an aliased
    # import, every prefix including the root for an unaliased one -- so the
    # root always matches. An arm here could never be reached, and a refusal
    # reason no input can produce is one no test can prove right.
    assert matched_n is not None, (
        "a module-kind receiver whose root is not in module_imports: the "
        "binding and the import record are out of step")
    matched_path = ".".join(parts[:matched_n])
    m_uid, ok = _resolve_python_import(
        "", matched_path, caller_uid, known_uids, import_roots=import_roots)
    if not ok:
        return None, "py_attr_import_unresolved"
    if _py_module_path_is_ambiguous(m_uid, known_uids):
        return None, "py_attr_module_path_ambiguous"
    leftover = parts[matched_n:]
    if not leftover:
        # The receiver is the imported module itself. It may still be a
        # SUBMODULE whose parent package rebinds that name -- pkg/__init__
        # runs first, and once it has bound pkg.mod to something of its own,
        # `import pkg.mod` finds the module already in sys.modules and never
        # re-attaches it to the parent, so pkg.mod is the parent's object at
        # runtime, not this file. The same question the `from` arm asks, on
        # the other arm that returns a followable target.
        refusal = _py_parent_package_rebinds(
            m_uid, known_uids, import_roots, py_facts)
        if refusal is not None:
            return None, refusal
        return m_uid, None
    if not _py_is_pkg_init(m_uid):
        return None, "py_attr_receiver_not_module"
    m_dir = _py_dir_of_init(m_uid)
    next_seg = leftover[0]
    cand_file = _py_child_path(m_dir, next_seg, ".py")
    cand_pkg = _py_child_path(m_dir, next_seg, "/__init__.py")
    if cand_file in known_uids or cand_pkg in known_uids:
        return None, "py_attr_submodule_not_imported"
    return None, "py_attr_receiver_not_module"


def build_call_graph(repo, files: list, edge_calls_cap: int, cache=None,
                     js_facts: dict | None = None,
                     js_unreadable_uids: list | None = None,
                     py_facts: dict | None = None,
                     import_roots: tuple | None = None,
                     java_roots: tuple | None = None,
                     java_coverage_out: dict | None = None,
                     ambiguous_pools_out: dict | None = None,
                     within_file_out: dict | None = None,
                     call_drops_out: dict | None = None,
                     go_module_path: str = "") -> tuple:
    """Returns (calls, ambiguous_names: set, units_capped: int,
    parse_error_uids: list[str] sorted, js_shadow_refused: int,
    js_unreadable_uids: list[str] sorted). Ambiguity is never resolved by
    preference, but what it COSTS differs by lane. In the lanes that
    resolve a call by its name alone -- JSP/Java, C, C++, Ruby and JS/TS --
    a name defined in two or more files is dropped from the definer map
    entirely and guessed at no call site (the same discipline the identity
    join one level up applies). Python does not resolve by name: it follows
    the calling file's own import to a target file and asks whether that
    file defines the name, so an ambiguous Python name still draws an edge
    when the import names the file that defines it, and the Python pool
    only REPORTS the collision. `ambiguous` is a SHARED set across every
    lane that feeds it (JSP/Java, Python, C, C++, Ruby and JS/TS): the
    JS-specific two-pool split (build_js_definer_maps) and C's
    own pool (build_c_definer_map) exist only to keep a method-kind name
    from ever being a JS resolution TARGET, never to keep JS's ambiguity
    FACTS out of the same shared disclosure the other two lanes already
    report through. `parse_error_uids` is every "py" file
    pycalls.extract_py_file_facts could not parse -- it contributed no
    facts at all, and would otherwise vanish from every coverage/totals
    field; the caller (build_edges_artifact) names and counts it.
    `js_shadow_refused` is the count of candidate JS/TS call sites refused
    because they sit inside a real in-file parameter/destructuring shadow
    of their own bound name. Python counts its own shadow refusals under
    py_call_shadowed and py_attr_call_shadowed, each with its own fixture;
    this field is JS-only because it is a JS-side count, not because the
    Python side is uncounted. What stays disclosed-not-fixed on BOTH sides
    is whether the shadowing binding is genuinely reached at runtime before
    the call site executes, which neither pass can answer. `js_unreadable_uids` is every "js" file this pass
    could not read (an independently confirmed OSError, never a genuinely
    empty file) -- it contributed no facts at all and would otherwise
    vanish silently; counted, mirroring parse_error_uids' own "never a
    file this pass silently contributed nothing from" law.

    `js_facts`/`js_unreadable_uids` are an OPTIONAL pair (a recomputed
    facts pass costs about +25% scan wall time), the same threading
    precedent as tsconfig_cfg -- when the caller (build_edges_artifact)
    already computed them once for the includes lane, they are handed
    straight through here instead of a second _collect_js_facts pass over
    every JS/TS file. A caller passing neither gets them computed here:
    this function computes them itself. `py_facts` is
    the identical precedent on the Python side -- build_edges_artifact also
    needs a py facts pass for request_sites, so it is hoisted and threaded
    through here the same way; omitted, this function computes it itself.
    `import_roots` is the identical precedent again -- derived
    once per scan by build_edges_artifact and threaded through so the
    Python call-site lane's own absolute-import resolution (below) never
    repeats derive_import_roots' own known_uids walk per call site;
    omitted, it is derived here from `known_uids`, unchanged.

    `java_roots` is the same derive-once threading for the java
    exact-evidence tiers' import resolution (_derive_java_roots --
    build_edges_artifact already computes it for the includes lane);
    omitted, it is derived here from `files`, identically.
    `java_coverage_out`, when given, receives two keys mutated in place:
    "counters" (tier refusal/correction token -> count) and "files" (the
    set of caller uids any counter was attributed to) -- the same
    threading idiom extract_includes_for_file's coverage_out uses. The
    java tiers themselves (see _java_exact_call_tiers) run BEFORE the
    unique-name match for each java caller: the first tier that RECORDS
    a site wins it, a tier that refuses falls through with its refusal
    counted, and the unique-name tier reads every unclaimed site with its
    own definer map, ambiguity-drop law and self-skip, the same for a
    java caller as for a JSP one.

    `ambiguous_pools_out`, when given, receives one key per definer POOL
    this function runs ("shared" -- the java/jsp namespace -- plus "py",
    "js", "c", "rb", "cpp", "go", each its own), each mapped to
    {name: n_definer_files} for
    every name with two or more definers in THAT pool alone -- the same
    threading idiom java_coverage_out uses, mutated in place rather than
    returned, so the existing return tuple's positions never move. `rb`'s
    own pool keys occurrences (uid, line), not bare uids (a re-opened
    class's second definition is its own occurrence even inside one
    file), so its count is the number of DISTINCT uids among those
    occurrences, never the occurrence count itself. `go`'s pool is keyed
    by package -- a directory and a package clause -- and a name collides
    only inside one package, so its count is the number of defining files
    across every package where the name collides. The flat union
    `ambiguous` above already reports across every pool combined; this
    is the same facts, kept apart by the pool that found them.

    `within_file_out`, when given, receives two keys mutated in place --
    "calls_within_file" ({uid: {name: n}}, every call site in a file that
    calls one of that SAME file's own module-level definitions, a
    function or a class) and
    "callers_within_file" (Python only: {uid: {name: {enclosing: n}}}) --
    the same threading idiom as ambiguous_pools_out. Every other lane's
    same-file calls are exactly the sites its own resolution loop below
    already skips as "self" (a resolved callee_uid equal to caller_uid);
    Python's never reach that skip at all (a same-file def is never an
    import binding, so the loop drops it two clauses earlier), so its
    two keys are filled straight from py_facts[uid].own_calls instead.

    `call_drops_out`, when given, receives every lane's drop counters,
    each key prefixed with its language tag (py_, js_, go_), mutated in
    place; build_edges_artifact publishes a lane's keys, zeros included,
    whenever the scan holds that lane's files. `go_module_path` is the
    go.mod module path build_edges_artifact read once for the import lane;
    empty means no module is declared, and the Go lane then resolves no
    call."""
    repo = Path(repo)
    # the cache is THE resolver of a `.h` file's language, so a caller
    # that omits it would blank a C++ header with the C config and read a
    # different file than every cached consumer -- a split view with no
    # error anywhere. Normalised here exactly as build_edges_artifact
    # already does, which makes the `cache is not None` fallbacks below
    # unreachable rather than wrong; they stay correct if ever reached.
    cache = cache if cache is not None else sym.FileCache(repo)
    if py_facts is None:
        py_facts = _collect_py_facts(files, repo, cache=cache)
    # Python keeps its own definer pool: a Java/JSP symbol can neither make
    # a Python name ambiguous nor be where a Python call lands, and the
    # reverse; the Python loop below resolves through the import's target
    # file, so this pool only reports ambiguity.
    definer = build_definer_map(files)
    py_definer = build_py_definer_map(py_facts)
    ambiguous = {n for n, uids in definer.items() if len(uids) >= 2}
    # each per-language pool's collisions count only while its language is in
    # the call lane -- the same gate its drawing loop reads
    if "py" in _CALL_LANGS:
        ambiguous |= {n for n, uids in py_definer.items() if len(uids) >= 2}
    unique_definer = {n: next(iter(uids)) for n, uids in definer.items()
                      if len(uids) == 1}
    known_uids = {f["uid"] for f in files}
    py_import_roots = (import_roots if import_roots is not None
                       else derive_import_roots(known_uids))

    per_caller = defaultdict(dict)
    calls_within_file: dict = {}
    callers_within_file: dict = {}

    def _record(caller_uid, callee_uid, name, line_no, row_name=None):
        """Count one call site from caller_uid into callee_uid.

        via_symbols keeps `name` as each lane hands it over: the Python and
        JS lanes pass the callee's own name, the others the name the call
        wrote. sites_by_symbol keys the site by `row_name`, the callee's
        symbol-row spelling, when that differs (a qualified C++ definer),
        else by the same name.
        """
        entry = per_caller[caller_uid].setdefault(
            callee_uid,
            {"n_sites": 0, "first_site": None, "via_symbols": set(),
             "sites_by_symbol": {}})
        entry["n_sites"] += 1
        entry["via_symbols"].add(name)
        key = row_name if row_name is not None else name
        entry["sites_by_symbol"][key] = entry["sites_by_symbol"].get(key, 0) + 1
        entry["first_site"] = (line_no if entry["first_site"] is None
                               else min(entry["first_site"], line_no))

    # Per-scan facts for the java exact-evidence tiers: each java file's
    # own type-name classification (one span walk per file per scan) and
    # the same-package sibling groups, keyed by (package fact, own
    # derived root) -- the lang test comes first by construction (only
    # java files enter), so a default-package java caller never acquires
    # a sibling of another language.
    files_by_uid = {f["uid"]: f for f in files}
    java_type_info: dict = {}
    java_pkg_groups: dict = defaultdict(list)
    java_files = [f for f in files if f.get("lang") == "java"]
    if java_files:
        if java_roots is None:
            java_roots = _derive_java_roots(files)
        for f in java_files:
            uid = f["uid"]
            raw_j = (cache.raw(uid) if cache is not None
                     else _read_raw_fallback(repo, uid))
            if not raw_j:
                continue
            ext_j = Path(uid).suffix.lower()
            blanked_j = (cache.blanked_for_ext(uid, ext_j)
                         if cache is not None
                         else sym.blank_for_ext(ext_j, raw_j,
                                                allow_unknown=True))
            file_scope, top_level = _java_file_type_names(blanked_j)
            package = f.get("package", "")
            own_root = _java_own_root(uid, package)
            java_type_info[uid] = (file_scope, package, own_root)
            # A rootless file joins NO sibling group: its own_root None
            # is an absence of position evidence, never a root value a
            # group key may carry -- every default-package and misfiled
            # file would otherwise become a sibling of every other one.
            if own_root is not None:
                java_pkg_groups[(package, own_root)].append(
                    (uid, top_level))
    java_counters: dict = {}
    java_counted_files: set = set()

    # --- JSP/Java: for a java caller the exact-evidence tiers run first
    # (constructor via the dedicated site scan, static-receiver, and
    # static-import -- _java_exact_call_tiers above); every site no tier
    # RECORDED falls to the unique-name match below, which reads it as it
    # reads any JSP site. A JSP caller runs the unique-name match alone. ---
    for f in files:
        # the caller-side half of the same derived gate the definer map
        # above reads -- one origin, so the pool a name enters and the
        # pool a site is matched against can never drift apart.
        if f.get("lang") not in _SHARED_POOL_LANGS:
            continue
        caller_uid = f["uid"]
        ext = Path(caller_uid).suffix.lower()
        # shares the raw read with symbols.py/the includes-references
        # loop/tables.py via `cache` when threaded through --
        # the full blank below stays a separate, single-use variant (a
        # call site is CODE, so string-literal content must NOT be
        # blanked away here, the opposite need from includes/references).
        if cache is not None:
            raw = cache.raw(caller_uid)
        else:
            raw = _read_raw_fallback(repo, caller_uid)
        if not raw:
            continue
        blanked = sym.blank_for_ext(ext, raw)
        claimed = frozenset()
        if f.get("lang") == "java" and caller_uid in java_type_info:
            claimed = _java_exact_call_tiers(
                caller_uid, blanked, files_by_uid, java_type_info,
                java_pkg_groups, java_roots, known_uids, unique_definer,
                _record, java_counters, java_counted_files)
        for m in _CALL_SITE.finditer(blanked):
            if m.start() in claimed:
                continue                      # recorded by an exact tier
            name = m.group(1)
            callee_uid = unique_definer.get(name)
            if callee_uid is None or callee_uid == caller_uid:
                continue                      # ambiguous, unknown, or self
            line_no = blanked.count("\n", 0, m.start()) + 1
            _record(caller_uid, callee_uid, name, line_no)
    if java_coverage_out is not None:
        java_coverage_out["counters"] = java_counters
        java_coverage_out["files"] = java_counted_files

    # --- Python: SCOPE-AWARE. A bare-name call site edges ONLY when its
    # name resolves, in the scope the call site itself lexically sits in
    # (pycalls._resolve, walking outward and skipping a class scope
    # unless the site sits directly in it), to exactly one binding that is
    # an import -- and that import statically resolves to a REPO file
    # (reusing _resolve_python_import verbatim) whose own module_names
    # contains the imported name. Any closer, non-import binding of the
    # same name (a parameter, an assignment, a loop target, a nested def,
    # ...) SHADOWS the import -- refused, never guessed -- and two or
    # more bindings of the name in the first scope that binds it at all
    # are AMBIGUOUS, refused the same way. A same-file def is a bound
    # name too; a call resolving to one is read from own_calls instead
    # (below), never from this loop.
    # The attribute lane (module.attr()) runs over the SAME per-file
    # pass's attribute_call_sites: the receiver's root gets the identical
    # scope resolution, then _py_attribute_target walks its two
    # binding-kind branches (a plain `import a.b` module receiver, or a
    # `from pkg import mod` module alias) to the same kind of target file,
    # gated by the SAME "must define the name" check as the bare lane, so
    # `m.Widget()` and a bare `Widget()` both land on the class.
    parse_error_uids = []
    # one entry per receiver shape a file writes, so a module path is
    # resolved once however many call sites use it
    attr_target_cache: dict = {}
    # every reason the Python lane drops a call site, counted for coverage;
    # zero-initialized so every token appears in coverage whenever py
    # files exist, whether or not this scan's corpus happens to hit it.
    # ONE TOKEN HERE COUNTS FILES, NOT SITES, and says so in its name:
    # py_files_scope_too_deep. A reader summing these for a site total
    # must leave it out; it is kept here so that every reason the lane
    # loses Python calls is readable in one place.
    # Built from PY_COUNTED_REFUSALS, never listed again here: a second
    # hand-kept list is the thing that drifts from the first.
    py_drops = {token: 0 for token, _phrase in PY_COUNTED_REFUSALS}
    py_drops["py_files_scope_too_deep"] = 0
    for f in files:
        if f.get("lang") != "py" or "py" not in _CALL_LANGS:
            continue
        caller_uid = f["uid"]
        facts = py_facts.get(caller_uid)
        if facts is None:
            continue
        if facts.scope_too_deep:
            py_drops["py_files_scope_too_deep"] += 1
        if facts.parse_error:
            # named and counted (coverage.parse_errors), never a file this
            # pass silently contributed nothing from.
            parse_error_uids.append(caller_uid)
            continue
        # a same-file call the AST pass could not attribute to one
        # definition, because the module scope binds that name more than
        # once: counted here so the completeness this artifact claims for
        # Python's same-file counts stays true.
        py_drops["py_call_same_file_name_rebound"] += facts.own_call_name_rebound
        if facts.own_calls:
            # same-file calls never reach this loop's binding gate below
            # (a same-file def is never an import binding), so they are
            # read straight from the AST pass's own scope-aware facts.
            callers_within_file[caller_uid] = facts.own_calls
            calls_within_file[caller_uid] = {
                name: sum(by_enclosing.values())
                for name, by_enclosing in facts.own_calls.items()}

        # The receiver cache keys every entry by caller_uid, so a hit from
        # another file is impossible by construction -- holding it across
        # the whole corpus only grows it. Cleared per file: nothing is
        # lost, and the peak stops scaling with the number of Python files.
        attr_target_cache.clear()

        # Computed once for BOTH lanes: whether this file carries a star
        # import of a repo file, which is a different fact about an
        # unbound name than "nothing in the repository could have bound
        # it". Both lanes draw the same distinction, so both read this.
        has_star_import = any(
            _resolve_python_import(dots, remainder, caller_uid, known_uids,
                                   import_roots=py_import_roots)[1]
            for dots, remainder in facts.star_imports)

        for site in facts.resolved_call_sites:
            name, line_no = site["name"], site["line"]
            resolution, detail = site["resolution"], site["detail"]
            if resolution == "unbound":
                if has_star_import:
                    # a star import of a repo file could have carried this
                    # name in: a different fact from a name nothing in the
                    # repository could have bound, and the one the
                    # attribute lane has always reported separately
                    py_drops["py_call_under_star_import"] += 1
                else:
                    # no scope binds the name: a builtin, a global this
                    # pass cannot see, or a name-match the lane refuses
                    # to guess
                    py_drops["py_call_unbound"] += 1
                continue
            if resolution == "local":
                continue                      # a local callable, never an import
            if resolution == "shadowed":
                py_drops["py_call_shadowed"] += 1
                continue
            if resolution == "ambiguous":
                py_drops["py_call_binding_ambiguous"] += 1
                continue
            if resolution == "type_checking_only":
                py_drops["py_call_type_checking_only"] += 1
                continue
            # resolution == "import"
            dots, remainder, original_name = (
                detail["dots"], detail["remainder"], detail["original_name"])
            resolved_uid, ok = _resolve_python_import(
                dots, remainder, caller_uid, known_uids,
                import_roots=py_import_roots)
            if not ok:
                py_drops["py_call_import_unresolved"] += 1
                continue
            if resolved_uid == caller_uid:
                py_drops["py_call_self_import"] += 1
                continue
            if _py_module_path_is_ambiguous(resolved_uid, known_uids) or (
                    dots and not remainder
                    and not resolved_uid.endswith("__init__.py")):
                # a name that is both a module and a package, or a dot-only
                # import that did not reach the package's own file
                py_drops["py_call_module_path_ambiguous"] += 1
                continue
            target = py_facts.get(resolved_uid)
            if target is None:
                # The import resolved to a file this scan holds that is not
                # Python. The literal candidate the resolver tries first is
                # the dotted path with no extension, so this needs a scan
                # that ADMITS extensionless files -- which a caller can ask
                # for, since the admitted extension list is a plain config
                # value. Refused with its own name rather than asserted
                # against: a configuration a caller can choose must not end
                # the scan.
                py_drops["py_call_target_not_python"] += 1
                continue
            if target.parse_error:
                # a Python file this pass could not read: its names are
                # empty BY FAILURE, not by content, and the same artifact
                # names it under the parse errors. Saying it "only
                # re-exports" would assert what it holds.
                py_drops["py_call_target_unreadable"] += 1
                continue
            if original_name not in target.module_names:
                if original_name in target.module_def_names:
                    # the file DOES define it, inside a block this lane
                    # does not read as a module-level definition -- said
                    # as that, never as a re-export
                    py_drops["py_call_target_definition_not_top_level"] += 1
                else:
                    # the import names a file that does not itself define
                    # the name (a re-export, or no such name): no row is
                    # guessed
                    py_drops["py_call_not_defined_in_target"] += 1
                continue
            if (target.module_scope_bindings.get(original_name, 0)
                    > target.module_def_binding_counts.get(original_name, 0)):
                # The file defines the name AND binds it by something that
                # is not a definition -- an import, or a value. The object
                # a caller reaches may then come from another file, so no
                # edge is drawn. This is what makes the answer independent
                # of STATEMENT ORDER: a definition written before its
                # optional-import fallback and one written after it
                # describe the same module and refuse alike.
                #
                # A file that defines the name TWICE is deliberately NOT in
                # this population: whichever definition wins, the function
                # that runs is defined in that file, so a file-level edge
                # is true in either order and there is no asymmetry to fix.
                # THE WITHIN-FILE LANE DRAWS THAT LINE DIFFERENTLY, and on
                # purpose: it attributes a call to ONE definition, which two
                # definitions of a name make ambiguous, so it refuses there
                # while this lane tolerates. Two lanes, two granularities,
                # because a file-level answer survives an ambiguity that a
                # per-definition answer cannot.
                py_drops["py_call_target_binding_mixed"] += 1
                continue
            # via_symbols records the CALLEE's own symbol name
            # (original_name -- what the target file actually defines),
            # never the caller's local alias (`name`). A reader
            # on the callee's own unit page needs "via X" to name X the
            # target file genuinely defines, not a name that exists only
            # in the caller's namespace.
            _record(caller_uid, resolved_uid, original_name, line_no)

        for site in facts.attribute_call_sites:
            attr, line_no = site["attr"], site["line"]
            resolution, detail = site["resolution"], site["detail"]
            if resolution == "local":
                continue                      # an object such as self, never a module
            if resolution == "shadowed":
                py_drops["py_attr_call_shadowed"] += 1
                continue
            if resolution == "ambiguous":
                py_drops["py_attr_binding_ambiguous"] += 1
                continue
            if resolution == "unbound":
                if has_star_import:
                    py_drops["py_attr_receiver_under_star_import"] += 1
                else:
                    py_drops["py_attr_receiver_unbound"] += 1
                continue
            if resolution == "type_checking_only":
                py_drops["py_attr_type_checking_only"] += 1
                continue
            # resolution == "import"; one receiver shape resolves once per
            # file, however many call sites write it
            receiver_key = (caller_uid, detail["kind"], detail["dots"],
                            detail["remainder"], detail["original_name"],
                            tuple(site["segments"]))
            if receiver_key in attr_target_cache:
                target_uid, drop_reason = attr_target_cache[receiver_key]
            else:
                target_uid, drop_reason = _py_attribute_target(
                    detail, site["segments"], caller_uid, known_uids,
                    py_import_roots, facts.module_imports, py_facts)
                attr_target_cache[receiver_key] = (target_uid, drop_reason)
            if target_uid is None:
                py_drops[drop_reason] += 1
                continue
            if target_uid == caller_uid:
                # the file reaching itself through its own module name
                py_drops["py_attr_self_import"] += 1
                continue
            target = py_facts.get(target_uid)
            if target is None:
                # same reasoning as the bare lane's gate above
                py_drops["py_attr_target_not_python"] += 1
                continue
            if target.parse_error:
                # the same three-way split the bare lane draws: not Python,
                # unreadable Python, and a readable file that does not bind
                # the name as a function or class
                py_drops["py_attr_target_unreadable"] += 1
                continue
            if attr not in target.module_names:
                if attr in target.module_def_names:
                    # the same distinction the bare lane draws: defined,
                    # but inside a block this lane does not read as a
                    # module-level definition
                    py_drops["py_attr_target_definition_not_top_level"] += 1
                else:
                    py_drops["py_attr_not_defined_in_target"] += 1
                continue
            if (target.module_scope_bindings.get(attr, 0)
                    > target.module_def_binding_counts.get(attr, 0)):
                # the same statement-order-independent law, receiver side,
                # and the same deliberate tolerance of a name two
                # definitions share
                py_drops["py_attr_target_binding_mixed"] += 1
                continue
            _record(caller_uid, target_uid, attr, line_no)

    # --- JS/TS: a binding-then-resolve-then-unique-definer-agrees-then-
    # self-skip law (Python's own lane resolves through the target file's
    # definitions instead, and reads scopes this lane does not), PLUS a
    # module-resolution step Python doesn't need (relative-path extension/
    # index completion, or a tsconfig.json path alias -- resolve_js_specifier)
    # and a fifth clause Python's law doesn't have: the shadow-scope
    # refusal (a call site whose own line sits inside a real parameter/
    # destructuring shadow of that name is refused, not guessed -- measured
    # via js_shadow_refused, returned below). A default import's ORIGINAL
    # name is not knowable from the caller alone -- it is the resolved
    # TARGET file's own default-export identifier, read lazily and cached
    # per target (a file may be the default-import target of many
    # callers). jscalls.extract_js_file_facts only ever records a bare-
    # name call site on fully blanked text and only ever records a
    # binding for the three forms that can bind a directly-callable name
    # (default/named/require_destructure) -- attribute/method calls, JSX
    # tags, namespace/type-only/dynamic/side-effect imports, and a bare or
    # property-access require(...) are structurally absent already, not
    # filtered out here by convention (the same relationship pycalls.py
    # has to this loop's Python half).
    if js_facts is None:
        js_facts, js_unreadable_uids = _collect_js_facts(files, repo, cache=cache)
    # else: both already given by the caller -- the hoisted facts pass,
    # one facts pass per file per scan, shared with the includes lane.
    js_definer_ambiguity, js_definer_target = build_js_definer_maps(files)
    js_drops = {"js_call_target_does_not_define": 0,
                "js_call_definer_ambiguous": 0,
                "js_call_target_kind_not_a_target": 0}
    js_ambiguous = {n for n, uids in js_definer_ambiguity.items() if len(uids) >= 2}
    if "js" in _CALL_LANGS:
        ambiguous |= js_ambiguous
    js_unique_definer = {
        n: next(iter(uids)) for n, uids in js_definer_target.items()
        if len(uids) == 1 and len(js_definer_ambiguity.get(n, uids)) == 1}
    tsconfig_cfg = jscalls.load_tsconfig_paths(repo)
    default_export_cache: dict = {}   # resolved target uid -> (name, how)
    js_shadow_refused = 0

    def _default_export_name(target_uid):
        if target_uid not in default_export_cache:
            target_raw = (cache.raw(target_uid) if cache is not None
                         else _read_raw_fallback(repo, target_uid))
            # the default-export resolver reads BLANKED text, using the
            # TARGET file's own extension (which may differ from the
            # caller's) -- never raw text, so a comment or string
            # containing "export default X;" can never bind.
            target_ext = Path(target_uid).suffix.lower()
            target_blanked = sym.blank_for_ext(target_ext, target_raw)
            default_export_cache[target_uid] = \
                jscalls.resolve_default_export_name(target_blanked)
        return default_export_cache[target_uid]

    for f in files:
        if f.get("lang") != "js" or "js" not in _CALL_LANGS:
            continue
        caller_uid = f["uid"]
        facts = js_facts.get(caller_uid)
        if facts is None:
            continue
        for name, line_no in facts.call_sites:
            binding = facts.import_bindings.get(name)
            if binding is None:
                continue                      # name-match-without-binding: banned
            resolved_uid, _method, _used_alias = resolve_js_specifier(
                binding["spec"], caller_uid, tsconfig_cfg, known_uids)
            if resolved_uid is None or resolved_uid == caller_uid:
                continue                      # external/unresolved specifier, or self-import
            if binding["form"] == "default":
                orig_name, _how = _default_export_name(resolved_uid)
                if orig_name is None:
                    continue                  # anonymous/unreadable default export -- refused
            else:
                orig_name = binding["orig_name"]
            callee_uid = js_unique_definer.get(orig_name)
            if callee_uid is None or callee_uid != resolved_uid:
                # the import's file either does not define the name (a
                # re-export, which is not followed) or shares it with others
                definers = js_definer_ambiguity.get(orig_name, ())
                if len(definers) >= 2:
                    js_drops["js_call_definer_ambiguous"] += 1
                elif resolved_uid in definers:
                    # the file defines the name, but as a kind no call
                    # resolves to (a class method, a getter, a setter)
                    js_drops["js_call_target_kind_not_a_target"] += 1
                else:
                    js_drops["js_call_target_does_not_define"] += 1
                continue
            regions = facts.shadow_regions.get(name, [])
            if any(start <= line_no <= end for start, end in regions):
                # a real in-scope parameter/destructuring shadow of this
                # name covers this exact call site -- refused, not
                # guessed; measured, not merely disclosed.
                js_shadow_refused += 1
                continue
            # via_symbols records the CALLEE's own symbol name (orig_name),
            # never the caller's local alias -- same precedent as Python.
            _record(caller_uid, callee_uid, orig_name, line_no)

    # --- C: its OWN definer pool, never the shared
    # one, so a C definition can neither bind a JSP/Java/Python site nor
    # make one of their names ambiguous. Same three laws the shared pool
    # runs on -- a name defined in two C files is dropped rather than
    # guessed at, an unknown name draws nothing, and a site resolving
    # back to its own file is skipped -- over sites read at brace depth
    # >= 1 only (c_call_sites above). ---
    c_definer = build_c_definer_map(files)
    # the ambiguity FACTS join the same shared disclosure set every other
    # lane reports through (the js precedent just above); only the
    # RESOLUTION pool stays separate.
    if "c" in _CALL_LANGS:
        ambiguous |= {n for n, uids in c_definer.items() if len(uids) >= 2}
    c_unique_definer = {n: next(iter(uids)) for n, uids in c_definer.items()
                        if len(uids) == 1}
    for f in files:
        if f.get("lang") != "c" or "c" not in _CALL_LANGS:
            continue
        caller_uid = f["uid"]
        raw = (cache.raw(caller_uid) if cache is not None
               else _read_raw_fallback(repo, caller_uid))
        if not raw:
            continue
        ext = Path(caller_uid).suffix.lower()
        blanked = (cache.blanked_for_ext(caller_uid, ext) if cache is not None
                   else sym.blank_for_ext(ext, raw))
        for name, line_no in c_call_sites(blanked, raw):
            callee_uid = c_unique_definer.get(name)
            if callee_uid is None or callee_uid == caller_uid:
                continue                      # ambiguous, unknown, or self
            _record(caller_uid, callee_uid, name, line_no)

    # --- Ruby: its OWN definer pool, never the shared
    # one, so a Ruby definition can neither bind a JSP/Java/Python/JS/C
    # site nor make one of their names ambiguous. The same three laws
    # every other lane runs on: a name defined in more than one place is
    # dropped rather than guessed at, an unknown name draws nothing, and
    # a site resolving back to its own file is skipped -- over sites
    # read by rb_call_sites above (the NAME( / .NAME shapes). ---
    rb_definer = build_rb_definer_map(files)
    # the ambiguity FACTS join the same shared disclosure set every
    # other lane reports through (the C precedent just above); only the
    # RESOLUTION pool stays separate. "more than one PLACE", not "more
    # than one FILE": build_rb_definer_map's own (uid, line) keying
    # already gives a re-opened class's second definition its own
    # occurrence, so this one length check catches both shapes.
    if "rb" in _CALL_LANGS:
        ambiguous |= {n for n, occ in rb_definer.items() if len(occ) >= 2}
    rb_unique_definer = {n: next(iter(occ))[0]
                         for n, occ in rb_definer.items() if len(occ) == 1}
    for f in files:
        if f.get("lang") != "rb" or "rb" not in _CALL_LANGS:
            continue
        caller_uid = f["uid"]
        raw = (cache.raw(caller_uid) if cache is not None
               else _read_raw_fallback(repo, caller_uid))
        if not raw:
            continue
        ext = Path(caller_uid).suffix.lower()
        blanked = (cache.blanked_for_ext(caller_uid, ext) if cache is not None
                   else sym.blank_for_ext(ext, raw))
        for name, line_no in rb_call_sites(blanked):
            callee_uid = rb_unique_definer.get(name)
            if callee_uid is None or callee_uid == caller_uid:
                continue                      # ambiguous, unknown, or self
            _record(caller_uid, callee_uid, name, line_no)

    # --- Go: two licensed shapes, and every held one counted by its cause.
    # A QUALIFIED call is licensed by the caller's OWN import block: the block
    # already binds an alias to a directory, and the call inherits that
    # binding, so the same go.mod module directive that licenses the import
    # lane licenses this too. A BARE call is licensed by the caller's own
    # PACKAGE DIRECTORY and, for an exported name, by every in-module package
    # the file dot-imports -- the whole of what Go itself allows a bare name to
    # reach inside the module; a same-named function in any other directory is
    # not merely unlikely, it would not compile, so drawing to it would be an
    # edge against the language rather than beyond the evidence. A name is
    # matched only inside the package its position licenses, and a name the
    # caller's own function binds is never matched at all. The HELD classes are
    # counted apart: a qualifier bound to an unlicensed package is external; a
    # qualifier bound to no import, or to a local of the caller's function, is
    # a receiver whose type this scan will not infer; a bare call to a name the
    # caller's function binds is shadowed.
    #
    # THE POOL IS KEYED BY PACKAGE -- a directory and a package clause, since
    # a directory may also hold an external test package -- so both arms
    # index one structure: the bare arm at its own file's package, the
    # qualified arm at the importable package of the directory its alias
    # licenses. Ambiguity is the same law every other
    # lane runs on -- two files of one package declaring a name bind at
    # neither site -- and its FACTS join the same shared disclosure set,
    # while only the resolution pool stays Go's own. ---
    # each Go file's package clause, and per directory the packages an import
    # can name: every clause there except an external test package's and a
    # main package's, which no import can name. A file the go tool ignores,
    # and a file whose build constraint can never hold, take no part at all:
    # no build compiles them. THE GATE: with go out of the call lane the arm
    # reads no file and holds no count, so it draws, pools, collides and
    # publishes nothing.
    go_lane_on = "go" in _CALL_LANGS
    go_candidates = [f for f in files if go_lane_on
                     and f.get("lang") == "go" and not go_tool_ignores(f["uid"])]
    go_files = []
    go_package_of = {}
    go_importable = defaultdict(set)
    # the files kept although the go tool rejects their build constraint
    go_constraint_unread = 0
    for f in go_candidates:
        uid = f["uid"]
        raw = (cache.raw(uid) if cache is not None
               else _read_raw_fallback(repo, uid))
        code_view = (cache.blanked_for_ext(uid, ".go") if cache is not None
                     else sym.blank_for_ext(".go", raw or ""))
        if go_build_ignored(raw or "", code_view):
            continue                # never compiled: no caller, no definer, no package
        if go_build_constraint_unreadable(raw or "", code_view):
            go_constraint_unread += 1
        go_files.append(f)
        clause = go_package_clause(code_view)
        go_package_of[uid] = clause
        if not clause.endswith("_test") and clause != "main":
            go_importable[posixpath.dirname(uid)].add(clause)
    go_definer = build_go_definer_map(go_files, go_package_of)
    # each name two files of one package define, with every defining file
    # across the packages where it collides -- the facts this pool discloses
    go_collisions = defaultdict(set)
    for names in go_definer.values():
        for name, uids in names.items():
            if len(uids) >= 2:
                go_collisions[name] |= uids
    ambiguous |= set(go_collisions)
    go_call_held = ({GO_CALL_EXTERNAL_HELD: 0, GO_CALL_RECEIVER_HELD: 0,
                     GO_CALL_SHADOWED: 0, GO_CALL_MODULE_UNDECLARED_HELD: 0,
                     GO_CALL_CONSTRAINT_UNREAD: go_constraint_unread}
                    if go_lane_on else {})
    for f in go_files:
        caller_uid = f["uid"]
        raw = (cache.raw(caller_uid) if cache is not None
               else _read_raw_fallback(repo, caller_uid))
        if not raw:
            continue
        ext = Path(caller_uid).suffix.lower()
        blanked = (cache.blanked_for_ext(caller_uid, ext) if cache is not None
                   else sym.blank_for_ext(ext, raw))
        caller_dir = posixpath.dirname(caller_uid)
        # TWO VIEWS, ONE FILE, AND THE REASON THEY DIFFER. The sites are read
        # from the CODE view above, where every string body is blanked, a raw
        # string's included, so a call-shaped token inside a literal cannot be
        # mistaken for a call. A package path IS a quoted string, so each
        # import's path is read from the COMMENTS-ONLY view, where it survives;
        # which lines are imports at all is still decided on the code view.
        import_view = (cache.blanked_comments_only(caller_uid, ext)
                       if cache is not None
                       else sym.blank_comments_only(ext, raw))
        specs = go_import_specs(blanked, import_view)
        bindings = go_call_qualifier_bindings(specs, go_module_path, go_importable)
        # the in-module directories this file dot-imports: their packages'
        # exported names are in its scope, written bare
        dot_directories = [
            directory for _line_no, alias, target in specs if alias == "."
            for directory in [_go_module_directory(target, go_module_path)]
            if directory is not None]
        own_package = [(caller_dir, go_package_of.get(caller_uid, ""))]
        # every package this file dot-imports, reached by an exported name only
        dot_packages = [(directory, clause) for directory in dot_directories
                        for clause in sorted(go_importable.get(directory, ()))]
        is_local = go_local_scope(blanked)
        for position, qualifier, name, line_no in _go_site_matches(blanked):
            if qualifier is None:
                if is_local(name, position):
                    # the caller's own function binds the name: a local value
                    go_call_held[GO_CALL_SHADOWED] += 1
                    continue
                # an exported name may come from a dot-import; any other is the package's own
                packages = own_package + dot_packages if name[:1].isupper() else own_package
            elif is_local(qualifier, position):
                # a local named like an import hides it: a receiver call
                go_call_held[GO_CALL_RECEIVER_HELD] += 1
                continue
            elif qualifier in bindings:
                target_dir = bindings[qualifier]
                if not go_module_path:
                    # no module line: nothing states which directory an import names
                    go_call_held[GO_CALL_MODULE_UNDECLARED_HELD] += 1
                    continue
                if target_dir is None:
                    # a real package alias, but outside the declared module
                    go_call_held[GO_CALL_EXTERNAL_HELD] += 1
                    continue
                # a qualified call reaches the package an import names there
                packages = [(target_dir, clause)
                            for clause in sorted(go_importable.get(target_dir, ()))]
            else:
                # not an alias this file binds, so it names a variable and
                # the type it holds is not written here
                go_call_held[GO_CALL_RECEIVER_HELD] += 1
                continue
            # every definer of the name across the reachable packages
            uids = set().union(*((go_definer.get(package) or {}).get(name, set())
                                 for package in packages))
            if len(uids) != 1:
                continue            # unknown here, or ambiguous within it
            callee_uid = next(iter(uids))
            if callee_uid == caller_uid:
                continue                                   # the self-edge law
            _record(caller_uid, callee_uid, name, line_no)

    # --- C++: its OWN definer pool, and a resolution rule
    # narrower than every lane above it.
    #
    # ONLY AN UNQUALIFIED DEFINER IS DRAWABLE. A C++ call site is a bare
    # name -- `_C_CALL_SITE`'s charset excludes ':' and '.', so
    # `Widget::method(x)` yields `method` and NO site can ever carry a
    # qualifier. A pool keyed on the qualified name is therefore unreachable
    # from any site the scanner can produce.
    #
    # MATCHING BY FINAL COMPONENT IS REFUSED. Indexing members by their
    # final component and drawing when exactly one matches would treat
    # uniqueness as disambiguating -- but uniqueness is not evidence, only
    # position is. A bare `parse(x)` at namespace scope with
    # `Widget::parse` the only match would draw an edge to a function the
    # site cannot invoke.
    #
    # And the include lane's suffix rule does NOT license it: there a
    # WRITTEN PATH narrows the candidates first and uniqueness only picks
    # among positionally-licensed survivors. A bare call writes no
    # qualifier, so uniqueness would be the ENTIRE warrant. Same word,
    # different epistemic job.
    #
    # SO: members are HELD WITH A COUNTER, never drawn. The ceiling ships
    # beside the edge count rather than beneath it -- most C++ functions are
    # members, so this lane binds free functions only, and that is the
    # honest tier stated with a number rather than a lane pretending to
    # more reach than its evidence supports. Scope-aware member binding (a
    # bare call INSIDE a member body genuinely can reach its own class) is
    # real position evidence and is not read: `c_call_sites`
    # returns [(name, line_no)] and carries no enclosing frame, so no site
    # knows which member body it sits in. ---
    # the held-site counts are this scan's own, never a prior scan's total
    CPP_CALL_HELD.clear()
    cpp_definer, cpp_class_held, cpp_ns_held = build_cpp_definer_maps(files)
    cpp_ns_definers, cpp_file_ns = build_cpp_namespace_index(files)
    if "cpp" in _CALL_LANGS:
        ambiguous |= {n for n, uids in cpp_definer.items() if len(uids) >= 2}
    cpp_unique = {n: next(iter(uids)) for n, uids in cpp_definer.items()
                  if len(uids) == 1}
    for f in files:
        if f.get("lang") != "cpp" or "cpp" not in _CALL_LANGS:
            continue
        caller_uid = f["uid"]
        raw = (cache.raw(caller_uid) if cache is not None
               else _read_raw_fallback(repo, caller_uid))
        if not raw:
            continue
        ext = Path(caller_uid).suffix.lower()
        blanked = (cache.blanked_for_ext(caller_uid, ext) if cache is not None
                   else sym.blank_for_ext(ext, raw))
        caller_ns = cpp_file_ns.get(caller_uid)
        for name, line_no in c_call_sites(blanked, raw):
            callee_uid = cpp_unique.get(name)

            # THE NAMESPACE TIER. Every clause below is positional or
            # corpus evidence; none of them is bare uniqueness:
            #   - the qualifier is NOT a corpus type row (namespace, not
            #     class), enforced when `ns_definers` was built;
            #   - the caller's file exhibits exactly ONE namespace, so
            #     file granularity IS site granularity here;
            #   - that namespace matches the definer's, keyed on the pair;
            #   - exactly one such definer exists.
            ns_uid = None
            if caller_ns is not None:
                ns_uids = cpp_ns_definers.get((caller_ns, name))
                if ns_uids and len(ns_uids) == 1:
                    ns_uid = next(iter(ns_uids))
                elif ns_uids:
                    CPP_CALL_HELD["cpp_namespace_definer_ambiguous"] += 1

            if callee_uid is not None and ns_uid is not None \
                    and callee_uid != ns_uid:
                # An unqualified definer AND a namespace one, disagreeing.
                # Real C++ lookup would prefer the enclosing namespace, but
                # preferring it HERE would rest on the site's namespace,
                # which is exactly the fact this lane does not have. Held.
                CPP_CALL_HELD["cpp_call_ambiguous_across_tiers"] += 1
                continue
            if (callee_uid is not None and callee_uid == ns_uid
                    and callee_uid != caller_uid):
                # Another file defines the name both bare and inside the
                # caller's namespace: the call could mean either row. Held.
                # A site in the defining file itself is the definition's own
                # header text, never a call, and is skipped below.
                CPP_CALL_HELD["cpp_call_bare_and_qualified_held"] += 1
                continue
            # the namespace tier's definer row is spelled qualified, so the
            # site is keyed by that row while via_symbols keeps the call text
            row_name = None
            if callee_uid is None and ns_uid is not None:
                callee_uid = ns_uid
                row_name = f"{caller_ns}::{name}"

            if callee_uid is None:
                # A name with no reachable definer may still name a
                # qualified one. Counted so each ceiling is a number, never
                # an absence -- and counted in SEPARATE buckets, because
                # these are unreachable for DIFFERENT reasons and only some
                # of them are unreachable in principle.
                if caller_ns is None and name in cpp_ns_held:
                    CPP_CALL_HELD["cpp_caller_file_multi_namespace"] += 1
                elif name in cpp_ns_held:
                    CPP_CALL_HELD["cpp_namespace_definer_out_of_scope"] += 1
                elif name in cpp_class_held:
                    CPP_CALL_HELD["cpp_member_definer_no_position_evidence"] \
                        += 1
                continue
            if callee_uid == caller_uid:
                continue                      # ambiguous, unknown, or self
            _record(caller_uid, callee_uid, name, line_no, row_name=row_name)

    if ambiguous_pools_out is not None:
        ambiguous_pools_out["shared"] = {
            n: len(uids) for n, uids in definer.items() if len(uids) >= 2}
        ambiguous_pools_out["py"] = {
            n: len(uids) for n, uids in py_definer.items() if len(uids) >= 2}
        ambiguous_pools_out["js"] = {
            n: len(uids) for n, uids in js_definer_ambiguity.items()
            if len(uids) >= 2}
        ambiguous_pools_out["c"] = {
            n: len(uids) for n, uids in c_definer.items() if len(uids) >= 2}
        ambiguous_pools_out["rb"] = {
            n: len({uid for uid, _line in occ}) for n, occ in rb_definer.items()
            if len(occ) >= 2}
        ambiguous_pools_out["cpp"] = {
            n: len(uids) for n, uids in cpp_definer.items() if len(uids) >= 2}
        ambiguous_pools_out["go"] = {
            n: len(uids) for n, uids in go_collisions.items()}

    if within_file_out is not None:
        within_file_out["calls_within_file"] = calls_within_file
        within_file_out["callers_within_file"] = callers_within_file
    if call_drops_out is not None:
        call_drops_out.update(py_drops)
        call_drops_out.update(js_drops)
        call_drops_out.update(go_call_held)

    calls = []
    units_capped = 0
    for caller_uid, callees in per_caller.items():
        rows = [{"caller_unit": caller_uid, "callee_unit": callee_uid,
                "n_sites": e["n_sites"], "first_site": e["first_site"],
                "via_symbols": sorted(e["via_symbols"])[:VIA_SYMBOLS_CAP],
                # UNCAPPED, unlike via_symbols above -- see the module
                # docstring's own account of the two fields' contract.
                "sites_by_symbol": dict(sorted(
                    e["sites_by_symbol"].items()))}
               for callee_uid, e in callees.items()]
        if len(rows) > edge_calls_cap:
            # largest n_sites first, kept -- NEVER the first N encountered
            rows.sort(key=lambda r: (-r["n_sites"], r["callee_unit"]))
            rows = rows[:edge_calls_cap]
            units_capped += 1
        calls.extend(rows)

    calls.sort(key=lambda r: (r["caller_unit"], -r["n_sites"], r["callee_unit"]))
    return (calls, ambiguous, units_capped, sorted(parse_error_uids),
            js_shadow_refused, js_unreadable_uids)


# ===========================================================================
# Member-resolved edges (EMIT, DON'T PAINT): for a JS/TS named or
# CommonJS-destructured import, trace the bound name's ORIGINAL identifier
# through the target module's own re-export DECLARATIONS to the module
# that first declares it. A DATA-PLANE kind only -- a SEPARATE top-level
# array (never folded into `includes`, never read by compute_inbound,
# which stays byte-unchanged below). Every hop is a declaration read from
# source (facts.reexports), never an execution claim, so the composed
# chain stays a declaration-family fact and true of its whole domain.
# ===========================================================================

# A named module constant for bounded depth -- set well above
# the one- or two-hop barrels real repositories write, so it bites only a
# genuine pathological/cyclic
# shape, never a real repo's honest re-export chain.
MEMBER_RESOLVE_MAX_DEPTH = 8


def _module_exports_name(uid: str, name: str, exported_names: dict) -> bool:
    """Returns whether module `uid` exports `name`, read from jscalls' own
    exported_names (the export-set, built from the SAME facts pass, never a
    second file read). The symbols ARTIFACT's own top-level DECLARED-name
    list is not used: it includes a private, never-exported helper
    alongside real exports. `export * from './other'` only ever
    re-exports what `other` genuinely EXPORTS, never every name `other`
    happens to define -- so a declared-name check would let a barrel
    re-exporting a module with an unexported helper of the same name as
    some importer's bound name manufacture a false member-resolved edge
    (for example: fixture app/barrel.ts `export * from './other'`,
    app/other.ts `function privateHelperName(){}` (never exported) +
    `export function realExportName(){}`, app/caller.ts `import {
    privateHelperName } from "./barrel"` would yield a "found" chain
    straight to other.ts). A name simply absent from the export-set is
    correctly "not found", the same disposition as a name genuinely absent
    from the module, never a special "refused
    unknown" status: jscalls' exported-name grammar (direct export
    function/class/const/let/var, plus a bare `export { a as b };` list)
    is read from the same source text the rest of this module trusts, the
    identical epistemic footing every other declaration-family read in
    this file already stands on."""
    return name in exported_names.get(uid, ())


def _resolve_member_through(name: str, uid: str, js_facts: dict,
                            exported_names: dict, exported_type_names: dict,
                            tsconfig_cfg: dict,
                            known_uids: set, visited: frozenset,
                            depth: int) -> tuple:
    """Returns (status, chain). `chain` is the list of module uids from
    `uid` (inclusive) to the defining module (inclusive), only meaningful
    when the trace succeeds. status "found" = the terminal exports the
    name in VALUE space; "found_type" = type space only (interface / type
    alias / const enum; value wins when both spaces carry the name). Other
    statuses: "refused_depth", "refused_cycle", "refused_ambiguous",
    "not_found" -- every "refused_*" and "not_found" status means the chain
    could not be honestly completed; the caller emits NOTHING for it, never
    a best guess (the never-guess law holds for bounded depth, cycles, and
    ambiguous hops alike)."""
    if depth > MEMBER_RESOLVE_MAX_DEPTH:
        return "refused_depth", []
    if uid in visited:
        return "refused_cycle", []
    visited = visited | {uid}
    if _module_exports_name(uid, name, exported_names):
        return "found", [uid]
    if _module_exports_name(uid, name, exported_type_names):
        return "found_type", [uid]
    facts = js_facts.get(uid)
    if facts is None:
        return "not_found", []

    # named/aliased re-export sites claiming THIS exact exported name take
    # priority over a star re-export, mirroring real JS resolution order
    # (an explicit named export shadows a `export *`).
    exact = []
    for site in facts.reexports:
        # "*" (a plain star reexport) and "namespace" (`export * as ns
        # from` -- a bare-string sentinel distinct from the `== "*"` check
        # below, and not iterable as (orig, exported_as) pairs) are both
        # non-tuple sentinels; only a real named/aliased site carries a
        # tuple of pairs here.
        if not isinstance(site["names"], tuple):
            continue
        for orig, exported_as in site["names"]:
            if exported_as == name:
                resolved, _m, _a = resolve_js_specifier(
                    site["spec"], uid, tsconfig_cfg, known_uids)
                if resolved is not None:
                    exact.append((resolved, orig))
    if exact:
        distinct = {t[0] for t in exact}
        if len(distinct) > 1:
            return "refused_ambiguous", []
        resolved_uid, orig = exact[0]
        status, chain = _resolve_member_through(
            orig, resolved_uid, js_facts, exported_names,
            exported_type_names, tsconfig_cfg,
            known_uids, visited, depth + 1)
        if status not in ("found", "found_type"):
            return status, []
        return status, [uid] + chain

    # no exact named match -- try every `export * from` site; if more than
    # one distinct defining module answers for this name, that is a real
    # ambiguity (never guessed at which star source truly supplies it).
    star_chains = []
    for site in facts.reexports:
        if site["names"] != "*":
            continue
        resolved, _m, _a = resolve_js_specifier(
            site["spec"], uid, tsconfig_cfg, known_uids)
        if resolved is None:
            continue
        status, chain = _resolve_member_through(
            name, resolved, js_facts, exported_names,
            exported_type_names, tsconfig_cfg,
            known_uids, visited, depth + 1)
        if status in ("found", "found_type"):
            star_chains.append((status, chain))
        elif status in ("refused_cycle", "refused_ambiguous", "refused_depth"):
            return status, []          # a real refusal downstream propagates
    distinct_targets = {c[-1] for _s, c in star_chains}
    if len(distinct_targets) > 1:
        return "refused_ambiguous", []
    if len(distinct_targets) == 1:
        # value wins over type when the same target answers in both spaces
        for want in ("found", "found_type"):
            for s, c in star_chains:
                if s == want:
                    return s, [uid] + c
    return "not_found", []


# Every OTHER multiplying plane in this artifact declares a cap with a
# stated remainder (calls_per_unit/units_capped, via_symbols_per_edge),
# and member_resolved needs one too: a single barrel's composed chains
# can multiply one caller's rows several times over.
# Mirrors edge_calls_cap's own default value and per-caller idiom
# exactly (build_call_graph, above): the largest count per CALLER unit,
# never a global row cap, so a repo with many small callers is
# unaffected and only a genuinely pathological single caller bites.
MEMBER_RESOLVED_PER_UNIT_CAP = 40


def build_member_resolved(files: list, js_facts: dict, tsconfig_cfg: dict,
                          known_uids: set) -> tuple:
    """Returns (rows, refused_count, units_capped). A row is emitted ONLY when the chain
    resolves BEYOND the directly-imported module (through != target_file)
    -- an import that already lands on its own definer already has a
    normal `include` row and gains nothing from a second, redundant
    member_resolved row saying the same thing; the whole point is the
    barrel case, where the declared import target is not where the name
    is actually declared. `refused_count` counts only a genuine refused
    chain (depth/cycle/ambiguity) -- a name simply not found anywhere
    reachable is not a refusal of a real chain and is not counted (there
    was no chain to refuse). `exported_names` is sourced from js_facts
    (the SAME facts pass, never a second file read) -- see
    _module_exports_name's own docstring for why this is not the
    symbols artifact's top-level DECLARED-name set."""
    exported_names: dict = {uid: facts.exported_names
                            for uid, facts in js_facts.items()}
    exported_type_names: dict = {uid: facts.exported_type_names
                                 for uid, facts in js_facts.items()}

    rows = []
    refused = 0
    for f in files:
        if f.get("lang") != "js":
            continue
        caller_uid = f["uid"]
        facts = js_facts.get(caller_uid)
        if facts is None:
            continue
        for bound_name, binding in facts.import_bindings.items():
            if binding["form"] not in ("named", "require_destructure"):
                continue   # a default import's original name is not
                           # knowable from the caller alone -- a different
                           # lookup (build_call_graph's own lazy
                           # _default_export_name), out of scope here
            orig_name = binding["orig_name"]
            through, _method, _alias = resolve_js_specifier(
                binding["spec"], caller_uid, tsconfig_cfg, known_uids)
            if through is None or through == caller_uid:
                continue   # unresolved specifier or self-import -- nothing
                           # to trace
            status, chain = _resolve_member_through(
                orig_name, through, js_facts, exported_names,
                exported_type_names, tsconfig_cfg,
                known_uids, frozenset({caller_uid}), 0)
            if status not in ("found", "found_type"):
                if status != "not_found":
                    refused += 1
                continue
            target = chain[-1]
            if target == through:
                continue   # B is its own definer -- a normal include row
                           # already says this; not the barrel case
            rows.append({"src_file": caller_uid, "name": bound_name,
                        "through": through, "target_file": target,
                        "via": chain[1:-1],
                        "line": facts.import_binding_lines.get(bound_name),
                        "resolved": True,
                        # True when the name was found in type space only
                        # (interface / type alias / const enum):
                        "type_space": status == "found_type"})
    rows.sort(key=lambda r: (r["src_file"], r["line"] or 0, r["name"]))
    by_caller = defaultdict(list)
    for r in rows:
        by_caller[r["src_file"]].append(r)
    capped_rows = []
    units_capped = 0
    for caller_uid in sorted(by_caller):
        group = by_caller[caller_uid]
        if len(group) > MEMBER_RESOLVED_PER_UNIT_CAP:
            units_capped += 1
            group = group[:MEMBER_RESOLVED_PER_UNIT_CAP]
        capped_rows.extend(group)
    return capped_rows, refused, units_capped


# ===========================================================================
# Per-file SITE FACTS, ridden as additive top-level edges.json arrays --
# the member_resolved precedent (a separate data-plane array, NOT folded
# into `includes`/`calls`, NOT read by compute_inbound). These are RAW
# facts, one row per real call/tag site, never resolved or paired here --
# the route/pairing/import-chain JOIN that turns a site fact into a MATCHED
# edge is product-side (ambit_map/), out of this module entirely; this
# module's own job ends at "unit U's file text says this, at this line."
# ===========================================================================

def build_request_sites(js_facts: dict, py_facts: dict) -> tuple:
    """Returns (rows, refused_count). One row per file's request_sites
    entry from EITHER language (jscalls.py's fetch/axios lane, pycalls.py's
    requests/httpx lane) -- {"src_file", "path", "line", "method_hint",
    "is_external"}, sorted (src_file, line). `refused_count` sums both
    languages' own per-file refusal counters -- a request call site whose
    path argument was not a literal string, never guessed at either
    language."""
    rows = []
    for uid, facts in js_facts.items():
        for s in facts.request_sites:
            rows.append({"src_file": uid, **s})
    for uid, facts in py_facts.items():
        for s in facts.request_sites:
            rows.append({"src_file": uid, **s})
    rows.sort(key=lambda r: (r["src_file"], r["line"]))
    refused = (sum(f.request_sites_refused for f in js_facts.values())
              + sum(f.request_sites_refused for f in py_facts.values()))
    return tuple(rows), refused


def build_event_sites(js_facts: dict) -> tuple:
    """Returns (rows, refused_count). One row per file's event_sites entry
    -- {"src_file", "role", "system", "channel", "line"}, sorted
    (src_file, line). JS/TS only (the three ENUMERATED channel systems --
    EventEmitter, worker postMessage, CustomEvent -- are all JS/browser
    grammars; there is no Python half to this claim)."""
    rows = []
    for uid, facts in js_facts.items():
        for s in facts.event_sites:
            rows.append({"src_file": uid, **s})
    rows.sort(key=lambda r: (r["src_file"], r["line"]))
    refused = sum(f.event_sites_refused for f in js_facts.values())
    return tuple(rows), refused


def build_component_use_sites(js_facts: dict) -> tuple:
    """Returns rows: one per file's component_use_sites entry --
    {"src_file", "tag", "line"}, sorted (src_file, line). .jsx/.tsx only
    (a Capitalized `<Tag` in a JS/TS file's own text); no refusal counter
    -- see component_use_sites' own JsFileFacts docstring for why."""
    rows = []
    for uid, facts in js_facts.items():
        for s in facts.component_use_sites:
            rows.append({"src_file": uid, **s})
    rows.sort(key=lambda r: (r["src_file"], r["line"]))
    return tuple(rows)


def build_import_binding_targets(files: list, js_facts: dict, tsconfig_cfg: dict,
                                 known_uids: set) -> tuple:
    """Returns rows: {"src_file", "name", "target_file", "line"} -- one row
    per resolvable import binding (default, named, or require_destructure;
    facts.import_bindings' own three recorded forms), the DIRECT specifier
    resolution only (one hop -- re-export chain-following beyond the
    directly-imported module is build_member_resolved's own job, never
    repeated here). Self-imports and specifiers resolve_js_specifier could
    not resolve (an external package, an unconfigured path alias) are
    silently absent -- never a chain to report, the same "not found is not
    a refusal" law build_member_resolved's own docstring states.

    This table is the per-name layer between the whole-
    FILE `includes` plane (no per-name binding) and the barrel-only
    member_resolved plane (which deliberately SKIPS exactly the ordinary
    case where the import target already IS the real definer -- "an
    import that already lands on its own definer already has a normal
    include row", build_member_resolved's own docstring). Without it, the
    product-side ui/component-use join would have a JSX tag imported by
    an ordinary direct import fall all the way to the weak, repo-wide
    same-name guess, which a same-named decoy anywhere else in the repo
    could win outright. Each row says 'this file bound the name X to this
    exact target', true by
    the plain meaning of an import statement regardless of what symbol
    name the target module happens to declare internally (a default
    export's own function name routinely differs from every importer's
    local binding for it)."""
    rows = []
    for f in files:
        if f.get("lang") != "js":
            continue
        uid = f["uid"]
        facts = js_facts.get(uid)
        if facts is None:
            continue
        for bound_name, binding in facts.import_bindings.items():
            target, _method, _alias = resolve_js_specifier(
                binding["spec"], uid, tsconfig_cfg, known_uids)
            if target is None or target == uid:
                continue   # unresolved specifier or self-import -- nothing
                           # to report
            rows.append({"src_file": uid, "name": bound_name,
                        "target_file": target,
                        "line": facts.import_binding_lines.get(bound_name)})
    rows.sort(key=lambda r: (r["src_file"], r["line"] or 0, r["name"]))
    return tuple(rows)


# ===========================================================================
# Forward edges are the truth; inbound is the ONE derived rollup.
# No reverse lists are emitted.
# ===========================================================================

def compute_inbound(includes: list, references: list, calls: list,
                    known_uids: set) -> dict:
    """Sorted by key: `known_uids` is a set, and a dict
    comprehension seeded from a set iterates in PYTHONHASHSEED order for
    str keys -- byte-identical only by coincidence, within one process.
    json.dumps preserves dict insertion order (no sort_keys here), so an
    unsorted seed makes the artifact's own byte-stability depend on the
    interpreter's hash randomization -- a genuine cross-PROCESS
    (re-)export, not just cross-CALL, could legitimately differ."""
    inbound = {u: 0 for u in sorted(known_uids)}
    for e in includes:
        if e["resolved"]:
            inbound[e["target_file"]] = inbound.get(e["target_file"], 0) + 1
    for e in references:
        if e["resolved"]:
            inbound[e["target_file"]] = inbound.get(e["target_file"], 0) + 1
    for e in calls:
        inbound[e["callee_unit"]] = inbound.get(e["callee_unit"], 0) + 1
    return inbound


# ===========================================================================
# imports_layout_defeated: the count of import STATEMENTS
# whose every row is unresolved, yet at least one row's target genuinely
# sits somewhere in this scan's tree -- the repository's layout, not the
# target's absence, defeated resolution. Only Python and Java carry a
# positional resolver with a known layout-defeat mechanism today; every
# other language's rows return no completion and so can never contribute.
# ===========================================================================

def _known_uid_tail_index(known_uids: set) -> set:
    """Builds, once per scan, every trailing path of every known file's
    uid: for "a/b/c.py" this adds "c.py", "b/c.py" and "a/b/c.py". A later
    membership check against a shorter completed path (a language's own
    positional layout, never the full repo-relative path) can then still
    recognize a real file sitting somewhere deeper in the tree."""
    tails = set()
    for uid in known_uids:
        # split into path segments so every trailing slice can be
        # re-joined and added as one candidate tail.
        segments = uid.split("/")
        for start in range(len(segments)):
            tails.add("/".join(segments[start:]))
    return tails


def _layout_defeat_candidate_paths(row: dict) -> list:
    """Takes one unresolved import row and derives the repo-relative
    path(s) its target would occupy on disk under the importer's own
    language's positional layout. The dotted target first becomes a slash
    path (a dotted module/class spec reads the same as a directory path
    once "." becomes "/"); the importer's own extension then picks the
    file suffix(es) a real target would carry: Python tries both a plain
    module and a package's __init__.py, Java tries the class file
    directly, and any other language contributes no completion at all --
    only these two carry a positional resolver with a known layout-defeat
    mechanism today. Returns the candidate path list. Disclosure: a
    target naming a member or a nested class (a Java static import,
    Outer.Inner) or a namespace package imported as itself completes to a
    path no file carries, so it is never counted here -- the count this
    feeds is a floor."""
    target = row.get("target_file") or ""
    # the dotted spec becomes the slash-joined path a real file would sit at.
    slash_path = target.replace(".", "/")
    # the importer's extension, lower-cased as every other dispatch site here does.
    ext = posixpath.splitext(row.get("src_file", ""))[1].lower()
    if ext == ".py":
        return [f"{slash_path}.py", f"{slash_path}/__init__.py"]
    if ext == ".java":
        return [f"{slash_path}.java"]
    return []


def count_layout_defeated_statements(includes: list, known_uids: set) -> int:
    """Counts import statements -- (src_file, line) pairs, the same key
    imports_total groups by -- where every row is unresolved and at least
    one eligible row's completed target exists in this scan by path tail.
    Builds the tail index once, then walks `includes` in one pass, folding
    two facts per statement: whether any row resolved, and whether any
    eligible unresolved row hit the tail index. Eligible means no
    unresolved_reason, or importer_root_underivable -- every other reason
    is the scanner's own decision and is excluded. Returns the count."""
    tail_index = _known_uid_tail_index(known_uids)
    resolved_by_statement = {}
    layout_hit_by_statement = {}
    for row in includes:
        key = (row["src_file"], row["line"])
        # any row resolving is enough to resolve the whole statement.
        resolved_by_statement[key] = (
            resolved_by_statement.get(key, False) or bool(row.get("resolved")))
        reason = row.get("unresolved_reason")
        eligible = not row.get("resolved") and reason in (
            None, "importer_root_underivable")
        # probe every completion of this row against the tail index.
        if eligible and any(candidate in tail_index for candidate
                            in _layout_defeat_candidate_paths(row)):
            layout_hit_by_statement[key] = True
    # count statements no row resolved and some eligible row hit.
    return sum(1 for key, resolved in resolved_by_statement.items()
              if not resolved and layout_hit_by_statement.get(key, False))


# ===========================================================================
# The artifact — results/edges.json (the frozen output contract)
# ===========================================================================

def build_edges_artifact(repo, symbols_artifact: dict, cfg, *,
                         generated_at: str | None = None, cache=None,
                         import_roots: tuple | None = None,
                         coverage_bounds: dict | None = None,
                         inventory_sha256: str | None = None) -> dict:
    """`generated_at` is the scan's one shared stamp -- see symbols.py's
    build_symbols_artifact for the contract (the orchestrator hands one
    moment to every deterministic artifact; a bare call stamps its own
    write time). `symbols_artifact` is
    the ALREADY-BUILT results/symbols.json content: edges.py never
    re-derives file rows or symbols, only re-reads raw text (once per
    file, like symbols.py does) to find includes/references/call sites.
    `cache` is a shared sym.FileCache -- when the caller (normally
    pipeline.py) threads the SAME instance already used for
    build_symbols_artifact, every file's read and comments-only blank
    here becomes a cache hit instead of a fresh recomputation; omitted,
    this function builds its own throwaway cache, unchanged.

    `import_roots`: the SAME derive-once override extract_includes_
    for_file/build_call_graph already accept, one level further up --
    when given, this is the ONE derive_import_roots(known_uids) call this
    function would otherwise make itself, so the whole scan resolves
    against the FORCED roots instead of the derived ones. Product code
    (pipeline.py) never passes it, so every product caller gets
    derive_import_roots(known_uids). It is a test-only escape hatch for
    pinning statement-
    invariance across two resolution regimes (tests/
    test_import_row_composition.py) without hand-building a facts dict.

    `coverage_bounds` is the inventory's exclusion record, carried here as a
    COUNT per bound plus a pointer at the symbols.json holding the lists --
    this artifact does NOT name the excluded files, it says how many each
    bound dropped and where the names are. None declares the exclusions
    unknown rather than claiming none. `inventory_sha256` digests the
    inventory.json this artifact was built from, the key that joins it to
    its symbols.json and the only thing that settles WHICH symbols.json the
    pointer means."""
    repo = Path(repo)
    cache = cache if cache is not None else sym.FileCache(repo)
    files = symbols_artifact.get("files", [])
    known_uids = {f["uid"] for f in files}
    webroot = getattr(cfg, "webroot", ".") or "."
    asset_roots = getattr(cfg, "asset_roots", None) or []
    asset_exclude = getattr(cfg, "asset_exclude", None) or []
    edge_calls_cap = getattr(cfg, "edge_calls_cap", 40) or 40

    includes, references = [], []
    skipped_exts = {}
    nested_skip_seen = False
    # read the repo's tsconfig ONCE for the whole includes pass, the
    # same way build_call_graph already does for the calls lane. Loading it
    # per file would re-read and re-parse the same file for every unit in
    # the repository; the config cannot change mid-scan.
    includes_tsconfig = jscalls.load_tsconfig_paths(repo)
    # ONE facts pass per file per scan (a recomputed pass costs about +25%
    # scan wall time), hoisted here and handed to BOTH the includes lane
    # (below, the reexport/dynamic-import/side-effect rows) and
    # build_call_graph (which would otherwise repeat this exact pass over
    # every JS/TS file a second time).
    js_facts, js_unreadable_uids = _collect_js_facts(files, repo, cache=cache)
    # same SHARE precedent on the Python side -- request_sites (below)
    # needs the same py facts pass build_call_graph already computes, so
    # it is hoisted here too and threaded through, never recomputed.
    py_facts = _collect_py_facts(files, repo, cache=cache)
    # ONE derive_import_roots call per scan (pure over known_uids,
    # already computed above), threaded into both the includes lane and
    # build_call_graph below -- the same derive-once precedent as
    # includes_tsconfig/js_facts/py_facts, never recomputed per file or
    # per import statement. The caller's own `import_roots` param
    # (test-only; see the docstring) overrides this single call instead
    # of adding a second code path -- every product caller omits it and
    # gets this line's derived value, unchanged.
    import_roots = (import_roots if import_roots is not None
                    else derive_import_roots(known_uids))
    # the SAME derive-once precedent as import_roots above, one call for
    # the whole scan -- every java file's own package-position root,
    # deduped, sorted (see _derive_java_roots); consumed by the java arm's
    # held (tier ii) check below, never recomputed per file or per import
    # statement.
    java_roots = _derive_java_roots(files)
    # the SAME derive-once precedent again -- the C include lane's
    # resolution domain, one walk of known_uids for the whole scan instead
    # of one per C file.
    c_include_domain = derive_c_include_domain(known_uids)
    # the SAME derive-once precedent again -- the Ruby include lane's
    # resolution domain, one walk of known_uids for the whole scan instead
    # of one per Ruby file.
    rb_include_domain = derive_rb_include_domain(known_uids)
    # the SAME derive-once precedent, and here it is not merely an
    # optimisation -- go.mod is read at the SCAN ROOT ONLY, so reading it
    # once for the whole scan is that fence expressed in code. A per-file
    # read would invite the nested-module behaviour this tier deliberately
    # does not have.
    go_module_path = read_go_module_path(repo)
    # one shared counter cell for the whole scan, threaded into every
    # extract_includes_for_file call the same way `cache` already is --
    # extract_includes_for_file increments it in place whenever a tiered
    # walk refuses a spec on genuine cross-root ambiguity (never for an
    # ordinary external/unrecognized import), so it totals every ambiguity
    # refusal across every file. Shared across BOTH languages -- java's
    # held tier increments its OWN key ("java_import_cross_root_held",
    # never the python-named one, whose value stays golden-pinned) in the
    # SAME dict, the same way python_import_cross_root_held and
    # python_submodule_rows already coexist in it.
    import_coverage: dict = {}

    for f in files:
        uid = f["uid"]
        ext = Path(uid).suffix.lower()
        raw = cache.raw(uid)
        reason = _coverage_skip_reason(sym.lang_for_ext(ext))
        if reason is not None:
            skipped_exts[ext] = reason
        includes.extend(
            extract_includes_for_file(uid, ext, raw, webroot, known_uids,
                                      cache=cache,
                                      tsconfig_cfg=includes_tsconfig,
                                      js_facts=js_facts.get(uid),
                                      import_roots=import_roots,
                                      coverage_out=import_coverage,
                                      java_package=f.get("package", ""),
                                      java_roots=java_roots,
                                      c_include_domain=c_include_domain,
                                      rb_include_domain=rb_include_domain,
                                      go_module_path=go_module_path))
        rows, nested = extract_references_for_file(
            uid, ext, raw, webroot, asset_roots, asset_exclude, known_uids,
            cache=cache)
        references.extend(rows)
        nested_skip_seen = nested_skip_seen or nested

    includes.sort(key=lambda r: (r["src_file"], r["line"]))
    references.sort(key=lambda r: (r["src_file"], r["line"]))

    # The java exact-evidence tiers' refusal/correction counters, mutated
    # in place by build_call_graph -- the same threading idiom as
    # import_coverage above; surfaced below only when nonzero.
    java_call_cov: dict = {}
    # the per-pool ambiguity split (build_call_graph's own
    # ambiguous_pools_out), same threading idiom, expanded to languages
    # below rather than kept as pool names -- a pool is an implementation
    # grouping, a language tag is what a reader of coverage asks for.
    ambiguous_pools: dict = {}
    # build_call_graph's own same-file-call counters, same threading
    # idiom as java_call_cov/ambiguous_pools above -- see its docstring.
    within_file: dict = {}
    call_drops: dict = {}
    (calls, ambiguous, units_capped, parse_error_uids, js_shadow_refused,
     js_unreadable_uids) = build_call_graph(
        repo, files, edge_calls_cap, cache=cache,
        js_facts=js_facts, js_unreadable_uids=js_unreadable_uids,
        py_facts=py_facts, import_roots=import_roots,
        java_roots=java_roots, java_coverage_out=java_call_cov,
        ambiguous_pools_out=ambiguous_pools, within_file_out=within_file,
        call_drops_out=call_drops,
        go_module_path=go_module_path)
    inbound = compute_inbound(includes, references, calls, known_uids)

    # ambiguous_names_by_lang: the shared java/jsp pool copied under both
    # tags, since that pool is one namespace (build_definer_map's own
    # docstring); py, js, c, rb, cpp and go each read their own separate
    # pool under their own tag alone. Only a
    # call-lane language actually PRESENT in this scan's files gets a
    # key, value {} when its pool holds no ambiguous name for this scan.
    # A call-lane language missing from this map would drop out of the key
    # with nothing failing; tests/test_call_sites_by_symbol.py holds one
    # collision specimen per call-lane language against it.
    _pool_by_lang = {
        "java": "shared", "jsp": "shared", "py": "py",
        "js": "js", "c": "c", "rb": "rb", "cpp": "cpp", "go": "go",
    }
    _present_langs = {f.get("lang") for f in files}
    ambiguous_names_by_lang = {
        lang: dict(sorted(ambiguous_pools.get(pool, {}).items()))
        for lang, pool in sorted(_pool_by_lang.items())
        if lang in _present_langs and lang in _CALL_LANGS
    }

    # call_target_kinds: the symbol kinds each call-lane pool resolves a
    # call TO, for every call-lane language this scan's files carry --
    # read straight from CALL_TARGET_KINDS, the same declaration the pool
    # builders themselves filter by, so this key and their behaviour can
    # never drift apart.
    call_target_kinds = {
        lang: (sorted(CALL_TARGET_KINDS[lang])
              if CALL_TARGET_KINDS[lang] is not None else None)
        for lang in sorted(_present_langs)
        if lang in CALL_TARGET_KINDS and lang in _CALL_LANGS
    }

    # untraced_names_by_lang: the full names a lane's own pool holds back
    # by NAME rather than by count -- never resolved whatever the corpus
    # looks like, unlike ambiguous_names_by_lang (held only because two
    # files happened to collide). Only the two lanes with such a rule, and
    # each only while its language is in the call lane.
    untraced_names_by_lang: dict = {}
    if "cpp" in _present_langs and "cpp" in _CALL_LANGS:
        _cpp_types = _cpp_type_names(files)
        _cpp_untraced = set()
        for f in files:
            if f.get("lang") != "cpp":
                continue
            for s in f.get("symbols") or []:
                if s.get("kind") not in _call_target_kinds("cpp"):
                    continue
                name = s["name"]
                if "::" not in name:
                    continue
                prefix, tail = name.rsplit("::", 1)
                # the same class-member test build_cpp_definer_maps applies
                # to classify class_member_held: a qualified name whose
                # prefix is a corpus type row, long enough to be traced
                if len(tail) >= MIN_CALL_NAME_LEN and prefix in _cpp_types:
                    _cpp_untraced.add(name)
        untraced_names_by_lang["cpp"] = sorted(_cpp_untraced)
    if "rb" in _present_langs and "rb" in _CALL_LANGS:
        untraced_names_by_lang["rb"] = sorted({
            s["name"] for f in files if f.get("lang") == "rb"
            for s in f.get("symbols") or []
            if s.get("kind") in _call_target_kinds("rb")
            and s["name"] in RB_CORE_NAMES})

    # a SEPARATE data-plane array, never folded into `includes`, never
    # read by compute_inbound above (already called, byte-unchanged).
    member_resolved, js_member_resolve_refused, member_resolved_units_capped = (
        build_member_resolved(files, js_facts, includes_tsconfig, known_uids))
    js_dynamic_import_refused = sum(
        facts.dynamic_imports_refused for facts in js_facts.values())

    # three more SEPARATE data-plane arrays, same EMIT-DON'T-PAINT posture
    # as member_resolved above -- never folded into includes/calls, never
    # read by compute_inbound (already called, byte-unchanged).
    request_sites, request_sites_refused = build_request_sites(js_facts, py_facts)
    event_sites, event_sites_refused = build_event_sites(js_facts)
    component_use_sites = build_component_use_sites(js_facts)
    # a fourth data-plane array, same posture as the three above -- the
    # per-binding direct-resolution table, loaded into ambit_map's model as
    # import_binding_targets.
    import_binding_targets = build_import_binding_targets(
        files, js_facts, includes_tsconfig, known_uids)

    # SQL/DDL awareness. No config key: the
    # validated set comes purely from literal CREATE/ALTER TABLE
    # statements found anywhere in the corpus (ambitgraph/tables.py).
    table_result = sql_tables.build_tables(
        repo, [f["uid"] for f in files], cache=cache)
    sql_tables.reconcile_table_totals(
        len(table_result["table_index"]), table_result["table_index"])

    blind = [CALL_GRAPH_BLIND_SENTENCE, *JAVA_CALL_TIER_SENTENCES,
            JS_GRAMMAR_BLIND_SENTENCE,
            SITE_FACTS_BLIND_SENTENCE, *table_result["blind"]]
    # the C include lane's own disclosures, each present
    # only when its cause occurred and each carrying the very number the
    # coverage keys below publish (one value, read once, so the shipped
    # string and the machine count can never disagree).
    blind.extend(c_include_blind_sentences(import_coverage))
    # the Ruby include lane's own disclosures, read
    # off the same import_coverage cell its extraction loop already
    # populated above (rb_include_blind_sentences never mutates it).
    blind.extend(rb_include_blind_sentences(import_coverage))
    # The Go import lane's disclosures, same posture and the same cell.
    # On a Go repository most imports are held, and the counters alone say
    # only HOW MANY; these sentences say WHY, which a reader has no other
    # way to learn. Counting, publishing the count, and explaining the
    # ceiling are three facts, and this is the third.
    blind.extend(go_include_blind_sentences(import_coverage))
    # The Go call lane's held causes, read off the drop counters the call
    # graph filled -- the same cell the coverage block publishes them from.
    blind.extend(go_call_blind_sentences(call_drops))
    # THE RUBY CALL CEILING: unlike the include lane, no
    # per-file loop already threads these three facts through a coverage
    # dict -- computed here, once, straight from `files` (build_rb_
    # definer_map and rb_shape_unreachable_definers are cheap, in-memory
    # passes over already-parsed symbols; rb_bare_call_lower_bound is the
    # one that re-reads Ruby source text, exactly the same shape
    # rb_bare_call_lower_bound's own docstring already accepts). Every
    # one of the three functions called here already filters to lang
    # "rb" internally, so a non-Ruby repo pays for one cheap dict build
    # and nothing more; `import_coverage` is reused as the carrier
    # (never a second dict) so the SAME copy-into-`coverage` idiom below
    # publishes these keys exactly like every other cause in this
    # function. With ruby out of the call lane, its ceiling reads no file.
    rb_call_files = files if "rb" in _CALL_LANGS else []
    rb_pool = build_rb_definer_map(rb_call_files)
    if rb_pool:
        import_coverage[RB_CALL_DEFINER_POOL_DISTINCT] = len(rb_pool)
        import_coverage[RB_CALL_DEFINER_POOL_AMBIGUOUS] = sum(
            1 for occ in rb_pool.values() if len(occ) >= 2)
    rb_unreachable = rb_shape_unreachable_definers(rb_call_files)
    if rb_unreachable:
        import_coverage[RB_CALL_SHAPE_UNREACHABLE] = len(rb_unreachable)
    rb_lower_bound = rb_bare_call_lower_bound(rb_call_files, repo, cache=cache)
    if rb_lower_bound:
        import_coverage[RB_CALL_BARE_LOWER_BOUND] = rb_lower_bound
    blind.extend(rb_call_blind_sentences(import_coverage))
    if nested_skip_seen:
        blind.append(NESTED_REFERENCE_SENTENCE)
    # asset_roots declared but zero
    # references resolved ANYWHERE in the scan is indistinguishable, on
    # the page, from "this webapp genuinely has no scripts" -- the most
    # common real cause being asset_roots written in the wrong space (a
    # repo-relative "webapp/js/" when it must be webroot-relative "js/",
    # matching the markup's own src=/href= value). A declared-but-inert
    # root is a fact worth naming, not silence.
    if asset_roots and not references:
        blind.append(
            f"asset_roots {asset_roots!r} is declared but matched zero "
            f"src=/href= references anywhere in this scan -- it is "
            f"matched against the markup's OWN path text (webroot-"
            f"relative, e.g. \"js/app.js\"), never the repo-relative "
            f"manifest path; check the declared root against that space, "
            f"not against the webroot.")

    # imports_total / imports_resolved: the run's import-resolution rollup at
    # the STATEMENT level. A statement, keyed by (src_file, line), counts as
    # resolved when ANY of its rows resolves to a repo file. The page reads
    # these to say "resolved X of Y imports" rather than drawing an
    # honest-looking empty map when a layout defeats resolution. Counted over
    # the finished `includes` rows, never by subtracting two units.
    _stmt_resolved = {}
    for _row in includes:
        _key = (_row["src_file"], _row["line"])
        _stmt_resolved[_key] = (_stmt_resolved.get(_key, False)
                                or bool(_row.get("resolved")))
    imports_total = len(_stmt_resolved)
    imports_resolved = sum(1 for _ok in _stmt_resolved.values() if _ok)
    imports_layout_defeated = count_layout_defeated_statements(
        includes, known_uids)

    # every LangSpec tag this scan's own files carry whose LangSpec
    # declares no call lane -- membership derived ONLY from _CALL_LANGS
    # against every known LangSpec tag, never a hand-listed set, so a
    # newly declared language's call_lane flag is the single place that
    # can move it in or out. A file whose lang matches no LangSpec tag at
    # all is outside this count, same as it is outside _CALL_LANGS.
    _known_lang_tags = {spec.tag for spec in langs.LANGS}
    _no_call_lang_tags = _known_lang_tags - _CALL_LANGS
    _languages_absent: dict = {}
    for _f in files:
        _lang = _f.get("lang")
        if _lang in _no_call_lang_tags:
            _languages_absent[_lang] = _languages_absent.get(_lang, 0) + 1
    languages_absent = dict(sorted(_languages_absent.items()))

    coverage = {
        "parsed": PARSED_GLOBS,
        "skipped": sorted(
            [{"glob": f"*{e}", "reason": r} for e, r in skipped_exts.items()],
            key=lambda d: d["glob"]),
        "blind": blind,
        # the run's import-resolution rollup (computed above): the Y and X of
        # "resolved X of Y imports", statement-level and language-agnostic,
        # always present (0 of 0 when a repo has no imports, never a missing
        # key a consumer must special-case).
        "imports_total": imports_total,
        "imports_resolved": imports_resolved,
        # count_layout_defeated_statements: the count of import STATEMENTS
        # -- the SAME (src_file, line) key imports_total groups by -- where
        # no row resolved and some ELIGIBLE row's target exists in this
        # scan by path tail. ELIGIBLE: no unresolved_reason, or
        # importer_root_underivable -- held and wildcard rows are the
        # scanner's own decisions and are excluded, so a held cross-root
        # import is not counted even though its target exists. UNITS:
        # statements here, like imports_total and imports_resolved --
        # never the ROW counts python_import_cross_root_held /
        # java_import_cross_root_held carry. Always present, 0 when none.
        # GRADE: matched-not-proven -- a same-named unrelated file can
        # hit; the rule lives in count_layout_defeated_statements.
        "imports_layout_defeated": imports_layout_defeated,
        # the derived import roots this run actually tried for every
        # absolute Python import --
        # derive_import_roots' own output, unmodified, '' always first.
        # Names the roots regardless of whether any absolute import ever
        # needed more than '' (0 py files, or every spec resolving under
        # '' alone) -- always present, never conditional on a hit.
        "python_import_roots": list(import_roots),
        # the count of absolute Python imports HELD -- neither '' nor the
        # importer's own root resolved the spec, yet some OTHER derived
        # root did (one, or several; one other root and several are the
        # SAME held-not-drawn outcome -- uniqueness is not the evidence,
        # position is) -- additive, always present (0 on every corpus with
        # no such case), the same disclosed-and-counted posture
        # js_shadow_scope_refused/request_sites_refused/
        # event_sites_refused carry for their own refusal class. The count
        # holds both cases.
        "python_import_cross_root_held": import_coverage.get(
            "python_import_cross_root_held", 0),
        # the count of submodule ADD rows (_py_submodule_add_rows)
        # included in `includes` -- additive, always present, 0 on every
        # corpus with no such row. The include-row COUNT and the distinct
        # (src_file, line) STATEMENT count differ whenever a from-import's
        # clause resolves a submodule name, so a reader calling either one
        # "imports read" would disagree with the other;
        # this key makes the composition visible -- rows = statements +
        # python_submodule_rows, always, on any single build. Counted
        # where the row is emitted (above,
        # extract_includes_for_file's py branch), never re-derived by
        # subtracting rows from statements after the fact (the units
        # law: count the thing, never subtract two units).
        "python_submodule_rows": import_coverage.get(
            "python_submodule_rows", 0),
        # java's OWN held-tier counter -- the
        # count of java imports HELD on the cross-root tier (neither the
        # importer's own derived root nor a plain external/unrecognized
        # target, but some OTHER java file's derived root resolves the
        # spec). Additive, always present, 0 on every corpus with no such
        # case (including every non-java corpus) -- the SAME disclosed-
        # and-counted posture python_import_cross_root_held already
        # carries for its own language, deliberately its OWN name (never
        # folded into the python-named key, whose value stays
        # golden-pinned).
        "java_import_cross_root_held": import_coverage.get(
            "java_import_cross_root_held", 0),
        "ambiguous_names": len(ambiguous),
        "ambiguous_sample": ambiguous_sample(ambiguous),
        # the SAME union, split by the pool (expanded to language tags)
        # that found each name ambiguous, definer-file counts included --
        # every name ambiguous_sample only samples from appears under at
        # least one language here. DELIBERATELY UNCAPPED, like
        # untraced_names_by_lang below (call_target_kinds, between them, is
        # a derived mapping with nothing to cap): a reader marks a
        # function row by looking its own
        # name up here, so a capped list would leave rows past the cap
        # silently unmarked -- the empty-reads-as-measured state this
        # block exists to prevent. ambiguous_sample stays the capped
        # display list for a reader that only wants examples.
        "ambiguous_names_by_lang": ambiguous_names_by_lang,
        # the symbol kinds each call-lane pool resolves calls to, and the
        # full names a pool holds back by name alone -- both derived above
        # from CALL_TARGET_KINDS/the corpus, never hand-kept.
        "call_target_kinds": call_target_kinds,
        # uncapped for the same reason: a name absent from this list is
        # read as one the lane did trace
        "untraced_names_by_lang": untraced_names_by_lang,
        "languages_absent": languages_absent,
        # names shorter than this are never traced as calls in any lane
        "call_name_min_length": MIN_CALL_NAME_LEN,
        # the languages present, and in the call lane, whose calls_within_file
        # count is complete -- a language out of the lane counts nothing
        "calls_within_file_langs": sorted(
            WITHIN_FILE_COMPLETE_LANGS & _CALL_LANGS & {f.get("lang") for f in files}),
        "unvalidated_names": table_result["unvalidated_names"],
        # an unparseable "py" file would otherwise vanish silently (the
        # `if facts.parse_error: continue` path, never counted anywhere)
        # -- parse_errors is the TRUE total, parse_error_files a
        # sorted, capped sample; parse_error_files_omitted only appears
        # once the cap actually bites (same idiom as ambiguous_sample /
        # codelib.py's excluded_files_omitted).
        "parse_errors": len(parse_error_uids),
        "parse_error_files": parse_error_uids[:PARSE_ERROR_SAMPLE_CAP],
        # measured, not merely disclosed -- the count of candidate
        # JS/TS call sites refused because their own call site sits inside
        # a real in-file parameter/destructuring shadow of the bound name.
        # 0 on every corpus with no JS/TS files, by construction.
        "js_shadow_scope_refused": js_shadow_refused,
        # mirrors parse_errors/
        # parse_error_files above -- a JS/TS file this pass could not
        # read (an OSError independently confirmed, never a genuinely
        # empty file, see _collect_js_facts) would otherwise vanish silently,
        # the same "never a file this pass silently contributed nothing
        # from" law already applied to a Python parse failure.
        # js_unreadable_files is the TRUE total; js_unreadable_file_list
        # a sorted, capped sample; the _omitted key only appears once the
        # cap actually bites (same cap-states-its-remainder idiom).
        "js_unreadable_files": len(js_unreadable_uids),
        "js_unreadable_file_list": js_unreadable_uids[:PARSE_ERROR_SAMPLE_CAP],
        # measured, not merely disclosed -- a dynamic import() call whose
        # argument was not a literal string.
        # 0 on every corpus with no JS/TS files, by construction.
        "js_dynamic_import_refused": js_dynamic_import_refused,
        # a member-resolved trace refused for
        # a bounded-depth overrun, a cycle among re-export declarations,
        # or a name reachable through more than one distinct defining
        # module. Never counts a name simply not found anywhere reachable
        # (no chain existed to refuse).
        "js_member_resolve_refused": js_member_resolve_refused,
        # request_sites' own refusal -- a fetch()/axios.<verb>()/
        # requests.<verb>()/httpx.<verb>() call whose path argument was
        # not a literal string, summed across both languages.
        "request_sites_refused": request_sites_refused,
        # event_sites' own refusal -- a channel/type/name argument
        # that was not a literal string, for any of the three enumerated
        # channel systems. JS/TS only, 0 on every corpus with none.
        "event_sites_refused": event_sites_refused,
    }
    # the files whose block comment never closes, as the table plane listed
    # them: the text after such a comment's opener was not read. Present only
    # when there is such a file, so a scan with none carries no key; its
    # sentence rides table_result["blind"] under the same condition.
    if table_result.get("comment_unclosed_files"):
        coverage["comment_unclosed_files"] = table_result["comment_unclosed_files"]
    # the files, each with its lines, where a string that holds code could not
    # be closed and was read as the same form with no hole. Present
    # only when there is such a string; its sentence rides
    # table_result["blind"] under the same condition.
    if table_result.get("string_reader_declined"):
        coverage["string_reader_declined"] = table_result["string_reader_declined"]
    # the files where a string that holds no code never closes, so the text
    # after its opener was blanked, or read as though the form were not there.
    # Present only when there is such a file; its sentence rides
    # table_result["blind"] under the same condition.
    if table_result.get("string_unclosed_files"):
        coverage["string_unclosed_files"] = table_result["string_unclosed_files"]
    # The java exact-evidence tiers' counters: each token is its own
    # flat, additive coverage key, present only when nonzero -- a scan
    # with no such site (every non-java corpus included) carries none of
    # these keys, the same flat home java_import_cross_root_held and
    # js_shadow_scope_refused already live in. Beside them, one shared
    # attribution trio: java_call_counter_samples is the sorted, capped
    # list of caller uids any counter was attributed to,
    # java_call_counter_files the true attributed-file tally (events and
    # files are different units -- one file can trip several counters),
    # and the _omitted key appears only when the cap actually bit,
    # stating exactly what it cut.
    java_call_counters = java_call_cov.get("counters") or {}
    if java_call_counters:
        for token in sorted(java_call_counters):
            coverage[token] = java_call_counters[token]
        counted_files = sorted(java_call_cov.get("files") or ())
        coverage["java_call_counter_samples"] = (
            counted_files[:JAVA_CALL_COUNTER_SAMPLE_CAP])
        coverage["java_call_counter_files"] = len(counted_files)
        if len(counted_files) > JAVA_CALL_COUNTER_SAMPLE_CAP:
            coverage["java_call_counter_samples_omitted"] = (
                len(counted_files) - JAVA_CALL_COUNTER_SAMPLE_CAP)
    # the JavaScript include lane's matches left out for standing in a
    # string's text: a flat coverage key, present only when nonzero, like
    # the counters below
    if import_coverage.get(JS_INCLUDE_IN_STRING_DROPPED):
        coverage[JS_INCLUDE_IN_STRING_DROPPED] = import_coverage[JS_INCLUDE_IN_STRING_DROPPED]
    # the C include lane's cause counters -- each its own flat,
    # additive coverage key, present only when nonzero, the same home
    # java_import_cross_root_held and the java call counters already
    # live in. A scan with no C unit (every corpus in the engine's own
    # goldens included) carries none of these keys and is byte-unchanged.
    # c_angle_include_naming_in_repo rides along with the held count even
    # at zero: the angle sentence's honesty split needs the zero exactly
    # as much as it needs a number, so the key must be there to back it.
    if import_coverage.get(C_ANGLE_HELD):
        coverage[C_ANGLE_HELD] = import_coverage[C_ANGLE_HELD]
        coverage[C_ANGLE_NAMING_IN_REPO] = import_coverage.get(
            C_ANGLE_NAMING_IN_REPO, 0)
    for token in (C_QUOTED_UNRESOLVED, C_QUOTED_UNRESOLVED_ABSENT,
                  C_QUOTED_UNRESOLVED_SYSTEM):
        if import_coverage.get(token):
            coverage[token] = import_coverage[token]
    # the Ruby include lane's cause counters -- the
    # SAME flat, additive, present-only-when-nonzero posture as the C
    # counters just above. rb_require_naming_in_repo rides along with
    # the held count even at zero, the same reason
    # c_angle_include_naming_in_repo does: a reader of the held count
    # alone cannot tell "none of these name anything here" from "the
    # count just was not published."
    if import_coverage.get(RB_REQUIRE_LOADPATH_HELD):
        coverage[RB_REQUIRE_LOADPATH_HELD] = import_coverage[RB_REQUIRE_LOADPATH_HELD]
        coverage[RB_REQUIRE_NAMING_IN_REPO] = import_coverage.get(
            RB_REQUIRE_NAMING_IN_REPO, 0)
    for token in (RB_REQUIRE_RELATIVE_UNRESOLVED,
                  RB_REQUIRE_RELATIVE_UNRESOLVED_ABSENT):
        if import_coverage.get(token):
            coverage[token] = import_coverage[token]
    # the Go import lane's cause counters -- the SAME flat,
    # additive, present-only-when-nonzero posture as the C and Ruby
    # counters above. go_import_naming_in_repo rides along with the
    # external held count even at zero, for the identical reason
    # c_angle_include_naming_in_repo and rb_require_naming_in_repo do: a
    # reader of the held count alone cannot tell "none of these name
    # anything here" from "the count just was not published".
    #
    # COUNTING AND PUBLISHING ARE TWO FACTS, and this block is the second
    # one. The lane writes its tokens into the coverage dict handed to
    # extract_includes_for_file -- per-run by construction, since this
    # module declares no module-level counters -- but nothing carries
    # them out to a reader except a copy here, which every lane has to
    # remember to join. Every lane joins its counts here: without the
    # join, held rows naming go_import_external_held would sit beside
    # no readable count in the published coverage. Tests that read the
    # coverage dict they passed IN cannot see that; only a test through
    # build_edges_artifact can, and tests/test_edges_go_imports.py
    # carries one.
    if import_coverage.get(GO_IMPORT_EXTERNAL_HELD):
        coverage[GO_IMPORT_EXTERNAL_HELD] = import_coverage[
            GO_IMPORT_EXTERNAL_HELD]
        coverage[GO_IMPORT_NAMING_IN_REPO] = import_coverage.get(
            GO_IMPORT_NAMING_IN_REPO, 0)
    for token in (GO_MODULE_UNDECLARED_HELD, GO_IMPORT_INMODULE_ABSENT):
        if import_coverage.get(token):
            coverage[token] = import_coverage[token]
    # THE RUBY CALL CEILING: the same flat, additive,
    # present-only-when-nonzero posture -- rb_call_definer_pool_ambiguous
    # rides along with the distinct-pool count even at zero ambiguous
    # names, the same "the zero is part of the honesty split" reason
    # naming_in_repo carries above (a reader of the ambiguous count alone
    # cannot tell "this pool has none" from "the key was never
    # published").
    if import_coverage.get(RB_CALL_DEFINER_POOL_DISTINCT):
        coverage[RB_CALL_DEFINER_POOL_DISTINCT] = import_coverage[
            RB_CALL_DEFINER_POOL_DISTINCT]
        coverage[RB_CALL_DEFINER_POOL_AMBIGUOUS] = import_coverage.get(
            RB_CALL_DEFINER_POOL_AMBIGUOUS, 0)
    for token in (RB_CALL_SHAPE_UNREACHABLE, RB_CALL_BARE_LOWER_BOUND):
        if import_coverage.get(token):
            coverage[token] = import_coverage[token]
    if len(parse_error_uids) > PARSE_ERROR_SAMPLE_CAP:
        coverage["parse_error_files_omitted"] = (
            len(parse_error_uids) - PARSE_ERROR_SAMPLE_CAP)
    if len(js_unreadable_uids) > PARSE_ERROR_SAMPLE_CAP:
        coverage["js_unreadable_file_list_omitted"] = (
            len(js_unreadable_uids) - PARSE_ERROR_SAMPLE_CAP)
    # Distinguishes "no include grammar for this run's languages" from
    # "the include grammar ran and genuinely read zero" -- a bare
    # includes/references COUNT cannot tell those apart on its own, and
    # `includes: 0` on an all-sh/sql repo (neither language carries an
    # include grammar in this engine) must never read like the includes
    # lane ran clean.
    # True iff the include grammar covers at least one scanned unit's
    # language (lang in _INCLUDE_LANGS) OR the asset-reference lane was
    # actually configured to run (asset_roots non-empty, the same gate
    # extract_references_for_file itself applies) -- absent/False both
    # mean "cannot tell the lane ran," only a literal True means it did.
    include_lane_ran = (
        any(sym.lang_for_ext(Path(f["uid"]).suffix.lower()) in _INCLUDE_LANGS
            for f in files)
        or bool(asset_roots)
    )
    totals = {
        "includes": len(includes), "references": len(references),
        "calls": len(calls), "tables": len(table_result["tables"]),
        "unresolved_includes": sum(1 for e in includes if not e["resolved"]),
        "tables_indexed": len(table_result["table_index"]),
        # a DATA-PLANE count -- never folded into `includes`' own total
        # above.
        "member_resolved": len(member_resolved),
        # three more DATA-PLANE counts, same "never folded into an
        # existing total" posture.
        "request_sites": len(request_sites),
        "event_sites": len(event_sites),
        "component_use_sites": len(component_use_sites),
        # a fourth data-plane count, same "never folded into an existing
        # total" posture.
        "import_binding_targets": len(import_binding_targets),
        "include_lane_ran": include_lane_ran,
    }

    # edges.json carries the per-bound counts and points at the symbols.json
    # holding the lists, rather than a second copy of every excluded path
    if "cpp" in _CALL_LANGS and any(f.get("lang") == "cpp" for f in files):
        for token in CPP_CALL_HELD_TOKENS:
            coverage[token] = CPP_CALL_HELD[token]
    # each lane's drop counters appear, zero included, when the scan holds
    # that lane's files
    present_langs = {f.get("lang") for f in files}
    # a token's language is its prefix; it publishes while that language is
    # both scanned and in the call lane
    coverage.update({token: count for token, count in call_drops.items()
                     if token.split("_", 1)[0] in present_langs & _CALL_LANGS})
    coverage["coverage_bounds"] = (
        counted_coverage_bounds(coverage_bounds)
        if coverage_bounds is not None
        else unknown_coverage_bounds())
    if inventory_sha256 is not None:
        coverage["inventory_sha256"] = inventory_sha256

    # calls_within_file/callers_within_file: sorted top level (by uid) and
    # every inner dict sorted by key -- deterministic output, the same law
    # every other artifact mapping in this module already follows. A file
    # build_call_graph never counted a same-file call for carries no key
    # at all (never an empty dict), per within_file_out's own contract.
    calls_within_file = {
        uid: dict(sorted(names.items()))
        for uid, names in sorted(within_file.get("calls_within_file", {}).items())}
    callers_within_file = {
        uid: {name: dict(sorted(by_enclosing.items()))
              for name, by_enclosing in sorted(names.items())}
        for uid, names in sorted(
            within_file.get("callers_within_file", {}).items())}

    return {
        "v": 1,
        "generated_at": generated_at if generated_at is not None else _now_iso(),
        "instrument": dict(INSTRUMENT),
        "engine": f"ambitgraph {__version__}",
        "config_hash": sym.config_hash(cfg),
        "stale_after_hours": getattr(cfg, "stale_after_hours", 48) or 48,
        "coverage": coverage,
        "inversion_contract": INVERSION_CONTRACT,
        "includes": includes,
        "references": references,
        "calls": calls,
        # per file, how many call sites in that file call one of that
        # SAME file's own module-level definitions (a function or a
        # class), by name -- and, Python only, the innermost enclosing
        # function of each such call site. Never a
        # `calls` row (the self-skip every lane already applies stays),
        # so the file graph and the called_by contract stay self-edge
        # free.
        # uncapped: the count belongs to a named function on the page,
        # and a cap would read as "no use inside this file"
        #
        # THESE TWO ARE THE ONLY ARTIFACT ARRAYS WITH NEITHER A CAP NOR A
        # CAP-STATES-ITS-REMAINDER KEY. Capping them is not free: a cut
        # list here would
        # drop a function's own callers while the page goes on naming the
        # ones it kept, which is the silent-omission state every cap in
        # this artifact carries an `_omitted` key to prevent -- so the cap
        # needs that key designed with it, and the page needs to render
        # the remainder. Their size is one entry per file that calls its
        # own functions, holding one short name per called function: it
        # grows with the corpus and has no runaway term, so they stay
        # uncapped.
        "calls_within_file": calls_within_file,
        # uncapped with it: the page names each calling function beside
        # the count, and a cut list would drop callers without saying so
        "callers_within_file": callers_within_file,
        "tables": table_result["tables"],
        "inbound": inbound,
        "table_index": table_result["table_index"],
        # a SEPARATE top-level array -- NOT in `includes`, NOT counted by
        # compute_inbound (byte-unchanged above), consumed by the unit page
        # in prose and by the path plane, the canvas never paints it.
        "member_resolved": member_resolved,
        # three more SEPARATE top-level arrays -- same posture as
        # member_resolved directly above (raw, unresolved SITE FACTS; the
        # product-side JOIN turns a row here into a MATCHED edge).
        "request_sites": request_sites,
        "event_sites": event_sites,
        "component_use_sites": component_use_sites,
        # a fourth SEPARATE
        # top-level array, same posture -- raw, unresolved per-binding
        # facts; the product-side JOIN (ambit_map/matched.py) is the only
        # consumer, never painted directly.
        "import_binding_targets": import_binding_targets,
        "caps": {"calls_per_unit": edge_calls_cap, "units_capped": units_capped,
                "via_symbols_per_edge": VIA_SYMBOLS_CAP,
                # the same cap-states-its-remainder idiom as
                # calls_per_unit/units_capped above, applied to
                # member_resolved -- see MEMBER_RESOLVED_PER_UNIT_CAP's own
                # comment.
                "member_resolved_per_unit": MEMBER_RESOLVED_PER_UNIT_CAP,
                "member_resolved_units_capped": member_resolved_units_capped},
        "totals": totals,
    }
