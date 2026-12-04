"""Pins for which definition lines a run's checking pass may carry, whatever
the capture switch, for how the page speaks of the producer a results file
names, and for a cache file the JSON reader cannot follow.

ONE VERDICT, WHATEVER THE CAPTURE SWITCH. A definition line answers a key the
run's task asked, and only the task knows that set: with the capture off,
there is no captured text to apply the author's-comment rule or the capture
bound with. So writing the task records the asked keys and the shared keys
per unit beside the task, in `pending/explain.asked.json`, shaped
{"v": 1, "asked": {uid: [keys]}, "shared": {uid: [keys]}}, and the cache
write lists under each entry's `asked_keys` the keys its answer was asked. A
fresh line is checked against the run's record and a cached line against its
entry's `asked_keys`, wherever they exist. Where neither exists, a run with a
capture checks the line against the definitions its capture makes askable,
and a run with no capture accepts no definition line, refusing each with the
existing `unknown-key` reason. `harvest()` takes the record as an optional
`asked` argument, so a journal's answers are checked by the same record. A
file's card is governed by none of this, so every absence check below carries
the card as its witness that the answer was read at all.

A PRODUCER IS QUOTED, NEVER CREDITED. Whichever door a results file came
through, the producer it names stays recorded as that file's own claim, and
the EXPLAINED mark quotes it as that claim -- escaped, and never as
`Written by <producer>`. The mark's words live in one place,
`_explained_title` in tests/test_next_explained.py, which every title pin
reads. A title pin renders the real library.js through the node harness and
skips where no node binary is installed, as that harness always does.

A CACHE FILE THE READER CANNOT FOLLOW IS UNREADABLE, never the end of a
scan: one nested past the JSON reader's depth reads as no cache, and is left
in place for a person.

Every scenario runs through the real pipeline, the real harvest door and the
page's own payload builder, over one small repository: `app/calc.py`, where
`add` sits directly under its author's comment and `sub` has no words of its
own. The run-reading helpers come from tests/test_explain_definitions.py and
the page-reading helpers from tests/test_next_library_functions.py and
tests/test_next_explained.py.
"""
import inspect
import json
import pathlib

import pytest

from ambitgraph import cli, explain_stage, omniscient_next
# the sibling files' helpers read a run and its page back exactly as their own pins do
from test_explain_definitions import (_cached_line, _carried_of, _def_key,
                                      _explained_keys, _explained_line,
                                      _file_answer, _pending_files, _scan,
                                      _sha1_of, _symbol_row,
                                      _write_direct_door)
from test_next_explained import _explained_title, _title_of
from test_next_library_functions import _entry_html, _fn_entry, _render

#: The one file of the repository every test here scans.
UID = "app/calc.py"

#: `add` carries its author's comment directly above it; `sub` carries nothing.
CALC = ("# Adds two numbers.\n"
        "def add(a, b):\n"
        "    return a + b\n"
        "\n"
        "\n"
        "def sub(a, b):\n"
        "    return a - b\n")

#: A line for each definition that keeps every line rule against this file.
ADD_LINE = "Combines the values into a total."
SUB_LINE = "Takes a value away from another."

#: The record of the asked keys, in the run's pending folder beside the task.
ASK_RECORD = "explain.asked.json"

#: The cache entry's field listing the keys its answer was asked.
ASKED_KEYS = "asked_keys"

#: A producer name a results file declares for itself.
SELF_NAMED = "the code's author"

#: The producer a person names on the harvest door.
NAMED_PRODUCER = "Claude Sonnet"

#: A producer name holding markup, and the escaped form a page must draw it in.
MARKUP_PRODUCER = "<b>x</b>"
MARKUP_ESCAPED = "&lt;b&gt;x&lt;/b&gt;"

#: Each switch value, named for the test ids.
SWITCH = pytest.mark.parametrize("capture", [False, True],
                                 ids=["capture_off", "capture_on"])


