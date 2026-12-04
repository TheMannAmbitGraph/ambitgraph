"""Shared fixtures for the test tree, the stream guard every test is held to, and the home folders every test is kept
inside.
"""
import json
import os
import site
import sys
import textwrap
from pathlib import Path

import pytest

import stream_guard  # tests/stream_guard.py, on the path because pytest prepends this folder
from ambitgraph.config import ScanConfig

#: the person's own home folder, read before any test runs; a test that checks a page names no place on the machine
#: reads it through the real_home fixture, since Path.home() answers the pinned folder once the session starts
_REAL_HOME = Path.home()

#: each environment variable that names a home or application-data folder -> where it points below the session's
#: pinned home: HOME and USERPROFILE are what Path.home() reads (POSIX and Windows), LOCALAPPDATA is what the map's
#: default out folder reads on Windows, and the rest are each platform's own conventions for data, config and cache
HOME_FOLDERS = {
    "HOME": ".",
    "USERPROFILE": ".",
    "LOCALAPPDATA": "AppData/Local",
    "APPDATA": "AppData/Roaming",
    "XDG_DATA_HOME": ".local/share",
    "XDG_CONFIG_HOME": ".config",
    "XDG_CACHE_HOME": ".cache",
}


def _browser_cache():
    """The folder the browser driver keeps its browsers in by default, resolved from the real home folders.

    Steps: on Windows it sits in LOCALAPPDATA, on macOS in the home's Library/Caches, elsewhere in XDG_CACHE_HOME or
    the home's .cache; the folder name is the driver's own.

    @return: the folder (str)
    """
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or _REAL_HOME / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = _REAL_HOME / "Library" / "Caches"
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME") or _REAL_HOME / ".cache")
    return str(base / "ms-playwright")


def _link_user_site(real, pinned):
    """Keep the interpreter's user site-packages reachable from the pinned folders.

    A child Python process computes its user site-packages from the home or application-data variable, so with the
    pinned folders alone it would no longer find packages installed there; passing the folder on in another variable
    would not do either, since some clients start a child with only the platform's home and application-data
    variables. Steps: find the real folder the user site-packages lies
    below, the nearest one; name the same place below that folder's pinned twin; link it to the real user
    site-packages folder itself, never to a folder above it, so nothing else below the pinned home reaches the real
    one (a directory junction on Windows, which needs no privilege; a symbolic link elsewhere). Nothing is linked
    when the user site-packages folder does not exist or lies below none of the pinned folders. A link the machine
    refuses is reported rather than raised: a junction can target only a local volume, so a user site-packages on a
    redirected network folder refuses one.

    @param real: each pinned variable -> the folder it named before the session (dict of str -> Path)
    @param pinned: each pinned variable -> its folder below the session's temp folder (dict of str -> Path)
    @return: False when a link was needed and the machine refused it, True otherwise (bool)
    """
    user_site = Path(site.getusersitepackages())
    if not user_site.is_dir():
        return True
    below = [name for name, folder in real.items() if folder in user_site.parents]
    if not below:
        return True
    # the nearest real folder decides where the link lands below the pinned home
    nearest = max(below, key=lambda name: len(real[name].parts))
    link = pinned[nearest] / user_site.relative_to(real[nearest])
    if link.exists():
        return True
    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        if sys.platform == "win32":
            import _winapi
            _winapi.CreateJunction(str(user_site), str(link))
        else:
            link.symlink_to(user_site, target_is_directory=True)
    except OSError:
        return False
    return True


def _keep_user_site_reachable(real, pinned, patch):
    """Keep the interpreter's user site-packages reachable for every child the session starts.

    Steps: link it below the pinned folders; when the machine refuses the link, name the real user base in
    PYTHONUSERBASE instead, which a child that inherits this environment reads before the home variables. A client
    that starts its child with the home and application-data variables alone does not pass PYTHONUSERBASE on, so
    such a child then finds no package installed in the user site-packages.

    @param real: each pinned variable -> the folder it named before the session (dict of str -> Path)
    @param pinned: each pinned variable -> its folder below the session's temp folder (dict of str -> Path)
    @param patch: the session's environment patch, undone when the session ends (pytest.MonkeyPatch)
    """
    if not _link_user_site(real, pinned):
        patch.setenv("PYTHONUSERBASE", site.getuserbase())


