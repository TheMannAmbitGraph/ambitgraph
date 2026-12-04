"""The rename-aware identity rung.
Three rungs classify a DRIFTED pair (already proven not byte-identical
after each side's own top-level name is blanked, i.e. `normalize_def` disagrees):

  1. alpha-equivalent  — identical after a strict, consistent, BIJECTIVE
     renaming of LOCALLY-BOUND names only (params, local assigns, comprehension
     vars, the defined name itself). Free names (imports, globals, base
     classes, attribute names, keyword-arg names at call sites, string
     literals) must be byte-identical — never alpha-noise (a different base
     class is different BEHAVIOR, not a renaming).
  2. parameterizable — identical after the SAME bijective bound-name rename,
     but the divergence ALSO includes free names, expressible as N discrete
     substitution points.
  3. genuinely-drifted — anything else (structural drift, an inconsistent or
     non-bijective mapping, a disqualified free-name position diverging).

Plus `unmeasurable` for unparseable/unresolvable input — named, never folded
into a rung.

Sampled-behavior equality is PERMANENTLY BANNED as merge evidence —
this whole module is a deterministic, syntactic, AST-level proof. No fixture
here ever asserts equivalence by running the code and comparing outputs.
"""
import textwrap

import pytest

from ambitgraph.merge import classify_identity_pair, plan_merge


def dedent(s):
    return textwrap.dedent(s).strip("\n") + "\n"


def rung(code_a, name_a, code_b, name_b, kind="function"):
    return classify_identity_pair(code_a, name_a, code_b, name_b, kind=kind)


# --- rung 1: alpha-equivalent -----------------------------------------------

def test_bound_only_rename_is_alpha_equivalent():
    a = dedent('''
        def calc_total(items, tax_rate):
            subtotal = 0
            for item in items:
                subtotal += item.price
            return subtotal * (1 + tax_rate)
    ''')
    b = dedent('''
        def compute_sum(rows, rate):
            running = 0
            for row in rows:
                running += row.price
            return running * (1 + rate)
    ''')
    r = rung(a, "calc_total", b, "compute_sum")
    assert r["rung"] == "alpha_equivalent"


def test_consistent_positional_swap_is_alpha_equivalent():
    a = dedent('''
        def f(a, b):
            return a + b * 2
    ''')
    b = dedent('''
        def g(x, y):
            return x + y * 2
    ''')
    assert rung(a, "f", b, "g")["rung"] == "alpha_equivalent"


# --- boundary: the a<->b swap that CROSSES meanings must fail --------------

def test_crossing_swap_is_not_alpha_equivalent():
    # f(a, b) = a - b ; g(a, b) = b - a — same two names, same two params,
    # but the SECOND copy uses them in the opposite role. A bijective
    # rename cannot turn one into the other (it isn't a renaming at all,
    # it's a different computation), so this must NOT be alpha-equivalent.
    a = dedent('''
        def f(a, b):
            return a - b
    ''')
    b = dedent('''
        def g(a, b):
            return b - a
    ''')
    r = rung(a, "f", b, "g")
    assert r["rung"] not in ("alpha_equivalent", "parameterizable")
    assert r["rung"] == "genuinely_drifted"


def test_ab_swap_via_different_names_still_crosses_and_fails():
    a = dedent('''
        def f(a, b):
            return a - b
    ''')
    b = dedent('''
        def g(p, q):
            return q - p
    ''')
    r = rung(a, "f", b, "g")
    assert r["rung"] == "genuinely_drifted"


# --- boundary: free-vs-bound edge, attribute names -------------------------

def test_attribute_name_divergence_is_parameterizable():
    a = dedent('''
        def read(x):
            return x.value
    ''')
    b = dedent('''
        def read(y):
            return y.amount
    ''')
    r = rung(a, "read", b, "read")
    assert r["rung"] == "parameterizable"
    assert r["n"] == 1
    subs = r["substitutions"]
    # the substitution point's identity is the
    # WHOLE attribute expression, not the bare
    # trailing attr name — otherwise two structurally distinct expressions
    # on different bases collapse into one reported point.
    assert subs == [{"kind": "attr", "a": "x.value", "b": "y.amount"}]