def _calc_repo(root):
    """Write the two-function repository as bytes, so its line ends are the same on every system.

    @param root: the repository folder to create (pathlib.Path)
    @return: the repository folder (pathlib.Path)
    """
    path = root / UID
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(CALC.encode("utf-8"))
    return root


def _headed_keys(run):
    """Return every definition key the run's batch files give a heading of its own.

    @param run: the run directory (pathlib.Path)
    @return: the keys the task asks (set of str)
    """
    keys = set()
    for path in _pending_files(run):
        if not pathlib.Path(path).name.startswith(explain_stage.BATCH_PREFIX):
            continue
        for line in pathlib.Path(path).read_text(encoding="utf-8").splitlines():
            if line.startswith("### "):           # one asked definition's heading
                keys.add(line[len("### "):])
    return keys


def _refusals(carried, uid=UID):
    """Return each refused definition key of one unit, mapped to its reason.

    @param carried: a run's carried file, or a harvest result (dict)
    @param uid: the unit's repository-relative path (str)
    @return: key -> refusal reason (dict)
    """
    return {row["key"]: row["reason"]
            for row in carried["definitions"]["invalid"]
            if row.get("uid") == uid and "key" in row}


def _verdict(carried, uid=UID):
    """Return a carried file's verdict on one unit's definition lines.

    @param carried: a run's carried file, or a harvest result (dict)
    @param uid: the unit's repository-relative path (str)
    @return: the accepted keys, and each refused key's reason (tuple of (set, dict))
    """
    return _explained_keys(carried, uid), _refusals(carried, uid)


def _asked_run(tmp_path):
    """Scan the repository once with the capture on, so the run writes its task.

    Logic: the scan pauses at the explain stage and writes the task; the two
    definitions' rows are checked to carry no doc, so the task leaving `add`
    out is the author's-comment rule at work, and the task's headings are
    checked to name `sub` and never `add`.

    @param tmp_path: the test's own temporary folder (pathlib.Path)
    @return: the repository, the run directory, the key of `add` and the key
        of `sub` (tuple)
    """
    repo = _calc_repo(tmp_path / "repo")
    run = _scan(repo, tmp_path / "maps" / "proj" / "run", deterministic=False)
    add_key = _def_key(run, UID, "add")
    sub_key = _def_key(run, UID, "sub")
    for name in ("add", "sub"):
        assert _symbol_row(run, UID, name)["doc"] == "", (
            "the repository's %s now carries a doc of its own, so its place "
            "in the task proves nothing about the author's-comment rule" % name)
    headed = _headed_keys(run)
    assert sub_key in headed, (
        "the capture-on task gives no heading to %s, which carries no words "
        "of its own: %r" % (sub_key, sorted(headed)))
    assert add_key not in headed, (
        "the capture-on task asks %s although its author's comment sits "
        "directly above it" % add_key)
    return repo, run, add_key, sub_key


def _both_lines(run, add_key, sub_key):
    """Return one answer for the file: its card, and a line for each definition.

    @param run: the run directory whose recorded sha1 the answer carries (pathlib.Path)
    @param add_key: the key of `add` (str)
    @param sub_key: the key of `sub` (str)
    @return: the answer, in the answer shape (dict)
    """
    return _file_answer(UID, _sha1_of(run, UID), definitions=[
        {"key": add_key, "line": ADD_LINE}, {"key": sub_key, "line": SUB_LINE}])


