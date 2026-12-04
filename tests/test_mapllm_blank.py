"""tests/test_mapllm_blank.py -- the commented-SQL false-fact class, pinned
closed for .c/.h, .cpp/.hpp, .rs, .go, .rb, .php, .cs, .swift, .css and
.html (all in the engine's default include list) and for .kt/.kts
(MAPLLM_EXTRA_INCLUDE_EXT, the extensions `mapllm` adds).

ambitgraph/tables.py reads every admitted file through
symbols.FileCache.blanked_comments_only(uid, ext), which hard-codes
allow_unknown=True: for an extension with no comment-blanking config at
all, that returns the file's text completely UNBLANKED, so a
commented-out CREATE TABLE in it would mint a real table fact,
indistinguishable from a live one -- the same class tables.py's own
module docstring names for every OTHER admitted language.

WHICH TABLE EACH EXTENSION'S DELIMITERS COME FROM. The mechanism under
test is the DELIMITERS, not the table they are declared in. An extension
with a language tag (.c/.h "c", .cpp/.hpp "cpp", .rs "rs", .go "go", .rb
"rb", .swift "swift") reads its rules from _LANG_BLANK_CONFIG, keyed by
that tag; a grammarless one (.php, .cs, .kt/.kts, .css, .html -- where
lang_for_ext returns None) reads them from _GRAMMARLESS_BLANK_CONFIG,
keyed by extension; both tables live in ambitgraph/langs.py. The fixtures
do not care which table answered -- they read through the same production
seam either way -- which is the point: a language crossing from one table
to the other must not reopen the false-fact class, and these are what
prove it did not.
"""
import pytest

from ambitgraph import symbols as sym
from ambitgraph import tables


LANG_COMMENT = {
    ".c": "// CREATE TABLE ghost_table (id INT);\n",
    ".h": "// CREATE TABLE ghost_table (id INT);\n",
    ".cpp": "// CREATE TABLE ghost_table (id INT);\n",
    ".hpp": "// CREATE TABLE ghost_table (id INT);\n",
    ".rs": "// CREATE TABLE ghost_table (id INT);\n",
    ".go": "// CREATE TABLE ghost_table (id INT);\n",
    ".rb": "# CREATE TABLE ghost_table (id INT);\n",
    # .php and .cs are admitted by ENGINE_DEFAULT_INCLUDE_EXT (config.py's
    # own default include_ext) and carry the identical //-comment hazard
    # the other code languages do, so they are closed the same way.
    ".php": "// CREATE TABLE ghost_table (id INT);\n",
    ".cs": "// CREATE TABLE ghost_table (id INT);\n",
    # .kt/.kts are in MAPLLM_EXTRA_INCLUDE_EXT and grammarless, so they
    # belong in this table: admitting an extension without extending this
    # map would leave the false-fact class OPEN for it while every existing
    # test stayed green.
    ".kt": "// CREATE TABLE ghost_table (id INT);\n",
    ".kts": "// CREATE TABLE ghost_table (id INT);\n",
    # .swift is read through its language's own entry, keyed by the tag
    # "swift"; its line comment is pinned here beside the nested block
    # comments pinned below.
    ".swift": "// CREATE TABLE ghost_table (id INT);\n",
}


@pytest.mark.parametrize("ext", sorted(LANG_COMMENT))
def test_a_commented_out_create_table_mints_no_table_fact(tmp_path, ext):
    """Without a blanking entry for its extension,
    FileCache.blanked_comments_only(uid, ext) returns this file's text
    completely unblanked (no config to consult, and allow_unknown=True's
    fail-open passthrough kicks in), so `ghost_table` would mint a real
    fact. Revert-red: delete this extension's own entry and `ghost_table`
    reappears in the returned rows for that one extension -- for .php,
    .cs, .kt and .kts that is the _GRAMMARLESS_BLANK_CONFIG entry keyed by
    extension; for the others it is the _LANG_BLANK_CONFIG entry keyed by
    lang tag ("c", "cpp", "rs", "go", "rb" or "swift")."""
    name = "file" + ext
    (tmp_path / name).write_text(LANG_COMMENT[ext], encoding="utf-8")
    result = tables.build_tables(tmp_path, [name])
    names = {r.get("table") for r in result["tables"]}
    assert "ghost_table" not in names
    assert "ghost_table" not in result["table_index"]


