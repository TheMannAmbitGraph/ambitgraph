"""A JSON-lines reader cuts its text at a line feed -- read_text has
already folded a CR LF and a lone carriage return into one, so each of
those three ends a record and nothing else does. A record ended by a lone
carriage return must be read as a record like any other.

U+0085, U+2028 and U+2029 are legal raw inside a JSON string, and
json.dumps(ensure_ascii=False) writes them unescaped. Each reader here must
hand back a record whose text holds one of them, whole, and must number a
malformed line below such a record the way a text editor does.
"""
import json
import subprocess
from datetime import datetime

import pytest

from ambitgraph.cli import _load_disclosures, _load_events
from ambitgraph.gate_check import gate_check
from ambitgraph.harvest import read_journal
from ambitgraph.responsibility import _read_raw

#: (name, code point) for every character legal raw inside a JSON string
#: that str.splitlines() also treats as a line boundary, built with chr()
#: so none appears raw in this file.
_SPECIAL_CHARS = (
    ("next line", 0x85), ("line separator", 0x2028),
    ("paragraph separator", 0x2029))
_SPECIAL_IDS = [name for name, _code_point in _SPECIAL_CHARS]

#: the lone carriage return, built with chr() so it never appears raw in
#: this file.
_CARRIAGE_RETURN = chr(0x0d)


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


# ---------------------------------------------------------------------------
# read_journal -- ambitgraph/harvest.py
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("name,codepoint", _SPECIAL_CHARS, ids=_SPECIAL_IDS)
def test_read_journal_keeps_a_record_whose_text_holds(tmp_path, name, codepoint):
    char_value = "a" + chr(codepoint) + "b"
    path = tmp_path / "journal.jsonl"
    written = _write_jsonl(path, [
        {"type": "result", "label": "r1", "result": "v1"},
        {"type": "result", "label": "r2", "result": char_value},
        {"type": "result", "label": "r3", "result": "v3"}])
    assert char_value.encode("utf-8") in written, (
        f"the fixture never put {name} raw in journal.jsonl")
    assert read_journal(path) == [
        {"label": "r1", "value": "v1"},
        {"label": "r2", "value": char_value},
        {"label": "r3", "value": "v3"}]


def test_read_journal_keeps_every_record_of_a_plain_file(tmp_path):
    path = tmp_path / "journal.jsonl"
    _write_jsonl(path, [
        {"type": "result", "label": "r1", "result": "v1"},
        {"type": "result", "label": "r2", "result": "a b"},
        {"type": "result", "label": "r3", "result": "v3"}])
    assert read_journal(path) == [
        {"label": "r1", "value": "v1"},
        {"label": "r2", "value": "a b"},
        {"label": "r3", "value": "v3"}]


def test_read_journal_ends_a_record_at_a_lone_carriage_return(tmp_path):
    path = tmp_path / "journal.jsonl"
    written = _write_jsonl(path, [
        {"type": "result", "label": "r1", "result": "v1"},
        {"type": "result", "label": "r2", "result": "a b"},
        {"type": "result", "label": "r3", "result": "v3"}],
        line_end=_CARRIAGE_RETURN)
    assert _CARRIAGE_RETURN.encode("utf-8") in written, (
        "the fixture never put a lone carriage return raw in journal.jsonl")
    assert b"\n" not in written, (
        "journal.jsonl still holds a line feed, so it is not a lone-CR file")
    assert read_journal(path) == [
        {"label": "r1", "value": "v1"},
        {"label": "r2", "value": "a b"},
        {"label": "r3", "value": "v3"}]


# ---------------------------------------------------------------------------
# the_gate_disclosure_reader -- ambitgraph/gate_check.py, inside gate_check
# ---------------------------------------------------------------------------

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

    @param repo: the repository's working directory, created if missing (Path)
    @return: None
    """
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q")
    _git(repo, "config", "core.autocrlf", "false")
    _git(repo, "config", "core.safecrlf", "false")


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


def _write_ratified_map(scan, units):
    """Write SCAN's map/ratified_map.json naming UNITS as the whole map.

    @param scan: the scan directory gate_check reads (Path)
    @param units: the mapped units (list of dict)
    @return: None
    """
    (scan / "map").mkdir(parents=True)
    (scan / "map" / "ratified_map.json").write_text(
        json.dumps({"units": units}), encoding="utf-8")


def _build_shift_world(base_dir, note_lines):
    """Repository + scan for a mapped unit with its copy added below
    NOTE_LINES, unchanged by the diff.

    @param base_dir: the directory this build's repo/scan live under (Path)
    @param note_lines: unchanged lines placed above the copy (list of str)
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


def _write_disclosures(scan, middle_description, at, line_end="\n"):
    """Write SCAN's map/disclosures.jsonl as three records: two harmless
    fillers around one disclosure naming the mapped unit's own anchor.

    @param scan: the scan directory gate_check reads (Path)
    @param middle_description: the covering disclosure's own description (str)
    @param at: the ISO-8601 timestamp every record carries (str)
    @param line_end: the ending written after every line (str)
    @return: the exact bytes written (bytes)
    """
    return _write_jsonl(scan / "map" / "disclosures.jsonl", [
        {"description": "unrelated filler one", "planned_anchor": "",
         "reason": "", "at": at},
        {"description": middle_description,
         "planned_anchor": _MAPPED_UNIT["anchor"], "reason": "", "at": at},
        {"description": "unrelated filler two", "planned_anchor": "",
         "reason": "", "at": at}], line_end)


