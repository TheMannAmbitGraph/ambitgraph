"""The Scripts family's folder rule: three generic names built in, any others configured.

A file below a folder named scripts, bin or tools is a script unless an
earlier rule of the cascade claims it. Those three names are the whole
built-in list. A code base whose own scripts live in a folder of another name
lists that name under `script_dirs` in its scan configuration; the scan
records the configuration in its run's scan.json, and the page's data builder
hands the list to `family_of`.

The pins:
  * each built-in name makes a file a script, at any depth and in any case;
    an earlier rule still wins over it and a later rule does not;
  * the six rules read before the Scripts rule are read in one fixed order;
  * the README's paragraph on the family gives a true example of an earlier
    rule, and names the config file the map writes for itself;
  * the built-in list is exactly the three generic names;
  * a configured name makes its files scripts and an unconfigured one does
    not, with the same depth, case and cascade behaviour as a built-in name;
  * the configuration refuses a `script_dirs` value that is not a list of
    folder names, the way it refuses its other wrong-shaped lists;
  * a real scan carries the configured list through scan.json to the page's
    data, and a run that records no list is classified by the built-in names
    alone;
  * the list is outside the hash a run records for its configuration and
    outside the comparison that lets a run reuse a baseline's results.
"""
import json
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

import pytest

from ambitgraph import families as fam
from ambitgraph import pipeline
from ambitgraph.config import ScanConfig
from ambitgraph.omniscient_next import build_data

# the invented folder name a code base configures as a scripts folder
CONFIGURED = "lantern"


def U(uid):
    """A unit carrying only a uid, the shape family_of reads.

    @param uid: the unit's repository-relative path (str)
    @return: the unit (SimpleNamespace)
    """
    return SimpleNamespace(uid=uid)


# Each row: a uid and the family the cascade gives it with no configuration.
BUILT_IN = (
    ("scripts/build.py", "scripts"),
    ("bin/release.py", "scripts"),
    ("tools/generate.py", "scripts"),
    # any depth: a folder segment, wherever it sits
    ("service/bin/run.py", "scripts"),
    ("packages/app/tools/lint_all.py", "scripts"),
    # any case: the rule reads the lowercased uid
    ("Tools/Generate.py", "scripts"),
    # an earlier rule still wins: tests, a route file's name, tables, styles, then config
    ("tools/tests/check.py", "tests"),
    ("scripts/test_login.py", "tests"),
    ("scripts/routes.py", "routes"),
    ("bin/middleware.py", "routes"),
    ("bin/schema.py", "tables"),
    ("scripts/print.css", "styles"),
    ("tools/settings.json", "config"),
    # a basename is never a folder segment
    ("tools.py", "modules"),
    ("app/bin.py", "modules"),
    # a shell file is a script by its extension, whatever its folder is called,
    # unless an earlier rule claims it
    ("deploy/run.sh", "scripts"),
    ("tests/run.sh", "tests"),
    ("db/setup.sh", "tables"),
    # a rule read after the Scripts rule does not win over it: a routes
    # folder, a page's file type, a helpers folder
    ("scripts/routes/handler.py", "scripts"),
    ("routes/scripts/handler.py", "scripts"),
    ("scripts/pages/api/handler.ts", "scripts"),
    ("tools/Card.tsx", "scripts"),
    ("bin/utils/strings.py", "scripts"),
)


@pytest.mark.parametrize("uid,expected", BUILT_IN, ids=[r[0] for r in BUILT_IN])
def test_each_built_in_scripts_folder_name_holds_its_place_in_the_cascade(uid, expected):
    assert fam.family_of(U(uid), {}) == expected


def test_the_built_in_scripts_folder_names_are_exactly_the_three_generic_ones():
    """Any other folder name is a code base's own and arrives as configuration."""
    assert fam._SCRIPT_SEGMENTS == frozenset(("scripts", "bin", "tools"))


