"""gate_check must report an undisclosed copy whatever the lines around it hold.

Three things are pinned through the public gate_check entry. The content
of an added line is never read as a diff header, so a line shaped like one
cannot hide the blocks added below it. A changed file is cut into the
lines git numbers, so a copy below a line holding a carriage return, a
form feed, or one of their other kin is still found at its own lines. A
base-tree Python file is cut into the lines the parser counts, so such a
character inside a string literal, or ending the base file's own lines,
never costs its units their verified line. One further test calls the
hunk-stepping helper _past_hunk_body directly, never through gate_check.
"""
import json
import subprocess

import pytest

from ambitgraph.gate_check import _past_hunk_body, gate_check

#: (name, code point) for every character str.splitlines() treats as a
#: line boundary that git's own LF-only line counting does not; built with
#: chr() so none appears raw in this file.
_SPLIT_ONLY_CHARS = (
    ("vertical tab", 0x0b), ("form feed", 0x0c), ("file separator", 0x1c),
    ("group separator", 0x1d), ("record separator", 0x1e),
    ("next line", 0x85), ("line separator", 0x2028),
    ("paragraph separator", 0x2029))
_SPLIT_ONLY_IDS = [name for name, _code_point in _SPLIT_ONLY_CHARS]

#: the lone carriage return -- also a line boundary for str.splitlines(),
#: named apart from the eight above since some pins below exercise it on
#: its own and others do not.
_CARRIAGE_RETURN_NAME = "carriage return"
_CARRIAGE_RETURN_CODE = 0x0d

#: cases for the pin on a copy's own lines: every character that must stay
#: INSIDE a line of the changed file, because git ends a line at a line
#: feed only -- the eight above and the carriage return.
_SHIFT_CASES = _SPLIT_ONLY_CHARS + (
    (_CARRIAGE_RETURN_NAME, _CARRIAGE_RETURN_CODE),)
_SHIFT_IDS = [name for name, _code_point in _SHIFT_CASES]

#: cases for the file-header pin: the bare content, plus the carriage
#: return and the eight characters, each wrapped the way the pin needs.
_FILE_HEADER_IDS = (["no special character", _CARRIAGE_RETURN_NAME]
                    + _SPLIT_ONLY_IDS)
_FILE_HEADER_CASES = (
    ("no special character", None),
    (_CARRIAGE_RETURN_NAME, _CARRIAGE_RETURN_CODE)) + _SPLIT_ONLY_CHARS

#: cases for the hunk-header pin -- three representative characters, not
#: the full set, since the mechanism under test does not vary by character.
_HUNK_HEADER_CASES = (
    (_CARRIAGE_RETURN_NAME, _CARRIAGE_RETURN_CODE),
    ("form feed", 0x0c), ("line separator", 0x2028))
_HUNK_HEADER_IDS = [name for name, _code_point in _HUNK_HEADER_CASES]

_UNIT_BODY = """def render_invoice(rows, customer):
    total = 0
    html = ['<table class="invoice">']
    for row in rows:
        total += row.amount * row.qty
        html.append(f'<tr><td>{row.name}</td><td>{row.amount}</td></tr>')
    html.append(f'<tr class="total"><td>Total</td><td>{total}</td></tr>')
    html.append('</table>')
    return ''.join(html)
"""

#: the mapped unit's copy, renamed the way an honest fork would -- the
#: exact transformation this suite's own test_gate_check.py already proves
#: scores above the scan's default dup_threshold.
_COPY_BODY = _UNIT_BODY.replace("render_invoice", "render_receipt").replace(
    "customer", "client")

_MAPPED_UNIT = {"anchor": "app/billing.py::render_invoice",
                "file": "app/billing.py", "hook": "render_invoice",
                "status": "ratified", "hint": "invoice renderer",
                "ev": "renders the invoice table"}

#: a harmless top-line addition carrying no special character -- the
#: control's own version of the layout the pins below build on.
_CONTROL_TOP_LINE = "# marker line"

#: unchanged filler lines the two-hunk layout needs around, and between,
#: its two additions.
_FILLER_LINE_COUNT = 20


