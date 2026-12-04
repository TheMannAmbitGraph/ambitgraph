"""Pins for the map's written per-file explanations.

Each test is named for the sentence it proves. Each imports the module under
test inside its own body, so a missing module fails the test at its import
line with a named reason rather than skipping it.

Two rules this file keeps, because breaking either makes a test that cannot
fail:

  1. NOTHING HERE SKIPS. A skipped test reads as "not failing" on a report and
     a missing feature reads as a pass. Every absent import is a failure with a
     named reason instead.

  2. EVERY ABSENCE CHECK CARRIES A PRESENCE WITNESS. A test that scans a
     population for a forbidden thing passes trivially when the population is
     empty, so each one first asserts that what it scans exists and is not
     empty, then asserts the forbidden thing is absent from it.

A BOUND IS NEVER RETYPED HERE. The excerpt's limits are the engine's own
preregistered `bounds` field, read from the capture artifact, because a number
copied beside a contract stops agreeing with it the day the contract moves.
The artifact's shape is the frozen engine seam's, sha256
2c77d7aa86b99b927834921f3eaa48c76fef40188f55028863596d4806c26685 -- the lane
assembles its task from run-local artifacts only and never reads the
repository being mapped.

The entry-point names below are the thinnest surface that can express the
behaviour; the shapes they carry are the contract, and the contract is what
these pins defend.
"""
import json
import pathlib

import pytest


CARD_MAX_CHARS = 120

REFUSAL_REASONS = frozenset((
    "unknown-name", "unknown-uid", "stale-sha1", "shape", "marked-token"))


def _explain():
    """The engine-side lane: task, harvest, check, cache."""
    try:
        from ambitgraph import explain_stage as explain
    except ImportError as exc:
        pytest.fail("the explain lane is not built yet: {0}".format(exc))
    return explain


def _assistant():
    """The conductor-side instruction set."""
    try:
        from ambit_map import assistant
    except ImportError as exc:
        pytest.fail("the instruction set is not built yet: {0}".format(exc))
    return assistant


class FakeGraph:
    """What the check verifies an answer against: the run's units, the symbols
    each one defines, and the targets its edges reach.

    Logic: `uids` is the MANIFEST's population, which is the only population
    the three answer buckets ever hold. `docs` is carried separately and
    deliberately -- the scan reads documents in the same walk, they are never
    manifest units, and a document reaching a bucket is a defect that a
    fixture holding no documents cannot catch.
    """

    def __init__(self, units=(), symbols=None, targets=None, sha1s=None,
                 docs=()):
        self.uids = frozenset(units)
        self.symbols = dict(symbols or {})
        self.targets = dict(targets or {})
        self.sha1s = dict(sha1s or {})
        self.docs = frozenset(docs)


def _graph():
    """Two units, and one document sitting beside them that must never reach
    an answer bucket."""
    return FakeGraph(
        units=("app/main.py", "app/db.py"),
        symbols={"app/main.py": ("run", "Config"), "app/db.py": ("connect",)},
        targets={"app/main.py": ("app/db.py",)},
        sha1s={"app/main.py": "a1b2c3d4e5f6", "app/db.py": "0f0f0f0f0f0f"},
        docs=("app/README.md",),
    )


def _capture(**over):
    """A text-capture artifact in the frozen engine seam's own shape.

    Logic: the defaults describe a healthy run -- one unit whose own leading
    words were found, one whose reader ran and matched nothing, one document
    read beside them, and the association between document and unit recorded.
    Each pin overrides only the field it is about, so a fixture never quietly
    carries the thing under test.

    @param over: top-level fields to replace (dict)
    @return: the artifact as the lane's loader receives it (dict)
    """
    artifact = {
        "v": 2,
        "bounds": {"lines": 200, "chars": 8000},
        "captures": {
            "app/main.py": {
                "sha1": "a1b2c3d4e5f6",
                "decode": "utf-8",
                "leading_words_state": "found",
                "leading_words": "starts the service and wires its config",
                "capped": False,
                "excerpt": "x = 1\n",
                "excerpt_bound_hit": None,
            },
            "app/db.py": {
                "sha1": "0f0f0f0f0f0f",
                "decode": "utf-8",
                "leading_words_state": "none",
                "capped": False,
                "excerpt": "y = 2\n",
                "excerpt_bound_hit": None,
            },
        },
        "docs": {
            "app/README.md": {
                "sha1": "0f1e2d3c4b5a",
                "decode": "utf-8",
                "leading_words_state": "unread",
                "excerpt": "The service, and how to run it.\n",
                "excerpt_bound_hit": None,
            },
        },
        "beside_docs": {
            "app/main.py": [{"doc": "app/README.md", "why": "same-folder"}],
        },
    }
    artifact.update(over)
    return artifact


