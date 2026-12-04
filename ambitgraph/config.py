"""Scan configuration. Everything customer-specific arrives HERE — the engine
itself carries no vocabulary, no paths, no assumptions about any one codebase.
"""
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import langs, text_capture
from .symbols import _norm_webroot

# Default model/effort per LLM stage, overridable via the `models` config key.
# Extraction and assignment are high-volume per-batch reading; clustering,
# unification, and role classification are the hard inference.
DEFAULT_MODELS = {
    "extract":   {"model": "sonnet", "effort": "medium"},
    "cluster":   {"model": "opus",   "effort": "high"},
    "unify":     {"model": "opus",   "effort": "high"},
    "roles":     {"model": "opus",   "effort": "high"},
    "vocab":     {"model": "sonnet", "effort": "medium"},
    "ownership": {"model": "sonnet", "effort": "medium"},
    "suggest":   {"model": "sonnet", "effort": "medium"},
    "explain":   {"model": "sonnet", "effort": "medium"},
}


def _read_structured(path: Path):
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() in (".yml", ".yaml"):
        import yaml
        return yaml.safe_load(text) or {}
    return json.loads(text)


@dataclass
class ScanConfig:
    # what to read
    # This list's canonical, ORDER-preserved definition lives in
    # ambitgraph/langs.py's ENGINE_DEFAULT_INCLUDE_EXT -- the order is
    # byte-load-bearing through config_hash, so list(...) here reproduces
    # it verbatim, never regenerates it.
    include_ext: list = field(
        default_factory=lambda: list(langs.ENGINE_DEFAULT_INCLUDE_EXT))
    # `venv`/`.venv` are in the defaults -- a zero-config scan of a typical
    # Python repo would otherwise walk its own virtualenv. Matched at ANY
    # depth, the same as every other
    # entry here (build_inventory/_walk_files check `any(part in
    # cfg.exclude_dirs for part in ...parts)`, never a top-level-only
    # prefix), so a nested src/service/.venv is excluded too.
    exclude_dirs: list = field(default_factory=lambda: [
        # ".ambit" is ambit's own control directory -- a scanned repo's
        # responsibility record and message ledger live there -- excluded like
        # ".git" so the tool's own metadata never enters the code census.
        ".git", ".ambit", "node_modules", "vendor", "dist", "build",
        "__pycache__", "venv", ".venv",
    ])
    # probe-shaped FILES are ours, never the scanned project's own code —
    # defense in depth beside harvest.py's unit-level probe guard (fragments)
    exclude_globs: list = field(default_factory=lambda: ["*ambit_probe_*"])
    include_globs: list = field(default_factory=list)  # non-empty = scan ONLY these
    redact_secret_files: bool = True       # keep .env/keys/creds out of the scan
    max_file_bytes: int = 400_000          # skip generated/bundled monsters
    skip_minified: bool = True             # avg line length heuristic
    # write results/text_capture.json: each unit's opening words and a bounded
    # excerpt, plus the documents beside it, so a run directory explains its
    # files without the repository. Outside config_hash and the reuse keys: it
    # adds or omits that one artifact and changes no other result.
    explain_capture: bool = False
    # how much of each file that capture keeps: {"lines": n, "chars": n}, the
    # earlier bound cutting. Recorded in scan.json, so a run whose recorded
    # bounds differ rebuilds its capture; outside config_hash and the reuse
    # keys for the same reason as the switch above.
    capture_bounds: dict = field(
        default_factory=lambda: dict(text_capture.CAPTURE_BOUNDS))

    # the scanned project's declared world (may be empty on a first, unnamed scan)
    vocabulary: dict = field(default_factory=dict)   # family -> one-line definition
    areas: dict = field(default_factory=dict)        # area -> one-line definition
    domain_notes: str = ""                           # optional project context, free text

    # batching for the extraction fan-out
    batch_max_files: int = 20
    batch_max_bytes: int = 400_000

    # duplication analysis — deterministic, no LLM
    dup_threshold: float = 0.7            # Jaccard needed to join a cluster
    dup_window: int = 60                  # snippet lines below each anchor
    dup_shingle_k: int = 5                # tokens per shingle
    dup_max_posting: int = 64             # boilerplate-shingle pairing cap

    # per-stage model overrides, e.g. {"extract": {"model": "opus"}}
    models: dict = field(default_factory=dict)

    # config-driven file classification for the deterministic symbol
    # plane. Ordered, first-match-wins globs; the engine ships no family
    # names of its own.
    families: list = field(default_factory=list)
    groups: dict = field(
        default_factory=lambda: {"mode": "dirname", "collapse_depth": 3})
    # folder names that mark a scripts folder beyond the built-in scripts,
    # bin and tools (families.py), e.g. ["lantern"]. Matched like those:
    # against any directory segment of a file's path, in any case, never its
    # own name. Read by the page's family rule from scan.json; outside
    # config_hash and the reuse keys, since it changes no measured result.
    script_dirs: list = field(default_factory=list)

    # Deterministic edges. All defaults are
    # empty or inert: a config declaring none of these produces no
    # references and an honest coverage.blind line saying why, never a
    # silent guess (everything project-specific arrives as configuration).
    webroot: str = "."                        # context-relative ("/...") base
    asset_roots: list = field(default_factory=list)     # e.g. ["js/"]
    asset_exclude: list = field(default_factory=list)   # e.g. ["js/vendor/**"]
    edge_calls_cap: int = 40                  # largest-n_sites-first, per caller

    # Access gates, routes, and the provenance stamp's declared staleness
    # threshold. In the engine the concept is ALWAYS access_gate; "gate"
    # is an export-schema word used only at the codelib export boundary.
    access_gates: list = field(default_factory=list)  # [{label, contains|negated_call}]
    access_gate_default: str = "public"
    routes: list = field(default_factory=list)          # [{match, url}]
    stale_after_hours: int = 48

    # The gate field is an ORDERED list of alternative entry doors, each a
    # base credential plus optional qualifiers -- never a boolean-expression
    # grammar. `qualifiers` teaches symbols.py's door resolver how to
    # recognize a qualifier CALL/CHECK conjoined with a base credential
    # inside one door's own condition; `include_gates` maps an include
    # directive straight to a pre-known door list + refinements. Both sit
    # beside the access_gates shape and neither is required.
    qualifiers: list = field(default_factory=list)      # [{tag, call|method_equals[, capture_scope]}]
    include_gates: list = field(default_factory=list)   # [{include, doors, refinements}]
    # The inline env-secret bearer idiom is a bearer door even without
    # bearerOk(): a boolean variable assigned true inside an if whose OWN
    # condition calls a constant-time compare AND reads an env secret (a
    # bare boolean, never itself callable, so no negated_call rule can name
    # it) is recognized as a bearer door for that branch. None (the
    # default) means the idiom is not configured -- no bare-boolean
    # recognition happens at all, byte-for-byte the behavior when it is off.
    bearer_idiom: dict | None = None   # {compare_call, env_call}

    def clamp(self) -> None:
        """Nonsense duplication-config values must never silently disable
        the guard they configure: `dup_threshold` above
        1.0 makes `best_sim < dup_threshold` true for every possible
        jaccard score (max 1.0) — a universal silent pass, even for a
        byte-identical copy. A `dup_shingle_k` far larger than any real
        snippet makes `shingles()` return an empty set for every window,
        the same universal-pass outcome by a different door. Both the
        file-config load path (`.load`) and `gate_check`'s scan.json merge
        (which bypasses `.load`, setting attrs directly) call this — the
        clamp lives once, here, so every caller of ScanConfig gets it."""
        self.dup_threshold = max(0.0, min(float(self.dup_threshold), 1.0))
        self.dup_shingle_k = max(1, min(int(self.dup_shingle_k), 32))

    def model_for(self, stage: str) -> dict:
        if stage not in DEFAULT_MODELS:
            raise KeyError(f"unknown LLM stage: {stage}")
        merged = dict(DEFAULT_MODELS[stage])
        merged.update(self.models.get(stage, {}))
        return merged

    @classmethod
    def load(cls, path: str | Path) -> "ScanConfig":
        data = _read_structured(Path(path))
        cfg = cls()
        for key, value in data.items():
            if not hasattr(cfg, key):
                raise KeyError(f"unknown config key: {key}")
            setattr(cfg, key, value)
        # the reserved-name rules hold on EVERY load path, not only --vocab
        if cfg.vocabulary:
            cfg.vocabulary = _validate_declared("vocabulary", cfg.vocabulary)
        if cfg.areas:
            cfg.areas = _validate_declared("areas", cfg.areas)
        # Typed at load, unconditionally -- a wrong-TYPED value is refused
        # here, so it can never pass `check` and then kill a later build
        # (portal.py's _check_* and _validate_* functions are the idiom this
        # mirrors). Unlike the
        # vocabulary/areas gate above (skipped when falsy), these validate
        # on every load so an empty-but-wrong-shaped value can never slip
        # through by being falsy.
        cfg.families = _validate_families(cfg.families)
        cfg.script_dirs = _validate_folder_names("script_dirs", cfg.script_dirs)
        # Same unconditional-typed-at-load discipline for
        # webroot/asset_roots/asset_exclude/edge_calls_cap.
        cfg.webroot = _validate_webroot(cfg.webroot)
        # groups validated AFTER webroot -- an override key is
        # checked against the declared webroot, same order
        # asset_roots/asset_exclude already require.
        cfg.groups = _validate_groups(cfg.groups, cfg.webroot)
        cfg.asset_roots = _validate_asset_path_list(
            "asset_roots", cfg.asset_roots, cfg.webroot)
        cfg.asset_exclude = _validate_asset_path_list(
            "asset_exclude", cfg.asset_exclude, cfg.webroot)
        cfg.edge_calls_cap = _validate_positive_int(
            "edge_calls_cap", cfg.edge_calls_cap)
        # Same discipline again for access_gates/routes/stale_after_hours.
        cfg.access_gates = _validate_access_gates(cfg.access_gates)
        cfg.access_gate_default = _validate_nonempty_str(
            "access_gate_default", cfg.access_gate_default)
        cfg.routes = _validate_routes(cfg.routes)
        cfg.stale_after_hours = _validate_positive_int(
            "stale_after_hours", cfg.stale_after_hours)
        # Same unconditional-typed-at-load discipline as access_gates
        # above -- additive, never required.
        cfg.qualifiers = _validate_qualifiers(cfg.qualifiers)
        cfg.include_gates = _validate_include_gates(cfg.include_gates)
        cfg.bearer_idiom = _validate_bearer_idiom(cfg.bearer_idiom)
        cfg.capture_bounds = _validate_capture_bounds(cfg.capture_bounds)
        cfg.clamp()
        return cfg


