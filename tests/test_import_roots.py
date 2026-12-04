"""Import roots -- ambitgraph/edges.py layer.

The Python resolver learns the import roots the scan itself proves -- a
root is a directory that CONTAINS a top-level package (child/__init__.py in
known_uids) but is not itself one (no own __init__.py); '' (the manifest
root) is always a root.

The rules the tests below pin: the precedence of the evidence ladder
('' first); root derivation over the whole ancestor chain; a held
refusal's own reason and counter; and THE EVIDENCE LADDER itself: an
absolute dotted spec draws an edge on only two tiers -- '' resolves, or the
importer's OWN derived root resolves (both are POSITION evidence). Any OTHER
resolution -- one other root, or several -- is HELD, never drawn
(unresolved, reason 'cross_root_import_held'): uniqueness alone is never
evidence, only position is. Zero hits -> unresolved, no reason.

Every acceptance-shaped scan below goes through the REAL loader --
build_inventory + symbols.build_symbols_artifact + edges.build_edges_artifact
on a real tmp_path repo -- never a hand-built facts dict or files list, the
same discipline test_includes_py_clauses.py's own `_scan` helper uses (a
hand-built fixture never exercises production's reader). The pure-function
unit tests for derive_import_roots itself are the one exception (no I/O to
exercise)."""
from pathlib import Path

from ambitgraph.config import ScanConfig
from ambitgraph.inventory import build_inventory
from ambitgraph import edges, symbols


def _write(root: Path, files: dict) -> None:
    for relpath, content in files.items():
        p = root / relpath
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8", newline="\n")


def _scan(tmp_path, files: dict, cfg=None):
    root = tmp_path / "repo"
    root.mkdir()
    _write(root, files)
    cfg = cfg or ScanConfig()
    inv = build_inventory(root, cfg)
    sym_artifact = symbols.build_symbols_artifact(root, inv["manifest"], cfg)
    return edges.build_edges_artifact(root, sym_artifact, cfg)


def _rows(art, src_file):
    return [r for r in art["includes"] if r["src_file"] == src_file]


# ===========================================================================
# 1. derive_import_roots -- the pure function itself.
# ===========================================================================

def test_pure_manifest_root_alone_when_no_package_exists():
    """No __init__.py anywhere -- '' is the only root, unconditionally."""
    assert edges.derive_import_roots({"app.py", "lib/util.py"}) == ("",)


def test_pure_backend_layout_derives_manifest_root_and_backend():
    """An app package under backend/ derives two roots:
    ['', 'backend']."""
    known = {"backend/app/__init__.py", "backend/app/main.py",
             "backend/app/db.py", "backend/tests/conftest.py"}
    assert edges.derive_import_roots(known) == ("", "backend")


def test_pure_src_layout_derives_manifest_root_and_src():
    known = {"src/app/__init__.py", "src/app/main.py"}
    assert edges.derive_import_roots(known) == ("", "src")


def test_pure_a_directory_that_is_itself_a_package_is_not_a_root():
    """"backend/app" carries its own __init__.py, so "backend" itself
    is NOT a root even though "backend/app/sub/__init__.py" also exists
    -- "app" (the top-level package under the real root, '') is the
    package; "backend" is one level too deep to be a root of "sub"."""
    known = {"backend/__init__.py", "backend/app/__init__.py",
             "backend/app/sub/__init__.py"}
    assert edges.derive_import_roots(known) == ("",)


def test_pure_top_level_package_at_the_manifest_root_adds_nothing_new():
    """"app/__init__.py" at the manifest root -- the directory holding it is
    '', a root already unconditional; no SECOND '' entry, no phantom root."""
    known = {"app/__init__.py", "app/mod.py"}
    assert edges.derive_import_roots(known) == ("",)


def test_pure_multiple_roots_sorted_after_the_empty_string():
    known = {"backend/app/__init__.py", "src/lib/__init__.py",
             "zzz/pkg/__init__.py"}
    assert edges.derive_import_roots(known) == ("", "backend", "src", "zzz")


