"""Pins for the documents layer's one entry point.

`_enumerated_paths` reads a run's `inventory.json`, takes `skipped_detail`
(a skip reason -> paths mapping) and flattens every bucket into one list;
`neighbourhood_docs` then names any doc-extension path in that list that
sits in a unit's own folder. Neither function filters by reason, so a file
the walk classified as `secret` is named exactly like a file it classified
as an ordinary skipped document.

These pins run a REAL scan of a fixture repository (`ambitgraph.inventory
.build_inventory`), never a hand-typed `skipped_detail`, so the `secret`
classification is the engine's own and not an assumption about it.
"""
import json

import ambitgraph.omniscient_next as payload
from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory
from ambitgraph.omniscient_next import build_data, render_screen


def _write_real_run(tmp_path, repo, files, cfg=None):
    """Builds a run directory from a real scan of `repo`.

    One manifest row per (uid, desc) pair in `files`, plus the scan's own
    `inventory.json` -- written exactly as `build_inventory` returns it,
    never retyped.

    @param tmp_path: the pytest tmp_path the run directory is written under
    @param repo: the fixture repository to scan (Path)
    @param files: (uid, desc) pairs; desc=None omits the "desc" key
    @param cfg: the ScanConfig to scan `repo` with (default: ScanConfig())
    @return: the run directory and the inventory the scan produced (tuple)
    """
    run = tmp_path / "run-20261007T000000Z"
    (run / "results").mkdir(parents=True)
    rows = []
    for uid, desc in files:
        row = {"uid": uid, "lines": 7, "lang": "", "symbols": []}
        if desc is not None:
            row["desc"] = desc
        rows.append(row)
    (run / "results" / "symbols.json").write_text(
        json.dumps({"files": rows}), encoding="utf-8")
    (run / "results" / "edges.json").write_text(json.dumps(
        {"engine": "test", "includes": [], "calls": [], "inbound": {}}),
        encoding="utf-8")
    inv = build_inventory(repo, cfg or ScanConfig())
    (run / "inventory.json").write_text(json.dumps(inv), encoding="utf-8")
    return run, inv


def test_a_secret_bucket_file_is_never_named_on_the_page_or_in_the_export(tmp_path):
    """A credentials file beside an indexed unit must reach neither the
    normal payload/page nor the export build, though an ordinary document
    the walk skips for its extension still gets named for that same unit --
    proving the documents layer is alive, so the absence is not vacuous."""
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "thing.py").write_text(
        "def f():\n    return 1\n", encoding="utf-8")
    (repo / "pkg" / "credentials.txt").write_text(
        "API_KEY=sk-live-not-a-real-key\n", encoding="utf-8")
    (repo / "pkg" / "NOTES.md").write_text(
        "Notes about pkg.\n", encoding="utf-8")

    run, inv = _write_real_run(tmp_path, repo, files=[("pkg/thing.py", "x")])

    # PREMISE: the real walk put the secret file in the secret bucket --
    # without this, a scan that never saw the file would pass the rest of
    # this test while proving nothing
    assert "pkg/credentials.txt" in inv["skipped_detail"]["secret"]

    data = build_data(str(run))
    export_data = build_data(str(run), as_export=True)
    page = render_screen(str(run))
    export_page = render_screen(str(run), as_export=True)

    # POSITIVE COMPANION, asserted BEFORE the absences so a red on them
    # still proves the documents layer is alive: an ordinary doc the walk
    # skips for its extension is named for the unit in its folder
    assert "pkg/NOTES.md" in inv["skipped_detail"]["extension"]
    docs_by_uid = {n["id"]: n["ex"]["docs"] for n in data["nodes"]}
    assert "pkg/NOTES.md" in docs_by_uid["pkg/thing.py"]

    assert "credentials.txt" not in json.dumps(data)
    assert "credentials.txt" not in json.dumps(export_data)
    assert "credentials.txt" not in page
    assert "credentials.txt" not in export_page


def test_a_doc_skipped_as_not_included_still_reaches_its_unit(tmp_path):
    """The second reason a legitimate document is skipped: `not_included`
    fires only once `include_globs` scopes the scan to a subset, and a doc
    outside that subset must still be named for its unit, the same as one
    skipped for its extension."""
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "thing.py").write_text(
        "def f():\n    return 1\n", encoding="utf-8")
    (repo / "pkg" / "OTHER.rst").write_text(
        "Other notes about pkg.\n", encoding="utf-8")
    cfg = ScanConfig()
    cfg.include_globs = ["pkg/thing.py"]

    run, inv = _write_real_run(
        tmp_path, repo, files=[("pkg/thing.py", "x")], cfg=cfg)
    assert "pkg/OTHER.rst" in inv["skipped_detail"]["not_included"]

    data = build_data(str(run))
    docs_by_uid = {n["id"]: n["ex"]["docs"] for n in data["nodes"]}
    assert "pkg/OTHER.rst" in docs_by_uid["pkg/thing.py"]


def test_every_skip_reason_the_walk_can_produce_is_allowed_or_refused_exactly_once():
    """Exhaustiveness: the allow-list and the refuse-list partition every
    skip reason `inventory.py`'s walk can assign, disjoint and covering.

    `ENUMERATED_SKIP_REASONS_ALLOWED`/`ENUMERATED_SKIP_REASONS_REFUSED` do
    not exist yet on the payload module, so this reads them through the
    module object rather than importing the names directly -- the test
    still collects today and fails inside its own body.
    """
    import ambitgraph.inventory as inventory

    # every reason the walk can assign into skipped_detail, read from
    # inventory.py's own declared bound specs rather than retyped here
    all_reasons = {category for _, category, *_rest in inventory._BOUND_SPECS}

    allowed = payload.ENUMERATED_SKIP_REASONS_ALLOWED
    refused = payload.ENUMERATED_SKIP_REASONS_REFUSED

    assert allowed & refused == set()
    assert allowed | refused == all_reasons