# Each row: a uid, its family with the invented name configured, and its
# family with nothing configured.
CONFIGURED_ROWS = (
    ("lantern/rotate_logs.py", "scripts", "modules"),
    ("src/lantern/prune.py", "scripts", "modules"),
    ("Lantern/Prune.py", "scripts", "modules"),
    ("lantern/tests/check_prune.py", "tests", "tests"),
    ("lantern/urls.py", "routes", "routes"),
    ("lantern/models.py", "tables", "tables"),
    ("lantern.py", "modules", "modules"),
    ("other/prune.py", "modules", "modules"),
)


@pytest.mark.parametrize("uid,configured,unconfigured", CONFIGURED_ROWS,
                         ids=[r[0] for r in CONFIGURED_ROWS])
def test_a_configured_scripts_folder_name_acts_as_a_built_in_one(uid, configured, unconfigured):
    assert fam.family_of(U(uid), {}, script_dirs=[CONFIGURED]) == configured
    assert fam.family_of(U(uid), {}) == unconfigured
    assert fam.family_of(U(uid), {}, script_dirs=()) == unconfigured


def test_a_configured_name_written_in_capitals_matches_its_folder():
    assert fam.family_of(U("lantern/prune.py"), {},
                         script_dirs=["LanTern"]) == "scripts"


def test_a_route_fact_wins_over_a_scripts_folder_built_in_or_configured():
    """A file a framework reader found a route in is a route, whatever folder holds it."""
    assert fam.family_of(U("scripts/serve.py"), {"scripts/serve.py": [1]}) == "routes"
    assert fam.family_of(U("lantern/serve.py"), {"lantern/serve.py": [1]},
                         script_dirs=[CONFIGURED]) == "routes"


def _names_the_rule_tables_form():
    """Every file name the family rules' own tables can form, each below a folder named scripts.

    Logic: each word of each rule table of the families module is tried as a
    file's whole name, as its stem, as its extension and as a folder between
    the scripts folder and the file, so every rule keyed to a table gets a file
    it would claim.

    @return: the uids to classify (set of str)
    """
    names = set()
    for table in vars(fam).values():
        if isinstance(table, frozenset) and all(isinstance(word, str) for word in table):
            for word in table:
                names.update((f"scripts/{word}", f"scripts/{word}.py",
                              f"scripts/unit.{word}", f"scripts/{word}/unit.py"))
    return names


def _families_decided_before_scripts():
    """The families that claim some file below a scripts folder before the Scripts rule reads it.

    @return: the family keys other than scripts that such a file can land in (set of str)
    """
    reached = {fam.family_of(U(name), {}) for name in _names_the_rule_tables_form()}
    reached.add(fam.family_of(U("scripts/serve.py"), {"scripts/serve.py": [1]}))
    assert "scripts" in reached, "the probe forms no plain script, so it proves nothing"
    return reached - {"scripts"}


def _readme_paragraph_on_scripts():
    """The README paragraph that names the built-in scripts folders, as one line of text.

    @return: the paragraph with its line breaks turned to spaces (str)
    """
    readme = Path(__file__).resolve().parents[1] / "README.md"
    paragraphs = readme.read_text(encoding="utf-8").split("\n\n")
    found = [p for p in paragraphs if "`scripts`, `bin` or `tools`" in p]
    assert len(found) == 1, f"expected one README paragraph on the scripts folders, found {len(found)}"
    return " ".join(found[0].split())


# the file the README gives as one that an earlier rule claims
README_EXAMPLE = "scripts/test_login.py"


def test_the_readme_example_of_an_earlier_rule_is_one_the_cascade_reads_first():
    """The README says a file below a scripts folder is a script unless an earlier rule claims it.

    It names the tests rule as one such rule and gives a file that rule
    claims. The file must land in Tests, which is decided before Scripts, and
    it must stay out of Scripts when a framework reader finds a route in it
    too, since that rule is read earlier still. The paragraph names no family
    beside Scripts, so it states no order among the earlier rules.
    """
    labels = {key: name for key, name, *_rest in fam.FAMILIES}
    paragraph = _readme_paragraph_on_scripts()
    assert "unless a rule read before the Scripts rule claims it: the tests rule is one" in paragraph
    assert f"`{README_EXAMPLE}` is not in Scripts" in paragraph
    assert fam.family_of(U(README_EXAMPLE), {}) == "tests"
    assert "tests" in _families_decided_before_scripts()
    assert fam.family_of(U(README_EXAMPLE), {README_EXAMPLE: [1]}) == "routes"
    assert not [key for key in fam.KEYS if key != "scripts" and labels[key] in paragraph]