def test_pure_deterministic_regardless_of_set_iteration_order():
    """Pure over known_uids -- same input, same output, independent of
    the set's own (unordered) iteration -- checked via two differently-
    built sets that compare equal but may iterate differently."""
    a = {"backend/app/__init__.py", "src/lib/__init__.py"}
    b = set(reversed(list(a))) if len(a) > 1 else set(a)
    assert edges.derive_import_roots(a) == edges.derive_import_roots(b)


# ===========================================================================
# 1b. ROOT DERIVATION: a candidate root must sit outside a package at
#    EVERY ancestor level, not just its own immediate parent.
# ===========================================================================

def test_r2_directory_nested_two_levels_inside_a_real_package_is_not_a_root(tmp_path):
    """mypkg/__init__.py is a real package; mypkg/internal/six/__init__.py
    sits two levels inside it, with no mypkg/internal/__init__.py of its
    own. Testing only mypkg/internal's OWN init (absent) would wrongly
    derive "mypkg/internal" as a root -- drawing a FALSE edge for a bare
    `import six` (colliding with the unrelated stdlib name) that Python
    could never produce. Derivation walks mypkg/internal's full ancestor chain,
    finds mypkg/__init__.py, and correctly excludes it."""
    known = {"mypkg/__init__.py", "mypkg/internal/six/__init__.py",
             "mypkg/core.py"}
    assert edges.derive_import_roots(known) == ("",)
    art = _scan(tmp_path, {
        "mypkg/__init__.py": "",
        "mypkg/internal/six/__init__.py": "",
        "mypkg/core.py": "import six\n",
    })
    rows = _rows(art, "mypkg/core.py")
    assert len(rows) == 1
    assert rows[0]["resolved"] is False
    assert rows[0]["target_file"] == "six"


def test_r2_companion_the_cookiecutter_templates_repro_is_also_not_a_root(tmp_path):
    """The same shape one level deeper:
    cookiecutter/__init__.py is a real package; cookiecutter/templates/
    project/__init__.py sits inside it. "cookiecutter/templates" must
    not qualify as a root."""
    known = {"cookiecutter/__init__.py",
             "cookiecutter/templates/project/__init__.py"}
    assert edges.derive_import_roots(known) == ("",)


# ===========================================================================
# 2. Acceptance, in miniature: backend/- and src/-layout
#    absolute imports resolve through the derived root.
# ===========================================================================

def test_acceptance_backend_layout_plain_and_from_import_resolve(tmp_path):
    """`from app import db` and `import app.main` both resolve to
    backend/app/... via the derived "backend" root -- the acceptance
    shape, in miniature."""
    art = _scan(tmp_path, {
        "backend/app/__init__.py": "",
        "backend/app/db.py": "",
        "backend/app/main.py": "",
        "backend/tests/conftest.py": ("from app import db\n"
                                      "import app.main\n"),
    })
    rows = _rows(art, "backend/tests/conftest.py")
    resolved = {(r["target_file"], r["resolved"]) for r in rows}
    assert ("backend/app/__init__.py", True) in resolved   # from app import db
    assert ("backend/app/main.py", True) in resolved        # import app.main
    assert all(r["resolved"] for r in rows)


def test_acceptance_src_layout_plain_and_from_import_resolve(tmp_path):
    """Same shape, under src/ instead of backend/."""
    art = _scan(tmp_path, {
        "src/app/__init__.py": "",
        "src/app/db.py": "",
        "src/app/main.py": "",
        "src/tests/conftest.py": ("from app import db\n"
                                  "import app.main\n"),
    })
    rows = _rows(art, "src/tests/conftest.py")
    resolved = {(r["target_file"], r["resolved"]) for r in rows}
    assert ("src/app/__init__.py", True) in resolved
    assert ("src/app/main.py", True) in resolved
    assert all(r["resolved"] for r in rows)


