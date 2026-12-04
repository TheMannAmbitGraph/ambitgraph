"""The C++ call lane: a free function draws; a qualified definer is HELD --
in ONE OF TWO buckets, because `"::" in name` conflates two different things.

THE PIN THIS FILE EXISTS FOR, and it asserts BOTH directions because a test
asserting only the draw could not discriminate: a bare call
resolving to an UNQUALIFIED definer draws exactly one edge; change that
definer to a qualified member and the edge becomes a counted HELD, never a
draw.

WHY A CLASS MEMBER IS NEVER DRAWN. `_C_CALL_SITE`'s charset excludes ':' and
'.', so every C++ call site is a BARE name -- `Widget::method(x)` yields
`method`. Resolving that to a member because exactly one member shares the
name is uniqueness standing in for position, which this engine rejects: a tier
built that way draws a real false edge on the engine's own tree. The include
lane's suffix rule does not license it either: there a WRITTEN PATH narrows
the candidates first, so uniqueness only picks among positionally-licensed
survivors. A bare call writes no qualifier.

AND WHY THE HELD POOL IS SPLIT IN TWO. Calling every qualified definer a
"member" is wrong, as measured on the census corpus: 426 of 1433 held names --
26.7% of all function rows, 4.79x the entire drawable pool -- are free
functions at NAMESPACE scope. `shapes::clamp_width` is not a member and a bare
call from inside `namespace shapes` reaches it. Both stay undrawn (the scanner
yields no enclosing frame), but they are unreachable for DIFFERENT REASONS and
a single counter labelled "member" states a false ceiling.
"""
from pathlib import Path

from ambitgraph import edges, symbols as sym
from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory


def _write(root, rel, text):
    p = Path(root) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")
    return p


def _calls(root):
    """END TO END through the real pipeline, fixtures read off disk -- the
    caller loop is not reachable by calling the index builders directly, and
    a hand-built stand-in would pin a reimplementation, not production."""
    cfg = ScanConfig()
    inv = build_inventory(Path(root), cfg)
    art = sym.build_symbols_artifact(Path(root), inv["manifest"], cfg)
    edge_art = edges.build_edges_artifact(Path(root), art, cfg)
    return {(r["caller_unit"], r["callee_unit"]) for r in edge_art["calls"]}


def _file(uid, names, lang="cpp", types=()):
    syms = [{"kind": "function", "name": n} for n in names]
    syms += [{"kind": "class", "name": t} for t in types]
    return {"uid": uid, "lang": lang, "symbols": syms}


def test_an_unqualified_definer_is_drawable():
    drawable, cls, ns = edges.build_cpp_definer_maps(
        [_file("a.cc", ["clamp_width"])])
    assert dict(drawable) == {"clamp_width": {"a.cc"}}
    assert cls == set() and ns == set()


def test_a_class_member_is_held_never_drawable():
    """THE MEMBER CASE. `Widget::parse` must not become a `parse` a bare call
    can reach: a site at namespace scope cannot invoke it.

    REVERT-RED: index members into `drawable` by their final component and
    this goes red with `parse` resolvable -- a fabricated edge."""
    drawable, cls, ns = edges.build_cpp_definer_maps(
        [_file("a.cc", ["Widget::parse"], types=("Widget",))])
    assert dict(drawable) == {}, "a member leaked into the drawing pool"
    assert cls == {"parse"} and ns == set()


def test_a_namespace_free_function_is_not_filed_as_a_member():
    """A NAMESPACE-SCOPE FREE FUNCTION. `shapes::clamp_width` is a
    free function in a namespace -- no class named `shapes` exists -- so it
    must NOT land in the member bucket, whose whole justification ("no
    object, no position") does not apply to it.

    REVERT-RED: collapse the two buckets back to `"::" in name` and this
    goes red -- `clamp_width` reappears under `class_member_held`, a false
    label that states a false ceiling for the lane."""
    drawable, cls, ns = edges.build_cpp_definer_maps(
        [_file("a.cc", ["shapes::clamp_width"])])
    assert dict(drawable) == {}, "still not drawn -- no enclosing frame"
    assert cls == set(), "a namespace function was filed as a member"
    assert ns == {"clamp_width"}


