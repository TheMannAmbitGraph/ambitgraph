"""Adversarial cases for constructors, enum-constant/interface composition
and javadoc-through-annotations, beyond what
tests/test_symbols_java_gaps.py's own (disclosure-paired) fixtures cover.
Every fixture here reaches its symbols through the real extraction path
(extract_java_symbols/extract_jsp_symbols) -- never a hand-built symbol
dict.
"""
from ambitgraph import symbols as sym


# ===========================================================================
# Constructors.
# ===========================================================================

def test_compact_record_constructor_is_read_as_constructor_kind():
    """`public Point { ... }` -- a compact record constructor, NO
    parameter list at all (Java forbids one here) -- matched by the
    record-only compact-ctor shape, distinct from the paren form. Revert
    the compact-ctor search (kind=="record" branch in
    _java_constructor_decls) and this goes red: no kind=="constructor"
    entry exists at all, only the record's own name (kind "record")."""
    text = (
        "package com.example;\n\n"
        "public record Point(int x, int y) {\n"
        "    public Point {\n"
        "        if (x < 0 || y < 0) throw new IllegalArgumentException();\n"
        "    }\n"
        "}\n"
    )
    syms = sym.extract_java_symbols(text)
    record_syms = [s for s in syms if s["kind"] == "record"]
    ctor_syms = [s for s in syms if s["kind"] == "constructor"]
    assert len(record_syms) == 1 and record_syms[0]["name"] == "Point"
    assert len(ctor_syms) == 1 and ctor_syms[0]["name"] == "Point"
    assert ctor_syms[0]["visibility"] == "public"


def test_constructor_with_its_own_generic_type_parameter_is_read():
    """`public <T> Box(T item) { }` -- a constructor's OWN generic
    type-parameter list (independent of the class's, which here has
    none) between the modifiers and the name."""
    text = (
        "package com.example;\n\n"
        "public class Box {\n"
        "    public <T> Box(T item) {\n"
        "    }\n"
        "}\n"
    )
    syms = sym.extract_java_symbols(text)
    ctor_syms = [s for s in syms if s["kind"] == "constructor"]
    assert len(ctor_syms) == 1
    assert ctor_syms[0]["name"] == "Box"


def test_nested_types_each_resolve_their_own_constructor_to_the_innermost_span():
    """Outer's constructor and Inner's (nested) constructor are each
    found independently, attributed to their own enclosing span --
    Outer's ctor search never mistakes Inner's differently-named
    constructor for its own (name equality is per-span), and both are
    read at their own correct immediate depth."""
    text = (
        "package com.example;\n\n"
        "public class Outer {\n"
        "    public Outer() {\n"
        "    }\n\n"
        "    static class Inner {\n"
        "        public Inner() {\n"
        "        }\n"
        "    }\n"
        "}\n"
    )
    syms = sym.extract_java_symbols(text)
    ctor_names = {s["name"] for s in syms if s["kind"] == "constructor"}
    assert ctor_names == {"Outer", "Inner"}


def test_enum_constants_with_constructor_style_args_stay_unmatched():
    """`ACTIVE(1)`/`INACTIVE(0)` -- enum constants carrying constructor-
    style argument lists (a very common real shape) -- are NOT read as
    constructors or methods: a bare token before the paren, no separate
    ret+name pair for the method grammar, and their name never equals
    the enclosing span's own name ("Status") for the constructor
    grammar either. The enum's REAL private constructor, right below
    them, IS read correctly as kind "constructor". This fixture is also
    why symbol_lookup's kind=="constructor" skip matters concretely: a
    naive {name: symbol} dict here would let the LATER constructor
    entry silently overwrite the EARLIER enum-declaration entry under
    the shared key "Status" -- which is exactly the false collision
    resolve_unit_symbol's own by_bare lookup is protected against
    (test_symbol_lookup_skips_constructor_candidates_keeps_class_hook_exact,
    below)."""
    text = (
        "package com.example;\n\n"
        "public enum Status {\n"
        "    ACTIVE(1), INACTIVE(0);\n\n"
        "    private final int code;\n\n"
        "    private Status(int code) {\n"
        "        this.code = code;\n"
        "    }\n"
        "}\n"
    )
    syms = sym.extract_java_symbols(text)
    enum_syms = [s for s in syms if s["kind"] == "enum"]
    ctor_syms = [s for s in syms if s["kind"] == "constructor"]
    assert len(enum_syms) == 1 and enum_syms[0]["name"] == "Status"
    assert len(ctor_syms) == 1 and ctor_syms[0]["name"] == "Status"
    assert ctor_syms[0]["visibility"] == "private"
    names = {s["name"] for s in syms}
    assert "ACTIVE" not in names
    assert "INACTIVE" not in names