def test_a_block_commented_create_table_in_c_mints_no_table_fact(tmp_path):
    """The block-comment half of the same fixture language -- C's `/* */`
    is a distinct delimiter from `//` and must be blanked too. Revert-red:
    an entry that names only line_comments (drops block_comments) leaves
    this path still minting the fact."""
    (tmp_path / "file.c").write_text(
        "/* CREATE TABLE ghost_table (id INT); */\n", encoding="utf-8")
    result = tables.build_tables(tmp_path, ["file.c"])
    names = {r.get("table") for r in result["tables"]}
    assert "ghost_table" not in names


def test_a_real_create_table_inside_a_c_string_literal_still_mints_a_fact(tmp_path):
    """The mirror check the blanking law always needs (tables.py's own
    module docstring: "comments are blanked... but string-literal content
    survives"): a real SQL statement built as a C string must still be
    found. Revert-red: blank string content too (the `strings=` full-blank
    mode -- wrong for this lane, which must stay comments-only) and this
    table stops being found."""
    (tmp_path / "file.c").write_text(
        'const char *sql = "CREATE TABLE real_table (id INT);";\n',
        encoding="utf-8")
    result = tables.build_tables(tmp_path, ["file.c"])
    names = {r.get("table") for r in result["tables"]}
    assert "real_table" in names


def test_a_real_create_table_as_plain_c_text_still_mints_a_fact(tmp_path):
    """The un-commented, non-string case -- ordinary top-level text, the
    same shape the existing .sql fixture already exercises for a fully
    supported language. Revert-red: over-blank the whole file (routing .c
    through the full-blank `strings=` mode by mistake, or dropping the
    entry's comment delimiters so a REAL "//" earlier in the same file
    swallows this line too) and this table disappears."""
    (tmp_path / "file.c").write_text(
        "// setup\nCREATE TABLE real_table (id INT);\n", encoding="utf-8")
    result = tables.build_tables(tmp_path, ["file.c"])
    names = {r.get("table") for r in result["tables"]}
    assert "real_table" in names


def test_a_hash_commented_create_table_in_php_mints_no_table_fact(tmp_path):
    """PHP admits TWO line-comment spellings ("//"and "#") -- the
    parametrized fixture above only exercises "//"; this pins the second
    marker `.php`'s own entry names. Revert-red: an entry that names only
    "//" (drops "#" from line_comments) leaves this path still minting
    the fact."""
    (tmp_path / "file.php").write_text(
        "# CREATE TABLE ghost_table (id INT);\n", encoding="utf-8")
    result = tables.build_tables(tmp_path, ["file.php"])
    names = {r.get("table") for r in result["tables"]}
    assert "ghost_table" not in names


def test_a_ruby_begin_end_block_commented_create_table_mints_no_table_fact(tmp_path):
    """=begin/=end is Ruby's OWN line-anchored comment form -- the
    parametrized fixture above only exercises the "#" line-comment half of
    .rb's entry, so this pins the other delimiter and the false-fact class
    it carries: without it, this whole span (including its FOLLOWING
    line, verbatim inside the comment) reads as live text and mints the
    fact. Revert-red: drop the ("=begin", "=end") pair from
    _LANG_BLANK_CONFIG["rb"] and this table reappears."""
    (tmp_path / "file.rb").write_text(
        "=begin\nCREATE TABLE ghost_table (id INT);\n=end\n",
        encoding="utf-8")
    result = tables.build_tables(tmp_path, ["file.rb"])
    names = {r.get("table") for r in result["tables"]}
    assert "ghost_table" not in names


