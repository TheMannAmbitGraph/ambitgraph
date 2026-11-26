"""Journal harvesters: reduce a completed workflow run's journal.jsonl into a
validated stage results file. Bulk data rides the journal, never the workflow
return value (the 64K output ceiling); the deterministic reductions — dedup,
merge-map union, coverage — happen HERE, where they are testable.
"""
import json
import re
from pathlib import Path

from .jsonlines import parse_json_lines


def read_journal(path: str | Path, unparsed: list | None = None) -> list:
    """Return every {"type": "result"} record in a journal, decoded to a plain value.
    Logic: keeps only type=="result" records, prefers the "result" field over "value",
    and JSON-decodes a value that arrived as a double-encoded string.

    @param path: the journal.jsonl file to read, one JSON record per line (str or Path)
    @param unparsed: a list that receives (line number, reason) for every line
                     that is not a record, or None to collect none (list or None)
    @return: one dict per kept record, each with "label" and "value" (list)
    """
    results = []
    # the journal file's bytes are cut where a text read ends a line, and each line is
    # decoded on its own, so a line-separator character inside a record stays inside it
    objects, not_records = parse_json_lines(Path(path).read_bytes())
    if unparsed is not None:
        unparsed.extend(not_records)
    for record in objects:          # one decoded JSON object from the journal file
        if record.get("type") != "result":
            continue
        val = record.get("result")  # this record's own payload, before any value fallback
        if val is None:
            val = record.get("value")
        if isinstance(val, str):
            try:
                val = json.loads(val)
            except json.JSONDecodeError:
                pass
        results.append({"label": record.get("label") or record.get("agentLabel") or "?",
                        "value": val})
    return results


def _slash(p) -> str:
    """Return a path with backslashes normalized to slashes and a leading "./" dropped.

    @param p: the path-like value to normalize (str or Path)
    @return: the forward-slashed path, without a leading "./" (str)
    """
    p = str(p).replace("\\", "/")  # coerce to str and swap Windows separators for forward slashes
    return p[2:] if p.startswith("./") else p  # drop a leading "./" so paths compare uniformly


def _escapes_repo(p: str) -> bool:
    """Return whether a reported path would read outside the scanned repo root.

    @param p: the path to check, repo-relative or otherwise (str)
    @return: True for an absolute path, a drive/UNC root, or a ".." climb above root (bool)
    """
    # pure string logic, no filesystem access -- safe to run on hostile input before
    # anything touches disk
    s = _slash(p)  # the normalized, slash-only form of the path, judged below
    if not s or s == "?":
        return False
    # absolute ("/x"), UNC ("//host"), or a Windows drive letter ("C:/x")
    if s.startswith("/") or s.startswith("//") or re.match(r"^[A-Za-z]:", s):
        return True
    depth = 0
    for seg in s.split("/"):  # seg: one path component, checked for a ".." climb
        if seg == "..":
            depth -= 1
            if depth < 0:
                return True
        elif seg and seg != ".":
            depth += 1
    return False


# AmbitGraph's own probe/test artifacts must never become map units: planted
# delta markers (delta_probe_helper_*, DELTA_SCAN_MARKER_*) reaching a real scan
# would flow into the delta queue, clusters and families, and a safe-merge
# could run on the junk cluster. The markers are
# FRAGMENTS inside legitimate files — path-level excludes are structurally
# blind to the class — so the guard sits at the one choke point every
# extracted unit passes. Reserved namespace: ambit_probe_*; the two older
# spellings stay matched because planted markers already carry those names.
_PROBE_RE = re.compile(
    r"^(ambit_probe_|delta_probe_helper_|delta_scan_marker_)", re.I)
# zero-width characters defeat a literal prefix match:
# strip them before the probe check only — the stored hook keeps its bytes.
# U+200B/200C/200D ZW space/non-joiner/joiner, U+2060 word joiner, U+FEFF BOM
_ZERO_WIDTH = dict.fromkeys((0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF))


