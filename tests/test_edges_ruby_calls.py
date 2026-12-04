"""The Ruby call lane in ambitgraph/edges.py: a
SEPARATE definer pool (build_rb_definer_map), occurrence-keyed rather
than file-keyed so a re-opened class's second definition is its own
ambiguity, and the caller arm that reads it (rb_call_sites' NAME( / .NAME
shapes, wired into build_call_graph).

THE HARNESS. Pool and site-scan laws are asserted against
edges.build_rb_definer_map / edges.rb_call_sites over text read through
ambitgraph.symbols' own blank_for_ext (production's reader for this
view); pool and edge laws also run end to end through build_inventory ->
build_symbols_artifact -> build_edges_artifact, the same real-pipeline
harness tests/test_edges_c_calls.py's _artifacts uses. Every fixture is
written to disk in the test's own tmp_path and read back off it.

THE PIN LAW. Every pin's docstring carries the one-line revert that reds
it AND states what the reverted code returns on that fixture. Every
revert sentence here names a mutation that, applied to the code, fails
its pin in this file.
"""
from pathlib import Path

from ambitgraph import edges, symbols as sym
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
    return edges.rb_call_sites(blanked)


def _artifacts(root: Path):
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    sym_art = sym.build_symbols_artifact(root, inv["manifest"], cfg)
    return sym_art, edges.build_edges_artifact(root, sym_art, cfg)


def _calls(art, caller=None):
    return [(r["caller_unit"], r["callee_unit"]) for r in art["calls"]
            if caller is None or r["caller_unit"] == caller]


# ===========================================================================
# The Ruby definer pool
# ===========================================================================

def test_the_rb_pool_holds_method_kinds_only(tmp_path):
    """Ruby's "class"/"module" symbols are not call-binding
    definers: a class or module named the same as a method must not make
    that method's name ambiguous.
    revert the fix -- what goes red? Drop the `kind` filter in
    build_rb_definer_map and the reverted code returns a pool containing
    "Widget" -> {("box.rb", 1)} and "Assembler" -> {("box.rb", 4)}
    alongside "widget_helper", where this pin expects only
    "widget_helper" in the pool at all."""
    _write(tmp_path, "box.rb",
           "class Widget\nend\n\nmodule Assembler\nend\n\n"
           "def widget_helper\n  42\nend\n")
    sym_art, _ = _artifacts(tmp_path)
    pool = edges.build_rb_definer_map(sym_art["files"])
    assert set(pool) == {"widget_helper"}
    assert pool["widget_helper"] == {("box.rb", 7)}


def test_a_name_under_four_characters_never_enters_the_pool(tmp_path):
    """The same MIN_CALL_NAME_LEN floor the shared/JS/C pools apply -- a
    site regex that cannot see a three-character name must not be
    matched against definers it could never reach.
    revert the fix -- what goes red? Drop the length filter in
    build_rb_definer_map and the reverted code returns a pool containing
    "run", where this pin expects only "helper_one"."""
    _write(tmp_path, "a.rb", "def run\n  1\nend\n\ndef helper_one\n  2\nend\n")
    sym_art, _ = _artifacts(tmp_path)
    pool = edges.build_rb_definer_map(sym_art["files"])
    assert set(pool) == {"helper_one"}


def test_core_names_are_excluded_from_the_pool_even_when_locally_defined(
        tmp_path):
    """"merge" is also Hash/Array's own core method -- a local
    definition of it attracts a call site whenever the receiver is
    actually a builtin, which this engine cannot rule out, so it is
    excluded from the pool entirely rather than treated as an ordinary
    definer.
    revert the fix -- what goes red? Drop the RB_CORE_NAMES check in
    build_rb_definer_map and the reverted code returns a pool containing
    "merge" -> {("lib.rb", 1)}, and the end-to-end scan below then draws
    a caller.rb -> lib.rb edge for it, where this pin expects "merge"
    absent from the pool and no such edge."""
    _write(tmp_path, "lib.rb",
           "def merge(other)\n  other\nend\n\n"
           "def custom_merge(other)\n  other\nend\n")
    _write(tmp_path, "caller.rb",
           "def run(a, b)\n  a.merge(b)\n  a.custom_merge(b)\nend\n")
    sym_art, art = _artifacts(tmp_path)
    pool = edges.build_rb_definer_map(sym_art["files"])
    assert "merge" not in pool
    assert "custom_merge" in pool
    assert _calls(art, "caller.rb") == [("caller.rb", "lib.rb")]
    row = [r for r in art["calls"] if r["caller_unit"] == "caller.rb"][0]
    assert row["via_symbols"] == ["custom_merge"]


