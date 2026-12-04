"""The SYNTHETIC trap tree for the C lane: C symbol extraction, include
resolution and the C call lane. Every fixture under tests/fixtures/c/ is
a small, hand-written C (or, for the one mandatory cross-language pair,
C+Java) file invented for this battery -- never a line lifted from a real
repository, and no fixture or comment names one.

The battery runs two harnesses: the direct extract_c_symbols(text) calls,
mirroring test_symbols_java_class_visibility.py, and the full-pipeline
calls, mirroring test_edges_java_calls_traps.py's build_inventory ->
symbols.build_symbols_artifact -> edges.build_edges_artifact harness.
Without a C lane in the engine (".c"/".h" absent from
ENGINE_DEFAULT_INCLUDE_EXT in langs.py, no LangSpec tag="c", no
extract_c_symbols in ambitgraph.symbols) every test below except the
cross-language population guard fails: the
direct calls with an AttributeError, the pipeline calls with an
AssertionError, because unadmitted .c/.h files leave the artifacts nothing
to assert against. Nothing here is skipped, xfailed, or wrapped in
try/except -- a guard that goes green by absence pins nothing.

Every test's docstring states which part of the C lane it depends on and
the one-line revert that turns it red. Trap numbers below: 1 K&R,
2 angle-held, 3 fn-ptr-returning, 4 backslash-continued
define + '##' belt, 5 the mandatory mixed-language collision pair, 6 the
extern "C" linkage block, 7 the three-way GNU split (plain/indented/
static-led), 8 struct-vs-function precedence, 9 the typedef set (incl.
the anonymous enum count), 10 the basename trap, 11 the call-site depth
rule, 12 the suffix rule (unique + ambiguous), 13 conditional-branch
duplicates, 14 the brace-less macro-invocation header -- plus one
addendum grouping (quoted_unresolved_causes) and one addendum fixture
(indented_held) added so the C lane's full seven-token counter vocabulary
is exercised: c_angle_include_held, c_quoted_include_
unresolved, c_quoted_include_unresolved_system, c_quoted_include_
unresolved_absent, c_anonymous_type_bodies, c_indented_definitions_held,
c_macro_invocations_held -- and one further addendum grouping
(conditional_depth), which pins the depth walks' conditional-arm rule
across BOTH lanes at once from one three-file tree.
"""
import shutil
from pathlib import Path

import pytest

from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory
from ambitgraph import edges, symbols as sym

FIX = Path(__file__).parent / "fixtures" / "c"


def _read(relpath: str) -> str:
    return (FIX / relpath).read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def art_for(tmp_path_factory):
    """One real-pipeline (symbols artifact, edges artifact) pair per trap
    directory under tests/fixtures/c/, built once and cached for the
    module -- the same discipline test_edges_java_calls_traps.py's
    art_for uses, so a definer/include ambiguity in one trap directory
    can never leak into another's."""
    built = {}

    def _build(trap):
        if trap not in built:
            root = tmp_path_factory.mktemp("c_traps_" + trap.replace("/", "_"))
            shutil.copytree(FIX / trap, root, dirs_exist_ok=True)
            cfg = ScanConfig()
            inv = build_inventory(root, cfg)
            sym_art = sym.build_symbols_artifact(root, inv["manifest"], cfg)
            edges_art = edges.build_edges_artifact(root, sym_art, cfg)
            built[trap] = (sym_art, edges_art)
        return built[trap]

    return _build


def _symbols_of(sym_art, uid):
    f = next((f for f in sym_art["files"] if f["uid"] == uid), None)
    return f["symbols"] if f else None


def _includes_from(edges_art, src_file):
    return [r for r in edges_art["includes"] if r["src_file"] == src_file]


# ===========================================================================
# Trap 1 -- K&R definition
# ===========================================================================

