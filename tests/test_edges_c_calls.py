"""The C call lane in ambitgraph/edges.py: a
SEPARATE definer pool, the two shared-pool gates derived from the
LangSpec facets instead of a literal, and THE DEPTH RULE that keeps a
header of prototypes from "calling" everything it declares.

THE HARNESS. Site-reading laws are asserted against edges.c_call_sites
over text blanked by ambitgraph.symbols' own blank_for_ext (production's
reader for that view, never a hand-blanked string); pool and edge laws
run end to end through build_inventory -> build_symbols_artifact ->
build_edges_artifact, the same real-pipeline harness
tests/test_edges_java_calls_traps.py's art_for uses. Every fixture is
written to disk in the test's own tmp_path and read back off it.

THE PIN LAW. Every pin's docstring carries the one-line revert that reds
it AND states what the reverted code returns on that fixture. Every
revert sentence here names a mutation that, applied and run against this
file, produces the failure the sentence states.

THE TWO GATES, AND THE THREE WAYS TO HALF-FIX THEM. build_definer_map
and build_call_graph's caller loop both read _SHARED_POOL_LANGS. Widen
BOTH to _CALL_LANGS (C enters the shared pool) or widen ONLY the definer
map, and test_a_java_edge_is_byte_identical_whether_or_not_c_defines_the_
same_name below reds -- the Java edge dies the moment a C definition
makes its name ambiguous. Widen ONLY the caller loop and
test_a_c_call_site_never_binds_a_java_definer below reds -- C files then
run the shared, depth-blind scanner against the Java/JSP pool and draw a
C-to-Java edge no evidence supports.
"""
from pathlib import Path

from ambitgraph import edges, langs, symbols as sym
from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory


def _write(root: Path, rel: str, text: str) -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")
    return p


def _sites(root: Path, uid: str) -> list:
    """Real text off disk, through the real code-scanning blanker."""
    raw = (root / uid).read_text(encoding="utf-8")
    blanked = sym.blank_for_ext(Path(uid).suffix.lower(), raw)
    return edges.c_call_sites(blanked, raw)


def _artifacts(root: Path):
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    sym_art = sym.build_symbols_artifact(root, inv["manifest"], cfg)
    return sym_art, edges.build_edges_artifact(root, sym_art, cfg)


def _calls(art, caller=None):
    return [(r["caller_unit"], r["callee_unit"]) for r in art["calls"]
            if caller is None or r["caller_unit"] == caller]


# ===========================================================================
# The derived gate constant
# ===========================================================================

def test_the_shared_pool_is_the_namespace_languages_pinned_by_value():
    """The shared pool is jsp+java and nothing else, and it is DERIVED
    from LangSpec.call_lane AND LangSpec.namespace rather than written
    out -- the two gates that read it cannot drift apart, and a
    later language flipping call_lane cannot silently join the pool.
    revert the fix -- what goes red? Define _SHARED_POOL_LANGS as
    _CALL_LANGS (the derivation that ignores the namespace facet) and the
    reverted code returns EVERY call-lane language, not the two
    namespace-carrying ones this pin expects. The expected set is named
    rather than enumerated on purpose: the reverted value grows with each
    language that joins the call lane, so a listed one would be stale at
    the next flip and would describe a revert nobody could reproduce.
    "rb", "cpp" and "go" are in _CALL_LANGS the same way "c" is --
    their own LangSpec declares call_lane=True, namespace=False -- so each
    is excluded from the shared pool by the identical namespace gate, never
    a second hand-written exclusion list."""
    assert edges._SHARED_POOL_LANGS == frozenset({"jsp", "java"})
    assert edges._CALL_LANGS == {"jsp", "java", "js", "py", "c", "rb",
                                 "cpp", "go"}
    assert "c" in edges._CALL_LANGS
    assert "c" not in edges._SHARED_POOL_LANGS
    assert "rb" in edges._CALL_LANGS
    assert "rb" not in edges._SHARED_POOL_LANGS
    # "cpp" is the THIRD witness to the same gate, and the one it matters
    # most for: C++ has call_lane=True and
    # its own definer pool, so a derivation that ignored the namespace
    # facet would fold C++'s ordinary vocabulary (`size`, `data`,
    # `get`, `begin`) into the shared pool and SILENTLY DELETE existing
    # Java/JSP edges whose names it made ambiguous. namespace=False keeps
    # it out, by the identical gate and no second exclusion list.
    assert "cpp" in edges._CALL_LANGS
    assert "cpp" not in edges._SHARED_POOL_LANGS
    assert langs.LANGS_BY_TAG["cpp"].call_lane is True
    assert langs.LANGS_BY_TAG["cpp"].namespace is False
    # the facet the derivation actually reads, at its source
    assert langs.LANGS_BY_TAG["c"].call_lane is True
    assert langs.LANGS_BY_TAG["c"].namespace is False
    assert langs.LANGS_BY_TAG["rb"].call_lane is True
    assert langs.LANGS_BY_TAG["rb"].namespace is False


