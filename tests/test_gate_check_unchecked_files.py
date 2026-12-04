"""gate_check accounts for every file a change leaves content in.

Each such file lands in exactly one bucket: read and fingerprinted,
UNCHECKED (the check could not read it, or the added lines it read are not
the lines git counted), or EXEMPT (a gitlink, or content the scan's own
rule calls binary). The result carries the buckets as "unchecked_files",
"exempt_files" and "file_coverage"; an unchecked file makes the run
INCOMPLETE, with its own report line and exit code. Every new key is read
with .get, so a result without it fails a test at that test's own assert.
"""
import hashlib
import json
import os
import subprocess
from pathlib import Path

import pytest

from ambitgraph import gate_check as gc
from ambitgraph.gate_check import format_findings, gate_check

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

#: the base commit's one unchanged line in app/holder.py, the file most
#: pins below extend.
_HOLDER_LINE = "# holder module"

#: a root file name carrying a leading space, built with chr() so the
#: character never appears raw in this file.
_LEAD_NAME = chr(32) + "lead.py"
_LEAD_LINE = "# lead module"

#: an image's bytes before and after a change. Each opens with the PNG
#: signature, never with a byte-order mark -- the scan's own rule reads a file
#: that opens with one as encoded text -- and neither is valid UTF-8, so the
#: rule calls both binary.
_PNG_SIGNATURE = bytes([0x89]) + b"PNG" + bytes([13, 10, 26, 10])
_LOGO_BASE = _PNG_SIGNATURE + bytes(range(256)) * 40
_LOGO_CHANGED = _PNG_SIGNATURE + bytes(reversed(range(256))) * 40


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


def _git_capture(repo, *args):
    """Run one git subcommand under REPO and return its stdout as text.

    @param repo: the repository's working directory (Path)
    @param args: the git subcommand and its own arguments (str)
    @return: the decoded stdout (str)
    """
    proc = subprocess.run(["git", "-C", str(repo)] + list(args),
                          check=True, capture_output=True)
    return proc.stdout.decode("utf-8", "replace")


def _name_status_records(output):
    """Split the NUL-separated output of `git diff --name-status -z` into one record per file.

    @param output: the decoded stdout of the call (str)
    @return: one (status, paths) pair per changed file, a rename or copy holding two paths and any other status one (list of tuple)
    """
    fields = [field for field in output.split("\0") if field]   # every non-empty NUL-separated field
    records = []
    at = 0
    while at < len(fields):
        # a rename or copy status (R or C plus a score) is followed by two paths, any other status by one
        width = 2 if fields[at][0] in "RC" else 1
        records.append((fields[at], fields[at + 1:at + 1 + width]))   # the status and the path fields it consumes
        at += 1 + width
    return records


def _git_init(repo):
    """Create REPO as a fresh git repository, isolated from host config.
    Logic: several pins below write bytes carrying a literal carriage
    return, so a host's own global autocrlf/safecrlf setting must never
    rewrite them; a fixed local identity keeps every commit's author
    independent of the host's own.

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
    """Return a fresh, empty directory under TMP_PATH for use as every commit's core.hooksPath.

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


def _stage_nested_repo(repo, tmp_path):
    """Create "sub" as its own git repository with one commit, staged in REPO as a gitlink.
    Logic: a real nested .git directory makes `git add` stage it as a
    gitlink entry rather than its files; called from _build_world before
    the outer base commit, so the gitlink rides along in that same commit.

    @param repo: the outer repository's working directory (Path)
    @param tmp_path: pytest's tmp_path fixture value, for the shared hooks directory (Path)
    @return: None
    """
    sub = repo / "sub"
    _git_init(sub)
    (sub / "file.txt").write_text("sub content\n", encoding="utf-8")
    _commit_all(sub, "sub base", _hooks_dir(tmp_path))
    _git(repo, "add", "sub")


def _build_world(tmp_path, extra_files=None, gitattributes=None, setup=None):
    """Build the common base world: the mapped unit, one holder file, and the scan's ratified map.
    Logic: writes app/billing.py (the mapped unit's own base body) and
    app/holder.py (one unchanged line), any EXTRA_FILES, and an optional
    .gitattributes; runs SETUP before staging anything, for a pin that
    needs its own nested repository on disk first; then makes one base
    commit and writes the scan's ratified map alongside it.

    @param tmp_path: pytest's tmp_path fixture value, for the repo, the
        scan directory and the shared hooks directory (Path)
    @param extra_files: additional paths committed in the base, keyed by
        their repo-relative path (dict of str to bytes, or None)
    @param gitattributes: the base commit's .gitattributes content, or
        None to omit the file (str or None)
    @param setup: called as SETUP(repo, tmp_path) after every file above
        is written but before the base commit, or None to skip it (callable or None)
    @return: (repo, scan) with the base commit made and the scan written (tuple of Path)
    """
    repo, scan = tmp_path / "repo", tmp_path / "scan"
    _git_init(repo)
    (repo / "app").mkdir(parents=True)
    (repo / "app" / "billing.py").write_bytes(_UNIT_BODY.encode("utf-8"))
    (repo / "app" / "holder.py").write_bytes(
        (_HOLDER_LINE + "\n").encode("utf-8"))
    if gitattributes is not None:
        (repo / ".gitattributes").write_bytes(gitattributes.encode("utf-8"))
    for rel_path, content in (extra_files or {}).items():   # rel_path: a repo-relative extra path
        target = repo / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    if setup is not None:
        setup(repo, tmp_path)
    _commit_all(repo, "base", _hooks_dir(tmp_path))
    _write_ratified_map(scan, [_MAPPED_UNIT])
    return repo, scan


def _append_lines(path, lines):
    """Append LINES to PATH's current bytes as one line-feed-joined, line-feed-ended block.

    @param path: the file to extend (Path)
    @param lines: the lines to add after the file's current content (list of str)
    @return: None
    """
    path.write_bytes(path.read_bytes() + ("\n".join(lines) + "\n").encode("utf-8"))


def _assert_incomplete(result):
    """Assert RESULT is the gate's reported INCOMPLETE state.
    Logic: ok is False, the report names "gate check: INCOMPLETE", and the
    clean-pass sentence never prints alongside it.

    @param result: gate_check's own return value (dict)
    @return: None
    """
    assert result["ok"] is False
    report = format_findings(result)
    assert "gate check: INCOMPLETE" in report
    assert "no regeneration" not in report


def _assert_copy_reported_and_file_read(result, file_name):
    """Assert RESULT holds an undisclosed finding in FILE_NAME and counts that file as read.

    @param result: gate_check's own return value (dict)
    @param file_name: the changed file the copy was added to (str)
    @return: None
    """
    assert any(f.get("file") == file_name and f.get("disclosed") is False
               for f in result["findings"])
    assert result.get("unchecked_files") == []
    assert (result.get("file_coverage") or {}).get("read") == 1


def test_a_copy_in_a_file_with_a_nul_byte_is_reported(tmp_path):
    repo, scan = _build_world(tmp_path)
    holder = repo / "app" / "holder.py"
    # a NUL byte anywhere in the file's bytes is git's own binary signal
    extra = [_HOLDER_LINE] + _COPY_BODY.splitlines() + [
        "# marker" + chr(0) + "byte"]
    holder.write_bytes(("\n".join(extra) + "\n").encode("utf-8"))
    result = gate_check(scan, repo, base="HEAD")
    _assert_copy_reported_and_file_read(result, "app/holder.py")


def test_a_copy_in_a_file_a_diff_attribute_excludes_is_reported(tmp_path):
    repo, scan = _build_world(tmp_path, gitattributes="*.py -diff\n")
    _append_lines(repo / "app" / "holder.py", _COPY_BODY.splitlines())
    result = gate_check(scan, repo, base="HEAD")
    _assert_copy_reported_and_file_read(result, "app/holder.py")


def test_a_copy_in_a_lock_file_excluded_from_diff_by_name_is_reported(tmp_path):
    repo, scan = _build_world(
        tmp_path, extra_files={"deps.lock": b"# lock file\n"},
        gitattributes="deps.lock -diff\n")
    _append_lines(repo / "deps.lock", _COPY_BODY.splitlines())
    result = gate_check(scan, repo, base="HEAD")
    _assert_copy_reported_and_file_read(result, "deps.lock")