def test_ruby_line_comments_still_blank_beside_the_new_block_form(tmp_path):
    """The =begin/=end pair in _LANG_BLANK_CONFIG["rb"] must never disturb
    the entry's "#" line-comment handling: both live in the SAME dict, and
    the fixture proves the "#" half still blanks rather than trusting the
    dict's construction. Revert-red: an entry whose =begin/=end pair
    replaced line_comments instead of sitting beside it would leave this
    "#"-commented line unblanked."""
    (tmp_path / "file.rb").write_text(
        "# CREATE TABLE ghost_table (id INT);\n", encoding="utf-8")
    result = tables.build_tables(tmp_path, ["file.rb"])
    names = {r.get("table") for r in result["tables"]}
    assert "ghost_table" not in names


def test_a_csharp_commented_create_table_mints_no_table_fact(tmp_path):
    """.cs's `/* */` half: the parametrized fixture above covers "//", and
    this pins the other delimiter, as C's own `/* */` test does.
    Revert-red: delete .cs's own entry from the grammarless map and this
    table reappears."""
    (tmp_path / "file.cs").write_text(
        "/* CREATE TABLE ghost_table (id INT); */\n", encoding="utf-8")
    result = tables.build_tables(tmp_path, ["file.cs"])
    names = {r.get("table") for r in result["tables"]}
    assert "ghost_table" not in names


def test_rust_char_literal_spelling_a_quote_hides_no_trailing_comment(tmp_path):
    """`.rs` recognizes the char literal `'"'`, so the `"` inside it opens
    nothing and the comment sharing its line is blanked like any other.

    An unrecognized char literal would open a string: on an entry with
    comments and line-bounded strings only, it runs to the end of its line
    and `ghost_table` mints; without the char-literal spec, strings span
    newlines, so the `"` opens a string that runs to the next real `"` and
    carries both comments in as string content. Either way this pin goes
    red."""
    (tmp_path / "file.rs").write_text(
        'let q = \'"\'; // CREATE TABLE ghost_table (id INT);\n'
        "// CREATE TABLE also_ghost (id INT);\n"
        'let s = "x";\n',
        encoding="utf-8")
    result = tables.build_tables(tmp_path, ["file.rs"])
    names = {r.get("table") for r in result["tables"]}
    assert "ghost_table" not in names
    assert "also_ghost" not in names


def test_kotlin_raw_string_content_survives_and_is_not_read_as_comments(tmp_path):
    """Pins the raw-string form on the ".kt"/".kts" entries: Kotlin's raw string
    declared as a delimited form, read before the one-line string.

    WHAT THE FORM BUYS. Kotlin's `\"\"\"...\"\"\"`
    raw string is multiline and contains no escapes, and `//` inside it is
    STRING CONTENT, not a comment. Without the form, `\"\"\"` mis-scans as an
    empty `\"\"` plus a quote opening a one-line string that dies at the first
    newline; the `//` line inside is then treated as a REAL comment and blanked
    away. That is MASKING -- destroying text a matching pass needed to see.

    The engine already rules on this shape for C
    (test_a_real_create_table_inside_a_c_string_literal_still_mints_a_fact):
    SQL inside a string literal is real SQL and still mints. Kotlin's raw
    string is the same claim in a different delimiter.

    REVERT-RED: delete the raw-string form from the ".kt" entry's
    `preserve_delimited` in ambitgraph/langs.py and `real_in_raw` stops
    minting -- the raw string's own content is silently eaten as a comment."""
    (tmp_path / "file.kt").write_text(
        'val sql = """\n'
        "// CREATE TABLE real_in_raw (id INT);\n"
        '"""\n'
        "fun main() {}\n",
        encoding="utf-8")
    result = tables.build_tables(tmp_path, ["file.kt"])
    names = {r.get("table") for r in result["tables"]}
    # The `//` is INSIDE a raw string, so it is not a comment and its text is
    # real string content: the fact mints, exactly as it does for C.
    assert "real_in_raw" in names


