"""THE GO CALL LANE -- what a literal in-repo statement licenses, what is held, and why.

The Go analogue of test_edges_c_calls.py and test_edges_ruby_calls.py, built on top of the
Go import lane (test_edges_go_imports.py): a qualified call's package alias is resolved by
the SAME go.mod module-path licensing the import lane draws edges with, read by the same
import reader, never by name-matching alone.

THE DESIGN THIS FILE PINS, stated once so every test below can cite it by name instead of
repeating it:
  `pkg.Foo()`   licensed by the CALLING FILE'S OWN import block (an in-module import binds
                a directory; a qualified call inherits that binding).
  `foo()`       licensed by the PACKAGE -- a bare call reaches a name defined in its own
                file's package and, for an exported name, in an in-module package the file
                dot-imports; never a same-named function in any other package.
  `x.Method()`  HELD. The receiver `x`'s type is not written at the call site, and this scan
                never evaluates an expression to infer one -- guessing would be exactly the
                name-matching the two rules above refuse.
  `f()` where the caller's own function binds `f` -- HELD as shadowed: the call reaches
                that local value, never a package function.

Every held class is counted AND explained -- an external qualifier, a receiver, a shadowed
name, a qualified call in a scan with no module directive, a file kept past a build
constraint nobody can read -- each a different fact about what the scan cannot see, so each
has its own counter and its own sentence. Files no build compiles take no part: those the go
tool ignores and those whose build constraint can never hold.

THE PAIR CONTRACT, read off the producer rather than assumed by symmetry with the include
lane: a calls row is {"caller_unit", "callee_unit", "n_sites", "first_site", "via_symbols",
"sites_by_symbol"} under art["calls"] -- different field names from an includes row, and
one row per (caller, callee) PAIR, not one per call site (repeat calls between the same
two files fold into a single row and raise n_sites).

THE HARNESS follows test_edges_c_calls.py and test_edges_go_imports.py: real text written to
the test's own tmp_path and read back off disk, through the real pipeline
(build_inventory -> build_symbols_artifact -> build_edges_artifact) or, for a single
mechanism, through the lower-level reader directly -- never a hand-built row dict, never a
hand-blanked string.

THE POOL IS KEYED BY PACKAGE, the way Go defines one: the files of one directory that share
one package clause. A directory may hold two packages -- `package x` and its external test
package `package x_test` -- and their same-named functions never collide. A qualified call's
license is the licensed directory's importable package (never an external test package or a
main package). Every test below drives the published artifact, never the pool's internal shape.

`go_call_blind_sentences(coverage) -> [BlindSentence, ...]` reads one coverage cell per held
cause, each with its own `..._SENTENCE_PREFIX` -- one sentence per cause, present only when
its own cause is non-zero, on `rb_call_blind_sentences`'s own shape: a shipped sentence and a
machine-readable count read the identical cell, so the two can never disagree.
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
    """Real text off disk, through the real code-scanning blanker -- the same view
    production hands the reader, never a hand-blanked string."""
    raw = (root / uid).read_text(encoding="utf-8")
    blanked = sym.blank_for_ext(Path(uid).suffix.lower(), raw)
    return edges.go_call_sites(blanked)


def _artifacts(root: Path):
    """The real pipeline: an inventory pass, a symbols pass, then an edges pass -- the
    same three calls build_edges_artifact's own callers make, so a calls row here is the
    one the shipped artifact would publish, never a shortcut around it."""
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    sym_art = sym.build_symbols_artifact(root, inv["manifest"], cfg)
    return sym_art, edges.build_edges_artifact(root, sym_art, cfg)


def _calls(art, caller=None):
    return [(r["caller_unit"], r["callee_unit"]) for r in art["calls"]
            if caller is None or r["caller_unit"] == caller]


_GO_MOD = "module example.test/golden\n\ngo 1.21\n"


# ===========================================================================
# The derived gate -- the call-lane set is derived from Go's LangSpec flag, and
# these pins read the flag and the set alone, never a reader.
# ===========================================================================

def test_go_joins_the_call_lane_only_at_the_flip():
    """`_CALL_LANGS` is derived from every LangSpec's own `call_lane` flag, so this
    assertion reaches no reader at all -- it fails or passes on the flag alone. Asserted
    as the POSITIVE claim (go belongs in the set) rather than the negative (go is absent),
    because the positive is the only form that reds if call_lane is ever reverted to
    False -- the negative stays true whether the lane is on or off, so it could never
    catch that regression."""
    assert "go" in edges._CALL_LANGS
    assert langs.LANGS_BY_TAG["go"].call_lane is True
    assert langs.LANGS_BY_TAG["go"].include_lane is True


def test_go_never_joins_the_shared_jsp_java_pool():
    """The CONTROL every other test in this file is checked against. Go is
    namespace=False, so it can never enter `_SHARED_POOL_LANGS` (call_lane AND namespace)
    whether or not call_lane is flipped -- it stays green regardless of the call lane's
    state, because it can only fail by Go's own LangSpec moving, never by a reader
    arriving. A red here means Go joined the shared pool, which would let a Go definition
    delete a Java or JSP edge by making that name ambiguous -- the one outcome this test
    exists to refuse."""
    assert "go" not in edges._SHARED_POOL_LANGS
    assert langs.LANGS_BY_TAG["go"].namespace is False


# ===========================================================================
# The call reader -- go_call_sites and build_go_definer_map resolve each call
# site to its licensed definer: the caller's own import block, the shared
# package directory, or held when the receiver's type cannot be known.
# ===========================================================================

def test_a_qualified_call_bound_by_the_callers_own_import_block_draws_one_row(tmp_path):
    """`pkg.Foo()` is licensed the same way the import lane already licenses
    `import "example.test/golden/pkgb"` -- the calling file's own import block names the
    directory, so the call needs no separate guess."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "pkgb/lib.go",
           "package pkgb\n\nfunc Helper() int {\n\treturn 1\n}\n")
    _write(tmp_path, "main.go",
           'package main\n\nimport "example.test/golden/pkgb"\n\n'
           "func run() int {\n\treturn pkgb.Helper()\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "main.go") == [("main.go", "pkgb/lib.go")]
    row = art["calls"][0]
    assert row["n_sites"] == 1
    assert row["via_symbols"] == ["Helper"]


def test_a_qualified_call_on_an_external_package_is_held_with_its_own_reason(tmp_path):
    """`fmt.Println(...)` qualifies with a package the module line does not declare --
    the standard library, exactly the class the import lane already calls
    GO_IMPORT_EXTERNAL_HELD. The call arm holds it the same way, under its own name,
    never silently dropped."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "main.go",
           'package main\n\nimport "fmt"\n\n'
           'func run() {\n\tfmt.Println("hi")\n}\n')
    _, art = _artifacts(tmp_path)
    assert art["calls"] == []
    assert art["coverage"].get(edges.GO_CALL_EXTERNAL_HELD, 0) == 1


def test_a_qualified_call_on_a_receiver_variable_is_held_the_designs_own_ceiling(tmp_path):
    """The lane's stated ceiling: `w.Method()` qualifies with a LOCAL VARIABLE, not a
    package alias, and this scan never infers a variable's type from its declaration --
    guessing here would be exactly the name-matching the whole design refuses. Held,
    counted, and explained, never silently dropped."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "main.go",
           "package main\n\n"
           "type Widget struct{}\n\n"
           "func (wid Widget) Method() int {\n\treturn 1\n}\n\n"
           "func run() int {\n\tw := Widget{}\n\treturn w.Method()\n}\n")
    _, art = _artifacts(tmp_path)
    assert art["calls"] == []
    assert art["coverage"].get(edges.GO_CALL_RECEIVER_HELD, 0) == 1


def test_a_bare_call_in_the_same_package_directory_draws_one_row(tmp_path):
    """`SamePkgFunc()` is bare, and its definer sits in ANOTHER FILE of the SAME package
    directory -- a Go package spans every file in one directory, so this is
    position-licensed exactly like a same-file call, never a guess."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "main.go",
           "package main\n\nfunc run() int {\n\treturn SamePkgFunc()\n}\n")
    _write(tmp_path, "helper.go",
           "package main\n\nfunc SamePkgFunc() int {\n\treturn 2\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "main.go") == [("main.go", "helper.go")]


def test_a_bare_call_naming_a_func_in_another_package_draws_nothing(tmp_path):
    """THE PACKAGE BOUNDARY A CORPUS-WIDE NAME MATCH IGNORES. `UnreachableFunc()` is bare
    and matches a function defined in a DIFFERENT directory's package, one this file never
    imports -- real Go would refuse to compile this, and the scan must refuse to draw it
    for the identical reason: a bare call's whole license is its own directory, and this
    name's only definer lives outside it. A corpus-wide name match that ignores the
    boundary draws an edge no evidence supports.

    A LEGITIMATE same-package bare call sits beside the illegitimate one on purpose: an
    empty `art["calls"]` proves nothing by itself, since it is also what "the lane never
    ran" looks like -- asserting the exact list, with one real row present and the
    cross-package name absent from it, is the only form that cannot pass vacuously."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "main.go",
           "package main\n\nfunc run() int {\n"
           "\treturn SamePkgHelper() + UnreachableFunc()\n}\n")
    _write(tmp_path, "helper.go",
           "package main\n\nfunc SamePkgHelper() int {\n\treturn 2\n}\n")
    _write(tmp_path, "otherpkg/lib.go",
           "package otherpkg\n\nfunc UnreachableFunc() int {\n\treturn 3\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "main.go") == [("main.go", "helper.go")]


def test_a_call_shaped_token_in_a_comment_or_string_is_not_a_call_site(tmp_path):
    """Pins the engine's own blanked view rather than a hand-rolled one -- a grep that
    skips blanking would pass this test for the wrong reason; production always reads
    the string-AND-comment blanked text, so a name written inside either can never
    match."""
    _write(tmp_path, "c.go",
           "package main\n\n"
           "func run() {\n"
           '\t// not a real call: FakeCallOne()\n'
           '\ts := "FakeCallTwo()"\n'
           "\t_ = s\n"
           "}\n")
    assert _sites(tmp_path, "c.go") == []


def test_a_function_definition_is_not_a_call_site(tmp_path):
    """A `func Name(...) {` head declares, never calls, and the site scanner must never
    read a definition head as a use of its own name."""
    _write(tmp_path, "d.go", "package main\n\nfunc DefinedNotCalled() int {\n\treturn 0\n}\n")
    assert _sites(tmp_path, "d.go") == []


def test_a_type_conversion_or_builtin_is_not_a_call_site(tmp_path):
    """`int64(x)` and `len(x)` are call-shaped text with no user-defined func behind them;
    the lane must not manufacture a phantom callee for either. Neither name needs
    special-casing in go_call_sites -- both simply resolve to no definer anywhere in the
    scan, and the caller loop drops them the same way an unknown name always drops.

    The tuple is the uniform three-element form this module's own docstring declares,
    qualifier None for a bare call, and the line is 1-based from the START OF THE FILE,
    which is what `first_site` has to mean for an editor or a page to use it."""
    _write(tmp_path, "t.go",
           "package main\n\nfunc run() int64 {\n"
           "\tx := []int{1, 2, 3}\n"
           "\tn := len(x)\n"
           "\treturn int64(n)\n}\n")
    assert _sites(tmp_path, "t.go") == [(None, "len", 5), (None, "int64", 6)]


def test_a_func_literal_head_is_not_a_bare_call(tmp_path):
    """`f := func() {` opens an anonymous function VALUE; the word `func` immediately
    before the paren is the tell that distinguishes it from a real call, and the site
    scanner must refuse that shape by construction rather than by resolution (a phantom
    name "func" must never even reach the definer lookup).

    Same two conventions as the conversion item above: the uniform three-element tuple with
    a None qualifier, and a 1-based line counted from the start of the file."""
    _write(tmp_path, "l.go",
           "package main\n\nfunc run() {\n"
           "\tf := func() {\n\t\treturn\n\t}\n\tf()\n}\n")
    assert _sites(tmp_path, "l.go") == [(None, "f", 7)]


def test_a_name_two_go_files_define_is_dropped_never_guessed(tmp_path):
    """The ambiguity law C and Ruby both run on. Two files in the SAME package directory
    both defining `Shared` is a real Go corpus shape -- platform-gated build variants
    (`_linux.go` / `_windows.go`) are the common case, and a text scanner sees both
    regardless of build tags. A name two files define binds at neither call site; the
    collision is listed under go with both definers, and the ambiguity fact still reaches
    the shared disclosure set."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "pkgb/lib_a.go",
           "package pkgb\n\nfunc Shared() int {\n\treturn 1\n}\n")
    _write(tmp_path, "pkgb/lib_b.go",
           "package pkgb\n\nfunc Shared() int {\n\treturn 2\n}\n")
    _write(tmp_path, "main.go",
           'package main\n\nimport "example.test/golden/pkgb"\n\n'
           "func run() int {\n\treturn pkgb.Shared()\n}\n")
    _, art = _artifacts(tmp_path)
    assert art["coverage"]["ambiguous_names_by_lang"]["go"] == {"Shared": 2}
    assert _calls(art, "main.go") == []
    assert "Shared" in art["coverage"]["ambiguous_sample"]


def test_a_call_resolving_back_to_its_own_file_is_skipped(tmp_path):
    """The self-edge law every other lane runs on: a call whose only definer is the
    caller itself is never an edge -- a file does not reference itself in the inbound
    count.

    A LEGITIMATE cross-file call sits beside the self-referential one on purpose, for the
    same reason the package-boundary test above carries one: `solo.go` producing no row is
    also what "the lane never ran" looks like, so this test needs its own proof that the
    lane ran before its own absence claim means anything."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "solo.go",
           "package main\n\n"
           "func helperOne() int {\n\treturn 1\n}\n\n"
           "func run() int {\n\treturn helperOne()\n}\n")
    _write(tmp_path, "caller.go",
           "package main\n\nfunc trigger() int {\n\treturn helperTwo()\n}\n")
    _write(tmp_path, "helper2.go",
           "package main\n\nfunc helperTwo() int {\n\treturn 4\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "caller.go") == [("caller.go", "helper2.go")]
    assert _calls(art, "solo.go") == []


# ===========================================================================
# The held counters and their sentences -- a counter that is incremented but never
# read or published is the same as no counter at all.
# ===========================================================================

def test_each_held_cause_is_counted_into_the_shared_coverage_dict(tmp_path):
    """The external and receiver held classes each count into the call lanes' shared
    drop counters, which the coverage block publishes for every language whose files
    the scan holds, a zero included -- the same carrier the Python and JavaScript
    lanes count their refusals into, never a second dict."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "main.go",
           'package main\n\nimport "fmt"\n\n'
           'func run() {\n\tfmt.Println("a")\n\tfmt.Println("b")\n}\n')
    _, art = _artifacts(tmp_path)
    assert art["coverage"].get(edges.GO_CALL_EXTERNAL_HELD, 0) == 2
    assert art["coverage"].get(edges.GO_CALL_RECEIVER_HELD, 0) == 0


def test_the_held_counters_reach_the_published_artifact_with_their_companion_at_zero(
        tmp_path):
    """A counter that is incremented but never read by anything is published to nobody,
    exactly as useless as no counter at all. This pin asserts PRESENCE on the artifact's
    own top-level coverage dict, with the companion cause present and at zero rather than
    absent -- an absent key and a zero-valued key are different claims, and only the
    second is a measurement."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "main.go",
           'package main\n\nimport "fmt"\n\n'
           'func run() {\n\tfmt.Println("a")\n}\n')
    _, art = _artifacts(tmp_path)
    assert edges.GO_CALL_EXTERNAL_HELD in art["coverage"]
    assert art["coverage"][edges.GO_CALL_EXTERNAL_HELD] == 1
    assert edges.GO_CALL_RECEIVER_HELD in art["coverage"]
    assert art["coverage"][edges.GO_CALL_RECEIVER_HELD] == 0


