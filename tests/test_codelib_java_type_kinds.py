"""ambitgraph/codelib.py's `types` bucket holds every Java type
keyword's kind -- "class", "interface", "enum" and "record", each
emitted by symbols.py with its OWN literal kind. A kind left out of
`types` would fall through to the `methods` bucket instead (methods'
own filter is a NEGATION -- "not a type-declaration kind, not a DDL
kind" -- so anything not explicitly carved into `types` lands there by
default), showing e.g. an interface as if it were a callable member with
a signature. "constructor" (a symbol kind of its own) is DELIBERATELY
excluded from `types` -- a constructor is a member OF a type, never
itself a type declaration, so it stays in `methods` (matching its own
signature shape: name/sig/line/doc/vis).

Pinned through the REAL export path (pipeline.advance ->
codelib.build_codelib_export), never a hand-built unit dict. Revert,
every test below: narrowing codelib.py's `types`/`methods` filters to
`s["kind"] == "class"` / `s["kind"] != "class"` makes the
interface/enum/record assertions fail (their names would be ABSENT from
`types`, and each would instead show up as a phantom entry in `methods`
with an empty "sig"/"vis" the real grammar never produces for a type
header) -- proving the type-declaration carve is what each interface/enum/record
assertion actually exercises, not a coincidence of the fixture. The class
assertion (`"Circle" in unit["types"]`) and the constructor assertion
(`"Circle" in unit["methods"]`) both stay green either way -- neither is
revert-sensitive, and neither one should be. The no-leak half for the
four type names -- that none of them ALSO appears in `methods` -- is
carried, per-name, by the three interface/enum/record tests' own
`not any(...)` clauses and by the exact-membership pin at
test_every_type_kind_is_exactly_the_four_names_no_more_no_less below,
which together prove `types` holds exactly {Shape, Color, Point,
Circle} and nothing else leaked in.
"""
import shutil
from pathlib import Path

import pytest

from ambitgraph.config import ScanConfig
from ambitgraph.pipeline import advance
from ambitgraph import codelib

_JAVA_SOURCE = (
    "package com.example.shapes;\n"
    "\n"
    "public interface Shape {\n"
    "    double area();\n"
    "}\n"
    "\n"
    "enum Color {\n"
    "    RED, GREEN, BLUE\n"
    "}\n"
    "\n"
    "record Point(int x, int y) {\n"
    "}\n"
    "\n"
    "class Circle {\n"
    "    public Circle(double radius) {\n"
    "    }\n"
    "\n"
    "    public double area() {\n"
    "        return 0.0;\n"
    "    }\n"
    "}\n"
)


@pytest.fixture(scope="module")
def unit(tmp_path_factory):
    """One real scan (pipeline.advance, $0 -- deterministic-only), then the
    real export path (build_codelib_export), never a hand-built
    symbols/edges row."""
    tmp_path = tmp_path_factory.mktemp("java_type_kinds")
    root = tmp_path / "repo"
    root.mkdir()
    (root / "Shapes.java").write_text(_JAVA_SOURCE, encoding="utf-8", newline="\n")
    cfg = ScanConfig()
    out = tmp_path / "repo_scan"
    advance(root, cfg, out)
    export = codelib.build_codelib_export(out, generated_at_export="2026-09-02T00:00:00Z")
    return next(u for u in export["units"] if u["id"] == "Shapes.java")


def test_interface_lands_in_types_not_methods(unit):
    assert "Shape" in unit["types"]
    assert not any(m["n"] == "Shape" for m in unit["methods"])


def test_enum_lands_in_types_not_methods(unit):
    assert "Color" in unit["types"]
    assert not any(m["n"] == "Color" for m in unit["methods"])


def test_record_lands_in_types_not_methods(unit):
    assert "Point" in unit["types"]
    assert not any(m["n"] == "Point" for m in unit["methods"])


def test_class_still_lands_in_types(unit):
    """The four type keywords include "class" itself, which must keep
    landing in `types`.

    The discriminating assertion is the membership check alone: Circle's
    own constructor is also named "Circle" and constructors belong in
    `methods` by construction, so a no-leak clause for Circle would
    contradict `test_constructor_lands_in_methods_not_types` below over
    the SAME fixture. The no-leak half for types that have no colliding
    member name is carried by the sibling interface/enum/record tests' own
    `not any(...)` clauses, and the hard no-extra-name pin lives at
    test_every_type_kind_is_exactly_the_four_names_no_more_no_less
    below."""
    assert "Circle" in unit["types"]


def test_constructor_lands_in_methods_not_types(unit):
    """Kind "constructor" lands in the unit story's "other
    named symbol(s)" bucket by construction -- codelib.py's own shape for
    that bucket is `methods` (signature/line/doc/vis, the same fields a
    constructor's own symbol row already carries)."""
    assert any(m["n"] == "Circle" for m in unit["methods"])


