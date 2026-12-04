"""The scan is a resumable state machine over the --out directory:
deterministic stages run in-process; each LLM stage emits a workflow script
and waits until its results file appears (written by `ambit harvest`).
"""
import json
import re

from ambitgraph.config import ScanConfig
from ambitgraph.pipeline import advance

from conftest import write_json


def put_result(out, stage, data):
    return write_json(out / "results" / f"{stage}.json", data)


def cluster_result(units_fixture):
    a = [u["anchor"] for u in units_fixture]
    return {"families": [{"name": "widgets", "members": a[:2]},
                         {"name": "singletons", "members": a[2:]}]}


def roles_result(units_fixture):
    a = [u["anchor"] for u in units_fixture]
    return {"roles": {
        a[0]: {"role": "structure_owner", "parent": "", "confidence": "high",
               "family": "widgets"},
        a[1]: {"role": "filler", "parent": a[0], "confidence": "high",
               "family": "widgets"},
        a[2]: {"role": "unclear", "parent": "", "confidence": "low",
               "family": "singletons"},
        a[3]: {"role": "structure_owner", "parent": "", "confidence": "low",
               "family": "singletons"},
    }}


def suggest_result(units_fixture):
    a = [u["anchor"] for u in units_fixture]        # a[2], a[3] are the queue
    return {"suggestions": {
        a[2]: {"ruling": "keep", "rationale": "fmt is a tiny standalone helper."},
        a[3]: {"ruling": "keep", "rationale": "the table shape is defined here."},
    }, "missing": [], "invalid": []}


def test_fresh_scan_awaits_extract(mini_repo, no_git, tmp_path, cfg_plain):
    out = tmp_path / "scan"
    r = advance(mini_repo, cfg_plain, out)
    assert r["status"] == "awaiting" and r["stage"] == "extract"
    assert (out / "inventory.json").exists()
    assert (out / "scan.json").exists()
    assert (out / "pending" / "extract.workflow.js").exists()


def test_extract_done_awaits_cluster_with_artifact_derived_units(
        mini_repo, no_git, tmp_path, cfg_plain, units_fixture):
    out = tmp_path / "scan"
    advance(mini_repo, cfg_plain, out)
    put_result(out, "extract", {"units": units_fixture, "uncovered": []})
    r = advance(mini_repo, cfg_plain, out)
    assert r["status"] == "awaiting" and r["stage"] == "cluster"
    # never hand-typed: sidecar payloads come from the results
    # artifact, verbatim
    sidecars = sorted((out / "pending" / "data").glob("cluster-S*.json"))
    payload = [u for p in sidecars
               for u in json.loads(p.read_text(encoding="utf-8"))]
    assert [u["anchor"] for u in payload] == [u["anchor"] for u in units_fixture]


def test_full_walk_without_vocab_or_areas(
        mini_repo, no_git, tmp_path, cfg_plain, units_fixture):
    out = tmp_path / "scan"
    advance(mini_repo, cfg_plain, out)
    put_result(out, "extract", {"units": units_fixture, "uncovered": []})
    advance(mini_repo, cfg_plain, out)
    put_result(out, "cluster", cluster_result(units_fixture))
    r = advance(mini_repo, cfg_plain, out)
    assert r["status"] == "awaiting" and r["stage"] == "roles"
    put_result(out, "roles", roles_result(units_fixture))
    r = advance(mini_repo, cfg_plain, out)
    # the queue is non-empty -> the suggestion pass runs before the page ships,
    # and the draft map is already on disk (suggestions advise, they are not map)
    assert r["status"] == "awaiting" and r["stage"] == "suggest"
    assert not (out / "pending" / "vocab.workflow.js").exists()
    assert (out / "map" / "draft_map.json").exists()
    put_result(out, "suggest", suggest_result(units_fixture))
    r = advance(mini_repo, cfg_plain, out)
    assert r["status"] == "complete"                      # vocab+ownership skipped
    draft = json.loads((out / "map" / "draft_map.json").read_text(encoding="utf-8"))
    assert len(draft["units"]) == len(units_fixture)
    by_anchor = {u["anchor"]: u for u in draft["units"]}
    a0 = units_fixture[0]["anchor"]
    assert by_anchor[a0]["role"] == "structure_owner"
    assert by_anchor[a0]["family_structural"] == "widgets"
    assert draft["stats"]["units"] == 4
    assert draft["stats"]["families"] == 2
    # duplicate detection runs in-process the moment extract results exist
    assert (out / "results" / "duplication.json").exists()
    assert "duplication_rate" in draft["stats"]
    # no loose ratification.html — the Cockpit shell is the view
    assert not (out / "map" / "ratification.html").exists()
    assert "cockpit" in r["cockpit_hint"]


