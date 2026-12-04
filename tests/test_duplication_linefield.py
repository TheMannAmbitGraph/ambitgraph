"""The scan's recorded `line` field. `duplication.py`'s naive locator
(`_find_line`) is a SUBSTRING search: a shorter real identifier that is a
literal prefix of a longer, unrelated one defined earlier in the file
collides on the earlier line. On a measured real corpus, 53 of 150
resolvable members (35%) recorded a wrong line, max offset 386, 51
distinct (file, line) pairs shared by 2+ different anchors. The canonical
example: `BreezeGaugeSensor` recorded line 53 (inside
`BreezeGaugeSensorDescription`, which contains `BreezeGaugeSensor` as a
literal substring) instead of its true line 416.

`resolve_line` resolves every Python anchor by qualified name via `ast`,
reusing merge.py's resolver (`extract_def`/`extract_class`/
`extract_method`, extended to classes and methods) — never a substring
guess. These tests reproduce the measured corruption directly: the
`_find_line`-collision assertions pin the naive locator's collision
(`_find_line` itself still collides — it is simply not trusted alone for
Python), and the rest hold `resolve_line`/`extract_snippet`/
`build_duplication` to the true line.
"""
import textwrap

import pytest

from ambitgraph.config import ScanConfig
from ambitgraph.duplication import (
    _find_line, build_duplication, extract_snippet, resolve_line,
)


def unit(file, hook, **kw):
    return {"anchor": f"{file}::{hook}", "file": file, "hook": hook, **kw}


def _prefix_pair_like(gap: int = 360):
    """Reproduces the measured shape with invented names (the scanned
    file's line 53 and lines 416-418): a same-file class pair where the
    LATER class's name is a literal PREFIX of the EARLIER class's name,
    AND the later class's
    header is black-wrapped across three lines while its recorded anchor
    hook is a single-line, generics-stripped paraphrase of it
    ("BreezeGaugeSensor(CoordinatorEntity, SensorEntity)" vs the source's
    "class BreezeGaugeSensor(\\n    CoordinatorEntity[...], SensorEntity\\n):").
    The literal/stripped needles in `_find_line` therefore never match
    anywhere in the file, so it falls through to the longest-identifier-
    token fallback — which hits the earlier class's line first. The class
    name is 17 letters, as long as `CoordinatorEntity` and ahead of it in
    the hook, so the length-sorted fallback tries the class name first; a
    shorter name would hand the fallback to the base class instead. Returns
    (text, true_line_of_BreezeGaugeSensor)."""
    lines = ["from typing import Any", "",
             "class BreezeGaugeSensorDescription(SensorEntityDescription):",
             '    """Shares a name PREFIX with the real target below."""',
             "    key: str = 'x'", ""]
    lines += [f"# filler line {i}" for i in range(gap)]
    true_idx = len(lines)                    # 0-based -> 1-based = true_idx+1
    lines += ["class BreezeGaugeSensor(",
              "    CoordinatorEntity[BreezeReadingsCoordinator], "
              "SensorEntity",
              "):",
              '    """The real target, hundreds of lines below the prefix."""',
              "    def __init__(self):",
              "        pass"]
    text = "\n".join(lines) + "\n"
    return text, true_idx + 1


# ── ground truth: WHY the naive locator collides (it still does —
# _find_line is unchanged; it is simply not trusted alone) ─────────────────

def test_naive_locator_collides_on_prefix_substring():
    text, true_line = _prefix_pair_like()
    lines = text.splitlines()
    assert true_line > 300                                  # genuinely far
    short_hit = _find_line(lines, "BreezeGaugeSensor(CoordinatorEntity, "
                                  "SensorEntity)")
    long_hit = _find_line(lines, "BreezeGaugeSensorDescription("
                                 "SensorEntityDescription)")
    # both resolve to the SAME (wrong, for the short one) line: the exact
    # 51-distinct-(file,line)-pairs-shared-by-2+-anchors defect, measured
    assert short_hit == long_hit == 3
    assert short_hit != true_line


# ── resolve_line: the qualified-name resolver ───────────────────────────

def test_resolve_line_fixes_prefix_substring_collision():
    text, true_line = _prefix_pair_like()
    lines = text.splitlines()
    got = resolve_line("sensor.py", lines,
                       "BreezeGaugeSensor(CoordinatorEntity, SensorEntity)")
    assert got["verified"] is True
    assert got["line"] == true_line
    assert got["reported_line"] == 3                         # provenance kept
    assert got["line"] != got["reported_line"]


def test_resolve_line_distinguishes_both_classes_correctly():
    text, true_line = _prefix_pair_like()
    lines = text.splitlines()
    desc = resolve_line("sensor.py", lines,
                        "BreezeGaugeSensorDescription(SensorEntityDescription)")
    sensor = resolve_line("sensor.py", lines,
                          "BreezeGaugeSensor(CoordinatorEntity, SensorEntity)")
    assert desc["line"] == 3
    assert sensor["line"] == true_line
    assert desc["line"] != sensor["line"]                     # no collision
    assert desc["verified"] and sensor["verified"]