# 'none' (vocab) and 'unknown' (ownership) are the scan's own sentinels; a
# declared family/area with either name would be indistinguishable from them
# in the ratified map.
_RESERVED_NAMES = ("none", "unknown")


def _validate_declared(kind: str, data) -> dict:
    if not isinstance(data, dict):
        raise ValueError(f"{kind} must be a name: definition mapping")
    out = {}
    for name, definition in data.items():
        if not isinstance(name, str) or not isinstance(definition, str):
            raise ValueError(
                f"{kind} entries must be name: definition strings ({name!r})")
        if name.strip().lower() in _RESERVED_NAMES:
            raise ValueError(f"{kind} name {name!r} is reserved by the scan")
        out[name.strip()] = definition.strip()
    return out


# a family may not collide with the scan's own sentinels: 'none'/'unknown'
# (the vocab/area rule above) plus the cluster stage's own 'singletons'
# sentinel (stages.py). This is a separate set rather than a wider
# _RESERVED_NAMES, so a customer vocabulary/area named "singletons" stays
# allowed.
_RESERVED_FAMILY_NAMES = ("none", "unknown", "singletons")


def _validate_families(value) -> list:
    """families is a list of {name, label, match: [glob,...]}, ordered,
    first-match-wins. Typed at load -- a wrong-TYPED value (a string, a
    dict) is refused here with a named message, never left to fail later,
    deep inside the scan, unrecognizably."""
    if not isinstance(value, list):
        raise ValueError(
            f"families must be a list of {{name, label, match}} objects, "
            f"got {type(value).__name__}")
    out = []
    for i, entry in enumerate(value):
        if not isinstance(entry, dict):
            raise ValueError(
                f"families[{i}] must be an object with name/label/match, "
                f"got {type(entry).__name__}")
        name, label, match = entry.get("name"), entry.get("label"), entry.get("match")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"families[{i}].name must be a non-empty string")
        if name.strip().lower() in _RESERVED_FAMILY_NAMES:
            raise ValueError(f"families[{i}].name {name!r} is reserved by the scan")
        if not isinstance(label, str) or not label.strip():
            raise ValueError(f"families[{i}].label must be a non-empty string")
        if (not isinstance(match, list) or not match
                or not all(isinstance(g, str) for g in match)):
            raise ValueError(
                f"families[{i}].match must be a non-empty list of glob strings")
        out.append({"name": name.strip(), "label": label.strip(),
                    "match": list(match)})
    return out


