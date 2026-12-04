"""The includes lane must resolve JS/TS through the JS/TS resolver.

WHY. Two resolvers live in edges.py and only one understands modern
JS/TS:

                     resolve_target                 resolve_js_specifier
  extension completion  .py /__init__.py .js         .ts .tsx .js .jsx .mjs .cjs
                        .jsp .jspf
  index.* completion    none                         yes
  tsconfig alias        none                         yes

Through `resolve_target`, an import landing on a .ts/.tsx/.jsx/.mjs/.cjs
file, an import into a directory's index.*, and every alias import would
never produce a resolved INCLUDE edge, however idiomatically written; only a
specifier carrying a literal .js/.jsp/.jspf suffix would resolve — an idiom
TypeScript projects specifically avoid. So `extract_includes_for_file`'s JS
branch resolves through `resolve_js_specifier`.

Downstream, this lane is the only possible green dot on the Library board
for helpers and modules: they are IMPORTED, not called by bare name.

THE GUARD THAT MATTERS MOST HERE is the one on what must NOT move:
`resolve_target` keeps its Python and JSP callers, and their resolution must
be byte-unchanged. That is pinned below against the real extractor rather
than asserted.

The alias rows depend on `_strip_jsonc` being string-aware: without it,
tsconfig aliases parse to {} and the alias third of these rows stays
invisible.
"""
from pathlib import Path

import pytest

from ambitgraph import edges
from ambitgraph import jscalls


# ── five specifier rows, in one fixture repo ───────────────────────────────
# Every row is a real specifier idiom; the fixture is a repo shape, not a
# hand-built resolver input, so the test exercises the same code path a scan
# does rather than a convenient corner of it.

KNOWN = {
    "app/page.tsx",
    "app/lib/money.ts",           # row 1 — extensionless relative -> .ts
    "app/lib/dir/index.ts",       # row 2 — directory -> index.ts
    "db/assistants.ts",           # row 3 — via the "@/*" alias
    "app/legacy.js",              # row 4 — explicit .js (either resolver)
}

IMPORTER = "app/page.tsx"
SOURCE = """
import { fmt } from "./lib/money";
import { helper } from "./lib/dir";
import { load } from "@/db/assistants";
import legacy from "./legacy.js";
import React from "react";
"""


def _rows(tsconfig_cfg=None):
    rows = edges.extract_includes_for_file(
        IMPORTER, ".tsx", SOURCE, ".", KNOWN, tsconfig_cfg=tsconfig_cfg)
    return {r["target_file"]: r for r in rows}


def _alias_cfg(tmp_path):
    """A REAL tsconfig read by the real loader — never a hand-built dict.
    This is also what makes the `_strip_jsonc` dependency explicit: a loader
    that parsed this file to paths {} would leave the alias row unresolved."""
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "tsconfig.json").write_text(
        '{"compilerOptions": {"baseUrl": ".", "paths": {"@/*": ["./*"]}},\n'
        ' "include": ["**/*.ts", "**/*.tsx"]}\n',
        encoding="utf-8", newline="\n")
    return jscalls.load_tsconfig_paths(repo)


# ══ 1. THE FOUR IDIOMS THAT MUST RESOLVE ══════════════════════════════════

def test_an_extensionless_relative_ts_import_resolves(tmp_path):
    assert _rows(_alias_cfg(tmp_path))["app/lib/money.ts"]["resolved"] is True


def test_a_directory_import_resolves_to_its_index(tmp_path):
    assert _rows(_alias_cfg(tmp_path))["app/lib/dir/index.ts"]["resolved"] \
        is True


def test_a_tsconfig_alias_import_resolves(tmp_path):
    """The alias row. Depends on the string-aware `_strip_jsonc`: with a
    tsconfig that parses to {}, this row cannot resolve however good the
    resolver."""
    assert _rows(_alias_cfg(tmp_path))["db/assistants.ts"]["resolved"] is True


def test_an_explicit_js_import_still_resolves(tmp_path):
    """The ONE idiom both resolvers handle. Resolving the other idioms must
    not cost it."""
    assert _rows(_alias_cfg(tmp_path))["app/legacy.js"]["resolved"] is True


