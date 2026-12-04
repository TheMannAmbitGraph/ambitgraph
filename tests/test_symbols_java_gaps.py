"""Pins ambitgraph/symbols.py's Java declaration grammar against the gaps
BLIND_SENTENCES discloses, one plain sentence per gap.

Seven shapes the grammar reads have NO sentence in BLIND_SENTENCES:
modifier-less (package-private) methods, constructors, interface, enum
and record declarations, a javadoc separated from its declaration by an
annotation line, and sealed/non-sealed classes. Each of those tests below
keeps a behavioral half (the engine READS the shape, proven against a
small fixture through the real extraction path) and asserts the sentence
that would deny the shape is ABSENT -- adding one would ship a disclosure
the engine itself falsifies.

Own-line class modifiers are still a real gap, inherent to the
line-anchored header match; its test pairs membership with behavior.
Three further gaps carry their own
membership + behavioral pairs at the end of this file: a modifier-less
method inside an ANONYMOUS class body, an annotation-type
(`@interface`) declaration and its modifier-less elements, and a
declaration hidden behind a SAME-LINE annotation -- for each, the
behavioral half proves the gap is REAL (the shape is NOT read) and the
membership half proves the disclosure ships.
"""
from ambitgraph import symbols as sym

_MODIFIER_LESS_METHOD_SENTENCE = (
    "A Java method declared with none of `public`/`private`/`protected`/"
    "`static` — a true package-private method (Java's own default "
    "visibility), or one carrying only `final`/`synchronized`/`abstract`/"
    "`native` with none of those four alongside it — is not read: the "
    "declaration grammar requires at least one of `public`/`private`/"
    "`protected`/`static` before it recognizes a method signature at all."
)

_CONSTRUCTOR_SENTENCE = (
    "A Java constructor is not read as a symbol — the declaration "
    "grammar always expects a return type before the method name "
    "(`Modifiers ReturnType name(...)`), and a constructor supplies no "
    "return type at all (`Modifiers ClassName(...)`), so it never "
    "matches."
)

_INTERFACE_SENTENCE = (
    "A Java `interface` declaration is not read as a symbol — only the "
    "`class` keyword is recognized as a type declaration, so an "
    "interface's own name is never extracted. An interface method "
    "written with NO modifier at all — Java's implicit public-abstract "
    "default for interface methods — is invisible for the same reason a "
    "modifier-less class method is; an interface method written "
    "explicitly `public` or `static` IS read like any other method, "
    "orphaned, with no interface symbol for it to attach to."
)

_ENUM_SENTENCE = (
    "A Java `enum` declaration is not read as a symbol — only the "
    "`class` keyword is recognized as a type declaration; an enum's own "
    "name is never extracted."
)

_RECORD_SENTENCE = (
    "A Java `record` declaration is not read as a symbol — only the "
    "`class` keyword is recognized as a type declaration; a record's "
    "own name is never extracted."
)

_SEALED_CLASS_SENTENCE = (
    "A Java class declared `sealed` or `non-sealed` is not read at all "
    "— the class-declaration grammar's modifier alternation is "
    "`public`/`private`/`protected`/`static`/`final`/`abstract`, so it "
    "stops before `sealed`/`non-sealed` and the `class` keyword it must "
    "find immediately after never matches; no class symbol is emitted, "
    "neither the right visibility nor the wrong one."
)

_JAVADOC_ANNOTATION_SENTENCE = (
    "A javadoc block above a Java declaration, separated from it by an "
    "annotation line (`/** ... */` then `@Override` then the "
    "declaration), loses its doc — the lookup requires the nearest "
    "NON-BLANK line above the declaration to itself end the comment "
    "(`*/`); an annotation line in between fails that check and the "
    "declaration's `doc` field comes back empty, even though a blank "
    "line alone would not have broken the bond."
)

_ANONYMOUS_BODY_METHOD_SENTENCE = (
    "A Java method declared inside an ANONYMOUS class body (`new "
    "Runnable() { ... }`) with none of `public`/`private`/`protected`/"
    "`static` is not read — the declaration grammar admits a "
    "modifier-less method at a NAMED type body's immediate depth only, "
    "and an anonymous body is never a named span; a method there "
    "carrying one of those four modifiers IS read like any other "
    "method, orphaned, with no class symbol for it to attach to."
)

