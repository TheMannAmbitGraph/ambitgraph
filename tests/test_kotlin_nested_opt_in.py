'''Tests for Kotlin's nested_block_comments opt-in.

DELIMITED WITH TRIPLED SINGLE QUOTES ON PURPOSE: this docstring quotes
Kotlin's raw-string marker in prose, and a """-delimited docstring would
END at that quote rather than describe it. Every docstring in this file
that names the marker is delimited the same way, so prose about it cannot
break the module. Note this paragraph does not spell its own delimiter
either -- naming a delimiter inside a string bounded by it is the same
mistake one level up.

WHAT THIS FILE COVERS. Two pieces together make Kotlin's nested comments
read correctly, and these tests exercise the pair end to end:
symbols.blank()'s `nested_block_comments` keyword-only parameter (default
False, so every caller that does not opt in is byte-identical), which walks
a comment by depth through `_skip_nested_block_comment`; and
ambitgraph/langs.py's `_GRAMMARLESS_BLANK_CONFIG` entries for `.kt` and
`.kts`, which set it True.

SEVEN OF THESE NINE ARE RED WITHOUT THE OPT-IN and green with it -- each
test's own docstring records what makes it red. The other two, the
sibling-scoping test and the raw-string-opener guard, are green in both
directions by design: they are not red-first, they are sentinels against a
WRONG implementation. The scoping one reddens if the opt-in is ever
declared globally instead of on the two Kotlin keys, which is the likeliest
way to get the opt-in wrong -- a global depth counter is the simpler
thing to write and is wrong for every language that shares the `/* */` pair
without nesting.

The mirror file tests/test_mapllm_blank.py pins the same Kotlin behaviour
from its own side, so the two files must agree about how Kotlin comments
read.

WHY EVERY FIXTURE HERE IS CONSTRUCTED, NOT MINED FROM A CORPUS: real
Kotlin code seldom nests block comments -- a measured corpus of 617 .kt
files has ZERO nested block comments, by two independently-lexed counts.
Such a corpus is a NEGATIVE CONTROL for this feature, never a source of
positive cases. Every case below is hand-built to isolate one property of
`_skip_nested_block_comment` at a time.
'''
from ambitgraph import symbols as sym
from ambitgraph import tables


# ===========================================================================
# The .kt opt-in test, the .kts opt-in test, and the sibling-scoping test
# share one fixture: the SAME two-level nested comment, written to three
# different extensions. That sharing is deliberate -- it is what lets the
# .kts test claim ".kts is a byte-for-byte value copy of .kt's admission"
# and what lets the sibling-scoping test claim "a sibling is unaffected by
# this exact input" rather than by some other, not-quite-comparable text.
# ===========================================================================
NESTED_COMMENT_TEXT = (
    "/* outer /* inner */\n"
    "CREATE TABLE ghost_one (id INT);\n"
    "this text is still inside the real Kotlin comment\n"
    "CREATE TABLE ghost_two (id INT);\n"
    "*/\n"
    "CREATE TABLE real_after (id INT);\n"
)