@pytest.fixture(autouse=True)
def _clean_git_env(monkeypatch):
    """Keep every fixture repository this file builds isolated from any
    GIT_DIR/GIT_WORK_TREE/GIT_INDEX_FILE the host process inherited.

    @param monkeypatch: pytest's monkeypatch fixture (MonkeyPatch)
    @return: None
    """
    for variable in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        monkeypatch.delenv(variable, raising=False)


def _git(repo, *args):
    """Run one git subcommand under REPO, raising on a nonzero exit.

    @param repo: the repository's working directory (Path)
    @param args: the git subcommand and its own arguments (str)
    @return: None
    """
    subprocess.run(["git", "-C", str(repo)] + list(args), check=True,
                   capture_output=True)


def _git_init(repo):
    """Create REPO as a fresh git repository with no line-ending rewriting.
    Logic: several pins below write bytes carrying a literal carriage
    return or another splitlines()-only character, so a host's own global
    autocrlf/safecrlf setting must never rewrite them.

    @param repo: the repository's working directory, created if missing (Path)
    @return: None
    """
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q")
    _git(repo, "config", "core.autocrlf", "false")
    _git(repo, "config", "core.safecrlf", "false")


def _write_ratified_map(scan, units):
    """Write SCAN's map/ratified_map.json naming UNITS as the whole map.

    @param scan: the scan directory gate_check reads (Path)
    @param units: the mapped units (list of dict)
    @return: None
    """
    (scan / "map").mkdir(parents=True)
    (scan / "map" / "ratified_map.json").write_text(
        json.dumps({"units": units}), encoding="utf-8")


def _file_header_line(codepoint):
    """Content for an added line that holds the text of a file header.
    Logic: bare, it is "++ /dev/null", which git prints behind its own "+" as
    "+++ /dev/null"; with a code point, the header text follows that character.

    @param codepoint: the code point to embed, or None for the bare content (int or None)
    @return: the line's own text (str)
    """
    if codepoint is None:
        return "++ /dev/null"
    return "x" + chr(codepoint) + "+++ /dev/null"


def _hunk_header_line(codepoint):
    """Content for an added line that holds the text of a hunk header after a character.

    @param codepoint: the code point the hunk-header text follows (int)
    @return: the line's own text (str)
    """
    return "x" + chr(codepoint) + "@@ -1 +1,40 @@"


def _build_copy_world(base_dir, top_line, replaced_lines=0):
    """Build the repository and scan for the two-hunk layout.
    Logic: commits the mapped unit's file plus twenty fillers, then adds
    TOP_LINE near the top, in place of REPLACED_LINES fillers, and a copy
    below unchanged fillers, so git reports two separate hunks.

    @param base_dir: the directory this build's repo/scan live under (Path)
    @param top_line: the line added, or substituted, near the top of app/existing.py (str)
    @param replaced_lines: how many filler lines directly below the first
        filler give way to TOP_LINE; 0 inserts TOP_LINE after the first
        filler and removes nothing (int)
    @return: (repo, scan) ready for gate_check (tuple of Path)
    """
    repo, scan = base_dir / "repo", base_dir / "scan"
    _git_init(repo)
    # one filler line per index, unchanged by every variant of this layout
    fillers = [f"# filler line {index}"
              for index in range(_FILLER_LINE_COUNT)]
    (repo / "app").mkdir(parents=True)
    (repo / "app" / "billing.py").write_bytes(_UNIT_BODY.encode("utf-8"))
    (repo / "app" / "existing.py").write_bytes(
        ("\n".join(fillers) + "\n").encode("utf-8"))
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t",
        "commit", "-qm", "base")
    _write_ratified_map(scan, [_MAPPED_UNIT])
    # top_line takes the place of replaced_lines fillers; eight unchanged
    # fillers then separate it from the copy, so git still reports the
    # copy as a separate, pure-addition hunk
    new_lines = ([fillers[0], top_line]
                + fillers[1 + replaced_lines:9 + replaced_lines]
                + _COPY_BODY.splitlines() + fillers[9 + replaced_lines:])
    (repo / "app" / "existing.py").write_bytes(
        ("\n".join(new_lines) + "\n").encode("utf-8"))
    _git(repo, "add", "-A")
    return repo, scan


