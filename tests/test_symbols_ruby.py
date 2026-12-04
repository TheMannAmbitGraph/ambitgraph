"""extract_ruby_symbols (ambitgraph/symbols.py) and its "rb" entry in the
_EXTRACTORS dispatch table: `def`/`class`/`module` read off a scope stack
keyed on expanded indentation column (tab width 8), over text the shared
blank() primitive has already stripped of comments, strings and heredoc
bodies -- this grammar never touches lexical content itself.

Fixtures are inline strings, matching test_symbols_heredoc.py's own
convention: each case is a short, self-contained scan, so the column/
receiver/name positions the assertion depends on are visible in the test
itself rather than hidden in a fixture file. Some fixtures are marked
SYNTHETIC where the shape is real Ruby but not one the measured 94-file
corpus happens to contain (the corpus has 0 malformed names, 0 top-level
`class << self` blocks with no enclosing class, etc.) -- they still pin a
real rule, just not one the corpus census exercises.
"""
from ambitgraph import symbols as sym


def _reset():
    sym.RB_HELD_COUNTS.clear()
    sym.RB_DEFINITION_REFUSALS.clear()


def test_01_wiring_closes_the_keyerror_and_returns_real_rows():
    """Revert story: remove the "rb" entry from _EXTRACTORS (drop back to
    the seven pre-Ruby keys) and this goes red with a KeyError('rb')
    raised out of symbols_for_text -- langs.py already declares "rb" a
    known language, and _EXTRACTORS is a bare bracket lookup with no
    fallback, so a declared language with no matching entry there raises
    on every real file of that language."""
    rows = sym.symbols_for_text(".rb", "def foo; end")
    assert rows == [{
        "name": "foo", "kind": "method", "signature": "def foo; end",
        "line": 1, "doc": "", "visibility": "",
    }]


def test_02_row_shape_matches_the_neighbouring_extractors_exactly():
    """Revert story: reorder or rename a key in either dict literal
    extract_ruby_symbols builds and this goes red -- the Ruby row must
    match extract_python_symbols/extract_c_symbols's row shape EXACTLY,
    keys and ordering both."""
    expected_keys = ["name", "kind", "signature", "line", "doc",
                     "visibility"]
    method_row = sym.extract_ruby_symbols("def foo\nend\n")[0]
    class_row = sym.extract_ruby_symbols("class Foo\nend\n")[0]
    assert list(method_row.keys()) == expected_keys
    assert list(class_row.keys()) == expected_keys


def test_03_visibility_field_is_always_empty_string():
    """Rule 10: statefulness is disclosed rather than simulated --
    a Ruby method's visibility is the EMPTY STRING, never "public". Revert
    story: default either row kind's visibility to "public" (the shape
    every other tier here uses for its own default) and this goes red --
    verified by executing the revert on the class/module branch and,
    separately, on the method branch; each alone already fails
    `all(r["visibility"] == "")` since this fixture mints both kinds."""
    text = (
        "module Ledger\n"
        "  class Entry\n"
        "    private def helper\n"
        "    end\n"
        "    def self.build\n"
        "    end\n"
        "  end\n"
        "end\n"
    )
    rows = sym.extract_ruby_symbols(text)
    assert len(rows) == 4
    assert all(r["visibility"] == "" for r in rows)


def test_04_nested_module_and_class_mint_bare_names_at_instance_scope():
    """namespace=False (langs.py's Ruby LangSpec): names stay bare, never
    dot/colon-joined with their enclosing scope, matching Python's own
    flat naming. Revert story: join the stack's names into the emitted
    `name` field (e.g. "Ledger::Entry::posted_at") and this goes red."""
    text = (
        "module Ledger\n"
        "  class Entry\n"
        "    def posted_at\n"
        "    end\n"
        "  end\n"
        "end\n"
    )
    rows = sym.extract_ruby_symbols(text)
    names = {r["name"]: r for r in rows}
    assert set(names) == {"Ledger", "Entry", "posted_at"}
    assert names["Ledger"]["kind"] == "module"
    assert names["Entry"]["kind"] == "class"
    assert names["posted_at"]["kind"] == "method"