def test_the_rules_read_before_scripts_are_read_in_one_fixed_order():
    """Six rules are read before the Scripts rule, and each wins over the next.

    Each of the first six files fits two neighbouring rules, and the family it
    lands in names the rule that is read first. A route file's own name is
    read before Scripts; a routes folder and api below pages are read after
    it, so they do not win over a scripts folder.
    """
    # a route a framework reader found, then the tests rule
    assert fam.family_of(U("tests/serve.py"), {"tests/serve.py": [1]}) == "routes"
    # the tests rule, then a route file's own name
    assert fam.family_of(U("tests/routes.py"), {}) == "tests"
    # a route file's own name, then tables
    assert fam.family_of(U("db/routes.py"), {}) == "routes"
    # tables, then styles
    assert fam.family_of(U("models/print.css"), {}) == "tables"
    # styles, then config
    assert fam.family_of(U("theme.config.css"), {}) == "styles"
    # config, then scripts
    assert fam.family_of(U("scripts/settings.json"), {}) == "config"
    for stem in sorted(fam._ROUTE_STEMS):
        assert fam.family_of(U(f"scripts/{stem}.py"), {}) == "routes"
    for folder in sorted(fam._ROUTE_STRUCT_SEGMENTS):
        assert fam.family_of(U(f"scripts/{folder}/handler.py"), {}) == "scripts"
        assert fam.family_of(U(f"{folder}/scripts/handler.py"), {}) == "scripts"
    assert fam.family_of(U("scripts/pages/api/handler.ts"), {}) == "scripts"


def test_the_readme_names_the_config_file_the_map_writes_for_itself():
    """The README tells the reader to copy the map's own config before adding the key.

    The file name it gives is the one the map's planner writes.
    """
    from ambit_map import orchestrate  # ambit_map/orchestrate.py
    assert f"`{orchestrate.CONFIG_FILENAME}`" in _readme_paragraph_on_scripts()


def test_families_in_use_forwards_the_configured_names():
    units = [U("lantern/prune.py"), U("src/main.py")]
    out = dict(fam.families_in_use(units, {}, script_dirs=[CONFIGURED]))
    assert [u.uid for u in out["scripts"]] == ["lantern/prune.py"]
    assert [u.uid for u in out["modules"]] == ["src/main.py"]


def test_the_configuration_has_no_extra_scripts_folders_by_default():
    assert ScanConfig().script_dirs == []


def _load(tmp_path, data):
    """Write a JSON scan configuration and load it through the real loader.

    @param tmp_path: the test's temporary folder (pathlib.Path)
    @param data: the configuration's keys and values (dict)
    @return: the loaded configuration (ScanConfig)
    """
    path = tmp_path / "scan-config.json"
    path.write_text(json.dumps(data), encoding="utf-8", newline="\n")
    return ScanConfig.load(path)


def test_the_configuration_loads_a_list_of_scripts_folder_names(tmp_path):
    cfg = _load(tmp_path, {"script_dirs": [CONFIGURED, "sundry"]})
    assert cfg.script_dirs == [CONFIGURED, "sundry"]


@pytest.mark.parametrize("value", [
    CONFIGURED,                 # a bare string, not a list
    {CONFIGURED: True},         # an object
    [CONFIGURED, 3],            # a list holding a non-string
    [""],                       # an empty name
    ["   "],                    # a blank name
    ["src/lantern"],            # a path, which no single folder segment can equal
    ["src\\lantern"],           # the same path with the other separator
], ids=["string", "object", "non-string", "empty", "blank", "slash", "backslash"])
def test_the_configuration_refuses_a_scripts_folder_list_of_the_wrong_shape(tmp_path, value):
    with pytest.raises(ValueError, match="script_dirs"):
        _load(tmp_path, {"script_dirs": value})


