"""THE SECRET THIS MODULE HIDES: how one project's import rows roll up into the
picture of the whole -- which groups of files sit on which, where imports run
in a ring, which files everything else leans on, and where one group reaches
into another.

It reads two artifacts the scan has already written and never the disk: the
file rows of symbols.json, each carrying the group the scan put it in, and the
import rows of edges.json. Nothing here parses source text.

THE PUBLIC SURFACE, and nothing else is reached from outside:
    HUBS_CAP                     the most-imported files the artifact lists
    THROUGH_CAP                  the crossing files one boundary row lists
    build_architecture_artifact  the whole artifact for one repository

WHICH ROWS ARE EDGES. An import row draws an edge only when it is resolved,
its target is a file of this scan, and its source is not its target. Each
other row is counted under its own name, so a reader can tell an import that
leaves the project from one the scan could not place. Call rows are not read:
they are capped per file, so a count taken from them would stop at the cap.
"""
from collections import deque
from pathlib import PurePosixPath

from . import __version__
from . import langs
from . import symbols
from .inventory import unknown_coverage_bounds

INSTRUMENT = {"name": "ambitgraph.architecture", "version": __version__}

# The most-imported files listed as hubs. The rest are counted in
# caps.hubs_omitted, so a reader always knows the list was cut and by how much.
HUBS_CAP = 20

# The crossing files one boundary row names, the rest counted beside them.
THROUGH_CAP = 20


# ===========================================================================
# the import graph
# ===========================================================================

def _import_graph(units: set, import_rows: list) -> tuple:
    """Return the file-to-file import pairs and how every import row was taken.
    Logic: every row is read; each is then counted as unresolved, as aimed
    outside the scan's files, as a file importing itself, or else as drawn.

    @param units: every file the scan holds (set)
    @param import_rows: edges.json's `includes` rows (list)
    @return: the lowest import line of each (importer, imported) pair, the
        count of each way a row was taken, the unresolved rows per reason the
        edges pass recorded, and the drawn rows per kind (tuple)
    """
    first_line = {}
    taken = {"read": len(import_rows), "drawn": 0, "unresolved": 0,
             "target_not_a_unit": 0, "self_import": 0}
    unresolved_by_reason, drawn_by_kind = {}, {}
    for row in import_rows:
        source, target = row["src_file"], row.get("target_file")
        if not row["resolved"]:
            taken["unresolved"] += 1
            # a row with no reason is one nothing in the scan matched
            reason = row.get("unresolved_reason") or "none_recorded"
            unresolved_by_reason[reason] = unresolved_by_reason.get(reason, 0) + 1
        elif target not in units:
            taken["target_not_a_unit"] += 1
        elif source == target:
            taken["self_import"] += 1
        else:
            taken["drawn"] += 1
            drawn_by_kind[row["kind"]] = drawn_by_kind.get(row["kind"], 0) + 1
            pair = (source, target)
            # several rows may make one pair; the pair's evidence is its first line
            first_line[pair] = min(first_line.get(pair, row["line"]), row["line"])
    return (first_line, taken, dict(sorted(unresolved_by_reason.items())),
            dict(sorted(drawn_by_kind.items())))


def _successors(nodes, pairs) -> dict:
    """Return each node's successors, sorted, so every walk visits them in one order.

    @param nodes: every node of the graph, including those with no edges (iterable)
    @param pairs: the graph's (from, to) edges (iterable)
    @return: each node's sorted successor list (dict)
    """
    successors = {node: [] for node in nodes}
    for source, target in pairs:
        successors[source].append(target)
    for node in successors:
        successors[node].sort()
    return successors


def _strongly_connected(nodes: list, successors: dict) -> list:
    """Return the strongly connected components of a directed graph, sinks first.
    Logic: Tarjan's walk, driven by an explicit stack so a long import chain
    cannot reach Python's recursion limit; each component is emitted after
    every component it can reach, so the list read backwards is an order in
    which every importer comes before what it imports.

    @param nodes: every node, in the order the walk starts from them (list)
    @param successors: each node's successors, in the order they are walked (dict)
    @return: the components, each a list of nodes (list)
    """
    index_of, lowest_reachable = {}, {}
    on_stack, stack, components = set(), [], []
    for root in nodes:
        if root in index_of:
            continue
        index_of[root] = lowest_reachable[root] = len(index_of)
        stack.append(root)
        on_stack.add(root)
        # each frame: a node, and an iterator over the successors not yet walked
        frames = [(root, iter(successors[root]))]
        while frames:
            node, unwalked = frames[-1]
            for successor in unwalked:
                if successor not in index_of:
                    index_of[successor] = lowest_reachable[successor] = len(index_of)
                    stack.append(successor)
                    on_stack.add(successor)
                    frames.append((successor, iter(successors[successor])))
                    break
                if successor in on_stack:
                    lowest_reachable[node] = min(lowest_reachable[node],
                                                 index_of[successor])
            else:
                # every successor walked: hand this node's reach to its parent
                frames.pop()
                if frames:
                    parent = frames[-1][0]
                    lowest_reachable[parent] = min(lowest_reachable[parent],
                                                   lowest_reachable[node])
                if lowest_reachable[node] == index_of[node]:
                    # the node is its component's root: pop the component off
                    component = []
                    while True:
                        member = stack.pop()
                        on_stack.discard(member)
                        component.append(member)
                        if member == node:
                            break
                    components.append(component)
    return components


