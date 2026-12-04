"""THE DOUBLED-CLOSER AXIS: a doubled closer is an ESCAPED closer, opt-in.

WHAT IS PINNED, AND IN BOTH DIRECTIONS.

  NECESSARY   Without the axis, C#'s verbatim literal closes at the first
              quote of an escaped pair -- the span ends in the wrong place.
  SUFFICIENT  With the axis opted into, it closes where C# closes it.
  OPT-IN      A spec that names only its opener and closer blanks
              byte-identically to an engine with no axis at all. This is the
              pin that fails if a later editor makes the axis universal "for
              consistency".
  NEUTRAL     The SHIPPED cpp and swift specs are unmoved on inputs that
              carry doubled closers, which is the only shape where a
              universal axis could reach them. Measured: forcing the axis on
              moves 2 of 15 corpus inputs (one cpp, one swift), so these are
              not decorative pins.

DISCLOSED, NOT PRETENDED: the implementation also guards against an EMPTY
closer, which would make the doubling scan non-terminating. There is no test
for it here, deliberately -- removing that guard makes this suite HANG rather
than fail, and a pin whose regression mode is a hung suite is worse than a
stated reason. The guard is pinned by the comment at its site and by
test_the_specs_that_opt_into_the_axis_are_exactly_these below, which holds the
axis to exactly C#'s two verbatim forms and fails if any other shipped spec
gains it.
"""
from ambitgraph import langs
from ambitgraph import symbols as sym
from ambitgraph.langs import _LANG_BLANK_CONFIG
from ambitgraph.symbols import Delimited, blank, _compile_delimited

# C#'s verbatim literal. `doubled_closer_escapes` is the opt-in, spelled by
# name as a named field.
CS_VERBATIM_OFF = (Delimited(r'@()"', '"%s'),)
CS_VERBATIM_ON = (Delimited(r'@()"', '"%s', doubled_closer_escapes=True),)

CS_KW = dict(line_comments=("//",), block_comments=(("/*", "*/"),),
             strings=('"', "'"))

# The literal ends at the LAST quote of an escaped pair, so the tail code
# stays live. Written as a plain list rather than a parametrize decorator so
# the file needs no test framework to be EXECUTED outside the suite -- it
# behaves identically when pytest collects it.
DOUBLED_CASES = [
    # An escaped quote mid-literal: `LEAK = 1;` is string content.
    ('var s = @"P ""; LEAK = 1; // x"; int TAIL = 2;\n', '"; int TAIL = 2;'),
    # An escaped quote immediately after the opener.
    ('var s = @"""x // y"; int TAIL = 2;\n', '"; int TAIL = 2;'),
    # Two escaped pairs in one literal.
    ('var s = @"a ""b"" c // d"; int TAIL = 2;\n', '"; int TAIL = 2;'),
]


# --- the axis is NECESSARY -------------------------------------------------

def test_without_the_axis_a_csharp_verbatim_literal_closes_too_early():
    """TWO JOBS IN ONE TEST, and they are the same fact read in two
    directions.

    THE DEFECT: this is what the axis exists to close -- the closer lands
    on the first quote of the escaped pair instead of the real end.

    AND IT IS THE PIN THAT CATCHES A UNIVERSAL AXIS: this spec names only
    its opener and closer, so if a later editor makes the doubling
    unconditional "for consistency", these three cases start closing in the
    RIGHT place without opting in, and this test goes red. (It is the only
    pin on this fact: a single-case pin beside it would assert strictly less
    over the same mechanism, and two pins on one fact means one of them is
    never the reason a regression is caught.)"""
    for src, tail in DOUBLED_CASES:
        out = blank(src, delimited=CS_VERBATIM_OFF, **CS_KW)
        assert tail not in out, (
            "without the axis the span is expected to end in the WRONG place "
            "for %r; if this passes, either the axis is not the thing fixing "
            "it, or the axis has been made universal" % src)


def test_with_the_axis_the_literal_ends_where_csharp_ends_it():
    for src, tail in DOUBLED_CASES:
        out = blank(src, delimited=CS_VERBATIM_ON, **CS_KW)
        assert tail in out, (
            "the closer must sit immediately before the tail code for %r"
            % src)
        assert len(out) == len(src) and out.count("\n") == src.count("\n")


def test_the_escaped_content_does_not_leak_out_as_live_code():
    """The sharp edge: an early close leaves `LEAK = 1;` OUTSIDE the literal,
    where it reads as code the file does not contain."""
    src = 'var s = @"P ""; LEAK = 1; // x"; int TAIL = 2;\n'
    assert "LEAK" not in blank(src, delimited=CS_VERBATIM_ON, **CS_KW)