def test_knr_definition_is_not_read_as_a_symbol():
    """K&R-style old definition (name(a,b), then indented parameter
    declarations, then a lone '{'): Shape A's brace lookahead is bounded
    to the next NON-BLANK line, and that line is 'int a;', not '{' --
    Shape A refuses. Shape B needs the bare name(args) line's own next
    non-blank line to hold the body brace too, and it does not either --
    Shape B refuses. Depends on: extract_c_symbols's bounded Shape A/B
    lookahead. Revert that bound (unbounded lookahead) and
    'add' reappears as a phantom function symbol -- this reds."""
    syms = sym.extract_c_symbols(_read("knr_definition.c"))
    assert not any(s["name"] == "add" for s in syms)


# ===========================================================================
# Trap 2 -- angle include held
# ===========================================================================

def test_angle_include_naming_an_in_repo_header_stays_held(art_for):
    """main.c '#include <local.h>' where local.h sits right beside it --
    angle includes are NEVER resolved, even on an exact in-repo match
    (position licenses drawing, name-matching does not). Depends on: the
    admission of .c/.h files and the include resolver's angle rule
    (c_angle_include_held). Revert: a build that resolves angle includes
    by basename match draws a false edge to local.h and both the row and
    the counter move -- reds."""
    _, edges_art = art_for("angle_include_held")
    assert edges_art["coverage"].get("c_angle_include_held") == 1
    rows = _includes_from(edges_art, "main.c")
    assert len(rows) == 1
    assert rows[0]["resolved"] is False
    assert rows[0]["unresolved_reason"] == "c_angle_include_held"


# ===========================================================================
# Trap 3 -- function-pointer-returning definition
# ===========================================================================

def test_fnptr_returning_definition_names_the_declarator():
    """void (*f(int x))(char c) { ... } -- the declarator rule must name
    the function itself (f), the identifier inside the innermost
    parenthesized declarator before the following '(', never a token
    from the return type's own parenthesized pieces (void/char). Depends
    on: the extractor's declarator rule. Revert to a naive
    last-identifier-before-'(' rule and this reds (it would find no '('
    immediately after an identifier named 'f' the same way, or would
    misname the symbol from 'char c')."""
    syms = sym.extract_c_symbols(_read("fnptr_returning_def.c"))
    names = {s["name"]: s for s in syms}
    assert "f" in names
    assert names["f"]["kind"] == "function"


# ===========================================================================
# Trap 4 -- backslash-continued #define, definition-shaped tail (+ '##' belt)
# ===========================================================================

def test_backslash_continued_define_tail_mints_zero_symbols():
    """Two macros whose continuation tails are themselves definition-
    shaped (static + type + name + '(' + '{'): MAKE_ADDER's plain tail,
    and MAKE_ADDER_IMPL's tail additionally carrying a '##' token-paste
    (the belt case). A physical line whose predecessor ends with '\\' is
    a directive/macro tail and is never read as code; a definition-
    shaped line containing '##' is refused independently too. Zero
    symbols named 'name' (the literal macro-parameter token the naive
    column-0 grammar would mint) may appear from either macro. Depends
    on: the continuation-line reversal and the extractor's '##' belt
    refusal.
    Revert either rule and a phantom symbol literally named 'name'
    (or one containing '##') reappears -- reds."""
    syms = sym.extract_c_symbols(_read("backslash_define_tail.h"))
    names = {s["name"] for s in syms}
    assert "name" not in names
    assert not any("##" in n for n in names)
    assert "MAKE_ADDER" not in names
    assert "MAKE_ADDER_IMPL" not in names


# ===========================================================================
# Trap 5 -- the mandatory mixed-language collision pair
# ===========================================================================

def test_mixed_collision_c_process_symbol_is_extracted():
    """proc.c defines a function named 'process' -- the same bare name
    Worker.java declares as a method. Depends on: extract_c_symbols
    reading it at all, before the call lane's separate C definer pool
    has anything to keep separate. Revert: with no C extractor this call
    raises AttributeError -- red without the extractor by construction."""
    syms = sym.extract_c_symbols(_read("mixed_collision/proc.c"))
    names = {s["name"]: s for s in syms}
    assert "process" in names
    assert names["process"]["kind"] == "function"