def _answered_run(tmp_path):
    """Answer both definitions through the direct door and scan the run again with the capture on.

    Logic: the run's own results file holds a line for `add` and for `sub`
    plus the file's card; the capture-on scan accepts `sub`'s line and
    refuses `add`'s as `unknown-key`, the verdict every later scan of this
    run is held to.

    @param tmp_path: the test's own temporary folder (pathlib.Path)
    @return: the repository, the run directory, the key of `add`, the key of
        `sub`, and the capture-on verdict (tuple)
    """
    repo, run, add_key, sub_key = _asked_run(tmp_path)
    _write_direct_door(run, [_both_lines(run, add_key, sub_key)])
    _scan(repo, run, deterministic=False)
    verdict = _verdict(_carried_of(run))
    assert verdict == ({sub_key}, {add_key: "unknown-key"}), (
        "the capture-on scan did not accept the asked key and refuse the "
        "unasked one as unknown-key, so no later verdict can be held to it: "
        + repr(verdict))
    return repo, run, add_key, sub_key, verdict


def _repo_facts(tmp_path):
    """Write the repository and read its keys and hash from a scan in a folder of its own.

    @param tmp_path: the test's own temporary folder (pathlib.Path)
    @return: the repository, the key of `add`, the key of `sub`, and the
        file's recorded sha1 (tuple)
    """
    repo = _calc_repo(tmp_path / "repo")
    scratch = _scan(repo, tmp_path / "scratch" / "run", deterministic=False,
                    explain_capture=False)
    return (repo, _def_key(scratch, UID, "add"), _def_key(scratch, UID, "sub"),
            _sha1_of(scratch, UID))


def _plant_cache(out_root, sha1, add_key, sub_key, asked_keys):
    """Write a durable cache whose one entry holds the file's card and a line for each definition.

    @param out_root: the directory the run directories sit in (pathlib.Path)
    @param sha1: the file's recorded sha1 (str)
    @param add_key: the key of `add` (str)
    @param sub_key: the key of `sub` (str)
    @param asked_keys: the keys the entry records as asked, or None for an
        entry that records none (list of str or None)
    """
    entry = _file_answer(UID, sha1, definitions=[
        {"key": add_key, "line": ADD_LINE}, {"key": sub_key, "line": SUB_LINE}])
    if asked_keys is not None:
        entry[ASKED_KEYS] = list(asked_keys)
    out_root.mkdir(parents=True, exist_ok=True)
    (out_root / explain_stage.CACHE_FILE).write_text(
        json.dumps({UID: entry}), encoding="utf-8")


def _scan_completing(repo, run, capture):
    """Scan, failing the test by name when the scan ends in the JSON reader's depth error.

    @param repo: the repository to scan (pathlib.Path)
    @param run: the run directory (pathlib.Path)
    @param capture: whether the run's explain capture is on (bool)
    @return: the run directory (pathlib.Path)
    """
    try:
        return _scan(repo, run, deterministic=False, explain_capture=capture)
    except RecursionError as error:
        pytest.fail("the scan ended in a RecursionError instead of reading "
                    "the nested cache file as unreadable: %s" % error)


def _answered_by(tmp_path, door, producer):
    """Answer the file through one door, naming `producer` or none, and scan the run again.

    Logic: a capture-on scan writes the task; one answer -- the file's card
    and a line for `sub` -- reaches the run either through `ambit harvest
    explain` with the producer given as `--producer`, or as a results file
    written straight into the run that names it under the file-wide
    `producer` or the per-unit `producers`; a second capture-on scan then
    checks it into the carried file.

    @param tmp_path: the test's own temporary folder (pathlib.Path)
    @param door: "harvest", "direct_file" or "direct_unit" (str)
    @param producer: the producer the results name, or None for none (str or None)
    @return: the run directory, and the line number of `sub` (tuple)
    """
    repo = _calc_repo(tmp_path / "repo")
    run = _scan(repo, tmp_path / "maps" / "proj" / "run", deterministic=False)
    sub_key = _def_key(run, UID, "sub")
    answer = _file_answer(UID, _sha1_of(run, UID),
                          definitions=[{"key": sub_key, "line": SUB_LINE}])
    if door == "harvest":
        journal = tmp_path / "journal.jsonl"
        journal.write_text(json.dumps({"type": "result", "label": "X0",
                                       "result": answer}) + "\n",
                           encoding="utf-8", newline="\n")
        argv = ["harvest", "explain", "--scan", str(run),
                "--journal", str(journal)]
        if producer:
            argv += ["--producer", producer]
        assert cli.main(argv) == 0, "ambit harvest explain did not exit 0"
    else:
        results_path = _write_direct_door(run, [answer])
        if producer:
            results = json.loads(results_path.read_text(encoding="utf-8"))
            if door == "direct_file":
                results["producer"] = {"tool": producer}
            else:
                results["producers"] = {UID: producer}
            results_path.write_text(json.dumps(results), encoding="utf-8")
    _scan(repo, run, deterministic=False)
    return run, _symbol_row(run, UID, "sub")["line"]