def test_symbol_lookup_skips_constructor_candidates_keeps_class_hook_exact():
    """The identity-join skip (symbol_lookup): a class and its own
    explicit constructor share one bare name ("Widget") by construction
    -- without the skip, by_bare["Widget"] would carry BOTH candidates
    and resolve_unit_symbol's own len(candidates)==1 check would fail,
    downgrading an unambiguous class hook to match "none". Revert the
    `if sym["kind"] == "constructor": continue` line in symbol_lookup
    and this goes red: `by_bare["Widget"]` would have 2 entries instead
    of 1, and `result["match"]` would read "none" instead of "exact"."""
    text = (
        "package com.example;\n\n"
        "public class Widget {\n"
        "    public Widget() {\n"
        "    }\n"
        "}\n"
    )
    syms = sym.extract_java_symbols(text)
    file_row = {"symbols": syms}

    by_bare = sym.symbol_lookup(file_row)
    assert len(by_bare["Widget"]) == 1
    assert by_bare["Widget"][0][1]["kind"] == "class"

    unit = {"file": "Widget.java", "hook": "Widget",
           "anchor": "Widget.java::Widget"}
    result = sym.resolve_unit_symbol(unit, {"Widget.java": file_row})
    assert result["match"] == "exact"
    assert result["kind"] == "class"


# ===========================================================================
# `default` and `strictfp` are in _JAVA_MODIFIER_WORDS (method modifiers)
# and `strictfp` is in _JAVA_CLASS_MODIFIERS (class headers). Neither word
# can ever be a return type, so the modifier-words phantom guard covers the
# same backtracking shape it covers for every other modifier; without them,
# a `default` interface method (the most common modern-Java interface
# member), a strictfp method, and a `public strictfp class` header would
# all be structurally invisible to the grammar.
# ===========================================================================


def test_default_interface_method_is_read_as_a_method():
    """`default void n() {}` sits at the interface span's own immediate
    depth with `default` as its only modifier -- readable exactly like
    the modifier-less `int plain();` beside it, with the interface's own
    implicit-public visibility.

    REVERT: remove "default" from _JAVA_MODIFIER_WORDS and this goes red
    -- the declaration matches _JAVA_DECL_START not at all (`default`
    cannot parse as a return type followed by a name and a paren), so
    `n` vanishes while `plain` stays."""
    text = (
        "public interface I {\n"
        "    default void n() {}\n"
        "    int plain();\n"
        "}\n"
    )
    by_name = {s["name"]: s for s in sym.extract_java_symbols(text)}
    assert by_name["n"]["kind"] == "method"
    assert by_name["n"]["visibility"] == "public"
    assert by_name["plain"]["kind"] == "method"


def test_strictfp_method_is_read():
    """`public final strictfp double j()` -- three modifiers then a real
    return type. REVERT: remove "strictfp" from _JAVA_MODIFIER_WORDS and
    this goes red -- the modifier run stops before `strictfp`, no
    ret+name pair parses, and `j` vanishes."""
    text = (
        "public class H {\n"
        "    public final strictfp double j() { return 0; }\n"
        "}\n"
    )
    by_name = {s["name"]: s for s in sym.extract_java_symbols(text)}
    assert by_name["j"]["kind"] == "method"
    assert by_name["j"]["visibility"] == "public"


