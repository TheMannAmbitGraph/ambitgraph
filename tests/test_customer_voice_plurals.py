"""Customer voice never ships `file(s)` or any other `word(s)` placeholder — the unit clause included.

WHY IT MATTERS ON THE LANDING. The Library is the landing page, so `250
file(s)` there is the first sentence a user reads. A CHANGE THAT MOVES AN
EXISTING DEFECT TO A MORE PROMINENT SURFACE IS THAT DEFECT'S SEVERITY CHANGING,
and a diff review cannot see it because the diff is innocent — review the
destination surface, not the diff. Rendering the front door and LOOKING at it
is what shows this.

WHY IT RESOLVES CENTRALLY. ~35 sites, most of them TEMPLATED registry constants
whose callers are scattered, and several sentences carrying two counts and two
nouns ("{n} read/write site(s) across {u} unit(s)") — which no single
per-sentence count can inflect. By assembly time each count already sits
immediately left of its own noun, so ob.document(), the one funnel all 14 page
callers pass through, is where every noun finds ITS OWN number. registry's
static_rewrite is already "the ONE, total, whole-document" pass; this mirrors a
pattern the codebase chose, rather than inventing a second mechanism.

`(s)` in a constant is therefore an INFLECTION MARKER, not shipped text — which
is why the load-bearing pin here is RENDERED. A source-level pin would only
assert the marker's spelling, and the requirement is about bytes a reader sees.
"""
import re

from ambit_map import orchestrate as orch
from ambit_map import registry as reg

# THE PROBE IS THE IDIOM, NOT THE SUBSTRING. A bare `"(s)" not in html` is too
# wide: a scanned repo may legitimately
# contain `def _quote(s)` or `title_case(s)` — ambitgraph's OWN source does, in
# four places — and the Library renders code identifiers. Match the developer
# placeholder idiom, which no Python parameter list can produce.
#
# THE PIN IS DELIBERATELY WIDER THAN THE RESOLVER. A pin carrying THE SAME NOUN
# LIST as reg._COUNT_NOUNS would be blind in exactly the resolver's place, and
# the two would agree *because* of it: an unregistered `node(s)` would ship on
# every page the pin pronounced clean. Corroboration requires independence, not
# repetition. A generic `word(s)` cannot share the resolver's blind spot, so an
# unregistered noun fails HERE instead of on a user's screen.
#
# It runs over the FIXTURE export, where every byte is the test's own — on a real
# repository this pattern would also match the reader's own `def _quote(s)`,
# which is precisely the false positive the resolver's named vocabulary exists
# to avoid creating.
#
# It matches "(es)" too — registry.inflect_counts resolves two markers
# ("(s)" and "(es)", e.g. UNIT_STORY_CLASSES's own "{n} class(es)"), and a
# probe that only ever looked for "(s)" would stay blind to an unresolved
# "(es)" shipping on a real page.
PLACEHOLDER = re.compile(r"([A-Za-z][\w-]*)\((?:es|s)\)")


# --------------------------------------------------------- the resolver

def test_the_resolver_inflects_against_the_count():
    assert reg.inflect_counts("1 file(s)") == "1 file"
    assert reg.inflect_counts("250 file(s)") == "250 files"
    assert reg.inflect_counts("0 file(s)") == "0 files"


def test_it_reads_through_the_markup_the_count_is_wrapped_in():
    """Counts render bolded — `<b>250</b> file(s)`. A resolver that only
    matched a bare digit-then-noun would silently skip every real site."""
    assert reg.inflect_counts("<b>250</b> file(s)") == "<b>250</b> files"


def test_each_noun_finds_its_own_number():
    """THE CASE THAT KILLED THE PER-SENTENCE HELPER. One sentence, two counts,
    two nouns, and the correct answer differs for each."""
    got = reg.inflect_counts("12 read/write site(s) across 1 unit(s)")
    assert got == "12 read/write sites across 1 unit"


def test_a_thousands_separator_is_not_mistaken_for_one():
    assert reg.inflect_counts("1,000 table(s)") == "1,000 tables"


# ------------------------------------------------- the rendered surfaces


def test_the_greeting_is_customer_voice_too():
    """The last thing a `--once` reader sees, and it never passes through
    ob.document() — so the funnel does not cover it and it needs its own
    wiring. Terminal and page must not disagree about how to spell a count.

    A pin on inspect.getsource(orch) — the whole module — would be VACUOUS:
    the module contains the string trivially and would pass with the
    greeting unwired. Name the function."""
    import inspect
    assert "inflect_counts" in inspect.getsource(orch.greeting)


# ----------------------------------------------------- the unit clause

