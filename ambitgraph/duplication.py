"""Near-duplicate unit clusters and the drift inside each.

Fully deterministic (no LLM, no randomness, no salted hashes): token shingles
over an anchor-window snippet per unit, exact Jaccard over an inverted shingle
index, union-find clustering, medoid-based drift. Units whose hook cannot be
located, or whose snippet is too short to fingerprint, are reported honestly
in `unanchored` / `too_short` — never silently clustered or silently dropped.
"""
import re
import zlib
from itertools import combinations
from pathlib import Path

from . import engine_identity, merge

_TOKEN = re.compile(r"[a-z_][a-z0-9_]*|[0-9]+|[^\sa-z0-9_]")


def tokenize(text: str) -> list:
    return _TOKEN.findall(text.lower())


def shingles(tokens: list, k: int) -> set:
    if len(tokens) < k:
        return set()
    joined = [" ".join(tokens[i:i + k]) for i in range(len(tokens) - k + 1)]
    return {zlib.crc32(s.encode("utf-8")) for s in joined}


def jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    return inter / (len(a) + len(b) - inter)


def distinct_sites(cluster: dict) -> list:
    """Cluster members deduplicated by (file, line): several extraction
    units can DESCRIBE the same code site — that is ONE site, not several
    copies. Line values compare as strings (legacy artifacts store them as
    strings, fresh scans as ints)."""
    seen, out = set(), []
    for m in cluster.get("members") or []:
        key = (m["file"], str(m.get("line")))
        if key not in seen:
            seen.add(key)
            out.append(m)
    return out


def is_same_site(cluster: dict) -> bool:
    """True when every member points at one file:line — a scan artifact
    (one site described more than once), never a duplication finding.
    EVERY surface that consumes clusters must apply this test (Map,
    Ratify queue leverage, drift report, explainer examples, merge CLI):
    skipping it lets same-site phantoms dominate the findings."""
    return len(distinct_sites(cluster)) < 2


def real_cluster_rate(dup: dict):
    """Distinct anchors sitting in non-same-site clusters, over the
    fingerprinted-unit denominator — the honest duplication rate. The raw
    harvest stats still count same-site phantoms, so the badge rate can
    read well above the honest drift rate.
    Returns None when the artifact cannot say; callers fall back."""
    if not dup or dup.get("clusters") is None:
        return None
    denom = (dup.get("stats") or {}).get("units_with_snippets") or 0
    if not denom:
        return None
    # distinct SITES, not anchors: a same-site twin inside a REAL cluster
    # still inflates the anchor count
    sites = {(m["file"], str(m.get("line")))
             for c in dup["clusters"] if not is_same_site(c)
             for m in distinct_sites(c)}
    return len(sites) / denom


def _find_line(lines: list, hook: str, symbol_line: int | None = None):
    """First line containing the hook (1-based). Agents report descriptive
    hooks (composites, signatures, prose), so after the literal and the
    bare-selector forms, fall back to the longest identifier-ish tokens.

    `symbol_line`: a resolved
    line from the deterministic symbol plane, consulted FIRST when the
    caller's identity join has already matched this unit's hook to a
    declared symbol (match: exact | unique_token — "the anchor is
    identity, the symbol is truth"). It outranks every heuristic below,
    including the AST path below, because it IS a verified declaration line.

    Everything after it is a SUBSTRING match, not a name match: the honest
    best-effort locator for languages this module has no parser for (JSP,
    CSS, ...), and the disambiguation hint of last resort for Python hooks
    the AST resolver below can't confirm. It is NEVER trusted alone for a
    Python anchor — a shorter identifier that is
    a literal PREFIX of an unrelated, earlier one collides on the first line
    containing either (e.g. `GaugeSensor` vs an
    earlier `GaugeSensorDescription`)."""
    if symbol_line is not None:
        return symbol_line
    needles = [hook]
    stripped = hook.lstrip(".#")
    if stripped and stripped != hook:
        needles.append(stripped)
    tokens = sorted(re.findall(r"[A-Za-z_$][A-Za-z0-9_$-]{3,}", hook),
                    key=len, reverse=True)
    needles.extend(tokens[:5])
    for needle in needles:
        for i, line in enumerate(lines):
            if needle in line:
                return i + 1
    return None


