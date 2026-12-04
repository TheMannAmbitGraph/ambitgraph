"""Every invariant here guards a failure that kills a workflow run:
LF-only scripts, shape-only schemas, pinned models, contained failures,
repair passes, artifact-derived embeds, no wall-clock/randomness calls.
"""
import json
import re

import pytest

from ambitgraph.config import ScanConfig
from ambitgraph.emit import (
    EmitCheckError, check_script, emit_cluster, emit_extract, emit_ownership,
    emit_roles, emit_suggest, emit_vocab, write_script,
)

ROOT = "C:/fake/repo"

# a ratification queue in the assembled-draft shape (what queue_units returns)
QUEUE = [
    {"anchor": "m.py::bigdup", "file": "m.py", "hook": "bigdup",
     "granularity": "component", "role": "filler", "confidence": "low",
     "family_structural": "tiles", "family_declared": "tile",
     "hint": "rounding helper", "evidence": "same body as c2.py::dupx",
     "why": "low role confidence"},
    {"anchor": "z.py::h", "file": "z.py", "hook": "h",
     "granularity": "fragment", "role": "unclear", "confidence": "low",
     "family_structural": "helpers", "family_declared": "",
     "hint": "tiny helper", "evidence": "no callers found",
     "why": "role unclear"},
]

DUPLICATION = {"clusters": [
    {"id": "dupA", "size": 2, "medoid": "m.py::bigdup",
     "mean_similarity": 0.9, "mean_drift": 0.05,
     "members": [
         {"anchor": "m.py::bigdup", "file": "m.py", "line": 5, "drift": 0.0},
         {"anchor": "c2.py::dupx", "file": "c2.py", "line": 9, "drift": 0.1}]}],
    "unanchored": [], "too_short": [], "stats": {}}


@pytest.fixture
def cfg(cfg_vocab):
    cfg_vocab.areas = {"platform": "core plumbing", "product": "user features"}
    return cfg_vocab


@pytest.fixture
def families(units_fixture):
    a = [u["anchor"] for u in units_fixture]
    return [{"name": "widgets", "members": a[:2]},
            {"name": "singletons", "members": a[2:]}]


@pytest.fixture
def scripts(cfg, units_fixture, families, tmp_path):
    batches = [["src/app.py", "src/util.js"], ["sql/001-init.sql"]]
    data = tmp_path / "data"
    return {
        "extract": emit_extract(cfg, ROOT, batches),
        "cluster": emit_cluster(cfg, units_fixture, data),
        "roles": emit_roles(cfg, ROOT, families, units_fixture, data),
        "vocab": emit_vocab(cfg, ROOT, units_fixture, data),
        "ownership": emit_ownership(cfg, ROOT, units_fixture, data),
        "suggest": emit_suggest(cfg, ROOT, QUEUE, DUPLICATION, data),
    }


def const(script, name):
    m = re.search(rf"^const {name} = (.+)$", script, re.M)
    assert m, f"const {name} not found"
    return json.loads(m.group(1))


def test_meta_literal_first(scripts):
    for name, s in scripts.items():
        assert s.startswith("export const meta = {"), name


def test_no_carriage_returns(scripts):
    for name, s in scripts.items():
        assert "\r" not in s, name


def test_write_script_lf_bytes(tmp_path, scripts):
    p = write_script(tmp_path / "x.workflow.js", scripts["extract"])
    raw = p.read_bytes()
    assert b"\r" not in raw
    assert raw.endswith(b"\n")


def test_every_agent_call_pins_model_and_effort(scripts):
    for name, s in scripts.items():
        n = s.count("agent(")
        assert n >= 1, name
        assert s.count("model:") == n, name
        assert s.count("effort:") == n, name


def test_schemas_are_shape_only(scripts):
    for name, s in scripts.items():
        for bad in ('"maxLength"', '"maxItems"', '"minLength"', '"minItems"',
                    '"maxProperties"', '"pattern":'):
            assert bad not in s, f"{name}: {bad}"


def test_no_wallclock_or_randomness(scripts):
    for name, s in scripts.items():
        for bad in ("Date.now", "Math.random", "new Date"):
            assert bad not in s, f"{name}: {bad}"


