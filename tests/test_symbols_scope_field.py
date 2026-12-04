"""Every Python symbol row carries a scope identity: equal within a file exactly when the definitions
bind in the same scope.

THE CONSUMER CONTRACT IS AN EQUALITY KEY AND NOTHING MORE: a consumer compares two rows' scopes and
never reads the spelling, so these pins are written as EQUALITY RELATIONS between named rows first
and the spelling second. A test that only pinned the spelling would break on a respelling that no
consumer could notice, and would not catch a spelling that was stable but wrong about which
definitions share a scope.

The seven decidability cases are the consumer's, restated here as code rather than referenced, because a
pin that points at a document for its own content cannot be read at the failure.
"""
from ambitgraph import symbols as sym


def _rows(source: str) -> dict:
    """Return the symbol rows of one source, keyed by (name, line).

    Keyed by the pair because a name alone is ambiguous in exactly the files these cases are about --
    two defs may share a name and differ only by scope and line.

    @param source: the module source to read (str)
    @return: (name, line) -> row (dict)
    """
    return {(row["name"], row["line"]): row for row in sym.extract_python_symbols(source)}


def _scope_of(rows: dict, name: str, line: int) -> str:
    """Return one row's scope identity, failing loudly when the row is missing.

    @param rows: the keyed rows (dict)
    @param name: the definition's name (str)
    @param line: the definition's own line (int)
    @return: the scope identity (str)
    """
    assert (name, line) in rows, (f"no row for {name} at line {line}", sorted(rows))
    row = rows[(name, line)]
    assert "scope" in row, (f"row for {name} carries no scope field", sorted(row))
    return row["scope"]


# ---------------------------------------------------------------------------
# case 1 -- two module-level defs under if/else bind in the SAME scope. The
# platform-conditional idiom, and the case a line number in the key would break.
# ---------------------------------------------------------------------------
def test_two_module_level_defs_under_if_else_share_one_scope():
    rows = _rows("import sys\n\n\nif sys.platform == 'win32':\n    def a():\n        pass\n"
                 "else:\n    def a():\n        pass\n")
    assert _scope_of(rows, "a", 5) == _scope_of(rows, "a", 8)
    assert _scope_of(rows, "a", 5) == "", "a module-level binding's scope is the empty string"


# ---------------------------------------------------------------------------
# case 2 -- same method name in two different classes: DIFFERENT scopes. The
# carve-out that a shared name does not mean a shared scope, and its
# highest-mass member.
# ---------------------------------------------------------------------------
def test_same_method_name_in_two_classes_has_different_scopes():
    rows = _rows("class Foo:\n    def __init__(self):\n        pass\n\n\n"
                 "class Bar:\n    def __init__(self):\n        pass\n")
    assert _scope_of(rows, "__init__", 2) != _scope_of(rows, "__init__", 7)
    assert _scope_of(rows, "__init__", 2) == "Foo"
    assert _scope_of(rows, "__init__", 7) == "Bar"


# ---------------------------------------------------------------------------
# case 3 -- two defs of one name in a single class body: SAME scope. One shadows
# the other, so drawing either is picking.
# ---------------------------------------------------------------------------
def test_two_defs_of_one_name_in_a_class_body_share_one_scope():
    rows = _rows("class Foo:\n    def a(self):\n        pass\n\n    def a(self):\n        pass\n")
    assert _scope_of(rows, "a", 2) == _scope_of(rows, "a", 5) == "Foo"


# ---------------------------------------------------------------------------
# case 4 -- a nested def and a module-level def of one name: DIFFERENT scopes.
# ---------------------------------------------------------------------------
def test_a_nested_def_and_a_module_level_def_differ():
    rows = _rows("def outer():\n    def a():\n        pass\n    return a\n\n\n"
                 "def a():\n    pass\n")
    assert _scope_of(rows, "a", 2) != _scope_of(rows, "a", 7)
    assert _scope_of(rows, "a", 2) == "outer"
    assert _scope_of(rows, "a", 7) == ""


# ---------------------------------------------------------------------------
# case 5 -- the same nested name under two different parents: DIFFERENT scopes.
# ---------------------------------------------------------------------------
def test_the_same_nested_name_under_two_parents_differs():
    rows = _rows("def outer():\n    def a():\n        pass\n    return a\n\n\n"
                 "def other():\n    def a():\n        pass\n    return a\n")
    assert _scope_of(rows, "a", 2) != _scope_of(rows, "a", 8)
    assert _scope_of(rows, "a", 2) == "outer"
    assert _scope_of(rows, "a", 8) == "other"


# ---------------------------------------------------------------------------
# case 6 -- a def in a module-level try and another in its except: SAME scope.
# Neither suite opens one.
# ---------------------------------------------------------------------------
def test_defs_in_a_try_and_its_except_share_one_scope():
    rows = _rows("try:\n    import fast as impl\n\n    def a():\n        pass\n"
                 "except ImportError:\n    def a():\n        pass\n")
    assert _scope_of(rows, "a", 4) == _scope_of(rows, "a", 7) == ""


