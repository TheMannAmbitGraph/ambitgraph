"""The screen's data carries what each file says about itself.

Three layers the run already recorded, none of them guessed: the file's own
opening words, the documents sitting beside it, and the sentence the graph
already knows. They reached a reader on the old library page and reach nobody
today.

RED-first pins:
  * a file whose language the engine READS carries `own` when it has opening
    words, and carries `own` as the empty string when it has none -- the
    honest empty answer is a shipped sentence, not a blank.
  * a file whose language the engine does NOT read carries NO `own` at all.
    This is the trap: `extract_desc` covers twelve extensions, so a blanket
    "nothing written explains this file" would be a false claim about every
    documented Go, Ruby, C#, Rust, Kotlin and Swift file in the repository.
  * `docs` names the documents in the file's own folder, from the scan's own
    enumerated list, and never a document from another folder.
  * `graph` is the sentence explain.graph_sentence writes, and its two counts
    are the counts this same payload carries for that node.
"""
import json

from ambitgraph import explain, langs
from ambitgraph.omniscient_next import build_data


def _write_run(tmp_path, files, includes=(), calls=(), inbound=None,
               skipped=None):
    """Builds a run directory carrying symbols, edges and an inventory.

    Steps: write one symbols row per (uid, desc) pair, the edge sets given,
    and an inventory whose skipped detail lists the documents the scan saw
    and did not index."""
    run = tmp_path / "run-20260916T100000Z"
    (run / "results").mkdir(parents=True)
    (run / "scan.json").write_text('{"repo": "C:/x"}', encoding="utf-8")
    rows = []
    for uid, desc in files:
        row = {"uid": uid, "lines": 7, "lang": "", "symbols": []}
        if desc is not None:
            row["desc"] = desc
        rows.append(row)
    (run / "results" / "symbols.json").write_text(
        json.dumps({"files": rows}), encoding="utf-8")
    (run / "results" / "edges.json").write_text(json.dumps(
        {"engine": "test", "includes": list(includes), "calls": list(calls),
         "inbound": inbound or {}}), encoding="utf-8")
    (run / "inventory.json").write_text(json.dumps(
        {"manifest": [{"path": uid} for uid, _d in files],
         "skipped_detail": skipped or {}}), encoding="utf-8")
    return run


def _ex(tmp_path, **kw):
    """The explanation block per uid, for one built run."""
    data = build_data(str(_write_run(tmp_path, **kw)))
    return {n["id"]: n["ex"] for n in data["nodes"]}


def test_a_file_the_engine_reads_carries_its_own_words(tmp_path):
    ex = _ex(tmp_path, files=[("app/main.py", "Starts the app and nothing else.")])
    assert ex["app/main.py"]["own"] == "Starts the app and nothing else."


def test_a_file_the_engine_reads_with_no_words_says_so(tmp_path):
    """The empty answer is a CLAIM about the reader's code, and it is only
    honest for a language whose opening words the engine actually reads."""
    ex = _ex(tmp_path, files=[("app/main.py", None)])
    assert ex["app/main.py"]["own"] == ""


def test_a_file_the_engine_does_not_read_makes_no_claim(tmp_path):
    """The description reader covers the engine's one covered set. For an
    extension outside it a missing description measures the engine's
    coverage, not the file, so the screen is given nothing to print rather
    than a false absence."""
    uncovered = ("tools/build.lua", "conf/app.yaml", "scripts/run.ps1")
    ex = _ex(tmp_path, files=[(uid, None) for uid in uncovered])
    for uid in uncovered:
        assert "own" not in ex[uid], uid


def test_the_covered_extensions_are_the_ones_the_engine_reads(tmp_path):
    """The page's list is the engine's own covered set, never a second copy
    typed beside it that can drift."""
    assert set(explain.DESC_EXTENSIONS) == set(langs.DESC_COVERED_EXTS)


def test_the_documents_beside_a_file_are_named(tmp_path):
    ex = _ex(tmp_path,
             files=[("app/main.py", "x"), ("other/thing.py", "y")],
             skipped={"extension": ["app/README.md", "app/NOTES.rst",
                                     "other/README.md", "app/logo.png"]})
    assert ex["app/main.py"]["docs"] == ["app/NOTES.rst", "app/README.md"]
    assert ex["other/thing.py"]["docs"] == ["other/README.md"]


def test_a_run_without_an_inventory_names_no_documents(tmp_path):
    """An older or half-written run has no enumerated list. The layer then
    names nothing, which is true, rather than reading a disk to find out."""
    run = _write_run(tmp_path, files=[("app/main.py", "x")])
    (run / "inventory.json").unlink()
    data = build_data(str(run))
    assert data["nodes"][0]["ex"]["docs"] == []


def test_the_sentence_counts_files_even_when_one_file_arrives_twice(tmp_path):
    """The sentence says FILES, so it must count files.

    The run artifact's own `inbound` number counts ROWS: an include, a
    reference and a call from the SAME neighbour each add one. Handing that
    number to a sentence whose words are "N files import or call this one"
    renders three files where one exists. Here one neighbour arrives by two
    different edges, and the sentence must say one file.
    """
    ex = _ex(tmp_path,
             files=[("a.py", "x"), ("b.py", "y")],
             includes=[{"src_file": "a.py", "target_file": "b.py",
                        "resolved": True}],
             calls=[{"caller_unit": "a.py", "callee_unit": "b.py",
                     "n_sites": 3}],
             inbound={"b.py": 2})       # the artifact's own row count
    assert ex["b.py"]["graph"] == explain.graph_sentence(1, 0), ex["b.py"]["graph"]
    assert ex["a.py"]["graph"] == explain.graph_sentence(0, 1), ex["a.py"]["graph"]


def test_the_graph_sentence_uses_this_payloads_own_counts(tmp_path):
    """The sentence and the picture must agree: its two numbers are the
    inbound count and the reach this same payload carries for the node."""
    ex = _ex(tmp_path,
             files=[("a.py", "x"), ("b.py", "y"), ("c.py", "z")],
             includes=[{"src_file": "a.py", "target_file": "b.py",
                        "resolved": True}],
             calls=[{"caller_unit": "a.py", "callee_unit": "c.py",
                     "n_sites": 2}],
             inbound={"b.py": 1, "c.py": 1})
    assert ex["a.py"]["graph"] == explain.graph_sentence(0, 2)
    assert ex["b.py"]["graph"] == explain.graph_sentence(1, 0)