# ===========================================================================
# the four views of the graph
# ===========================================================================

def _layer_rows(group_of: dict, pairs) -> list:
    """Return one row per layer: its files, what it imports, what imports it, and its depth.
    Logic: layers that import each other in a ring are merged into one node, so
    depth is the longest chain of layers above it on a graph with no ring;
    a layer in such a ring names its partners in ring_with.

    @param group_of: each file's group, which is its layer (dict)
    @param pairs: the file-to-file import pairs (iterable)
    @return: the layer rows, sorted by name (list)
    """
    names = sorted(set(group_of.values()))
    units_in = {name: 0 for name in names}
    for group in group_of.values():
        units_in[group] += 1
    # a layer depends on another when one of its files imports one of the other's
    layer_pairs = {(group_of[source], group_of[target]) for source, target in pairs
                   if group_of[source] != group_of[target]}
    depends_on = _successors(names, layer_pairs)
    depended_on_by = _successors(names, ((target, source)
                                         for source, target in layer_pairs))
    components = _strongly_connected(names, depends_on)
    component_of = {name: index for index, component in enumerate(components)
                    for name in component}
    depth = [0] * len(components)
    # reversed, the components come importer first, so each depth is final
    # before it is passed down to the layers it imports
    for index in reversed(range(len(components))):
        for name in components[index]:
            for imported in depends_on[name]:
                below = component_of[imported]
                if below != index:
                    depth[below] = max(depth[below], depth[index] + 1)
    rows = []
    for name in names:
        row = {"name": name, "units": units_in[name],
               "depends_on": depends_on[name],
               "depended_on_by": depended_on_by[name],
               "depth": depth[component_of[name]]}
        partners = sorted(other for other in components[component_of[name]]
                          if other != name)
        if partners:
            row["ring_with"] = partners
        rows.append(row)
    return rows


def _shortest_ring(start: str, members: set, successors: dict,
                   first_line: dict) -> list:
    """Return one shortest closed ring of imports through a file, hop by hop.
    Logic: a breadth-first walk from the file inside its component; the first
    file reached that imports the start closes the shortest ring.

    @param start: the file the ring begins and ends at (str)
    @param members: the files of the start's component (set)
    @param successors: each file's sorted imports (dict)
    @param first_line: the lowest import line of each pair (dict)
    @return: the ring's hops, each {"from", "to", "line"} (list)
    """
    parent_of = {start: None}
    queue = deque([start])
    while queue:
        node = queue.popleft()
        for successor in successors[node]:
            if successor == start:
                path = [node]
                while parent_of[path[-1]] is not None:
                    path.append(parent_of[path[-1]])
                path.reverse()
                path.append(start)
                # consecutive files on the path are the ring's hops
                return [{"from": source, "to": target,
                         "line": first_line[(source, target)]}
                        for source, target in zip(path, path[1:])]
            if successor in members and successor not in parent_of:
                parent_of[successor] = node
                queue.append(successor)
    raise ValueError(f"{start} is in no ring of its component")


def _cycle_rows(units: list, successors: dict, first_line: dict) -> list:
    """Return one row per import ring: every file tangled in it, and one shortest ring.

    @param units: every file, sorted (list)
    @param successors: each file's sorted imports (dict)
    @param first_line: the lowest import line of each pair (dict)
    @return: the cycle rows, sorted by their first file (list)
    @raises ValueError: when a component of two or more files holds no ring,
        which a correct component never does
    """
    rows = []
    for component in _strongly_connected(units, successors):
        if len(component) < 2:
            continue
        members = sorted(component)
        rows.append({"size": len(members), "units": members,
                     "ring": _shortest_ring(members[0], set(members),
                                            successors, first_line)})
    rows.sort(key=lambda row: row["units"][0])
    return rows


def _hub_rows(pairs) -> tuple:
    """Return the most-imported files, counted by distinct importers.

    @param pairs: the file-to-file import pairs, each pair once (iterable)
    @return: the hub rows, most-imported first and ties by name, and how many
        imported files the cap left out (tuple)
    """
    used_by, uses = {}, {}
    for source, target in pairs:
        used_by[target] = used_by.get(target, 0) + 1
        uses[source] = uses.get(source, 0) + 1
    ranked = sorted(used_by, key=lambda unit: (-used_by[unit], unit))
    rows = [{"unit": unit, "used_by": used_by[unit], "uses": uses.get(unit, 0)}
            for unit in ranked[:HUBS_CAP]]
    return rows, len(ranked) - len(rows)


