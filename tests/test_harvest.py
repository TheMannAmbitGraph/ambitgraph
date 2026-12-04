import json

from ambitgraph.harvest import (
    harvest_cluster, harvest_extract, harvest_ownership, harvest_roles,
    harvest_suggest, harvest_vocab, read_journal, union_families,
)


def jl(tmp_path, records):
    p = tmp_path / "journal.jsonl"
    lines = ["not json at all", '{"type":"progress","x":1}']
    lines += [json.dumps(r) for r in records]
    p.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    return p


def test_read_journal_filters_and_parses(tmp_path):
    p = jl(tmp_path, [
        {"type": "result", "label": "E0", "result": {"units": []}},
        {"type": "result", "label": "E1", "result": json.dumps({"units": [1]})},
    ])
    recs = read_journal(p)
    assert len(recs) == 2
    assert recs[0]["label"] == "E0"
    assert recs[1]["value"] == {"units": [1]}


def test_harvest_extract_dedup_and_coverage():
    # agents are given ABSOLUTE paths, so they report absolute paths back;
    # harvest must canonicalize everything to manifest-relative spelling
    records = [
        {"label": "E0", "value": {
            "units": [
                {"file": "C:/repo/src/app.py", "anchor": "BaseWidget",
                 "reuse_role": "structure_owner", "evidence": "subclassed"},
                {"file": "src/app.py", "anchor": "BaseWidget",   # dup, relative
                 "reuse_role": "unclear", "evidence": "dup"},
            ],
            "files_read": ["C:\\repo\\src\\app.py"]}},
        {"label": "E1", "value": {
            "units": [{"file": "SRC/util.js", "anchor": "fmt",
                       "reuse_role": "filler", "evidence": "helper"}],
            "files_read": ["src/util.js"]}},
        {"label": "E2", "value": None},                          # failed agent
    ]
    manifest = ["src/app.py", "src/util.js", "sql/001-init.sql"]
    out = harvest_extract(records, manifest, repo_root="C:/repo")
    anchors = [u["anchor"] for u in out["units"]]
    assert anchors == ["src/app.py::BaseWidget", "src/util.js::fmt"]
    assert out["units"][0]["file"] == "src/app.py"               # root stripped
    assert out["units"][0]["role0"] == "structure_owner"         # first wins
    assert out["uncovered"] == ["sql/001-init.sql"]


# ===========================================================================
# harvest.py's canon() binds a bare-filename anchor to a manifest path only
# on evidence. A unique manifest suffix match alone is a DEPTH GUESS that
# would bind anchors silently, with no signal anything was guessed; so a
# prefix-dropped report binds only when THIS record's own files_read proves
# which file it came from, and is otherwise refused as
# "suffix-uncorroborated". Every binding is visible: the per-unit
# canon_binding and the anchor_bindings stats below. The treatment is pinned
# in full in tests/test_harvest_anchor_evidence.py.
# ===========================================================================

def test_canon_binding_marks_an_evidence_backed_suffix_with_its_depth():
    records = [{"label": "E0", "value": {
        "units": [{"file": "door-check.jsp", "anchor": "doCheck",
                   "reuse_role": "unclear", "evidence": "bare filename report"}],
        "files_read": ["webapp/WEB-INF/common/door-check.jsp"]}}]
    manifest = ["webapp/WEB-INF/common/door-check.jsp"]
    out = harvest_extract(records, manifest)
    u = out["units"][0]
    # canonicalized to the one real manifest path (unchanged from before)
    assert u["file"] == "webapp/WEB-INF/common/door-check.jsp"
    # the binding names how it won, and across how much depth
    assert u["canon_binding"] == {"kind": "suffix-corroborated",
                                  "depth_delta": 3}


def test_canon_binding_refuses_the_same_shape_with_no_record_evidence():
    """The identical record WITHOUT files_read is refused and counted,
    never bound silently by depth guess."""
    records = [{"label": "E0", "value": {"units": [
        {"file": "door-check.jsp", "anchor": "doCheck",
         "reuse_role": "unclear", "evidence": "bare filename report"}]}}]
    out = harvest_extract(records,
                          ["webapp/WEB-INF/common/door-check.jsp"])
    u = out["units"][0]
    assert u["file"] == "door-check.jsp"           # kept as reported
    assert u["canon_binding"] == {"kind": "suffix-uncorroborated",
                                  "depth_delta": 0}