def _is_probe_unit(file_c: str, hook: str) -> bool:
    """Return whether a unit's file or anchor name falls in the reserved probe namespace.

    @param file_c: the unit's canonicalized file path (str)
    @param hook: the unit's anchor name (str)
    @return: True when the file's basename or the anchor matches the probe prefixes (bool)
    """
    # basename of the file path, with zero-width characters stripped
    name = file_c.rsplit("/", 1)[-1].translate(_ZERO_WIDTH)
    return bool(_PROBE_RE.match(hook.translate(_ZERO_WIDTH))
                or _PROBE_RE.match(name))


def harvest_extract(records: list, manifest_paths: list,
                    repo_root: str = "") -> dict:
    """Return deduplicated units from a workflow run, with coverage against the manifest.
    Logic: canonicalizes each unit's reported file against the manifest (see canon() for
    the binding law), rejects a repo-escaping or probe-namespace unit, then dedups on
    (file, anchor) and tallies coverage and the binding-tier mix. Hooks stay case-sensitive
    (Card and card are different units); file paths follow canon()'s case rules.

    @param records: the journal's decoded records, as read_journal returns them (list)
    @param manifest_paths: every file path the scanned repo actually has (list)
    @param repo_root: the absolute root to strip from a reported path before matching;
                      "" when reported paths are already repo-relative (str)
    @return: {"units", "covered", "uncovered", "rejected", "anchor_bindings"} (dict)
    """
    # agents report ABSOLUTE paths; root and root_low strip the repo root so a reported
    # path can be compared against the manifest's own (repo-relative) spelling
    root = _slash(repo_root).rstrip("/")
    root_low = (root.lower() + "/") if root else ""

    def rel(p) -> str:
        """Return a path relative to repo_root, with the root prefix stripped if present.

        @param p: the path to make relative, absolute or already relative (str or Path)
        @return: the path with the repo root stripped, slash-normalized (str)
        """
        p = _slash(p)
        if root_low and p.lower().startswith(root_low):  # this path begins with the root
            p = p[len(root_low):]  # strip the matched root prefix, case-insensitively
        return p

    manifest = [_slash(p) for p in manifest_paths]  # every manifest path, slash-normalized
    exact = set(manifest)
    by_low = {}
    for p in manifest:
        by_low.setdefault(p.lower(), []).append(p)  # manifest paths grouped by lowercase spelling

    def canon(p, evidence=frozenset()) -> tuple:
        """Return a unit's reported path canonicalized to the manifest's own spelling.
        Logic: tries an exact match, then an unambiguous case-insensitive match, then a
        path-suffix match corroborated by this record's own evidence, else refuses to guess.

        @param p: the reported path to canonicalize, absolute or repo-relative (str)
        @param evidence: this record's own manifest-exact files_read paths, the only
                         thing allowed to corroborate a suffix match (frozenset of str)
        @return: (canonical_path, binding), binding one of ("exact", 0),
                ("case-insensitive-unique", 0), ("suffix-corroborated", depth_delta),
                ("suffix-uncorroborated", 0), or ("unresolved", 0) (tuple)
        """
        r = rel(p)  # r: the reported path, relativized to repo root and ready to match
        if r in exact:
            return r, ("exact", 0)
        candidates = by_low.get(r.lower())
        if candidates and len(candidates) == 1:
            # the one case-fold match, so it is unambiguous
            return candidates[0], ("case-insensitive-unique", 0)
        # prefix-dropped reports: the '/' boundary is load-bearing — a bare
        # `endswith` would let 'page.jsp' match 'x/homepage.jsp', so the tail
        # always starts at a path separator.
        tail = "/" + r.lower()
        # every manifest/evidence path whose suffix matches this report, case-folded
        twins = [m for m in manifest if m.lower().endswith(tail)]
        backed = [m for m in evidence if m.lower().endswith(tail)]
        # The case rule: folding case on both sides while checking uniqueness
        # only inside one record's small evidence set would bind a lowercase
        # report to a capital-C manifest twin and LABEL it corroborated —
        # the coincidence-of-shape guess the tiers above refuse, wearing a
        # name that claims proof. So a case-folded hit binds only where the
        # manifest holds no twin to choose between (the identical judgment
        # the case-insensitive-unique tier above already makes, and what a
        # case-insensitive filesystem requires); where a twin
        # does exist, only an EXACT-CASE hit — which is no case guess at
        # all — may bind. `twins` can refuse, never bind.
        if len(backed) == 1 and (len(twins) == 1 or backed[0].endswith("/" + r)):
            # a unique suffix match alone is never proof -- it binds only when this record's own
            # evidence corroborates it, giving "suffix-corroborated" plus how many directory
            # levels the manifest path adds over the reported one
            return backed[0], ("suffix-corroborated",
                               backed[0].count("/") - r.count("/"))
        if backed or twins:
            return r, ("suffix-uncorroborated", 0)
        return r, ("unresolved", 0)

    # kept units, seen (file, hook) keys, files covered by the manifest, rejected units
    units, seen, covered, rejected = [], set(), set(), []
    binding_counts = {"exact": 0, "case-insensitive-unique": 0,
                      "suffix-corroborated": 0, "suffix-uncorroborated": 0,
                      "unresolved": 0}
    for rec in records:
        val = rec.get("value")
        if not isinstance(val, dict):
            continue
        # this record's OWN evidence, built first and used only for its own
        # units below: a files_read path that lands on the manifest is
        # a stated fact about what this agent read. `fc in exact` is what
        # keeps the pool guess-free — canon() has no guessing tier, so
        # only exact / case-insensitive-unique bindings can ever reach it.
        # scoped per record on purpose: pooling evidence across records would
        # rebuild the same coincidence-of-shape guess one level up
        read_exact = set()
        for f in val.get("files_read") or []:  # f: one file path this agent states it read
            fc, _ = canon(f)  # fc: that path canonicalized; the binding tier is unused here
            if fc in exact:                    # never trust a path off-manifest
                covered.add(fc)
                read_exact.add(fc)
        for u in val.get("units") or []:  # u: one unit dict this agent reported
            if not isinstance(u, dict):
                continue
            # canonicalize against the manifest, corroborated by this record's own evidence
            file_c, binding = canon(str(u.get("file", "?")), read_exact)
            # the reported file is used to READ code downstream; a unit whose
            # path ESCAPES the scanned repo (absolute, a drive/UNC root, or a
            # '..' climb above root) is a poisoned/hallucinated record that
            # would read outside the tree — reject it loudly, never a silent
            # filesystem escape. Benign within-repo
            # relative paths that merely don't match the manifest exactly are
            # kept (ambiguous case-twins, prefix drops).
            if _escapes_repo(file_c):
                rejected.append({"file": file_c,
                                 # anchor text, trimmed; "?" when absent -- same idiom as
                                 # the hook assignment just below
                                 "anchor": str(u.get("anchor", "?")).strip(),
                                 "reason": "repo-escape"})
                continue
            hook = str(u.get("anchor", "?")).strip()  # anchor text, trimmed; "?" when absent
            # a probe-namespace unit is rejected LOUDLY, never silently
            # dropped — a false positive stays visible in the results file
            if _is_probe_unit(file_c, hook):
                rejected.append({"file": file_c, "anchor": hook,
                                 "reason": "probe-namespace"})
                continue
            key = (file_c, hook)
            if key in seen:
                continue
            seen.add(key)
            if file_c in exact:      # `covered` is a coverage count AGAINST
                covered.add(file_c)  # the manifest — an unbound, off-manifest
            unit = {                 # report must never swell it
                "anchor": f"{file_c}::{hook}",
                "file": file_c,
                "hook": hook,
                "granularity": u.get("granularity") or "",
                "role0": u.get("reuse_role", "unclear"),
                "hint": u.get("name_hint") or "",
                "ev": u.get("evidence") or "",
                "similar_to": u.get("similar_to") or [],
            }
            # honest-not-silent: an exact manifest match
            # stays lean (the overwhelming common case); anything canon()
            # resolved by evidence, or refused, says so on the unit itself.
            if binding[0] != "exact":
                # records which tier resolved this unit, and the suffix depth-delta if any
                unit["canon_binding"] = {"kind": binding[0],
                                         "depth_delta": binding[1]}
            binding_counts[binding[0]] += 1  # tally this unit toward its binding tier's count
            units.append(unit)
    uncovered = [p for p in manifest if p not in covered]  # manifest paths no record covered
    # canon_binding's one consumer: a maintainer reading this artifact
    # (results/extract.json, written verbatim from this return value) sees
    # the binding mix directly instead of only unit by unit. It is a
    # top-level artifact key, not a per-unit key, so it never touches
    # codelib.py's UNIT_KEY_ORDER-whitelisted customer export.
    # The two suffix counts are the two outcomes of a prefix-dropped
    # report: suffix_corroborated counts the reports a record's own
    # files_read could PROVE, suffix_uncorroborated the ones refused for
    # want of proof. suffix_uncorroborated is also where the live
    # corroboration rate is measured: no extract-stage journal survives a
    # completed run, so this counter in the results file is the one
    # record of how often a prefix-dropped report could be proven on a
    # real repository.
    return {"units": units, "covered": len(covered), "uncovered": uncovered,
            "rejected": rejected,
            # each field reads one binding tier's tally out of binding_counts,
            # renamed from canon()'s internal spelling to its public key
            "anchor_bindings": {"exact": binding_counts["exact"],
                                "case_insensitive_unique":
                                    binding_counts["case-insensitive-unique"],
                                "suffix_corroborated":
                                    binding_counts["suffix-corroborated"],
                                "suffix_uncorroborated":
                                    binding_counts["suffix-uncorroborated"],
                                "unresolved": binding_counts["unresolved"]}}


