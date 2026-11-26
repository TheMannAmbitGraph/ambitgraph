"""AmbitGraph — who owns what, what may touch what, enforced.

The scan is read-only, always.
"""

def _version() -> str:
    """Return the package's version, derived from the build's own source of truth.
    Logic: reads a source checkout's own pyproject.toml first and, only when
    none sits beside the package, falls back to the installed dist's metadata.

    @return: the version string, or "0+unknown" when neither source resolves it (str)
    """
    try:
        import re
        from pathlib import Path
        # two directories up from this file is a checkout's root, where its own
        # pyproject.toml lives; reading it before any installed dist metadata keeps
        # a stale metadata record elsewhere on sys.path from shadowing a fresher checkout
        text = (Path(__file__).resolve().parent.parent
                / "pyproject.toml").read_text(encoding="utf-8")
        m = re.search(r'^version = "([^"]+)"', text, re.M)  # m: a "version = ..." line's match
        if m:
            return m.group(1)
    except Exception:
        pass
    try:
        from importlib.metadata import version
        return version("ambitgraph")
    except Exception:
        pass
    return "0+unknown"


__version__ = _version()