def test_a_copy_whose_lines_end_in_carriage_returns_only_is_reported(tmp_path):
    repo, scan = _build_world(tmp_path)
    holder = repo / "app" / "holder.py"
    # the copy's own lines joined and ended by a lone carriage return --
    # git's LF-only line counter reads the whole block as one added line
    tail = chr(13).join(_COPY_BODY.splitlines()) + chr(13)
    holder.write_bytes((_HOLDER_LINE + "\n" + tail).encode("utf-8"))
    result = gate_check(scan, repo, base="HEAD")
    _assert_copy_reported_and_file_read(result, "app/holder.py")


#: a mapped unit two lines long, so a whole copy of it is under the size floor
_TINY_BODY = ("def tiny_total(rows, fee):\n"
              "    return sum(row.amount * row.qty for row in rows) + fee.amount\n")
_TINY_UNIT = {"anchor": "app/tiny.py::tiny_total", "file": "app/tiny.py",
              "hook": "tiny_total", "status": "ratified", "hint": "tiny total",
              "ev": "sums the rows and the fee"}


def test_a_copy_of_a_two_line_unit_ended_by_carriage_returns_is_under_the_size_floor(
        tmp_path, monkeypatch):
    repo, scan = _build_world(tmp_path, extra_files={"app/tiny.py": _TINY_BODY.encode("utf-8")})
    (scan / "map" / "ratified_map.json").write_text(
        json.dumps({"units": [_MAPPED_UNIT, _TINY_UNIT]}), encoding="utf-8")
    # the unit's two lines in one git line, each ended by a lone carriage return
    tail = chr(13).join(_TINY_BODY.splitlines()) + chr(13)
    (repo / "app" / "holder.py").write_bytes((_HOLDER_LINE + "\n" + tail).encode("utf-8"))
    # the fixture's own premise: with the floor at two lines, the same change is a finding
    with monkeypatch.context() as lowered:
        lowered.setattr(gc, "_MIN_BLOCK_LINES", 2)
        lowered_result = gate_check(scan, repo, base="HEAD")
    assert any(f.get("file") == "app/holder.py" for f in lowered_result["findings"])
    result = gate_check(scan, repo, base="HEAD")
    assert result["findings"] == []
    assert result.get("unchecked_files") == []
    assert result["ok"] is True


def test_any_change_to_a_file_of_carriage_return_only_line_ends_reads_it_whole(
        tmp_path):
    # the whole file is one line to git, so a change to its last line is a
    # change of that one line: a copy the file already held is read as added
    classic = [_HOLDER_LINE] + _COPY_BODY.splitlines() + ["# tail"]
    base_bytes = (chr(13).join(classic) + chr(13)).encode("utf-8")
    repo, scan = _build_world(tmp_path, extra_files={"app/classic.py": base_bytes})
    edited = classic[:-1] + ["# tail, edited"]
    (repo / "app" / "classic.py").write_bytes(
        (chr(13).join(edited) + chr(13)).encode("utf-8"))
    result = gate_check(scan, repo, base="HEAD")
    assert any(f.get("file") == "app/classic.py" for f in result["findings"])
    assert result.get("unchecked_files") == []


@pytest.mark.parametrize("tracked", [True, False], ids=["tracked", "untracked"])
def test_a_file_in_utf16_with_a_byte_order_mark_is_unchecked_not_read_as_noise(
        tmp_path, tracked):
    # the mark, then the text two bytes a character: text by the scan's rule,
    # binary to git, and not text this check decodes
    mark = bytes([0xFF, 0xFE])
    extra_files = {"app/wide.py": mark + "x = 1\n".encode("utf-16-le")} if tracked else None
    repo, scan = _build_world(tmp_path, extra_files=extra_files)
    (repo / "app" / "wide.py").write_bytes(
        mark + ("x = 1\n" + _COPY_BODY).encode("utf-16-le"))
    result = gate_check(scan, repo, base="HEAD")
    assert result.get("unchecked_files") == [
        {"file": "app/wide.py", "reason": "utf16_or_utf32_text"}]
    _assert_incomplete(result)


def test_a_file_the_text_diff_does_not_name_is_unchecked(tmp_path, monkeypatch):
    repo, scan = _build_world(tmp_path)
    holder = repo / "app" / "holder.py"
    extra = [_HOLDER_LINE] + _COPY_BODY.splitlines() + [
        "# marker" + chr(0) + "byte"]
    holder.write_bytes(("\n".join(extra) + "\n").encode("utf-8"))
    original_added_blocks = gc._added_blocks

    def _nothing_under_text(*args, **kwargs):
        """Call the real _added_blocks, and answer nothing when it is asked to read files as text.

        @param args: positional arguments forwarded to the real _added_blocks
        @param kwargs: keyword arguments forwarded to the real _added_blocks
        @return: the real call's values, or as many empty dicts for a call that names --text (tuple of dict)
        """
        answer = original_added_blocks(*args, **kwargs)
        if "--text" in (kwargs.get("extra") or ()):
            return tuple({} for _ in answer)
        return answer

    monkeypatch.setattr(gc, "_added_blocks", _nothing_under_text)
    result = gate_check(scan, repo, base="HEAD")
    assert result.get("unchecked_files") == [
        {"file": "app/holder.py", "reason": "added_lines_not_matched"}]
    _assert_incomplete(result)


def test_a_changed_image_is_never_handed_to_the_text_diff(tmp_path, monkeypatch):
    # a control: content the scan's rule calls binary stays exempt and out of every --text call
    repo, scan = _build_world(
        tmp_path, extra_files={"assets/logo.png": _LOGO_BASE})
    (repo / "assets" / "logo.png").write_bytes(_LOGO_CHANGED)
    original_git_bytes = gc._git_bytes
    text_calls = []                     # the arguments of every git call that names --text

    def _recording(repo_path, *args, **kwargs):
        """Record a git call that names --text, then make the real call.

        @param repo_path: the repository the call runs under (Path)
        @param args: the git arguments (str)
        @param kwargs: keyword arguments forwarded to the real _git_bytes
        @return: the real call's output (bytes)
        """
        if "--text" in args:
            text_calls.append(args)
        return original_git_bytes(repo_path, *args, **kwargs)

    monkeypatch.setattr(gc, "_git_bytes", _recording)
    result = gate_check(scan, repo, base="HEAD")
    assert result.get("exempt_files") == [
        {"file": "assets/logo.png", "reason": "binary_content"}]
    assert not any("logo.png" in argument for call in text_calls for argument in call)


def test_a_leading_space_in_the_file_name_is_unchecked_as_added_lines_not_matched(
        tmp_path):
    repo, scan = _build_world(
        tmp_path, extra_files={_LEAD_NAME: (_LEAD_LINE + "\n").encode("utf-8")})
    _append_lines(repo / _LEAD_NAME, _COPY_BODY.splitlines())
    result = gate_check(scan, repo, base="HEAD")
    assert result.get("unchecked_files") == [
        {"file": _LEAD_NAME, "reason": "added_lines_not_matched"}]
    _assert_incomplete(result)


def test_a_hunk_parser_that_drops_the_last_added_line_is_unchecked(
        tmp_path, monkeypatch):
    repo, scan = _build_world(tmp_path)
    _append_lines(repo / "app" / "holder.py", _COPY_BODY.splitlines())
    original_added_blocks = gc._added_blocks

    def _drop_last_line(*args, **kwargs):
        """Call the real _added_blocks, then shorten app/holder.py's own last added range by one.

        @param args: positional arguments forwarded to the real _added_blocks
        @param kwargs: keyword arguments forwarded to the real _added_blocks
        @return: the real call's values with app/holder.py's last range's end
                 reduced by one in merged and raw, or that range dropped if it
                 would become empty (tuple of dict)
        """
        merged, raw, *rest = original_added_blocks(*args, **kwargs)
        for mapping in (merged, raw):   # mapping: either the coalesced or the raw per-file dict
            ranges = mapping.get("app/holder.py")
            if ranges:
                start, end = ranges[-1]
                if end > start:
                    ranges[-1] = (start, end - 1)
                else:
                    ranges.pop()
        return (merged, raw, *rest)

    monkeypatch.setattr(gc, "_added_blocks", _drop_last_line)
    result = gate_check(scan, repo, base="HEAD")
    unchecked = result.get("unchecked_files") or []
    rows = [u for u in unchecked if u.get("file") == "app/holder.py"]
    assert rows == [{"file": "app/holder.py", "reason": "added_lines_not_matched"}]
    assert result["ok"] is False


