"""Builds the product wheel once per test session, from a clean copy of the distribution inputs.

The build runs on a COPY of the inputs, never the checkout itself: an in-tree build writes
egg-info into the source tree, and other tests fail on an unclean tree.
`AMBIT_CAKE_WHEEL` overrides the self-build with a release artifact, so the release legs judge
the exact bytes to be shipped instead of a fresh build.
"""
import functools
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BUILD_INPUTS = ("pyproject.toml", "MANIFEST.in", "LICENSE", "README.md")
PACKAGES = ("ambitgraph", "ambit_map")


def product_wheel(tmp_path_factory):
    """Return the wheel under test: the named release artifact, or one built for this session.

    @param tmp_path_factory: pytest's session temp-path factory (pytest.TempPathFactory)
    @return: the path of the wheel (Path)
    @raises AssertionError: when pip fails or produces no ambitgraph wheel
    """
    named = os.environ.get("AMBIT_CAKE_WHEEL", "")
    if named:
        return Path(named)
    return _built_wheel(tmp_path_factory.getbasetemp())


@functools.lru_cache(maxsize=None)
def _built_wheel(session_temp):
    """Build the wheel once under the session's temp folder; every later call returns the same path.

    @param session_temp: the session's base temp folder, the cache key (Path)
    @return: the path of the built wheel (Path)
    @raises AssertionError: when pip fails or produces no ambitgraph wheel
    """
    root = session_temp / "wheelbuild"
    root.mkdir()
    src = root / "src"
    src.mkdir()
    for name in BUILD_INPUTS:
        candidate = REPO / name
        if candidate.exists():
            shutil.copy2(candidate, src / name)
    for package in PACKAGES:
        shutil.copytree(REPO / package, src / package, ignore=shutil.ignore_patterns("__pycache__"))
    out = root / "out"
    # Build isolation stays ON: pip provisions the declared build backend
    # itself (the interpreter running the suite need not carry setuptools),
    # which is also exactly how a user's own `pip install` builds. The
    # backend wheel comes from pip's cache after the first run.
    build = subprocess.run(
        [sys.executable, "-m", "pip", "wheel", "--no-deps", "--wheel-dir", str(out), str(src)],
        capture_output=True, text=True)
    assert build.returncode == 0, build.stderr[-1200:]
    wheels = sorted(out.glob("ambitgraph-*.whl"))
    assert wheels, "pip wheel produced no ambitgraph wheel"
    return wheels[0]
