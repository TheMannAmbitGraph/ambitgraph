"""ambitgraph/symbols.py's Java class visibility is DERIVED from the real
modifier list via the same _java_visibility() helper the method path uses
(public/private/protected when the modifier is present, "package" --
Java's true default -- when none is), never hardcoded "public". A
hardcoded "public" renders most classes of a real-world Java scan,
nested ones included, as public although they are package-private, while
the SAME run emits "package"/"protected" correctly for methods.

Fixtures reuse the existing tests/fixtures/symbols/ Java fixtures where
they already carry the right shape (java_file_scope.java's WidgetUtil is
public; jsp_declarations.jsp's nested `class Foo { int x; }` is
package-private), plus inline text for a nested `static class` pair and
a package-private top-level class whose signature reads "class NAME"
with no modifier word, so a hardcoded "public" would silently
contradict its own signature.
"""
from ambitgraph import symbols as sym

import _samples  # tests/_samples.py

#: the symbols family, its page samples under their page names
FIX = _samples.family("symbols")


def _read(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def test_public_top_level_class_is_public():
    """java_file_scope.java's WidgetUtil is `public class WidgetUtil`.
    Revert: the hardcoded "public" literal happens to still pass this
    one -- kept for regression coverage of the public case, not the red
    pin (see the package-private tests below for that)."""
    syms = sym.extract_java_symbols(_read("java_file_scope.java"))
    by_name = {s["name"]: s for s in syms}
    assert by_name["WidgetUtil"]["visibility"] == "public"


def test_package_private_nested_class_in_jsp_scriptlet_is_package():
    """jsp_declarations.jsp's `class Foo { int x; }` (inside the <%! %>
    block) carries no modifier at all -- Java's true package-private
    default. Revert: the hardcoded "public" literal reports "public"
    instead of "package" and this assertion fails."""
    syms = sym.extract_jsp_symbols(_read("jsp_declarations.jsp"))
    by_name = {s["name"]: s for s in syms}
    assert by_name["Foo"]["kind"] == "class"
    assert by_name["Foo"]["visibility"] == "package"


_NESTED_STATIC_JAVA = (
    "package com.example;\n\n"
    "public class Outer {\n"
    "    protected static class Inner {\n"
    "        int y;\n"
    "    }\n\n"
    "    private static class Hidden {\n"
    "        int z;\n"
    "    }\n"
    "}\n"
)


def test_nested_static_classes_carry_their_own_real_visibility():
    """A `protected static class` and a `private static class`, both
    nested inside a `public class` -- each must report its OWN real
    visibility, never inherited from the enclosing class and never the
    hardcoded literal. Revert: all three read "public" (Outer's own
    assertion still passes by coincidence; Inner and Hidden's fail)."""
    syms = sym.extract_java_symbols(_NESTED_STATIC_JAVA)
    by_name = {s["name"]: s for s in syms}
    assert by_name["Outer"]["visibility"] == "public"
    assert by_name["Inner"]["visibility"] == "protected"
    assert by_name["Hidden"]["visibility"] == "private"


_PACKAGE_PRIVATE_CONTROLLER_JAVA = (
    "package com.example;\n\n"
    "class LedgerController {\n"
    "    void handle() {}\n"
    "}\n"
)


def test_signature_and_visibility_agree_for_a_package_private_class():
    """A package-private class whose SIGNATURE reads correctly ("class
    LedgerController", no modifier word) must not sit beside a WRONG
    "public" visibility value, the two fields contradicting each other.
    This pin asserts they agree: no modifier in the signature means
    "package" in visibility, never "public". Revert: signature stays
    "class LedgerController" (the signature path does not read the
    visibility) while visibility reads "public" -- the disagreement this
    assertion exists to catch."""
    syms = sym.extract_java_symbols(_PACKAGE_PRIVATE_CONTROLLER_JAVA)
    by_name = {s["name"]: s for s in syms}
    c = by_name["LedgerController"]
    assert c["kind"] == "class"
    assert c["signature"] == "class LedgerController"
    assert c["visibility"] == "package"