def test_neither_gate_carries_a_hand_written_language_pair():
    """Both sites read the one derived constant. A literal reappearing
    at either is the half-fix this constant exists to prevent.
    revert the fix -- what goes red? Restore the literal at either gate
    and the reverted code returns a source text containing
    'not in ("jsp", "java")', where this pin expects zero occurrences
    and exactly two reads of _SHARED_POOL_LANGS in the gate position."""
    src = Path(edges.__file__).read_text(encoding="utf-8")
    assert 'not in ("jsp", "java")' not in src
    assert src.count('f.get("lang") not in _SHARED_POOL_LANGS') == 2


# ===========================================================================
# The C definer pool
# ===========================================================================

def test_the_c_pool_holds_function_kinds_only(tmp_path):
    """C's four type kinds are not call-binding definers: the shared
    map's kind-blindness is deliberately not inherited, so a struct
    named like a function cannot make that function ambiguous.
    revert the fix -- what goes red? Drop the kind filter and the
    reverted code returns a pool whose "point" entry holds {"types.c"}
    and whose "make_point" entry is unchanged -- so a second file
    defining a function named point would then be ambiguous. This pin
    expects "point" absent from the pool entirely."""
    _write(tmp_path, "types.c",
           "struct point {\n    int x;\n};\n\n"
           "typedef struct point pointref;\n\n"
           "struct point make_point(void) {\n"
           "    struct point p;\n    p.x = 0;\n    return p;\n}\n")
    sym_art, _ = _artifacts(tmp_path)
    pool = edges.build_c_definer_map(sym_art["files"])
    assert pool["make_point"] == {"types.c"}
    assert "point" not in pool
    assert "pointref" not in pool


def test_a_name_two_c_files_define_is_dropped_never_guessed(tmp_path):
    """Ambiguity is refused, the same law every other lane runs on: a
    name two files define binds at neither call site.
    revert the fix -- what goes red? Resolve an ambiguous name by
    preference (take any one uid) and the reverted code returns a
    caller.c row pointing at one of a.c/b.c, where this pin expects no
    row from caller.c at all."""
    _write(tmp_path, "a.c", "int shared_worker(int x) {\n    return x;\n}\n")
    _write(tmp_path, "b.c", "int shared_worker(int x) {\n    return 0;\n}\n")
    _write(tmp_path, "caller.c",
           "int run(int n) {\n    return shared_worker(n);\n}\n")
    sym_art, art = _artifacts(tmp_path)
    pool = edges.build_c_definer_map(sym_art["files"])
    assert pool["shared_worker"] == {"a.c", "b.c"}
    assert _calls(art, "caller.c") == []
    # the ambiguity FACT still reaches the shared disclosure set
    assert "shared_worker" in art["coverage"]["ambiguous_sample"]


def test_a_name_under_four_characters_never_enters_the_pool(tmp_path):
    """The same MIN_CALL_NAME_LEN floor the shared and JS pools apply --
    a site regex that cannot see a three-character name must not be
    matched against definers it could never reach.
    revert the fix -- what goes red? Drop the length filter and the
    reverted code returns a pool holding "run", where this pin expects
    only "helper_one"."""
    _write(tmp_path, "a.c",
           "int run(void) {\n    return 1;\n}\n\n"
           "int helper_one(void) {\n    return 2;\n}\n")
    sym_art, _ = _artifacts(tmp_path)
    pool = edges.build_c_definer_map(sym_art["files"])
    assert set(pool) == {"helper_one"}


# ===========================================================================
# THE DEPTH RULE
# ===========================================================================