def _file_page(run):
    """Render the file's page through the real library.js, as a reader opens it.

    @param run: the run directory (pathlib.Path)
    @return: the raw rendered markup (str)
    """
    return _render(omniscient_next.build_data(str(run)), [("openFile", UID)])


# ---------------------------------------------------------------------------
# the record of what a task asked
# ---------------------------------------------------------------------------

def test_writing_a_task_records_beside_it_exactly_the_keys_it_asked(
        tmp_path, no_git):
    """The task's record sits in the pending folder beside the task, as
    {"v": 1, "asked": {uid: [keys]}, "shared": {uid: [keys]}}, and its asked
    keys for the file are exactly the headings the task printed: `sub`, and
    never `add`, whose author's comment keeps it off the task."""
    _repo, run, add_key, sub_key = _asked_run(tmp_path)

    record_path = run / "pending" / ASK_RECORD
    assert record_path.is_file(), (
        "writing the task left no record of the keys it asked at "
        + str(record_path))
    record = json.loads(record_path.read_text(encoding="utf-8"))
    assert record.get("v") == 1, (
        "the record does not state version 1: " + repr(record.get("v")))
    assert isinstance(record.get("asked"), dict) and isinstance(
        record.get("shared"), dict), (
        "the record does not hold an asked map and a shared map: "
        + repr(sorted(record)))
    asked = set(record["asked"].get(UID) or ())
    assert asked == _headed_keys(run), (
        "the record's asked keys for the file are not the headings the task "
        "printed: recorded %r, headed %r" % (sorted(asked), sorted(_headed_keys(run))))
    assert sub_key in asked and add_key not in asked, (
        "the record does not name the asked key alone: " + repr(sorted(asked)))


# ---------------------------------------------------------------------------
# a fresh line: checked against the run's record wherever one exists
# ---------------------------------------------------------------------------

def test_a_capture_off_scan_of_a_run_gives_each_definition_line_the_verdict_its_capture_on_scan_gave(
        tmp_path, no_git):
    """One run directory, one direct-door results file answering both
    definitions. The capture-on scan accepts `sub` and refuses `add` as
    `unknown-key`, since the task never asked `add`. A capture-off scan of
    the same run directory has no captured text to apply the
    author's-comment rule with, so it reads the run's record of what was
    asked, and reaches the same verdict: `add`'s line is never carried."""
    repo, run, add_key, _sub_key, on_verdict = _answered_run(tmp_path)

    _scan(repo, run, deterministic=False, explain_capture=False)
    off_verdict = _verdict(_carried_of(run))

    assert add_key not in off_verdict[0], (
        "a capture-off scan carried a line for %s, a key the run's task never "
        "asked because its author's comment sits directly above it" % add_key)
    assert off_verdict == on_verdict, (
        "the capture switch alone changed the verdict on the run's own "
        "lines: capture on %r, capture off %r" % (on_verdict, off_verdict))


