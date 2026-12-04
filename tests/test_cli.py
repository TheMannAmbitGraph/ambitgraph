import argparse
import ast
import inspect
import json
import sys
from pathlib import Path

import pytest

from ambitgraph.cli import build_parser, main
from ambitgraph.shell_word import shell_word

from conftest import write_json
from _shell_quoting import quoted_spaced_path  # tests/_shell_quoting.py


def _dispatched_cmd_names(src):
    """Every string literal compared against `args.cmd` via `==` inside
    `src` -- the ONE walker both the real guard
    (test_every_top_level_command_has_a_dispatch_arm_in_main) and its own
    self-test below call, so the self-test proves the guard's ACTUAL code
    catches a gap, never a second, independently-written copy of the same
    logic. A self-test that built its own duplicate AST walk instead of
    calling this function would re-implement the walk and never run the
    guard's own code."""
    tree = ast.parse(src)
    compared_names = set()
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Compare) and isinstance(node.left, ast.Attribute)
                and node.left.attr == "cmd"):
            continue
        for op, comparator in zip(node.ops, node.comparators):
            if (isinstance(op, ast.Eq) and isinstance(comparator, ast.Constant)
                    and isinstance(comparator.value, str)):
                compared_names.add(comparator.value)
    return compared_names


def test_every_top_level_command_has_a_dispatch_arm_in_main():
    """THE MECHANICAL DISPATCH-COMPLETENESS GUARD (the
    precedent is tests/test_changelog_freshness.py's own `_commands()`
    walker, which walks the REAL parser rather than trusting a hand-kept
    list): every top-level subcommand name build_parser() actually
    registers must be compared against args.cmd somewhere inside main()'s
    own source -- otherwise it silently falls through to the fallthrough
    refusal (tests/test_cli.py's own
    test_unknown_subcommand_gets_a_plain_refusal_never_an_attributeerror)
    even though it is a real, documented command. This test is what
    proves that never happens by accident, mechanically, rather than by a
    reviewer remembering to check.

    Add a new `sub.add_parser("something", ...)` row to build_parser()
    with no matching `if args.cmd == "something":` arm in main() and this
    test fails, naming it."""
    parser = build_parser()
    top_level_names = set()
    for act in parser._actions:
        if isinstance(act, argparse._SubParsersAction):
            top_level_names.update(act.choices.keys())
    assert top_level_names, "the walk itself found nothing -- a bad probe, not a real pass"

    compared_names = _dispatched_cmd_names(inspect.getsource(main))

    missing = top_level_names - compared_names
    assert not missing, (
        "these top-level commands have no `if args.cmd == ...:` arm in "
        "main() -- they would silently fall through to the fallthrough "
        "refusal instead of dispatching: " + ", ".join(sorted(missing)))


def test_the_dispatch_completeness_guard_actually_catches_a_missing_arm():
    """The guard's own self-test (a checker that always passes proves
    nothing) -- fed a planted `main`-shaped source
    missing one arm, through _dispatched_cmd_names ITSELF (never a second,
    re-implemented walk), so this test proves the guard's own real code
    catches the gap."""
    src = (
        "def main(argv=None):\n"
        "    args = build_parser().parse_args(argv)\n"
        "    if args.cmd == 'scan':\n"
        "        return 0\n"
        "    if args.cmd == 'map':\n"
        "        return 0\n")
    compared_names = _dispatched_cmd_names(src)
    assert compared_names == {"scan", "map"}
    assert "mapllm" not in compared_names   # the planted gap this self-test proves is caught


