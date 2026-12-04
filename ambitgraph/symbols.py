"""The deterministic, zero-LLM extraction layer. No LLM, no network, no API
spend. Called from pipeline.advance() immediately after the inventory
exists and BEFORE the first LLM gate, so results/symbols.json is complete
on a scan that never runs a single agent.

One row per manifest entry (never a re-walk — inherits secret redaction,
binary/minified rejection and the size cap for free), the symbols each file
declares (five grammar tiers: JSP <%! %> Java, .java file scope, JS, Python,
shell, SQL DDL), config-driven family/group classification, and the join
that lets deterministic symbols and LLM-judged units coexist without
re-anchoring a single LLM unit.

The blanking mechanism (length-and-newline-preserving string/comment
blanking) is a single hand-written scan: one pass, one state at a time, with
a string recognized and consumed whole before any comment check runs at a
position inside it.

THE EXTRACTOR CONTRACT: `symbols_for_text(ext, text)` is the one dispatch
point every caller uses, and its contract is that `text` arrives RAW —
dispatch never blanks anything itself, and every extractor's own first
act is to blank the text for its own language (`extract_python_symbols`
opens with `_blank_lang(raw_text, "py")`, and each of the other tiers
does the same under its own tag). This split — dispatch stays blank-free,
every extractor blanks internally — is stated only here, beside the code.
A harness that pre-blanks its own input before calling an extractor
exercises a span blanked twice over, a shape no real caller ever
produces, so whatever it measures on that shape is a defect in the
harness, never in the grammar. Likewise, a language's own admission and
its `_EXTRACTORS` dispatch entry are two separate edits, and completing
one is never evidence the other was done.
"""
import bisect
import ast
import hashlib
import json
import posixpath
import re
from collections import Counter, defaultdict, namedtuple
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from . import __version__
from . import langs
from .explain import count_word     # ambitgraph/explain.py: the package's one word chooser
from ._delimited import Delimited  # one home; langs imports it too (no cycle)
from ._delimited import OPENING_BRACKET_OF

INSTRUMENT = {"name": "ambitgraph.symbols", "version": __version__}

# the symbol kinds the extractors emit for callable definitions; every
# other kind (a type, table, body or binding) is not a function
CALLABLE_KINDS = frozenset({
    "function", "method", "constructor", "func", "fn", "init", "deinit",
    "getter", "setter", "procedure", "sql_function", "subscript"})

# every non-callable kind the extractors emit -- a type, binding, table or
# body, never a function -- so a kind absent from both this set and
# CALLABLE_KINDS is a gap in the classification, not a silent "other"
NON_CALLABLE_KINDS = frozenset({
    "actor", "alias", "class", "const", "enum", "extension", "index",
    "interface", "jsp_scriptlet_body", "let", "macro", "mod", "module",
    "property", "protocol", "record", "requirement", "static", "struct",
    "table", "trait", "trigger", "typedef", "type", "union", "view"})

# NON_CALLABLE_KINDS split in two by one question: does a reader open this
# definition and read it, or only need to know it is here? The first get an
# entry of their own on a file page -- their own words, line and callers; the
# second stay in the compact "also defined here" list. Callable kinds are
# entries by construction and so appear in neither set.
#
# BOTH SETS ARE WRITTEN OUT, though either is the other's complement within
# NON_CALLABLE_KINDS, and they must stay that way: deriving one of them lets a
# kind added above fall to that side unasked, which is the decision this split
# exists to force. The partition is pinned both ways, so a new kind reds until
# it is written on one side or the other.
ENTRY_OBJECT_KINDS = frozenset({
    "actor", "class", "enum", "extension", "interface", "macro", "protocol",
    "record", "struct", "trait", "type", "typedef", "union"})

# the entry kinds that declare no type: a macro is opened on a file page as
# an entry, but it defines code, not a type, so a reader of type declarations
# leaves it out
NON_TYPE_ENTRY_KINDS = frozenset({"macro"})

# named but not opened: database objects, bindings with no body (a constant or
# a static among them), members listed under their owner, and a module --
# which on a file page is usually the file itself, so an entry for it would
# read as the page containing itself
COMPACT_ONLY_KINDS = frozenset({
    "alias", "const", "index", "jsp_scriptlet_body", "let", "mod", "module",
    "property", "requirement", "static", "table", "trigger", "view"})

# every field the extractors record on a symbol row, across all arms. Five are
# on every row; the others are written only where their condition holds --
# `scope` by the Python arm alone, `receiver` on a Go method whose receiver
# resolves to an owner and on a Rust impl's method, `truncated` where a
# signature outruns the line bound it is read under, and three by the Rust arm
# alone: `trait` on a trait's method or a trait impl's, `variants_held` (the
# count of variants held, not drawn) on an enum, and `gates` (the cfg
# attributes the item sits under) where it has any. Declared here so a
# consumer can enumerate the row rather than discover it, which the screen's
# projection needs: the screen names the fields
# it copies off a symbol, so a field recorded here and unnamed there is dropped
# in silence -- nothing fails, the page simply never shows it.
#
# A field added to ANY arm belongs in this set in the same change, INCLUDING one
# written only on a branch. This set is pinned from two populations because one
# cannot do it: against the SOURCE's own write sites, which is the authority and
# sees the conditional writes, and against what the arms emit for real inputs,
# which catches a field declared here that nothing produces. A declaration
# checked only against specimens can stay green while a conditional field
# reaches the artifact undeclared, which is why the source pin is the authority.
#
# `scope` is the Python arm's alone because it is the only arm that EMITS one;
# other arms walk scopes without recording the result.
# THE ORDER IS PART OF THE DECLARATION, AND IT IS THE ORDER THE ARMS EMIT.
# A reader meets a row's fields identity first (name, kind, signature), then
# position (line), then detail (doc, visibility), then the ones an arm records
# only where it has one (scope, receiver, truncated, trait, variants_held,
# gates). That is the sequence the extractors already build their row literals
# in -- pinned, for the Ruby arm against the Python and C arms, by
# tests/test_symbol_row_fields.py's siblings in tests/test_symbols_ruby.py --
# so this declares what the code does rather than imposing a second opinion on
# it. The Rust arm writes `receiver` and `trait` beside the kind, where its fold
# key reads them, and `gates` last, when the row is emitted; the page renders
# every row in this declaration's order whatever order an arm built it in.
#
# A TUPLE, NOT A SET, AND THAT IS THE WHOLE POINT. A set answers "which fields
# exist" and cannot answer "in what order they render"; iterating one walks the
# names in HASH ORDER, which varies between processes and would cost this page
# its byte-identity across hash seeds. Consumers may iterate this directly.
#
# What a tuple permits and a set does not is the SAME NAME TWICE, which would
# build a correct row -- a repeated dict key overwrites -- while making this
# sequence's length exceed the fields the page can show. That is pinned by
# tests/test_symbol_row_fields.py's no-duplicates arm rather than prevented by
# the container, deliberately: a set would have swallowed a duplicate in
# silence, and a guard that reports beats a container that hides.
SYMBOL_ROW_FIELDS = (
    "name", "kind", "signature", "line", "doc", "visibility",
    "scope", "receiver", "truncated", "trait", "variants_held", "gates")

# the reserved-family-name rule (a family may not be 'none'/'unknown'/
# 'singletons') is enforced once, at config load time -- see
# config.py's _validate_families, which is the single source of truth so
# ScanConfig.load and the scan can never disagree about the closed set.

_JAVA_KEYWORD_RETURNS = {
    "return", "new", "throw", "if", "for", "while", "switch",
    "catch", "do", "try", "else", "case", "break", "continue",
    # "record" is a restricted type identifier in modern Java, never a
    # real return type -- without this, a compact record header
    # (`public record Point(int x, int y) {`) reads `record` as the
    # return type and `Point` as a method name, minting a phantom
    # method symbol beside the real kind "record" entry the class
    # grammar emits for the same header (see _JAVA_CLASS_DECL below).
    "record",
}

# ---------------------------------------------------------------------
# The per-sentence language tag. A disclosure that names a language is a
# true statement only about a run that holds a unit of that language; a
# disclosure that names none is true about every run. `langs` carries the
# `lang` tags one sentence is about -- empty means universal -- so a
# renderer keeps a sentence when it is universal or its tags meet the
# run's own languages, and needs no word-sniffing of the prose.
#
# str is the base on purpose: every other reader of these sentences --
# the artifact's json, a join into a rendered note, an equality check, a
# substring anchor -- sees the plain text and needs to know nothing about
# the tag. A plain str entry is therefore a universal sentence, which is
# exactly what `getattr(s, "langs", frozenset())` reads it as.
# ---------------------------------------------------------------------
class BlindSentence(str):
    """A blind sentence carrying the `lang` tags it is about. Empty langs
    (and any plain str) means the sentence holds for every run."""

    def __new__(cls, text, langs=()):
        obj = super().__new__(cls, text)
        obj.langs = frozenset(langs)
        return obj


# ---------------------------------------------------------------------
# coverage.blind — static capability disclosures about the instrument
# itself, not data-dependent: always present, regardless of what the
# scanned tree happens to contain.
# ---------------------------------------------------------------------
BLIND_SENTENCES = [
    BlindSentence(
        "Java declarations inside JSP scriptlet blocks (<% %>) are not read — "
        "only <%! %> declaration blocks, which are the only place a JSP may "
        "declare a method.",
        langs=frozenset({"jsp", "jspf", "java"})),
    # This sentence states two misses besides the unparenthesized arrow --
    # an arrow assigned to window./this./any other object property path,
    # and a class EXPRESSION assigned to a variable, both read as nothing
    # (no tier's grammar matches either shape).
    "A single-parameter arrow function written without parentheses "
    "(`const f = x => x`) is not read — only the parenthesized-parameter "
    "form (`const f = (x) => x`) is. An arrow function assigned to "
    "`window.`/`this.`/any other object property path (`window.foo = "
    "(x) => x`, `this.foo = (x) => x`, `obj.foo = (x) => x`) is not read "
    "either — only a bare `const`/`let`/`var`/class-field assignment is. "
    "A class EXPRESSION assigned to a variable (`const Foo = class Bar "
    "{}`) is not read as a class — only a `class NAME { }` DECLARATION is.",
    "A class member hidden behind a same-line decorator (`@Get() foo() "
    "{}`) or a computed member name (`[key]() {}`) is not read.",
    # Not every namespace/module block is unread: a PLAIN
    # `export namespace Widgets { ... }` (a real, repo-defined grouping, not a
    # third-party shape) is read like any other code. The rule: only an
    # AMBIENT block -- one written WITH `declare` -- is ever masked.
    "A `declare namespace X { }`, `declare module \"...\" { }`, or "
    "`declare global { }` block's body is not read at all — these three "
    "ambient forms describe a third-party package's shape or an "
    "augmentation of the GLOBAL scope, never a symbol this repo defines "
    "itself; none of the three block's own names are extracted either. "
    "A PLAIN `namespace X { }` or `module X { }` block — the SAME "
    "keyword with no `declare` — is NOT ambient: it is a real grouping "
    "this repo defines itself, so its members ARE read normally by "
    "every other tier (only the namespace/module's own name stays "
    "unextracted, same as always — no tier's grammar treats "
    "\"namespace\"/\"module\" as a declaration keyword). `module Foo { "
    "}` (bare, no `declare`) is decided identically to bare `namespace "
    "Foo { }` for consistency.",
    # The .d.ts rule -- a SEPARATE ambient source from the three `declare`
    # forms above.
    "Every top-level declaration in a `.d.ts` file is treated as ambient "
    "and never emitted, whether or not it is individually wrapped in "
    "`declare` — this mirrors TypeScript's own rule that a script-mode "
    "`.d.ts` file's whole top level IS the global ambient scope (a bare "
    "`interface Window { ... }` at the top of a `.d.ts` file augments "
    "the real global `Window` with no `declare global` wrapper needed). "
    "This module does not distinguish a `.d.ts` "
    "file that itself has top-level `import`/`export` statements (where "
    "TypeScript's own rule is more nuanced) — every `.d.ts` file is "
    "treated the same, a deliberately simpler rule than TypeScript's own.",
    "The properties and method signatures listed inside a TypeScript "
    "`interface` or `type` body are not read as symbols — only the "
    "interface/type declaration itself (its name, kind, and line) is.",
    # The name-keyed dedup merges every overload signature to ONE symbol,
    # and the survivor is the match that HAS A BODY -- the implementation,
    # never a bodyless signature (see extract_js_symbols' handle()).
    "A TypeScript function overload set (multiple bodyless signatures "
    "sharing one name before the real implementation) merges to ONE "
    "symbol, at the IMPLEMENTATION's line — never the first bodyless "
    "signature, and never one symbol per overload line.",
    "Python defs nested inside functions or class bodies are not read in v1.",
    "A symbol whose name is built at runtime is invisible to static reading.",
    # This over-read is stated here so it reaches the sentence list that
    # ships with the artifact (codelib export's coverage.blind).
    "A class-field arrow assignment (`handleClick = () => {}`, no let/"
    "const/var) is read wherever it appears in a file — module scope or "
    "inside any function, not only inside a class body — because this "
    "module has no class-body boundary detector; this is an honest "
    "OVER-read (a real arrow-function assignment is always reported), "
    "never a silent miss.",
    # An anonymous class has no name to declare, and the reserved word
    # following "class"/"extends" in that shape is never mistaken for one.
    # The class having no NAME symbol does not blind its MEMBERS --
    # _JS_CLASS_MEMBER runs independently of _JS_CLASS_DECL, so a real
    # method/constructor inside an anonymous class body still emits,
    # orphaned (no class symbol to attach to).
    "An anonymous class expression or export (`class extends Base {}`, "
    "`export default class {}`) is not read as a class symbol — no name "
    "exists to declare. Its MEMBERS still emit as their own symbols "
    "(kind `method`/`getter`/`setter`), orphaned — with no accompanying "
    "class symbol to attach to — because the member tier runs "
    "independently of the class-name tier.",
    # A class member or arrow-function assignment whose parameter list runs
    # past the 8-line signature window is skipped OUTRIGHT (fail toward
    # miss) rather than guessed from text past that window, which would be
    # misread as class members.
    "A class member or arrow-function assignment whose parameter list "
    "spans more than 8 lines before its own closing parenthesis is "
    "skipped entirely, never guessed from a partial capture — the "
    "function/method-declaration tiers instead emit a "
    "signature capped at 8 lines and marked `truncated: true`.",
    # The two discriminators (which keep _JS_OBJ_PROP_ARROW from
    # misreading a TS type position as a real property) have their own
    # cost -- a real VALUE can sit in either shape they reject.
    "A colon-triggered property-arrow match (`name: (...) => ...`) whose "
    "nearest enclosing delimiter is `(` — a parameter list — is always "
    "rejected as a type position, with no exception: even a real "
    "parameter DEFAULT value that happens to be an arrow function is "
    "missed this way, because that check runs before any check for a "
    "real `=` value ever could. A "
    "member terminated by `;` inside `{}` with NO real `=` value before "
    "that `;` is also always rejected — the one exception is "
    "a real `=` value between the type's own arrow and the terminator.",
    "A colon-triggered property-arrow member that does not sit alone at "
    "the start of its own line — e.g. crammed onto one line inside a "
    "call site, `mount({ onClick: () => {}, onHover: () => {} })` — is "
    "not read: every arrow-tier regex in this module is line-anchored "
    "(`^[ \\t]*NAME...`), so only a property written one-per-line is "
    "ever seen.",
    # The `type NAME`-without-`=` fail-toward-miss guard, disclosed here.
    "A `type NAME` match not immediately followed by `=` — after skipping "
    "an optional generic `<...>` parameter list — is discarded outright, "
    "never read as a type alias: TypeScript's own grammar guarantees a "
    "real type alias always carries `=` (`type X = ...` is the only "
    "legal form), so this is what makes a multi-line type-only import/"
    "export SPECIFIER (`type Heading,` alone on its own line inside "
    "`import { ..., type Heading } from \"./heading\";`) correctly "
    "invisible.",
    # The Java declaration grammar's own real gaps. Each sentence below
    # names exactly one gap, independently of every other, so any one of
    # them can be removed cleanly, on its own, when the grammar reads
    # that shape.
    BlindSentence(
        "A Java class whose modifiers are written on their own line above "
        "the `class` keyword — a `public` line, then `class Foo {` on the "
        "next — is read with `package` visibility, never the real one: the "
        "declaration grammar is line-local, so it only captures a modifier "
        "written on the SAME line as `class`.",
        langs=frozenset({"jsp", "jspf", "java"})),
    BlindSentence(
        "A Java method declared inside an ANONYMOUS class body (`new "
        "Runnable() { ... }`) with none of `public`/`private`/`protected`/"
        "`static` is not read — the declaration grammar admits a "
        "modifier-less method at a NAMED type body's immediate depth only, "
        "and an anonymous body is never a named span; a method there "
        "carrying one of those four modifiers IS read like any other "
        "method, orphaned, with no class symbol for it to attach to.",
        langs=frozenset({"jsp", "jspf", "java"})),
    BlindSentence(
        "A Java annotation-type declaration (`@interface Marker`) is not "
        "read as a type declaration — the type grammar's kind alternation "
        "is `class`/`interface`/`enum`/`record`, and the leading `@` never "
        "matches it — and an element written with none of `public`/"
        "`private`/`protected`/`static` (`int value() default 3;`, or "
        "`abstract int value();`) inside its body is not read as a member "
        "either, so a file holding only an annotation type written that "
        "way contributes no symbols at all; an element carrying one of "
        "those four modifiers IS read like any other method, orphaned, "
        "with no annotation-type symbol for it to attach to.",
        langs=frozenset({"jsp", "jspf", "java"})),
    BlindSentence(
        "A Java declaration with an annotation ANYWHERE on the declaration "
        "line — before the modifiers (`@Override public void run() { ... }`) "
        "or between a modifier and the return type (`public @ResponseBody "
        "Vets list()`, the annotation-between-modifier-and-return-type form) "
        "— is not read: the method, constructor and type-declaration "
        "grammars are all line-anchored and none can span an annotation, so "
        "the whole declaration is invisible, never mis-read; when the "
        "invisible declaration is a type header (`@Deprecated public class "
        "Legacy {`), its body is no longer a named span either, so the "
        "members and constructors written with none of `public`/`private`/"
        "`protected`/`static` inside it go unread too, while a member there "
        "carrying one of those four modifiers is still read, orphaned.",
        langs=frozenset({"jsp", "jspf", "java"})),
    # The C grammar's own gaps. Each names ONE shape and, where the shape
    # is SEEN but deliberately not read, the coverage token its number
    # lives under -- classes and token names here, never a corpus count
    # (the same discipline edges.py's own sentences follow). The three
    # macro sentences are separate on purpose: they are three different
    # facts about the preprocessor, and any one of them can retire alone.
    BlindSentence(
        "A C `#define` is never read as a symbol — the names a macro "
        "introduces belong to the preprocessor, not to the declarations "
        "this grammar reads.",
        langs=frozenset({"c", "cpp"})),
    BlindSentence(
        "A function that a macro DEFINES is not read at all: a column-0 "
        "macro invocation carrying no body brace is seen, held and counted "
        "under `c_macro_invocations_held`, never expanded to reach the "
        "definition written inside the macro.",
        langs=frozenset({"c", "cpp"})),
    BlindSentence(
        "Conditional and macro-body text is read exactly as written, never "
        "expanded and never evaluated. Both arms of an `#if`/`#ifdef` are "
        "live text here, so a function defined once per platform branch "
        "appears once per branch on this page, each site at its own line; "
        "and a call written through a macro is not seen as a call at all.",
        langs=frozenset({"c", "cpp"})),
    BlindSentence(
        "A K&R-style C definition — `name(a, b)` followed by its parameter "
        "declarations and only then the body brace — is not read as a "
        "function: the body brace is looked for on the definition line or "
        "the next non-blank line only, and a K&R header has it on neither.",
        langs=frozenset({"c"})),
    BlindSentence(
        "A C definition is read at column 0 and brace depth 0 only. One "
        "written indented — the shape a generated lexer's buffer API takes "
        "— is seen, held and counted under `c_indented_definitions_held`, "
        "never read as a symbol.",
        langs=frozenset({"c"})),
    BlindSentence(
        "A bodied `struct`/`union`/`enum` with no tag and no enclosing "
        "`typedef` is not a symbol — it declares no name a reader could "
        "refer to — and the omission is counted under "
        "`c_anonymous_type_bodies`.",
        langs=frozenset({"c", "cpp"})),
    BlindSentence(
        # Worded for both C and C++, and this one carries weight the others
        # do not: `cpp_declarations_held` has no sentence of its own, so
        # this is that counter's ONLY disclosure path. A C-only wording
        # would put "Only C definitions" on a C++ page; naming the C++
        # counter here is what gives that counter its disclosure.
        "Only definitions are read, never declarations: a prototype ends "
        "in `;` and mints nothing, so where a file holds only declarations "
        "no function symbols are shown for it — the functions it names are "
        "read at the file that DEFINES them instead. C++ additionally "
        "counts each declaration it held, under `cpp_declarations_held`.",
        langs=frozenset({"c", "cpp"})),
    # The Ruby grammar's own two STRUCTURAL gaps -- true of the
    # instrument on every scan, never data-dependent (no counter anywhere
    # tracks a heredoc body or a percent literal seen), so both are
    # static entries here rather than built per scan, the same shape as
    # the C grammar's own seven static gaps above. The per-scan Ruby
    # facts (a real count attached) are built by rb_symbol_blind_
    # sentences, below extract_ruby_symbols, and registered separately in
    # ambitgraph.codelib._declared_blind_langs -- see that function's own
    # comment for why a per-scan sentence cannot live in this list.
    BlindSentence(
        "A Ruby heredoc body, from its opener line through its terminator "
        "line, is blanked to plain text before this grammar ever runs — a "
        "def, class, or module line written inside one is invisible here, "
        "never misread, because the span never reaches this grammar as "
        "code.",
        langs=frozenset({"rb"})),
    BlindSentence(
        "A Ruby percent literal (%w, %i, %q, %Q, %r, and their "
        "bracket-delimited forms) that spans more than one line is not "
        "recognized as a literal at all: this grammar has no opener or "
        "terminator model for it, so its content is scanned as ordinary "
        "code, and a line inside it that happens to read exactly like a "
        "def or a class or module header can be misread as one.",
        langs=frozenset({"rb"})),
    # Every C++ sentence below is CHECKED AGAINST A MEASUREMENT, not
    # against the code's intent: each names a counter this grammar
    # increments, and a harness runs one fixture per sentence, asserting
    # that the counter it names exists, actually fires, and that the
    # sentence's own claim holds when read against a run.
    # A disclosure that is merely plausible is worse than none -- it is a
    # claim the reader cannot check.
    #
    # THE SCOPE SENTENCE IS THE REASON C's OWN COULD NOT SIMPLY BE WIDENED.
    # C discloses "read at column 0 and brace depth 0 only"; C++ reads
    # inside namespace and class bodies at any indent, so tagging C's
    # sentence with `cpp` would tell a C++ reader the opposite of what this
    # grammar does. Measured: `namespace shapes { int helper(...) {...} }`
    # -> the C grammar mints nothing, this one mints `shapes::helper`.
    BlindSentence(
        "A C++ definition is read inside namespace and class bodies at any "
        "indent, not at column 0 alone — the scope stack names each one by "
        "the frames enclosing it, so `shapes::Widget::area` is read where "
        "it is written. What is NOT read is a definition inside a function "
        "body: a class declared local to a function has its members held "
        "and counted under `cpp_local_class_members_held`, because nothing "
        "outside that function can refer to them.",
        langs=frozenset({"cpp"})),
    BlindSentence(
        "A pure virtual declaration (`= 0`) mints no symbol — the `= 0` is "
        "a specifier on a DECLARATION, not a definition, so there is no "
        "body to read and the omission is counted under "
        "`cpp_pure_virtual_held`. The overriding definitions in derived "
        "classes are read where they are written.",
        langs=frozenset({"cpp"})),
    BlindSentence(
        "Overloads — two definitions of one name differing only in their "
        "parameters — are both read and both shown, each with its own "
        "signature. What is not read is WHICH ONE A CALL REACHES: the "
        "definer pool keys on the qualified name alone, so a bare "
        "`parse(x)` binds to the file that defines `parse` and never to a "
        "particular overload. Repeats are counted under "
        "`cpp_overloads_collapsed` — what collapses is the pool entry, not "
        "the rows.",
        langs=frozenset({"cpp"})),
    BlindSentence(
        "A template's parameterization is not read: `SkipList<Key, "
        "Comparator>::Iterator::Seek` is shown under the elided name "
        "`SkipList::Iterator::Seek`, so two instantiations of one template "
        "are one row, and the blindness is counted under "
        "`cpp_template_parameterization_blind`. Eliding is deliberate — the "
        "alternative, reading the angle-bracket text as part of the name, "
        "can collide a template member with a real, different class of the "
        "same name.",
        langs=frozenset({"cpp"})),
    BlindSentence(
        "A `friend` definition written inside a class body is not read as a "
        "member of it — a friend is not a member, and the definition "
        "belongs to the enclosing namespace rather than to the class that "
        "grants it access. It is counted under "
        "`cpp_friend_definitions_held`.",
        langs=frozenset({"cpp"})),
    BlindSentence(
        "A constructor's member initializer list mints no symbols — "
        "`: comparator_(c), refs_(0)` names member VARIABLES being "
        "initialised, not functions being defined, and each entry is "
        "counted under `cpp_ctor_initializer_entries_held`. The last entry "
        "carries the body brace, which is why, without this refusal, they "
        "would read as definitions.",
        langs=frozenset({"cpp"})),
    BlindSentence(
        "A bare call is bound only to a free function — one written "
        "unqualified, or one at namespace scope when the calling file "
        "exhibits exactly that one namespace. A CLASS MEMBER is never "
        "bound: the call sites this grammar reads carry no receiver and no "
        "qualifier, so binding `parse(x)` to `Widget::parse` because it is "
        "the only match would be uniqueness standing in for position. Most "
        "C++ functions are members, so members held this way are counted "
        "under `cpp_member_definer_no_position_evidence` and the count "
        "belongs beside the edge total, not beneath it.",
        langs=frozenset({"cpp"})),
    BlindSentence(
        "A bare call in a file that spans more than one namespace is not "
        "bound at all — the call sites this grammar reads carry a line but "
        "no enclosing frame, so a file's namespace can stand in for a call "
        "SITE's only while the file exhibits exactly one. Files holding "
        "two, and files mixing a namespace with any file-scope definition, "
        "are counted under `cpp_caller_file_multi_namespace`.",
        langs=frozenset({"cpp"})),
    BlindSentence(
        "A bare call is also held when the evidence is AMBIGUOUS rather "
        "than absent: when the caller's own namespace holds two or more "
        "definitions of the name (`cpp_namespace_definer_ambiguous`), when "
        "the only definition sits in a different namespace from the "
        "caller's (`cpp_namespace_definer_out_of_scope`), and when an "
        "unqualified definition and a namespace-scope one disagree about "
        "which file the call reaches (`cpp_call_ambiguous_across_tiers`). "
        "Each is counted rather than guessed at — a name that could mean "
        "two things is not evidence for either.",
        langs=frozenset({"cpp"})),
    BlindSentence(
        "When NEITHER grammar reads a symbol from a `.h` file there is "
        "nothing to diverge about, so its language is not decided by "
        "comparing them — it is decided by the C++-only constructs the "
        "file itself shows: a namespace, a template, a class head, an "
        "access specifier, a qualified name. Those files are counted "
        "under `cpp_header_no_symbol_evidence`, and their verdicts under "
        "`cpp_header_cpp_by_constructs` and `cpp_header_c_by_constructs`. "
        "Deciding such a file by the ABSENCE of rows would make a C++ "
        "header this grammar could not read indistinguishable from a C "
        "one — an extraction failure reported to you as a language.",
        langs=frozenset({"cpp"})),
    BlindSentence(
        "A `.h` header is read as C++ only when the C++ grammar reads "
        "strictly MORE of it than the C grammar does — the two are run "
        "over the same text and only added rows license the C++ reading, "
        "so a header that is genuinely C keeps the C reading and is counted "
        "under `cpp_headers_kept_as_c`. A header where the C++ grammar "
        "would LOSE a row the C grammar reads keeps C too, counted under "
        "`cpp_header_not_a_superset`, and an error from either grammar is "
        "counted under `cpp_header_classify_refused` — an error is never "
        "read as evidence of a language.",
        langs=frozenset({"cpp"})),
    # THE REFUSAL, and why it is not "test macros": the rule keys on
    # DEFINITION POSITION, and a thread-safety annotation macro
    # (EXCLUSIVE_LOCKS_REQUIRED) is caught by the same three conjuncts. A
    # sentence saying "test macros" would be a narrower claim than the code
    # makes, which is the disclosure-inflation error pointing the other way.
    BlindSentence(
        "A macro invocation written where a definition would go — "
        "`TEST_F(SuiteName, CaseName) { ... }`, "
        "`TEST_CASE(\"name\", \"[tag]\") { ... }`, a thread-safety "
        "annotation on its own line — is refused rather than read, and "
        "counted under `cpp_macro_definitions_refused`. The names such a "
        "macro expands to are written inside the macro, not on the line, so "
        "reading the line gives you the macro's own name and never the "
        "definition's — a library's whole test suite would otherwise arrive "
        "as functions called `TEST_F`. A definition whose name merely LOOKS "
        "like a macro is still read: an all-caps name preceded by a return "
        "type, and a constructor of an all-caps class, are both definitions "
        "and both kept.",
        langs=frozenset({"cpp"})),
    # DISCLOSURE ONLY -- the gap is stated and counted, not fixed. The
    # sentence carries NO PERCENTAGE: a share depends on the corpus and moves
    # with every change to the refusals beside it (the macro refusal
    # disclosed above removes phantom rows), so a number written here would
    # go false.
    BlindSentence(
        "A namespace opened by a macro rather than by the `namespace` "
        "keyword — `MYLIB_NAMESPACE_BEGIN`, `BEGIN_MYLIB_NAMESPACE` — opens "
        "no frame, so every symbol written inside it is read WITHOUT its "
        "namespace and the name shown is not the name a caller would type. "
        "Those lines are counted under `cpp_namespace_macro_lines_held`. "
        "The count is of LINES SEEN, not of namespaces missed: what a "
        "macro expands to is not on the line, so this grammar can tell you "
        "it found one and never how many names it cost you.",
        langs=frozenset({"cpp"})),
    # DISCLOSURE ONLY. The closing clause points at the no-tag sentence
    # this grammar shares with C rather than restating it: an untagged
    # `enum { }` is a DIFFERENT omission already disclosed there, and two
    # sentences over one shape read as two blindnesses.
    BlindSentence(
        "An enumeration type is not read — neither `enum class Colour {` "
        "nor a plain `enum Colour {` mints a symbol, because the tag "
        "grammar's kinds are `class`, `struct` and `union` only — and its "
        "enumerators are not read either. The types seen are counted "
        "under `cpp_enum_types_held`. An untagged `enum { ... }` is a "
        "different omission, already disclosed by the no-tag sentence this "
        "grammar shares with C.",
        langs=frozenset({"cpp"})),
]

# coverage.parsed — the static list of globs the instrument knows a grammar
# for. Extensions -> language tag.
#
# Derived from ambitgraph.langs's declared per-language naming_exts
# rather than a hand literal -- every LangSpec's naming_exts, flattened
# to ext -> tag.
_LANG_FOR_EXT = {
    ext: spec.tag for spec in langs.LANGS for ext in sorted(spec.naming_exts)
}
PARSED_GLOBS = sorted(f"*{ext}" for ext in _LANG_FOR_EXT)

# Same cap-states-its-remainder idiom as edges.py's PARSE_ERROR_SAMPLE_CAP /
# AMBIGUOUS_SAMPLE_CAP -- the sample of uids whose gate classification was
# refused (classify_access_gate's has_grammar clause) never grows the
# artifact unbounded on a large mixed-language repo.
GATE_SKIPPED_NO_GRAMMAR_SAMPLE_CAP = 20


def lang_for_ext(ext: str) -> str | None:
    return _LANG_FOR_EXT.get(ext.lower())


# ===========================================================================
# The blanking mechanism
# ===========================================================================

def _blank_span(span: str) -> str:
    """Every character becomes a space EXCEPT an embedded newline, which is
    kept -- so a line number computed on the blanked text still maps to the
    original file (the span keeps its length and its newline count)."""
    return "".join(c if c == "\n" else " " for c in span)


# Ruby-style heredoc openers (opt-in via blank()'s `heredocs=` parameter --
# see that function's docstring). An opener is `<<` followed by an
# optional `~`/`-` indent-mode marker, an optional single/double quote,
# and an identifier. The identifier is the ordinary [A-Za-z_][A-Za-z0-9_]*
# shape UNLESS the opener is completely bare (no `~`/`-`, no quotes) --
# that bare form is indistinguishable on sight from the `<<` left-shift
# operator, so it is only recognized when the identifier is ALL-CAPS
# ([A-Z_][A-Z0-9_]*), which is enough to tell `x = <<RAW` apart from
# `a << b` without misreading either one.
_HEREDOC_ID_RX = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_HEREDOC_ID_CAPS_RX = re.compile(r"[A-Z_][A-Z0-9_]*")


def _match_heredoc_opener(text: str, i: int):
    """text[i:i+2] is already known to be '<<'. Try to match one of the
    nine opener shapes starting at i; return (end, tag, indent_allowed)
    on success -- `end` is the index just past the whole opener token, so
    the caller can jump straight there without the scan ever visiting the
    positions in between one at a time (an embedded quote in `~'ID'` must
    never be reached by the ordinary string-literal branch) -- or None if
    this is not a recognized opener (an ordinary `<<` shift operator,
    most commonly)."""
    n = len(text)
    j = i + 2
    prefix = text[j] if j < n and text[j] in "~-" else None
    if prefix:
        j += 1
    quote = text[j] if j < n and text[j] in "\"'" else None
    if quote:
        j += 1
    id_rx = _HEREDOC_ID_RX if (prefix or quote) else _HEREDOC_ID_CAPS_RX
    m = id_rx.match(text, j)
    if not m:
        return None
    end = m.end()
    if quote:
        if end >= n or text[end] != quote:
            return None
        end += 1
    return end, m.group(0), prefix in ("~", "-")


def _find_heredoc_terminator_end(text: str, start: int, tag: str,
                                 indent_allowed: bool):
    """From `start` (the first character of the heredoc body), scan whole
    lines looking for the terminator. Returns the index just past the
    terminator line's own newline (or end-of-text if the terminator is
    the file's last line), or None if EOF is reached with no match -- the
    caller blanks to end of file in that case rather than raising."""
    n = len(text)
    pos = start
    while pos <= n:
        nl = text.find("\n", pos)
        line_end = nl if nl != -1 else n
        line = text[pos:line_end]
        matched = (line.strip() == tag) if indent_allowed else (line == tag)
        if matched:
            return (nl + 1) if nl != -1 else n
        if nl == -1:
            return None
        pos = nl + 1
    return None


def _skip_quote(text, i):
    """An ordinary escape-aware quoted span inside a hole. -> (index past it,
    whether its closing quote was met). Fails closed at a raw newline,
    matching the fail-closed newline rule the single-char string branch
    already lives by: the span then ends at the newline, unclosed."""
    n, q, j = len(text), text[i], i + 1
    while j < n:
        if text[j] == "\\" and j + 1 < n:
            j += 2
            continue
        if text[j] == q:
            return j + 1, True
        if text[j] == "\n":
            return j, False
        j += 1
    return n, False


# The comment forms blank() was called with, as the hole walk reads them:
# `line` the line-comment markers, `block` the (opener, closer) pairs, `nested`
# whether a block comment nests.
_CommentForms = namedtuple("_CommentForms", "line block nested")
_NO_COMMENT_FORMS = _CommentForms((), (), False)

# What the delimited-span walk measured at one position: `body` the index
# just past the opener, `closer_start` and `end` the closer's two ends (equal
# when the span never closed), `strict_unterminated` whether it never closed
# under a spec that asked to be told, `spec` the Delimited that matched,
# `comment_spans` the (start, end) pairs of the comments inside its holes,
# `hole_spans` the (start, end) pairs of its own holes' code, between each
# hole's opener and closer, and `hole_parts` the (start, end, part) of each
# thing the walk met directly in those holes, in order: `part` is "comment",
# "string", "unclosed string" (a quoted string ended by its line's end), or
# the _DelimitedSpan of a span nested there, which carries its own parts. The
# three lists are empty for a span that never closed.
_DelimitedSpan = namedtuple(
    "_DelimitedSpan",
    "body closer_start end strict_unterminated spec comment_spans hole_spans hole_parts")


def _hole_marker_at(text, j, d):
    """Return the marker of d's hole that opens at j, or "" when none does.
    Logic: a spec gives one marker as a string or several as a tuple, tried in
    order; a hole steps past the length of the marker that matched.

    @param text: the source text (str)
    @param j: the index a hole may open at (int)
    @param d: the spec of the span the hole stands in (Delimited)
    @return: the matching marker, or "" (str)
    """
    if isinstance(d.hole_open, str):
        return d.hole_open if d.hole_open and text.startswith(d.hole_open, j) else ""
    return next((marker for marker in d.hole_open if text.startswith(marker, j)), "")


# How deep spans may stand inside one another's holes. A span opened past
# this depth is handed back unclosed, so the spans around it decline: a text
# nested without end is read as it is with no hole, never walked until the
# interpreter's stack gives out. The walk spends three frames a level, so two
# hundred levels reach about six hundred of the interpreter's default limit of
# a thousand, leaving the rest for the callers above it.
_DELIMITED_MAX_DEPTH = 200


def _closer_at_run_end(text: str, j: int, closer: str) -> int:
    """Return where the closer found at `j` starts, for a form whose closer ends a run.
    Logic: the closer is one character repeated; while that character goes on
    after it, the run is longer than the closer, its first characters are
    text, and the closer is its last characters.

    @param text: the source text (str)
    @param j: the index the closer was found at (int)
    @param closer: the span's closing text (str)
    @return: the index of the closer's first character (int)
    """
    run_end = j + len(closer)   # the index just past the run so far
    while run_end < len(text) and text[run_end] == closer[-1]:
        run_end += 1
    return run_end - len(closer)


def _skip_hole(text, i, d, all_specs, comment_forms, comment_spans, nesting,
               hole_parts=None):
    """Return the index just past the closer of the hole that opens at `i`.
    Logic: a hole holds CODE. A string literal inside it is consumed with the
    same spec set, recursively, so its quotes are never taken for the
    enclosing span's closer and no second implementation appears. A bracket
    of the kind that closes the hole opens a pair of its own, counted so that
    pair's closing bracket does not end the hole. A comment is read with the
    caller's own comment forms: what it holds ends nothing, and its span is
    recorded so a view that keeps the enclosing span can blank it. A span
    inside the hole that never closes means the hole never closes either, and
    so does a hole quote its line ends first when the form declares
    `strict_hole_quotes`. A single-line form's hole stops at its line's end
    unless the form declares `hole_crosses_lines`. Each comment, quoted
    string and span met directly in the hole is also recorded as a part, for
    a view that keeps the hole's code. No call site inside a hole is seen:
    the code view blanks a hole with its span.

    @param text: the source text (str)
    @param i: the index of the hole's opener (int)
    @param d: the spec of the span the hole stands in (Delimited)
    @param all_specs: the spec set in force, read for a literal inside the
           hole unless `d` names a set of its own (tuple of Delimited)
    @param comment_forms: the caller's comment forms (_CommentForms)
    @param comment_spans: the (start, end) pairs of the comments found so
           far, appended to in ascending order (list)
    @param nesting: how many spans enclose the one this hole stands in (int)
    @param hole_parts: the list each part met directly in this hole is
           appended to as (start, end, part) -- see _DelimitedSpan -- or None
           to keep none (list or None)
    @return: the index just past the hole's closer; the newline's index when
             a single-line form's hole reaches the end of its line; len(text)
             when the hole, a comment in it, a span in it or a strict hole
             quote never closes (int)
    """
    nested = d.hole_nested or all_specs
    # the bracket whose pairs are counted inside this hole: the one that opens
    # the pair the hole's closer ends (a spec with any other closer is refused
    # when it is built)
    own_bracket = OPENING_BRACKET_OF[d.hole_close]
    n = len(text)   # n: the text's length
    depth = 1       # bracket depth: the hole itself, opened at `i`, is the first
    j = i + len(_hole_marker_at(text, i, d))   # j: the scan position inside the hole
    while j < n:
        # block: the block-comment pair whose opener stands at j, or None
        block = next((pair for pair in comment_forms.block
                      if text.startswith(pair[0], j)), None)
        if block:
            if comment_forms.nested:
                comment_end = _skip_nested_block_comment(text, j, block[0], block[1])
            else:
                closer_at = text.find(block[1], j + len(block[0]))
                comment_end = n if closer_at == -1 else closer_at + len(block[1])
            comment_spans.append((j, comment_end))
            if hole_parts is not None:
                hole_parts.append((j, comment_end, "comment"))
            j = comment_end
            continue
        if any(text.startswith(marker, j) for marker in comment_forms.line):
            line_end = text.find("\n", j)
            line_end = n if line_end == -1 else line_end
            comment_spans.append((j, line_end))
            if hole_parts is not None:
                hole_parts.append((j, line_end, "comment"))
            j = line_end
            continue
        marker = _hole_marker_at(text, j, d)   # a further hole opener inside this hole's code
        if marker:
            depth += 1
            j += len(marker)
            continue
        if text.startswith(d.hole_close, j):
            depth -= 1
            j += len(d.hole_close)
            if depth == 0:
                return j
            continue
        if text[j] == own_bracket:
            depth += 1
            j += 1
            continue
        inner = _match_delimited(text, j, nested, comment_forms, nesting=nesting + 1)
        if inner is not None:
            if inner.closer_start == inner.end:
                # the span inside never closed, so nothing closes this hole
                return n
            comment_spans.extend(inner.comment_spans)
            if hole_parts is not None:
                hole_parts.append((j, inner.end, inner))
            j = inner.end
            continue
        if d.hole_quotes and text[j] in d.hole_quotes:
            string_end, closed = _skip_quote(text, j)
            if not closed and d.strict_hole_quotes:
                # a quote its line ends first: the form says nothing closes the hole
                return n
            if hole_parts is not None:
                hole_parts.append((j, string_end, "string" if closed else "unclosed string"))
            j = string_end
            continue
        if d.single_line and not d.hole_crosses_lines and text[j] == "\n":
            return j
        j += 1
    return n


def _closer_starts_its_line(text, j, body, width):
    """Return whether a closer found at j stands where a line begins and is a whole word.
    Logic: only spaces or tabs lie between j and the line's start -- a newline, or the
    span's body, which a heredoc's opener ends on a newline -- and the character after the
    closer is not one an identifier may hold, so a longer word that begins with it is text.

    @param text: the source text (str)
    @param j: the index the closer's text was found at (int)
    @param body: the index just past the span's opener (int)
    @param width: the closer's length (int)
    @return: True when the closer counts there (bool)
    """
    start = j   # walks back over the indentation to the line's first character
    while start > body and text[start - 1] in " \t":
        start -= 1
    if start > body and text[start - 1] != "\n":
        return False
    after = j + width   # the first character past the closer
    if after >= len(text):
        return True
    following = text[after]
    # an identifier character: a letter or digit, the underscore, or any non-ASCII character
    return not (following.isalnum() or following == "_" or ord(following) >= 0x80)


def _find_closer(text, body, closer, d, all_specs,
                 comment_forms=_NO_COMMENT_FORMS, comment_spans=None, holes=True,
                 nesting=0, hole_spans=None, hole_parts=None):
    """-> index of the closer, or -1.

    THE FAST PATH IS THE PLAIN PATH, BY CONSTRUCTION. A spec that declares
    neither escapes, a hole nor a closer that counts only at a line's start
    (`Delimited.takes_the_walk` false) runs a plain `find`-plus-doubling
    loop, so the output for every language that declares none of them
    is a property of the control flow rather than a measurement anyone has
    to trust. The character walk below is entered only by a spec that
    asked for it -- which is also why ESCAPES STAY OFF for raw/verbatim
    forms unless declared: a raw string ending in a backslash must close,
    and an editor "fixing" the fast path to be escape-aware would break
    every raw form at once. The reason lives here, beside the code. A form
    that declares `closer_ends_a_run` has its closer moved, on either path,
    to the end of the run of its character it was found in.

    @param text: the source text (str)
    @param body: the index just past the span's opener (int)
    @param closer: the span's closing text, built from its opener (str)
    @param d: the span's spec (Delimited)
    @param all_specs: the spec set in force, handed to the hole walk (tuple)
    @param comment_forms: the caller's comment forms, read inside holes
           (_CommentForms)
    @param comment_spans: the list the hole walk appends each comment's
           (start, end) pair to, or None to keep none (list or None)
    @param holes: False reads the span as a form with no hole -- every other
           rule of the spec in force, its hole's markers plain text (bool)
    @param nesting: how many spans enclose this one (int)
    @param hole_spans: the list each of this span's holes appends the
           (start, end) pair of its code to, or None to keep none (list or None)
    @param hole_parts: the list the first reading of each hole appends the
           parts it meets to (see _skip_hole), or None to keep none (list or
           None)
    @return: the index of the closer, or -1 when the span never closes or a
             hole's readings with and without comment forms end it in two
             places (int)
    """
    if comment_spans is None:
        comment_spans = []
    if hole_spans is None:
        hole_spans = []
    # the fast find knows no backslash, hole or line: a spec declaring any of
    # them takes the character walk below (the same rule the spec type's
    # refusal of a one-line spec reads)
    if not d.takes_the_walk:
        j = text.find(closer, body)
        if d.doubled_closer_escapes and closer:
            # A doubled closer is the form's own escape for a literal
            # closer: step over BOTH copies and keep looking. `closer` is
            # tested for emptiness because an empty closer would make this
            # loop non-terminating -- a runaway loop costs every other
            # process on the machine whether or not this call asserts on time.
            while j >= 0 and text.startswith(closer, j + len(closer)):
                j = text.find(closer, j + 2 * len(closer))
        if j >= 0 and d.closer_ends_a_run:
            j = _closer_at_run_end(text, j, closer)
        return j
    n, j = len(text), body
    while j < n:
        if d.single_line and text[j] == "\n":
            # A single-line form's span can NEVER cross its own line: stop
            # the walk here and let the caller close the span AT the
            # newline (fail closed; the next line lives). Without this the
            # walk would hunt a closer on later lines and swallow code;
            # the hole and quote skips apply the same single_line rule.
            return -1
        # THE HOLE IS TRIED BEFORE THE ESCAPE at one index: a hole opener that
        # begins with the escape's backslash (Swift's `\(`) would otherwise be
        # read as an escaped character and never open. No other form's hole
        # opener begins with its escape, so for those the order changes nothing.
        marker = _hole_marker_at(text, j, d) if holes else ""   # the hole opener here, if any
        # the escape: the form's own marker (a bare backslash when it declares
        # none), then the one character it escapes. A form whose escape stops
        # at the line end does not take a line feed: the walk meets it next, and
        # the single-line check above ends the form at its line.
        escape = d.escape_marker or "\\"
        escaped = j + len(escape)   # the index of the character the escape would take
        if (not marker and d.escapes and text.startswith(escape, j) and escaped < n
                and not (d.escape_stops_at_line_end and text[escaped] == "\n")):
            j = escaped + 1
            continue
        if marker:
            # A DOUBLED OPENER IN THE BODY IS A LITERAL, NOT A HOLE, in a form
            # that says so (C# spells a literal brace `{{` inside content);
            # reading it there as a hole would swallow the rest of the literal
            # as code. A form that does not say so opens a hole at it.
            if d.doubled_hole_escapes and text.startswith(marker * 2, j):
                j += 2 * len(marker)
                continue
            hole_end = _skip_hole(text, j, d, all_specs, comment_forms,
                                  comment_spans, nesting, hole_parts)
            # The hole read again with no comment forms must end at the same
            # place. A comment holding the hole's closer, or a comment marker
            # that is not one (`//` inside a regular-expression literal), moves
            # the end; the walk cannot tell which reading is right, so the span
            # is left unclosed and its caller declines it.
            if (comment_forms.line or comment_forms.block) and hole_end != _skip_hole(
                    text, j, d, all_specs, _NO_COMMENT_FORMS, [], nesting):
                return -1
            # the hole's code, between its opener and its closer; a hole that
            # does not close leaves the span unclosed, and the pair unused
            hole_spans.append((j + len(marker), hole_end - len(d.hole_close)))
            j = hole_end
            continue
        if text.startswith(closer, j) and (
                not d.closer_at_line_start or _closer_starts_its_line(text, j, body, len(closer))):
            if d.doubled_closer_escapes and text.startswith(closer,
                                                            j + len(closer)):
                j += 2 * len(closer)
                continue
            return _closer_at_run_end(text, j, closer) if d.closer_ends_a_run else j
        j += 1
    return -1


@lru_cache(maxsize=32)
def _compile_delimited(specs):
    """specs: Delimited instances ONLY -> tuple of (compiled_opener,
    Delimited). A positional tuple spec is refused LOUDLY here rather than
    coerced: a silent coercion would keep a positional reader alive, and
    with it the hazard that a shifted position silently swaps one field's
    meaning for another's.
    Cached because a language's spec set is a constant and blank() runs
    per file; Delimited is frozen and hashable for exactly this cache."""
    for s in specs:
        if not isinstance(s, Delimited):
            raise TypeError(
                "delimited spec must be a Delimited(...) named-fields "
                "instance, got %r (%s). A positional tuple is not accepted; "
                "spell the spec with Delimited." % (s, type(s).__name__))
    return tuple((re.compile(d.pattern), d) for d in specs)


def _match_delimited(text, i, specs, comment_forms=_NO_COMMENT_FORMS, holes=True,
                     nesting=0):
    """THE DELIMITER-ECHO PRIMITIVE: an opener carrying a delimiter, and a
    closer DERIVED FROM THAT OPENER'S OWN CAPTURE.

    @param text: the source text (str)
    @param i: the index a span may open at (int)
    @param specs: the spec set, tried in order (tuple of Delimited)
    @param comment_forms: the caller's comment forms, read inside holes
           (_CommentForms)
    @param holes: False reads a matched span as a form with no hole (bool)
    @param nesting: how many spans enclose this one; a span opened past
           _DELIMITED_MAX_DEPTH is handed back unclosed, unwalked (int)
    @return: the span of the first spec whose opener matches at `i`, or None
             when none does (_DelimitedSpan or None)

    Generalises the mechanism `_match_heredoc_opener` /
    `_find_heredoc_terminator_end` already use for Ruby heredocs (extract a
    tag, derive the terminator from it). One primitive serves every
    parameterized-delimiter form: C++ `R"delim( … )delim"`, Rust `r#N"…"#N`,
    Swift `#N"…"#N`, C# N-quote raws -- four lanes needing one idea, which is
    why it is declared per language in config rather than written four times.

    ESCAPES ARE OFF HERE, DELIBERATELY AND BY CONSTRUCTION. The ordinary
    string branch below is escape-aware (`\\` consumes the next character);
    every raw/verbatim form treats backslash as LITERAL, so a raw string
    ending in a backslash would never close and would run to EOF under an
    escape-aware scan. This uses a plain `find`, and the trailing-backslash
    case is fixtured. A future editor "fixing" this to match the string
    branch would break every raw form at once -- which is why the reason is
    here and not in a design note.

    STRICTNESS ON AN UNTERMINATED SPAN IS OPT-IN, PER SPEC, AND IS A
    REPORT RATHER THAN AN ACTION. The spec's `strict_unterminated` field asks
    this function to say so in its return value; it does not change what it
    scans. That split is deliberate -- the same unterminated span is
    harmless to a caller that blanks it and unsafe to a caller that keeps
    it verbatim, so the knowledge lives here and the policy lives there.

    THE ECHO IS THE MECHANISM: the closer is an exact literal built from this
    opener's capture, never a search for the nearest plausible terminator.
    `R"a(x)b"y)a"` must not close on `)b"`. A hole opener or an escape marker
    that holds the capture place is built from the same capture (Swift's
    `#"…\\#(code)…"#`), through Delimited.for_capture.

    A DOUBLED CLOSER IS AN ESCAPED CLOSER -- OPT-IN, PER SPEC. Some forms
    escape their own closer by writing it twice: C# verbatim
    `@"say ""hi"" twice"`, and the same idiom in SQL quoting. A spec opts
    in with `doubled_closer_escapes`; the scan then steps over a doubled closer and
    keeps looking, so the span ends at the closer that stands alone.
    (The example deliberately does not end its literal on a doubled quote:
    that spells three quotes in a row and would close THIS docstring.)

    IT IS OFF BY DEFAULT AND THAT IS THE POINT. C++ R-literals and Swift's
    #-delimited forms have NO doubling semantics: for them `""` is a
    closer followed by an ordinary quote, and skipping it would run their
    spans past the end of the literal. An axis added for one host that
    changed another host's behaviour would be the defect this primitive
    exists to prevent, one level up.

    THE TWO NAMED AXES (the hole-skip axes) OBEY THE SAME LAW, one level
    up again: `escapes` and `hole_open`/`hole_close` are PER SPEC, and a
    spec declaring neither, nor a line-start closer, runs the identical
    find-plus-doubling fast path
    the engine runs (see _find_closer -- neutrality for every
    existing language is control flow, not measurement). A hole's
    contents are part of the enclosing span: read as CODE for the closer
    search (see _skip_hole) and blanked WITH the span where the span is
    blanked. The comments found in that code are handed back with the
    span, for a caller that keeps the span's text. No call site inside a
    hole is seen.

    A SPAN THAT NEVER CLOSES IS HANDED BACK WITH A ZERO-LENGTH CLOSER
    (closer_start == end) and no comment spans, hole spans or hole parts:
    whatever the hole walk read on the way to finding no closer was read
    under a guess that failed.
    """
    for rx, d in _compile_delimited(specs):
        m = rx.match(text, i)
        if not m:
            continue
        capture = m.group(1) if rx.groups else ""   # the opener's delimiter, empty when it has none
        closer = d.closer % capture
        # the spec as this opener spells it: a hole opener or escape marker that
        # holds the capture place is filled here, beside the closer
        d = d.for_capture(capture)
        body = m.end()
        if nesting > _DELIMITED_MAX_DEPTH:
            # nested past the bound: unclosed, so every span around it declines
            return _DelimitedSpan(body, len(text), len(text),
                                  d.strict_unterminated, d, [], [], [])
        comment_spans = []
        hole_spans = []
        hole_parts = []
        j = _find_closer(text, body, closer, d, specs,
                         comment_forms, comment_spans, holes, nesting, hole_spans,
                         hole_parts)
        if j < 0 and d.single_line:
            nl = text.find("\n", body)
            if nl >= 0:
                # An unclosed SINGLE-LINE span fails closed AT the newline:
                # the span ends there (zero-length closer), the newline and
                # everything after it live. Strictness still reports per
                # spec -- the caller decides policy, as always.
                return _DelimitedSpan(body, nl, nl, d.strict_unterminated, d, [], [], [])
        if j < 0:
            # UNTERMINATED runs to end of text rather than raising -- the
            # same posture _find_heredoc_terminator_end already takes.
            # The FOURTH return element says the span is unterminated AND
            # that its spec asked to be strict about it. The decision of
            # what to DO about that belongs to the caller, which is the
            # only side that knows whether it is blanking or preserving:
            # the blanking caller already blanks to EOF and is unharmed,
            # while the preserving caller would otherwise emit the entire
            # remainder of the file verbatim, comments included.
            return _DelimitedSpan(body, len(text), len(text),
                                  d.strict_unterminated, d, [], [], [])
        return _DelimitedSpan(body, j, j + len(closer), False, d, comment_spans,
                              hole_spans, hole_parts)
    return None


def _read_delimited(text, i, specs, comment_forms):
    """Return the delimited span that opens at `i` as blank() emits it, and
    whether the walk declined it.
    Logic: the walk reads the span, holes and all. A span of a form that
    declares a hole, which the walk could not close, is read again as the
    same form with no hole: it then ends at its first closer, exactly where a
    reader that knows no holes ends it, and is reported as declined. The
    second reading is taken here only -- never for a span inside a hole,
    where a span that cannot be closed fails the hole it stands in.

    @param text: the source text (str)
    @param i: the index a span may open at (int)
    @param specs: the spec set, tried in order (tuple of Delimited)
    @param comment_forms: the caller's comment forms (_CommentForms)
    @return: (span, declined); (None, False) when no spec's opener matches
             at `i` (tuple of _DelimitedSpan or None, and bool)
    """
    span = _match_delimited(text, i, specs, comment_forms)
    if span is None or not span.spec.hole_open or span.closer_start != span.end:
        return span, False
    return _match_delimited(text, i, (span.spec,), comment_forms, holes=False), True


def _next_opener(text: str, i: int, specs) -> int:
    """Return the first index at or after `i` where the opener of some spec in `specs` matches.
    Logic: each spec's opener pattern is searched forward once and the
    smallest start wins. The blanker asks the walk only there, so its work
    grows with the openers in a text and not with the text's length.

    @param text: the source text (str)
    @param i: the index the search starts at (int)
    @param specs: the spec set (tuple of Delimited)
    @return: that index, or len(text) when no opener matches at or after `i` (int)
    """
    first = len(text)
    for rx, _spec in _compile_delimited(specs):   # _spec: the Delimited the pattern belongs to, unused here
        match = rx.search(text, i)
        if match and match.start() < first:
            first = match.start()
    return first


def _record_declined_string(report, text: str, i: int) -> None:
    """Record in `report` the line of a string its reader could not close.

    @param report: blank()'s report, or None when the caller asked for none
           (dict or None)
    @param text: the source text (str)
    @param i: the index the string opens at (int)
    """
    if report is None:
        return
    line = text.count("\n", 0, i) + 1   # 1-based: the newlines before the opener, plus one
    lines = report.setdefault("string_reader_declined", [])
    if line not in lines:
        lines.append(line)
        lines.sort()


def _settle_span(report, text: str, i: int, span, declined: bool):
    """Record what blank()'s report says of one delimited span, and return the span to take.
    Logic: a declined span's line is listed. A span whose closer was never
    found runs to the end of the text; one that was not declined marks the
    report's "string_unclosed" (a declined one is listed already). Such a span
    is not taken when its form says so: None comes back, and blank() leaves
    the whole opener to the branches after the delimited ones, trying no
    delimited form inside it, so it is read as a reader that knows no such
    form reads it.

    @param report: blank()'s report, or None when the caller asked for none
           (dict or None)
    @param text: the source text (str)
    @param i: the index the span opens at (int)
    @param span: the span the walk read at `i`, or None (_DelimitedSpan or None)
    @param declined: whether the walk declined the span (bool)
    @return: the span to take; None when there is none, or when an unclosed
             span's form leaves its opener to the later branches
             (_DelimitedSpan or None)
    """
    if span is None:
        return None
    if declined:
        _record_declined_string(report, text, i)
    # a closer never found leaves its two ends equal; at the text's end, nothing closed it
    if span.closer_start == span.end == len(text):
        if not declined and report is not None:
            report["string_unclosed"] = True
        if span.spec.unclosed_falls_through:
            return None
    return span


def _emit_string_in_hole(text: str, start: int, end: int, closed: bool,
                         string_sets, out: list) -> None:
    """Append to `out` a quoted string the walk met in a hole, as blank() emits a string of its quote.
    Logic: the caller's own choice for the string's quote decides, in the
    order blank()'s string branch asks: kept where the quote is in
    `preserve_strings`; its body alone blanked where it is in
    `interior_blank_strings` (the closing quote kept only when the string
    closed); blanked whole where it is in `strings`; kept as written where
    the caller names the quote in none.

    @param text: the source text (str)
    @param start: the index of the string's opening quote (int)
    @param end: the index just past the string, or of the newline that
           ended it unclosed (int)
    @param closed: whether the string's closing quote was met (bool)
    @param string_sets: blank()'s (strings, interior_blank_strings,
           preserve_strings) (tuple)
    @param out: the pieces of the view being built, appended to (list)
    """
    strings, interior_blank_strings, preserve_strings = string_sets
    quote = text[start]
    string = text[start:end]
    if quote in preserve_strings:
        out.append(string)
    elif quote in interior_blank_strings:
        if closed:
            out.append(quote + _blank_span(string[1:-1]) + string[-1])
        else:
            out.append(quote + _blank_span(string[1:]))
    elif quote in strings:
        out.append(_blank_span(string))
    else:
        out.append(string)


def _emit_keeping_holes(text: str, start: int, span, string_sets, out: list) -> None:
    """Append to `out` a closed span with its text blanked and the code in its holes kept.
    Logic: the opener and the closer are emitted as the view that blanks
    strings emits them -- blanked for a quoted-string form, kept otherwise.
    Between them every character is blanked, each hole's two markers
    included, except the code of each hole. That code is emitted from the
    parts the walk's first reading of the hole met there, in order, so no
    hole is read again: the code between parts is kept; a comment is
    blanked; a quoted string is emitted by the caller's choice for its quote
    (_emit_string_in_hole); a span nested there is emitted as blank() emits
    a closed span -- by this function for a form with a hole, blanked whole
    for a quoted-string form, its opener and closer kept and its body
    blanked for any other.

    @param text: the source text (str)
    @param start: the index the span opens at (int)
    @param span: the walk's reading of the span, closed (_DelimitedSpan)
    @param string_sets: blank()'s (strings, interior_blank_strings,
           preserve_strings) (tuple)
    @param out: the pieces of the view being built, appended to (list)
    """
    blank_delimiters = span.spec.quoted_string
    opener = text[start:span.body]
    out.append(_blank_span(opener) if blank_delimiters else opener)
    parts = span.hole_parts
    next_part = 0   # the index in `parts` of the first part not yet emitted
    position = span.body   # the first character not yet emitted
    for code_start, code_end in span.hole_spans:
        out.append(_blank_span(text[position:code_start]))   # text, then the hole's opener
        position = code_start
        while next_part < len(parts) and parts[next_part][0] < code_end:
            part_start, part_end, part = parts[next_part]
            out.append(text[position:part_start])   # the hole's code before this part
            if part == "comment":
                out.append(_blank_span(text[part_start:part_end]))
            elif part in ("string", "unclosed string"):
                _emit_string_in_hole(text, part_start, part_end, part == "string",
                                     string_sets, out)
            elif part.spec.hole_open:
                _emit_keeping_holes(text, part_start, part, string_sets, out)
            elif part.spec.quoted_string:
                out.append(_blank_span(text[part_start:part_end]))
            else:
                out.append(text[part_start:part.body])                           # opener
                out.append(_blank_span(text[part.body:part.closer_start]))
                out.append(text[part.closer_start:part_end])                     # closer
            position = part_end
            next_part += 1
        out.append(text[position:code_end])   # the hole's code after its last part
        position = code_end
    out.append(_blank_span(text[position:span.closer_start]))   # the last hole's closer, then text
    closer = text[span.closer_start:span.end]
    out.append(_blank_span(closer) if blank_delimiters else closer)


# ===========================================================================
# PEP 701 (Python 3.12+) formatted string literals -- blank()'s
# `python_fstrings` opt-in (below) hands a quote immediately preceded by
# an f/t prefix to this grammar instead of the plain single/triple-quote
# branches, which cannot recognize a replacement field's own nested
# strings and so mis-close on the first quote inside one. The grammar
# mirrors the real tokenizer: LITERAL text, {replacement fields} that
# read a bracket-depth-aware expression (itself able to nest further
# strings and comments), an optional :format spec that may itself nest
# further replacement fields, and the closing delimiter. Every reader
# here returns either a completed span or a signal that the string never
# closes -- never a raised exception -- and the caller (blank(), below)
# runs the plain single/triple-quote branch for that signal
# instead of computing any fallback span of its own, so a malformed or
# adversarial file is scanned exactly as it would be with this grammar
# turned off.
# ===========================================================================

_PYTHON_FORMATTED_PREFIXES = frozenset({"f", "t", "fr", "rf", "tr", "rt"})
_PYTHON_FSTRING_MAX_DEPTH = 200


def _python_identifier_char(c: str) -> bool:
    """True for a character that can continue an identifier -- a letter
    or digit (ASCII or Unicode) or underscore. Used to tell a real
    formatted-string prefix apart from the tail of an unrelated name
    (`elif"x"`, `af"x"` are not f-strings)."""
    return c.isalnum() or c == "_"


def _python_formatted_prefix_len(text: str, i: int) -> int:
    """text[i] is a quote character. -> 1 or 2 when the letters right
    before it spell a formatted-string prefix (f, t, fr, rf, tr, rt --
    case-insensitively), and the character before THAT is not itself an
    identifier character (so the prefix is not the tail of a longer
    name); else 0. Tried two letters before one, so a two-letter prefix
    is never misread as a one-letter prefix plus a stray extra letter."""
    for length in (2, 1):
        start = i - length
        if start < 0:
            continue
        if text[start:i].lower() not in _PYTHON_FORMATTED_PREFIXES:
            continue
        if start == 0 or not _python_identifier_char(text[start - 1]):
            return length
    return 0


def _python_plain_string_span(text: str, i: int) -> tuple:
    """A NON-formatted string met inside a replacement field or format
    spec -- any prefix (r, b, u, br, rb) or none. Same tokenizer rule as
    every ordinary quoted span elsewhere in this module: a backslash
    skips itself and the next character, the same single or triple
    delimiter closes it, and (single-quoted only) a raw newline ends an
    unterminated string. -> (span_end, closed)."""
    n = len(text)
    q = text[i]
    triple = text.startswith(q * 3, i)          # three of the same quote: a triple literal
    delim = q * 3 if triple else q
    j = i + len(delim)
    while j < n:
        if text[j] == "\\" and j + 1 < n:
            j += 2
            continue
        if text.startswith(delim, j):
            return j + len(delim), True
        if not triple and text[j] == "\n":
            return i, False
        j += 1
    return i, False


def _python_fstring_nested_string(text: str, i: int, depth: int) -> tuple:
    """A quote met inside a replacement field: a formatted (f/t) prefix
    recurses into the formatted-string grammar itself (a further-nested
    f-string may nest further strings, to whatever depth the guard
    allows); any other prefix, or none, is an ordinary string. ->
    (span_end, closed)."""
    if _python_formatted_prefix_len(text, i):
        return _python_fstring_span(text, i, depth + 1)
    return _python_plain_string_span(text, i)


def _python_fstring_format_spec(text: str, j: int, delim: str, triple: bool,
                                depth: int):
    """j sits just after the ':' that opened this field's format spec.
    Reads literal characters; '{' opens a NESTED replacement field
    (recursively, the same grammar) and the field's own '}' closes both
    the spec and the field. A format spec is literal text exactly like
    the string's own body, so the enclosing string's real delimiter ends
    the whole string here too, and (single-quoted only) a raw newline is
    UNTERMINATED. -> the index just past the closing '}', or None if the
    spec, the field, or the string itself never closes."""
    if depth > _PYTHON_FSTRING_MAX_DEPTH:
        return None
    n = len(text)
    while j < n:
        if text[j] == "\\" and j + 1 < n:
            # a backslash skips only itself when the next character is a
            # brace: '{'/'}' stay significant right after one (CPython's
            # own rule -- `fr'\{6*7}'` opens a field, `fr'\{{'` is a
            # backslash then a literal escaped brace), so only a backslash
            # before any OTHER character skips both.
            j += 1 if text[j + 1] in "{}" else 2
            continue
        if text.startswith(delim, j):
            # the OUTER string's own closer, met while the field/spec is
            # still open -- reported as unterminated so the caller falls
            # back rather than guessing where the field was meant to end.
            return None
        if not triple and text[j] == "\n":
            return None
        if text[j] == "{":
            j = _python_fstring_field(text, j + 1, delim, triple, depth + 1)
            if j is None:
                return None
            continue
        if text[j] == "}":
            return j + 1
        j += 1
    return None


def _python_fstring_field(text: str, j: int, delim: str, triple: bool,
                          depth: int):
    """j sits just after the '{' that opened this replacement field.
    Reads the field's expression, tracking a single combined depth over
    ( [ { and ) ] } so a ':' or '}' inside a slice, dict literal or
    lambda body never ends the field early; a quote opens a NESTED
    string (recursing for a formatted one, plain-read otherwise); a '#'
    outside a nested string starts a line comment (to the newline, which
    is left unconsumed). At depth 0, ':' opens the field's format spec
    and '}' closes the field. -> the index just past the closing '}', or
    None if it (or an enclosing format spec) never closes."""
    if depth > _PYTHON_FSTRING_MAX_DEPTH:
        return None
    n = len(text)
    bracket_depth = 0
    while j < n:
        c = text[j]
        if c in "\"'":
            end, closed = _python_fstring_nested_string(text, j, depth)
            if not closed:
                return None
            j = end
            continue
        if c == "#":
            nl = text.find("\n", j)          # a field-level comment runs to (not past) the newline
            j = nl if nl != -1 else n
            continue
        if c in "([{":
            bracket_depth += 1
            j += 1
            continue
        if c in ")]":
            bracket_depth -= 1
            j += 1
            continue
        if c == "}":
            if bracket_depth == 0:
                return j + 1
            bracket_depth -= 1
            j += 1
            continue
        if bracket_depth == 0 and c == ":":
            return _python_fstring_format_spec(text, j + 1, delim, triple,
                                               depth)
        j += 1
    return None


def _python_fstring_span(text: str, i: int, depth: int = 0) -> tuple:
    """text[i] is the quote opening a Python 3.12+ formatted string
    literal (an f/t prefix already confirmed by the caller). LITERAL
    mode: a backslash skips itself and the next character UNLESS that
    character is '{' or '}', which the backslash cannot escape this way
    (CPython's own rule: `fr'\\{6*7}'` opens a field, `fr'\\{{'` is a
    backslash then a literal escaped brace) -- a literal brace needs the
    doubled "{{"/"}}" form instead. An unescaped "{" opens a replacement
    field (which may itself nest further strings and format specs), and
    the matching delimiter (the same quote, tripled if this opener was)
    closes the string. A raw newline ends an unterminated SINGLE-quoted
    string; a triple-quoted one may span any number of real lines. ->
    (span_end, closed) -- when closed is False, span_end is unused: the
    caller (blank(), below) runs the plain single/triple-quote branch
    instead of computing any fallback span here, so a malformed file is
    scanned exactly as it would be with this grammar off. `depth` is
    incremented by exactly two calls: _python_fstring_nested_string's
    own recursion into this function (one unit per nested formatted
    string) and _python_fstring_format_spec's call into
    _python_fstring_field (one unit per replacement field opened inside
    a format spec); a string's own replacement field, and a field's own
    format spec, are entered at the SAME depth. Every recursion cycle
    through these readers passes one of those two incrementing calls,
    so the cap still bounds the total recursion depth."""
    if depth > _PYTHON_FSTRING_MAX_DEPTH:
        return i, False
    n = len(text)
    q = text[i]
    triple = text.startswith(q * 3, i)
    delim = q * 3 if triple else q
    j = i + len(delim)
    while j < n:
        c = text[j]
        if c == "\\" and j + 1 < n:
            # see the docstring above: a brace right after a backslash is
            # never escaped by it.
            j += 1 if text[j + 1] in "{}" else 2
            continue
        if text.startswith(delim, j):
            return j + len(delim), True
        if not triple and c == "\n":
            return i, False
        if c == "{":
            if text.startswith("{{", j):
                j += 2
                continue
            # SAME depth as this string's own -- opening the string's OWN
            # replacement field is not a new nested STRING; only a quote
            # met inside the field (_python_fstring_nested_string, below)
            # recurses at depth + 1.
            j = _python_fstring_field(text, j + 1, delim, triple, depth)
            if j is None:
                return i, False
            continue
        if c == "}" and text.startswith("}}", j):
            j += 2
            continue
        j += 1
    return i, False


def _keep_span_blanking(text: str, start: int, end: int, spans: list) -> str:
    """Return text[start:end] verbatim except for `spans`, which are blanked.

    @param text: the source text (str)
    @param start: the first index kept (int)
    @param end: the index just past the last one kept (int)
    @param spans: (start, end) pairs inside the range, ascending and
           non-overlapping (list)
    @return: the range, same length and newlines, each span as spaces (str)
    """
    pieces = []
    position = start
    for span_start, span_end in spans:
        pieces.append(text[position:span_start])
        pieces.append(_blank_span(text[span_start:span_end]))
        position = span_end
    pieces.append(text[position:end])
    return "".join(pieces)


def blank(text: str, *, line_comments=(), block_comments=(),
         strings=(), triple_quotes=(), preserve_strings=(),
         preserve_triple_quotes=(), passthrough=(),
         interior_blank_strings=(),
         strict_unterminated_triple: bool = False,
         heredocs: bool = False,
         delimited=(), preserve_delimited=(),
         line_anchored_block_comments=(),
         nested_block_comments: bool = False,
         python_fstrings: bool = False,
         string_reader: str | None = None,
         keep_hole_code: bool = False,
         report: dict | None = None) -> str:
    """Length-and-newline-preserving blank of comments and string-literal
    CONTENT. A single hand-written scan: one pass, one state at a time, so a `//`
    inside a string can never be mistaken for the start of a comment (a
    string is recognized and fully consumed BEFORE the line-comment check
    ever runs at that position) and a block comment or string spanning many
    real lines still preserves every one of them.

    `strings` and `preserve_strings` recognize the SAME way (a quote char
    opens a span consumed atomically, so a comment marker hiding inside it
    is never separately examined) but differ in what happens to the span:
    `strings` is blanked like a comment (full CODE-scanning mode, e.g.
    blank_for_ext -- a call-site `name(...)` must not accidentally match
    inside a string literal); `preserve_strings` is kept VERBATIM in the
    output (blank_comments()'s mode -- the string's own text, e.g. an
    include path or a URL, is the thing a caller needs to read back out,
    and only COMMENT spans are the thing being blanked). `triple_quotes`
    and `preserve_triple_quotes` are the SAME blank-vs-preserve pair, one
    level up, for a delimiter recognized as a whole marker (`\"\"\"`, `'''`)
    rather than a single character. Without treating the triple marker as a
    whole delimiter, `preserve_strings` alone, keyed by single quote chars,
    mis-scans a Python triple-quoted string as two ordinary quoted spans
    back-to-back (the middle one failing to close on its first raw
    newline, per the fail-closed newline rule below), which would let a `#`/`//` INSIDE the
    triple-quoted text leak out and be recognized as a real top-level
    comment -- exactly the marker-inside-a-string case this function
    exists to prevent. `delimited` and `preserve_delimited` are the same
    blank-vs-preserve pair for the delimiter-echo primitive (a closer
    built from the opener's own capture); see the scan branch's comment
    for why a fixed-pair `passthrough` cannot express it.

    `strict_unterminated_triple` (default
    False): an UNTERMINATED `preserve_triple_quotes` span (no closing
    marker before EOF) is, by default, still emitted VERBATIM to EOF --
    the SAME treatment a properly-closed preserve span gets, kept for
    backward compatibility with every existing preserve-triple caller
    (blank_comments()'s hash-syntax family -- Python/shell -- relies on
    this exact shape). Pass True to instead blank an
    unterminated span fail-closed, the same rule `triple_quotes`
    (destroy mode) already always applies regardless of this flag --
    used by java's own comments-only blanking (_jsp_comments_only_java,
    and blank_comments_only's shared java branch), where an unterminated
    text block otherwise leaves every comment marker after it
    unexamined, letting a commented-out directive stay readable.

    WHO READS the java comments-only view this flag fail-closes: FOUR
    seams share one cached computation (FileCache.blanked_comments_only)
    -- edges.py's include extraction, edges.py's reference extraction,
    tables.py's table-harvest lane, and build_file_plane's
    `blanked_for_gate`, the text classify_access_gate's refusal-BODY
    (`contains:`) rules match against. So on a java file whose text
    block never closes, everything after the opener is invisible to ALL
    FOUR -- including a real sendError/sendRedirect after it on the
    gate seam, where the unit then classifies exactly as it would with
    no gate evidence at all (the configured default). That is the
    deliberate fail-closed trade: unreadable-past-the-breakage over
    readable-but-possibly-fabricated, pinned on the gate seam in
    tests/test_langs_java_w1.py. The trade has a disclosed OVER-report
    half too: because this view preserves string payload, a TERMINATED
    text block whose payload contains a configured `contains:` token
    still mints a gate verdict from string payload -- a standing,
    disclosed gap. The seam keeps the preserving view deliberately:
    configured `contains:` tokens may legitimately target string
    arguments (a redirect URL, a role name), so destroying string
    content here would kill true matches along with the fabricated
    ones. The present behavior is pinned beside the unterminated case
    in tests/test_langs_java_w1.py, so any change of the gate seam's
    view surfaces as a deliberate red.

    `passthrough`: pairs of (start, end)
    markers whose span is copied to the output VERBATIM -- unlike every
    other span kind here, it is neither blanked nor scanned for a nested
    construct. This is XML CDATA's own semantics: a "<!--" living inside
    <![CDATA[ ... ]]> is DATA, not a real comment, so it must never
    trigger comment-blanking, and the CDATA's own content must survive
    unchanged for later extraction (a url-pattern's CDATA-wrapped value).
    Checked FIRST, before every other span kind, same discipline as
    strings winning over line-comments.

    `interior_blank_strings`: a
    THIRD string mode, for a caller doing CODE-scanning that must not be
    fooled by a call-name (or any other token) living inside a string's
    own text, while staying syntax-safe for a DOWNSTREAM refusal-body
    search run over the SIBLING string-content-preserving text at the
    SAME positions (blank_comments()'s output; both are length-and-
    newline-preserving, so positions found in one are valid offsets into
    the other). The quote DELIMITERS themselves are kept verbatim; only
    the INTERIOR is space-blanked. This is deliberately NOT the same as
    `strings` (full-span blank, delimiters included): blanking the quote
    characters too turns `return "";` into `return    ;`, which matches a
    bare-refusal-return regex that was never actually there -- a
    manufactured false positive `strings=` mode does not have, because a
    caller reading its own output for statement shape (not string
    payload) still sees the quotes and knows content was returned.

    `heredocs` (default False -- every existing caller's output stays
    byte-identical): recognizes a Ruby-style heredoc opener, `<<`
    followed by an optional `~`/`-` indent marker, an optional matching
    quote, and an identifier, BEFORE the string branch below ever runs --
    a quoted opener such as `<<~'HTML'` has its quote characters consumed
    as part of the opener token itself, instead of being left for the
    string branch to find (the failure this ordering avoids: a lost
    opener turns the whole heredoc body back into text the rest of this
    scan reads as live code). Multiple openers on one line are recognized
    left to right and their bodies follow in that same order, each
    starting right after the PREVIOUS one's own terminator line -- never
    all starting on "the next line" relative to the shared opener line,
    which would make their bodies overlap. A body runs from its first
    line through its terminator line inclusive, blanked like any other
    span here (length and newlines preserved); a body whose terminator
    never arrives blanks to end of file rather than raising. The
    terminator match is `line.strip() == ID` for a `~`/`-` prefixed
    opener (an indented terminator is legal) and exact `line == ID` for
    every unprefixed opener, quoted or bare (column zero only). The bare,
    unquoted, unprefixed form (`<<ID`) is recognized only when ID is
    ALL-CAPS ([A-Z_][A-Z0-9_]*) -- without that restriction an ordinary
    expression like `a << b` would be misread as an opener; every other
    shape (`~ID`, `-ID`, `~"ID"`, `~'ID'`, `-"ID"`, `-'ID'`, `"ID"`,
    `'ID'`) accepts the ordinary identifier shape.

    `line_anchored_block_comments` (default (): no line-anchored pair):
    pairs of (open, close) markers that count ONLY at the start of a
    line, with a word boundary after the marker (the following character
    is whitespace, a newline, or EOF).
    This is Ruby's `=begin`/`=end` semantics, which the generic
    `block_comments=` machinery cannot express: that machinery closes at
    the closer ANYWHERE (correct for C's `*/` and XML's `-->`), so a
    Ruby block whose PROSE mentions `=end` mid-line would close at the
    mention, the rest of the block would rescan as live code, and a
    commented-out `def` would render on a page as a real, callable method --
    a FALSE row, the worse class. Under
    this parameter the block opens only at a line beginning with the open
    marker, closes only at a line beginning with the close marker (the
    closer line's own trailing text is part of the comment, per Ruby),
    and an unterminated block blanks to EOF fail-closed. A mid-line
    occurrence of either marker is ordinary text.

    `python_fstrings` (default False -- every existing caller's output
    stays byte-identical): recognizes a Python 3.12+ (PEP 701) formatted
    string literal -- f"...", t"...", and their r-combinations -- as its
    own grammar, entered only for a quote immediately preceded by a
    formatted prefix. Every OTHER quoted form (plain, r, b, u, br) keeps
    falling through to the strings=/triple_quotes= branches above,
    unchanged. The reason this needs its own grammar at all: those
    branches assume a string's own quote character can never occur,
    unescaped, inside its own body -- true for every quoted form this
    engine reads except a PEP 701 formatted string, which may legally
    nest a string using the SAME quote inside a {replacement field} (an
    f-string opening on a double quote, holding a triple-double-quoted
    string in its field). A JS template literal nests the same way (a
    backtick inside `${...}`); it is read by the delimited-span walk, as
    the "js" entry declares, and this parameter does not touch it. Read
    by the plain branches, a PEP
    701 string's nested quote looks like an early, wrong close, and the
    triple quote that follows it opens a SECOND span with no real closer
    -- corrupting the scan for the rest of the file. This parameter
    teaches the real grammar (LITERAL text, {replacement fields} that may
    nest further strings, comments and format specs) so the span closes
    at the string's true end; a backslash in that literal text or in a
    format spec skips only itself when the next character is '{' or '}'
    (CPython does not let a backslash escape a brace that way -- a
    literal brace needs the doubled "{{"/"}}" form). A string the
    grammar cannot close (a malformed or adversarial instance) is not
    blanked by this branch at all: the branch below simply does not run
    for it, and the string falls through to the ordinary single/triple-
    quote branch, read exactly as it would be with this parameter off.
    The one divergence from the plain scan is a string this grammar
    DOES close: a single-quoted replacement field may legally span a
    real newline, so a malformed field that runs across real newlines
    yet still closes can carry the closed span past the point the plain
    single-quote rule -- fail at the first raw newline -- would have
    stopped the read. Emission still follows the ordinary
    strings/triple_quotes vs. preserve_strings/preserve_triple_quotes
    choice, keyed by whichever of those sets actually names this
    string's own delimiter.

    `string_reader` (default None): a table entry's mark for how its
    language's strings hold code, read here only to refuse what it may not
    say. None -- its strings hold no code -- and langs.READER_OWED -- they
    hold code no form reads yet -- read the text alike. Any other value
    raises ValueError: a string that holds code is read through its form's
    hole (below), never by a reader named here.

    A HOLE IN A DELIMITED SPAN is how a string that holds code is read:
    a `delimited` or `preserve_delimited` spec may declare a hole,
    the place in the string where code is written, and the walk reads that
    code -- its strings, its bracket pairs, and its comments, by the comment
    forms of this call. The hole is read a second time with no comment forms,
    and both readings must end it at the same place; where they do not -- a
    comment holding the hole's closer, or a comment marker that is not one,
    such as `//` inside a regular-expression literal -- the span cannot be
    closed. Where the span is kept, the comments inside its holes are
    blanked. A spec declared a quoted string has its delimiters
    blanked with its body where the span is blanked. A span of a form that
    declares a hole, which the walk cannot close, is read as the same form
    with no hole (see _read_delimited).

    `keep_hole_code` (default False -- every caller that does not ask is
    unchanged): the view that blanks a `delimited` span, except that the code
    in each of its holes is kept -- so a statement written in a hole stays
    readable -- as the walk read that code: a comment there blanked, a
    string there emitted by this call's own choice for its quote, a span
    nested there emitted as this view emits a span. The walk's one reading
    of each hole is used and no hole is read again, so the view costs what
    the walk costs. A span the walk declines is kept as written: read with
    no hole, its text is not known to be text. With no hole in the text the
    view is the one this call gives without the flag, byte for byte. It is
    the engine's one reading of a hole's code as code; the code view itself
    blanks a hole with its span.

    `report` (default None): a dict this call marks with
    "block_comment_unclosed": True when a block comment of any form -- first
    closer, nesting, or line-anchored -- runs to the end of the text with no
    closer. The text after such a comment's opener is not read; the mark is
    how a caller that knows which file this is can say so. A comment whose
    closer is the last characters of the text is closed and leaves no mark.
    It also marks "string_reader_declined": the 1-based lines, ascending and
    each once, on which a string that holds code opens and could not be
    closed by the walk -- a span whose form declares a hole. Such a string
    is read as the same form with no hole, so code inside it or after it on
    its line may be taken for text, or text for code. A string of a form that
    holds no code is never listed there. And it marks "string_unclosed": True
    when a string of a form that holds no code -- a delimited span not
    declined, or a heredoc -- runs to the end of the text with no closer: the
    text after its opener is then blanked, or, for a form that leaves an
    unclosed span's opener to the later branches, read as a reader that knows
    no such form reads it."""
    if string_reader is not None and string_reader != langs.READER_OWED:
        raise ValueError(
            f"blank(): no string reader is named {string_reader!r}; a string that "
            "holds code is read through its form's hole by the delimited-span "
            "walk, never by a reader named here")
    # the comment forms of this call, as the delimited-span walk reads them
    # inside a hole
    comment_forms = _CommentForms(tuple(line_comments), tuple(block_comments),
                                  nested_block_comments)
    # this call's choice for each quote, as the view that keeps a hole's code
    # emits a string met in a hole (see `keep_hole_code` above)
    string_sets = (strings, interior_blank_strings, preserve_strings)
    out = []
    i, n = 0, len(text)
    # the next index where a span of `delimited` or of `preserve_delimited` can
    # open: the walk is asked there and nowhere else, and the index is found
    # again once the scan has passed it
    next_delimited = _next_opener(text, 0, delimited) if delimited else n
    next_preserved = _next_opener(text, 0, preserve_delimited) if preserve_delimited else n
    pending_heredocs = []   # (tag, indent_allowed) opened on the current
                            # line, in order, waiting for the newline that
                            # starts the first one's body
    # the end of the last opener whose span never closed and was left to the
    # later branches: no delimited form is tried before it, so the opener's
    # own characters are read as a reader that knows no such form reads them
    opener_left_until = 0
    while i < n:
        matched_pt = next((pt for pt in passthrough
                           if text.startswith(pt[0], i)), None)
        if matched_pt:
            end = text.find(matched_pt[1], i + len(matched_pt[0]))
            span_end = (end + len(matched_pt[1])) if end != -1 else n
            out.append(text[i:span_end])
            i = span_end
            continue
        # PEP 701 formatted strings, BEFORE the triple-quote branch: a
        # plain marker-to-next-marker scan cannot tell a replacement
        # field's own nested quote apart from this string's real close
        # (see blank()'s own docstring on `python_fstrings`). Only a
        # quote directly preceded by a formatted prefix enters here --
        # every other quoted form (plain, r, b, u, br) falls through to
        # the branches below exactly as it always has -- and so does a
        # formatted string this grammar cannot close (below): nothing in
        # this branch computes a fallback span of its own for it.
        if python_fstrings and text[i] in "\"'" \
                and _python_formatted_prefix_len(text, i):
            q = text[i]
            is_triple = text.startswith(q * 3, i)
            delim = q * 3 if is_triple else q
            destroy = (delim in triple_quotes) if is_triple else (q in strings)
            preserve = ((delim in preserve_triple_quotes) if is_triple
                       else (q in preserve_strings))
            if destroy or preserve:
                span_end, closed = _python_fstring_span(text, i)
                if closed:
                    span = text[i:span_end]
                    out.append(_blank_span(span) if destroy else span)
                    i = span_end
                    continue
                # UNCLOSED: no fallback span is computed here. Control
                # falls through to the ordinary triple-quote/single-quote
                # branches immediately below, which read this SAME quote
                # at this SAME position `i` --
                # so a malformed or adversarial formatted string is
                # scanned exactly as it would be with `python_fstrings`
                # off, by construction rather than by a second,
                # separately-maintained span computation.
        matched_triple = next((tq for tq in triple_quotes
                               if text.startswith(tq, i)), None)
        preserve_triple = None
        if matched_triple is None:
            preserve_triple = next((tq for tq in preserve_triple_quotes
                                    if text.startswith(tq, i)), None)
        triple = matched_triple or preserve_triple
        if triple:
            # The closing-marker hunt is escape-aware: a marker preceded
            # by an ODD number of backslashes is an escaped quote plus a
            # shorter run, not the span's close (`\"""` inside a Java
            # text block, `\"""` inside a Python triple-quoted string) --
            # the same backslash accounting the single-quote branch below
            # already does. Without it, an escaped marker inside a
            # properly TERMINATED span would close the span early, the real
            # closing marker would re-open a phantom span, and the rest of
            # the file would be mis-scanned from there (destroyed under the
            # fail-closed rules, leaked otherwise).
            end = text.find(triple, i + len(triple))
            while end != -1:
                bs = 0
                j = end - 1
                while j >= 0 and text[j] == "\\":
                    bs += 1
                    j -= 1
                if bs % 2 == 0:
                    break
                end = text.find(triple, end + 1)
            unterminated = end == -1
            span_end = (end + len(triple)) if not unterminated else n
            span = text[i:span_end]
            # An UNTERMINATED preserve-
            # triple span is emitted VERBATIM to EOF by default -- the same
            # treatment a properly-closed preserve span gets -- which
            # means every comment marker after a stray/unterminated
            # `"""` in the rest of the file is never examined by this
            # loop at all (the loop exits at `i = span_end = n`), so a
            # commented-out directive below it stays literally readable
            # instead of being blanked like every other comment this
            # function's whole contract promises to blank.
            # `strict_unterminated_triple=True` makes
            # `preserve_triple_quotes` follow that same fail-closed rule
            # for the ONE case where there is no legitimate content to
            # preserve in the first place (the span never closed, so
            # nothing after it can be trusted to be outside the span). A
            # TERMINATED preserve-triple span is unaffected either way
            # and still comes back verbatim.
            #
            # OPT-IN, not the default: blank_comments()'s hash-syntax
            # family (Python/shell) relies on the
            # verbatim-even-if-unterminated behavior --
            # tests/test_symbols.py's own
            # test_40_hash_unterminated_triple_quote_blanks_to_eof_like_a_
            # real_container pins it deliberately -- so this
            # parameter defaults to False and only java's own
            # blank_comments_only call sites (_jsp_comments_only_java and
            # the shared non-jsp branch, lang=="java") opt in. Without
            # the opt-in at those call sites, or without this gate, an
            # unterminated text block followed by a commented-out
            # `// import ...` is readable on the java
            # comments-only seam (ambitgraph/edges.py's include
            # extraction) while the code-scanning seam stays
            # blanked either way.
            if matched_triple:
                out.append(_blank_span(span))            # destroy mode: always blanked
            elif unterminated and strict_unterminated_triple:
                out.append(_blank_span(span))             # java's opt-in fail-close
            else:
                out.append(span)                          # preserve mode: kept verbatim
            i = span_end
            continue
        if line_anchored_block_comments and (i == 0 or text[i - 1] == "\n"):
            anchored = next(
                (p for p in line_anchored_block_comments
                 if text.startswith(p[0], i)
                 and (i + len(p[0]) == n
                      or text[i + len(p[0])] in " \t\r\n")),
                None)
            if anchored:
                close = anchored[1]
                span_end = n
                closed = False
                j = text.find("\n", i)
                while j != -1:
                    start = j + 1
                    if (text.startswith(close, start)
                            and (start + len(close) == n
                                 or text[start + len(close)] in " \t\r\n")):
                        eol = text.find("\n", start)
                        span_end = (eol + 1) if eol != -1 else n
                        closed = True
                        break
                    j = text.find("\n", start)
                if not closed and report is not None:
                    report["block_comment_unclosed"] = True
                out.append(_blank_span(text[i:span_end]))
                i = span_end
                continue
        block = next((bc for bc in block_comments if text.startswith(bc[0], i)),
                     None)
        if block:
            if nested_block_comments:
                # THE NESTING ARM. Routes through the SHARED helper rather
                # than a second depth loop: one mechanism, both callers, or
                # the two drift apart. Its unterminated case runs to end of
                # text, deliberately -- fail CLOSED, minting nothing from the
                # tail of what cannot compile.
                span_end = _skip_nested_block_comment(
                    text, i, block[0], block[1])
                # WHETHER IT CLOSED. The helper's answer is an end index, and
                # an index at the end of the text is two different facts: a
                # comment whose closer is the text's last characters, and one
                # whose depth never returned to zero. Neither the index nor
                # the text's last characters can say which (`/* a /* b */`
                # ends in a closer and is still one level deep), so the walk
                # behind the helper is asked -- for this one comment, and
                # only when a caller wants the report.
                closed = True
                if span_end == n and report is not None:
                    closed = _walk_nested_block_comment(
                        text, i, block[0], block[1])[1]
            else:
                # THE FIRST-CLOSER ARM: a plain find, so every caller that does
                # not opt in to nesting is read by it alone, BY CONSTRUCTION.
                end = text.find(block[1], i + len(block[0]))
                span_end = (end + len(block[1])) if end != -1 else n
                closed = end != -1
            if not closed and report is not None:
                report["block_comment_unclosed"] = True
            out.append(_blank_span(text[i:span_end]))
            i = span_end
            continue
        lc = next((lc for lc in line_comments if text.startswith(lc, i)), None)
        if lc:
            end = text.find("\n", i)
            span_end = end if end != -1 else n
            out.append(_blank_span(text[i:span_end]))
            i = span_end
            continue
        if heredocs:
            opener = (_match_heredoc_opener(text, i)
                     if text.startswith("<<", i) else None)
            if opener:
                end, tag, indent_allowed = opener
                out.append(text[i:end])          # the opener itself is real code
                pending_heredocs.append((tag, indent_allowed))
                i = end
                continue
            if pending_heredocs and text[i] == "\n":
                out.append("\n")
                i += 1
                for tag, indent_allowed in pending_heredocs:
                    term_end = _find_heredoc_terminator_end(
                        text, i, tag, indent_allowed)
                    if term_end is None:
                        # the heredoc never closes: its body runs to the end of the text
                        if report is not None:
                            report["string_unclosed"] = True
                        out.append(_blank_span(text[i:n]))
                        i = n
                        break
                    out.append(_blank_span(text[i:term_end]))
                    i = term_end
                pending_heredocs = []
                continue
        # DELIMITED SPANS, BEFORE the string branch on purpose: a raw-string
        # opener starts with a quote (`R"x(`), so the ordinary string branch
        # below would consume it and close at the first quote inside the body.
        # Position in this chain IS the rule.
        if delimited and i > next_delimited:
            next_delimited = _next_opener(text, i, delimited)
        if delimited and i == next_delimited and i >= opener_left_until:
            read, declined = _read_delimited(text, i, delimited, comment_forms)
            span = _settle_span(report, text, i, read, declined)
            if span is None and read is not None:
                opener_left_until = read.body
            if span is not None:
                if keep_hole_code and span.spec.hole_open:
                    # a declined span is kept as written; a closed one keeps
                    # the code of its holes, as the walk read it
                    if declined:
                        out.append(text[i:span.end])
                    else:
                        _emit_keeping_holes(text, i, span, string_sets, out)
                elif span.spec.quoted_string:
                    # a quoted string's delimiters go with its body, as the
                    # string branch below blanks a string quotes and all
                    out.append(_blank_span(text[i:span.end]))
                else:
                    out.append(text[i:span.body])             # opener: real code
                    out.append(_blank_span(text[span.body:span.closer_start]))
                    out.append(text[span.closer_start:span.end])   # closer: real code
                i = span.end
                continue
        # `preserve_delimited` is to `delimited` what `preserve_strings` is
        # to `strings`: the SAME recognition (the echo -- a closer built
        # from this opener's own capture, which a fixed-pair `passthrough`
        # cannot express), consumed atomically so a comment marker inside
        # the payload is never separately examined, but the span is kept
        # VERBATIM -- comments-only semantics for the raw form, where the
        # payload is the thing a caller needs to read back out. Same
        # position rule as `delimited`, and for the same reason. ONE
        # EXCEPTION TO VERBATIM: a comment inside a hole is a comment of the
        # code the span holds, so it is blanked like any other comment.
        if preserve_delimited and i > next_preserved:
            next_preserved = _next_opener(text, i, preserve_delimited)
        if preserve_delimited and i == next_preserved and i >= opener_left_until:
            read, declined = _read_delimited(                text, i, preserve_delimited, comment_forms)
            span = _settle_span(report, text, i, read, declined)
            if span is None and read is not None:
                opener_left_until = read.body
            if span is not None:
                body, span_end = span.body, span.end
                if span.strict_unterminated:
                    # An UNTERMINATED preserved span would otherwise emit
                    # the whole rest of the file verbatim: its opener never
                    # closes, so every comment after it is swallowed as
                    # payload and never examined. That is a FACT-MINTING
                    # defect, not a formatting one -- SQL in a comment
                    # downstream of one stray opener reaches the table lane
                    # as though it were live code.
                    #
                    # The opener stays real code (it IS real code); the
                    # runaway remainder is blanked. Terminated spans are
                    # untouched, which is why this is safe to opt into.
                    out.append(text[i:body])
                    out.append(_blank_span(text[body:span_end]))
                else:
                    out.append(_keep_span_blanking(
                        text, i, span_end, span.comment_spans))
                i = span_end
                continue
        preserve = text[i] in preserve_strings
        interior = text[i] in interior_blank_strings
        if preserve or interior or text[i] in strings:
            q = text[i]
            j = i + 1
            closed = False
            while j < n:
                if text[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if text[j] == q:
                    closed = True
                    break
                # A '/"' string cannot legally span a raw
                # (unescaped) newline in any language this engine reads --
                # fail CLOSED there rather than hunting for a closing quote
                # arbitrarily far into the file (an HTML apostrophe with no
                # other single-quote anywhere else would blank the whole
                # rest of the file, including every later <%! %> block).
                # Backtick (JS template literals) is the one construct that
                # LEGALLY spans real newlines, so it is exempt.
                if text[j] == "\n" and q != "`":
                    break
                j += 1
            span_end = (j + 1) if closed else j
            span = text[i:span_end]
            if preserve:
                out.append(span)
            elif interior:
                # keep the opening quote verbatim always; keep the
                # closing quote too when the string actually closed --
                # blank only the interior between them.
                if closed:
                    out.append(span[0] + _blank_span(span[1:-1]) + span[-1])
                else:
                    out.append(span[0] + _blank_span(span[1:]))
            else:
                out.append(_blank_span(span))
            i = span_end
            continue
        out.append(text[i])
        i += 1
    return "".join(out)


# ===========================================================================
# THE COMMENT-BLANKING LAW -- class core:
# "any text-matching pass blanks the comment syntax of the language it
# reads." blank_comments() is a syntax-NAMED entry point over the SAME
# `blank()` primitive above (one blanking law, never two) -- for any pass
# ANYWHERE in the engine that greps/counts substrings in text it did not
# write itself (a workflow script, a web.xml, another tool's language)
# and needs comment spans blanked before matching, without inventing its
# own ad hoc comment stripper.
# ===========================================================================
_SYNTAX_BLANK_CONFIG = {
    # CDATA passthrough: a
    # "<!--" living inside <![CDATA[ ... ]]> is opaque XML DATA, not a real
    # comment -- it must never trigger comment-blanking, and the CDATA's
    # own content (e.g. a url-pattern's CDATA-wrapped value) must survive
    # unchanged for later extraction. `passthrough` is checked FIRST in
    # blank() (before block_comments), same discipline as strings winning
    # over line-comments elsewhere in this module.
    "xml": dict(block_comments=(("<!--", "-->"),),
               passthrough=(("<![CDATA[", "]]>"),)),
    "c-style": dict(line_comments=("//",), block_comments=(("/*", "*/"),),
                    preserve_strings=('"', "'", "`")),
    # preserve_triple_quotes -- Python, the most common
    # hash-comment language, needs its triple-quoted strings recognized
    # whole (see blank()'s docstring above for why single-char
    # preserve_strings alone mis-scans a triple-quoted string). Shell
    # (this family's other real user) has no triple-quote construct, so
    # the entry changes nothing for it.
    "hash": dict(line_comments=("#",), preserve_strings=('"', "'"),
                preserve_triple_quotes=('"""', "'''")),
}


def _syntax_blank(text: str, syntax: str, *, code: bool) -> str:
    if syntax not in _SYNTAX_BLANK_CONFIG:
        who = "blank_code" if code else "blank_comments"
        raise ValueError(
            f"unknown comment syntax {syntax!r} -- {who} knows "
            f"{sorted(_SYNTAX_BLANK_CONFIG)}")
    cfg = dict(_SYNTAX_BLANK_CONFIG[syntax])
    if code:
        # Code mode: swap the preserve-verbatim keys for their
        # full-blank siblings (same quote/delimiter sets) -- comments AND
        # string-literal content are both blanked.
        cfg["strings"] = cfg.pop("preserve_strings", ())
        cfg["triple_quotes"] = cfg.pop("preserve_triple_quotes", ())
    return blank(text, **cfg)


def blank_comments(text: str, syntax: str) -> str:
    """Blanks ONLY comment spans -- never string-literal content -- for a
    named syntax family: xml (<!-- -->), c-style (//, /* */), and hash (#).
    Length-and-newline-preserving (blank()'s own guarantee): every
    line/column position in the result still maps onto `text`. A comment
    marker hiding inside a string literal (a `//` in a quoted URL, a `#`
    in a string, a `#`/`//` inside a Python triple-quoted string under
    `hash`) is never blanked -- the string is recognized and consumed
    whole, verbatim, before any comment check ever runs at a position
    inside it. An unterminated comment (no closing marker before EOF)
    blanks to EOF rather than silently leaving the rest of the file live.
    An unknown `syntax` name raises -- a typo at the call site must be
    caught there, never silently pass the text through unblanked."""
    return _syntax_blank(text, syntax, code=False)


def blank_code(text: str, syntax: str) -> str:
    """The sibling of
    blank_comments() for a caller doing STRUCTURAL/token scanning (a raw
    substring count of a required pin, a call-site name) rather than
    reading a string's own payload -- comments AND string-literal CONTENT
    are both blanked, so a string that happens to CONTAIN the scanned
    substring (or a comment SHIELDED from recognition by a preceding
    unterminated string, which would otherwise swallow it as unblanked
    content) can never be mistaken for real code. Same syntax registry
    and length-and-newline-preserving guarantee as blank_comments(); only
    the strings=/preserve_strings= (and triple_quotes=/
    preserve_triple_quotes=) choice differs -- the SAME distinction
    blank()'s own docstring already draws for blank_for_ext vs
    blank_comments_only. An unknown `syntax` name raises."""
    return _syntax_blank(text, syntax, code=True)


# this table's canonical definition (and the rationale for it)
# lives in ambitgraph/langs.py -- aliased here, so every consumer
# below reads the exact same object.
_LANG_BLANK_CONFIG = langs._LANG_BLANK_CONFIG

# this table's canonical definition (and the full per-entry
# rationale -- the .css/.html entries, PHP's heredoc, etc.) lives
# in ambitgraph/langs.py, like _LANG_BLANK_CONFIG above -- aliased
# here, and consulted ONLY from blank_comments_only's own "lang is None"
# branch below (never from _LANG_FOR_EXT, never from symbols_for_text,
# never from blank_for_ext/blank_code's full-blank mode).
_GRAMMARLESS_BLANK_CONFIG = langs._GRAMMARLESS_BLANK_CONFIG


def _blank_lang(text: str, lang: str, keep_hole_code: bool = False) -> str:
    """Return one language's code view: comments and every string body blanked.
    Logic: a table entry may keep a raw string's body for its comments-only
    reader (`preserve_delimited`); in the code view that body is string content
    like any other, so it is blanked as `delimited`.

    @param text: the source text (str)
    @param lang: a key of _LANG_BLANK_CONFIG (str)
    @param keep_hole_code: True keeps the code in a string's holes (see
           blank's `keep_hole_code`) (bool)
    @return: the code view, same length and newlines as `text` (str)
    """
    config = dict(_LANG_BLANK_CONFIG[lang])
    # the raw-string spans the comments-only view keeps, the code view blanks
    config["delimited"] = config.get("delimited", ()) + config.pop("preserve_delimited", ())
    return blank(text, keep_hole_code=keep_hole_code, **config)


# ===========================================================================
# THE BLANKING MODEL for JSP. A JSP file's TOP LEVEL is
# HTML/markup, not Java: it has no string-literal syntax and no //// or
# /* */ comment syntax of its own -- only <%-- --%> is a real JSP
# comment. Treating the whole file as if it were Java would let an
# apostrophe in ordinary page prose ("Don't...") open a
# fake string that hunted for the next single-quote ANYWHERE ELSE in the
# file, blanking every <%! %> block in between; and would let
# "https://" in an href open a fake line-comment that erased the REST OF
# THAT LINE, including an include/gate-marker directive written after it
# on the same line.
#
# So: blank <%-- --%> at the top level ONLY, find <%! %> / bare
# <% %> code spans in THAT result (so a span hidden inside a JSP comment
# is correctly invisible), and apply full Java-style blanking to each
# span's BODY alone. <%@ %> directives and <%= %> expressions are left as
# top-level content -- their quoted attribute values are markup, not Java
# string literals that need protecting.
# ===========================================================================

# these two tables' canonical definitions live in
# ambitgraph/langs.py, like _LANG_BLANK_CONFIG above -- aliased here.
# The algorithm above (why a JSP file's top level is markup, not Java)
# is described here, where the three JSP seam functions that consume
# these tables live.
_JSP_TOP_LEVEL_CONFIG = langs._JSP_TOP_LEVEL_CONFIG
_JSP_CODE_SPAN = langs._JSP_CODE_SPAN


def _jsp_top_level_blank(text: str, report: dict | None = None) -> str:
    """Return a JSP file with its top-level `<%-- --%>` comments blanked.

    @param text: the JSP source (str)
    @param report: blank()'s report, marked when such a comment never closes (dict or None)
    @return: the text, same length and newlines (str)
    """
    return blank(text, report=report, **_JSP_TOP_LEVEL_CONFIG)


def _jsp_reblank_spans(top_blanked: str, raw_text: str, span_blank) -> str:
    """Rebuilds the file: top-level content verbatim (already <%-- --%>-
    blanked), each <%! %>/bare <% %> span's BODY replaced by
    span_blank(raw_body). <%@ %> and <%= %> spans are left untouched."""
    out = []
    last = 0
    for m in _JSP_CODE_SPAN.finditer(top_blanked):
        marker = m.group(1)
        if marker in ("@", "="):
            continue
        body_start, body_end = m.start(2), m.end(2)
        out.append(top_blanked[last:body_start])
        out.append(span_blank(raw_text[body_start:body_end]))
        last = body_end
    out.append(top_blanked[last:])
    return "".join(out)


def _jsp_comments_only_java(body: str, report: dict | None = None) -> str:
    # `report` is blank()'s report, marked when a comment in this span's body
    # never closes; the unread text then runs to the end of the span.
    #
    # Zeroing `strings` to () WITHOUT moving those quote chars into
    # `preserve_strings` would leave the quote char unrecognized by blank() at
    # all -- neither blanked (strings=) nor protected-and-kept
    # (preserve_strings=) -- so a "//" or "/*" sitting inside a real
    # string ("http://example.com") would be read as a genuine comment/block
    # marker and the blanker would eat past the string's own closing quote.
    # test_08_slashes_inside_string_literal_do_not_start_a_comment proves
    # the shape is safe through blank_for_ext's own
    # strings=-populated (full-blank) mode, which recognizes the string
    # boundary before blanking it; this preserve-mode path keeps that
    # recognition by moving the quote chars into `preserve_strings`. `.pop`
    # (not a second key) mirrors _syntax_blank's own swap exactly.
    #
    # Both `strings` and `triple_quotes` are popped. A `triple_quotes` entry
    # left in the config stays in the slot blank() BLANKS (destroys), not
    # preserves -- the exact
    # opposite of what this function's whole contract is (comments-only:
    # blank comment spans, never string/text-block content). The sibling
    # branch every non-JSP caller goes through (blank_comments_only's
    # shared `lang != "jsp"` branch, below) pops both
    # keys the same way, so the two paths cannot
    # diverge on a config key neither one owns exclusively. Without the
    # pop, a text block inside a `<%! %>` body's content would be destroyed
    # by the comments-only pass while the identical text in a .java file
    # is preserved verbatim -- pinned as a jsp/java parity test.
    cfg = dict(_LANG_BLANK_CONFIG["java"])
    cfg["preserve_strings"] = cfg.pop("strings", ())
    cfg["preserve_triple_quotes"] = cfg.pop("triple_quotes", ())
    # Opt in to blank()'s fail-closed
    # unterminated-preserve-triple rule -- java-only (see blank()'s own
    # docstring on this parameter for why it defaults to False and is
    # never flipped for Python/shell's hash-syntax family).
    return blank(body, strict_unterminated_triple=True, report=report, **cfg)


# ===========================================================================
# These entrypoints -- blank_for_ext / blank_comments_only /
# blank_for_gate_matching -- FAIL CLOSED by default: a silent passthrough, with the text
# coming back UNCHANGED, is refused for BOTH an extension with no known
# grammar (".xyz") AND a
# malformed argument that is not a dotted extension at all (the bare
# string "js" instead of ".ts" -- a caller bug, a lang tag mistaken for an
# extension). A CODE-scanning caller (blank_for_ext is the seam edges.py's
# call-graph pass uses so a call-site regex can never match inside a
# string literal) hitting that silent passthrough would get back UNBLANKED
# text and manufacture matches from comments/string literals -- exactly
# the violation the blanking law exists to prevent,
# committed THROUGH the API that implements the law.
#
# The strict contract: the bare call RAISES, naming the bad argument
# and the accepted forms, unless the caller opts in with
# `allow_unknown=True` -- for a REAL mixed-tree scan that legitimately
# walks files this module has no grammar for (ScanConfig's own default
# include_ext admits .css/.html/.go/.rb/.php/.cs; Path(...).suffix is ""
# for a real extensionless file like Makefile/LICENSE/.gitignore). A
# malformed argument is NEVER silenced by allow_unknown -- that flag
# exists for a genuine extension, not a caller bug; fixing the caller
# (add the dot, or pass a real extension) is the only way out.
# `lang_for_ext` is the QUERY half of this contract: it returns None for
# both a malformed and a genuinely unknown extension string, and every real
# caller branches on `None` deliberately (edges.py's
# _INCLUDE_LANGS/_CALL_LANGS gates and _coverage_skip_reason,
# symbols_for_text, build_symbols_artifact's skipped_exts bookkeeping), so
# no strict=True variant is needed.
# ===========================================================================

def _lang_or_raise(ext: str, who: str, allow_unknown: bool) -> str | None:
    """The shared strict gate for blank_for_ext/blank_comments_only/
    blank_for_gate_matching. `ext` must be a dotted extension (".ts") or
    the empty string (a real file with no extension at all) -- any other
    non-empty shape (a bare word like "js", a filename, a language tag)
    is a caller bug and raises unconditionally, `allow_unknown` or not.
    A syntactically valid extension with no known grammar raises too,
    UNLESS `allow_unknown=True`, in which case None is returned (the
    caller's own `if lang is None: return text` passthrough).

    `ext=None` would otherwise short-circuit the dotted-extension check
    below (`None and ...`, since `None` is falsy), reach
    `lang_for_ext(None)` unguarded and raise
    `AttributeError: 'NoneType' object has no attribute 'lower'` --
    not the plain-words ValueError every other malformed shape gets.
    `None` is caller-bug
    shaped exactly like `"js"` (never a real dotted extension, never a
    real "no extension" signal -- that is `""`), so it is checked FIRST
    and raises the SAME "not a dotted extension" ValueError."""
    if ext is None or (ext and not ext.startswith(".")):
        raise ValueError(
            f"{who}({ext!r}, ...) -- {ext!r} is not a dotted extension. "
            f"Pass the file extension WITH its leading dot (e.g. '.ts', "
            f"never 'ts' or a language name like 'js', never None), or "
            f"'' for a real file with no extension at all (Makefile, "
            f"LICENSE, .gitignore). Known extensions: "
            f"{sorted(_LANG_FOR_EXT)}.")
    lang = lang_for_ext(ext)
    if lang is None and not allow_unknown:
        raise ValueError(
            f"{who}({ext!r}, ...) -- no known language grammar for "
            f"extension {ext!r}. Known extensions: "
            f"{sorted(_LANG_FOR_EXT)}. Pass allow_unknown=True to return "
            f"the text unchanged instead, for a mixed-tree scan that "
            f"legitimately includes files this module cannot blank.")
    return lang


def blank_for_ext(ext: str, text: str, *, allow_unknown: bool = False,
                  lang: str | None = None, keep_hole_code: bool = False) -> str:
    """Public seam for other modules (edges.py) that need the SAME full
    string-AND-comment blanking discipline this module uses for symbol
    grammars — one blanking law, never two. Correct for CODE scanning
    (e.g. a call-site name(...) that must not match inside a string
    literal). Raises ValueError for an extension with no known lang, or
    for an argument that is not a dotted extension at all -- pass
    `allow_unknown=True` to get the text back unchanged instead, for a
    genuine extension this module has no grammar for (never for a
    malformed argument; see _lang_or_raise). JSP is span-aware (see THE
    BLANKING MODEL above): top-level HTML gets only <%-- --%> blanked,
    and full Java blanking applies to each <%! %>/<% %> span's body
    alone. `keep_hole_code=True` gives the same view with the code in each
    string's holes kept (see blank's `keep_hole_code`); a language whose
    strings declare no hole reads the same either way."""
    # `lang` is the PER-FILE resolved language, supplied by the one
    # caller that knows it (FileCache). A `.h` read as C++ must be blanked
    # with the C++ config -- C's config has no raw-string `delimited` entry,
    # so blanking a flipped header as C would leave `R"(...)"` bodies live in
    # the code view and every downstream reader would see string content as
    # code. A caller that passes no `lang` gets the extension's own lang.
    lang = lang or _lang_or_raise(ext, "blank_for_ext", allow_unknown)
    if lang is None:
        return text
    if lang == "jsp":
        top = _jsp_top_level_blank(text)
        return _jsp_reblank_spans(
            top, text, lambda body: _blank_lang(body, "java", keep_hole_code))
    return _blank_lang(text, lang, keep_hole_code)


def blank_comments_only(ext: str, text: str, *, allow_unknown: bool = False,
                        lang: str | None = None,
                        report: dict | None = None) -> str:
    """Like blank_for_ext, but does NOT blank string-literal content.
    The includes/references extractors read a TARGET PATH that lives
    inside a quoted string (`<%@ include file="x.jsp" %>`,
    `require("./x")`, `src="js/x.js"`) — the string content there is the
    payload, not code to protect against, so only comments (which could
    hide a phantom directive) are
    blanked. Python's own import scan is the ONE exception: an import
    statement's keyword and module name can never legally sit inside a
    string, so that one extractor reads blank_for_ext's full view
    instead of this one (ambitgraph/edges.py's `elif lang == "py":` arm).
    Raises ValueError for an extension with no known lang, or
    for an argument that is not a dotted extension at all -- pass
    `allow_unknown=True` for an unchanged passthrough on a genuine
    extension this module has no grammar for (see _lang_or_raise). JSP =
    <%-- --%> at top level, plus Java comments (never strings) inside
    <%! %>/<% %> span bodies only.

    A grammarless extension (lang is None)
    still gets its own comments blanked when _GRAMMARLESS_BLANK_CONFIG
    names known delimiters for it -- THAT MAP IS THE LIST, and no copy of
    its keys is kept here. A copied list goes stale in both directions:
    it keeps extensions that gain real grammars and misses ones that are
    added, and the named-but-absent half is the dangerous one, because it
    promises comment blanking for file types that in fact fall through.
    Naming the map instead of copying it cannot go stale, and which
    admitted-extension lists the map claims to cover is stated at the map
    itself -- comment blanking for the table harvest's grammarless files,
    without ever claiming a symbol grammar this engine does not have (see
    that map's own module-level comment). An extension neither map knows
    comes back unchanged.

    `report` is blank()'s report, handed to every blanker call this function
    makes for the text -- the grammarless entry's, a grammar'd language's,
    and both pieces of a JSP file (its top level and each code span's body)
    -- so one dict says whether a block comment anywhere in the file ran to
    the end of what it was read in with no closer, and on which lines a
    string that holds code could not be closed. Those lines count from the
    start of the text each blanker call was handed: the file itself for
    every language but JSP, whose code spans are read one by one and whose
    Java declares no such string."""
    lang = lang or _lang_or_raise(ext, "blank_comments_only", allow_unknown)
    if lang is None:
        gcfg = _GRAMMARLESS_BLANK_CONFIG.get(ext.lower())
        return blank(text, report=report, **gcfg) if gcfg is not None else text
    if lang == "jsp":
        top = _jsp_top_level_blank(text, report)
        return _jsp_reblank_spans(
            top, text, lambda body: _jsp_comments_only_java(body, report))
    # See _jsp_comments_only_java's own
    # comment just above for the mechanism: `.pop` into preserve_strings/
    # preserve_triple_quotes (not a bare `= ()`) is what keeps the quote
    # character itself recognized, so a "//"/"/*" inside a real string
    # ("https://api.example.com") is consumed as part of that string, not
    # read as a live comment marker. Every non-JSP caller of this
    # function goes through this one shared branch.
    cfg = dict(_LANG_BLANK_CONFIG[lang])
    cfg["preserve_strings"] = cfg.pop("strings", ())
    cfg["preserve_triple_quotes"] = cfg.pop("triple_quotes", ())
    # Java opts in to blank()'s
    # fail-closed unterminated-preserve-triple rule -- gated on `lang`
    # here (never a global default) so Python's own triple_quotes entry
    # (the ONLY other lang in this table that carries one) keeps its
    # verbatim-even-if-unterminated behavior
    # (tests/test_symbols.py's own
    # test_40_hash_unterminated_triple_quote_blanks_to_eof_like_a_real_
    # container pins it). sh/sql carry no
    # triple_quotes key at all, so the flag is inert for them either way.
    return blank(text, strict_unterminated_triple=(lang == "java"),
                 report=report, **cfg)


# The comment-blanking law, extended to the CALL-NAME seam: the
# negated-refusal matcher's call-detection regexes (`!isAuthorized(` etc.)
# run over blank_for_gate_matching's output (handed in as `call_scan_text`), not
# blank_comments_only's, which
# preserves STRING CONTENT verbatim -- so a call name mentioned only in
# prose/a log string/a docstring (which can itself contain fake "if (...)
# {...}" text) would be indistinguishable from a real call. blank_for_gate_matching
# is the CODE-scanning seam for call names and for structure: string-literal
# INTERIORS are blanked (a mention inside a string can never match a
# call-name regex again) but the quote DELIMITERS survive (so `return
# "";` cannot collapse into a manufactured bare `return;` -- see
# blank()'s own `interior_blank_strings` docstring for why the naive
# full-blank alternative is unsafe). The sendError/setStatus and
# content-emission checks read it too, as the structure seam; sendRedirect's
# login test and the JSP template-text channel read blank_comments_only's
# output instead, because they need real string content (e.g. "login"
# inside a sendRedirect URL). Both texts are
# length-and-newline-preserving over the SAME raw source, so a position
# found via this seam is a valid offset into the sibling text.
# This table's canonical definition lives in
# ambitgraph/langs.py, alongside _LANG_BLANK_CONFIG above, and is aliased
# here. The mechanism comment above (why this seam exists, what it feeds)
# stays here.
_LANG_INTERIOR_BLANK_CONFIG = langs._LANG_INTERIOR_BLANK_CONFIG


def _blank_lang_interior(text: str, lang: str) -> str:
    cfg = _LANG_INTERIOR_BLANK_CONFIG.get(lang)
    if cfg is not None:
        return blank(text, **cfg)
    # With no interior-blank config for this lang, the comments-only pass
    # runs (blank_comments_only's own per-lang shape) with `.pop` into the
    # preserve keys, never a bare `= ()`: the bare shape would leave strings
    # UNRECOGNIZED entirely, so a marker inside one ("https://...") would
    # read as a live comment. The capability key moves with the same `.pop` shape:
    # a delimited raw form's payload is comments-only PAYLOAD, kept
    # verbatim and recognized, not blanked by a destroy key this seam's
    # own promise ("strings survive verbatim") contradicted. No
    # `strict_unterminated_triple` here, deliberately: that flag is
    # java-gated at its one caller and java never reaches this fallback
    # (java has an interior config); every other lang keeps the
    # verbatim-unterminated default.
    base_cfg = dict(_LANG_BLANK_CONFIG[lang])
    base_cfg["preserve_strings"] = base_cfg.pop("strings", ())
    base_cfg["preserve_triple_quotes"] = base_cfg.pop("triple_quotes", ())
    # the spans the entry blanks join the ones it already keeps: an entry
    # that declares `preserve_delimited` itself (Go's raw string,
    # JavaScript's template literal) must still have those spans recognized
    # here, or a comment marker inside one opens a comment
    base_cfg["preserve_delimited"] = (base_cfg.pop("delimited", ())
                                      + base_cfg.get("preserve_delimited", ()))
    return blank(text, **base_cfg)


def _jsp_reblank_spans_java_only(top_blanked: str, raw_text: str, span_blank) -> str:
    """Like _jsp_reblank_spans, but for a
    JAVA-REGION-ONLY seam -- the GAP between Java spans (top-level HTML/
    markup, `<script>` bodies, directive attributes, JSTL/EL
    expressions -- anything that is not a `<%! %>`/`<% %>`/`<%= %>`
    span's own body) is space-blanked too, not kept verbatim, so a
    same-named call sitting in a non-Java region can never match a
    Java-only call/structure scan. `<%= %>` (expression) IS a Java
    region here, unlike the sibling reblank helpers which leave it as
    top-level markup content -- the two-pass JSP blanker's own span
    boundaries (_JSP_CODE_SPAN) are reused unchanged; only what happens
    to each region differs."""
    out = []
    last = 0
    for m in _JSP_CODE_SPAN.finditer(top_blanked):
        marker = m.group(1)
        body_start, body_end = m.start(2), m.end(2)
        out.append(_blank_span(top_blanked[last:m.start()]))   # non-Java gap
        out.append(top_blanked[m.start():body_start])          # "<%"/"<%!"/"<%@"/"<%=" kept
        if marker == "@":
            out.append(_blank_span(raw_text[body_start:body_end]))  # directive: never Java
        else:
            out.append(span_blank(raw_text[body_start:body_end]))   # scriptlet/decl/expr: Java-blanked
        out.append(top_blanked[body_end:m.end()])               # closing "%>" kept
        last = m.end()
    out.append(_blank_span(top_blanked[last:]))                 # trailing gap
    return "".join(out)


def blank_for_gate_matching(ext: str, text: str, *,
                            allow_unknown: bool = False,
                            lang: str | None = None) -> str:
    """The call-NAME detection seam for classify_access_gate's
    `negated_call` rules, and the ONE structure seam
    every structural predicate reads too. JSP is span-aware, but UNLIKE
    blank_for_ext/blank_comments_only (THE BLANKING MODEL), the top
    level is NOT left as markup content: every non-Java region is fully
    space-blanked -- top-level HTML, `<script>`
    bodies, directive attributes, JSTL/EL expressions -- so gate
    matching input is JAVA REGIONS ONLY (scriptlet/declaration/
    expression bodies); a same-named call or a fake `if (...) {...}`
    shape sitting in HTML prose or client-side JS can never match. Each
    `<%! %>`/`<% %>`/`<%= %>` span's body gets Java comment-blanking
    plus interior-string-blanking (quotes kept). Raises ValueError for an
    extension with no known lang, or for an argument that is not a
    dotted extension at all -- pass `allow_unknown=True` for an
    unchanged passthrough on a genuine extension this module has no
    grammar for (see _lang_or_raise)."""
    lang = lang or _lang_or_raise(ext, "blank_for_gate_matching",
                                  allow_unknown)
    if lang is None:
        return text
    if lang == "jsp":
        top = _jsp_top_level_blank(text)
        return _jsp_reblank_spans_java_only(
            top, text, lambda body: _blank_lang_interior(body, "java"))
    return _blank_lang_interior(text, lang)


# symbols.py's own gate classification, edges.py's include
# AND reference extraction, and tables.py's SQL/DDL scan would each
# independently re-read a file from disk and re-compute the exact
# SAME blank_comments_only(ext, raw) text -- up to 4 reads and 4
# redundant comments-only blanks per file per scan.
# FileCache is a per-scan (never per-process, never cross-repo) memo:
# product code builds ONE instance and threads it through
# build_symbols_artifact/build_edges_artifact/build_call_graph/
# build_tables; a caller that omits it gets a throwaway cache per call --
# each function builds its own when none is passed in.
class FileCache:
    """The one text per file that every reader in a scan shares.
    Logic: seeded with the inventory's own decoded texts when a scan has them,
    so the symbols pass reads exactly the text the manifest hashed; any other
    file is read once and decoded the same way.
    """
    def __init__(self, repo, texts=None):
        """Start a cache over one repository, seeded with texts already read.

        @param repo: the repository root (str or Path)
        @param texts: repository-relative path -> the text the inventory decoded, or None (dict or None)
        """
        self.repo = Path(repo)
        self._raw: dict = dict(texts or {})
        self._blanked_comments_only: dict = {}
        # the files whose comments-only view ended inside a block comment
        self._comment_unclosed: set = set()
        # file -> the lines on which a string that holds code could not be closed
        self._string_reader_declined: dict = {}
        # the files where a string that holds no code ran to the end unclosed
        self._string_unclosed: set = set()
        self._blanked_for_gate_matching: dict = {}
        self._blanked_for_ext: dict = {}
        self._blanked_keeping_hole_code: dict = {}
        self._header_lang: dict = {}

    def lang_of(self, uid: str, ext: str) -> str | None:
        """THE ONE PLACE a file's language is decided, so every consumer of
        this cache agrees by construction rather than by discipline.

        For every extension but an ambiguous header this is `lang_for_ext`.
        For a `.h` it is the per-file verdict, computed once per
        scan and memoised -- the classification runs both grammars, so a
        second call per blanking mode would triple the cost of every header.

        WHY THE CACHE OWNS THIS. The alternative was threading a resolved
        lang through ~13 call sites in edges.py, where a single missed site
        gives a SPLIT VIEW -- half the readers seeing a header as C++, half
        as C, with no error anywhere. One resolver cannot be half-applied.
        """
        if ext not in CPP_AMBIGUOUS_HEADER_EXTS:
            return lang_for_ext(ext)
        if uid not in self._header_lang:
            self._header_lang[uid] = classify_header_lang(self.raw(uid))
        return self._header_lang[uid]

    def raw(self, uid: str) -> str:
        """Return the file's decoded text, read on first use.
        Logic: in a scan the cache is seeded with the inventory's texts, so the
        read below fires only for a FileCache built standalone.

        @param uid: the file's repository-relative path (str)
        @return: the text, line endings kept, or "" when the file cannot be read (str)
        """
        if uid not in self._raw:
            # Local import: .config imports this module and .inventory imports
            # .config, so a module-level import would close that cycle.
            from .inventory import _decode
            try:
                # the inventory's own decode, so the text hashes to the manifest's sha1
                self._raw[uid] = _decode((self.repo / uid).read_bytes())[0]
            except OSError:
                self._raw[uid] = ""
        return self._raw[uid]

    def blanked_comments_only(self, uid: str, ext: str) -> str:
        """FileCache is the shared per-scan
        memo threaded across a MIXED tree -- build_symbols_artifact runs
        this for EVERY manifest file (ScanConfig's default include_ext
        admits .css/.html/.go/.rb/.php/.cs, none of which has a
        symbols.py grammar), so allow_unknown=True is hard-coded here:
        the ONE declared seam, rather than re-passed at each of this
        cache's several callers. A caller that needs the STRICT
        no-silent-passthrough behavior for an extension it KNOWS should
        always be a known lang calls blank_comments_only() directly, not
        through the cache.

        Memoized on
        `(uid, lang)` -- the language `lang_of` resolves for the file and
        its extension -- never `uid` alone. A `uid`-only key is a
        warm-cache TRAP: whichever call populated the entry first would
        win silently for every later call that resolves the same `uid`
        to a different language -- a caller who warms the cache with an
        unknown extension (raw text, unblanked) and then legitimately
        asks for a known one would get back the stale unblanked text
        instead of a fresh, correctly-blanked one."""
        # Keyed on the RESOLVED lang, not the extension. Two `.h`
        # files can legitimately want different grammars, so `ext` alone
        # is not a sufficient memo key.
        lang = self.lang_of(uid, ext)
        key = (uid, lang)
        if key not in self._blanked_comments_only:
            report = {}
            self._blanked_comments_only[key] = blank_comments_only(
                ext, self.raw(uid), allow_unknown=True, lang=lang,
                report=report)
            if report.get("block_comment_unclosed"):
                self._comment_unclosed.add(uid)
            if report.get("string_reader_declined"):
                self._string_reader_declined[uid] = list(report["string_reader_declined"])
            if report.get("string_unclosed"):
                self._string_unclosed.add(uid)
        return self._blanked_comments_only[key]

    def string_reader_declined(self, uid: str, ext: str) -> list:
        """Return the lines of the file on which a string that holds code could not be closed.
        Logic: the lines are taken while the comments-only view is built, so
        the view is built here first if no reader has asked for it yet.

        @param uid: the file's repository-relative path (str)
        @param ext: the file's extension, lower case (str)
        @return: the 1-based lines, ascending, each once; empty when every
                 such string was closed or the file holds none (list of int)
        """
        self.blanked_comments_only(uid, ext)
        return list(self._string_reader_declined.get(uid, ()))

    def comment_unclosed(self, uid: str, ext: str) -> bool:
        """Say whether a block comment in the file never closes as read.
        Logic: the mark is taken while the comments-only view is built, so the
        view is built here first if no reader has asked for it yet.

        @param uid: the file's repository-relative path (str)
        @param ext: the file's extension, lower case (str)
        @return: True when the text after some block comment's opener was not
                 read -- to the end of the file, or of the JSP code span that
                 holds the comment (bool)
        """
        self.blanked_comments_only(uid, ext)
        return uid in self._comment_unclosed

    def string_unclosed(self, uid: str, ext: str) -> bool:
        """Say whether a string that holds no code runs to the end of the file unclosed.
        Logic: the mark is taken while the comments-only view is built, so the
        view is built here first if no reader has asked for it yet.

        @param uid: the file's repository-relative path (str)
        @param ext: the file's extension, lower case (str)
        @return: True when some such string's opener was never closed, so the
                 text after it was not read as the file's own code reads it (bool)
        """
        self.blanked_comments_only(uid, ext)
        return uid in self._string_unclosed

    def blanked_for_ext(self, uid: str, ext: str) -> str:
        """The per-scan cache (PY import-clause parsing): the shared per-scan
        memo for the FULL (string-AND-comment) blanking mode -- same
        (uid, lang) keying and allow_unknown=True mixed-tree rationale as
        blanked_comments_only above. Read by edges.py's include and call
        readers and by objects.py, so every reader of the full view of a
        file in one scan shares one blanking."""
        lang = self.lang_of(uid, ext)
        key = (uid, lang)
        if key not in self._blanked_for_ext:
            self._blanked_for_ext[key] = blank_for_ext(
                ext, self.raw(uid), allow_unknown=True, lang=lang)
        return self._blanked_for_ext[key]

    def blanked_keeping_hole_code(self, uid: str, ext: str) -> str:
        """Return the code view with the code in each string's holes kept.
        Logic: built on a reader's first ask and kept for the scan, keyed as the
        code view is; a reader asks only for a file that needs it.

        @param uid: the file's repository-relative path (str)
        @param ext: the file's extension, lower case (str)
        @return: the view, same length and newlines as the file (str)
        """
        lang = self.lang_of(uid, ext)
        key = (uid, lang)
        if key not in self._blanked_keeping_hole_code:
            self._blanked_keeping_hole_code[key] = blank_for_ext(
                ext, self.raw(uid), allow_unknown=True, lang=lang, keep_hole_code=True)
        return self._blanked_keeping_hole_code[key]

    def blanked_for_gate_matching(self, uid: str, ext: str) -> str:
        """The sibling cache entry for the call-NAME detection seam
        (blank_for_gate_matching) -- same one-read-per-scan discipline as
        blanked_comments_only above, same allow_unknown=True mixed-tree
        rationale, same (uid, lang) keying."""
        lang = self.lang_of(uid, ext)
        key = (uid, lang)
        if key not in self._blanked_for_gate_matching:
            self._blanked_for_gate_matching[key] = blank_for_gate_matching(
                ext, self.raw(uid), allow_unknown=True, lang=lang)
        return self._blanked_for_gate_matching[key]


# ===========================================================================
# Shared small helpers: balanced-paren capture, doc-comment extraction,
# first-sentence reduction. Reused across every grammar tier below.
# ===========================================================================

def _capture_balanced(s: str):
    """`s` starts AT an opening '(' (inclusive). Returns (matched_text
    INCLUDING both parens, None) once balanced, or (None, len(s)) if `s`
    runs out first -- the caller marks that a cap, never a silent cut."""
    depth = 0
    for i, ch in enumerate(s):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return s[:i + 1], i + 1
    return None, len(s)


def _cut_to_words(text: str, cap: int) -> str:
    """`text` within `cap` characters, cut on a word boundary and ending in
    an ellipsis when it did not fit.

    Steps: text already inside the cap comes back unchanged; otherwise the
    last space inside cap - 1 characters ends the kept part, so no word is
    shown in half, and the ellipsis says a cut happened. A single token
    longer than the cap has no boundary to find and is cut inside itself,
    still marked. Every reader of a cut string can tell it from one that
    happens to be cap characters long.
    """
    if len(text) <= cap:
        return text
    room = text[:cap - 1]
    boundary = room.rfind(" ")
    kept = room[:boundary] if boundary > 0 else room
    return kept.rstrip() + "…"


def _first_sentence(text: str, cap: int = 200) -> str:
    """The first sentence of `text`, cut to `cap`. A lazy-prefix pattern
    such as `(.*?[.!?])(\\s|$)` would be quadratic on a long text with no
    sentence-ending punctuation at all -- re.search tries every starting
    offset, and at each one the lazy group re-scans to the end before
    giving up. So this searches for the punctuation directly (linear) and slices;
    pre-sliced to 4000 chars first, the same cap extract_desc already
    applies to its own input, since no field this engine emits needs
    more of the source to find its first sentence. The result is never
    longer than `cap`; a sentence that does not fit is cut back to its
    last whole word and ends in an ellipsis."""
    text = text[:4000]
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return ""
    m = re.search(r"[.!?](?:\s|$)", text)
    sentence = text[:m.start() + 1] if m else text
    return _cut_to_words(sentence, cap)


def _line_start_offsets(lines: list) -> list:
    """Cumulative start offsets for a "\\n"-split line list: offsets[k]
    is the index of lines[k]'s first character in the text the list was
    split from, so bisect_right(offsets, idx) - 1 is the index of the
    line containing position idx. Built once per java extraction and
    shared by every _doc_above_block call -- see that function's own
    linearity note."""
    offsets = []
    pos = 0
    for ln in lines:
        offsets.append(pos)
        pos += len(ln) + 1
    return offsets


def _doc_above_block(text: str, decl_start_idx: int,
                     markers=("/**", "*/"), *, skip_annotations: bool = False,
                     blanked_text: str | None = None,
                     raw_lines: list | None = None,
                     blanked_lines: list | None = None,
                     line_offsets: list | None = None) -> str:
    """The block comment ending on the nearest NON-BLANK line above the
    declaration (a blank line between javadoc/JSDoc and the declaration
    still binds it), first sentence, `*` prefixes
    stripped. Runs on the RAW (unblanked) text so the comment's own words
    survive.

    `skip_annotations`:
    LANGUAGE-PARAMETERIZED -- every java
    call site in this module passes True, every JS/TS call site keeps
    the default False and walks no annotation region. When
    True, an ANNOTATION REGION directly above the declaration (lines
    starting with `@`, plus the continuation lines of an annotation
    whose own parens are not yet closed working upward -- see
    _java_annotation_skip) is walked over FIRST, so a javadoc separated
    from its declaration only by `@Override` (or a multi-line
    `@Foo(...)`) still binds -- the exact gap
    tests/test_symbols_java_gaps.py's
    test_javadoc_separated_by_annotation_now_binds_and_the_stale_sentence_is_gone
    pins.

    `raw_lines`/`blanked_lines`/`line_offsets`: the
    caller's ONE-per-extraction "\\n"-split of `text` and of its
    comment/string-blanked twin, plus the cumulative line-start offset
    table over the same text (_line_start_offsets) -- the three always
    travel together, computed once in _java_declarations and threaded
    through _java_constructor_decls to every java call site. This
    function runs once PER DECLARATION, so any whole-prefix pass here
    (a re-blank, a prefix slice, a prefix split) makes java extraction
    O(declarations x filesize); bisecting `decl_start_idx` to its line
    index and walking the SHARED lists upward keeps it linear -- the
    per-declaration work is bounded by the annotation region and doc
    block actually walked, and the walk never reads a line at or below
    the declaration's own. `None` for all three (every JS/TS call site)
    keeps the local prefix-split path, byte-identical behavior.

    `blanked_text`: the fallback tier between the two, for a direct
    caller holding its own already-computed blanked view of the SAME
    `text` but no split lists. blank() is length-and-newline-preserving,
    so `blanked_text[:decl_start_idx]` is byte-identical to re-blanking
    `text[:decl_start_idx]` for every span that closes before
    `decl_start_idx` -- an O(prefix) slice per call, which is why the
    java extraction path passes the split lists above instead. With no
    view at all, the annotation walk re-blanks the prefix locally."""
    start_marker, end_marker = markers
    if raw_lines is not None:
        # bisect the declaration offset to its line index; the walk
        # starts one line ABOVE it and only ever moves upward, so the
        # shared full-file lists are handed over unsliced.
        decl_line = bisect.bisect_right(line_offsets, decl_start_idx) - 1
        before_lines = raw_lines
        i = decl_line - 1
    else:
        before_lines = text[:decl_start_idx].split("\n")[:-1]   # drop partial line
        i = len(before_lines) - 1
    if skip_annotations:
        # The annotation-region walk runs over a
        # comment/string-BLANKED view, never the raw text -- a `)` or
        # `(` sitting inside a string literal (`@Foo(":-)")`) must not
        # perturb the paren-deficit accounting. blank() is
        # length-and-newline-preserving, so the line-INDEX
        # _java_annotation_skip returns is a valid offset into the RAW
        # `before_lines` used below regardless of which view it walked.
        # The view is the caller's shared split list when given (one
        # split per extraction), sliced from `blanked_text` when only
        # that view exists, re-blanked locally when no caller view
        # exists at all.
        if blanked_lines is not None:
            blanked_before_lines = blanked_lines
        elif blanked_text is not None:
            blanked_before_lines = (
                blanked_text[:decl_start_idx].split("\n")[:-1])
        else:
            blanked_before_lines = _blank_lang(
                text[:decl_start_idx], "java").split("\n")[:-1]
        i = _java_annotation_skip(blanked_before_lines, i)
    while i >= 0 and before_lines[i].strip() == "":
        i -= 1
    if i < 0 or not before_lines[i].rstrip().endswith(end_marker):
        return ""
    end_line = i
    while i >= 0 and start_marker not in before_lines[i]:
        i -= 1
    if i < 0:
        return ""
    block = "\n".join(before_lines[i:end_line + 1])
    block = block.replace(start_marker, "").replace(end_marker, "")
    cleaned = []
    for ln in block.split("\n"):
        ln = ln.strip()
        if ln.startswith("*"):
            ln = ln[1:].strip()
        cleaned.append(ln)
    return _first_sentence(" ".join(c for c in cleaned if c))


def _doc_above_line_prefix(text: str, decl_start_idx: int, prefix: str) -> str:
    """The CONTIGUOUS comment-prefixed block directly above (shell `#`,
    SQL `--`) — no blank-line skip (unlike javadoc/JSDoc): "directly
    above" means directly above."""
    before_lines = text[:decl_start_idx].split("\n")[:-1]
    i = len(before_lines) - 1
    collected = []
    while i >= 0 and before_lines[i].strip().startswith(prefix):
        collected.append(before_lines[i].strip()[len(prefix):].strip())
        i -= 1
    collected.reverse()
    return _first_sentence(" ".join(collected)) if collected else ""


def _python_doc_below(raw_text: str, after_colon_idx: int) -> str:
    """The docstring immediately inside a Python def/class body — the
    FIRST statement, not a comment above (Python's own convention, unlike
    every other tier here)."""
    rest = raw_text[after_colon_idx:].split("\n")
    i = 0
    while i < len(rest) and rest[i].strip() == "":
        i += 1
    if i >= len(rest):
        return ""
    first = rest[i].strip()
    for q in ('"""', "'''"):
        if first.startswith(q):
            body = first[len(q):]
            if q in body:
                return _first_sentence(body.split(q)[0])
            acc = [body]
            j = i + 1
            while j < len(rest):
                if q in rest[j]:
                    acc.append(rest[j].split(q)[0])
                    break
                acc.append(rest[j])
                j += 1
            return _first_sentence("\n".join(acc))
    return ""


# ===========================================================================
# Tier 1 — JSP <%! %> Java, and Tier 1b — .java at file scope.
# The SAME declaration grammar for both: a JSP
# scriptlet declaration block is just a span of Java text with an absolute
# line offset; a .java file is that same span starting at line 1.
# ===========================================================================

# Matches real Java, not just the textbook
# "[vis] [static] Type name(" shape --
#  - modifiers include final/synchronized/abstract/native TOO, but at
#    least one of public/private/protected/static is REQUIRED outside a
#    named type body's immediate depth (checked after the match, in code --
#    a regex can't express "at least one of this subset" inside an open
#    repetition cleanly);
#  - the return type may be dotted (java.util.List), generic with
#    BALANCED nesting up to 3 levels deep (Map<String, List<Integer>>),
#    and array-bracketed any number of times (String[][]);
#  - an optional generic-METHOD type-parameter list (<T>) is allowed
#    between the modifiers and the return type (public <T> T identity(T x)).
# The single word-tuple both the modifier REGEX and the modifier SET are
# built from, so the phantom-return-type guard below checks the same word
# list the regex matches -- one origin, no drift possible between the
# two views.
# `default` (an interface's default method) and `strictfp` are legal JLS
# method modifiers: neither word can
# ever be a return type, so the modifier-words guard below covers the
# same backtracking shape for them that it covers for every other
# modifier, and a declaration carrying them is read (`default void n() {}`
# -- the most common modern-Java interface member -- would otherwise
# match nothing at all).
_JAVA_MODIFIER_WORDS = ("public", "private", "protected", "static", "final",
                        "synchronized", "abstract", "native", "default",
                        "strictfp")
_JAVA_MODIFIER_WORDS_SET = frozenset(_JAVA_MODIFIER_WORDS)
_JAVA_ALL_MODIFIERS = r"(?:" + "|".join(_JAVA_MODIFIER_WORDS) + r")"
_JAVA_REQUIRED_MODIFIERS = {"public", "private", "protected", "static"}
# a balanced <...> up to 3 levels deep -- Python's re has no true
# recursion, and real Java code essentially never nests generics deeper
# than this.
_JAVA_GENERIC = r"<(?:[^<>]|<(?:[^<>]|<[^<>]*>)*>)*>"
_JAVA_TYPE = (r"(?:[A-Za-z_$][\w$]*\.)*[A-Za-z_$][\w$]*"
             rf"(?:{_JAVA_GENERIC})?(?:[ \t]*\[[ \t]*\])*")

# `mods` is `*` (zero-or-more), not `+` (one-or-more) -- a fully
# modifier-less method must be able to match this regex STRUCTURALLY at
# all before _java_declarations' own depth gate can decide whether to
# admit it. THE ADJACENCY INVARIANT is the real false-positive guard:
# `ret` and `name` are two SEPARATE
# tokens joined by nothing but `[ \t]+`/`[ \t]*`, so `x = make(` (no
# second token before the paren), a bare enum constant `ACTIVE(1)` (only
# one token before the paren), and `@Annotation(...)` (starts with `@`,
# not an identifier char _JAVA_TYPE can even begin matching) all
# fail to match REGARDLESS of how many modifiers are required -- pinned
# by a test, not merely asserted (see
# tests/test_symbols_java_d2_closures.py). A statement-position false
# positive the zero-modifier form DOES admit structurally (`return foo();` inside
# a method body: ret="return", name="foo", direct paren) is caught by
# TWO independent guards: _JAVA_KEYWORD_RETURNS below (unconditional,
# every match), and separately the depth gate in _java_declarations
# (a method body is never a named span's own immediate depth).
_JAVA_DECL_START = re.compile(
    r"(?m)^[ \t]*(?P<mods>(?:" + _JAVA_ALL_MODIFIERS + r"[ \t]+)*)"
    rf"(?:{_JAVA_GENERIC}[ \t]+)?"
    rf"(?P<ret>{_JAVA_TYPE})[ \t]+"
    r"(?P<name>[A-Za-z_$][\w$]*)[ \t]*\("
)
# Matches the four Java type-declaration keywords (`class`, `interface`,
# `enum`, `record`), and the modifier alternation includes `sealed`/`non-sealed`.
# `kind` is a captured group (the literal keyword matched) rather than a
# hardcoded "class" at the call site -- 'record' ALSO being in
# _JAVA_KEYWORD_RETURNS above is an intentionally ORTHOGONAL guard against
# the phantom-method reading: a
# MODIFIER-CARRYING `public record Point(...) {` structurally matches
# BOTH this regex (as kind="record", correct) AND _JAVA_DECL_START
# (mods="public ", ret="record", name="Point"); only
# the keyword-returns rejection stops the second, spurious reading --
# the depth gate does NOT, because a modifier-carrying match is admitted
# at any depth by construction (the gate only ever admits modifier-less
# matches; it never removes one). See
# test_record_declaration_now_emits_a_record_symbol_and_the_stale_sentence_is_gone
# for the pin.
# `strictfp` is a legal JLS class modifier -- admitted here because without it a
# `public strictfp class Foo` header matches nothing at all, which both
# suppresses the class SYMBOL (and with it the span walk that admits the
# class's constructor and package-private members) and lets edges.py's
# header-derived import-region bound fall open to the whole file.
_JAVA_CLASS_MODIFIERS = (r"(?:public|private|protected|static|final|abstract|"
                         r"sealed|non-sealed|strictfp)")
_JAVA_TYPE_KIND = r"(?:class|interface|enum|record)"
_JAVA_CLASS_DECL = re.compile(
    r"(?m)^[ \t]*(?P<mods>(?:" + _JAVA_CLASS_MODIFIERS + r"[ \t]+)*)"
    rf"(?P<kind>{_JAVA_TYPE_KIND})[ \t]+(?P<name>[A-Za-z_$][\w$]*)"
)
_MAX_SIG_LINES = 8


def _line_offset(text: str, start_idx: int, n_lines: int) -> int:
    idx = start_idx
    for _ in range(n_lines):
        nxt = text.find("\n", idx)
        if nxt == -1:
            return len(text)
        idx = nxt + 1
    return idx


def _java_visibility(mods: str, enclosing_kind: str | None = None) -> str:
    """public/private/protected when that modifier is present in the
    captured modifier text; "package" -- Java's true default -- when
    none of the three is. The SAME rule for a method's modifier list and
    a class's.

    `enclosing_kind` (CONTEXT-AWARE visibility): when
    none of the three explicit keywords is present AND the declaration
    sits directly inside an `interface` body, Java's OWN default for an
    interface member (method or constant) is implicitly PUBLIC, not
    package-private -- the one kind-specific carve-out; every other
    enclosing kind (or no known enclosing span at all) keeps the true
    "package" default."""
    if "public" in mods:
        return "public"
    if "private" in mods:
        return "private"
    if "protected" in mods:
        return "protected"
    if enclosing_kind == "interface":
        return "public"
    return "package"


# ===========================================================================
# The class-body walker. A single linear
# brace-depth pass over already-blanked Java text, yielding NAMED
# type-body spans (class/interface/enum/record, or ONE
# synthetic span standing in for a JSP <%! %> body, which IS class-member
# context by JSP semantics). The depth gate and the constructor
# search both consume this; a JSP <%! %> body without it falls back to
# flat, depth-unaware grammar (no span map -- see
# JAVA_SPAN_WALK_FALLBACKS below).
#
# STATED FAILURE MODE (never a crash, never a guess): an unmatched
# `}` (depth would drop below where the walk started) or an unclosed `{`
# still open at EOF -- for EITHER cause the walker returns None for the
# WHOLE file/span, never a partial map; the caller falls back to flat,
# depth-unaware extraction (modifier-less members unread), and
# JAVA_SPAN_WALK_FALLBACKS records which shape tripped it.
# ===========================================================================

JAVA_SPAN_WALK_FALLBACKS = Counter()

# The counter above says HOW OFTEN the walker fell back; these samples say
# WHERE. The walker itself never knows a uid (it reads bare blanked text),
# so build_file_plane inserts the scanned file's uid whenever a file's own
# extraction grew the counter -- IN SORTED ORDER, capped at insert time, so
# the surviving names are the CAP smallest uids and never a function of the
# order the directory walk happened to hand them over (see that site's own
# note: an arrival-order cap makes the same repo emit a different five on a
# different platform) -- and grows the FILES tally below on every such
# file, capped or not. The tally is the
# true count of attributed files, which the event counter cannot stand in
# for (events and files are different units: one file can trip twice), so
# emission can state the remainder the cap cut -- the same
# cap-states-its-remainder idiom as edges.py's parse_error_files:
# "java_span_fallback_samples" (sorted, only when nonempty) rides with
# "java_span_fallback_files" (the tally) plus, only when the cap bit,
# "java_span_fallback_samples_omitted" (tally minus cap). All cleared
# beside the counter at build_symbols_artifact entry -- one lifecycle
# (a direct build_file_plane caller accumulates residue that the next
# artifact entry clears).
JAVA_SPAN_WALK_FALLBACK_SAMPLE_CAP = 5
JAVA_SPAN_WALK_FALLBACK_SAMPLES = []
JAVA_SPAN_WALK_FALLBACK_FILES = 0


def _java_body_open_idx(blanked: str, after_idx: int) -> int | None:
    """From `after_idx` (just after a type header's own NAME), find the
    index of that header's own body-opening `{`. The header match never
    anchors on `{` itself -- this walks forward past an optional
    generic type-parameter list (`Box<T>`) and, ONLY for a record header,
    the record's own compact parameter list, BALANCED-PAREN-skipped
    WHOLESALE (`record P(@Foo({..}) int x) {`: an annotation-array's own
    nested `{...}` living inside that `(...)` is never mistaken for the
    body -- paren-balance tracking is blind to braces, so it skips clean
    past them), then scans forward over the `extends`/`implements`/
    `permits` clause to the body's own `{`. That clause is NOT brace-free
    in general: a JSR-308 type-use annotation with an array element value
    (`implements @Anno({1, 2}) Bar {`) legally puts braces inside the
    clause -- but only ever inside a `(...)` group, so the scan tracks
    PAREN nesting and accepts a `{` only at paren depth 0 (generics carry
    no braces at all). Without that accounting the annotation array's own
    `{` would be taken as the body-open, silently mis-spanning the class body
    while brace DEPTH stayed balanced -- so the fallback counter would record
    nothing. None means the header's own shape never resolves (an
    unterminated `<...>`/`(...)`, an unbalanced clause paren, or EOF
    before any depth-0 `{`) -- folded into the SAME fail-closed span-map
    rule as an unbalanced body."""
    n = len(blanked)
    i = after_idx
    while i < n and blanked[i] in " \t\n":
        i += 1
    if i < n and blanked[i] == "<":
        m = re.match(_JAVA_GENERIC, blanked[i:])
        if m is None:
            return None
        i += m.end()
        while i < n and blanked[i] in " \t\n":
            i += 1
    if i < n and blanked[i] == "(":
        matched, consumed = _capture_balanced(blanked[i:])
        if matched is None:
            return None
        i += consumed
    paren_depth = 0
    while i < n:
        ch = blanked[i]
        if ch == "(":
            paren_depth += 1
        elif ch == ")":
            paren_depth -= 1
        elif ch == "{" and paren_depth == 0:
            return i
        i += 1
    return None


def _java_headers_and_body_opens(blanked: str):
    """{body_open_idx: (kind, name, header_start_idx)} for every
    class/interface/enum/record header in `blanked`, or None if any
    header's own body-open never resolves (_java_body_open_idx)."""
    headers = {}
    for m in _JAVA_CLASS_DECL.finditer(blanked):
        body_open = _java_body_open_idx(blanked, m.end())
        if body_open is None:
            return None
        headers[body_open] = (m.group("kind"), m.group("name"), m.start())
    return headers


def _java_span_walk(blanked: str, *, start_depth: int = 0, headers=None):
    """The shared linear brace-depth walker for a whole .java file
    (start_depth=0) and a <%! %> body already inside one synthetic
    open brace (start_depth=1). `headers` maps a body-open index to
    (kind, name, header_start_idx) -- every `{` NOT in that map opens an
    anonymous (unnamed) frame, still depth-tracked so a declaration
    nested inside one (a method body, an anonymous class, a lambda) is
    never mistaken for a named span's own IMMEDIATE depth.

    Returns (spans, breakpoints) or None -- see the module comment above
    for the stated failure mode. `breakpoints` is a (position, depth)
    list in increasing-position order, read by _depth_at via bisect."""
    headers = headers or {}
    spans = []
    stack = []
    depth = start_depth
    breakpoints = [(0, start_depth)]
    for i, ch in enumerate(blanked):
        if ch == "{":
            depth += 1
            breakpoints.append((i + 1, depth))
            hdr = headers.get(i)
            if hdr is not None:
                kind, name, header_start = hdr
                stack.append({"kind": kind, "name": name, "depth": depth,
                              "start_line": blanked.count("\n", 0, header_start) + 1,
                              "body_start": i + 1})
            else:
                stack.append(None)
        elif ch == "}":
            depth -= 1
            breakpoints.append((i + 1, depth))
            if depth < start_depth:
                JAVA_SPAN_WALK_FALLBACKS["unmatched_close_brace"] += 1
                return None
            frame = stack.pop()
            if frame is not None:
                frame["body_end"] = i
                spans.append(frame)
    if depth != start_depth or stack:
        JAVA_SPAN_WALK_FALLBACKS["unclosed_open_brace"] += 1
        return None
    return spans, breakpoints


def _java_type_body_spans(blanked: str):
    """Public entry: a whole .java file (or a .java-shaped span
    starting at depth 0). Returns (spans, breakpoints) or None."""
    headers = _java_headers_and_body_opens(blanked)
    if headers is None:
        JAVA_SPAN_WALK_FALLBACKS["header_body_open_unresolved"] += 1
        return None
    return _java_span_walk(blanked, headers=headers)


def _jsp_scriptlet_span_walk(body_blanked: str):
    """The synthetic span: a <%! %> body IS class-member context by
    JSP semantics, modeled as ONE synthetic span (kind
    "jsp_scriptlet_body", no class name of its own -- constructor search
    never runs against it) wrapping the WHOLE body at depth 1, as if it
    were already inside one opened `{` -- so the admission logic (a
    modifier-less member at a named span's immediate depth) covers Tier
    1 exactly like Tier 1b. Any real nested type header declared inside
    the scriptlet body still gets its OWN named span at depth 2, found
    the same way as a whole .java file. Returns (spans, breakpoints) or None -- same
    fail-closed rule."""
    headers = _java_headers_and_body_opens(body_blanked)
    if headers is None:
        JAVA_SPAN_WALK_FALLBACKS["header_body_open_unresolved"] += 1
        return None
    walked = _java_span_walk(body_blanked, start_depth=1, headers=headers)
    if walked is None:
        return None
    spans, breakpoints = walked
    synthetic = {"kind": "jsp_scriptlet_body", "name": None, "depth": 1,
                "start_line": 1, "body_start": 0, "body_end": len(body_blanked)}
    return [synthetic] + spans, breakpoints


def _depth_at(breakpoints: list, pos: int) -> int:
    """The brace depth immediately covering `pos`, read off the walker's
    own (position, depth-after) breakpoint list (strictly increasing in
    position by construction) via bisect for the last breakpoint at or
    before `pos`."""
    idx = bisect.bisect_right(breakpoints, (pos, float("inf"))) - 1
    return breakpoints[idx][1]


def _enclosing_span_at_immediate_depth(spans: list, breakpoints: list,
                                       pos: int) -> dict | None:
    """The one named span (a class/interface/enum/record body, or the
    JSP synthetic scriptlet span) whose body DIRECTLY contains `pos` --
    not one merely enclosing it through a deeper, unnamed block (a
    method body, an anonymous class, a lambda). Spans nest properly by
    construction (one linear brace walk), so at most one can have both
    `body_start <= pos < body_end` AND its own interior `depth` equal to
    the depth actually measured at `pos` -- when a deeper unnamed `{` is
    open at `pos`, the measured depth exceeds every enclosing named
    span's own depth and this returns None (the anonymous-class/
    method-body exclusion falls out of this check for free)."""
    d = _depth_at(breakpoints, pos)
    for span in spans:
        if span["depth"] == d and span["body_start"] <= pos < span["body_end"]:
            return span
    return None


_JAVA_ANNOTATION_NAME = re.compile(
    r"^@[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*")


def _java_annotation_line_is_alone(line: str) -> bool:
    """True when `line` (already comment/string-blanked,
    already .strip()'d) is NOTHING but annotations -- one or more `@Name`
    groups, each optionally followed by a parenthesized argument list,
    consumed in a loop: the line is exhausted (True), or an annotation's
    `(` never closes on this line (True -- a genuine multi-line-
    continuation opener; real Java code never puts a second declaration's
    tokens after an unclosed paren on the same line), or a NON-annotation
    token remains (False). Stacking several annotations on one physical
    line (`@Override @SuppressWarnings("x")`) is ordinary Java and must
    stay a walkable annotation line; a line that merely BEGINS with an
    annotation and then carries a real declaration too, e.g.
    `@Autowired private Repo repo;`, is still rejected -- the exact shape
    that would otherwise be walked over as if it were a bare annotation,
    silently binding the field's own javadoc to the member below it instead."""
    rest = line
    while True:
        m = _JAVA_ANNOTATION_NAME.match(rest)
        if not m:
            return False
        rest = rest[m.end():].lstrip()
        if rest == "":
            return True
        if rest.startswith("("):
            matched, consumed = _capture_balanced(rest)
            if matched is None:
                return True   # unclosed on this line -- a continuation opener
            rest = rest[consumed:].lstrip()
            if rest == "":
                return True
        # anything left must be the NEXT annotation on the same line --
        # the loop's match() rejects any other token.


def _java_annotation_skip(before_lines: list, i: int) -> int:
    """Walk `i` upward over a contiguous
    ANNOTATION REGION directly above a declaration -- lines starting
    with `@`, plus the continuation lines of an annotation whose own
    parens are not yet closed on the line that opens it (a run of
    pure-continuation lines is only ever consumed once the running
    deficit of unmatched `)` it carries resolves back to zero on a line
    that itself starts with `@` -- confirming the WHOLE run really is
    one annotation, never a partial/guessed one). Bounded by a blank
    line or a line that is neither state, NEVER by a line count.
    Returns the new index (unchanged from `i` when nothing above it is
    part of a region).

    `before_lines` is expected to already be a comment/string-BLANKED
    view: the paren-deficit accounting below
    must never count a `)`/`(` sitting inside a string literal or
    comment. The line-alone check additionally
    requires the anchor line to be NOTHING but the annotation itself --
    `line.startswith("@")` alone can't tell an annotation-only line
    apart from a complete, annotated DECLARATION on one line (both
    start with `@` and both can have a zero paren deficit); only
    _java_annotation_line_is_alone tells them apart."""
    deficit = 0
    j = i
    confirmed = i
    while j >= 0:
        line = before_lines[j].strip()
        if line == "":
            break
        deficit += line.count(")") - line.count("(")
        if deficit <= 0:
            if line.startswith("@") and _java_annotation_line_is_alone(line):
                confirmed = j - 1
                deficit = 0
                j -= 1
                continue
            break
        j -= 1
    return confirmed


def _java_ctor_pattern(name: str) -> re.Pattern:
    """A constructor's OWN shape -- no return type at all
    (`Modifiers? ClassName(...)`, an optional generic `<T>` allowed
    between modifiers and the name, same as a generic METHOD). Built
    per-span: `name` must equal that span's OWN name exactly, which is
    what keeps this from ever matching a same-shaped call/declaration
    belonging to some other type."""
    return re.compile(
        r"(?m)^[ \t]*(?P<mods>(?:" + _JAVA_ALL_MODIFIERS + r"[ \t]+)*)"
        rf"(?:{_JAVA_GENERIC}[ \t]+)?"
        r"(?P<name>" + re.escape(name) + r")[ \t]*\(")


def _java_compact_ctor_pattern(name: str) -> re.Pattern:
    """A RECORD's compact constructor -- `Modifiers? RecordName {`,
    no parameter list at all (Java forbids one here). Only ever searched
    within a `kind == "record"` span."""
    return re.compile(
        r"(?m)^[ \t]*(?P<mods>(?:" + _JAVA_ALL_MODIFIERS + r"[ \t]+)*)"
        r"(?P<name>" + re.escape(name) + r")[ \t]*\{")


def _java_constructor_decls(blanked: str, raw: str, base_line: int,
                            span: dict, breakpoints: list, *,
                            raw_lines: list | None = None,
                            blanked_lines: list | None = None,
                            line_offsets: list | None = None) -> list:
    """Searched WITHIN this span's own body text and at
    its immediate depth only (a real Java constructor is never legal
    anywhere else -- never nested inside a method body, never inside a
    different type). Emits kind "constructor" -- the identity-join skip
    (symbol_lookup, below) excludes this kind so a class and its own
    constructor sharing one bare name never collide into a false
    "ambiguous" match. The three line-list kwargs are
    _java_declarations' own per-extraction split of the SAME blanked/raw
    pair, forwarded to _doc_above_block and read for line numbers (see
    _doc_above_block's linearity note); a caller passing none gets a
    local split of this span, same outputs."""
    if raw_lines is None:
        raw_lines = raw.split("\n")
        blanked_lines = blanked.split("\n")
        line_offsets = _line_start_offsets(raw_lines)
    out = []
    name = span["name"]
    for m in _java_ctor_pattern(name).finditer(
            blanked, span["body_start"], span["body_end"]):
        if _depth_at(breakpoints, m.start()) != span["depth"]:
            continue
        open_idx = m.end() - 1
        decl_line_start = blanked.rfind("\n", 0, m.start()) + 1
        window_end = _line_offset(blanked, decl_line_start, _MAX_SIG_LINES)
        matched, consumed = _capture_balanced(blanked[open_idx:window_end])
        truncated = matched is None
        end_idx = open_idx + (consumed if truncated else len(matched))
        sig = re.sub(r"\s+", " ", raw[m.start():end_idx]).strip()
        line_no = base_line + bisect.bisect_right(line_offsets, m.start()) - 1
        sym = {"name": name, "kind": "constructor", "signature": sig,
              "line": line_no,
              "doc": _doc_above_block(raw, m.start(), skip_annotations=True,
                                      raw_lines=raw_lines,
                                      blanked_lines=blanked_lines,
                                      line_offsets=line_offsets),
              "visibility": _java_visibility(m.group("mods"))}
        if truncated:
            sym["truncated"] = True
        out.append(sym)
    if span["kind"] == "record":
        for m in _java_compact_ctor_pattern(name).finditer(
                blanked, span["body_start"], span["body_end"]):
            if _depth_at(breakpoints, m.start()) != span["depth"]:
                continue
            end_idx = m.end() - 1     # up to, not including, the `{`
            sig = re.sub(r"\s+", " ", raw[m.start():end_idx]).strip()
            line_no = base_line + bisect.bisect_right(line_offsets, m.start()) - 1
            out.append({
                "name": name, "kind": "constructor", "signature": sig,
                "line": line_no,
                "doc": _doc_above_block(raw, m.start(), skip_annotations=True,
                                        raw_lines=raw_lines,
                                        blanked_lines=blanked_lines,
                                        line_offsets=line_offsets),
                "visibility": _java_visibility(m.group("mods"))})
    return out


def _java_declarations(blanked: str, raw: str, base_line: int,
                       span_walk=None) -> list:
    """blanked/raw are the SAME span (a <%! %> block body, or a whole .java
    file), same length; base_line is the 1-based line number of the span's
    first character. `span_walk` is this same text's own (spans,
    breakpoints) pair from _java_type_body_spans/_jsp_scriptlet_span_walk,
    or None when the walker found an unbalanced shape -- callers pass
    None for span_walk and get flat, depth-unaware
    behavior (the stated fallback: every modifier-less match is
    unread). Returns
    method/constructor/class/interface/enum/record symbol dicts,
    absolute lines."""
    spans, breakpoints = span_walk if span_walk else ([], None)
    # ONE "\n"-split of each view and one line-offset
    # table per extraction -- _doc_above_block runs once per declaration
    # and works from these shared structures instead of slicing/splitting
    # the whole prefix on every call (see its docstring's linearity
    # note), and every line_no below reads the table by bisect (the line
    # index of a match offset equals the newline count before it, by the
    # table's construction) instead of re-counting the prefix per match.
    # blanked and raw are the same length, so one offset table serves
    # both lists.
    raw_lines = raw.split("\n")
    blanked_lines = blanked.split("\n")
    line_offsets = _line_start_offsets(raw_lines)
    out = []
    for m in _JAVA_DECL_START.finditer(blanked):
        mods_words = set(m.group("mods").split())
        has_required = bool(mods_words & _JAVA_REQUIRED_MODIFIERS)
        enclosing = (_enclosing_span_at_immediate_depth(spans, breakpoints, m.start())
                    if breakpoints is not None else None)
        if not has_required and enclosing is None:
            # Modifier-less (or only final/synchronized/
            # abstract/native), and not at a named span's immediate
            # depth (or no span map at all this file) -- unread. A
            # modifier-CARRYING match is never
            # gated on `enclosing` at all (see below) -- it
            # matches at any depth.
            continue
        ret = m.group("ret")
        if ret in _JAVA_KEYWORD_RETURNS:
            continue          # the statement-position guard -- unconditional
        if ret in _JAVA_MODIFIER_WORDS_SET:
            # Because `mods` is
            # `*`, not `+`, a modifier-carrying, no-arg-shaped
            # constructor (`public Widget()`) fails the greedy match on
            # `ret [ \t]+ name (` (no whitespace before the paren) and
            # backtracks `mods` to empty, binding `ret` to the modifier
            # word itself and `name` to the class name -- a modifier can
            # never be a return type in legal Java, so this rejection is
            # unconditional (not gated on has_required/enclosing) and is
            # what keeps `_JAVA_ALL_MODIFIERS` derived from the SAME
            # word-tuple as this set actually load-bearing. Revert this
            # guard and `public Widget() {}` mints a second, phantom
            # symbol named "Widget" with kind "method" alongside the
            # real kind "constructor" row from the loop below.
            continue
        name = m.group("name")
        open_idx = m.end() - 1
        decl_line_start = blanked.rfind("\n", 0, m.start()) + 1
        window_end = _line_offset(blanked, decl_line_start, _MAX_SIG_LINES)
        matched, consumed = _capture_balanced(blanked[open_idx:window_end])
        truncated = matched is None
        end_idx = open_idx + (consumed if truncated else len(matched))
        sig = re.sub(r"\s+", " ", raw[m.start():end_idx]).strip()
        line_no = base_line + bisect.bisect_right(line_offsets, m.start()) - 1
        vis = _java_visibility(m.group("mods"), enclosing["kind"] if enclosing else None)
        sym = {"name": name, "kind": "method", "signature": sig,
              "line": line_no,
              "doc": _doc_above_block(raw, m.start(), skip_annotations=True,
                                      raw_lines=raw_lines,
                                      blanked_lines=blanked_lines,
                                      line_offsets=line_offsets),
              "visibility": vis}
        if truncated:
            sym["truncated"] = True
        out.append(sym)

    # Constructors -- a shape METHOD matching above can
    # never produce, because the modifier-word guard above rejects any
    # match whose captured `ret` backtracked onto the modifier itself.
    # Without that guard, a
    # modifier-carrying constructor like `public Widget() {}` is NOT
    # structurally invisible to _JAVA_DECL_START -- `mods` (`*`,
    # zero-or-more) backtracks to empty and `ret` binds to "public",
    # producing a phantom kind "method" row for the same declaration.
    # With the guard in place the invariant holds: a real
    # constructor has no return type at all, so it is never read as a
    # method regardless of modifiers -- constructors are searched
    # per named span, never globally.
    for span in spans:
        if span.get("name") is None:
            continue          # the JSP synthetic span has no class name
        out.extend(_java_constructor_decls(blanked, raw, base_line, span,
                                           breakpoints,
                                           raw_lines=raw_lines,
                                           blanked_lines=blanked_lines,
                                           line_offsets=line_offsets))

    for m in _JAVA_CLASS_DECL.finditer(blanked):
        name = m.group("name")
        kind = m.group("kind")
        line_no = base_line + bisect.bisect_right(line_offsets, m.start()) - 1
        out.append({"name": name, "kind": kind,
                    "signature": f"{kind} {name}", "line": line_no,
                    "doc": _doc_above_block(raw, m.start(), skip_annotations=True,
                                            raw_lines=raw_lines,
                                            blanked_lines=blanked_lines,
                                            line_offsets=line_offsets),
                    "visibility": _java_visibility(m.group("mods"))})
    return out


_JSP_SCRIPTLET_DECL = re.compile(r"<%!(.*?)%>", re.S)


def extract_jsp_symbols(raw_text: str) -> list:
    """<%! %> declaration blocks are found in the TOP-
    LEVEL-blanked text (only <%-- --%> removed -- an apostrophe in page
    prose or "https://" in an href cannot corrupt anything here, and a
    block hidden inside a JSP comment is correctly invisible), then full
    Java string+comment blanking is applied to EACH block's body alone
    before running the shared declaration grammar on it. Each
    body's own (spans, breakpoints) pair (_jsp_scriptlet_span_walk) is
    built and threaded through so the depth gate covers Tier 1 exactly
    like Tier 1b."""
    top_blanked = _jsp_top_level_blank(raw_text)
    out = []
    for m in _JSP_SCRIPTLET_DECL.finditer(top_blanked):
        body_start, body_end = m.start(1), m.end(1)
        base_line = top_blanked.count("\n", 0, body_start) + 1
        raw_body = raw_text[body_start:body_end]
        body_blanked = _blank_lang(raw_body, "java")
        span_walk = _jsp_scriptlet_span_walk(body_blanked)
        out.extend(_java_declarations(body_blanked, raw_body, base_line, span_walk))
    out.sort(key=lambda s: (s["line"], s["name"]))
    return out


def extract_java_symbols(raw_text: str) -> list:
    """Tier 1b: '.java at file scope' -- the SAME grammar with no <%! %>
    gate, free because the declaration regex is shared.
    The file's own (spans, breakpoints) pair (_java_type_body_spans)
    is built once and threaded through."""
    blanked = _blank_lang(raw_text, "java")
    span_walk = _java_type_body_spans(blanked)
    out = _java_declarations(blanked, raw_text, 1, span_walk)
    out.sort(key=lambda s: (s["line"], s["name"]))
    return out


_JAVA_PACKAGE_DECL = re.compile(
    r"(?m)^[ \t]*package[ \t]+(?P<name>[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*)"
    r"[ \t]*;")


def java_package(raw_text: str) -> str:
    """the file's own `package` declaration,
    read from FULLY blanked text (comments and string/text-block content
    never mistaken for a real declaration) -- the empty string for the
    default (unnamed) package, never a sentinel. Java allows at most one
    package statement, always before any type declaration, so the FIRST
    match is definitive. Consumed by build_file_plane, which folds a
    non-empty result into the file row as an ADDITIVE "package" key
    (omitted outright for the default package -- absent-is-not-false),
    the SAME pattern "desc"/"prefix" already use there."""
    blanked = _blank_lang(raw_text, "java")
    m = _JAVA_PACKAGE_DECL.search(blanked)
    return m.group("name") if m else ""


# ===========================================================================
# Tier 2 — JavaScript / TypeScript: arrow-function assignments, ES
# class declarations + their members, and a first TS surface (interface/
# type/enum declarations, typed signatures captured as written). See
# BLIND_SENTENCES for exactly what still isn't read.
# ===========================================================================

_JS_FUNC_DECL = re.compile(r"\bfunction\s+([A-Za-z_$][\w$]*)\s*\(")
_JS_OBJ_METHOD = re.compile(r"(?m)^[ \t]*([A-Za-z_$][\w$]*)\s*:\s*function\s*\(")
# A script makes a function page-wide by assigning an anonymous function expression to a property of the
# global object:  window.<name> = function (<parameters>) { ... }
# "window" stands as a word of its own, the property is one identifier straight after the dot (a letter,
# "_" or "$", then word characters or "$"), and white space, line ends included, may stand around the "="
# and before the parameter list's "(". Group 1 is the name. Read with re.VERBOSE, so the pattern's own
# spaces only separate its parts.
_JS_IDENT = r"[A-Za-z_$][\w$]*"
_JS_WINDOW_ASSIGN = re.compile(r"\b window \. (" + _JS_IDENT + r") \s* = \s* function \s* \(", re.VERBOSE)

# A declared name's optional TypeScript type, then its "=": spaces or tabs, then ": <type>" up to the "=" when a type
# is written. The type's one run also holds the spaces around the type, so a long run of spaces on a line that never
# reaches "=" is given back one character at a time and the line fails in linear time.
_JS_TYPED_EQUALS = r"[ \t]*(?::[^=\n]+)?="

# Arrow-function assignments -- the parenthesized-parameter form
# ONLY. A bare single identifier without parens (`const f = x => x`) is
# deliberately not matched here; see BLIND_SENTENCES.
_JS_ARROW_ASSIGN = re.compile(
    r"(?m)^[ \t]*(?:export[ \t]+)?(?:const|let|var)[ \t]+"
    r"([A-Za-z_$][\w$]*)"
    + _JS_TYPED_EQUALS                       # optional TS type on the binding, then "="
    + r"[ \t]*(?:async[ \t]+)?\("           # then spaces, an optional "async", and the parameter list's "("
)
_JS_OBJ_PROP_ARROW = re.compile(
    r"(?m)^[ \t]*([A-Za-z_$][\w$]*)[ \t]*:[ \t]*(?:async[ \t]+)?\("
)
_JS_FIELD_ARROW = re.compile(
    r"(?m)^[ \t]*(?:static[ \t]+)?(?:readonly[ \t]+)?"
    r"(\#?[A-Za-z_$][\w$]*)"
    + _JS_TYPED_EQUALS                       # optional TS type on the field, then "="
    + r"[ \t]*(?:async[ \t]+)?\("           # then spaces, an optional "async", and the parameter list's "("
)

# ES class declarations + members.
_JS_CLASS_DECL = re.compile(
    r"(?m)^[ \t]*(?:export[ \t]+(?:default[ \t]+)?)?(?:abstract[ \t]+)?"
    r"class[ \t]+([A-Za-z_$][\w$]*)"
)
# An ANONYMOUS class expression
# with a heritage clause (`class extends Base {`) has no name of its own
# -- "extends" is the only word that can legally follow "class " at this
# regex's own anchor point without a real identifier between them, so it
# is the only guard this needs (e.g. a `class extends
# Base {` passed as a bare
# call argument). A truly bare anonymous class (`class {`, `export
# default class {`) never matches _JS_CLASS_DECL at all -- the regex
# requires an identifier-shaped token immediately after "class " -- so no
# separate guard is needed for that shape.
_JS_CLASS_NAME_NOT_NAMES = {"extends"}
# A class member's head: its modifier words, its name, optional type parameters in angle brackets, then the "(" that
# opens its parameter list. One run of spaces or tabs follows the name, and the type parameters carry the run after
# their closing ">" with them, so on a line where a long run after a name reaches no "(", each shorter run is refused
# within one character and the line fails in linear time.
_JS_CLASS_MEMBER = re.compile(
    r"(?m)^[ \t]*(?P<mods>(?:(?:static|async|get|set|public|private|"
    r"protected|readonly|abstract|override)[ \t]+)*)"
    r"(?P<name>\#?[A-Za-z_$][\w$]*)[ \t]*(?:<[^<>{}]*>[ \t]*)?\("
)
# names a member-shaped match ("NAME(...) {") must never be trusted as --
# every JS control-flow keyword that can be followed by "(...) {" (an
# `if`/`for`/`while`/... statement), plus "function" (an anonymous
# function EXPRESSION, `(function(x) { ... })(...)`, would otherwise read
# as a member literally named "function").
_JS_MEMBER_NOT_NAMES = {
    "if", "for", "while", "switch", "catch", "function", "do", "else",
    "try", "return", "throw", "new", "yield", "typeof", "instanceof",
    "in", "of", "void", "delete", "with", "finally", "class", "await",
}

# TS surface: interface/type/enum read by NAME only -- their
# bodies are not descended into as symbols (BLIND_SENTENCES).
_TS_INTERFACE_DECL = re.compile(
    r"(?m)^[ \t]*(?:export[ \t]+(?:default[ \t]+)?)?"
    r"interface[ \t]+([A-Za-z_$][\w$]*)"
)
_TS_TYPE_DECL = re.compile(
    r"(?m)^[ \t]*(?:export[ \t]+)?type[ \t]+([A-Za-z_$][\w$]*)"
)
_TS_ENUM_DECL = re.compile(
    r"(?m)^[ \t]*(?:export[ \t]+)?(?:const[ \t]+)?enum[ \t]+([A-Za-z_$][\w$]*)"
)


# A TS type-only import/export SPECIFIER -- `import {
# fold, type PanelPoint, pointAt } from "..."`, written across
# multiple lines so one specifier sits alone at the start of its own line
# (`  type Caption,`) -- has the EXACT line-start shape _TS_TYPE_DECL
# looks for ("type NAME"). E.g. `type Caption,` inside a
# multi-line `import { ... } from "./caption";`. So: TypeScript's own
# grammar requires a real type ALIAS to carry "=" (`type X = ...` is the
# only legal form, optionally after a generic `<...>` list) -- an import/
# export specifier is always followed by "," or "}" or "as" instead. This
# is the language's own rule, not a heuristic.
def _looks_like_real_type_alias(text: str, idx: int) -> bool:
    after_generics = _skip_generic_params(text, idx)
    n = len(text)
    i = after_generics
    while i < n and text[i] in " \t\n":
        i += 1
    return i < n and text[i] == "="


def _capture_balanced_delim(s: str, open_ch: str, close_ch: str):
    """_capture_balanced, generalized to any single-char delimiter pair --
    used only to find an interface/type body's matching '}' below. Every
    parenthesized-parameter tier in this file keeps using
    _capture_balanced directly (unchanged)."""
    depth = 0
    for i, ch in enumerate(s):
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return s[:i + 1], i + 1
    return None, len(s)


def _skip_generic_params(text: str, idx: int) -> int:
    """From `idx` (right after an
    interface/type/class name), skip optional whitespace and a balanced
    '<...>' generic parameter list, tracking ONLY '<'/'>' depth (a
    generic parameter list's own constraint or default can legally
    contain a balanced '{...}' -- `interface Wrapper<T extends { id:
    string }>`, `type Props<P = {}>` -- which must never be mistaken for
    the declaration's real body). Returns `idx` unchanged if no '<'
    follows, or if the '<...>' never balances (never guess past an
    unbalanced generic list; the caller's plain find("{", idx) then runs
    against the ORIGINAL idx).

    A
    generic parameter list's own constraint/default can legally contain
    an ARROW FUNCTION TYPE (`<T extends (...args: any) => any>`, `<T =
    () => void>`) -- the '>' half of that "=>" TOKEN is not a closing
    angle bracket at all, but a char-by-char scan would see it as one and
    close the list early (depth hit 0 on the wrong '>'), which would make
    _looks_like_real_type_alias miss the alias's REAL "=" just past the
    list's true end and wrongly discard it as an import specifier.
    So: treat "=>"
    as one indivisible token -- when the scan sees '=' immediately
    followed by '>', advance past BOTH characters without touching depth,
    so neither half of an arrow token can ever be mistaken for a bracket."""
    n = len(text)
    i = idx
    while i < n and text[i] in " \t\n":
        i += 1
    if i >= n or text[i] != "<":
        return idx
    depth = 0
    while i < n:
        if text[i] == "=" and i + 1 < n and text[i + 1] == ">":
            i += 2      # "=>" is one token, never a closer
            continue
        if text[i] == "<":
            depth += 1
        elif text[i] == ">":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return idx


def _mask_ts_type_bodies(blanked: str) -> str:
    """Space-blanks (length-and-newline-preserving) the BODY of every
    interface/type-alias-to-an-object declaration in `blanked`, so a TS
    function-TYPE property (`onClick: (event: Event) => void;` -- a type
    signature, never a real value) can never be misread as a real
    object-literal/class-field arrow-property ASSIGNMENT by
    _JS_OBJ_PROP_ARROW / _JS_FIELD_ARROW below -- only those two tiers
    read this masked copy. The interface/type NAME itself is still read
    from the UNMASKED text (its own regex, above, runs against `blanked`)
    -- only the members inside the body are the blind spot this masks."""
    spans = []
    for rx in (_TS_INTERFACE_DECL, _TS_TYPE_DECL):
        for m in rx.finditer(blanked):
            # Skip a generic parameter list FIRST -- its own
            # constraint/default may contain a "{" that is not the real
            # body (e.g. a `PanelProps<P = {}>` generic,
            # or a `Rows<... | { schema: ... }, ...>` family).
            search_from = _skip_generic_params(blanked, m.end())
            brace_idx = blanked.find("{", search_from)
            if brace_idx == -1:
                continue
            # a statement boundary (";" or a blank line) found BEFORE that
            # "{" means the "{" belongs to some LATER, unrelated
            # declaration (e.g. `type ID = string | number;` has no body
            # of its own at all) -- never mistake it for this one's.
            semi_idx = blanked.find(";", search_from)
            blank_idx = blanked.find("\n\n", search_from)
            stops = [x for x in (semi_idx, blank_idx) if x != -1]
            if stops and min(stops) < brace_idx:
                continue
            matched, _consumed = _capture_balanced_delim(
                blanked[brace_idx:], "{", "}")
            if matched is None:
                continue
            spans.append((brace_idx, brace_idx + len(matched)))
    if not spans:
        return blanked
    out = list(blanked)
    for start, end in spans:
        out[start:end] = _blank_span(blanked[start:end])
    return "".join(out)


# Only an AMBIENT block is ambient. A PLAIN `export namespace Widgets { ... }`
# in an ordinary .ts file is a real, repo-defined grouping, not a third-party
# shape, so masking it would drop its exported members. `declare global { }`
# has no "namespace" or "module" keyword at all, so neither _TS_NAMESPACE_DECL
# nor _TS_DECLARE_MODULE_DECL matches it and it has its own
# (_TS_DECLARE_GLOBAL_DECL): left unmasked, the
# `interface Window {...}` augmentations inside it would read as false
# symbols. THE RULE: a block is ambient -- masked -- ONLY
# when it is `declare namespace`, `declare module "..."`, or `declare
# global`. A PLAIN `namespace X { }` / `module X { }` (no `declare`) is
# NOT ambient -- it is a real repo-defined grouping, and its members stay
# READABLE by every other tier (the namespace/module's own NAME is still
# never extracted as a symbol -- no tier's grammar recognizes
# "namespace"/"module" as a declaration keyword, so there is nothing to
# extract there either way). `module Foo { }` (bare, no `declare`) is
# decided the SAME way as bare `namespace Foo { }` for consistency.
_TS_NAMESPACE_DECL = re.compile(
    r"(?m)^[ \t]*(?:export[ \t]+)?declare[ \t]+namespace[ \t]+"
    r"[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*"
)
# This regex carries the same optional `export` prefix as its sibling
# (_TS_NAMESPACE_DECL), so `export declare module X { }` (legal, and
# common in a module-mode .d.ts / a .ts file re-exporting an ambient
# augmentation) is masked too, as BLIND_SENTENCES' own claim that a
# declare-module body is never read requires.
_TS_DECLARE_MODULE_DECL = re.compile(
    r"(?m)^[ \t]*(?:export[ \t]+)?declare[ \t]+module\b")
# no module-specifier capture: `blanked` has already had every string
# literal (the specifier itself, `declare module "foo"`) fully blanked
# to spaces by _blank_lang -- a regex requiring the literal quote chars
# would never match its own target text, and the specifier's value is
# never read anyway (this mask only needs to find the body, not name it).
_TS_DECLARE_GLOBAL_DECL = re.compile(r"(?m)^[ \t]*declare[ \t]+global\b")


def _mask_ambient_blocks(blanked: str) -> str:
    """Space-blanks the BODY of every namespace/declare-module/declare-
    global block in `blanked`, applied BEFORE every tier below reads the
    text (not only the two arrow-property tiers _mask_ts_type_bodies
    guards) -- an ambient block can legally contain a nested function/
    interface/class declaration, which every tier in this module would
    otherwise happily read as if it were a real top-level repo symbol.
    The block's own name is never extracted as a symbol either (no
    tier's grammar matches "namespace"/"declare module"/"declare global"
    as a declaration keyword)."""
    spans = []
    for rx in (_TS_NAMESPACE_DECL, _TS_DECLARE_MODULE_DECL,
              _TS_DECLARE_GLOBAL_DECL):
        for m in rx.finditer(blanked):
            brace_idx = blanked.find("{", m.end())
            if brace_idx == -1:
                continue
            # a statement boundary before the "{" means this declaration
            # has no body of its own (e.g. `declare module "*.scss";`) --
            # never mistake a LATER, unrelated block's "{" for this one's.
            semi_idx = blanked.find(";", m.end())
            blank_idx = blanked.find("\n\n", m.end())
            stops = [x for x in (semi_idx, blank_idx) if x != -1]
            if stops and min(stops) < brace_idx:
                continue
            matched, _consumed = _capture_balanced_delim(
                blanked[brace_idx:], "{", "}")
            if matched is None:
                continue
            spans.append((brace_idx, brace_idx + len(matched)))
    if not spans:
        return blanked
    out = list(blanked)
    for start, end in spans:
        out[start:end] = _blank_span(blanked[start:end])
    return "".join(out)


def _bounded_paren_capture(text: str, m_start: int, open_idx: int):
    """Balanced-parens capture bounded to _MAX_SIG_LINES from the line the
    match starts on -- the shared discipline every grammar tier in this
    module uses (an unbounded capture on a genuinely
    unbalanced paren would silently consume the rest of the file).
    Returns (end_idx, truncated)."""
    decl_line_start = text.rfind("\n", 0, m_start) + 1
    window_end = _line_offset(text, decl_line_start, _MAX_SIG_LINES)
    matched, consumed = _capture_balanced(text[open_idx:window_end])
    truncated = matched is None
    end_idx = open_idx + (consumed if truncated else len(matched))
    return end_idx, truncated


def _skip_optional_ts_return_type(text: str, idx: int) -> int:
    """From `idx` (just past a balanced parameter list), skip whitespace
    and an optional `: ReturnType` annotation -- stopping at the first
    '{', ';', or literal '=>' it meets. No attempt to balance nested
    generics/parens inside the type itself; good enough to find the real
    terminator every caller below needs, honestly not a full parser."""
    n = len(text)
    i = idx
    while i < n and text[i] in " \t\n":
        i += 1
    if i < n and text[i] == ":":
        i += 1
        while i < n and text[i] != "{" and text[i] != ";" \
                and text[i:i + 2] != "=>":
            i += 1
    return i


def _next_is_open_brace(text: str, idx: int) -> bool:
    i = _skip_optional_ts_return_type(text, idx)
    n = len(text)
    while i < n and text[i] in " \t\n":
        i += 1
    return i < n and text[i] == "{"


def _arrow_token_end(text: str, idx: int):
    """From `idx` (just past a balanced parameter list), skip an optional
    TS return-type annotation and return the index just past the '=>'
    token if one follows, else None. _next_is_arrow (below) is defined in
    terms of this, and the index lets the property-arrow terminator scan
    start exactly where the arrow's VALUE begins."""
    i = _skip_optional_ts_return_type(text, idx)
    n = len(text)
    while i < n and text[i] in " \t\n":
        i += 1
    if text[i:i + 2] == "=>":
        return i + 2
    return None


def _next_is_arrow(text: str, idx: int) -> bool:
    return _arrow_token_end(text, idx) is not None


# Two grammar discriminators for
# _JS_OBJ_PROP_ARROW specifically (the colon-triggered property-arrow
# tier) -- e.g. a generic type ARGUMENT's object type,
# `Panel.Component<{ onPanelOpen:
# () => any; refresh: () => void; }>`, and a
# destructured parameter's object TYPE annotation. Neither is a named
# interface/type declaration, so _mask_ts_type_bodies never sees them --
# these two discriminators catch the shape structurally instead:
#   1. a property-arrow whose nearest enclosing delimiter is "(" sits
#      inside a PARAMETER LIST -- parameters are "name: Type", never
#      "name: value" (a real property can never be written this way).
#   2. a member terminated by ";" inside a "{}" is a TYPE member --
#      object-literal members are ","-separated; TS type/interface
#      members (named OR anonymous/inline) are ";"-terminated.
# Deliberately NOT applied to _JS_FIELD_ARROW (bare `name = (`) or
# _JS_ARROW_ASSIGN (`const/let/var name = (`): a TS type/interface member
# is always "name: Type", never "name = Type", so neither tier's own "="
# trigger can ever collide with a type position in the first place --
# and a class body's OWN field members are legitimately ";"-terminated
# (`handleClick = () => {};`), so discriminator 2 would wrongly reject
# them if applied there (proven by test_36/test_31's own control cases).
def _nearest_enclosing_delims(text: str) -> list:
    """For every index i in `text` (0..len(text) inclusive), the
    character of the nearest currently-OPEN bracket among ( { [ just
    before index i, or '' if none are open. One O(n) forward pass;
    O(1) lookup per match afterward."""
    stack = []
    result = [''] * (len(text) + 1)
    pairs = {')': '(', ']': '[', '}': '{'}
    for i, ch in enumerate(text):
        result[i] = stack[-1] if stack else ''
        if ch in '([{':
            stack.append(ch)
        elif ch in ')]}':
            if stack and stack[-1] == pairs[ch]:
                stack.pop()
    result[len(text)] = stack[-1] if stack else ''
    return result


def _member_terminator(text: str, idx: int):
    """From `idx` (the start of a property's VALUE, just past its "=>"),
    a bracket-depth-aware forward scan for the character that ends the
    CURRENT member: ',' or ';' found at depth 0 (an explicit separator),
    or the unmatched closing bracket the scan exits on (no explicit
    separator -- the last member in its enclosing block). Returns None if
    the text runs out first (unterminated)."""
    n = len(text)
    depth = 0
    i = idx
    while i < n:
        c = text[i]
        if c in '([{':
            depth += 1
        elif c in ')]}':
            if depth == 0:
                return c
            depth -= 1
        elif c in ',;' and depth == 0:
            return c
        i += 1
    return None


# Discriminator 2 above
# treats a ';'-terminated member inside '{}' as PROOF of a bare TYPE
# member -- true for `name: Type;`, false for a typed class field whose
# TYPE is itself a parenthesized function type AND carries a real value
# initializer (`handler: (e: Event) => void = (e) => { ... };`). The
# ';' there terminates a real ASSIGNMENT, not a type annotation. This
# scans forward from the same point discriminator 2 starts from (just
# past the type's own "=>") for a bare '=' (never "=>"/"=="/"==="/
# "!="/"<="/">=") before the member's terminator or enclosing close --
# finding one proves a real value follows, so discriminator 2 must not
# reject.
def _member_has_initializer(text: str, idx: int) -> bool:
    n = len(text)
    depth = 0
    i = idx
    while i < n:
        c = text[i]
        if c in '([{':
            depth += 1
        elif c in ')]}':
            if depth == 0:
                return False
            depth -= 1
        elif depth == 0 and c in ',;':
            return False
        elif depth == 0 and c == '=':
            nxt = text[i + 1] if i + 1 < n else ''
            prev = text[i - 1] if i > 0 else ''
            if nxt not in '=>' and prev not in '=!<>':
                return True
        i += 1
    return False


def _js_member_visibility(modifier_words: set, name: str) -> str:
    """The one rule every JS/TS class member's visibility is read by.

    @param modifier_words: the modifier words written before the member's name (set of str)
    @param name: the member's name as written, `#` included for a private name (str)
    @return: "private", "protected", "public" or "module" (str)
    """
    return ("private" if ("private" in modifier_words or name.startswith("#"))
           else "protected" if "protected" in modifier_words
           else "public" if "public" in modifier_words else "module")


def extract_js_symbols(raw_text: str, *, is_dts: bool = False) -> list:
    # The `.d.ts` rule: a script-mode `.d.ts` file's ENTIRE
    # top level is the ambient global scope (that is how a bare
    # `interface Window { ... }` at top level augments the real global
    # `Window` with no `declare global` wrapper needed) -- e.g. a
    # global.d.ts declaring a DOM interface at top level. So: a `.d.ts`
    # file never contributes a symbol, full stop --
    # every declare-namespace/declare-module/declare-global mask above
    # already produces the same "nothing" for anything WITHIN one of
    # those blocks; this closes the remaining gap (bare top-level
    # declarations with no `declare` wrapper at all, legal ONLY because
    # the file itself is a `.d.ts`). Module-mode `.d.ts` files (one with
    # its own top-level `import`/`export`, where a bare top-level
    # declaration is arguably module-scoped, not global) are NOT
    # distinguished -- disclosed in BLIND_SENTENCES as a deliberate,
    # simpler rule than the module/script distinction TypeScript itself
    # draws.
    if is_dts:
        return []
    blanked = _blank_lang(raw_text, "js")
    # Mask namespace/declare-module bodies BEFORE any tier below
    # reads `blanked` -- unlike the interface/type body mask (which only
    # the two arrow-property tiers need protection from), an ambient
    # block's body can legally contain any construct every tier here
    # reads, so this reassigns the shared base text every tier uses.
    blanked = _mask_ambient_blocks(blanked)
    masked = _mask_ts_type_bodies(blanked)
    # Nearest-enclosing-delimiter table, computed ONCE over
    # `masked` -- safe to share across all three arrow tiers (masking
    # always removes a BALANCED "{...}"/ambient-block span together, so
    # bracket depth outside a masked span is identical whether computed
    # before or after masking) and used only by the _JS_OBJ_PROP_ARROW
    # tier below.
    enclosing = _nearest_enclosing_delims(masked)
    found = {}
    found_has_body = {}
    new_syms = []

    def handle(m, kind):
        # the first three tiers (function decl / obj method / window
        # assign) -- dedup by bare NAME, but the survivor is
        # whichever match HAS A REAL BODY (a "{" immediately after its
        # parameter list, once any TS return-type annotation is skipped),
        # never just "first match wins" -- a TS overload set (bodyless
        # signatures sharing a name, then the real implementation) merges
        # to the implementation's line, not the first bodyless one. Ties
        # (no candidate has a body yet, or the FIRST candidate already
        # has one) still keep the first match -- a fixture
        # (tests/fixtures/symbols/js_three_forms.js, test_20) pins TWO same-named top-level
        # `function fmt(...)` declarations (both WITH bodies) collapsing
        # to the first.
        name = m.group(1)
        open_idx = m.end() - 1
        end_idx, truncated = _bounded_paren_capture(blanked, m.start(), open_idx)
        has_body = (not truncated) and _next_is_open_brace(blanked, end_idx)
        if name in found:
            if found_has_body.get(name) or not has_body:
                return
        sig = re.sub(r"\s+", " ", raw_text[m.start():end_idx]).strip()
        line_no = blanked.count("\n", 0, m.start()) + 1
        found[name] = {"name": name, "kind": kind, "signature": sig,
                       "line": line_no, "doc": _doc_above_block(raw_text, m.start()),
                       "visibility": "module"}
        found_has_body[name] = has_body
        if truncated:
            found[name]["truncated"] = True

    for m in _JS_FUNC_DECL.finditer(blanked):
        handle(m, "function")
    for m in _JS_OBJ_METHOD.finditer(blanked):
        handle(m, "method")
    for m in _JS_WINDOW_ASSIGN.finditer(blanked):
        handle(m, "function")

    # These tiers are NEVER name-deduped against each other or against the
    # three above: unlike a top-level function, a class METHOD legitimately
    # shares a name across different classes (two classes each with their
    # own "render") -- collapsing by bare name would silently drop every
    # one after the first. Each regex's own trigger shape (colon vs "="
    # vs bare "(") is mutually exclusive with every other tier's, so no
    # single declaration can ever be double-counted here.
    def add_arrow(m, kind, source_text, *, reject_type_position=False):
        name = m.group(1)
        open_idx = m.end() - 1
        end_idx, truncated = _bounded_paren_capture(source_text, m.start(), open_idx)
        if truncated:
            return   # fail toward miss -- past the 8-line
                     # window, whatever follows is unreliable; never look.
        arrow_end = _arrow_token_end(source_text, end_idx)
        if arrow_end is None:
            return
        if reject_type_position:
            # Discriminator 1: a parameter list, never a real
            # property (see the two discriminators' shared docstring
            # above _nearest_enclosing_delims).
            if enclosing[m.start()] == '(':
                return
            # Discriminator 2: a ";"-terminated member inside a
            # "{}" is a TYPE member, named or anonymous -- UNLESS
            # a real "=" value assignment sits between the
            # type's own arrow and that ";": `handler: (e: Event) =>
            # void = (e) => { ... };` is a real typed field with an
            # initializer, never a bare type member, even though its
            # OWN terminator is also ";".
            if _member_terminator(source_text, arrow_end) == ';' \
                    and not _member_has_initializer(source_text, arrow_end):
                return
        sig = re.sub(r"\s+", " ", raw_text[m.start():end_idx]).strip()
        line_no = blanked.count("\n", 0, m.start()) + 1
        sym = {"name": name, "kind": kind, "signature": sig, "line": line_no,
              "doc": _doc_above_block(raw_text, m.start()),
              "visibility": "module"}
        new_syms.append(sym)

    for m in _JS_ARROW_ASSIGN.finditer(blanked):
        add_arrow(m, "function", blanked)
    for m in _JS_OBJ_PROP_ARROW.finditer(masked):
        add_arrow(m, "method", masked, reject_type_position=True)
    for m in _JS_FIELD_ARROW.finditer(masked):
        add_arrow(m, "method", masked)

    for m in _JS_CLASS_DECL.finditer(blanked):
        name = m.group(1)
        if name in _JS_CLASS_NAME_NOT_NAMES:
            continue   # An anonymous class expression/export
                       # has no name -- never trust the reserved word
                       # ("extends") this shape's own regex would capture.
        line_no = blanked.count("\n", 0, m.start()) + 1
        new_syms.append({"name": name, "kind": "class",
                         "signature": f"class {name}", "line": line_no,
                         "doc": _doc_above_block(raw_text, m.start()),
                         "visibility": "module"})

    for m in _JS_CLASS_MEMBER.finditer(blanked):
        name = m.group("name")
        if name in _JS_MEMBER_NOT_NAMES:
            continue
        open_idx = m.end() - 1
        end_idx, truncated = _bounded_paren_capture(blanked, m.start(), open_idx)
        if truncated:
            continue   # Fail toward miss -- a >8-line signature
                       # is skipped, never guessed past its own window
                       # (e.g. a test-framework or long helper call
                       # (`resizeShape(`) site, misread as a class member
                       # when a "{" belonging to a NESTED block inside the
                       # still-open argument list sits right at the window
                       # edge).
        if not _next_is_open_brace(blanked, end_idx):
            continue
        mods_words = set(m.group("mods").split())
        kind = ("getter" if "get" in mods_words else
               "setter" if "set" in mods_words else "method")
        vis = _js_member_visibility(mods_words, name)
        sig = re.sub(r"\s+", " ", raw_text[m.start():end_idx]).strip()
        line_no = blanked.count("\n", 0, m.start()) + 1
        sym = {"name": name, "kind": kind, "signature": sig, "line": line_no,
              "doc": _doc_above_block(raw_text, m.start()), "visibility": vis}
        if truncated:
            sym["truncated"] = True
        new_syms.append(sym)

    for rx, kind in ((_TS_INTERFACE_DECL, "interface"),
                    (_TS_TYPE_DECL, "type"), (_TS_ENUM_DECL, "enum")):
        for m in rx.finditer(blanked):
            name = m.group(1)
            if kind == "type" \
                    and not _looks_like_real_type_alias(blanked, m.end()):
                continue   # A type-only
                           # import/export SPECIFIER, never a real alias.
            line_no = blanked.count("\n", 0, m.start()) + 1
            new_syms.append({"name": name, "kind": kind,
                             "signature": f"{kind} {name}", "line": line_no,
                             "doc": _doc_above_block(raw_text, m.start()),
                             "visibility": "module"})

    combined = list(found.values()) + new_syms
    return sorted(combined, key=lambda s: (s["line"], s["name"]))


# ===========================================================================
# Tier 3 -- Python, read from the language's own syntax tree, with the
# pattern reader kept as the fallback arm.
#
# TWO ARMS, and the FILE decides which one runs, never configuration. The
# tree arm reads every definition the language binds: module functions and
# classes, methods, nested definitions, async definitions, and the shapes no
# pattern can express -- a parameter list containing a closing parenthesis,
# a signature spanning several lines. The pattern arm runs when the parse is
# refused, because a file written in syntax newer than this interpreter is
# still perfectly readable text and reporting NOTHING for it would be worse
# than reporting its module-level definitions. So a refused parse is a
# DEGRADED read, never a silent one, and which arm ran is what the coverage
# cell counts.
#
# WHAT THE TWO ARMS MUST AGREE ON: a module-level row's fields, because every
# current consumer of this artifact reads them. The tree arm takes the
# signature from the same source span, so that text is unchanged.
#
# WHERE THEY DELIBERATELY DIFFER: the doc text. The tree arm takes the
# docstring's VALUE, which is what the author wrote; the fallback arm can only
# read the source span, which shows escape sequences instead of the characters
# they spell. The two are NOT interchangeable, and the value is the correct one
# for a field a person reads -- the span is what the fallback arm can get, not
# what it would prefer.
# ===========================================================================

# the return annotation is one run of non-colons after the arrow, its leading blanks included, so a long blank run
# after an arrow with no colon ahead is read once instead of being split between two repeats
_PY_DEF = re.compile(r"(?m)^def[ \t]+([A-Za-z_]\w*)\s*\(([^)]*)\)\s*"
                     r"(?:->[^:]+)?:")
_PY_CLASS = re.compile(r"(?m)^class[ \t]+([A-Za-z_]\w*)")

# The bracket characters _python_header_end counts, as two strings rather
# than a pair of sets: membership on a three-character string is the cheapest
# form of this test and the loop runs once per character of every Python file.
_PY_OPENING_BRACKETS = "([{"
_PY_CLOSING_BRACKETS = ")]}"

#: How many Python files were read through the FALLBACK arm -- the pattern
#: reader, reached only where the parser refused the file. The header above
#: promises a refused parse is a DEGRADED read and never a silent one, and this
#: counter is what keeps that promise: without it, the promise would be only a sentence.
#: Grown here and cleared at build_symbols_artifact entry, beside the java span
#: tallies whose shape this follows -- and emitted into coverage only when it is
#: NONZERO, because absent is not false and a scan whose every Python file
#: parsed has nothing to disclose.
PYTHON_PATTERN_FALLBACK_FILES = 0


def _python_member_visibility(name: str) -> str:
    """Whether a class member's own NAME declares it public or private.

    Python has no visibility keyword, so the name is the declaration: a
    leading underscore means private by the language's own convention. A
    dunder is the exception and is public however many underscores it
    carries -- __init__ and __eq__ are the language's public protocol, not
    hidden members.
    """
    if name.startswith("__") and name.endswith("__"):
        return "public"
    return "private" if name.startswith("_") else "public"


def _python_header_end(blanked: str, start_idx: int) -> int:
    """Index just after the colon that closes one def or class header.

    Scans forward from the definition's first character, counting bracket
    depth, and returns the position after the first colon found OUTSIDE every
    bracket -- the header's own colon. Every other colon a header can hold
    sits inside brackets: a parameter annotation, a subscripted return type, a
    lambda default, a dict in a default value. Depth alone therefore tells
    them apart, with no grammar to keep in step. The scan reads BLANKED text,
    where strings and comments are already emptied, so a colon inside either
    can never be mistaken for the header's own. A header with no such colon
    cannot occur in parseable source; the start index is returned unchanged so
    the caller degrades to an empty docstring rather than reading the rest of
    the file.
    """
    depth = 0
    for index in range(start_idx, len(blanked)):
        character = blanked[index]
        if character in _PY_OPENING_BRACKETS:
            depth += 1
        elif character in _PY_CLOSING_BRACKETS:
            depth -= 1
        elif character == ":" and depth == 0:
            return index + 1
    return start_idx


def _python_symbol_row(raw_text: str, blanked: str, line_offsets: list,
                       node, kind: str, visibility: str, scope: str) -> dict:
    """Build one symbol row for one definition node.

    `scope` is the identity of the scope HOLDING this definition -- the dotted names of the enclosing
    definitions, outermost first, empty at module level. Two rows in one file carry equal scopes exactly
    when their definitions bind in the same scope, which is the whole of what a consumer may read from
    it: an equality key, not a path anything renders.

    Turns the node's line and column into an offset into the source, finds the
    end of its header, and reads from that span the same two things the
    pattern arm reads: the signature as written with its whitespace collapsed,
    and the docstring immediately below. A CLASS keeps the bare `class Name`
    as its signature, the same signature the pattern arm gives it -- the
    bases travel in the object schema, where a reader can follow them.

    THE DOC TEXT IS THE DOCSTRING'S VALUE, NEVER ITS SOURCE SPAN. A row's `doc`
    is read by a person on a page, so it carries the characters the author
    wrote. Reading the source span instead would hand that reader the escape
    sequence that spelled them: a docstring spelling an em dash as a
    backslash-u escape would reach the page as those six characters rather than
    as the dash it denotes, and one spelling a newline would reach it with the
    backslash doubled. Taking the value also finds the two docstrings the span
    reader cannot see at all -- a raw-prefixed one, and one under a header
    carrying a trailing comment. Nothing the author escaped ON PURPOSE is
    decoded away: a raw-prefixed docstring means its backslashes verbatim, and
    its value keeps them. The span reader stays the fallback arm's, where there
    is no tree to ask.
    """
    start = line_offsets[node.lineno - 1] + node.col_offset
    header_end = _python_header_end(blanked, start)
    if kind == "class":
        signature = f"class {node.name}"
    else:
        # the header as the author wrote it, folded onto one line
        signature = re.sub(r"\s+", " ", raw_text[start:header_end]).strip()
        signature = signature.rstrip(":").strip()
    docstring = ast.get_docstring(node, clean=False)
    doc = _first_sentence(docstring) if docstring else ""
    return {"name": node.name, "kind": kind, "signature": signature,
            "line": node.lineno, "doc": doc, "visibility": visibility,
            "scope": scope}


# The statement fields that hold a suite without opening a new scope. A
# definition inside any of them is bound in the scope holding the STATEMENT,
# so the walk enters them carrying the same scope: a def under a module-level
# `if` is a module-level binding, which is exactly the population a
# column-anchored pattern cannot see.
_PY_SAME_SCOPE_SUITES = ("body", "orelse", "finalbody")


def _python_same_scope_statements(body: list):
    """Every statement belonging to one scope, nested scopes not entered.

    Logic: yield each statement, then descend only through suites that open no
    scope of their own. A def or class node IS yielded -- its name binds in this
    scope -- but its body is another scope's and is not walked here.

    @param body: the statements of one scope (list)
    @return: each statement in that scope, in source order (iterator)
    """
    for node in body:
        yield node
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                             ast.ClassDef)):
            continue
        for suite in _PY_SAME_SCOPE_SUITES:
            held = getattr(node, suite, None)
            if isinstance(held, list):
                yield from _python_same_scope_statements(held)
        for handler in getattr(node, "handlers", None) or []:
            yield handler
            yield from _python_same_scope_statements(handler.body)
        for case in getattr(node, "cases", None) or []:
            yield from _python_same_scope_statements(case.body)


def _python_target_names(target) -> set:
    """The names one assignment target binds.

    Attribute and subscript targets bind nothing in this scope -- they mutate an
    object that is already bound -- so they contribute no name.

    @param target: an assignment target node
    @return: the names it binds (set of str)
    """
    if isinstance(target, ast.Name):
        return {target.id}
    if isinstance(target, ast.Starred):
        return _python_target_names(target.value)
    if isinstance(target, (ast.Tuple, ast.List)):
        found = set()
        for element in target.elts:
            found |= _python_target_names(element)
        return found
    return set()


def _python_scope_rebindings(body: list) -> tuple:
    """Which names one scope declares as belonging to an outer namespace.

    A `global` or `nonlocal` statement applies to its whole scope wherever it is
    written, including inside an `if` or a `try`, which is why the scope's
    statements are walked rather than only its top level.

    @param body: the statements of one scope (list)
    @return: the names declared global, and those declared nonlocal (tuple of sets)
    """
    as_global, as_nonlocal = set(), set()
    for node in _python_same_scope_statements(body):
        if isinstance(node, ast.Global):
            as_global.update(node.names)
        elif isinstance(node, ast.Nonlocal):
            as_nonlocal.update(node.names)
    return as_global, as_nonlocal


def _python_scope_bindings(body: list, parameters=()) -> set:
    """Every name one scope binds in its own namespace.

    Needed to resolve `nonlocal`, which binds to the nearest enclosing FUNCTION
    scope that holds the name -- so the walk must know what each scope holds.

    KNOWN LIMIT, stated rather than chased: a name bound only by a walrus
    expression is not collected, because this walks statements and a walrus is an
    expression. A `nonlocal` naming such a name resolves to a wider scope than it
    should, which over-refuses on the consumer's side -- the safe direction.

    @param body: the statements of one scope (list)
    @param parameters: the names this scope's own parameters bind (iterable)
    @return: the names bound here (set of str)
    """
    bound = set(parameters)
    for node in _python_same_scope_statements(body):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                             ast.ClassDef)):
            bound.add(node.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                bound |= _python_target_names(target)
        elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
            bound |= _python_target_names(node.target)
        elif isinstance(node, (ast.For, ast.AsyncFor)):
            bound |= _python_target_names(node.target)
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                if item.optional_vars is not None:
                    bound |= _python_target_names(item.optional_vars)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            bound.add(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                # `import a.b` binds `a`; `import a.b as c` binds `c`
                bound.add((alias.asname or alias.name).split(".")[0])
    return bound


def _python_parameter_names(node) -> set:
    """The names one function's parameters bind.

    @param node: a FunctionDef or AsyncFunctionDef
    @return: the parameter names (set of str)
    """
    spec = node.args
    found = {arg.arg for arg in
             list(spec.posonlyargs) + list(spec.args) + list(spec.kwonlyargs)}
    for extra in (spec.vararg, spec.kwarg):
        if extra is not None:
            found.add(extra.arg)
    return found


def _python_tree_rows(raw_text: str, tree) -> list:
    """Every definition in one parsed file, walked scope by scope.

    Blanks the text once (for the header scan) and computes the line offsets
    once (to turn line/column into an offset), then walks from the module body
    downward carrying WHICH KIND OF SCOPE holds each definition, because the
    scope decides both what a definition is called and how visible it is: a
    function directly inside a class body is a method, one inside another
    function is nested, one at module level is what this artifact has always
    carried. Statements that hold a suite without opening a scope -- if, try,
    with, for, while, match -- are walked with the scope unchanged.
    """
    blanked = _blank_lang(raw_text, "py")
    line_offsets = _line_start_offsets(raw_text.split("\n"))
    rows = []

    def visibility_in(scope: str, name: str) -> str:
        """How visible a definition is, decided by the scope holding it."""
        if scope == "module":
            return "module"
        if scope == "class":
            return _python_member_visibility(name)
        return "nested"

    def binds_into(name: str, path: str, outer: tuple,
                   as_global: set, as_nonlocal: set) -> str:
        """Which namespace this definition's NAME binds into.

        Logic: a `global` declaration binds the module, so the answer is the
        empty path. A `nonlocal` declaration binds the nearest ENCLOSING FUNCTION
        that holds the name, so the enclosing frames are searched outward --
        class scopes never appear among them, which matches the language. With
        neither declaration the name binds where it is written.

        @param name: the definition's name (str)
        @param path: the lexical path of the scope it is written in (str)
        @param outer: (path, bound names) per strictly enclosing FUNCTION scope,
            outermost first (tuple)
        @param as_global: names this scope declares global (set)
        @param as_nonlocal: names this scope declares nonlocal (set)
        @return: the scope identity the name binds into (str)
        """
        if name in as_global:
            return ""
        if name in as_nonlocal:
            for frame_path, bound in reversed(outer):
                if name in bound:
                    return frame_path
            # a nonlocal with no binder is a SyntaxError, so parsing code never
            # reaches this; answering the module keeps the walk total either way
            return ""
        return path

    def enter(body: list, scope: str, path: str, outer: tuple,
              parameters=()) -> None:
        """Walk one SCOPE, reading its rebinding declarations once.

        A `global` or `nonlocal` statement governs its whole scope wherever it
        sits, so it is read here -- at the scope's own entry -- and not while
        descending the suites inside it.

        @param body: the scope's statements (list)
        @param scope: the KIND of scope: module, class or function (str)
        @param path: this scope's lexical identity (str)
        @param outer: the enclosing FUNCTION frames, outermost first (tuple)
        @param parameters: this scope's own parameter names (iterable)
        @return: None -- rows are appended to the enclosing list
        """
        as_global, as_nonlocal = _python_scope_rebindings(body)
        if scope == "function":
            own = (_python_scope_bindings(body, parameters)
                   - as_global - as_nonlocal)
            inner_outer = outer + ((path, own),)
        else:
            # only a function scope can be a nonlocal's target
            inner_outer = outer
        walk(body, scope, path, outer, inner_outer, as_global, as_nonlocal)

    def walk(body: list, scope: str, path: str, outer: tuple,
             inner_outer: tuple, as_global: set, as_nonlocal: set) -> None:
        """Walk one suite of a scope already entered, filing each definition.

        `scope` decides what a definition is CALLED and how visible it is;
        `path` is where it is WRITTEN; the rebinding sets decide where its name
        BINDS, which is the field's subject and is not always `path`. A statement
        holding a suite without opening a scope is walked with all of them
        unchanged, which is what makes a def under a module-level `if` compare
        equal to its sibling under the `else`.

        Repeated enclosing names are not disambiguated, so a class declared twice
        gives its methods one identity -- correct, because the later declaration
        shadows the earlier and the two methods genuinely contend for one name.

        A rebound definition keeps its LEXICAL path as the identity of the scope
        it opens, while its own name binds elsewhere: `global` moves where the
        name lives, never where the body's own definitions live, and taking the
        lexical path for the descent keeps two same-named bodies apart.

        @param body: the suite's statements (list)
        @param scope: the KIND of scope holding them (str)
        @param path: the lexical identity of that scope (str)
        @param outer: enclosing FUNCTION frames, for resolving this scope's
            nonlocal declarations (tuple)
        @param inner_outer: the frames a nested scope inherits, which include
            this scope when it is a function (tuple)
        @param as_global: names this scope declares global (set)
        @param as_nonlocal: names this scope declares nonlocal (set)
        @return: None -- rows are appended to the enclosing list
        """
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                kind = "method" if scope == "class" else "function"
                rows.append(_python_symbol_row(
                    raw_text, blanked, line_offsets, node, kind,
                    visibility_in(scope, node.name),
                    binds_into(node.name, path, outer, as_global, as_nonlocal)))
                lexical = f"{path}.{node.name}" if path else node.name
                enter(node.body, "function", lexical, inner_outer,
                      _python_parameter_names(node))
            elif isinstance(node, ast.ClassDef):
                rows.append(_python_symbol_row(
                    raw_text, blanked, line_offsets, node, "class",
                    visibility_in(scope, node.name),
                    binds_into(node.name, path, outer, as_global, as_nonlocal)))
                lexical = f"{path}.{node.name}" if path else node.name
                enter(node.body, "class", lexical, inner_outer)
            else:
                for suite in _PY_SAME_SCOPE_SUITES:
                    walk(getattr(node, suite, None) or [], scope, path, outer,
                         inner_outer, as_global, as_nonlocal)
                for handler in getattr(node, "handlers", None) or []:
                    walk(handler.body, scope, path, outer, inner_outer,
                         as_global, as_nonlocal)
                for case in getattr(node, "cases", None) or []:
                    walk(case.body, scope, path, outer, inner_outer,
                         as_global, as_nonlocal)

    enter(tree.body, "module", "", ())
    return rows


def extract_python_symbols(raw_text: str) -> list:
    """Every Python definition in one file, read from the syntax tree.

    Parses the text and walks it. When the parse is refused, falls back to the
    pattern arm, which sees module-level definitions only: a degraded read of
    a readable file beats no read at all. Rows come back sorted by line then
    name -- the order every consumer of this artifact has always received.

    The refusal is caught BROADLY, the same way the call-graph pass catches it
    over the same corpus and for the same reason: this runs over an entire,
    possibly hostile, possibly not-Python-3 tree (a Python 2 file, a template
    with embedded braces, a truncated read), and one file must never abort a
    whole-repo scan.
    """
    global PYTHON_PATTERN_FALLBACK_FILES
    try:
        tree = ast.parse(raw_text)
    except Exception:
        PYTHON_PATTERN_FALLBACK_FILES += 1
        return _python_symbols_by_pattern(raw_text)
    rows = _python_tree_rows(raw_text, tree)
    rows.sort(key=lambda s: (s["line"], s["name"]))
    return rows


def _python_symbols_by_pattern(raw_text: str) -> list:
    """The fallback arm: module-level definitions, found by pattern.

    Runs only for a file the parser refused. It sees a definition whose `def`
    or `class` sits at column zero and whose parameter list holds no closing
    parenthesis, which is why it cannot be the only arm -- but for a file this
    interpreter cannot parse it is the whole of what can be read.
    """
    blanked = _blank_lang(raw_text, "py")
    out = []
    for m in _PY_DEF.finditer(blanked):
        name = m.group(1)
        line_no = blanked.count("\n", 0, m.start()) + 1
        sig = re.sub(r"\s+", " ",
                     raw_text[m.start():m.end()]).strip().rstrip(":").strip()
        out.append({"name": name, "kind": "function", "signature": sig,
                    "line": line_no,
                    "doc": _python_doc_below(raw_text, m.end()),
                    "visibility": "module",
                    # this arm reads column-zero definitions only, so every row it can produce is a
                    # module-level binding and its scope identity is the empty one -- the SAME value
                    # the tree arm gives a module-level def, so a consumer comparing two rows cannot
                    # tell which arm read them, and must not need to
                    "scope": ""})
    for m in _PY_CLASS.finditer(blanked):
        name = m.group(1)
        line_no = blanked.count("\n", 0, m.start()) + 1
        line_end = blanked.find("\n", m.end())
        colon_idx = raw_text.find(":", m.end(),
                                  line_end if line_end != -1 else len(raw_text))
        after = colon_idx + 1 if colon_idx != -1 else m.end()
        out.append({"name": name, "kind": "class", "signature": f"class {name}",
                    "line": line_no, "doc": _python_doc_below(raw_text, after),
                    "visibility": "module", "scope": ""})
    out.sort(key=lambda s: (s["line"], s["name"]))
    return out


# ===========================================================================
# Tier 4 — Shell
# ===========================================================================

_SH_FUNC = re.compile(r"(?m)^([A-Za-z_]\w*)\(\)[ \t]*\{")


def extract_shell_symbols(raw_text: str) -> list:
    blanked = _blank_lang(raw_text, "sh")
    out = []
    for m in _SH_FUNC.finditer(blanked):
        name = m.group(1)
        line_no = blanked.count("\n", 0, m.start()) + 1
        out.append({"name": name, "kind": "function", "signature": f"{name}()",
                    "line": line_no,
                    "doc": _doc_above_line_prefix(raw_text, m.start(), "#"),
                    "visibility": "module"})
    out.sort(key=lambda s: (s["line"], s["name"]))
    return out


# ===========================================================================
# Tier 5 — SQL DDL objects
# ===========================================================================

_SQL_DDL = re.compile(
    r"(?mi)^[ \t]*CREATE[ \t]+(?:OR[ \t]+REPLACE[ \t]+)?"
    r"(TABLE|VIEW|INDEX|TRIGGER|PROCEDURE|FUNCTION)[ \t]+"
    r"(?:IF[ \t]+NOT[ \t]+EXISTS[ \t]+)?[`\"\[]?([A-Za-z_]\w*)"
)
# CREATE FUNCTION gets its OWN kind, "sql_function" --
# never the bare "function" JS/Python/shell code already uses for their
# own functions (the same string would make a SQL routine indistinguishable
# from a JS/Python function wherever kind is consulted downstream).
_SQL_KIND = {"TABLE": "table", "VIEW": "view", "INDEX": "index",
            "TRIGGER": "trigger", "PROCEDURE": "procedure",
            "FUNCTION": "sql_function"}


def extract_sql_symbols(raw_text: str) -> list:
    blanked = _blank_lang(raw_text, "sql")
    out = []
    for m in _SQL_DDL.finditer(blanked):
        kind = _SQL_KIND[m.group(1).upper()]
        name = m.group(2)
        line_no = blanked.count("\n", 0, m.start()) + 1
        line_end = blanked.find("\n", m.start())
        if line_end == -1:
            line_end = len(blanked)
        sig = re.sub(r"\s+", " ", raw_text[m.start():line_end]).strip()
        out.append({"name": name, "kind": kind, "signature": sig,
                    "line": line_no,
                    "doc": _doc_above_line_prefix(raw_text, m.start(), "--"),
                    "visibility": "module"})
    out.sort(key=lambda s: (s["line"], s["name"]))
    return out


# ===========================================================================
# Tier 6 — C. Definitions are read at column 0 and brace depth 0 only, over
# comment/string-blanked text, in BOTH the single-line shape and the split
# shape a bare type line above a `name(args)` line makes. A preprocessor
# directive, and every continuation line behind it, is excluded from the
# scan AND from the depth computation: a macro body's definition-shaped
# text mints nothing and its braces never move the depth. Everything this
# grammar sees and deliberately does not read gets a number (C_HELD_COUNTS)
# and a sentence in BLIND_SENTENCES — never a silent hole.
# ===========================================================================

# The extractor reads its OWN blanked view rather than _blank_lang(text,
# "c"): the shared config blanks a string span whole, delimiters included,
# and the linkage-brace rule below has to see the quotes that make
# `extern "C" {` what it is. The comment and quote characters themselves
# are read out of the one table that owns them, so the two views can never
# drift apart on what opens a comment or a string in C.
_C_EXTRACT_BLANK_CONFIG = {
    "line_comments": _LANG_BLANK_CONFIG["c"]["line_comments"],
    "block_comments": _LANG_BLANK_CONFIG["c"]["block_comments"],
    "interior_blank_strings": _LANG_BLANK_CONFIG["c"]["strings"],
}

# A leading token from this set opens a STATEMENT, never a definition.
_C_STMT_KEYWORDS = frozenset({
    "if", "while", "switch", "for", "return", "else", "do", "goto",
    "sizeof", "case", "default", "break", "continue"})
_C_BUILTIN_TYPE_WORDS = frozenset({
    "void", "char", "int", "long", "short", "float", "double",
    "unsigned", "signed", "const", "struct", "union", "enum"})
# An EXTRACTED name from this set proves the shape was misread -- no C
# declaration is named after a keyword or a builtin type word. The row is
# REFUSED and counted (C_DEFINITION_REFUSALS), which is what turns every
# wrong-name failure into a counted refusal rather than a silent wrong
# artifact on the page.
# The compiler-specific specifier words, which write an ARGUMENT LIST of
# their own ahead of the return type and so look exactly like a function
# name to any rule that reads the identifier in front of a parenthesis.
# They join the guard for the same reason the type words are in it: a
# definition named after one of them proves the head was misread, and the
# row must be a counted refusal rather than a phantom definer drawing
# false edges.
_C_SPECIFIER_WORDS = frozenset({"__attribute__", "__declspec"})
_C_NAME_GUARD = (_C_STMT_KEYWORDS | _C_BUILTIN_TYPE_WORDS
                 | _C_SPECIFIER_WORDS | frozenset({"typedef"}))
_C_TYPE_KEYWORDS = ("struct", "union", "enum")

_C_IDENT_RX = re.compile(r"[A-Za-z_]\w*")
# THE DECLARATOR RULE's own two regexes, shared by the function grammar and
# the typedef grammar so the two can never drift: a `( *` group names the
# identifier its stars point at, never a token from the return type's own
# parenthesized pieces (otherwise a callback typedef would be named `void` or
# `char`).
_C_DECLARATOR_OPEN_RX = re.compile(r"\(\s*\*")
_C_DECLARATOR_NAME_RX = re.compile(r"\(\s*\*+\s*([A-Za-z_]\w*)")
# One identifier-with-argument-list group. A definition head can carry
# SEVERAL of them: a compiler specifier writes its own ahead of the return
# type, and a macro-typed return writes one too, so the identifier in
# front of the FIRST parenthesis on the line names the specifier or the
# macro rather than the function. The last such group at paren depth 0 is
# the declarator's own -- see _c_head_name.
_C_HEAD_GROUP_RX = re.compile(r"([A-Za-z_]\w*)\s*\(")
# `extern "C" {` opens LINKAGE, not scope -- see _CScan's depth note. The
# brace is written on the linkage line itself or on the line below it, and
# both layouts are the same declaration, so the transparency reads two
# patterns: the one-line form, and the head with the brace still to come.
#
# THE LINKAGE STRING IS OPTIONAL IN BOTH PATTERNS because the two walks
# that share them read two different blanked views of the same text: the
# extractor's view blanks a string's INTERIOR and keeps its quotes
# (`extern "" {`), while the call lane's view blanks the span whole,
# delimiters included (`extern     {`). One pattern that accepts either
# is what lets the rule itself be shared instead of retyped per view.
_C_LINKAGE_BRACE_RX = re.compile(r'\bextern\s*(?:"[^"]*")?\s*\{')
_C_LINKAGE_HEAD_RX = re.compile(r'^\s*extern\s*(?:"[^"]*")?\s*$')
# THE CONDITIONAL DIRECTIVES. Both arms of a conditional are live text to
# this reader, so the depth walk needs to know where an arm starts and
# ends -- see c_conditional_depth.
_C_COND_OPEN_RX = re.compile(r"^\s*#\s*if")
_C_COND_ARM_RX = re.compile(r"^\s*#\s*el(?:se|if)")
_C_COND_CLOSE_RX = re.compile(r"^\s*#\s*endif")


def c_conditional_depth(line: str, depth: int, stack: list) -> int:
    """The brace depth after a preprocessor directive line, and the one
    rule BOTH C depth walks call so the two can never drift apart.

    Both arms of `#if`/`#ifdef`/`#ifndef` are read as written and neither
    is evaluated, so a `{` opened in EACH arm would be counted once per
    arm and the depth would never come back down: every later column-0
    definition would sit at depth > 0 and go dark with no counter, and a
    header of prototypes would read as function-body text and start
    "calling" everything it declares. So the arms are made to start where
    the conditional did -- the opening directive PUSHES the depth in front
    of it, `#elif`/`#else` RESTORES that depth, and `#endif` pops, leaving
    the depth exactly where the LAST arm left it so a brace split across
    arms still follows one arm consistently. An unbalanced `#endif` (a
    fragment, a file that opens its conditional above the scanned text)
    leaves the depth alone rather than guessing. The directive line itself
    contributes no braces, here or in either caller."""
    if _C_COND_OPEN_RX.match(line):
        stack.append(depth)
    elif _C_COND_ARM_RX.match(line):
        if stack:
            return stack[-1]
    elif _C_COND_CLOSE_RX.match(line):
        if stack:
            stack.pop()
    return depth


def c_linkage_transparent(line: str, prev_code_line: str) -> bool:
    """True when the FIRST `{` on `line` opens linkage rather than scope --
    the second rule both C depth walks share. `extern "C" {` writes the
    brace on the linkage line; `extern "C"` followed by a bare `{` on the
    next line is the same declaration with the brace one line down, and a
    per-line pattern sees only the first, silently putting a whole header
    at depth 1. `prev_code_line` is the immediately preceding NON-BLANK
    code line ("" when there is none), and it licenses the transparency
    only in its brace-less form, so a one-line `extern "C" {` cannot also
    make the next line's brace transparent."""
    return (_C_LINKAGE_BRACE_RX.search(line) is not None
            or _C_LINKAGE_HEAD_RX.match(prev_code_line) is not None)

# Bounds. A parameter list that does not close within this many lines, or
# a typedef that never reaches a depth-0 `;`, is refused rather than
# guessed at from text arbitrarily far below -- and REFUSED IS COUNTED:
# both bounds report under the `bound_exceeded` cause, so a shape this
# grammar walked away from is never silence. (The INDENTED path keeps its
# own vocabulary: a line off column 0 was already declined by the column-0
# rule, and whether it was a definition at all is exactly what the
# unresolved head would have said -- it is disclosed as
# `c_indented_definitions_held`, never as a refused definition.)
_C_PAREN_SCAN_LINES = 12
_C_TYPEDEF_SCAN_LINES = 300

# The counted-not-read facts, keyed by the coverage token each is emitted
# under, and the refusals, keyed by cause. Same lifecycle as
# JAVA_SPAN_WALK_FALLBACKS above: cleared at build_symbols_artifact entry
# and read back there, so a count is always that one scan's own.
C_HELD_TOKENS = ("c_anonymous_type_bodies", "c_indented_definitions_held",
                 "c_macro_invocations_held")
C_HELD_COUNTS = Counter()
C_DEFINITION_REFUSALS = Counter()


class _CScan:
    """One C file's blanked lines, plus the four facts the grammar reads
    off every one of them: whether the line is a continuation TAIL of the
    line above (a macro body line, never code), whether it is itself a
    preprocessor directive, the brace depth in front of it, and the PAREN
    depth in front of it.

    THE PAREN DEPTH IS WHAT SAYS "THIS LINE IS A CONTINUATION". A header
    whose parameter list runs over two lines leaves the second line
    beginning inside an unclosed `(`, and that line can be shaped exactly
    like a definition head -- `size_t *idx, void (**cb)(void *))` carries
    type tokens, an identifier, an argument list and a body brace on the
    line below. Read as a head it produces a definition (or a held count)
    for a fragment of the header ABOVE it, under whatever name its
    declarator happens to spell. No name guard can catch that class: the
    name it computes is an ordinary identifier. Only the position can,
    and the position is this number.

    Directives and their tails are excluded from the depth computation as
    well as from the scan -- a macro body's braces are text, not scope --
    but a CONDITIONAL directive still steers it: both arms of an `#ifdef`
    are live text here, so each arm is made to start at the depth the
    conditional itself began at (c_conditional_depth). An `extern "C" {`
    brace is TRANSPARENT to the depth because it opens linkage rather than
    a scope, whether the brace is written on the linkage line or on the
    next one (c_linkage_transparent): without that, every declaration in a
    header wrapped for C++ consumers sits at depth 1 and the whole file
    reads as empty, its public typedefs included. A stray close clamps at
    zero rather than going negative."""

    def __init__(self, raw_text: str):
        self.raw = raw_text
        self.raw_lines = raw_text.split("\n")
        # blank() is length-and-newline-preserving, so this list is
        # index-aligned with raw_lines and a (line, column) found in one
        # is a valid position in the other.
        self.lines = blank(raw_text, **_C_EXTRACT_BLANK_CONFIG).split("\n")
        self.line_offsets = _line_start_offsets(self.raw_lines)
        n = len(self.lines)
        # the RAW predecessor decides a tail: a line comment's own
        # trailing backslash is blanked away, and it continues the line
        # all the same.
        self.is_tail = [False] * n
        for i in range(1, n):
            self.is_tail[i] = self.raw_lines[i - 1].rstrip().endswith("\\")
        self.is_directive = [
            (not self.is_tail[i]) and self.lines[i].lstrip().startswith("#")
            for i in range(n)]
        self.depth_before = [0] * n
        self.paren_before = [0] * n
        depth = 0
        parens = 0
        conditional = []
        prev_code = ""
        for i, ln in enumerate(self.lines):
            self.depth_before[i] = depth
            self.paren_before[i] = parens
            if self.is_tail[i]:
                continue
            if self.is_directive[i]:
                depth = c_conditional_depth(ln, depth, conditional)
                continue
            opens = ln.count("{")
            if opens and c_linkage_transparent(ln, prev_code):
                opens -= 1
            depth = max(0, depth + opens - ln.count("}"))
            # The paren carry runs over the same lines the brace walk
            # counts -- a directive's or a macro tail's parentheses are
            # text, not an open argument list -- and clamps at zero the
            # same way, so a stray close cannot make a later line read as
            # a continuation of nothing.
            parens = max(0, parens + ln.count("(") - ln.count(")"))
            if ln.strip():
                prev_code = ln

    def is_code(self, i: int) -> bool:
        return (0 <= i < len(self.lines) and not self.is_tail[i]
                and not self.is_directive[i])

    def next_code_line(self, i: int) -> int:
        """The next NON-BLANK code line below `i`, or -1. A directive or a
        continuation tail in between ENDS the search rather than being
        stepped over -- that bound is what keeps a brace-less
        macro-invocation header out of the function grammar."""
        for j in range(i + 1, len(self.lines)):
            if self.is_code(j) and self.lines[j].strip():
                return j
            if self.is_directive[j] or self.is_tail[j]:
                return -1
        return -1

    def prev_code_line(self, i: int) -> int:
        """next_code_line's mirror, upward -- the split shape's own
        two-line window."""
        for j in range(i - 1, -1, -1):
            if self.is_code(j) and self.lines[j].strip():
                return j
            if self.is_directive[j] or self.is_tail[j]:
                return -1
        return -1


def _c_close_paren(scan: "_CScan", li: int, ci: int):
    """The (line, column) of the `)` matching the `(` at lines[li][ci], or
    None when the group does not close within _C_PAREN_SCAN_LINES lines or
    a directive/tail interrupts it."""
    depth = 0
    for lj in range(li, min(li + _C_PAREN_SCAN_LINES, len(scan.lines))):
        if lj != li and not scan.is_code(lj):
            return None
        ln = scan.lines[lj]
        for cj in range(ci if lj == li else 0, len(ln)):
            if ln[cj] == "(":
                depth += 1
            elif ln[cj] == ")":
                depth -= 1
                if depth == 0:
                    return (lj, cj)
    return None


def _c_terminator(scan: "_CScan", lj: int, cj: int) -> str:
    """The first of `{` / `;` / `=` after the close paren, on that line or
    on the NEXT non-blank code line -- the BOUNDED lookahead. `{` is what
    makes the shape a definition; a K&R header's parameter declaration, a
    prototype's `;`, an initializer's `=`, or nothing at all is not."""
    for ch in scan.lines[lj][cj + 1:]:
        if ch in "{;=":
            return ch
    nb = scan.next_code_line(lj)
    if nb < 0:
        return ""
    for ch in scan.lines[nb]:
        if ch in "{;=":
            return ch
    return ""


def _c_is_pure_type_run(line: str) -> bool:
    """The split shape's prior line: type and qualifier words alone. It may
    be INDENTED (imported third-party C writes ` static Bigint *`) as long
    as its brace depth is 0 -- the NAME line itself stays strictly at
    column 0, and this no-punctuation rule is what keeps the relaxation
    safe."""
    if not line.strip() or any(ch in line for ch in "(;{=,"):
        return False
    return bool(_C_IDENT_RX.search(line))


def _c_refused(scan: "_CScan", i: int, line: str) -> str:
    """The belt over the braces: a definition-shaped line carrying a `##`
    token paste, or itself ending in a backslash, is refused on its own
    terms whatever the depth accounting says -- both are macro text whose
    real name is built at expansion time. Returns the refusal cause, or ""
    when the line is admissible."""
    if "##" in line:
        return "token_paste"
    if scan.raw_lines[i].rstrip().endswith("\\"):
        return "continuation_head"
    return ""


def _c_head_text(line: str) -> str:
    """A definition head: the line up to its terminator (`{`, `;` or `=`),
    or the whole line when the terminator sits further down. Everything a
    name rule may read lives in front of that character."""
    for k, ch in enumerate(line):
        if ch in "{;=":
            return line[:k]
    return line


def _c_head_groups(head: str) -> list:
    """Every identifier-with-argument-list group written at paren depth 0
    on a definition head, in the order they are written.

    A head can carry MORE THAN ONE, and the first one is not the function:
    `__attribute__((noinline)) void f(void)` writes the compiler
    specifier's own group first, and `RETURN_T(handle) make(void)` writes
    the macro that spells the return type first. Depth 0 is what keeps a
    group written INSIDE another one out of the list at all (a specifier's
    arguments can be call-shaped themselves).

    HOW MANY there are is the SHAPE question -- a head carrying two of
    them is a single-line header whatever sits before its first
    parenthesis -- and WHICH ONE names the definition is the NAME question
    (_c_head_name). Both read this one list, so the shape a head is given
    and the name it is read under can never disagree."""
    depth_at = []
    depth = 0
    for ch in head:
        depth_at.append(depth)
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
    return [m.group(1) for m in _C_HEAD_GROUP_RX.finditer(head)
            if depth_at[m.start()] == 0]


def _c_head_name(head: str) -> str:
    """The LAST of those groups -- the declarator's own. Reading the
    identifier in front of the FIRST parenthesis instead names the
    specifier or the macro: a phantom that mints silently, becomes a
    unique definer, and draws call edges at every site sharing that
    name."""
    groups = _c_head_groups(head)
    return groups[-1] if groups else ""


def _c_definition_name(head: str, after_paren: str) -> str:
    """THE DECLARATOR RULE for a function header: when the declarator opens
    `( *` the name is the identifier inside the innermost parenthesized
    declarator (`void (*f(int))(char)` is a definition of `f`); otherwise
    it is the head's own last depth-0 argument-list group (_c_head_name)."""
    if _C_DECLARATOR_OPEN_RX.match(after_paren):
        m = _C_DECLARATOR_NAME_RX.search(after_paren)
        if m:
            return m.group(1)
    return _c_head_name(head)


def _c_symbol(scan: "_CScan", line_idx: int, name: str, kind: str,
              signature: str, visibility: str, doc_anchor: int = -1) -> dict:
    """One C symbol row. `line_idx` is the line the symbol is REPORTED at
    -- for the split shape, the line the name itself is written on.
    `doc_anchor` is the definition's own FIRST line, which for the split
    shape is the type line ABOVE the name: the block comment immediately
    above THAT line is the one that binds, so the two are separate
    parameters and default to the same line everywhere else."""
    anchor = line_idx if doc_anchor < 0 else doc_anchor
    start = scan.line_offsets[anchor]
    return {"name": name, "kind": kind, "signature": signature,
            "line": line_idx + 1,
            "doc": _doc_above_block(scan.raw, start, markers=("/*", "*/"),
                                    raw_lines=scan.raw_lines,
                                    line_offsets=scan.line_offsets),
            "visibility": visibility}


def _c_function(scan: "_CScan", i: int, ln: str, tokens: list, paren: int):
    """The function grammar at column 0, both shapes -- tried BEFORE the
    types grammar on every line, because a function returning a struct is a
    function, not a second phantom type.

    Shape A is the single-line header: type tokens, the name, the parameter
    list, and the body brace on this or the next non-blank line. A header
    whose only token before the `(` is its own return type is Shape A too
    when the declarator opens `( *` -- a function returning a function
    pointer keeps its name inside that declarator.

    Shape B is the split (GNU) header: a bare `name(args)` line at column 0
    whose immediately preceding non-blank line sits at depth 0 and is a
    pure type/qualifier run. Qualifiers UNION across the two lines before
    the visibility verdict, so a `static` written on the type line still
    makes the definition file-private.

    A single-token line with no body brace is a bare macro invocation --
    seen, held and counted, never expanded."""
    after = ln[paren:]
    close = _c_close_paren(scan, i, paren)
    if close is None:
        # The head never resolved inside its own bound, so NEITHER shape
        # can be decided from it and neither can an invocation -- the
        # terminator that would have separated those readings is exactly
        # what is missing. One fact, one cause, counted rather than
        # walked away from in silence.
        C_DEFINITION_REFUSALS["bound_exceeded"] += 1
        return None
    term = _c_terminator(scan, close[0], close[1])
    head = _c_head_text(ln)
    # THE SHAPE TEST COUNTS DEPTH-0 ARGUMENT-LIST GROUPS, not the tokens in
    # front of the first parenthesis. A head that writes TWO of them is a
    # single-line header even when nothing precedes the first one -- a
    # macro spelling the return type (`RETURN_T(handle) make(void) {`) or a
    # storage specifier standing alone in front of it takes that shape --
    # and counting tokens instead would send such a head to the split branch,
    # where it matches neither the split shape nor an invocation and would be
    # dropped with no symbol and no counter. A head with ONE group is
    # unaffected by this clause and keeps the split/invocation reading
    # exactly, terminator by terminator.
    if (len(tokens) >= 2 or _C_DECLARATOR_OPEN_RX.match(after)
            or (term == "{" and len(_c_head_groups(head)) >= 2)):
        if term != "{":
            return None
        name = _c_definition_name(head, after)
        if not name or name in _C_NAME_GUARD:
            C_DEFINITION_REFUSALS["name_guard"] += 1
            return None
        cause = _c_refused(scan, i, ln)
        if cause:
            C_DEFINITION_REFUSALS[cause] += 1
            return None
        return _c_function_row(scan, i, i, close, "static" in tokens, name)
    name = tokens[0]
    prior = scan.prev_code_line(i)
    prior_tokens = (_C_IDENT_RX.findall(scan.lines[prior]) if prior >= 0
                    else [])
    prior_ok = (prior >= 0 and scan.depth_before[prior] == 0
                and _c_is_pure_type_run(scan.lines[prior]))
    if prior_ok and term == "{":
        if name in _C_NAME_GUARD:
            C_DEFINITION_REFUSALS["name_guard"] += 1
            return None
        cause = _c_refused(scan, i, ln)
        if cause:
            C_DEFINITION_REFUSALS[cause] += 1
            return None
        is_static = "static" in prior_tokens or "static" in tokens
        return _c_function_row(scan, prior, i, close, is_static, name)
    if name in _C_NAME_GUARD:
        # A head whose ONLY leading token is a keyword or a compiler
        # specifier (`__declspec(dllexport) void f(void) {`) names nothing
        # this grammar may mint. When it carries a body brace it is a
        # definition all the same, so the refusal is COUNTED rather than
        # passed over in silence -- and it is never a macro invocation,
        # which is what the same guard word already said here.
        if term == "{":
            C_DEFINITION_REFUSALS["name_guard"] += 1
        return None
    if not (prior_ok and term == ";") and term != "{":
        C_HELD_COUNTS["c_macro_invocations_held"] += 1
    return None


def _c_function_row(scan: "_CScan", anchor: int, name_line: int, close,
                    is_static: bool, name: str) -> dict:
    """The signature runs from the definition's FIRST line (the type line
    for the split shape) through its own closing parenthesis, whitespace-
    collapsed -- always complete, because a parameter list that never
    closed inside the bound produced no terminator and so never reached
    here. The row is reported at the line the NAME is written on. `static`
    is C's file-private linkage, so it is the visibility verdict itself,
    not a modifier word beside one."""
    end = scan.line_offsets[close[0]] + close[1] + 1
    sig = re.sub(r"\s+", " ", scan.raw[scan.line_offsets[anchor]:end]).strip()
    return _c_symbol(scan, name_line, name, "function", sig,
                     "file" if is_static else "external", doc_anchor=anchor)


def _c_bodied_type_head(scan: "_CScan", i: int, ln: str) -> tuple:
    """(True, tag) when a column-0 struct/union/enum line is a BODIED TYPE
    -- (optional tag) alone between the keyword and the body `{`, with the
    brace on this line or the next non-blank one -- and (False, None) when
    it is not. `tag` is None for an anonymous body.

    THE TEST READS THE HEAD ALONE, never the rest of the line. Gating it
    on the whole line holding no parenthesis is the same test only for
    bodies written across several lines: a body whose fields fit on the
    one line puts its own parenthesis there (a function-pointer field
    writes two), and such a line would then escape this grammar entirely --
    a tagged type lost outright, an anonymous one missing from the count
    that is the whole reason the omission is honest."""
    after_kw = ln[_C_IDENT_RX.search(ln).end():]
    m = re.match(r"\s*([A-Za-z_]\w*)?\s*\{", after_kw)
    if m is not None:
        return True, m.group(1)
    m = re.match(r"\s*([A-Za-z_]\w*)?\s*$", after_kw)
    if m is None:
        return False, None
    nb = scan.next_code_line(i)
    if nb < 0 or not scan.lines[nb].lstrip().startswith("{"):
        return False, None
    return True, m.group(1)


def _c_bodied_type(scan: "_CScan", i: int, keyword: str, tag):
    """A bodied struct/union/enum at column 0. A TAGGED body is a symbol of
    that kind; an ANONYMOUS one with no enclosing typedef declares no name
    a reader could ever refer to, so it is not a symbol -- the omission
    gets a number instead of silence."""
    if tag is None:
        C_HELD_COUNTS["c_anonymous_type_bodies"] += 1
        return None
    return _c_symbol(scan, i, tag, keyword, f"{keyword} {tag}", "external")


def _c_typedef(scan: "_CScan", i: int):
    """A `typedef` at column 0. The terminator is the DEPTH-0 semicolon --
    never the first semicolon met, which belongs to a struct FIELD and
    would name the type after one of its members -- and the name comes from
    the declarator rule shared with the function grammar, applied to the
    typedef's DEPTH-0 TEXT alone: a function-pointer FIELD inside the body
    is a `( *` declarator too, so searching the whole text names the
    typedef after that field instead of after itself."""
    text, outer = _c_typedef_text(scan, i)
    if text is None:
        C_DEFINITION_REFUSALS["bound_exceeded"] += 1
        return None
    m = _C_DECLARATOR_NAME_RX.search(outer)
    if m:
        name = m.group(1)
    else:
        ids = _C_IDENT_RX.findall(text)
        name = ids[-1] if ids else ""
    if not name or name in _C_NAME_GUARD:
        C_DEFINITION_REFUSALS["typedef_name_guard"] += 1
        return None
    return _c_symbol(scan, i, name, "typedef", f"typedef {name}", "external")


def _c_typedef_text(scan: "_CScan", i: int):
    """(text, outer): the typedef's own text from its line down to its
    DEPTH-0 semicolon, and the part of that text written OUTSIDE its body
    braces. (None, None) when no depth-0 `;` arrives within
    _C_TYPEDEF_SCAN_LINES lines -- refused rather than named from whatever
    identifier happens to sit furthest down.

    The two views answer the typedef's two name rules. `outer` is what the
    declarator rule reads, so a `( *` group belonging to a FIELD cannot be
    mistaken for the typedef's own declarator; the tail rule reads `text`,
    whose last identifier is already the name in front of the depth-0
    semicolon that ended the walk."""
    depth = 0
    parts = []
    outer = []
    for lj in range(i, min(i + _C_TYPEDEF_SCAN_LINES, len(scan.lines))):
        if lj > i and not scan.is_code(lj):
            continue
        ln = scan.lines[lj]
        for cj, ch in enumerate(ln):
            if ch == "{":
                depth += 1
                continue
            if ch == "}":
                depth -= 1
                continue
            if depth != 0:
                continue
            outer.append(ch)
            if ch == ";":
                parts.append(ln[:cj + 1])
                return "\n".join(parts), "".join(outer)
        parts.append(ln)
        outer.append("\n")
    return None, None


def _c_indented_definition(scan: "_CScan", i: int, ln: str, tokens: list,
                           paren: int) -> None:
    """A single-line definition that is itself INDENTED -- the shape a
    generated lexer's buffer API takes. The column-0 story is kept rather
    than relaxed to brace depth 0, so this is seen and deliberately not
    read; the hole it leaves gets its own number.

    ONE GRAMMAR EVERYWHERE: the head this counter admits is the head the
    column-0 reader admits, and it is named by the same rule. A head whose
    return type is spelled by a macro writes no token in front of its
    first parenthesis, so a token count alone declines it -- and an
    indented definition that is not counted is exactly the silent hole
    this counter exists to close, in miniature."""
    if paren < 0:
        return
    if tokens[0] in _C_STMT_KEYWORDS or tokens[0] == "typedef":
        return
    close = _c_close_paren(scan, i, paren)
    if close is None or _c_terminator(scan, close[0], close[1]) != "{":
        return
    head = _c_head_text(ln)
    if len(tokens) < 2 and len(_c_head_groups(head)) < 2:
        return
    # the SAME name rule the column-0 grammar uses, so the counter and the
    # reader can never disagree about what a head is called.
    name = _c_definition_name(head, ln[paren:])
    if name and name not in _C_NAME_GUARD:
        C_HELD_COUNTS["c_indented_definitions_held"] += 1


def extract_c_symbols(raw_text: str) -> list:
    """Tier 6: C definitions read at column 0 and brace depth 0. Emits kind
    "function" (both the single-line and the split shape), "struct" /
    "union" / "enum" for a TAGGED bodied type, and "typedef". Visibility is
    "file" for a `static` definition -- C's own file-private linkage, the
    qualifier unioned across the split shape's two lines -- and "external"
    otherwise. EVERY definition site is listed: both arms of an `#ifdef`
    are live text here, so a function defined once per platform branch
    appears once per branch, never deduped to one row and never tripled."""
    scan = _CScan(raw_text)
    out = []
    for i, ln in enumerate(scan.lines):
        if not scan.is_code(i) or not ln.strip():
            continue
        if scan.depth_before[i] != 0:
            continue
        # A line that BEGINS inside an unclosed parenthesis continues the
        # header above it and is never a candidate head of its own --
        # refused HERE, once, in front of every branch below (both column-0
        # shapes, the bodied types, the typedef head, the indented counter
        # and the macro-invocation counter), because a continuation is not
        # a thing one branch can be wrong about while the others are right.
        if scan.paren_before[i] > 0:
            continue
        paren = ln.find("(")
        tokens = _C_IDENT_RX.findall(ln[:paren] if paren >= 0 else ln)
        if not tokens:
            continue
        if ln[0].isspace():
            _c_indented_definition(scan, i, ln, tokens, paren)
            continue
        keyword = tokens[0]
        if keyword in _C_STMT_KEYWORDS:
            continue
        bodied, tag = ((False, None) if keyword not in _C_TYPE_KEYWORDS
                       else _c_bodied_type_head(scan, i, ln))
        if keyword == "typedef":
            sym = _c_typedef(scan, i)
        elif bodied:
            sym = _c_bodied_type(scan, i, keyword, tag)
        elif paren >= 0:
            sym = _c_function(scan, i, ln, tokens, paren)
        else:
            sym = None
        if sym is not None:
            out.append(sym)
    out.sort(key=lambda s: (s["line"], s["name"]))
    return out


# ===========================================================================
# Tier 7 — Ruby. Definitions are read off a SCOPE STACK keyed on EXPANDED
# INDENTATION COLUMN (tab width 8), never brace/paren depth: Ruby's `end`
# closes whatever construct opened at its own indentation, and column 0 is
# not where a `def` lives here (a `def` usually sits inside a class or
# module body), so C's column-0 tier does not transfer.
# Only `class NAME`, `module NAME` and `class << self` push a scope frame;
# every other Ruby block construct (`do`, `if`, `describe … do`, …) is left
# untracked on purpose — a `def` found indented with none of those open is
# HELD (RB_HELD_COUNTS["rb_block_scope_owner_held"]), never misread as an
# ordinary top-level method.
# ===========================================================================

_RB_IDENT = r"[A-Za-z_]\w*"
_RB_VIS_PREFIX = r"(?:private|public|protected|module_function)"
# Longest-first so a multi-character operator is never cut short at its own
# shorter prefix (`[]=` tried before `[]`, `<=>` before `<=`/`<`).
_RB_OPERATORS_BY_LEN = tuple(sorted({
    "[]", "[]=", "<=>", "==", "===", "=~", "!~", "!=", "<<", ">>",
    "<", "<=", ">", ">=", "+", "-", "*", "/", "%", "**",
    "!", "~", "^", "&", "|", "+@", "-@", "!@", "`",
}, key=len, reverse=True))
_RB_PLAIN_NAME_RX = re.compile(r"^(" + _RB_IDENT + r")([?!=]?)")
# A receiver token dotted onto a name, captured WHOLE and classified by its
# own shape afterward (self / a constant path / an ivar-cvar-global / a
# plain local) -- see _rb_receiver_kind. Tried BEFORE the name charset ever
# runs: running the charset first matches the receiver's own text in full,
# with nothing left to truncate, so nothing refuses and a local variable's
# name is minted as though it were the method.
_RB_RECEIVER_RX = re.compile(
    r"^(" + _RB_IDENT + r"|@@?" + _RB_IDENT + r"|\$" + _RB_IDENT +
    r"|(?:::)?[A-Z]\w*(?:::[A-Z]\w*)*)\s*\.\s*(.*)$")
_RB_CONST_PATH_RX = re.compile(r"^(?:::)?[A-Z]\w*(?:::[A-Z]\w*)*")
_RB_DEF_LINE_RX = re.compile(r"^(?:" + _RB_VIS_PREFIX + r"\s+)?def\s+(.*)$")
_RB_SCOPE_LINE_RX = re.compile(r"^(class|module)\s+(.*)$")
_RB_SINGLETON_SELF_RX = re.compile(r"^class\s*<<\s*self\s*$")
_RB_SINGLETON_OBJ_RX = re.compile(r"^class\s*<<\s*(?!self\s*$).+$")
_RB_END_FIRST_RX = re.compile(r"^end\b")
# A BARE marker -- the whole line is just the keyword -- is a stateful call
# that changes the default visibility of every def AFTER it; the grammar
# discloses that statefulness with a count rather than simulating it (a
# method's own `visibility` field stays "" regardless -- see extract_ruby_symbols).
_RB_VIS_BARE_RX = re.compile(r"^" + _RB_VIS_PREFIX + r"\s*$")
# The same keyword with an argument on the same line (`private :foo`,
# `module_function def bar` would ALSO match this shape, but that second
# form is a real definition already read by _RB_DEF_LINE_RX above -- this
# regex is only ever consulted once DEF_LINE has already failed to match,
# so the two can never double-count the same line.
_RB_VIS_ARG_RX = re.compile(r"^" + _RB_VIS_PREFIX + r"\s+\S")
# The metaprogramming token set, ALIAS_METHOD BEFORE bare ALIAS: `\b...\b`
# on both ends already stops "alias" from matching inside "alias_method"
# (there is no word boundary between its own "s" and the "_" that follows),
# so the two can never double-count either way -- alias_method is listed
# first for clarity, not because \b needs the help. Bare `alias` defines
# real public API (`alias [] new`) and is the identical fact as
# `alias_method`, which is why both are counted, not an oversight.
_RB_META_RX = re.compile(
    r"\b(attr_accessor|attr_reader|attr_writer|define_method|"
    r"method_missing|class_eval|instance_eval|alias_method|alias)\b")

# The counted-not-read facts (a def or scope-opener line was seen and
# either minted under a shape worth disclosing, or not minted at all) and
# the refusals (the shape looked like a definition attempt and was
# inadmissible) -- the same two-Counter split as C's own C_HELD_COUNTS /
# C_DEFINITION_REFUSALS above. Cleared at build_symbols_artifact entry and
# read back there into the coverage cell, the same lifecycle as C's own,
# so a count is always that one scan's own.
RB_HELD_COUNTS = Counter()
RB_DEFINITION_REFUSALS = Counter()


def _rb_indent_column(line: str) -> int:
    """Expanded column count, tab width 8 -- a character count makes a tab
    indent 1 and pops an enclosing class permanently."""
    col = 0
    for ch in line:
        if ch == "\t":
            col += 8 - (col % 8)
        elif ch == " ":
            col += 1
        else:
            break
    return col


def _rb_pop_ge(stack: list, column: int) -> None:
    """Pop every scope-stack entry at or past `column`, DESTRUCTIVELY: the
    stack after the pop is the stack the next line sees. The identical call
    closes a scope from a deeper scope-opener, a sibling/outer `def`, AND a
    dedent `end` line -- indentation-keyed, never an `end` depth counter
    (which desyncs the moment one `end` is missing or extra)."""
    while stack and stack[-1][0] >= column:
        stack.pop()


def _rb_scope_name(rest: str):
    """The declared name is the constant path immediately after `class`/
    `module`; everything from the first `<` or `;` onward is NOT part of
    the name (a superclass clause or a same-line compound's own tail would
    otherwise mint a name carrying it, e.g. `Headers < Hash` or `Frame; def
    emit; end; end`, contaminating every descendant's own constant path).
    None -- refused -- when the truncated head is not itself, in full, a
    valid constant path."""
    head = rest.split("<", 1)[0].split(";", 1)[0].strip()
    m = _RB_CONST_PATH_RX.match(head)
    if m and m.group(0) == head:
        return head
    return None


def _rb_receiver_kind(token: str) -> str:
    """Classifies an already-captured receiver token by shape alone -- the
    same four-way split for every def, whichever branch of the regex
    happened to capture it: `self` reads at class scope; a constant or
    constant path is a nameable owner, read as a class method on it; an
    `@ivar`/`@@cvar`/`$global` or a plain local identifier names no static
    owner and is refused."""
    if token == "self":
        return "self"
    if token[0] in "@$":
        return "ivar_cvar_global"
    head = token[2:] if token.startswith("::") else token
    return "CONSTANT" if head[:1].isupper() else "local"


def _rb_method_name(rest: str):
    """MAXIMAL MUNCH from the first non-space after `def` (or after a
    stripped receiver): the longest OPERATOR name that fits, terminated by
    `(`, `;`, whitespace or end-of-line; otherwise the plain identifier
    charset, where a trailing `?`/`!`/`=` is part of the name only when
    ADJACENT -- `def x=(v)` -> "x="; whitespace before a `=` opens a Ruby 3
    endless method body instead (`def x = @x` -> "x"), which this same
    adjacency requirement already gives for free, no separate check
    needed. None -- REFUSED, counted, never a partial name -- when the
    first token matches neither shape."""
    rest = rest.strip()
    if not rest:
        return None
    for op in _RB_OPERATORS_BY_LEN:
        if rest.startswith(op):
            tail = rest[len(op):]
            if not tail or tail[0] in "(; \t":
                return op
    m = _RB_PLAIN_NAME_RX.match(rest)
    if not m:
        return None
    base, suf = m.group(1), m.group(2)
    return base + suf if suf else base


def extract_ruby_symbols(raw_text: str) -> list:
    """Tier 7: Ruby `def`/`class`/`module` read off an indentation-keyed
    scope stack over comment/string/heredoc-blanked text (Ruby's `#`
    comments, `=begin`/`=end` blocks, string literals and heredoc bodies
    are the blanker's job, not this grammar's -- see `_LANG_BLANK_CONFIG
    ["rb"]`). `visibility` is always "" (the grammar discloses statefulness
    rather than simulating it: a private/public/protected/module_function
    marker in front of a `def` is read only far enough to find the `def`
    behind it, never applied to the row). The same disclose-don't-simulate
    posture covers two more shapes this grammar does not read as symbols:
    a BARE visibility marker (RB_HELD_COUNTS["rb_visibility_marker_held"])
    and one with an argument (RB_HELD_COUNTS["visibility_with_arg"]) both
    change or query state rather than define anything; attr_accessor/
    attr_reader/attr_writer/define_method/method_missing/class_eval/
    instance_eval/alias_method/bare alias all implicitly define methods
    this grammar does not model (RB_HELD_COUNTS["meta_<token>"], summed under
    RB_HELD_COUNTS["rb_metaprogramming_held"])."""
    blanked = _blank_lang(raw_text, "rb")
    raw_lines = raw_text.split("\n")
    lines = blanked.split("\n")
    offsets = _line_start_offsets(raw_lines)
    stack: list = []          # [(indent_column, kind, name_or_None)]
    out = []
    for idx, line in enumerate(lines):
        stripped = line.lstrip(" \t")
        if not stripped:
            continue
        column = _rb_indent_column(line)
        lead = len(line) - len(stripped)
        # The RAW line's code portion only, leading whitespace and any
        # trailing (already-blanked-to-spaces) comment both excluded --
        # rstrip() on the BLANKED line finds where real code ends because
        # a trailing comment is blanked to spaces there, contiguous with
        # genuine trailing whitespace; that same index into the RAW line
        # is safe because blank() is length-preserving.
        raw_code = raw_lines[idx][lead:len(line.rstrip())]
        start = offsets[idx] + lead

        if _RB_END_FIRST_RX.match(stripped):
            _rb_pop_ge(stack, column)
            continue
        if _RB_SINGLETON_SELF_RX.match(stripped):
            _rb_pop_ge(stack, column)
            stack.append((column, "singleton", None))
            RB_HELD_COUNTS["class_singleton_self"] += 1
            continue
        if _RB_SINGLETON_OBJ_RX.match(stripped):
            # The identical fact as `def obj.NAME` below -- a singleton on
            # a runtime object, nameable by neither -- so it shares that
            # counter rather than mint one, and is never pushed as a scope.
            RB_DEFINITION_REFUSALS["rb_singleton_on_object_refused"] += 1
            continue

        msc = _RB_SCOPE_LINE_RX.match(stripped)
        if msc:
            kw, rest = msc.group(1), msc.group(2)
            if ";" in line:
                RB_HELD_COUNTS["rb_same_line_compound_held"] += 1
            name = _rb_scope_name(rest)
            _rb_pop_ge(stack, column)
            if name is None:
                RB_DEFINITION_REFUSALS["scope_opener_name_refused"] += 1
                continue
            stack.append((column, kw, name))
            out.append({
                "name": name, "kind": kw, "signature": f"{kw} {name}",
                "line": idx + 1,
                "doc": _doc_above_line_prefix(raw_text, start, "#"),
                "visibility": "",
            })
            continue

        mdef = _RB_DEF_LINE_RX.match(stripped)
        if mdef:
            rest = mdef.group(1)
            if ";" in line:
                RB_HELD_COUNTS["rb_same_line_compound_held"] += 1
            _rb_pop_ge(stack, column)
            receiver_kind = None
            rm = _RB_RECEIVER_RX.match(rest)
            if rm:
                receiver_kind = _rb_receiver_kind(rm.group(1))
                if receiver_kind in ("local", "ivar_cvar_global"):
                    RB_DEFINITION_REFUSALS[
                        "rb_singleton_on_object_refused"] += 1
                    RB_DEFINITION_REFUSALS[
                        "receiver_" + receiver_kind] += 1
                    continue
                rest = rm.group(2)
            name = _rb_method_name(rest)
            if name is None:
                RB_DEFINITION_REFUSALS["method_name_refused"] += 1
                continue
            class_scope = (receiver_kind in ("self", "CONSTANT")
                          or any(k == "singleton" for _, k, _ in stack))
            path = "::".join(n for _, _, n in stack if n)
            if not path and column > 0:
                RB_HELD_COUNTS["rb_block_scope_owner_held"] += 1
            RB_HELD_COUNTS["scope_class" if class_scope
                          else "scope_instance"] += 1
            if receiver_kind:
                RB_HELD_COUNTS["receiver_" + receiver_kind] += 1
            out.append({
                "name": name, "kind": "method",
                "signature": re.sub(r"\s+", " ", raw_code).strip(),
                "line": idx + 1,
                "doc": _doc_above_line_prefix(raw_text, start, "#"),
                "visibility": "",
            })
        elif _RB_VIS_BARE_RX.match(stripped):
            RB_HELD_COUNTS["rb_visibility_marker_held"] += 1
        elif _RB_VIS_ARG_RX.match(stripped):
            RB_HELD_COUNTS["visibility_with_arg"] += 1

        # Reached by a SUCCESSFULLY minted def (the `if mdef:` branch above
        # falls through here rather than continuing), by either visibility
        # elif, or by an ordinary line matching none of the above -- never
        # by `end`/singleton/scope-opener (each already continued) nor by a
        # REFUSED def (receiver- or name-refused, each already continued
        # too), so a metaprogramming call sharing a physical line with one
        # of those is not double-attributed to both facts.
        for m in _RB_META_RX.finditer(stripped):
            RB_HELD_COUNTS["meta_" + m.group(1)] += 1
            RB_HELD_COUNTS["rb_metaprogramming_held"] += 1
    out.sort(key=lambda s: (s["line"], s["name"]))
    return out


# ===========================================================================
# The Ruby disclosure layer, built on top of RB_HELD_COUNTS/
# RB_DEFINITION_REFUSALS above. Every sentence below carries the exact
# count the artifact also publishes as a flat coverage key -- the same
# single-source-of-truth shape ambitgraph.edges.c_include_blind_sentences
# already established for the C include lane. Each is built from a
# COVERAGE DICT, never from the Counters directly, so re-rendering it
# later from the already-published artifact (ambitgraph.codelib.
# _declared_blind_langs, at export time) reproduces the identical text
# the scan itself shipped.
# ===========================================================================
RB_VISIBILITY_UNSTATED_METHODS = "rb_visibility_unstated_methods"
RB_META_ATTR_HELD = "rb_metaprogramming_attr_held"
RB_META_OTHER_HELD = "rb_metaprogramming_other_held"

# The three "held" facts that get their OWN flat coverage key -- the
# identical role C_HELD_TOKENS plays for the C grammar above. The two
# metaprogramming families and the unstated-visibility population are
# DERIVED sums, not a single RB_HELD_COUNTS token, so they are set
# separately (see build_symbols_artifact) rather than listed here.
RB_HELD_TOKENS = ("rb_visibility_marker_held", "rb_same_line_compound_held",
                  "rb_block_scope_owner_held")

# The nine meta_<token> keys RB_HELD_COUNTS carries, split into the two
# facts this grammar discloses separately: attr_accessor/attr_reader/
# attr_writer certainly create a method (the family), where the
# remaining six may or may not, under a name this grammar cannot predict
# either way -- two different facts, never one merged count.
_RB_META_ATTR_TOKENS = ("meta_attr_accessor", "meta_attr_reader",
                        "meta_attr_writer")
_RB_META_OTHER_TOKENS = ("meta_define_method", "meta_method_missing",
                         "meta_class_eval", "meta_instance_eval",
                         "meta_alias_method", "meta_alias")


def _rb_meta_family_sums(held) -> tuple:
    """(attr_family_total, other_family_total) -- summed once here so
    build_symbols_artifact's own coverage keys and rb_symbol_blind_
    sentences' sentence text always read the identical two numbers."""
    return (sum(held.get(t, 0) for t in _RB_META_ATTR_TOKENS),
           sum(held.get(t, 0) for t in _RB_META_OTHER_TOKENS))


def rb_visibility_unstated_methods(files: list, repo, cache=None) -> int:
    """The population a reader actually needs: not how many private/
    protected/module_function MARKERS this scan saw
    (RB_HELD_COUNTS["rb_visibility_marker_held"] alone), but how many
    METHODS a marker's own state actually reaches -- a marker count
    handed to a reader on its own understates how many methods that
    state reaches (many times over).
    extract_ruby_symbols itself never tracks this (by design, visibility is
    disclosed, never simulated, and every method row's own `visibility`
    field stays "" regardless of this count) -- this is a SEPARATE,
    disclosure-only walk, reusing every regex and helper extract_ruby_
    symbols itself uses for scope tracking and def admission, verbatim,
    so the two scans can never disagree about which line is a
    scope-opener or a real definition. `public` resets the state exactly
    like leaving no marker at all -- only private/protected/
    module_function ever make a method's stated "" incomplete."""
    cache = cache if cache is not None else FileCache(repo)
    total = 0
    for f in files:
        if f.get("lang") != "rb":
            continue
        raw = cache.raw(f["uid"])
        if not raw:
            continue
        blanked = _blank_lang(raw, "rb")
        stack = [(-1, None)]          # [(indent_column, regime)]; sentinel
                                       # top-level frame, never popped
        for line in blanked.split("\n"):
            stripped = line.lstrip(" \t")
            if not stripped:
                continue
            column = _rb_indent_column(line)
            if _RB_END_FIRST_RX.match(stripped):
                _rb_pop_ge(stack, column)
                continue
            if _RB_SINGLETON_SELF_RX.match(stripped):
                _rb_pop_ge(stack, column)
                stack.append((column, None))
                continue
            if _RB_SINGLETON_OBJ_RX.match(stripped):
                continue
            msc = _RB_SCOPE_LINE_RX.match(stripped)
            if msc:
                _rb_pop_ge(stack, column)
                if _rb_scope_name(msc.group(2)) is not None:
                    stack.append((column, None))
                continue
            mdef = _RB_DEF_LINE_RX.match(stripped)
            if mdef:
                rest = mdef.group(1)
                _rb_pop_ge(stack, column)
                rm = _RB_RECEIVER_RX.match(rest)
                if rm:
                    if _rb_receiver_kind(rm.group(1)) in (
                            "local", "ivar_cvar_global"):
                        continue
                    rest = rm.group(2)
                if _rb_method_name(rest) is None:
                    continue
                if stack[-1][1] in ("private", "protected",
                                    "module_function"):
                    total += 1
            elif _RB_VIS_BARE_RX.match(stripped):
                keyword = stripped.split()[0]
                col, _ = stack[-1]
                stack[-1] = (col, None if keyword == "public" else keyword)
    return total


RB_METHOD_NAME_REFUSED_SENTENCE_PREFIX = (
    "A method definition line whose name does not fit any Ruby method "
    "name shape is refused outright")
RB_SINGLETON_ON_OBJECT_SENTENCE_PREFIX = (
    "A method defined directly on one specific runtime object, or a "
    "singleton class opened on an object other than self, is refused")
RB_VISIBILITY_SENTENCE_PREFIX = (
    "A private, protected, or module_function marker changes the "
    "default visibility of every method written after it, a stateful "
    "effect this grammar discloses rather than simulates")
RB_META_ATTR_SENTENCE_PREFIX = (
    "An attr_accessor, attr_reader, or attr_writer call defines one or "
    "more methods by name that this grammar does not read as symbols")
RB_META_REST_SENTENCE_PREFIX = (
    "A define_method, method_missing, class_eval, instance_eval, alias, "
    "or alias_method call can define or rename a method by a name this "
    "grammar cannot predict")
RB_SAME_LINE_COMPOUND_SENTENCE_PREFIX = (
    "A class, module, or method opener sharing its physical line with "
    "another statement, separated by a semicolon, is read for its own "
    "name only")
RB_BLOCK_SCOPE_OWNER_SENTENCE_PREFIX = (
    "A method definition found indented with no enclosing class, "
    "module, or singleton scope on the stack sits inside a block "
    "construct this grammar does not track")


def rb_symbol_blind_sentences(coverage: dict) -> list:
    """The Ruby symbol grammar's own per-scan disclosures, each present
    only when its cause occurred on this scan and each carrying the same
    number the coverage dict beside it publishes -- the identical
    fixed-prefix-plus-count shape ambitgraph.edges.c_include_blind_
    sentences established for the C include lane, applied here to the
    counted-not-read facts RB_HELD_COUNTS/RB_DEFINITION_REFUSALS track.
    `coverage` is the ALREADY-BUILT symbols.json coverage cell (or an
    equivalent dict in a test), never the Counters directly, so calling
    this again later from the published artifact reproduces the
    identical sentences byte for byte."""
    refused = coverage.get("rb_definitions_refused") or {}
    out = []
    name_refused = refused.get("method_name_refused", 0)
    if name_refused:
        out.append(BlindSentence(
            f"{RB_METHOD_NAME_REFUSED_SENTENCE_PREFIX}, never minted "
            f"under a truncated or guessed name — this covers a name "
            f"opening with a digit or any other character no Ruby "
            f"identifier or operator can start with. Held on this "
            f"scan: {name_refused}.",
            langs=frozenset({"rb"})))
    singleton_refused = refused.get("rb_singleton_on_object_refused", 0)
    if singleton_refused:
        out.append(BlindSentence(
            f"{RB_SINGLETON_ON_OBJECT_SENTENCE_PREFIX}: neither a local "
            f"variable, an instance or class variable, nor a global "
            f"names a static owner a reader could resolve, so this reader "
            f"mints nothing for either shape rather than guessing at an "
            f"owner. Held on this scan: {singleton_refused}.",
            langs=frozenset({"rb"})))
    marker = coverage.get("rb_visibility_marker_held", 0)
    unstated = coverage.get(RB_VISIBILITY_UNSTATED_METHODS, 0)
    if marker or unstated:
        out.append(BlindSentence(
            f"{RB_VISIBILITY_SENTENCE_PREFIX}: every method symbol "
            f"carries an empty visibility field regardless. This scan "
            f"saw {marker} such {count_word(marker, 'marker', 'markers')}, "
            f"but {unstated} {count_word(unstated, 'method falls', 'methods fall')} "
            f"under {count_word(marker, 'it', 'one of them')} (a private, protected, or "
            f"module_function region) and so "
            f"{count_word(unstated, 'reports', 'report')} an empty visibility "
            f"that is not the whole truth — the marker count alone "
            f"understates how many methods that state actually reaches.",
            langs=frozenset({"rb"})))
    attr_held = coverage.get(RB_META_ATTR_HELD, 0)
    if attr_held:
        out.append(BlindSentence(
            f"{RB_META_ATTR_SENTENCE_PREFIX}: the methods it creates "
            f"certainly exist and are certainly absent from this page. "
            f"Held on this scan: {attr_held}.",
            langs=frozenset({"rb"})))
    other_held = coverage.get(RB_META_OTHER_HELD, 0)
    if other_held:
        out.append(BlindSentence(
            f"{RB_META_REST_SENTENCE_PREFIX}: unlike the attr family, "
            f"whether a method is actually created, and under what "
            f"name, depends on an argument this grammar does not evaluate. "
            f"Held on this scan: {other_held}.",
            langs=frozenset({"rb"})))
    compound = coverage.get("rb_same_line_compound_held", 0)
    if compound:
        out.append(BlindSentence(
            f"{RB_SAME_LINE_COMPOUND_SENTENCE_PREFIX}: nothing else on "
            f"that same line is read as a separate definition. Held on "
            f"this scan: {compound}.",
            langs=frozenset({"rb"})))
    block_owner = coverage.get("rb_block_scope_owner_held", 0)
    if block_owner:
        out.append(BlindSentence(
            f"{RB_BLOCK_SCOPE_OWNER_SENTENCE_PREFIX} (a do block, an if "
            f"branch, a call taking a block, and similar shapes this "
            f"grammar does not track) — the method is still read, "
            f"indistinguishable on this page from a genuine top-level "
            f"definition. Held on this scan: {block_owner}.",
            langs=frozenset({"rb"})))
    return out


# ===========================================================================
# Tier 8 -- C++. Read at brace depth >= 0 off a SCOPE STACK, because most
# real C++ defines half its methods inside the class body and C's column-0
# shortcut cannot reach them.
#
# THE C GRAMMAR'S OUTPUT IS THE BASE, TAKEN VERBATIM. This tier only
# (a) REFINES a base row whose name the C rule truncated -- the out-of-line
# qualifier, `perimeter` -> `Widget::perimeter` -- and (b) ADDS rows C cannot
# reach. It never recomputes a shared shape.
#
# WHY: re-deriving a shared shape means matching C field by field -- visibility
# (C's `static` -> "file" internal-linkage rule), signature (cut at the brace)
# and typedef -- and that is a promise renewed on every edit. STARTING FROM C's
# OUTPUT is a property: losing or altering a C row is unreachable by
# construction.
# ===========================================================================

_CPP_FRAME_KINDS = {
    # mints_own_row / interior_bearing / owner_contributing -- THREE
    # questions, not two: a `namespace` is not itself a symbol, but a free
    # function inside one certainly is, and a function BODY is neither.
    "namespace": (False, True, True),
    "class": (True, True, True),
    "struct": (True, True, True),
    "union": (True, True, True),
    "function": (False, False, False),
    "init": (False, False, False),
    "linkage": (False, True, False),
}

_CPP_ID = r"[A-Za-z_]\w*"
_CPP_NS_RX = re.compile(r"^\s*(?:inline\s+)?namespace\b\s*(" + _CPP_ID +
                        r"(?:\s*::\s*" + _CPP_ID + r")*)?\s*\{")
# A NAMESPACE OPENED BY A MACRO OPENS NO FRAME.
#
# A library that writes `ACME_NAMESPACE_BEGIN`, not `namespace acme {`,
# gives `_CPP_NS_RX` nothing to match, so every symbol in it is read
# WITHOUT its namespace. A library that opens its namespaces with the
# keyword is unaffected.
#
# THE PREDICATE IS NAME-SHAPED ON PURPOSE, and it is narrower than the
# truth. A bare ALL-CAPS line alone would be too loose -- many such lines
# are not namespace macros -- so this asks for `NAMESPACE`
# inside the identifier. A project spelling its macro `ACME_BEGIN` goes
# uncounted, and that is the SAFE direction: a counter that claims less
# than it counts is honest, one that claims more is disclosure inflation.
#
# AND THE COUNTER COUNTS LINES, NOT NAMESPACES, which the sentence says
# outright: what a macro expands to is not on the line, so this grammar can
# see that a namespace macro was used and can never see how many names it
# cost. Naming the counter for the cost would claim a measurement nobody
# took.
_CPP_NS_MACRO_RX = re.compile(r"^\s*[A-Z][A-Z0-9_]*NAMESPACE[A-Z0-9_]*\s*$")
# AN ENUMERATION TYPE IS NOT READ.
#
# `_CPP_TAG_RX`'s kind alternation is class|struct|union, so neither
# `enum class flush_policy {` nor a plain `enum Kind {`
# matches anything, and no symbol is minted for the type or its
# enumerators.
#
# TWO SHAPES DELIBERATELY EXCLUDED, kept apart from the tagged enums:
#   * `enum { ... }` with NO TAG is ALREADY disclosed, by the no-tag
#     sentence this grammar SHARES with C. A second sentence over the same
#     shape is a duplicate, and a second counter over it would report one
#     blindness twice inside one coverage block. Such lines go uncounted
#     here on purpose.
#   * `enum class Forward;` is an OPAQUE DECLARATION -- no body, defines
#     nothing. Only definitions are read and only definitions are held; a
#     counter firing there would claim a blindness about a line with
#     nothing to be blind about. Hence the body brace is required.
# `[^;{]*` before the brace is what lets an explicit base type through
# (`enum class tone : int {`) while still refusing a declaration.
_CPP_ENUM_RX = re.compile(r"^\s*enum\s+(?:class\s+|struct\s+)?"
                          r"([A-Za-z_]\w*)\b[^;{]*\{")
_CPP_TAG_RX = re.compile(r"^\s*(?:template\s*<[^>]*>\s*)?"
                         r"(class|struct|union)\b\s+(?:\w+\s+)*?(" + _CPP_ID +
                         r")\b[^;{]*\{")
_CPP_TAG_NOBRACE_RX = re.compile(r"^\s*(?:template\s*<[^>]*>\s*)?"
                                 r"(class|struct|union)\b\s+(?:\w+\s+)*?(" +
                                 _CPP_ID + r")\b[^;{]*$")
# THE EXPORT MACRO MUST NOT BECOME THE CLASS NAME.
#
# `_CPP_TAG_RX`'s `(?:\w+\s+)*?` is LAZY, so it prefers zero repetitions and
# captures the FIRST identifier after the keyword. For every exported class
# -- `class ACME_API logger {`, `class ACME_EXPORT Store {` -- that
# identifier is the EXPORT MACRO, and the real class name is never read.
#
# THE SIZE OF IT: the class name also names the FRAME, and the frame owns
# every member. So every method of an exported class would read as
# `acme::ACME_EXPORT::Get`, not a few wrong class names.
#
# THE RULE: the name is the LAST QUALIFIED-IDENTIFIER in the
# HEAD -- the span from after the keyword to the first of `{`, `;`, a
# SINGLE `:`, `<`, `=` or `final` -- with parenthesised groups removed.
#
# WHY NOT SIMPLY MAKE THE QUANTIFIER GREEDY: it then captures `final` on
# `class ACME_API tone_printer final : ...`, and it can never hold a
# qualified name at all, because `\w+\s+` requires whitespace and
# `StoreImpl::Writer` has none.
#
# WHY QUALIFIED AND NOT BARE: `struct StoreImpl::Writer {` must stay
# `StoreImpl::Writer`. Out-of-line nested classes are common, and a
# bare-identifier rule renames every one of them, trading one naming
# defect for another.
#
# WHY PARENS ARE STRIPPED FIRST: `class ACME_VISIBILITY("default")
# parse_error` -- a macro's ARGUMENT contributes identifiers of its own.
_CPP_HEAD_QUALID = re.compile(r"[A-Za-z_]\w*(?:\s*::\s*[A-Za-z_]\w*)*")
_CPP_HEAD_PARENS = re.compile(r"\([^()]*\)")
_CPP_HEAD_SINGLE_COLON = re.compile(r"(?<!:):(?!:)")
_CPP_HEAD_KEYWORD = re.compile(r"^\s*(?:template\s*<[^>]*>\s*)?"
                               r"(?:class|struct|union)\b")
# Never a class name even when it stands last in the head.
_CPP_NOT_A_TAG_NAME = frozenset({
    "final", "public", "private", "protected", "virtual", "class",
    "struct", "union", "typename", "const", "typedef", "friend"})


def _cpp_tag_name(line: str, fallback: str | None = None) -> str | None:
    """The declared name of a class/struct/union header line.

    Returns `fallback` (the regex's first-identifier capture) when the head
    yields no candidate, so naming can never disagree with DETECTION about
    whether a header exists -- a header the regex matched but this could
    not name must still open its frame, or its members would silently lose
    their owner.
    """
    m = _CPP_HEAD_KEYWORD.match(line)
    if m is None:
        return fallback
    rest = line[m.end():]
    cut = len(rest)
    for tok in ("{", ";", "<", "="):
        i = rest.find(tok)
        if i >= 0:
            cut = min(cut, i)
    fin = re.search(r"\bfinal\b", rest)
    if fin:
        cut = min(cut, fin.start())
    col = _CPP_HEAD_SINGLE_COLON.search(rest)
    if col:
        cut = min(cut, col.start())
    head = rest[:cut]
    while _CPP_HEAD_PARENS.search(head):
        head = _CPP_HEAD_PARENS.sub(" ", head)
    names = [t for t in _CPP_HEAD_QUALID.findall(head)
             if t.split("::")[-1].strip() not in _CPP_NOT_A_TAG_NAME]
    if not names:
        return fallback
    return re.sub(r"\s*::\s*", "::", names[-1]).strip()


# A CLASS HEADER WHOSE BODY BRACE IS ON A LATER LINE.
#
# A base clause split across lines puts the body brace neither on the header
# line nor on a next line that is EXACTLY `{` (the Allman shape). Unless the
# header is followed to its brace, the class opens an unnamed `init` frame
# and the class AND EVERY MEMBER INSIDE IT read as nothing -- silently, with
# no counter.
#
# `_CPP_HEADER_REACH` is 12: a base clause split over several lines is
# common, and a short bound misses such headers.
_CPP_HEADER_REACH = 12


def _cpp_header_brace_line(scan, i: int) -> int:
    """-> index of the body brace opened by the header starting at line i,
    or -1 when this header has no body within reach.

    Stops at a `;` (a forward declaration or a variable declaration using
    an elaborated type specifier declares no body and must mint nothing),
    and at the reach bound.
    """
    hops = 0
    j = i + 1
    while j < len(scan.lines) and hops < _CPP_HEADER_REACH:
        if not scan.is_code(j) or not scan.lines[j].strip():
            j += 1
            continue
        hops += 1
        text = scan.lines[j].strip()
        if "{" in text:
            return j
        if text.endswith(";"):
            return -1
        j += 1
    return -1


_CPP_QUAL = (r"(?:~\s*)?" + _CPP_ID + r"(?:\s*::\s*(?:~\s*)?" + _CPP_ID +
             r")*")
_CPP_OPERATOR = r"operator\s*(?:[^\w\s(]+|" + _CPP_ID + r")"
_CPP_NAME_RX = re.compile(r"(" + _CPP_OPERATOR + r"|" + _CPP_QUAL + r")\s*\($")
_CPP_ACCESS_RX = re.compile(r"^\s*(public|private|protected)\s*:\s*$")
_CPP_STATIC_RX = re.compile(r"^\s*(?:template\s*<[^>]*>\s*)?static\b")
_CPP_CTRL = frozenset({"if", "while", "switch", "for", "return", "else", "do",
                       "catch", "sizeof", "throw", "case", "using", "typedef",
                       "friend", "static_assert", "decltype", "noexcept"})

# ---------------------------------------------------------------------------
# The `.h` reassignment, as a PER-FILE decision
# ---------------------------------------------------------------------------
# `lang_for_ext` maps an extension to ONE tag, but a `.h` file's language is a
# per-file fact: a C-compatible header and a C++ header share the extension.
# `classify_header_lang` makes that per-file decision.
#
# THE TAG IS THE DIVERGENCE, and only ADDITIONS license `cpp`. Run both
# grammars over the same text and compare:
#   - a LOST or CHANGED row means the C++ reader is not a superset here, so
#     the premise the flip rests on is broken -> keep `c`, count it;
#   - a raise from EITHER grammar is a REFUSAL -> keep `c`, count it. An
#     error is never readable as evidence of a language;
#   - GAINED or REFINED rows license `cpp`.
#
# WHY A LOST OR CHANGED ROW REFUSES RATHER THAN ABORTS. A lost or changed row
# falsifies the premise that the C++ reader is a superset here, but it must not
# abort a scan of an arbitrary repository: the conservative tag loses nothing
# that C reads, so the classifier keeps `c` and DISCLOSES the count.
#
# MISCLASSIFICATION, both directions, stated rather than hoped:
#   C++ header wrongly kept as `c` -- costs the rows the C++ grammar
#     mints on that header and the C reader does not. Silent, and
#     invisible in a green suite, because "no rows" looks like "nothing here".
#   C header wrongly flipped to `cpp` -- costs a DIFFERENT blanking config
#     (C++ adds raw strings) and a different extractor. Bounded by the
#     superset gate: the flip needs the C++ reader to lose nothing, so a
#     wrong flip can only ADD rows a C reader would not mint, never delete
#     one it would. A C API header that the C++ grammar reads identically
#     (nothing added, nothing lost) stays `c`.
CPP_AMBIGUOUS_HEADER_EXTS = frozenset({".h"})
_HDR_FIELDS = ("line", "kind", "name", "signature", "visibility", "doc")
_HDR_REFINED_MAY_DIFFER = ("signature", "name")
CPP_HEADER_COUNTS = Counter()
CPP_HEADER_TOKENS = ("cpp_headers_read_as_cpp", "cpp_headers_kept_as_c",
                     "cpp_header_classify_refused",
                     "cpp_header_not_a_superset",
                     # the third state, disclosed rather than
                     # silently folded into the two verdicts above. A
                     # construct-based verdict is a DIFFERENT KIND of
                     # answer from a divergence-based one, and a reader
                     # who cannot tell them apart cannot tell a read file
                     # from an unread one.
                     "cpp_header_no_symbol_evidence",
                     "cpp_header_cpp_by_constructs",
                     "cpp_header_c_by_constructs")


def _hdr_project(record):
    return tuple(record.get(f) for f in _HDR_FIELDS)


def _hdr_sort_key(t):
    """A TOTAL order over the whole projected tuple. A partial key lets ties
    fall through to EMISSION ORDER, which does not change the verdict --
    multiset cancellation is order-insensitive -- but does change WHICH
    refinement pairs get recorded, and those pairs are the audit evidence."""
    return tuple((v is not None, "" if v is None else
                  v if isinstance(v, str) else str(v)) for v in t)


def _hdr_is_refinement(c_rec, x_rec):
    """C++ record refines C record iff the C++ name's final `::` component
    equals C's whole name, the names differ, and every field outside
    _HDR_REFINED_MAY_DIFFER is equal."""
    ci = dict(zip(_HDR_FIELDS, c_rec))
    xi = dict(zip(_HDR_FIELDS, x_rec))
    if ci["line"] != xi["line"] or ci["kind"] != xi["kind"]:
        return False
    if ci["name"] == xi["name"] or not xi["name"]:
        return False
    if xi["name"].rsplit("::", 1)[-1] != ci["name"]:
        return False
    return all(ci[f] == xi[f] for f in _HDR_FIELDS
               if f not in _HDR_REFINED_MAY_DIFFER)


def _hdr_compare(c_records, cpp_records):
    """-> (gained, lost, refined, changed) counts. The four buckets PARTITION
    the records: exact rows cancel as a MULTISET (two identical overload rows
    on one line stay two), survivors pair by refinement, and what is left is
    bucketed by (line, kind)."""
    c_can = sorted((_hdr_project(r) for r in c_records), key=_hdr_sort_key)
    x_can = sorted((_hdr_project(r) for r in cpp_records), key=_hdr_sort_key)

    remaining_c, pool = [], list(x_can)
    for rec in c_can:
        if rec in pool:
            pool.remove(rec)          # one occurrence: multiset, not set
        else:
            remaining_c.append(rec)

    refined, still_c, still_x = 0, [], list(pool)
    for c_rec in remaining_c:
        match = next((x for x in still_x if _hdr_is_refinement(c_rec, x)),
                     None)
        if match is None:
            still_c.append(c_rec)
        else:
            still_x.remove(match)
            refined += 1

    def bucket_key(r):
        return (r[_HDR_FIELDS.index("line")], r[_HDR_FIELDS.index("kind")])

    c_by, x_by = {}, {}
    for r in still_c:
        c_by.setdefault(bucket_key(r), []).append(r)
    for r in still_x:
        x_by.setdefault(bucket_key(r), []).append(r)
    changed = lost = gained = 0
    for k in set(c_by) | set(x_by):
        cs, xs = c_by.get(k, []), x_by.get(k, [])
        if cs and xs:
            changed += 1
        elif cs:
            lost += len(cs)
        else:
            gained += len(xs)
    return gained, lost, refined, changed


# The third state's evidence, read off the file rather than inferred from silence.
# Every token here is C++-ONLY: none of them is legal C, so a hit is
# positive evidence rather than a guess. Read over the COMMENT-BLANKED
# view -- `// class Foo` in a C header must not make it a C++ file, and
# a doc comment mentioning `std::` even less so.
_CPP_ONLY_MARKERS = (
    re.compile(r"^\s*namespace\b"),
    re.compile(r"^\s*template\s*<"),
    re.compile(r"^\s*(?:class|enum\s+class|enum\s+struct)\b"),
    re.compile(r"^\s*(?:public|private|protected)\s*:"),
    re.compile(r"\boperator\s*(?:[+\-*/=<>!\[\(]|\bnew\b|\bdelete\b)"),
    re.compile(r"\b\w+\s*::\s*\w+"),
    re.compile(r"^\s*(?:virtual|explicit|constexpr|noexcept)\b"),
)


def _cpp_header_by_constructs(raw: str) -> str:
    """"cpp" or "c" for a header NEITHER grammar could read a symbol from.

    THE FAILURE DIRECTION IS THE POINT. Deciding by absence would make an
    unparseable C++ header indistinguishable from a C one; deciding by
    the presence of C++-only constructs cannot: a file with `namespace`
    and `template` in it is not C, whatever the extractor managed to
    read. When there is no such marker either, `c` is still the
    conservative answer -- but it is reached because the file shows
    nothing C++, not because a reader failed.
    """
    try:
        text = blank_comments_only(".h", raw, allow_unknown=True)
    except Exception:
        text = raw
    for line in text.splitlines():
        for rx in _CPP_ONLY_MARKERS:
            if rx.search(line):
                return "cpp"
    return "c"


def classify_header_lang(raw: str) -> str:
    """A `.h` file's raw text -> "c" or "cpp". Counts every outcome.

    THE CONSERVATIVE TAG IS ALWAYS `c`: every header reads as C unless this
    classifies it otherwise, so no path loses a row the C reader reads.

    CLASSIFYING IS A DECISION, NOT A READING, so the counters are restored
    around it. Both grammars run here purely to compare, and one of them
    (`extract_cpp_symbols`) runs the C reader again internally for its
    verbatim base -- so an unguarded classification increments C's
    counted-not-read counters TWICE before the file is even extracted, and
    a THIRD time when it is (unguarded, a real count of 1 would disclose
    as 3).

    THE DECISION'S OWN BOOKKEEPING IS NOT A FINDING: the work a decision does to
    reach its verdict is not a fact about the scan, and letting it escape
    inflates every disclosure a `.h` file contributes to. `CPP_HEADER_
    COUNTS` is deliberately OUTSIDE the restore -- those ARE this
    function's own findings, and they are incremented after it returns
    here.
    """
    _saved_c = dict(C_HELD_COUNTS)
    _saved_cpp = dict(CPP_HELD_COUNTS)
    _saved_refusals = dict(C_DEFINITION_REFUSALS)

    def _restore():
        C_HELD_COUNTS.clear()
        C_HELD_COUNTS.update(_saved_c)
        CPP_HELD_COUNTS.clear()
        CPP_HELD_COUNTS.update(_saved_cpp)
        C_DEFINITION_REFUSALS.clear()
        C_DEFINITION_REFUSALS.update(_saved_refusals)

    try:
        c_rows = extract_c_symbols(raw)
        cpp_rows = extract_cpp_symbols(raw)
        _restore()
    except Exception:
        _restore()
        CPP_HEADER_COUNTS["cpp_header_classify_refused"] += 1
        CPP_HEADER_COUNTS["cpp_headers_kept_as_c"] += 1
        return "c"
    # THE THIRD STATE. Divergence is only evidence when there is
    # something to diverge ABOUT. When BOTH grammars read nothing, the
    # rule "they agreed, so it is C" turns an EXTRACTION FAILURE into a
    # language fact -- and the file's own page then states, as fact, that
    # a C++ header is a C file with nothing in it. That is how every
    # future grammar gap arrives disguised as a property of the code.
    #
    # So zero-from-both is NOT a verdict by agreement. It falls through to
    # the file's OWN CONSTRUCTS: positive evidence in the text, never the
    # absence of rows. The tag space stays two values -- a third lang value
    # would ripple through every consumer that switches
    # on `lang` -- but the branch is counted separately, so a
    # construct-based verdict is never silently indistinguishable from a
    # divergence-based one.
    if not c_rows and not cpp_rows:
        verdict = _cpp_header_by_constructs(raw)
        CPP_HEADER_COUNTS["cpp_header_no_symbol_evidence"] += 1
        if verdict == "cpp":
            CPP_HEADER_COUNTS["cpp_header_cpp_by_constructs"] += 1
            CPP_HEADER_COUNTS["cpp_headers_read_as_cpp"] += 1
        else:
            CPP_HEADER_COUNTS["cpp_header_c_by_constructs"] += 1
            CPP_HEADER_COUNTS["cpp_headers_kept_as_c"] += 1
        return verdict

    gained, lost, refined, changed = _hdr_compare(c_rows, cpp_rows)
    if lost or changed:
        CPP_HEADER_COUNTS["cpp_header_not_a_superset"] += 1
        CPP_HEADER_COUNTS["cpp_headers_kept_as_c"] += 1
        return "c"
    if gained or refined:
        CPP_HEADER_COUNTS["cpp_headers_read_as_cpp"] += 1
        return "cpp"
    CPP_HEADER_COUNTS["cpp_headers_kept_as_c"] += 1
    return "c"


CPP_HELD_TOKENS = ("cpp_declarations_held", "cpp_pure_virtual_held",
                   "cpp_local_class_members_held", "cpp_overloads_collapsed",
                   "cpp_template_parameterization_blind",
                   "cpp_friend_definitions_held",
                   "cpp_ctor_initializer_entries_held",
                   "cpp_macro_definitions_refused",
                   "cpp_namespace_macro_lines_held",
                   "cpp_enum_types_held")

# A CONSTRUCTOR INITIALIZER-LIST ENTRY, which is NOT a definition:
#
#     Panel::Panel(const SortOrder& o)
#         : order_(o),
#           count_(0),
#           cells_(order_, &pool_) {}
#
# Every such line has a name and a paren, and the LAST one carries the body
# brace -- so `_cpp_tail_verdict` would read it as a definition and mint a row
# for `order_`/`cells_`, a MEMBER VARIABLE. Such a row is a false call target,
# so it is refused at the producer, where the defect is, rather than filtered
# at each consumer.
#
# THE TEST IS THE SOURCE SHAPE, NEVER THE NAME. A trailing underscore is a
# naming convention of some code bases and does not travel to others.
#
# AND ONE LINE IS NOT ENOUGH TO SEE THE SHAPE. Only the FIRST entry starts
# with `:` -- every later one is a bare `name(...)` continuation whose comma
# trails the PREVIOUS line, so a single-line regex catches `order_` and
# misses `cells_`. So the entries after the first are recognised by walking
# BACK over contiguous comma-terminated lines to the `:` that opens the list.
_CPP_CTOR_INIT_OPENER_RX = re.compile(r"^\s*:\s*[A-Za-z_]\w*\s*\(")
_CPP_BARE_ID_RX = re.compile(r"[A-Za-z_]\w*")
_CPP_CTOR_INIT_LOOKBACK = 64


def _cpp_in_ctor_init_list(scan, i: int) -> bool:
    """Is line `i` a continuation of a constructor's initializer list?

    TWO conditions, and the second is not optional. A backward walk ALONE
    would swallow real definitions -- `Pool::~Pool() {`, a one-line
    accessor such as `int fd() const { return fd_; }` -- because the walk
    can bridge across blanks and comma-terminated lines into unrelated code.

      1. SHAPE OF THIS LINE: the text before `(` is a BARE identifier.
         An initializer entry is `member_(...)` with nothing ahead of it; a
         real definition carries a return type (`int fd(`), a qualifier
         (`Pool::~Pool(`), or a pointer/reference sigil. This alone keeps
         those definitions out.
      2. CONTEXT: every line walked back over, blanks aside, ENDS WITH A
         COMMA -- the list is still open -- and the walk reaches the
         `: name(` opener. A multi-line PARAMETER list is correctly refused
         here: the walk hits the `void foo(` signature instead.

    Neither condition is sufficient alone: an in-class constructor
    (`Widget(int w) {}`) satisfies (1) and is saved by (2).

    THE COMMA CHECK MUST COME BEFORE THE OPENER CHECK, and this is the
    whole of it. A list is often written on ONE line --
    `: head_(nullptr), used_(0) {}` -- which both starts with
    `:` AND closes the constructor. Testing "has an opener been reached"
    first says yes to that line and swallows whatever follows the blank
    after it: `Pool::~Pool() {`, a real destructor. A closed list is not an
    open one, and only the trailing comma distinguishes them.
    """
    head = scan.lines[i].split("(", 1)[0].strip()
    if not head or not _CPP_BARE_ID_RX.fullmatch(head):
        return False
    j = i - 1
    while j >= 0 and (i - j) <= _CPP_CTOR_INIT_LOOKBACK:
        prev = scan.lines[j].strip()
        if not prev:
            j -= 1
            continue
        if not prev.endswith(","):
            return False                  # list closed, or unrelated code
        if _CPP_CTOR_INIT_OPENER_RX.match(scan.lines[j]):
            return True
        j -= 1
    return False
CPP_HELD_COUNTS = Counter()


def _cpp_elide_template_args(head):
    """`Ring<Key, Order>::Cursor::Cursor(` ->
    `Ring::Cursor::Cursor(`.

    Only a `<...>` span IMMEDIATELY FOLLOWED BY `::` is elided -- that is the
    qualifier case and nothing else, so `operator<`, `operator<<` and any
    comparison in a head are untouched. Without this, a template member's
    qualifier is dropped and the row is attributed to a BARE inner class,
    which can land on an unrelated type of the same name: a confident wrong
    owner on a rendered page."""
    out, i, n = [], 0, len(head)
    while i < n:
        if head[i] == "<":
            depth, j = 0, i
            while j < n:
                if head[j] == "<":
                    depth += 1
                elif head[j] == ">":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            if depth == 0 and j < n and head[j + 1:j + 3] == "::":
                i = j + 1
                continue
        out.append(head[i])
        i += 1
    return "".join(out)


class _CppScope:
    """Frames per line, derived from the SAME walk that computes brace depth.

    `_CScan`'s brace walk deliberately does not count every `{`:
    `c_linkage_transparent` hides an `extern "C" {` brace and
    `c_conditional_depth` steers `#if`/`#else`/`#endif`. A frame stack pushed
    on RAW braces would desynchronise permanently at the first linkage brace
    and attribute every later method to the wrong owner -- silently. So this
    walk calls the same shipped helpers and the same recognition regexes."""

    def __init__(self, scan):
        self.scan = scan
        n = len(scan.lines)
        self.frames_before = [()] * n
        # Which HEADER opened each brace. `prev_code` reaches one
        # line back, which cannot see a header several lines up, so the
        # mapping is built first and consulted when a brace opens. Without
        # it a multi-line header would open an unnamed `init` frame and
        # every member inside it would lose its owner.
        hdr_at_brace = {}
        for i, ln in enumerate(scan.lines):
            if not scan.is_code(i) or "{" in ln:
                continue
            m = _CPP_TAG_NOBRACE_RX.match(ln)
            if m is None:
                continue
            b = _cpp_header_brace_line(scan, i)
            if b != -1 and b not in hdr_at_brace:
                hdr_at_brace[b] = (m.group(1), _cpp_tag_name(ln, m.group(2)))

        stack, depth, cond, floor, prev_code = [], 0, [], [0], ""
        for i, ln in enumerate(scan.lines):
            self.frames_before[i] = tuple(stack)
            if scan.is_tail[i]:
                continue
            if scan.is_directive[i]:
                depth = c_conditional_depth(ln, depth, cond)
                if _C_COND_OPEN_RX.match(ln):
                    floor.append(len(stack))
                elif _C_COND_ARM_RX.match(ln):
                    if len(floor) > 1:
                        del stack[floor[-1]:]      # arms are alternatives
                elif _C_COND_CLOSE_RX.match(ln):
                    if len(floor) > 1:
                        floor.pop()
                continue
            opens, closes = ln.count("{"), ln.count("}")
            transparent = bool(opens) and c_linkage_transparent(ln, prev_code)
            if opens:
                # A header that reached this brace from an earlier line
                # names the frame; otherwise classify the brace line
                # itself, which still covers K&R and Allman unchanged.
                kind, name = hdr_at_brace.get(i) \
                    or self._classify(ln, prev_code)
                if transparent:
                    kind, name = "linkage", None
                for k in range(opens):
                    stack.append((kind, name) if k == 0 else ("init", None))
            for _ in range(closes):
                if len(stack) <= floor[-1] and floor[-1] > 0:
                    continue           # never pop below this arm's own floor
                if stack:
                    stack.pop()
            depth = max(0, depth + (opens - (1 if transparent else 0))
                        - closes)
            if ln.strip():
                prev_code = ln

    @staticmethod
    def _classify(line, prev_code=""):
        m = _CPP_NS_RX.match(line)
        if m:
            return "namespace", (m.group(1) or "").replace(" ", "") or None
        m = _CPP_TAG_RX.match(line)
        if m:
            # The FRAME's name, not just the row's. This is the site
            # where a wrong name costs the most -- the frame owns every
            # member, so a macro captured here would own every method.
            return m.group(1), _cpp_tag_name(line, m.group(2))
        if line.strip() == "{" and prev_code:
            # ALLMAN: the brace's own line says nothing, so read the
            # declaration above it. Without this an Allman-style class body is
            # inert and its every member vanishes with NO counter.
            head = prev_code.rstrip() + " {"
            m = _CPP_NS_RX.match(head)
            if m:
                return "namespace", (m.group(1) or "").replace(" ", "") or None
            m = _CPP_TAG_RX.match(head)
            if m:
                # Allman braces: the name is read off the line ABOVE, so
                # the same rule must apply to it, so Allman-style and K&R
                # classes follow one rule.
                return m.group(1), _cpp_tag_name(head, m.group(2))
            if "(" in head and ")" in head:
                return "function", None
        if "(" in line and ")" in line:
            return "function", None
        return "init", None

    def owner_at(self, i):
        return "::".join(nm for kind, nm in self.frames_before[i]
                         if nm and _CPP_FRAME_KINDS.get(kind, (0, 0, 0))[2])

    def bears(self, i):
        """A definition on this line mints a row. EVERY enclosing frame must
        admit interiors -- a class nested in a function body is inert however
        class-like it is."""
        frames = self.frames_before[i]
        if any(k == "function" for k, _ in frames):
            return False
        return all(_CPP_FRAME_KINDS.get(k, (0, 0, 0))[1] for k, _ in frames)

    def in_local_class(self, i):
        frames = self.frames_before[i]
        return (any(k == "function" for k, _ in frames)
                and any(k in ("class", "struct", "union") for k, _ in frames))


def _cpp_tail_verdict(scan, i, tail):
    """-> (is_definition, note). `= default`/`= delete` ARE definitions;
    `= 0` is a PURE SPECIFIER ON A DECLARATION and mints nothing."""
    if re.search(r"=\s*0\s*;", tail):
        return False, "pure_virtual"
    if re.search(r"=\s*(default|delete)\s*;", tail):
        return True, None
    if "{" in tail:
        return True, None
    if tail.rstrip().endswith(";"):
        return False, "declaration"
    nxt = scan.next_code_line(i)
    if nxt != -1 and scan.lines[nxt].lstrip().startswith("{"):
        return True, None
    return False, "declaration"


# A MACRO INVOCATION AT DEFINITION POSITION IS NOT A DEFINITION.
#
# `TEST_F(CacheFixture, EvictAll) { ... }` has a name, a parenthesised
# list and a body, so the function grammar would read it as a definition
# called `TEST_F`. What it actually is: a preprocessor macro whose expansion
# declares a class and a method, NEITHER of whose names appears on the line.
#
# THREE CONJUNCTS, and the last two are not caution -- they are the only
# thing between this refusal and real code:
#   1. the leaf is ALL-CAPS, with NO underscore requirement, because `TEST`
#      and `MATCHER` carry none;
#   2. the leaf is the FIRST token of its statement -- a real function
#      definition carries a return type before its name. This is what
#      spares `static Result OK() { return Result(); }`, a genuine method
#      with an all-caps name;
#   3. the leaf is not the enclosing type's own name. A constructor or
#      destructor is the one construct that legitimately has no return
#      type, so conjunct 2 alone does not save it. This is what spares
#      `KV() = default;` inside a class named `KV`.
#
# WHAT THIS DOES NOT DO: it removes a FALSE row, it does not recover a true
# one. `void RemoveEntryInternal(const std::string& name)` /
# `    EXCLUSIVE_LOCKS_REQUIRED(lock_) {` is unread with or without the
# rule -- its own head ends in `)`, so the tail verdict calls it a
# declaration and holds it. Only the annotation stops posing as the method.
_CPP_MACRO_LEAF_RX = re.compile(r"^[A-Z][A-Z0-9_]*$")


def _cpp_macro_at_definition_position(name, owner, line) -> bool:
    """-> True when this definition-shaped line is a macro invocation.

    The three conjuncts are in the block above, each with its reason and
    its example."""
    leaf = name.split("::")[-1]
    if not _CPP_MACRO_LEAF_RX.match(leaf):
        return False
    first = re.match(_CPP_ID, line.strip())
    if not (first and first.group(0) == leaf):
        return False
    owner_leaf = owner.split("::")[-1] if owner else ""
    return not (owner_leaf and leaf.lstrip("~") == owner_leaf)


def _cpp_row(i, kind, name, line, visibility):
    return {"line": i + 1, "kind": kind, "name": name,
            "signature": re.sub(r"\s+", " ", line.split("{", 1)[0].strip()),
            "visibility": visibility, "doc": ""}


def extract_cpp_symbols(raw_text: str) -> list:
    """Tier 8: C++ definitions, read off a brace-keyed scope stack.

    Emits the same six-field row every other tier does. The qualifier lives in
    the NAME (`ns::Widget::method`), so no new field is introduced.

    Everything this grammar cannot read is REFUSED AND COUNTED into
    CPP_HELD_COUNTS -- a count is the difference between a tier boundary and a
    silent hole."""
    scan = _CScan(raw_text)
    walk = _CppScope(scan)
    base = extract_c_symbols(raw_text)
    added, access, seen = [], {}, {}

    for i, line in enumerate(scan.lines):
        if not scan.is_code(i) or not line.strip():
            continue
        if scan.paren_before[i] > 0:
            continue
        frames = walk.frames_before[i]
        key = frames[-1] if frames else None

        m = _CPP_ACCESS_RX.match(line)
        if m:
            access[key] = m.group(1)
            continue

        first = re.match(_CPP_ID, line.strip())
        if first and first.group(0) in _CPP_CTRL:
            # A friend DEFINITION has a body; a friend DECLARATION
            # (`friend class Foo;`) has none. The discriminator is therefore
            # HAVING a brace, not the brace sitting at end-of-line: an
            # `endswith("{")` test would miss every one-line definition
            # (`friend int peek(const W& w) { return 1; }`), so the counter
            # would under-report a blindness the disclosure sentence promises.
            # The sentence harness requires each counter a sentence NAMES
            # to actually fire on a fixture.
            if first.group(0) == "friend" and "{" in line:
                CPP_HELD_COUNTS["cpp_friend_definitions_held"] += 1
            continue

        tag = _CPP_TAG_RX.match(line)
        if tag is None:
            nb = _CPP_TAG_NOBRACE_RX.match(line)
            if nb:
                # The body brace may be several lines down, past a
                # base clause split over continuation lines, not only on a
                # next code line that is EXACTLY `{` (the Allman shape).
                # `_cpp_header_brace_line` stops at a `;`, so a
                # forward declaration still mints nothing.
                if _cpp_header_brace_line(scan, i) != -1:
                    tag = nb
        if tag and walk.bears(i):
            if _CPP_FRAME_KINDS.get(tag.group(1), (0, 0, 0))[0]:
                owner = walk.owner_at(i)
                # The ROW's own name. The frame walk applies the same
                # rule independently -- both must, or a class row and the
                # owner its members carry would disagree about its name.
                declared = _cpp_tag_name(line, tag.group(2))
                nm = "%s::%s" % (owner, declared) if owner else declared
                added.append(_cpp_row(i, tag.group(1), nm, line, "external"))
            continue

        # A namespace-opening (or closing) macro: seen, held, counted. It
        # matches no other shape in this loop -- it is a bare identifier
        # with no parenthesis -- so it would otherwise fall out of the
        # `paren < 0` check below as silently as any blank line.
        if _CPP_NS_MACRO_RX.match(line):
            CPP_HELD_COUNTS["cpp_namespace_macro_lines_held"] += 1
            continue

        # A named enumeration DEFINITION: seen, held, counted. Like the
        # namespace macro above, this shape reaches no other branch of
        # this loop -- the tag alternation does not include `enum` -- so
        # it would otherwise fall out of the `paren < 0` check as
        # silently as a blank line.
        if _CPP_ENUM_RX.match(line):
            CPP_HELD_COUNTS["cpp_enum_types_held"] += 1
            continue

        paren = line.find("(")
        if paren < 0:
            continue
        if _CPP_CTOR_INIT_OPENER_RX.match(line) \
                or _cpp_in_ctor_init_list(scan, i):
            CPP_HELD_COUNTS["cpp_ctor_initializer_entries_held"] += 1
            continue
        head = _cpp_elide_template_args(line[:paren + 1].rstrip())
        nm = _CPP_NAME_RX.search(head)
        if not nm:
            continue
        name = re.sub(r"\s+", "", nm.group(1))
        if name in _CPP_CTRL:
            continue

        is_def, note = _cpp_tail_verdict(scan, i, line[paren:])
        if note == "pure_virtual":
            CPP_HELD_COUNTS["cpp_pure_virtual_held"] += 1
            continue
        if not is_def:
            CPP_HELD_COUNTS["cpp_declarations_held"] += 1
            continue
        if not walk.bears(i):
            if walk.in_local_class(i):
                CPP_HELD_COUNTS["cpp_local_class_members_held"] += 1
            continue

        owner = walk.owner_at(i)
        # PLACED HERE ON PURPOSE, and the placement is the behaviour.
        # BEFORE the `seen` bookkeeping below, so a refused row does not
        # inflate `cpp_overloads_collapsed` -- a test suite of `TEST_F` rows
        # is ONE repeated name, and a counter fed by rows that are refused
        # would count a decision's own work as a fact about the scan (see
        # classify_header_lang). Also before the template-head check, because
        # a line that is not a definition should feed no definition-counter
        # at all.
        # AFTER the tail verdict and `bears`, so the only lines reaching
        # here are the ones that would genuinely have minted a row: a macro
        # line ending in `;` stays a held declaration.
        if _cpp_macro_at_definition_position(name, owner, line):
            CPP_HELD_COUNTS["cpp_macro_definitions_refused"] += 1
            continue
        if "::" in name:
            full = name if not owner or name.startswith(owner + "::") \
                else "%s::%s" % (owner, name)
        else:
            full = "%s::%s" % (owner, name) if owner else name
        if i and line and _TEMPLATE_HEAD_RX.match(scan.lines[i - 1] or ""):
            CPP_HELD_COUNTS["cpp_template_parameterization_blind"] += 1
        vis = (access.get(key) or "") if (key and key[0] in
                                          ("class", "struct", "union")) \
            else ("file" if _CPP_STATIC_RX.match(line) else "external")
        seen[full] = seen.get(full, 0) + 1
        if seen[full] > 1:
            CPP_HELD_COUNTS["cpp_overloads_collapsed"] += 1
        added.append(_cpp_row(i, "function", full, line, vis))

    return _cpp_merge(base, added)


def _cpp_merge(base_rows, added):
    """The C base, REFINED where this tier qualified the same line, plus the
    rows C could not reach. A base row is replaced ONLY by a qualifier
    extension of its own name at its own line; anything else leaves the C
    record untouched, which is what makes losing or altering one unreachable.

    Pairing is BY LINE, which is unambiguous only while each grammar emits at
    most one row per line. That holds for `extract_c_symbols` today but
    NOTHING ENFORCES IT, so more than one row on either side refuses to pair
    rather than guessing."""
    by_line, base_by_line = {}, {}
    for r in added:
        by_line.setdefault(r["line"], []).append(r)
    for b in base_rows:
        base_by_line.setdefault(b["line"], []).append(b)
    merged, consumed = [], set()
    for line, bases in base_by_line.items():
        mine = by_line.get(line, [])
        consumed.add(line)
        if len(bases) > 1 or len(mine) > 1:
            merged.extend(bases)
            continue
        b = bases[0]
        ref = next((m for m in mine
                    if m["kind"] == b["kind"] and m["name"] != b["name"]
                    and m["name"].rsplit("::", 1)[-1] == b["name"]), None)
        merged.append(dict(b, name=ref["name"]) if ref else b)
    merged.extend(r for r in added if r["line"] not in consumed)
    merged.sort(key=lambda r: (r["line"], r["name"]))
    return merged


_TEMPLATE_HEAD_RX = re.compile(r"^\s*template\s*<")


# =========================================================================
# Tier: SWIFT.
# =========================================================================
# The same lifecycle as CPP_HELD_COUNTS: the Counter, the scan-start clear,
# and the coverage merge -- a counter only ever incremented cannot fail
# visibly.
SWIFT_HELD_COUNTS = Counter()

# ====================================================================
# --- the Swift grammar ---
# ====================================================================

_SWIFT_HASHES = re.compile(r"#*")

def _swift_delim_at(text, i):
    """DECISION POINT 1 — RECOGNISING AN OPENER.

    Returns (kind, hashes, end) for a string opener starting at i, or None.
    kind is "block" for a triple-quoted body and "line" for an ordinary one.
    `hashes` is N, the count that every other decision point below is keyed
    to. The hash run is read from the text; it is not a marker in a table,
    which is the whole reason this is a capability rather than a config entry.
    """
    m = _SWIFT_HASHES.match(text, i)
    n = m.end() - i
    j = m.end()
    if text.startswith('"""', j):
        return "block", n, j + 3
    if text.startswith('"', j) and n >= 0:
        # A bare `#` run with no quote after it is not an opener (it is a
        # `#if`, a `#selector`, or an interpolation escape); only a run
        # IMMEDIATELY followed by a quote opens a string.
        return "line", n, j + 1
    return None

def _swift_closer_at(text, i, kind, n):
    """DECISION POINT 2 — THE MATCHING CLOSER.

    A raw string opened with N hashes closes on a quote followed by EXACTLY N
    hashes. Fewer does not close it — that is the entire point of the form,
    and it is why `"` inside a `#"…"#` literal is ordinary text. More is a
    close followed by stray hashes, which the caller resumes on.
    """
    q = '"""' if kind == "block" else '"'
    if not text.startswith(q, i):
        return None
    j = i + len(q)
    run = _SWIFT_HASHES.match(text, j)
    return j + n if (run.end() - j) >= n else None

def _swift_interp_at(text, i, n):
    """DECISION POINT 4 — INTERPOLATION IS DELIMITER-KEYED.

    Interpolation inside a string opened with N hashes is written `\\` + N
    hashes + `(`. At N=0 that is the ordinary `\\(`; at N=1 it is `\\#(`. A
    `\\(` inside a `#"…"#` literal is NOT interpolation — it is two ordinary
    characters — and treating it as one desynchronises the scan.
    """
    if text[i] != "\\":
        return None
    j = i + 1
    run = _SWIFT_HASHES.match(text, j)
    if (run.end() - j) != n:
        return None
    return run.end() + 1 if text.startswith("(", run.end()) else None

def _swift_escape_at(text, i, n):
    """DECISION POINT 3 — ESCAPES ARE DELIMITER-KEYED TOO.

    In a string opened with N hashes, a backslash escapes only when followed
    by N hashes. In `#"a \\" b"#` the `\\"` is two ordinary characters and the
    literal continues; in `"a \\" b"` it is an escaped quote. Getting this
    wrong closes a raw string early, which is the same desync as (4) from the
    other side.
    """
    if text[i] != "\\":
        return None
    j = i + 1
    run = _SWIFT_HASHES.match(text, j)
    if (run.end() - j) != n:
        return None
    return run.end() + 1 if run.end() < len(text) else None

def _swift_string_spans(text):
    """Every string literal span in `text`, as (start, end, kind, hashes).

    Spans are returned NON-OVERLAPPING and in order. A span opened inside an
    interpolation is returned too — nesting is real: `"\\(d["k"])"` is an
    outer string containing an interpolation containing an inner string, and a
    scanner that stops at the first inner quote closes the outer literal three
    characters early.

    An UNTERMINATED span runs to end of text and is still returned, fail
    closed — the same posture blank()'s own unterminated handling takes.
    """
    spans = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "/" and text.startswith("//", i):
            nl = text.find("\n", i)
            i = n if nl == -1 else nl
            continue
        if ch == "/" and text.startswith("/*", i):
            i = _skip_nested_block_comment(text, i, "/*", "*/")
            continue
        if ch == '"' or ch == "#":
            d = _swift_delim_at(text, i)
            if d is not None:
                kind, hashes, body = d
                end, inner = _swift_consume_string(text, body, kind, hashes)
                spans.append((i, end, kind, hashes))
                spans.extend(inner)
                i = end
                continue
        i += 1
    return spans

def _skip_nested_block_comment(text, i, opener, closer):
    """Return the index just past a NESTING block comment's outer closer.
    Logic: the walk itself is `_walk_nested_block_comment`; this is its answer
    for a caller that needs only where the comment ends.

    @param text: the source text (str)
    @param i: the index of the comment's opener (int)
    @param opener: the opening marker (str)
    @param closer: the closing marker (str)
    @return: the index just past the outer closer, or len(text) when the
             comment never closes (int)
    """
    return _walk_nested_block_comment(text, i, opener, closer)[0]


def _walk_nested_block_comment(text, i, opener, closer):
    """Walk a NESTING block comment from `i`; return the index just past its
    OUTER closer and whether that closer was found — the shared mechanism,
    with its markers as parameters.

    The second value exists because the end of the text is two different
    facts: a comment whose closer is the text's last characters ends there
    CLOSED, and a comment whose depth never returns to zero ends there
    UNCLOSED. Only the walk knows which.

    Nesting languages need this because a marker-to-next-marker scan closes at
    the FIRST closer, which leaves `/* /* */ */`'s tail as live code and mints
    declarations out of a comment's interior.

    LANGUAGE-AGNOSTIC BY CONSTRUCTION: nothing here names a language. Swift passes
    `("/*", "*/")`; any other nesting language passes its own pair.

    UNTERMINATED → EOF, DELIBERATELY. When depth never returns to zero the
    end returned is `len(text)`, so an unterminated nest fails CLOSED and
    mints nothing from the tail of what cannot compile; any bounded
    alternative fails OPEN, leaving that tail live. A limit nobody asserts is
    a limit nobody can rely on, so it is stated here and pinned by a test.

    KNOWN BOUND: the `i < n - 1` guard assumes markers of at least TWO
    characters, so a ONE-character marker at the final character is not
    examined. A one-character marker needs this guard widened, with its own
    test.

    @param text: the source text (str)
    @param i: the index of the comment's opener (int)
    @param opener: the opening marker (str)
    @param closer: the closing marker (str)
    @return: (the index just past the outer closer, True), or
             (len(text), False) when the depth never returns to zero (tuple)
    """
    depth = 0
    n = len(text)
    while i < n - 1:
        if text.startswith(opener, i):
            depth += 1
            i += len(opener)
            continue
        if text.startswith(closer, i):
            depth -= 1
            i += len(closer)
            if depth == 0:
                return i, True
            continue
        i += 1
    return n, False

def _swift_consume_string(text, i, kind, hashes):
    """Consume a string body from `i` to its closing delimiter. Returns
    (end_index_after_closer, nested_spans)."""
    nested = []
    n = len(text)
    while i < n:
        close = _swift_closer_at(text, i, kind, hashes)
        if close is not None:
            return close, nested
        interp = _swift_interp_at(text, i, hashes)
        if interp is not None:
            i, more = _swift_consume_interpolation(text, interp)
            nested.extend(more)
            continue
        esc = _swift_escape_at(text, i, hashes)
        if esc is not None:
            i = esc
            continue
        if kind == "line" and text[i] == "\n":
            # An ordinary Swift string cannot span a raw newline. Fail closed
            # at the line boundary rather than hunting to EOF, the same
            # boundary rule blank() already applies.
            return i, nested
        i += 1
    return n, nested

def _swift_consume_interpolation(text, i):
    """Inside `\\(…)`: ordinary CODE, which may contain further string
    literals. Track paren depth; a string met here is consumed by the same
    rules and recorded, so the outer scan cannot be closed by an inner quote.
    """
    nested = []
    depth = 1
    n = len(text)
    while i < n and depth:
        d = _swift_delim_at(text, i) if text[i] in '"#' else None
        if d is not None:
            kind, hashes, body = d
            end, inner = _swift_consume_string(text, body, kind, hashes)
            nested.append((i, end, kind, hashes))
            nested.extend(inner)
            i = end
            continue
        if text[i] == "(":
            depth += 1
        elif text[i] == ")":
            depth -= 1
        i += 1
    return i, nested

def _swift_delimiter_widths(kind, hashes):
    """(opening delimiter length, closing delimiter length) for a span."""
    quote = 3 if kind == "block" else 1
    return hashes + quote, quote + hashes

def _swift_blank_strings(text):
    """The blanked view the scope walk reads: every string span's INTERIOR
    replaced by spaces, length and newlines preserved (the engine's own
    _blank_span contract). THE DELIMITERS SURVIVE, so a span is still visible
    as a span.

    The delimiters stay because a blanked delimiter would leave the next
    scanner unable to tell a string ever stood there: an unrecognised quote is
    not a preserved one."""
    out = list(text)
    for start, end, kind, hashes in _swift_string_spans(text):
        open_w, close_w = _swift_delimiter_widths(kind, hashes)
        body_start = min(start + open_w, len(out))
        body_end = max(body_start, min(end - close_w, len(out)))
        for k in range(body_start, body_end):
            if out[k] != "\n":
                out[k] = " "
    return "".join(out)

# A declaration head names its kind and then its name. The name alternation
# carries OPERATOR spellings (`static func == (…)`) because Swift operator
# DEFINITIONS are ordinary funcs whose name is punctuation; an identifier-only
# group would leave `name=None` and silently drop operator definitions.
_SWIFT_HEAD_DECL = re.compile(
    r"(?<![.`])\b(?P<kw>func|class|struct|enum|protocol|actor|extension|init|"
    r"deinit|subscript|var|let)\b(?!\s*:)\s*"
    r"(?P<name>`[A-Za-z_]\w*`|[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*|"
    r"[-+*/%<>=!&|^~?]+)?")

# An initializer, a deinitializer and a subscript spell no identifier after
# their keyword (`init(…)`, `deinit {`, `subscript(…)`), so the keyword IS the
# name: the spelling a call site writes (`.init(`), as other grammars name a
# special member by its own spelling (`__init__`, `constructor`). Whatever the
# name group captures after these keywords is not a name -- `?`/`!` mark a
# failable initializer and `<` opens a generic clause; both stay in the
# signature.
_SWIFT_KEYWORD_NAMED = frozenset({"init", "deinit", "subscript"})

# TWO GUARDS, BOTH LOAD-BEARING: a colon lookahead and a lookbehind that
# refuses a backtick or a dot. They refuse different forms, so both are needed.
#
# `(?!\s*:)` — a keyword immediately followed by a colon is an ARGUMENT LABEL.
# `URL(protocol: url.scheme)` would otherwise mint an anonymous `protocol`
# frame, which can bear symbols or swallow real functions into a phantom scope.
#
# `(?<![.\x60])` — a keyword is not a declaration when it is BACKTICK-ESCAPED
# (``func `protocol`(…)``, a real Swift escape) or when it is
# a MEMBER NAME after a dot (`.protocol(x)`). The name group accepts a
# backticked identifier for the same reason, and `_swift_strip_backticks` removes the
# escape from the minted name.
#
# An accessor head is the keyword ALONE (optionally with its parameter, as in
# `set(newValue)`). Anchoring on a trailing keyword instead would classify
# `client.get { … }` — an ordinary trailing closure on a method called `get` —
# as an accessor frame.
_SWIFT_HEAD_ACCESSOR = re.compile(
    r"^(?P<kw>get|set|didSet|willSet)\s*(\([^)]*\))?$")

_SWIFT_STMT_KEYWORDS = ("if", "else", "for", "while", "guard", "switch", "do",
                  "catch", "repeat", "defer")

_SWIFT_COMPOUND_ASSIGN = "=!<>+-*/%&|^~"

def _swift_strip_backticks(name):
    """`` `protocol` `` is the identifier `protocol`. The escape is syntax, not
    part of the name, and a minted row carrying the backticks would not match
    the call site that writes them differently."""
    if name and len(name) > 1 and name[0] == "`" and name[-1] == "`":
        return name[1:-1]
    return name

def _swift_head_text(text, brace_index):
    """Everything back to the nearest `{`, `}` or `;`.

    NEWLINE IS NOT A BOUNDARY. A Swift signature wraps freely:

        public func request(
            _ url: Locator,
            method: Verb
        ) -> Request {

    Stopping at a newline would hand this brace the head `) -> Request `, which
    carries no declaration keyword, so the whole function body would be an
    inert region and every nested declaration inside it would be suppressed
    with it.
    """
    j = brace_index - 1
    while j >= 0 and text[j] not in "{};":
        j -= 1
    return text[j + 1:brace_index]

def _swift_statement_head(head):
    """True when this brace belongs to a statement rather than a declaration.

    The test reads the FIRST TOKEN OF THE HEAD'S LAST NON-EMPTY LINE, not of
    the whole head: since newlines do not bound the head (see _swift_head_text),
    the head routinely begins inside an earlier statement, and a wrapped
    signature's closing line never begins with a statement keyword.

    It is load-bearing for exactly the shapes whose head DOES carry a
    declaration keyword — `catch let error {`, `for case let x in xs {` —
    where nothing else would refuse them.
    """
    lines = [ln for ln in head.splitlines() if ln.strip()]
    if not lines:
        return False
    return lines[-1].split()[0] in _SWIFT_STMT_KEYWORDS

def _swift_assigns_at_depth_zero(segment):
    """True when `segment` carries a LONE `=` outside every bracket.

    Two shapes a plain substring test would misread:
      * a DEFAULT PARAMETER VALUE — `func f(x: Int = 3) {` — puts an `=`
        inside the parameter list, and an unbounded substring test reads the
        declaration as an assigned closure.
      * a `where` CLAUSE — `extension S where Self == P {` — puts `==` in the
        head, and the same test fires on its first character. An inert
        extension frame suppresses every member declared in it.

    Depth counts parentheses and square brackets. ANGLE BRACKETS ARE
    DELIBERATELY NOT COUNTED: `<` and `>` are ordinary operators in Swift and
    `->` appears in almost every signature, so tracking them would unbalance
    the depth far more often than it would help — the `==` exclusion already
    covers the generic-constraint case that motivated them.
    """
    depth = 0
    i = 0
    n = len(segment)
    while i < n:
        c = segment[i]
        if c in "([":
            depth += 1
        elif c in ")]":
            depth = max(0, depth - 1)
        elif c == "=" and depth == 0:
            before = segment[i - 1] if i else ""
            after = segment[i + 1] if i + 1 < n else ""
            if before not in _SWIFT_COMPOUND_ASSIGN and after != "=":
                return True
        i += 1
    return False

def _swift_classify_brace(text, brace_index):
    """(frame_kind, name) for the brace at `brace_index`.

    frame_kind is one of: a declaration keyword, "accessor", or "inert".

    THE PUSH RULE IS DECLARATION-KEYED, the same rule
    extract_ruby_symbols applies: it pushes a scope on a `class`/`module` KEYWORD
    and refuses `do…end` — the structural twin of a trailing closure.
    Trailing-closure braces far outnumber extension heads: a
    rule that pushed on the brace rather than on the keyword would be wrong
    about the dominant shape in the file.
    """
    head = _swift_head_text(text, brace_index)
    if _SWIFT_HEAD_ACCESSOR.match(head.strip()):
        return "accessor", None
    if _swift_statement_head(head):
        return "inert", None
    last = None
    for m in _SWIFT_HEAD_DECL.finditer(head):
        last = m
    if last is None:
        return "inert", None
    # A closure assigned to a property (`let x = { … }`, `lazy var y = { … }()`)
    # has a declaration keyword in its head but its brace opens a CLOSURE, not
    # a body. The tell is a LONE `=` at bracket depth zero after the name —
    # never a default argument's `=` inside the parameter list, and never a
    # `where` clause's `==`.
    if _swift_assigns_at_depth_zero(head[last.end():]):
        return "inert", None
    keyword = last.group("kw")
    if keyword in _SWIFT_KEYWORD_NAMED:
        return keyword, keyword
    name = _swift_strip_backticks(last.group("name"))
    # a declaration keyword with nothing nameable after it (`func {`) is
    # malformed source, not a declaration a reader could refer to
    if name is None:
        return "inert", None
    # A module-qualified head (`extension Swift.String`) names the MODULE in
    # its first component and the extended TYPE in its last. Taking the first
    # would put the module into the one field row identity keys on.
    if "." in name:
        name = name.rsplit(".", 1)[-1]
    return keyword, name

def _swift_scope_frames(text):
    """[(open_index, close_index, kind, name, depth)] for every brace frame.

    A `}` with no open frame is a counted refusal, never a pop below zero —
    the frame equivalent of the shipped depth walk's own max(0, …) clamp.
    """
    view = _swift_blank_strings(text)
    frames = []
    stack = []
    refusals = 0
    i = 0
    n = len(view)
    while i < n:
        if view.startswith("//", i):
            nl = view.find("\n", i)
            i = n if nl == -1 else nl
            continue
        if view.startswith("/*", i):
            i = _skip_nested_block_comment(view, i, "/*", "*/")
            continue
        c = view[i]
        if c == "{":
            kind, name = _swift_classify_brace(view, i)
            stack.append((i, kind, name))
        elif c == "}":
            if not stack:
                refusals += 1
            else:
                start, kind, name = stack.pop()
                frames.append((start, i, kind, name, len(stack)))
        i += 1
    for start, kind, name in stack:
        frames.append((start, None, kind, name, None))
    frames.sort(key=lambda f: f[0])
    return frames, refusals

SWIFT_REQUIREMENT = "requirement"

# A requirement line inside a protocol body. BOTH FORMS travel through this one
# recognizer, which is the point: a PROPERTY requirement
# (`var queue: DispatchQueue { get }`) HAS a brace, while `func` and
# `associatedtype` requirements have none. The recognizer therefore
# lists every requirement, braced or not; a braced one is also a frame, which
# _swift_bearing_frames re-kinds to the same kind, and _swift_symbol_rows
# mints it once by its offset.
_SWIFT_REQUIREMENT = re.compile(
    r"(?:^|[{;])[ \t]*(?:(?:static|mutating|nonmutating|prefix|postfix|infix|"
    r"@\w+)[ \t]+)*"
    r"(?P<kw>func|var|subscript|init|associatedtype)\b[ \t]*"
    r"(?P<name>[A-Za-z_]\w*|[-+*/%<>=!&|^~?]+)?", re.M)

def _swift_blank_comments(text):
    """Blank comment spans, delimiters included, length-preserving.

    THE RECOGNIZER'S VIEW BLANKS COMMENTS AS WELL AS STRINGS: a requirement
    inside a `/* … */` block would otherwise mint a phantom row. The blanking
    happens inside the recognizer, so its result does not depend on which
    caller reaches it.
    """
    out = list(text)
    n = len(text)
    i = 0
    while i < n:
        if text.startswith("//", i):
            end = text.find("\n", i)
            end = n if end == -1 else end
        elif text.startswith("/*", i):
            end = _skip_nested_block_comment(text, i, "/*", "*/")
        else:
            i += 1
            continue
        for k in range(i, min(end, n)):
            if out[k] != "\n":
                out[k] = " "
        i = end
    return "".join(out)

def _swift_protocol_requirements(text):
    """[(offset, line, form, name)] for every requirement declared in a
    BEARING, NAMED protocol body — the bodyless `func`/`associatedtype` forms
    and the brace-bearing `var`/`subscript` forms alike.

    `offset` is the byte position of the declaration KEYWORD, and it is the
    identity (see `symbol_rows`).

    * IT WALKS `bearing_frames`, not raw frames. A protocol nested inside a
      closure has its own row withheld by `bearing_frames` (the
      recursive-decomposition rule), so its requirements are withheld too: no
      requirement row has a declaring scope absent from the same output. One
      rule decides membership for both producers.
    * ITS VIEW BLANKS STRINGS AND COMMENTS (see `_swift_blank_comments`).

    THE COUNTER IS DERIVED FROM THIS RECOGNIZER, not from a residue.
    """
    view = _swift_blank_comments(_swift_blank_strings(text))
    frames, _refusals = _swift_scope_frames(text)
    out = []
    for start, end, kind, name, _depth in _swift_bearing_frames(frames):
        if kind != "protocol" or end is None or not name:
            continue
        body = view[start:end]
        for m in _SWIFT_REQUIREMENT.finditer(body):
            form = m.group("kw")
            # the frame classifier's naming rule: the keyword names these forms
            name = form if form in _SWIFT_KEYWORD_NAMED else m.group("name")
            if name is None:
                continue
            offset = start + m.start("kw")
            line = view.count("\n", 0, offset) + 1
            out.append((offset, line, form, name))
    out.sort()
    return out

def _swift_symbol_rows(text):
    """THE MINTING PATH — every row this grammar produces, from TWO producers.

    BOTH requirement forms are minted. `_swift_bearing_frames` re-kinds FRAMES,
    and a frame exists only where a BRACE exists: a `func` or `associatedtype`
    requirement opens none, so the frame walk produces nothing for it. The
    recognizer `_swift_protocol_requirements` returns those tuples, and this
    function consumes them as rows, so the bodyless forms are minted too.

    THE MECHANISM, STATED BECAUSE THE FRAME WALK STRUCTURALLY CANNOT DO IT:
    bodyless declarations are minted by the RECOGNIZER, not by the walk. Rows
    from the two producers are merged on declaration offset, so a brace-bearing
    requirement — seen by both — mints once.
    """
    frames, _refusals = _swift_scope_frames(text)
    view = _swift_blank_strings(text)
    rows = []
    seen = set()
    for start, _end, kind, name, _depth in _swift_bearing_frames(frames):
        offset = _swift_declaration_offset(view, start)
        line = view.count("\n", 0, offset) + 1
        rows.append({"name": name, "kind": kind, "line": line,
                     "offset": offset, "producer": "frame"})
        seen.add(offset)
    for offset, line, form, name in _swift_protocol_requirements(text):
        if offset in seen:
            continue
        rows.append({"name": name, "kind": SWIFT_REQUIREMENT, "line": line,
                     "offset": offset, "producer": "recognizer", "form": form})
        seen.add(offset)
    rows.sort(key=lambda r: r["offset"])
    return rows

def _swift_declaration_offset(view, brace_index):
    """The byte offset of the declaration KEYWORD that opened this frame.

    THE IDENTITY IS THE OFFSET, NEVER `(line, name)`: two same-name-same-line
    declarations share one `(line, name)` tuple, which would collapse them into
    one row. On legal Swift, `protocol P { func a(); var a: Int { get } }` would
    mint ONE row for two declarations.

    Two declarations cannot begin at the same byte, so the offset is unique BY
    CONSTRUCTION -- the property the engine's disambiguated ids have, applied at
    the producer rather than at the consumer.

    Both producers must compute the SAME offset for the same declaration, so
    the frame producer takes its head's last declaration-keyword position
    rather than the brace's: the recognizer sees `var`, the brace is elsewhere
    on the line, and an identity that differs by producer is not an identity.
    """
    head = _swift_head_text(view, brace_index)
    head_start = brace_index - len(head)
    last = None
    for m in _SWIFT_HEAD_DECL.finditer(head):
        last = m
    return head_start + (last.start("kw") if last is not None else 0)

def _swift_enclosing(frames, frame):
    """The innermost CLOSED frame that strictly contains `frame`, or None."""
    start = frame[0]
    best = None
    for g in frames:
        if g is frame or g[1] is None:
            continue
        if g[0] < start < g[1]:
            if best is None or (g[1] - g[0]) < (best[1] - best[0]):
                best = g
    return best

def _swift_bearing_frames(frames):
    """Frames that may bear symbols: those whose every ENCLOSING frame is a
    declaration frame. A declaration inside a closure or an accessor is
    counted, never minted — the same rule the C++ tier applies (named
    lambdas and function-local classes are not symbols, counted)."""
    out = []
    for f in frames:
        start, end, kind, name, depth = f
        if kind in ("inert", "accessor"):
            continue
        enclosing_ok = True
        for g in frames:
            if g is f or g[1] is None:
                continue
            if g[0] < start and start < g[1] and g[2] in ("inert", "accessor"):
                enclosing_ok = False
                break
        if not enclosing_ok:
            continue
        # A brace-bearing member of a protocol is a SWIFT_REQUIREMENT, not an
        # ordinary declaration of its keyword's kind. Re-kinding here gives both
        # requirement forms one kind, so the lookup skip that keeps them out of
        # the identity join is a single rule rather than a rule with a hole in
        # it.
        enc = _swift_enclosing(frames, f)
        if enc is not None and enc[2] == "protocol":
            out.append((start, end, SWIFT_REQUIREMENT, name, depth))
            continue
        out.append(f)
    return out


# ====================================================================
# --- Swift row fields: visibility and signature ---
# ====================================================================

# Swift's five access levels plus `package` (5.9). NOT matched when followed by
# `(` -- `private(set)` restricts the SETTER and the declaration stays public.
# A rule matching the bare word anywhere in the head would answer `private` on
# that common, real Swift idiom.
_SWIFT_ACCESS = re.compile(
    r"\b(open|public|package|internal|fileprivate|private)\b(?!\s*\()")

SWIFT_DOC_MARKERS_BLOCK = ("/**", "*/")

# The engine caps signature capture at 8 lines and FLAGS the truncation rather
# than cutting silently. A declaration that exceeds it sets the flag, and the
# count of such declarations publishes beside the field's census figure, the
# way a call-lane ceiling publishes beside its count.
SWIFT_MAX_SIG_LINES = 8

def _swift_visibility(decl_span, enclosing_kind=None, enclosing_visibility=None):
    """-> the DECLARED access level, with the language default filled in.

    `enclosing_kind` mirrors `_java_visibility`'s parameter and carries Swift's
    equivalents of its interface carve-out. THREE CONTEXTS, not one:

    PROTOCOL REQUIREMENT / ENUM CASE -- a modifier is ILLEGAL, so the enclosing
    declaration's level IS the answer. Not a default being applied: the only
    legal form, so declared and effective visibility agree here.

    EXTENSION MEMBER -- a modifier is LEGAL, and when ABSENT the EXTENSION's
    level supplies the default. `public extension S { func f() {} }` makes `f`
    public without a modifier anywhere near it.

    A modifier that is not on the declaration can still determine its answer:
    reading only the declaration's own span would return `internal` for an
    extension member, so the enclosing level is consulted.

    `enclosing_visibility` is computed by the caller FOR THE ENCLOSING
    DECLARATION, by this same function. So `extension S` (undecorated) resolves
    to internal and its members inherit internal; `public extension S` resolves
    to public and its members inherit public. One rule, applied twice.
    """
    m = _SWIFT_ACCESS.search(decl_span)
    if m:
        return m.group(1)
    if enclosing_kind in ("protocol", "enum"):
        # The caller supplies the enclosing declaration's own visibility; no level
        # can be invented without it, and guessing `internal` here would be wrong
        # for every requirement of a `public protocol`.
        return enclosing_visibility
    if enclosing_kind == "extension" and enclosing_visibility is not None:
        return enclosing_visibility
    return "internal"

def _swift_innermost_enclosing(frames, offset, own_start):
    """The tightest frame containing `offset` that is not the declaration's own."""
    best = None
    for fr in frames:
        start, end = fr[0], fr[1]
        if start == own_start:
            continue
        if start <= offset <= end and (best is None or start > best[0]):
            best = fr
    return best

def _swift_resolve_visibility(text, frames, decl_start, head_text_fn, head_decl_rx,
                       _seen=None):
    """DERIVE a declaration's visibility FROM THE FRAME STACK.

    THIS IS THE HALF A TEST OF `_swift_visibility()` ALONE CANNOT PROVE.
    `_swift_visibility()` answers correctly GIVEN a correct enclosing level;
    something has to compute that level, and a test that hands the function its
    enclosing level is testing the easier half. This function derives that
    level from the frame stack, and it is tested THROUGH THE STACK.

    THE CONCRETE MISS IT GUARDS: a member of a `public extension` shipping as
    `internal`. A wrong value in a field consumers read, produced by a rule that
    is correct and an input that is not.

    Recursive by construction, because the enclosure chain is: an extension's own
    visibility may itself be defaulted, and a nested type inside a public
    extension inherits through both levels. ONE RULE APPLIED AT EVERY LEVEL --
    no special case for depth.

    `head_text_fn` and `head_decl_rx` are passed in, so the fields read the same
    head and declaration regex the extractor named the row with.
    """
    if _seen is None:
        _seen = set()
    if decl_start in _seen:
        # A frame that encloses itself would recurse forever. It cannot happen
        # with a well-formed stack, which is exactly why it must not be assumed:
        # a malformed stack should give a wrong answer loudly, not hang.
        return "internal"
    _seen = _seen | {decl_start}

    span = _swift_declaration_span(head_text_fn(text, decl_start), head_decl_rx)
    enc = _swift_innermost_enclosing(frames, decl_start, decl_start)
    if enc is None:
        return _swift_visibility(span)

    enc_start, _enc_end, enc_kind = enc[0], enc[1], enc[2]
    enc_vis = _swift_resolve_visibility(text, frames, enc_start, head_text_fn,
                                 head_decl_rx, _seen)
    return _swift_visibility(span, enclosing_kind=enc_kind, enclosing_visibility=enc_vis)

def _swift_signature(decl_span):
    """-> the declaration head, whitespace-collapsed. The engine's own idiom.

    Returns (text, truncated). Truncation is FLAGGED, never silent -- the Java
    precedent's shape, which makes truncation a disclosure rather than a
    defect.
    """
    lines = decl_span.splitlines()
    truncated = len(lines) > SWIFT_MAX_SIG_LINES
    if truncated:
        lines = lines[:SWIFT_MAX_SIG_LINES]
    return re.sub(r"\s+", " ", "\n".join(lines)).strip(), truncated

def _swift_declaration_span(head, head_decl_rx):
    """The DECLARATION inside a head: from its modifiers to the brace.

    `head_decl_rx` is the frame walk's own `_SWIFT_HEAD_DECL`, passed in rather than
    re-derived -- the anchor must be the same one the extractor uses to find the
    name and kind, or the fields describe a different declaration than the row.

    The span starts at the keyword's LINE (where modifiers live), then walks
    back over immediately-preceding ATTRIBUTE-only lines. NOT over doc
    comments: they precede a declaration without being part of it.

    Two other starts are wrong, and neither is used:
      from the previous `{`/`}`/`;`  -> a licence block becomes the "signature"
      from the declaration KEYWORD   -> every access modifier is dropped, so
                                        every declaration reads as defaulted
    """
    last = None
    for m in head_decl_rx.finditer(head):
        last = m
    if last is None:
        return head
    start = head.rfind("\n", 0, last.start()) + 1
    lines = head[:start].splitlines()
    while lines and lines[-1].strip().startswith("@"):
        start -= len(lines[-1]) + 1
        lines.pop()
    return head[max(0, start):]


# ====================================================================
# --- Swift extractor: rows and held counts ---
# ====================================================================

# ---------------------------------------------------------------------------
# The kind a computed property is emitted under: `property`, NOT the `var`
# keyword the frame walk reports. The row names what the declaration is, not
# the keyword that spelled it, so rows_by_kind counts every computed property
# under one name; the conversion happens once, in the producer-1 loop below.
# ---------------------------------------------------------------------------
SWIFT_COMPUTED_PROPERTY_KIND = "property"

# typealias has no brace, so it is found by a line recognizer rather than by the
# frame walk. `(?<![.`])` mirrors the frame walk's own guards: not a member
# access, not an escaped identifier.
_SWIFT_TYPEALIAS = re.compile(
    r"(?<![.`])\btypealias\s+(?P<name>`[A-Za-z_]\w*`|[A-Za-z_]\w*)")

# `case a`, `case a, b`, `case a(Int)` -- counted, never minted.
_SWIFT_ENUM_CASE = re.compile(r"(?<![.`])\bcase\s+(?P<name>`?[A-Za-z_]\w*`?)")

# A stored property: `var`/`let` whose declaration does NOT open a body. The
# frame walk already excludes them (no brace); this only COUNTS them.
_SWIFT_STORED = re.compile(r"(?<![.`])\b(?:var|let)\s+(?P<name>`?[A-Za-z_]\w*`?)")

def _swift_extract_injected(raw_text, *, frames_fn, rows_fn, head_text_fn,
                      head_decl_rx, fields, doc_fn=None):
    """-> (rows, held_counts). THE INJECTED FORM. Not the dispatch entry point.

    The dispatch calls `_EXTRACTORS[lang](text)`: ONE positional argument,
    expecting a `list` back, which is what `extract_swift_symbols` provides.
    This signature takes keyword-only collaborators and returns a 2-tuple, so the
    dispatch never calls it directly; the counts leave through the return value, and
    the wrapper publishes them to the module-global counter the LangSpec's
    `disclosure_ref` points readers at.

    EVERY COLLABORATOR IS INJECTED rather than imported, so this function stays
    testable without the engine: a test can rebind a collaborator to prove a
    fixture can fail.

    The wrapper wires them:

        frames_fn         = _swift_scope_frames
        rows_fn           = _swift_symbol_rows
        head_text_fn      = _swift_head_text
        head_decl_rx      = _SWIFT_HEAD_DECL
        fields            = unused; the wrapper passes None
        doc_fn            = _doc_above_block   <-- THE ENGINE'S, REUSED

    THE RECOGNIZER VIEW IS NOT A PARAMETER. It is composed inside the function
    -- see the comment at the `view =` line -- so the recognizers always read a
    strings-AND-COMMENTS-blanked view.

    doc_fn is REUSE, not new mechanism: `_doc_above_block(text, idx, markers=)`
    already serves every tier and takes its markers as a parameter. Swift's are
    `///` and `/** */`.
    """
    frames = frames_fn(raw_text)[0]
    # THE RECOGNIZER VIEW IS BUILT HERE, NOT ACCEPTED FROM A CALLER.
    #
    # The recognizers need a strings-AND-COMMENTS-blanked view. A weaker one,
    # strings-only, lets a commented-out `typealias` MINT a phantom row and lets
    # a commented `case` or `let` move a DISCLOSED counter.
    #
    # So the property does not depend on caller discipline. No parameter carries
    # the view: the composition is the mechanism's, and a caller cannot supply a
    # weaker view because it cannot supply one at all.
    #
    # STRINGS FIRST, THEN COMMENTS, and the order is load-bearing: a `//` inside
    # a string literal is already spaces by the time the comment scan runs, so
    # the scan cannot open a phantom comment on it. The reverse order would let
    # a string containing `/*` blank the rest of the file.
    #
    # This is the composition `_swift_protocol_requirements` uses for the
    # requirement recognizer -- REUSED rather than re-derived. Producer 1 needs
    # none of it: the brace scan in `_swift_scope_frames` skips `//` and block
    # comments explicitly, which is why the frame walk mints no phantom on the
    # same input.
    view = _swift_blank_comments(_swift_blank_strings(raw_text))

    rows = []
    held = {"swift_enum_cases_held": 0, "swift_stored_properties_held": 0,
            "swift_signatures_truncated": 0}

    def line_of(offset):
        return raw_text.count("\n", 0, offset) + 1

    # TWO PRODUCERS, TWO DIFFERENT OFFSET MEANINGS, NEVER TO BE CONFLATED.
    #
    #   a frame's [0]        is the BRACE index -- what `_swift_head_text` requires
    #   a row's ["offset"]   is the DECLARATION's own start
    #
    # `_swift_head_text(text, brace_index)` walks BACK from a brace to the previous
    # `{`/`}`/`;`. Handed a declaration offset instead, it would span from
    # somewhere else entirely -- `public protocol Service` would report a
    # signature that began "// Licence header...". A position is only valid
    # in the coordinate system that produced it.
    #
    # AND TYPEALIAS HAS NO BRACE AT ALL, so it has no frame and no brace index.
    # It cannot use this path even with the right offset -- which is why it gets
    # its own builder rather than a fudged argument.

    def _row(name, kind, span, decl_start):
        sig, truncated = _swift_signature(span)
        if truncated:
            held["swift_signatures_truncated"] += 1
        return {
            "name": name,
            "kind": kind,
            "signature": sig,
            "line": line_of(decl_start),
            "doc": (doc_fn(raw_text, decl_start,
                           markers=SWIFT_DOC_MARKERS_BLOCK) if doc_fn else ""),
            "visibility": _swift_resolve_visibility(
                raw_text, frames, decl_start, head_text_fn, head_decl_rx),
        }

    def build_braced(name, kind, brace_index):
        """For anything the frame walk found: its head runs back from the brace."""
        span = _swift_declaration_span(head_text_fn(raw_text, brace_index),
                                       head_decl_rx)
        return _row(name, kind, span, brace_index)

    def build_line(name, kind, decl_start):
        """For a BRACELESS declaration: its own line IS its head.

        `typealias Foo = Bar` ends at a newline, not a body. Walking back to the
        previous brace would sweep up whatever precedes it -- the licence block,
        the imports, the previous declaration's closer.
        """
        line_start = raw_text.rfind("\n", 0, decl_start) + 1
        line_end = raw_text.find("\n", decl_start)
        if line_end == -1:
            line_end = len(raw_text)
        return _row(name, kind, raw_text[line_start:line_end], decl_start)

    # ---- PRODUCER 1: the frame walk ----
    # Each row is matched back to ITS FRAME so the brace index is the one
    # _swift_head_text needs. A recognizer-produced row (a protocol requirement) has
    # no frame of its own, and its head is its own line.
    #
    # The match key is (kind, declaration offset), never (kind, name): two
    # declarations sharing a kind and a name -- every initializer of a type, a
    # method two types both declare -- are two frames, and a name key hands
    # every one after the first the first one's brace, line and signature. The
    # offset is the one `_swift_symbol_rows` gives the row, computed the same way
    # over the same strings-blanked view.
    strings_blanked = _swift_blank_strings(raw_text)
    # frame kind and declaration offset -> that frame's brace index
    frame_by_decl = {
        (frame[2], _swift_declaration_offset(strings_blanked, frame[0])): frame[0]
        for frame in frames}
    for row in rows_fn(raw_text):
        kind = row["kind"]
        if kind == "var":
            kind = SWIFT_COMPUTED_PROPERTY_KIND      # `property`, not the keyword
        brace = frame_by_decl.get((row["kind"], row["offset"]))
        if brace is None:
            rows.append(build_line(row["name"], kind, row["offset"]))
        else:
            rows.append(build_braced(row["name"], kind, brace))

    # ---- PRODUCER 2: typealias, which the frame walk cannot see ----
    for m in _SWIFT_TYPEALIAS.finditer(view):
        rows.append(build_line(m.group("name").strip("`"), "typealias", m.start()))

    # ---- PRODUCERS 3 and 4: held, counted, never minted ----
    #
    # BOTH COUNTERS CHECK THEIR ENCLOSURE, and each leaves out the populations
    # that a raw match count would include:
    #
    #   stored properties: `let x = 5` inside a function body is a LOCAL
    #   BINDING, not a stored property, so a match counts only when its
    #   innermost enclosing frame is a type; a `var` that opens a body is a
    #   computed property, which producer 1 already minted.
    #
    #   enum cases: `case` is also SWITCH syntax. A `case .foo:` inside a switch
    #   is not a declaration, so a match counts only when its innermost
    #   enclosing frame is an enum.
    #
    #   comments, for both: source documents itself in code, so a `let` or a
    #   `case` in a `//` or `///` example matches. The enclosure gate cannot
    #   exclude it, because a doc comment above a method sits inside its type's
    #   frame. Both counters therefore read the comments-blanked view.
    #
    # A DISCLOSED COUNTER THAT IS WRONG IS WORSE THAN NO COUNTER: it publishes
    # beside the row count as though it means something, and the reason these
    # are held rather than minted -- that minting them would inflate the count --
    # would then be quantified by a number that is itself inflated.
    TYPE_ENCLOSURES = {"class", "struct", "enum", "extension", "protocol",
                       "actor"}

    def enclosing_kind(offset):
        enc = _swift_innermost_enclosing(frames, offset, -1)
        return enc[2] if enc else None

    for m in _SWIFT_ENUM_CASE.finditer(view):
        if enclosing_kind(m.start()) == "enum":
            held["swift_enum_cases_held"] += 1

    for m in _SWIFT_STORED.finditer(view):
        # Only the braceless ones are stored; a `var x: Int { ... }` is a
        # computed property and producer 1 already minted it.
        tail = view[m.end():m.end() + 200]
        if "{" in tail.split("\n")[0]:
            continue
        if enclosing_kind(m.start()) in TYPE_ENCLOSURES:
            held["swift_stored_properties_held"] += 1

    # Rows are ordered here by (line, name) and merged elsewhere by BYTE
    # OFFSET: (line, name) is no identity, since two declarations on one line
    # would collapse into one row.
    rows.sort(key=lambda r: (r["line"], r["name"]))
    return rows, held


# ====================================================================
# THE DISPATCH ENTRY POINT
# ====================================================================


def extract_swift_symbols(raw_text: str) -> list:
    """Tier: Swift declarations. ONE positional argument, a `list`.

    Matches `_EXTRACTORS[lang](text)` and every sibling extractor's
    `def extract_X_symbols(raw_text: str) -> list`. The counters attach
    the way CPP_HELD_COUNTS does -- a module-level Counter the scan
    clears and reads -- because a count returned to a caller that reads
    only the list is not merely dropped, it is SILENTLY ZERO under a
    `disclosure_ref` that names it.

    Collaborators are read as module globals at CALL time, which is what
    keeps the mutation seam alive: a test that rebinds
    `symbols._SWIFT_HEAD_DECL` is picked up here.
    """
    rows, held = _swift_extract_injected(
        raw_text,
        frames_fn=_swift_scope_frames,
        rows_fn=_swift_symbol_rows,
        head_text_fn=_swift_head_text,
        head_decl_rx=_SWIFT_HEAD_DECL,
        # Unused: the body reads every field helper as a module global,
        # so nothing reads this parameter.
        fields=None,
        doc_fn=_doc_above_block,
    )
    SWIFT_HELD_COUNTS.update(held)
    return rows


#: the same role CPP_HELD_TOKENS plays for the C++ grammar: the tokens
#: the coverage merge is allowed to publish. Swift's disclosure_ref
#: names the first two; the third publishes beside them per the Java
#: truncation precedent.
SWIFT_HELD_TOKENS = ("swift_enum_cases_held",
                     "swift_stored_properties_held",
                     "swift_signatures_truncated")


# ===========================================================================
# GO -- the grammar tier. Declarations at column 0, depth 0.
# ===========================================================================
#
# THE TWO BLANK VIEWS, AND WHY GO NEEDS BOTH SPELLINGS OF ONE MECHANISM.
#   _LANG_BLANK_CONFIG["go"] carries `preserve_delimited`: comments-only mode KEEPS a
#   raw string's body, because that body is content the table lane must read -- a real
#   CREATE TABLE lives there, and cpp/swift's `delimited` spelling BLANKS theirs, so a
#   real CREATE TABLE inside a C++ raw string never reaches the table lane.
#   _GO_EXTRACT_BLANK_CONFIG below carries `delimited`: the SCAN view BLANKS it, because
#   a Go raw string spans lines and may contain `func main() {`, whose text reads as a
#   declaration and whose braces corrupt every depth count beneath it.
#
#   THE SAME SPAN IS CONTENT TO ONE READER AND NOISE TO ANOTHER. One mechanism, two
#   spellings, chosen per view -- which is why the two keys exist rather than one flag.
#
# WHAT IS EMITTED: function - method (+receiver) - struct - interface - alias -
# type, and grouped `type ( ... )` members at THEIR OWN line, same four kinds.
# WHAT IS HELD: const/var member lines - generic-or-array - interface method
# specs - interface non-method elements - non-column-zero heads.
#
#   A HELD THING IS COUNTED, NEVER DROPPED. A count is the difference between a tier
#   boundary and a silent hole.
#
# ASSIGN IS TESTED FIRST. `type X = struct{...}` is an ALIAS, not a struct -- the
# two rows differ by one token, and testing the right-hand shape first files it under
# the wrong kind.
#
# The receiver's owner is the LAST identifier in the receiver group after stripping
# `*`, TERMINATING AT `[`. The generic receiver `(l *List[T])` is the discriminating
# form: a rule that stops at the first bracket reads a garbage name.
# ===========================================================================

#: DERIVED from the lang table, never restated. The C tier's precedent: a restated
#: delimiter drifts from the table it copied, silently, the first time either moves.
_GO_EXTRACT_BLANK_CONFIG = {
    "line_comments": _LANG_BLANK_CONFIG["go"]["line_comments"],
    "block_comments": _LANG_BLANK_CONFIG["go"]["block_comments"],
    "interior_blank_strings": _LANG_BLANK_CONFIG["go"]["strings"],
    "delimited": _LANG_BLANK_CONFIG["go"]["preserve_delimited"],
}

#: The same role CPP_HELD_COUNTS and SWIFT_HELD_COUNTS play: a module-level
#: Counter the scan reads into. A count returned to a caller that reads only
#: the list is not merely dropped -- it is SILENTLY ZERO under a
#: disclosure_ref that names it.
GO_HELD_COUNTS = Counter()

_HELD_KEYS = ("const_var_member_lines", "generic_or_array_held",
              "interface_method_specs", "interface_non_method_elements",
              "non_column_zero_heads")

#: The same role CPP_HELD_TOKENS and SWIFT_HELD_TOKENS play: the tokens the
#: coverage merge is allowed to publish. ALL FIVE, because Go's disclosure_ref
#: names GO_HELD_COUNTS itself rather than a subset, so a key held back here
#: would be held back from the very disclosure that points at it.
#:
#: Without this list GO_HELD_COUNTS would be written by the extractor and read
#: by NOTHING -- absent from the publish condition and the publish loop. A count
#: read by nobody "is not merely dropped -- it is SILENTLY ZERO under a
#: disclosure_ref that names it": a large Go repo holds many const/var member
#: lines, and a reader would be shown none of them. A counter that is only ever
#: incremented cannot fail visibly, so this list is what makes it reach a reader.
GO_HELD_TOKENS = _HELD_KEYS

_GO_IDENT = r"[A-Za-z_][A-Za-z0-9_]*"
_FUNC_HEAD = re.compile(r"^func\s*(?P<recv>\([^)]*\)\s*)?(?P<name>" + _GO_IDENT + r")")
_TYPE_HEAD = re.compile(r"^type\s+(?P<name>" + _GO_IDENT + r")")
_TYPE_GROUP = re.compile(r"^type\s*\(")
_CONSTVAR_HEAD = re.compile(r"^(const|var)\b")
_CONSTVAR_GROUP = re.compile(r"^(const|var)\s*\(")
_IMPORT_HEAD = re.compile(r"^import\b")
_MEMBER = re.compile(r"^\s*(?P<name>" + _GO_IDENT + r")")


class _GoScan:
    """One Go file's blanked lines plus the three depths a Go head is read against.

    Go has no preprocessor, no macro continuations and no linkage blocks, so this is far
    smaller than the C scan -- and it is a SEPARATE class for exactly that reason: reusing
    the C scan would import directives, `#ifdef` arm handling and `extern "C"`
    transparency, none of which Go owes, and every one of which is a behaviour this
    grammar would then silently inherit.

    blank() is length- and newline-preserving, so `lines` is index-aligned with
    `raw_lines`: a position found in one is valid in the other."""

    def __init__(self, raw_text):
        self.raw_lines = raw_text.split("\n")
        self.lines = blank(raw_text, **_GO_EXTRACT_BLANK_CONFIG).split("\n")
        n = len(self.lines)
        self.brace_before = [0] * n
        self.paren_before = [0] * n
        self.bracket_before = [0] * n
        b = p = k = 0
        for i, ln in enumerate(self.lines):
            self.brace_before[i] = b
            self.paren_before[i] = p
            self.bracket_before[i] = k
            for ch in ln:
                if ch == "{":
                    b += 1
                elif ch == "}":
                    b = max(0, b - 1)
                elif ch == "(":
                    p += 1
                elif ch == ")":
                    p = max(0, p - 1)
                elif ch == "[":
                    k += 1
                elif ch == "]":
                    k = max(0, k - 1)

    def at_top(self, i):
        """A HEAD position: all three depths zero before the line."""
        return (self.brace_before[i] == 0 and self.paren_before[i] == 0
                and self.bracket_before[i] == 0)


def _owner_of(recv_text):
    """Last identifier in the receiver group, `*` stripped, terminating at `[`.

    `(w *Widget)` -> Widget · `(l *List[T])` -> List · `(Widget)` -> Widget (the unnamed
    receiver, which is the form that discriminates this from a first-identifier rule).

    Returning "" is a REFUSAL, not a default: a method row without an owner names no
    type, so the caller drops it rather than emitting a nameless one."""
    inner = recv_text.strip()
    if inner.startswith("("):
        inner = inner[1:]
    if inner.endswith(")"):
        inner = inner[:-1]
    inner = inner.split("[")[0]                 # terminate at the type-parameter bracket
    inner = inner.replace("*", " ").strip()
    if not inner:
        return ""
    last = inner.split()[-1]
    last = last.split(".")[-1]                  # a qualified type keeps its own name
    return last if re.fullmatch(_GO_IDENT, last) else ""


def _type_kind(rest):
    """ASSIGN FIRST. Everything after the type's NAME decides the kind."""
    body = rest.strip()
    if body.startswith("="):
        return "alias"
    # a type-parameter list or an array length sits between name and body
    stripped = body
    if stripped.startswith("["):
        depth, j = 0, 0
        for j, ch in enumerate(stripped):
            if ch == "[":
                depth += 1
            elif ch == "]":
                depth -= 1
                if depth == 0:
                    break
        stripped = stripped[j + 1:].strip()
        if stripped.startswith("="):
            return "alias"
    if re.match(r"^struct\b", stripped):
        return "struct"
    if re.match(r"^interface\b", stripped):
        return "interface"
    return "type"


def _held_generic_or_array(rest):
    """BOTH a type-parameter list and a fixed-length array present as
    `type X[…]…` to a textual tier, so BOTH enter the held counter. This tier does not
    discriminate them -- no textual rule separates them on legal Go -- and this
    counter is the disclosure that says so."""
    body = rest.strip()
    return body.startswith("[") and not body.startswith("[]")


def extract_go_symbols(raw_text: str) -> list:
    """Tier: Go declarations at column 0, brace/paren/bracket depth 0.

    Emits the six-field row every other tier does, plus `receiver` on METHOD rows only --
    absent, not empty, on every other kind (the schema the emitted row table
    follows).
    """
    held = {k: 0 for k in _HELD_KEYS}
    scan = _GoScan(raw_text)
    rows = []
    i, n = 0, len(scan.lines)

    while i < n:
        line = scan.lines[i]
        raw = scan.raw_lines[i]
        if not line.strip():
            i += 1
            continue
        if not scan.at_top(i):
            i += 1
            continue

        stripped = line.lstrip()
        is_decl = (stripped.startswith("func") or stripped.startswith("type")
                   or stripped.startswith("const") or stripped.startswith("var")
                   or stripped.startswith("import"))
        if not is_decl:
            i += 1
            continue

        # The head filter is COLUMN 0. A declaration indented at top level is HELD
        # and counted, never dropped -- the residue this counter exists to name.
        if line != stripped:
            held["non_column_zero_heads"] += 1
            i += 1
            continue

        if _IMPORT_HEAD.match(line):
            i = _skip_group(scan, i)
            continue

        if _CONSTVAR_HEAD.match(line):
            if _CONSTVAR_GROUP.match(line):
                end = _skip_group(scan, i)
                for j in range(i + 1, min(end, n)):
                    m = _MEMBER.match(scan.lines[j])
                    # A MEMBER SITS AT THE GROUP'S PAREN AND AT NO OTHER DEPTH.
                    # Paren depth alone is not enough: `hash: emptyHash,` inside a
                    # `Config{...}` value -- paren 1, brace 1 -- is not a member.
                    #
                    # Two depths separate a member from a value: the brace and bracket
                    # depths _GoScan computes and at_top() reads. No expression
                    # evaluation is needed.
                    if (m and scan.paren_before[j] == 1
                            and scan.brace_before[j] == 0
                            and scan.bracket_before[j] == 0):
                        held["const_var_member_lines"] += _names_on(scan.lines[j])
                i = end
            else:
                held["const_var_member_lines"] += _names_on(line[line.find(" "):])
                i += 1
            continue

        if _TYPE_GROUP.match(line):
            end = _skip_group(scan, i)
            for j in range(i + 1, min(end, n)):
                mline = scan.lines[j]
                if not mline.strip() or scan.paren_before[j] != 1:
                    continue
                # The reused positional refusal, measured RELATIVE to the group
                # opener: paren == group depth, bracket 0, brace 0.
                if scan.brace_before[j] != 0 or scan.bracket_before[j] != 0:
                    continue
                m = _MEMBER.match(mline)
                if not m:
                    continue
                name = m.group("name")
                rest = mline[m.end("name"):]
                rows.append(_type_row(name, rest, j + 1, scan.raw_lines[j]))
                if _held_generic_or_array(rest):
                    held["generic_or_array_held"] += 1
                _count_interface(scan, j, rest, held)
            i = end
            continue

        m = _TYPE_HEAD.match(line)
        if m:
            name = m.group("name")
            rest = line[m.end("name"):]
            rows.append(_type_row(name, rest, i + 1, raw))
            if _held_generic_or_array(rest):
                held["generic_or_array_held"] += 1
            _count_interface(scan, i, rest, held)
            i += 1
            continue

        m = _FUNC_HEAD.match(line)
        if m:
            name = m.group("name")
            recv = m.group("recv")
            row = {"name": name, "kind": "function",
                   "signature": line.rstrip().rstrip("{").strip(),
                   "line": i + 1, "doc": "", "visibility": _visibility(name)}
            if recv:
                owner = _owner_of(recv)
                if owner:
                    row["kind"] = "method"
                    row["receiver"] = owner
                else:
                    # AN UNRECOGNISED RECEIVER SHAPE HAS NO HELD COUNTER, DELIBERATELY.
                    # The five held keys are the whole disclosure, and a sixth here
                    # would add a number no reader of that disclosure expects.
                    # A method row without an owner names no type.
                    #
                    # So it is dropped, and the drop is LOUD BY CONSTRUCTION: a
                    # comparison against an independent oracle sees the row MISSING,
                    # naming the file and line. A silent counter would absorb
                    # it; an absent row cannot be absorbed.
                    i += 1
                    continue
            rows.append(row)
            i += 1
            continue

        i += 1

    GO_HELD_COUNTS.update(held)
    return rows


def _names_on(text):
    """LINES AT MEMBER POSITION, counted as the comma-separated
    names before `=` or a type. Named for what the predicate can SEE -- it may over-count
    expression continuations, because the engine does not evaluate expressions, and the
    blind sentence says so."""
    head = text.split("=")[0]
    head = head.split("//")[0]
    parts = [p.strip() for p in head.split(",")]
    return sum(1 for p in parts if re.match(r"^" + _GO_IDENT, p.strip()))


def _skip_group(scan, i):
    """Advance past a parenthesised group opened on line i. Returns the index AFTER the
    line that closes it; a group that never closes ends the file rather than looping."""
    n = len(scan.lines)
    if "(" not in scan.lines[i]:
        return i + 1
    j = i + 1
    while j < n and scan.paren_before[j] > scan.paren_before[i]:
        j += 1
    return j


def _type_row(name, rest, line_no, raw):
    kind = _type_kind(rest)
    return {"name": name, "kind": kind,
            "signature": ("type " + name + " " + rest.strip()).rstrip("{").strip(),
            "line": line_no, "doc": "", "visibility": _visibility(name)}


def _count_interface(scan, i, rest, held):
    """Two computable counters, no rows. An embedded interface is not textually
    distinguishable from a one-term type set, and the disclosure says so rather than
    guessing. The words 'method set' do not appear.

    (1) The type-parameter list is stripped before `interface` is looked for, so
        `type Settable[T any] interface {` is recognised. `_type_kind` strips the same
        bracket: both read the same `rest` and must agree about where the name ends.

    (2) ELEMENTS are counted, not lines: "method specs DECLARED in this body" and
        "non-method ELEMENTS". A method spec whose parameters wrap is ONE spec across
        several lines.

    Elements are counted at the body's own paren depth: a continuation line sits
    DEEPER, so it is skipped rather than counted as an element of its own."""
    body = rest.strip()
    # strip the type-parameter list exactly as _type_kind does -- the two read the same
    # `rest` and must agree about where the name's brackets end.
    if body.startswith("["):
        depth, k = 0, 0
        for k, ch in enumerate(body):
            if ch == "[":
                depth += 1
            elif ch == "]":
                depth -= 1
                if depth == 0:
                    break
        body = body[k + 1:].strip()
    if not re.match(r"^interface\b", body) or "{" not in body:
        return

    # (3) A SINGLE-LINE BODY IS NEVER WALKED BY A DEPTH LOOP. `type Logger interface{
    #     logger() }` opens AND closes its brace on the declaration line, so
    #     the brace depth after the declaration line is not deeper and the loop below
    #     runs zero times -- the interface would be reached and counted as empty.
    #     Its inline body is split on semicolons and counted here instead.
    #
    #     A LOOP THAT WALKS "THE LINES AFTER" CANNOT SEE A BODY THAT HAS NO LINES AFTER.
    inline = body[body.index("{") + 1:]
    if "}" in inline:
        for part in inline[:inline.rindex("}")].split(";"):
            part = part.strip()
            if not part:
                continue
            if re.match(r"^" + _GO_IDENT + r"\s*\(", part):
                held["interface_method_specs"] += 1
            else:
                held["interface_non_method_elements"] += 1
        return

    n = len(scan.lines)
    base_paren = scan.paren_before[i]
    j = i + 1
    prev = ""
    while j < n and scan.brace_before[j] > scan.brace_before[i]:
        line = scan.lines[j].strip()
        if line and not line.startswith("}") and scan.paren_before[j] == base_paren:
            # (4) A TYPE SET SPANS LINES WITHOUT PARENS, so the paren filter cannot see
            #     its continuations. `sample.Point[float64] |` continued on the
            #     next line is ONE element, not several.
            #     A wrapping METHOD's continuations sit deeper in parens and are already
            #     filtered; a wrapping TYPE SET's do not, and need their own rule.
            #
            #     TWO CONTINUATION SHAPES, TWO MECHANISMS: depth catches the parenthesised
            #     one, a trailing operator catches the unparenthesised one. One filter
            #     cannot see both.
            if prev.endswith(("|", "+", "&", ",")):
                pass                      # a continuation of the element above
            elif re.match(r"^" + _GO_IDENT + r"\s*\(", line):
                held["interface_method_specs"] += 1
            else:
                held["interface_non_method_elements"] += 1
            prev = line
        j += 1


def _visibility(name):
    """Go's export rule is the identifier's first letter. Not a guess -- it is the
    language's own visibility mechanism, and the only one there is."""
    return "exported" if name[:1].isupper() else "unexported"


# ===========================================================================
# RUST. This extractor reads a symbol grammar only: the "rs" LangSpec sets
# include_lane=False, call_lane=False, namespace=False. It does not read
# `mod`/`use` path resolution (rs_path_attr_held / rs_mod_unresolved /
# rs_mod_unresolved_absent are never computed here).
#
# Items are drawn at module scope, inside an inline `mod { }` body, and
# inside an `impl`/`trait` body. A `fn`/`struct`/`union`/`enum`/
# `macro_rules!` body, a macros-2.0 `macro` definition's body, and an
# item-position macro INVOCATION's body (`name!(...)`/`name!{...}`/
# `name![...]`) are all INTERIORS: they are read only for their own held
# counts and never walked for further items. A scope is walked for rows;
# an interior is only counted.
#
# The scan reads the CODE view (`_blank_lang(text, "rs")`: comments
# destroyed, string and raw-string bodies blanked with their quotes kept,
# nested block comments consumed whole, length- and
# newline-preserving) and walks item boundaries by bracket depth. Every
# attribute and signature text is sliced back out of the RAW text at the
# SAME offsets the view located, because an attribute's own string
# argument (`#[cfg(target_os = "linux")]`) is exactly the text blank()
# has destroyed in the view.
# ===========================================================================

# per-process running totals of the held counts, summed over every file scanned
RS_HELD_COUNTS = Counter()

#: The symbol-tier tokens this per-file extractor computes, plus
#: `rs_fields_held` (struct fields and associated types, held rather
#: than drawn). `rs_impl_orphan_target` ("an impl whose target type is
#: declared in no scanned file") is a whole-SCAN fact that needs
#: cross-file visibility a `raw_text -> list` call signature does not
#: have, so it is not one of these tokens and is never declared or
#: initialized by this extractor. `rs_header_unterminated` counts an item
#: whose header the scan cannot end: the item is held, and the scan resumes
#: at the next line so nothing written after it is lost.
_RS_HELD_KEYS = (
    "rs_nested_item_held", "rs_macro_body_held", "rs_enum_variant_held",
    "rs_name_refused", "rs_cfg_gated_duplicate_merged",
    "rs_fields_held", "rs_header_unterminated",
)
RS_HELD_TOKENS = _RS_HELD_KEYS

# an item keyword at a word boundary; group 1 is the keyword
_RS_KW_RX = re.compile(
    r"\b(fn|struct|enum|union|trait|type|const|static|mod|impl)\b")
# `macro_rules!` plus any whitespace after the bang
_RS_MACRO_RULES_RX = re.compile(r"macro_rules\s*!\s*")
# a possibly path-qualified macro invocation head: `a::b::name!`
_RS_MACRO_INVOKE_RX = re.compile(
    r"(?:[A-Za-z_]\w*\s*::\s*)*[A-Za-z_]\w*\s*!\s*")
# the macros-2.0 `macro` definition keyword
_RS_MACRO_DEF2_RX = re.compile(r"macro\b")
# `pub`, optionally followed by `(crate)`, `(super)`, `(self)` or `(in <path>)`
_RS_PUB_RX = re.compile(
    r"\bpub\b(?:\s*\(\s*(?:crate|super|self|in\s+[\w:]+)\s*\))?")
# a function/impl/trait modifier word that is not `const` or `extern`
_RS_MODIFIER_RX = re.compile(r"\b(?:unsafe|async|default)\b")
# `extern`, optionally followed by an ABI string such as `"C"`
_RS_EXTERN_RX = re.compile(r'\bextern\b(?:\s*"[^"]*")?')
_RS_CONST_RX = re.compile(r"\bconst\b")
# an identifier, optionally carrying the `r#` raw prefix; group 1 is the bare name
_RS_NAME_RX = re.compile(r"(?:r#)?([A-Za-z_]\w*)")
# an attribute text that opens a `#[cfg(` gate
_RS_CFG_ATTR_RX = re.compile(r"^#\[\s*cfg\s*\(")
# an item keyword counted inside a macro body (no `impl`, no `macro_rules!`)
_RS_MACRO_BODY_ITEM_RX = re.compile(
    r"\b(?:fn|struct|enum|union|trait|type|const|static|mod)\b")
# maps each opening bracket to its closer
_RS_CLOSE_OF = {"{": "}", "(": ")", "[": "]"}


def _rs_skip_ws(view, i):
    """Return the first non-whitespace offset at or after a position.

    @param view: the code-view text (str)
    @param i: the offset to start from (int)
    @return: the offset of the next non-whitespace character, or len(view) at the end (int)
    """
    text_end = len(view)
    while i < text_end and view[i] in " \t\r\n":
        i += 1
    return i


def _rs_match_close(view, open_idx):
    """Return the offset just after the bracket that closes the one at a position.
    Logic: counts depth over that one bracket kind only, since braces, parens and
    brackets balance independently in valid syntax; an unterminated bracket runs to the end.

    @param view: the code-view text (str)
    @param open_idx: the offset of an opening `{`, `(` or `[` (int)
    @return: the offset one past the matching closer, or len(view) when unterminated (int)
    """
    open_ch = view[open_idx]
    close_ch = _RS_CLOSE_OF[open_ch]
    depth = 0
    i = open_idx
    text_end = len(view)
    while i < text_end:
        if view[i] == open_ch:
            depth += 1
        elif view[i] == close_ch:
            depth -= 1
            # depth back to zero: this closer pairs with the opener at open_idx
            if depth == 0:
                return i + 1
        i += 1
    # unterminated: fail closed by consuming to the end of the text rather than raising
    return text_end


def _rs_angle_step(view, i, depth):
    """Return the angle-bracket depth after the character at a position.
    Logic: `<` opens a level; `>` closes one unless it is the tail of the `->` arrow;
    closing past zero stays at zero.

    @param view: the text being scanned (str)
    @param i: the offset of the character to judge (int)
    @param depth: the angle depth before this character (int)
    @return: the angle depth after this character, never negative (int)
    """
    character = view[i]
    if character == "<":
        return depth + 1
    # a `>` preceded by `-` is the return-type arrow (`Fn() -> Foo<T>`), never a generic closer
    if character == ">" and not (i > 0 and view[i - 1] == "-"):
        return max(0, depth - 1)
    return depth


def _rs_find_header_end(view, i, end):
    """Return where an item header ends and whether it ends in a body brace.
    Logic: scans for the first `{` or `;` outside every bracket and generic list.
    Angle brackets are counted only in a TYPE frame -- the top level before the item's
    own `=`, a `(`, a `[` before its `;` -- and never in an EXPRESSION frame -- an
    initializer, an array length after its `;`, or a brace opened inside brackets or
    generics (a const block) -- where `<` and `<<` are comparisons and shifts.

    @param view: the code-view text (str)
    @param i: the offset where the header's scan begins (int)
    @param end: the offset the scan may not reach: the end of the enclosing scope (int)
    @return: (True, the `{` offset) for a braced body, (False, the `;` offset) for a `;` item, or (None, end) when no terminator comes before `end` (tuple)
    """
    frames = []             # one [opener, holds_an_expression] per open `(`, `[` or `{`
    angle = 0               # generic-bracket depth, counted in type frames only
    in_initializer = False  # past a const/static/type item's own `=`
    j = i                   # the scan cursor
    while j < end:
        character = view[j]
        # True inside an initializer or any frame that holds an expression
        in_expression = in_initializer or bool(frames and frames[-1][1])
        if character in "([":
            frames.append([character, in_expression])
        elif character == "{" and (frames or angle):
            # a brace inside brackets or a generic list is a const block, never the body
            frames.append([character, True])
        elif character in ")]}":
            if frames:
                frames.pop()
        elif character == ";" and frames and frames[-1][0] == "[":
            # `[T; N]`: past the `;` comes the array length, an expression
            frames[-1][1] = True
        elif not frames and angle == 0 and character == "=":
            # the item's own `=`: what follows is an initializer or an alias target
            in_initializer = True
        elif not in_expression:
            angle = _rs_angle_step(view, j, angle)
        if not frames and angle == 0 and character == "{":
            return True, j
        if not frames and angle == 0 and character == ";":
            # a tuple struct's `(i32)` is a closed frame, so the `;` after it is the real terminator
            return False, j
        j += 1
    return None, end


def _rs_hold_unterminated(view, keyword_start, scan_end, held):
    """Hold an item whose header never ends, and return where the scan resumes.
    Logic: counts the hold, then resumes at the start of the next line, so a header the
    scan cannot end costs its own item and never the items written after it.

    @param view: the code-view text (str)
    @param keyword_start: the offset of the item's keyword (int)
    @param scan_end: the end of the enclosing scope (int)
    @param held: the held-count dict; `rs_header_unterminated` is incremented here (dict)
    @return: the offset where the scan resumes (int)
    """
    held["rs_header_unterminated"] += 1
    line_end = view.find("\n", keyword_start, scan_end)
    return scan_end if line_end < 0 else line_end + 1


def _rs_read_name(view, i):
    """Read the identifier at a position.
    Logic: matches an identifier with an optional `r#` prefix and returns the bare name.

    @param view: the code-view text (str)
    @param i: the offset to read at (int)
    @return: (name, end) -- (None, i) when no identifier is there; the caller counts that as `rs_name_refused` (tuple)
    """
    name_match = _RS_NAME_RX.match(view, i)  # the identifier match, or None
    if not name_match:
        return None, i
    # group 1 excludes the `r#` prefix, so `r#async` yields `async`
    return name_match.group(1), name_match.end()


def _rs_collect_attrs(view, raw, i, end):
    """Collect the `#[...]` attributes sitting directly at a position.
    Logic: skips whitespace, then reads each consecutive `#[...]` span, slicing its
    text from the raw source and flagging a leading `#[macro_export`.

    @param view: the code-view text, used to find bracket boundaries (str)
    @param raw: the original source text, the source of the attribute strings (str)
    @param i: the offset to start from (int)
    @param end: the offset the scan must not pass (int)
    @return: (attrs, macro_export, i_after) -- the whitespace-normalised attribute texts in source order, whether one starts with `#[macro_export` (bare or with arguments), and the offset after the last attribute (tuple)
    """
    attrs = []
    macro_export = False
    i = _rs_skip_ws(view, i)
    while i < end and view[i] == "#":
        j = _rs_skip_ws(view, i + 1)  # j: the offset after the `#` and any whitespace
        if j >= end or view[j] != "[":
            break
        close = _rs_match_close(view, j)
        # sliced from RAW because blank() has already destroyed a string argument's content in
        # the view; whitespace runs collapse to one space
        text = re.sub(r"\s+", " ", raw[i:close]).strip()
        attrs.append(text)
        # `#[macro_export(local_inner_macros)]` exports the macro too, so test the prefix only
        if text.startswith("#[macro_export"):
            macro_export = True
        i = _rs_skip_ws(view, close)
    return attrs, macro_export, i


def _rs_collect_vis(view, i):
    """Read a leading `pub` visibility at a position.
    Logic: matches `pub` with an optional `(crate)`/`(super)`/`(self)`/`(in <path>)`
    and normalises whitespace only.

    @param view: the code-view text (str)
    @param i: the offset to start from (int)
    @return: (visibility_text_or_None, i_after) -- the source spelling of the visibility, None when no `pub` is here (the caller supplies "private"), and the offset after it (tuple)
    """
    after_whitespace = _rs_skip_ws(view, i)  # the offset after leading whitespace
    pub_match = _RS_PUB_RX.match(view, after_whitespace)  # the `pub` match, or None
    if not pub_match:
        return None, after_whitespace
    # collapse whitespace runs, then tighten the spacing around the parentheses
    text = re.sub(r"\s+", " ", pub_match.group(0)).strip()
    text = re.sub(r"\(\s+", "(", text)
    text = re.sub(r"\s+\)", ")", text)
    text = re.sub(r"\s+\(", "(", text)
    return text, _rs_skip_ws(view, pub_match.end())


def _rs_skip_modifiers(view, i):
    """Advance past fn/impl/trait modifiers to the real item keyword.
    Logic: consumes `unsafe`, `async`, `default` and `extern "ABI"`; consumes `const`
    only when the modifiers after it still end at `fn`.

    @param view: the code-view text (str)
    @param i: the offset to start from (int)
    @return: the offset of the item keyword, or of the first token that is not a modifier (int)
    """
    while True:
        after_whitespace = _rs_skip_ws(view, i)
        # after_whitespace is also the answer when nothing below consumes a token
        modifier_match = _RS_MODIFIER_RX.match(view, after_whitespace) or _RS_EXTERN_RX.match(view, after_whitespace)  # a modifier match, or None
        if modifier_match:
            i = modifier_match.end()
            continue
        const_match = _RS_CONST_RX.match(view, after_whitespace)  # a `const` match, or None
        if const_match:
            # `const fn f()` is a const FUNCTION, not a `const` item, and `unsafe`/`async`/
            # `extern "ABI"` may sit between `const` and `fn`: look ahead past them
            after_const_modifiers = const_match.end()
            while True:
                after_modifier_whitespace = _rs_skip_ws(view, after_const_modifiers)
                const_modifier_match = (_RS_MODIFIER_RX.match(view, after_modifier_whitespace)
                      or _RS_EXTERN_RX.match(view, after_modifier_whitespace))  # a modifier match after `const`, or None
                if not const_modifier_match:
                    break
                after_const_modifiers = const_modifier_match.end()
            # `fn` follows the const's modifiers: `const` is one of them, so step over it
            if re.match(r"fn\b", view[_rs_skip_ws(view, after_const_modifiers):]):
                i = _rs_skip_ws(view, after_const_modifiers)
                continue
        return after_whitespace


def _rs_owner_of(path_text):
    """Return the last path segment of a type or trait reference, generics stripped.
    Logic: removes one trailing `<...>` group by a backward depth scan, then takes
    the text after the last `::`.

    @param path_text: a type or trait reference such as `a::B<T>` (str)
    @return: the bare last segment, for example "B" for `a::B<T>` and "Bar" for `Bar<T>` (str)
    """
    reference_text = path_text.strip()  # trimmed as the generics are cut
    if reference_text.endswith(">"):
        depth = 0
        # backward scan from the final `>` to the `<` that opens that same group
        for position in range(len(reference_text) - 1, -1, -1):
            if reference_text[position] == ">":
                depth += 1
            elif reference_text[position] == "<":
                depth -= 1
                if depth == 0:
                    # a type reference carries at most one group, at its tail, so cut there
                    reference_text = reference_text[:position]
                    break
    # last `::` segment, trimmed
    return reference_text.strip().split("::")[-1].strip()


# a standalone `for` keyword
_RS_FOR_KW_RX = re.compile(r"\bfor\b")


def _rs_cut_before_where(s):
    """Return a header text cut at a `where` clause.
    Logic: walks the text tracking angle depth and cuts at the first `where` word at
    depth zero, so a `where` inside a generic bound's `<...>` is ignored.

    @param s: an impl header text (str)
    @return: the text before the `where` clause, or the whole text when none is found (str)
    """
    depth = 0
    text_end = len(s)
    i = 0
    while i < text_end:
        depth = _rs_angle_step(s, i, depth)
        # `where` as a whole word at depth zero: the slice is five characters, and the
        # next character, if any, must not continue an identifier
        if depth == 0 and s[i:i + 5] == "where" \
                and (i + 5 == text_end or not (s[i + 5].isalnum() or s[i + 5] == "_")):
            return s[:i]
        i += 1
    return s


def _rs_parse_impl_header(header_after_impl):
    """Split an impl header into its receiver and optional trait.
    Logic: drops the impl's own leading generic list and any trailing `where` clause,
    then splits on a `for` keyword at angle depth zero; no `for` means an inherent impl.

    @param header_after_impl: the code-view text after the `impl` keyword and before the body `{` or `;`, comments already blanked (str)
    @return: (receiver, trait_or_None) -- bare type names; the trait is None for an inherent impl (tuple)
    """
    header_text = header_after_impl.lstrip()  # the header text being narrowed
    if header_text.startswith("<"):
        depth = 0
        # skip the leading generic parameter list: stop where the angle depth returns to zero
        for position in range(len(header_text)):
            depth = _rs_angle_step(header_text, position, depth)
            if depth == 0:
                header_text = header_text[position + 1:]
                break
    header_text = _rs_cut_before_where(header_text)
    depth = 0
    for_start = for_end = -1  # for_start/for_end: start and end offsets of the split `for`; -1 when absent
    i = 0
    text_end = len(header_text)
    while i < text_end:
        # arrow-aware depth: a bound's `-> Target<T>` must not close the outer generic list early
        depth = _rs_angle_step(header_text, i, depth)
        if depth == 0:
            # `for` may follow a newline rather than a space, so match by word boundary
            for_match = _RS_FOR_KW_RX.match(header_text, i)  # the `for` match at this offset, or None
            if for_match:
                for_start, for_end = for_match.start(), for_match.end()
                break
        i += 1
    if for_start == -1:
        # inherent impl: the whole remainder is the receiver
        return _rs_owner_of(header_text), None
    # `impl Trait for Receiver`: text after `for` is the receiver, text before it the trait
    return _rs_owner_of(header_text[for_end:]), _rs_owner_of(header_text[:for_start])


def _rs_count_entries(body_view, *, count_angle=True):
    """Count the top-level comma-separated entries of a struct, union or enum body.
    Logic: tracks bracket depth and splits on commas at depth zero, so a field type or
    a tuple variant payload never splits on its own comma; a trailing comma adds nothing.

    @param body_view: the code-view text inside the braces, braces excluded (str)
    @param count_angle: whether `<`/`>` count as brackets; False for an enum body (bool)
    @return: the number of non-empty entries (int)
    """
    depth = 0
    # an enum discriminant is a const expression and `1 << 0` has `<` with no closing `>`,
    # which would leave the depth inflated and swallow later commas, so enums skip angles
    openers = "([{<" if count_angle else "([{"
    closers = ")]}>" if count_angle else ")]}"
    entries = []   # finished entry texts
    current = []   # characters of the entry being read
    for character in body_view:
        if character in openers:
            depth += 1
        elif character in closers:
            depth = max(0, depth - 1)
        if character == "," and depth == 0:
            # a top-level comma closes the current entry
            entries.append("".join(current))
            current = []
        else:
            current.append(character)
    entries.append("".join(current))
    # count entries holding more than whitespace (drops the empty one after a trailing comma)
    return sum(1 for entry in entries if entry.strip())


def _rs_is_doc_line(stripped_line):
    """Return whether a stripped line is a genuine `///` doc-comment line.

    @param stripped_line: one source line with surrounding whitespace removed (str)
    @return: True for exactly three slashes; False for `////` or longer, which is a rule-style comment (bool)
    """
    # starts with `///` but not `////`
    return stripped_line.startswith("///") and not stripped_line.startswith("////")


def _rs_doc(raw_text, item_start):
    """Return the doc comment bound to an item.
    Logic: collects the contiguous `///` block directly above the item; when there is
    none, falls back to a `/** */` block via the shared `_doc_above_block`.

    @param raw_text: the original source text (str)
    @param item_start: the offset of the item's first attribute, or of its keyword when it has none (int)
    @return: the doc's first sentence, or whatever `_doc_above_block` returns when no `///` block exists (str)
    """
    # every line before the item's own line (the last split piece is the item's partial line)
    before_lines = raw_text[:item_start].split("\n")[:-1]
    i = len(before_lines) - 1  # i: index of the line being tested, walking upward
    collected = []
    while i >= 0 and _rs_is_doc_line(before_lines[i].strip()):
        # drop the three slashes and surrounding space from each doc line
        collected.append(before_lines[i].strip()[3:].strip())
        i -= 1
    if collected:
        # lines were gathered bottom-up; restore source order
        collected.reverse()
        return _first_sentence(" ".join(collected))
    return _doc_above_block(raw_text, item_start, markers=("/**", "*/"))


def _rs_emit(rows, dupes, row, enclosing_gates, held, own_gates=None):
    """Append a row, or fold it into an earlier same-key row when cfg gates differ.
    Logic: builds the key (receiver, trait, name, kind); on a repeat where either site
    carries a cfg gate, merges the gates into the earlier row and counts the fold;
    otherwise appends the row as new.

    @param rows: the output row list, appended to (list)
    @param dupes: key -> (row, gate list) for rows already minted in this scope; shared across sibling impl blocks, updated here (dict)
    @param row: the new row; `gates` is added only when a cfg gate exists, never as an empty list (dict)
    @param enclosing_gates: the cfg gates inherited from enclosing scopes (list)
    @param held: the held-count dict; `rs_cfg_gated_duplicate_merged` is incremented on a fold (dict)
    @param own_gates: this item's own cfg attributes, or None (list)
    @return: None
    """
    # the site's full gate list: its own gates, then its own enclosing chain
    site_gates = list(own_gates or ()) + list(enclosing_gates)
    # receiver/trait are in the key: same-named methods of different receivers, or of
    # different traits on one receiver (`Display::fmt` vs `Debug::fmt`), never fold
    key = (row.get("receiver"), row.get("trait"), row["name"], row["kind"])
    existing = dupes.get(key)  # existing: (row, gates) already minted for this key, or None
    if existing is not None:
        existing_row, existing_gates = existing
        # fold only when a gate exists on either site: a `#[cfg(unix)]`/`#[cfg(windows)]`
        # pair is one declaration; two ungated twins (a `macro_rules!` redefinition) stay separate
        if site_gates or existing_gates:
            held["rs_cfg_gated_duplicate_merged"] += 1
            # each site contributes its own full chain, since sibling impls carry different chains
            existing_gates.extend(site_gates)
            existing_row["gates"] = list(existing_gates)
            return
    if site_gates:
        row["gates"] = site_gates
    rows.append(row)
    dupes[key] = (row, site_gates)


def _rs_parse_macro(view, raw, item_start, kw_pos, name_pos, macro_export, held):
    """Parse a `macro_rules!` definition into a row without walking its body.
    Logic: reads the name, finds the body by bracket matching, counts item keywords
    inside it as held, and builds the row.

    @param view: the code-view text (str)
    @param raw: the original source text (str)
    @param item_start: the offset of the item's first attribute or keyword, used for the doc lookup (int)
    @param kw_pos: the offset where `macro_rules!` itself starts, the row's declaration position and line (int)
    @param name_pos: the offset right after the `!`, where the macro's name begins (int)
    @param macro_export: whether `#[macro_export]` was present; makes the row "pub" (bool)
    @param held: the held-count dict; `rs_name_refused` and `rs_macro_body_held` are incremented (dict)
    @return: (row_or_None, item_end) -- the row (None when the name or opener is unreadable) and the offset where scanning resumes (tuple)
    """
    name_pos = _rs_skip_ws(view, name_pos)
    name, name_end = _rs_read_name(view, name_pos)
    if name is None:
        held["rs_name_refused"] += 1
        return None, kw_pos + 1
    open_pos = _rs_skip_ws(view, name_end)  # open_pos: offset of the body's opening bracket
    if open_pos >= len(view) or view[open_pos] not in "{([":
        held["rs_name_refused"] += 1
        return None, name_end
    close = _rs_match_close(view, open_pos)
    item_end = close
    if view[open_pos] != "{":
        # a `(...)` or `[...]` body is followed by a terminating `;`; consume it too
        semi = _rs_skip_ws(view, close)
        if semi < len(view) and view[semi] == ";":
            item_end = semi + 1
    # item keywords between the body's brackets are held, never drawn
    held["rs_macro_body_held"] += len(
        _RS_MACRO_BODY_ITEM_RX.findall(view[open_pos + 1:close - 1]))
    row = {
        "name": name,
        "kind": "macro",
        # signature: from `macro_rules!` through the name
        "signature": raw[kw_pos:name_end].strip(),
        # 1-based line: newlines before the keyword, plus one
        "line": raw.count("\n", 0, kw_pos) + 1,
        "doc": _rs_doc(raw, item_start),
        "visibility": "pub" if macro_export else "private",
    }
    return row, item_end


def _rs_count_body_items(view, raw, start, end):
    """Count the items declared inside a fn body, at any block depth.
    Logic: walks the span and, at each statement start, steps over attributes,
    visibility and modifiers, then counts an item keyword or a `macro_rules!` found there.

    @param view: the code-view text (str)
    @param raw: the original source text (str)
    @param start: the offset where the body span begins (int)
    @param end: the offset where the body span ends, exclusive (int)
    @return: the number of items found (int)
    """
    count = 0
    # prev: the previous non-space character; starts as `{` so the body's own start is a statement start
    prev = "{"
    i = start
    while i < end:
        character = view[i]
        if character.isspace():
            i += 1
            continue
        # only statement starts are tried, so a lifetime (`&'static str`), a `fn(u32)`
        # pointer type or an `impl Trait` bound never counts
        if prev in "{};":
            _attrs, _export, after_attributes = _rs_collect_attrs(view, raw, i, end)
            _vis, after_visibility = _rs_collect_vis(view, after_attributes)
            keyword_position = _rs_skip_modifiers(view, after_visibility)
            macro_rules_match = _RS_MACRO_RULES_RX.match(view, keyword_position)  # a `macro_rules!` match, or None
            if macro_rules_match:
                count += 1
                # a throwaway Counter absorbs the parser's held counts; only the end offset is used
                _row, item_end = _rs_parse_macro(
                    view, raw, i, keyword_position, macro_rules_match.end(), False, Counter())
                # skip the macro's body whole, so items spelled inside its text never count
                i = max(item_end, i + 1)
                prev = "}"
                continue
            keyword_match = _RS_KW_RX.match(view, keyword_position)  # an item-keyword match, or None
            if keyword_match:
                if keyword_match.group(1) == "impl":
                    # `impl` has no name of its own, so the keyword alone counts
                    count += 1
                else:
                    # `union` and `type` are contextual keywords, legal as ordinary identifiers
                    # (`union.push(1);`, `type_of(x);`), so count only when a name follows
                    name, _ = _rs_read_name(view, _rs_skip_ws(view, keyword_match.end()))
                    if name is not None:
                        count += 1
        prev = character
        i += 1
    return count


def _rs_scan_scope(view, raw, start, end, *, enclosing_gates, container,
                   receiver=None, trait_name=None, rows, held, dupes=None):
    """Mint item rows for one scope: module top level, an inline `mod` body, or an `impl`/`trait` body.
    Logic: at each item start reads attributes, visibility and modifiers, then dispatches
    on the item keyword; recurses into `mod`/`impl`/`trait` bodies, and only counts
    inside `fn`/`struct`/`enum`/`union`/macro bodies.

    @param view: the code-view text (str)
    @param raw: the original source text, the source of signatures and docs (str)
    @param start: the offset where the scope's span begins (int)
    @param end: the offset where the scope's span ends, exclusive (int)
    @param enclosing_gates: the inherited cfg chain, nearest enclosing scope's gates first; `mod` and `impl` contribute theirs, `trait` does not (list)
    @param container: "module", "impl" or "trait"; decides how a bare `fn` or `type` item is kinded (str)
    @param receiver: the impl's receiver type name, for methods in an `impl` (str)
    @param trait_name: the trait name, for methods of a trait body or a trait impl (str)
    @param rows: the output row list shared by every scope of the scan, appended to (list)
    @param held: the held-count dict shared by the scan, updated (dict)
    @param dupes: the duplicate-fold table, or None for a fresh one; an `impl` body is handed its caller's table (dict)
    @return: None
    """
    # a nested `mod`/`trait` body is a separate namespace and gets a fresh table; an `impl`
    # body shares its caller's table, because a type's methods may be split across several
    # `impl` blocks (typically one per platform under its own `#[cfg(...)]`) and a
    # same-named method across those blocks must fold like a same-named item in the scope
    if dupes is None:
        dupes = {}
    i = start  # i: the scan cursor
    scan_end = end
    while i < scan_end:
        # comments are blanked to whitespace in the view, so skipping whitespace lands on
        # the item's own first attribute or keyword: the offset its doc comment sits above
        while i < scan_end and view[i].isspace():
            i += 1
        if i >= scan_end:
            break
        item_start = i
        attrs, macro_export, after_attributes = _rs_collect_attrs(view, raw, i, scan_end)
        # keep only the `#[cfg(...)]` attributes: they are the gates
        cfg_gates = [attribute for attribute in attrs if _RS_CFG_ATTR_RX.match(attribute)]
        visibility_text, after_visibility = _rs_collect_vis(view, after_attributes)
        keyword_position = _rs_skip_modifiers(view, after_visibility)  # the offset of the item keyword (or what stands in its place)
        if keyword_position >= scan_end:
            break
        macro_rules_match = _RS_MACRO_RULES_RX.match(view, keyword_position)  # a `macro_rules!` match, or None
        if macro_rules_match:
            row, item_end = _rs_parse_macro(
                view, raw, item_start, keyword_position, macro_rules_match.end(), macro_export, held)
            # always advance at least one character, so a failed parse cannot loop forever
            i = item_end if item_end > item_start else item_start + 1
            if row is not None:
                _rs_emit(rows, dupes, row, enclosing_gates, held,
                        own_gates=cfg_gates)
            continue
        macro_def_match = _RS_MACRO_DEF2_RX.match(view, keyword_position)  # a macros-2.0 `macro` match, or None
        if macro_def_match:
            # macros-2.0 `macro name(...) { ... }` / `macro name { ... }` definition:
            # skipped whole like an invocation below; no row is minted for it, and the
            # items its body declares are held, never drawn
            j = _rs_skip_ws(view, macro_def_match.end())
            _def_name, j = _rs_read_name(view, j)
            j = _rs_skip_ws(view, j)
            if j < scan_end and view[j] == "(":
                # step over the parameter list to the body
                j = _rs_skip_ws(view, _rs_match_close(view, j))
            if j < scan_end and view[j] == "{":
                close = _rs_match_close(view, j)
                # item keywords between the body's braces are held
                held["rs_macro_body_held"] += len(
                    _RS_MACRO_BODY_ITEM_RX.findall(view[j + 1:close - 1]))
                item_end = close
            else:
                item_end = j
            i = item_end if item_end > item_start else item_start + 1
            continue
        macro_invoke_match = _RS_MACRO_INVOKE_RX.match(view, keyword_position)  # a macro-invocation head match, or None
        if macro_invoke_match and macro_invoke_match.end() < scan_end and view[macro_invoke_match.end()] in "{([":
            # an item-position macro INVOCATION (`name!(...)`, `name!{...}`, `name![...]`,
            # possibly path-qualified) is skipped whole, like a `macro_rules!` body: its
            # expansion is not seen, so an item written inside it (a test harness
            # macro's `fn`, `cfg_if!`'s branches) is held, never drawn or merged as
            # real top-level code
            open_pos = macro_invoke_match.end()
            close = _rs_match_close(view, open_pos)
            item_end = close
            if view[open_pos] != "{":
                # a `(...)` or `[...]` invocation is terminated by `;`; consume it too
                semi = _rs_skip_ws(view, close)
                if semi < scan_end and view[semi] == ";":
                    item_end = semi + 1
            # item keywords between the body's brackets are held
            held["rs_macro_body_held"] += len(
                _RS_MACRO_BODY_ITEM_RX.findall(view[open_pos + 1:close - 1]))
            i = item_end if item_end > item_start else item_start + 1
            continue
        keyword_match = _RS_KW_RX.match(view, keyword_position)  # the item-keyword match, or None
        if not keyword_match:
            # not an item: step one character and retry from the next offset
            i = item_start + 1
            continue
        keyword = keyword_match.group(1)
        header_start = keyword_match.start()
        visibility = visibility_text if visibility_text else "private"  # the item's visibility, "private" when no `pub`

        if keyword == "impl":
            # an impl header starts with a generic list (`impl<T> ...`) or the target type
            # directly, never a bare name at a fixed offset, so its end is located from the
            # keyword and the generic name-read step below is bypassed
            is_brace, header_end = _rs_find_header_end(view, keyword_match.end(), scan_end)
            if is_brace is None:
                i = _rs_hold_unterminated(view, header_start, scan_end, held)
                continue
            if is_brace:
                body_start = header_end
                body_end = _rs_match_close(view, header_end)
                i = body_end
                # the CODE VIEW slice, not raw text: a comment inside the header
                # (`impl Foo // used for bar\n{ ... }`) is already blanked there, so a
                # `for` inside one cannot be mistaken for the trait/receiver split;
                # every non-comment byte is unchanged between the two views
                code_header_text = view[header_start:header_end]
                # receiver_name: the impl's receiver type; trait_name_of_impl: its trait, or None
                receiver_name, trait_name_of_impl = _rs_parse_impl_header(
                    code_header_text[len("impl"):])
                # the impl's own cfg gates join its methods' chain, ahead of the
                # enclosing scopes' gates (a `mod` builds `child_gates` the same way)
                impl_gates = cfg_gates + enclosing_gates
                # scan the body between its braces, sharing this scope's dupes table
                _rs_scan_scope(view, raw, body_start + 1, body_end - 1,
                               enclosing_gates=impl_gates,
                               container="impl", receiver=receiver_name,
                               trait_name=trait_name_of_impl, rows=rows, held=held,
                               dupes=dupes)
            else:
                i = min(header_end + 1, scan_end)
            continue

        name_pos = _rs_skip_ws(view, keyword_match.end())
        if keyword == "static":
            # `mut` is a `static` modifier (`static mut X`), never the static's name; it
            # follows the keyword already matched, so it is skipped here and not in
            # _rs_skip_modifiers
            mut_match = re.match(r"mut\b", view[name_pos:])  # a `mut` match at the name position, or None
            if mut_match:
                name_pos = _rs_skip_ws(view, name_pos + mut_match.end())
        name, name_end = _rs_read_name(view, name_pos)
        if name is None:
            held["rs_name_refused"] += 1
            i = keyword_match.end()
            continue
        if keyword == "const" and name == "_":
            # `const _: T = ...;` is Rust's anonymous const (a trait-impl assertion run
            # for its side effect); "_" names nothing a caller can refer to, so it is
            # refused rather than minted as a row named "_"
            is_brace, header_end = _rs_find_header_end(view, name_end, scan_end)
            if is_brace is None:
                i = _rs_hold_unterminated(view, header_start, scan_end, held)
                continue
            # a braced initialiser ends at its closer, a `;` item one past the `;`
            item_end = (_rs_match_close(view, header_end) if is_brace
                       else min(header_end + 1, scan_end))
            held["rs_name_refused"] += 1
            i = item_end if item_end > item_start else item_start + 1
            continue
        is_brace, header_end = _rs_find_header_end(view, name_end, scan_end)
        if is_brace is None:
            i = _rs_hold_unterminated(view, header_start, scan_end, held)
            continue
        if is_brace:
            body_start = header_end
            body_end = _rs_match_close(view, header_end)
            item_end = body_end
        else:
            body_start = body_end = None
            item_end = min(header_end + 1, scan_end)
        # signature text comes from RAW, from the keyword to the header end
        header_text = raw[header_start:header_end]
        doc = _rs_doc(raw, item_start)
        # 1-based line of the keyword
        line = raw.count("\n", 0, header_start) + 1

        if keyword == "mod":
            i = item_end
            row = {"name": name, "kind": "mod",
                   "signature": header_text.strip(), "line": line,
                   "doc": doc, "visibility": visibility}
            _rs_emit(rows, dupes, row, enclosing_gates, held, own_gates=cfg_gates)
            if is_brace:
                # the mod's own gates join the chain its children inherit
                child_gates = cfg_gates + enclosing_gates
                _rs_scan_scope(view, raw, body_start + 1, body_end - 1,
                               enclosing_gates=child_gates, container="module",
                               rows=rows, held=held)
            continue

        if keyword == "fn":
            i = item_end
            # the kind is "method" inside a trait or impl, "fn" at module level
            if container == "trait":
                row = {"name": name, "kind": "method", "trait": trait_name,
                       "signature": header_text.strip(), "line": line,
                       "doc": doc, "visibility": visibility}
            elif container == "impl":
                row = {"name": name, "kind": "method", "receiver": receiver,
                       "signature": header_text.strip(), "line": line,
                       "doc": doc, "visibility": visibility}
                # a trait impl's methods carry the trait name as well as the receiver
                if trait_name:
                    row["trait"] = trait_name
            else:
                row = {"name": name, "kind": "fn",
                       "signature": header_text.strip(), "line": line,
                       "doc": doc, "visibility": visibility}
            _rs_emit(rows, dupes, row, enclosing_gates, held, own_gates=cfg_gates)
            if is_brace:
                # items inside the fn body are held, never drawn
                held["rs_nested_item_held"] += _rs_count_body_items(
                    view, raw, body_start + 1, body_end - 1)
            continue

        if keyword in ("struct", "union"):
            i = item_end
            if is_brace:
                # fields between the braces are held, never drawn
                held["rs_fields_held"] += _rs_count_entries(
                    view[body_start + 1:body_end - 1])
            row = {"name": name, "kind": keyword, "signature": header_text.strip(),
                   "line": line, "doc": doc, "visibility": visibility}
            _rs_emit(rows, dupes, row, enclosing_gates, held, own_gates=cfg_gates)
            continue

        if keyword == "enum":
            i = item_end
            # variant count between the braces (angle tracking off: see _rs_count_entries); 0 for a bodyless enum
            variants = (_rs_count_entries(view[body_start + 1:body_end - 1],
                                          count_angle=False)
                       if is_brace else 0)
            held["rs_enum_variant_held"] += variants
            row = {"name": name, "kind": "enum", "signature": header_text.strip(),
                   "line": line, "doc": doc, "visibility": visibility,
                   "variants_held": variants}
            _rs_emit(rows, dupes, row, enclosing_gates, held, own_gates=cfg_gates)
            continue

        if keyword == "trait":
            i = item_end
            row = {"name": name, "kind": "trait", "signature": header_text.strip(),
                   "line": line, "doc": doc, "visibility": visibility}
            _rs_emit(rows, dupes, row, enclosing_gates, held, own_gates=cfg_gates)
            if is_brace:
                # a trait's own cfg is not inherited by its methods, so the chain passes unchanged
                _rs_scan_scope(view, raw, body_start + 1, body_end - 1,
                               enclosing_gates=enclosing_gates,
                               container="trait", trait_name=name,
                               rows=rows, held=held)
            continue

        if keyword == "type":
            i = item_end
            if container in ("impl", "trait"):
                # an associated type is held under the same counter as a struct's named
                # fields, never drawn as its own row: the symbol-tier tokens carry no
                # slot of their own for it
                held["rs_fields_held"] += 1
                continue
            row = {"name": name, "kind": "type", "signature": header_text.strip(),
                   "line": line, "doc": doc, "visibility": visibility}
            _rs_emit(rows, dupes, row, enclosing_gates, held, own_gates=cfg_gates)
            continue

        # keyword in ("const", "static") -- module/mod scope and impl-associated;
        # drawn under their own kind either way, never widened with a
        # receiver/trait key (those are method-row-only).
        i = item_end
        row = {"name": name, "kind": keyword, "signature": header_text.strip(),
               "line": line, "doc": doc, "visibility": visibility}
        _rs_emit(rows, dupes, row, enclosing_gates, held, own_gates=cfg_gates)


def extract_rust_symbols(raw_text: str) -> list:
    """Extract the symbol rows of one Rust source file.
    Logic: blanks comments and string bodies into the code view, scans the module scope,
    sorts the rows, and adds this file's held counts into RS_HELD_COUNTS.

    @param raw_text: the file's source text (str)
    @return: the item rows sorted by (line, name); updates the module-level RS_HELD_COUNTS as a side effect (list)
    """
    # the code view: Rust's string forms are declared to be kept for the
    # comments-only view, and _blank_lang blanks them here like any string
    view = _blank_lang(raw_text, "rs")
    # one zero-initialised count per token this extractor computes
    held = {token: 0 for token in RS_HELD_TOKENS}
    rows = []
    _rs_scan_scope(view, raw_text, 0, len(view), enclosing_gates=[],
                   container="module", rows=rows, held=held)
    # order by line, ties by name
    rows.sort(key=lambda r: (r["line"], r["name"]))
    RS_HELD_COUNTS.update(held)
    return rows


_EXTRACTORS = {
    "jsp": extract_jsp_symbols,
    "java": extract_java_symbols,
    "js": extract_js_symbols,
    "py": extract_python_symbols,
    "sh": extract_shell_symbols,
    "sql": extract_sql_symbols,
    "c": extract_c_symbols,
    "rb": extract_ruby_symbols,
    # Each entry pairs with the LangSpec that names it. This dict is a bare
    # bracket lookup with no fallback, so a declaration without its entry
    # here is a KeyError on any pipeline scan -- the two are one atomic
    # unit, and tests/test_langs_declaration.py asserts the correspondence
    # in BOTH directions so neither half can rot alone.
    "cpp": extract_cpp_symbols,
    # The same pairing for the "swift" LangSpec.
    "swift": extract_swift_symbols,
    # The same pairing for the "go" LangSpec.
    "go": extract_go_symbols,
    # The same pairing for the "rs" LangSpec.
    "rs": extract_rust_symbols,
}


def symbols_for_text(ext: str, text: str, *, is_dts: bool = False,
                     lang: str | None = None) -> list:
    # Same per-file override as the blankers. Without it, flipping a
    # header's tag in the artifact row would change a LABEL and nothing else
    # -- this dispatch would still run the C grammar over it.
    lang = lang or lang_for_ext(ext)
    if lang is None:
        return []
    if lang == "js":
        return extract_js_symbols(text, is_dts=is_dts)
    return _EXTRACTORS[lang](text)


def disambiguated_ids(symbols_sorted: list) -> list:
    """symbols_sorted is ALREADY sorted by (line, name). Returns the
    ~N-suffixed display/id name for each entry in that same order,
    stably."""
    seen = {}
    out = []
    for s in symbols_sorted:
        n = s["name"]
        seen[n] = seen.get(n, 0) + 1
        out.append(n if seen[n] == 1 else f"{n}~{seen[n]}")
    return out


# ===========================================================================
# Glob matching. fnmatch has NO "**" semantics at all --
# its "*" already matches "/" indiscriminately, so "**/*.jsp" behaves
# exactly like "*.jsp" under fnmatch, which happens to match a NESTED
# path but requires at least one "/" in the LITERAL pattern text before
# the final segment, and so silently fails every REPO-ROOT file (no "/"
# for the pattern's own "/" to align against). fnmatch is also case-
# INSENSITIVE on Windows (it normcases both sides). Neither property is
# acceptable for families[].match / routes[].match / asset_exclude, so
# this engine never calls fnmatch for those -- a small, OWN glob-to-regex
# translator instead, deliberately not PurePosixPath.full_match (Python
# 3.13+ only; this project's CI runs 3.11).
# ===========================================================================

_GLOB_CACHE: dict = {}


def _glob_translate(pattern: str) -> str:
    """glob -> regex source, real ** semantics:
    - "**/"  matches zero or more whole path segments (so "**/*.jsp"
      matches a repo-root "index.jsp" AND "a/b/index.jsp").
    - a bare "**" (not followed by "/") matches anything, including "/".
    - "*" matches any run of characters EXCEPT "/".
    - "?" matches exactly one character except "/".
    - "[...]"/"[!...]" are a character class, "!" negates like fnmatch.
    Every other character is matched literally (re.escape)."""
    i, n = 0, len(pattern)
    out = []
    while i < n:
        c = pattern[i]
        if c == "*":
            if pattern[i:i + 2] == "**":
                if i + 2 < n and pattern[i + 2] == "/":
                    out.append("(?:[^/]+/)*")
                    i += 3
                else:
                    out.append(".*")
                    i += 2
            else:
                out.append("[^/]*")
                i += 1
        elif c == "?":
            out.append("[^/]")
            i += 1
        elif c == "[":
            j = i + 1
            if j < n and pattern[j] in "!^":
                j += 1
            if j < n and pattern[j] == "]":
                j += 1
            while j < n and pattern[j] != "]":
                j += 1
            if j >= n:
                out.append(re.escape(c))
                i += 1
            else:
                frag = pattern[i + 1:j]
                if frag.startswith("!"):
                    frag = "^" + frag[1:]
                out.append("[" + frag.replace("\\", "\\\\") + "]")
                i = j + 1
        else:
            out.append(re.escape(c))
            i += 1
    return "(?s:" + "".join(out) + ")\\Z"


def glob_match(path: str, pattern: str) -> bool:
    """CASE-SENSITIVE by construction (never fnmatch/fnmatchcase's own
    normcase-on-Windows behavior), with real ** semantics. Compiled
    patterns are cached -- config patterns are static for a whole scan."""
    rx = _GLOB_CACHE.get(pattern)
    if rx is None:
        rx = re.compile(_glob_translate(pattern))
        _GLOB_CACHE[pattern] = rx
    return rx.match(path) is not None


# ===========================================================================
# Family / group classification
# ===========================================================================

def classify_family(rel_path: str, families_cfg: list) -> str | None:
    """Ordered, first-match-wins. An empty config classifies nothing --
    'the engine ships no family names' (config-not-code, config.py:1-3)."""
    for fam in families_cfg or []:
        for pattern in fam["match"]:
            if glob_match(rel_path, pattern):
                return fam["name"]
    return None


def classify_group(rel_path: str, groups_cfg: dict, webroot: str = ".") -> str:
    """The group is computed from the WEBROOT-RELATIVE path
    (_webroot_relative_path -- the same webroot join derive_route's {path}
    and classify_routedness's URL use), not the full manifest path. For a
    webroot-scoped scan the id and the group therefore live in the same
    client space: a page "atlas.jsp" under webroot "webapp" (the
    fully-consumed prefix "webapp/atlas.jsp", parent "webapp") collapses
    to "(root)" the way your own top-level pages do, and collapse_depth
    spends its levels on your OWN dirname structure, never on the webroot
    segment itself. A file OUTSIDE the declared webroot has no
    webroot-relative form (_webroot_relative_path's own fallback) and is
    grouped by its full path; its id is unstripped too, so engine space
    and client space agree for it. Webroot "." groups by the full path."""
    depth = (groups_cfg or {}).get("collapse_depth", 3)
    overrides = (groups_cfg or {}).get("overrides") or {}
    grouped_path = _webroot_relative_path(rel_path, webroot)
    parent = str(Path(grouped_path).parent).replace("\\", "/")
    if parent in (".", ""):
        return "(root)"
    # LONGEST-PREFIX-WINS, independent of
    # declaration order -- a dict's iteration order is insertion order,
    # not specificity; without this, a SHORTER prefix (less specific)
    # could shadow a LONGER, more specific one merely because
    # it happened to be written first in your own YAML/JSON.
    matching = [(prefix, override_depth) for prefix, override_depth
               in overrides.items()
               if (parent + "/").startswith(prefix.rstrip("/") + "/")]
    if matching:
        matching.sort(key=lambda pd: -len(pd[0]))
        depth = matching[0][1]
    parts = parent.split("/")
    return "/".join(parts[:depth])


# ===========================================================================
# Additions to the file row: dominant prefix, header desc, access
# gate, route.
# ===========================================================================

_PREFIX_RX = re.compile(r"^([a-z]{2,4})(?=[A-Z0-9])")


def dominant_prefix(names: list) -> str:
    """The per-file symbol-name prefix discipline: the leading 2-4
    lowercase letters before an uppercase or digit, most common, kept only
    when it appears at least twice AND covers at least half the file's
    names."""
    counts = Counter()
    for n in names:
        m = _PREFIX_RX.match(n)
        if m:
            counts[m.group(1)] += 1
    if not counts:
        return ""
    prefix, cnt = counts.most_common(1)[0]
    if cnt >= 2 and cnt * 2 >= len(names):
        return prefix
    return ""


_DESC_LEADING_DECORATION_RX = re.compile(r"^[\s*=~-]+")

#: How much of a file the description reader looks at.
DESC_HEAD_CHARS = 4000


@dataclass(frozen=True)
class DescBlock:
    """A delimited description block, taken as the first match anywhere in the head."""
    pattern: re.Pattern


@dataclass(frozen=True)
class DescLineRun:
    """The first run of lines opening with one marker, inside a window of lines.
    Logic: lines before the run starts are passed over, a line opening with a
    skipped prefix is passed over anywhere, and the first other line after the
    run has started ends it.
    """
    marker: str
    window: int
    skip: tuple = ()


@dataclass(frozen=True)
class DescLeadingComment:
    """The first comment before any code that is not a licence header.
    Logic: walks the head from the top past blank and preamble lines, reading
    one comment shape at a time -- a block from opener to closer, or a run of
    lines opening with the same marker -- and stops at the first line that is
    none of these. A shape matching the licence pattern is passed over.
    """
    line_markers: tuple = ()
    blocks: tuple = ()
    preamble: tuple = ()


#: A comment carrying any of these words is a licence header, never a description.
_LICENCE_RX = re.compile(r"\b(copyright|spdx|all rights reserved)\b", re.I)


def _line_marker(stripped, markers):
    """Return the longest line marker the stripped line opens with.

    @param stripped: one line with surrounding whitespace removed (str)
    @param markers: the language's line markers (tuple of str)
    @return: the marker, or None when the line opens with none (str or None)
    """
    opening = [marker for marker in markers if stripped.startswith(marker)]
    return max(opening, key=len) if opening else None


def _block_text(lines, start, opener, closer):
    """Return a block comment's inner text and the index of the line after it.
    Logic: the opener is cut from the first line and the closer from the line
    that holds it; each line loses one starred margin.

    @param lines: the head's lines (list of str)
    @param start: the index of the line holding the opener (int)
    @param opener: the block's opening delimiter (str)
    @param closer: the block's closing delimiter (str)
    @return: the inner text and the next line's index, or None when the block never closes (tuple or None)
    """
    first = lines[start].strip()[len(opener):]
    inner = []
    for index in range(start, len(lines)):
        text = first if index == start else lines[index].strip()
        if closer in text:
            inner.append(text[:text.index(closer)])
            # each line loses its starred margin and the whitespace around it
            return " ".join(part.lstrip("*").strip() for part in inner), index + 1
        inner.append(text)
    return None


def _match_leading_comment(shape, head):
    """Return the first non-licence comment's text before the file's code begins.

    @param shape: the language's leading-comment convention (DescLeadingComment)
    @param head: the opening characters of the file (str)
    @return: the comment's text, or None when no description precedes the code (str or None)
    """
    # longest opener first, so "/**" is cut whole and never read as "/*" then "*"
    blocks = sorted(shape.blocks, key=lambda pair: -len(pair[0]))
    lines = head.split("\n")
    index = 0
    while index < len(lines):
        stripped = lines[index].strip()
        if not stripped or stripped.lower().startswith(shape.preamble):
            index += 1
            continue
        block = next((pair for pair in blocks if stripped.startswith(pair[0])), None)
        marker = _line_marker(stripped, shape.line_markers)
        if block:
            closed = _block_text(lines, index, *block)
            if closed is None:
                return None
            text, index = closed
        elif marker:
            run = []
            while index < len(lines):
                line = lines[index].strip()
                if _line_marker(line, shape.line_markers) != marker:
                    break
                run.append(line[len(marker):])
                index += 1
            text = " ".join(run)
        else:
            return None
        if text.strip() and not _LICENCE_RX.search(text):
            return text
    return None


def _match_desc_shape(shape, head):
    """Return the raw text one description shape finds in the head.

    @param shape: the shape to look for (DescBlock, DescLineRun or DescLeadingComment)
    @param head: the opening characters of the file (str)
    @return: the matched text, or None when the shape is not there (str or None)
    """
    if isinstance(shape, DescLeadingComment):
        return _match_leading_comment(shape, head)
    if isinstance(shape, DescBlock):
        match = shape.pattern.search(head)
        return match.group(1) if match else None
    lines = []
    for line in head.split("\n")[:shape.window]:
        stripped = line.strip()
        if stripped.startswith(shape.skip):           # an empty skip tuple matches nothing
            continue
        if stripped.startswith(shape.marker):
            lines.append(stripped[len(shape.marker):])
        elif lines:
            break
    return " ".join(lines) if lines else None


_JS_FAMILY_DESC = (DescLineRun("//", 12),
                   DescBlock(re.compile(r"/\*(.*?)\*/", re.S)))

#: The block comments of the C-like languages, `/**` and `/*!` cut whole.
_C_LIKE_BLOCKS = (("/**", "*/"), ("/*!", "*/"), ("/*", "*/"))


def _leading(*line_markers, blocks=_C_LIKE_BLOCKS, preamble=()):
    """Return a convention whose one shape is the language's leading comment.

    @param line_markers: the language's line-comment markers (str)
    @param blocks: its block comments as (opener, closer) pairs (tuple)
    @param preamble: line openings passed over before the comment (tuple of str)
    @return: the convention's shapes (tuple of DescLeadingComment)
    """
    return (DescLeadingComment(line_markers=line_markers, blocks=blocks,
                               preamble=preamble),)


_C_FAMILY_DESC = _leading("///", "//!", "//")
_SLASH_DESC = _leading("//")
_TRIPLE_SLASH_DESC = _leading("///", "//")

#: The description convention of every covered extension: the shapes tried in
#: order, the first one present being the file's description. A plain `/* */`
#: is deliberately not a Java shape -- that single-star form is the common
#: licence header, and only `/**` marks a Java description.
DESC_CONVENTIONS = {
    ".jsp": (DescBlock(re.compile(r"<%--(.*?)--%>", re.S)),),
    ".jspf": (DescBlock(re.compile(r"<%--(.*?)--%>", re.S)),),
    ".java": (DescBlock(re.compile(r"/\*\*(.*?)\*/", re.S)), DescLineRun("//", 12)),
    ".js": _JS_FAMILY_DESC, ".mjs": _JS_FAMILY_DESC, ".cjs": _JS_FAMILY_DESC,
    ".jsx": _JS_FAMILY_DESC, ".ts": _JS_FAMILY_DESC, ".tsx": _JS_FAMILY_DESC,
    ".py": (DescBlock(re.compile(r'"""(.*?)"""', re.S)),
            DescBlock(re.compile(r"'''(.*?)'''", re.S))),
    ".sh": (DescLineRun("#", 14, skip=("#!",)),),
    ".sql": (DescLineRun("--", 14, skip=("#!",)),),
    # The languages read by their LEADING COMMENT: the first comment before
    # any code, a licence header passed over. One rule serves all of them,
    # varying only by syntax.
    ".c": _C_FAMILY_DESC, ".h": _C_FAMILY_DESC, ".cpp": _C_FAMILY_DESC,
    ".cc": _C_FAMILY_DESC, ".hpp": _C_FAMILY_DESC, ".hh": _C_FAMILY_DESC,
    ".cs": _TRIPLE_SLASH_DESC, ".swift": _TRIPLE_SLASH_DESC,
    ".go": _SLASH_DESC, ".kt": _SLASH_DESC, ".kts": _SLASH_DESC,
    ".rs": _leading("//!", "///", "//"),
    ".php": _leading("//", "#", preamble=("<?php",)),
    ".css": _leading(preamble=("@charset",)),
    ".html": _leading(blocks=(("<!--", "-->"),), preamble=("<!doctype",)),
    ".rb": _leading("#", blocks=(("=begin", "=end"),),
                    preamble=("#!", "# frozen_string_literal:", "# encoding:", "# -*-")),
}


def _description(raw_text, ext):
    """Return the description the extension's convention finds, uncut.
    Logic: tries the extension's shapes in order over the head and takes the
    first one present; the text is whitespace-collapsed and stripped of
    leading decoration.

    @param raw_text: the file's readable text (str)
    @param ext: the file's lower-case extension, dot included (str)
    @return: the description, or "" when no shape is present (str)
    """
    head = raw_text[:DESC_HEAD_CHARS]
    raw = ""
    for shape in DESC_CONVENTIONS.get(ext, ()):
        found = _match_desc_shape(shape, head)
        if found is not None:
            raw = found
            break
    raw = re.sub(r"\s+", " ", raw).strip()         # every run of whitespace becomes one space
    return _DESC_LEADING_DECORATION_RX.sub("", raw)


def extract_desc(raw_text: str, ext: str, cap: int = 240) -> str:
    """Return the file's header description as its language's convention reads it.
    Logic: the convention's description, cut at `cap` on a word boundary --
    measured and quoted verbatim, never reduced to a first sentence.

    @param raw_text: the file's decoded text (str)
    @param ext: the file's lower-case extension, dot included (str)
    @param cap: the longest description returned, in characters (int)
    @return: the description, or "" when no shape is present (str)
    """
    return _cut_to_words(_description(raw_text, ext), cap)


def read_leading_words(text, ext, cap=240):
    """Return what the description reader finds at a file's head, as one of three states.
    Logic: an extension with no convention is "unread" -- no reader ran; a
    convention that finds a description with words is "found"; anything else
    is "none", which is only ever a statement about the convention's shapes.

    @param text: the file's readable text, any BOM already removed (str)
    @param ext: the file's lower-case extension, dot included (str)
    @param cap: the longest description returned, in characters (int)
    @return: the state, the words or None, and whether the words were cut (tuple)
    """
    if ext not in DESC_CONVENTIONS:
        return "unread", None, False
    words = _description(text, ext)
    if not words:
        return "none", None, False
    return "found", _cut_to_words(words, cap), len(words) > cap


# ===========================================================================
# The negated-refusal gate pattern: a `contains` rule matches a literal SUBSTRING no
# matter what surrounds it, which is exactly why a plain
# `contains: "isAuthorized(session)"` rule (i) misses an entry-gate
# JSP's `isAuthorized(sess)` (the
# function name is argument-agnostic -- the call is the NAME plus an open
# paren, any argument spelling) and (ii) would mislabel a
# `if (isAuthorized(session)) { ...render an
# EXTRA widget... }` as a gate (a POSITIVE conditional is never a
# gate -- only a NEGATED call whose refusal branch reaches a real refusal
# is). `negated_refusal_present` below is that shape-aware matcher; the
# `negated_call` rule key (config.py's `_validate_access_gates`) puts it in
# the SAME ordered, first-match-wins vocabulary `contains` uses --
# never a parallel mechanism.
#
# Three negation SHAPES, all handled by ONE matcher below:
#   1. Direct:   `if (!isAuthorized(session)) { sendError(404); return; }`
#      (alone, or as one term of a compound condition)
#   2. Grouped:  `if (!keyAuthOk && !(isAuthorized(session) && originOk(request)
#      && csrfOk(request, session))) { ...; return; }`
#      (the whole parenthesized group is
#      negated; the call sits inside it, itself un-negated)
#   3. Via a boolean variable: `boolean authed = altAuthOk(request) ||
#      (isAuthorized(session) && originOk(request) && csrfOk(request,
#      session)); if (!authed) { res.setStatus(403); return; }`
#      -- and the trap case,
#      `boolean ok = isAuthorized(session)
#      && ...; if (!ok) { ...bearer fallback, MAY set ok = true...; }
#      if (!ok) { response.setStatus(403); ...; return; }` -- the FIRST
#      `if (!ok)` does not itself refuse (a passing bearer check inside it
#      flips `ok` back to true), so every `!VAR` occurrence after the
#      assignment is tried, not only the nearest.
#
# A dotted name (e.g. "MessageDigest.isEqual") is matched like any other
# call name: the matcher recognizes a dotted negated-call name the same way
# it recognizes a bare one.
#
# A POSITIVE-GRANT detector (verifying that a PASSING check actually grants
# the claimed access, rather than just detecting the SHAPE of a refusal) is
# outside this gate's scope: the gate answers exactly one question -- who
# can get a non-refusal response -- entry, not full authorization.
# ===========================================================================

# sendError/setStatus are CODE-shaped checks
# (a call name + a status literal) -- matched on the interior-blanked
# (code-only) seam so a STRING merely mentioning "sendError(404)" (log
# prose, a comment-shaped decoy) can never be read as a real marker.
# sendRedirect's login test stays on the string-content-preserving seam
# on purpose -- the "login" text IS the redirect target's real payload
# (a data value, not a call name to protect against).
_SEND_ERROR_STATUS_RX = re.compile(
    r"sendError\s*\(\s*4\d\d|setStatus\s*\(\s*4\d\d")
# 401/403/404 are the
# genuinely ACCESS-DENIED codes ("who is asking"
# decisions) -- 404 is a common deliberate obscurity idiom
# (refuse an unauthorized request as "not found" rather than "forbidden"
# so an attacker cannot even confirm the resource exists).
# The broader 4xx family above also matches 400/405/429/etc -- ordinary
# REQUEST-SHAPE validation (a wrong HTTP method, a malformed parameter)
# that has nothing to do with who is allowed in; THAT exclusion is
# by SHAPE (a negated method-literal comparison), never by status code
# -- see _has_only_benign_unclassifiable_conjuncts.
_ACCESS_DENIED_STATUS_RX = re.compile(
    r"sendError\s*\(\s*40[134]\b|setStatus\s*\(\s*40[134]\b"
    r"|sendError\s*\(\s*(?:[\w.]+\.)?SC_(?:FORBIDDEN|UNAUTHORIZED|NOT_FOUND)\b"
    r"|setStatus\s*\(\s*(?:[\w.]+\.)?SC_(?:FORBIDDEN|UNAUTHORIZED|NOT_FOUND)\b")
_SEND_REDIRECT_LOGIN_RX = re.compile(
    # A SEGMENT/WORD boundary around
    # "login" -- the bare substring form would match "blogin" (a DIFFERENT
    # path segment that merely contains the letters "login").
    r"sendRedirect\s*\([^;]{0,200}\blogin\b", re.I)
# The escalation-only hard-refusal check (_hard_refusal_marker_present)
# needs ANY sendRedirect(, not only one whose target names "login" --
# _SEND_REDIRECT_LOGIN_RX above serves its own, separate
# candidate-detection role.
_ANY_SEND_REDIRECT_RX = re.compile(r"sendRedirect\s*\(")
# A bare `return;` is a refusal ONLY
# when the branch emitted NO content first. The content-emission checks
# match out.print/println/write, response.getWriter()
# .print/println/write, and a JSP expression tag `<%= %>`, which all write to
# the response body -- checked on the interior-blanked (code-only) seam,
# same reasoning as the marker split above (a STRING mentioning
# "out.print(" as log prose must never manufacture a false emission). A
# branch that already printed something, then returns, already gave the
# visitor a non-refusal response body ("who can get a
# non-refusal response" is exactly the question this module answers).
_CONTENT_EMIT_RX = re.compile(
    r"\bout\s*\.\s*(?:print|println|write)\s*\("
    r"|getWriter\s*\(\s*\)\s*\.\s*(?:print|println|write)\s*\("
    r"|<%=")
# JSP template TEXT between scriptlet segments inside the branch
# (`%> ...html... <%`) compiles to an implicit out.write() too -- read
# from the string/template-content-preserving seam (this is real
# template text, not a call name, so string-safety is not the concern
# here; requiring at least one non-whitespace char avoids over-firing on
# ordinary `%>\n<%` formatting whitespace).
_TEMPLATE_TEXT_EMIT_RX = re.compile(r"%>\s*\S.*?<%", re.S)
_BARE_RETURN_RX = re.compile(r"\breturn\s*;")
_IF_RX = re.compile(r"\bif\s*\(")


def _capture_balanced_from(text: str, open_idx: int, open_ch: str,
                           close_ch: str) -> str | None:
    """Like symbols._capture_balanced, generalized to an arbitrary
    (open_ch, close_ch) delimiter pair -- `text[open_idx]` must BE
    open_ch. Returns the matched span including both delimiters, or None
    if the text runs out before the depth returns to zero (the caller
    treats that as "no real construct here", the same fail-soft as
    _capture_balanced)."""
    depth = 0
    for i in range(open_idx, len(text)):
        ch = text[i]
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return text[open_idx:i + 1]
    return None


def _all_if_condition_spans(text: str) -> list:
    """Every
    top-level `if (...)`'s (if_start, cond_start, cond_end) in TEXT,
    computed ONCE per negated_refusal_present call and reused across
    every candidate negation position -- re-running
    _IF_RX.finditer(text) (an O(file size) scan) once PER CANDIDATE
    would cost O(candidates * file size) on a file with several negations."""
    spans = []
    for m in _IF_RX.finditer(text):
        cond_open = m.end() - 1                 # index of the '('
        cond = _capture_balanced_from(text, cond_open, "(", ")")
        if cond is None:
            continue
        spans.append((m.start(), cond_open, cond_open + len(cond)))
    return spans


def _enclosing_if_span(text: str, pos: int, if_spans: list | None = None):
    """(if_start, cond_start, cond_end) of the SMALLEST enclosing
    `if (...)` whose condition span contains `pos`, or None when no such
    if exists. `if_spans`, when given, must be _all_if_condition_spans(text)
    (avoids recomputing it per candidate)."""
    spans = if_spans if if_spans is not None else _all_if_condition_spans(text)
    best = None
    for if_start, cond_start, cond_end in spans:
        if not (cond_start <= pos < cond_end):
            continue
        if best is not None and (cond_end - cond_start) >= (best[2] - best[1]):
            continue
        best = (if_start, cond_start, cond_end)
    return best


def _body_after_condition_span(text: str, cond_end: int):
    """The (start, end) SPAN of the `{ ... }` or bare-statement `...;`
    that follows an if's condition (ending at cond_end), as offsets into
    TEXT. An unbalanced brace or a
    missing `;` resolves to None -- NEVER "the rest of the file" -- a
    truncated/malformed construct sweeping in unrelated LATER code
    (including an unrelated refusal marker) would manufacture a false
    match. TEXT is always the unified
    interior-blanked STRUCTURE seam (never the string-content-
    preserving seam, where a `"}"` inside a string literal would fake a
    real closing brace and truncate the body early); the returned span's
    offsets are valid into any sibling length-preserving text over the
    same source (both seams, and the raw source itself)."""
    j, n = cond_end, len(text)
    while j < n and text[j] in " \t\r\n":
        j += 1
    if j < n and text[j] == "{":
        span = _capture_balanced_from(text, j, "{", "}")   # None if unbalanced
        return (j, j + len(span)) if span is not None else None
    end = text.find(";", cond_end)
    return (cond_end, end + 1) if end != -1 else None      # None if no ';' at all


def _body_after_condition(text: str, cond_end: int) -> str | None:
    """Thin string-returning wrapper over _body_after_condition_span,
    kept for any caller (test or otherwise) that wants the body text
    itself rather than its span."""
    span = _body_after_condition_span(text, cond_end)
    return text[span[0]:span[1]] if span else None


def _bare_return_is_refusal(body_struct: str, body_blanked: str) -> bool:
    """True iff at least one bare
    `return;` in the body has no content emission before it. The
    call-SHAPE emission check (out.print/getWriter().print/<%=) reads
    BODY_STRUCT, the interior-blanked (code-only) seam -- a STRING
    merely mentioning "out.print(" as log prose can never manufacture a
    false emission. The JSP template-text channel
    (`%> ...html... <%`) reads BODY_BLANKED, the string/template-
    content-preserving seam, on purpose -- that IS real template text,
    not a call name; string-safety is not the concern there. Both
    bodies are the SAME span sliced from sibling length-preserving
    texts, so a `return;` position found in one is a valid offset into
    the other."""
    for m in _BARE_RETURN_RX.finditer(body_struct):
        before_struct = body_struct[:m.start()]
        before_blanked = body_blanked[:m.start()]
        if _CONTENT_EMIT_RX.search(before_struct) is not None:
            continue
        if _TEMPLATE_TEXT_EMIT_RX.search(before_blanked) is not None:
            continue
        return True
    return False


def _refusal_marker_present(body_struct: str, body_blanked: str) -> bool:
    """Per-marker seam attribution --
    sendError/setStatus are call-SHAPE checks, matched on the interior-
    blanked (code-only) seam; sendRedirect's login test reads the real
    string content (the redirect target IS a string payload). Both
    bodies are the same span over sibling length-preserving texts (see
    _bare_return_is_refusal)."""
    if _SEND_ERROR_STATUS_RX.search(body_struct):
        return True
    if _SEND_REDIRECT_LOGIN_RX.search(body_blanked):
        return True
    return _bare_return_is_refusal(body_struct, body_blanked)


def _hard_refusal_marker_present(body_struct: str, body_blanked: str,
                                 local_hard_refusal_helpers: frozenset = frozenset()) -> bool:
    """The fail-CLOSED escalation to `unverified` (an entirely-unclassifiable
    refusing gate, never silently dropped to the fail-open default) is
    scoped to a HARD, unambiguous server-side refusal --
    response.sendError/setStatus or a login redirect -- deliberately
    EXCLUDING the bare-return heuristic _refusal_marker_present also
    accepts for the separate purpose of finding entry-gate
    CANDIDATES. A bare `return;` with no prior output is a
    perfectly ordinary defensive guard in client-side JS (`if
    (!window.someGlobal) return;`, `if (!x || !y) return;`) that has
    nothing to do with access control -- escalating those to
    `unverified` would flood the inventory with false
    security findings on ordinary code that is not a security gate
    of any kind.

    The status code itself must
    be 401, 403, or 404 -- the genuinely ACCESS-DENIED codes
    (404 -- a common deliberate obscurity idiom) -- never the broader 4xx family _refusal_marker_present's own
    candidate-detection uses. A plain method/shape guard (`if
    (!"PATCH".equals(request.getMethod())) { sendError(405); return; }`)
    is REQUEST-SHAPE validation, not an access decision, and must never
    escalate -- excluded by SHAPE (a negated method-literal
    comparison), never by status code; see
    _has_only_benign_unclassifiable_conjuncts.

    ANY
    `sendRedirect(` in the refusal branch of a negated condition is a
    hard refusal, not only one whose target contains
    "login" -- _SEND_REDIRECT_LOGIN_RX's own narrower "login" match
    serves its OTHER use
    (_refusal_marker_present's candidate-detection, where the positive-
    branch/else-positive limit fails toward
    public) -- this escalation-only check uses the wider
    _ANY_SEND_REDIRECT_RX instead."""
    if _ACCESS_DENIED_STATUS_RX.search(body_struct):
        return True
    if _ANY_SEND_REDIRECT_RX.search(body_struct):
        return True
    if local_hard_refusal_helpers and _calls_any_of(body_struct, local_hard_refusal_helpers):
        return True
    return _call_with_denied_status_literal_then_return(body_struct)


# A Java method declaration: modifiers, return type, the name (group 1), the parameter list, an optional throws
# list, then "{". The whitespace inside a throws list and before "{" is one run, so a long run of spaces there that
# never reaches "{" fails in linear time.
_METHOD_DECL_RX = re.compile(
    r"\b(?:private|public|protected|static)(?:\s+(?:private|public|protected|static))*"
    r"\s+[\w.<>\[\]]+\s+([A-Za-z_]\w*)\s*\([^)]*\)"
    r"\s*(?:throws\s[\w.,\s]+)?\{")                # whitespace, an optional throws list, then the body's "{"
_DENIED_STATUS_LITERAL_RX = re.compile(r"(?<![A-Za-z0-9_])40[134](?![A-Za-z0-9_])")
_HELPER_CALL_START_RX = re.compile(r"\b([A-Za-z_][\w.]*)\s*\(")


def _locally_declared_hard_refusal_helpers(struct_text: str) -> frozenset:
    """A hard refusal ALSO includes a call to a helper DECLARED IN THE SAME
    UNIT whose OWN body carries a hard-refusal marker (a literal
    sendError/setStatus(40[134]) or sendRedirect() -- the SAME check
    _hard_refusal_marker_present already applies to an inline branch
    body). Reuses the "scan this unit's own method declarations"
    approach (_local_helper_declarations), generalized past its
    boolean-only return type -- a refusal-emitting helper is typically
    `void`. Does NOT itself decide door classification (that stays
    the job for a boolean predicate helper); this is ONLY the
    escalation-side "is this call a hard refusal" question, one level,
    same file only, exactly like every other locally-declared-helper
    check in this module."""
    names = set()
    for m in _METHOD_DECL_RX.finditer(struct_text):
        name = m.group(1)
        body_capture = _capture_balanced_from(struct_text, m.end() - 1, "{", "}")
        if body_capture is None:
            continue
        if (_ACCESS_DENIED_STATUS_RX.search(body_capture)
                or _ANY_SEND_REDIRECT_RX.search(body_capture)):
            names.add(name)
    return frozenset(names)


def _calls_any_of(body_struct: str, names: frozenset) -> bool:
    """True iff BODY_STRUCT calls any of NAMES as a bare function call
    (`\\bNAME\\s*\\(`) -- the call-shape (code-only) seam, same as every
    other call-name match in this module."""
    for name in names:
        if re.search(r"\b" + re.escape(name) + r"\s*\(", body_struct):
            return True
    return False


def _call_with_denied_status_literal_then_return(body_struct: str) -> bool:
    """A call
    in the refusing branch carrying a bare 401/403/404 integer literal
    as one of ITS OWN arguments, immediately followed by `return;`, is
    a hard refusal -- a JSON-refusal idiom,
    `replyWithBody(response, 401, new JSONObject()...);
    return;` / `sendStatus(resp, 403, ...); return;`, where the helper's OWN
    body only ever does `resp.setStatus(status)` (a PARAMETER, never a
    literal -- the helper-body scan can never see this one).
    Scans every call span (balanced parens, so a nested
    `new JSONObject().put(...)` inside the arguments never confuses the
    boundary) on the call-shape (code-only) seam -- string content is
    already blanked there, so a literal 401 found inside can only be
    real code, never string prose."""
    for m in _HELPER_CALL_START_RX.finditer(body_struct):
        open_idx = m.end() - 1
        span = _capture_balanced_from(body_struct, open_idx, "(", ")")
        if span is None:
            continue
        args = span[1:-1]
        if not _DENIED_STATUS_LITERAL_RX.search(args):
            continue
        after = body_struct[open_idx + len(span):]
        if re.match(r"\s*;\s*return\s*;", after):
            return True
    return False


# ---------------------------------------------------------------------------
# The "unit label = entry gate only" rule: a
# negated-refusal counts ONLY when its `if` sits at the unit's TOP LEVEL
# of control flow -- two independent, non-overlapping ways for an `if` to
# fail that test:
#   1. Real AST nesting -- the if itself sits inside another
#      if/for/while/do/try/catch/finally/switch block (the
#      "nested-strict" synthetic case).
#   2. A POSITIVE, non-auth conjunct ANDed into the SAME top-level &&
#      chain as the negated call (e.g.
#      `if ("staff".equals(h.key) && !__allowed && !isAuthorized(...))`
#      -- syntactically flat, but "staff".equals(h.key) scopes the
#      whole check to one branch of a multi-purpose endpoint; not
#      every request to this file reaches it).
# Both existing multi-term shapes (De Morgan's `!a && !(b && c)`, the
# boolean-assignment shapes' single-term `!authed`/`!ok`) pass check 2
# because EVERY one of their top-level conjuncts is itself a negation.
# ---------------------------------------------------------------------------

_CONTROL_BRACE_KEYWORDS = {"if", "for", "while", "switch", "catch"}
_CONTROL_NOPAREN_KEYWORDS = {"try", "finally", "else", "do"}


def _word_before(text: str, end_idx_exclusive: int) -> str:
    """The identifier/keyword ending exactly at end_idx_exclusive (not
    included), scanning backward -- "" if the preceding char isn't a
    word character."""
    start = end_idx_exclusive
    while start > 0 and (text[start - 1].isalnum() or text[start - 1] == "_"):
        start -= 1
    return text[start:end_idx_exclusive]


def _brace_kind_before(text: str, brace_idx: int) -> str:
    """The KEYWORD controlling the '{' at brace_idx -- one of
    if/for/while/switch/catch (paren-preceded) or try/finally/else/do
    (bare-keyword) -- or 'plain' for a method/class/lambda/bare-scoping-
    block brace. This needs the actual keyword, not
    a collapsed 'control'/'plain' pair, so the caller can tell an
    UNCONDITIONALLY-entered try/finally from a CONDITIONALLY-entered
    if/for/while/switch/catch/else/do."""
    j = brace_idx - 1
    while j >= 0 and text[j] in " \t\r\n":
        j -= 1
    if j < 0:
        return "plain"
    if text[j] == ")":
        depth, k = 0, j
        while k >= 0:
            if text[k] == ")":
                depth += 1
            elif text[k] == "(":
                depth -= 1
                if depth == 0:
                    break
            k -= 1
        if k < 0:
            return "plain"
        m = k - 1
        while m >= 0 and text[m] in " \t\r\n":
            m -= 1
        word = _word_before(text, m + 1)
        return word if word in _CONTROL_BRACE_KEYWORDS else "plain"
    word = _word_before(text, j + 1)
    return word if word in _CONTROL_NOPAREN_KEYWORDS else "plain"


# A top-level try{} is UNCONDITIONALLY
# ENTERED once control reaches it -- a negated-refusal gate directly
# inside one (not nested inside any FURTHER if/loop/catch-branch of its
# own) IS the unit's real entry gate. `finally`, by contrast, is only
# reached AFTER its try body has already run (and possibly emitted) --
# a gate there cannot gate ENTRY, so `finally` stays in the
# disqualifying set. `try` alone is deliberately EXCLUDED from the
# disqualifying set below (it still reports its own keyword from
# _brace_kind_before, for any future caller that wants "some control
# construct" vs "plain scoping" -- only the entry-gate NESTING check
# narrows further, here). Every other control keyword (if/for/while/
# switch/catch/else/do/finally) is CONDITIONALLY-or-LATE entered and
# keeps disqualifying.
_CONDITIONAL_CONTROL_KEYWORDS = _CONTROL_BRACE_KEYWORDS | {"else", "do", "finally"}


def _nearest_scope_start(text: str, pos: int) -> int:
    """0 for plain (non-JSP) text,
    or the start offset of POS's nearest enclosing <%! %> DECLARATION
    span BODY for JSP text -- reusing the two-pass JSP blanker's own
    span boundaries (_JSP_CODE_SPAN) rather than re-deriving them. A
    <%! %> declaration compiles into the servlet CLASS body, a distinct
    Java scope from every <% %>/<%= %> scriptlet span, which all
    compile into the SAME _jspService method and therefore share ONE
    top-level nesting count across the whole file -- the canonical JSP
    template-interleaving idiom (`<% if (x) { %>`, some HTML, then a
    later `<% %>` span with the real refusal check and the closing `}`)
    splits one _jspService scope across several scriptlet spans on
    purpose, and a refusal check genuinely nested inside an earlier
    span's if/for/while must still be read as nested. Only a <%! %>
    declaration boundary resets the scan -- an EARLIER scriptlet's
    dangling, legally-unclosed '{' must never leak into a LATER,
    independent declaration block's own nesting count, but it must
    still be visible to a LATER scriptlet span in the same
    _jspService. <%@ %> directives and <%= %> expressions carry no
    scope of their own and are skipped, exactly like a plain scriptlet
    (they fall through to the file-start/prior-declaration scope)."""
    best = 0
    for m in _JSP_CODE_SPAN.finditer(text):
        if m.group(1) != "!":
            continue
        body_start = m.start(2)
        if body_start > pos:
            break
        best = body_start
    return best


def _nested_inside_control_block(text: str, pos: int) -> bool:
    """True iff POS sits inside at least one
    open '{' whose OWN brace was opened by a CONDITIONALLY-entered
    control construct (if/for/while/switch/catch/else/do). A method/
    class/lambda/bare-scoping-block brace never counts; neither does a
    top-level try/finally (unconditionally entered). The scan is
    scoped to POS's nearest enclosing JSP Java span
    (_nearest_scope_start) rather than file position 0 -- see that
    function's own docstring."""
    scope_start = _nearest_scope_start(text, pos)
    stack = []
    for i in range(scope_start, pos):
        c = text[i]
        if c == "{":
            stack.append(_brace_kind_before(text, i))
        elif c == "}" and stack:
            stack.pop()
    return any(k in _CONDITIONAL_CONTROL_KEYWORDS for k in stack)


def _condition_conjuncts(cond_inner: str) -> list:
    """Splits a condition's INNER text (outer parens already stripped) on
    TOP-LEVEL (paren-depth-0) && -- so a De Morgan group's own nested &&
    (inside `!(...)`) is never split out as if it were a sibling term."""
    parts, depth, start = [], 0, 0
    i, n = 0, len(cond_inner)
    while i < n:
        c = cond_inner[i]
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
        elif depth == 0 and c == "&" and cond_inner[i:i + 2] == "&&":
            parts.append(cond_inner[start:i])
            i += 2
            start = i
            continue
        i += 1
    parts.append(cond_inner[start:])
    return [p.strip() for p in parts]


# The canonical null-safe guard idiom --
# `x == null || !call(...)`, either order -- widens a refusal (null OR a
# failed call) rather than narrowing/scoping it, the opposite of what a
# positive && conjunct means. A null-guard
# term is therefore never itself the disqualifying conjunct.
_NULL_GUARD_RX = re.compile(
    r'^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*|\[[^\[\]]*\])*\s*==\s*null$'
    r'|^null\s*==\s*[A-Za-z_]\w*(?:\.[A-Za-z_]\w*|\[[^\[\]]*\])*$')


def _is_null_guard_term(term: str) -> bool:
    return bool(_NULL_GUARD_RX.match(term.strip()))


def _strip_redundant_parens(s: str) -> str:
    """Recursively strips a '(' ')' pair that wraps the WHOLE string --
    never just a coincidentally-matching first/last character (e.g.
    "((!call(...)))" must reduce to "!call(...)", but "(a) && (b)" must
    NOT lose its outer characters -- its first '(' pairs with the ')'
    right after 'a', not with the string's own last character)."""
    s = s.strip()
    while s.startswith("(") and s.endswith(")"):
        capped = _capture_balanced_from(s, 0, "(", ")")
        if capped != s:
            break
        s = s[1:-1].strip()
    return s


def _split_top_level(s: str, op: str) -> list:
    """Splits S on top-level (paren-depth-0) occurrences of OP ('&&' or
    '||') -- the same discipline _condition_conjuncts already applies to
    '&&' alone, generalized so the caller can split on '||' first."""
    parts, depth, start, i, n, width = [], 0, 0, 0, len(s), len(op)
    while i < n:
        c = s[i]
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
        elif depth == 0 and s[i:i + width] == op:
            parts.append(s[start:i])
            i += width
            start = i
            continue
        i += 1
    parts.append(s[start:])
    return [p.strip() for p in parts]


def _is_contains_needle_term(term: str, value_term: str | None,
                             access_gates_cfg: list | None) -> bool:
    """A
    conjunct carrying a configured `contains:` marker (e.g.
    `accessTier(session) < 2`) is itself a gate shape, spelled as a
    directly-refusing POSITIVE comparison rather than a negated call --
    it must never be mistaken for the "scoping conjunct" that check 2
    exists to catch (a positive condition ALONGSIDE real negated auth
    calls that narrows which requests reach them). ACCESS_GATES_CFG is
    optional (None for callers with no config in scope, e.g. a bare
    syntactic probe) -- absent, this exemption simply never fires.
    VALUE_TERM is optional too:
    a needle embedding its OWN string literal (a `session`
    rule, `session.getAttribute("memberSignedIn")`) can only ever match
    against the string-content-preserving sibling text, never the
    call-shape one -- absent, such a needle simply never matches here
    (a safe degrade, not a false exemption)."""
    if not access_gates_cfg:
        return False
    return _match_contains_needle_in_term(term, value_term, access_gates_cfg) is not None


def _and_chain_has_positive_conjunct(term: str, value_term: str | None = None,
                                     access_gates_cfg: list | None = None,
                                     in_or_branch: bool = False) -> bool:
    """The check 2 rule, applied to one TERM (which may itself
    be a top-level && chain), after its own redundant paren layers are
    stripped: True iff any && conjunct is not itself a negation (and,
    per the contains-needle rule, not itself a configured contains: marker term).

    The split is computed ONCE on TERM (the call-safe,
    interior-blanked seam) via _split_top_level_spans -- the SAME
    offset-returning helper _term_pairs uses elsewhere in this
    module. VALUE_TERM is NEVER independently re-split with its own
    _condition_conjuncts call: a string literal
    containing a literal "&&" (`!"a&&b".equals(x)`) manufactures an
    EXTRA split point in the value-preserving text that the blanked one
    never has (its interior is spaces there), silently misaligning
    every zipped (part, vpart) pair after it and so dropping a
    genuine `!isAuthorized(session)` conjunct entirely.
    VALUE_TERM, when given, is TERM's own string-content-preserving
    sibling (SAME length, SAME structure) -- sliced at the SAME offsets
    _split_top_level_spans returns for TERM, never re-derived from
    VALUE_TERM's own content.

    IN_OR_BRANCH,
    True only when the caller (_condition_has_positive_conjunct) is
    examining one alternative of a top-level || split rather than the
    whole (single-branch) condition, narrows what counts as a
    disqualifying positive conjunct. At the TOP level (IN_OR_BRANCH
    False -- a bare condition, or a flat && chain with no enclosing ||
    at all) ANY non-negated,
    non-needle conjunct disqualifies -- this is what keeps a
    bare positive conditional from ever counting as a gate and
    keeps `"staff".equals(h.key) &&
    !__allowed && !isAuthorized(session)` (a positive SCOPING comparison
    sitting beside negated real bases) disqualifying.

    Inside an OR-branch, _condition_has_positive_conjunct calls this
    SAME function on each `||` alternative's own && chain -- an alternative
    like `(positiveUnknown(x) && isAuthorized(session))` pairs a
    genuinely UNCLASSIFIABLE call with a real, classifiable base, and
    the flat-chain rule cannot adjudicate that distinction.
    Disqualifying the WHOLE if here would mask the real base and push
    the unit toward PUBLIC -- a fail-open direction this gate forbids
    even as a disclosed gap. So inside an OR-branch, only a
    RECOGNIZABLE scoping shape -- a string-literal equality comparison,
    such as `"staff".equals(h.key)` -- still disqualifies; an
    arbitrary, unclassified positive call does not: the if stays an
    entry-gate candidate, the classifiable base beside it classifies,
    and the unclassifiable piece is left for the gate rule's own
    per-piece classification to flag as a partial + a named refinement
    (see _parse_negated_conjunct's mixed-OR fallback)."""
    term = _strip_redundant_parens(term)
    value_term = _strip_redundant_parens(value_term) if value_term is not None else None
    for a, b in _split_top_level_spans(term, "&&"):
        part = term[a:b].strip()
        vpart = value_term[a:b].strip() if value_term is not None else None
        if not part or part.startswith("!"):
            continue
        if _is_contains_needle_term(part, vpart, access_gates_cfg):
            continue
        if in_or_branch:
            scoping_text = (vpart or part).strip()
            if not (_STRING_LITERAL_EQUALS_RX_A.match(scoping_text)
                   or _STRING_LITERAL_EQUALS_RX_B.match(scoping_text)):
                continue
        return True
    return False


def _condition_has_positive_conjunct(text: str, cond_start: int, cond_end: int,
                                     value_text: str | None = None,
                                     access_gates_cfg: list | None = None) -> bool:
    """Check 2: split the
    condition's inner text on top-level || FIRST, after recursively
    stripping redundant paren layers. A branch that is the `X == null` /
    `null == X` null-guard idiom (in EITHER || order) is never itself
    the disqualifying conjunct -- see _NULL_GUARD_RX. The whole ||
    group only counts as non-disqualifying when EVERY non-null-guard
    branch is itself a pure negation (or && chain of negations);
    otherwise every branch is checked by the plain && rule. A condition
    with no top-level || falls straight through to that same && rule.

    ACCESS_GATES_CFG, when given, threads through to the same
    contains: needle exemption _and_chain_has_positive_conjunct
    applies -- an `if (accessTier(session) <
    2) {...}` is a WHOLLY positive, single-conjunct condition (no `!`
    anywhere at all); without the exemption this check would disqualify
    it as an entry-gate `if` altogether, before term classification
    (and the needle match) ever ran.

    The || split is likewise computed
    ONCE on TEXT's own inner span via _split_top_level_spans -- VALUE_
    TEXT (TEXT's string-content-preserving sibling, when given) is
    sliced at the SAME offsets, never independently re-split with its
    own _split_top_level("||") call (a literal '||' inside a string, e.g.
    `!"a||b".equals(x) || ...`, would add a split point to VALUE_TEXT
    alone and misalign the pairs, as for the && split in
    _and_chain_has_positive_conjunct).

    Every _and_chain_has_positive_conjunct
    call made HERE, against one || alternative, passes in_or_branch=
    True -- the narrowed, OR-branch-only rule (see that function's own
    docstring). The single-branch tail below (no top-level || at all)
    passes the default False, the unnarrowed rule for
    a bare/flat condition -- the bare-positive-conditional case and a
    scoping comparison ANDed beside negated calls with no top-level ||
    are both reached only through that tail, never through here.

    The aggregation below is all(...), not any(...): were a SINGLE
    branch's scoping-shape conjunct (`"staff".equals(h.key)`, found
    NESTED one level down inside just one || alternative) enough to
    disqualify the WHOLE if, a REAL base sitting in a SIBLING branch
    (`if (!bearerOk(request) || (h.hasNext() && "staff".equals(h.key)))`)
    would be silently dropped -- fail-open. The scoping-chain posture is
    PER-AND-CHAIN, not per-condition: a scoping-only chain is invisible,
    but that invisibility is scoped to the ONE chain that carries it. The
    whole multi-branch condition stays scoping-disqualified only when
    EVERY non-guard branch is, on its own, scoping-only (all(...),
    e.g. `"staff".equals(h.key) || "cron".equals(h.key)`). The
    moment at least one branch is a real base or a genuinely
    unclassifiable call, the if stays an entry-gate candidate; the
    per-chain classification (_decompose_and_level) then independently
    recognizes and silently discards a scoping-only chain, wherever it
    is found, leaving sibling branches to classify normally."""
    inner = text[cond_start + 1:cond_end - 1]
    value_inner = value_text[cond_start + 1:cond_end - 1] if value_text is not None else None
    or_branches = []
    value_or_branches = []
    for a, b in _split_top_level_spans(inner, "||"):
        or_branches.append(_strip_redundant_parens(inner[a:b]))
        value_or_branches.append(_strip_redundant_parens(value_inner[a:b])
                                 if value_inner is not None else None)
    if len(or_branches) > 1:
        pairs = list(zip(or_branches, value_or_branches))
        non_guards = [(b, vb) for b, vb in pairs if not _is_null_guard_term(b)]
        if (len(non_guards) < len(pairs) and non_guards
                and all(not _and_chain_has_positive_conjunct(
                            b, vb, access_gates_cfg, in_or_branch=True)
                       for b, vb in non_guards)):
            return False
        return bool(non_guards) and all(
            _and_chain_has_positive_conjunct(b, vb, access_gates_cfg, in_or_branch=True)
            for b, vb in non_guards)
    return _and_chain_has_positive_conjunct(
        _strip_redundant_parens(inner),
        _strip_redundant_parens(value_inner) if value_inner is not None else None,
        access_gates_cfg)


def _is_else_arm(text: str, if_start: int) -> bool:
    """An `else if (...)` arm is CONDITIONAL
    -- only reached when a PRECEDING sibling if/else-if in the same
    chain was false -- even though it adds no extra BRACE nesting of its
    own (`if (A) { ... } else if (B) { ... }`: the outer if's brace is
    already closed by the time "else if" begins, so
    _nested_inside_control_block's stack is empty there; a separate,
    explicit check is needed). True iff the keyword immediately
    preceding IF_START (modulo whitespace) is "else"."""
    j = if_start - 1
    while j >= 0 and text[j] in " \t\r\n":
        j -= 1
    return _word_before(text, j + 1) == "else"


def _is_entry_gate_if(text: str, if_start: int, cond_start: int, cond_end: int,
                      value_text: str | None = None,
                      access_gates_cfg: list | None = None) -> bool:
    return (not _nested_inside_control_block(text, if_start)
           and not _is_else_arm(text, if_start)
           and not _condition_has_positive_conjunct(text, cond_start, cond_end,
                                                    value_text, access_gates_cfg))


def _direct_negation_positions(text: str, name: str):
    """Shape 1: `!NAME(` -- direct, or one term of a compound condition
    (`!a(...) && !b(...)`, each `!` matched independently regardless of
    what else surrounds it). The negative lookbehind refuses `!=`/`<=` etc.
    (a COMPARISON, never the negation operator) from ever being mistaken
    for one."""
    rx = re.compile(r"(?<![=!<>])!\s*" + re.escape(name) + r"\s*\(")
    for m in rx.finditer(text):
        yield m.start()


def _negated_group_positions(text: str, name: str):
    """Shape 2: `!( ... NAME( ... ) ... )` -- the call sits UN-negated
    inside a parenthesized group that is itself negated (De Morgan
    style). Yields the position of the
    '!' itself, matching the other two generators' convention."""
    call_rx = re.compile(re.escape(name) + r"\s*\(")
    for m in re.finditer(r"(?<![=!<>])!\s*\(", text):
        bang_pos = m.start()
        open_idx = text.index("(", bang_pos)
        group = _capture_balanced_from(text, open_idx, "(", ")")
        if group is not None and call_rx.search(group):
            yield bang_pos


def _boolean_assignment_negated_positions(text: str, name: str, struct_text: str):
    """Shape 3: `boolean VAR = <expression containing NAME(...)>;` --
    NAME need not be the first term (for example
    `boolean authed = altAuthOk(request) || (isAuthorized(session) && ...);`)
    -- then a LATER `!VAR` is a candidate only when the NEAREST preceding
    UNCONDITIONAL (top-level-of-control-flow) assignment-like statement
    for that name IS this qualifying declaration:
      - a plain, TOP-LEVEL reassignment (`VAR = <anything>;`, no
        `boolean` keyword, not itself nested inside a further if/loop/
        try-branch) between the declaration and the check INVALIDATES
        the binding -- VAR unconditionally no longer reflects the
        original NAME(...) expression.
      - a CONDITIONAL reassignment -- one nested inside another
        if/loop/try-branch, the bearer-fallback
        trap (`if (!ok) { if (bearerMatches(request)) ok = true; }`) --
        does NOT invalidate: VAR might still hold its original value at
        the next check, depending on runtime branching, so it is not
        treated as a real intervening assignment at all (same "top level
        of control flow" concept the entry-gate check uses).
      - two DIFFERENT `boolean VAR = ...` declarations sharing a name
        (real name collisions across methods/scopes) each own only the
        `!VAR` occurrences that are textually closer to THEM than to any
        other UNCONDITIONAL assignment of the same name -- never "any
        qualifying declaration found anywhere earlier in the file."
    This still finds every later refusing check for a name (not only the
    nearest CHECK -- two `if (!ok)` checks in a row,
    where only the second refuses), it just requires each one's OWN
    nearest preceding UNCONDITIONAL ASSIGNMENT to be the qualifying one.

    The nesting check below reads
    STRUCT_TEXT -- the SAME unified interior-blanked structure seam
    every other structural predicate uses -- rather than TEXT (the call-
    NAME scan seam), so this generator reads the same text as
    _all_if_condition_spans/_body_after_condition for the very same
    nesting concept.

    A COMPOUND assignment (`VAR &= ...`,
    `VAR |= ...`, `VAR ^= ...`) both reads and rewrites VAR in one
    statement and invalidates a stale binding exactly like a plain `VAR
    = ...;` reassignment -- it is not the same as "no
    intervening assignment at all"."""
    assign_rx = re.compile(r"\bboolean\s+([A-Za-z_]\w*)\s*=")
    call_rx = re.compile(re.escape(name) + r"\s*\(")
    qualifying: dict = {}
    for am in assign_rx.finditer(text):
        var = am.group(1)
        name_pos = am.start(1)
        stmt_end = text.find(";", am.end())
        if stmt_end == -1:
            continue                              # no ';' -> no match, never scan to EOF
        rhs = text[am.end():stmt_end]
        if call_rx.search(rhs):
            qualifying.setdefault(var, set()).add(name_pos)

    for var, qual_positions in qualifying.items():
        # plain `=` (not `==`) OR a compound &=/|=/^= -- both are a
        # real, unconditional REWRITE of VAR.
        assign_positions_rx = re.compile(
            r"\b" + re.escape(var) + r"\s*(?:&=|\|=|\^=|=(?!=))")
        # A CONDITIONAL reassignment (nested inside another
        # if/loop/try-branch) is not a real intervening assignment --
        # only UNCONDITIONAL (top-level) ones invalidate a binding.
        all_positions = sorted(
            m.start() for m in assign_positions_rx.finditer(text)
            if not _nested_inside_control_block(struct_text, m.start()))
        neg_rx = re.compile(r"!\s*" + re.escape(var) + r"\b")
        for nm in neg_rx.finditer(text):
            pos = nm.start()
            preceding = [p for p in all_positions if p <= pos]
            if preceding and max(preceding) in qual_positions:
                yield pos


def _struct_text_fallback(blanked_text: str) -> str:
    """The structure-seam fallback for a
    caller that never supplies `call_scan_text` (a hand-built pure-
    function test, or any other caller that omits the seam) -- a generic,
    lang-unaware interior-string-blank of `blanked_text` (quote
    delimiters kept, interiors space-blanked), so a `"}"`/`"("` inside a
    string literal can never fake a real brace/paren even on this path.
    No JSP top-level region-blanking here (the region-only guarantee is
    only as strong as an actual `call_scan_text`, which every real
    caller -- build_file_plane -- supplies); this fallback exists only
    to give a caller that omits call_scan_text string-safe control-flow
    SHAPE (if/brace positions), not to add JSP-region awareness with no
    known extension."""
    return blank(blanked_text, interior_blank_strings=('"', "'"))


def negated_refusal_present(blanked_text: str, name: str, *,
                            call_scan_text: str | None = None) -> bool:
    """True iff NAME -- the bare function/method name (may be dotted, e.g.
    "MessageDigest.isEqual") plus an open paren, ANY argument spelling
    -- appears NEGATED (direct,
    De-Morgan-grouped, or via a boolean-assignment variable -- the three
    shapes above), at the unit's ENTRY level of control flow (see the
    entry-gate rule above), in a conditional whose branch reaches a REFUSAL
    (sendError/setStatus with a 4xx, sendRedirect to a login page, or a
    bare refusal `return;` with no content emitted first).
    `blanked_text` MUST already be comment-blanked
    -- a call hidden inside a JSP `<%-- --%>`, a Java `//`, or a
    `/* */` comment must never be found here, and this function trusts
    its caller for that exactly as classify_access_gate's
    `contains` matching does. Refusal-BODY detection reads a
    MIX, per marker: sendError/setStatus and
    the content-emission check are call-SHAPE checks, read from the
    unified STRUCTURE seam below; sendRedirect's login test and the
    JSP-template-text emission channel read `blanked_text`'s real
    string/template content on purpose (see _refusal_marker_present /
    _bare_return_is_refusal).

    `call_scan_text`: the CALL-NAME
    detection seam -- blank_for_gate_matching's output, where string
    literal interiors AND every non-Java JSP region (top-level HTML,
    `<script>` bodies, directive attributes, JSTL/EL expressions) are blanked, so a call name mentioned only in
    prose/a log string/a client-side script can never be mistaken for a
    real server-side call. This SAME text also serves as the ONE
    structure seam for every structural predicate (_all_if_condition_spans,
    _nested_inside_control_block, _body_after_condition, and the
    boolean-assignment generator's own nesting check), so a `"}"` inside a
    string literal can never fake a real closing brace on one seam but not
    another and flip a label. Every structural computation below reads
    `struct_text`; only the final refusal-marker body read is per-marker.
    Defaults to a generic interior-string-blanked fallback of
    `blanked_text` when omitted (no JSP region-awareness without a known
    extension); the control-flow SHAPE answers stay safe against a
    string-literal brace/paren decoy.

    A call that is never negated at all -- a POSITIVE conditional
    (`if (isAuthorized(session)) { ...extra... }`)
    or a bare non-conditional use
    (`return isAuthorized(sess);`) --
    is NEVER found by any of the three generators, so it never reaches
    this far: the "a positive conditional is never a gate"
    requirement holds by construction, not by a separate exclusion rule.

    Known limits:
    these shapes express a real gate but are NOT recognized, so the
    result is a false PUBLIC/unlabelled -- the SAFE direction for this
    gate (a false PROTECTED claim is the worst direction; fail
    toward public/unlabelled when unprovable):
      - else-positive: `if (isAuthorized(session)) { ...positive... }
        else { refuse }` -- the refusal lives in an ELSE branch; this
        matcher only ever looks at NEGATED conditions, never an if/else
        pair.
      - ternary: `boolean ok = isAuthorized(session) ? true : false;` (or a
        ternary used directly in a condition) -- not a shape any of the
        three generators recognize.
      - comparison-refusal owner door: `if (isRecordHolder(session) != 3) {
        refuse }` -- a numeric-COMPARISON refusal, not a `!NAME(`
        negation.
      - var/Boolean declared types: the boolean-assignment shape matches
        only the literal keyword `boolean` -- `var authed = ...` (Java 10+
        type inference) or `Boolean authed = ...` (boxed) are invisible.
      - setStatus-var: `int code = 403; response.setStatus(code);` --
        the refusal-marker regex requires the 4xx literal INLINE; a
        variable-indirected status code is invisible.
      - helper-call emission: a branch that
        emits content only through a HELPER function
        (`renderDenied(out)`) rather than a directly-visible out.print/
        getWriter()/template-text/`<%=` channel is invisible to the
        content-emission check -- whether a helper itself emits is a
        semantic fact about ITS body, unknowable from this call site
        without whole-program data flow, which this module does not
        attempt.
    Out of scope: this module detects the
    SHAPE of a negated-refusal check -- it never attempts to verify that
    a passing check actually GRANTS the claimed access (a "positive-grant
    detector"). The gate answers exactly one question: who can get
    a non-refusal response -- entry, not full authorization."""
    scan_text = call_scan_text if call_scan_text is not None else blanked_text
    struct_text = (call_scan_text if call_scan_text is not None
                  else _struct_text_fallback(blanked_text))
    if_spans = _all_if_condition_spans(struct_text)

    def _candidate_is_gate(pos: int) -> bool:
        span = _enclosing_if_span(struct_text, pos, if_spans)
        if span is None:
            return False
        if_start, cond_start, cond_end = span
        if not _is_entry_gate_if(struct_text, if_start, cond_start, cond_end):
            return False
        body_span = _body_after_condition_span(struct_text, cond_end)
        if body_span is None:
            return False
        body_struct = struct_text[body_span[0]:body_span[1]]
        body_blanked = blanked_text[body_span[0]:body_span[1]]
        return _refusal_marker_present(body_struct, body_blanked)

    for pos in _direct_negation_positions(scan_text, name):
        if _candidate_is_gate(pos):
            return True
    for pos in _negated_group_positions(scan_text, name):
        if _candidate_is_gate(pos):
            return True
    for pos in _boolean_assignment_negated_positions(scan_text, name, struct_text):
        if _candidate_is_gate(pos):
            return True
    return False


def classify_access_gate(blanked_text: str, access_gates_cfg: list,
                         default: str, *, routedness: str | None = None,
                         call_scan_text: str | None = None,
                         container_roles: list | None = None,
                         has_grammar: bool = True) -> str:
    """Ordered, first-match-wins, over COMMENT-BLANKED text (matching
    runs on comment-blanked text -- otherwise a
    commented-out include claims a gate the page does not have). A config
    with zero rules is inert: every file resolves to `default` -- never
    null (no match yields access_gate_default, which
    your own default value of "public" already satisfies without a
    single rule).

    Each rule is EITHER `{label, contains}` (a literal substring,
    matched against `blanked_text` -- string content survives there, on
    purpose) OR `{label, negated_call}` (an argument-agnostic
    function-name pattern, matched only in its negated-refusal SHAPE --
    see negated_refusal_present -- against `call_scan_text` when given).
    `routedness` and `call_scan_text` are optional: when a caller
    omits them, every rule is matched against `blanked_text`.

    Routedness first (consumed from symbols.py's own
    classify_routedness -- never recomputed here): NO rule is evaluated
    at all -- the unit resolves straight to the "internal" label (an exported
    label of its own; the configured default is never used for it) -- when
    `routedness` is exactly "internal" (proven NOT HTTP-reachable -- under
    WEB-INF, outside the declared webroot, or denied by a web.xml
    security-constraint). This is what keeps a real auth-helper include
    -- the file that DEFINES isAuthorized()/bearerOk(),
    never itself HTTP-reachable -- from ever claiming a gate it cannot
    have, without a per-file special case.

    The routedness rule distinguishes TWO "unknown routedness" flavors:
      - UNKNOWN_UNPARSEABLE_PATTERN (web.xml WAS read and DOES carry a
        security-constraint, but this reader could not trust its exact
        pattern -- parse_web_xml's own fail-closed "unparseable" case):
        SKIPS gate matching, resolving to the reserved "unverified" label
        -- NEVER `default` (falling through to `default` would, for a
        config whose access_gate_default is "public", put the
        exact FALSE PROTECTED claim this rule exists to prevent onto a
        URL a KNOWN, unread security-constraint might cover -- the
        opposite of "internal"'s posture, not a match for it). This URL
        cannot be proven not container-denied, so it may not claim
        `default`, "internal", OR a configured label; "unverified"
        names the true state plainly and is reserved (config.py's
        _RESERVED_GATE_LABELS) so no configured rule can collide with it.
      - UNKNOWN_ROUTEDNESS (no web.xml could be read AT ALL -- the common
        case for a scan with no web.xml, including most of this engine's
        own test fixtures) KEEPS labelling normally: there is no
        AFFIRMATIVE reason to suspect this exact URL is container-denied
        (there is no web.xml raising that suspicion in the first place),
        and refusing to match on a mere "no web.xml was read" would
        silently go dark for every scan that has none, which is
        not what the routedness rule asks for.
    Any OTHER routedness value (`None` or "web-routed") proceeds with
    normal matching unconditionally.

    `has_grammar`
    is the refuse-over-guess clause for a unit whose language has no
    symbols.py blanking grammar at all (the FileCache
    allow_unknown=True seam hands `blanked_text`/`call_scan_text` through
    RAW, unblanked, for exactly these units -- .go/.css/.html/.rb/.php/.cs
    on ScanConfig's own default include_ext). Matching a
    `contains`/`negated_call` rule against unblanked text can fabricate a
    verdict from a `//`/`#` comment or a string literal that was never
    protected -- e.g. a `// isAuthorized(...)`
    comment in a grammarless `.go` file would classify `access_gate`
    as "staff", while the identical comment in `.java` (a real grammar)
    is blanked and unmatched. Checked AFTER routedness/
    container-role (those are determined without reading content at all,
    so they stay authoritative regardless of grammar) but BEFORE any rule
    ever runs, and ONLY when `access_gates_cfg` actually has a rule that
    could fire -- a scan with zero configured rules attempts no
    content matching, so `default` there is already honest
    (no rule, no fabrication risk)."""
    if routedness == "internal":
        return "internal"
    if routedness == UNKNOWN_UNPARSEABLE_PATTERN:
        return "unverified"
    # A container
    # role-restricted URL (a role-bearing auth-constraint, routedness
    # still "web-routed") must NEVER fall through to access_gate_default
    # -- the whole point is that a URL an anonymous
    # stranger cannot reach never claims "public". "container-role" is a
    # reserved engine label (like "internal") -- content matching is
    # skipped for it exactly like internal; the roles themselves ride in
    # route_note (_routedness_detail), not here.
    if container_roles:
        return "container-role"
    if not has_grammar and access_gates_cfg:
        return "no-grammar"
    scan_text = call_scan_text if call_scan_text is not None else blanked_text
    for rule in access_gates_cfg or []:
        contains = rule.get("contains")
        if contains is not None:
            if contains in blanked_text:
                return rule["label"]
        elif negated_refusal_present(blanked_text, rule["negated_call"],
                                     call_scan_text=scan_text):
            return rule["label"]
    return default


def _first_match_wins_marker(blanked_text: str, call_scan_text: str | None,
                             access_gates_cfg: list):
    """Re-derives
    WHICH rule classify_access_gate's own first-match-wins loop resolved
    a label through -- mirroring that SAME loop, in the SAME order,
    stopping at the SAME first match, never re-implementing its
    precedence a second, independently-drifting way. Returns (label,
    needle) where NEEDLE is the `contains:` text that matched, or (label,
    None) when the winning rule was a `negated_call` match instead (this
    only names a marker for the legacy `contains:` case) -- or None if
    nothing in ACCESS_GATES_CFG matched at all."""
    scan_text = call_scan_text if call_scan_text is not None else blanked_text
    for rule in access_gates_cfg or []:
        contains = rule.get("contains")
        if contains is not None:
            if contains in blanked_text:
                return rule["label"], contains
        elif negated_refusal_present(blanked_text, rule["negated_call"],
                                     call_scan_text=scan_text):
            return rule["label"], None
    return None


# ===========================================================================
# The gate is an ORDERED LIST of alternative entry doors, decomposed from the
# SAME entry-gate condition classify_access_gate above already recognizes
# -- never a second, independent read of the source. A door is a base
# credential plus zero or more "+tag" qualifier suffixes, rendered as ONE
# flat string ("one chip, one grep target").
#
# NOT a general boolean-expression engine (building one
# for the gate field is out of scope by design). Bounded, on purpose, to the
# shapes below:
#   Shape A: `!base1(...) && !base2(...) && ...` -- N bare alternatives.
#   Shape B: a bare alternative beside a grouped (base+qualifiers) door.
#   Shape C: `(baseA(...) || baseB(...)) && qual...` -- a shared-
#            qualifier OR-of-bases group flattens to one door per base
#            (the list is semantic, not a transcription).
#   Shape D: `boolean VAR = <group>; if (!VAR) {refuse}`, optionally
#            extended by a later positive fallback (nested or sibling).
#   A conjunctive shape: TWO base credentials ANDed in the SAME
#            conjunct (`!(isAuthorized(s) && isAdmin(s))`) render as ONE
#            door with the second base as a `+<base>` suffix
#            (`staff+admin`) -- never two alternative doors.
#   A qualifier-level OR: `(!qualA(...) && !qualB(...))` nested
#            INSIDE a door group is the SAME "AND-of-negations = OR-of-
#            alternatives" pattern one level down -- it expands the door
#            into one variant PER qualifier, never a `+A+B` conjunction.
#   The inline env-secret bearer idiom: a bare boolean variable (never
#            itself callable) assigned true by a constant-time-compare-
#            plus-env-secret `if` is recognized as a bearer door.
#
# Anything this bounded engine genuinely cannot classify -- a comparison
# (`session.getAttribute(...) != null`), an unrecognized bare identifier,
# a shape exhausting the recursion guard -- is NEVER silently dropped:
# it becomes one refinement naming the exact line and
# verbatim term, and sets `doors_partial` so the EXPORT itself (not just
# an evidence document) says the door list is incomplete.
# ===========================================================================

_LEADING_CALL_RX = re.compile(r"^([A-Za-z_][\w.]*)\s*\(")
_BARE_IDENT_RX = re.compile(r"^[A-Za-z_]\w*\Z")
_LITERAL_STRING_RX = re.compile(r'^"([^"]*)"\Z')
# equalsIgnoreCase
# compares case-INSENSITIVELY in THAT branch only -- a plain .equals(
# stays case-sensitive. Group 2 captures the literal "IgnoreCase" text
# (or None) so the matcher below knows which comparison rule applies.
_METHOD_EQUALS_RX_A = re.compile(
    r'"([A-Za-z]+)"\s*\.\s*equals(IgnoreCase)?\s*\(\s*request\s*\.\s*getMethod\s*\(\s*\)\s*\)')
_METHOD_EQUALS_RX_B = re.compile(
    r'request\s*\.\s*getMethod\s*\(\s*\)\s*\.\s*equals(IgnoreCase)?\s*\(\s*"([A-Za-z]+)"\s*\)')
_BOOL_ASSIGN_DECL_RX = re.compile(r"\bboolean\s+([A-Za-z_]\w*)\s*=")
_POSITIVE_IF_RX = re.compile(r"\bif\s*\(")

# A strict recursion cap for
# _parse_positive_group's own recursive call (the ONLY recursive path in
# this module). A Java ternary nested inside a door group can carry BOTH
# '&&' and '||' below the top level -- never at a position either
# splitter can see -- so neither ever finds a genuine split point, and a
# naive recursive re-attempt on the SAME, never-shrinking text loops
# forever. Combined with the strict-shrink check at the one recursive
# call site, this makes a crash from unbounded recursion structurally
# impossible: recursion always either
# shrinks the text or is refused.
_MAX_GROUP_RECURSION_DEPTH = 6


def _door_base(door: str) -> str:
    """The base credential named by a door string ('staff+origin+csrf'
    -> 'staff') -- the legacy single-label
    `access_gate` field is the FIRST door's base."""
    return door.split("+", 1)[0]


def _dedup_preserve_order(items: list) -> list:
    """Refinements
    de-duplicated order-preservingly wherever they are built -- the SAME
    write-side-guard string, say, must never repeat just because two
    independent code paths both happened to add it."""
    seen, out = set(), []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _line_of(file_text: str, abs_pos: int) -> int:
    """1-based line number of ABS_POS in FILE_TEXT -- any sibling, same-
    length, same-newline-position text (blanked or call-safe) gives the
    identical answer, since blanking never changes length or newlines."""
    return file_text.count("\n", 0, max(0, abs_pos)) + 1


def _unclassifiable_refinement(file_text: str, abs_pos: int, verbatim: str) -> str:
    """An
    unclassifiable entry branch is NEVER silently dropped -- one
    refinement names the exact line and the verbatim term, so the
    engine's own honest limit reads as a stated fact, never a false
    "complete" door list. Paired with `doors_partial` on the row/export
    (see resolve_access_doors) -- a flag, not a grammar."""
    return (f"an alternative entry branch at L{_line_of(file_text, abs_pos)} "
           f"(`{verbatim.strip()}`) this reader could not classify as a "
           f"door -- the door list is partial")


def _runtime_scope_note(tag: str, raw_args: str = "") -> str:
    """The note names the mechanism of a runtime scope. A
    non-literal scope argument can be ANY runtime expression (a field
    read, a method call, string concatenation...), not only
    `request.getParameter(...)`. "a request parameter" is named only when
    RAW_ARGS genuinely contains that call; otherwise the generic
    "a runtime expression" stands."""
    mechanism = ("a request parameter" if "request.getParameter(" in raw_args
                else "a runtime expression")
    return (f"{tag} scope is chosen at runtime ({mechanism}, not "
           f"a string literal) -- not statically resolvable; shown "
           f"without a scope qualifier.")


def _negated_qualifier_denial_note(file_text: str, abs_pos: int, tag: str,
                                   verbatim: str) -> str:
    """Inside an already-
    negated door group, a NEGATED qualifier term is a DENIAL condition --
    the door is granted only when this qualifier does NOT hold -- never a
    `+tag` suffix (which would claim the opposite)."""
    return (f"a negated {tag} check at L{_line_of(file_text, abs_pos)} "
           f"(`{verbatim.strip()}`) denies this door when satisfied -- "
           f"not expressible as a door qualifier")


def _has_top_level_char(s: str, ch: str) -> bool:
    """True iff CH appears anywhere in S at paren-depth 0."""
    depth = 0
    for c in s:
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
        elif depth == 0 and c == ch:
            return True
    return False


def _split_top_level_spans(s: str, op: str) -> list:
    """Like _split_top_level, but returns (start, end) OFFSET spans into S
    instead of the substrings themselves -- so a caller can slice a
    SIBLING, same-length text (the string-content-preserving seam,
    alongside the call-safe one S itself was read from) at the identical
    positions and recover a qualifier's real literal argument (a method
    name, a scopeCan scope) that call_scan_text's own interior-string-
    blanking necessarily erases.

    A Java ternary
    (`cond ? A : B`) at paren-depth 0 anywhere in S makes S's own AND/OR
    structure ambiguous to a scanner that only tracks parens -- OP's own
    '&&'/'||' might sit in the ternary's condition or either branch, not
    at a genuine outer split. Splitting anyway would shatter ONE
    unparseable ternary into two or three separately-unclassifiable
    fragments at different, disconnected positions. A top-level '?'
    detected anywhere in S short-circuits to ONE unsplit span covering
    all of S, so the caller marks the WHOLE ternary unclassifiable once,
    honestly, instead of guessing where it starts and ends."""
    if _has_top_level_char(s, "?"):
        return [(0, len(s))]
    spans, depth, start, i, n, width = [], 0, 0, 0, len(s), len(op)
    while i < n:
        c = s[i]
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
        elif depth == 0 and s[i:i + width] == op:
            spans.append((start, i))
            i += width
            start = i
            continue
        i += 1
    spans.append((start, n))
    return spans


def _term_pairs(scan_s: str, value_s: str, base_offset: int, op: str = "&&") -> list:
    """Splits SCAN_S (the call-name-safe seam) into top-level OP-separated
    terms, each returned as (term, value_term, abs_pos) -- abs_pos is the
    term's own absolute offset into the ORIGINAL file text (BASE_OFFSET +
    the local split start, adjusted past any stripped leading
    whitespace), needed only for the line-numbered refinement when a
    term turns out to be unclassifiable. SCAN_S and VALUE_S must be
    sibling, same-length texts (blanking only overwrites characters
    STRICTLY INSIDE a quoted string -- never length, never '(', ')',
    '&', '|', or whitespace -- so a split computed on SCAN_S lands at the
    exact same offsets in VALUE_S)."""
    out = []
    for a, b in _split_top_level_spans(scan_s, op):
        raw = scan_s[a:b]
        lstripped = raw.lstrip()
        lead = len(raw) - len(lstripped)
        abs_pos = base_offset + a + lead
        out.append((raw.strip(), value_s[a:b].strip(), abs_pos))
    return out


def _split_top_level_commas(s: str) -> list:
    """Splits S on top-level (bracket/paren-depth-0) commas -- a call's own
    argument list, e.g. `session, request.getParameter("scope")` ->
    ["session", ' request.getParameter("scope")']."""
    parts, depth, start = [], 0, 0
    for i, c in enumerate(s):
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif c == "," and depth == 0:
            parts.append(s[start:i])
            start = i + 1
    parts.append(s[start:])
    return [p.strip() for p in parts]


def _extract_call_args(term: str, call_prefix: str) -> str | None:
    """`call_prefix` is a config `call` value -- always ending in the
    literal '(' (access_gates'/qualifiers' own documented convention, e.g.
    "scopeCan("). Returns the call's own argument text (parens stripped), or
    None if `call_prefix` isn't genuinely present as a balanced call in
    TERM."""
    idx = term.find(call_prefix)
    if idx == -1:
        return None
    open_idx = idx + len(call_prefix) - 1
    if term[open_idx:open_idx + 1] != "(":
        return None
    captured = _capture_balanced_from(term, open_idx, "(", ")")
    if captured is None:
        return None
    return captured[1:-1]


def _capture_qualifier_scope(term: str, call_prefix: str) -> str | None:
    """The qualifier call's own LAST argument, when (and only when) it is
    a plain quoted string literal -- never a runtime expression
    (`request.getParameter("scope")` is NOT a literal; the quote inside
    IT belongs to the parameter NAME, not the scope value). None means
    "this scope is not statically resolvable" (a scope chosen at runtime)."""
    args = _extract_call_args(term, call_prefix)
    if not args:
        return None
    parts = _split_top_level_commas(args)
    if not parts:
        return None
    m = _LITERAL_STRING_RX.match(parts[-1].strip())
    return m.group(1) if m else None


def _config_call_at_start(body: str, call: str) -> bool:
    """A configured capture_scope qualifier's `call` needle is "<name>(".
    Match <name> + optional whitespace + "(" at the START of `body`, so
    "name (" is recognised exactly like "name(". Whitespace before "(" is
    tolerated, and the call name comes from qualifiers[].call, never a
    literal in the engine."""
    name = call[:-1] if call.endswith("(") else call
    return re.match(re.escape(name) + r"\s*\(", body) is not None


def _match_method_equals(term: str, method_value: str) -> bool:
    m = _METHOD_EQUALS_RX_A.search(term)
    if m:
        literal, ignore_case = m.group(1), m.group(2)
    else:
        m = _METHOD_EQUALS_RX_B.search(term)
        if not m:
            return False
        literal, ignore_case = m.group(2), m.group(1)
    if ignore_case:
        return literal.upper() == method_value.upper()
    return literal == method_value


def _extract_method_literal(term: str) -> str | None:
    """Whatever HTTP method literal a `"X".equals(request.getMethod())` /
    `request.getMethod().equals("X")` term actually names -- for
    REFINEMENT PROSE, which must describe the method genuinely written in
    the source (an endpoint may check for "GET", not
    the qualifiers config's own "POST"), never filtered through a
    configured qualifier's specific target value."""
    m = _METHOD_EQUALS_RX_A.search(term)
    if m:
        return m.group(1)
    m = _METHOD_EQUALS_RX_B.search(term)
    if m:
        return m.group(2)
    return None


def _match_base_call_in_term(term: str, access_gates_cfg: list) -> str | None:
    """TERM is a POSITIVE (un-negated) sub-term found inside a negated
    door group (De Morgan) -- matched against access_gates_cfg's
    `negated_call` rules by CALL NAME, ANCHORED to the term's own leading
    position (argument-agnostic, same identity negated_refusal_present
    already uses). `contains`-shaped rules never participate here -- they
    carry no call name to decompose (a `contains:` needle is matched by
    _match_contains_needle_in_term instead; base-credential rules keep the
    access_gates shape)."""
    m = _LEADING_CALL_RX.match(term)
    if not m:
        return None
    name = m.group(1)
    for rule in access_gates_cfg or []:
        if rule.get("negated_call") == name:
            return rule["label"]
    return None


def _match_contains_needle_in_term(term: str, value_term: str,
                                   access_gates_cfg: list) -> str | None:
    """A
    configured `contains:` needle (a legacy, comparison-shaped base
    rule -- e.g. `{label: owner, contains: "accessTier("}`) appearing
    ANYWHERE in a REFUSING branch's own condition text classifies THAT
    branch as a door of that base -- for example `if
    (accessTier(session) < 2) { sendStatus(resp, 403, ...); return; }` is
    a POSITIVE comparison that itself refuses (never `!ADMIT`, the
    shape every OTHER check in this module assumes) -- a `contains:`
    rule is a plain, polarity-agnostic substring marker
    (base-credential rules keep the access_gates shape; the
    doorless fallback matches it this way file-wide), so
    the marker classifies the branch it appears in the SAME way here,
    never re-deriving comparison-operator semantics this engine was
    never asked to understand. The file-wide, DOORLESS-only fallback
    also sees a `contains:` needle, but once ANY OTHER branch in the unit
    produces a real door (a qualifier-only `public+q`, say), that
    fallback never fires; matching the needle here keeps the marker's
    own base from vanishing.

    A needle that ITSELF
    embeds a string literal (`session.getAttribute("memberSignedIn")` --
    a second contains-shaped base, a `session` rule) can
    never match against TERM (the call-shape, interior-blanked seam --
    the literal's own CONTENTS are blanked there, "memberSignedIn"
    replaced by spaces) no matter how the caller spells it. Matched
    against VALUE_TERM (the string-content-preserving sibling text)
    instead, for exactly the needles that carry a `"` themselves --
    every OTHER (pure call/field-access, no string literal) needle
    matches on TERM, deliberately never falling back
    to VALUE_TERM for those (a needle with no quote in it could
    otherwise false-match merely appearing as PROSE inside an unrelated
    string literal elsewhere in the same term)."""
    for rule in access_gates_cfg or []:
        needle = rule.get("contains")
        if needle is None:
            continue
        haystack = value_term if '"' in needle else term
        if needle in haystack:
            return rule["label"]
    return None


def _match_qualifier_positive(body: str, value_body: str, qualifiers_cfg: list):
    """BODY/VALUE_BODY are ALREADY confirmed to carry no leading '!'.
    The call needle is
    anchored to the term's own LEADING position (`body.startswith(call)`),
    never a bare substring search -- a substring check would let a NEGATED
    qualifier call (`!originOk(`) satisfy a positive qualifier match
    (the call name is still "in" the string), silently fabricating a
    `+origin` suffix on a condition that actually DENIES origin. Returns
    (suffix, runtime_tag, raw_args): suffix is the "tag" or "tag(<scope>)"
    text to append after a '+'; runtime_tag is set instead when a
    `capture_scope` qualifier's call WAS found but its argument is not a
    literal (a non-decomposable shape becomes a refinement, never a
    fabricated grammar) -- RAW_ARGS is that call's own actual argument
    text (so the caller's
    refinement prose can name the ACTUAL mechanism, e.g.
    `request.getParameter(...)`, instead of always guessing one)."""
    for rule in qualifiers_cfg or []:
        call = rule.get("call")
        if call is not None:
            if not body.startswith(call):
                continue
            if rule.get("capture_scope"):
                scope = _capture_qualifier_scope(value_body, call)
                if scope is not None:
                    return f"{rule['tag']}({scope})", None, ""
                raw_args = _extract_call_args(value_body, call) or ""
                return None, rule["tag"], raw_args
            return rule["tag"], None, ""
        method_equals = rule.get("method_equals")
        if method_equals is not None and _match_method_equals(value_body, method_equals):
            return rule["tag"], None, ""
    return None, None, ""


def _leading_negated_qualifier_tag(term: str, qualifiers_cfg: list) -> str | None:
    """TERM (its own raw text, WITH a leading '!') is a bare NEGATED
    qualifier call -- `!originOk(...)`. Only call-shaped qualifiers can
    be negated this way; a method_equals comparison has no bare
    '!'-prefixed spelling in the shapes this engine reads."""
    if not term.startswith("!"):
        return None
    body = term[1:].strip()
    for rule in qualifiers_cfg or []:
        call = rule.get("call")
        if call is not None and body.startswith(call):
            return rule["tag"]
    return None


def _qualifier_order_map(qualifiers_cfg: list) -> dict:
    """The `qualifiers` config's own DECLARATION order, keyed by tag --
    the ONE canonicalization table the door assembler and its fold-path extension both
    sort through, so a door has one spelling no matter which code path
    assembled it."""
    order = {}
    for i, rule in enumerate(qualifiers_cfg or []):
        order.setdefault(rule["tag"], i)
    return order


def _qualifier_sort_key(order: dict):
    def _key(suffix):
        return order.get(suffix.split("(", 1)[0], len(order))
    return _key


_MAX_QUALIFIER_COMBOS = 8


def _finalize_qualifier_combinations(qualifier_suffix_groups: list,
                                     qualifiers_cfg: list):
    """Canonical order =
    the `qualifiers` config's own DECLARATION order, so one door has one
    spelling regardless of which order the source happens to write its
    qualifier calls in. A qualifier-level OR group (a list of 2+
    alternative tags at one position) contributes multiple alternative
    combinations -- the cartesian product across every group found, each
    combo independently canonicalized.

    The cartesian
    product is UNBOUNDED in the number of OR-groups found -- a
    pathological source with several 2-3-way qualifier ORs could explode
    into dozens of combos, useless as a rendered chip list. Capped at
    _MAX_QUALIFIER_COMBOS; degrading past the cap follows the truncate-and-name posture
    (truncate, never silently pretend the excess combos don't exist) --
    returns (combos, degraded) so the caller can flag partial and add a
    refinement naming the truncation.

    Returns (combos, degraded)."""
    if not qualifier_suffix_groups:
        return [""], False
    order = _qualifier_order_map(qualifiers_cfg)
    sort_key = _qualifier_sort_key(order)

    combos = [[]]
    degraded = False
    for group in qualifier_suffix_groups:
        combos = [c + [g] for c in combos for g in group]
        if len(combos) > _MAX_QUALIFIER_COMBOS:
            combos = combos[:_MAX_QUALIFIER_COMBOS]
            degraded = True
    return (["".join(f"+{s}" for s in sorted(combo, key=sort_key)) for combo in combos],
           degraded)


def _recanonicalize_door_suffixes(door: str, new_suffixes: list,
                                  qualifiers_cfg: list) -> str:
    """Folds NEW_SUFFIXES (a sibling qualifier-only `if`'s, say) onto an
    ALREADY-EMITTED door -- blind string concatenation
    (`door + "".join(f"+{s}" ...)`) can append the new suffix in the
    WRONG canonical position relative to suffixes the door already
    carries, or duplicate one it already has. Re-derives the door's OWN
    existing suffixes, combines with the newly-folded ones, dedupes, and
    re-sorts through the SAME config-declaration-order canonicalization
    every other door string already goes through -- one door, one
    spelling, always."""
    base, *existing = door.split("+")
    combined = _dedup_preserve_order(existing + new_suffixes)
    sort_key = _qualifier_sort_key(_qualifier_order_map(qualifiers_cfg))
    combined.sort(key=sort_key)
    return base + "".join(f"+{s}" for s in combined)


def _conjoin_second_base_onto_doors(doors: list, new_base: str, new_suffixes: list,
                                    qualifiers_cfg: list) -> list:
    """A SECOND real base credential arriving from a
    sequential refusing guard (`if (!isAuthorized(session))
    {401} if (accessTier(session) < 2) {403}` -- BOTH must pass to
    admit) conjoins onto EVERY existing door as a +<base> suffix --
    never silently narrowed to the first base alone. The "absorb
    into public" fold only replaces a bare "public" base; this is
    the sibling case where a REAL base already stands.

    Spelling rule: the leading base is the first in source
    order (untouched); additional bases append as +suffixes in SOURCE
    order; qualifier suffixes (post/origin/csrf/scopeCan(...) -- anything
    matching a configured qualifier tag) follow, in DECLARATION order
    (`owner+staff+csrf`, never `owner+csrf+staff`). A suffix is
    classified as "qualifier" or "base" by whether its own tag (text
    before any "(" -- a capture_scope suffix like "scopeCan(finances)")
    matches a configured qualifier tag; anything else is treated as a
    base conjoined by an earlier step, since once flattened into a door string
    the two kinds are otherwise indistinguishable.

    NEW_BASE identical to a door's OWN LEADING
    base (a page that re-checks the SAME credential a second time,
    e.g. an in-page write-guard re-testing isAuthorized after the entry
    gate already did) is never appended, so the door is never spelled
    "staff+staff" -- a
    repeat of the base ALREADY admitting this door adds no new
    information and must not double the spelling.

    A DISTRIBUTED alternative can itself be a bare "public+q"
    door -- a sequential guard's own OR-of-admits may include a path
    that requires no real credential at all, only a qualifier (a
    second guard such as `if (!__authed &&
    !originOk(request))` admits via bearer OR (no credential, just
    originOk) -- literally "public+origin" as ONE of its two
    alternatives). Conjoining THAT alternative's own base ("public")
    onto an already-real-based door as a literal "+public" suffix is
    nonsensical -- "public" names the ABSENCE of an additional
    credential requirement, never a credential of its own. NEW_BASE
    "public" is therefore never appended as a base suffix (treated as
    the identity element on the base dimension); its own qualifier
    suffixes still conjoin normally (`staff+public+origin` becomes
    the correct `staff+origin` -- "a non-bearer caller may still
    admit as staff, but then also needs the origin check")."""
    order = _qualifier_order_map(qualifiers_cfg)

    def _is_qualifier_suffix(s: str) -> bool:
        return s.split("(", 1)[0] in order

    sort_key = _qualifier_sort_key(order)
    out = []
    for d in doors:
        base, *suffixes = d.split("+")
        base_suffixes = [s for s in suffixes if not _is_qualifier_suffix(s)]
        qual_suffixes = [s for s in suffixes if _is_qualifier_suffix(s)]
        if new_base != "public" and new_base != base and new_base not in base_suffixes:
            base_suffixes.append(new_base)
        for s in new_suffixes:
            if _is_qualifier_suffix(s):
                if s not in qual_suffixes:
                    qual_suffixes.append(s)
            elif s != base and s not in base_suffixes:
                base_suffixes.append(s)
        qual_suffixes = sorted(_dedup_preserve_order(qual_suffixes), key=sort_key)
        out.append("+".join([base] + base_suffixes + qual_suffixes))
    return out


def _bearer_idiom_vars(struct_text: str, bearer_idiom_cfg: dict | None) -> dict:
    """The inline env-secret bearer idiom -- a boolean variable
    assigned true inside an `if` whose OWN condition calls a constant-
    time compare, corroborated by env-secret/Authorization-header
    evidence -- a `keyAuthOk`-style flag: a bare
    boolean, never itself a call, so no negated_call rule can name it
    directly. Scanned ONCE per unit; returns a dict mapping each variable
    name this idiom recognizes as a bearer door to "bearer". Bounded to exactly this
    evidenced shape -- never a general data-flow tracker.

    Corroboration: env_call/"Authorization" evidence elsewhere in the
    unit does not count -- a unit that reads an env var for one
    purpose and separately constant-time-compares something unrelated
    does not corroborate. The evidence must be found
    either in the compare-if's OWN condition text, or in the declaration
    of one of the compare call's OWN operand variables (one level of
    tracing back from the operand's name to ITS OWN `= ...;` declaration
    earlier in the unit -- still bounded, never a general data-flow
    tracker). And the assignment must be the compare-if's body's SOLE
    effect (`VAR = true;`, nothing else, braces optional) -- a body that
    does other WORK alongside the assignment never qualifies. A flag
    assigned inside a `for` loop is idiomatically followed
    by a bare `break;` to exit once found -- CONTROL FLOW, not a further
    effect, and explicitly allowed after the assignment (a statement
    BEFORE the assignment, or anything besides break/continue after it,
    still disqualifies)."""
    if not bearer_idiom_cfg:
        return set()
    compare_call = bearer_idiom_cfg["compare_call"]
    env_call = bearer_idiom_cfg["env_call"]
    sole_effect_rx = re.compile(
        r"^\{?\s*([A-Za-z_]\w*)\s*=\s*true\s*;\s*(?:(?:break|continue)\s*;\s*)?\}?\Z")
    found = set()
    for m in _POSITIVE_IF_RX.finditer(struct_text):
        cond_open = m.end() - 1
        cond = _capture_balanced_from(struct_text, cond_open, "(", ")")
        if cond is None or compare_call not in cond:
            continue
        evidenced = env_call in cond or "Authorization" in cond
        if not evidenced:
            args = _extract_call_args(cond, compare_call) or ""
            for operand in re.findall(r"\b([A-Za-z_]\w*)\b", args):
                decl_rx = re.compile(
                    r"\b[A-Za-z_]\w*\s+" + re.escape(operand) + r"\s*=([^;]*);")
                for dm in decl_rx.finditer(struct_text, 0, cond_open):
                    if env_call in dm.group(1) or "Authorization" in dm.group(1):
                        evidenced = True
                        break
                if evidenced:
                    break
        if not evidenced:
            continue
        body_span = _body_after_condition_span(struct_text, cond_open + len(cond))
        if body_span is None:
            continue
        body = struct_text[body_span[0]:body_span[1]]
        sm = sole_effect_rx.match(body.strip())
        if sm:
            found.add(sm.group(1))
    # A name collision: a candidate here and a Shape D
    # variable may share one name such as "ok" -- generic, reused names are common,
    # and Shape D's own _boolean_assignment_doors is the more specific,
    # more complete handler for a variable whose OWN declaration RHS
    # already contains a real call expression (isAuthorized(session) &&
    # ...). This idiom defers to it: a bearer_idiom candidate is EXCLUDED here
    # when it is ALSO declared boolean VAR = <non-literal expression>
    # elsewhere in the unit -- only a bare boolean VAR = false; (never
    # itself callable, like keyAuthOk) stays a
    # genuine candidate.
    for var in list(found):
        decl_rx = re.compile(r"\bboolean\s+" + re.escape(var) + r"\s*=")
        for dm in decl_rx.finditer(struct_text):
            stmt_end = struct_text.find(";", dm.end())
            if stmt_end == -1:
                continue
            rhs = struct_text[dm.end():stmt_end].strip()
            if rhs not in ("true", "false"):
                found.discard(var)
                break
    # The result is a {name: label} dict, so a bare
    # identifier resolved through ANY classified label (not only
    # bearer) rides the SAME lookup -- see _classified_boolean_vars.
    return {name: "bearer" for name in found}


def _declaration_still_active(struct_text: str, var: str, stmt_end: int,
                              check_pos: int) -> bool:
    """Reused here rather than re-derived: a
    boolean VAR = ...; declaration binding is INVALIDATED between
    STMT_END and CHECK_POS by (a) a LATER boolean VAR = ... declaration
    of the SAME name (a real name collision -- the check binds to
    whichever declaration textually precedes it most closely, never an
    earlier, unrelated one) or (b) an unconditional (not nested inside a
    further if/loop/try-branch) plain/compound reassignment of VAR. A
    reassignment NESTED inside a conditional branch does not invalidate
    (VAR might still hold its original value at runtime, depending on
    branching) -- the same "top level of control flow" concept the
    negated-conjunct scan's entry-gate check uses.

    One further, NAMED exception: an unconditional, PLAIN VAR
    = true; reassignment (the literal boolean, nothing else) does NOT
    invalidate -- that is precisely Shape D's positive-fallback-
    GRANTS-VAR idiom (_boolean_assignment_doors's fallback scan),
    often written as a bare, brace-less if (positiveCheck) VAR = true;
    statement that _nested_inside_control_block's brace-only nesting
    scan cannot see as conditional at all. Reassigning to anything ELSE
    (a different expression, false, a call) still invalidates -- only
    the exact fallback-grant shape is exempted, never a guess."""
    decl_rx = re.compile(r"\bboolean\s+" + re.escape(var) + r"\s*=")
    if decl_rx.search(struct_text, stmt_end, check_pos):
        return False
    reassign_rx = re.compile(
        r"\b" + re.escape(var) + r"\s*(&=|\|=|\^=|=(?!=))\s*(\w+)?")
    for rm in reassign_rx.finditer(struct_text, stmt_end, check_pos):
        if _nested_inside_control_block(struct_text, rm.start()):
            continue
        if rm.group(1) == "=" and rm.group(2) == "true":
            continue           # the Shape D fallback-grant idiom itself
        return False
    return True


def _boolean_assignment_doors(struct_text: str, blanked_text: str,
                              access_gates_cfg: list, qualifiers_cfg: list,
                              bearer_idiom_vars=frozenset()):
    """The idiom `boolean VAR = <AND/OR of positive terms>; if (!VAR) {
    <refusal> }` is invisible to the negated-conjunct scan above (its own
    if condition is a bare !VAR, no call at all to decompose).
    The common case has no later fallback: the assignment's own
    right-hand side, which _parse_positive_group already expands for a
    top-level OR of full alternative doors, is the whole story, and
    DOOR1_LIST is returned directly. Shape D extends it: a LATER,
    separate POSITIVE call inside the refusing if's own body (or a
    separate SIBLING statement before it) that conditionally flips VAR
    back to true names an ADDITIONAL door, appended in source order (the
    inverted pair, order preserved).

    The same entry-gate discipline the primary (negated-conjunct) path
    runs -- _nested_inside_control_block / _is_else_arm -- runs on EVERY
    candidate here: a branch-scoped `boolean VAR = ...; if (!VAR)
    {refuse}` living inside some OTHER, unrelated conditional block gates
    only THAT branch, never the whole unit, and must never overwrite the
    unit's own gate.

    Shape D reads _parse_positive_group's fourth return value on the SAME
    OR-then-AND decomposition every other path uses. The first door here
    ALWAYS originates from DOOR1_LIST (the declaration's own
    right-hand-side parse -- FALLBACK_DOORS are only ever appended after
    it), so the "first source-order alternative" the legacy gate field
    must never stand in for is door1_list's own first-in-precedence
    alternative -- exactly what _parse_positive_group's own
    first_alt_unclassifiable return computes.

    Bounded to exactly these shapes, never a general assignment-tracking
    engine. Returns (doors, refinements, partial,
    first_branch_unclassifiable)."""
    for m in _BOOL_ASSIGN_DECL_RX.finditer(struct_text):
        var = m.group(1)
        if _nested_inside_control_block(struct_text, m.start()):
            continue            # a branch-scoped declaration never gates the whole unit
        if _is_else_arm(struct_text, m.start()):
            continue
        stmt_end = struct_text.find(";", m.end())
        if stmt_end == -1:
            continue
        rhs = struct_text[m.end():stmt_end]
        value_rhs = blanked_text[m.end():stmt_end]
        door1_list, refinements, partial, first_branch_unclassifiable = _parse_positive_group(
            rhs, value_rhs, access_gates_cfg, qualifiers_cfg,
            m.end(), blanked_text, bearer_idiom_vars)
        if not door1_list:
            continue

        outer_rx = re.compile(r"if\s*\(\s*!\s*" + re.escape(var) + r"\s*\)")
        om = None
        outer_body_span = None
        for cand in outer_rx.finditer(struct_text, stmt_end):
            # the refusing if itself must pass the SAME entry-gate
            # discipline every other candidate does. A bare if (!VAR)
            # can occur MORE THAN ONCE and look IDENTICAL at the regex
            # level (a non-
            # refusing wrapper and the real refusing check) -- try each
            # in source order, the first whose OWN body actually refuses
            # (and passes the entry-gate discipline) is the real gate.
            if _nested_inside_control_block(struct_text, cand.start()):
                continue
            if _is_else_arm(struct_text, cand.start()):
                continue
            if not _declaration_still_active(struct_text, var, stmt_end, cand.start()):
                continue
            cond_close = struct_text.rfind(")", cand.start(), cand.end())
            cand_body_span = _body_after_condition_span(struct_text, cond_close + 1)
            if cand_body_span is None:
                continue
            cand_body = struct_text[cand_body_span[0]:cand_body_span[1]]
            cand_body_blanked = blanked_text[cand_body_span[0]:cand_body_span[1]]
            if _refusal_marker_present(cand_body, cand_body_blanked):
                om = cand
                outer_body_span = cand_body_span
                break
        if om is None:
            continue                      # this VAR is never actually refused

        # The positive fallback sits in ONE of two real places: NESTED
        # inside the refusing if's own body
        # or as a SEPARATE SIBLING statement BEFORE the refusing if, no
        # wrapping if at all.
        # One scan region covers both: from right after the declaration
        # through the end of whichever if (!VAR) OM actually matched.
        fallback_region = struct_text[stmt_end:outer_body_span[1]]
        fallback_region_blanked = blanked_text[stmt_end:outer_body_span[1]]
        fallback_doors: list = []
        for cm in _POSITIVE_IF_RX.finditer(fallback_region):
            cond_open = cm.end() - 1
            cond = _capture_balanced_from(fallback_region, cond_open, "(", ")")
            if cond is None:
                continue
            value_cond = fallback_region_blanked[cond_open:cond_open + len(cond)]
            inner_body_span = _body_after_condition_span(
                fallback_region, cond_open + len(cond))
            if inner_body_span is None:
                continue
            inner_body = fallback_region[inner_body_span[0]:inner_body_span[1]]
            if not re.search(r"\b" + re.escape(var) + r"\s*=\s*true\b", inner_body):
                continue                  # not a fallback that GRANTS var
            # the fallback's own
            # condition often re-checks !VAR && FIRST, as a technical
            # re-entry guard ("only bother if VAR is still false") --
            # semantically inert for door classification (VAR is always
            # false here already), never itself a door alternative or a
            # qualifier. Stripped before parsing so it never reports as
            # an unclassifiable branch in its own right.
            cond_open_base = stmt_end + cond_open + 1
            raw_inner = cond[1:-1]
            value_raw_inner = value_cond[1:-1]
            guard_spans = _split_top_level_spans(raw_inner, "&&")
            if (guard_spans and raw_inner[guard_spans[0][0]:guard_spans[0][1]].strip()
                    == f"!{var}"):
                remainder_start = guard_spans[0][1]
                while (remainder_start < len(raw_inner)
                      and raw_inner[remainder_start] in " \t\r\n"):
                    remainder_start += 1
                if raw_inner[remainder_start:remainder_start + 2] == "&&":
                    remainder_start += 2
                raw_inner = raw_inner[remainder_start:]
                value_raw_inner = value_raw_inner[remainder_start:]
                cond_open_base += remainder_start
            cond_inner = _strip_redundant_parens(raw_inner)
            value_cond_inner = _strip_redundant_parens(value_raw_inner)
            if not cond_inner.strip():
                # The self-guard WAS the entire condition (the
                # refusing if's own wrapper
                # condition !VAR gets swept up by this same regex, since
                # its body contains VAR = true two levels deep inside a
                # NESTED fallback). Stripping the guard here leaves nothing
                # to parse -- not a real fallback candidate at all, just
                # the wrapper re-matching itself. Skip rather than feed an
                # empty group into _parse_positive_group (an empty
                # verbatim is never a legitimate unclassifiable branch).
                continue
            piece_doors, piece_refs, piece_partial, _piece_bad = _parse_positive_group(
                cond_inner, value_cond_inner, access_gates_cfg, qualifiers_cfg,
                cond_open_base, blanked_text, bearer_idiom_vars)
            fallback_doors.extend(piece_doors)
            refinements.extend(piece_refs)
            partial = partial or piece_partial
        return door1_list + fallback_doors, refinements, partial, first_branch_unclassifiable
    return [], [], False, False


_BOOLEAN_METHOD_DECL_RX = re.compile(
    r"\bboolean\s+([A-Za-z_]\w*)\s*\([^)]*\)\s*\{")


def _classify_local_boolean_helper_body(body: str, access_gates_cfg: list,
                                        bearer_idiom_cfg: dict | None) -> str | None:
    """Classify a locally-declared boolean helper by the door
    evidence its own body carries -- the configured bearer_idiom
    compare_call AND any of (env_call, a getHeader("Authorization")
    call, a "Bearer " prefix literal) resolves bearer; otherwise a
    configured negated_call name or contains needle found anywhere in
    the body resolves that label; otherwise None (no recognizable door
    -- the caller names this plainly in an extended refinement, never a
    silent guess)."""
    if bearer_idiom_cfg:
        compare_call = bearer_idiom_cfg.get("compare_call")
        env_call = bearer_idiom_cfg.get("env_call")
        if compare_call and compare_call in body:
            if ((env_call and env_call in body)
                    or "getHeader(" in body and "Authorization" in body
                    or "Bearer " in body):
                return "bearer"
    for rule in access_gates_cfg or []:
        negated_call = rule.get("negated_call")
        if negated_call and negated_call in body:
            return rule["label"]
        contains = rule.get("contains")
        if contains and contains in body:
            return rule["label"]
    return None


def _local_helper_declarations(struct_text: str, access_gates_cfg: list,
                               bearer_idiom_cfg: dict | None):
    """Scans STRUCT_TEXT for every `boolean <name>(...) { ... }`
    declaration (any modifiers -- the regex only anchors on the
    "boolean NAME(" token, ignoring whatever precedes it), one level,
    same unit only, never across includes. Returns (extra_rules,
    no_door_lines): EXTRA_RULES are synthetic {label, negated_call}
    entries the caller appends to its own access_gates_cfg for the rest
    of this unit's analysis -- every existing consumer (the base-call
    matcher, classify_access_gate, ...) picks the classification up for
    free, with zero changes of its own. NO_DOOR_LINES is a
    {name: decl_line} map for a helper whose body carries no
    recognizable door -- used only to enrich THAT helper's own
    unclassifiable refinement wording ("declared locally at
    L<n>; its body carries no recognisable door"), never to fabricate a
    door."""
    extra_rules = []
    no_door_lines = {}
    for m in _BOOLEAN_METHOD_DECL_RX.finditer(struct_text):
        name = m.group(1)
        body_capture = _capture_balanced_from(struct_text, m.end() - 1, "{", "}")
        if body_capture is None:
            continue
        label = _classify_local_boolean_helper_body(body_capture, access_gates_cfg, bearer_idiom_cfg)
        if label is not None:
            extra_rules.append({"label": label, "negated_call": name})
        else:
            no_door_lines[name] = _line_of(struct_text, m.start())
    return extra_rules, no_door_lines


def _classified_boolean_vars(struct_text: str, access_gates_cfg: list,
                             bearer_idiom_cfg: dict | None) -> dict:
    """Return the door label of every boolean variable assigned from a recognised access check.
    Logic: reads every `name = <value>;` in the unit, not only declarations, skipping a boolean declaration that
    _boolean_assignment_doors reads instead; a value whose leading call is a gate rule's negated call takes that rule's
    label, else one holding the bearer compare call takes "bearer" when the unit holds the env call or "Authorization".

    @param struct_text: the unit's text as the door reader scans its structure (str)
    @param access_gates_cfg: the gate rules, each with "negated_call" and "label", including any rule made for a
        helper the unit declares itself, so a variable is traced through at most one helper (list)
    @param bearer_idiom_cfg: the bearer idiom's "compare_call" and "env_call", or None when the language has none
        (dict | None)
    @return: each classified variable's name and its label, the first classifying assignment winning (dict)
    """
    result: dict = {}
    # the gap after "=": the whole whitespace run when the value starts after it, else all of the run but its last
    # character when ";" follows the run; possessive, so a value with no ";" after it is scanned once, not per split
    assign_rx = re.compile(r"\b([A-Za-z_]\w*)\s*=(?:\s*+(?=[^\s;])|(?:\s(?=\s))*+(?=\s;))([^;]+);")
    decl_prefix_rx = re.compile(r"\bboolean\s+\Z")
    compare_call = (bearer_idiom_cfg or {}).get("compare_call")
    env_call = (bearer_idiom_cfg or {}).get("env_call")
    for am in assign_rx.finditer(struct_text):
        name, rhs = am.group(1), am.group(2)
        rhs_stripped = rhs.strip()
        # A `boolean NAME = <compound-expr>;`
        # DECLARATION (multiple top-level &&/|| terms in its own RHS) is
        # Shape D's own territory (_boolean_assignment_doors already
        # parses its RHS in full, via _parse_positive_group, with every
        # qualifier/OR-alternative intact) -- classifying it here too,
        # from only its FIRST conjunct/call, would truncate that full
        # result and (worse) let the main loop's bare-identifier check
        # short-circuit on the truncated label before Shape D's own
        # handler ever ran (e.g. `ok =
        # isAuthorized(...) && "POST".equalsIgnoreCase(...) &&
        # originOk(...)` must stay Shape D's alone to parse). A SIMPLE
        # single-call declaration RHS (e.g.
        # `boolean accessOk = checkAccess(request);`) carries no such
        # truncation risk -- Shape D's own outer_rx only matches a BARE
        # `if (!VAR)`, so a variable later refused via a COMPOUND `if
        # (!accessOk && !isAuthorized(session))` is invisible to Shape D
        # entirely and depends on THIS scanner to classify at all -- so
        # only a genuinely compound RHS is excluded here, never every
        # declaration.
        preceding = struct_text[max(0, am.start() - 40):am.start()]
        if decl_prefix_rx.search(preceding):
            is_compound_decl = (len(_split_top_level_spans(rhs_stripped, "&&")) > 1
                                or len(_split_top_level_spans(rhs_stripped, "||")) > 1)
            if is_compound_decl:
                continue
            # A SIMPLE (single-call) declaration is still Shape D's own
            # territory whenever a BARE `if (!VAR)` refuses it later
            # (the `authed` idiom) --
            # Shape D's own outer_rx matches exactly that shape, and its
            # handler resolves it more completely than this scanner ever
            # could (the declaration's own full RHS via
            # _parse_positive_group, PLUS a positive-fallback-flip
            # region the main loop's bare-identifier shortcut can never
            # see at all). Only when NO such bare refusing if exists
            # (the variable is refused solely via a COMPOUND condition,
            # invisible to Shape D's outer_rx) does this scanner's own
            # classification apply.
            bare_if_rx = re.compile(r"if\s*\(\s*!\s*" + re.escape(name) + r"\s*\)")
            if bare_if_rx.search(struct_text, am.end()):
                continue
        m = _LEADING_CALL_RX.match(rhs_stripped)
        matched_rule = False
        if m:
            for rule in access_gates_cfg or []:
                if rule.get("negated_call") == m.group(1):
                    result.setdefault(name, rule["label"])
                    matched_rule = True
                    break
        if matched_rule:
            continue
        if compare_call and compare_call in rhs_stripped:
            evidenced = (bool(env_call) and env_call in struct_text) or "Authorization" in struct_text
            if evidenced:
                result.setdefault(name, "bearer")
    return result


def _enrich_local_helper_refinements(refinements: list, no_door_lines: dict) -> list:
    """Replaces the generic "this reader could not classify as a
    door" tail with "declared locally at L<n>; its body carries no
    recognisable door" for any refinement whose verbatim names a helper
    this unit itself declares (found via _local_helper_declarations) --
    string-level, applied once at the point every refinement for this
    unit has already been assembled, so no new parameter has to thread
    through the whole classification call chain for this one wording
    difference."""
    if not no_door_lines:
        return refinements
    generic_tail = "this reader could not classify as a door -- the door list is partial"
    out = []
    for r in refinements:
        replaced = r
        for name, decl_line in no_door_lines.items():
            if f"`{name}(" in r and r.endswith(generic_tail):
                replaced = r[:-len(generic_tail)] + (
                    f"declared locally at L{decl_line}; its body carries "
                    f"no recognisable door -- the door list is partial")
                break
        out.append(replaced)
    return out


# The operand a method is called on, captured in one group with the whitespace around it left outside: text on one
# line that opens and ends on a character other than whitespace, shortest first; or, for an operand of whitespace
# alone, its last whitespace character other than a newline, after which only newlines come before the method's ".".
# The group never shares a run of whitespace with the "\s*" around it, so a long run of spaces fails in linear time.
_TRIMMED_OPERAND = r"(\S(?:.*?\S)??|[^\S\n](?=\n*\.))"
# A call's argument, captured in one group the same way: text on one line that opens and ends on a character other
# than whitespace, shortest first; or, for an argument of whitespace alone, its last whitespace character other than a
# newline, after which only newlines come before the call's closing ")" at the end of the text. A long run of spaces
# fails in linear time for the same reason.
_TRIMMED_ARGUMENT = r"(\S(?:.*?\S)??|[^\S\n](?=\n*\)\Z))"
# The shortest operand from a term's start that the rest of a comparison accepts, captured in one group: one character,
# or one that ends on a non-space. The rest opens with optional whitespace, so an operand ending on whitespace never
# succeeds where the one a character shorter fails; each run of spaces is scanned once, from the non-space before it.
_SHORTEST_OPERAND = r"(.(?:.*?\S)??)"

# "<literal>".equals(<argument>) or .equalsIgnoreCase(<argument>), the argument as group 1
_STRING_LITERAL_EQUALS_RX_A = re.compile(
    r'^"[^"]*"\s*\.\s*equals(?:IgnoreCase)?\s*\(\s*' + _TRIMMED_ARGUMENT + r'\s*\)\Z')
# <operand>.equals("<literal>") or .equalsIgnoreCase("<literal>"), the operand as group 1
_STRING_LITERAL_EQUALS_RX_B = re.compile(
    r"^" + _SHORTEST_OPERAND + r'\s*\.\s*equals(?:IgnoreCase)?\s*\(\s*"[^"]*"\s*\)\Z')


def _is_parameter_derived_value_validation_term(value_term: str, file_text: str) -> bool:
    """A negated string-literal equality whose OTHER operand is
    request-PARAMETER-derived is value validation, never a gate, never
    an escalation, whatever status it refuses with -- for
    example `String layout = request.getParameter
    ("layout"); if (!"wide".equals(layout) && !"narrow".equals(layout))
    {404}`. Checked on VALUE_TERM (the content-preserving seam, since
    the literal/operand text must be read as written, never blanked).
    The method-literal exclusion (request.getMethod()) is the
    special case of this rule, kept as its own separate mechanism (it
    can additionally become a +post qualifier suffix, which this rule
    never does) -- deliberately not unified, so the anchoring
    stays independently correct either way.

    Against ANY other operand (a session attribute, a header, an
    unknown variable) the comparison stays unclassifiable -- only these
    two shapes qualify: the getParameter( call written inline, or a
    bare identifier whose OWN declaration anywhere in the unit assigns
    it directly from request.getParameter(. No wider dataflow."""
    stripped = value_term.strip()
    m = _STRING_LITERAL_EQUALS_RX_A.match(stripped) or _STRING_LITERAL_EQUALS_RX_B.match(stripped)
    if not m:
        return False
    return _operand_is_param_derived(m.group(1), file_text)


def _operand_is_param_derived(operand: str, file_text: str) -> bool:
    """The shared "is this operand request-PARAMETER-derived" check,
    shared by the string-equality and validation shapes
    (null/isEmpty/isBlank/matches/containsKey). True for an inline
    `request.getParameter(...)` call, or a bare identifier whose OWN
    declaration anywhere in the unit assigns it directly from one -- no
    wider dataflow."""
    operand = operand.strip()
    if "request.getParameter(" in operand:
        return True
    if _BARE_IDENT_RX.match(operand) and file_text:
        decl_rx = re.compile(
            r"\b[A-Za-z_]\w*\s+" + re.escape(operand)
            + r"\s*=\s*request\s*\.\s*getParameter\s*\(")
        if decl_rx.search(file_text):
            return True
    return False


# <operand> == null or <operand> != null, the operand as group 1
_NULL_EQ_RX_A = re.compile(r"^" + _SHORTEST_OPERAND + r"\s*[!=]=\s*null\Z")
# null == <operand> or null != <operand>, the operand as group 1: the rest of the term when it opens on a character
# other than whitespace and holds no line break, or, for a rest of whitespace alone, its last character when that is not
# a line break. Neither arm runs on from a whitespace character, so every shorter split of the run after the operator is
# refused within one character, and a long run before an operand that continues on the next line fails in linear time.
_NULL_EQ_RX_B = re.compile(r"^null\s*[!=]=\s*(\S.*|[^\S\n])\Z")
# an optionally negated <operand>.isEmpty() or .isBlank(), the operand as group 1
_EMPTY_BLANK_RX = re.compile(r"^!?\s*" + _TRIMMED_OPERAND + r"\s*\.\s*(?:isEmpty|isBlank)\s*\(\s*\)\Z")
# an optionally negated <operand>.matches("<pattern>"), the operand as group 1
_MATCHES_RX = re.compile(r'^!?\s*' + _TRIMMED_OPERAND + r'\s*\.\s*matches\s*\(\s*"[^"]*"\s*\)\Z')
# an optionally negated <operand>.containsKey(<key>) or .contains(<key>), operand and key as groups 1 and 2
_CONTAINS_KEY_RX = re.compile(
    r"^!?\s*" + _TRIMMED_OPERAND + r"\s*\.\s*(?:containsKey|contains)\s*\(\s*" + _TRIMMED_ARGUMENT + r"\s*\)\Z")


def _is_value_validation_piece(raw_piece: str, value_piece: str, file_text: str) -> bool:
    """A refusing condition piece that validates a request-parameter-derived
    value's PRESENCE or SHAPE is never a gate and never an escalation,
    whatever status it refuses with. Validation reaches past the
    string-literal-equality rule into shapes such as
    a `type == null || !TYPES.containsKey(type)`;
    a `code.matches("\\w+")`;
    a `region == null ||
    !regions().containsKey(region)` -- each a refusal on a public unit,
    which an OR-first read would otherwise escalate to unverified.
    RAW_PIECE may carry its own leading '!' -- checked here
    directly (polarity never matters for a validation shape), never
    pre-stripped by the caller. Recognizes, in order: the
    string-literal equality; `==`/`!=` null; `.isEmpty()`/`.isBlank()`;
    `.matches("...")` on a param-derived RECEIVER; `.containsKey(...)`/
    `.contains(...)` on a param-derived ARGUMENT (the receiver there is
    a map/config expression -- e.g. `TYPES`/`regions()` -- never
    itself checked). A term that is NOT param-derived stays
    unclassifiable (partial/unverified when first)."""
    body = raw_piece.strip()
    value_body = value_piece.strip()
    m = _STRING_LITERAL_EQUALS_RX_A.match(value_body) or _STRING_LITERAL_EQUALS_RX_B.match(value_body)
    if m:
        return _operand_is_param_derived(m.group(1), file_text)
    m = _NULL_EQ_RX_A.match(body) or _NULL_EQ_RX_B.match(body)
    if m:
        return _operand_is_param_derived(m.group(1), file_text)
    m = _EMPTY_BLANK_RX.match(body)
    if m:
        return _operand_is_param_derived(m.group(1), file_text)
    m = _MATCHES_RX.match(value_body)
    if m:
        return _operand_is_param_derived(m.group(1), file_text)
    m = _CONTAINS_KEY_RX.match(body)
    if m:
        return _operand_is_param_derived(m.group(2), file_text)
    return False


def _sanitize_emitted_door(door: str):
    """Every engine-EMITTED
    door string is re-validated through the SAME law a config-authored
    door already must satisfy (config.py's _validate_door_string) -- a
    captured scopeCan scope containing characters the door-string grammar
    forbids must never reach the export as a
    broken chip; it degrades to the bare base door plus a refinement
    naming the un-renderable scope. Lazy import: config.py imports FROM
    this module at ITS OWN top level (_norm_webroot), so importing
    config.py back at symbols.py's top level would be circular -- a
    call-time import (never on a per-file hot loop faster than a dict
    lookup) is the standard, safe way to share the one validator both
    directions need."""
    from . import config as _config_mod
    try:
        _config_mod._validate_door_string(door, "engine-emitted door")
        return door, None
    except ValueError:
        base = _door_base(door)
        return base, (f"the captured scope in {door!r} is not renderable "
                      f"as a plain door string -- shown as the bare "
                      f"{base} door instead.")


def _normalize_door_list(doors: list) -> list:
    """The door list's
    FINAL, single normalization seam -- applied ONCE here so every path
    that can ever produce a door (_decompose_and_level's own nested-OR
    cartesian, the main loop's sequential-guard fold and its
    distribution, an include_gates config door) benefits uniformly,
    never three separate ad hoc de-duplications scattered across the
    call graph. A nested-OR cartesian of two 2-way
    OR-of-bases groups ANDed together (`!((isAuthorized(s1) ||
    bearerOk(r1)) && (isAuthorized(s2) || bearerOk(r2)))`) would give
    ['staff+staff', 'staff+bearer', 'bearer+staff',
    'bearer+bearer'] -- four spellings for what is really two doors.

    Three rules, applied in order:
    1. WITHIN one door, its own parts are a SET, spelled in the
       door's own source order -- "staff+staff" -> "staff".
    2. ACROSS the list, doors are deduped as part-SETS (order-
       independent equality) -- "staff+bearer" and "bearer+staff"
       name the SAME door; the first occurrence's own spelling (source
       order) wins, later mirror-spellings are dropped.
    3. ABSORPTION: a door whose part-set is a proper SUPERSET of
       another door's (still-standing) part-set is dropped entirely --
       if "staff" alone already admits, "staff+bearer" names no
       ADDITIONAL way in; it is strictly redundant, never a real
       alternative.

    The example above normalizes to ['staff', 'bearer'] -- the
    two doors."""
    # Rule 1: dedupe parts WITHIN each door, preserving its own order.
    self_deduped = []
    for d in doors:
        seen_parts: list = []
        for part in d.split("+"):
            if part not in seen_parts:
                seen_parts.append(part)
        self_deduped.append("+".join(seen_parts))

    # Rule 2: dedupe ACROSS the list by part-set, first occurrence wins.
    seen_sets: list = []
    cross_deduped = []
    for d in self_deduped:
        part_set = frozenset(d.split("+"))
        if part_set not in seen_sets:
            seen_sets.append(part_set)
            cross_deduped.append(d)

    # Rule 3: absorption -- drop a door whose part-set is a proper
    # superset of another still-standing door's part-set.
    with_sets = [(d, frozenset(d.split("+"))) for d in cross_deduped]
    result = []
    for d, part_set in with_sets:
        if any(other_set < part_set for _other_d, other_set in with_sets):
            continue
        result.append(d)
    return result


_NULL_CHECK_TERM_RX = re.compile(
    r"^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*(?:\(\))?)*\s*[!=]=\s*null\Z"
    r"|^null\s*[!=]=\s*[A-Za-z_]\w*(?:\.[A-Za-z_]\w*(?:\(\))?)*\Z")
_EMPTY_CHECK_TERM_RX = re.compile(r"^!?[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*\.isEmpty\(\)\Z")


def _is_ignorable_precondition_term(term: str) -> bool:
    """A ubiquitous Java defensive precondition (`auth != null`,
    `secret != null`, `!secret.isEmpty()`) sitting AND-level beside a real
    gate check (the fallback shape
    `header != null && key != null && !key.isEmpty() &&
    MessageDigest.isEqual(...)`) is NOT an alternative
    entry branch in any meaningful sense -- it exists only to guard the
    REAL check against a NullPointerException. Recognized and silently
    ignored (never a
    door, never a qualifier, and -- unlike a genuinely unclassifiable
    term -- never flagged partial either); anything else unrecognized
    still reads as the honest "could not classify" branch."""
    stripped = term.strip()
    return bool(_NULL_CHECK_TERM_RX.match(stripped) or _EMPTY_CHECK_TERM_RX.match(stripped))


def _classify_leaf_term(term: str, value_term: str, abs_pos: int,
                        access_gates_cfg: list, qualifiers_cfg: list,
                        file_text: str, bearer_idiom_vars,
                        and_bases: list, qualifier_suffix_groups: list,
                        refinements: list) -> bool:
    """One AND-conjunct with no further top-level '&&'/'||' of its own,
    inside a positive door group. Mutates AND_BASES/QUALIFIER_SUFFIX_
    GROUPS/REFINEMENTS; returns True iff TERM was classifiable (a
    False return means the caller must mark this position partial).

    BEARER_IDIOM_VARS is a dict {name: label} -- a bare identifier found here is
    classified by whatever label its own value was traced to (bearer
    via the direct compare_call idiom, or any other configured label
    via a locally-declared helper the value was assigned from), never
    hardcoded to "bearer"."""
    if _is_ignorable_precondition_term(term):
        return True
    if _is_value_validation_piece(term, value_term, file_text):
        return True
    base = _match_base_call_in_term(term, access_gates_cfg)
    if base is not None:
        and_bases.append(base)          # AND-level base, tracked separately from OR-split bases
        return True
    needle_base = _match_contains_needle_in_term(term, value_term, access_gates_cfg)
    if needle_base is not None:
        and_bases.append(needle_base)   # the contains-needle rule: a contains: marker classifies its own branch
        return True
    if term.startswith("!"):
        tag = _leading_negated_qualifier_tag(term, qualifiers_cfg)
        if tag is not None:
            refinements.append(_negated_qualifier_denial_note(file_text, abs_pos, tag, value_term))
            return True
        return False
    if _BARE_IDENT_RX.match(term) and term in bearer_idiom_vars:
        and_bases.append(bearer_idiom_vars[term])
        return True
    suffix, runtime_tag, raw_args = _match_qualifier_positive(term, value_term, qualifiers_cfg)
    if suffix is not None:
        qualifier_suffix_groups.append([suffix])
        return True
    if runtime_tag is not None:
        refinements.append(_runtime_scope_note(runtime_tag, raw_args))
        return True
    return False


def _is_unclassified_scoping_literal(term: str, value_term: str, access_gates_cfg: list,
                                     qualifiers_cfg: list, file_text: str,
                                     bearer_idiom_vars) -> bool:
    """The SHARED single-term core check -- True iff
    TERM (already confirmed by the caller to be a PLAIN, non-negated,
    non-nested leaf) is a bare, POSITIVE string-literal-equality
    comparison (a scoping comparison that discriminates one branch of a
    multi-purpose endpoint, "staff".equals(h.key)) that does NOT otherwise
    classify via _classify_leaf_term. The _classify_leaf_term dry-run
    (throwaway accumulator lists -- this function only wants its
    boolean verdict) is what keeps this from colliding with a
    configured, REAL qualifier match of the exact same syntactic shape
    -- a real `"POST".equals(request.getMethod())` method-
    qualifier idiom is a string-literal-equality call too, and must
    never be mistaken for scoping just because it looks like one; only
    a literal that fails EVERY existing classification path
    (negated_call, needle, qualifier) AND is ALSO this shape is
    treated as scoping.

    It is wired into BOTH call sites so the qualifier/needle
    precedence is IDENTICAL by construction, never two independently-
    maintained checks that could quietly drift apart --
    _and_chain_has_unclassified_scoping_literal (an already-&&-split
    CHAIN) and _parse_negated_conjunct's own single-term tail
    (a BARE, unparenthesized OR-piece with no && of its own at all) are two DIFFERENT shapes reaching the SAME scoping concept
    -- `"staff".equals(h.key) && h.hasNext()` needs _decompose_and_
    level's chain-level walk, but a bare `"staff".equals(h.key) ||
    !bearerOk(request)` never has a && at all and is classified
    directly by the single-term tail, which reaches the same scoping
    recognition through this function."""
    scoping_text = (value_term or term).strip()
    if not (_STRING_LITERAL_EQUALS_RX_A.match(scoping_text)
           or _STRING_LITERAL_EQUALS_RX_B.match(scoping_text)):
        return False
    return not _classify_leaf_term(term, value_term, 0, access_gates_cfg, qualifiers_cfg,
                                   file_text, bearer_idiom_vars, [], [], [])


def _and_chain_has_unclassified_scoping_literal(and_terms, access_gates_cfg: list,
                                                 qualifiers_cfg: list, file_text: str,
                                                 bearer_idiom_vars) -> bool:
    """AND_TERMS is one already-&&-
    split chain, exactly what _decompose_and_level is about to walk.
    True iff any PLAIN (non-nested) conjunct here is an unclassified
    scoping literal (_is_unclassified_scoping_literal). When True, the
    caller (_decompose_and_level) discards the WHOLE chain silently --
    the scoping rule applies per-AND-chain, the same no-door/no-refinement/
    never-partial posture the bare top-level positive conditional
    already has, applied to the one chain that carries it. A REAL
    base sitting in the SAME chain is lost too (the whole
    chain -- including an embedded real !isAuthorized(session) --
    is thrown away, not just the scoping literal) -- only a SIBLING
    chain (a separate OR-branch, a separate _decompose_and_level call)
    is unaffected and classifies on its own merits."""
    for raw_term, raw_value, _pos in and_terms:
        term = _strip_redundant_parens(raw_term)
        if not term or term.startswith("!"):
            continue
        if (len(_split_top_level_spans(term, "&&")) > 1
                or len(_split_top_level_spans(term, "||")) > 1):
            continue   # a nested compound conjunct, not a plain leaf -- handled on its own
        value_term = _strip_redundant_parens(raw_value) if raw_value is not None else term
        if _is_unclassified_scoping_literal(term, value_term, access_gates_cfg, qualifiers_cfg,
                                            file_text, bearer_idiom_vars):
            return True
    return False


def _decompose_and_level(text: str, value_text: str, base_offset: int,
                         access_gates_cfg: list, qualifiers_cfg: list,
                         file_text: str, bearer_idiom_vars, depth: int,
                         shrink_guard_text: str):
    """The AND level of one already-OR-split alternative. Splits TEXT
    on top-level '&&'; each conjunct is either a plain leaf
    (_classify_leaf_term), a nested AND-of-negations (qualifier-OR /
    redundant flatten), or a nested OR-group that survived paren-
    stripping -- a nested OR inside a conjunct
    distributes into doors, the semantic-not-transcription
    flatten -- which recurses through the full OR-then-AND decomposition
    (_parse_positive_group) and is cartesian-combined (joined by "+")
    with everything else at this and-level.

    A configured-QUALIFIER-only and-level (no base
    call anywhere, no nested-OR-with-a-base) is a public+q door --
    classified, never partial, never a refinement -- but ONLY when
    nothing else at this and-level was unclassifiable (an unconfigured
    sibling still escalates normally, never papered over by a public
    guess).

    Returns (doors, refinements, partial, first_conjunct_bad)."""
    and_bases: list = []
    qualifier_suffix_groups: list = []
    nested_or_groups: list = []
    refinements: list = []
    partial = False
    first_conjunct_bad = False

    def _mark_unclassifiable(pos, verbatim):
        nonlocal partial
        refinements.append(_unclassifiable_refinement(file_text, pos, verbatim))
        partial = True

    and_terms = _term_pairs(text, value_text, base_offset, "&&")

    # A scoping-only chain
    # (see _and_chain_has_unclassified_scoping_literal's own docstring)
    # is scoping-invisible IN ITS ENTIRETY -- checked BEFORE any
    # conjunct here is otherwise processed, so a real base sitting in
    # this SAME chain is discarded right alongside the scoping literal.
    if _and_chain_has_unclassified_scoping_literal(
            and_terms, access_gates_cfg, qualifiers_cfg, file_text, bearer_idiom_vars):
        return [], [], False, False

    for i, (raw_term, raw_value, term_pos) in enumerate(and_terms):
        term = _strip_redundant_parens(raw_term)
        value_term = _strip_redundant_parens(raw_value)
        ok = True
        conjunct_bad_override = None   # None means "derive from ok" below

        if len(_split_top_level_spans(term, "||")) > 1:
            if depth >= _MAX_GROUP_RECURSION_DEPTH or len(term) >= len(shrink_guard_text):
                _mark_unclassifiable(term_pos, value_term)
                ok = False
            else:
                sub_doors, sub_refs, sub_partial, sub_bad = _parse_positive_group(
                    term, value_term, access_gates_cfg, qualifiers_cfg,
                    term_pos, file_text, bearer_idiom_vars, depth + 1)
                refinements.extend(sub_refs)
                partial = partial or sub_partial
                if sub_doors:
                    nested_or_groups.append(sub_doors)
                else:
                    ok = False
                # "did this nested OR produce ANY
                # door" (ok, driving and_bases/nested_or_groups) is a
                # DIFFERENT question from "was the nested OR's OWN first
                # alternative unclassifiable" (sub_bad) -- a LATER
                # alternative rescuing the group with a real door (a
                # `(u || W) && Q` shape: W rescues the
                # group's doors, but u was still genuinely first and
                # genuinely bad) must never hide that from the
                # positional rule one level up.
                conjunct_bad_override = sub_bad
        elif len(_split_top_level_spans(term, "&&")) > 1:
            sub_pairs = _term_pairs(term, value_term, term_pos, "&&")
            if all(t.startswith("!") for t, _v, _p in sub_pairs):
                or_tags, m3_ok = [], True
                for t, v, _p in sub_pairs:
                    suffix, _runtime_tag, _raw_args = _match_qualifier_positive(
                        t[1:].strip(), v[1:].strip(), qualifiers_cfg)
                    if suffix is not None:
                        or_tags.append(suffix)
                    else:
                        m3_ok = False
                        break
                if m3_ok and or_tags:
                    qualifier_suffix_groups.append(or_tags)
                else:
                    _mark_unclassifiable(term_pos, value_term)
                    ok = False
            else:
                for t, v, p in sub_pairs:
                    if not _classify_leaf_term(t, v, p, access_gates_cfg, qualifiers_cfg,
                                               file_text, bearer_idiom_vars, and_bases,
                                               qualifier_suffix_groups, refinements):
                        _mark_unclassifiable(p, v)
                        ok = False
        else:
            ok = _classify_leaf_term(term, value_term, term_pos, access_gates_cfg,
                                     qualifiers_cfg, file_text, bearer_idiom_vars,
                                     and_bases, qualifier_suffix_groups, refinements)
            if not ok:
                _mark_unclassifiable(term_pos, value_term)

        if i == 0:
            first_conjunct_bad = (not ok) if conjunct_bad_override is None else conjunct_bad_override

    qual_variants, qual_degraded = _finalize_qualifier_combinations(
        qualifier_suffix_groups, qualifiers_cfg)
    if qual_degraded:
        partial = True
        refinements.append(
            f"more than {_MAX_QUALIFIER_COMBOS} qualifier-OR combinations were "
            f"possible here -- truncated to {_MAX_QUALIFIER_COMBOS}; the door "
            f"list is partial")

    if nested_or_groups:
        # Mirrors
        # _finalize_qualifier_combinations' own cap -- this cartesian
        # product grows with the number of nested-OR groups found
        # (six sibling 2-way OR groups AND-ed together enumerate 64
        # doors), so it is capped at the
        # SAME _MAX_QUALIFIER_COMBOS; truncating past it sets partial
        # and names the cap, the identical posture the qualifier-OR
        # side has -- never silently pretend the excess
        # combinations don't exist.
        #
        # The cap is checked against the normalized list, never the RAW
        # cartesian product: two identical OR-groups combine into a mix
        # of duplicate part-sets and real distinct ones, and truncating
        # the RAW list before the set-spelling/absorption normalization
        # would let duplicates crowd out real, distinct bases that would
        # otherwise have survived. _normalize_door_list is applied to
        # the RAW combos BEFORE the cap is checked, so the cap only
        # fires on the TRUE unique count.
        combos = [[]]
        for group in nested_or_groups:
            combos = [c + [g] for c in combos for g in group]
        base_alternatives = _normalize_door_list(["+".join(parts) for parts in combos])
        and_suffix = "".join(f"+{b}" for b in and_bases)
        base_degraded = len(base_alternatives) > _MAX_QUALIFIER_COMBOS
        if base_degraded:
            base_alternatives = base_alternatives[:_MAX_QUALIFIER_COMBOS]
            partial = True
            refinements.append(
                f"more than {_MAX_QUALIFIER_COMBOS} base-door OR combinations were "
                f"possible here -- truncated to {_MAX_QUALIFIER_COMBOS}; the door "
                f"list is partial")
    elif and_bases:
        base_alternatives = [and_bases[0]]
        and_suffix = "".join(f"+{b}" for b in and_bases[1:])
    elif (qualifier_suffix_groups and not partial
          and all("(" not in s for grp in qualifier_suffix_groups for s in grp)):
        # never fold a capture_scope suffix (scopeCan,
        # always rendered "tag(scope)" -- _match_qualifier_positive's own
        # documented contract) into a bare "public" base -- see the
        # matching guard in _parse_negated_conjunct's own single-term
        # tail for the full reasoning (a session capability check is not
        # a public request-shape check).
        base_alternatives = ["public"]
        and_suffix = ""
    else:
        base_alternatives = []
        and_suffix = ""

    doors = [f"{base}{and_suffix}{qv}" for base in base_alternatives for qv in qual_variants]
    return doors, refinements, partial, first_conjunct_bad


def _parse_positive_group(group_inner: str, value_group_inner: str,
                          access_gates_cfg: list, qualifiers_cfg: list,
                          base_offset: int, file_text: str,
                          bearer_idiom_vars=frozenset(), depth: int = 0):
    """The INNER text of a negated wrapping-paren door group.

    Java precedence, always -- GROUP_INNER (the POSITIVE,
    admitting form) is decomposed on top-level '||' FIRST into
    alternatives, THEN each alternative on '&&' into conjuncts
    (_decompose_and_level); parenthesised groups recurse. Splitting on
    '&&' first would be the wrong order: a compound like
    bearerOk(request) OR ((admin comparison OR isAuthorized(session))
    AND originOk(request)) would mis-attach +origin to bearer (a door it
    does not have) instead of only to staff.

    Returns (doors, refinements, partial, first_alt_unclassifiable):
      doors        -- ordered door strings, one per OR-alternative
                      (flattened -- semantic, not a
                      transcription).
      refinements  -- fully-formatted refinement strings.
      partial      -- True iff ANY term here (or nested below) could not
                      be classified.
      first_alt_unclassifiable -- True iff the FIRST OR-alternative
                      (source order) produced no door at all --
                      computed positionally on THIS decomposition, on
                      every path (the caller must not let a later,
                      classified alternative stand in for it).

    "produced no door at all"
    is ALSO not-bad when it is genuinely, cleanly empty -- alt_bad is
    False AND alt_partial is False (_decompose_and_level's own
    scoping-only-chain short-circuit returns exactly this triple, the
    SAME silent-no-op posture _is_ignorable_precondition_term already
    has at the single-term tail). Only an alternative that is EMPTY
    because something in it genuinely failed to classify (alt_partial
    True) still counts as unclassifiable here -- a clean, intentional
    no-op alternative must never fail the positional rule."""
    refinements: list = []
    partial = False
    first_alt_unclassifiable = False
    doors: list = []

    or_terms = _term_pairs(group_inner, value_group_inner, base_offset, "||")
    for i, (raw_alt, raw_alt_value, alt_pos) in enumerate(or_terms):
        alt_text = _strip_redundant_parens(raw_alt)
        alt_value = _strip_redundant_parens(raw_alt_value)
        alt_doors, alt_refs, alt_partial, alt_bad = _decompose_and_level(
            alt_text, alt_value, alt_pos, access_gates_cfg, qualifiers_cfg,
            file_text, bearer_idiom_vars, depth, group_inner)
        if i == 0:
            first_alt_unclassifiable = alt_bad or (not alt_doors and alt_partial)
        doors.extend(alt_doors)
        refinements.extend(alt_refs)
        partial = partial or alt_partial

    return doors, refinements, partial, first_alt_unclassifiable


def _parse_negated_conjunct(term: str, value_term: str, abs_pos: int,
                            access_gates_cfg: list, qualifiers_cfg: list,
                            file_text: str, bearer_idiom_vars=frozenset()):
    """One top-level AND-conjunct of an entry-gate negated condition --
    each conjunct is ONE alternative door (Shapes A/B/C outer level).
    Returns (doors, refinements, partial, first_alt_unclassifiable) --
    an unrecognized top-level conjunct is never silently dropped.

    NOT A OR NOT B (an OR of 2+ ALL-
    negated pieces) is CONJUNCTIVE by De Morgan (equivalent to NOT of
    (A AND B)) -- the same single door as if it had been written with
    the parens. Checked BEFORE the ordinary single-negation paths below.

    Checked BEFORE even
    that -- a refusing OR ALL of whose pieces are value-validation
    shapes (`type == null ||
    !TYPES.containsKey(type)`) is validation, not a gate, regardless of
    each piece's own polarity (the De Morgan branch above requires
    EVERY piece to start with '!'; a bare `type == null` never does, so
    without this earlier check the whole OR would fall through
    unclassified to the tail below, which only ever sees ONE term at a
    time).

    A piece need not
    itself start with '!' to participate in this De Morgan combine -- a
    configured contains: needle match IS the refusing form directly
    (e.g. `if (accessTier(session) < 2 || !isAuthorized(session))
    {403}`: refuse if EITHER fails, i.e. admit iff BOTH -- the SAME
    conjunctive door as if it had been written with an explicit
    negation). A piece qualifies here when it EITHER starts with '!' OR
    matches a configured contains: needle directly -- never a bare
    positive term of any other shape, which stays
    unclassifiable (a narrow, named exemption, never a
    general "positive pieces are OK" relaxation of the rule)."""
    or_pieces = _term_pairs(term, value_term, abs_pos, "||")
    if len(or_pieces) > 1 and all(
            _is_value_validation_piece(t, v, file_text) for t, v, _p in or_pieces):
        return [], [], False, False

    def _qualifies_for_de_morgan_combine(t: str, v: str) -> bool:
        if t.startswith("!"):
            return True
        # a COMPOUND positive piece (its own top-level &&/|| structure,
        # or a parenthesized group wrapping one -- `(someUnknownB(y) &&
        # session.getAttribute("memberSignedIn") != null)`) must never
        # qualify via a flat needle-SUBSTRING match against its own
        # still-compound text -- a real base's needle merely appearing
        # SOMEWHERE inside a larger, undecomposed group would silently
        # match the whole piece, dropping every OTHER conjunct in that
        # group (an unclassifiable one included) with no partial at
        # all. A compound piece is EXCLUDED here so it falls through to
        # the mixed-OR fallback below, which recurses it through full
        # decomposition instead.
        t_stripped = t.strip()
        if (len(_split_top_level_spans(t_stripped, "&&")) > 1
                or len(_split_top_level_spans(t_stripped, "||")) > 1):
            return False
        if t_stripped.startswith("("):
            group = _capture_balanced_from(t_stripped, 0, "(", ")")
            if group is not None and group.strip() == t_stripped:
                return False
        return _match_contains_needle_in_term(t, v, access_gates_cfg) is not None

    if len(or_pieces) > 1 and all(_qualifies_for_de_morgan_combine(t, v) for t, v, _p in or_pieces):
        and_bases: list = []
        qualifier_suffix_groups: list = []
        refinements: list = []
        any_bad = False
        first_bad = False
        for i, (t, v, p) in enumerate(or_pieces):
            if t.startswith("!"):
                pos_body = t[1:].strip()
                pos_value = v[1:].strip()
            else:
                # a needle-matched POSITIVE piece IS already the
                # refusing form -- never itself negated further.
                pos_body = t.strip()
                pos_value = v.strip()
            ok = _classify_leaf_term(pos_body, pos_value, p, access_gates_cfg, qualifiers_cfg,
                                     file_text, bearer_idiom_vars, and_bases,
                                     qualifier_suffix_groups, refinements)
            if not ok:
                refinements.append(_unclassifiable_refinement(file_text, p, pos_value))
                any_bad = True
            if i == 0:
                first_bad = not ok
        if not and_bases:
            return [], refinements, True, True
        qual_variants, degraded = _finalize_qualifier_combinations(
            qualifier_suffix_groups, qualifiers_cfg)
        if degraded:
            any_bad = True
            refinements.append(
                f"more than {_MAX_QUALIFIER_COMBOS} qualifier-OR combinations were "
                f"possible here -- truncated to {_MAX_QUALIFIER_COMBOS}; the door "
                f"list is partial")
        base0 = and_bases[0]
        suffix = "".join(f"+{b}" for b in and_bases[1:])
        doors = [f"{base0}{suffix}{qv}" for qv in qual_variants]
        return doors, refinements, any_bad, first_bad

    if len(or_pieces) > 1:
        # a MIXED or -- not every piece qualifies for the De Morgan
        # conjunctive combine above (e.g. `!A || (B && C)`, where "A"
        # is a bare negated piece but "(B && C)" is a parenthesized
        # group with no leading '!' of its own). The single-term tail
        # below blindly strips ONE leading '!' off the WHOLE raw TERM
        # and then tries a needle SUBSTRING match against that entire,
        # still-compound text. When a real base (C) happens to share a
        # configured contains: needle, that substring match would fire
        # on the FULL "A || (B && C)" blob, silently collapsing the
        # whole OR to just C's label -- dropping A and the
        # genuinely-unclassifiable B with NO partial at all. So every
        # piece is routed back through THIS
        # SAME function recursively instead -- each piece decomposes on
        # its own merits (a parenthesized group recurses through the
        # full recursive decomposition, a bare call/needle/qualifier term
        # classifies directly, anything else is marked unclassifiable
        # with a line-named refinement) -- and the pieces' own doors
        # are OR'd together (extended), exactly that same recursive algebra.
        doors: list = []
        refinements: list = []
        any_bad = False
        first_bad = False
        for i, (t, v, p) in enumerate(or_pieces):
            d, r, pt, bad = _parse_negated_conjunct(t, v, p, access_gates_cfg, qualifiers_cfg,
                                                     file_text, bearer_idiom_vars)
            doors.extend(d)
            refinements.extend(r)
            any_bad = any_bad or pt or bad
            if i == 0:
                # An empty D here can mean a GENUINE failure (bad=True)
                # or a SAFE, intentional no-op (an ignorable NPE-guard
                # piece like "session == null", bad=False) -- only the
                # former should ever force the fail-closed label.
                first_bad = bad
        return doors, refinements, any_bad, first_bad

    body = term[1:].strip() if term.startswith("!") else term.strip()
    value_body = value_term[1:].strip() if value_term.startswith("!") else value_term.strip()
    # A top-level negated string-literal equality
    # whose other operand is request-parameter-derived is value
    # validation, not a gate -- silently contributes NOTHING (no door,
    # no refinement, never partial, never "first branch unclassifiable"),
    # the same posture _is_ignorable_precondition_term already has for
    # an ordinary NPE-guard precondition.
    if (_is_ignorable_precondition_term(body)
            or _is_value_validation_piece(body, value_body, file_text)):
        return [], [], False, False
    if body.startswith("("):
        group = _capture_balanced_from(body, 0, "(", ")")
        if group is not None and group.strip() == body.strip():
            return _parse_positive_group(group[1:-1], value_body[1:-1],
                                         access_gates_cfg, qualifiers_cfg,
                                         abs_pos, file_text, bearer_idiom_vars)
    m = _LEADING_CALL_RX.match(body)
    if m:
        for rule in access_gates_cfg or []:
            if rule.get("negated_call") == m.group(1):
                return [rule["label"]], [], False, False
    # The contains-needle gate rule: a configured contains: needle in this
    # REFUSING branch's own condition classifies it as a door of that
    # base -- checked on BODY (already stripped of any leading '!'),
    # since a contains: marker is polarity-agnostic by design and this
    # is often a directly-refusing POSITIVE comparison to begin with
    # (such as `accessTier(session) < 2`, never
    # `!ADMIT`).
    needle_base = _match_contains_needle_in_term(body, value_body, access_gates_cfg)
    if needle_base is not None:
        return [needle_base], [], False, False
    if _BARE_IDENT_RX.match(body) and body in bearer_idiom_vars:
        return [bearer_idiom_vars[body]], [], False, False
    # A standalone
    # method-literal comparison is REQUEST-SHAPE validation, never a
    # door by itself -- checked BEFORE the general qualifier fold below,
    # since "post" is the one configured qualifier tag this rule
    # deliberately excludes from ever standing alone as a public+post
    # door (it still folds normally as a SUFFIX onto an EXISTING door
    # via the main loop's fold, which is a wholly separate path).
    if _is_solely_method_literal(value_body):
        return [], [], False, False
    # a solitary top-level negated call to any OTHER
    # CONFIGURED QUALIFIER (origin/csrf/scopeCan -- never the method-literal
    # "post" tag, excluded just above), with nothing else at this level,
    # is a public+<q> door -- never partial, never a refinement. Mirrors
    # _classify_leaf_term's own qualifier branch (the AND-level path
    # already reuses it via _decompose_and_level); this single-negated-
    # term tail does not route through _classify_leaf_term, so it
    # matches the qualifier itself: a bare `if (!originOk(request))` is
    # classified here and never reaches the unclassifiable fallback below.
    suffix, runtime_tag, raw_args = _match_qualifier_positive(body, value_body, qualifiers_cfg)
    # A resolved capture_scope suffix always embeds its scope as
    # "tag(scope)" (_match_qualifier_positive's own documented contract)
    # -- never bare. A capture_scope qualifier (scopeCan) names a SESSION
    # capability, not a request-shape/origin check: the qualifier
    # fixture set names only origin/csrf, deliberately never scopeCan, so a
    # standalone scopeCan(...) stays unclassifiable here (the fold path
    # handles it correctly when a REAL base credential precedes it).
    if suffix is not None and "(" not in suffix:
        return [f"public+{suffix}"], [], False, False
    if runtime_tag is not None:
        return [], [_runtime_scope_note(runtime_tag, raw_args)], False, False
    # A BARE,
    # unparenthesized scoping literal reaches THIS tail directly (no &&
    # of its own at all, so it never goes near _decompose_and_level's
    # own single-term check) -- `"staff".equals(h.key) || !bearerOk(
    # request)`'s first OR-piece, one atomic term, is exactly this
    # shape. Checked on the ORIGINAL TERM's own polarity (never on the
    # already-'!'-stripped BODY) -- a NEGATED scoping comparison
    # (`!"staff".equals(h.key)`) is a real, meaningful refusing
    # condition in its own right, never scoping-invisible; only the
    # bare POSITIVE form is the multi-purpose-endpoint discriminator
    # the scoping rule means. Silent, no refinement, never partial -- the SAME
    # posture the bare top-level positive conditional and the
    # chain-level check both already have, reached here via the SAME
    # shared recognizer (_is_unclassified_scoping_literal) so the
    # qualifier/needle precedence is identical by construction.
    if not term.startswith("!") and _is_unclassified_scoping_literal(
            body, value_body, access_gates_cfg, qualifiers_cfg, file_text, bearer_idiom_vars):
        return [], [], False, False
    return [], [_unclassifiable_refinement(file_text, abs_pos, value_body)], True, True


def _describe_method_graduated_refinement(term_pairs: list, qualifiers_cfg: list) -> str | None:
    """The method-graduated shape:
    a SECOND, sibling entry-gate-shaped `if`
    whose own conjuncts name no base credential at all -- only a method
    check plus a further qualifier requirement. Named as a refinement,
    never a door.

    A
    refinement never asserts a mechanism the engine did not actually
    measure on THIS if -- returns None (never a generic placeholder
    sentence) unless a method literal, a `scopeCan(` call, or a configured
    qualifier call was genuinely found among this if's own conjuncts."""
    method_name = None
    scope_tag = None
    scope_value = None
    measured = False
    for c, vc, _pos in term_pairs:
        body = c[1:].strip() if c.startswith("!") else c.strip()
        value_body = vc[1:].strip() if vc.startswith("!") else vc.strip()
        lit = _extract_method_literal(value_body)
        if lit is not None:
            measured = True
            if method_name is None:
                method_name = lit
        # a scope-capturing qualifier is recognised from the scan config, not
        # from a hardcoded call name -- the emitted tag is whatever the config
        # named it (qualifiers[].tag), so the engine carries no one codebase's
        # own vocabulary.
        for rule in qualifiers_cfg or []:
            call = rule.get("call")
            if call is None:
                continue
            if call in body:
                measured = True
            if (rule.get("capture_scope") and scope_tag is None
                    and _config_call_at_start(body, call)):
                measured = True
                scope_tag = rule["tag"]
                scope_value = (_capture_qualifier_scope(value_body, call)
                               or "a runtime-chosen scope")
    if not measured:
        return None
    if method_name and scope_tag:
        return (f"non-{method_name} requests additionally require "
               f"{scope_tag}({scope_value}) beyond the entry gate (method-graduated).")
    return ("an additional, method-graduated check beyond the entry gate "
           "governs a subset of requests on this branch.")


def _inpage_write_door_refinement(struct_text: str, blanked_text: str,
                                  primary_span: tuple, access_gates_cfg: list,
                                  qualifiers_cfg: list, existing_doors: list):
    """The in-page write-door shape:
    a further negated-refusal check
    NESTED deeper than the unit's own entry gate (inside a request-method
    branch, say) can narrow one further operation. It never contributes
    a new alternative ENTRY door ("the gate answers...
    entry, not full authorization").

    Three rules:
      1. Emit only when NESTING is measured -- a SIBLING `if` at the
         same top level as the entry gate is not "in-page" narrowing at
         all; `_nested_inside_control_block` must confirm it.
      2. The wording never claims "narrower"/"write-scoped" unless a
         method literal or a scopeCan scope was genuinely measured on this
         candidate's OWN conjuncts -- a base-only re-check earns no
         refinement prose.
      3. A base credential named here that is NOT already among
         EXISTING_DOORS' own bases is a conjunctive AND, never a
         prose-only mention -- the caller applies it as a `+<base>`
         suffix on every existing door.

    Returns (refinement, extra_base_suffix): REFINEMENT is prose (or
    None) describing genuinely measured narrowing; EXTRA_BASE_SUFFIX is
    a base label (or None) the caller conjunctively suffixes onto every door."""
    existing_bases = {_door_base(d) for d in existing_doors}
    for if_start, cond_start, cond_end in _all_if_condition_spans(struct_text):
        if cond_start <= primary_span[0]:
            continue                      # only look AFTER the entry gate
        if not _nested_inside_control_block(struct_text, if_start):
            continue                      # never a bare sibling
        if _is_else_arm(struct_text, if_start):
            continue
        body_span = _body_after_condition_span(struct_text, cond_end)
        if body_span is None:
            continue
        body_struct = struct_text[body_span[0]:body_span[1]]
        body_blanked = blanked_text[body_span[0]:body_span[1]]
        if not _refusal_marker_present(body_struct, body_blanked):
            continue
        cond_inner = _strip_redundant_parens(struct_text[cond_start + 1:cond_end - 1])
        value_inner = _strip_redundant_parens(blanked_text[cond_start + 1:cond_end - 1])
        conjuncts = _condition_conjuncts(cond_inner)
        value_conjuncts = _condition_conjuncts(value_inner)
        found_base = None
        method_name = None
        scope_tag = None
        scope_value = None
        for conjunct, value_conjunct in zip(conjuncts, value_conjuncts):
            m = re.match(r"^!\s*([A-Za-z_][\w.]*)\s*\(", conjunct.strip())
            if m:
                for rule in access_gates_cfg or []:
                    if rule.get("negated_call") == m.group(1):
                        found_base = rule["label"]
                        break
                continue
            body = conjunct[1:].strip() if conjunct.startswith("!") else conjunct.strip()
            value_body = (value_conjunct[1:].strip() if value_conjunct.startswith("!")
                         else value_conjunct.strip())
            lit = _extract_method_literal(value_body)
            if lit is not None and method_name is None:
                method_name = lit
            for rule in qualifiers_cfg or []:
                call = rule.get("call")
                if (call is not None and rule.get("capture_scope")
                        and scope_tag is None
                        and _config_call_at_start(body, call)):
                    sv = _capture_qualifier_scope(value_body, call)
                    if sv is not None:
                        scope_tag = rule["tag"]
                        scope_value = sv
        if found_base is None and method_name is None and scope_tag is None:
            continue                      # nothing measured on this candidate at all
        extra_base_suffix = (found_base if found_base and found_base not in existing_bases
                            else None)
        if method_name and scope_tag:   # wording only when measured
            refinement = (f"non-{method_name} requests additionally require "
                         f"{scope_tag}({scope_value}) beyond the entry gate "
                         f"(method-graduated).")
        elif method_name or scope_tag:
            refinement = ("an additional, method-graduated check beyond the "
                         "entry gate governs a subset of requests on this "
                         "branch.")
        else:
            refinement = None             # base-only, nothing narrower measured
        if refinement is not None or extra_base_suffix is not None:
            return refinement, extra_base_suffix
    return None, None


def _fold_qualifiers_from_conjuncts(term_pairs: list, qualifiers_cfg: list):
    """A second, sibling entry-gate-shaped `if` whose conjuncts are ALL
    qualifier-only checks (no base call, nothing unrecognized) --
    a unit can write its entry gate as TWO
    separate, sequential ifs (bare `!isAuthorized(session)`, then
    immediately `!scopeCan(session, "archive")`) rather than one grouped
    condition, and the same holds for a single,
    non-literal-scope scopeCan check. The engine treats the
    COMBINED result as one door (e.g. `staff+scopeCan(archive)`), so
    this if FOLDS into the primary door(s) instead of becoming a
    refinement (see _resolve_pattern_doors' own consecutive-folding
    loop: every consecutive such if folds, not just
    one).

    A
    method-literal term folds as ITS OWN configured qualifier (e.g.
    method_equals: "POST" -> +post) via the SAME _match_qualifier_
    positive call every other qualifier term already uses -- no special-
    cased early abort on "any method literal present." A method literal
    that matches NO configured qualifier still ends the fold (falls
    through to the method-graduated refinement instead) -- a
    method-graduated shape (a further `if` checking
    "GET", never configured) must stay a refinement, not silently fold.

    Returns (suffixes, refinements, ok) -- ok=False means this if's
    shape does not qualify for folding at all."""
    suffixes: list = []
    refinements: list = []
    for term, value_term, _pos in term_pairs:
        body = term[1:].strip() if term.startswith("!") else term.strip()
        value_body = value_term[1:].strip() if value_term.startswith("!") else value_term.strip()
        suffix, runtime_tag, raw_args = _match_qualifier_positive(body, value_body, qualifiers_cfg)
        if suffix is not None:
            suffixes.append(suffix)
        elif runtime_tag is not None:
            refinements.append(_runtime_scope_note(runtime_tag, raw_args))
        else:
            return [], [], False
    if not suffixes and not refinements:
        return [], [], False
    return suffixes, refinements, True


_RESULTSET_NEXT_RX = re.compile(r"^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*\.next\(\)\Z")


def _has_only_benign_unclassifiable_conjuncts(term_pairs: list, file_text: str = "") -> bool:
    """True iff EVERY conjunct here is exempt from the gate rule's
    fail-closed escalation, by SHAPE, never by "is this call configured":

    1. A bare identifier (`!VAR`) -- Shape D's own separate,
       authoritative fallback territory, since the main loop's own
       per-conjunct classifier only understands calls, never a bare
       variable name.
    2. A negated method-literal comparison (`!"POST".equals(request.
       getMethod())`) -- REQUEST-SHAPE validation (recognized via the
       SAME shape `_extract_method_literal` uses for a qualifier's own
       method_equals rule), never a gate and never an escalation,
       REGARDLESS of whether a real door happens to accompany it in
       this same `if` (a standalone method guard is still just a
       method guard). This check is ANCHORED (fullmatch on the whole
       conjunct, never `_extract_method_literal`'s own unanchored
       `.search()`) -- an unanchored match would let a method
       literal embedded ANYWHERE inside a much larger compound conjunct
       (`!("POST".equals(request.getMethod()) && someUnknown(request))`)
       exempt the WHOLE compound, laundering `someUnknown` to `public`
       with no partial at all. Inside a compound, the literal is
       classified on its own (as the `+post` qualifier of that
       alternative, via _classify_leaf_term/_match_qualifier_positive)
       and every OTHER conjunct is classified on its own too -- this
       exemption only fires when the term IS solely that one
       comparison.
    3. A negated `.next()` call (`!rs.next()`, `!__res.next()`) --
       RESOURCE-EXISTENCE validation, the standard JDBC ResultSet
       idiom for "no row found" (`if (!rs.next()) {
       response.sendError(404, "record not found"); return; }`) -- a
       "record does not exist" refusal, never an access-control decision,
       regardless of the receiver variable's own name.
    4. A negated string-literal equality whose other
       operand is request-parameter-derived -- value validation, never
       a gate, never an escalation (the whole term contributes nothing
       at all, never even a door -- see _is_parameter_derived_value_
       validation_term).

    A well-formed call whose name is not in this config's OWN
    access_gates vocabulary is NOT exempt: reading it as an ordinary
    "public by this reader's own vocabulary" verdict would turn `if
    (!someUnknownCheck(req)) { res.setStatus(403); return; }`
    into `gate: public`, route live, no partial, on a REAL hard
    refusal. An unconfigured call in negated position,
    refusing with a hard marker, IS the unclassifiable case and MUST
    escalate -- the refinement naming the call verbatim (with its line)
    is exactly how you learn which name to add to your own
    `access_gates` vocabulary. A resolved vocabulary gap is a config
    task for you; an UNRESOLVED one must never silently read as
    public."""
    for term, value_term, _p in term_pairs:
        body = term[1:].strip() if term.startswith("!") else term.strip()
        value_body = (value_term[1:].strip() if value_term.startswith("!")
                     else value_term.strip())
        if _BARE_IDENT_RX.match(body):
            continue
        if _is_solely_method_literal(value_body):
            continue
        if _RESULTSET_NEXT_RX.match(body):
            continue
        if _is_value_validation_piece(body, value_body, file_text):
            continue
        return False
    return True


def _is_solely_method_literal(value_body: str) -> bool:
    """The method-literal escalation exemption applies only when the
    TERM IS SOLELY the method comparison -- `.fullmatch()`, never
    `_extract_method_literal`'s own `.search()` (which can find a
    method-literal comparison EMBEDDED deep inside a much larger
    compound term, incorrectly exempting the whole compound including
    its other, genuinely unclassifiable conjuncts)."""
    stripped = value_body.strip()
    return bool(_METHOD_EQUALS_RX_A.fullmatch(stripped)
               or _METHOD_EQUALS_RX_B.fullmatch(stripped))


def _resolve_pattern_doors(blanked_text: str, access_gates_cfg: list,
                           qualifiers_cfg: list, bearer_idiom_cfg: dict | None = None, *,
                           call_scan_text: str | None = None):
    """Door decomposition for a DIRECT (non-include-derived) negated-
    refusal entry gate -- see the module section banner above for the
    bounded shape list. Returns (doors, refinements, partial,
    first_branch_unclassifiable):
      partial                     -- True iff ANYTHING here could not
                                      be classified.
      first_branch_unclassifiable -- True iff the FIRST source-order
                                      alternative of the winning entry
                                      gate could not itself be classified
                                      (even though a LATER alternative
                                      was) -- the legacy `gate` field must
                                      never silently stand in the second-
                                      classified door for the first. The gate
                                      rule extends this: an EARLIER
                                      refusing `if` that was entirely
                                      unclassifiable (found no door of its
                                      own at all) ALSO forces this True
                                      for whatever LATER gate/fallback
                                      eventually wins, so the legacy label
                                      never silently stands in for that
                                      earlier, silently-skipped branch
                                      either.

    An entry-gate refusing `if` whose OWN conjuncts were ALL
    unclassifiable is never silently dropped just because no winner has
    been found yet -- its partial/refinement evidence ACCUMULATES and
    survives even the eventual no-doors return (resolve_access_doors), so
    a unit gated ONLY by such a check never fails OPEN to the legacy
    classifier's "public" default."""
    # This early-out accepts a contains: rule as well as a negated_call
    # one (a contains: needle participates in the decomposer's own term
    # classification, not only the legacy file-wide fallback) -- a
    # config carrying ONLY contains:-based access_gates rules (no
    # negated_call at all) must still reach the main loop below, or a
    # unit gated solely by such rules would silently skip decomposition
    # entirely.
    if (not any(r.get("negated_call") or r.get("contains") for r in (access_gates_cfg or []))
            and not bearer_idiom_cfg):
        return [], [], False, False
    scan_text = call_scan_text if call_scan_text is not None else blanked_text
    struct_text = (call_scan_text if call_scan_text is not None
                  else _struct_text_fallback(blanked_text))
    # A negated call to a helper DECLARED IN THIS UNIT is classified by
    # the door evidence in its own body -- synthetic {label,
    # negated_call} rules, appended to a LOCAL COPY of access_gates_cfg,
    # so every EXISTING consumer (the base-call matcher below,
    # classify_access_gate) picks the classification up for free.
    local_extra_rules, local_no_door_lines = _local_helper_declarations(
        struct_text, access_gates_cfg, bearer_idiom_cfg)
    if local_extra_rules:
        access_gates_cfg = list(access_gates_cfg or []) + local_extra_rules
    # computed once per unit, same reuse-first shape as
    # local_extra_rules just above -- every helper this unit declares
    # whose OWN body is itself a hard refusal.
    local_hard_refusal_helpers = _locally_declared_hard_refusal_helpers(struct_text)
    bearer_idiom_vars = dict(_bearer_idiom_vars(struct_text, bearer_idiom_cfg))
    # The "assignment tracking" extension: a boolean variable assigned
    # (anywhere in the unit) from a call this unit's own (possibly just-
    # augmented) access_gates_cfg now recognizes, or directly from the
    # bearer_idiom compare_call pattern, rides the SAME bare-identifier
    # lookup every other classified name already uses.
    bearer_idiom_vars.update(
        _classified_boolean_vars(struct_text, access_gates_cfg, bearer_idiom_cfg))

    doors: list = []
    refinements: list = []
    partial = False
    first_branch_unclassifiable = False
    primary_span: tuple | None = None
    folding = False   # stays True while consecutive sibling ifs keep folding
    saw_doorless_refusing_gate = False   # a refusing entry gate had no classifiable door

    for if_start, cond_start, cond_end in _all_if_condition_spans(struct_text):
        if not _is_entry_gate_if(struct_text, if_start, cond_start, cond_end,
                                 blanked_text, access_gates_cfg):
            continue
        body_span = _body_after_condition_span(struct_text, cond_end)
        if body_span is None:
            continue
        body_struct = struct_text[body_span[0]:body_span[1]]
        body_blanked = blanked_text[body_span[0]:body_span[1]]
        if not _refusal_marker_present(body_struct, body_blanked):
            continue
        cond_inner = _strip_redundant_parens(scan_text[cond_start + 1:cond_end - 1])
        value_inner = _strip_redundant_parens(blanked_text[cond_start + 1:cond_end - 1])
        term_pairs = _term_pairs(cond_inner, value_inner, cond_start + 1, "&&")
        found_doors: list = []
        found_refs: list = []
        found_partial = False
        per_conjunct_doors: list = []
        first_conjunct_bad = False
        for i, (term, value_term, abs_pos) in enumerate(term_pairs):
            d, r, p, bad = _parse_negated_conjunct(term, value_term, abs_pos,
                                              access_gates_cfg, qualifiers_cfg,
                                              blanked_text, bearer_idiom_vars)
            per_conjunct_doors.append(d)
            if i == 0:
                # the PRECISE, recursively-computed
                # first-alternative signal from _parse_negated_conjunct
                # itself: it is set when a wrapped nested group's OWN
                # first sub-alternative fails while a LATER one inside
                # the SAME conjunct succeeds, a case a bare "did
                # conjunct 0 produce zero doors total" test would miss.
                first_conjunct_bad = bad or not d
            found_doors.extend(d)
            found_refs.extend(r)
            found_partial = found_partial or p

        if found_doors and not doors:
            doors = found_doors
            refinements.extend(found_refs)
            partial = partial or found_partial
            if first_conjunct_bad or saw_doorless_refusing_gate:
                first_branch_unclassifiable = True
            primary_span = (cond_start, cond_end)
            folding = True
        elif doors and folding:
            # keep folding EVERY consecutive
            # qualifier-only sibling if, not just one. Tried BEFORE
            # the found_doors branches below: a
            # purely-qualifier-only sibling if also produces its own
            # non-empty found_doors (a lone "public+q" door, the
            # single-term classification) -- without trying the fold
            # first, that would either spawn a spurious second "public+q"
            # door instead of accumulating onto the running one, or (a
            # sibling whose qualifier the fold helper ALSO recognizes,
            # e.g. a bare "POST".equals(...) method-literal fold) get
            # silently dropped, since none of the found-doors branches
            # below know how to merge onto an EXISTING door set.
            #
            # The fold shortcut is
            # tried ONLY when FOUND_DOORS (the standard decomposition,
            # already computed above, the SAME path a primary branch
            # uses) sees at most ONE alternative here. A qualifier-OR
            # guard -- `if (!originOk(request) &&
            # !csrfOk(request, response))` -- decomposes to TWO
            # alternatives (['public+origin', 'public+csrf'], the SAME
            # decomposition a primary branch gets) -- AND-folding
            # both together unconditionally, before found_doors is ever
            # consulted, would collapse a real OR into a false conjunction
            # (['staff+origin+csrf'] instead of ['staff+origin',
            # 'staff+csrf']). When found_doors already holds 2+
            # alternatives, the fold shortcut is skipped entirely and
            # the distribution below handles it -- nothing about
            # a guard's meaning depends on its position. The fold
            # shortcut stays the ONLY path for shapes standard
            # decomposition exempts to empty (the method-literal "post"
            # fold), which is exactly the len(found_doors) <= 1
            # case.
            if len(found_doors) <= 1:
                suffixes, fold_refs, ok = _fold_qualifiers_from_conjuncts(term_pairs, qualifiers_cfg)
                if ok:
                    # fold path: re-canonicalize through the door's
                    # OWN existing suffixes rather than blindly
                    # concatenating.
                    doors = [_recanonicalize_door_suffixes(d, suffixes, qualifiers_cfg)
                            for d in doors]
                    refinements.extend(fold_refs)
                    continue
            # A REAL base credential arriving AFTER a purely-qualifier-only
            # "public+q" streak must REPLACE "public" as the
            # door's own base, carrying every qualifier already
            # accumulated -- never silently dropped just because it
            # isn't itself a foldable QUALIFIER. Sequential refusing
            # guards CONJOIN (every one of them must pass to admit):
            # a unit may run an origin check's qualifier-only if BEFORE
            # an authorization check's base guard, and the qualifier
            # alone (['public+origin']) must never claim the door before
            # the base guard is read -- that would drop the role the
            # base guard names and leave the unit fail-open to public. Fires
            # ONLY when every CURRENT door is still bare "public"/
            # "public+..." (no real base has claimed it yet) and this
            # sibling resolves to EXACTLY one door of its own (a genuine
            # single conjunct, never an OR-alternative's own cartesian
            # split, which must keep its own separate-alternatives
            # shape instead of being absorbed).
            if (found_doors
                    and all(d == "public" or d.startswith("public+") for d in doors)):
                # FOUND_DOORS may itself carry 2+ alternatives
                # (a second guard that is an OR of bases/needles) --
                # every alternative replaces "public" on every existing
                # door, distributing rather than only ever using
                # found_doors[0]. Capped the same way the
                # nested-OR cartesian is.
                combined = []
                for fd in found_doors:
                    new_base, *new_suffixes = fd.split("+")
                    combined.extend(_recanonicalize_door_suffixes(
                                        new_base + "".join(f"+{s}" for s in d.split("+")[1:]),
                                        new_suffixes, qualifiers_cfg)
                                    for d in doors)
                # normalize (set-spelling
                # + absorption) BEFORE checking the cap, never after --
                # see _decompose_and_level's own
                # nested-OR cartesian for the full reasoning.
                combined = _normalize_door_list(combined)
                degraded = len(combined) > _MAX_QUALIFIER_COMBOS
                doors = combined[:_MAX_QUALIFIER_COMBOS] if degraded else combined
                refinements.extend(found_refs)
                partial = partial or found_partial
                if degraded:
                    partial = True
                    refinements.append(
                        f"more than {_MAX_QUALIFIER_COMBOS} base-door OR combinations were "
                        f"possible here -- truncated to {_MAX_QUALIFIER_COMBOS}; the door "
                        f"list is partial")
                continue
            # A SECOND REAL base credential (the sibling case to the single-real-door path
            # just above, where the RUNNING doors are already real
            # bases, never bare "public") also conjoins, as a +<base>
            # suffix on every existing door -- never silently narrowed
            # to the first base alone. Example shapes: `if
            # (!isAuthorized(session)) {401} if (accessTier(session) <
            # 2) {403}` (BOTH must pass to admit) -> staff+owner, and
            # its mirror (owner then staff) -> owner+staff; two
            # sequential contains-needle bases (accessTier then a
            # session.getAttribute("memberSignedIn") guard) ->
            # owner+session. Same single-real-door gating as the single-base path
            # (an OR-alternative's own cartesian split keeps its
            # separate-alternatives shape, never absorbed here).
            if found_doors:
                # a second sequential guard that is
                # itself an OR of bases/needles (FOUND_DOORS carrying
                # 2+ alternatives, e.g. `if (accessTier(session) < 2
                # && session.getAttribute("memberSignedIn") == null)
                # {403}` -- admits iff owner OR session) must DISTRIBUTE
                # across every accumulated door, never keeping only the
                # first alternative
                # (_conjoin_second_base_onto_doors applied once per
                # FOUND_DOORS alternative, results unioned). Capped the
                # same way the nested-OR cartesian is.
                combined = []
                for fd in found_doors:
                    new_base, *new_suffixes = fd.split("+")
                    combined.extend(_conjoin_second_base_onto_doors(
                        doors, new_base, new_suffixes, qualifiers_cfg))
                # normalize (set-spelling
                # + absorption) BEFORE checking the cap, never after --
                # two identical sequential guards (`!isB1 && !isB2 &&
                # !isB3 && !isB4` twice) raw-distribute into 16 entries,
                # only 4 of them genuinely distinct after normalization
                # (['b1','b2','b3','b4']) -- capping the RAW 16 first
                # would let duplicate spellings crowd out b3/b4 and
                # set a spurious partial flag.
                combined = _normalize_door_list(combined)
                degraded = len(combined) > _MAX_QUALIFIER_COMBOS
                doors = combined[:_MAX_QUALIFIER_COMBOS] if degraded else combined
                refinements.extend(found_refs)
                partial = partial or found_partial
                if degraded:
                    partial = True
                    refinements.append(
                        f"more than {_MAX_QUALIFIER_COMBOS} base-door OR combinations were "
                        f"possible here -- truncated to {_MAX_QUALIFIER_COMBOS}; the door "
                        f"list is partial")
                continue
            folding = False   # the fold streak ends at the first non-foldable sibling
            if not found_doors:
                note = _describe_method_graduated_refinement(term_pairs, qualifiers_cfg)
                if note is not None:
                    refinements.append(note)
        elif not found_doors and doors:
            note = _describe_method_graduated_refinement(term_pairs, qualifiers_cfg)
            if note is not None:
                refinements.append(note)
        elif (not found_doors and not doors
              and not _has_only_benign_unclassifiable_conjuncts(term_pairs, blanked_text)
              and _hard_refusal_marker_present(body_struct, body_blanked,
                                              local_hard_refusal_helpers)):
            # Accumulate, never drop -- EXCEPT when every
            # conjunct is either a bare identifier (`!VAR`, which the
            # main loop's own per-conjunct classifier can never resolve
            # on its own -- that shape is Shape D's own, separate,
            # AUTHORITATIVE fallback below to judge; counting it here too
            # would flag ORDINARY Shape D units, including ones the
            # fallback correctly determines AREN'T gated at all, e.g. an
            # invalidated declaration binding, as doorless before the
            # fallback ever gets to render its own verdict) or an
            # unconfigured call name (a vocabulary gap this reader
            # already, deliberately, reads as "public" -- never a parse
            # failure). ALSO gated on a HARD refusal marker (never the
            # bare-return heuristic alone) -- see _hard_refusal_marker_
            # present: a bare `return;` refusal is ordinary client-side
            # JS defensive coding as often as it's a real JSP gate, and
            # escalating the former to `unverified` is a false security
            # finding, not an honest one.
            partial = partial or found_partial
            refinements.extend(found_refs)
            saw_doorless_refusing_gate = saw_doorless_refusing_gate or found_partial

    if not doors:
        fb_doors, fb_refs, fb_partial, fb_first_unclassifiable = _boolean_assignment_doors(
            struct_text, blanked_text, access_gates_cfg, qualifiers_cfg, bearer_idiom_vars)
        if fb_doors:
            doors = fb_doors
            refinements.extend(fb_refs)
            partial = partial or fb_partial
            first_branch_unclassifiable = (first_branch_unclassifiable
                                          or fb_first_unclassifiable
                                          or saw_doorless_refusing_gate)

    if doors and primary_span is not None:
        note, extra_base_suffix = _inpage_write_door_refinement(
            struct_text, blanked_text, primary_span, access_gates_cfg,
            qualifiers_cfg, doors)
        if extra_base_suffix is not None:
            # a further, conjunctively-AND-ed base credential
            # -- suffixed on EVERY existing door, never dropped.
            doors = [f"{d}+{extra_base_suffix}" for d in doors]
        if note is not None:
            refinements.append(note)

    # enrich any unclassifiable refinement whose verbatim names a
    # helper THIS unit itself declares (an extended refinement
    # wording), applied once here -- after every refinement for this
    # unit (including Shape D's own, merged in above) has already been
    # assembled.
    refinements = _enrich_local_helper_refinements(refinements, local_no_door_lines)
    return doors, _dedup_preserve_order(refinements), partial, first_branch_unclassifiable


def resolve_access_doors(blanked_text: str, access_gates_cfg: list,
                         qualifiers_cfg: list, include_gates_cfg: list,
                         default: str, *, routedness: str | None = None,
                         call_scan_text: str | None = None,
                         container_roles: list | None = None,
                         bearer_idiom_cfg: dict | None = None,
                         is_java_namespace: bool = True,
                         has_grammar: bool = True):
    """Resolves a unit's entry `gate` to
    an ORDERED LIST of alternative entry doors. Returns (access_gate,
    doors, refinements, doors_partial):
      - `access_gate` is the LEGACY single-label field -- "name the
        first door in source-evaluation order",
        DERIVED here as the first door's base credential whenever doors
        is non-empty -- UNLESS the gate rule applies (the pattern
        engine's own first source-order alternative was itself
        unclassifiable): then `access_gate` is the reserved fail-closed
        `unverified`, never the first CLASSIFIED door standing in for a
        branch that was actually first in the source.
      - `doors_partial`: True iff ANY alternative entry branch
        anywhere in this unit's resolution could not be classified -- a
        flag, never a grammar, greppable on the row/export.
      - `doors`/`refinements` are [] for internal/unverified/container-
        role/no-match units -- as classify_access_gate's routedness
        short-circuits and default fallthrough give.
      - IS_JAVA_NAMESPACE=False: access_gate is computed UNIVERSALLY per
        file BY DESIGN, "config-not-code" (pinned by test_m5_non_jsp_
        unit_with_a_genuinely_matched_gate_rule_still_shows_it):
        your own `contains:`/`negated_call`
        rule can legitimately match inside ANY file's content, and a
        plain .py/.js file with NOTHING matching still shows the
        harmless "public" default in symbols.py's own row -- ONLY the
        EXPORT layer (codelib.py's _JAVA_NAMESPACE_LANGS
        check) decides whether to surface a default-only, non-Java
        gate. Entry-gate DECOMPOSITION (the pattern engine,
        _resolve_pattern_doors, and everything it feeds -- doors/
        refinements/the gate rule partial tracking) is scoped to the
        JSP/Java namespace -- a plain .js/.css/.py/.sh/.sql file never
        reaches the pattern decomposer at all, so `partial` can never
        become True for one and the `unverified` fail-closed ESCALATION
        can never fire on one either. The classify_access_gate fallback
        itself, unlike the decomposer, is UNIVERSAL --
        it has no partial/escalation concept of its own, and a non-Java
        file's own genuine `contains:`/
        `negated_call` match (or lack of one, defaulting to `default`)
        is returned as is.
    Checked in order: routedness (never re-derived) > include_gates,
    ACCUMULATED over EVERY matching rule (no first-match short-
    circuit -- a page can inherit doors from one include and a
    narrowing refinement from another) > the pattern decomposer, which
    STILL runs on the includer's own text and MERGES its own doors/
    refinements in > the classify_access_gate fallback."""
    if routedness == "internal":
        return "internal", [], [], False
    if routedness == UNKNOWN_UNPARSEABLE_PATTERN:
        return "unverified", [], [], False
    if container_roles:
        return "container-role", [], [], False
    if not is_java_namespace:
        # skip ONLY the pattern decomposer/escalation --
        # classify_access_gate's own universal, config-not-code
        # matching (contains:/negated_call, "public" default) is
        # applies to every file, Java namespace or not.
        access_gate = classify_access_gate(blanked_text, access_gates_cfg, default,
                                           routedness=routedness, call_scan_text=call_scan_text,
                                           container_roles=container_roles,
                                           has_grammar=has_grammar)
        return access_gate, [], [], False

    include_doors: list = []
    include_refs: list = []
    for rule in include_gates_cfg or []:
        if rule["include"] not in blanked_text:
            continue
        for d in rule["doors"]:
            if d not in include_doors:
                include_doors.append(d)
        for r in rule.get("refinements") or []:
            if r not in include_refs:
                include_refs.append(r)

    pattern_doors, pattern_refs, partial, first_unclassifiable = _resolve_pattern_doors(
        blanked_text, access_gates_cfg, qualifiers_cfg, bearer_idiom_cfg,
        call_scan_text=call_scan_text)

    doors = list(include_doors)
    for d in pattern_doors:
        if d not in doors:
            doors.append(d)
    refinements = list(include_refs)
    for r in pattern_refs:
        if r not in refinements:
            refinements.append(r)

    # every engine-EMITTED door runs through the SAME validator a
    # config-authored door already must satisfy.
    sanitized = []
    for d in doors:
        safe, note = _sanitize_emitted_door(d)
        sanitized.append(safe)
        if note:
            refinements.append(note)
    doors = _dedup_preserve_order(sanitized)
    # the ONE final normalization seam --
    # set-spelling within each door, part-set dedup and absorption
    # across the list -- applied here, after every other path (include
    # doors, the pattern decomposer's own cartesian/fold/distribution)
    # has already contributed, so it benefits every one of them
    # uniformly.
    doors = _normalize_door_list(doors)
    refinements = _dedup_preserve_order(refinements)

    if doors:
        if include_doors or not first_unclassifiable:
            access_gate = _door_base(doors[0])
        else:
            access_gate = "unverified"   # first alternative unclassifiable
        return access_gate, doors, refinements, partial

    access_gate = classify_access_gate(blanked_text, access_gates_cfg, default,
                                       routedness=routedness, call_scan_text=call_scan_text,
                                       container_roles=container_roles,
                                       has_grammar=has_grammar)
    if partial and access_gate == default:
        # The pattern engine found a doorless, entirely-
        # unclassifiable entry-gate `if` (a real signal SOMETHING refuses
        # entry here), and the legacy single-label classifier ALSO found
        # nothing beyond its own fail-open DEFAULT (a shape it doesn't
        # recognize either -- test_m2_null_guard_before_negated_call is
        # the counter-example this guards against: when the legacy
        # classifier DOES independently resolve a real, non-default gate
        # via ITS OWN broader logic -- e.g. an OR'd null-guard the door
        # engine's own conjunct splitter doesn't decompose -- that answer
        # is trusted as-is, never overridden). `unverified` (the same
        # reserved fail-closed label used elsewhere) is the honest
        # answer in the genuine-failure case: never silently "public"
        # (or whatever DEFAULT names) when partial evidence says
        # otherwise. REFINEMENTS (already accumulated above) survive
        # this return too.
        return "unverified", [], refinements, True

    if access_gate != default:
        # a resolved
        # gate never ships an empty, unexplained door list. When the
        # legacy classifier's OWN winning rule is a plain `contains:`
        # marker (never entry-gate SHAPE understanding -- for example,
        # `if (!(session.getAttribute("memberSignedIn") != null))
        # {sendError(403); return;}` resolving to label "session"
        # via a contains rule), the door list names at least the base
        # that resolved it, plus a refinement stating HOW: the marker
        # text and the line it was found at -- exactly what lets a
        # reader (or you) tell a real entry-gate decomposition
        # apart from a legacy substring guess.
        match = _first_match_wins_marker(blanked_text, call_scan_text, access_gates_cfg)
        if match is not None and match[1] is not None:
            needle = match[1]
            pos = blanked_text.find(needle)
            marker_note = (f"matched by marker (`{needle}`) at "
                          f"L{_line_of(blanked_text, pos)}, not by "
                          f"entry-gate shape")
            return (access_gate, [access_gate],
                   _dedup_preserve_order(refinements + [marker_note]), partial)

    # the final fallback carries whatever partial/refinements were
    # ALREADY accumulated above (from the gate rule arm) -- never a
    # silently-reset [] / False, even when nothing further applies here.
    return access_gate, [], refinements, partial


def _webroot_relative_path(rel_path: str, webroot: str) -> str:
    """The text substituted for a
    routes[].url's `{path}` placeholder -- the path RELATIVE TO THE
    DECLARED WEBROOT, reusing _url_for_unit (the same webroot-join
    classify_routedness already uses, one definition of "relative to
    webroot" for the whole module) and stripping its leading "/". webroot
    "." returns rel_path itself, since _url_for_unit treats "." as "no
    webroot join at all". A file OUTSIDE the declared webroot has no
    webroot-relative form at all -- _url_for_unit returns None for it, and
    this falls back to rel_path as it is, so a file outside the webroot
    with a matching rule substitutes its full path."""
    url = _url_for_unit(rel_path, webroot)
    if url is None:
        return rel_path.replace("\\", "/")
    return url[1:]          # _url_for_unit always returns a "/"-prefixed url


def derive_route(rel_path: str, routes_cfg: list, webroot: str = ".") -> str | None:
    """Ordered, first-match-wins. `{path}` is the
    only placeholder (enforced at config load, not here). No
    matching rule means the same thing as a matching rule with
    `url: null`: not HTTP-reachable under the declared rules -- a claim,
    never an absent key. Rule MATCHING (routes_cfg[].match) runs
    against the FULL manifest path -- you write patterns
    against the tree you see.

    `{path}` substitutes the path RELATIVE
    TO THE DECLARED WEBROOT (_webroot_relative_path), not the full
    manifest path -- routedness (classify_routedness) answers whether a
    URL is REACHABLE; this answers what the URL TEXT is: under webroot
    "webapp", your URLs read "/atlas.jsp", never "/webapp/atlas.jsp".
    Webroot "." (the default) substitutes the full manifest path.

    A file OUTSIDE the declared
    webroot is unrouted, full stop -- ONE rule, checked here directly
    (via _url_for_unit, the same webroot-membership test classify_
    routedness itself uses) rather than a routes_cfg rule being allowed
    to still "match" such a file and produce a full-manifest-path
    fallback for {path}. This also matches reality: build_file_plane
    nulls `route` for such a file unconditionally (it is always
    "internal" per classify_routedness), so a routes_cfg answer for it
    would never surface."""
    if _url_for_unit(rel_path, webroot) is None:
        return None
    for rule in routes_cfg or []:
        if glob_match(rel_path, rule["match"]):
            url = rule["url"]
            if url is None:
                return None
            return url.replace("{path}", _webroot_relative_path(rel_path, webroot))
    return None


# ===========================================================================
# Routedness: web-routed vs internal, read from web.xml.
#
# web.xml's <security-constraint> url-patterns decide reachability, and an
# XML COMMENT hiding a deny-all "/*" pattern -- read as raw text -- would
# wrongly mark every unit internal. So the parse is blank-comments-first,
# same discipline as classify_access_gate's "matching runs on
# comment-blanked text" above.
#
# Parsing runs on blank_comments(text, "xml") -- the shared syntax-named
# entry point every comment-blanking pass uses,
# over this module's own blank() primitive, the identical mechanism <%--
# --%>/JSP blanking above uses. The CDATA passthrough lives in the shared
# xml syntax config (_SYNTAX_BLANK_CONFIG["xml"] above), so this file
# holds no second comment-blanking law.
#
# The verdict is real servlet-spec TIER SELECTION (_best_tier_verdict),
# not a flat "union of every matching constraint": a more-specific PERMIT
# beats a less-specific DENY. The tag-extraction regexes tolerate
# attributes, namespace prefixes, and case/whitespace variance.
# <![CDATA[ ]]> is opaque to comment-blanking (blank()'s `passthrough`
# param) and pattern extraction unwraps a CDATA-wrapped value. The
# "<web-app" readability gate runs on the BLANKED text. In codelib.py, an
# earlier scan's absent routedness key maps to plain words instead of a
# bare null. A shared FAIL-CLOSED "unparseable" path
# (UNKNOWN_UNPARSEABLE_PATTERN) covers a garbled interior pattern or an
# unclosed constraint that could bleed into a sibling, and an empty
# <url-pattern> means the context root.
# ===========================================================================

# Tag matching tolerates an optional namespace prefix
# (<j2ee:security-constraint>), optional attributes
# (<security-constraint id="X">), whitespace before the closing '>'
# (<url-pattern >), and is case-INSENSITIVE (a hand-edited web.xml is not
# guaranteed consistent case, and this is a tolerant regex reader, not a
# validating XML parser). A trailing lookahead ([\s/>]) anchors the tag
# NAME boundary so "<security-constraint" can never accidentally match
# a differently-named tag that merely starts with the same letters
# (e.g. a hypothetical <security-constraint-group>).
def _tag_open_rx_src(tag: str) -> str:
    return rf"<(?:[A-Za-z_][\w.-]*:)?{re.escape(tag)}(?=[\s/>])"


def _tag_present(text: str, tag: str) -> bool:
    return re.search(_tag_open_rx_src(tag), text, re.I) is not None


def _count_tag_opens(text: str, tag: str) -> int:
    return len(re.findall(_tag_open_rx_src(tag), text, re.I))


def _xml_block_body_spans(text: str, tag: str) -> list:
    """[(start, end), ...] -- the character SPAN of each <tag>...</tag>
    body (group 1) in TEXT, in the same order _xml_block_bodies returns
    strings. Separate from
    _xml_block_bodies so a caller can locate block boundaries on ONE view
    (the CDATA-tag-blanked view, so a CDATA-hidden fake close tag can
    never truncate or bleed into a real block) and then slice the
    IDENTICAL offsets out of a DIFFERENT, same-length view (the CDATA-
    value-preserving view) -- safe only because blank() is length-and-
    newline-preserving end to end, so a span found in one view is always
    a valid offset into the other. See parse_web_xml."""
    open_src = _tag_open_rx_src(tag)
    close_src = rf"</(?:[A-Za-z_][\w.-]*:)?{re.escape(tag)}[ \t\r\n]*>"
    body_src = rf"(?:(?!{open_src}).)*?"
    pattern = rf"{open_src}[^>]*>({body_src}){close_src}"
    return [m.span(1) for m in re.finditer(pattern, text, re.S | re.I)]


def _xml_block_bodies(text: str, tag: str) -> list:
    """[inner_text, ...] for every <tag>...</tag> in TEXT (DOTALL) -- the
    block-extraction technique of merge_jsp._web_xml_groups for
    <jsp-property-group>, taking the TAG as a parameter so there is one
    regex-based reader. Scoped to the exact tag name,
    so a <filter-mapping>'s own <url-pattern> (a security-filter mapping
    commonly declares one) is never mistaken for a <security-constraint>
    -- filter-mapping is a different tag and this never looks inside it.

    (anti-cross-sibling-bleed) the body may not itself
    contain a FRESH opening tag of the SAME name. Without this guard, a
    <tag> with no closing tag at all lets the lazy body match run forward
    into the NEXT sibling's own closing tag, silently merging the two
    blocks -- promoting the sibling's <auth-constraint> onto the orphaned
    block's own patterns, a deny it never carried. With the guard, that
    starting position simply finds no match at all (a real close was
    never reached before the forbidden boundary); the caller compares
    _count_tag_opens against len(_xml_block_bodies(...)) to detect this
    and fail closed (parse_web_xml).

    A thin wrapper over _xml_block_body_spans -- one regex, one
    tested boundary-finder, never two copies that could drift apart."""
    return [text[start:end] for start, end in _xml_block_body_spans(text, tag)]


# CDATA: a url-pattern's value may be wrapped in
# <![CDATA[ ... ]]> -- the two alternatives are tried in order, CDATA
# first (group 1), plain text second (group 2); exactly one of the two
# groups is non-None per match. The whitespace after the opening tag is
# taken whole and never given back (neither value starts with
# whitespace), and a plain value is empty or opens and ends on a character
# that is neither whitespace nor "<", so a long run of spaces with no
# closing tag fails in linear time.
_URL_PATTERN_RX = re.compile(
    # the opening tag and all its whitespace, then a CDATA value or a trimmed plain one, then the closing tag
    r"<url-pattern[ \t\r\n]*>\s*+(?:<!\[CDATA\[(.*?)\]\]>|((?:[^<\s](?:[^<]*?[^<\s])??)?))\s*"
    r"</url-pattern[ \t\r\n]*>", re.I | re.S)
_INTERIOR_WS_RX = re.compile(r"\s")


def _url_patterns_in(block_text: str, block_text_for_tags: str | None = None) -> tuple:
    """(patterns, garbled) for every <url-pattern> in BLOCK_TEXT.

    An empty <url-pattern></url-pattern> (value "" after
    stripping) is the spec's own context-root pattern -- kept, never
    dropped as "nothing there".

    A value that still carries INTERIOR whitespace once
    its own leading/trailing whitespace is stripped can only come from a
    blanked construct (almost always an XML comment) that sat INSIDE the
    pattern's own text and ate part of the token -- a real url-pattern is
    always one unbroken token (exact path, "prefix/*", or "*.ext") per
    spec. Such a value is never used as a literal pattern (it would just
    silently never match any real URL -- a deny quietly vanishing, an
    unsafe direction); GARBLED is returned True instead so the
    caller can fail closed.

    BLOCK_TEXT_FOR_TAGS, when
    given, is the SAME block with every <![CDATA[ ... ]]> span ALSO
    blanked opaque (the tag-detection view) -- used ONLY to locate each
    <url-pattern>...</url-pattern> element's SPAN, so a literal
    "<url-pattern>" string sitting inside another element's CDATA data
    can never be mistaken for a real tag. The VALUE itself (plain, or
    legitimately CDATA-wrapped) is then read back from BLOCK_TEXT -- the
    CDATA-PRESERVING view -- at that SAME offset (blank() is length-and-
    newline-preserving end to end, so a span located in one view is
    always a valid offset into the other). Defaults to BLOCK_TEXT itself,
    for a caller (the servlet-mapping call site) whose text hides no
    fake tag in CDATA."""
    scan_text = block_text if block_text_for_tags is None else block_text_for_tags
    patterns = []
    garbled = False
    for tag_m in _URL_PATTERN_RX.finditer(scan_text):
        m = _URL_PATTERN_RX.match(block_text, tag_m.start())
        if m is None:
            # the two views disagree on a boundary the length-preserving
            # guarantee says they never should -- fail closed, never
            # guess, same discipline as every other garbled case here.
            garbled = True
            continue
        raw = m.group(1) if m.group(1) is not None else m.group(2)
        val = (raw or "").strip()
        if val and _INTERIOR_WS_RX.search(val):
            garbled = True
            continue
        patterns.append(val)
    return patterns, garbled


def _pattern_kind(pattern: str) -> str:
    if pattern.startswith("*."):
        return "extension"
    if pattern.endswith("/*"):
        return "prefix"
    return "exact"          # includes "" -- the context-root pattern


def _pattern_matches(pattern: str, url: str) -> bool:
    """The three servlet-spec url-pattern syntaxes implemented here: exact
    ("/lagoon.jsp"), path-prefix ("/orchard/*", matched at a real "/"
    boundary -- "/static/*" matches "/static/x.jsp" but NOT
    "/staticFOO.jsp", unlike a naive startswith), and extension
    ("*.bak", a clean suffix only). An empty pattern ("")
    is the spec's context-root pattern -- it matches ONLY the context
    root URL ("/" in this engine's own convention, _url_for_unit), never
    a literal empty string compare. NOT implemented: %xx-encoded path
    normalization, path-parameter (";") stripping, and the welcome-file/
    default-servlet fallback -- none of those change whether a
    <security-constraint> pattern matches, which is all routedness needs."""
    if pattern == "":
        return url == "/"
    kind = _pattern_kind(pattern)
    if kind == "exact":
        return pattern == url
    if kind == "prefix":
        base = pattern[:-2]
        return url == base or url.startswith(base + "/")
    return url.endswith(pattern[1:])


def _best_tier_verdict(url: str, constraints: list) -> tuple:
    """(deny_pattern, role_names) -- servlet-spec TIER SELECTION for
    security-constraint evaluation (§12.2's own precedence, reused here
    for CONSTRAINT matching, not servlet dispatch -- Tomcat's RealmBase
    applies the same rule to both), the ONE tier-selection implementation
    in this module (_routedness_detail, which classify_routedness wraps,
    consumes this tuple directly). Among every (constraint,
    pattern) pair whose pattern matches URL, only the constraint(s) in
    the SINGLE most-specific tier that has a match apply: an exact match
    wins outright over any prefix or extension match; else the LONGEST
    matching path-prefix wins over any shorter prefix or extension match;
    else an extension match applies. A constraint in a less-specific tier
    that also happens to match is correctly ignored once a more-specific
    tier has a match at all -- this is what lets a longer, permit-only
    constraint (no auth-constraint) like "/public/*" carve an exception
    out of a shorter deny-all "/*": a permit-hole, per spec, not a bug.

    Only an EMPTY <auth-constraint/> denies. `c["auth"]` (parse_web_xml)
    means exactly that -- deny-all -- never "any auth-constraint at all."
    Within the winning tier: if ANY constraint carries a deny-all, its
    FIRST such (constraint, pattern) pair (source order) is the
    deny_pattern, role_names is always None (a deny-all always wins over
    a role restriction in the SAME tier -- there is nothing softer to
    report once the URL is flatly denied). Otherwise, if the winning tier
    has a ROLE-BEARING constraint (auth_roles non-empty), its roles ride
    back as role_names for the caller to render as a plain-words note --
    a role-bearing constraint is never a routedness denial (the route
    stays live), only a note. Both None when the winning tier has neither."""
    exact_hits, prefix_hits, ext_hits = [], [], []
    for c in constraints:
        for pattern in c["patterns"]:
            if not _pattern_matches(pattern, url):
                continue
            kind = _pattern_kind(pattern)
            if kind == "exact":
                exact_hits.append((c, pattern))
            elif kind == "prefix":
                prefix_hits.append((max(len(pattern) - 2, 0), c, pattern))
            else:
                ext_hits.append((c, pattern))
    if exact_hits:
        winning = exact_hits
    elif prefix_hits:
        best = max(length for length, _, _ in prefix_hits)
        winning = [(c, pattern) for length, c, pattern in prefix_hits
                  if length == best]
    elif ext_hits:
        winning = ext_hits
    else:
        return None, None
    for c, pattern in winning:
        if c["auth"]:
            return pattern, None
    for c, _pattern in winning:
        if c.get("auth_roles"):
            return None, c["auth_roles"]
    return None, None


def _tag_self_closes(text: str, tag: str) -> bool | None:
    """True when TAG's opening occurrence in TEXT is self-closing (ends
    "/>"), False when it is a normal opening tag (ends plain ">"), None
    when TAG does not appear in TEXT at all. Built DIRECTLY on top of
    _tag_open_rx_src -- the module's own tolerant tag-name-boundary
    primitive -- extended only to also capture what follows: any
    attributes ([^>]*?, matching id="AuthConstraint_1" or any other
    attribute list, lazily so it never crosses the tag's own closing
    ">") and then whether a "/" sits immediately before that ">".

    An attribute-bearing self-close (<auth-constraint id="AuthConstraint_
    1"/>, a common IDE default spelling, legal since web-app_2_4.xsd) is
    recognised: a check requiring "/>" straight after the tag name would
    miss it, and _xml_block_bodies finds no body for it (no separate
    closing tag exists for a self-closed element), so it would read as "no
    auth-constraint at all" -- a live public route where a deny-all was
    declared. One open-tag primitive serves every tag check."""
    m = re.search(rf"{_tag_open_rx_src(tag)}[^>]*?(/)?>", text, re.I | re.S)
    if m is None:
        return None
    return m.group(1) == "/"


def _auth_constraint_info(block_text: str) -> tuple:
    """(deny_all, roles, malformed) for the FIRST <auth-constraint> in
    BLOCK_TEXT (a <security-constraint>'s own body; the servlet DTD
    allows at most one). No <auth-constraint> at all -> (False, [],
    False) -- the long-standing rule: "no auth-constraint restricts
    nothing" (spec).

    Only an EMPTY <auth-constraint/> denies. Self-closing, or paired
    with no <role-name> inside -> deny_all=True, roles=[]. One or more
    <role-name> elements -> deny_all=False, roles=[the names, source
    order, including a literal "*" -- the spec's own "any role" wildcard
    is still role-BEARING, never empty, so it is never a routedness
    denial].

    Self-close detection goes through _tag_self_closes (tolerant of
    attributes and a namespace prefix, the module's own primitives)
    rather than a second, less-tolerant regex. malformed=True (deny_all
    forced False, roles forced []) when the tag is PRESENT, is NOT
    self-closing, and no valid <auth-constraint>...</auth-constraint>
    pair can be extracted either -- a genuinely unclosed or garbled tag,
    which must never silently read as "no auth-constraint at all" (a
    false-public failure, the unsafe direction). The caller
    (parse_web_xml) routes a malformed constraint into the fail-closed
    "unparseable" path."""
    if not _tag_present(block_text, "auth-constraint"):
        return False, [], False
    self_closed = _tag_self_closes(block_text, "auth-constraint")
    paired_bodies = _xml_block_bodies(block_text, "auth-constraint")
    if not self_closed and not paired_bodies:
        return False, [], True
    roles = [r.strip() for r in _xml_block_bodies(block_text, "role-name")
            if r.strip()]
    return (not roles), ([] if not roles else roles), False


UNKNOWN_UNPARSEABLE_PATTERN = (
    "unknown — web.xml has an unparseable security-constraint "
    "(interior comment/markup, or an unclosed tag)")


def parse_web_xml(text: str | None) -> dict | None:
    """Parses <security-constraint>/<servlet-mapping> url-patterns AFTER
    blanking XML comments (<![CDATA[ ]]> spans are opaque
    to that blanking -- a "<!--" living inside CDATA is data, not a real
    comment), so a commented-out constraint has ZERO effect and a live
    one has full effect (both proven together in
    tests/test_symbols_routedness.py::test_both_ways_comment_hides_deny_all_
    zero_effect). Returns None -- refuse, never guess -- when TEXT is
    None, empty, or does not even contain a <web-app> root tag ON THE
    BLANKED TEXT (a check on raw text would let a fully
    comment-swallowed root, or an unterminated leading "<!--" that
    swallows the rest of the file, pass the gate and read as a guess). A
    real regex-based XML *validator* is out of scope (this mirrors the
    existing lightweight-regex convention this codebase already uses for
    web.xml in merge_jsp.py, not a new dependency). XML
    character ENTITIES (&amp; etc.) are NOT decoded -- a pattern
    containing one reads as its literal escaped text; a named gap, not a
    silent one.

    "constraints": [{"patterns": [...], "auth": bool}, ...] -- one entry
    per <security-constraint> block, IN DOCUMENT ORDER. The gate
    rule: "auth" is true iff the
    block's <auth-constraint> is EMPTY (self-closing <auth-constraint/>,
    or paired with no <role-name> inside) -- deny-all, the only shape
    that makes a URL unroutable. "auth_roles" carries the role names
    (source order) when the auth-constraint is instead ROLE-BEARING (one
    or more <role-name> elements) -- routedness asks "is this a direct
    ANONYMOUS route", and a role-scoped constraint still admits whoever
    holds that role, so it is never a routedness denial; it surfaces
    only as a plain-words "container role-restricted: <roles>" note
    (classify_access_gate/the export), route and routedness untouched.
    This is what classify_routedness's _best_tier_verdict needs: cross-constraint precedence (exact >
    longest path-prefix > extension, §12.2 of the servlet spec) selects
    the single best-matching TIER per URL; a deny-all within that tier
    wins outright, a role-bearing one is consulted only when no deny-all
    is present in the SAME tier. A flat pre-unioned pattern list cannot
    express any of that, which is why "constraints" keeps one entry per
    block rather than a single flat list. <http-method> scoping within one
    constraint and combining role sets across multiple constraints THAT
    SHARE A TIER are not implemented.

    "deny_patterns": every url-pattern belonging to a DENY-ALL
    constraint, flattened (kept for introspection/back-compat; the
    verdict itself does not consult this flat form -- see
    _best_tier_verdict). A role-bearing constraint's patterns are NOT
    included here (a role restriction never denies). A <security-
    constraint> with no <auth-constraint> at all restricts nothing per
    spec and contributes nothing here.

    An empty <url-pattern></url-pattern> ("" after
    stripping) is the context-root pattern, per spec -- kept as a real
    entry, matched only against the context-root URL (_pattern_matches).

    FAIL CLOSED, never a garbled guess: "unparseable":
    True (constraints/deny_patterns/servlet_mapping_patterns all empty)
    when EITHER (a) a <url-pattern> value still carries interior
    whitespace after a comment blanked part of it mid-token (the deny
    would otherwise silently vanish -- the unsafe direction), or (b) a
    <security-constraint> tag-open count disagrees with the number of
    clean blocks _xml_block_bodies actually found (an unclosed tag whose
    lazy body match was blocked from bleeding into a sibling -- see that
    function's own docstring). classify_routedness reports
    UNKNOWN_UNPARSEABLE_PATTERN (a DIFFERENT, named reason from
    UNKNOWN_ROUTEDNESS's "no readable web.xml at all") for either case.

    servlet_mapping_patterns: parsed (this function's other half of "parse
    security-constraint/servlet-mapping url-patterns") but NOT consumed by
    classify_routedness -- a servlet-mapping (e.g. "/uploads/*" -> the
    `default` servlet) decides whether a URL is EXECUTED as JSP or served
    as static bytes, a different question than whether it is reachable at
    all, which is what routedness answers. Exposed so a caller need not
    re-parse the file. A garbled value inside
    a servlet-mapping does NOT trigger the fail-closed path above --
    nothing acts on this field, so a corrupted value here is inert,
    not a safety concern."""
    if not text:
        return None
    blanked = blank_comments(text, "xml")
    # A SECOND view, with every
    # <![CDATA[ ... ]]> span ALSO blanked opaque (on top of the comment-
    # blanked view above) -- a real XML parser's own semantics: CDATA is
    # opaque, non-markup character DATA, never markup, so a literal
    # "<security-constraint>"/"<auth-constraint>"/"<role-name>" string
    # sitting inside one is DATA, not a tag, no matter how much it looks
    # like one. Every TAG-BOUNDARY decision below (the <web-app> root
    # gate, security-constraint block boundaries, auth-constraint/
    # role-name presence and self-close) runs on THIS view. `blanked`
    # itself (CDATA-preserving) remains the VALUE-extraction view, so a
    # LEGITIMATE CDATA-wrapped <url-pattern> value still reads back its
    # own literal text -- blank() is length-and-newline-preserving, so a
    # span located in one view is always a valid offset into the other
    # (_xml_block_body_spans/_url_patterns_in's own "locate in the tag
    # view, extract from the value view at the same offset" pattern).
    blanked_for_tags = blank(blanked, block_comments=(("<![CDATA[", "]]>"),))
    if not _tag_present(blanked_for_tags, "web-app"):
        return None

    sc_spans = _xml_block_body_spans(blanked_for_tags, "security-constraint")
    if _count_tag_opens(blanked_for_tags, "security-constraint") != len(sc_spans):
        return {"unparseable": True, "constraints": [],
               "deny_patterns": [], "servlet_mapping_patterns": []}

    constraints = []
    any_garbled = False
    any_auth_malformed = False
    for start, end in sc_spans:
        block = blanked[start:end]
        block_for_tags = blanked_for_tags[start:end]
        patterns, garbled = _url_patterns_in(block, block_for_tags)
        any_garbled = any_garbled or garbled
        deny_all, roles, malformed = _auth_constraint_info(block_for_tags)
        any_auth_malformed = any_auth_malformed or malformed
        constraints.append(
            {"patterns": patterns, "auth": deny_all, "auth_roles": roles})
    if any_garbled or any_auth_malformed:
        return {"unparseable": True, "constraints": [],
               "deny_patterns": [], "servlet_mapping_patterns": []}

    deny_patterns = [p for c in constraints if c["auth"] for p in c["patterns"]]
    servlet_mapping_patterns = []
    for block in _xml_block_bodies(blanked, "servlet-mapping"):
        patterns, _garbled = _url_patterns_in(block)
        servlet_mapping_patterns.extend(patterns)
    return {"constraints": constraints, "deny_patterns": deny_patterns,
           "servlet_mapping_patterns": servlet_mapping_patterns}


def _norm_webroot(webroot) -> str:
    """The
    single webroot-normalization primitive, shared by symbols.py's
    OWN webroot consumers (_read_web_xml, _url_for_unit, _web_xml_rel_
    path, and codelib.py's _strip_webroot) instead of each hand-rolling
    a `.strip("/")` that disagrees on edge cases (a trailing slash, a
    Windows-typed backslash, a "./" prefix, "webapp/."). merge_jsp.py
    imports this by name (`from .symbols import ... _norm_webroot`) so
    every `mj._norm_webroot(...)` call site and test reaches this same
    function -- there is exactly one
    implementation, not two that could drift apart.

    Any DOT-FORM webroot means the repo root itself -- no member is ever
    "outside" it, and a file's context-relative URL is just "/" + its
    manifest path. posixpath.normpath collapses the whole CLASS of
    dot-spellings (".", "./", ".//", "./.",  a Windows-typed ".\\") to ""
    -- not just the literal two spellings a naive check would catch --
    after backslashes are folded to "/" first (a webroot pasted from a
    Windows path). An ordinary subdirectory webroot is returned with
    stray leading/trailing slashes and "." segments collapsed (a webroot
    passed as "webapp/" must never silently double a path into
    "webapp/webapp/..."). An empty string "" is NOT itself a
    deliberate webroot spelling -- it is what an unset field looks like --
    but normalizes to the same "" result as every dot-form regardless,
    since both mean "no webroot join at all" to every caller here."""
    norm = posixpath.normpath(str(webroot).replace("\\", "/"))
    return "" if norm in (".", "") else norm.strip("/")


def _web_xml_path(repo: Path, webroot: str) -> Path:
    """WEBROOT/WEB-INF/web.xml under REPO -- the same path join
    merge_jsp._encoding_gate already uses for the identical file. The
    ONE join, shared by _read_web_xml and the absent-vs-
    unreadable check below, so the two can never disagree on where
    web.xml was even looked for."""
    root = _norm_webroot(webroot)
    return repo / (root or ".") / "WEB-INF" / "web.xml"


def _read_web_xml(repo: Path, webroot: str) -> str | None:
    """web.xml's text, read once per scan. None on any OSError (missing,
    permission, ...); parse_web_xml handles the "present but not really
    readable" half of unreadable."""
    p = _web_xml_path(repo, webroot)
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _web_xml_rel_path(webroot: str) -> str:
    """The "/"-joined, repo-relative path
    web.xml was expected at -- named in the scan-level coverage.blind
    sentence when it could not be read at all. Mirrors _read_web_xml's
    own path join exactly (webroot "." contributes no path segment)."""
    root = _norm_webroot(webroot)
    return "WEB-INF/web.xml" if not root else f"{root}/WEB-INF/web.xml"


_WEB_INF_PREFIX = "/WEB-INF/"
UNKNOWN_ROUTEDNESS = "unknown — no readable web.xml"


def _url_for_unit(rel_path: str, webroot: str) -> str | None:
    """The context-relative request path for REL_PATH (repo-root-relative,
    manifest style) under WEBROOT -- the same "/" + f[len(webroot)+1:] join
    merge_jsp._encoding_gate already uses. None when REL_PATH sits outside
    WEBROOT entirely: it has no URL in this webapp's space at all, a fact
    that holds independent of web.xml (so it is decided before web.xml is
    even consulted)."""
    rel = rel_path.replace("\\", "/")
    root = _norm_webroot(webroot)
    if not root:
        return "/" + rel
    if rel == root:
        return "/"
    prefix = root + "/"
    if rel.startswith(prefix):
        return "/" + rel[len(prefix):]
    return None


# The reason a file row's "route" got
# nulled -- outside webroot / under WEB-INF -- when routedness is
# "internal" for a cause OTHER than a web.xml denial (that cause names
# the exact denying pattern instead; see _routedness_detail).
_ROUTE_UNROUTED_OUTSIDE_WEBROOT = "outside the declared webroot"
_ROUTE_UNROUTED_WEB_INF = \
    "under WEB-INF — never served by any servlet container"
# An unparseable web.xml
# security-constraint must fail closed identically to a proven denial --
# NOT sit at {} (which build_file_plane's own route-nulling condition
# treats as falsy, leaving a live route from routes_cfg standing next to
# a verdict this reader admits it could not trust).
_ROUTE_UNROUTED_UNPARSEABLE = \
    "web.xml carries a security-constraint this reader could not parse — fail closed"


def _routedness_detail(rel_path: str, webroot: str,
                       parsed_web_xml: dict | None) -> tuple:
    """(routedness, detail, container_roles) -- the SINGLE source of
    truth for both
    classify_routedness's verdict and the reason a file row's `route`
    was nulled when that verdict is "internal", computed together
    so the two can never disagree (one function, not two
    independently-maintained copies of the same decision tree).
    `detail` is {} unless routedness == "internal" OR a role-bearing
    constraint applies, in which case it carries EXACTLY one of:
      - {"route_denied_by": pattern} -- web.xml DENY-ALLs this URL (an empty <auth-constraint/> only); pattern is the
        specific <url-pattern> that denies it (_best_tier_verdict's own
        tie-break: first deny-all pattern in the winning tier, source
        order). routedness is "internal".
      - {"route_unrouted": reason} -- internal for a reason INDEPENDENT
        of web.xml (outside the declared webroot, or under WEB-INF).
      - {"route_note": "container role-restricted: <roles>"} -- a
        ROLE-BEARING (non-empty) auth-constraint in the winning tier.
        Never a routedness denial -- route stays live, routedness is
        "web-routed" -- only a plain-words note naming the roles, joined
        in source order.
    UNKNOWN_ROUTEDNESS carries no detail at all -- the law is that
    routes stay exactly as routes_cfg says when there is no web.xml AT
    ALL to raise any suspicion in the first place.
    UNKNOWN_UNPARSEABLE_PATTERN carries
    {"route_unrouted": _ROUTE_UNROUTED_UNPARSEABLE} --
    a KNOWN, unread security-constraint might cover this exact URL, so
    the route is nulled fail-closed exactly like a proven denial, never
    left live next to a verdict this reader admits it could not trust.

    `container_roles` is the RAW roles list (never exported directly --
    `detail`'s own "route_note" is the export-facing, pre-formatted
    string) so build_file_plane can thread it into classify_access_gate
    without re-parsing route_note's prose. [] whenever routedness is not
    the role-bearing "web-routed" case."""
    url = _url_for_unit(rel_path, webroot)
    if url is None:
        return ("internal", {"route_unrouted": _ROUTE_UNROUTED_OUTSIDE_WEBROOT},
                [])
    if url == "/WEB-INF" or url.startswith(_WEB_INF_PREFIX):
        return "internal", {"route_unrouted": _ROUTE_UNROUTED_WEB_INF}, []
    if parsed_web_xml is None:
        return UNKNOWN_ROUTEDNESS, {}, []
    if parsed_web_xml.get("unparseable"):
        return (UNKNOWN_UNPARSEABLE_PATTERN,
                {"route_unrouted": _ROUTE_UNROUTED_UNPARSEABLE}, [])
    pattern, roles = _best_tier_verdict(url, parsed_web_xml["constraints"])
    if pattern is not None:
        return "internal", {"route_denied_by": pattern}, []
    if roles:
        return ("web-routed",
                {"route_note": f"container role-restricted: {', '.join(roles)}"},
                roles)
    return "web-routed", {}, []


def classify_routedness(rel_path: str, webroot: str,
                        parsed_web_xml: dict | None) -> str:
    """"web-routed" / "internal" / UNKNOWN_ROUTEDNESS / UNKNOWN_UNPARSEABLE_
    PATTERN -- a refused claim beats a guess (config-not-code, the same
    discipline access_gate_default and route's `null` already follow).
    Depth implemented, in order:

    1. A file outside `webroot` has no URL in this webapp's space at all --
       internal, independent of web.xml.
    2. Anything under /WEB-INF/ is NEVER served by ANY servlet container,
       by spec -- internal, independent of web.xml (the same fact
       merge_jsp.py already relies on for web.xml's own location).
    3. Otherwise: internal iff the security-constraint(s) in the
       best-matching TIER for this URL (exact > longest
       path-prefix > extension, §12.2 of the servlet spec; see
       _best_tier_verdict) include a DENY-ALL auth-constraint (an empty <auth-constraint/> only -- a role-bearing one
       never resolves internal, see classify_access_gate's own role-note
       handling); UNKNOWN_ROUTEDNESS when web.xml could not be read at
       all; UNKNOWN_UNPARSEABLE_PATTERN when web.xml was read but
       contained a security-constraint this reader could not trust (see
       parse_web_xml's "unparseable" cases); web-routed otherwise.

    NOT implemented (see parse_web_xml's docstring for the full list):
    <http-method> scoping, role-set combination WITHIN the winning tier,
    and servlet-mapping-driven execution semantics -- none of those
    change whether a unit is REACHABLE, which is the only question this
    answers.

    A thin wrapper over _routedness_detail -- this function returns only
    the bare verdict string, which the tests pin; the WHY
    (route_denied_by/route_unrouted) is
    exposed only through _routedness_detail, consumed by build_file_plane.
    """
    return _routedness_detail(rel_path, webroot, parsed_web_xml)[0]


# ===========================================================================
# The file plane + coverage + totals
# ===========================================================================

def _dir_exists_exact_case(repo: Path, norm_root: str) -> bool:
    """Whether NORM_ROOT exists as a directory under REPO, checked
    SEGMENT BY SEGMENT against iterdir()'s own reported names -- case-
    sensitive even on a case-insensitive filesystem (Windows, macOS
    default), where a plain (repo / norm_root).is_dir() would resolve a
    MIS-CASED webroot ("Webapp") to the real directory
    ("webapp") transparently and silently defeat the whole point of
    this check."""
    current = repo
    for segment in norm_root.split("/"):
        if not current.is_dir():
            return False
        try:
            names = {p.name for p in current.iterdir()}
        except OSError:
            return False
        if segment not in names:
            return False
        current = current / segment
    return current.is_dir()


def build_file_plane(repo, manifest: list, cfg, cache: "FileCache | None" = None) -> dict:
    # the attributed-file tally is a module-level int (see its
    # declaration beside JAVA_SPAN_WALK_FALLBACK_SAMPLES) -- grown here,
    # cleared only at build_symbols_artifact entry.
    global JAVA_SPAN_WALK_FALLBACK_FILES
    repo = Path(repo)
    cache = cache if cache is not None else FileCache(repo)
    families_cfg = getattr(cfg, "families", None) or []
    groups_cfg = getattr(cfg, "groups", None) or {"mode": "dirname",
                                                   "collapse_depth": 3}
    access_gates_cfg = getattr(cfg, "access_gates", None) or []
    access_gate_default = getattr(cfg, "access_gate_default", None) or "public"
    # Additive to access_gates -- see
    # resolve_access_doors above.
    qualifiers_cfg = getattr(cfg, "qualifiers", None) or []
    include_gates_cfg = getattr(cfg, "include_gates", None) or []
    bearer_idiom_cfg = getattr(cfg, "bearer_idiom", None)
    routes_cfg = getattr(cfg, "routes", None) or []
    webroot_cfg = getattr(cfg, "webroot", None) or "."
    # Two separate checks: a mis-spelled or mis-cased webroot ("Webapp"
    # vs. the real "webapp") must never silently classify every
    # single unit "outside the webroot" -- but testing the POST-FILTER
    # MANIFEST for both facts at once would conflate a real
    # typo (the directory does not exist on disk at all) with a
    # legitimate scan-bound outcome (the directory exists, but every
    # file under it happens to be excluded by include_ext/max_file_
    # bytes/exclude_dirs/etc.) -- the second case must never abort a
    # scan whose bounds are simply doing their declared job. Checked
    # against the NORMALIZED root (_norm_webroot) so a trailing slash or
    # "./" spelling is never mistaken for a typo.
    _webroot_norm = _norm_webroot(webroot_cfg)
    _webroot_dir_exists = True
    if _webroot_norm:
        # case-sensitivity note: a literal (repo / root).is_dir() would pass for a
        # MIS-CASED webroot on a case-insensitive filesystem (Windows,
        # macOS default) -- "Webapp" resolving to the real
        # "webapp" directory transparently, silently reintroducing
        # the exact typo class this check exists to catch. Checked
        # segment-by-segment against iterdir()'s own reported names
        # instead, which reflect the real on-disk case regardless of OS
        # case-sensitivity policy.
        _webroot_dir_exists = _dir_exists_exact_case(repo, _webroot_norm)
        if not _webroot_dir_exists:
            _top_dirs = (sorted(p.name for p in repo.iterdir())
                        if repo.is_dir() else [])
            raise ValueError(
                f"webroot {webroot_cfg!r} does not exist under {repo} "
                f"(normalized to {_webroot_norm!r}) -- top-level entries "
                f"actually present: {_top_dirs}. Check for a typo or a "
                f"case mismatch in the declared webroot.")
    # read once per scan (not per file) -- the same "one load" discipline
    # FileCache exists for; web.xml never changes mid-scan.
    _web_xml_raw_text = _read_web_xml(repo, webroot_cfg)
    parsed_web_xml = parse_web_xml(_web_xml_raw_text)
    files = []
    unclassified = 0
    by_family = Counter()
    by_kind = Counter()
    skipped_exts = set()
    total_symbols = 0
    # every uid
    # where gate classification was REFUSED (has_grammar=False AND at
    # least one access_gates rule configured) -- the coverage disclosure
    # for classify_access_gate's refuse-over-guess clause, same
    # cap-states-its-remainder idiom as edges.py's parse_error_files.
    gate_skipped_no_grammar = []

    for m in manifest:
        rel = m["path"]
        ext = Path(rel).suffix.lower()
        raw = cache.raw(rel)
        lines = raw.count("\n") + 1
        # the per-file verdict for an ambiguous header, resolved by
        # the cache so this row's `lang`, this file's blanking, and every
        # downstream reader are the SAME decision rather than three that
        # happen to agree. Only an ambiguous header needs a per-file verdict.
        lang = cache.lang_of(rel, ext)
        if lang is None:
            skipped_exts.add(ext)
        # The `.d.ts` rule: `Path(rel).suffix` alone can
        # never see the ".d." part of "global.d.ts" (it only ever returns
        # the LAST suffix, ".ts") -- the full lowercased NAME is the only
        # reliable way to detect a `.d.ts` file. Reads langs.DTS_FILENAME_
        # SUFFIX rather than the bare literal, so the rule's value
        # has exactly one owner.
        is_dts = rel.lower().endswith(langs.DTS_FILENAME_SUFFIX)
        # Name WHICH file tripped a span-walk fallback.
        # The walker increments JAVA_SPAN_WALK_FALLBACKS deep inside
        # extraction, where no uid is in scope -- so the attribution
        # happens here, at the one loop that knows the uid: if THIS
        # file's extraction grew the counter, the file tally grows and
        # this uid is a sample, up to the cap -- the tally keeps the
        # TRUE attributed-file count past it, so emission can state the
        # remainder the cap cut (extraction is single-threaded per
        # file, so the delta is this file's own).
        _fallbacks_before = sum(JAVA_SPAN_WALK_FALLBACKS.values())
        syms = symbols_for_text(ext, raw, is_dts=is_dts, lang=lang)
        if sum(JAVA_SPAN_WALK_FALLBACKS.values()) > _fallbacks_before:
            JAVA_SPAN_WALK_FALLBACK_FILES += 1
            # KEPT SORTED, not appended-then-capped: taking the first CAP
            # uids in ARRIVAL order makes the retained names a function of
            # directory enumeration order, so the same seven tripping
            # files yield a different five on a different platform and an
            # artifact stops being reproducible across machines. Inserting
            # in order and dropping the tail keeps the CAP
            # lexicographically smallest uids seen so far, which is the
            # same set whatever order they arrive in -- and keeps the list
            # bounded, which is the whole reason the cap exists. The cap
            # value and the file tally do not depend on it: the order
            # decides only WHICH names survive, never how many.
            bisect.insort(JAVA_SPAN_WALK_FALLBACK_SAMPLES, rel)
            del JAVA_SPAN_WALK_FALLBACK_SAMPLES[
                JAVA_SPAN_WALK_FALLBACK_SAMPLE_CAP:]
        for s in syms:
            by_kind[s["kind"]] += 1
        total_symbols += len(syms)

        fam = classify_family(rel, families_cfg)
        if fam is None:
            unclassified += 1
        else:
            by_family[fam] += 1
        grp = classify_group(rel, groups_cfg, webroot_cfg)

        blanked_for_gate = cache.blanked_comments_only(rel, ext)
        call_scan_text = cache.blanked_for_gate_matching(rel, ext)
        # routedness and its "why" (the
        # route_denied_by pattern / route_unrouted reason) come from ONE
        # call -- _routedness_detail -- so they can never disagree.
        routedness, routedness_detail, container_roles = _routedness_detail(
            rel, webroot_cfg, parsed_web_xml)
        # entry-gate
        # decomposition/escalation is scoped to the JSP/Java namespace --
        # the SAME boundary codelib.py's own _JAVA_NAMESPACE_LANGS draws
        # at export. Both this call site and codelib.py read
        # ambitgraph.langs.NAMESPACE_LANGS, the one declared namespace
        # flag (see ambitgraph.langs), so the boundary is never a second
        # hardcoded list.
        # The grammarless-file refusal
        # (classify_access_gate refuses content matching on grammarless
        # files, has_grammar=lang is not None) COMPOSES with the door
        # engine -- a grammarless language is never in the Java namespace,
        # so decomposition is skipped there; the has_grammar seam
        # rides through resolve_access_doors into both of its internal
        # classify_access_gate calls, and each refused file is recorded
        # in gate_skipped_no_grammar.
        is_java_namespace = lang in langs.NAMESPACE_LANGS
        access_gate, access_doors, access_refinements, doors_partial = resolve_access_doors(
            blanked_for_gate, access_gates_cfg, qualifiers_cfg, include_gates_cfg,
            access_gate_default, routedness=routedness, call_scan_text=call_scan_text,
            container_roles=container_roles, bearer_idiom_cfg=bearer_idiom_cfg,
            is_java_namespace=is_java_namespace,
            has_grammar=lang is not None)
        if access_gate == "no-grammar":
            gate_skipped_no_grammar.append(rel)
        # {path} is webroot-relative. The rule: a
        # container-denied/unrouted-by-webroot URL never keeps a live
        # `route` value from routes_cfg, whatever routes_cfg claims. The
        # carve-out: routedness_detail's "route_note" key
        # (a role-BEARING constraint) is the one detail kind that never
        # nulls the route -- it keeps the route; only
        # the deny-by-web.xml/unrouted-by-webroot kinds do.
        route = (None if (routedness_detail
                          and "route_note" not in routedness_detail)
                else derive_route(rel, routes_cfg, webroot_cfg))
        prefix = dominant_prefix([s["name"] for s in syms])
        desc = extract_desc(raw, ext)
        # `package com.foo;`, parsed per file
        # over FULLY blanked text -- gated on lang=="java" so the field
        # never appears on a non-java row at all (java_package would
        # otherwise apply JAVA comment/string rules to foreign text).
        pkg = java_package(raw) if lang == "java" else ""

        row = {
            "uid": rel, "sha1": m["sha1"], "bytes": m["bytes"],
            # the grammarless rule (a bare-ext fallback for a file
            # no LangSpec's naming_exts claims) is declared at
            # ambitgraph/langs.py's grammarless_fallback_lang -- owned by
            # no LangSpec (see that function's own docstring for why).
            "lines": lines, "lang": langs.grammarless_fallback_lang(lang, ext),
            "family": fam, "group": grp,
        }
        if desc:
            row["desc"] = desc
        if prefix:
            row["prefix"] = prefix
        # additive, omitted for the default (unnamed) package -- the
        # SAME absent-is-not-false shape as "desc"/"prefix" above.
        if pkg:
            row["package"] = pkg
        # access_
        # gate is UNIVERSAL for every file, unconditionally (deliberate
        # design, pinned by test_m5_non_jsp_unit_with_a_genuinely_
        # matched_gate_rule_still_shows_it / test_where_it_lives_fold_
        # shows_group_family_route_gate_routedness). resolve_access_doors
        # never returns None for access_gate (only doors/
        # refinements/partial stay empty/False for a non-Java file).
        row["access_gate"] = access_gate
        row["access_doors"] = access_doors
        row["access_refinements"] = access_refinements
        row["doors_partial"] = doors_partial
        row["route"] = route
        row["routedness"] = routedness
        row.update(routedness_detail)
        row["symbols"] = syms
        files.append(row)

    files.sort(key=lambda f: f["uid"])
    blind = list(BLIND_SENTENCES)
    # The SECOND of the two webroot checks: the
    # webroot directory exists on disk (the ValueError above already
    # ruled out a real typo), but zero manifest entries survived under
    # it -- every file there happens to be excluded by a declared scan
    # bound (include_ext, max_file_bytes, exclude_dirs, ...). A fact
    # worth naming, never an abort -- the bounds are doing their
    # declared job, not failing.
    if _webroot_norm and _webroot_dir_exists:
        _prefix = _webroot_norm + "/"
        if not any(m["path"] == _webroot_norm or m["path"].startswith(_prefix)
                  for m in manifest):
            blind.append(
                f"the webroot {webroot_cfg!r} exists but no file under "
                f"it survived the declared bounds (include_ext, "
                f"max_file_bytes, exclude_dirs, ...)")
    # web.xml unreadable/absent, WITH routes
    # declared -- a scan-level disclosure that container denial was never
    # evaluated at all, alongside (never instead of) the per-unit
    # UNKNOWN_ROUTEDNESS value every affected row already carries. Gated
    # on `routes_cfg` being non-empty: with no routes declared there is no
    # live-route claim for this caveat to qualify, and the overwhelming
    # majority of scans (no webroot/routes configured at all) would
    # otherwise carry an irrelevant sentence.
    #
    # ABSENT (no web.xml file at all --
    # the ordinary, unremarkable shape of a Python/Node repo that merely
    # DECLARES routes) and UNREADABLE (a web.xml exists but this scan
    # could not read it -- permissions, a race, something worth a human's
    # attention) are two different facts and get two different plain-
    # words sentences; the ABSENT one is never told "could not be read"
    # about a file it never had in the first place.
    # The THIRD case -- web.xml
    # EXISTS and is READ SUCCESSFULLY (_web_xml_raw_text is not None,
    # ruling out an OSError), but its content carries no <web-app> root
    # at all (a wholly different XML document, or an empty file) --
    # distinct from BOTH "could not be read" (an OSError, below) and
    # "unparseable" (a real <web-app> whose security-constraint this
    # reader could not trust, further down). Unconditional on routes_cfg,
    # same reasoning as the unparseable case: this is about GATE/
    # ROUTEDNESS trustworthiness broadly, not specifically the route field.
    if _web_xml_raw_text is not None and parsed_web_xml is None:
        blind.append(
            f"web.xml at {_web_xml_rel_path(webroot_cfg)} was read but "
            f"carries no <web-app> root — container denial not evaluated")
    elif parsed_web_xml is None and routes_cfg:
        web_xml_rel = _web_xml_rel_path(webroot_cfg)
        if _web_xml_path(repo, webroot_cfg).exists():
            blind.append(
                f"web.xml could not be read at {web_xml_rel} — container "
                f"denial not evaluated; routes reflect the declared "
                f"rules only")
        else:
            blind.append(
                f"no web.xml at {web_xml_rel} — container denial not "
                f"evaluated; routes reflect the declared rules only")
    # The fail-closed UNPARSEABLE branch (web.xml
    # WAS read and DOES carry a security-constraint, but this reader
    # could not trust one of its exact patterns -- parse_web_xml's own
    # "unparseable" case) gets its own sentence too, unconditional on
    # routes_cfg -- unlike the absent/unreadable cases above, this is
    # about GATE/ROUTEDNESS trustworthiness broadly (every unit's
    # access_gate is computed from routedness, whether or not a
    # `route` is ever claimed), not specifically about the `route` field.
    elif parsed_web_xml is not None and parsed_web_xml.get("unparseable"):
        blind.append(
            f"web.xml at {_web_xml_rel_path(webroot_cfg)} carries a "
            f"security-constraint this reader could not parse — "
            f"container denial evaluated fail-closed")
    coverage = {
        "parsed": PARSED_GLOBS,
        "skipped": sorted(
            [{"glob": f"*{e}", "reason": "no symbol grammar in v1"}
             for e in skipped_exts],
            key=lambda d: d["glob"]),
        "blind": blind,
        # always
        # present, even at 0 -- an honest empty state
        # is a stated fact, never a silently absent key. Non-zero only
        # when access_gates rules are actually configured AND at least one
        # unit's language has no blanking grammar -- classify_access_gate's
        # has_grammar clause; see its own docstring for the fabricated-
        # verdict class this closes.
        "gate_skipped_no_grammar": len(gate_skipped_no_grammar),
        "gate_skipped_no_grammar_files": sorted(gate_skipped_no_grammar)[
            :GATE_SKIPPED_NO_GRAMMAR_SAMPLE_CAP],
    }
    if len(gate_skipped_no_grammar) > GATE_SKIPPED_NO_GRAMMAR_SAMPLE_CAP:
        coverage["gate_skipped_no_grammar_files_omitted"] = (
            len(gate_skipped_no_grammar) - GATE_SKIPPED_NO_GRAMMAR_SAMPLE_CAP)
    totals = {
        "files": len(files), "symbols": total_symbols,
        "unclassified": unclassified,
        "by_family": dict(sorted(by_family.items())),
        "by_kind": dict(sorted(by_kind.items())),
    }
    return {"files": files, "coverage": coverage, "totals": totals}


# ===========================================================================
# Carry-forward for the file plane: rename detection, exact-unambiguous only
# ===========================================================================

def compute_renamed_from(baseline_files: list, current_files: list) -> dict:
    cur_uids = {f["uid"] for f in current_files}
    base_uids = {f["uid"] for f in baseline_files}
    removed = [f for f in baseline_files if f["uid"] not in cur_uids]
    added_uids = cur_uids - base_uids

    by_sha_removed = defaultdict(list)
    for f in removed:
        by_sha_removed[f["sha1"]].append(f["uid"])
    by_sha_added = defaultdict(list)
    for f in current_files:
        if f["uid"] in added_uids:
            by_sha_added[f["sha1"]].append(f["uid"])

    renamed = {}
    for sha, old_uids in by_sha_removed.items():
        new_uids = by_sha_added.get(sha, [])
        if len(old_uids) == 1 and len(new_uids) == 1:
            renamed[new_uids[0]] = old_uids[0]
    return renamed


# ===========================================================================
# The artifact — results/symbols.json
# ===========================================================================

# sha1 over the canonical JSON of the config keys
# that shape extraction, following _SEMANTIC_CFG_KEYS' discipline
# (pipeline.py:106-121): only keys that change what the instrument sees.
# access_gate_default and stale_after_hours are deliberately EXCLUDED --
# cosmetic (a label/threshold choice, never a shape of what gets read).
_CONFIG_HASH_KEYS = (
    "include_ext", "exclude_dirs", "exclude_globs", "include_globs",
    "families", "groups", "webroot", "asset_roots", "asset_exclude",
    "access_gates", "routes", "edge_calls_cap",
)


def config_hash(cfg) -> str:
    """sha1 over EXACTLY the 12 keys listed above, shared by
    symbols.json AND edges.json (the identical hash appears in both)."""
    payload = json.dumps(
        {k: getattr(cfg, k, None) for k in _CONFIG_HASH_KEYS}, sort_keys=True)
    return "sha1:" + hashlib.sha1(payload.encode("utf-8")).hexdigest()[:12]


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_symbols_artifact(repo, manifest: list, cfg, *,
                           generated_at: str | None = None,
                           baseline_files: list | None = None,
                           cache: "FileCache | None" = None,
                           coverage_bounds: dict | None = None,
                           inventory_sha256: str | None = None) -> dict:
    """`generated_at` is the scan's one shared stamp: the orchestrator
    reads the clock once per scan and hands the same moment to every
    deterministic artifact, so one run's files join on their stamp. A
    bare call stamps its own write time (build and write are separated so
    a golden-bytes test can pin the stamp without touching disk twice). `cache`
    is the shared FileCache -- omit it and this call builds a
    FileCache of its own. `coverage_bounds` is the inventory's
    exclusion record, so this artifact names every file the inventory
    dropped; None declares the exclusions unknown rather than claiming
    none. `inventory_sha256` digests the inventory.json this artifact was
    built from, the key that joins it to its edges.json."""
    # JAVA_SPAN_WALK_FALLBACKS is a process-global Counter. It is reset
    # HERE, at this entry, so its count is PER-SCAN (this call's own
    # fallbacks only, never a prior scan's carried-over total in a
    # long-lived process); it is read back below, after the scan that
    # populates it, so it is CONSUMED rather than merely written.
    # The uid-sample list and the attributed-file tally clear with it --
    # one lifecycle, never several.
    global JAVA_SPAN_WALK_FALLBACK_FILES
    global PYTHON_PATTERN_FALLBACK_FILES
    JAVA_SPAN_WALK_FALLBACKS.clear()
    del JAVA_SPAN_WALK_FALLBACK_SAMPLES[:]
    JAVA_SPAN_WALK_FALLBACK_FILES = 0
    # the Python tier's fallback tally shares that one lifecycle exactly, so a
    # count belongs to this scan and no earlier one
    PYTHON_PATTERN_FALLBACK_FILES = 0
    # The C grammar's counted-not-read facts and its refusals share that
    # lifecycle exactly: cleared here so a count is this scan's own, read
    # back below so they are CONSUMED rather than merely written.
    C_HELD_COUNTS.clear()
    C_DEFINITION_REFUSALS.clear()
    # Ruby: the identical per-scan lifecycle as the C grammar's own
    # counted-not-read facts just above -- cleared here so a count is
    # this scan's own, read back below (rb_visibility_unstated_methods,
    # computed further down, is NOT a per-file increment and so is never
    # cleared here -- it is a whole-scan population, recomputed fresh on
    # every call).
    RB_HELD_COUNTS.clear()
    RB_DEFINITION_REFUSALS.clear()
    # C++: the same per-scan lifecycle -- these two counters are written on
    # every scan, so without this clear a second scan in one process would
    # disclose the first scan's numbers added to its own. Both are read back
    # below, so they are CONSUMED rather than merely written: a counter that
    # is only ever incremented cannot fail visibly.
    CPP_HELD_COUNTS.clear()
    CPP_HEADER_COUNTS.clear()
    SWIFT_HELD_COUNTS.clear()
    # Go: the same per-scan lifecycle.
    GO_HELD_COUNTS.clear()
    # Rust's counters accumulate the same way and are cleared the same way.
    RS_HELD_COUNTS.clear()
    plane = build_file_plane(repo, manifest, cfg, cache=cache)
    files = plane["files"]
    if baseline_files:
        renamed = compute_renamed_from(baseline_files, files)
        by_uid = {f["uid"]: f for f in files}
        for new_uid, old_uid in renamed.items():
            by_uid[new_uid]["renamed_from"] = old_uid
    coverage = plane["coverage"]
    # ADDITIVE key, present only
    # when this scan's own walker actually fell back at least once --
    # absent (never a present-and-zero dict) on every clean scan, the
    # same "absent is not false" posture every other optional coverage
    # key in this artifact already takes. The uid samples ride the same
    # gate: nonempty samples imply a nonzero counter (a sample is only
    # ever appended when a file's extraction grew the counter), and the
    # samples key is additionally omitted when a DIRECT
    # extract_java_symbols caller grew the counter with no file plane in
    # scope to attribute a uid. The samples emit SORTED (same as
    # parse_error_files and gate_skipped_no_grammar_files), beside the
    # true attributed-file tally and -- only when the cap bit -- the
    # count of files the cap cut, so a capped list can never read as
    # complete.
    # The Python tier's own degraded-read tally, on the same terms: emitted only
    # when a file actually took the fallback arm, so a scan whose every Python
    # file parsed carries no such key.
    if PYTHON_PATTERN_FALLBACK_FILES:
        coverage = dict(coverage)
        coverage["python_pattern_fallback_files"] = PYTHON_PATTERN_FALLBACK_FILES
    if JAVA_SPAN_WALK_FALLBACKS:
        coverage = dict(coverage)
        coverage["java_span_fallbacks"] = dict(JAVA_SPAN_WALK_FALLBACKS)
        if JAVA_SPAN_WALK_FALLBACK_SAMPLES:
            coverage["java_span_fallback_samples"] = sorted(
                JAVA_SPAN_WALK_FALLBACK_SAMPLES)
            coverage["java_span_fallback_files"] = (
                JAVA_SPAN_WALK_FALLBACK_FILES)
            if (JAVA_SPAN_WALK_FALLBACK_FILES
                    > JAVA_SPAN_WALK_FALLBACK_SAMPLE_CAP):
                coverage["java_span_fallback_samples_omitted"] = (
                    JAVA_SPAN_WALK_FALLBACK_FILES
                    - JAVA_SPAN_WALK_FALLBACK_SAMPLE_CAP)
    # The C grammar's own counts, ADDITIVE and absent on a scan that held
    # no C -- the same "absent is not false" posture the java key above
    # takes, so a repo with no .c/.h file is byte-untouched by this
    # emission. One flat token per counted-not-read fact (each named by
    # the sentence that discloses it); the refusals ride ONE key split by
    # CAUSE, the shape java_span_fallbacks already established.
    if C_HELD_COUNTS or C_DEFINITION_REFUSALS:
        coverage = dict(coverage)
        for token in C_HELD_TOKENS:
            if C_HELD_COUNTS[token]:
                coverage[token] = C_HELD_COUNTS[token]
        if C_DEFINITION_REFUSALS:
            coverage["c_definitions_refused"] = dict(C_DEFINITION_REFUSALS)
    # Ruby: the same additive, absent-on-a-clean-scan posture as
    # the C block above, plus the one population this pass computes
    # separately (rb_visibility_unstated_methods is not a RB_HELD_COUNTS
    # token -- it is a whole-scan walk, never a per-file increment).
    # `files`/`repo`/`cache` are already in scope here from the call to
    # build_file_plane above.
    rb_unstated = rb_visibility_unstated_methods(files, repo, cache=cache)
    if RB_HELD_COUNTS or RB_DEFINITION_REFUSALS or rb_unstated:
        coverage = dict(coverage)
        for token in RB_HELD_TOKENS:
            if RB_HELD_COUNTS[token]:
                coverage[token] = RB_HELD_COUNTS[token]
        attr_held, other_held = _rb_meta_family_sums(RB_HELD_COUNTS)
        if attr_held:
            coverage[RB_META_ATTR_HELD] = attr_held
        if other_held:
            coverage[RB_META_OTHER_HELD] = other_held
        if rb_unstated:
            coverage[RB_VISIBILITY_UNSTATED_METHODS] = rb_unstated
        # THESE TWO BELONG TO RUBY and stay inside this guard: under the
        # C++ guard below, a Ruby-only scan (both C++ counters empty)
        # would emit none of Ruby's per-scan sentences. A guard placed
        # between a block's head and its tail swallows the tail without
        # any line of it changing; the fixture tests that run a REAL Ruby
        # scan are what catch that.
        if RB_DEFINITION_REFUSALS:
            coverage["rb_definitions_refused"] = dict(RB_DEFINITION_REFUSALS)
        rb_sentences = rb_symbol_blind_sentences(coverage)
        if rb_sentences:
            coverage["blind"] = list(coverage["blind"]) + rb_sentences
    # C++: same additive, absent-on-a-clean-scan posture. Two
    # families, and they answer different questions:
    #   CPP_HELD_TOKENS    -- what the C++ grammar counted rather than read.
    #   CPP_HEADER_TOKENS  -- the header-language verdicts. `cpp_headers_read_as_cpp`
    #     is the number this verdict exists for; the other three are the ways
    #     the flip DECLINED, and a scan that reports zero flips with a
    #     non-zero refusal count is telling a very different story from one
    #     that simply had no headers. Emitting only the wins would make a
    #     silent refusal indistinguishable from a clean C repo.
    # PLACED AFTER RUBY'S BLOCK IN FULL, never between its head and tail.
    if (CPP_HELD_COUNTS or CPP_HEADER_COUNTS or SWIFT_HELD_COUNTS
            or GO_HELD_COUNTS or RS_HELD_COUNTS):
        coverage = dict(coverage)
        for tokens, counts in ((CPP_HELD_TOKENS, CPP_HELD_COUNTS),
                               (CPP_HEADER_TOKENS, CPP_HEADER_COUNTS),
                               # Swift: same additive,
                               # absent-on-a-clean-scan posture.
                               (SWIFT_HELD_TOKENS, SWIFT_HELD_COUNTS),
                               # Same posture again. Without this pair
                               # the Go extractor's five counters would be written
                               # and never read -- silently zero under the
                               # disclosure_ref that names them.
                               (GO_HELD_TOKENS, GO_HELD_COUNTS),
                               # Rust's counters, the same posture.
                               (RS_HELD_TOKENS, RS_HELD_COUNTS)):
            for token in tokens:
                if counts[token]:
                    coverage[token] = counts[token]
    # Local import: .config imports this module and .inventory imports
    # .config, so a module-level import would close that cycle.
    from .inventory import unknown_coverage_bounds
    coverage = dict(coverage)
    coverage["coverage_bounds"] = (
        coverage_bounds if coverage_bounds is not None
        else unknown_coverage_bounds())
    if inventory_sha256 is not None:
        coverage["inventory_sha256"] = inventory_sha256
    return {
        "v": 1,
        "generated_at": generated_at if generated_at is not None else _now_iso(),
        "instrument": dict(INSTRUMENT),
        "engine": f"ambitgraph {__version__}",
        "config_hash": config_hash(cfg),
        "stale_after_hours": getattr(cfg, "stale_after_hours", 48) or 48,
        "coverage": coverage,
        "files": files,
        "totals": plane["totals"],
    }


# ===========================================================================
# Identity join: the
# LLM plane stays UNTOUCHED. This never mutates a unit dict; it returns a
# fresh side-table keyed by anchor for the caller (pipeline.assemble) to
# attach as an ADDITIVE field.
# ===========================================================================

_TOKEN_RX = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")


def symbol_lookup(file_row: dict) -> dict:
    """bare declared name -> [(disambiguated_id, symbol_dict), ...].

    A `kind == "constructor"` candidate is SKIPPED here --
    a Java constructor shares its bare name with its own enclosing class
    by construction, so including it would turn an unambiguous class
    hook into a false two-candidate collision, downgrading a real
    "exact" match to "none" for no reason a caller would ever intend
    ("by_bare keys on bare names and two candidates yield
    match 'none'"). `disambiguated_ids` still runs over the FULL,
    unfiltered symbol list first, so id numbering (~2, ~3, ...) stays
    exactly what it would be without this skip -- only THIS lookup
    excludes the constructor entry, at the source, so every consumer
    (resolve_unit_symbol) inherits the skip uniformly."""
    syms = file_row.get("symbols") or []
    ids = disambiguated_ids(syms)
    by_bare = defaultdict(list)
    for sym, lid in zip(syms, ids):
        if sym["kind"] == "constructor":
            continue
        by_bare[sym["name"]].append((lid, sym))
    return by_bare


def resolve_unit_symbol(unit: dict, files_by_uid: dict) -> dict:
    """One LLM unit -> its `symbol` join record. Never a guess: ambiguity
    (two candidates, whether by exact name collision or by prose token)
    always resolves to match:'none' -- data, not a hole."""
    uid = unit.get("file")
    file_row = files_by_uid.get(uid)
    if not file_row or not file_row.get("symbols"):
        return {"match": "none"}
    hook = (unit.get("hook") or unit.get("anchor", "").split("::")[-1]).strip()
    by_bare = symbol_lookup(file_row)

    if hook in by_bare:
        candidates = by_bare[hook]
        if len(candidates) == 1:
            lid, sym = candidates[0]
            return {"id": f"{uid}#{lid}", "name": sym["name"],
                    "line": sym["line"], "kind": sym["kind"], "match": "exact"}
        return {"match": "none"}

    tokens = set(_TOKEN_RX.findall(hook))
    resolved = [(lid, s) for tok in tokens if tok in by_bare
               for (lid, s) in by_bare[tok]]
    # Keyed on the DISAMBIGUATED symbol id, not (line,
    # name) -- two same-name-same-line overloads (lids "foo"/"foo~2")
    # share one (line, name) tuple, so a (line, name) key would collapse them
    # to a false "one candidate" and pick one of them arbitrarily. A
    # disambiguated id is unique per symbol within a file BY
    # CONSTRUCTION, so this can never under-count real ambiguity.
    distinct = {lid for lid, _ in resolved}
    if len(distinct) == 1:
        lid, sym = resolved[0]
        return {"id": f"{uid}#{lid}", "name": sym["name"],
                "line": sym["line"], "kind": sym["kind"], "match": "unique_token"}
    return {"match": "none"}


def resolve_unit_symbols(units: list, files_by_uid: dict) -> dict:
    return {u["anchor"]: resolve_unit_symbol(u, files_by_uid) for u in units}


def units_without_symbol_count(resolved: dict) -> int:
    return sum(1 for v in resolved.values() if v.get("match") == "none")
