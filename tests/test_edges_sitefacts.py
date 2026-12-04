"""Per-file SITE FACTS for the MATCHED-kind claims --
net/fetch-route (fetch/axios/requests/httpx), event/emit + event/listen
(EventEmitter / postMessage / CustomEvent), and ui/component-use (JSX
tags). Engine side only (ambitgraph/): raw call/tag-site extraction, never
the route/pairing/import-chain JOIN that turns a site fact into a MATCHED
edge -- that lives product-side, out of this suite entirely.

Two layers, mirroring test_edges_jscalls.py / test_edges_pycalls.py
exactly: (1) unit tests directly on jscalls.extract_js_file_facts and
pycalls.extract_py_file_facts; (2) one small integration test on a real
edges_artifact, proving the three arrays ride edges.json the way
member_resolved already does (additive, never folded into an existing
array or total).
"""
from pathlib import Path

from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory
from ambitgraph import symbols, edges, jscalls, pycalls


def _facts(src, ext=".tsx"):
    return jscalls.extract_js_file_facts(src, ext, 4)


def _by(rows, **kv):
    for r in rows:
        if all(r.get(k) == v for k, v in kv.items()):
            return r
    return None


# ===========================================================================
# request_sites -- JS half (fetch/axios)
# ===========================================================================

def test_r01_fetch_literal_path_is_recorded():
    f = _facts('fetch("/api/r01");\n')
    assert f.request_sites == (
        {"path": "/api/r01", "line": 1, "method_hint": "", "is_external": False},)
    assert f.request_sites_refused == 0


def test_r02_axios_method_hint_is_recorded():
    f = _facts('axios.post("/api/r02");\n')
    assert f.request_sites == (
        {"path": "/api/r02", "line": 1, "method_hint": "post",
         "is_external": False},)


def test_r03_axios_every_enumerated_verb_is_recognized():
    for verb in ("get", "post", "put", "delete", "patch", "head", "options"):
        f = _facts(f'axios.{verb}("/api/r03");\n')
        assert f.request_sites[0]["method_hint"] == verb


def test_r04_absolute_scheme_url_is_flagged_external():
    f = _facts('fetch("https://ext.example.com/r04");\n')
    assert f.request_sites[0]["is_external"] is True


def test_r05_protocol_relative_url_is_flagged_external():
    f = _facts('fetch("//ext.example.com/r05");\n')
    assert f.request_sites[0]["is_external"] is True


def test_r06_relative_path_is_not_external():
    f = _facts('fetch("./r06");\n')
    assert f.request_sites[0]["is_external"] is False


def test_r07_non_literal_fetch_argument_is_refused_not_guessed():
    f = _facts('const u = getUrl();\nfetch(u);\n')
    assert f.request_sites == ()
    assert f.request_sites_refused == 1


def test_r08_non_literal_axios_argument_is_refused_not_guessed():
    f = _facts('axios.get(`${base}/r08`);\n')
    assert f.request_sites == ()
    assert f.request_sites_refused == 1


def test_r09_member_call_named_fetch_is_never_the_global_fetch():
    # (?<![.\w$]) -- myThing.fetch(...) is a method on some object, never
    # the global fetch(); the same _BARE_CALL discipline this module
    # already applies to every other bare-name call site.
    f = _facts('myThing.fetch("/should-not-fire");\n')
    assert f.request_sites == ()
    assert f.request_sites_refused == 0


def test_r10_overrun_pin_fetch_inside_a_template_literal_produces_nothing():
    f = _facts(
        'const r10Sample = `\n'
        'fetch("/r10-planted")\n'
        '`;\n')
    assert f.request_sites == ()


def test_r10b_overrun_pin_is_proven_by_disabling_the_two_view_guard(monkeypatch):
    """Mutation-bound: with _two_view_real forced to always agree, the
    exact same fake fetch() call inside a template literal DOES get read
    as real, proving the guard (not coincidence) is what makes r10 pass."""
    monkeypatch.setattr(jscalls, "_two_view_real", lambda *a, **kw: True)
    f = jscalls.extract_js_file_facts(
        'const r10bSample = `\n'
        'fetch("/r10b-planted")\n'
        '`;\n', ".tsx", 4)
    assert f.request_sites != ()
    assert f.request_sites[0]["path"] == "/r10b-planted"


# ===========================================================================
# request_sites -- Python half (requests/httpx)
# ===========================================================================

def _pyfacts(src):
    return pycalls.extract_py_file_facts(src, min_name_len=4)


