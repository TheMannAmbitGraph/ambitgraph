"""THE GO IMPORT LANE -- what go.mod licenses, what is held, and the three-way split.

The Go analogue of test_edges_c_includes.py and test_edges_ruby_includes.py.

THE LAW THIS LANE INHERITS, quoted from edges.py's own C branch:

    "ANGLE: never resolved, not even on an exact in-repo match. POSITION LICENSES DRAWING;
     NAME-MATCHING DOES NOT, and what an angle include reaches is decided by a toolchain
     search path this scan cannot see."

APPLIED TO GO, THAT LAW DECIDES EVERYTHING. A Go import is a PACKAGE PATH, resolved by the
module system -- GOROOT for the standard library, the module cache or vendor tree for
externals. Every one of those is the angle-include class: a toolchain path this scan cannot
see. On name-matching alone the Go import lane would draw NOTHING.

    EXCEPT FOR ONE CLASS, AND IT IS THE WHOLE LANE: an import whose prefix matches the
    module path declared in go.mod. That is not name-matching. `module example.test/golden`
    is a LITERAL STATEMENT IN THE REPO that this prefix means this directory, so the mapping
    is read from the source tree rather than guessed from a name.

    go.mod IS WHAT CONVERTS NAME-MATCHING INTO POSITION-LICENSING.

THE THREE-WAY SPLIT, and why the third state is not an error:
  RESOLVED                  prefix matches the declared module path -> an in-repo directory
  GO_IMPORT_EXTERNAL_HELD   module IS declared, this import is outside it (stdlib, external)
  GO_MODULE_UNDECLARED_HELD no module line at all -- nothing is position-licensed, so
                            EVERYTHING holds. A GOPATH-era repo, or a scan root below the
                            module root. Legitimate, and a reader must never be shown
                            "0 import edges" without being told the declaration was absent.

The two held reasons are deliberately DISTINCT: "we know the module and this import is
outside it" and "we do not know the module at all" are different facts about the scan's
own knowledge, and collapsing them would hide the second behind the first.

THE HONESTY COMPANION, on C's shape verbatim (edges.py's own comment on it):
    "always written beside the held count, 0 INCLUDED -- the sentence's honesty split needs
     the ZERO as much as it needs the number."
So every held import also asks whether it NAMES something in repo. That number is what tells
a reader whether the scan is refusing to GUESS or refusing to SEE.

SCOPE FENCES -- stated here because a reader must see the ceiling,
not discover it:
  (i)  ONLY the `module` directive is parsed. `require`, `exclude` and -- named explicitly --
       `replace` are NOT modeled. **`replace` is the one directive that COULD position-license
       a local path (`replace x => ./local/x`) and deliberately does not in this tier.** A Go
       repo using replace directives will show those imports as held; that is a stated
       ceiling, not a defect.
  (ii) go.mod is discovered at the SCAN ROOT only. A nested module's go.mod is not read, and
       a scan rooted below the module root finds none -- both land in the third state, which
       is one mechanism covering both absences.

THE HARNESS follows test_edges_c_includes.py: real text written to the test's own tmp_path and
read back off disk, through the real extractor -- never a hand-built row dict, never a
hand-blanked string.

GATED BY THE LANGUAGE'S INCLUDE LANE. extract_includes_for_file opens with

    lang = sym.lang_for_ext(ext)
    if lang not in _INCLUDE_LANGS:
        return []

and `_INCLUDE_LANGS` is DERIVED from each LangSpec's include_lane. So every end-to-end test
below depends on Go's LangSpec carrying include_lane=True: with it False, each one reads no
import row at all.
"""
from pathlib import Path

import pytest

from ambitgraph import edges, symbols as sym
from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory


def _write(root: Path, rel: str, text: str) -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")
    return p


