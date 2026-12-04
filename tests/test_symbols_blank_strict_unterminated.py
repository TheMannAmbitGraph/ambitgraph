"""THE STRICT-UNTERMINATED AXIS: a span that never closes is not payload, opt-in.

WHAT AN UNTERMINATED PRESERVED SPAN COSTS. `_match_delimited` runs an unterminated span
to end-of-text rather than raising -- the same posture the heredoc scanner already takes,
and the right one for a BLANKING caller, which then blanks to EOF and loses nothing. But
a PRESERVING caller emits that span verbatim, so ONE stray opener makes the entire
remainder of the file string content: every comment after it is swallowed unexamined, and
every SQL-shaped line in those comments reaches the table lane as though a program had
written it. Measured reachable on Go without this axis -- a defect, not a precaution.

The knowledge lives in _match_delimited (which knows the spec) and the policy lives in
blank() (which knows whether it is blanking or preserving). That split is why the
`strict_unterminated` field is a REPORT, not an action.

WHAT IS PINNED, AND IN BOTH DIRECTIONS.

  NECESSARY   Without the axis, an unterminated raw string preserves the rest of the file
              and mints the SQL in its comments.
  SUFFICIENT  With it, the runaway remainder is blanked; the opener stays live code.
  NARROW      A TERMINATED span is completely unaffected. This is what makes the axis
              safe to opt into, and the pin that fails if strictness ever leaks into the
              ordinary path.
  OPT-IN      Specs that OMIT the axes -- every spec in the tree except Go's -- default
              both off. This fails if a later editor makes strictness universal.

WHY THE FLAGS ARE NAMED FIELDS:

  TRANSPOSITION. Two flags held as BOOLS IN ADJACENT POSITIONS of a positional
  tuple can be exchanged and still type-check, compile and run -- invisible to
  every check a type system can make (a spec built against a two-element base
  would read strictness as doubling; A POSITIONAL FORMAT MAKES BASE DRIFT A
  SEMANTIC SWAP). `Delimited(...)` fields cannot be exchanged by mis-ordering,
  so a transposition falsifier would have no subject, and a pin over an absent
  subject passes forever and proves nothing. Its behavioural assertions stand
  below as the two-axes-are-distinct pin. Positional tuples themselves are
  refused loudly at compile -- that refusal is pinned here too.
"""
from ambitgraph.langs import (_GRAMMARLESS_BLANK_CONFIG,
                             _LANG_BLANK_CONFIG)
from ambitgraph.symbols import Delimited, blank, _compile_delimited


def _raises(exc, fn, *a):
    """No pytest import, and no parametrize decorators anywhere in this file.

    The doubled-closer axis's own test file states the reason and it applies here
    exactly: a capability pin must be EXECUTABLE RED-FIRST OUTSIDE THE SUITE, before the
    edit it pins is applied and while the suite may not be runnable at all. A file
    that needs a framework to answer 'is this red yet?' cannot be used at the one moment
    the answer matters most. It behaves identically when pytest collects it."""
    try:
        fn(*a)
    except exc:
        return True
    except Exception as e:
        raise AssertionError("expected " + exc.__name__ + ", got "
                             + type(e).__name__ + ": " + str(e)[:80])
    raise AssertionError("expected " + exc.__name__ + ", nothing raised")

BT = chr(96)

BASE = dict(line_comments=("//",), block_comments=(("/*", "*/"),),
            preserve_strings=('"', "'"))
STRICT_OFF = dict(BASE, preserve_delimited=(Delimited(r"`", "%s`"),))
STRICT_ON = dict(BASE, preserve_delimited=(
    Delimited(r"`", "%s`", strict_unterminated=True),))
DOUBLING_ON = dict(BASE, preserve_delimited=(
    Delimited(r"`", "%s`", doubled_closer_escapes=True),))

UNTERMINATED = ("var stray = " + BT + "never closed\n"
                "// CREATE TABLE ghost_after_unterminated (id INT);\n"
                "func After() {}\n")


# --- the axis is NECESSARY -------------------------------------------------