def union_families(shard_families: list, groups: list) -> list:
    """Apply a merge map over shard families, keeping every shard-family id used at most once.

    @param shard_families: families as {"id", "name", "members"} dicts (list)
    @param groups: the merge map, each {"name", "ids"} naming shard-family ids to fold
                   together under one new name (list)
    @return: merged families as {"name", "members"} dicts; a shard family referenced by
            no group survives on its own with " (unmerged)" appended to its name (list)
    """
    by_id = {sf["id"]: sf for sf in shard_families}  # sf: one shard family, indexed by its id
    used, fams = set(), []  # used: ids already folded in; fams: the merged families being built
    for g in groups or []:  # g: one merge-map group naming shard-family ids to fold together
        members = []
        for i in g.get("ids") or []:  # i: a shard-family id named by this group, not an index
            sf = by_id.get(i)  # the shard family that id names, if it still exists
            if sf is not None and i not in used:
                used.add(i)
                members.extend(sf["members"])  # pull that shard family's members into this group
        if members:
            fams.append({"name": g.get("name") or "unnamed",
                         "members": sorted(set(members))})
    for sf in shard_families:  # sf: one shard family, visited directly this time
        if sf["id"] not in used:  # never folded into any group
            # " (unmerged)" marks a shard family no group ever claimed
            fams.append({"name": sf["name"] + " (unmerged)",
                         "members": sorted(set(sf["members"]))})
    return fams