@pytest.mark.parametrize("name,codepoint", _SPECIAL_CHARS, ids=_SPECIAL_IDS)
def test_the_gate_disclosure_reader_keeps_a_record_whose_text_holds(
        tmp_path, name, codepoint):
    char_value = "a" + chr(codepoint) + "b"
    char_repo, char_scan = _build_shift_world(tmp_path / "char", ["# holder"])
    plain_repo, plain_scan = _build_shift_world(tmp_path / "plain", ["# holder"])
    # captured after both commits, so it postdates each repo's own base epoch
    at = datetime.now().isoformat(timespec="seconds")
    written = _write_disclosures(char_scan, char_value, at)
    _write_disclosures(plain_scan, "a b", at)
    assert char_value.encode("utf-8") in written, (
        f"the fixture never put {name} raw in disclosures.jsonl")

    plain_result = gate_check(plain_scan, plain_repo, base="HEAD")
    assert plain_result["ok"] is True
    [plain_finding] = plain_result["findings"]
    assert plain_finding["disclosed"] is True

    char_result = gate_check(char_scan, char_repo, base="HEAD")
    assert char_result["ok"] is True, (
        f"gate_check stopped treating the copy as disclosed with {name} in "
        f"the covering disclosure's own description")
    [char_finding] = char_result["findings"]
    assert char_finding["disclosed"] is True


def test_the_gate_disclosure_reader_keeps_every_record_of_a_plain_file(tmp_path):
    repo, scan = _build_shift_world(tmp_path, ["# holder"])
    at = datetime.now().isoformat(timespec="seconds")
    _write_disclosures(scan, "a b", at)
    result = gate_check(scan, repo, base="HEAD")
    assert result["ok"] is True
    [finding] = result["findings"]
    assert finding["disclosed"] is True


def test_the_gate_disclosure_reader_ends_a_record_at_a_lone_carriage_return(
        tmp_path):
    repo, scan = _build_shift_world(tmp_path, ["# holder"])
    at = datetime.now().isoformat(timespec="seconds")
    written = _write_disclosures(scan, "a b", at, line_end=_CARRIAGE_RETURN)
    assert _CARRIAGE_RETURN.encode("utf-8") in written, (
        "the fixture never put a lone carriage return raw in "
        "disclosures.jsonl")
    assert b"\n" not in written, (
        "disclosures.jsonl still holds a line feed, so it is not a "
        "lone-CR file")
    result = gate_check(scan, repo, base="HEAD")
    assert result["ok"] is True
    [finding] = result["findings"]
    assert finding["disclosed"] is True


# ---------------------------------------------------------------------------
# the_cli_event_reader -- ambitgraph/cli.py::_load_events
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("name,codepoint", _SPECIAL_CHARS, ids=_SPECIAL_IDS)
def test_the_cli_event_reader_keeps_a_record_whose_text_holds(
        tmp_path, name, codepoint):
    char_value = "a" + chr(codepoint) + "b"
    rows = [{"id": "e1", "note": "n1"}, {"id": "e2", "note": char_value},
            {"id": "e3", "note": "n3"}]
    written = _write_jsonl(tmp_path / "events.jsonl", rows)
    assert char_value.encode("utf-8") in written, (
        f"the fixture never put {name} raw in events.jsonl")
    assert _load_events(tmp_path) == rows


def test_the_cli_event_reader_keeps_every_record_of_a_plain_file(tmp_path):
    rows = [{"id": "e1", "note": "n1"}, {"id": "e2", "note": "a b"},
            {"id": "e3", "note": "n3"}]
    _write_jsonl(tmp_path / "events.jsonl", rows)
    assert _load_events(tmp_path) == rows


def test_the_cli_event_reader_ends_a_record_at_a_lone_carriage_return(tmp_path):
    rows = [{"id": "e1", "note": "n1"}, {"id": "e2", "note": "a b"},
            {"id": "e3", "note": "n3"}]
    written = _write_jsonl(tmp_path / "events.jsonl", rows,
                           line_end=_CARRIAGE_RETURN)
    assert _CARRIAGE_RETURN.encode("utf-8") in written, (
        "the fixture never put a lone carriage return raw in events.jsonl")
    assert b"\n" not in written, (
        "events.jsonl still holds a line feed, so it is not a lone-CR file")
    assert _load_events(tmp_path) == rows


