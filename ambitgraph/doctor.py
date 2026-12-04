"""`ambit doctor` — the environment self-check a stranger runs first.

Each check is {name, status (OK/WARN/FAIL), required, detail, fix?}. Hard
requirements (Python, pyyaml, a writable scan output folder) FAIL the
command when missing or unusable; optional
capabilities (git, pytest, mcp) only WARN — the deterministic scan and the
cockpit need none of them. The LLM-stage line is
honest: the engine never calls a paid API itself, so there is no key to
probe; the stages run as emitted Workflow scripts.
"""
import shutil
import sys
from pathlib import Path

from .explain import count_word

MIN_PY = (3, 11)


def _check(name, status, required, detail, fix=None):
    """Return one doctor check result.

    @param name: the check's short identifier, shown in the report (str)
    @param status: "OK", "WARN" or "FAIL" (str)
    @param required: whether this check's FAIL should fail the whole command (bool)
    @param detail: the human-readable explanation shown beside the status (str)
    @param fix: the suggested remedy, shown only when the check is not OK (str or None)
    @return: {"name", "status", "required", "detail"}, plus "fix" when given (dict)
    """
    c = {"name": name, "status": status, "required": required,   # c: the check being built
         "detail": detail}
    if fix:
        c["fix"] = fix   # include the fix only when one was given
    return c


def _python() -> dict:
    """Return the Python-version check against MIN_PY.

    @return: an OK check when the interpreter meets MIN_PY, else a FAIL
             check naming the fix (dict)
    """
    v = sys.version_info               # v: this interpreter's version_info
    cur = f"{v.major}.{v.minor}.{v.micro}"   # cur: that version, as "major.minor.micro"
    if (v.major, v.minor) >= MIN_PY:   # tuple compare, same order as the version
        return _check("python", "OK", True,
                      f"Python {cur} (>= {MIN_PY[0]}.{MIN_PY[1]} required)")   # MIN_PY's major, then minor
    return _check("python", "FAIL", True,
                  f"Python {cur} is too old",
                  f"install Python {MIN_PY[0]}.{MIN_PY[1]} or newer and "   # MIN_PY's major, then minor
                  f"re-run in it (e.g. via pyenv or python.org)")


def _pyyaml() -> dict:
    """Return the PyYAML-importability check.

    @return: an OK check when `yaml` imports, else a FAIL check naming the fix (dict)
    """
    try:
        import yaml  # noqa: F401
        return _check("pyyaml", "OK", True,
                      "PyYAML is importable (YAML configs supported)")
    except Exception:
        return _check("pyyaml", "FAIL", True,
                      "PyYAML is not installed",
                      "pip install pyyaml  (or reinstall the package: "
                      "pip install -e .)")


def _git() -> dict:
    """Return the git-availability check.

    @return: an OK check when `git` is on PATH, else a WARN check naming the fix (dict)
    """
    if shutil.which("git"):
        return _check("git", "OK", False,
                      "git found — the scan uses `git ls-files` for a fast, "
                      ".gitignore-aware file list")
    return _check("git", "WARN", False,
                  "git not found — the scan walks the folder instead, "
                  "so untracked and .gitignore'd files are read too",
                  "install git if you want .gitignore-aware enumeration")


def _pytest() -> dict:
    """Return the pytest-importability check.

    @return: an OK check when `pytest` imports, else a WARN check naming the fix (dict)
    """
    try:
        import pytest  # noqa: F401
        return _check("pytest", "OK", False,
                      "pytest importable — the safe-merge characterization "
                      "gate can run")
    except Exception:
        return _check("pytest", "WARN", False,
                      "pytest not installed — only the safe-merge "
                      "characterization gate needs it; the scan, cockpit "
                      "and ratify do not",
                      "pip install pytest  (or, from a source checkout: "
                      'pip install -e ".[dev]")')


def _llm_stages() -> dict:
    """Return the LLM-stage expectation check.

    @return: an OK check describing that the paid stages run as Workflow
             scripts, since no API key is probed here (dict)
    """
    # honest: no key to probe here — the paid stages run as Workflow scripts.
    # This tool can't see whether YOUR assistant session has the Workflow
    # tool, so it sets the expectation instead of a false OK (strangers hit
    # this only at the first pause).
    return _check("llm-stages", "OK", False,
                  "the LLM stages run as emitted Workflow scripts — you run "
                  "them in an assistant session that has the Workflow tool "
                  "(no API key lives in this tool). A session WITHOUT that "
                  "tool still works: the scan pauses and prints the exact "
                  "script + harvest command to run elsewhere, then you "
                  "re-run to advance.")