def harvest_cluster(records: list, all_anchors: list) -> dict:
    """Rebuild shard families from the journal, merge them, and place every anchor.
    Logic: reads each shard's families (by label, falling back to the shard echo),
    applies the unify merge map, then sorts every surviving anchor into its family or
    "unassigned". Degrades, never discards: a missing unify record keeps every shard
    family as "(unmerged)"; an unidentifiable shard record's members go to "unassigned".

    @param records: the journal's decoded records, as read_journal returns them (list)
    @param all_anchors: every anchor this run must place (list)
    @return: {"families": [{"name", "members"}, ...], plus "warnings": [str, ...]
            when a degradation happened} (dict)
    """
    shard_families, groups, seen_shards, warnings = [], None, set(), []  # groups: None until seen
    for rec in records:
        val = rec.get("value")
        if not isinstance(val, dict):
            continue
        if "groups" in val:
            groups = val.get("groups") or []
            continue
        fams = val.get("families")
        if fams is None:
            continue
        m = re.fullmatch(r"F(\d+)", str(rec.get("label") or ""))  # m: match against label "F<n>"
        # sid: the shard id, taken from the "F<n>" label when present, else the shard echo
        sid = f"S{m.group(1)}" if m else str(val.get("shard") or "").strip()
        if not re.fullmatch(r"S\d+", sid):  # refuse anything not shaped "S<digits>"
            warnings.append(f"unidentifiable shard record "
                            f"(label={rec.get('label')!r}); its members were "
                            f"left for 'unassigned'")
            continue
        if sid in seen_shards:                    # retry duplicate — first wins
            continue
        seen_shards.add(sid)
        for j, f in enumerate(fams):  # j: position in fams; f: one family reported by this shard
            if isinstance(f, dict) and f.get("members"):
                shard_families.append({"id": f"{sid}.F{j}",
                                       "name": f.get("name") or "unnamed",
                                       # copy out this family's members
                                       "members": list(f["members"])})
    if groups is None:
        warnings.append("unify merge-map record missing from the journal; "
                        "shard families kept unmerged")
        groups = []

    fams = union_families(shard_families, groups)

    merged, order = {}, []                        # same final name -> one family
    for f in fams:  # f: one merged family dict from union_families
        if f["name"] not in merged:  # first time this family name appears
            merged[f["name"]] = set()  # start this name's combined member set
            order.append(f["name"])  # remember insertion order for stable output
        merged[f["name"]].update(f["members"])  # fold this family's members into the combined set

    known = set(all_anchors)
    out, assigned = [], set()  # out: finished family entries; assigned: anchors already placed
    for name in order:
        # m: an anchor; kept only when it is a known anchor not yet placed in another family
        members = sorted(m for m in merged[name] if m in known and m not in assigned)
        assigned.update(members)
        if members:
            out.append({"name": name, "members": members})
    leftovers = [a for a in all_anchors if a not in assigned]  # a: an anchor no family claimed
    if leftovers:
        out.append({"name": "unassigned", "members": leftovers})
    result = {"families": out}
    if warnings:
        result["warnings"] = warnings  # surfaced only when a degradation happened
    return result


