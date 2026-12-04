"""ambitgraph/symbols.py's C grammar (Tier 6) — extract_c_symbols, its
counted-not-read facts, its refusals, and the coverage tokens and blind
sentences that make each of them visible.

THE HARNESS mirrors tests/test_symbols_java_class_visibility.py: inline
fixture text, one direct extractor call per pin, and one docstring line per
pin naming the revert that turns it red. The pipeline-level pins (coverage
tokens) mirror tests/test_c_traps.py's build_inventory ->
build_symbols_artifact route, because a coverage token only exists on the
artifact that emits it.

THE COUNTERS ARE MODULE-LEVEL and are cleared by build_symbols_artifact,
never by a direct extractor call — so every test here snapshots and
restores them (the same restore-around-a-read discipline edges.py already
applies to JAVA_SPAN_WALK_FALLBACKS), and a test that reads a count reads
the delta its own fixture made.
"""
import pytest

from ambitgraph import symbols as sym
from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory


@pytest.fixture(autouse=True)
def isolated_counters():
    """A direct extract_c_symbols call grows C_HELD_COUNTS and
    C_DEFINITION_REFUSALS with no artifact entry to clear them, so without
    this every count below would read the whole file's accumulated total
    instead of its own fixture's."""
    held = dict(sym.C_HELD_COUNTS)
    refused = dict(sym.C_DEFINITION_REFUSALS)
    sym.C_HELD_COUNTS.clear()
    sym.C_DEFINITION_REFUSALS.clear()
    yield
    sym.C_HELD_COUNTS.clear()
    sym.C_HELD_COUNTS.update(held)
    sym.C_DEFINITION_REFUSALS.clear()
    sym.C_DEFINITION_REFUSALS.update(refused)


def _by_name(syms):
    return {s["name"]: s for s in syms}


def _artifact(tmp_path, files: dict, reverse_manifest: bool = False):
    """One real symbols artifact over a tiny repo written from `files`.

    `reverse_manifest` hands the SAME files to the artifact in the opposite
    arrival order -- the stand-in for a different platform's directory
    enumeration, which is the only thing a cross-platform determinism claim
    can actually be tested against from one machine."""
    root = tmp_path / "repo"
    root.mkdir(parents=True, exist_ok=True)
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    manifest = inv["manifest"]
    if reverse_manifest:
        manifest = list(reversed(manifest))
    return sym.build_symbols_artifact(root, manifest, cfg)


# ===========================================================================
# Shape A — the single-line definition header
# ===========================================================================

_SHAPE_A = (
    "int add(int a, int b) {\n"
    "    return a + b;\n"
    "}\n"
    "\n"
    "static int hidden(void)\n"
    "{\n"
    "    return 0;\n"
    "}\n"
)


def test_shape_a_reads_the_single_line_header_with_the_brace_on_either_line():
    """Both Shape-A spellings: the body brace on the header line itself,
    and on the next non-blank line. revert the fix — what goes red? Disable
    the Shape-A branch (`if len(tokens) >= 2 or _C_DECLARATOR_OPEN_RX...`
    -> `if False`) and the reverted code returns [] for this fixture (both
    headers fall to the split-shape branch, whose name would be `int`, a
    guarded word), where this expects `add` and `hidden`."""
    syms = _by_name(sym.extract_c_symbols(_SHAPE_A))
    assert syms["add"]["kind"] == "function"
    assert syms["add"]["line"] == 1
    assert syms["hidden"]["kind"] == "function"
    assert syms["hidden"]["line"] == 5


def test_a_static_definition_is_file_private_and_a_plain_one_is_external():
    """`static` IS C's file-private linkage, so it is the visibility
    verdict itself. revert the fix — what goes red? Hardcode the verdict
    (`"file" if is_static else "external"` -> `"external"`) and the
    reverted code returns "external" for `hidden`, where this expects
    "file"."""
    syms = _by_name(sym.extract_c_symbols(_SHAPE_A))
    assert syms["hidden"]["visibility"] == "file"
    assert syms["add"]["visibility"] == "external"


def test_a_c_symbol_row_carries_the_same_keys_every_other_tier_emits():
    """The row shape is an interface: ambitgraph/codelib.py reads
    s["signature"] unguarded for every symbol of every language. revert the
    fix — what goes red? Drop "signature" from _c_symbol's dict and the
    reverted code returns a row whose key set is missing it, where this
    expects the full six."""
    syms = sym.extract_c_symbols(_SHAPE_A)
    assert syms
    for s in syms:
        assert set(s) == {"name", "kind", "signature", "line", "doc",
                          "visibility"}
    assert _by_name(syms)["add"]["signature"] == "int add(int a, int b)"


# ===========================================================================
# The bounded brace lookahead — K&R
# ===========================================================================

_KNR = (
    "int\n"
    "add_knr(a, b)\n"
    "    int a;\n"
    "    int b;\n"
    "{\n"
    "    return a + b;\n"
    "}\n"
)


def test_a_knr_definition_is_refused_by_the_bounded_lookahead():
    """The body brace is looked for on the header line or the NEXT
    non-blank line only; a K&R header has `int a;` there instead. revert
    the fix — what goes red? Replace _c_terminator's single-next-line
    lookahead with a multi-line hunt for `{` and the reverted code returns
    a function symbol named `add_knr`, where this expects none."""
    syms = sym.extract_c_symbols(_KNR)
    assert not any(s["name"] == "add_knr" for s in syms)


# ===========================================================================
# Shape B — the split (GNU) definition header
# ===========================================================================

_SPLIT_PLAIN = (
    "int\n"
    "split_add(int a, int b)\n"
    "{\n"
    "    return a + b;\n"
    "}\n"
)
_SPLIT_INDENTED = (
    " int\n"
    "split_sub(int a, int b)\n"
    "{\n"
    "    return a - b;\n"
    "}\n"
)
_SPLIT_STATIC = (
    "static int\n"
    "split_hidden(int a, int b)\n"
    "{\n"
    "    return a * b;\n"
    "}\n"
)


def test_shape_b_reads_a_split_header_and_reports_it_at_the_name_line():
    """A bare `name(args)` line at column 0 under a pure type/qualifier
    line at depth 0. revert the fix — what goes red? Disable the split
    branch (`if prior_ok and term == "{"` -> `if False and ...`) and the
    reverted code returns [] for this fixture, where this expects
    `split_add` at its own name line."""
    syms = _by_name(sym.extract_c_symbols(_SPLIT_PLAIN))
    assert syms["split_add"]["kind"] == "function"
    assert syms["split_add"]["line"] == 2
    assert syms["split_add"]["signature"] == "int split_add(int a, int b)"


def test_shape_b_accepts_an_indented_prior_type_line_at_depth_zero():
    """The prior type run may be indented (imported third-party C writes
    ` static Bigint *`); the NAME line stays strictly at column 0. revert
    the fix — what goes red? Reject an indented prior line in
    _c_is_pure_type_run (add `or line[0].isspace()`) and the reverted code
    returns [] here, where this expects `split_sub`."""
    syms = _by_name(sym.extract_c_symbols(_SPLIT_INDENTED))
    assert syms["split_sub"]["kind"] == "function"


def test_shape_b_unions_the_qualifiers_across_both_lines():
    """`static` sits on the TYPE line, never on the name line — the
    qualifiers union across the two-line window before the visibility
    verdict. revert the fix — what goes red? Read only the name line's own
    qualifiers (`is_static = "static" in tokens`) and the reverted code
    returns "external" for `split_hidden`, where this expects "file"."""
    syms = _by_name(sym.extract_c_symbols(_SPLIT_STATIC))
    assert syms["split_hidden"]["visibility"] == "file"