def _build_shift_world(base_dir, note_lines):
    """Repository + scan for a line-shift layout: NOTE_LINES sit at the
    base, unchanged, directly above where the working tree adds the
    copy -- nothing else changes.

    @param base_dir: the directory this build's repo/scan live under (Path)
    @param note_lines: the lines placed above the copy, unchanged by the diff (list of str)
    @return: (repo, scan) ready for gate_check (tuple of Path)
    """
    repo, scan = base_dir / "repo", base_dir / "scan"
    _git_init(repo)
    (repo / "app").mkdir(parents=True)
    (repo / "app" / "billing.py").write_bytes(_UNIT_BODY.encode("utf-8"))
    (repo / "app" / "holder.py").write_bytes(
        ("\n".join(note_lines) + "\n").encode("utf-8"))
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t",
        "commit", "-qm", "base")
    _write_ratified_map(scan, [_MAPPED_UNIT])
    # the only change: the copy appended below the unchanged note lines
    (repo / "app" / "holder.py").write_bytes(
        ("\n".join(note_lines + _COPY_BODY.splitlines()) + "\n")
        .encode("utf-8"))
    _git(repo, "add", "-A")
    return repo, scan


def _build_string_literal_world(base_dir, mark_line, line_end="\n"):
    """Repository + scan for a base-tree layout: MARK_LINE sits above the
    mapped unit's own def, at the base; the working tree adds a copy of
    the unit as a new file, so the unit's base-tree fingerprint is
    exercised by a real finding rather than merely staying absent.

    @param base_dir: the directory this build's repo/scan live under (Path)
    @param mark_line: the module-level assignment placed above the unit (str)
    @param line_end: the line ending written for app/billing.py, the
        mapped unit's own base file; app/copied.py is unaffected (str)
    @return: (repo, scan) ready for gate_check (tuple of Path)
    """
    repo, scan = base_dir / "repo", base_dir / "scan"
    _git_init(repo)
    (repo / "app").mkdir(parents=True)
    billing_text = (mark_line + "\n" + _UNIT_BODY).replace("\n", line_end)
    (repo / "app" / "billing.py").write_bytes(billing_text.encode("utf-8"))
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.email=t@t", "-c", "user.name=t",
        "commit", "-qm", "base")
    _write_ratified_map(scan, [_MAPPED_UNIT])
    # the only change: a new file holding a copy of the mapped unit, so a
    # finding can only appear here if the unit's own fingerprint resolved
    (repo / "app" / "copied.py").write_bytes(_COPY_BODY.encode("utf-8"))
    _git(repo, "add", "-A")
    return repo, scan


def _finding_rows(result):
    """Every finding's identifying fields, sorted for order-independent
    comparison.

    @param result: gate_check's own return value (dict)
    @return: one dict per finding with file/lines/unit/similarity keys (list of dict)
    """
    rows = [{"file": finding["file"], "lines": finding["lines"],
            "unit": finding["regenerates"],
            "similarity": finding["similarity"]}
           for finding in result["findings"]]
    return sorted(rows, key=lambda row: (row["file"], row["lines"],
                                         row["unit"]))


def _project_fields(rows, field_names):
    """Just FIELD_NAMES off each row in ROWS, in the same order.

    @param rows: finding rows as _finding_rows returns them (list of dict)
    @param field_names: the field names to keep, in order (tuple of str)
    @return: one tuple per row, projected to FIELD_NAMES (list of tuple)
    """
    return [tuple(row[field_name] for field_name in field_names)
           for row in rows]


def test_the_gate_reports_an_undisclosed_copy_in_a_plain_file(tmp_path):
    # the control: the two-hunk layout on its own, with no crafted line,
    # must report the copy -- later pins compare their own findings against it
    repo, scan = _build_copy_world(tmp_path, _CONTROL_TOP_LINE)
    result = gate_check(scan, repo, base="HEAD")
    rows = _finding_rows(result)
    assert len(rows) == 1
    assert rows[0]["file"] == "app/existing.py"
    assert rows[0]["unit"] == _MAPPED_UNIT["anchor"]
    assert rows[0]["similarity"] > 0.0


@pytest.mark.parametrize("name,codepoint", _FILE_HEADER_CASES,
                         ids=_FILE_HEADER_IDS)
