"""The byte-stable code-library.json schema emitter.

`ambit codelib export --scan <run-dir> --out <file>` reads a completed
scan directory and writes ONE file: the code-library.json schema
exactly (byte-stable, by the rules write_codelib_export lists), plus
additive extras. It does not scan, does not call an LLM, and does not
touch the source tree.

**The one emitter boundary.** Everywhere else in
this engine the concept is `access_gate`. HERE, and only here, it is
mapped to the target schema's contract word `gate` — a documented schema
translation, not a vocabulary import. Likewise `table_index`'s
`ddl_owners`/`readers`/`writers` become the target schema's short keys
`ddl`/`r`/`w` in the top-level `tables` object.
"""
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from . import langs
from .explain import count_word     # ambitgraph/explain.py: the package's one word chooser
from .inventory import unknown_coverage_bounds
from .symbols import (ENTRY_OBJECT_KINDS, NON_TYPE_ENTRY_KINDS, _norm_webroot,
                      _web_xml_rel_path)
from .tables import fold_unit_table_ops

# The scan-side inventory.json keeps the FULL excluded_files list per
# bound -- a machine artifact read by automation, uncapped on purpose.
# The codelib export is a customer-facing DELIVERABLE weighed in bytes a
# human opens; a single bound can name over a thousand
# files (tens of kilobytes). Capped here, at the export boundary only,
# with the remainder STATED (`excluded_files_omitted`) -- never a silent
# cut, and excluded_count stays the TRUE total throughout. 200 is a
# deliberate order-of-magnitude
# cut: large enough that a human triaging exclusions sees real patterns
# past the first handful, small enough to keep the deliverable's weight
# roughly proportional to normal scan output instead of scaling with a
# single pathological bound.
_EXPORT_BOUND_FILES_CAP = 200

# The FOUR bounds that are the scanned tree's OWN deliberate SCOPING
# choice (files never claimed as in-scope at all) -- include_ext/
# include_globs name what IS in scope, exclude_dirs/exclude_globs name
# what is carved OUT of it, but both are the SAME kind of fact (a
# boundary drawn on purpose), symmetric with each other. Coverage-loss --
# a genuine capability/policy LOSS WITHIN the declared scope -- is only
# max_file_bytes, skip_minified, redact_secret_files, binary, and
# unreadable. Flattened into one dict, a large set of legitimately
# out-of-scope files can bury the two real coverage-loss skips that
# actually mattered -- totals.excluded separates them so they can't.
_SCOPE_BOUND_NAMES = {"include_ext", "include_globs", "exclude_dirs",
                     "exclude_globs"}


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

# A unit whose `fam` is not one of these seven is read as "page" by a
# consumer of this schema. This emitter normalizes proactively so a
# consumer never receives a value it would have had to correct anyway.
#
# This set is kept hardcoded rather than sourced from the scan config.
# The schema's family list is FIXED -- sourcing the accepted set from
# scan config would make this emitter claim family names the
# schema does not recognize, which a consumer would then silently rewrite
# to "page" a SECOND time -- exactly the silent-rewrite problem this
# normalization closes, just moved one layer downstream where
# it cannot be seen or recorded here. Kept hardcoded, matching the
# schema's fixed set.
CL_FAMS = ("api", "page", "helper", "js", "cron", "sql", "ops")

# DDL objects (the kinds below) are NOT methods -- the schema gives a
# .sql unit methods=[] and represents table reach exclusively through
# `tables`/`table_index`.
# A symbol of one of these kinds already flows through this emitter's
# `tables` field (via edges.json); showing it AGAIN here, shaped like a
# Java method with a fake sig/doc/vis, would misrepresent the
# schema.
#
# DDL objects are deliberately NOT exported as methods: in the schema a
# .sql unit's methods list is empty UNCONDITIONALLY, so exporting a DDL
# object as a method would break schema parity rather than improve it.
# Note that "sql_function" (symbols.py's kind for CREATE FUNCTION,
# distinct from the bare "function" kind JS/Python/shell use) must be in
# this set: it is the one DDL kind not otherwise excluded, so without it a
# CREATE FUNCTION statement leaks into a .sql unit's methods list -- a
# real parity contradiction. Including it here keeps exact parity.
_DDL_SYMBOL_KINDS = {"table", "view", "index", "trigger", "procedure",
                     "sql_function"}

# The four kinds symbols.py emits for a Java type declaration (its
# _JAVA_CLASS_DECL "kind" group). The export's carve below does not read
# this set; ambitgraph/edges.py's Java call lane reads it as the vocabulary
# of its definer map. "constructor" is not a member: a constructor is a
# member OF a type, never itself a type declaration.
_TYPE_SYMBOL_KINDS = {"class", "interface", "enum", "record"}

# The kinds that declare a type, in every language: the scan's own
# partition of entry kinds (ENTRY_OBJECT_KINDS -- class, struct,
# interface, enum, record, protocol, actor, extension, trait, type,
# typedef, union), less the entry kinds that declare no type
# (NON_TYPE_ENTRY_KINDS -- a macro), plus Ruby's "module", which declares a
# type but is listed apart on a file page. ONE set feeds BOTH the carve out
# of `methods` and the `types` bucket below: a kind carved from one and
# missing from the other would vanish from the export, and one set read by
# both makes that unconstructible. A kind a new language adds is placed in
# the partition once, and the export follows it.
_TYPE_DECLARATION_KINDS = (ENTRY_OBJECT_KINDS - NON_TYPE_ENTRY_KINDS) | {"module"}