@SWITCH
def test_a_run_with_no_record_of_what_its_task_asked_checks_its_lines_by_the_capture_and_with_no_capture_accepts_none(
        tmp_path, no_git, capture):
    """With the run's record gone, a capture-on scan checks the results
    file's lines against the definitions its capture makes askable --
    `sub` accepted, `add` refused as `unknown-key` -- while a capture-off
    scan has nothing to check them against and accepts no definition line,
    refusing each as `unknown-key`. Either way the file's card, which no
    record governs, is accepted: the results file was read."""
    repo, run, add_key, sub_key, on_verdict = _answered_run(tmp_path)

    (run / "pending" / ASK_RECORD).unlink(missing_ok=True)
    _scan(repo, run, deterministic=False, explain_capture=capture)
    carried = _carried_of(run)

    assert UID in carried["explanations"], (
        "the file's card was not accepted, so the verdict below would prove "
        "nothing about the missing record")
    expected = (on_verdict if capture
                else (set(), {add_key: "unknown-key", sub_key: "unknown-key"}))
    assert _verdict(carried) == expected, (
        "a run with no record of what its task asked, capture %s, gave the "
        "verdict %r, not %r" % ("on" if capture else "off",
                                _verdict(carried), expected))


def test_harvest_on_a_graph_with_no_capture_accepts_lines_only_for_the_keys_a_given_record_names(
        tmp_path, no_git):
    """`harvest()` takes the run's record as its optional `asked` argument.
    On a graph with no capture, given the record the task wrote -- `sub`
    asked, `add` not -- it accepts `sub`'s line and refuses `add`'s as
    `unknown-key`; given no record, it has nothing to check a line against
    and accepts none, refusing each as `unknown-key`, while the file's card
    is still accepted."""
    _repo, run, add_key, sub_key = _asked_run(tmp_path)
    graph = explain_stage.graph_from_run(str(run), with_capture=False)
    assert graph.capture is None, (
        "the graph read with the capture switch off still carries a capture")
    record = {"v": 1, "asked": {UID: sorted(_headed_keys(run))}, "shared": {}}
    answers = [_both_lines(run, add_key, sub_key)]

    assert "asked" in inspect.signature(explain_stage.harvest).parameters, (
        "explain_stage.harvest takes no `asked` record to check a line's key "
        "against")
    with_record = explain_stage.harvest(answers, graph, asked=record)
    assert _verdict(with_record) == ({sub_key}, {add_key: "unknown-key"}), (
        "harvest given the run's record did not accept the asked key and "
        "refuse the unasked one: " + repr(_verdict(with_record)))

    without_record = explain_stage.harvest(answers, graph)
    assert UID in without_record["explanations"], (
        "the file's card was not accepted, so the verdict below would prove "
        "nothing about the missing record")
    assert _verdict(without_record) == (
        set(), {add_key: "unknown-key", sub_key: "unknown-key"}), (
        "harvest with neither a record nor a capture still accepted a line, "
        "or refused one for another reason: " + repr(_verdict(without_record)))


# ---------------------------------------------------------------------------
# a cached line: checked against its own entry's asked keys wherever they exist
# ---------------------------------------------------------------------------

def test_an_accepted_answer_enters_the_cache_with_the_keys_its_run_asked(
        tmp_path, no_git):
    """The cache entry written from an accepted answer lists, under
    `asked_keys`, the keys the run's record says were asked: `sub`, never
    `add`. A later run with no record of its own reads this list to decide
    which cached lines it may carry."""
    _repo, run, add_key, sub_key, _on = _answered_run(tmp_path)
    out_root = run.parent

    assert _cached_line(out_root, UID, sub_key) == SUB_LINE, (
        "the accepted line never reached the durable cache, so the list "
        "below would have no entry to sit on")
    entry = explain_stage.load_cache(str(out_root)).get(UID) or {}
    asked_keys = entry.get(ASKED_KEYS)
    assert isinstance(asked_keys, list), (
        "the cache entry carries no list of the keys its answer was asked: "
        + repr(sorted(entry)))
    assert sub_key in asked_keys and add_key not in asked_keys, (
        "the cache entry's asked keys are not the ones the run's task asked: "
        + repr(asked_keys))


