"""The Functions heading on a Library file page, pinned against the rows it counts.

A Functions section opens with one line of figures. Three of them say how the rows
are reached from other files, and each counts what the rows' own entries say:

  "Called from other files N"      rows whose entry prints a caller line, or a
                                   same-name group's caller count
  "Not called from other files N"  rows whose entry says no other file's call to them
                                   was recorded; on a test file, the rows whose entry
                                   prints no caller sentence, because the note above
                                   the sections says once that the test runner calls
                                   them and no other file's call is expected
  "Calls not traced N"             every other row: a kind its language does not trace,
                                   a name its lane holds back, a name too short to
                                   trace, a later row of a same-name group (its calls
                                   are counted at the group's first row), or a name
                                   other files of its language define too, with no
                                   caller linked to this one. Printed only when N is
                                   not zero.

So the heading never says more than its rows, and the three figures always sum to
the section's own total.

Every test runs the shipped library.js in node over the payload build_data writes for
a real scan, through the harness of test_next_library_functions.py, and reads the
figures line the page drew. The class test reads each row's own sentences off the
same rendered page, so it checks the heading against what the rows say rather than
against the payload fields the heading is computed from.
"""
import html as _html
import re

import pytest

from ambitgraph.omniscient_next import build_data

# the real scan, payload and node harness, shared with the file page's own tests
# (tests/test_next_library_functions.py); the three fixtures are imported by name so
# pytest resolves them in this module too
from test_next_library_functions import (  # noqa: F401
    _fn_entry, _node, _render, _strip_tags, floor_out, floor_repo, payload)
# the scan helper and the files a lane holds back by name (tests/test_function_floor.py)
from test_function_floor import _UNTRACED_FILES, _scan_files

# a Go package of two files: a function called from the other file of its package,
# and a method beside it, whose calls this scan does not trace because no Go call
# site names a receiver's type
_GO_FILES = {
    "go.mod": "module example.test/reach\n\ngo 1.21\n",
    "auth.go": (
        "package gin\n"
        "\n"
        "type authPairs []string\n"
        "\n"
        "func (a authPairs) searchCredential(value string) string {\n"
        "\treturn value\n"
        "}\n"
        "\n"
        "func BasicAuthForRealm(realm string) string {\n"
        "\treturn realm\n"
        "}\n"
    ),
    "gin.go": (
        "package gin\n"
        "\n"
        "func useAuth() string {\n"
        "\treturn BasicAuthForRealm(\"x\")\n"
        "}\n"
    ),
}

# the three reach figures, in the order the page draws them
_CALLED = "Called from other files"
_NOT_CALLED = "Not called from other files"
_NOT_TRACED = "Calls not traced"

# the figures line drawn right after the Functions section's own heading
_FUNCTIONS_FIGURES = re.compile(
    r'data-lb="sec\|kind:functions".*?</div><div class="lb-sub">(.*?)</div>', re.S)

# one reach figure inside that line: its label and its number, and nothing else
_REACH_FIGURE = re.compile(r"^(%s|%s|%s) (\d+)$" % (_CALLED, _NOT_CALLED, _NOT_TRACED))

# the whole line's markup when each figure is drawn in its own unbreakable span:
# span pieces joined by " · ", and no tag inside a piece
_WHOLE_FIGURES = re.compile(
    r'<span class="lb-fig">[^<]*</span>( · <span class="lb-fig">[^<]*</span>)*')

# any other figure on the line that speaks of calls, which no reach label above reads
_SPEAKS_OF_CALLS = re.compile(r"(?i)\bcall|\btraced\b")

# the section's own total, from the line's first figure, "Documented K of N"
_SECTION_TOTAL = re.compile(r"^Documented \d+ of (\d+)$")

# one caller-sentence block of a function entry. The entry's signature and its own
# words sit outside these blocks, so plain words quoted in a docstring are not read
# here; markup quoted in a docstring is the one exception, since the entry reader
# hands its text back unescaped
_CALLER_BLOCK = re.compile(r'<div class="lb-fn-callers">(.*?)</div>', re.S)

# what a row's own entry says about its callers, by the sentences the page prints:
# a caller line or a same-name group's caller sentence; a recorded zero from other
# files; or one of the sentences for a row whose calls were not traced to it
_SAYS_CALLED = ("Called from ", "which this file defines")
_SAYS_ZERO = ("No other file's call to it was recorded", "No call to it was recorded")
_SAYS_NOT_TRACED = ("are not traced, so no callers are listed",
                    "This scan does not trace calls to a",
                    "the scan holds it back",
                    "Same name as line",
                    "so a call by that name alone is not linked")