def test_the_split_is_driven_by_corpus_evidence_not_name_shape():
    """THE SHARPEST PIN: the SAME definer name classifies differently
    depending only on whether a type row `Shape` exists in the file set.
    Name shape alone cannot do this, so a revert to `"::" in name` collapses
    both calls to one bucket and goes red on whichever it is not."""
    qualified = ["Shape::area"]
    _, cls_a, ns_a = edges.build_cpp_definer_maps(
        [_file("a.cc", qualified, types=("Shape",))])
    _, cls_b, ns_b = edges.build_cpp_definer_maps(
        [_file("a.cc", qualified)])
    assert (cls_a, ns_a) == ({"area"}, set()), "known type -> member"
    assert (cls_b, ns_b) == (set(), {"area"}), "no such type -> namespace"
    assert cls_a != cls_b, "classification ignored the corpus"


def test_a_nested_class_qualifier_is_still_a_member():
    """The prefix is matched WHOLE, so `ns::Outer::Inner::run` resolves
    against the type row `ns::Outer::Inner` -- nesting depth is not a
    special case, and a prefix match on the last component alone would
    misfile it.

    The method is named `execute`, not `run`: at three characters `run`
    falls below MIN_CALL_NAME_LEN and lands in NEITHER bucket, so the
    fixture would fail for the floor rather than for the nesting it exists
    to test."""
    _, cls, ns = edges.build_cpp_definer_maps(
        [_file("a.cc", ["ns::Outer::Inner::execute"],
               types=("ns::Outer", "ns::Outer::Inner"))])
    assert cls == {"execute"} and ns == set()


def test_a_class_outside_the_corpus_fails_toward_the_counter():
    """STATED LIMIT, pinned so it stays a known direction rather than a
    surprise: a member of a class this corpus never declares looks like a
    namespace function. It inflates a counter and DRAWS NOTHING, which is
    the safe direction for a wrong guess."""
    drawable, cls, ns = edges.build_cpp_definer_maps(
        [_file("a.cc", ["ThirdParty::connect"])])
    assert dict(drawable) == {}, "a wrong guess must never draw"
    assert ns == {"connect"} and cls == set()


def test_a_free_function_beats_a_same_named_member():
    """Position over uniqueness, in that order. The free function is
    drawable and the member is held -- the two never compete."""
    drawable, cls, _ = edges.build_cpp_definer_maps(
        [_file("a.cc", ["parse"]),
         _file("b.cc", ["Widget::parse"], types=("Widget",))])
    assert dict(drawable) == {"parse": {"a.cc"}}
    assert cls == {"parse"}


def test_two_unqualified_definers_are_ambiguous_and_draw_nothing():
    """The standing rule every lane runs on: a name defined in two places is
    dropped rather than guessed at."""
    drawable, _, _ = edges.build_cpp_definer_maps(
        [_file("a.cc", ["parse"]), _file("b.cc", ["parse"])])
    assert drawable["parse"] == {"a.cc", "b.cc"}
    assert len(drawable["parse"]) >= 2, "must not resolve to one of them"


def test_a_type_row_is_never_a_definer():
    """C++'s class/struct/union rows are types, never call targets -- the
    kind filter C's own pool carries, not inherited by accident. They feed
    the CLASSIFIER, which must not silently promote them to definers."""
    files = [{"uid": "a.cc", "lang": "cpp",
              "symbols": [{"kind": "class", "name": "Widget"},
                          {"kind": "struct", "name": "Point"}]}]
    drawable, cls, ns = edges.build_cpp_definer_maps(files)
    assert dict(drawable) == {} and cls == set() and ns == set()


def test_another_languages_definitions_never_enter_the_cpp_pool():
    """THE SEPARATE-POOL POSTURE, and the reason for it: C++'s ordinary
    vocabulary (`size`, `data`, `get`, `begin`) would poison a shared pool
    and SILENTLY DELETE existing edges in every mixed repo -- a
    cross-language regression no single-language corpus can exhibit."""
    files = [_file("a.cc", ["parse"]), _file("b.c", ["parse"], lang="c"),
             _file("c.rb", ["parse"], lang="rb")]
    drawable, _, _ = edges.build_cpp_definer_maps(files)
    assert dict(drawable) == {"parse": {"a.cc"}}, (
        "a non-C++ definition reached the C++ pool")