def test_p01_requests_get_literal_path_is_recorded():
    f = _pyfacts('import requests\nrequests.get("/api/p01")\n')
    assert f.request_sites == [
        {"path": "/api/p01", "line": 2, "method_hint": "get",
         "is_external": False}]
    assert f.request_sites_refused == 0


def test_p02_httpx_post_method_hint_is_recorded():
    f = _pyfacts('import httpx\nhttpx.post("/api/p02")\n')
    assert f.request_sites[0]["method_hint"] == "post"


def test_p03_url_keyword_argument_is_read_when_no_positional_arg():
    f = _pyfacts('requests.get(url="/api/p03")\n')
    assert f.request_sites == [
        {"path": "/api/p03", "line": 1, "method_hint": "get",
         "is_external": False}]


def test_p04_absolute_scheme_url_is_flagged_external():
    f = _pyfacts('requests.get("https://ext.example.com/p04")\n')
    assert f.request_sites[0]["is_external"] is True


def test_p05_non_literal_path_is_refused_not_guessed():
    f = _pyfacts('requests.get(some_url)\n')
    assert f.request_sites == []
    assert f.request_sites_refused == 1


def test_p06_fstring_path_is_refused_not_guessed():
    f = _pyfacts('requests.get(f"/api/{p06_id}")\n')
    assert f.request_sites == []
    assert f.request_sites_refused == 1


def test_p07_unrelated_receiver_is_never_matched():
    # only the literal "requests"/"httpx" receiver text is this grammar --
    # a same-named-method call on any other object is out of scope, never
    # a false accept and never a refusal either (a different grammar
    # entirely, not a refused instance of THIS one).
    f = _pyfacts('client.get("/should-not-fire")\n')
    assert f.request_sites == []
    assert f.request_sites_refused == 0


def test_p08_a_parse_error_file_contributes_no_request_sites():
    f = _pyfacts('def broken(:\n')
    assert f.parse_error is True
    assert f.request_sites == []
    assert f.request_sites_refused == 0


# ===========================================================================
# event_sites -- EventEmitter
# ===========================================================================

def test_e01_eventemitter_emit_and_listen_are_recorded():
    f = _facts('bus.emit("e01-channel", data);\nbus.on("e01-channel", cb);\n')
    assert _by(f.event_sites, role="emit", channel="e01-channel") == {
        "role": "emit", "system": "eventemitter", "channel": "e01-channel",
        "line": 1}
    assert _by(f.event_sites, role="listen", channel="e01-channel") == {
        "role": "listen", "system": "eventemitter", "channel": "e01-channel",
        "line": 2}


def test_e02_window_receiver_is_never_a_repo_emitter_channel():
    f = _facts('window.emit("e02-should-not-fire");\n')
    assert f.event_sites == ()
    assert f.event_sites_refused == 0


def test_e03_document_receiver_is_never_a_repo_emitter_channel():
    f = _facts('document.on("e03-should-not-fire", cb);\n')
    assert f.event_sites == ()


def test_e04_non_literal_channel_is_refused_not_guessed():
    f = _facts('bus.emit(e04Channel);\n')
    assert f.event_sites == ()
    assert f.event_sites_refused == 1


def test_e05_overrun_pin_eventemitter_inside_a_template_literal_produces_nothing():
    f = _facts(
        'const e05Sample = `\n'
        'bus.emit("e05-planted")\n'
        '`;\n')
    assert f.event_sites == ()


def test_e05b_overrun_pin_is_proven_by_disabling_the_two_view_guard(monkeypatch):
    monkeypatch.setattr(jscalls, "_two_view_real", lambda *a, **kw: True)
    f = jscalls.extract_js_file_facts(
        'const e05bSample = `\n'
        'bus.emit("e05b-planted")\n'
        '`;\n', ".tsx", 4)
    assert f.event_sites != ()
    assert f.event_sites[0]["channel"] == "e05b-planted"


# ===========================================================================
# event_sites -- postMessage
# ===========================================================================

def test_e06_postmessage_emit_literal_type_is_recorded():
    f = _facts('worker.postMessage({ type: "e06-msg", payload: 1 });\n')
    assert _by(f.event_sites, system="postmessage", role="emit") == {
        "role": "emit", "system": "postmessage", "channel": "e06-msg",
        "line": 1}


def test_e07_postmessage_listen_data_discriminator_is_recorded():
    f = _facts('if (event.data.type === "e07-msg") { handle(); }\n')
    assert _by(f.event_sites, system="postmessage", role="listen") == {
        "role": "listen", "system": "postmessage", "channel": "e07-msg",
        "line": 1}