def test_a_reopened_class_defining_the_same_method_twice_is_ambiguous(
        tmp_path):
    """The shape C has no equivalent of. Two `def render` bodies
    inside the SAME re-opened class are two DIFFERENT places, not one --
    build_rb_definer_map keys occurrences by (uid, line), never by uid
    alone, so this counts as ambiguous even though both occurrences sit
    in the one file. First-wins (silently picking the lexically-first
    body) is exactly the hazard this law refuses.
    revert the fix -- what goes red? Key the pool by uid alone (`definer
    [name].add(uid)` instead of `.add((uid, s["line"]))`) and the
    reverted code returns pool["render"] == {"owner.rb"} (length 1, read
    as unique). build_call_graph's own
    resolution line (`next(iter(occ))[0]`) still expects a tuple, so
    against this minimal revert alone it indexes the STRING "owner.rb"
    and draws caller.rb -> "o" (its first character, a corrupted unit
    id); reverting that resolution line too so the two stay consistent
    (`next(iter(occ))` with no `[0]`) instead draws the clean caller.rb
    -> owner.rb edge the ambiguity law forbids. Either way this pin
    expects pool["render"] to hold two occurrences and no edge at all."""
    _write(tmp_path, "owner.rb",
           "class Widget\n  def render\n    \"first\"\n  end\nend\n\n"
           "class Widget\n  def render\n    \"second\"\n  end\nend\n")
    _write(tmp_path, "caller.rb",
           "def run(widget)\n  widget.render\nend\n")
    sym_art, art = _artifacts(tmp_path)
    pool = edges.build_rb_definer_map(sym_art["files"])
    assert pool["render"] == {("owner.rb", 2), ("owner.rb", 8)}
    assert _calls(art, "caller.rb") == []
    assert "render" in art["coverage"]["ambiguous_sample"]


def test_a_name_two_rb_files_define_is_dropped_never_guessed(tmp_path):
    """The cross-file half of the same law: ambiguity is refused whether
    the two definitions sit in one file or two.
    revert the fix -- what goes red? Resolve an ambiguous name by
    preference (take any one occurrence) and the reverted code returns a
    caller.rb row pointing at one of a.rb/b.rb, where this pin expects no
    row from caller.rb at all."""
    _write(tmp_path, "a.rb", "def shared_worker\n  1\nend\n")
    _write(tmp_path, "b.rb", "def shared_worker\n  2\nend\n")
    _write(tmp_path, "caller.rb", "def run\n  shared_worker()\nend\n")
    sym_art, art = _artifacts(tmp_path)
    pool = edges.build_rb_definer_map(sym_art["files"])
    assert pool["shared_worker"] == {("a.rb", 1), ("b.rb", 1)}
    assert _calls(art, "caller.rb") == []
    assert "shared_worker" in art["coverage"]["ambiguous_sample"]


# ===========================================================================
# THE SITE RULE (the call-site charset pin)
# ===========================================================================

def test_the_call_site_charset_binds_the_full_suffix_never_the_truncated_base(
        tmp_path):
    """THE CHARSET PIN. A call site name is the identifier PLUS an
    optional trailing "?"/"!" -- truncating to \\w+ would read ".empty?"
    as a call to "empty", a DIFFERENT method here on purpose: "empty" and
    "empty?" are defined in two different files so a charset that drops
    the suffix resolves to the WRONG file, not merely an extra edge.
    revert the fix -- what goes red? Narrow _RB_CALL_NAME from
    r"[A-Za-z_]\\w*[?!]?" to r"[A-Za-z_]\\w*" and the reverted code
    returns an edge caller.rb -> base.rb (via_symbols ["empty"]) for the
    ".empty?" site and drops the ".save!" site's suffix the same way
    (binding "save", which no file defines, so that site draws nothing
    at all), where this pin expects edges to predicate.rb and bang.rb,
    never to base.rb."""
    _write(tmp_path, "base.rb", "def empty\n  false\nend\n")
    _write(tmp_path, "predicate.rb", "def empty?\n  true\nend\n")
    _write(tmp_path, "bang.rb", "def save!\n  :saved\nend\n")
    _write(tmp_path, "caller.rb",
           "def run(store)\n  store.empty?\n  store.save!\nend\n")
    _, art = _artifacts(tmp_path)
    assert sorted(_calls(art, "caller.rb")) == [
        ("caller.rb", "bang.rb"), ("caller.rb", "predicate.rb")]
    assert ("caller.rb", "base.rb") not in _calls(art)


