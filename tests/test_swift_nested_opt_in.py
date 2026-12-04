'''Tests for Swift's nested_block_comments opt-in.

Swift block comments nest: `/* outer /* inner */ still comment */` is one
comment in the language. The `swift` entry of the blanking table opts in to
`nested_block_comments`, so every view the engine reads Swift through -- the
code view (`blank_for_ext`), the comments-only view (`blank_comments_only`)
and the gate-matching view (`blank_for_gate_matching`) -- walks a comment by
depth instead of ending it at the first closer.

SIX OF THESE EIGHT ARE RED WITHOUT THE OPT-IN and green with it; each
docstring says what makes it red. The other two are green in both
directions by design. They are sentinels against a wrong implementation:
one that changed how a comment marker inside a string is read, and one that
made depth counting the default for languages whose comments do not nest.

Every expected string below is built by a walk written in this file, never
by calling the blanker, so a comparison is not circular against the code
under test.

DELIMITED WITH TRIPLED SINGLE QUOTES ON PURPOSE: a fixture below spells
Swift's multi-line string marker, and prose about a marker must not sit
inside a string bounded by it.
'''
from ambitgraph import symbols as sym


def _blanked(text, start, end):
    """Return `text` with every character in [start, end) replaced by a
    space and newlines kept: the shape the blanker gives a comment span.

    @param text: the source text (str)
    @param start: index of the span's first character (int)
    @param end: index one past the span's last character (int)
    @return: the text, same length and same newlines (str)
    """
    middle = "".join(ch if ch == "\n" else " " for ch in text[start:end])
    return text[:start] + middle + text[end:]


def _outer_comment_end(text, start):
    """Return the index one past the closer that ends the comment opening at
    `start`, counting depth.

    @param text: the source text (str)
    @param start: index of the comment's opening marker (int)
    @return: one past the outer closer, or len(text) when it never closes (int)
    """
    depth = 0
    index = start
    while index < len(text):
        if text.startswith("/*", index):
            depth += 1
            index += 2
        elif text.startswith("*/", index):
            depth -= 1
            index += 2
            if depth == 0:
                return index
        else:
            index += 1
    return len(text)


def _every_view(text):
    """Return every view the engine reads a Swift file through: the code view, the
    comments-only view, and the gate-matching view the file plane classifies with.

    @param text: Swift source (str)
    @return: (view name, blanked text) for each of the three views (list)
    """
    return [("code view", sym.blank_for_ext(".swift", text)),
            ("comments-only view", sym.blank_comments_only(".swift", text)),
            ("gate-matching view", sym.blank_for_gate_matching(".swift", text))]


# One two-level nested comment between two real imports. It holds no string,
# so both views owe the same text: the whole comment blank, the imports kept.
NESTED = (
    "import Before\n"
    "/* outer /* inner */\n"
    "import Ghost\n"
    "still inside the real comment\n"
    "*/\n"
    "import After\n"
)


def test_the_swift_code_view_reads_a_nested_comment_as_one_comment():
    """Blanks a Swift file through the code view and asserts the nested
    comment is blank to its OUTER closer: the import written inside it is
    gone and the imports on either side of it are kept.

    WHY THE TWO REAL IMPORTS ARE ASSERTED: "Ghost is absent" also passes when
    the whole file came back blank. `import Before` and `import After` are
    the presence witnesses, and they stay present with the opt-in off.

    Red without the opt-in: the blanker ends the comment at the inner `*/`
    and hands `import Ghost` back as code.
    """
    start = NESTED.index("/*")
    expected = _blanked(NESTED, start, _outer_comment_end(NESTED, start))
    view = sym.blank_for_ext(".swift", NESTED)
    assert view == expected
    assert "Ghost" not in view
    assert "import Before" in view
    assert "import After" in view


def test_the_swift_comments_only_view_reads_a_nested_comment_as_one_comment():
    """The same file through the comments-only view, which the table reader
    and every string-reading consumer use: the nested comment is blank to
    its outer closer there too.

    Red without the opt-in: the same first-closer reading, on the other view.
    The two views are pinned apart because each builds its own argument set
    for the blanker, and a flag that reached one of them only would pass
    either test alone.
    """
    start = NESTED.index("/*")
    expected = _blanked(NESTED, start, _outer_comment_end(NESTED, start))
    view = sym.blank_comments_only(".swift", NESTED)
    assert view == expected
    assert "Ghost" not in view
    assert "import Before" in view
    assert "import After" in view


def test_the_swift_gate_matching_view_reads_a_nested_comment_as_one_comment():
    """The same file through the gate-matching view, which the file plane reads when
    it classifies each file: the nested comment is blank to its outer closer there too.

    WHY A THIRD VIEW IS PINNED: this view builds its own argument set from the same
    table entry, so the flag has to reach it by its own path. It is also the one the
    symbols artifact reads Swift through, so a comment's tail read as code there would
    reach a file row and not only an edge.

    Red without the opt-in: the first-closer reading again, on the third view.
    """
    start = NESTED.index("/*")
    expected = _blanked(NESTED, start, _outer_comment_end(NESTED, start))
    view = sym.blank_for_gate_matching(".swift", NESTED)
    assert view == expected
    assert "Ghost" not in view
    assert "import Before" in view
    assert "import After" in view