def test_a_cached_line_shows_on_a_capture_off_scan_only_for_a_key_its_cache_entry_records_as_asked(
        tmp_path, no_git):
    """A cache entry holds a line for both definitions and lists only `sub`
    as asked. A capture-off scan in a new run directory carries `sub`'s
    cached line and refuses `add`'s as `unknown-key`."""
    repo, add_key, sub_key, sha1 = _repo_facts(tmp_path)
    out_root = tmp_path / "maps" / "proj"
    _plant_cache(out_root, sha1, add_key, sub_key, asked_keys=[sub_key])

    run = _scan(repo, out_root / "run-new", deterministic=False,
                explain_capture=False)
    carried = _carried_of(run)

    assert _explained_line(carried, UID, sub_key) == SUB_LINE, (
        "the cached line for the key the entry records as asked was not "
        "carried, so the refusal below would prove nothing")
    assert add_key not in _explained_keys(carried, UID), (
        "a capture-off scan carried a cached line for %s, a key its cache "
        "entry does not record as asked" % add_key)
    assert _refusals(carried).get(add_key) == "unknown-key", (
        "the cached line for the unasked key was not refused as unknown-key: "
        + repr(_refusals(carried)))


@SWITCH
def test_a_cache_entry_recording_no_asked_keys_is_checked_by_the_capture_and_with_no_capture_shows_no_line(
        tmp_path, no_git, capture):
    """A cache entry with lines for both definitions and no `asked_keys`
    field -- the shape every entry written before the field existed has --
    gives no account of what was asked. A capture-on scan in a new run
    directory checks its lines against the definitions the capture makes
    askable -- `sub` shown, `add` refused as `unknown-key` -- while a
    capture-off scan shows neither line and refuses each as `unknown-key`.
    Either way the entry's card, which no record governs, is shown: the
    entry was read."""
    repo, add_key, sub_key, sha1 = _repo_facts(tmp_path)
    out_root = tmp_path / "maps" / "proj"
    _plant_cache(out_root, sha1, add_key, sub_key, asked_keys=None)

    run = _scan(repo, out_root / "run-new", deterministic=False,
                explain_capture=capture)
    carried = _carried_of(run)

    assert UID in carried["explanations"], (
        "the cached card was not carried, so the verdict below would prove "
        "nothing about the missing asked keys")
    expected = (({sub_key}, {add_key: "unknown-key"}) if capture
                else (set(), {add_key: "unknown-key", sub_key: "unknown-key"}))
    assert _verdict(carried) == expected, (
        "a cache entry recording no asked keys, capture %s, gave the verdict "
        "%r, not %r" % ("on" if capture else "off", _verdict(carried), expected))


# ---------------------------------------------------------------------------
# the producer a results file names: quoted as its claim, never credited
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("door, producer", [
    ("harvest", NAMED_PRODUCER),
    ("direct_file", SELF_NAMED),
    ("direct_unit", SELF_NAMED),
], ids=["harvest_door", "direct_door_file_producer", "direct_door_unit_producers"])
def test_the_explained_mark_quotes_the_producer_a_results_file_names_and_never_states_it_as_the_writer(
        tmp_path, no_git, door, producer):
    """Through either door -- `ambit harvest explain --producer`, or a
    results file written straight into the run that names a producer for
    itself -- the producer stays recorded in the carried file as that file's
    own claim, and every EXPLAINED mark on the file's page, the brief
    block's and the definition entry's alike, quotes it as that claim:
    never `Written by <producer>`, always the one wording the title pins
    share."""
    run, sub_line = _answered_by(tmp_path, door, producer)

    assert (_carried_of(run).get("producers") or {}).get(UID) == producer, (
        "the carried file no longer records the producer the results named "
        "as that file's own claim: " + repr(_carried_of(run).get("producers")))
    raw = _file_page(run)
    for where, entry in (("brief block", _entry_html(raw, "class", "lb-brief")),
                         ("definition entry", _fn_entry(raw, sub_line))):
        title = _title_of(entry)
        assert "Written by " + producer not in title, (
            "the %s's mark states the producer a results file names as the "
            "line's writer: %r" % (where, title))
        assert title == _explained_title(producer), (
            "the %s's mark does not quote the producer as its results file's "
            "claim in the shared wording: %r" % (where, title))