def test_vocab_stage_runs_when_declared(
        mini_repo, no_git, tmp_path, cfg_vocab, units_fixture):
    out = tmp_path / "scan"
    advance(mini_repo, cfg_vocab, out)
    put_result(out, "extract", {"units": units_fixture, "uncovered": []})
    advance(mini_repo, cfg_vocab, out)
    put_result(out, "cluster", cluster_result(units_fixture))
    advance(mini_repo, cfg_vocab, out)
    put_result(out, "roles", roles_result(units_fixture))
    r = advance(mini_repo, cfg_vocab, out)
    assert r["status"] == "awaiting" and r["stage"] == "vocab"
    assert (out / "pending" / "vocab.workflow.js").exists()
    a = [u["anchor"] for u in units_fixture]
    put_result(out, "vocab", {"assignments": {
        a[0]: {"family": "widget", "confidence": "high"},
        a[1]: {"family": "widget", "confidence": "high"},
        a[2]: {"family": "none", "confidence": "low"},
        a[3]: {"family": "table", "confidence": "high"},
    }, "missing": [], "invalid": []})
    r = advance(mini_repo, cfg_vocab, out)
    assert r["status"] == "awaiting" and r["stage"] == "suggest"
    put_result(out, "suggest", suggest_result(units_fixture))
    r = advance(mini_repo, cfg_vocab, out)
    assert r["status"] == "complete"
    draft = json.loads((out / "map" / "draft_map.json").read_text(encoding="utf-8"))
    by_anchor = {u["anchor"]: u for u in draft["units"]}
    assert by_anchor[a[0]]["family_declared"] == "widget"
    assert by_anchor[a[2]]["family_declared"] == "none"


def test_complete_scan_is_idempotent(
        mini_repo, no_git, tmp_path, cfg_plain, units_fixture):
    out = tmp_path / "scan"
    advance(mini_repo, cfg_plain, out)
    put_result(out, "extract", {"units": units_fixture, "uncovered": []})
    advance(mini_repo, cfg_plain, out)
    put_result(out, "cluster", cluster_result(units_fixture))
    advance(mini_repo, cfg_plain, out)
    put_result(out, "roles", roles_result(units_fixture))
    advance(mini_repo, cfg_plain, out)
    put_result(out, "suggest", suggest_result(units_fixture))
    assert advance(mini_repo, cfg_plain, out)["status"] == "complete"
    for p in (out / "pending").glob("*.workflow.js"):
        p.unlink()
    r = advance(mini_repo, cfg_plain, out)
    assert r["status"] == "complete"
    assert list((out / "pending").glob("*.workflow.js")) == []   # nothing re-emitted


def test_suggestions_reach_the_ratify_screen(
        mini_repo, no_git, tmp_path, cfg_plain, units_fixture):
    from ambitgraph.report import ratify_screen
    out = tmp_path / "scan"
    advance(mini_repo, cfg_plain, out)
    put_result(out, "extract", {"units": units_fixture, "uncovered": []})
    advance(mini_repo, cfg_plain, out)
    put_result(out, "cluster", cluster_result(units_fixture))
    advance(mini_repo, cfg_plain, out)
    put_result(out, "roles", roles_result(units_fixture))
    advance(mini_repo, cfg_plain, out)
    put_result(out, "suggest", suggest_result(units_fixture))
    advance(mini_repo, cfg_plain, out)
    draft = json.loads((out / "map" / "draft_map.json").read_text(
        encoding="utf-8"))
    dup = json.loads((out / "results" / "duplication.json").read_text(
        encoding="utf-8"))
    sug = json.loads((out / "results" / "suggest.json").read_text(
        encoding="utf-8"))
    html = ratify_screen(draft, dup, sug, slug="scan")
    assert "Ambit suggests" in html
    assert "tiny standalone helper" in html