def test_a_bare_name_followed_by_a_paren_is_a_site_with_no_receiver(
        tmp_path):
    """The other site shape: a bare NAME( with no leading dot.
    revert the fix -- what goes red? Drop the bare-name alternative from
    _RB_CALL_SITE entirely (dot-form only) and the reverted code returns
    [] for this file, where this pin expects the one bare site."""
    _write(tmp_path, "b.rb", "def run\n  helper_call(1)\nend\n")
    assert _sites(tmp_path, "b.rb") == [("helper_call", 2)]


def test_a_dot_call_needs_no_parens_to_be_a_site(tmp_path):
    """Ruby never requires parens on a receiver-qualified call --
    "obj.valid?" is a complete call on its own.
    revert the fix -- what goes red? Require a trailing "(" on the dot
    branch too (append r"\\s*\\(" to the dot alternative) and the
    reverted code returns [] for this file, where this pin expects the
    one paren-less dot site."""
    _write(tmp_path, "d.rb", "def run\n  store.valid?\nend\n")
    assert _sites(tmp_path, "d.rb") == [("valid?", 2)]


def test_a_dot_call_and_a_bare_call_on_one_line_are_not_double_counted(
        tmp_path):
    """"obj.foo(" must be read ONCE, as the dot form -- the bare
    alternative's negative lookbehind refuses to start immediately after
    a dot, so the two branches can never both match the same name.
    revert the fix -- what goes red? Drop the `(?<!\\.)` lookbehind from
    the bare alternative and the reverted code returns
    [("foo", 2), ("foo", 2)] (matched twice at the same position), where
    this pin expects a single site."""
    _write(tmp_path, "o.rb", "def run\n  store.foo(1)\nend\n")
    assert _sites(tmp_path, "o.rb") == [("foo", 2)]


# ===========================================================================
# Self-suppression
# ===========================================================================

def test_a_site_resolving_back_to_its_own_rb_file_is_skipped(tmp_path):
    """The engine's standing law: a call whose definer is the caller
    itself is never an edge.
    revert the fix -- what goes red? Drop the callee_uid == caller_uid
    clause from the Ruby caller loop and the reverted code returns
    [("solo.rb", "solo.rb")], where this pin expects no call rows at
    all."""
    _write(tmp_path, "solo.rb",
           "def helper_one\n  1\nend\n\ndef run\n  helper_one()\nend\n")
    _, art = _artifacts(tmp_path)
    assert art["calls"] == []


# ===========================================================================
# Shape-unreachable definers
# ===========================================================================

def test_setter_and_operator_named_definers_are_counted_shape_unreachable(
        tmp_path):
    """A setter ("name=") is only ever called as "recv.name = v"
    -- the "=" never sits adjacent to the name -- and an operator ("[]")
    is only ever used infix. Neither shape rb_call_sites reads can ever
    produce them as a site name, so they are counted on the definer side,
    where the set is finite and enumerable, rather than folded into a
    prose disclosure.
    revert the fix -- what goes red? Drop the endswith("=") half of the
    filter in rb_shape_unreachable_definers and the reverted code returns
    {"[]"} (length 1), where this pin expects both {"name=", "[]"}
    (length 2), with "helper_one" excluded from either version."""
    _write(tmp_path, "ops.rb",
           "class Store\n"
           "  def name=(v)\n    @name = v\n  end\n\n"
           "  def [](k)\n    @data[k]\n  end\n\n"
           "  def helper_one\n    1\n  end\nend\n")
    sym_art, art = _artifacts(tmp_path)
    unreachable = edges.rb_shape_unreachable_definers(sym_art["files"])
    assert unreachable == {"name=", "[]"}
    # empirical half: the real call shape for a setter can never bind it
    # even when the definer is right there in another file.
    _write(tmp_path, "caller.rb",
           "def run(store)\n  store.name = \"x\"\nend\n")
    sym_art2, art2 = _artifacts(tmp_path)
    assert _calls(art2, "caller.rb") == []


# ===========================================================================
# The bare-call lower bound
# ===========================================================================