def test_attribute_name_on_a_bound_local_still_alpha_equivalent_when_same():
    # only the LOCAL variable holding the object is renamed; the attribute
    # it reaches for is byte-identical — must stay alpha-equivalent, not
    # get swept into parameterizable by mistake.
    a = dedent('''
        def read(x):
            return x.value
    ''')
    b = dedent('''
        def read(record):
            return record.value
    ''')
    assert rung(a, "read", b, "read")["rung"] == "alpha_equivalent"


# --- boundary: free-vs-bound edge, base classes -----------------------------

def test_base_class_divergence_disqualifies_even_with_identical_body():
    # a different imported base class is different
    # BEHAVIOR, never alpha-noise, and never a safe "template hole" either
    # (it changes the whole class's MRO) — must land genuinely_drifted,
    # not parameterizable.
    a = dedent('''
        class Widget(BaseA):
            def value(self):
                return 1
    ''')
    b = dedent('''
        class Widget(BaseB):
            def value(self):
                return 1
    ''')
    r = rung(a, "Widget", b, "Widget", kind="class")
    assert r["rung"] == "genuinely_drifted"


def test_identical_base_class_with_bound_rename_is_alpha_equivalent():
    a = dedent('''
        class Widget(BaseA):
            def compute(self, count):
                total = 0
                for i in range(count):
                    total += i
                return total
    ''')
    b = dedent('''
        class Widget(BaseA):
            def compute(self, n):
                acc = 0
                for i in range(n):
                    acc += i
                return acc
    ''')
    r = rung(a, "Widget", b, "Widget", kind="class")
    assert r["rung"] == "alpha_equivalent"


# --- boundary: a string-literal difference ----------------------------------

def test_string_literal_difference_disqualifies():
    a = dedent('''
        def greet(name):
            return f"hello {name}"
    ''')
    b = dedent('''
        def greet(who):
            return f"hi {who}"
    ''')
    r = rung(a, "greet", b, "greet")
    assert r["rung"] == "genuinely_drifted"


def test_string_literal_difference_is_never_a_substitution_point():
    # even in a body that OTHERWISE only has one free-name divergence, a
    # string-literal difference must still hard-disqualify — literals are
    # not "names" and are never eligible as a parameterizable point.
    a = dedent('''
        def go(x):
            log(DOMAIN_A)
            return f"value={x}"
    ''')
    b = dedent('''
        def go(y):
            log(DOMAIN_B)
            return f"value is {y}"
    ''')
    r = rung(a, "go", b, "go")
    assert r["rung"] == "genuinely_drifted"


# --- the scope model must be FRAME-WIDE,
# not positional — Python decides local-vs-free for a whole frame at
# compile time, so a name bound LATER in the frame still makes every
# EARLIER reference to that spelling local too (a real UnboundLocalError
# on the side where it's shadowed, if the earlier reference runs first).
# A purely positional "bound so far" model misses this class entirely. -----

def test_bound_rename_shadowing_a_free_name_later_in_the_same_frame_is_drifted():
    # copy A never binds `helper` at all (free — an import elsewhere); copy
    # B's LOCAL `tmp` is renamed to `helper`, which shadows the free name
    # for the WHOLE frame under real Python scoping — including the
    # earlier `helper(x)` call, which becomes a read of the not-yet-assigned
    # local (UnboundLocalError at runtime). A positional walk sees the
    # earlier reference before `helper`'s own Store and wrongly treats it
    # as free-vs-free (same spelling); the frame-wide scope model must
    # catch the mismatch instead.
    a = dedent('''
        def f(x):
            y = helper(x)
            tmp = y
            return tmp
    ''')
    b = dedent('''
        def f(x):
            y = helper(x)
            helper = y
            return helper
    ''')
    r = rung(a, "f", b, "f")
    assert r["rung"] == "genuinely_drifted"


def test_bound_rename_shadowing_a_free_name_read_from_a_nested_frame_is_drifted():
    # the nested closure `g` reads `scale` (byte-identical text on both
    # sides). On copy A nothing in the outer frame binds `scale`, so g's
    # read is genuinely free (resolves outside). On copy B the outer local
    # `factor` is renamed to `scale`, which — because it is bound
    # SOMEWHERE in the outer frame — makes g's read of `scale` resolve to
    # that LOCAL under real Python closure rules, not the same free name A
    # reads. Same spelling on both sides must not hide the mismatch.
    a = dedent('''
        def f(items):
            def g(v):
                return v * scale
            factor = 100
            return [g(i) for i in items] + [factor]
    ''')
    b = dedent('''
        def f(items):
            def g(v):
                return v * scale
            scale = 100
            return [g(i) for i in items] + [scale]
    ''')
    r = rung(a, "f", b, "f")
    assert r["rung"] == "genuinely_drifted"