def test_05_dedent_end_pop_closes_a_scope_so_a_later_untracked_def_is_held():
    """PIN: the dedent-`end` pop. Without it, a closed scope keeps
    claiming later defs -- `Foo` never gets end-popped, so when `m2`
    (inside an untracked `describe ... do` block) is reached, Foo is
    still on the stack and `path` is non-empty, wrongly skipping the
    block-scope-owner disclosure. Revert story: comment out the
    dedent-`end` branch (make an `end`-first line a no-op instead of
    calling _rb_pop_ge) and this goes red -- rb_block_scope_owner_held
    stays 0 instead of 1, because Foo(column 0) is never popped and
    still satisfies `path` for m2's own column-2 pop test."""
    _reset()
    text = (
        "class Foo\n"
        "  def m1\n"
        "  end\n"
        "end\n"
        "\n"
        "describe \"outer\" do\n"
        "  def m2\n"
        "  end\n"
        "end\n"
    )
    rows = sym.extract_ruby_symbols(text)
    names = [r["name"] for r in rows]
    assert names == ["Foo", "m1", "m2"]
    assert sym.RB_HELD_COUNTS["rb_block_scope_owner_held"] == 1


def test_06_destructive_pop_prevents_a_stale_singleton_from_leaking():
    """PIN: the destructive pop. `end` at column 2 must actually REMOVE
    the `class << self` singleton from the stack, not merely ignore it
    for one line's owner computation -- otherwise the very next `def` at
    the SAME column still sees it and is wrongly read at class scope.
    Revert story: make _rb_pop_ge a no-op (never call stack.pop()) and
    this goes red -- clock_time is minted at class scope (RB_HELD_COUNTS
    would show scope_class=2, scope_instance=0) instead of instance
    scope."""
    _reset()
    text = (
        "class Utils\n"
        "  class << self\n"
        "    def a\n"
        "    end\n"
        "  end\n"
        "  def clock_time\n"
        "  end\n"
        "end\n"
    )
    sym.extract_ruby_symbols(text)
    assert sym.RB_HELD_COUNTS["scope_class"] == 1       # only `a`
    assert sym.RB_HELD_COUNTS["scope_instance"] == 1    # clock_time


def test_07_class_shift_self_contributes_no_path_segment():
    """PIN: `class << self` contributes NO path segment (rule 5) -- a
    bare, SYNTHETIC top-level singleton has no other named scope to
    supply one, so a def directly inside it must still show an EMPTY
    joined path (held as block-scope-owner) even though its scope is
    class-level. Revert story: push the singleton with its own literal
    name instead of None (`stack.append((column, "singleton", "<<self"))`)
    and this goes red -- path becomes "<<self" (non-empty), so the
    block-scope-owner disclosure never fires. This fixture ALSO catches a
    second, independent mistake: gating the disclosure on `not stack`
    instead of `not path` -- here the stack is non-empty (the singleton
    itself is on it) while the joined path is empty, so only the `not
    path` reading fires; verified by executing that exact revert too."""
    _reset()
    text = "class << self\n  def each\n  end\nend\n"
    rows = sym.extract_ruby_symbols(text)
    assert [r["name"] for r in rows] == ["each"]
    assert sym.RB_HELD_COUNTS["rb_block_scope_owner_held"] == 1
    assert sym.RB_HELD_COUNTS["scope_class"] == 1


def test_08_class_shift_obj_is_refused_under_the_singleton_counter():
    """PIN: `class << OBJ` (not self) is a fourth form -- refused and
    counted under the SAME token as `def obj.NAME` (it is the identical
    fact, a singleton on a runtime object), and never pushed as a named
    scope. Revert story: let a `class << EXPR` line fall through to the
    generic class/module branch instead of being intercepted first, and
    this goes red -- it is refused under `scope_opener_name_refused`
    instead of `rb_singleton_on_object_refused` (scope_name("<<
    app_body") truncates at the first `<`, leaving an empty head, which
    fails the constant-path shape)."""
    _reset()
    text = "class << app_body\n  def each\n  end\nend\n"
    rows = sym.extract_ruby_symbols(text)
    assert [r["name"] for r in rows] == ["each"]
    assert sym.RB_DEFINITION_REFUSALS["rb_singleton_on_object_refused"] == 1
    assert sym.RB_DEFINITION_REFUSALS["scope_opener_name_refused"] == 0