def test_a_header_of_prototypes_yields_zero_call_sites(tmp_path):
    """THE DEPTH PIN. A parenthesis group at brace depth 0 in C is a
    prototype, a definition head, or a macro invocation -- never an
    executed call. Without the rule this header "calls" every function
    it declares: one false statement per declaration on a rendered page.
    revert the fix -- what goes red? Delete the `at[m.start()] < 1`
    guard and the reverted code returns
    [("helper_a", 6), ("helper_bee", 7), ("WRAP_IT", 9)] for this
    header, where this pin expects []."""
    _write(tmp_path, "proto.h",
           "#ifndef PROTO_H\n#define PROTO_H\n\n"
           "/* declarations only -- no bodies anywhere in this file */\n\n"
           "int helper_a(int x);\n"
           "int helper_bee(int x);\n\n"
           "WRAP_IT(alpha)\n\n"
           "#endif\n")
    assert _sites(tmp_path, "proto.h") == []


def test_the_same_names_inside_a_body_are_call_sites(tmp_path):
    """The other half of the same rule: at depth >= 1 the identical
    names ARE sites, so the rule drops prototypes without dropping real
    calls.
    revert the fix -- what goes red? Raise the guard to depth >= 2 (or
    read depth per LINE rather than per position) and the reverted code
    returns [] for this body, where this pin expects both names at
    their own lines."""
    _write(tmp_path, "body.c",
           "int run(int n) {\n"
           "    int v = helper_a(n);\n"
           "    return helper_bee(v);\n"
           "}\n")
    assert _sites(tmp_path, "body.c") == [("helper_a", 2), ("helper_bee", 3)]


def test_a_prototype_header_draws_no_edge_and_a_body_draws_one(tmp_path):
    """THE DEPTH PIN, end to end: the same name declared in a header and
    called in a body must produce exactly one edge, from the body.
    revert the fix -- what goes red? Delete the depth guard and the
    reverted code returns TWO edges -- ("caller.c","impl.c") and
    ("proto.h","impl.c") -- where this pin expects only the first, and
    nothing at all attributed to proto.h."""
    _write(tmp_path, "proto.h",
           "#ifndef PROTO_H\n#define PROTO_H\n"
           "int helper_a(int x);\n#endif\n")
    _write(tmp_path, "impl.c",
           '#include "proto.h"\n\nint helper_a(int x) {\n'
           '    return x + 1;\n}\n')
    _write(tmp_path, "caller.c",
           '#include "proto.h"\n\nint run(int n) {\n'
           '    return helper_a(n);\n}\n')
    _, art = _artifacts(tmp_path)
    assert _calls(art) == [("caller.c", "impl.c")]
    assert not any(r["caller_unit"] == "proto.h" for r in art["calls"])
    row = art["calls"][0]
    assert row["n_sites"] == 1
    assert row["first_site"] == 4
    assert row["via_symbols"] == ["helper_a"]


def test_a_site_after_a_closing_brace_is_read_at_its_own_position(tmp_path):
    """Depth is per POSITION, never per line: `} else { work(); }`
    carries its site at depth 1 even though the line starts by closing
    one.
    revert the fix -- what goes red? Compute one depth for the whole
    line from its opening depth and the reverted code returns
    [("branch_two", 4)] only -- the first site read at the line's own
    entry depth is unchanged, but a same-line site after a net-zero
    brace pair is mislocated -- where this pin expects both sites."""
    _write(tmp_path, "b.c",
           "int run(int n) {\n"
           "    if (n) {\n"
           "        branch_one(n);\n"
           "    } else { branch_two(n); }\n"
           "    return 0;\n"
           "}\n")
    assert _sites(tmp_path, "b.c") == [("branch_one", 3), ("branch_two", 4)]


# ===========================================================================
# What the site scan refuses to look at
# ===========================================================================

def test_a_macro_continuation_tail_is_not_scanned(tmp_path):
    """A physical line whose predecessor ends in a backslash is a
    directive/macro TAIL: macro text, never executed code, so it is no
    more a site than the directive line that opened it. The tail here
    sits INSIDE a function body on purpose -- at depth 0 the depth guard
    would mask the tail skip and the pin would prove nothing.
    revert the fix -- what goes red? Delete the tail skip in
    c_call_sites and the reverted code returns
    [("macro_body_call", 4), ("real_call", 5)] for this file, where this
    pin expects only ("real_call", 5)."""
    _write(tmp_path, "m.c",
           "int run(int n) {\n"
           "    int v = 0;\n"
           "#define MAKE_IT(x) \\\n"
           "    macro_body_call(x)\n"
           "    return real_call(n);\n"
           "}\n")
    assert _sites(tmp_path, "m.c") == [("real_call", 5)]