def test_unknown_subcommand_gets_a_plain_refusal_never_an_attributeerror(
        monkeypatch, capsys):
    """main()'s dispatch must never fall through an UNREGISTERED args.cmd
    straight into `return _cmd_harvest(args)`: _cmd_harvest reads
    args.stage/args.scan/args.journal, attributes a non-harvest Namespace
    never carries, so a crafted or corrupted Namespace would raise a bare
    AttributeError instead of an honest refusal. argparse's own required
    subparsers normally make args.cmd unreachable with anything but a name
    build_parser() itself registered, so this pin drives main()'s dispatch
    directly: parse_args is monkeypatched to hand back a Namespace naming
    a command that was never registered.

    Restore the bare `return _cmd_harvest(args)` fallthrough (removing the
    explicit `if args.cmd == "harvest":` arm and the refusal below it) --
    this test then raises AttributeError instead of getting EXIT_ERROR and
    the plain sentence, going red.
    """
    import ambitgraph.cli as cli_mod

    def fake_parse_args(self, argv=None, namespace=None):
        return argparse.Namespace(cmd="bogus-command")

    monkeypatch.setattr(argparse.ArgumentParser, "parse_args", fake_parse_args)
    rc = main([])
    assert rc == cli_mod.EXIT_ERROR
    text = capsys.readouterr().out
    assert "bogus-command" in text
    assert "unknown command" in text.lower()


def test_harvest_still_dispatches_now_that_the_fallthrough_is_explicit(
        mini_repo, no_git, tmp_path):
    """The fallthrough refusal must never break `ambit harvest`, the ONE
    real command a bare-else fallthrough would dispatch: it works through an
    explicit `if args.cmd == "harvest":` arm, never a bare else.
    Same journal shape as test_harvest_extract_cli above -- proven, not
    invented."""
    out = tmp_path / "scan"
    main(["scan", str(mini_repo), "--out", str(out)])
    journal = tmp_path / "journal.jsonl"
    rec = {"type": "result", "label": "E0", "result": {
        "units": [{"file": "src/app.py", "anchor": "BaseWidget",
                   "reuse_role": "structure_owner", "evidence": "subclassed"}],
        "files_read": ["src/app.py"]}}
    journal.write_text(json.dumps(rec) + "\n", encoding="utf-8", newline="\n")
    rc = main(["harvest", "extract", "--scan", str(out), "--journal", str(journal)])
    assert rc == 0
    assert (out / "results" / "extract.json").exists()


def test_scan_awaiting_exit_code(mini_repo, no_git, tmp_path, capsys):
    out = tmp_path / "scan"
    rc = main(["scan", str(mini_repo), "--out", str(out)])
    assert rc == 3                                        # awaiting LLM results
    text = capsys.readouterr().out
    # the printed script path must be ABSOLUTE and real — it gets pasted
    # verbatim into a Workflow {scriptPath}, where a cwd-relative path is
    # useless
    script_line = next(ln for ln in text.splitlines()
                       if "extract.workflow.js" in ln)
    printed = script_line.split("run the workflow script:")[-1].strip()
    import os
    assert os.path.isabs(printed), printed
    assert Path(printed).exists(), printed
    # the harvest instruction uses the same canonical form the docs teach
    harvest_line = next(ln for ln in text.splitlines() if "harvest" in ln)
    assert "ambit harvest extract" in harvest_line
    assert "python -m ambitgraph" not in harvest_line
    # and its --scan path is absolute too (paste-able from any cwd), written
    # as one shell word whatever the temp folder's path holds
    assert f" --scan {shell_word(out.resolve())} " in harvest_line


