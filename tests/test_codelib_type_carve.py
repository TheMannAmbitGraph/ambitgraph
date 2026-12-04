"""The code-library export sorts each symbol by its KIND, the same way in every language.

A unit's `methods` lists what can be called; its `types` lists what declares a
type -- a class, struct, interface, enum, record, protocol, actor, extension,
TypeScript `type` alias or union. A Go alias (`type X = T`) names a type it
does not declare, so it stays in `methods`, as a Swift `typealias` does. Which
kinds are which is read from the scan's own kind partition, so these pins hold
one language at a time and the no-drop pin holds across every fixture file: no
name the scan records in these files is dropped from the export.

Every fixture is scanned and exported through the real path (pipeline.advance,
then codelib.build_codelib_export), never through a hand-built unit.
"""
import json
from pathlib import Path

import pytest

from ambitgraph import codelib
from ambitgraph.config import ScanConfig
from ambitgraph.pipeline import advance

_FIXTURES = {
    "shapes.go": (
        "package shapes\n"
        "\n"
        "type Point struct {\n"
        "\tX int\n"
        "}\n"
        "\n"
        "type Shape interface {\n"
        "\tArea() float64\n"
        "}\n"
        "\n"
        "type Celsius float64\n"
        "\n"
        "func (p Point) Area() float64 {\n"
        "\treturn 0\n"
        "}\n"
        "\n"
        "func Build() Point {\n"
        "\treturn Point{}\n"
        "}\n"),
    "alias.go": (
        "package shapes\n"
        "\n"
        "type Temperature = float64\n"),
    "Shapes.swift": (
        "struct Point {\n"
        "    var x: Int\n"
        "}\n"
        "\n"
        "protocol Shape {\n"
        "    func area() -> Double\n"
        "}\n"
        "\n"
        "actor Counter {\n"
        "    func tick() {}\n"
        "}\n"
        "\n"
        "extension Point {\n"
        "    func moved() -> Point { return self }\n"
        "}\n"
        "\n"
        "enum Color {\n"
        "    case red\n"
        "}\n"
        "\n"
        "class Box {\n"
        "    func open() {}\n"
        "}\n"
        "\n"
        "func build() -> Point { return Point(x: 0) }\n"),
    "types.ts": (
        "export interface User {\n"
        "    id: number;\n"
        "}\n"
        "\n"
        "export enum Role {\n"
        "    Admin, Member\n"
        "}\n"
        "\n"
        "export type Id = string;\n"
        "\n"
        "export class Box {\n"
        "    go() {}\n"
        "}\n"
        "\n"
        "export function greet(u: User): string {\n"
        "    return 'hi';\n"
        "}\n"),
    "w.py": (
        "class Widget:\n"
        "    def go(self):\n"
        "        pass\n"
        "\n"
        "\n"
        "def helper():\n"
        "    pass\n"),
}


@pytest.fixture(scope="module")
def scanned(tmp_path_factory):
    """One real scan and export of the fixture files.

    @return: the export's units by id, and the scan's symbol rows by file (tuple)
    """
    root = tmp_path_factory.mktemp("type_carve")
    repo = root / "repo"
    repo.mkdir()
    for name, text in _FIXTURES.items():
        (repo / name).write_text(text, encoding="utf-8", newline="\n")
    out = root / "scan"
    advance(repo, ScanConfig(), out)
    export = codelib.build_codelib_export(out, generated_at_export="2030-01-01T00:00:00Z")
    symbols_artifact = json.loads(
        (out / "results" / "symbols.json").read_text(encoding="utf-8"))
    rows = {row["uid"]: row.get("symbols") or [] for row in symbols_artifact["files"]}
    return {unit["id"]: unit for unit in export["units"]}, rows


def _buckets(scanned, uid):
    """The unit's method names, sorted, and its types list (None when it has no types key)."""
    unit = scanned[0][uid]
    return sorted(method["n"] for method in unit["methods"]), unit.get("types")


def test_go_struct_interface_and_named_type_land_in_types_and_never_in_methods(scanned):
    methods, types = _buckets(scanned, "shapes.go")
    assert types == ["Celsius", "Point", "Shape"]
    assert methods == ["Area", "Build"]


def test_swift_struct_protocol_actor_extension_enum_and_class_land_in_types_and_never_in_methods(scanned):
    """`Point` is both a struct and the subject of an extension: one name in
    `types`. A protocol's requirement is not a type and stays in `methods`."""
    methods, types = _buckets(scanned, "Shapes.swift")
    assert types == ["Box", "Color", "Counter", "Point", "Shape"]
    assert methods == ["area", "build", "moved", "open", "tick"]


def test_typescript_interface_enum_alias_and_class_land_in_types_and_never_in_methods(scanned):
    methods, types = _buckets(scanned, "types.ts")
    assert types == ["Box", "Id", "Role", "User"]
    assert methods == ["go", "greet"]


def test_a_python_class_lands_in_types_and_is_no_longer_dropped(scanned):
    methods, types = _buckets(scanned, "w.py")
    assert types == ["Widget"]
    assert methods == ["go", "helper"]


def test_a_go_type_alias_stays_under_methods(scanned):
    """A Go alias is recorded with the kind "alias", which is outside the
    carve's set, so it is listed under `methods` and its unit has no `types`."""
    methods, types = _buckets(scanned, "alias.go")
    assert methods == ["Temperature"]
    assert types is None


def test_no_name_recorded_in_the_go_swift_typescript_and_python_fixtures_is_dropped_from_the_export(scanned):
    """Every name the scan recorded in the fixture files (Go, Swift,
    TypeScript, Python) is in its unit's `methods` or its `types`, so a kind
    carved out of one bucket and missing from the other would vanish here.
    Database objects are outside what this pin measures: the export keeps a
    table, view, index, trigger, procedure or SQL function out of both
    buckets by design, and these files declare none."""
    units, rows = scanned
    missing = {}
    for uid, symbols in rows.items():
        methods, types = _buckets(scanned, uid)
        exported = set(methods) | set(types or [])
        lost = sorted({symbol["name"] for symbol in symbols} - exported)
        if lost:
            missing[uid] = lost
    assert missing == {}
