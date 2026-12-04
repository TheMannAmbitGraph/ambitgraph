"""Tests for ambitgraph/families.py -- the human family taxonomy."""
import ast
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from ambitgraph import families as fam

import _samples  # tests/_samples.py

ROOT = Path(__file__).resolve().parent.parent


def U(uid):
    return SimpleNamespace(uid=uid)


# ===========================================================================
# The 65-row golden table, routes_by_uid = {} for every row
# unless noted.
# ===========================================================================

GOLDEN = (
    ("middleware.ts", "routes"),
    ("app/api/chat/route.ts", "routes"),
    ("app/api/username/available/route.ts", "routes"),
    ("app/[locale]/page.tsx", "pages"),
    ("app/[locale]/globals.css", "styles"),
    ("components/chat/chat-input.tsx", "pages"),
    ("lib/utils.ts", "helpers"),
    ("lib/hooks/use-copy-to-clipboard.tsx", "pages"),
    ("lib/models/llm/llm-list.ts", "tables"),
    ("lib/retrieval/processing/pdf.ts", "helpers"),
    ("db/chats.ts", "tables"),
    ("db/models.ts", "tables"),
    ("supabase/migrations/20240108234540_setup.sql", "tables"),
    ("supabase/config.toml", "config"),
    ("package.json", "config"),
    ("tsconfig.json", "config"),
    ("next.config.js", "config"),
    ("tailwind.config.ts", "config"),
    ("src/flask/app.py", "modules"),
    ("src/flask/helpers.py", "helpers"),
    ("src/flask/views.py", "modules"),
    ("src/flask/json/provider.py", "modules"),
    # ⚠ ALL THREE MOVED TO Tests, and the last two are the decision worth
    # seeing. conftest.py is test code and nobody will argue. A template and a
    # json under tests/ are FIXTURE MATERIAL -- not test code, but not the
    # product either. The rule claims everything under a tests directory, so
    # they land in Tests, and that is deliberate: showing a fixture template as
    # a Page tells a reader the product has a page it does not have, and a
    # fixture config as Config tells them it reads settings it never reads.
    # A family is what a file is FOR, and these exist for the tests.
    ("tests/conftest.py", "tests"),
    ("tests/templates/simple_template.html", "tests"),
    ("tests/static/config.json", "tests"),
    (".devcontainer/on-create-command.sh", "scripts"),
    (".github/workflows/tests.yaml", "config"),
    ("CHANGES.rst", "modules"),
    ("backend/app/api/routes/users.py", "routes"),
    ("backend/app/models.py", "tables"),
    ("backend/app/crud.py", "modules"),
    ("backend/app/core/security.py", "modules"),
    ("backend/app/utils.py", "helpers"),
    ("backend/app/alembic/versions/e2412789c190_initialize_models.py", "tables"),
    ("backend/scripts/prestart.sh", "scripts"),
    ("backend/Dockerfile", "config"),
    ("frontend/src/hooks/useAuth.ts", "helpers"),
    ("frontend/src/index.css", "styles"),
    ("src/app/routes/article/article.controller.ts", "routes"),
    ("src/app/routes/article/article.model.ts", "tables"),
    ("src/app/models/http-exception.model.ts", "tables"),
    ("src/app/routes/routes.ts", "routes"),
    ("src/main.ts", "modules"),
    (".prettierrc", "config"),
    ("jest.config.ts", "config"),
    ("packages/lumen/styles/palette.scss", "styles"),
    ("packages/lumen/components/Drawer/Drawer.tsx", "pages"),
    ("packages/shared/src/utils.ts", "helpers"),
    ("scripts/bundle.js", "scripts"),
    ("lumen-site/index.html", "pages"),
    ("vite.config.mts", "config"),
    ("yarn.lock", "config"),
    ("packages/shapes/src/extent.ts", "modules"),
    ("app/helpers.py", "helpers"),
    ("app/main.py", "modules"),
    ("js/util.js", "helpers"),
    ("web/page.jsp", "pages"),
    ("sql/001_init.sql", "tables"),
    ("models.py", "tables"),
    ("blueprints/admin.py", "modules"),
    ("pages/api/hello.ts", "routes"),
    ("pages/index.tsx", "pages"),
    ("lib/format.ts", "helpers"),
    ("supabase/migrations/001_init.sql", "tables"),
    ("backend/app/routes.py", "routes"),
)


