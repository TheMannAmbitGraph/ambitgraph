"""results/architecture.json -- what the import graph says about a whole project.

These pins own the producer's half of the contract: which groups of files sit
on which, where imports run in a ring, which files everything else leans on,
and where one group reaches into another. Every input here is a hand-built
pair of the two artifacts the producer reads -- symbols.json's file rows and
edges.json's import rows -- so each expectation can be checked by eye. The
run-level pins in test_architecture_run.py prove the same rows come out of a
real scan, so a belief about the input's shape cannot hide in these fixtures.
"""
import dataclasses
import json
import random

from ambitgraph import langs as lang_specs
from ambitgraph.config import ScanConfig
from ambitgraph.inventory import unknown_coverage_bounds


# ===========================================================================
# the hand-built project
# ===========================================================================

def _architecture():
    """The module under test, imported on first use.

    Imported here rather than at the top of the file so that, before the
    module exists, each pin fails under its own name instead of the whole file
    failing once at collection.
    """
    from ambitgraph import architecture
    return architecture


def _artifacts(groups, imports, *, langs=None, read=("*.py",), extra_rows=()):
    """A symbols.json and edges.json pair built from plain lists.

    @param groups: each file's group, keyed by the file's path (dict)
    @param imports: (importing file, imported file, line) triples, each a
        resolved import row (list)
    @param langs: a language per file where it is not Python (dict | None)
    @param read: edges.json's coverage["parsed"] as the real artifact carries
        it -- the patterns of every language with an include or a call
        grammar -- which the producer does not consult (tuple)
    @param extra_rows: import rows added as written, for rows a triple cannot
        say (tuple)
    @return: the two artifacts as the producer receives them (tuple)
    """
    langs = langs or {}
    files = [{"uid": uid, "lang": langs.get(uid, "py"), "group": group}
             for uid, group in sorted(groups.items())]
    rows = [{"src_file": source, "target_file": target, "kind": "import",
             "line": line, "resolved": True}
            for source, target, line in imports]
    rows.extend(extra_rows)
    symbols_artifact = {"generated_at": "2030-01-02T03:04:05Z", "files": files}
    edges_artifact = {"coverage": {"parsed": list(read), "skipped": []},
                      "includes": rows}
    return symbols_artifact, edges_artifact


def _build_from(symbols_artifact, edges_artifact, **kwargs):
    """The architecture artifact for an already-built artifact pair."""
    return _architecture().build_architecture_artifact(
        symbols_artifact, edges_artifact, ScanConfig(),
        generated_at=symbols_artifact["generated_at"], **kwargs)


def _build(groups, imports, **kwargs):
    """The architecture artifact for one hand-built project."""
    return _build_from(*_artifacts(groups, imports, **kwargs))


def _layer(artifact, name):
    """The one layer row with this name, or a failure naming what was found."""
    found = [layer for layer in artifact["layers"] if layer["name"] == name]
    assert len(found) == 1, "layer %r: found %r" % (
        name, [layer["name"] for layer in artifact["layers"]])
    return found[0]


# ===========================================================================
# layers, their direction, and their depth
# ===========================================================================

def test_every_file_sits_in_exactly_one_layer_and_the_layer_counts_add_up_to_the_file_count():
    """A file nobody imports and that imports nothing is still part of the
    project, so it still sits in its layer and is still counted."""
    artifact = _build({"garden/soil.py": "garden", "garden/water.py": "garden",
                       "shed/tools.py": "shed", "notes.py": "(root)"}, [])
    assert [layer["name"] for layer in artifact["layers"]] == [
        "(root)", "garden", "shed"]
    assert _layer(artifact, "garden")["units"] == 2
    assert sum(layer["units"] for layer in artifact["layers"]) == 4