def _rows(root: Path, uid: str, known: set, module_path: str = ""):
    """Real text off disk, through the real import extractor -- the same call
    build_edges_artifact makes per file, minus the cache."""
    raw = (root / uid).read_text(encoding="utf-8")
    coverage: dict = {}
    rows = edges.extract_includes_for_file(
        uid, Path(uid).suffix.lower(), raw, ".", known,
        coverage_out=coverage, go_module_path=module_path)
    return rows, coverage


# ===========================================================================
# THE MODULE DIRECTIVE READER -- lane-local, one function, not a framework.
# ===========================================================================


def test_the_module_directive_is_read_from_the_scan_roots_go_mod(tmp_path):
    """The one line this tier parses.

    revert the fix -- what goes red? Delete the module-line branch from the reader and it
    returns "" here, where this expects "example.test/golden" -- and every import in the
    resolved test below then lands in the third state instead of drawing an edge.
    """
    _write(tmp_path, "go.mod", "module example.test/golden\n\ngo 1.21\n")
    assert edges.read_go_module_path(tmp_path) == "example.test/golden"


@pytest.mark.parametrize("body,why", [
    ("", "empty file"),
    ("go 1.21\n", "no module line at all"),
    ("modulename example.test/x\n", "a directive that merely starts with 'module'"),
    ("module\n", "the keyword with no operand"),
    ("   \n\n\n", "whitespace only"),
])
def test_a_go_mod_this_tier_cannot_read_yields_no_module_and_never_raises(
        tmp_path, body, why):
    """The manifest read is a NEW INPUT CLASS, so its failure modes are pinned
    rather than assumed. Malformed, empty and absent all land in the SAME third state, and
    none of them may raise -- a scan must not die because a repo's manifest is odd.

    revert the fix -- what goes red? Replace the reader's guarded parse with a bare
    `line.split()[1]` and the 'module\\n' case raises IndexError here instead of returning "".
    """
    _write(tmp_path, "go.mod", body)
    assert edges.read_go_module_path(tmp_path) == "", why


def test_a_missing_go_mod_is_the_same_third_state_as_an_unreadable_one(tmp_path):
    """FENCE (ii): one mechanism for both absences -- no file, and a file this tier cannot
    read, are the same fact about the scan's own knowledge and must not be two code paths."""
    assert edges.read_go_module_path(tmp_path) == ""


def test_replace_directives_are_not_modeled_and_the_ceiling_is_stated(tmp_path):
    """FENCE (i), pinned rather than documented. `replace` is the ONE directive that could
    position-license a local path, and this tier deliberately does not read it.

    A reader must SEE that ceiling, not discover it: this test exists so that a future editor
    who teaches the reader `replace` must delete a pin that says, in words, that not reading
    it was a decision.
    """
    _write(tmp_path, "go.mod",
           "module example.test/golden\n\n"
           "replace example.test/other => ./vendored/other\n")
    assert edges.read_go_module_path(tmp_path) == "example.test/golden"
    # the replace target is NOT licensed by this tier -- an import of
    # example.test/other holds, even though ./vendored/other exists in repo.
    _write(tmp_path, "vendored/other/x.go", "package other\n")
    _write(tmp_path, "main.go",
           "package main\n\nimport \"example.test/other\"\n")
    rows, coverage = _rows(tmp_path, "main.go",
                           {"main.go", "vendored/other/x.go"},
                           module_path="example.test/golden")
    assert [r["resolved"] for r in rows] == [False]
    assert rows[0]["unresolved_reason"] == edges.GO_IMPORT_EXTERNAL_HELD


# ===========================================================================
# THE THREE-WAY SPLIT
# ===========================================================================