@pytest.mark.parametrize("uid,expected", GOLDEN, ids=[r[0] for r in GOLDEN])
def test_family_golden_table(uid, expected):
    assert fam.family_of(U(uid), {}) == expected


ROUTE_FACT_GOLDEN = (
    ("app.py", "routes"),
    ("models.py", "routes"),
    ("styles/globals.css", "routes"),
)


@pytest.mark.parametrize("uid,expected", ROUTE_FACT_GOLDEN, ids=[r[0] for r in ROUTE_FACT_GOLDEN])
def test_rule_1a_route_facts_win_over_every_later_rule(uid, expected):
    routes_by_uid = {uid: ((object(), "flask_pack"),)}
    assert fam.family_of(U(uid), routes_by_uid) == expected


def _iter_unit_uids(base):
    """Yield the posix-style relative path of every file under base.

    Walks base recursively and, for each regular file found, yields its
    path relative to base with forward slashes -- the same uid shape
    family_of expects, regardless of the host OS's own path separator.
    """
    for path in base.rglob("*"):
        # a rglob("*") match can be a file or a directory; only files carry a family
        if path.is_file():
            yield path.relative_to(base).as_posix()


def test_every_fixture_unit_gets_exactly_one_family():
    """tests/fixtures ships inside the repo, so it is always present: every
    file under it must resolve to one of the declared families, and the
    walk itself must actually cover a non-trivial number of files."""
    # the whole fixtures folder, its page samples under their page names
    base = _samples.every_family()
    n = 0
    for uid in _iter_unit_uids(base):
        key = fam.family_of(U(uid), {})
        assert key in fam.KEYS
        n += 1
    assert n > 10


def test_families_are_in_the_fixed_order_with_unique_letters_and_pigments():
    keys = [k for k, *_ in fam.FAMILIES]
    assert keys == ["routes", "pages", "modules", "helpers", "tables",
                     "scripts", "config", "styles", "tests"]
    letters = [row[2] for row in fam.FAMILIES]
    assert len(letters) == len(set(letters))
    # BOTH columns are checked for uniqueness, not just the light one. Two
    # families sharing a dark hex would be invisible on a light surface and
    # indistinguishable on a dark one -- the failure would only appear to
    # whoever switched themes, which is nobody who runs the suite.
    for column in (3, 4):
        pigs = [row[column] for row in fam.FAMILIES]
        assert len(pigs) == len(set(pigs)), column


import re as _re
_PIG_RE = _re.compile(r"^#[0-9a-fA-F]{3}$|^#[0-9a-fA-F]{6}$")


def test_families_in_use_omits_an_empty_family():
    units = [U("a.css"), U("b.css")]
    out = fam.families_in_use(units, {})
    keys = [k for k, _units in out]
    assert keys == ["styles"]


def test_families_in_use_keeps_the_fixed_order_and_sorts_units_by_uid():
    units = [U("z.css"), U("a.py"), U("m.sh"), U("a.css")]
    out = fam.families_in_use(units, {})
    keys = [k for k, _u in out]
    assert keys == [k for k in ("routes", "pages", "modules", "helpers", "tables",
                                 "scripts", "config", "styles") if k in keys]
    styles_units = dict(out)["styles"]
    assert [u.uid for u in styles_units] == ["a.css", "z.css"]


def test_families_in_use_is_deterministic_across_two_pythonhashseed_subprocesses():
    script = (
        "import sys; sys.path.insert(0, r'" + str(ROOT) + "'); "
        "from ambitgraph import families as fam; "
        "from types import SimpleNamespace as N; "
        "units = [N(uid=u) for u in ('a.css','b.py','c.sh','d.json','e.sql')]; "
        "print(fam.families_in_use(units, {}))"
    )
    import os
    outs = []
    for seed in ("1", "999"):
        env = dict(os.environ)
        env["PYTHONHASHSEED"] = seed
        r = subprocess.run([sys.executable, "-c", script], capture_output=True,
                            text=True, env=env, timeout=60)
        assert r.returncode == 0, r.stderr
        outs.append(r.stdout)
    assert outs[0] == outs[1]


# ===========================================================================
# wired -- the 13-row truth table
# ===========================================================================


def _model(edges_damaged=False, included_by=None, referenced_by=None, called_by=None):
    return SimpleNamespace(
        edges_damaged=edges_damaged,
        included_by=included_by or {}, referenced_by=referenced_by or {},
        called_by=called_by or {})