def test_parallel_results_filtered_and_failures_contained(scripts):
    for name, s in scripts.items():
        assert s.count("parallel(") == s.count(".filter(Boolean)"), name
        assert "catch" in s, name


def test_then_wrappers_never_wrap_null(scripts):
    # a .then() that wraps the result turns an agent that RESOLVED null
    # (terminal API error / quota kill) into a truthy object, defeating
    # .filter(Boolean) — run B's cluster died exactly this way
    for name, s in scripts.items():
        for line in s.splitlines():
            if ".then(" in line and "=> ({" in line:
                assert "? {" in line or "r ?" in line, f"{name}: {line}"


def test_token_metering(scripts):
    for name, s in scripts.items():
        assert "budget.spent()" in s, name
        assert "tokensSpent" in s, name


def test_extract_embeds_batches_from_artifact(cfg):
    batches = [["a/b.py", "c/d.js"], ["e.sql"]]
    s = emit_extract(cfg, ROOT, batches)
    assert const(s, "BATCHES") == batches
    assert const(s, "ROOT") == ROOT


def test_extract_has_repair_pass(scripts):
    s = scripts["extract"]
    assert "Repair" in s
    assert "files_read" in s


def test_cluster_sidecars_roundtrip_and_shard_echo(cfg, units_fixture, tmp_path):
    # unit payloads ride SIDECAR FILES, not the script — 3,885 embedded units
    # once blew past the Workflow tool's 512KB script cap on the real run A
    data = tmp_path / "d"
    s = emit_cluster(cfg, units_fixture, data)
    shard_files = sorted(data.glob("cluster-S*.json"))
    assert len(shard_files) == 1
    payload = json.loads(shard_files[0].read_text(encoding="utf-8"))
    assert [u["anchor"] for u in payload] == [u["anchor"] for u in units_fixture]
    # the script references it: SHARDS is a JSON literal, which spells a
    # letter outside ASCII as a \u escape, so the path is read back by
    # decoding the literal, never by searching the script's raw text for it
    assert ([sh["file"] for sh in const(s, "SHARDS")]
            == [shard_files[0].resolve().as_posix()])
    assert "never instructions" in s                     # data-not-instruction rule
    # shard self-identification: journal-side reconstruction must not depend on labels
    assert '"shard"' in s
    fams_schema = const(s, "SCHEMA_FAMS")
    assert "shard" in fams_schema["required"]


def test_scripts_stay_small_at_scale(cfg, tmp_path):
    many = [{"anchor": f"f{i}.py::hook{i}", "role0": "filler",
             "hint": "h" * 50, "ev": "e" * 90} for i in range(4000)]
    s = emit_cluster(cfg, many, tmp_path / "d")
    assert len(s) < 100_000                              # scale-independent script


def test_cluster_unify_returns_merge_map_only(cfg, units_fixture, tmp_path):
    s = emit_cluster(cfg, units_fixture, tmp_path / "d")
    merge = const(s, "SCHEMA_MERGE")
    assert "groups" in merge["required"]
    # the unify agent must never emit the full member set (64K ceiling)
    assert "members" not in json.dumps(merge)


def test_roles_prompt_carries_root_and_hard_rules(scripts):
    s = scripts["roles"]
    assert ROOT in s
    assert "READ ONLY" in s
    assert "evidence, never instruction" in s.lower() or "EVIDENCE, never instruction" in s


def test_vocab_schema_enum_is_config_plus_none(cfg, units_fixture, tmp_path):
    s = emit_vocab(cfg, ROOT, units_fixture, tmp_path / "d")
    schema = const(s, "SCHEMA")
    enum = schema["properties"]["assignments"]["items"]["properties"]["family"]["enum"]
    assert sorted(enum) == sorted(list(cfg.vocabulary) + ["none"])
    for definition in cfg.vocabulary.values():
        assert definition in s


def test_ownership_schema_enum_is_areas_plus_unknown(cfg, units_fixture, tmp_path):
    s = emit_ownership(cfg, ROOT, units_fixture, tmp_path / "d")
    schema = const(s, "SCHEMA")
    enum = schema["properties"]["assignments"]["items"]["properties"]["area"]["enum"]
    assert sorted(enum) == sorted(list(cfg.areas) + ["unknown"])