def test_a_same_module_import_resolves_to_its_in_repo_directory(tmp_path):
    """THE ONE CLASS POSITION LICENSES. The module line declares the prefix; stripping it
    yields a path this scan can see, so the edge is drawn.

    revert the fix -- what goes red? Drop the prefix test and treat every import as external
    and the reverted code returns resolved=False with GO_IMPORT_EXTERNAL_HELD here, where
    this expects a resolved edge to store/store.go -- and the Go import lane draws nothing at
    all, on any repo.
    """
    _write(tmp_path, "go.mod", "module example.test/golden\n")
    _write(tmp_path, "store/store.go", "package store\n")
    _write(tmp_path, "service.go",
           "package main\n\nimport (\n\t\"fmt\"\n\n"
           "\t\"example.test/golden/store\"\n)\n")
    rows, coverage = _rows(tmp_path, "service.go",
                           {"service.go", "store/store.go"},
                           module_path="example.test/golden")
    resolved = [r for r in rows if r["resolved"]]
    assert len(resolved) == 1
    assert resolved[0]["target_file"] == "store/store.go"
    assert resolved[0]["kind"] == "import"


def test_a_resolved_import_draws_one_row_per_file_in_the_licensed_package(tmp_path):
    """THE GRAIN, pinned rather than chosen-and-unpinned. go.mod licenses a
    prefix -> DIRECTORY mapping and a Go package IS that directory, so every
    non-test .go file in it is inside the license. Electing one representative
    would be name-matching wearing resolution's clothes: nothing in the repo
    says the import reaches THAT file rather than its sibling.

    THE FIXTURE ABOVE CANNOT TELL THE TWO POLICIES APART -- it writes one file
    into store/, so one-row-per-file and one-row-per-package both pass it. That
    is why this exists: a policy chosen by a fixture that under-determines it
    is the absent-test class.

    revert the fix -- what goes red? Emit a single row for the sorted-first
    file and the count here drops to one.

    NON-RECURSION is pinned in the same breath: store/deep/ is a DIFFERENT
    package with its own import path, and recursing into it would draw an edge
    the language does not have.
    """
    _write(tmp_path, "go.mod", "module example.test/golden\n")
    _write(tmp_path, "store/store.go", "package store\n")
    _write(tmp_path, "store/query.go", "package store\n")
    _write(tmp_path, "store/deep/deep.go", "package deep\n")
    _write(tmp_path, "service.go",
           "package main\n\nimport \"example.test/golden/store\"\n")
    rows, _ = _rows(tmp_path, "service.go",
                    {"service.go", "store/store.go", "store/query.go",
                     "store/deep/deep.go"},
                    module_path="example.test/golden")
    assert sorted(r["target_file"] for r in rows if r["resolved"]) == [
        "store/query.go", "store/store.go"]


def test_a_packages_test_files_are_not_reachable_by_an_import(tmp_path):
    """Go's own rule, not a preference: a `_test.go` file compiles only into
    its own package's test binary, so an import of the package structurally
    cannot reach it. Including them would over-draw edges the language itself
    says do not exist.

    revert the fix -- what goes red? Drop the `_test.go` filter from
    _go_package_files and a second row appears here for store/store_test.go.
    """
    _write(tmp_path, "go.mod", "module example.test/golden\n")
    _write(tmp_path, "store/store.go", "package store\n")
    _write(tmp_path, "store/store_test.go", "package store\n")
    _write(tmp_path, "service.go",
           "package main\n\nimport \"example.test/golden/store\"\n")
    rows, _ = _rows(tmp_path, "service.go",
                    {"service.go", "store/store.go", "store/store_test.go"},
                    module_path="example.test/golden")
    assert [r["target_file"] for r in rows if r["resolved"]] == [
        "store/store.go"]


