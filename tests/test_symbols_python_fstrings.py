"""PEP 701 (Python 3.12+) formatted-string grammar -- blank()'s
`python_fstrings` opt-in, wired for the "py" language entry only
(ambitgraph/langs.py's _LANG_BLANK_CONFIG). Without this grammar, a
formatted string nesting a string with the SAME quote inside a
{replacement field} -- an f-string opening on a double quote, holding a
triple-double-quoted string in its field -- closes the outer string early
on the nested quote, then meets a triple quote it cannot close, blanking
every later line of the file -- losing every def/class/import after it.

Every scan below goes through the real production seams (blank_for_ext,
blank_comments_only, build_symbols_artifact) -- never a hand-built
fixture -- the same discipline this project's other test files use."""
import sys

from ambitgraph import symbols as sym
from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory


TAIL = "import mylib\ndef foo():\n    pass\n"


def _code_view(text: str) -> str:
    return sym.blank_for_ext(".py", text)


def _comments_view(text: str) -> str:
    return sym.blank_comments_only(".py", text)


def _assert_length_and_newlines_preserved(text: str, view: str) -> None:
    assert len(view) == len(text)
    assert view.count("\n") == text.count("\n")


def _symbols_for(tmp_path, src: str, label: str = "repo") -> list:
    """Runs the real loader (build_inventory + build_symbols_artifact) on
    one file, the same seam extract_python_symbols itself feeds. `label`
    gives each call its own subdirectory, so a loop over several sources
    against the SAME tmp_path never collides."""
    repo = tmp_path / label
    repo.mkdir()
    (repo / "main.py").write_text(src, encoding="utf-8", newline="\n")
    cfg = ScanConfig()
    inv = build_inventory(repo, cfg)
    art = sym.build_symbols_artifact(repo, inv["manifest"], cfg)
    file_row = next(f for f in art["files"] if f["uid"] == "main.py")
    return file_row.get("symbols") or []


# ===========================================================================
# P1 -- the CODE-scanning (destroy) view over every PEP 701 shape that
# truncates a scan that misreads it. Each shape is one line, followed by TAIL (an
# import and a def) -- if the f-string span ever runs past its own true
# end, TAIL stops appearing byte-for-byte at the tail of the view.
# ===========================================================================

_P1_SHAPES = {
    "same_quote_nested_triple_double": 'x = f"{"""a"""}"\n',
    "same_quote_nested_triple_single": "x = f'{'''a'''}'\n",
    "inner_string_holds_other_triple_kind": 'x = f"{"\'\'\'"}"\n',
    "three_deep_same_quote_nesting": 'x = f"{f"{f"{x}"}"}"\n',
    "dict_subscript_nested_quote": 'x = f"{d["k"]}"\n',
    "nested_format_spec_width": 'x = f"{x:{width}}"\n',
    "format_spec_holds_quotes": "x = f\"{x:{'>'}10}\"\n",
    "conversion_and_debug_and_comparison": (
        'x = f"{a!r}"\ny = f"{a=}"\nz = f"{a!=b}"\n'),
    "escaped_braces_literal": 'x = f"{{literal}}"\n',
    "escaped_braces_reversed": 'x = f"}}{{"\n',
    "backslash_inside_a_field": 'msg = f"{\'\\n\'.join(items)}"\n',
    "comment_inside_a_multiline_field": 'x = f"{  # comment\n    x\n}"\n',
    "single_quoted_field_spans_lines": "x = f'{\n    x\n}'\n",
    "rf_triple_quoted_nested_fields": 'x = rf"""{a!r} {b:{c}}"""\n',
    "fr_triple_quoted_nested_fstring_field": 'x = fr"""nested {f"{x}"}"""\n',
    "tstring_basic": 'x = t"{x}"\n',
    "tstring_nested": 'x = t"{t"{x}"}"\n',
    "lambda_and_dict_literal_in_field": 'x = f"{(lambda: {1: 2})()}"\n',
    "hash_inside_a_nested_string_in_a_field": "x = f\"{'#'}\"\n",
    "textwrap_dedent_reproducer": (
        'msg = f"{textwrap.dedent("""\n    hello\n""")}"\n'),
}


def test_p1_view_keeps_every_line_after_the_fstring_unchanged():
    for name, line in _P1_SHAPES.items():
        text = line + TAIL
        view = _code_view(text)
        _assert_length_and_newlines_preserved(text, view)
        assert view.endswith(TAIL), (name, repr(view))


