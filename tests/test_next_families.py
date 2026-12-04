"""The screen's data carries the engine's family taxonomy.

The screen does not sort a repository's files with a classifier of its own.
The answer lives in the run's data, computed once by `families.family_of`, so
the screen reads a family instead of deciding one.

The pins:
  * `data["families"]` and the engine's table agree in BOTH directions -- a
    family with no row, or a row naming no family, both fail here. Each row
    carries what a board needs: its display name, its letter, both pigments
    and its one-sentence definition.
  * every node carries `fam`, and it equals `family_of` for the near-miss
    names that the cascade's order exists to settle.
  * a route FACT from the dialect report beats the filename rules, which is
    the one part of the cascade that needs something beyond the uid.
  * a run with no dialect report still answers, by the filename rules alone.
"""
import json

from ambitgraph import families as fam
from ambitgraph.omniscient_next import build_data

# Files whose family the cascade decides by name or folder, each paired with
# the family it must land in. The near misses are the point: a test component
# is a test, not a page; a script that RUNS tests is a script; and `spec` is
# a test folder to RSpec and a specification folder to an API.
WITNESSES = (
    ("components/Button.test.tsx", "tests"),
    ("lib/dates.test.ts", "tests"),
    ("db/schema.test.sql", "tests"),
    ("tests/conftest.py", "tests"),
    ("scripts/run-tests.sh", "scripts"),
    ("bin/release", "scripts"),
    (".github/workflows/tests.yaml", "config"),
    ("package.json", "config"),
    ("api/spec/openapi.yaml", None),        # decided by the cascade, below
    ("contest.py", "modules"),
    ("latest.py", "modules"),
    ("db/chats.ts", "tables"),
    ("frontend/src/index.css", "styles"),
    ("pages/index.tsx", "pages"),
    ("lib/utils.ts", "helpers"),
    ("app/api/chat/route.ts", "routes"),
)


def _write_run(tmp_path, uids, routes=(), name="run-20260916T090000Z"):
    """Builds a run directory the screen's data builder can read.

    Steps: write one symbols row per uid, an empty edge set, the scan record,
    and -- when `routes` is given -- a dialect report whose one pack claims
    those uids as routes, in the shape orchestrate.run_dialects writes."""
    run = tmp_path / name
    (run / "results").mkdir(parents=True)
    (run / "scan.json").write_text('{"repo": "C:/x"}', encoding="utf-8")
    symbols = {"files": [{"uid": u, "lines": 3, "lang": "", "symbols": []}
                         for u in uids]}
    (run / "results" / "symbols.json").write_text(json.dumps(symbols),
                                                  encoding="utf-8")
    (run / "results" / "edges.json").write_text(
        json.dumps({"engine": "test", "includes": [], "calls": [],
                    "inbound": {}}), encoding="utf-8")
    if routes:
        report = {"v": 1, "facts": {"express": {
            "routes": [{"method": "GET", "path": "/", "uid": u, "line": 1,
                        "via": "app.get"} for u in routes]}}}
        (run / "product-dialect.json").write_text(json.dumps(report),
                                                   encoding="utf-8")
    return run


def test_the_families_table_and_the_engines_table_agree_both_ways(tmp_path):
    """Both directions, because each gap fails silently rather than loudly:
    a family with no row renders a board the screen cannot label, and a row
    naming no family is a board no run can ever fill."""
    data = build_data(str(_write_run(tmp_path, ["a.py"])))
    rows = data["families"]
    assert [r["key"] for r in rows] == list(fam.KEYS)
    for row in rows:
        key = row["key"]
        assert row["name"] == fam.name(key)
        assert row["letter"] == fam.letter(key)
        assert row["definition"] == fam.definition(key)
        assert row["pigment"]["light"] == fam.pigment(key, "light")
        assert row["pigment"]["dark"] == fam.pigment(key, "dark")


def test_every_node_carries_the_family_the_engine_gives_it(tmp_path):
    """The screen's own classifier disagreed with the engine on 53 of 784
    units of the self run; this pin is that measurement made permanent."""
    uids = [uid for uid, _family in WITNESSES]
    data = build_data(str(_write_run(tmp_path, uids)))
    for node in data["nodes"]:
        assert node["fam"] == fam.family_of(node["id"], {}), node["id"]


def test_the_near_miss_names_land_where_the_cascade_puts_them(tmp_path):
    """The witnesses whose family is fixed by the cascade's ORDER, not by
    their own extension. `api/spec/openapi.yaml` is left to the cascade
    rather than asserted here: its expected family is read from the engine
    in the test above, and this one records what a reader sees."""
    uids = [uid for uid, _family in WITNESSES]
    data = build_data(str(_write_run(tmp_path, uids)))
    got = {n["id"]: n["fam"] for n in data["nodes"]}
    for uid, expected in WITNESSES:
        if expected is not None:
            assert got[uid] == expected, (uid, got[uid])


def test_a_route_fact_beats_the_filename_rules(tmp_path):
    """The cascade's first rule reads route facts a dialect pack measured.
    `lib/utils.ts` is a helper by name; declared as a route by the pack, it
    is a way in. Without this the screen's families would answer from names
    alone and the packs' work would never reach a reader."""
    run = _write_run(tmp_path, ["lib/utils.ts", "lib/dates.ts"],
                     routes=["lib/utils.ts"])
    got = {n["id"]: n["fam"] for n in build_data(str(run))["nodes"]}
    assert got["lib/utils.ts"] == "routes"
    assert got["lib/dates.ts"] == "helpers"


def test_a_run_without_a_dialect_report_still_answers(tmp_path):
    """A report can be absent (an older run, a failed write). The families
    then come from the filename rules alone -- fewer facts, never a crash
    and never a blank family."""
    data = build_data(str(_write_run(tmp_path, ["lib/utils.ts", "a.py"])))
    got = {n["id"]: n["fam"] for n in data["nodes"]}
    assert got == {"lib/utils.ts": "helpers", "a.py": "modules"}