def test_an_in_module_import_reaching_no_visible_file_holds_under_its_own_reason(
        tmp_path):
    """THE FOURTH STATE, beyond the three-way split above. An import whose
    prefix DOES match the declared module,
    whose licensed directory holds no non-test .go file this scan can see --
    here because the package carries only a test file.

    Calling that "external" would be false about a path the manifest itself
    licensed; leaving it uncounted would make it this lane's one silent state.
    So it is counted, under its own reason, and NOT under the external one.
    """
    _write(tmp_path, "go.mod", "module example.test/golden\n")
    _write(tmp_path, "store/store_test.go", "package store\n")
    _write(tmp_path, "service.go",
           "package main\n\nimport \"example.test/golden/store\"\n")
    rows, coverage = _rows(tmp_path, "service.go",
                           {"service.go", "store/store_test.go"},
                           module_path="example.test/golden")
    assert [r["resolved"] for r in rows] == [False]
    assert rows[0]["unresolved_reason"] == edges.GO_IMPORT_INMODULE_ABSENT
    assert coverage[edges.GO_IMPORT_INMODULE_ABSENT] == 1
    assert coverage.get(edges.GO_IMPORT_EXTERNAL_HELD, 0) == 0


def test_a_stdlib_import_is_held_with_the_external_reason(tmp_path):
    """`"fmt"` carries no declared prefix, so what it reaches is decided by GOROOT -- a
    toolchain path this scan cannot see. Held, counted, never guessed."""
    _write(tmp_path, "go.mod", "module example.test/golden\n")
    _write(tmp_path, "service.go", "package main\n\nimport \"fmt\"\n")
    rows, coverage = _rows(tmp_path, "service.go", {"service.go"},
                           module_path="example.test/golden")
    assert [r["resolved"] for r in rows] == [False]
    assert rows[0]["unresolved_reason"] == edges.GO_IMPORT_EXTERNAL_HELD
    assert coverage[edges.GO_IMPORT_EXTERNAL_HELD] == 1


def test_with_no_module_declared_every_import_holds_under_the_third_reason(tmp_path):
    """THE THIRD STATE, and the reason it is DISTINCT from the external one. Here the scan
    does not know the module at all, so it cannot even say an import is outside it.

    revert the fix -- what goes red? Collapse the two reasons into one and this reds on the
    reason string, where a reader would otherwise be shown "held: external" for a repo whose
    module the scan never read -- a claim about the import, made from the scan's ignorance
    about its own input.
    """
    _write(tmp_path, "store/store.go", "package store\n")
    _write(tmp_path, "service.go",
           "package main\n\nimport \"example.test/golden/store\"\n")
    rows, coverage = _rows(tmp_path, "service.go",
                           {"service.go", "store/store.go"}, module_path="")
    assert [r["resolved"] for r in rows] == [False]
    assert rows[0]["unresolved_reason"] == edges.GO_MODULE_UNDECLARED_HELD
    assert coverage[edges.GO_MODULE_UNDECLARED_HELD] == 1
    # and it is NOT counted as external -- the two facts stay separate
    assert coverage.get(edges.GO_IMPORT_EXTERNAL_HELD, 0) == 0


def test_an_import_shaped_line_inside_a_raw_string_draws_no_import_row(tmp_path):
    """A code template held in a backtick string may spell an import block; it imports
    nothing, so it draws no row. The file's real import above it still draws its row."""
    _write(tmp_path, "lib/lib.go", "package lib\n\nfunc Helper() int {\n\treturn 1\n}\n")
    _write(tmp_path, "other/other.go", "package other\n")
    _write(tmp_path, "main.go",
           'package main\n\nimport "example.test/golden/other"\n\n'
           "const tmpl = `\nimport (\n\t\"example.test/golden/lib\"\n)\n`\n")
    known = {"lib/lib.go", "other/other.go", "main.go"}
    rows, _ = _rows(tmp_path, "main.go", known, "example.test/golden")
    assert [(row["target_file"], row["resolved"]) for row in rows] == [
        ("other/other.go", True)]