# ===========================================================================
# The keyword / builtin-type name guard, and the `##` + backslash belt
# ===========================================================================

_GUARDED_SPLIT = (
    "static\n"
    "int(void)\n"
    "{\n"
    "    return 0;\n"
    "}\n"
)
_GUARDED_TYPEDEF = "typedef unsigned int;\n"
_TOKEN_PASTE = (
    "int foo##bar(int x) {\n"
    "    return x;\n"
    "}\n"
)
_BACKSLASH_HEAD = (
    "int spliced(void) { \\\n"
    "    return 0; \\\n"
    "}\n"
)


def test_a_definition_whose_extracted_name_is_a_builtin_word_is_refused():
    """No C declaration is named `int`, so a shape yielding that name was
    misread — refused and counted, never minted as a wrong artifact.
    revert the fix — what goes red? Drop the split branch's name-guard
    check and the reverted code returns one symbol named `int` with the
    refusal counter still at 0, where this expects no symbol and one
    counted name_guard refusal."""
    syms = sym.extract_c_symbols(_GUARDED_SPLIT)
    assert syms == []
    assert sym.C_DEFINITION_REFUSALS["name_guard"] == 1


def test_a_typedef_whose_name_would_be_a_builtin_word_is_refused():
    """The same guard on the typedef half — the one that, unguarded, names
    the public callback typedefs `void` and `char`. revert the fix — what goes
    red? Drop `name in _C_NAME_GUARD` from _c_typedef and the reverted code
    returns a typedef symbol named `int`, where this expects none and one
    counted typedef_name_guard refusal."""
    syms = sym.extract_c_symbols(_GUARDED_TYPEDEF)
    assert syms == []
    assert sym.C_DEFINITION_REFUSALS["typedef_name_guard"] == 1


def test_a_definition_shaped_line_carrying_a_token_paste_is_refused():
    """A `##` name is built at expansion time and is not a name this
    grammar can read. revert the fix — what goes red? Remove the `##`
    clause from _c_refused and the reverted code returns a function symbol
    named `bar`, where this expects none and one counted token_paste
    refusal."""
    syms = sym.extract_c_symbols(_TOKEN_PASTE)
    assert syms == []
    assert sym.C_DEFINITION_REFUSALS["token_paste"] == 1


def test_a_definition_shaped_line_ending_in_a_backslash_is_refused():
    """The belt's other half: a definition-shaped line that itself ends in
    a backslash is macro text whatever the depth accounting says. revert
    the fix — what goes red? Remove the trailing-backslash clause from
    _c_refused and the reverted code returns a function symbol named
    `spliced`, where this expects none and one counted continuation_head
    refusal."""
    syms = sym.extract_c_symbols(_BACKSLASH_HEAD)
    assert syms == []
    assert sym.C_DEFINITION_REFUSALS["continuation_head"] == 1


# ===========================================================================
# Continuation tails and directive lines are never read as code
# ===========================================================================

_MACRO_BODY = (
    "#define MAKE_ADDER(name) \\\n"
    "static int name(int a, int b) { \\\n"
    "    return a + b; \\\n"
    "}\n"
)
_DEFINITION_SHAPED_DIRECTIVE = (
    "#define DEFINE_ONE static int one(void) { return 1; }\n"
)


def test_a_macro_bodys_definition_shaped_tail_is_not_read_at_all():
    """A physical line whose predecessor ends in a backslash is a macro
    TAIL — not code, and not even a candidate to refuse. revert the fix —
    what goes red? Stop marking tails (`self.is_tail[i] = False`) and the
    reverted code returns [] still but records one continuation_head
    refusal, where this expects the tail never to be examined at all."""
    syms = sym.extract_c_symbols(_MACRO_BODY)
    assert syms == []
    assert dict(sym.C_DEFINITION_REFUSALS) == {}


def test_a_preprocessor_directive_is_never_read_as_a_definition():
    """A `#define` whose replacement text is a whole definition declares
    nothing this grammar reads — the names a macro introduces belong to the
    preprocessor. revert the fix — what goes red? Make is_directive all
    False and the reverted code returns a function symbol named `one`,
    where this expects []."""
    assert sym.extract_c_symbols(_DEFINITION_SHAPED_DIRECTIVE) == []


# ===========================================================================
# The declarator rule, shared by the function and typedef grammars
# ===========================================================================

_FNPTR_RETURNING = (
    "void (*make_handler(int x))(char c) {\n"
    "    return 0;\n"
    "}\n"
)
_FNPTR_TYPEDEF = "typedef void (*callback)(void *);\n"


def test_the_declarator_rule_names_a_function_pointer_returning_function():
    """`void (*f(int))(char)` defines `f` — the identifier inside the
    innermost parenthesized declarator, never a token from the return
    type's own parenthesized pieces. revert the fix — what goes red? Drop
    the `( *` branch from _c_definition_name and the reverted code returns
    the name `void`, which the guard then refuses, so the symbol vanishes
    where this expects `make_handler`."""
    syms = _by_name(sym.extract_c_symbols(_FNPTR_RETURNING))
    assert syms["make_handler"]["kind"] == "function"


def test_the_declarator_rule_names_a_function_pointer_typedef():
    """The SAME rule on the typedef half: `typedef void (*cb)(void *)`
    declares `cb`. revert the fix — what goes red? Name the typedef from
    its last identifier and the reverted code returns the name `void`,
    which the guard then refuses, so the symbol vanishes where this expects
    `callback`."""
    syms = _by_name(sym.extract_c_symbols(_FNPTR_TYPEDEF))
    assert syms["callback"]["kind"] == "typedef"


# ===========================================================================
# The typedef terminator is the DEPTH-0 semicolon
# ===========================================================================

_ONE_LINE_BODIED_TYPEDEF = "typedef union { double d; long L[2]; } U;\n"
_MULTI_LINE_BODIED_TYPEDEF = (
    "typedef struct {\n"
    "    int first;\n"
    "    int count;\n"
    "} thing;\n"
)


def test_a_bodied_typedef_is_named_at_its_depth_zero_semicolon():
    """The first semicolon inside a typedef belongs to a struct/union
    FIELD; only the depth-0 one ends the declaration. revert the fix — what
    goes red? Accept any semicolon (`elif ch == ";"`) and the reverted code
    returns a typedef named `d` — a field — for the one-line fixture, where
    this expects `U`."""
    syms = _by_name(sym.extract_c_symbols(_ONE_LINE_BODIED_TYPEDEF))
    assert syms["U"]["kind"] == "typedef"
    assert "d" not in syms
    multi = _by_name(sym.extract_c_symbols(_MULTI_LINE_BODIED_TYPEDEF))
    assert multi["thing"]["kind"] == "typedef"
    assert "count" not in multi


# ===========================================================================
# extern "C" linkage braces are transparent to the depth
# ===========================================================================

_LINKAGE_BLOCK = (
    "#ifdef __cplusplus\n"
    "extern \"C\" {\n"
    "#endif\n"
    "\n"
    "typedef struct {\n"
    "    int code;\n"
    "} status;\n"
    "\n"
    "int reachable(void) {\n"
    "    return 0;\n"
    "}\n"
    "\n"
    "#ifdef __cplusplus\n"
    "}\n"
    "#endif\n"
)