WIRED_TABLE = (
    (True, "modules", 0, "partial"),
    (True, "routes", 7, "partial"),
    (True, "helpers", 0, "partial"),
    (False, "modules", 1, "live"),
    (False, "helpers", 3, "live"),
    (False, "routes", 0, "live"),
    (False, "pages", 0, "live"),
    (False, "scripts", 0, "live"),
    (False, "config", 0, "live"),
    (False, "styles", 0, "live"),
    (False, "tables", 0, "live"),
    (False, "helpers", 0, "coming"),
    (False, "modules", 0, "coming"),
)

_UID_BY_FAMILY = {
    "routes": "middleware.ts", "pages": "app/x/page.tsx", "modules": "src/main.ts",
    "helpers": "lib/utils.ts", "tables": "models.py", "scripts": "scripts/build.sh",
    "config": "package.json", "styles": "a.css",
    # a test file is an entry point by nature -- a runner discovers it, nothing
    # imports it -- so it must never be able to read as "coming", which is the
    # unlinked review queue. The wired rule already allows "coming" only for
    # helpers and modules; this row is what proves tests stayed out of it.
    "tests": "tests/test_thing.py",
}


@pytest.mark.parametrize("damaged,family,inbound,expected", WIRED_TABLE)
def test_wired_truth_table(damaged, family, inbound, expected):
    uid = _UID_BY_FAMILY[family]
    assert fam.family_of(U(uid), {}) == family
    inb = {uid: tuple(range(inbound))} if inbound else {}
    m = _model(edges_damaged=damaged, included_by=inb)
    assert fam.wired(U(uid), m) == expected


def test_only_helpers_and_modules_can_ever_be_coming():
    for key in fam.KEYS:
        if key in ("helpers", "modules"):
            continue
        uid = _UID_BY_FAMILY[key]
        m = _model(edges_damaged=False)
        assert fam.wired(U(uid), m) != "coming"


def test_edges_damaged_forces_partial_for_every_unit():
    for key in fam.KEYS:
        uid = _UID_BY_FAMILY[key]
        m = _model(edges_damaged=True, included_by={uid: (1, 2, 3)})
        assert fam.wired(U(uid), m) == "partial"


def test_wired_family_param_defaults_to_the_old_re_derived_behavior():
    for key in fam.KEYS:
        uid = _UID_BY_FAMILY[key]
        m = _model(edges_damaged=False)
        assert fam.wired(U(uid), m) == fam.wired(U(uid), m, None)


def test_wired_honors_a_given_family_over_re_deriving_one():
    # Given a family, `wired` must use it and never re-derive one with
    # `family_of(unit, None)`, which ignores any route fact -- so a unit whose
    # filename carries no route-y stem but DOES carry a route fact (rule
    # 1a) would be treated as "modules" internally even though the
    # caller's own families_in_use(units, routes) bucketed it "routes".
    uid = "blueprints/admin.py"
    routes = {uid: (("GET", "/admin"),)}
    key = fam.family_of(U(uid), routes)
    assert key == "routes"
    assert fam.family_of(U(uid), None) == "modules"
    m = _model(edges_damaged=False)
    # no family given -> re-derives route-blind -> modules -> not an entry
    # family with zero inbound -> "coming"
    assert fam.wired(U(uid), m) == "coming"
    # the real bucketed key given -> "routes" is an entry family -> "live"
    assert fam.wired(U(uid), m, key) == "live"


def test_wired_reads_a_configured_scripts_folder_as_a_built_in_one():
    # A folder the scan config names under script_dirs is a scripts folder
    # like a built-in one, so its unit with no inbound edge is an entry point
    # by nature and reads "live" when wired re-derives the family itself.
    m = _model(edges_damaged=False)
    assert fam.wired(U("bin/x.py"), m) == "live"
    assert fam.wired(U("lantern/x.py"), m) == "coming"
    assert fam.wired(U("lantern/x.py"), m, script_dirs=["lantern"]) == "live"
    assert fam.wired(U("lantern/x.py"), m, script_dirs="lantern") == "live"


def test_letter_pigment_name_href_family_fall_back_without_raising():
    assert fam.letter("nope") == "?"
    assert fam.pigment("nope") == "#475569"
    assert fam.name("nope") == "nope"
    assert fam.href_family("routes") == "/library?f=routes"


def test_families_module_imports_nothing():
    src = (ROOT / "ambitgraph" / "families.py").read_text(encoding="utf-8")
    tree = ast.parse(src, filename="families.py")
    for node in ast.walk(tree):
        assert not isinstance(node, (ast.Import, ast.ImportFrom)), ast.dump(node)


