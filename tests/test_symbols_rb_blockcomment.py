"""Ruby =begin/=end block comments are LINE-ANCHORED (a delimiter counts
only at the start of its own line), and blank() must honor that anchor:
an `=end` appearing mid-line inside the block's prose is TEXT, not a
terminator, and an `=begin` appearing mid-line in code is CODE, not an
opener. The generic `block_comments=` machinery closes anywhere (correct
for C's */ and XML's -->), so Ruby's pair gets its own opt-in capability
-- `line_anchored_block_comments=` -- default OFF, byte-neutral for every
caller that does not pass it, exactly the heredoc capability's shape.

The defect this guards against: a block whose prose mentions
"=begin/=end" closing at that mid-line literal, the rest of the block
rescanned as code, and a commented-out `def`/`class` rendered on a page
as real -- a FALSE row, not a missing one.

Fixtures are inline strings, house style of test_symbols_heredoc.py.
"""
from ambitgraph import symbols as sym

_RUBY_STRINGS = dict(line_comments=("#",), strings=('"', "'"))
_ANCHORED = (("=begin", "=end"),)


def test_01_default_off_is_byte_identical():
    """Revert story: flip the parameter's default from () to the rb
    pair and this goes red -- the block below would blank even though
    this call never opts in (the parameter is not passed at all, so the
    DEFAULT is under test)."""
    text = (
        "=begin\n"
        "prose\n"
        "=end\n"
        "def real_one; end\n"
    )
    out = sym.blank(text, **_RUBY_STRINGS)
    assert out == text


def test_02_plain_block_blanks_and_code_after_survives():
    """The common case. Revert story: neuter the
    line-anchored branch entirely and this goes red -- 'ghost_plain'
    would survive into the blanked text."""
    text = (
        "=begin\n"
        "def ghost_plain; end\n"
        "=end\n"
        "def real_one; end\n"
    )
    out = sym.blank(text, line_anchored_block_comments=_ANCHORED,
                    **_RUBY_STRINGS)
    assert "ghost_plain" not in out
    assert "def real_one; end" in out
    assert len(out) == len(text)
    assert out.count("\n") == text.count("\n")


def test_03_midline_end_inside_prose_is_not_a_terminator():
    """THE DEFECT, reduced. The block's prose mentions '=begin/=end'
    mid-line; the generic machinery would close the block at that
    literal and rescan the def below it as code. Revert
    story: route the pair back through generic `block_comments=` and
    this goes red -- 'ghost_after_mention' survives blanking."""
    text = (
        "=begin\n"
        "this block mentions =begin/=end in its prose\n"
        "def ghost_after_mention; end\n"
        "class GhostClass; end\n"
        "=end\n"
        "def real_one; end\n"
    )
    out = sym.blank(text, line_anchored_block_comments=_ANCHORED,
                    **_RUBY_STRINGS)
    assert "ghost_after_mention" not in out
    assert "GhostClass" not in out
    assert "def real_one; end" in out
    assert len(out) == len(text)


def test_04_end_with_trailing_text_is_the_terminator():
    """Legal Ruby: `=end anything here` still ends the block, trailing
    text included in the comment. Revert story: require the closer line
    to be exactly '=end' and this goes red -- the block would run to
    EOF and eat real_one."""
    text = (
        "=begin\n"
        "prose\n"
        "=end this trailing text is part of the comment\n"
        "def real_one; end\n"
    )
    out = sym.blank(text, line_anchored_block_comments=_ANCHORED,
                    **_RUBY_STRINGS)
    assert "trailing text" not in out
    assert "def real_one; end" in out


def test_05_indented_begin_is_not_an_opener():
    """Ruby requires column 0: an indented '=begin' is not a comment
    opener (as code it is a syntax error in Ruby; as text it must not
    swallow what follows). Revert story: drop the line-start anchor on
    the OPEN side and this goes red -- the matcher opens at the indented
    token and eats real_one hunting for a closer."""
    text = (
        "x = 1 # note\n"
        "  =begin\n"
        "def real_one; end\n"
    )
    out = sym.blank(text, line_anchored_block_comments=_ANCHORED,
                    **_RUBY_STRINGS)
    assert "def real_one; end" in out