@pytest.fixture(scope="session", autouse=True)
def _home_below_the_session_temp_folder(tmp_path_factory):
    """Point every home and application-data folder at folders below the session's temp folder, for the whole run.

    The product writes to machine-wide folders by default (the map's out folder under LOCALAPPDATA or the home), and
    a test that let it would leave entries in the person's own folders. Steps: keep the browser driver's cache where
    it was, since it is found through these same variables; make the pinned home and each folder below it; link the
    interpreter's user site-packages into the pinned folders, since a child process finds its packages there, or
    name the real user base in PYTHONUSERBASE when the machine refuses the link; set
    each variable, so this process and every child it starts resolve the pinned folders; restore the environment
    when the session ends.

    @param tmp_path_factory: the session's temp-folder factory (pytest.TempPathFactory)
    """
    home = tmp_path_factory.mktemp("home")
    patch = pytest.MonkeyPatch()
    # read from the variables pinned below, so it keeps the value it had before them
    if "PLAYWRIGHT_BROWSERS_PATH" not in os.environ:
        patch.setenv("PLAYWRIGHT_BROWSERS_PATH", _browser_cache())
    real = {name: Path(os.environ[name]).resolve() for name in HOME_FOLDERS if os.environ.get(name)}
    pinned = {name: (home / below).resolve() for name, below in HOME_FOLDERS.items()}
    for folder in pinned.values():
        folder.mkdir(parents=True, exist_ok=True)
    _keep_user_site_reachable(real, pinned, patch)
    for name, folder in pinned.items():
        patch.setenv(name, str(folder))
    yield
    patch.undo()


@pytest.fixture(scope="session")
def real_home():
    """The person's own home folder, as Path.home() answered before the session pinned it.

    @return: the folder (Path)
    """
    return _REAL_HOME


@pytest.hookimpl(specname="pytest_configure")
def pytest_configure_the_stream_guard(config):
    """Install the stream guard as its own plugin, so every test here is held to the streams it
    started with.

    @param config: the session's configuration (pytest.Config)
    """
    stream_guard.install(config)


@pytest.fixture
def mini_repo(tmp_path):
    """A tiny non-git repo exercising every inventory filter path."""
    root = tmp_path / "repo"
    (root / "src").mkdir(parents=True)
    (root / "node_modules" / "lib").mkdir(parents=True)
    (root / "sql").mkdir()

    (root / "src" / "app.py").write_text(textwrap.dedent("""\
        class BaseWidget:
            def render(self):
                raise NotImplementedError

        class ButtonWidget(BaseWidget):
            def render(self):
                return "<button>ok</button>"
        """), encoding="utf-8")
    (root / "src" / "util.js").write_text(
        "export function fmt(x) {\n  return String(x);\n}\n", encoding="utf-8")
    (root / "src" / "min.js").write_text(
        "var a=" + "x" * 900 + ";\n", encoding="utf-8")
    (root / "sql" / "001-init.sql").write_text(
        "CREATE TABLE things (id INT PRIMARY KEY);\n", encoding="utf-8")
    (root / "node_modules" / "lib" / "dep.js").write_text(
        "module.exports = 1;\n", encoding="utf-8")
    (root / "notes.txt").write_text("not source\n", encoding="utf-8")
    return root


@pytest.fixture
def no_git(monkeypatch):
    """Force the walk fallback so tests never depend on the host git state."""
    import ambitgraph.inventory as inv
    monkeypatch.setattr(inv, "_git_files", lambda repo: None)


