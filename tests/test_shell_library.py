"""Audits ▸ Code library — the Console's own screen over the deterministic
symbols/edges planes.
Tests 1-3 and 8-30 live here (object
anatomy tests 4-7 live in test_shell_objects.py; weight tests 31-32 live in
test_shell_weight.py).

The screen exists ONLY when at least one run carries a loadable
results/symbols.json plane — the exact "home" precedent (`portal is not
None`) applied to a different artifact.
"""
import json

import pytest

import jsexec
from test_shell import run_fixture, shell_html
from test_shell_objects import _find_all, parse_tree

from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory
from ambitgraph.shell import build_shell
from ambitgraph.symbols import build_symbols_artifact
from ambitgraph.tables import fold_unit_table_ops


# ===========================================================================
# fixture builders — a minimal, real-shaped symbols.json / edges.json pair,
# built from the exact schema read from ambitgraph/symbols.py and
# ambitgraph/edges.py.
# ===========================================================================

def sym_file(uid, family="page", group="(root)", lines=10, lang="py",
            symbols=None, route=None, access_gate="public", desc=None,
            prefix=None, route_denied_by=None, route_unrouted=None,
            route_note=None, access_doors=None, access_refinements=None):
    row = {"uid": uid, "sha1": "abc123def456", "bytes": 100, "lines": lines,
          "lang": lang, "family": family, "group": group}
    if desc:
        row["desc"] = desc
    if prefix:
        row["prefix"] = prefix
    row["access_gate"] = access_gate
    # the real symbols.py row ALWAYS carries these two
    # keys (possibly empty lists) -- matched here so a hand-shaped test
    # row can't drift into a shape the real loader would never produce.
    row["access_doors"] = access_doors or []
    row["access_refinements"] = access_refinements or []
    row["route"] = route
    # the real symbols.py row never carries
    # both at once (build_file_plane sets exactly one, or neither) --
    # matched here so a hand-shaped test row can't drift into a shape the
    # real loader would never produce. route_note is the
    # ONE detail key that DOES coexist with a live `route` -- a
    # role-bearing constraint never nulls the route.
    if route_denied_by:
        row["route_denied_by"] = route_denied_by
    elif route_unrouted:
        row["route_unrouted"] = route_unrouted
    if route_note:
        row["route_note"] = route_note
    row["symbols"] = symbols or []
    return row


def sym_symbol(name, kind="function", line=1, signature=None, doc="",
              visibility="module"):
    return {"name": name, "kind": kind,
           "signature": signature or f"def {name}()", "line": line,
           "doc": doc, "visibility": visibility}


def sym_artifact(files, generated_at="2026-08-22T09:00:00Z",
                 stale_after_hours=48, parsed=None, skipped=None,
                 blind=None):
    by_family, by_kind, unclassified, total_symbols = {}, {}, 0, 0
    for f in files:
        total_symbols += len(f.get("symbols") or [])
        for s in f.get("symbols") or []:
            by_kind[s["kind"]] = by_kind.get(s["kind"], 0) + 1
        if f.get("family") is None:
            unclassified += 1
        else:
            by_family[f["family"]] = by_family.get(f["family"], 0) + 1
    return {
        "v": 1, "generated_at": generated_at,
        "instrument": {"name": "ambitgraph.symbols", "version": "0.1.0"},
        "engine": "ambitgraph 0.1.0", "config_hash": "sha1:test",
        "stale_after_hours": stale_after_hours,
        "coverage": {"parsed": parsed if parsed is not None
                    else ["*.py", "*.js", "*.jsp"],
                    "skipped": skipped or [],
                    "blind": blind or ["a blind sentence"]},
        "files": files,
        "totals": {"files": len(files), "symbols": total_symbols,
                  "unclassified": unclassified,
                  "by_family": dict(sorted(by_family.items())),
                  "by_kind": dict(sorted(by_kind.items()))},
    }


def edges_artifact(includes=None, references=None, calls=None, tables=None,
                   inbound=None, table_index=None, parsed=None,
                   generated_at="2026-08-22T09:00:05Z"):
    includes = includes or []
    references = references or []
    calls = calls or []
    tables = tables or []
    inbound = inbound if inbound is not None else {}
    table_index = table_index or {}
    return {
        "v": 1, "generated_at": generated_at,
        "instrument": {"name": "ambitgraph.edges", "version": "0.1.0"},
        "engine": "ambitgraph 0.1.0", "config_hash": "sha1:test",
        "stale_after_hours": 48,
        "coverage": {"parsed": parsed if parsed is not None
                    else ["*.py", "*.js", "*.jsp"],
                    "skipped": [], "blind": ["a call-graph blind sentence"],
                    "ambiguous_names": 0, "ambiguous_sample": [],
                    "unvalidated_names": 0},
        "inversion_contract": "inbound[u] = includes+calls+references, "
                              "resolved only",
        "includes": includes, "references": references, "calls": calls,
        "tables": tables, "inbound": inbound, "table_index": table_index,
        "caps": {"calls_per_unit": 40, "units_capped": 0,
                "via_symbols_per_edge": 8},
        "totals": {"includes": len(includes), "references": len(references),
                  "calls": len(calls), "tables": len(tables),
                  "unresolved_includes": 0,
                  "tables_indexed": len(table_index)},
    }


def lib_run(name="run-x", files=None, repo="C:/repos/acme", edges=True,
           sym_kw=None, edges_kw=None, **kw):
    files = files if files is not None else [
        sym_file("a/one.py", symbols=[sym_symbol("one")])]
    sym = sym_artifact(files, **(sym_kw or {}))
    run = run_fixture(name, symbols=sym,
                      edges=(edges_artifact(**(edges_kw or {}))
                             if edges else None), **kw)
    run["draft"]["repo"] = repo
    return run


def _screen(html, name):
    tree = parse_tree(html)
    hits = [s for s in _find_all(tree, "section", attr="data-screen")
            if s.attrs["data-screen"] == name]
    return hits[0] if hits else None


def _texts(node, out=None):
    if out is None:
        out = []
    for c in node.children:
        if isinstance(c, tuple):
            out.append(c[1])
        else:
            _texts(c, out)
    return out


def _block_body(html, key):
    marker = f'data-panel="{key}"'
    start = html.index(marker)
    bd_marker = '<div class="cp-panel__bd">'
    bd_start = html.index(bd_marker, start) + len(bd_marker)
    end = html.index("</section>", bd_start)
    return html[bd_start:end]


# ===========================================================================
# Existence and the add-on rule (tests 1-3)
# ===========================================================================

def test_01_no_symbols_plane_anywhere_is_byte_identical():
    html_without = build_shell([run_fixture("run-x")], None, [], [])
    assert _screen(html_without, "audits-library") is None
    hero = _screen(html_without, "audits-scans").children[0]
    anchors = _find_all(_find_all(hero, "nav")[0], "a")
    assert len(anchors) == 2
    baseline = build_shell([run_fixture("run-x")], None, [], [])
    assert html_without == baseline


def test_02_symbols_present_adds_the_screen_and_a_third_honest_tile():
    run = lib_run("run-x", files=[
        sym_file("a/one.py", symbols=[sym_symbol("one"), sym_symbol("two")]),
        sym_file("b/two.py", symbols=[sym_symbol("three")]),
    ])
    html = build_shell([run], None, [], [])
    assert _screen(html, "audits-library") is not None
    hero = _screen(html, "audits-scans").children[0]
    anchors = _find_all(_find_all(hero, "nav")[0], "a")
    assert len(anchors) == 3
    assert anchors[2].attrs.get("href") == "#/audits/library"
    tile_text = " ".join(_texts(anchors[2]))
    assert "2 unit" in tile_text        # 2 files == 2 units, honestly counted