def test_empty_queue_skips_suggest(
        mini_repo, no_git, tmp_path, cfg_plain, units_fixture):
    # nothing ambiguous -> no suggestion pass, no LLM spend, straight to page
    out = tmp_path / "scan"
    advance(mini_repo, cfg_plain, out)
    put_result(out, "extract", {"units": units_fixture, "uncovered": []})
    advance(mini_repo, cfg_plain, out)
    a = [u["anchor"] for u in units_fixture]
    put_result(out, "cluster", {"families": [{"name": "widgets", "members": a}]})
    advance(mini_repo, cfg_plain, out)
    put_result(out, "roles", {"roles": {x: {
        "role": "filler", "parent": "", "confidence": "high",
        "family": "widgets"} for x in a}})
    r = advance(mini_repo, cfg_plain, out)
    assert r["status"] == "complete"
    assert not (out / "pending" / "suggest.workflow.js").exists()


# ===========================================================================
# symbols.py is a deterministic, zero-LLM stage that runs immediately
# after inventory and before the first LLM gate, so results/symbols.json
# exists on a scan that never spends a token.
# ===========================================================================

def test_43_symbols_json_exists_after_awaiting_extract_no_llm_ran(
        mini_repo, no_git, tmp_path, cfg_plain):
    out = tmp_path / "scan"
    r = advance(mini_repo, cfg_plain, out)
    assert r["status"] == "awaiting" and r["stage"] == "extract"
    assert (out / "results" / "symbols.json").exists()
    sym_artifact = json.loads(
        (out / "results" / "symbols.json").read_text(encoding="utf-8"))
    assert sym_artifact["v"] == 1
    assert sym_artifact["totals"]["files"] == len(
        json.loads((out / "inventory.json").read_text(
            encoding="utf-8"))["manifest"])


def test_44_no_network_and_no_emit_write_script_in_the_symbols_stage(
        mini_repo, no_git, tmp_path, cfg_plain, monkeypatch):
    from ambitgraph import emit as emit_mod
    calls = []
    real_write_script = emit_mod.write_script

    def spy(path, script):
        calls.append(str(path))
        return real_write_script(path, script)

    monkeypatch.setattr(emit_mod, "write_script", spy)
    out = tmp_path / "scan"
    r = advance(mini_repo, cfg_plain, out)
    assert r["status"] == "awaiting" and r["stage"] == "extract"
    # symbols.json is already complete on disk -- the ONLY write_script
    # call recorded is for the extract stage itself, never "symbols"
    assert (out / "results" / "symbols.json").exists()
    assert len(calls) == 1
    assert "extract" in calls[0]
    assert all("symbols" not in c for c in calls)


def test_45_draft_map_files_pointer_count_matches_artifact_totals(
        mini_repo, no_git, tmp_path, cfg_plain, units_fixture):
    out = tmp_path / "scan"
    advance(mini_repo, cfg_plain, out)
    put_result(out, "extract", {"units": units_fixture, "uncovered": []})
    advance(mini_repo, cfg_plain, out)
    put_result(out, "cluster", cluster_result(units_fixture))
    advance(mini_repo, cfg_plain, out)
    put_result(out, "roles", roles_result(units_fixture))
    advance(mini_repo, cfg_plain, out)
    put_result(out, "suggest", suggest_result(units_fixture))
    advance(mini_repo, cfg_plain, out)
    draft = json.loads((out / "map" / "draft_map.json").read_text(
        encoding="utf-8"))
    sym_artifact = json.loads((out / "results" / "symbols.json").read_text(
        encoding="utf-8"))
    assert draft["files"]["count"] == sym_artifact["totals"]["files"]
    assert draft["files"]["artifact"] == "results/symbols.json"


# ===========================================================================
# The deterministic stop (cli.py::EXIT_AWAITING, cli.py::_cmd_scan): a
# `deterministic=True` advance() must stop right after the free plane
# (inventory.json + results/symbols.json + results/edges.json -- all
# written before the first LLM gate, $0.00) and report "deterministic"
# instead of ever emitting an "awaiting" workflow script. LLM_STAGES itself
# is the never-hand-typed source of "which stages were skipped".
# ===========================================================================

def test_deterministic_stops_after_the_free_plane(mini_repo, no_git, tmp_path,
                                                   cfg_plain):
    out = tmp_path / "scan"
    r = advance(mini_repo, cfg_plain, out, deterministic=True)
    assert r["status"] == "deterministic"
    assert (out / "inventory.json").exists()
    assert (out / "results" / "symbols.json").exists()
    assert (out / "results" / "edges.json").exists()
    assert not (out / "results" / "extract.json").exists()
    assert not (out / "pending" / "extract.workflow.js").exists()
    from ambitgraph.pipeline import LLM_STAGES
    assert r["skipped_stages"] == list(LLM_STAGES)


