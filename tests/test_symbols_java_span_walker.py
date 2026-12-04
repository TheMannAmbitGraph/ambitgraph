"""The Java class-body walker
-- a single linear brace-depth pass over already-blanked Java text
yielding NAMED type-body spans (class/interface/enum/record headers,
`permits` tails tolerated, an annotation-array's own nested braces
inside a record's compact parameter list never mistaken for the body),
plus the JSP synthetic span (a `<%! %>` body IS class-member context
by JSP semantics).

STATED FAILURE MODE, pinned here directly: an unbalanced depth (an
extra unmatched `}`, or an unclosed `{` still open at EOF) means NO span
map for that text at all, ever -- the grammar falls back to flat,
depth-unaware extraction, and
JAVA_SPAN_WALK_FALLBACKS records which shape tripped it. Never a crash,
never a partial/guessed map.

The span-map API shape (ambitgraph/symbols.py's
_java_type_body_spans/_jsp_scriptlet_span_walk, both private -- consumed
internally by _java_declarations, not a public contract): returns
`(spans, breakpoints)` or `None`. Each span dict: {"kind":
"class"|"interface"|"enum"|"record"|"jsp_scriptlet_body", "name": str |
None (None only for the JSP synthetic span), "depth": int (the brace
depth measured DIRECTLY inside the span's own body -- 1 for a top-level
type, 2 for one nested inside it, ...), "start_line": int (1-based,
the header keyword's own line), "body_start": int (index just after the
body's own opening `{`), "body_end": int (index of the matching closing
`}`)}. `breakpoints` is a strictly-increasing-by-position list of
(index, depth-after) pairs, read via `_depth_at`/bisect to find the
brace depth at any position without re-walking the text.
"""
from ambitgraph import symbols as sym


def _spans(text: str):
    blanked = sym._blank_lang(text, "java")
    walked = sym._java_type_body_spans(blanked)
    assert walked is not None, "expected a successful (non-fallback) walk"
    return walked


# ===========================================================================
# Basic shape + nested "innermost enclosing" resolution.
# ===========================================================================

def test_basic_span_shape_for_a_simple_class():
    text = "public class Widget {\n    int x;\n}\n"
    spans, breakpoints = _spans(text)
    assert len(spans) == 1
    span = spans[0]
    assert span["kind"] == "class"
    assert span["name"] == "Widget"
    assert span["depth"] == 1
    assert span["start_line"] == 1


def test_nested_class_resolves_innermost_enclosing_span():
    """A position directly inside Inner resolves to Inner (depth 2), not
    Outer (depth 1) -- and a position inside Outer but OUTSIDE Inner
    (before Inner's own header) resolves to Outer. Revert
    _enclosing_span_at_immediate_depth's own depth-equality check (drop
    it to "any span containing pos", first match wins) and this goes
    red: a position inside Inner would resolve ambiguously depending on
    span list order instead of deterministically to the innermost one."""
    text = (
        "public class Outer {\n"
        "    int outerField;\n"
        "    class Inner {\n"
        "        int innerField;\n"
        "    }\n"
        "}\n"
    )
    blanked = sym._blank_lang(text, "java")
    spans, breakpoints = _spans(text)
    by_name = {s["name"]: s for s in spans}
    outer, inner = by_name["Outer"], by_name["Inner"]
    assert outer["depth"] == 1
    assert inner["depth"] == 2

    outer_field_pos = blanked.index("outerField")
    inner_field_pos = blanked.index("innerField")
    assert sym._enclosing_span_at_immediate_depth(
        spans, breakpoints, outer_field_pos) is outer
    assert sym._enclosing_span_at_immediate_depth(
        spans, breakpoints, inner_field_pos) is inner


# ===========================================================================
# Header-region shapes the body-open search must tolerate.
# ===========================================================================

def test_record_header_skips_an_annotation_array_inside_its_parameter_list():
    """`record Config(@Bounds({0, 100}) int level) { }` -- the record's
    own compact parameter list contains a NESTED `{0, 100}` (an
    annotation array value); the body-open search must skip the WHOLE
    `(...)` via balanced-paren tracking (blind to braces) rather than
    naively hunting for the next `{`, which would stop at the fake one
    inside the annotation array instead of the real body. Proven through
    the real extraction path: if the header search found the WRONG `{`,
    the walk would desync and go unbalanced (None), so Config emitting
    correctly at all is the proof."""
    text = (
        "public record Config(@Bounds({0, 100}) int level) {\n"
        "}\n"
    )
    syms = sym.extract_java_symbols(text)
    assert len(syms) == 1
    assert syms[0]["name"] == "Config"
    assert syms[0]["kind"] == "record"


def test_permits_tail_and_generic_header_both_tolerated_together():
    """`sealed interface Shape<T> permits Circle, Square { ... }` --
    BOTH a generic type-parameter list on the header AND a `permits`
    clause (tolerated by the same paren-aware forward scan that skips
    extends/implements) must resolve to the real body-open. A
    modifier-less member (`area`) sitting directly inside it proves the
    span's own depth/bounds are correct (not merely that SOME `{` was
    found) -- interface context-aware visibility (a member of an
    interface body is implicitly public) reports it "public"."""
    text = (
        "public sealed interface Shape<T> permits Circle, Square {\n"
        "    T area();\n"
        "}\n"
    )
    syms = sym.extract_java_symbols(text)
    by_name = {s["name"]: s for s in syms}
    assert by_name["Shape"]["kind"] == "interface"
    assert by_name["area"]["kind"] == "method"
    assert by_name["area"]["visibility"] == "public"


