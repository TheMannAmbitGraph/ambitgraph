"""`package com.foo;` parsed per file, over FULLY blanked text, by
`java_package()` (ambitgraph/symbols.py), and carried by build_file_plane as an
ADDITIVE "package" key on the file row, omitted outright for the
default (unnamed) package, the SAME absent-is-not-false shape "desc"/
"prefix" already use there (never present-but-empty, never a sentinel
like `None` or `""`).

THE CONTRACT the row's readers rely on: the row key is exactly
"package", its value is the dotted package name as a plain string (e.g.
"com.example.app"), and the key is ENTIRELY ABSENT from the row -- not
present with an empty-string value -- for a file with no package
statement (Java's own default/unnamed package) and for every non-java
row.
"""
from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory
from ambitgraph import symbols as sym


# ===========================================================================
# java_package() itself -- the parsing unit.
# ===========================================================================

def test_java_package_reads_the_dotted_name():
    text = "package com.example.app;\n\npublic class Widget {\n}\n"
    assert sym.java_package(text) == "com.example.app"


def test_java_package_default_package_is_empty_string_never_a_sentinel():
    """No `package` statement at all -- Java's own default (unnamed)
    package -- returns the empty string, not `None` and not a missing
    key (this function always returns a str; the ABSENCE of the row key
    is build_file_plane's own job, pinned separately below)."""
    text = "public class Widget {\n}\n"
    pkg = sym.java_package(text)
    assert pkg == ""
    assert pkg is not None


def test_java_package_ignores_a_commented_out_package_statement():
    """Parsed over FULLY blanked text (comments AND strings) -- a stale
    `package` line sitting inside a `//` comment is never mistaken for
    the real one below it. Revert to a naive (un-blanked) text scan
    and this goes red: it would read "com.fake" (the FIRST textual
    match, inside the comment) instead of the true "com.real"."""
    text = (
        "// package com.fake;\n"
        "package com.real;\n\n"
        "public class Widget {\n"
        "}\n"
    )
    assert sym.java_package(text) == "com.real"


def test_java_package_ignores_a_package_word_inside_a_string_literal():
    """A string literal that happens to contain the word "package" (a
    log message, an error string) is never read as a real declaration --
    proof the parser runs over the SAME full string-blanking every other
    Java grammar pass here uses, not a bare regex over raw text."""
    text = (
        "package com.real;\n\n"
        "public class Widget {\n"
        "    String msg = \"package com.fake; is not a real "
        "declaration\";\n"
        "}\n"
    )
    assert sym.java_package(text) == "com.real"


# ===========================================================================
# The wiring into build_file_plane -- the real extraction path, never a
# hand-built file row.
# ===========================================================================

def test_build_file_plane_adds_package_key_for_a_named_package(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "Widget.java").write_text(
        "package com.example.app;\n\npublic class Widget {\n}\n",
        encoding="utf-8")
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    plane = sym.build_file_plane(root, inv["manifest"], cfg)
    row = plane["files"][0]
    assert row["package"] == "com.example.app"


def test_build_file_plane_omits_package_key_for_the_default_package(tmp_path):
    """Revert the additive-key guard (`if pkg: row["package"] = pkg`) to
    an unconditional assignment and this goes red: the key would be
    PRESENT with an empty-string value instead of absent entirely --
    the exact absent-is-not-false distinction this pin exists to hold."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "Widget.java").write_text(
        "public class Widget {\n}\n", encoding="utf-8")
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    plane = sym.build_file_plane(root, inv["manifest"], cfg)
    row = plane["files"][0]
    assert "package" not in row


def test_build_file_plane_never_adds_package_key_for_a_non_java_row(tmp_path):
    """Gated on lang == "java" -- a Python file whose own text happens to
    contain the literal word "package" (a comment, a docstring) never
    gets the key at all, proving the gate is on the FILE's language, not
    on whatever java_package() would happen to (mis)parse from foreign
    text."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.py").write_text(
        "# package com.not.java;\ndef f():\n    pass\n", encoding="utf-8")
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    plane = sym.build_file_plane(root, inv["manifest"], cfg)
    row = plane["files"][0]
    assert "package" not in row