def test_a_layer_that_imports_another_names_it_and_is_named_back():
    """Direction is the whole point of a layer drawing, so both ends of a
    dependence say it. An import inside one layer is not a dependence of that
    layer on itself."""
    artifact = _build({"garden/soil.py": "garden", "garden/water.py": "garden",
                       "shed/tools.py": "shed"},
                      [("shed/tools.py", "garden/soil.py", 1),
                       ("garden/soil.py", "garden/water.py", 1)])
    shed, garden = _layer(artifact, "shed"), _layer(artifact, "garden")
    assert shed["depends_on"] == ["garden"]
    assert shed["depended_on_by"] == []
    assert garden["depended_on_by"] == ["shed"]
    assert garden["depends_on"] == []


def test_depth_follows_the_longest_chain_of_imports_not_the_shortest():
    """top imports mid and base; mid imports base. base sits under mid, so it
    is two layers down even though top also reaches it in one step."""
    artifact = _build({"top/a.py": "top", "mid/b.py": "mid", "base/c.py": "base"},
                      [("top/a.py", "mid/b.py", 1),
                       ("mid/b.py", "base/c.py", 1),
                       ("top/a.py", "base/c.py", 2)])
    assert [_layer(artifact, name)["depth"] for name in ("top", "mid", "base")] \
        == [0, 1, 2]


def test_two_layers_that_import_each_other_share_one_depth_and_name_each_other():
    """When two layers import each other neither sits on the other, so they
    share a depth and each names the other. A layer outside any ring carries
    no ring_with at all."""
    artifact = _build({"north/a.py": "north", "north/d.py": "north",
                       "south/b.py": "south", "south/c.py": "south",
                       "deep/e.py": "deep"},
                      [("north/a.py", "south/b.py", 1),
                       ("south/c.py", "north/d.py", 1),
                       ("south/b.py", "deep/e.py", 1)])
    north, south, deep = (_layer(artifact, name)
                          for name in ("north", "south", "deep"))
    assert north["depth"] == south["depth"] == 0
    assert deep["depth"] == 1
    assert north["ring_with"] == ["south"]
    assert south["ring_with"] == ["north"]
    assert "ring_with" not in deep


# ===========================================================================
# cycles
# ===========================================================================

def test_a_ring_of_three_files_is_reported_once_with_every_hop_and_its_line():
    artifact = _build({"loop/a.py": "loop", "loop/b.py": "loop",
                       "loop/c.py": "loop"},
                      [("loop/a.py", "loop/b.py", 3),
                       ("loop/b.py", "loop/c.py", 4),
                       ("loop/c.py", "loop/a.py", 5)])
    assert artifact["cycles"] == [{
        "size": 3,
        "units": ["loop/a.py", "loop/b.py", "loop/c.py"],
        "ring": [{"from": "loop/a.py", "to": "loop/b.py", "line": 3},
                 {"from": "loop/b.py", "to": "loop/c.py", "line": 4},
                 {"from": "loop/c.py", "to": "loop/a.py", "line": 5}]}]


def test_a_forty_file_tangle_lists_every_file_though_its_shortest_ring_is_two_hops():
    """Forty files import each other in one long loop, and the second file
    also imports the first. The shortest ring is those two, but all forty are
    tangled, and a reader shown only the ring would think the knot was small.
    A hop's line is the first line that makes it, however many rows repeat it.
    """
    names = ["tangle/t%02d.py" % index for index in range(40)]
    chain = [(names[index], names[(index + 1) % 40], 1) for index in range(40)]
    shortcut = [(names[1], names[0], 2), (names[0], names[1], 9)]
    artifact = _build({name: "tangle" for name in names}, chain + shortcut)
    assert len(artifact["cycles"]) == 1
    cycle = artifact["cycles"][0]
    assert cycle["size"] == 40
    assert cycle["units"] == names
    assert cycle["ring"] == [
        {"from": names[0], "to": names[1], "line": 1},
        {"from": names[1], "to": names[0], "line": 2}]


def test_a_file_that_imports_itself_is_counted_and_never_drawn_as_a_ring():
    artifact = _build({"lone/self.py": "lone"}, [], extra_rows=[
        {"src_file": "lone/self.py", "target_file": "lone/self.py",
         "kind": "import", "line": 1, "resolved": True}])
    assert artifact["cycles"] == []
    assert artifact["hubs"] == []
    assert artifact["coverage"]["rows"]["self_import"] == 1


