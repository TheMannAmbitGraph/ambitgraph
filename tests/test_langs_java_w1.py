"""ambitgraph/langs.py's java blank config carries `triple_quotes` for the
JLS text block (three double quotes), because the class-body walker
(tests/test_symbols_java_span_walker.py) has no honest "counting" premise
without it: a text block's own interior may
contain `{`/`}` as ordinary text, and unless that interior is blanked
away exactly like any other string/comment span, the walker would count
those as real code braces.

Also pins the langs.py java disclosure_ref: the pointer is pinned as its
EXACT text -- the four-entry wording (own-line modifiers/visibility,
modifier-less methods inside anonymous class bodies, annotation-type
declarations and their elements, declarations behind a same-line
annotation) -- so it cannot silently go stale against the disclosure
block it points at.
"""
from ambitgraph import langs
from ambitgraph import symbols as sym


# ===========================================================================
# The triple_quotes entry itself, pinned directly at the
# blank_for_ext seam (the same public entry point extract_java_symbols'
# own _blank_lang("java") call goes through internally).
# ===========================================================================

def test_text_block_full_of_braces_blanks_away():
    """A text block's own interior -- including characters that would
    otherwise look like real code braces -- is blanked exactly like any
    other string span, delimiters included (the SAME generic
    triple_quotes mechanism blank() already applies for Python's `\"\"\"`
    in full-blank/code mode). Revert the entry (drop `triple_quotes=('\"\"\"',)`
    from langs.py's java blank config) and this goes red: the fake
    braces inside the text block survive unblanked, `blanked.count("{")`
    comes back 4 (2 real + 2 fake) instead of 2, and `blanked.count("}")`
    comes back 4 instead of 2."""
    text = (
        "public class Widget {\n"
        "    String s = \"\"\"\n"
        "        { fake brace } here { and another }\n"
        "        \"\"\";\n"
        "    void real() {}\n"
        "}\n"
    )
    blanked = sym.blank_for_ext(".java", text)
    # only the two REAL brace pairs survive (class's own, and real()'s
    # own empty body) -- the two fake pairs inside the text block are
    # gone, blanked to spaces along with the `"""` delimiters themselves.
    assert blanked.count("{") == 2
    assert blanked.count("}") == 2
    assert "fake brace" not in blanked
    assert '"""' not in blanked


def test_text_block_full_of_braces_lets_the_walker_see_the_real_shape():
    """The SAME fixture as above, through the REAL extraction path
    (extract_java_symbols, never a hand-built span dict): the class-body
    walker must balance correctly around the fake braces for its
    "counting is honest" premise to hold. `real` is a modifier-less method
    sitting directly in Widget's body -- the modifier-less method rule only
    admits it when the span map actually built successfully (a
    failed/fallback walk would leave it unread). Revert the triple_quotes
    entry and this goes red: the fake braces desync the walker's
    depth count from Widget's own closing `}`, the walk goes unbalanced,
    `_java_type_body_spans` returns None, and `real` drops back out."""
    text = (
        "public class Widget {\n"
        "    String s = \"\"\"\n"
        "        { fake brace } here { and another }\n"
        "        \"\"\";\n"
        "    void real() {}\n"
        "}\n"
    )
    syms = sym.extract_java_symbols(text)
    by_name = {s["name"]: s for s in syms}
    assert by_name["Widget"]["kind"] == "class"
    assert by_name["real"]["kind"] == "method"
    assert by_name["real"]["visibility"] == "package"


def test_unterminated_text_block_blanks_fail_closed_to_eof():
    """No closing `\"\"\"` anywhere -- blank()'s own generic unterminated-
    marker rule (shared with every other comment/string span in this
    module) blanks from the opening delimiter to EOF rather than leaking
    the rest of the file as live, unblanked text. Revert the entry and this
    goes red: with no triple_quotes entry at all, the LONE `\"\"\"`
    characters are each scanned as ordinary text (not a recognized
    marker), so `void real() {}` and the file's own closing `}` survive
    completely unblanked instead of being swallowed."""
    text = (
        "public class Widget {\n"
        "    String s = \"\"\"\n"
        "    void real() {}\n"
        "}\n"
    )
    idx = text.index('"""')
    blanked = sym.blank_for_ext(".java", text)
    tail = blanked[idx:]
    assert tail.strip() == ""            # blanked to EOF, fail-closed
    assert "real" not in blanked