def test_resolve_line_dotted_class_method_hook():
    # a dotted Class.method hook: 'PorchButtonEntity.press'
    src = textwrap.dedent("""\
        class PorchButtonEntity(ButtonEntity):
            def __init__(self, coordinator):
                self.coordinator = coordinator

            def press(self) -> None:
                self.coordinator.switch(True)
        """)
    lines = src.splitlines()
    press_line = next(i for i, l in enumerate(lines, 1)
                      if l.strip().startswith("def press"))
    got = resolve_line("button.py", lines, "PorchButtonEntity.press")
    assert got["verified"] is True
    assert got["line"] == press_line


def test_resolve_line_ignores_wrong_hint_for_unique_name():
    # the merge-path independence law, at harvest time: a garbage reported
    # line must never poison AST resolution of a name that is for real
    # unique in the file
    text, true_line = _prefix_pair_like(gap=5)
    lines = text.splitlines()
    got = resolve_line("sensor.py", lines,
                       "BreezeGaugeSensor(CoordinatorEntity, SensorEntity)")
    assert got["line"] == true_line


def test_resolve_line_records_unresolved_honestly():
    # a hook AST can't confirm (no such name anywhere) still gets a best
    # -effort line for snippet purposes, but MUST say it is unverified —
    # never silently pass a substring hit off as truth
    lines = ['MSG = "the helper text"']
    got = resolve_line("x.py", lines, "helper")
    assert got["line"] == 1
    assert got["verified"] is False
    assert got["reported_line"] == 1


def test_resolve_line_non_python_file_stays_naive():
    lines = [".card { color: red; }"]
    got = resolve_line("s.css", lines, ".card")
    assert got["line"] == 1
    assert got["verified"] is False


# ── extract_snippet: the same resolver, at the public call site ───────────

def test_extract_snippet_reports_true_line_and_verified_flag(tmp_path):
    root = tmp_path / "r"
    root.mkdir()
    text, true_line = _prefix_pair_like()
    (root / "sensor.py").write_text(text, encoding="utf-8")
    u = unit("sensor.py",
             "BreezeGaugeSensor(CoordinatorEntity, SensorEntity)")
    snip = extract_snippet(root, u, window=10, stop_lines=None)
    assert snip is not None
    assert snip["line"] == true_line
    assert snip["line_verified"] is True
    assert snip["line_reported"] == 3
    assert "class BreezeGaugeSensor(" in snip["text"]


def test_extract_snippet_still_none_when_hook_genuinely_absent(tmp_path):
    root = tmp_path / "r"
    root.mkdir()
    (root / "x.py").write_text("def real_fn():\n    return 1\n",
                               encoding="utf-8")
    snip = extract_snippet(root, unit("x.py", "no_such_hook_at_all"),
                           window=10, stop_lines=None)
    assert snip is None


# ── build_duplication: the collision never swallows a real member ─────────

def test_build_duplication_no_longer_false_collapses_same_site(tmp_path):
    root = tmp_path / "r"
    root.mkdir()
    text, _true_line = _prefix_pair_like(gap=5)
    (root / "sensor.py").write_text(text, encoding="utf-8")
    units = [
        unit("sensor.py",
             "BreezeGaugeSensorDescription(SensorEntityDescription)"),
        unit("sensor.py",
             "BreezeGaugeSensor(CoordinatorEntity, SensorEntity)"),
    ]
    out = build_duplication(root, units, ScanConfig())
    # under the naive locator these two DIFFERENT classes collide on the
    # SAME line and the second is wrongly recorded as a re-description
    # of the first ("same_site") — a real unit silently lost
    assert out["same_site"] == []


def test_build_duplication_members_carry_verified_and_reported_lines(
        tmp_path):
    root = tmp_path / "r"
    root.mkdir()
    fn = textwrap.dedent("""\
        def render_invoice(rows, customer):
            total = 0
            html = ['<table class="invoice">']
            for row in rows:
                total += row.amount * row.qty
                html.append(f'<tr><td>{row.name}</td><td>{row.amount}</td></tr>')
            html.append(f'<tr class="total"><td>Total</td><td>{total}</td></tr>')
            html.append('</table>')
            return ''.join(html)
        """)
    (root / "a.py").write_text(fn, encoding="utf-8")
    (root / "b.py").write_text(fn.replace("render_invoice", "render_bill"),
                               encoding="utf-8")
    units = [unit("a.py", "render_invoice"), unit("b.py", "render_bill")]
    out = build_duplication(root, units, ScanConfig())
    assert len(out["clusters"]) == 1
    for m in out["clusters"][0]["members"]:
        assert m["line"] == 1
        assert m["line_verified"] is True
        assert m["line_reported"] == 1


def test_build_duplication_deterministic_with_line_fix(tmp_path):
    root = tmp_path / "r"
    root.mkdir()
    text, _ = _prefix_pair_like(gap=5)
    (root / "sensor.py").write_text(text, encoding="utf-8")
    units = [
        unit("sensor.py",
             "BreezeGaugeSensorDescription(SensorEntityDescription)"),
        unit("sensor.py",
             "BreezeGaugeSensor(CoordinatorEntity, SensorEntity)"),
    ]
    a = build_duplication(root, units, ScanConfig())
    b = build_duplication(root, units, ScanConfig())
    assert a == b