def test_03_corrupt_symbols_json_becomes_a_damaged_card(tmp_path):
    from ambitgraph.cli import load_cockpit_runs
    runs_dir = tmp_path / "runs"
    good = runs_dir / "run-good" / "map"
    good.mkdir(parents=True)
    (good / "draft_map.json").write_text(json.dumps({"units": []}),
                                         encoding="utf-8")
    bad = runs_dir / "run-bad"
    (bad / "map").mkdir(parents=True)
    (bad / "map" / "draft_map.json").write_text(json.dumps({"units": []}),
                                                encoding="utf-8")
    (bad / "results").mkdir(parents=True)
    (bad / "results" / "symbols.json").write_text("{not json",
                                                   encoding="utf-8")
    runs = load_cockpit_runs(runs_dir)
    by_name = {r["name"]: r for r in runs}
    assert "error" in by_name["run-bad"]
    assert "error" not in by_name["run-good"]
    clean = [r for r in runs if "error" not in r]
    html = build_shell(clean, None, [], [])
    assert _screen(html, "overview") is not None
    assert _screen(html, "audits-scans") is not None
    assert _screen(html, "finances") is not None


# ===========================================================================
# Routing (tests 8-9)
# ===========================================================================

def test_08_hash_route_resolves_and_needs_no_new_route_table_entry():
    html = build_shell([lib_run("run-x")], None, [], [])
    assert 'data-screen="audits-library"' in html
    # the client router (shell.py's route()) is generic: '#/audits/library'
    # -> 'audits-library' -> resolves iff that data-screen section exists,
    # else it falls back to 'overview' -- never a 404. No LEGACY_ROUTES
    # entry is needed or added for this destination.
    flat = html.replace('"', "'")
    lr_start = flat.index("LEGACY_ROUTES")
    lr_end = flat.index("};", lr_start)
    assert "library" not in flat[lr_start:lr_end]


def test_09_scans_and_ratify_still_resolve_and_legacy_redirects_hold():
    html = build_shell([lib_run("run-x")], None, [], [])
    assert 'data-screen="audits-scans"' in html
    assert 'data-screen="audits-ratify"' in html
    flat = html.replace('"', "'")
    assert "'map': 'audits/scans'" in flat
    assert "'ratify': 'audits/ratify'" in flat
    assert "'audits': 'audits/scans'" in flat


# ===========================================================================
# Run selection (tests 10-12)
# ===========================================================================

def test_10_six_runs_one_live_draws_exactly_one_board():
    names = ["run-a", "run-b", "run-c", "run-d", "run-e", "run-f"]
    runs = [lib_run(names[0])]
    for prev, cur in zip(names, names[1:]):
        runs.append(lib_run(cur, baseline_name=prev))
    html = build_shell(runs, None, [], [])
    assert html.count('data-panel="audits.library.freshness.') == 1
    assert 'data-panel="audits.library.freshness.run-f"' in html


def test_11_two_repos_in_one_runs_dir_draw_one_board_each():
    r1 = lib_run("run-a", repo="C:/repos/acme")
    r2 = lib_run("run-b", repo="C:/repos/other")
    html = build_shell([r1, r2], None, [], [])
    assert html.count('data-panel="audits.library.freshness.') == 2
    assert 'data-panel="audits.library.freshness.run-a"' in html
    assert 'data-panel="audits.library.freshness.run-b"' in html


def test_12_a_superseded_run_is_a_summary_line_naming_its_successor():
    a = lib_run("run-a", repo="C:/repos/acme")
    b = lib_run("run-b", baseline_name="run-a", repo="C:/repos/acme")
    html = build_shell([a, b], None, [], [])
    assert html.count('data-panel="audits.library.freshness.') == 1
    assert 'data-panel="audits.library.freshness.run-b"' in html
    other = _block_body(html, "audits.library.other")
    assert "run-a" in other
    assert "run-b" in other


# ===========================================================================
# Content (tests 13-19)
# ===========================================================================

def test_13_family_blocks_in_declared_order_undeclared_never_appears():
    files = [
        sym_file("z/a.py", family="zebra", symbols=[sym_symbol("f1")]),
        sym_file("a/a.py", family="apple", symbols=[sym_symbol("f2")]),
    ]
    html = build_shell([lib_run("run-x", files=files)], None, [], [])
    idx_apple = html.index('data-panel="audits.library.fam.run-x.apple"')
    idx_zebra = html.index('data-panel="audits.library.fam.run-x.zebra"')
    assert idx_apple < idx_zebra
    assert "audits.library.fam.run-x.mango" not in html


def test_14_unclassified_tile_only_when_nonzero():
    files_with = [sym_file("a.py", family=None),
                 sym_file("b.py", family="page")]
    files_without = [sym_file("a.py", family="page")]
    html_with = build_shell([lib_run("run-x", files=files_with)],
                            None, [], [])
    html_without = build_shell([lib_run("run-y", files=files_without)],
                               None, [], [])
    fam_with = _block_body(html_with, "audits.library.families.run-x")
    fam_without = _block_body(html_without, "audits.library.families.run-y")
    assert "Unclassified" in fam_with
    assert "Unclassified" not in fam_without


def test_15_unit_row_fn_and_ln_match_symbol_count_and_lines():
    f = sym_file("a/one.py", lines=42,
                symbols=[sym_symbol("one"), sym_symbol("two"),
                        sym_symbol("three")])
    html = build_shell([lib_run("run-x", files=[f])], None, [], [])
    body = _block_body(html, "audits.library.fam.run-x.page")
    assert "3 fn" in body
    assert "42 ln" in body


def test_16_symbols_table_renders_visibility_and_doc_for_js_unit():
    f = sym_file("a/one.js", lang="js", symbols=[
        sym_symbol("doIt", visibility="module",
                   doc="Formats a value for display.")])
    html = build_shell([lib_run("run-x", files=[f])], None, [], [])
    body = _block_body(html, "audits.library.fam.run-x.page")
    assert "module" in body
    assert "Formats a value for display." in body


def test_17_hostile_desc_renders_as_text_and_page_parses():
    hostile = "</script><script>alert(1)</script>"
    f = sym_file("a/one.py", desc=hostile, symbols=[sym_symbol("one")])
    html = build_shell([lib_run("run-x", files=[f])], None, [], [])
    assert "<script>alert" not in html
    assert "&lt;script&gt;alert" in html
    parse_tree(html)   # must not choke — the page still parses


def test_18_judged_field_renders_judged_tag_never_beside_measured():
    f = sym_file("a/one.py", symbols=[sym_symbol("one")])
    run = lib_run("run-x", files=[f])
    run["duplication"] = {"clusters": [
        {"id": "dupZ", "size": 2, "medoid": "a/one.py::one",
        "mean_similarity": 0.95, "mean_drift": 0.0, "members": [
            {"file": "a/one.py", "line": 1, "anchor": "a/one.py::one",
            "drift": 0.0},
            {"file": "b/two.py", "line": 5, "anchor": "b/two.py::helper",
            "drift": 0.0}]}],
        "unanchored": [], "too_short": [],
        "stats": {"units_total": 2, "units_with_snippets": 2,
                 "units_in_clusters": 2, "clusters": 1,
                 "duplication_rate": 1.0, "capped_shingles": 0}}
    run["ratified"] = {"units": [{"anchor": "a/one.py::one",
                                  "file": "a/one.py", "status": "ratified",
                                  "ruled_by": "keeper"}]}
    run["draft"]["units"] = [{"anchor": "a/one.py::one", "file": "a/one.py",
                              "role": "filler",
                              "parent": "b/two.py::helper",
                              "owner_area": "billing"}]
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.fam.run-x.page")
    assert 'class="method judged"' in body
    chip_idx = body.index("1 fn")
    rule_idx = body.index("<hr", chip_idx)
    judged_idx = body.index('class="method judged"', rule_idx)
    assert chip_idx < rule_idx < judged_idx