def test_e08_postmessage_non_literal_type_is_refused_not_guessed():
    f = _facts('worker.postMessage({ type: e08MsgType });\n')
    assert f.event_sites == ()
    assert f.event_sites_refused == 1


# ===========================================================================
# event_sites -- CustomEvent
# ===========================================================================

def test_e09_customevent_construction_is_recorded_as_emit():
    f = _facts('new CustomEvent("e09-custom", { detail: {} });\n')
    assert _by(f.event_sites, system="customevent", role="emit") == {
        "role": "emit", "system": "customevent", "channel": "e09-custom",
        "line": 1}


def test_e10_addeventlistener_non_builtin_name_is_recorded_as_listen():
    f = _facts('el.addEventListener("e10-custom", handler);\n')
    assert _by(f.event_sites, system="customevent", role="listen") == {
        "role": "listen", "system": "customevent", "channel": "e10-custom",
        "line": 1}


def test_e11_addeventlistener_dom_builtin_name_is_never_an_app_channel():
    f = _facts('el.addEventListener("click", handler);\n')
    assert f.event_sites == ()
    assert f.event_sites_refused == 0   # a known name, not a refusal


def test_e12_addeventlistener_builtin_on_window_is_still_excluded():
    f = _facts('window.addEventListener("message", handler);\n')
    assert f.event_sites == ()


def test_e13_non_literal_addeventlistener_name_is_refused_not_guessed():
    f = _facts('el.addEventListener(e13EventName, handler);\n')
    assert f.event_sites == ()
    assert f.event_sites_refused == 1


def test_e14_overrun_pin_customevent_inside_a_template_literal_produces_nothing():
    f = _facts(
        'const e14Sample = `\n'
        'new CustomEvent("e14-planted")\n'
        '`;\n')
    assert f.event_sites == ()


def test_e14b_overrun_pin_is_proven_by_disabling_the_two_view_guard(monkeypatch):
    monkeypatch.setattr(jscalls, "_two_view_real", lambda *a, **kw: True)
    f = jscalls.extract_js_file_facts(
        'const e14bSample = `\n'
        'new CustomEvent("e14b-planted")\n'
        '`;\n', ".tsx", 4)
    assert f.event_sites != ()
    assert f.event_sites[0]["channel"] == "e14b-planted"


# ===========================================================================
# component_use_sites -- JSX tags
# ===========================================================================

def test_c01_capitalized_self_closing_tag_is_recorded():
    f = _facts('const x = <C01Widget />;\n')
    assert f.component_use_sites == ({"tag": "C01Widget", "line": 1},)


def test_c02_capitalized_open_tag_with_children_is_recorded():
    f = _facts('const x = <C02Panel>hi</C02Panel>;\n')
    assert _by(f.component_use_sites, tag="C02Panel") is not None


def test_c03_lowercase_tag_is_never_recorded():
    f = _facts('const x = <div className="c03" />;\n')
    assert f.component_use_sites == ()


def test_c04_adjacent_and_nested_tags_both_fire():
    # why `>` is not in the tag grammar's lookbehind: a real tag's own
    # closing `>` immediately followed by another tag's `<` is the common
    # nested/sibling JSX shape, not the exception, and must still match.
    f = _facts('const x = <C04Outer><C04Inner /></C04Outer>;\n')
    assert _by(f.component_use_sites, tag="C04Outer") is not None
    assert _by(f.component_use_sites, tag="C04Inner") is not None


def test_c05_generic_type_parameter_is_never_a_component_tag():
    f = _facts('const x: Array<C05Item> = useC05();\n')
    assert f.component_use_sites == ()


def test_c06_overrun_pin_tag_inside_a_template_literal_produces_nothing():
    f = _facts(
        'const c06Sample = `\n'
        '<C06Planted />\n'
        '`;\n')
    assert f.component_use_sites == ()


def test_c06b_overrun_pin_is_proven_by_disabling_the_two_view_guard(monkeypatch):
    monkeypatch.setattr(jscalls, "_two_view_real", lambda *a, **kw: True)
    f = jscalls.extract_js_file_facts(
        'const c06bSample = `\n'
        '<C06bPlanted />\n'
        '`;\n', ".tsx", 4)
    assert f.component_use_sites != ()
    assert f.component_use_sites[0]["tag"] == "C06bPlanted"


# ===========================================================================
# Integration: the three arrays ride edges.json additively, member_resolved's
# own precedent -- never folded into an existing array/total, coverage
# gains the refusal counters, the blind sentence is present.
# ===========================================================================