# --- `global`/`nonlocal` names must resolve
# through the SAME bijection as any other bound reference, never compared
# as raw text — equal spellings prove nothing about which enclosing
# variable each side actually mutates. ---------------------------------------

def test_nonlocal_names_resolve_through_the_bijection_not_raw_spelling():
    # outer bijection (by order of first appearance): x_A<->y_B, y_A<->x_B
    # — the two copies' locals are CROSSED. Both inner `g`s say
    # `nonlocal x` (identical spelling), but under the established mapping
    # that is not the same counterpart on both sides: A's `g` mutates the
    # variable paired with B's `y`, not B's `x`. Real behavior differs
    # (A() == (99, 2), B() == (1, 99)) — must not classify as equivalent.
    a = dedent('''
        def f():
            x = 1
            y = 2
            def g():
                nonlocal x
                x = 99
            g()
            return (x, y)
    ''')
    b = dedent('''
        def f():
            y = 1
            x = 2
            def g():
                nonlocal x
                x = 99
            g()
            return (y, x)
    ''')
    r = rung(a, "f", b, "f")
    assert r["rung"] == "genuinely_drifted"


# --- boundary: nested scopes shadowing --------------------------------------

def test_shadowed_inner_scope_renamed_independently_is_alpha_equivalent():
    # outer param 'a' maps to 'p'; the nested helper's OWN param, also
    # spelled 'a' in copy A, shadows it and maps independently to 'q' in
    # copy B — must not be confused with the outer mapping.
    a = dedent('''
        def f(a, b):
            def helper(a):
                return a + 1
            return helper(a) + b
    ''')
    b = dedent('''
        def g(p, q):
            def helper(q):
                return q + 1
            return helper(p) + q
    ''')
    assert rung(a, "f", b, "g")["rung"] == "alpha_equivalent"


def test_shadowing_does_not_mask_a_genuine_cross_reference():
    # same shape as above, but the OUTER call now crosses which param
    # feeds `helper` — the inner scopes still resolve fine on their own,
    # proving the scope stack doesn't just get confused into a false
    # positive OR a false refusal; the genuine outer-level mismatch must
    # still be caught.
    a = dedent('''
        def f(a, b):
            def helper(a):
                return a + 1
            return helper(b) + a
    ''')
    b = dedent('''
        def g(p, q):
            def helper(q):
                return q + 1
            return helper(p) + q
    ''')
    assert rung(a, "f", b, "g")["rung"] == "genuinely_drifted"


def test_comprehension_target_shadowing_is_alpha_equivalent():
    a = dedent('''
        def f(items, x):
            total = x
            squares = [x * x for x in items]
            return total, squares
    ''')
    b = dedent('''
        def g(values, y):
            total = y
            squares = [y * y for y in values]
            return total, squares
    ''')
    assert rung(a, "f", b, "g")["rung"] == "alpha_equivalent"


# --- boundary: decorators ----------------------------------------------------

def test_identical_decorator_does_not_block_alpha_equivalence():
    a = dedent('''
        @functools.lru_cache(maxsize=None)
        def calc(a, b):
            return a + b
    ''')
    b = dedent('''
        @functools.lru_cache(maxsize=None)
        def calc(x, y):
            return x + y
    ''')
    assert rung(a, "calc", b, "calc")["rung"] == "alpha_equivalent"


def test_decorator_argument_divergence_disqualifies():
    # a decorator's own arguments are a STRICT zone — same reasoning as
    # base classes (a different registered route/name is different
    # behavior, not a template hole).
    a = dedent('''
        @app.route("/widgets")
        def handler(request):
            return request.body
    ''')
    b = dedent('''
        @app.route("/gadgets")
        def handler(request):
            return request.body
    ''')
    r = rung(a, "handler", b, "handler")
    assert r["rung"] == "genuinely_drifted"


def test_decorator_name_divergence_disqualifies():
    a = dedent('''
        @cache_forever
        def calc(a):
            return a
    ''')
    b = dedent('''
        @recompute_always
        def calc(a):
            return a
    ''')
    r = rung(a, "calc", b, "calc")
    assert r["rung"] == "genuinely_drifted"