def test_without_the_axis_one_stray_opener_preserves_the_rest_of_the_file():
    """RED-FIRST: the defect. The span never closes, so it runs to EOF and the comment
    below it is emitted verbatim rather than blanked."""
    out = blank(UNTERMINATED, **STRICT_OFF)
    assert "CREATE TABLE ghost_after_unterminated" in out


# --- the axis is SUFFICIENT ------------------------------------------------

def test_with_the_axis_the_runaway_remainder_is_blanked():
    out = blank(UNTERMINATED, **STRICT_ON)
    assert "CREATE TABLE ghost_after_unterminated" not in out
    # the opener is real code and stays; only the runaway payload goes.
    assert "var stray" in out


# --- the axis is NARROW ----------------------------------------------------

def test_a_terminated_span_is_completely_unaffected_by_strictness():
    """THE PIN THAT MAKES THE AXIS SAFE TO OPT INTO. If strictness ever reached the
    ordinary path, every raw string in every Go file would lose its content -- and every
    genuine CREATE TABLE written inside one would vanish from the map. Byte-identity, not
    a property check, because 'mostly the same' is the shape that hides this."""
    src = ("var sql = " + BT + "\nCREATE TABLE real_in_go_raw (id INT);\n" + BT
           + "\nfunc main() {}\n")
    assert blank(src, **STRICT_ON) == blank(src, **STRICT_OFF)
    assert "CREATE TABLE real_in_go_raw" in blank(src, **STRICT_ON)


# --- OPT-IN ----------------------------------------------------------------

SHORTER_SPECS = [
    (Delimited(r"`", "%s`"),),
    (Delimited(r"`", "%s`", doubled_closer_escapes=False),),
]


def test_shorter_specs_default_both_flags_to_false():
    """A spec that OMITS the axes defaults them off (a Delimited built from
    a pattern and a closer alone has both flags False). This is the pin that fails if a
    later editor makes either axis universal 'for consistency'."""
    for spec in SHORTER_SPECS:
        compiled = _compile_delimited(spec)
        assert compiled[0][1].doubled_closer_escapes is False, spec
        assert compiled[0][1].strict_unterminated is False, spec


def test_the_specs_that_opt_into_strictness_are_exactly_these():
    """THE STRICTNESS AXIS'S OWN NEUTRALITY PIN, and deliberately NOT a copy of the
    placement pin in test_symbols_blank_go_raw_string.py: that file owns which entries carry
    a delimited form; this one asserts which specs opt into the fourth element, each written
    out by its owner and its opener's pattern.

    Strictness is opted into where a form kept verbatim would, left unterminated, keep the
    rest of the file verbatim with every comment in it read as text: Go's raw string, Swift's
    three-quote forms (its one-line forms end at their line), Rust's raw and ordinary strings
    (both may span lines), PHP's heredoc and nowdoc, and C#'s raw, verbatim and
    interpolated-verbatim forms (its one-line interpolated form ends at its line). Reds if a later editor enables strictness anywhere else -- including 'for
    consistency', which is how an axis added for one host reaches another."""
    opted_in = []
    for tag, cfg in _LANG_BLANK_CONFIG.items():
        for spec in cfg.get("preserve_delimited", ()) + cfg.get("delimited", ()):
            if spec.strict_unterminated:
                opted_in.append((tag, spec.pattern))
    for ext, cfg in _GRAMMARLESS_BLANK_CONFIG.items():
        for spec in cfg.get("preserve_delimited", ()) + cfg.get("delimited", ()):
            if spec.strict_unterminated:
                opted_in.append((ext, spec.pattern))
    assert opted_in == [
        ("swift", r'(#*)""(?![^\r\n]*"\1(?<=#))"'),
        ("go", r"`"),
        ("rs", r'r(#*)"'),
        ("rs", r'"'),
        (".php", r'<<<[ \t]*"?([A-Za-z_\x80-\U0010FFFF][A-Za-z0-9_\x80-\U0010FFFF]*)"?\r?\n'),
        (".php", r"<<<[ \t]*'([A-Za-z_\x80-\U0010FFFF][A-Za-z0-9_\x80-\U0010FFFF]*)'\r?\n"),
        (".cs", r'\${2,}("{3,})'),
        (".cs", r'\$("{3,})'),
        (".cs", r'("{3,})'),
        (".cs", r'(?:\$@|@\$)()"'),
        (".cs", r'@()"'),
    ], opted_in