def _boundary_rows(group_of: dict, pairs) -> list:
    """Return one row per ordered pair of layers a file pair crosses.

    @param group_of: each file's group, which is its layer (dict)
    @param pairs: the file-to-file import pairs, each pair once (iterable)
    @return: the boundary rows, sorted by (from, to), each counting the file
        pairs that cross and naming the importing files (list)
    """
    crossings, crossers = {}, {}
    for source, target in pairs:
        wall = (group_of[source], group_of[target])
        if wall[0] == wall[1]:
            continue
        crossings[wall] = crossings.get(wall, 0) + 1
        crossers.setdefault(wall, set()).add(source)
    rows = []
    for wall in sorted(crossings):
        through = sorted(crossers[wall])
        rows.append({"from": wall[0], "to": wall[1],
                     "crossings": crossings[wall],
                     "through": through[:THROUGH_CAP],
                     "through_omitted": max(0, len(through) - THROUGH_CAP)})
    return rows


# ===========================================================================
# which files' imports were read at all
# ===========================================================================

def _pattern_of(uid: str) -> str:
    """Return the file pattern a file matches, as edges.json names patterns.

    @param uid: the file's path within the scan (str)
    @return: "*.<lower-case extension>", or "(no extension)" (str)
    """
    suffix = PurePosixPath(uid).suffix.lower()
    return "*" + suffix if suffix else "(no extension)"


def _import_patterns() -> frozenset:
    """Return the file patterns whose imports the edges pass reads.
    Logic: every naming extension of a language with an include grammar. A
    language read for its calls alone draws no import row, so it is not here,
    although edges.json's own parsed list, which covers both lanes, names it.

    @return: the patterns, each "*.<extension>" (frozenset)
    """
    return frozenset(f"*{extension}" for spec in langs.LANGS if spec.include_lane
                     for extension in spec.naming_exts)


def _language_counts(file_rows: list, patterns_read: set) -> tuple:
    """Return the files per language: present, imports read, and imports not read.
    Logic: a file's imports were read when its pattern is one whose imports
    the edges pass reads; a file with no language is counted under its pattern.

    @param file_rows: symbols.json's file rows (list)
    @param patterns_read: the file patterns whose imports the edges pass reads (frozenset)
    @return: three dicts of language to file count, each sorted (tuple)
    """
    present, read, not_read = {}, {}, {}
    for row in file_rows:
        language = row.get("lang") or _pattern_of(row["uid"])
        present[language] = present.get(language, 0) + 1
        bucket = read if _pattern_of(row["uid"]) in patterns_read else not_read
        bucket[language] = bucket.get(language, 0) + 1
    return tuple(dict(sorted(counts.items()))
                 for counts in (present, read, not_read))


# ===========================================================================
# the artifact
# ===========================================================================

def build_architecture_artifact(symbols_artifact: dict, edges_artifact: dict,
                                cfg, *, generated_at: str, coverage_bounds=None,
                                inventory_sha256=None) -> dict:
    """Return the whole architecture artifact for one repository.
    Logic: builds the file import graph from the edges' import rows, then the
    layers, rings, hubs and boundaries over it, and a coverage block naming
    which files' imports were not read, so an empty list never claims them.

    @param symbols_artifact: the run's symbols.json content (dict)
    @param edges_artifact: the run's edges.json content (dict)
    @param cfg: the scan's configuration, for the config hash (ScanConfig)
    @param generated_at: the run's clock, as its sibling artifacts carry it (str)
    @param coverage_bounds: the run's exclusion record; None reads as unknown (dict | None)
    @param inventory_sha256: the digest of the inventory the run describes (str | None)
    @return: the artifact (dict)
    """
    file_rows = symbols_artifact["files"]
    group_of = {row["uid"]: row["group"] for row in file_rows}
    units = sorted(group_of)
    first_line, taken, unresolved_by_reason, drawn_by_kind = _import_graph(
        set(units), edges_artifact["includes"])
    pairs = sorted(first_line)
    successors = _successors(units, pairs)
    hubs, hubs_omitted = _hub_rows(pairs)
    present, read, not_read = _language_counts(file_rows, _import_patterns())
    coverage = {
        "languages_present": present,
        "imports_read": read,
        # every language whose imports were not read, so a reader of an empty
        # cycle list knows which files it does not speak for
        "imports_not_read": not_read,
        "rows": taken,
        # an import held as ambiguous is a missing edge inside the project, so
        # a layer drawn without it carries the reason beside it
        "unresolved_by_reason": unresolved_by_reason,
        "drawn_by_kind": drawn_by_kind,
        "coverage_bounds": (coverage_bounds if coverage_bounds is not None
                            else unknown_coverage_bounds()),
    }
    if inventory_sha256 is not None:
        coverage["inventory_sha256"] = inventory_sha256
    return {
        "v": 1,
        "generated_at": generated_at,
        "instrument": dict(INSTRUMENT),
        "engine": f"ambitgraph {__version__}",
        "config_hash": symbols.config_hash(cfg),
        "coverage": coverage,
        "layers": _layer_rows(group_of, pairs),
        "cycles": _cycle_rows(units, successors, first_line),
        "hubs": hubs,
        "boundaries": _boundary_rows(group_of, pairs),
        "caps": {"hubs": HUBS_CAP, "hubs_omitted": hubs_omitted,
                 "through_per_boundary": THROUGH_CAP},
    }