def test_19_table_chip_verb_matches_folded_per_unit_verbs():
    f = sym_file("a/one.py", symbols=[sym_symbol("one")])
    tbl_rows = [{"unit": "a/one.py", "table": "users", "op": "read",
                "site": 3},
               {"unit": "a/one.py", "table": "users", "op": "write",
                "site": 9}]
    run = lib_run("run-x", files=[f], edges_kw={
        "tables": tbl_rows,
        "table_index": {"users": {"ddl_owners": [], "readers": 1,
                                  "writers": 1}}})
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.fam.run-x.page")
    expected = fold_unit_table_ops(tbl_rows)
    assert expected == "rw"
    assert "users" in body
    assert "rw" in body


# ===========================================================================
# Freshness (tests 20-22)
# ===========================================================================

def test_20_age_from_stamp_never_from_mtime():
    f = sym_file("a/one.py", symbols=[sym_symbol("one")])
    run = lib_run("run-x", files=[f],
                 sym_kw={"generated_at": "2020-01-01T00:00:00Z"})
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.freshness.run-x")
    assert "stale" in body.lower()


def test_21_stale_threshold_from_artifact_not_a_shell_constant():
    from datetime import datetime, timedelta, timezone
    f = sym_file("a/one.py", symbols=[sym_symbol("one")])
    recent = (datetime.now(timezone.utc) - timedelta(hours=3)
             ).strftime("%Y-%m-%dT%H:%M:%SZ")
    strict = lib_run("run-x", files=[f],
                     sym_kw={"generated_at": recent, "stale_after_hours": 2})
    html_strict = build_shell([strict], None, [], [])
    body_strict = _block_body(html_strict, "audits.library.freshness.run-x")
    assert "stale" in body_strict.lower()

    lenient = lib_run("run-y", files=[f],
                      sym_kw={"generated_at": recent,
                             "stale_after_hours": 48})
    html_lenient = build_shell([lenient], None, [], [])
    body_lenient = _block_body(html_lenient, "audits.library.freshness.run-y")
    assert "stale" not in body_lenient.lower()


def test_22_absent_or_unparseable_stamp_reads_stale_with_reason():
    f = sym_file("a/one.py", symbols=[sym_symbol("one")])
    run = lib_run("run-x", files=[f], sym_kw={"generated_at": "not-a-date"})
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.freshness.run-x")
    assert "stale" in body.lower()
    assert "could not be parsed" in body


# ===========================================================================
# The wired/unlinked verdict (tests 23-26)
# ===========================================================================

def test_23_inbound_positive_is_wired_with_the_count():
    f = sym_file("a/one.py", symbols=[sym_symbol("one")])
    run = lib_run("run-x", files=[f],
                 edges_kw={"inbound": {"a/one.py": 7}, "parsed": ["*.py"]})
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.fam.run-x.page")
    assert "wired" in body.lower()
    assert "7" in body


def test_24_inbound_zero_type_parsed_is_the_coverage_bounded_sentence():
    f = sym_file("a/one.py", symbols=[sym_symbol("one")])
    run = lib_run("run-x", files=[f],
                 edges_kw={"inbound": {"a/one.py": 0}, "parsed": ["*.py"]})
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.unlinked.run-x")
    assert "nothing points at this file, as far as" in body
    assert "a file to look into" in body


def test_25_inbound_zero_type_not_parsed_is_no_dot_not_parsed_sentence():
    f = sym_file("a/one.css", lang="css", family="page", symbols=[])
    run = lib_run("run-x", files=[f],
                 edges_kw={"inbound": {}, "parsed": ["*.py"]})
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.fam.run-x.page")
    assert "not parsed for edges" in body
    assert "wired" not in body.lower()


def test_26_a_unit_with_a_route_is_never_marked_unlinked():
    f = sym_file("a/one.jsp", lang="jsp", route="/one",
                symbols=[sym_symbol("one", kind="method")])
    run = lib_run("run-x", files=[f],
                 edges_kw={"inbound": {"a/one.jsp": 0}, "parsed": ["*.jsp"]})
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.fam.run-x.page")
    assert "not parsed for edges" not in body
    assert "review queue" not in body
    unlinked_body = _block_body(html, "audits.library.unlinked.run-x")
    assert "a/one.jsp" not in unlinked_body


# ===========================================================================
# a unit web.xml denies, or that has no URL
# in the webapp's own space at all (outside webroot / under WEB-INF),
# renders NO live-route link in its "Where it lives" caption, and the
# caption names the SPECIFIC reason instead of the generic "not HTTP-
# reachable under the declared rules" fallback. `internal`'s own chip is
# unaffected -- it already renders via the existing gate!=default rule;
# nothing else on the fold changes.
# ===========================================================================

def test_g1_6_denied_unit_caption_names_the_web_xml_pattern():
    f = sym_file("admin.jsp", route=None, route_denied_by="/admin.jsp",
                access_gate="internal",
                symbols=[sym_symbol("doStuff", kind="method")])
    run = lib_run("run-x", files=[f])
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.fam.run-x.page")
    assert "container-denied by web.xml /admin.jsp — not HTTP-reachable" \
        in body
    # never the generic fallback for a NAMED reason, and never a bare URL
    assert "not HTTP-reachable under the declared rules" not in body
    # the internal chip still renders
    assert "internal" in body


def test_g1_6_unrouted_unit_caption_names_the_reason():
    reason = "under WEB-INF — never served by any servlet container"
    f = sym_file("WEB-INF/helper.jsp", route=None, route_unrouted=reason,
                access_gate="internal",
                symbols=[sym_symbol("helperFn", kind="method")])
    run = lib_run("run-x", files=[f])
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.fam.run-x.page")
    assert f"not HTTP-reachable: {reason}" in body
    assert "not HTTP-reachable under the declared rules" not in body
    assert "internal" in body


def test_g1_6_ordinary_unrouted_unit_keeps_the_generic_fallback():
    # regression guard: a unit with NO routes_cfg rule matching it (the
    # overwhelmingly common case, unrelated to routedness/web.xml) is
    # untouched -- neither key is set, so the generic
    # sentence still applies.
    f = sym_file("a/plain.py", route=None)
    run = lib_run("run-x", files=[f])
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.fam.run-x.page")
    assert "not HTTP-reachable under the declared rules" in body
    assert "container-denied by web.xml" not in body
    assert "route_unrouted" not in body


def test_m3_role_bearing_unit_keeps_a_live_route_and_shows_the_note():
    f = sym_file("restricted.jsp", route="/restricted.jsp",
                route_note="container role-restricted: keycard",
                symbols=[sym_symbol("doStuff", kind="method")])
    run = lib_run("run-x", files=[f])
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.fam.run-x.page")
    # the live route text is STILL shown -- a role restriction never nulls it
    assert "/restricted.jsp" in body
    assert "container role-restricted: keycard" in body
    assert "not HTTP-reachable" not in body