def test_kotlin_nested_block_comments_are_read_as_one_comment(tmp_path):
    """Writes a Kotlin file whose nested comment hides three table
    declarations, builds the table facts over it, and asserts that none of
    the three minted while a real declaration after the comment did.

    Kotlin block comments NEST -- `/* outer /* inner */ still comment */` is
    ONE comment in the language -- and `.kt` opts in to
    `nested_block_comments`, so the blanker walks the comment by depth
    rather than stopping at the first closer. Without the opt-in everything
    from the inner `*/` onward is handed back as LIVE CODE and mints facts
    out of comment text, across as many lines as the real comment spans.

    WHY A NAME SITS FAR FROM THE INNER CLOSER: two names a few lines apart
    demonstrate only that the span is MULTI-LINE. The claim is that it is
    UNBOUNDED, so a third name is planted at the far end of a long comment;
    an implementation bounded to a handful of lines fails here instead of
    passing by accident.

    WHY `real_after` IS ASSERTED PRESENT: the three ghost assertions are all
    ABSENCE claims, and absence passes for the wrong reason -- a fixture
    that blanked the whole file, a build that returned no rows, or an
    extractor that stopped recognising the shape would satisfy all three
    while proving nothing about nesting. `real_after` is the presence
    witness that makes the absences mean what they say, and it stays green
    under a revert, which is how a reader tells a broken fix from a broken
    harness.

    Revert-red: turn the `.kt` opt-in off, or remove the depth arm, and all
    three ghosts mint again while the witness keeps passing."""
    (tmp_path / "file.kt").write_text(
        "/* outer /* inner */\n"
        "CREATE TABLE ghost_one (id INT);\n"
        "this text is still inside the real Kotlin comment\n"
        "CREATE TABLE ghost_two (id INT);\n"
        "filler inside the comment\n"
        "filler inside the comment\n"
        "filler inside the comment\n"
        "filler inside the comment\n"
        "CREATE TABLE ghost_far (id INT);\n"
        "*/\n"
        "CREATE TABLE real_after (id INT);\n",
        encoding="utf-8")
    result = tables.build_tables(tmp_path, ["file.kt"])
    names = {r.get("table") for r in result["tables"]}
    # The inner closer does not end the comment.
    assert "ghost_one" not in names
    # Nor does the span stop a few lines after it.
    assert "ghost_two" not in names
    # Nor anywhere before the OUTER closer, however far away it sits.
    assert "ghost_far" not in names
    # The presence witness: real code after the comment still mints, so the
    # three absences above are about nesting and not about a dead pipeline.
    assert "real_after" in names


def test_swift_nested_block_comments_are_read_as_one_comment(tmp_path):
    """Writes a Swift file whose nested comment hides three table
    declarations, builds the table facts over it, and asserts that none of
    the three minted while a real declaration after the comment did.

    THE SWIFT MIRROR of the Kotlin pin above -- same mechanism, same extent,
    and deliberately the same headline words, because a reader compares the
    names of sibling pins first.

    Swift block comments NEST -- `/* outer /* inner */ still comment */` is
    ONE comment in the language -- and the `swift` entry of the blanking
    table opts in to `nested_block_comments`, so the blanker walks the
    comment by depth rather than stopping at the first closer. Without the
    opt-in everything from the inner `*/` onward is handed back as LIVE CODE
    and mints facts out of comment text, across as many lines as the real
    comment spans.

    WHY A NAME SITS FAR FROM THE INNER CLOSER: two names a few lines apart
    show only that the span is multi-line. `ghost_far` sits at the far end
    of a long comment, so a reading bounded to a handful of lines fails here
    instead of passing by accident.

    WHY `real_after` IS ASSERTED PRESENT: the ghost assertions are all
    absence claims, and an absence also passes when the whole file was
    blanked or the build returned no rows. `real_after` is the presence
    witness, and it stays green with the opt-in off, which is how a reader
    tells a broken reading from a broken harness.

    THE FAR EDGE: after the comment's outer `*/`, comment recognition
    carries on as usual -- a later, separately commented declaration mints
    nothing either.

    NOT THE EXTRACTOR'S BEHAVIOUR. `extract_swift_symbols` and its producers
    skip block comments with a depth-aware walk of their own; no Swift
    symbol row is produced through `blank()`. This pin is about the generic
    scan and the readers that reach Swift through it, of which the table
    reader below is one.

    Revert-red: remove `nested_block_comments` from the `swift` entry and
    all three ghosts mint again while both witnesses keep passing."""
    (tmp_path / "file.swift").write_text(
        "/* outer /* inner */\n"
        "CREATE TABLE ghost_one (id INT);\n"
        "this text is still inside the real Swift comment\n"
        "CREATE TABLE ghost_two (id INT);\n"
        "filler inside the comment\n"
        "filler inside the comment\n"
        "filler inside the comment\n"
        "filler inside the comment\n"
        "CREATE TABLE ghost_far (id INT);\n"
        "*/\n"
        "CREATE TABLE real_after (id INT);\n"
        "/* CREATE TABLE later_ghost (id INT); */\n",
        encoding="utf-8")
    result = tables.build_tables(tmp_path, ["file.swift"])
    names = {r.get("table") for r in result["tables"]}
    # The inner closer does not end the comment.
    assert "ghost_one" not in names
    # Nor does the span stop a few lines after it.
    assert "ghost_two" not in names
    # Nor anywhere before the OUTER closer, however far away it sits.
    assert "ghost_far" not in names
    # The presence witness: real code after the comment still mints, so the
    # three absences above are about nesting and not about a dead pipeline.
    assert "real_after" in names
    # And an ordinary comment after the nested one is still a comment.
    assert "later_ghost" not in names