def test_kotlin_opt_in_closes_the_nested_comment_gap(tmp_path):
    """Writes the shared nested-comment fixture to a `.kt` file, builds the
    table facts over that one file, collects the minted table names, and
    asserts that the two names hidden inside the comment are absent while the
    real declaration after the comment is present.

    THE OPT-IN, PROVEN AT THE SEAM tests/test_mapllm_blank.py pins from its
    own side (test_kotlin_nested_block_comments_are_read_as_one_comment):
    `/* outer /* inner */ still comment */` is ONE comment in Kotlin, and
    once `.kt`'s _GRAMMARLESS_BLANK_CONFIG entry passes
    `nested_block_comments=True`, blank()'s block branch walks it with
    `_skip_nested_block_comment` instead of stopping at the first
    `*/`. The whole comment -- both embedded CREATE TABLE statements --
    must blank away, and ONLY the real code written after the comment
    closes may mint.

    RED WITHOUT THE OPT-IN: when `.kt`'s entry in ambitgraph/langs.py does
    not set `nested_block_comments` (stopping at `preserve_triple_quotes`),
    blank()'s block branch runs the `text.find(closer, ...)` first-closer
    scan for this input. That scan closes at the FIRST `*/` (right after
    "inner"), and everything from there on -- including both
    "CREATE TABLE ghost_..." lines -- reads as live code and mints, so both
    `assert ... not in names` lines below FAIL.

    Revert-red: delete `nested_block_comments=True` from `.kt`'s entry (or
    delete the parameter/helper from symbols.py entirely) and `ghost_one`/
    `ghost_two` reappear in `names`."""
    (tmp_path / "file.kt").write_text(NESTED_COMMENT_TEXT, encoding="utf-8")
    result = tables.build_tables(tmp_path, ["file.kt"])
    names = {r.get("table") for r in result["tables"]}
    assert "ghost_one" not in names
    assert "ghost_two" not in names
    assert "real_after" in names


def test_kotlin_script_opts_in_identically_to_kotlin(tmp_path):
    """Writes the same fixture to a `.kts` file instead of a `.kt` one, builds
    the table facts, and asserts the identical three outcomes, so the two
    extensions cannot drift apart.

    `.kts` IS A DELIBERATE VALUE COPY OF `.kt` (langs.py's own
    comment: "the same language and the same lexer -- build.gradle.kts is
    Kotlin"), and a known failure of this kind of per-extension
    config is admitting one extension's config while forgetting the
    other -- the exact shape that slips past every `.kt`-only test and
    leaves `.kts` files silently unmanifested. This test exists
    SPECIFICALLY to catch that: it is the same input as the opt-in test
    above (NESTED_COMMENT_TEXT, unchanged), written to a `.kts` file, and
    must produce the SAME result.

    RED WITHOUT THE OPT-IN, for the identical reason as the opt-in test
    above: `.kts`'s entry in ambitgraph/langs.py is the same value-copied
    dict as `.kt`'s, so without a `nested_block_comments` key the
    first-closer scan runs and both ghosts mint.

    Revert-red, and this is the case that matters most for THIS test:
    add `nested_block_comments=True` to `.kt`'s entry ALONE and forget
    `.kts`'s -- the opt-in test above goes green while this one stays red,
    which is exactly the half-admission this test is here to catch."""
    (tmp_path / "file.kts").write_text(NESTED_COMMENT_TEXT, encoding="utf-8")
    result = tables.build_tables(tmp_path, ["file.kts"])
    names = {r.get("table") for r in result["tables"]}
    assert "ghost_one" not in names
    assert "ghost_two" not in names
    assert "real_after" in names