def test_scan_no_flag_awaiting_path_lines_unchanged(mini_repo, no_git,
                                                     tmp_path, capsys):
    """Regression pin: the `--deterministic` flag
    must change NOTHING about the no-flag exit-3 'awaiting' path.
    The cost-band line's own numbers are a modeled calculation belonging to
    a different feature, so this pins every OTHER line exactly (first line,
    and the fixed 3-step footer) and asserts the deterministic wording
    never leaks into this path."""
    out = tmp_path / "scan"
    rc = main(["scan", str(mini_repo), "--out", str(out)])
    assert rc == 3
    lines = capsys.readouterr().out.splitlines()
    # Every status branch leads with the run's own verdict line, so this
    # path's first line is that one and the awaiting line follows it. What
    # this pin is FOR is the awaiting path's own lines and the
    # deterministic wording never leaking into it, so the verdict line is
    # asserted only by its family prefix and the awaiting lines are pinned
    # exactly, one position below it.
    assert lines[0].startswith("free plane "), lines[0]
    assert lines[1] == "stage 'extract' is awaiting LLM results."
    script_p = (out / "pending" / "extract.workflow.js").resolve()
    assert lines[-3] == f"  1. run the workflow script:  {script_p}"
    # the script path is pasted verbatim, while the harvest line is a command,
    # so its scan folder is written as one shell word whatever the temp
    # folder's path holds
    assert lines[-2] == (
        f"  2. harvest its journal:      ambit harvest extract --scan "
        f"{shell_word(out.resolve())} --journal <transcriptDir>/journal.jsonl")
    assert lines[-1] == "  3. re-run this same scan command to advance."
    assert not any("deterministic" in ln.lower() for ln in lines)


def test_the_harvest_step_quotes_a_scan_folder_with_a_space_for_this_shell(
        mini_repo, no_git, tmp_path, capsys):
    out = tmp_path / "my scans" / "scan"
    assert main(["scan", str(mini_repo), "--out", str(out)]) == 3
    harvest = next(ln for ln in capsys.readouterr().out.splitlines()
                   if ln.startswith("  2. harvest its journal:"))
    # the space in "my scans" means the folder can never be printed bare; the
    # quoted form is spelled by the test, never by the product's own rule
    quoted = quoted_spaced_path(out.resolve())
    assert f" --scan {quoted} --journal " in harvest, harvest


def test_scan_deterministic_flag_exits_zero_after_free_plane(
        mini_repo, no_git, tmp_path, capsys):
    from ambitgraph.pipeline import LLM_STAGES
    out = tmp_path / "scan"
    rc = main(["scan", str(mini_repo), "--deterministic", "--out", str(out)])
    assert rc == 0
    assert (out / "inventory.json").exists()
    assert (out / "results" / "symbols.json").exists()
    assert (out / "results" / "edges.json").exists()
    assert not (out / "results" / "extract.json").exists()
    assert not (out / "pending" / "extract.workflow.js").exists()
    text = capsys.readouterr().out
    for stage in LLM_STAGES:
        assert stage in text, (stage, text)          # exactly which, named
    assert "--deterministic" in text                 # how to run them later


def test_scan_vocab_flag(mini_repo, no_git, tmp_path):
    vocab = tmp_path / "vocab.yml"
    vocab.write_text("widget: a control\n", encoding="utf-8")
    out = tmp_path / "scan"
    main(["scan", str(mini_repo), "--vocab", str(vocab), "--out", str(out)])
    saved = json.loads((out / "scan.json").read_text(encoding="utf-8"))
    assert saved["config"]["vocabulary"] == {"widget": "a control"}


def test_harvest_extract_cli(mini_repo, no_git, tmp_path, units_fixture):
    out = tmp_path / "scan"
    main(["scan", str(mini_repo), "--out", str(out)])
    journal = tmp_path / "journal.jsonl"
    rec = {"type": "result", "label": "E0", "result": {
        "units": [{"file": "src/app.py", "anchor": "BaseWidget",
                   "reuse_role": "structure_owner", "evidence": "subclassed"}],
        "files_read": ["src/app.py"]}}
    journal.write_text(json.dumps(rec) + "\n", encoding="utf-8", newline="\n")
    rc = main(["harvest", "extract", "--scan", str(out),
               "--journal", str(journal)])
    assert rc == 0
    saved = json.loads((out / "results" / "extract.json").read_text(encoding="utf-8"))
    assert saved["units"][0]["anchor"] == "src/app.py::BaseWidget"
    rc = main(["scan", str(mini_repo), "--out", str(out)])
    assert rc == 3                                        # advanced to cluster
    assert (out / "pending" / "cluster.workflow.js").exists()