# --- rung 2: parameterizable, general shape ---------------------------------

def test_free_name_divergence_is_parameterizable_with_named_substitution():
    a = dedent('''
        def build(x):
            return DOMAIN_A + str(x)
    ''')
    b = dedent('''
        def build(y):
            return DOMAIN_B + str(y)
    ''')
    r = rung(a, "build", b, "build")
    assert r["rung"] == "parameterizable"
    assert r["n"] == 1
    assert r["substitutions"] == [
        {"kind": "name", "a": "DOMAIN_A", "b": "DOMAIN_B"}]


def test_two_discrete_substitution_points_both_named():
    a = dedent('''
        def build(x):
            record(DOMAIN_A)
            return x.value_a
    ''')
    b = dedent('''
        def build(y):
            record(DOMAIN_B)
            return y.value_b
    ''')
    r = rung(a, "build", b, "build")
    assert r["rung"] == "parameterizable"
    assert r["n"] == 2
    kinds = {(s["kind"], s["a"], s["b"]) for s in r["substitutions"]}
    assert ("name", "DOMAIN_A", "DOMAIN_B") in kinds
    assert ("attr", "x.value_a", "y.value_b") in kinds


def test_attribute_substitution_point_identity_includes_the_base_expression():
    # two attribute accesses on DIFFERENT
    # bases that happen to share the same suffix rename must not collapse
    # into one substitution point — the base is part of the expression
    # being renamed (the binding is the whole expression, such as
    # `Platform.MEDIA_PLAYER`, never its suffix alone).
    a = dedent('''
        def f():
            register(Platform.FOO)
            register(Other.FOO)
    ''')
    b = dedent('''
        def f():
            register(Platform.BAR)
            register(Other.BAR)
    ''')
    r = rung(a, "f", b, "f")
    assert r["rung"] == "parameterizable"
    assert r["n"] == 2
    subs = {(s["a"], s["b"]) for s in r["substitutions"]}
    assert subs == {("Platform.FOO", "Platform.BAR"),
                    ("Other.FOO", "Other.BAR")}


def test_inconsistent_free_name_substitution_is_genuinely_drifted():
    # `DOMAIN_A` would have to substitute for TWO different names — not a
    # single discrete point, so this is drift wearing a rename's clothes.
    a = dedent('''
        def build(x):
            first = DOMAIN_A
            second = DOMAIN_A
            return first, second, x
    ''')
    b = dedent('''
        def build(y):
            first = DOMAIN_B
            second = DOMAIN_C
            return first, second, y
    ''')
    r = rung(a, "build", b, "build")
    assert r["rung"] == "genuinely_drifted"


def test_keyword_argument_name_divergence_is_never_a_substitution_point():
    # "keyword-argument names at call sites into foreign code" — changing
    # WHICH parameter receives a value is too structurally risky to ever
    # be a template hole.
    a = dedent('''
        def go(x):
            return call(value=x)
    ''')
    b = dedent('''
        def go(y):
            return call(amount=y)
    ''')
    r = rung(a, "go", b, "go")
    assert r["rung"] == "genuinely_drifted"


# --- rung 3: genuinely-drifted, structural ----------------------------------

def test_structural_drift_different_statements_is_genuinely_drifted():
    a = dedent('''
        def f(x):
            if x:
                return 1
            return 0
    ''')
    b = dedent('''
        def g(y):
            return 1 if y else 0
    ''')
    assert rung(a, "f", b, "g")["rung"] == "genuinely_drifted"


def test_different_arity_is_genuinely_drifted():
    a = dedent('''
        def f(x, y):
            return x + y
    ''')
    b = dedent('''
        def g(x):
            return x
    ''')
    assert rung(a, "f", b, "g")["rung"] == "genuinely_drifted"


def test_async_vs_sync_is_genuinely_drifted():
    a = dedent('''
        async def f(x):
            return x
    ''')
    b = dedent('''
        def g(x):
            return x
    ''')
    assert rung(a, "f", b, "g")["rung"] == "genuinely_drifted"


# --- unmeasurable ------------------------------------------------------------