def test_strictfp_class_emits_its_symbol_and_walks_its_span():
    """`public strictfp class Foo` is a legal JLS class header. With
    `strictfp` absent from _JAVA_CLASS_MODIFIERS the header matched
    nothing: no class symbol, and -- because the span walker only builds
    spans for matched headers -- no constructor and no package-private
    member either. All three reading proves both the symbol and the
    walked span.

    REVERT: remove "strictfp" from _JAVA_CLASS_MODIFIERS and this goes
    red three ways -- Foo, its constructor, and `pkg` all vanish."""
    text = (
        "public strictfp class Foo {\n"
        "    public Foo() {}\n"
        "    void pkg() {}\n"
        "}\n"
    )
    kinds = sorted((s["kind"], s["name"])
                   for s in sym.extract_java_symbols(text))
    assert ("class", "Foo") in kinds
    assert ("constructor", "Foo") in kinds
    assert ("method", "pkg") in kinds


# ===========================================================================
# Javadoc-through-annotations -- adversarial fixtures,
# plus the JS/TS-unaffected pin (LANGUAGE-PARAMETERIZED, not a global
# behavior change).
# ===========================================================================

def test_five_stacked_annotations_do_not_break_the_javadoc_bond():
    text = (
        "package com.example;\n\n"
        "public class Controller {\n"
        "    /** Handles the incoming request. */\n"
        "    @RestController\n"
        "    @RequestMapping(\"/api\")\n"
        "    @Validated\n"
        "    @Transactional\n"
        "    @Deprecated\n"
        "    public String handle() {\n"
        "        return \"ok\";\n"
        "    }\n"
        "}\n"
    )
    syms = sym.extract_java_symbols(text)
    by_name = {s["name"]: s for s in syms}
    assert by_name["handle"]["doc"] == "Handles the incoming request."


def test_multiline_annotation_call_does_not_break_the_javadoc_bond():
    text = (
        "package com.example;\n\n"
        "public class Controller {\n"
        "    /** Registers a route. */\n"
        "    @RequestMapping(\n"
        "        value = \"/foo\",\n"
        "        method = RequestMethod.GET\n"
        "    )\n"
        "    public String foo() {\n"
        "        return \"ok\";\n"
        "    }\n"
        "}\n"
    )
    syms = sym.extract_java_symbols(text)
    by_name = {s["name"]: s for s in syms}
    assert by_name["foo"]["doc"] == "Registers a route."


def test_annotated_field_declaration_does_not_steal_the_next_members_doc():
    """`@Autowired private Repo repo;` is a COMPLETE declaration that
    merely BEGINS with an annotation, not a bare annotation line -- a
    `line.startswith("@")` check alone cannot tell the two apart, so the
    line would be walked over as if it were part of an annotation region,
    and the javadoc meant for `repo` would bind to `go` instead -- a WRONG doc string on a real symbol, not a
    miss. `repo` itself is a field, which this grammar's method/
    constructor/type shapes never emit as a symbol at all (only "Svc"
    and "go" appear below) -- the doc must simply stay EMPTY on `go`,
    never inherit "The repository."

    Revert `_java_annotation_line_is_alone` (go back to the bare
    `line.startswith("@")` check) and `go`'s doc reads "The repository."
    instead of "" -- genuinely red, a mis-bind, not a miss."""
    text = (
        "package com.example;\n\n"
        "public class Svc {\n"
        "    /** The repository. */\n"
        "    @Autowired private Repo repo;\n"
        "    public void go() {}\n"
        "}\n"
    )
    syms = sym.extract_java_symbols(text)
    by_name = {s["name"]: s for s in syms}
    assert set(by_name) == {"Svc", "go"}   # repo is not a symbol at all
    assert by_name["go"]["doc"] == ""


def test_two_annotations_stacked_on_one_line_still_pass_the_doc_through():
    """`@Override @SuppressWarnings("x")` on ONE physical line above a
    javadoc'd method is ordinary Java -- the line is nothing but
    annotations, so the annotation-region walk must step over it and
    bind the javadoc above it, exactly as it does for the same two
    annotations on two lines. _java_annotation_line_is_alone consumes
    `@Name` + optional balanced `(...)` in a LOOP, so any number of
    annotations on the line stay walkable while a line carrying a real
    declaration after its annotation (`@Autowired private Repo repo;`,
    pinned below) is still rejected.

    REVERT: make the predicate single-shot again (match one `@Name` +
    optional `(...)` and require the remainder empty) and this goes red
    -- `go`'s doc reads "" instead of "Should still bind."."""
    text = (
        "package com.example;\n\n"
        "public class C {\n"
        "    /** Should still bind. */\n"
        "    @Override @SuppressWarnings(\"x\")\n"
        "    public void go() {}\n"
        "}\n"
    )
    syms = sym.extract_java_symbols(text)
    by_name = {s["name"]: s for s in syms}
    assert by_name["go"]["doc"] == "Should still bind."


