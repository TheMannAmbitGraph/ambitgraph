"""The Java import grammar
+ its own per-file-derived-root resolver -- every ladder tier (the
importer's own root, direct; cross-root HELD, never drawn; plain
unresolved) and every machine token (wildcard_import, importer_root_
underivable, cross_root_import_held) pinned through the real pipeline
(build_inventory -> symbols.build_symbols_artifact ->
edges.build_edges_artifact), never a hand-built row.

Revert, every test below that asserts a row exists: with ambitgraph/langs.py's java
LangSpec set to include_lane=False, extract_includes_for_file's own gate
(`if lang not in _INCLUDE_LANGS: return []`) returns an empty list for
every .java file before a single java-specific line runs --
art["includes"] then holds zero java rows at all, so every assertion
below (a specific row existing with a specific
target_file/resolved/unresolved_reason) fails red, uniformly, whichever
one piece reverts (the langs.py flag alone, or the grammar/resolver
alone, or both together) -- see test_java_include_lane_is_gated_on_
langs_include_lane_true at the bottom, which pins that shared mechanism
directly.

Fixtures: tests/fixtures/java_imports/ (authored for these tests, never
copied from a real repository). Two derived roots (src/main/java,
src/test/java) set up the cross-root HELD case; a flat-layout file
(com/flat/FlatClass.java, no src/main/java-style prefix) proves the
legitimately-derived empty root ''; Loose.java (no `package` statement,
at the fixture root) is the default-package case.
"""
import shutil
from pathlib import Path

import pytest

from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory
from ambitgraph import edges, symbols

FIX = Path(__file__).parent / "fixtures" / "java_imports"

MAIN = "src/main/java/com/example/app/Main.java"
HELPER = "src/main/java/com/example/app/Helper.java"
OUTER = "src/main/java/com/example/util/Outer.java"
MAIN_TEST = "src/test/java/com/example/app/MainTest.java"
FLAT_CLASS = "com/flat/FlatClass.java"
FLAT_UTIL = "com/flat/util/FlatUtil.java"
LOOSE = "Loose.java"


def _by(rows, **kv):
    for r in rows:
        if all(r.get(k) == v for k, v in kv.items()):
            return r
    return None


@pytest.fixture(scope="module")
def art(tmp_path_factory):
    root = tmp_path_factory.mktemp("java_imports_repo")
    shutil.copytree(FIX, root, dirs_exist_ok=True)
    cfg = ScanConfig()
    inv = build_inventory(root, cfg)
    sym_artifact = symbols.build_symbols_artifact(root, inv["manifest"], cfg)
    return edges.build_edges_artifact(root, sym_artifact, cfg)


@pytest.fixture(scope="module")
def includes(art):
    return art["includes"]


# ===========================================================================
# Tier (i): the importer's OWN derived root, direct -- no prefix search,
# no '' filter hazard.
# ===========================================================================

def test_own_root_plain_import_resolves_directly(includes):
    """Main.java's own root ("src/main/java", derived from its `package
    com.example.app;` + its own directory) resolves `import com.example.
    util.Outer;` on the first try, no stripping needed."""
    row = _by(includes, src_file=MAIN, line=3)
    assert row is not None
    assert row["resolved"] is True
    assert row["target_file"] == OUTER
    assert row["kind"] == "import"
    assert "unresolved_reason" not in row


def test_flat_layout_derives_the_empty_root_and_it_is_usable(includes):
    """A file directly
    under its own package (no src/main/java-style prefix) derives the
    LEGITIMATE empty root '' -- a "never implicit ''" reading would
    zero this exact case. Revert _java_own_root's `uid_dir ==
    pkg_path` branch (the flat-layout case removed, only the non-empty
    prefix branch kept): FlatClass's own root becomes undrivable and
    this row flips to unresolved_reason=="importer_root_underivable"
    instead of resolving -- genuinely red."""
    row = _by(includes, src_file=FLAT_CLASS, line=3)
    assert row is not None
    assert row["resolved"] is True
    assert row["target_file"] == FLAT_UTIL
    assert "unresolved_reason" not in row


# ===========================================================================
# Nested-class imports: progressive suffix-stripping, position evidence,
# never a case-convention guess.
# ===========================================================================

