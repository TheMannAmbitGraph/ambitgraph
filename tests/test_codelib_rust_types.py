"""A Rust unit's export lists a macro among its methods and never among its types.

A macro is an entry a reader opens on the page, and it declares no type, so the
export's carve of type-declaring kinds leaves it in `methods`.
"""
import pytest

from ambitgraph import codelib
from ambitgraph.config import ScanConfig
from ambitgraph.pipeline import advance

#: a trait, a macro and a function, each its own item
_RUST_SOURCE = (
    "pub trait Shape {\n    fn area(&self) -> u32;\n}\n\n"
    "macro_rules! square {\n    ($x:expr) => { $x * $x };\n}\n\n"
    "pub fn scale(x: u32) -> u32 {\n    x\n}\n")


@pytest.fixture(scope="module")
def unit(tmp_path_factory):
    """Scan a one-file Rust repository and return its unit of the code-library export.

    @param tmp_path_factory: pytest's factory for module-scoped folders (TempPathFactory)
    @return: the export unit of shapes.rs (dict)
    """
    root = tmp_path_factory.mktemp("rusttypes") / "repo"
    root.mkdir()
    (root / "shapes.rs").write_text(_RUST_SOURCE, encoding="utf-8", newline="\n")
    out = root.parent / "scan"
    advance(root, ScanConfig(), out)
    payload = codelib.build_codelib_export(out)
    # the one unit whose id is the Rust file
    return next(u for u in payload["units"] if u["id"] == "shapes.rs")


def test_a_rust_macro_is_listed_among_a_units_methods_not_its_types(unit):
    """The macro is a method row and not a type, while the trait beside it is a type.

    The trait in `types` is the witness that the scan read the Rust file, so the
    macro's absence from `types` cannot pass on an empty unit.
    """
    types = set(unit.get("types") or [])
    # the names of the unit's method rows
    method_names = {row["n"] for row in unit.get("methods") or []}
    assert "Shape" in types, sorted(types)
    assert "square" in method_names, sorted(method_names)
    assert "square" not in types, sorted(types)