# ---------------------------------------------------------------------------
# the_cli_disclosure_reader -- ambitgraph/cli.py::_load_disclosures
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("name,codepoint", _SPECIAL_CHARS, ids=_SPECIAL_IDS)
def test_the_cli_disclosure_reader_keeps_a_record_whose_text_holds(
        tmp_path, name, codepoint):
    char_value = "a" + chr(codepoint) + "b"
    rows = [{"description": "d1"}, {"description": char_value},
            {"description": "d3"}]
    written = _write_jsonl(tmp_path / "map" / "disclosures.jsonl", rows)
    assert char_value.encode("utf-8") in written, (
        f"the fixture never put {name} raw in disclosures.jsonl")
    got, total = _load_disclosures(tmp_path)
    assert got == rows
    assert total == len(rows)


def test_the_cli_disclosure_reader_keeps_every_record_of_a_plain_file(tmp_path):
    rows = [{"description": "d1"}, {"description": "a b"},
            {"description": "d3"}]
    _write_jsonl(tmp_path / "map" / "disclosures.jsonl", rows)
    got, total = _load_disclosures(tmp_path)
    assert got == rows
    assert total == len(rows)


def test_the_cli_disclosure_reader_ends_a_record_at_a_lone_carriage_return(
        tmp_path):
    rows = [{"description": "d1"}, {"description": "a b"},
            {"description": "d3"}]
    written = _write_jsonl(tmp_path / "map" / "disclosures.jsonl", rows,
                           line_end=_CARRIAGE_RETURN)
    assert _CARRIAGE_RETURN.encode("utf-8") in written, (
        "the fixture never put a lone carriage return raw in "
        "disclosures.jsonl")
    assert b"\n" not in written, (
        "disclosures.jsonl still holds a line feed, so it is not a "
        "lone-CR file")
    got, total = _load_disclosures(tmp_path)
    assert got == rows
    assert total == len(rows)


# ---------------------------------------------------------------------------
# the_responsibility_reader -- ambitgraph/responsibility.py::_read_raw
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("name,codepoint", _SPECIAL_CHARS, ids=_SPECIAL_IDS)
def test_the_responsibility_reader_keeps_a_record_whose_text_holds(
        tmp_path, name, codepoint):
    char_value = "a" + chr(codepoint) + "b"
    path = tmp_path / "responsibility.jsonl"
    rows = [{"node": "src/a.py", "chain": ["Alice"], "state": "on", "why": "w1"},
            {"node": "src/b.py", "chain": ["Bob"], "state": "on",
             "why": char_value},
            {"node": "src/c.py", "chain": ["Cal"], "state": "on", "why": "w3"}]
    written = _write_jsonl(path, rows)
    assert char_value.encode("utf-8") in written, (
        f"the fixture never put {name} raw in responsibility.jsonl")
    records, damaged = _read_raw(path)
    assert damaged is None, (
        f"the record holding {name} broke trust in the whole file: {damaged}")
    assert records == rows


def test_the_responsibility_reader_keeps_every_record_of_a_plain_file(tmp_path):
    path = tmp_path / "responsibility.jsonl"
    rows = [{"node": "src/a.py", "chain": ["Alice"], "state": "on", "why": "w1"},
            {"node": "src/b.py", "chain": ["Bob"], "state": "on", "why": "a b"},
            {"node": "src/c.py", "chain": ["Cal"], "state": "on", "why": "w3"}]
    _write_jsonl(path, rows)
    records, damaged = _read_raw(path)
    assert damaged is None
    assert records == rows


def test_the_responsibility_reader_ends_a_record_at_a_lone_carriage_return(
        tmp_path):
    path = tmp_path / "responsibility.jsonl"
    rows = [{"node": "src/a.py", "chain": ["Alice"], "state": "on", "why": "w1"},
            {"node": "src/b.py", "chain": ["Bob"], "state": "on", "why": "a b"},
            {"node": "src/c.py", "chain": ["Cal"], "state": "on", "why": "w3"}]
    written = _write_jsonl(path, rows, line_end=_CARRIAGE_RETURN)
    assert _CARRIAGE_RETURN.encode("utf-8") in written, (
        "the fixture never put a lone carriage return raw in "
        "responsibility.jsonl")
    assert b"\n" not in written, (
        "responsibility.jsonl still holds a line feed, so it is not a "
        "lone-CR file")
    records, damaged = _read_raw(path)
    assert damaged is None
    assert records == rows


@pytest.mark.parametrize("name,codepoint", _SPECIAL_CHARS, ids=_SPECIAL_IDS)
def test_the_responsibility_reader_numbers_a_bad_line_as_an_editor_does_below_a_record_holding(
        tmp_path, name, codepoint):
    char_value = "a" + chr(codepoint) + "b"
    path = tmp_path / "responsibility.jsonl"
    written = _write_jsonl(path, [
        {"node": "src/a.py", "chain": ["Alice"], "state": "on",
         "why": char_value},
        {"node": "src/b.py", "chain": ["Bob"], "state": "on", "why": "plain"},
        "not actually json"])
    assert char_value.encode("utf-8") in written, (
        f"the fixture never put {name} raw in responsibility.jsonl")
    _records, damaged = _read_raw(path)
    assert damaged == "line 3 is not JSON", (
        f"the malformed line was not named as line 3 below a record "
        f"holding {name}: {damaged!r}")