def test_a_directive_line_inside_a_body_is_not_scanned(tmp_path):
    """A preprocessor directive sitting at brace depth 1 is still a
    directive: macro TEXT, never executed code, so neither the macro
    name nor the call written in its replacement list is a site.
    revert the fix -- what goes red? Delete the directive skip in
    c_call_sites and the reverted code returns
    [("INNER_CALL", 2), ("helper_ecks", 2), ("real_call", 3)] for this
    file, where this pin expects only ("real_call", 3)."""
    _write(tmp_path, "d.c",
           "int run(int n) {\n"
           "#define INNER_CALL(x) helper_ecks(x)\n"
           "    return real_call(n);\n"
           "}\n")
    assert _sites(tmp_path, "d.c") == [("real_call", 3)]


def test_a_name_inside_a_string_literal_is_not_a_call_site(tmp_path):
    """c_call_sites' own contract, over the view production hands it: on
    the string-AND-comment blanked text a name written inside a string
    literal or a comment cannot match, and a brace inside one cannot
    count. (That production really hands it this view is the separate
    pin below.)
    revert the fix -- what goes red? Pass the RAW text as `blanked` and
    the reverted call returns
    [("string_call", 2), ("comment_call", 3), ("real_call", 4)], where
    this pin expects only ("real_call", 4) -- asserted here in both
    directions so the contract is not merely assumed."""
    _write(tmp_path, "s.c",
           "int run(int n) {\n"
           '    const char *s = "string_call(n) {";\n'
           "    /* comment_call(n); */\n"
           "    return real_call(n);\n"
           "}\n")
    raw = (tmp_path / "s.c").read_text(encoding="utf-8")
    assert _sites(tmp_path, "s.c") == [("real_call", 4)]
    assert edges.c_call_sites(raw, raw) == [
        ("string_call", 2), ("comment_call", 3), ("real_call", 4)]


def test_the_call_lane_reads_the_blanked_view_in_production(tmp_path):
    """The wiring half of the pin above: build_call_graph must hand
    c_call_sites the string-AND-comment blanked view, or a call spelled
    inside a string literal becomes a real edge.
    revert the fix -- what goes red? Pass `raw` instead of the blanked
    view in build_call_graph's C caller loop and the reverted code
    returns [("main.c","impl.c")] for this scan, where this pin expects
    no call rows at all."""
    _write(tmp_path, "impl.c", "int helper_one(int x) {\n    return x;\n}\n")
    _write(tmp_path, "main.c",
           "int run(int n) {\n"
           '    const char *s = "helper_one(n)";\n'
           "    return 0;\n"
           "}\n")
    _, art = _artifacts(tmp_path)
    assert art["calls"] == []


def test_the_extern_linkage_brace_is_transparent_to_the_depth_walk(tmp_path):
    """An `extern "C" {` brace opens LINKAGE, not scope. Left opaque,
    every declaration in a header wrapped for C++ consumers sits at
    depth 1 and each prototype becomes a false call site.
    revert the fix -- what goes red? Delete the linkage transparency and
    the reverted code returns [("wrapped_decl", 6)] for this header --
    a prototype read as a call -- where this pin expects []."""
    _write(tmp_path, "lb.h",
           "#ifndef LB_H\n#define LB_H\n"
           "#ifdef __cplusplus\n"
           'extern "C" {\n'
           "#endif\n"
           "int wrapped_decl(int x);\n"
           "#ifdef __cplusplus\n"
           "}\n"
           "#endif\n"
           "#endif\n")
    assert _sites(tmp_path, "lb.h") == []


def test_a_stray_closing_brace_clamps_at_zero(tmp_path):
    """Depth never goes negative: a file whose braces do not balance
    must not drive the rest of the scan below zero, where every later
    real site would then read as depth 0 and be dropped.
    revert the fix -- what goes red? Remove the max(0, ...) clamp and
    the reverted code returns [] for this file -- the later real site
    sits at depth -1 + 1 = 0 and is dropped -- where this pin expects
    the site."""
    _write(tmp_path, "u.c",
           "}\n"
           "int run(int n) {\n"
           "    return real_call(n);\n"
           "}\n")
    assert _sites(tmp_path, "u.c") == [("real_call", 3)]


