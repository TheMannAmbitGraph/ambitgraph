r"""The Delimited named-fields mechanism and its hole skip.

The fixtures below carry the marker-census discipline IN each test rather
than beside it.

The spec set used here is TEST-LOCAL -- candidate C# specs as fixtures
proving the MECHANISM, not the shipped language table. Spec ORDER
(two-prefix before one-prefix) is exercised here so the mechanism's order
sensitivity is pinned, without deciding the shipped table.
"""
import pytest

from ambitgraph.symbols import Delimited, blank

# ---------------------------------------------------------------- test-local specs
KW = dict(line_comments=("//",), block_comments=(("/*", "*/"),),
          strings=('"', "'"))

RAW = Delimited(r'("{3,})', '%s', strict_unterminated=True)
VERBATIM = Delimited(r'@()"', '"%s', doubled_closer_escapes=True,
                     strict_unterminated=True)
INTERP_VERBATIM = Delimited(r'[$@]{2}()"', '"%s', doubled_closer_escapes=True,
                            strict_unterminated=True, hole_open="{",
                            hole_close="}", hole_quotes=('"', "'"),
                            doubled_hole_escapes=True)
INTERP_ORDINARY = Delimited(r'\$()"', '"%s', escapes=True, single_line=True,
                            hole_open="{", hole_close="}",
                            hole_quotes=('"', "'"), doubled_hole_escapes=True)
# ORDER MATTERS: two-prefix before one-prefix, or $@" is read as an
# ordinary interpolated string with an escape-aware closer.
SPECS = (RAW, VERBATIM, INTERP_VERBATIM, INTERP_ORDINARY)


def _blanked(src, specs=SPECS):
    return blank(src, delimited=specs, **KW)


def _census(src, marker):
    """The marker discipline, in the test: a marker that occurs other than exactly
    once in its own source cannot discriminate a leak from a mention."""
    assert src.count(marker) == 1, (
        "fixture defect: marker %r occurs %d times in its own source; the "
        "row would be unreadable" % (marker, src.count(marker)))


# ------------------------------------------------------------- the constructor
def test_unknown_keyword_is_a_loud_typeerror():
    """Named fields are stricter than a positional four-element ceiling:
    a MISSPELLED field is refused too."""
    with pytest.raises(TypeError):
        Delimited(r'x', '%s', strict_untermnated=True)  # deliberate typo


def test_non_bool_flags_are_refused_at_construction():
    for field in ("doubled_closer_escapes", "strict_unterminated",
                  "escapes", "single_line", "quoted_string"):
        with pytest.raises(TypeError):
            Delimited(r'x', '%s', **{field: 1})


def test_a_half_declared_hole_is_refused():
    """hole_open and hole_close together or not at all -- a half-declared
    hole would open spans it cannot close."""
    with pytest.raises(ValueError):
        Delimited(r'x', '%s', hole_open="{")
    with pytest.raises(ValueError):
        Delimited(r'x', '%s', hole_close="}")


def test_single_line_without_a_walk_routing_axis_is_refused():
    """single_line with neither
    escapes nor a hole routes to the FAST path, which has no newline arm --
    the axis would be ACCEPTED and silently unenforced, a missing same-line
    closer found on a later line crossing the very newline it exists to
    stop at. Refused at construction like the half-declared hole."""
    with pytest.raises(ValueError):
        Delimited(r'x', '%s', single_line=True)
    # the routed form stays constructible -- the guard is about ROUTING,
    # not about the axis itself
    Delimited(r'x', '%s', single_line=True, escapes=True)


def test_frozen_and_hashable():
    """Frozen because a spec is a constant of its language; hashable because
    the compile cache keys on it."""
    d = Delimited(r'x', '%s')
    with pytest.raises(AttributeError):
        d.escapes = True
    assert hash(d) == hash(Delimited(r'x', '%s'))
    assert d == Delimited(r'x', '%s')
    assert d != Delimited(r'y', '%s')


# ---------------------------------------------- the leaks the hole skip closes
def test_f1_ordinary_interpolated_nested_string_no_longer_leaks():
    """The single-prefix form: with the one-prefix spec routed in and the
    hole skipped, the nested call's string is span content."""
    src = 'var q = $"{Host("zq")}"; int TAIL = 2;\n'
    _census(src, "zq")
    out = _blanked(src)
    assert "zq" not in out
    assert "int TAIL = 2;" in out
    assert len(out) == len(src)


def test_f2_interp_verbatim_nested_verbatim_no_longer_leaks():
    src = 'var q = $@"a {b ?? @"zc"} d"; int TAIL = 2;\n'
    _census(src, "zc")
    out = _blanked(src)
    assert "zc" not in out
    assert "int TAIL = 2;" in out