def test_every_type_kind_is_exactly_the_four_names_no_more_no_less(unit):
    """A hard membership pin, not just individual presence checks -- if a
    fifth kind ever leaked in (e.g. a package-info pseudo-type, or
    "constructor" wrongly added to _TYPE_DECLARATION_KINDS), this fails."""
    assert set(unit["types"]) == {"Shape", "Color", "Point", "Circle"}


# ===========================================================================
# The same carve outside Java. A type declaration's kind is a type kind
# whatever the language, so a TypeScript interface, enum or class and a
# Python class all land in `types` and never in `methods`. The two failure
# directions these pins guard: a kind carved out of `methods` but missing
# from `types` vanishes from the export with no bucket to catch it, and a
# class left in `methods` reads as a callable member and inflates
# totals.methods. Pinned through the real export path, never a hand-built
# unit dict.
# ===========================================================================

_TS_SOURCE = (
    "export interface User {\n"
    "    id: number;\n"
    "}\n"
    "\n"
    "export enum Role {\n"
    "    Admin, Member\n"
    "}\n"
    "\n"
    "export class Box {\n"
    "    go() {}\n"
    "}\n"
    "\n"
    "export function greet(u: User): string {\n"
    "    return 'hi';\n"
    "}\n"
)


@pytest.fixture(scope="module")
def ts_unit(tmp_path_factory):
    """One real scan (pipeline.advance) then the real export path
    (build_codelib_export), never a hand-built symbols/edges row --
    mirrors the `unit` fixture above, over a .ts file instead of .java."""
    tmp_path = tmp_path_factory.mktemp("ts_type_kinds")
    root = tmp_path / "repo"
    root.mkdir()
    (root / "types.ts").write_text(_TS_SOURCE, encoding="utf-8", newline="\n")
    cfg = ScanConfig()
    out = tmp_path / "repo_scan"
    advance(root, cfg, out)
    export = codelib.build_codelib_export(out, generated_at_export="2026-09-02T00:00:00Z")
    return next(u for u in export["units"] if u["id"] == "types.ts")


def test_ts_interface_and_enum_land_in_types_never_in_methods_never_dropped(ts_unit):
    """A TypeScript interface and enum are type declarations: they land in
    `types`, never in `methods`, and are never dropped from the export. The
    function beside them stays in `methods`."""
    assert {"User", "Role"} <= set(ts_unit.get("types") or [])
    method_names = {m["n"] for m in ts_unit["methods"]}
    assert "User" not in method_names
    assert "Role" not in method_names
    assert "greet" in method_names


def test_ts_class_symbol_never_lands_in_methods(ts_unit):
    """The OTHER half of the carve, the one the interface/enum test above
    cannot see: kind "class" stays out of `methods` for every language --
    a TS `export class` is a type declaration, never a callable member.
    Its own method (`go`) still lands normally.

    REVERT: drop the unconditional "class" exclusion from codelib.py's
    methods filter (carve only `is_java_namespace and s["kind"] in
    _TYPE_SYMBOL_KINDS`) and this goes red -- "Box" appears in
    unit["methods"] as a phantom callable member with sig "class Box"."""
    method_names = {m["n"] for m in ts_unit["methods"]}
    assert "Box" not in method_names
    assert "go" in method_names


_PY_SOURCE = (
    "class Widget:\n"
    "    def go(self):\n"
    "        pass\n"
    "\n"
    "\n"
    "def helper():\n"
    "    pass\n"
)


@pytest.fixture(scope="module")
def py_unit(tmp_path_factory):
    """One real scan (pipeline.advance) then the real export path
    (build_codelib_export) -- mirrors the `ts_unit` fixture above, over a
    .py file, so the unconditional class exclusion is pinned on a second
    non-java language whose class kind comes from a DIFFERENT extractor
    (extract_python_symbols)."""
    tmp_path = tmp_path_factory.mktemp("py_type_kinds")
    root = tmp_path / "repo"
    root.mkdir()
    (root / "w.py").write_text(_PY_SOURCE, encoding="utf-8", newline="\n")
    cfg = ScanConfig()
    out = tmp_path / "repo_scan"
    advance(root, cfg, out)
    export = codelib.build_codelib_export(out, generated_at_export="2026-09-02T00:00:00Z")
    return next(u for u in export["units"] if u["id"] == "w.py")


def test_python_class_symbol_never_lands_in_methods(py_unit):
    """Same law as the TS class pin above, through the Python extractor:
    `class Widget:` stays out of `methods` and lands in `types`, while
    `helper` (a real function) lands normally in `methods`.

    REVERT: drop "class" from the carve and this goes red -- "Widget"
    appears in unit["methods"]; carve it without a `types` bucket and it
    goes red the other way -- "Widget" is dropped from the export."""
    assert "Widget" in (py_unit.get("types") or [])
    method_names = {m["n"] for m in py_unit["methods"]}
    assert "Widget" not in method_names
    assert "helper" in method_names