def test_a_sibling_language_sharing_the_delimiter_pair_stays_unaffected(tmp_path):
    """Derives from the fixture itself what a first-closer scan must leave
    behind -- locating the opener and the first closer, then blanking only that
    span -- blanks the same text as C# through the real seam, asserts the two
    agree exactly, and confirms the hidden names still mint for a language that
    has not opted in.

    SCOPING. `.cs` (C#) is the sibling chosen here: it is grammarless
    (keyed in this same _GRAMMARLESS_BLANK_CONFIG table, not a real
    LangSpec), it declares the IDENTICAL `block_comments=(("/*", "*/"),)`
    pair Kotlin does, and real C# block comments do not nest either -- so
    this is a fair sibling, not a strawman merely assumed not to nest.
    `nested_block_comments` MUST be opt-in per language (langs.py's own
    comment: "/* */ does NOT nest in C, C++, Java, JS or Go" -- .cs belongs
    on that list), so admitting Kotlin must not silently widen `.cs`'s
    behaviour too.

    NOTE ON RED-FIRST, stated plainly rather than glossed over: unlike the
    .kt / .kts opt-in tests above, this test is GREEN WITH AND WITHOUT
    the Kotlin opt-in -- `.cs`'s own entry never carries
    `nested_block_comments`, so nothing about its behaviour ever changes.
    It is a non-regression sentinel, not a red-to-green pin. It still
    belongs in this file: without it, nothing proves the opt-in stays
    scoped to `.kt`/`.kts` rather than leaking
    (e.g. a change that made `nested_block_comments` blank()'s
    DEFAULT instead of an opt-in would break this test and no other one
    here).

    BYTE-FOR-BYTE, MADE LITERAL rather than only asserted: `expected`
    below is computed independently, with a plain `str.index`/`str.find`
    walk to the FIRST `*/` -- not by calling into `blank()` or
    `blank_comments_only` at all -- so comparing it to the real seam's
    output is not circular against the code under test.

    Revert-red: this test is not meant to go red from the Kotlin opt-in at
    all; if it ever does, the opt-in is not scoped to `.kt`/`.kts`, the
    defect this test exists to catch."""
    text = NESTED_COMMENT_TEXT
    opener, closer = "/*", "*/"
    # Where the comment opens, and where the FIRST closer ends: that span is
    # everything a non-nesting scan blanks. Searching for the closer from
    # after the opener is what makes it the first closer and not the outer one.
    start = text.index(opener)
    close_at = text.index(closer, start + len(opener))
    span_end = close_at + len(closer)
    # The whole file with ONLY that span blanked: the text before it untouched,
    # each character inside it replaced by a space while newlines survive (the
    # blanker preserves both length and line count), the text after it
    # untouched. The leading slice is not decoration -- this fixture happens to
    # open at index 0, so omitting it would agree here and disagree the day any
    # line precedes the comment.
    expected = (
        text[:start]
        + "".join(c if c == "\n" else " " for c in text[start:span_end])
        + text[span_end:]
    )
    (tmp_path / "file.cs").write_text(text, encoding="utf-8")
    actual = sym.blank_comments_only(".cs", text, allow_unknown=True)
    assert actual == expected
    result = tables.build_tables(tmp_path, ["file.cs"])
    names = {r.get("table") for r in result["tables"]}
    # The first-closer reading that the Kotlin and Swift entries opt out of
    # (their pins are in test_mapllm_blank.py) is still what `.cs` gets,
    # unaffected by any other entry opting in.
    assert "ghost_one" in names
    assert "ghost_two" in names
    assert "real_after" in names


def test_the_nesting_flag_reaches_blank_through_the_real_extension_seam(tmp_path):
    """Calls the extension-keyed blanking seam directly for `.kt`, bypassing
    the fact pipeline entirely, and asserts on the BLANKED TEXT rather than on
    minted names: the two hidden declarations are gone from it and the real one
    survives. Separates "the config reached the blanker" from "the extractor
    behaved".

    THE WIRING, ISOLATED FROM THE MINTING PIPELINE. The opt-in test
    above proves the end result (a table fact does not appear) through the
    FULL production path (tables.build_tables -> FileCache.blanked_comments_
    only -> blank_comments_only -> `_GRAMMARLESS_BLANK_CONFIG.get(ext)` ->
    `blank(**gcfg)`). This test narrows to ONE layer of that chain --
    `sym.blank_comments_only(".kt", text, allow_unknown=True)`, the exact
    call `blank_comments_only`'s own "lang is None" branch makes -- and
    reads the BLANKED STRING directly, deliberately NOT calling
    `sym.blank(text, nested_block_comments=True, ...)` with a hand-built
    config the way a pure mechanism pin would.

    THE FAILURE THIS GUARDS: a future edit to `blank_comments_only` (or to
    `_GRAMMARLESS_BLANK_CONFIG` itself) that filters or allowlists which
    keys get splatted into `blank(**gcfg)` before calling it -- e.g. to add
    validation, or to rename a key -- could silently drop
    `nested_block_comments` while every OTHER key still worked. The opt-in
    test above would also catch that (it goes through this same seam one
    layer up), but when both are red the pair immediately narrows the
    fault: if this test is red and a direct `sym.blank(text,
    nested_block_comments=True, block_comments=(("/*","*/"),))` call is
    green, the defect is in the CONFIG-TO-CALL seam, not in
    `_skip_nested_block_comment` itself.

    RED WITHOUT THE OPT-IN, same reason as the opt-in test above: when
    `.kt`'s real entry in langs.py has no `nested_block_comments` key,
    `blank_comments_only` splats a dict without it, `blank()`'s parameter
    defaults to False, and "ghost_one"/"ghost_two" survive unblanked in the
    returned string.

    Revert-red: same as the opt-in test's above -- delete the key from
    `.kt`'s entry."""
    blanked = sym.blank_comments_only(".kt", NESTED_COMMENT_TEXT, allow_unknown=True)
    assert "ghost_one" not in blanked
    assert "ghost_two" not in blanked
    assert "real_after" in blanked