_ANNOTATION_TYPE_SENTENCE = (
    "A Java annotation-type declaration (`@interface Marker`) is not "
    "read as a type declaration — the type grammar's kind alternation "
    "is `class`/`interface`/`enum`/`record`, and the leading `@` never "
    "matches it — and an element written with none of `public`/"
    "`private`/`protected`/`static` (`int value() default 3;`, or "
    "`abstract int value();`) inside its body is not read as a member "
    "either, so a file holding only an annotation type written that "
    "way contributes no symbols at all; an element carrying one of "
    "those four modifiers IS read like any other method, orphaned, "
    "with no annotation-type symbol for it to attach to."
)

_SAME_LINE_ANNOTATION_SENTENCE = (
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
    "carrying one of those four modifiers is still read, orphaned."
)


def test_modifier_less_method_now_admitted_and_the_stale_sentence_is_gone():
    """A true package-private method (no
    modifier at all) sitting directly inside a named class's own body --
    ITS IMMEDIATE DEPTH -- is read, visibility "package" (Java's real
    default; nothing here makes it implicitly public the way an
    interface member is). Remove the modifier-less depth-gate admission
    (the `enclosing is None` fallback in
    ambitgraph.symbols._java_declarations) and this goes red:
    `packagePrivateMethod` drops out of `names`. Sentence check: ADDING
    the modifier-less-method sentence to BLIND_SENTENCES fails the `not in`
    half -- the sentence denies the exact read the behavioral half
    above it proves the engine performs."""
    text = (
        "package com.example;\n\n"
        "class Widget {\n"
        "    void packagePrivateMethod() {}\n"
        "}\n"
    )
    syms = sym.extract_java_symbols(text)
    names = {s["name"] for s in syms}
    assert "packagePrivateMethod" in names
    by_name = {s["name"]: s for s in syms}
    assert by_name["packagePrivateMethod"]["visibility"] == "package"
    assert _MODIFIER_LESS_METHOD_SENTENCE not in sym.BLIND_SENTENCES


def test_constructor_is_now_read_as_constructor_kind_and_the_stale_sentence_is_gone():
    """A constructor is read, as its OWN kind
    "constructor" -- never merged into kind "method" (that distinction
    is what keeps the identity join sane; see
    ambitgraph.symbols.symbol_lookup's own kind=="constructor" skip and
    its dedicated pin). Remove the constructor search
    (_java_constructor_decls / its call from _java_declarations) and
    this goes red: no kind=="constructor" entry exists at all,
    `constructor_syms` comes back empty (a bare "Widget" never appearing
    at all, kind "method" or otherwise). Sentence
    check: ADDING the constructor sentence to BLIND_SENTENCES
    fails the `not in` half -- the sentence denies the exact read the
    behavioral half above it proves the engine performs."""
    text = (
        "package com.example;\n\n"
        "public class Widget {\n"
        "    public Widget() {\n"
        "        this.ready = true;\n"
        "    }\n"
        "}\n"
    )
    syms = sym.extract_java_symbols(text)
    # never misread as a plain "method" -- kind "constructor" is its own,
    # separate kind (kind "method" would break the
    # identity join by colliding two candidates under the class's own
    # bare name).
    method_names = {s["name"] for s in syms if s["kind"] == "method"}
    assert "Widget" not in method_names
    constructor_syms = [s for s in syms if s["kind"] == "constructor"]
    assert len(constructor_syms) == 1
    assert constructor_syms[0]["name"] == "Widget"
    assert _CONSTRUCTOR_SENTENCE not in sym.BLIND_SENTENCES