def test_mixed_collision_java_edge_population_unchanged_by_c_presence(tmp_path):
    """The mandatory cross-language claim: Caller.java's call to
    Worker.process() must draw the SAME edge whether or not proc.c (a
    C file also defining 'process') is present in the scan -- C names
    must never enter the shared jsp/java/python definer pool. Built as
    two real scans of the same Java pair, with and without proc.c
    copied alongside. Green on an engine where C is grammarless (proc.c
    then contributes nothing either way) AND on one whose call lane keeps
    its OWN separate c_unique_definer pool -- this is the guard a
    shared-pool implementation fails, not a pin that stays red until a
    feature exists. The sanity assertion (edges non-empty) proves
    the guard is not vacuously comparing two empty lists."""
    src = FIX / "mixed_collision"
    cfg = ScanConfig()

    root_with_c = tmp_path / "with_c"
    shutil.copytree(src, root_with_c)
    inv_with = build_inventory(root_with_c, cfg)
    sym_with = sym.build_symbols_artifact(root_with_c, inv_with["manifest"], cfg)
    art_with = edges.build_edges_artifact(root_with_c, sym_with, cfg)

    root_without_c = tmp_path / "without_c"
    shutil.copytree(src, root_without_c, ignore=shutil.ignore_patterns("*.c"))
    inv_without = build_inventory(root_without_c, cfg)
    sym_without = sym.build_symbols_artifact(
        root_without_c, inv_without["manifest"], cfg)
    art_without = edges.build_edges_artifact(root_without_c, sym_without, cfg)

    java_with = [r for r in art_with["calls"]
                if r["caller_unit"].endswith(".java")]
    java_without = [r for r in art_without["calls"]
                    if r["caller_unit"].endswith(".java")]
    assert java_with == java_without
    assert java_with != []


# ===========================================================================
# Trap 6 -- the extern "C" linkage block
# ===========================================================================

def test_linkage_block_typedef_is_read():
    """A typedef wrapped in extern "C" { ... }: the linkage brace opens
    linkage, not scope, and must be transparent to depth computation --
    without that transparency, lb_status sits at depth 1 and the whole
    file reads as empty. Depends on: the extractor's linkage-block
    transparency. Revert the transparency and lb_status vanishes from the
    symbol list -- reds."""
    syms = sym.extract_c_symbols(_read("linkage_block.h"))
    names = {s["name"]: s for s in syms}
    assert "lb_status" in names
    assert names["lb_status"]["kind"] == "typedef"


# ===========================================================================
# Trap 7 -- the three-way GNU split, plus the indented-held addendum
# ===========================================================================

def test_gnu_split_plain_two_column0_lines_is_a_definition():
    """Type line at column 0, name(args) line at column 0 immediately
    after, body brace on its own next line -- Shape B's base case.
    Depends on: the extractor's Shape B. Revert Shape B to single-line-only
    and gnu_add vanishes -- reds."""
    syms = sym.extract_c_symbols(_read("gnu_split_plain.c"))
    names = {s["name"]: s for s in syms}
    assert "gnu_add" in names
    assert names["gnu_add"]["kind"] == "function"
    assert names["gnu_add"].get("visibility") == "external"


def test_gnu_split_indented_prior_line_is_still_a_definition():
    """The prior type line indented one space at brace depth 0 (the
    imported-third-party style) -- the name line itself stays strictly
    column 0. Depends on: Shape B accepting an indented prior line.
    Revert to a strict-column-0-prior-line rule and gnu_sub vanishes --
    reds."""
    syms = sym.extract_c_symbols(_read("gnu_split_indented.c"))
    names = {s["name"]: s for s in syms}
    assert "gnu_sub" in names
    assert names["gnu_sub"]["kind"] == "function"