def test_generic_class_header_body_open_skips_the_type_parameter_list():
    text = "public class Box<T> {\n    T get() { return null; }\n}\n"
    syms = sym.extract_java_symbols(text)
    by_name = {s["name"]: s for s in syms}
    assert by_name["Box"]["kind"] == "class"
    assert by_name["get"]["kind"] == "method"
    assert by_name["get"]["visibility"] == "package"


def test_annotation_array_in_an_implements_clause_never_steals_the_body_span():
    """`implements @Anno({1, 2}) Bar {` -- a JSR-308 type-use annotation
    with an array element value legally puts braces INSIDE the
    implements clause, always inside a `(...)` group. The body-open scan
    tracks paren nesting and accepts a `{` only at paren depth 0, so the
    annotation array's own `{` is never taken as the body-open. This
    failure mode was SILENT: brace depth stays balanced either way, so
    the fallback counter records nothing -- the span simply names the
    wrong text (`1, 2`) as the class body and the constructor and
    package-private member vanish from the artifact while it reports a
    clean walk.

    REVERT: make the final scan brace-blind again (`while blanked[i] !=
    "{"`, no paren accounting) and this goes red three ways -- the
    constructor and `pkgPrivate` disappear from the symbols, and the
    span's own body text becomes the annotation array instead of the
    real body."""
    text = (
        "public class Foo\n"
        "        implements @Anno({1, 2}) Bar {\n"
        "    public Foo() {}\n"
        "    void pkgPrivate() {}\n"
        "    public int visible() { return 1; }\n"
        "}\n"
    )
    blanked = sym._blank_lang(text, "java")
    spans, breakpoints = _spans(text)
    assert len(spans) == 1
    body = blanked[spans[0]["body_start"]:spans[0]["body_end"]]
    assert "Foo()" in body
    assert "pkgPrivate" in body
    assert "visible" in body

    syms = sym.extract_java_symbols(text)
    kinds = sorted((s["kind"], s["name"]) for s in syms)
    assert ("constructor", "Foo") in kinds
    assert ("method", "pkgPrivate") in kinds
    assert ("method", "visible") in kinds


# ===========================================================================
# STATED FAILURE MODE -- unbalanced depth, never a crash/guess.
# ===========================================================================

def test_extra_unmatched_close_brace_falls_back_to_flat_extraction():
    """A stray extra `}` after the file's own real content -- depth
    would drop below where the walk started. The walker returns None
    (JAVA_SPAN_WALK_FALLBACKS["unmatched_close_brace"] increments), and
    _java_declarations falls back to flat, depth-unaware extraction: the
    modifier-less `packagePrivateMethod` (admitted ONLY via a working
    span map, which places it directly inside a class body) is unread
    again -- while "Widget"
    itself still emits (that loop is unconditional, span map or not). Revert
    the fail-closed `depth < start_depth` check (let it go negative
    silently instead) and this goes red: the walker would either crash
    (a pop from an empty stack) or -- worse -- fabricate a span map from
    corrupted state instead of refusing to guess."""
    text = (
        "public class Widget {\n"
        "    void packagePrivateMethod() {}\n"
        "}\n"
        "}\n"
    )
    before = sym.JAVA_SPAN_WALK_FALLBACKS.get("unmatched_close_brace", 0)
    blanked = sym._blank_lang(text, "java")
    assert sym._java_type_body_spans(blanked) is None
    after = sym.JAVA_SPAN_WALK_FALLBACKS.get("unmatched_close_brace", 0)
    assert after == before + 1

    syms = sym.extract_java_symbols(text)
    names = {s["name"] for s in syms}
    assert "packagePrivateMethod" not in names
    assert "Widget" in names


def test_unclosed_open_brace_at_eof_falls_back_to_flat_extraction():
    """The class's own closing `}` is simply missing -- depth never
    returns to where the walk started. Same fallback contract as the
    extra-close case above, the OTHER half of "negative or nonzero at
    EOF"."""
    text = (
        "public class Widget {\n"
        "    void packagePrivateMethod() {}\n"
    )
    before = sym.JAVA_SPAN_WALK_FALLBACKS.get("unclosed_open_brace", 0)
    blanked = sym._blank_lang(text, "java")
    assert sym._java_type_body_spans(blanked) is None
    after = sym.JAVA_SPAN_WALK_FALLBACKS.get("unclosed_open_brace", 0)
    assert after == before + 1

    syms = sym.extract_java_symbols(text)
    names = {s["name"] for s in syms}
    assert "packagePrivateMethod" not in names
    assert "Widget" in names


# ===========================================================================
# The JSP synthetic span, including a real nested header inside
# a scriptlet body (its own span, one level deeper than the synthetic
# wrapper).
# ===========================================================================

def test_jsp_synthetic_span_admits_a_modifier_less_member_directly_in_it():
    text = (
        "<%!\n"
        "    void packagePrivateMethod() {}\n"
        "%>\n"
    )
    syms = sym.extract_jsp_symbols(text)
    names = {s["name"] for s in syms}
    assert "packagePrivateMethod" in names


def test_jsp_nested_class_header_gets_its_own_span_one_level_deeper():
    """A real nested class declared inside a `<%! %>` body is found by
    the SAME header-detection the synthetic wrapper's own span search
    uses -- its modifier-less member (`assist`) is admitted too, at ITS
    OWN immediate depth (2: one level deeper than the synthetic
    wrapper's depth-1 body), never confused with the wrapper's own
    depth-1 members."""
    text = (
        "<%!\n"
        "    class Helper {\n"
        "        void assist() {}\n"
        "    }\n"
        "%>\n"
    )
    syms = sym.extract_jsp_symbols(text)
    by_name = {s["name"]: s for s in syms}
    assert by_name["Helper"]["kind"] == "class"
    assert by_name["assist"]["kind"] == "method"