# --- the axis is OPT-IN ----------------------------------------------------

def _shipped_entries():
    """Yield every lexical entry the two modules ship, with the table and key it sits under.
    Logic: every module-level `*_CONFIG` dict of langs and symbols is a table, visited once
    (symbols re-exports langs' tables under the same names); one whose values are all dicts
    holds entries by key, any other is one entry by itself.

    @return: (table name, key or None, entry) for each entry (generator of tuple)
    """
    visited = set()   # the ids of the tables already read
    for module in (langs, sym):
        for name, table in sorted(vars(module).items()):
            if not (name.endswith("_CONFIG") and isinstance(table, dict)) or id(table) in visited:
                continue
            visited.add(id(table))
            if table and all(isinstance(entry, dict) for entry in table.values()):
                for key, entry in table.items():
                    yield name, key, entry
            else:
                yield name, None, table


def test_the_specs_that_opt_into_the_axis_are_exactly_these():
    """Every delimited spec of every shipped table, kept or destroying, is read, and the ones
    that opt in are written out here by table, key and pattern: C#'s two verbatim forms, whose
    `""` is a literal quote. This fails the moment a spec anywhere gains or loses the axis
    without a deliberate edit here, which is the point."""
    opted_in = sorted(
        (table, key, spec.pattern)
        for table, key, entry in _shipped_entries()
        for spec in tuple(entry.get("delimited", ())) + tuple(entry.get("preserve_delimited", ()))
        # read the axis off the Delimited field, as compiled
        if _compile_delimited((spec,))[0][1].doubled_closer_escapes)
    assert opted_in == [
        ("_GRAMMARLESS_BLANK_CONFIG", ".cs", r'(?:\$@|@\$)()"'),
        ("_GRAMMARLESS_BLANK_CONFIG", ".cs", r'@()"'),
    ], opted_in


def test_the_axis_defaults_off_and_opts_in_by_name():
    """An omitted axis defaults OFF, and a named opt-in reads back True. (A
    positional tuple is refused loudly, pinned in
    test_symbols_blank_strict_unterminated.py.)"""
    off = _compile_delimited((Delimited(r'@()"', '"%s'),))
    on = _compile_delimited((Delimited(r'@()"', '"%s',
                                       doubled_closer_escapes=True),))
    assert off[0][1].doubled_closer_escapes is False
    assert on[0][1].doubled_closer_escapes is True


# --- the shipped hosts are NEUTRAL ----------------------------------------

def test_the_cpp_raw_literal_is_unmoved_on_an_adjacent_closer():
    """`R"(a)")"` carries the shape a universal axis would have eaten: the
    closer `)"` immediately followed by another `)"`. Measured: forcing the
    axis on MOVES this input, so this pin is live."""
    src = 'auto s = R"(a)")"; int z;\n'
    cpp = _LANG_BLANK_CONFIG["cpp"]["delimited"]
    out = blank(src, line_comments=("//",), block_comments=(("/*", "*/"),),
                strings=('"', "'"), delimited=cpp)
    assert out == 'auto s = R"( )")         \n'


def test_the_swift_hash_literal_is_unmoved_on_an_adjacent_closer():
    """The swift twin of the case above: `#"a"#"#x"#`. A Swift closer never
    doubles, so the raw string closes at its first `"#` and the `"#x"` after it
    is a string of its own, leaving the last `#` as code. Read with doubling,
    the first string would run on through `"#x"#` and that `#` would be blank."""
    src = 'let s = #"a"#"#x"#\n'
    swift = _LANG_BLANK_CONFIG["swift"]["preserve_delimited"]
    out = blank(src, line_comments=("//",), block_comments=(("/*", "*/"),),
                delimited=swift)
    assert out == 'let s = ' + ' ' * 9 + '#\n'


# --- the postures that hold with the axis on -------------------------------

def test_a_verbatim_literal_ending_in_a_backslash_still_closes():
    """The escapes-OFF axis holds: backslash stays literal, so the
    literal closes at its own quote instead of running to end of file."""
    src = 'var s = @"C:\\P\\"; int TAIL = 2;\n'
    out = blank(src, delimited=CS_VERBATIM_ON, **CS_KW)
    assert '"; int TAIL = 2;' in out


def test_an_unterminated_literal_still_runs_to_end_of_text():
    """Fail-closed: an unterminated span blanks to the end rather
    than leaking the rest of the file as live code."""
    src = 'var s = @"a ""b never closes\nint TAIL = 2;\n'
    out = blank(src, delimited=CS_VERBATIM_ON, **CS_KW)
    assert "TAIL" not in out
    assert len(out) == len(src) and out.count("\n") == src.count("\n")