def _write_run(tmp_path, capture=None, repository="/repo"):
    """Write a run directory holding only the artifacts the builder may read.

    Logic: the capture artifact goes where the contract puts it, and scan.json
    carries the repository path the builder must never follow.

    @param tmp_path: directory to build the run under (pathlib.Path)
    @param capture: artifact to write, or None for the healthy default (dict)
    @param repository: the repository path scan.json records (str)
    @return: the run directory (str)
    """
    run_dir = tmp_path / "run-0001"
    (run_dir / "results").mkdir(parents=True)
    (run_dir / "results" / "text_capture.json").write_text(
        json.dumps(_capture() if capture is None else capture),
        encoding="utf-8")
    (run_dir / "scan.json").write_text(
        json.dumps({"repository": repository}), encoding="utf-8")
    return str(run_dir)


def _answer(**over):
    a = {
        "uid": "app/main.py",
        "sha1": "a1b2c3d4e5f6",
        "purpose": "starts the service and wires its configuration",
        "does": "reads configuration, opens a database connection, serves requests",
        "must_not": "never be imported by a worker process",
        "card": "the service entry point",
        "names": ["app/db.py", "connect", "run"],
    }
    a.update(over)
    return a


# --- the pass mark -------------------------------------------------------

def test_a_stranger_follows_the_page_and_ends_with_explanations_in_their_map():
    """The page names all three things a person needs and every path it prints
    is real. The full check is a person following the page cold; this is
    the part a machine can check."""
    assistant = _assistant()
    page = assistant.build_page(state="waiting", run_dir="/run",
                                task_path="/run/pending/explain.task.md",
                                results_path="/run/results/explain.json",
                                folder="/repo")
    for needed in ("/repo", "/run/pending/explain.task.md",
                   "/run/results/explain.json"):
        assert needed in page.text, "the page never tells them about " + needed
    assert page.copy_line, "there is no line to copy"
    assert "/run/pending/explain.task.md" in page.copy_line


# --- the task ------------------------------------------------------------

def test_the_task_carries_only_deterministic_facts_and_a_bounded_excerpt():
    """The builder is handed the run's own artifacts and nothing else -- never
    a mapping of repository text, which the frozen seam rules out: the
    excerpt is captured at scan time and the builder assembles at stage time
    from run-local artifacts only.
    """
    explain = _explain()
    task = explain.build_task(_graph(), _capture())
    assert task.strip(), "the task is empty"
    # The excerpt can only have come from the capture artifact, so its
    # presence is also the witness that assembly read the artifact at all.
    assert "x = 1" in task, (
        "the unit's captured excerpt never reached the task, so the task is "
        "not being assembled from the capture artifact")
    for invented in ("probably", "appears to", "I think", "likely"):
        assert invented not in task.lower(), "the task speculates: " + invented


