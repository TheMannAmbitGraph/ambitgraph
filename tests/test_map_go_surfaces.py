"""GO'S IMPORT EDGES REACH THE SURFACE -- the routing gate, and what reds without it.

The Go analogue of test_map_c_surfaces.py and test_map_ruby_surfaces.py: each language that
reuses an existing registry row carries its own surfaces file.

WHAT THIS FILE GUARDS, and why the absence of it is the expensive state.

`registry.kind_key` maps a model edge onto a registry row, and ANYTHING UNMATCHED RETURNS
"unknown" -- which is not in ALLOWED_KINDS, so `_structural_records` skips it. A Go import
edge with no route is therefore not an error, not a warning, and not a wrong row: it is
GONE from the served table, the connections block and the graph, with nothing saying so.

    THE FAILURE THIS PINS IS A SILENT DROP, NOT A WRONG ANSWER. A wrong row is visible to
    anyone reading the page; a dropped edge looks exactly like a repo that has no imports.

THE ROUTE THIS ENFORCES:
reuse the EXISTING `include/static` row under a `langmirror.GO_LANGS` gate, rather than
minting `include/import.go`. The row's sentence -- a literal path read from the source text,
resolved at compile time, never varying at runtime -- is exactly true of a Go import path
(`import "fmt"`, `import "github.com/x/y"`), and minting a row would grow EDGE_KINDS,
ALLOWED_KINDS and KIND_READER_LANGS for no gain in truthfulness.

WHY THE GATE IS A GATE, and not just `kind == "import"`. registry.py's own comment on the C
branch states it: "The src_lang gate is what keeps the reuse honest: without it, any
producer's edge spelled kind 'include' would inherit JSP's row by accident." The same is
true one kind over -- `import` is a word many producers spell, and this engine's
producer-portability contract means a foreign symbols.json may spell it for a language this
row's sentence is NOT true of.

GO ROUTES ON `kind == "import"`, WHERE C ROUTES ON `kind == "include"` AND RUBY ON
`kind == "require_relative"`. Each reuse language reaches include/static through its own
edge kind; only the DESTINATION is shared. So Go's clause sits inside the `import` block,
ahead of the `return "unknown"` that ends it -- the line Go would fall to without the clause.
"""
import pytest

from ambit_map import langmirror as langm
from ambit_map import registry as reg


# ===========================================================================
# THE ROUTING GATE. Pure -- no fixture, no scan; kind_key is a pure function
# of (plane, kind, src_lang), and the C precedent pins its own branch the
# same way (test_map_c_surfaces.py::test_a_c_include_edge_lands_on_the_
# static_include_row).
# ===========================================================================


def test_a_go_import_edge_lands_on_the_static_include_row():
    """kind_key's Go branch, asserted at the seam the real edges reach.

    revert the fix -- what goes red? Delete the `src_lang in GO_LANGS` clause from
    registry.kind_key's `import` block and the reverted code falls through to that block's
    own `return "unknown"` here, where this test expects "include/static":
    `kind_key("include","import","go") -> "unknown"`.
    """
    assert reg.kind_key("include", "import", "go") == "include/static"


def test_the_gate_is_a_gate_and_not_the_kind_alone():
    """THE NEGATIVE HALF, without which the clause could be `kind == "import"` with no
    src_lang test at all and this file would still be green.

    An unknown or absent producer language spelling kind "import" must NOT inherit the row:
    include/static's sentence is a claim about compile-time literal resolution, and it is
    not this engine's to make on behalf of a language it has never read.
    """
    assert reg.kind_key("include", "import", "") == "unknown"
    assert reg.kind_key("include", "import", "rs") == "unknown"


@pytest.mark.parametrize("lang,expected", [
    ("py", "include/import.py"),
    ("js", "include/import.js"),
    ("java", "include/import.java"),
])
def test_the_go_clause_does_not_move_another_languages_import_row(lang, expected):
    """THE ABSENCE HALF for the Go clause, on the C precedent's own model
    (test_map_c_surfaces.py::test_a_non_c_unit_page_still_counts_by_the_pre_c_rule_exactly).

    Go's clause lands INSIDE the `import` block, beside three languages that already route
    there. A clause added to a shared block is exactly where a routing change leaks, and the
    leak would be invisible from Go's own tests: every one of them would stay green while
    Python's imports quietly became static includes.

    Recomputing the pre-Go answer per language beats emptying GO_LANGS and re-comparing: a
    py edge's `src_lang in GO_LANGS` is False either way, so that shape can never fail
    whatever the Go clause does, while this one fails the moment the clause reaches a
    language it has no business on.
    """
    assert reg.kind_key("include", "import", lang) == expected


def test_the_other_reuse_languages_still_reach_the_row_by_their_own_kind():
    """The shared DESTINATION is not a shared ROUTE. C reaches include/static on kind
    "include", Ruby on "require_relative", Go on "import" -- three kinds, one row. If a
    future edit ever collapses them onto one kind, this reds and says which.
    """
    assert reg.kind_key("include", "include", "c") == "include/static"
    assert reg.kind_key("include", "require_relative", "rb") == "include/static"
    assert reg.kind_key("include", "import", "go") == "include/static"
    # ...and the kind still matters: Go's kind on C's language is not a route.
    assert reg.kind_key("include", "require_relative", "go") == "unknown"


def test_the_include_static_reader_row_and_the_calls_row_both_name_go():
    """Both reader rows name Go: the include/static row because the Go import lane reads
    includes, the calls row because the Go call lane reads calls -- two rows, two
    assertions, so a fix to one is never mistaken for a fix to both, on C's and Ruby's own
    precedent (test_map_c_surfaces.py::test_a_c_include_edge_lands_on_the_static_include_row,
    test_map_ruby_surfaces.py::test_the_include_static_reader_row_names_rb).

    revert the fix -- what goes red? Drop "go" from langmirror.KIND_READER_LANGS'
    include/static row and the first assertion reds; drop it from the calls row and the
    second assertion reds instead -- two different edits, two different assertions, so a
    fix to one can never be mistaken for a fix to both.
    """
    assert "go" in langm.KIND_READER_LANGS["include/static"]
    assert "go" in langm.KIND_READER_LANGS["calls"]


def test_GO_LANGS_exists_and_is_the_one_tag_grouping_its_siblings_are():
    """The constant's own pin: the behavioural pins above red if the CLAUSE goes, this one
    reds if the CONSTANT goes, and they are different edits.

    One tag, no reader-tolerance members: "go" is the only tag ambitgraph/langs.py's "go"
    LangSpec ever declares, the same shape as PY_LANGS/JAVA_LANGS/CPP_LANGS and unlike
    JS_LANGS (which carries foreign spellings under the producer-portability contract).
    """
    assert reg.GO_LANGS == ("go",)