def test_the_gate_still_reports_the_copy_below_an_added_line_shaped_like_a_file_header(
        tmp_path, name, codepoint):
    control_repo, control_scan = _build_copy_world(
        tmp_path / "control", _CONTROL_TOP_LINE)
    control = gate_check(control_scan, control_repo, base="HEAD")
    variant_repo, variant_scan = _build_copy_world(
        tmp_path / "variant", _file_header_line(codepoint))
    variant = gate_check(variant_scan, variant_repo, base="HEAD")
    assert (_project_fields(_finding_rows(variant), ("file", "unit"))
           == _project_fields(_finding_rows(control), ("file", "unit"))), (
        f"the copy stopped being the control's own (file, unit) finding "
        f"below an added line shaped like a file header ({name})")


@pytest.mark.parametrize("replaced_lines", (1, 2),
                         ids=("one line replaced", "two lines replaced"))
def test_the_gate_still_reports_the_copy_below_replaced_lines_shaped_like_a_file_header(
        tmp_path, replaced_lines):
    control_repo, control_scan = _build_copy_world(
        tmp_path / "control", _CONTROL_TOP_LINE, replaced_lines=replaced_lines)
    control = gate_check(control_scan, control_repo, base="HEAD")
    control_rows = _finding_rows(control)
    assert len(control_rows) == 1
    assert (control_rows[0]["file"], control_rows[0]["unit"]) == (
        "app/existing.py", _MAPPED_UNIT["anchor"])

    variant_repo, variant_scan = _build_copy_world(
        tmp_path / "variant", _file_header_line(None), replaced_lines=replaced_lines)
    variant = gate_check(variant_scan, variant_repo, base="HEAD")
    assert (_project_fields(_finding_rows(variant), ("file", "unit"))
           == _project_fields(control_rows, ("file", "unit"))), (
        f"the copy stopped being the control's own (file, unit) finding "
        f"below {replaced_lines} replaced line(s) shaped like a file header")


def test_stepping_over_a_hunk_body_counts_removed_and_added_lines_and_not_the_no_newline_marker():
    # a hunk body is the header's own removed lines, then its added lines;
    # git's \ No newline at end of file marker can sit among the body's
    # lines, where it is stepped over without being counted, or can follow
    # the last counted line, where the stepping stops at it.
    diff_lines = [b"-old last line", b"\\ No newline at end of file",
                 b"+new one", b"+new two", b"@@ -9 +9 @@"]
    assert _past_hunk_body(diff_lines, 0, 1, 2) == 4

    diff_lines_after = [b"-a", b"+b", b"\\ No newline at end of file",
                        b"@@ -9 +9 @@"]
    assert _past_hunk_body(diff_lines_after, 0, 1, 1) == 2


@pytest.mark.parametrize("name,codepoint", _HUNK_HEADER_CASES,
                         ids=_HUNK_HEADER_IDS)
def test_an_added_line_shaped_like_a_hunk_header_changes_no_finding(
        tmp_path, name, codepoint):
    control_repo, control_scan = _build_copy_world(
        tmp_path / "control", _CONTROL_TOP_LINE)
    control = gate_check(control_scan, control_repo, base="HEAD")
    variant_repo, variant_scan = _build_copy_world(
        tmp_path / "variant", _hunk_header_line(codepoint))
    variant = gate_check(variant_scan, variant_repo, base="HEAD")
    assert (_project_fields(_finding_rows(variant),
                           ("file", "lines", "unit"))
           == _project_fields(_finding_rows(control),
                             ("file", "lines", "unit"))), (
        f"the findings changed below an added line shaped like a hunk "
        f"header ({name})")


@pytest.mark.parametrize("name,codepoint", _SHIFT_CASES,
                         ids=_SHIFT_IDS)