_DEF_HOOK = re.compile(r"^(?:async\s+)?def\s+([A-Za-z_]\w*)\s*\(")
_CLASS_KW_HOOK = re.compile(r"^class\s+([A-Za-z_]\w*)")
_CLASS_HOOK = re.compile(r"^([A-Za-z_]\w*)\s*\(")
_METHOD_HOOK = re.compile(r"^([A-Za-z_]\w*)\.([A-Za-z_]\w*)$")
_ASSIGN_HOOK = re.compile(r"^([A-Za-z_]\w*)\s*[:=]")
_BARE_NAME = re.compile(r"^[A-Za-z_]\w*$")


def _hook_ast_candidates(hook: str) -> list:
    """Every (kind, *names) this hook could name, most-specific first, so
    the AST resolver below can try each until one VERIFIES — never a
    substring guess. Handles the hook shapes the real harvest emits: a
    bare name, a 'def name(...)' / 'async def name(...)' signature, a
    dotted 'Class.method' (the method-in-class shape), a 'class
    ClassName(Base1, Base2)' whole-class header WITH the `class` keyword
    (the literal source line real harvests record — e.g. `class
    Widget(metaclass=MetaWidgetProps, ...)`) or without it (a bare
    'ClassName(Base1, Base2)'), a module-level 'NAME = ...' / 'NAME: TYPE
    = ...' assignment (e.g. `GADGET_TABLE: tuple[...]`), a '
    / '-joined chain of any of the above (multi-hop anchors) —
    resolved candidates stay in HOOK ORDER, never reordered by token
    length, since chain position IS the disambiguating signal a real
    multi-class chain hook carries — and free-text composites/prose,
    where it falls back to the longest identifier-ish tokens, exactly the
    set `_find_line` would have tried, so every one of them still gets
    verified instead of merely matched.

    The `class `-keyword and assignment shapes get candidates of their
    own: left to the token fallback, such a hook can pick a
    base/metaclass or an annotation's class name instead of the unit's
    own name (a `Widget` class header would resolve to its own
    metaclass `MetaWidgetProps`; a `GADGET_TABLE` assignment would
    resolve to the class named in its own type annotation)."""
    hook = hook.strip()
    out = []
    for piece in hook.split(" / "):
        piece = piece.strip()
        m = _DEF_HOOK.match(piece)
        if m:
            out.append(("name", m.group(1)))
            continue
        m = _METHOD_HOOK.match(piece)
        if m:
            out.append(("method", m.group(1), m.group(2)))
            continue
        m = _CLASS_KW_HOOK.match(piece)
        if m:
            out.append(("name", m.group(1)))
            continue
        m = _CLASS_HOOK.match(piece)
        if m:
            out.append(("name", m.group(1)))
            continue
        m = _ASSIGN_HOOK.match(piece)
        if m:
            out.append(("assign", m.group(1)))
            continue
        if _BARE_NAME.match(piece):
            out.append(("name", piece))
    if out:
        return out
    tokens = sorted(dict.fromkeys(
        re.findall(r"[A-Za-z_]\w{3,}", hook)), key=len, reverse=True)
    return [("name", t) for t in tokens[:5]]


def _ast_resolve(text: str, hook: str, hint_line):
    """The first hook candidate (see `_hook_ast_candidates`), IN HOOK
    ORDER, that verifies as a real module-level function, class,
    assignment, or in-class method via `ast` — never a substring guess and
    never picked by token length. It reuses the
    merge-path resolver (`merge.extract_def` / `extract_class` /
    `extract_assign` / `extract_method`, all name+AST with the same
    refuse-on-genuine-ambiguity rule). `hint_line` is consulted ONLY to
    disambiguate a name that is for real bound more than once in the file
    — never as truth (the naive substring locator is often wrong). A
    candidate that resolves ambiguously is skipped, not guessed; when the
    file itself doesn't parse under this interpreter, resolution honestly
    stops (`merge.UnparseableSource` propagates
    unmatched — those units are the corpus's own `unparseable` shape,
    already reported as such elsewhere). Returns a `{"start", "end", ...}`
    block, or None when nothing verifies."""
    for cand in _hook_ast_candidates(hook):
        try:
            if cand[0] == "method":
                block = merge.extract_method(text, cand[1], cand[2],
                                             hint_line=hint_line)
            elif cand[0] == "assign":
                block = merge.extract_assign(text, cand[1],
                                             hint_line=hint_line)
            else:
                block = merge.extract_def(text, cand[1], hint_line=hint_line)
                if block is None:
                    block = merge.extract_class(text, cand[1],
                                                hint_line=hint_line)
        except merge.AmbiguousAnchor:
            continue                     # real name, unresolvable HERE —
                                          # try the next candidate, never guess
        if block is not None:
            return block
    return None