# ===========================================================================
# 3. THE EVIDENCE LADDER: (i) ''
#    wins outright whenever it resolves; (ii) else the IMPORTER'S OWN
#    root wins if it resolves; (iii) else ANY other resolution -- one
#    other root, or several -- is HELD, never drawn (uniqueness
#    alone is not evidence, only position is -- an "exactly one other
#    root" tier would draw a false edge for a name that only one
#    unrelated project root carries).
# ===========================================================================

def test_r1_tier1_the_manifest_root_wins_and_all_three_edges_are_kept(tmp_path):
    """The A/B case: pkg/ at the manifest root AND backend/pkg/ both
    exist; importer.py does both `import pkg` and `from pkg import mod`.
    Collecting hits from EVERY root and refusing on >1 would delete all
    three of these edges (the two module rows AND the submodule ADD row)
    even though '' alone resolves "pkg" cleanly. Tier (i) makes '' win
    outright: NOTHING is refused, every row resolves, and the three rows
    land on the targets under '' -- the roots are additive only."""
    art = _scan(tmp_path, {
        "pkg/__init__.py": "",
        "pkg/mod.py": "",
        "backend/pkg/__init__.py": "",             # a derived root that ALSO
                                                     # carries "pkg" -- '' must
                                                     # still win, never refuse
        "importer.py": "import pkg\nfrom pkg import mod\n",
    })
    assert edges.derive_import_roots(
        {"pkg/__init__.py", "pkg/mod.py", "backend/pkg/__init__.py",
         "importer.py"}) == ("", "backend")
    rows = _rows(art, "importer.py")
    assert all(r["resolved"] for r in rows)
    got = sorted((r["line"], r["target_file"]) for r in rows)
    assert got == sorted([
        (1, "pkg/__init__.py"),   # import pkg
        (2, "pkg/__init__.py"),   # from pkg import mod -- module row
        (2, "pkg/mod.py"),        # from pkg import mod -- submodule ADD row
    ])


def test_r1_tier2_the_importers_own_root_wins_over_another_resolving_root(tmp_path):
    """"backend" and "other" both derive as roots and both carry "pkg" --
    '' does NOT carry it, so tier (i) does not settle this. The importer
    (backend/tests/conftest.py) sits UNDER "backend", so tier (ii) makes
    "backend" win outright, even though "other" ALSO resolves -- never
    refused, the runtime-plausible root wins."""
    art = _scan(tmp_path, {
        "backend/pkg/__init__.py": "",
        "other/pkg/__init__.py": "",
        "backend/tests/conftest.py": "import pkg\n",
    })
    assert edges.derive_import_roots(
        {"backend/pkg/__init__.py", "other/pkg/__init__.py",
         "backend/tests/conftest.py"}) == ("", "backend", "other")
    rows = _rows(art, "backend/tests/conftest.py")
    assert len(rows) == 1
    assert rows[0]["resolved"] is True
    assert rows[0]["target_file"] == "backend/pkg/__init__.py"


def test_r9_tier3_a_single_other_root_resolving_is_now_held_not_drawn(tmp_path):
    """"backend" and "other" both derive as roots; only "backend" carries
    "pkg". The importer sits at the manifest root (no importer-own-root
    at all) -- exactly one OTHER root matches, and uniqueness alone is not
    position evidence, so this is HELD, not drawn, exactly like the
    two-or-more-roots case below."""
    art = _scan(tmp_path, {
        "backend/pkg/__init__.py": "",
        "other/unrelated/__init__.py": "",
        "importer.py": "import pkg\n",
    })
    assert edges.derive_import_roots(
        {"backend/pkg/__init__.py", "other/unrelated/__init__.py",
         "importer.py"}) == ("", "backend", "other")
    rows = _rows(art, "importer.py")
    assert len(rows) == 1
    assert rows[0]["resolved"] is False
    assert rows[0]["target_file"] == "pkg"
    assert rows[0]["unresolved_reason"] == "cross_root_import_held"