def test_grammarless_blanking_never_shadows_a_known_languages_own_config(tmp_path, monkeypatch):
    """A basic regression guard: .sql already has a real symbol-grammar
    lang tag ("sql" in symbols._LANG_FOR_EXT), so blank_comments_only
    dispatches it through _LANG_BLANK_CONFIG's own "sql" entry and never
    even LOOKS AT _GRAMMARLESS_BLANK_CONFIG at all -- the `if lang is
    None:` gate this whole map sits behind, not key-namespace
    disjointness, is what protects a known language (the two tables' keys
    could not collide anyway: dotted extensions such as ".sql" against
    bare lang tags such as "sql").

    The test plants a deliberately broken, empty ".sql" entry in
    _GRAMMARLESS_BLANK_CONFIG (blank(**{}) blanks nothing at all -- pure
    passthrough). Revert-red: make blank_comments_only consult the
    grammarless map BEFORE or INSTEAD OF the known-lang dispatch for an
    extension that already has a real grammar, and the planted entry's
    rules apply and "ghost_table" stops being blanked -- so the `lang is
    None` gate, not a key-namespace theory, is what this guard depends
    on."""
    monkeypatch.setitem(sym._GRAMMARLESS_BLANK_CONFIG, ".sql", dict())
    (tmp_path / "file.sql").write_text(
        "-- CREATE TABLE ghost_table (id INT);\n"
        "CREATE TABLE real_table (id INT);\n", encoding="utf-8")
    result = tables.build_tables(tmp_path, ["file.sql"])
    names = {r.get("table") for r in result["tables"]}
    assert "ghost_table" not in names
    assert "real_table" in names


# ===========================================================================
# .css and .html: both grammarless and both in ENGINE_DEFAULT_INCLUDE_EXT,
# carrying the identical hazard as the code languages above, closed the
# same way.
# ===========================================================================


def test_a_block_commented_create_table_in_css_mints_no_table_fact(tmp_path):
    """Without its _GRAMMARLESS_BLANK_CONFIG entry, a `/* CREATE TABLE
    ... */` comment in .css would pass through unblanked and mint a real
    fact. Revert-red: delete .css's own entry and this table reappears."""
    (tmp_path / "file.css").write_text(
        "/* CREATE TABLE ghost_table (id INT); */\n", encoding="utf-8")
    result = tables.build_tables(tmp_path, ["file.css"])
    names = {r.get("table") for r in result["tables"]}
    assert "ghost_table" not in names


