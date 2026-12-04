"""C++ class and struct rows land in the export's `types`, never in
`methods`, and are never dropped.

The failure these pins guard is a row CARVED OUT of `methods` and never
admitted to `types`: present in neither bucket, it vanishes from the
export while symbols.json still records it, so nothing reading the symbol
artifact can see the loss.

THE GUARD IS DEFINITIONAL: the export carves `methods` and fills `types`
from ONE set of kinds, the same set for every language. A kind carved from
one bucket and missing from the other is exactly what makes a row vanish,
and one set read by both makes that state unconstructible.
"""
import shutil
from pathlib import Path

import pytest

from ambitgraph import codelib
from ambitgraph.config import ScanConfig
from ambitgraph.pipeline import advance

_CPP_SOURCE = (
    "namespace shapes {\n"
    "\n"
    "class Widget {\n"
    " public:\n"
    "  Widget() = default;\n"
    "  int width() const { return width_; }\n"
    "\n"
    " private:\n"
    "  int width_ = 0;\n"
    "};\n"
    "\n"
    "struct Point {\n"
    "  int x;\n"
    "};\n"
    "\n"
    "int clamp_width(int w) { return w; }\n"
    "\n"
    "}  // namespace shapes\n"
)


@pytest.fixture(scope="module")
def unit(tmp_path_factory):
    """One real scan through pipeline.advance -> build_codelib_export. The
    fixture law: never a hand-built unit dict, because the defect this file
    pins lives in the export path and a hand-built row would bypass it."""
    root = tmp_path_factory.mktemp("cpptypes") / "repo"
    root.mkdir()
    (root / "widget.cc").write_text(_CPP_SOURCE, encoding="utf-8",
                                    newline="\n")
    out = root.parent / "scan"
    advance(root, ScanConfig(), out)
    payload = codelib.build_codelib_export(out)
    return next(u for u in payload["units"] if u["id"] == "widget.cc")


def test_a_cpp_class_reaches_the_export_at_all(unit):
    """THE DEFECT, in one assertion. Before the `cpp` branch existed this
    name was in NEITHER bucket -- the export simply did not mention the
    class.

    REVERT-RED: drop the `elif is_cpp:` branch (let cpp fall to the else)
    and this goes red -- `types` is absent and `Widget` appears nowhere."""
    everywhere = set(unit.get("types") or []) | {
        m["n"] for m in unit.get("methods") or []}
    # EXACT name, never endswith. "shapes::Widget::Widget" -- the
    # CONSTRUCTOR -- also ends with "Widget", and it is a function, so it
    # stays in "methods" under the very revert this pin exists for. The
    # suffix match therefore stayed GREEN while the class had vanished;
    # the mutation harness caught it. A suffix is not an identity.
    assert "shapes::Widget" in everywhere, (
        "the class vanished from the export: types=%s methods=%s"
        % (unit.get("types"), [m["n"] for m in unit.get("methods") or []]))


def test_a_cpp_class_lands_in_types(unit):
    """And it lands in the RIGHT bucket. A class is a type declaration, not
    a callable member.

    REVERT-RED: carve the class kind out of `methods` without listing it in
    `types` and this goes red -- the class is absent from the unit entirely."""
    assert "shapes::Widget" in (unit.get("types") or []), unit.get("types")


def test_a_cpp_struct_lands_in_types_too(unit):
    """`struct` is a type kind like `class` -- pinned so a future edit cannot
    narrow the carve to `{"class"}` alone and silently drop struct rows
    into `methods`."""
    assert "shapes::Point" in (unit.get("types") or []), unit.get("types")


def test_a_free_function_stays_in_methods(unit):
    """The other side of the carve: widening `types` must not swallow
    ordinary functions.

    REVERT-RED: add "function" to the carve's kinds and this goes red --
    clamp_width leaves `methods` for `types`."""
    names = {m["n"] for m in unit.get("methods") or []}
    assert any(n.endswith("clamp_width") for n in names), sorted(names)
    assert not any(n.endswith("clamp_width") for n in unit.get("types") or [])


def test_no_type_row_also_appears_as_a_method(unit):
    """NO DOUBLE-COUNTING. The carve out of `methods` and the fill of `types`
    read the SAME set of kinds, so a kind cannot be in both -- nor, which is
    the defect this file exists for, in neither.

    REVERT-RED: carve only `{"class"}` out of `methods` while `types` keeps
    the full set and this goes red -- struct rows appear in both buckets."""
    types = set(unit.get("types") or [])
    method_names = {m["n"] for m in unit.get("methods") or []}
    assert not (types & method_names), sorted(types & method_names)


def test_the_carve_is_one_set_for_every_language_read_from_the_kind_partition():
    """THE DEFINITIONAL CLAIM ITSELF, asserted where it cannot rot: the
    vanishing state is `carved from methods AND absent from types`, and it
    is unconstructible only while both read one set. That set is the scan's
    own partition of type-declaring kinds, less the entry kinds that declare
    no type (a Rust macro), plus Ruby's module, so a kind a new language adds
    is placed there once and the export follows it."""
    from ambitgraph import symbols
    # read with a default, so a missing set fails here by value
    assert getattr(symbols, "NON_TYPE_ENTRY_KINDS", None) == frozenset({"macro"})
    assert codelib._TYPE_DECLARATION_KINDS == (
        symbols.ENTRY_OBJECT_KINDS - symbols.NON_TYPE_ENTRY_KINDS) | {"module"}
    assert {"class", "struct", "union", "enum", "typedef"} <= codelib._TYPE_DECLARATION_KINDS