@pytest.fixture
def languages_payload(tmp_path, no_git):
    """The real payload for one scan holding the Go package above and the files whose
    rows a lane holds back by name (a C++ class member, a Ruby core name)."""
    return build_data(str(_scan_files(tmp_path, {**_UNTRACED_FILES, **_GO_FILES})))


def _functions_rows(data, uid):
    """The rows of one file's Functions section: its rows of a callable kind, in the
    vocabulary the payload itself declares."""
    callable_kinds = set(data["kinds"]["callable"])
    return [row for row in _node(data, uid)["fns"] if row["kind"] in callable_kinds]


def _raw_figures_in(rendered):
    """The Functions figures line of one rendered file page as markup, its tags kept,
    or None when the page draws no Functions section."""
    match = _FUNCTIONS_FIGURES.search(rendered)
    return match.group(1) if match else None


def _figures_in(rendered):
    """The Functions figures line of one rendered file page, as a reader reads it: its
    tags removed, each one replaced by nothing, and its characters unescaped."""
    raw = _raw_figures_in(rendered)
    return _html.unescape(re.sub(r"<[^>]+>", "", raw)) if raw is not None else None


def _figures_on_page(data, uid):
    """The Functions figures line on that file's page."""
    return _figures_in(_render(data, [("openFile", uid)]))


def _reach_drawn(figures):
    """The reach figures one drawn line holds, as {label: number}; a figure the line
    does not draw is absent, never zero. A reach label drawn twice, or any other
    figure on the line that speaks of calls, fails the calling test: either one is a
    figure this reading would otherwise drop without a word."""
    drawn = {}
    for part in figures.split(" · "):
        match = _REACH_FIGURE.match(part)
        if match:
            assert match.group(1) not in drawn, (
                "%r draws %r twice" % (figures, match.group(1)))
            drawn[match.group(1)] = int(match.group(2))
        else:
            assert not _SPEAKS_OF_CALLS.search(part), (
                "%r holds a figure about calls that no reach label reads: %r"
                % (figures, part))
    return drawn


def _section_total(figures):
    """The section's own total as the drawn line states it, in "Documented K of N"."""
    match = _SECTION_TOTAL.match(figures.split(" · ")[0])
    assert match, "%r does not open with its documented figure" % figures
    return int(match.group(1))


def _reach_expected(called, not_called, not_traced):
    """The reach figures a heading must draw for those three counts: the first two
    always, the third only when it is not zero."""
    expected = {_CALLED: called, _NOT_CALLED: not_called}
    if not_traced:
        expected[_NOT_TRACED] = not_traced
    return expected


def _reach_from_payload(rows):
    """The reach figures the rows' payload states call for: an empty caller list
    counts as not called from other files only where the name is the file's alone."""
    called = sum(1 for row in rows if row.get("callers"))
    not_called = sum(1 for row in rows if "callers" in row and not row["callers"]
                     and not row.get("ambiguous_definers"))
    return _reach_expected(called, not_called, len(rows) - called - not_called)


def _caller_sentences(entry_markup):
    """The visible text of one function entry's caller-sentence blocks, joined. A block
    that holds only a control (the Diagram, Structure or Design link opens with its own
    control span) says nothing about callers and is skipped."""
    return " ".join(_strip_tags(block) for block in _CALLER_BLOCK.findall(entry_markup)
                    if not block.lstrip().startswith('<span class="lb-fn-more'))


def _what_the_row_says(sentences, test_note_drawn):
    """Which reach figure one row's caller sentences belong to: "called", "zero" or
    "not traced", or None when they say none of these. A caller line decides first:
    a row naming a caller is "called" even when it also says its name is defined in
    other files, as a row with an import-linked caller does. A row on a test file
    whose entry prints no caller sentence is covered by the note above the sections."""
    if any(words in sentences for words in _SAYS_CALLED):
        return "called"
    if any(words in sentences for words in _SAYS_ZERO):
        return "zero"
    if any(words in sentences for words in _SAYS_NOT_TRACED):
        return "not traced"
    return "zero" if test_note_drawn and not sentences.strip() else None