def test_an_extern_c_linkage_brace_does_not_hide_the_file_it_wraps():
    """The linkage brace opens linkage, not scope. revert the fix — what
    goes red? Count it like any other brace (`opens = ln.count("{")`) and
    the reverted code returns [] for this fixture, every declaration in it
    sitting at depth 1, where this expects both `status` and
    `reachable`."""
    syms = _by_name(sym.extract_c_symbols(_LINKAGE_BLOCK))
    assert syms["status"]["kind"] == "typedef"
    assert syms["reachable"]["kind"] == "function"


# ===========================================================================
# Precedence: the function grammar is tried before the types grammar
# ===========================================================================

_STRUCT_PRECEDENCE = (
    "struct point {\n"
    "    int x;\n"
    "};\n"
    "\n"
    "struct point make_point(void) {\n"
    "    struct point p;\n"
    "    return p;\n"
    "}\n"
)


def test_a_struct_returning_definition_is_a_function_not_a_second_type():
    """The types grammar fires only when the token run after the keyword is
    the bare tag alone. revert the fix — what goes red? Let the types
    branch run on a line carrying a `(` (drop its `paren < 0` clause) and
    the reverted code returns only the `point` struct, `make_point`
    vanishing, where this expects both."""
    syms = sym.extract_c_symbols(_STRUCT_PRECEDENCE)
    points = [s for s in syms if s["name"] == "point"]
    assert len(points) == 1 and points[0]["kind"] == "struct"
    assert _by_name(syms)["make_point"]["kind"] == "function"


# ===========================================================================
# Bodied types: the three kinds, and the anonymous rule
# ===========================================================================

_BODIED_TYPES = (
    "struct s_tag {\n"
    "    int x;\n"
    "};\n"
    "\n"
    "union u_tag {\n"
    "    int x;\n"
    "};\n"
    "\n"
    "enum e_tag\n"
    "{\n"
    "    E_ONE\n"
    "};\n"
)
_ANONYMOUS_ENUM = "enum { A = 1 };\n"


def test_a_tagged_bodied_type_carries_its_own_kind():
    """struct/union/enum are three kinds, not one. revert the fix — what
    goes red? Emit a fixed kind (`"struct"` for all three) and the reverted
    code returns kind "struct" for `u_tag` and `e_tag`, where this expects
    "union" and "enum"."""
    syms = _by_name(sym.extract_c_symbols(_BODIED_TYPES))
    assert syms["s_tag"]["kind"] == "struct"
    assert syms["u_tag"]["kind"] == "union"
    assert syms["e_tag"]["kind"] == "enum"


def test_an_anonymous_bodied_type_is_counted_not_minted():
    """An untagged body with no enclosing typedef declares no name a reader
    could refer to. revert the fix — what goes red? Mint it under its own
    keyword (`tag = keyword`) and the reverted code returns one symbol
    named `enum` with the counter still at 0, where this expects no symbol
    and a count of 1."""
    assert sym.extract_c_symbols(_ANONYMOUS_ENUM) == []
    assert sym.C_HELD_COUNTS["c_anonymous_type_bodies"] == 1


# ===========================================================================
# Column 0 at depth 0 only — indented and nested definitions
# ===========================================================================

_INDENTED_DEFINITION = (
    "    int buffered(char *base, int size) {\n"
    "        return 0;\n"
    "    }\n"
)
_NESTED_DEFINITION = (
    "int outer(void) {\n"
    "int inner(void) { return 0; }\n"
    "    return inner();\n"
    "}\n"
)


def test_an_indented_definition_is_held_and_counted_never_read():
    """The column-0 story is kept rather than relaxed to brace depth 0, and
    the hole it leaves gets a number. revert the fix — what goes red? Send
    an indented line down the column-0 path instead (`if ln[0].isspace()`
    -> `if False`) and the reverted code returns a function symbol named
    `buffered` with the counter at 0, where this expects no symbol and a
    count of 1."""
    assert sym.extract_c_symbols(_INDENTED_DEFINITION) == []
    assert sym.C_HELD_COUNTS["c_indented_definitions_held"] == 1


_INDENTED_TWO_GROUP_HEAD = (
    "    RETURN_T(h) make_indented(void) {\n"
    "        return 0;\n"
    "    }\n"
)
_INDENTED_ONE_GROUP_HEAD = (
    "    WRAP(alpha) {\n"
    "        return;\n"
    "    }\n"
)


def test_an_indented_head_writing_two_groups_is_counted_like_any_other():
    """ONE GRAMMAR EVERYWHERE. The counter and the reader must admit the
    same heads: a return type spelled by a macro writes no token in front
    of the head's first parenthesis, so a token count alone declines it —
    and an indented definition this counter declines is not disclosed at
    all, which is the silent hole the counter exists to close, in
    miniature. The head is admitted by the same clause the column-0 shape
    test uses and named by the same rule.
    revert the fix — what goes red? Restore the token-only gate
    (`if paren < 0 or len(tokens) < 2: return` at the top of
    _c_indented_definition) and the reverted code returns
    c_indented_definitions_held ABSENT for this file, where this expects
    it at 1 — the definition is neither read nor counted, and nothing on
    the page says it was there."""
    assert sym.extract_c_symbols(_INDENTED_TWO_GROUP_HEAD) == []
    assert sym.C_HELD_COUNTS["c_indented_definitions_held"] == 1


def test_an_indented_head_writing_one_group_is_still_not_counted():
    """The scope control on the same clause, mirroring the column-0 one:
    ONE depth-0 group is a macro invocation wearing a body, not a
    definition this reader declined to read — so it stays outside the
    counter exactly as it did before.
    revert the fix — what goes red? Lower that clause's threshold to
    `>= 1` and the reverted code returns c_indented_definitions_held at 1
    for this file, where this expects the counter untouched — a macro
    invocation disclosed as a definition the reader passed over."""
    assert sym.extract_c_symbols(_INDENTED_ONE_GROUP_HEAD) == []
    assert not sym.C_HELD_COUNTS


# ===========================================================================
# The paren carry — a line that BEGINS inside an unclosed parenthesis
# continues the header above it and is never a candidate head
# ===========================================================================

_SPLIT_ARGUMENT_LIST = (
    "static void\n"
    "key_lookup(pthread_key_t key, tls_keys **kd,\n"
    "           helper_t *a, real_shape(int x))\n"
    "{\n"
    "    return;\n"
    "}\n"
)
_COLUMN_ZERO_CONTINUATION = (
    "static void\n"
    "wrap_fn(int a,\n"
    "int b, other_fn(int x))\n"
    "{\n"
    "    return;\n"
    "}\n"
)


def test_a_parameter_list_continuation_is_never_an_indented_head():
    """A header whose argument list runs over two lines leaves the second
    line beginning inside an unclosed `(` — and that line can be shaped
    exactly like a definition head: type tokens, an identifier, an
    argument list, a body brace on the line below. Read as a head it
    reports a fragment of the header ABOVE it as a definition this reader
    declined to read, which is a disclosure about a thing that does not
    exist.

    NO NAME GUARD CAN CATCH THIS CLASS, which is why the fixture spells
    the continuation with `real_shape` — an ordinary identifier the guard
    passes. A fixture whose computed name happened to land on a keyword
    would go green through the guard and pin nothing.
    revert the fix — what goes red? Delete the `scan.paren_before[i] > 0`
    skip from extract_c_symbols and the reverted code returns
    c_indented_definitions_held at 1 for this file, naming the fragment
    `real_shape`, where this expects the counter untouched and the real
    definition key_lookup read once as file-private."""
    syms = sym.extract_c_symbols(_SPLIT_ARGUMENT_LIST)
    assert [(s["name"], s["visibility"]) for s in syms] == [
        ("key_lookup", "file")]
    assert not sym.C_HELD_COUNTS


