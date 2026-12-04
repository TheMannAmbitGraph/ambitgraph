"""harvest.canon()'s depth-guess becomes EVIDENCE, not a guess.

The binding of a reported path to a manifest path has two halves:
VISIBILITY (per-unit `canon_binding` + the top-level `anchor_bindings`
stats) and the TREATMENT, which this module pins.  The shape: an anchor
that binds to a manifest path by nothing but a unique path-suffix match --
`price-sheet.jsp` -> `webapp/WEB-INF/kit/price-sheet.jsp`, a bare
basename crossing three directory levels on the strength of the manifest
happening, at that moment, to hold exactly one file with that name. Two
ways that is a guess and not a fact: it can already be bound to the WRONG
file (nothing says the agent meant the one survivor), and it flips to
unresolved the day a second same-named file appears anywhere in the tree.

The engine's never-guess law does not have an exception for "unique today".
The treatment here is the standard one this codebase applies everywhere else:
**promote what evidence can prove, refuse what it cannot, and name the
refusal.**  The evidence is already in the record -- the extract prompt
(`pending/extract.workflow.js`) requires every agent to return
`files_read: every listed file you actually read - all of them`, as ABSOLUTE
paths.  So when an agent drops the leading directory on a unit's `file` line
but lists the whole path in its own `files_read`, the record itself says
which manifest file that unit came from.  That is evidence.  A coincidence
of manifest shape is not.

Binding kinds:
  exact / case-insensitive-unique  -- never guesses
  suffix-corroborated              -- bound by THIS record's own
                                      files_read, which is a stated fact
  suffix-uncorroborated            -- a suffix candidate existed but no
                                      unique evidence backed it -> REFUSED
                                      (the path stays as reported), and the
                                      refusal is counted, never silent
  unresolved                       -- nothing matched at all

Evidence is RECORD-SCOPED on purpose: one agent's files_read never
corroborates another agent's unit.  Pooling it repo-wide would rebuild the
same coincidence-of-shape guess one level up.
"""
from ambitgraph.harvest import harvest_extract


def _rec(units, files_read=None, label="E0"):
    val = {"units": units}
    if files_read is not None:
        val["files_read"] = files_read
    return {"label": label, "value": val}


def _unit(file, anchor="hook"):
    return {"file": file, "anchor": anchor, "reuse_role": "unclear",
            "evidence": "x"}


# ===========================================================================
# 1. THE UNCORROBORATED SUFFIX -- the live shape
# ===========================================================================

def test_unique_suffix_with_no_record_evidence_is_refused_not_guessed():
    """The live shape: a bare basename a manifest-wide suffix match would
    bind silently. No files_read at all, so nothing in the record says this unit came from
    that manifest file -- only the manifest's current shape does. Refuse."""
    records = [_rec([_unit("price-sheet.jsp", "priceSheet")])]
    manifest = ["webapp/WEB-INF/kit/price-sheet.jsp"]
    out = harvest_extract(records, manifest)
    u = out["units"][0]
    assert u["file"] == "price-sheet.jsp"            # kept AS REPORTED
    assert u["canon_binding"] == {"kind": "suffix-uncorroborated",
                                  "depth_delta": 0}
    # and the manifest file it was NOT bound to stays honestly uncovered
    assert out["uncovered"] == ["webapp/WEB-INF/kit/price-sheet.jsp"]


def test_unique_suffix_corroborated_by_the_records_own_files_read_binds():
    """Same shape, but the agent's own files_read names the full path -- the
    record itself is the evidence, so the binding is a fact, not a guess."""
    records = [_rec([_unit("price-sheet.jsp", "priceSheet")],
                    files_read=["webapp/WEB-INF/kit/price-sheet.jsp"])]
    manifest = ["webapp/WEB-INF/kit/price-sheet.jsp"]
    out = harvest_extract(records, manifest)
    u = out["units"][0]
    assert u["file"] == "webapp/WEB-INF/kit/price-sheet.jsp"
    assert u["canon_binding"] == {"kind": "suffix-corroborated",
                                  "depth_delta": 3}
    assert out["uncovered"] == []