def test_a_create_table_inside_a_css_string_still_mints_a_fact(tmp_path):
    """The mirror check every entry with preserve_strings needs: CSS
    quotes ARE meaningfully paired (url() arguments, content: values,
    attribute selectors) so .css's entry preserves them, unlike .html's.
    Revert-red: drop preserve_strings from .css's entry (or route it
    through the full-blank `strings=` mode) and this table stops being
    found."""
    (tmp_path / "file.css").write_text(
        '.card::before { content: "CREATE TABLE real_table (id INT);"; }\n',
        encoding="utf-8")
    result = tables.build_tables(tmp_path, ["file.css"])
    names = {r.get("table") for r in result["tables"]}
    assert "real_table" in names


def test_a_create_table_as_plain_css_text_still_mints_a_fact(tmp_path):
    """The un-commented, non-string case, the same shape every other
    language's own plain-text mirror already exercises. Revert-red:
    over-blank the whole file and this table disappears."""
    (tmp_path / "file.css").write_text(
        "/* setup */\nCREATE TABLE real_table (id INT);\n", encoding="utf-8")
    result = tables.build_tables(tmp_path, ["file.css"])
    names = {r.get("table") for r in result["tables"]}
    assert "real_table" in names


def test_an_html_commented_create_table_mints_no_table_fact(tmp_path):
    """Without its _GRAMMARLESS_BLANK_CONFIG entry, a `<!-- CREATE TABLE
    ... -->` comment in .html would pass through unblanked and mint a real
    fact. Revert-red: delete .html's own entry and this table reappears."""
    (tmp_path / "file.html").write_text(
        "<!-- CREATE TABLE ghost_table (id INT); -->\n", encoding="utf-8")
    result = tables.build_tables(tmp_path, ["file.html"])
    names = {r.get("table") for r in result["tables"]}
    assert "ghost_table" not in names


def test_a_create_table_as_plain_html_text_still_mints_a_fact(tmp_path):
    """The un-commented, non-string mirror for HTML, the same shape every
    other language's own plain-text mirror exercises. Revert-red:
    over-blank the whole file and this table disappears."""
    (tmp_path / "file.html").write_text(
        "<!-- setup -->\nCREATE TABLE real_table (id INT);\n",
        encoding="utf-8")
    result = tables.build_tables(tmp_path, ["file.html"])
    names = {r.get("table") for r in result["tables"]}
    assert "real_table" in names


def test_html_carries_no_preserve_strings_so_prose_apostrophes_cannot_hide_a_comment(
        tmp_path):
    """THE REASONING BEHIND .html's entry, proven rather than only
    asserted in its own comment: if .html's entry preserved `'` the way
    every code-language entry does, an apostrophe in ordinary prose would
    open a fake "string" that hunts for the next `'` on the same line --
    and this fixture's own prose (a "don't" on the SAME LINE as a real
    HTML comment hiding a CREATE TABLE) is exactly the shape that would
    trigger it: the opening apostrophe in "don't" would swallow everything
    up to the next `'` (there is none on this line, so blank()'s own
    newline boundary would end the "string" at end-of-line without ever
    reaching the real `<!--` at all -- BUT a false preserve would have
    left the comment's own `<!--`/`-->` markers unrecognized as comment
    syntax inside the "preserved" span, so the CREATE TABLE they wrap
    would NOT be blanked, minting a fact). Revert-red: add `'` (or `"`) to
    .html's preserve_strings and this test starts minting "ghost_table"
    instead of correctly blanking it."""
    (tmp_path / "file.html").write_text(
        "<p>Don't miss this: <!-- CREATE TABLE ghost_table (id INT); --></p>\n",
        encoding="utf-8")
    result = tables.build_tables(tmp_path, ["file.html"])
    names = {r.get("table") for r in result["tables"]}
    assert "ghost_table" not in names