# In the schema, "gate" belongs to .jsp units; a .py/.js/.sql/.sh unit
# has no such key there. This engine
# computes access_gate/route universally per-file at the symbols.py
# file-plane level BY DESIGN (config-not-code: a scanned project's own
# access_gates rule can legitimately match inside any file's content --
# the gate/route tests pin this). _JAVA_NAMESPACE_LANGS names the file
# languages where the
# schema always shows that key; outside it, "gate" is shown only when a rule
# GENUINELY matched (not the configured default -- a real result is never
# suppressed, only a fabricated default is). "types" appears on any unit,
# in any language, that declares a type.
#
# Derived from ambitgraph/langs.py's declared namespace flag, the same
# declaration ambitgraph/symbols.py's is_java_namespace reads -- so the
# two agree on what "a Java-namespace language" means.
_JAVA_NAMESPACE_LANGS = langs.NAMESPACE_LANGS

# The exported JSON carries a _judged key naming EXACTLY which fields are
# judgements -- a fixed capability disclosure, not a per-export computed
# list.
JUDGED_FIELDS = ["parent", "reuse_role", "fam_declared", "owner_area"]

# Keys are emitted in a fixed declared order.
# "routedness" rides next to "route" -- route is the config-driven
# glob->URL claim; routedness is the web.xml-derived
# web-routed/internal/unknown verdict (symbols.py's classify_routedness)
# -- a different question, same neighborhood.
#
# A symbols.json written by code that PREDATES this field (a stale scan
# dir) has no "routedness" key on its file rows at all -- f.get(
# "routedness") reads None there, and a fresh scan's own
# classify_routedness NEVER returns None (always one of "web-routed" /
# "internal" / an "unknown -- ..." string), so None is unambiguous proof
# of "this scan predates the feature", never a legitimately-computed
# value. Emitting that None straight into the export as a bare JSON null
# would be a silent, unexplained gap -- the honest-empty-states rule says
# every gap gets plain words instead.
STALE_ROUTEDNESS = "unknown — scan predates routedness classification"

UNIT_KEY_ORDER = [
    "id", "fam", "grp", "name", "lines", "desc", "methods", "types",
    "inc", "js", "tables", "gate", "doors", "gate_refinements",
    "doors_partial", "route",
    "routedness", "route_denied_by", "route_unrouted", "route_note",
    "prefix", "calls",
    "dup", "dup_peers", "ruling", "ruling_units", "ruled_by",
    "fam_declared", "owner_area", "reuse_role", "parent",
]

# the severity ladder gate.resolve_intent already uses (gate.py:189-195):
# lower number = more conservative/severe. Any status besides disputed/
# deferred/ratified (e.g. a unit with no ruling record at all) ranks 3 --
# between deferred and ratified, never claiming either.
_RULING_SEVERITY = {"disputed": 1, "deferred": 2, "ratified": 4}


def _ruling_rank(status: str) -> int:
    return _RULING_SEVERITY.get(status, 3)


class ExportError(ValueError):
    """reconcile_totals refuses to write a self-contradicting export --
    the same discipline duplication.reconcile_stats already established
    (duplication.py:248-263): the producer refuses to EMIT a self-
    contradicting artifact rather than trusting every consumer to stay
    complete."""


def _capped_bounds(cov_bounds: dict, webroot: str) -> dict:
    """Cap each bound's `excluded_files` to _EXPORT_BOUND_FILES_CAP,
    stating the remainder as `excluded_files_omitted` -- only when the cap
    actually bites.

    `excluded_files` is a list of UNIT IDS -- inventory.json's own
    coverage_bounds() writes them repo-relative, this engine's internal
    space -- and the export speaks the target schema's webroot-relative id
    space everywhere else (via _strip_webroot). Every bound's
    excluded_files is stripped and re-sorted here (a list sorted in
    repo-relative order is not guaranteed sorted once stripped) -- a bound
    that excludes a file UNDER the webroot must name it the way the
    exported schema names every other unit, not this engine's internal
    path.

    webroot "." strips nothing, and stripping+re-sorting an
    already-repo-relative, already-sorted list reproduces it exactly --
    so an export with no oversize bound AND webroot "." is still byte-
    identical to inventory.json's own coverage_bounds (the parity test's
    guarantee, now proven by value equality rather than object identity,
    since every bound is rebuilt unconditionally to apply the strip)."""
    bounds_in = cov_bounds.get("bounds") or []
    bounds_out = []
    for b in bounds_in:
        stripped_files = sorted(_strip_webroot(f, webroot)
                                for f in (b.get("excluded_files") or []))
        out_b = dict(b)
        if len(stripped_files) > _EXPORT_BOUND_FILES_CAP:
            out_b["excluded_files"] = stripped_files[:_EXPORT_BOUND_FILES_CAP]
            out_b["excluded_files_omitted"] = (
                len(stripped_files) - _EXPORT_BOUND_FILES_CAP)
        else:
            out_b["excluded_files"] = stripped_files
        bounds_out.append(out_b)
    if bounds_out == bounds_in:
        return cov_bounds
    out = dict(cov_bounds)
    out["bounds"] = bounds_out
    return out


