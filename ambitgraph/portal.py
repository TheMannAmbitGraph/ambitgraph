"""The portal config loader. `portal.json`
is a team-authored artifact that grows the Cockpit a Home screen: their jump
groups, their own external links, and their discovered docs. Absence means
no Home screen and an engine untouched.

STRICT load, mirroring `ScanConfig.load`'s idiom on purpose: an unknown key,
a wrong-typed value, an unknown value inside a closed
set (`kind`, `target`, `emphasis`), a glyph the sprite does not define, an
emoji in person-facing text, a scoping claim, or a link scheme/host outside
the allowlist all refuse THE WHOLE FILE — never a silent default, never a
partial load, never a value that only crashes later at render time. The
caller (`ambitgraph.cli`) decides what "refuse" means for the surface: the
Cockpit build still renders every other screen and exits non-zero; `ambit
portal check` just reports the refusal — and the two must always agree,
since `ambit portal check` passing green and `ambit cockpit` then
traceback-ing on the same file is its own class of silent lie.

Dataclass-light, mirroring `ScanConfig`'s own shape: one dataclass at the
top, nested groups/jumps/panels stay plain validated dicts rather than a
tree of nested dataclasses — the same "structured, not over-modeled" idiom
`config.py` already uses for `vocabulary`/`areas`.
"""
import difflib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .explain import count_word
from .html_safe import link_refusal
from .shell import GLYPHS

PORTAL_VERSION = 1

# The eight screens that exist today. "home" is deliberately NOT in this
# allowlist: a screen jump targeting Home is self-referential -- it has no
# destination -- and describing Home as an unbuilt future target would be
# false about a screen that already exists and does real work.
SCREEN_TARGETS = ("overview", "audits-scans", "audits-ratify", "finances",
                  "library", "permissions", "manager", "tasks")

# The closed set: business is the one kind, and an unknown
# value refuses rather than falling back.
EMPHASIS_VALUES = ("business",)

JUMP_KINDS = ("screen", "link", "docs")

# Panel keys are namespaced `portal.<id>` so a team's
# group can never collide with the reserved keys `portal.spend`,
# `portal.docs`, `portal.binding` (and `home.glossary`, which no group id
# can reach through this namespace at all).
RESERVED_GROUP_IDS = ("spend", "docs", "binding")

PANEL_KINDS = ("spend", "docs", "binding", "feed")

# The descent row is screen jumps only, capped at 6 — a
# 7th refuses at load, naming the cap.
MAX_DESCENT_JUMPS = 6

# A restricted set of Unicode ranges covering the emoji blocks the loader
# refuses ("no emoji in chrome, ever" — person-to-person content only).
# Not a complete Unicode emoji database (that needs a dependency this
# module explicitly avoids); wide enough to catch every realistic case.
_EMOJI_RE = re.compile(
    "[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF"
    "\U00002B00-\U00002BFF\U0001F000-\U0001F0FF\U0000FE0F\U0000200D]")

# The string guard, applied at LOAD time too: a config author asking for
# wording the page would never honestly print is refused up front, not
# shipped.
_SCOPING_PHRASES = ("only you can see", "restricted to", "private to",
                    "permitted to view", "access denied")

_TOP_LEVEL_KEYS = {"v", "title", "sub", "docs_roots", "groups",
                   "blocks", "refresh_seconds",
                   "action_items_file",
                   "urcode_root", "prompts"}

# the earlier key names, still read so existing configs keep loading: each
# current key -> the earlier name of the same setting. They pass the key
# check but are never offered as the suggestion for a mistyped key.
_EARLIER_KEY_NAMES = {"action_items_file": "secretary_file"}

# settings this loader once read and no longer does, at any level of the file: a file still carrying one is
# refused with the remedy, so an older configuration fails in words instead of being half-read
_RETIRED_KEYS = frozenset({"seat", "reports_root", "action_items_feed", "founder_items_feed", "visibility"})

