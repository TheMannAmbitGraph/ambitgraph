"""The session keeps the interpreter's user site-packages reachable after it points the home folders below its temp
folder (tests/conftest.py), and a link the machine refuses never stops the session.

THE HAZARD: the link to the user site-packages is a directory junction on Windows, and a junction can target only a
local volume. A user site-packages on a redirected network folder refuses one, and a refusal raised out of the
autouse session fixture would make every test of the run an error. The refusal is reported instead, and the session
names the real user base in PYTHONUSERBASE, which a child process reads before the home variables.
"""
import os
import site
import sys
from pathlib import Path

import conftest  # tests/conftest.py


def _layout(tmp_path, monkeypatch):
    """A real home holding a user site-packages folder and an empty pinned home, with the interpreter's user
    site-packages pointed at the folder in the real home.

    @return: (real folders by variable, pinned folders by variable, the user site-packages folder) (tuple)
    """
    real_home = (tmp_path / "real").resolve()
    user_site = real_home / "AppData" / "Roaming" / "Python" / "site-packages"
    user_site.mkdir(parents=True)
    monkeypatch.setattr(site, "getusersitepackages", lambda: str(user_site))
    return {"HOME": real_home}, {"HOME": (tmp_path / "pinned").resolve()}, user_site


def _refuse_the_link(monkeypatch):
    """Make this platform's link call fail the way a junction to a network folder does."""
    def refuse(*_args, **_kwargs):
        raise OSError(1, "a directory junction can target only a local volume")
    if sys.platform == "win32":
        import _winapi
        monkeypatch.setattr(_winapi, "CreateJunction", refuse)
    else:
        monkeypatch.setattr(Path, "symlink_to", refuse)


def test_the_user_site_is_linked_below_the_pinned_home(tmp_path, monkeypatch):
    real, pinned, user_site = _layout(tmp_path, monkeypatch)
    assert conftest._link_user_site(real, pinned) is True
    link = pinned["HOME"] / user_site.relative_to(real["HOME"])
    assert link.resolve() == user_site.resolve()


def test_a_link_the_machine_refuses_is_reported_not_raised(tmp_path, monkeypatch):
    """Revert-red: the link call's OSError escapes, and in the session fixture it errors every test."""
    real, pinned, _user_site = _layout(tmp_path, monkeypatch)
    _refuse_the_link(monkeypatch)
    assert conftest._link_user_site(real, pinned) is False


def test_a_refused_link_names_the_real_user_base_for_every_child(tmp_path, monkeypatch):
    """Revert-red: with no fallback, a child started under the pinned home looks for its user packages below the
    pinned folders, where nothing was linked."""
    real, pinned, _user_site = _layout(tmp_path, monkeypatch)
    _refuse_the_link(monkeypatch)
    monkeypatch.delenv("PYTHONUSERBASE", raising=False)
    conftest._keep_user_site_reachable(real, pinned, monkeypatch)
    assert os.environ["PYTHONUSERBASE"] == site.getuserbase()


def test_a_made_link_leaves_the_user_base_variable_alone(tmp_path, monkeypatch):
    real, pinned, _user_site = _layout(tmp_path, monkeypatch)
    monkeypatch.delenv("PYTHONUSERBASE", raising=False)
    conftest._keep_user_site_reachable(real, pinned, monkeypatch)
    assert "PYTHONUSERBASE" not in os.environ