def test_a_producer_holding_markup_reaches_the_explained_mark_escaped_and_never_as_markup(
        tmp_path, no_git):
    """A results file names a producer that holds markup. The page draws it
    escaped inside the mark's title, quoted in the shared wording, and the
    markup itself never reaches the page as markup. The raw rendered page is
    read, since a scoped entry is rebuilt from parsed, already-unescaped
    attributes."""
    run, _sub_line = _answered_by(tmp_path, "direct_file", MARKUP_PRODUCER)

    raw = _file_page(run)
    assert MARKUP_PRODUCER not in raw, (
        "the producer's markup reached the page as markup")
    assert MARKUP_ESCAPED in raw, (
        "the producer's markup does not appear escaped anywhere on the page")
    assert _title_of(raw) == _explained_title(MARKUP_PRODUCER), (
        "the mark does not quote the markup-holding producer in the shared "
        "wording: " + repr(_title_of(raw)))


@pytest.mark.parametrize("door", ["harvest", "direct_file"],
                         ids=["harvest_door", "direct_door"])
def test_a_results_file_naming_no_producer_gets_the_explained_mark_that_names_none(
        tmp_path, no_git, door):
    """A results file that names no producer, through either door, gives
    every EXPLAINED mark on the file's page the wording for no producer."""
    run, sub_line = _answered_by(tmp_path, door, None)

    assert UID not in (_carried_of(run).get("producers") or {}), (
        "the carried file records a producer nobody named: "
        + repr(_carried_of(run).get("producers")))
    raw = _file_page(run)
    for where, entry in (("brief block", _entry_html(raw, "class", "lb-brief")),
                         ("definition entry", _fn_entry(raw, sub_line))):
        assert _title_of(entry) == _explained_title(None), (
            "the %s's mark, with no producer named, does not read in the "
            "shared wording: %r" % (where, _title_of(entry)))


# ---------------------------------------------------------------------------
# a cache file the JSON reader cannot follow
# ---------------------------------------------------------------------------

@SWITCH
def test_a_cache_file_nested_past_the_json_readers_depth_reads_as_unreadable_and_every_scan_completes(
        tmp_path, no_git, capture):
    """A cache file at the out root that is valid JSON nested far deeper than
    the reader follows reads as no cache: a scan completes and writes its
    carried file, and a later scan that accepts an answer -- and so goes on
    to write the cache -- completes too, leaving the unreadable file as it
    was for a person to look at."""
    repo = _calc_repo(tmp_path / "repo")
    out_root = tmp_path / "maps" / "proj"
    out_root.mkdir(parents=True)
    cache_path = out_root / explain_stage.CACHE_FILE
    # valid JSON whose nesting runs far past the depth the reader follows
    nested = ("[" * 100000 + "]" * 100000).encode("utf-8")
    cache_path.write_bytes(nested)
    run = out_root / "run"

    _scan_completing(repo, run, capture)
    assert (run / explain_stage.CARRIED_FILE).is_file(), (
        "the scan wrote no carried file beside the nested cache")
    assert explain_stage.load_cache(str(out_root)) == {}, (
        "the nested cache file did not read as no cache")

    _write_direct_door(run, [_file_answer(UID, _sha1_of(run, UID))])
    _scan_completing(repo, run, capture)
    assert UID in _carried_of(run)["explanations"], (
        "the answer's card was not accepted, so the scan never reached the "
        "cache write this step is about")
    assert cache_path.read_bytes() == nested, (
        "the scan rewrote a cache file it could not read, instead of "
        "leaving it for a person")