# ---------------------------------------------------------------------------
# case 7 -- a class declared twice, a method in each: SAME scope as each other.
# The later class shadows the earlier, so both methods contend for one name in
# one scope, and a key that disambiguated repeated enclosing names would miss it.
# ---------------------------------------------------------------------------
def test_methods_of_a_twice_declared_class_share_one_scope():
    rows = _rows("class Foo:\n    def m(self):\n        pass\n\n\n"
                 "class Foo:\n    def m(self):\n        pass\n")
    assert _scope_of(rows, "m", 2) == _scope_of(rows, "m", 7) == "Foo"


# ---------------------------------------------------------------------------
# the shape the field takes at depth, and the one every other language keeps
# ---------------------------------------------------------------------------
def test_a_method_inside_a_nested_function_carries_the_whole_chain():
    rows = _rows("class Outer:\n    def build(self):\n        class Inner:\n"
                 "            def deep(self):\n                pass\n        return Inner\n")
    assert _scope_of(rows, "build", 2) == "Outer"
    assert _scope_of(rows, "Inner", 3) == "Outer.build"
    assert _scope_of(rows, "deep", 4) == "Outer.build.Inner"


def test_every_row_carries_a_scope_even_at_module_level():
    rows = _rows("def a():\n    pass\n\n\nclass B:\n    pass\n")
    for (name, line), row in rows.items():
        assert "scope" in row, (name, line, "every row carries the field, never only some")
    assert _scope_of(rows, "a", 1) == ""
    assert _scope_of(rows, "B", 5) == ""


# ---------------------------------------------------------------------------
# the scope is the namespace a name BINDS INTO, which lexical enclosure alone
# gets wrong: a `global` or `nonlocal` declaration moves the binding outward
# while leaving the definition where it is written. Getting this wrong is the
# UNSAFE direction -- two definitions that contend for one name read as two
# scopes, so a consumer refusing same-scope collisions resolves both and picks.
# ---------------------------------------------------------------------------
def test_a_def_declared_global_binds_the_module_not_its_enclosing_function():
    """A `def` under `global name` rebinds the MODULE's name, so it shares a
    scope with the module-level definition of that name.

    The companion is the same shape WITHOUT the declaration, where the two
    genuinely do bind different scopes -- so a walker that answered "" for every
    nested def would fail here rather than pass this pin by accident.
    """
    declared = _rows("def helper():\n    return 1\n\n\ndef install():\n"
                     "    global helper\n\n    def helper():\n        return 2\n")
    assert _scope_of(declared, "helper", 1) == ""
    assert _scope_of(declared, "helper", 8) == "", (
        "a def under `global helper` binds the module's helper, so it shares "
        "the module scope rather than carrying its enclosing function")

    plain = _rows("def helper():\n    return 1\n\n\ndef install():\n"
                  "    def helper():\n        return 2\n")
    assert _scope_of(plain, "helper", 1) == ""
    assert _scope_of(plain, "helper", 6) == "install"


def test_a_def_declared_nonlocal_binds_the_enclosing_function_that_holds_it():
    """A `def` under `nonlocal name` rebinds the nearest enclosing function's
    name, so it shares that function's scope and not its own.

    The companion is the same nesting WITHOUT the declaration, where the inner
    definition belongs to the function it is written in.
    """
    declared = _rows("def outer():\n    def swap():\n        return 1\n\n"
                     "    def inner():\n        nonlocal swap\n\n"
                     "        def swap():\n            return 2\n    return inner\n")
    assert _scope_of(declared, "swap", 2) == "outer"
    assert _scope_of(declared, "swap", 8) == "outer", (
        "a def under `nonlocal swap` rebinds outer's swap, so it shares "
        "outer's scope rather than carrying outer.inner")

    plain = _rows("def outer():\n    def swap():\n        return 1\n\n"
                  "    def inner():\n\n        def swap():\n            return 2\n"
                  "    return inner\n")
    assert _scope_of(plain, "swap", 2) == "outer"
    assert _scope_of(plain, "swap", 7) == "outer.inner"


# ---------------------------------------------------------------------------
# the fallback arm: when the parse is refused the pattern reader runs, and its
# rows must carry the field too. A field present on one arm and absent on its
# fallback is a field a consumer cannot rely on at all.
# ---------------------------------------------------------------------------
def test_the_pattern_fallback_rows_carry_a_module_scope():
    """An unparseable file still yields rows, and every one carries `scope`.

    The pattern reader sees module-level definitions only, so "" is the only
    answer it can give -- but it must GIVE it, because a consumer that reads
    `row["scope"]` cannot know which arm produced the row.
    """
    refused = "def ok():\n    return 1\n\ndef broken(:\n    return 2\n"
    rows = sym.extract_python_symbols(refused)
    assert rows, "the fallback produced no rows, so this pin would pass over nothing"
    for row in rows:
        assert "scope" in row, (
            row.get("name"), "a fallback row carries no scope field")
        assert row["scope"] == "", (
            row.get("name"), row["scope"],
            "the pattern reader sees module scope only, so its rows are \"\"")
