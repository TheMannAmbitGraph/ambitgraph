"""What the published wheel is built from: the distribution units pyproject declares and every shipped text file.

Logic: reads pyproject's own [tool.setuptools] table with tomllib, so a single-quoted entry or a py-module is read
exactly like a double-quoted package, and walks each unit's folder for the files a text scan reads.
"""
import tomllib
from pathlib import Path

#: the repository root: this file sits in tests/, one level below it
REPO = Path(__file__).resolve().parent.parent
#: the suffixes of the shipped files a text scan reads; binary artifacts such as .pyc and images are left out
SHIPPED_TEXT_SUFFIXES = (".py", ".md", ".txt", ".json", ".cfg", ".toml", ".html",
                         ".css", ".js", ".jsp", ".jspf", ".yaml", ".yml", ".in",
                         ".rst", ".sql", ".csv", ".ini", ".jsonl", ".svg", ".sh",
                         ".ps1", ".bat", ".cff")


def _distribution_units():
    """Every top-level import unit pyproject actually distributes -- packages
    AND py-modules -- parsed from the file, never hardcoded here, so this guard
    cannot silently fall behind the distribution it is guarding. tomllib (not a
    regex) means a single-quoted TOML string or a `py-modules` entry is covered
    exactly like a double-quoted `packages` one."""
    cfg = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    st = cfg.get("tool", {}).get("setuptools", {})
    packages = st.get("packages", [])
    py_modules = st.get("py-modules", [])
    assert packages or py_modules, "pyproject distributes nothing -- parse broke"
    # a subpackage (ambit_map.dialects) is covered by walking its parent, so
    # collapse to top-level names; a py-module ships as "<name>.py".
    units = {p.split(".")[0] for p in packages}
    units |= {m.split(".")[0] for m in py_modules}
    return sorted(units)


def _shipped_paths():
    """Every file that actually ships: packages walked as directories,
    py-modules as `<name>.py` at the repo root."""
    for unit in _distribution_units():
        as_dir = REPO / unit
        as_mod = REPO / (unit + ".py")
        if as_dir.is_dir():
            for p in sorted(as_dir.rglob("*")):
                if p.is_file() and "__pycache__" not in p.parts:
                    if p.suffix.lower() in SHIPPED_TEXT_SUFFIXES:
                        yield p
        elif as_mod.is_file():
            yield as_mod
        else:
            raise AssertionError(
                "pyproject ships {0} but neither {0}/ nor {0}.py is on "
                "disk".format(unit))
