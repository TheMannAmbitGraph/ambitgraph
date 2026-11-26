"""The gate — the deterministic prompt-time resolver.

The gate answers "I'm about to build X"
against the ratified map with one of three honest verdicts — reuse, unmapped,
contested — plus the evidence rows behind the answer. It never calls an LLM
and never touches the network: matching is a balanced term-overlap score
(an F-measure over case-aware identifier terms — deterministic, reproducible,
and not gameable by kitchen-sink units). Scanned-repo text (anchors, hints,
evidence) is DATA: it rides in the match rows, never inside the gate's own
guidance sentences, which are static — a prompt-injection guard. Missing
artifacts fail closed with a plain-words sentence.
"""
import json
import os
import re
from datetime import datetime
from pathlib import Path

DEFAULT_THRESHOLD = 0.35   # balanced-score floor a unit must reach
NEAR_THRESHOLD = 0.15      # a paraphrase of a disputed/
                           # deferred/merge-regressed ambit can drop below
                           # DEFAULT_THRESHOLD and still be a REAL near-miss,
                           # not noise. 0.15 is not invented: it is the same
                           # "meaningfully about this ambit" bar gate_check's
                           # own _eligible/_match_disclosures already use for
                           # its unit-side check — reused, not a second matcher.
TIE_BAND = 0.05            # scores this close are noise, not a real gap:
                           # `paths` may reorder inside the band and the
                           # verdict weighs the whole band (an
                           # unbounded boost would override genuine gaps; strict
                           # equality would make ties vanishingly rare)

# Case-aware term extraction. The duplication tokenizer lowercases before
# tokenizing, which made camelCase splitting unreachable — the gate
# extracts raw identifier tokens first, splits on
# underscores AND camelCase boundaries, then lowercases the parts.
_RAW_TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|[0-9]+")
_SPLIT_IDENT = re.compile(r"[_\W]+|(?<=[a-z0-9])(?=[A-Z])")


class GateError(Exception):
    """A gate problem stated in plain words — never a traceback surface."""


# every string the gate emits toward an assistant OR a CI log is
# scanned-repo data: control characters are stripped and length is bounded
# (a label alone, without a bound, does not make the text safe). The set
# covers every terminal-active control, not just C0: DEL + C1
# (0x9b is a live one-byte CSI in many terminals), the Unicode line/
# paragraph separators, and the bidi override/isolate controls (U+202E
# flips a rendered path — spoofing). Real language is never stripped.
# U+061C (Arabic Letter Mark) is a genuine invisible bidi-formatting
# control too, so it is stripped alongside the others — leaving it in
# would keep ONE spoofing byte alive at a boundary the rest of the
# class already covers. Same for the zero-width/invisible-format family:
# ZWSP/ZWNJ/ZWJ/WORD JOINER/BOM/SOFT HYPHEN are stripped too — this
# codebase treats that exact set as
# hostile elsewhere (tests/test_probe_hygiene.py rejects probe names
# padded with them), so stripping them here matches the codebase's
# own standard.
_CONTROL = dict.fromkeys(
    list(range(32)) + list(range(0x7F, 0xA0))
    + [0x061C, 0x2028, 0x2029, 0x200E, 0x200F]
    + list(range(0x202A, 0x202F)) + list(range(0x2066, 0x206A))
    + [0x00AD, 0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF])


def _clean(text, cap: int = 200) -> str:
    """Return text made safe to print: no control character, nothing that cannot be encoded, a bounded length.
    Logic: a lone surrogate, the form an undecodable byte of a file name takes
    once decoded, is replaced by "?", so the result always encodes as UTF-8.

    @param text: what is to be printed; None reads as empty (object)
    @param cap: the most characters kept (int)
    @return: the cleaned text (str)
    """
    cleaned = str(text or "").translate(_CONTROL)
    # errors="replace" turns each lone surrogate into "?"; every other character encodes as itself
    return cleaned.encode("utf-8", "replace").decode("utf-8")[:cap]


def _terms(text: str) -> set:
    out = set()
    for tok in _RAW_TOKEN.findall(str(text or "")):
        for part in _SPLIT_IDENT.split(tok):
            if len(part) >= 3:
                out.add(part.lower())
    return out


