"""A JSON-lines reader reports a line it cannot read as a record.

parse_json_lines cuts a file's bytes into its records and names every other
non-blank line by its position and one of four reasons: it is not UTF-8, it
is not JSON, it is JSON but not an object, or it is an object the reader
cannot use. The journal reader, the two cockpit loaders
and the gate's own disclosures read hand those positions on -- through an
`unparsed` keyword, a result key, a WARNING line, a `warning:` line at each
call site -- and never the line's own text. The engine's responsibility
reader already says so, and test_json_lines_readers_line_framing.py holds
it to that. A missing module, keyword, key or helper reads here
as None, so a test fails at its own assert and not at a lookup.
"""
import importlib
import json
import subprocess
from pathlib import Path

import pytest

from ambitgraph import cli as cli_module
from ambitgraph.cli import (_load_disclosures, _load_events, build_cockpit_html,
                            load_cockpit_runs, main as cli_main)
from ambitgraph.gate_check import format_findings, gate_check
from ambitgraph.harvest import read_journal

#: the three damaged forms every reader pin runs its fixture through.
_FORMS = ("torn", "not_object", "separator")

#: a plain three-record fixture for parse_json_lines' own pins.
_GENERIC_RECORDS = [{"n": 1}, {"n": 2}, {"n": 3}]

#: the records each damaged form leaves parsed, by form name.
_EXPECTED_RECORDS = {"torn": [_GENERIC_RECORDS[0], _GENERIC_RECORDS[2]],
                     "not_object": [_GENERIC_RECORDS[0], _GENERIC_RECORDS[2]],
                     "separator": []}

#: one unchanged line app/holder.py starts from, below which a change appends a copy.
_HOLDER_LINE = "# holder module"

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

#: the mapped unit's copy, renamed the way an honest fork would.
_COPY_BODY = _UNIT_BODY.replace("render_invoice", "render_receipt").replace(
    "customer", "client")

_MAPPED_UNIT = {"anchor": "app/billing.py::render_invoice",
                "file": "app/billing.py", "hook": "render_invoice",
                "status": "ratified", "hint": "invoice renderer",
                "ev": "renders the invoice table"}


