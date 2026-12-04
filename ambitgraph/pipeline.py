"""The scan is a resumable state machine over the --out directory.

Deterministic stages run in-process. Each LLM stage emits a self-contained
workflow script into pending/ and the scan exits "awaiting"; the operating
session runs the workflow, harvests its journal into results/<stage>.json
(`ambit harvest`), and re-runs the same scan command to advance. The scan
NEVER writes into the scanned repository.
"""
import hashlib
import json
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from . import (architecture, edges, emit, engine_identity, explain_stage,
               objects, pyshapes, responsibility, symbols)
from .duplication import build_duplication
from .harvest import harvest_cluster_delta, merge_assign_delta, merge_roles_delta
from .config import ScanConfig
from .explain import count_word
from .inventory import batch_manifest, carried_coverage_bounds, read_inventory
from .report import queue_units
from .shell_word import shell_word
from . import text_capture
from . import __version__

LLM_STAGES = ("extract", "cluster", "roles", "vocab", "ownership", "suggest")

# The ingestion contract's version discipline, copied from the
# SCHEMA_VERSION / report_from_json equality-gate idiom
# (ambit_map/dialects/contract.py:1253/1455) onto the one artifact an
# outside assistant produces (map/draft_map.json). Bump this only for a
# BREAKING shape change to the draft; a purely additive field never needs
# a bump (the same additive-tolerance law contract.py's own reader keeps).
DRAFT_SCHEMA_VERSION = 1


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class ScanError(ValueError):
    """The scan cannot proceed as invoked; the message says why."""


def _posix(p) -> str:
    return str(Path(p).resolve()).replace("\\", "/")


def _load_json(p: Path):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def _dump_json(p: Path, data) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=1), encoding="utf-8", newline="\n")
    return p


def assemble(repo, units, families, roles, vocab_result, ownership_result,
            unit_symbols: dict | None = None, producer_tool: str | None = None,
            producer_config_hash: str = "", now: str | None = None) -> dict:
    fam_of = {}
    for f in families:
        for a in f.get("members") or []:
            fam_of.setdefault(a, f["name"])
    va = (vocab_result or {}).get("assignments") or {}
    oa = (ownership_result or {}).get("assignments") or {}

    out_units = []
    for u in units:
        a = u["anchor"]
        r = roles.get(a, {})
        entry = {
            "anchor": a,
            "file": u.get("file") or a.split("::")[0],
            "hook": u.get("hook") or a.split("::")[-1],
            "granularity": u.get("granularity", ""),
            "role": r.get("role", u.get("role0", "unclear")),
            "parent": r.get("parent", ""),
            "confidence": r.get("confidence", "low"),
            "family_structural": r.get("family") or fam_of.get(a, ""),
            "hint": u.get("hint", ""),
            "evidence": u.get("ev", ""),
        }
        if vocab_result is not None:
            entry["family_declared"] = va.get(a, {}).get("family", "")
            entry["family_declared_confidence"] = va.get(a, {}).get("confidence", "")
        if ownership_result is not None:
            entry["owner_area"] = oa.get(a, {}).get("area", "")
            entry["owner_confidence"] = oa.get(a, {}).get("confidence", "")
        # One ADDITIVE optional field, outside the LLM plane above --
        # `u` (the raw extract.json unit)
        # is never mutated, only this freshly-built `entry` gains the join's
        # result.
        if unit_symbols is not None:
            entry["symbol"] = unit_symbols.get(a, {"match": "none"})
        out_units.append(entry)

    stats = {
        "units": len(out_units),
        "families": len(families),
        "roles": dict(Counter(e["role"] for e in out_units)),
    }
    if vocab_result is not None:
        stats["family_declared"] = dict(
            Counter(e["family_declared"] for e in out_units))
    if ownership_result is not None:
        stats["owner_area"] = dict(Counter(e["owner_area"] for e in out_units))
    if unit_symbols is not None:
        stats["units_without_symbol"] = sum(
            1 for e in out_units if e["symbol"].get("match") == "none")
    # __version__ (__init__.py) is the one source of truth for the version.
    # "v" joins the draft's own top-level
    # keys, the same copy source cited above.
    draft = {"v": DRAFT_SCHEMA_VERSION, "repo": _posix(repo),
            "engine": f"ambitgraph {__version__}",
            "units": out_units, "families": families, "stats": stats}
    # A runtime content fingerprint over the executing package's own module
    # bytes, stamped alongside `engine` -- __version__ can stay unchanged
    # even when module bytes change, so the version alone cannot identify a
    # build. engine_commit is best-effort and informational only, never
    # the comparison key.
    fp = engine_identity.compute_fingerprint()
    draft["engine_fingerprint"] = fp
    if fp is None:
        # honest absence, never a guess -- the same explicit shape as
        # baseline_engine_fingerprint_absent
        draft["engine_fingerprint_absent"] = True
    commit = engine_identity.compute_commit()
    if commit:
        draft["engine_commit"] = commit
    # The REQUIRED producer record: the ratify.py `decided_by` precedent
    # ("a record that does not name who produced it and how is not a
    # record") applied to the one artifact an outside assistant produces.
    # THE SENTINEL COLLISION: a written "unrecorded" sentinel is itself a
    # non-empty string, indistinguishable from a REAL
    # tool literally named "unrecorded" by the time a reader (judged.py)
    # only ever asks "is producer.tool a non-empty string?" -- rendering
    # would then show "Judged by Unrecorded" on every ordinary run of our
    # own pipeline that never named a producer. THE WRITER OMITS instead:
    # "tool" is written ONLY when a real, non-blank name was actually
    # given (stripped first -- whitespace-only is the same absence as
    # missing entirely). The producer object still ALWAYS exists (this
    # key is additive, never load-bearing for the object's own presence),
    # so the draft still discloses its origin honestly -- it just never
    # invents a name for what it does not know.
    # `config_hash` is the CALLER's own scan hash (this function touches no
    # ScanConfig; advance() supplies it) and is omitted, never written as
    # "", when the caller has none to give -- the same omit-don't-null
    # convention _mount_to_json/_pack_to_json already use elsewhere.
    # `engine_fingerprint`/`engine_fingerprint_absent` are CARRIED, not
    # recomputed: the identical value this draft already stamped above, so
    # the two copies can never disagree.
    producer = {"recorded_at": now if now is not None else _now_iso()}
    stripped_tool = producer_tool.strip() if isinstance(producer_tool, str) else ""
    if stripped_tool:
        producer["tool"] = stripped_tool
    if producer_config_hash:
        producer["config_hash"] = producer_config_hash
    producer["engine_fingerprint"] = fp
    if fp is None:
        producer["engine_fingerprint_absent"] = True
    draft["producer"] = producer
    return draft