def test_r9_false_edge_case_two_unrelated_project_roots(tmp_path):
    """Two unrelated project roots, {projA/pkg/__init__.py,
    projB/other/__init__.py, tool.py}: tool.py sits under NEITHER projA nor
    projB, and "pkg" resolves uniquely under projA -- drawing it into projA
    on uniqueness alone would be a false edge. It is HELD, never drawn."""
    art = _scan(tmp_path, {
        "projA/pkg/__init__.py": "",
        "projB/other/__init__.py": "",
        "tool.py": "import pkg\n",
    })
    assert edges.derive_import_roots(
        {"projA/pkg/__init__.py", "projB/other/__init__.py",
         "tool.py"}) == ("", "projA", "projB")
    rows = _rows(art, "tool.py")
    assert len(rows) == 1
    assert rows[0]["resolved"] is False
    assert rows[0]["target_file"] == "pkg"
    assert rows[0]["unresolved_reason"] == "cross_root_import_held"


def test_r9_make_celery_shaped_importer_beside_its_project_root_is_held(tmp_path):
    """The make_celery-shaped case (a flask-style examples/celery/
    layout): an importer that sits BESIDE its project's derived src root,
    not UNDER it, has no importer-own-root -- so a real, runtime-plausible
    import (make_celery.py's own `from task_app import create_app`, which
    works at runtime because a conftest puts examples/celery/src on
    sys.path) is held rather than drawn. This is the honest cost of
    never-guess, named and pinned as intended behavior, not a
    regression."""
    art = _scan(tmp_path, {
        "examples/celery/src/task_app/__init__.py": "",
        "examples/celery/make_celery.py": "from task_app import create_app\n",
        "examples/tutorial/other_app/__init__.py": "",
    })
    assert edges.derive_import_roots({
        "examples/celery/src/task_app/__init__.py",
        "examples/celery/make_celery.py",
        "examples/tutorial/other_app/__init__.py",
    }) == ("", "examples/celery/src", "examples/tutorial")
    rows = _rows(art, "examples/celery/make_celery.py")
    assert len(rows) == 1
    assert rows[0]["resolved"] is False
    assert rows[0]["target_file"] == "task_app"
    assert rows[0]["unresolved_reason"] == "cross_root_import_held"


def test_r1_tier4_two_other_roots_neither_the_importers_own_is_held(tmp_path):
    """"backend" and "other" BOTH carry "pkg"; '' does not; the importer
    sits at the manifest root, under NEITHER derived root, so tier (ii)
    never engages either. Both tier (i) and (ii) fail to settle it --
    HELD, unresolved, never guessed at, with its own reason (see the
    refusal-disclosure section below). Same outcome, same reason, as the
    single-other-root case above -- uniqueness never being evidence makes
    the two one state."""
    art = _scan(tmp_path, {
        "backend/pkg/__init__.py": "",
        "other/pkg/__init__.py": "",
        "importer.py": "import pkg\n",
    })
    assert edges.derive_import_roots(
        {"backend/pkg/__init__.py", "other/pkg/__init__.py",
         "importer.py"}) == ("", "backend", "other")
    rows = _rows(art, "importer.py")
    assert len(rows) == 1
    assert rows[0]["resolved"] is False
    assert rows[0]["target_file"] == "pkg"          # raw spec, same shape
                                                     # as any other unresolved row
    assert rows[0]["unresolved_reason"] == "cross_root_import_held"