def _write_jsonl(path, lines, line_end="\n"):
    """Write LINES to PATH as one JSON-lines file, lines joined and
    terminated by LINE_END, in bytes.
    Logic: a dict is JSON-encoded with ensure_ascii=False so a raw
    character inside one of its string values survives unescaped; a str
    is written exactly as given, for a line meant to stay malformed.

    @param path: the jsonl file to write, parent created if missing (Path)
    @param lines: one entry per line -- a dict is JSON-encoded, a str is
        kept as-is (list of dict or str)
    @param line_end: the ending written after every line (str)
    @return: the exact bytes written (bytes)
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    rendered = [json.dumps(line, ensure_ascii=False) if isinstance(line, dict)
                else line for line in lines]
    data = (line_end.join(rendered) + line_end).encode("utf-8")
    path.write_bytes(data)
    return data


def _damaged_lines(records, form):
    """Return the written lines and the expected unparsed pairs for FORM, applied to RECORDS.
    Logic: "torn" replaces the middle record with an unterminated JSON
    object; "not_object" replaces it with a JSON array's own text;
    "separator" precedes every record with the record-separator character,
    which breaks json.loads on all three lines alike.

    @param records: three records a reader accepts, in order (list of dict)
    @param form: one entry of _FORMS (str)
    @return: (lines, expected) -- lines ready for _write_jsonl; expected is
        the (line, reason) pairs parse_json_lines must report for FORM (tuple of list)
    """
    if form == "torn":
        return [records[0], '{"broken": ', records[2]], [(2, "not_json")]
    if form == "not_object":
        return [records[0], "[1, 2]", records[2]], [(2, "not_an_object")]
    sep = chr(0x1e)   # the record separator -- built with chr(), never raw in this file
    return ([sep + json.dumps(r, ensure_ascii=False) for r in records],
            [(1, "not_json"), (2, "not_json"), (3, "not_json")])


def _json_lines_module():
    """Return ambitgraph.jsonlines, or None where it cannot be imported.

    @return: the imported module, or None (module or None)
    """
    try:
        return importlib.import_module("ambitgraph.jsonlines")
    except ImportError:
        return None


def _collected_unparsed(reader, *args):
    """Call READER with an `unparsed` keyword and return what it collected.
    Logic: a reader that takes no such keyword raises TypeError, read here
    as "the keyword is not wired" and reported as None rather than raised.

    @param reader: the reader function under test (callable)
    @param args: the reader's own positional arguments (object)
    @return: the list READER appended (line, reason) pairs to, or None when
        READER takes no such keyword (list of tuple, or None)
    """
    collected = []
    try:
        reader(*args, unparsed=collected)
    except TypeError:
        return None
    return collected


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
    """Create REPO as a fresh git repository, isolated from host config.

    @param repo: the repository's working directory, created if missing (Path)
    @return: None
    """
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q")
    _git(repo, "config", "core.autocrlf", "false")
    _git(repo, "config", "core.safecrlf", "false")
    _git(repo, "config", "user.name", "pin")
    _git(repo, "config", "user.email", "pin@example.invalid")


def _hooks_dir(tmp_path):
    """Return a fresh, empty directory for use as every commit's core.hooksPath.

    @param tmp_path: pytest's tmp_path fixture value (Path)
    @return: the created, empty directory (Path)
    """
    path = tmp_path / "hooks"
    path.mkdir(exist_ok=True)
    return path


def _commit_all(repo, message, hooks):
    """Stage every change in REPO and commit it with signing and hooks disabled.

    @param repo: the repository's working directory (Path)
    @param message: the commit message (str)
    @param hooks: an empty directory passed as core.hooksPath (Path)
    @return: None
    """
    _git(repo, "add", "-A")
    _git(repo, "-c", "commit.gpgsign=false",
        "-c", "core.hooksPath=" + hooks.as_posix(),
        "commit", "-q", "-m", message)


def _write_ratified_map(scan, units):
    """Write SCAN's map/ratified_map.json naming UNITS as the whole map.

    @param scan: the scan directory gate_check reads (Path)
    @param units: the mapped units (list of dict)
    @return: None
    """
    (scan / "map").mkdir(parents=True)
    (scan / "map" / "ratified_map.json").write_text(
        json.dumps({"units": units}), encoding="utf-8")


def _build_shift_world(tmp_path):
    """Build a repository holding one mapped unit plus its unratified copy, and the scan that maps it.
    Logic: app/billing.py carries the mapped unit's own base body;
    app/holder.py gets the copy appended below one unchanged line, staged
    as the change gate_check reads against the base commit made just before.

    @param tmp_path: pytest's tmp_path fixture value (Path)
    @return: (repo, scan) ready for gate_check (tuple of Path)
    """
    repo, scan = tmp_path / "repo", tmp_path / "scan"
    _git_init(repo)
    (repo / "app").mkdir(parents=True)
    (repo / "app" / "billing.py").write_bytes(_UNIT_BODY.encode("utf-8"))
    (repo / "app" / "holder.py").write_bytes((_HOLDER_LINE + "\n").encode("utf-8"))
    _commit_all(repo, "base", _hooks_dir(tmp_path))
    _write_ratified_map(scan, [_MAPPED_UNIT])
    (repo / "app" / "holder.py").write_bytes(
        (_HOLDER_LINE + "\n" + _COPY_BODY).encode("utf-8"))
    return repo, scan


def _deterministic_run(mini_repo, runs_dir, name="run-det"):
    """Run a deterministic scan of MINI_REPO into one child of RUNS_DIR.

    @param mini_repo: the tiny repo conftest's mini_repo fixture builds (Path)
    @param runs_dir: the cockpit runs directory this child is written under (Path)
    @param name: the child directory's own name (str)
    @return: the child run directory (Path)
    """
    out = runs_dir / name
    assert cli_main(["scan", str(mini_repo), "--deterministic", "--out", str(out)]) == 0
    return out


# ---------------------------------------------------------------------------
# A -- ambitgraph/jsonlines.py: parse_json_lines, describe_unparsed
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("form", _FORMS)
def test_parse_json_lines_reports_the_expected_unparsed_positions(tmp_path, form):
    module = _json_lines_module()
    assert module is not None
    lines, expected = _damaged_lines(_GENERIC_RECORDS, form)
    data = _write_jsonl(tmp_path / "x.jsonl", lines)
    records, unparsed = module.parse_json_lines(data)
    assert unparsed == expected
    assert records == _EXPECTED_RECORDS[form]


@pytest.mark.parametrize("filler", ["", "   "], ids=["blank", "whitespace_only"])
def test_parse_json_lines_skips_a_blank_or_whitespace_line_without_losing_the_count(
        tmp_path, filler):
    module = _json_lines_module()
    assert module is not None
    # line 1: a record; line 2: FILLER, neither a record nor unparsed; line 3:
    # torn -- its own number must still read 3, proving the skipped line was counted
    text = "\n".join([json.dumps({"n": 1}), filler, '{"broken": ']) + "\n"
    records, unparsed = module.parse_json_lines(text.encode("utf-8"))
    assert records == [{"n": 1}]
    assert unparsed == [(3, "not_json")]


def test_describe_unparsed_of_seven_lines_names_five_and_ends_with_an_ellipsis():
    module = _json_lines_module()
    assert module is not None
    seven = [(n, "not_json") for n in range(1, 8)]   # n: one of seven unparsed line numbers
    described = module.describe_unparsed(seven)
    assert described.endswith(chr(0x2026))
    shown = sum(1 for n in range(1, 8) if f"line {n} " in described)
    assert shown == 5


def test_describe_unparsed_names_two_positions_in_its_exact_words():
    module = _json_lines_module()
    assert module is not None
    assert module.describe_unparsed(
        [(2, "not_json"), (5, "not_an_object")]
    ) == "line 2 not JSON, line 5 not an object"


# ---------------------------------------------------------------------------
# B -- ambitgraph/harvest.py::read_journal
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("form", _FORMS)
def test_read_journal_collects_the_expected_unparsed_positions(tmp_path, form):
    path = tmp_path / "journal.jsonl"
    records_in = [{"type": "result", "label": "r1", "result": "v1"},
                  {"type": "result", "label": "r2", "result": "v2"},
                  {"type": "result", "label": "r3", "result": "v3"}]
    lines, expected = _damaged_lines(records_in, form)
    _write_jsonl(path, lines)
    assert _collected_unparsed(read_journal, path) == expected
    # the records that parsed are already read correctly without the keyword --
    # a control half proving the keyword adds reporting, not different parsing
    kept = {"torn": ["r1", "r3"], "not_object": ["r1", "r3"], "separator": []}[form]
    assert [r["label"] for r in read_journal(path)] == kept


# ---------------------------------------------------------------------------
# C -- ambitgraph/cli.py::_load_disclosures
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("form", _FORMS)
def test_load_disclosures_collects_the_expected_unparsed_positions(tmp_path, form):
    records_in = [{"description": "d1"}, {"description": "d2"}, {"description": "d3"}]
    lines, expected = _damaged_lines(records_in, form)
    _write_jsonl(tmp_path / "map" / "disclosures.jsonl", lines)
    assert _collected_unparsed(_load_disclosures, tmp_path) == expected


def test_load_disclosures_keeps_no_non_dict_record_for_the_not_an_object_form(tmp_path):
    records_in = [{"description": "d1"}, {"description": "d2"}, {"description": "d3"}]
    lines, _expected = _damaged_lines(records_in, "not_object")
    _write_jsonl(tmp_path / "map" / "disclosures.jsonl", lines)
    got, total = _load_disclosures(tmp_path)
    assert all(isinstance(record, dict) for record in got)
    assert total == 2


# ---------------------------------------------------------------------------
# D -- ambitgraph/cli.py::_load_events
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("form", _FORMS)
def test_load_events_collects_the_expected_unparsed_positions(tmp_path, form):
    records_in = [{"id": "e1", "note": "n1"}, {"id": "e2", "note": "n2"},
                  {"id": "e3", "note": "n3"}]
    lines, expected = _damaged_lines(records_in, form)
    _write_jsonl(tmp_path / "events.jsonl", lines)
    assert _collected_unparsed(_load_events, tmp_path) == expected


def test_load_events_keeps_no_non_dict_record_for_the_not_an_object_form(tmp_path):
    records_in = [{"id": "e1", "note": "n1"}, {"id": "e2", "note": "n2"},
                  {"id": "e3", "note": "n3"}]
    lines, _expected = _damaged_lines(records_in, "not_object")
    _write_jsonl(tmp_path / "events.jsonl", lines)
    got = _load_events(tmp_path)
    assert all(isinstance(record, dict) for record in got)
    assert len(got) == 2


# ---------------------------------------------------------------------------
# E, F, G -- ambitgraph/gate_check.py::gate_check, format_findings
# ---------------------------------------------------------------------------

def _covering_disclosures(at):
    """Return the three disclosure records _build_shift_world's copy is covered by at line 2.

    @param at: the ISO-8601 timestamp every record carries (str)
    @return: (filler, covering, filler) in file order (list of dict)
    """
    filler = {"description": "unrelated filler", "planned_anchor": "",
              "reason": "", "at": at}
    covering = {"description": "covers the receipt copy",
                "planned_anchor": _MAPPED_UNIT["anchor"], "reason": "", "at": at}
    return [filler, covering, filler]


def test_the_gate_reports_a_non_object_disclosures_line_without_raising(tmp_path):
    from datetime import datetime
    repo, scan = _build_shift_world(tmp_path)
    at = datetime.now().isoformat(timespec="seconds")
    lines, _expected = _damaged_lines(_covering_disclosures(at), "not_object")
    _write_jsonl(scan / "map" / "disclosures.jsonl", lines)
    result = None
    try:
        result = gate_check(scan, repo, base="HEAD")
    except AttributeError:
        pass   # a list read as a disclosure has no .get: the run must not end this way
    assert result is not None
    assert result.get("unparsed_disclosures") == [{"line": 2, "reason": "not_an_object"}]
    report = format_findings(result)
    warnings = [ln for ln in report.splitlines() if ln.startswith("WARNING:")]
    assert len(warnings) == 1
    assert "disclosures.jsonl" in warnings[0] and "line 2 not an object" in warnings[0]
    assert "[1, 2]" not in report


def test_the_gate_still_finds_an_undisclosed_copy_whose_covering_disclosure_is_torn(
        tmp_path):
    from datetime import datetime
    repo, scan = _build_shift_world(tmp_path)
    at = datetime.now().isoformat(timespec="seconds")
    lines, _expected = _damaged_lines(_covering_disclosures(at), "torn")
    _write_jsonl(scan / "map" / "disclosures.jsonl", lines)
    result = gate_check(scan, repo, base="HEAD")   # a torn line is skipped, never raised
    assert result.get("unparsed_disclosures") == [{"line": 2, "reason": "not_json"}]
    [finding] = result["findings"]
    assert finding["disclosed"] is False
    assert "line 2 not JSON" in format_findings(result)


def test_the_gate_reports_no_unparsed_disclosures_and_no_warning_for_an_intact_file(
        tmp_path):
    from datetime import datetime
    repo, scan = _build_shift_world(tmp_path)
    at = datetime.now().isoformat(timespec="seconds")
    _write_jsonl(scan / "map" / "disclosures.jsonl", _covering_disclosures(at))
    result = gate_check(scan, repo, base="HEAD")
    # an absent key reads as None here, never the empty list a clean file reports
    assert result.get("unparsed_disclosures") == []
    # a control: nothing is unresolved, low-confidence or unchecked here, so no
    # WARNING line prints regardless of the key above
    assert not any(ln.startswith("WARNING:") for ln in format_findings(result).splitlines())


# ---------------------------------------------------------------------------
# H -- ambitgraph/cli.py::_warn_unparsed
# ---------------------------------------------------------------------------

def test_warn_unparsed_prints_one_line_naming_the_file_and_the_positions(capsys):
    warn = getattr(cli_module, "_warn_unparsed", None)
    assert warn is not None
    warn("journal.jsonl", [(2, "not_json"), (5, "not_an_object")])
    assert capsys.readouterr().out == (
        "warning: journal.jsonl: 2 lines could not be read as a record "
        "(line 2 not JSON, line 5 not an object)\n")


def test_warn_unparsed_prints_nothing_for_an_empty_list(capsys):
    warn = getattr(cli_module, "_warn_unparsed", None)
    assert warn is not None
    warn("journal.jsonl", [])
    assert capsys.readouterr().out == ""


# ---------------------------------------------------------------------------
# The four call sites: load_cockpit_runs, build_cockpit_html, the
# harvest command. The merge command's read_journal (cli.py line 419) sits
# behind a scan + cluster + ratification + identity-gate chain no existing
# test drives with a journal, so it carries no pin here.
# ---------------------------------------------------------------------------

def test_load_cockpit_runs_warns_on_a_torn_disclosures_line(mini_repo, no_git,
                                                            tmp_path, capsys):
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    child = _deterministic_run(mini_repo, runs_dir)
    records_in = [{"description": "d1"}, {"description": "d2"}, {"description": "d3"}]
    lines, _expected = _damaged_lines(records_in, "torn")
    _write_jsonl(child / "map" / "disclosures.jsonl", lines)
    load_cockpit_runs(runs_dir)
    warnings = [ln for ln in capsys.readouterr().out.splitlines()
                if ln.startswith("warning:")]
    # the line names the run folder too: a cockpit holds one disclosures file per run
    assert any("run-det" in ln and "disclosures.jsonl" in ln and "line 2 not JSON" in ln
               for ln in warnings)


def test_build_cockpit_html_warns_on_a_torn_events_line(mini_repo, no_git,
                                                         tmp_path, capsys):
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    _deterministic_run(mini_repo, runs_dir)
    records_in = [{"id": "e1", "note": "n1"}, {"id": "e2", "note": "n2"},
                  {"id": "e3", "note": "n3"}]
    lines, _expected = _damaged_lines(records_in, "torn")
    _write_jsonl(runs_dir / "events.jsonl", lines)
    # an empty canon root of its own: the page never reads the checkout's agent-instructions file or README.md
    build_cockpit_html(runs_dir, repo_root=tmp_path / "canon")
    warnings = [ln for ln in capsys.readouterr().out.splitlines()
                if ln.startswith("warning:")]
    assert any("events.jsonl" in ln and "line 2 not JSON" in ln for ln in warnings)


def test_the_harvest_command_warns_on_a_torn_journal_line(mini_repo, no_git,
                                                           tmp_path, capsys):
    out = tmp_path / "scan"
    # the scan stops where it waits for extraction results; harvest is the step that reads them
    cli_main(["scan", str(mini_repo), "--out", str(out)])
    record = {"type": "result", "label": "E0", "result": {
        "units": [{"file": "src/app.py", "anchor": "BaseWidget",
                   "reuse_role": "structure_owner", "evidence": "subclassed"}],
        "files_read": ["src/app.py"]}}
    journal = tmp_path / "journal.jsonl"
    _write_jsonl(journal, [record, '{"broken": '])
    cli_main(["harvest", "extract", "--scan", str(out), "--journal", str(journal)])
    warnings = [ln for ln in capsys.readouterr().out.splitlines()
                if ln.startswith("warning:")]
    assert any("journal.jsonl" in ln and "line 2 not JSON" in ln for ln in warnings)


# ---------------------------------------------------------------------------
# Lines json.loads refuses with an error of another class, and lines that only look blank
# ---------------------------------------------------------------------------

#: a line json.loads raises ValueError for, and one it raises RecursionError for
_REFUSED_LINES = {"a number of five thousand digits": "1" * 5000,
                  "a hundred thousand nested brackets": "[" * 100000 + "]" * 100000}


@pytest.mark.parametrize("line", list(_REFUSED_LINES.values()), ids=list(_REFUSED_LINES))
def test_parse_json_lines_lists_a_line_the_parser_refuses_as_not_json(line):
    module = _json_lines_module()
    assert module is not None
    outcome = None
    try:
        outcome = module.parse_json_lines(('{"k": 1}\n' + line + "\n").encode("utf-8"))
    except (ValueError, RecursionError):
        pass   # the helper must list such a line, not raise on it
    assert outcome == ([{"k": 1}], [(2, "not_json")])


@pytest.mark.parametrize("codepoint", [0x1E, 0x2028],
                         ids=["record separator", "line separator"])
def test_parse_json_lines_reads_a_line_of_one_separator_character_as_not_json(codepoint):
    module = _json_lines_module()
    assert module is not None
    # only the white space JSON itself allows makes a line blank
    records, unparsed = module.parse_json_lines((chr(codepoint) + "\n{}\n").encode("utf-8"))
    assert records == [{}]
    assert unparsed == [(1, "not_json")]


def test_the_gate_reports_a_disclosures_line_the_parser_refuses_without_raising(tmp_path):
    repo, scan = _build_shift_world(tmp_path)
    (scan / "map" / "disclosures.jsonl").write_bytes(
        ('{"a": ' + "1" * 5000 + "}\n").encode("utf-8"))
    result = None
    try:
        result = gate_check(scan, repo, base="HEAD")
    except ValueError:
        pass   # the run must not end on a line the parser refuses
    assert result is not None
    assert result.get("unparsed_disclosures") == [{"line": 1, "reason": "not_json"}]


# ---------------------------------------------------------------------------
# Lines that are not UTF-8
# ---------------------------------------------------------------------------

#: two lines that are not UTF-8: a record torn inside a multi-byte character (the last two
#: bytes of a three-byte one are missing), and a complete record holding a byte UTF-8 never
#: uses -- read with replacement, the second would parse as a record with its text changed
_NOT_UTF8_LINES = {
    "a character torn at the line's end": b'{"description": "covers the copy ' + bytes([0xE2]),
    "a byte UTF-8 never uses, inside a string": b'{"description": "a' + bytes([0xFF]) + b'b"}',
}


def _write_with_raw_middle_line(path, records, raw):
    """Write two RECORDS around one RAW line of bytes, each line ended by a line feed.

    @param path: the jsonl file to write, parent created if missing (Path)
    @param records: the first and the last record (list of dict)
    @param raw: the middle line's exact bytes (bytes)
    @return: None
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    first, last = (json.dumps(record, ensure_ascii=False).encode("utf-8") for record in records)
    path.write_bytes(first + b"\n" + raw + b"\n" + last + b"\n")


