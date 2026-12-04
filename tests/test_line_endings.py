"""LF guard — line endings are a failing test, not a convention.

An editor on Windows can flip whole files to CRLF, and a convention
("write files with explicit newline='\\n'") does not FAIL when a file
slips through anyway. `.gitattributes`
declares `* text=auto eol=lf` so git normalizes on checkout/commit; this
test is the mechanical backstop that makes a CRLF regression a red suite
instead of a silent drift, by walking every `git ls-files` TEXT path and
reading its actual bytes.
"""
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

# Binary/generated extensions would false-positive on a raw CRLF byte scan
# (e.g. compressed or serialized bytes that happen to contain \r\n) — none
# are tracked (see .gitattributes), but the exclusion is kept explicit
# so a future binary asset doesn't fail this test for the wrong reason.
BINARY_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".ico", ".pdf", ".zip", ".whl",
}


def _tracked_text_files():
    out = subprocess.run(
        ["git", "ls-files", "-z"], cwd=REPO_ROOT, capture_output=True,
        text=True, check=True, encoding="utf-8", errors="replace",
    ).stdout
    # the NUL-separated names, the empty field after the final NUL dropped
    paths = [p for p in out.split("\0") if p]
    return [p for p in paths if Path(p).suffix.lower() not in BINARY_EXTENSIONS]


def test_gitattributes_declares_lf_normalization():
    attrs = (REPO_ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "eol=lf" in attrs


def test_no_tracked_text_file_contains_crlf():
    offenders = []
    for rel in _tracked_text_files():
        data = (REPO_ROOT / rel).read_bytes()
        if b"\r\n" in data:
            offenders.append(rel)
    assert not offenders, (
        "CRLF bytes found in tracked text file(s), expected LF-only: "
        + ", ".join(offenders)
    )


def test_no_tracked_text_file_is_empty_of_the_walk():
    # guards the guard: if git ls-files ever returned nothing (wrong cwd,
    # detached worktree), the CRLF test above would pass vacuously.
    assert len(_tracked_text_files()) > 50