def _family_catalog(base_families: list, unchanged_set: set,
                    base_units_by: dict) -> list:
    """The existing family structure, compact, for the delta-assign prompt:
    name + surviving size + up to 3 sample members with hints."""
    cat = []
    for f in base_families:
        mem = [a for a in f.get("members") or [] if a in unchanged_set]
        if not mem:
            continue
        cat.append({"name": f["name"], "size": len(mem),
                    "sample": [{"anchor": a,
                                "hint": (base_units_by.get(a, {})
                                         .get("hint") or "")[:60]}
                               for a in mem[:3]]})
    return cat


# the config fields that change what an LLM stage SEES for a given unit —
# only these may refuse baseline reuse. Manifest-shaping fields (excludes,
# size caps, redaction) drift freely across engine versions: reuse is keyed
# per-file by sha, so a file present unchanged in both manifests is the
# same input regardless. Strict whole-dict equality would void EVERY
# baseline the moment ScanConfig grew a field, forcing a full paid
# re-extract over a schema-only diff.
_SEMANTIC_CFG_KEYS = ("vocabulary", "areas", "domain_notes", "models")


def _reuse_config_equal(base_cfg, cfg) -> bool:
    if not isinstance(base_cfg, dict):
        return False
    ref, dflt = asdict(cfg), asdict(ScanConfig())
    return all(base_cfg.get(k, dflt.get(k)) == ref.get(k, dflt.get(k))
               for k in _SEMANTIC_CFG_KEYS)


def _units_key(units: list) -> str:
    """Content identity of a unit set — identical key means every downstream
    LLM stage would see identical input, so baseline results are reusable."""
    payload = json.dumps(sorted(units, key=lambda u: u.get("anchor", "")),
                         sort_keys=True)
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()


#: The artifacts that carry the engine stamp and are therefore comparable.
STAMPED_ARTIFACTS = ("symbols.json", "edges.json")
#: The free plane: the two stamped artifacts plus the responsibility overlay,
#: which is regenerated with them and keyed by neither.
FREE_PLANE_ARTIFACTS = STAMPED_ARTIFACTS + ("responsibility.json",)
#: The four files one coherent run is made of. Every enumeration of them reads
#: this tuple: a list typed at a use site can leave a member out of the
#: incoherence check while the declaration names it.
RUN_FILES = ("inventory.json",) + FREE_PLANE_ARTIFACTS
#: What an engine change DELETES AND REBUILDS -- a different predicate from what
#: a coherent run must CONTAIN, and a superset of it.
#:
#: WHY THE TWO ARE NOT ONE TUPLE. "Must be present or the run is incoherent" and
#: "must be rebuilt when the engine changed" are different questions, and a
#: single tuple answering both breaks one of them for every artifact added
#: later. object_schema.json is the case that proves it: a run directory written
#: by an engine that never knew about it holds four files and is COMPLETE -- put
#: it in RUN_FILES and every run a customer already has is called incoherent the
#: moment they upgrade, which is a false word about their own finished work.
#: Leave it out of BOTH and an engine change rebuilds its neighbours while a
#: stale schema stays beside them. So it joins this set and not that one.
#:
#: TWO LIMITS THIS ACCEPTS, both edge cases of the user's own hand: an
#: object_schema.json REMOVED by hand is not noticed until the next
#: regeneration, and one TRANSPLANTED by hand from another run is not noticed
#: until the next engine change. Named rather than guarded, because guarding
#: them means making absence an alarm, which is the thing above.
#:
#: function_shapes.json and architecture.json join on exactly that reasoning
#: and for exactly those limits: a run made before the engine wrote either is
#: COMPLETE, so each is rebuilt here and belongs to neither STAMPED_ARTIFACTS
#: nor RUN_FILES. THREE artifacts now rest on this distinction, which is why
#: this tuple is the only place any of them is named.
REGENERATED_ARTIFACTS = FREE_PLANE_ARTIFACTS + ("object_schema.json",
                                                "function_shapes.json",
                                                "architecture.json")


def _run_file_path(out: Path, name: str) -> Path:
    """Where one of a run's four files lives -- the inventory at the run's
    root, the free-plane artifacts under `results/`."""
    return out / name if name == "inventory.json" else out / "results" / name


def _read_run_inventory(out: Path) -> tuple:
    """(inventory, state) for a run's own inventory.json.

    The state is `absent` when there is no such file, `unreadable` when it is
    there and does not parse, and `readable` otherwise. The pair exists so a
    corrupt inventory is NAMED in the outcome line like any other unreadable
    member, rather than escaping as a parser error from the middle of a scan.
    """
    path = out / "inventory.json"
    if not path.exists():
        return None, "absent"
    try:
        return json.loads(path.read_text(encoding="utf-8")), "readable"
    except (json.JSONDecodeError, UnicodeDecodeError, OSError):
        return None, "unreadable"


#: Where a run keeps the explain capture, relative to the run directory.
CAPTURE_FILE = Path("results") / "text_capture.json"


def _capture_needs_rebuild(out: Path, bounds: dict) -> bool:
    """Return whether an enabled run must write its capture and its inventory again.
    Logic: yes when the inventory or the capture is missing, when either the
    capture or scan.json is unreadable, when the capture is another shape
    version, or when the run's recorded switch or bounds differ from this
    run's.

    @param out: the run directory, read before this run writes anything (Path)
    @param bounds: this run's capture bounds, from its configuration (dict)
    @return: True when both artifacts are rebuilt from this run's one read (bool)
    """
    try:
        capture = _load_json(out / CAPTURE_FILE)
        meta = _load_json(out / "scan.json")
    except (json.JSONDecodeError, UnicodeDecodeError, OSError):
        return True
    if not isinstance(capture, dict) or not isinstance(meta, dict):
        return True
    return (not (out / "inventory.json").exists()
            or capture.get("v") != text_capture.CAPTURE_VERSION
            or (meta.get("config") or {}).get("explain_capture") is not True
            or meta.get("capture_bounds") != bounds)


def _files(count: int) -> str:
    """`file` or `files`, so a count printed into a sentence agrees with it."""
    return count_word(count, "file", "files")


#: Distinguishes "no fingerprint was passed" from a passed None, which is a
#: legitimate value meaning the digest could not be computed.
_COMPUTE_FINGERPRINT = object()


