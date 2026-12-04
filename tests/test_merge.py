"""Safe-merge executor v0. The four-step safety sequence IS the
product: pin behavior with characterization tests (green on current code) →
consolidate into one shared unit → SAME tests green → reviewable artifact
awaiting approval. Everything that PROVES is deterministic and tested here;
the LLM only ever proposes input samples.
"""
import ast
import json
import subprocess
import sys

import pytest

from ambitgraph.merge import (build_merge_report, extract_def, make_test_file,
                              normalize_def, plan_merge, apply_merge,
                              record_outputs, UnparseableSource)


HELPER_A = '''"""Module a."""

def round2(value):
    """Round to cents."""
    return round(value, 2)


def other(x):
    return x
'''

HELPER_B = '''"""Module b."""
import math


def r2(value):
    """Round to cents."""
    return round(value, 2)
'''

DRIFTED = '''def r2(value):
    """Round to cents, but noisy."""
    return round(value, 3)
'''

# the Black/ruff-formatted multi-line signature, where the closing paren
# sits at column 0: a scanner that ends a def at the next non-blank,
# non-indented line would take that closing-paren line for the next
# top-level statement and cut the def off before the colon and the body.
MULTILINE_SIG_A = '''"""Module a."""


def load_widgets(
    store=None,
    config=None,
    add_items=None,
    extra_info=None,
) -> str:
    """Load widgets."""
    return f"ok:{store}"
'''

MULTILINE_SIG_B = '''"""Module b."""
import math


def load_widgets(
    store=None,
    config=None,
    add_items=None,
    extra_info=None,
) -> str:
    """Load widgets."""
    return f"ok:{store}"
'''

# a file that uses syntax the ENGINE's own Python
# can't parse (e.g. PEP 758's unparenthesized multi-exception clause, valid
# on the scanned repo's newer interpreter) must be refused with THAT honest
# diagnosis -- never conflated with "not a module-level function def", which
# blames the wrong thing.
PARSE_FAIL_SRC = '''"""m."""


def load_widgets(
    store=None,
    config=None,
) -> str:
    """Load."""
    return "ok"


def unrelated_helper(x):
    try:
        return int(x)
    except ValueError, TypeError:      # PEP 758 -- a SyntaxError here today
        return None
'''