# The feed panel: a rendered page meant to sit open in a tab
# may ask the browser to reload it. Bounded both ways so a config cannot
# ask for a reload storm or a refresh so rare it reads as live when it is
# not. The value lands as one <meta http-equiv="refresh"> in the head.
REFRESH_SECONDS_MIN = 30
REFRESH_SECONDS_MAX = 86400
_GROUP_KEYS = {"id", "label", "glyph", "order", "emphasis",
               "tiles"}
_JUMP_KEYS = {"kind", "target", "href", "label", "glyph", "note", "root",
              "emphasis", "order"}
_DOCS_ROOT_KEYS = {"path", "label", "recursive", "max_files",
                   "max_file_bytes", "exclude_dirs", "inline_text",
                   "binds", "mtype"}
_PANEL_KEYS = {"kind", "enabled", "root", "limit", "order",
               "emphasis",
               # The feed panel's own keys. Key-NAME
               # acceptance stays one shared set (the existing idiom —
               # `root` on a spend panel is likewise accepted-and-unused);
               # every feed key's SHAPE is validated when kind == "feed".
               "id", "path", "label", "glyph", "tiles", "rows", "alarm",
               "stale_after_minutes"}
_FEED_CHIP_KEYS = {"label", "field"}
_FEED_ROWS_KEYS = {"field", "columns", "limit"}
#: `detail` names a feed field whose value renders in the alarm's own
#: what-line; `unmeasured` lists the alarm-field values that mean "no
#: measurement happened" (still an alarm, drawn amber, head says "not
#: measured"). Both config-declared: the engine reserves no vocabulary.
_FEED_ALARM_KEYS = {"field", "equals", "not_equals", "detail", "unmeasured"}

# The eight feed keys are UNKNOWN (and so refused) on every non-feed panel
# kind — that refusal is enforced explicitly for the non-feed kinds rather
# than inherited into the shared-set tolerance, because an `alarm` typo'd
# onto a docs panel is an alarm the author believes armed that silently is
# not. The legacy `root`/`limit` cross-kind tolerance is deliberately
# kept (tightening it would refuse configs that already loaded under
# the earlier schema).
_FEED_ONLY_KEYS = frozenset({"id", "path", "label", "glyph", "tiles",
                             "rows", "alarm", "stale_after_minutes"})


class PortalError(ValueError):
    """A portal.json refusal — always plain words naming the file, the key
    or value at fault, the reason, and (where one exists) the nearest valid
    name. Never raised for anything the loader can honestly default."""


def _nearest(bad, candidates):
    hit = difflib.get_close_matches(str(bad), list(candidates), n=1,
                                    cutoff=0.5)
    return f" — did you mean {hit[0]!r}?" if hit else ""


def _join_words(items) -> str:
    """"screen, link and docs" -- never a Python tuple repr like "('screen',
    'link', 'docs')" in a person-facing message. One helper, reused at
    every closed-set refusal so the four sites can never drift apart."""
    items = list(items)
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + f" and {items[-1]}"


def _check_keys(path, where, d, allowed):
    """Refuse a retired setting with its remedy, then any key the level does not allow.

    @param path: the config file, named in a refusal (Path)
    @param where: the level being checked, named in a refusal (str)
    @param d: the level's keys and values (dict)
    @param allowed: the keys this level accepts (set of str)
    @raises PortalError: on the first retired key, else on the first unknown key
    """
    # a retired setting is named before any unknown key, so its remedy is the first thing the author reads
    retired = [key for key in d if key in _RETIRED_KEYS]
    if retired:
        raise PortalError(f"{path}: this version no longer reads {retired[0]}; delete it from portal.json")
    for key in d:
        if key not in allowed:
            raise PortalError(
                f"{path}: unknown key {key!r} in {where}{_nearest(key, allowed)}")


def _read_renamed(path, data, key):
    """Read a renamed top-level setting under its current key or its earlier name.

    @param path: the config file, named in a refusal (Path)
    @param data: the parsed top level (dict)
    @param key: the current key name (str)
    @return: whether either spelling is present, and its value or None (tuple[bool, object])
    @raises PortalError: when the file spells the one setting both ways
    """
    earlier = _EARLIER_KEY_NAMES[key]
    if key in data and earlier in data:
        raise PortalError(f"{path}: {key} and {earlier} name the same setting — "
                          f"keep {key} only")
    if key in data:
        return True, data[key]
    if earlier in data:
        return True, data[earlier]
    return False, None