def engine_stamp(fingerprint=_COMPUTE_FINGERPRINT) -> dict:
    """The running engine's identity, in the shape the artifacts record it.

    The full 64-hex digest, never truncated, beside the `engine` version
    string: a version can stay still while the module bytes move, so the
    version alone cannot tell two engines apart. A digest that cannot be
    computed is recorded as an explicit absence rather than a guess, the
    shape `assemble()` already writes for the draft.

    ONE producer on purpose. Every reader of this identity -- the free-plane
    artifacts, and anything that reports the installed engine -- takes the
    dict from here, so a key name or a value form cannot drift between what
    is written into a run and what is reported about the engine that wrote it.

    A caller that has already computed the digest passes it in: computing it
    reads every module file in the package, so one scan computes it once and
    hands the same value to every artifact it stamps.
    """
    if fingerprint is _COMPUTE_FINGERPRINT:
        fingerprint = engine_identity.compute_fingerprint()
    stamp = {"engine": f"ambitgraph {__version__}",
             "engine_fingerprint": fingerprint}
    if fingerprint is None:
        stamp["engine_fingerprint_absent"] = True
    return stamp


def _stamp_engine(artifact: dict, fingerprint) -> dict:
    """Record the running engine's identity on one artifact.

    `engine` is already the builder's own value and is rewritten with the
    identical string; the fingerprint keys are what this adds. The digest is
    passed in rather than computed here, so stamping two artifacts does not
    read the package twice.
    """
    artifact.update(engine_stamp(fingerprint))
    return artifact


def _manifest_sha(inventory: dict) -> dict:
    """{path: sha1} for an inventory's manifest.

    The honest key for "is this the same repository": a git HEAD is shared by
    a clean tree and every dirty variant of it, and per-file content hashes
    are already computed for every scan.
    """
    return {entry["path"]: entry["sha1"] for entry in inventory["manifest"]}


def _inventory_delta(stored: dict, fresh: dict) -> tuple:
    """Count how the repository moved between two inventories.

    Reads both manifests as {path: content hash}, then counts the paths the
    fresh one has and the stored one did not, the paths the stored one had and
    the fresh one does not, and the paths in both whose hash moved -- returned
    in that order.
    """
    was, now = _manifest_sha(stored), _manifest_sha(fresh)
    added = sum(1 for path in now if path not in was)
    removed = sum(1 for path in was if path not in now)
    # a path in both whose content hash moved
    changed = sum(1 for path in now if path in was and now[path] != was[path])
    return added, removed, changed


def _paid_results_present(out: Path) -> bool:
    """True when this run holds work that cost money.

    Any of these is enough: the extraction result, a draft map assembled
    from it, a workflow script waiting to be harvested, the explain stage's
    results file by either door, or any explain task file left unanswered. All
    of them describe the repository's UNITS, so they cannot be carried across
    a change of repository content.
    """
    return ((out / "results" / "extract.json").exists()
            or (out / "map" / "draft_map.json").exists()
            or any((out / "pending").glob("*.workflow.js"))
            or (out / explain_stage.RESULTS_FILE).exists()
            or any((out / "pending").glob(explain_stage.STAGE + ".*")))


def _engine_recorded_by(out: Path, name: str, running) -> tuple:
    """What one stamped artifact says about the engine that wrote it.

    Returns a state and the engine string the artifact recorded. The state is
    `absent` when there is no such file, `unstamped` when the file is there
    and carries no stamp at all (a run made before the stamp existed), `same`
    when its stamp matches the running engine, and `differs` when a stamp is
    present and does not match.

    Absent and unstamped are kept apart from `differs` deliberately: neither
    is an observed engine change, and reporting them as one tells a reader
    something nobody measured.
    """
    path = out / "results" / name
    if not path.exists():
        return "absent", None
    try:
        stored = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError, OSError):
        # present but not readable as JSON -- truncated, half-written. It
        # cannot be compared OR trusted, and it is caught here so the scan
        # reports it as a fact about this run instead of letting a parser's
        # complaint about a byte offset escape to the reader.
        return "unreadable", None
    # a stamp is either a digest or an explicit absence; neither key means
    # this artifact was written before the stamp existed. That is the
    # ORDINARY state of every run a customer already has at an upgrade --
    # the file is there and reads perfectly -- so it is an older engine, not
    # a broken run, and `unstamped` is what the outcome line calls it.
    has_stamp = ("engine_fingerprint" in stored
                 or "engine_fingerprint_absent" in stored)
    if not has_stamp:
        return "unstamped", "unstamped"
    engine_string = stored.get("engine", "an older engine")
    recorded = stored.get("engine_fingerprint")
    if running is not None:
        return ("same" if recorded == running else "differs"), engine_string
    # the running engine cannot be fingerprinted, so an absence recorded on
    # both sides is the match and the version string is the only key left
    matches = (recorded is None
               and stored.get("engine") == f"ambitgraph {__version__}")
    return ("same" if matches else "differs"), engine_string


