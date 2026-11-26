"""Frozen dataclasses for the ambit_map join spine.

No file I/O, no engine knowledge -- these are pure value objects. See
ambit_map/load.py for the artifact loader that builds them.

Imports: only `dataclasses`, per the wall. Sequence fields are tuples
(never lists) so ordering is pinned and instances compare cleanly.

Read-only-by-convention mapping fields: several fields below (for example
CoverageReport.inventory_skipped, .bounds, .caps, and its coverage/totals/
instrument blocks, and Unit.family/.route where the loader passes a parsed
value straight through) are plain dicts aliased directly from the parsed
artifact JSON, not copies. `frozen=True` only blocks *rebinding* the
attribute (`obj.field = x` raises); it does nothing to stop a caller from
mutating the dict or list in place (`obj.field["k"] = x`). These fields are
read-only by convention, not by enforcement: a consumer must never mutate
them. Deliberately not wrapped in `MappingProxyType` -- that would change
equality and copy semantics elsewhere in this module. Mutating one of these
fields in place would silently desynchronize two loads that are otherwise
`==` and share the same underlying dict/list object, which is exactly the
kind of bug the "instances compare cleanly" guarantee above exists to rule
out.
"""
from dataclasses import dataclass, field

TABLE_ID_PREFIX = "t:"


@dataclass(frozen=True)
class SymbolRow:
    """One symbol the scan found inside a unit -- a class, method or function -- as the spine carries it.
    Logic: `doc` is the symbol's own docstring text and is empty when it has none, which is
    what a Documented count over a file's symbols reads; `truncated` says the signature
    was cut to its cap rather than being short.
    """
    name: str
    kind: str = ""
    signature: str = ""
    line: int = 0
    doc: str = ""
    visibility: str = ""
    truncated: bool = False


@dataclass(frozen=True)
class UnresolvedRef:
    """A reference the scan read but could not resolve to a unit it knows.
    Logic: `raw` is the reference exactly as written in the source, and `reason` says
    WHY it is unresolved, which decides which sentence the reader is shown.
    """
    raw: str
    kind: str
    line: int
    plane: str
    # Reason code: "" (the default) carries no reason, so a
    # keyword-only construction site may omit it.
    # "cross_root_import_held" marks an import HELD on the cross-root
    # tier of its language's own evidence ladder (ambitgraph/edges.py's
    # ladder for Python -- neither '' nor the importer's own derived
    # root resolved it, but some OTHER one did; carried on the edges row
    # as "unresolved_reason"), distinct from an ordinary external/
    # never-read import -- ambit_map/load.py sets it, and
    # registry.py's unresolved_reason_sentence picks the correct
    # sentence for it (never the false "this scan never read" one for a
    # target the scan genuinely read). This token is NOT
    # Python-only -- the Java ladder's cross-root tier REUSES this exact
    # same token, byte-identically, for a java-sourced cross-root hold,
    # rather than minting a java-named twin (the sentence text itself
    # already names no language, by deliberate choice -- see registry.py's
    # CROSS_ROOT_IMPORT_HELD_SENTENCE). A machine
    # token is an interface, so this one keeps the same posture as
    # cross_root_import_held -- each ships WITH its own registry.py
    # sentence, never a free-text reason (a free-text
    # reason falls through to the generic "never read" sentence, which is
    # false for a target this scan genuinely did read):
    # "wildcard_import" marks a Java wildcard import (`import com.foo.*;`)
    # -- a wildcard names a PACKAGE, never a single file, so it is refused
    # and counted rather than guessed at one target.
    # "importer_root_underivable" marks an import whose OWN importer file
    # has no derivable package root (a default-package file, or one whose
    # directory does not match its `package` declaration's suffix) -- its
    # imports are never tested against another file's derived root at
    # all, for a reason that has nothing to do with whether some target
    # file was ever read.
    reason: str = ""


@dataclass(frozen=True)
class SelfRef:
    """A reference from a unit to itself, kept apart from the edges so it cannot inflate a fan-in count."""
    kind: str
    line: int
    plane: str


@dataclass(frozen=True)
class TableOp:
    """One place in one unit where a database table is read or written, and at which line."""
    unit: str
    table: str
    op: str
    site: int


@dataclass(frozen=True)
class IncludeEdge:
    """One unit pulling another in whole -- an import, an include, a require -- at the line that does it."""
    src: str
    dst: str
    kind: str
    line: int


@dataclass(frozen=True)
class ReferenceEdge:
    """One unit naming another without pulling it in -- a template, a route target, a string reference."""
    src: str
    dst: str
    kind: str
    line: int


@dataclass(frozen=True)
class CallEdge:
    """One unit calling into another, collapsed to a single row per pair.
    Logic: many call sites become one edge carrying how many there were and the first
    one's line, with `via_symbols` naming the symbols the calls went through.
    """
    caller: str
    callee: str
    n_sites: int
    first_site: int
    via_symbols: tuple = ()