def test_a_go_method_the_scan_does_not_trace_is_counted_under_calls_not_traced(
        languages_payload):
    """auth.go holds one function called from gin.go and one method. The method's
    own row says its calls are not traced, so the heading counts it there and
    "Not called from other files" stays at the measured zero."""
    rows = {row["name"]: row for row in _functions_rows(languages_payload, "auth.go")}
    assert rows["searchCredential"].get("untraced") == "kind", (
        "premise: the Go method is untraced by kind: %r" % rows["searchCredential"])
    assert rows["BasicAuthForRealm"].get("callers"), (
        "premise: gin.go's call reaches BasicAuthForRealm: %r" % rows["BasicAuthForRealm"])
    assert _figures_on_page(languages_payload, "auth.go") == (
        "Documented 0 of 2 · Called from other files 1 · Not called from other files 0 · "
        "Calls not traced 1 · function 1, method 1")


@pytest.mark.parametrize("which, uid, state", [
    ("payload", "pkg/model.py", "untraced"),            # a Python method
    ("payload", "web/widget.js", "untraced"),           # a JavaScript method
    ("payload", "pkg/short.py", "short_name_min"),      # a name too short to trace
    ("payload", "pkg/redef.py", "same_name_of"),        # the later row of a called group
    ("languages_payload", "shape.cc", "untraced"),      # a C++ class member held by name
    ("languages_payload", "store.rb", "untraced"),      # a Ruby core name held by name
])
def test_a_row_whose_calls_were_not_traced_is_never_counted_as_not_called(
        request, which, uid, state):
    """Each state a row can carry instead of a caller list is counted under "Calls
    not traced": the drawn reach figures equal what the rows' payload states call
    for, read from the payload fields the class test below does not consult."""
    data = request.getfixturevalue(which)
    rows = _functions_rows(data, uid)
    assert any(state in row for row in rows), (
        "premise: %s holds no Functions row carrying %r" % (uid, state))
    figures = _figures_on_page(data, uid)
    assert figures is not None, "%s's page draws no Functions figures" % uid
    assert _reach_drawn(figures) == _reach_from_payload(rows), (
        "%s: the page drew %r; its rows call for %r"
        % (uid, figures, _reach_from_payload(rows)))


def test_a_name_other_files_define_with_no_linked_caller_is_counted_under_calls_not_traced(
        payload):
    """pkg/two.py defines twin, which pkg/one.py defines too, and pkg/three.py's call
    reaches one.py's through its import. two.py's row carries an empty caller list,
    but its entry says only that a call by that name alone is not linked, and no
    zero, so the heading counts it under "Calls not traced"."""
    (twin,) = _functions_rows(payload, "pkg/two.py")
    assert twin["callers"] == [] and twin.get("ambiguous_definers") == 2, (
        "premise: two.py's twin is defined in 2 files with no linked caller: %r" % twin)
    assert _figures_on_page(payload, "pkg/two.py") == (
        "Documented 0 of 1 · Called from other files 0 · Not called from other files 0 · "
        "Calls not traced 1")


def test_a_function_used_only_inside_its_own_file_is_counted_as_not_called_from_other_files(
        payload):
    """pkg/internal.py's worker is used twice inside its own file and from no other.
    Its entry says both, so the heading counts it as not called from other files,
    which is what the row says, and never as not called at all."""
    rows = {row["name"]: row for row in _functions_rows(payload, "pkg/internal.py")}
    assert rows["worker"]["callers"] == [] and rows["worker"]["inside"]["sites"] == 2, (
        "premise: worker is used twice inside its file and from no other: %r" % rows["worker"])
    rendered = _render(payload, [("openFile", "pkg/internal.py")])
    entry = _strip_tags(_fn_entry(rendered, rows["worker"]["line"]))
    assert "Used 2 times inside this file" in entry, entry
    assert "No other file's call to it was recorded" in entry, entry
    assert _figures_in(rendered) == (
        "Documented 0 of 2 · Called from other files 0 · Not called from other files 2")


def test_a_test_files_functions_are_counted_as_not_called_from_other_files(payload):
    """A file named test_thing.py is a test file: the note above its sections says the test
    runner calls its functions and no other file's call is expected. The heading
    counts them as not called from other files, which agrees with that note."""
    node = _node(payload, "tests/test_thing.py")
    rows = _functions_rows(payload, "tests/test_thing.py")
    assert node.get("test_note") and [row.get("callers") for row in rows] == [[], []], (
        "premise: a test file of two functions, each with an empty caller list: %r" % rows)
    assert _figures_on_page(payload, "tests/test_thing.py") == (
        "Documented 0 of 2 · Called from other files 0 · Not called from other files 2")