def _edges_for(root, cfg):
    inv = build_inventory(root, cfg)
    sym_artifact = symbols.build_symbols_artifact(root, inv["manifest"], cfg)
    return edges.build_edges_artifact(root, sym_artifact, cfg)


def test_i01_all_three_arrays_and_coverage_fields_ride_the_artifact(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "app").mkdir()
    (root / "app" / "widget.tsx").write_text(
        'export function I01Widget() {\n'
        '  fetch("/api/i01");\n'
        '  bus.emit("i01-channel");\n'
        '  return <I01Child />;\n'
        '}\n', encoding="utf-8")
    (root / "app" / "server.py").write_text(
        'import requests\n'
        'def call():\n'
        '    requests.get("/api/i01-py")\n', encoding="utf-8")
    art = _edges_for(root, ScanConfig())

    js_row = _by(art["request_sites"], src_file="app/widget.tsx")
    assert js_row is not None and js_row["path"] == "/api/i01"
    py_row = _by(art["request_sites"], src_file="app/server.py")
    assert py_row is not None and py_row["path"] == "/api/i01-py"

    ev_row = _by(art["event_sites"], src_file="app/widget.tsx")
    assert ev_row is not None and ev_row["channel"] == "i01-channel"

    tag_row = _by(art["component_use_sites"], src_file="app/widget.tsx")
    assert tag_row is not None and tag_row["tag"] == "I01Child"

    assert art["totals"]["request_sites"] == 2
    assert art["totals"]["event_sites"] == 1
    assert art["totals"]["component_use_sites"] == 1

    assert art["coverage"]["request_sites_refused"] == 0
    assert art["coverage"]["event_sites_refused"] == 0
    assert edges.SITE_FACTS_BLIND_SENTENCE in art["coverage"]["blind"]