def _free_plane_verdict(out: Path, stored_inv, fresh_inv, running,
                        inventory_state="readable") -> tuple:
    """What this run directory's (repository, engine) pair allows.

    Returns (action, line). The action is one of `build` (nothing here yet),
    `reuse`, `regenerate_free_plane` (the repository is unchanged and only
    the engine moved, so the paid results stay) or `regenerate_all`. A
    changed repository over paid results has no action: it raises, because
    rebuilding the free plane around results that describe the repository as
    it WAS would leave one directory describing two versions of it.

    Called before anything is written, so a refusal leaves the directory
    exactly as it found it.
    """
    running_version = f"ambitgraph {__version__}"
    # which of the run's four files are on disk at all
    present = [name for name in RUN_FILES
               if _run_file_path(out, name).exists()]
    if not present:
        # `built`, not `regenerated`: there was nothing here to regenerate,
        # and a reader is owed the verb that is true. Every line in this
        # family opens `free plane ` and a consumer keys on that prefix.
        # ONLY an empty directory is a build; every other state holding any
        # of the four is judged below.
        return "build", (f"free plane built: a new run directory "
                         f"({running_version})")

    # what each stamped artifact says about the engine that wrote it
    states = {name: _engine_recorded_by(out, name, running)
              for name in STAMPED_ARTIFACTS}
    # INCOHERENT means MISSING OR UNREADABLE, and nothing else. A file that is
    # present and parses is not called missing or unreadable whatever it
    # says -- an artifact with no stamp reads perfectly and is handled below
    # as an older engine, because that is the state every run a customer
    # already has arrives in at an upgrade.
    unreadable = [name for name in RUN_FILES if name not in present]
    if inventory_state == "unreadable" and "inventory.json" not in unreadable:
        unreadable.insert(0, "inventory.json")
    unreadable += [name for name, (state, _engine) in states.items()
                   if state == "unreadable" and name not in unreadable]
    if unreadable:
        incoherent_line = (f"free plane regenerated: the run was incoherent "
                           f"({', '.join(unreadable)}) ({running_version})")
        # THE INVENTORY IS THE PAID PLANE'S AUTHORITY. Results that cost money
        # describe the units of the repository as the inventory recorded it, so
        # losing the inventory leaves nothing to join them to and there is no
        # safe rebuild around them.
        if "inventory.json" in unreadable:
            if _paid_results_present(out):
                # built before the message: an expression spanning lines
                # inside an f-string is 3.12 syntax, and this package is read
                # by 3.11 as well
                others = [n for n in unreadable if n != "inventory.json"]
                beside = ", ".join(others) if others else "nothing else"
                raise ScanError(
                    f"this run's inventory.json is missing or unreadable, so "
                    f"nothing joins the results it paid for to the repository "
                    f"they describe (also unreadable: {beside}) — scan into a "
                    f"new --out")
            return "regenerate_all", incoherent_line
        # The inventory is here and readable, so only the FREE plane is gone --
        # and the free plane costs nothing to rebuild and is what the paid
        # results do NOT depend on: they are keyed to the inventory and the
        # repository, never to the deterministic artifacts beside them. With
        # the repository unchanged this is a rebuild, not a refusal; the stored
        # inventory is kept byte-for-byte because the paid stages' batches
        # read it.
        if _manifest_sha(stored_inv) == _manifest_sha(fresh_inv):
            return "regenerate_free_plane", incoherent_line
        # the repository moved as well: that is the bigger fact and the branch
        # below owns it, refusing with the file counts when results were paid
        # for and rebuilding when they were not

    # From here all four files are present and both artifacts are stamped,
    # so `stored_inv` is not None and the pair can genuinely be compared.
    if _manifest_sha(stored_inv) != _manifest_sha(fresh_inv):
        added, removed, changed = _inventory_delta(stored_inv, fresh_inv)
        total = added + removed + changed
        if _paid_results_present(out):
            raise ScanError(
                f"this run's results describe a different version of the "
                f"repository ({total} {_files(total)} changed since its "
                f"inventory) — scan into a new --out, and pass "
                f"--baseline {shell_word(out)} to reuse its unchanged files")
        return "regenerate_all", (
            f"free plane regenerated: {total} {_files(total)} changed since "
            f"this run's inventory ({added} added, {removed} removed, "
            f"{changed} changed)")

    # every stamped artifact agrees with the running engine: nothing to do
    if all(state == "same" for state, _engine in states.values()):
        if running is None:
            return "reuse", (
                f"free plane reused: the repository is unchanged; the "
                f"engine could not be fingerprinted and matches by "
                f"version ({running_version})")
        return "reuse", (f"free plane reused: the repository is unchanged "
                         f"and the engine is the same ({running_version})")
    # the remaining states are `differs` (a stamp that did not match) and
    # `unstamped` (a readable run from before the stamp existed). Both mean
    # the engine that wrote this run is not the one running now, so both
    # regenerate the free plane IN PLACE and leave the model-generated results
    # untouched: a change of engine does not invalidate them, and regenerating
    # them would re-run the model. Rebuilding them for the sake of consistency
    # re-runs the model and changes nothing.
    differing = next(engine for state, engine in states.values()
                     if state != "same")
    return "regenerate_free_plane", (
        f"free plane regenerated: the engine changed (was {differing}, "
        f"now {running_version})")