def test_break1_unverified_gate_renders_its_own_plain_words_caption():
    reason = ("web.xml carries a security-constraint this reader could "
             "not parse " + chr(0x2014) + " fail closed")
    f = sym_file("admin.jsp", route=None, route_unrouted=reason,
                access_gate="unverified",
                symbols=[sym_symbol("doStuff", kind="method")])
    run = lib_run("run-x", files=[f])
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.fam.run-x.page")
    assert "could not be verified " + chr(0x2014) + " web.xml unparseable" in body
    assert "not HTTP-reachable: " + reason not in body
    assert "unverified" in body


# ===========================================================================
# end to end, NO hand-built rows -- a
# real web.xml, read through build_inventory + build_file_plane (via the
# real build_symbols_artifact wrapper), feeds build_shell directly. The
# Every OTHER test in this file (sym_file()) hand-authors a row shaped
# like symbols.json; this one instead proves the real engine's OWN
# denial computation reaches the rendered caption, with nothing in
# between typed by a human.
# ===========================================================================

def test_n2_end_to_end_real_web_xml_denial_reaches_the_shell_caption(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "kiosk-console.jsp").write_text("<%! %>\n", encoding="utf-8")
    (root / "index.jsp").write_text("<%! %>\n", encoding="utf-8")
    web_inf = root / "WEB-INF"
    web_inf.mkdir()
    web_inf.joinpath("web.xml").write_text(
        "<?xml version=\"1.0\"?>\n"
        "<web-app>\n"
        "    <security-constraint>\n"
        "        <web-resource-collection>\n"
        "            <web-resource-name>console page</web-resource-name>\n"
        "            <url-pattern>/kiosk-console.jsp</url-pattern>\n"
        "            <!-- the console answers only on the server itself -->\n"
        "        </web-resource-collection>\n"
        "        <!-- no role is listed below -->\n"
        "        <auth-constraint/>\n"
        "        <!-- an empty role list lets nobody in -->\n"
        "    </security-constraint>\n"
        "</web-app>\n", encoding="utf-8")
    cfg = ScanConfig(routes=[{"match": "*.jsp", "url": "/{path}"}],
                     families=[{"name": "page", "label": "Pages",
                               "match": ["**"]}])
    inv = build_inventory(root, cfg)
    real_sym_artifact = build_symbols_artifact(
        root, inv["manifest"], cfg, generated_at="2026-08-25T00:00:00Z")

    run = run_fixture("run-x", symbols=real_sym_artifact, edges=None)
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.fam.run-x.page")
    assert "container-denied by web.xml /kiosk-console.jsp — not HTTP-reachable" \
        in body
    # the non-denied sibling keeps its real, engine-computed live route
    assert "/index.jsp" in body


# ===========================================================================
# the door-list field, rendered --
# one `lib-pill` chip per door string in list order, refinements as prose
# lines, esc() on every string, glossary rows for Door/Refinement.
# ===========================================================================

def test_g2_5_door_chips_render_in_list_order():
    f = sym_file("unit-x.jsp", access_gate="bearer",
                access_doors=["bearer", "keycard+origin+csrf"],
                symbols=[sym_symbol("doStuff", kind="method")])
    run = lib_run("run-x", files=[f])
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.fam.run-x.page")
    bearer_pos = body.index('<span class="lib-pill">bearer</span>')
    keycard_pos = body.index(
        '<span class="lib-pill">keycard+origin+csrf</span>')
    assert bearer_pos < keycard_pos      # source-evaluation order preserved


def test_g2_5_no_doors_renders_no_door_chip_row():
    f = sym_file("plain.py", access_gate="public",
                symbols=[sym_symbol("f")])
    run = lib_run("run-x", files=[f])
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.fam.run-x.page")
    assert "lib-doors" not in body


def test_g2_5_refinements_render_as_prose_lines():
    f = sym_file("season-totals.jsp", access_gate="bearer",
                access_doors=["bearer", "keycard+inPod(finance)"],
                access_refinements=[
                    "a narrower in-page keycard door gates a further, "
                    "write-scoped operation beyond the entry gate."],
                symbols=[sym_symbol("doStuff", kind="method")])
    run = lib_run("run-x", files=[f])
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.fam.run-x.page")
    assert ('<p class="facts lib-refinement">a narrower in-page keycard '
           'door gates a further, write-scoped operation beyond the '
           'entry gate.</p>') in body


def test_g2_5_hostile_door_and_refinement_strings_are_escaped():
    hostile_door = "keycard+<script>alert(1)</script>"
    hostile_refinement = "<img src=x onerror=alert(1)>"
    f = sym_file("hostile.jsp", access_gate="keycard",
                access_doors=[hostile_door],
                access_refinements=[hostile_refinement],
                symbols=[sym_symbol("doStuff", kind="method")])
    run = lib_run("run-x", files=[f])
    html = build_shell([run], None, [], [])
    assert "<script>alert(1)</script>" not in html
    assert "<img src=x onerror=alert(1)>" not in html
    body = _block_body(html, "audits.library.fam.run-x.page")
    assert "&lt;script&gt;" in body
    assert "&lt;img" in body
    # the page still parses as well-formed markup with the hostile
    # strings embedded -- the same "page parses" proof test_17 uses.
    parse_tree(html)


def test_g2_5_glossary_names_door_and_refinement():
    html = build_shell([lib_run("run-x")], None, [], [])
    assert "<dt>Door</dt>" in html
    assert "<dt>Refinement</dt>" in html
    assert "one alternative way to pass this unit&#x27;s entry gate" in html
    assert "a plain-words note for a real access shape a door LIST " \
        "cannot express" in html


def test_the_door_glossary_example_chip_is_a_staff_door():
    html = build_shell([lib_run("run-x")], None, [], [])
    assert "staff+origin+csrf" in html


# ===========================================================================
# the door-list field end to end, NO hand-built row -- a real negated-refusal gate, read
# through build_inventory + build_symbols_artifact (the real
# resolve_access_doors), feeds build_shell directly (the web.xml end-to-end precedent,
# applied to the door list).
# ===========================================================================

def test_g2_5_end_to_end_real_doors_reach_the_shell_caption(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "unit-x.jsp").write_text(
        '<%\n'
        '    if (!bearerKeyMatches(request) && !isGatekept(session)) {\n'
        '        response.sendError(403, "runner key or desk sign-in needed");\n'
        '        return;\n'
        '    }\n'
        '%>\n', encoding="utf-8")
    cfg = ScanConfig(
        families=[{"name": "page", "label": "Pages", "match": ["**"]}],
        access_gates=[
            {"label": "keycard", "negated_call": "isGatekept"},
            {"label": "bearer", "negated_call": "bearerKeyMatches"},
        ])
    inv = build_inventory(root, cfg)
    real_sym_artifact = build_symbols_artifact(
        root, inv["manifest"], cfg, generated_at="2026-08-25T00:00:00Z")
    run = run_fixture("run-x", symbols=real_sym_artifact, edges=None)
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.fam.run-x.page")
    assert '<span class="lib-pill">bearer</span>' in body
    assert '<span class="lib-pill">keycard</span>' in body


# ===========================================================================
# Caps and search (tests 27-30)
# ===========================================================================

def test_27_caps_never_print_a_bare_zero():
    files = [sym_file(f"a/f{i}.py", symbols=[sym_symbol("x")])
            for i in range(30)]
    run = lib_run("run-x", files=files)
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.fam.run-x.page")
    assert "0 more" not in body
    assert "more unit" in body