# ══ 2. WHAT MUST STAY UNRESOLVED ══════════════════════════════════════════

def test_a_bare_package_specifier_stays_unresolved(tmp_path):
    """`react` is external and never followed — correctly unresolved, and it
    must keep its RAW specifier as the target so the artifact still says
    what was imported."""
    row = _rows(_alias_cfg(tmp_path))["react"]
    assert row["resolved"] is False
    assert row["target_file"] == "react"


def test_an_alias_import_without_a_tsconfig_stays_unresolved(tmp_path):
    """No tsconfig means no alias may be invented — the never-guess law.
    Everything else still resolves, so the absence costs only the aliases."""
    rows = _rows(None)
    assert rows["@/db/assistants"]["resolved"] is False
    assert rows["app/lib/money.ts"]["resolved"] is True


def test_a_relative_import_that_matches_nothing_stays_unresolved(tmp_path):
    rows = edges.extract_includes_for_file(
        IMPORTER, ".tsx", 'import x from "./nope";\n', ".", KNOWN,
        tsconfig_cfg=_alias_cfg(tmp_path))
    assert rows[0]["resolved"] is False
    assert rows[0]["target_file"] == "./nope"


def test_require_is_read_the_same_way_as_import(tmp_path):
    """Both patterns feed the same lane; CommonJS must resolve through the
    JS/TS resolver exactly as ESM does."""
    rows = edges.extract_includes_for_file(
        IMPORTER, ".tsx", 'const m = require("./lib/money");\n', ".", KNOWN,
        tsconfig_cfg=_alias_cfg(tmp_path))
    assert rows[0]["target_file"] == "app/lib/money.ts"
    assert rows[0]["resolved"] is True


# ══ 3. THE GUARD — Python and JSP resolution must be BYTE-UNCHANGED ═══════
#      resolve_target keeps those callers; the JS branch must be invisible
#      to them. Pinned against the real extractor, not asserted in prose.

JSP_KNOWN = {"page.jsp", "shared/util.jsp", "WEB-INF/inc/head.jspf"}
JSP_SRC = ('<%@ include file="shared/util.jsp" %>\n'
           '<jsp:include page="/WEB-INF/inc/head.jspf" />\n'
           '<%@ include file="nope.jsp" %>\n')

PY_KNOWN = {"pkg/__init__.py", "pkg/mod.py", "pkg/sub/__init__.py",
            "app.py"}
PY_SRC = ("import pkg.mod\n"
          "from pkg import sub\n"
          "from . import mod\n"
          "import os\n")


def test_jsp_include_resolution_is_byte_unchanged():
    rows = edges.extract_includes_for_file(
        "page.jsp", ".jsp", JSP_SRC, ".", JSP_KNOWN)
    assert [(r["target_file"], r["resolved"], r["kind"]) for r in rows] == [
        ("shared/util.jsp", True, "static"),
        ("nope.jsp", False, "static"),
        ("WEB-INF/inc/head.jspf", True, "dynamic"),
    ]


