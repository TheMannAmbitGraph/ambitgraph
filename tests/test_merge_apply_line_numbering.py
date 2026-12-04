"""apply_merge must cut a file into the same lines the planner numbered.

plan_merge numbers a file's lines the way Python's own parser counts them:
a line ends at LF, CR LF or a lone CR, and nowhere else. apply_merge
replaces a planned block by those numbers, so it has to see the same
lines -- also when a line above the block holds one of the eight
characters str.splitlines() breaks at and the parser does not. The patch
it returns has to name whole lines of the file for the same inputs.
"""
import pytest

from ambitgraph.merge import apply_merge, plan_merge


#: (name, code point) for every character str.splitlines() treats as a line
#: boundary that Python's own line numbering does not, built with chr() so
#: none appears raw in this file.
_SPLIT_ONLY_CHARS = (
    ("vertical tab", 0x0b), ("form feed", 0x0c), ("file separator", 0x1c),
    ("group separator", 0x1d), ("record separator", 0x1e),
    ("next line", 0x85), ("line separator", 0x2028),
    ("paragraph separator", 0x2029))

# the names alone, as the test ids
_SPLIT_ONLY_IDS = [name for name, _code_point in _SPLIT_ONLY_CHARS]


def _build_plan(tmp_path, extra_codepoint=None, line_end="\n"):
    """Write a two-member repo and run the real planner over it.
    Logic: pkg/a.py holds helper(), then -- when extra_codepoint is given
    -- one comment line carrying that character, then target(); pkg/b.py
    holds a byte-identical target() so the pair is a real duplicate
    cluster. plan_merge runs for real; nothing here hand-builds the plan.

    @param tmp_path: pytest's per-test temporary directory (Path)
    @param extra_codepoint: the code point to place above target, or None
        for the control with no extra line (int or None)
    @param line_end: the line ending every line written to pkg/a.py uses (str)
    @return: (repo, plan, a_text) -- the repo root, plan_merge's "ok" plan,
        and the exact text written to pkg/a.py (Path, dict, str)
    """
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)

    if extra_codepoint is None:
        extra_line = ""
    else:
        extra_line = "# note" + chr(extra_codepoint) + "tail\n"
    a_text = ("def helper():\n"
              "    return 1\n"
              "\n"
              + extra_line +
              "def target():\n"
              "    return 2\n")
    # the SAME split("\n") count plan_merge's own extractors number lines
    # with -- only used to disambiguate multiple matches, which never
    # happens here since each file names "target" once
    target_line = a_text.split("\n").index("def target():") + 1
    if line_end != "\n":
        a_text = a_text.replace("\n", line_end)
    # write_bytes, never write_text: text mode would translate "\n" to the
    # platform line separator and rewrite the very endings under test
    (repo / "pkg" / "a.py").write_bytes(a_text.encode("utf-8"))
    (repo / "pkg" / "b.py").write_bytes(b"def target():\n    return 2\n")

    cluster = {"id": "dupsplit", "size": 2, "medoid": "pkg/a.py::target",
               "mean_similarity": 1.0, "mean_drift": 0.0,
               "members": [
                   {"anchor": "pkg/a.py::target", "file": "pkg/a.py",
                    "line": target_line, "drift": 0.0},
                   {"anchor": "pkg/b.py::target", "file": "pkg/b.py",
                    "line": 1, "drift": 0.0}]}
    plan = plan_merge(cluster, repo)
    assert plan["ok"], plan.get("reason")
    return repo, plan, a_text


def _edit_for(plan, file):
    """The plan's own edit record for FILE.

    @param plan: an ok plan_merge result (dict)
    @param file: the member's repo-relative path (str)
    @return: that file's edit record, as apply_merge reads it (dict)
    """
    # the first edit naming this file; the fixture plans exactly one per file
    return next(edit for edit in plan["edits"] if edit["file"] == file)


def _expected_bytes(original_text, block_text, replacement):
    """The correct post-merge text, computed by content alone.
    Logic: substitutes the block's exact text, never an index into a line
    list, so the expectation cannot share a line-splitting mistake.

    @param original_text: the member file's text before apply_merge (str)
    @param block_text: the exact def+body text the plan replaces (str)
    @param replacement: the plan's edit "replacement" for this file (str)
    @return: the file's expected text after apply_merge (str)
    """
    # the planned block must be the ONE place this substitution applies
    assert original_text.count(block_text) == 1
    return original_text.replace(block_text, replacement + "\n")


def test_apply_merge_replaces_exactly_the_planned_block_in_a_plain_file(
        tmp_path):
    # the control: no character above target, so the plan-time and
    # apply-time line counts already agree.
    repo, plan, a_text = _build_plan(tmp_path)
    apply_merge(plan, repo)
    replacement = _edit_for(plan, "pkg/a.py")["replacement"]
    expected = _expected_bytes(
        a_text, "def target():\n    return 2\n", replacement)
    assert (repo / "pkg" / "a.py").read_bytes() == expected.encode("utf-8")