def _check_no_emoji(path, where, value):
    if isinstance(value, str) and _EMOJI_RE.search(value):
        raise PortalError(f"{path}: emoji found in {where} ({value!r}) — "
                          f"chrome and portal text is person-to-person "
                          f"content only, no emoji")


def _check_no_scoping_claim(path, where, value):
    if not isinstance(value, str):
        return
    lowered = value.lower()
    for phrase in _SCOPING_PHRASES:
        if phrase in lowered:
            raise PortalError(
                f"{path}: {where} claims scoping ({value!r} contains "
                f"{phrase!r}) — this page is never a permission boundary; "
                f"no string on it may claim otherwise")


def _check_str(path, where, value, required=False):
    if value is None and not required:
        return
    if not isinstance(value, str) or (required and not value):
        raise PortalError(f"{path}: {where} must be a "
                          f"{'non-empty ' if required else ''}string")


def _check_bool(path, where, value):
    if value is None:
        return
    if not isinstance(value, bool):
        raise PortalError(f"{path}: {where} must be true or false, "
                          f"got {value!r}")


def _check_positive_int(path, where, value):
    if value is None:
        return
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise PortalError(f"{path}: {where} must be a positive integer, "
                          f"got {value!r}")


def _check_int(path, where, value):
    if value is None:
        return
    if isinstance(value, bool) or not isinstance(value, int):
        raise PortalError(f"{path}: {where} must be an integer, "
                          f"got {value!r}")


def _check_str_list(path, where, value):
    if value is None:
        return
    if not isinstance(value, list) or not all(isinstance(v, str)
                                              for v in value):
        raise PortalError(f"{path}: {where} must be a list of strings, "
                          f"got {value!r}")


def _check_glyph(path, where, token):
    if token is None:
        return
    if token not in GLYPHS:
        raise PortalError(
            f"{path}: {where} names glyph {token!r}, which is not a "
            f"defined sprite token{_nearest(token, GLYPHS)} — an unknown "
            f"glyph would render an invisible <use> with no error")
    _check_no_emoji(path, where, token)


def _check_href(path, jump_label, href):
    """Refuse a link jump whose href may not be a link, naming why.

    The rule is html_safe.link_refusal, the same one the page applies when
    it prints the href, so what loads here is exactly what renders there.
    """
    if not isinstance(href, str) or not href:
        raise PortalError(f"{path}: link tile {jump_label!r} has no href")
    refusal = link_refusal(href)
    if refusal is not None:
        raise PortalError(
            f"{path}: link tile {jump_label!r} has an href that may not be a "
            f"link ({href!r}): {refusal}")


def _check_emphasis(path, where, value):
    if value is None:
        return
    if value not in EMPHASIS_VALUES:
        raise PortalError(
            f"{path}: {where} has unknown emphasis {value!r} — the v1 "
            f"closed set is {_join_words(EMPHASIS_VALUES)}"
            f"{_nearest(value, EMPHASIS_VALUES)}")