def test_python_import_resolution_is_byte_unchanged():
    """A characterization guard: it pins what the Python lane ACTUALLY does,
    measured, not what it arguably ought to do. The engine resolves a
    from-import to the PACKAGE it imports FROM (pkg/__init__.py) rather than
    to the member -- and a guard that quietly "corrects" behaviour while
    claiming to hold it unchanged is worse than no guard. `from X import Y`
    does not REDIRECT to Y: the package row (`from X import Y` -> X's own
    __init__.py) is always kept, is always the module row, and never becomes
    Y instead. (The import-clause parser ADDS a second row to Y when Y is a
    real submodule -- the package row's own meaning does not change.)

    The fixture carries BOTH submodule ADD shapes: "from pkg import sub"
    names a real submodule (pkg/sub/__init__.py) and "from . import mod"
    (resolving to the SAME pkg/__init__.py) names another (pkg/mod.py,
    already a target via line 1's "import pkg.mod", just on a different
    line). Each package row comes from the same regex match as ever; the
    submodule rows are ADDED alongside, never in place of one.

    Import roots: the absolute-import branch ("import pkg.mod") tries every
    derived import root, but derive_import_roots(PY_KNOWN) returns EXACTLY
    ('',) -- PY_KNOWN's __init__.py entries all sit in the package pkg at
    the manifest root (root dir '', top-level package pkg), and '' is
    unconditional anyway -- so no second root is derived and the multi-root
    logic never engages here. '' is tried
    FIRST and WINS outright whenever it resolves, before any other root is
    consulted, so a row that resolves under '' never becomes unresolved
    because more roots exist; more roots can only turn an unresolved spec
    into a resolved or a HELD one -- see tests/test_import_roots.py, which
    pins the '' root's own byte-identity against _resolve_python_target
    directly, the A/B case (pkg/ at the manifest root AND backend/pkg/),
    and the genuine ambiguity/trap cases."""
    rows = edges.extract_includes_for_file(
        "pkg/app.py", ".py", PY_SRC, ".", PY_KNOWN)
    got = sorted((r["target_file"], r["resolved"]) for r in rows)
    assert got == sorted([("pkg/mod.py", True),        # import pkg.mod
                          ("pkg/__init__.py", True),    # from pkg import sub
                          ("pkg/sub/__init__.py", True),  # submodule ADD: sub is a real submodule
                          ("pkg/__init__.py", True),    # from . import mod
                          ("pkg/mod.py", True),         # submodule ADD: mod is a real submodule
                          ("os", False)])                # stdlib, external


def test_the_new_keyword_is_optional_so_every_existing_caller_still_works():
    """Four call sites in tests/test_review_fixpass.py pass no tsconfig at
    all. The parameter is additive and defaulted, so the JS lane degrades to
    'no aliases' rather than raising — and everything else still resolves."""
    rows = edges.extract_includes_for_file(
        IMPORTER, ".tsx", SOURCE, ".", KNOWN)          # no tsconfig_cfg
    by = {r["target_file"]: r for r in rows}
    assert by["app/lib/money.ts"]["resolved"] is True
    assert by["@/db/assistants"]["resolved"] is False


# ══ 4. THE THREADING — the production path must actually pass the config ══

def test_build_edges_artifact_threads_the_repos_own_tsconfig(tmp_path):
    """The unit above can pass its own config; this proves the REAL entry
    point loads the repo's tsconfig and hands it down — otherwise alias
    resolution works only in tests, the failure mode in which isolated
    fixtures pass and real files fail."""
    repo = tmp_path / "repo"
    (repo / "app" / "lib").mkdir(parents=True)
    (repo / "db").mkdir()
    (repo / "tsconfig.json").write_text(
        '{"compilerOptions": {"baseUrl": ".", "paths": {"@/*": ["./*"]}},\n'
        ' "include": ["**/*.ts", "**/*.tsx"]}\n',
        encoding="utf-8", newline="\n")
    (repo / "db" / "assistants.ts").write_text("export const load = 1;\n",
                                               encoding="utf-8", newline="\n")
    (repo / "app" / "lib" / "money.ts").write_text(
        "export const fmt = 1;\n", encoding="utf-8", newline="\n")
    (repo / "app" / "page.tsx").write_text(
        'import { load } from "@/db/assistants";\n'
        'import { fmt } from "./lib/money";\n',
        encoding="utf-8", newline="\n")
    uids = ["app/page.tsx", "app/lib/money.ts", "db/assistants.ts"]
    symbols_artifact = {"units": [{"uid": u} for u in uids],
                        "files": [{"uid": u} for u in uids]}
    from ambitgraph.config import ScanConfig
    art = edges.build_edges_artifact(repo, symbols_artifact, ScanConfig())
    resolved = {(i["src_file"], i["target_file"]) for i in art["includes"]
                if i["resolved"]}
    assert ("app/page.tsx", "db/assistants.ts") in resolved, art["includes"]
    assert ("app/page.tsx", "app/lib/money.ts") in resolved, art["includes"]