@dataclass(frozen=True)
class MemberResolvedEdge:
    """A DATA-PLANE row only -- emitted as data, never painted onto the
    graph: never an IncludeEdge, never folded into `includes`/
    `included_by` (the quarantine precedent: present in data, never
    painted, on purpose). `src` is the
    importing unit; `name` is the bound name it imported; `through` is the
    directly-imported module (already has its own ordinary IncludeEdge);
    `target` is the module that first DECLARES `name`, reached by tracing
    re-export declarations from `through`; `via` is the (possibly empty)
    tuple of intermediate modules strictly between `through` and `target`.
    `type_space`: True when the
    chain resolved in TYPE space only (an interface / type alias / const
    enum -- erased at compile time), False for a real runtime VALUE export
    -- see engine's build_member_resolved own "found"/"found_type" status.
    Defaults False, so a construction that omits it describes a VALUE
    export."""
    src: str
    name: str
    through: str
    target: str
    via: tuple = ()
    line: int = 0
    type_space: bool = False


@dataclass(frozen=True)
class PhantomEdge:
    """An edge whose target the scan never admitted as a unit, kept so the gap is visible rather than silent."""
    plane: str
    src: str
    dst: str
    line: int = 0


# ---------------------------------------------------------------------------
# Raw per-file SITE FACTS -- the engine-side half
# of the MATCHED claims (net/fetch-route, event/emit+event/listen,
# ui/component-use). These mirror MemberResolvedEdge's own posture exactly:
# DATA-PLANE-shaped value objects, never resolved or joined here -- the
# join (composed-route table, event pairing, component-use resolution)
# is a separate step, over these raw facts plus the already-loaded
# model. `src` is the file the site was read in, matching
# every other per-unit dict's own key shape (`includes`, `member_resolved`,
# ...).
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RequestSite:
    """One client HTTP call site with a literal path argument --
    fetch(...)/axios.<verb>(...) (JS/TS) or requests.<verb>(...)/
    httpx.<verb>(...) (Python). `method_hint` is the literal verb the
    callee itself names (axios.get, requests.post, ...), "" when the
    call site never names one (a bare fetch()). `is_external` is True for
    a scheme:// or protocol-relative path -- recorded honestly, never
    dropped here; the net/fetch-route JOIN excludes it by its own rule."""
    src: str
    path: str
    line: int = 0
    method_hint: str = ""
    is_external: bool = False


@dataclass(frozen=True)
class EventSite:
    """One app-channel emit/listen site, for one of three ENUMERATED
    channel systems (eventemitter/postmessage/customevent -- see
    ambitgraph/jscalls.py's own JsFileFacts.event_sites docstring).
    `role` is "emit" or "listen"."""
    src: str
    role: str
    system: str
    channel: str
    line: int = 0


@dataclass(frozen=True)
class ComponentUseSite:
    """One JSX tag whose name is Capitalized -- the component convention.
    No refusal counter on the engine side (a tag name is always a bare
    identifier, never an expression) -- see JsFileFacts.component_use_sites."""
    src: str
    tag: str
    line: int = 0


@dataclass(frozen=True)
class ImportBindingTarget:
    """One resolved import binding -- `src` bound the local name `name` to
    `target`, the DIRECT one-hop specifier resolution only (never a
    re-export chain -- that is MemberResolvedEdge's own job). True by the
    plain meaning of the import statement, regardless of what symbol name
    `target` declares internally. See ambitgraph/edges.py's own
    build_import_binding_targets docstring for the full rationale."""
    src: str
    name: str
    target: str
    line: int = 0


# ---------------------------------------------------------------------------
# The PRODUCT-side output of a matched-edge join -- pure value objects,
# never constructed by load.py (unlike every dataclass
# above this point, which mirrors an artifact row 1:1). `kind` is always an
# ambit_map.registry.EDGE_KINDS key. `src`/`dst` are always real unit uids
# (a matched edge with an unresolved endpoint is never constructed -- it is
# a QuarantinedSite instead: no route/rpc/bucket nodes, and no
# half-guessed matched edges either).
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ComposedRoute:
    """The matched-join output row -- one declared Route, composed with the
    resolved mount prefixes where a mount resolved. `composed_path` is the
    join key net/fetch-route matches against; None when this route is
    UNCOMPOSABLE (its declaring unit's router is mounted more than once at
    different resolved prefixes, or -- defensively, never produced by
    today's packs, whose Mount facts are literal by construction -- at a
    non-literal prefix) -- a fetch-route join against an uncomposable
    route always refuses, never guesses a suffix. `mounted` is True iff
    exactly one resolved mount prefix applied (a root mount, prefix "",
    still counts as mounted -- its composed_path equals `path` either
    way)."""
    uid: str
    method: str
    path: str
    composed_path: object  # str, or None when uncomposable
    mounted: bool = False
    mount_prefix: str = ""
    mounting_uid: str = ""
    uncomposable_reason: str = ""