def test_the_task_states_the_bound_from_the_artifact_and_which_one_cut_it():
    """Mirrors the lane half of
    test_the_excerpt_stays_inside_the_recorded_bounds_and_names_what_cut_it
    in tests/test_text_capture_seam.py. The engine cuts the excerpt and
    records which bound ended it; the task only reports that. Two things
    this pin keeps honest:

    The bound is READ FROM the artifact's own `bounds` field, so raising the
    engine's bound moves the task's sentence with no edit here. Holding
    `200` and `8000` as constants beside the contract would be a copy that
    stops agreeing the day the contract moves.

    It does not count the excerpt's lines at all. The lane does not cut, so
    it has no line arithmetic to get wrong. A count with str.splitlines'
    wider class (vertical tab, form feed, the separators) would disagree
    with the contract, which defines lines as a split on "\\n" only: on such
    a file the pin would be STRICTER than the contract and could red a
    correctly bounded excerpt. Counting nothing is the right shape, not a
    better count.
    """
    explain = _explain()
    raised = _capture()
    raised["bounds"] = {"lines": 500, "chars": 20000}
    task = explain.build_task(_graph(), raised)
    assert "500" in task and "20000" in task, (
        "the task does not state the artifact's own bounds, so it is carrying "
        "bound numbers from somewhere other than the contract")

    # Each bound the contract names, read back as the sentence a person sees.
    for recorded, expected_word in (("lines", "lines"), ("chars", "characters")):
        capture = _capture()
        capture["captures"]["app/main.py"]["excerpt_bound_hit"] = recorded
        note = explain.bound_note(capture, "app/main.py")
        assert note, "a cut excerpt carries no note at all"
        assert expected_word in note.lower(), (
            "the note does not name the bound that cut it: " + note)

    uncut = _capture()
    assert uncut["captures"]["app/db.py"]["excerpt_bound_hit"] is None, (
        "the fixture's uncut record is already marked cut, so the next "
        "assertion would pass without an uncut case existing")
    assert not explain.bound_note(uncut, "app/db.py"), (
        "an uncut excerpt was given a note saying it was cut")


# --- the check -----------------------------------------------------------

def test_an_answer_naming_an_import_or_call_the_graph_does_not_have_is_refused():
    explain = _explain()
    ok, reason, _detail = explain.check(
        _answer(names=["app/db.py", "queue_worker"]), _graph())
    assert ok is False
    assert reason == "unknown-name"


def test_an_answer_whose_recorded_sha1_is_not_the_scans_is_refused():
    """What is proven is the comparison: a recorded sha1 that is not the one
    the scan holds is refused.

    THE NAME SAYS THAT AND NOT MORE, DELIBERATELY. A name saying the
    answer's FILE had changed since it was written would be false in one
    corner the seam accepts: two byte-different `lossy` records can share a
    sha1, so a lossy file's bytes can change while this comparison still
    matches. The refusal is a fact about the recorded value; "the file
    changed" is an inference that corner breaks.
    """
    explain = _explain()
    ok, reason, _detail = explain.check(_answer(sha1="ffffffffffff"), _graph())
    assert ok is False
    assert reason == "stale-sha1"


def test_a_quoted_token_in_the_prose_that_is_nowhere_in_the_graph_is_refused():
    explain = _explain()
    ok, reason, _detail = explain.check(
        _answer(does="calls `queue_worker` on startup"), _graph())
    assert ok is False
    assert reason == "marked-token"


def test_a_line_reference_is_accounted_for_by_the_file_it_names():
    """A trailing ":<digits>" inside a marked span is a line reference, and it
    is accounted for by the file it names: `app/db.py:12` passes wherever
    `app/db.py` would. Its companion keeps the rule from passing everything --
    a line reference to a file the answer may not name is still refused.
    """
    explain = _explain()
    ok, reason, _detail = explain.check(
        _answer(does="opens the connection at `app/db.py:12`"), _graph())
    assert ok is True, "a line reference to a reachable file was refused: " + str(reason)
    ok, reason, _detail = explain.check(
        _answer(does="mirrors `app/cache.py:12` on startup"), _graph())
    assert ok is False
    assert reason == "marked-token"


def test_one_refused_answer_does_not_stop_the_others_from_harvesting():
    explain = _explain()
    good = _answer()
    bad = _answer(uid="app/db.py", sha1="0f0f0f0f0f0f",
                  names=["nothing_like_this"])
    out = explain.harvest([good, bad], _graph())
    assert "app/main.py" in out["explanations"]
    assert "app/db.py" not in out["explanations"]
    assert [r["reason"] for r in out["invalid"]] == ["unknown-name"]
    assert set(r["reason"] for r in out["invalid"]) <= REFUSAL_REASONS


