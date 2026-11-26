"""Rulings ingest: the human's exported rulings.json + the draft map
become ratified_map.json, the AUTHORITATIVE map. Deterministic, no LLM.

Contract:
- The page and this module MUST agree on bulk group ids: g<index> into the
  bulk order produced by report.queue_units over the same draft — the ingest
  recomputes it from the draft rather than trusting anything else.
- Every draft unit appears in the output exactly once, with an explicit
  status: ratified (human confirmed) · disputed (human said the machine is
  wrong) · deferred (not ruled yet — partial sessions are legal).
- Nothing in a rulings file is silently dropped: unknown ids are reported
  under "ignored"; invalid ruling values are a hard error (a corrupted file
  must never quietly become an authoritative map).

Parameterization EXTENDS this channel — it does not fork one. A per-UNIT
ruling answers "are these copies one unit?". A PARAMETERIZED consolidation
asks a second question the first answer does not cover — "is this difference
a parameter, or a distinction worth keeping?" — so the rulings file may
carry one more block:

    "parameterizations": {"dup006": {"ruling": "ratified",
                                     "proposal_sha256": "<64 hex>",
                                     "parameters": {"hm_switch":
                                                    "entity_cls"}}}

It rides the SAME `decided_by` provenance every other ruling here carries
(authority is delegated, never assumed), and it names the proposal by
CONTENT HASH so a ratification cannot cover a proposal that has since
changed — without the hash, a ruling stops describing the proposal the
moment a binding moves. Same posture as everything else in this file: a
value this module does not understand is a hard error, never a quietly
authoritative map.
"""
import re

from .report import queue_units

_BULK_VALUES = ("accept", "reject")
_QUEUE_VALUES = ("keep", "wrong", "defer")
_PARAM_VALUES = ("ratified", "rejected")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


def _parameterizations(rulings: dict, decided_by: str) -> dict:
    """Validate and stamp the parameterization block. A ruling with no
    `decided_by` is not a ruling: the whole point of this block is that a
    NAMED human agreed to a SPECIFIC proposal."""
    block = (rulings or {}).get("parameterizations") or {}
    if not isinstance(block, dict):
        raise ValueError(f"parameterizations must be an object keyed by "
                         f"cluster id, got {type(block).__name__}")
    out = {}
    for cid, r in block.items():
        if not isinstance(r, dict):
            raise ValueError(f"parameterization ruling for {cid!r} must be "
                             f"an object with `ruling` and "
                             f"`proposal_sha256`, got "
                             f"{type(r).__name__}")
        if r.get("ruling") not in _PARAM_VALUES:
            raise ValueError(f"invalid parameterization ruling "
                             f"{r.get('ruling')!r} for {cid!r} "
                             f"(allowed: {_PARAM_VALUES})")
        sha = r.get("proposal_sha256")
        if not isinstance(sha, str) or not _SHA256.match(sha):
            raise ValueError(f"parameterization ruling for {cid!r} needs a "
                             f"proposal_sha256 of 64 hex characters naming "
                             f"the exact proposal ruled on, got {sha!r}")
        if not decided_by:
            raise ValueError(f"parameterization ruling for {cid!r} has no "
                             f"decided_by — authority is delegated, never "
                             f"assumed, so a ruling that does not name who "
                             f"ruled and how is not a ruling")
        params = r.get("parameters") or {}
        if not isinstance(params, dict):
            raise ValueError(f"parameter renames for {cid!r} must be an "
                             f"object of proposed-name -> ratified-name, "
                             f"got {type(params).__name__}")
        out[cid] = {"ruling": r["ruling"], "proposal_sha256": sha,
                    "parameters": params, "decided_by": decided_by}
    return out


