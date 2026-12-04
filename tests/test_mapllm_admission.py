"""tests/test_mapllm_admission.py -- admission for the stranger languages
`ambitgraph mapllm` reads that `ambit map`/`ambit scan` still refuse. Two
layers, both pinned here:

  - the MAP layer (ambit_map/orchestrate.py): a mapllm-owned
    MAPLLM_EXTRA_INCLUDE_EXT constant and a plan()/product_config()
    pathway that widens the GENERATED product config's include_ext by
    exactly that list -- `map`'s and `scan`'s own defaults stay byte-
    untouched (test_engine_include_ext_is_duplicated_by_value_and_never_
    drifts, tests/test_map_serve.py, is unaffected by anything here).
  - the ENGINE layer (ambitgraph/pipeline.py): a ScanConfig with the SAME
    extensions admitted (duplicated by value, the established
    orchestrate.py<->config.py convention -- ambit_map never imports
    ambitgraph) produces a manifest and an extract script naming the
    admitted files, where the default config aborts outright.

A STRANGER FIXTURE MUST STAY A STRANGER. A language stops being a
stranger the moment it gains a LangSpec, and a fixture in a graduated
language proves nothing about MAPLLM_EXTRA_INCLUDE_EXT: the engine default
would carry it anyway. C and Rust each have their own LangSpec and
extractor, with ".c"/".h" and ".rs" in ENGINE_DEFAULT_INCLUDE_EXT, so the
C fixture here carries a graduated language's two claims: the default
config scans it, and the plane carries its real symbols with no
grammarless skip entry. The stranger fixture is .kt, the TERMINAL member:
Kotlin is read by the mapllm lane INSTEAD of a deterministic tier, so .kt
is not expected to gain a LangSpec.
"""
import json

import pytest

from ambit_map import orchestrate as orch
from ambitgraph.config import ScanConfig
from ambitgraph.pipeline import ScanError, advance

from conftest import write_json

# duplicated BY VALUE from ambit_map/orchestrate.py's MAPLLM_EXTRA_INCLUDE_EXT
# -- a DELIBERATE second spelling, not an import avoided: this file already
# imports ambit_map.orchestrate directly (above) for the MAP-layer/ENGINE-
# layer comparison the module docstring describes, and a test importing
# both ambitgraph and ambit_map is legal under the wall's own carve-out
# (tests/test_import_boundaries.py: "tests/ and tools/ are not shipped and
# may import anything"). The literal is retyped here anyway so the drift
# pin just below is a REAL comparison of two independently-written values,
# not an import comparing a constant to itself.
# .cpp/.hpp and .rs are not here: each has a real engine grammar and sits
# in the engine tuple. .kt/.kts are one admission with two extensions.
MAPLLM_EXTRA_INCLUDE_EXT = (".kt", ".kts")


def test_mapllm_extra_include_ext_matches_orchestrates_own_constant():
    """The drift pin for the by-value duplication above. Revert-red: change
    either list without the other and this fails."""
    assert orch.MAPLLM_EXTRA_INCLUDE_EXT == MAPLLM_EXTRA_INCLUDE_EXT


# ===========================================================================
# the MAP layer: product_config() / write_product_config() / plan()
# ===========================================================================


def test_product_config_with_no_extra_carries_no_include_ext():
    """Revert-red: unconditionally add "include_ext" to product_config()'s
    returned dict and this starts carrying a key `map`/`scan` never had."""
    assert orch.product_config() == {"exclude_dirs": list(orch.DEFAULT_EXCLUDE_DIRS)}
    assert "include_ext" not in orch.product_config()


def test_product_config_with_mapllm_extras_widens_include_ext_explicitly():
    """Revert-red: pass extra_include_ext through unioned with anything
    other than the engine's own default list and this equality fails."""
    cfg = orch.product_config(orch.MAPLLM_EXTRA_INCLUDE_EXT)
    assert cfg["include_ext"] == (list(orch.ENGINE_DEFAULT_INCLUDE_EXT)
                                  + list(orch.MAPLLM_EXTRA_INCLUDE_EXT))
    assert cfg["exclude_dirs"] == list(orch.DEFAULT_EXCLUDE_DIRS)


def test_plan_with_no_extra_include_ext_leaves_todays_generated_config_untouched(tmp_path):
    """`map`'s own call shape, byte-unchanged. Revert-red: give
    extra_include_ext a non-empty default and every existing plan() caller
    starts admitting stranger extensions it never asked for."""
    repo = tmp_path / "repo"
    repo.mkdir()
    out = tmp_path / "out"
    p = orch.plan(str(repo), out=str(out))
    assert p.include_ext == orch.ENGINE_DEFAULT_INCLUDE_EXT
    written = json.loads((out / orch.CONFIG_FILENAME).read_text(encoding="utf-8"))
    assert "include_ext" not in written