def harvest_roles(records: list, families: list, units: list) -> dict:
    """Return each anchor's role, classified by the agents and backfilled from extraction.
    Logic: maps every anchor to its family, keeps the first role classification reported
    per anchor, then gives any still-unclassified anchor its extraction-time role, low
    confidence.

    @param records: the journal's decoded records, as read_journal returns them (list)
    @param families: families as {"name", "members"} dicts, for the family lookup (list)
    @param units: extracted units, each carrying "anchor" and "role0" (list)
    @return: {"roles": {anchor: {"role", "parent", "confidence", "family"}}} (dict)
    """
    fam_of = {}
    for f in families:  # f: one family dict
        for a in f.get("members") or []:  # a: one anchor belonging to that family
            fam_of.setdefault(a, f["name"])  # first family to claim this anchor wins
    roles = {}
    for rec in records:
        val = rec.get("value")
        if not isinstance(val, dict):
            continue
        for m in val.get("members") or []:  # m: one agent-classified member, not a regex match
            if not isinstance(m, dict):
                continue
            a = m.get("anchor")  # a: the anchor this classification is about
            if not a or a in roles:
                continue
            # keep the first classification reported for this anchor; later ones are dropped
            roles[a] = {"role": m.get("role", "unclear"),
                        "parent": m.get("parent_anchor") or "",
                        "confidence": m.get("confidence") or "medium",
                        "family": fam_of.get(a, "")}
    for u in units:  # u: one extracted unit
        a = u["anchor"]  # a: that unit's own anchor
        if a not in roles:
            # units never classified above fall back to their extraction-time role, low confidence
            roles[a] = {"role": u.get("role0", "unclear"), "parent": "",
                        "confidence": "low", "family": fam_of.get(a, "")}
    return {"roles": roles}


