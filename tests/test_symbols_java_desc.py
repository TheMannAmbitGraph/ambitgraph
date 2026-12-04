"""extract_desc's java arm: without a `.java` branch `desc` would be ""
for every Java file, silently, with no BLIND_SENTENCES entry naming the
gap.

The convention pinned here in BOTH directions: a REAL
javadoc (`/**...*/`) is preferred and measured verbatim; a plain
`/*...*/` block (the common LICENSE-HEADER shape -- "Copyright ... All
rights reserved.") is DELIBERATELY NOT taken as a fallback, unlike the
JS arm's own `/* */` fallback just below it in the same function --
falls through to the SAME leading `//` block shape every other
comment-prefixed branch here already uses when no javadoc is found.
"""
from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory
from ambitgraph import symbols as sym


def test_javadoc_is_measured_verbatim():
    text = (
        "/** Utility helpers for widget rendering. */\n"
        "package com.example;\n\n"
        "public class WidgetUtil {\n"
        "}\n"
    )
    assert sym.extract_desc(text, ".java") == "Utility helpers for widget rendering."


def test_plain_license_header_yields_no_desc():
    """A plain `/* ... */` block (single leading star) -- the license-
    header shape -- is DELIBERATELY NOT taken, unlike the JS arm's own
    `/* */` fallback. Revert this convention choice (fall back to a
    plain `/\\*(.*?)\\*/` search, mirroring the JS arm) and this goes
    red: `desc` would read the license text instead of coming back
    empty."""
    text = (
        "/*\n"
        " * Copyright 2026 Example Corp. All rights reserved.\n"
        " */\n"
        "package com.example;\n\n"
        "public class WidgetUtil {\n"
        "}\n"
    )
    assert sym.extract_desc(text, ".java") == ""


def test_javadoc_wins_over_an_earlier_license_header():
    """Both shapes present, in the realistic order (license header
    first, then a real javadoc right above the class) -- the FIRST
    `/**...*/` found anywhere in the head wins, never the earlier plain
    `/*...*/`. Proves the preference is genuinely javadoc-vs-license
    (shape-based, via the second `*`), not merely "first comment in the
    file"."""
    text = (
        "/*\n"
        " * Copyright 2026 Example Corp. All rights reserved.\n"
        " */\n"
        "package com.example;\n\n"
        "/** Utility helpers for widget rendering. */\n"
        "public class WidgetUtil {\n"
        "}\n"
    )
    assert sym.extract_desc(text, ".java") == "Utility helpers for widget rendering."


def test_leading_line_comment_block_used_when_no_javadoc_present():
    """No javadoc anywhere, no license header either -- falls through to
    the SAME leading `//` block shape the JS arm already uses (one-per-
    line, contiguous from the top)."""
    text = (
        "// Utility helpers for widget rendering.\n"
        "// Kept deliberately small.\n"
        "package com.example;\n\n"
        "public class WidgetUtil {\n"
        "}\n"
    )
    assert (sym.extract_desc(text, ".java")
           == "Utility helpers for widget rendering. Kept deliberately small.")


def test_neither_javadoc_nor_leading_comment_yields_empty_desc():
    text = "package com.example;\n\npublic class WidgetUtil {\n}\n"
    assert sym.extract_desc(text, ".java") == ""


def test_build_file_plane_carries_the_java_desc_into_the_row(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "WidgetUtil.java").write_text(
        "/** Utility helpers for widget rendering. */\n"
        "package com.example;\n\n"
        "public class WidgetUtil {\n"
        "}\n",
        encoding="utf-8")
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    plane = sym.build_file_plane(root, inv["manifest"], cfg)
    row = plane["files"][0]
    assert row["desc"] == "Utility helpers for widget rendering."