def test_f3_comment_marker_in_a_hole_tail_stays_span_content():
    """A comment marker in the literal's own text, after the hole has closed,
    is text: the // is blanked WITH the span, never parsed as a comment that
    swallows code. (A comment inside the hole itself is code's comment and is
    read as one; tests/test_delimited_hole_reading.py pins that.)"""
    src = 'var q = $@"a {Foo("zz")} // not code"; int TAIL = 2;\n'
    _census(src, "zz")
    out = _blanked(src)
    assert "zz" not in out
    assert "int TAIL = 2;" in out


# ------------------------------------------------------------------- controls
def test_c1_hole_without_nested_quote_behaves():
    src = 'var q = $@"Hello {name} bye"; int TAIL = 2;\n'
    out = _blanked(src)
    assert "int TAIL = 2;" in out
    assert "Hello" not in out


def test_c2_doubled_brace_is_literal_content_not_a_hole():
    src = 'var q = $@"a {{literal}} b"; int TAIL = 2;\n'
    out = _blanked(src)
    assert "literal" not in out
    assert "int TAIL = 2;" in out


def test_c3_genuinely_unterminated_stays_unterminated():
    """A reference that made every row green would be a reference to
    distrust: the strict spec reports, the blanking caller blanks to EOF,
    and the code after the break is NOT resurrected."""
    src = 'var q = $@"a {b} c\nint NOTAIL = 2;\n'
    out = _blanked(src)
    assert len(out) == len(src)
    assert "NOTAIL" not in out


def test_c4_trailing_backslash_verbatim_unchanged():
    """The escapes axis must not leak into forms that did not declare it:
    a verbatim string ending in a backslash closes exactly where it always
    did."""
    src = 'var p = @"C:\\"; int TAIL = 2;\n'
    out = _blanked(src)
    assert "int TAIL = 2;" in out


# ------------------------------------------- the escapes and single_line axes
def test_escapes_axis_an_escaped_closer_does_not_close():
    src = 'var q = $"a \\" b zq"; int TAIL = 2;\n'
    _census(src, "zq")
    out = _blanked(src)
    assert "zq" not in out, "the escaped quote closed the span early"
    assert "int TAIL = 2;" in out


def test_single_line_axis_fails_closed_at_the_newline():
    """An ordinary interpolated string is single-line in C#: an unclosed one
    must not swallow the next line."""
    src = 'var q = $"open {h\nint TAIL = 2;\n'
    out = _blanked(src)
    assert "int TAIL = 2;" in out


def test_single_line_hole_arm_fails_closed_independently_of_the_closer_arm():
    """single_line has TWO arms -- the closer walk and
    the hole walk -- and the fixture above discriminates only the closer
    arm (drop the hole arm and the closer arm's close-at-newline RESCUES
    it to green). THIS shape is the hole arm's own: the hole closes on a
    LATER line with the span closer after it. With the arm, the span
    fail-closes at line 1 and line 2 stays live code; without it, the hole
    walk crosses the newline, the span closes on line 2, and zq is blanked
    away as span content. With the hole walk's newline arm removed, this
    reds while its sibling stays green."""
    # The marker sits BEFORE the span-closer on line 2, deliberately: once
    # the span fail-closes at the newline (the correct behaviour), the `"`
    # after `zq}` is a dangling ordinary-string opener (KW carries
    # strings=('"',)) that blanks the rest of the line -- so a marker placed
    # AFTER that quote would be eaten by the string regardless of the hole
    # arm, confounding the test. Placed before the closer, `zq` survives iff
    # the span closed at the newline (hole arm present) and is blanked iff
    # the hole walk crossed the newline to find `}` on line 2 (arm removed).
    src = 'var q = $"x{\nzq}"; ok\n'
    _census(src, "zq")
    out = _blanked(src)
    assert "zq" in out, (
        "the hole walk crossed the newline and the span swallowed line 2: %r"
        % out)
    assert len(out) == len(src)


def test_recursion_a_nested_interpolated_string_gets_its_own_hole_skip():
    """_skip_hole consumes nested literals with the SAME spec set,
    recursively -- no second implementation. The inner $"..." inside the
    outer hole carries its own hole whose quote must not close the outer."""
    src = 'var q = $@"x {A($"i{B("zq")}n")} y"; int TAIL = 2;\n'
    _census(src, "zq")
    out = _blanked(src)
    assert "zq" not in out
    assert "int TAIL = 2;" in out


# ------------------------------------------- positional tuples are refused
def test_positional_tuples_are_refused():
    """A positional tuple is refused LOUDLY -- a silent coercion would
    revive the positional reader and its base-drift hazard."""
    tup = (r"`", "%s`", False, True)
    src = "var s = `raw \\ text zq` + rest; // tail\n"
    _census(src, "zq")
    with pytest.raises(TypeError) as refused:
        blank(src, delimited=(tup,), **KW)
    assert str(refused.value).endswith(
        "(tuple). A positional tuple is not accepted; spell the spec with "
        "Delimited.")
    named = Delimited(r"`", "%s`", strict_unterminated=True)
    out = blank(src, delimited=(named,), **KW)
    assert "zq" not in out