def test_i02_arrays_are_never_folded_into_includes_calls_or_member_resolved(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.py").write_text("def f():\n    pass\n", encoding="utf-8")
    art = _edges_for(root, ScanConfig())
    assert art["request_sites"] == ()
    assert art["event_sites"] == ()
    assert art["component_use_sites"] == ()
    assert art["totals"]["request_sites"] == 0
    assert art["totals"]["event_sites"] == 0
    assert art["totals"]["component_use_sites"] == 0
    # a plain Python file with no calls contributes nothing to includes/
    # calls/member_resolved either -- proves the new arrays are additive,
    # not a side channel that leaked count into an existing total.
    assert art["totals"]["includes"] == 0
    assert art["totals"]["calls"] == 0
    assert art["totals"]["member_resolved"] == 0


def test_i03_refused_counts_are_summed_into_coverage(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "widget.tsx").write_text(
        'export function I03() {\n'
        '  fetch(someUrl);\n'
        '  el.addEventListener(someName, cb);\n'
        '}\n', encoding="utf-8")
    (root / "server.py").write_text(
        'import requests\n'
        'def f():\n'
        '    requests.get(someUrl)\n', encoding="utf-8")
    art = _edges_for(root, ScanConfig())
    assert art["coverage"]["request_sites_refused"] == 2   # fetch + requests
    assert art["coverage"]["event_sites_refused"] == 1


# ===========================================================================
# Each section below pins one site-fact case, named in its own banner.
# ===========================================================================


# ---------------------------------------------------------------------------
# _JSX_COMPONENT_TAG must not fire on TypeScript angle-bracket type
# assertions or tight less-than comparisons in .ts files: each would
# manufacture a component-use site that does not exist.
# ---------------------------------------------------------------------------

def test_h6_ts_angle_bracket_type_assertion_is_never_a_component_tag():
    f = jscalls.extract_js_file_facts(
        'const x = <MyThing>value;\n', ".ts", 4)
    assert f.component_use_sites == ()


def test_h6b_tight_less_than_comparison_is_never_a_component_tag():
    f = jscalls.extract_js_file_facts(
        'if (a <B && c) { }\n', ".ts", 4)
    assert f.component_use_sites == ()


def test_h6c_the_grammar_still_fires_on_real_jsx_in_a_tsx_file():
    # the grammar is restricted to .jsx/.tsx; a real JSX file must
    # still work exactly as c01-c06 above already pin.
    f = jscalls.extract_js_file_facts(
        'const x = <H6cWidget />;\n', ".tsx", 4)
    assert f.component_use_sites == ({"tag": "H6cWidget", "line": 1},)


def test_h6d_a_plain_js_file_never_reads_component_tags_either():
    # a bare .js file is never JSX by this scan's own restricted grammar
    # (React components live in .jsx/.tsx by convention) -- a stray
    # `<Something>` in a .js file (a type assertion in a mis-extensioned
    # file, a stray comparison) is never manufactured into a fact.
    f = jscalls.extract_js_file_facts(
        'const x = <H6dWidget />;\n', ".js", 4)
    assert f.component_use_sites == ()


# ---------------------------------------------------------------------------
# The `.data.type ===` listen grammar must not read an ordinary
# HTTP-response discriminator (axios's own `.data`) as a postMessage
# channel.
# ---------------------------------------------------------------------------

def test_h7_axios_response_data_type_is_never_a_postmessage_listen():
    f = jscalls.extract_js_file_facts(
        'const r = await axios.get("/api/x");\n'
        'if (r.data.type === "user") { doThing(); }\n', ".js", 4)
    assert f.event_sites == ()


def test_h7b_a_real_message_event_discriminator_still_fires():
    # e07 above (receiver name "event") must keep working -- the listen
    # grammar narrows the receiver to a message-event-shaped binder, never
    # drops the honest case.
    f = jscalls.extract_js_file_facts(
        'if (event.data.type === "h7b-msg") { handle(); }\n', ".js", 4)
    assert _by(f.event_sites, system="postmessage", role="listen") == {
        "role": "listen", "system": "postmessage", "channel": "h7b-msg",
        "line": 1}


def test_h7c_a_short_message_event_param_name_still_fires():
    f = jscalls.extract_js_file_facts(
        'worker.onmessage = (e) => { if (e.data.type === "h7c-msg") {} };\n',
        ".js", 4)
    assert _by(f.event_sites, system="postmessage", role="listen") == {
        "role": "listen", "system": "postmessage", "channel": "h7c-msg",
        "line": 1}


# ---------------------------------------------------------------------------
# The commonest real EventEmitter shape (a chained member receiver,
# `this.emitter.on(...)`): zero sites AND zero refusals for it would be an
# undisclosed, uncounted blind spot.
# ---------------------------------------------------------------------------

def test_h10_chained_receiver_this_emitter_is_recorded():
    f = jscalls.extract_js_file_facts(
        'this.emitter.on("h10-channel", cb);\n', ".js", 4)
    assert _by(f.event_sites, role="listen", channel="h10-channel") == {
        "role": "listen", "system": "eventemitter", "channel": "h10-channel",
        "line": 1}


def test_h10b_chained_receiver_obj_bus_emit_is_recorded():
    f = jscalls.extract_js_file_facts(
        'obj.bus.emit("h10b-channel");\n', ".js", 4)
    assert _by(f.event_sites, role="emit", channel="h10b-channel") == {
        "role": "emit", "system": "eventemitter", "channel": "h10b-channel",
        "line": 1}


def test_h10c_bare_receiver_still_works_after_the_chain_extension():
    # e01 above (bare "bus") must keep working unchanged.
    f = jscalls.extract_js_file_facts(
        'bus.emit("h10c-channel", data);\nbus.on("h10c-channel", cb);\n',
        ".js", 4)
    assert _by(f.event_sites, role="emit", channel="h10c-channel") is not None
    assert _by(f.event_sites, role="listen", channel="h10c-channel") is not None


# ---------------------------------------------------------------------------
# The postMessage channel system's overrun pin and disable-the-guard proof
# (every new grammar carries one, PROVEN by disabling its guard).
# ---------------------------------------------------------------------------

def test_h11_postmessage_overrun_pin_emit_and_listen_inside_a_template_literal():
    f = jscalls.extract_js_file_facts(
        'const h11Sample = `\n'
        'worker.postMessage({type: "h11-planted"});\n'
        'if (e.data.type === "h11-planted2") {}\n'
        '`;\n', ".js", 4)
    assert f.event_sites == ()


def test_h11b_overrun_pin_is_proven_by_disabling_the_two_view_guard(monkeypatch):
    """Mutation-bound, same discipline as r10b/e05b/e14b/c06b above: with
    _two_view_real forced to always agree, the exact same fake postMessage
    emit AND listen inside a template literal DO get read as real, proving
    the guard (not coincidence) is what makes h11 pass."""
    monkeypatch.setattr(jscalls, "_two_view_real", lambda *a, **kw: True)
    f = jscalls.extract_js_file_facts(
        'const h11bSample = `\n'
        'worker.postMessage({type: "h11b-planted"});\n'
        'if (e.data.type === "h11b-planted2") {}\n'
        '`;\n', ".js", 4)
    assert _by(f.event_sites, system="postmessage", role="emit",
              channel="h11b-planted") is not None
    assert _by(f.event_sites, system="postmessage", role="listen",
              channel="h11b-planted2") is not None