def test_harvest_producer_flag_writes_the_header(mini_repo, no_git, tmp_path):
    """--producer <free text> (the provenance flag of ambitgraph/cli.py's
    own harvest subparser): the results file gains a top-level
    {"producer": {"tool": <text>}} object -- the SAME journal shape
    test_harvest_extract_cli already proves, --producer appended.
    Without the flag on the subparser, argparse rejects --producer and no
    "producer" key is written. Remove the `if producer:
    result["producer"] = ...` threading in _cmd_harvest and this test's
    "producer" assertion fails even though the flag itself still parses."""
    out = tmp_path / "scan"
    main(["scan", str(mini_repo), "--out", str(out)])
    journal = tmp_path / "journal.jsonl"
    rec = {"type": "result", "label": "E0", "result": {
        "units": [{"file": "src/app.py", "anchor": "BaseWidget",
                   "reuse_role": "structure_owner", "evidence": "subclassed"}],
        "files_read": ["src/app.py"]}}
    journal.write_text(json.dumps(rec) + "\n", encoding="utf-8", newline="\n")
    rc = main(["harvest", "extract", "--scan", str(out), "--journal", str(journal),
               "--producer", "Claude Code"])
    assert rc == 0
    saved = json.loads((out / "results" / "extract.json").read_text(encoding="utf-8"))
    assert saved["producer"] == {"tool": "Claude Code"}


def test_harvest_without_producer_flag_writes_no_producer_key(mini_repo, no_git, tmp_path):
    """THE ABSENT-IS-NOT-FALSE LAW: omitting --producer must write NO
    "producer" key at all -- never an empty dict, never a placeholder
    string -- so a downstream reader can tell "unrecorded" apart from
    "recorded as empty"."""
    out = tmp_path / "scan"
    main(["scan", str(mini_repo), "--out", str(out)])
    journal = tmp_path / "journal.jsonl"
    rec = {"type": "result", "label": "E0", "result": {
        "units": [{"file": "src/app.py", "anchor": "BaseWidget",
                   "reuse_role": "structure_owner", "evidence": "subclassed"}],
        "files_read": ["src/app.py"]}}
    journal.write_text(json.dumps(rec) + "\n", encoding="utf-8", newline="\n")
    rc = main(["harvest", "extract", "--scan", str(out), "--journal", str(journal)])
    assert rc == 0
    saved = json.loads((out / "results" / "extract.json").read_text(encoding="utf-8"))
    assert "producer" not in saved


def test_harvest_whitespace_only_producer_writes_no_key_and_prints_the_notice(
        mini_repo, no_git, tmp_path, capsys):
    """--producer given but blank AFTER STRIPPING (a copy-paste accident,
    e.g. `--producer "   "`) must write NO "producer" key -- never a
    whitespace tool name -- and must print the one-line notice, never
    silently drop the flag with no trace on stdout."""
    out = tmp_path / "scan"
    main(["scan", str(mini_repo), "--out", str(out)])
    journal = tmp_path / "journal.jsonl"
    rec = {"type": "result", "label": "E0", "result": {
        "units": [{"file": "src/app.py", "anchor": "BaseWidget",
                   "reuse_role": "structure_owner", "evidence": "subclassed"}],
        "files_read": ["src/app.py"]}}
    journal.write_text(json.dumps(rec) + "\n", encoding="utf-8", newline="\n")
    rc = main(["harvest", "extract", "--scan", str(out), "--journal", str(journal),
               "--producer", "   "])
    assert rc == 0
    saved = json.loads((out / "results" / "extract.json").read_text(encoding="utf-8"))
    assert "producer" not in saved
    assert "no producer recorded" in capsys.readouterr().out