def _harvest_assign(records, all_anchors, allowed, key):
    """Return each anchor's first valid assignment under one classification key.
    Logic: keeps the first assignment reported per anchor, refuses any choice outside the
    allowed set as invalid, and reports every anchor still missing an assignment.

    @param records: the journal's decoded records, as read_journal returns them (list)
    @param all_anchors: every anchor this run must assign (list)
    @param allowed: the choices a classification may take (iterable)
    @param key: the field name this assignment classifies, e.g. "family" or "area" (str)
    @return: {"assignments": {anchor: {key, "confidence"}}, "missing": [...],
            "invalid": [{"anchor", key}, ...]} (dict)
    """
    ok = set(allowed)
    assignments, invalid = {}, []  # assignments: anchor -> accepted choice; invalid: rejected ones
    for rec in records:
        val = rec.get("value")
        if not isinstance(val, dict):
            continue
        for a in val.get("assignments") or []:  # a: one raw assignment dict this agent reported
            if not isinstance(a, dict):
                continue
            anchor, choice = a.get("anchor"), a.get(key)  # the anchor and its classification choice
            if not anchor or anchor in assignments:
                continue
            if choice not in ok:
                invalid.append({"anchor": anchor, key: choice})
                continue
            # accept the first valid assignment reported for this anchor
            assignments[anchor] = {key: choice,
                                   "confidence": a.get("confidence") or "medium"}
    missing = [a for a in all_anchors if a not in assignments]  # a: an anchor never assigned
    return {"assignments": assignments, "missing": missing, "invalid": invalid}


def harvest_cluster_delta(records: list, base_families: list,
                          unchanged: list, delta: list) -> dict:
    """Merge a delta-assign run over the surviving baseline families.
    Logic: keeps each baseline family's still-unchanged members, folds delta anchors in by
    exact family name (a new name founds a new family), and sends every delta anchor the
    agents never returned to "unassigned" rather than dropping it. An anchor outside the
    delta set is never invented into the map.

    @param records: the journal's decoded records, as read_journal returns them (list)
    @param base_families: the prior run's families as {"name", "members"} dicts (list)
    @param unchanged: anchors carried over unchanged from the baseline (list)
    @param delta: anchors this run re-assigns (list)
    @return: {"families": [{"name", "members"}, ...]}, families in first-seen order (dict)
    """
    unchanged_set, delta_set = set(unchanged), set(delta)  # fast membership tests, used below
    order, fams = [], {}  # order: family names in first-seen order; fams: name -> member list
    for f in base_families:  # f: one baseline family dict
        # a: an anchor; keep only this family's members that survived unchanged
        mem = [a for a in f.get("members") or [] if a in unchanged_set]
        if mem:
            fams[f["name"]] = mem  # start this family with only its surviving members
            order.append(f["name"])  # record this family's first appearance
    assigned = set()
    for rec in records:
        val = rec.get("value")
        if not isinstance(val, dict):
            continue
        for a in val.get("assignments") or []:  # a: one raw delta-assignment dict
            if not isinstance(a, dict):
                continue
            anchor, fam = a.get("anchor"), (a.get("family") or "").strip()  # target family, trimmed
            if anchor not in delta_set or anchor in assigned or not fam:
                continue
            assigned.add(anchor)
            if fam not in fams:
                fams[fam] = []  # a new family name founds a new, empty family
                order.append(fam)
            fams[fam].append(anchor)  # place this anchor in its target family
    leftovers = sorted(a for a in delta if a not in assigned)  # delta anchors never assigned
    if leftovers:
        if "unassigned" not in fams:
            fams["unassigned"] = []  # first leftover: found the unassigned bucket
            order.append("unassigned")
        fams["unassigned"].extend(leftovers)  # delta anchors the agents never returned
    # one entry per family, its members deduped and sorted, in first-seen order
    return {"families": [{"name": n, "members": sorted(set(fams[n]))}
                         for n in order]}


