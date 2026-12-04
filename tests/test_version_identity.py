"""The package's self-report is DERIVED, never duplicated. Two literals
in two files stating one fact — `ambitgraph.__version__` and the dist
metadata — drift apart the moment one is updated at a release cut and
the other is not: the 0.5.0 wheel's `__version__` read "0.4.0" while its
metadata said 0.5.0. The release gate's metadata-vs-literal comparison
checks the same fact at a cut. The module value is derived, and these
pins keep the class dead.
"""
import re
from pathlib import Path

import ambitgraph

_INIT = Path(ambitgraph.__file__).resolve().parent / "__init__.py"


def test_no_version_literal_in_the_module():
    """Revert story: restore a `__version__ = "N.N.N"` literal in
    __init__.py and this goes red — the literal IS the defect class,
    independent of whether it currently agrees."""
    text = _INIT.read_text(encoding="utf-8")
    assert not re.search(r'__version__\s*=\s*["\x27]\d', text), (
        "a hand version literal is back in __init__.py — the 0.5.0 "
        "self-report defect's class reopened"
    )


def test_version_matches_the_single_source():
    """A CHECKOUT's single source is its own pyproject — the file the
    build reads; the dist metadata is an installed wheel's voice, and
    a stale dist record on sys.path must never speak for a fresher
    checkout. This test runs FROM the checkout, so pyproject is the
    expectation UNCONDITIONALLY. A pin that asked the metadata first,
    exactly like a metadata-first _version(), would share its subject's
    own shadow, so a leftover egg-info answering an old version would
    keep both green together. Revert story: reorder
    _version() back to metadata-first and this reds whenever a stale
    dist record is present; the decoy pin below reds ALWAYS."""
    pyproject = _INIT.parent.parent / "pyproject.toml"
    m = re.search(r'^version = "([^"]+)"',
                  pyproject.read_text(encoding="utf-8"), re.M)
    assert m, "pyproject.toml version line not found"
    assert ambitgraph.__version__ == m.group(1)


def test_a_stale_dist_record_cannot_shadow_the_checkout(monkeypatch):
    """THE SHADOW PIN, executed with a planted decoy: point the dist
    metadata at a wrong version and _version() must still answer the
    checkout's pyproject. The real instance this pins: a leftover
    ambitgraph.egg-info in a checkout's root answers the OLD version
    while the bumped pyproject, one directory over, says the new one.
    Revert story:
    metadata-first again and the decoy wins here immediately."""
    import importlib.metadata as md
    monkeypatch.setattr(md, "version", lambda name: "9.9.9")
    assert ambitgraph._version() != "9.9.9"
    pyproject = _INIT.parent.parent / "pyproject.toml"
    m = re.search(r'^version = "([^"]+)"',
                  pyproject.read_text(encoding="utf-8"), re.M)
    assert ambitgraph._version() == m.group(1)


def test_version_is_not_the_stale_value():
    """The version must never read the stale literal 0.4.0 unless the
    single source, pyproject.toml, says so."""
    assert ambitgraph.__version__ != "0.4.0" or "0.4.0" in _INIT.parent.parent.joinpath("pyproject.toml").read_text(encoding="utf-8")