def test_nested_class_import_resolves_by_progressive_suffix_stripping(includes):
    """`import com.example.util.Outer.Inner;` -- Inner is a nested class
    with no file of its own; the FULL path fails (no Outer/Inner.java on
    disk), one segment stripped finds Outer.java. Revert: remove the
    retry loop in _java_root_hit (try the full dotted path only, no
    stripping) -- "Outer/Inner.java" exists nowhere, so this row falls
    to plain unresolved instead -- `row["resolved"] is True` fails,
    genuinely red."""
    row = _by(includes, src_file=MAIN, line=4)
    assert row is not None
    assert row["resolved"] is True
    assert row["target_file"] == OUTER


# ===========================================================================
# import static: the member is dropped, the target is the CLASS -- via
# the SAME stripping mechanism, no separate member-dropping step coded.
# ===========================================================================

def test_import_static_drops_the_member_targets_the_class(includes):
    """`import static com.example.app.Helper.CONSTANT;` -- CONSTANT is a
    field, not a file; the same progressive suffix-stripping that
    resolves a nested-class import drops the trailing member here too,
    landing on Helper.java. Revert: remove the retry loop in
    _java_root_hit (try the full dotted path only) -- the full candidate
    "Helper/CONSTANT.java" exists nowhere, so this row falls to plain
    unresolved -- `row["resolved"] is True` fails, genuinely red."""
    row = _by(includes, src_file=MAIN, line=5)
    assert row is not None
    assert row["resolved"] is True
    assert row["target_file"] == HELPER
    assert "unresolved_reason" not in row


def test_static_wildcard_targets_the_class_never_unresolved(includes):
    """`import static com.example.app.Helper.*;` -- the misclassification
    hazard the grammar's classification order exists to kill: checking
    "is this a wildcard" BEFORE checking "is this static" would misfile
    a static-wildcard exactly like the always-unresolved plain-wildcard
    case below. Revert the java arm's classification order (branch on
    `is_wildcard` alone, dropping the `and not is_static` guard): this
    row flips to resolved=False with unresolved_reason==
    "wildcard_import" instead of resolving to Helper -- genuinely red."""
    row = _by(includes, src_file=MAIN, line=6)
    assert row is not None
    assert row["resolved"] is True
    assert row["target_file"] == HELPER
    assert "unresolved_reason" not in row


# ===========================================================================
# Plain wildcard: names a PACKAGE, never a class -- always unresolved,
# never even entering the resolver.
# ===========================================================================

def test_plain_wildcard_is_always_unresolved_wildcard_import_token(includes):
    """`import com.example.other.*;` names a whole PACKAGE, never a
    single class -- no file could ever be "the" target. Revert: drop the
    `is_wildcard and not is_static` branch entirely (fall through to the
    resolver like any plain import) -- this row would then try to
    resolve "com.example.other" as a class path (nothing on disk matches
    it, under any root) and land on PLAIN unresolved with NO reason key
    at all, not this specific token -- `row["unresolved_reason"] ==
    "wildcard_import"` fails, genuinely red."""
    row = _by(includes, src_file=MAIN, line=7)
    assert row is not None
    assert row["resolved"] is False
    assert row["unresolved_reason"] == "wildcard_import"
    assert row["target_file"] == "com.example.other.*"


def test_wildcard_import_tolerates_whitespace_before_the_star():
    """`import com.foo. *;` (whitespace between the dot
    and the star) is legal JLS grammar -- Java permits whitespace around
    any dot in an import statement. Revert edges._JAVA_IMPORT's wildcard
    group back to the literal `\\.\\*` and this goes red: `path` stops at
    "com.foo" (the space is not a valid identifier character), then
    `\\s*;` fails to match at the literal "." immediately following it --
    the WHOLE statement fails to match _JAVA_IMPORT at all, not
    misclassified but INVISIBLE, no row of any kind emitted for a legal
    import."""
    m = edges._JAVA_IMPORT.search("import com.foo. *;\n")
    assert m is not None
    assert m.group("path") == "com.foo"
    assert m.group("wildcard") is not None


