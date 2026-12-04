"""Where each Rust symbol kind lands: a file page's two lists, and the definitions the
explanation lane asks about.

The engine files every kind it emits as callable or not, and a non-callable kind as
either an entry a reader opens or a name listed compactly ("also defined here"). Both
the page and the explanation lane read those sets and keep no list of their own. The
Rust arm brings six kinds no other arm emits -- `fn`, `trait`, `macro`, `const`,
`static` and `mod` -- so each is checked here at the place a reader meets it, through
the shipped scan and the shipped page data. One pin reads the sets directly: the
engine-wide check that every emitted kind is filed callable or not reads a scan of the
test fixtures, which hold no Rust macro and no static, so the Rust arm's whole
vocabulary is checked here instead.
"""
from ambitgraph import symbols
from ambitgraph.omniscient_next import build_data

from test_explain_definitions import (_asked_keys, _def_key, _scan, _symbol_row,
                                      _write_repo)
from test_function_floor import _node, _scan_files

#: one Rust file holding each of the six kinds once, plus a documented twin of the
#: undocumented function so the explanation pin can tell "asked" from "skipped"
RUST_FILE = "src/lib.rs"
RUST_SOURCE = (
    "/// Says hello.\npub fn documented() {}\n\n"
    "pub fn undocumented() {}\n\n"
    "pub trait Shape {\n    fn area(&self) -> u32;\n}\n\n"
    "macro_rules! square {\n    ($x:expr) => { $x * $x };\n}\n\n"
    "pub const LIMIT: u32 = 8;\n\n"
    "static COUNTER: u32 = 0;\n\n"
    "pub mod inner {}\n")


#: one item of every kind the Rust arm emits, each on its own line
EVERY_RUST_KIND_SOURCE = (
    "pub fn free() {}\n"
    "pub struct Point { x: u8 }\n"
    "impl Point { fn method(&self) {} }\n"
    "union Bits { a: u8 }\n"
    "enum Mode { On }\n"
    "trait Shape { fn area(&self) -> u8; }\n"
    "type Alias = u8;\n"
    "const LIMIT: u8 = 1;\n"
    "static COUNTER: u8 = 0;\n"
    "mod inner {}\n"
    "macro_rules! square { ($x:expr) => { $x }; }\n")


def _rust_node(tmp_path):
    """Scan the one-file Rust repository and return its file page's data.

    @param tmp_path: a fresh folder for the repository and the run (pathlib.Path)
    @return: the page-data node of RUST_FILE (dict)
    """
    data = build_data(str(_scan_files(tmp_path, {RUST_FILE: RUST_SOURCE})))
    return _node(data, RUST_FILE)


def test_every_kind_the_rust_arm_emits_is_filed_callable_or_not():
    """Each of the eleven kinds the Rust arm emits is declared callable or non-callable,
    so none reaches a page by default rather than by decision."""
    # every distinct kind among the rows of the every-kind source
    emitted = {row["kind"] for row in symbols.extract_rust_symbols(EVERY_RUST_KIND_SOURCE)}
    assert emitted == {"fn", "method", "struct", "union", "enum", "trait", "type",
                       "const", "static", "mod", "macro"}, (
        "the every-kind source no longer provokes every Rust kind, so the check below "
        "would speak for fewer than it names: %r" % sorted(emitted))
    unfiled = emitted - symbols.CALLABLE_KINDS - symbols.NON_CALLABLE_KINDS
    assert not unfiled, "Rust kinds filed neither callable nor not: %r" % sorted(unfiled)


def test_a_rust_function_is_listed_with_the_functions_and_says_its_calls_are_not_traced(
        tmp_path, no_git):
    """A free `fn` is a function: it is listed with the file's functions, and the file
    says once that calls between Rust functions are not traced."""
    node = _rust_node(tmp_path)
    # name -> kind of every entry the page lists with the functions
    listed = {row["name"]: row["kind"] for row in node["fns"]}
    assert listed.get("undocumented") == "fn", (
        "a Rust fn is not listed with the functions: %r" % listed)
    assert listed.get("documented") == "fn", listed
    # the names in the compact list, which must not carry the function a second time
    assert "undocumented" not in {row["name"] for row in node["others"]}
    assert node["fn_note"] == (
        "The scan does not trace calls between functions in .rs files, "
        "so no callers are listed here.")


def test_a_rust_trait_and_macro_are_entries_a_reader_opens(tmp_path, no_git):
    """A trait and a `macro_rules!` macro each get an entry of their own on the file
    page, beside the functions, rather than a line in the compact list."""
    node = _rust_node(tmp_path)
    listed = {row["name"]: row["kind"] for row in node["fns"]}
    assert listed.get("Shape") == "trait", (
        "a Rust trait is not an entry of its own: %r" % listed)
    assert listed.get("square") == "macro", (
        "a Rust macro is not an entry of its own: %r" % listed)


def test_a_rust_const_static_and_module_are_named_in_the_compact_list(tmp_path, no_git):
    """A const, a static and an inline module are named in the compact list and get no
    entry of their own: a reader needs to know they are here, not to open them."""
    node = _rust_node(tmp_path)
    # name -> kind of every row in the compact list
    compact = {row["name"]: row["kind"] for row in node["others"]}
    assert compact == {"LIMIT": "const", "COUNTER": "static", "inner": "mod"}, compact
    # none of the three also appears among the entries beside the functions
    assert not {"LIMIT", "COUNTER", "inner"} & {row["name"] for row in node["fns"]}


def test_an_undocumented_rust_function_trait_and_macro_are_asked_about_and_a_const_is_not(
        tmp_path, no_git):
    """The explanation lane asks about a Rust function, trait or macro that carries no
    doc of its own, and about nothing documented or listed compactly."""
    out = _scan(_write_repo(tmp_path / "repo", {RUST_FILE: RUST_SOURCE}),
                tmp_path / "run")
    # premises, read from the scan itself: which rows carry a doc
    assert _symbol_row(out, RUST_FILE, "documented")["doc"] == "Says hello."
    for name in ("undocumented", "Shape", "square", "LIMIT"):
        assert _symbol_row(out, RUST_FILE, name)["doc"] == "", name

    keys = _asked_keys(out)
    for name in ("undocumented", "Shape", "square"):
        assert _def_key(out, RUST_FILE, name) in keys, (
            "the undocumented Rust definition %r was never asked about" % name)
    assert _def_key(out, RUST_FILE, "documented") not in keys, (
        "a documented Rust function was asked about anyway")
    assert _def_key(out, RUST_FILE, "LIMIT") not in keys, (
        "a Rust const, which is only named compactly, was asked about")