def test_each_held_cause_ships_a_sentence_reading_the_same_cell_the_artifact_publishes(
        tmp_path):
    """On `rb_call_blind_sentences`'s own shape: the external and the receiver cause each
    ship their OWN sentence, present only when that cause is non-zero, and both read the
    identical coverage cell the artifact publishes rather than a private copy of the
    number -- a shipped sentence and a machine-readable count must never be able to
    disagree."""
    coverage = {edges.GO_CALL_EXTERNAL_HELD: 3, edges.GO_CALL_RECEIVER_HELD: 5}
    sentences = edges.go_call_blind_sentences(coverage)
    assert len(sentences) == 2
    assert sentences[0].startswith(edges.GO_CALL_EXTERNAL_HELD_SENTENCE_PREFIX)
    assert "3" in sentences[0]
    assert sentences[1].startswith(edges.GO_CALL_RECEIVER_HELD_SENTENCE_PREFIX)
    assert "5" in sentences[1]
    assert sentences[0].langs == frozenset({"go"})
    assert sentences[1].langs == frozenset({"go"})

    # the companion-at-zero half: a cause absent from coverage renders nothing, the
    # same "present only when non-zero" law rb_call_blind_sentences already carries.
    only_external = edges.go_call_blind_sentences(
        {edges.GO_CALL_EXTERNAL_HELD: 1, edges.GO_CALL_RECEIVER_HELD: 0})
    assert len(only_external) == 1
    assert only_external[0].startswith(edges.GO_CALL_EXTERNAL_HELD_SENTENCE_PREFIX)


# ===========================================================================
# THE BACKSTOP -- a Go call edge survives the whole pipeline, field names taken
# from the producer's own materialisation, never assumed from the include row.
# ===========================================================================