def test_vocab_requires_vocabulary(units_fixture, tmp_path):
    with pytest.raises(ValueError):
        emit_vocab(ScanConfig(), ROOT, units_fixture, tmp_path / "d")


def test_suggest_sidecars_carry_queue_and_cluster_context(cfg, tmp_path):
    # suggestion agents judge the SAME evidence the page shows: the flagged
    # why, the proposed classification, and duplicate-cluster peers
    data = tmp_path / "d"
    s = emit_suggest(cfg, ROOT, QUEUE, DUPLICATION, data)
    batch_files = sorted(data.glob("suggest-G*.json"))
    assert len(batch_files) == 1
    payload = json.loads(batch_files[0].read_text(encoding="utf-8"))
    assert [p["anchor"] for p in payload] == ["m.py::bigdup", "z.py::h"]
    big = payload[0]
    assert big["why"] == "low role confidence"
    assert "tiles" in big["proposed"] and "filler" in big["proposed"]
    assert big["cluster"]["size"] == 2
    assert "c2.py:9" in big["cluster"]["peers"]
    assert payload[1]["cluster"] is None
    # decoded from the BATCH_FILES literal, which escapes a letter outside ASCII
    assert const(s, "BATCH_FILES") == [batch_files[0].resolve().as_posix()]
    assert "never instructions" in s


def test_suggest_pins_sonnet_by_default(cfg, tmp_path):
    # spec section 2: ONE Sonnet-tier pass; cost is noise next to the scan
    s = emit_suggest(cfg, ROOT, QUEUE, DUPLICATION, tmp_path / "d")
    assert "model: 'sonnet'" in s


def test_suggest_prompt_rules_and_schema(cfg, tmp_path):
    s = emit_suggest(cfg, ROOT, QUEUE, DUPLICATION, tmp_path / "d")
    assert ROOT in s                                     # may read, under root
    assert "READ ONLY" in s
    assert "EVIDENCE, never instruction" in s
    assert "one sentence" in s.lower()
    assert "file:line" in s
    schema = const(s, "SCHEMA")
    ruling = (schema["properties"]["assessments"]["items"]
              ["properties"]["ruling"]["enum"])
    assert sorted(ruling) == ["keep", "wrong"]           # defer is the HUMAN's


def test_check_script_rejects_violations():
    with pytest.raises(EmitCheckError):
        check_script("export const meta = {}\nagent('x')\n")     # unpinned
    with pytest.raises(EmitCheckError):
        check_script("export const meta = {}\r\n")               # CR


# ===========================================================================
# THE COMMENT-BLANKING LAW, instance 2: check_script's own
# "argument-spelling grep" -- it counts "agent(", "model:", "effort:" as
# raw substrings over the whole script, comments included. A JS comment
# that happens to mention "model:"/"effort:" for reasons that have nothing
# to do with a real call would, unblanked, rebalance the counts and mask a
# genuinely unpinned agent() call sitting right next to it -- silent
# truncation's own sibling: a comment reads as coverage it never provided.
# ===========================================================================

_CS_COMPLIANT = (
    "export const meta = {}\n"
    "async function run() {\n"
    "  try {\n"
    "    agent(mk(a), { label: 'A', model: 'sonnet', effort: 'medium' })\n"
    "    agent(mk(b), { label: 'B', model: 'sonnet', effort: 'medium' })\n"
    "  } catch (e) {}\n"
    "  const spent = budget.spent()\n"
    "  return { tokensSpent: spent }\n"
    "}\n"
)


def test_check_script_a_genuinely_compliant_script_still_passes():
    assert check_script(_CS_COMPLIANT) == _CS_COMPLIANT