def test_unterminated_text_block_walker_falls_back_and_counts_it():
    """The unterminated-text-block fixture through the real extraction
    path: the class's own closing `}` is swallowed into the fail-closed
    blank-to-EOF span (it comes AFTER the unterminated opener), so
    Widget's own opening `{` never finds its match -- the class-body walker
    correctly reports unbalanced (unclosed at EOF) and
    JAVA_SPAN_WALK_FALLBACKS records it, exactly the "never a crash,
    never a guess" rule. Only the class's own name still emits (that
    loop is unconditional, span map or not);
    nothing from inside the swallowed tail can -- there is no text left
    there to match anything."""
    text = (
        "public class Widget {\n"
        "    String s = \"\"\"\n"
        "    void real() {}\n"
        "}\n"
    )
    before = sym.JAVA_SPAN_WALK_FALLBACKS.get("unclosed_open_brace", 0)
    syms = sym.extract_java_symbols(text)
    after = sym.JAVA_SPAN_WALK_FALLBACKS.get("unclosed_open_brace", 0)
    assert after == before + 1
    names = {s["name"] for s in syms}
    assert names == {"Widget"}


# ===========================================================================
# The COMMENTS-ONLY seam
# (blank_comments_only / _jsp_comments_only_java) reads the SAME
# `triple_quotes` config entry as above, through a DIFFERENT slot
# (`preserve_triple_quotes`, kept verbatim, not blanked). Two independent
# defects can live there, and both are pinned here:
#   - _jsp_comments_only_java popped `strings` into preserve_strings
#     but never popped `triple_quotes` into preserve_triple_quotes the
#     way its non-jsp sibling branch does -- so a JSP <%! %>/<% %> body's
#     text-block content was BLANKED (destroyed) by the comments-only
#     pass while the identical text in a .java file was PRESERVED.
#   - blank()'s preserve-triple path emitted an UNTERMINATED span
#     VERBATIM to EOF (never examined for further comment markers),
#     instead of blanking it fail-closed the way the destroy-mode
#     triple_quotes path already does -- so a commented-out directive
#     sitting after a stray, unterminated `"""` stayed readable.
# A third, shared with every triple consumer: the closing-marker hunt was
# not escape-aware, so a TERMINATED text block containing an escaped
# `\"""` mis-closed at the escaped marker, the real close re-opened a
# phantom span, and the file's whole tail was mis-scanned from there.
# ===========================================================================

def test_jsp_text_block_content_survives_comments_only_pass_same_as_java():
    """A <%! %> body's text-block content must survive
    the comments-only pass IDENTICALLY on the jsp and java paths -- both
    reuse the same _LANG_BLANK_CONFIG["java"] entry, and the whole point
    of "jsp shares the java grammar" is that neither path may treat the
    same bytes differently. Revert the missing
    `cfg["preserve_triple_quotes"] = cfg.pop("triple_quotes", ())` pop in
    _jsp_comments_only_java and this goes red: "payload text here"
    survives on the .java path but is blanked away (destroyed) on the
    .jsp path."""
    body = (
        "    String s = \"\"\"\n"
        "        payload text here\n"
        "        \"\"\";\n"
    )
    jsp_text = "<html>\n<%!" + body + "%>\n</html>\n"

    blanked_java = sym.blank_comments_only(".java", body)
    blanked_jsp = sym.blank_comments_only(".jsp", jsp_text)

    assert "payload text here" in blanked_java
    assert "payload text here" in blanked_jsp


def test_unterminated_text_block_comments_only_seam_blanks_fail_closed():
    """On the COMMENTS-ONLY seam (the one
    ambitgraph/edges.py's include extraction actually reads), an
    unterminated text block must blank fail-closed to EOF -- swallowing
    any commented-out directive after it -- exactly like the code-
    scanning seam already does, never leaking it as readable text.
    Revert blank()'s unterminated-preserve-triple rule (go back to
    emitting the unterminated span VERBATIM) and this goes red: the
    commented-out import line below the stray `\"\"\"` survives
    unblanked in the comments-only output, exactly the phantom-directive
    shape the comment-blanking law exists to prevent."""
    text = (
        "public class Gen {\n"
        "    static final String T = \"\"\"\n"
        "    // import com.foo.Bar;\n"
        "}\n"
    )
    blanked = sym.blank_comments_only(".java", text)
    assert "import com.foo.Bar" not in blanked
    # and the code-scanning seam (fail-closed on its own) agrees --
    # both seams honor the SAME unterminated-marker rule.
    blanked_code = sym.blank_for_ext(".java", text)
    assert "import com.foo.Bar" not in blanked_code