def test_28_depth_full_draws_everything_and_prints_no_cut_note():
    files = [sym_file(f"a/f{i}.py", symbols=[sym_symbol("x")])
            for i in range(30)]
    run = lib_run("run-x", files=files)
    html = build_shell([run], None, [], [], depth="full")
    body = _block_body(html, "audits.library.fam.run-x.page")
    assert "more unit" not in body
    assert body.count("data-lib-unit=") == 30


def test_29_search_scope_sentence_names_drawn_and_undrawn_counts():
    files = [sym_file(f"a/f{i}.py", symbols=[sym_symbol("x")])
            for i in range(30)]
    run = lib_run("run-x", files=files)
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.totals.run-x")
    assert "24" in body
    assert "6" in body
    assert "--depth full" in body


def test_30_states_cross_library_search_is_not_in_this_file():
    run = lib_run("run-x")
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.totals.run-x")
    assert "cross-library" in body.lower()
    assert "--depth full" in body
    assert "<code>ambit codelib export</code>" in body


# ===========================================================================
# unclassified units, wrong-shape JSON and the search box below;
# see test_shell_weight.py and test_shell_objects.py for the anatomy/weight
# side, and cli.py's load_cockpit_runs for the wrong-shape guard.
# ===========================================================================

# --- unclassified units must still be drawn, and the engine's DEFAULT
# config (families=[]) makes EVERY unit unclassified. sym_file()'s own
# family="page" default (above) is the exact test blind spot that would hide
# a missing board -- every test below constructs family=None explicitly. ---

def test_b1_unclassified_board_renders_and_carries_the_unit():
    files = [sym_file("a/one.py", family=None, symbols=[sym_symbol("one")])]
    html = build_shell([lib_run("run-x", files=files)], None, [], [])
    body = _block_body(html, "audits.library.fam.run-x.unclassified")
    assert "a/one.py" in body


def test_b1_default_config_every_unit_unclassified_says_so_in_plain_words():
    # the exact shape of `ambit cockpit` run against the engine's DEFAULT
    # ScanConfig (families=[]) -- the `families` field's default in
    # ambitgraph/config.py.
    files = [sym_file(f"a/f{i}.py", family=None, symbols=[sym_symbol("x")])
            for i in range(3)]
    html = build_shell([lib_run("run-x", files=files)], None, [], [])
    body = _block_body(html, "audits.library.fam.run-x.unclassified")
    assert "no families are declared in this scan&#39;s config" in body
    assert "every unit is unclassified" in body


def test_b1_partial_unclassified_does_not_claim_no_families_declared():
    files = [sym_file("a/one.py", family="page", symbols=[sym_symbol("one")]),
            sym_file("b/two.py", family=None, symbols=[sym_symbol("two")])]
    html = build_shell([lib_run("run-x", files=files)], None, [], [])
    body = _block_body(html, "audits.library.fam.run-x.unclassified")
    assert "no families are declared" not in body
    assert "b/two.py" in body


def test_b1_drawn_total_counts_include_unclassified_files():
    # 30 unclassified files under the default config -- the hero/tile
    # advertise 30, and the census must too (never 0/0, the census
    # rendering empty while the hero/tile advertise full counts).
    files = [sym_file(f"a/f{i}.py", family=None, symbols=[sym_symbol("x")])
            for i in range(30)]
    html = build_shell([lib_run("run-x", files=files)], None, [], [])
    totals = _block_body(html, "audits.library.totals.run-x")
    assert "24" in totals
    assert "6" in totals
    fam_body = _block_body(html, "audits.library.fam.run-x.unclassified")
    assert "more unit" in fam_body


# --- a valid-JSON wrong-SHAPE symbols.json/edges.json must not abort
# the ENTIRE cockpit build with a bare AttributeError outside the per-run
# try. Same fail-closed idiom as test_03 (corrupt JSON), one shape door
# earlier: valid JSON, wrong shape. ---

def _two_runs_one_bad(tmp_path, bad_symbols=None, bad_edges=None):
    from ambitgraph.cli import load_cockpit_runs
    runs_dir = tmp_path / "runs"
    good = runs_dir / "run-good" / "map"
    good.mkdir(parents=True)
    (good / "draft_map.json").write_text(json.dumps({"units": []}),
                                         encoding="utf-8")
    bad = runs_dir / "run-bad"
    (bad / "map").mkdir(parents=True)
    (bad / "map" / "draft_map.json").write_text(json.dumps({"units": []}),
                                                encoding="utf-8")
    (bad / "results").mkdir(parents=True)
    if bad_symbols is not None:
        (bad / "results" / "symbols.json").write_text(
            json.dumps(bad_symbols), encoding="utf-8")
    if bad_edges is not None:
        if bad_symbols is None:
            (bad / "results" / "symbols.json").write_text(
                json.dumps({"files": []}), encoding="utf-8")
        (bad / "results" / "edges.json").write_text(
            json.dumps(bad_edges), encoding="utf-8")
    return load_cockpit_runs(runs_dir)


def test_b2_symbols_json_wrong_shape_dict_becomes_damaged_card(tmp_path):
    runs = _two_runs_one_bad(tmp_path, bad_symbols={"files": "nope"})
    by_name = {r["name"]: r for r in runs}
    assert "error" in by_name["run-bad"]
    assert "error" not in by_name["run-good"]
    clean = [r for r in runs if "error" not in r]
    html = build_shell(clean, None, [], [])
    assert _screen(html, "overview") is not None
    assert _screen(html, "finances") is not None


def test_b2_symbols_json_top_level_array_becomes_damaged_card(tmp_path):
    runs = _two_runs_one_bad(tmp_path, bad_symbols=[1, 2, 3])
    by_name = {r["name"]: r for r in runs}
    assert "error" in by_name["run-bad"]
    clean = [r for r in runs if "error" not in r]
    build_shell(clean, None, [], [])   # must not raise


def test_b2_edges_json_top_level_array_becomes_damaged_card(tmp_path):
    runs = _two_runs_one_bad(tmp_path, bad_edges=[1, 2, 3])
    by_name = {r["name"]: r for r in runs}
    assert "error" in by_name["run-bad"]
    clean = [r for r in runs if "error" not in r]
    build_shell(clean, None, [], [])   # must not raise


# --- the scope sentence promises a search box, so one must exist. ---

def test_b3_search_input_present_scoped_to_its_run():
    files = [sym_file("a/one.py", symbols=[sym_symbol("one")])]
    html = build_shell([lib_run("run-x", files=files)], None, [], [])
    totals = _block_body(html, "audits.library.totals.run-x")
    assert 'type="search"' in totals
    assert 'data-lib-search="run-x"' in totals


def test_b3_unit_row_carries_data_lib_family():
    files = [sym_file("a/one.py", family="page", symbols=[sym_symbol("one")])]
    html = build_shell([lib_run("run-x", files=files)], None, [], [])
    fam_body = _block_body(html, "audits.library.fam.run-x.page")
    assert 'data-lib-family="page"' in fam_body


