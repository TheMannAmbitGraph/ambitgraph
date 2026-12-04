"""The Whole map tab -- its tab, its route and its export.

The artifact-absent state is a REAL state, not a placeholder, and it is
kept honestly distinct from the artifact-PRESENT-but-undrawn state.
Neither state invents a picture; each names what it found. A page that
draws nothing and SAYS SO is not a stub; a page that draws a decorative
graph, or claims absence of a file that exists, would be.

THE LABEL/ROUTE SPLIT pinned here: the LABEL is the product's voice and
carries its fixed phrase, "Whole map"; the ROUTE is plumbing and names
nothing. /overview rather than /map because map.html is already the
default graph seed page and every existing link and the export manifest point at
it -- renaming it to free the name would break links to fix an aesthetic.
"""
import shutil

import pytest

from ambit_map import load, orchestrate as orch
from ambit_map import registry as reg

import _samples  # tests/_samples.py

#: the map_repo family, its page samples under their page names
MAP_REPO = _samples.family("map_repo")

# OVERVIEW_SCRIPT_BYTES_CEILING: test_map_graph.py's SCRIPT_BYTES_CEILING
# (9,000) checks the Graph page's own combined script only, and a byte
# limit meant for every page kind needs a pin on each one. The Overview
# page's own combined script, theme.JS + graph.GRAPH_JS-with-islands, is
# fixed regardless of corpus, since neither script's own content is
# data-dependent. Its ceiling is the next round number above its measured
# size, leaving headroom before a re-measure is owed: 11,000 over a
# measured 10,111 B, held-island materialization and the far-shape
# dim-on-resolve included. A genuinely richer canvas (islands LOD +
# near-layer nav) earns its own budget rather than borrowing the Graph
# page's. Graph's own SCRIPT_BYTES_CEILING (9,000, "never raise") is
# untouched -- neither feature's bytes reach the plain Graph tab, by
# construction (_GRAPH_JS_TAIL vs _GRAPH_JS_TAIL_ISLANDS's own split).
OVERVIEW_SCRIPT_BYTES_CEILING = 11_000


@pytest.fixture(scope="session")
def map_model(tmp_path_factory):
    """A REAL scan through the REAL loader -- never a hand-built model.

    A hand-built fixture that never routes through production's own reader
    can pass while that reader is broken, so this file reads a real scan
    too, even though every assertion below is about chrome rather than
    about edges.
    """
    base = tmp_path_factory.mktemp("map_overview")
    copy_dir = base / "repo"
    shutil.copytree(MAP_REPO, copy_dir)
    p = orch.plan(str(copy_dir), out=str(base / "out"))
    result = orch.run_scan(p)
    return load.load_run(result.run_dir)


# --------------------------------------------------------------- the rail


# -------------------------------------------------------------- the route
#
# "/overview" is a retired address (the map serves one page, at "/"), so
# it is neither in srv._ROUTES nor dispatched by srv.route() -- it answers
# 404 like every other retired address. That is asserted collectively,
# for every retired address, by
# tests/test_map_serve.py::test_every_retired_address_answers_nothing_while_the_root_serves_the_map.


# ------------------------------------------------- the artifact-absent state


# --------------------------------------------------------------- the STALE state


# --------------------------------------------------------------- the EMPTY state


def test_the_three_non_drawing_sentences_are_pairwise_distinct():
    """Absence, staleness and emptiness are three different facts -- a
    reader must never be able to confuse which one applies."""
    sentences = {reg.OVERVIEW_NO_LAYOUT, reg.OVERVIEW_LAYOUT_STALE, reg.OVERVIEW_LAYOUT_EMPTY}
    assert len(sentences) == 3


# ------------------------------------------------------------- the export


def test_the_rail_link_resolves_to_a_static_file(map_model):
    """The rail's /overview link resolves to the file the export writes.

    registry.static_href is FAIL-CLOSED: it maps a served route to the file
    the export actually wrote, and raises StaticHrefUnknown on anything it
    does not recognise. A rail tab puts /overview on EVERY page, so an
    unmapped route does not degrade to one dead link -- it refuses the
    whole export. So this pin asserts that the LINK RESOLVES, never merely
    that a constant exists: the difference between naming a file and
    shipping one.
    """
    ctx = reg.StaticCtx(depth=0, graph_slugs=frozenset(), foot_html="")
    assert reg.static_href("/overview", ctx) == "overview.html"


# -------------------------------------------------- the overview embed fragment
# embed/overview.html joins embed/graph.html under the same embed
# contract: canvas + interaction only, no chrome, scoped CSS, borderless
# in every state.