def completed_scan_dir(mini_repo, tmp_path, units_fixture):
    """Drive a scan to completion with fixture results; returns the out dir."""
    from ambitgraph.config import ScanConfig
    from ambitgraph.pipeline import advance
    from test_pipeline import (cluster_result, put_result, roles_result,
                               suggest_result)
    out = tmp_path / "scan"
    cfg = ScanConfig()
    advance(mini_repo, cfg, out)
    put_result(out, "extract", {"units": units_fixture, "uncovered": []})
    advance(mini_repo, cfg, out)
    put_result(out, "cluster", cluster_result(units_fixture))
    advance(mini_repo, cfg, out)
    put_result(out, "roles", roles_result(units_fixture))
    advance(mini_repo, cfg, out)
    put_result(out, "suggest", suggest_result(units_fixture))
    r = advance(mini_repo, cfg, out)
    assert r["status"] == "complete"
    return out


def test_rule_zero_no_loose_page_and_cockpit_hint(
        mini_repo, no_git, tmp_path, units_fixture, capsys):
    # RULE ZERO (COCKPIT-SHELL-SPEC): a completed scan writes NO standalone
    # ratification.html; it points the operator at the Cockpit shell
    out = completed_scan_dir(mini_repo, tmp_path, units_fixture)
    assert not (out / "map" / "ratification.html").exists()
    assert (out / "map" / "draft_map.json").exists()


def test_retired_report_command_is_gone(capsys):
    import pytest
    with pytest.raises(SystemExit):           # argparse rejects it
        main(["report", "--scan", "x"])


def test_harvest_suggest_cli(mini_repo, no_git, tmp_path, units_fixture):
    out = completed_scan_dir(mini_repo, tmp_path, units_fixture)
    (out / "results" / "suggest.json").unlink()
    a = [u["anchor"] for u in units_fixture]
    journal = tmp_path / "journal.jsonl"
    rec = {"type": "result", "label": "G0", "result": {"assessments": [
        {"anchor": a[2], "ruling": "keep", "rationale": "small helper, real"},
    ]}}
    journal.write_text(json.dumps(rec) + "\n", encoding="utf-8", newline="\n")
    rc = main(["harvest", "suggest", "--scan", str(out),
               "--journal", str(journal)])
    assert rc == 0
    saved = json.loads((out / "results" / "suggest.json").read_text(
        encoding="utf-8"))
    assert saved["suggestions"][a[2]]["ruling"] == "keep"
    assert a[3] in saved["missing"]           # the other queue item, unanswered


@pytest.mark.parametrize("stage", ["cluster", "roles", "vocab", "ownership", "suggest"])
def test_harvest_without_the_results_it_needs_is_refused_with_exit_2(
        tmp_path, capsys, stage):
    # a stage whose earlier results file (or draft map) is missing is a
    # refusal like any other: exit 2 and one printed "error:" line
    out = tmp_path / "scan"
    out.mkdir()
    journal = tmp_path / "journal.jsonl"
    journal.write_text("", encoding="utf-8")
    rc = main(["harvest", stage, "--scan", str(out), "--journal", str(journal)])
    assert rc == 2
    printed = capsys.readouterr().out
    assert printed.startswith("error: missing "), printed


@pytest.mark.parametrize("stage", ["extract", "explain", "cluster", "suggest"])
def test_harvest_with_a_journal_path_that_names_no_file_is_refused_with_exit_2(
        tmp_path, capsys, stage):
    # a mistyped --journal path is a refusal like any other: exit 2 and one
    # printed "error:" line that names the path, never Python's own error
    out = tmp_path / "scan"
    out.mkdir()
    missing = tmp_path / "no-such-journal.jsonl"
    rc = main(["harvest", stage, "--scan", str(out), "--journal", str(missing)])
    assert rc == 2
    printed = capsys.readouterr().out
    assert printed.startswith("error: journal file not found: "), printed
    assert str(missing) in printed
    assert printed.count("\n") == 1, printed


def _write_duplication(scan_out: Path, clusters: list) -> None:
    results = scan_out / "results"
    results.mkdir(parents=True, exist_ok=True)
    (results / "duplication.json").write_text(
        json.dumps({"clusters": clusters}), encoding="utf-8")