def advance(repo, cfg, out, baseline=None, deterministic=False) -> dict:
    """Advance one scan of a repository into its run directory as far as it can go.
    Logic: refuses before writing anything when the output lies inside the
    repository, the repository lies inside a folder the scan writes into,
    nothing is scannable, or the run belongs to another repository state;
    then builds or reuses the free deterministic plane, and runs or awaits
    each model stage in order.

    @param repo: the repository being scanned (str or Path)
    @param cfg: the scan configuration (ScanConfig)
    @param out: the run directory, outside the repository (str or Path)
    @param baseline: an earlier run whose unchanged files' results are reused, or None (str or Path or None)
    @param deterministic: stop after the free deterministic plane (bool)
    @return: where the scan stopped, the artifacts it names and the free plane's line (dict)
    @raises ScanError: on any of the refusals above
    """
    out = Path(out)
    repo = Path(repo)
    # the never-write bar, enforced before a single directory is created:
    # scan output may not land inside the scanned repository
    repo_r, out_r = repo.resolve(), out.resolve()
    if out_r == repo_r or out_r.is_relative_to(repo_r):
        raise ScanError(
            f"output directory {out_r} is inside the scanned repository "
            f"{repo_r}; the scan never writes into the scanned repo — "
            f"pass an --out outside it")
    # and the other way round: a repository at or under one of the folders
    # the scan writes into (and deletes rebuilt results from) is refused too
    for d in ("pending", "results", "map"):
        if repo_r == out_r / d or repo_r.is_relative_to(out_r / d):
            raise ScanError(
                f"the scanned repository {repo_r} lies inside {out_r / d}, "
                f"where the scan writes — pass another --out")
    # THE PAIR CHECK, and it runs before a directory is made or a byte is
    # written: a run directory belongs to one (repository content, engine
    # identity) pair, and a refusal must leave the directory untouched --
    # scan.json included, which is written a few lines below.
    #
    # The inventory is built FRESH every time because it IS the repository
    # half of the key. On the reuse path the stored inventory.json is then
    # kept byte-for-byte: resumes of paid stages read its batches, and its
    # digest is carried inside both deterministic artifacts.
    fresh_inv, unit_texts, documents = read_inventory(
        repo, cfg, documents=cfg.explain_capture)
    # EVERY refusal is decided here, above every write. A repository that
    # yields nothing to scan -- a filter change, an emptied or moved path --
    # is refused BEFORE the inventory is rewritten and the artifacts are
    # deleted; a later refusal would destroy the run the scan is declining
    # to touch. The check reads the FRESH inventory because that is the one
    # every write below would use.
    if not fresh_inv["manifest"]:
        raise ScanError(
            f"inventory found no scannable files under {repo_r} "
            f"(skipped: {fresh_inv.get('skipped', {})}) — check the "
            f"repository path and the config's include/exclude filters")
    stored_inv, inventory_state = _read_run_inventory(out)
    # ONE fingerprint per scan, computed here and handed to everything that
    # needs it. The digest reads every module file in the package, so calling
    # it per artifact would make the reuse row cost more than the inventory
    # rebuild it is supposed to cost -- and two arms of one verdict reading
    # two values could disagree about the engine they are running on.
    running_fingerprint = engine_identity.compute_fingerprint()
    action, free_plane = _free_plane_verdict(out, stored_inv, fresh_inv,
                                             running_fingerprint,
                                             inventory_state)
    # read before scan.json is rewritten below, since it compares against it
    capture_stale = (cfg.explain_capture
                     and _capture_needs_rebuild(out, cfg.capture_bounds))

    for d in ("pending", "results", "map"):
        (out / d).mkdir(parents=True, exist_ok=True)
    scan_record = {"repo": _posix(repo), "config": asdict(cfg)}
    if cfg.explain_capture:
        # the bounds the capture was cut to, so a later run can tell it is stale
        scan_record["capture_bounds"] = dict(cfg.capture_bounds)
    _dump_json(out / "scan.json", scan_record)

    if action in ("build", "regenerate_all") or capture_stale:
        inv = fresh_inv
        inventory_path = out / "inventory.json"
        previous = inventory_path.read_bytes() if inventory_path.exists() else None
        if cfg.explain_capture:
            # THE CAPTURE FIRST: a crash between the two writes leaves a capture
            # with no inventory, which the next run reads as a rebuild -- never
            # an inventory whose capture is missing
            _dump_json(out / CAPTURE_FILE, text_capture.build_capture(
                inv["manifest"], unit_texts, documents, cfg.capture_bounds))
        else:
            # a capture never outlives the inventory it was cut from
            (out / CAPTURE_FILE).unlink(missing_ok=True)
        # rewritten BEFORE any artifact is rebuilt below, so the digest the
        # artifacts carry is of the inventory that is now on disk
        _dump_json(inventory_path, inv)
        if action == "reuse" and inventory_path.read_bytes() != previous:
            # the deterministic artifacts carry the inventory's digest, so an
            # inventory rewritten for the capture regenerates them
            action = "regenerate_free_plane"
            free_plane = (f"free plane regenerated: the inventory was rewritten "
                          f"for the explain capture (ambitgraph {__version__})")
    else:
        inv = stored_inv
    if action in ("regenerate_free_plane", "regenerate_all"):
        # removed so the write-once branches below rebuild and restamp them;
        # the paid results beside them are keyed by unit content and stay.
        # THE REGENERATED set, not the coherence set: an artifact can need
        # rebuilding on an engine change without being required for a run to be
        # coherent -- see the declarations for which predicate is which.
        for name in REGENERATED_ARTIFACTS:
            (out / "results" / name).unlink(missing_ok=True)

    _carried_coverage = None

    def deterministic_coverage() -> tuple:
        """The one exclusion record every deterministic artifact carries, and
        the digest of the inventory.json it came from.

        Built on first need and kept for the ones after it, and reached ONLY
        from inside the write-once branches below. Each artifact is written
        once, so on every later call through this output directory -- every
        resume of a waiting LLM stage among them -- there is nothing to build
        it for: building it anyway would walk the whole skip record for a
        value no one reads, and would make a malformed inventory.json the
        failure of stages that never look at it.
        """
        nonlocal _carried_coverage
        if _carried_coverage is None:
            _carried_coverage = (
                carried_coverage_bounds(inv),
                hashlib.sha256(
                    (out / "inventory.json").read_bytes()).hexdigest())
        return _carried_coverage

    def awaiting(stage: str, script: str, first_paid: bool = False) -> dict:
        """Write one stage's workflow script and report the run as waiting on it.

        @param stage: the stage now waiting for its results (str)
        @param script: the stage's emitted workflow script (str)
        @param first_paid: whether no earlier stage of this run was paid for,
            which is where the cost band prints (bool)
        @return: the awaiting record the caller prints from (dict)
        """
        path = emit.write_script(out / "pending" / f"{stage}.workflow.js", script)
        return {"status": "awaiting", "stage": stage, "script": str(path),
                "results_file": str(out / "results" / f"{stage}.json"),
                "first_paid": first_paid, "free_plane": free_plane}

    # incremental re-scan: with a config-identical baseline, unchanged files
    # (same content hash) reuse the baseline's units; only changes re-extract
    baseline = Path(baseline) if baseline else None
    base_ext = None
    base_cfg_equal = False
    if baseline is not None:
        base_meta = _load_json(baseline / "scan.json")
        base_ext = _load_json(baseline / "results" / "extract.json")
        base_cfg_equal = _reuse_config_equal(
            (base_meta or {}).get("config"), cfg)

    # The deterministic, zero-LLM symbol/file plane. Runs immediately after
    # the inventory exists and BEFORE the first LLM gate below, so
    # results/symbols.json is complete on a scan that never spends a token.
    # Written once, idempotently: the extractor is deterministic (same bytes
    # in, same rows out), so there is nothing to gain and a second source of
    # truth to lose by ever recomputing it — re-read every file, but only
    # once per scan (no symbol cache on delta scans).
    #
    # ONE sym.FileCache for this entire deterministic pass, shared across
    # symbols.py AND edges.py (which shares it again with tables.py
    # internally) -- collapses up to 4 reads and 4 redundant comments-only
    # blanks per file down to 1 of each. Scoped to this one advance() call
    # only, never reused across scans/repos. Seeded with the inventory's own
    # decode, so every reader sees the text the manifest hashed.
    file_cache = symbols.FileCache(repo, texts={
        path: text for path, (text, _decode) in unit_texts.items()})

    # ONE clock per scan: symbols, edges and the responsibility overlay
    # all carry this same moment, so a reader can join one run's files on
    # their stamp instead of guessing across three write-time clocks.
    # The datetime resolves expiries; the string is the shared stamp.
    scan_now = datetime.now(timezone.utc)
    scan_stamp = scan_now.strftime("%Y-%m-%dT%H:%M:%SZ")

    sym_path = out / "results" / "symbols.json"
    if not sym_path.exists():
        base_sym = (_load_json(baseline / "results" / "symbols.json")
                   if baseline is not None else None)
        inventory_bounds, inventory_sha256 = deterministic_coverage()
        # stamped HERE, where the artifact is dumped, and not inside the
        # builder: the builders answer "what is in this repository", and the
        # engine that read it is a fact about the run, not about the repo
        _dump_json(sym_path, _stamp_engine(symbols.build_symbols_artifact(
            repo, inv["manifest"], cfg, generated_at=scan_stamp,
            baseline_files=(base_sym or {}).get("files"),
            cache=file_cache, coverage_bounds=inventory_bounds,
            inventory_sha256=inventory_sha256), running_fingerprint))
    sym_artifact = _load_json(sym_path)

    # results/object_schema.json -- the objects the code declares, on the same
    # before-the-first-token discipline as its neighbours and equally $0.00: it
    # re-reads raw text through the shared cache and spends no token. Stamped
    # HERE like the others, for the same reason -- the engine that read the repo
    # is a fact about the run. It is a member of REGENERATED_ARTIFACTS and NOT of
    # RUN_FILES: its absence in a run written by an older engine means that
    # engine had not learned to draw these objects, which is absence and never
    # an alarm.
    schema_path = out / "results" / "object_schema.json"
    if not schema_path.exists():
        _dump_json(schema_path, _stamp_engine(
            objects.build_object_schema_artifact(
                repo, inv["manifest"], cfg, generated_at=scan_stamp,
                cache=file_cache), running_fingerprint))

    # Deterministic edges (results/edges.json), the same before-first-LLM-
    # gate discipline as symbols.json, and equally $0.00: it
    # reads the file/symbol plane already on disk and re-reads raw text
    # once per file, never re-deriving a symbol or spending a token.
    edges_path = out / "results" / "edges.json"
    if not edges_path.exists():
        inventory_bounds, inventory_sha256 = deterministic_coverage()
        _dump_json(edges_path, _stamp_engine(edges.build_edges_artifact(
            repo, sym_artifact, cfg, generated_at=scan_stamp,
            cache=file_cache, coverage_bounds=inventory_bounds,
            inventory_sha256=inventory_sha256), running_fingerprint))

    # The function shapes (results/function_shapes.json): what each function
    # is built out of -- its steps, decisions, loops and ways out -- which is
    # what the Library's flowchart draws. Free and deterministic like the two
    # above, and written here for the same reason: it reads the file plane
    # symbols.json already recorded and spends no token. It carries the SAME
    # scan_stamp, so a reader joins this file to symbols.json on one clock.
    shapes_path = out / "results" / "function_shapes.json"
    if not shapes_path.exists():
        inventory_bounds, inventory_sha256 = deterministic_coverage()
        # THE RUN'S CLOCK, READ FROM ITS SIBLING, never this scan's. A run made
        # before this artifact existed is coherent and gains the file on a later
        # scan, where its write-once siblings keep the clock of the run they
        # belong to -- so taking `scan_stamp` here would stamp the newcomer with
        # the moment of the visit and leave one directory carrying two clocks,
        # breaking the join a reader is promised. On a fresh build the two are
        # the same value, since symbols.json is written from `scan_stamp` in
        # this same call.
        _dump_json(shapes_path, _stamp_engine(
            pyshapes.build_function_shapes_artifact(
                repo, sym_artifact, cfg,
                generated_at=sym_artifact["generated_at"],
                cache=file_cache, coverage_bounds=inventory_bounds,
                inventory_sha256=inventory_sha256), running_fingerprint))

    # The architecture (results/architecture.json): the import rows above rolled
    # up into the whole project -- its layers and their depth, its import rings,
    # its hubs and the boundaries between its layers. Free and deterministic like
    # its neighbours, it reads the two artifacts already on disk and no source
    # text, and it takes the run's clock from symbols.json for the reason the
    # shapes block above gives.
    architecture_path = out / "results" / "architecture.json"
    if not architecture_path.exists():
        inventory_bounds, inventory_sha256 = deterministic_coverage()
        _dump_json(architecture_path, _stamp_engine(
            architecture.build_architecture_artifact(
                sym_artifact, _load_json(edges_path), cfg,
                generated_at=sym_artifact["generated_at"],
                coverage_bounds=inventory_bounds,
                inventory_sha256=inventory_sha256), running_fingerprint))

    # The responsibility overlay (results/responsibility.json): the repo's
    # own record in .ambit/, resolved to owner rows per unit and emitted
    # beside edges.json, so the screen's responsibilities toggle reads a
    # run artifact and never the record. ALWAYS written, {} units when
    # there is no record -- a reader must never guess whether absence
    # means "no owners" or "nothing ran". Keyed `responsibility`, never
    # `ownership`: the LLM stage emit.emit_ownership already owns that
    # word for an unrelated artifact. `now` rides along because expiries
    # in the rows were resolved against exactly this moment.
    resp_path = out / "results" / "responsibility.json"
    if not resp_path.exists():
        _dump_json(resp_path, {
            "now": scan_stamp,
            "units": responsibility.load_ownership(
                repo, [m["path"] for m in inv["manifest"]], now=scan_now),
        })

    # The explain lane's carried file, written by EVERY scan whatever its
    # switch: the run's own explain results by either door, and the durable
    # cache beside the run directories, checked again against the current
    # rules and this run's graph. It is the only explanation file a page reads,
    # so a line paid for once keeps reaching the page across run rotation. The
    # graph carries the capture only while the switch is on, so a capture-off
    # advance asks nothing and computes no `missing`, whatever capture an
    # earlier advance left in this run directory.
    explain_graph = explain_stage.graph_from_run(
        out, with_capture=cfg.explain_capture)
    explain_stage.write_carried(out, explain_graph)

    # The extraction contract (cli.py:28,201-205): the free deterministic
    # plane above (inventory.json + symbols.json + edges.json +
    # function_shapes.json + architecture.json, all $0.00, all written before
    # this line) is everything `--deterministic`
    # promises. Stop HERE, before ext is even loaded, so no baseline-reuse
    # bookkeeping, no LLM-stage awaiting dict, and no workflow script can
    # ever be written under this flag -- the no-flag path below is untouched.
    if deterministic:
        return {"status": "deterministic", "stage": "deterministic",
                "inventory": str(out / "inventory.json"),
                "symbols": str(sym_path), "edges": str(edges_path),
                "function_shapes": str(shapes_path),
                "architecture": str(architecture_path),
                "skipped_stages": list(LLM_STAGES),
                "free_plane": free_plane}

    # THE EXPLAIN STAGE, straight after the free plane and only when the run's
    # capture is on. It asks only about units whose current bytes hold no
    # cached answer; when every unit's do, the stage is passed with nothing
    # written -- the carried file above already shows the cached lines, and a
    # results file here would mark a run that paid for nothing as paid.
    explain_awaited = (out / "pending" / f"{explain_stage.STAGE}.workflow.js").exists()
    if cfg.explain_capture and not (out / explain_stage.RESULTS_FILE).exists():
        cache = explain_stage.load_cache(explain_stage.cache_root(out))
        asking = explain_stage.to_ask(explain_graph, cache)
        if asking:
            task = explain_stage.write_task(explain_graph, explain_graph.capture,
                                            str(out), asking=asking)
            batch_files = sorted((out / "pending").glob(
                explain_stage.BATCH_PREFIX + "*.md"))
            return awaiting(explain_stage.STAGE,
                            emit.emit_explain(cfg, task, batch_files),
                            first_paid=True)

    ext = _load_json(out / "results" / "extract.json")
    if ext is None:
        base_inv = _load_json(baseline / "inventory.json") if baseline else None
        if base_cfg_equal and base_inv and base_ext:
            base_sha = {m["path"]: m["sha1"] for m in base_inv["manifest"]}
            unchanged = {m["path"] for m in inv["manifest"]
                         if base_sha.get(m["path"]) == m["sha1"]}
            changed = [m for m in inv["manifest"]
                       if m["path"] not in unchanged]
            cached_units = [u for u in base_ext["units"]
                            if u.get("file") in unchanged]
            _dump_json(out / "results" / "extract.cache.json",
                       {"units": cached_units,
                        "cached_files": len(unchanged),
                        "changed": [m["path"] for m in changed]})
            if changed:
                return awaiting("extract",
                                emit.emit_extract(cfg, _posix(repo),
                                                  batch_manifest(changed, cfg)),
                                first_paid=not explain_awaited)
            ext = {"units": cached_units, "uncovered": []}
            _dump_json(out / "results" / "extract.json", ext)
        else:
            return awaiting("extract",
                            emit.emit_extract(cfg, _posix(repo), inv["batches"]),
                            first_paid=not explain_awaited)
    units = ext["units"]

    # Identity join: a fresh side-table keyed by anchor, cheap to recompute
    # on every advance() call (pure string
    # matching over the already-parsed file/symbol plane, no re-reading of
    # source files) — the SAME pattern _units_key/_reuse_config_equal
    # already use below. `units` itself is never mutated, so this can
    # never affect `_units_key(units)` (test: no LLM anchor changes).
    files_by_uid = {f["uid"]: f for f in (sym_artifact or {}).get("files", [])}
    unit_symbols = symbols.resolve_unit_symbols(units, files_by_uid)

    # unchanged unit set + unchanged config -> every downstream LLM result
    # from the baseline is still valid; copy instead of re-spending
    if (base_cfg_equal and base_ext is not None
            and _units_key(units) == _units_key(base_ext["units"])):
        for stage in LLM_STAGES[1:]:
            src = baseline / "results" / f"{stage}.json"
            dst = out / "results" / f"{stage}.json"
            if src.exists() and not dst.exists():
                dst.write_text(src.read_text(encoding="utf-8"),
                               encoding="utf-8", newline="\n")

    # Partial change with a config-identical baseline: record which units
    # ride the baseline's downstream results and which must re-run.
    # A unit is unchanged only when its extracted content is IDENTICAL.
    delta_info = _load_json(out / "results" / "delta.json")
    if (delta_info is None and baseline is not None and base_cfg_equal
            and base_ext is not None
            and _units_key(units) != _units_key(base_ext["units"])
            and (baseline / "results" / "cluster.json").exists()
            and (baseline / "results" / "roles.json").exists()):
        base_by = {u["anchor"]: u for u in base_ext["units"]}
        cur_anchors = {u["anchor"] for u in units}
        delta_info = {
            "baseline": str(baseline),
            "unchanged": [u["anchor"] for u in units
                          if base_by.get(u["anchor"]) == u],
            "delta": [u["anchor"] for u in units
                      if base_by.get(u["anchor"]) != u],
            "removed": sorted(a for a in base_by if a not in cur_anchors)}
        _dump_json(out / "results" / "delta.json", delta_info)

    # Deterministic, runs in-process the moment units exist. Any scan with a
    # baseline threads that baseline's duplication artifact through so
    # cluster ids carry forward instead of renumbering by rank (map honesty
    # across time). NEVER gate
    # this on delta_info: that gate needs the baseline's LLM stages
    # (cluster/roles), while the id carry depends ONLY on the baseline's
    # duplication.json — gated, a mid-flight baseline paused at 'awaiting
    # cluster' would silently renumber every id.
    dup = _load_json(out / "results" / "duplication.json")
    if dup is None:
        base_dup = (_load_json(baseline / "results" / "duplication.json")
                    if baseline is not None else None)
        dup = build_duplication(repo, units, cfg, baseline_dup=base_dup,
                                unit_symbols=unit_symbols)
        _dump_json(out / "results" / "duplication.json", dup)

    data_dir = out / "pending" / "data"

    dset = set(delta_info["delta"]) if delta_info else None
    delta_units = ([u for u in units if u["anchor"] in dset]
                   if delta_info else None)
    base_dir = Path(delta_info["baseline"]) if delta_info else None

    clu = _load_json(out / "results" / "cluster.json")
    if clu is None:
        if delta_info is not None:
            base_fams = _load_json(base_dir / "results" / "cluster.json")["families"]
            if not delta_units:      # pure removals: no LLM at all
                clu = harvest_cluster_delta([], base_fams,
                                            delta_info["unchanged"], [])
                _dump_json(out / "results" / "cluster.json", clu)
            else:
                base_ext2 = (_load_json(base_dir / "results" / "extract.json")
                             or {"units": []})
                catalog = _family_catalog(
                    base_fams, set(delta_info["unchanged"]),
                    {u["anchor"]: u for u in base_ext2["units"]})
                return awaiting("cluster",
                                emit.emit_cluster_delta(cfg, catalog,
                                                        delta_units, data_dir))
        else:
            return awaiting("cluster", emit.emit_cluster(cfg, units, data_dir))
    families = clu["families"]

    rol = _load_json(out / "results" / "roles.json")
    if rol is None:
        if delta_info is not None:
            has_jobs = any(a in dset for f in families
                           if f["name"] not in ("singletons", "unassigned")
                           for a in (f.get("members") or []))
            if delta_units and has_jobs:
                # emit_roles only builds jobs for members it has units for,
                # so passing the delta units alone yields delta-only jobs
                return awaiting("roles",
                                emit.emit_roles(cfg, _posix(repo), families,
                                                delta_units, data_dir))
            fam_of = {a: f["name"] for f in families
                      for a in (f.get("members") or [])}
            base_roles = (_load_json(base_dir / "results" / "roles.json")
                          or {}).get("roles") or {}
            rol = merge_roles_delta(base_roles, {}, delta_info["unchanged"],
                                    delta_units, fam_of)
            _dump_json(out / "results" / "roles.json", rol)
        else:
            return awaiting("roles",
                            emit.emit_roles(cfg, _posix(repo), families, units,
                                            data_dir))
    roles = rol["roles"]

    def _assign_stage(stage: str, emitter):
        """vocab/ownership: with a delta, only changed units are assigned;
        unchanged units ride the baseline's assignments (merged at harvest).
        Returns (result, awaiting-dict-or-None)."""
        res = _load_json(out / "results" / f"{stage}.json")
        if res is not None:
            return res, None
        if delta_info is not None:
            if not delta_units:
                base = _load_json(base_dir / "results" / f"{stage}.json") or {}
                res = merge_assign_delta(
                    base, {"assignments": {}, "missing": [], "invalid": []},
                    delta_info["unchanged"])
                _dump_json(out / "results" / f"{stage}.json", res)
                return res, None
            return None, awaiting(stage, emitter(delta_units))
        return None, awaiting(stage, emitter(units))

    voc = None
    if cfg.vocabulary:
        voc, wait = _assign_stage(
            "vocab", lambda us: emit.emit_vocab(cfg, _posix(repo), us, data_dir))
        if wait:
            return wait

    own = None
    if cfg.areas:
        own, wait = _assign_stage(
            "ownership",
            lambda us: emit.emit_ownership(cfg, _posix(repo), us, data_dir))
        if wait:
            return wait

    # The producer.tool source: results/extract.json's OWN "producer"
    # header (written by a wired `ambit harvest --producer`, or by a
    # direct-results-door author writing that shape by hand). `ext` here is
    # either the real disk-loaded results file or the synthetic
    # {"units": ..., "uncovered": []} a baseline-reuse cache hit builds
    # above, in the `if ext is None:` block -- neither case can ever
    # KeyError, and a cache hit (no "producer" key at all) honestly leaves
    # producer_tool unset (assemble() then omits the "tool" key entirely)
    # rather than guessing the original producer forward. Stripped and
    # re-checked for emptiness here (not just at the far end in assemble())
    # so a whitespace-only name never even reaches assemble() looking
    # truthy -- one read, one rule, never two places that could disagree.
    producer_tool = None
    if isinstance(ext, dict):
        _producer_hdr = ext.get("producer")
        if isinstance(_producer_hdr, dict) and isinstance(_producer_hdr.get("tool"), str):
            _stripped = _producer_hdr["tool"].strip()
            if _stripped:
                producer_tool = _stripped

    draft = assemble(repo, units, families, roles, voc, own,
                     unit_symbols=unit_symbols, producer_tool=producer_tool,
                     producer_config_hash=symbols.config_hash(cfg))
    draft["stats"]["duplication_rate"] = dup["stats"]["duplication_rate"]
    draft["stats"]["duplication_clusters"] = dup["stats"]["clusters"]
    # The baseline's runtime-fingerprint stamp: duplication.json carries
    # baseline_engine_fingerprint /
    # baseline_engine_fingerprint_absent (build_duplication), and
    # draft_map.json, the artifact a --baseline consumer actually reaches
    # for, carries the same keys. Copied verbatim from `dup["stats"]` (set
    # unconditionally there whenever a baseline_dup was passed) so
    # draft_map.json alone can answer "did the instrument change since the
    # baseline?" with yes / no / unknowable-and-says-so.
    if "baseline_engine_fingerprint" in dup["stats"]:
        draft["baseline_engine_fingerprint"] = \
            dup["stats"]["baseline_engine_fingerprint"]
        if dup["stats"].get("baseline_engine_fingerprint_absent"):
            draft["baseline_engine_fingerprint_absent"] = True
    if sym_artifact is not None:
        # draft_map.json gains ONE additive pointer key -- a summary, never
        # a copy of the 2000+ file rows a
        # reader of draft_map.json alone would otherwise have to load whole.
        draft["files"] = {
            "artifact": "results/symbols.json",
            "count": sym_artifact["totals"]["files"],
            "symbols": sym_artifact["totals"]["symbols"],
            "instrument": sym_artifact["instrument"],
        }
    cache_meta = _load_json(out / "results" / "extract.cache.json")
    if cache_meta is not None:
        draft["stats"]["incremental"] = {
            "cached_files": cache_meta.get("cached_files", 0),
            "changed_files": len(cache_meta.get("changed", []))}
    meter = _load_json(out / "meter.json")
    if meter:
        stages = meter.get("stages", {})
        draft["stats"]["meter"] = {
            "stages": stages,
            "output_tokens": sum(s.get("output_tokens", 0)
                                 for s in stages.values()),
            "total_tokens": sum(s.get("total_tokens", 0)
                                for s in stages.values())}
    # the draft map is complete here and lands on disk BEFORE the suggestion
    # pass: suggestions advise the human, they are not part of the map
    _dump_json(out / "map" / "draft_map.json", draft)

    _, queue = queue_units(draft["units"])
    sug = None
    if queue:
        sug = _load_json(out / "results" / "suggest.json")
        if sug is None and delta_info is not None:
            # suggestions for still-queued UNCHANGED units ride the baseline;
            # only the gap (new/changed queue items) spends tokens
            base_sug = _load_json(base_dir / "results" / "suggest.json")
            if base_sug:
                unchanged_set = set(delta_info["unchanged"])
                pool = base_sug.get("suggestions") or {}
                seed = {q["anchor"]: pool[q["anchor"]] for q in queue
                        if q["anchor"] in unchanged_set and q["anchor"] in pool}
                gap = [q for q in queue if q["anchor"] not in seed]
                if not gap:
                    sug = {"suggestions": seed, "missing": [], "invalid": []}
                    _dump_json(out / "results" / "suggest.json", sug)
                else:
                    _dump_json(out / "results" / "suggest.base.json",
                               {"suggestions": seed})
                    return awaiting("suggest",
                                    emit.emit_suggest(cfg, _posix(repo), gap,
                                                      dup, data_dir))
        if sug is None:
            return awaiting("suggest",
                            emit.emit_suggest(cfg, _posix(repo), queue, dup,
                                              data_dir))

    # No loose report pages — the map is viewed through the Cockpit shell,
    # rebuilt over the runs directory
    return {"status": "complete", "stage": "assemble",
            "draft_map": str(out / "map" / "draft_map.json"),
            "cockpit_hint": f"ambit cockpit --runs \"{out.parent}\"",
            "stats": draft["stats"],
            "free_plane": free_plane}
