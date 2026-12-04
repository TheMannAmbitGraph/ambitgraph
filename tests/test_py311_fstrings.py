"""A mechanical guard for the ONE syntax difference that ships unseen.

THE CLASS, by example:

  *    f'{"\\u2192" if outbound else "\\u2190"} ...'   a backslash inside the expression
  *    an f-string expression split across two lines   a line break inside it
  *    f'{esc(" \\u00b7 ".join(to))}'                  a backslash inside a call argument

Python 3.12 relaxed f-strings. 3.11 did not: inside an f-string
EXPRESSION it allows neither a backslash nor a line break. This engine
must parse on BOTH legs, and the failure is invisible on 3.13 - the
module imports, the tests pass, the page builds, and the 3.11 leg dies at
COLLECTION with 42 errors that name a file rather than a cause.

A comment next to the code saying "do not do this" does not fail a build.
This does, and it runs on the interpreter
that CANNOT reproduce the error, which is the only place a guard for it
is any use.

Deliberately a source-level check and not a subprocess to a 3.11
interpreter: a guard that needs a second toolchain installed is a guard
that quietly stops running on the machine that lacks it.
"""
import ast
import io
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
#: The shipped package's source tree; a module there that nothing imports is never compiled by the suite, so it can
#: carry a 3.11 SyntaxError while both legs stay green.
SOURCE_TREES = [ROOT / "ambitgraph"]
PKG = ROOT / "ambitgraph"


def _offenders(src: str, name: str) -> list:
    bad = []
    for node in ast.walk(ast.parse(src)):
        if not isinstance(node, ast.FormattedValue):
            continue
        seg = ast.get_source_segment(src, node.value)
        if seg is None:
            continue
        if chr(92) in seg:
            bad.append((name, node.lineno, "backslash", seg[:70]))
        elif chr(10) in seg:
            bad.append((name, node.lineno, "line break", seg[:70]))
    return bad


def test_no_fstring_expression_contains_a_backslash_or_a_line_break():
    """Both are a SyntaxError on 3.11 and legal on 3.12+.

    The fix is always the same and always reads better anyway: compute the
    value on its own line above the f-string, then interpolate the name.
    """
    bad = []
    scanned = 0
    for tree in SOURCE_TREES:
        for p in sorted(tree.rglob("*.py")):
            scanned += 1
            bad += _offenders(io.open(p, encoding="utf-8").read(),
                              str(p.relative_to(ROOT)))
    # A GUARD THAT SCANNED NOTHING PASSES. If a rename empties a tree,
    # this must fail loudly rather than report a clean bill of health for
    # a set it never opened - a false green of this kind starts with an
    # instrument that measured less than it claimed.
    assert scanned > 50, (
        f"the parse guard walked only {scanned} files; a source tree has "
        f"moved and this guard is now reporting on almost nothing")
    assert not bad, (
        "f-string expressions that are a SyntaxError on Python 3.11:\n"
        + "\n".join(f"  {f}:{ln}  ({why})  {seg}" for f, ln, why, seg in bad)
        + "\n\nCompute the value on its own line first, then interpolate it.")


def test_the_guard_does_not_fire_on_clean_source():
    """The half that runs on BOTH legs, and the more important half.

    A guard that fires on everything gets switched off; a guard that
    fires on nothing gets trusted. This is the one that catches a
    false-positive regression, and its fixture parses on every
    interpreter, so it is never skipped anywhere.
    """
    assert not _offenders('sep = chr(183)\nx = f"{sep}"', "t.py")
    assert not _offenders('x = f"{a}{b!r:>{w}}"', "t.py")


@pytest.mark.skipif(
    sys.version_info < (3, 12),
    reason="the miniatures are DELIBERATELY 3.12-only source, so parsing "
           "them is itself a SyntaxError on 3.11 - which is exactly the "
           "break this guard exists to catch, carried by the guard. It "
           "proves itself on its designed 3.13 home; 'designed home' now "
           "means gated to it, because a docstring saying so is not a "
           "mechanism.")
def test_the_guard_actually_catches_the_two_shapes_it_claims_to():
    """A guard nobody has seen fail is a guard nobody knows works. These
    are the exact two lines that shipped, in miniature."""
    backslash = 'x = f"{chr(92)}"'.replace("chr(92)", '"' + chr(92) + 'u00b7"')
    assert _offenders(backslash, "t.py")
    across = 'x = f"{foo(1,\n       2)}"'
    assert _offenders(across, "t.py")