def _writable_out(out_dir) -> dict:
    """Return whether the scan output directory can be written to, leaving
    behind no empty directory the check itself created.
    Logic: creates any missing ancestor directories, writes and removes a
    probe file, then on the way out deletes the ancestors it created,
    innermost first, stopping at the first non-empty one.

    @param out_dir: the directory to probe, or None for the default "scans"
             (str or Path or None)
    @return: an OK check when the probe write succeeds, else a FAIL check
             naming the fix (dict)
    """
    p = Path(out_dir) if out_dir else Path("scans")   # p: the resolved output directory
    # remember which ancestors we create, so a read-only check never LITTERS
    # the cwd with an empty scans/ tree (doctor inspects, it doesn't build)
    made = []
    probe = anc = p   # anc: the climb-upward cursor; probe is overwritten before use
    while not anc.exists():
        made.append(anc)
        anc = anc.parent
    try:
        p.mkdir(parents=True, exist_ok=True)
        probe = p / ".ambit-doctor-write-test"
        probe.write_text("ok", encoding="utf-8")
        try:
            probe.unlink()          # writability is already proven by the
        except OSError:             # write; cleanup is best-effort (AV lock,
            pass                    # race) and must not report "cannot write"
        return _check("writable-out", "OK", True,
                      f"scan output dir is writable ({p})")
    except Exception as exc:        # exc: the write failure
        return _check("writable-out", "FAIL", True,
                      f"cannot write scan output under {p}: "
                      f"{type(exc).__name__}",
                      "pass --out to a directory you can write, or fix the "
                      "permissions on that path")
    finally:
        for d in made:   # d: one created ancestor; newest-first, leaf before parent
            try:
                if d.is_dir() and not any(d.iterdir()):
                    d.rmdir()
            except OSError:
                break                       # a non-empty ancestor: stop


def _gate() -> dict:
    """Return the gate's MCP-importability check.

    @return: an OK check when `mcp` imports, else a WARN check naming the
             pip extra to install (dict)
    """
    try:
        import mcp  # noqa: F401
        return _check("gate (MCP server)", "OK", False,
                      "`mcp` importable — `ambit gate serve --scan <dir>` "
                      "can plug this map into an IDE assistant (QUICKSTART.md, "
                      "section 6, has the registration commands)")
    except Exception:
        return _check("gate (MCP server)", "WARN", False,
                      "mcp not installed — only the prompt-time gate needs "
                      "it; the scan, ratify and cockpit do not",
                      'pip install "mcp>=1.2,<2"  (the [gate] extra)')


def run_checks(out_dir=None) -> list:
    """Return every doctor check, in report order.

    @param out_dir: the scan output directory to probe for writability, or
             None for the default "scans" (str or Path or None)
    @return: the check dicts from _python, _pyyaml and the rest, in display
             order (list of dict)
    """
    return [_python(), _pyyaml(), _writable_out(out_dir), _git(),
            _pytest(), _llm_stages(), _gate()]


def format_report(checks: list) -> str:
    """Return the doctor report: one line per check, then a summary and next step.

    @param checks: the check dicts from `run_checks` (list of dict)
    @return: the full report text (str)
    """
    lines = []
    for c in checks:   # c: one check dict
        tag = {"OK": "OK  ", "WARN": "WARN", "FAIL": "FAIL"}[c["status"]]   # status, padded
        req = "" if c["required"] else " (optional)"   # the "(optional)" suffix, blank when required
        lines.append(f"[{tag}] {c['name']}{req}: {c['detail']}")   # one report line for this check
        if c["status"] != "OK" and c.get("fix"):   # a fix line follows only for a non-OK check that has one
            lines.append(f"        fix: {c['fix']}")   # the fix text, indented under its check
    # one count per status value, each a generator sum over the same check list
    ok = sum(1 for c in checks if c["status"] == "OK")
    warn = sum(1 for c in checks if c["status"] == "WARN")   # count of checks whose status is WARN
    fail = sum(1 for c in checks if c["status"] == "FAIL")   # count of checks whose status is FAIL
    lines.append("")
    lines.append(f"doctor: {ok} OK · "
                 f"{warn} {count_word(warn, 'warning', 'warnings')} · "
                 f"{fail} {count_word(fail, 'failure', 'failures')}")
    if fail:
        lines.append("a hard requirement is missing — fix the FAIL "
                     f"{count_word(fail, 'line', 'lines')} "
                     "above, then re-run `ambit doctor`.")
    else:
        lines.append("ready: `ambit scan <your-repo>` will run.")
    return "\n".join(lines)


def has_hard_failure(checks: list) -> bool:
    """Return whether any required check failed.

    @param checks: the check dicts from `run_checks` (list of dict)
    @return: True when a required check's status is FAIL (bool)
    """
    # a required check whose status is FAIL fails the whole command
    return any(c["status"] == "FAIL" and c["required"] for c in checks)