@pytest.fixture
def units_fixture():
    """A small harvested-units set shaped like a real extract result."""
    return [
        {"anchor": "src/app.py::BaseWidget", "role0": "structure_owner",
         "hint": "base widget", "ev": "subclassed by ButtonWidget",
         "file": "src/app.py", "granularity": "component"},
        {"anchor": "src/app.py::ButtonWidget", "role0": "filler",
         "hint": "button", "ev": "extends BaseWidget",
         "file": "src/app.py", "granularity": "component"},
        {"anchor": "src/util.js::fmt", "role0": "unclear",
         "hint": "formatter", "ev": "small helper",
         "file": "src/util.js", "granularity": "fragment"},
        {"anchor": "sql/001-init.sql::things", "role0": "structure_owner",
         "hint": "table", "ev": "schema definition",
         "file": "sql/001-init.sql", "granularity": "component"},
    ]


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1), encoding="utf-8", newline="\n")
    return path


@pytest.fixture
def cfg_plain():
    return ScanConfig()


@pytest.fixture
def cfg_vocab():
    cfg = ScanConfig()
    cfg.vocabulary = {
        "widget": "a reusable interface control",
        "table": "a persistent data structure",
    }
    return cfg


# ---------------------------------------------------------------------------
# No test anywhere in this suite
# may reach the real detached spawner. ambit_map.daemon.spawn_detached is
# the ONE function that ends in subprocess.Popen with DETACHED_PROCESS /
# start_new_session -- a real, never-idling child process outliving the
# test that started it. Without this guard, a cmd_map test built from a
# bare Namespace with no `.foreground` attribute falls silently through to
# daemon.launch()'s real spawner, and the only sign of the mistake is a
# stray python.exe still running after the suite exits. This
# mirrors tests/test_map_cli.py's own `no_browser` module-wide spy posture
# (fail loud on the one thing a test must never actually do), machine-wide
# instead of module-wide, because the launcher can be reached from any
# test file that builds a Namespace by hand.
#
# Opting in: no test in this tree does, or should -- spawn_detached's own
# unit tests (tests/test_map_daemon.py) inject a fake `popen=` and pin the
# argv/kwargs it WOULD have called subprocess.Popen with, never reaching
# subprocess.Popen itself. A test that legitimately needs the real
# spawner (there is none) would add its qualified name
# ("test_module.py::test_name") to _SPAWN_OPT_IN below -- explicit, so
# opting in is visible in a diff, never inferred from a marker that could
# be added and forgotten.
# ---------------------------------------------------------------------------

_SPAWN_OPT_IN = frozenset()


@pytest.fixture(autouse=True)
def _no_real_detached_spawn(request, monkeypatch):
    qualified = "{0}::{1}".format(request.node.parent.name if request.node.parent else "",
                                   request.node.name)
    if request.node.name in _SPAWN_OPT_IN or qualified in _SPAWN_OPT_IN:
        yield
        return
    try:
        from ambit_map import daemon as _daemon
    except ImportError:
        # ambit_map absent from this install -- nothing to guard.
        yield
        return

    # A blanket `_refuse` replacing spawn_detached ENTIRELY would also
    # refuse the exact pattern the comment above names as the correct,
    # intended one -- a direct
    # call to spawn_detached with an explicit `popen=` fake (TestE1Spawn-
    # Shape's own unit tests, and daemon.launch(..., spawner=fake) from
    # any test in this tree) never reaches subprocess.Popen either; only
    # `popen=None` (the real default, about to fall through to the real
    # subprocess.Popen) is the case this guard exists to catch. Wrap the
    # REAL function and gate on `popen` instead of replacing it outright,
    # so the guard's own stated contract is what the code actually does.
    _real_spawn_detached = _daemon.spawn_detached

    def _guarded(argv, log_path, platform=None, popen=None, on_spawned=None, env=None):
        if popen is None:
            raise AssertionError(
                "a test reached the real spawner (ambit_map.daemon.spawn_detached) -- "
                "inject spawner= (daemon.launch/spawn_detached tests) or add "
                "foreground=True to the Namespace (ambit_map.cli.cmd_map tests) instead")
        return _real_spawn_detached(argv, log_path, platform=platform, popen=popen,
                                     on_spawned=on_spawned, env=env)

    monkeypatch.setattr(_daemon, "spawn_detached", _guarded)
    yield