def test_every_functions_heading_says_no_more_than_its_rows(payload, languages_payload):
    """On every file page of both scans that draws reach figures, the drawn figures
    equal, exactly, the number of rows whose own rendered entry says each thing, read
    off the same page, each row counted once by the precedence _what_the_row_says
    states; no reach label is drawn twice and no other figure speaks of calls; and
    the drawn figures sum to the total the same line states in "Documented K of N".
    A file whose calls are not read at all (it carries fn_note) is left out: its
    heading draws no reach figures."""
    checked = []
    for data in (payload, languages_payload):
        for node in data["nodes"]:
            rows = _functions_rows(data, node["id"])
            if not rows or node.get("fn_note"):
                continue
            rendered = _render(data, [("openFile", node["id"])])
            figures = _figures_in(rendered)
            assert figures is not None, "%s draws no Functions figures" % node["id"]
            said = {"called": 0, "zero": 0, "not traced": 0}
            for row in rows:
                sentences = _caller_sentences(_fn_entry(rendered, row["line"]))
                says = _what_the_row_says(sentences, bool(node.get("test_note")))
                # a row this test cannot classify is unchecked, and an unchecked row fails it
                assert says, "%s line %s: its caller sentences match no figure: %r" % (
                    node["id"], row["line"], sentences[:200])
                said[says] += 1
            drawn = _reach_drawn(figures)
            assert drawn == _reach_expected(said["called"], said["zero"], said["not traced"]), (
                "%s: the page drew %r; its rows' own entries say %r"
                % (node["id"], figures, said))
            assert sum(drawn.values()) == _section_total(figures), (
                "%s: the drawn reach figures %r do not sum to the total its line states: %r"
                % (node["id"], drawn, figures))
            checked.append(node["id"])
    # the files that carry each state are among those checked, so this test can
    # never pass on a corpus that lost them
    for uid in ("auth.go", "pkg/model.py", "web/widget.js", "pkg/short.py",
                "pkg/redef.py", "pkg/two.py", "pkg/internal.py", "shape.cc", "store.rb",
                "pkg/util.py", "tests/test_thing.py"):
        assert uid in checked, "%s was not checked; checked: %r" % (uid, checked)


def test_every_figure_on_a_functions_line_is_drawn_whole_so_it_never_wraps_apart(
        payload, languages_payload):
    """The figures line has a fixed width, so a long line wraps. Each figure is drawn
    in its own unbreakable span, joined to the next by " · ", so the line can break
    between figures but never between a label and its number; the line's text is
    unchanged by the spans. Checked on every file page of both scans that draws it."""
    checked = []
    for data in (payload, languages_payload):
        for node in data["nodes"]:
            if not _functions_rows(data, node["id"]):
                continue
            raw = _raw_figures_in(_render(data, [("openFile", node["id"])]))
            if raw is None:
                continue
            assert _WHOLE_FIGURES.fullmatch(raw), (
                "%s: the figures line is not drawn one unbreakable span per figure: %r"
                % (node["id"], raw))
            checked.append(node["id"])
    # the Go page whose kinds figure wrapped apart, and a page of three reach
    # figures, are among those checked, so this test can never pass on a corpus
    # that lost them
    for uid in ("auth.go", "pkg/redef_quiet.py"):
        assert uid in checked, "%s was not checked; checked: %r" % (uid, checked)


def test_a_heading_whose_every_row_was_traced_draws_no_third_figure(payload):
    """pkg/util.py's three functions were all looked for, so its heading draws two
    reach figures and nothing about calls not traced."""
    rows = _functions_rows(payload, "pkg/util.py")
    assert len(rows) == 3 and all("callers" in row for row in rows), (
        "premise: every row of pkg/util.py carries a caller list: %r" % rows)
    assert _figures_on_page(payload, "pkg/util.py") == (
        "Documented 1 of 3 · Called from other files 2 · Not called from other files 1")


def test_a_same_name_group_nobody_calls_counts_its_later_row_under_calls_not_traced(
        payload):
    """A stated limit. quietly is defined twice and called from nowhere: its first
    row carries the group's measured empty list and is counted as not called from
    other files; the later row carries only its pointer to the first, so it is
    counted under "Calls not traced", which says less than the group's answer and
    never more."""
    rows = _functions_rows(payload, "pkg/redef_quiet.py")
    assert [("callers" in row, "same_name_of" in row) for row in rows] == [
        (True, False), (False, True)], "premise: %r" % rows
    assert _figures_on_page(payload, "pkg/redef_quiet.py") == (
        "Documented 0 of 2 · Called from other files 0 · Not called from other files 1 · "
        "Calls not traced 1")