def test_unterminated_kotlin_nesting_fails_closed_to_end_of_file(tmp_path):
    """Writes a file whose nested comment is never closed, builds the table
    facts and asserts the declaration after it does not mint, then blanks the
    same text and asserts every surviving character is a space or a newline --
    the walk ran to the end of the file rather than stopping early.

    `_skip_nested_block_comment`'s own docstring says: "UNTERMINATED ->
    EOF, DELIBERATELY... any bounded alternative fails OPEN, leaving that
    tail live." `/* a /* b */` opens depth 1, opens
    depth 2, then its only `*/` closes back to depth 1 -- depth never
    returns to 0, so the walk must run to end of text and blank EVERYTHING
    from the opening `/*` onward, including the CREATE TABLE that follows
    the (non-terminating) inner-looking closer.

    RED WITHOUT THE OPT-IN: the first-closer scan does not track depth at
    all, so it is satisfied by the FIRST `*/` it sees (the one after "b")
    and closes there -- "ghost_after_unterminated" is then read as
    ordinary live code and mints, and `assert "ghost_after_unterminated"
    not in names` fails.

    THE SECOND ASSERTION makes "fails closed" a checked, literal property
    rather than an inference from one absent name: every character of the
    comments-only-blanked text must be a space or a newline -- nothing
    from `i` onward survived as readable text, which is what "runs to
    end of text" means operationally.

    Revert-red (the same revert as the opt-in test above -- turning the
    opt-in off entirely): delete `nested_block_comments=True` from
    `.kt`'s entry and "ghost_after_unterminated" reappears, because the
    first-closer scan closes at the ONE `*/` this fixture does have (after
    "b") and everything past it, including the CREATE TABLE, reads as live
    code. A revert-red isolated to just the unterminated-fallback line
    (e.g. "change `return n` to `return i`") is deliberately not claimed
    here: that specific mutation does not reproduce the ghost -- with a
    fixture whose only comment content ends in a trailing "\\n", `return i`
    lands one character before `return n` inside that same trailing
    newline, which `_blank_span` treats identically to a space either way,
    so the CREATE TABLE line stays blanked regardless. That is why the
    end-of-file test's docstring below does not claim an unverified
    boundary mutation either."""
    text = (
        "/* a /* b */\n"
        "CREATE TABLE ghost_after_unterminated (id INT);\n"
    )
    (tmp_path / "file.kt").write_text(text, encoding="utf-8")
    result = tables.build_tables(tmp_path, ["file.kt"])
    names = {r.get("table") for r in result["tables"]}
    assert "ghost_after_unterminated" not in names
    blanked = sym.blank_comments_only(".kt", text, allow_unknown=True)
    assert set(blanked) <= {" ", "\n"}