# ===========================================================================
# the import rows themselves: which draw an edge, and how each is counted
# ===========================================================================

def test_an_import_that_leaves_the_scan_draws_nothing_and_is_counted():
    """An import of something outside the project is a fact about the project,
    but not an edge between two of its files. Each way a row can fail to
    become an edge is counted under its own name."""
    artifact = _build({"app/main.py": "app"}, [], extra_rows=[
        {"src_file": "app/main.py", "target_file": "requests",
         "kind": "import", "line": 1, "resolved": False},
        {"src_file": "app/main.py", "target_file": "gone/missing.py",
         "kind": "import", "line": 2, "resolved": True}])
    assert _layer(artifact, "app")["depends_on"] == []
    assert artifact["coverage"]["rows"] == {
        "read": 2, "drawn": 0, "unresolved": 1, "target_not_a_unit": 1,
        "self_import": 0}


def test_an_unresolved_import_is_counted_under_the_reason_the_edges_pass_gave_it():
    """An import held because it could name two files is a missing edge
    inside the project, not an import that leaves it, and a layer drawn with
    no line where that edge would be needs the reason beside it. A row the
    edges pass gave no reason is one nothing in the scan matched."""
    held = {"src_file": "tests/test_app.py", "target_file": "app",
            "kind": "import", "line": 1, "resolved": False,
            "unresolved_reason": "cross_root_import_held"}
    artifact = _build({"tests/test_app.py": "tests"}, [], extra_rows=[
        held, dict(held, line=2),
        {"src_file": "tests/test_app.py", "target_file": "json",
         "kind": "import", "line": 3, "resolved": False}])
    coverage = artifact["coverage"]
    assert coverage["unresolved_by_reason"] == {
        "cross_root_import_held": 2, "none_recorded": 1}
    assert sum(coverage["unresolved_by_reason"].values()) == \
        coverage["rows"]["unresolved"]


def test_every_kind_of_import_row_draws_an_edge_and_is_counted_by_kind():
    artifact = _build({"web/page.js": "web", "web/lib.js": "web",
                       "web/late.js": "web", "web/again.js": "web"}, [],
                      langs={"web/page.js": "js", "web/lib.js": "js",
                             "web/late.js": "js", "web/again.js": "js"},
                      read=("*.js",),
                      extra_rows=[
                          {"src_file": "web/page.js", "target_file": "web/lib.js",
                           "kind": "import", "line": 1, "resolved": True},
                          {"src_file": "web/page.js", "target_file": "web/late.js",
                           "kind": "dynamic-import", "line": 2, "resolved": True},
                          {"src_file": "web/lib.js", "target_file": "web/again.js",
                           "kind": "reexport", "line": 1, "resolved": True}])
    assert artifact["coverage"]["rows"]["drawn"] == 3
    assert artifact["coverage"]["drawn_by_kind"] == {
        "dynamic-import": 1, "import": 1, "reexport": 1}
    hubs = {hub["unit"]: hub for hub in artifact["hubs"]}
    assert set(hubs) == {"web/lib.js", "web/late.js", "web/again.js"}


# ===========================================================================
# hubs
# ===========================================================================

def test_hubs_are_counted_by_distinct_importers_and_the_cap_states_its_remainder():
    """Hub number k is imported by every user file from k on, so the counts
    fall one by one. The first user imports the first hub twice; it is still
    one importer."""
    cap = _architecture().HUBS_CAP
    total = cap + 3
    hubs = ["core/h%02d.py" % index for index in range(total)]
    users = ["users/u%02d.py" % index for index in range(total)]
    imports = [(users[user], hubs[hub], 1)
               for hub in range(total) for user in range(hub, total)]
    imports.append((users[0], hubs[0], 7))
    groups = {name: "core" for name in hubs}
    groups.update({name: "users" for name in users})
    artifact = _build(groups, imports)
    assert len(artifact["hubs"]) == cap
    assert artifact["hubs"][0] == {"unit": hubs[0], "used_by": total, "uses": 0}
    assert [hub["used_by"] for hub in artifact["hubs"]] == list(
        range(total, total - cap, -1))
    assert artifact["caps"]["hubs"] == cap
    assert artifact["caps"]["hubs_omitted"] == 3