def test_p1_same_quote_nested_triple_span_is_fully_blanked():
    text = 'x = f"{"""a"""}"\n' + TAIL
    view = _code_view(text)
    assert '"""a"""' not in view
    # the prefix letter itself was already emitted as ordinary code by
    # the loop before the new branch ever runs -- only the quote-
    # delimited span (from the opener onward) is blanked.
    first_line = view.split("\n", 1)[0]
    assert first_line.strip().startswith("x = f")


def test_p1_escaped_braces_do_not_open_a_replacement_field():
    text = 'x = f"{{literal}}"\n' + TAIL
    view = _code_view(text)
    assert "literal" not in view
    assert view.endswith(TAIL)


def test_p1_comment_inside_a_multiline_field_is_still_blanked_in_the_code_view():
    text = 'x = f"{  # comment\n    x\n}"\n' + TAIL
    view = _code_view(text)
    assert "comment" not in view
    assert view.endswith(TAIL)


def test_p1_hash_inside_a_nested_string_in_a_field_is_not_read_as_a_comment():
    """A '#' inside the nested string `'#'` is part of that string's own
    body, consumed atomically by the nested-string reader -- it must
    never be read as a FIELD-level comment marker, which would swallow
    the field's own closing quote and brace."""
    text = "x = f\"{'#'}\"\n" + TAIL
    view = _code_view(text)
    assert view.endswith(TAIL)


# ===========================================================================
# P2 -- the comments-only (preserve) view: the f-string span survives
# verbatim, every later line keeps its own text, and a REAL "#" comment
# sitting after the f-string on the same line is still blanked.
# ===========================================================================

def test_p2_preserve_view_keeps_every_pep701_shape_verbatim():
    for name, line in _P1_SHAPES.items():
        text = line + TAIL
        view = _comments_view(text)
        _assert_length_and_newlines_preserved(text, view)
        assert line.rstrip("\n") in view, (name, repr(view))
        # TAIL carries no comment of its own, so the preserve view's tail
        # matches TAIL's own import/def text exactly, unchanged.
        assert "import mylib" in view
        assert "def foo" in view


def test_p2_a_trailing_comment_after_the_fstring_is_still_blanked():
    text = 'x = f"{"""a"""}"  # trailing note\n' + TAIL
    view = _comments_view(text)
    assert '"""a"""' in view                # the fstring span: verbatim
    assert "trailing note" not in view       # the real comment: blanked
    assert view.endswith(TAIL)


# ===========================================================================
# P3 -- symbol pins: every def/class after a PEP 701 nested-quote string
# is found, over the real build_symbols_artifact seam (the fixtures
# below, one per shape that truncates a misreading scan, plus the dedent
# reproducer). The oracle below is hand-computed from each fixture's own
# definitions -- the column-0 defs/classes and the method inside a class
# body -- not derived from ast.parse, which needs a 3.12+ interpreter to
# even parse PEP 701 syntax. Where the source cannot be parsed, the
# pattern arm reads only MODULE-LEVEL def/class (`_PY_DEF`/`_PY_CLASS`
# anchor on `^`, column 0), so the method drops out; the P3 test pins that
# degraded read separately (see _P3_NEEDS_PEP701_GRAMMAR).
# ===========================================================================