def resolve_line(file: str, lines: list, hook: str) -> dict:
    """The unit's true anchor line — AST-VERIFIED for Python, the
    honest substring best-effort for everything else.
    Returns {"line", "end_line", "verified", "reported_line"}: `line` is
    always the AUTHORITATIVE field every downstream consumer reads;
    `reported_line` is what the naive
    locator alone would have said, kept for provenance; `verified` is
    False whenever `line` is still that same naive guess — a member that
    can't be AST-confirmed records that honestly rather than passing off a
    substring hit as truth. None `line` means genuinely
    unanchored."""
    reported = _find_line(lines, hook)
    if file.endswith(".py"):
        try:
            block = _ast_resolve("\n".join(lines), hook, hint_line=reported)
        except merge.UnparseableSource:
            block = None
        if block is not None:
            return {"line": block["start"] + 1, "end_line": block["end"],
                    "verified": True, "reported_line": reported}
    return {"line": reported, "end_line": None, "verified": False,
            "reported_line": reported}


def extract_snippet(repo: Path, unit: dict, window: int,
                    stop_lines: list | None,
                    symbol_line: int | None = None) -> dict | None:
    """The unit's code window: from its anchor line, `window` lines down, but
    never past the next unit's anchor in the same file (overlapping windows
    would false-cluster neighbors)."""
    path = Path(repo) / unit["file"]
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    # split("\n"), matching merge.py's extractors —
    # splitlines() also breaks on \x0c and friends, which ast's own line
    # numbering (what resolve_line's AST path ultimately trusts) does not.
    lines = text.split("\n")
    hook = unit.get("hook") or unit["anchor"].split("::")[-1]
    # merge rule: a resolved symbol line from the deterministic
    # plane outranks the AST resolver — it IS a verified declaration line
    # from the symbols instrument; resolve_line covers everything else.
    if symbol_line is not None:
        resolved = {"line": symbol_line, "end_line": None,
                    "verified": True, "reported_line": symbol_line}
    else:
        resolved = resolve_line(unit["file"], lines, hook)
    line = resolved["line"]
    if line is None:
        return None
    start = line - 1
    end = min(start + window, len(lines))
    for stop in stop_lines or []:
        if start + 1 < stop <= end:
            end = stop - 1
    return {"line": line, "text": "\n".join(lines[start:end]),
            "line_verified": resolved["verified"],
            "line_reported": resolved["reported_line"],
            "line_end": resolved["end_line"]}


class _UnionFind:
    def __init__(self, n):
        self.parent = list(range(n))

    def find(self, x):
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)


_ID_NUM = re.compile(r"^dup(\d+)$")


def _id_num(cid):
    m = _ID_NUM.match(str(cid or ""))
    return int(m.group(1)) if m else None