def test_hubs_with_equal_counts_are_ordered_by_name_and_carry_what_they_use():
    """alpha and zeta are each imported once, and the file importing zeta
    sorts before the file importing alpha, so an order that followed the
    importers instead of the names would put zeta first."""
    artifact = _build({"zeta/z.py": "zeta", "alpha/a.py": "alpha",
                       "early/e.py": "early", "late/l.py": "late",
                       "core/c.py": "core"},
                      [("early/e.py", "zeta/z.py", 1),
                       ("late/l.py", "alpha/a.py", 1),
                       ("early/e.py", "core/c.py", 2),
                       ("late/l.py", "core/c.py", 2),
                       ("alpha/a.py", "core/c.py", 1)])
    assert artifact["hubs"] == [
        {"unit": "core/c.py", "used_by": 3, "uses": 0},
        {"unit": "alpha/a.py", "used_by": 1, "uses": 1},
        {"unit": "zeta/z.py", "used_by": 1, "uses": 0}]


# ===========================================================================
# boundaries
# ===========================================================================

def test_a_boundary_counts_distinct_file_pairs_and_names_the_files_that_cross_it():
    """tools imports soil on two lines: one pair. rake imports soil and water:
    two more. Nothing in the garden imports the shed, so there is no boundary
    the other way."""
    artifact = _build({"shed/tools.py": "shed", "shed/rake.py": "shed",
                       "garden/soil.py": "garden", "garden/water.py": "garden"},
                      [("shed/tools.py", "garden/soil.py", 1),
                       ("shed/tools.py", "garden/soil.py", 2),
                       ("shed/rake.py", "garden/soil.py", 1),
                       ("shed/rake.py", "garden/water.py", 2)])
    assert artifact["boundaries"] == [{
        "from": "shed", "to": "garden", "crossings": 3,
        "through": ["shed/rake.py", "shed/tools.py"], "through_omitted": 0}]


def test_a_boundary_crossed_by_more_files_than_the_cap_states_its_remainder():
    cap = _architecture().THROUGH_CAP
    crossers = ["many/f%02d.py" % index for index in range(cap + 2)]
    groups = {name: "many" for name in crossers}
    groups["one/target.py"] = "one"
    artifact = _build(groups, [(name, "one/target.py", 1) for name in crossers])
    boundary = artifact["boundaries"][0]
    assert boundary["crossings"] == cap + 2
    assert boundary["through"] == crossers[:cap]
    assert boundary["through_omitted"] == 2
    assert artifact["caps"]["through_per_boundary"] == cap


# ===========================================================================
# absence, and the languages this engine cannot read
# ===========================================================================

def test_a_project_with_no_imports_has_its_layers_and_no_cycles_hubs_or_boundaries():
    """Zero is the finding here, so every list is written and empty rather
    than left out, and every layer still has its depth."""
    artifact = _build({"one/a.py": "one", "two/b.py": "two"}, [])
    assert artifact["cycles"] == []
    assert artifact["hubs"] == []
    assert artifact["boundaries"] == []
    assert artifact["caps"]["hubs_omitted"] == 0
    assert [layer["depth"] for layer in artifact["layers"]] == [0, 0]


def test_a_language_whose_imports_are_not_read_is_named_so_no_cycle_count_claims_it():
    """No cycles found among the Python files says nothing about a file in a
    language this engine has no grammar for, so that file is named. A file
    with no language is named by its pattern."""
    artifact = _build({"app/main.py": "app", "app/view.zz": "app",
                       "app/site.css": "app"}, [],
                      langs={"app/view.zz": "zz", "app/site.css": ""})
    coverage = artifact["coverage"]
    assert coverage["languages_present"] == {"*.css": 1, "py": 1, "zz": 1}
    assert coverage["imports_read"] == {"py": 1}
    assert coverage["imports_not_read"] == {"*.css": 1, "zz": 1}