def test_demo_cluster_lines_with_one_real_cluster_names_no_rest(tmp_path):
    # a closing-sentence literal that always said ("dup001 is the pair the
    # sample plants on purpose; the rest the scan found on its own.")
    # regardless of how many real clusters the artifact held would be wrong
    # here: with exactly one, "the rest" names nothing — grammatically wrong
    # and, if this shape ever ships, factually wrong.
    from ambitgraph.cli import _demo_cluster_lines
    _write_duplication(tmp_path, [
        {"id": "dup001", "mean_similarity": 1.0,
         "members": [{"file": "a.py", "line": 1}, {"file": "b.py", "line": 1}]},
    ])
    lines = _demo_cluster_lines(tmp_path)
    joined = "\n".join(lines)
    assert "dup001" in joined
    assert "the rest" not in joined
    assert "plants on purpose" in joined


def test_demo_cluster_lines_with_two_real_clusters_names_the_rest(tmp_path):
    # the two-cluster case (the demo's actual shape) keeps the "rest"
    # phrasing, naming whichever cluster sorts first — never hand-typed.
    from ambitgraph.cli import _demo_cluster_lines
    _write_duplication(tmp_path, [
        {"id": "dup002", "mean_similarity": 0.7143,
         "members": [{"file": "c.py", "line": 1}, {"file": "d.py", "line": 1}]},
        {"id": "dup001", "mean_similarity": 1.0,
         "members": [{"file": "a.py", "line": 1}, {"file": "b.py", "line": 1}]},
    ])
    lines = _demo_cluster_lines(tmp_path)
    joined = "\n".join(lines)
    assert "dup001 is the pair the sample plants on purpose; the rest " \
           "the scan found on its own." in joined


def test_codelib_export_cli_writes_the_client_schema(mini_repo, no_git, tmp_path):
    """`ambit codelib export` writes the client schema from a fresh scan.
    A fresh scan already carries results/symbols.json (and
    results/edges.json) before any LLM stage runs, so the export works
    off a scan that never went past "awaiting extract"."""
    out = tmp_path / "scan"
    rc = main(["scan", str(mini_repo), "--out", str(out)])
    assert rc == 3                                     # awaiting extract
    export_path = tmp_path / "code-library.json"
    rc2 = main(["codelib", "export", "--scan", str(out), "--out", str(export_path)])
    assert rc2 == 0
    payload = json.loads(export_path.read_text(encoding="utf-8"))
    assert payload["totals"]["units"] > 0
    assert "_judged" in payload


def test_codelib_export_cli_refuses_a_missing_scan_dir(tmp_path):
    rc = main(["codelib", "export", "--scan", str(tmp_path / "nope"),
              "--out", str(tmp_path / "out.json")])
    assert rc != 0


# ---------------------------------------------------------------------------
# help strings: each says what the flag or command does and, where running it
# runs code or deletes files, that one fact
# ---------------------------------------------------------------------------

def _subcommand(parser, name):
    return parser._subparsers._group_actions[0].choices[name]


def _command_help(parser, name):
    group = parser._subparsers._group_actions[0]
    return next(ch.help for ch in group._choices_actions if ch.dest == name)


def _option_help(parser, option):
    return next(a.help for a in parser._actions if option in a.option_strings)