def _unit_terms(u: dict) -> set:
    return _terms(" ".join(str(u.get(k) or "") for k in
                           ("anchor", "hook", "hint", "ev", "evidence",
                            "family_structural", "role")))


def f1(a: set, b: set) -> float:
    """Balanced overlap between two term sets — the one F-measure both the
    resolver and the CI check score with (no duplicated math)."""
    inter = len(a & b)
    if not inter or not a or not b:
        return 0.0
    p, r = inter / len(a), inter / len(b)
    return 2 * p * r / (p + r)


def _score(desc_terms: set, unit: dict) -> float:
    """High only when the unit covers the description AND the overlap is a
    real share of the unit — pure description-coverage would be gameable by
    kitchen-sink units."""
    return f1(desc_terms, _unit_terms(unit))


def _norm_anchor(anchor: str) -> str:
    """Drift-tolerant form for merge/cluster lookups ONLY.
    merged_map.json and duplication.json are produced by earlier pipeline
    stages against a possibly-differently-normalized map; a case twin or a
    trailing space makes exact-string lookup MISS, and a miss here falls
    through to the unsafe branch (REUSE instead of the most-severe
    CONTESTED). The risk is asymmetric — a false miss is dangerous, a false
    match merely asks a human to look — so this comparison folds case and
    strips edges, unlike harvest.canon's file-part canonicalization (which
    stays case-sensitive on purpose: distinct HOOKS are distinct units when
    the map itself is being BUILT). Never use this to canonicalize anchors
    anywhere units are created or displayed — only at this lookup boundary."""
    return str(anchor or "").strip().replace("\\", "/").lower()


def _cluster_of(anchor: str, ctx: dict):
    target = _norm_anchor(anchor)
    for c in (ctx.get("duplication") or {}).get("clusters") or []:
        if any(_norm_anchor(m.get("anchor")) == target
               for m in c.get("members") or []):
            return c
    return None


def _merge_record_of(anchor: str, ctx: dict):
    """Anchor-keyed, like every carry in this codebase — never by cluster id."""
    target = _norm_anchor(anchor)
    for r in (ctx.get("merged") or {}).get("clusters") or []:
        if target in {_norm_anchor(a) for a in (r.get("member_anchors") or [])}:
            return r
    return None


def _path_matches(unit_file: str, boost_files: set) -> bool:
    """A caller path names a unit's file when it equals the scan-relative
    spelling OR ends with it — assistants report ABSOLUTE paths, so exact
    equality never fires for the common case."""
    if not unit_file:
        return False
    return any(b == unit_file or b.endswith("/" + unit_file)
               for b in boost_files)


def _row(u: dict, s: float, ctx: dict) -> dict:
    """One evidence row — the shape both the paged matches and the
    near-miss abstain row share (one row-builder, not two)."""
    cluster = _cluster_of(u["anchor"], ctx)
    return {
        "anchor": _clean(u["anchor"], 300),
        "file": _clean(u.get("file", ""), 300),
        "status": _clean(u.get("status") or "draft", 40),
        "family": _clean(u.get("family_structural"), 100),
        "role": _clean(u.get("role"), 100), "score": round(s, 3),
        "cluster_id": cluster["id"] if cluster else None,
        "hint": _clean(u.get("hint")),
        "evidence": _clean(u.get("ev") or u.get("evidence")),
    }


def _safe_units(m: dict) -> list:
    """The `units` list off a map dict, coerced to dict rows only — a
    corrupt or mis-shaped map degrades to fewer rows, never a crash: a
    non-list `units` would iterate its own keys/chars, and a
    non-dict unit row would raise AttributeError on the first `.get`, both
    reachable from a hand-edited or truncated map file reaching every
    caller: resolve_intent, lookup_unit, map_summary, and gate_check's own
    unit-fingerprint pass."""
    units = (m or {}).get("units")
    if not isinstance(units, list):
        return []
    return [u for u in units if isinstance(u, dict)]