def _succession_evidence(fresh_members: list, base_members: list,
                         threshold: float) -> "dict | None":
    """Member-level evidence gate for a `succeeds` mint:
    a file-set match with zero anchor overlap is NOT evidence two clusters
    describe the same code. Minting a link on that alone would join two
    unrelated units that merely live in the same files (for example a pair
    of setup functions and a pair of type aliases defined side by side).

    Pairs each fresh member with its best-Jaccard baseline member IN THE
    SAME FILE (`shingles` -- the hashed shingle set cluster members already
    carry) and requires EVERY pair to clear `threshold` before minting. A
    baseline member with no `shingles` (an artifact written before cluster
    members carried them) is never paired at all, so
    an unsigned baseline always refuses -- silently correct, never a
    retro-guessed provenance. Returns the
    `succeeds_evidence` payload on success, None on refusal."""
    base_by_file = {}
    for bm in base_members:
        base_by_file.setdefault(bm.get("file"), []).append(bm)
    pairs = []
    for fm in fresh_members:
        fresh_sh = set(fm.get("shingles") or [])
        if not fresh_sh:
            return None       # unsigned fresh member: refuse regardless of threshold
        best_sim, best_bm = 0.0, None
        for bm in base_by_file.get(fm.get("file")) or []:
            base_sh = set(bm.get("shingles") or [])
            if not base_sh:
                # an unsigned baseline member
                # must never CONTRIBUTE a candidate pairing -- jaccard()
                # of an empty set is 0.0, which at dup_threshold == 0.0
                # (a value ScanConfig.clamp() permits, and maps every
                # negative threshold onto) would pass `0.0 < 0.0 == False`
                # and mint a fabricated succession. Skipping unsigned
                # candidates here means an all-unsigned file-set match
                # leaves best_bm None -- refused below, independent of
                # threshold.
                continue
            sim = jaccard(fresh_sh, base_sh)
            if best_bm is None or sim > best_sim:
                best_sim, best_bm = sim, bm
        if best_bm is None or best_sim < threshold:
            return None
        pairs.append({"new_anchor": fm.get("anchor"),
                      "old_anchor": best_bm.get("anchor"),
                      "similarity": round(best_sim, 4)})
    return {"method": "shingle-jaccard", "threshold": threshold, "pairs": pairs}


def assign_cluster_ids(clusters: list, baseline_dup: dict | None = None,
                       dup_threshold: float = 0.7) -> dict:
    """Stable cluster identity across scans — map honesty across TIME.

    Positional ids would renumber nearly every cluster whenever one cluster
    is added, because the newcomer shifts every rank; a finding could then
    not be followed between scans, and a merged cluster could reappear
    under a different id. Identity is therefore a carry-forward MATCH against the baseline by
    member-anchor overlap (mirroring ratify.py's anchor-keyed ruling carry —
    never rank, never id); unmatched clusters mint from a monotonic counter
    chained through the baseline; a retired id is NEVER reissued. A split's
    larger half keeps the id (the rest is tagged split_from); converged
    clusters adopt the best-overlap / smaller id and name every constituent
    in merged_from. Sets c["id"] (+ provenance tags) in place; returns the
    id registry {"next_cluster_id", "retired_ids"} for the stats block."""
    if baseline_dup is None:
        for n, c in enumerate(clusters, 1):        # cold scan: positional
            c["id"] = f"dup{n:03d}"
        return {"next_cluster_id": len(clusters) + 1, "retired_ids": []}

    baseline_clusters = baseline_dup.get("clusters") or []
    base_stats = baseline_dup.get("stats") or {}
    retired = {str(r) for r in base_stats.get("retired_ids") or []}
    issued = [n for n in (_id_num(c.get("id")) for c in baseline_clusters)
              if n is not None]
    issued += [n for n in (_id_num(r) for r in retired) if n is not None]
    next_id = max([base_stats.get("next_cluster_id") or 0]
                  + [n + 1 for n in issued] + [1])

    new_sets = [{m["anchor"] for m in c.get("members") or []}
                for c in clusters]
    base_sets = [{m["anchor"] for m in c.get("members") or []}
                 for c in baseline_clusters]

    # candidate pairs by descending overlap; ties break to the smaller
    # baseline id then the medoid anchor — fully deterministic
    cands = []
    for i, ns in enumerate(new_sets):
        for j, bs in enumerate(base_sets):
            inter = len(ns & bs)
            if inter:
                bnum = _id_num(baseline_clusters[j].get("id"))
                cands.append((-(inter / len(ns | bs)),
                              bnum if bnum is not None else 1 << 30,
                              str(baseline_clusters[j].get("id")),
                              str(clusters[i].get("medoid") or ""), i, j))
    cands.sort()
    new_matched, base_matched = {}, {}
    overlap_of_new, overlap_of_base = {}, {}      # descending-overlap order
    for _jac, _bn, _bid, _med, i, j in cands:
        overlap_of_new.setdefault(i, []).append(j)
        overlap_of_base.setdefault(j, []).append(i)
        if i in new_matched or j in base_matched:
            continue
        new_matched[i] = j
        base_matched[j] = i

    for i, j in new_matched.items():
        clusters[i]["id"] = str(baseline_clusters[j].get("id"))

    # a baseline id nobody adopted retires forever; when its members went
    # INTO a matched cluster, that cluster names every constituent
    for j, bc in enumerate(baseline_clusters):
        if j in base_matched:
            continue
        bid = str(bc.get("id"))
        retired.add(bid)
        for i in overlap_of_base.get(j, []):
            if i in new_matched:
                tags = clusters[i].setdefault("merged_from", [])
                for name in (clusters[i]["id"], bid):
                    if name not in tags:
                        tags.append(name)
                tags.sort()
                break

    # a finding whose code was REFACTORED loses every anchor, so it retires
    # and its successor mints fresh — correctly, since a ruling on the old
    # anchors cannot cover new code. But the THREAD must stay recoverable:
    # a duplicate that keeps recurring would otherwise take a new id on
    # every scan with nothing linking them.
    # A successor over the IDENTICAL file set names what it
    # succeeds. Never a guess: an ambiguous or partial match stays unclaimed.
    # A bare file-set match is not by itself evidence either: it could link
    # two unrelated units of the same two files. _succession_evidence() below
    # requires member-content agreement (shingle-jaccard) before the link
    # is minted; an unsigned baseline (no member `shingles`) always refuses.
    new_files = [{m["file"] for m in c.get("members") or []} for c in clusters]
    base_files = [{m["file"] for m in c.get("members") or []}
                  for c in baseline_clusters]

    # fresh ids mint in display order; a split's smaller half names its parent
    for i, c in enumerate(clusters):
        if i in new_matched:
            continue
        c["id"] = f"dup{next_id:03d}"
        next_id += 1
        parents = overlap_of_new.get(i)
        if parents:
            c["split_from"] = str(baseline_clusters[parents[0]].get("id"))
            continue
        same = [j for j, bf in enumerate(base_files)
                if j not in base_matched and bf == new_files[i]]
        if len(same) == 1:
            evidence = _succession_evidence(
                c.get("members") or [],
                baseline_clusters[same[0]].get("members") or [],
                dup_threshold)
            if evidence is not None:
                c["succeeds"] = str(baseline_clusters[same[0]].get("id"))
                c["succeeds_evidence"] = evidence

    return {"next_cluster_id": next_id, "retired_ids": sorted(retired)}