def test_evidence_is_matched_after_the_repo_root_is_stripped():
    """Agents are handed ABSOLUTE paths and return them in files_read, so the
    evidence pool must be built through the same root-stripping every other
    path goes through -- otherwise the corroboration tier is dead code on
    every real run."""
    records = [_rec([_unit("price-sheet.jsp", "priceSheet")],
                    files_read=["C:/repo/webapp/WEB-INF/kit/"
                                "price-sheet.jsp"])]
    out = harvest_extract(records,
                          ["webapp/WEB-INF/kit/price-sheet.jsp"],
                          repo_root="C:/repo")
    assert out["units"][0]["file"] == (
        "webapp/WEB-INF/kit/price-sheet.jsp")
    assert out["units"][0]["canon_binding"]["kind"] == "suffix-corroborated"


# ===========================================================================
# 2. EVIDENCE IS STRICTLY BETTER THAN THE GUESS -- it also resolves cases
#    the guess rule had to refuse
# ===========================================================================

def test_record_evidence_resolves_an_ambiguity_the_guess_rule_refused():
    """Two manifest files share a tail, so the manifest-wide suffix rule can
    only refuse (len != 1). The record says which ONE the agent actually
    read -- so evidence BINDS what the guess could not. This is the half of
    the treatment that gains coverage rather than costing it."""
    records = [_rec([_unit("util.py", "helper")],
                    files_read=["webapp/lib/util.py"])]
    manifest = ["webapp/lib/util.py", "sidecar/lib/util.py"]
    out = harvest_extract(records, manifest)
    u = out["units"][0]
    assert u["file"] == "webapp/lib/util.py"
    assert u["canon_binding"] == {"kind": "suffix-corroborated",
                                  "depth_delta": 2}


def test_evidence_naming_both_candidates_is_ambiguous_and_refuses():
    """The agent read BOTH same-tailed files in its batch, so its files_read
    cannot say which one this unit came from. Refuse -- evidence that does
    not discriminate is not evidence."""
    records = [_rec([_unit("util.py", "helper")],
                    files_read=["webapp/lib/util.py", "sidecar/lib/util.py"])]
    manifest = ["webapp/lib/util.py", "sidecar/lib/util.py"]
    out = harvest_extract(records, manifest)
    u = out["units"][0]
    assert u["file"] == "util.py"
    assert u["canon_binding"] == {"kind": "suffix-uncorroborated",
                                  "depth_delta": 0}


# ===========================================================================
# 3. THE SEAMS THAT MUST NOT LEAK -- each of these is a way the treatment
#    could be quietly re-loosened back into a guess
# ===========================================================================

def test_evidence_is_record_scoped_never_pooled_across_records():
    """One agent's files_read must never corroborate another agent's unit.
    A repo-wide evidence pool would just rebuild the coincidence-of-shape
    guess one level up, which is the guess this module refuses."""
    records = [
        _rec([], files_read=["webapp/lanes/word-count.jsp"], label="E0"),
        _rec([_unit("word-count.jsp", "countWords")], label="E1"),
    ]
    out = harvest_extract(records, ["webapp/lanes/word-count.jsp"])
    u = out["units"][0]
    assert u["file"] == "word-count.jsp"
    assert u["canon_binding"]["kind"] == "suffix-uncorroborated"


def test_evidence_requires_a_path_boundary_never_a_bare_string_tail():
    """`endswith` without the '/' boundary would make 'one.jsp' corroborate
    against 'x/notone.jsp'. The boundary is load-bearing."""
    records = [_rec([_unit("one.jsp", "h")],
                    files_read=["x/notone.jsp"])]
    out = harvest_extract(records, ["x/notone.jsp"])
    u = out["units"][0]
    assert u["file"] == "one.jsp"
    assert u["canon_binding"]["kind"] == "unresolved"   # no candidate at all


def test_evidence_must_itself_be_manifest_exact_never_a_guess_on_a_guess():
    """A files_read entry that is ITSELF prefix-dropped is not a manifest
    fact, so it cannot serve as evidence -- otherwise a guess would be
    laundered into evidence for a second guess."""
    records = [_rec([_unit("price-sheet.jsp", "h")],
                    files_read=["kit/price-sheet.jsp"])]   # also dropped
    out = harvest_extract(records,
                          ["webapp/WEB-INF/kit/price-sheet.jsp"])
    u = out["units"][0]
    assert u["file"] == "price-sheet.jsp"
    assert u["canon_binding"]["kind"] == "suffix-uncorroborated"


def test_files_read_coverage_is_never_credited_by_a_suffix_guess():
    """The SAME guess would also inflate the coverage number: a
    prefix-dropped files_read entry guess-bound to a manifest path would
    then be reported as covered -- a file counted read on nothing but
    manifest shape. One seam, both call sites: canon() does not guess, so
    coverage follows the same rule as the unit binding."""
    records = [_rec([], files_read=["price-sheet.jsp"])]
    manifest = ["webapp/WEB-INF/kit/price-sheet.jsp"]
    out = harvest_extract(records, manifest)
    assert out["covered"] == 0
    assert out["uncovered"] == manifest


