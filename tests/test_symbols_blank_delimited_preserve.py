"""The delimiter-echo primitive in preserve mode, and the interior fallback.

TWO PARTS, ONE MECHANISM. blank() takes `preserve_delimited`: the
delimiter-echo primitive (opener capturing a delimiter, closer built from
that capture — a fixed-pair `passthrough` cannot express it) in PRESERVE
mode: the span is recognized ATOMICALLY, so a comment marker inside it is
never examined, and the payload survives verbatim — the same
blank-vs-preserve pair `strings`/`preserve_strings` already form, one
primitive over. And `_blank_lang_interior`'s FALLBACK takes the `.pop`
shape rather than a bare `= ()` (which leaves strings unrecognized
entirely — the marker-inside-a-string leak), moving the capability key the
same way: comments-only semantics done correctly for every non-java lang
that reaches gate matching.

The fallback is pinned in both directions below: string/raw payload
survives AND is recognized. Inertness is pinned too: no
`preserve_delimited` argument ⇒ byte-identical
output (the inertness pin at the end of this file), and the existing
suites are that pin's broad form.
"""
import pytest

from ambitgraph.symbols import Delimited, blank, blank_for_gate_matching

# C++'s raw string R"d( ... )d": the closer echoes the opener's captured d
CPP_SPEC = (Delimited(r'R"([^()\\\s]{0,16})\(', ')%s"'),)


# --- the preserve mode itself -------------------------------------------


def test_p1_a_preserved_raw_span_survives_verbatim_and_real_comments_blank():
    """Recognition AND preservation at once: the payload (including its
    own `//`) survives, while a real comment outside the span blanks."""
    src = 'auto s = R"(a // b)"; // real\n'
    out = blank(src, line_comments=("//",), preserve_delimited=CPP_SPEC)
    assert 'R"(a // b)"' in out, "the raw span must survive whole"
    assert "real" not in out, "the real comment must still blank"
    assert len(out) == len(src) and out.count("\n") == src.count("\n")


def test_p2_a_comment_opener_inside_a_preserved_span_opens_nothing():
    """The span is consumed atomically: a `/*` in the payload is data,
    and a real block comment after it still blanks normally."""
    src = 'auto s = R"(x /* y)"; /* c */ int z;\n'
    out = blank(src, block_comments=(("/*", "*/"),),
                preserve_delimited=CPP_SPEC)
    assert 'R"(x /* y)"' in out
    assert " c " not in out, "the real block comment must blank"
    assert "int z;" in out, "code after the real comment is untouched"


def test_p3_the_echo_is_honored_in_preserve_mode():
    """The closer is an exact literal built from THIS opener's capture:
    the span must not close on `)b"`. A plain shape ('R"a(x)b"y)a"'
    survives verbatim) would pass with the branch DISABLED (nothing
    touches the text) and under an early close too (nothing after the
    false closer changes). The discriminating shape puts a
    LIVE comment marker between the false closer and the true one: only
    the correct echo keeps it as payload — a disabled branch or an early
    close both let it blank ')a"' away. One case, three states told
    apart."""
    src = 'auto s = R"a(x)b" // t )a"; // real\n'
    out = blank(src, line_comments=("//",), preserve_delimited=CPP_SPEC)
    assert 'R"a(x)b" // t )a"' in out, \
        "closed early on ')b\"' or never recognized the span"
    assert "real" not in out, "the real trailing comment must still blank"


# --- the interior fallback ----------------------------------------------


def test_p4_the_fallback_keeps_a_string_borne_marker_from_leaking():
    """With strings unrecognized (a bare `= ()`), the `//` inside
    "https://a" would read as a live line comment and destroy the string's
    own tail. Comments-only semantics done correctly: the payload survives
    AND is recognized."""
    src = 'var u = "https://a"; // real\n'
    out = blank_for_gate_matching(".js", src)
    assert '"https://a"' in out, "the string's tail leaked to a comment"
    assert "real" not in out, "the real comment must still blank"
    assert len(out) == len(src)


def test_p5_the_fallback_moves_the_capability_key_to_preserve():
    """A delimited-configured lang (cpp) through the same fallback: the
    raw body SURVIVES (comments-only semantics — `delimited` left in
    DESTROY mode would blank payload the seam's own comment promises to
    keep), and a marker inside it never leaks."""
    src = 'auto s = R"(x // y)"; // real\n'
    out = blank_for_gate_matching(".cpp", src)
    assert 'R"(x // y)"' in out, "raw payload blanked by the destroy key"
    assert "real" not in out
    assert len(out) == len(src)


# --- inertness ----------------------------------------------------------


def test_p6_without_the_new_argument_output_is_byte_identical():
    """The contract stated as one pin (the existing suites are its broad
    form): a call not using preserve_delimited produces exactly the
    output it always did."""
    src = 'x = "a // b" // c\n'
    out = blank(src, line_comments=("//",), preserve_strings=('"',))
    assert out == 'x = "a // b"     \n'