def test_an_answer_that_refers_to_nothing_is_accepted():
    """An empty reference list is a real answer, not a refusal -- a file that
    imports and calls nothing is a normal file."""
    explain = _explain()
    ok, reason, _detail = explain.check(
        _answer(does="holds constants", names=[]), _graph())
    assert ok is True, "refused a file that simply refers to nothing: " + str(reason)


# --- the cache -----------------------------------------------------------

def test_the_same_bytes_are_never_asked_twice():
    explain = _explain()
    cache = {"app/main.py": {"sha1": "a1b2c3d4e5f6"}}
    asking = explain.to_ask(_graph(), cache)
    assert "app/db.py" in asking, (
        "nothing is being asked about at all -- without this the next line "
        "passes for a to_ask that always returns nothing")
    assert "app/main.py" not in asking


def test_a_changed_file_is_asked_again():
    explain = _explain()
    cache = {"app/main.py": {"sha1": "000000000000"}}
    assert "app/main.py" in explain.to_ask(_graph(), cache)


def test_a_cached_answer_is_still_written_into_the_results():
    """The cache spares the model a second question about the same bytes. It
    must not spare the page the answer: a file left out because its answer was
    already known would look unexplained, an absence manufactured by the
    lane's own optimisation rather than found in the code."""
    explain = _explain()
    cached = {"app/main.py": _answer()}
    out = explain.harvest([], _graph(), cache=cached)
    assert "app/main.py" in out["explanations"], (
        "an answer we already had did not reach the page")
    assert out["explanations"]["app/main.py"]["card"] == _answer()["card"]


# --- the guarantee the page rests on -------------------------------------

def test_every_unit_is_in_exactly_one_bucket_and_no_document_is_in_any():
    """A unit in none of the three leaves the page a state nobody wrote a
    sentence for, and the sentence a reader would reach for -- that the code
    is undocumented -- would be false, and false because of a gap here.

    THE POPULATION IS THE MANIFEST'S UNITS. Documents are read by the scan in
    the same walk but are never units, so a document reaching any bucket is a
    defect -- and one a fixture holding no documents at all cannot see.
    """
    explain = _explain()
    graph = _graph()
    good = _answer()
    bad = _answer(uid="app/db.py", sha1="0f0f0f0f0f0f", names=["not_a_thing"])
    out = explain.harvest([good, bad], graph)
    placed = (list(out["explanations"]) + list(out["missing"])
              + [r["uid"] for r in out["invalid"]])
    assert sorted(placed) == sorted(graph.uids), (
        "the three buckets do not cover the run's units exactly once")
    assert len(placed) == len(set(placed)), "a unit is in two buckets at once"
    assert graph.docs, (
        "the fixture holds no document, so the next assertion would pass "
        "without a document existing to leak")
    for document in graph.docs:
        assert document not in placed, (
            "a document reached an answer bucket: " + document)


def test_two_answers_for_one_file_are_refused_rather_than_split():
    """The one way separation can actually break. Two answers for a file could
    put it in two buckets at once, so both are dropped and the file is
    recorded once as refused. Coverage cannot break -- the not-answered list
    is the leftover -- so the check belongs here, on the half that can."""
    explain = _explain()
    # WITNESS FIRST. In this scenario `explanations` is empty by construction
    # -- one file is conflicted and the other is unanswered -- so the absence
    # check below would pass for a harvest that explains nothing at all. This
    # control proves the bucket is populatable for this very file.
    control = explain.harvest([_answer()], _graph())
    assert "app/main.py" in control["explanations"], (
        "a single valid answer never reached explanations, so the conflict "
        "check below would prove nothing")

    first = _answer()
    second = _answer(card="a different account of the same file")
    out = explain.harvest([first, second], _graph())
    assert "app/main.py" not in out["explanations"], (
        "a file carrying two conflicting answers was still explained")
    refused = [r for r in out["invalid"] if r["uid"] == "app/main.py"]
    assert len(refused) == 1, "the file was recorded more than once"
    assert refused[0]["reason"] == "shape"
    assert "app/db.py" in out["missing"], (
        "the rest of the run did not survive one file's refusal")