# ===========================================================================
# The nine definitions -- one plain-English sentence per family, shown on
# that family's own board so a reader who clicked a tile learns why these
# files are grouped together.
# ===========================================================================


def test_every_family_carries_a_definition_and_no_definition_names_an_unknown_family():
    """Checks the two sets against each other in BOTH directions, then
    checks each sentence is something a reader can learn from.

    Both directions, because each gap fails silently rather than loudly. A
    family with no definition renders a board that never says what it is
    for. A definition keyed to a name no family carries is a sentence no
    reader can ever reach, and it rots unnoticed because nothing renders it.

    This is the shape ENTRY_FAMILIES already taught the taxonomy: a POSITIVE
    list, where a missing key does not raise -- it quietly changes what the
    page claims about every file in that family.
    """
    assert set(fam.DEFINITIONS) == set(fam.KEYS)
    for key in fam.KEYS:
        sentence = fam.definition(key)
        assert sentence and sentence.strip(), key
        # A definition that only repeats the display name explains nothing:
        # "Helpers" is a label a reader can already see in the title.
        assert sentence.strip().lower() != fam.name(key).strip().lower(), key


def test_definition_falls_back_without_raising_like_every_other_accessor():
    """An unknown key returns the empty string, so a board for a family this
    table has not heard of renders no sentence rather than raising mid-page
    -- the posture letter/pigment/name/href_family already take."""
    assert fam.definition("nope") == ""


# Each row: the family, a uid the cascade GIVES to it (so that family's
# definition describes this file), and a uid whose name or folder makes it
# LOOK like a member while an EARLIER rule claims it (so the definition must
# not describe this one). Every pair below is already pinned by the golden
# table above, except the two noted.
#
# ⚠ WHAT THIS PINS, AND WHAT IT CANNOT. It pins the CLASSIFICATION each
# definition restates, never the sentence's words -- prose cannot be checked
# by assertion. Reorder the cascade so a near-miss lands in the family beside
# it and this reddens, which is exactly the event that turns a true
# definition into a false one. A sentence that was badly worded from the
# start is caught by a reader, not here; that is this test's blind spot and
# naming it is part of the test.
DEFINITION_WITNESSES = (
    ("routes", "app/api/chat/route.ts", "src/app/routes/article/article.model.ts"),
    ("pages", "pages/index.tsx", "tests/templates/simple_template.html"),
    ("modules", "src/flask/app.py", "app/helpers.py"),
    ("helpers", "lib/utils.ts", "lib/models/llm/llm-list.ts"),
    ("tables", "db/chats.ts", "tests/static/config.json"),
    ("scripts", ".devcontainer/on-create-command.sh", ".github/workflows/tests.yaml"),
    ("config", "package.json", "tests/static/config.json"),
    # NOT from the golden table: a stylesheet living under a tests directory.
    # The test rule sits above the extension rules, so it is a fixture, not a
    # stylesheet the product ships.
    ("styles", "frontend/src/index.css", "tests/fixtures/theme.css"),
    # NOT from the golden table: a script that RUNS tests is not a test. The
    # `test_` prefix carries its underscore for the same reason.
    ("tests", "tests/conftest.py", "scripts/run-tests.sh"),
)


@pytest.mark.parametrize("key,describes,must_not_claim", DEFINITION_WITNESSES,
                          ids=[r[0] for r in DEFINITION_WITNESSES])
def test_a_family_definition_is_pinned_to_the_classification_it_describes(
        key, describes, must_not_claim):
    assert fam.family_of(U(describes), {}) == key
    assert fam.family_of(U(must_not_claim), {}) != key


def test_the_fallback_family_definition_cannot_name_a_purpose():
    """Logic is where a unit lands when no earlier rule claimed it, so its
    members share no purpose and any definition naming one would be false.

    Pinned by the members themselves rather than by reading the sentence: a
    changelog, an application entry point and a data-access module all land
    here together. A definition saying "the application's business logic"
    would be false about the changelog on the very first board a reader
    opens.
    """
    heterogeneous = ("CHANGES.rst", "src/flask/app.py", "backend/app/crud.py")
    for uid in heterogeneous:
        assert fam.family_of(U(uid), {}) == "modules", uid
    # The sentence must not borrow the display name's suggestion of purpose.
    assert "business logic" not in fam.definition("modules").lower()