def _spaced_rows(body):
    """One real extract_includes_for_file call over a two-file layout
    where `com.x.util.B` resolves at the importer's own root -- the
    production path for the whitespace-tolerance pins below (real java
    text through the real extractor, never a hand-built row)."""
    uid = "src/main/java/com/x/A.java"
    known = {uid, "src/main/java/com/x/util/B.java"}
    text = "package com.x;\n" + body + "public class A {}\n"
    return edges.extract_includes_for_file(
        uid, ".java", text, ".", known,
        java_package="com.x", java_roots=("src/main/java",))


def test_whitespace_around_every_import_dot_matches_and_normalizes():
    """Java permits whitespace around EVERY dot of an import statement,
    not only the wildcard's own -- `import com.foo .*;`,
    `import com . x . util . B;` and `import static com.x.util .B;` are
    all legal, and none may fail _JAVA_IMPORT entirely: that would be no
    row of any kind, an invisible legal import. Each shape must behave
    EXACTLY like its whitespace-free form (same resolution, same
    quarantine token), and every captured spec is normalized before
    resolution/rendering -- a rendered wildcard target reads
    `com.foo.*`, never `com.foo. *`. The separators are `\\s*`, which
    spans NEWLINES too -- correct JLS grammar (an import statement may
    break across physical lines at any dot) -- so the newline-spanning
    form below must resolve like its one-line twin, with the row's
    `line` attributed to the statement's FIRST line (the `import`
    keyword's own), never its last.

    REVERT (either half): narrow the path separators back to the literal
    `\\.` and the interior-dot/static/newline-spanning rows below vanish
    (no row at all);
    drop the `re.sub(r"\\s+", "", ...)` normalization in the java arm and
    the rendered wildcard target keeps its interior whitespace -- red
    either way."""
    spaced_star = _spaced_rows("import com.foo .*;\n")
    assert [(r["target_file"], r["resolved"], r.get("unresolved_reason"))
            for r in spaced_star] == [("com.foo.*", False, "wildcard_import")]

    dot_star_space = _spaced_rows("import com.foo. *;\n")
    assert [r["target_file"] for r in dot_star_space] == ["com.foo.*"]

    interior = _spaced_rows("import com . x . util . B;\n")
    assert [(r["target_file"], r["resolved"]) for r in interior] == [
        ("src/main/java/com/x/util/B.java", True)]

    static_spaced = _spaced_rows("import static com.x.util .B;\n")
    assert [(r["target_file"], r["resolved"]) for r in static_spaced] == [
        ("src/main/java/com/x/util/B.java", True)]

    # the statement opens on line 2 of the file (`package com.x;` is
    # line 1) and continues onto line 3 -- resolved like the one-line
    # form, attributed to the `import` line.
    newline_spanning = _spaced_rows("import com.x\n    .util.B;\n")
    assert [(r["target_file"], r["resolved"], r["line"])
            for r in newline_spanning] == [
        ("src/main/java/com/x/util/B.java", True, 2)]

    control = _spaced_rows("import com.x.util.B;\n")
    assert [(r["target_file"], r["resolved"]) for r in control] == [
        ("src/main/java/com/x/util/B.java", True)]


# ===========================================================================
# Tier (ii): HELD, never drawn -- src/test/java importing a class whose
# real home is src/main/java (a DIFFERENT root than the importer's own).
# ===========================================================================

def test_cross_root_import_is_held_never_drawn(includes):
    """MainTest.java's own root is "src/test/java" (its package position
    sits under src/test/java, not src/main/java); `import com.example.
    app.Helper;` resolves under the OTHER root "src/main/java" (Helper's
    real home) but NOT under MainTest's own root -- HELD, never drawn,
    the SAME ladder-of-proof law Python's own ladder already applies
    ("uniqueness is not evidence, only position is"). Revert: remove the
    `for root in java_roots` loop in _resolve_java_import (tier ii
    dropped) -- this row falls straight to plain unresolved with NO
    reason key at all -- `row["unresolved_reason"] ==
    "cross_root_import_held"` fails, genuinely red."""
    row = _by(includes, src_file=MAIN_TEST, line=3)
    assert row is not None
    assert row["resolved"] is False
    assert row["unresolved_reason"] == "cross_root_import_held"
    assert row["target_file"] == "com.example.app.Helper"