def test_an_absent_answer_carries_no_words_about_the_code():
    """Whether a file has words of its own is not this lane's claim to make.
    A file with no generated summary is named and nothing more -- the sentence
    about a codebase being undocumented belongs to the layers that actually
    read the code's own words."""
    explain = _explain()
    out = explain.harvest([], _graph())
    assert out["missing"], "nothing is missing here, so this proves nothing"
    for entry in out["missing"]:
        assert isinstance(entry, str), (
            "a missing file carries prose; it may carry only its name")


# --- what reaches the page ----------------------------------------------

def test_the_layer_is_marked_generated_and_names_its_producer_only_when_told():
    explain = _explain()
    named = explain.harvest([_answer()], _graph(), producer="some assistant")
    assert named["producer"]["tool"] == "some assistant"
    unnamed = explain.harvest([_answer()], _graph())
    assert "producer" not in unnamed, (
        "a producer was recorded that nobody named -- absent and unrecorded "
        "must stay tellable apart")


def test_a_file_with_no_explanation_says_so_and_invents_nothing():
    explain = _explain()
    out = explain.harvest([], _graph())
    assert out["explanations"] == {}
    assert sorted(out["missing"]) == ["app/db.py", "app/main.py"]


# --- the laws ------------------------------------------------------------

def test_the_product_calls_no_model_and_reads_no_key():
    """Presence witness first: the lane must exist and have source to read,
    or this test would pass by scanning nothing."""
    explain = _explain()
    sources = explain.lane_sources()
    assert sources, "no lane source to scan -- this check would pass vacuously"
    forbidden = ("openai", "anthropic", "httpx", "requests", "urllib.request",
                 "API_KEY", "api_key", "SECRET", "_TOKEN")
    for path, text in sources.items():
        for token in forbidden:
            assert token not in text, "{0} names {1}".format(path, token)


def test_nothing_is_written_inside_the_users_repository(tmp_path):
    """The write ban, which the engine contract cites by name and holds.

    The builder takes the run's own artifacts, never a mapping of repository
    text, and writes nothing under the repository.
    """
    explain = _explain()
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "app.py").write_text("x = 1\n", encoding="utf-8")
    before = sorted(p.name for p in repo.iterdir())
    out_dir = tmp_path / "out"
    explain.write_task(_graph(), _capture(), out_dir=str(out_dir))
    # WITNESS FIRST: something really was written, so the unchanged-repository
    # assertion below cannot pass on a builder that writes nothing anywhere.
    assert list(out_dir.iterdir()), "nothing was written anywhere at all"
    assert sorted(p.name for p in repo.iterdir()) == before, (
        "the builder wrote inside the repository being mapped")


def test_the_task_never_says_a_file_has_no_words_when_no_reader_ran():
    """The one distinction the capture seam exists to keep.

    `none` means a reader ran over its declared window and matched none of its
    declared shapes. `unread` means NO reader ran -- an uncovered extension, a
    lossy decode, or no record at all. Collapsing the two prints a false
    statement about someone's code, and it is false because of a gap in this
    pipeline rather than anything in the file.

    THIS PIN DOES NOT SWEEP EXTENSIONS FOR WORDS. Demanding words back for
    every admitted extension would make two claims that are not this lane's
    to make: that a given language HAS a reader, and that an empty read means
    the file has no words. Both belong to the engine's unified reader and its
    convention table, pinned on its side. What this lane holds is its own
    half -- that the task's own sentence keeps the states apart.
    """
    explain = _explain()
    capture = _capture()
    no_reader_ran = capture["captures"]["app/db.py"]
    no_reader_ran["leading_words_state"] = "unread"
    no_reader_ran.pop("leading_words", None)

    unread_sentence = explain.words_sentence(capture, "app/db.py")
    assert unread_sentence, (
        "an unread file got no sentence at all, so the forbidden-claim scan "
        "below would pass over an empty string")
    for false_claim in ("no words", "has none", "nothing in the code",
                        "undocumented"):
        assert false_claim not in unread_sentence.lower(), (
            "the task tells a reader the file has no words when no reader "
            "ran: " + unread_sentence)

    # The `none` state is a real reading and must not read the same as "no
    # reader looked", or the person answering cannot tell them apart.
    reader_found_nothing = explain.words_sentence(_capture(), "app/db.py")
    assert reader_found_nothing, "a file whose reader matched nothing says nothing"
    assert reader_found_nothing != unread_sentence, (
        "`none` and `unread` read identically in the task, so the distinction "
        "the seam exists to keep is invisible where it matters")


