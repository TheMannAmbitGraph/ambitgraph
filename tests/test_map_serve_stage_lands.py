"""ambit_map/serve.py tests -- what lands in the run a page was drawn from
reaches the next GET /.

mapllm serves its first page at once and keeps advancing the SAME run folder
beside it: a stage's results land in that folder and the conductor rescans it
in place (ambit_map/mapllm.py _advance_from calls orch.run_scan with the run's
own run_dir), and the last step of a finished run writes the dialect report
into that folder too (ambit_map/orchestrate.py finish_run). The served page
has to carry what landed, with no restart and no new run folder.

Each pin drives that sequence for real: an explain-capture scan of
tests/fixtures/explain_page_repo, a real server on an ephemeral port, a first
GET / that draws the page, then the landing, then a second GET / whose
embedded data is read back.

The contract claims are read from ambit_map/ambit-mapllm-contract.md itself,
so a pin fails when the contract stops saying what the page is held to:
  - the explain stage's lines render on the map, each under its own EXPLAINED
    mark (:13-:15);
  - a definition's line sits in that definition's own entry and a file's card
    is its brief, under a mark naming the producer recorded for that file
    (:94-:96);
  - the checked carried file is the one the map reads (:102-:104), so the
    expected lines are read from the file the contract names, and that name
    must be the one the page builder opens;
  - each place that says when the vocab stage runs names `ambit scan
    --vocab` beside the config's own vocabulary.
The drawing of the mark itself is pinned by tests/test_next_explained.py.
"""
import http.client
import json
import re
import shutil
import threading
from pathlib import Path

import pytest

from ambit_map import load
from ambit_map import orchestrate as orch
from ambit_map import serve as srv
from ambitgraph import explain_stage

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_REPO = ROOT / "tests" / "fixtures" / "explain_page_repo"
CONTRACT = ROOT / "ambit_map" / "ambit-mapllm-contract.md"

# The two claims, as the contract words them once its line breaks are folded.
CLAIM_RENDER = ("each under its own EXPLAINED mark, never counted as the "
                "code's own words")
CLAIM_PLACES = ("the map shows a definition's line in that definition's own "
                "entry, and a file's card as its brief, each under an EXPLAINED "
                "mark naming the producer recorded for that file")

# The three places the contract says when the vocab stage runs -- the stage
# list, the vocab stage's own section and the stage-count rule -- as it words
# them once its line breaks are folded. ambitgraph/cli.py's scan sets the
# config's vocabulary from `--vocab`, so each names the flag.
CLAIMS_VOCAB_RUNS = (
    "`vocab` runs only when the scan config declares a vocabulary or "
    "`ambit scan --vocab` names a vocabulary file",
    "`vocab.json` is written only when the scan config declares `vocabulary` "
    "or `ambit scan --vocab` names a vocabulary file",
    "`vocab` runs only when the config declares a vocabulary or "
    "`ambit scan --vocab` names one",
)
# Wordings that tie the vocab stage to the config alone, which a scan given
# `--vocab` contradicts.
VOCAB_RUNS_ON_THE_CONFIG_ALONE = (
    "`vocab` and `ownership` run only when the scan",
    "run only when the scan's own config declares them",
    "Written only when the scan config declares `vocabulary`",
)

PRODUCER = "Example Assistant"

# Lines the checking pass accepts for this fixture: one sentence, no digit, no
# number word, no code-shaped word, no capital after the first word, and none
# of the names the fixture's files define or reach. Each is distinct, so a
# line found on a row proves which answer landed there.
CARDS = (
    "Holds the small helpers this sample package offers.",
    "Keeps a short sample of behaviour for the page to show.",
    "Gathers the public face of the package in a central place.",
    "Shows a definition that already carries its own words.",
    "Describes a small object and what it can do.",
    "Collects a little more behaviour beside the rest.",
)
LINES = (
    "Hands back what it was given without change.",
    "Returns a louder copy of what it was given.",
    "Passes its input straight back to the caller.",
    "Carries out the main task for its owner.",
    "Describes a small object with a narrow duty.",
    "Answers with the same value it received.",
)

# The dialect report's shape as orchestrate.run_dialects writes it: one pack
# claiming one file as a way into the app.
ROUTE_UID = "pkg/extra.py"
DIALECT_REPORT = {"v": 1, "facts": {"express": {"routes": [
    {"method": "GET", "path": "/", "uid": ROUTE_UID, "line": 1,
     "via": "app.get"}]}}}


def _folded(text):
    """Collapse every run of whitespace to one space.

    @param text: text whose line breaks are layout only (str)
    @return: the text on one line (str)
    """
    return " ".join(text.split())


def _contract():
    """The mapllm contract's text, its line breaks folded.

    @return: the contract on one line (str)
    """
    return _folded(CONTRACT.read_text(encoding="utf-8"))


