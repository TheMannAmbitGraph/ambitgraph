"""A page must not have to parse itself to tell the truth.

THE LAW, written into this shell in several docstrings and
enforced generally only by this guard: facts are resolved in Python at BUILD time,
before bytes reach the browser. A page that must parse its own inlined
JSON to state a fact can disagree with itself — the rendered sentence and
the island drift apart, and the reader has no way to tell which one lied.

WHY THIS GUARD EXISTS AND WHY IT IS SHAPED THIS WAY. A per-screen check
(one line in one screen's tests asserting that that screen inlines no
JSON) covers one screen only. A blanket ban is not
possible, because two islands are legitimate and deliberate — so the
sentence would otherwise stay prose everywhere else. Prose that describes a constraint
does not enforce it.

The distinction the law actually draws is not "JSON in the page" but
WHAT THE JSON IS FOR:

  - material for an INTERACTION (an export payload the viewer downloads,
    an editor's working copy of a file) is data the page CARRIES. It
    states nothing; nothing on screen claims to be derived from it.
  - a FACT THE PAGE ASSERTS — a count, a status, a verdict — must be
    resolved before the bytes are written, or the page has two sources
    for one claim and no way to reconcile them.

So this is a REGISTRY, not a ban: every island must be declared with the
reason it is the first kind. A new undeclared one fails, and the failure
asks the question that matters — is this carrying material, or is it a
fact the page should already have resolved?

The registry is not speculative. It catches an island like `cp-mds-data`
that nobody declared, and it asks the question at the moment
an island is added.
"""
import re

from test_shell import run_fixture

from ambitgraph.shell import build_shell

#: identifier -> why this island carries MATERIAL rather than a claim.
#: Adding an entry is a deliberate act and the reason is the entry.
DECLARED_ISLANDS = {
    "cp-ratify-open": (
        "the ratify export payload: what the viewer downloads and ingests "
        "as an action. The page states nothing from it - the rulings it "
        "carries become real only after the export/ingest round trip the "
        "trust banner describes."),
    "cp-mds-data": (
        "the editor's working copy - each file's text, sha and editable "
        "flags. It is the material being edited, not a fact the page "
        "asserts about the scan; no rendered sentence is derived from it."),
}

ISLAND_RE = re.compile(r'<script type="application/json"([^>]*)>')
IDENT_RE = re.compile(r'(?:id|class)="([^"]+)"')


def islands(html: str) -> list:
    """Every inlined JSON island's identifier, in document order."""
    out = []
    for attrs in ISLAND_RE.findall(html):
        m = IDENT_RE.search(attrs)
        out.append(m.group(1).strip() if m else "<unidentified>")
    return out


def undeclared(html: str) -> list:
    return [i for i in islands(html) if i not in DECLARED_ISLANDS]


def _full_build() -> str:
    """A build with everything on, so no island can hide behind a screen
    that a narrower fixture never renders."""
    return build_shell([run_fixture()], None, [], [], demo=True)


def test_every_inlined_island_in_a_full_build_is_declared():
    bad = undeclared(_full_build())
    assert not bad, (
        "undeclared JSON island(s) in the emitted page: "
        + ", ".join(bad) + ".\n"
        "A page must not have to parse itself to tell the truth. Before "
        "declaring one, answer the question this guard exists to ask: is "
        "this MATERIAL the page carries for an interaction, or is it a "
        "FACT the page asserts? If the second, resolve it in Python at "
        "build time - two sources for one claim is two claims.")


def test_the_guard_catches_an_UNDECLARED_island():
    """A registry nobody has watched reject something is a registry
    nobody knows works. This is the exact shape a future addition takes."""
    html = ('<body><script type="application/json" id="cp-new-thing">'
            '{"a":1}</script></body>')
    assert undeclared(html) == ["cp-new-thing"]


def test_an_island_with_no_identifier_is_undeclared_not_ignored():
    """An anonymous island cannot be matched against the registry, and
    unmatchable must never read as permitted - that is the skip-condition
    trap, where absence of a signal becomes consent."""
    html = '<script type="application/json">{"a":1}</script>'
    assert undeclared(html) == ["<unidentified>"]


def test_every_declaration_carries_its_reason():
    """The reason IS the entry. A registry of bare identifiers would let
    a later addition be waved through by adding a name, which is
    ceremony, not a reason."""
    for ident, why in DECLARED_ISLANDS.items():
        assert len(why) > 60, f"{ident} is declared without a real reason"
        assert "not a fact" in why or "states nothing" in why, (
            f"{ident}'s reason does not say why it is MATERIAL rather "
            f"than a claim the page makes")
