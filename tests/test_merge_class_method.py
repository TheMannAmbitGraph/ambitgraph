"""extract_class / extract_method: the SAME name+AST
verify-or-refuse discipline `extract_def` already gave module-level
functions, extended to module-level classes and to methods nested
inside a class, so the harvest scan's line field (duplication.py) can
resolve every real-corpus anchor shape (whole-class, method-in-class) by
qualified name instead of a substring guess — never a fork of the
resolver, the same shared helpers underneath.
"""
import textwrap

import pytest

from ambitgraph.merge import (
    AmbiguousAnchor, UnparseableSource, extract_assign, extract_class,
    extract_def, extract_method,
)


CLASS_SRC = textwrap.dedent("""\
    from typing import Any

    class Base:
        pass

    class Widget(Base):
        \"\"\"A widget.\"\"\"

        def __init__(self, name):
            self.name = name

        def render(self) -> str:
            return f"<widget>{self.name}</widget>"
    """)


def test_extract_class_finds_module_level_class():
    got = extract_class(CLASS_SRC, "Widget")
    assert got is not None
    assert got["code"].startswith("class Widget(Base):")
    assert "def render" in got["code"]
    assert "class Base" not in got["code"]           # bounded, not the whole file


def test_extract_class_returns_none_for_unknown_name():
    assert extract_class(CLASS_SRC, "NoSuchClass") is None


def test_extract_class_raises_unparseable_source():
    with pytest.raises(UnparseableSource):
        extract_class("class Bad(:\n    pass\n", "Bad")


def test_extract_class_resolves_correctly_despite_wildly_wrong_hint():
    # mirrors test_extract_def_resolves_correctly_despite_wildly_wrong_line
    # (35% of recorded lines wrong, max offset 386) -- a SINGLE match
    # resolves by NAME via AST regardless of a garbage hint_line
    src = "\n" * 400 + CLASS_SRC
    got = extract_class(src, "Widget", hint_line=1)
    assert got is not None
    assert got["code"].startswith("class Widget(Base):")


def test_extract_class_disambiguates_via_correct_line_hint():
    src = ("class Dup:\n    x = 1\n\n\n"
           "class Dup:\n    x = 2\n")
    got = extract_class(src, "Dup", hint_line=6)
    assert got is not None
    assert "x = 2" in got["code"]
    assert "x = 1" not in got["code"]


def test_extract_class_refuses_genuinely_ambiguous_name():
    src = ("class Dup:\n    x = 1\n\n\n"
           "class Dup:\n    x = 2\n")
    with pytest.raises(AmbiguousAnchor) as ei:
        extract_class(src, "Dup", hint_line=100)
    msg = str(ei.value)
    assert "lines 1-2" in msg
    assert "lines 5-6" in msg


def test_extract_class_never_matches_a_same_named_function():
    src = "def Widget():\n    return 1\n"
    assert extract_class(src, "Widget") is None
    assert extract_def(src, "Widget") is not None       # the def is real


# ── extract_method — the dotted 'Class.method' hook shape (dup025) ─────────

def test_extract_method_finds_nested_def():
    # the returned "code" keeps its ORIGINAL indentation (it is a verbatim
    # line slice, same contract as extract_def) -- a nested method is
    # indented inside its class body, unlike a top-level def
    got = extract_method(CLASS_SRC, "Widget", "render")
    assert got is not None
    assert got["code"].strip().startswith("def render(self) -> str:")
    assert got["is_async"] is False


def test_extract_method_returns_none_for_unknown_class():
    assert extract_method(CLASS_SRC, "NoSuchClass", "render") is None


def test_extract_method_returns_none_for_unknown_method():
    assert extract_method(CLASS_SRC, "Widget", "no_such_method") is None


def test_extract_method_never_matches_a_method_of_a_different_class():
    src = textwrap.dedent("""\
        class A:
            def press(self):
                return "A"

        class B:
            def press(self):
                return "B"
        """)
    got = extract_method(src, "B", "press")
    assert 'return "B"' in got["code"]
    assert 'return "A"' not in got["code"]


def test_extract_method_resolves_correctly_despite_wildly_wrong_hint():
    src = "\n" * 400 + CLASS_SRC
    got = extract_method(src, "Widget", "render", hint_line=1)
    assert got is not None
    assert got["code"].strip().startswith("def render(self) -> str:")


def test_extract_method_raises_unparseable_source():
    with pytest.raises(UnparseableSource):
        extract_method("class Bad(:\n    pass\n", "Bad", "m")


def test_extract_method_async_def():
    src = textwrap.dedent("""\
        class Coordinator:
            async def async_setup(self):
                return True
        """)
    got = extract_method(src, "Coordinator", "async_setup")
    assert got is not None
    assert got["is_async"] is True


def test_extract_method_ambiguous_anchor_message_is_not_garbled():
    # `noun` already read "methods named
    # 'press' in class 'Foo'" and _find_named_node's own template appended
    # " named 'press' in this file" AGAIN — a duplicated, ungrammatical
    # refusal that violates the plain-words refusal law.
    src = textwrap.dedent("""\
        class Foo:
            def press(self):
                return 1

            def press(self):
                return 2
        """)
    with pytest.raises(AmbiguousAnchor) as ei:
        extract_method(src, "Foo", "press", hint_line=100)
    msg = str(ei.value)
    assert msg.count("press") == 1          # the name appears exactly once
    assert "named" not in msg.split("named", 1)[1]  # "named" appears once
    assert "methods in class 'Foo' named 'press' in this file" in msg


# ── extract_assign — the module-level "NAME = ..." / "NAME: T = ..." hook
# shape: a real-corpus hook can be an
# annotated or plain module-level assignment, e.g. a sprinkler plugin's
# "SENSOR_DESCRIPTIONS: tuple[SprinkleBinarySensorEntityDescription, ...]".
# Same name+AST verify-or-refuse discipline as extract_def/extract_class.

def test_extract_assign_finds_plain_module_level_assignment():
    src = "X = 1\nY = 2\n"
    got = extract_assign(src, "Y")
    assert got is not None
    assert got["code"] == "Y = 2"


def test_extract_assign_finds_annotated_module_level_assignment():
    src = textwrap.dedent("""\
        class Widget:
            pass


        SENSOR_DESCRIPTIONS: tuple[Widget, ...] = (
            Widget(),
        )
        """)
    got = extract_assign(src, "SENSOR_DESCRIPTIONS")
    assert got is not None
    assert got["code"].startswith("SENSOR_DESCRIPTIONS: tuple[Widget, ...] = (")
    assert "class Widget" not in got["code"]


def test_extract_assign_returns_none_for_unknown_name():
    assert extract_assign("X = 1\n", "NoSuchName") is None


def test_extract_assign_returns_none_for_a_def_or_class_binding():
    # a def/class binding is not an assignment — the caller (duplication's
    # candidate resolver) falls through to extract_def/extract_class instead
    src = "def X():\n    return 1\n"
    assert extract_assign(src, "X") is None


def test_extract_assign_raises_unparseable_source():
    with pytest.raises(UnparseableSource):
        extract_assign("X = (:\n", "X")


def test_extract_assign_disambiguates_via_correct_line_hint():
    src = "X = 1\n\n\nX = 2\n"
    got = extract_assign(src, "X", hint_line=4)
    assert got["code"] == "X = 2"


def test_extract_assign_refuses_genuinely_ambiguous_name():
    src = "X = 1\n\n\nX = 2\n"
    with pytest.raises(AmbiguousAnchor):
        extract_assign(src, "X", hint_line=100)