def test_annotation_arg_string_literal_parens_do_not_corrupt_the_deficit():
    """The paren-
    deficit accounting in `_java_annotation_skip` must run over a
    comment/string-BLANKED view, never raw text. `@Foo(":-)")` is a
    perfectly ordinary, SELF-CONTAINED one-line annotation call -- but
    its string argument's own text contains an unbalanced-looking `)`
    (part of the ":-)" emoticon), which on the RAW line makes
    `line.count(")") - line.count("(")` read 1, not 0: two real closing
    parens (one inside the string, one closing the call) against one
    real opening paren. A nonzero deficit here means a
    raw-counting walk never confirms this line as the annotation's own
    terminal opener at all -- it just keeps walking upward, treating the
    string's own text as if it were an unclosed multi-line continuation
    -- and the javadoc directly above the annotation is never bound.

    Revert the blanked-view change in `_doc_above_block` (pass raw
    `before_lines` to `_java_annotation_skip`) and `go`'s doc reads "" instead of "Handles it." --
    genuinely red, a miss caused by a false-positive deficit, not a
    mis-bind."""
    text = (
        "package com.example;\n\n"
        "public class Svc {\n"
        "    /** Handles it. */\n"
        "    @Foo(\":-)\")\n"
        "    public void go() {}\n"
        "}\n"
    )
    syms = sym.extract_java_symbols(text)
    by_name = {s["name"]: s for s in syms}
    assert by_name["go"]["doc"] == "Handles it."


def test_java_extraction_blanks_the_file_once_never_once_per_declaration(monkeypatch):
    """The annotation-region walk reads a comment/string-blanked view --
    but that view is the ONE "\\n"-split of the one blank the extraction
    already computed (extract_java_symbols' own `blanked`, split once in
    _java_declarations and threaded into _doc_above_block as
    `blanked_lines`), never re-blanked per declaration. Re-blanking the
    whole file prefix once per declaration is O(declarations x
    filesize): a per-character pass over a growing prefix, run for every
    method/constructor/type in the file, which turns a large generated
    .java file from sub-second into minutes with no counter and no
    disclosure. Pinned as a CALL COUNT (deterministic), never
    wall-clock: one extraction of an N-method class must run _blank_lang
    EXACTLY once -- the extraction's own top-level blank of the full
    text, no more (a per-declaration re-blank) and no fewer (a skipped
    top-level blank). The javadocs still binding through their @Override
    lines proves the shared split view feeds the same walk.

    REVERT: stop passing the shared line lists at the java call sites
    (or drop the split in _java_declarations) -- with no caller view at
    all, _doc_above_block's annotation walk re-blanks the prefix itself
    per declaration and this goes red: the count reads N+2 (one per
    method, one for the class declaration, plus the top-level blank)
    instead of 1. The prefix-slice class this pin cannot see (work done
    through str slicing, which no call counter counts) is pinned by the
    slice-meter test below."""
    n = 30
    members = "".join(
        f"    /** Doc {i}. */\n"
        f"    @Override\n"
        f"    public int m{i}() {{\n"
        f"        return {i};\n"
        f"    }}\n\n"
        for i in range(n)
    )
    text = "public class Big {\n" + members + "}\n"

    calls = {"n": 0}
    real_blank_lang = sym._blank_lang

    def counting(t, lang):
        calls["n"] += 1
        return real_blank_lang(t, lang)

    monkeypatch.setattr(sym, "_blank_lang", counting)
    syms = sym.extract_java_symbols(text)
    method_syms = [s for s in syms if s["kind"] == "method"]
    assert len(method_syms) == n
    # every javadoc still binds through its own @Override line -- the
    # shared split view is behaviorally identical to a per-declaration
    # re-blank (blank() is length-and-newline-preserving,
    # so the whole-file blank's lines equal the blank of the prefix's
    # lines for every span closed before the declaration).
    assert all(s["doc"] == f"Doc {i}."
               for i, s in enumerate(method_syms))
    # exactly ONE blank per extraction: the top-level view itself.
    assert calls["n"] == 1