@pytest.mark.parametrize("raw", list(_NOT_UTF8_LINES.values()), ids=list(_NOT_UTF8_LINES))
def test_parse_json_lines_reports_a_line_that_is_not_utf8_by_its_position(tmp_path, raw):
    module = _json_lines_module()
    assert module is not None
    path = tmp_path / "x.jsonl"
    _write_with_raw_middle_line(path, [{"n": 1}, {"n": 3}], raw)
    records, unparsed = module.parse_json_lines(path.read_bytes())
    assert records == [{"n": 1}, {"n": 3}]
    assert unparsed == [(2, "not_utf8")]


def test_describe_unparsed_names_a_line_that_is_not_utf8_in_its_own_words():
    module = _json_lines_module()
    assert module is not None
    assert module.describe_unparsed([(2, "not_utf8")]) == "line 2 not UTF-8"


@pytest.mark.parametrize("raw", list(_NOT_UTF8_LINES.values()), ids=list(_NOT_UTF8_LINES))
def test_read_journal_reports_a_line_that_is_not_utf8(tmp_path, raw):
    path = tmp_path / "journal.jsonl"
    _write_with_raw_middle_line(path, [{"type": "result", "label": "r1", "result": "v1"},
                                       {"type": "result", "label": "r3", "result": "v3"}], raw)
    assert _collected_unparsed(read_journal, path) == [(2, "not_utf8")]
    assert [r["label"] for r in read_journal(path)] == ["r1", "r3"]