def test_a_language_read_for_its_calls_alone_is_named_among_imports_not_read(monkeypatch):
    """A language read for its calls but not its imports draws no import
    row, so its files' imports were not read -- although edges.json's parsed
    list names its pattern, because that list covers both lanes."""
    go = next(spec for spec in lang_specs.LANGS if spec.tag == "go")
    call_only = dataclasses.replace(go, tag="zz", naming_exts=frozenset({".zz"}),
                                    include_lane=False, call_lane=True)
    monkeypatch.setattr(lang_specs, "LANGS", (*lang_specs.LANGS, call_only))
    artifact = _build({"app/main.py": "app", "app/run.zz": "app"}, [],
                      langs={"app/run.zz": "zz"}, read=("*.py", "*.zz"))
    assert artifact["coverage"]["imports_read"] == {"py": 1}
    assert artifact["coverage"]["imports_not_read"] == {"zz": 1}


# ===========================================================================
# the walk itself
# ===========================================================================

def test_a_five_thousand_file_import_ring_and_a_five_thousand_layer_chain_are_walked():
    """A walk that recurses once per file would stop at Python's recursion
    limit long before a large project's longest chain ends."""
    names = ["chain/c%04d.py" % index for index in range(5000)]
    ring = [(names[index], names[(index + 1) % 5000], 1) for index in range(5000)]
    artifact = _build({name: "chain" for name in names}, ring)
    assert artifact["cycles"][0]["size"] == 5000

    layered = {name: "layer%04d" % index for index, name in enumerate(names)}
    chain = [(names[index], names[index + 1], 1) for index in range(4999)]
    artifact = _build(layered, chain)
    assert _layer(artifact, "layer4999")["depth"] == 4999


def test_two_builds_of_one_project_write_the_same_bytes_whatever_order_the_rows_arrive_in():
    names = ["tangle/t%02d.py" % index for index in range(12)]
    imports = [(names[index], names[(index + 3) % 12], index + 1)
               for index in range(12)]
    imports += [("shed/tools.py", names[0], 1), ("shed/rake.py", names[5], 2)]
    groups = {name: "tangle" for name in names}
    groups.update({"shed/tools.py": "shed", "shed/rake.py": "shed"})
    symbols_artifact, edges_artifact = _artifacts(groups, imports)
    first = json.dumps(_build_from(symbols_artifact, edges_artifact))

    shuffled = random.Random(7)
    files = list(symbols_artifact["files"])
    rows = list(edges_artifact["includes"])
    shuffled.shuffle(files)
    shuffled.shuffle(rows)
    symbols_artifact["files"], edges_artifact["includes"] = files, rows
    assert json.dumps(_build_from(symbols_artifact, edges_artifact)) == first


def test_the_artifact_names_its_instrument_and_carries_the_run_clock_and_disclosures():
    """The header matches its siblings', so a reader joins this file to the
    rest of its run on one clock and one inventory digest. An exclusion record
    nobody passed reads as unknown, never as empty."""
    symbols_artifact, edges_artifact = _artifacts({"one/a.py": "one"}, [])
    bare = _build_from(symbols_artifact, edges_artifact)
    assert bare["v"] == 1
    assert bare["instrument"]["name"] == "ambitgraph.architecture"
    assert bare["generated_at"] == "2030-01-02T03:04:05Z"
    assert bare["coverage"]["coverage_bounds"] == unknown_coverage_bounds()
    assert "inventory_sha256" not in bare["coverage"]
    carried = _build_from(symbols_artifact, edges_artifact,
                          coverage_bounds={"bounds": []},
                          inventory_sha256="a" * 64)
    assert carried["coverage"]["coverage_bounds"] == {"bounds": []}
    assert carried["coverage"]["inventory_sha256"] == "a" * 64