def test_java_import_cross_root_held_is_its_own_coverage_counter(art):
    """Java's held tier increments "java_import_cross_root_held",
    its OWN name -- NEVER the pre-existing "python_import_cross_root_
    held" key, whose value stays golden-pinned elsewhere and must never
    move because of a java-only fixture. Revert: fold java's held count
    into the python-named key instead of giving it its own -- either the
    java key reads 0 (folded away) or the python key reads nonzero on
    this python-free scan (folded in) -- genuinely red either way the
    fold happens."""
    assert art["coverage"]["java_import_cross_root_held"] == 1
    assert art["coverage"]["python_import_cross_root_held"] == 0


# ===========================================================================
# Tier (iii): neither tier settles it -- plain unresolved, no reason at
# all, indistinguishable from an ordinary external/unrecognized import.
# ===========================================================================

def test_plain_unresolved_import_carries_no_reason_key(includes):
    """`import com.example.app.NoSuchClass;` -- the importer's own root
    tried (every suffix-stripped candidate fails), every OTHER root
    tried (same) -- nothing exists anywhere in this scan. No machine
    token at all, the same as `java.util.List` or any other never-read
    target. Revert: append a reason unconditionally on any resolver
    failure (folding this tier into the held tier's own reporting) --
    `"unresolved_reason" not in row` fails, genuinely red."""
    row = _by(includes, src_file=MAIN, line=8)
    assert row is not None
    assert row["resolved"] is False
    assert row["target_file"] == "com.example.app.NoSuchClass"
    assert "unresolved_reason" not in row


# ===========================================================================
# The default package: no derivable root at all -- every import in the
# file is unresolved with "importer_root_underivable", neither
# resolution tier even attempted.
# ===========================================================================

def test_default_package_file_derives_no_root_every_import_underivable(includes):
    """Loose.java has no `package` statement (Java's own default/unnamed
    package) -- the additive file-row shape means the "package"
    key is ENTIRELY ABSENT from its file row, read here via
    `f.get("package", "")` at the java arm's own call site in
    build_edges_artifact. Revert: drop the `own_root is None`
    short-circuit in the java arm so a default-package file's imports
    fall through to the resolver anyway -- `None` is falsy the same way
    `""` is, so `_java_root_hit` would silently treat the undrivable
    root as if it were the legitimate flat root '' instead of refusing
    outright; this specific import would then land on the HELD tier
    (Helper.java exists under the OTHER root "src/main/java") instead of
    reporting the stated token -- `row["unresolved_reason"] ==
    "importer_root_underivable"` fails (it would read
    "cross_root_import_held" instead), genuinely red."""
    row = _by(includes, src_file=LOOSE, line=1)
    assert row is not None
    assert row["resolved"] is False
    assert row["unresolved_reason"] == "importer_root_underivable"
    assert row["target_file"] == "com.example.app.Helper"


# ===========================================================================
# The mismatched-package branch of _java_own_root: a
# file whose directory does not end with its own
# package path derives NO root at all -- distinct from the default-
# package case above (`not package`, the top of _java_own_root); this is
# the FALL-THROUGH `return None` at the bottom. Both shipped disclosures
# promise this half explicitly (registry.py: "this file's own package
# root could not be derived"; model.py: "a default-package file, OR one
# whose directory does not match its `package` declaration's suffix").
# ===========================================================================

MISFILED = "src/main/java/com/example/app/Misfiled.java"


def test_mismatched_package_file_derives_no_root_every_import_underivable(includes):
    """Misfiled.java sits at src/main/java/com/example/app/Misfiled.java
    but declares `package com.other.place;` -- its directory's trailing
    segments ("com/example/app") do not equal its package path
    ("com/other/place") and do not even END with it, the mismatch branch
    `_java_own_root`'s own final `return None` covers.

    Revert that `return None` to `return uid_dir` (or to `""`):
    `own_root` becomes a FABRICATED root (a directory this file's own
    package declaration never actually claims), the `own_root is None`
    short-circuit no longer fires, and `import com.example.app.Helper;`
    is tried against the resolver instead -- it misses at the fabricated
    root (no file sits under "<uid_dir>/com/example/app/Helper.java" or
    "com/example/app/Helper.java"), then hits the real java_roots ladder,
    where "src/main/java" genuinely holds Helper.java. The outcome
    CHANGES either way: unresolved_reason flips from
    "importer_root_underivable" to "cross_root_import_held" -- genuinely
    red, not merely a different label for the same fact."""
    row = _by(includes, src_file=MISFILED, line=3)
    assert row is not None
    assert row["resolved"] is False
    assert row["unresolved_reason"] == "importer_root_underivable"
    assert row["target_file"] == "com.example.app.Helper"