def _validate_groups(value, webroot: str = ".") -> dict:
    """groups: {mode: "dirname", collapse_depth: N, overrides: {prefix:
    depth}} -- only dirname mode is supported. `overrides` lets a user
    express their OWN group_for rules that need a different collapse depth
    on one subtree (e.g. a flat operations-tooling area that should never
    collapse past its own top segment) without changing every other
    group's depth.

    An override KEY matches the WEBROOT-RELATIVE grouped path (the same
    normalization classify_group applies), the identical space
    asset_roots/asset_exclude already guard -- a customer writing an
    override prefixed with the declared webroot ("webapp/tools/") is the
    SAME repo-relative-vs-webroot-relative mistake, refused here, loudly,
    mirroring that guard exactly."""
    if not isinstance(value, dict):
        raise ValueError(
            f"groups must be an object with mode/collapse_depth, got "
            f"{type(value).__name__}")
    mode = value.get("mode", "dirname")
    if mode != "dirname":
        raise ValueError(
            f'groups.mode must be "dirname" (v1 supports only dirname), '
            f"got {mode!r}")
    depth = value.get("collapse_depth", 3)
    if isinstance(depth, bool) or not isinstance(depth, int) or depth < 1:
        raise ValueError(
            f"groups.collapse_depth must be a positive integer, got {depth!r}")
    overrides = value.get("overrides") or {}
    if not isinstance(overrides, dict):
        raise ValueError(
            f"groups.overrides must be an object of {{prefix: depth}}, "
            f"got {type(overrides).__name__}")
    root = _norm_webroot(webroot)
    root_prefix = (root + "/") if root else None
    norm_overrides = {}
    for prefix, override_depth in overrides.items():
        if not isinstance(prefix, str) or not prefix:
            raise ValueError(
                f"groups.overrides key must be a non-empty string, "
                f"got {prefix!r}")
        if (isinstance(override_depth, bool)
                or not isinstance(override_depth, int) or override_depth < 1):
            raise ValueError(
                f"groups.overrides[{prefix!r}] must be a positive "
                f"integer, got {override_depth!r}")
        if root_prefix and (prefix.lstrip("/") == root
                            or prefix.lstrip("/").startswith(root_prefix)):
            raise ValueError(
                f"groups.overrides key {prefix!r} starts with the "
                f"declared webroot {webroot!r} -- override keys match "
                f"the WEBROOT-RELATIVE grouped path, which is ALREADY "
                f"relative to the webroot -- drop the {root!r} prefix "
                f"from {prefix!r}")
        norm_overrides[prefix] = override_depth
    return {"mode": mode, "collapse_depth": depth, "overrides": norm_overrides}