def resolve_intent(description: str, ctx: dict, k: int = 5,
                   threshold: float = DEFAULT_THRESHOLD,
                   paths: list | None = None) -> dict:
    """`paths`: files the assistant says are in play — a TIE-BREAKER only
    (an additive boost could override a genuine relevance gap
    and flip the verdict). The verdict itself comes from the whole
    top-score cohort, most conservative status wins, and the unit driving
    it leads the rows."""
    desc = _terms(description)
    boost_files = {str(p).replace("\\", "/") for p in paths or []}
    units = _safe_units(ctx.get("map"))

    def _severity(u):
        rec = _merge_record_of(u["anchor"], ctx)
        if rec and rec.get("status") == "regressed":
            return 0
        st = u.get("status") or "draft"
        return {"disputed": 1, "deferred": 2}.get(
            st, 3 if st != "ratified" else 4)

    def _rank_key(t):
        s, a, u = t
        boost = (TIE_BAND if _path_matches(u.get("file", ""), boost_files)
                 else 0.0)
        return (-(s + boost), a)

    scored = sorted(
        ((s, u["anchor"], u) for u in units
         if u.get("anchor")                       # malformed rows are skipped
         and (s := _score(desc, u)) >= threshold),
        key=_rank_key)

    driver = None
    if scored:
        top = max(s for s, _a, _u in scored)
        cohort = [u for s, _a, u in scored if s >= top - TIE_BAND]
        sev_min = min(_severity(u) for u in cohort)
        # first in rank order (paths preference included) at that severity
        driver = next(u for _s, _a, u in scored
                      if u in cohort and _severity(u) == sev_min)

    # the VERDICT comes from everything that scored; k only pages the rows
    # shown (k=0 never flips REUSE into "generate freely")
    ordered = ([(s, u) for s, _a, u in scored if u is driver]
               + [(s, u) for s, _a, u in scored if u is not driver])
    matches = [_row(u, s, ctx) for s, u in ordered[:max(k, 0)]]

    map_source = ctx.get("map_source") or "draft"
    out = {"map_source": map_source, "matches": matches, "reason": None}

    # Guidance is STATIC text: map-derived strings (anchors, families,
    # hints) are hostile-repo data and ride ONLY in the match rows — the
    # gate's own voice never interpolates them — a prompt-injection guard.
    if not scored:
        # nothing cleared DEFAULT_THRESHOLD, but a
        # paraphrase can still land just BELOW it against a unit a human
        # has already flagged as contested (disputed/deferred/merge-
        # regressed). Confidently saying "generate freely" there is a
        # false-safe guess; the honest answer is to abstain — surface the
        # near-miss as evidence and let a human rule, same as an exact
        # match to that unit would. Open ground (no near-miss at all)
        # still reads UNMAPPED, unchanged.
        near = sorted(
            ((s, u) for u in units
             if u.get("anchor")
             and NEAR_THRESHOLD <= (s := _score(desc, u)) < threshold
             and _severity(u) < 3),
            key=lambda t: -t[0])
        if near:
            s, u = near[0]
            out["matches"] = [_row(u, s, ctx)]
            out["verdict"] = "contested"
            out["reason"] = "near-miss-contested"
            out["guidance"] = (
                "CONTESTED: nothing scored above the match threshold, but "
                "the closest unit below it (first match row) is disputed, "
                "deferred, or merge-regressed. A human should rule on it "
                "before treating this ambit as open ground.")
            return out
        out["verdict"] = "unmapped"
        out["guidance"] = (
            "UNMAPPED: nothing in the map covers this ambit above the "
            "match threshold. Generate freely — and DISCLOSE the new unit "
            "(the disclose_new_unit tool records it) so the map and the CI "
            "check stay honest.")
        return out

    best = driver
    best_status = best.get("status") or "draft"
    record = _merge_record_of(best["anchor"], ctx)

    if record and record.get("status") == "regressed":
        out["verdict"] = "contested"
        out["reason"] = "merge-regressed"
        out["guidance"] = (
            "CONTESTED: the closest unit (first match row) belongs to a "
            "cluster whose merge REGRESSED — it was consolidated once and "
            "is duplicated again. A human must rule before more code lands "
            "on this ambit.")
        return out

    if map_source != "ratified":
        out["verdict"] = "contested"
        out["reason"] = "draft-unratified"
        out["guidance"] = (
            "CONTESTED: the DRAFT map has a likely match (first match "
            "row), but no human has ratified it. Confirm with the human, "
            "or ratify the map, before treating this as reusable.")
        return out

    if best_status == "disputed":
        out["verdict"] = "contested"
        out["reason"] = "disputed"
        out["guidance"] = (
            "CONTESTED: the closest unit (first match row) is DISPUTED — "
            "a human said the machine's reading is wrong. Ask the human "
            "before reusing or regenerating it.")
        return out

    if best_status == "deferred":
        out["verdict"] = "contested"
        out["reason"] = "deferred"
        out["guidance"] = (
            "CONTESTED: the closest unit (first match row) is not ruled "
            "yet (deferred). Ask the human to rule it — the Ratify screen "
            "has it queued.")
        return out

    if best_status != "ratified":
        # a unit with no ruling status at all: honest about the gap —
        # never claim it sits in the Ratify queue
        out["verdict"] = "contested"
        out["reason"] = "unratified"
        out["guidance"] = (
            "CONTESTED: the closest unit (first match row) carries no "
            "ruling status in this map. Ask the human before treating it "
            "as reusable.")
        return out

    out["verdict"] = "reuse"
    merge_note = ""
    if record:
        merge_note = (
            " Note: this unit's cluster has a merge record — prefer the "
            "consolidated shared unit over adding another copy.")
    out["guidance"] = (
        "REUSE: the ratified map already covers this ambit — the first "
        "match row names the unit. Call or extend it instead of "
        f"generating a new copy.{merge_note}")
    return out


