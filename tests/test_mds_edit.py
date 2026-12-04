"""Library MDs
open, get edited in the Cockpit, and the IDE chat fetches the edits.

The mechanism: EXPORT-BUNDLE. Edits live per-viewer in browser storage; an export downloads
ONE mds-edits.json bundle (new text + the sha1 of the base it was edited
from); the documented "go get those files" flow is `ambit mds apply`, which
validates every target against the recomputed asset allowlist and writes
versioned backups + unified diffs BEFORE applying. The Cockpit itself still
changes nothing — the trust banner stays literally true.

The CONTROL edge is enforced at apply time from the RECOMPUTED asset list,
never from the bundle: budget.json (manager-set, holder-immutable) is
refused no matter what the bundle claims. Unknown paths are refused — the
bundle can never write outside the allowlist. A drifted base (file changed
since the edit was made) is refused rather than silently clobbered.
"""
import hashlib
import json
from pathlib import Path

import pytest

import jsexec
from ambitgraph.cli import _library_assets, main
from ambitgraph.shell import build_shell

from test_shell import run_fixture


def sha1_of(p: Path) -> str:
    return hashlib.sha1(p.read_bytes()).hexdigest()


def runs_fixture(tmp_path):
    """A runs dir + a fake engine repo root with editable canon files."""
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    (runs_dir / "budget.json").write_text(
        json.dumps({"developer": "Keeper", "monthly_budget_usd": 500}),
        encoding="utf-8", newline="\n")
    repo_root = tmp_path / "engine"
    repo_root.mkdir()
    (repo_root / "AGENTS.md").write_text(
        "# canon\n\nTDD always.\n", encoding="utf-8", newline="\n")
    (repo_root / "README.md").write_text(
        "# manual\n\nHow to run the scan.\n", encoding="utf-8", newline="\n")
    run_dir = runs_dir / "run-a"
    run_dir.mkdir()
    (run_dir / "scan.json").write_text(
        json.dumps({"config": {"vocabulary": {"tiles": "x"}}}),
        encoding="utf-8", newline="\n")
    runs = [{"name": "run-a",
             "scan_meta": {"config": {"vocabulary": {"tiles": "x"}}}}]
    return runs_dir, repo_root, runs


def assets_of(tmp_path):
    runs_dir, repo_root, runs = runs_fixture(tmp_path)
    return runs_dir, repo_root, \
        {a["name"]: a for a in _library_assets(runs_dir, runs,
                                               repo_root=repo_root)}


def bundle_edit(path, base_sha1, text, name="edit"):
    return {"kind": "ambit-mds-edits", "version": 1,
            "edits": [{"name": name, "path": str(path),
                       "base_sha1": base_sha1, "text": text}]}


def write_bundle(tmp_path, data):
    p = tmp_path / "mds-edits.json"
    p.write_text(json.dumps(data), encoding="utf-8", newline="\n")
    return p


def apply_args(tmp_path, bundle_p, repo_root):
    return ["mds", "apply", str(bundle_p),
            "--runs", str(tmp_path / "runs"),
            "--repo-root", str(repo_root)]


# --- the data layer: assets carry text, fingerprint, editability ------------

def test_assets_carry_text_sha1_and_editability(tmp_path):
    _runs_dir, repo_root, assets = assets_of(tmp_path)
    agents = assets["AGENTS.md"]
    assert agents["text"] == "# canon\n\nTDD always.\n"
    assert agents["sha1"] == sha1_of(repo_root / "AGENTS.md")
    assert agents["editable"] is True
    # budget.json: holder-immutable — readable, never editable
    budget = assets["budget.json"]
    assert budget["editable"] is False
    assert budget["text"]                       # open/read still works
    # structured scan config: readable, not free-text editable (an edit
    # would break the scan; recorded executor's resolution)
    vocab = assets["run-a vocabulary"]
    assert vocab["editable"] is False
    assert "vocabulary" in vocab["text"]


# --- the page: data island + edit/export mechanics ---------------------------

def island_of(html):
    start = html.index('id="cp-mds-data"')
    start = html.index(">", start) + 1
    return json.loads(html[start:html.index("</script>", start)])


def test_shell_embeds_the_mds_data_island(tmp_path):
    _runs_dir, _repo_root, assets = assets_of(tmp_path)
    html = build_shell([run_fixture()], None, [], list(assets.values()))
    data = island_of(html)
    assert data["AGENTS.md"]["text"] == "# canon\n\nTDD always.\n"
    assert data["AGENTS.md"]["editable"] is True
    assert data["AGENTS.md"]["sha1"]
    assert data["budget.json"]["editable"] is False