def test_a_spaced_call_is_a_site(tmp_path):
    """Real C style writes `name (args)`, and C code in the wild uses
    that shape, so this lane reads it too.
    revert the fix -- what goes red? Drop the whitespace tolerance from
    _C_CALL_SITE (the shared _CALL_SITE shape) and the reverted code
    returns [("tight_call", 2)] only, where this pin expects both."""
    _write(tmp_path, "w.c",
           "int run(int n) {\n"
           "    tight_call(n);\n"
           "    return spaced_call (n);\n"
           "}\n")
    assert _sites(tmp_path, "w.c") == [("tight_call", 2), ("spaced_call", 3)]


# ===========================================================================
# Self-suppression
# ===========================================================================

def test_a_site_resolving_back_to_its_own_file_is_skipped(tmp_path):
    """The engine's standing law: a call whose definer is the caller
    itself is never an edge.
    revert the fix -- what goes red? Drop the callee_uid == caller_uid
    clause and the reverted code returns [("solo.c","solo.c")], where
    this pin expects no call rows at all."""
    _write(tmp_path, "solo.c",
           "int helper_one(int x) {\n    return x;\n}\n\n"
           "int run(int n) {\n    return helper_one(n);\n}\n")
    _, art = _artifacts(tmp_path)
    assert art["calls"] == []


# ===========================================================================
# THE CROSS-LANGUAGE PINS
# ===========================================================================

def test_a_java_edge_is_byte_identical_whether_or_not_c_defines_the_same_name(
        tmp_path):
    """THE SEPARATE-POOL PIN. Worker.java declares
    method `process`; proc.c defines a C function `process`. The Java
    edge Caller.java -> Worker.java must be BYTE-IDENTICAL with and
    without proc.c in the scan, because C names never enter the shared
    pool and so can never make a Java name ambiguous. A single-language
    corpus structurally cannot exhibit this collision, which is why the
    fixture is mixed.
    revert the fix -- what goes red? Fold C into the shared pool (define
    _SHARED_POOL_LANGS without the namespace facet, or widen
    build_definer_map's gate alone) and the reverted code returns, for
    the with-C scan, {"caller_unit": "Caller.java", "callee_unit":
    "Worker.java", "n_sites": 1, "first_site": 5, "via_symbols":
    ["Worker"]} -- while the without-C scan returns n_sites 2 and
    via_symbols ["Worker", "process"]. The `process` call site is
    silently lost because a C definition made that name ambiguous; the
    edge survives on the constructor tier alone, which is exactly why a
    row-count check would miss this and a byte comparison does not.
    The non-empty assertion is what keeps this from vacuously comparing
    two empty lists."""
    java_pair = {
        "Caller.java": ("package com.example;\n\n"
                        "public class Caller {\n"
                        "    void trigger() {\n"
                        "        Worker w = new Worker();\n"
                        "        w.process();\n"
                        "    }\n}\n"),
        "Worker.java": ("package com.example;\n\n"
                        "public class Worker {\n"
                        "    public void process() {\n"
                        "        System.out.println(\"run\");\n"
                        "    }\n}\n"),
    }
    without = tmp_path / "without_c"
    for rel, text in java_pair.items():
        _write(without, rel, text)
    with_c = tmp_path / "with_c"
    for rel, text in java_pair.items():
        _write(with_c, rel, text)
    _write(with_c, "proc.c", "int process(int value) {\n"
                             "    return value + 1;\n}\n")

    _, art_without = _artifacts(without)
    _, art_with = _artifacts(with_c)
    java_without = [r for r in art_without["calls"]
                    if r["caller_unit"].endswith(".java")]
    java_with = [r for r in art_with["calls"]
                 if r["caller_unit"].endswith(".java")]
    assert java_without != []
    assert java_with == java_without