def reconcile_stats(dup: dict) -> None:
    """Every surfaced count must re-sum from its parts: an exclusion bucket
    (such as same_site) that a surface fails to render leaves a reader
    arithmetic that contradicts the stated total. The producer refuses to EMIT a
    self-contradicting artifact rather than trusting every consumer to stay
    complete."""
    s = dup.get("stats") or {}
    parts = (s.get("units_with_snippets", 0)
             + len(dup.get("unanchored") or [])
             + len(dup.get("too_short") or [])
             + len(dup.get("same_site") or []))
    if s.get("units_total", 0) != parts:
        raise ValueError(
            f"duplication stats do not reconcile: units_total="
            f"{s.get('units_total')} but with_snippets + unanchored + "
            f"too_short + same_site = {parts}")


# the include directive a LANDED JSP consolidation leaves in every member
# page — ambit-shared-*.jspf is the merge flow's own naming
_AMBIT_INCLUDE = re.compile(
    rb"""<%@\s*include\s+file\s*=\s*["']([^"']*ambit-shared-[^"']+\.jspf)["']\s*%>""")


def _wrapper_residue(repo: Path, members: list):
    """The shared fragment every member file is a PURE WRAPPER of, or None.

    A landed consolidation can leave N pages
    that are nothing but the include of the same ambit-shared fragment —
    the scanner honestly re-clusters them at sim 1.0 on every scan
    forever, polluting the queue and inviting a wrapper-of-wrapper merge.
    Pure wrapper = nothing but directives, JSP comments, and blank lines
    around the SAME shared include. A page with ANY real content is never
    residue — marking it so would hide real duplication."""
    frag = None
    for m in members:
        try:
            raw = (repo / m["file"]).read_bytes()
        except OSError:
            return None
        body = re.sub(rb"<%--.*?--%>", b"", raw, flags=re.S)
        # enumerate EVERY directive: only page/taglib chrome and exactly
        # ONE shared ambit include may exist. A page-specific SECOND
        # include makes the wrappers non-interchangeable — stripping all
        # directives blindly would hide that
        this = None
        for d in re.findall(rb"<%@.*?%>", body, flags=re.S):
            am = _AMBIT_INCLUDE.match(d) or _AMBIT_INCLUDE.search(d)
            if am:
                if this is not None:
                    return None          # two ambit includes: not a wrapper
                this = am.group(1)
            elif not re.match(rb"<%@\s*(page|taglib)\b", d):
                return None              # any other directive = real content
        if this is None:
            return None
        if frag is None:
            frag = this
        elif this != frag:
            return None
        rest = re.sub(rb"<%@.*?%>", b"", body, flags=re.S)
        if rest.strip():
            return None
    return frag.decode("utf-8", "replace") if frag else None