_P3_CASES = {
    "c1c_pep701_nested_triple_same_kind": (
        'x = f"{"""a"""}"\n' + TAIL +
        'def foo_after():\n    pass\n\n\nclass Bar:\n    def m(self):\n        pass\n',
        # the method in Bar's body is a symbol of its own, like every other
        # definition after the formatted string this case is about
        [(3, "foo"), (5, "foo_after"), (9, "Bar"), (10, "m")]),
    "c1d_pep701_inner_string_holding_other_triple": (
        'x = f"{"\'\'\'"}"\n' + TAIL +
        'def foo_after():\n    pass\n\n\nclass Bar:\n    pass\n',
        [(3, "foo"), (5, "foo_after"), (9, "Bar")]),
    "c1g_pep701_same_kind_triple_then_later_docstring": (
        'x = f"{"""a"""}"\n' + TAIL +
        'def g_after():\n    """doc\n    more doc\n    """\n    pass\n',
        [(3, "foo"), (5, "g_after")]),
    "c1h_pep701_single_quote_fstring_same_kind_triple": (
        "x = f'{'''a'''}'\n" + TAIL +
        'def foo_after():\n    pass\n\n\nclass Bar:\n    pass\n',
        [(3, "foo"), (5, "foo_after"), (9, "Bar")]),
    "c23_def_class_after_pep701_nested_quote_triple": (
        'x = f"{"""a"""}"\n' + TAIL +
        'def foo_after():\n    import mylib\n    pass\n\n\n'
        'class Bar:\n    def m(self):\n        pass\n',
        # Bar's method is a symbol too, the same as every other definition
        # following the formatted string this case is about
        [(3, "foo"), (5, "foo_after"), (10, "Bar"), (11, "m")]),
    "dedent_reproducer": (
        'import textwrap\nmsg = f"{textwrap.dedent("""\n    hello\n""")}"\n' + TAIL +
        'def foo_after():\n    pass\n',
        [(6, "foo"), (8, "foo_after")]),
}


# The two cases whose source needs PEP 701 to parse at all: an f-string whose expression part holds
# the SAME quote character as the string itself. That grammar arrived in 3.12, so on an older
# interpreter the whole file is unparseable, the tree arm cannot run, and the pattern arm reads module
# scope only -- which drops the method inside the class and nothing else.
_P3_NEEDS_PEP701_GRAMMAR = (
    "c1c_pep701_nested_triple_same_kind",
    "c23_def_class_after_pep701_nested_quote_triple",
)
# c1d, c1g and c1h hold the same shape but their oracles name no method, so their expected rows are the
# module-scope ones either way and they pass on both grammars without a branch.
_PEP701_GRAMMAR = sys.version_info >= (3, 12)


def _artifact_for(tmp_path, src: str, label: str) -> dict:
    """The whole symbols artifact for one source, so a test can read its coverage block.

    @param tmp_path: pytest's per-test directory (Path)
    @param src: the module source to scan (str)
    @param label: a subdirectory name, so a loop never collides (str)
    @return: the artifact, carrying both files and coverage (dict)
    """
    repo = tmp_path / label
    repo.mkdir()
    (repo / "main.py").write_text(src, encoding="utf-8", newline="\n")
    cfg = ScanConfig()
    inv = build_inventory(repo, cfg)
    return sym.build_symbols_artifact(repo, inv["manifest"], cfg)


def test_p3_every_def_and_class_after_a_pep701_string_is_found(tmp_path):
    for name, (src, oracle) in _P3_CASES.items():
        if name in _P3_NEEDS_PEP701_GRAMMAR and not _PEP701_GRAMMAR:
            # This interpreter cannot parse the source, so the claim under test is not available to
            # make. What IS available, and is what the engine promises for an unparseable file, is that
            # it degrades to module scope AND SAYS SO -- so that is what is pinned here: the
            # module-scope rows survive, the nested one does not, and the file is COUNTED.
            artifact = _artifact_for(tmp_path, src, name)
            rows = next(f for f in artifact["files"] if f["uid"] == "main.py").get("symbols") or []
            got = sorted((s["line"], s["name"]) for s in rows
                         if s.get("kind") in ("function", "class", "method"))
            module_scope = [pair for pair in oracle if pair[1] != "m"]
            assert got == module_scope, (name, got, module_scope)
            assert artifact["coverage"].get("python_pattern_fallback_files") == 1, (
                name, "the degraded read must be counted, not silent",
                artifact["coverage"].get("python_pattern_fallback_files"))
            continue
        got = sorted(
            (s["line"], s["name"]) for s in _symbols_for(tmp_path, src, name)
            if s.get("kind") in ("function", "class", "method"))
        assert got == oracle, (name, got, oracle)


def test_p3_extract_python_symbols_also_finds_them_directly():
    """The bare extractor (no loader) -- the seam where a def/class loss
    shows first, exercised directly rather than through the
    build_symbols_artifact seam the other P3 pin goes through."""
    text = _P3_CASES["c1c_pep701_nested_triple_same_kind"][0]
    names = {s["name"] for s in sym.extract_python_symbols(text)}
    assert {"foo_after", "Bar"} <= names