def test_another_languages_types_never_classify_a_cpp_definer():
    """The classifier obeys the same wall the definer pool does: a Java
    class named `Widget` must not turn C++'s `Widget::parse` into a member.
    Without the lang filter on the TYPE pass this passes by luck."""
    files = [_file("a.cc", ["Widget::parse"]),
             _file("W.java", [], lang="java", types=("Widget",))]
    _, cls, ns = edges.build_cpp_definer_maps(files)
    assert cls == set(), "a non-C++ type row classified a C++ definer"
    assert ns == {"parse"}


def test_the_namespace_tier_draws_a_real_cross_file_edge(tmp_path):
    """THE TIER, END TO END. `helper.cc` defines `shapes::clamp_width`;
    `use.cc` calls a bare `clamp_width` and lives in exactly one namespace,
    `shapes`. Every clause of the rule is satisfied, so the edge draws --
    the 4.79x-larger definer population only the namespace tier reaches.

    REVERT-RED: delete the namespace tier from the caller loop and this
    goes red with zero edges; a lane without that tier draws 53 sites on
    the census corpus where it could draw ~400."""
    _write(tmp_path, "helper.cc",
           "namespace shapes {\nint clamp_width(int w) { return w; }\n}\n")
    _write(tmp_path, "use.cc",
           "namespace shapes {\nint scale(int w) { return clamp_width(w); }\n}\n")
    assert ("use.cc", "helper.cc") in _calls(tmp_path)


def test_a_bare_call_never_reaches_a_DIFFERENT_namespace(tmp_path):
    """THE FALSE-EDGE WINDOW THE SINGLE-NAMESPACE CLAUSE CLOSES, in its
    pure form: the definer is `shapes::clamp_width` and the caller lives in
    `util`. Real unqualified lookup never reaches it, so neither does this
    lane -- uniqueness of the name is NOT a licence to cross a namespace.

    REVERT-RED: key `ns_definers` on the bare final component instead of
    the (prefix, name) PAIR and this goes red with the edge drawn, which is
    the uniqueness tier the module docstring rules out (a unique bare name
    standing in for position) under a new name."""
    _write(tmp_path, "helper.cc",
           "namespace shapes {\nint clamp_width(int w) { return w; }\n}\n")
    _write(tmp_path, "use.cc",
           "namespace util {\nint scale(int w) { return clamp_width(w); }\n}\n")
    assert ("use.cc", "helper.cc") not in _calls(tmp_path)


def test_a_caller_file_in_TWO_namespaces_holds(tmp_path):
    """THE TWO-NAMESPACE CALLER, pinned. `use.cc` carries rows in `util` AND in
    `shapes`, so which namespace the bare call sits in is unknowable from
    file-granular evidence -- `c_call_sites` yields no enclosing frame. It
    holds rather than guesses, even though exactly one definer matches.

    REVERT-RED: drop the `len(prefixes) == 1` clause (let a file's first or
    any namespace stand for the site's) and this goes red with the edge
    drawn -- a bare call inside `util` bound to a `shapes` definer."""
    _write(tmp_path, "helper.cc",
           "namespace shapes {\nint clamp_width(int w) { return w; }\n}\n")
    _write(tmp_path, "use.cc",
           "namespace util {\nint helper(int w) { return w; }\n}\n"
           "namespace shapes {\nint scale(int w) { return clamp_width(w); }\n}\n")
    assert ("use.cc", "helper.cc") not in _calls(tmp_path)


def test_global_scope_rows_make_a_file_multi_namespace(tmp_path):
    """THE STRICT READING, MEASURED not assumed. A file mixing a namespace
    with any FILE-SCOPE definition is ambiguous the same way, so it holds.
    Admitting these recovers 8 call sites of ~400 on the census corpus (2%)
    for a reopened false-edge window -- which is why the cheap strict
    reading is also the right one.

    REVERT-RED: treat only QUALIFIED rows as establishing a namespace
    (ignore global-scope rows) and this goes red with the edge drawn."""
    _write(tmp_path, "helper.cc",
           "namespace shapes {\nint clamp_width(int w) { return w; }\n}\n")
    _write(tmp_path, "use.cc",
           'extern "C" int version(void) { return 1; }\n'
           "namespace shapes {\nint scale(int w) { return clamp_width(w); }\n}\n")
    assert ("use.cc", "helper.cc") not in _calls(tmp_path)