def test_a_column_zero_continuation_is_never_a_definition():
    """The same class where it costs a SYMBOL rather than a count: when
    the continuation is written at column 0, it reaches the column-0
    grammar, matches the single-line shape, and mints — a phantom
    function under a name taken from the middle of an argument list, and
    therefore a unique definer that draws call edges at every site
    sharing it. One position test in front of every branch closes the
    count case and this one together.
    revert the fix — what goes red? Delete the `scan.paren_before[i] > 0`
    skip and the reverted code returns TWO symbols, wrap_fn and a phantom
    other_fn, where this expects wrap_fn alone."""
    names = _by_name(sym.extract_c_symbols(_COLUMN_ZERO_CONTINUATION))
    assert set(names) == {"wrap_fn"}
    assert names["wrap_fn"]["visibility"] == "file"


def test_the_paren_carry_does_not_touch_a_header_that_closes_its_own_list():
    """The scope control: a multi-line header is gated on its FIRST line,
    which begins at paren depth 0, so the definition itself is read
    exactly as before — and the line after the header's close is back at
    depth 0 and candidate again.
    revert the fix — what goes red? Start the carry at 1 instead of 0
    (`parens = 1` in _CScan) and the reverted code returns an EMPTY
    symbol list for both files here — every line reads as a continuation
    — where this expects spread and trailing_def."""
    names = _by_name(sym.extract_c_symbols(
        "int spread(int a,\n"
        "           int b) {\n"
        "    return a;\n"
        "}\n"
        "\n"
        "int trailing_def(int x) {\n"
        "    return x;\n"
        "}\n"))
    assert set(names) == {"spread", "trailing_def"}


def test_a_column_zero_definition_nested_inside_a_body_is_not_read():
    """Column 0 is necessary but not sufficient — the depth gate is what
    keeps a nested (GNU) definition out. revert the fix — what goes red?
    Remove the `depth_before[i] != 0` skip and the reverted code returns
    both `outer` and `inner`, where this expects `outer` alone."""
    syms = _by_name(sym.extract_c_symbols(_NESTED_DEFINITION))
    assert "outer" in syms
    assert "inner" not in syms


# ===========================================================================
# The bare macro invocation
# ===========================================================================

_MACRO_INVOCATIONS = (
    "#ifndef WRAP_H\n"
    "#define WRAP_H\n"
    "\n"
    "WRAP(alpha)\n"
    "WRAP(beta)\n"
    "\n"
    "#endif\n"
)


def test_a_braceless_macro_invocation_header_is_held_and_counted():
    """A column-0 `IDENT(args)` line with no body brace and no qualifying
    prior type line is an invocation, not a definition — the
    function-defining-macro gap gets a mechanical number without any
    expansion. revert the fix — what goes red? Drop the increment and the
    reverted code returns a count of 0, where this expects one per
    invocation line."""
    assert sym.extract_c_symbols(_MACRO_INVOCATIONS) == []
    assert sym.C_HELD_COUNTS["c_macro_invocations_held"] == 2


# ===========================================================================
# Conditional-branch duplicates: every site is listed
# ===========================================================================

_CONDITIONAL_DUPLICATES = (
    "#ifdef PLATFORM_A\n"
    "int now(void) {\n"
    "    return 1;\n"
    "}\n"
    "#else\n"
    "int now(void) {\n"
    "    return 2;\n"
    "}\n"
    "#endif\n"
)


def test_both_arms_of_a_conditional_list_their_own_definition_site():
    """Both branches are live text here, so a function defined once per
    platform branch appears once per branch — the engine's standing
    per-site contract, never deduped. revert the fix — what goes red? Dedupe
    the result by name and the reverted code returns one `now` row, where
    this expects two at two different lines."""
    sites = [s for s in sym.extract_c_symbols(_CONDITIONAL_DUPLICATES)
             if s["name"] == "now"]
    assert len(sites) == 2
    assert {s["line"] for s in sites} == {2, 6}


# ===========================================================================
# Docs: the block comment above the definition, anchored at its FIRST line
# ===========================================================================

_DOCUMENTED = (
    "/* Adds two numbers. Nothing else. */\n"
    "int documented_add(int a, int b) {\n"
    "    return a + b;\n"
    "}\n"
    "\n"
    "/* Subtracts two numbers. */\n"
    "int\n"
    "documented_sub(int a, int b)\n"
    "{\n"
    "    return a - b;\n"
    "}\n"
)


def test_the_block_comment_above_a_definition_binds_at_its_first_line():
    """For the split shape the doc anchor is the TYPE line, not the name
    line the row is reported at. revert the fix — what goes red? Anchor the
    doc at the reported line (`anchor = line_idx`) and the reverted code
    returns "" for `documented_sub` (the line above its name line is the
    type line, not a comment), where this expects the comment's first
    sentence."""
    syms = _by_name(sym.extract_c_symbols(_DOCUMENTED))
    assert syms["documented_add"]["doc"] == "Adds two numbers."
    assert syms["documented_sub"]["doc"] == "Subtracts two numbers."


# ===========================================================================
# The bounded parameter-list scan
# ===========================================================================

_LONG_PARAMETER_LIST = (
    "int sprawling(\n"
    + "".join("    int p%d,\n" % n for n in range(14))
    + "    int last) {\n"
    "    return 0;\n"
    "}\n"
)


_UNTERMINATED_TYPEDEF = (
    "typedef struct {\n"
    "    int a;\n"
)


def test_a_parameter_list_that_never_closes_inside_the_bound_is_refused():
    """A definition whose parameter list runs past the scan bound is
    refused outright rather than named from text arbitrarily far below.
    revert the fix — what goes red? Raise _C_PAREN_SCAN_LINES to 40 and the
    reverted code returns a function symbol named `sprawling`, where this
    expects none."""
    assert sym.extract_c_symbols(_LONG_PARAMETER_LIST) == []


def test_a_head_that_never_closes_is_counted_under_bound_exceeded():
    """A bound the grammar walks away from silently is a hole with no
    number: neither shape nor an invocation can be decided from a head
    whose parameter list never closed, so the walk-away itself is the
    fact to report. revert the fix — what goes red? Drop the
    bound_exceeded increment from _c_function and the reverted code
    returns the same empty symbol list with an EMPTY refusal counter,
    where this expects a count of 1 — the symbol list alone cannot tell
    a refused head from a file that simply had none."""
    assert sym.extract_c_symbols(_LONG_PARAMETER_LIST) == []
    assert sym.C_DEFINITION_REFUSALS["bound_exceeded"] == 1


def test_a_typedef_that_never_reaches_its_depth_zero_semicolon_is_counted():
    """The typedef bound's own half: an unterminated typedef reaches no
    depth-0 `;` before the bound runs out, so it is refused rather than
    named from whatever identifier sits furthest down. revert the fix —
    what goes red? Drop the bound_exceeded increment from _c_typedef and
    the reverted code returns the same empty symbol list with an EMPTY
    refusal counter, where this expects a count of 1."""
    assert sym.extract_c_symbols(_UNTERMINATED_TYPEDEF) == []
    assert sym.C_DEFINITION_REFUSALS["bound_exceeded"] == 1


