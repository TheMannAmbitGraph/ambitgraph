"""The GATE, made visible.

The gate records one
append-only disclosure every time an assistant generated a NEW unit for an
ambit the map does not cover, each carrying the assistant's own stated
reason. The payload carries them (`run["disclosures"]`, newest 200, with
`run["disclosures_total"]`), and this surface renders them.

Two rules bind this surface:

* **Vocabulary** — a disclosure is a REVIEWABLE CLAIM, not chrome. The
  description, the planned anchor and the reason are DATA: rendered
  verbatim (escaped), never paraphrased, never restyled into a verdict.
* **Declared bounds** — the payload bound is stated, never applied silently
  ("showing the newest 200 of N"), the same idiom every other omission on
  the page uses.

Gate posture is derivable with no new plumbing: a run with a ratified map
answers REUSE questions (an OPEN gate); a draft-only run can only answer
CONTESTED. That is a claim about what the gate CAN say, so the chip says so
in those words and never implies a verdict about the code.
"""
import re

from ambitgraph.shell import build_shell

from test_shell import run_fixture


def disc(desc, anchor="", reason="", at="2026-08-20T09:00:00"):
    return {"description": desc, "planned_anchor": anchor,
            "reason": reason, "at": at}


def gated(name="run-x", n=3, total=None, **kw):
    ds = [disc(f"a new csv splitter {i}", f"src/s{i}.py::split{i}",
               f"nothing in the map covers csv splitting ({i})")
          for i in range(n)]
    return run_fixture(name, disclosures=ds,
                       disclosures_total=(n if total is None else total), **kw)


def block_of(html, key):
    return html.split(f'data-panel="{key}"')[1].split("</section>")[0]


# --- the disclosure list ---------------------------------------------------

def test_a_run_with_disclosures_gets_its_own_block():
    html = build_shell([gated()], None, [], [])
    assert 'data-panel="audits.scans.disclosures.run-x"' in html
    body = block_of(html, "audits.scans.disclosures.run-x")
    # the surface's own wording
    assert "generated 3 new units for unmapped ambits" in body
    assert "each carries its stated reason" in body


def test_a_run_without_disclosures_grows_no_empty_block():
    # a run with no disclosures renders no empty disclosure list: six runs
    # each saying "none" is noise, not honesty
    html = build_shell([run_fixture("run-x")], None, [], [])
    assert "audits.scans.disclosures." not in html


def test_every_disclosure_renders_its_own_words_verbatim():
    ds = [disc("a brand-new CSV splitter", "src/csv.py::split",
               "nothing in the map covers this")]
    html = build_shell([run_fixture("run-x", disclosures=ds,
                                    disclosures_total=1)], None, [], [])
    body = block_of(html, "audits.scans.disclosures.run-x")
    assert "a brand-new CSV splitter" in body
    assert "src/csv.py::split" in body
    assert "nothing in the map covers this" in body
    assert "2026-08-20" in body


def test_a_disclosure_is_data_and_can_never_become_markup():
    ds = [disc("<img src=x onerror=alert(1)>", "a::b",
               "</script><b>not chrome</b>")]
    html = build_shell([run_fixture("run-x", disclosures=ds,
                                    disclosures_total=1)], None, [], [])
    body = block_of(html, "audits.scans.disclosures.run-x")
    assert "<img src=x" not in body
    assert "&lt;img src=x" in body
    assert "<b>not chrome</b>" not in body


def test_a_disclosure_with_no_reason_says_so_rather_than_going_blank():
    ds = [disc("a new thing", "a::b", "")]
    html = build_shell([run_fixture("run-x", disclosures=ds,
                                    disclosures_total=1)], None, [], [])
    body = block_of(html, "audits.scans.disclosures.run-x")
    assert "no reason given" in body


def test_the_payload_bound_is_stated_never_applied_silently():
    html = build_shell([gated(n=3, total=871)], None, [], [])
    body = block_of(html, "audits.scans.disclosures.run-x")
    assert "showing the newest 3 of 871" in body


def test_an_unbounded_run_says_nothing_about_bounds():
    html = build_shell([gated(n=3, total=3)], None, [], [])
    assert "showing the newest" not in block_of(
        html, "audits.scans.disclosures.run-x")


def test_the_block_count_is_what_the_run_actually_holds():
    html = build_shell([gated(n=3, total=871)], None, [], [])
    hd = block_of(html, "audits.scans.disclosures.run-x").split(
        "cp-panel__bd")[0]
    assert ">871<" in hd, hd


# --- the gate-posture chip -------------------------------------------------

def test_a_ratified_run_reads_as_an_open_gate():
    run = run_fixture("run-x", ratified={"units": [], "stats": {}})
    html = build_shell([run], None, [], [])
    card = html.split('data-run-card="run-x"')[1].split(
        '<div class="changed"')[0]
    # the chip's VALUE is the posture; "gate" belongs to its
    # LABEL, not said twice
    assert ">OPEN<" in card
    assert "gate — what it can answer" in card
    assert "reuse" in card.lower()


def test_a_draft_only_run_reads_as_a_contested_gate():
    html = build_shell([run_fixture("run-x", ratified=None)], None, [], [])
    card = html.split('data-run-card="run-x"')[1].split(
        '<div class="changed"')[0]
    assert ">CONTESTED<" in card


def test_the_posture_chip_describes_the_gate_never_the_code():
    """CONTESTED is a fact about what the gate can ANSWER (no ratified map
    to answer from), never a verdict on the repository: no alarm word ever
    lands on the scanned code."""
    html = build_shell([run_fixture("run-x", ratified=None)], None, [], [])
    card = html.split('data-run-card="run-x"')[1].split(
        '<div class="changed"')[0]
    tip = re.search(r'title="([^"]*gate[^"]*)"', card, re.I)
    assert tip, card[:600]
    assert "ratified map" in tip.group(1)


def test_the_posture_chip_carries_its_own_definition_on_both_states():
    for ratified in ({"units": [], "stats": {}}, None):
        html = build_shell([run_fixture("run-x", ratified=ratified)],
                           None, [], [])
        card = html.split('data-run-card="run-x"')[1].split(
            '<div class="changed"')[0]
        assert re.search(r'title="[^"]{20,}"', card), (ratified, card[:400])


def test_every_glyph_the_page_references_exists_in_its_sprite():
    """Mechanical, not a hand-kept list: a `<use href="#missing">` for a glyph
    the page's sprite does not define renders NOTHING, and no other test says
    so. The page is self-contained, so the sprite is the only place a glyph
    can come from."""
    html = build_shell([gated(), run_fixture("run-y")], None, [], [])
    used = set(re.findall(r'<use href="#(ic-[a-z-]+)">', html))
    defined = set(re.findall(r'<symbol id="(ic-[a-z-]+)"', html))
    assert used, "no glyphs referenced at all — the selector drifted"
    assert used <= defined, f"referenced but never drawn: {used - defined}"