# ===========================================================================
# The text-block import class: the comments-only
# blanking view PRESERVES text-block content verbatim by design
# (blank_comments_only's whole contract is "blank comment spans only,
# never string/text-block payload") -- so a line that only LOOKS like an
# import statement, sitting inside a text block's interior, would be
# readable by an import scan on that view. So the java arm reads the
# string-content-DESTROYING view (blank_for_ext) instead -- an import
# statement can never legally contain a string literal, so nothing a
# real import needs lives on the preserving view, while everything a
# fake one needs lives exactly there. The header-derived region bound
# ([0, first type-declaration header)) stays as a cheap second belt.
# Every fixture below carries a resolvable decoy: com/example/Evil.java
# genuinely exists in this tree (own root ''), so a leak would not just
# be unresolved -- it would RESOLVE and be drawn as a measured edge no
# import statement ever created.
# ===========================================================================

TEXTBLOCK_IMPORT = "com/example/textblock/TextBlockImport.java"
EVIL = "com/example/Evil.java"


def test_text_block_import_after_class_header_emits_no_include_row(includes):
    """TextBlockImport.java's field initializer is a JLS text block whose
    interior contains `import com.example.Evil;` (and even a full class
    header for "Evil") -- generated-source/doc-fixture-shaped content,
    never a live import statement, sitting AFTER the file's own class
    header (`public class TextBlockImport {`). This shape is covered by
    BOTH belts (the destroyed view blanks the payload; the header bound
    also ends the region before it), so it stays green under either belt
    alone -- the view-specific pins are the sibling tests below whose
    header shapes the bound regex cannot see (AnnoDoc, Svc, Notes,
    Schema, package-info). StrictCalc's `public strictfp class` header
    IS bound-visible, so its pin is view-independent exactly like this
    one -- see its own docstring for what actually reddens it.

    Revert BOTH belts (scan the comments-only view AND drop the region
    bound) and a resolved row with src_file==TEXTBLOCK_IMPORT and
    target_file==EVIL reappears -- genuinely red."""
    rows = [r for r in includes if r["src_file"] == TEXTBLOCK_IMPORT]
    assert rows == []


ANNO_DOC = "com/example/gen/AnnoDoc.java"
SVC = "com/example/gen/Svc.java"
STRICT_CALC = "com/example/gen/StrictCalc.java"
NOTES = "com/example/gen/Notes.java"
SCHEMA = "com/example/gen/Schema.java"
PACKAGE_INFO = "com/example/quote/package-info.java"
REAL = "com/example/Real.java"


def _no_evil(includes, src):
    rows = [r for r in includes if r["src_file"] == src]
    assert all(r["target_file"] != EVIL for r in rows), rows
    return rows


def test_annotation_type_file_text_block_import_emits_no_row(includes):
    """AnnoDoc.java is `public @interface AnnoDoc {` -- a header shape
    _JAVA_CLASS_DECL cannot match (the kind keyword is preceded by `@`),
    so the region bound falls open to the whole file and only the
    destroyed view stands between the text-block payload and a resolved
    Evil edge.

    REVERT: scan the java arm off the comments-only view again (put
    `blanked` back in place of the destroyed view) and a resolved row
    targeting Evil.java reappears for this file -- genuinely red."""
    assert _no_evil(includes, ANNO_DOC) == []


def test_same_line_annotated_header_text_block_import_emits_no_row(includes):
    """Svc.java's header is `@Service public class Svc {` -- annotation
    and header on ONE line, a shape _JAVA_CLASS_DECL's line-start
    modifier alternation cannot match, so the bound falls open exactly
    as in the @interface case above.

    REVERT: same as the @interface pin -- the comments-only view brings
    the resolved Evil row back."""
    assert _no_evil(includes, SVC) == []