# ===========================================================================
# P4 -- a formatted string the grammar cannot close: blank() computes no
# span of its own for it. Turning `python_fstrings` on or off must give
# BYTE-IDENTICAL output for any source in this set, in both the
# destroy (strings=/triple_quotes=) and preserve (preserve_strings=/
# preserve_triple_quotes=) configurations -- proof that the new branch
# genuinely does not run for these, rather than running and happening to
# reproduce the old span by a second, separately-maintained computation.
# ===========================================================================

_P4_TRUNCATION_SEEDS = [
    "x = f'{name}'\n",
    'x = f"""{a}"""\n',
    'x = rf"""{a!r} {b:{c}}"""\n',
]

_P4_UNCLOSED_SOURCES = [
    seed[:cut]
    for seed in _P4_TRUNCATION_SEEDS
    for cut in range(5, len(seed) - 1)   # every truncation point inside the string body
] + [
    # two reproducers: an unclosed triple-quoted field
    # followed by later, otherwise-valid definitions, and an unclosed
    # single-quoted field followed by a real trailing comment.
    ('MSG = f"""Hello {name"""\n'
     'def g():\n    """doc\n    more doc\n    """\n    pass\n'
     'def h():\n    pass\n'),
    'print(f"Value: {x")  # a comment\n',
]


def _blank_flag_variants(text: str) -> tuple:
    """text blanked all four ways -- destroy/preserve crossed with the
    `python_fstrings` flag on/off -- from the SAME "py" language entry
    every real caller uses, so a comparison here is the same comparison a
    real destroy-view or preserve-view caller would see."""
    py_cfg = dict(sym._LANG_BLANK_CONFIG["py"])
    destroy_on = sym.blank(text, **py_cfg)
    destroy_off_cfg = dict(py_cfg)
    destroy_off_cfg.pop("python_fstrings")
    destroy_off = sym.blank(text, **destroy_off_cfg)
    preserve_cfg = dict(py_cfg)
    preserve_cfg["preserve_strings"] = preserve_cfg.pop("strings")
    preserve_cfg["preserve_triple_quotes"] = preserve_cfg.pop("triple_quotes")
    preserve_on = sym.blank(text, **preserve_cfg)
    preserve_off_cfg = dict(preserve_cfg)
    preserve_off_cfg.pop("python_fstrings")
    preserve_off = sym.blank(text, **preserve_off_cfg)
    return destroy_on, destroy_off, preserve_on, preserve_off


def test_p4_unclosed_formatted_strings_blank_byte_identically_with_the_flag_on_or_off():
    for text in _P4_UNCLOSED_SOURCES:
        destroy_on, destroy_off, preserve_on, preserve_off = _blank_flag_variants(text)
        assert destroy_on == destroy_off, ("destroy", repr(text))
        assert preserve_on == preserve_off, ("preserve", repr(text))


# ===========================================================================
# P5 -- prefix-boundary pins: only a REAL formatted prefix enters the
# formatted-string grammar. Everything else -- including shapes that merely end in the
# letter f/t -- falls through to the ordinary string branches, unchanged.
# ===========================================================================

def test_p5_elif_quote_is_not_read_as_a_formatted_prefix():
    text = 'elif"x":\n    pass\n' + TAIL
    view = _code_view(text)
    assert view.endswith(TAIL)


def test_p5_if_quote_is_not_read_as_a_formatted_prefix():
    text = 'if"x":\n    pass\n' + TAIL
    view = _code_view(text)
    assert view.endswith(TAIL)


def test_p5_a_name_ending_in_f_before_a_quote_does_not_crash():
    text = 'af"x"\n' + TAIL
    view = _code_view(text)      # must not raise
    assert view.endswith(TAIL)


def test_p5_b_prefix_does_not_enter_the_new_branch():
    text = 'x = B"x"\n' + TAIL
    view = _code_view(text)
    assert view.endswith(TAIL)


def test_p5_u_prefix_does_not_enter_the_new_branch():
    text = 'x = U"x"\n' + TAIL
    view = _code_view(text)
    assert view.endswith(TAIL)


def test_p5_br_prefix_does_not_enter_the_new_branch():
    text = 'x = Br"x"\n' + TAIL
    view = _code_view(text)
    assert view.endswith(TAIL)


# ===========================================================================
# P6 -- byte-identity guard: for a fixed corpus of NON-formatted strings
# and comments, turning python_fstrings on changes nothing. The
# formatted-string branch is only ever entered for a quote preceded by a real formatted
# prefix (P5); this corpus deliberately carries none.
# ===========================================================================