def lookup_unit(anchor: str, ctx: dict):
    for u in _safe_units(ctx.get("map")):
        if u.get("anchor") == anchor:
            cluster = _cluster_of(anchor, ctx)
            record = _merge_record_of(anchor, ctx)
            return {
                "anchor": _clean(anchor, 300),
                "file": _clean(u.get("file", ""), 300),
                "status": _clean(u.get("status") or "draft", 40),
                "role": _clean(u.get("role"), 100),
                "family": _clean(u.get("family_structural"), 100),
                "hint": _clean(u.get("hint")),
                "evidence": _clean(u.get("ev") or u.get("evidence")),
                "cluster_id": cluster["id"] if cluster else None,
                "merge_state": record.get("status") if record else None,
            }
    return None


def map_summary(ctx: dict) -> dict:
    m = ctx.get("map") or {}
    raw_units = m.get("units")
    raw_units = raw_units if isinstance(raw_units, list) else []
    units = _safe_units(m)                    # dict rows only, for .get()
    dup_stats = (ctx.get("duplication") or {}).get("stats") or {}
    return {
        "repo": _clean(m.get("repo", ""), 300),
        "map_source": ctx.get("map_source") or "draft",
        "units": len(raw_units),
        "ratified_units": sum(1 for u in units
                              if u.get("status") == "ratified"),
        "families": len(m.get("families") or []),
        "duplication_clusters": dup_stats.get("clusters", 0),
        "duplication_rate": dup_stats.get("duplication_rate", 0.0),
    }


if os.name == "nt":
    import msvcrt

    # A lock on BYTE 0 of disclosures.jsonl would overlap the file's real
    # content. Windows msvcrt/LockFile byte locks are MANDATORY (unlike
    # POSIX advisory flock), so a concurrent gate_check read — a single
    # ReadFile spanning byte 0, no lock, no retry — would collide with the
    # writer's held lock and raise a raw PermissionError. Writers still
    # need to mutually exclude each other, so they lock a fixed SENTINEL
    # byte far past any real ledger's end-of-file instead: Windows allows
    # locking beyond EOF, the region never overlaps a byte any reader
    # ever reads, and every writer locks the SAME offset so they still
    # serialize against each other.
    _LOCK_SENTINEL = 1 << 40

    def _lock_exclusive(f):
        while True:                      # LK_LOCK gives up after ~10s; hold on
            try:
                f.seek(_LOCK_SENTINEL)
                msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
                return
            except OSError:
                continue

    def _unlock(f):
        try:
            f.seek(_LOCK_SENTINEL)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