def test_gnu_split_static_led_prior_line_is_file_private():
    """A static-led prior line ('static int' / name-line): qualifiers
    union across both lines before the visibility verdict, so this must
    come out file-private (visibility 'file') even though 'static'
    never sits on the same physical line as the name itself. Depends
    on: the extractor's qualifier-union rule. Revert to reading only the
    name line's own qualifiers and gnu_hidden reads 'external' instead
    -- reds."""
    syms = sym.extract_c_symbols(_read("gnu_split_static.c"))
    names = {s["name"]: s for s in syms}
    assert "gnu_hidden" in names
    assert names["gnu_hidden"]["kind"] == "function"
    assert names["gnu_hidden"].get("visibility") == "file"


def test_indented_whole_definition_is_held_not_read(art_for):
    """A single-line definition (flex-generated-lexer style) that is
    itself indented -- not the GNU-split shape (no preceding bare type
    line at all), just a Shape-A-looking header sitting off column 0.
    The column-0 story is KEPT (never relaxed to brace-depth-0), and
    the resulting gap is disclosed with its own number,
    c_indented_definitions_held. Depends on: the admission of .c/.h
    files and the extractor's counter. Revert: a build that relaxes
    column 0 to depth 0 reads yy_scan_buffer as a function and the
    counter never appears -- either direction reds this."""
    sym_art, _ = art_for("indented_held")
    assert sym_art["coverage"].get("c_indented_definitions_held") == 1
    syms = _symbols_of(sym_art, "lexer_buffer.c")
    assert syms is not None
    assert not any(s["name"] == "yy_scan_buffer" for s in syms)


# ===========================================================================
# Trap 8 -- struct-returning function precedence
# ===========================================================================

def test_struct_returning_function_precedence_no_phantom_type():
    """A genuine bodied 'struct point { ... };' beside a struct-
    returning function definition at column 0 ('struct point
    make_point(void) {'). The function grammar is tried FIRST on every
    column-0 line; the types grammar fires only when the token stream
    between 'struct' and '{' is the bare tag alone -- so this file must
    yield exactly one type symbol 'point' and one function symbol
    'make_point', never a second phantom 'point' type from the function
    line. Depends on: the extractor's precedence rule. Revert the
    precedence
    (try types first) and a second 'point' type symbol appears while
    'make_point' vanishes -- reds."""
    syms = sym.extract_c_symbols(_read("struct_precedence.c"))
    points = [s for s in syms if s["name"] == "point"]
    makers = [s for s in syms if s["name"] == "make_point"]
    assert len(points) == 1
    assert points[0]["kind"] == "struct"
    assert len(makers) == 1
    assert makers[0]["kind"] == "function"


# ===========================================================================
# Trap 9 -- the typedef set, incl. the anonymous-enum count
# ===========================================================================

def test_typedef_set_names_the_typedefs_never_the_fields():
    """typedef struct { int first; int count; } thing; (name = thing,
    never a field name); typedef void (*cb)(void *); (name = cb, the
    declarator rule shared with functions). Depends on: the extractor's
    depth-0 semicolon terminator and declarator rule for typedefs.
    Revert to an any-semicolon/last-identifier rule and 'thing'/'cb' are
    replaced by 'count'/'void' -- reds."""
    syms = sym.extract_c_symbols(_read("typedef_set/typedef_set.h"))
    names = {s["name"]: s for s in syms}
    assert names.get("thing", {}).get("kind") == "typedef"
    assert names.get("cb", {}).get("kind") == "typedef"
    assert "first" not in names
    assert "count" not in names
    assert "A" not in names