def test_canon_binding_silent_for_an_exact_manifest_match():
    records = [{"label": "E0", "value": {"units": [
        {"file": "src/app.py", "anchor": "BaseWidget",
         "reuse_role": "structure_owner", "evidence": "exact"}]}}]
    manifest = ["src/app.py"]
    out = harvest_extract(records, manifest)
    u = out["units"][0]
    assert u["file"] == "src/app.py"
    # the ordinary case stays lean: no provenance noise for an exact hit
    assert "canon_binding" not in u


def test_canon_binding_ambiguous_suffix_still_refuses_unchanged():
    """Two manifest files share a tail (the census's own dup127 example
    shape: webapp/lib/util.py vs archive/lib/util.py) -- canon() must
    still refuse to guess between them (len(suffix) == 2), exactly as
    before. It now also says the file is unresolved rather than staying
    silent about the ambiguity."""
    records = [{"label": "E0", "value": {"units": [
        {"file": "util.py", "anchor": "helper", "reuse_role": "unclear",
         "evidence": "ambiguous bare filename"}]}}]
    manifest = ["webapp/lib/util.py", "archive/lib/util.py"]
    out = harvest_extract(records, manifest)
    u = out["units"][0]
    assert u["file"] == "util.py"                  # unchanged: never guessed
    # The refusal is named for what it is -- a suffix candidate existed and
    # nothing corroborated it -- rather than folded in with "nothing matched
    # anywhere".
    assert u["canon_binding"] == {"kind": "suffix-uncorroborated",
                                  "depth_delta": 0}


# ===========================================================================
# canon_binding is recorded per-unit, and the stats block below is its
# consumer. The extract artifact (results/
# extract.json under a scan dir, written verbatim from this return value
# by cli.py's `ambit harvest --stage extract`) gains a stats block
# counting how many anchors were bound by guess vs. exact match, so the
# guess-rate is visible to a maintainer reading the artifact directly
# instead of staying recorded-but-invisible. The customer export
# (codelib.py) is untouched: UNIT_KEY_ORDER already whitelists exported
# per-unit keys and this is a top-level artifact key, not a unit key.
# ===========================================================================

def test_anchor_bindings_stats_counts_non_exact_bindings():
    records = [{"label": "E0", "value": {
        "units": [
            {"file": "src/app.py", "anchor": "BaseWidget",
             "reuse_role": "structure_owner", "evidence": "exact"},
            {"file": "door-check.jsp", "anchor": "doCheck",
             "reuse_role": "unclear", "evidence": "bare filename report"},
            {"file": "util.py", "anchor": "helper", "reuse_role": "unclear",
             "evidence": "ambiguous bare filename"},
        ],
        # The middle unit is a prefix-dropped report that still binds -- on
        # this record's own evidence, counted as suffix_corroborated rather
        # than unique_suffix.
        "files_read": ["webapp/WEB-INF/common/door-check.jsp"]}}]
    manifest = ["src/app.py",
                "webapp/WEB-INF/common/door-check.jsp",
                "webapp/lib/util.py", "archive/lib/util.py"]
    out = harvest_extract(records, manifest)
    assert out["anchor_bindings"] == {
        "exact": 1, "case_insensitive_unique": 0,
        "suffix_corroborated": 1, "suffix_uncorroborated": 1,
        "unresolved": 0}


def test_anchor_bindings_stats_present_and_zeroed_with_no_units():
    out = harvest_extract([], ["src/app.py"])
    assert out["anchor_bindings"] == {
        "exact": 0, "case_insensitive_unique": 0,
        "suffix_corroborated": 0, "suffix_uncorroborated": 0,
        "unresolved": 0}


def test_union_families_exactly_once():
    shard_families = [
        {"id": "S0.F0", "name": "wrappers", "members": ["a", "b"]},
        {"id": "S0.F1", "name": "helpers", "members": ["c"]},
        {"id": "S1.F0", "name": "wrapper kind", "members": ["d", "e"]},
    ]
    groups = [{"name": "wrapper family", "ids": ["S0.F0", "S1.F0"]},
              {"name": "wrapper family dup", "ids": ["S1.F0"]}]   # id reused: ignored
    fams = union_families(shard_families, groups)
    by_name = {f["name"]: sorted(f["members"]) for f in fams}
    assert by_name["wrapper family"] == ["a", "b", "d", "e"]
    assert "wrapper family dup" not in by_name                    # emptied, dropped
    assert by_name["helpers (unmerged)"] == ["c"]
    all_members = sorted(m for f in fams for m in f["members"])
    assert all_members == ["a", "b", "c", "d", "e"]               # exactly once