def test_09_receiver_self_reads_at_class_scope():
    """Rule 3, outcome 1 of 4: `self` reads, class scope, owner unchanged.
    Revert story: drop the self-receiver override (leave class_scope at
    whatever the stack alone says) and this goes red -- a bare top-level
    `def self.foo` would be minted at instance scope."""
    _reset()
    rows = sym.extract_ruby_symbols("def self.foo\nend\n")
    assert [r["name"] for r in rows] == ["foo"]
    assert sym.RB_HELD_COUNTS["receiver_self"] == 1
    assert sym.RB_HELD_COUNTS["scope_class"] == 1


def test_10_receiver_constant_reads_as_a_class_method_on_that_constant():
    """Rule 3, outcome 2 of 4: a CONSTANT or constant path is a nameable
    owner, read exactly as `self` is, never refused (v1's refusal here
    was wrong -- a static reader CAN name this owner). Revert story:
    fold the CONSTANT case into the local/refused branch and this goes
    red -- `def YAML.unsafe_load` would be refused instead of minted."""
    _reset()
    rows = sym.extract_ruby_symbols("def YAML.unsafe_load\nend\n")
    assert [r["name"] for r in rows] == ["unsafe_load"]
    assert sym.RB_HELD_COUNTS["receiver_CONSTANT"] == 1
    assert sym.RB_HELD_COUNTS["scope_class"] == 1
    assert sym.RB_DEFINITION_REFUSALS["rb_singleton_on_object_refused"] == 0


def test_11_receiver_local_is_refused_before_the_charset_ever_runs():
    """PIN: receiver-before-charset ordering. Revert story: skip the
    receiver check entirely and run the name charset directly on
    "obj.close" -- this goes red two ways: a row named "obj" is minted
    (the charset's plain-identifier match stops at the literal "."), and
    rb_singleton_on_object_refused stays 0 instead of 1. This is the
    exact corpus bug rule 3 exists to close (`body`x11, `obj`x8 minted
    from their receiver's own variable name)."""
    _reset()
    rows = sym.extract_ruby_symbols("def obj.close\nend\n")
    assert rows == []
    assert sym.RB_DEFINITION_REFUSALS["rb_singleton_on_object_refused"] == 1
    assert sym.RB_DEFINITION_REFUSALS["receiver_local"] == 1


def test_12_ivar_cvar_and_global_receivers_share_the_local_counter():
    """Rule 3, outcome 4 of 4: `@ivar`/`@@cvar`/`$global` name no static
    owner either, refused under the SAME token as the local case (never
    a second, separate one -- one token per fact). Revert story: give
    this branch its own counter key instead of the shared one, and this
    goes red on the shared-key assertion."""
    _reset()
    text = (
        "def @ivar.close\n"
        "end\n"
        "def @@cvar.close\n"
        "end\n"
        "def $global.close\n"
        "end\n"
    )
    rows = sym.extract_ruby_symbols(text)
    assert rows == []
    assert sym.RB_DEFINITION_REFUSALS["rb_singleton_on_object_refused"] == 3
    assert sym.RB_DEFINITION_REFUSALS["receiver_ivar_cvar_global"] == 3


def test_13_bracket_equals_operator_is_maximal_munch_not_truncated():
    """PIN: `def []=` yields "[]=", never "[]" (a shorter operator that
    happens to be a PREFIX of the real one). Revert story: check
    operators in a fixed, non-length-sorted order that puts "[]" before
    "[]=" AND drop the terminator check, and this goes red -- "[]=(k, v)"
    would match "[]" first with tail "=(k, v)", whose first character
    "=" is not a valid operator terminator, but a naive implementation
    that skips the terminator gate mints "[]" anyway."""
    rows = sym.extract_ruby_symbols(
        "class Headers\n  def []=(k, v)\n  end\n  def [](k)\n  end\nend\n")
    names = [r["name"] for r in rows if r["kind"] == "method"]
    assert names == ["[]=", "[]"]