def _validate_jump(path, group_id, jump, seen_screen_targets, docs_paths):
    if not isinstance(jump, dict):
        raise PortalError(f"{path}: group {group_id!r} has a tile that is "
                          f"not an object")
    _check_keys(path, f"group {group_id!r} tile", jump, _JUMP_KEYS)
    kind = jump.get("kind")
    if kind not in JUMP_KINDS:
        raise PortalError(
            f"{path}: group {group_id!r} has a tile with unknown kind "
            f"{kind!r} — the closed set is {_join_words(JUMP_KINDS)}"
            f"{_nearest(kind, JUMP_KINDS)}")
    label = jump.get("label")
    _check_no_emoji(path, f"group {group_id!r} tile label", label)
    _check_no_scoping_claim(path, f"group {group_id!r} tile label", label)
    _check_no_emoji(path, f"group {group_id!r} tile note", jump.get("note"))
    _check_no_scoping_claim(path, f"group {group_id!r} tile note",
                            jump.get("note"))
    _check_glyph(path, f"group {group_id!r} tile", jump.get("glyph"))
    _check_emphasis(path, f"group {group_id!r} tile", jump.get("emphasis"))
    _check_int(path, f"group {group_id!r} tile order", jump.get("order"))
    if kind == "screen":
        target = jump.get("target")
        if target not in SCREEN_TARGETS:
            raise PortalError(
                f"{path}: group {group_id!r} has a screen tile with "
                f"unknown target {target!r} — the closed set is "
                f"{_join_words(SCREEN_TARGETS)}{_nearest(target, SCREEN_TARGETS)}")
        seen_screen_targets.append(target)
    elif kind == "link":
        if not label:
            raise PortalError(f"{path}: group {group_id!r} has a link "
                              f"tile with no label (REQUIRED)")
        _check_href(path, label, jump.get("href"))
    elif kind == "docs":
        root = jump.get("root")
        if not root:
            raise PortalError(f"{path}: group {group_id!r} has a docs "
                              f"tile with no root (REQUIRED)")
        if root not in docs_paths:
            raise PortalError(
                f"{path}: group {group_id!r} has a docs tile whose root "
                f"{root!r} names no declared docs_roots[].path"
                f"{_nearest(root, docs_paths)}")


def _validate_group(path, group, seen_ids, seen_screen_targets, docs_paths):
    if not isinstance(group, dict):
        raise PortalError(f"{path}: a group entry is not an object")
    _check_keys(path, "a group", group, _GROUP_KEYS)
    gid = group.get("id")
    if not gid or not isinstance(gid, str):
        raise PortalError(f"{path}: a group is missing its REQUIRED "
                          f"id (Block Bar keys must be stable)")
    if gid in seen_ids:
        raise PortalError(f"{path}: duplicate group id {gid!r} — two "
                          f"groups would share one Block Bar bit")
    if gid in RESERVED_GROUP_IDS:
        raise PortalError(
            f"{path}: group id {gid!r} collides with the reserved block "
            f"key 'portal.{gid}'")
    seen_ids.add(gid)
    if not group.get("label"):
        raise PortalError(f"{path}: group {gid!r} is missing its "
                          f"REQUIRED label")
    _check_no_emoji(path, f"group {gid!r} label", group.get("label"))
    _check_no_scoping_claim(path, f"group {gid!r} label", group.get("label"))
    _check_glyph(path, f"group {gid!r}", group.get("glyph"))
    _check_emphasis(path, f"group {gid!r}", group.get("emphasis"))
    _check_int(path, f"group {gid!r} order", group.get("order"))
    for jump in group.get("tiles") or []:
        _validate_jump(path, gid, jump, seen_screen_targets, docs_paths)


def _validate_docs_root(path, root):
    if not isinstance(root, dict):
        raise PortalError(f"{path}: a docs_roots entry is not an object")
    _check_keys(path, "a docs_roots entry", root, _DOCS_ROOT_KEYS)
    if not root.get("path"):
        raise PortalError(f"{path}: a docs_roots entry is missing its "
                          f"REQUIRED path")
    if not isinstance(root.get("path"), str):
        raise PortalError(f"{path}: a docs_roots entry's path must be a "
                          f"string, got {root.get('path')!r}")
    label = root.get("path")
    if not root.get("label"):
        raise PortalError(f"{path}: docs root {label!r} is missing "
                          f"its REQUIRED label")
    _check_no_emoji(path, f"docs root {label!r} label", root.get("label"))
    _check_no_scoping_claim(path, f"docs root {label!r} label",
                            root.get("label"))
    _check_bool(path, f"docs root {label!r} recursive", root.get("recursive"))
    _check_bool(path, f"docs root {label!r} inline_text",
               root.get("inline_text"))
    _check_positive_int(path, f"docs root {label!r} max_files",
                        root.get("max_files"))
    _check_positive_int(path, f"docs root {label!r} max_file_bytes",
                        root.get("max_file_bytes"))
    _check_str_list(path, f"docs root {label!r} exclude_dirs",
                   root.get("exclude_dirs"))
    # binds/mtype here are STRING-typed and
    # emoji/scoping-checked like every other piece of chrome text, but
    # deliberately NOT closed-set refused -- they are defaults that flow
    # into the same tolerant, verbatim-caption front-matter rendering the
    # docs pipeline already governs (a custom taxonomy word is content, not
    # a treatment request).
    _check_str(path, f"docs root {label!r} binds", root.get("binds"))
    _check_str(path, f"docs root {label!r} mtype", root.get("mtype"))
    _check_no_emoji(path, f"docs root {label!r} binds", root.get("binds"))
    _check_no_emoji(path, f"docs root {label!r} mtype", root.get("mtype"))