def test_unparseable_source_is_unmeasurable():
    a = "def f(x):\n    return x\n"
    b = "def g(x)\n    return x\n"          # missing colon: SyntaxError
    r = rung(a, "f", b, "g")
    assert r["rung"] == "unmeasurable"


def test_docstrings_are_ignored():
    a = dedent('''
        def f(x):
            """Docstring one."""
            return x
    ''')
    b = dedent('''
        def g(y):
            """A completely different docstring, even different length!"""
            return y
    ''')
    assert rung(a, "f", b, "g")["rung"] == "alpha_equivalent"


# --- whole-class shape -------------------------------------------------

def test_class_method_body_bound_rename_is_alpha_equivalent():
    a = dedent('''
        class Sensor(SensorEntity):
            def __init__(self, coordinator):
                self._coordinator = coordinator

            def update(self):
                value = self._coordinator.data
                return value
    ''')
    b = dedent('''
        class Sensor(SensorEntity):
            def __init__(self, coord):
                self._coordinator = coord

            def update(self):
                v = self._coordinator.data
                return v
    ''')
    r = rung(a, "Sensor", b, "Sensor", kind="class")
    assert r["rung"] == "alpha_equivalent"


def test_class_attribute_value_identifier_divergence_is_parameterizable():
    # the measured real shape: template class twins differing only by
    # an identifier substitution in a class-level attribute value.
    a = dedent('''
        class Description(EntityDescription):
            key = "temperature"
            device_class = SensorDeviceClass.TEMPERATURE
    ''')
    b = dedent('''
        class Description(EntityDescription):
            key = "temperature"
            device_class = SensorDeviceClass.HUMIDITY
    ''')
    r = rung(a, "Description", b, "Description", kind="class")
    assert r["rung"] == "parameterizable"
    assert r["substitutions"] == [
        {"kind": "attr", "a": "SensorDeviceClass.TEMPERATURE",
         "b": "SensorDeviceClass.HUMIDITY"}]


def test_class_method_name_divergence_is_parameterizable_not_bound():
    # a method's own NAME is an external contract (called as
    # `instance.method()` from outside) — divergence there is a free-name
    # substitution candidate, never silently folded into the bound-rename
    # bijection.
    a = dedent('''
        class Widget(Base):
            def render_a(self):
                return 1
    ''')
    b = dedent('''
        class Widget(Base):
            def render_b(self):
                return 1
    ''')
    r = rung(a, "Widget", b, "Widget", kind="class")
    assert r["rung"] == "parameterizable"
    assert r["substitutions"] == [
        {"kind": "def_name", "a": "render_a", "b": "render_b"}]


def test_class_mixing_shape_with_function_is_handled_by_caller_not_here():
    # classify_identity_pair trusts `kind`; plan_merge is what refuses a
    # cluster mixing a class and a function BEFORE reaching this — but a
    # kind mismatch against the actual node is still an honest refusal,
    # never a guess.
    fn = "def f(x):\n    return x\n"
    cls = "class C:\n    pass\n"
    r = rung(fn, "f", cls, "C", kind="function")
    assert r["rung"] == "unmeasurable"


# --- wiring: plan_merge reuses this rung (it refines drifted; it does not
# fork a parallel checker) --------------------------------------------------