def test_typedef_set_anonymous_enum_is_counted_not_minted(art_for):
    """The trailing 'enum { A = 1 };' has no tag and no enclosing
    typedef -- it declares no name a reader can refer to, so it is NOT
    a symbol, but the omission gets a number: c_anonymous_type_bodies.
    Depends on: the extractor's anonymous-body rule and its counter.
    Revert either half
    (mint a phantom symbol, or drop the counter) and this reds."""
    sym_art, _ = art_for("typedef_set")
    assert sym_art["coverage"].get("c_anonymous_type_bodies") == 1
    syms = _symbols_of(sym_art, "typedef_set.h")
    assert syms is not None
    assert not any(s["kind"] in ("struct", "union", "enum") for s in syms)


# ===========================================================================
# Trap 10 -- the basename trap
# ===========================================================================

def test_basename_trap_single_segment_target_is_unresolved(art_for):
    """sub/user.c quote-includes "widget.h" (one segment); the only
    admitted widget.h in this tree lives at include/widget.h, a
    DIFFERENT directory. A single-segment quoted target resolves by
    position (pass i) ONLY, never by name -- so this stays unresolved
    and counted under c_quoted_include_unresolved, never silently
    resolved by the basename match. Depends on: the admission of .c/.h
    files and the suffix rule's single-segment carve-out in the include
    resolver. Revert to a
    basename-matching fallback and a false-resolved row to
    include/widget.h appears -- reds."""
    _, edges_art = art_for("basename_trap")
    rows = _includes_from(edges_art, "sub/user.c")
    assert len(rows) == 1
    assert rows[0]["resolved"] is False
    assert rows[0]["unresolved_reason"] == "c_quoted_include_unresolved"
    assert edges_art["coverage"].get("c_quoted_include_unresolved") == 1


# ===========================================================================
# Trap 11 -- the call-site depth rule
# ===========================================================================

def test_depth_rule_header_prototype_yields_zero_call_sites(art_for):
    """proto.h's 'int helper_a(int x);' sits at brace depth 0 -- a
    declaration, never an executed call -- and must yield zero call
    sites attributed to proto.h, even though impl.c (which defines
    helper_a) is a real, resolvable definer. Depends on: admission, C
    definitions and include resolution, plus the call lane's depth>=1
    site rule.
    Revert the depth rule and proto.h gains a false call row to
    impl.c -- reds."""
    _, edges_art = art_for("depth_rule")
    assert not any(r["caller_unit"] == "proto.h" for r in edges_art["calls"])


def test_depth_rule_body_call_site_is_counted(art_for):
    """The same name (helper_a) called inside caller.c's function body
    sits at brace depth >= 1 -- a real site, drawing an edge to
    impl.c's definition. Depends on: the call lane's c_unique_definer
    pool and its depth rule together. Revert either half (no C definer
    pool, or the depth rule dropping real sites too) and this row
    disappears -- reds."""
    _, edges_art = art_for("depth_rule")
    assert any(r["caller_unit"] == "caller.c" and r["callee_unit"] == "impl.c"
              for r in edges_art["calls"])


# ===========================================================================
# Trap 12 -- the suffix rule (unique + ambiguous)
# ===========================================================================

def test_suffix_rule_unique_two_segment_target_resolves(art_for):
    """includer.c quote-includes "sub/inner.h" (two segments); no file
    sits at that exact relative path, but exactly one admitted file in
    the whole tree (lib/sub/inner.h) ends with that suffix -- pass (ii)
    resolves it. Depends on: the admission of .c/.h files and the
    include resolver's suffix rule. Revert the suffix rule (only pass (i)
    survives) and this row goes unresolved -- reds."""
    _, edges_art = art_for("suffix_rule_unique")
    rows = _includes_from(edges_art, "includer.c")
    assert len(rows) == 1
    assert rows[0]["resolved"] is True
    assert rows[0]["target_file"] == "lib/sub/inner.h"