# --- the instruction set -------------------------------------------------

def test_no_open_suppresses_the_instruction_page():
    assistant = _assistant()
    # WITNESS FIRST, on its own list: the opener demonstrably fires when a
    # page IS wanted, so the suppression check cannot pass on a mechanism
    # that never opens anything at all.
    when_wanted = []
    assistant.show(state="waiting", no_open=False, opener=when_wanted.append,
                   run_dir="/run", task_path="/t", results_path="/r",
                   folder="/repo")
    assert len(when_wanted) == 1, (
        "nothing opened even when asked, so the suppression check below "
        "would pass on a dead opener")

    when_suppressed = []
    assistant.show(state="waiting", no_open=True,
                   opener=when_suppressed.append,
                   run_dir="/run", task_path="/t", results_path="/r",
                   folder="/repo")
    assert when_suppressed == [], (
        "a page was opened for someone who asked for none")


def test_the_instruction_page_states_waiting_then_received_then_done():
    assistant = _assistant()
    seen = [assistant.build_page(state=s, run_dir="/run", task_path="/t",
                                 results_path="/r", folder="/repo").state_line
            for s in ("waiting", "received", "done")]
    assert len(set(seen)) == 3, "two states read the same on the page"
    for line in seen:
        assert line.strip(), "a state says nothing"


def test_the_terminal_the_readme_and_the_page_carry_the_same_three_steps():
    assistant = _assistant()
    assert len(assistant.STEPS) == 3
    page = assistant.build_page(state="waiting", run_dir="/run", task_path="/t",
                                results_path="/r", folder="/repo")
    readme = assistant.build_readme(run_dir="/run", task_path="/t",
                                    results_path="/r", folder="/repo")
    terminal = assistant.terminal_text(run_dir="/run", task_path="/t",
                                       results_path="/r", folder="/repo")
    for step in assistant.STEPS:
        for surface, text in (("page", page.text), ("readme", readme),
                              ("terminal", terminal)):
            assert step in text, "the {0} is missing a step: {1}".format(
                surface, step)


# --- the contract itself -------------------------------------------------

def test_the_results_file_keeps_the_shape_the_contract_states():
    explain = _explain()
    out = explain.harvest([_answer()], _graph())
    assert set(out) >= {"v", "explanations", "missing", "invalid", "definitions"}
    assert out["v"] == 2
    entry = out["explanations"]["app/main.py"]
    assert set(entry) == {"uid", "sha1", "purpose", "does", "must_not",
                          "card", "names"}
    assert len(entry["card"]) <= CARD_MAX_CHARS
    assert json.dumps(out), "the result does not survive being written out"


# --- the capture seam's mirrors ------------------------------------------
#
# The engine contract pins each of these on its own side; the pins below are
# the halves that live with THIS lane's code, because a test lives with its
# subject. Each names the contract obligation it mirrors.


def test_a_record_claiming_words_it_does_not_have_is_refused_at_load():
    """Mirrors test_each_capture_record_states_found_none_or_unread_honestly
    in tests/test_text_capture_seam.py. `leading_words` is present if and only if the state is
    `found`; a record contradicting itself is refused when it is loaded,
    rather than carried into a task where the contradiction becomes a
    sentence.

    THE CLAUSE NAMES A RECORD, NOT A COLLECTION, so it binds both halves of
    the artifact: a document's entry carries the same state field and earns
    the same refusal. Pinning only the unit records would make this test's
    name wider than what it proves, and would leave the refusal owed by
    whoever first reads a document's own words.
    """
    explain = _explain()
    capture = _capture()
    contradictory = capture["captures"]["app/db.py"]
    assert contradictory["leading_words_state"] == "none", (
        "the fixture's record no longer claims `none`, so planting words in "
        "it would not contradict anything")
    contradictory["leading_words"] = "words this record may not carry"
    with pytest.raises(explain.CaptureRefused):
        explain.read_capture(capture)

    doc_capture = _capture()
    doc_record = doc_capture["docs"]["app/README.md"]
    assert doc_record["leading_words_state"] == "unread", (
        "the fixture's document no longer claims `unread`, so planting words "
        "in it would not contradict anything")
    doc_record["leading_words"] = "words this document entry may not carry"
    with pytest.raises(explain.CaptureRefused):
        explain.read_capture(doc_capture)