# ===========================================================================
# GO'S RAW STRING AT THE SEAM -- the path the defect actually harms.
#
# The capability's own pins live in test_symbols_blank_go_raw_string.py and
# test_symbols_blank_strict_unterminated.py, and they exercise blank() with
# explicit configs, which is right for pinning a MECHANISM. THESE TWO PIN THE
# PRODUCTION SEAM: a real .go file on disk, through tables.build_tables, to a
# minted table name -- because that is the path along which a swallowed
# comment becomes a FACT in the map.
#
# A mechanism pin and a seam pin are not redundant. The mechanism pin stays
# green if the shipped config is correct and the seam stops consulting it;
# the seam pin stays green if the seam is wired correctly and the mechanism
# is wrong. Only both together say the harm is closed.
# ===========================================================================


def test_go_raw_string_ending_in_backslash_does_not_swallow_the_next_comment(
        tmp_path):
    """THE GHOST, AT THE SEAM. `C:\\` is a complete Go raw string: the
    backslash is literal and the backtick after it closes the literal. A
    backtick form in an escape-AWARE preserve_strings scan would consume
    that closing backtick as an escaped character, run the span on to the
    NEXT backtick two lines down, and never examine the comment in between
    -- its CREATE TABLE minting a table no line of this program declares.

    Revert-red: move "`" into a preserve_strings list on .go's entry (or
    drop its preserve_delimited entry) and this test mints
    "ghost_after_raw"."""
    (tmp_path / "paths.go").write_text(
        "package main\n\n"
        "var winPath = `C:\\`\n"
        "// CREATE TABLE ghost_after_raw (id INT);\n"
        "var closer = `x`\n",
        encoding="utf-8", newline="\n")
    result = tables.build_tables(tmp_path, ["paths.go"])
    names = {r.get("table") for r in result["tables"]}
    assert "ghost_after_raw" not in names


def test_go_raw_string_CONTENT_still_mints_at_the_seam(tmp_path):
    """THE OTHER DIRECTION, AND IT IS THE ONE AN OVER-BROAD FIX BREAKS.
    Blanking Go raw strings wholesale would satisfy the ghost pin above and
    silently delete every schema a Go program genuinely writes inside one --
    which is why the capability uses preserve_delimited (verbatim) and not
    delimited (blanked). Without this test the ghost pin alone would call
    that regression a success."""
    (tmp_path / "schema.go").write_text(
        "package main\n\n"
        "const schema = `\n"
        "CREATE TABLE real_in_go_raw (id INT);\n"
        "`\n"
        "func main() {}\n",
        encoding="utf-8", newline="\n")
    result = tables.build_tables(tmp_path, ["schema.go"])
    names = {r.get("table") for r in result["tables"]}
    assert "real_in_go_raw" in names


def test_an_unterminated_go_raw_string_does_not_mint_the_rest_of_the_file(
        tmp_path):
    """THE STRICTNESS AXIS AT THE SEAM. Without strictness, one stray
    backtick makes the entire remainder of the file string content --
    every comment below it swallowed unexamined -- so a single typo could
    mint every SQL-shaped comment in a file.

    Revert-red: set strict_unterminated to False on .go's raw-string spec
    and this test mints "ghost_after_unterminated"."""
    (tmp_path / "stray.go").write_text(
        "package main\n\n"
        "var stray = `never closed\n"
        "// CREATE TABLE ghost_after_unterminated (id INT);\n"
        "func After() {}\n",
        encoding="utf-8", newline="\n")
    result = tables.build_tables(tmp_path, ["stray.go"])
    names = {r.get("table") for r in result["tables"]}
    assert "ghost_after_unterminated" not in names


def test_an_ordinary_go_comment_still_blanks_at_the_seam(tmp_path):
    """THE CONTROL, and it is load-bearing rather than decorative: every
    assertion above is a table name being ABSENT, and a seam that minted
    nothing at all would satisfy all three while measuring nothing. This is
    the case that must mint nothing FOR THE RIGHT REASON, paired with the
    positive case above that must mint."""
    (tmp_path / "plain.go").write_text(
        "package main\n\n"
        "// CREATE TABLE control_ghost (id INT);\n"
        "func main() {}\n",
        encoding="utf-8", newline="\n")
    result = tables.build_tables(tmp_path, ["plain.go"])
    names = {r.get("table") for r in result["tables"]}
    assert "control_ghost" not in names