_P6_CORPUS = [
    'x = r"a\\\\"\n',                       # raw string ending in an escaped backslash
    "x = r'a\\\\'\n",
    'x = r"""a\\\\"""\n',
    "x = r'''a\\\\'''\n",
    'x = "a\\"b"\n',                       # an escaped quote inside a plain string
    'x = """it\'s a \'\'\'nested\'\'\' quote"""\n',   # triple-single inside triple-double
    'x = "a # not a comment"\n',            # a hash inside a plain string
    'x = b"bytes"\n',
    "x = b'bytes'\n",
    'x = rb"rawbytes"\n',
    'x = Rb"rawbytes"\n',
    'x = BR"rawbytes"\n',
    'x = bR"rawbytes"\n',
    'x = u"unicode"\n',
    "x = u'unicode'\n",
    "# a real line comment\nx = 1\n",
    'x = "unterminated\n',                 # unterminated plain string -> old fallback
    'x = """unterminated forever\n',        # unterminated triple -> blanks to EOF
    "x = 'line one' \\\r\nimport mylib\r\n",  # CRLF, backslash-continued string
]


def test_p6_non_formatted_corpus_is_byte_identical_with_the_flag_on_or_off():
    py_cfg = dict(sym._LANG_BLANK_CONFIG["py"])
    destroy_cfg = dict(py_cfg)
    destroy_cfg.pop("python_fstrings")
    preserve_cfg = dict(py_cfg)
    preserve_cfg["preserve_strings"] = preserve_cfg.pop("strings")
    preserve_cfg["preserve_triple_quotes"] = preserve_cfg.pop("triple_quotes")
    preserve_cfg.pop("python_fstrings")

    for text in _P6_CORPUS:
        on = sym.blank(text, **py_cfg)
        off = sym.blank(text, **destroy_cfg)
        assert on == off, ("destroy mode", repr(text))

        preserve_on_cfg = dict(preserve_cfg)
        preserve_on_cfg["python_fstrings"] = True
        on_p = sym.blank(text, **preserve_on_cfg)
        off_p = sym.blank(text, **preserve_cfg)
        assert on_p == off_p, ("preserve mode", repr(text))


# ===========================================================================
# P7 -- a backslash never consumes the brace right after it. CPython's own
# grammar: `fr'\{6*7}'` opens a field (the backslash skips only itself),
# `fr'\{{'` is a backslash followed by a literal escaped brace (the
# doubled form) -- see the test_fstring module of CPython's own test suite.
# Reading the backslash as consuming the brace too treats a real `\{{` as
# a lone, unescaped `{` that opens a phantom field the grammar can never
# close, losing the rest of the file to the P4 fallthrough.
# ===========================================================================

def test_p7_triple_quoted_backslash_doubled_brace_keeps_the_tail_in_the_code_view():
    text = 'x=f"""\\{{"""\n' + TAIL
    view = _code_view(text)
    _assert_length_and_newlines_preserved(text, view)
    assert view.endswith(TAIL)


def test_p7_single_quoted_backslash_doubled_brace_keeps_its_closing_paren():
    text = '(F"\\{{")\n'
    view = _code_view(text)
    _assert_length_and_newlines_preserved(text, view)
    assert view.endswith(")\n")


def test_p7_fr_doubled_brace_and_expression_shapes_span_exactly_quote_to_quote():
    """`_python_fstring_span` called directly at the opening quote: both
    shapes must close AT the string's own real closing quote -- neither
    running past it (P4's fallthrough) nor stopping short of it (a
    phantom field)."""
    for text in ("fr'\\{{'", "fr'\\{6*7}'"):
        span_end, closed = sym._python_fstring_span(text, 2)
        assert closed, text
        assert span_end == len(text), (text, span_end)