def test_interface_and_modifier_less_member_now_read_and_the_stale_sentence_is_gone():
    """Both halves of the honest interface claim: the interface's own
    name IS read
    (kind "interface"), AND its modifier-less method IS read too --
    context-aware visibility (a modifier-less INTERFACE member is
    implicitly public, Java's own default for that kind alone, read from
    the span map's own enclosing kind) reports "public" for BOTH the
    modifier-less `findById` and the explicitly-`public` `findAll`, so
    the two members agree instead of one being "orphaned". Narrow
    CLASS_DECL to class-only (from class|interface|enum|record) and
    this goes red: "Repository" drops out of `by_name` entirely. Remove
    the modifier-less depth-gate ADMISSION alone (interface kind kept)
    and `findById` drops out too, while `findById`'s visibility
    assertion alone catches the loss of JUST the context-aware carve-out
    (interface kind and modifier-less admission kept, but
    _java_visibility defaulting modifier-less to "package"). Sentence
    check: ADDING the interface sentence to BLIND_SENTENCES fails the `not in`
    half -- the sentence denies the exact reads the behavioral halves
    above it prove the engine performs."""
    text = (
        "package com.example;\n\n"
        "public interface Repository {\n"
        "    Object findById(int id);\n"
        "    public Object findAll();\n"
        "}\n"
    )
    syms = sym.extract_java_symbols(text)
    by_name = {s["name"]: s for s in syms}
    assert by_name["Repository"]["kind"] == "interface"
    assert by_name["findById"]["kind"] == "method"
    assert by_name["findById"]["visibility"] == "public"
    assert by_name["findAll"]["kind"] == "method"
    assert by_name["findAll"]["visibility"] == "public"
    assert _INTERFACE_SENTENCE not in sym.BLIND_SENTENCES


def test_enum_declaration_now_read_and_the_stale_sentence_is_gone():
    """An `enum` declaration's own name is read
    (kind "enum"), via the SAME widened CLASS_DECL alternation as the
    interface, record and sealed-class tests. Remove `enum` from that
    alternation and this goes
    red: "Status" drops out of `by_name` entirely. Sentence
    check: ADDING the enum sentence to BLIND_SENTENCES fails
    the `not in` half -- the sentence denies the exact read the
    behavioral half above it proves the engine performs."""
    text = (
        "package com.example;\n\n"
        "public enum Status {\n"
        "    ACTIVE, INACTIVE\n"
        "}\n"
    )
    syms = sym.extract_java_symbols(text)
    by_name = {s["name"]: s for s in syms}
    assert "Status" in by_name
    assert by_name["Status"]["kind"] == "enum"
    assert _ENUM_SENTENCE not in sym.BLIND_SENTENCES


def test_record_declaration_now_emits_a_record_symbol_and_the_stale_sentence_is_gone():
    """Regression: without `record` in _JAVA_KEYWORD_RETURNS, a compact
    record header would match the METHOD grammar and mint a phantom {"name": "Point", "kind": "method"} entry.
    'record' STAYING in _JAVA_KEYWORD_RETURNS is an ORTHOGONAL guard to
    the record-kind read below --
    remove THAT keyword-set entry alone and `syms` gains that spurious
    method entry even with `record` in _JAVA_TYPE_KIND, so `kind`s stays
    a strict single-element list check.

    The record-kind read: a record header IS read (kind "record", via the
    SAME widened CLASS_DECL alternation the interface, enum and
    sealed-class tests share). Remove `record` from _JAVA_TYPE_KIND and
    this goes red: `syms` comes back `[]`. Sentence check: ADDING the record
    sentence to BLIND_SENTENCES fails the `not in` half -- the sentence
    denies the exact read the behavioral half above it proves the
    engine performs."""
    text = (
        "package com.example;\n\n"
        "public record Point(int x, int y) {\n"
        "}\n"
    )
    syms = sym.extract_java_symbols(text)
    assert len(syms) == 1
    assert syms[0]["name"] == "Point"
    assert syms[0]["kind"] == "record"
    assert _RECORD_SENTENCE not in sym.BLIND_SENTENCES