def _validate_feed_panel(path, panel, group_ids, seen_feed_ids):
    """CONFIG problems refuse the FILE here; the feed FILE's
    own problems degrade later at panel scope in feeds.read_feeds — the
    two failure planes never share a code path."""
    fid = panel.get("id")
    if not fid or not isinstance(fid, str):
        raise PortalError(f"{path}: a feed block is missing its REQUIRED "
                          f"id (Block Bar keys must be stable)")
    if fid in RESERVED_GROUP_IDS:
        raise PortalError(
            f"{path}: feed id {fid!r} collides with the reserved block "
            f"key 'portal.{fid}'")
    if fid in group_ids:
        raise PortalError(
            f"{path}: feed id {fid!r} collides with group id {fid!r} — "
            f"two blocks would share one Block Bar key 'portal.{fid}'")
    if fid in seen_feed_ids:
        raise PortalError(f"{path}: duplicate feed id {fid!r} — two "
                          f"feed blocks would share one Block Bar bit")
    seen_feed_ids.add(fid)
    where = f"feed {fid!r}"
    if not isinstance(panel.get("path"), str) or not panel.get("path"):
        raise PortalError(f"{path}: {where} is missing its REQUIRED path "
                          f"(the feed JSON file this block renders)")
    label = panel.get("label")
    if not label or not isinstance(label, str):
        raise PortalError(f"{path}: {where} is missing its REQUIRED label")
    _check_no_emoji(path, f"{where} label", label)
    _check_no_scoping_claim(path, f"{where} label", label)
    _check_glyph(path, where, panel.get("glyph"))

    chips = panel.get("tiles")
    if chips is not None:
        if not isinstance(chips, list) or not chips:
            raise PortalError(f"{path}: {where} tiles must be a non-empty "
                              f"list")
        for t in chips:
            if not isinstance(t, dict):
                raise PortalError(f"{path}: a {where} tiles entry is not "
                                  f"an object")
            _check_keys(path, f"a {where} tiles entry", t, _FEED_CHIP_KEYS)
            for req in ("label", "field"):
                if not isinstance(t.get(req), str) or not t.get(req):
                    raise PortalError(f"{path}: a {where} tiles entry is "
                                      f"missing its REQUIRED {req}")
            _check_no_emoji(path, f"{where} tile label", t["label"])
            _check_no_scoping_claim(path, f"{where} tile label", t["label"])

    rows = panel.get("rows")
    if rows is not None:
        if not isinstance(rows, dict):
            raise PortalError(f"{path}: {where} rows must be an object")
        _check_keys(path, f"{where} rows", rows, _FEED_ROWS_KEYS)
        if not isinstance(rows.get("field"), str) or not rows.get("field"):
            raise PortalError(f"{path}: {where} rows is missing its "
                              f"REQUIRED field")
        cols = rows.get("columns")
        if not isinstance(cols, list) or not cols:
            raise PortalError(f"{path}: {where} rows is missing its "
                              f"REQUIRED columns (a non-empty list)")
        for c in cols:
            if not isinstance(c, dict):
                raise PortalError(f"{path}: a {where} rows column is not "
                                  f"an object")
            _check_keys(path, f"a {where} rows column", c, _FEED_CHIP_KEYS)
            for req in ("label", "field"):
                if not isinstance(c.get(req), str) or not c.get(req):
                    raise PortalError(f"{path}: a {where} rows column is "
                                      f"missing its REQUIRED {req}")
            _check_no_emoji(path, f"{where} rows column label", c["label"])
            _check_no_scoping_claim(path, f"{where} rows column label",
                                    c["label"])
        _check_positive_int(path, f"{where} rows limit", rows.get("limit"))

    if chips is None and rows is None:
        raise PortalError(
            f"{path}: {where} declares neither tiles nor rows — it would "
            f"draw nothing, and an empty shell is never good news")

    alarm = panel.get("alarm")
    if alarm is not None:
        if not isinstance(alarm, dict):
            raise PortalError(f"{path}: {where} alarm must be an object")
        _check_keys(path, f"{where} alarm", alarm, _FEED_ALARM_KEYS)
        if not isinstance(alarm.get("field"), str) or not alarm.get("field"):
            raise PortalError(f"{path}: {where} alarm is missing its "
                              f"REQUIRED field")
        comparisons = [k for k in ("equals", "not_equals") if k in alarm]
        if len(comparisons) != 1:
            raise PortalError(
                f"{path}: {where} alarm must carry exactly one of "
                f"'equals' or 'not_equals' — one flat condition, never a "
                f"grammar")
        value = alarm[comparisons[0]]
        if isinstance(value, bool) or isinstance(value, (str, int, float)):
            pass
        else:
            raise PortalError(
                f"{path}: {where} alarm {comparisons[0]} must be a scalar "
                f"(string, number or true/false), got {value!r}")
        if "detail" in alarm:
            detail = alarm["detail"]
            if not isinstance(detail, str) or not detail:
                raise PortalError(
                    f"{path}: {where} alarm detail must be a non-empty "
                    f"string naming a feed field, got {detail!r}")
        if "unmeasured" in alarm:
            unm = alarm["unmeasured"]
            if (not isinstance(unm, list) or not unm
                    or not all(isinstance(v, str) and v for v in unm)):
                raise PortalError(
                    f"{path}: {where} alarm unmeasured must be a non-empty "
                    f"list of non-empty strings (the values of "
                    f"{alarm['field']!r} that mean no measurement "
                    f"happened), got {unm!r}")

    _check_positive_int(path, f"{where} stale_after_minutes",
                        panel.get("stale_after_minutes"))