def test_java_extraction_never_takes_whole_prefix_slices_per_declaration(
        monkeypatch):
    """The scaling guard the call-count pin above structurally cannot
    be: work done through plain str slicing (`text[:decl_start_idx]`)
    calls no counted function, so a per-declaration whole-prefix slice
    or split keeps that pin green while java extraction degrades to
    O(declarations x filesize). Pinned DETERMINISTICALLY, never
    wall-clock: the raw text goes in as a str subclass that sums the
    length of every slice taken from it, and `_blank_lang`'s return is
    wrapped in the same meter so the BLANKED view's slices count too --
    without that second wrap, a caller drifting from the shared
    `blanked_lines` list back to the `blanked_text` fallback tier
    re-creates the quadratic class on a view this meter would never
    see. A linear extraction touches each byte of either view a bounded
    number of times -- the top-level blank, the span walk, and
    per-declaration signature windows, measured at ~5.0x the file's own
    size on this fixture across BOTH views -- so the budget of 8x holds
    with margin and no timer. A per-declaration prefix slice sums to
    ~declarations/2 x filesize instead (~200x the file's size at
    N=400), two orders of magnitude past the budget: red on the first
    such slice class, whatever its constant factor and whichever view
    it slices.

    REVERT (either direction): make _doc_above_block slice/split the
    whole RAW prefix per declaration again (drop the shared
    raw_lines/line_offsets threading so it falls back to
    `text[:decl_start_idx].split(...)`) -- measured 202x; or pass
    `blanked_text=blanked` instead of `blanked_lines` at the java call
    sites so the BLANKED prefix is sliced per declaration -- measured
    204x. Both explode past the 8x asserted here."""
    sliced = {"bytes": 0}

    class Meter(str):
        def __getitem__(self, key):
            piece = str.__getitem__(self, key)
            sliced["bytes"] += len(piece)
            return piece

    real_blank_lang = sym._blank_lang

    def metered_blank_lang(text_arg, lang):
        return Meter(real_blank_lang(text_arg, lang))

    monkeypatch.setattr(sym, "_blank_lang", metered_blank_lang)

    n = 400
    members = "".join(
        f"    /** Doc {i}. */\n"
        f"    @Override\n"
        f"    public int m{i}() {{\n"
        f"        return {i};\n"
        f"    }}\n\n"
        for i in range(n)
    )
    text = Meter("public class Big {\n" + members + "}\n")
    syms = sym.extract_java_symbols(text)
    method_syms = [s for s in syms if s["kind"] == "method"]
    assert len(method_syms) == n
    # the docs still bind, so the walk this budget constrains is the
    # real one, not a short-circuited stub.
    assert all(s["doc"] == f"Doc {i}."
               for i, s in enumerate(method_syms))
    assert sliced["bytes"] <= 8 * len(text), sliced["bytes"]


def test_doc_above_block_skip_annotations_is_opt_in_js_paths_unaffected():
    """Javadoc-through-annotations is LANGUAGE-PARAMETERIZED: `_doc_above_block`'s
    annotation-region skip is OFF by default -- the shape every JS/TS call
    site uses -- and ON only when a caller opts in (every java call site
    does). One fixture, both
    behaviors, proving the parameterization is real rather than a
    silent global behavior change: the SAME javadoc-then-decorator text
    binds with `skip_annotations=True` and stays empty with the
    (default) False, the exact JS/TS shape."""
    text = (
        "/** Handles the click. */\n"
        "@Override\n"
        "handleClick() {}\n"
    )
    decl_idx = text.index("handleClick()")
    assert sym._doc_above_block(text, decl_idx) == ""
    assert (sym._doc_above_block(text, decl_idx, skip_annotations=True)
           == "Handles the click.")