def test_held_companion_each_root_alone_resolves(tmp_path):
    """Companion to the held pins above: remove EITHER copy and the
    remaining one resolves cleanly -- the held disclosure above is
    genuinely about the cross-root position, not some unrelated
    brokenness in either root."""
    a_dir = tmp_path / "a"
    a_dir.mkdir()
    art_root_only = _scan(a_dir, {
        "pkg/__init__.py": "",
        "importer.py": "import pkg\n",
    })
    rows = _rows(art_root_only, "importer.py")
    assert rows == [{"src_file": "importer.py", "target_file": "pkg/__init__.py",
                     "kind": "import", "line": 1, "resolved": True}]

    b_dir = tmp_path / "b"
    b_dir.mkdir()
    # The importer must sit UNDER "backend" (its own derived root) to
    # resolve here -- an importer at the manifest root, with "backend" as
    # the only OTHER derived root, is the exact cross-root-held shape the
    # pins above cover, not a "clean, unambiguous" case anymore.
    art_backend_only = _scan(b_dir, {
        "backend/pkg/__init__.py": "",
        "backend/importer.py": "import pkg\n",
    })
    rows2 = _rows(art_backend_only, "backend/importer.py")
    assert rows2 == [{"src_file": "backend/importer.py",
                      "target_file": "backend/pkg/__init__.py",
                      "kind": "import", "line": 1, "resolved": True}]


# ===========================================================================
# 4. TRAP-PIN 1: a stdlib name
#    colliding with an in-repo DIRECTORY name must NOT resolve -- matching
#    is the FULL dotted path under a root, never the first segment.
# ===========================================================================

def test_trap_pin1_stdlib_name_colliding_with_a_root_directory_does_not_resolve(tmp_path):
    """A root-level directory literally named "os" (matching the stdlib
    module name) carries a deep child with its own __init__.py --
    "os/sub/__init__.py" -- with no "os/__init__.py" of its own, so "os"
    IS a genuinely derived root (a legitimate directory-as-root shape,
    the same pattern "backend" or "src" would be). A bare `import os`
    (the real stdlib module, unrelated to this local layout) must still
    fail to resolve: FULL-DOTTED-PATH matching requires "os/os[.py|/
    __init__.py]" to exist under that root, which it does not -- a wrong
    FIRST-SEGMENT implementation (treating "os" as a root NAME match
    against the spec's own first segment, rather than a path prefix to
    join and fully re-check) could wrongly call this resolved; it must
    not be drawn."""
    known = {"os/sub/__init__.py", "importer.py"}
    assert edges.derive_import_roots(known) == ("", "os")
    art = _scan(tmp_path, {
        "os/sub/__init__.py": "",
        "importer.py": "import os\n",
    })
    rows = _rows(art, "importer.py")
    assert len(rows) == 1
    assert rows[0]["resolved"] is False
    assert rows[0]["target_file"] == "os"


def test_trap_pin1_companion_the_real_deep_dotted_spec_still_resolves(tmp_path):
    """Companion: `import os.sub` (the FULL dotted path, matching the
    real on-disk shape) resolves fine under the '' root alone -- the
    trap above is specifically about the bare first-segment collision,
    not about this layout being unresolvable in general."""
    art = _scan(tmp_path, {
        "os/sub/__init__.py": "",
        "importer.py": "import os.sub\n",
    })
    rows = _rows(art, "importer.py")
    assert len(rows) == 1
    assert rows[0]["target_file"] == "os/sub/__init__.py"
    assert rows[0]["resolved"] is True


# ===========================================================================
# 5. TRAP-PIN 2: a dotted spec is never classified by splitext
#    / never filed as an asset -- every dot is a path separator, never a
#    file-extension marker, and Python resolution never routes through
#    the generic includer-relative asset resolver (resolve_target/add()
#    JSP/JS use) or its "kind" vocabulary.
# ===========================================================================