def carry_rulings(baseline: dict, draft: dict, unchanged_anchors,
                  baseline_name: str = "") -> dict:
    """Your ruling stands until the code changes. Without this, a delta scan
    re-asks for a ruling on every unit including unchanged code (hundreds of
    needless re-rulings). Moves the baseline map's HUMAN rulings onto a delta
    draft, deterministically:

    - a ruling carries ONLY for a unit that rode over from an UNCHANGED
      file (the caller passes that set — the extract cache's units) AND
      whose anchor the baseline actually ruled;
    - fresh/changed units NEVER inherit (ruled_via="fresh") — new code
      always waits for a human;
    - carried units are honest about it: ruled_via="carried", and the
      stats name the baseline and the carried counts.
    """
    unchanged = set(unchanged_anchors)
    prev = {x["anchor"]: x for x in (baseline or {}).get("units") or []}
    out_units = []
    counts = {"ratified": 0, "disputed": 0, "deferred": 0}
    carried = {"ratified": 0, "disputed": 0}
    for u in draft.get("units", []):
        a = u["anchor"]
        p = prev.get(a)
        s = (p or {}).get("status")
        rec = {**u}
        if a in unchanged and s in ("ratified", "disputed"):
            status, via = s, "carried"
            carried[s] += 1
            # provenance rides the carry — a delta must never strip WHO
            # ruled
            if p.get("ruled_by"):
                rec["ruled_by"] = p["ruled_by"]
        elif a in unchanged:
            status, via = "deferred", "unruled"      # was never ruled
        else:
            status, via = "deferred", "fresh"        # new/changed code
        counts[status] += 1
        out_units.append({**rec, "status": status, "ruled_via": via})
    stats = dict(draft.get("stats", {}))
    ruled = counts["ratified"] + counts["disputed"]
    stats["ratification"] = {
        **counts,
        "coverage": round(ruled / max(1, len(out_units)), 3),
        "carried": {"from": baseline_name or "baseline", **carried},
    }
    # a delta must never silently lose the SECOND question's answer either;
    # the proposal content hash is what keeps a carried parameterization
    # ruling honest (it stops describing the code the moment a binding
    # moves, and the wall refuses on the hash). A malformed baseline (a
    # list, a string — anything not an object keyed by cluster id) must
    # refuse in plain words, not crash with a raw dict()/AttributeError —
    # the same guard `_parameterizations` applies at rulings-file
    # ingest, applied here on the read side.
    carried_params = (baseline or {}).get("parameterizations")
    if carried_params is not None and not isinstance(carried_params, dict):
        raise ValueError(
            f"the baseline map's parameterizations block is a "
            f"{type(carried_params).__name__}, not an object keyed by "
            f"cluster id — refusing to carry a malformed map")
    return {"repo": draft.get("repo", ""),
            "engine": draft.get("engine", ""),
            "ratified_from": {"engine": draft.get("engine", ""),
                              "draft_units": len(draft.get("units", [])),
                              "carried_from": baseline_name or "baseline"},
            "units": out_units,
            "parameterizations": dict(carried_params or {}),
            "families": draft.get("families", []),
            "stats": stats,
            "ignored": {"bulk": [], "queue": []}}