def test_a_spec_sharing_its_line_with_the_blocks_close_draws_its_row(tmp_path):
    """`"example.test/golden/lib")` ends the block on the spec's own line; the spec is
    still an import and draws its row beside the held standard-library import."""
    _write(tmp_path, "lib/lib.go", "package lib\n")
    _write(tmp_path, "main.go",
           'package main\n\nimport (\n\t"fmt"\n\t"example.test/golden/lib")\n')
    known = {"lib/lib.go", "main.go"}
    rows, _ = _rows(tmp_path, "main.go", known, "example.test/golden")
    assert [(row["target_file"], row["resolved"]) for row in rows] == [
        ("fmt", False), ("lib/lib.go", True)]


# ===========================================================================
# THE HONESTY COMPANION -- C's shape verbatim, zero included
# ===========================================================================


def test_the_naming_in_repo_companion_is_written_beside_every_held_count(tmp_path):
    """edges.py's own words on the C pair: "always written beside the held count, 0 INCLUDED
    -- the sentence's honesty split needs the ZERO as much as it needs the number."

    A held import that names nothing in repo means the scan is refusing to GUESS. A held
    import that DOES name something in repo means it is refusing to SEE -- and only the
    second is a reader's cue that the ceiling cost them an edge. The zero is what
    distinguishes them.
    """
    _write(tmp_path, "go.mod", "module example.test/golden\n")
    _write(tmp_path, "service.go", "package main\n\nimport \"fmt\"\n")
    rows, coverage = _rows(tmp_path, "service.go", {"service.go"},
                           module_path="example.test/golden")
    assert coverage[edges.GO_IMPORT_EXTERNAL_HELD] == 1
    assert edges.GO_IMPORT_NAMING_IN_REPO in coverage, (
        "the companion must be written even when it is zero")
    assert coverage[edges.GO_IMPORT_NAMING_IN_REPO] == 0


def test_a_held_import_that_names_an_in_repo_path_is_counted_as_such(tmp_path):
    """The non-zero half of the same split. `example.test/other/thing` is outside the
    declared module, so it holds -- but it NAMES a directory this scan can see, and the
    reader is owed that number."""
    _write(tmp_path, "go.mod", "module example.test/golden\n")
    _write(tmp_path, "other/thing/x.go", "package thing\n")
    _write(tmp_path, "service.go",
           "package main\n\nimport \"example.test/other/thing\"\n")
    rows, coverage = _rows(tmp_path, "service.go",
                           {"service.go", "other/thing/x.go"},
                           module_path="example.test/golden")
    assert [r["resolved"] for r in rows] == [False]
    assert coverage[edges.GO_IMPORT_EXTERNAL_HELD] == 1
    assert coverage[edges.GO_IMPORT_NAMING_IN_REPO] == 1


# ===========================================================================
# END TO END -- GATED ON include_lane
# ===========================================================================


def test_the_lane_is_gated_on_the_langspec_and_the_flip_is_what_opens_it(tmp_path):
    """THE GATE'S OWN PIN -- Go's LangSpec setting include_lane=True.
    extract_includes_for_file returns [] for any language absent from _INCLUDE_LANGS, and
    _INCLUDE_LANGS is DERIVED from include_lane. So this test is the mechanical statement of
    the gate: it is RED while include_lane is False and green only while it is True.

    revert the fix -- what goes red? Set include_lane=False on Go's LangSpec and every row
    below vanishes; the extractor returns [] before reading a byte of the file.
    """
    assert "go" in edges._INCLUDE_LANGS
    _write(tmp_path, "go.mod", "module example.test/golden\n")
    _write(tmp_path, "store/store.go", "package store\n")
    _write(tmp_path, "service.go",
           "package main\n\nimport \"example.test/golden/store\"\n")
    rows, _ = _rows(tmp_path, "service.go",
                    {"service.go", "store/store.go"},
                    module_path="example.test/golden")
    assert rows, "the lane returned nothing -- include_lane is still False"