def test_suffix_rule_ambiguous_two_segment_target_refuses(art_for):
    """The same quoted "sub/inner.h", but TWO admitted files (a/sub/
    inner.h and b/sub/inner.h) both end with the suffix -- the suffix
    rule must refuse rather than guess, counted under
    c_quoted_include_unresolved. Depends on: the include resolver's
    exactly-one-match requirement. Revert to a first-match/any-match rule
    and a false resolved row to one of the two candidates appears --
    reds."""
    _, edges_art = art_for("suffix_rule_ambiguous")
    rows = _includes_from(edges_art, "includer.c")
    assert len(rows) == 1
    assert rows[0]["resolved"] is False
    assert rows[0]["unresolved_reason"] == "c_quoted_include_unresolved"
    assert edges_art["coverage"].get("c_quoted_include_unresolved") == 1


# ===========================================================================
# Addendum -- the other two unresolved causes (system / absent)
# ===========================================================================

def test_quoted_unresolved_system_and_absent_causes_are_split(art_for):
    """main.c quote-includes "stdio.h" (a C standard-header basename --
    imported code quoting its own system header, not an error) and
    "generated_config.h" (no admitted in-repo candidate at all -- a
    build-generated header). The three unresolved causes are ONE token
    per fact: this file exercises the other two,
    c_quoted_include_unresolved_system and c_quoted_include_unresolved_
    absent, distinct from c_quoted_include_unresolved proper (trap 10
    and the ambiguous case of trap 12). Depends on: the include
    resolver's three-way cause split. Revert to a
    single undifferentiated unresolved reason and both rows collapse
    to one token -- reds."""
    _, edges_art = art_for("quoted_unresolved_causes")
    rows = _includes_from(edges_art, "main.c")
    assert len(rows) == 2
    reasons = {r["unresolved_reason"] for r in rows}
    assert reasons == {"c_quoted_include_unresolved_system",
                       "c_quoted_include_unresolved_absent"}
    assert all(r["resolved"] is False for r in rows)
    assert edges_art["coverage"].get("c_quoted_include_unresolved_system") == 1
    assert edges_art["coverage"].get("c_quoted_include_unresolved_absent") == 1


# ===========================================================================
# Trap 13 -- conditional-branch duplicates
# ===========================================================================

def test_conditional_duplicates_both_sites_are_listed():
    """#ifdef TRAP_A / definition of g / #else / definition of g /
    #endif -- both preprocessor branches are read as live text, never
    evaluated, so BOTH definition sites for 'g' must be listed (never
    deduped to one, never tripled). Revert to a dedupe-by-name rule and
    only one 'g' survives -- reds."""
    syms = sym.extract_c_symbols(_read("conditional_duplicates.c"))
    g_sites = [s for s in syms if s["name"] == "g"]
    assert len(g_sites) == 2
    assert len({s["line"] for s in g_sites}) == 2


# ===========================================================================
# Trap 14 -- the brace-less macro-invocation header
# ===========================================================================

def test_macro_invocation_header_zero_symbols_two_held(art_for):
    """libm_wrap.h holds two column-0 'WRAP(alpha)' / 'WRAP(beta)' rows
    -- no braces anywhere in the file, no ';', no qualifying prior type
    line -- each a bare macro invocation, never a function definition.
    Zero function symbols; both counted under c_macro_invocations_held.
    Depends on: the admission of .c/.h files and the extractor's
    macro-invocation counter. Revert the counter and it never appears;
    revert the refusal and 'alpha'/'beta' mint as phantom functions --
    either direction reds."""
    sym_art, _ = art_for("macro_invocation")
    assert sym_art["coverage"].get("c_macro_invocations_held") == 2
    syms = _symbols_of(sym_art, "libm_wrap.h")
    assert syms is not None
    assert syms == []