def test_trap_pin2_dotted_spec_is_never_classified_by_splitext_or_filed_as_asset(tmp_path):
    """"backend" is a derived root (backend/pkg/__init__.py). The ONLY
    file matching the FULL dotted spec "pkg.sub" is backend/pkg/sub.py --
    reached only by treating EVERY dot as a path separator
    (remainder.replace(".", "/")), never by splitext-style handling that
    treats the trailing ".sub" as a file extension to strip. A decoy
    "backend/pkg.py" sits exactly where such a wrong resolver would land
    (base "pkg" + a discarded ".sub" "extension", re-suffixed ".py") --
    it must never be drawn. The resolved row's own "kind" is "import",
    never one of extract_references_for_file's asset kinds
    ("static"/"dynamic"/"script")."""
    art = _scan(tmp_path, {
        "backend/pkg/__init__.py": "",
        "backend/pkg/sub.py": "",
        "backend/pkg.py": "",       # decoy: the wrong splitext landing spot
        "backend/app.py": "import pkg.sub\n",
    })
    rows = _rows(art, "backend/app.py")
    targets = {r["target_file"] for r in rows}
    assert "backend/pkg/sub.py" in targets
    assert "backend/pkg.py" not in targets
    row = next(r for r in rows if r["target_file"] == "backend/pkg/sub.py")
    assert row["resolved"] is True
    assert row["kind"] == "import"
    assert row["kind"] not in ("static", "dynamic", "script")


# ===========================================================================
# 6. BYTE-IDENTITY: every root-empty-string resolution
#    equals _resolve_python_target's direct answer.
# ===========================================================================

def test_byte_identity_empty_root_resolution_matches_resolve_python_target_directly():
    """Property pin, no scan needed: for ANY known_uids/spec where the
    ONLY root that can possibly resolve is '' (a plain manifest-root
    repo, no other derived root at all), _resolve_python_import's
    absolute branch must return EXACTLY what calling
    _resolve_python_target(remainder_path, known_uids) returns directly
    -- both the resolved-True and the unresolved-False cases."""
    known = {"pkg/__init__.py", "pkg/mod.py", "app.py"}
    assert edges.derive_import_roots(known) == ("",)   # no other root exists

    for remainder in ("pkg", "pkg.mod", "nope", "os"):
        remainder_path = remainder.replace(".", "/")
        direct = edges._resolve_python_target(remainder_path, known)
        via_import = edges._resolve_python_import("", remainder, "app.py", known)
        assert via_import == direct, remainder


def test_byte_identity_zero_hit_case_also_matches_when_other_roots_exist(tmp_path):
    """The SAME byte-identity claim, but with a genuine second root
    present (so the loop actually walks more than one candidate) and the
    spec resolving under NEITHER -- the zero-hit branch still returns
    the '' root's own direct answer, unchanged."""
    known = {"backend/app/__init__.py", "importer.py"}
    assert edges.derive_import_roots(known) == ("", "backend")
    direct = edges._resolve_python_target("totally/nope", known)
    via_import = edges._resolve_python_import("", "totally.nope", "importer.py", known)
    assert via_import == direct
    assert via_import == ("totally/nope", False)


# ===========================================================================
# 7. PLAIN-import form pin ("import a.b", the non-from grammar) -- one
#    rule, two grammars: the plain-import statement path
#    (extract_includes_for_file's _PY_IMPORT loop) routes through the
#    SAME _resolve_python_import absolute branch as from-import.
# ===========================================================================

def test_plain_import_statement_form_resolves_under_a_derived_root(tmp_path):
    """The importer must sit under "backend" (its own derived root)
    for this to draw -- an importer at the manifest root would be the
    cross-root-held shape (section 3 above), not this grammar pin's
    concern."""
    art = _scan(tmp_path, {
        "backend/app/__init__.py": "",
        "backend/app/db.py": "",
        "backend/importer.py": "import app.db\n",
    })
    rows = _rows(art, "backend/importer.py")
    assert len(rows) == 1
    assert rows[0]["target_file"] == "backend/app/db.py"
    assert rows[0]["resolved"] is True
    assert rows[0]["kind"] == "import"


# ===========================================================================
# 8. RELATIVE imports (dots) are UNTOUCHED by root derivation -- never routed
#    through derive_import_roots at all.
# ===========================================================================