def test_a_file_whose_read_raises_is_unchecked_as_unreadable(tmp_path, monkeypatch):
    repo, scan = _build_world(tmp_path)
    _append_lines(repo / "app" / "holder.py", _COPY_BODY.splitlines())
    original_read_bytes = Path.read_bytes

    def _fail_on_holder(self, *args, **kwargs):
        """Raise OSError for app/holder.py under REPO; call the original read_bytes otherwise.

        @param self: the Path instance read_bytes was called on
        @param args: positional arguments forwarded to the original read_bytes
        @param kwargs: keyword arguments forwarded to the original read_bytes
        @return: the original call's result for any other path (bytes)
        @raises OSError: SELF names holder.py under REPO
        """
        if self.name == "holder.py" and repo in self.parents:
            raise OSError("synthetic read failure")
        return original_read_bytes(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_bytes", _fail_on_holder)
    result = gate_check(scan, repo, base="HEAD")
    assert result.get("unchecked_files") == [
        {"file": "app/holder.py", "reason": "unreadable"}]
    _assert_incomplete(result)


def test_a_file_cut_short_of_gits_line_count_is_unchecked_as_lines_past_end(
        tmp_path, monkeypatch):
    repo, scan = _build_world(tmp_path)
    _append_lines(repo / "app" / "holder.py", _COPY_BODY.splitlines())
    original_git_lines = gc._git_lines

    def _drop_last_overall(*args, **kwargs):
        """Call the real _git_lines, then drop its own last element.

        @param args: positional arguments forwarded to the real _git_lines
        @param kwargs: keyword arguments forwarded to the real _git_lines
        @return: the real result without its last line (list of str)
        """
        lines = original_git_lines(*args, **kwargs)
        return lines[:-1]

    monkeypatch.setattr(gc, "_git_lines", _drop_last_overall)
    result = gate_check(scan, repo, base="HEAD")
    unchecked = result.get("unchecked_files") or []
    rows = [u for u in unchecked if u.get("file") == "app/holder.py"]
    assert rows == [{"file": "app/holder.py", "reason": "lines_past_end"}]
    assert result["ok"] is False


def test_a_changed_image_is_exempt_as_binary_content(tmp_path):
    repo, scan = _build_world(
        tmp_path, extra_files={"assets/logo.png": _LOGO_BASE})
    (repo / "assets" / "logo.png").write_bytes(_LOGO_CHANGED)
    result = gate_check(scan, repo, base="HEAD")
    assert result.get("exempt_files") == [
        {"file": "assets/logo.png", "reason": "binary_content"}]
    assert result.get("unchecked_files") == []
    assert result["ok"] is True
    report = format_findings(result)
    assert all(not line.startswith("UNCHECKED:") for line in report.splitlines())


def test_a_gitlink_bump_is_exempt_as_not_a_regular_file(tmp_path):
    repo, scan = _build_world(tmp_path, setup=_stage_nested_repo)
    sub = repo / "sub"
    # a second commit inside sub moves its own HEAD past the sha the
    # outer repo's gitlink still records, with no outer commit at all
    (sub / "file.txt").write_text("sub content, bumped\n", encoding="utf-8")
    _commit_all(sub, "sub bump", _hooks_dir(tmp_path))
    result = gate_check(scan, repo, base="HEAD")
    assert result.get("exempt_files") == [
        {"file": "sub", "reason": "not_a_regular_file"}]
    assert result.get("unchecked_files") == []
    assert result["ok"] is True


def test_a_mode_only_change_touches_no_bucket(tmp_path):
    repo, scan = _build_world(tmp_path)
    # the mode is taken from the index on every platform, so the change is the same everywhere
    _git(repo, "config", "core.filemode", "false")
    _git(repo, "update-index", "--chmod=+x", "app/holder.py")
    # the fixture's own premise: a mode-only change counts as 0 added,
    # 0 removed lines in git's own accounting
    numstat = _git_capture(repo, "diff", "--numstat", "-z", "HEAD")
    assert numstat.startswith("0\t0\t")
    result = gate_check(scan, repo, base="HEAD")
    coverage = result.get("file_coverage") or {}
    assert coverage == {"with_content": 0, "read": 0, "unchecked": 0,
                        "exempt": 0}
    assert result["ok"] is True


def test_one_change_fills_the_read_unchecked_and_exempt_buckets(tmp_path):
    repo, scan = _build_world(
        tmp_path, extra_files={
            _LEAD_NAME: (_LEAD_LINE + "\n").encode("utf-8"),
            "assets/logo.png": _LOGO_BASE})
    _append_lines(repo / "app" / "holder.py", _COPY_BODY.splitlines())
    _append_lines(repo / _LEAD_NAME, _COPY_BODY.splitlines())
    (repo / "assets" / "logo.png").write_bytes(_LOGO_CHANGED)
    result = gate_check(scan, repo, base="HEAD")
    coverage = result.get("file_coverage") or {}
    assert coverage == {"with_content": 3, "read": 1, "unchecked": 1,
                        "exempt": 1}


def test_the_command_exits_3_for_an_unchecked_file_with_no_finding(tmp_path):
    from ambitgraph.cli import main
    repo, scan = _build_world(
        tmp_path, extra_files={_LEAD_NAME: (_LEAD_LINE + "\n").encode("utf-8")})
    _append_lines(repo / _LEAD_NAME, _COPY_BODY.splitlines())
    rc = main(["gate", "check", "--scan", str(scan), "--repo", str(repo)])
    assert rc == 3


def test_the_command_exits_2_for_an_unchecked_file_beside_an_undisclosed_finding(
        tmp_path):
    from ambitgraph.cli import main
    repo, scan = _build_world(
        tmp_path, extra_files={_LEAD_NAME: (_LEAD_LINE + "\n").encode("utf-8")})
    _append_lines(repo / _LEAD_NAME, _COPY_BODY.splitlines())
    _append_lines(repo / "app" / "holder.py", _COPY_BODY.splitlines())
    rc = main(["gate", "check", "--scan", str(scan), "--repo", str(repo)])
    assert rc == 2


def test_seven_unchecked_files_of_one_class_report_five_names_and_an_ellipsis(
        tmp_path):
    names = [chr(32) + f"lead{n}.py" for n in range(1, 8)]
    extra_files = {name: (_LEAD_LINE + "\n").encode("utf-8") for name in names}
    repo, scan = _build_world(tmp_path, extra_files=extra_files)
    for name in names:   # name: one of the seven leading-space root files
        _append_lines(repo / name, ["# one extra line"])
    result = gate_check(scan, repo, base="HEAD")
    report = format_findings(result)
    unchecked_lines = [line for line in report.splitlines()
                       if line.startswith("UNCHECKED:")]
    assert len(unchecked_lines) == 1
    [line] = unchecked_lines
    assert chr(0x2026) in line   # the ellipsis the report appends past five names
    shown = sum(1 for n in range(1, 8) if f"lead{n}.py" in line)
    assert shown == 5
    unchecked_files = result.get("unchecked_files") or []
    assert len(unchecked_files) == 7


def test_a_renamed_file_with_an_added_copy_is_read_under_its_new_name(tmp_path):
    filler = "\n".join(f"value_{n} = {n}" for n in range(40)) + "\n"
    repo, scan = _build_world(
        tmp_path, extra_files={"app/existing.py": filler.encode("utf-8")})
    _git(repo, "mv", "app/existing.py", "app/moved.py")
    _append_lines(repo / "app" / "moved.py", _COPY_BODY.splitlines())
    # the fixture's own premise: git detects the rename once asked to (-M)
    status = _git_capture(repo, "diff", "-M", "--name-status", "-z", "HEAD")
    assert any(kind.startswith("R") for kind, _ in _name_status_records(status))
    result = gate_check(scan, repo, base="HEAD")
    assert result.get("unchecked_files") == []
    findings = result.get("findings") or []
    assert any(f.get("file") == "app/moved.py" for f in findings)
    coverage = result.get("file_coverage") or {}
    assert coverage.get("read") == 1


def test_an_ordinary_copy_is_an_undisclosed_finding_with_nothing_unchecked(
        tmp_path):
    repo, scan = _build_world(tmp_path)
    _append_lines(repo / "app" / "holder.py", _COPY_BODY.splitlines())
    result = gate_check(scan, repo, base="HEAD")
    findings = result.get("findings") or []
    assert any(f.get("file") == "app/holder.py" and f.get("disclosed") is False
              for f in findings)
    # an ordinary change the check read whole leaves nothing unchecked
    assert result.get("unchecked_files") == []


def test_an_ordinary_clean_change_passes_with_no_regeneration(tmp_path):
    # a control: an ordinary change with no copy in it still passes, and says so
    repo, scan = _build_world(tmp_path)
    _append_lines(repo / "app" / "holder.py", ["# another comment"])
    result = gate_check(scan, repo, base="HEAD")
    assert result["ok"] is True
    assert "no regeneration" in format_findings(result)


def test_an_external_diff_driver_in_the_configuration_does_not_blind_the_check(
        tmp_path):
    repo, scan = _build_world(tmp_path)
    # "true" prints nothing, so a diff read through this driver holds no hunk
    _git(repo, "config", "diff.external", "true")
    _append_lines(repo / "app" / "holder.py", _COPY_BODY.splitlines())
    result = gate_check(scan, repo, base="HEAD")
    assert any(f.get("file") == "app/holder.py" for f in result["findings"])
    assert result.get("unchecked_files") == []


def test_a_text_conversion_in_the_configuration_does_not_blind_the_check(tmp_path):
    repo, scan = _build_world(tmp_path, gitattributes="*.py diff=blank\n")
    # the conversion prints nothing for any file, so a converted diff is empty
    _git(repo, "config", "diff.blank.textconv", "printf ''")
    _append_lines(repo / "app" / "holder.py", _COPY_BODY.splitlines())
    result = gate_check(scan, repo, base="HEAD")
    assert any(f.get("file") == "app/holder.py" for f in result["findings"])
    assert result.get("unchecked_files") == []


def test_a_pure_move_is_no_finding_where_the_configuration_turns_renames_off(
        tmp_path):
    repo, scan = _build_world(tmp_path)
    _git(repo, "config", "diff.renames", "false")
    _git(repo, "mv", "app/billing.py", "app/invoices.py")
    result = gate_check(scan, repo, base="HEAD")
    assert result["findings"] == []
    assert result["ok"] is True


def test_a_copy_in_an_untracked_file_is_reported(tmp_path):
    repo, scan = _build_world(tmp_path)
    # a new file never added to the index: no diff against the base names it
    (repo / "app" / "fresh.py").write_bytes(_COPY_BODY.encode("utf-8"))
    result = gate_check(scan, repo, base="HEAD")
    assert any(f.get("file") == "app/fresh.py" and f.get("disclosed") is False
              for f in result["findings"])
    coverage = result.get("file_coverage") or {}
    assert coverage == {"with_content": 1, "read": 1, "unchecked": 0,
                        "exempt": 0}


def test_an_untracked_file_an_ignore_rule_covers_is_not_read(tmp_path):
    # a control: an ignored file is not part of the change, with or without a copy in it
    repo, scan = _build_world(tmp_path, extra_files={".gitignore": b"scratch/\n"})
    (repo / "scratch").mkdir()
    (repo / "scratch" / "fresh.py").write_bytes(_COPY_BODY.encode("utf-8"))
    result = gate_check(scan, repo, base="HEAD")
    assert result["findings"] == []
    assert (result.get("file_coverage") or {}).get("with_content") == 0


def test_an_untracked_image_is_exempt_as_binary_content(tmp_path):
    repo, scan = _build_world(tmp_path)
    (repo / "assets").mkdir()
    (repo / "assets" / "new.png").write_bytes(_LOGO_BASE)
    result = gate_check(scan, repo, base="HEAD")
    assert result.get("exempt_files") == [
        {"file": "assets/new.png", "reason": "binary_content"}]
    assert result["ok"] is True


def test_an_untracked_nested_repository_is_exempt_as_not_a_regular_file(tmp_path):
    repo, scan = _build_world(tmp_path)
    # a repository of its own inside the working tree, never added to the outer one
    nested = repo / "vendored"
    _git_init(nested)
    (nested / "file.txt").write_text("nested content\n", encoding="utf-8")
    _commit_all(nested, "nested base", _hooks_dir(tmp_path))
    result = gate_check(scan, repo, base="HEAD")
    assert result.get("exempt_files") == [
        {"file": "vendored", "reason": "not_a_regular_file"}]
    assert result["ok"] is True


def test_an_empty_untracked_file_owes_no_reading(tmp_path):
    # a control: a file with no content is in no bucket
    repo, scan = _build_world(tmp_path)
    (repo / "app" / "empty.py").write_bytes(b"")
    result = gate_check(scan, repo, base="HEAD")
    assert (result.get("file_coverage") or {}).get("with_content") == 0
    assert result["ok"] is True


#: one hundred comment lines of bytes that are not valid UTF-8 and hold no NUL:
#: git diffs a file of them as text, and the scan's own rule calls it binary.
_HIGH_COMMENT = b"".join(b"# " + bytes([0xE9]) * 70 + b"\n" for _ in range(100))


def test_a_copy_in_a_file_git_diffs_as_text_is_read_whatever_the_binary_rule_says(
        tmp_path):
    from ambitgraph.inventory import _is_binary
    legacy = _HIGH_COMMENT + b"# legacy module\n"
    repo, scan = _build_world(tmp_path, extra_files={"app/legacy.py": legacy})
    _append_lines(repo / "app" / "legacy.py", _COPY_BODY.splitlines())
    # the fixture's own premise: the scan's rule calls these bytes binary
    assert _is_binary((repo / "app" / "legacy.py").read_bytes())
    result = gate_check(scan, repo, base="HEAD")
    _assert_copy_reported_and_file_read(result, "app/legacy.py")
    assert result.get("exempt_files") == []


@pytest.mark.parametrize("name,content,attributes", [
    ("assets/logo.png", _LOGO_BASE, None),
    ("data/list.txt", b"one\ntwo\nthree\n", "*.txt -diff\n"),
], ids=["an image", "a text file excluded from diff"])
def test_a_deleted_file_git_counts_no_lines_for_owes_no_reading(
        tmp_path, name, content, attributes):
    repo, scan = _build_world(tmp_path, extra_files={name: content},
                              gitattributes=attributes)
    (repo / name).unlink()
    result = gate_check(scan, repo, base="HEAD")
    assert result.get("unchecked_files") == []
    assert (result.get("file_coverage") or {}).get("with_content") == 0
    assert result["ok"] is True


def test_a_colour_setting_in_the_configuration_does_not_blind_the_check(tmp_path):
    repo, scan = _build_world(tmp_path)
    # every line of a coloured diff opens with an escape sequence, a hunk header too
    _git(repo, "config", "color.ui", "always")
    _append_lines(repo / "app" / "holder.py", _COPY_BODY.splitlines())
    result = gate_check(scan, repo, base="HEAD")
    _assert_copy_reported_and_file_read(result, "app/holder.py")


def test_a_hunk_context_setting_in_the_configuration_stops_no_clean_change(tmp_path):
    filler = [f"value_{n} = {n}" for n in range(40)]
    repo, scan = _build_world(
        tmp_path, extra_files={"app/existing.py": ("\n".join(filler) + "\n").encode("utf-8")})
    # with context between hunks, two additions two lines apart print as one hunk
    _git(repo, "config", "diff.interHunkContext", "3")
    filler.insert(10, "# note a")
    filler.insert(13, "# note b")
    (repo / "app" / "existing.py").write_bytes(("\n".join(filler) + "\n").encode("utf-8"))
    result = gate_check(scan, repo, base="HEAD")
    assert result.get("unchecked_files") == []
    assert result["ok"] is True


def test_an_exempt_file_is_named_on_a_report_line_of_its_own(tmp_path):
    repo, scan = _build_world(
        tmp_path, extra_files={"assets/logo.png": _LOGO_BASE})
    (repo / "assets" / "logo.png").write_bytes(_LOGO_CHANGED)
    result = gate_check(scan, repo, base="HEAD")
    report = format_findings(result).splitlines()
    exempt_lines = [line for line in report if line.startswith("EXEMPT:")]
    assert len(exempt_lines) == 1
    assert "logo.png" in exempt_lines[0]
    # a file the check declines to read does not change the verdict
    assert result["ok"] is True
    assert "no regeneration" in report[-1]


def test_seven_exempt_files_of_one_class_report_five_names_and_an_ellipsis(tmp_path):
    names = [f"assets/logo{n}.png" for n in range(1, 8)]
    repo, scan = _build_world(tmp_path, extra_files={name: _LOGO_BASE for name in names})
    for name in names:   # name: one of the seven images
        (repo / name).write_bytes(_LOGO_CHANGED)
    result = gate_check(scan, repo, base="HEAD")
    exempt_lines = [line for line in format_findings(result).splitlines()
                    if line.startswith("EXEMPT:")]
    assert len(exempt_lines) == 1
    [line] = exempt_lines
    assert chr(0x2026) in line
    assert sum(1 for n in range(1, 8) if f"logo{n}.png" in line) == 5


def test_the_mapped_units_own_file_taken_out_of_the_index_and_left_in_place_owes_no_reading(
        tmp_path):
    # git sees the file as it stood at the base, so it is no change at all
    repo, scan = _build_world(tmp_path)
    _git(repo, "rm", "--cached", "-q", "app/billing.py")
    result = gate_check(scan, repo, base="HEAD")
    assert result["findings"] == []
    assert (result.get("file_coverage") or {}).get("with_content") == 0
    assert result["ok"] is True


@pytest.mark.parametrize("key", ["unchecked_files", "exempt_files"])
def test_the_report_for_a_path_that_is_not_valid_text_encodes_as_utf8(key):
    # the character a file name's undecodable byte becomes when git's output is read
    name = "app/na" + chr(0xDCE9) + "me.py"
    reason = "added_lines_not_matched" if key == "unchecked_files" else "binary_content"
    result = {"ok": False, "base": "HEAD", "findings": [], "unresolved_units": [],
              "low_confidence_units": [], "unchecked_files": [], "exempt_files": [],
              "file_coverage": {}, "unparsed_disclosures": []}
    result[key] = [{"file": name, "reason": reason}]
    report = format_findings(result)
    encoded = None
    try:
        encoded = report.encode("utf-8")
    except UnicodeEncodeError:
        pass   # a report that cannot be written out is no report
    assert encoded is not None
    assert "me.py" in report


def _assert_moved_and_counted_as_binary(repo):
    """Assert the change in REPO is a move git detects, and that git counts no lines for it.

    @param repo: the repository's working directory (Path)
    @return: None
    """
    status = _git_capture(repo, "diff", "-M", "--name-status", "-z", "HEAD")
    assert any(kind.startswith("R") for kind, _ in _name_status_records(status))
    numstat = _git_capture(repo, "diff", "-M", "--numstat", "-z", "HEAD")
    assert numstat.startswith("-\t-\t")


def test_a_file_excluded_from_diff_and_moved_unchanged_is_no_finding(tmp_path):
    repo, scan = _build_world(tmp_path, gitattributes="*.py -diff\n")
    _git(repo, "mv", "app/billing.py", "app/invoices.py")
    _assert_moved_and_counted_as_binary(repo)
    result = gate_check(scan, repo, base="HEAD")
    assert result["findings"] == []
    assert result.get("unchecked_files") == []
    assert result["ok"] is True


def test_a_file_excluded_from_diff_moved_and_given_a_copy_reports_the_copy_alone(tmp_path):
    filler = "\n".join(f"value_{n} = {n}" for n in range(40)) + "\n"
    repo, scan = _build_world(
        tmp_path, extra_files={"app/existing.py": filler.encode("utf-8")},
        gitattributes="*.py -diff\n")
    _git(repo, "mv", "app/existing.py", "app/moved.py")
    _append_lines(repo / "app" / "moved.py", _COPY_BODY.splitlines())
    _assert_moved_and_counted_as_binary(repo)
    result = gate_check(scan, repo, base="HEAD")
    # the forty moved lines were there before the move: the finding holds the copy alone
    assert [f["lines"] for f in result["findings"] if f["file"] == "app/moved.py"] == ["41-49"]
    assert result.get("unchecked_files") == []
    assert (result.get("file_coverage") or {}).get("read") == 1


def _filter_keeping_three_lines(repo, tmp_path):
    """Configure a check-in filter that keeps a file's first three lines and drops the rest.

    @param repo: the repository's working directory (Path)
    @param tmp_path: pytest's tmp_path fixture value, unused here (Path)
    @return: None
    """
    _git(repo, "config", "filter.shrink.clean", "head -n 3")
    _git(repo, "config", "filter.shrink.smudge", "cat")


def _filter_printing_a_line_count(repo, tmp_path):
    """Configure a check-in filter that stores one line, the file's own line count, in place of its text.

    @param repo: the repository's working directory (Path)
    @param tmp_path: pytest's tmp_path fixture value, unused here (Path)
    @return: None
    """
    _git(repo, "config", "filter.count.clean", "wc -l")
    _git(repo, "config", "filter.count.smudge", "cat")


_THREE_LINES = ["first = 1", "second = 2", "third = 3"]


def test_a_file_whose_text_on_disk_runs_past_what_git_diffed_is_unchecked(tmp_path):
    # the mismatch is at lines no hunk touches: git diffed three lines, the file holds twelve
    repo, scan = _build_world(tmp_path, gitattributes="app/copy.py filter=shrink\n",
                              setup=_filter_keeping_three_lines)
    (repo / "app" / "copy.py").write_bytes(
        ("\n".join(_THREE_LINES + _COPY_BODY.splitlines()) + "\n").encode("utf-8"))
    _git(repo, "add", "app/copy.py")
    # the fixture's own premise: git counts the three lines its filter keeps, and no more
    assert _git_capture(repo, "diff", "--numstat", "-z", "HEAD").startswith("3\t0\t")
    result = gate_check(scan, repo, base="HEAD")
    assert result.get("unchecked_files") == [
        {"file": "app/copy.py", "reason": "diffed_text_not_matched"}]
    _assert_incomplete(result)


def test_a_file_git_diffs_through_a_replacing_filter_is_unchecked(tmp_path):
    repo, scan = _build_world(
        tmp_path, extra_files={"app/asset.py": (_HOLDER_LINE + "\n").encode("utf-8")},
        gitattributes="app/asset.py filter=count\n", setup=_filter_printing_a_line_count)
    _append_lines(repo / "app" / "asset.py", _COPY_BODY.splitlines())
    # the fixture's own premise: git diffs the stand-in, one line replaced by one line
    assert _git_capture(repo, "diff", "--numstat", "-z", "HEAD").startswith("1\t1\t")
    result = gate_check(scan, repo, base="HEAD")
    assert result.get("unchecked_files") == [
        {"file": "app/asset.py", "reason": "diffed_text_not_matched"}]
    _assert_incomplete(result)


def test_a_file_whose_filtered_text_equals_its_base_is_not_read(tmp_path):
    # a limit: git reports no change for the file, so no call names it and it owes nothing
    repo, scan = _build_world(
        tmp_path, extra_files={"app/kept.py": ("\n".join(_THREE_LINES) + "\n").encode("utf-8")},
        gitattributes="app/kept.py filter=shrink\n", setup=_filter_keeping_three_lines)
    _append_lines(repo / "app" / "kept.py", _COPY_BODY.splitlines())
    # the fixture's own premise: git lists no changed file
    assert _git_capture(repo, "diff", "--name-only", "-z", "HEAD") == ""
    result = gate_check(scan, repo, base="HEAD")
    assert result["findings"] == []
    assert result["ok"] is True


def test_a_file_with_carriage_return_line_feeds_on_disk_is_read_against_its_stored_text(tmp_path):
    repo, scan = _build_world(tmp_path, gitattributes="*.py text eol=crlf\n")
    holder = repo / "app" / "holder.py"
    crlf = chr(13) + chr(10)
    # the file on disk ends its lines in CR LF, as a checkout under this attribute writes them
    holder.write_bytes((crlf.join([_HOLDER_LINE] + _COPY_BODY.splitlines()) + crlf).encode("utf-8"))
    # the fixture's own premises: the bytes on disk hold carriage returns, the diff git prints none
    diff = subprocess.run(["git", "-C", str(repo), "diff", "HEAD"], check=True,
                          capture_output=True).stdout
    assert crlf.encode("utf-8") in holder.read_bytes()
    assert chr(13).encode("utf-8") not in diff
    result = gate_check(scan, repo, base="HEAD")
    _assert_copy_reported_and_file_read(result, "app/holder.py")


@pytest.mark.parametrize("name,base_text", [
    ("app/holder.py", _HOLDER_LINE + "\n"),
    ("app/tail.py", "# tail module"),
], ids=["the base ends in a line feed", "the base does not"])
def test_a_copy_added_without_a_final_line_feed_is_read(tmp_path, name, base_text):
    repo, scan = _build_world(tmp_path, extra_files={name: base_text.encode("utf-8")})
    lines = [base_text.rstrip(chr(10))] + _COPY_BODY.splitlines()
    (repo / name).write_bytes("\n".join(lines).encode("utf-8"))
    # the fixture's own premise: git marks the file's last line as having no line feed
    assert "No newline at end of file" in _git_capture(repo, "diff", "HEAD")
    result = gate_check(scan, repo, base="HEAD")
    _assert_copy_reported_and_file_read(result, name)


def test_a_moved_file_with_a_line_changed_and_a_copy_added_is_read(tmp_path):
    filler = [f"value_{n} = {n}" for n in range(40)]
    repo, scan = _build_world(
        tmp_path, extra_files={"app/existing.py": ("\n".join(filler) + "\n").encode("utf-8")})
    _git(repo, "mv", "app/existing.py", "app/moved.py")
    filler[20] = "value_20 = 'changed'"
    (repo / "app" / "moved.py").write_bytes(
        ("\n".join(filler + _COPY_BODY.splitlines()) + "\n").encode("utf-8"))
    # the fixture's own premise: git detects the move
    status = _git_capture(repo, "diff", "-M", "--name-status", "-z", "HEAD")
    assert any(kind.startswith("R") for kind, _ in _name_status_records(status))
    result = gate_check(scan, repo, base="HEAD")
    _assert_copy_reported_and_file_read(result, "app/moved.py")


def test_a_copy_in_a_new_file_added_to_the_index_is_read(tmp_path):
    repo, scan = _build_world(tmp_path)
    (repo / "app" / "fresh.py").write_bytes(_COPY_BODY.encode("utf-8"))
    _git(repo, "add", "app/fresh.py")
    result = gate_check(scan, repo, base="HEAD")
    _assert_copy_reported_and_file_read(result, "app/fresh.py")


def test_a_copy_held_in_two_distant_lines_of_carriage_return_ended_lines_is_reported(tmp_path):
    lines = [_HOLDER_LINE] + [f"# filler {n}" for n in range(10)]
    repo, scan = _build_world(
        tmp_path, extra_files={"app/scatter.py": ("\n".join(lines) + "\n").encode("utf-8")})
    copy = _COPY_BODY.splitlines()
    first, second = chr(13).join(copy[:5]), chr(13).join(copy[5:])
    # two added git lines six unchanged lines apart, so they stay two ranges; together they hold the copy
    edited = lines[:2] + [first] + lines[2:8] + [second] + lines[8:]
    (repo / "app" / "scatter.py").write_bytes(("\n".join(edited) + "\n").encode("utf-8"))
    # the fixture's own premise: git counts two added lines
    assert _git_capture(repo, "diff", "--numstat", "-z", "HEAD").startswith("2\t0\t")
    result = gate_check(scan, repo, base="HEAD")
    # only the pass that joins every added line spans both: from line 3 to line 10
    assert [f["lines"] for f in result["findings"] if f["file"] == "app/scatter.py"] == ["3-10"]


def test_a_clean_change_beside_a_torn_disclosures_line_still_exits_0(tmp_path, capsys):
    from ambitgraph.cli import main
    repo, scan = _build_world(tmp_path)
    _append_lines(repo / "app" / "holder.py", ["# another comment"])
    (scan / "map" / "disclosures.jsonl").write_bytes(b'{"broken": \n')
    assert main(["gate", "check", "--scan", str(scan), "--repo", str(repo)]) == 0
    assert "line 1 not JSON" in capsys.readouterr().out


def test_a_count_record_of_another_shape_stops_the_check_with_a_gate_error(
        tmp_path, monkeypatch):
    repo, scan = _build_world(tmp_path)
    _append_lines(repo / "app" / "holder.py", ["# another comment"])
    original_git_bytes = gc._git_bytes

    def _odd_count(repo_path, *args, **kwargs):
        """Answer the count call with a record whose count is not a number; make the real call otherwise.

        @param repo_path: the repository the call runs under (Path)
        @param args: the git arguments (str)
        @param kwargs: keyword arguments forwarded to the real _git_bytes
        @return: the crafted record for a call that names --numstat, else the real output (bytes)
        """
        if "--numstat" in args:
            return b"x\ty\tapp/holder.py\0"
        return original_git_bytes(repo_path, *args, **kwargs)

    monkeypatch.setattr(gc, "_git_bytes", _odd_count)
    with pytest.raises(gc.GateError) as raised:
        gate_check(scan, repo, base="HEAD")
    assert "a record the check cannot read" in str(raised.value)


def test_a_rename_record_without_its_two_paths_stops_the_check_with_a_gate_error(
        tmp_path, monkeypatch):
    repo, scan = _build_world(tmp_path)
    _append_lines(repo / "app" / "holder.py", ["# another comment"])
    original_git_bytes = gc._git_bytes

    def _short_rename(repo_path, *args, **kwargs):
        """Answer the count call with a rename record whose second path never arrives; make the real call otherwise.

        @param repo_path: the repository the call runs under (Path)
        @param args: the git arguments (str)
        @param kwargs: keyword arguments forwarded to the real _git_bytes
        @return: the crafted record for a call that names --numstat, else the real output (bytes)
        """
        if "--numstat" in args:
            # two counts and an empty path open a rename, then one path where two are owed
            return b"1\t0\t\0app/holder.py"
        return original_git_bytes(repo_path, *args, **kwargs)

    monkeypatch.setattr(gc, "_git_bytes", _short_rename)
    with pytest.raises(gc.GateError) as raised:
        gate_check(scan, repo, base="HEAD")
    assert "a rename without its two paths" in str(raised.value)


def test_more_text_files_than_one_text_call_takes_are_all_read(tmp_path):
    # one more file than the number of paths one --text call is given
    names = [f"data/f{n:03d}.txt" for n in range(gc._TEXT_PATHS_PER_CALL + 1)]
    repo, scan = _build_world(
        tmp_path, extra_files={name: b"base\n" for name in names},
        gitattributes="*.txt -diff\n")
    for name in names:   # name: one of the text files git is told not to diff
        _append_lines(repo / name, ["added"])
    result = gate_check(scan, repo, base="HEAD")
    assert result.get("file_coverage") == {"with_content": len(names), "read": len(names),
                                           "unchecked": 0, "exempt": 0}
    assert result["ok"] is True


@pytest.mark.parametrize("mark,encoding", [
    (bytes([0xFE, 0xFF]), "utf-16-be"),
    (bytes([0x00, 0x00, 0xFE, 0xFF]), "utf-32-be"),
], ids=["UTF-16 big-endian", "UTF-32 big-endian"])
def test_a_file_opening_with_a_big_endian_mark_is_unchecked(tmp_path, mark, encoding):
    repo, scan = _build_world(tmp_path)
    # a new file the index does not hold: the mark, then the text two or four bytes a character
    (repo / "app" / "wide.py").write_bytes(mark + ("x = 1\n" + _COPY_BODY).encode(encoding))
    result = gate_check(scan, repo, base="HEAD")
    assert result.get("unchecked_files") == [
        {"file": "app/wide.py", "reason": "utf16_or_utf32_text"}]
    _assert_incomplete(result)


def test_an_unverified_unit_beside_an_unread_file_ends_the_report_naming_both():
    result = {"ok": False, "base": "HEAD", "findings": [],
              "unresolved_units": ["app/billing.py::render_invoice"],
              "low_confidence_units": [],
              "unchecked_files": [{"file": "app/holder.py", "reason": "unreadable"}],
              "exempt_files": [], "file_coverage": {}, "unparsed_disclosures": []}
    last_line = format_findings(result).splitlines()[-1]
    assert last_line.startswith("gate check: INCOMPLETE")
    # only the combined case names both kinds in one phrase
    assert "mapped unit and changed file named above" in last_line


def test_a_text_call_is_taken_only_for_the_paths_it_was_asked_about(tmp_path, monkeypatch):
    repo, scan = _build_world(
        tmp_path, extra_files={"deps.lock": b"# lock file\n"}, gitattributes="deps.lock -diff\n")
    _append_lines(repo / "deps.lock", ["one more"])
    _append_lines(repo / "app" / "holder.py", _COPY_BODY.splitlines())
    original_added_blocks = gc._added_blocks

    def _stray_record(*args, **kwargs):
        """Call the real _added_blocks; under --text, also answer for app/holder.py, which that call was not asked about.

        @param args: positional arguments forwarded to the real _added_blocks
        @param kwargs: keyword arguments forwarded to the real _added_blocks
        @return: the real call's values, with a one-line record for app/holder.py added under --text (tuple of dict)
        """
        merged, raw, *rest = original_added_blocks(*args, **kwargs)
        if "--text" in (kwargs.get("extra") or ()):
            merged["app/holder.py"] = raw["app/holder.py"] = [(1, 1)]
            for printed in rest:
                printed["app/holder.py"] = {"from": "app/holder.py", "hunks": []}
        return (merged, raw, *rest)

    monkeypatch.setattr(gc, "_added_blocks", _stray_record)
    result = gate_check(scan, repo, base="HEAD")
    # holder.py keeps its own record: the copy is found at its own lines and the file is read
    assert [f["lines"] for f in result["findings"] if f["file"] == "app/holder.py"] == ["2-10"]
    assert result.get("unchecked_files") == []


def test_a_hunk_ending_past_the_file_before_its_last_hunk_is_unchecked(tmp_path, monkeypatch):
    repo, scan = _build_world(
        tmp_path, extra_files={"deps.lock": b"# lock file\n"}, gitattributes="deps.lock -diff\n")
    _append_lines(repo / "deps.lock", ["one more"])
    original_added_blocks = gc._added_blocks

    def _early_long_range(*args, **kwargs):
        """Call the real _added_blocks; under --text, give deps.lock one more range, from line 1 to far past its end.

        @param args: positional arguments forwarded to the real _added_blocks
        @param kwargs: keyword arguments forwarded to the real _added_blocks
        @return: the real call's values with that range added to deps.lock's raw ranges (tuple of dict)
        """
        merged, raw, *rest = original_added_blocks(*args, **kwargs)
        if "--text" in (kwargs.get("extra") or ()) and "deps.lock" in raw:
            raw["deps.lock"] = sorted(raw["deps.lock"] + [(1, 999)])
        return (merged, raw, *rest)

    monkeypatch.setattr(gc, "_added_blocks", _early_long_range)
    result = gate_check(scan, repo, base="HEAD")
    # the count of a file read as text is its own hunks', so only the end test can see this range
    assert result.get("unchecked_files") == [{"file": "deps.lock", "reason": "lines_past_end"}]


def test_a_text_call_is_given_at_most_a_hundred_paths_with_its_moved_files(tmp_path, monkeypatch):
    names = [f"data/f{n:03d}.txt" for n in range(51)]
    # forty lines each, so one added line leaves a moved file similar enough for git to pair it
    filler = "".join(f"value_{n} = {n}\n" for n in range(40)).encode("utf-8")
    repo, scan = _build_world(
        tmp_path, extra_files={name: filler for name in names}, gitattributes="*.txt -diff\n")
    (repo / "moved").mkdir()
    for name in names:   # name: one of the files git is told not to diff, moved with one line added
        moved = name.replace("data/", "moved/")
        _git(repo, "mv", name, moved)
        _append_lines(repo / moved, ["added"])
    # the fixture's own premise: git pairs every one of the moves
    status = _git_capture(repo, "diff", "-M", "--name-status", "-z", "HEAD")
    assert sum(1 for kind, _ in _name_status_records(status) if kind.startswith("R")) == len(names)
    original_git_bytes = gc._git_bytes
    text_call_sizes = []                 # how many paths each --text call was given

    def _counting(repo_path, *args, **kwargs):
        """Count the paths after "--" of a git call that names --text, then make the real call.

        @param repo_path: the repository the call runs under (Path)
        @param args: the git arguments (str)
        @param kwargs: keyword arguments forwarded to the real _git_bytes
        @return: the real call's output (bytes)
        """
        if "--text" in args:
            text_call_sizes.append(len(args) - list(args).index("--") - 1)
        return original_git_bytes(repo_path, *args, **kwargs)

    monkeypatch.setattr(gc, "_git_bytes", _counting)
    result = gate_check(scan, repo, base="HEAD")
    assert (result.get("file_coverage") or {}).get("read") == len(names)
    assert text_call_sizes and max(text_call_sizes) <= 100


def _git_dir_digests(repo):
    """Map every file under REPO's .git folder to the sha256 of its bytes.

    @param repo: the repository's working directory (Path)
    @return: {path relative to REPO, posix: sha256 hex} (dict)
    """
    return {path.relative_to(repo).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in (repo / ".git").rglob("*") if path.is_file()}


def _moved_on_disk(repo, old, new, lines=None):
    """Move one file on disk without telling git, then give it LINES in place of its own, if given.

    @param repo: the repository's working directory (Path)
    @param old: the file's path before the move, repo-relative (str)
    @param new: its path after the move (str)
    @param lines: the moved file's new lines, or None to keep its bytes (list of str or None)
    @return: None
    """
    os.replace(repo / old, repo / new)
    if lines is not None:
        (repo / new).write_bytes(("\n".join(lines) + "\n").encode("utf-8"))


@pytest.mark.parametrize("gitattributes", [None, "*.py -diff\n"], ids=["diffed", "excluded from diff"])
def test_the_mapped_units_file_moved_on_disk_only_is_no_finding(tmp_path, gitattributes):
    repo, scan = _build_world(tmp_path, gitattributes=gitattributes)
    _moved_on_disk(repo, "app/billing.py", "app/invoices.py")
    result = gate_check(scan, repo, base="HEAD")
    assert result["findings"] == []
    assert result.get("unchecked_files") == []
    assert result["ok"] is True


def test_the_mapped_units_file_moved_on_disk_with_one_line_changed_is_no_finding(tmp_path):
    repo, scan = _build_world(tmp_path)
    lines = _UNIT_BODY.splitlines()
    lines[1] = "    total = 1"
    _moved_on_disk(repo, "app/billing.py", "app/invoices.py", lines)
    result = gate_check(scan, repo, base="HEAD")
    assert result["findings"] == []
    assert result["ok"] is True


def test_a_copy_added_to_a_file_moved_on_disk_is_reported_at_its_own_lines(tmp_path):
    filler = [f"value_{n} = {n}" for n in range(40)]
    repo, scan = _build_world(
        tmp_path, extra_files={"app/existing.py": ("\n".join(filler) + "\n").encode("utf-8")})
    _moved_on_disk(repo, "app/existing.py", "app/moved.py", filler + _COPY_BODY.splitlines())
    result = gate_check(scan, repo, base="HEAD")
    # read whole, the forty moved lines would hide the copy; read as a move, the copy is all that was added
    assert [f["lines"] for f in result["findings"] if f["file"] == "app/moved.py"] == ["41-49"]


def test_a_check_that_reads_a_move_writes_nothing_in_the_repository(tmp_path):
    repo, scan = _build_world(tmp_path)
    _moved_on_disk(repo, "app/billing.py", "app/invoices.py")
    (repo / "app" / "fresh.py").write_bytes(_COPY_BODY.encode("utf-8"))
    before = _git_dir_digests(repo)
    gate_check(scan, repo, base="HEAD")
    assert _git_dir_digests(repo) == before


def test_a_moved_and_edited_file_past_gits_rename_limit_reads_as_wholly_added(tmp_path):
    # a limit: past git's own rename limit an edited move is not paired, so the new file reads as added
    repo, scan = _build_world(
        tmp_path, extra_files={"app/other.py": (_HOLDER_LINE + "\n").encode("utf-8")})
    _git(repo, "config", "diff.renameLimit", "1")
    lines = _UNIT_BODY.splitlines()
    lines[1] = "    total = 1"
    _moved_on_disk(repo, "app/billing.py", "app/invoices.py", lines)
    _moved_on_disk(repo, "app/other.py", "app/elsewhere.py", [_HOLDER_LINE, "# edited"])
    result = gate_check(scan, repo, base="HEAD")
    assert any(f.get("file") == "app/invoices.py" for f in result["findings"])


def test_a_repository_without_an_index_stops_the_check_with_a_gate_error(tmp_path):
    repo, scan = _build_world(tmp_path)
    (repo / ".git" / "index").unlink()
    with pytest.raises(gc.GateError) as raised:
        gate_check(scan, repo, base="HEAD")
    assert "has no index" in str(raised.value)


def test_git_refusing_to_mark_an_untracked_file_stops_the_check_with_a_gate_error(
        tmp_path, monkeypatch):
    repo, scan = _build_world(tmp_path)
    (repo / "app" / "fresh.py").write_bytes(_COPY_BODY.encode("utf-8"))
    original_git_bytes = gc._git_bytes

    def _refusing_add(repo_path, *args, **kwargs):
        """Refuse a git call that marks paths; make every other call as it is.

        @param repo_path: the repository the call runs under (Path)
        @param args: the git arguments (str)
        @param kwargs: keyword arguments forwarded to the real _git_bytes
        @return: the real call's output (bytes)
        @raises GateError: the call is git add
        """
        if "add" in args:
            raise gc.GateError("refused for the test")
        return original_git_bytes(repo_path, *args, **kwargs)

    monkeypatch.setattr(gc, "_git_bytes", _refusing_add)
    with pytest.raises(gc.GateError) as raised:
        gate_check(scan, repo, base="HEAD")
    assert "would not mark the untracked files" in str(raised.value)


def test_the_private_index_names_the_repositorys_objects_on_a_line_with_no_carriage_return(tmp_path):
    # a carriage return would be read as part of the path, and git would find no objects there
    repo, _scan = _build_world(tmp_path)
    (repo / "app" / "fresh.py").write_bytes(_COPY_BODY.encode("utf-8"))
    with gc._private_index(repo) as env:
        alternates = Path(env["GIT_OBJECT_DIRECTORY"]) / "info" / "alternates"
        assert chr(13).encode("utf-8") not in alternates.read_bytes()


def test_the_private_index_keeps_the_index_files_own_modification_time(tmp_path):
    # git trusts a cached size and time only for an entry older than its index file, so a
    # copy stamped later would hide a same-size change made within the index's own timestamp
    repo, _scan = _build_world(tmp_path)
    with gc._private_index(repo) as env:
        copied = os.stat(env["GIT_INDEX_FILE"]).st_mtime_ns
    assert copied == os.stat(repo / ".git" / "index").st_mtime_ns


def test_a_file_whose_filter_adds_no_line_owes_no_reading(tmp_path):
    # a limit: git diffs the filtered text, three lines against five, so the change adds no line
    five = "".join(f"line_{n} = {n}\n" for n in range(5)).encode("utf-8")
    repo, scan = _build_world(tmp_path, extra_files={"app/x.py": five})
    _filter_keeping_three_lines(repo, tmp_path)
    (repo / ".gitattributes").write_bytes(b"app/x.py filter=shrink\n")
    # only the attribute is committed, so the base keeps the file's five lines
    _git(repo, "add", ".gitattributes")
    _git(repo, "-c", "commit.gpgsign=false", "-c", "core.hooksPath=" + _hooks_dir(tmp_path).as_posix(),
         "commit", "-q", "-m", "attribute")
    (repo / "app" / "x.py").write_bytes(five + _COPY_BODY.encode("utf-8"))
    assert _git_capture(repo, "diff", "--numstat", "-z", "HEAD").startswith("0\t2\t")
    result = gate_check(scan, repo, base="HEAD")
    assert result["findings"] == []
    assert (result.get("file_coverage") or {}).get("with_content") == 0


@pytest.mark.parametrize("flag", ["--assume-unchanged", "--skip-worktree"])
def test_a_file_git_is_told_not_to_look_at_is_not_read(tmp_path, flag):
    # a limit: git compares nothing for such an entry, so no call names it
    repo, scan = _build_world(tmp_path)
    _git(repo, "update-index", flag, "app/holder.py")
    _append_lines(repo / "app" / "holder.py", _COPY_BODY.splitlines())
    result = gate_check(scan, repo, base="HEAD")
    assert result["findings"] == []
    assert (result.get("file_coverage") or {}).get("with_content") == 0


def test_a_file_with_a_working_tree_encoding_is_unchecked(tmp_path):
    # git diffs the file's UTF-8 form while its bytes on disk are UTF-16, so the two differ
    repo, scan = _build_world(
        tmp_path, extra_files={"app/wide.txt": "x = 1\n".encode("utf-16-le")},
        gitattributes="*.txt working-tree-encoding=UTF-16LE\n")
    (repo / "app" / "wide.txt").write_bytes(("x = 1\n" + _COPY_BODY).encode("utf-16-le"))
    result = gate_check(scan, repo, base="HEAD")
    assert result.get("unchecked_files") == [
        {"file": "app/wide.txt", "reason": "diffed_text_not_matched"}]
    _assert_incomplete(result)


def test_a_copy_in_an_untracked_file_the_binary_rule_calls_binary_is_reported(tmp_path):
    # git diffs these bytes as text, so the file is read like any added text file
    repo, scan = _build_world(tmp_path)
    (repo / "app" / "legacy.py").write_bytes(_HIGH_COMMENT + _COPY_BODY.encode("utf-8"))
    result = gate_check(scan, repo, base="HEAD")
    assert any(f.get("file") == "app/legacy.py" for f in result["findings"])
    assert result.get("exempt_files") == []


def test_a_check_on_a_split_index_with_a_stat_dirty_file_writes_nothing_in_the_repository(tmp_path):
    # git refreshes a stat-dirty entry while it diffs; written back under the repository's own
    # core.splitIndex=true, the private index would leave a new shared part in the repository's .git
    repo, scan = _build_world(tmp_path)
    _git(repo, "config", "core.splitIndex", "true")
    _git(repo, "update-index", "--split-index")
    holder = repo / "app" / "holder.py"
    # the same bytes with a later modification time: the entry's cached stat no longer matches
    later = os.stat(holder).st_mtime + 10
    os.utime(holder, (later, later))
    (repo / "app" / "fresh.py").write_bytes(_COPY_BODY.encode("utf-8"))
    # the fixture's own premise: the repository's index is split
    assert any(path.name.startswith("sharedindex.") for path in (repo / ".git").iterdir())
    before = _git_dir_digests(repo)
    gate_check(scan, repo, base="HEAD")
    assert _git_dir_digests(repo) == before


def test_every_git_call_made_with_the_private_index_writes_it_whole(tmp_path, monkeypatch):
    # any call that writes the private index back under a repository's own core.splitIndex=true
    # splits it into that repository's .git, so every call made with it names the setting
    repo, scan = _build_world(
        tmp_path, extra_files={"deps.lock": b"# lock file\n"}, gitattributes="deps.lock -diff\n")
    _append_lines(repo / "deps.lock", ["one more"])
    (repo / "app" / "fresh.py").write_bytes(_COPY_BODY.encode("utf-8"))
    original_git_bytes = gc._git_bytes
    private_calls = []                   # the arguments of every git call made with an environment

    def _recording(repo_path, *args, **kwargs):
        """Record the arguments of a git call made with an environment, then make the real call.

        @param repo_path: the repository the call runs under (Path)
        @param args: the git arguments (str)
        @param kwargs: keyword arguments forwarded to the real _git_bytes
        @return: the real call's output (bytes)
        """
        if kwargs.get("env") is not None:
            private_calls.append(args)
        return original_git_bytes(repo_path, *args, **kwargs)

    monkeypatch.setattr(gc, "_git_bytes", _recording)
    gate_check(scan, repo, base="HEAD")
    # the marking call, the hunk call, the count call, the deletion call and the text call
    assert len(private_calls) == 5
    setting = ("-c", "core.splitIndex=false")
    assert all(any(args[at:at + 2] == setting for at in range(len(args))) for args in private_calls)
