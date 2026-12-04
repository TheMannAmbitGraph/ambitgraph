"""`ambit gate check`: the CI command that fails
undisclosed regeneration.

Definition: the check FAILS when the changed code contains an
ADDED block whose shingle fingerprint matches a mapped unit's snippet at
≥ the scan's own dup_threshold, and no disclosure covers it. Mapped-unit
fingerprints are extracted from the BASE tree (`git show base:file`) — the
map describes the base state, so an added block can never bleed into its
neighbor's window and a same-change rename cannot blind the check (both
are real failure modes this design prevents). Disclosure coverage is scoped: an anchor
claim needs a non-empty description, a description claim must be about
BOTH the new block and the matched unit's ambit, and one disclosure covers
at most one finding. A disclosure remains a REVIEWABLE CLAIM, not a
cryptographic proof — the check prints the covering text so a reviewer
judges it; its job is making silent regeneration impossible, not making
lying impossible. Units whose fingerprint cannot be resolved at the base
are REPORTED, never silently skipped — and never a clean pass either:
an unresolved unit is a blind spot the check could not
compare anything against, so `ok` is False and `ambit gate check`'s CLI
exits EXIT_GATE_UNVERIFIED (3, distinct from EXIT_ERROR's 2) rather than
0 while one stands. A CHANGED FILE is held to the same rule: every file
the change leaves content in is read, or reported UNCHECKED with the class
of what stopped the read, or exempt (not a regular file, or content the
scan's own rule calls binary) — and an unchecked file blocks a clean pass
the way an unresolved unit does. A disclosure only covers a finding checked against a
base that POSTDATES the disclosure's own timestamp — an old claim cannot
reach across a moved base into someone else's later, unrelated change.
Deterministic: the scan's own fingerprint engine, no LLM, no network.

HONEST LIMIT (inherent, not a bug):
detection is LEXICAL (token-shingle over identifiers), not semantic. A
byte-for-byte copy or a lightly-edited one is caught; a WHOLESALE
identifier rename — every name changed, the exact same logic — moves the
token stream far enough that similarity drops below threshold and no
finding is raised. Catching renamed clones needs identifier-normalized
fingerprints, a different detector with a much higher false-positive
rate (it collapses structurally-similar-but-semantically-distinct code);
this check deliberately reuses the duplication scan's own lexical engine
instead, so no fix here preserves today's precision. The prompt-time half
(`gate.resolve_intent`) is NOT affected by this gap: it scores
natural-language description overlap, not code tokens, so an assistant
that consults the gate before building still gets an honest REUSE verdict
regardless of how it would rename identifiers. The gap is specific to
this post-hoc CI surface, whose promise was always silent-regeneration-
impossible, not lying-impossible.
"""
import codecs
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
from contextlib import contextmanager
from datetime import datetime
from operator import itemgetter
from pathlib import Path

from .config import ScanConfig
from .duplication import jaccard, resolve_line, shingles, tokenize
from .explain import count_word     # ambitgraph/explain.py: the package's one word chooser
from .gate import (GateError, _clean, _safe_units, _terms, _unit_terms, f1,
                   load_gate_context)
from .inventory import _is_binary
from .jsonlines import describe_unparsed, parse_json_lines

_MIN_BLOCK_LINES = 3        # smaller additions are edits, not regenerated units
_MERGE_GAP = 3              # added ranges this close coalesce: interleaving a
                            # copy with unchanged lines must not slip the size
                            # filter
# carried by every git call made with the private index: git may write that index
# back (marking a path, refreshing a stat-dirty entry while it diffs), and under a
# repository's own core.splitIndex=true it would put the index's shared part in
# that repository's .git; written whole, the index stays beside its private copy
_WHOLE_PRIVATE_INDEX = ("-c", "core.splitIndex=false")
# what decides WHICH files and WHICH lines git reports for a change: every call
# that lists or diffs the change carries it, so all of them select alike.
# The last five name what a runner's own configuration could otherwise
# change: no external diff driver, no text conversion, renames detected, no
# colour escapes around a line, no context lines joining two hunks into one.
_DIFF_SELECTION = _WHOLE_PRIVATE_INDEX + ("-c", "core.quotepath=false", "diff", "--no-prefix",
                                          "--no-ext-diff", "--no-textconv", "-M", "--no-color",
                                          "--inter-hunk-context=0")