def test_strictfp_class_text_block_import_emits_no_row(includes):
    """StrictCalc.java's header is `public strictfp class StrictCalc {`.
    `strictfp` is a legal JLS class modifier; without it in
    _JAVA_CLASS_MODIFIERS this header matches nothing, the bound falls
    open, and the text-block payload mints a resolved Evil edge. With
    `strictfp` in the modifier alternation the header is BOUND-VISIBLE:
    both belts cover this file, which is exactly why a view-only
    revert leaves this pin green (the bound still ends the region before
    the text block) -- its sibling pins above carry the view-specific
    redness.

    REVERT: this reds only when BOTH belts drop -- scan the
    comments-only view again AND remove `strictfp` from symbols.py's
    _JAVA_CLASS_MODIFIERS -- and the resolved Evil row returns. The
    strictfp grammar itself is guarded on the symbols side by
    tests/test_symbols_java_d2_closures.py::
    test_strictfp_class_emits_its_symbol_and_walks_its_span, which reds
    on the modifier's removal alone."""
    assert _no_evil(includes, STRICT_CALC) == []


def test_no_type_declaration_file_text_block_import_emits_no_row(includes):
    """Notes.java carries no type declaration at all -- the bound's
    no-header arm is `len(blanked)` (the whole file), so the destroyed
    view is the only protection. The fixture is DELIBERATELY not
    compilable Java: a bare field at file scope with no enclosing type,
    the shape of generated output or a scratch/notes file -- exactly
    the kind of tree noise a text scanner meets and javac never would,
    kept type-less on purpose so the no-header arm stays exercised.

    REVERT: scan the comments-only view again and the resolved Evil row
    returns."""
    assert _no_evil(includes, NOTES) == []


def test_text_block_before_the_header_emits_no_row(includes):
    """Schema.java carries the text block INSIDE a class-level annotation
    argument, BEFORE the class header -- inside the region the bound
    keeps, so the bound never helps here and only the destroyed view
    blanks the payload.

    REVERT: scan the comments-only view again and the resolved Evil row
    returns."""
    assert _no_evil(includes, SCHEMA) == []


def test_fake_header_inside_a_string_does_not_drop_a_real_import(includes):
    """The MIRROR direction: package-info.java carries a preserved string
    whose payload is a line-start FAKE type header (`public class Fake
    {`), followed by a REAL `import com.example.Real;`. On the
    comments-only view the fake header matches _JAVA_CLASS_DECL, the
    region bound lands BEFORE the real import, and the real row is
    silently dropped -- no row, no reason, no counter. On the destroyed
    view the fake header's characters are blanked, so the real import
    emits its resolved row.

    REVERT: scan the java arm (imports AND the bound search) off the
    comments-only view again and this file's row set goes empty --
    genuinely red."""
    rows = [r for r in includes if r["src_file"] == PACKAGE_INFO]
    assert len(rows) == 1, rows
    assert rows[0]["target_file"] == REAL
    assert rows[0]["resolved"] is True
    assert rows[0]["kind"] == "import"


# ===========================================================================
# The canonical row shape (the canonical five keys, kind slug
# 'import', line 1-based) + the shared include-lane gate.
# ===========================================================================

def test_every_java_import_row_uses_the_canonical_five_keys_and_import_kind(includes):
    java_rows = [r for r in includes if r["src_file"].endswith(".java")]
    assert java_rows, "expected at least one java include row in this fixture"
    for r in java_rows:
        assert r["kind"] == "import"
        assert isinstance(r["line"], int) and r["line"] >= 1
        for key in ("src_file", "target_file", "kind", "line", "resolved"):
            assert key in r


def test_java_include_lane_is_gated_on_langs_include_lane_true(art):
    """langs.py's java LangSpec.include_lane flip (False->True) is what
    admits java into edges._INCLUDE_LANGS/PARSED_GLOBS at all -- proven
    here by include_lane_ran being True on this all-java(-plus-flat-
    package) tree with no asset_roots configured. Revert the langs.py
    field alone (leave the grammar/resolver code in place): extract_
    includes_for_file's own gate (`if lang not in _INCLUDE_LANGS: return
    []`) short-circuits before the java arm ever runs, includes go back
    to empty for every .java file, and every row-shaped assertion in
    this file fails red, this one included."""
    assert art["totals"]["include_lane_ran"] is True