@pytest.mark.skipif(not jsexec.NODE, reason="node not available")
def test_b3_filter_predicate_is_a_case_insensitive_substring_match():
    # a jsexec proof, not a string-presence check -- the codebase's own
    # false-green class (jsexec.py's own docstring): a filter predicate
    # can be present in the source and still be behaviorally wrong.
    from ambitgraph.shell import _SHELL_JS
    fn = jsexec.extract_fn(_SHELL_JS, "cpLibRowMatches")
    script = (fn + "\nconsole.log(JSON.stringify(["
             "cpLibRowMatches('a/one.py page', 'one'), "
             "cpLibRowMatches('a/one.py page', 'ONE'), "
             "cpLibRowMatches('a/one.py page', 'zzz'), "
             "cpLibRowMatches('a/one.py page', '')]));")
    out = jsexec.node_eval(script, {})
    assert out == [True, True, False, True]


# ===========================================================================
# EDGE CASES (test_major*)
# ===========================================================================

def test_major1_edges_none_says_no_edges_json_not_all_clear():
    f = sym_file("a/one.py", symbols=[sym_symbol("one")])
    run = lib_run("run-x", files=[f], edges=False)
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.unlinked.run-x")
    assert "no edges.json for this run" in body
    assert "no inbound presence is claimed for any unit" in body
    assert "nothing is queued for review" not in body


def test_major2_uppercase_extension_is_not_falsely_unparsed():
    f = sym_file("a/One.PY", lang="py", symbols=[sym_symbol("one")])
    run = lib_run("run-x", files=[f],
                 edges_kw={"inbound": {"a/One.PY": 0}, "parsed": ["*.py"]})
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.fam.run-x.page")
    assert "not parsed for edges" not in body
    unlinked_body = _block_body(html, "audits.library.unlinked.run-x")
    assert "a/One.PY" in unlinked_body


def test_major3_unknown_sql_sites_render_and_fire_disclosure():
    f = sym_file("a/one.py", symbols=[sym_symbol("one")])
    tbl_rows = [{"unit": "a/one.py", "op": "unknown", "site": 12}]
    run = lib_run("run-x", files=[f], edges_kw={"tables": tbl_rows})
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.fam.run-x.page")
    assert "unknown SQL" in body
    assert "1 site" in body
    assert "string" in body.lower() and "concatenat" in body.lower()


def test_major4_routed_unit_with_inbound_is_still_wired_with_count():
    f = sym_file("a/one.jsp", lang="jsp", route="/one",
                symbols=[sym_symbol("one", kind="method")])
    run = lib_run("run-x", files=[f],
                 edges_kw={"inbound": {"a/one.jsp": 5}, "parsed": ["*.jsp"]})
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.fam.run-x.page")
    assert "wired" in body.lower()
    assert "5" in body


def test_major5_fold_cap_note_names_depth_full():
    files = [sym_file(f"a/f{i}.py", symbols=[sym_symbol("x")])
            for i in range(10)]
    run = lib_run("run-x", files=files)
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.fam.run-x.page")
    assert body.count("data-lib-unit=") == 10
    assert "--depth full" in body
    assert body.count('<details class="lib-fold"') == 6


def test_major6a_no_plane_page_is_identical_modulo_the_stylesheet():
    import re
    html_without = build_shell([run_fixture("run-x")], None, [], [])
    baseline = build_shell([run_fixture("run-x")], None, [], [])
    assert _screen(html_without, "audits-library") is None
    assert 'data-lib-unit="' not in html_without
    strip = lambda h: re.sub(r"<style>.*?</style>", "", h, flags=re.S)
    assert strip(html_without) == strip(baseline)


def test_major6b_six_run_budget_fixture_carries_no_library_markup():
    from test_shell_weight import big_run
    runs = [big_run("r1", baseline=None), big_run("r2", baseline="r1"),
           big_run("r3", baseline="r2"), big_run("r4"),
           big_run("r5", baseline="r4"), big_run("r6")]
    html = build_shell(runs, None, [], [])
    assert "audits-library" not in html
    assert 'data-lib-unit="' not in html


# ===========================================================================
# EDGE CASES (test_minor*)
# ===========================================================================

def test_minor1_hostile_scalar_lines_and_threshold_are_coerced():
    hostile = "<img src=x onerror=alert(1)>"
    f = sym_file("a/one.py", symbols=[sym_symbol("one")])
    f["lines"] = hostile
    run = lib_run("run-x", files=[f], sym_kw={"stale_after_hours": hostile})
    html = build_shell([run], None, [], [])
    assert "onerror" not in html
    assert "<img" not in html
    body = _block_body(html, "audits.library.fam.run-x.page")
    assert "0 ln" in body


def test_minor2_family_title_not_double_escaped():
    f = sym_file("a/one.py", family="R&D", symbols=[sym_symbol("one")])
    html = build_shell([lib_run("run-x", files=[f])], None, [], [])
    assert "R&amp;D" in html
    assert "R&amp;amp;D" not in html


def test_minor3_audits_tile_count_matches_the_actual_depth():
    a = lib_run("run-a", repo="C:/repos/acme",
               files=[sym_file("x.py", symbols=[sym_symbol("f")])])
    b = lib_run("run-b", baseline_name="run-a", repo="C:/repos/acme",
               files=[sym_file("x.py", symbols=[sym_symbol("f")]),
                      sym_file("y.py", symbols=[sym_symbol("g")])])
    html_auto = build_shell([a, b], None, [], [])
    html_full = build_shell([a, b], None, [], [], depth="full")
    hero_auto = _screen(html_auto, "audits-scans").children[0]
    hero_full = _screen(html_full, "audits-scans").children[0]
    tile_auto = " ".join(_texts(_find_all(_find_all(hero_auto, "nav")[0],
                                          "a")[2]))
    tile_full = " ".join(_texts(_find_all(_find_all(hero_full, "nav")[0],
                                          "a")[2]))
    assert "2 unit" in tile_auto
    assert "3 unit" in tile_full


def test_minor4_two_repos_render_distinct_block_titles():
    a_files = [sym_file("a.py", symbols=[sym_symbol("f")])]
    b_files = [sym_file("b.py", symbols=[sym_symbol("g")])]
    r1 = lib_run("run-a", repo="C:/repos/acme", files=a_files)
    r2 = lib_run("run-b", repo="C:/repos/other", files=b_files)
    html = build_shell([r1, r2], None, [], [])
    assert "Freshness and provenance — run-a" in html
    assert "Freshness and provenance — run-b" in html


def test_minor5_absent_or_zero_threshold_attributes_to_the_console_default():
    f = sym_file("a/one.py", symbols=[sym_symbol("one")])
    absent = lib_run("run-x", files=[f], sym_kw={"stale_after_hours": None})
    zero = lib_run("run-y", files=[f], sym_kw={"stale_after_hours": 0})
    for run, screen_run in ((absent, "run-x"), (zero, "run-y")):
        html = build_shell([run], None, [], [])
        body = _block_body(html, f"audits.library.freshness.{screen_run}")
        assert "this artifact declares no threshold" in body
        assert "48-hour default" in body
        assert "the Cockpit&#39;s own 48-hour default applies" in body
        assert "Console" not in body
        assert "the artifact&#39;s own 48-hour threshold" not in body


def test_library_copy_names_no_outside_page():
    """The Code library's glossary and search note state the product's own
    facts and send the reader to nothing the product does not ship."""
    from ambitgraph.shell import _GLOSSARY
    rows = dict(_GLOSSARY["audits-library"])
    assert rows["Unit"] == ("one file the scan read — the unit of code; its "
                            "id, and the `?u=` value of any link to it, is "
                            "this same path.")
    assert rows["Access gate"].endswith(
        "that word means something else entirely in this engine. It is "
        "always the base credential of the FIRST door below.")
    for term, definition in _GLOSSARY["audits-library"]:
        assert "your page" not in definition, term
    html = build_shell([lib_run()], None, [], [])
    assert ("or search the file <code>ambit codelib export</code> writes "
            "from this same scan.") in html
    assert "code-library page" not in html