def test_harvest_cluster_shard_echo_and_leftovers():
    records = [
        {"label": "F0", "value": {"shard": "S0", "families": [
            {"name": "wrappers", "members": ["a", "b"]}]}},
        {"label": "F1", "value": {"shard": "S1", "families": [
            {"name": "wrapper kind", "members": ["c"]}]}},
        {"label": "unify", "value": {"groups": [
            {"name": "wrappers", "ids": ["S0.F0", "S1.F0"]}]}},
    ]
    out = harvest_cluster(records, all_anchors=["a", "b", "c", "z"])
    by_name = {f["name"]: sorted(f["members"]) for f in out["families"]}
    assert by_name["wrappers"] == ["a", "b", "c"]
    assert by_name["unassigned"] == ["z"]                         # failed/missing shard units


def test_harvest_roles_with_fallback(units_fixture):
    families = [
        {"name": "widgets", "members": [units_fixture[0]["anchor"],
                                        units_fixture[1]["anchor"]]},
        {"name": "singletons", "members": [units_fixture[2]["anchor"],
                                           units_fixture[3]["anchor"]]},
    ]
    records = [{"label": "C0", "value": {"members": [
        {"anchor": units_fixture[0]["anchor"], "role": "structure_owner",
         "confidence": "high"},
        {"anchor": units_fixture[1]["anchor"], "role": "filler",
         "parent_anchor": units_fixture[0]["anchor"], "confidence": "high"},
    ]}}]
    out = harvest_roles(records, families, units_fixture)
    roles = out["roles"]
    assert roles[units_fixture[0]["anchor"]]["role"] == "structure_owner"
    assert roles[units_fixture[1]["anchor"]]["parent"] == units_fixture[0]["anchor"]
    assert roles[units_fixture[1]["anchor"]]["family"] == "widgets"
    # singletons fall back to the extraction-time role, low confidence
    assert roles[units_fixture[2]["anchor"]]["role"] == units_fixture[2]["role0"]
    assert roles[units_fixture[2]["anchor"]]["confidence"] == "low"


def test_harvest_vocab_validates_enum():
    records = [{"label": "V0", "value": {"assignments": [
        {"anchor": "a", "family": "widget", "confidence": "high"},
        {"anchor": "b", "family": "nonsense", "confidence": "low"},
    ]}}]
    out = harvest_vocab(records, all_anchors=["a", "b", "c"],
                        allowed=["widget", "table"])
    assert out["assignments"]["a"]["family"] == "widget"
    assert "b" in [x["anchor"] for x in out["invalid"]]
    assert sorted(out["missing"]) == ["b", "c"]


def test_harvest_ownership_validates_enum():
    records = [{"label": "O0", "value": {"assignments": [
        {"anchor": "a", "area": "platform", "confidence": "medium"}]}}]
    out = harvest_ownership(records, all_anchors=["a", "b"],
                            allowed=["platform"])
    assert out["assignments"]["a"]["area"] == "platform"
    assert out["missing"] == ["b"]


def test_harvest_suggest_validates_and_reports_missing():
    records = [
        {"label": "G0", "value": {"assessments": [
            {"anchor": "a", "ruling": "keep", "rationale": "matches b at a.py:3"},
            {"anchor": "a", "ruling": "wrong", "rationale": "retry dup"},  # first wins
            {"anchor": "b", "ruling": "defer", "rationale": "not the model's call"},
            {"anchor": "b", "ruling": "wrong", "rationale": ""},   # empty rationale
        ]}},
        {"label": "G1", "value": None},                            # failed agent
    ]
    out = harvest_suggest(records, queue_anchors=["a", "b", "c"])
    assert out["suggestions"]["a"] == {"ruling": "keep",
                                       "rationale": "matches b at a.py:3"}
    # 'defer' is left to the human, never a machine suggestion; an empty
    # rationale is invalid because every suggestion must carry its reason
    invalid = [x["anchor"] for x in out["invalid"]]
    assert invalid.count("b") == 2
    assert sorted(out["missing"]) == ["b", "c"]