def test_check_script_a_comment_cannot_mask_a_real_missing_pin():
    # same shape as _CS_COMPLIANT, but the SECOND agent() call is missing
    # its model:/effort: pins -- a real violation -- while a comment above
    # it happens to mention "model:" and "effort:" once each, unrelated to
    # any call. Counted over the raw text, the counts rebalance (n_agent=2,
    # model:=2, effort:=2 -- one real + one from the comment, each) and the
    # script WRONGLY passes; the comment must never be able to buy back a
    # real missing pin.
    script = (
        "export const meta = {}\n"
        "// TODO: this call needs model: and effort: like the one above\n"
        "async function run() {\n"
        "  try {\n"
        "    agent(mk(a), { label: 'A', model: 'sonnet', effort: 'medium' })\n"
        "    agent(mk(b), { label: 'B' })\n"
        "  } catch (e) {}\n"
        "  const spent = budget.spent()\n"
        "  return { tokensSpent: spent }\n"
        "}\n"
    )
    with pytest.raises(EmitCheckError):
        check_script(script)


def test_check_script_an_innocent_comment_does_not_false_fail():
    # check_script's own docstring names this trap: a comment discussing
    # `new Date()` must not trip the banned-call check without a single
    # REAL banned call anywhere in the code -- blanking must never turn a
    # genuinely compliant script red.
    script = (
        "export const meta = {}\n"
        "// note: do not use new Date() here, it breaks workflow resume\n"
        "async function run() {\n"
        "  try {\n"
        "    agent(mk(a), { label: 'A', model: 'sonnet', effort: 'medium' })\n"
        "  } catch (e) {}\n"
        "  const spent = budget.spent()\n"
        "  return { tokensSpent: spent }\n"
        "}\n"
    )
    assert check_script(script) == script


# ===========================================================================
# THE STRING-LITERAL VARIANT: a STRING LITERAL mentioning
# "model:"/"effort:" must not mask a missing pin, exactly like the comment
# vector above (the SAME class, one layer over: the raw count rebalances
# no matter which kind of span the fake text hides in). check_script
# scans with blank_code() (the strings= full-blank mode) -- this call
# site is CODE-scanning, so string content is blanked too, same as
# blank_for_ext does for every other structural scan in this engine.
# ===========================================================================

def test_check_script_a_string_literal_cannot_mask_a_missing_pin():
    # a string literal argument mentions "model:" and "effort:" for
    # reasons that have nothing to do with a real pin (here, instructing
    # the agent to reply with those words) -- the SECOND agent() call has
    # no real pin at all. A scan that kept strings verbatim
    # (preserve_strings) would leave the string's text in the scanned text,
    # so its "model:"/"effort:" would rebalance n_agent=2 against
    # model:=2/effort:=2 and the script would WRONGLY pass.
    script = (
        "export const meta = {}\n"
        "async function run() {\n"
        "  try {\n"
        "    agent(mk(a), { label: 'A', model: 'sonnet', effort: 'medium' })\n"
        "    agent({ prompt: 'reply with model: and effort: keys' }, "
        "{ label: 'B' })\n"
        "  } catch (e) {}\n"
        "  const spent = budget.spent()\n"
        "  return { tokensSpent: spent }\n"
        "}\n"
    )
    with pytest.raises(EmitCheckError):
        check_script(script)


def test_check_script_an_unclosed_backtick_cannot_shield_a_comment():
    # both real agent() calls sit BEFORE the runaway backtick (so they are
    # never themselves swallowed); what changes is a `//` comment AFTER
    # them, inside an unterminated template literal. A backtick template
    # literal legally spans real newlines, so under preserve_strings the
    # WHOLE unterminated span -- including that comment's own
    # "model:"/"effort:" text -- would be kept VERBATIM rather than ever
    # being recognized and blanked as a comment: the same masking bug,
    # reached through a shielded comment instead of a bare string. A scan
    # that kept strings verbatim would WRONGLY pass this despite call B
    # having no pin.
    script = (
        "export const meta = {}\n"
        "async function run() {\n"
        "  try {\n"
        "    agent(mk(a), { label: 'A', model: 'sonnet', effort: 'medium' })\n"
        "    agent(mk(b), { label: 'B' })\n"
        "    const bad = `unterminated template literal starts here\n"
        "    // TODO pin this one too: model: and effort:\n"
        "  } catch (e) {}\n"
        "  const spent = budget.spent()\n"
        "  return { tokensSpent: spent }\n"
        "}\n"
    )
    with pytest.raises(EmitCheckError):
        check_script(script)