def test_06_delimiter_needs_a_word_boundary():
    """'=beginning' and '=endless' are not delimiters. Revert story:
    match by prefix alone and this goes red on either half -- the
    '=beginning' line opens a bogus block, or the '=endless' line
    closes the real one early and ghost_late survives."""
    text = (
        "=beginning = 1\n"
        "def real_one; end\n"
        "=begin\n"
        "=endless prose line\n"
        "def ghost_late; end\n"
        "=end\n"
        "def real_two; end\n"
    )
    out = sym.blank(text, line_anchored_block_comments=_ANCHORED,
                    **_RUBY_STRINGS)
    assert "def real_one; end" in out
    assert "ghost_late" not in out
    assert "def real_two; end" in out


def test_07_unterminated_block_blanks_to_eof():
    """A =begin with no closing line: nothing after it may surface as
    code (blanking to EOF is the fail-safe direction -- a swallowed
    real def is a MISS, a surfaced ghost is a FALSE row, and this
    module's whole lesson is that false is the worse class)."""
    text = (
        "=begin\n"
        "def ghost_forever; end\n"
    )
    out = sym.blank(text, line_anchored_block_comments=_ANCHORED,
                    **_RUBY_STRINGS)
    assert "ghost_forever" not in out


def test_08_extraction_end_to_end_yields_no_phantoms():
    """Through the REAL extractor and the REAL rb config (the
    tests-route-through-the-real-loader law): a decoy shape produces
    exactly the real method, no phantoms. Revert story: move the rb pair
    back to generic block_comments in langs._LANG_BLANK_CONFIG and this
    goes red with the phantom rows of the defect above."""
    text = (
        "class Holder\n"
        "=begin\n"
        "  prose mentioning =begin/=end mid-line\n"
        "  def ghost_in_block; end\n"
        "  class GhostInBlock; end\n"
        "=end\n"
        "  def real_method\n"
        "    1\n"
        "  end\n"
        "end\n"
    )
    rows = sym.extract_ruby_symbols(text)
    names = [(r.get("kind"), r.get("name")) for r in rows]
    assert ("method", "real_method") in names
    assert ("class", "Holder") in names
    assert all("ghost" not in (n or "").lower() for _, n in names)
    assert all("Ghost" not in (n or "") for _, n in names)


def test_10_opener_with_trailing_tag_still_opens():
    """THE SHADOW: `=begin rdoc` is a
    standard Ruby idiom — the delimiter is line-anchored at column 0 but
    trailing text on the delimiter LINE is legal and ignored by Ruby.
    Over-anchoring (requiring the delimiter ALONE on its line) would
    stop `=begin rdoc` opening a comment and rescan the doc prose as
    code — MORE phantoms, the same class the line anchor exists to kill.
    Semantics basis: the rule rests on Ruby's documented idiom, not on
    a run of a Ruby interpreter. Revert story: tighten the
    opener match to reject trailing text and this goes red —
    ghost_in_rdoc survives blanking."""
    text = (
        "=begin rdoc\n"
        "documentation prose\n"
        "def ghost_in_rdoc; end\n"
        "=end\n"
        "def real_one; end\n"
    )
    out = sym.blank(text, line_anchored_block_comments=_ANCHORED,
                    **_RUBY_STRINGS)
    assert "ghost_in_rdoc" not in out
    assert "def real_one; end" in out