def test_javadoc_separated_by_annotation_now_binds_and_the_stale_sentence_is_gone():
    """A javadoc comment directly above a
    declaration, separated from it by ONE annotation line, binds --
    _doc_above_block's annotation-region skip (java call sites only)
    walks past `@Override` before checking for the javadoc's own
    closing `*/`. Remove that skip (_java_annotation_skip, or its
    call from _doc_above_block's java call sites) and this goes
    red: `greet`'s `doc` comes back "". Sentence
    check: ADDING the javadoc-through-annotation sentence to
    BLIND_SENTENCES fails the `not in` half -- the sentence denies the
    exact bond the behavioral half above it proves the engine makes."""
    text = (
        "package com.example;\n\n"
        "public class Widget {\n"
        "    /** Builds a greeting. */\n"
        "    @Override\n"
        "    public String greet(String name) {\n"
        "        return \"hi \" + name;\n"
        "    }\n"
        "}\n"
    )
    syms = sym.extract_java_symbols(text)
    by_name = {s["name"]: s for s in syms}
    assert by_name["greet"]["doc"] == "Builds a greeting."
    assert _JAVADOC_ANNOTATION_SENTENCE not in sym.BLIND_SENTENCES


def test_class_modifiers_on_their_own_line_read_package_and_are_disclosed():
    """Own-line class modifiers -- a gap, like @interface reading and
    anonymous-class modifier-less members. Behavior:
    the declaration grammar is line-local (the same limitation the
    method path has) -- a class whose modifier sits on the line
    ABOVE `class` is read as if it carried no modifier at all,
    i.e. `package` visibility, even though the real class is public.
    Disclosure check: dropping this sentence fails the membership
    assertion only; the behavior itself is an inherent property of a
    line-anchored regex, not fixable without widening a shipped pattern."""
    text = (
        "package com.example;\n\n"
        "public\n"
        "class Widget {\n"
        "    int x;\n"
        "}\n"
    )
    syms = sym.extract_java_symbols(text)
    by_name = {s["name"]: s for s in syms}
    assert by_name["Widget"]["visibility"] == "package"
    assert (
        "A Java class whose modifiers are written on their own line "
        "above the `class` keyword — a `public` line, then `class Foo "
        "{` on the next — is read with `package` visibility, never the "
        "real one: the declaration grammar is line-local, so it only "
        "captures a modifier written on the SAME line as `class`."
    ) in sym.BLIND_SENTENCES


def test_sealed_class_now_emits_a_class_symbol_and_the_stale_sentence_is_gone():
    """The class-declaration modifier
    alternation includes `sealed`/`non-sealed`, so a `sealed class`
    (with a `permits` tail -- brace-free by Java's own grammar, tolerated
    by the walker's own header-to-body-open scan same as any other
    extends/implements/permits clause) is read like any other class,
    visibility "public" (real, from the explicit `public` modifier).
    Remove `sealed`/`non-sealed` from the modifier alternation
    (_JAVA_CLASS_MODIFIERS) and this goes red: `syms` comes back
    `[]` -- no class symbol is emitted, neither the right visibility nor
    the wrong one. Sentence check:
    ADDING the sealed/non-sealed sentence to BLIND_SENTENCES
    fails the `not in` half -- the sentence denies the exact read the
    behavioral half above it proves the engine performs."""
    text = (
        "package com.example;\n\n"
        "public sealed class Shape permits Circle, Square {\n"
        "}\n"
    )
    syms = sym.extract_java_symbols(text)
    assert len(syms) == 1
    assert syms[0]["name"] == "Shape"
    assert syms[0]["kind"] == "class"
    assert syms[0]["visibility"] == "public"
    assert _SEALED_CLASS_SENTENCE not in sym.BLIND_SENTENCES


def test_method_inside_anonymous_class_body_is_not_read_and_is_disclosed():
    """The anonymous-class gap, both halves: a modifier-less method
    inside an anonymous class body (`new Runnable() { ... }`) is NOT
    read -- the depth-gate admission covers a NAMED type body's
    immediate depth only, and an anonymous body opens an unnamed
    frame -- while a method there carrying one of
    `public`/`private`/`protected`/`static` IS read, orphaned
    (modifier-carrying matches are never depth-gated), which is exactly
    the carve-out the sentence states. Close the gap (admit
    modifier-less members at anonymous depths) and the `"run" not in
    names` half goes red, forcing this sentence's own exit. Sentence
    revert: dropping the sentence from BLIND_SENTENCES fails the
    membership half. Both behavioral halves executed against the
    current engine through extract_java_symbols."""
    text = (
        "package com.example;\n\n"
        "public class Holder {\n"
        "    Runnable r = new Runnable() {\n"
        "        void run() {}\n"
        "    };\n"
        "    Runnable s = new Runnable() {\n"
        "        public void go() {}\n"
        "    };\n"
        "}\n"
    )
    syms = sym.extract_java_symbols(text)
    names = {s["name"] for s in syms}
    assert "run" not in names
    by_name = {s["name"]: s for s in syms}
    assert by_name["go"]["kind"] == "method"
    assert by_name["go"]["visibility"] == "public"
    assert _ANONYMOUS_BODY_METHOD_SENTENCE in sym.BLIND_SENTENCES