def test_island_escapes_script_closers(tmp_path):
    _runs_dir, _repo_root, assets = assets_of(tmp_path)
    a = assets["AGENTS.md"]
    a["text"] = "danger </script><script>alert(1)</script> inline"
    html = build_shell([run_fixture()], None, [], [a])
    # NO raw '<' survives in the island — neither a closer nor an opener
    start = html.index('id="cp-mds-data"')
    body = html[start + len('id="cp-mds-data">'):
                html.index("</script>", start)]
    assert "<" not in body
    assert island_of(html)["AGENTS.md"]["text"].count("</script>") == 2


def test_page_carries_the_edit_and_export_mechanics(tmp_path):
    _runs_dir, _repo_root, assets = assets_of(tmp_path)
    html = build_shell([run_fixture()], None, [], list(assets.values()))
    for fn in ("function cpMdsData(", "function cpMdsEdits(",
               "function cpMdsSaveEdit(", "function cpMdsRevert(",
               "function cpMdsExportBundle("):
        assert fn in html, fn
    assert "'mds-edits.json'" in html
    assert "ambit-mds-edits" in html
    # a locked/non-editable asset can never be saved into the edit store
    assert "editable" in html


def test_cockpit_repo_root_flag_points_the_island_at_the_copy(tmp_path,
                                                              capsys):
    # a live probe (and any sandboxed run) must be able to build a
    # cockpit whose Library island points at a COPY of the canon files —
    # otherwise an exported bundle can only ever target the live engine
    # checkout
    runs_dir, repo_root, runs = runs_fixture(tmp_path)
    (runs_dir / "run-a" / "map").mkdir(parents=True)
    (runs_dir / "run-a" / "map" / "draft_map.json").write_text(
        json.dumps({"repo": "C:/x", "engine": "t", "units": [],
                    "families": [], "stats": {}}),
        encoding="utf-8", newline="\n")
    rc = main(["cockpit", "--runs", str(runs_dir),
               "--repo-root", str(repo_root)])
    assert rc == 0, capsys.readouterr().out
    island = island_of((runs_dir / "cockpit.html")
                       .read_text(encoding="utf-8"))
    assert island["AGENTS.md"]["path"] == str(repo_root / "AGENTS.md")
    assert island["AGENTS.md"]["text"] == "# canon\n\nTDD always.\n"


MDS_HARNESS = """
var store = {};
function cpStore(k, v) {
  if (arguments.length > 1) { store[k] = v; return v; }
  return store.hasOwnProperty(k) ? store[k] : undefined;
}
var document = { getElementById: function (id) {
  return { textContent: JSON.stringify(PAYLOAD.island) }; } };
var MDS_DATA = null;
%s
console.log(JSON.stringify({
  lockedSave: cpMdsSaveEdit('budget.json', 'hacked'),
  okSave: cpMdsSaveEdit('AGENTS.md', 'new text'),
  edits: cpMdsEdits()
}));
"""


@pytest.mark.skipif(not jsexec.NODE, reason="node not available")
def test_save_edit_executed_enforces_the_control_edge(tmp_path):
    # execute the REAL cpMdsSaveEdit against the REAL island data — the
    # risk: string-presence checks would stay
    # green with this guard inverted
    _runs_dir, _repo_root, assets = assets_of(tmp_path)
    html = build_shell([run_fixture()], None, [], list(assets.values()))
    island = island_of(html)
    fns = "\n".join(jsexec.extract_fn(html, n)
                    for n in ("cpMdsData", "cpMdsEdits", "cpMdsSaveEdit"))
    out = jsexec.node_eval(MDS_HARNESS % fns, {"island": island})
    assert out["lockedSave"] is False           # the control edge holds
    assert out["okSave"] is True
    edits = out["edits"]
    assert "budget.json" not in edits           # never entered the store
    assert edits["AGENTS.md"]["text"] == "new text"
    assert edits["AGENTS.md"]["base_sha1"] == island["AGENTS.md"]["sha1"]


# --- the apply CLI: the "go get those files" flow ----------------------------

def test_apply_writes_backup_diff_and_new_text(tmp_path, capsys):
    runs_dir, repo_root, runs = runs_fixture(tmp_path)
    target = repo_root / "AGENTS.md"
    base = sha1_of(target)
    bundle = write_bundle(tmp_path, bundle_edit(
        target, base, "# canon\n\nTDD always.\n\nNew law.\n"))
    rc = main(apply_args(tmp_path, bundle, repo_root))
    assert rc == 0, capsys.readouterr().out
    assert target.read_text(encoding="utf-8") \
        == "# canon\n\nTDD always.\n\nNew law.\n"
    versions = list((runs_dir / "mds-versions").iterdir())
    assert len(versions) == 1
    vdir = versions[0]
    assert (vdir / "AGENTS.md").read_text(encoding="utf-8") \
        == "# canon\n\nTDD always.\n"              # the backup = the base
    diff = (vdir / "AGENTS.md.diff").read_text(encoding="utf-8")
    assert "+New law." in diff
    out = capsys.readouterr().out
    assert "applied" in out