def test_both_bounds_report_under_one_cause_on_a_real_artifact(tmp_path):
    """Both bounds are the same fact — a shape whose own head never
    resolved — so they share one cause on the coverage split rather than
    inventing a second vocabulary. revert the fix — what goes red? Drop
    either increment and the reverted code returns {"bound_exceeded": 1}
    where this expects 2."""
    art = _artifact(tmp_path, {"heads.c": _LONG_PARAMETER_LIST,
                               "types.h": _UNTERMINATED_TYPEDEF})
    assert art["coverage"]["c_definitions_refused"] == {"bound_exceeded": 2}


# ===========================================================================
# The wiring: .c and .h reach this grammar through the dispatch table
# ===========================================================================

def test_symbols_for_text_dispatches_both_c_extensions_to_this_grammar():
    """Before the wiring, lang_for_ext(".c") answered "c" while
    _EXTRACTORS had no such key, so ANY pipeline scan of a .c/.h file
    raised KeyError. revert the fix — what goes red? Remove the "c" entry
    from _EXTRACTORS and the reverted code raises KeyError: 'c' for both
    calls, where this expects the symbol list."""
    assert sym._EXTRACTORS["c"] is sym.extract_c_symbols
    assert _by_name(sym.symbols_for_text(".c", _SHAPE_A))["add"]["kind"] == \
        "function"
    assert _by_name(sym.symbols_for_text(".h", _FNPTR_TYPEDEF))["callback"][
        "kind"] == "typedef"


# ===========================================================================
# The blind sentences and their language tag
# ===========================================================================

def _c_sentences():
    """Every static sentence a C page is told -- MEMBERSHIP, not equality.

    Five of C's seven blindnesses are also C++'s (one fixture each) and
    carry the `{c, cpp}` tag. All seven still exist and
    still reach a C page. Equality would find 2 and narrow this helper from
    "C's disclosure block" to "the C-ONLY remainder" without changing its
    name -- and the test below is a TOPIC census over all seven.
    """
    return [s for s in sym.BLIND_SENTENCES
            if "c" in getattr(s, "langs", frozenset())]


def test_the_c_blind_sentences_are_declared_and_tagged_for_c_alone():
    """Each C disclosure names ONE shape, and its tag is what keeps it off
    a page that scanned no C. revert the fix — what goes red? Drop the
    `langs` argument from the anonymous-type-bodies sentence and the
    reverted code returns 6 tagged sentences with that one missing from the
    set, where this expects all seven topics present."""
    sentences = _c_sentences()
    assert len(sentences) == 7
    joined = " ".join(sentences)
    for topic in ("#define", "c_macro_invocations_held",
                  "c_indented_definitions_held", "c_anonymous_type_bodies",
                  "K&R", "only declarations", "never evaluated"):
        assert topic in joined, topic
    for s in sentences:
        assert isinstance(s, str)
        # TAGGED and naming C -- an untagged sentence renders on every
        # page, which is the failure the docstring above describes. Five
        # of the seven also name "cpp" (measured true of C++), which
        # keeps them off a page that scanned neither.
        assert getattr(s, "langs"), s[:60]
        assert "c" in getattr(s, "langs"), s[:60]
        assert getattr(s, "langs") in (frozenset({"c"}),
                                       frozenset({"c", "cpp"})), s[:60]


# ===========================================================================
# The coverage tokens, on a real artifact
# ===========================================================================

def test_the_held_counts_reach_the_artifacts_coverage_under_their_tokens(
        tmp_path):
    """A counted-not-read fact is only honest if a consumer can read the
    number. revert the fix — what goes red? Drop the C emission block from
    build_symbols_artifact and the reverted code returns a coverage dict
    with none of the three keys, where this expects all three with their
    counts."""
    art = _artifact(tmp_path, {
        "held.c": _ANONYMOUS_ENUM + _INDENTED_DEFINITION,
        "wrap.h": _MACRO_INVOCATIONS,
    })
    assert art["coverage"]["c_anonymous_type_bodies"] == 1
    assert art["coverage"]["c_indented_definitions_held"] == 1
    assert art["coverage"]["c_macro_invocations_held"] == 2


def test_the_refusals_reach_the_coverage_split_by_cause(tmp_path):
    """A refusal is the thing that turned a wrong artifact into a counted
    fact, so it has to be countable. revert the fix — what goes red? Drop
    the c_definitions_refused emission and the reverted code returns a
    coverage dict with no such key, where this expects the cause split."""
    art = _artifact(tmp_path, {"paste.c": _TOKEN_PASTE})
    assert art["coverage"]["c_definitions_refused"] == {"token_paste": 1}


def test_the_counts_are_per_scan_not_a_running_process_total(tmp_path):
    """The counters are module-level, so a second scan in the same process
    must report its own numbers, never the first scan's plus its own.
    revert the fix — what goes red? Remove `C_HELD_COUNTS.clear()` from
    build_symbols_artifact's entry and the reverted code returns 4 for
    c_macro_invocations_held on the second scan, where this expects 2 both
    times."""
    files = {"wrap.h": _MACRO_INVOCATIONS}
    first = _artifact(tmp_path / "a", files)
    second = _artifact(tmp_path / "b", files)
    assert first["coverage"]["c_macro_invocations_held"] == 2
    assert second["coverage"]["c_macro_invocations_held"] == 2


# ===========================================================================
# The java span-fallback sample list — determinism across platforms
# ===========================================================================

_STRAY_JAVA = (
    "public class Stray {\n"
    "    void m() {}\n"
    "    }\n"                      # one extra, unmatched close brace
    "}\n"
)


def _stray_repo(n=7):
    return {"Stray%d.java" % i: _STRAY_JAVA for i in range(n)}


def test_the_fallback_sample_list_is_the_sorted_head_whatever_the_scan_order(
        tmp_path):
    """Seven tripping files against a cap of five. The capped list must be
    the five smallest uids, not the first five the directory walk happened
    to hand over — otherwise the same repo emits a different five on a
    different platform and the artifact stops being reproducible. Handing
    the SAME files over in the opposite order is the only way one machine
    can test that claim, and it must not move a single name.
    revert the fix — what goes red? Restore the append-then-cap
    (`if len(...) < CAP: ...append(rel)`) and the reverted code returns
    ["Stray2.java" … "Stray6.java"] for the reversed order — the arrival
    head — where this expects Stray0..Stray4 both times."""
    expected = ["Stray0.java", "Stray1.java", "Stray2.java", "Stray3.java",
                "Stray4.java"]
    forward = _artifact(tmp_path / "f", _stray_repo())
    reverse = _artifact(tmp_path / "r", _stray_repo(), reverse_manifest=True)
    assert forward["coverage"]["java_span_fallback_samples"] == expected
    assert reverse["coverage"]["java_span_fallback_samples"] == expected


def test_the_sample_cap_and_the_file_tally_keep_their_own_semantics(tmp_path):
    """Taking the sorted head may change WHICH names survive, never how many
    or what the tally means: the list stays capped at five, the tally
    stays the true attributed-file count, and the omitted key still states
    exactly what the cap cut.
    revert the fix — what goes red? Drop the `del ...[CAP:]` truncation
    and the reverted code returns all seven names in the samples list,
    where this expects five with the remainder stated separately."""
    art = _artifact(tmp_path, _stray_repo(), reverse_manifest=True)
    cov = art["coverage"]
    assert len(cov["java_span_fallback_samples"]) == (
        sym.JAVA_SPAN_WALK_FALLBACK_SAMPLE_CAP)
    assert cov["java_span_fallback_files"] == 7
    assert cov["java_span_fallback_samples_omitted"] == 2
    assert cov["java_span_fallbacks"] == {"unmatched_close_brace": 7}