def test_deterministic_never_calls_emit(mini_repo, no_git, tmp_path,
                                        cfg_plain, monkeypatch):
    # a $0.00 claim only holds if nothing here can ever ask an LLM to run --
    # pin it structurally, not just by absence of a results file.
    from ambitgraph import emit as emit_mod
    calls = []
    monkeypatch.setattr(emit_mod, "write_script",
                        lambda *a, **k: calls.append(a) or a[0])
    out = tmp_path / "scan"
    r = advance(mini_repo, cfg_plain, out, deterministic=True)
    assert r["status"] == "deterministic"
    assert calls == []


# ===========================================================================
# The ingestion contract on map/draft_map.json -- the
# SCHEMA_VERSION/report_from_json idiom (ambit_map/dialects/contract.py)
# plus a REQUIRED producer record (as with ratify.py's `decided_by`, which
# names who decided and how), applied to the one artifact an outside
# assistant produces. Reached through the PRODUCTION path -- put_result()
# writes the exact results/extract.json shape a direct-results-door author
# would write, never a draft built by hand.
# ===========================================================================


def _walk_to_complete(repo, cfg, out, units_fixture):
    """The SAME six-call sequence test_full_walk_without_vocab_or_areas
    already drives, factored out so every test below reaches "complete"
    through the real state machine rather than re-typing the walk."""
    advance(repo, cfg, out)
    put_result(out, "extract", {"units": units_fixture, "uncovered": []})
    advance(repo, cfg, out)
    put_result(out, "cluster", cluster_result(units_fixture))
    advance(repo, cfg, out)
    put_result(out, "roles", roles_result(units_fixture))
    advance(repo, cfg, out)
    put_result(out, "suggest", suggest_result(units_fixture))
    return advance(repo, cfg, out)


def test_the_draft_carries_the_schema_version(
        mini_repo, no_git, tmp_path, cfg_plain, units_fixture):
    """Revert-red: delete the `"v": DRAFT_SCHEMA_VERSION` line from
    assemble() and this key goes missing."""
    out = tmp_path / "scan"
    r = _walk_to_complete(mini_repo, cfg_plain, out, units_fixture)
    assert r["status"] == "complete"
    draft = json.loads((out / "map" / "draft_map.json").read_text(encoding="utf-8"))
    from ambitgraph.pipeline import DRAFT_SCHEMA_VERSION
    assert draft["v"] == DRAFT_SCHEMA_VERSION == 1


def test_a_legacy_results_file_with_no_producer_header_omits_the_tool_key(
        mini_repo, no_git, tmp_path, cfg_plain, units_fixture):
    """THE SENTINEL COLLISION: a written
    "unrecorded" sentinel is a non-empty string indistinguishable, to a
    reader that only asks "is tool a non-empty string?", from a real tool
    literally NAMED "unrecorded" -- rendering would then show "Judged by
    Unrecorded" on every ordinary run of this pipeline that never named
    a producer. THE WRITER OMITS instead: a legacy results/extract.json
    (or one written by a caller that never named --producer) carries
    no "producer" key at all -- the draft's producer object must still
    exist (recorded_at/engine_fingerprint keep disclosing origin), but its
    "tool" key must be ABSENT, never crash and never invent a tool name.
    Revert-red: write any literal string under "tool" (even "unrecorded"),
    or let a missing "producer" key raise KeyError, and this fails."""
    out = tmp_path / "scan"
    r = _walk_to_complete(mini_repo, cfg_plain, out, units_fixture)
    assert r["status"] == "complete"
    draft = json.loads((out / "map" / "draft_map.json").read_text(encoding="utf-8"))
    assert "tool" not in draft["producer"]
    assert "recorded_at" in draft["producer"]


