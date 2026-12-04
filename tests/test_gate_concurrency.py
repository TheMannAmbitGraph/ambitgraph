"""record_disclosure must not lose or TEAR entries under concurrent
writers — and QUICKSTART itself invites registering the same scan with
several IDE assistants at once, each in its own process. The append holds
an OS-level exclusive lock around the single write, so every line
survives and every line parses.
"""
import json
import multiprocessing as mp
import os
import threading
import time

import pytest

from ambitgraph.gate import record_disclosure

WRITERS, EACH = 4, 25


def _worker(scan_dir_str: str, n: int) -> None:
    for i in range(n):
        record_disclosure(scan_dir_str, f"entry {i}",
                          reason="concurrency probe")


@pytest.mark.timing
def test_concurrent_disclosures_never_lose_or_tear(tmp_path):
    scan = tmp_path / "scan"
    procs = [mp.Process(target=_worker, args=(str(scan), EACH))
             for _ in range(WRITERS)]
    for p in procs:
        p.start()
    for p in procs:
        p.join(timeout=60)
        assert p.exitcode == 0
    lines = (scan / "map" / "disclosures.jsonl").read_text(
        encoding="utf-8").strip().splitlines()
    assert len(lines) == WRITERS * EACH          # nothing silently dropped
    for ln in lines:
        json.loads(ln)                           # nothing torn mid-line


@pytest.mark.skipif(os.name != "nt", reason="Windows mandatory-byte-lock class")
def test_writers_lock_does_not_collide_with_a_concurrent_reader(tmp_path):
    # _lock_exclusive must not lock BYTE 0 of disclosures.jsonl while
    # appending — byte 0 overlaps the file's real content, and Windows
    # msvcrt/LockFile byte locks are MANDATORY (not advisory like POSIX
    # flock). A concurrent gate_check read (a single ReadFile spanning
    # byte 0, no lock, no retry) would collide with the writer's held lock
    # and raise a raw PermissionError — a broken rule (a failure must
    # degrade in plain words, never a traceback) and, absent any handling
    # in the CLI, a crash on the everyday `ambit gate check` surface
    # exactly when QUICKSTART's own multi-assistant setup runs a writer
    # and a reader against one scan dir at once. This test holds the
    # writer's lock and makes that exact read.
    from ambitgraph import gate as g
    p = tmp_path / "disclosures.jsonl"
    p.write_text('{"description": "seed"}\n', encoding="utf-8")

    released = threading.Event()
    held = threading.Event()

    def hold_lock():
        with open(p, "r+", encoding="utf-8", newline="\n") as f:
            g._lock_exclusive(f)
            try:
                held.set()
                released.wait(timeout=5)
            finally:
                g._unlock(f)

    t = threading.Thread(target=hold_lock)
    t.start()
    held.wait(timeout=5)
    time.sleep(0.05)          # let the OS-level lock actually land
    try:
        p.read_text(encoding="utf-8")     # the exact call gate_check makes
    finally:
        released.set()
        t.join(timeout=5)
