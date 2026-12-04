"""`ambit doctor`: an environment self-check that a stranger runs
FIRST. Every check reports OK / WARN / FAIL, and every non-OK names its
fix in a plain sentence. A missing hard requirement fails the command
(exit 1); a missing OPTIONAL capability warns but never blocks the happy
path (the deterministic scan needs no git).
"""
from ambitgraph import doctor
from ambitgraph.cli import main


def by_name(checks):
    return {c["name"]: c for c in checks}


def test_every_check_has_a_status_and_nonok_names_a_fix():
    checks = doctor.run_checks()
    assert checks, "doctor produced no checks"
    for c in checks:
        assert c["status"] in ("OK", "WARN", "FAIL"), c
        assert c["detail"], c
        if c["status"] != "OK":
            assert c.get("fix"), f"{c['name']} is {c['status']} with no fix"


def test_python_and_pyyaml_are_hard_requirements_and_pass_here():
    checks = by_name(doctor.run_checks())
    # this test IS running under a supported interpreter with pyyaml
    # installed
    assert checks["python"]["status"] == "OK"
    assert checks["python"]["required"] is True
    assert checks["pyyaml"]["status"] == "OK"
    assert checks["pyyaml"]["required"] is True


def test_git_is_optional_never_hard_fail():
    checks = by_name(doctor.run_checks())
    assert checks["git"]["required"] is False
    # an optional capability is never FAIL
    assert checks["git"]["status"] in ("OK", "WARN")


def test_without_git_the_line_says_untracked_and_ignored_files_are_read_too(
        monkeypatch):
    # without git the scan walks the folder, so the warning says plainly
    # that files git would leave out are read as well
    monkeypatch.setattr(doctor.shutil, "which", lambda name: None)
    check = by_name(doctor.run_checks())["git"]
    assert check["status"] == "WARN"
    assert check["detail"] == ("git not found — the scan walks the folder instead, "
                               "so untracked and .gitignore'd files are read too")
    assert check["fix"]


