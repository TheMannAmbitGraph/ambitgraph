"""Product-side join tests -- the matched-facts join of ambit_map.

Pure-function tests over hand-built MapModel/DialectFacts value objects,
the same pattern test_map_w3_promotion.py already uses (dialects objects,
and a MapModel built directly, are plain value objects load.py itself
never has to parse for these tests -- the JOIN logic under test is pure
over its arguments). Every overrun/ambiguity/refusal guard is proven
RED-first: a test first asserts that the UNGUARDED behaviour would be
wrong, so each guard is shown to matter by disabling it.
"""

from ambit_map import model
from ambit_map import registry as reg
from ambit_map.dialects import contract as dcontract


# ===========================================================================
# registry: the five MATCHED-kind golden sentences (byte-exact), also
# counted by test_map_registry.py's
# test_the_twenty_four_goldens_cover_every_registry_key linkage.
# ===========================================================================


def test_sentence_net_fetch_route_is_byte_exact():
    assert reg.sentence("net/fetch-route", A="a", raw="/users", B="b", rule="exact path match") == (
        "a requests /users — matched to the route declared in b, by exact path match.")


def test_sentence_ui_component_use_is_byte_exact():
    assert reg.sentence("ui/component-use", A="a", tag="Button", B="b") == (
        "a's markup uses the component Button, whose defining file is b — "
        "resolved through the import-binding chain, re-exports followed to "
        "the definition.")


def test_sentence_ui_component_use_matched_is_byte_exact():
    assert reg.sentence("ui/component-use-matched", A="a", tag="Button", B="b",
                        rule="repo-unique symbol name") == (
        "a's markup uses the component Button — matched to b by repo-unique "
        "symbol name, not proven.")


def test_sentence_event_emit_is_byte_exact():
    assert reg.sentence("event/emit", A="a", channel="chat:message", system="eventemitter",
                        B="b") == (
        "a emits on channel chat:message within the eventemitter system — b "
        "listens on the same channel; pairing asserts a shared channel, not "
        "delivery.")


def test_sentence_event_listen_is_byte_exact():
    assert reg.sentence("event/listen", A="a", channel="chat:message", system="eventemitter",
                        B="b") == (
        "a listens on channel chat:message within the eventemitter system — "
        "b emits on the same channel; pairing asserts a shared channel, not "
        "delivery.")


def test_registry_epistemic_grade_enumerates_measured_matched_quarantined():
    assert reg.ALLOWED_EPISTEMIC_GRADES == {"measured", "matched", "quarantined"}
    assert reg.epistemic_grade("include/static") == "measured"
    assert reg.epistemic_grade("route/mount") == "measured"
    assert reg.epistemic_grade("ui/component-use") == "measured"
    assert reg.epistemic_grade("net/fetch-route") == "matched"
    assert reg.epistemic_grade("ui/component-use-matched") == "matched"
    assert reg.epistemic_grade("event/emit") == "matched"
    assert reg.epistemic_grade("event/listen") == "matched"


def test_kind_key_maps_the_three_w4_planes():
    assert reg.kind_key("net") == "net/fetch-route"
    assert reg.kind_key("ui") == "ui/component-use"
    assert reg.kind_key("ui", "component-use-matched") == "ui/component-use-matched"
    assert reg.kind_key("event") == "event/emit"
    assert reg.kind_key("event", "listen") == "event/listen"

EMPTY_KW = dict(
    run_dir="", units={}, tables={}, includes={}, included_by={},
    references={}, referenced_by={}, calls={}, called_by={},
    coverage=model.CoverageReport(), derived_grouping=False,
    edges_damaged=False, edges_reason=None, phantom_edges=(), id_collisions=())


def _mk_model(units=(), request_sites=None, event_sites=None,
              component_use_sites=None, member_resolved=None, includes=None):
    umap = {u.uid: u for u in units}
    kw = dict(EMPTY_KW)
    kw["units"] = umap
    kw["includes"] = {u: () for u in umap}
    if includes:
        for src, dsts in includes.items():
            kw["includes"][src] = tuple(
                model.IncludeEdge(src=src, dst=dst, kind="import", line=1) for dst in dsts)
    kw["request_sites"] = {u: () for u in umap}
    if request_sites:
        kw["request_sites"].update(request_sites)
    kw["event_sites"] = {u: () for u in umap}
    if event_sites:
        kw["event_sites"].update(event_sites)
    kw["component_use_sites"] = {u: () for u in umap}
    if component_use_sites:
        kw["component_use_sites"].update(component_use_sites)
    kw["member_resolved"] = {u: () for u in umap}
    if member_resolved:
        kw["member_resolved"].update(member_resolved)
    return model.MapModel(**kw)


def _dialects(*facts):
    return dcontract.DialectReport(
        packs=tuple(dcontract.PackRun(name=f.pack, version=f.version, detected=True) for f in facts),
        facts=tuple(facts))


# ===========================================================================
# compose_route_table
# ===========================================================================


# ===========================================================================
# join_fetch_routes
# ===========================================================================


def _route_model(paths, request_sites_by_uid):
    units = [model.Unit(id=u, uid=u, lang="py") for u in {p[2] for p in paths}
            | set(request_sites_by_uid)]
    m = _mk_model(units=units, request_sites=request_sites_by_uid)
    facts = dcontract.DialectFacts(
        pack="fastapi_pack", version="1",
        routes=tuple(dcontract.Route(method="GET", path=p, uid=u, line=1, via="router.get")
                    for p, _u2, u in paths))
    return m, _dialects(facts)


# ===========================================================================
# join_component_use
# ===========================================================================


# ===========================================================================
# pair_events
# ===========================================================================


# ===========================================================================
# END-TO-END: the REAL engine, the REAL loader, the REAL canvas -- proving
# the whole pipeline (engine site facts -> load.py -> matched.py's join ->
# graph.py's dashed render) on realistic input, not just hand-built value
# objects. Mirrors test_map_w3_promotion.py's own
# test_realistic_fastapi_repo_promotes_both_module_level_and_attribute_
# form_mounts precedent exactly (a small real repo, orch.plan/run_scan/
# run_dialects, load.load_run).
# ===========================================================================


# ===========================================================================
# THE COMPOSITION GUARD, not the plumbing: family boards, the Library
# glance and generic table pages CAN show matched-edge data, but only the
# unit Connections sections and the canvas's matched-count badge render
# it today. This test builds a model that genuinely carries matched edges
# of every matched kind and asserts those three surfaces render NONE of
# it. The day a code path feeds one of them, this guard fails and that
# surface's matched rendering is built with it -- the gap closes
# mechanically, not by memory.
# ===========================================================================

# Byte fragments unique to a rendered MATCHED fact -- never plain prose a
# family board/glance/table page would otherwise produce on its own.
_MATCHED_MARKERS = (
    'chip-scope">matched<',       # unitpage._matched_row_meta's own dchip
    "matched)",                   # ob.block's own count_matched badge
    "matched to the route declared in",   # net/fetch-route's own template
    "not proven",                 # ui/component-use-matched + event templates
    "pairing asserts a shared channel",   # event/emit + event/listen
)