def test_unterminated_text_block_makes_a_real_gate_invisible_by_design():
    """THE DELIBERATE FAIL-CLOSED TRADE, pinned on the gate seam: the
    java comments-only view feeds FOUR consumers (edges.py's include and
    reference extraction, tables.py's harvest lane, and
    classify_access_gate's refusal-body `contains:` matching via
    build_file_plane's blanked_for_gate). On a java file whose text
    block never closes, fail-closed blanking makes EVERYTHING after the
    opener invisible to all four -- including a genuine
    `response.sendError(...)` after it. The chosen trade: the
    unit classifies exactly as it would with NO gate evidence at all
    (the configured default) -- under-reporting past the breakage,
    never a verdict fabricated from text the span may still own. The
    terminated control right below proves the same sendError classifies
    normally when the block closes.

    REVERT: drop the strict flag (emit the unterminated span verbatim
    again) and the first classification flips from the default to
    "gated" -- red, and the trade silently un-decided."""
    rules = [{"label": "gated", "contains": "sendError"}]
    unterm = (
        "public class Door {\n"
        "    static final String T = \"\"\"\n"
        "    stray text with no close\n"
        "    public void deny() { response.sendError(403); }\n"
        "}\n"
    )
    blanked = sym.blank_comments_only(".java", unterm)
    assert "sendError" not in blanked
    assert sym.classify_access_gate(blanked, rules, "public") == "public"

    term = (
        "public class Door {\n"
        "    static final String T = \"\"\"\n"
        "    payload\n"
        "    \"\"\";\n"
        "    public void deny() { response.sendError(403); }\n"
        "}\n"
    )
    blanked_term = sym.blank_comments_only(".java", term)
    assert sym.classify_access_gate(blanked_term, rules, "public") == "gated"


def test_terminated_text_block_payload_still_mints_a_gate_verdict_the_disclosed_gap():
    """THE OVER-REPORT HALF of the same gate seam, pinned AS IT IS: the
    comments-only view preserves string payload, so a TERMINATED text
    block whose payload contains a configured `contains:` token mints a
    gate verdict from string payload -- here, a template/generator file
    whose ONLY sendError lives inside a closed text block classifies
    "gated". A false label on such a unit is a standing, disclosed gap
    (see blank()'s own docstring): the seam keeps the preserving view
    because configured tokens may legitimately target string arguments
    (a redirect URL, a role name), which blanket string-destruction
    would kill as true matches. This test locks the PRESENT behavior of
    blank_comments_only's own view semantics: a change to what that
    function preserves shows up as a deliberate red here (the
    destroy-view contrast is asserted below). The PLANE's wiring -- which
    view build_file_plane hands classify_access_gate -- is not reachable
    from this test; swapping that seam to the destroying view is caught
    by tests/test_symbols_doors.py's contains-marker door pin, which
    reads the classification through the real plane."""
    rules = [{"label": "gated", "contains": "sendError"}]
    text = (
        "public class Template {\n"
        "    static final String SNIPPET = \"\"\"\n"
        "        public void deny(HttpServletResponse response) {\n"
        "            response.sendError(403);\n"
        "        }\n"
        "        \"\"\";\n"
        "}\n"
    )
    blanked = sym.blank_comments_only(".java", text)
    assert "sendError" in blanked
    assert sym.classify_access_gate(blanked, rules, "public") == "gated"
    # the contrast that defines the gap: the string-destroying view of
    # the SAME text carries no token, so a seam fed that view would
    # classify the configured default instead.
    destroyed = sym.blank_for_ext(".java", text)
    assert "sendError" not in destroyed
    assert sym.classify_access_gate(destroyed, rules, "public") == "public"