def test_p7_format_spec_backslash_brace_opens_a_real_nested_field():
    """The format-spec half of the backslash-brace rule: inside a
    format spec too, a backslash before '{' skips only itself, so the
    brace still opens a nested replacement field -- here one whose
    expression is a string holding the outer string's own quote
    character. A backslash read as consuming the brace leaves that
    quote to be met as the OUTER string's delimiter while the spec is
    still open, so the string is closed early and a live '}' is
    stranded on the line. The source is valid Python 3.12+ syntax --
    proven by compiling it whenever the running interpreter is new
    enough to parse PEP 701 formatted strings."""
    text = 'x = fr"{v:\\{"}"}}"\n' + TAIL
    if sys.version_info >= (3, 12):
        compile(text, "<format-spec-pin>", "exec")
    view = _code_view(text)
    _assert_length_and_newlines_preserved(text, view)
    assert view.endswith(TAIL)
    # the whole literal, opening quote to closing quote, is one blanked
    # span: no fragment of it -- no stray brace -- survives as live code.
    assert view.split("\n", 1)[0].rstrip() == "x = fr"


def test_p7_rf_triple_backslash_doubled_brace_keeps_both_defs_via_extract_python_symbols():
    text = ('rf"""\\{{"""\n'
           'def after_one():\n    pass\n\n\nclass AfterTwo:\n    pass\n')
    names = {s["name"] for s in sym.extract_python_symbols(text)}
    assert {"after_one", "AfterTwo"} <= names


def test_p7_comments_only_view_still_blanks_a_real_comment_after_a_doubled_brace_fstring():
    text = 'x = rf"""\\{{"""  # a real comment\n'
    view = _comments_view(text)
    assert "a real comment" not in view


def test_p7_single_quoted_doubled_brace_sharing_a_line_with_a_docstring_does_not_swap_symbols():
    """A single-quoted `rf"\\{{"` sharing its physical line with the
    START of an unrelated triple-quoted string's own assignment. The
    grammar reads the backslash as skipping only itself and `{{` as a
    doubled literal brace, closing the string at its real quote -- so
    the ';', the second assignment, and the docstring's own opening
    `\"\"\"` all survive, the docstring blanks as one span, and only
    `real` is minted. A backslash misread as consuming the first brace
    would leave a lone '{' opening a replacement field this text can
    never close (it holds no '}' at all), so the string would fall
    through to the ordinary single-quote branch -- which also closes it
    at the true quote, by its own backslash accounting. What this pin
    guards is therefore the fallthrough contract itself: an unclosed
    formatted string is re-read by the plain branch at the SAME
    position, never given a span computed inside the formatted-string
    branch -- a span run to this line's first raw newline would swallow
    the ';', the second assignment and the docstring's opener, the
    docstring's text would read as live code, a phantom `def phantom()`
    would be minted from it and the real `def real()` after it lost."""
    text = ('PAT = rf"\\{{"; DOC = """\n'
           'import sibling\n'
           'def phantom():\n'
           '"""\n'
           'import mylib\n'
           '\n'
           'def real():\n'
           '    pass\n')
    names = {s["name"] for s in sym.extract_python_symbols(text)}
    assert names == {"real"}


# ===========================================================================
# P8 -- the nesting depth guard counts one unit per NESTED FORMATTED
# STRING, not per field: valid nesting well past 100 levels still closes.
# ===========================================================================

def _nested_triple_fstring(depth: int) -> str:
    """depth nested formatted-string literals, innermost `x`, each layer
    but the outermost a plain double-quoted f-string reached through a
    replacement field; the OUTERMOST layer is triple-quoted, so the whole
    expression is itself a single valid Python literal."""
    text = "x"
    for _ in range(depth - 1):
        text = f'f"{{{text}}}"'
    return f'f"""{{{text}}}"""'


def test_p8_149_level_triple_quoted_nesting_keeps_the_tail():
    """149 levels is the deepest nesting CPython itself accepts: its
    own tokenizer refuses 150 (SyntaxError: too many nested f-strings),
    so 149 is the deepest VALID shape this pin can hold -- still well
    past 100 levels, and well under this grammar's own 200-unit cap."""
    nested = _nested_triple_fstring(149)
    # the mechanism directly: _python_fstring_span itself must report
    # CLOSED at 149 genuine levels (one depth unit per level) -- checked
    # here so a depth-counting regression is caught even on a shape
    # simple enough for blank()'s P4 fallthrough to recover by
    # coincidence (a plain, escape-aware "next triple quote" search also
    # finds this shape's one and only real closing marker).
    span_end, closed = sym._python_fstring_span(nested, 1)   # index 1: past the 'f' prefix, at the opening quote
    assert closed
    assert span_end == len(nested)
    text = nested + "\n" + TAIL
    view = _code_view(text)
    _assert_length_and_newlines_preserved(text, view)
    assert view.endswith(TAIL)