def _validate_panel(path, panel, seen_kinds, docs_paths, group_ids,
                    seen_feed_ids):
    if not isinstance(panel, dict):
        raise PortalError(f"{path}: a blocks[] entry is not an object")
    _check_keys(path, "a blocks[] entry", panel, _PANEL_KEYS)
    kind = panel.get("kind")
    if kind not in PANEL_KINDS:
        raise PortalError(
            f"{path}: blocks[] entry has unknown kind {kind!r} — the "
            f"closed set is {_join_words(PANEL_KINDS)}{_nearest(kind, PANEL_KINDS)}")
    if kind != "feed":
        stray = sorted(_FEED_ONLY_KEYS & set(panel))
        if stray:
            raise PortalError(
                f"{path}: key {stray[0]!r} belongs to feed blocks — on a "
                f"{kind!r} block it would be accepted and silently "
                f"ignored, and an alarm the author believes armed must "
                f"never be a silent no-op")
    if kind == "feed":
        # Many feed panels per portal, each with its own REQUIRED unique
        # id — the one-per-kind law below stays for the fixed-key kinds
        # (portal.spend / portal.docs / portal.binding), whose keys the
        # config cannot vary.
        _validate_feed_panel(path, panel, group_ids, seen_feed_ids)
    elif kind in seen_kinds:
        raise PortalError(
            f"{path}: a second blocks[] entry of kind {kind!r} — one "
            f"block per kind in v1")
    seen_kinds.add(kind)
    _check_emphasis(path, f"blocks[{kind}]", panel.get("emphasis"))
    _check_int(path, f"blocks[{kind}] order", panel.get("order"))
    if "enabled" in panel and not isinstance(panel["enabled"], bool):
        raise PortalError(f"{path}: blocks[{kind}].enabled must be true "
                          f"or false")
    if kind == "docs":
        root = panel.get("root")
        if root is not None and root not in docs_paths:
            raise PortalError(
                f"{path}: blocks[docs] names root {root!r}, which is not "
                f"a declared docs_roots[].path{_nearest(root, docs_paths)}")
        _check_positive_int(path, "blocks[docs].limit", panel.get("limit"))