def test_annotation_type_declaration_contributes_no_symbols_and_is_disclosed():
    """The annotation-type gap, both halves: `@interface Marker` is not
    read as a type declaration (the kind alternation never matches the
    leading `@`) and its modifier-less elements are not read as members,
    so the bare fixture contributes NO symbols at all; an element
    written with an explicit `public` IS read, orphaned -- the
    carve-out the sentence states. Close the gap (teach the type
    grammar `@interface`) and the `== []` half goes red, forcing this
    sentence's own exit. Sentence revert: dropping the sentence from
    BLIND_SENTENCES fails the membership half. Both behavioral halves
    executed against the current engine through extract_java_symbols."""
    bare = (
        "package com.example;\n\n"
        "public @interface Marker {\n"
        "    int value() default 3;\n"
        "    String name();\n"
        "}\n"
    )
    assert sym.extract_java_symbols(bare) == []
    carved = (
        "package com.example;\n\n"
        "public @interface Marker {\n"
        "    public int value() default 3;\n"
        "}\n"
    )
    syms = sym.extract_java_symbols(carved)
    assert [(s["name"], s["kind"], s["visibility"]) for s in syms] == [
        ("value", "method", "public")]
    assert _ANNOTATION_TYPE_SENTENCE in sym.BLIND_SENTENCES


def test_same_line_annotation_hides_the_whole_declaration_and_is_disclosed():
    """The same-line-annotation gap, both halves, in BOTH shapes the
    sentence names: a declaration whose annotation sits before its
    modifiers (`@Override public String greet(...)`) is not read at all
    -- `greet` never appears -- and a declaration whose annotation sits
    BETWEEN a modifier and the return type (`public @Cached Shelves
    listShelves()`, the annotation-between-modifier-and-
    return-type form) is equally unread, never mis-read: the class
    symbol is the ONLY symbol its fixture yields, so no phantom method
    is minted from the annotation or the return type either. When the
    hidden declaration is a type header the loss cascades: the body is
    no longer a named span, so its modifier-less member and its
    constructor go unread too, while its modifier-carrying method is
    still read, orphaned -- exactly the shape the sentence states.
    Close the gap (let the grammars span an annotation on the
    declaration line) and the `not in` behavioral halves go red,
    forcing this sentence's own exit. Sentence check: narrowing the
    wording to name only the "preceded ON THE SAME LINE" shape (or
    dropping the sentence) fails the membership half. All behavioral
    halves executed against the current engine through
    extract_java_symbols."""
    text = (
        "package com.example;\n\n"
        "public class Widget {\n"
        "    @Override public String greet(String name) {\n"
        "        return name;\n"
        "    }\n"
        "}\n"
    )
    syms = sym.extract_java_symbols(text)
    assert "greet" not in {s["name"] for s in syms}
    between = (
        "package com.example;\n\n"
        "public class ShelfController {\n"
        "    public @Cached Shelves listShelves() {\n"
        "        return new Shelves();\n"
        "    }\n"
        "}\n"
    )
    syms_between = sym.extract_java_symbols(between)
    # unread, never mis-read: the class symbol alone -- no phantom entry
    # for the method name, the annotation, or the return type.
    assert [(s["name"], s["kind"]) for s in syms_between] == [
        ("ShelfController", "class")]
    legacy = (
        "@Deprecated public class Legacy {\n"
        "    void bare() {}\n"
        "    public Legacy() {}\n"
        "    public void ok() {}\n"
        "}\n"
    )
    syms2 = sym.extract_java_symbols(legacy)
    assert [(s["name"], s["kind"]) for s in syms2] == [("ok", "method")]
    assert _SAME_LINE_ANNOTATION_SENTENCE in sym.BLIND_SENTENCES