def _validate_nonempty_str(name: str, value) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{name} must be a non-empty string, got {value!r}")
    return value


def _validate_webroot(value) -> str:
    """webroot is the base a `/`-rooted include or reference resolves
    against. Typed at load, same discipline as families/groups above."""
    return _validate_nonempty_str("webroot", value)


def _validate_str_list(name: str, value) -> list:
    """asset_roots / asset_exclude are both lists of glob/prefix strings.
    One shared shape check, one message."""
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ValueError(
            f"{name} must be a list of strings, got {type(value).__name__}")
    return list(value)


def _validate_folder_names(name: str, value) -> list:
    """Return a list of single folder names, or refuse it naming the key.
    Logic: the shared list-of-strings check first, then each entry must be
    a non-blank name with no "/" or "\\" -- a path can never equal one
    directory segment, so it would be a rule that silently never matches.

    @param name: the config key, for the refusal message (str)
    @param value: the configured value (any)
    @return: the names, as given (list of str)
    @raises ValueError: when the value is not a list of such names
    """
    out = _validate_str_list(name, value)
    bad = [v for v in out if not v.strip() or "/" in v or "\\" in v]
    if bad:
        raise ValueError(
            f"{name} must be folder names, one directory segment each, "
            f"with no '/' or '\\' and none blank -- got {bad!r}")
    return out


def _validate_asset_path_list(name: str, value, webroot: str) -> list:
    """asset_roots AND asset_exclude are BOTH matched against the markup's
    OWN src=/href= text --
    inherently webroot-relative (a <script src="js/x.js"> means
    "js/x.js" under the webapp root; asset_exclude's own glob_match runs
    against that identical candidate string, one line down in
    edges.py's extract_references_for_file) -- while every OTHER match
    key here (families, routes, access_gates' contains, include_globs,
    ...) matches the repo-relative MANIFEST path. A customer applying
    that same repo-relative mental model to EITHER key naturally writes
    the webroot as a prefix ("webapp/js/vendor/**") and gets a dead
    exclusion (or zero references for asset_roots itself), silently --
    refused here, loudly, for both keys through this ONE validator so
    the guard can never drift between them."""
    out = _validate_str_list(name, value)
    root = _norm_webroot(webroot)
    if root:
        prefix = root + "/"
        bad = [r for r in out
              if r.lstrip("/") == root or r.lstrip("/").startswith(prefix)]
        if bad:
            raise ValueError(
                f"{name} {bad!r} starts with the declared webroot "
                f"{webroot!r} -- {name} is matched against the "
                f"markup's OWN src=/href= value, which is ALREADY "
                f"webroot-relative (a <script src=\"js/x.js\"> means "
                f"\"js/x.js\" under the webapp root, not under the repo "
                f"root) -- drop the {root!r} prefix from {bad!r}")
    return out