def test_plan_with_mapllm_extra_include_ext_widens_both_the_file_and_plan_include_ext(tmp_path):
    """The conductor's own pathway (an argument plan() accepts): the
    GENERATED config file on disk names the widened list explicitly, and
    Plan.include_ext (what preflight counting reads) agrees with it.
    Revert-red: thread extra_include_ext into only one of the two and this
    starts disagreeing with itself."""
    repo = tmp_path / "repo"
    repo.mkdir()
    out = tmp_path / "out"
    p = orch.plan(str(repo), out=str(out), extra_include_ext=orch.MAPLLM_EXTRA_INCLUDE_EXT)
    expected = tuple(orch.ENGINE_DEFAULT_INCLUDE_EXT) + tuple(orch.MAPLLM_EXTRA_INCLUDE_EXT)
    assert p.include_ext == expected
    written = json.loads((out / orch.CONFIG_FILENAME).read_text(encoding="utf-8"))
    assert written["include_ext"] == list(expected)


def test_plan_never_widens_a_customer_supplied_config(tmp_path):
    """A --config the caller supplied stays VERBATIM regardless of
    extra_include_ext -- mapllm admission is a GENERATED-config pathway
    only, never a silent rewrite of a file the caller already controls.
    Revert-red: widen a customer config's include_ext too, and the file on
    disk stops matching what was explicitly written to it."""
    repo = tmp_path / "repo"
    repo.mkdir()
    out = tmp_path / "out"
    cfg_path = tmp_path / "my-config.json"
    write_json(cfg_path, {"include_ext": [".py"]})
    p = orch.plan(str(repo), out=str(out), config=str(cfg_path),
                  extra_include_ext=orch.MAPLLM_EXTRA_INCLUDE_EXT)
    assert p.include_ext == (".py",)
    assert json.loads(cfg_path.read_text(encoding="utf-8")) == {"include_ext": [".py"]}


def test_the_existing_engine_default_include_ext_equality_pin_is_unaffected():
    """A live re-check of tests/test_map_serve.py's own canary
    (test_engine_include_ext_is_duplicated_by_value_and_never_drifts) --
    mapllm admission never changes it. Revert-red:
    fold MAPLLM_EXTRA_INCLUDE_EXT into ENGINE_DEFAULT_INCLUDE_EXT itself
    and this equality breaks."""
    assert orch.ENGINE_DEFAULT_INCLUDE_EXT == tuple(ScanConfig().include_ext)


# ===========================================================================
# the ENGINE layer: a pure-stranger repo, admitted only under mapllm's own
# config -- beside a pure-C repo, admitted by the engine default
# ===========================================================================


@pytest.fixture
def c_repo(tmp_path):
    """A tiny repo whose ONLY source file is .c. C is a first-class
    admitted language, so this fixture serves a graduated language's two
    claims below."""
    root = tmp_path / "c_repo"
    root.mkdir()
    (root / "main.c").write_text(
        "int add(int a, int b) {\n  return a + b;\n}\n", encoding="utf-8")
    return root


@pytest.fixture
def kotlin_repo(tmp_path):
    """The refusal fixture, aimed at the TERMINAL stranger: .kt is a
    MAPLLM_EXTRA_INCLUDE_EXT member and nothing ScanConfig's own default
    admits, and it is not expected to stop being one (see the module
    docstring)."""
    root = tmp_path / "kotlin_repo"
    root.mkdir()
    (root / "main.kt").write_text("fun main() {}\n", encoding="utf-8")
    # BOTH extensions of the one admission. A fixture carrying only .kt would
    # let an admission of .kt that forgot .kts pass here -- and the two are
    # admitted together because a missing extension goes
    # UNMANIFESTED rather than reported-skipped, which is exactly the kind of
    # absence a fixture that never contains the file cannot notice.
    (root / "build.gradle.kts").write_text(
        'tasks.register("hello") { }\n', encoding="utf-8"
    )
    return root


def test_under_todays_default_config_a_pure_c_repo_now_scans(
        c_repo, no_git, tmp_path):
    """A pure-C repo under the engine's own default config: C has a real
    LangSpec, and ".c"/".h" are ENGINE_DEFAULT_INCLUDE_EXT members, so the
    default config carries this repo through to "awaiting extract" with
    main.c in the manifest, no mapllm widening involved.

    Revert-red: remove ".c"/".h" from langs.ENGINE_DEFAULT_INCLUDE_EXT
    (the hand-written admission tuple config.py's own default derives
    from) and the reverted code raises ScanError("no scannable files")
    here, where this fixture expects a manifest naming main.c."""
    cfg = ScanConfig()
    out = tmp_path / "scan"
    r = advance(c_repo, cfg, out)
    assert r["status"] == "awaiting" and r["stage"] == "extract"
    inventory = json.loads((out / "inventory.json").read_text(encoding="utf-8"))
    assert "main.c" in {m["path"] for m in inventory["manifest"]}


