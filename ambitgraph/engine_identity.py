"""Engine identity -- a runtime CONTENT fingerprint over the files actually
executing, never a declared number.

A version number (ambitgraph/__init__.py's `__version__`) is maintained by
hand and need not track every change to the engine it labels, so a guard
built on it alone would be false comfort. This module hashes the package's
own module bytes instead, so any two scans can answer "were these two runs
read by the same instrument?" without trusting a number a developer might
forget to bump.
"""
import hashlib
import subprocess
from pathlib import Path

_PKG_DIR = Path(__file__).resolve().parent  # this module's own package directory


def compute_fingerprint(package_dir: "Path | str | None" = None) -> "str | None":
    """Return a sha256 fingerprint over every *.py file below package_dir.
    Logic: for each file (path-sorted, __pycache__ excluded), hashes its
    posix-relative path and its CRLF-normalized content, each length-prefixed
    so no path/content boundary is ambiguous — deterministic across OS and
    line-ending differences, and a single changed byte changes the digest.

    @param package_dir: the directory to scan, or None for this
           package's own directory (Path, str, or None)
    @return: the full 64-char hex digest, or None when no *.py file is
             found or any file cannot be read (str or None)
    """
    root = Path(package_dir) if package_dir is not None else _PKG_DIR
    # every .py file below root, excluding __pycache__ contents, sorted by its
    # posix-relative path so the digest does not depend on the OS walk order
    files = sorted(
        (p for p in root.rglob("*.py") if "__pycache__" not in p.parts),
        key=lambda p: p.relative_to(root).as_posix())
    if not files:
        return None
    h = hashlib.sha256()
    for p in files:
        rel = p.relative_to(root).as_posix().encode("utf-8")   # rel: path, forward-slashed
        try:
            content = p.read_bytes().replace(b"\r\n", b"\n")   # reads, then normalizes CRLF to LF
        except OSError:
            return None
        # each value's length is prefixed as big-endian bytes before the value
        # itself, so no two different (path, content) pairs can hash alike
        h.update(len(rel).to_bytes(4, "big"))
        h.update(rel)
        h.update(len(content).to_bytes(8, "big"))
        h.update(content)
    return h.hexdigest()


def compute_commit(start_dir: "Path | str | None" = None) -> "str | None":
    """Return the best-effort git commit HEAD, walking up from start_dir to find a repo.
    Logic: walks up to 32 parent directories looking for a reachable .git,
    then runs git rev-parse HEAD there; the result is informational only,
    never the comparison key (compute_fingerprint is).

    @param start_dir: where to start the upward walk, or None for this
           package's own directory (Path, str, or None)
    @return: the commit hash, or None when no .git is reachable or git
             is unavailable or fails (str or None)
    """
    cur = Path(start_dir) if start_dir is not None else _PKG_DIR
    for _ in range(32):
        if (cur / ".git").exists():
            try:
                out = subprocess.run(
                    ["git", "rev-parse", "HEAD"], cwd=str(cur),
                    capture_output=True, text=True, timeout=5)
            except (OSError, subprocess.SubprocessError):
                # OSError: git itself is unavailable (not on PATH, etc).
                # SubprocessError: a locked index, a credential or LFS helper
                # prompt, an AV scan on Windows, or a network-backed checkout
                # can all make git hang past the timeout=5 bound -- this
                # field is best-effort and informational only, so neither
                # failure may crash the scan.
                return None
            # returncode 0: git succeeded; otherwise no commit, not a guess
            return out.stdout.strip() if out.returncode == 0 else None
        parent = cur.parent
        if parent == cur:          # a root's own .parent is itself: stop rather than loop forever
            return None
        cur = parent
    return None