def build_duplication(repo: str | Path, units: list, cfg,
                      baseline_dup: dict | None = None,
                      unit_symbols: dict | None = None) -> dict:
    """`unit_symbols`: anchor -> the identity
    join's resolved {id, name, line, kind, match}. Optional — a caller
    that passes none gets anchor lines from resolve_line alone; a caller
    that resolved symbols gets the symbol's declaration line for
    exact/unique_token matches (never for match:'none', which falls
    through to the needle ladder)."""
    repo = Path(repo)
    window = cfg.dup_window
    k = cfg.dup_shingle_k
    threshold = cfg.dup_threshold
    max_posting = cfg.dup_max_posting

    def _symbol_hint(anchor):
        sym = (unit_symbols or {}).get(anchor)
        if sym and sym.get("match") in ("exact", "unique_token"):
            return sym.get("line")
        return None

    # pass 1 — anchor lines per file, so each snippet stops at its neighbor
    lines_by_file = {}
    anchor_line = {}
    for u in units:
        f = u["file"]
        if f not in lines_by_file:
            try:
                lines_by_file[f] = (repo / f).read_text(
                    encoding="utf-8", errors="replace").split("\n")
            except OSError:
                lines_by_file[f] = None
        if lines_by_file[f] is not None:
            hook = u.get("hook") or u["anchor"].split("::")[-1]
            # the TRUE line, not the naive substring guess — pass 2's
            # snippet windows start here too, so a neighbor's stop-line
            # must agree with where its snippet actually begins. Merge
            # rule: the deterministic symbol
            # plane outranks the AST resolver where the identity join
            # matched; resolve_line covers everything else.
            sym = _symbol_hint(u["anchor"])
            anchor_line[u["anchor"]] = sym if sym is not None else \
                resolve_line(f, lines_by_file[f], hook)["line"]

    # pass 2 — snippets and fingerprints
    fingerprints, snips = [], []          # aligned lists over usable units
    unanchored, too_short = [], []
    seen_site, same_site = {}, []         # "described twice" ≠ "exists twice"
    for u in units:
        a = u["anchor"]
        if lines_by_file.get(u["file"]) is None or not anchor_line.get(a):
            unanchored.append(a)
            continue
        stops = [ln for other, ln in anchor_line.items()
                 if ln and other != a
                 and other.split("::")[0] == u["file"]]
        snip = extract_snippet(repo, u, window, stops,
                               symbol_line=_symbol_hint(a))
        if snip is None:
            unanchored.append(a)
            continue
        # several extraction units can DESCRIBE one code site (same file,
        # same resolved line); clustering them would pair a site with
        # itself and mint a phantom finding. One fingerprint per
        # site — collapsed units are recorded, never silently dropped.
        site = (u["file"], snip["line"])
        if site in seen_site:
            same_site.append(a)
            continue
        seen_site[site] = a
        sh = shingles(tokenize(snip["text"]), k)
        if not sh:
            too_short.append(a)
            continue
        fingerprints.append(sh)
        snips.append({"anchor": a, "file": u["file"], "line": snip["line"],
                      "line_verified": snip["line_verified"],
                      "line_reported": snip["line_reported"],
                      "line_end": snip["line_end"]})

    # pass 3 — candidate pairs from an inverted shingle index; exact Jaccard
    posting = {}
    for i, sh in enumerate(fingerprints):
        for h in sh:
            posting.setdefault(h, []).append(i)
    capped = 0
    candidates = set()
    for h, ids in posting.items():
        if len(ids) > max_posting:        # boilerplate shingle — logged, never silent
            capped += 1
            continue
        for a, b in combinations(ids, 2):
            candidates.add((a, b))
    uf = _UnionFind(len(fingerprints))
    for a, b in sorted(candidates):
        if jaccard(fingerprints[a], fingerprints[b]) >= threshold:
            uf.union(a, b)

    # pass 4 — clusters, medoid, drift
    groups = {}
    for i in range(len(fingerprints)):
        groups.setdefault(uf.find(i), []).append(i)
    clusters = []
    for members in groups.values():
        if len(members) < 2:
            continue
        members = sorted(members, key=lambda i: snips[i]["anchor"])
        sims = {}
        for a, b in combinations(members, 2):
            sims[(a, b)] = sims[(b, a)] = jaccard(fingerprints[a],
                                                  fingerprints[b])
        medoid = max(members,
                     key=lambda i: (sum(sims[(i, j)] for j in members if j != i),
                                    snips[i]["anchor"]))
        rows = []
        for i in members:
            drift = 0.0 if i == medoid else round(1 - sims[(i, medoid)], 4)
            # the CLUSTERED member's own content
            # signature, persisted so a later scan's succession mint can
            # require member-level evidence (shingle-jaccard) instead of a
            # bare file-set match. Only clustered members carry it -- never
            # retrofitted onto units that never made a cluster.
            rows.append({**snips[i], "shingles": sorted(fingerprints[i]),
                        "drift": drift})
        pair_sims = [sims[(a, b)] for a, b in combinations(members, 2)]
        clusters.append({
            "size": len(members),
            "medoid": snips[medoid]["anchor"],
            "members": rows,
            "mean_similarity": round(sum(pair_sims) / len(pair_sims), 4),
            "mean_drift": round(sum(r["drift"] for r in rows) / len(rows), 4),
        })
    clusters.sort(key=lambda c: (-c["size"], c["medoid"]))
    id_state = assign_cluster_ids(clusters, baseline_dup, dup_threshold=threshold)
    for c in clusters:
        frag = _wrapper_residue(repo, c["members"])
        if frag:
            # honest annotation, never suppression: the cluster stays in
            # the map (the wrappers really are near-identical), it just
            # SAYS WHY — intended structure, not duplication to consolidate
            c["residue_of"] = frag

    in_clusters = sum(c["size"] for c in clusters)
    usable = len(fingerprints)
    result = {
        "clusters": clusters,
        "unanchored": sorted(unanchored),
        "too_short": sorted(too_short),
        "same_site": same_site,
        "stats": {
            "units_total": len(units),
            "units_with_snippets": usable,
            "units_in_clusters": in_clusters,
            "clusters": len(clusters),
            "duplication_rate": round(in_clusters / usable, 4) if usable else 0.0,
            "capped_shingles": capped,
            "same_site_collapsed": len(same_site),
            "next_cluster_id": id_state["next_cluster_id"],
            "retired_ids": id_state["retired_ids"],
        },
    }
    # a runtime content fingerprint over the executing
    # package, stamped everywhere `engine` is stamped (here + draft_map.json
    # via pipeline.assemble) -- `__version__` never moves and is not a
    # comparison key. engine_commit is best-effort and informational only.
    fp = engine_identity.compute_fingerprint()
    result["stats"]["engine_fingerprint"] = fp
    if fp is None:
        # honest absence, never a guess --
        # the same explicit shape as baseline_engine_fingerprint_absent
        result["stats"]["engine_fingerprint_absent"] = True
    commit = engine_identity.compute_commit()
    if commit:
        result["stats"]["engine_commit"] = commit
    if baseline_dup is not None:
        base_fp = (baseline_dup.get("stats") or {}).get("engine_fingerprint")
        if base_fp:
            result["stats"]["baseline_engine_fingerprint"] = base_fp
        else:
            # the baseline predates fingerprinting: an honest absence, not
            # a guess -- "did the instrument change?" answers unknowable.
            result["stats"]["baseline_engine_fingerprint"] = None
            result["stats"]["baseline_engine_fingerprint_absent"] = True
    reconcile_stats(result)                   # never emit a self-contradiction
    return result