@dataclass
class PortalConfig:
    """The validated shape build_shell's Home screen reads. Nested
    groups/jumps/panels stay plain dicts — see module docstring for why.
    `sub` is None when the config never set one: the default line is a
    RENDER-time count of Panels actually drawn, which this loader cannot
    know — a group
    can be declared and still draw nothing (all-screen jumps)."""
    v: int
    title: str
    sub: str | None
    docs_roots: list = field(default_factory=list)
    groups: list = field(default_factory=list)
    panels: list = field(default_factory=list)
    path: Path = None
    refresh_seconds: int | None = None
    #: A file listing the items that await the reader's review (the
    #: Action items list), RELATIVE TO THIS FILE or absolute. None
    #: means this page has no such list: no such tab, no alarm.
    action_items_file: str | None = None
    #: The UrCode map's out root (the map's own folder for a repository),
    #: RELATIVE TO THIS FILE or absolute. The shell reads that map's
    #: contract there — the newest run-<UTC>Z/scan.json says the map ran;
    #: index.html / map.html are an export's Library and Graph; serve.json
    #: is a running map. None means this page declares no map folder: no
    #: UrCode tab, no alarm.
    urcode_root: str | None = None
    #: The standing prompts (the Manager screen's PROMPTS panel): a list
    #: of {"path": <file>, "about": <optional lead-in>} entries, each one
    #: copy-ready prompt a reader pastes into a new chat. The canonical
    #: texts live WHERE THEY ARE ALREADY KEPT — declared per
    #: file, never derived, never copied into a render-side folder (two
    #: copies of one fact). Whoever maintains the files edits them; this
    #: page only renders them. Paths RELATIVE TO THIS FILE or absolute.
    #: None means no panel, no alarm.
    prompts: list | None = None