@pytest.fixture
def merge_repo(tmp_path):
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text(HELPER_A, encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(HELPER_B, encoding="utf-8")
    return repo


CLUSTER = {"id": "dup007", "size": 2, "medoid": "pkg/a.py::round2",
           "mean_similarity": 1.0, "mean_drift": 0.0,
           "members": [
               {"anchor": "pkg/a.py::round2", "file": "pkg/a.py", "line": 3,
                "drift": 0.0},
               {"anchor": "pkg/b.py::r2", "file": "pkg/b.py", "line": 5,
                "drift": 0.0}]}


def test_extract_def_block():
    got = extract_def(HELPER_A, "round2")
    assert got["code"].startswith("def round2(value):")
    assert "return round(value, 2)" in got["code"]
    assert "def other" not in got["code"]        # stops at next top-level def


def test_extract_def_handles_multiline_signature():
    # a def cut off at its closing paren isn't valid Python: the extracted
    # code must compile and carry the closing paren, the return annotation
    # and the body.
    got = extract_def(MULTILINE_SIG_A, "load_widgets")
    assert got is not None
    compile(got["code"], "<test>", "exec")            # must be valid Python
    assert got["code"].startswith("def load_widgets(")
    assert ") -> str:" in got["code"]
    assert 'return f"ok:{store}"' in got["code"]


def test_record_outputs_handles_multiline_signature(tmp_path):
    # end to end: a def cut off at its closing paren would reach
    # _load_fn_from_source -> compile() as an unhandled SyntaxError; this
    # shape must plan and record cleanly.
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text(MULTILINE_SIG_A, encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(MULTILINE_SIG_B, encoding="utf-8")
    cluster = {"id": "dup006", "size": 2,
               "medoid": "pkg/a.py::load_widgets",
               "members": [
                   {"anchor": "pkg/a.py::load_widgets", "file": "pkg/a.py",
                    "line": 4, "drift": 0.0},
                   {"anchor": "pkg/b.py::load_widgets", "file": "pkg/b.py",
                    "line": 5, "drift": 0.0}]}
    plan = plan_merge(cluster, repo)
    assert plan["ok"], plan.get("reason")              # not a false "identical"
    rec = record_outputs(plan, repo, [[]])
    assert rec["ok"], rec.get("reason")
    assert rec["pinned"][0]["output"] == repr("ok:None")


def test_characterization_green_with_multiline_signature(tmp_path):
    # _TEST_TEMPLATE carries its own copy of the extraction, _extract() (the
    # generated test file is self-contained — no ambitgraph import), so the
    # multi-line signature is driven through the generated file as well.
    #
    # pinned on TWO distinct inputs whose
    # output differs by argument, not a constant — a constant-return body
    # would pass step 4 under ANY implementation and prove plumbing only,
    # not real behavioral equivalence.
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text(MULTILINE_SIG_A, encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(MULTILINE_SIG_B, encoding="utf-8")
    cluster = {"id": "dup006", "size": 2,
               "medoid": "pkg/a.py::load_widgets",
               "members": [
                   {"anchor": "pkg/a.py::load_widgets", "file": "pkg/a.py",
                    "line": 4, "drift": 0.0},
                   {"anchor": "pkg/b.py::load_widgets", "file": "pkg/b.py",
                    "line": 5, "drift": 0.0}]}
    plan = plan_merge(cluster, repo)
    assert plan["ok"], plan.get("reason")
    rec = record_outputs(plan, repo, [["h1"], ["h2"]])
    assert rec["ok"], rec.get("reason")
    assert [p["output"] for p in rec["pinned"]] == [repr("ok:h1"), repr("ok:h2")]
    test_code = make_test_file(plan, rec)
    tdir = repo / "tests_ambit"
    tdir.mkdir()
    tfile = tdir / "test_characterize_dup006.py"
    tfile.write_text(test_code, encoding="utf-8", newline="\n")

    rc, out = _run_pytest(repo, tfile)
    assert rc == 0, out                                 # step 1+2: green on CURRENT

    apply_merge(plan, repo)                              # step 3: consolidate
    rc, out = _run_pytest(repo, tfile)
    assert rc == 0, out                                 # step 4: SAME tests green


# extract_def's whole-file
# ast.parse(text) fails for ANY file whose syntax the engine's own Python
# doesn't support (e.g. PEP 758, valid on a scanned repo's newer
# interpreter) -- that is a version gap, not "no such module-level def",
# and must never be reported as one.

def test_extract_def_raises_a_distinct_signal_on_unparseable_source():
    with pytest.raises(UnparseableSource):
        extract_def(PARSE_FAIL_SRC, "load_widgets")


def test_plan_merge_names_parse_failure_not_missing_def(tmp_path):
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text(PARSE_FAIL_SRC, encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(
        PARSE_FAIL_SRC.replace('"""m."""', '"""n."""'), encoding="utf-8")
    cluster = {"id": "dupP", "size": 2, "medoid": "pkg/a.py::load_widgets",
               "members": [
                   {"anchor": "pkg/a.py::load_widgets", "file": "pkg/a.py",
                    "line": 4, "drift": 0.0},
                   {"anchor": "pkg/b.py::load_widgets", "file": "pkg/b.py",
                    "line": 4, "drift": 0.0}]}
    plan = plan_merge(cluster, repo)
    assert not plan["ok"]
    # the function genuinely IS a module-level def; the FILE doesn't parse
    # under this interpreter, so the reason must not blame the def
    assert "not a module-level function def" not in plan["reason"]
    assert "does not parse" in plan["reason"]
    assert "pkg/a.py" in plan["reason"]


def test_record_outputs_names_parse_failure_not_missing_def(merge_repo):
    # a site file can change between plan_merge and record_outputs (the
    # existing defense-in-depth comment) -- including into something this
    # Python cannot even parse; the refusal must say so honestly.
    plan = plan_merge(CLUSTER, merge_repo)
    assert plan["ok"], plan.get("reason")
    (merge_repo / "pkg" / "a.py").write_text(PARSE_FAIL_SRC, encoding="utf-8")
    rec = record_outputs(plan, merge_repo, [[2.345]])
    assert not rec["ok"]
    assert "does not parse" in rec["reason"]


def test_generated_tests_report_parse_failure_in_plain_words(merge_repo):
    # the same distinction inside _TEST_TEMPLATE's own _extract() (the
    # generated file is self-contained -- no ambitgraph import): the
    # generated test reports the parse failure in plain words too.
    plan = plan_merge(CLUSTER, merge_repo)
    rec = record_outputs(plan, merge_repo, [[2.345]])
    test_code = make_test_file(plan, rec)
    tdir = merge_repo / "tests_ambit"
    tdir.mkdir()
    tfile = tdir / "test_characterize_dup007.py"
    tfile.write_text(test_code, encoding="utf-8", newline="\n")
    apply_merge(plan, merge_repo)
    # sabotage: the site file no longer parses under this Python at all
    (merge_repo / "pkg" / "a.py").write_text(PARSE_FAIL_SRC, encoding="utf-8")
    rc, out = _run_pytest(merge_repo, tfile)
    assert rc != 0
    assert "does not parse" in out


# an EMPTY --inputs list must never read as a
# passing characterization -- zero pinned samples proves nothing about
# behavioral equivalence, and record_outputs is the last choke point every
# caller (CLI --inputs file, --journal, direct API use) runs through.

def test_record_outputs_refuses_empty_inputs(merge_repo):
    plan = plan_merge(CLUSTER, merge_repo)
    assert plan["ok"]
    rec = record_outputs(plan, merge_repo, [])
    assert not rec["ok"]
    assert "empty" in rec["reason"].lower() or "no input" in rec["reason"].lower()


def test_cli_merge_refuses_on_empty_inputs_file(tmp_path):
    from ambitgraph.cli import EXIT_ERROR, main
    repo, scan, _ = _cli_merge_fixture(tmp_path)
    inputs = tmp_path / "empty_inputs.json"
    inputs.write_text("[]", encoding="utf-8")
    rc = main(["merge", "--scan", str(scan), "--cluster", "dup007",
               "--repo", str(repo), "--inputs", str(inputs),
               "--demo", "--execute"])
    assert rc == EXIT_ERROR
    # no site file was rewritten and no shared unit was written: a refused
    # merge leaves the working copy as it was
    a_text = (repo / "pkg" / "a.py").read_text(encoding="utf-8")
    assert "def round2" in a_text
    assert not list(repo.glob("pkg/ambit_shared_*.py"))


@pytest.mark.parametrize("flag, said", [("--journal", "journal file not found"),
                                        ("--inputs", "inputs file not found")])
def test_cli_merge_refuses_a_journal_or_inputs_path_that_names_no_file(
        tmp_path, capsys, flag, said):
    # a mistyped --journal or --inputs path is refused in one "error:" line
    # with exit 2, before any copy runs and before the working copy changes
    from ambitgraph.cli import EXIT_ERROR, main
    repo, scan, _ = _cli_merge_fixture(tmp_path)
    missing = tmp_path / "no-such-file.json"
    rc = main(["merge", "--scan", str(scan), "--cluster", "dup007",
               "--repo", str(repo), flag, str(missing),
               "--demo", "--execute"])
    assert rc == EXIT_ERROR
    printed = capsys.readouterr().out
    assert f"error: {said}: " in printed, printed
    assert str(missing) in printed
    a_text = (repo / "pkg" / "a.py").read_text(encoding="utf-8")
    assert "def round2" in a_text
    assert not list(repo.glob("pkg/ambit_shared_*.py"))


def test_normalize_makes_renamed_copies_equal():
    a = extract_def(HELPER_A, "round2")["code"]
    b = extract_def(HELPER_B, "r2")["code"]
    assert normalize_def(a, "round2") == normalize_def(b, "r2")
    assert normalize_def(a, "round2") != normalize_def(DRIFTED, "r2")


def test_plan_merge_identical_copies(merge_repo):
    plan = plan_merge(CLUSTER, merge_repo)
    assert plan["ok"]
    assert plan["canonical"] == "round2"          # the medoid's name
    assert plan["shared_module"] == "pkg/ambit_shared_dup007.py"
    sites = {e["file"]: e for e in plan["edits"]}
    # RELATIVE: resolves wherever the site itself is importable from
    # (the root-dotted form breaks the repo's own app)
    assert "from .ambit_shared_dup007 import round2" in \
        sites["pkg/a.py"]["replacement"]
    assert "import round2 as r2" in sites["pkg/b.py"]["replacement"]


# the harvest emits SIGNATURE-style hooks
# ("def fetch_rows(query, many=False)"), not bare names — the planner must
# parse the function NAME out of any function-style hook, and keep refusing
# hooks that are not function defs at all (prose descriptions).

SIG_CLUSTER = {"id": "dup043", "size": 2,
               "medoid": "pkg/a.py::def round2(value)",
               "mean_similarity": 1.0, "mean_drift": 0.0,
               "members": [
                   {"anchor": "pkg/a.py::def round2(value)",
                    "file": "pkg/a.py", "line": 3, "drift": 0.0},
                   {"anchor": "pkg/b.py::def r2(value)",
                    "file": "pkg/b.py", "line": 5, "drift": 0.0}]}


def test_plan_merge_parses_signature_style_hooks(merge_repo):
    plan = plan_merge(SIG_CLUSTER, merge_repo)
    assert plan["ok"], plan.get("reason")
    assert plan["canonical"] == "round2"
    assert [mm["name"] for mm in plan["members"]] == ["round2", "r2"]


def test_plan_merge_still_refuses_prose_hooks(merge_repo):
    prose = {"id": "dup005", "size": 2, "medoid": "pkg/a.py::main sync loop "
                                                  "(PAGE-sized slice)",
             "members": [
                 {"anchor": "pkg/a.py::main sync loop (PAGE-sized slice)",
                  "file": "pkg/a.py", "line": 3, "drift": 0.0},
                 {"anchor": "pkg/b.py::retry-on-save try/except",
                  "file": "pkg/b.py", "line": 5, "drift": 0.0}]}
    plan = plan_merge(prose, merge_repo)
    assert not plan["ok"]
    assert "not a module-level function def" in plan["reason"]


def test_plan_refuses_drifted_copies(merge_repo):
    (merge_repo / "pkg" / "b.py").write_text(DRIFTED, encoding="utf-8")
    cluster = json.loads(json.dumps(CLUSTER))
    cluster["members"][1]["line"] = 1
    plan = plan_merge(cluster, merge_repo)
    assert not plan["ok"]
    assert "not identical" in plan["reason"]
    # the refusal names the honest v0 scope: no silent guessing
    assert "human-reviewed" in plan["reason"]


def test_record_outputs_pins_and_cross_checks(merge_repo):
    plan = plan_merge(CLUSTER, merge_repo)
    rec = record_outputs(plan, merge_repo, [[2.345], [0.1], [-1.005]])
    assert rec["ok"]
    assert rec["pinned"][0]["output"] == repr(round(2.345, 2))
    # every copy agreed on every sample — that agreement is product evidence
    assert rec["agreement"] == "2 copies agree on 3 sampled inputs"


def test_record_outputs_degrades_in_plain_words_on_uncompilable_code(
        merge_repo, monkeypatch):
    # defense in depth: if extraction ever produced code that cannot
    # compile, record_outputs must refuse in plain words — never let a raw
    # traceback ("SyntaxError: '(' was never closed") reach the CLI's top
    # level uncaught. Isolated from extract_def itself via monkeypatch so
    # this proves the record_outputs-level guard, independent of whether
    # extract_def is currently correct.
    plan = plan_merge(CLUSTER, merge_repo)
    assert plan["ok"]
    import ambitgraph.merge as merge_mod
    monkeypatch.setattr(merge_mod, "extract_def",
                        lambda text, name, hint_line=None:
                        {"start": 0, "end": 1, "code": f"def {name}(\n"})
    rec = record_outputs(plan, merge_repo, [[2.345]])
    assert not rec["ok"]
    assert "does not compile" in rec["reason"]
    assert "human-reviewed" in rec["reason"] or "refus" in rec["reason"]


def test_record_outputs_degrades_in_plain_words_when_extraction_fails(
        merge_repo, monkeypatch):
    # the sibling gap: a site file that changed between planning
    # and recording (so its function can no longer be found at all) must
    # also refuse cleanly, not crash on block["code"] against None.
    plan = plan_merge(CLUSTER, merge_repo)
    assert plan["ok"]
    import ambitgraph.merge as merge_mod
    monkeypatch.setattr(merge_mod, "extract_def",
                        lambda text, name, hint_line=None: None)
    rec = record_outputs(plan, merge_repo, [[2.345]])
    assert not rec["ok"]
    assert rec["reason"]


def test_record_outputs_refuses_disagreement(merge_repo):
    (merge_repo / "pkg" / "b.py").write_text(
        HELPER_B.replace("round(value, 2)", "round(value, 3)"),
        encoding="utf-8")
    plan = plan_merge(CLUSTER, merge_repo)          # bodies now differ
    assert not plan["ok"]                           # refused upstream already


def _run_pytest(repo, test_path):
    r = subprocess.run([sys.executable, "-m", "pytest", "-q",
                        str(test_path)], cwd=str(repo),
                       capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def test_characterization_green_before_and_after_merge(merge_repo):
    plan = plan_merge(CLUSTER, merge_repo)
    rec = record_outputs(plan, merge_repo, [[2.345], [0.1]])
    test_code = make_test_file(plan, rec)
    tdir = merge_repo / "tests_ambit"
    tdir.mkdir()
    tfile = tdir / "test_characterize_dup007.py"
    tfile.write_text(test_code, encoding="utf-8", newline="\n")

    rc, out = _run_pytest(merge_repo, tfile)
    assert rc == 0, out                             # step 1+2: green on CURRENT

    apply_merge(plan, merge_repo)                   # step 3: consolidate
    shared = merge_repo / "pkg" / "ambit_shared_dup007.py"
    assert shared.exists()
    assert "def round2(value):" in shared.read_text(encoding="utf-8")
    a_text = (merge_repo / "pkg" / "a.py").read_text(encoding="utf-8")
    assert "def round2" not in a_text               # site now delegates
    assert "from .ambit_shared_dup007 import round2" in a_text
    assert "def other" in a_text                    # neighbors untouched

    rc, out = _run_pytest(merge_repo, tfile)
    assert rc == 0, out                             # step 4: SAME tests green


def test_apply_merge_preserves_crlf_in_untouched_lines(merge_repo):
    """apply_merge must not translate newlines wholesale when writing an
    edited file back: only the edited span may change. An untouched line
    keeps its original ending byte-for-byte, and the file still parses."""
    (merge_repo / "pkg" / "a.py").write_bytes(
        HELPER_A.replace("\n", "\r\n").encode("utf-8"))
    (merge_repo / "pkg" / "b.py").write_bytes(
        HELPER_B.replace("\n", "\r\n").encode("utf-8"))

    plan = plan_merge(CLUSTER, merge_repo)
    apply_merge(plan, merge_repo)

    a_bytes = (merge_repo / "pkg" / "a.py").read_bytes()
    assert b"def other(x):\r\n    return x\r\n" in a_bytes   # untouched, kept
    assert ast.parse(a_bytes.decode("utf-8"))                # still valid


# a consolidation import dotted through a directory like WEB-INF
# ("from WEB-INF.scripts.ambit_shared_dup043 import round2") is not valid
# Python: WEB-INF is not a Python identifier, so the edited script would
# crash at its first real run, while tests that model the import
# statically, without compiling the edited file, would stay GREEN.
# Two guards close the class: (a) the planner emits a same-directory sibling
# import when the dotted path is unimportable, and refuses honestly when no
# valid import exists; (b) the generated tests compile every edited file, so
# a bad import turns step 4 red and the executor auto-restores.

def _webinf_repo(tmp_path):
    repo = tmp_path / "repo2"
    d = repo / "WEB-INF" / "scripts"
    d.mkdir(parents=True)
    (d / "a.py").write_text(HELPER_A, encoding="utf-8")
    (d / "b.py").write_text(HELPER_B, encoding="utf-8")
    return repo


WEBINF_CLUSTER = {"id": "dup043", "size": 2,
                  "medoid": "WEB-INF/scripts/a.py::round2",
                  "members": [
                      {"anchor": "WEB-INF/scripts/a.py::round2",
                       "file": "WEB-INF/scripts/a.py", "line": 3, "drift": 0.0},
                      {"anchor": "WEB-INF/scripts/b.py::r2",
                       "file": "WEB-INF/scripts/b.py", "line": 5,
                       "drift": 0.0}]}


def test_plan_sibling_import_when_dotted_path_is_invalid(tmp_path):
    repo = _webinf_repo(tmp_path)
    plan = plan_merge(WEBINF_CLUSTER, repo)
    assert plan["ok"], plan.get("reason")
    assert plan["shared_module"] == "WEB-INF/scripts/ambit_shared_dup043.py"
    assert plan["shared_module_import"] == "ambit_shared_dup043"
    sites = {e["file"]: e for e in plan["edits"]}
    assert sites["WEB-INF/scripts/a.py"]["replacement"] == \
        "from ambit_shared_dup043 import round2"
    assert sites["WEB-INF/scripts/b.py"]["replacement"] == \
        "from ambit_shared_dup043 import round2 as r2"


def test_plan_refuses_when_no_valid_import_exists(tmp_path):
    repo = tmp_path / "repo3"
    (repo / "WEB-INF" / "scripts").mkdir(parents=True)
    (repo / "WEB-INF" / "other").mkdir(parents=True)
    (repo / "WEB-INF" / "scripts" / "a.py").write_text(HELPER_A,
                                                       encoding="utf-8")
    (repo / "WEB-INF" / "other" / "b.py").write_text(HELPER_B,
                                                     encoding="utf-8")
    cluster = {"id": "dup099", "size": 2,
               "medoid": "WEB-INF/scripts/a.py::round2",
               "members": [
                   {"anchor": "WEB-INF/scripts/a.py::round2",
                    "file": "WEB-INF/scripts/a.py", "line": 3, "drift": 0.0},
                   {"anchor": "WEB-INF/other/b.py::r2",
                    "file": "WEB-INF/other/b.py", "line": 5, "drift": 0.0}]}
    plan = plan_merge(cluster, repo)
    assert not plan["ok"]
    assert "import" in plan["reason"]
    assert "human-reviewed" in plan["reason"]


def test_generated_tests_catch_a_broken_edited_file(merge_repo):
    plan = plan_merge(CLUSTER, merge_repo)
    rec = record_outputs(plan, merge_repo, [[2.345]])
    test_code = make_test_file(plan, rec)
    tdir = merge_repo / "tests_ambit"
    tdir.mkdir()
    tfile = tdir / "test_characterize_dup007.py"
    tfile.write_text(test_code, encoding="utf-8", newline="\n")
    apply_merge(plan, merge_repo)
    rc, out = _run_pytest(merge_repo, tfile)
    assert rc == 0, out
    # sabotage: an unimportable import line, dotted through WEB-INF
    a = merge_repo / "pkg" / "a.py"
    a.write_text(a.read_text(encoding="utf-8").replace(
        "from .ambit_shared_dup007 import round2",
        "from pkg.WEB-INF.ambit_shared_dup007 import round2"),
        encoding="utf-8")
    rc, out = _run_pytest(merge_repo, tfile)
    assert rc != 0, ("generated tests stayed green on a file that cannot "
                     "even compile — the false-green hole is open")


def test_generated_sync_test_catches_a_broken_delegation_import(merge_repo):
    # the generated test's delegation check must bind the import's MODULE,
    # not only its symbol: a check that captures the module and then ignores
    # it lets ANY import of a symbol with the right name, from ANY module,
    # satisfy it. A consolidation import that points at a different module
    # entirely — a bad rewrite, a hand-edit, a stale import left by another
    # tool — would then stay green while the test quietly loaded the
    # behavior from a shared unit the site was never wired to.
    plan = plan_merge(CLUSTER, merge_repo)
    assert plan["ok"], plan.get("reason")
    rec = record_outputs(plan, merge_repo, [[2.345], [0.1]])
    assert rec["ok"], rec.get("reason")
    test_code = make_test_file(plan, rec)
    tdir = merge_repo / "tests_ambit"
    tdir.mkdir()
    tfile = tdir / "test_characterize_dup007.py"
    tfile.write_text(test_code, encoding="utf-8", newline="\n")
    apply_merge(plan, merge_repo)
    rc, out = _run_pytest(merge_repo, tfile)
    assert rc == 0, out

    edits = {e["file"]: e for e in plan["edits"]}
    b = merge_repo / "pkg" / "b.py"
    b.write_text(b.read_text(encoding="utf-8").replace(
        edits["pkg/b.py"]["replacement"],
        "from pkg.somewhere_else import round2 as r2"), encoding="utf-8")
    rc, out = _run_pytest(merge_repo, tfile)
    assert rc != 0, ("the generated characterization stayed green when the "
                     "delegation import pointed at a different module")


def test_generated_sync_test_catches_a_delegation_import_of_another_symbol(
        merge_repo):
    # the other half: right module, WRONG symbol — `from .shared import
    # something_else as r2` must turn the generated test red as well.
    plan = plan_merge(CLUSTER, merge_repo)
    rec = record_outputs(plan, merge_repo, [[2.345], [0.1]])
    test_code = make_test_file(plan, rec)
    tdir = merge_repo / "tests_ambit"
    tdir.mkdir()
    tfile = tdir / "test_characterize_dup007.py"
    tfile.write_text(test_code, encoding="utf-8", newline="\n")
    apply_merge(plan, merge_repo)
    assert _run_pytest(merge_repo, tfile)[0] == 0

    edits = {e["file"]: e for e in plan["edits"]}
    b = merge_repo / "pkg" / "b.py"
    b.write_text(b.read_text(encoding="utf-8").replace(
        edits["pkg/b.py"]["replacement"],
        "from .ambit_shared_dup007 import something_else as r2"),
        encoding="utf-8")
    rc, out = _run_pytest(merge_repo, tfile)
    assert rc != 0, ("the generated characterization stayed green when the "
                     "delegation import named a different symbol")


def test_merge_report_shows_the_four_steps(merge_repo):
    plan = plan_merge(CLUSTER, merge_repo)
    rec = record_outputs(plan, merge_repo, [[2.345]])
    steps = [
        {"n": 1, "title": "tests pin today's behavior",
         "status": "pass", "evidence": "2 tests collected"},
        {"n": 2, "title": "green on your current code",
         "status": "pass", "evidence": "2 passed"},
        {"n": 3, "title": "copies consolidated into one shared unit",
         "status": "done", "evidence": "pkg/ambit_shared_dup007.py"},
        {"n": 4, "title": "the SAME tests pass on the shared unit",
         "status": "pass", "evidence": "2 passed"},
    ]
    html = build_merge_report(CLUSTER, plan, rec, steps,
                              diff_text="--- a/pkg/a.py\n+++ b/pkg/a.py",
                              ratified=False)
    for marker in ("dup007", "pin", "current code", "one shared unit",
                   "SAME tests", "reviewable", "awaiting your approval"):
        assert marker in html, marker
    assert html.count('class="step') >= 4
    assert "--- a/pkg/a.py" in html
    # honesty: an unratified cluster is labeled a demo, loudly
    assert "NOT been ratified" in html
    assert "demo" in html.lower()
    # the banner names the screen a reviewer really rules on
    assert "ratified on the Cockpit's Audits → Ratify screen." in html
    assert "ratification page" not in html
    # fear language + reversibility
    assert "delete" not in html.lower()
    assert "revert" in html.lower()
    # self-contained, escaped
    for banned in ("http://", "https://", "src=", "@import"):
        assert banned not in html, banned


def _cli_merge_fixture(tmp_path):
    """A scan dir + repo + inputs file wired for a full CLI merge run."""
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "a.py").write_text(HELPER_A, encoding="utf-8")
    (repo / "pkg" / "b.py").write_text(HELPER_B, encoding="utf-8")
    scan = tmp_path / "scan"
    (scan / "results").mkdir(parents=True)
    (scan / "results" / "duplication.json").write_text(
        json.dumps({"clusters": [CLUSTER]}), encoding="utf-8")
    inputs = tmp_path / "inputs.json"
    inputs.write_text(json.dumps([[2.345], [0.1]]), encoding="utf-8")
    return repo, scan, inputs


def test_cli_merge_accepts_a_relative_repo_path(tmp_path, monkeypatch,
                                                capsys):
    # The QUICKSTART's own '--repo sample' relative form: the generated
    # test path must not be relative to the INVOKER's cwd, since pytest runs
    # with its cwd inside the repo, where such a path names no file
    from ambitgraph.cli import main
    repo, scan, inputs = _cli_merge_fixture(tmp_path)
    monkeypatch.chdir(tmp_path)
    rc = main(["merge", "--scan", "scan", "--cluster", "dup007",
               "--repo", "repo", "--inputs", str(inputs),
               "--demo", "--execute"])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert (scan / "merge-dup007" / "change.patch").exists()
    # the completion printout's paths are absolute too: never a mix of
    # relative (report, patch) and absolute (tests) in one message
    import os
    done = next(ln for ln in out.splitlines()
                if "safe merge complete" in ln)
    assert os.path.isabs(done.split("safe merge complete:")[-1].strip())
    detail = next(ln for ln in out.splitlines() if "patch:" in ln)
    patch_part = detail.split("patch:")[-1].split("·")[0].strip()
    assert os.path.isabs(patch_part), patch_part


def test_cli_merge_writes_the_merged_map_record(tmp_path):
    # merge state must survive delta re-scans: a green merge writes its
    # anchor-keyed record into map/merged_map.json
    from ambitgraph.cli import main
    repo, scan, inputs = _cli_merge_fixture(tmp_path)
    rc = main(["merge", "--scan", str(scan), "--cluster", "dup007",
               "--repo", str(repo), "--inputs", str(inputs),
               "--demo", "--execute"])
    assert rc == 0
    mm = json.loads((scan / "map" / "merged_map.json")
                    .read_text(encoding="utf-8"))
    [rec] = mm["clusters"]
    assert rec["cluster_id"] == "dup007"
    assert rec["status"] == "built"
    assert rec["member_anchors"] == sorted(
        m["anchor"] for m in CLUSTER["members"])


def test_cli_merge_clears_pending_dir_on_success(tmp_path):
    # A completed merge must not leave its step-0 pending/ dir (the consumed
    # characterize.workflow.js) behind next to the change set
    from ambitgraph.cli import main
    repo, scan, inputs = _cli_merge_fixture(tmp_path)
    pend = scan / "merge-dup007" / "pending"
    pend.mkdir(parents=True)
    (pend / "characterize.workflow.js").write_text("// spent\n",
                                                   encoding="utf-8")
    rc = main(["merge", "--scan", str(scan), "--cluster", "dup007",
               "--repo", str(repo), "--inputs", str(inputs),
               "--demo", "--execute"])
    assert rc == 0
    assert (scan / "merge-dup007" / "change.patch").exists()
    assert not pend.exists()          # the reviewable change set is all that stays


def test_cli_merge_refusal_names_what_remains(tmp_path, monkeypatch,
                                              capsys):
    # a refusal after the characterization test file is written must not
    # print "nothing was changed": the message matches the observable state
    # (the test file IS the authorized
    # leave-behind; the CODE is what stays untouched)
    import subprocess as sp
    from ambitgraph.cli import main
    repo, scan, inputs = _cli_merge_fixture(tmp_path)

    real_run = sp.run

    def failing_pytest(cmd, **kw):
        if "-m" in cmd and "pytest" in cmd:
            class R:
                returncode = 1
                stdout = "1 failed in 0.01s"
                stderr = ""
            return R()
        return real_run(cmd, **kw)

    monkeypatch.setattr(sp, "run", failing_pytest)
    rc = main(["merge", "--scan", str(scan), "--cluster", "dup007",
               "--repo", str(repo), "--inputs", str(inputs),
               "--demo", "--execute"])
    out = capsys.readouterr().out
    assert rc == 2
    assert "nothing was changed" not in out
    assert "code is untouched" in out
    assert "tests_ambit" in out          # says where the test file remains
    assert (repo / "tests_ambit" / "test_characterize_dup007.py").exists()


def test_cli_merge_step0_prints_an_absolute_script_path(tmp_path,
                                                        monkeypatch,
                                                        capsys):
    # The scan pauses and the merge's step-0 pause both print absolute
    # workflow-script paths — one paste-into-{scriptPath} contract, both
    # sites pinned
    import os
    from pathlib import Path
    from ambitgraph.cli import main
    repo, scan, _ = _cli_merge_fixture(tmp_path)
    monkeypatch.chdir(tmp_path)
    rc = main(["merge", "--scan", "scan", "--cluster", "dup007",
               "--repo", "repo", "--demo"])
    out = capsys.readouterr().out
    assert rc == 3, out
    # the banner uses the same name the docs and the script file use
    # ("characterize"); it is found by CONTENT, not line index, since the
    # staleness gate prints a "could not verify" note above the banner on
    # a scan with no inventory manifest
    banner = next(ln for ln in out.splitlines() if "STEP 0" in ln.upper()
                  or "characterize" in ln)
    assert "characterize" in banner
    line = next(ln for ln in out.splitlines()
                if "characterize.workflow.js" in ln)
    printed = line.split("run the workflow script:")[-1].strip()
    assert os.path.isabs(printed), printed
    assert Path(printed).exists(), printed




def test_plan_refuses_a_keyword_directory_in_a_cross_dir_cluster(tmp_path):
    # 'class'.isidentifier() is True, so an identifier check alone would
    # pass a directory named like a Python KEYWORD and produce
    # `from class.sub.ambit_shared_... import` — unparseable, failing deep in
    # step 4; the planner refuses it upfront instead, as it refuses the
    # WEB-INF case, from the same decision tree
    repo = tmp_path / "repokw"
    (repo / "class" / "sub").mkdir(parents=True)
    (repo / "other").mkdir()
    (repo / "class" / "sub" / "a.py").write_text(HELPER_A, encoding="utf-8")
    (repo / "other" / "b.py").write_text(HELPER_B, encoding="utf-8")
    cluster = {"id": "dupkw", "size": 2,
               "medoid": "class/sub/a.py::round2",
               "members": [
                   {"anchor": "class/sub/a.py::round2",
                    "file": "class/sub/a.py", "line": 3, "drift": 0.0},
                   {"anchor": "other/b.py::r2", "file": "other/b.py",
                    "line": 5, "drift": 0.0}]}
    plan = plan_merge(cluster, repo)
    assert not plan["ok"]
    assert "import" in plan["reason"]
    assert "human-reviewed" in plan["reason"]


def test_cross_directory_cluster_gets_the_root_dotted_import(tmp_path):
    # the import tree's third branch (copies span package dirs) — pinned
    # end to end: plan, emitted form, apply, and the root-anchored gate
    # universe still resolving
    repo = tmp_path / "repoxd"
    (repo / "pkga").mkdir(parents=True)
    (repo / "pkgb").mkdir()
    (repo / "pkga" / "a.py").write_text(HELPER_A, encoding="utf-8")
    (repo / "pkgb" / "b.py").write_text(HELPER_B, encoding="utf-8")
    cluster = {"id": "dupxd", "size": 2, "medoid": "pkga/a.py::round2",
               "members": [
                   {"anchor": "pkga/a.py::round2", "file": "pkga/a.py",
                    "line": 3, "drift": 0.0},
                   {"anchor": "pkgb/b.py::r2", "file": "pkgb/b.py",
                    "line": 5, "drift": 0.0}]}
    plan = plan_merge(cluster, repo)
    assert plan["ok"], plan.get("reason")
    assert plan["shared_module"] == "pkga/ambit_shared_dupxd.py"
    sites = {e["file"]: e for e in plan["edits"]}
    assert "from pkga.ambit_shared_dupxd import round2" in \
        sites["pkga/a.py"]["replacement"]
    assert "from pkga.ambit_shared_dupxd import round2 as r2" in \
        sites["pkgb/b.py"]["replacement"]
    apply_merge(plan, repo)
    r = subprocess.run([sys.executable, "-c",
                        "import pkga.a as a; print(a.round2(2.345))"],
                       cwd=str(repo), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