def _write_run(tmp_path, uids, scan_record):
    """Build a run directory the page's data builder can read.

    @param tmp_path: the test's temporary folder (pathlib.Path)
    @param uids: the files the run's symbols name (list of str)
    @param scan_record: what the run's scan.json holds (dict)
    @return: the run directory (pathlib.Path)
    """
    run = tmp_path / "run-20260101T000000Z"
    (run / "results").mkdir(parents=True)
    (run / "scan.json").write_text(json.dumps(scan_record), encoding="utf-8")
    symbols = {"files": [{"uid": u, "lines": 3, "lang": "", "symbols": []}
                         for u in uids]}
    (run / "results" / "symbols.json").write_text(json.dumps(symbols),
                                                  encoding="utf-8")
    (run / "results" / "edges.json").write_text(
        json.dumps({"engine": "test", "includes": [], "calls": [],
                    "inbound": {}}), encoding="utf-8")
    return run


def _families_by_uid(run):
    """The family the page's data gives each file of a run.

    @param run: the run directory (pathlib.Path)
    @return: uid -> family key (dict)
    """
    return {n["id"]: n["fam"] for n in build_data(str(run))["nodes"]}


def test_the_page_data_reads_the_configured_names_from_the_runs_scan_record(tmp_path):
    uids = ["lantern/prune.py", "src/main.py", "bin/release.py"]
    run = _write_run(tmp_path, uids,
                     {"repo": "C:/x", "config": {"script_dirs": [CONFIGURED]}})
    assert _families_by_uid(run) == {"lantern/prune.py": "scripts",
                                     "src/main.py": "modules",
                                     "bin/release.py": "scripts"}


@pytest.mark.parametrize("scan_record", [
    {"repo": "C:/x"},
    {"repo": "C:/x", "config": {}},
    {"repo": "C:/x", "config": {"script_dirs": CONFIGURED}},
    {"repo": "C:/x", "config": {"script_dirs": [7, None]}},
    {"repo": "C:/x", "config": {"script_dirs": [CONFIGURED, 7]}},
    {"repo": "C:/x", "config": "not an object"},
], ids=["no-config", "no-key", "a-string", "no-strings", "strings-among-others", "config-not-an-object"])
def test_a_run_with_no_usable_list_is_classified_by_the_built_in_names_alone(tmp_path, scan_record):
    """A string is never read as a list of one-letter folder names, and a list that holds
    anything but strings is not read in part: none of its names is applied."""
    uids = ["lantern/prune.py", "l/prune.py", "bin/release.py"]
    run = _write_run(tmp_path, uids, scan_record)
    assert _families_by_uid(run) == {"lantern/prune.py": "modules",
                                     "l/prune.py": "modules",
                                     "bin/release.py": "scripts"}


def test_a_real_scan_carries_the_configured_names_to_the_page(tmp_path, no_git):
    repo = tmp_path / "repo"
    for relative in ("lantern/prune.py", "src/main.py"):
        path = repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("def run():\n    return 1\n", encoding="utf-8", newline="\n")
    out = tmp_path / "run"
    cfg = _load(tmp_path, {"script_dirs": [CONFIGURED]})
    pipeline.advance(repo, cfg, out, deterministic=True)
    recorded = json.loads((out / "scan.json").read_text(encoding="utf-8"))
    assert recorded["config"]["script_dirs"] == [CONFIGURED]
    assert _families_by_uid(out) == {"lantern/prune.py": "scripts",
                                     "src/main.py": "modules"}


def test_the_configured_names_move_neither_the_config_hash_nor_the_reuse_of_a_baseline(tmp_path):
    """The list changes the families on the page and nothing a scan measures.

    So a configuration that holds the key alone records the hash of one that
    holds nothing, and a run under it may reuse the results of a baseline
    scanned under the other.
    """
    from ambitgraph import symbols  # ambitgraph/symbols.py
    named = _load(tmp_path, {"script_dirs": [CONFIGURED]})
    bare = _load(tmp_path, {})
    assert named.script_dirs == [CONFIGURED] and bare.script_dirs == []
    assert symbols.config_hash(named) == symbols.config_hash(bare)
    assert pipeline._reuse_config_equal(asdict(bare), named)