def load_portal(path) -> PortalConfig:
    path = Path(path)
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as e:
        raise PortalError(f"{path}: unreadable ({e})") from e
    try:
        data = json.loads(raw)
    except ValueError as e:
        raise PortalError(f"{path}: invalid JSON ({e})") from e
    if not isinstance(data, dict):
        raise PortalError(f"{path}: must be a JSON object at the top level")

    # the top level less any earlier key name, which _read_renamed reads below
    _check_keys(path, "the top level",
                {key: value for key, value in data.items() if key not in _EARLIER_KEY_NAMES.values()},
                _TOP_LEVEL_KEYS)

    if "v" not in data:
        raise PortalError(f"{path}: missing required key 'v' (schema "
                          f"version) — this loader only understands v=1, "
                          f"and never guesses a schema")
    v = data["v"]
    if v != PORTAL_VERSION:
        raise PortalError(f"{path}: unknown schema version v={v!r} — this "
                          f"loader only understands v={PORTAL_VERSION}, "
                          f"and never guesses a schema")

    title = data.get("title", "Home")
    if not isinstance(title, str):
        raise PortalError(f"{path}: title must be a string")
    _check_no_emoji(path, "title", title)
    _check_no_scoping_claim(path, "title", title)

    # docs_roots is validated FIRST: groups/jumps/panels below refuse a
    # docs reference that names an undeclared root, so the set
    # of declared paths must already exist by the time they run.
    docs_roots = data.get("docs_roots", [])
    if not isinstance(docs_roots, list):
        raise PortalError(f"{path}: docs_roots must be a list")
    for r in docs_roots:
        _validate_docs_root(path, r)
    docs_paths = {r["path"] for r in docs_roots if isinstance(r, dict)
                 and isinstance(r.get("path"), str)}

    groups = data.get("groups", [])
    if not isinstance(groups, list):
        raise PortalError(f"{path}: groups must be a list")
    seen_ids = set()
    seen_screen_targets = []
    for g in groups:
        _validate_group(path, g, seen_ids, seen_screen_targets, docs_paths)
    if len(seen_screen_targets) > MAX_DESCENT_JUMPS:
        raise PortalError(
            f"{path}: {len(seen_screen_targets)} "
            f"{count_word(len(seen_screen_targets), 'screen tile', 'screen tiles')} across all "
            f"groups exceed the descent row's cap of {MAX_DESCENT_JUMPS} "
            f"({', '.join(seen_screen_targets)}) — trim the count")

    sub = data.get("sub")
    if sub is not None and not isinstance(sub, str):
        raise PortalError(f"{path}: sub must be a string")
    _check_no_emoji(path, "sub", sub)
    _check_no_scoping_claim(path, "sub", sub)

    refresh_seconds = data.get("refresh_seconds")
    if refresh_seconds is not None:
        if (isinstance(refresh_seconds, bool)
                or not isinstance(refresh_seconds, int)
                or not (REFRESH_SECONDS_MIN <= refresh_seconds
                        <= REFRESH_SECONDS_MAX)):
            raise PortalError(
                f"{path}: refresh_seconds must be an integer between "
                f"{REFRESH_SECONDS_MIN} and {REFRESH_SECONDS_MAX}, got "
                f"{refresh_seconds!r}")

    panels = data.get("blocks", [])
    if not isinstance(panels, list):
        raise PortalError(f"{path}: blocks must be a list")
    seen_kinds = set()
    seen_feed_ids = set()
    for b in panels:
        _validate_panel(path, b, seen_kinds, docs_paths, seen_ids,
                        seen_feed_ids)

    # The action-items list: declared, never derived; a present key must
    # name a file — null or empty is a claim the author believes armed
    # that silently is not.
    present, action_items_file = _read_renamed(path, data, "action_items_file")
    if present and (not isinstance(action_items_file, str) or not action_items_file):
        raise PortalError(
            f"{path}: action_items_file must be a non-empty string naming "
            f"the action-items list file, got {action_items_file!r}")
    # The UrCode map's out root: declared, never derived. A present key
    # must name a folder — null or empty is a claim the author believes
    # armed that silently is not.
    urcode_root = None
    if "urcode_root" in data:
        urcode_root = data["urcode_root"]
        if not isinstance(urcode_root, str) or not urcode_root:
            raise PortalError(
                f"{path}: urcode_root must be a non-empty string naming the "
                f"map's out folder, got {urcode_root!r}")
    # The standing prompts: each entry declares one prompt FILE, never a
    # folder to sweep — the canonical text lives where its owner keeps
    # it. A present entry must carry a usable path; "about" is the only
    # other word an entry may say.
    prompts = None
    if "prompts" in data:
        prompts = data["prompts"]
        if not isinstance(prompts, list):
            raise PortalError(
                f"{path}: prompts must be a list of "
                f"{{'path': <file>, 'about': <lead-in>}} entries, got "
                f"{prompts!r}")
        for entry in prompts:
            if not isinstance(entry, dict):
                raise PortalError(
                    f"{path}: each prompts entry must be an object with "
                    f"'path' (and optional 'about'), got {entry!r}")
            _check_keys(path, "a prompts entry", entry, {"path", "about"})
            if not isinstance(entry.get("path"), str) or not entry["path"]:
                raise PortalError(
                    f"{path}: a prompts entry needs a non-empty string "
                    f"'path' naming the prompt file, got "
                    f"{entry.get('path')!r}")
            if "about" in entry and (not isinstance(entry["about"], str)
                                     or not entry["about"]):
                raise PortalError(
                    f"{path}: a prompts entry's 'about' must be a "
                    f"non-empty string when present, got "
                    f"{entry['about']!r}")

    return PortalConfig(v=v, title=title, sub=sub,
                        docs_roots=docs_roots, groups=groups, panels=panels,
                        path=path, refresh_seconds=refresh_seconds,
                        action_items_file=action_items_file,
                        urcode_root=urcode_root,
                        prompts=prompts)