def test_the_gate_reports_the_copy_at_its_own_lines_below_lines_holding(
        tmp_path, name, codepoint):
    char_lines = ["# note" + chr(codepoint) + "tail"] * 6
    plain_lines = ["# note tail"] * 6
    char_repo, char_scan = _build_shift_world(tmp_path / "char", char_lines)
    plain_repo, plain_scan = _build_shift_world(
        tmp_path / "plain", plain_lines)
    char_result = gate_check(char_scan, char_repo, base="HEAD")
    plain_result = gate_check(plain_scan, plain_repo, base="HEAD")
    # the plain twin must itself report the copy, at lines 7-15 (six note
    # lines, then the nine-line copy), before it serves as the reference
    plain_rows = _finding_rows(plain_result)
    assert len(plain_rows) == 1
    assert plain_rows[0]["file"] == "app/holder.py"
    assert plain_rows[0]["lines"] == "7-15"
    assert plain_rows[0]["unit"] == _MAPPED_UNIT["anchor"]
    fields = ("file", "lines", "unit", "similarity")
    assert (_project_fields(_finding_rows(char_result), fields)
           == _project_fields(plain_rows, fields)), (
        f"the copy's own finding changed below six unchanged lines "
        f"holding {name}")


@pytest.mark.parametrize("name,codepoint", _SPLIT_ONLY_CHARS,
                         ids=_SPLIT_ONLY_IDS)
def test_a_python_unit_stays_verified_when_its_file_holds_in_a_string_literal(
        tmp_path, name, codepoint):
    # first, the twin with no special character: the layout itself must
    # be clean, so a failure below cannot be blamed on the layout
    plain_repo, plain_scan = _build_string_literal_world(
        tmp_path / "plain", 'MARK = "ab"')
    plain_result = gate_check(plain_scan, plain_repo, base="HEAD")
    assert plain_result["unresolved_units"] == []
    assert plain_result["low_confidence_units"] == []
    # a finding against the unit's own copy is the proof the unit was
    # actually fingerprinted, not merely absent from an empty findings list
    plain_rows = _finding_rows(plain_result)
    assert len(plain_rows) == 1
    assert plain_rows[0]["file"] == "app/copied.py"
    assert plain_rows[0]["unit"] == _MAPPED_UNIT["anchor"]

    char_repo, char_scan = _build_string_literal_world(
        tmp_path / "char", 'MARK = "a' + chr(codepoint) + 'b"')
    char_result = gate_check(char_scan, char_repo, base="HEAD")
    assert char_result["unresolved_units"] == [], (
        f"the unit became unresolved with {name} inside an unrelated "
        f"string literal above it")
    assert char_result["low_confidence_units"] == [], (
        f"the unit became low-confidence with {name} inside an unrelated "
        f"string literal above it")
    char_rows = _finding_rows(char_result)
    assert len(char_rows) == 1, (
        f"the unit stopped being fingerprinted (no finding against its "
        f"own copy) with {name} inside an unrelated string literal above it")
    assert char_rows[0]["file"] == "app/copied.py"
    assert char_rows[0]["unit"] == _MAPPED_UNIT["anchor"], (
        f"the finding's matched unit changed with {name} inside an "
        f"unrelated string literal above it")


def test_a_python_unit_stays_verified_when_its_base_file_ends_lines_in_carriage_returns(
        tmp_path):
    # Python's parser ends a line at a lone carriage return, so the unit's
    # verified line must still be found in such a file
    carriage_return = chr(_CARRIAGE_RETURN_CODE)
    repo, scan = _build_string_literal_world(
        tmp_path, 'MARK = "ab"', line_end=carriage_return)
    committed = (repo / "app" / "billing.py").read_bytes()
    assert carriage_return.encode("utf-8") in committed, (
        "the fixture never put a carriage return in app/billing.py")
    assert b"\n" not in committed, (
        "app/billing.py still holds a line feed, so it is not a lone-CR file")
    result = gate_check(scan, repo, base="HEAD")
    assert result["unresolved_units"] == [], (
        "the unit became unresolved with its base file ending lines in "
        "carriage returns")
    assert result["low_confidence_units"] == [], (
        "the unit became low-confidence with its base file ending lines "
        "in carriage returns")
    rows = _finding_rows(result)
    assert len(rows) == 1, (
        "the unit stopped being fingerprinted (no finding against its own "
        "copy) with its base file ending lines in carriage returns")
    assert rows[0]["file"] == "app/copied.py"
    assert rows[0]["unit"] == _MAPPED_UNIT["anchor"]