_NAMED_PATHS = 5            # how many paths one report line names before it trails off
# how many files one --text diff call names, to keep its command line short; a moved
# file adds the path it was moved from, so one call is given at most twice as many paths
_TEXT_PATHS_PER_CALL = 50
# the byte-order marks of text this check does not decode; the UTF-32
# little-endian mark begins with the UTF-16 one, so three cover all four
_WIDE_MARKS = (codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE, codecs.BOM_UTF32_BE)
# why a changed file was not read, in the words the report prints for each class
_UNCHECKED_WORDS = {
    "unreadable": "the file could not be opened",
    "utf16_or_utf32_text": "its text is UTF-16 or UTF-32, which the check does not decode",
    "added_lines_not_matched": "the added lines read are not the lines git counted",
    "lines_past_end": "git numbered an added line the file does not have",
    "diffed_text_not_matched": "the file read is not the text git diffed",
}
# why a changed file is owed no reading, in the words the report prints for each class
_EXEMPT_WORDS = {
    "not_a_regular_file": "not a regular file",
    "binary_content": "content the scan's rule calls binary",
}
# a unified diff hunk header's own @@ line, as bytes: group 1 is the old file's
# start line, group 2 its line count, group 3 the start line in the new file,
# group 4 its line count (an absent count, per diff's own convention, means 1)
_HUNK = re.compile(rb"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def _git_bytes(repo: Path, *args, ok_codes=(0,), env=None, stdin=None) -> bytes:
    """Run one git subcommand under `repo` and return its stdout byte for byte.
    Logic: treats a non-ok return code, or any stderr line starting with
    "fatal:"/"error:", as a hard failure and raises with a cleaned detail.

    @param repo: the repository's working directory (Path)
    @param args: the git subcommand and its own arguments (str)
    @param ok_codes: return codes accepted as success (tuple of int)
    @param env: the environment the call runs in, or None for this process's own (dict or None)
    @param stdin: bytes handed to the call's standard input, or None (bytes or None)
    @return: the subcommand's stdout, undecoded (bytes)
    @raises GateError: the return code is not in ok_codes, or stderr carries a hard git error
    """
    proc = subprocess.run(["git", "-C", str(repo)] + list(args),
                          capture_output=True, env=env, input=stdin)
    stderr = (proc.stderr or b"").decode("utf-8", "replace")
    # ln: one stderr line; a hard failure is any line git itself tags fatal or error
    hard = any(ln.startswith(("fatal:", "error:"))
               for ln in stderr.splitlines())
    if proc.returncode not in ok_codes or hard:
        # git's stderr can carry repo-influenced text (a crafted ref name)
        # and this message lands in CI logs — same _clean boundary
        detail = _clean(stderr.strip().splitlines()[-1]
                        if stderr.strip() else "no detail")
        raise GateError(
            # the message names the command by its first two arguments
            # only, cleaned like the detail, so a long argument list never
            # lands whole in the CI log
            f"git {_clean(' '.join(args[:2]))} failed under {repo} — the "
            f"check needs a git repository and a valid base ({detail})")
    return proc.stdout


def _git(repo: Path, *args, ok_codes=(0,)) -> str:
    """Run one git subcommand under `repo` and return its stdout as text.

    @param repo: the repository's working directory (Path)
    @param args: the git subcommand and its own arguments (str)
    @param ok_codes: return codes accepted as success (tuple of int)
    @return: the stdout decoded as UTF-8, every "\\r\\n" and lone "\\r" read as "\\n" (str)
    @raises GateError: the return code is not in ok_codes, or stderr carries a hard git error
    """
    raw = _git_bytes(repo, *args, ok_codes=ok_codes)
    # decoded with undecodable bytes replaced, then the newline translation a text-mode read applies
    return raw.decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n")


def _unquote(path: str) -> str:
    """Undo git's C-quoting of an unusual path (e.g. "caf\\303\\251.py").

    @param path: one path exactly as git's diff/show output wrote it (str)
    @return: the path with the surrounding quotes and octal escapes undone,
             or the input unchanged when it was not quoted (str)
    """
    if path.startswith('"') and path.endswith('"') and len(path) >= 2:
        try:
            # strip the surrounding quotes, then undo git's octal byte
            # escapes and decode the result as UTF-8
            return path[1:-1].encode("latin1").decode(
                "unicode_escape").encode("latin1").decode("utf-8")
        except (UnicodeError, ValueError):
            # the unescape or the UTF-8 decode failed: keep the
            # quotes-stripped path as the best available fallback
            return path[1:-1]
    return path


def _git_lines(data: bytes) -> list:
    """Cut a file's bytes into its lines as git numbers them, endings dropped.
    Logic: git ends a line at a line feed and nowhere else, so the bytes are
    cut there alone; the CR of a CR LF ending is dropped with it.

    @param data: the file's bytes (bytes)
    @return: the lines, git's line N at index N-1 (list of str)
    """
    lines = data.decode("utf-8", errors="replace").split("\n")
    if lines[-1] == "":
        lines.pop()                # the text after the final line feed is not a line
    # removesuffix drops one CR, so a CR LF file gives the same lines as its LF twin
    return [line.removesuffix("\r") for line in lines]


def _carriage_return_lines(git_lines: list) -> list:
    """Cut git's lines again at every carriage return left inside them.
    Logic: git ends a line at a line feed alone, so one of its lines can hold
    several that a parser, and a reader, end at a carriage return. A line
    without one comes back as itself, an empty line included.

    @param git_lines: lines as _git_lines returns them (list of str)
    @return: the same text, as the lines a carriage return also ends (list of str)
    """
    return [piece for line in git_lines for piece in line.split("\r")]


def _parser_lines(text: str) -> list:
    """Split text into the lines Python's parser counts, endings dropped.

    @param text: a file's text, newline-translated or not (str)
    @return: the lines; a line ends at LF, CR LF or a lone CR and nowhere else (list of str)
    """
    # the three newline forms are folded to "\n" first, so split("\n") cuts where the parser does
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if lines[-1] == "":
        lines.pop()                # the text after the final newline is not a line
    return lines


def _past_hunk_body(diff_lines: list, position: int, removed: int, added: int) -> int:
    """Return the index just past one hunk's body.
    Logic: steps over the hunk's removed lines, its added lines and any
    "\\ No newline at end of file" marker among them, by the counts its header gave.

    @param diff_lines: the whole diff, cut at line feeds (list of bytes)
    @param position: the index of the first line after the hunk header (int)
    @param removed: how many removed lines the header declared (int)
    @param added: how many added lines the header declared (int)
    @return: the index just past the last removed or added line the header counted; a
             marker that follows that last line is left at the returned index (int)
    """
    while position < len(diff_lines) and (removed or added):
        marker = diff_lines[position][:1]     # the line's first byte: "-", "+" or "\"
        if marker == b"-" and removed:
            removed -= 1
        elif marker == b"+" and added:
            added -= 1
        elif marker != b"\\":
            break                             # not a body line: the caller reads it as usual
        position += 1
    return position


def _added_blocks(repo: Path, base: str, extra: tuple = (), paths: tuple = (".",), env=None):
    """Return the ADDED line ranges in the working tree versus `base`, per file, and the text git printed.
    Logic: parses `git diff --unified=0`'s file and hunk headers, keeps every
    hunk's added lines as git printed them, then coalesces hunks that sit
    within _MERGE_GAP lines of each other into one range.

    @param repo: the repository's working directory (Path)
    @param base: the git ref the working tree is compared against (str)
    @param extra: options added to the diff call; ("--text",) reads as text
                  the files git calls binary (tuple of str)
    @param paths: the pathspecs the diff is limited to (tuple or list of str)
    @param env: _private_index's environment, or None for this process's own (dict or None)
    @return: (merged, raw, printed) — merged is {file: [(start, end), ...]}
             with nearby hunks coalesced, for locating a contiguous-ish copy;
             raw is the same shape with every hunk kept separate, in file
             order, since the whole-file gap-defeating pass must see each
             added line on its own rather than a span that could swallow
             unchanged filler between distant hunks. raw names every file git
             printed a text diff for, and every file git paired with a moved
             one: one whose diff adds no line is there with no range. printed
             is {file: {"from": the path the patch names on its "---" line,
             None for a new file, "hunks": [(old start line, old line count,
             the added lines as git printed them), ...]}} for every file git
             printed a hunk for (tuple of dict)
    """
    # --no-prefix drops the a/ b/ prefixes; quotepath=false leaves non-ASCII
    # names unescaped, and _unquote undoes any quoting git still applies
    out = _git_bytes(repo, *_DIFF_SELECTION, "--unified=0", *extra, base, "--",
                     *paths, ok_codes=(0, 1), env=env)
    blocks, printed, current = {}, {}, None   # current: the file path the hunks below belong to
    source = None                            # the path on the last "---" line; None for a new file
    # git ends every line of a diff with a line feed and nothing else, so the bytes are
    # cut there alone: a carriage return or a form feed inside an added line stays inside it
    diff_lines = out.split(b"\n")
    position = 0                             # the index of the next diff line to read
    while position < len(diff_lines):
        line = diff_lines[position]
        position += 1
        if line.startswith(b"--- "):
            # line[4:]: the path after the "--- " marker; /dev/null names no file at the base
            path = _unquote(line[4:].decode("utf-8", "replace").strip())
            source = None if path == "/dev/null" else path
            continue
        if line.startswith(b"+++ "):
            # line[4:]: the path after the "+++ " marker
            path = _unquote(line[4:].decode("utf-8", "replace").strip())
            current = None if path == "/dev/null" else path
            if current:
                # a file git printed a text diff for is recorded even when no hunk adds a line
                blocks.setdefault(current, [])
                printed[current] = {"from": source, "hunks": []}
            continue
        if line.startswith(b"rename to "):
            # git paired this path with a moved one; when the two hold the same
            # text it prints no hunk and no "+++" line, so the pairing is the record
            blocks.setdefault(_unquote(line[10:].decode("utf-8", "replace").strip()), [])
            continue
        header = _HUNK.match(line)           # this hunk header's count and start groups, or None
        if header is None:
            continue
        old_start = int(header.group(1))
        removed = int(header.group(2)) if header.group(2) is not None else 1
        start = int(header.group(3))
        count = int(header.group(4)) if header.group(4) is not None else 1
        if current and count > 0:
            # one more added range for this file, end line inclusive
            blocks.setdefault(current, []).append(
                (start, start + count - 1))
        # the hunk's body follows its header and is CONTENT whatever it looks like:
        # stepping over it here is what keeps an added line reading "+++ x" or
        # "@@ -1 +1 @@" from being taken for a header
        body_start, position = position, _past_hunk_body(diff_lines, position, removed, count)
        if current:
            # the added lines as git printed them, the "+" taken off, cut as the file on disk is cut
            added = b"".join(body[1:] + b"\n" for body in diff_lines[body_start:position]
                             if body[:1] == b"+")
            printed[current]["hunks"].append((old_start, removed, _git_lines(added)))
    merged = {}
    for f, ranges in blocks.items():        # f: one file path; ranges: its added (start, end) pairs
        if not ranges:
            continue                         # its diff adds no line: nothing to coalesce
        ranges.sort()
        acc = [list(ranges[0])]              # acc: the ranges built so far for this file, coalesced
        for s, e in ranges[1:]:               # s, e: the next range's start and end line
            # the last open range's end line is what each next range is compared with
            if s - acc[-1][1] <= _MERGE_GAP + 1:
                acc[-1][1] = max(acc[-1][1], e)
            else:
                acc.append([s, e])
        # acc's accumulated ranges become this file's final list of tuples
        merged[f] = [tuple(r) for r in acc]
    raw = {f: sorted(ranges) for f, ranges in blocks.items()}   # every hunk kept, not coalesced
    return merged, raw, printed


def _added_counts(repo: Path, base: str, env=None) -> tuple:
    """Return git's own count of added lines for every changed path, by its exact name, and every move.
    Logic: reads `git diff --numstat -z`, whose records end in NUL and whose
    paths are never quoted. A rename's record is followed by its old path and
    its new path as two records of their own; the new one holds the content.

    @param repo: the repository's working directory (Path)
    @param base: the git ref the working tree is compared against (str)
    @param env: _private_index's environment, or None for this process's own (dict or None)
    @return: (counts, moved_from) — counts is {path: lines git counts as added,
             or None where git calls the file binary and counts none};
             moved_from is {new path: old path} for every rename (tuple of dict)
    @raises GateError: git failed, or printed a record of another shape
    """
    out = _git_bytes(repo, *_DIFF_SELECTION, "--numstat", "-z", base, "--", ".",
                     ok_codes=(0, 1), env=env)
    records = out.split(b"\0")
    counts, moved_from = {}, {}
    position = 0                             # position: the index of the next record to read
    while position < len(records):
        record = records[position]
        position += 1
        if not record:
            continue                         # the empty piece after the last NUL
        fields = record.split(b"\t", 2)      # added count, removed count, path
        # a count is digits, or "-" for both where git printed no text diff
        if len(fields) != 3 or not (fields[0] == b"-" or fields[0].isdigit()):
            raise GateError("git diff --numstat printed a record the check "
                            "cannot read — the changed files cannot be counted")
        name, old = fields[2], None
        if not name:
            # a rename: the old path and the new path follow as two more records
            if position + 1 >= len(records):
                raise GateError("git diff --numstat printed a rename without "
                                "its two paths — the changed files cannot be counted")
            old, name = records[position], records[position + 1]
            position += 2
        path = name.decode("utf-8", "surrogateescape")
        counts[path] = None if fields[0] == b"-" else int(fields[0])
        if old is not None:
            moved_from[path] = old.decode("utf-8", "surrogateescape")
    return counts, moved_from


def _deleted_paths(repo: Path, base: str, env=None) -> list:
    """Return every path the change deletes, by git's own word for it.
    Logic: the count call cannot tell a deleted file git calls binary from a
    changed one, so git is asked with the same selection for deletions alone.
    A path is gone because git says so, never because a read of it failed.

    @param repo: the repository's working directory (Path)
    @param base: the git ref the working tree is compared against (str)
    @param env: _private_index's environment, or None for this process's own (dict or None)
    @return: the deleted paths, NUL-separated by git and so never quoted (list of str)
    @raises GateError: git failed
    """
    out = _git_bytes(repo, *_DIFF_SELECTION, "--diff-filter=D", "--name-only", "-z",
                     base, "--", ".", ok_codes=(0, 1), env=env)
    return [name.decode("utf-8", "surrogateescape")
            for name in out.split(b"\0") if name]


@contextmanager
def _private_index(repo: Path):
    """Yield the environment in which git shows every untracked file as an added one, and writes nothing in the repository.
    Logic: copies the repository's index into a temporary folder and marks every
    untracked path no ignore rule covers intent-to-add in that copy alone, so a
    file moved on disk pairs with the path it left and a new file is diffed like
    any added one. Marking a path writes git's empty blob, so the copy's object
    folder is a fresh one beside it whose one alternate is the repository's own
    objects. The folder, and all in it, is removed when the block ends.

    @param repo: the repository's working directory (Path)
    @return: (yields) the environment for every git call that reads the working tree (dict)
    @raises GateError: the repository has no index, or git refuses to mark an untracked path
    """
    # both paths from one call, one line each, relative to the working directory or absolute
    index_name, objects_name = _git(repo, "rev-parse", "--git-path", "index",
                                    "--git-path", "objects").strip().split("\n")
    index, objects = repo / index_name, repo / objects_name
    if not index.is_file():
        raise GateError(f"{_clean(str(repo))} has no index — the check reads a change "
                        f"from the index it starts from")
    untracked = _git_bytes(repo, "ls-files", "--others", "--exclude-standard",
                           "--full-name", "-z")
    with tempfile.TemporaryDirectory(prefix="ambit-gate-") as folder:
        private_index, aside = Path(folder) / "index", Path(folder) / "objects"
        # the copy keeps the index's own times: git trusts an entry's size and time only when
        # it is older than the index file, so a newer copy would hide a file changed within
        # the index's own timestamp and left the same size
        shutil.copy2(index, private_index)
        (aside / "info").mkdir(parents=True)
        # git reads every object the repository holds through this one line, and writes only
        # beside it; written as bytes, so the line ends in a line feed alone (a carriage
        # return would be read as part of the path)
        (aside / "info" / "alternates").write_bytes(str(objects.resolve()).encode("utf-8") + b"\n")
        env = dict(os.environ, GIT_INDEX_FILE=str(private_index), GIT_OBJECT_DIRECTORY=str(aside))
        if untracked.strip(b"\0"):
            try:
                # each name is taken as written, never as a pattern, and the copy is written whole
                _git_bytes(repo, "--literal-pathspecs", *_WHOLE_PRIVATE_INDEX, "add", "-N",
                           "--pathspec-from-file=-", "--pathspec-file-nul", env=env, stdin=untracked)
            except GateError as error:
                raise GateError("git would not mark the untracked files for the check to read "
                                f"them — {error}") from error
        yield env


def _content_class(full: Path, judge_binary: bool) -> tuple:
    """Return what stops this check from reading a working-tree path as text, and its bytes.
    Logic: tests in a fixed order — can the path be examined and opened, is it
    a regular file, does it open with a UTF-16 or UTF-32 byte-order mark, and,
    where asked, is its content binary by the scan's own rule. The first that
    fails names the class.

    @param full: the path in the working tree (Path)
    @param judge_binary: False for a file git printed a text diff for, which is
                         read whatever the scan's rule says of its bytes (bool)
    @return: (class, bytes) — class is "unreadable", "not_a_regular_file",
             "utf16_or_utf32_text", "binary_content", or None when the bytes
             are text this check reads; bytes is empty unless the file was opened (tuple)
    """
    try:
        # lstat, not stat: a link is judged as the link, never as its target
        if not stat.S_ISREG(os.lstat(full).st_mode):
            return "not_a_regular_file", b""
        data = full.read_bytes()
    except OSError:
        return "unreadable", b""
    if data.startswith(_WIDE_MARKS):
        return "utf16_or_utf32_text", data
    if judge_binary and _is_binary(data):
        return "binary_content", data
    return None, data


def _diffed_lines(entry, base_blobs: dict):
    """Return one file's lines as git diffed them: its base text with every hunk applied.
    Logic: cuts the base text the way the file on disk is cut, then walks the
    hunks in file order, keeping the base lines before each hunk's removed
    range and putting the hunk's printed lines in that range's place.

    @param entry: _added_blocks' printed entry for the file, or None when git printed it no hunk (dict or None)
    @param base_blobs: {path: its bytes at the base, or None} for every path a
                       patch names on its "---" line (dict)
    @return: the rebuilt lines, or None when there is no entry, the base text
             cannot be read, or a hunk's range does not fit it (list of str or None)
    """
    if entry is None:
        return None
    if entry["from"] is None:
        base_lines = []                      # a new file: git diffed it against nothing
    elif base_blobs.get(entry["from"]) is None:
        return None
    else:
        base_lines = _git_lines(base_blobs[entry["from"]])
    rebuilt, kept = [], 0                    # kept: how many base lines the rebuilt text has passed
    for old_start, old_count, added in entry["hunks"]:
        # a hunk that removes nothing goes after its old start line; one that removes begins at it
        cut = old_start if old_count == 0 else old_start - 1
        if not kept <= cut <= len(base_lines) - old_count:
            return None
        rebuilt += base_lines[kept:cut] + added
        kept = cut + old_count
    return rebuilt + base_lines[kept:]


def _file_coverage(repo: Path, counts: dict, raw_hunks: dict, known: dict,
                   printed: dict, base_blobs: dict):
    """Put every changed file that holds added content into one bucket: read, unchecked or exempt.
    Logic: a path whose count is 0 owes nothing. Every other path meets
    _content_class's tests, then the tests below in their written order; the
    first one it fails names its bucket and class, and a path that fails none was read.

    @param repo: the repository's working directory (Path)
    @param counts: {path: lines git counts as added, or None where git printed no
                   text diff} (dict)
    @param raw_hunks: _added_blocks' uncoalesced ranges, {path: [(start, end), ...]} (dict)
    @param known: {path: _content_class's answer} for the paths the caller has
                  classed already, so no file is opened twice (dict)
    @param printed: _added_blocks' printed text, {path: {"from", "hunks"}} (dict)
    @param base_blobs: {path: its bytes at the base, or None} for every path a
                       patch names on its "---" line (dict)
    @return: (lines, owed, read, unchecked, exempt) — lines is {path: the file
             cut into git's lines} for every file that could be cut; owed is
             the list of paths that hold content; read is the list of those
             read whole; unchecked and exempt are lists of
             {"file": path, "reason": class name} (tuple)
    """
    lines_by_path, owed, read, unchecked, exempt = {}, [], [], [], []
    for path, added in sorted(counts.items()):
        if added == 0:
            continue                     # a pure move or a mode-only change adds nothing to read
        owed.append(path)
        full = repo / path
        if path in known:
            content_class, data = known[path]
        else:
            # a file git printed a text diff for is read whatever the scan's rule says
            # of its bytes; that rule is asked only where git counted no lines (`known`)
            content_class, data = _content_class(full, False)
        if content_class in ("unreadable", "utf16_or_utf32_text"):
            unchecked.append({"file": path, "reason": content_class})
            continue
        if content_class is not None:
            exempt.append({"file": path, "reason": content_class})
            continue
        if added is None:
            # git counted nothing for it, even asked to read it as text
            unchecked.append({"file": path, "reason": "added_lines_not_matched"})
            continue
        lines = _git_lines(data)
        lines_by_path[path] = lines
        hunks = raw_hunks.get(path, [])
        # the lines the parsed hunks add for this exact name, against git's own count
        if sum(end - start + 1 for start, end in hunks) != added:
            unchecked.append({"file": path, "reason": "added_lines_not_matched"})
        # any hunk's end line past the file's own, whichever hunk it is
        elif max(end for _start, end in hunks) > len(lines):
            unchecked.append({"file": path, "reason": "lines_past_end"})
        elif _diffed_lines(printed.get(path), base_blobs) != lines:
            # the file read is not the text git diffed: a check-in filter, a conversion,
            # or a change made after the diff stands between the two
            unchecked.append({"file": path, "reason": "diffed_text_not_matched"})
        else:
            read.append(path)
    return lines_by_path, owed, read, unchecked, exempt


def _base_blobs(repo: Path, base: str, paths: list) -> dict:
    """Return every path's bytes as they stood at `base`, batched into one git call.
    Logic: reads every path through one `git cat-file --batch` stream,
    falling back to one `git show` per path only for a path containing a
    newline or carriage return, which the batch's line framing cannot carry.

    @param repo: the repository's working directory (Path)
    @param base: the git ref to read every path at (str)
    @param paths: the repo-relative paths to resolve (list of str)
    @return: {path: its bytes at that ref, or None when missing, a non-blob
             entry (e.g. a submodule gitlink), or otherwise unresolvable} (dict)
    @raises GateError: the batch call itself fails, or its output cannot be parsed
    """
    # resolving every path through one batched git call avoids one subprocess
    # spawn per path (one spawn per path would cost minutes on a large map)
    # p: one candidate path; a path containing \r or \n breaks the batch's
    # line-framed protocol below, so these few fall back to a per-file read
    weird = [p for p in paths if "\n" in p or "\r" in p]
    plain = [p for p in paths if p not in weird]   # every other path rides the one batched call
    out = {}
    for p in weird:                      # the weird paths, read one by one
        try:
            # git show reads the blob at <ref>:<path> without touching the working tree
            out[p] = _git_bytes(repo, "-c", "core.quotepath=false", "show", f"{base}:{p}")
        except GateError:
            out[p] = None
    if not plain:
        return out
    # one "<base>:<path>\n" request line per path — git cat-file --batch's
    # own line-framed input format
    req = "".join(f"{base}:{p}\n" for p in plain).encode("utf-8")
    proc = subprocess.run(
        ["git", "-C", str(repo), "-c", "core.quotepath=false",
         "cat-file", "--batch"],
        input=req, capture_output=True)
    if proc.returncode != 0:
        # proc.stderr is bytes here (no text=True was requested), so it is
        # decoded before any line is taken from it
        stderr = (proc.stderr or b"").decode("utf-8", "replace").strip()
        # the last stderr line, cleaned, is the message a user sees
        detail = _clean(stderr.splitlines()[-1] if stderr else "no detail")
        raise GateError(
            f"git cat-file failed under {repo} — the check needs a git "
            f"repository and a valid base ({detail})")
    # exit 0 + a well-framed stream is the acceptance rule; per-entry
    # stderr noise degrades that entry (missing -> unresolved), matching
    # the per-file read's semantics above. Header forms WITHOUT a body are
    # KEYWORDS: 'missing', 'ambiguous', and — observed in practice —
    # '<sha> submodule' for a gitlink whose commit
    # this odb has never fetched. The rule is the shape, not a keyword
    # list: a non-numeric tail means no size and no body.
    buf, i = proc.stdout, 0   # buf: the whole batch response; i: the read cursor into it
    try:
        for p in plain:
            j = buf.index(b"\n", i)       # j: the end of this entry's header line
            # this entry's header: "<sha> <type> <size>", or a bodiless keyword form
            header = buf[i:j].decode("utf-8", "replace")
            i = j + 1
            # the header's last token: a byte size, or a keyword such as "missing"
            tail = header.rsplit(" ", 1)[-1]
            if not tail.isdigit():
                out[p] = None            # keyword header — no body follows
                continue
            size = int(tail)
            body, i = buf[i:i + size], i + size + 1   # +1: trailing \n
            if len(body) != size:
                raise ValueError("body shorter than declared size")
            # only a blob's body is file text; any other object kind resolves to None
            out[p] = body if " blob " in header else None
    except ValueError as e:
        # a desynced stream must never become silent wrong fingerprints
        raise GateError(
            f"git cat-file batch output could not be parsed under {repo} "
            f"— re-run the check; if it persists, use --base with a full "
            f"commit id ({_clean(str(e))})") from e
    return out


def _base_tree_lines(repo: Path, base: str, paths: list) -> dict:
    """Return every path's lines as they stood at `base`, cut where Python's parser ends a line.

    @param repo: the repository's working directory (Path)
    @param base: the git ref to read every path at (str)
    @param paths: the repo-relative paths to resolve (list of str)
    @return: {path: lines at that ref, or None when _base_blobs gives it no bytes} (dict)
    @raises GateError: the batch call itself fails, or its output cannot be parsed
    """
    return {path: None if data is None else _parser_lines(data.decode("utf-8", "replace"))
            for path, data in _base_blobs(repo, base, paths).items()}


def _commit_epoch(repo: Path, ref: str):
    """Return a commit's timestamp, used to bound how far back a disclosure may reach.

    @param repo: the repository's working directory (Path)
    @param ref: the git ref to resolve (str)
    @return: the commit's UNIX epoch seconds, or None when `ref` cannot be resolved (float or None)
    """
    try:
        out = _git(repo, "show", "-s", "--format=%ct", ref)
        return float(out.strip().splitlines()[0])   # %ct's one line of output, as seconds
    except (GateError, ValueError, IndexError):
        return None


def _fresh_disclosures(repo: Path, base: str, disclosures: list) -> list:
    """Return the disclosures recorded no earlier than this check's own base commit.
    Logic: resolves the base commit's own timestamp, then keeps only the
    disclosures whose own "at" timestamp is on or after it; fails closed
    (drops everything) when the base time itself cannot be resolved.

    @param repo: the repository's working directory (Path)
    @param base: the git ref this run is comparing against (str)
    @param disclosures: every recorded disclosure, each a dict with an "at" timestamp (list of dict)
    @return: the disclosures that can still cover a finding in this run (list of dict)
    """
    if not disclosures:
        return disclosures
    base_epoch = _commit_epoch(repo, base)
    if base_epoch is None:
        return []
    fresh = []
    for d in disclosures:            # d: one recorded disclosure
        at = d.get("at")
        try:
            # a missing or malformed "at" value fails closed: d_epoch stays None
            d_epoch = datetime.fromisoformat(at).timestamp() if at else None
        except (ValueError, TypeError):
            d_epoch = None
        if d_epoch is not None and d_epoch >= base_epoch:
            # a disclosure can only vouch for work done since this change's
            # own base — an old, unrelated claim cannot cover a later regeneration
            fresh.append(d)
    return fresh


def _snippet(lines: list, anchor_ln: int, window: int, stops: list) -> str:
    """Return a unit's code window: from its anchor line, up to `window` lines down,
    but cut short at the first later anchor in `stops` so neighboring units never overlap.

    @param lines: the file's lines, 0-indexed (list of str)
    @param anchor_ln: the unit's anchor line, 1-based (int)
    @param window: how many lines the window spans at most (int)
    @param stops: other anchors' 1-based line numbers in the same file (list of int)
    @return: the window's text, lines joined with newlines (str)
    """
    start = anchor_ln - 1
    end = min(start + window, len(lines))
    for stop in stops:
        if start + 1 < stop <= end:
            end = stop - 1          # truncate before the next anchor, never past it
    return "\n".join(lines[start:end])   # start:end is the window, already truncated above


def _unit_fingerprints(repo: Path, base: str, units: list, cfg):
    """Return every resolvable unit's fingerprint at the base tree, and what could not be.
    Logic: groups units by file, resolves each unit's anchor line in that
    file's base-tree text, then shingles a window around it; a unit whose
    line or shingles cannot be produced is reported as unresolved rather
    than dropped silently, and a .py unit resolved only by substring (not
    AST-verified) is reported separately as low_confidence.

    @param repo: the repository's working directory (Path)
    @param base: the git ref the fingerprints are taken at (str)
    @param units: the mapped units to fingerprint (list of dict)
    @param cfg: the scan config, read for dup_window and dup_shingle_k (ScanConfig)
    @return: (prints, unresolved, low_confidence) — prints is a list of (unit,
             shingle set) pairs; unresolved is every anchor whose line or
             shingles could not be produced (a same-change rename would
             otherwise silently blind the check); low_confidence is every
             .py anchor whose line was only a substring guess, never
             AST-confirmed, so its print may sit at the wrong code (tuple)
    """
    by_file = {}
    for u in units:
        if u.get("anchor") and u.get("file"):
            by_file.setdefault(u["file"], []).append(u)   # group this unit under its own file
    prints, unresolved, low_confidence = [], [], []   # three empty result buckets, filled below
    tree = _base_tree_lines(repo, base, list(by_file))
    for f, us in by_file.items():        # f: one file; us: that file's units
        lines = tree.get(f)
        if lines is None:
            # the file could not be read at the base: every one of its units is unresolved
            unresolved.extend(u["anchor"] for u in us)
            continue
        anchor_line = {}
        anchor_low_conf = {}
        for u in us:
            # falls back to the anchor's trailing name when no hook was recorded
            hook = u.get("hook") or u["anchor"].split("::")[-1]
            # the TRUE (AST-verified where possible) line, not the naive
            # substring guess — reusing the same resolver the harvest
            # scan itself uses, so the check that promises "silent
            # regeneration is impossible" never fingerprints the wrong
            # code for a unit the scan resolves correctly
            resolved = resolve_line(f, lines, hook)
            # keyed by anchor, so the snippet pass below can look up any unit's line
            anchor_line[u["anchor"]] = resolved["line"]
            # only a .py anchor can be AST-verified at all (resolve_line
            # only AST-verifies Python), so only a .py, substring-only
            # resolution is flagged low-confidence; every other kind of
            # unit is never marked this way
            anchor_low_conf[u["anchor"]] = (
                f.endswith(".py") and resolved["line"] is not None
                and not resolved["verified"])
        for u in us:
            ln = anchor_line.get(u["anchor"])   # ln: this unit's resolved anchor line, or None
            if not ln:
                unresolved.append(u["anchor"])   # no line at all: unfingerprintable
                continue
            # a, x: each other unit's anchor and resolved line in this file;
            # stops lets _snippet cut the window short before a neighbor's anchor
            stops = [x for a, x in anchor_line.items()
                     if x and a != u["anchor"]]
            sh = shingles(tokenize(_snippet(lines, ln, cfg.dup_window,
                                            stops)), cfg.dup_shingle_k)
            if sh:
                prints.append((u, sh))
                # set above only for a substring-only .py resolution
                if anchor_low_conf.get(u["anchor"]):
                    low_confidence.append(u["anchor"])
            else:
                unresolved.append(u["anchor"])   # a line was found but nothing to shingle
    return prints, unresolved, low_confidence


def _best_print(sh: set, prints: list):
    """Return the mapped fingerprint most similar to `sh`.
    Logic: scores `sh` against every mapped (unit, shingle set) pair with
    Jaccard similarity and keeps the highest; shared by both the range
    pass and the whole-file scatter pass in gate_check.

    @param sh: the candidate block's shingle set (set)
    @param prints: every mapped unit's (unit, shingle set) pair (list of tuple)
    @return: (unit, similarity) of the best match, or (None, 0.0) when prints is empty (tuple)
    """
    best, best_sim = None, 0.0          # no match yet
    for u, ush in prints:                # u: a mapped unit; ush: that unit's own shingle set
        sim = jaccard(sh, ush)
        if sim > best_sim:
            best, best_sim = u, sim      # sim beats the current best: replace it
    return best, best_sim


def _usable_disclosure(record: dict) -> bool:
    """Return whether the check can read a disclosure record: its description, where it has one, is text.

    @param record: one JSON object of the disclosures file (dict)
    @return: True when the record's description is absent, empty or a string (bool)
    """
    return isinstance(record.get("description") or "", str)


def _eligible(unit: dict, block_text: str, d: dict) -> bool:
    """Return whether one disclosure could cover one finding, in isolation.
    Logic: a content-free disclosure covers nothing; a disclosure that
    names the unit's own anchor covers it outright; otherwise the
    disclosure's description must overlap both the added block's text
    and the unit's own terms past a threshold. Used as the edge test for
    the bipartite match in _match_disclosures.

    @param unit: the mapped unit a finding regenerates (dict)
    @param block_text: the added block's text the finding was found in (str)
    @param d: one recorded disclosure (dict)
    @return: True when this disclosure, alone, could cover this finding (bool)
    """
    desc_text = (d.get("description") or "").strip()
    if not desc_text:
        return False                    # a content-free claim covers nothing
    # an explicit planned_anchor claim names its unit directly and covers it outright
    if d.get("planned_anchor") and d["planned_anchor"] == unit.get("anchor"):
        return True
    desc = _terms(desc_text)            # desc: the disclosure's description, as a term set
    return (f1(desc, _terms(block_text)) >= 0.35
            and f1(desc, _unit_terms(unit)) >= 0.15)


def _match_disclosures(findings: list, disclosures: list) -> dict:
    """Return the maximum-cardinality pairing of findings to disclosures.
    Logic: builds the eligibility graph (which disclosure could cover
    which finding), then runs Kuhn's augmenting-path matching so each
    disclosure is assigned to at most one finding — not a greedy
    first-match, which could strand a later finding whose only eligible
    disclosure a greedy pass had already given to an earlier one.

    @param findings: (unit, block_text) pairs, one per finding, in order (list of tuple)
    @param disclosures: every disclosure a finding might be covered by (list of dict)
    @return: {finding index: disclosure index} for every finding the matching could cover (dict)
    """
    # adj[finding index] lists every disclosure index eligible to cover it
    adj = [[j for j, d in enumerate(disclosures)
            if _eligible(unit, text, d)]
           for unit, text in findings]
    match_to = [-1] * len(disclosures)      # disclosure index -> finding index, -1 when unmatched

    def augment(fi: int, seen: set) -> bool:
        """Try to give finding `fi` a disclosure, re-matching a current holder elsewhere if needed.

        @param fi: the finding index seeking a disclosure (int)
        @param seen: disclosure indices already tried in this attempt, mutated in place (set)
        @return: True when `fi` was matched to some disclosure (bool)
        """
        for dj in adj[fi]:               # dj: one disclosure index eligible for finding fi
            if dj in seen:
                continue
            seen.add(dj)
            # dj is free, or its current holder can be re-matched elsewhere to free it
            if match_to[dj] == -1 or augment(match_to[dj], seen):
                match_to[dj] = fi
                return True
        return False

    for fi in range(len(findings)):
        augment(fi, set())

    # invert match_to (disclosure -> finding) into finding -> disclosure,
    # dropping any disclosure left unmatched (-1)
    return {fi: dj for dj, fi in enumerate(match_to) if fi != -1}


def _aggravation(unit: dict, ctx: dict) -> str:
    """Return extra context on why regenerating this unit is worse than usual.
    Logic: flags a ratified unit that is a member of a duplication
    cluster, and separately flags a unit a merge has already consolidated.

    @param unit: the mapped unit a finding regenerates (dict)
    @param ctx: the gate's loaded context, read for duplication and merge records (dict)
    @return: the flags joined with "; ", or "" when neither applies (str)
    """
    parts = []
    if (unit.get("status") or "") == "ratified":
        for c in (ctx.get("duplication") or {}).get("clusters") or []:
            # c: one duplication cluster; the unit's own anchor among its member anchors
            if any(m.get("anchor") == unit.get("anchor")
                   for m in c.get("members") or []):
                parts.append(f"regenerates a member of a RATIFIED "
                             f"duplication cluster ({c.get('id')})")
                break
    for r in (ctx.get("merged") or {}).get("clusters") or []:    # r: one completed merge record
        if unit.get("anchor") in (r.get("member_anchors") or []):
            parts.append("reintroduces a site a merge already consolidated")
            break
    return "; ".join(parts)


def gate_check(scan_dir: str | Path, repo: str | Path,
               base: str = "HEAD") -> dict:
    """Run the gate: find every added block that regenerates a mapped unit, and
    whether a disclosure covers it.
    Logic: fingerprints every mapped unit at `base`, fingerprints the
    change's added blocks (both as contiguous ranges and, separately, as
    one whole-file concatenation so a fragmented copy cannot escape
    detection), matches the resulting findings against fresh disclosures,
    and certifies `ok` only when every finding is disclosed, no mapped
    unit was left unresolved or low-confidence, and every changed file
    that holds added content was read or is exempt.

    @param scan_dir: the scan directory holding the map and duplication config (str or Path)
    @param repo: the repository's working directory (str or Path)
    @param base: the git ref the change is compared against (str)
    @return: {"ok": bool, "base": str, "findings": list of dict,
             "unresolved_units": sorted list of anchor str,
             "low_confidence_units": sorted list of anchor str,
             "unchecked_files": the changed files the check did not read and
             "exempt_files": those it owes no reading, each a sorted list of
             {"file": path, "reason": class name},
             "file_coverage": {"with_content", "read", "unchecked", "exempt"},
             four counts whose last three add up to the first,
             "unparsed_disclosures": {"line", "reason"} for every line of
             the disclosures file that is not a record} (dict)
    @raises GateError: the repository, base ref, or scan data cannot be read,
            or the count of changed files does not add up
    """
    scan, repo = Path(scan_dir), Path(repo)   # repo re-bound as a Path alongside scan
    ctx = load_gate_context(scan)        # ctx: the scan's map, duplication and merge records
    meta = scan / "scan.json"
    # cfg: ScanConfig's defaults, overridden below by scan.json's own config values
    cfg = ScanConfig()
    if meta.exists():
        try:
            data = json.loads(meta.read_text(encoding="utf-8"))
            # only fields ScanConfig already defines are applied; anything
            # else in scan.json's config block is ignored here
            for key, value in (data.get("config") or {}).items():
                if hasattr(cfg, key):
                    setattr(cfg, key, value)
        except (ValueError, TypeError):
            pass                        # defaults are an honest fallback
    # scan.json is trusted verbatim above — a nonsense
    # dup_threshold/dup_shingle_k must never silently disable the guard it
    # configures (see ScanConfig.clamp's docstring for the mechanism).
    cfg.clamp()

    # every call that reads the working tree runs against a private index in which an
    # untracked file is an added one, so git counts, diffs and pairs it like any other
    with _private_index(repo) as env:
        # raw_hunks feeds the whole-file pass below; printed is the text git diffed, hunk by hunk
        blocks, raw_hunks, printed = _added_blocks(repo, base, env=env)
        # git's own count of added lines per changed file, and from it the bucket every
        # file with content lands in; file_lines holds each such file cut into git's lines
        counts, moved_from = _added_counts(repo, base, env)
        for path in _deleted_paths(repo, base, env):
            counts.pop(path, None)      # git's own word that the path is gone: nothing to read
        # the files git counted no lines for, each classed once by its bytes. Those whose
        # bytes are text all the same are asked of git again as text, by exact name
        known = {path: _content_class(repo / path, True)
                 for path, added in counts.items() if added is None}
        undiffed = [path for path in sorted(known) if known[path][0] is None]
        for first in range(0, len(undiffed), _TEXT_PATHS_PER_CALL):
            group = undiffed[first:first + _TEXT_PATHS_PER_CALL]
            # a moved file is named with its old path too, so git pairs the two and
            # its hunks are what the change added, never the whole file
            named = group + [moved_from[path] for path in group if path in moved_from]
            # :(top,literal) reads a path from the repository's root, character for character
            text_blocks, text_hunks, text_printed = _added_blocks(
                repo, base, extra=("--text",),
                paths=[":(top,literal)" + path for path in named], env=env)
            for path in group:
                # only the paths this call was asked about are taken from its answer: a
                # record under any other name could only stand in for another file's own.
                # git counts no lines for a file it calls binary, asked as text or not,
                # so the count of a file read this way is what its own text hunks add;
                # a path the text diff did not name keeps no count at all
                if path in text_hunks:
                    raw_hunks[path] = text_hunks[path]
                    blocks[path] = text_blocks.get(path, [])
                    if path in text_printed:
                        printed[path] = text_printed[path]
                    counts[path] = sum(end - start + 1 for start, end in text_hunks[path])
    # the base text of every path a patch was taken against, read in one call
    base_blobs = _base_blobs(repo, base, sorted({entry["from"] for entry in printed.values()
                                                 if entry["from"] is not None}))
    file_lines, owed, read_files, unchecked, exempt = _file_coverage(
        repo, counts, raw_hunks, known, printed, base_blobs)
    with_content = len(owed)
    if with_content != len(read_files) + len(unchecked) + len(exempt):
        raise GateError("the account of changed files does not add up — "
                        "a file with content is in no bucket, or in two")
    # every mapped unit's fingerprint at base, plus what could not be fingerprinted
    prints, unresolved, low_confidence = _unit_fingerprints(
        repo, base, _safe_units(ctx.get("map")), cfg)

    disclosures, unparsed = [], []
    dpath = scan / "map" / "disclosures.jsonl"   # dpath: the scan's recorded-disclosures file
    if dpath.exists():
        # the file's bytes are cut where a text read ends a line and each line is
        # decoded on its own. A line that is not a record covers nothing, so it
        # never hides a finding; its position is reported.
        disclosures, unparsed = parse_json_lines(dpath.read_bytes(), usable=_usable_disclosure)
    disclosures = _fresh_disclosures(repo, base, disclosures)

    specs, seen_file_unit = [], set()   # matched blocks; the (file, unit) pairs already named
    for f, ranges in blocks.items():    # f: one file; ranges: its merged added-line ranges
        # the file's CURRENT text (not the base tree): a block is judged
        # against what the change actually added
        lines = file_lines.get(f)
        if lines is None:
            continue                    # no file was read under this name
        for start, end in ranges:        # one added range in this file
            # the range's own lines, 1-based inclusive sliced 0-based, cut again at
            # carriage returns: git's one line can hold several that end in a
            # carriage return alone, and the size floor counts those
            added_lines = _carriage_return_lines(lines[start - 1:end])
            if len(added_lines) < _MIN_BLOCK_LINES:
                continue
            text = "\n".join(added_lines)
            sh = shingles(tokenize(text), cfg.dup_shingle_k)
            if not sh:
                continue
            best, best_sim = _best_print(sh, prints)   # closest mapped unit by similarity
            if best is None or best_sim < cfg.dup_threshold:
                continue
            specs.append({"file": f, "lines": f"{start}-{end}",
                          "unit": best, "text": text,
                          "similarity": best_sim})
            seen_file_unit.add((f, best.get("anchor")))

    # a copy fragmented into <
    # _MIN_BLOCK_LINES pieces separated by MORE than _MERGE_GAP unchanged
    # lines slips past BOTH the coalescer (which only closes small gaps)
    # and the per-range size floor above (every fragment alone is too
    # short) — raising NO finding at all. Detection must not depend on
    # contiguity: gather every ADDED line in the file — skipping the
    # unchanged filler between them, order preserved — and fingerprint
    # that concatenation too. Skipped where the range pass above already
    # named the same (file, unit) pair, so a normal contiguous copy is
    # never reported twice.
    for f, hunks in raw_hunks.items():   # f: one file; hunks: its uncoalesced added ranges
        # s, e: one hunk's start/end; n: every line number across every hunk,
        # deduplicated and ordered
        line_nos = sorted({n for s, e in hunks for n in range(s, e + 1)})
        lines = file_lines.get(f)
        if lines is None:
            continue                    # no file was read under this name
        # the added lines alone, concatenated in file order — n-1 converts
        # each 1-based line number back to a 0-based index, skipping any
        # that now runs past a file shortened since the diff was taken — and
        # cut again at carriage returns, as in the range pass above
        added_lines = _carriage_return_lines(
            [lines[n - 1] for n in line_nos if n - 1 < len(lines)])
        if len(added_lines) < _MIN_BLOCK_LINES:
            continue
        text = "\n".join(added_lines)
        sh = shingles(tokenize(text), cfg.dup_shingle_k)
        if not sh:
            continue
        best, best_sim = _best_print(sh, prints)   # closest mapped unit by similarity
        if best is None or best_sim < cfg.dup_threshold:
            continue
        if (f, best.get("anchor")) in seen_file_unit:
            continue                    # already named via the range pass
        # the span runs from the file's first added line number to its last
        specs.append({"file": f, "lines": f"{line_nos[0]}-{line_nos[-1]}",
                      "unit": best, "text": text, "similarity": best_sim})
        seen_file_unit.add((f, best.get("anchor")))

    matched = _match_disclosures(
        [(s["unit"], s["text"]) for s in specs], disclosures)   # s: one spec built above
    findings = []
    for i, s in enumerate(specs):       # i: this spec's own index; s: the spec itself
        dj = matched.get(i)   # dj: the disclosure index matched to this finding, if any
        # cover is (disclosure index, its description) when matched, else None
        cover = (dj, disclosures[dj].get("description", "").strip()) \
            if dj is not None else None
        findings.append({
            # each field read off the spec and its matched unit; cover is
            # None when unmatched, so "disclosed" and "covered_by" default
            # to false/empty rather than raising
            "file": s["file"], "lines": s["lines"],
            "regenerates": s["unit"].get("anchor"),
            "similarity": round(s["similarity"], 3),
            "disclosed": cover is not None,
            "covered_by": cover[1][:200] if cover else "",
            "aggravation": _aggravation(s["unit"], ctx),
        })

    # A mapped unit whose fingerprint could not be resolved at the base tree
    # contributes NOTHING to `prints`, so a byte-for-byte regeneration of it
    # raises no finding at all — `ok` must not certify "clean" while a blind
    # spot like that exists, or the gate's own WARNING (whose anchors an
    # attacker can read) becomes an enumerable list of what to regenerate for
    # free. A .py
    # anchor located only by substring (AST-unverified) is the SAME class of
    # blind spot — its print sits at a guessed line — so it likewise blocks
    # a clean certification, tracked as its own bucket. A changed file the
    # check did not read is the third kind: its added lines were compared
    # with nothing, so it blocks a clean certification the same way.
    by_file = itemgetter("file", "reason")   # the order both lists are returned in
    return {"ok": (all(f["disclosed"] for f in findings)   # f: one finding dict
                   and not unresolved and not low_confidence
                   and not unchecked),
            "base": base, "findings": findings,
            "unresolved_units": sorted(unresolved),
            "low_confidence_units": sorted(low_confidence),
            "unchecked_files": sorted(unchecked, key=by_file),
            "exempt_files": sorted(exempt, key=by_file),
            "unparsed_disclosures": [{"line": number, "reason": reason}
                                     for number, reason in unparsed],
            "file_coverage": {"with_content": with_content,
                              "read": len(read_files),
                              "unchecked": len(unchecked),
                              "exempt": len(exempt)}}


def format_findings(result: dict) -> str:
    """Return gate_check's result as the CI log / human-readable report.
    Logic: lists every finding as disclosed or undisclosed, appends a
    WARNING line per unresolved or low-confidence bucket and one for the
    disclosures file's lines that are not records, one UNCHECKED line per
    class of changed file not read and one EXEMPT line per class owed no
    reading, then one closing verdict line distinguishing a clean pass from
    an incomplete one so the clean-sounding message never prints while a blind spot stands.

    @param result: gate_check's own return value (dict)
    @return: the full report, lines joined with newlines (str)
    """
    # every field printed here lands in a CI LOG, and covered_by (any
    # process can append a disclosure), file (repo-controlled path) and
    # regenerates (map text) are attacker-writable — control characters
    # are stripped at this boundary exactly as the resolver strips them
    # at its own (gate._clean; the log-injection class)
    lines = []
    for f in result["findings"]:        # f: one finding dict
        tag = "DISCLOSED" if f["disclosed"] else "UNDISCLOSED"   # this finding's own status label
        # one line per finding: where it is, what it regenerates, how similar
        where = f"{_clean(f['file'])}:{_clean(f['lines'], 40)}"   # file and its line span
        lines.append(f"[{tag}] {where} "
                     f"regenerates {_clean(f['regenerates'])} "
                     f"(similarity {f['similarity']})")
        if f["disclosed"]:              # printed only when a disclosure covers this finding
            # the claim is printed so a REVIEWER judges it — a disclosure
            # is not a bypass
            lines.append(f"        covered by: "
                         f"{_clean(f['covered_by'], 500)}")
        # a ratified-cluster or merge-consolidation note, if any
        if f["aggravation"]:
            lines.append(f"        {_clean(f['aggravation'], 500)}")
    if result.get("unresolved_units"):
        # u: one anchor string; at most the first five are named explicitly
        shown = [_clean(u) for u in result["unresolved_units"][:5]]
        # one WARNING line naming up to five unresolved anchors, with a
        # trailing ellipsis when there were more
        n_unresolved = len(result["unresolved_units"])
        lines.append(f"WARNING: {n_unresolved} mapped "
                     f"{count_word(n_unresolved, 'unit', 'units')} could not be "
                     f"fingerprinted at the base "
                     f"(map may be stale — re-scan): " + ", ".join(shown)
                     + ("…" if len(result["unresolved_units"]) > 5 else ""))
    if result.get("low_confidence_units"):
        shown = [_clean(u) for u in result["low_confidence_units"][:5]]
        n_low = len(result["low_confidence_units"])
        lines.append(
            f"WARNING: {n_low} mapped .py "
            f"{count_word(n_low, 'unit', 'units')} resolved only by substring, "
            f"not AST-verified — "
            f"{count_word(n_low, 'its fingerprint sits', 'their fingerprints sit')} "
            f"at a guessed line (re-scan the map): "
            + ", ".join(shown)
            + ("…" if len(result["low_confidence_units"]) > 5 else ""))
    unparsed = [(entry["line"], entry["reason"])
                for entry in result.get("unparsed_disclosures") or []]
    if unparsed:
        # positions and reasons only: a disclosure line's own text is never printed
        lines.append(f"WARNING: {len(unparsed)} "
                     f"{count_word(len(unparsed), 'line', 'lines')} of disclosures.jsonl "
                     f"could not be read as a record ({describe_unparsed(unparsed)})")
    unchecked = result.get("unchecked_files") or []
    # one line per class of unread file: its count, then at most _NAMED_PATHS paths
    for reason in sorted({entry["reason"] for entry in unchecked}):
        paths = [_clean(entry["file"]) for entry in unchecked
                 if entry["reason"] == reason]
        lines.append(f"UNCHECKED: {len(paths)} changed "
                     f"{count_word(len(paths), 'file', 'files')} the check did "
                     f"not read ({_UNCHECKED_WORDS.get(reason, reason)}): "
                     + ", ".join(paths[:_NAMED_PATHS])
                     + ("…" if len(paths) > _NAMED_PATHS else ""))
    exempt = result.get("exempt_files") or []
    # a file the check declined to read is named too, one line per class: it
    # changes no verdict, and it is never left out of the report
    for reason in sorted({entry["reason"] for entry in exempt}):
        paths = [_clean(entry["file"]) for entry in exempt
                 if entry["reason"] == reason]
        lines.append(f"EXEMPT: {len(paths)} changed "
                     f"{count_word(len(paths), 'file', 'files')} the check owes no "
                     f"reading ({_EXEMPT_WORDS.get(reason, reason)}): "
                     + ", ".join(paths[:_NAMED_PATHS])
                     + ("…" if len(paths) > _NAMED_PATHS else ""))
    undisclosed = any(not f["disclosed"] for f in result["findings"])   # f: one finding dict
    if result["ok"]:   # certified clean: all disclosed, nothing unresolved, low-confidence or unchecked
        if not result["findings"]:   # nothing regenerated at all
            lines.append("gate check: no regeneration of mapped units in "
                         "this change")
        else:
            lines.append("gate check: every regeneration is DISCLOSED — "
                         "passing with notes (reviewers: judge the claims)")
    elif undisclosed:
        lines.append("gate check: UNDISCLOSED regeneration — disclose it "
                     "(the gate's disclose_new_unit tool) or reuse the "
                     "mapped unit")
    else:
        # ok is also False here — the WARNING above
        # names mapped unit(s) this run could not fingerprint at all, or an
        # UNCHECKED line names changed file(s) it did not read, so
        # the check cannot certify "no regeneration" even though it found
        # none among what it COULD check. Never print the clean-sounding
        # "no regeneration" line in this case (see gate_check's `ok`).
        blind_units = (result.get("unresolved_units")
                       or result.get("low_confidence_units"))
        # every mapped unit the WARNING lines above name, across both buckets
        n_units = (len(result.get("unresolved_units") or [])
                   + len(result.get("low_confidence_units") or []))
        unit_word = count_word(n_units, "unit", "units")
        file_word = count_word(len(unchecked), "file", "files")
        if unchecked and blind_units:
            lines.append(f"gate check: INCOMPLETE — mapped {unit_word} and changed "
                         f"{file_word} named above could not be verified; re-scan "
                         f"the map and make the {file_word} readable before "
                         f"treating this change as clean")
        elif unchecked:
            lines.append(f"gate check: INCOMPLETE — changed {file_word} named above "
                         f"{count_word(len(unchecked), 'was', 'were')} not read; "
                         f"this change is not verified clean until "
                         f"{count_word(len(unchecked), 'it is', 'they are')}")
        else:
            lines.append(f"gate check: INCOMPLETE — mapped {unit_word} named above "
                         f"could not be verified at the base; re-scan the map "
                         f"before treating this change as clean")
    return "\n".join(lines)