@pytest.mark.parametrize("raw", list(_NOT_UTF8_LINES.values()), ids=list(_NOT_UTF8_LINES))
def test_load_disclosures_reports_a_line_that_is_not_utf8(tmp_path, raw):
    _write_with_raw_middle_line(tmp_path / "map" / "disclosures.jsonl",
                                [{"description": "d1"}, {"description": "d3"}], raw)
    assert _collected_unparsed(_load_disclosures, tmp_path) == [(2, "not_utf8")]
    got, total = _load_disclosures(tmp_path)
    assert [record["description"] for record in got] == ["d1", "d3"]
    assert total == 2


@pytest.mark.parametrize("raw", list(_NOT_UTF8_LINES.values()), ids=list(_NOT_UTF8_LINES))
def test_load_events_reports_a_line_that_is_not_utf8(tmp_path, raw):
    _write_with_raw_middle_line(tmp_path / "events.jsonl",
                                [{"id": "e1", "note": "n1"}, {"id": "e3", "note": "n3"}], raw)
    assert _collected_unparsed(_load_events, tmp_path) == [(2, "not_utf8")]
    assert [record["id"] for record in _load_events(tmp_path)] == ["e1", "e3"]


@pytest.mark.parametrize("raw", list(_NOT_UTF8_LINES.values()), ids=list(_NOT_UTF8_LINES))
def test_the_gate_reports_a_disclosures_line_that_is_not_utf8_without_raising(tmp_path, raw):
    from datetime import datetime
    repo, scan = _build_shift_world(tmp_path)
    at = datetime.now().isoformat(timespec="seconds")
    filler = {"description": "unrelated filler", "planned_anchor": "", "reason": "", "at": at}
    _write_with_raw_middle_line(scan / "map" / "disclosures.jsonl", [filler, filler], raw)
    result = gate_check(scan, repo, base="HEAD")
    assert result.get("unparsed_disclosures") == [{"line": 2, "reason": "not_utf8"}]
    assert "line 2 not UTF-8" in format_findings(result)


@pytest.mark.parametrize("description", [5, ["a list"], {"an": "object"}],
                         ids=["a number", "a list", "an object"])
def test_the_gate_reports_a_disclosure_whose_description_is_not_text_without_raising(
        tmp_path, description):
    from datetime import datetime
    repo, scan = _build_shift_world(tmp_path)
    at = datetime.now().isoformat(timespec="seconds")
    filler = {"description": "unrelated filler", "planned_anchor": "", "reason": "", "at": at}
    odd = {"description": description, "planned_anchor": "", "reason": "", "at": at}
    _write_jsonl(scan / "map" / "disclosures.jsonl", [filler, odd, filler])
    result = gate_check(scan, repo, base="HEAD")
    assert result.get("unparsed_disclosures") == [{"line": 2, "reason": "not_usable"}]
    assert "line 2 not a record this reader can use" in format_findings(result)