def test_14_adjacent_equals_is_a_setter_whitespace_equals_is_endless():
    """PIN: `def x=(v)` -> name "x=" (adjacent); `def x = expr` -> name
    "x" (whitespace before the `=` opens a Ruby 3 endless method body,
    the `=` is not part of the name). Revert story: always append a
    trailing `=` when one follows the identifier ANYWHERE on the line,
    ignoring adjacency, and this goes red -- the endless method would be
    named "x=" instead of "x"."""
    rows = sym.extract_ruby_symbols(
        "class Foo\n  def x=(v)\n  end\n  def x = @x\n  end\nend\n")
    names = [r["name"] for r in rows if r["kind"] == "method"]
    assert names == ["x=", "x"]


def test_15_superclass_clause_is_truncated_out_of_the_scope_opener_name():
    """PIN: the superclass-clause name rule. Revert story: drop the "<"
    half of the truncation (keep only the ";" split) and this goes red --
    NOT by minting the run-on "Headers < Hash" (this function's OWN
    exact-match guard, `m.group(0) == head`, still refuses a head with
    leftover text after the matched constant path), but by REFUSING all
    three real classes outright (`rows == []` instead of the three
    names): the untruncated head never matches the constant-path shape in
    full, so every one of them is lost rather than correctly named. Either
    way the observable fact is real classes gone missing -- the exact
    corpus contamination (43 rows) this rule exists to prevent, just
    manifesting as a refusal instead of a run-on name once the exact-
    match guard is factored in."""
    rows = sym.extract_ruby_symbols(
        "class Headers < Hash\nend\n"
        "class EmptyContentError < ::EOFError\nend\n"
        "class DirectoryBody < Struct.new(:root, :path)\nend\n")
    names = [r["name"] for r in rows]
    assert names == ["Headers", "EmptyContentError", "DirectoryBody"]


def test_16_private_def_is_read_with_indent_taken_from_def_own_column():
    """PIN: `private def NAME` (and public/protected/module_function) ARE
    definitions and must be read -- v1 silently dropped these. Revert
    story: require the line to start with the literal token "def" (no
    optional visibility prefix) and this goes red -- `bar` disappears
    from the output entirely instead of being minted."""
    rows = sym.extract_ruby_symbols(
        "class Foo\n"
        "  private def bar\n"
        "  end\n"
        "  public def baz\n"
        "  end\n"
        "  protected def qux\n"
        "  end\n"
        "  module_function def quux\n"
        "  end\n"
        "end\n")
    names = [r["name"] for r in rows if r["kind"] == "method"]
    assert names == ["bar", "baz", "qux", "quux"]


def test_17_empty_stack_indented_def_is_held_not_minted_as_top_level():
    """PIN: rule 1's empty-stack block-scope-owner counter. A `def` at
    indent > 0 with an empty stack sits inside a block construct this
    grammar does not model (`describe ... do`, `Class.new do`, an `if`
    branch) -- disclosed, still minted, never silently read as an
    ordinary top-level method. Revert story: drop the disclosure check
    entirely (never bump the counter) and this goes red --
    rb_block_scope_owner_held stays 0 instead of 1. (The narrower
    mistake of gating on `not stack` instead of `not path` does NOT
    redden THIS fixture -- both are empty here, so the two readings
    agree; that distinction is isolated by test_07 instead, where the
    stack is non-empty but the joined path is still empty.)"""
    _reset()
    text = 'describe "something" do\n  def each\n  end\nend\n'
    rows = sym.extract_ruby_symbols(text)
    assert [r["name"] for r in rows] == ["each"]
    assert sym.RB_HELD_COUNTS["rb_block_scope_owner_held"] == 1
    assert sym.RB_HELD_COUNTS["scope_instance"] == 1


def test_18_column_zero_def_with_empty_stack_is_a_genuine_top_level_method():
    """The mirror of test_17: column 0, empty stack, is a REAL top-level
    method (0 of 808 in the corpus, but the fixture law still requires
    the zero-corpus branch pinned). Revert story: bump
    rb_block_scope_owner_held whenever the stack is empty, regardless of
    column, and this goes red -- a genuine column-0 def would be
    (wrongly) flagged as block-scope-owner-held."""
    _reset()
    rows = sym.extract_ruby_symbols("def top_level\nend\n")
    assert [r["name"] for r in rows] == ["top_level"]
    assert sym.RB_HELD_COUNTS["rb_block_scope_owner_held"] == 0