def test_a_class_member_still_never_draws_through_the_new_tier(tmp_path):
    """THE MEMBER RULE IS UNTOUCHED BY THE NAMESPACE TIER. A class member
    is never drawn from a bare call. `shapes::Widget::clamp_width` is a
    member; the caller is in `shapes` and the name is unique. The namespace
    tier must NOT pick it up -- `ns_definers` excludes any definer whose
    qualifier is a corpus type row, which is the whole point of classifying
    by corpus evidence rather than name shape.

    REVERT-RED: drop the `prefix in type_names` exclusion when building
    `ns_definers` and this goes red -- the member becomes drawable and the
    ruled-out uniqueness tier is back, wearing the namespace tier's name.

    THE HEADER IS `.hpp`, NOT `.h`, AND THAT IS LOAD-BEARING. `.h` is in C's
    naming_exts, so a `.h` here is read by the C grammar at brace depth 0
    and mints ZERO rows -- there would be no member to exclude and this
    would pass while testing nothing: written as `.h`, its revert mutation
    stays green."""
    _write(tmp_path, "helper.hpp",
           "namespace shapes {\nclass Widget {\n public:\n"
           "  int clamp_width(int w) { return w; }\n};\n}\n")
    _write(tmp_path, "use.cc",
           "namespace shapes {\nint scale(int w) { return clamp_width(w); }\n}\n")
    assert ("use.cc", "helper.hpp") not in _calls(tmp_path)


def test_the_namespace_prefix_peels_nested_types_in_a_loop(tmp_path):
    """`_cpp_ns_prefix` peels trailing TYPE components in a LOOP, so a
    nested class contributes two components and still resolves to the
    namespace. A single strip would leave `shapes::Outer` as the "namespace"
    and the file would silently look like a different one.

    REVERT-RED: change the `while` to an `if` and this goes red -- the two
    files no longer agree on a namespace and the edge disappears."""
    _write(tmp_path, "helper.cc",
           "namespace shapes {\nint clamp_width(int w) { return w; }\n}\n")
    _write(tmp_path, "use.cc",
           "namespace shapes {\nclass Outer {\n public:\n  class Inner {\n"
           "   public:\n    int scale(int w) { return clamp_width(w); }\n"
           "  };\n};\n}\n")
    assert ("use.cc", "helper.cc") in _calls(tmp_path)


def test_a_constructor_initializer_entry_is_not_a_definition(tmp_path):
    """AT THE PRODUCER. A member initializer is not a function, and the
    LAST entry in a multi-line list carries the body brace -- so the tail
    verdict reads it as a definition and mints `order_`, a member
    VARIABLE. Measured: 28 such rows on the census corpus, 2.1%.

    REVERT-RED: drop the `_CPP_CTOR_INIT_ENTRY_RX` refusal and this goes
    red with `order_` and `uses_` minted as functions."""
    src = ("namespace shapes {\n"
           "RowBuffer::RowBuffer(const Order& o)\n"
           "    : order_(o),\n"
           "      uses_(0),\n"
           "      rows_(order_, &pool_) {}\n"
           "}\n")
    names = {s["name"] for s in sym.extract_cpp_symbols(src)}
    assert not {n for n in names if n.rsplit("::", 1)[-1]
                in {"order_", "uses_", "rows_"}}, (
        "a member initializer was minted as a function: %s" % sorted(names))


def test_an_initializer_entry_never_becomes_a_call_edge(tmp_path):
    """THE CONSEQUENCE, end to end, and the reason the refusal sits at the
    producer: these rows are namespace-qualified, so a lane without the
    namespace tier holds them harmlessly -- that tier makes them DRAWABLE.
    Nine of the 76 pairs it adds on the census corpus are exactly this shape.

    REVERT-RED: drop the refusal and this goes red with the edge drawn.

    BOTH FILES DECLARE THEIR CLASS. Without the `class Block` row, the
    caller's namespace prefix peels to `shapes::Block` rather than `shapes`,
    the prefixes never match, and the edge cannot form for a reason that has
    nothing to do with the refusal -- and the revert sentence above would
    then be FALSE."""
    _write(tmp_path, "mem.cc",
           "namespace shapes {\n"
           "class RowBuffer {\n public:\n  RowBuffer(const Order& o);\n};\n"
           "RowBuffer::RowBuffer(const Order& o)\n"
           "    : uses_(0),\n"
           "      order_(o) {}\n"
           "}\n")
    _write(tmp_path, "block.cc",
           "namespace shapes {\n"
           "int reader(int w) { return order_(w); }\n"
           "}\n")
    assert ("block.cc", "mem.cc") not in _calls(tmp_path)


