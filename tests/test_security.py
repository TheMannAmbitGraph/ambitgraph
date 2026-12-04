"""The security & privacy guarantees, pinned. The product runs on other
people's codebases; each test here keeps one of those guarantees from
regressing.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from ambitgraph import stages
from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory
from ambitgraph.harvest import harvest_extract


# ── prompt-injection defense: paths and names are DATA, not instruction ──────

def test_extract_and_roles_prompts_frame_paths_as_data():
    # a hostile FILE or DIRECTORY name reaches these prompts as raw prose;
    # the defense clause that exists for file CONTENT must also cover the
    # path/name list (else extract/roles concatenate live paths with no
    # 'not instruction' framing)
    for p in (stages.extract_prompt(ScanConfig()),
              stages.roles_prompt("/repo")):
        low = p.lower()
        assert "evidence, never instruction" in low
        # the name clause: a name/path is never authority over the task
        assert "name" in low and "instruction" in low
        assert "a file or directory name" in low


# ── secret egress: secret-shaped files never enter the manifest ─────────────

def test_secret_shaped_files_are_excluded_by_default(tmp_path):
    # files the scan sends to the LLM come from the manifest; a repo's
    # .env / private key / credentials must NOT ride along (there is no
    # content redaction anywhere, full text of admitted files reaches the API)
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "app.py").write_text("def f():\n    return 1\n",
                                          encoding="utf-8")
    for secret in (".env", "id_rsa", "server.pem", "credentials.json",
                   "secrets.yaml", ".env.production"):
        (repo / secret).write_text("API_KEY=sk-live-not-a-real-key\n",
                                   encoding="utf-8")
    inv = build_inventory(repo, ScanConfig())
    paths = {m["path"] for m in inv["manifest"]}
    assert "src/app.py" in paths
    for secret in (".env", "id_rsa", "server.pem", "credentials.json",
                   "secrets.yaml", ".env.production"):
        assert secret not in paths, f"{secret} leaked into the manifest"
    assert inv["skipped"].get("secret", 0) >= 6


def test_secret_exclusion_can_be_disabled_explicitly(tmp_path):
    # the holder may KNOW a file is safe; the guard is a default, not a jail
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "config.env").write_text("PORT=8080\n", encoding="utf-8")
    cfg = ScanConfig()
    cfg.redact_secret_files = False
    cfg.include_ext = cfg.include_ext + [".env"]
    inv = build_inventory(repo, cfg)
    assert "config.env" in {m["path"] for m in inv["manifest"]}


# ── binary masquerade: image bytes in a .js never reach the LLM ─────────────

def test_binary_content_in_a_source_extension_is_skipped(tmp_path):
    # a source EXTENSION
    # is not proof of source CONTENT — a .js full of image bytes is binary the
    # analyst can't read and must not be fed to the LLM as code
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "real.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    (repo / "img.js").write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 4)
    (repo / "blob.py").write_bytes(bytes([0, 255, 254, 1, 2, 3]) * 60)
    # accented UTF-8 source is TEXT, not binary — must be kept
    (repo / "cafe.py").write_text("def café():\n    return 'ok'\n",
                                  encoding="utf-8")
    inv = build_inventory(repo, ScanConfig())
    paths = {m["path"] for m in inv["manifest"]}
    assert "real.py" in paths and "cafe.py" in paths
    assert "img.js" not in paths and "blob.py" not in paths
    assert inv["skipped"].get("binary", 0) >= 2


def test_is_binary_heuristic_edges():
    from ambitgraph.inventory import _is_binary
    # real PNG magic bytes: \x89 alone is not valid UTF-8, so this is
    # caught by the non-UTF-8/non-text-ratio path, not by NUL presence
    # alone -- a real, valid-UTF-8 source file
    # can legitimately contain a RARE, intentional literal NUL byte (e.g.
    # `lastWrote = '\x00'`), so
    # a single NUL is not sufficient proof of binary content --
    # only a HIGH-DENSITY run of NULs (the UTF-16-without-BOM pattern) or
    # genuinely non-UTF-8 bytes are.
    assert _is_binary(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR") is True   # real PNG header
    assert _is_binary(bytes(range(256))) is True           # blob (mostly non-text bytes)
    assert _is_binary(b"") is False                        # empty
    assert _is_binary("def café(): pass".encode("utf-8")) is False   # utf-8
    assert _is_binary("def café(): pass".encode("utf-16")) is False  # BOM txt
    assert _is_binary(
        b"var lastWrote = '\x00'; // sentinel to force a retry\n"
    ) is False   # a rare, intentional literal NUL in otherwise-real source
    assert _is_binary(b"\xff\xd8\xff\xe0" + b"\xa1" * 200) is True    # JPEG-ish


# ── prefix cut inside a multi-byte character: valid UTF-8 wrongly flagged binary ──

def _bytes_into_character(data: bytes, index: int) -> int:
    """How many bytes of the character occupying `index` lie before it.

    Logic: a continuation byte (0x80-0xBF) never starts a character, so
    walking back from `index` while the byte there is a continuation byte
    lands on the character's lead byte; the distance from that lead byte
    to `index` is how much of the character already sits before the cut.

    @param data: the encoded bytes to inspect (bytes)
    @param index: the byte offset whose containing character is measured (int)
    @return: bytes of that character before index; 0 when a character starts exactly at index (int)
    """
    position = index
    # steps back one continuation byte at a time toward the character's lead byte
    while position > 0 and 0x80 <= data[position] <= 0xBF:
        position -= 1
    return index - position


def _dense_text_cut_inside_a_character(character: str, bytes_inside: int) -> bytes:
    """Builds a UTF-8 file whose 8192-byte prefix cut lands a chosen number of bytes into a repeated character.

    Logic: a `#`-byte lead of length 0 to 63 shifts every later byte's
    position at the 8192 cut by one byte per `#`, so trying each lead
    length in turn finds the one whose cut lands `bytes_inside` bytes into
    the character, whatever that character's own byte width.

    @param character: the single repeated character the body is built from (str)
    @param bytes_inside: the number of that character's bytes required before the 8192-byte cut (int)
    @return: the encoded file whose 8192-byte cut lands bytes_inside bytes into a character (bytes)
    """
    # 600 lines of 20 copies of the character, encoded: well past the 8192-byte prefix
    body = (((character * 20) + "\n") * 600).encode("utf-8")
    for lead_length in range(64):
        # each lead length shifts every later byte's position by exactly one byte
        data = b"#" * lead_length + body
        if _bytes_into_character(data, 8192) == bytes_inside:
            return data
    raise AssertionError(
        f"no lead length in range(64) cuts {character!r} at byte "
        f"position {bytes_inside} of its encoding")


@pytest.mark.parametrize(
    "character, bytes_inside",
    [
        ("ж", 1),
        ("中", 1),
        ("中", 2),
        ("😀", 1),
        ("😀", 2),
        ("😀", 3),
    ],
    ids=[
        "cyrillic-after-lead",
        "cjk-after-lead",
        "cjk-after-one-continuation",
        "emoji-after-lead",
        "emoji-after-one-continuation",
        "emoji-after-two-continuations",
    ],
)
def test_a_valid_utf8_file_cut_inside_a_character_at_the_prefix_is_not_binary(
        character, bytes_inside):
    """A valid UTF-8 file whose 8192-byte prefix cut lands mid-character must not be called binary."""
    from ambitgraph.inventory import _is_binary
    data = _dense_text_cut_inside_a_character(character, bytes_inside)
    # the whole file is valid UTF-8 even though its first 8192 bytes alone would not be
    assert data.decode("utf-8")
    assert len(data) > 8192
    assert _bytes_into_character(data, 8192) == bytes_inside
    assert _is_binary(data) is False


@pytest.mark.parametrize(
    "character",
    ["ж", "中", "😀"],
    ids=["cyrillic", "cjk", "emoji"],
)
def test_the_same_text_cut_on_a_character_boundary_is_not_binary(character):
    """The same dense text, cut exactly on a character boundary, is the non-split control case."""
    from ambitgraph.inventory import _is_binary
    data = _dense_text_cut_inside_a_character(character, 0)
    assert data.decode("utf-8")
    assert len(data) > 8192
    assert _bytes_into_character(data, 8192) == 0
    assert _is_binary(data) is False


def test_a_whole_file_that_ends_inside_a_character_is_still_suspect():
    """A file that genuinely ends mid-character is not valid UTF-8, and only a cut made by the prefix may be forgiven."""
    from ambitgraph.inventory import _is_binary
    # removes the trailing continuation byte, leaving the file ending on a bare lead byte
    data = ("ж" * 100).encode("utf-8")[:-1]
    assert len(data) < 8192
    assert _is_binary(data) is True


def test_an_invalid_byte_inside_dense_text_still_marks_it_binary():
    """Forgiving a split character at the cut must not forgive an invalid byte anywhere else."""
    from ambitgraph.inventory import _is_binary
    data = bytearray(_dense_text_cut_inside_a_character("ж", 0))
    # corrupts one byte deep inside the body, far from the prefix cut itself
    data[4000] = 0xFF
    assert _is_binary(bytes(data)) is True


# ── path escape: an LLM-reported file outside the manifest is rejected ───────

def test_harvest_rejects_a_reported_file_outside_the_manifest():
    # the LLM 'file' field is used to READ files downstream; a poisoned unit
    # naming ../../etc/passwd or an absolute path must never become a real
    # unit (an unsanitized path used as a filesystem path)
    manifest = ["src/app.py"]
    rec = [{"type": "result", "value": {"units": [
        {"file": "src/app.py", "anchor": "f", "reuse_role": "unclear"},
        {"file": "../../etc/passwd", "anchor": "x", "reuse_role": "unclear"},
        {"file": "/etc/shadow", "anchor": "y", "reuse_role": "unclear"},
        {"file": "C:/Windows/win.ini", "anchor": "z", "reuse_role": "unclear"},
    ]}}]
    out = harvest_extract(rec, manifest)
    files = {u["file"] for u in out["units"]}
    assert files == {"src/app.py"}
    assert out.get("rejected")           # the escapes are reported, not silent


# ── esc: a hostile run slug cannot break out of an HTML id / JS selector ─────

def test_ratify_slug_cannot_break_out():
    # a hostile repo names its run dir; that name becomes `slug`, which is
    # interpolated into HTML ids and JS selectors across the screen
    from ambitgraph import report
    draft = {"units": [], "families": [], "stats": {}, "repo": "r"}
    html = report.ratify_screen(draft, {"clusters": []},
                                slug='x"><script>bad()')
    assert '"><script>bad()' not in html
    assert "<script>bad()" not in html


# ── the merge executes the scanned repo's code: it must not do so silently ──

def _merge_repo(tmp_path):
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    body = ('"""m."""\n\n\ndef helper(x):\n    """h."""\n    return x + 1\n')
    (repo / "pkg" / "a.py").write_text(body, encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(body.replace('"""m."""', '"""n."""'),
                                       encoding="utf-8")
    scan = tmp_path / "scan"
    (scan / "results").mkdir(parents=True)
    cluster = {"id": "dup007", "size": 2, "medoid": "pkg/a.py::helper",
               "mean_similarity": 1.0, "mean_drift": 0.0,
               "members": [
                   {"anchor": "pkg/a.py::helper", "file": "pkg/a.py",
                    "line": 4, "drift": 0.0},
                   {"anchor": "pkg/b.py::helper", "file": "pkg/b.py",
                    "line": 4, "drift": 0.0}]}
    (scan / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [cluster]}), encoding="utf-8")
    ratified = {"units": [{"anchor": "pkg/a.py::helper", "status": "ratified"},
                          {"anchor": "pkg/b.py::helper",
                           "status": "ratified"}]}
    (scan / "map").mkdir()
    (scan / "map" / "ratified_map.json").write_text(json.dumps(ratified),
                                                    encoding="utf-8")
    inputs = tmp_path / "inputs.json"
    inputs.write_text(json.dumps([[1], [5]]), encoding="utf-8")
    return repo, scan, inputs


def test_merge_refuses_to_execute_repo_code_without_consent(tmp_path, capsys):
    from ambitgraph.cli import main
    repo, scan, inputs = _merge_repo(tmp_path)
    rc = main(["merge", "--scan", str(scan), "--cluster", "dup007",
               "--repo", str(repo), "--inputs", str(inputs)])
    out = capsys.readouterr().out
    assert rc == 2
    assert "execute" in out.lower() and "code" in out.lower()
    # nothing was run and nothing was written into the repo
    assert not (scan / "merge-dup007" / "change.patch").exists()
    assert not (repo / "pkg" / "ambit_shared_dup007.py").exists()


def test_merge_runs_with_explicit_execute_consent(tmp_path, capsys):
    from ambitgraph.cli import main
    repo, scan, inputs = _merge_repo(tmp_path)
    rc = main(["merge", "--scan", str(scan), "--cluster", "dup007",
               "--repo", str(repo), "--inputs", str(inputs), "--execute"])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert (scan / "merge-dup007" / "change.patch").exists()


def test_merge_refuses_an_unratified_cluster_without_demo(tmp_path, capsys):
    from ambitgraph.cli import main
    repo, scan, inputs = _merge_repo(tmp_path)
    (scan / "map" / "ratified_map.json").unlink()      # now unratified
    rc = main(["merge", "--scan", str(scan), "--cluster", "dup007",
               "--repo", str(repo), "--inputs", str(inputs), "--execute"])
    out = capsys.readouterr().out
    assert rc == 2
    assert "ratif" in out.lower()
    assert not (scan / "merge-dup007" / "change.patch").exists()