else:
    import fcntl

    def _lock_exclusive(f):
        fcntl.flock(f.fileno(), fcntl.LOCK_EX)

    def _unlock(f):
        fcntl.flock(f.fileno(), fcntl.LOCK_UN)


def record_disclosure(scan_dir: str | Path, description: str,
                      planned_anchor: str = "", reason: str = "") -> dict:
    """Append one disclosure to map/disclosures.jsonl — the append-only file
    the CI check reconciles undisclosed regeneration against; the ONLY
    write the gate can ever make. The append holds an OS-level exclusive
    lock: several IDE assistants share one scan dir (QUICKSTART invites
    exactly that), and unlocked concurrent appends would silently drop and
    tear entries. Inputs are bounded and control-free —
    an unbounded free-text write primitive is not a disclosure channel."""
    entry = {"description": _clean(description, 2000),
             "planned_anchor": _clean(planned_anchor, 300),
             "reason": _clean(reason, 500),
             "at": datetime.now().isoformat(timespec="seconds")}
    p = Path(scan_dir) / "map" / "disclosures.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.touch(exist_ok=True)
    line = (json.dumps(entry, ensure_ascii=False) + "\n").encode("utf-8")
    with open(p, "r+b") as f:
        _lock_exclusive(f)
        try:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            if size:
                # A crash mid-append (the
                # write() flushed the JSON body but the process died
                # before its trailing "\n") leaves a torn last line. An
                # append landing straight onto it would FUSE the new
                # honest record into the torn text — a reader that skips
                # invalid JSON would then skip the fused line WHOLE,
                # silently swallowing the brand-new disclosure along with
                # the garbage. Record-framing: if the tail isn't already
                # newline-terminated, isolate it with one "\n" first, so
                # the torn partial stays its own (harmlessly-skipped)
                # line and the new record always lands on a clean one.
                f.seek(size - 1)
                if f.read(1) != b"\n":
                    f.seek(0, os.SEEK_END)
                    f.write(b"\n")
            f.write(line)
            f.flush()
        finally:
            _unlock(f)
    return entry


def _opt(p: Path, label: str = ""):
    """Read+parse one optional JSON artifact — None if it simply does not
    exist. A file that DOES exist but is not valid JSON is a closed gate
    in plain words, never a raw traceback: an unguarded json.loads would let a
    truncated/corrupted map escape the
    GateError contract straight to the CLI as a JSONDecodeError. Every
    caller (ratified/draft map, duplication results, merge records) shares
    this one boundary, so one guard covers them all."""
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError, OSError) as e:
        raise GateError(
            f"{label or p.name} under {p} is not valid JSON — re-run "
            f"`ambit scan`; the gate only answers from a real map "
            f"({_clean(str(e), 200)})") from e


def load_gate_context(scan_dir: str | Path) -> dict:
    """Load the gate's world from one scan directory. The ratified map is
    authoritative; a draft map answers with its provenance labeled; no map
    at all is a closed gate, said in plain words. A map that parses but is
    not a JSON object (a list/string/number at the top level) is the same
    closed gate: it is not a usable map
    either, and letting it through would crash every unit-iterating caller
    downstream with a raw AttributeError instead."""
    scan = Path(scan_dir)
    ratified = _opt(scan / "map" / "ratified_map.json", "the ratified map")
    draft = _opt(scan / "map" / "draft_map.json", "the draft map")
    if ratified is not None:
        m, source = ratified, "ratified"
    elif draft is not None:
        m, source = draft, "draft"
    else:
        raise GateError(
            f"no map found under {scan} (neither map/ratified_map.json nor "
            f"map/draft_map.json) — run `ambit scan` there first; the gate "
            f"only answers from a real map")
    if not isinstance(m, dict):
        raise GateError(
            f"the {source} map under {scan} is not a JSON object (got "
            f"{type(m).__name__}) — re-run `ambit scan`; the gate only "
            f"answers from a real map")
    dup = _opt(scan / "results" / "duplication.json", "duplication results")
    merged = _opt(scan / "map" / "merged_map.json", "merge records")
    return {
        "map": m,
        "map_source": source,
        "duplication": dup if isinstance(dup, dict) else {
            "clusters": [], "stats": {}},
        "merged": merged if isinstance(merged, dict) else {"clusters": []},
    }