def test_a_go_call_edge_survives_the_whole_pipeline_with_the_producers_own_field_names(
        tmp_path):
    """THE BACKSTOP. Drafted from build_call_graph's own materialisation, never from the
    include lane's row shape (a calls row's field names are
    caller_unit/callee_unit/n_sites/first_site/via_symbols -- nothing is shared with an
    includes row but the shape of a dict, and a backstop copied from the wrong producer
    would read None off both fields and miss silently)."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "pkgb/lib.go",
           "package pkgb\n\nfunc Helper() int {\n\treturn 1\n}\n")
    _write(tmp_path, "main.go",
           'package main\n\nimport "example.test/golden/pkgb"\n\n'
           "func run() int {\n\treturn pkgb.Helper()\n}\n")
    _, art = _artifacts(tmp_path)
    go_rows = [r for r in art["calls"] if r["caller_unit"] == "main.go"]
    assert go_rows != [], "no Go row reached art['calls'] -- the backstop this test exists to prove"
    row = go_rows[0]
    assert row["caller_unit"] == "main.go"
    assert row["callee_unit"] == "pkgb/lib.go"
    assert row["n_sites"] == 1
    assert row["first_site"] == 6
    assert row["via_symbols"] == ["Helper"]


# ===========================================================================
# What every call lane publishes, and Go publishes too: the kinds its calls
# resolve to, a per-name split of each row's sites, its drop counts whenever
# its files are scanned, its own collisions under its own tag, and the one
# name-length floor the coverage block states for every lane.
# ===========================================================================

def _lib_and_caller(root: Path, lib_body: str, caller_body: str) -> None:
    """A module with one library package and one calling file that imports it."""
    _write(root, "go.mod", _GO_MOD)
    _write(root, "pkgb/lib.go", "package pkgb\n\n" + lib_body)
    _write(root, "main.go",
           'package main\n\nimport "example.test/golden/pkgb"\n\n' + caller_body)


def test_go_calls_resolve_only_to_top_level_functions():
    """A method needs its receiver's type, which no call site writes, so the
    only Go symbol kind a call can resolve to is a top-level function."""
    assert edges.CALL_TARGET_KINDS["go"] == frozenset({"function"})


def test_a_go_scan_names_the_kinds_its_calls_resolve_to(tmp_path):
    """coverage.call_target_kinds carries Go's entry whenever Go files are
    scanned, read from the same declaration the Go pool filters by."""
    _lib_and_caller(tmp_path, "func Helper() int {\n\treturn 1\n}\n",
                    "func run() int {\n\treturn pkgb.Helper()\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "main.go") == [("main.go", "pkgb/lib.go")]
    assert art["coverage"]["call_target_kinds"]["go"] == ["function"]


def test_a_go_call_row_splits_its_sites_by_the_name_each_site_called(tmp_path):
    """Three calls into one file, two to Helper and one to Other, fold into
    one row whose sites_by_symbol keeps each name's own count."""
    _lib_and_caller(
        tmp_path,
        "func Helper() int {\n\treturn 1\n}\n\nfunc Other() int {\n\treturn 2\n}\n",
        "func run() int {\n\treturn pkgb.Helper() + pkgb.Helper() + pkgb.Other()\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "main.go") == [("main.go", "pkgb/lib.go")]
    row = art["calls"][0]
    assert row["n_sites"] == 3
    assert row["sites_by_symbol"] == {"Helper": 2, "Other": 1}


def test_both_go_held_counts_are_published_whenever_go_files_are_scanned(tmp_path):
    """A scan holding Go files publishes both held counts even when neither
    cause occurred: a zero is a measurement, an absent key is not. The scan
    draws one real row, so the zeros are counted over a lane that ran."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "a.go", "package main\n\nfunc run() int {\n\treturn Compute()\n}\n")
    _write(tmp_path, "b.go", "package main\n\nfunc Compute() int {\n\treturn 1\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "a.go") == [("a.go", "b.go")]
    assert art["coverage"][edges.GO_CALL_EXTERNAL_HELD] == 0
    assert art["coverage"][edges.GO_CALL_RECEIVER_HELD] == 0


def test_a_go_collision_is_listed_under_go_with_its_definer_count(tmp_path):
    """Two files of one package defining Shared is a collision in Go's pool:
    it is listed under the go tag with its two definers, and every name the
    coverage block counts as ambiguous appears in some language's list."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "pkgb/lib_a.go", "package pkgb\n\nfunc Shared() int {\n\treturn 1\n}\n")
    _write(tmp_path, "pkgb/lib_b.go", "package pkgb\n\nfunc Shared() int {\n\treturn 2\n}\n")
    _write(tmp_path, "main.go",
           'package main\n\nimport "example.test/golden/pkgb"\n\n'
           "func run() int {\n\treturn pkgb.Shared()\n}\n")
    _, art = _artifacts(tmp_path)
    by_lang = art["coverage"]["ambiguous_names_by_lang"]
    assert by_lang["go"] == {"Shared": 2}
    pooled = {name for names in by_lang.values() for name in names}
    assert len(pooled) == art["coverage"]["ambiguous_names"]


def test_a_go_scan_without_a_collision_lists_an_empty_go_pool(tmp_path):
    """A Go scan whose pool holds no collision still lists the go tag, with
    no names: the language was checked and nothing collided."""
    _lib_and_caller(tmp_path, "func Helper() int {\n\treturn 1\n}\n",
                    "func run() int {\n\treturn pkgb.Helper()\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "main.go") == [("main.go", "pkgb/lib.go")]
    assert art["coverage"]["ambiguous_names_by_lang"]["go"] == {}


def test_a_go_name_shorter_than_the_call_name_floor_is_never_traced(tmp_path):
    """coverage.call_name_min_length states the shortest name every lane
    traces. A licensed call to New, one character under that floor, draws
    nothing while the call to Helper beside it draws; and Run, defined by
    two files of one package, is never reported as a collision, because a
    name the lane does not trace has no collision to report."""
    bound = edges.MIN_CALL_NAME_LEN
    assert len("New") < bound <= len("Helper")
    _lib_and_caller(
        tmp_path,
        "func Helper() int {\n\treturn 1\n}\n\nfunc New() int {\n\treturn 2\n}\n",
        "func run() int {\n\treturn pkgb.Helper() + pkgb.New()\n}\n")
    _write(tmp_path, "pkgb/run_a.go", "package pkgb\n\nfunc Run() int {\n\treturn 3\n}\n")
    _write(tmp_path, "pkgb/run_b.go", "package pkgb\n\nfunc Run() int {\n\treturn 4\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "main.go") == [("main.go", "pkgb/lib.go")]
    assert art["calls"][0]["via_symbols"] == ["Helper"]
    assert art["coverage"]["call_name_min_length"] == bound
    assert "Run" not in art["coverage"]["ambiguous_names_by_lang"]["go"]


# ===========================================================================
# A method called at the end of a chain, and the sentences a scan publishes.
# ===========================================================================

def test_a_call_on_a_chained_receiver_is_counted_as_receiver_held(tmp_path):
    """`c.Request.Header.Get(...)` calls a method on a field of a variable, and
    `build().Start()` calls one on a returned value: neither writes the type its
    receiver holds, so each is a held receiver call, counted with the others. The
    bare call to build beside them still draws its row."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "helper.go",
           "package main\n\ntype Engine struct{}\n\n"
           "func (e *Engine) Start() {}\n\n"
           "func build() *Engine {\n\treturn &Engine{}\n}\n")
    _write(tmp_path, "main.go",
           "package main\n\nfunc run(c Ctx) {\n"
           '\tc.Request.Header.Get("x")\n'
           "\tbuild().Start()\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "main.go") == [("main.go", "helper.go")]
    assert art["coverage"][edges.GO_CALL_RECEIVER_HELD] == 2


def test_a_method_called_on_the_line_after_its_dot_is_never_a_bare_call(tmp_path):
    """Go's chained style ends a line with the dot and writes the next method on
    the following line. Start, written that way, is a method of whatever Launch
    returned, so it is a held receiver call -- never a bare call to the top-level
    Start that helper.go also defines, which would be an edge the code does not
    have. The bare call to Compute draws its row."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "helper.go",
           "package main\n\ntype Engine struct{}\n\n"
           "func (e *Engine) Launch() *Engine {\n\treturn e\n}\n\n"
           "func (e *Engine) Start() *Engine {\n\treturn e\n}\n\n"
           "func Start() int {\n\treturn 1\n}\n")
    _write(tmp_path, "other.go",
           "package main\n\nfunc Compute() int {\n\treturn 2\n}\n")
    _write(tmp_path, "main.go",
           "package main\n\nfunc run(e *Engine) int {\n"
           "\te.\n\t\tLaunch().\n\t\tStart()\n"
           "\treturn Compute()\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "main.go") == [("main.go", "other.go")]
    assert art["coverage"][edges.GO_CALL_RECEIVER_HELD] == 2


def test_package_initialisers_are_never_call_targets_or_collisions(tmp_path):
    """Go lets a package declare any number of init functions and lets no code
    refer to them, so two files each declaring init is not a collision and init
    is never a definer. Compute, defined once, still draws its row."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "a.go", "package main\n\nfunc init() {}\n\n"
                             "func run() int {\n\treturn Compute()\n}\n")
    _write(tmp_path, "b.go", "package main\n\nfunc init() {}\n\n"
                             "func Compute() int {\n\treturn 1\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "a.go") == [("a.go", "b.go")]
    assert "init" not in art["coverage"]["ambiguous_names_by_lang"]["go"]


def test_an_external_test_package_is_its_own_package_in_a_shared_directory(tmp_path):
    """lib/ holds package lib and its external test package lib_test. Each declares
    setup and Exported, which is legal because they are two packages. So neither name
    collides: lib's own bare call reaches lib's setup, the test package's bare call
    reaches the test package's setup, and the qualified call from main reaches
    Exported in package lib, the one an import can name."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "lib/lib.go",
           "package lib\n\nfunc Exported() int {\n\treturn 1\n}\n\n"
           "func setup() int {\n\treturn 2\n}\n")
    _write(tmp_path, "lib/caller.go",
           "package lib\n\nfunc Run() int {\n\treturn setup()\n}\n")
    _write(tmp_path, "lib/ext_a_test.go",
           "package lib_test\n\nfunc setup() int {\n\treturn 3\n}\n\n"
           "func Exported() int {\n\treturn 4\n}\n")
    _write(tmp_path, "lib/ext_b_test.go",
           "package lib_test\n\nfunc check() int {\n\treturn setup()\n}\n")
    _write(tmp_path, "main.go",
           'package main\n\nimport "example.test/golden/lib"\n\n'
           "func run() int {\n\treturn lib.Exported()\n}\n")
    _, art = _artifacts(tmp_path)
    assert sorted(_calls(art)) == [("lib/caller.go", "lib/lib.go"),
                                   ("lib/ext_b_test.go", "lib/ext_a_test.go"),
                                   ("main.go", "lib/lib.go")]
    assert art["coverage"]["ambiguous_names_by_lang"]["go"] == {}


def test_each_held_causes_sentence_reaches_the_published_artifact(tmp_path):
    """A scan that held an external call and a receiver call publishes each
    cause's sentence once among the coverage block's blind sentences, beside the
    counts the sentences cite."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "main.go",
           'package main\n\nimport "fmt"\n\n'
           "type Widget struct{}\n\n"
           "func (wid Widget) Method() int {\n\treturn 1\n}\n\n"
           'func run() int {\n\tfmt.Println("hi")\n'
           "\tw := Widget{}\n\treturn w.Method()\n}\n")
    _, art = _artifacts(tmp_path)
    blind = art["coverage"]["blind"]
    for prefix in (edges.GO_CALL_EXTERNAL_HELD_SENTENCE_PREFIX,
                   edges.GO_CALL_RECEIVER_HELD_SENTENCE_PREFIX):
        assert sum(1 for sentence in blind if sentence.startswith(prefix)) == 1, prefix


# ===========================================================================
# Text that is not code: a raw string's body. A Go raw string is a string, so
# a call-shaped token or an import-shaped line inside one is neither a call nor
# an import.
# ===========================================================================

_VALIDATE = "package a\n\nfunc validate(x int) error {\n\treturn nil\n}\n"
_COMPUTE = "package a\n\nfunc compute() int {\n\treturn 1\n}\n"


def test_a_call_shaped_token_inside_a_raw_string_is_not_a_call_site(tmp_path):
    """`validate(x)` written inside a backtick string is text, so it draws no edge
    to the validate function the package defines. The call to compute beside it
    draws its row, which proves the lane ran."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "a/val.go", _VALIDATE)
    _write(tmp_path, "a/ctrl.go", _COMPUTE)
    _write(tmp_path, "a/q.go",
           "package a\n\nconst query = `\nSELECT validate(x) FROM t\n`\n\n"
           "func run() int {\n\treturn compute()\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "a/q.go") == [("a/q.go", "a/ctrl.go")]


def test_an_import_shaped_line_inside_a_raw_string_binds_no_alias(tmp_path):
    """A code template held in a raw string may spell an import block. It imports
    nothing, so `lib` stays what the file really declares it to be -- a package-level
    variable -- and `lib.Helper()` is a held receiver call, never an edge into the
    lib package the template names."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "lib/lib.go", "package lib\n\nfunc Helper() int {\n\treturn 1\n}\n")
    _write(tmp_path, "main.go",
           'package main\n\nimport "fmt"\n\n'
           "const tmpl = `\nimport (\n\tlib \"example.test/golden/lib\"\n)\n`\n\n"
           "type T struct{}\n\nfunc (t *T) Helper() int {\n\treturn 2\n}\n\n"
           "var lib = &T{}\n\n"
           "func run() int {\n\tfmt.Println(tmpl)\n\treturn lib.Helper()\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "main.go") == []
    assert art["coverage"][edges.GO_CALL_RECEIVER_HELD] == 1


# ===========================================================================
# What a function binds. A name a function binds -- a parameter, a `:=` local,
# a `var`, a closure -- is that function's own. A `:=`, `var`, `const` or local
# `type` name binds from the end of its statement (a `;` ends a statement too),
# and a `range` clause's or a type switch's names bind from the brace that
# opens their body. So a bare call to it is never a call to the package
# function of the same name, and a qualifier spelled like an import is a
# variable there.
# ===========================================================================

def test_a_bare_call_to_a_parameter_is_never_an_edge(tmp_path):
    """`validate` is Check's parameter, a function value, so `validate(1)` calls
    whatever the caller passed in -- never the package's validate. The refusal is
    counted; the call to compute in the same body draws its row."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "a/val.go", _VALIDATE)
    _write(tmp_path, "a/ctrl.go", _COMPUTE)
    _write(tmp_path, "a/use.go",
           "package a\n\nfunc Check(validate func(int) error) error {\n"
           "\t_ = compute()\n\treturn validate(1)\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "a/use.go") == [("a/use.go", "a/ctrl.go")]
    assert art["coverage"][edges.GO_CALL_SHADOWED] == 1


def test_a_bare_call_to_a_local_closure_is_never_an_edge(tmp_path):
    """`cleanup := func() {}` binds a local closure, so the deferred `cleanup()` on the
    next line runs that closure, never the package's cleanup function."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "a/val.go", "package a\n\nfunc cleanup() {}\n")
    _write(tmp_path, "a/ctrl.go", _COMPUTE)
    _write(tmp_path, "a/use.go",
           "package a\n\nfunc Run() int {\n\tcleanup := func() {}\n"
           "\tdefer cleanup()\n\treturn compute()\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "a/use.go") == [("a/use.go", "a/ctrl.go")]
    assert art["coverage"][edges.GO_CALL_SHADOWED] == 1


def test_a_local_binds_after_its_line_and_only_in_its_own_function(tmp_path):
    """Second binds a local `check` and calls it: that one site is refused. First,
    before it, and Third, after it, bind nothing and call the package's check, so
    the row keeps exactly their two sites."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "a/check.go",
           "package a\n\nfunc check(n int) bool {\n\treturn n > 0\n}\n")
    _write(tmp_path, "a/use.go",
           "package a\n\n"
           "func First() bool {\n\treturn check(1)\n}\n\n"
           "func Second() bool {\n\tcheck := func(n int) bool { return false }\n"
           "\treturn check(2)\n}\n\n"
           "func Third() bool {\n\treturn check(3)\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "a/use.go") == [("a/use.go", "a/check.go")]
    assert art["calls"][0]["n_sites"] == 2
    assert art["coverage"][edges.GO_CALL_SHADOWED] == 1


def test_a_parameter_named_like_an_import_is_a_receiver(tmp_path):
    """In Start, the parameter `config` hides the config package, so
    `config.Validate()` is a method call on the parameter -- a held receiver call.
    In Check no parameter hides it, and `config.Validate(nil)` is the package
    function: the row keeps that one site."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "config/types.go",
           "package config\n\ntype Config struct{}\n\n"
           "func (c *Config) Validate() error {\n\treturn nil\n}\n")
    _write(tmp_path, "config/validate.go",
           "package config\n\nfunc Validate(c *Config) error {\n\treturn nil\n}\n")
    _write(tmp_path, "svc/svc.go",
           'package svc\n\nimport "example.test/golden/config"\n\n'
           "func Start(config *config.Config) error {\n\treturn config.Validate()\n}\n\n"
           "func Check() error {\n\treturn config.Validate(nil)\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "svc/svc.go") == [("svc/svc.go", "config/validate.go")]
    assert art["calls"][0]["n_sites"] == 1
    assert art["coverage"][edges.GO_CALL_RECEIVER_HELD] == 1


def test_a_local_named_like_an_import_holds_only_after_its_line(tmp_path):
    """`store := store.Open()` reads the store package on its right side, because a
    local's scope begins after the statement that declares it -- so Open draws its
    row. On the next line `store` is the local, and `store.Close()` is a method of
    whatever Open returned: held, never an edge to the package's Close."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "store/store.go",
           "package store\n\ntype DB struct{}\n\nfunc Open() *DB {\n\treturn &DB{}\n}\n")
    _write(tmp_path, "store/close.go",
           "package store\n\nfunc Close() error {\n\treturn nil\n}\n")
    _write(tmp_path, "store/db.go",
           "package store\n\nfunc (d *DB) Close() error {\n\treturn nil\n}\n")
    _write(tmp_path, "main.go",
           'package main\n\nimport "example.test/golden/store"\n\n'
           "func run() error {\n\tstore := store.Open()\n\treturn store.Close()\n}\n")
    _, art = _artifacts(tmp_path)
    assert sorted(_calls(art, "main.go")) == [("main.go", "store/store.go")]
    assert art["coverage"][edges.GO_CALL_RECEIVER_HELD] == 1


# ===========================================================================
# Declarations that read like calls. An interface's method specification, a
# method's declaration head, and a function literal opening a line each sit
# in front of an argument list; only the literal's body holds calls.
# ===========================================================================

def test_an_interface_method_specification_is_not_a_call_site(tmp_path):
    """`validate(x int) error` inside an interface body declares a method every
    implementation must have; it calls nothing, so it draws no edge to the package's
    validate function."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "a/val.go", _VALIDATE)
    _write(tmp_path, "a/ctrl.go", _COMPUTE)
    _write(tmp_path, "a/iface.go",
           "package a\n\ntype Validator interface {\n\tvalidate(x int) error\n}\n\n"
           "func run() int {\n\treturn compute()\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "a/iface.go") == [("a/iface.go", "a/ctrl.go")]


def test_a_method_declaration_head_is_never_a_bare_call_site(tmp_path):
    """`func (t T) validate(...)` declares a method named like the package's validate
    function. A declaration head names what it declares, so t.go draws no edge; the
    call to compute in trig.go draws its row."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "a/val.go", _VALIDATE)
    _write(tmp_path, "a/ctrl.go", _COMPUTE)
    _write(tmp_path, "a/trig.go", "package a\n\nfunc trigger() int {\n\treturn compute()\n}\n")
    _write(tmp_path, "a/t.go",
           "package a\n\ntype T struct{}\n\n"
           "func (t T) validate(x int) error {\n\treturn nil\n}\n")
    _, art = _artifacts(tmp_path)
    assert sorted(_calls(art)) == [("a/trig.go", "a/ctrl.go")]


def test_a_line_opening_with_a_function_literal_keeps_its_calls(tmp_path):
    """`func() { _ = validate(1) }()` opens its line with the func keyword, yet it
    declares nothing: the literal is invoked where it stands, and the validate call
    inside it is a real call that draws its row."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "a/val.go", _VALIDATE)
    _write(tmp_path, "a/u.go",
           "package a\n\nfunc Run() {\n\tfunc() { _ = validate(1) }()\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "a/u.go") == [("a/u.go", "a/val.go")]


# ===========================================================================
# What Go itself leaves out of a package: a `main` package no import can name,
# a file built only under the `ignore` tag, every path the go tool ignores,
# and the byte-order mark in front of a package clause.
# ===========================================================================

def test_a_main_package_beside_a_library_is_never_importable(tmp_path):
    """gen/ holds package gen and a `package main` generator. An import of the
    directory names package gen -- a main package can never be imported -- so
    `gen.Render(3)` is a conversion to gen's Render type and draws nothing, and
    `gen.Emit()` reaches gen's own Emit."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "gen/lib.go",
           "package gen\n\ntype Render int\n\nfunc Emit() int {\n\treturn 1\n}\n")
    _write(tmp_path, "gen/gen.go",
           "package main\n\nfunc Render(x int) int {\n\treturn x\n}\n\n"
           "func Emit() int {\n\treturn 2\n}\n\nfunc main() {}\n")
    _write(tmp_path, "main.go",
           'package main\n\nimport "example.test/golden/gen"\n\n'
           "func run() int {\n\t_ = gen.Render(3)\n\treturn gen.Emit()\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "main.go") == [("main.go", "gen/lib.go")]


def test_a_file_built_only_under_the_ignore_tag_defines_nothing(tmp_path):
    """A file whose build constraint is `ignore` -- in the `//go:build` form or the
    older `// +build` form -- is never compiled into its package, so the functions it
    declares are no call's target. Other, in an ordinary file, draws its row."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "x/lib.go", "package x\n\nfunc Other() int {\n\treturn 1\n}\n")
    _write(tmp_path, "x/gen.go",
           "//go:build ignore\n\npackage x\n\nfunc Helper() int {\n\treturn 2\n}\n")
    _write(tmp_path, "x/old.go",
           "// +build ignore\n\npackage x\n\nfunc Legacy() int {\n\treturn 3\n}\n")
    _write(tmp_path, "x/use.go",
           "package x\n\nfunc run() int {\n\treturn Helper() + Legacy() + Other()\n}\n")
    _, art = _artifacts(tmp_path)
    assert sorted(_calls(art, "x/use.go")) == [("x/use.go", "x/lib.go")]


def test_paths_the_go_tool_ignores_take_no_part_in_the_call_lane(tmp_path):
    """The go tool ignores a directory named testdata and every file or directory
    whose name begins with an underscore, so none of their calls is a call of the
    module. Only trig.go's call draws a row."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "a/ctrl.go", _COMPUTE)
    _write(tmp_path, "a/trig.go", "package a\n\nfunc trigger() int {\n\treturn compute()\n}\n")
    _write(tmp_path, "a/testdata/broken/x.go",
           "package broken\n\nfunc helper() int {\n\treturn 1\n}\n")
    _write(tmp_path, "a/testdata/broken/y.go",
           "package broken\n\nfunc use() int {\n\treturn helper()\n}\n")
    _write(tmp_path, "a/_gen/x.go",
           "package gen\n\nfunc helperGen() int {\n\treturn 1\n}\n")
    _write(tmp_path, "a/_gen/y.go",
           "package gen\n\nfunc use() int {\n\treturn helperGen()\n}\n")
    _write(tmp_path, "a/_draft.go",
           "package a\n\nfunc draft() int {\n\treturn compute()\n}\n")
    _, art = _artifacts(tmp_path)
    assert sorted(_calls(art)) == [("a/trig.go", "a/ctrl.go")]


def test_a_byte_order_mark_does_not_hide_the_package_clause(tmp_path):
    """a.go begins with a byte-order mark. Its package clause still says package a,
    so its bare call reaches Compute in b.go, a file of the same package."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "a/a.go", "\N{BYTE ORDER MARK}package a\n\nfunc run() int {\n\treturn Compute()\n}\n")
    _write(tmp_path, "a/b.go", "package a\n\nfunc Compute() int {\n\treturn 1\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "a/a.go") == [("a/a.go", "a/b.go")]


# ===========================================================================
# What an import binds. An unaliased import binds the imported package's own
# name: in the module, the package clause its directory declares; outside it,
# the path's last element past a major-version suffix. A dot-import puts the
# package's exported names in the file's own scope.
# ===========================================================================

def test_an_in_module_import_binds_the_name_its_package_clause_declares(tmp_path):
    """The directory go-util declares package util, so its import binds `util` and
    `util.Helper()` draws its row into that directory."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "go-util/u.go", "package util\n\nfunc Helper() int {\n\treturn 1\n}\n")
    _write(tmp_path, "main.go",
           'package main\n\nimport "example.test/golden/go-util"\n\n'
           "func run() int {\n\treturn util.Helper()\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "main.go") == [("main.go", "go-util/u.go")]


def test_an_external_import_binds_its_package_name_past_a_major_version(tmp_path):
    """`math/rand/v2` binds rand, `gopkg.in/yaml.v3` binds yaml and
    `github.com/go-playground/validator/v10` binds validator -- Go's convention for a
    major-version suffix -- so each call on them is an external call, none a receiver
    call."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "main.go",
           'package main\n\nimport (\n\t"math/rand/v2"\n'
           '\t"github.com/go-playground/validator/v10"\n\t"gopkg.in/yaml.v3"\n)\n\n'
           "func run() {\n\t_ = rand.IntN(5)\n\t_ = validator.New()\n"
           "\t_, _ = yaml.Marshal(1)\n}\n")
    _, art = _artifacts(tmp_path)
    assert art["coverage"][edges.GO_CALL_EXTERNAL_HELD] == 3
    assert art["coverage"][edges.GO_CALL_RECEIVER_HELD] == 0


def test_an_in_module_dot_import_extends_a_bare_calls_reach_to_that_package(tmp_path):
    """`import . "example.test/golden/lib"` puts lib's names in main.go's scope, so
    the bare `Helper()` there reaches lib's Helper."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "lib/lib.go", "package lib\n\nfunc Helper() int {\n\treturn 1\n}\n")
    _write(tmp_path, "main.go",
           'package main\n\nimport . "example.test/golden/lib"\n\n'
           "func run() int {\n\treturn Helper()\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "main.go") == [("main.go", "lib/lib.go")]


def test_a_chained_receiver_whose_last_field_is_named_like_an_import_is_held(tmp_path):
    """`s.config.Validate()` calls a method of the field config, whose type is not
    written here. The file also imports a package named config, and the field's name
    matching it licenses nothing: held, never an edge to the package's Validate."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "config/config.go",
           "package config\n\nfunc Validate() error {\n\treturn nil\n}\n")
    _write(tmp_path, "svc/svc.go",
           'package svc\n\nimport "example.test/golden/config"\n\n'
           "type S struct{ config *Cfg }\n\n"
           "func (s *S) Run() error {\n\t_ = config.Validate\n"
           "\treturn s.config.Validate()\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "svc/svc.go") == []
    assert art["coverage"][edges.GO_CALL_RECEIVER_HELD] == 1


# ===========================================================================
# A scan with no module directive, explicit type arguments, a type conversion,
# and the lane turned off.
# ===========================================================================

def test_without_go_mod_a_bare_call_draws_and_a_qualified_call_holds_under_its_own_reason(
        tmp_path):
    """A bare call's whole license is its own package directory, which needs no
    go.mod, so compute draws its row. A qualified call needs the module directive
    to map its import to a directory; without one it is held under its own counted
    reason, never called external."""
    _write(tmp_path, "a.go",
           'package main\n\nimport "example.test/x/lib"\n\n'
           "func run() int {\n\treturn compute() + lib.Helper()\n}\n")
    _write(tmp_path, "b.go", "package main\n\nfunc compute() int {\n\treturn 1\n}\n")
    _write(tmp_path, "lib/lib.go", "package lib\n\nfunc Helper() int {\n\treturn 1\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "a.go") == [("a.go", "b.go")]
    assert art["coverage"][edges.GO_CALL_MODULE_UNDECLARED_HELD] == 1
    assert art["coverage"][edges.GO_CALL_EXTERNAL_HELD] == 0


def test_a_call_with_explicit_type_arguments_draws_its_row(tmp_path):
    """`Ident[int](1)` and `lib.Mapper[int](nil)` call generic functions with their
    type arguments written out. A function in the pool cannot be indexed, so the
    bracket group before the argument list is a type-argument list and each call
    draws its row."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "lib/lib.go",
           "package lib\n\nfunc Mapper[T any](xs []T) []T {\n\treturn xs\n}\n")
    _write(tmp_path, "a/a.go", "package a\n\nfunc Ident[T any](x T) T {\n\treturn x\n}\n")
    _write(tmp_path, "a/b.go",
           'package a\n\nimport "example.test/golden/lib"\n\n'
           "func run() int {\n\t_ = lib.Mapper[int](nil)\n\treturn Ident[int](1)\n}\n")
    _, art = _artifacts(tmp_path)
    assert sorted(_calls(art, "a/b.go")) == [("a/b.go", "a/a.go"), ("a/b.go", "lib/lib.go")]


def test_a_conversion_to_a_package_type_draws_nothing(tmp_path):
    """`Celsius(3)` converts to a type the package declares; only a function is a
    call target, so it draws nothing. The call to compute beside it draws its row."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "a/t.go", "package a\n\ntype Celsius float64\n")
    _write(tmp_path, "a/ctrl.go", _COMPUTE)
    _write(tmp_path, "a/u.go",
           "package a\n\nfunc warm() Celsius {\n\t_ = compute()\n\treturn Celsius(3)\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "a/u.go") == [("a/u.go", "a/ctrl.go")]


def test_turning_the_lane_off_takes_the_whole_go_arm_dark(tmp_path, monkeypatch):
    """Turning Go's call lane off removes go from the call-lane set and its entry from
    CALL_TARGET_KINDS together. The scan then completes and carries nothing of the
    lane: no Go call row, no Go call counter or sentence, and no Go collision in the
    ambiguous count."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "pkgb/lib_a.go",
           "package pkgb\n\nfunc Shared() int {\n\treturn 1\n}\n\n"
           "func Helper() int {\n\treturn 3\n}\n")
    _write(tmp_path, "pkgb/lib_b.go", "package pkgb\n\nfunc Shared() int {\n\treturn 2\n}\n")
    _write(tmp_path, "main.go",
           'package main\n\nimport (\n\t"fmt"\n\t"example.test/golden/pkgb"\n)\n\n'
           "func run() int {\n\tfmt.Println(1)\n\treturn pkgb.Helper() + pkgb.Shared()\n}\n")
    monkeypatch.setattr(edges, "_CALL_LANGS", edges._CALL_LANGS - {"go"})
    monkeypatch.setattr(edges, "CALL_TARGET_KINDS",
                        {tag: kinds for tag, kinds in edges.CALL_TARGET_KINDS.items()
                         if tag != "go"})
    _, art = _artifacts(tmp_path)
    coverage = art["coverage"]
    assert _calls(art, "main.go") == []
    assert [key for key in coverage if key.startswith("go_call_")] == []
    assert not any(sentence.startswith("A Go call") for sentence in coverage["blind"])
    assert "go" not in coverage["ambiguous_names_by_lang"]
    assert "Shared" not in coverage["ambiguous_sample"]
    assert coverage["ambiguous_names"] == 0


# ===========================================================================
# The held counts every Go scan publishes, and what their sentences disclose.
# ===========================================================================

def test_the_shadowed_and_undeclared_module_counts_publish_and_ship_their_sentences(tmp_path):
    """A scan holding Go files publishes the shadowed count and the undeclared-module
    count at zero when neither cause occurred, beside the lane's other held counts;
    each cause, once nonzero, renders one sentence quoting the same cell."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "a.go", "package main\n\nfunc run() int {\n\treturn Compute()\n}\n")
    _write(tmp_path, "b.go", "package main\n\nfunc Compute() int {\n\treturn 1\n}\n")
    _, art = _artifacts(tmp_path)
    assert art["coverage"][edges.GO_CALL_SHADOWED] == 0
    assert art["coverage"][edges.GO_CALL_MODULE_UNDECLARED_HELD] == 0
    sentences = edges.go_call_blind_sentences(
        {edges.GO_CALL_SHADOWED: 2, edges.GO_CALL_MODULE_UNDECLARED_HELD: 3})
    for prefix, count in ((edges.GO_CALL_SHADOWED_SENTENCE_PREFIX, "2"),
                          (edges.GO_CALL_MODULE_UNDECLARED_SENTENCE_PREFIX, "3")):
        matching = [sentence for sentence in sentences if sentence.startswith(prefix)]
        assert len(matching) == 1, prefix
        assert count in matching[0]
        assert matching[0].langs == frozenset({"go"})


def test_the_external_sentence_discloses_conversions_and_dot_imports():
    """The external count includes a conversion to an external type, such as
    `time.Duration(5)`, which is call-shaped and calls nothing; and a bare call into a
    package imported with a dot reaches outside the scan without being counted at all.
    The sentence states both."""
    sentence = edges.go_call_blind_sentences({edges.GO_CALL_EXTERNAL_HELD: 1})[0]
    assert "conversion" in sentence
    assert "import ." in sentence


# ===========================================================================
# Files no build compiles. A file whose build constraint can never hold is no
# part of its package: it defines nothing, calls nothing, and its package
# clause names nothing an import can reach.
# ===========================================================================

_GO_MOD_M = "module example.test/m\n\ngo 1.21\n"


def test_a_never_built_file_calls_nothing(tmp_path):
    """old.go is built only under the ignore tag. Its call to process reaches its own
    process when the generator runs, never live.go's, so it draws no row -- and with
    old.go out of the build there is nothing to call into live.go at all."""
    _write(tmp_path, "go.mod", _GO_MOD_M)
    _write(tmp_path, "x/live.go", "package x\n\nfunc process(n int) int {\n\treturn n + 1\n}\n")
    _write(tmp_path, "x/old.go",
           "//go:build ignore\n\npackage x\n\nfunc process(n int) int {\n"
           "\treturn n * 2\n}\n\nfunc RunOld() int {\n\treturn process(2)\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art) == []


def test_a_never_built_clause_is_no_package_an_import_names(tmp_path):
    """go-yaml/ holds package yaml and an ignore-tagged package generator. An import of
    the directory names package yaml alone, so it binds `yaml` and `yaml.Parse()` draws
    its row."""
    _write(tmp_path, "go.mod", _GO_MOD_M)
    _write(tmp_path, "go-yaml/yaml.go", "package yaml\n\nfunc Parse() int {\n\treturn 1\n}\n")
    _write(tmp_path, "go-yaml/gen.go", "//go:build ignore\n\npackage generator\n\nfunc unused() {}\n")
    _write(tmp_path, "main.go",
           'package main\n\nimport "example.test/m/go-yaml"\n\n'
           "func run() int {\n\treturn yaml.Parse()\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "main.go") == [("main.go", "go-yaml/yaml.go")]


def test_a_constraint_that_requires_the_ignore_tag_leaves_its_file_unbuilt(tmp_path):
    """`//go:build ignore && linux` and `// +build ignore,linux` can never hold, since no
    build sets the ignore tag; both files define nothing, so Other has the one definer
    in lib.go and the call draws its row."""
    _write(tmp_path, "go.mod", _GO_MOD_M)
    _write(tmp_path, "x/lib.go", "package x\n\nfunc Other() int {\n\treturn 1\n}\n")
    _write(tmp_path, "x/gen.go",
           "//go:build ignore && linux\n\npackage x\n\nfunc Other() int {\n\treturn 2\n}\n")
    _write(tmp_path, "x/gen_old.go",
           "// +build ignore,linux\n\npackage x\n\nfunc Other() int {\n\treturn 3\n}\n")
    _write(tmp_path, "x/use.go", "package x\n\nfunc run() int {\n\treturn Other()\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "x/use.go") == [("x/use.go", "x/lib.go")]
    assert art["coverage"]["ambiguous_names_by_lang"]["go"] == {}


# ===========================================================================
# What a dot-import and a fallback import name may reach.
# ===========================================================================

def test_a_dot_import_brings_in_exported_names_only(tmp_path):
    """`import .` puts lib's EXPORTED names in main.go's scope. `copy` is unexported in
    lib, so `copy(buf, ...)` is the builtin and draws nothing."""
    _write(tmp_path, "go.mod", _GO_MOD_M)
    _write(tmp_path, "lib/lib.go",
           "package lib\n\nfunc copy(dst, src []byte) int {\n\treturn 0\n}\n\n"
           "func Exported() int {\n\treturn 1\n}\n")
    _write(tmp_path, "main.go",
           'package main\n\nimport . "example.test/m/lib"\n\nvar _ = Exported\n\n'
           "func run() int {\n\tbuf := make([]byte, 4)\n"
           '\treturn copy(buf, []byte("ab"))\n}\n')
    _, art = _artifacts(tmp_path)
    assert _calls(art, "main.go") == []


def test_an_unexported_name_a_dot_import_also_holds_still_reaches_the_own_package(tmp_path):
    """main's package defines helper, and the dot-imported lib has an unexported helper
    too. Only lib's exported names come in, so `helper()` reaches main's own helper and
    `Exported()` reaches lib."""
    _write(tmp_path, "go.mod", _GO_MOD_M)
    _write(tmp_path, "lib/lib.go",
           "package lib\n\nfunc helper() int {\n\treturn 1\n}\n\n"
           "func Exported() int {\n\treturn helper()\n}\n")
    _write(tmp_path, "util.go", "package main\n\nfunc helper() int {\n\treturn 2\n}\n")
    _write(tmp_path, "main.go",
           'package main\n\nimport . "example.test/m/lib"\n\n'
           "func run() int {\n\treturn helper() + Exported()\n}\n")
    _, art = _artifacts(tmp_path)
    assert sorted(_calls(art, "main.go")) == [("main.go", "lib/lib.go"), ("main.go", "util.go")]


def test_a_fallback_import_name_never_takes_another_imports_name(tmp_path):
    """api/v2 holds package v2 and an ignore-tagged package apigen. The import of api
    binds `api`; the import of api/v2 binds `v2`, its package clause -- never `api`,
    which another import already holds. Each call draws into its own package.

    What this test does NOT witness is the rule that a name a path only suggests never
    takes a stated one. The ignore tag leaves gen.go out before any name binds, so api/v2
    holds ONE package clause and binds it with nothing to decide. No fixture of this shape
    could witness more: the go tool refuses a directory that holds two package clauses in
    one build (`found packages ... and ...`), so Go has no precedence between two clauses
    to pin. That rule is pinned where a suggestion really runs, on an import outside the
    module: test_a_name_an_external_path_only_suggests_never_takes_an_in_module_imports_name."""
    _write(tmp_path, "go.mod", _GO_MOD_M)
    _write(tmp_path, "api/a.go", "package api\n\nfunc Fetch() int {\n\treturn 1\n}\n")
    _write(tmp_path, "api/v2/b.go", "package v2\n\nfunc Fetch() int {\n\treturn 2\n}\n")
    _write(tmp_path, "api/v2/gen.go", "//go:build ignore\n\npackage apigen\n\nfunc unused() {}\n")
    _write(tmp_path, "main.go",
           'package main\n\nimport (\n\t"example.test/m/api"\n\t"example.test/m/api/v2"\n)\n\n'
           "func run() int {\n\treturn api.Fetch() + v2.Fetch()\n}\n")
    _, art = _artifacts(tmp_path)
    assert sorted(_calls(art, "main.go")) == [("main.go", "api/a.go"), ("main.go", "api/v2/b.go")]


def test_an_external_path_ending_in_a_version_element_binds_either_name(tmp_path):
    """`k8s.io/api/core/v1` and `k8s.io/api/autoscaling/v2` declare packages named v1 and
    v2, while a `/v2` module suffix keeps the name before it; from the path alone either
    reading is possible, and both are external, so every call on them counts external."""
    _write(tmp_path, "go.mod", _GO_MOD_M)
    _write(tmp_path, "main.go",
           'package main\n\nimport (\n\t"k8s.io/api/core/v1"\n\t"k8s.io/api/autoscaling/v2"\n)\n\n'
           'func run() {\n\t_ = v1.Kind("x")\n\t_ = v2.New()\n}\n')
    _, art = _artifacts(tmp_path)
    assert art["coverage"][edges.GO_CALL_EXTERNAL_HELD] == 2
    assert art["coverage"][edges.GO_CALL_RECEIVER_HELD] == 0


# ===========================================================================
# What a function binds, read to the end of its statement, and what a func
# type does not bind.
# ===========================================================================

_CHECK = "package a\n\nfunc check(n int) bool {\n\treturn n > 0\n}\n"
_PICK = "package a\n\nfunc pick() func(int) bool {\n\treturn nil\n}\n"


def test_a_local_type_shadows_a_package_function(tmp_path):
    """`type celsius float64` inside Run declares a local type, so `celsius(3)` converts
    to it and never calls the package's celsius function."""
    _write(tmp_path, "go.mod", _GO_MOD_M)
    _write(tmp_path, "a/conv.go", "package a\n\nfunc celsius(x float64) float64 {\n\treturn x\n}\n")
    _write(tmp_path, "a/use.go",
           "package a\n\nfunc Run() float64 {\n\ttype celsius float64\n"
           "\treturn float64(celsius(3))\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "a/use.go") == []
    assert art["coverage"][edges.GO_CALL_SHADOWED] == 1


def test_a_local_binds_at_the_end_of_its_statement_on_a_shared_line(tmp_path):
    """`check := pick(); _ = check(1)` declares check and then calls it on one line, so
    the call reaches the local, never the package's check."""
    _write(tmp_path, "go.mod", _GO_MOD_M)
    _write(tmp_path, "a/check.go", _CHECK)
    _write(tmp_path, "a/pick.go", _PICK)
    _write(tmp_path, "a/use.go",
           "package a\n\nfunc Run() {\n\tgo func() { check := pick(); _ = check(1) }()\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "a/use.go") == [("a/use.go", "a/pick.go")]
    assert art["coverage"][edges.GO_CALL_SHADOWED] == 1


def test_a_var_group_name_list_broken_across_lines_binds_every_name(tmp_path):
    """The var group declares check and other over two lines; `check(1)` then calls the
    local check, never the package's."""
    _write(tmp_path, "go.mod", _GO_MOD_M)
    _write(tmp_path, "a/check.go", _CHECK)
    _write(tmp_path, "a/pick.go", _PICK)
    _write(tmp_path, "a/use.go",
           "package a\n\nfunc Run() bool {\n\tvar (\n\t\tcheck,\n\t\tother func(int) bool\n\t)\n"
           "\tcheck, other = pick(), pick()\n\t_ = other\n\treturn check(1)\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "a/use.go") == [("a/use.go", "a/pick.go")]
    assert art["coverage"][edges.GO_CALL_SHADOWED] == 1


def test_var_forms_named_results_and_receivers_each_bind(tmp_path):
    """A single `var`, a `var` group, a named result and a receiver each bind a name for
    the rest of their function, so each `check(...)` reaches the local value and none
    reaches the package's check."""
    _write(tmp_path, "go.mod", _GO_MOD_M)
    _write(tmp_path, "a/check.go", _CHECK)
    _write(tmp_path, "a/use.go",
           "package a\n\ntype F func(int) bool\n\n"
           "func Single() bool {\n\tvar check F\n\treturn check(1)\n}\n\n"
           "func Grouped() bool {\n\tvar (\n\t\tcheck F\n\t)\n\treturn check(2)\n}\n\n"
           "func Named() (check F) {\n\t_ = check(3)\n\treturn nil\n}\n\n"
           "func (check F) Receiver() bool {\n\treturn check(4)\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "a/use.go") == []
    assert art["coverage"][edges.GO_CALL_SHADOWED] == 4


def test_a_func_types_parameter_names_bind_nothing(tmp_path):
    """`fn func(store *store.Store) error` names a parameter of a function TYPE; that
    name has no scope here, so `store.Open()` in the body calls the store package and
    draws its row."""
    _write(tmp_path, "go.mod", _GO_MOD_M)
    _write(tmp_path, "store/store.go",
           "package store\n\ntype Store struct{}\n\nfunc Open() *Store {\n\treturn &Store{}\n}\n")
    _write(tmp_path, "main.go",
           'package main\n\nimport "example.test/m/store"\n\n'
           "func WithStore(fn func(store *store.Store) error) error {\n"
           "\treturn fn(store.Open())\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "main.go") == [("main.go", "store/store.go")]


def test_a_func_types_parameter_names_never_bind_in_the_next_declaration(tmp_path):
    """`type Callback func(process string)` ends its declaration at its line; the name
    process binds nothing, least of all inside Run, whose `process("x")` calls the
    package's process."""
    _write(tmp_path, "go.mod", _GO_MOD_M)
    _write(tmp_path, "a/p.go", "package a\n\nfunc process(s string) {}\n")
    _write(tmp_path, "a/u.go",
           "package a\n\ntype Callback func(process string)\n\nfunc Run() {\n"
           '\tprocess("x")\n}\n')
    _, art = _artifacts(tmp_path)
    assert _calls(art, "a/u.go") == [("a/u.go", "a/p.go")]


def test_an_index_that_no_argument_list_follows_moves_no_count(tmp_path):
    """`m["k"]` indexes a map and `List[int]{}` builds a value; neither is a call, so
    neither is a site and no held count moves."""
    _write(tmp_path, "go.mod", _GO_MOD_M)
    _write(tmp_path, "a/use.go",
           'package a\n\ntype List[T any] []T\n\nfunc Run(m map[string]int) int {\n'
           '\tx := m["k"]\n\t_ = List[int]{}\n\treturn x\n}\n')
    _, art = _artifacts(tmp_path)
    assert _calls(art) == []
    assert art["coverage"][edges.GO_CALL_SHADOWED] == 0
    assert art["coverage"][edges.GO_CALL_RECEIVER_HELD] == 0


# ===========================================================================
# Declaration heads the reader must recognise, and import statements it must read.
# ===========================================================================

def test_a_method_head_with_a_parenthesised_or_multi_line_receiver_is_no_call(tmp_path):
    """`func (t (*T)) Name()` and a receiver written over three lines both declare a
    method named Name; neither head calls the package function Name."""
    _write(tmp_path, "go.mod", _GO_MOD_M)
    _write(tmp_path, "a/fn.go", "package a\n\nfunc Name() int {\n\treturn 1\n}\n")
    _write(tmp_path, "a/t.go",
           "package a\n\ntype T struct{}\n\nfunc (t (*T)) Name() int {\n\treturn 2\n}\n")
    _write(tmp_path, "a/u.go",
           "package a\n\ntype U struct{}\n\nfunc (\n\tu *U,\n) Name() int {\n\treturn 3\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art) == []


def test_a_spec_sharing_its_line_with_the_blocks_close_is_read(tmp_path):
    """`"example.test/m/lib")` ends the import block on the spec's own line; the spec is
    still an import, so `lib.Helper()` draws its row."""
    _write(tmp_path, "go.mod", _GO_MOD_M)
    _write(tmp_path, "lib/lib.go", "package lib\n\nfunc Helper() int {\n\treturn 1\n}\n")
    _write(tmp_path, "main.go",
           'package main\n\nimport (\n\t"fmt"\n\t"example.test/m/lib")\n\n'
           "func run() int {\n\tfmt.Println(1)\n\treturn lib.Helper()\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "main.go") == [("main.go", "lib/lib.go")]


def test_an_import_path_written_as_a_raw_string_is_an_import(tmp_path):
    """Go accepts an import path in backticks. It imports lib like a quoted path does,
    so the import row and the call row are both drawn."""
    _write(tmp_path, "go.mod", _GO_MOD_M)
    _write(tmp_path, "lib/lib.go", "package lib\n\nfunc Helper() int {\n\treturn 1\n}\n")
    _write(tmp_path, "main.go",
           "package main\n\nimport `example.test/m/lib`\n\n"
           "func run() int {\n\treturn lib.Helper()\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "main.go") == [("main.go", "lib/lib.go")]
    assert [(row["target_file"], row["resolved"]) for row in art["includes"]
            if row["src_file"] == "main.go"] == [("lib/lib.go", True)]


# ===========================================================================
# The line endings a binding reader must survive, and the spec forms it must
# recognise. Every pin below carries its positive companion IN THE SAME TEST,
# and each companion is a case that must read correctly -- so a red here can never
# be mistaken for a fixture that was never scanned.
# ===========================================================================

def _write_crlf(root: Path, rel: str, text: str) -> Path:
    """Write a fixture with CRLF endings, which `_write` by design cannot do.

    Logic: translates the LF text and writes BYTES, so no text-mode newline handling can
    normalise the file back to LF -- a fixture whose endings were quietly normalised would
    pin nothing, and every other writer in this file pins LF only.

    @param root: the test's own tmp_path, or a subdirectory of it (Path)
    @param rel: the fixture's path relative to root (str)
    @param text: the fixture's text written with LF, translated here (str)
    @return: the written file's path (Path)
    """
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    # bytes rather than write_text: a text-mode write is free to translate the endings,
    # and the defect under test is a pattern that never matches before a carriage return
    path.write_bytes(text.replace("\n", "\r\n").encode("utf-8"))
    return path


def test_a_var_group_name_list_broken_across_lines_binds_every_name_with_crlf_too(tmp_path):
    """A var group's name list may continue onto the next line, and the names bind
    whichever endings the file uses. The same text is scanned twice -- once LF, once CRLF
    -- and ONLY the endings of the `.go` files differ: `go.mod` is written LF in both
    trees, so the comparison moves one variable rather than two.

    The LF arm is the POSITIVE COMPANION, which is what makes the CRLF
    arm's red meaningful: both arms assert the identical row set, so a fixture that failed
    to scan, or an assertion that could not hold at all, would red both and be visible as
    that rather than as a line-ending defect.

    `check` is a local, so `check(1)` reaches the local value and draws NO row to the
    package's own `check`; `pick()` is a bare call to the package and draws its row. A
    reader whose continuation pattern ends at `$` never matches before a `\\r`, so on CRLF
    `check` never binds and a false row to `a/check.go` appears."""
    source = ("package a\n\nfunc Run() bool {\n\tvar (\n\t\tcheck,\n"
              "\t\tother func(int) bool\n\t)\n\tcheck = pick()\n\tother = pick()\n"
              "\t_ = other\n\treturn check(1)\n}\n")
    check_go = "package a\n\nfunc check(n int) bool {\n\treturn n > 0\n}\n"
    pick_go = "package a\n\nfunc pick() func(int) bool {\n\treturn check\n}\n"
    expected = [("a/use.go", "a/pick.go")]

    lf_root = tmp_path / "lf"
    _write(lf_root, "go.mod", _GO_MOD)
    _write(lf_root, "a/check.go", check_go)
    _write(lf_root, "a/pick.go", pick_go)
    _write(lf_root, "a/use.go", source)
    _, lf_art = _artifacts(lf_root)
    assert _calls(lf_art, "a/use.go") == expected

    crlf_root = tmp_path / "crlf"
    _write(crlf_root, "go.mod", _GO_MOD)
    _write_crlf(crlf_root, "a/check.go", check_go)
    _write_crlf(crlf_root, "a/pick.go", pick_go)
    _write_crlf(crlf_root, "a/use.go", source)
    # the fixture's own endings are asserted: a normalised write would make this pin vacuous
    assert (crlf_root / "a/use.go").read_bytes().count(b"\r\n") == source.count("\n")
    _, crlf_art = _artifacts(crlf_root)
    assert _calls(crlf_art, "a/use.go") == expected


def test_a_var_spec_whose_type_opens_with_a_paren_is_a_spec_and_not_a_call(tmp_path):
    """`check (func(int) bool)` inside a var group declares `check`; the parentheses open
    its TYPE. A spec reader that refuses a `(` after the name mis-reads the line twice
    over, so this pin witnesses BOTH halves -- a pin asserting only the second would pass
    while half the defect survived.

    Half one, at the READER: the spec line is not a call site at all. Half two, at the
    PUBLISHED ARTIFACT: `check` is a local, so `check(1)` draws no row to the package's
    own `check`. The `pick` row and the genuine `check` site are the POSITIVE COMPANIONS
    in both assertions -- each lists something that must be PRESENT, so neither can pass
    on a tree that scanned nothing."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "a/check.go", "package a\n\nfunc check(n int) bool {\n\treturn n > 0\n}\n")
    _write(tmp_path, "a/pick.go",
           "package a\n\nfunc pick() func(int) bool {\n\treturn check\n}\n")
    _write(tmp_path, "a/use.go",
           "package a\n\nfunc Run() bool {\n\tvar (\n\t\tcheck (func(int) bool)\n\t)\n"
           "\tcheck = pick()\n\treturn check(1)\n}\n")
    sites = _sites(tmp_path, "a/use.go")
    # filtered to the subject rather than frozen whole: this reader also reports the
    # group's own `var (` opener as a site, which no Go function can ever resolve because
    # `var` is a reserved word -- pinning the entire list would tie this pin to that
    # unrelated behaviour and red it on a change that has nothing to do with specs
    assert [site for site in sites if site[1] == "check"] == [(None, "check", 8)]
    assert (None, "pick", 7) in sites
    _, art = _artifacts(tmp_path)
    assert _calls(art, "a/use.go") == [("a/use.go", "a/pick.go")]


_PACKAGE_CHECK = "package a\n\nfunc check(n int) bool {\n\treturn n > 0\n}\n"
_PACKAGE_PICK = "package a\n\nfunc pick() func(int) bool {\n\treturn check\n}\n"


def _two_arm_roots(tmp_path, subject_source, companion_source):
    """Build two scan roots that differ ONLY in the one file under test.

    Logic: writes the same package into `tmp_path/subject` and `tmp_path/companion` with
    identical go.mod, check.go and pick.go, varying only `a/use.go`, so a row set that
    differs between the two arms can only be a statement about that file's shape.

    @param tmp_path: the test's own temporary directory (Path)
    @param subject_source: the `a/use.go` text whose reading is under test (str)
    @param companion_source: the `a/use.go` text that is the positive companion (str)
    @return: the two roots, subject first (tuple of Path)
    """
    roots = []
    for name, source in (("subject", subject_source), ("companion", companion_source)):
        root = tmp_path / name
        _write(root, "go.mod", _GO_MOD)
        _write(root, "a/check.go", _PACKAGE_CHECK)
        _write(root, "a/pick.go", _PACKAGE_PICK)
        _write(root, "a/use.go", source)
        roots.append(root)
    return roots[0], roots[1]


def test_a_range_header_that_does_not_open_its_line_still_binds_its_variable(tmp_path):
    """`outer: for _, check := range fns {` is a range header whose `for` is not the
    line's first word, because a label precedes it on the same line. The range variable
    `check` binds for the loop body, so `check(1)` inside reaches that local and draws NO
    row to the package's own `check`.

    The UNLABELLED twin is the POSITIVE COMPANION. Both arms
    assert the identical row set and the only difference between their files is the label,
    so a red on the labelled arm alone is a statement about WHERE THE HEADER WAS FOUND and
    about nothing else. A reader that recognises a header only at its line's start misses
    this one, walks on to the loop's closing brace, and binds the name after the body --
    leaving the body's own call unbound and drawing a false row.

    The `pick()` row is present in both arms, so neither assertion can pass on a tree that
    scanned nothing."""
    body = "\t\tif check(1) {\n\t\t\treturn true\n\t\t}\n"
    tail = "\t}\n\t_ = pick()\n\treturn false\n}\n"
    # the label is used, as Go requires of every label, by the loop's own `continue`
    labelled = ("package a\n\nfunc Run(fns []func(int) bool) bool {\n"
                "\touter: for _, check := range fns {\n" + body + "\t\tcontinue outer\n" + tail)
    unlabelled = ("package a\n\nfunc Run(fns []func(int) bool) bool {\n"
                  "\tfor _, check := range fns {\n" + body + "\t\tcontinue\n" + tail)
    subject_root, companion_root = _two_arm_roots(tmp_path, labelled, unlabelled)
    expected = [("a/use.go", "a/pick.go")]
    _, companion_art = _artifacts(companion_root)
    assert _calls(companion_art, "a/use.go") == expected
    _, subject_art = _artifacts(subject_root)
    assert _calls(subject_art, "a/use.go") == expected


def test_a_short_declaration_reads_names_across_a_comma_that_ends_its_line(tmp_path):
    """A `:=` left side may be split after a comma, so `check,` on one line and `other`
    on the next declare both names. `check` is therefore a local and `check(1)` draws no
    row to the package's own `check`.

    The SAME-LINE twin is the POSITIVE COMPANION; the two files
    differ only in where the newline falls after the comma. A reader that stops its name
    list at the newline binds `other` alone, leaving `check` unbound -- so the red says
    the comma's line break was not crossed, and says nothing else."""
    tail = "\t_ = other\n\treturn check(1)\n}\n"
    split = ("package a\n\nfunc Run() bool {\n\tcheck,\n\t\tother := pick(), pick()\n"
             + tail)
    same_line = ("package a\n\nfunc Run() bool {\n\tcheck, other := pick(), pick()\n"
                 + tail)
    subject_root, companion_root = _two_arm_roots(tmp_path, split, same_line)
    expected = [("a/use.go", "a/pick.go")]
    _, companion_art = _artifacts(companion_root)
    assert _calls(companion_art, "a/use.go") == expected
    _, subject_art = _artifacts(subject_root)
    assert _calls(subject_art, "a/use.go") == expected


def test_a_range_header_inside_a_one_line_func_literal_binds_its_variable(tmp_path):
    """A whole `go func() { for _, check := range fns { … } }()` written on ONE line still
    declares `check` for the loop, so the body's `check(1)` reaches that local.

    The MULTI-LINE twin is the POSITIVE COMPANION, so the red
    speaks only about the header sharing its line with the statement that opens it."""
    one_line = ("package a\n\nfunc Run(fns []func(int) bool) {\n"
                "\tgo func() { for _, check := range fns { _ = check(1) } }()\n"
                "\t_ = pick()\n}\n")
    multi_line = ("package a\n\nfunc Run(fns []func(int) bool) {\n\tgo func() {\n"
                  "\t\tfor _, check := range fns {\n\t\t\t_ = check(1)\n\t\t}\n\t}()\n"
                  "\t_ = pick()\n}\n")
    subject_root, companion_root = _two_arm_roots(tmp_path, one_line, multi_line)
    expected = [("a/use.go", "a/pick.go")]
    _, companion_art = _artifacts(companion_root)
    assert _calls(companion_art, "a/use.go") == expected
    _, subject_art = _artifacts(subject_root)
    assert _calls(subject_art, "a/use.go") == expected


def test_a_select_case_binds_its_name_when_the_call_shares_the_case_line(tmp_path):
    """`case check := <-ch: _ = check(1)` declares `check` for that case's body, and the
    body here begins on the case's own line. A walk that ends at the newline stops AFTER
    the call it was meant to cover, so the name never binds for it.

    The OWN-LINE twin is the POSITIVE COMPANION -- a select case binds at its colon -- so
    the two files differ only in where the body starts and the red says exactly that."""
    same_line = ("package a\n\nfunc Run(ch chan func(int) bool) {\n\tselect {\n"
                 "\tcase check := <-ch: _ = check(1)\n\t}\n\t_ = pick()\n}\n")
    own_line = ("package a\n\nfunc Run(ch chan func(int) bool) {\n\tselect {\n"
                "\tcase check := <-ch:\n\t\t_ = check(1)\n\t}\n\t_ = pick()\n}\n")
    subject_root, companion_root = _two_arm_roots(tmp_path, same_line, own_line)
    expected = [("a/use.go", "a/pick.go")]
    _, companion_art = _artifacts(companion_root)
    assert _calls(companion_art, "a/use.go") == expected
    _, subject_art = _artifacts(subject_root)
    assert _calls(subject_art, "a/use.go") == expected


def test_a_local_type_declared_in_a_group_shadows_a_package_function(tmp_path):
    """`type ( check float64 )` declares the local type `check`, so `check(3)` is a
    CONVERSION to that type and draws no row to the package's own `check` function.

    The SINGLE-NAME twin -- `type check float64` -- is the POSITIVE COMPANION, so the red
    speaks only about the parenthesised group form. A reader
    that needs a name immediately after `type` sees no declaration in the group at all."""
    group = ("package a\n\nfunc Run() float64 {\n\ttype (\n\t\tcheck float64\n\t)\n"
             "\t_ = pick()\n\treturn float64(check(3))\n}\n")
    single = ("package a\n\nfunc Run() float64 {\n\ttype check float64\n"
              "\t_ = pick()\n\treturn float64(check(3))\n}\n")
    subject_root, companion_root = _two_arm_roots(tmp_path, group, single)
    expected = [("a/use.go", "a/pick.go")]
    _, companion_art = _artifacts(companion_root)
    assert _calls(companion_art, "a/use.go") == expected
    _, subject_art = _artifacts(subject_root)
    assert _calls(subject_art, "a/use.go") == expected


# ===========================================================================
# What Go actually builds. A file the scan drops takes no part in any lane, so
# dropping a file the go tool COMPILES is wrong output that nothing complains
# about -- the quietest failure this lane has. Each pin below carries BOTH
# directions in one tree: a file that is built and must draw its row, beside
# a file that genuinely is not and must draw none.
# ===========================================================================

def test_the_build_constraint_is_read_as_a_grammar_and_not_as_a_word_search(tmp_path):
    """Three files Go COMPILES, beside one it does not, in a single scan.

    Logic: `!(linux && ignore)` is satisfiable with ignore false, so Go builds it; a
    `// +build` line NOT followed by a blank line is an ordinary comment and constrains
    nothing; and a `//go:build` line OVERRIDES any `// +build` beneath it, so the older
    line's `ignore` never applies. The fourth file's `//go:build ignore` is satisfiable
    only with ignore true, so Go really does leave it out.

    Each of the three built files must draw its call row, and the ignored file must draw
    none -- so the two directions check each other inside one tree. The ignored arm is the
    POSITIVE COMPANION for the three absences nobody would otherwise notice: it proves the
    drop mechanism still works, which is what makes the other three rows' presence a
    statement about the GRAMMAR rather than about the mechanism being switched off.

    A reader that searches the constraint for the bare word `ignore` instead of parsing it
    answers all three wrongly, and answers them silently: a dropped file is neither caller
    nor definer, so nothing counts it and no sentence discloses it."""
    _write(tmp_path, "go.mod", _GO_MOD_M)
    _write(tmp_path, "negated/neg.go",
           "//go:build !(linux && ignore)\n\npackage negated\n\n"
           "func Helper() int {\n\treturn 1\n}\n")
    # no blank line between the +build line and the package clause: an ordinary comment
    _write(tmp_path, "nospace/ns.go",
           "// +build ignore\npackage nospace\n\nfunc Helper() int {\n\treturn 2\n}\n")
    _write(tmp_path, "override/ov.go",
           "//go:build linux\n// +build ignore\n\npackage override\n\n"
           "func Helper() int {\n\treturn 3\n}\n")
    _write(tmp_path, "ignored/ig.go",
           "//go:build ignore\n\npackage ignored\n\nfunc Helper() int {\n\treturn 4\n}\n")
    _write(tmp_path, "main.go",
           "package main\n\nimport (\n\t\"example.test/m/negated\"\n"
           "\t\"example.test/m/nospace\"\n\t\"example.test/m/override\"\n"
           "\t\"example.test/m/ignored\"\n)\n\nfunc run() int {\n"
           "\treturn negated.Helper() + nospace.Helper() + override.Helper() +\n"
           "\t\tignored.Helper()\n}\n")
    _, art = _artifacts(tmp_path)
    drawn = set(_calls(art, "main.go"))
    # all four states in ONE assertion rather than four in sequence: four separate asserts
    # stop at the first wrong one and leave the rest unmeasured, so the failure would name
    # one file while saying nothing about the other three
    observed = {callee: ("main.go", callee) in drawn
                for callee in ("negated/neg.go", "nospace/ns.go", "override/ov.go",
                               "ignored/ig.go")}
    assert observed == {"negated/neg.go": True, "nospace/ns.go": True,
                        "override/ov.go": True, "ignored/ig.go": False}


def test_a_func_types_parameter_never_takes_the_name_of_an_import_it_shadows(tmp_path):
    """A `func(...)` written as a TYPE has no body, so its parameter names declare
    nothing. Three shapes put a `{` after such a type where a body's `{` would sit -- a
    result type's own brace, a composite literal's, and an `interface{}` result's -- and
    in each the parameter is named `store`, exactly like the package the file imports.

    This is the shape that reaches idiomatic Go: `func Middleware() func(store *store.Store)
    error {` is ordinary middleware, so this is not a rare spelling. If the parameter binds,
    `store.Open()` reads as a method call on a local value, which this scan correctly HOLDS
    rather than guesses -- and a held call draws no row, so the edge vanishes with no red
    anywhere.

    `plain.go` is the POSITIVE COMPANION: the same call with no func type in the file,
    whose row is drawn. It proves the module, the import and the call all resolve, so
    the other three files' missing rows are a statement about the func TYPE and nothing
    else. All four states are asserted together so one red names every wrong file."""
    _write(tmp_path, "go.mod", _GO_MOD_M)
    _write(tmp_path, "store/store.go",
           "package store\n\ntype Store struct{}\n\nfunc Open() int {\n\treturn 1\n}\n")
    header = 'package app\n\nimport "example.test/m/store"\n\n'
    # each call sits INSIDE the region the mis-taken brace would scope, because a binding
    # that ends at that brace's partner cannot shadow anything written after it
    _write(tmp_path, "app/result.go",
           header + "func Middleware() func(store *store.Store) error {\n"
           "\t_ = store.Open()\n\treturn nil\n}\n")
    _write(tmp_path, "app/literal.go",
           header + "var handlers = []func(store *store.Store) error{\n"
           "\tfunc(s *store.Store) error {\n\t\t_ = store.Open()\n\t\treturn nil\n\t},\n}\n")
    _write(tmp_path, "app/iface.go",
           header + "func Build(cb func(store *store.Store) interface{}) int {\n"
           "\treturn store.Open()\n}\n")
    _write(tmp_path, "app/plain.go",
           header + "func usePlain() int {\n\treturn store.Open()\n}\n")
    _, art = _artifacts(tmp_path)
    drawn = {row["caller_unit"] for row in art["calls"]
             if row["callee_unit"] == "store/store.go"}
    observed = {caller: caller in drawn for caller in
                ("app/result.go", "app/literal.go", "app/iface.go", "app/plain.go")}
    assert observed == {"app/result.go": True, "app/literal.go": True,
                        "app/iface.go": True, "app/plain.go": True}


def test_range_and_type_switch_headers_each_bind_their_own_name(tmp_path):
    """The two header forms that bind at the BRACE of their body rather than at a `;` -- a
    range clause and a type-switch guard -- each declare a name for that body. (A select
    case binds at its colon; the pin with the call on the case's own line holds that.)

    A reader that bound these names only at the end of their statement would bind them
    after the body has closed, leaving the body's own call unbound. Its red is obtained by
    disabling the brace stop of the statement-end walk.

    `check` is the bound name in both bodies, so neither may draw a row to the package's
    own `check`, and `pick()` draws its row as the positive companion -- without which an
    empty row set would satisfy the assertion on a tree that scanned nothing."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "a/check.go", _PACKAGE_CHECK)
    _write(tmp_path, "a/pick.go", _PACKAGE_PICK)
    _write(tmp_path, "a/use.go",
           "package a\n\nfunc Ranged(fns []func(int) bool) {\n"
           "\tfor _, check := range fns {\n\t\t_ = check(1)\n\t}\n}\n\n"
           "func Switched(v interface{}) {\n\tswitch check := v.(type) {\n"
           "\tcase func(int) bool:\n\t\t_ = check(1)\n\t}\n}\n\n"
           "func Used() {\n\t_ = pick()\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "a/use.go") == [("a/use.go", "a/pick.go")]


def test_a_multi_line_literal_on_a_short_declarations_right_side_sees_the_package_name(tmp_path):
    """Go brings a `:=` name into scope only AFTER its statement, so a func literal on the
    right side cannot see the name being declared -- `check := func(...) { check(1) }`
    calls the PACKAGE's `check`, and the row is drawn.

    The statement does not end until the literal's closing brace, even though that brace
    sits on a line after the one the statement started on, so `check` stays unbound until
    then and the call inside the literal reaches the package function. The assertion is a
    PRESENCE, so it cannot pass on a tree that scanned nothing."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "a/check.go", _PACKAGE_CHECK)
    _write(tmp_path, "a/pick.go", _PACKAGE_PICK)
    _write(tmp_path, "a/use.go",
           "package a\n\nfunc Run() bool {\n\tcheck := func(n int) bool {\n"
           "\t\treturn check(n)\n\t}\n\t_ = pick()\n\treturn check(1)\n}\n")
    _, art = _artifacts(tmp_path)
    assert set(_calls(art, "a/use.go")) == {("a/use.go", "a/check.go"),
                                            ("a/use.go", "a/pick.go")}


# ===========================================================================
# A local const, a func type nothing names, and a grouped declaration's inner
# lines: three more places a name is or is not bound. Each pin scans the
# package `store`, or the package `a`, beside callers that differ in one shape.
# ===========================================================================

_STORE = ("package store\n\ntype Store struct{}\n\ntype Mode int\n\n"
          "func (m Mode) String() string {\n\treturn \"mode\"\n}\n\n"
          "func String() string {\n\treturn \"package\"\n}\n\n"
          "func Open() int {\n\treturn 1\n}\n\n"
          "func (s *Store) Describe() int {\n\treturn 2\n}\n\n"
          "func Describe() int {\n\treturn 3\n}\n")
_IMPORT_STORE = 'import "example.test/m/store"\n\n'


def _store_callers(root: Path, callers: dict) -> dict:
    """Scan package store beside the given callers and say which of them draw a row into it.

    @param root: the scan root to build (Path)
    @param callers: each caller's repository-relative path and its Go text (dict[str, str])
    @return: per caller path, True when its row to store/store.go is drawn (dict[str, bool])
    """
    _write(root, "go.mod", _GO_MOD_M)
    _write(root, "store/store.go", _STORE)
    for rel, text in callers.items():
        _write(root, rel, text)
    _, art = _artifacts(root)
    # every file with a call row into the package under test
    drawn = {row["caller_unit"] for row in art["calls"]
             if row["callee_unit"] == "store/store.go"}
    return {rel: rel in drawn for rel in callers}


def test_a_local_const_named_like_an_import_makes_its_calls_receiver_calls(tmp_path):
    """`const store = store.Mode(1)` declares a local constant named like the imported
    package, so the `store.String()` after it is a METHOD call on that constant and draws
    no row to the package's own `String` function.

    The declaration's right side still reads the package -- a constant is in scope only
    after its own spec -- and it is a conversion to a type, which draws nothing. So the
    only row this file could draw into the package is the false one.

    The `var` twin is the POSITIVE COMPANION for the binding and binds as it must.
    `plain.go`, with no local of that name, is the companion for the row itself: it proves
    the module, the import and the call all resolve. The three states are asserted
    together so one red names every wrong file."""
    body = "\treturn store.String()\n}\n"
    callers = {
        "app/constant.go": ("package app\n\n" + _IMPORT_STORE + "func RunConstant() string {\n"
                            "\tconst store = store.Mode(1)\n" + body),
        "app/variable.go": ("package app\n\n" + _IMPORT_STORE + "func RunVariable() string {\n"
                            "\tvar store = store.Mode(1)\n" + body),
        "app/plain.go": "package app\n\n" + _IMPORT_STORE + "func usePlain() string {\n" + body,
    }
    assert _store_callers(tmp_path, callers) == {
        "app/constant.go": False, "app/variable.go": False, "app/plain.go": True}


def test_an_unnamed_parameter_of_func_type_binds_none_of_that_types_parameter_names(tmp_path):
    """`func Build(func(store *store.Store) interface{}) int` takes ONE unnamed parameter,
    a func TYPE, and that type's own parameter is named `store`. A type has no body, so the
    name declares nothing and `store.Open()` in Build's body is a call into the package.

    The `{` of the `interface{}` result is the brace a reader can mistake for a body. All
    that stands before this `func` is the parameter list's own paren -- exactly where a
    func LITERAL passed as an argument stands -- so what precedes the keyword cannot tell
    the two apart; only whose brace it is can.

    `literal.go` holds that other reading and guards it: there the `func` IS a literal, its
    parameter `store` does bind, and `store.Describe()` inside it is a method call that
    draws nothing. `plain.go` is the POSITIVE COMPANION for the row."""
    callers = {
        "app/unnamed.go": ("package app\n\n" + _IMPORT_STORE
                           + "func Build(func(store *store.Store) interface{}) int {\n"
                           "\treturn store.Open()\n}\n"),
        "app/literal.go": ("package app\n\n" + _IMPORT_STORE
                           + "func apply(f func(*store.Store) interface{}) interface{} {\n"
                           "\treturn f(nil)\n}\n\nfunc UseLiteral() interface{} {\n"
                           "\treturn apply(func(store *store.Store) interface{} {\n"
                           "\t\treturn store.Describe()\n\t})\n}\n"),
        "app/plain.go": ("package app\n\n" + _IMPORT_STORE
                         + "func usePlain() int {\n\treturn store.Open()\n}\n"),
    }
    assert _store_callers(tmp_path, callers) == {
        "app/unnamed.go": True, "app/literal.go": False, "app/plain.go": True}


def test_a_field_line_inside_a_grouped_declaration_declares_no_local(tmp_path):
    """Inside a `var ( ... )` group, `cfg struct {` opens a struct TYPE whose body runs
    over the next lines. `check int` there is a FIELD, not a spec of the group, so it
    declares no local and the `check(1)` after the group still calls the package's `check`.

    The one-line twin -- `cfg struct{ check int }` -- is the POSITIVE COMPANION, so a red
    on the spread arm speaks only about a body laid over the
    group's own lines. A grouped TYPE with the same body is the third arm: its field
    declares nothing either. Every arm must draw BOTH rows, so none can pass on a tree
    that scanned nothing."""
    tail = "\t_ = pick()\n\treturn check(1)\n}\n"
    sources = {
        "spread": ("package a\n\nfunc Run() bool {\n\tvar (\n\t\tcfg struct {\n"
                   "\t\t\tcheck int\n\t\t}\n\t)\n\t_ = cfg\n" + tail),
        "one_line": ("package a\n\nfunc Run() bool {\n\tvar (\n"
                     "\t\tcfg struct{ check int }\n\t)\n\t_ = cfg\n" + tail),
        "typed": ("package a\n\nfunc Run() bool {\n\ttype (\n\t\tpoint struct {\n"
                  "\t\t\tcheck int\n\t\t}\n\t)\n\t_ = point{}\n" + tail),
    }
    both_rows = [("a/use.go", "a/check.go"), ("a/use.go", "a/pick.go")]
    observed = {}
    for arm, source in sources.items():
        root = tmp_path / arm
        _write(root, "go.mod", _GO_MOD)
        _write(root, "a/check.go", _PACKAGE_CHECK)
        _write(root, "a/pick.go", _PACKAGE_PICK)
        _write(root, "a/use.go", source)
        _, art = _artifacts(root)
        observed[arm] = sorted(_calls(art, "a/use.go"))
    assert observed == {"spread": both_rows, "one_line": both_rows, "typed": both_rows}


# ===========================================================================
# The import block's line forms, and the name an import binds when nothing in
# the repository states it.
# ===========================================================================

def test_an_import_block_on_one_line_and_a_spec_on_its_opening_line_are_read(tmp_path):
    """`import ("fmt"; "example.test/m/lib")` is a whole block on ONE line, its specs
    separated by `;`, and `import ("example.test/m/other"` puts a spec on the line that
    opens its block. Each in-module spec binds its package, so both calls draw.

    Both rows are PRESENCES, so the assertion cannot pass on a tree that scanned nothing;
    and the `fmt` call counts as held outside the module, which is the third spec read."""
    _write(tmp_path, "go.mod", _GO_MOD_M)
    _write(tmp_path, "lib/lib.go", "package lib\n\nfunc Helper() int {\n\treturn 1\n}\n")
    _write(tmp_path, "other/o.go", "package other\n\nfunc Thing() int {\n\treturn 2\n}\n")
    _write(tmp_path, "main.go",
           'package main\n\nimport ("fmt"; "example.test/m/lib")\n\n'
           'import ("example.test/m/other"\n)\n\n'
           "func run() int {\n\tfmt.Println(1)\n\treturn lib.Helper() + other.Thing()\n}\n")
    _, art = _artifacts(tmp_path)
    assert sorted(_calls(art, "main.go")) == [("main.go", "lib/lib.go"),
                                              ("main.go", "other/o.go")]
    assert art["coverage"][edges.GO_CALL_EXTERNAL_HELD] == 1


def test_a_name_an_external_path_only_suggests_never_takes_an_in_module_imports_name(tmp_path):
    """`other.example/api/v2` lies outside the module, so nothing in the repository states
    the name its package declares: its path SUGGESTS `api`, the element before the version,
    and `v2`. `example.test/m/api` is inside the module and its package clause STATES `api`.
    A stated name is never given up to a suggested one, so `api.Fetch()` draws into the
    module's own package and only `v2.Fetch()` is held as a call outside it.

    The row is a PRESENCE and the count is exact, so the two halves check each other: were
    the suggestion to take `api`, the row would vanish and the count would read 2."""
    _write(tmp_path, "go.mod", _GO_MOD_M)
    _write(tmp_path, "api/a.go", "package api\n\nfunc Fetch() int {\n\treturn 1\n}\n")
    _write(tmp_path, "main.go",
           'package main\n\nimport (\n\t"example.test/m/api"\n\t"other.example/api/v2"\n)\n\n'
           "func run() int {\n\treturn api.Fetch() + v2.Fetch()\n}\n")
    _, art = _artifacts(tmp_path)
    assert _calls(art, "main.go") == [("main.go", "api/a.go")]
    assert art["coverage"][edges.GO_CALL_EXTERNAL_HELD] == 1


# ===========================================================================
# The build constraint, header by header. Every expectation below is the go
# tool's own answer for that header: True when `go list` takes the file into
# some default build (GoFiles under GOOS=linux or GOOS=windows), False when
# every default build leaves it out (IgnoredGoFiles under both).
# ===========================================================================

_BYTE_ORDER_MARK = chr(0xFEFF)


def _constrained(name: str, header: str) -> str:
    """Return a one-function Go file for package `name` under the given header.

    @param name: the package clause's name (str)
    @param header: the text placed directly above the package clause (str)
    @return: the file's text (str)
    """
    return f"{header}package {name}\n\nfunc Helper() int {{\n\treturn 1\n}}\n"


def _constraint_rows(root: Path, sources: dict) -> tuple:
    """Scan a module of one-file packages and say which of them main.go's calls reach.

    Logic: each entry becomes the directory `<name>/` holding `sub.go`; main.go imports
    every directory and calls its `Helper`. A file the scan leaves out defines nothing, so
    its row is absent; a file the scan reads draws its row.

    @param root: the scan root to build (Path)
    @param sources: per package name, the whole text of its `sub.go` (dict[str, str])
    @return: (per name, True when the row to its file is drawn; the edges artifact) (tuple)
    """
    _write(root, "go.mod", _GO_MOD_M)
    for name, text in sources.items():
        _write(root, f"{name}/sub.go", text)
    # one import spec and one call per package, in the table's own order
    imports = "".join(f'\t"example.test/m/{name}"\n' for name in sources)
    calls = "".join(f"\t_ = {name}.Helper()\n" for name in sources)
    _write(root, "main.go",
           f"package main\n\nimport (\n{imports})\n\nfunc run() {{\n{calls}}}\n")
    _, art = _artifacts(root)
    drawn = set(_calls(art, "main.go"))
    return {name: ("main.go", f"{name}/sub.go") in drawn for name in sources}, art


def test_every_build_constraint_the_scan_already_reads_as_the_go_tool_does_stays_read(
        tmp_path):
    """Twenty-two headers whose answer is already the go tool's, both directions in one
    scan: a file some default build compiles draws its row, and a file no default build
    compiles draws none. A reader that learns the constraint grammar must keep every one.

    The table is its own companion -- the built rows prove the tree scanned and resolved,
    which is what makes each absent row a statement about the constraint above it."""
    table = {
        "bare_ignore": ("//go:build ignore\n\n", False),
        "ignore_and_a_tag": ("//go:build ignore && linux\n\n", False),
        "ignore_or_a_tag": ("//go:build ignore || linux\n\n", True),
        "not_ignore": ("//go:build !ignore\n\n", True),
        "a_group_or_a_tag": ("//go:build (ignore && linux) || !linux\n\n", True),
        "plus_ignore": ("// +build ignore\n\n", False),
        "plus_comma": ("// +build ignore,linux\n\n", False),
        "plus_space": ("// +build ignore linux\n\n", True),
        "plus_two_lines": ("// +build ignore\n// +build linux\n\n", False),
        "plus_not_ignore": ("// +build !ignore\n\n", True),
        "plus_not_an_unreadable_name": ("// +build !bad-tag\n\n", True),
        "inside_a_block_comment": ("/*\n//go:build ignore\n*/\n\n", True),
        "after_a_byte_order_mark": (_BYTE_ORDER_MARK + "//go:build ignore\n\n", False),
        "below_a_comment": ("// Copyright line.\n\n//go:build ignore\n\n", False),
        "plus_then_a_comment_line": ("// +build ignore\n// a second comment line\n\n", False),
        "no_blank_line_under_it": ("//go:build ignore\n", False),
        "plus_with_no_space": ("//+build ignore\n\n", False),
        "keyword_run_into_a_word": ("//go:buildignore\n\n", True),
        "plus_lines_a_blank_apart": ("// +build linux\n\n// +build ignore\n\n", False),
        "plus_then_a_block_comment": ("// +build ignore\n\n/* block */\n\n", False),
    }
    sources = {name: _constrained(name, header) for name, (header, _built) in table.items()}
    expected = {name: built for name, (_header, built) in table.items()}
    # a constraint written BELOW the package clause is an ordinary comment
    sources["below_the_clause"] = ("package below_the_clause\n\n//go:build ignore\n\n"
                                   "func Helper() int {\n\treturn 1\n}\n")
    expected["below_the_clause"] = True
    # the same header with every line ending CR-LF
    sources["crlf"] = _constrained("crlf", "//go:build ignore\n\n").replace("\n", "\r\n")
    expected["crlf"] = False
    observed, _art = _constraint_rows(tmp_path, sources)
    assert observed == expected


def test_the_build_constraint_is_read_as_the_go_tool_reads_it_past_a_word_search(tmp_path):
    """Eight headers a search for the word `ignore` answers wrongly, in both directions.

    Left out by every default build, and so drawing no row: `ignore && (a || b)`, whose
    `||` sits inside the group; a `//go:build` line that is indented; and four `// +build`
    lines the old syntax cannot read as tags -- a doubled `!`, an empty term after a comma,
    no option at all, a name holding a hyphen -- each of which the tool reads as the tag
    nobody sets. Built, and so drawing a row: a `// +build ignore` line with a block
    comment directly above it or directly below it, which is no constraint at all.

    `unconstrained` and `bare_ignore` are the POSITIVE COMPANIONS, one per direction, so a
    red here is about these eight headers and not about a
    tree that failed to scan or a drop that stopped working."""
    table = {
        "ignore_and_a_group": ("//go:build ignore && (linux || !linux)\n\n", False),
        "indented": ("\t//go:build ignore\n\n", False),
        "plus_doubled_negation": ("// +build !!linux\n\n", False),
        "plus_empty_term": ("// +build linux,\n\n", False),
        "plus_no_option": ("// +build\n\n", False),
        "plus_unreadable_name": ("// +build bad-tag\n\n", False),
        "plus_under_a_block_comment": ("/* note */\n// +build ignore\n\n", True),
        "plus_over_a_block_comment": ("// +build ignore\n/* block */\n\n", True),
        "unconstrained": ("", True),
        "bare_ignore": ("//go:build ignore\n\n", False),
    }
    sources = {name: _constrained(name, header) for name, (header, _built) in table.items()}
    observed, _art = _constraint_rows(tmp_path, sources)
    assert observed == {name: built for name, (_header, built) in table.items()}


def test_a_file_whose_build_constraint_cannot_be_read_is_kept_and_counted(tmp_path):
    """Two `//go:build` lines in one header, an expression that stops mid-way, and one
    followed by text the grammar has no place for: the go tool reports an error for each
    and lists the file as neither built nor ignored. The scan KEEPS such a file -- leaving
    it out would hide its functions and calls on the strength of a line nobody could read
    -- and publishes how many it kept, beside the sentence that says so.

    `bare_ignore` is the companion in both halves: a constraint that CAN be read and never
    holds is still left out, and is not counted among the unreadable."""
    sources = {
        "two_build_lines": _constrained("two_build_lines",
                                        "//go:build ignore\n//go:build linux\n\n"),
        "cut_short": _constrained("cut_short", "//go:build ignore &&\n\n"),
        "stray_text": _constrained("stray_text", "//go:build ignore // note\n\n"),
        "bare_ignore": _constrained("bare_ignore", "//go:build ignore\n\n"),
    }
    observed, art = _constraint_rows(tmp_path, sources)
    assert observed == {"two_build_lines": True, "cut_short": True, "stray_text": True,
                        "bare_ignore": False}
    assert art["coverage"][edges.GO_CALL_CONSTRAINT_UNREAD] == 3
    prefix = edges.GO_CALL_CONSTRAINT_UNREAD_SENTENCE_PREFIX
    assert sum(1 for sentence in art["coverage"]["blind"] if sentence.startswith(prefix)) == 1


def test_a_scan_with_no_unreadable_constraint_publishes_that_count_at_zero(tmp_path):
    """A scan holding Go files publishes the unread-constraint count at zero when no file
    carries one, and ships no sentence for it -- an absent key and a zero are different
    claims, and only the zero is a measurement. Once nonzero, the cause renders one
    sentence quoting the same cell, tagged for Go."""
    _write(tmp_path, "go.mod", _GO_MOD)
    _write(tmp_path, "a.go", "package main\n\nfunc run() int {\n\treturn Compute()\n}\n")
    _write(tmp_path, "b.go", "package main\n\nfunc Compute() int {\n\treturn 1\n}\n")
    _, art = _artifacts(tmp_path)
    prefix = edges.GO_CALL_CONSTRAINT_UNREAD_SENTENCE_PREFIX
    assert art["coverage"][edges.GO_CALL_CONSTRAINT_UNREAD] == 0
    assert not any(sentence.startswith(prefix) for sentence in art["coverage"]["blind"])
    sentences = edges.go_call_blind_sentences({edges.GO_CALL_CONSTRAINT_UNREAD: 2})
    assert len(sentences) == 1
    assert sentences[0].startswith(prefix)
    assert "2" in sentences[0]
    assert sentences[0].langs == frozenset({"go"})


# ===========================================================================
# A func literal behind a keyword, a group spec whose value runs over lines, a
# const that repeats the spec above it, a value's continuation line, and build
# constraints at the edges of what the go tool reads.
# ===========================================================================

def test_a_func_literal_called_in_a_switch_header_binds_its_parameter(tmp_path):
    """`switch func(check func(int) bool) bool { return check(v) }(pick()) {` calls a func
    LITERAL on the spot. Its parameter `check` is bound inside its body, so `check(v)`
    there calls the parameter and draws NO row to the package's own `check`.

    The twin assigns the same literal's result first and switches on the variable, so the
    two files differ only in what stands before the `func` keyword -- `switch`, or `:=`.
    Both must draw the `pick()` row alone."""
    literal = "func(check func(int) bool) bool { return check(v) }(pick())"
    in_header = ("package a\n\nfunc Run(v int) int {\n\tswitch " + literal + " {\n"
                 "\tcase true:\n\t\treturn 1\n\t}\n\treturn 0\n}\n")
    assigned = ("package a\n\nfunc Run(v int) int {\n\tok := " + literal + "\n"
                "\tswitch ok {\n\tcase true:\n\t\treturn 1\n\t}\n\treturn 0\n}\n")
    subject_root, companion_root = _two_arm_roots(tmp_path, in_header, assigned)
    expected = [("a/use.go", "a/pick.go")]
    _, companion_art = _artifacts(companion_root)
    assert _calls(companion_art, "a/use.go") == expected
    _, subject_art = _artifacts(subject_root)
    assert _calls(subject_art, "a/use.go") == expected


def test_a_func_literal_after_return_go_or_defer_binds_its_parameter(tmp_path):
    """A func literal written after `return`, `go` or `defer` has a body, so its parameter
    `store` is bound there and `store.Describe()` inside is a method call on it, drawing no
    row into the package `store`.

    `plain.go` is the POSITIVE COMPANION: the same call with no literal in the file draws
    its row, so the three absences are statements about the literal's parameter. A reader
    that took every `func` keyword for a type would bind none of the three and draw all
    three rows."""
    head = "package app\n\n" + _IMPORT_STORE
    callers = {
        "app/returned.go": (head + "func Middleware() func(*store.Store) int {\n"
                            "\treturn func(store *store.Store) int {\n"
                            "\t\treturn store.Describe()\n\t}\n}\n"),
        "app/spawned.go": (head + "func Spawn() {\n\tgo func(store *store.Store) {\n"
                           "\t\t_ = store.Describe()\n\t}(nil)\n}\n"),
        "app/deferred.go": (head + "func Later() {\n\tdefer func(store *store.Store) {\n"
                            "\t\t_ = store.Describe()\n\t}(nil)\n}\n"),
        "app/plain.go": head + "func usePlain() int {\n\treturn store.Describe()\n}\n",
    }
    assert _store_callers(tmp_path, callers) == {
        "app/returned.go": False, "app/spawned.go": False, "app/deferred.go": False,
        "app/plain.go": True}


def test_a_group_specs_value_over_several_lines_sees_the_package_name(tmp_path):
    """Inside `var ( check = func(n int) bool { ... } )` the name `check` is in scope only
    after its spec, as with `:=`. So the `check(n)` in the literal's body, on the lines
    below the spec's first, calls the PACKAGE's `check` and draws its row.

    The single-form twin -- `var check = func(n int) bool { ... }` -- binds at the end of
    its statement, and the two files differ only in the group's parentheses. The
    assertion is a presence of both rows, so it cannot pass on a tree that scanned nothing."""
    literal = "check = func(n int) bool {\n\t\t\treturn check(n)\n\t\t}\n"
    tail = "\t_ = pick()\n\treturn check(1)\n}\n"
    grouped = "package a\n\nfunc Run() bool {\n\tvar (\n\t\t" + literal + "\t)\n" + tail
    single = "package a\n\nfunc Run() bool {\n\tvar " + literal + tail
    subject_root, companion_root = _two_arm_roots(tmp_path, grouped, single)
    expected = [("a/use.go", "a/check.go"), ("a/use.go", "a/pick.go")]
    _, companion_art = _artifacts(companion_root)
    assert sorted(_calls(companion_art, "a/use.go")) == expected
    _, subject_art = _artifacts(subject_root)
    assert sorted(_calls(subject_art, "a/use.go")) == expected
    # the `check(1)` after the declaration reaches the local in both files: one call held
    # as shadowed. A reader that never bound the spec would draw the same rows and hold none
    assert companion_art["coverage"][edges.GO_CALL_SHADOWED] == 1
    assert subject_art["coverage"][edges.GO_CALL_SHADOWED] == 1


def test_a_const_that_repeats_the_spec_above_it_binds_its_name(tmp_path):
    """In a `const ( ... )` group a line holding only a name repeats the spec above it, so
    `store` on its own line declares a constant named like the imported package. The
    `store.String()` after the group is then a method call on that constant and draws no
    row into the package.

    `spelled.go` writes the same constant with its own `=` and is the POSITIVE COMPANION
    for the binding; `plain.go` is the companion for the row."""
    head = "package app\n\n" + _IMPORT_STORE
    tail = "\t)\n\t_ = first\n\treturn store.String()\n}\n"
    callers = {
        "app/repeated.go": (head + "func RunRepeated() string {\n\tconst (\n"
                            "\t\tfirst = store.Mode(1)\n\t\tstore\n" + tail),
        "app/spelled.go": (head + "func RunSpelled() string {\n\tconst (\n"
                           "\t\tfirst = store.Mode(1)\n\t\tstore = first\n" + tail),
        "app/plain.go": head + "func usePlain() string {\n\treturn store.String()\n}\n",
    }
    assert _store_callers(tmp_path, callers) == {
        "app/repeated.go": False, "app/spelled.go": False, "app/plain.go": True}


def test_a_values_continuation_line_in_a_var_group_is_a_call_and_no_spec(tmp_path):
    """`ready = pick() != nil &&` ends in an operator, so the next line, `check (1)`,
    continues that value: it is a call of the package's `check`, written with a blank
    before its paren, and it declares nothing.

    The twin writes the call without the blank, so the two files differ only in that
    blank: a name, a blank and a paren on a continuation line must not be taken for a
    spec whose type opens with a parenthesis."""
    spaced = "package a\n\nvar (\n\tready = pick() != nil &&\n\t\tcheck (1)\n)\n"
    tight = "package a\n\nvar (\n\tready = pick() != nil &&\n\t\tcheck(1)\n)\n"
    subject_root, companion_root = _two_arm_roots(tmp_path, spaced, tight)
    expected = [("a/use.go", "a/check.go"), ("a/use.go", "a/pick.go")]
    _, companion_art = _artifacts(companion_root)
    assert sorted(_calls(companion_art, "a/use.go")) == expected
    _, subject_art = _artifacts(subject_root)
    assert sorted(_calls(subject_art, "a/use.go")) == expected


def test_the_build_constraint_is_read_as_the_go_tool_reads_its_edge_cases(tmp_path):
    """Three headers at the edges of the go tool's reader, each with the tool's own answer.

    A `// +build` line of more than a hundred joins -- its commas and the gaps between its
    options, counted together -- is one the tool refuses to read, and a refused old-syntax
    line constrains nothing: the file is BUILT, whether the joins are commas or blanks. A
    line of exactly a hundred joins is read, and leaves its file out. Any white space may
    stand between `//go:build` and its expression, a form feed included: the file is left
    out. A tag holds letters, decimal digits, `_` and `.` only, so `linux` followed by a
    superscript two is an expression the tool rejects: the file is KEPT and counted among
    the unreadable. `unconstrained` and `bare_ignore` are the companions, one per direction."""
    table = {
        "plus_over_a_hundred_terms": ("// +build ignore" + ",linux" * 101 + "\n\n", True),
        "plus_a_hundred_comma_joins": ("// +build ignore" + ",linux" * 100 + "\n\n", False),
        "plus_a_hundred_blank_joins": ("// +build ignore" + " ignore" * 100 + "\n\n", False),
        "plus_over_a_hundred_blank_joins": ("// +build ignore" + " ignore" * 101 + "\n\n", True),
        "form_feed_after_the_marker": ("//go:build" + chr(12) + "ignore\n\n", False),
        "superscript_in_a_tag": ("//go:build linux" + chr(0xB2) + "\n\n", True),
        "unconstrained": ("", True),
        "bare_ignore": ("//go:build ignore\n\n", False),
    }
    sources = {name: _constrained(name, header) for name, (header, _built) in table.items()}
    observed, art = _constraint_rows(tmp_path, sources)
    assert observed == {name: built for name, (_header, built) in table.items()}
    assert art["coverage"][edges.GO_CALL_CONSTRAINT_UNREAD] == 1


def test_a_deeply_nested_build_constraint_is_read_and_never_stops_the_scan(tmp_path):
    """Four hundred nested parentheses around `ignore` are an expression the go tool reads:
    the file is left out. Four hundred that never close are one it rejects: the file is
    kept and counted. Either way the scan completes -- depth is no reason to stop.

    `shallow` nests forty deep and is the companion for the closed form; `unconstrained`
    and `bare_ignore` are the companions for the tree."""
    sources = {
        "deep_closed": _constrained("deep_closed",
                                    "//go:build " + "(" * 400 + "ignore" + ")" * 400 + "\n\n"),
        "deep_unclosed": _constrained("deep_unclosed", "//go:build " + "(" * 400 + "\n\n"),
        "shallow": _constrained("shallow", "//go:build " + "(" * 40 + "ignore" + ")" * 40 + "\n\n"),
        "unconstrained": _constrained("unconstrained", ""),
        "bare_ignore": _constrained("bare_ignore", "//go:build ignore\n\n"),
    }
    observed, art = _constraint_rows(tmp_path, sources)
    assert observed == {"deep_closed": False, "deep_unclosed": True, "shallow": False,
                        "unconstrained": True, "bare_ignore": False}
    assert art["coverage"][edges.GO_CALL_CONSTRAINT_UNREAD] == 1


# ===========================================================================
# A spec that follows a string-valued spec, and build constraints at the two
# limits the go tool sets itself: what it counts as white space, and how many
# operands it reads.
# ===========================================================================

def test_a_spec_after_a_string_valued_spec_in_a_var_group_binds_its_name(tmp_path):
    """Inside `var ( ... )`, `check = pick()` on the line after `label = "x"` is a spec of
    its own: the string ends the statement above it. So `check` is a local, and the
    `check(1)` after the group calls that local and draws no row to the package's `check`.

    A string is blank, quotes included, in the view the spec reader works on, so to that
    reader the line above ends in `=` and blanks. The twin writes a number where the string
    stands and the two files differ in nothing else: a reader that took a line ending in
    blanks for an unfinished statement would refuse the spec in one file only. Both must
    draw the `pick()` row alone -- a presence, so neither passes on a tree that scanned
    nothing."""
    tail = "\t\tcheck = pick()\n\t)\n\t_ = label\n\treturn check(1)\n}\n"
    after_a_string = 'package a\n\nfunc Run() bool {\n\tvar (\n\t\tlabel = "x"\n' + tail
    after_a_number = "package a\n\nfunc Run() bool {\n\tvar (\n\t\tlabel = 1\n" + tail
    subject_root, companion_root = _two_arm_roots(tmp_path, after_a_string, after_a_number)
    expected = [("a/use.go", "a/pick.go")]
    _, companion_art = _artifacts(companion_root)
    assert _calls(companion_art, "a/use.go") == expected
    _, subject_art = _artifacts(subject_root)
    assert _calls(subject_art, "a/use.go") == expected


def test_a_spec_after_a_spec_closed_by_a_semicolon_in_a_var_group_binds_its_name(tmp_path):
    """Go lets a statement end in a written `;`. Inside `var ( ... )`, with `label = 1;`
    ending its line in that semicolon, `check = pick()` on the next line is a spec of its
    own, so `check` is a local and the `check(1)` after the group draws no row to the
    package's `check`.

    The twin leaves the semicolon out and the two files differ in nothing else: a reader
    that took a line ending in `;` for an unfinished statement would refuse the spec in one
    file only. Both must draw the `pick()` row alone -- a presence, so neither passes on a
    tree that scanned nothing."""
    tail = "\t\tcheck = pick()\n\t)\n\t_ = label\n\treturn check(1)\n}\n"
    with_semicolon = "package a\n\nfunc Run() bool {\n\tvar (\n\t\tlabel = 1;\n" + tail
    without_one = "package a\n\nfunc Run() bool {\n\tvar (\n\t\tlabel = 1\n" + tail
    subject_root, companion_root = _two_arm_roots(tmp_path, with_semicolon, without_one)
    expected = [("a/use.go", "a/pick.go")]
    _, companion_art = _artifacts(companion_root)
    assert _calls(companion_art, "a/use.go") == expected
    _, subject_art = _artifacts(subject_root)
    assert _calls(subject_art, "a/use.go") == expected


def test_a_separator_character_and_a_thousand_operands_are_read_as_the_go_tool_reads_them(
        tmp_path):
    """Two limits the go tool sets itself, each row with the tool's own answer.

    The character U+001C is white space to Python and none to the go tool: written between
    `//go:build` and `ignore` it leaves the tool no constraint line at all, so the file is
    BUILT. An expression of a thousand operands is read: one whose every operand is
    `ignore` leaves its file out, and one whose operands name a real platform and are
    joined by `||` keeps it. One of a thousand and one is refused as too large, whether its
    operands are joined by `&&` or nested in parentheses: the file is KEPT and counted
    among the unreadable.

    A header this long would by itself have the scan set its file aside as machine-made,
    before any constraint is read, so every file here carries a body of ordinary lines that
    keeps it in the scan. `a_thousand_live_operands` is the POSITIVE COMPANION for that: a
    file under a header just as long is read and its row drawn. `unconstrained` and
    `bare_ignore` are the companions for the tree, one per direction."""
    nested = "(" * 1000 + "ignore" + ")" * 1000
    table = {
        "separator_after_the_marker": ("//go:build" + chr(0x1C) + "ignore\n\n", True),
        "a_thousand_operands": ("//go:build ignore" + " && ignore" * 999 + "\n\n", False),
        "a_thousand_live_operands": ("//go:build linux" + " || linux" * 999 + "\n\n", True),
        "a_thousand_and_one_joined": ("//go:build ignore" + " && ignore" * 1000 + "\n\n", True),
        "a_thousand_and_one_nested": ("//go:build " + nested + "\n\n", True),
        "unconstrained": ("", True),
        "bare_ignore": ("//go:build ignore\n\n", False),
    }
    # ordinary lines after the function, enough of them to bring each file's average line
    # length under the scan's measure of a machine-made file
    body = "// an ordinary line\n" * 80
    sources = {name: _constrained(name, header) + body
               for name, (header, _built) in table.items()}
    observed, art = _constraint_rows(tmp_path, sources)
    assert observed == {name: built for name, (_header, built) in table.items()}
    assert art["coverage"][edges.GO_CALL_CONSTRAINT_UNREAD] == 2


# ===========================================================================
# Three more places a statement's end or a func type is read: a raw string
# ending a spec's line, a comment between a type switch's guard and its brace,
# and a func type written after the `chan` keyword.
# ===========================================================================

def test_a_spec_after_a_raw_string_valued_spec_in_a_var_group_binds_its_name(tmp_path):
    """A raw string keeps its backticks in the view the spec reader works on, so a spec
    whose value is one ends its line there in a backtick. A backtick closes a literal and
    a literal ends its statement: `check = pick()` on the next line is a spec of its own,
    `check` is a local, and the `check(1)` after the group draws no row to the package's
    `check`.

    The twin writes a number where the raw string stands and the two files differ in
    nothing else. Both must draw the `pick()` row alone -- a presence, so neither passes on
    a tree that scanned nothing."""
    tail = "\t\tcheck = pick()\n\t)\n\t_ = label\n\treturn check(1)\n}\n"
    after_a_raw_string = "package a\n\nfunc Run() bool {\n\tvar (\n\t\tlabel = `x`\n" + tail
    after_a_number = "package a\n\nfunc Run() bool {\n\tvar (\n\t\tlabel = 1\n" + tail
    subject_root, companion_root = _two_arm_roots(tmp_path, after_a_raw_string, after_a_number)
    expected = [("a/use.go", "a/pick.go")]
    _, companion_art = _artifacts(companion_root)
    assert _calls(companion_art, "a/use.go") == expected
    _, subject_art = _artifacts(subject_root)
    assert _calls(subject_art, "a/use.go") == expected


def test_a_type_switch_guard_with_a_long_comment_before_its_brace_binds_its_name(tmp_path):
    """`switch check := v.(type) /* ... */ {` binds `check` in the switch's body, however
    long the comment between the guard and the brace: the `check(1)` in the case calls the
    switch's own variable and draws no row to the package's `check`.

    A comment is blank in the view the reader works on, so the guard and its brace stand
    more than seventy blanks apart there. The twin leaves the comment out and the two files
    differ in nothing else. Both must draw the `pick()` row alone -- a presence, so neither
    passes on a tree that scanned nothing."""
    head = "package a\n\nfunc Run(v interface{}) {\n\tswitch check := v.(type) "
    body = "{\n\tcase func(int) bool:\n\t\t_ = check(1)\n\t}\n\t_ = pick()\n}\n"
    with_a_comment = head + "/*" + "x" * 70 + "*/ " + body
    without_one = head + body
    subject_root, companion_root = _two_arm_roots(tmp_path, with_a_comment, without_one)
    expected = [("a/use.go", "a/pick.go")]
    _, companion_art = _artifacts(companion_root)
    assert _calls(companion_art, "a/use.go") == expected
    _, subject_art = _artifacts(subject_root)
    assert _calls(subject_art, "a/use.go") == expected


def test_a_func_type_after_the_chan_keyword_binds_none_of_its_parameter_names(tmp_path):
    """`func Feed() chan func(check int) {` returns a channel of functions. The `func` after
    `chan` writes a TYPE, and a type's parameter names declare nothing, so the `check(1)`
    in Feed's body calls the package's `check` and draws its row -- although the brace of
    Feed's own body follows the type on its line.

    The twin returns `chan int` and the two files differ in nothing else. Both must draw
    the row, a presence."""
    body = " {\n\t_ = check(1)\n\treturn nil\n}\n"
    of_funcs = "package a\n\nfunc Feed() chan func(check int)" + body
    of_ints = "package a\n\nfunc Feed() chan int" + body
    subject_root, companion_root = _two_arm_roots(tmp_path, of_funcs, of_ints)
    expected = [("a/use.go", "a/check.go")]
    _, companion_art = _artifacts(companion_root)
    assert _calls(companion_art, "a/use.go") == expected
    _, subject_art = _artifacts(subject_root)
    assert _calls(subject_art, "a/use.go") == expected