def test_a_scan_holding_no_c_carries_none_of_the_c_tokens(tmp_path):
    """Absent is not zero: a repo with no C file must be byte-untouched by
    this emission, the same posture the java fallback key takes. revert the
    fix — what goes red? Emit the tokens unconditionally and the reverted
    code returns a coverage dict carrying all three keys at 0, where this
    expects none of them present."""
    art = _artifact(tmp_path, {"widget.py": "def describe(name):\n    return name\n"})
    for token in sym.C_HELD_TOKENS:
        assert token not in art["coverage"]
    assert "c_definitions_refused" not in art["coverage"]


# ===========================================================================
# The conditional stack — both arms are live text, so a brace written in
# each of them is ONE brace
# ===========================================================================

_ARMS_SHARE_A_BRACE = (
    "#ifdef PLAT_A\n"
    "static void plat_open(void) {\n"
    "#else\n"
    "static void plat_open(void) {\n"
    "#endif\n"
    "    return;\n"
    "}\n"
    "\n"
    "int after_the_conditional(int x) {\n"
    "    return x;\n"
    "}\n"
)


def test_a_brace_opened_in_each_arm_leaves_the_depth_where_one_arm_left_it():
    """The headline shape: an `#ifdef` and its `#else` each open the same
    function body, and one `}` below the `#endif` closes it. Both arms
    are read as written, so counting braces line by line counts that one
    brace twice and the depth NEVER comes back to zero — every column-0
    definition below the conditional goes dark for the rest of the file,
    with no counter to say so.
    revert the fix — what goes red? Drop the c_conditional_depth call
    from _CScan's walk (skip a directive line without touching the depth)
    and the reverted code returns ONE row — plat_open at line 2 — where
    this expects three: the second arm's copy of plat_open is already at
    depth 1 by then, and after_the_conditional, which the single closing
    brace should have brought back to depth 0, sits at depth 1 too."""
    syms = sym.extract_c_symbols(_ARMS_SHARE_A_BRACE)
    names = _by_name(syms)
    assert names.get("after_the_conditional", {}).get("kind") == "function"
    # the per-site contract is untouched: both arms still list their own
    assert len([s for s in syms if s["name"] == "plat_open"]) == 2


_ARM_STARTS_WHERE_THE_CONDITIONAL_DID = (
    "#ifdef PLAT_A\n"
    "void arm_open(void) {\n"
    "#else\n"
    "int else_arm_fn(int x) {\n"
    "#endif\n"
    "    return 0;\n"
    "}\n"
)


def test_a_later_arm_starts_at_the_depth_the_conditional_began_at():
    """The restore half, on its own. The first arm opens a body and never
    closes it inside the arm; the `#else` line starts a SECOND reading of
    the same region, which begins where the conditional began — so the
    definition written in that arm is at column 0 and depth 0, exactly as
    the definition in the first arm is.
    revert the fix — what goes red? Make c_conditional_depth push and pop
    but treat `#elif`/`#else` as an ordinary directive (no restore) and
    the reverted code returns only arm_open — else_arm_fn reads at depth
    1, inside the first arm's unclosed body — where this expects both."""
    names = _by_name(sym.extract_c_symbols(_ARM_STARTS_WHERE_THE_CONDITIONAL_DID))
    assert names.get("arm_open", {}).get("kind") == "function"
    assert names.get("else_arm_fn", {}).get("kind") == "function"


# ===========================================================================
# The head name — a specifier or a macro-typed return writes an argument
# list of its own, and it is not the function
# ===========================================================================

_SPECIFIER_HEADS = (
    "static __attribute__((noinline)) void attr_fn(void) {\n"
    "    return;\n"
    "}\n"
    "\n"
    "static __declspec(dllexport) void decl_fn(void) {\n"
    "    return;\n"
    "}\n"
    "\n"
    "static RETURN_T(handle) macro_typed(int x) {\n"
    "    return x;\n"
    "}\n"
    "\n"
    "void (*fnptr_ret(int x))(char c) {\n"
    "    return 0;\n"
    "}\n"
)


def test_the_name_is_the_last_argument_list_group_on_the_head_not_the_first():
    """All four heads at once. Three of them write a parenthesised group
    BEFORE the declarator — a GNU attribute, an MSVC storage specifier,
    and a macro that spells the return type — and reading the identifier
    in front of the FIRST parenthesis names that group instead of the
    function. The fourth is the declarator shape, which the declarator
    rule owns and which this rule must leave exactly where it was.
    revert the fix — what goes red? Restore `_c_definition_name`'s
    `head_tokens[-1]` (the last identifier before the first parenthesis)
    and the reverted code returns {"RETURN_T"} alone — one phantom minted
    and the other three lost as refusals — where this expects all four
    names. STATED AS A COMBINED REVERT because the widened guard SHIELDS
    two thirds of this one: revert that too (empty _C_SPECIFIER_WORDS)
    and the reverted code returns __attribute__, __declspec and RETURN_T,
    three phantoms, each a unique definer under a name real call sites
    write. fnptr_ret is lost under either revert (the reverted rule reads
    "void" off its head and the type-word guard refuses it), which is why
    it is asserted here too: the declarator rule must not have been
    traded for the head rule."""
    names = _by_name(sym.extract_c_symbols(_SPECIFIER_HEADS))
    assert set(names) == {"attr_fn", "decl_fn", "macro_typed", "fnptr_ret"}
    assert names["attr_fn"]["visibility"] == "file"
    assert names["decl_fn"]["visibility"] == "file"
    assert all(s["kind"] == "function" for s in names.values())


@pytest.mark.parametrize("word", ["__attribute__", "__declspec"])
def test_a_head_whose_ONLY_group_is_the_specifier_is_refused_and_counted(word):
    """The other half of the widened guard, on the head that still
    reaches the split branch: ONE depth-0 group, and it is the specifier
    itself, so there is no declarator anywhere on the line to name a
    definition after. The split branch reads the head's first identifier
    as the name and would mint a definition called after the specifier
    beside any qualifying type line — a phantom under a name the
    toolchain really does write. The guard makes it a counted refusal
    instead: the definition is not read, and the number says so.
    (SYNTHETIC head — a specifier standing alone in front of a body is
    not a shape a compiler accepts; what is pinned is that the GUARD, not
    the arithmetic of the shape test, governs this branch.)
    revert the fix — what goes red? Drop this row's word from
    _C_SPECIFIER_WORDS and the reverted code returns the refusal counter
    at 0 (and mints the specifier outright when a pure type line precedes
    the head), where this expects one name_guard refusal and no
    symbol."""
    assert sym.extract_c_symbols(
        "%s((constructor)) {\n    return;\n}\n" % word) == []
    assert sym.C_DEFINITION_REFUSALS["name_guard"] == 1


# ===========================================================================
# The SHAPE test counts depth-0 groups, not tokens before the first paren
# ===========================================================================

_TWO_GROUP_HEADS = (
    "RETURN_T(handle) make_thing(void) {\n"
    "    return 0;\n"
    "}\n"
    "\n"
    "__declspec(dllexport) void exported_fn(int x) {\n"
    "    return;\n"
    "}\n"
)