@pytest.fixture
def alpha_repo(tmp_path):
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text(dedent('''
        """Module a."""

        def calc_total(items, tax_rate):
            subtotal = 0
            for item in items:
                subtotal += item.price
            return subtotal * (1 + tax_rate)
    '''), encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(dedent('''
        """Module b."""

        def compute_sum(rows, rate):
            running = 0
            for row in rows:
                running += row.price
            return running * (1 + rate)
    '''), encoding="utf-8")
    return repo


ALPHA_CLUSTER = {"id": "dup900", "size": 2, "medoid": "pkg/a.py::calc_total",
                  "mean_similarity": 0.95, "mean_drift": 0.05,
                  "members": [
                      {"anchor": "pkg/a.py::calc_total", "file": "pkg/a.py",
                       "line": 3, "drift": 0.05},
                      {"anchor": "pkg/b.py::compute_sum", "file": "pkg/b.py",
                       "line": 3, "drift": 0.05}]}


# an alpha-equivalent pair may still rename
# PARAMETER names, which are a caller-visible keyword contract — aliasing a
# site straight to the medoid (the only executable shape the literal path
# knows) silently replaces that site's own parameter spelling, breaking any
# existing keyword caller. v0's literal merge path never merges on a
# bound-rename proof alone; this rung is measured and reported, and no
# command merges it: the parameterized path refuses it too, since the copies
# have no free-name difference for a parameter to carry.

def test_plan_merge_refuses_an_alpha_equivalent_pair(alpha_repo):
    plan = plan_merge(ALPHA_CLUSTER, alpha_repo)
    assert not plan["ok"]
    assert "alpha-equivalent" in plan["reason"]
    assert "parameter" in plan["reason"]
    # the refusal says plainly that no command merges these copies, and
    # points the reader at no other path that would refuse them in turn
    assert "no command merges these copies" in plan["reason"]
    assert "future" not in plan["reason"]
    assert "motion" not in plan["reason"]


def test_plan_merge_refusal_protects_an_existing_keyword_caller(tmp_path):
    # an ordinary existing caller uses pkg/b.py's OWN parameter spelling by
    # keyword. A merge that aliased b.py straight to a.py's calc_total would
    # crash this caller with TypeError (calc_total() got an unexpected
    # keyword argument 'rows'). Refusing the merge means the caller is
    # simply never touched.
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text(dedent('''
        """Module a."""

        def calc_total(items, tax_rate):
            subtotal = 0
            for item in items:
                subtotal += item.price
            return subtotal * (1 + tax_rate)
    '''), encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(dedent('''
        """Module b."""

        def compute_sum(rows, rate):
            running = 0
            for row in rows:
                running += row.price
            return running * (1 + rate)
    '''), encoding="utf-8")
    b_before = (repo / "pkg" / "b.py").read_text(encoding="utf-8")
    plan = plan_merge(ALPHA_CLUSTER, repo)
    assert not plan["ok"]
    # never applied — the site file is untouched, so the existing
    # `compute_sum(rows=rows, rate=0.2)` caller keeps working exactly as
    # before
    assert (repo / "pkg" / "b.py").read_text(encoding="utf-8") == b_before


def test_plan_merge_refuses_parameterizable_pair_naming_substitution_points(
        tmp_path):
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text(dedent('''
        """Module a."""

        def build(x):
            return DOMAIN_A + str(x)
    '''), encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(dedent('''
        """Module b."""

        def build(y):
            return DOMAIN_B + str(y)
    '''), encoding="utf-8")
    cluster = {"id": "dup901", "size": 2, "medoid": "pkg/a.py::build",
               "mean_similarity": 0.9, "mean_drift": 0.1,
               "members": [
                   {"anchor": "pkg/a.py::build", "file": "pkg/a.py",
                    "line": 3, "drift": 0.1},
                   {"anchor": "pkg/b.py::build", "file": "pkg/b.py",
                    "line": 3, "drift": 0.1}]}
    plan = plan_merge(cluster, repo)
    assert not plan["ok"]
    assert "DOMAIN_A" in plan["reason"]
    assert "DOMAIN_B" in plan["reason"]
    assert "parameterized" in plan["reason"] or "parameterizable" \
        in plan["reason"]
    # the refusal names the command that can take such copies
    assert "`ambit merge --parameterized`" in plan["reason"]
    assert "motion" not in plan["reason"]
    # the shape that command takes is stated as a requirement it always
    # holds, not as one example among others
    assert ("only undecorated `async def` copies in one directory"
            in plan["reason"])
    assert "such as" not in plan["reason"]


def test_plan_merge_still_refuses_genuine_structural_drift(tmp_path):
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text(dedent('''
        """Module a."""

        def r2(value):
            return round(value, 2)
    '''), encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(dedent('''
        """Module b."""

        def r2(value):
            return round(value, 3)
    '''), encoding="utf-8")
    cluster = {"id": "dup902", "size": 2, "medoid": "pkg/a.py::r2",
               "mean_similarity": 0.9, "mean_drift": 0.1,
               "members": [
                   {"anchor": "pkg/a.py::r2", "file": "pkg/a.py", "line": 3,
                    "drift": 0.1},
                   {"anchor": "pkg/b.py::r2", "file": "pkg/b.py", "line": 3,
                    "drift": 0.1}]}
    plan = plan_merge(cluster, repo)
    assert not plan["ok"]
    assert "not identical" in plan["reason"]
    assert "human-reviewed" in plan["reason"]