@pytest.mark.parametrize("name,codepoint", _SPLIT_ONLY_CHARS,
                         ids=_SPLIT_ONLY_IDS)
def test_apply_merge_replaces_exactly_the_planned_block_below_a_line_holding(
        tmp_path, name, codepoint):
    repo, plan, a_text = _build_plan(tmp_path, extra_codepoint=codepoint)
    apply_merge(plan, repo)
    written = (repo / "pkg" / "a.py").read_bytes()

    extra_line = "# note" + chr(codepoint) + "tail"
    # named first so a failure says WHICH thing moved, before the
    # byte-exact comparison below would only report a generic mismatch
    assert extra_line.encode("utf-8") in written, (
        f"the line above target ({name}) was itself corrupted by the "
        f"wrong split, not merely the block below it")
    assert b"def target():" not in written, (
        f"the planned def ({name}) is still in the file -- it was never "
        f"spliced out at all")

    replacement = _edit_for(plan, "pkg/a.py")["replacement"]
    expected = _expected_bytes(
        a_text, "def target():\n    return 2\n", replacement)
    assert written == expected.encode("utf-8"), (
        f"apply_merge wrote the wrong bytes for the line above target "
        f"holding {name} (U+{codepoint:04X})")


def test_apply_merge_leaves_untouched_crlf_lines_byte_identical(tmp_path):
    # no special character here: every line outside the planned block must
    # come back with its CR LF ending, byte for byte
    repo, plan, a_text = _build_plan(tmp_path, line_end="\r\n")
    apply_merge(plan, repo)
    replacement = _edit_for(plan, "pkg/a.py")["replacement"]
    expected = _expected_bytes(
        a_text, "def target():\r\n    return 2\r\n", replacement)
    assert (repo / "pkg" / "a.py").read_bytes() == expected.encode("utf-8")


def test_apply_merge_replaces_exactly_the_planned_block_in_a_file_of_carriage_return_line_ends(
        tmp_path):
    # no special character here either: every line outside the planned
    # block must come back with its lone-CR ending, byte for byte
    carriage_return = chr(0x0d)
    repo, plan, a_text = _build_plan(tmp_path, line_end=carriage_return)
    apply_merge(plan, repo)
    replacement = _edit_for(plan, "pkg/a.py")["replacement"]
    expected = _expected_bytes(
        a_text,
        "def target():" + carriage_return + "    return 2" + carriage_return,
        replacement)
    assert (repo / "pkg" / "a.py").read_bytes() == expected.encode("utf-8")


def _patch_section_for(patch, file):
    """The slice of PATCH covering exactly one file's hunk.

    @param patch: apply_merge's own returned patch text (str)
    @param file: the member whose "--- a/<file>" header starts the
        section (str)
    @return: the text from that header to the next "--- " header, or the
        end of the patch (str)
    """
    start = patch.index(f"--- a/{file}")  # this file's own header line
    rest = patch[start:]
    next_header = rest.find("\n--- ", 1)  # the next file's header, if any
    return rest if next_header == -1 else rest[:next_header]


def _unreal_patch_lines(section, original_text):
    """Every space-/minus-marked body line in SECTION whose stripped
    content is not one of ORIGINAL_TEXT's own lines.

    @param section: one file's patch hunk, as _patch_section_for returns
        (str)
    @param original_text: that file's text before apply_merge (str)
    @return: the offending lines, marker kept, for a legible failure
        (list[str])
    """
    # "real" is judged by split("\n") -- the same boundary the planner's
    # own line numbering uses, never splitlines()
    real_lines = set(original_text.split("\n"))
    bad = []
    for line in section.split("\n"):
        if line.startswith("---"):
            continue                       # the file header, not a body line
        if line[:1] in (" ", "-") and line[1:] not in real_lines:
            bad.append(line)               # a body line matching no real line
    return bad


@pytest.mark.parametrize("name,codepoint", _SPLIT_ONLY_CHARS,
                         ids=_SPLIT_ONLY_IDS)
def test_the_patch_apply_merge_returns_names_only_real_lines_of_the_file_it_changes_when_it_holds(
        tmp_path, name, codepoint):
    repo, plan, a_text = _build_plan(tmp_path, extra_codepoint=codepoint)
    result = apply_merge(plan, repo)
    section = _patch_section_for(result["patch"], "pkg/a.py")
    bad = _unreal_patch_lines(section, a_text)
    assert not bad, (
        f"{len(bad)} patch line(s) for the line above target holding "
        f"{name} matched no real line of pkg/a.py: {bad!r}")


def test_the_patch_apply_merge_returns_names_only_real_lines_of_a_plain_file(
        tmp_path):
    repo, plan, a_text = _build_plan(tmp_path)
    result = apply_merge(plan, repo)
    section = _patch_section_for(result["patch"], "pkg/a.py")
    bad = _unreal_patch_lines(section, a_text)
    assert not bad, f"{len(bad)} patch line(s) matched no real line: {bad!r}"