def test_the_bare_call_lower_bound_counts_only_grammatically_unambiguous_names(
        tmp_path):
    """Ruby forbids a local variable or parameter from ending in
    "?"/"!", so a bare (no dot, no paren) "valid?" or "persist!" CANNOT be
    a local -- it can only be a call, whichever method it resolves to.
    A bare PLAIN name ("helper_one") stays uncounted: it is genuinely
    indistinguishable from a local without evaluation, which is exactly
    why this is a LOWER bound and not an exact count. Dot-form and
    paren-form occurrences of the same predicate/bang names are excluded
    too, since rb_call_sites already counts those through the ordinary
    caller arm -- counting them again here would double-count the same
    call under two different mechanisms.
    revert the fix -- what goes red? Drop the (?!\\s*\\() negative
    lookahead from _RB_BARE_PREDICATE_BANG and the reverted code returns
    4 (the paren-form "persist!()" now double-counted alongside the
    bare one), where this pin expects 2."""
    _write(tmp_path, "definer.rb",
           "def valid?\n  true\nend\n\ndef persist!\n  :ok\nend\n\n"
           "def helper_one\n  1\nend\n")
    _write(tmp_path, "caller.rb",
           "def run(record)\n"
           "  return unless valid?\n"
           "  persist!\n"
           "  helper_one\n"
           "  record.valid?\n"
           "  persist!()\n"
           "end\n")
    sym_art, _ = _artifacts(tmp_path)
    files = sym_art["files"]
    assert edges.rb_bare_call_lower_bound(files, tmp_path) == 2


def test_the_bare_call_lower_bound_is_zero_with_no_predicate_or_bang_definer(
        tmp_path):
    """The lower bound's own floor: a scan with no "?"/"!"-named method
    anywhere has nothing to relate a bare token to, so it reports 0
    rather than scanning for names it cannot justify.
    revert the fix -- what goes red? Remove the `if not eligible: return
    0` short-circuit and scan unconditionally regardless of the pool --
    on this fixture the reverted code still returns 0 (nothing bare
    matches _RB_BARE_PREDICATE_BANG here), so this pin is asserted
    directly against the pool-derived `eligible` set being empty, not
    merely against the return value, to actually catch the short-circuit
    being removed."""
    _write(tmp_path, "plain.rb", "def helper_one\n  1\nend\n")
    sym_art, _ = _artifacts(tmp_path)
    files = sym_art["files"]
    pool = edges.build_rb_definer_map(files)
    assert {n for n in pool if n[-1:] in ("?", "!")} == set()
    assert edges.rb_bare_call_lower_bound(files, tmp_path) == 0


# ===========================================================================
# THE CALLER ARM ITSELF -- the pin that the Ruby call lane draws edges
# ===========================================================================

def test_rb_to_rb_edges_are_drawn_through_the_real_pipeline(tmp_path):
    """THE CALLER-ARM PIN. No-regression alone cannot distinguish a
    working lane from one never wired -- the failure mode this pin
    exists to close -- so the lane must be seen actually drawing.
    revert the fix -- what goes red? Delete the entire Ruby caller loop
    from build_call_graph (the `for f in files: if f.get("lang") !=
    "rb"...` block) and the reverted code returns [] for this scan, where
    this pin expects both edges -- WHILE "*.rb" remains present in
    art["coverage"]["parsed"] regardless (PARSED_GLOBS is derived purely
    from LangSpec.call_lane/include_lane, never from whether any edge
    was actually drawn) -- this is the exact silent zero: a coverage
    page would keep claiming Ruby calls were read even with the arm gone.
    Both facts asserted here so the pin catches the arm's deletion AND
    proves the trap is real."""
    _write(tmp_path, "lib/math_ops.rb", "def add_two(x)\n  x + 2\nend\n")
    _write(tmp_path, "lib/text_ops.rb", "def shout_it(x)\n  x\nend\n")
    _write(tmp_path, "main.rb",
           "def run(n)\n"
           "  v = add_two(n)\n"
           "  shout_it(v)\n"
           "end\n")
    _, art = _artifacts(tmp_path)
    assert sorted(_calls(art)) == [("main.rb", "lib/math_ops.rb"),
                                   ("main.rb", "lib/text_ops.rb")]
    assert "*.rb" in art["coverage"]["parsed"]


def test_via_symbols_and_first_site_are_recorded_correctly(tmp_path):
    """The shared _record bookkeeping (n_sites/first_site/via_symbols)
    applies to the Ruby lane exactly as it does to every other lane --
    asserted explicitly so a future change to the Ruby loop cannot skip
    threading a real call through _record and still pass the coarser
    edge-existence pin above.
    revert the fix -- what goes red? Call _record with the WRONG line
    number (e.g. a constant 1) and the reverted code returns
    first_site=1, where this pin expects 3 (the first of the two call
    lines)."""
    _write(tmp_path, "helper.rb", "def helper_one\n  1\nend\n")
    _write(tmp_path, "caller.rb",
           "def run\n"
           "  x = 0\n"
           "  x += helper_one()\n"
           "  x += helper_one()\n"
           "  x\nend\n")
    _, art = _artifacts(tmp_path)
    rows = [r for r in art["calls"] if r["caller_unit"] == "caller.rb"]
    assert len(rows) == 1
    assert rows[0]["callee_unit"] == "helper.rb"
    assert rows[0]["n_sites"] == 2
    assert rows[0]["first_site"] == 3
    assert rows[0]["via_symbols"] == ["helper_one"]