# ── real-corpus hook shapes beyond the bare form: a literal
# "class Name(...)" header (the harvest hook keeps the "class "
# keyword — the tests above exercise only the bare "Name(Base)" shape),
# an annotated module-level assignment, and a chain whose pieces must
# resolve in HOOK order, never by token length. On the measured real
# corpus, a `class Entity(metaclass=ABCCachedProperties, ...)` hook
# resolved to the METACLASS named inside its own header, and a
# `SENSOR_DESCRIPTIONS: tuple[...]` hook resolved to the class named in
# its own type annotation. ────────────────────────────────────────────────

def test_resolve_line_class_keyword_hook_does_not_pick_metaclass():
    src = textwrap.dedent("""\
        class ABCCachedProperties(type):
            pass


        class EntityDescription:
            pass


        class Entity(metaclass=ABCCachedProperties, frozen_or_thawed=True):
            def __init__(self):
                pass
        """)
    lines = src.splitlines()
    entity_line = next(i for i, l in enumerate(lines, 1)
                       if l.startswith("class Entity("))
    got = resolve_line("entity.py", lines,
                       "class Entity(metaclass=ABCCachedProperties, ...)")
    assert got["verified"] is True
    assert got["line"] == entity_line


def test_resolve_line_class_keyword_hook_no_parens():
    src = textwrap.dedent("""\
        class Something:
            pass


        class EntityDescription:
            pass
        """)
    lines = src.splitlines()
    got = resolve_line("entity.py", lines, "class EntityDescription")
    assert got["verified"] is True
    assert got["line"] == 5


def test_resolve_line_annotated_assignment_hook_does_not_pick_the_annotation_class():
    src = textwrap.dedent("""\
        class SprinkleBinarySensorEntityDescription:
            pass


        SENSOR_DESCRIPTIONS: tuple[SprinkleBinarySensorEntityDescription, ...] = (
            SprinkleBinarySensorEntityDescription(),
        )
        """)
    lines = src.splitlines()
    assign_line = next(i for i, l in enumerate(lines, 1)
                       if l.startswith("SENSOR_DESCRIPTIONS"))
    got = resolve_line(
        "binary_sensor.py", lines,
        "SENSOR_DESCRIPTIONS: tuple[SprinkleBinarySensorEntityDescription, ...]")
    assert got["verified"] is True
    assert got["line"] == assign_line


def test_resolve_line_chain_hook_prefers_first_hook_order_not_longest_name():
    src = textwrap.dedent("""\
        class SprinkleBinarySensor(SprinkleEntity, BinarySensorEntity):
            pass


        class SprinkleZoneBinarySensor(SprinkleZoneEntity, BinarySensorEntity):
            pass
        """)
    lines = src.splitlines()
    first_line = next(i for i, l in enumerate(lines, 1)
                      if l.startswith("class SprinkleBinarySensor("))
    got = resolve_line(
        "binary_sensor.py", lines,
        "class SprinkleBinarySensor(SprinkleEntity, BinarySensorEntity) / "
        "class SprinkleZoneBinarySensor(SprinkleZoneEntity, BinarySensorEntity)")
    assert got["verified"] is True
    assert got["line"] == first_line


# ── end_line threaded through to the snippet / cluster member record
# (`resolve_line` computes it; these pin that the records carry it) ───────

def test_extract_snippet_carries_end_line(tmp_path):
    root = tmp_path / "r"
    root.mkdir()
    text, true_line = _prefix_pair_like(gap=5)
    (root / "sensor.py").write_text(text, encoding="utf-8")
    u = unit("sensor.py",
             "BreezeGaugeSensor(CoordinatorEntity, SensorEntity)")
    snip = extract_snippet(root, u, window=10, stop_lines=None)
    assert snip is not None
    assert snip["line_end"] is not None
    assert snip["line_end"] >= true_line


def test_build_duplication_members_carry_line_end(tmp_path):
    root = tmp_path / "r"
    root.mkdir()
    fn = textwrap.dedent("""\
        def render_invoice(rows, customer):
            total = 0
            html = ['<table class="invoice">']
            for row in rows:
                total += row.amount * row.qty
                html.append(f'<tr><td>{row.name}</td><td>{row.amount}</td></tr>')
            html.append(f'<tr class="total"><td>Total</td><td>{total}</td></tr>')
            html.append('</table>')
            return ''.join(html)
        """)
    (root / "a.py").write_text(fn, encoding="utf-8")
    (root / "b.py").write_text(fn.replace("render_invoice", "render_bill"),
                               encoding="utf-8")
    units = [unit("a.py", "render_invoice"), unit("b.py", "render_bill")]
    out = build_duplication(root, units, ScanConfig())
    assert len(out["clusters"]) == 1
    for m in out["clusters"][0]["members"]:
        assert m["line_verified"] is True
        assert m["line_end"] == 9        # ast end_lineno of the def, verbatim