def test_a_named_producer_on_extract_json_is_carried_onto_the_draft(
        mini_repo, no_git, tmp_path, cfg_plain, units_fixture):
    """The production path `ambit harvest --producer` (or a
    direct-results-door author) would leave behind: a "producer" object
    with a "tool" string sitting on results/extract.json BEFORE assemble()
    ever runs. Revert-red: stop reading extract.json's own "producer" key
    in advance() and this reads back with "tool" absent instead."""
    out = tmp_path / "scan"
    advance(mini_repo, cfg_plain, out)
    put_result(out, "extract", {
        "units": units_fixture, "uncovered": [],
        "producer": {"tool": "a stranger assistant session"}})
    advance(mini_repo, cfg_plain, out)
    put_result(out, "cluster", cluster_result(units_fixture))
    advance(mini_repo, cfg_plain, out)
    put_result(out, "roles", roles_result(units_fixture))
    advance(mini_repo, cfg_plain, out)
    put_result(out, "suggest", suggest_result(units_fixture))
    r = advance(mini_repo, cfg_plain, out)
    assert r["status"] == "complete"
    draft = json.loads((out / "map" / "draft_map.json").read_text(encoding="utf-8"))
    assert draft["producer"]["tool"] == "a stranger assistant session"


def test_a_whitespace_only_producer_on_extract_json_reads_back_as_unnamed(
        mini_repo, no_git, tmp_path, cfg_plain, units_fixture):
    """THE WHITESPACE PRODUCER, at advance()'s own reading of extract.json
    (not just assemble()'s writing side, pinned separately above): a
    results/extract.json header naming "   " as the tool is exactly as
    unnamed as one naming nothing at all. Revert-red: drop the `.strip()`
    in advance()'s own producer_tool extraction and this starts carrying
    "tool": "   " onto the draft."""
    out = tmp_path / "scan"
    advance(mini_repo, cfg_plain, out)
    put_result(out, "extract", {
        "units": units_fixture, "uncovered": [],
        "producer": {"tool": "   "}})
    advance(mini_repo, cfg_plain, out)
    put_result(out, "cluster", cluster_result(units_fixture))
    advance(mini_repo, cfg_plain, out)
    put_result(out, "roles", roles_result(units_fixture))
    advance(mini_repo, cfg_plain, out)
    put_result(out, "suggest", suggest_result(units_fixture))
    r = advance(mini_repo, cfg_plain, out)
    assert r["status"] == "complete"
    draft = json.loads((out / "map" / "draft_map.json").read_text(encoding="utf-8"))
    assert "tool" not in draft["producer"]


def test_the_producers_config_hash_is_the_scans_own_hash(
        mini_repo, no_git, tmp_path, cfg_plain, units_fixture):
    """producer.config_hash is always the CURRENT scan's own hash (never
    read off the results file, never guessed) -- the cross-artifact
    binding check (ambit_map/load.py::load_run) needs a value to compare
    against on the LOADER side; this is where that value is minted.
    Revert-red: pass a hard-coded "" instead of symbols.config_hash(cfg)
    and this stops matching the independently-recomputed hash below."""
    from ambitgraph import symbols
    out = tmp_path / "scan"
    r = _walk_to_complete(mini_repo, cfg_plain, out, units_fixture)
    assert r["status"] == "complete"
    draft = json.loads((out / "map" / "draft_map.json").read_text(encoding="utf-8"))
    assert draft["producer"]["config_hash"] == symbols.config_hash(cfg_plain)


def test_the_producers_engine_fingerprint_mirrors_the_top_level_one(
        mini_repo, no_git, tmp_path, cfg_plain, units_fixture):
    """Carried once and absent-disclosed: producer.engine_fingerprint
    (and its _absent sibling) must never be a SECOND, independently-
    computed copy that could disagree with draft["engine_fingerprint"] --
    it is the identical value, carried once. Revert-red: recompute a
    fresh fingerprint for the producer object instead of reusing the one
    already on the draft, and a real filesystem race could make these two
    disagree; asserting plain equality here catches a deliberately-forked
    second computation as surely as a stale one."""
    out = tmp_path / "scan"
    r = _walk_to_complete(mini_repo, cfg_plain, out, units_fixture)
    assert r["status"] == "complete"
    draft = json.loads((out / "map" / "draft_map.json").read_text(encoding="utf-8"))
    assert draft["producer"].get("engine_fingerprint") == draft.get("engine_fingerprint")
    assert draft["producer"].get("engine_fingerprint_absent") == \
        draft.get("engine_fingerprint_absent")