def test_a_head_writing_two_groups_is_the_single_line_shape():
    """A macro that spells the return type, and a storage specifier
    standing alone in front of one: both write their own argument list
    ahead of the declarator, so NOTHING precedes the head's first
    parenthesis but the group itself. Counting tokens there sends the
    head to the split branch, where it matches neither the split shape
    (no pure type line above it) nor an invocation (it has a body brace)
    — so it was dropped with no symbol AND no counter, the failure shape
    with nothing on the page to notice. Counting depth-0 GROUPS instead
    gives it the shape it has, and the name rule already knows which
    group is the declarator.
    revert the fix — what goes red? Drop the
    `term == "{" and len(_c_head_groups(head)) >= 2` clause from
    _c_function's shape test and the reverted code returns an EMPTY
    symbol list carrying one name_guard refusal — make_thing vanishes
    with no number at all, and exported_fn becomes that single refusal,
    because the split branch reads the head's first identifier and lands
    on __declspec — where this expects both read as functions and neither
    counter touched."""
    names = _by_name(sym.extract_c_symbols(_TWO_GROUP_HEADS))
    assert set(names) == {"make_thing", "exported_fn"}
    assert all(s["kind"] == "function" for s in names.values())
    # and the shape test did not turn them into refusals or held counts
    assert not sym.C_DEFINITION_REFUSALS
    assert not sym.C_HELD_COUNTS


def test_a_two_group_head_with_no_body_brace_is_still_an_invocation():
    """The TERMINATOR half of the same clause. A macro invocation can
    write two depth-0 groups on one line and it is still an invocation,
    not a definition — the body brace is what separates the two — so the
    shape test asks for that brace before it widens anything. Without it
    the line reaches the single-line branch, is refused there for having
    no brace, and its held count disappears with it: the widening would
    have taken a shape out of a disclosure that states a number.
    revert the fix — what goes red? Drop `term == "{"` from the clause
    and the reverted code returns c_macro_invocations_held ABSENT for
    this line, where this expects it at 1."""
    assert sym.extract_c_symbols("WRAP_PAIR(alpha) EXTRA_ARG(beta)\n") == []
    assert sym.C_HELD_COUNTS["c_macro_invocations_held"] == 1


def test_an_attributed_prototype_is_read_as_no_definition_at_all():
    """The companion case, stated because it is the one this corpus
    actually holds: a prototype carrying a LEADING attribute writes two
    depth-0 groups too, and it is a declaration. It must mint nothing —
    and be counted as nothing either, since a declaration is not a macro
    invocation.
    revert the fix — what goes red? Drop this line's leading word from
    _C_SPECIFIER_WORDS and the reverted code counts it under
    c_macro_invocations_held, where this expects no held count at all.
    (Measured: dropping `term == "{"` from the shape test leaves this
    row GREEN — the single-line branch refuses a head with no body brace
    on its own — which is why the terminator clause is pinned by the
    invocation above and not here.)"""
    assert sym.extract_c_symbols(
        "__attribute__((warn_unused_result)) void* mem_realloc(void*, int);\n"
    ) == []
    assert not sym.C_HELD_COUNTS


@pytest.mark.parametrize("text,expect_syms,expect_held,expect_refused", [
    # the brace-less invocation header: still held, still counted
    ("WRAP(alpha)\nWRAP(beta)\n", [], {"c_macro_invocations_held": 2}, {}),
    # one group, a body brace, a guard name: still a counted refusal
    ("__attribute__((constructor)) {\n    return;\n}\n", [],
     {}, {"name_guard": 1}),
    # one group, a body brace, an ordinary name: still read as neither,
    # and still counted as neither
    ("MACRO_BODY(x) {\n    return;\n}\n", [], {}, {}),
    # the split shape itself: one group on the name line, prior type line,
    # and the `static` written on that PRIOR line decides the visibility
    ("static int\ngnu_hidden(int a)\n{\n    return a;\n}\n",
     [("gnu_hidden", "file")], {}, {}),
])
def test_the_single_group_domains_are_byte_unchanged(
        text, expect_syms, expect_held, expect_refused):
    """THE SCOPE OF THE WIDENING, checked rather than asserted. Every head
    carrying ONE depth-0 group must read exactly as it did before the
    shape test changed — the invocation counter's domain above all, since
    a counter that quietly stops counting a shape is a disclosure that
    silently becomes false. All four single-group terminator cases are
    listed here, not sampled, and the split row carries its VISIBILITY:
    the single-line branch reads qualifiers off the name line alone, so a
    split definition wrongly given that shape keeps its name and silently
    loses its file-private linkage — a difference no name-only assertion
    can see.
    revert the fix — what goes red? Lower the clause's threshold to
    `>= 1` (widen the shape test to every head that has a group at all)
    and the reverted code returns a symbol named MACRO_BODY for the third
    row and gnu_hidden with visibility "external" for the fourth, where
    this expects no symbol for the third and a file-private gnu_hidden
    for the fourth. The first two rows are unmoved by that revert — one
    has no body brace to widen on, the other is caught by the name guard
    either way — which is why all four are listed rather than one."""
    syms = sym.extract_c_symbols(text)
    assert [(s["name"], s["visibility"]) for s in syms] == expect_syms
    assert dict(sym.C_HELD_COUNTS) == expect_held
    assert dict(sym.C_DEFINITION_REFUSALS) == expect_refused


def test_the_three_ruled_heads_resolve_through_the_name_rule_itself():
    """The rule stated at the level it is written, so a later reader can
    check it without building a file: two specifier/macro heads resolve
    to the declarator group, and the function-pointer-returning head
    still resolves through the declarator rule.
    revert the fix — what goes red? Take the FIRST depth-0 group instead
    of the last in `_c_head_name` (`break` after the first assignment)
    and the reverted code returns "__attribute__" for the first head and
    "RETURN_T" for the second, where this expects f and make. (The DEPTH
    half of the same rule is unmoved by any head written here — none of
    these three ends on a nested group — which is why it has its own pin
    below rather than a clause in this one.)"""
    assert sym._c_definition_name(
        "__attribute__((noinline)) void f(void) ",
        "((noinline)) void f(void) ") == "f"
    assert sym._c_definition_name(
        "RETURN_T(handle) make(void) ", "(handle) make(void) ") == "make"
    assert sym._c_definition_name(
        "void (*f(int))(char) ", "(*f(int))(char) ") == "f"


_NESTED_GROUP_IN_A_TRAILING_SPECIFIER = (
    "void trailing_fmt(const char *s) __attribute__((format(printf, 1, 2))) {\n"
    "    return;\n"
    "}\n"
)


def test_a_group_nested_inside_a_specifier_never_becomes_the_name():
    """THE DEPTH HALF of the head rule, on the head that can show it: a
    specifier's own ARGUMENTS can themselves be written as a call-shaped
    group, and that group is the last one on the line. Reading the last
    group at any depth therefore names the function after a word from
    inside the specifier's parentheses — a phantom under a name real call
    sites use — where the depth test lands on the specifier itself and
    the guard turns it into a counted refusal.
    revert the fix — what goes red? Drop the depth test from
    `_c_head_name` (take the last group at ANY paren depth) and the
    reverted code returns one symbol named format with the refusal
    counter at 0, where this expects no symbol and one name_guard
    refusal."""
    assert sym.extract_c_symbols(_NESTED_GROUP_IN_A_TRAILING_SPECIFIER) == []
    assert sym.C_DEFINITION_REFUSALS["name_guard"] == 1