def test_19_same_line_compound_scope_opener_mints_truncated_name_only():
    """Rule 7: a physical line matching a scope-opener AND containing `;`
    is counted (rb_same_line_compound_held); its name is still read via
    the SAME truncation rule as test_15 (truncate at the first `<` or
    `;`), but a `def` sharing that physical line is NOT independently
    read -- there is no separate "emit" row. Revert story: skip scanning
    this line for `;` and this goes red -- rb_same_line_compound_held
    stays 0."""
    _reset()
    rows = sym.extract_ruby_symbols("class Frame; def emit; 1; end; end\n")
    assert [r["name"] for r in rows] == ["Frame"]
    assert sym.RB_HELD_COUNTS["rb_same_line_compound_held"] == 1


def test_20_same_line_one_liner_method_is_still_read_and_also_counted():
    """The other half of rule 7: an ordinary one-liner method (`def
    close; end`) ALSO contains `;` and so also bumps
    rb_same_line_compound_held, but -- unlike the wrong "rest-to-EOL"
    reading the design record measured -- it is NOT refused: the name
    charset's maximal munch stops at the `;` on its own. Revert story:
    take the name as "everything up to end-of-line" instead of stopping
    at the first terminator, and this goes red -- every one-liner method
    shaped exactly like `close` would refuse instead of minting
    cleanly."""
    _reset()
    rows = sym.extract_ruby_symbols("class Foo\n  def close; end\nend\n")
    names = [r["name"] for r in rows if r["kind"] == "method"]
    assert names == ["close"]
    assert sym.RB_HELD_COUNTS["rb_same_line_compound_held"] == 1
    assert sym.RB_DEFINITION_REFUSALS["method_name_refused"] == 0


def test_21_malformed_method_name_token_is_refused_never_minted_partial():
    """Rule 2's refusal clause (SYNTHETIC -- 0 corpus instances under the
    rule's reading). Revert story: fall back to some prefix of the
    unmatched text as a best-effort name instead of returning None, and
    this goes red -- a row would be minted for a token starting with a
    digit, which no Ruby method name can ever do."""
    _reset()
    rows = sym.extract_ruby_symbols("class Foo\n  def 9bad\n  end\nend\n")
    names = [r["name"] for r in rows if r["kind"] == "method"]
    assert names == []
    assert sym.RB_DEFINITION_REFUSALS["method_name_refused"] == 1


def test_22_malformed_scope_opener_name_is_refused_never_pushed():
    """Rule 4's refusal clause (SYNTHETIC -- 0 corpus instances). Revert
    story: mint the unmatched, truncated head as the class name anyway
    instead of refusing it, and this goes red -- a class named "9Bad"
    would appear in the output."""
    _reset()
    rows = sym.extract_ruby_symbols("module 9Bad\nend\n")
    assert rows == []
    assert sym.RB_DEFINITION_REFUSALS["scope_opener_name_refused"] == 1


def test_23_hash_comment_directly_above_a_def_becomes_its_doc():
    """Reuses _doc_above_line_prefix exactly as the shell/SQL tiers do --
    Ruby's own line-comment character is also "#". Revert story: pass
    the wrong prefix (e.g. "--", SQL's) and this goes red -- doc reverts
    to the empty string."""
    text = (
        "# Returns the clock time.\n"
        "def clock_time\n"
        "end\n"
    )
    rows = sym.extract_ruby_symbols(text)
    assert rows[0]["doc"] == "Returns the clock time."