def test_under_todays_default_config_a_pure_stranger_repo_still_refuses(
        kotlin_repo, no_git, tmp_path):
    """The refusal, on a language that IS still a stranger. `map`/`scan`
    must not silently
    start admitting a mapllm-only extension: the widening stays a
    mapllm-only copy threaded through orchestrate.py, never a change to
    ScanConfig's own default.

    Revert-red: fold MAPLLM_EXTRA_INCLUDE_EXT into the engine default
    include_ext and this stops raising."""
    cfg = ScanConfig()
    out = tmp_path / "scan"
    with pytest.raises(ScanError, match="no scannable files"):
        advance(kotlin_repo, cfg, out)


def test_under_mapllm_admission_a_pure_stranger_repo_produces_a_manifest_and_an_extract_script(
        kotlin_repo, no_git, tmp_path):
    """The claim is about the chosen VALUES: MAPLLM_EXTRA_INCLUDE_EXT (the
    chosen stranger-extension list -- the module's own copy, drift-pinned
    against orch.MAPLLM_EXTRA_INCLUDE_EXT by
    test_mapllm_extra_include_ext_matches_orchestrates_own_constant
    above) is SUFFICIENT, when applied to a real ScanConfig, to carry a
    pure-stranger repo through the real engine to "awaiting extract"
    with the file in both the manifest and the emitted script. The test
    builds `cfg.include_ext` by hand and calls straight into
    ambitgraph.pipeline.advance(), so it verifies those values end-to-end
    through the engine's own config-driven admission, not that machinery
    itself.

    The fixture is .kt because a language with a LangSpec passes on the
    engine default alone, proving nothing about this list; Kotlin is read
    by the mapllm lane rather than a deterministic tier, so .kt is not
    expected to gain a LangSpec.
    Revert-red: change MAPLLM_EXTRA_INCLUDE_EXT to a list that does not
    include ".kt" and this repo goes back to raising ScanError, the same
    refusal the sibling test above pins."""
    cfg = ScanConfig()
    cfg.include_ext = list(cfg.include_ext) + list(MAPLLM_EXTRA_INCLUDE_EXT)
    out = tmp_path / "scan"
    r = advance(kotlin_repo, cfg, out)
    assert r["status"] == "awaiting" and r["stage"] == "extract"

    inventory = json.loads((out / "inventory.json").read_text(encoding="utf-8"))
    manifest_paths = {m["path"] for m in inventory["manifest"]}
    assert "main.kt" in manifest_paths
    assert "build.gradle.kts" in manifest_paths

    script = (out / "pending" / "extract.workflow.js").read_text(encoding="utf-8")
    assert "main.kt" in script
    assert "build.gradle.kts" in script


def test_a_pure_c_repo_gets_a_read_symbol_plane_and_no_grammarless_skip(
        c_repo, no_git, tmp_path):
    """The plane carries the C file's real definitions, and the *.c glob
    is ABSENT from the grammarless skip list: C has a grammar, so a skip
    entry would disclaim coverage the run actually has.

    C's real gaps (macros, K&R headers, indented definitions, anonymous
    type bodies, declaration-only files) are disclosed as named
    BLIND_SENTENCES entries, tagged for the C language, and langs.py's c
    LangSpec's own disclosure_ref points at them.

    Revert-red: unbind extract_c_symbols from symbols._EXTRACTORS (or
    put the .c/.h entries back in _GRAMMARLESS_BLANK_CONFIG so
    lang_for_ext returns None for them) and the reverted code returns
    row["symbols"] == [] with a {"glob": "*.c"} skip entry, where this
    fixture expects the `add` definition and no such entry."""
    cfg = ScanConfig()
    out = tmp_path / "scan"
    advance(c_repo, cfg, out)
    sym = json.loads((out / "results" / "symbols.json").read_text(encoding="utf-8"))
    row = next(f for f in sym["files"] if f["uid"] == "main.c")
    assert row["lang"] == "c"
    assert [(s["name"], s["kind"]) for s in row["symbols"]] == [("add", "function")]
    assert not any(entry.get("glob") == "*.c"
                   for entry in sym["coverage"]["skipped"])