def test_apply_refuses_the_locked_asset(tmp_path, capsys):
    runs_dir, repo_root, runs = runs_fixture(tmp_path)
    target = runs_dir / "budget.json"
    bundle = write_bundle(tmp_path, bundle_edit(
        target, sha1_of(target), '{"monthly_budget_usd": 999999}'))
    rc = main(apply_args(tmp_path, bundle, repo_root))
    assert rc == 2
    assert "immutable" in capsys.readouterr().out.lower()
    assert "999999" not in target.read_text(encoding="utf-8")


def test_apply_refuses_paths_outside_the_allowlist(tmp_path, capsys):
    _runs_dir, repo_root, runs = runs_fixture(tmp_path)
    evil = tmp_path / "evil.md"
    evil.write_text("x\n", encoding="utf-8")
    bundle = write_bundle(tmp_path, bundle_edit(evil, sha1_of(evil), "pwn\n"))
    rc = main(apply_args(tmp_path, bundle, repo_root))
    assert rc == 2
    assert "not a known" in capsys.readouterr().out.lower()
    assert evil.read_text(encoding="utf-8") == "x\n"


def test_apply_refuses_a_drifted_base(tmp_path, capsys):
    _runs_dir, repo_root, runs = runs_fixture(tmp_path)
    target = repo_root / "AGENTS.md"
    stale = sha1_of(target)
    bundle = write_bundle(tmp_path, bundle_edit(target, stale, "edited\n"))
    target.write_text("# canon\n\nchanged meanwhile\n", encoding="utf-8",
                      newline="\n")
    rc = main(apply_args(tmp_path, bundle, repo_root))
    assert rc == 2
    assert "changed since" in capsys.readouterr().out.lower()
    assert "edited" not in target.read_text(encoding="utf-8")


def test_apply_preserves_crlf_line_endings(tmp_path):
    runs_dir, repo_root, runs = runs_fixture(tmp_path)
    target = repo_root / "AGENTS.md"
    target.write_bytes(b"# canon\r\n\r\nTDD always.\r\n")
    bundle = write_bundle(tmp_path, bundle_edit(
        target, sha1_of(target), "# canon\n\nTDD always.\n\nNew law.\n"))
    assert main(apply_args(tmp_path, bundle, repo_root)) == 0
    assert target.read_bytes() \
        == b"# canon\r\n\r\nTDD always.\r\n\r\nNew law.\r\n"


def test_apply_skips_unchanged_text(tmp_path, capsys):
    runs_dir, repo_root, runs = runs_fixture(tmp_path)
    target = repo_root / "AGENTS.md"
    bundle = write_bundle(tmp_path, bundle_edit(
        target, sha1_of(target), target.read_text(encoding="utf-8")))
    assert main(apply_args(tmp_path, bundle, repo_root)) == 0
    assert "unchanged" in capsys.readouterr().out.lower()
    assert not (runs_dir / "mds-versions").exists()


def test_apply_mixed_applies_good_and_reports_refused(tmp_path, capsys):
    runs_dir, repo_root, runs = runs_fixture(tmp_path)
    agents = repo_root / "AGENTS.md"
    budget = runs_dir / "budget.json"
    data = {"kind": "ambit-mds-edits", "version": 1, "edits": [
        {"name": "AGENTS.md", "path": str(agents),
         "base_sha1": sha1_of(agents), "text": "# canon\n\nok\n"},
        {"name": "budget.json", "path": str(budget),
         "base_sha1": sha1_of(budget), "text": "{}"},
    ]}
    rc = main(apply_args(tmp_path, write_bundle(tmp_path, data), repo_root))
    assert rc == 2                                    # refusals are loud
    assert agents.read_text(encoding="utf-8") == "# canon\n\nok\n"
    out = capsys.readouterr().out
    assert "applied" in out and "refused" in out


def test_apply_missing_or_malformed_bundle_is_loud(tmp_path, capsys):
    _runs_dir, repo_root, runs = runs_fixture(tmp_path)
    assert main(apply_args(tmp_path, tmp_path / "nope.json",
                           repo_root)) == 2
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert main(apply_args(tmp_path, bad, repo_root)) == 2
    notjson = write_bundle(tmp_path, {"kind": "something-else", "edits": []})
    assert main(apply_args(tmp_path, notjson, repo_root)) == 2