def _load_json(p: Path):
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def _normalize_fam(fam) -> tuple:
    """Returns (normalized_fam, rewrite_key). rewrite_key is None when
    `fam` was already one of CL_FAMS -- no rewrite happened. Otherwise it
    names WHY a rewrite happened: "unclassified" when
    `fam` was None (config-not-code classified nothing for this file,
    config.py:1-3), or the original out-of-contract string when a scan
    config supplied a family name CL_FAMS's fixed set does
    not recognize. The caller records this so the rewrite is never
    silent."""
    if fam in CL_FAMS:
        return fam, None
    if fam is None:
        return "page", "unclassified"
    return "page", fam


def _strip_webroot(uid: str, webroot: str) -> str:
    """The schema's id space is webroot-RELATIVE ("page.jsp",
    never "webapp/page.jsp" -- ids are written as seen FROM the webapp
    directory). A path OUTSIDE the
    declared webroot (a sibling directory) has
    no webroot-relative form at all -- its full repo-relative id is
    returned UNCHANGED (a scan root spanning both trees leaves every id
    outside the webroot prefixed). webroot "."
    strips nothing -- every scan/fixture/parity-harness comparison that
    never declares a webroot is byte-for-byte unaffected. ONE helper,
    applied to EVERY unit-id-bearing field (id, inc[], js[], calls[].u,
    the table index's ddl-owner refs) -- never a second,
    independently-maintained copy of this rule that could drift.

    The webroot itself is normalized through symbols._norm_webroot -- the
    SAME primitive _url_for_unit/_read_web_xml/_web_xml_rel_path use -- so
    a webroot spelled "webapp/", "./webapp", or with a stray backslash can
    never make this helper's id-stripping disagree with symbols.py's own
    routedness/route computation on what "the declared webroot" even
    means."""
    root = _norm_webroot(webroot)
    if not root:
        return uid
    prefix = root + "/"
    return uid[len(prefix):] if uid.startswith(prefix) else uid


def _strip_webroot_in_sentences(sentences: list, webroot: str) -> list:
    """The web.xml blind sentences (symbols.py's own coverage.blind) are
    PLAIN-WORDS STRINGS, not a structured field -- there is no separate
    "path" key to run _strip_webroot over directly. Rather than
    re-deriving symbols.py's sentence wording a second time here (two
    independently-maintained copies of the same text, the exact class of
    drift this keeps closing), the ONE repo-relative path symbols.py could
    have embedded (_web_xml_rel_path's own output) is computed once and
    substring-replaced with its stripped form wherever it appears --
    mechanical, and provably a no-op whenever the path never actually
    occurs in a given sentence (a role-restricted or unrelated blind line
    passes through unchanged)."""
    root = _norm_webroot(webroot)
    if not root:
        return sentences
    repo_relative = _web_xml_rel_path(webroot)
    stripped = _strip_webroot(repo_relative, webroot)
    if repo_relative == stripped:
        return sentences
    return [s.replace(repo_relative, stripped) for s in sentences]


# ===========================================================================
# THE DELIVERABLE'S OWN LANGUAGE FILTER.
#
# A blind sentence that names a language is a true statement only about a
# run that holds a unit of that language. Left unfiltered, the export
# hands a customer whose repo is pure Java a page of C grammar law, and a
# customer whose repo is pure C a page of Java and JSP law.
#
# THE TAG IS DECLARED AT THE SENTENCE, AND IT DOES NOT SURVIVE THE
# ARTIFACT. symbols.BlindSentence carries `langs` (empty meaning
# universal), but this exporter reads results/symbols.json and
# results/edges.json through json.loads, which hands back plain `str` --
# a str subclass's attribute dies at that boundary exactly as it does for
# ambit_map. What is different here is that this
# module MAY ask the engine: there is no wall between them. So the tag is
# LOOKED BACK UP from the live declarations rather than mirrored -- one
# table, built from the sentence objects themselves and keyed by the
# exact text the artifact carries. Nothing is retyped, and a sentence
# tagged tomorrow is filtered tomorrow with no second edit here.
# ===========================================================================


def _declared_blind_langs(edges_coverage, sym_coverage=None) -> dict:
    """-> {sentence text: frozenset(langs)} for every sentence the engine
    declares a language on. Discovered from the live modules rather than
    listed: a hand-kept list is a list a new tagged sentence gets left out
    of, which is the same silent-false-statement failure this filter
    exists to close.

    `edges` IS IMPORTED HERE, NOT AT MODULE LEVEL, and the reason is
    mechanical: ambitgraph/edges.py imports THIS module at its own top
    level and reads _TYPE_SYMBOL_KINDS while still executing (its
    _JAVA_TYPE_SYMBOL_KINDS line), so a module-level import back raises
    AttributeError on whichever of the two is imported first. This lookup
    runs at export time, long after both modules are built.

    `sym_coverage` (optional): the published symbols.json coverage cell,
    needed for the SAME reason edges_coverage already is --
    ambitgraph.symbols.rb_symbol_blind_sentences' output is built per scan
    and carries a census number, so no module constant holds it to be
    discovered by the generic loop below either. Defaults to None (an
    omitted caller sees exactly the table without Ruby's per-scan
    sentences; rb_symbol_blind_sentences({}) contributes nothing).
    """
    from . import edges
    from . import symbols
    from . import tables

    table = {}

    def record(value):
        items = value if isinstance(value, (list, tuple)) else (value,)
        for s in items:
            tags = getattr(s, "langs", None)
            if isinstance(s, str) and tags:
                table[str(s)] = frozenset(tags)

    for module in (symbols, edges, tables):
        for value in vars(module).values():
            record(value)
    # The C include lane's disclosures are BUILT PER SCAN and carry their
    # own counts, so no module constant holds them to be discovered.
    # Rebuilt here from the very coverage cell the artifact publishes --
    # the same input the scan itself used, so the strings come back byte
    # for byte as the artifact holds them, tags attached.
    record(edges.c_include_blind_sentences(edges_coverage or {}))
    # The Ruby lanes need the identical per-scan registration, one call
    # per lane that builds its own sentences from a coverage cell rather
    # than a module constant. An unregistered sentence here is treated
    # as UNIVERSAL by _blind_for_run below and renders on every run,
    # golden included -- this is the line that prevents that.
    record(edges.rb_include_blind_sentences(edges_coverage or {}))
    record(edges.rb_call_blind_sentences(edges_coverage or {}))
    # The Go lanes build theirs per scan too, from the same coverage cell.
    record(edges.go_include_blind_sentences(edges_coverage or {}))
    record(edges.go_call_blind_sentences(edges_coverage or {}))
    record(symbols.rb_symbol_blind_sentences(sym_coverage or {}))
    return table