def test_assemble_round_trips_v_and_producer_directly(units_fixture):
    """A direct, argument-level pin on assemble() itself:
    called with an explicit producer_tool and producer_config_hash, the
    returned dict carries both, plus the schema version, with no scan or
    disk involved. Revert-red: drop either kwarg from assemble()'s own
    signature and this call raises TypeError."""
    from ambitgraph.pipeline import assemble, DRAFT_SCHEMA_VERSION
    draft = assemble("repo", units_fixture, [], {}, None, None,
                     producer_tool="a named tool",
                     producer_config_hash="sha1:deadbeefcafe",
                     now="2026-08-30T00:00:00Z")
    assert draft["v"] == DRAFT_SCHEMA_VERSION
    assert draft["producer"]["tool"] == "a named tool"
    assert draft["producer"]["config_hash"] == "sha1:deadbeefcafe"
    assert draft["producer"]["recorded_at"] == "2026-08-30T00:00:00Z"


def test_assemble_with_no_producer_tool_omits_the_key(units_fixture):
    """THE SENTINEL COLLISION, at the direct assemble() level (the
    unit-level twin of test_a_legacy_results_file_with_no_producer_header_
    omits_the_tool_key above). Revert-red: write ANY literal string under
    "tool" when producer_tool is None (a sentinel of any spelling) and
    this fails -- the key must be absent, not merely non-guessed."""
    from ambitgraph.pipeline import assemble
    draft = assemble("repo", units_fixture, [], {}, None, None)
    assert "tool" not in draft["producer"]


def test_assemble_strips_a_whitespace_only_producer_tool_to_absent(units_fixture):
    """THE WHITESPACE PRODUCER: a producer_tool that
    is present but blank ("   ", a tab, ...) is not a NAME -- it is the
    same absence a caller who named nothing at all leaves. Revert-red:
    drop the `.strip()` before the truthiness check and this starts
    writing "tool": "   " (or whatever whitespace was passed) verbatim."""
    from ambitgraph.pipeline import assemble
    draft = assemble("repo", units_fixture, [], {}, None, None,
                     producer_tool="   \t  ")
    assert "tool" not in draft["producer"]


def test_assemble_strips_leading_and_trailing_whitespace_off_a_real_tool_name(units_fixture):
    """The mirror of the whitespace-absence pin above: a real name padded
    with incidental whitespace is still a real name, stored clean. Revert-
    red: store the unstripped string and this starts carrying the padding
    verbatim."""
    from ambitgraph.pipeline import assemble
    draft = assemble("repo", units_fixture, [], {}, None, None,
                     producer_tool="  a named tool  ")
    assert draft["producer"]["tool"] == "a named tool"


def test_assemble_omits_config_hash_key_when_none_is_given(units_fixture):
    """Absence is disclosed by OMITTING the key, never by writing "" --
    the same convention judged.py's cross-artifact gate reads (a present-but-
    empty string is treated identically to an absent key, but the key
    itself should never lie about being set). Revert-red: always write
    the "config_hash" key (even as "") and this assertion fails."""
    from ambitgraph.pipeline import assemble
    draft = assemble("repo", units_fixture, [], {}, None, None)
    assert "config_hash" not in draft["producer"]


def test_the_carried_coverage_block_is_built_only_when_an_artifact_is_written(
        tmp_path, monkeypatch, no_git):
    """Scan once so both deterministic artifacts exist, then scan the same
    output directory again and count how many times the carry-forward runs.

    Both artifacts are written once and never recomputed, so on every later
    call through this directory -- including each resume of a waiting LLM
    stage -- there is nothing for the carry-forward to be built FOR. Building
    it anyway spends a walk of the whole skip record on every resume, and
    makes a malformed inventory.json a failure of stages that never read it.
    """
    import ambitgraph.pipeline as pipeline_module
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "app.py").write_text("def main():\n    return 1\n",
                                 encoding="utf-8")
    out = tmp_path / "out"
    advance(repo, ScanConfig(), out)
    assert (out / "results" / "symbols.json").exists()
    assert (out / "results" / "edges.json").exists()

    calls = []
    real = pipeline_module.carried_coverage_bounds
    # pipeline imports the function by name, so the name it holds is what a
    # counting stand-in has to replace
    monkeypatch.setattr(
        pipeline_module, "carried_coverage_bounds",
        lambda inv: (calls.append(1), real(inv))[1])
    advance(repo, ScanConfig(), out)
    assert calls == []