def test_minor6_links_fold_shows_inverted_lists():
    f = sym_file("a/one.py", symbols=[sym_symbol("one")])
    g = sym_file("b/two.py", symbols=[sym_symbol("two")])
    inc = [{"src_file": "b/two.py", "target_file": "a/one.py",
           "kind": "static", "line": 3, "resolved": True}]
    calls = [{"caller_unit": "b/two.py", "callee_unit": "a/one.py",
             "n_sites": 4, "first_site": 10, "via_symbols": ["one"]}]
    run = lib_run("run-x", files=[f, g],
                 edges_kw={"includes": inc, "calls": calls})
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.fam.run-x.page")
    assert "included by" in body.lower()
    assert "called by" in body.lower()
    assert "b/two.py" in body


def test_minor7_not_parsed_is_prose_not_a_verdict_pill():
    f = sym_file("a/one.css", lang="css", symbols=[])
    run = lib_run("run-x", files=[f],
                 edges_kw={"inbound": {}, "parsed": ["*.py"]})
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.fam.run-x.page")
    assert "not parsed for edges" in body
    assert "lib-notparsed" not in body


def test_minor8_access_gate_default_comes_from_the_run_not_hardcoded():
    default_gate = sym_file("a/one.py", access_gate="admin",
                            symbols=[sym_symbol("one")])
    other_gate = sym_file("b/two.py", access_gate="special",
                          symbols=[sym_symbol("two")])
    run = lib_run("run-x", files=[default_gate, other_gate])
    run["access_gate_default"] = "admin"
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.fam.run-x.page")
    # isolate the row HEADER (the chips) -- the fold's own "Where it
    # lives" caption always states the access gate as a fact regardless
    # of the default; only the header CHIP is suppressed for a unit that
    # matches the run's own declared default.
    one_hd_start = body.index('data-lib-unit="a/one.py"')
    one_hd_end = body.index("</div>", one_hd_start)
    two_hd_start = body.index('data-lib-unit="b/two.py"')
    two_hd_end = body.index("</div>", two_hd_start)
    one_hd = body[one_hd_start:one_hd_end]
    two_hd = body[two_hd_start:two_hd_end]
    assert "admin" not in one_hd
    assert "special" in two_hd


def test_minor9_every_lib_class_in_markup_has_a_css_rule_and_vice_versa():
    import re
    from ambitgraph.shell import _SHELL_CSS
    classified = sym_file("a/one.py", family="page", desc="a header",
                          access_doors=["keycard+origin+csrf"],
                          access_refinements=["a review-fixpass CSS check refinement"],
                          symbols=[sym_symbol("one")])
    unclassified = sym_file("b/two.py", family=None,
                            symbols=[sym_symbol("two")])
    wired = sym_file("c/three.py", symbols=[sym_symbol("three")])
    notparsed = sym_file("d/four.css", lang="css", symbols=[])
    run = lib_run(
        "run-rich", repo="C:/repos/richfixture",
        files=[classified, unclassified, wired, notparsed],
        edges_kw={"inbound": {"c/three.py": 2}, "parsed": ["*.py"],
                 "tables": [{"unit": "a/one.py", "table": "users",
                            "op": "read", "site": 1}],
                 "table_index": {"users": {"ddl_owners": [], "readers": 1,
                                           "writers": 0}}})
    run["duplication"] = {"clusters": [
        {"id": "dupZ", "size": 2, "medoid": "a/one.py::one",
        "mean_similarity": 0.9, "mean_drift": 0.0, "members": [
            {"file": "a/one.py", "line": 1, "anchor": "a/one.py::one",
            "drift": 0.0},
            {"file": "b/two.py", "line": 1, "anchor": "b/two.py::two",
            "drift": 0.0}]}],
        "unanchored": [], "too_short": [],
        "stats": {"units_total": 2, "units_with_snippets": 2,
                 "units_in_clusters": 2, "clusters": 1,
                 "duplication_rate": 1.0, "capped_shingles": 0}}
    older = lib_run("run-a", repo="C:/repos/acme")
    newer = lib_run("run-b", baseline_name="run-a", repo="C:/repos/acme")
    html = build_shell([run, older, newer], None, [], [])
    markup_classes = set()
    for m in re.finditer(r'class="([^"]*)"', html):
        for tok in m.group(1).split():
            if tok.startswith("lib-"):
                markup_classes.add(tok)
    css_classes = set(re.findall(r'\.(lib-[\w-]+)', _SHELL_CSS))
    missing_rules = markup_classes - css_classes
    dead_rules = css_classes - markup_classes
    assert not missing_rules, f"markup classes with no CSS rule: {missing_rules}"
    assert not dead_rules, f"CSS rules matching no markup class: {dead_rules}"


def test_minor10_family_tile_pluralizes_and_empty_state_has_no_zero_badge():
    f = sym_file("a/one.py", family="page", symbols=[sym_symbol("one")])
    html = build_shell([lib_run("run-x", files=[f])], None, [], [])
    fam_summary = _block_body(html, "audits.library.families.run-x")
    assert "1 units" not in fam_summary
    assert "1 symbols" not in fam_summary
    idx = html.index('data-panel="audits.library.tables.run-x"')
    hd_end = html.index('cp-panel__bd', idx)
    header_html = html[idx:hd_end]
    assert 'cp-panel__count' not in header_html


def test_minor11_family_header_renders_name_verbatim_no_titlecase():
    f = sym_file("a/one.py", family="ops", symbols=[sym_symbol("one")])
    html = build_shell([lib_run("run-x", files=[f])], None, [], [])
    assert ">ops — 1 unit" in html
    assert "Ops —" not in html


def test_minor12a_freshness_shows_the_raw_stamp_hero_names_instrument_and_run():
    f = sym_file("a/one.py", symbols=[sym_symbol("one")])
    run = lib_run("run-x", files=[f],
                 sym_kw={"generated_at": "2026-08-22T09:14:03Z"})
    html = build_shell([run], None, [], [])
    fresh_body = _block_body(html, "audits.library.freshness.run-x")
    assert "2026-08-22T09:14:03Z" in fresh_body
    lib_screen = _screen(html, "audits-library")
    sub_text = "".join(_texts(lib_screen.children[0]))
    assert "ambitgraph.symbols" in sub_text
    assert "run-x" in sub_text


def test_minor12b_coverage_summary_names_the_parsed_globs():
    f = sym_file("a/one.py", symbols=[sym_symbol("one")])
    run = lib_run("run-x", files=[f],
                 edges_kw={"inbound": {"a/one.py": 0},
                          "parsed": ["*.py", "*.jsp"]})
    html = build_shell([run], None, [], [])
    unlinked_body = _block_body(html, "audits.library.unlinked.run-x")
    assert "*.py" in unlinked_body
    assert "*.jsp" in unlinked_body


# ===========================================================================
# EDGE CASES (test_note*)
# ===========================================================================

def test_note1_future_stamp_is_its_own_case():
    from datetime import datetime, timedelta, timezone
    future = (datetime.now(timezone.utc) + timedelta(hours=5)
             ).strftime("%Y-%m-%dT%H:%M:%SZ")
    f = sym_file("a/one.py", symbols=[sym_symbol("one")])
    run = lib_run("run-x", files=[f], sym_kw={"generated_at": future})
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.freshness.run-x")
    assert "future" in body.lower()
    assert "clock disagrees" in body.lower()
    assert "stale" in body.lower()