@dataclass(frozen=True)
class MatchedEdge:
    """One unit->unit matched (or, for ui/component-use only, proven)
    relationship. `label` is the short canvas edge label (e.g. a composed
    route path, or a channel name); `rule` names the match rule the
    sentence cites, so a rendered sentence is never a hedge."""
    src: str
    dst: str
    kind: str
    rule: str
    label: str = ""
    line: int = 0
    # "system": the event/emit and event/listen kinds' own
    # extra sentence slot (their template names the channel SYSTEM
    # alongside the channel itself); "" for every other kind.
    system: str = ""
    # "n_sites": the number of raw site facts this ONE edge
    # collapses --
    # join_fetch_routes' own dedupe-by-(src,dst,path) precedent, mirroring
    # CallEdge.n_sites exactly (repeated identical fetch() calls to the
    # same route count as ONE neighbour and never inflate the block's
    # own count). 1 for every other
    # kind (each emits at most one
    # edge per distinct fact).
    n_sites: int = 1


@dataclass(frozen=True)
class QuarantinedSite:
    """One site fact a join could not honestly resolve to a unit -- zero
    matches, more than one match (ambiguous), or (net/fetch-route only) a
    target excluded by rule (an external URL). Never invented as an edge;
    `raw` is the literal text (path/tag/channel) the site named, `reason`
    is one of the small enumerated set each join's own module docstring
    states."""
    src: str
    raw: str
    kind: str
    reason: str
    line: int = 0


@dataclass(frozen=True)
class Unit:
    """One file the scan admitted, with everything the join spine knows about it.
    Logic: identity and size first, then what language and family it belongs to, then
    the symbols found inside it and how it is reached; `family` and `route` are
    passed straight through from the artifact and are read-only by convention.
    """
    id: str
    uid: str
    sha1: str = ""
    bytes: int = 0
    lines: int = 0
    lang: str = ""
    family: object = None
    group: str = ""
    desc: str = ""
    prefix: str = ""
    access_gate: str = ""
    route: object = None
    routedness: str = ""
    symbols: tuple = ()
    grouping_key: str = ""
    grouping_derived: bool = False
    unresolved_refs: tuple = ()
    self_refs: tuple = ()
    table_ops: tuple = ()
    unknown_sql_sites: tuple = ()
    inbound: int = 0


@dataclass(frozen=True)
class TableNode:
    """One database table the scan found referenced, as a node beside the file units.
    Logic: `id` carries the "t:" prefix that makes it a node id while `name` stays bare,
    and `ddl_owners` names the units that DEFINE the table rather than merely use it.
    """
    id: str
    name: str
    ddl_owners: tuple = ()
    readers: int = 0
    writers: int = 0
    ops: tuple = ()


@dataclass(frozen=True)
class CoverageReport:
    """Its dict-valued fields (inventory_skipped, bounds, caps, and the
    coverage/totals/instrument blocks) alias the parsed artifact JSON
    verbatim and are read-only by convention -- see the module docstring."""
    symbols_generated_at: str = ""
    edges_generated_at: object = None
    symbols_coverage: dict = field(default_factory=dict)
    edges_coverage: object = None
    symbols_totals: dict = field(default_factory=dict)
    edges_totals: object = None
    symbols_instrument: dict = field(default_factory=dict)
    edges_instrument: object = None
    symbols_engine: str = ""
    edges_engine: object = None
    # The content fingerprint of the engine build that produced this
    # run's free plane, read verbatim off symbols.json. None on a run
    # recorded before this field existed, in which case
    # symbols_engine_fingerprint_absent is True so a reader can tell
    # "checked and genuinely absent" from "field never read".
    symbols_engine_fingerprint: object = None
    symbols_engine_fingerprint_absent: bool = False
    symbols_config_hash: str = ""
    edges_config_hash: object = None
    symbols_stale_after_hours: object = None
    edges_stale_after_hours: object = None
    caps: object = None
    inversion_contract: object = None
    ambiguous_names: object = None
    ambiguous_sample: tuple = ()
    unvalidated_names: object = None
    bounds_state: str = "absent"
    bounds_reason: object = None
    bounds: object = None
    inventory_skipped: dict = field(default_factory=dict)
    #: The PATHS behind `inventory_skipped`'s counts, per skip reason -- the
    #: files the scan saw and did not index. `inventory_skipped` answers "how
    #: many", this answers "which", and only the second can tell a page which
    #: documents sit beside a file.
    #:
    #: ⚠ EMPTY MEANS UNKNOWN, NEVER "NONE". A run with no readable inventory
    #: leaves this {}, exactly as it leaves the bounds unknown; a reader must
    #: not turn that into a claim that a folder holds no documents. The
    #: distinction is the whole reason the layer above it can ship an honest
    #: "nothing explains this file" without lying.
    inventory_skipped_detail: dict = field(default_factory=dict)