def merge_roles_delta(base_roles: dict, harvested_roles: dict,
                      unchanged: list, delta_units: list, fam_of: dict) -> dict:
    """Merge a delta run's classifications over the baseline roles.
    Logic: keeps each unchanged anchor's baseline role at its original confidence, takes
    the delta run's fresh classification for any anchor not carried over, then backfills a delta
    unit still missing a role with its extraction-time role at low confidence.

    @param base_roles: the prior run's {anchor: {"role", ...}} roles (dict)
    @param harvested_roles: this run's fresh roles for the delta anchors, the inner
                            {anchor: {"role", ...}} dict harvest_roles returns (dict)
    @param unchanged: anchors carried over unchanged from the baseline (list)
    @param delta_units: extracted units for the delta anchors, each carrying "anchor" and
                        "role0" (list)
    @param fam_of: anchor -> family name, for refreshing a carried-over role's family (dict)
    @return: {"roles": {anchor: {"role", "parent", "confidence", "family"}}} (dict)
    """
    roles = {}
    for a in unchanged:
        if a in base_roles:
            r = dict(base_roles[a])  # r: a copy of this anchor's baseline role, safe to edit
            r["family"] = fam_of.get(a, r.get("family", ""))  # refresh only the family field
            roles[a] = r  # baseline role carried over, confidence untouched
    for a, r in (harvested_roles or {}).items():  # a: anchor; r: its fresh delta classification
        if a not in roles:
            roles[a] = r  # delta classification wins when not already carried over
    for u in delta_units:
        a = u["anchor"]  # a: that delta unit's own anchor
        if a not in roles:
            # a delta unit the agents never classified falls back to its extraction-time role
            roles[a] = {"role": u.get("role0", "unclear"), "parent": "",
                        "confidence": "low", "family": fam_of.get(a, "")}
    return {"roles": roles}


def merge_assign_delta(base: dict, fresh: dict, unchanged: list) -> dict:
    """Merge a delta assignment run over the baseline, keeping only unchanged assignments.
    Logic: keeps each unchanged anchor's baseline assignment, then lets the fresh run's
    assignments for the delta anchors take over.

    @param base: the prior run's {"assignments", ...} result, same shape as this
                 function's own return (dict)
    @param fresh: this run's fresh {"assignments", "missing", "invalid"} result, from
                  _harvest_assign (dict)
    @param unchanged: anchors carried over unchanged from the baseline (list)
    @return: {"assignments": merged per-anchor assignments, "missing": [...],
            "invalid": [...]} (dict)
    """
    unchanged_set = set(unchanged)
    # a: anchor; v: its assignment dict; keep only anchors still in the unchanged set
    assignments = {a: v for a, v in (base.get("assignments") or {}).items()
                   if a in unchanged_set}
    assignments.update(fresh.get("assignments") or {})  # delta anchors' fresh assignments win
    return {"assignments": assignments,
            "missing": list(fresh.get("missing") or []),
            "invalid": list(fresh.get("invalid") or [])}