def test_kotlin_nesting_depth_counts_past_a_shallow_naive_implementation(tmp_path):
    """Writes a comment nested three levels deep, builds the table facts, and
    asserts that the names planted at the third and second levels are both
    absent while the declaration after the outermost closer still mints.

    DEPTH, NOT A SINGLE INNER LEVEL. The opt-in test's fixture above
    nests two levels deep, which a correct depth counter and a NAIVE
    implementation that only special-cases "one nested comment inside the
    outer one" (a very natural off-by-one when hand-rolling this, and one
    that would make that test pass while still being wrong) cannot be told
    apart on. This fixture nests THREE levels deep and places a witness
    CREATE TABLE between each pair of closers (`ghost_at_l3` between closer
    #1 and closer #2, `ghost_at_l2` between closer #2 and closer #3), so
    that WHICHEVER closer a too-shallow implementation stops at early, the
    witness sitting just past that point mints and pins exactly where the
    implementation gave up -- see the paragraph below: no single shallow
    implementation's exact stopping point is claimed.

    RED WITHOUT THE OPT-IN: the first-closer scan closes at the very FIRST
    `*/` (right after "L3"), so ALL THREE CREATE TABLE statements --
    including the two below that must stay hidden -- read as live code and
    mint.

    WHY THIS GOES GREEN, AND WHY NO SINGLE "REVERT-RED" MUTATION IS NAMED:
    `_skip_nested_block_comment`'s `depth` is a plain, unbounded Python
    `int` -- nothing in the function caps it at 2, so it handles 3 levels
    exactly as it handles 2. A specific hand-rolled "naive" alternative
    (e.g. "a boolean flag instead of an int") is deliberately not claimed
    to fail this fixture in a particular way: no such implementation is in
    the tree to run, and a claim about a SPECIFIC wrong implementation's
    exact output is the class of claim the end-of-file test below also
    declines, for the reasons stated there. What this test DOES add over
    the opt-in test above: depth > 2 is exercised at all, which that test's
    two-level fixture never reaches, so a bug that special-cases "at most
    one nested comment" (a very natural shape for a hand-rolled depth walk)
    has a fixture here that CAN catch it, even though it is not the only
    shape such a bug could take."""
    text = (
        "/* L1 /* L2 /* L3 */\n"
        "CREATE TABLE ghost_at_l3 (id INT);\n"
        "*/\n"
        "CREATE TABLE ghost_at_l2 (id INT);\n"
        "*/\n"
        "CREATE TABLE real_after (id INT);\n"
    )
    (tmp_path / "file.kt").write_text(text, encoding="utf-8")
    result = tables.build_tables(tmp_path, ["file.kt"])
    names = {r.get("table") for r in result["tables"]}
    assert "ghost_at_l3" not in names
    assert "ghost_at_l2" not in names
    assert "real_after" in names


