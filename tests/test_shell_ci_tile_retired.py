"""The inert CI tile is RETIRED: the live mechanism is the portal.ci FEED
block on the standing page. The tile — `read_ci_status`,
`PortalConfig.ci_status` and its top-level key, `_ci_block` and its call
sites, and the read in `cli.build_cockpit_html` — is declared by no real
portal and would contradict the feed block if it ever were. Two CI blocks
answering one question is the defect; the page keeps exactly one.

These pins go RED on a tree that carries any part of the tile and stay
GREEN only while the WHOLE class is absent — the removal guard refuses a
change that removes an identifier the tree still references, so the pins
and the deletion arrive together.
"""
import json

import pytest

import ambitgraph.portal as portal_mod
import ambitgraph.shell as shell_mod
from ambitgraph.portal import PortalError, load_portal


def test_the_portal_refuses_ci_status_as_an_unknown_key(tmp_path):
    p = tmp_path / "portal.json"
    p.write_text(json.dumps({"v": 1, "ci_status": "ci-watch.md"}),
                 encoding="utf-8")
    # explicit try/except rather than pytest.raises: the lock-free replay
    # counts AssertionError, and this form fails identically under both
    try:
        load_portal(p)
    except PortalError as e:
        assert "unknown key" in str(e)
    else:
        raise AssertionError("ci_status was ACCEPTED — the tile is not retired")


def test_the_modules_carry_no_tile_code():
    # the reader, the renderer, and the dataclass field are all absent
    assert not hasattr(portal_mod, "read_ci_status")
    assert not hasattr(shell_mod, "_ci_block")
    assert "ci_status" not in {
        f.name for f in portal_mod.PortalConfig.__dataclass_fields__.values()}