def _carried_file_the_contract_names():
    """The run-relative path of the one file the contract says the map reads.

    @return: "results/<name>" as the contract names it (str)
    """
    match = re.search(r"`([^`]+)` in its `results` folder\. That checked file is "
                      r"the only one the map reads", _contract())
    assert match, "the contract no longer names the one file the map reads"
    return "results/" + match.group(1)


class _Served:
    """A real server over a real explain-capture scan of a copy of the fixture.

    Logic: the boot is the one mapllm performs -- a scan with the explain
    capture on, which stops awaiting the explain stage, then the run loaded
    and served as it stands -- with the server on its own thread and no
    conductor thread, so every later step is one this file takes itself.
    """

    def __init__(self, tmp):
        """Copy the fixture, scan it, and start serving the run.

        @param tmp: a fresh directory for the repository copy and the out folder (Path)
        """
        self.repo = tmp / "repo"
        shutil.copytree(FIXTURE_REPO, self.repo)
        self.plan = orch.plan(str(self.repo), out=str(tmp / "out"), explain_capture=True)
        self.result = orch.run_scan(self.plan)
        self.httpd, self.state = srv.build_server(
            self.plan, self.result, load.load_run(self.result.run_dir), port=0)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    @property
    def run_dir(self):
        """The run folder the server is serving.

        @return: the run directory (Path)
        """
        return Path(self.state.run_dir)

    def page(self):
        """GET / once and hand back the page.

        @return: the served page's text (str)
        """
        conn = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1],
                                          timeout=180)
        try:
            conn.request("GET", "/")
            resp = conn.getresponse()
            body = resp.read().decode("utf-8")
        finally:
            conn.close()
        assert resp.status == 200, (resp.status, body[-800:])
        return body

    def data(self):
        """GET / once and read back the data the page embeds.

        @return: the page's AMBIT_DATA payload (dict)
        """
        match = re.search(r"window\.AMBIT_DATA = (.*?);</script>", self.page(), re.S)
        assert match, "the served page carries no data script"
        return json.loads(match.group(1))

    def close(self):
        """Stop serving and release the port."""
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=10)


@pytest.fixture
def served(tmp_path):
    """One served run for one test, always shut down afterwards."""
    server = _Served(tmp_path)
    try:
        yield server
    finally:
        server.close()


def _explained_texts(data):
    """Every model-written line the page's data carries, cards and rows alike.

    @param data: a page's AMBIT_DATA payload (dict)
    @return: the lines (set of str)
    """
    texts = set()
    for node in data["nodes"]:
        card = (node.get("brief") or {}).get("explained")
        if card:
            texts.add(card)
        for row in (node.get("fns") or []) + (node.get("others") or []):
            if row.get("explained"):
                texts.add(row["explained"])
    return texts


def _land_explain_answers(served):
    """Answer the explain stage through the direct door, then rescan in place.

    Logic: every key the run asked gets its own line and every file of the
    run's graph its own card, each answer carrying that file's sha1 from the
    run's inventory and the producer named once for the whole results file;
    the file is written as results/explain.json in the served run, and the
    run is rescanned into that same folder, as the mapllm conductor does once
    a results file appears.

    @param served: the served run (_Served)
    @return: the answers written, ({uid: card}, {uid: {key: line}}) (tuple)
    """
    run_dir = served.run_dir
    asked = explain_stage.read_asked(run_dir)
    assert asked, "premise: the boot scan wrote no record of the keys it asked"
    keys = sorted((uid, key) for uid, held in asked["asked"].items() for key in held)
    uids = sorted(explain_stage.graph_from_run(str(run_dir), with_capture=True).uids)
    assert keys and len(keys) <= len(LINES) and uids and len(uids) <= len(CARDS), (
        "premise: the fixture asks between one and %d keys over at most %d files; "
        "got %r over %r" % (len(LINES), len(CARDS), keys, uids))
    inventory = json.loads((run_dir / "inventory.json").read_text(encoding="utf-8"))
    sha1 = {entry["path"]: entry["sha1"] for entry in inventory["manifest"]}
    cards = dict(zip(uids, CARDS))
    lines = {}
    for (uid, key), line in zip(keys, LINES):
        lines.setdefault(uid, {})[key] = line
    doc = {"v": 2, "producer": {"tool": PRODUCER},
           "explanations": {uid: {"uid": uid, "sha1": sha1[uid], "purpose": "x",
                                  "does": "x", "must_not": "x", "card": card,
                                  "names": []}
                            for uid, card in cards.items()},
           "definitions": {"explained": {uid: {"sha1": sha1[uid], "lines": held}
                                         for uid, held in lines.items()},
                           "invalid": [], "missing": []}}
    (run_dir / "results" / "explain.json").write_text(
        json.dumps(doc), encoding="utf-8", newline="\n")
    orch.run_scan(served.plan, run_dir=str(run_dir))
    return cards, lines