def test_kotlin_nesting_terminates_exactly_at_end_of_file_with_no_trailing_newline(
        tmp_path):
    """Builds a fixture whose outer closer is the final two characters with no
    trailing newline, asserts that shape holds before relying on it, builds the
    table facts and asserts the hidden name does not mint, then blanks the text
    and asserts the length is unchanged and only blanks remain.

    THE KNOWN BOUND, AND WHY NO TEST CAN PIN IT.
    `_skip_nested_block_comment`'s own docstring carries a disclosed,
    deliberately-preserved caveat: `while i < n - 1` assumes TWO-CHARACTER
    markers, "so a marker ending exactly at the final character is not
    examined." Kotlin's markers (`/*`, `*/`) are both two characters, so
    for THIS language that bound should be exactly tight, not a real gap:
    when the outer closer occupies the literal LAST two characters of the
    file (no trailing newline after it), the loop's last checkable
    position is `i = n - 2`, which covers those two characters -- so the
    walk must still find it and return `i = n` (end of text) cleanly,
    never crashing and never leaving the trailing `*/` unrecognized.

    THIS FIXTURE DELIBERATELY HAS NO TRAILING NEWLINE, unlike every other
    fixture in this file -- that omission is the point being tested, not
    an oversight.

    RED WITHOUT THE OPT-IN: the first-closer scan closes at the first `*/`
    (after "inner"), so "ghost_at_eof" -- written between that first closer
    and the real outer one -- reads as live code and mints.

    NO SINGLE-LINE "REVERT-RED" IS CLAIMED FOR THE BOUND ITSELF: `while
    i < n - 1` versus a hypothetically-too-strict `while i < n - 2`,
    for this exact construction (closer occupying the file's literal
    last two characters), converge on the SAME return
    value, `n` -- the correct path via "depth reaches 0, return i" (i
    having just advanced past the closer to n), the buggy path via the
    function's OWN unterminated fallback (`return n`, reached when the
    loop exits without ever finding depth 0). A closer sitting at true
    end-of-file is therefore not a mutation-detecting construction for
    THIS specific off-by-one -- both implementations blank the whole file
    either way. What this test still proves, honestly: (1) no crash/
    IndexError when a two-character marker is scanned with nothing after
    it and no trailing newline, and (2) the caveat's own literal claim --
    Kotlin's markers are two characters, so the documented bound is not a
    live gap for this language -- holds as a checked fact rather than an
    inference. A mutation that WOULD distinguish the two bounds needs a
    marker near, but not exactly at, end-of-file with live code following
    it inside the SAME call; the opt-in test's fixture above already
    covers "closer followed by live code" and is not near EOF, so it does
    not double as that proof either -- a genuine gap in this test's
    mutation coverage, stated here rather than papered over."""
    text = (
        "/* outer /* inner */\n"
        "CREATE TABLE ghost_at_eof (id INT); */"
    )
    assert text[-2:] == "*/"
    assert not text.endswith("\n")
    (tmp_path / "file.kt").write_text(text, encoding="utf-8")
    result = tables.build_tables(tmp_path, ["file.kt"])
    names = {r.get("table") for r in result["tables"]}
    assert "ghost_at_eof" not in names
    blanked = sym.blank_comments_only(".kt", text, allow_unknown=True)
    assert len(blanked) == len(text)
    assert set(blanked) <= {" ", "\n"}


def test_a_closer_inside_a_kotlin_raw_string_still_closes_a_real_comment(tmp_path):
    '''Writes a comment whose interior contains raw-string-looking text around
    a closer, builds the table facts, and asserts the name sitting inside the
    comment does not mint while the declaration after the comment's real outer
    closer does.

    THIS IS CORRECT BEHAVIOUR. DO NOT "FIX" IT.

    Inside a genuine C-family block comment there are no string literals
    -- the whole span, `"""` and all, is comment text, and
    `_skip_nested_block_comment` counts opener/closer MARKERS TEXTUALLY,
    with no knowledge of quotes at all (it is a separate, simpler scan
    than blank()'s own string-handling branches, and never consults
    `preserve_triple_quotes`). So a `*/` that happens to sit between two
    `"""`-looking runs of text, WHILE STILL INSIDE AN OPEN COMMENT, is a
    REAL closer and must decrement depth exactly as any other `*/` would.

    This fixture nests two levels and places the inner closer immediately
    beside `"""`-shaped text (`""" text before closer */ text after closer
    """`) so the inner level closes right there, at depth 2 -> 1 -- NOT
    treated as protected raw-string content. `ghost_inside`, written
    between that inner closer and the real outer `*/`, must still be
    hidden (the OUTER level is still open); `real_after`, written after
    the whole nested comment finally closes, must mint.

    IF A FUTURE EDITOR "PROTECTS" THIS: making the comment scan skip
    content between `"""` pairs (treating it as though `preserve_triple_
    quotes` applied inside comments too) would make the inner closer
    above INVISIBLE to the depth counter. Depth would then never return to
    0 within this file, the whole nested comment would fail closed to EOF
    (the fail-closed-to-EOF rule the unterminated-nesting test above
    establishes), and `real_after` -- which SHOULD mint -- would stop
    minting. That is the wrong direction to "fix" this in; Kotlin's own
    grammar has no string literals inside `/* */` comments, full stop.

    RED WITHOUT THE OPT-IN: the first-closer scan closes at the very first
    `*/` (the one beside the first `"""`), so `ghost_inside` reads as live
    code and mints, same shape as every other case above.

    Revert-red: add string/quote-awareness to
    `_skip_nested_block_comment` so it stops decrementing depth on a `*/`
    that appears between two `"""` runs, and `real_after` stops minting.'''
    text = (
        '/* outer /* inner """ text before closer */ text after closer """ tail\n'
        'CREATE TABLE ghost_inside (id INT);\n'
        '*/\n'
        'CREATE TABLE real_after (id INT);\n'
    )
    (tmp_path / "file.kt").write_text(text, encoding="utf-8")
    result = tables.build_tables(tmp_path, ["file.kt"])
    names = {r.get("table") for r in result["tables"]}
    assert "ghost_inside" not in names
    assert "real_after" in names