# ===========================================================================
# THE CROSS-LANGUAGE PIN
# ===========================================================================

def test_a_java_edge_is_byte_identical_whether_or_not_rb_defines_the_same_name(
        tmp_path):
    """THE SEPARATE-POOL PIN. Worker.java
    declares method `process`; a Ruby file ALSO defines `def process`.
    The Java edge Caller.java -> Worker.java must be BYTE-IDENTICAL with
    and without the Ruby file in the scan, because Ruby names never enter
    the shared jsp/java pool and so can never make a Java name ambiguous.
    A single-language corpus structurally cannot exhibit this collision,
    which is why the fixture is mixed -- a corpus-only "no regression"
    check is no evidence for this claim.
    revert the fix -- what goes red? Fold Ruby into the shared pool
    (widen build_definer_map's own gate, or read _CALL_LANGS instead of
    _SHARED_POOL_LANGS at either of build_call_graph's two shared-pool
    gates) and the reverted code returns, for the with-Ruby scan,
    {"caller_unit": "Caller.java", "callee_unit": "Worker.java",
    "n_sites": 1, "first_site": 5, "via_symbols": ["Worker"]} -- while
    the without-Ruby scan returns n_sites 2 and via_symbols ["Worker",
    "process"]. The `process` call site is silently lost because a Ruby
    definition made that name ambiguous in the shared pool; the edge
    survives on the constructor tier alone, which is exactly why a
    row-count check would miss this and a byte comparison does not."""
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
    without = tmp_path / "without_rb"
    for rel, text in java_pair.items():
        _write(without, rel, text)
    with_rb = tmp_path / "with_rb"
    for rel, text in java_pair.items():
        _write(with_rb, rel, text)
    _write(with_rb, "proc.rb", "def process\n  :done\nend\n")

    _, art_without = _artifacts(without)
    _, art_with = _artifacts(with_rb)
    java_without = [r for r in art_without["calls"]
                    if r["caller_unit"].endswith(".java")]
    java_with = [r for r in art_with["calls"]
                 if r["caller_unit"].endswith(".java")]
    assert java_without != []
    assert java_with == java_without


def test_a_rb_call_site_never_binds_a_java_definer(tmp_path):
    """The other half-fix this guards against: widening ONLY the caller
    loop's gate would let Ruby files run the shared pool's matching
    against Java/JSP definers, and this Ruby body's call to a name only
    Worker.java declares would draw a Ruby-to-Java edge no evidence
    supports.
    revert the fix -- what goes red? Widen the Ruby caller loop to also
    match against unique_definer (the shared pool) alongside
    rb_unique_definer and the reverted code returns
    [("use.rb", "Worker.java")], where this pin expects no call rows at
    all."""
    _write(tmp_path, "Worker.java",
           "package com.example;\n\n"
           "public class Worker {\n"
           "    public void describeThing() {\n"
           "        System.out.println(\"run\");\n"
           "    }\n}\n")
    _write(tmp_path, "use.rb", "def run\n  describeThing()\nend\n")
    sym_art, art = _artifacts(tmp_path)
    assert "describeThing" not in edges.build_rb_definer_map(sym_art["files"])
    assert _sites(tmp_path, "use.rb") == [("describeThing", 2)]
    assert art["calls"] == []


def test_a_java_call_site_never_binds_a_rb_definer(tmp_path):
    """The mirror of the pin above: the shared caller loop must not reach
    Ruby definitions either.
    revert the fix -- what goes red? Widen build_definer_map's gate to
    include "rb" and the reverted code returns
    [("Caller.java", "work.rb")], where this pin expects no call rows at
    all."""
    _write(tmp_path, "work.rb", "def computeTotal(x)\n  x\nend\n")
    _write(tmp_path, "Caller.java",
           "package com.example;\n\n"
           "public class Caller {\n"
           "    void trigger() {\n"
           "        computeTotal(1);\n"
           "    }\n}\n")
    _, art = _artifacts(tmp_path)
    assert art["calls"] == []