def _carried(served, written):
    """Read the lines the checking pass kept, from the file the contract names.

    @param served: the served run (_Served)
    @param written: the answers _land_explain_answers wrote (tuple)
    @return: the carried file, its cards and its lines (tuple of dict, dict, dict)
    """
    named = _carried_file_the_contract_names()
    assert named == explain_stage.CARRIED_FILE, (
        "the contract says the map reads %s; the page builder opens %s"
        % (named, explain_stage.CARRIED_FILE))
    doc = json.loads((served.run_dir / named).read_text(encoding="utf-8"))
    cards = {uid: entry["card"] for uid, entry in (doc.get("explanations") or {}).items()
             if entry.get("card")}
    lines = {uid: dict(held.get("lines") or {})
             for uid, held in ((doc.get("definitions") or {}).get("explained") or {}).items()}
    assert (cards, lines) == written, (
        "premise: the checking pass keeps every answer written; refused: %s"
        % json.dumps([doc.get("invalid"), (doc.get("definitions") or {}).get("invalid")]))
    return doc, cards, lines


def test_the_contract_still_names_what_these_pins_hold_the_page_to():
    """The claims are read from the contract, and the file it names is the one
    the page builder opens -- so the words and the page cannot part without
    this failing."""
    text = _contract()
    assert CLAIM_RENDER in text
    assert CLAIM_PLACES in text
    assert _carried_file_the_contract_names() == explain_stage.CARRIED_FILE


def test_the_contract_says_ambit_scan_vocab_also_runs_the_vocab_stage():
    """Each place the contract says when the vocab stage runs names
    `ambit scan --vocab` as well as the config's own vocabulary, and no
    sentence ties the stage to the config alone."""
    text = _contract()
    for claim in CLAIMS_VOCAB_RUNS:
        assert claim in text, claim
    for stale in VOCAB_RUNS_ON_THE_CONFIG_ALONE:
        assert stale not in text, stale


def test_explain_lines_that_land_after_the_first_draw_render_on_the_next_page(served):
    """Contract :13-:15: the explain stage's lines show on the map. The first
    page is drawn before any answer exists; the answers then land in the same
    run folder and are checked in place; the next GET / must carry every card
    and every definition line the checked file holds."""
    assert CLAIM_RENDER in _contract()
    assert not _explained_texts(served.data()), (
        "premise: the first page is drawn before any answer exists")
    written = _land_explain_answers(served)
    _, cards, lines = _carried(served, written)
    expected = set(cards.values()) | {line for held in lines.values() for line in held.values()}
    missing = sorted(expected - _explained_texts(served.data()))
    assert not missing, (
        "the page served after the stage landed lacks %d of %d checked lines: %r"
        % (len(missing), len(expected), missing))


def test_each_line_lands_in_its_own_entry_and_each_card_on_its_file_naming_the_producer(served):
    """Contract :94-:96: a definition's line in that definition's own entry,
    a file's card as its brief, the mark naming the producer recorded for that
    file -- read on the page served after the stage landed in place."""
    assert CLAIM_PLACES in _contract()
    served.page()
    written = _land_explain_answers(served)
    doc, cards, lines = _carried(served, written)
    assert all((doc.get("producers") or {}).get(uid) == PRODUCER for uid in cards), (
        "premise: the checked file records the producer for every answered file")
    nodes = {node["id"]: node for node in served.data()["nodes"]}
    for uid, card in sorted(cards.items()):
        node = nodes[uid]
        assert (node.get("brief") or {}).get("explained") == card, uid
        assert node.get("explained_by") == PRODUCER, uid
    for uid, held in sorted(lines.items()):
        rows = {"%s@%s" % (row["name"], row["line"]): row for row in nodes[uid]["fns"]}
        for key, line in sorted(held.items()):
            assert key in rows, "%s: no entry for %s among %r" % (uid, key, sorted(rows))
            assert rows[key].get("explained") == line, (uid, key)


def test_a_dialect_report_written_after_the_first_draw_reaches_the_next_page(served):
    """The dialect report a finished run writes after its last rescan lands in
    the same run folder; the next GET / must sort the file it names by it."""
    before = {node["id"]: node for node in served.data()["nodes"]}
    assert before[ROUTE_UID]["fam"] != "routes", (
        "premise: the file is sorted by another rule before any report exists")
    (served.run_dir / "product-dialect.json").write_text(
        json.dumps(DIALECT_REPORT), encoding="utf-8", newline="\n")
    after = {node["id"]: node for node in served.data()["nodes"]}
    assert after[ROUTE_UID]["fam"] == "routes"


def test_an_unchanged_run_is_served_without_drawing_again(served, monkeypatch):
    """The page is drawn once while nothing it reads has changed, and once more
    after something lands -- never on every request."""
    draws = []
    real = orch.build_screen

    def counted(*args, **kwargs):
        draws.append(args[0])
        return real(*args, **kwargs)

    monkeypatch.setattr(orch, "build_screen", counted)
    served.page()
    served.page()
    assert len(draws) == 1
    (served.run_dir / "product-dialect.json").write_text(
        json.dumps(DIALECT_REPORT), encoding="utf-8", newline="\n")
    served.page()
    served.page()
    assert len(draws) == 2