def _blind_for_run(sentences: list, langs_by_text: dict, run_langs) -> list:
    """Keep a sentence when it is universal (no declared language) or when
    its languages meet this run's own; drop it otherwise.

    Per sentence, never per run: a deliverable holding one tagged language
    keeps that language's disclosures and still drops another's, which a
    run-level boolean could not express. A sentence the table does not
    describe is UNIVERSAL, not unknown -- it is a statement about the
    instrument, true of every repo, so it is kept rather than guessed at.
    """
    out = []
    for s in sentences:
        tags = langs_by_text.get(s)
        if not tags or (tags & run_langs):
            out.append(s)
    return out


def _strip_webroot_in_anchor(anchor: str, webroot: str) -> str:
    """A unit's "parent" field is a FULL "file::hook" anchor
    (draft_map.json's own format -- harvest.py's parent_anchor, the same
    composite shape duplication.py/gate_check.py/merge.py/report.py all
    split on "::" elsewhere in this codebase). The file half is a real
    repo-relative unit id and must be webroot-stripped exactly like every
    other unit-id-bearing field; the hook half (after "::") is a
    symbol/anchor name, never a path, and is never touched. An anchor with
    no "::" at all (a malformed/legacy shape) is returned unchanged rather
    than guessed at."""
    if "::" not in anchor:
        return anchor
    file_part, hook_part = anchor.split("::", 1)
    return f"{_strip_webroot(file_part, webroot)}::{hook_part}"


def _dedup_preserve_order(items):
    seen, out = set(), []
    for it in items:
        if it not in seen:
            seen.add(it)
            out.append(it)
    return out


def _fold_tables_for_unit(rows: list) -> list:
    """rows: this unit's per-site table rows from edges.json (already
    filtered to op != 'unknown', which names no table). Folds to the
    per-unit shape: [{"t": name, "v": r|w|rw|r+ddl|w+ddl|rw+ddl|
    ddl}], sorted by table name."""
    by_table = {}
    for r in rows:
        by_table.setdefault(r["table"], []).append(r)
    return [{"t": t, "v": fold_unit_table_ops(by_table[t])}
           for t in sorted(by_table)]


def _dup_for_unit(uid: str, dup_artifact: dict | None):
    if not dup_artifact:
        return None, None
    for cluster in dup_artifact.get("clusters") or []:
        members = cluster.get("members") or []
        own_sites = {(m["file"], str(m.get("line"))) for m in members
                    if m["file"] == uid}
        if not own_sites:
            continue
        all_sites = {(m["file"], str(m.get("line"))) for m in members}
        return cluster["id"], len(all_sites - own_sites)
    return None, None


def _ruling_for_unit(uid: str, ratified: dict | None):
    if not ratified:
        return None, None, None
    matching = [u for u in ratified.get("units") or [] if u.get("file") == uid]
    if not matching:
        return None, None, None
    most = min(matching, key=lambda u: _ruling_rank(u.get("status", "")))
    return most.get("status"), len(matching), most.get("ruled_by")


def _judged_for_unit(uid: str, draft: dict | None):
    if not draft:
        return None
    matching = sorted(
        (u for u in draft.get("units") or [] if u.get("file") == uid),
        key=lambda u: u.get("anchor", ""))
    return matching[0] if matching else None


_EXPORT_OMITTED_COVERAGE_KEYS = frozenset({
    "coverage_bounds", "inventory_sha256",
    "ambiguous_names_by_lang", "languages_absent", "call_name_min_length",
    "call_target_kinds", "untraced_names_by_lang", "calls_within_file_langs"})