def test_strict_unterminated_triple_is_java_only_python_stays_unaffected():
    """The strict unterminated-triple fail-close is OPT-IN, via blank()'s
    own `strict_unterminated_triple` parameter (default False): made
    unconditional, it would break tests/test_symbols.py's own
    test_40_hash_unterminated_triple_quote_blanks_to_eof_like_a_real_
    container (Python and shell keep their own deliberate behavior). Only
    java's blank_comments_only call sites (_jsp_comments_only_java, and the
    shared non-jsp branch gated on `lang == "java"`) opt in.

    REVERT-RED, measured per assertion -- the three assertions guard
    three DIFFERENT reverts, and no one revert flips them all:
    - drop the `lang == "java"` gate in blank_comments_only's shared
      branch (pass True unconditionally): the FIRST assertion goes red
      (Python's unterminated triple-quoted content, read through
      blank_comments_only(".py", ...), blanks away instead of
      surviving).
    - widen blank()'s DEFAULT to True: the first assertion stays GREEN
      (both preserve-triple call sites pass the flag explicitly, so the
      default is invisible to blank_comments_only) -- the default's
      real owners are test_40 above and the SECOND assertion here,
      which reaches blank() through the defaulting path
      (blank_comments(text, "hash") passes no flag) and goes red.
    - strip the flag from the java call sites: the THIRD assertion
      goes red (the java payload leaks verbatim again)."""
    py_text = 'x = """\nsome payload text\n# not a real comment either\n'
    out = sym.blank_comments_only(".py", py_text)
    assert "some payload text" in out

    # the DEFAULTING path: blank_comments passes no flag, so this is the
    # assertion a default flip actually turns red.
    out_default = sym.blank_comments(py_text, "hash")
    assert "some payload text" in out_default

    java_text = (
        "public class Gen {\n"
        "    static final String T = \"\"\"\n"
        "    some payload text\n"
        "}\n"
    )
    out_java = sym.blank_comments_only(".java", java_text)
    assert "some payload text" not in out_java


def test_escaped_triple_inside_a_terminated_text_block_never_missscans_the_tail():
    """The closing-marker hunt is escape-aware: a `\\\"\"\"` INSIDE a
    properly terminated text block is an escaped quote plus two ordinary
    quotes, never the span's close -- the same odd-backslash accounting
    blank()'s single-quote branch has always done. Without it the span
    mis-closed at the escaped marker, the REAL closing `\"\"\"` re-opened
    a phantom span that never closes, and (under java's fail-closed
    unterminated rule) the file's whole tail -- its closing brace
    included -- was destroyed on the comments-only seam, while the
    commented-out import after the block was 'blanked' only as
    collateral of that destruction rather than as the comment it is.

    REVERT: put the plain `text.find(triple, ...)` hunt back (drop the
    odd-backslash skip) and this goes red -- the closing `}` disappears
    from the comments-only output and the text block's own payload after
    the escaped marker is mis-read as live code."""
    text = (
        "package p;\n"
        "import com.real.Thing;\n"
        "class X {\n"
        "  String s = \"\"\"\n"
        "     say \\\"\"\" hi\n"
        "     \"\"\";\n"
        "  // import com.after.Thing;\n"
        "}\n"
    )
    out = sym.blank_comments_only(".java", text)
    # the terminated block's payload survives verbatim on the
    # comments-only seam, escaped marker included...
    assert 'say \\"""' in out
    # ...the file tail survives (the phantom-span destruction is gone)...
    assert out.rstrip().endswith("}")
    assert "import com.real.Thing;" in out
    # ...and the commented-out directive is blanked AS A COMMENT.
    assert "com.after.Thing" not in out
    # the code-scanning seam agrees on the tail (same shared hunt).
    out_code = sym.blank_for_ext(".java", text)
    assert out_code.rstrip().endswith("}")


# ===========================================================================
# langs.py's java disclosure_ref -- pinned as its exact pointer text.
# ===========================================================================

def test_java_disclosure_ref_names_all_four_sentences():
    """The java LangSpec's disclosure_ref pointer names every one of
    BLIND_SENTENCES' four java entries by topic: the own-line-modifiers
    visibility gap, modifier-less methods inside anonymous class bodies,
    annotation-type declarations and their elements, and declarations
    hidden behind a same-line annotation. Pinned as the EXACT pointer
    text: BLIND_SENTENCES itself is a flat prose list with no
    structural marker separating its java entries from its JS/TS ones,
    so a count of "java-relevant" sentences here would have to classify
    prose by substring -- a check that matches the words about a gap as
    readily as the gap itself -- and the full-literal pin is the honest
    alternative: any rewording, addition, or removal that touches this
    pointer goes red here and must be made deliberately, alongside
    tests/test_symbols_java_gaps.py's own per-sentence membership pins.
    Set this pointer to an eight-entry text (the "eight Java-
    declaration-grammar entries ... this pointer still names all eight"
    wording) and this goes red: that text names seven sentences
    BLIND_SENTENCES does not carry, and none of the four entries it
    does."""
    assert langs.LANGS_BY_TAG["java"].disclosure_ref == (
        "ambitgraph.symbols.BLIND_SENTENCES, the four Java-"
        "declaration-grammar entries (own-line modifiers/visibility, "
        "modifier-less methods inside anonymous class bodies, "
        "annotation-type declarations and their elements, "
        "declarations behind a same-line annotation)")