def test_a_go_import_edge_survives_the_whole_pipeline_to_the_artifact(tmp_path):
    """The backstop at the artifact seam: a real Go repo scanned through
    build_inventory -> build_symbols_artifact -> build_edges_artifact, with the import edge
    present at the end. The lane-level tests above cannot see a later stage that drops an
    edge the lane returned; this one can."""
    _write(tmp_path, "go.mod", "module example.test/golden\n")
    _write(tmp_path, "store/store.go", "package store\n\nfunc Get() {}\n")
    _write(tmp_path, "service.go",
           "package main\n\nimport (\n\t\"fmt\"\n\n"
           "\t\"example.test/golden/store\"\n)\n\nfunc main() { fmt.Println() }\n")
    cfg = ScanConfig()
    inv = build_inventory(tmp_path, cfg)
    sym_art = sym.build_symbols_artifact(tmp_path, inv["manifest"], cfg)
    art = edges.build_edges_artifact(tmp_path, sym_art, cfg)
    # THE ARTIFACT'S OWN CONTRACT, read from the producer rather than inferred from the
    # module's name: build_edges_artifact has ONE return and no "edges" key --
    # include/import rows live under "includes", each shaped
    # {"src_file", "target_file", "kind", "line", "resolved"}. Indexed HARD, not with
    # .get(): "includes" is unconditional, so a KeyError here would be a TRUE report of a
    # shape change -- padding it with a default would turn this instrument's red into the
    # plausible-but-false sentence below, surviving green.
    drawn = [e for e in art["includes"]
             if e.get("src_file") == "service.go" and e.get("kind") == "import"]
    assert drawn, "no Go import edge reached the edges artifact"
    assert any(e.get("target_file") == "store/store.go" for e in drawn)


def test_the_held_counters_reach_the_published_artifact_coverage(tmp_path):
    """THE PUBLICATION SEAM.

    COUNTING AND PUBLISHING ARE TWO FACTS. The lane writes its counters into the
    coverage dict handed to extract_includes_for_file, and every other counter test
    in this file reads that same dict straight back -- so all of them pass while a
    reader of a real scan sees nothing at all, because build_edges_artifact copies
    counters into the artifact through a HAND-WRITTEN PER-TOKEN BLOCK that each
    lane must remember to join. Per-run-ness is definitional here; publication is
    not.

    revert the fix -- what goes red? Delete the Go arm from that copy block and
    art["coverage"] loses every go_* key here, while every direct-dict assertion
    above stays green. That asymmetry is the whole reason this test exists.

    THE PRESENCE ASSERTION IS THE POINT, NOT THE VALUE. Absent and zero are
    indistinguishable to `coverage.get(k, 0)`, so a held count that is never
    published silently satisfies every "== 0" ever written about it -- including a
    preregistered zero written specifically to catch this.
    """
    _write(tmp_path, "go.mod", "module example.test/golden\n")
    _write(tmp_path, "store/store.go", "package store\n\nfunc Get() {}\n")
    _write(tmp_path, "service.go",
           "package main\n\nimport (\n\t\"fmt\"\n\n"
           "\t\"example.test/golden/store\"\n)\n\nfunc main() { fmt.Println() }\n")
    cfg = ScanConfig()
    inv = build_inventory(tmp_path, cfg)
    sym_art = sym.build_symbols_artifact(tmp_path, inv["manifest"], cfg)
    coverage = edges.build_edges_artifact(tmp_path, sym_art, cfg)["coverage"]
    assert edges.GO_IMPORT_EXTERNAL_HELD in coverage, (
        "the held count never reached the artifact -- counted, and published to "
        "nobody")
    assert coverage[edges.GO_IMPORT_EXTERNAL_HELD] == 1
    # ...and its honesty companion rides along EVEN AT ZERO, exactly as C's and
    # Ruby's do, so a reader of the held count alone can tell "none of these name
    # anything in this repo" from "the count simply was not published".
    assert edges.GO_IMPORT_NAMING_IN_REPO in coverage, (
        "the companion must publish beside the held count, zero included")
    assert coverage[edges.GO_IMPORT_NAMING_IN_REPO] == 0