@pytest.mark.parametrize("word", ["__attribute__", "__declspec"])
def test_a_head_whose_last_group_is_the_specifier_is_refused_and_counted(word):
    """The shape the widened guard exists for. When the specifier is
    written AFTER the parameter list, the last group on the head is the
    specifier itself — so the name rule lands on it, and the only honest
    answer is a counted refusal rather than a definition named after a
    compiler keyword. Both specifier words are run, so neither can be
    dropped from the guard without a red.
    revert the fix — what goes red? Drop this row's word from
    _C_SPECIFIER_WORDS and the reverted code returns one symbol literally
    named after it with the refusal counter at zero, where this expects
    no symbol and one name_guard refusal."""
    syms = sym.extract_c_symbols(
        "void trailing_fn(void) %s((noinline)) {\n    return;\n}\n" % word)
    assert syms == []
    assert sym.C_DEFINITION_REFUSALS["name_guard"] == 1


# ===========================================================================
# The typedef's declarator rule reads the typedef's own depth-0 text
# ===========================================================================

_TYPEDEF_WITH_A_FUNCTION_POINTER_FIELD = (
    "typedef struct { void (*cb)(int); int n; } handle;\n"
    "\n"
    "typedef void (*plain_cb)(void *);\n"
)


def test_a_function_pointer_FIELD_does_not_name_the_typedef_it_sits_in():
    """A `( *` group inside the BODY is a field's declarator, not the
    typedef's own, and a declarator search over the whole typedef text
    finds the field first — naming the type after one of its members,
    silently and with no refusal. The depth-0 projection is what tells
    the two apart, and the plain function-pointer typedef beside it is
    the half that must keep working.
    revert the fix — what goes red? Search _C_DECLARATOR_NAME_RX over
    `text` instead of `outer` in _c_typedef and the reverted code returns
    a typedef named cb, where this expects handle."""
    names = _by_name(sym.extract_c_symbols(_TYPEDEF_WITH_A_FUNCTION_POINTER_FIELD))
    assert set(names) == {"handle", "plain_cb"}
    assert names["handle"]["kind"] == "typedef"
    assert names["plain_cb"]["kind"] == "typedef"


# ===========================================================================
# The bodied-type test reads the HEAD, never the rest of the line
# ===========================================================================

_ONE_LINE_BODIES = (
    "struct box { int (*f)(void); int w; };\n"
    "\n"
    "struct { int (*g)(void); int n; } anon_slot;\n"
)


def test_a_body_written_on_one_line_is_still_a_type_when_it_holds_a_paren():
    """A struct body whose fields fit on the one line puts its own
    parentheses on that line — a function-pointer field writes two — and
    a bodied-type test gated on the whole line holding no parenthesis
    therefore refuses the shape entirely. The tagged one is then a type
    lost outright; the anonymous one is missing from the count that is
    the only reason its omission is honest.
    revert the fix — what goes red? Gate the bodied-type branch on
    `paren < 0` again and the reverted code returns an empty symbol list
    with c_anonymous_type_bodies at 0, where this expects the box struct
    read and the anonymous body counted."""
    syms = sym.extract_c_symbols(_ONE_LINE_BODIES)
    names = _by_name(syms)
    assert set(names) == {"box"}
    assert names["box"]["kind"] == "struct"
    assert sym.C_HELD_COUNTS["c_anonymous_type_bodies"] == 1


def test_a_type_returning_definition_is_still_a_function_after_that():
    """The precedence the head test must not have traded away: a function
    RETURNING a struct writes the keyword and a tag before its own name,
    which is not (optional tag) alone, so it stays a function.
    revert the fix — what goes red? Let _c_bodied_type_head match a tag
    followed by anything (drop the `\\s*\\{` anchor from its first
    pattern) and the reverted code returns a phantom `point` struct for
    the definition line while make_point vanishes, where this expects one
    struct and one function."""
    syms = sym.extract_c_symbols(
        "struct point { int x; };\n"
        "\n"
        "struct point make_point(void) {\n"
        "    struct point p;\n"
        "    return p;\n"
        "}\n")
    kinds = sorted((s["name"], s["kind"]) for s in syms)
    assert kinds == [("make_point", "function"), ("point", "struct")]


# ===========================================================================
# The linkage brace, both layouts
# ===========================================================================

_LINKAGE_BRACE_NEXT_LINE = (
    "#ifdef __cplusplus\n"
    "extern \"C\"\n"
    "{\n"
    "#endif\n"
    "\n"
    "typedef int lb_status;\n"
    "\n"
    "int lb_open(int flags) {\n"
    "    return flags;\n"
    "}\n"
    "\n"
    "#ifdef __cplusplus\n"
    "}\n"
    "#endif\n"
)

_LINKAGE_BRACE_SAME_LINE = _LINKAGE_BRACE_NEXT_LINE.replace(
    "extern \"C\"\n{\n", "extern \"C\" {\n")


@pytest.mark.parametrize("text,label", [
    (_LINKAGE_BRACE_NEXT_LINE, "next-line"),
    (_LINKAGE_BRACE_SAME_LINE, "same-line"),
])
def test_a_linkage_brace_is_transparent_in_both_layouts(text, label):
    """`extern "C"` and its brace are one declaration whichever line the
    brace is written on, and a per-line pattern sees only one of the two
    layouts. The layout it misses puts the WHOLE header at depth 1, where
    the column-0 grammar reads nothing at all — a file that silently
    contributes no symbols, which is the failure shape hardest to notice
    from a page.
    revert the fix — what goes red? Match the linkage on the current line
    only (drop the prev_code_line half of c_linkage_transparent) and the
    reverted code returns an EMPTY symbol list for the next-line layout,
    where this expects the typedef and the function; the same-line case
    is unmoved by that revert, which is why both layouts are asserted by
    the same body."""
    names = _by_name(sym.extract_c_symbols(text))
    assert names.get("lb_status", {}).get("kind") == "typedef", label
    assert names.get("lb_open", {}).get("kind") == "function", label


def test_an_ordinary_brace_on_its_own_line_is_not_linkage():
    """The other side of the same rule: only a linkage HEAD licenses the
    transparency, so a body brace written on its own line after an
    ordinary definition head still opens a scope — and what sits inside
    that scope stays unread.
    revert the fix — what goes red? License the transparency from ANY
    preceding line (make _C_LINKAGE_HEAD_RX an empty pattern, which
    matches every line including a blank one) and the reverted code
    returns inner_shape as a second function symbol — the body brace
    never opened a scope — where this expects outer_shape alone."""
    names = _by_name(sym.extract_c_symbols(
        "int outer_shape(int x)\n"
        "{\n"
        "int inner_shape(int y) {\n"
        "    return y;\n"
        "}\n"
        "    return x;\n"
        "}\n"))
    assert set(names) == {"outer_shape"}


# ===========================================================================
# The continuation marker is read off the RAW line
# ===========================================================================

_BACKSLASH_INSIDE_A_COMMENT = (
    "void keeper(void) {\n"
    "    return;\n"
    "}\n"
    "\n"
    "// a note whose last character is a backslash \\\n"
    "void swallowed(void) {\n"
    "    return;\n"
    "}\n"
)


def test_a_backslash_blanking_would_erase_still_makes_the_next_line_a_tail():
    """Line splicing happens before comments are removed, so a comment
    ending in a backslash swallows the line below it — that line is
    comment text, never a definition. The marker therefore has to be read
    off the RAW line: the blanked view has already erased this backslash
    along with the comment that carried it, and a walk reading the marker
    there sees a clean definition where the compiler sees none.
    revert the fix — what goes red? Read the continuation marker off
    `self.lines` (the blanked view) instead of `self.raw_lines` in _CScan
    and the reverted code returns a second function named swallowed,
    where this expects keeper alone."""
    names = _by_name(sym.extract_c_symbols(_BACKSLASH_INSIDE_A_COMMENT))
    assert set(names) == {"keeper"}