def test_covered_never_counts_a_path_that_is_not_on_the_manifest():
    """`covered` is reported as a coverage COUNT against the manifest, so an
    off-manifest unit path must not swell it -- a covered count above the
    manifest's own file count cannot be read as coverage at all. Refusals
    keep off-manifest paths, so the same seam must not count them."""
    records = [_rec([_unit("src/app.py", "A"), _unit("nowhere/ghost.py", "B")],
                    files_read=["src/app.py"])]
    out = harvest_extract(records, ["src/app.py"])
    assert out["covered"] == 1                 # not 2 -- ghost.py is not in the manifest
    assert out["uncovered"] == []


# ===========================================================================
# 4. THE UNCHANGED TIERS -- a treatment that moved these would be a
#    regression, not a fix
# ===========================================================================

def test_exact_match_is_untouched_and_stays_lean():
    records = [_rec([_unit("src/app.py", "A")], files_read=["src/app.py"])]
    out = harvest_extract(records, ["src/app.py"])
    assert out["units"][0]["file"] == "src/app.py"
    assert "canon_binding" not in out["units"][0]


def test_case_insensitive_unique_is_untouched_and_needs_no_evidence():
    """Already a non-guess (a case-twin is refused; a lone case variant
    is the same file). It must not start demanding corroboration."""
    records = [_rec([_unit("SRC/UTIL.JS", "fmt")])]
    out = harvest_extract(records, ["src/util.js"])
    assert out["units"][0]["file"] == "src/util.js"
    assert out["units"][0]["canon_binding"] == {
        "kind": "case-insensitive-unique", "depth_delta": 0}


def test_nothing_matching_anywhere_is_still_plain_unresolved():
    records = [_rec([_unit("totally/absent.py", "h")])]
    out = harvest_extract(records, ["src/app.py"])
    u = out["units"][0]
    assert u["file"] == "totally/absent.py"
    assert u["canon_binding"] == {"kind": "unresolved", "depth_delta": 0}


# ===========================================================================
# 5. THE MEASURING INSTRUMENT -- the refusal must be COUNTED, because this
#    counter is what measures the corroboration rate on live agent output
#    on a real run.
# ===========================================================================

def test_anchor_bindings_stats_name_every_kind_including_the_refusal():
    records = [
        _rec([_unit("src/app.py", "A"),                      # exact
              _unit("SRC/UTIL.JS", "B"),                     # case-insensitive
              _unit("price-sheet.jsp", "C"),                  # corroborated
              _unit("word-count.jsp", "D"),              # uncorroborated
              _unit("totally/absent.py", "E")],              # unresolved
             files_read=["webapp/WEB-INF/kit/price-sheet.jsp"]),
    ]
    manifest = ["src/app.py", "src/util.js",
                "webapp/WEB-INF/kit/price-sheet.jsp",
                "webapp/lanes/word-count.jsp"]
    out = harvest_extract(records, manifest)
    assert out["anchor_bindings"] == {
        "exact": 1, "case_insensitive_unique": 1,
        "suffix_corroborated": 1, "suffix_uncorroborated": 1,
        "unresolved": 1}


def test_anchor_bindings_stats_present_and_zeroed_with_no_units():
    out = harvest_extract([], ["src/app.py"])
    assert out["anchor_bindings"] == {
        "exact": 0, "case_insensitive_unique": 0,
        "suffix_corroborated": 0, "suffix_uncorroborated": 0,
        "unresolved": 0}


# ===========================================================================
# 6. THE DRIFT GUARD -- tests/fixtures/map_run_layer2/results/extract.json is
#    a stored copy of this exact artifact, read by four ambit_map suites. A
#    hand-maintained fixture of a generated artifact drifts silently from the
#    writer that generates it (a renamed stats key goes unnoticed when nothing
#    asserts on it). Bind the two together so a schema change cannot land
#    with the fixture stale.
# ===========================================================================

def test_the_layer2_fixture_artifact_matches_what_the_engine_now_writes():
    import json
    from pathlib import Path
    fixture = (Path(__file__).resolve().parent / "fixtures" / "map_run_layer2"
               / "results" / "extract.json")
    stored = json.loads(fixture.read_text(encoding="utf-8"))
    live = harvest_extract([], [])
    assert set(stored["anchor_bindings"]) == set(live["anchor_bindings"])
    assert set(stored) >= set(live), (
        "the stored artifact is missing a top-level key the writer emits")