def _validate_positive_int(name: str, value) -> int:
    """A positive int, or a refusal naming the key -- the same typed-at-load
    check families/groups apply, for a numeric key such as edge_calls_cap
    or stale_after_hours."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{name} must be a positive integer, got {value!r}")
    return value


def _validate_capture_bounds(value) -> dict:
    """Return the capture bounds as a fresh lines-and-characters pair, or refuse them.

    @param value: the configured bounds (any)
    @return: {"lines": n, "chars": n}, each a positive integer (dict)
    @raises ValueError: when the value is not exactly those two keys, each a positive integer
    """
    if not isinstance(value, dict) or set(value) != {"lines", "chars"}:
        raise ValueError(f'capture_bounds must be {{"lines": n, "chars": n}}, '
                         f'got {value!r}')
    return {name: _validate_positive_int(f"capture_bounds.{name}", value[name])
            for name in ("lines", "chars")}


# An access_gates label may not be gate, none, or unknown -- 'gate'
# specifically because the ENGINE's own concept is access_gate everywhere;
# a customer label of literally 'gate' would be indistinguishable from the
# engine's own name for that concept.
# 'internal' is ALSO an engine-computed special value (classify_access_gate
# returns it, unconditionally, whenever classify_routedness proves a unit
# unreachable) -- reserved for the same reason 'gate'/'none'/'unknown'
# are: a customer rule using that exact label would collide with a
# value the engine itself emits.
#
# 'container-role' is reserved for the identical reason --
# classify_access_gate returns it, unconditionally, for a web-routed unit
# whose web.xml carries a role-bearing (non-empty) auth-constraint, so that
# URL never falls through to access_gate_default: an anonymous stranger who
# cannot reach a URL must never see it labelled "public".
#
# 'unverified' is reserved for the identical reason -- classify_access_gate
# returns it, unconditionally, for a unit whose web.xml exists but carries a
# security-constraint this reader could not parse (UNKNOWN_UNPARSEABLE_PATTERN).
# It is deliberately its OWN label, never 'internal' (the URL is not proven
# unreachable, only not proven reachable) and never a configured
# `default` (that would be exactly the false "public" claim the unreachable
# rule exists to prevent).
#
# 'no-grammar' is reserved for a THIRD distinct "content matching cannot be
# trusted" reason -- classify_access_gate returns it, unconditionally,
# whenever a rule IS configured (access_gates_cfg non-empty) but the unit's
# own language has no symbols.py blanking grammar (the allow_unknown=True
# seam means the "blanked" text handed to matching is actually RAW,
# unblanked text for a grammarless extension -- a `contains` rule can
# trivially fire on a `//`/`#` comment or a string literal that was never
# actually protected, which would be a fabricated verdict).
# Deliberately its own label, never 'unverified' (a different, routedness-
# only reason) and never a configured `default` (matching was never
# attempted at all, so `default` would claim a confidence this scan does
# not have).
_RESERVED_GATE_LABELS = ("gate", "none", "unknown", "internal", "container-role",
                        "unverified", "no-grammar")


# negated_call must be an IDENTIFIER -- a bare (optionally dotted, e.g.
# "MessageDigest.isEqual") function NAME, never a call-site spelling (no
# parens -- the matcher appends its own `\s*\(`) and never a regex (the
# validator promises "an argument-agnostic function-name pattern," not a
# pattern language). A `str` truthiness check alone lets "isAuthorized(", a
# bare "(", a regex like "isAuthorized.*", or a whitespace-only value
# through silently -- caught only much later (or never) at scan time.
# A trailing `$` would match just BEFORE a trailing newline, not only at
# the true end of string -- so a YAML block-scalar value with a trailing
# "\n" (real content plus one newline, not blank/whitespace-only, so it
# passed the check above too) would PASS this validator, then silently
# never match anything at scan time (a `\n` never sits adjacent to a `(`
# in real source) -- a dead rule, never a false label, but a config
# author's belief that a gate is enforced when it never fires. `\Z` --
# unlike `$` -- matches ONLY the true end of string, and `.fullmatch` (not
# `.match`) requires the ENTIRE value to match, not just a prefix of it.
_NEGATED_CALL_NAME_RX = re.compile(
    r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*\Z")

# A base credential label renders as a door's own LEADING segment
# (`staff`, `bearer`) -- it can never itself look like a qualifier
# suffix or a compound door string. No '+' (that is the ONE character a
# door string uses to join base+qualifiers into one flat string).
_BASE_LABEL_RX = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*\Z")


def _validate_access_gates(value) -> list:
    """access_gates is an ORDERED list of rules, first-match-wins, matched
    on comment-blanked text. Each entry is EITHER `{label, contains}` (a
    literal substring) OR `{label, negated_call}` (an argument-agnostic
    function-name pattern -- see symbols.py's negated_refusal_present --
    matched only in its negated-refusal shape). Exactly one of
    contains/negated_call is required -- neither, or both, is refused rather
    than silently picking one, the same discipline that keeps a
    `regex` key from being silently accepted and ignored. negated_call is
    additionally required to be IDENTIFIER-shaped -- letters/digits/
    underscore, optionally dotted; no parens, no regex metacharacters, no
    blank/whitespace-only value."""
    if not isinstance(value, list):
        raise ValueError(
            f"access_gates must be a list of {{label, contains|negated_call}} "
            f"objects, got {type(value).__name__}")
    out = []
    for i, entry in enumerate(value):
        if not isinstance(entry, dict):
            raise ValueError(
                f"access_gates[{i}] must be an object with "
                f"label/contains|negated_call, got {type(entry).__name__}")
        label = entry.get("label")
        if not isinstance(label, str) or not label.strip():
            raise ValueError(f"access_gates[{i}].label must be a non-empty string")
        if label.strip().lower() in _RESERVED_GATE_LABELS:
            raise ValueError(
                f"access_gates[{i}].label {label!r} is reserved by the scan")
        if not _BASE_LABEL_RX.fullmatch(label.strip()):
            raise ValueError(
                f"access_gates[{i}].label {label!r} must be BASE-shaped "
                f"(letters/digits/underscore/hyphen, starting with a "
                f"letter, no '+') -- a base credential label is the thing "
                f"a door STARTS with, never a qualifier suffix spelling.")
        contains, negated_call = entry.get("contains"), entry.get("negated_call")
        if contains is not None and negated_call is not None:
            raise ValueError(
                f"access_gates[{i}] must have exactly one of "
                f"contains/negated_call, not both")
        if contains is not None:
            if not isinstance(contains, str) or not contains:
                raise ValueError(
                    f"access_gates[{i}].contains must be a non-empty string")
            out.append({"label": label.strip(), "contains": contains})
        elif negated_call is not None:
            if (not isinstance(negated_call, str)
                    or not _NEGATED_CALL_NAME_RX.fullmatch(negated_call)):
                raise ValueError(
                    f"access_gates[{i}].negated_call must be an "
                    f"identifier-shaped function name (letters/digits/"
                    f"underscore, optionally dotted like "
                    f"'MessageDigest.isEqual') -- no parens, no regex "
                    f"metacharacters, no blank value -- got {negated_call!r}")
            out.append({"label": label.strip(), "negated_call": negated_call})
        else:
            raise ValueError(
                f"access_gates[{i}] must have one of contains/negated_call")
    return out


# routes[].url may name exactly one placeholder, {path}: "{path} is the
# only placeholder." Any other {name} is refused at LOAD time, not
# discovered later as a literal "{oops}" in a URL.
_ROUTE_PLACEHOLDER_RX = re.compile(r"\{([^{}]*)\}")
_ALLOWED_ROUTE_PLACEHOLDERS = {"path"}


def _validate_routes(value) -> list:
    """routes is an ORDERED list of {match, url}, first-match-wins.
    `url: null` is itself a valid, meaningful entry ("not
    HTTP-reachable")."""
    if not isinstance(value, list):
        raise ValueError(
            f"routes must be a list of {{match, url}} objects, got "
            f"{type(value).__name__}")
    out = []
    for i, entry in enumerate(value):
        if not isinstance(entry, dict):
            raise ValueError(
                f"routes[{i}] must be an object with match/url, got "
                f"{type(entry).__name__}")
        match = entry.get("match")
        if not isinstance(match, str) or not match:
            raise ValueError(f"routes[{i}].match must be a non-empty string")
        url = entry.get("url")
        if url is not None:
            if not isinstance(url, str):
                raise ValueError(
                    f"routes[{i}].url must be a string or null, got "
                    f"{type(url).__name__}")
            bad = [p for p in _ROUTE_PLACEHOLDER_RX.findall(url)
                  if p not in _ALLOWED_ROUTE_PLACEHOLDERS]
            if bad:
                raise ValueError(
                    f"routes[{i}].url {url!r} names an unknown placeholder "
                    f"{{{bad[0]}}} -- {{path}} is the only placeholder in v1")
        out.append({"match": match, "url": url})
    return out


# A qualifier tag (+origin, +csrf, +post, +scopeCan) is an identifier -- it
# becomes a literal "+tag" suffix on a door string, so it can never itself
# carry a '+', a paren, or whitespace.
_QUALIFIER_TAG_RX = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*\Z")

# qualifiers[].call is ALWAYS a call PREFIX ending in a literal '(' --
# symbols.py's own door resolver relies on this exact shape (it slices the
# call's own balanced argument list starting from that '(') for every
# call-shaped qualifier, not just the capture_scope ones. A value missing
# the trailing '(' silently never matches at scan time -- the same "dead
# rule, never a false label" failure mode _NEGATED_CALL_NAME_RX already
# closes for negated_call.
_QUALIFIER_CALL_RX = re.compile(r"^[A-Za-z_][\w.]*\(\Z")


def _validate_qualifiers(value) -> list:
    """`qualifiers` teaches symbols.py's door resolver how to recognize a
    QUALIFIER -- a call or a method check conjoined with a base credential
    inside one door's own
    condition (`isAuthorized(session) && originOk(request) &&
    csrfOk(...)` -> `staff+origin+csrf`). Each entry is `{tag,
    call[, capture_scope]}` (a call-shaped qualifier, argument-agnostic
    exactly like access_gates' negated_call -- e.g. `originOk(`,
    `csrfOk(`, or `scopeCan(` with `capture_scope: true` so the resolver
    reads the call's own literal-string argument as the door's `+scopeCan
    (<scope>)` suffix) or `{tag, method_equals}` (a request-method check,
    e.g. `{tag: post, method_equals: "POST"}`) -- exactly one of
    call/method_equals, never both. Typed at load, same discipline as
    access_gates."""
    if not isinstance(value, list):
        raise ValueError(
            f"qualifiers must be a list of {{tag, call|method_equals}} "
            f"objects, got {type(value).__name__}")
    out = []
    for i, entry in enumerate(value):
        if not isinstance(entry, dict):
            raise ValueError(
                f"qualifiers[{i}] must be an object with "
                f"tag/call|method_equals, got {type(entry).__name__}")
        tag = entry.get("tag")
        if not isinstance(tag, str) or not _QUALIFIER_TAG_RX.fullmatch(tag):
            raise ValueError(
                f"qualifiers[{i}].tag must be an identifier-shaped string "
                f"(letters/digits/underscore, no '+', no parens, no "
                f"blank value) -- got {tag!r}")
        call, method_equals = entry.get("call"), entry.get("method_equals")
        if call is not None and method_equals is not None:
            raise ValueError(
                f"qualifiers[{i}] must have exactly one of "
                f"call/method_equals, not both")
        capture_scope = entry.get("capture_scope", False)
        if not isinstance(capture_scope, bool):
            raise ValueError(
                f"qualifiers[{i}].capture_scope must be a boolean, "
                f"got {capture_scope!r}")
        if call is not None:
            if not isinstance(call, str) or not _QUALIFIER_CALL_RX.fullmatch(call):
                raise ValueError(
                    f"qualifiers[{i}].call must be a call PREFIX ending "
                    f"in a literal '(' (e.g. 'originOk(', 'scopeCan(') -- "
                    f"got {call!r}")
            out.append({"tag": tag, "call": call, "capture_scope": capture_scope})
        elif method_equals is not None:
            if capture_scope:
                raise ValueError(
                    f"qualifiers[{i}].capture_scope is only meaningful "
                    f"with call, not method_equals")
            if not isinstance(method_equals, str) or not method_equals:
                raise ValueError(
                    f"qualifiers[{i}].method_equals must be a non-empty "
                    f"string, got {method_equals!r}")
            out.append({"tag": tag, "method_equals": method_equals})
        else:
            raise ValueError(f"qualifiers[{i}] must have one of call/method_equals")
    return out


# A door is ONE FLAT STRING, never a boolean-expression language for the
# gate field: a grammar that could hold booleans stops being renderable as
# chips and stops being greppable -- the two things an inventory label is
# for. A door is a base, optionally followed by one or more "+tag" or
# "+tag(<scope>)" qualifier suffixes. '&&'/'||' are refused outright; a
# bare '(' or ')' is refused UNLESS it is part of a "+scopeCan(<scope>)"
# qualifier's own scope literal -- the one qualifier shape named with a
# parenthesized argument.
#
# The scope body is "[A-Za-z0-9_.:-]+" rather than a permissive "[^()]*"
# (any character at all, including whitespace and a second '+') -- no
# whitespace, no second '+' (which would read as ambiguous with the outer
# qualifier separator), and non-empty (a captured scope of "" is never
# renderable either). A scope that fails this narrower grammar degrades to
# the bare base door plus a naming refinement (_sanitize_emitted_door) --
# never a broken chip.
_DOOR_STRING_RX = re.compile(
    r"^[A-Za-z][A-Za-z0-9_-]*(?:\+[A-Za-z][A-Za-z0-9_-]*"
    r"(?:\([A-Za-z0-9_.:-]+\))?)*\Z")


def _validate_door_string(door, where: str) -> str:
    if not isinstance(door, str) or not door:
        raise ValueError(f"{where} must be a non-empty door string, got {door!r}")
    if "&&" in door or "||" in door:
        raise ValueError(
            f"{where} {door!r} contains a boolean operator ('&&'/'||') -- "
            f"the gate field forbids a boolean-expression grammar: a door "
            f"is ONE flat string (base, or base+qualifier+qualifier...), "
            f"never an expression. Express alternatives as separate door "
            f"list entries instead.")
    without_qualifier_scope = re.sub(r"\+[A-Za-z_]\w*\([^()]*\)", "", door)
    if "(" in without_qualifier_scope or ")" in without_qualifier_scope:
        raise ValueError(
            f"{where} {door!r} contains parentheses outside a "
            f"'+tag(<scope>)' qualifier (e.g. '+scopeCan(reports)') -- "
            f"the gate field forbids a boolean-expression grammar; a door "
            f"is ONE flat string, never a parenthesized expression.")
    if not _DOOR_STRING_RX.fullmatch(door):
        raise ValueError(
            f"{where} {door!r} is not a flat door string -- expected a "
            f"base credential optionally followed by '+tag' qualifier "
            f"suffixes (e.g. 'staff+origin+csrf' or "
            f"'staff+scopeCan(reports)').")
    return door


def _validate_include_gates(value) -> list:
    """`include_gates` maps a live `<%@ include %>` directive straight to
    its pre-known door list -- the file it includes IS the gate, and the
    including page inherits it verbatim -- plus any standard refinements
    (e.g. a base auth-check include's write-side CSRF-or-same-origin guard,
    stated once for every page that includes it). Each entry is
    `{include, doors, refinements}` --
    `include` is matched as a literal substring against the SAME comment-
    blanked text access_gates' own `contains` rule already matches against
    (an include directive's own file= path text), `doors` a non-empty list
    of flat door strings (never a boolean expression -- see
    _validate_door_string), `refinements` an optional list of free-form
    strings (refinements are carried out-of-band as plain strings)."""
    if not isinstance(value, list):
        raise ValueError(
            f"include_gates must be a list of {{include, doors, "
            f"refinements}} objects, got {type(value).__name__}")
    out = []
    for i, entry in enumerate(value):
        if not isinstance(entry, dict):
            raise ValueError(
                f"include_gates[{i}] must be an object with "
                f"include/doors/refinements, got {type(entry).__name__}")
        include = entry.get("include")
        if not isinstance(include, str) or not include:
            raise ValueError(
                f"include_gates[{i}].include must be a non-empty string, "
                f"got {include!r}")
        doors = entry.get("doors")
        if not isinstance(doors, list):
            raise ValueError(
                f"include_gates[{i}].doors must be a list of door "
                f"strings (possibly empty), got {doors!r}")
        doors = [_validate_door_string(d, f"include_gates[{i}].doors[{j}]")
                for j, d in enumerate(doors)]
        refinements = entry.get("refinements") or []
        if (not isinstance(refinements, list)
                or not all(isinstance(r, str) and r for r in refinements)):
            raise ValueError(
                f"include_gates[{i}].refinements must be a list of "
                f"non-empty strings, got {refinements!r}")
        # A REFINEMENTS-ONLY include gate is a legitimate shape -- a real
        # scope-narrowing include is pulled in AFTER a base auth-check
        # include and narrows the ALREADY-inherited doors by a scopeCan
        # scope the page names, contributing no door of its own (scopeCan
        # is a qualifier on a door, never a door itself). Refuse only an
        # entry that contributes NOTHING AT ALL -- doors:[] alone, no
        # refinements either, is the true "this rule does nothing" shape.
        if not doors and not refinements:
            raise ValueError(
                f"include_gates[{i}] contributes neither doors nor "
                f"refinements -- an include_gates entry must name at "
                f"least one of them (a doors:[] entry with no "
                f"refinements does nothing)")
        out.append({"include": include, "doors": doors,
                    "refinements": list(refinements)})
    return out


def _validate_bearer_idiom(value):
    """{compare_call, env_call} -- both call PREFIXES ending in a literal
    '(', same shape discipline as qualifiers[].call. None (the default) is
    valid and means the idiom is off."""
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError(
            f"bearer_idiom must be an object with compare_call/env_call, "
            f"got {type(value).__name__}")
    compare_call = value.get("compare_call")
    env_call = value.get("env_call")
    if not isinstance(compare_call, str) or not _QUALIFIER_CALL_RX.fullmatch(compare_call):
        raise ValueError(
            f"bearer_idiom.compare_call must be a call PREFIX ending in "
            f"a literal '(' (e.g. 'MessageDigest.isEqual('), got {compare_call!r}")
    if not isinstance(env_call, str) or not _QUALIFIER_CALL_RX.fullmatch(env_call):
        raise ValueError(
            f"bearer_idiom.env_call must be a call PREFIX ending in a "
            f"literal '(' (e.g. 'getenv('), got {env_call!r}")
    return {"compare_call": compare_call, "env_call": env_call}


def load_vocab(path: str | Path) -> dict:
    """A standalone vocabulary file: {family: one-line definition}."""
    data = _read_structured(Path(path))
    if not isinstance(data, dict) or not data:
        raise ValueError("vocabulary file must be a non-empty name: definition mapping")
    return _validate_declared("vocabulary", data)