def test_the_capture_reader_accepts_the_versions_it_knows_and_refuses_others():
    """Mirrors the seam contract's version rule for readers. An absent `v`
    loads as 1; a version this
    reader knows loads; anything else is refused -- and a reader never refuses
    its own version, which is the failure the rule is shaped to prevent."""
    explain = _explain()
    versionless = _capture()
    versionless.pop("v")
    assert explain.read_capture(versionless)["v"] == 1, (
        "an artifact with no version did not load as version 1")
    assert explain.read_capture(_capture())["v"] == 2, (
        "the reader refused the version the contract currently writes")
    with pytest.raises(explain.CaptureRefused):
        explain.read_capture(_capture(v=3))


def test_a_lossy_record_is_unread_and_never_reads_as_having_no_words():
    """Mirrors test_a_files_encoding_is_recorded_and_never_read_as_having_no_words
    in tests/test_text_capture_seam.py. Words recovered through
    replacement characters are not the file's words, so a lossy decode is
    `unread` -- never `none`, which would say the reader looked and the
    file had nothing."""
    explain = _explain()
    capture = _capture()
    lossy = capture["captures"]["app/main.py"]
    lossy["decode"] = "lossy"
    lossy["replacements"] = 4
    lossy["leading_words_state"] = "unread"
    lossy.pop("leading_words", None)
    sentence = explain.words_sentence(capture, "app/main.py")
    assert sentence, "a lossy record produced no sentence to check"
    for false_claim in ("no words", "has none", "undocumented"):
        assert false_claim not in sentence.lower(), (
            "a lossy decode was reported as the file having no words: "
            + sentence)


def test_a_unit_with_no_capture_record_is_unknown_and_never_wordless():
    """Mirrors the lane side of
    test_the_inventory_and_the_capture_are_written_and_rebuilt_together in
    tests/test_text_capture_seam.py. A manifest path with no record is "not
    captured" -- a state about this pipeline. Read as "has none" it becomes a
    claim about the person's file instead."""
    explain = _explain()
    capture = _capture()
    del capture["captures"]["app/db.py"]
    assert "app/db.py" not in capture["captures"], (
        "the record is still present, so this proves nothing about absence")
    sentence = explain.words_sentence(capture, "app/db.py")
    assert sentence, "a unit with no record produced no sentence at all"
    for false_claim in ("no words", "has none", "undocumented"):
        assert false_claim not in sentence.lower(), (
            "a missing capture was reported as the file having no words: "
            + sentence)


def test_the_task_is_identical_with_the_repository_unreachable(tmp_path,
                                                               monkeypatch):
    """Mirrors the BUILDER half of
    test_the_run_directory_alone_yields_the_identical_task in
    tests/test_text_capture_seam.py -- the engine owes the half about the
    capture artifact standing alone; this is the half about this lane's own
    code.

    Logic: build once, then make the recorded repository path unresolvable and
    build again with a spy over open(). The task must be identical and no read
    may land under the repository, because a run directory carried to a
    machine without the repository would otherwise report every documented
    file as wordless.
    """
    explain = _explain()
    unreachable = tmp_path / "gone"
    run_dir = _write_run(tmp_path, repository=str(unreachable))
    first = explain.build_task_from_run(run_dir, _graph())
    assert first.strip(), "the first build produced no task to compare against"

    opened = []
    real_open = open  # captured before the patch so the spy can still read

    def spy(path, *args, **kwargs):
        opened.append(str(path))
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr("builtins.open", spy)
    second = explain.build_task_from_run(run_dir, _graph())
    assert second == first, (
        "the task changed when the repository was unreachable, so something "
        "in assembly is reading it")
    assert opened, (
        "nothing was opened at all, so the next assertion would pass without "
        "the builder ever reading anything")
    under_repository = [p for p in opened if str(unreachable) in p]
    assert not under_repository, (
        "assembly reached under the repository: " + repr(under_repository))