def test_note2_superseded_only_plane_still_draws_a_board():
    a = lib_run("run-a", repo="C:/repos/acme")
    b = run_fixture("run-b", baseline_name="run-a")
    html = build_shell([a, b], None, [], [])
    assert _screen(html, "audits-library") is not None
    assert html.count('data-panel="audits.library.freshness.') == 1
    assert 'data-panel="audits.library.freshness.run-a"' in html


# ===========================================================================
# coverage_bounds -- inventory.json's own declared scan bounds
# (max_file_bytes, skip_minified, ...), threaded through load_cockpit_runs
# so a file excluded BEFORE symbols.py ever read it is named in this
# screen's own "what was read, skipped, and could not be seen" disclosure,
# not silently absent.
# ===========================================================================

def _cb(bound="max_file_bytes", value=400000, active=True,
       description="files larger than 400000 bytes are excluded",
       files=("big.jsp",)):
    files = list(files)
    return {"bounds": [{"bound": bound, "value": value, "active": active,
                        "description": description,
                        "excluded_count": len(files),
                        "excluded_files": files}],
           "total_excluded": len(files), "honest_empty": not files}


def test_cb1_excluded_bound_named_in_the_coverage_details():
    f = sym_file("a/one.py", symbols=[sym_symbol("one")])
    run = lib_run("run-x", files=[f], coverage_bounds=_cb())
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.totals.run-x")
    assert "max_file_bytes" in body
    assert "big.jsp" in body
    assert "1 file" in body


def test_cb2_inactive_or_zero_cost_bound_says_nothing_drop_every_zero():
    f = sym_file("a/one.py", symbols=[sym_symbol("one")])
    run = lib_run("run-x", files=[f],
                 coverage_bounds=_cb(bound="skip_minified", files=()))
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.totals.run-x")
    assert "skip_minified" not in body


def test_cb3_absent_coverage_bounds_leaves_the_output_byte_identical():
    f = sym_file("a/one.py", symbols=[sym_symbol("one")])
    run = lib_run("run-x", files=[f])
    assert run.get("coverage_bounds") is None      # lib_run's own default
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.totals.run-x")
    assert "excluded" not in body


def test_cb4_many_excluded_files_capped_with_a_more_note():
    f = sym_file("a/one.py", symbols=[sym_symbol("one")])
    files = [f"big{i}.jsp" for i in range(20)]
    run = lib_run("run-x", files=[f], coverage_bounds=_cb(files=files))
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.totals.run-x")
    assert "big0.jsp" in body
    assert "more file" in body
    assert "big19.jsp" not in body      # past the 8-item cap


def test_cb5_hostile_bound_text_is_escaped():
    f = sym_file("a/one.py", symbols=[sym_symbol("one")])
    hostile = "</script><script>alert(1)</script>"
    run = lib_run("run-x", files=[f], coverage_bounds=_cb(
        bound=hostile, description=hostile, files=[hostile]))
    html = build_shell([run], None, [], [])
    assert "<script>alert" not in html
    parse_tree(html)   # must not choke -- the page still parses


def test_cb6_multiple_bounds_each_get_their_own_row():
    f = sym_file("a/one.py", symbols=[sym_symbol("one")])
    cb = {"bounds": [
        {"bound": "max_file_bytes", "value": 100, "active": True,
         "description": "d1", "excluded_count": 1,
         "excluded_files": ["big.jsp"]},
        {"bound": "exclude_dirs", "value": [".git"], "active": True,
         "description": "d2", "excluded_count": 1,
         "excluded_files": [".git/hooks/pre-commit"]},
    ], "total_excluded": 2, "honest_empty": False}
    run = lib_run("run-x", files=[f], coverage_bounds=cb)
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.totals.run-x")
    assert "max_file_bytes" in body and "big.jsp" in body
    assert "exclude_dirs" in body and ".git/hooks/pre-commit" in body


# ===========================================================================
# "unknown" beats a manufactured
# zero, both consumers. cli.py's load_cockpit_runs must not degrade an
# older scan's missing coverage_bounds key to a bare Python None; the
# Cockpit's own library block would silently render nothing over it (test_cb3
# above -- a run dict that never carries the key at all, the
# common case for the hundreds of OTHER fixtures across this suite that
# don't touch coverage bounds, must stay byte-identical). But a REAL
# older scan loaded off disk is a different case: the loader
# converts that None into the declared:false UNKNOWN idiom, and the block
# renders it in plain words instead of staying silent.
# ===========================================================================

def test_cb7_undeclared_bounds_renders_plain_words_not_silent():
    f = sym_file("a/one.py", symbols=[sym_symbol("one")])
    run = lib_run("run-x", files=[f], coverage_bounds={
        "declared": False,
        "note": "coverage bounds were not recorded by this scan — it "
                "predates declaration; exclusions unknown",
    })
    html = build_shell([run], None, [], [])
    body = _block_body(html, "audits.library.totals.run-x")
    assert "exclusions unknown" in body


def test_cb8_cli_loader_converts_missing_bounds_to_unknown_not_bare_null(
        tmp_path):
    from ambitgraph.cli import load_cockpit_runs
    from ambitgraph.config import ScanConfig
    from ambitgraph.inventory import unknown_coverage_bounds
    from ambitgraph.pipeline import advance

    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.py").write_text("def f():\n    pass\n", encoding="utf-8")
    runs_dir = tmp_path / "runs"
    out = runs_dir / "run-old"
    advance(root, ScanConfig(), out)
    # load_cockpit_runs only considers a child a candidate run when it has
    # map/draft_map.json (advance() stops before the first LLM stage and
    # never writes one) -- same minimal marker _two_runs_one_bad() above
    # uses for the same reason.
    (out / "map").mkdir(parents=True, exist_ok=True)
    (out / "map" / "draft_map.json").write_text(
        json.dumps({"units": []}), encoding="utf-8", newline="\n")
    # simulate an older scan -- an
    # inventory.json which has no "coverage_bounds" key
    inv_path = out / "inventory.json"
    inv = json.loads(inv_path.read_text(encoding="utf-8"))
    del inv["coverage_bounds"]
    inv_path.write_text(json.dumps(inv), encoding="utf-8", newline="\n")

    runs = load_cockpit_runs(runs_dir)
    run = next(r for r in runs if r["name"] == "run-old")
    assert run["coverage_bounds"] == unknown_coverage_bounds()


# ===========================================================================
# excluded_count never reaches the HTML raw
# (shell.py, the coverage-bounds detail rows) -- a tampered
# inventory.json with a hostile string there (e.g. an img/onerror payload)
# injects nothing. Coerced via the file's own _num() idiom, matching the three
# sibling fields a few lines up (includes/references/tables counts).
# ===========================================================================

def test_cb9_hostile_excluded_count_is_coerced_not_interpolated_raw():
    f = sym_file("a/one.py", symbols=[sym_symbol("one")])
    hostile = "<img src=x onerror=alert(1)>"
    cb = {"bounds": [
        {"bound": "max_file_bytes", "value": 100, "active": True,
         "description": "d1", "excluded_count": hostile,
         "excluded_files": ["big.jsp"]},
    ], "total_excluded": 1, "honest_empty": False}
    run = lib_run("run-x", files=[f], coverage_bounds=cb)
    html = build_shell([run], None, [], [])
    assert "onerror" not in html
    assert "<img" not in html
    parse_tree(html)   # must not choke -- the page still parses
