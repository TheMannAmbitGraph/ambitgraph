"""Each Rust row's `doc` is the doc comment written directly above THAT
item -- never the previous item's, and never lost because a comment or a
blank line sits between two items."""
from ambitgraph import langs
from ambitgraph import symbols as sym


DOCUMENTED_SRC = '''\
/// Renders a value as text.
pub trait Render {
    /// Draws it.
    fn render(&self) -> String;
}

/// A widget with an identifier.
pub struct Widget {
    id: u32,
}

impl Widget {
    /// Builds a widget.
    pub fn new() -> Self { Widget { id: 0 } }

    fn undocumented(&self) {}
}

/// Grouped path helpers.
pub mod paths {
    /// A path whose text ends in a backslash.
    pub const ROOT: &str = r"C:\\";

    /// A raw string holding text that reads like a line comment.
    pub const NOTE: &str = r#"// not a comment"#;

    /** Readable by the parent module. */
    #[inline]
    pub(super) fn root_len() -> usize { ROOT.len() }
}
'''


def _docs():
    return {r["name"]: r["doc"] for r in sym.extract_rust_symbols(DOCUMENTED_SRC)}


def test_each_item_carries_the_doc_written_directly_above_it():
    docs = _docs()
    assert docs["Render"] == "Renders a value as text."
    assert docs["render"] == "Draws it."
    assert docs["Widget"] == "A widget with an identifier."
    assert docs["new"] == "Builds a widget."
    assert docs["paths"] == "Grouped path helpers."
    assert docs["ROOT"] == "A path whose text ends in a backslash."
    assert docs["NOTE"] == "A raw string holding text that reads like a line comment."


def test_a_block_doc_above_an_attribute_belongs_to_the_item_below_it():
    assert _docs()["root_len"] == "Readable by the parent module."


def test_an_undocumented_item_after_a_documented_one_has_no_doc():
    assert _docs()["undocumented"] == ""


def test_rust_definitions_count_as_doc_read():
    """The extractor reads each definition's doc, so `.rs` belongs to the
    extensions whose definition rows carry a doc reader; outside that set an
    empty doc would read as "never asked" instead of "the author wrote none"."""
    assert ".rs" in langs.DEF_DOC_COVERED_EXTS