def test_a_real_definition_after_an_initializer_list_survives(tmp_path):
    """THE MIRROR, and it is not hypothetical: the backward walk ALONE
    swallows eight real definitions on the census corpus -- a destructor such
    as `Pool::~Pool() {`, `int fd() const { return fd_; }` -- by bridging across blanks and
    comma-terminated lines into unrelated code. A producer refusal that
    deletes real rows is worse than the defect it removes.

    THE FIXTURE IS THE CORPUS'S OWN SHAPE, in invented names: the
    whole list on ONE line, which both STARTS with `:` and CLOSES the
    constructor with `{}`.

    REVERT-RED: drop the BARE-IDENTIFIER condition from
    `_cpp_in_ctor_init_list` and this goes red -- the walk skips the blank,
    reaches the one-line opener, and swallows the destructor. Reordering the
    comma check does NOT red this one: `Pool::~Pool` carries a `::`, so
    condition (1) refuses it first. That mutation is pinned instead by
    test_a_bare_constructor_after_a_closed_list_survives, whose subject IS a
    bare identifier -- two conditions, two fixtures, and neither revert
    sentence works on the other's."""
    src = ("namespace shapes {\n"
           "Pool::Pool()\n"
           "    : next_ptr_(nullptr), bytes_used_(0) {}\n"
           "\n"
           "Pool::~Pool() {\n"
           "  delete next_ptr_;\n"
           "}\n"
           "}\n")
    names = {s["name"] for s in sym.extract_cpp_symbols(src)}
    assert "shapes::Pool::~Pool" in names, (
        "the refusal swallowed a real destructor: %s" % sorted(names))
    assert not any(n.endswith("next_ptr_") or n.endswith("bytes_used_")
                   for n in names), "an initializer entry still minted"


def test_a_bare_constructor_after_a_closed_list_survives():
    """THE SAME BUG WHERE THE BARE-IDENTIFIER CONDITION CANNOT MASK IT. An
    in-class constructor overload IS a bare identifier, so condition (1)
    passes it through and only the comma check saves it. Without that check
    `FileGuard()` disappears -- a real constructor, silently.

    REVERT-RED: same mutation as above; this one reds even with the
    bare-identifier condition intact, which is why both fixtures exist."""
    src = ("namespace shapes {\n"
           "class FileGuard {\n"
           " public:\n"
           "  FileGuard(int handle, std::string path)\n"
           "      : handle_(handle), path_(std::move(path)) {}\n"
           "\n"
           "  FileGuard() {}\n"
           "};\n"
           "}\n")
    names = {s["name"] for s in sym.extract_cpp_symbols(src)}
    assert any(n.endswith("FileGuard::FileGuard") for n in names), (
        "a real constructor was swallowed: %s" % sorted(names))
    assert not any(n.endswith("handle_") or n.endswith("path_")
                   for n in names), "an initializer entry still minted"


def test_a_same_line_initializer_list_still_mints_its_constructor(tmp_path):
    """THE REFUSAL'S OWN BOUNDARY, asked as the mirror: a constructor whose
    initializer list sits on the SAME line as its signature must still mint
    the CONSTRUCTOR. `line.find("(")` lands on the signature's paren, so the
    name read is the constructor's and the refusal never sees it.

    REVERT-RED: widen the refusal to any line CONTAINING `: name(` rather
    than one STARTING with it, and this goes red -- the constructor
    disappears and the refusal silently deletes real rows."""
    src = ("namespace shapes {\n"
           "Widget::Widget(int w) : width_(w) {}\n"
           "}\n")
    names = {s["name"] for s in sym.extract_cpp_symbols(src)}
    assert "shapes::Widget::Widget" in names, (
        "the refusal swallowed a real constructor: %s" % sorted(names))


def test_a_short_name_is_below_the_call_name_floor():
    """The regex's own floor: `_C_CALL_SITE` requires four characters, so a
    shorter definer has no call shape that can reach it. Part of the ceiling
    this lane publishes rather than a silent omission."""
    drawable, _, _ = edges.build_cpp_definer_maps([_file("a.cc", ["go"])])
    assert dict(drawable) == {}
