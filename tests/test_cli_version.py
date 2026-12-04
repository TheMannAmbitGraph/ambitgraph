"""`--version`: the CLI's self-report, wired to the ONE derived source.

WHY: the package moves fast on PyPI, so "which version am I on?" is a
question users actually hold, and the flag is what answers it. The flag is
OFFLINE-ONLY: a "newer version available" check that phones
PyPI would break the no-network promise the product is built on, and
that promise outranks the convenience.

THE SOURCE IS THE DERIVED ONE, never a second literal.
`ambitgraph.__version__` is computed by `_version()` — the checkout's
own pyproject first, dist metadata only for an installed wheel; the
shadow pins in tests/test_version_identity.py own that ordering. A
displayed version carrying its own literal would be the
two-literals-one-fact defect (two literals for one fact, only one of
them updated at a release) with a user-facing mouth.

BOTH INVOCATION FORMS are one code path: the `ambit` console script is
pinned below to route through `ambitgraph.cli:main`, and the module
form is exercised as a real subprocess.
"""
import re
import subprocess
import sys
from pathlib import Path

import pytest

import ambitgraph
from ambitgraph.cli import build_parser

ROOT = Path(__file__).resolve().parents[1]


def _version_output(parser, argv):
    """Run the parser on argv, expecting the version action's exit-0
    SystemExit; the caller reads stdout via capsys."""
    with pytest.raises(SystemExit) as e:
        parser.parse_args(argv)
    return e.value.code


def test_version_flag_prints_the_source_and_exits_zero(capsys):
    """`--version` alone: exit 0 (NOT the required-subcommand error) and
    the output IS the derived version, exactly — consumable by a script,
    equal to the one source, no prefix to drift."""
    code = _version_output(build_parser(), ["--version"])
    assert code == 0
    assert capsys.readouterr().out.strip() == ambitgraph.__version__


def test_module_invocation_prints_the_same_version():
    """`python -m ambitgraph --version` — the form the README teaches —
    as a REAL subprocess from the checkout root: same value, exit 0.

    NO -P, deliberately: users don't type it, and with -P the cwd is not
    prepended, so `-m ambitgraph` resolves to whatever happens to be
    INSTALLED on the runner's machine — a verdict keyed to the
    environment, not the checkout (a -P form of this test fails against
    an installed copy older than the `--version` flag for that reason
    alone). Without -P, cwd=checkout wins deterministically and the test
    exercises the exact command the README prints."""
    r = subprocess.run([sys.executable, "-m", "ambitgraph",
                        "--version"], cwd=str(ROOT), capture_output=True,
                       text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == ambitgraph.__version__


def test_the_flag_reads_the_derived_source_at_build_time(monkeypatch,
                                                         capsys):
    """No second literal, proven behaviorally rather than by grepping
    source: rebind the package's derived value and a FRESHLY BUILT
    parser must answer with the decoy. A parser holding its own copy of
    the number — or importing it at module-import time into a constant —
    stays green on the real value and red here."""
    monkeypatch.setattr(ambitgraph, "__version__", "9.8.7-decoy")
    parser = build_parser()
    with pytest.raises(SystemExit) as e:
        parser.parse_args(["--version"])
    assert e.value.code == 0
    assert capsys.readouterr().out.strip() == "9.8.7-decoy"


def test_no_version_literal_in_the_cli_module():
    """The textual half of the pin, same form as
    test_version_identity's: a hand `N.N.N` version literal appearing in
    cli.py reopens the two-literals-one-fact class regardless of whether
    it currently agrees."""
    text = (ROOT / "ambitgraph" / "cli.py").read_text(encoding="utf-8")
    assert not re.search(r'version\s*=\s*["\x27]\d+\.\d+', text), (
        "cli.py carries its own version literal — the 0.5.0 self-report "
        "class, now user-facing"
    )


def test_the_console_script_routes_through_this_main():
    """`ambit --version` is the same code path: the console-script entry
    is pinned to ambitgraph.cli:main, so the parser-level pins above
    speak for the installed binary too. (The binary itself only exists
    in an installed environment; this is the honest checkout-side half.)"""
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert re.search(r'^ambit = "ambitgraph\.cli:main"$', pyproject, re.M), (
        "the ambit console script no longer routes through cli:main — "
        "the --version pins no longer cover the binary form"
    )
