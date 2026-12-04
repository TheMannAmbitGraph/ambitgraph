"""The word "Cockpit" is retired from everything a person reads.

The retirement is a state, not an edit: a patch satisfies an edit; only
a test keeps a state.

This reads the BUILT document rather than the source, and it does so
because grepping the source is exactly how emitted
strings get missed - among them the trust banner, the sticky line across the top of
every screen and the most-read string in the whole page.

SCOPE: this governs EMITTED
BYTES only. `ambit map` and every command, package, module, function and
identifier keeps its name forever, and a spec document keeps its
filename: it is path plumbing, cited elsewhere, and it
follows the standing pattern for legacy names - internal paths keep
them, surfaces a visitor reads never carry them.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_shell import run_fixture                  # noqa: E402

from ambitgraph.shell import build_shell            # noqa: E402


def _built(**kw) -> str:
    return build_shell([run_fixture()], None, [], [], **kw)


def test_the_retired_word_appears_nowhere_in_the_built_document():
    html = _built(demo=True)
    hits = []
    low = html.lower()
    i = low.find("cockpit")
    while i != -1:
        hits.append(html[max(0, i - 60):i + 50].replace(chr(10), " "))
        i = low.find("cockpit", i + 1)
    assert not hits, (
        "the retired word is in the emitted document:\n"
        + "\n".join("  ..." + h for h in hits))


def test_the_chrome_follows_the_portal_when_a_portal_names_the_page():
    """The rule that survives the retirement: a portal's own title
    names the page, so the masthead and the crumbs cannot drift from the
    identity of the thing being rendered."""
    from ambitgraph.shell import _page_name

    class _P:
        title = "Omniscient"

    assert _page_name(_P()) == "Omniscient"
    assert _page_name(None) == ""          # no portal names it: brand only