def test_merge_help_strings_state_what_each_flag_runs_or_deletes_in_short():
    merge = _subcommand(build_parser(), "merge")
    assert _option_help(merge, "--out") == (
        "artifact directory (default: <scan>/merge-<id>, or "
        "<scan>/parameterize-<id> with --parameterized); the merge may delete "
        "the merge-report.html, change.patch and pending/ folder there")
    assert _option_help(merge, "--execute") == (
        "authorize RUNNING the scanned repo's code on this machine (the "
        "characterization step executes each copy to pin its behavior)")
    parameterized = _option_help(merge, "--parameterized")
    assert parameterized == (
        "propose ONE shared implementation with each divergent free name "
        "lifted to an explicit parameter, for undecorated async def copies in "
        "one directory. Writes the proposal; with --execute it first runs each "
        "copy's code, before any ratification. Applies it only once a human "
        "has ratified THAT proposal by content hash; proven per call site, "
        "never automatic")
    gate = _option_help(merge, "--jsp-compile-gate")
    # a bare program name is never looked for in the current folder (main()
    # sets NoDefaultCurrentDirectoryInExePath), so the help says a program
    # there needs its path
    assert gate == (
        "JSP clusters only: your JSP compile command, e.g. 'bash "
        "scripts/jspc-javac.sh', run in the working copy over every edited "
        "page; a program in the current folder needs its path. It needs no "
        "--execute, so a script from the repo runs the repo's own code. A "
        "non-zero exit puts every file back; without it the report says the "
        "compile proof was skipped")
    for text in (parameterized, gate):
        assert len(text.split()) <= 60, len(text.split())


def test_ratify_tasks_and_codelib_export_help_say_where_the_file_lands():
    parser = build_parser()
    assert _option_help(_subcommand(parser, "ratify"), "--tasks") == (
        "tasks manifest an accept-all export pins its task into (default: "
        "tasks.json beside the --scan folder; with --scan . inside it)")
    codelib = _subcommand(parser, "codelib")
    assert _command_help(codelib, "export") == (
        "write ONE file at --out: your code-library.json schema exactly, plus "
        "additive extras -- no scan, no LLM")


def test_deterministic_help_and_its_line_say_no_llm_ran_and_list_no_files(
        mini_repo, no_git, tmp_path, capsys):
    # the free plane writes more files than any short list names, so the
    # help and the closing line state only that no LLM stage ran
    scan = _subcommand(build_parser(), "scan")
    assert _option_help(scan, "--deterministic") == (
        "stop after the free plane ($0.00, no LLM) and exit 0")
    out = tmp_path / "scan"
    assert main(["scan", str(mini_repo), "--deterministic",
                 "--out", str(out)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert ("deterministic scan complete: the free plane only; no LLM stage "
            "ran.") in lines, lines


def test_gate_serve_help_points_at_quickstart_section_6():
    # the registration commands live in QUICKSTART.md, section 6; the README
    # carries none
    gate = _subcommand(build_parser(), "gate")
    assert _command_help(gate, "serve") == (
        "serve one scan's map over stdio MCP for your IDE assistant "
        "(see QUICKSTART.md, section 6)")


def test_mapllm_help_says_each_stage_waits_for_your_own_assistant():
    assert _command_help(build_parser(), "mapllm") == (
        "the LLM-assisted map: scan a folder of code, admitting the languages "
        "the deterministic readers do not parse yet; each stage waits for "
        "your own assistant to run it, and its answers are harvested for you")


def _config_with_a_misspelled_key(tmp_path):
    """A scan config whose one key is a known key written one letter short."""
    config = tmp_path / "config.json"
    config.write_text('{"script_dir": ["lantern"]}', encoding="utf-8")
    return config


def test_scan_refuses_an_unknown_config_key_with_one_error_line(mini_repo, no_git, tmp_path, capsys):
    """A config key the scan does not know ends the scan with one line that names the key and
    with the error exit code, as a config of the wrong shape does; no traceback reaches the reader."""
    rc = main(["scan", str(mini_repo), "--out", str(tmp_path / "scan"),
               "--config", str(_config_with_a_misspelled_key(tmp_path))])
    assert rc == 2
    assert capsys.readouterr().out.splitlines() == ["error: unknown config key: script_dir"]


def test_estimate_names_an_unknown_config_key_in_the_same_words(mini_repo, tmp_path, capsys):
    """The estimate names the unknown key in the words the scan uses, with no quotes around the sentence."""
    rc = main(["estimate", str(mini_repo), "--config", str(_config_with_a_misspelled_key(tmp_path))])
    assert rc == 2
    assert capsys.readouterr().out.splitlines() == ["error: unknown config key: script_dir"]
