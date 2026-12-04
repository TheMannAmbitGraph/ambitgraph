"""blank()'s parameterized-delimiter capability: one primitive, five forms.

Four language lanes need the same idea -- C++ raw strings, Rust `r#N"..."#N`,
Swift `#N"..."#N`, C# N-quote raws -- and four implementations of one idea
inside blank() is a defect one level up. The primitive is generic and each
language DECLARES its form in config; these fixtures carry one case per known
form, SYNTHETIC-labelled where no corpus in this repo has the shape.

THE MECHANISM IS THE ECHO: the closer is a literal built from THIS opener's
own capture, never a search for the nearest plausible terminator. That is the
whole reason the primitive exists, and the first two tests pin it.

ESCAPES ARE OFF FOR EVERY RAW FORM, BY CONSTRUCTION. blank()'s ordinary
string branch is escape-aware; every raw/verbatim form treats backslash as
literal, so a raw string ending in one would never close under an escape-aware
scan and would swallow the rest of the file. The trailing-backslash case is
fixtured below because that hazard is invisible until it happens.
"""
import pytest

from ambitgraph.symbols import Delimited, blank

# Declarations, exactly as a language's config carries them.
# Each is spelled with Delimited's named fields, since the compiler refuses a
# positional tuple; the FACTS (patterns, closers, no axes) are the same in
# either spelling.
CPP_RAW = (Delimited(r'R"([^()\\\s]{0,16})\(', ')%s"'),)
RUST_RAW = (Delimited(r'r(#*)"', '"%s'),)
SWIFT_RAW = (Delimited(r'(#+)"', '"%s'),)
CSHARP_RAW = (Delimited(r'("{3,})', '%s'),)

C_LIKE = dict(line_comments=("//",), block_comments=(("/*", "*/"),),
              strings=('"', "'"))


def test_the_closer_echoes_the_opener_not_the_nearest_plausible_one():
    """`R"a(...)b"...)a"` must close on `)a"`, never on `)b"`.

    REVERT-RED: derive the closer by scanning for any `)<ident>"` instead of
    echoing the capture, and the span ends early -- leaking the remainder of
    the literal out as code."""
    src = 'x = R"a(one)b"two)a" ;'
    out = blank(src, delimited=CPP_RAW, **C_LIKE)
    assert "two" not in out, "closed on the WRONG delimiter: %r" % out
    assert 'R"a(' in out and ')a"' in out


def test_rust_hash_count_must_match_exactly():
    """`r##"..."#..."##` must not close on the one-hash form. SYNTHETIC --
    no Rust corpus lives in this repo."""
    src = 'let s = r##"body "# still inside"##;'
    out = blank(src, delimited=RUST_RAW, **C_LIKE)
    assert "still inside" not in out
    assert "body" not in out


def test_a_trailing_backslash_still_closes_the_span():
    """THE ESCAPE AXIS. A raw body ending in a backslash closes normally;
    under an escape-aware scan the backslash would consume the closer and the
    span would run to end of file, silently swallowing every definition after
    it.

    REVERT-RED: make the delimited scan escape-aware and this goes red with
    `int after;` blanked away."""
    src = 'x = R"p(ends with a backslash \\)p"; int after;'
    out = blank(src, delimited=CPP_RAW, **C_LIKE)
    assert "int after;" in out, "the span swallowed the code after it: %r" % out


def test_the_capability_is_off_by_default():
    """Every existing caller passes no `delimited`, so every existing
    caller's output is unchanged. This is the byte-neutrality contract in one
    assertion; the full proof is the signed 534-file baseline."""
    src = 'const char* q = R"sql(SELECT 1)sql";\n'
    assert blank(src, **C_LIKE) == blank(src, delimited=(), **C_LIKE)


def test_blanking_is_length_and_newline_preserving():
    """The contract every caller depends on: a (line, column) in the output
    is a valid position in the input, which is why `_CScan` can index-align
    its blanked lines with the raw ones."""
    src = 'a = R"x(one\ntwo\nthree)x";\nint after() { }\n'
    out = blank(src, delimited=CPP_RAW, **C_LIKE)
    assert len(out) == len(src)
    assert out.count("\n") == src.count("\n")
    assert "two" not in out
    assert "int after()" in out


def test_a_brace_inside_a_raw_string_cannot_reach_the_brace_walk():
    """The reason this capability is load-bearing for C++ rather than
    cosmetic: an unbalanced brace inside a raw string desynchronises every
    depth-based reader downstream, producing a confident WRONG OWNER for
    every definition after it."""
    src = 'const char* q = R"x({)x";\nint after() { }\n'
    out = blank(src, delimited=CPP_RAW, **C_LIKE)
    assert out.count("{") == 1, "a raw-string brace reached the walk: %r" % out


def test_an_unterminated_span_runs_to_eof_and_never_raises():
    """The same posture `_find_heredoc_terminator_end` already takes: blank
    to end of text rather than raise, because a scanned repo is hostile input
    and a parse failure must never be an exception on a scanned file."""
    src = 'x = R"x(never closed'
    out = blank(src, delimited=CPP_RAW, **C_LIKE)
    assert len(out) == len(src)


@pytest.mark.parametrize("spec,src,inside", [
    (SWIFT_RAW, '#"swift \\(raw)"#', "swift"),
    (CSHARP_RAW, '"""a "" b"""', "a "),
])
def test_the_other_declared_forms(spec, src, inside):
    """SYNTHETIC: neither Swift nor C# has a corpus here. One fixture per
    known form, so a language lane that adopts the form inherits a shape
    that has been exercised rather than one that merely compiles."""
    out = blank(src, delimited=spec, **C_LIKE)
    assert len(out) == len(src)
    assert inside not in out