def build_codelib_export(scan_dir, *, generated_at_export: str | None = None) -> dict:
    """Reads a completed scan directory and returns the export payload
    (does not write to disk -- see write_codelib_export). Product code
    never passes `generated_at_export` -- the real write-time clock is
    the only honest one; tests pin it for byte-identical comparison (the
    same generated_at= precedent this engine's own symbols.py and
    edges.py already set)."""
    scan_dir = Path(scan_dir)
    sym_artifact = _load_json(scan_dir / "results" / "symbols.json")
    if sym_artifact is None:
        raise ExportError(
            f"{scan_dir}: no results/symbols.json -- run a scan first "
            f"(symbols.json is written before the first LLM gate, so its "
            f"absence means this is not a scan directory at all)")
    edges_artifact = _load_json(scan_dir / "results" / "edges.json")
    dup_artifact = _load_json(scan_dir / "results" / "duplication.json")
    ratified = _load_json(scan_dir / "map" / "ratified_map.json")
    draft = _load_json(scan_dir / "map" / "draft_map.json")
    inv = _load_json(scan_dir / "inventory.json") or {}
    # None both when the key is absent (an older scan) and when it is
    # explicitly null -- either way, no measurement was taken.
    cov_bounds = inv.get("coverage_bounds")
    scan_meta = _load_json(scan_dir / "scan.json") or {}
    access_gate_default = (
        (scan_meta.get("config") or {}).get("access_gate_default") or "public")
    # The declared webroot, read the same way access_gate_default
    # is -- config-not-code, straight from the scan's own committed
    # config, never re-guessed. "." (the field's own default) strips
    # nothing (_strip_webroot's own law).
    webroot_cfg = (scan_meta.get("config") or {}).get("webroot") or "."

    files = sym_artifact.get("files", [])
    includes_by_src, refs_by_src, calls_by_caller, tables_by_unit = (
        {}, {}, {}, {})
    if edges_artifact is not None:
        for e in edges_artifact.get("includes") or []:
            includes_by_src.setdefault(e["src_file"], []).append(e)
        for e in edges_artifact.get("references") or []:
            refs_by_src.setdefault(e["src_file"], []).append(e)
        for e in edges_artifact.get("calls") or []:
            calls_by_caller.setdefault(e["caller_unit"], []).append(e)
        for r in edges_artifact.get("tables") or []:
            if "table" in r:      # op:"unknown" rows name no table
                tables_by_unit.setdefault(r["unit"], []).append(r)

    out_units = []
    fam_counts = Counter()
    families_rewritten = Counter()
    method_total = 0
    inc_edges_total = 0
    # Collected alongside stripping so a collision error (in
    # reconcile_totals) can name the actual SOURCE files, not just the
    # shared exported id -- a human debugging a real collision needs to
    # know WHICH two files to rename/move.
    source_ids_by_export_id = {}
    for f in files:
        uid = f["uid"]              # UNSTRIPPED -- every internal lookup
        # (edges/dup/ratified/draft are all keyed by the full manifest
        # path) uses `uid`; only the EXPORTED id is webroot-relative.
        xid = _strip_webroot(uid, webroot_cfg)
        source_ids_by_export_id.setdefault(xid, []).append(uid)
        syms = f.get("symbols") or []
        is_java_namespace = f.get("lang") in _JAVA_NAMESPACE_LANGS
        # every symbol that is neither a type declaration nor a database
        # object is listed as a method, with its signature, line and words
        methods = [{"n": s["name"], "sig": s["signature"], "line": s["line"],
                   "doc": s.get("doc", ""), "vis": s.get("visibility", "")}
                  for s in syms
                  if s["kind"] not in _TYPE_DECLARATION_KINDS
                  and s["kind"] not in _DDL_SYMBOL_KINDS]
        # the names of the unit's type declarations, each once, sorted -- a
        # name declared twice (a struct and an extension of it) is one type
        types = sorted({s["name"] for s in syms
                        if s["kind"] in _TYPE_DECLARATION_KINDS})
        fam, rewrite_key = _normalize_fam(f.get("family"))
        fam_counts[fam] += 1
        if rewrite_key is not None:
            families_rewritten[rewrite_key] += 1
        method_total += len(methods)

        unit = {"id": xid, "fam": fam, "grp": f.get("group", "(root)"),
               "name": Path(uid).name, "lines": f.get("lines", 0)}
        if f.get("desc"):
            unit["desc"] = f["desc"]
        unit["methods"] = methods
        if types:
            unit["types"] = types

        if edges_artifact is not None:
            inc = _dedup_preserve_order(
                _strip_webroot(e["target_file"], webroot_cfg)
                for e in includes_by_src.get(uid, []))
            if inc:
                unit["inc"] = inc
                inc_edges_total += len(inc)
            js = _dedup_preserve_order(
                _strip_webroot(e["target_file"], webroot_cfg)
                for e in refs_by_src.get(uid, []))
            if js:
                unit["js"] = js
            tbl = _fold_tables_for_unit(tables_by_unit.get(uid, []))
            if tbl:
                unit["tables"] = tbl

        gate_val = f.get("access_gate", "public")
        # "no-grammar" is an ENGINE-INTERNAL refusal marker
        # (classify_access_gate declining to content-match a grammarless
        # file) -- never a gate label of the schema. Such a unit gets no
        # gate key at all; the accounting lives in the scan's own coverage
        # block (gate_skipped_no_grammar).
        if gate_val != "no-grammar" and (
                is_java_namespace or gate_val != access_gate_default):
            unit["gate"] = gate_val
        # Additive -- `doors`/`gate_refinements` ride beside the legacy
        # single-label `gate` (which stays the FIRST door's base,
        # symbols.py's own resolve_access_doors contract) so an existing
        # consumer keeps working until it moves to reading `doors`. Pruned
        # when empty, same discipline as every other
        # measured-not-always-present field here (inc/js/tables/calls/...)
        # -- doors are MEASURED, never a judgement, so they never touch
        # JUDGED_FIELDS.
        if f.get("access_doors"):
            unit["doors"] = list(f["access_doors"])
        if f.get("access_refinements"):
            unit["gate_refinements"] = list(f["access_refinements"])
        # Coverage is part of the truth -- the ARTIFACT itself must say a
        # door list is partial, never just an evidence document beside it.
        # A machine-readable flag, never a grammar; pruned when False
        # (absence reads as "nothing was left unclassified here", the same
        # sparse-field convention every other measured-not-always-present
        # key on this row already follows).
        if f.get("doors_partial"):
            unit["doors_partial"] = True
        unit["route"] = f.get("route")
        routedness_val = f.get("routedness")
        unit["routedness"] = (
            routedness_val if routedness_val is not None else STALE_ROUTEDNESS)
        # A denied/unrouted unit's reason rides straight through --
        # exactly one of these two, only when symbols.py's own row set one
        # (never both, never guessed).
        if f.get("route_denied_by"):
            unit["route_denied_by"] = f["route_denied_by"]
        elif f.get("route_unrouted"):
            unit["route_unrouted"] = f["route_unrouted"]
        # A role-bearing constraint's plain-words note -- independent of
        # the denied_by/unrouted pair above (a unit can carry route_note
        # ALONGSIDE a live route; it never coincides with either of the
        # other two, since symbols.py's row only ever sets one detail key
        # at a time).
        if f.get("route_note"):
            unit["route_note"] = f["route_note"]
        if f.get("prefix"):
            unit["prefix"] = f["prefix"]

        if edges_artifact is not None:
            calls = sorted(
                ({"u": _strip_webroot(e["callee_unit"], webroot_cfg),
                  "n": e["n_sites"]}
                 for e in calls_by_caller.get(uid, [])),
                key=lambda c: (-c["n"], c["u"]))
            if calls:
                unit["calls"] = calls

        dup_id, dup_peers = _dup_for_unit(uid, dup_artifact)
        if dup_id is not None:
            unit["dup"] = dup_id
            unit["dup_peers"] = dup_peers

        ruling, ruling_units, ruled_by = _ruling_for_unit(uid, ratified)
        if ruling is not None:
            unit["ruling"] = ruling
            unit["ruling_units"] = ruling_units
            if ruled_by:
                unit["ruled_by"] = ruled_by

        judged_unit = _judged_for_unit(uid, draft)
        if judged_unit is not None:
            if judged_unit.get("family_declared"):
                unit["fam_declared"] = judged_unit["family_declared"]
            if judged_unit.get("owner_area"):
                unit["owner_area"] = judged_unit["owner_area"]
            if judged_unit.get("role"):
                unit["reuse_role"] = judged_unit["role"]
            if judged_unit.get("parent"):
                unit["parent"] = _strip_webroot_in_anchor(
                    judged_unit["parent"], webroot_cfg)

        out_units.append({k: unit[k] for k in UNIT_KEY_ORDER if k in unit})

    out_units.sort(key=lambda u: u["id"])

    if edges_artifact is not None:
        table_index = edges_artifact.get("table_index") or {}
        # "ddl_owners" is the one unit-id-bearing field in the table index
        # -- "readers"/"writers" are plain COUNTS (tables.py's own
        # len(...)), never unit ids, so nothing there needs stripping.
        # Re-sorted after stripping: a list sorted in the engine's own
        # (unstripped) id space is not guaranteed sorted in the target
        # schema's.
        tables_out = {t: {"ddl": sorted(_strip_webroot(u, webroot_cfg)
                                        for u in v["ddl_owners"]),
                          "r": v["readers"], "w": v["writers"]}
                     for t, v in sorted(table_index.items())}
        edges_coverage = edges_artifact.get("coverage") or {}
        # "python_import_roots" (additive) is the first path-bearing field
        # edges.json's own coverage carries --
        # engine-internal, repo-relative directory strings
        # (ambitgraph/edges.py's derive_import_roots), the SAME id space
        # every OTHER unit-id-bearing field on this boundary is stripped
        # out of (_strip_webroot's own law: "the deliverable never shows
        # a customer this engine's internal path for their own file --
        # ONE helper, applied to EVERY unit-id-bearing field"). Copying
        # edges_coverage into the export verbatim (below) would ship it
        # raw, alongside webroot-relative unit ids, in a path space the
        # export's own id space does not otherwise contain. Translated
        # here, the one place that already knows the declared webroot --
        # a root inside the webroot renders webroot-relative, like every
        # unit id; a root OUTSIDE it (the common case: Python roots are
        # manifest-root-relative, unrelated to the webroot -- edges.py's
        # own _resolve_python_target docstring) keeps its full
        # repo-relative form unchanged, exactly _strip_webroot's own
        # documented behavior for a path outside the declared webroot.
        if "python_import_roots" in edges_coverage:
            edges_coverage = dict(edges_coverage)
            edges_coverage["python_import_roots"] = [
                _strip_webroot(r, webroot_cfg)
                for r in edges_coverage["python_import_roots"]]
        edges_total = (edges_artifact.get("totals", {}).get("includes", 0)
                      + edges_artifact.get("totals", {}).get("references", 0)
                      + edges_artifact.get("totals", {}).get("calls", 0))
        call_lists_capped = (edges_artifact.get("caps") or {}).get(
            "units_capped", 0)
    else:
        tables_out = {}
        edges_coverage = {"blind": [
            "edges.json is not present for this scan -- include/reference/"
            "call/table reach is not claimed for any unit here."]}
        edges_total = 0
        call_lists_capped = 0

    # Computed ONCE, here -- reused verbatim for BOTH totals.excluded
    # below and _ambit.coverage.bounds further down, so the two can never
    # disagree (the "unknown beats a manufactured zero" rule, with exactly
    # one call site for it, not two independently-evaluated copies).
    bounds_declared = (_capped_bounds(cov_bounds, webroot_cfg)
                       if cov_bounds is not None else unknown_coverage_bounds())
    if "bounds" in bounds_declared:
        _scope = {b["bound"]: b["excluded_count"]
                 for b in bounds_declared["bounds"]
                 if b["bound"] in _SCOPE_BOUND_NAMES}
        _coverage = {b["bound"]: b["excluded_count"]
                    for b in bounds_declared["bounds"]
                    if b["bound"] not in _SCOPE_BOUND_NAMES}
        excluded_totals = {
            "declared": True, "scope": _scope, "coverage": _coverage,
            "total": sum(b["excluded_count"] for b in bounds_declared["bounds"]),
        }
    else:
        excluded_totals = {"declared": False,
                           "note": bounds_declared.get("note", "")}
    # THE DELIVERABLE'S LANGUAGE FILTER (see _declared_blind_langs above):
    # the languages this export's own units are written in, read off the
    # same `files` rows the unit loop walks -- every one of them becomes an
    # exported unit, so this is the deliverable's own language set, not the
    # scan's.
    run_langs = frozenset(f.get("lang") for f in files if f.get("lang"))
    blind_langs = _declared_blind_langs(
        edges_coverage, sym_artifact.get("coverage") or {})
    if edges_coverage.get("blind"):
        edges_coverage = dict(edges_coverage)
        edges_coverage["blind"] = _blind_for_run(
            edges_coverage["blind"], blind_langs, run_langs)
    # The web.xml blind sentences (symbols.json's OWN coverage -- computed
    # there with no notion of the export boundary's id space) name a
    # REPO-relative web.xml path; stripped here, at the one place that
    # already knows the declared webroot, so the deliverable never shows
    # this engine's internal path in place of a file's own name.
    #
    # FILTERED FIRST, STRIPPED SECOND, deliberately but DEFENSIVELY -- the
    # order changes nothing today and this comment does not pretend
    # otherwise. The stripper REWRITES a sentence's text, while the
    # language table is keyed by the text the engine declared, so a
    # sentence that is BOTH language-tagged AND carries the web.xml path
    # would stop matching its own tag if stripped first: it would read as
    # universal and ship to every repo, the filter failing silently in
    # the safe-looking direction. Measured: no shipped sentence is both
    # today (nothing in BLIND_SENTENCES that names web.xml carries a
    # tag), so the two orders are currently behavior-identical and no
    # test can tell them apart. Filtering first is simply the order that
    # stays correct on the day one sentence becomes both.
    sym_coverage = sym_artifact.get("coverage", {})
    if sym_coverage.get("blind"):
        sym_coverage = dict(sym_coverage)
        sym_coverage["blind"] = _strip_webroot_in_sentences(
            _blind_for_run(sym_coverage["blind"], blind_langs, run_langs),
            webroot_cfg)

    # _ambit.coverage.bounds (bounds_declared) is the export's capped,
    # webroot-stripped copy of the exclusion record; the artifacts' raw,
    # uncapped copies and their inventory digest stay out of the export,
    # as do the uncapped per-language ambiguity lists and the call-lane
    # census the UrCode page reads.
    sym_coverage = {k: v for k, v in sym_coverage.items()
                    if k not in _EXPORT_OMITTED_COVERAGE_KEYS}
    edges_coverage = {k: v for k, v in edges_coverage.items()
                      if k not in _EXPORT_OMITTED_COVERAGE_KEYS}

    totals = {
        "units": len(out_units),
        "methods": method_total,
        "include_edges": inc_edges_total,
        "tables": len(tables_out),
        "families": dict(sorted(fam_counts.items())),
        "unreadable": (inv.get("skipped") or {}).get("unreadable", 0),
        "call_lists_capped": call_lists_capped,
        "symbols": sym_artifact.get("totals", {}).get("symbols", 0),
        "edges": edges_total,
        "excluded": excluded_totals,
    }

    payload = {
        "_generated": sym_artifact["generated_at"],
        "_generated_export": (generated_at_export if generated_at_export
                              is not None else _now_iso()),
        "_scanner": f"ambitgraph {__version__} (symbols {sym_artifact['instrument']['version']}"
                   + (f" + edges {edges_artifact['instrument']['version']})"
                      if edges_artifact is not None else ")"),
        "_ambit": {
            "run": scan_dir.name,
            "repo": scan_meta.get("repo", ""),
            "config_hash": sym_artifact.get("config_hash", ""),
            "coverage": {"symbols": sym_coverage,
                        "edges": edges_coverage,
                        "families_rewritten": dict(sorted(
                            families_rewritten.items())),
                        # inventory.json's own coverage_bounds, carried
                        # forward (never re-derived, never re-hand-typed):
                        # a bound (max_file_bytes, skip_minified, ...) can
                        # silently drop a real file before symbols.py ever
                        # sees it, with nothing downstream naming the
                        # exclusion -- "silent truncation reads as full
                        # coverage."
                        #
                        # An inventory.json with NO "coverage_bounds" key
                        # at all carries no measurement, so it never gets
                        # an AFFIRMATIVE honest_empty=true/total_excluded=0
                        # claim. `inv.get(...)` returning None (key absent
                        # OR explicitly null) yields the UNKNOWN idiom
                        # -- "unknown" is never allowed to render
                        # as "measured zero." A bound that genuinely
                        # measured zero exclusions keeps doing so verbatim;
                        # only the ABSENCE of a measurement gets the
                        # unknown shape. Capped at the export boundary (see
                        # _capped_bounds) -- the scan's own inventory.json
                        # keeps the full, uncapped list. Computed once,
                        # above, as `bounds_declared` -- reused here
                        # verbatim (never a second, separately-evaluated
                        # call) so this and totals.excluded can never
                        # disagree.
                        "bounds": bounds_declared},
            "stale_after_hours": sym_artifact.get("stale_after_hours", 48),
        },
        "totals": totals,
        "units": out_units,
        "tables": tables_out,
        "_judged": list(JUDGED_FIELDS),
    }
    reconcile_totals(payload, source_ids_by_export_id=source_ids_by_export_id)
    return payload