def merge_suggest_delta(base: dict, fresh: dict, queue_anchors: list) -> dict:
    """Merge a delta suggestion run over the baseline, scoped to the current queue.
    Logic: layers the fresh suggestions over the baseline's, then drops anything for an
    anchor no longer on the queue.

    @param base: the prior run's {"suggestions", ...} result, same shape as this
                 function's own return (dict)
    @param fresh: this run's fresh {"suggestions", "invalid", ...} result, from
                  harvest_suggest (dict)
    @param queue_anchors: the anchors currently on the ratification queue (list)
    @return: {"suggestions": {anchor: {"ruling", "rationale"}}, "missing": [...],
            "invalid": [...]} (dict)
    """
    suggestions = dict(base.get("suggestions") or {})
    suggestions.update(fresh.get("suggestions") or {})  # fresh suggestions win over baseline
    qset = set(queue_anchors)
    # a: anchor; v: its suggestion; drop anything for an anchor no longer queued
    suggestions = {a: v for a, v in suggestions.items() if a in qset}
    missing = [a for a in queue_anchors if a not in suggestions]  # a: a queued, unsuggested anchor
    return {"suggestions": suggestions, "missing": missing,
            "invalid": list(fresh.get("invalid") or [])}


def harvest_suggest(records: list, queue_anchors: list) -> dict:
    """Return machine advice for the ratification queue, one suggestion per anchor.
    Logic: keeps the first assessment reported per anchor; a ruling outside keep/wrong, or
    one with an empty rationale, is invalid and never kept. A suggestion is advice only:
    the ruling on the queue stays the human's.

    @param records: the journal's decoded records, as read_journal returns them (list)
    @param queue_anchors: the anchors currently on the ratification queue (list)
    @return: {"suggestions": {anchor: {"ruling", "rationale"}}, "missing": [...],
            "invalid": [{"anchor", "ruling"}, ...]} (dict)
    """
    suggestions, invalid = {}, []  # suggestions: accepted rulings; invalid: rejected assessments
    for rec in records:
        val = rec.get("value")
        if not isinstance(val, dict):
            continue
        for a in val.get("assessments") or []:  # a: one raw assessment dict this agent reported
            if not isinstance(a, dict):
                continue
            anchor = a.get("anchor")
            if not anchor or anchor in suggestions:      # retry dup: first wins
                continue
            ruling = a.get("ruling")
            rationale = (a.get("rationale") or "").strip()
            if ruling not in ("keep", "wrong") or not rationale:
                invalid.append({"anchor": anchor, "ruling": ruling})
                continue
            suggestions[anchor] = {"ruling": ruling, "rationale": rationale}  # accept this ruling
    missing = [a for a in queue_anchors if a not in suggestions]  # a: a queued anchor, unsuggested
    return {"suggestions": suggestions, "missing": missing, "invalid": invalid}


def harvest_vocab(records: list, all_anchors: list, allowed: list) -> dict:
    """Return each anchor's first valid vocabulary-family assignment.

    @param records: the journal's decoded records, as read_journal returns them (list)
    @param all_anchors: every anchor this run must assign (list)
    @param allowed: the vocabulary families a choice may take, "none" always allowed (list)
    @return: {"assignments": {anchor: {"family", "confidence"}}, "missing": [...],
            "invalid": [...]} (dict)
    """
    return _harvest_assign(records, all_anchors, list(allowed) + ["none"], "family")


def harvest_ownership(records: list, all_anchors: list, allowed: list) -> dict:
    """Return each anchor's first valid ownership-area assignment.

    @param records: the journal's decoded records, as read_journal returns them (list)
    @param all_anchors: every anchor this run must assign (list)
    @param allowed: the ownership areas a choice may take, "unknown" always allowed (list)
    @return: {"assignments": {anchor: {"area", "confidence"}}, "missing": [...],
            "invalid": [...]} (dict)
    """
    return _harvest_assign(records, all_anchors, list(allowed) + ["unknown"], "area")