def test_a_comment_opener_inside_a_kotlin_raw_string_does_not_open_a_comment(
        tmp_path):
    '''Writes ordinary Kotlin code whose raw string contains a comment opener,
    builds the table facts, and asserts the declaration inside the raw string
    DOES mint -- it is string content, not a comment -- along with the real one
    after it.

    THE INVERSE DIRECTION, AND IT IS NOT ABOUT NESTING AT ALL.
    `.kt`'s entry declares Kotlin's raw string as a delimited form
    (pinned by tests/test_mapllm_blank.py's own
    test_kotlin_raw_string_content_survives_and_is_not_read_as_comments),
    and blank() consumes a delimited span whole at its opener, where no
    comment can begin -- so once a `"""..."""` span opens,
    its entire body (including any `/*` it contains) is consumed
    atomically as string content and the block-comment branch never even
    looks at it. A `/*` inside a raw string is therefore never a candidate
    opener, with or without `nested_block_comments`.

    THIS IS AN INTERACTION GUARD, STATED PLAINLY AS ONE: this test is
    GREEN WITH AND WITHOUT the Kotlin nesting opt-in, exactly like
    the sibling-scoping test above, for the same reason -- nothing about
    string-vs-comment branch ORDERING changes when `nested_block_comments`
    is turned on. It belongs in this file anyway because the two features
    (raw-string preservation and nested-comment depth-counting)
    coexist on the same `.kt` entry, and nothing else
    here proves the coexistence doesn't corrupt either direction:
    `hidden_in_raw` (inside the string, containing a `/*`) must still mint
    as real string content, exactly as already established for C string
    literals in test_mapllm_blank.py, and -- the part that would actually
    catch a real regression -- ordinary code AFTER the raw string closes
    (`real_after`) must still be read normally, proving no phantom
    "unterminated comment" state leaked out of the string.

    Revert-red: there is no single-line revert that turns this red on its
    own; it would go red only as a SIDE EFFECT of a defect in the
    string/comment dispatch order (e.g. checking block_comments before
    triple_quotes), which is exactly the class of regression it exists to
    catch, not a class this file's other tests reach.'''
    text = (
        'val sql = """\n'
        '/* this looks like a comment opener but it is raw string content: '
        'CREATE TABLE hidden_in_raw (id INT); */\n'
        '"""\n'
        'CREATE TABLE real_after (id INT);\n'
    )
    (tmp_path / "file.kt").write_text(text, encoding="utf-8")
    result = tables.build_tables(tmp_path, ["file.kt"])
    names = {r.get("table") for r in result["tables"]}
    assert "hidden_in_raw" in names
    assert "real_after" in names