def reconcile_totals(payload: dict, *,
                     source_ids_by_export_id: dict | None = None) -> None:
    """Independently recomputes every total FROM payload["units"]/
    payload["tables"] and compares to payload["totals"] -- raises
    ExportError on any mismatch rather than trusting the values already
    there stayed correct.

    webroot stripping can make two DIFFERENT source files collide on the
    SAME exported id -- a file under the webroot ("webapp/js/app.js" ->
    stripped "js/app.js") and
    an unrelated sibling OUTSIDE it that already happens to be named
    "js/app.js" (kept unstripped, since it has no webroot-relative
    form). Two real files aliased onto one id is silent data loss in the
    deliverable (only one survives the `{u["id"]: u for u in units}`
    dict-building every consumer, including this module's OWN
    comparisons above, already does) -- refused here, naming every
    colliding id, rather than shipping whichever file happened to sort
    last.

    `source_ids_by_export_id` (build_codelib_export's own {exported_id:
    [source_uid, ...]} map, collected during stripping) lets the error
    name the actual SOURCE files too -- a human debugging a real collision
    needs to know WHICH two files to rename or move, not just that
    "js/app.js" happened twice. Optional and keyword-only so every OTHER
    caller (this
    function is also called directly, e.g. by tests doctoring a raw
    payload with no such map available) keeps working unchanged."""
    units = payload.get("units") or []
    seen_ids = Counter(u["id"] for u in units)
    colliding = sorted(uid for uid, count in seen_ids.items() if count > 1)
    if colliding:
        id_word = count_word(len(colliding), "id", "ids")   # agrees with the count
        if source_ids_by_export_id:
            detail = {c: source_ids_by_export_id.get(c, []) for c in colliding}
            raise ExportError(
                f"codelib export has {len(colliding)} colliding unit "
                f"{id_word} after webroot stripping -- two different source "
                f"files would alias onto the same id, never resolved "
                f"silently: {detail!r}")
        raise ExportError(
            f"codelib export has {len(colliding)} colliding unit {id_word} "
            f"after webroot stripping -- two different source files "
            f"would alias onto the same id, never resolved silently: "
            f"{colliding!r}")
    expected_methods = sum(len(u.get("methods") or []) for u in units)
    expected_inc = sum(len(u.get("inc") or []) for u in units)
    expected_tables = len(payload.get("tables") or {})
    expected_families = dict(sorted(Counter(u["fam"] for u in units).items()))
    totals = payload.get("totals") or {}
    checks = (
        ("units", len(units)),
        ("methods", expected_methods),
        ("include_edges", expected_inc),
        ("tables", expected_tables),
        ("families", expected_families),
    )
    for key, expected in checks:
        if totals.get(key) != expected:
            raise ExportError(
                f"codelib export totals do not reconcile: totals.{key}="
                f"{totals.get(key)!r} but recomputed {expected!r}")
    # totals.excluded.total (when declared) is RE-SUMMED against
    # _ambit.coverage.bounds.total_excluded -- the two are supposed to be
    # the exact same measurement seen through two doors (the summary and
    # the full bounds block); a mismatch would mean the scope/coverage
    # split silently dropped or double-counted a bound.
    excluded = totals.get("excluded") or {}
    if excluded.get("declared") is True:
        bounds_total = (
            (payload.get("_ambit") or {}).get("coverage", {})
            .get("bounds", {}).get("total_excluded"))
        if excluded.get("total") != bounds_total:
            raise ExportError(
                "codelib export totals do not reconcile: "
                f"totals.excluded.total={excluded.get('total')!r} but "
                f"_ambit.coverage.bounds.total_excluded={bounds_total!r}")


def _write_payload_or_raise(payload: dict, out_path) -> None:
    reconcile_totals(payload)
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def write_codelib_export(scan_dir, out_path, *,
                         generated_at_export: str | None = None) -> dict:
    """Build, reconcile, write. Byte-stability rules:
    units sorted by id, keys in the declared order, empties pruned,
    non-ASCII text written as it is, no space after a comma or a colon,
    one trailing \\n, newline="\\n" -- all already true of `payload` by
    construction."""
    payload = build_codelib_export(scan_dir, generated_at_export=generated_at_export)
    _write_payload_or_raise(payload, out_path)
    return payload