def test_swift_nesting_counts_depth_past_two_levels():
    """A three-level comment is blank to its third closer in every view.

    WHY THREE LEVELS: a reading that only skips one inner pair agrees with a
    depth counter on every two-level comment. Here it would end the comment
    at the second closer and hand `ghostB` back as code.

    Red without the opt-in: the comment ends at the first closer and both
    `ghostA` and `ghostB` are code.
    """
    text = "/* one /* two /* three */ ghostA */ ghostB */\nlet real = 1\n"
    expected = _blanked(text, 0, _outer_comment_end(text, 0))
    assert "ghost" not in expected
    for name, view in _every_view(text):
        assert view == expected, name
        assert "let real = 1" in view, name


def test_an_unterminated_swift_nest_is_blank_to_the_end_of_the_text():
    """A nested comment whose outer closer never comes is blank from its
    opener to the end of the text, in every view: the tail of a file that
    cannot compile yields nothing.

    WHY `import Before` IS ASSERTED: it sits above the opener, so it must
    survive; without it "everything after is blank" could not be told from
    "everything is blank".

    Red without the opt-in: the comment ends at the inner `*/`, so the rest
    of that line and `import Ghost` below it are code.
    """
    text = "import Before\n/* outer /* inner */ ghost\nimport Ghost\n"
    start = text.index("/*")
    assert _outer_comment_end(text, start) == len(text)
    expected = _blanked(text, start, len(text))
    for name, view in _every_view(text):
        assert view == expected, name
        assert "import Before" in view, name
        assert "Ghost" not in view, name


def test_a_quote_inside_a_nested_swift_comment_opens_no_string():
    """A quote written inside a nested comment is comment text: every view
    returns the whole comment blank and keeps the import after it.

    Red without the opt-in, on the two views that keep a string's text (the
    comments-only view and the gate-matching view): the comment ends at the
    inner `*/`, the quote after it then opens a string, and those views
    hand that string back. The code view happens to agree in both
    directions, because it blanks the stray string as well; it is asserted
    anyway so all three views stay pinned to one expected text.
    """
    text = '/* outer /* " */ " */\nimport Real\n'
    expected = _blanked(text, 0, _outer_comment_end(text, 0))
    for name, view in _every_view(text):
        assert view == expected, name
        assert "import Real" in view, name


def test_a_comment_opener_inside_a_swift_string_opens_no_comment():
    """A `/*` inside each of Swift's three string forms -- a one-line string,
    a multi-line string and a raw string -- opens no comment in any view:
    the import written after each string is still there.

    A SENTINEL, GREEN WITH AND WITHOUT THE OPT-IN. Each opener here is never
    closed, so a blanker that started reading comment markers inside strings
    would treat it as an unterminated nest and blank the rest of the file,
    and every witness below would vanish. Nothing about the opt-in should
    change the order in which the string branches and the comment branch run.
    """
    text = (
        'let a = "/* not a comment"\n'
        'import RealOne\n'
        'let b = """\n'
        '/* still text\n'
        '"""\n'
        'import RealTwo\n'
        'let c = #"/* raw text"#\n'
        'import RealThree\n'
    )
    for name, view in _every_view(text):
        assert len(view) == len(text), name
        for witness in ("import RealOne", "import RealTwo", "import RealThree"):
            assert witness in view, (name, witness)


def test_the_entries_whose_block_comments_nest_are_exactly_these():
    """The entries that ask the blanker to count block-comment depth are
    written out here, so the flag cannot reach one more entry quietly: a
    language whose comments do not nest would lose the code after a comment
    that merely mentions an opener.

    Red without the opt-in: `swift` is missing from the list."""
    from ambitgraph import langs
    carriers = sorted(
        f"{table_name}[{key!r}]"
        for table_name in ("_LANG_BLANK_CONFIG", "_GRAMMARLESS_BLANK_CONFIG",
                           "_LANG_INTERIOR_BLANK_CONFIG")
        for key, entry in getattr(langs, table_name).items()
        if entry.get("nested_block_comments", False))
    assert carriers == ["_GRAMMARLESS_BLANK_CONFIG['.kt']",
                        "_GRAMMARLESS_BLANK_CONFIG['.kts']",
                        "_LANG_BLANK_CONFIG['rs']",
                        "_LANG_BLANK_CONFIG['swift']"]


def test_languages_whose_block_comments_do_not_nest_keep_the_first_closer():
    """C and Go declare the same `/* */` pair and their comments do not
    nest: the code view of each still ends a comment at its first closer.

    A SENTINEL, GREEN WITH AND WITHOUT THE OPT-IN: the flag belongs to the
    `swift` entry alone. It reddens only if depth counting is ever made the
    blanker's default, which is the simpler thing to write and wrong for
    every language on this list.
    """
    text = "/* a /* b */ live(); */\n"
    first_closer_end = text.index("*/") + len("*/")
    expected = _blanked(text, 0, first_closer_end)
    assert "live();" in expected
    for ext in (".c", ".go"):
        assert sym.blank_for_ext(ext, text) == expected, ext