def test_24_metaprogramming_tokens_are_held_per_kind_and_summed():
    """PIN: the metaprogramming counter family -- nine tokens (the eight
    named calls plus bare `alias`), each under its own `meta_<token>` key,
    summing to `rb_metaprogramming_held`; none of these mint a symbol row
    (reading attr_*/alias/define_method-defined methods is out of scope
    for this grammar). ALSO pins the ordering trap: `alias_method` must never
    double-count as bare `alias`. Revert story: drop `alias_method` from
    the token alternation entirely (leaving bare `alias` in place) and
    this goes red -- an `alias_method` line now counts as `meta_alias`
    (word-boundary catches nothing since "alias" is no longer competing
    with the longer alternative at all) instead of `meta_alias_method`,
    and the per-kind counts not only misattribute but the total held by
    _RB_META_RX still matches 9 (proving a naive assertion on the TOTAL
    alone would miss this regression -- the per-kind key is load-bearing)."""
    _reset()
    text = (
        "class Foo\n"
        "  attr_accessor :a\n"
        "  attr_reader :b\n"
        "  attr_writer :c\n"
        "  define_method(:d) { }\n"
        "  method_missing(:e)\n"
        "  class_eval do\n"
        "  end\n"
        "  instance_eval do\n"
        "  end\n"
        "  alias_method :f, :g\n"
        "  alias h i\n"
        "end\n"
    )
    sym.extract_ruby_symbols(text)
    held = sym.RB_HELD_COUNTS
    assert held["meta_attr_accessor"] == 1
    assert held["meta_attr_reader"] == 1
    assert held["meta_attr_writer"] == 1
    assert held["meta_define_method"] == 1
    assert held["meta_method_missing"] == 1
    assert held["meta_class_eval"] == 1
    assert held["meta_instance_eval"] == 1
    assert held["meta_alias_method"] == 1
    assert held["meta_alias"] == 1
    assert held["rb_metaprogramming_held"] == 9


def test_25_bare_visibility_marker_is_held_never_applied():
    """PIN: a line whose ENTIRE content is one of private/protected/
    public/module_function is a stateful call (it changes the default
    visibility of every def written after it) -- disclosed with a count,
    never simulated; a method's own `visibility` field stays "" exactly
    as test_03 already pins. The "private # from here down" line is what
    makes this a real test of BARE: the trailing comment blanks to
    trailing SPACES (blank() is length-preserving, never to nothing), so
    the marker is only "the whole line" under a trailing-whitespace-
    tolerant pattern, not one requiring an exact end-of-string match.
    Revert story: require an exact match with no trailing-whitespace
    allowance, and this goes red on that one commented marker (3 vs 4)
    while the three comment-free markers keep matching either way."""
    _reset()
    text = (
        "class Foo\n"
        "  private # from here down\n"
        "  protected\n"
        "  public\n"
        "  module_function\n"
        "end\n"
    )
    rows = sym.extract_ruby_symbols(text)
    assert [r["name"] for r in rows] == ["Foo"]
    assert sym.RB_HELD_COUNTS["rb_visibility_marker_held"] == 4
    assert all(r["visibility"] == "" for r in rows)


def test_26_visibility_with_an_argument_is_held_separately():
    """PIN: one of the four visibility keywords followed by something
    else on the same line (`private :foo`) is a DIFFERENT disclosed fact
    from the bare marker -- it does not newly define anything (it marks
    an ALREADY-defined method by symbol), so nothing is minted and it is
    counted under its own key, not folded into rb_visibility_marker_held.
    Revert story: fold this case into rb_visibility_marker_held instead
    of its own key, and this goes red -- visibility_with_arg stays 0."""
    _reset()
    text = (
        "class Foo\n"
        "  private :bar\n"
        "  module_function :baz, :qux\n"
        "end\n"
    )
    rows = sym.extract_ruby_symbols(text)
    assert [r["name"] for r in rows] == ["Foo"]
    assert sym.RB_HELD_COUNTS["visibility_with_arg"] == 2
    assert sym.RB_HELD_COUNTS["rb_visibility_marker_held"] == 0


def test_27_private_def_form_does_not_double_count_as_visibility_with_arg():
    """PIN: the reconciliation the visibility-with-arg counter must get
    right. `private def NAME` (test_16's own pin) is a real definition,
    already read and minted -- it must NOT ALSO be counted under
    visibility_with_arg, which would double-attribute one physical line
    to two disclosed facts. Revert story: check _RB_VIS_ARG_RX before
    (or independently of) _RB_DEF_LINE_RX instead of only in the `elif`
    reached when DEF_LINE did not match, and this goes red --
    visibility_with_arg becomes 1 instead of 0 on a line that is already
    a minted method."""
    _reset()
    rows = sym.extract_ruby_symbols(
        "class Foo\n  private def bar\n  end\nend\n")
    names = [r["name"] for r in rows if r["kind"] == "method"]
    assert names == ["bar"]
    assert sym.RB_HELD_COUNTS["visibility_with_arg"] == 0
    assert sym.RB_HELD_COUNTS["rb_visibility_marker_held"] == 0