def test_11_indented_end_does_not_terminate():
    """Ruby requires the closer at column 0 too: an INDENTED `=end`
    line inside the block is prose, not a terminator. Revert story:
    drop the line-start anchor on the CLOSE side and this goes red —
    the block closes at the indented line and ghost_after_indented_end
    surfaces as code."""
    text = (
        "=begin\n"
        "  =end\n"
        "def ghost_after_indented_end; end\n"
        "=end\n"
        "def real_one; end\n"
    )
    out = sym.blank(text, line_anchored_block_comments=_ANCHORED,
                    **_RUBY_STRINGS)
    assert "ghost_after_indented_end" not in out
    assert "def real_one; end" in out


def test_12_the_swallow_sentinel():
    """The over-anchoring failure's LOUD form: if `=end trailing` failed
    to terminate, the rest of the file would be swallowed as comment —
    mass-missing with no caveat, worse than the false rows the line
    anchor removes. The sentinel def at
    the end must ALWAYS extract; its disappearance is the swallow."""
    text = (
        "=begin rdoc\n"
        "prose\n"
        "=end trailing words after the closer\n"
        "class Real\n"
        "  def sentinel_survives\n"
        "    1\n"
        "  end\n"
        "end\n"
    )
    rows = sym.extract_ruby_symbols(text)
    names = [(r.get("kind"), r.get("name")) for r in rows]
    assert ("method", "sentinel_survives") in names
    assert ("class", "Real") in names


def test_13_crlf_delimiters_open_and_close():
    """CRLF robustness at the PRIMITIVE level: after `=end` on a CRLF file
    the next character is `\\r`, and a boundary class of ` \\t\\n`
    alone would refuse the closer — the block never closes and the
    file swallows to EOF, mass-missing on perfectly ordinary
    Windows-authored Ruby. NAMED VIEW, measured not
    assumed: the PRODUCT's own readers normalize CRLF away before
    blank() runs (`FileCache.raw` reads via `read_text` in universal-
    newline mode, as does the edges fallback), so this is not a live
    product reproduction — it pins the PRIMITIVE for any caller that
    reads with newline='' (`_read_raw` exists in this codebase for
    exactly that mode). Revert story: drop `\\r` from the boundary
    class and this goes red — the sentinel vanishes into the swallow."""
    text = (
        "=begin rdoc\r\n"
        "prose\r\n"
        "def ghost_crlf; end\r\n"
        "=end trailing\r\n"
        "def sentinel_crlf; end\r\n"
    )
    out = sym.blank(text, line_anchored_block_comments=_ANCHORED,
                    **_RUBY_STRINGS)
    assert "ghost_crlf" not in out
    assert "sentinel_crlf" in out
    assert len(out) == len(text)
    assert out.count("\n") == text.count("\n")


def test_14_unterminated_swallow_never_runs_backwards():
    """A real definition ABOVE an unterminated `=begin` must survive —
    the EOF swallow runs forward only (structurally guaranteed by the
    forward scan, pinned anyway because a pin outlives the next
    editor's restructuring)."""
    text = (
        "def survives_above; end\n"
        "=begin\n"
        "never closed\n"
        "def ghost_below; end\n"
    )
    out = sym.blank(text, line_anchored_block_comments=_ANCHORED,
                    **_RUBY_STRINGS)
    assert "def survives_above; end" in out
    assert "ghost_below" not in out


def test_09_capability_liveness_the_gate_can_fire():
    """The gate-can-fire law: over the same =begin-bearing text, the
    capability OFF vs ON must produce DIFFERENT output -- otherwise
    every green above is equally consistent with the capability not
    existing. (OFF here means the generic block-comment pair.)"""
    text = (
        "=begin\n"
        "mentions =begin/=end mid-line\n"
        "def ghost; end\n"
        "=end\n"
    )
    old = sym.blank(text, block_comments=_ANCHORED, **_RUBY_STRINGS)
    new = sym.blank(text, line_anchored_block_comments=_ANCHORED,
                    **_RUBY_STRINGS)
    assert old != new
    assert "ghost" in old      # the generic pair leaves the phantom live
    assert "ghost" not in new  # the line-anchored pair blanks it