def test_a_c_call_site_never_binds_a_java_definer(tmp_path):
    """THE PIN FOR THE OTHER HALF-FIX. This is the guard that catches
    widening ONLY build_call_graph's caller loop: C files would then run
    the shared, depth-blind scanner against the JSP/Java pool, and this
    C body's call to a name only Worker.java declares would draw a
    C-to-Java edge no evidence supports.
    revert the fix -- what goes red? Widen the caller-loop gate alone
    (add "c" to the set that loop tests) and the reverted code returns
    [("use.c","Worker.java")], where this pin expects no call rows at
    all. The C pool is checked empty of the Java name too, so the pin
    cannot pass merely because the C lane refused it for a second
    reason."""
    _write(tmp_path, "Worker.java",
           "package com.example;\n\n"
           "public class Worker {\n"
           "    public void describeThing() {\n"
           "        System.out.println(\"run\");\n"
           "    }\n}\n")
    _write(tmp_path, "use.c",
           "int run(int n) {\n    return describeThing(n);\n}\n")
    sym_art, art = _artifacts(tmp_path)
    assert "describeThing" not in edges.build_c_definer_map(sym_art["files"])
    assert _sites(tmp_path, "use.c") == [("describeThing", 2)]
    assert art["calls"] == []


def test_a_java_call_site_never_binds_a_c_definer(tmp_path):
    """The mirror of the pin above: the shared caller loop must not
    reach C definitions either.
    revert the fix -- what goes red? Widen build_definer_map's gate
    alone (add "c" to it) and the reverted code returns
    [("Caller.java","work.c")], where this pin expects no call rows at
    all."""
    _write(tmp_path, "work.c",
           "int computeTotal(int x) {\n    return x;\n}\n")
    _write(tmp_path, "Caller.java",
           "package com.example;\n\n"
           "public class Caller {\n"
           "    void trigger() {\n"
           "        computeTotal(1);\n"
           "    }\n}\n")
    _, art = _artifacts(tmp_path)
    assert art["calls"] == []


# ===========================================================================
# The lane draws real edges
# ===========================================================================

def test_c_to_c_edges_are_drawn_through_the_real_pipeline(tmp_path):
    """The positive direction: no-regression alone cannot tell a working
    lane from one never wired, so the lane must be seen drawing.
    revert the fix -- what goes red? Delete the C caller loop from
    build_call_graph and the reverted code returns [] for this scan,
    where this pin expects both edges."""
    _write(tmp_path, "lib/math_ops.c",
           "int add_two(int x) {\n    return x + 2;\n}\n")
    _write(tmp_path, "lib/text_ops.c",
           "int shout_it(int x) {\n    return x;\n}\n")
    _write(tmp_path, "main.c",
           '#include "lib/math_ops.c"\n\n'
           "int run(int n) {\n"
           "    int v = add_two(n);\n"
           "    return shout_it(v);\n"
           "}\n")
    _, art = _artifacts(tmp_path)
    assert sorted(_calls(art)) == [("main.c", "lib/math_ops.c"),
                                   ("main.c", "lib/text_ops.c")]


# ===========================================================================
# The depth walk's own three steering rules: conditional arms, the linkage
# brace in both layouts, and the continuation marker's source view.
#
# Each of these decides the DEPTH, and the depth is the whole of the site
# rule -- so each of them fails in the same visible way when it is wrong:
# a header of declarations starts "calling" everything it declares, one
# false statement per declaration on a rendered page.
# ===========================================================================

_ARM_SPLIT_HEADER = (
    "#ifndef ARM_H\n"
    "#define ARM_H\n"
    "\n"
    "#ifdef ARM_TRAP\n"
    "struct arm_box {\n"
    "#else\n"
    "struct arm_box {\n"
    "#endif\n"
    "    int w;\n"
    "};\n"
    "\n"
    "int arm_helper(int x);\n"
    "void arm_other(void);\n"
    "\n"
    "#endif\n"
)


def test_prototypes_below_an_arm_split_brace_are_still_at_depth_zero(tmp_path):
    """The conditional's two arms open the SAME brace and one `}` below
    the `#endif` closes it. Counting braces without knowing where an arm
    begins counts that brace twice, so the single close leaves the file
    at depth 1 -- and every declaration after it reads as body text.
    revert the fix -- what goes red? Drop the _c_conditional_depth call
    from c_call_sites (skip a directive line without touching the depth)
    and the reverted code returns [("arm_helper", 12), ("arm_other", 13)]
    for this header, where this pin expects no sites at all."""
    _write(tmp_path, "arm.h", _ARM_SPLIT_HEADER)
    assert _sites(tmp_path, "arm.h") == []