@dataclass(frozen=True)
class DamagedRun:
    """A run that could not be loaded, carrying which artifact failed and why, so a caller reports rather than guesses.
    Logic: `ok` is False by construction, which is what lets a caller tell this apart from a
    loaded model without inspecting the type.
    """
    artifact: str
    reason: str
    run_dir: str
    ok: bool = False


@dataclass(frozen=True)
class MapModel:
    """The whole join spine for one scan: every unit and table, and every edge between them.
    Logic: two node namespaces (units by uid, tables by bare name) plus each edge plane
    held BOTH ways round, so a fan-out and a fan-in are lookups rather than scans;
    the mapping fields alias the parsed artifact and are read-only by convention.
    """
    run_dir: str
    units: dict
    tables: dict
    includes: dict
    included_by: dict
    references: dict
    referenced_by: dict
    calls: dict
    called_by: dict
    coverage: CoverageReport
    derived_grouping: bool
    edges_damaged: bool
    edges_reason: object
    phantom_edges: tuple
    id_collisions: tuple
    # Data-plane only (see MemberResolvedEdge above):
    # uid -> tuple[MemberResolvedEdge, ...], the SAME per-unit dict shape
    # `includes` uses. Defaulted so a MapModel(...) built by hand
    # (as a test fixture does) may omit it.
    member_resolved: dict = field(default_factory=dict)
    # Raw per-unit SITE FACTS, the SAME
    # uid -> tuple[...] shape `member_resolved` uses. Defaulted so
    # a hand-built MapModel(...) may omit them. Never joined/resolved here.
    request_sites: dict = field(default_factory=dict)
    event_sites: dict = field(default_factory=dict)
    component_use_sites: dict = field(default_factory=dict)
    # The SAME uid -> tuple[...] shape as the three rows just above.
    # Defaulted so a hand-built MapModel(...) may omit it.
    # See ImportBindingTarget above.
    import_binding_targets: dict = field(default_factory=dict)
    ok: bool = True

    def node(self, node_id):
        """Return the unit or table that a node id names, over both namespaces in one lookup.
        Logic: tries the uid namespace first, then, only for an id carrying the "t:"
        prefix, the table namespace with that prefix stripped.

        @param node_id: a unit uid, or a table id in its prefixed "t:name" form (str)
        @return: the Unit or TableNode, or None when neither namespace holds it; never raises
        """
        if node_id in self.units:
            return self.units[node_id]     # the uid namespace wins: a uid literally starting "t:" stays a unit
        if node_id.startswith(TABLE_ID_PREFIX):
            name = node_id[len(TABLE_ID_PREFIX):]   # "t:orders" -> "orders"
            if name in self.tables:
                return self.tables[name]   # `tables` is keyed by the BARE name, never by the prefixed id
        return None

    def units_by_group(self):
        """Return the units gathered under their grouping key.
        Logic: walks the uids in sorted order so each group fills in uid order, then
        sorts the keys and freezes each group.

        @return: a dict of grouping_key (str) -> tuple of Units, keys sorted, rebuilt on each call
        """
        # rebuilt rather than cached: a frozen dataclass must not write a cache into itself
        groups = {}
        for uid in sorted(self.units):
            u = self.units[uid]           # `units` is keyed by uid, so iterating its sorted keys walks units in uid order
            # append order IS uid order, because the loop above walks sorted uids -- no later sort
            # of the units themselves is needed, or done
            groups.setdefault(u.grouping_key, []).append(u)
        # two separate purposes, and neither is equality -- dict equality ignores key order, so the
        # sort changes no comparison: sorting delivers the sorted keys the header promises a caller,
        # and the tuple makes each group immutable per the module's own "sequence fields are tuples"
        # rule
        return {k: tuple(v) for k, v in sorted(groups.items())}

    @property
    def unit_ids(self):
        """Return every unit's uid, sorted.

        @return: a tuple of uid strings, rebuilt on each call
        """
        # rebuilt rather than cached, as in units_by_group: a frozen dataclass must not write a
        # cache into itself
        return tuple(sorted(self.units))

    @property
    def table_ids(self):
        """Return every table's prefixed id, sorted.

        @return: a tuple of ids in their "t:name" form, rebuilt on each call
        """
        # read off each row's own id field, never rebuilt from the dict key: the key is the BARE
        # name, and only the prefixed form is a node id the `node` lookup above accepts
        return tuple(sorted(t.id for t in self.tables.values()))