# ===========================================================================
# Addendum -- the conditional depth stack, BOTH depth walks from one tree.
#
# cd_proto.h and cd_impl.c each open the SAME brace in an #ifdef arm AND
# again in its #else arm, with one closing brace below the #endif. Both
# arms are live text to this reader, so a walk that counts braces without
# knowing where an arm begins counts that brace TWICE and never comes back
# down: everything below the conditional sits one level too deep forever.
# The two lanes then fail in opposite directions from the same cause --
# the extractor stops seeing column-0 definitions, and the call lane starts
# seeing a header's prototypes as executed calls -- which is why the
# fixture pins both from one tree rather than proving the rule twice.
#
# THE FIXTURE IS DELIBERATELY NOT SELF-CONSISTENT ABOUT THE ARMS: both
# arms are written identically so that whichever arm a reader follows, the
# file below the conditional is the same. That is what makes the expected
# symbol and call rows independent of any evaluation the engine explicitly
# does not do.
# ===========================================================================

def test_conditional_arms_do_not_double_count_a_brace_they_share(art_for):
    """The definition BELOW the conditional must still be read. cd_impl.c
    opens a function body in each arm and closes it once below the
    #endif, then defines cd_helper at column 0. Depends on: the
    conditional stack in the extractor's depth walk. Revert the stack
    (count braces on every non-directive line and never restore the arm's
    starting depth) and the reverted code returns cd_impl.c's symbol list
    as ONE row, cd_alpha at line 4 -- the #else arm's copy is already at
    depth 1, and cd_helper below the single closing brace is deeper still
    and goes dark with no counter -- where this fixture expects three
    rows, cd_helper among them. (Measured by replacing
    symbols.c_conditional_depth with a function that returns the depth
    unchanged.)"""
    sym_art, _ = art_for("conditional_depth")
    syms = _symbols_of(sym_art, "cd_impl.c")
    assert syms is not None
    helper = [s for s in syms if s["name"] == "cd_helper"]
    assert len(helper) == 1
    assert helper[0]["kind"] == "function"
    # both arms of the conditional above it are still listed per site,
    # so the rule fixes the depth without touching the per-site contract
    assert len([s for s in syms if s["name"] == "cd_alpha"]) == 2


def test_a_header_after_a_conditional_still_calls_nothing(art_for):
    """The same brace, the other lane. cd_proto.h opens a struct body in
    each arm, closes it once below the #endif, and then DECLARES
    cd_helper and cd_run at column 0. A declaration is not a call, and the
    depth rule is what says so -- but only while the depth is right.
    Depends on: the conditional stack in the call lane's depth walk.
    Revert the stack there and the reverted code returns TWO call rows
    out of the header -- cd_proto.h to cd_impl.c and cd_proto.h to
    cd_caller.c, one per name it declares -- because every prototype
    below the conditional reads at depth 1 and the header is shown
    calling what it declares. This fixture expects none."""
    _, edges_art = art_for("conditional_depth")
    assert not any(r["caller_unit"] == "cd_proto.h"
                   for r in edges_art["calls"])


def test_a_body_call_below_the_conditional_is_still_a_site(art_for):
    """The other direction of the same pin, so a walk that fixed the
    header by refusing everything cannot pass: cd_caller.c calls
    cd_helper inside a function body, and that site must draw its edge to
    the file defining it. Depends on: the extractor and the call lane
    together (the definition below cd_impl.c's conditional has to be READ
    for the pool to hold it, and the site below cd_caller.c's brace has to
    be SEEN). Revert the extractor's conditional
    stack alone (leave the call lane's intact) and the reverted code
    returns NO call rows at all -- cd_helper is never minted, so nothing
    defines the name for any site to bind to -- where this fixture
    expects the cd_caller.c to cd_impl.c row. (Measured by replacing
    symbols.c_conditional_depth alone with a function that returns the
    depth unchanged.)"""
    _, edges_art = art_for("conditional_depth")
    assert any(r["caller_unit"] == "cd_caller.c"
               and r["callee_unit"] == "cd_impl.c"
               for r in edges_art["calls"])