def test_doctor_checks_no_package_that_no_ambit_command_needs(monkeypatch):
    # no ambit command needs Playwright, so doctor neither imports it nor
    # reports a line for it
    import builtins
    imported = []
    real_import = builtins.__import__

    def recording_import(name, *args, **kwargs):
        imported.append(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", recording_import)
    checks = doctor.run_checks()
    monkeypatch.setattr(builtins, "__import__", real_import)
    assert not any(n.split(".")[0] == "playwright" for n in imported), imported
    assert all("playwright" not in c["name"].lower() for c in checks), checks
    assert "playwright" not in doctor.format_report(checks).lower()
    assert "playwright" not in (doctor.__doc__ or "").lower()


def test_pytest_is_checked_for_the_merge_gate(monkeypatch):
    # the merge's characterization gate
    # needs pytest, which `pip install -e .` does not bring — doctor must
    # surface that BEFORE the newcomer hits a dead stop at the merge
    checks = by_name(doctor.run_checks())
    assert checks["pytest"]["required"] is False
    assert checks["pytest"]["status"] == "OK"        # present in this env
    assert "merge" in checks["pytest"]["detail"].lower()
    # and absent -> WARN with the install fix named
    import sys as _sys
    monkeypatch.setitem(_sys.modules, "pytest", None)
    missing = by_name(doctor.run_checks())["pytest"]
    assert missing["status"] == "WARN"
    assert "pip install pytest" in missing["fix"]


def test_the_install_fix_lines_quote_with_double_quotes(monkeypatch):
    # cmd.exe reads single quotes as text, so the `<` and `>` inside them
    # become redirections; double quotes are quotes in cmd.exe, PowerShell
    # and POSIX shells alike
    import sys as _sys
    monkeypatch.setitem(_sys.modules, "pytest", None)
    monkeypatch.setitem(_sys.modules, "mcp", None)
    checks = by_name(doctor.run_checks())
    assert checks["pytest"]["fix"] == ('pip install pytest  (or, from a source '
                                       'checkout: pip install -e ".[dev]")')
    assert checks["gate (MCP server)"]["fix"] == ('pip install "mcp>=1.2,<2"  '
                                                  '(the [gate] extra)')
    assert all("'" not in (c.get("fix") or "") for c in checks.values())


def test_gate_line_points_at_the_section_that_has_the_registration_commands(
        monkeypatch):
    # with mcp present, the gate line sends the reader to the registration
    # commands; it must name the file and section that carry them, and that
    # section must carry them
    import sys as _sys
    import types
    from pathlib import Path
    monkeypatch.setitem(_sys.modules, "mcp", types.ModuleType("mcp"))
    present = by_name(doctor.run_checks())["gate (MCP server)"]
    assert present["status"] == "OK", present
    assert "QUICKSTART.md, section 6" in present["detail"], present
    assert "README" not in present["detail"], present
    quickstart = (Path(__file__).resolve().parents[1]
                  / "QUICKSTART.md").read_text(encoding="utf-8")
    section = quickstart.split("\n## 6.", 1)[1].split("\n## ", 1)[0]
    assert "claude mcp add ambit-gate" in section


def test_llm_stage_check_is_honest_not_a_fake_key_probe():
    # the engine NEVER calls a paid API itself — the LLM stages run as
    # emitted Workflow scripts. doctor must SAY that, not fake a key check.
    checks = by_name(doctor.run_checks())
    c = checks["llm-stages"]
    assert c["required"] is False
    assert "workflow" in c["detail"].lower()
    assert "key" not in c["detail"].lower() or "no api key" in \
        c["detail"].lower()


def test_writable_out_check_respects_a_given_dir(tmp_path):
    good = by_name(doctor.run_checks(out_dir=tmp_path))["writable-out"]
    assert good["status"] == "OK"
    # a path under a file (impossible to mkdir) fails with a fix
    (tmp_path / "afile").write_text("x", encoding="utf-8")
    bad = by_name(doctor.run_checks(out_dir=tmp_path / "afile" / "sub"))
    assert bad["writable-out"]["status"] == "FAIL"
    assert bad["writable-out"]["fix"]


def test_format_report_generated_output_exact_lines():
    # the doctor's report IS generated output — the test pins the exact
    # lines it generates, never "it probably prints something reasonable"
    checks = [
        {"name": "python", "status": "OK", "required": True,
         "detail": "Python 3.12.0 (>= 3.11 required)"},
        {"name": "git", "status": "WARN", "required": False,
         "detail": "git not found", "fix": "install git"},
        {"name": "pyyaml", "status": "FAIL", "required": True,
         "detail": "PyYAML is not installed", "fix": "pip install pyyaml"},
    ]
    out = doctor.format_report(checks).splitlines()
    assert out[0] == "[OK  ] python: Python 3.12.0 (>= 3.11 required)"
    assert out[1] == "[WARN] git (optional): git not found"
    assert out[2] == "        fix: install git"
    assert out[3] == "[FAIL] pyyaml: PyYAML is not installed"
    assert out[4] == "        fix: pip install pyyaml"
    assert "doctor: 1 OK · 1 warning · 1 failure" in out
    assert any("a hard requirement is missing" in ln for ln in out)
    assert not any(ln.startswith("ready:") for ln in out)
    # and the all-green closer on a clean bill
    ok_out = doctor.format_report(checks[:1])
    assert "ready: `ambit scan <your-repo>` will run." in ok_out


def test_writable_out_survives_a_failed_probe_cleanup(tmp_path, monkeypatch):
    # writability is proven the moment the probe WRITES; a cleanup failure
    # (AV lock, race) must not be misreported as "cannot write"
    import pathlib

    def boom(self, *a, **kw):
        raise OSError("probe file locked")

    monkeypatch.setattr(pathlib.Path, "unlink", boom)
    got = by_name(doctor.run_checks(out_dir=tmp_path))["writable-out"]
    assert got["status"] == "OK"


def test_overall_ok_here_and_summary_counts(capsys):
    # this dev environment satisfies every hard requirement
    rc = main(["doctor"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "OK" in out
    # a one-line summary the stranger can read at a glance
    assert "doctor" in out.lower() or "checks" in out.lower()


def test_help_does_not_crash_on_a_cp1252_console(monkeypatch):
    # a stranger's first `ambit --help` on a stock Windows terminal (cp1252)
    # must not die on the '->' / bullet glyphs argparse prints
    import io
    import sys as _sys
    buf = io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors="strict",
                           newline="")
    monkeypatch.setattr(_sys, "stdout", buf)
    try:
        main(["--help"])
    except SystemExit:
        pass                      # argparse exits 0 after printing help
    except UnicodeEncodeError as e:
        raise AssertionError(f"--help crashed on a cp1252 console: {e}")
    buf.seek(0)
    assert "doctor" in buf.read()


def test_doctor_exit_1_when_a_hard_requirement_is_missing(monkeypatch,
                                                          capsys):
    # make pyyaml REALLY unimportable (None in sys.modules halts the import)
    # so the genuine _pyyaml() FAIL branch runs — not a patched-in fake
    # (patching sys.modules directly is what exercises the real failure
    # branch — patching run_checks itself would skip it)
    import sys as _sys
    monkeypatch.setitem(_sys.modules, "yaml", None)
    assert by_name(doctor.run_checks())["pyyaml"]["status"] == "FAIL"
    rc = main(["doctor"])
    out = capsys.readouterr().out
    assert rc == 1
    assert "pip install pyyaml" in out
    assert "a hard requirement is missing" in out