def test_relative_imports_are_untouched_by_root_derivation(tmp_path):
    """A relative import inside a package that would ALSO collide with a
    derived root's own name resolves purely by dot-hop -- root derivation
    never enters the relative branch."""
    art = _scan(tmp_path, {
        "backend/pkg/__init__.py": "",
        "backend/pkg/sibling.py": "",
        "backend/pkg/importer.py": "from . import sibling\n",
    })
    rows = _rows(art, "backend/pkg/importer.py")
    targets = sorted(r["target_file"] for r in rows)
    assert "backend/pkg/__init__.py" in targets   # from-import module row
    assert "backend/pkg/sibling.py" in targets    # submodule ADD row


# ===========================================================================
# 9. The coverage/inversion contract NAMES the derived roots the run
#    tried, always present.
# ===========================================================================

def test_coverage_names_the_derived_roots_always_present(tmp_path):
    art = _scan(tmp_path, {
        "backend/app/__init__.py": "",
        "backend/app/db.py": "",
        "backend/tests/conftest.py": "from app import db\n",
    })
    assert art["coverage"]["python_import_roots"] == ["", "backend"]


def test_coverage_names_just_the_manifest_root_with_no_packages(tmp_path):
    art = _scan(tmp_path, {"a.jsp": "<html></html>\n"})
    assert art["coverage"]["python_import_roots"] == [""]


# ===========================================================================
# 10. REFUSAL DISCLOSURE: a HELD (cross-root)
#    refusal carries its OWN reason, distinct from an ordinary
#    never-read external import, plus a coverage counter --
#    coverage.python_import_cross_root_held, counting BOTH the
#    single-other-root case and the two-or-more case identically (they
#    are one outcome).
# ===========================================================================

def test_r3_coverage_counts_held_refusals_and_defaults_to_zero(tmp_path):
    """Zero on a scan with no held cross-root case (the common case) --
    present and 0, never absent."""
    art = _scan(tmp_path, {
        "backend/app/__init__.py": "",
        "backend/app/db.py": "",
        "backend/tests/conftest.py": "from app import db\n",
    })
    assert art["coverage"]["python_import_cross_root_held"] == 0


def test_r9_coverage_counts_a_single_other_root_held_case_too(tmp_path):
    """The single-other-root case counts toward the SAME held counter
    as the two-or-more case -- there is no separate "ambiguous" bucket."""
    art = _scan(tmp_path, {
        "backend/pkg/__init__.py": "",
        "other/unrelated/__init__.py": "",
        "importer.py": "import pkg\n",
    })
    assert art["coverage"]["python_import_cross_root_held"] == 1


def test_r3_coverage_counts_each_genuine_held_refusal(tmp_path):
    art = _scan(tmp_path, {
        "backend/pkg/__init__.py": "",
        "backend/other_pkg/__init__.py": "",
        "other/pkg/__init__.py": "",
        "other/other_pkg/__init__.py": "",
        "importer.py": "import pkg\nimport other_pkg\n",
    })
    assert art["coverage"]["python_import_cross_root_held"] == 2
    rows = _rows(art, "importer.py")
    assert all(r["resolved"] is False for r in rows)


def test_r3_held_row_carries_its_own_reason_distinct_from_never_read(tmp_path):
    """The row the held-refusal reason exists for: a held refusal must carry a reason
    an ordinary external/never-read import does NOT -- so a downstream
    reader (ambit_map) can tell them apart and never render the "this
    scan never read" sentence for a target the scan genuinely read."""
    art = _scan(tmp_path, {
        "backend/pkg/__init__.py": "",
        "other/pkg/__init__.py": "",
        "importer.py": "import pkg\nimport os\n",   # "os" -- genuinely
                                                       # never read anywhere
    })
    rows = {r["target_file"]: r for r in _rows(art, "importer.py")}
    assert rows["pkg"]["unresolved_reason"] == "cross_root_import_held"
    assert "unresolved_reason" not in rows["os"]