def test_a_call_below_an_arm_split_brace_is_still_a_site(tmp_path):
    """The other direction of the same rule, asserted as an EXACT list so
    that it catches the walk drifting either way. Under the same
    arm-split conditional, one real body call must be the only site this
    file yields: the two definition heads above it must not become sites,
    and the body call itself must not be lost.
    revert the fix -- what goes red? Drop the _c_conditional_depth call
    from c_call_sites and the reverted code returns [("arm_open", 4),
    ("arm_run", 9), ("arm_helper", 10)] -- both definition heads read at
    depth >= 1 once the arms have each counted the same brace -- where
    this pin expects the body call alone. Raise the site threshold from
    `at[m.start()] < 1` to `< 2` instead and the reverted code returns []
    on the same fixture, the other direction. Both measured."""
    _write(tmp_path, "arm.c",
           "#ifdef ARM_TRAP\n"
           "static void arm_open(void) {\n"
           "#else\n"
           "static void arm_open(void) {\n"
           "#endif\n"
           "    return;\n"
           "}\n"
           "\n"
           "void arm_run(void) {\n"
           "    arm_helper(2);\n"
           "}\n")
    assert _sites(tmp_path, "arm.c") == [("arm_helper", 10)]


_LINKAGE_NEXT_LINE_HEADER = (
    "#ifdef __cplusplus\n"
    "extern \"C\"\n"
    "{\n"
    "#endif\n"
    "\n"
    "int lk_helper(int x);\n"
    "\n"
    "#ifdef __cplusplus\n"
    "}\n"
    "#endif\n"
)

_LINKAGE_SAME_LINE_HEADER = _LINKAGE_NEXT_LINE_HEADER.replace(
    "extern \"C\"\n{\n", "extern \"C\" {\n")


def test_a_linkage_brace_is_transparent_in_both_layouts(tmp_path):
    """`extern "C"` and its brace are one declaration whichever line the
    brace is written on. The layout a per-line pattern misses puts the
    whole header at depth 1, where its prototypes read as executed calls.
    Both layouts are asserted by one body because the same-line case is
    unmoved by the revert below -- so a pin that wrote the linkage on
    one line only would stay green with the defect in place.
    revert the fix -- what goes red? Match the linkage on the current
    line only (drop the prev_code_line half of c_linkage_transparent) and
    the reverted code returns [("lk_helper", 6)] for the next-line
    layout, where this pin expects no sites for either."""
    _write(tmp_path, "next_line.h", _LINKAGE_NEXT_LINE_HEADER)
    _write(tmp_path, "same_line.h", _LINKAGE_SAME_LINE_HEADER)
    assert _sites(tmp_path, "next_line.h") == []
    assert _sites(tmp_path, "same_line.h") == []


def test_an_ordinary_brace_on_its_own_line_still_opens_a_scope(tmp_path):
    """The other side of that rule: only a linkage HEAD licenses the
    transparency, so a body brace written on its own line still opens a
    scope and what sits inside it is still read as a call site.
    revert the fix -- what goes red? License the transparency from ANY
    preceding line (make _C_LINKAGE_HEAD_RX an empty pattern, which
    matches every line including a blank one) and the reverted code
    returns [] for this file -- the call reads at depth 0 -- where this
    pin expects the body call."""
    _write(tmp_path, "body.c",
           "void plain_run(void)\n"
           "{\n"
           "    plain_helper(1);\n"
           "}\n")
    assert _sites(tmp_path, "body.c") == [("plain_helper", 3)]


def test_the_continuation_marker_is_read_off_the_raw_line(tmp_path):
    """Line splicing happens before comments are removed, so a comment
    ending in a backslash swallows the line below it -- that line is
    comment text and holds no call. The marker has to be read off the RAW
    text: the blanked view this scan reads sites from has already erased
    the backslash along with the comment carrying it.
    revert the fix -- what goes red? Read the marker off `lines` (the
    blanked view) instead of `raw_lines` in c_call_sites and the reverted
    code returns [("swallowed_call", 3)], where this pin expects the
    real site alone."""
    _write(tmp_path, "tail.c",
           "void tail_run(void) {\n"
           "    // a note whose last character is a backslash \\\n"
           "    swallowed_call(1);\n"
           "    real_call(2);\n"
           "}\n")
    assert _sites(tmp_path, "tail.c") == [("real_call", 4)]
