//! A tiny widget module.

/// Renders a value as text.
pub trait Render {
    fn render(&self) -> String;
}

/// A widget with an identifier.
pub struct Widget {
    /// Readable across the crate.
    pub(crate) id: u32,
    /// Readable only inside this module.
    label: String,
}

impl Widget {
    /// Builds a widget.
    pub fn new(id: u32) -> Self {
        Widget { id, label: String::new() }
    }

    /// Returns the identifier. Not visible outside this module.
    fn identifier(&self) -> u32 {
        self.id
    }
}

impl Render for Widget {
    fn render(&self) -> String {
        self.label.clone()
    }
}

/// Borrows a value for the lifetime of the holder.
pub struct Holder<'a, T: Render> {
    inner: &'a T,
}

impl<'a, T: Render> Holder<'a, T> {
    /// Returns the borrowed value.
    pub fn get(&self) -> &'a T {
        self.inner
    }
}

/// Grouped path helpers.
pub mod paths {
    /// A path whose text ends in a backslash. A raw string takes no escapes,
    /// so the closing quote here is the one that follows the backslash.
    pub const ROOT: &str = r"C:\";

    /// A raw string holding text that reads like a line comment.
    pub const NOTE: &str = r#"// not a comment"#;

    /// Readable by the parent module.
    pub(super) fn root_len() -> usize {
        ROOT.len()
    }
}