def test_the_task_quotes_each_document_once_and_names_why_it_is_attached():
    """Mirrors the consumer half of the document pins in
    tests/test_text_capture_seam.py (a document names a unit only by an
    exact unique path suffix, same-folder documents come from the one
    shared predicate, a readme becomes a document and never a unit, a
    document passes every inventory filter but the extension). A
    document's text has ONE home -- its entry in `docs` -- and the
    association carries the reason it was attached
    plus, for a named match, the token that matched, which is what makes the
    association auditable beyond its reason.

    THE SCOPE OF "ONCE", STATED SO A LATER READER DOES NOT OVERREAD IT: this
    holds against a CONTRACT-CONFORMANT artifact. One entry per (document,
    reason) pair is the PRODUCER's registered obligation, not something this
    consumer re-derives, so an artifact carrying a duplicated link would
    double-quote the document and nothing here would stop it. Recorded rather
    than guarded: re-deriving the dedup on this side would put a second
    authority on one rule, and that rule already has a home.
    """
    explain = _explain()
    capture = _capture()
    capture["docs"]["docs/arch.md"] = {
        "sha1": "aaaabbbbcccc",
        "decode": "utf-8",
        "leading_words_state": "unread",
        "excerpt": "The architecture, and where app/main.py sits in it.\n",
        "excerpt_bound_hit": None,
    }
    capture["beside_docs"]["app/main.py"] = [
        {"doc": "app/README.md", "why": "same-folder"},
        {"doc": "docs/arch.md", "why": "names-file", "token": "app/main.py"},
    ]

    links = explain.doc_links(capture, "app/main.py")
    by_document = {link["doc"]: link for link in links}
    assert set(by_document) == {"app/README.md", "docs/arch.md"}, (
        "the unit's documents did not come through: " + repr(sorted(by_document)))
    assert by_document["docs/arch.md"]["token"] == "app/main.py", (
        "the matched token is not carried, so a names-file association cannot "
        "be audited beyond its reason")
    assert "token" not in by_document["app/README.md"], (
        "a same-folder association invented a matched token")
    for link in links:
        assert "excerpt" not in link, (
            "the association duplicates the document's text; the task quotes "
            "it from the `docs` entry, one text and one home")

    task = explain.build_task(_graph(), capture)
    for words in ("The service, and how to run it.",
                  "The architecture, and where"):
        assert words in task, "a document's words never reached the task: " + words
    for named in ("app/README.md", "docs/arch.md"):
        assert named in task, (
            "a document's words are quoted without naming the file they came "
            "from: " + named)


def test_everything_this_lane_writes_lands_under_the_run_directory(tmp_path):
    """Mirrors the lane side of
    test_no_exported_page_carries_an_excerpt_the_task_or_the_instruction_page
    in tests/test_text_capture_seam.py. The task and the instruction page are written
    for the person at the terminal, so they may name places on the machine --
    which is only safe because they never leave the run directory. What an
    exported payload carries is the engine's own pin; this is the half this
    lane can prove about its own writes.
    """
    explain = _explain()
    run_dir = _write_run(tmp_path)
    outside_before = sorted(p.name for p in tmp_path.iterdir())
    explain.write_task(_graph(), _capture(), out_dir=run_dir)
    # WITNESS FIRST: the task really was written under the run directory, so
    # the containment assertion below cannot pass on a builder that writes
    # nothing at all.
    written = list((pathlib.Path(run_dir) / "pending").iterdir())
    assert written, "nothing was written at all, so this proves nothing"
    assert sorted(p.name for p in tmp_path.iterdir()) == outside_before, (
        "something was written outside the run directory")