# ===========================================================================
# 7. CASE TWINS -- the corroboration tier must not reintroduce the very
#    class of guess it exists to delete.
# ===========================================================================

def test_evidence_never_binds_across_a_real_case_twin():
    """Evidence must never bind across a real case-twin.

    A corroboration match that folds case on BOTH sides while checking
    uniqueness only inside one record's small evidence set fails here. With real
    case-twins on the manifest -- which this module treats as genuinely
    different files, and which the case-insensitive tier above already
    refuses to choose between -- a record that happened to read only the
    capital-C twin would bind a lowercase report to it, AND label the result
    "suffix-corroborated", i.e. present a coincidence as proof. That is worse
    than the depth guess this module refuses: the same class of error, now
    wearing a label that claims evidence.

    Fail closed: with a case ambiguity on the manifest, only an
    EXACT-CASE evidence hit may bind; anything else is refused."""
    records = [_rec([_unit("card.jsp", "cardHook")],
                    files_read=["webapp/kit/Card.jsp"])]
    manifest = ["webapp/kit/Card.jsp", "webapp/kit/card.jsp"]
    out = harvest_extract(records, manifest)
    u = out["units"][0]
    assert u["file"] == "card.jsp"                     # never the wrong twin
    assert u["canon_binding"]["kind"] == "suffix-uncorroborated"
    # the real lowercase file is NOT falsely credited as covered
    assert "webapp/kit/card.jsp" in out["uncovered"]


def test_evidence_matching_the_reported_case_exactly_still_binds_past_twins():
    """The other half of the same law: an EXACT-CASE evidence hit is not a
    case guess at all, so a case twin elsewhere on the manifest must not
    block it."""
    records = [_rec([_unit("card.jsp", "cardHook")],
                    files_read=["webapp/kit/card.jsp"])]
    manifest = ["webapp/kit/Card.jsp", "webapp/kit/card.jsp"]
    out = harvest_extract(records, manifest)
    u = out["units"][0]
    assert u["file"] == "webapp/kit/card.jsp"
    assert u["canon_binding"]["kind"] == "suffix-corroborated"


def test_case_folded_evidence_still_binds_when_no_twin_exists():
    """With no case ambiguity on the manifest, a case-folded evidence hit is
    the same judgment the case-insensitive-unique tier already makes, and it
    must keep working -- a scanned tree may sit on a case-insensitive
    filesystem, where a spelling difference is not a different file."""
    records = [_rec([_unit("CARD.JSP", "cardHook")],
                    files_read=["webapp/kit/card.jsp"])]
    out = harvest_extract(records, ["webapp/kit/card.jsp"])
    u = out["units"][0]
    assert u["file"] == "webapp/kit/card.jsp"
    assert u["canon_binding"]["kind"] == "suffix-corroborated"


def test_one_real_unit_may_split_when_only_one_record_can_prove_it():
    """A resulting split anchor is accepted and pinned as the behavior,
    not treated as a defect to fix.

    Canonicalization is record-dependent, so two agents reporting the same
    prefix-dropped (file, hook) -- one whose files_read proves it, one whose
    does not -- do not dedup to a single anchor (a manifest-wide guess would
    canonicalize both the SAME way and merge them). Carrying one record's
    proof over to another record's identical raw report would assert that
    two agents meant the same file, which no record states, so it is
    refused. The cost is a visible, LABELLED extra entry -- never a silent
    merge on a guess. Pinned here so the split is stated behavior rather
    than a surprise."""
    records = [
        _rec([_unit("price-sheet.jsp", "priceSheet")],
             files_read=["webapp/WEB-INF/kit/price-sheet.jsp"],
             label="E0"),
        _rec([_unit("price-sheet.jsp", "priceSheet")], label="E1"),
    ]
    out = harvest_extract(records, ["webapp/WEB-INF/kit/price-sheet.jsp"])
    kinds = sorted(u.get("canon_binding", {}).get("kind", "exact")
                   for u in out["units"])
    assert len(out["units"]) == 2
    assert kinds == ["suffix-corroborated", "suffix-uncorroborated"]
    # the unmerged one is visibly unbound, never a silent duplicate
    assert out["anchor_bindings"]["suffix_uncorroborated"] == 1