# --- the COMPILE-TIME guards ----------------------------------------------

def test_a_positional_tuple_is_refused_after_the_migration():
    """A positional tuple of ANY length is refused LOUDLY at compile -- a
    silent coercion would revive the positional reader and its base-drift
    hazard. An extra or unknown field is refused by the unknown-keyword
    TypeError the Delimited constructor gives for free (pinned in
    test_symbols_delimited_named_fields.py), which is wider than a ceiling on
    tuple length: it also catches a misspelled field, which a ceiling never
    could."""
    _raises(TypeError, _compile_delimited, ((r"`", "%s`", False, True),))
    _raises(TypeError, _compile_delimited, ((r"`", "%s`"),))


def test_a_non_bool_in_a_flag_is_refused_at_construction():
    """A value shifted into a flag is a SILENT behaviour change at scan time.
    The loud refusal is made at CONSTRUCTION time -- per-field, named in the
    message. (Feeding a tuple to _compile_delimited instead would also raise
    TypeError, but from the positional-tuple guard, not the flag check -- a
    pass for the wrong mechanism, which is why this test calls Delimited
    directly.)"""
    _raises(TypeError, Delimited, r"`", "%s`", "yes")
    _raises(TypeError, Delimited, r"`", "%s`", False, "yes")


# --- THE TWO AXES ARE DISTINCT IN BEHAVIOUR --------------------------------

def test_the_two_axes_are_distinct_in_behavior_not_only_in_name():
    """The behavioural half of the transposition check (see the module
    docstring's TRANSPOSITION note): named fields cannot be exchanged, so no
    shape check is left to make, but the behaviour still earns its
    place -- strictness blanks the runaway remainder, doubling does not, and
    a regression that made the two axes converge in behaviour would pass
    every shape check while breaking the axis's meaning."""
    assert "CREATE TABLE ghost_after_unterminated" not in blank(
        UNTERMINATED, **STRICT_ON)
    # and the inverse, stated explicitly so the pin names what it is discriminating
    assert "CREATE TABLE ghost_after_unterminated" in blank(
        UNTERMINATED, **DOUBLING_ON)


def test_the_doubling_flag_is_INERT_for_a_preserved_single_char_delimiter():
    """A DOUBLING FALSIFIER FOR GO IS IMPOSSIBLE, NOT MERELY UNWRITTEN -- and this pin
    records the measurement that says so, because the absence of a falsifier is the kind
    of gap a reader would otherwise assume was an oversight.

    The obvious candidate reasons that ``` is an empty raw string followed by an opener
    and that doubling would move the span boundary. It does not: across seven candidate
    shapes, NONE changes the output at all. The reason is structural, not incidental:

      `preserve_delimited` emits text[i:span_end] VERBATIM. With doubling OFF a doubled
      closer ends one span and immediately opens another; with doubling ON it is a single
      span. BOTH CONSUME THE SAME CHARACTERS AND BOTH EMIT THEM UNCHANGED, and the
      doubling skip lands on the same terminator the second span would have found. Same
      bytes in, same bytes out.

    The flag has observable behaviour on a BLANKING (`delimited`) spec, where the body is
    replaced and the boundary decides what gets blanked. On a PRESERVING spec with a
    one-character delimiter it has none.

    WHAT THIS COSTS: a transposition is impossible (named fields cannot be
    exchanged), so the disclosure's content is the INERTNESS itself -- a future spec whose
    shape gives the doubling flag real behaviour on a preserving form owes its own
    behavioural pin; Go's cannot have one, and this measurement is why."""
    variants = [
        "var a = " + BT + "x" + BT + BT + "y" + BT + "\n// CREATE TABLE g (id INT);\n",
        "var s = " + BT * 3 + "\n// CREATE TABLE g (id INT);\n" + BT + "\n",
        "var a = " + BT * 4 + "\n// CREATE TABLE g (id INT);\n",
        "var a = " + BT + "p" + BT + BT + "q // CREATE TABLE g (id INT);" + BT + "\n",
    ]
    for src in variants:
        assert blank(src, **STRICT_OFF) == blank(src, **DOUBLING_ON), src