def build_ratified(draft: dict, rulings: dict, prior: dict = None) -> dict:
    """`prior` = the run's existing ratified map, if any. A unit the new
    rulings leave at 'defer' (the page's untouched default) KEEPS its prior
    ruling — defer means NO NEW RULING, never un-rule. Without this, ruling
    the residual queue after a carry-over would wipe every carried
    ruling. An explicit keep/wrong/accept/
    reject always wins — the human's newest word is the authority."""
    units = draft.get("units", [])
    bulk, queue = queue_units(units)
    bulk_r = (rulings or {}).get("bulk") or {}
    queue_r = (rulings or {}).get("queue") or {}
    # the per-UNIT channel: rules ANY unit individually, so a unit in a
    # bulk group can be ruled without accepting its whole group and
    # ratifying the group's other members as a side effect. An
    # explicit per-unit word is the human's NEWEST word and overrides the
    # group/queue channels; 'defer' declines to rule here and falls
    # through. decided_by records WHO ruled and HOW on every explicitly
    # ruled unit (authority may be delegated, never invisible).
    unit_r = (rulings or {}).get("units") or {}
    decided_by = (rulings or {}).get("decided_by") or ""
    if not isinstance(decided_by, str):
        raise ValueError(f"decided_by must be a string naming who ruled "
                         f"and how, got {type(decided_by).__name__}")
    decided_by = decided_by.strip()[:300]
    prior_ruled = {x["anchor"]: x for x in (prior or {}).get("units") or []
                   if x.get("status") in ("ratified", "disputed")}

    for gid, v in bulk_r.items():
        if v not in _BULK_VALUES:
            raise ValueError(f"invalid bulk ruling {v!r} for group {gid!r} "
                             f"(allowed: {_BULK_VALUES})")
    for a, v in queue_r.items():
        if v not in _QUEUE_VALUES:
            raise ValueError(f"invalid queue ruling {v!r} for {a!r} "
                             f"(allowed: {_QUEUE_VALUES})")
    for a, v in unit_r.items():
        if v not in _QUEUE_VALUES:
            raise ValueError(f"invalid unit ruling {v!r} for {a!r} "
                             f"(allowed: {_QUEUE_VALUES})")

    # the parameterization block. A rulings file that says nothing about a
    # cluster's parameterization leaves the prior ruling standing — the same "defer
    # means NO NEW RULING, never un-rule" law the unit channel above keeps.
    parameterizations = dict((prior or {}).get("parameterizations") or {})
    parameterizations.update(_parameterizations(rulings, decided_by))

    group_of = {}
    for i, g in enumerate(bulk):
        for m in g["members"]:
            group_of[m["anchor"]] = f"g{i}"
    known_groups = {f"g{i}" for i in range(len(bulk))}
    queue_anchors = {q["anchor"] for q in queue}

    all_anchors = {x["anchor"] for x in units}
    ignored = {"bulk": sorted(g for g in bulk_r if g not in known_groups),
               "queue": sorted(a for a in queue_r if a not in queue_anchors),
               "units": sorted(a for a in unit_r if a not in all_anchors)}

    out_units = []
    counts = {"ratified": 0, "disputed": 0, "deferred": 0}
    for u in units:
        a = u["anchor"]
        uv = unit_r.get(a)
        if uv == "keep":
            status, via = "ratified", "unit-ruling"
        elif uv == "wrong":
            status, via = "disputed", "unit-ruling"
        elif a in queue_anchors:
            v = queue_r.get(a)
            if v == "keep":
                status, via = "ratified", "ruling"
            elif v == "wrong":
                status, via = "disputed", "ruling"
            else:                      # explicit defer or not ruled yet
                status, via = "deferred", "ruling" if v else "unruled"
        else:
            v = bulk_r.get(group_of[a])
            if v == "accept":
                status, via = "ratified", "bulk-accept"
            elif v == "reject":
                status, via = "disputed", "bulk-reject"
            else:
                status, via = "deferred", "unruled"
        rec = {**u, "status": status, "ruled_via": via}
        if status == "deferred" and a in prior_ruled:
            # no new ruling given: the prior human ruling stands,
            # its attribution included
            p = prior_ruled[a]
            rec["status"] = status = p["status"]
            rec["ruled_via"] = p.get("ruled_via", "ruling")
            if p.get("ruled_by"):
                rec["ruled_by"] = p["ruled_by"]
        elif decided_by and via in ("unit-ruling", "ruling",
                                    "bulk-accept", "bulk-reject"):
            rec["ruled_by"] = decided_by
        counts[status] += 1
        out_units.append(rec)

    stats = dict(draft.get("stats", {}))
    ruled = counts["ratified"] + counts["disputed"]
    stats["ratification"] = {**counts,
                             "coverage": round(ruled / max(1, len(units)), 3)}
    return {"repo": draft.get("repo", ""),
            "engine": draft.get("engine", ""),
            "ratified_from": {"engine": draft.get("engine", ""),
                              "draft_units": len(units)},
            "units": out_units,
            "parameterizations": parameterizations,
            "families": draft.get("families", []),
            "stats": stats,
            "ignored": ignored}
